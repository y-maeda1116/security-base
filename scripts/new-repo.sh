#!/usr/bin/env bash
# -E: run() の中で失敗したときも ERR トラップ (復旧手順の案内) を動かす
set -Eeuo pipefail

OWNER="y-maeda1116"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SECURITY_BASE_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

usage() {
  show_help
  exit 1
}

show_help() {
  cat <<'EOF'
Usage: new-repo.sh <name> --template <py|go|rust|pwa|bot> [options]

Create a new repository from a security-base template and apply all
security settings in one go.

Arguments:
  name           Repository name (e.g. my-new-project)

Options:
  --template     Template repository: py (python-template-base),
                 go (template-go-cross),
                 rust (template-rust-cross), pwa (template-web-pwa),
                 bot (template-scheduled-bot)
  --description  Repository description
  --private      Create as private repo
                 (gh-infra management is skipped: rulesets are not
                 available for private repos on GitHub Free)
  --dry-run      Print planned commands without executing anything
  -h, --help     Show this help

Example:
  ./scripts/new-repo.sh my-new-project --template pwa --description "説明"
EOF
}

die() {
  echo "Error: $1" >&2
  exit 1
}

info() {
  echo "==> $1"
}

REPO_NAME=""
TEMPLATE_KIND=""
DESCRIPTION=""
VISIBILITY="public"
DRY_RUN=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --template)
      [[ $# -ge 2 ]] || usage
      TEMPLATE_KIND="$2"
      shift 2
      ;;
    --description)
      [[ $# -ge 2 ]] || usage
      DESCRIPTION="$2"
      shift 2
      ;;
    --private)
      VISIBILITY="private"
      shift
      ;;
    --dry-run)
      DRY_RUN=true
      shift
      ;;
    -h|--help)
      show_help
      exit 0
      ;;
    -*)
      die "Unknown option: $1 (see --help)"
      ;;
    *)
      [[ -z "$REPO_NAME" ]] || die "Multiple repository names given"
      REPO_NAME="$1"
      shift
      ;;
  esac
done

[[ -n "$REPO_NAME" ]] || usage
[[ -n "$TEMPLATE_KIND" ]] || die "--template is required (py / go / rust / pwa / bot)"

case "$TEMPLATE_KIND" in
  py) TEMPLATE_REPO="python-template-base" ;;
  go) TEMPLATE_REPO="template-go-cross" ;;
  rust) TEMPLATE_REPO="template-rust-cross" ;;
  pwa) TEMPLATE_REPO="template-web-pwa" ;;
  bot) TEMPLATE_REPO="template-scheduled-bot" ;;
  *) die "Invalid --template '$TEMPLATE_KIND' (py / go / rust / pwa / bot)" ;;
esac

if [[ ! "$REPO_NAME" =~ ^[A-Za-z0-9._-]+$ ]]; then
  die "Invalid repository name: $REPO_NAME"
fi

FULL_REPO="${OWNER}/${REPO_NAME}"

# --- Preflight -------------------------------------------------------------

command -v gh >/dev/null 2>&1 || die "GitHub CLI (gh) is not installed."
gh auth status >/dev/null 2>&1 || die "gh is not authenticated (run 'gh auth login')."
# grep -q へパイプで渡さない。一致した時点で grep が閉じ、gh が SIGPIPE で落ちると、
# pipefail により「入っていない」と誤判定する
if ! gh_extensions="$(gh extension list 2>/dev/null)" || [[ "$gh_extensions" != *"babarot/gh-infra"* ]]; then
  die "gh-infra extension is not installed (see gh-infra/README.md)."
fi

if gh repo view "$FULL_REPO" >/dev/null 2>&1; then
  die "Repository ${FULL_REPO} already exists."
fi

# gh-infra 登録は security-base のローカルリポジトリを書き換えるため、
# 現在 main にいて gh-infra/ に未コミット変更がないことを要求する
if [[ "$VISIBILITY" == "public" ]]; then
  # --dry-run は何も書き換えないため、作業ブランチでも試せるよう警告だけにする
  require() { if $DRY_RUN; then echo "Warning: $1" >&2; else die "$1"; fi; }
  current_branch="$(git -C "$SECURITY_BASE_ROOT" branch --show-current)"
  [[ "$current_branch" == "main" ]] \
    || require "security-base local repo must be on 'main' (current: ${current_branch})."
  [[ -z "$(git -C "$SECURITY_BASE_ROOT" status --porcelain -- gh-infra/)" ]] \
    || require "security-base has uncommitted changes under gh-infra/. Commit or revert them first."
fi

run() {
  if $DRY_RUN; then
    echo "[dry-run] $*"
  else
    "$@"
  fi
}

# リポジトリ作成後に失敗した場合、無防護な状態で残ることを警告する
REPO_CREATED=false
warn_partial_failure() {
  if [[ "$REPO_CREATED" == "true" ]]; then
    {
      echo ""
      echo "WARNING: script failed after creating ${FULL_REPO}."
      echo "  The repository may be missing security settings (rulesets, Dependabot, secret scanning)."
      echo "  Finish the remaining steps manually from ${SECURITY_BASE_ROOT}:"
      if [[ "$VISIBILITY" == "public" ]]; then
        echo "    ./gh-infra/sync-repos.sh  # no-op if already registered"
        echo "    gh infra apply gh-infra/${OWNER}/ -r ${FULL_REPO} --auto-approve"
      fi
      echo "    ./scripts/apply-security.sh ${FULL_REPO}"
      echo "    gh api --method PUT repos/${FULL_REPO}/automated-security-fixes --silent"
      if [[ "$VISIBILITY" == "public" ]]; then
        echo "  Then get the gh-infra/ registration merged: commit it if it is uncommitted, or push the"
        echo "  chore/register-${REPO_NAME} branch if it exists, and open a PR."
      fi
    } >&2
  fi
}
trap warn_partial_failure ERR

echo "=== Creating ${FULL_REPO} from ${TEMPLATE_REPO} (${VISIBILITY}) ==="

# --- 1. Create repository from template ------------------------------------

info "[1/5] Creating repository from template..."
create_args=(repo create "$FULL_REPO" --template "${OWNER}/${TEMPLATE_REPO}" --"$VISIBILITY")
[[ -n "$DESCRIPTION" ]] && create_args+=(--description "$DESCRIPTION")
run gh "${create_args[@]}"
$DRY_RUN || REPO_CREATED=true

# --- 2. Register in gh-infra ------------------------------------------------

if [[ "$VISIBILITY" == "public" ]]; then
  info "[2/5] Registering in gh-infra (targets.txt / repos.yaml)..."
  run "${SCRIPT_DIR}/../gh-infra/sync-repos.sh"

  info "[3/5] Planning and applying gh-infra settings..."
  run gh infra plan "${SECURITY_BASE_ROOT}/gh-infra/${OWNER}/" -r "$FULL_REPO"
  run gh infra apply "${SECURITY_BASE_ROOT}/gh-infra/${OWNER}/" -r "$FULL_REPO" --auto-approve
else
  info "[2/5] Skipping gh-infra registration (private repo)."
  info "[3/5] Skipping gh-infra apply."
fi

# --- 4. Apply vulnerability / scanning settings -----------------------------

info "[4/5] Applying security settings (apply-security.sh)..."
# 設定が漏れてもここでは止めない。止めると gh-infra の登録が未コミットのまま残り、
# 再実行もできない。最後まで進めたうえで、PR に書き、失敗として終わる
SECURITY_OK=true
run "${SCRIPT_DIR}/apply-security.sh" "$FULL_REPO" || SECURITY_OK=false
# apply-security.sh は ステップ3 の GitHub 側設定を即時有効化するため
# Dependabot の自動セキュリティ修正もここで有効化する
# 成否は、要求が通ったかではなく、読み直した設定で決める (変更の直後は古い値が返ることがある)
enable_security_fixes() {
  gh api --method PUT "repos/${FULL_REPO}/automated-security-fixes" --silent || echo "  Request failed."
  for _ in 1 2 3; do
    [[ "$(gh api "repos/${FULL_REPO}/automated-security-fixes" --jq .enabled 2>/dev/null)" == "true" ]] && return 0
    sleep "${VERIFY_INTERVAL:-2}"
  done
  echo "  Automated security fixes: NOT ENABLED"
  return 1
}
if $DRY_RUN; then
  echo "[dry-run] gh api --method PUT repos/${FULL_REPO}/automated-security-fixes --silent"
else
  enable_security_fixes || SECURITY_OK=false
fi

if $SECURITY_OK; then
  SECURITY_COMMIT_NOTE="apply-security.sh で脆弱性系設定を有効化済み。"
  SECURITY_CHECK="- [x] \`apply-security.sh\` で必須の設定が有効なことを確認済み"
else
  SECURITY_COMMIT_NOTE="脆弱性系設定に漏れがあるため、apply-security.sh の再実行が必要。"
  SECURITY_CHECK="- [ ] **脆弱性系の設定に漏れがある**。\`scripts/apply-security.sh ${FULL_REPO}\` を再実行し、automated security fixes も確認する"
fi

# --- 5. Commit gh-infra registration ----------------------------------------

if [[ "$VISIBILITY" == "public" ]]; then
  info "[5/5] Committing gh-infra registration and creating PR..."
  if $DRY_RUN; then
    echo "[dry-run] git add gh-infra && git commit && git push -u origin <branch> && gh pr create"
  else
    if [[ -z "$(git -C "$SECURITY_BASE_ROOT" status --porcelain -- gh-infra/)" ]]; then
      echo "  No gh-infra changes to commit (already registered?)."
    else
      branch="chore/register-${REPO_NAME}"
      git -C "$SECURITY_BASE_ROOT" checkout -b "$branch"
      git -C "$SECURITY_BASE_ROOT" add gh-infra/
      git -C "$SECURITY_BASE_ROOT" commit \
        -m "chore: register ${REPO_NAME} in gh-infra management

Created from ${TEMPLATE_REPO} via scripts/new-repo.sh.
protect-main ruleset / SHA pinning 等の共通設定を適用済み。
${SECURITY_COMMIT_NOTE}"
      git -C "$SECURITY_BASE_ROOT" push -u origin "$branch"
      # スクリプトは cd しないため、CWD ではなく明示的にリポジトリと head を指定する
      gh pr create --repo "${OWNER}/security-base" --head "${OWNER}:${branch}" \
        --title "chore: register ${REPO_NAME} in gh-infra management" \
        --body "## 概要
新規リポジトリ \`${FULL_REPO}\` を gh-infra の宣言管理に登録する。
\`scripts/new-repo.sh --template ${TEMPLATE_KIND}\` による自動作成。

## 適用済み設定
- ruleset \`protect-main\` (non_fast_forward / deletion)
- merge_strategy.auto_delete_head_branches
- Actions SHA pinning required

## テストプラン
- [x] \`gh infra validate\` / \`plan\` / \`apply\` を実行済み
${SECURITY_CHECK}
  (vulnerability alerts / PVR / secret scanning & push protection / automated security fixes)"
    fi
  fi
else
  info "[5/5] Skipping PR creation (private repo)."
fi

echo ""
echo "=== Summary ==="
echo "Repository:       ${FULL_REPO}"
echo "Template:         ${TEMPLATE_REPO}"
echo "Visibility:       ${VISIBILITY}"
if [[ "$VISIBILITY" == "public" ]]; then
  echo "gh-infra PR:      created in security-base (merge it to record management state)"
fi
echo ""
echo "Next: clone it and start development."
echo "  git clone git@github.com:${FULL_REPO}.git"
if ! $SECURITY_OK; then
  {
    echo ""
    echo "Error: some security settings are not enabled on ${FULL_REPO}. Re-run:"
    echo "  ${SCRIPT_DIR}/apply-security.sh ${FULL_REPO}"
    echo "  gh api --method PUT repos/${FULL_REPO}/automated-security-fixes --silent"
  } >&2
  trap - ERR
  exit 1
fi
echo "Done."

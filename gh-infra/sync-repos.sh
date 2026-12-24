#!/bin/bash
# GitHub 上の公開リポジトリのうち、gh-infra に未登録のものを repos.yaml と targets.txt に足す。
#   --check  何も書き換えず、登録と実際の一覧が違えば 1 で終わる (週次の検査で使う)
set -euo pipefail

CHECK=false
case "${1:-}" in
  "") ;;
  --check) CHECK=true ;;
  *) echo "Usage: sync-repos.sh [--check]" >&2; exit 2 ;;
esac

REPOS_YAML="gh-infra/y-maeda1116/repos.yaml"
TARGETS_TXT="gh-infra/targets.txt"
OWNER="y-maeda1116"

echo "=== Fetching repositories from GitHub ==="
gh_repos=$(gh repo list "$OWNER" --visibility public --no-archived -L 1000 --json name --jq '.[].name' | sort)

echo "=== Parsing ${REPOS_YAML} ==="
# 字下げ 2 つがリポジトリ。深いものはラベルや ruleset の名前
yaml_repos=$(grep -E '^  - name:' "$REPOS_YAML" | sed 's/.*name: *//' | sort)

# standalone YAML (security-base.yaml など) で個別管理するリポは
# RepositorySet (repos.yaml) に追加しない
STANDALONE_REPOS="security-base"

echo "=== Detecting new repositories ==="
new_repos=$(comm -23 <(echo "$gh_repos") <(printf '%s\n%s\n' "$yaml_repos" "$STANDALONE_REPOS" | sort -u))

if $CHECK; then
  # 登録済みなのに一覧に無いのは、アーカイブ・非公開化・削除されたか、一覧を読み切れていないとき
  missing=$(comm -13 <(echo "$gh_repos") <(printf '%s\n%s\n' "$yaml_repos" "$STANDALONE_REPOS" | sort -u))
  if [[ -z "$new_repos" && -z "$missing" ]]; then
    echo "All public repositories are registered."
    exit 0
  fi
  if [[ -n "$new_repos" ]]; then
    echo "Not registered (run ./gh-infra/sync-repos.sh):"
    echo "$new_repos"
  fi
  if [[ -n "$missing" ]]; then
    echo "Registered but not listed as public and active (remove from gh-infra/, or check the token):"
    echo "$missing"
  fi
  exit 1
fi

if [[ -z "$new_repos" ]]; then
  echo "No new repositories found. All up to date."
  exit 0
fi

echo "New repositories:"
echo "$new_repos"
echo ""

# repos.yaml の repositories セクションの最後にエントリを追加
for repo in $new_repos; do
  echo "Adding ${OWNER}/${repo} ..."

  # repos.yaml の最後の "  - name:" エントリの後に新しいエントリを追加
  # 末尾の改行を確保しつつ追記
  printf '\n  - name: %s\n' "$repo" >> "$REPOS_YAML"

  # targets.txt にも追加
  echo "${OWNER}/${repo}" >> "$TARGETS_TXT"
done

echo ""
echo "=== Sorting targets.txt ==="
sort -u -o "$TARGETS_TXT" "$TARGETS_TXT"

echo ""
echo "=== Validating ==="
if gh infra validate gh-infra/y-maeda1116/; then
  echo ""
  echo "Added $(echo "$new_repos" | wc -l | tr -d ' ') repo(s). Next steps:"
  echo "  gh infra plan gh-infra/y-maeda1116/"
  echo "  gh infra apply gh-infra/y-maeda1116/"
else
  echo "Validation failed. Reverting changes ..."
  git checkout -- "$REPOS_YAML" "$TARGETS_TXT"
  exit 1
fi

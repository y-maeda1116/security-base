#!/bin/bash
# targets.txt のリポジトリの今の設定を、gh-infra/<owner>/<repo>.yaml に書き出す
set -euo pipefail

TARGETS_TXT="gh-infra/targets.txt"
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT

count=0
failed=()
while read -r repo || [[ -n "$repo" ]]; do
  repo="${repo%$'\r'}"
  [[ -z "$repo" ]] && continue
  count=$((count + 1))

  filepath="gh-infra/${repo}.yaml"
  echo "Importing $repo -> $filepath ..."

  # 失敗したとき、エラー文で今のファイルを上書きしないよう、成功してから置き換える。
  # 1 つの失敗でほかを止めず、最後にまとめて失敗にする
  if gh infra import "$repo" > "$tmp" < /dev/null && [[ -s "$tmp" ]]; then
    mkdir -p "$(dirname "$filepath")"
    cat "$tmp" > "$filepath"
    echo "  ✓ Done."
  else
    echo "  ✗ Failed ($filepath was not changed)"
    failed+=("$repo")
  fi
done < "$TARGETS_TXT"

if [[ "$count" -eq 0 ]]; then
  echo "Error: ${TARGETS_TXT} has no repositories." >&2
  exit 1
fi
if [[ "${#failed[@]}" -gt 0 ]]; then
  echo "Error: failed to import: ${failed[*]}" >&2
  exit 1
fi

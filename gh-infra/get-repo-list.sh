#!/bin/bash
set -euo pipefail

TARGETS_TXT="gh-infra/targets.txt"

# 取得に失敗したとき、今の一覧を空にしないよう、読めてから書く
repos=$(gh repo list y-maeda1116 --visibility public --no-archived -L 1000 --json nameWithOwner --jq '.[].nameWithOwner')
if [[ -z "$repos" ]]; then
  echo "Error: no repositories returned. ${TARGETS_TXT} was not changed." >&2
  exit 1
fi
sort <<<"$repos" > "$TARGETS_TXT"

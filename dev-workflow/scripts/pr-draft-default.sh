#!/usr/bin/env bash
# pr-draft-default.sh — PR を既定で Draft にする設定（.claude/dev-workflow.json の pr_draft_default）を読む（GitHub issue #744）
#
# pr-creator の Step 1 と、hook の pr-create-check.sh が呼ぶ（読み方を 1 つにして、skill と hook の判断をずらさない）。
#
# 使い方: pr-draft-default.sh [<作業ツリーの中の dir>]（省略時は cwd）
# 出力: 1 行。true / false / unset（設定が無い）/ error（書いてあるのに読めない: JSON の誤り・真偽値でない値・読み取り権限が無い・jq が無い）
# exit: 常に 0
#
# 作業ツリーのルート → メインのチェックアウトの順に見て、最初に値のあったものを採る。メインも見るのは、設定を git から
# 外している repo では worktree にファイルが無いため

set -uo pipefail

dir="${1:-$PWD}"
top="$(git -C "$dir" rev-parse --show-toplevel 2>/dev/null)" || top="$dir"
roots=("$top")
if common="$(git -C "$dir" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)"; then
  roots+=("$(dirname "$common")")
fi

for root in "${roots[@]}"; do
  file="$root/.claude/dev-workflow.json"
  [ -e "$file" ] || continue
  # lint などの設定と共用のファイルなので、pr_draft_default が無ければ、JSON が誤っていても error にしない
  if [ -r "$file" ] && ! grep -q pr_draft_default "$file"; then continue; fi
  value="$(jq -r '.pr_draft_default | if type == "boolean" then tostring elif . == null then empty else "error" end' \
    "$file" 2>/dev/null)" || value=error
  if [ -n "$value" ]; then
    echo "$value"
    exit 0
  fi
done
echo unset

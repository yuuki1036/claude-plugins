#!/usr/bin/env bash
# PR の本文に残った gitignore されたパスを、公開前に見つける（pr-creator の Step 4.9 / GitHub issue #897）。
#
# 使い方: bash pr-body-check.sh [--allow-path] [添付のパス...] < body.md
#   --allow-path   パスそのものが変更の主題の回。パスの ng を advisory に下げる
#   添付のパス     gh pr create の --attach に渡すもの。作成時に URL へ書き換わる参照 `](<パス>)` を検査から外す
# 出力: 1 行目は BODY_CHECK=ok か BODY_CHECK=ng。続けて、ng の理由・[advisory]・[wording]（どちらも止めない）を 1 行ずつ
#   [wording]  パスを書かずに、手元にしかない文書に触れているかもしれない行。一般の語にも当たる
# exit: 0 = ok / 1 = ng / 2 = 使い方の誤り（本文が空の回を含む）か、検証できなかった（BODY_CHECK の行を出さない）
set -uo pipefail

# shellcheck source=lib/ignored-paths.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib/ignored-paths.sh" || exit 2

ALLOW_PATH=0
if [ "${1:-}" = "--allow-path" ]; then ALLOW_PATH=1; shift; fi
BODY=$(cat)
if [ -z "$BODY" ]; then
  echo "usage: pr-body-check.sh [--allow-path] [添付のパス...] < body.md  （本文が空）" >&2
  exit 2
fi
# 添付に入れ忘れた参照はローカルパスのまま公開されるので、渡されたパスだけを外す
for attached in "$@"; do
  [ -z "$attached" ] || BODY=${BODY//"]($attached)"/"](attached)"}
done

FOUND=$(ignored_paths "$BODY") || { echo "pr-body-check.sh: 本文からパスを取り出せない" >&2; exit 2; }
NG=""
ADVISORY=""
while IFS=$'\t' read -r kind path; do
  case "$kind:$ALLOW_PATH" in
    ignored:0) NG="${NG}gitignored: ${path}"$'\n' ;;
    ignored:1|maybe:*) ADVISORY="${ADVISORY}[advisory] gitignore されたパスかもしれない: ${path}"$'\n' ;;
    common:*) ADVISORY="${ADVISORY}[advisory] gitignore されることの多いパス: ${path}"$'\n' ;;
  esac
done <<<"$FOUND"

if [ -n "$NG" ]; then printf 'BODY_CHECK=ng\n%s' "$NG"; else echo "BODY_CHECK=ok"; fi
printf '%s' "$ADVISORY"
grep -nE '(knowledge|設計メモ|実装メモ|作業メモ|ローカル(の)?(メモ|ノート|ドキュメント|ファイル)|plans?/|issues?/).{0,12}(参照|に詳細|を参照|参考|see|詳しくは)' <<<"$BODY" | sed 's/^/[wording] /'
[ -z "$NG" ]

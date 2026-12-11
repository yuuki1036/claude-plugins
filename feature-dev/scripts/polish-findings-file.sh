#!/usr/bin/env bash
# polish-findings-file.sh path|clear — Phase 6.7・6.9 が self-review の `## コメント推敲提案` を comment-polish の
# `--from-findings` に渡す作業ファイル（GitHub issue #671）
#
#   path   作業ファイルの絶対パスを `FINDINGS_PATH=<path>` で出す。前の回の残りも消す
#          （Write は読んでいない既存のファイルを上書きできない）
#   clear  作業ファイルを消す。comment-polish から戻った後に呼ぶ（呼び出しが失敗した回も）
#
# パスの正本はこのスクリプト。手順にパスを書き下ろすと、1 か所だけ変えたときに clear が黙って空振りし、
# 残ったファイルが未追跡のまま Phase 6.9 の差（review-snapshot.sh は未追跡も記録する）と
# Phase 7 のコミットに入りうる。gitignore では塞げない（書く先は利用者の repo）。
# 作業ツリーの中（`.claude/`）に置くのは、外（/tmp 等）だと作業ディレクトリの外への Write が承認待ちになるため。
# 名前は code-review の self-review の作業ファイルと分ける（同じ作業ツリーで互いの提案を消さない）。
# git でないディレクトリでは cwd を起点にする。path / clear は常に exit 0（手順を止めない）。引数の誤りだけ exit 2。
set -uo pipefail

top=$(git rev-parse --show-toplevel 2>/dev/null) || top=$(pwd)
file="$top/.claude/.feature-dev-polish-findings.txt"

case "${1:-}" in
  path)
    rm -f "$file"
    mkdir -p "$top/.claude" 2>/dev/null
    echo "FINDINGS_PATH=$file"
    ;;
  clear)
    rm -f "$file"
    echo "cleared=$file"
    ;;
  *)
    echo "usage: polish-findings-file.sh path|clear" >&2
    exit 2
    ;;
esac

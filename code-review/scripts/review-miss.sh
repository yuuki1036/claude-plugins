#!/usr/bin/env bash
# review-miss.sh — レビューが見逃した指摘の原因を、残った会話の記録と git から調べる（GitHub issue #872）
#
# Usage:
#   review-miss.sh candidates --pr <N>
#   review-miss.sh trace (--pr <N> | --session <会話の ID>) (--line <path>:<行>@<ref> | --text <path>::<行の文字列>)...
#                        [--related <path>:<行>@<ref> | --related-text <path>::<文字列>]... [--keyword <語>]...
#                        [--before <指摘が付いた時刻>]
#   review-miss.sh draft --input <JSON> (--trace <trace の JSON> --finding <指摘の本文のファイル>)...
#
# 手順と出力の読み方の正本は references/miss-trace-guide.md、本体は lib/review_miss.py。
# 会話の記録・git・GitHub に書き込まない。出力には会話の記録とコードの断片が入るので、
# 外に出してよいのは draft の出力だけ。
#
# 終了コード: 0 = 答えを出した（「記録からは決まらない」を含む）/ 2 = 引数か入力の誤り /
# 3 = draft に外へ出せない語が残っている / 4 = PR の情報を取れない
set -euo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
exec python3 "$HERE/lib/review_miss.py" "$@"

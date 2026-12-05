#!/usr/bin/env bash
# refresh-pr-head.sh — review の締めの前に PR の head と会話を取り直す（GitHub issue #608）
#
# Usage:
#   refresh-pr-head.sh <PR番号> <Step 1 の headRefOid> [--context <Step 1 で保存した PR コンテキストのパス>]
#
# 締めフローは人の応答を待つので、Step 1 から数時間たつことがある。その間に著者が直しを push すると、
# Step 1 の head で出した結果のまま「まだ直っていない（re-flag）」と報告してしまう。
# このスクリプトは取り直した事実を並べるだけで、指摘の扱いは呼び出し側（closing-flow-guide `## 0`）が決める。
# Step 1 の値は書き換えない（レビュー結果も子 agent の HEAD 検証も Step 1 の head のもの）。
#
# 出力（stdout）:
#   head_refresh=same|moved|unavailable
#   head_old=<Step 1 の値> / head_new=<今の値>（unavailable の回は head_new を出さない）
#   context_refresh=updated|unavailable|skipped（--context を渡さなければ skipped）
#   ## commits / ## files   … moved の回だけ。Step 1 の head から増えたコミットと変わったファイル
#                             （`## commits` の先頭は `compare_status=<ahead|behind|diverged|identical>`。取れない回は出さない）
#   ## new-comments         … --context の回だけ。前回保存した PR コンテキストに無かった会話の行（`[<節>] <行>`。
#                             PR 情報と本文は比べない。比べる元が無い回は「（比較元が無い）」）
#   ## resolved-threads     … resolve 済みの行単位スレッド（`[#<最初のコメントの id>] <path>:<line> @<指摘者>`。
#                             スレッドが 100 件を超える PR では最後に「（先頭 100 件のみ）」を添える）
# 取れなかった節は「（取得できない）」と出す。取得の失敗では exit 0 のまま（締めフローは止めない）。
# 引数の誤りだけ exit 2。

set -euo pipefail

usage() {
  echo "Usage: $0 <PR番号> <headRefOid> [--context <path>]" >&2
  exit 2
}

[ $# -ge 2 ] || usage
PR="$1"; OLD="$2"; shift 2
CONTEXT=""
while [ $# -gt 0 ]; do
  case "$1" in
    --context) [ $# -ge 2 ] || usage; CONTEXT="$2"; shift 2 ;;
    *) usage ;;
  esac
done
case "$PR" in ''|*[!0-9]*) echo "FATAL: PR 番号は数値のみ（受領: '$PR'）" >&2; exit 2 ;; esac
# コミットの SHA（7〜64 桁の 16 進）だけを受ける。API のパスに入る値なので、ここで弾く
case "$OLD" in ''|*[!0-9a-f]*) echo "FATAL: headRefOid は 16 進のみ（受領: '$OLD'）" >&2; exit 2 ;; esac
[ "${#OLD}" -ge 7 ] && [ "${#OLD}" -le 64 ] || { echo "FATAL: headRefOid の長さが 7〜64 桁でない（受領: '$OLD'）" >&2; exit 2; }

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

echo "head_old=$OLD"
NEW=$(gh pr view "$PR" --json headRefOid -q .headRefOid 2>/dev/null || true)
case "$NEW" in
  ''|*[!0-9a-f]*) NEW="" ;;
esac
if [ -z "$NEW" ]; then
  echo "head_refresh=unavailable"
elif [ "${NEW#"$OLD"}" != "$NEW" ]; then
  # 短縮形の OLD は、今の値の先頭と一致すれば同じコミット
  echo "head_new=$NEW"
  echo "head_refresh=same"
else
  echo "head_new=$NEW"
  echo "head_refresh=moved"
fi

REPO=$(gh repo view --json nameWithOwner --jq .nameWithOwner 2>/dev/null || true)

# 会話の行を「[<節>] <行>」の形にそろえる（比べる側・出す側で同じ形を使う）。
# - PR 情報と PR 説明（本文）は捨てる。本文は著者が自由に書ける複数行なので、返信の行と同じ字面の行も
#   偽の見出しも書ける。本文の終わりは「Issue コメント」の見出しの最後の出現で決める（コメントの本文は
#   fetch-pr-context.sh が 1 行に畳んで `- [` か `  - 返信` で始めるので、見出しの行を作れるのは本文だけ）
# - 行単位コメントの `path:line` の行番号を外す。REST の `line` は head が動くと計算し直され、outdated だと
#   `original_line` に落ちるので、行番号まで比べると前からあるコメントが「増えた行」に出る
normalize_context() {
  awk '
    { lines[NR] = $0 }
    /^### Issue コメント/ { start = NR }
    END {
      if (!start) exit
      for (i = start; i <= NR; i++) {
        line = lines[i]
        if (line ~ /^### /) { sec = substr(line, 5); sub(/（.*$/, "", sec); continue }
        # 空の節の「（なし）」は、その節にコメントが付けば消えるだけで、増えた行ではない
        if (line ~ /^#/ || line ~ /^[[:space:]]*$/ || line == "（なし）") continue
        sub(/:([0-9]+|\?)\] /, "] ", line)
        print "[" sec "] " line
      }
    }' "$1"
}

# --context: 取り直して前回の保存分と比べ、増えた行を出す。比べた後は取り直した内容で置き換える
# （ドラフトの前の 2 回目の呼び出しが、1 回目より後に増えた分だけを出すため）
NEW_LINES=""
COMMENTS_STATE=""   # ok / unavailable / no-base
if [ -z "$CONTEXT" ]; then
  echo "context_refresh=skipped"
else
  # 置き換える PR コンテキストを fetch-pr-context.sh と同じ 0600 にする（既定の umask だと 0644 で作られる）
  umask 077
  TMP="${CONTEXT}.refresh.tmp"
  trap 'rm -f "$TMP" "$TMP.old" "$TMP.new"' EXIT
  if bash "$HERE/fetch-pr-context.sh" "$PR" > "$TMP" 2>/dev/null && [ -s "$TMP" ]; then
    if [ -f "$CONTEXT" ]; then
      normalize_context "$CONTEXT" > "$TMP.old"
      normalize_context "$TMP" > "$TMP.new"
      # 前回にあった行を 1 本ずつ打ち消す（並びが変わっても同じ）。集合で比べると、同じ文面の返信が
      # もう 1 本増えた回（著者が同じスレッドへ再び「修正しました」と返した）を取りこぼす。
      # NR == FNR で分けないのは、前回の側が空のとき今回の行まで前回として数えてしまうため
      NEW_LINES=$(awk 'FILENAME == ARGV[1] { c[$0]++; next } c[$0] > 0 { c[$0]--; next } { print }' "$TMP.old" "$TMP.new")
      COMMENTS_STATE=ok
    else
      # Step 1 で取れなかった回は比べる元が無い。全行を「増えた」と出すと一覧が PR 全体で埋まる
      COMMENTS_STATE=no-base
    fi
    mv "$TMP" "$CONTEXT"
    echo "context_refresh=updated"
  else
    COMMENTS_STATE=unavailable
    echo "context_refresh=unavailable"
  fi
fi

if [ -n "$NEW" ] && [ "${NEW#"$OLD"}" = "$NEW" ]; then
  COMPARE=""
  # gh api は HTTP エラーでも本文の JSON を stdout に出して exit 1 になるので、終了コードで分ける
  if [ -z "$REPO" ] || ! COMPARE=$(gh api "repos/${REPO}/compare/${OLD}...${NEW}" 2>/dev/null); then
    COMPARE=""
  fi
  # パスとメッセージの改行は空白に変える（改行入りのファイル名で `head_refresh=` などの行を差し込ませない）
  # shellcheck disable=SC2016
  CMP_JQ='"compare_status=\(.status // "?")",
    ((.commits // [])[] | "- \(.sha[0:8]) \(.commit.message | split("\n")[0] | gsub("\r"; " "))"),
    "## files",
    ((.files // [])[] | "- \(.filename | gsub("[\r\n]"; " ")) +\(.additions) -\(.deletions)")'
  echo "## commits"
  # force-push で Step 1 の head が履歴から外れた回は status が diverged / behind になる
  if [ -n "$COMPARE" ] && CMP_OUT=$(printf '%s' "$COMPARE" | jq -r "$CMP_JQ" 2>/dev/null); then
    printf '%s\n' "$CMP_OUT"
  else
    echo "（取得できない）"
    echo "## files"
    echo "（取得できない）"
  fi
fi

if [ -n "$CONTEXT" ]; then
  echo "## new-comments"
  if [ "$COMMENTS_STATE" = unavailable ]; then
    echo "（取得できない）"
  elif [ "$COMMENTS_STATE" = no-base ]; then
    echo "（比較元が無い）"
  elif [ -n "$NEW_LINES" ]; then
    printf '%s\n' "$NEW_LINES"
  else
    echo "（なし）"
  fi
fi

echo "## resolved-threads"
RESOLVED=""
OK=0
MORE=""
if [ -n "$REPO" ]; then
  # reviewThreads は先頭 100 件まで。それより多い PR は取りこぼすので、hasNextPage で印を出す。
  # owner / name は -f（文字列）で渡す。-F は数字だけの名前を Int に変えて型エラーにする
  # shellcheck disable=SC2016
  Q='query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){pullRequest(number:$number){reviewThreads(first:100){pageInfo{hasNextPage} nodes{isResolved path line comments(first:1){nodes{databaseId author{login}}}}}}}}'
  if RAW=$(gh api graphql -f owner="${REPO%%/*}" -f name="${REPO#*/}" -F number="$PR" -f query="$Q" 2>/dev/null) \
    && RESOLVED=$(printf '%s' "$RAW" | jq -r '
      .data.repository.pullRequest.reviewThreads.nodes as $n | if $n == null then error("no threads") else $n[] end |
      select(.isResolved) | (.comments.nodes[0] // {}) as $c |
      "- [#\($c.databaseId // "?")] \(.path | gsub("[\r\n]"; " ")):\(.line // "?") @\($c.author.login // "unknown")"' 2>/dev/null); then
    OK=1
    MORE=$(printf '%s' "$RAW" | jq -r '.data.repository.pullRequest.reviewThreads.pageInfo.hasNextPage' 2>/dev/null || true)
  fi
fi
if [ "$OK" -eq 0 ]; then
  echo "（取得できない）"
elif [ -n "$RESOLVED" ]; then
  printf '%s\n' "$RESOLVED"
else
  echo "（なし）"
fi
if [ "$OK" -eq 1 ] && [ "$MORE" = true ]; then
  echo "（先頭 100 件のみ）"
fi
exit 0

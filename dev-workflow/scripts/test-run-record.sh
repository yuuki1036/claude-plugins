#!/usr/bin/env bash
# test-run-record.sh — 自動テストを走らせたことを、作業ツリーごとの git dir の `claude-test-run.json` に残す。
#
# 書くのも読むのも hooks/verify-band.tsx（動作確認の帯 / GitHub issue #685）。画面の確認の記録（`.claude/verification/<branch>.md`）と
# 同じファイルにすると、後から走らせたテストの head が画面の確認の head を上書きし、確認していない画面が「最新」に見える。
#
# 使い方:
#   test-run-record.sh tree
#     今のブランチと、作業ツリーの中身（未追跡を含む。.gitignore は尊重）の tree を 1 行ずつ出す。何も残さない。
#     プラグインが .claude/ に書く状態のファイルと、10 MB を超える未追跡のファイル（ダンプなど）は含めない
#   test-run-record.sh record <branch> <tree> <pass|fail|unknown> (<道具> <対象>)...
#     tree はテストした中身。前の記録と branch・tree が同じなら、道具と対象の組ごとに結果を足す。違えば書き直す。
#     unknown は、同じ組の pass / fail を消さない（失敗の後に `| tail` を付けて流し直しても、失敗のまま）。
#     対象（行き先と引数）はコマンドの文字列なので、hash だけを残す
# exit: 0 できた / 1 できない（detached HEAD・コミットが無い・git の外） / 2 引数不正
set -uo pipefail

gd=$(git rev-parse --absolute-git-dir 2>/dev/null) || exit 1

RUNTIME=(':(top)' ':(top,exclude,glob)**/.claude/.*' ':(top,exclude,glob)**/.claude/events.jsonl'
  ':(top,exclude,glob)**/.claude/session-context.md' ':(top,exclude,glob)**/.claude/verification/**'
  ':(top,exclude,glob)**/.claude/screenshots/**' ':(top,exclude,glob)**/.claude/failure-journal/**')

print_tree() {
  local branch top objects tmp idx tree
  # 時間切れで強制終了された回の置き場は trap で消えないので、ここで片づける
  find "$gd" -maxdepth 1 -type d -name 'claude-test-run.*' -mmin +2 -exec rm -rf {} + 2>/dev/null
  branch=$(git rev-parse --abbrev-ref HEAD 2>/dev/null) || return 1
  [ "$branch" != "HEAD" ] || return 1
  top=$(git rev-parse --show-toplevel) && objects=$(git rev-parse --path-format=absolute --git-path objects) || return 1
  idx=$(git rev-parse --path-format=absolute --git-path index) || return 1
  tmp=$(mktemp -d "$gd/claude-test-run.XXXXXX") || return 1
  # shellcheck disable=SC2064
  trap "rm -rf '$tmp'" EXIT
  mkdir "$tmp/objects" || return 1
  # 一時 index で作り、本物の index を動かさない。-p で mtime を保つ（今の時刻にすると、同じ秒に同じサイズへ
  # 書き換えたファイルを stat だけで見落とす）
  if [ -f "$idx" ]; then cp -p "$idx" "$tmp/index" || return 1; fi
  # 比べるのは ID だけなので、未追跡のファイルの中身を repo の object に残さない
  export GIT_INDEX_FILE="$tmp/index" GIT_OBJECT_DIRECTORY="$tmp/objects" GIT_ALTERNATE_OBJECT_DIRECTORIES="$objects"
  git -C "$top" add -u -- "${RUNTIME[@]}" >/dev/null 2>&1 || return 1
  # `/` で終わるのは中に置いた別の repo
  git -C "$top" ls-files -z --others --exclude-standard -- "${RUNTIME[@]}" | (cd "$top" && python3 -c '
import os, sys
for p in sys.stdin.buffer.read().split(b"\0"):
    try:
        if p and not p.endswith(b"/") and os.lstat(p).st_size <= 10_000_000:
            sys.stdout.buffer.write(p + b"\0")
    except OSError:
        pass
') > "$tmp/untracked" || return 1
  git -C "$top" update-index --add -z --stdin < "$tmp/untracked" >/dev/null 2>&1 || return 1
  tree=$(git -C "$top" write-tree 2>/dev/null) || return 1
  printf '%s\n%s\n' "$branch" "$tree"
}

case "${1:-}" in
  tree) [ $# -eq 1 ] || { echo "FATAL: tree は引数を取らない" >&2; exit 2; }; print_tree; exit $? ;;
  record) shift ;;
  *) echo "FATAL: tree か record を渡す" >&2; exit 2 ;;
esac

[ $# -ge 5 ] && [ $(( ($# - 3) % 2 )) -eq 0 ] || { echo "FATAL: branch・tree・結果と、道具と対象の組が要る" >&2; exit 2; }
branch="$1"; tree="$2"; result="$3"; shift 3
case "$result" in pass|fail|unknown) ;; *) echo "FATAL: 結果は pass / fail / unknown" >&2; exit 2 ;; esac
command -v jq >/dev/null 2>&1 || { echo "FATAL: jq が要る" >&2; exit 1; }

pairs=()
while [ $# -gt 0 ]; do
  pairs+=("$1" "$(printf '%s' "$2" | git hash-object --stdin | cut -c1-12)")
  shift 2
done

out="$gd/claude-test-run.json"
old=$(jq -c --arg b "$branch" --arg t "$tree" \
  'if .schema == 1 and .branch == $b and .tree == $t and (.runs | type) == "array" then .runs else [] end' "$out" 2>/dev/null) || old=""
[ -n "$old" ] || old='[]'
tmp=$(mktemp "$gd/claude-test-run.XXXXXX") || exit 1
trap 'rm -f "$tmp"' EXIT
# 道具の名前はコマンドから取った値なので、引数で渡す（jq の式に混ぜない）。20 件で切るときは失敗を後ろに寄せて残す
jq -n --arg branch "$branch" --arg tree "$tree" --arg result "$result" --argjson old "$old" \
  --arg at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  '$ARGS.positional as $a
   | [range(0; $a | length; 2) as $i | {tool: $a[$i], target: $a[$i + 1], result: $result}] as $new
   | ($new | map(select({tool, target} as $n
       | $result != "unknown" or (any($old[]; {tool, target} == $n and .result != "unknown") | not)))) as $new
   | [$old[] | select({tool, target} as $o | any($new[]; {tool, target} == $o) | not)] + $new
   | {schema: 1, branch: $branch, tree: $tree, at: $at, runs: (if length > 20 then sort_by(.result == "fail")[-20:] else . end)}' \
  --args "${pairs[@]}" > "$tmp" && mv "$tmp" "$out" || exit 1

#!/usr/bin/env bash
# review-guide の読み順を記録する（GitHub issue #274 の続き / guide-diff mod の入力）
#
# review-guide を PR 前（base モード）で回した後、editor に移らずタスクの diff だけを読み順に送れるように、
# 読み順と比較先（分岐点のコミット）を作業ツリーごとの git dir に 1 ファイルで残す。読むのは code-review の
# mod（hooks/guide-diff.tsx の `/guide-diff`）で、mods が無い環境ではこのファイルは読まれないだけで害はない。
#
# 使い方:
#   guide-order.sh --diff-base <commit> --base <branch> [--source arg|reflog|default] \
#     --read <path>... [--skim <path>...] [--skip <path>...]
#   （--read / --skim / --skip の後ろのパスは、次の -- オプションまでその群に入る。--read は実装の流れ順）
#   guide-order.sh --close
#     読み合わせの締めで、記録の tree から今までの差分（ファイル数・行数）と今の tree を `walkthrough` に足す。
#     帯（hooks/review-state.tsx）が「読み合わせで入れた変更」を出す（GitHub issue #685）。今のブランチの記録が
#     無い・tree を持たない記録なら、何も書かずに exit 1
# 出力: `guide_order=<書いたファイルの絶対パス>`（--close は `walkthrough=<足した数の JSON>`。guide-diff の mod が
# 「読み順を記録した」と読まないように分ける）。引数の誤り・比較先が commit でない・git でないときは exit 2
set -uo pipefail

command -v jq >/dev/null 2>&1 || { echo "FATAL: jq が要る（記録の JSON を組む）" >&2; exit 2; }

# shellcheck source=lib/review-paths.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/review-paths.sh"

# プラグインが .claude/ に書く状態のファイルは、読み合わせで入れた変更に数えない
NOT_STATE=(':(top)' ':(top,exclude,glob)**/.claude/.*' ':(top,exclude,glob)**/.claude/events.jsonl'
  ':(top,exclude,glob)**/.claude/session-context.md' ':(top,exclude,glob)**/.claude/verification/**'
  ':(top,exclude,glob)**/.claude/screenshots/**' ':(top,exclude,glob)**/.claude/failure-journal/**')

# 未追跡のファイルの一覧（NUL 区切り・toplevel からの相対）
list_untracked() {
  git -C "$(git rev-parse --show-toplevel)" ls-files -z --others --exclude-standard -- "${NOT_STATE[@]}"
}

# <tree> に、ガイドの後に作った未追跡のファイルを足した tree を出す（close_walkthrough の top と out を使う）
tree_with_new_files() {
  local idx rc=1
  idx=$(mktemp -d "$gd/cr-walkthrough.XXXXXX") || return 1
  # `/` で終わるのは中に置いた別の repo
  GIT_INDEX_FILE="$idx/index" git read-tree "$1" \
    && list_untracked | jq -Rsj --slurpfile rec "$out" '
      ($rec[0].untracked // [] | map({key: ., value: true}) | from_entries) as $old
      | split("\u0000")[] | select(. != "" and (endswith("/") | not) and ($old[.] | not)) + "\u0000"' > "$idx/new" \
    && GIT_INDEX_FILE="$idx/index" git -C "$top" update-index --add -z --stdin < "$idx/new" \
    && GIT_INDEX_FILE="$idx/index" git write-tree && rc=0
  rm -rf "$idx"
  return $rc
}

close_walkthrough() {
  local gd out branch top start tree now stat tmp
  gd=$(git rev-parse --absolute-git-dir 2>/dev/null) || { echo "FATAL: git の作業ツリーではない" >&2; return 2; }
  out="$gd/claude-review-guide.json"
  branch=$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo "")
  start=$(jq -r --arg b "$branch" 'select(.schema == 1 and .branch == $b) | .tree // ""' "$out" 2>/dev/null) || start=""
  if [ -z "$start" ]; then
    echo "WARN: このブランチの読み順の記録が無いか tree を持たないので、読み合わせの変更を記録しない" >&2; return 1
  fi
  top=$(git rev-parse --show-toplevel) || return 2
  tree=$(review_snapshot_tree tracked) || { echo "WARN: 今の tree を作れなかった" >&2; return 1; }
  # 新しく作って未追跡のままのファイルも数える。ガイドの時点で未追跡だったファイルは、後で git add しただけでも
  # 全行が追加に見えるので除く。バイナリの行数（`-`）は 0 と数える
  now=$(tree_with_new_files "$tree") || { echo "WARN: 今の tree を作れなかった" >&2; return 1; }
  stat=$(git -C "$top" diff --numstat -z --no-renames "$start" "$now" -- "${NOT_STATE[@]}" | jq -cRs --slurpfile rec "$out" '
    ($rec[0].untracked // []) as $skip
    | split("\u0000") | map(select(. != "") | split("\t") | {a: .[0], d: .[1], p: (.[2:] | join("\t"))})
    | map(select(.p as $p | $skip | index($p) | not))
    | {files: length, added: (map(.a | tonumber? // 0) | add // 0), deleted: (map(.d | tonumber? // 0) | add // 0)}') \
    || { echo "WARN: 記録の tree と比べられなかった" >&2; return 1; }
  tmp=$(mktemp "$gd/.claude-review-guide.XXXXXX") || return 2
  # tree_added は、新しく作ったファイルを git add した後に比べる tree（未追跡の間は tree と比べる）
  if jq --argjson stat "$stat" --arg tree "$tree" --arg added "$now" --arg closed "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    '.walkthrough = $stat + {tree: $tree, tree_added: $added, closed_at: $closed}' "$out" > "$tmp" && mv "$tmp" "$out"; then
    echo "walkthrough=$stat"
    return 0
  fi
  rm -f "$tmp"
  echo "FATAL: 書き込めない: $out" >&2
  return 2
}

if [ "${1:-}" = "--close" ]; then
  [ $# -eq 1 ] || { echo "FATAL: --close はほかの引数と一緒に使わない" >&2; exit 2; }
  close_walkthrough
  exit $?
fi

diff_base=""; base=""; source="unknown"; group=""
files_json='[]'
while [ $# -gt 0 ]; do
  case "$1" in
    --diff-base) [ $# -ge 2 ] || { echo "FATAL: --diff-base に値が要る" >&2; exit 2; }; diff_base="$2"; shift 2 ;;
    --base)      [ $# -ge 2 ] || { echo "FATAL: --base に値が要る" >&2; exit 2; }; base="$2"; shift 2 ;;
    --source)    [ $# -ge 2 ] || { echo "FATAL: --source に値が要る" >&2; exit 2; }; source="$2"; shift 2 ;;
    --read)  group="read"; shift ;;
    --skim)  group="skim"; shift ;;
    --skip)  group="skip"; shift ;;
    --*) echo "FATAL: 未知の引数: $1" >&2; exit 2 ;;
    *)
      if [ -z "$group" ]; then
        echo "FATAL: パスの前に --read / --skim / --skip のどれかを置く: $1" >&2; exit 2
      fi
      # パスは外部入力（ブランチの中身が決める）なので jq に --arg で渡す
      files_json=$(jq -c --arg p "$1" --arg g "$group" '. + [{path: $p, group: $g}]' <<< "$files_json")
      shift ;;
  esac
done

if [ -z "$diff_base" ] || [ -z "$base" ]; then
  echo "FATAL: --diff-base と --base は必須" >&2; exit 2
fi
if [ "$(jq 'length' <<< "$files_json")" = "0" ]; then
  echo "FATAL: ファイルが 1 つも無い（--read で精読のファイルを渡す）" >&2; exit 2
fi
gd=$(git rev-parse --absolute-git-dir 2>/dev/null) || { echo "FATAL: git の作業ツリーではない" >&2; exit 2; }
commit=$(git rev-parse --verify -q "${diff_base}^{commit}") || { echo "FATAL: 比較先が commit として解決できない: ${diff_base}" >&2; exit 2; }
head=$(git rev-parse -q --verify HEAD 2>/dev/null || echo "")
branch=$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo "")
# 作業中の帯（hooks/review-state.tsx）が「回した後に変更があるか」を見る tree。追跡しているファイルの今の中身で、
# 未コミットの変更も入る（head だけでは、ガイドを作った後の未コミットの編集が分からない / GitHub issue #574）。作れなければ空
tree=$(review_snapshot_tree tracked 2>/dev/null) || tree=""

out="$gd/claude-review-guide.json"
tmp=$(mktemp "$gd/.claude-review-guide.XXXXXX") || { echo "FATAL: 書き込めない: $gd" >&2; exit 2; }
trap 'rm -f "$tmp"' EXIT
# untracked は --close が差し引く、ガイドの前からあった未追跡のファイル（引数で渡すと、数が多いとき長さの上限を超える）
list_untracked | jq -Rs --arg base "$base" --arg source "$source" --arg diff_base "$commit" --arg head "$head" \
  --arg branch "$branch" --arg tree "$tree" \
  --arg created "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --argjson files "$files_json" \
  '{schema: 1, base_branch: $base, base_source: $source, diff_base: $diff_base, head: $head,
    branch: $branch, tree: $tree, created_at: $created, untracked: (split("\u0000") | map(select(. != ""))), files: $files}' > "$tmp" && mv "$tmp" "$out" || { echo "FATAL: 書き込めない: $out" >&2; exit 2; }
echo "guide_order=$out"
exit 0

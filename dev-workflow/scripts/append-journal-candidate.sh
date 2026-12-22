#!/usr/bin/env bash
# append-journal-candidate.sh — diagnose が特定した過去の原因を、failure-journal の候補として 1 行書く
#
# usage: append-journal-candidate.sh <原因の commit> <何をどう間違えたか 1 行>
# 候補の ts は commit の日時、summary の末尾は（由来 <短縮 sha>）。
# exit 0 書いた / 1 書かなかった（理由は stderr） / 2 引数不正
set -euo pipefail

skip() {
  printf '候補を書きませんでした: %s\n' "$1" >&2
  exit 1
}

if [ $# -ne 2 ] || [ -z "$1" ] || [ -z "$2" ]; then
  printf 'usage: append-journal-candidate.sh <原因の commit> <何をどう間違えたか 1 行>\n' >&2
  exit 2
fi
command -v jq >/dev/null 2>&1 || skip "jq が見つかりません"

# git hook の中などから起動されると、GIT_DIR などの変数が cwd より優先され、作業ツリーの根を取り違える
unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE GIT_PREFIX

# rev-parse --verify は ^ 付きも通すので、先に止める
case "$1" in ^*) skip "^ 付きの commit は使えません: $1" ;; esac
commit="$(git rev-parse --verify --quiet "$1^{commit}")" || skip "commit を解決できません: $1"
git log -1 --no-show-signature --format=%B "$commit" | grep -i '^Co-Authored-By: Claude' >/dev/null \
  || skip "Claude の trailer がありません: $1"

has_records() {
  [ -s "$1/journal.jsonl" ] || [ -s "$1/remediations.jsonl" ] || [ -s "$1/splits.jsonl" ]
}

# 書く台帳の選び方は、failure-journal の scripts/lib/paths.sh（fj_write_dir）に合わせる: linked worktree では
# メインのチェックアウト側を先に選び、それ以外では今の dir を先に選ぶ
dirs=()
common="$(git rev-parse --path-format=absolute --git-common-dir)"
if [ "$(git rev-parse --path-format=absolute --git-dir)" != "$common" ]; then
  # git worktree list の先頭は使わない: submodule では git dir が、proj/.git に置いた bare repo では
  # 作業ツリーでない proj が出る
  main="$(git -C "$common" rev-parse --show-toplevel 2>/dev/null || true)"
  if [ -z "$main" ] && [ "${common##*/}" = .git ] \
    && [ "$(git -C "$common" rev-parse --is-bare-repository)" = false ]; then
    main="${common%/*}"
  fi
  if [ -n "$main" ]; then
    root="$main/.claude/failure-journal"
    sub="$main/$(git rev-parse --show-prefix).claude/failure-journal"
    if has_records "$sub" || { [ -s "$sub/candidates.jsonl" ] && ! has_records "$root"; }; then
      dirs+=("$sub")
    fi
    dirs+=("$root")
  fi
fi
# bare repo を入れ物にした構成では、作業ツリーの外から呼ばれることがある
top="$(git rev-parse --show-toplevel 2>/dev/null || printf '%s' "$PWD")"
dirs+=("$PWD/.claude/failure-journal" "$top/.claude/failure-journal")

out=""
installed=""
for dir in "${dirs[@]}"; do
  if [ -e "$dir/candidates.jsonl" ]; then
    installed=1
    if [ -w "$dir/candidates.jsonl" ]; then
      out="$dir/candidates.jsonl"
      break
    fi
  fi
done
[ -n "$installed" ] || skip "failure-journal の台帳がありません（未導入）"
if [ -z "$out" ]; then
  # sandbox などでメイン側に書けない環境。cwd はセッションの途中で動くので、fj_write_dir と違い、作業ツリーの根に作る
  out="$top/.claude/failure-journal/candidates.jsonl"
  { mkdir -p "${out%/*}" && : >> "$out"; } 2>/dev/null || skip "書ける台帳がありません"
fi

# --no-show-signature: log.showSignature=true だと、署名の検証結果が日付より前に出て ts が壊れる。
# ts は UTC・Z 終端にそろえる（failure-journal の retro-aggregate.sh が文字列で比べる）
jq -nc --argjson t "$(git log -1 --no-show-signature --format=%at "$commit")" \
  --arg s "$2（由来 $(git rev-parse --short "$commit")）" \
  '{ts:($t|todate),summary:$s,verdict:null}' >> "$out"

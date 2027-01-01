#!/usr/bin/env bash
# 取り込んだ main の変更を、修正と見分ける（正本）。prior-fixes.sh（push の前の判定）と triage-signals.sh
# （`--since` の delta）が source する。別々に計算すると、push の前に数える行と見直す範囲が食い違う（GitHub issue #868）

# 取り込んだ変更を「main の分」とみなす ref。手元の main はまだ push していないコミットを含みうるので、
# リモートの既定ブランチだけを見る
main_ref() {
  local ref
  for ref in "$(git symbolic-ref -q refs/remotes/origin/HEAD 2>/dev/null)" refs/remotes/origin/main refs/remotes/origin/master; do
    if [ -n "$ref" ] && git rev-parse -q --verify "${ref}^{commit}" >/dev/null 2>&1; then
      printf '%s' "$ref"
      return 0
    fi
  done
  return 1
}

# <その時の HEAD> と今の HEAD が、それぞれどこまで main を取り込んでいるかを `<前> <今>` で出す。
# 1 つに決められなければ 1 を返す
main_range() {
  local main old new
  if [ -z "$1" ] || ! main=$(main_ref); then
    return 1
  fi
  old=$(git merge-base --all "$1" "$main" 2>/dev/null) || return 1
  new=$(git merge-base --all HEAD "$main" 2>/dev/null) || return 1
  # 分岐点が複数ある履歴は値が 2 行になる
  case "$old$new" in *$'\n'*) return 1 ;; esac
  printf '%s %s' "$old" "$new"
}

# <合わせた tree> のうち、<commit> と <main> のマージで衝突したファイルだけを <tree> の中身に戻した tree を出す。
# 衝突したファイルが <tree> にも分岐点にも無ければ 1 を返す。main が名前を変えた回と、ファイルとディレクトリが同じ名前で
# ぶつかった回（git が別名の `foo~<commit>` で報告する）で、戻すべき元の名前が分からない
restore_conflicted() {
  local merged="$1" own="$2" commit="$3" main="$4" idx tree="" zero p known=1
  idx=$(mktemp "$(git rev-parse --absolute-git-dir)/cr-merged-index.XXXXXX") || return 1
  # 空のファイルは index として読めない
  rm -f "$idx"
  zero=$(printf '%0*d' "${#merged}" 0)
  # --name-only はカレントディレクトリからの相対パスを出すので、ルートで走らせる
  { git -C "$(git rev-parse --show-toplevel)" merge-tree --write-tree --name-only --no-messages -z "$commit" "$main" \
    2>/dev/null || true; } > "$idx.names"
  if {
      IFS= read -r -d '' p || true  # 1 件目は tree の ID
      while IFS= read -r -d '' p; do
        if [ -z "$(for tree in "$own" "$commit^"; do
          git --literal-pathspecs ls-tree --full-tree "$tree" -- "$p"
        done)" ]; then
          known=0
          break
        fi
        printf '0 %s\t%s\0' "$zero" "$p"
        git --literal-pathspecs ls-tree -r -z --full-tree "$own" -- "$p"
      done
      [ "$known" = 1 ]
    } < "$idx.names" > "$idx.info" \
    && GIT_INDEX_FILE="$idx" git read-tree "$merged" 2>/dev/null \
    && GIT_INDEX_FILE="$idx" git update-index -z --index-info < "$idx.info" 2>/dev/null; then
    tree=$(GIT_INDEX_FILE="$idx" git write-tree 2>/dev/null) || tree=""
  else
    tree=""
  fi
  rm -f "$idx" "$idx.names" "$idx.info"
  [ -n "$tree" ] && printf '%s' "$tree"
}

# <tree> に、<その時の HEAD> より後に取り込んだ main を合わせた tree を出す。取り込んでいなければ <tree> のまま。
# main の分を決められなければ 1 を返す。中身どうしの衝突は目印の行が入った tree になり、直した行は差に残る。
# 変更と削除の衝突は目印が入らず、自分の側を残すと差に出ない。3 つ目の引数で衝突した回の扱いを変えられる:
#   clean = 1 を返す / own = 衝突したファイルだけ <tree> の中身に戻す（main の分も差に出る）
with_merged_main() {
  local range old new commit out rc
  range=$(main_range "$2") || return 1
  old=${range% *}
  new=${range#* }
  if [ "$old" = "$new" ]; then
    printf '%s' "$1"
    return 0
  fi
  # 古い main の上へ作り直したブランチ。取り込んだのではなく減っているので、合わせられない
  git merge-base --is-ancestor "$old" "$new" 2>/dev/null || return 1
  # merge-tree の --merge-base に tree を渡せるかは git の版による。親を付けた commit にして、分岐点は git に引かせる
  commit=$(GIT_AUTHOR_NAME=x GIT_AUTHOR_EMAIL=x GIT_COMMITTER_NAME=x GIT_COMMITTER_EMAIL=x \
    git commit-tree "$1" -p "$old" -m prior-fixes 2>/dev/null) || return 1
  # 0 = 衝突なし / 1 = 衝突あり。どちらも 1 行目が tree。ほかの値は失敗（--write-tree の無い古い git を含む）
  out=$(git merge-tree --write-tree "$commit" "$new" 2>/dev/null) && rc=0 || rc=$?
  if [ "$rc" -gt 1 ]; then
    return 1
  fi
  if [ "$rc" = 1 ] && [ "${3:-}" = clean ]; then
    return 1
  fi
  out=${out%%$'\n'*}
  git cat-file -e "${out}^{tree}" 2>/dev/null || return 1
  if [ "$rc" = 1 ] && [ "${3:-}" = own ]; then
    out=$(restore_conflicted "$out" "$1" "$commit" "$new") || return 1
  fi
  printf '%s' "$out"
}

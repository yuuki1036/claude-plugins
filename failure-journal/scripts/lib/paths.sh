#!/usr/bin/env bash
# paths.sh — 台帳・memory・transcript の置き場の導出（source して使う）
#
# このプラグインの中では、導出はここだけに置く。スクリプトごとに根の選び方が違うと、worktree で古い複製を
# 集計して「再発なし」と読める出力になり（GitHub issue #727）、slug の規則が違うと、実在しない置き場を
# 探して「0 件」に化ける（#629）。
# 読む側（retro と照会）は fj_journal_dir、セッション中に書く側（SessionStart hook・自己申告・log-failure）は
# fj_write_dir を使う。retro の書き戻しは、読んだ台帳（fj_journal_dir）に行う。
# fj_write_dir の決め方を変えたら、dev-workflow の scripts/append-journal-candidate.sh が自前で持つ決め方も直す。
# fj_write_dir 以外は jq を使うことがあるので、呼ぶ側が先に jq の有無を確かめる。

# セッションの dir。CLAUDE_PROJECT_DIR が無い環境では今の cwd なので、cd した後に呼ぶとずれる
_fj_start_dir() {
  printf '%s\n' "${CLAUDE_PROJECT_DIR:-$PWD}"
}

# git hook の中などから起動されると、GIT_DIR などの変数が -C より優先され、git dir の中を作業ツリーの根と答える
_fj_git() (
  unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE GIT_PREFIX
  git "$@"
)

_fj_common_dir() {
  _fj_git -C "$1" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true
}

# linked worktree で始めたセッションの common dir。それ以外は空
_fj_linked_common_dir() {
  local start gitdir common
  start="$(_fj_start_dir)"
  gitdir="$(_fj_git -C "$start" rev-parse --path-format=absolute --git-dir 2>/dev/null || true)"
  common="$(_fj_common_dir "$start")"
  if [ "$gitdir" != "$common" ]; then
    printf '%s\n' "$common"
  fi
}

# common dir（$1）からメインのチェックアウトの根を引く。引けなければ何も出さない。
# submodule は core.worktree が作業ツリーを指す。bare repo にはメインの作業ツリーが無く、
# --separate-git-dir の repo では git に作業ツリーの場所が残らない（その git dir の名前が .git だと、
# 通常のチェックアウトと見分けられず、無関係な親を返す）
_fj_main_of() {
  local common="$1"
  if _fj_git -C "$common" rev-parse --show-toplevel 2>/dev/null; then
    return 0
  fi
  if [ "$(basename "$common")" = .git ] \
    && [ "$(_fj_git -C "$common" rev-parse --is-bare-repository 2>/dev/null)" = false ]; then
    dirname "$common"
  fi
}

# メインのチェックアウトの根。引けなければ、今の作業ツリーの根（git の外ではセッションの dir）
fj_main_root() {
  local start common main=""
  start="$(_fj_start_dir)"
  common="$(_fj_linked_common_dir)"
  if [ -n "$common" ]; then
    main="$(_fj_main_of "$common")"
  fi
  if [ -z "$main" ]; then
    main="$(_fj_git -C "$start" rev-parse --show-toplevel 2>/dev/null || printf '%s' "$start")"
  fi
  printf '%s\n' "$main"
}

# メインを引けない worktree（--separate-git-dir）では、古い複製を読んでいても出力から分からないので知らせる。
# bare repo にはメインの台帳が無いので対象外
_fj_warn_unknown_main() {
  local common
  common="$(_fj_linked_common_dir)"
  if [ -n "$common" ] && [ -z "$(_fj_main_of "$common")" ] \
    && [ "$(_fj_git -C "$common" rev-parse --is-bare-repository 2>/dev/null)" = false ]; then
    printf '警告: メインのチェックアウトを特定できないので、この worktree の台帳を使います（%s）\n' "$common" >&2
  fi
}

# $2 の dir に、$3 以降の名前の台帳が 1 つでもあるか（$1 は test の -s か -f）。dir の有無では決めない:
# memory-feedback.sh mark がメイン側に memory-reviews.jsonl だけの dir を作ると、
# retro の途中で読む台帳が空のメイン側に切り替わる
_fj_has_ledger() {
  local flag="$1" dir="$2" name
  shift 2
  for name in "$@"; do
    if test "$flag" "${dir}/${name}.jsonl"; then
      return 0
    fi
  done
  return 1
}

# $2 の dir の台帳 $3（journal・candidates・remediations・splits）の行のうち、$1 の dir の同じ台帳に無いものの数。
# candidates は retro が verdict を書き足すので、ts と summary で比べ、レビュー済みの行は数えない。
# 読めないファイルがあれば 0 以外で終わる
_fj_count_missing() {
  local seen="$1/$3.jsonl"
  [ -e "$seen" ] || seen=/dev/null
  jq -nR --arg name "$3" --rawfile seen "$seen" '
    def row: fromjson? // .;
    def key: row | if $name == "candidates" and type == "object" then [.ts, .summary] else . end | tojson;
    def reviewed: $name == "candidates" and (row | type == "object" and .verdict != null);
    (reduce ($seen | split("\n")[] | select(test("[^[:space:]]"))) as $line ({}; .[$line | key] = true)) as $keys
    | [inputs | select(test("[^[:space:]]")) | select(reviewed | not) | select($keys[key] | not)]
    | length' "$2/$3.jsonl" 2>/dev/null
}

# 台帳の置き場の候補。先に見る順に 1 行ずつ出す（同じ dir が 2 度出ることがある）。
# メイン側を先に見る。repo のサブディレクトリで始めたセッションはそこに台帳を持つので、根より同じ位置が先
_fj_journal_candidates() {
  local start main prefix top
  start="$(_fj_start_dir)"
  main="$(fj_main_root)"
  prefix="$(_fj_git -C "$start" rev-parse --show-prefix 2>/dev/null || true)"
  top="$(_fj_git -C "$start" rev-parse --show-toplevel 2>/dev/null || printf '%s' "$start")"
  printf '%s/.claude/failure-journal\n' "${main}${prefix:+/${prefix%/}}" "$main" "$start" "$top"
}

# 選んだ置き場（$1）のほかの候補の台帳（$2 以降の名前）に、選んだ側に無い行があれば知らせる。
# 黙っていると、読まなかった記録や分割宣言が「再発なし」「分割なし」に化ける。
# 選んだ側にもある行は、worktree を作るときに台帳ごと複製されたものがあるので数えない
_fj_warn_unread() {
  local chosen="$1" dir other name lines detail
  shift
  local -a warned
  warned=("$chosen")
  while IFS= read -r dir; do
    for other in "${warned[@]}"; do
      if [ "$dir" = "$other" ] || [ "$dir" -ef "$other" ]; then
        continue 2
      fi
    done
    warned+=("$dir")
    detail=""
    for name in "$@"; do
      if [ -s "${dir}/${name}.jsonl" ]; then
        lines="$(_fj_count_missing "$chosen" "$dir" "$name")" || lines="読めない"
        if [ "$lines" != 0 ]; then
          detail="${detail} ${name}=${lines}"
        fi
      fi
    done
    if [ -n "$detail" ]; then
      printf '警告: 読まなかった台帳に行があります: %s（%s）\n' "$dir" "${detail# }" >&2
    fi
  done < <(_fj_journal_candidates)
}

# 選んだ置き場（$1）のほかの候補に、選んだ側に無い分割宣言があるか（読めない場合も、あるとみなす）
fj_has_unread_splits() {
  local dir lines
  while IFS= read -r dir; do
    if [ -s "${dir}/splits.jsonl" ]; then
      lines="$(_fj_count_missing "$1" "$dir" splits)" || return 0
      if [ "$lines" != 0 ]; then
        return 0
      fi
    fi
  done < <(_fj_journal_candidates)
  return 1
}

# 読む台帳の置き場。引数は、読まなかった行を警告する台帳の名前（省略時は 4 つ全部）。
# 記録のある台帳、候補だけの台帳、空の台帳の順に選ぶ: ファイルの有無だけで選ぶと、
# SessionStart hook が作る空の台帳や、そこに自己申告が 1 行入っただけの台帳が、記録のある台帳を隠す
fj_journal_dir() {
  local dir rank chosen
  [ $# -gt 0 ] || set -- journal candidates remediations splits
  _fj_warn_unknown_main
  chosen="$(_fj_start_dir)/.claude/failure-journal"
  for rank in records candidates empty; do
    while IFS= read -r dir; do
      case "$rank" in
        records)    _fj_has_ledger -s "$dir" journal remediations splits || continue ;;
        candidates) _fj_has_ledger -s "$dir" candidates || continue ;;
        empty)      _fj_has_ledger -f "$dir" journal candidates remediations splits || continue ;;
      esac
      chosen="$dir"
      break 2
    done < <(_fj_journal_candidates)
  done
  _fj_warn_unread "$chosen" "$@"
  printf '%s\n' "$chosen"
}

# $1 の dir に 4 つの台帳を用意し、セッション中に書く 2 つ（journal・candidates）を追記で開けるかを返す。
# 還流と分割の台帳は、開けなくてもセッション中の記録を止めない。
# > で作ると、ほかの worktree のセッションが同時に追記した行を消しうる
_fj_open_ledgers() {
  local name
  mkdir -p "$1" 2>/dev/null || return 1
  for name in remediations splits; do
    { : >> "$1/${name}.jsonl"; } 2>/dev/null || true
  done
  for name in journal candidates; do
    { : >> "$1/${name}.jsonl"; } 2>/dev/null || return 1
  done
}

# セッション中に書く台帳の置き場（無ければ作る）。linked worktree ではメイン側に書く: worktree の側の行は、
# worktree を消すと失われ、メインで回す retro にも入らない（GitHub issue #751）。
# メイン側の同じ位置のサブディレクトリは、記録があるか、候補があって根に記録が無いときだけ使う（fj_journal_dir が
# メイン側の 2 つから選ぶ順に合わせる。worktree の側にだけ記録があると、読む側だけがそちらを選ぶ）。
# メインを引けないか、台帳を開けなければ、セッションの dir に書く
fj_write_dir() {
  local start common prefix root dir main=""
  start="$(_fj_start_dir)"
  common="$(_fj_linked_common_dir)"
  if [ -n "$common" ]; then
    main="$(_fj_main_of "$common")"
  fi
  if [ -n "$main" ]; then
    prefix="$(_fj_git -C "$start" rev-parse --show-prefix 2>/dev/null || true)"
    root="${main}/.claude/failure-journal"
    dir="${main}/${prefix}.claude/failure-journal"
    if ! _fj_has_ledger -s "$dir" journal remediations splits \
      && { ! _fj_has_ledger -s "$dir" candidates || _fj_has_ledger -s "$root" journal remediations splits; }; then
      dir="$root"
    fi
    if _fj_open_ledgers "$dir"; then
      printf '%s\n' "$dir"
      return 0
    fi
  fi
  dir="${start}/.claude/failure-journal"
  _fj_open_ledgers "$dir" || return 1
  printf '%s\n' "$dir"
}

# ~/.claude/projects/ の下の dir 名。英数字以外を、UTF-16 の 1 単位につき 1 個の - に置き換える
# （CC 2.1.354 の実測: 日本語 1 文字は 1 個、絵文字は 2 個。LC_ALL を C と en_US.UTF-8 に変えても同じ）。
# sed の文字クラスはロケールで 1 文字の数え方が変わるので、常に UTF-8 で読む jq で数える。
# CC と揃えていない点: 200 字を超える slug（CC は 200 字で切り、末尾にハッシュを付ける）と、
# 濁点を分けて持つ NFD のパス（CC は NFC にまとめてから数える）
fj_slug() {
  jq -nr --arg path "$1" '
    $path | explode
    | map(if (. >= 48 and . <= 57) or (. >= 65 and . <= 90) or (. >= 97 and . <= 122) then .
          elif . > 65535 then 45, 45
          else 45 end)
    | implode'
}

# Claude Code が memory の slug の元にする dir。同じ repo の worktree どうしは同じ dir になる。worktree では、
# common dir が .git という名前ならその親、それ以外（bare repo・submodule・--separate-git-dir）は common dir 自身
# （CC 2.1.354 の実測）。submodule の worktree では、submodule のチェックアウトの memory と別になる
_fj_memory_root() {
  local common
  common="$(_fj_linked_common_dir)"
  if [ -z "$common" ]; then
    fj_main_root
  elif [ "$(basename "$common")" = .git ]; then
    dirname "$common"
  else
    printf '%s\n' "$common"
  fi
}

fj_memory_dir() {
  printf '%s/.claude/projects/%s/memory\n' "$HOME" "$(fj_slug "$(_fj_memory_root)")"
}

# memory のレビュー記録の置き場。worktree ごとに分かれると、見せ済みの feedback が別の worktree で毎回出るので、
# メインの根に置き、引けなければ _fj_memory_root（worktree どうしで共有される）に置く
fj_reviews_dir() {
  local common root=""
  common="$(_fj_linked_common_dir)"
  if [ -n "$common" ]; then
    root="$(_fj_main_of "$common")"
  fi
  if [ -z "$root" ]; then
    root="$(_fj_memory_root)"
  fi
  printf '%s/.claude/failure-journal\n' "$root"
}

# transcript は、セッションを始めた dir（worktree ならその worktree）の slug に置かれる
fj_transcript_dir() {
  printf '%s/.claude/projects/%s\n' "$HOME" "$(fj_slug "$(_fj_start_dir)")"
}

#!/usr/bin/env bash
# prior-fixes.sh — 前回の self-review の Step 7 で直した指摘を記録し、次の self-review で照合する（GitHub issue #298）
#
# Usage:
#   prior-fixes.sh record   # stdin: [{"file": ..., "line": ..., "focus": ..., "title": ...}, ...]（self-review Step 7。
#                           # 一部だけ直した指摘は任意の欄 "remaining": ["<残った問題> — <理由>"] を足す / GitHub issue #755）
#   prior-fixes.sh match    # 記録のうち今回の diff に入った分と直し残しを `## prior-fixes` で出す（Step 1。triage-signals.sh の後）
#   prior-fixes.sh match --extra <path>   # self-review の `--prior-findings` の分も合わせて出す（GitHub issue #313）
#   prior-fixes.sh clear    # 今回の diff に入った分を記録から消す（publish-review-event.sh が呼ぶ。直し残しは残す）
#   prior-fixes.sh before-fix [--since <tree>]   # Step 7 が直す前の作業ツリーを記録する（GitHub issue #446）
#   prior-fixes.sh after-fix  # 直した後に、レビューを通していない行と回し直しの回数を出す
#   prior-fixes.sh review-started [--since <tree>] [--staged] [--over-limit]  # self-review の Step 1。直した後の見直しが
#                           # 始まったら記録する。回し直しの上限に達していれば、記録せずに `review_started=limit` を出す
#   prior-fixes.sh review-started --check ...  # 上限に達しているかだけを確かめ、記録しない（Step 1 の最初）
#   prior-fixes.sh push-check     # push の前に、見直していない修正があるかを出す（hook の unreviewed-fix-guard.sh が呼ぶ）
#   prior-fixes.sh rerun-state [--since <tree>] [--mark]  # publish が payload の `rerun` に載せる値を出す
#
# 記録は作業ツリー単位（`review_path priorfix`）なので、次のセッションの self-review からも読める。
# match は triage-signals.sh が書いた diff（`review_path diff`）を読む。record / match / clear の本体は
# lib/prior_fixes.py で、before-fix / after-fix はこのファイルの中に書いている。
# `--extra` の分は記録に書かず、clear でも消さない（呼び出し元が毎回渡す）。
#
# before-fix / after-fix（GitHub issue #446）: Step 7 の修正は再レビューを通らない。回し直すたびに新しい指摘を
# 直すので、回し直しが収まらなかった（11 回続いた実例）。before-fix が直す前の作業ツリーの tree を記録し、
# after-fix がその後に変わったファイルと行数（= レビューを通していない行）を出す。次の self-review が
# `--since=<その tree>` で回し直した回だけ回数を 1 足し、上限（MAX_RERUNS）に来たら `next=stop` を出す。
# 記録は作業ツリーごと（`review_path fixbase`）。ブランチを見るのは push-check だけで、before-fix / after-fix は detached HEAD でも出す。
#
# review-started / push-check（GitHub issue #637）: 直した修正を見直さないまま push しても止まらなかった。
# 記録に 3 つのキーを足す。after-fix が `next=`（hook は上限を再計算しないので、上限の判定を残す）、
# 次の self-review の Step 1 が `reviewed=1`（`--since=<記録の tree>` か、`--since` も `--staged` も無い回。
# 後者は diff 全体を見直すので、prior-fixes-guide.md の 5 節と同じく見直しに数える。上限で止まる回は書かない）、push-check が止めた
# 回の作業ツリーの tree を `blocked=`。同じ作業ツリーで 2 回目の push は通す。どのキーも before-fix が消す。
# push-check は、記録や作業ツリーの tree を読めない回と、止めたことを書けない回を通す（fail-open）。止めるのは `next=rerun` で、見直しが始まっておらず、
# 記録の後に作業ツリーが変わっている回だけ
#
# 上限に達した記録（`next=stop`）の tree を `--since` に渡した回は、review-started が `review_started=limit` を出し、
# self-review はレビュー役を起動せずに止まる（GitHub issue #860。会話の圧縮で上限を忘れ、3 回目が始まった実例がある）。
# 止まる回は何も見直さないので `reviewed=1` を書かず、記録の後に変わった行（after-fix と同じ形。取り込んだ main の分は
# 除く）と、上限の後に見直しが始まっていたか（`rereviewed=`）を出す。次の回は止めず、前回が上限だったことを
# `prev_next=stop` と回数の行で出す: 記録の tree が git に無い回（変わった行を出せない）、`--over-limit` の回（利用者が
# 回し直しを指示した回と `--embed` の回に付ける）、`--since` の無い回と `--staged` の回（回し直しでなく、全体か index を
# 見る）。後の 2 つは、記録に `reviewed=1` があるか別のブランチの記録なら、この行を出さない。別のブランチに残した記録で、
# 修正を持ち越していない回は止めも知らせもしない（recorded_elsewhere）。Step 1 は `--check` で先に確かめ、記録は最後に
# 付ける（先に付けると、収集の途中でシェルごと止まった回も見直し済みになり、push-check が通す。triage-signals.sh が
# 失敗しても Step 1 は先へ進むので、その回には付く）
#
# push-check は、直す前の作業ツリーに、その後に取り込んだ main を合わせてから今の作業ツリーと比べる（GitHub issue
# #804）。before-fix が残す `head=` と今の HEAD から、取り込んだ main の範囲を決める。止めた回も `blocked_head=` を
# 残し、止めた後に main を衝突なしで取り込んだだけの作業ツリーは同じものとして通す。`branch=` と、after-fix が
# 残す `fixed=`（直した後の tree）は、別のブランチに残した記録を使わないために見る（lib/fix_carried.py）。
# main の分を決められない回は、main を合わせずに比べる（数は多めに出るが、見逃さない）。別のブランチに修正が
# 残っているかを決められない回も、記録を使って止める側に残す
#
# rerun-state（GitHub issue #643）: publish（self-review の Step 6.4）が、回し直しの回数を review:completed の
# payload（`rerun`）に載せるために呼ぶ。publish はその回の Step 7 より前に走るので、出すのは「この回が何回目の
# 回し直しか」（before-fix と同じ式）と、同じ作業ツリーの前の Step 7 の結果（`prev_` の行。after-fix が `next=` と
# 一緒に残した値）。`--mark` は前の Step 7 の結果を載せたことを `reported=1` で記録し、次の publish に同じ結果を
# 二重に載せない。after-fix が足す `changed_files=` / `changed_lines=` / `max_reruns=` も `reported=` も before-fix が消す
#
# 終了コード（before-fix / after-fix は引数の誤りだけ 2 で、ほかは失敗も 0 で返し、`fix_base=missing` /
# `fix_base=unavailable` の行で知らせる。下の 3 つは record / match / clear のもの）:
# 0 = 正常（記録が無い・別ブランチ・diff に入った分も直し残しも無い回は何も出さずに 0）/
# 1 = 記録を書けない（WARN を出す。レビューは続けてよい）/ 2 = 引数・入力の誤り
set -uo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/review-paths.sh
. "$HERE/lib/review-paths.sh"
review_paths_init "" || exit 2
FILE=$(review_path priorfix) || exit 2
CMD="${1:-}"
EXTRA=""

# 作業ツリー（未追跡を含む。.gitignore は尊重）の tree を作る。ref も index も動かさない（本体は lib/review-paths.sh）
current_tree() {
  review_snapshot_tree all
}

# 回し直しの上限。実行時 effort では変えない。feature-dev の G-V ループの表とは別の値（#655）
readonly MAX_RERUNS=1

# 記録の 1 キーを書き換える（同じキーの行を除いて足す）。同じ dir の一時ファイルから mv するので、途中で
# 失敗しても記録は前の中身のまま残る
fixbase_set() {
  local tmp
  tmp=$(mktemp "${BASEFILE}.XXXXXX" 2>/dev/null) || return 1
  if { grep -v "^$1=" "$BASEFILE" 2>/dev/null; printf '%s=%s\n' "$1" "$2"; } > "$tmp" && mv -f "$tmp" "$BASEFILE" 2>/dev/null; then
    return 0
  fi
  rm -f "$tmp"
  return 1
}

fixbase_get() {
  sed -n "s/^$1=//p" "$BASEFILE" 2>/dev/null | head -1
}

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

# <tree> に、<その時の HEAD> より後に取り込んだ main を合わせた tree を出す。取り込んでいなければ <tree> のまま。
# main の分を決められなければ 1 を返す。中身どうしの衝突は目印の行が入った tree になり、直した行は差に残る。
# 変更と削除の衝突は目印が入らず、自分の側を残すと差に出ない。それも見分けたい呼び出し側は、3 つ目の引数に
# clean を渡す（衝突した回も 1 を返す）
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
  printf '%s' "$out"
}

# numstat の出力から `changed_files=` / `changed_lines=` を出す。バイナリは `-` で数えられないので 0 として足す
numstat_totals() {
  printf '%s\n' "$1" | awk -F'\t' 'NF {
    n++; a = ($1 == "-") ? 0 : $1; d = ($2 == "-") ? 0 : $2; s += a + d
  } END { printf "changed_files=%d\nchanged_lines=%d\n", n, s }'
}

# 別のブランチに残した記録で、その修正が今のブランチの変更に無い（main にマージ済みの回を含む）なら 0。
# 決められない回は 1（記録を使って判定する）
recorded_elsewhere() {
  local fixed head range
  fixed=$(fixbase_get fixed)
  head=$(fixbase_get head)
  if [ -z "$fixed" ] || [ "$(fixbase_get branch)" = "$(git symbolic-ref -q --short HEAD 2>/dev/null)" ]; then
    return 1
  fi
  range=$(main_range "$head") || return 1
  # 記録したブランチの、main にまだ無いコミットを引き継いでいる。直した行を書き換えていても修正を持ちうる
  if [ "$head" != "${range% *}" ] && git merge-base --is-ancestor "$head" HEAD 2>/dev/null; then
    return 1
  fi
  [ "$(python3 "$HERE/lib/fix_carried.py" "$PREV_TREE" "$fixed" "$NEW" "${range% *}" "${range#* }" 2>/dev/null)" = carried=no ]
}

case "$CMD" in
  before-fix|after-fix|review-started|push-check|rerun-state)
    BASEFILE=$(review_path fixbase) || exit 2
    SINCE=""; STAGED=0; MARK=0; OVER_LIMIT=0; CHECK=0
    shift
    if [ "$CMD" = push-check ] && [ $# -gt 0 ]; then
      echo "usage: prior-fixes.sh push-check（引数は受けない）" >&2
      exit 2
    fi
    while [ $# -gt 0 ]; do
      # self-review は `--since=<tree>` の形で受けるので、`=` の形も空白区切りと同じに読む
      case "$1" in
        --since=*) SINCE="${1#--since=}"; shift ;;
        --since) [ $# -ge 2 ] || { echo "FATAL: --since に値が必要" >&2; exit 2; }; SINCE="$2"; shift 2 ;;
        --staged) STAGED=1; shift ;;
        --mark) MARK=1; shift ;;
        --over-limit) OVER_LIMIT=1; shift ;;
        --check) CHECK=1; shift ;;
        *) echo "usage: prior-fixes.sh before-fix [--since <tree>] | after-fix | review-started [--since <tree>] [--check] [--staged] [--over-limit] | rerun-state [--since <tree>] [--mark]" >&2; exit 2 ;;
      esac
    done
    # add -A はリポジトリ全体が対象なので、作業ツリーのルートで走らせる
    if ! cd "$REVIEW_WT" 2>/dev/null; then
      case "$CMD" in
        review-started) echo "review_started=unavailable" ;;
        push-check) printf 'push_check=pass\nreason=unavailable\n' ;;
        rerun-state) echo "rerun_state=unavailable" ;;
        *) echo "fix_base=unavailable" ;;
      esac
      exit 0
    fi
    PREV_TREE=""; PREV_RERUNS=0
    if [ -f "$BASEFILE" ]; then
      PREV_TREE=$(sed -n 's/^tree=//p' "$BASEFILE" | head -1)
      PREV_RERUNS=$(sed -n 's/^reruns=//p' "$BASEFILE" | head -1)
      case "$PREV_RERUNS" in ''|*[!0-9]*) PREV_RERUNS=0 ;; esac
    fi
    if [ "$CMD" = review-started ]; then
      AT_STOP=0
      LIMITED=0
      REREVIEWED=0
      if [ "$(fixbase_get reviewed)" = 1 ]; then
        REREVIEWED=1
      fi
      if [ -n "$PREV_TREE" ] && [ "$(fixbase_get next)" = stop ]; then
        if [ "$STAGED" = 0 ] && [ "$SINCE" = "$PREV_TREE" ]; then
          NEW=$(current_tree) || NEW=""
          if ! git cat-file -e "${PREV_TREE}^{tree}" 2>/dev/null; then
            # 直した行を示せず、レビューも diff 全体に倒れるので、知らせるだけにする
            AT_STOP=1
          elif [ -z "$NEW" ] || ! recorded_elsewhere; then
            AT_STOP=1
            LIMITED=1
          fi
        elif [ "$STAGED" = 1 ] || [ -z "$SINCE" ]; then
          if [ "$REREVIEWED" = 0 ] \
            && [ "$(fixbase_get branch)" = "$(git symbolic-ref -q --short HEAD 2>/dev/null)" ]; then
            AT_STOP=1
          fi
        fi
      fi
      if [ "$OVER_LIMIT" = 1 ]; then
        LIMITED=0
      fi
      if [ -z "$PREV_TREE" ]; then
        echo "review_started=no-record"
      elif [ "$LIMITED" = 1 ]; then
        echo "review_started=limit"
      elif [ "$CHECK" = 1 ]; then
        echo "review_started=check"
      elif [ "$STAGED" = 1 ]; then
        # index だけを見る回は、未ステージの修正を見ないので見直しに数えない
        echo "review_started=staged"
      elif [ -n "$SINCE" ] && [ "$SINCE" != "$PREV_TREE" ]; then
        echo "review_started=other-since"
      elif fixbase_set reviewed 1; then
        echo "review_started=marked"
      else
        echo "review_started=unavailable"
      fi
      if [ "$AT_STOP" = 1 ]; then
        printf 'prev_next=stop\nreruns=%s\nmax_reruns=%s\n' "$PREV_RERUNS" "$MAX_RERUNS"
      fi
      if [ "$LIMITED" = 1 ]; then
        echo "rereviewed=$REREVIEWED"
        # tree を作れない回は行ごと出さない（0 行と読ませない）
        if [ -n "$NEW" ]; then
          FROM=$(with_merged_main "$PREV_TREE" "$(fixbase_get head)") || FROM=$PREV_TREE
          if STAT=$(git -c core.quotePath=false diff --no-renames --numstat "$FROM" "$NEW" 2>/dev/null); then
            numstat_totals "$STAT"
            if [ -n "$STAT" ]; then
              printf '%s\n' "$STAT"
            fi
          fi
        fi
      fi
      exit 0
    fi
    if [ "$CMD" = rerun-state ]; then
      # 前の Step 7 の結果を出すのは、after-fix が `next=` を書き、まだ publish に載せていない回だけ
      PREV_NEXT=$(sed -n 's/^next=//p' "$BASEFILE" 2>/dev/null | head -1)
      case "$PREV_NEXT" in none|rerun|stop) : ;; *) PREV_NEXT="" ;; esac
      if [ -n "$PREV_NEXT" ] && [ "$(sed -n 's/^reported=//p' "$BASEFILE" 2>/dev/null | head -1)" = 1 ]; then
        PREV_NEXT=""
      fi
      if [ "$MARK" = 1 ]; then
        # 記録が無い回に fixbase_set を呼ぶと `reported=1` だけの記録ができるので、載せる結果がある回だけ書く
        if [ -z "$PREV_NEXT" ]; then
          echo "rerun_mark=none"
        elif fixbase_set reported 1; then
          echo "rerun_mark=marked"
        else
          echo "rerun_mark=unavailable"
        fi
        exit 0
      fi
      # before-fix と同じ式（前回の Step 7 が直す前の tree を `--since` に渡した回だけが回し直し）
      RERUNS=0
      if [ -n "$SINCE" ] && [ -n "$PREV_TREE" ] && [ "$SINCE" = "$PREV_TREE" ]; then  # mutation-ok: before-fix の同じ式と同じ理由で、1 個目の && を || にしても結果は変わらない
        RERUNS=$((PREV_RERUNS + 1))
      fi
      MAX=$MAX_RERUNS
      AT_CAP=0
      if [ "$RERUNS" -ge "$MAX" ]; then
        AT_CAP=1
      fi
      echo "reruns=$RERUNS"
      echo "max_reruns=$MAX"
      echo "at_cap=$AT_CAP"
      if [ -n "$PREV_NEXT" ]; then
        echo "prev_next=$PREV_NEXT"
        echo "prev_reruns=$PREV_RERUNS"
        # 前の版の after-fix は行数と上限を残していないので、数字でない・無い値は行ごと出さない
        for key in max_reruns changed_files changed_lines; do
          val=$(sed -n "s/^${key}=//p" "$BASEFILE" 2>/dev/null | head -1)
          case "$val" in ''|*[!0-9]*) : ;; *) echo "prev_${key}=$val" ;; esac
        done
        # 見直しが始まったか（review-started が書く。push-check の「見直し済み」と同じ判定）
        if [ "$(sed -n 's/^reviewed=//p' "$BASEFILE" 2>/dev/null | head -1)" = 1 ]; then
          echo "prev_rereviewed=1"
        else
          echo "prev_rereviewed=0"
        fi
      fi
      exit 0
    fi
    if [ "$CMD" = push-check ]; then
      pass() { echo "push_check=pass"; echo "reason=$1"; exit 0; }
      if [ -z "$PREV_TREE" ]; then
        pass no-record
      fi
      PREV_NEXT=$(sed -n 's/^next=//p' "$BASEFILE" | head -1)
      case "$PREV_NEXT" in
        none) pass next-none ;;
        stop) pass next-stop ;;
        rerun) : ;;
        # after-fix を回していない・前の版の記録。判定の材料が無いので通す
        *) pass next-missing ;;
      esac
      if [ "$(sed -n 's/^reviewed=//p' "$BASEFILE" | head -1)" = 1 ]; then
        pass reviewed
      fi
      if ! git cat-file -e "${PREV_TREE}^{tree}" 2>/dev/null || ! NEW=$(current_tree); then
        pass unavailable
      fi
      if recorded_elsewhere; then
        pass other-branch
      fi
      FROM=$(with_merged_main "$PREV_TREE" "$(fixbase_get head)") || FROM=$PREV_TREE
      STAT=$(git diff --no-renames --numstat "$FROM" "$NEW" 2>/dev/null || true)
      if [ -z "$STAT" ]; then
        pass unchanged
      fi
      BLOCKED=$(fixbase_get blocked)
      if [ -n "$BLOCKED" ]; then
        if [ "$BLOCKED" = "$NEW" ] || [ "$(with_merged_main "$BLOCKED" "$(fixbase_get blocked_head)" clean)" = "$NEW" ]; then
          pass already-blocked
        fi
      fi
      # 止めたことを記録できないと、同じ作業ツリーでも毎回止まり続けるので通す
      if ! fixbase_set blocked_head "$(git rev-parse -q --verify HEAD 2>/dev/null)" || ! fixbase_set blocked "$NEW"; then
        pass unavailable
      fi
      FILES=$(printf '%s\n' "$STAT" | wc -l | tr -d ' ')
      LINES=$(printf '%s\n' "$STAT" | awk -F'\t' '{ a = ($1 == "-") ? 0 : $1; d = ($2 == "-") ? 0 : $2; s += a + d } END { print s + 0 }')
      echo "push_check=block"
      echo "fix_base=$PREV_TREE"
      echo "changed_files=$FILES"
      echo "changed_lines=$LINES"
      exit 0
    fi
    if [ "$CMD" = before-fix ]; then
      # 前回の記録は読んだので先に消す。tree を作れない・書けない回に前回の記録が残ると、after-fix が
      # 前回の起点からの変更を今回直した分として出し、回数も前回のまま数える
      rm -f "$BASEFILE"
      if ! TREE=$(current_tree); then
        echo "fix_base=unavailable"
        exit 0
      fi
      # 前回の Step 7 が直す前の tree を `--since` に渡した回だけが、その修正を確かめる回し直し
      RERUNS=0
      if [ -n "$SINCE" ] && [ -n "$PREV_TREE" ] && [ "$SINCE" = "$PREV_TREE" ]; then  # mutation-ok: 1 個目の && を || にしても (A || B) && C と結合し、一致した両辺は片方が非空なら両方非空なので結果は変わらない
        RERUNS=$((PREV_RERUNS + 1))
      fi
      # main のマージをコミットする前なら、作業ツリーにはその main がもう入っている。HEAD を残すと push-check が
      # 同じ main をもう一度合わせ、解消済みの衝突まで数える
      HEAD_NOW=$(git rev-parse -q --verify HEAD 2>/dev/null)
      if MERGING=$(git rev-parse -q --verify MERGE_HEAD 2>/dev/null) && MAIN=$(main_ref) \
        && git merge-base --is-ancestor "$MERGING" "$MAIN" 2>/dev/null; then
        HEAD_NOW=$MERGING
      fi
      # branch は detached HEAD で、head はコミットの無いブランチで空になる
      if ! printf 'tree=%s\nreruns=%s\nbranch=%s\nhead=%s\n' "$TREE" "$RERUNS" \
        "$(git symbolic-ref -q --short HEAD 2>/dev/null)" "$HEAD_NOW" > "$BASEFILE" 2>/dev/null; then
        echo "WARN: 直す前の作業ツリーを記録できない（${BASEFILE}）" >&2
        echo "fix_base=unavailable"
        exit 0
      fi
      echo "fix_base=$TREE"
      echo "reruns=$RERUNS"
      exit 0
    fi
    if [ -z "$PREV_TREE" ]; then
      echo "fix_base=missing"
      exit 0
    fi
    if ! git cat-file -e "${PREV_TREE}^{tree}" 2>/dev/null || ! NEW=$(current_tree); then
      echo "fix_base=unavailable"
      exit 0
    fi
    STAT=$(git -c core.quotePath=false diff --no-renames --numstat "$PREV_TREE" "$NEW" 2>/dev/null || true)
    FILES=0; LINES=0
    if [ -n "$STAT" ]; then
      FILES=$(printf '%s\n' "$STAT" | wc -l | tr -d ' ')
      # バイナリは `-` で数えられないので 0 として足す
      LINES=$(printf '%s\n' "$STAT" | awk -F'\t' '{ a = ($1 == "-") ? 0 : $1; d = ($2 == "-") ? 0 : $2; s += a + d } END { print s + 0 }')
    fi
    # 今は未追跡のファイル。self-review の diff は未追跡を含まないので、`--since` で回し直しても見ない。
    # numstat のパスは rename の表記と引用符を含みうるので、名前は -z で取り直して突き合わせる
    UNTRACKED=0
    if [ -n "$STAT" ]; then
      UNTRACKED=$(comm -12 \
        <(git diff --no-renames --name-only -z "$PREV_TREE" "$NEW" 2>/dev/null | tr '\0' '\n' | sort -u) \
        <(git ls-files --others --exclude-standard -z 2>/dev/null | tr '\0' '\n' | sort -u) | grep -c . || true)
    fi
    MAX=$MAX_RERUNS
    if [ "$FILES" -eq 0 ]; then
      NEXT=none
    elif [ "$PREV_RERUNS" -ge "$MAX" ]; then
      NEXT=stop
    else
      NEXT=rerun
    fi
    # rerun-state が次の publish に前の Step 7 の結果として載せる。`next=` を最後に書くのは、rerun-state が
    # `next=` の有無で結果があるかを決めるため（ほかのキーは 1 つずつ確かめ、無ければ出さない）
    fixbase_set changed_files "$FILES" || true
    fixbase_set changed_lines "$LINES" || true
    fixbase_set max_reruns "$MAX" || true
    # push-check が別のブランチの記録かを決めるのに使う。書けなければ記録を使う側に倒れる
    fixbase_set fixed "$NEW" || true
    # push-check が上限の判定を読む（hook は上限を再計算しない）。書けなくても報告は続ける
    fixbase_set next "$NEXT" || true
    echo "fix_base=$PREV_TREE"
    echo "changed_files=$FILES"
    echo "changed_lines=$LINES"
    echo "untracked_files=${UNTRACKED:-0}"
    echo "reruns=$PREV_RERUNS"
    echo "max_reruns=$MAX"
    echo "next=$NEXT"
    if [ -n "$STAT" ]; then
      printf '%s\n' "$STAT"
    fi
    exit 0
    ;;
esac

# 想定外の形の引数は捨てずに止める（`--extra=<path>` や 1 語に潰れた `--extra <path>` を黙って無視すると、
# 前回の対象が reviewer に届かないまま delta だけを見るレビューになる）
if [ "$CMD" = "match" ] && [ "$#" -ne 1 ]; then
  if [ "$#" -eq 3 ] && [ "$2" = "--extra" ] && [ -n "$3" ]; then
    EXTRA="$3"
  else
    echo "usage: prior-fixes.sh match [--extra <path>]" >&2
    exit 2
  fi
fi
# rev-parse に失敗した回（コミットの無いブランチなど）も detached HEAD と同じに扱う（空のブランチ名を記録の鍵にしない）
BRANCH=$(git rev-parse --abbrev-ref HEAD 2>/dev/null) || BRANCH=HEAD
# detached HEAD ではどのコミットでも "HEAD" になり、無関係な作業の記録と一致してしまうので記録は使わない。
# `--extra` の分は記録に頼らないので、detached HEAD でも出す
if [ "$BRANCH" = "HEAD" ]; then
  if [ "$CMD" = "record" ]; then
    echo "recorded=0（detached HEAD では記録しない）"
  fi
  if [ "$CMD" = "match" ] && [ -n "$EXTRA" ]; then
    exec python3 "$HERE/lib/prior_fixes.py" match "$FILE" "" "$(review_path diff)" "$EXTRA" "$REVIEW_WT"
  fi
  exit 0
fi

case "$CMD" in
  record) exec python3 "$HERE/lib/prior_fixes.py" record "$FILE" "$BRANCH" "$REVIEW_WT" ;;
  match)
    if [ -n "$EXTRA" ]; then
      exec python3 "$HERE/lib/prior_fixes.py" match "$FILE" "$BRANCH" "$(review_path diff)" "$EXTRA" "$REVIEW_WT"
    fi
    exec python3 "$HERE/lib/prior_fixes.py" match "$FILE" "$BRANCH" "$(review_path diff)" ;;
  clear)  exec python3 "$HERE/lib/prior_fixes.py" clear "$FILE" "$BRANCH" "$(review_path diff)" ;;
  *) echo "usage: prior-fixes.sh record|match [--extra <path>]|clear|before-fix [--since <tree>]|after-fix|review-started [--since <tree>] [--check] [--staged] [--over-limit]|push-check|rerun-state [--since <tree>] [--mark]" >&2; exit 2 ;;
esac

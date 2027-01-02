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
# その tree は review-started が記録の `since=` に残し、before-fix は引数が無ければそれで数える（付け忘れると回数が 0 に
# 戻り、上限が働かなかった / GitHub issue #895）。
# 記録は作業ツリーごと（`review_path fixbase`）。ブランチを見るのは push-check と review-started だけで、before-fix / after-fix は detached HEAD でも出す。
#
# review-started / push-check（GitHub issue #637）: 直した修正を見直さないまま push しても止まらなかった。
# 記録に 3 つのキーを足す。after-fix が `next=`（hook は上限を再計算しないので、上限の判定を残す）、
# 次の self-review の Step 1 が `reviewed=1`（`--since=<記録の tree>` か、`--since` も `--staged` も無い回。
# 後者は diff 全体を見直すので、prior-fixes-guide.md の 5 節と同じく見直しに数える。上限で止まる回と、差分に修正が
# 入っていない回（fix_in_review）は書かない）、push-check が止めた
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
# 見る）。後の 2 つは、記録に `reviewed=1` があるか別のブランチの記録なら、この行を出さない。今のブランチが
# 修正を持っていない回は止めも知らせもしない（recorded_elsewhere。記録の tree が無い回は確かめられないので知らせる）。Step 1 は `--check` で先に確かめ、記録は最後に
# 付ける（先に付けると、収集の途中でシェルごと止まった回も見直し済みになり、push-check が通す。差分のファイルを
# 作れずに失敗した回は、今のブランチに修正が無いと決まった回を除いて付く。差分が空の回には付かない）
#
# push-check は、直す前の作業ツリーに、その後に取り込んだ main を合わせてから今の作業ツリーと比べる（GitHub issue
# #804）。before-fix が残す `head=` と今の HEAD から、取り込んだ main の範囲を決める。止めた回も `blocked_head=` を
# 残し、止めた後に main を衝突なしで取り込んだだけの作業ツリーは同じものとして通す。`branch=` と、after-fix が
# 残す `fixed=`（直した後の tree）は、今のブランチに無い修正の記録を使わないために見る（lib/fix_carried.py）。
# main の分を決められない回は、main を合わせずに比べる（数は多めに出るが、見逃さない）。今のブランチに修正が
# 残っているかを決められない回も、記録を使って止める側に残す
#
# rerun-state（GitHub issue #643）: publish（self-review の Step 6.4）が、回し直しの回数を review:completed の
# payload（`rerun`）に載せるために呼ぶ。publish はその回の Step 7 より前に走るので、出すのは「この回が何回目の
# 回し直しか」（`--since` を渡した before-fix と同じ式）と、同じ作業ツリーの前の Step 7 の結果（`prev_` の行。after-fix が `next=` と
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
# shellcheck source=lib/merged-main.sh
. "$HERE/lib/merged-main.sh"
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

# numstat の出力から `changed_files=` / `changed_lines=` を出す。バイナリは `-` で数えられないので 0 として足す
numstat_totals() {
  printf '%s\n' "$1" | awk -F'\t' 'NF {
    n++; a = ($1 == "-") ? 0 : $1; d = ($2 == "-") ? 0 : $2; s += a + d
  } END { printf "changed_files=%d\nchanged_lines=%d\n", n, s }'
}

# 記録した修正が今のブランチの変更に無い（main にマージ済みの回を含む）なら 0。決められない回は 1（記録を使って判定する）。
# ブランチ名が記録と同じでも、マージの後に作り直したブランチかもしれないので中身を見る（GitHub issue #868）。ただし
# 直した行を書き換えて持っていることがあるので、名前が違う回より「無い」と決める条件を厳しくする（fix_carried.py の --same-name）
recorded_elsewhere() {
  local fixed head range inherited=0 flag=""
  fixed=$(fixbase_get fixed)
  head=$(fixbase_get head)
  if [ -z "$fixed" ]; then
    return 1
  fi
  range=$(main_range "$head") || return 1
  if git merge-base --is-ancestor "$head" HEAD 2>/dev/null; then
    # 記録したブランチの、main にまだ無いコミットを引き継いでいる。直した行を書き換えていても修正を持ちうる
    if [ "$head" != "${range% *}" ]; then
      return 1
    fi
    inherited=1
  fi
  if [ "$(fixbase_get branch)" = "$(git symbolic-ref -q --short HEAD 2>/dev/null)" ]; then
    flag=--same-name
    if [ "$inherited" = 1 ]; then
      flag=--same-name-inherited
    fi
  fi
  [ "$(python3 "$HERE/lib/fix_carried.py" ${flag:+"$flag"} "$PREV_TREE" "$fixed" "$NEW" "${range% *}" "${range#* }" 2>/dev/null)" = carried=no ]
}

# この回の差分（直前に triage-signals.sh が集めたもの）に、記録した修正が入っていなければ理由を出して 1 を返す。
# 差分のファイルが無い回（収集に失敗した）は、今のブランチに修正が無いと決まった回を除いて 0（レビューは「未検査」と報告する）
fix_in_review() {
  local diff size mode base reviewed fixed head from range fork="" known=""
  fixed=$(fixbase_get fixed)
  # Step 7 が何も直さなかった記録と、tree が git に残っていない記録（push-check も使わない）
  if [ "$fixed" = "$PREV_TREE" ] || ! git cat-file -e "${PREV_TREE}^{tree}" 2>/dev/null; then
    return 0
  fi
  if recorded_elsewhere; then
    echo other-branch
    return 1
  fi
  diff=$(review_path diff)
  if [ ! -e "$diff" ]; then
    return 0
  fi
  size=$(review_path size)
  if [ ! -s "$diff" ]; then
    echo empty-diff
    return 1
  fi
  reviewed=$(sed -n 's/^reviewed_tree=//p' "$size" 2>/dev/null | head -1)
  head=$(fixbase_get head)
  from=$(with_merged_main "$PREV_TREE" "$head") || from=$PREV_TREE
  mode=$(sed -n 's/^scope_mode=//p' "$size" 2>/dev/null | head -1)
  base=$(sed -n 's/^diff_base=//p' "$size" 2>/dev/null | head -1)
  range=$(main_range "$head") || range=""
  # 修正したブランチのままなら、直した行を書き換えていてもよい。ほかのブランチ（detached HEAD を含む）では、直した行が
  # 残っているかも見る。main の分を決められなければ、修正を持っているかも分からない
  if [ -z "$(fixbase_get branch)" ] || [ "$(fixbase_get branch)" != "$(git symbolic-ref -q --short HEAD 2>/dev/null)" ]; then
    if [ -z "$range" ]; then
      echo not-in-diff
      return 1
    fi
    known=${range% *}
    if git merge-base --is-ancestor "$head" HEAD 2>/dev/null; then
      known=$head
    fi
  fi
  if [ "$mode" = delta ]; then
    base=""
  elif [ -z "$base" ]; then
    echo not-in-diff
    return 1
  # 起点が、記録した時の HEAD までの履歴にも main にも無いコミットなら、もう修正を含んでいることがある
  elif [ -n "$head" ] && ! git merge-base --is-ancestor "$base" "$head" 2>/dev/null \
    && { [ -z "$range" ] || ! git merge-base --is-ancestor "$base" "${range#* }" 2>/dev/null; }; then
    fork=$(git merge-base "$head" "$base" 2>/dev/null) || fork=$(git hash-object -t tree /dev/null)
  fi
  if [ "$(python3 "$HERE/lib/fix_carried.py" --reviewed "$PREV_TREE" "${fixed:-$NEW}" "$NEW" "$from" \
    "$reviewed" "$base" "$fork" "$known" 2>/dev/null)" = reviewed=yes ]; then
    return 0
  fi
  echo not-in-diff
  return 1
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
      NEW=""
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
            NEW=$(current_tree) || NEW=""
            if [ -z "$NEW" ] || ! recorded_elsewhere; then
              AT_STOP=1
            fi
          fi
        fi
      fi
      if [ "$OVER_LIMIT" = 1 ]; then
        LIMITED=0
      fi
      # 見直しが始まる回は、印（reviewed）を付けない回でも since を書く（空の値も）。before-fix は、キーが無ければ
      # 「記録の後に見直しが始まっていない」と読む。16 進の文字以外を含む値は空にする（改行入りの値で別のキーの行が
      # 記録に入らないように）。書けない回は知らせる（黙っていると、before-fix が回数を 0 に戻す）
      if [ -n "$PREV_TREE" ] && [ "$LIMITED" = 0 ] && [ "$CHECK" = 0 ]; then
        case "$SINCE" in
          *[!0-9a-f]*) KEPT="" ;;
          *) KEPT=$SINCE ;;
        esac
        fixbase_set since "$KEPT" || echo "since_recorded=unavailable"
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
      elif [ -z "$NEW" ] && ! NEW=$(current_tree); then
        echo "review_started=unavailable"
      elif ! WHY=$(fix_in_review); then
        echo "review_started=$WHY"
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
      # `--since` を渡した before-fix と同じ式（前回の Step 7 が直す前の tree を渡した回だけが回し直し）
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
      # 前の before-fix の後に after-fix も review-started も通っていなければ、同じ Step 7 での呼び直し
      REDO=0
      if [ -n "$PREV_TREE" ] && ! grep -qE '^(next|since)=' "$BASEFILE" 2>/dev/null; then
        REDO=1
      fi
      if [ -z "$SINCE" ]; then
        SINCE=$(fixbase_get since)
      fi
      # 前回の記録は読んだので先に消す。tree を作れない・書けない回に前回の記録が残ると、after-fix が
      # 前回の起点からの変更を今回直した分として出し、回数も前回のまま数える
      rm -f "$BASEFILE"
      if ! TREE=$(current_tree); then
        echo "fix_base=unavailable"
        exit 0
      fi
      # 前回の Step 7 が直す前の tree を `--since` に渡した回だけが、その修正を確かめる回し直し。呼び直しを先に見るのは、
      # 直した分を元に戻すと、1 回目が記録した tree と `--since` が同じになるため
      RERUNS=0
      if [ "$REDO" = 1 ]; then
        RERUNS=$PREV_RERUNS
      elif [ -n "$SINCE" ] && [ -n "$PREV_TREE" ] && [ "$SINCE" = "$PREV_TREE" ]; then  # mutation-ok: 1 個目の && を || にしても (A || B) && C と結合し、一致した両辺は片方が非空なら両方非空なので結果は変わらない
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
      # LC_ALL=C: UTF-8 のロケールの照合順序では、日本語の別々の名前が同じとみなされ、sort -u で落ちることがある
      UNTRACKED=$(LC_ALL=C comm -12 \
        <(git diff --no-renames --name-only -z "$PREV_TREE" "$NEW" 2>/dev/null | tr '\0' '\n' | LC_ALL=C sort -u) \
        <(git ls-files --others --exclude-standard -z 2>/dev/null | tr '\0' '\n' | LC_ALL=C sort -u) | grep -c . || true)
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
    # 今のブランチが修正を持っているかを決めるのに使う。書けなければ記録を使う側に倒れる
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

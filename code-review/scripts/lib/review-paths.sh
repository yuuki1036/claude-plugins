#!/usr/bin/env bash
# レビュー用一時ファイルのパス導出（正本）。
#
# **この式を他所へ複製しないこと。** 作成側と削除側でパスが食い違うと一時ファイルが
# 恒久的に残る。以前は 4 スクリプト + ガイドの bash スニペットに同じ式が散っており、
# `fetch-pr-context.sh` だけ空値ハンドリングが違う（`-pr${1:-0}` vs `${PR:+-pr$PR}`）
# という乖離が実際に発生していた。
#
# 使い方（各スクリプトの冒頭で source する）:
#   . "$(dirname "$0")/lib/review-paths.sh"
#   review_paths_init "$PR"          # PR 番号（空可）を検証して SLUG / TMPROOT を用意
#   echo "$(review_path diff)"       # → $TMPROOT/review-diff-<slug>[-prN].diff
#
# 識別子は「セッション id」(+ PR 番号)。id が無いときだけ「今いる worktree のルート」を使う。
# **Bash tool は呼び出しのたびに cwd をセッション開始 dir へ戻す**ので、toplevel 由来だと
# 一部の呼び出しにだけ `cd <別 toplevel>` が付いた回に start / mark / publish が別ファイルへ
# 割れる（打点欠測 16 件中 6 件 / GitHub issue #247）。`--git-common-dir` は全 worktree で
# 同じ値を返すので識別子にならず、ブランチ名は detached HEAD で "HEAD" に潰れる（#99）。
# 導出に失敗したときの縮退先は「別ファイル = 欠測」であって「他セッションの値」ではない。
# **例外は `priorfix` と `fixbase` だけ**で、次のセッションの self-review が読むので作業ツリーのルートで鍵を作る
# （上の `cd <別 toplevel>` の割れ方は受け入れる / GitHub issue #298・#446）。

# 一時ファイルは 0700 の専用ディレクトリに閉じ込める。
# `${TMPDIR:-/tmp}` 直下に 0644 の固定名で置くと、TMPDIR が無い環境（Linux / CI の多く）
# では world-writable な /tmp に落ち、symlink 先置きによる上書きと未コミットコードの
# 読み取りの両方が成立する。専用 dir 一枚で両方塞げる。
review_paths_init() {
  local pr="${1:-}"
  # --pr は数値のみ。パス組み立てに使う値なので、ここで弾かないと
  # `--pr ../../foo` のような値が書込・削除パスへそのまま流れる
  if [ -n "$pr" ]; then
    case "$pr" in
      ''|*[!0-9]*) echo "FATAL: --pr は数値のみ指定できる（受領: '$pr'）" >&2; return 2 ;;
    esac
  fi
  REVIEW_PR="$pr"
  REVIEW_WT=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
  # セッション id はセッションごとに違うので、#99 の要件（並行セッションの分離）はそのまま満たす。
  # 既知の限界: subagent は親と同じ id を持つので、1 セッションの中で self-review を並行に回す
  # （subagent を worktree で並べる等）と diff・agentctx・打点が 1 ファイルに潰れ、reviewer が
  # 別 worktree の diff を黙って読む。SKILL はこの形を想定していない（どの呼び出し元も逐次）。
  # `CLAUDE_CODE_CHILD_SESSION` はメインセッションにも立つので subagent の判別には使えない
  local sid
  if sid=$(review_session_id); then
    REVIEW_SLUG="sid-$sid"
  else
    REVIEW_SLUG=$(printf %s "$REVIEW_WT" | cksum | cut -d' ' -f1)
  fi
  REVIEW_TMPROOT="${TMPDIR:-/tmp}/claude-code-review-$(id -u)"
  mkdir -p "$REVIEW_TMPROOT" 2>/dev/null && chmod 700 "$REVIEW_TMPROOT" 2>/dev/null
  umask 077
  return 0
}

# メイン作業ツリーのルートを返す（導出できなければ空文字 + rc=1）。
#
# **`--git-common-dir` の親を使わないこと**（GitHub issue #113 のセルフレビュー指摘）。
# 通常の worktree では一致するが、submodule では `<super>/.git/modules` を、
# `--separate-git-dir` では gitdir 置き場の親を返し、**リポジトリ外や `.git` 内部**を指す。
# `git worktree list --porcelain` の 1 行目は linked worktree からでもメイン側を返す。
#
# **導出失敗時の縮退は「空」であって `pwd` ではない。** review は EnterWorktree 後に
# 呼ばれるため `pwd` は worktree 側であり、`pwd` に倒すと「メインリポジトリのパス」を
# 名乗る誤値が agent プロンプトへ注入される（#113 の失敗が無シグナルで再発する）。
# 呼び出し側は空を受け取ったら**その行ごと出力しない**こと。
#
# 注: 上の `review_paths_init` の識別子（session id。無ければ `--show-toplevel`）とは
# 目的が違う（あちらは並行セッションを分ける識別子が要る。こちらは全 worktree で
# 同じメインルートを指す必要がある）。両者を取り違えないこと。
review_main_root() {
  local root
  root=$(git worktree list --porcelain 2>/dev/null \
    | awk 'NR==1 && $1=="worktree" {print $2; exit}')
  [ -n "$root" ] && [ -d "$root" ] || return 1
  printf '%s' "$root"
}

# Event Bus のログ（`.claude/events.jsonl`）の実在パスを配列 REVIEW_EVENT_LOGS に入れる。
#
# **候補は 2 つある。** `publish-review-event.sh` は `--git-common-dir` の親へ書き、
# 上の `review_main_root` は `git worktree list` から導く。通常の worktree では一致するが
# submodule / `--separate-git-dir` では食い違うため、**読み側は両方を候補にする**
# （片方しか見ないと「書けているのに読めない」で検出が silent に死ぬ）。
#
# **パスは配列で持つ。** 空白区切り文字列に畳んで未クォート展開すると、空白を含む
# リポジトリパス（macOS の `~/My Drive/...` 等）で word splitting により壊れ、
# 「データが無い」という**誤った断定**を返す。実測で両新規スクリプトが再現した。
# 呼び出し側は `${REVIEW_EVENT_LOGS[@]+"${REVIEW_EVENT_LOGS[@]}"}` で展開すること
# （bash 3.2 + `set -u` では空配列の素の展開が落ちる）。
review_event_logs() {
  REVIEW_EVENT_LOGS=()
  local roots=() gcd r
  gcd=$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)
  if [ -n "$gcd" ]; then
    r=$(cd "$gcd/.." 2>/dev/null && pwd)
    [ -n "$r" ] && roots+=("$r")
  fi
  r=$(review_main_root 2>/dev/null) && [ -n "$r" ] && [ "$r" != "${roots[0]:-}" ] && roots+=("$r")
  local root
  for root in ${roots[@]+"${roots[@]}"}; do
    [ -f "$root/.claude/events.jsonl" ] && REVIEW_EVENT_LOGS+=("$root/.claude/events.jsonl")
  done
  [ ${#REVIEW_EVENT_LOGS[@]} -gt 0 ]
}

# Claude Code の transcript が置かれる project ディレクトリ候補を配列
# `REVIEW_PROJECT_DIRS` に入れる（存在しないパスも候補として返す — 呼び出し側が glob する）。
#
# **候補は 2 つ必要**（GitHub issue #112）。slug は「セッションを開始したディレクトリ」を
# 正規化したもので、review skill は Step 0 で EnterWorktree するため、実行時の `pwd` は
# worktree 側・メインループの transcript はメイン slug 側にある。逆に `dev-workflow` の
# 作業用 worktree 内で開始したセッションでは `pwd` 側にある。**どちらかに決め打ちすると
# 片方で必ず欠測する。**
#
# メインルートの導出に `--git-common-dir` の親を使うのは、上の `review_main_root` とは
# **意図的に別**（`publish-review-event.sh` / `measure-tokens.sh` の従来挙動をそのまま
# 保つため）。ここを `review_main_root` に寄せると、submodule 構成で従来引けていた
# transcript が引けなくなる方向へ動く。
#
# **自分のセッションを測る用途には使わない** — 下の `review_session_transcript` を使う（理由はそちら）。
#
# 呼び出し側は `${REVIEW_PROJECT_DIRS[@]+"${REVIEW_PROJECT_DIRS[@]}"}` で展開すること
# （bash 3.2 + `set -u` では空配列の素の展開が落ちる）。
review_project_dirs() {
  REVIEW_PROJECT_DIRS=()
  local roots=("$PWD") gcd main_root r
  gcd=$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)
  # gcd が空のまま `cd "$gcd/.."` すると `/` に降りるので必ず分岐する
  if [ -n "$gcd" ] && main_root=$(cd "$gcd/.." 2>/dev/null && pwd); then
    [ "$main_root" != "$PWD" ] && roots+=("$main_root")
  fi
  for r in "${roots[@]}"; do
    REVIEW_PROJECT_DIRS+=("$HOME/.claude/projects/$(printf %s "$r" | sed 's#[^a-zA-Z0-9]#-#g')")
  done
  # 上の `review_event_logs` の同じ書き方とは意味が違う — あちらは実在チェックを
  # 通すので本当に空になりうる
  [ ${#REVIEW_PROJECT_DIRS[@]} -gt 0 ]  # mutation-ok: roots は必ず $PWD を含むので空にならない（到達しない防御）
}

# `CLAUDE_CODE_SESSION_ID` を検証して返す（無い / 不正なら空 + rc=1）。
#
# id はファイル名と glob に入るので、英数字・`_`・`-` 以外を含む値は採らない
# （`../<slug>/<id>` のような値で別の場所を指させない。`--pr` を数値に絞るのと同じ扱い）。
# hook は env に頼らず stdin の `session_id` をこの変数へ入れてから呼ぶ（publish-guard.sh）。
review_session_id() {
  local sid="${CLAUDE_CODE_SESSION_ID:-}"
  case "$sid" in ''|*[!A-Za-z0-9_-]*) return 1 ;; esac
  printf '%s' "$sid"
}

# **このセッションの** main transcript のパスを返す（引けなければ空 + rc=1 / GitHub issue #246）。
#
# 上の `review_project_dirs` は「候補 dir の最新 `.jsonl`」を採る推定で、publish 前に `cd` した回と
# 同じ slug に並行セッションがある回で外れる（実測: 照合できた 105 件中 6 件。うち 3 件は別セッションの
# 値を、gap も立てずに載せていた）。session id は slug をまたいで一意なので、id が引ければ推定は要らない。
#
# **引けないときに推定へ倒さないこと** — 縮退先は欠測であって誤値ではない
# （orchestration-measurement.md `## 13.1`）。
#
# **同じ id のファイルが複数の dir にありうる**（セッション中に cwd が worktree ⇄ 本体を移った回 /
# GitHub issue #263）。glob の先頭は辞書順で決まり、途中で止まった古いコピーを返すと publish の窓に
# 1 行も入らず `tokens` / `dispatch` / `models` / `report_template` がまとめて欠測する（実測 375 本中 3 id が重複）。
# 最終更新が最も新しいものを採り、同着で選べなければ欠測に倒す。
review_session_transcript() {
  local sid f best="" tie=0
  sid=$(review_session_id) || return 1
  for f in "$HOME"/.claude/projects/*/"$sid".jsonl; do
    [ -f "$f" ] || continue
    if [ -z "$best" ] || [ "$f" -nt "$best" ]; then
      best="$f"; tie=0
    elif ! [ "$best" -nt "$f" ]; then
      tie=1
    fi
  done
  if [ -z "$best" ] || [ "$tie" -eq 1 ]; then return 1; fi
  printf '%s' "$best"
}

# diff ファイルの突合キーを 2 本出力する（`<digest> <files-key>`。算出不能なら空 + rc=1）。
#
# **2 本ある理由**: `diff_digest`（全文の cksum）は**同一 skill の再実行でしか一致しない**。
# review は `gh pr diff`、self-review は `git diff BASE..HEAD` + `--cached` + unstaged の
# **3 本連結**で diff を作るため、同じ変更でもバイト列が違う（実測: 同一 head の PR で
# `1462260100-1256` vs `2713407599-105966`）。skill を跨ぐ重複を拾うには**弱いキー**が要る。
#
# `files-key` は「変更ファイルパスの集合」だけを正規化したもの。連結や index 行の差、
# ハンクの分かれ方に影響されない代わりに、**別内容の変更でも一致しうる**（＝疑いどまり）。
# 呼び出し側は両者を区別して扱うこと。
review_diff_keys() {
  local f="$1"
  [ -s "$f" ] || return 1
  local digest files
  digest=$(cksum < "$f" 2>/dev/null | awk '{print $1"-"$2}')
  # `diff --git a/X b/X` の b 側パスを拾って一意化・ソートしてから cksum にかける。
  # 連結 diff で同じファイルが 2 回現れても集合としては 1 つに畳まれる
  # macOS の awk は UTF-8 のロケールで UTF-8 でない行に当たると止まり、後ろのファイルが落ちるので、バイト列のまま読む
  files=$(export LC_ALL=C; awk '/^diff --git /{print $NF}' "$f" 2>/dev/null | sed 's|^b/||' | sort -u | cksum | awk '{print $1"-"$2}')
  [ -n "$digest" ] || return 1
  printf '%s %s' "$digest" "$files"
}

# review_snapshot_tree <all|tracked|index> — 今の内容の tree を作って ID を出す。ref も実 index も動かさない。
#   all     = 作業ツリー（未追跡を含む。.gitignore は尊重。pathspec は cwd 相対の `.`）
#   tracked = 追跡しているファイルの作業ツリーの内容（未追跡を含まない）
#   index   = 実 index の内容
# どれも実 index のコピーの上で作る。実 index に直接 `write-tree` すると cache-tree を書き戻しにいき、index.lock を取る。
# feature-dev の review-snapshot.sh の作り方を写したもの（プラグイン間で依存しないので複製している）
review_snapshot_tree() {
  local mode="$1" idx tmp tree gd
  case "$mode" in all|tracked|index) ;; *) return 2 ;; esac
  idx=$(git rev-parse --git-path index) || return 1
  # 一時 index は git dir に置く。TMPDIR が作業ツリーの中にあると、add -A が一時 index 自身を拾う
  gd=$(git rev-parse --absolute-git-dir) || return 1
  tmp=$(mktemp "$gd/cr-snapshot-index.XXXXXX") || return 1
  # -p で index の mtime を保つ（今の時刻にすると、同じ秒に同じサイズへ書き換えたファイルを stat だけで見落とす）
  if [ -f "$idx" ]; then
    cp -p "$idx" "$tmp"
  else
    rm -f "$tmp"
  fi
  case "$mode" in
    all)     GIT_INDEX_FILE="$tmp" git add -A -- . >/dev/null 2>&1 || { rm -f "$tmp"; return 1; } ;;
    tracked) GIT_INDEX_FILE="$tmp" git add -u >/dev/null 2>&1 || { rm -f "$tmp"; return 1; } ;;
  esac
  if tree=$(GIT_INDEX_FILE="$tmp" git write-tree 2>/dev/null); then
    rm -f "$tmp"
    printf '%s' "$tree"
    return 0
  fi
  rm -f "$tmp"
  return 1
}

# review_path <diff|delta|prctx|timing|agentctx|oracles|size|kinds|ledger|corelist|pastrev|plan|priorfix|fixbase>
review_path() {
  local kind="$1" suffix=""
  [ -n "${REVIEW_PR:-}" ] && suffix="-pr${REVIEW_PR}"
  case "$kind" in
    diff)   printf '%s/review-diff-%s%s.diff' "$REVIEW_TMPROOT" "$REVIEW_SLUG" "$suffix" ;;
    # delta: self-review の `--since` の回の delta の patch（起点の tree と作業ツリーの差分）。
    # triage-signals.sh が毎回配る前に消し、publish が掃除する（GitHub issue #313）
    delta)  printf '%s/review-delta-%s%s.diff' "$REVIEW_TMPROOT" "$REVIEW_SLUG" "$suffix" ;;
    prctx)  printf '%s/review-prctx-%s%s.md'  "$REVIEW_TMPROOT" "$REVIEW_SLUG" "$suffix" ;;
    timing) printf '%s/review-start-%s%s'     "$REVIEW_TMPROOT" "$REVIEW_SLUG" "$suffix" ;;
    # oracles: 機械層（`run-oracles.sh`）の出力全文。digest は先頭数十行に切るので、
    # 全文を読みたい agent / 人間のためにパスを配る（GitHub issue #137）
    oracles) printf '%s/review-oracles-%s%s.log' "$REVIEW_TMPROOT" "$REVIEW_SLUG" "$suffix" ;;
    # agentctx: 全 agent 共通の可変部（実値集合）。オーケストレーターが 1 回書き、
    # 各 agent はパスを受け取って自分で Read する（orchestration-guide.md `## 3.5`）
    agentctx) printf '%s/review-agentctx-%s%s.md' "$REVIEW_TMPROOT" "$REVIEW_SLUG" "$suffix" ;;
    # size: triage-signals.sh が publish と prior-fixes.sh の review-started に渡す行。`## size` の `doc_only=`（報告閾値の出どころ
    # `severity_threshold_source` の判定 / GitHub issue #277）と、stdout には出さない `scope_mode=` /
    # `delta_lines=` / `delta_size_tier=`（payload の `review_scope` / GitHub issue #313）と `delta_files=`
    # （payload の `plan_expected` の判定 / GitHub issue #387）と `since_tree=`（payload の `rerun` の回数 / GitHub issue #643）と
    # `reviewed_tree=` / `diff_base=`（レビューした差分の両端。review-started が `scope_mode=` と合わせて、修正が差分に
    # 入っていたかを決める / GitHub issue #868）と `review_kinds=`（payload の `review_kinds` / GitHub issue #676）
    size)   printf '%s/review-size-%s%s.txt'  "$REVIEW_TMPROOT" "$REVIEW_SLUG" "$suffix" ;;
    # kinds: triage-signals.sh が書くファイルごとの種類の表（`<種類>\t<パス>`。gen は `-`）。publish が指摘の
    # ファイルから種類を引く（payload の `finding_ledger` / GitHub issue #677）。規則は triage にだけ置く
    kinds)  printf '%s/review-kinds-%s%s.tsv' "$REVIEW_TMPROOT" "$REVIEW_SLUG" "$suffix" ;;
    # ledger: オーケストレーターが publish の直前に書く指摘ごとの申告（パスと根拠の行を含む）。publish が検査して
    # `finding_ledger` を組む。triage-signals.sh が配る前に消し、publish が掃除する（GitHub issue #677）
    ledger) printf '%s/review-ledger-%s%s.json' "$REVIEW_TMPROOT" "$REVIEW_SLUG" "$suffix" ;;
    # corelist: core に分類した変更ファイルのパス（変更行の多い順）。`fetch-past-reviews.sh` が読む
    # （core の分類式を triage-signals.sh の外に複製しないため / GitHub issue #286）
    corelist) printf '%s/review-corelist-%s%s.txt' "$REVIEW_TMPROOT" "$REVIEW_SLUG" "$suffix" ;;
    # pastrev: 同じファイルを触った過去の merged PR のレビューコメント（`fetch-past-reviews.sh --save`）
    pastrev) printf '%s/review-pastrev-%s%s.md' "$REVIEW_TMPROOT" "$REVIEW_SLUG" "$suffix" ;;
    # plan: `plan-reviewers.sh plan` が見つけた仕様ソース。publish がファイルの有無で plan を呼んだかを見るので、
    # triage-signals.sh が配る前に消し、publish が掃除する（GitHub issue #387）
    plan)   printf '%s/review-plan-%s%s.json' "$REVIEW_TMPROOT" "$REVIEW_SLUG" "$suffix" ;;
    # priorfix: 前回の self-review の Step 7 で直した指摘（`prior-fixes.sh`）。**次のセッションの self-review が
    # 読む**ので、セッション id ではなく作業ツリーで鍵を作る（上の種別はどれもセッション内で使い切る / GitHub issue #298）
    priorfix) printf '%s/review-priorfix-%s.json' "$REVIEW_TMPROOT" \
                "$(printf %s "$REVIEW_WT" | cksum | cut -d' ' -f1)" ;;
    # fixbase: self-review の Step 7 が直す前の作業ツリーの tree と、回し直しの回数（`prior-fixes.sh before-fix`）。
    # 次の self-review が `--since` で渡した tree と突き合わせて回数を数えるので、priorfix と同じく作業ツリーで鍵を作る
    # （GitHub issue #446）
    fixbase) printf '%s/review-fixbase-%s.txt' "$REVIEW_TMPROOT" \
                "$(printf %s "$REVIEW_WT" | cksum | cut -d' ' -f1)" ;;
    *) echo "FATAL: 未知の一時ファイル種別: $kind" >&2; return 2 ;;
  esac
}

# userConfig を読む user settings のパス。triage-signals.sh（実効閾値を出す）と publish（出どころを突き合わせる）が
# 別のファイルを読むと、同じ回の実効値が `unknown` に倒れる（GitHub issue #657）
review_user_settings() {
  printf '%s/settings.json' "${CLAUDE_CONFIG_DIR:-${HOME:-}/.claude}"
}

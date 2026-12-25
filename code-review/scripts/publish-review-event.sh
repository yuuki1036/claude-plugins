#!/usr/bin/env bash
# `review:completed` を Event Bus に publish する（fire-and-forget）。
#
# 呼び出し側（SKILL）は **意味のある数値だけ**を payload で渡す。所要時間フィールドは
# 本スクリプトが `review-timing.sh durations` から取って注入する（LLM に計算させない）。
#
# payload 契約の正本: references/orchestration-measurement.md `## 16`
# publish 先固定の理由: 同 `## 13`
#
# 使い方:
#   publish-review-event.sh --plugin code-review:review --pr 123 --payload '<json object>'
#   publish-review-event.sh --plugin code-review:self-review --payload-file /path/to.json
#
# **動作確認は `--dry-run` で行う**（GitHub issue #194）。書込先は cwd の git リポジトリに
# 固定される（下の MAIN_ROOT）ため、実リポジトリで素のまま叩くと計測の母集団に検証用の行が
# 混入する（実測 1 件。`CLAUDE_PROJECT_DIR` を前置きしても MAIN_ROOT が上書きするので効かない）。
# `--dry-run` は payload の組み立てまでを本番と同じ経路で走らせ、publish だけを行わない。
#   publish-review-event.sh --plugin code-review:self-review --payload '<json>' --dry-run
#
# publish に成功した回だけ、`~/.config/claude-review/post-publish` が実行可能なら切り離して起動する
# （計測ストアへの同期を蹴る任意のフック。末尾の「publish 直後の同期フック」）。
set -uo pipefail

PLUGIN=""; PR=""; PAYLOAD=""; PAYLOAD_FILE=""; KEEP=0; DRY_RUN=0
while [ $# -gt 0 ]; do
  case "$1" in
    --plugin)       [ $# -ge 2 ] || { echo "FATAL: --plugin に値が必要" >&2; exit 2; }; PLUGIN="$2"; shift 2 ;;
    --pr)           [ $# -ge 2 ] || { echo "FATAL: --pr に値が必要" >&2; exit 2; }; PR="$2"; shift 2 ;;
    --payload)      [ $# -ge 2 ] || { echo "FATAL: --payload に値が必要" >&2; exit 2; }; PAYLOAD="$2"; shift 2 ;;
    --payload-file) [ $# -ge 2 ] || { echo "FATAL: --payload-file に値が必要" >&2; exit 2; }; PAYLOAD_FILE="$2"; shift 2 ;;
    --keep-temp)    KEEP=1; shift ;;
    --dry-run)      DRY_RUN=1; shift ;;
    *) echo "FATAL: 未知の引数: $1" >&2; exit 2 ;;
  esac
done
[ -n "$PLUGIN" ] || { echo "FATAL: --plugin が必須" >&2; exit 2; }
if [ -n "$PAYLOAD_FILE" ]; then PAYLOAD=$(cat "$PAYLOAD_FILE" 2>/dev/null); fi
[ -n "$PAYLOAD" ] || { echo "FATAL: --payload か --payload-file が必須" >&2; exit 2; }

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/review-paths.sh
. "$HERE/lib/review-paths.sh"
review_paths_init "$PR" || exit 2

# python3 は必須。JSON の組み立てと検証を担うので、無い環境で「黙って検証をスキップ」
# させない（壊れた 1 行は events.jsonl 全体の集計を壊す）
command -v python3 >/dev/null 2>&1 || { echo "FATAL: python3 が必要（payload の検証・整形に使う）" >&2; exit 2; }

# ---- 書込先をメインリポジトリのルートに固定する -----------------------------
# review は EnterWorktree 後に呼ばれるため、cwd 相対のままだと worktree 側の
# events.jsonl に書かれ、直後の ExitWorktree(remove) で計測ごと消える。
# --git-common-dir は linked worktree からもメインの .git を返すので進入後でも導出できる。
GCD=$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)
# GCD が空のときに無条件で cd "$GCD/.." すると `/` に降りてしまうので必ず分岐する
MAIN_ROOT=$([ -n "$GCD" ] && (cd "$GCD/.." && pwd) || pwd)

# ---- 計測フィールドの収集 --------------------------------------------------
# **並び順に依存がある**（GitHub issue #161）: `durations` が `measure-tokens.sh` の結果を
# 必要とするため、**トークン計測 → 補完値の算出 → durations → late-publish 判定 →
# 窓の命名**の順に並べる（並べ替えると補完が効かない）。
PR_ARGS=(); [ -n "$PR" ] && PR_ARGS=(--pr "$PR")

# explorer wave の発行回数（`we` マーカーの行数）。一括発行が破られたことを事後に検知する
# ための計測で、LLM の自己申告ではなくマーカーから導出する（GitHub issue #122）
EXPLORER_WAVES=$(bash "$HERE/review-timing.sh" waves ${PR_ARGS[@]+"${PR_ARGS[@]}"} 2>/dev/null)
case "$EXPLORER_WAVES" in ''|*[!0-9]*) EXPLORER_WAVES=0 ;; esac

# 欠測マーカーの識別子（`measurement_gaps`）。区間フィールドが -1 になった理由を
# 「打ち忘れ」と「そもそも該当しない」に分けて事後集計できるようにする（issue #123 B）。
# 値は review-timing.sh が持つ（打点の正本はあちら側なので判定式を複製しない）
MEASUREMENT_GAPS=$(bash "$HERE/review-timing.sh" gaps ${PR_ARGS[@]+"${PR_ARGS[@]}"} 2>/dev/null)

# 同一 diff への重複レビューを事後に突合するためのキー（issue #123 D）。
# diff ファイルは publish 後の掃除で消えるので、ここで撮っておく。
# **強弱 2 本ある**（算出と使い分けの正本: lib/review-paths.sh の `review_diff_keys`）
DIFF_FILE_PATH=$(review_path diff)
DIFF_DIGEST=""; DIFF_FILES=""
if KEYS=$(review_diff_keys "$DIFF_FILE_PATH"); then
  read -r DIFF_DIGEST DIFF_FILES <<< "$KEYS"
fi

# ---- トークン消費と発行パターン（issue #126 / #142 / #143） -----------------
# 体数削減が確実に効くのは壁時計ではなくトークン（triage-guide.md `## 7`）なのに、payload は
# 時間しか持っていなかった＝主要レバーの効果が自動集計の外にあった。publish はレポートの後
# ＝ transcript 確定後なので、ここでなら自分の回の消費量を読める。
#
# **self-review も載せる**（issue #143 で除外を撤回）。旧版は「self-review は publish の後に
# Step 7 の修正作業が続くので窓の外に本作業が続く」として除外していたが、`measure-tokens.sh` は
# **publish 時点の transcript を読む**ので、その時点で `t0 → publish` は閉じている（後続の修正は
# まだ transcript に存在しない）。除外が正当なのは**遅れて publish した回だけ**で、そこは
# `LATE_PUBLISH`（t2 から 10 分以上）で既に判定できているので `window` を分けて表現する。
# 実測: 除外していた間、このマシンの review:completed 37 件すべてで `tokens` が欠測だった。
TOKENS_JSON=""; TOKENS_WANTED=0; TOKENS_WINDOW="session"; TEMPLATE_STATE=""; INVOCATION=""
TOK_ARGS=()
case "$PLUGIN" in
  *:review|*self-review)
    TOKENS_WANTED=1
    T0=$(bash "$HERE/review-timing.sh" t0 ${PR_ARGS[@]+"${PR_ARGS[@]}"} 2>/dev/null)
    case "$T0" in
      ''|*[!0-9]*) : ;;   # t0 欠測。窓を絞れないので --since なしで呼ぶ（下の window で区別する）
      *)
        # **末尾の `Z` を付けない**。transcript の timestamp は小数秒つき（`...:33.123Z`）で
        # measure-tokens.sh の絞り込みは文字列比較なので、`...:33Z` は同秒のメッセージより
        # 大きくなり境界の 1 秒ぶんを落とす。秒までの接頭辞なら常に手前に来る
        SINCE_ISO=$(python3 -c 'import sys,datetime;print(datetime.datetime.fromtimestamp(int(sys.argv[1]),datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"))' "$T0" 2>/dev/null)
        if [ -n "$SINCE_ISO" ]; then
          TOK_ARGS=(--since "$SINCE_ISO")
          # **窓の名前は late-publish 判定の後で確定させる**（判定は下の `durations` に
          # 依存し、その durations がこの計測結果に依存するため。`since-t0-late` への
          # 書き換えは LATE_PUBLISH の確定直後に行う）
          TOKENS_WINDOW="since-t0"
        fi
        ;;
    esac
    # **`mark ext` の後に起動した agent は数えない**（GitHub issue #607。review の design-review 委譲）。
    # 打点が無い回（委譲しない回・self-review）は上限を付けず、従来と同じ値になる
    EXT=$(bash "$HERE/review-timing.sh" ext ${PR_ARGS[@]+"${PR_ARGS[@]}"} 2>/dev/null)
    case "$EXT" in
      ''|*[!0-9]*) : ;;
      *)
        UNTIL_ISO=$(python3 -c 'import sys,datetime;print(datetime.datetime.fromtimestamp(int(sys.argv[1]),datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"))' "$EXT" 2>/dev/null)
        [ -z "$UNTIL_ISO" ] || TOK_ARGS+=(--agents-until "$UNTIL_ISO")
        ;;
    esac
    # **transcript はセッション id で確定させる**（GitHub issue #246）。`--session` を省くと
    # measure-tokens.sh は候補 dir の最新 `.jsonl` を採り、publish 前に `cd` した回や並行
    # セッションがある回で別セッションの値を載せる。引けなければ計測せず gap だけ立てる
    if SESSION_TRANSCRIPT=$(review_session_transcript); then
      TOKENS_JSON=$(bash "$HERE/measure-tokens.sh" --json --session "$SESSION_TRANSCRIPT" \
        ${TOK_ARGS[@]+"${TOK_ARGS[@]}"} 2>/dev/null)
      # **レポート出力の定型を publish の前に出したか**（GitHub issue #250）。省いた回が正常な回と
      # 区別できなかった。判定と待ちの理由は `lib/report_template.py`。判定は payload の
      # `report_template` にも載せる（率の分母）。判定できない回（unknown）は gap を立てない。
      # **止めない** — 鳴らして、集計してから決める
      TEMPLATE_STATE=$(python3 "$HERE/lib/report_template.py" "$SESSION_TRANSCRIPT" \
        "${REVIEW_TEMPLATE_WAIT_SEC:-3}" 2>/dev/null) || TEMPLATE_STATE=""
      # **どの経路で呼ばれたか**（slash / Skill ツール / SKILL を経由しない再現 / GitHub issue #265）
      INVOCATION=$(python3 "$HERE/lib/invocation.py" "$SESSION_TRANSCRIPT" 2>/dev/null) || INVOCATION=""
      if [ "$TEMPLATE_STATE" = "absent" ]; then
        MEASUREMENT_GAPS="${MEASUREMENT_GAPS:+$MEASUREMENT_GAPS }report-template"
        echo "WARN: レポート出力の定型（self-review Step 6 / review Step 7。\`**指摘件数**: BLOCKER …\`" \
          "の行を含む）が、計測開始（review-timing.sh start）から publish までの出力に見当たらない。" \
          "**今からでも定型どおりに出す**（review は Step 7 の見出しの Read 先 step-7.md、self-review は Step 6 の見出しの Read 先 step-6.md のテンプレート。行を省かない）。進捗報告や 1 行の要約で" \
          "置き換えない — 他 skill から回した場合も同じ（GitHub issue #250 / #232）" >&2
      fi
    else
      MEASUREMENT_GAPS="${MEASUREMENT_GAPS:+$MEASUREMENT_GAPS }session-unresolved"
    fi
    ;;
esac

# ---- mod がその場で数えた usage（`tokens_live` / hooks/review-ledger.ts） ---------
# transcript とは別の経路（イベントから直接数えた値）。transcript を引けない回（session-unresolved）でも
# 取れるよう、transcript の有無とは独立に読む。mods が無効な環境では記録が無いのが普通なので gap は立てない
LIVE_JSON=""
if [ "$TOKENS_WANTED" = 1 ]; then
  case "${T0:-}" in
    ''|*[!0-9]*) : ;;
    *)
      # `mark ext` の上限は transcript 側（--agents-until）と揃える。片方だけに掛けると、
      # design-review を委譲した回は `agree.sub_agents` / `sub_turns` が毎回 false になる（GitHub issue #607）
      LIVE_ARGS=()
      case "${EXT:-}" in ''|*[!0-9]*) : ;; *) LIVE_ARGS=(--until "$EXT") ;; esac
      LIVE_JSON=$(python3 "$HERE/lib/live_ledger.py" ${LIVE_ARGS[@]+"${LIVE_ARGS[@]}"} "$T0" 2>/dev/null) || LIVE_JSON=""
      ;;
  esac
fi

# ---- 打点が落ちた区間を agent の実測時刻で埋める（GitHub issue #161） -------
# 区間打点はオーケストレーターの記憶に依存しており、実測で **v2.62.0 以降の 10 件中
# 5 件が 1 つ以上落としていた**（`t1` 1 / `wave` 2 / `explorer-wave` 2 / `t2` 1）。
# 打ち手を決めるための #156 / #153 のサンプルが、どちらも打点漏れで区間内訳を欠いていた。
#
# **`## 14` の「逆算による補完はしない」には当たらない**。あの禁止の射程は *publish
# 時刻からの推定* で、それは誤値になる。ここで使うのは `measure-tokens.sh` が
# `wave_clock` に出す **agent transcript の実測時刻**で、#142 が `dispatch` で確立した
# 「wave は推定しない」経路と同じもの。**打点が有る区間には触らない**（review-timing 側で担保）。
#
# **`t2` は埋めない** — 初回レポート出力はメイン文脈のイベントで agent transcript に
# 現れない。publish 時刻から逆算すれば欠測は消えるが、それが禁止されている当のもの。
#
# **`t0` にアンカーされた窓の回だけ補完する**（セルフレビューで検出 / #161）。`t0` 打点が
# 欠けると `measure-tokens.sh` は `--since` なし＝**セッション全体**を窓にするので、
# `wave_clock` に同一セッションの無関係な agent が混ざる。しかも下の `ok()` は `t0` が
# 欠測だと下限チェックを飛ばすため、**何時間も前の別作業の agent 起動時刻**がそのまま
# `t1` の補完値になり、`duration_fleet_min` が「もっともらしい過大値」として publish される
# （実測: 本来 10 分の回が 120 分）。**この機構が守ろうとした原則そのものを破る経路**。
# `wave_clock` が「この回の agent だけ」であることの担保は窓しか無いので、窓の名前で判定する。
DERIVED_ARGS=(); DERIVED_MARKERS=""
if [ -n "$TOKENS_JSON" ] && [ "$TOKENS_WINDOW" = "since-t0" ]; then
  DERIVED=$(
    REVIEW_TOKENS="$TOKENS_JSON" \
    REVIEW_EPOCHS="$(bash "$HERE/review-timing.sh" epochs ${PR_ARGS[@]+"${PR_ARGS[@]}"} 2>/dev/null)" \
    python3 - "$PAYLOAD" <<'PY'
import json, os, sys


def _num(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _emit(t1=None, we=None, w=None):
    """`T1 WE W MARKERS`（欠測は `-`）。**識別子は `measurement_gaps` と同じ語彙**に揃える."""
    names = {"t1": "t1", "we": "explorer-wave", "w": "wave"}
    got = [k for k, v in (("t1", t1), ("we", we), ("w", w)) if v is not None]
    print("%s %s %s %s" % (t1 if t1 is not None else "-", we if we is not None else "-",
                           w if w is not None else "-",
                           ",".join(names[k] for k in got) or "-"))
    sys.exit(0)


try:
    tok = json.loads(os.environ.get("REVIEW_TOKENS") or "null")
except ValueError:
    tok = None
clock = tok.get("wave_clock") if isinstance(tok, dict) else None
# `wave_clock` は **`unresolved` が無い回にだけ**入る（wave 構成が信用できない回は出ない）
if not (isinstance(clock, list)
        and clock):  # mutation-ok(1): `wave_clock` は `None` か非空リストしか来ない（`measure-tokens.sh` は `waves_by_msg` が空なら `None` を出す）ので and/or の差が観測できない
    _emit()

raw = ((os.environ.get("REVIEW_EPOCHS") or "").split() + ["-"] * 5)[:5]
t0, t1, we, w, t2 = (_num(x) for x in raw)

# `agents.explorer` は SKILL の自己申告。**explorer wave の同定には突合としてしか使わない**
# （体数が一致しなければ埋めない ＝ 推定に落とさない / #142 の原則）
#
# **`agents` は truthy な非 dict になりうる**（`{"agents": 12}` 等。SKILL テンプレートを
# LLM が埋めるフィールドなので現実的な入力）。`or {}` は falsy しか吸収しないため、
# 旧版は `.get()` が try の**外**にあり未捕捉 `AttributeError` で補完が丸ごと no-op に
# なっていた。**同ファイルの payload 構築側は元から `isinstance` で正規化しており**、
# 新規ブロックだけがその不変条件を落としていた（セルフレビューで検出 / #161）
try:
    agents = (json.loads(sys.argv[1]) or {}).get("agents")
except (ValueError, AttributeError, IndexError):
    agents = None
if not isinstance(agents, dict):
    agents = {}
explorer_n = agents.get("explorer")
if not isinstance(explorer_n, int) or isinstance(explorer_n, bool) or explorer_n < 0:
    explorer_n = 0


def ok(v, lo):
    """`v` が**取れている**下限・上限（`t0` / `lo` / `t2`）に矛盾しないときだけ採る.

    **矛盾する補完はしない** — 順序が崩れた値を入れると区間が負や過大になり、
    「もっともらしい誤値」を publish することになる（`## 13.1` と同じ原則）。

    **欠測した側は制約なしとして扱う**（打点漏れが前提の機構なので `t0` / `t2` / `lo` は
    欠けうる）。`t0` が欠ける回そのものは呼び出し側が窓で弾いているので、ここに来る時点で
    `t0` は在る。実効条件は「`v` が `max(t0, lo)` 以上、かつ `t2` 以下」。
    """
    # `if v is None: return False` と書くと、`False` を `True` にする変異が等価になる（呼び出し側は
    # `ok(X)` が真のとき同じ `X` を代入するので、`None` を通しても代入されるのは `None`）
    return v is not None and _bounded(v, lo)


def _bounded(v, lo):
    """`ok` の本体。`v` は `None` ではない."""
    if t0 is not None:  # mutation-ok(1): `is` にしても結果は同じ（`t0` はここに来る時点で必ず在り（`ok` の docstring）、下の比較は真にならない）
        # 窓を `since-t0` に限定したので publish 経路からは到達しない防御（`wave_clock` の agent は必ず
        # t0 以降に起動している）。この比較に等号は足せない（`start` は秒に丸めるので t0 と一致しうる）
        if v < t0:
            return False  # mutation-ok(2): 上の注記のとおり到達しない
    if t2 is not None and v > t2:
        return False
    return not (lo is not None and v < lo)


d_t1 = d_we = d_w = None

# t1 = **最初の agent の起動時刻**。打点の定義は「最初の一括発行の直前」で、差は agent 起動の
# オーバーヘッドぶん（秒オーダー）。区間は分で持つので丸めに吸収される
if t1 is None and ok(_num(clock[0].get("start")), t0):
    d_t1 = _num(clock[0].get("start"))

eff_t1 = t1 if t1 is not None else d_t1

# w = **最終 wave** の終了時刻。`end` は wave 内の全体の終了が取れたときだけ入るので、
# 1 体でも欠ければここも埋まらない（#153 の縮退方向）
if w is None and ok(_num(clock[-1].get("end")), eff_t1):
    d_w = _num(clock[-1].get("end"))

# we = 先頭から累積して `agents.explorer` に**ちょうど一致**する wave 群の終了時刻。
# 一致しない回（explorer を複数 wave に割った回・Round 2 の追加 explorer が混ざった回）は
# 埋めない。**「先頭 wave = explorer」と決め打たない**のがこの突合の目的
if we is None and explorer_n > 0:
    acc = 0
    for i, wave in enumerate(clock):
        acc += _num(wave.get("n")) or 0
        if acc > explorer_n:
            break  # mutation-ok: `n` は 1 以上（`measure-tokens.sh` の `len(w)`）なので acc は狭義単調増加。一度超えたら二度と一致しない
        if acc == explorer_n:
            ends = [_num(x.get("end")) for x in clock[:i + 1]]
            if all(e is not None for e in ends) and ok(max(ends), eff_t1):
                d_we = max(ends)
            break  # mutation-ok: 同上（次の周回で必ず acc が explorer_n を超え、上の break に落ちる）

# **explorer wave が最終 wave より後に終わっていたら explorer 側を落とす**。`clock` は
# **start でソート**されているので `clock[-1]` は「最後に起動した wave」であって「最後に
# 終わった wave」とは限らない。`we > w` のまま通すと `duration_explore_min` と
# `duration_synthesis_min` が重なり、`review-timing.sh` 冒頭が名指しで禁じている
# 「もっともらしい過大値」になる。**縮退させるのは we 側**（`w` は synthesis の起点で
# 影響が大きく、explorer 区間は fleet の内数なので落としても和は壊れない）
_last = w if w is not None else d_w
if d_we is not None and _last is not None and d_we > _last:
    d_we = None

_emit(d_t1, d_we, d_w)
PY
  # **異常終了は「補完対象が無かった」と区別する**（セルフレビューで検出 / #161）。
  # 両方を `DERIVED_MARKERS=""` に潰すと、機構が落ちた回が retro の「補完条件を満たさなかった
  # 回」に紛れ、**効果測定の当のフィールドが失敗を成功と同じ形で記録する**。このリポジトリは
  # 同型の状況で一貫して gap を立てている（`dispatch` / `diff-digest` / `tokens`）
  ) || { DERIVED=""; MEASUREMENT_GAPS="${MEASUREMENT_GAPS:+$MEASUREMENT_GAPS }derived"; }
  read -r _D_T1 _D_WE _D_W DERIVED_MARKERS <<< "${DERIVED:-"- - - -"}"
  [ "$_D_T1" = "-" ] || DERIVED_ARGS+=(--derived-t1 "$_D_T1")
  [ "$_D_WE" = "-" ] || DERIVED_ARGS+=(--derived-explore "$_D_WE")
  [ "$_D_W"  = "-" ] || DERIVED_ARGS+=(--derived-wave "$_D_W")
  [ "$DERIVED_MARKERS" = "-" ] && DERIVED_MARKERS=""
fi

# ---- 所要時間フィールドを注入 ----------------------------------------------
DURS=$(bash "$HERE/review-timing.sh" durations ${PR_ARGS[@]+"${PR_ARGS[@]}"} \
       ${DERIVED_ARGS[@]+"${DERIVED_ARGS[@]}"} 2>/dev/null)
read -r DUR DUR_TRIAGE DUR_FLEET DUR_CLOSING DUR_EXPLORE DUR_SYNTHESIS <<< "${DURS:--1 -1 -1 -1 -1 -1}"

# self-review は publish が Step 7 の修正より前にあり closing 区間が構造上 ≒0 になるため
# -1（測定不能）を入れる。0 を publish すると「人間待ちが無かった」と誤読される（`## 14`）
#
# **遅れて publish した回（t2 から 10 分以上）は `duration_min` を欠測に倒す**（GitHub issue #133）。
# self-review の `duration_min` は「t0 → Step 6.4」という契約なので、publish 脱落に後から気づいて
# 修正作業の後に踏むと、契約と違う区間を**もっともらしい大きい値**として載せてしまう。t2→publish の
# 生値（closing を -1 に潰す前）でしか判定できないのでここで見る。**review には掛けない** — あちらは
# 締めフロー（人間待ち）を含むのが契約なので、大きいこと自体は正常
LATE_PUBLISH=0
case "$PLUGIN" in
  *self-review)
    case "$DUR_CLOSING" in
      ''|-1|*[!0-9-]*) : ;;
      *) [ "$DUR_CLOSING" -ge 10 ] && LATE_PUBLISH=1 ;;
    esac
    DUR_CLOSING=-1
    ;;
esac
[ "$LATE_PUBLISH" = "1" ] && DUR=-1

# **遅れて publish した回は窓に修正作業が混ざる**ので別の名前で出す（判定が上の
# `DUR_CLOSING` に依存するのでここで確定させる）。集計側は `since-t0` だけを使う契約
# なので、混ざった回は自動的に外れる
if [ "$LATE_PUBLISH" = "1" ] && [ "$TOKENS_WINDOW" = "since-t0" ]; then
  TOKENS_WINDOW="since-t0-late"
fi

# ---- payload をパース → duration_* を上書き → **1 行**に再シリアライズ -------
# テキスト合成（sed による除去 + 文字列連結）はやめた。以下 3 つを同時に踏んでいたため:
#   ① SKILL のテンプレートは複数行なので、改行がそのまま events.jsonl へ流れて
#      「1 行 = 1 イベント」が壊れる。json.load は改行を許すので検証をすり抜ける
#   ② duration_* の除去 sed が値の書式（整数リテラル）に依存し、漏れると重複キーの
#      「後勝ち」で注入値が負ける
#   ③ カンマ正規化 sed が JSON の文字列値の中身まで書き換える
# 再シリアライズなら 3 つとも構造的に起きない。
# ---- 計測の出所（v2.120.0）--------------------------------------------------
# マシンは **label**（`lib/machine_label.py` が正本）。生の hostname は載せない — retro の「集計」行と
# 「マシン / 版」行は issue に貼る規約があり、そこからマシンの hostname が公開の場に出ていた。
# label は計測ストア（private リポジトリ review-metrics）のファイル名 `events/<label>.jsonl` と同じ値。
# 版は `CLAUDE_PLUGIN_ROOT` ではなく**このスクリプトの位置**から引く — 実際に走ったファイルの版を
# 指すのはこちら。SKILL 本文と本スクリプトは同じ版ディレクトリから読まれるので、ここで読む版が
# 「その回がどの版の規約で走ったか」になる
MACHINE_ID=$(python3 "$HERE/lib/machine_label.py" label) || MACHINE_ID=""
# ---- 回し直し（payload の `rerun` / GitHub issue #643）------------------------------
# この回が何回目の回し直しかと、同じ作業ツリーの前の Step 7 の結果を prior-fixes.sh から読む（読むだけ。
# 載せた印は publish が成功した後に付ける）。`--since` の tree は triage-signals.sh が size ファイルに書いたもの。
# 上限は prior-fixes.sh の MAX_RERUNS（固定 / #655）で、effort は渡さない。読めない回は空のまま注入しない。
# `--embed` の回（transcript の申告。lib/invocation.py）は読まない — Step 7 を通らないので回数を数える相手が無く、
# 載せると retro の「回し直し 0 回」と「上限に達した回」の分母に混ざる。前の Step 7 の結果もこの回には
# 載せず、次の embed でない回へ残す（印を付けない）。申告を判定できない回（transcript を引けない）は読む
RR_EMBED=$(python3 -c 'import json,sys
print("1" if (json.loads(sys.argv[1]) or {}).get("embed") is True else "0")' "${INVOCATION:-null}" 2>/dev/null) || RR_EMBED=0
RERUN_STATE=""
if [ "$PLUGIN" = "code-review:self-review" ] && [ "$RR_EMBED" != "1" ]; then
  RR_SINCE=$(sed -n 's/^since_tree=//p' "$(review_path size)" 2>/dev/null | head -1)
  # 空の配列を "${RR_ARGS[@]}" で展開すると、bash 3.2 の set -u は unbound variable で落ちる
  RR_ARGS=(rerun-state)
  if [ -n "$RR_SINCE" ]; then
    RR_ARGS+=(--since "$RR_SINCE")
  fi
  RERUN_STATE=$(bash "$HERE/prior-fixes.sh" "${RR_ARGS[@]}" 2>/dev/null) || RERUN_STATE=""
fi
MERGED=$(
  REVIEW_MACHINE_ID="$MACHINE_ID" \
  REVIEW_PLUGIN="$PLUGIN" \
  REVIEW_PLUGIN_JSON="$HERE/../.claude-plugin/plugin.json" \
  REVIEW_DURS="{\"duration_min\":$DUR,\"duration_triage_min\":$DUR_TRIAGE,\"duration_fleet_min\":$DUR_FLEET,\"duration_closing_min\":$DUR_CLOSING,\"duration_explore_min\":$DUR_EXPLORE,\"duration_synthesis_min\":$DUR_SYNTHESIS}" \
  REVIEW_EXPLORER_WAVES="$EXPLORER_WAVES" \
  REVIEW_MEASUREMENT_GAPS="$MEASUREMENT_GAPS" \
  REVIEW_DERIVED_MARKERS="$DERIVED_MARKERS" \
  REVIEW_DIFF_DIGEST="$DIFF_DIGEST" \
  REVIEW_DIFF_FILES="$DIFF_FILES" \
  REVIEW_TOKENS="$TOKENS_JSON" \
  REVIEW_TOKENS_WANTED="$TOKENS_WANTED" \
  REVIEW_TOKENS_WINDOW="$TOKENS_WINDOW" \
  REVIEW_TEMPLATE_STATE="${TEMPLATE_STATE:-}" \
  REVIEW_INVOCATION="${INVOCATION:-}" \
  REVIEW_LIVE="${LIVE_JSON:-}" \
  REVIEW_LATE_PUBLISH="$LATE_PUBLISH" \
  REVIEW_RERUN_STATE="$RERUN_STATE" \
  REVIEW_LIB_DIR="$HERE/lib" \
  REVIEW_SIZE_FILE="$(review_path size)" \
  REVIEW_KINDS_FILE="$(review_path kinds)" \
  REVIEW_LEDGER_FILE="$(review_path ledger)" \
  REVIEW_DIFF_FILE="$DIFF_FILE_PATH" \
  REVIEW_WT_ROOT="$REVIEW_WT" \
  REVIEW_PLAN_FILE="$(review_path plan)" \
  REVIEW_USER_SETTINGS="$(review_user_settings)" \
  REVIEW_PLUGIN="$PLUGIN" \
  python3 - "$PAYLOAD" <<'PY'
import json, os, re, sys

# 期待 wave 本数の式は `lib/wave_expect.py` が正本（publish / backfill / retro が共有）
sys.dont_write_bytecode = True    # mutation-ok: 配布物の `lib/` に `__pycache__` を作らせないだけで、判定にも出力にも効かない
sys.path.insert(0, os.environ["REVIEW_LIB_DIR"])
from wave_expect import expected_waves, SKEPTIC_LAUNCH
from report_counts import REPORT_KEYS, lift_nested_report_counts
from severity_threshold import THRESHOLDS, lift_nested_threshold, read_user_threshold, threshold_source
from body_bound import body_bound
import finding_ledger
try:
    payload = json.loads(sys.argv[1])
except ValueError as e:
    sys.stderr.write("payload が valid JSON でない: %s\n" % e)
    sys.exit(1)
if not isinstance(payload, dict):
    sys.stderr.write("payload が JSON オブジェクトでない\n")
    sys.exit(1)

# ---- 報告件数の入れ子を昇格する（GitHub issue #238） ---------------------------
# **下の `findings_class` 突合と #215 の欠測検出より前に置く**（どちらもトップレベルの
# 4 キーを読む）。gap は `measurement_gaps` を組む段（#215 のブロック）で立てる。
# 救う / 救わないの判断は `lib/report_counts.py` の冒頭
_nested_parent = lift_nested_report_counts(payload)
# `severity_threshold` の入れ子も同じ段で昇格する（GitHub issue #252）。判断は `lib/severity_threshold.py`
_threshold_parent = lift_nested_threshold(payload)

# ---- 報告件数 4 フィールドの欠測は fail-fast（GitHub issue #238） ---------------------
# v2.111.0（#215）は gap `payload:report_counts.missing` を立てるだけで、「止めるとその回の
# 計測が丸ごと消える」（#203 と同じ判断）を理由に fail-fast にしなかった。**その判断を覆す**:
# - 検知だけでは欠測が止まらなかった（現行版でも 5 件中 2 件が count キーそのものを持たない）
# - この 4 つは歩留まり・報告 0 件率・真の空振り・`findings_class` 突合の**すべての分子**で、
#   欠けた回は集計側が #212 / #213 で母集団から外す ＝ 通しても歩留まり系の計測は既に消えている
# - 止めて失うのは区間・トークン・dispatch の計測だが、publish は締めの 1 コマンドで、
#   埋め直して再実行すれば同じ transcript から同じ値が取れる（打点ファイルは残る）
# つまり「通す」は失うものを増やさず、「止める」は失うものを取り戻せる。#203 / #208 の
# 語彙違反・誤置で fail-fast にしなかった判断は変えない（そちらは他の分子が生きている）。
#
# **0 件は欠測ではない**（`0` は非負整数として通る）。入れ子は上で昇格済みなので、ここで
# 落ちるのは完全欠落と部分欠測だけ。`payload:report_counts.missing` は旧版のイベントにだけ残る
_missing_counts = [k for k in REPORT_KEYS
                   if not isinstance(payload.get(k), int) or isinstance(payload.get(k), bool)]
if _missing_counts:
    sys.stderr.write(
        "報告件数が揃っていない（欠測: %s）。**4 つとも必須で、0 件でも省かない** — "
        "`blocker_count` / `critical_count` / `major_count` / `minor_count` をトップレベルに"
        "揃えて publish をやり直す（この回の計測は書き込んでいない。打点ファイルは残っている）\n"
        "  → 正本の payload テンプレートは orchestration-measurement.md `## 16`\n"
        % ", ".join(_missing_counts)
    )
    sys.exit(1)

# ---- `severity_threshold` の語彙検証（GitHub issue #252） --------------------
# 歩留まり・検出内訳の層別キー。**語彙外は fail-fast**（`missing_coverage` / `skip_reason` と同じ）—
# 正しい値は呼び出し側（triage-signals.sh の `## threshold` が出した実効値）が知っているので、黙って正規化しない。既存データ
# （schema 2 の 144 件）に語彙外は 0 件なので、止めても過去の運用は止まらない。
# 値が無い回は落とさず gap に倒す（下の gaps の段。報告件数と違って他の分子は生きている）
_threshold = payload.get("severity_threshold")
if _threshold is not None and _threshold not in THRESHOLDS:
    sys.stderr.write(
        "FATAL: severity_threshold が語彙外: %s（許容値: %s）。実効閾値（triage-signals.sh の "
        "`## threshold` の `severity_threshold=`）をそのまま書いて publish をやり直す"
        "（この回の計測は書き込んでいない。打点ファイルは残っている）\n"
        "  → 正本の payload テンプレートは orchestration-measurement.md `## 16`\n"
        % (json.dumps(_threshold, ensure_ascii=False), " / ".join(THRESHOLDS))
    )
    sys.exit(1)

# ---- `missing_coverage` の語彙検証（GitHub issue #132） ---------------------
# 規約は「識別子のみ」（正本: references/orchestration-measurement.md `## 16` の
# 「`missing_coverage` の記法」）なのに検証が無く、実データに理由つき自由文が 12 種混入して
# **同一観点が別項目として数えられていた**（`adversarial-verify` が 4 項目に分裂）。欠損観点の
# 偏りを見るのが本フィールドの唯一の用途なので、綴りが割れると計測目的そのものが消える。
#
# **JSON 妥当性検証と同じ位置で fail-fast する**（黙って正規化しない）。理由・補足はレポート
# 本文の「⚠️ 欠損観点」に書く規約なので、落として直させても情報は失われない。
#
# **`fullmatch` を使う（`match` + `$` ではない）**: Python の `$` は文字列末尾の改行 1 個の直前にも
# マッチするため、`match` だと `"recall-skeptic\n"` が通る。`json.dumps` が `\n` をエスケープして
# 1 行 JSON は壊れないので**下流のどの検証にも引っかからず**、塞いだはずの綴り割れが復活する。
# publish 全体を落とす代償を払う検証なので、緩い一致で妥協しない。
MC_RE = re.compile(r"[a-z0-9-]+(:[a-z0-9-]+)?")
mc = payload.get("missing_coverage")
if mc is not None:
    if not isinstance(mc, list):
        sys.stderr.write("missing_coverage が配列でない（空なら [] を渡す）\n")
        sys.exit(1)
    bad = [x for x in mc if not (isinstance(x, str) and MC_RE.fullmatch(x))]
    if bad:
        sys.stderr.write(
            "missing_coverage に識別子以外が混ざっている: %s\n"
            "許容形は `<focus 名>` / `<phase 名>` / `<phase 名>:<focus 名>`（小文字・数字・`-` のみ。"
            "例 `error-handling` / `recall-skeptic` / `explorer:value-flow-trace`）。\n"
            "**理由・件数・finding id はレポート本文の「⚠️ 欠損観点」に書く**（payload は集計用）。\n"
            "**フィールドごと落として通さないこと** — 欠落は measurement_gaps に記録される。\n"
            % json.dumps(bad, ensure_ascii=False)
        )
        sys.exit(1)

# review のモード（GitHub issue #387）。plan を呼ぶのは default の回だけなので（今は仕様ソースを探すため /
# GitHub issue #712）、plan ファイルが無いことを gap にしてよいかはこの値で決まる。今のモードは review の
# Step 3 の 3.1 が決める `default` / `emergency` の 2 つで、書くのは SKILL（triage-signals.sh は知らない）。
# 綴りが割れると default の回を判定から外すことになるので、missing_coverage と同じく語彙外は fail-fast する。
# self-review にはモードが無いので載せない。語彙は triage-guide.md `## 2.5` のモード名（と `--emergency`）の写しで、
# テストが表と突き合わせる。`doc-review` / `dba` / `supply-chain` / `skip` は #712 より前の回のモードで、
# 語彙には残し（旧版の回を読むため）、新しい回が出したら下で gap と WARN にする
REVIEW_MODES = ("default", "emergency", "doc-review", "dba", "supply-chain", "skip")
RETIRED_REVIEW_MODES = ("doc-review", "dba", "supply-chain", "skip")
if not os.environ.get("REVIEW_PLUGIN", "").endswith(":review"):
    payload.pop("review_mode", None)
elif "review_mode" in payload and payload["review_mode"] not in REVIEW_MODES:
    sys.stderr.write(
        "review_mode が語彙の外: %s\n"
        "許容値は %s（今の review が書くのは `default` か `--emergency` の `emergency` だけ。review の Step 3 の 3.1）。\n"
        "**フィールドごと落として通さないこと** — 落とすと plan を呼ばなかった回が measurement_gaps に出ない。\n"
        % (json.dumps(payload["review_mode"], ensure_ascii=False), " / ".join(REVIEW_MODES))
    )
    sys.exit(1)

# ---- `findings_class` の検証（v2.68.0） --------------------------------------
# **このフィールドは「次に何を機械化すべきか」を決めるメーター**なので、汚染時の損失が
# 他のフィールドより大きい。にもかかわらず正本（`## 16`）の「合計は報告件数と一致させる」は
# 規約だけで強制力が無かった — `missing_coverage` が「規約だけでは守られず実データに自由文が
# 12 種混入していた」（issue #132）のと同じ型。同じ位置で fail-fast する。
fc = payload.get("findings_class")
if fc is not None:
    if not isinstance(fc, dict):
        sys.stderr.write("findings_class が JSON オブジェクトでない\n")
        sys.exit(1)
    bad = [k for k in ("lint", "test", "judgement")
           if not isinstance(fc.get(k), int) or isinstance(fc.get(k), bool) or fc.get(k) < 0]
    if bad:
        sys.stderr.write(
            "findings_class の %s が非負整数でない（lint / test / judgement の 3 つとも必須）\n"
            % ", ".join(bad)
        )
        sys.exit(1)
    # 件数 4 フィールドは上（#238）で fail-fast 済みなので、ここでは揃っている
    counts = [payload.get(k) for k in REPORT_KEYS]
    total = fc["lint"] + fc["test"] + fc["judgement"]
    if total != sum(counts):
        sys.stderr.write(
            "findings_class の合計 %d が報告件数 %d と一致しない"
            "（blocker %d / critical %d / major %d / minor %d）。"
            "**分類は報告した指摘だけを数える** — 閾値を割った指摘は含めない\n"
            % (total, sum(counts), *counts)
        )
        sys.exit(1)

# ---- `below_threshold_counts` の検証（v2.71.0 / GitHub issue #146） ------------
# **`pre_adjust_counts` に足し込んだぶんの再掲**なので、元より大きい値は定義上ありえない
# （足し忘れか二重計上のどちらか）。合算しか残っていないと **(a) 本文を書いてから捨てた**
# （出力トークンの純損失）と **(b) 件数だけ返した**（既に節約できている）が分離できず、
# 閾値注入（#117）の効果を判定できない。**分離がこのフィールドの唯一の用途**なので、
# 汚染を通すと足した意味がそのまま消える。`findings_class` と同じ位置・流儀で fail-fast する。
SEVS = ("blocker", "critical", "major", "minor")
bt = payload.get("below_threshold_counts")
if bt is not None:
    if not isinstance(bt, dict):
        sys.stderr.write("below_threshold_counts が JSON オブジェクトでない\n")
        sys.exit(1)
    bad = [k for k in SEVS
           if not isinstance(bt.get(k), int) or isinstance(bt.get(k), bool) or bt.get(k) < 0]
    if bad:
        sys.stderr.write(
            "below_threshold_counts の %s が非負整数でない（%s の 4 つとも必須。"
            "0 件でもキーを省かない — 「閾値未満が無かった」と「数えなかった」を潰さないため）\n"
            % (", ".join(bad), " / ".join(SEVS))
        )
        sys.exit(1)
    pre = payload.get("pre_adjust_counts")
    # **`pre_adjust_counts` が揃っている回だけ突合する**（揃っていない回を落とすと契約の
    # 範囲外まで publish を止めることになる / `findings_class` の合計突合と同じ理由）
    if isinstance(pre, dict) and all(
            isinstance(pre.get(k), int) and not isinstance(pre.get(k), bool) for k in SEVS):
        over = ["%s（%d > %d）" % (k, bt[k], pre[k]) for k in SEVS if bt[k] > pre[k]]
        if over:
            sys.stderr.write(
                "below_threshold_counts が pre_adjust_counts を超えている: %s\n"
                "**`pre_adjust_counts` は `## below-threshold` を足し込んだ合算**で、"
                "`below_threshold_counts` はそのうち足し込んだぶんの再掲。超えるのは "
                "pre 側への足し忘れか below 側の二重計上（orchestration-measurement.md `## 16`）\n"
                % ", ".join(over)
            )
            sys.exit(1)

# ---- 降格の型別内訳の検証（GitHub issue #150） --------------------------------
# **件数だけでは打ち手が決まらない**。`severity_inflated` がどの降格典型で落ちたかが残らないと、
# 上流較正が「型が的外れ」なのか「そもそも上流で直せない」のかを切り分けられない
# （実測: 同一版・同一 effort・同一ゲートで review 側だけ 84-90% / self-review は 50%）。
# 合計の突合まで見るのは `findings_class` と同じ理由 — **内訳が本体とずれた時点で
# 「型が取れなかった件」と「数え漏らした件」が混ざり、切り分けという唯一の用途が消える**。
DEMOTE_TYPES = ("base_derived", "misread", "overstated_impact", "miscategorized", "unknown")


def check_demote_types(d, parent, field):
    """5 キーの非負整数を要求して合計を返す（0 件でもキーを省かせない）。"""
    bad = [k for k in DEMOTE_TYPES
           if not isinstance(d.get(k), int) or isinstance(d.get(k), bool) or d.get(k) < 0]
    if bad:
        sys.stderr.write(
            "%s.%s の %s が非負整数でない（%s の 5 つとも必須。0 件でもキーを省かない — "
            "「その型が無かった」と「数えなかった」を潰さないため）\n"
            % (parent, field, ", ".join(bad), " / ".join(DEMOTE_TYPES))
        )
        sys.exit(1)
    return sum(d[k] for k in DEMOTE_TYPES)


# ---- 🔁 付録の件数（GitHub issue #168） ----
# **付録に列挙しただけでは「報告 0 件の回」と「価値 0 の回」が payload 上で同じ形になる。**
# 実測（2026-08-24T02:34 / PR 398 / 21 体 / 62 分）は severity 4 バケツすべて 0 だが、
# 付録に 18 件が並び、うち 4 件は「この diff 内で 1 行で閉じるので見送るのは惜しい」と
# 人間に推されていた（1 件は反証エージェントがテストの穴を実証済み）。集計側はこれを
# 「報告 0 件」と読むので、体数キャップ・effort profile・閾値のどの打ち手も
# **費用対効果の分子が構造的に欠けたまま**過小評価に倒れる。
#
# **この値は LLM の自己申告**（レポート本文の判断そのもの）で、機械計測へ寄せる経路が無い。
# 検証できるのは構造の不変条件だけ ＝ `recommended` は `listed` を超えない
apx = payload.get("appendix")
if apx is not None:
    # **非 dict は fail-fast**（既存 3 フィールドと同じ形 / v2.88.2）。`isinstance` の通過条件で
    # 書くと `"appendix": 18` が素通りし、値が payload に残ったまま `payload:appendix` gap
    # ＝「フィールドごと落ちた回」に化ける。#168 が消そうとした「推した指摘が無かった」と
    # 「数えなかった」の潰れを、型の穴から再生産することになる
    if not isinstance(apx, dict):
        sys.stderr.write("appendix が JSON オブジェクトでない（{listed, recommended} が必要）\n")
        sys.exit(1)
    bad = [k for k in ("listed", "recommended")
           if not isinstance(apx.get(k), int) or isinstance(apx.get(k), bool) or apx.get(k) < 0]
    if bad:
        sys.stderr.write(
            "appendix の %s が非負整数でない（listed / recommended とも必須。0 件でもキーを省かない — "
            "「推した指摘が無かった」と「数えなかった」を潰さないため）\n" % ", ".join(bad))
        sys.exit(1)
    if apx["recommended"] > apx["listed"]:
        sys.stderr.write(
            "appendix.recommended %d が listed %d を超えている（`※ 推奨:` は付録に並べた行に付ける"
            "マーカーなので、列挙件数を超えることはない）\n" % (apx["recommended"], apx["listed"]))
        sys.exit(1)

av = payload.get("adversarial_verify")
if isinstance(av, dict) and isinstance(av.get("inflated_axes"), dict):
    axes_total = check_demote_types(av["inflated_axes"], "adversarial_verify", "inflated_axes")
    infl = av.get("severity_inflated")
    if isinstance(infl, int) and not isinstance(infl, bool) and axes_total != infl:
        sys.stderr.write(
            "inflated_axes の合計 %d が severity_inflated %d と一致しない\n"
            "**軸が返らなかった・語彙外だった件は `unknown` に落とす**（型が取れなくても件数は"
            "落とさない）。反証プロンプトの axis 語彙は旧版の references/prompts/adversarial-verify.md（#712 で外した）\n"
            % (axes_total, infl)
        )
        sys.exit(1)

if isinstance(bt, dict) and isinstance(bt.get("demoted_types"), dict):
    dem_total = check_demote_types(bt["demoted_types"], "below_threshold_counts", "demoted_types")
    # **SEVS の型は上のブロックで検証済み**（`bt` が dict なら 4 キーとも非負整数を通っている）。
    # ここで再判定を挟むと**通らない分岐**になり、壊しても誰も気づかない
    below_total = sum(bt[k] for k in SEVS)
    if dem_total > below_total:
        sys.stderr.write(
            "demoted_types の合計 %d が below_threshold_counts の合計 %d を超えている\n"
            "**跨ぐ降格で落ちた指摘は `## below-threshold` に計上されている**ので、"
            "内訳が本体を超えるのは二重計上か本体への足し忘れ"
            "（orchestration-measurement.md `## 16`）\n"
            % (dem_total, below_total)
        )
        sys.exit(1)

# ---- 動的層の `skip_reason` の語彙検証（v2.79.0 / `missing_coverage` と同型） ----
# **正本（`## 16`）は層ごとに語彙を決めているのに検証が無かった** — `missing_coverage` が
# 「規約だけでは守られず実データに自由文が 12 種混入していた」（issue #132）のとまったく
# 同じ型で、実測でも `no-surface` が `surface-none` / `surface-not-detected` に割れていた
# （全リポジトリ 91 件のうち 3 件。うち 1 件は #132 の対策より後）。retro の skip 理由集計は
# `group_by` なので、**綴りが割れると「どのゲートで落ちているか」という唯一の用途が
# その件数ぶん消える**。しかも消えたことが `unknown` ではなく別バケツとして出るので、
# 集計を見ても欠測に見えない。
#
# **語彙外は fail-fast**（`missing_coverage` と同じ理由 — 正しい値は呼び出し側が知っており、
# 落として直させても情報は失われない。黙って正規化はしない＝どれに寄せるかを推測すると
# 別の綴り割れを作る）。**`fired=false` なのに `skip_reason` が無い回は gap に倒す**
# （下の `payload:<field>.fired` と同じ流儀。書き忘れは寄せ先を推測できないので、
# 落とす側ではなく可視化する側に置く）。
#
# `effort`（3 層）と `size-tier`（meta）は**退役語彙**（2026-12-10 決定 / #655）。動的層の起動が実行時
# effort と規模帯に依らなくなったので新しい回は出さないが、旧 payload の検証のために許容値には残す。
# 新しい回が出したことは下の RETIRED_SKIP_REASONS で gap と WARN にする
#
# `builtin` は self-review と review がこの 3 層を持たないことを示す理由（中核は組み込みの `/code-review` / #691・#712）。
# `builtin_review` は組み込みを包む agent の層（`skill-error` = Skill が失敗した / `unparsed` = 戻り値の
# JSON 配列を読めない / `wrapper-failed` = 包む agent が起動し直しても結果を返さない / `no-delta` = 見る差分が無い）。
# `comment_accuracy` は comment-accuracy の reviewer（#701・#712。`no-signal` = コメントの変更も
# behavior-change も、値を書く行（format-write の候補を見て判断 / #709）も無い / `scope` = `--focus` / `--exclude` で対象外（self-review だけ）/ `no-delta` = delta が空で
# 前回の対象にも無い（self-review だけ）/ `emergency` = review の `--emergency`）。
# `claude_md_compliance` は CLAUDE.md が指す規約の文書と照合する reviewer（#774。`no-rule-docs` = 候補が 0 件 /
# `not-rules` = 不明の候補だけで、どれも規約でないと判断した / ほかは `comment_accuracy` と同じ）。
# `comment_polish` はコメント推敲の専任 agent（self-review だけ / #717。`no-delta` = delta が空 / `no-code-file` =
# 変更が md だけ / `no-signal` = コメントの変更が無い / `scope` = `--focus` / `--exclude` で対象外）
#: 中核が組み込みの `/code-review` の skill（#691・#712）
BUILTIN_CORE_PLUGINS = ("code-review:self-review", "code-review:review")
SKIP_REASONS = {
    "adversarial_verify": ("effort", "config", "scope", "emergency", "no-eligible-findings", "builtin"),
    "recall_skeptic":     ("effort", "config", "no-surface", "emergency", "scope", "builtin"),
    "meta_reviewer":      ("effort", "config", "no-high-severity", "size-tier",
                           "emergency", "scope", "builtin"),
    "md_polish":          ("no-md-prose", "embed", "scope", "not-installed"),
    "builtin_review":     ("skill-error", "unparsed", "wrapper-failed", "no-delta"),
    "comment_accuracy":   ("no-signal", "scope", "no-delta", "emergency"),
    "claude_md_compliance": ("no-rule-docs", "not-rules", "scope", "no-delta", "emergency"),
    "comment_polish":     ("no-delta", "no-code-file", "no-signal", "scope"),
}
#: 新しい回が出すはずのない skip_reason（#655）。publish は新しい回しか通さないので、ここで拾えば旧データを
#: 巻き込まない。**fail-fast にしない** — 計測の 1 回分を丸ごと失うより、gap（`payload:<field>.skip_reason.retired`）
#: と WARN で可視化する（#132「黙って正規化しない」と同じく、値は書き換えない）
RETIRED_SKIP_REASONS = {
    "adversarial_verify": ("effort",),
    "recall_skeptic":     ("effort",),
    "meta_reviewer":      ("effort", "size-tier"),
}
for field, allowed in SKIP_REASONS.items():
    d = payload.get(field)
    # **`fired` が厳密に False の回だけ見る**。層ごとの欠落・`fired` の欠落は下の gap 側の
    # 担当で、ここで拾うと同じ欠落に 2 つの是正先が立つ
    if not isinstance(d, dict) or d.get("fired") is not False:
        continue
    sr = d.get("skip_reason")
    # `builtin` は中核が組み込みの skill（self-review と review / #691・#712）の 3 層だけの理由。
    # 他の publisher（旧版の名前・手で渡した名前）では語彙外
    if sr == "builtin" and os.environ.get("REVIEW_PLUGIN") not in BUILTIN_CORE_PLUGINS:
        allowed = tuple(a for a in allowed if a != "builtin")
    if field in ("comment_accuracy", "claude_md_compliance"):
        not_for = {"code-review:self-review": ("emergency",), "code-review:review": ("scope", "no-delta")}
        allowed = tuple(a for a in allowed if a not in not_for.get(os.environ.get("REVIEW_PLUGIN"), ()))
    if sr is not None and sr not in allowed:
        sys.stderr.write(
            "%s.skip_reason が語彙外: %s\n"
            "許容値は %s（正本: references/orchestration-measurement.md `## 16`）。\n"
            "**理由の補足はレポート本文に書く** — payload は集計用で、綴りが割れると "
            "group_by が成立しない。**フィールドごと落として通さないこと**（欠落は "
            "measurement_gaps に記録される）\n"
            % (field, json.dumps(sr, ensure_ascii=False), " / ".join(allowed))
        )
        sys.exit(1)

# ---- `recall_skeptic.launch` の語彙検証（v2.113.0 / GitHub issue #216） ----
# 起動経路の自己申告（`rider` = reviewer wave に相乗り / `fallback` = reviewer 完了後の単独 1 体）。
# 期待 wave 本数の skeptic 控除はこれだけで決め、位置ヒューリスティック（`lib/wave_expect.py`
# の `skeptic_tail_solo`）は申告の無い旧イベント専用に降格した。語彙外は `skip_reason` と同じ
# 理由で fail-fast（正しい値は呼び出し側が知っている）。**`null` は語彙外ではない**
# （`fired=false` の回はテンプレートどおり `null` を書く。`fired=true` で `null` なら下の gap）
_sk_launch_obj = payload.get("recall_skeptic")
if isinstance(_sk_launch_obj, dict) and _sk_launch_obj.get("launch") is not None \
        and _sk_launch_obj.get("launch") not in SKEPTIC_LAUNCH:
    sys.stderr.write(
        "recall_skeptic.launch が語彙外: %s\n"
        "許容値は %s（正本: references/orchestration-measurement.md `## 16`）。"
        "**フィールドごと落として通さないこと**（欠落は measurement_gaps に記録され、"
        "集計は位置判定に落ちる）\n"
        % (json.dumps(_sk_launch_obj.get("launch"), ensure_ascii=False),
           " / ".join(SKEPTIC_LAUNCH))
    )
    sys.exit(1)

# duration_* は常にスクリプト側の値で上書きする（呼び出し側が渡していても勝つ）
payload.update(json.loads(os.environ["REVIEW_DURS"]))

# agents.explorer_waves も同じくマーカー由来の値で上書きする（自己申告させない）。
# 一括発行が守られていれば explorer 起動時 1 / 未起動 0。2 以上は wave 1 本ぶんの損失
# **変数名を `waves` にしない**（v2.88.2 / セルフレビューで実測）。下の dispatch ブロックが
# `waves = disp.get("waves")`（**総** wave 数）で同名変数を上書きするため、末尾の
# 「explorer wave が N 本ある」WARN が総 wave 数を読んでいた。explorer + reviewer の
# 2 wave は設計上正当なので、**layered な全レビューで偽陽性が出続けていた**（v2.84.0 で混入）。
# しかも `elif "explorer-wave" in gaps:` の本物の打点漏れ警告が到達不能になっていた
explorer_waves = int(os.environ.get("REVIEW_EXPLORER_WAVES") or 0)
agents = payload.get("agents")
if not isinstance(agents, dict):
    agents = {}
    payload["agents"] = agents
agents["explorer_waves"] = explorer_waves
launched = agents.get("explorer")

# **申告体数**（自己申告の `agents` 内訳の合計）。tokens ブロックの sub 空振り判定と
# 下の dispatch ブロックの `agents-mismatch` 突合が同じ値を要るので、一度だけ出して共有する。
# 突合の allow-list は `orchestration-measurement.md ## 16`（`agents` は動的層を含まない
# 契約なので、meta / skeptic は別フィールドの `fired` から足す）。
declared_agents = sum(v for k, v in agents.items()
                      if k in ("explorer", "reviewer", "specialist", "round2", "verify")
                      and isinstance(v, int) and not isinstance(v, bool))
declared_agents += sum(1 for f in ("recall_skeptic", "meta_reviewer", "md_polish")
                       if isinstance(payload.get(f), dict) and payload[f].get("fired") is True)
# 組み込みを包む agent（起動し直した体を含む）とコメント推敲の専任 agent（#691）。`comment_polish.fired` は
# 旧形の payload では「reviewer に B 系統を連結した」の意味で体を増やさないので、`builtin_review` を持つ回だけ足す
_br_decl = payload.get("builtin_review")
if isinstance(_br_decl, dict):
    _launched = _br_decl.get("launched")
    if (isinstance(_launched, int) and not isinstance(_launched, bool) and
            _launched > 0):  # mutation-ok: 0 は足しても変わらない
        declared_agents += _launched
    if isinstance(payload.get("comment_polish"), dict) and payload["comment_polish"].get("fired") is True:
        declared_agents += 1

# 欠測マーカーの識別子。explorer wave の欠測だけは「起動したのに打点が無い」ときのみ
# gap であり、explorer 未起動なら該当なしなので、体数を知っているここで足す
gaps = [g for g in os.environ.get("REVIEW_MEASUREMENT_GAPS", "").split() if g]
if isinstance(launched, int) and launched >= 1 and explorer_waves == 0:
    gaps.append("explorer-wave")

# 上の語彙検証を「フィールドを消す」で回避されると、綴り割れの代わりに**静かな全欠測**になる。
# 欠落は空配列（＝欠損観点なし）と区別して可視化する（issue #132）
if mc is None:
    gaps.append("payload:missing_coverage")

# 遅れて publish した self-review（issue #133）。`duration_min` は -1 に倒してあるので、
# **なぜ欠測なのか**をここで残す（打点漏れと区別できないと是正先が分からない）
if os.environ.get("REVIEW_LATE_PUBLISH") == "1":
    gaps.append("late-publish")

# ---- 版マーカー（定数）の注入（GitHub issue #125） --------------------------
# 版マーカーは「常に N を入れる」定数なのに **LLM が手書きする 15 フィールドの一部**だった。
# テンプレート追従は version drift 中に漏れうる（実測: `recall_skeptic.gate_schema` に
# 導入後の miss / `calibration_schema` はテンプレ更新の 2 版跨ぎで落ちた）。落ちると
# サンプルが**逆の版バケツに入って集計を汚す**ので、単なる欠測より悪い。
#
# 本スクリプトは版付きディレクトリ（`.../code-review/<version>/scripts/`）配下にあり
# **自分の版の定数を知っている**ので、ここで上書きすれば手書き失敗モードが構造的に消える
# （`duration_*` / `explorer_waves` / `measurement_gaps` / `diff_digest` と同じ方式）。
#
# **正本は references/orchestration-measurement.md `## 16`。値を変えるときは両方を直す。**
SCHEMA_MARKERS = {
    "findings_class":     {"schema": 1},
    "pre_adjust_counts":  {"schema": 2},
    "below_threshold_counts": {"schema": 1},
    "appendix":           {"schema": 1},
    "adversarial_verify": {"calibration_schema": 3, "gate_schema": 3},
    "recall_skeptic":     {"attribution_schema": 2, "gate_schema": 5},
    "meta_reviewer":      {"gate_schema": 4},
    "md_polish":          {"gate_schema": 1},
    "builtin_review":     {"gate_schema": 1},
    "comment_accuracy":   {"gate_schema": 1},
    "claude_md_compliance": {"gate_schema": 1},
    "comment_polish":     {"gate_schema": 2},
}
#: self-review だけに載るフィールド。review の publish では不在が正常なので gap を立てない
#: （立てると review の毎回に `payload:<field>` と欠測の WARN が出る）
SELF_REVIEW_ONLY = ("md_polish", "comment_polish")
#: 中核が組み込みの skill（self-review と review）だけに載るフィールド（#691・#712）
BUILTIN_CORE_ONLY = ("builtin_review", "comment_accuracy", "claude_md_compliance")
is_self_review = os.environ.get("REVIEW_PLUGIN") == "code-review:self-review"
is_builtin_core = os.environ.get("REVIEW_PLUGIN") in BUILTIN_CORE_PLUGINS
for field, marks in SCHEMA_MARKERS.items():
    d = payload.get(field)
    if isinstance(d, dict):
        d.update(marks)          # 呼び出し側が渡していてもスクリプト側が勝つ
    elif (field in SELF_REVIEW_ONLY and not is_self_review) \
            or (field in BUILTIN_CORE_ONLY and not is_builtin_core):
        continue
    else:
        # 層のオブジェクトごと落ちた回。版マーカーだけ作っても中身が無いので**注入しない**
        # （空の dict は retro の母集団に「起動記録なし」として混ざる）。可視化だけする
        gaps.append("payload:%s" % field)

# **`pre_adjust_counts` の語彙違反を可視化する**（GitHub issue #203）。契約は
# `{blocker, critical, major, minor}`（`orchestration-measurement.md ## 16` の payload
# テンプレート）だが、**対になる `below_threshold_counts` にしか検証が無かった**。
# 実データで `{threshold, pre_major, pre_minor}` と埋めた回が素通りし、`pre_major: 11`
# ＝ MAJOR 11 件の検出が、集計側で `pre.get("major")` → **0 として計上されていた**。
#
# **`schema` は上のループで既に注入されている**のがこの穴の質の悪いところで、下流からは
# 「旧版で publish された回」と「語彙を間違えた回」が区別できない。層別の原則
# （「フィールドの有無が版マーカー」）が、契約外の payload に対して成立しなくなる。
#
# **fail-fast にしない**（`below_threshold_counts` とは非対称にする）。あちらは
# 「本文を書いてから捨てた」と「件数だけ返した」の分離が唯一の用途なので汚染を通すと
# 意味が消えるが、こちらは**止めるとその回の計測が丸ごと消える**（`agents-mismatch` /
# `axis-unknown` と同じ判断）。gap を立てて集計側が母集団から外せる形にする。
_pre = payload.get("pre_adjust_counts")
if isinstance(_pre, dict) and not all(
        isinstance(_pre.get(k), int) and not isinstance(_pre.get(k), bool) for k in SEVS):
    gaps.append("payload:pre_adjust_counts.vocab")
    sys.stderr.write(
        "WARN: pre_adjust_counts の語彙が契約外（%s の 4 つとも非負整数で必須 / 実際のキー: %s）。"
        "集計側はこの回を歩留まり・検出内訳の母集団から外す — 件数は失われる\n"
        "  → 正本の payload テンプレートは orchestration-measurement.md `## 16`"
        "（SKILL 本文にはキー名が無いので、埋める側はそちらを引く）\n"
        % (" / ".join(SEVS), ", ".join(sorted(k for k in _pre if k != "schema")) or "(なし)")
    )

# **入れ子から昇格した回は `payload:report_counts.nested` を立てる**（GitHub issue #238）。
# 昇格は冒頭で済んでおり、欠測はそこで fail-fast しているので、ここに来る回は 4 キーが揃っている。
# 値は救われたがフラット規約は破られている — その事実を別識別子で残す
# （旧版の `report_counts.missing` とは排他。同じ回で 2 つ立てると欠測内訳の是正先が割れる）
# `severity_threshold` も同じ扱い（GitHub issue #252）。**入れ子と欠落は排他**（昇格できた回は
# 欠落ではない）。どちらも WARN を出す — 誤置は埋める側に届かないと直らない（#208 と同じ理由）
if _threshold_parent is not None:
    gaps.append("payload:severity_threshold.nested")
    sys.stderr.write(
        "WARN: severity_threshold が `%s` の中にあった。トップレベルへ昇格して層別に使うが、"
        "契約は**トップレベルの 1 キー**\n"
        "  → 正本の payload テンプレートは orchestration-measurement.md `## 16`\n"
        % _threshold_parent
    )
elif payload.get("severity_threshold") is None:
    gaps.append("payload:severity_threshold")
    sys.stderr.write(
        "WARN: severity_threshold が無い（入れ子にも語彙内の値が 1 つに決まらない）。この回は"
        "歩留まり・検出内訳で `threshold=?` 層に入り、主層から外れる — 実効閾値をトップレベルに書く\n"
        "  → 正本の payload テンプレートは orchestration-measurement.md `## 16`\n"
    )

# ---- 閾値の出どころ（GitHub issue #277） ----------------------------------------
# 判定の規則は `lib/severity_threshold.py` の `threshold_source`。呼び出し側が書いた値は捨てる
# （`invocation` と同じく機械判定だけを載せる）。読めないものは欠測として扱い、gap は立てない —
# 実効値（層別キー）は生きていて、出どころは #275 の効果測定にしか使わない
payload.pop("severity_threshold_source", None)
def _read_doc_only(path):
    try:
        with open(path, encoding="utf-8") as f:
            m = re.search(r"^doc_only=([01])$", f.read(), re.M)
    except OSError:
        return None
    return int(m.group(1)) if m else None
_source = threshold_source(payload.get("severity_threshold"),
                           read_user_threshold(os.environ["REVIEW_USER_SETTINGS"]),
                           _read_doc_only(os.environ["REVIEW_SIZE_FILE"]),
                           "self-review" if os.environ.get("REVIEW_PLUGIN", "").endswith(":self-review") else "review")
if _source is not None:
    payload["severity_threshold_source"] = _source

# ---- 範囲（`review_scope` / GitHub issue #313）------------------------------------
# 書くのは triage-signals.sh だけ（size ファイルの `scope_mode=` 等）。mode はファイルの有無ではなく行の中身で
# 持つ — 有無で持つと前の回の残骸で mode が化ける。呼び出し側が書いた値は捨てる。行が無い回（旧版・
# triage を経ていない回）は載せず、gap も立てない（retro は無い回を full として読む）
payload.pop("review_scope", None)
def _read_size_kv(path):
    try:
        with open(path, encoding="utf-8") as f:
            return dict(line.split("=", 1) for line in f.read().splitlines() if "=" in line)
    except OSError:
        return {}
_kv = _read_size_kv(os.environ["REVIEW_SIZE_FILE"])
if _kv.get("scope_mode") in ("delta", "full"):
    _scope = {"schema": 1, "mode": _kv["scope_mode"]}
    if _scope["mode"] == "delta":
        # `str.isdigit` は全角数字なども通すので使わない
        if re.fullmatch(r"[0-9]+", _kv.get("delta_lines", "")):
            _scope["delta_lines"] = int(_kv["delta_lines"])
        if _kv.get("delta_size_tier") in ("small", "medium", "large"):
            _scope["delta_size_tier"] = _kv["delta_size_tier"]
    payload["review_scope"] = _scope

# ---- レビューした内容の tree（`reviewed_tree` / GitHub issue #429）-------------------------
# commit の後の hook（hooks/scripts/receipt-log.sh）が照合に使う。書くのは triage-signals.sh だけで、
# 呼び出し側が書いた値は捨てる。self-review の回だけ載せ、行が無い回（旧版・tree を作れなかった回）は gap を立てない
payload.pop("reviewed_tree", None)
_rt = _kv.get("reviewed_tree", "")
if is_self_review and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", _rt):
    payload["reviewed_tree"] = _rt

# ---- review の種類（`review_kinds` / GitHub issue #676）------------------------------------
# 書くのは triage-signals.sh だけ（size ファイルの `review_kinds=`。規則は triage-guide.md `## 2.6`）で、呼び出し側が
# 書いた値は捨てる。review と self-review の両方に載せる。行が無い回（旧版・triage を経ていない回・numstat を取れなかった回）
# は載せず、gap も立てない。値が空なら空配列（diff のファイルがすべて生成物・vendor かバイナリ）。並びは REVIEW_KINDS の順に揃える。
# 語彙の外は止める — triage-signals.sh と publish は同じ版から読まれるので、外れるのは size ファイルが壊れたか、
# 規則と語彙の片方だけを直した回で、通すと集計の層が割れる（review_mode と同じ扱い）
REVIEW_KINDS = ("implementation", "instruction", "document")
payload.pop("review_kinds", None)
if "review_kinds" in _kv:
    _kinds = _kv["review_kinds"].split(",") if _kv["review_kinds"] else []
    if [k for k in _kinds if k not in REVIEW_KINDS]:
        sys.stderr.write(
            "review_kinds が語彙の外: %s（size ファイルの値。許容値は %s をカンマで区切ったもの）。\n"
            "triage-signals.sh を回し直してから publish をやり直す（この回の計測は書き込んでいない）。\n"
            % (json.dumps(_kv["review_kinds"], ensure_ascii=False), " / ".join(REVIEW_KINDS))
        )
        sys.exit(1)
    payload["review_kinds"] = [k for k in REVIEW_KINDS if k in _kinds]

# ---- 指摘ごとの記録（`finding_ledger` / GitHub issue #677）-------------------------------
# 組むのは publish だけ（入力はオーケストレーターが `ledger_file=` へ書いた申告。検査と種類・要素の割り当て・
# パスと本文の除去は `lib/finding_ledger.py`）で、呼び出し側が payload に書いた値は捨てる。
# 入力ファイルが無い回は書き忘れなので、載せずに gap を立てる（0 件の回も `{"findings":[]}` を書く契約）。
# 語彙の外の値と、本文の件数と報告件数の食い違いは止める — 通すと種類 × severity の層が報告とずれ、
# 段 3 の精度の分母が壊れる。失敗回は入力ファイルが残るので、直して同じ引数で再実行できる
payload.pop("finding_ledger", None)
_ledger_path = os.environ.get("REVIEW_LEDGER_FILE", "")
if not (_ledger_path and os.path.isfile(_ledger_path)):
    gaps.append("payload:finding_ledger")
else:
    def _ledger_fail(msg):
        sys.stderr.write(
            "finding_ledger の入力が契約に合わない: %s\n"
            "入力ファイル（%s）を orchestration-measurement.md `## 16` の形に直して publish をやり直す"
            "（この回の計測は書き込んでいない）。\n" % (msg, _ledger_path))
        sys.exit(1)
    try:
        with open(_ledger_path, encoding="utf-8") as _fh:
            _ledger_doc = json.load(_fh)
    except (OSError, ValueError) as e:
        _ledger_fail("JSON として読めない（%s）" % e)
    try:
        _ledger_items = finding_ledger.validate(_ledger_doc)
    except finding_ledger.LedgerError as e:
        _ledger_fail(str(e))
    _ledger_diff = finding_ledger.count_mismatch(_ledger_items, payload)
    if _ledger_diff:
        _ledger_fail("本文（report=body）の件数が報告件数と一致しない（%s）" % " / ".join(_ledger_diff))
    payload["finding_ledger"] = finding_ledger.build(
        _ledger_items, payload,
        finding_ledger.read_kinds(os.environ.get("REVIEW_KINDS_FILE", "")),
        os.environ.get("REVIEW_WT_ROOT", ""),
        finding_ledger.old_side(os.environ.get("REVIEW_DIFF_FILE", "")))

# ---- 回し直し（`rerun` / GitHub issue #643）------------------------------------------
# 書くのは prior-fixes.sh の rerun-state だけ（上の bash が読んだ値）で、呼び出し側が書いた値は捨てる。
# publish はその回の Step 7 より前に走るので、`reruns` / `max_reruns` / `at_cap` は**この回**、`prev_fix` は
# **同じ作業ツリーの前の Step 7**（after-fix が残した結果。1 回の Step 7 につき 1 回だけ載る）。
# self-review の回だけ載せ、値が揃わない回（記録を読めない・旧版）は載せず、gap も立てない
payload.pop("rerun", None)
def _rerun_from_state(text):
    kv = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    def _int(key):
        v = kv.get(key, "")
        return int(v) if re.fullmatch(r"[0-9]+", v) else None
    reruns, max_reruns = _int("reruns"), _int("max_reruns")
    if reruns is None or max_reruns is None or kv.get("at_cap") not in ("0", "1"):
        return None
    out = {"schema": 1, "reruns": reruns, "max_reruns": max_reruns, "at_cap": kv["at_cap"] == "1"}
    if kv.get("prev_next") in ("none", "rerun", "stop"):
        prev = {"next": kv["prev_next"]}
        for key in ("reruns", "max_reruns", "changed_files", "changed_lines"):
            v = _int("prev_" + key)
            if v is not None:
                prev[key] = v
        if kv.get("prev_rereviewed") in ("0", "1"):
            prev["rereviewed"] = kv["prev_rereviewed"] == "1"
        out["prev_fix"] = prev
    return out
if is_self_review:
    _rerun = _rerun_from_state(os.environ.get("REVIEW_RERUN_STATE", ""))
    if _rerun is not None:
        payload["rerun"] = _rerun

# **plan を呼ぶはずの回に plan ファイルが無い**（GitHub issue #387）。plan ファイルは triage-signals.sh が
# 毎回の冒頭で消すので、ここで無ければその回は `plan-reviewers.sh plan` を呼んでいない（check だけ呼んだ回も
# check が古い plan で通らないので同じ）。呼ぶはずの回は self-review が「delta が空でない回」（full か、
# delta で `delta_files` が 1 以上）、review が default の回（payload の `review_mode`）。どちらも仕様ソースを得るために呼ぶ
# （review の Step 3 の 3.2（skills/review/references/step-3.md）/ GitHub issue #712）。
# 判定の結果は `plan_expected`（True / False / 判定できない回は None）に載せる。retro は `plan` gap の率を
# True の回だけを分母に出す（判定できない回・呼ばない回を分母に入れると率が薄まる）。呼び出し側が書いた値は捨てる。
# **判定できない回は立てない** — size ファイルに `scope_mode=` が無い（triage を経ていない回。`review_scope` と
# 同じ扱い）/ delta の回に `delta_files=` が無い。review で `review_mode` が無い回は、SKILL と publish が
# 同じ版から読まれるので旧版の回ではなく書き忘れで、`payload:review_mode` を立てる（plan の判定はしない）。
# **publish は止めない**（計測の欠測であって、止めるとその回の計測が丸ごと消える）
def _plan_expected():
    if os.environ.get("REVIEW_PLUGIN", "").endswith(":review"):
        if "review_mode" not in payload:
            gaps.append("payload:review_mode")
            return None
        return payload["review_mode"] == "default"
    if _kv.get("scope_mode") == "full":
        return True
    if _kv.get("scope_mode") == "delta":
        if not re.fullmatch(r"[0-9]+", _kv.get("delta_files", "")):
            return None
        return int(_kv["delta_files"]) > 0
    return None
payload["plan_expected"] = _plan_expected()
if payload["plan_expected"] and not os.path.isfile(os.environ["REVIEW_PLAN_FILE"]):
    gaps.append("plan")

# **付録と報告件数が、本文を書いた指摘の数を超えた回**（GitHub issue #248）。上限の式と契約 (a) は
# `lib/body_bound.py`。**fail-fast にも WARN にもしない** — 止めるとその回の計測が丸ごと消え
# （`agents-mismatch` と同じ判断）、WARN は既存データで 89 回中 43 回が該当するので鳴りっぱなしになる。
# 判定に要る値が揃わない回は立てない（0 を埋めると上限が下がって違反を作る）。下の汎用の
# 「計測マーカーの欠測」WARN にも載せない（欠測ではなく契約違反で、載せると鳴りっぱなしになる）
_bound = body_bound(payload)
if _bound is not None:
    if _bound["appendix_over"]:
        gaps.append("payload:appendix.exceeds-body")
    if _bound["report_over"]:
        gaps.append("payload:report_counts.exceeds-body")

if _nested_parent is not None:
    gaps.append("payload:report_counts.nested")
    sys.stderr.write(
        "WARN: 報告件数が `%s` の入れ子で渡された。トップレベルへ昇格して集計には載せるが、"
        "契約は**フラットな `blocker_count` / `critical_count` / `major_count` / `minor_count`**\n"
        "  → 正本の payload テンプレートは orchestration-measurement.md `## 16`\n"
        % _nested_parent
    )

# **`agents` の語彙も検証する**（GitHub issue #208）。`pre_adjust_counts` と対称で、
# **fail-fast にしない**理由も同じ（止めるとその回の計測が丸ごと消える）。
#
# **契約は 7 キーで、体数はそのうち先頭 5 つだけ**（`orchestration-measurement.md ## 16`）。
# `verify_findings` は件数・`explorer_waves` は wave 本数で、どちらも体数ではないが契約内。
# **上の突合用 allow-list（体数 5 キー）をここへ流用しないこと** — `explorer_waves` は
# このスクリプト自身が注入するので、5 キーで判定すると**将来のすべての publish が
# 偽陽性**になる（実測: ローカル 15 件の判定対象すべてが 5 キー外を持ち 100%。
# 7 キー契約なら 2 件 ＝ 13%）
AGENT_KEYS = ("explorer", "reviewer", "specialist", "round2", "verify",
              "verify_findings", "explorer_waves")
_extra = sorted(k for k in agents if k not in AGENT_KEYS)
if _extra:
    gaps.append("payload:agents.vocab")
    sys.stderr.write(
        "WARN: agents に契約外のキーがある（%s）。契約は %s の 7 つで、動的層は専用フィールド"
        "（`recall_skeptic` / `meta_reviewer` / `md_polish` の `fired`）から数える。**キーを足すのではなく"
        "契約どおりの名前に直す** — 綴り違いは黙って 0 として集計され、`agents` は体数中央値・"
        "fleet 相関・1 体あたり cache_read のすべての分母になる\n"
        "  → 正本は orchestration-measurement.md `## 16`\n"
        % (", ".join(_extra), " / ".join(AGENT_KEYS))
    )

# **体数キーが 1 つも無い回**（#208）。retro の `total_agents()` が `None` を返して
# その回を黙って母集団から落とす。落とすこと自体は正しいが、**落ちた事実が残らない**ので
# 「体数を申告し忘れた回」と「そもそも旧版で agents が無い回」を後から区別できない
if not any(isinstance(agents.get(k), int) and not isinstance(agents.get(k), bool)
           for k in AGENT_KEYS[:5]):
    gaps.append("payload:agents.empty")
    sys.stderr.write(
        "WARN: agents に体数キー（%s）が 1 つも無い。集計側はこの回を体数・相関の母集団から"
        "外す — 起動した体数は失われる\n" % " / ".join(AGENT_KEYS[:5])
    )

# 発火記録（`fired` / `skip_reason`）は実行時の事実なのでスクリプトからは注入できない。
# **落ちたことだけは検知する** — `fired` が無いと retro は「走らなかった」と「走れる対象が
# 無かった」を区別できず、ゲート設計の妥当性を計測で判断できなくなる（issue #129）
for field in ("adversarial_verify", "recall_skeptic", "meta_reviewer", "md_polish", "comment_accuracy",
              "claude_md_compliance", "comment_polish"):
    d = payload.get(field)
    if not isinstance(d, dict):
        continue
    if "fired" not in d:
        gaps.append("payload:%s.fired" % field)
    # **`fired=false` なのに理由が無い回**（v2.79.0 / 実測 8/49 件）。retro の skip 理由集計では
    # `unknown` に化けるが、それだけでは「書き忘れ」と「その層に語彙が無い」を区別できない。
    # 上の語彙検証が語彙外を落とすので、**残る汚染はこの経路だけ**になる
    elif d.get("fired") is False and d.get("skip_reason") is None:
        gaps.append("payload:%s.skip_reason" % field)
        # **`recall_skeptic` だけは `surface` から理由を導出する**（v2.119.2 / GitHub issue #222。
        # 実測の欠測 9 件はすべて `surface=false`）。`## 16` の対応表は `surface=false` を最初に
        # 評価して `no-surface` を採るので、導出結果は申告されるべき値と一致する。
        # **gap は消さない** — 書き忘れ率は引き続き観測対象で、「gap あり かつ 値あり」が
        # 導出由来の印になる（下流が「書き忘れが直った」と読まないため）。
        # **`surface=true` の回は導出しない**（config / scope / emergency を判別できない。旧版は effort もありえた）。
        # `surface` の欠落・非 bool も同じ扱いで、推測で埋めると別の汚染を作る。
        # 再レビューと delta の回も導出しない — surface を問わず skeptic を起動する回なので、
        # 起動しなかった理由は `no-surface` ではなく config か scope になる（#638）。
        # 申告済みの値は触らない（この分岐は欠落時だけ通る。#132「黙って正規化しない」）
        try:
            _rr = (json.loads(os.environ.get("REVIEW_INVOCATION") or "") or {}).get("rereview") is True
        except (ValueError, AttributeError):
            _rr = False
        _delta = (payload.get("review_scope") or {}).get("mode") == "delta"
        if field == "recall_skeptic" and d.get("surface") is False and not _rr and not _delta:
            d["skip_reason"] = "no-surface"
            sys.stderr.write(
                "WARN: recall_skeptic.skip_reason が無いので surface=false から no-surface を"
                "導出した（gap は残す / #222）。payload テンプレートでは fired=false なら理由を埋める\n"
            )
    # **skeptic が起動したのに起動経路の申告が無い回**（v2.113.0 / #216）。集計は位置判定に
    # 落ちるが、それが暫定措置であることを可視化する（語彙外は上で落としてあるので、残るのは
    # 書き忘れだけ）
    elif field == "recall_skeptic" and d.get("fired") is True \
            and d.get("launch") not in SKEPTIC_LAUNCH:
        gaps.append("payload:recall_skeptic.launch")

# 退役した review のモードを出した新しい回（#712）。語彙内なので fail-fast は通るが、`plan_expected` が
# False になり、plan を呼ばなかった回の `plan` gap が黙って消える
if payload.get("review_mode") in RETIRED_REVIEW_MODES:
    gaps.append("payload:review_mode.retired")
    sys.stderr.write(
        "WARN: review_mode が退役語彙（%s）。今の review のモードは `default` と `emergency` だけ"
        "（#712。review の Step 3 の 3.1）\n" % payload["review_mode"]
    )

# **退役した skip_reason を出した新しい回**（#655）。語彙内なので上の fail-fast は通るが、起動条件が
# 変わった後の回では出ないはずの値で、出たなら SKILL 本文が旧手順のまま読まれている
for field, retired in RETIRED_SKIP_REASONS.items():
    d = payload.get(field)
    if isinstance(d, dict) and d.get("fired") is False and d.get("skip_reason") in retired:
        gaps.append("payload:%s.skip_reason.retired" % field)
        sys.stderr.write(
            "WARN: %s.skip_reason が退役語彙（%s）。動的層の起動は実行時 effort と規模帯に依らない"
            "（#655）ので、起動条件の skip 理由で書き直す（正本: orchestration-measurement.md `## 16`）\n"
            % (field, d.get("skip_reason"))
        )

# 型別内訳の記録漏れ（issue #150）。**「その型が無かった」と「数えなかった」を潰さない**ため、
# 内訳が要る回（降格が実際に起きた回）に限って gap を立てる。層ごとスキップした回や
# 閾値未満が 0 件の回まで gap にすると、記録漏れの信号がノイズに埋もれる
#
# **ネストを 1 段間違えた回を「欠測」と呼ばない**（GitHub issue #208）。埋める側は
# `## 16` のテンプレートを見て親オブジェクトの外へ書いてしまうことがあり（実測 5 件）、
# 上の不在判定は親の中しか見ないので**同じ回が「記録漏れ」として集計され、是正先
# （ネストを戻す）が読めなくなる**。別識別子で立てて `gap_hint` を分ける。
#
# **値は救わない**（正しい位置へ移さない）。`missing_coverage` の「黙って正規化はしない」
# と `pre_adjust_counts` を fail-fast にしなかった判断に揃える — publish が書き換えると、
# 埋める側は誤りに気づかないまま同じ誤置を続ける。
#
# **不在 gap と違って条件を付けない**（上の 2 つは「内訳が要る回に限る」）。誤置は
# 件数に関係なく契約違反で、しかも件数は誤った場所にあるので参照できない
_misplaced = [c for c in ("inflated_axes", "demoted_types") if c in payload]
for _c in _misplaced:
    gaps.append("payload:%s.misplaced" % _c)
    sys.stderr.write(
        "WARN: %s が payload のトップレベルにある。正しい位置は %s の中で、**この値は"
        "集計されない**（ネストを 1 段戻す）\n"
        "  → 正本の payload テンプレートは orchestration-measurement.md `## 16`\n"
        % (_c, "adversarial_verify" if _c == "inflated_axes" else "below_threshold_counts")
    )

# **誤置と不在は排他にする** — 同じ回で 2 つ立てると、欠測内訳の最多項目が是正先の違う
# 2 系統に割れて読めなくなる（#208 が観測した当の症状）
if isinstance(av, dict) and "inflated_axes" not in av and "inflated_axes" not in _misplaced:
    infl = av.get("severity_inflated")
    if isinstance(infl, int) and not isinstance(infl, bool) and infl > 0:
        gaps.append("payload:adversarial_verify.inflated_axes")
if (isinstance(bt, dict) and "demoted_types" not in bt
        and "demoted_types" not in _misplaced and sum(bt[k] for k in SEVS) > 0):
    gaps.append("payload:below_threshold_counts.demoted_types")

# **軸を寄せ損ねた回を可視化する**（GitHub issue #167）。**`tok` を参照しない gap 判定は
# `REVIEW_TOKENS_WANTED` ブロックに置かない**（v2.88.2 / セルフレビュー）— 置くと
# publish するプラグイン名が増えた瞬間に、この検出だけが何のエラーも出さずに消える。`inflated_axes` / `demoted_types` は
# 反証 agent・reviewer が返す語彙を 4 型へ寄せて数える契約だが、**寄せ漏れは静かに通る** —
# 合計の突合（上の fail-fast）は `unknown` に落としても一致するので検出できない。
# 実測: `intended` 2 件が `base_derived` に寄らず `unknown` に落ち、review 側の唯一の
# 型付きサンプルで `base_derived` を 8% と読むか 23% と読むかが変わった（#150 の判断材料）。
#
# **fail-fast にしない**。`unknown` は「軸が返らなかった」正当な回にも立つ値で、止めると
# その回の計測が丸ごと消える（`agents-mismatch` と同じ判断。合計不一致を落とすのとは非対称で、
# あちらは内訳が本体とずれた時点で切り分けという用途自体が消えるので落とす側）
for _parent, _field, _gap in (("adversarial_verify", "inflated_axes", "axis-unknown"),
                              ("below_threshold_counts", "demoted_types", "demoted-unknown")):
    _d = payload.get(_parent)
    _d = _d.get(_field) if isinstance(_d, dict) else None
    if isinstance(_d, dict) and isinstance(_d.get("unknown"), int) and _d["unknown"] > 0:
        gaps.append(_gap)

# ---- トークン消費と発行パターン（issue #126 / #142 / #143） -----------------
# `agent_prompts` は機械計測の値だけを載せる。呼び出し側が書いた値は捨てる（`models` と同じ fail-closed）
payload.pop("agent_prompts", None)
if os.environ.get("REVIEW_TOKENS_WANTED") == "1" and "session-unresolved" in gaps:
    # **transcript を id から引けなかった回は計測していない**（GitHub issue #246）。原因は 1 つ
    # なので `tokens` / `models` / `dispatch` の gap を重ねて立てない。呼び出し側が書いた値も
    # 捨てる — 残すと LLM が書いた値が機械計測のふりをして残る（下の `models` と同じ fail-closed）
    for _f in ("tokens", "models", "dispatch"):
        payload.pop(_f, None)
    payload["invocation"] = {"via": "unknown", "parent": None, "rereview": None}
elif os.environ.get("REVIEW_TOKENS_WANTED") == "1":
    # **呼び出し経路**（GitHub issue #265）。機械判定の値だけを載せ、呼び出し側が書いた値は捨てる
    try:
        _inv = json.loads(os.environ.get("REVIEW_INVOCATION") or "")
    except ValueError:
        _inv = None
    # `rereview` は修正を確かめる再レビューの申告（GitHub issue #296）。`1 in (True, False)` が真になるので
    # 値の集合ではなく型で見る。判定器が古く鍵を持たないときは None（判定できない）
    if not (isinstance(_inv, dict)
            and _inv.get("via") in ("slash", "skill-tool", "inline", "unknown")
            and (_inv.get("parent") is None or isinstance(_inv.get("parent"), str))
            and (_inv.get("rereview") is None or isinstance(_inv.get("rereview"), bool))):
        _inv = {"via": "unknown", "parent": None}
    payload["invocation"] = {"via": _inv["via"], "parent": _inv.get("parent"),
                             "rereview": _inv.get("rereview")}
    # 判定規則の版（GitHub issue #300 / #301）。鍵の無い判定器の回は載せない（retro は 1 として読む）。
    # `True` も int なので bool を先に外す
    _schema = _inv.get("schema")
    if isinstance(_schema, int) and not isinstance(_schema, bool):
        payload["invocation"]["schema"] = _schema
    # **定型の判定を載せる**（GitHub issue #250）。gap は定型なしの回にしか立たないので、率の分母
    # （判定できた回）はこのフィールドで数える。呼び出し側が書いた値は捨てる（機械判定の値だけ）
    _tpl = os.environ.get("REVIEW_TEMPLATE_STATE")
    payload["report_template"] = _tpl if _tpl in ("present", "absent") else None
    try:
        tok = json.loads(os.environ.get("REVIEW_TOKENS") or "")
    except ValueError:
        tok = None
    main_n = (tok.get("main") or {}).get("n") if isinstance(tok, dict) else None
    if isinstance(tok, dict) and isinstance(main_n, int) and main_n > 0:
        def _k(side, key):
            v = (tok.get(side) or {}).get(key)
            return round(v / 1000.0, 1) if isinstance(v, (int, float)) else None
        payload["tokens"] = {
            # schema 2: `cache_read` 系を追加（GitHub issue #156）。**重み付けコスト
            # （output×5 / cache_write×1.25 / cache_read×0.1）では cache_read が最大**
            # （`pending-optimizations.md ## 計測の基準値` で 45%）なのに、schema 1 は
            # output と main の cache_write しか載せていなかった＝主要項が観測の外にあった。
            # `measure-tokens.sh --json` は元から返しているので取得経路の追加は無い。
            # schema 3: usage を message.id 単位で重複排除した（**スケール変更**。schema 2 までは
            # transcript の行ごとに足していて main.output 2.2〜2.8 倍・sub.cache_read 1.9〜2.4 倍に
            # 膨らんでいた）。retro は下限を 3 に上げて旧値を同じ中央値に混ぜない
            "schema": 3,
            # 窓の種類。`session` は t0 を撮れずセッション全体を集計した回で、レビュー外の
            # 作業が混ざる。**集計側は since-t0 だけを使う**（混ぜると体数との対応が消える）
            "window": os.environ.get("REVIEW_TOKENS_WINDOW") or "session",
            # **どの transcript のどこからを数えたか**を残す。値そのものはもっともらしいので、
            # この 2 つが無いと取り違えを事後に検出する手段が消える
            "session": tok.get("session"), "first_ts": tok.get("first_ts"),
            # **transcript の選び方の版マーカー**（GitHub issue #246）。`env` = `CLAUDE_CODE_SESSION_ID`
            # から引いた。**無い回は旧版の「候補 dir の最新 .jsonl」推定**で、並行セッションや
            # publish 前の `cd` で別セッションの値を載せうる（retro が取り違え疑いを外す）
            "session_source": "env",
            # `mark ext` で sub 側に上限を掛けた回だけ載る（GitHub issue #607）。main と closing の区間には
            # design-review の分が入るので、集計側はこの鍵の有無で層を分ける
            **({"agents_until": tok["agents_until"]} if tok.get("agents_until") else {}),
            "main_output_k": _k("main", "output"),
            "main_cache_write_k": _k("main", "cache_write"),
            "main_cache_read_k": _k("main", "cache_read"),
            "sub_output_k": _k("sub", "output"),
            "sub_cache_write_k": _k("sub", "cache_write"),
            "sub_cache_read_k": _k("sub", "cache_read"),
            # 窓内に usage を持つ subagent の本数（`sub_files` = glob 総数は窓非適用なので
            # 載せない。同じオブジェクトに窓ありと窓なしを混在させない）
            "sub_agents": tok.get("sub_agents"),
        }
        # **体ごとの往復数**（GitHub issue #265）。探索予算の唯一の効くレバーが往復数で（#190）、
        # 合計値だけでは回の中のばらつきと最大値が分からない。transcript は同期しないので
        # payload に載せないと、レビューを回したマシンでしか取れない
        _pa = [r for r in (tok.get("per_agent") or [])
               if isinstance(r, dict) and isinstance(r.get("turns"), int) and r["turns"] > 0]
        if _pa:
            import statistics as _st
            _turns = sorted((r["turns"] for r in _pa), reverse=True)
            _per_turn = [r["cache_read"] / r["turns"] for r in _pa
                         if isinstance(r.get("cache_read"), (int, float))]
            payload["tokens"].update({
                "sub_turns": _turns,
                "sub_turns_max": _turns[0],
                "sub_turns_median": _st.median(_turns),
                # 往復が増えたのか 1 往復の単価が上がったのかを分ける
                "sub_cache_read_per_turn_k_median":
                    round(_st.median(_per_turn) / 1000.0, 1) if _per_turn else None,
            })
        # **sub 側の空振りを欠測に倒す**（GitHub issue #199）。`main.n > 0` を通っても、
        # 申告体数が 1 以上あるのに `sub_agents == 0` なら**窓が sub の transcript を覆って
        # いない**（セッション再開・窓の開始遅れ）。ゼロを実測値として載せると retro の
        # sub 中央値と体数相関を壊す — main 側は `main.n == 0` で同じガードがあるのに、sub 側は
        # `main.n > 0` でありさえすれば 0 が素通りしていた（**非対称**）。`main_*` は生かして
        # `sub_*` だけ None に倒し、別識別子で理由を残す（0 と「測れていない」を潰さない）。
        _sub_n = tok.get("sub_agents")
        if declared_agents >= 1 and isinstance(_sub_n, int) and _sub_n == 0:
            for _f in ("sub_output_k", "sub_cache_write_k", "sub_cache_read_k"):
                payload["tokens"][_f] = None
            gaps.append("tokens-sub")
    else:
        # **`main.n == 0` は「トークンが 0 だった」ではない。** review は必ずメインループの
        # メッセージを出してから publish するので、0 は「transcript を引けなかった」か
        # 「窓が空振りした」を意味する。ゼロを実測値として載せると retro の中央値と
        # 体数相関を壊す（実測: 相関 r が 1.00 → 0.18）。**欠測は誤値より望ましい**
        gaps.append("tokens")

    # **モデル世代**（GitHub issue #169）。`effort` / `size_tier` で
    # 層別する設計だが、Opus 5 と 4.8 が混ざるとその層別が成立しない（実測: 2026-08-24 の
    # 1 日で 3 サンプル中 2 件が 4.8）。世代はユーザーが実行時に選ぶもので（エイリアスは
    # 親世代を継ぐ / `docs/pipeline-design.md`）、**事故ではなく層別キー**として扱う。
    # **tokens とは独立に載せる**（窓が空振りしても世代は拾えることがある / dispatch と同じ流儀）。
    # 自己申告は無い — `measure-tokens.sh` が transcript の `message.model` から機械計測する
    # **呼び出し側が渡した値は捨てる**（`SKILL からは渡さない` 契約の fail-closed 側）。
    # 残すと、transcript を引けなかった回に **LLM が書いた世代が機械計測のふりをして残る**。
    # `models` は「自己申告は無い」ことが値の意味そのものなので、ここは黙って上書きしない
    payload.pop("models", None)
    mdl = tok.get("models") if isinstance(tok, dict) else None
    if isinstance(mdl, dict) and (mdl.get("main_distinct") or mdl.get("sub_distinct")):
        payload["models"] = mdl
    else:
        # 世代が引けない回を黙って落とさない。**「単一世代だった」に倒さない**のが要点で、
        # 倒すと交絡したサンプルが単一世代の分布に混ざる（`tokens` の 0 と同じ理由）
        gaps.append("models")

    # **発行パターンは tokens とは独立に載せる**（GitHub issue #142 / 判定単位は #149）。
    # 窓が空振りして `tokens` が欠測になった回でも、agent の発行元は拾えていることがある。
    # `duration_fleet_min` だけでは「9 体を逐次で回した 89 分」と「1 体が 89 分かかった」を
    # 区別できない。**判定単位は wave**（同一メッセージから出た agent の束）で、層をまたぐ
    # 逐次実行（explorer → reviewer → 反証）は設計上正当なので違反に数えない
    disp = tok.get("dispatch") if isinstance(tok, dict) else None
    if isinstance(disp, dict) and disp.get("verdict") not in (None, "unknown"):
        payload["dispatch"] = disp
        # **警告は `serial` だけ**。`layered`（層ごとの wave）は設計上正当な形なので、
        # 警告すると「⚠️ が出たときだけ行動する」契約が壊れる
        if disp.get("verdict") == "serial":
            sys.stderr.write(
                "WARN: agent を逐次発行している（%s 体 / %s wave / 単独 wave が %s 連続）。"
                "同一フェーズは 1 メッセージで一括発行する（別メッセージにすると main の往復が体数ぶん増え、計測が同じ層を別 wave と数える）"
                " — orchestration-guide.md `## 0`「並列発行の明示」\n"
                "  → **レポート末尾に 1 行追記すること**: "
                "`⚠️ 計測: agent を逐次発行した（一括発行の規約違反 / #142）`\n"
                % (sum(disp.get("wave_sizes") or []), disp.get("waves"), disp.get("max_solo_run"))
            )
        # ---- 自己申告（`agents`）と機械計測（`dispatch.agents`）の突合（issue #154） ----
        # **review 側だけ内訳合計が合わない**（実測: dispatch 28 に対し内訳 19 / 別の回は
        # 27 対 20。self-review は 6/6 件で完全一致）。`agents` は**体数中央値・体数 vs
        # fleet の相関・sub_output_k との相関**すべての分母なので、片方の skill で 3 割
        # 取りこぼしていると **review と self-review を並べた比較が成立しない**。
        #
        # **fail-fast にしない** — 差の存在自体が観測対象で、publish を止めると計測が丸ごと
        # 消える（`inflated_axes` の合計不一致を落とすのと非対称に扱う理由がここ。あちらは
        # 「内訳が本体とずれたら用途が消える」ので落とす側）。まず発生率を測る。
        #
        # **`agents` は動的層を含まない契約**（`## 16`: meta / skeptic は専用フィールドで
        # 観測する）なので、突合の前に `fired` の数を足す。この補正なしで比べると
        # self-review まで恒常的にずれ、**review 固有の欠陥という信号がノイズに埋もれる**。
        declared = declared_agents      # 上で計算済み（tokens ブロックと共有 / #199）
        # **突合の相手は `agents_completed`**（GitHub issue #154）。`dispatch.agents` は
        # 窓内 transcript の総数で、**捨てられた試行と孫 agent を含む**。申告は
        # 「オーケストレーターが起動を決めた層」なので、決定でない再試行と、
        # sub が自分で決めた孫を混ぜると恒常的にずれる。
        #
        # 実測（このリポジトリの回）: agents 23 = completed 10 + abandoned 12 + nested 1 で、
        # completed 10 が申告 10（explorer 2 + reviewer 5 + specialist 2 + skeptic 1）と
        # 層ごとに一致した。#154 が候補に挙げた「層の計上漏れ」はこの回では原因ではない。
        #
        # **`agents` は減らさない** — sub 側トークン集計と同じファイル集合で、
        # 「1 体あたり cache_read」の分母として正しい唯一の値（捨てられた試行も実コスト）
        measured = disp.get("agents_completed")
        if measured is None:            # schema 3 以前は分解が無いので総数と比べる
            measured = disp.get("agents")
            # 組み込みの部分木（fork とその孫 / #691）とレビュー以外の体（#648）は申告に入らないので、
            # 分解できない回も総数から引く
            for _k in ("agents_builtin", "agents_outside"):
                _ab = disp.get(_k)
                if (isinstance(measured, int) and  # mutation-ok: measure-tokens.sh の `agents` と、引く 2 つの体数はいつも int（下の and も同じ）
                        not isinstance(measured, bool)
                        and isinstance(_ab, int) and  # mutation-ok: 同上
                        not isinstance(_ab, bool)):
                    measured -= _ab
        # **差の大きさは gap に載せない**（`measurement_gaps` は識別子の配列という契約）。
        # 両フィールドが payload に残っているので、下流はいつでも引き算し直せる
        # 包む agent を起動し直した回は、エラーで終わった体が abandoned に回り completed に入らない（#691）。
        # 申告は起動した数（launched）なので、起動し直した数と abandoned の小さい方までの不足は一致とみなす
        _relaunched = 0
        _br_l = payload.get("builtin_review")
        if isinstance(_br_l, dict) and isinstance(_br_l.get("launched"), int) and not isinstance(_br_l.get("launched"), bool):
            _ab_n = disp.get("agents_abandoned")
            if isinstance(_ab_n, int) and not isinstance(_ab_n, bool):
                _relaunched = max(0, min(_br_l["launched"] - 1, _ab_n))
        if (isinstance(measured, int) and not isinstance(measured, bool)
                and not (declared - _relaunched <= measured <= declared)):
            gaps.append("agents-mismatch")
        # 分解で説明が付いた分は**別識別子**で載せる。`agents-mismatch` と同じ語で
        # 呼ぶと「申告が壊れている」と読まれ、是正先（申告の直し方）を誤らせる
        for _k, _id in (("agents_abandoned", "agents-abandoned"),
                        ("agents_nested", "agents-nested")):
            _v = disp.get(_k)
            if isinstance(_v, int) and not isinstance(_v, bool) and _v > 0:
                gaps.append(_id)

        # ---- wave 本数の期待値との突合（一括発行違反の全層検出 / GitHub issue #153 の続き） ----
        # 上の `serial` 判定は**単独 wave が 3 連続**を要求するので、「reviewer 5 体のうち
        # 1 体だけ先に出した」型を取り逃す（実測: fleet span の 20% ＝ 9 分を失った回が
        # `layered`（正常）と判定されていた）。`agents.explorer_waves` は explorer 層しか
        # 数えないので、こちらも同じ回を検出しない。**規約は全 agent に掛かる**（`## 0`）
        # のに、機械検出は 2 経路とも一部しか見ていなかった。
        #
        # **層の同定はしない。** `subagents/*.meta.json` の `description` は LLM の自由文で
        # 書式が安定しておらず（実測 25 セッションで大半が分類不能。日英混在・命名バラバラ）、
        # 分類器を置くと**静かに何も検出しない**方向に倒れる。既存フィールドの算術だけで見る。
        #
        # 期待本数の式の**正本は `lib/wave_expect.py`**（publish / backfill / retro の 3 経路が
        # 共有する）。見込みを保守側へ倒す方針・meta 項（#166）・skeptic fallback の控除
        # （#172 / #200）はすべてモジュール側の docstring にある。以前は publish と backfill に
        # 式の複製を置いて一致を回帰テストで縛っていたが、retro が**集計時に再計算する**
        # ようになって 3 つ目の消費者ができた（#200）ので、複製を持たせる理由が消えた。
        #
        # **WARN は出す段階に入った**（v2.91.0 / #172）— 偽陽性 2 型（meta 項 = #166 /
        # skeptic fallback = 末尾控除）が両方同定でき、直近 5 レビュー中 4 件が本物だった。
        #
        # `waves_expected` は**常に載せる**ので、フィールドの存在自体が版マーカーになる
        # （`derived_markers` と同じ流儀。`dispatch.schema` は `measure-tokens.sh` が持つ
        # 版なので、publish 側の追加で上げると出所が 2 つに割れる）。**式そのものには版を
        # 持たせない** — 集計側が payload の値ではなく再計算した値で判定するので、式を直した
        # 時点で過去のイベントの判定も揃う（#200: 旧式の値が違反として残り続けていた）。
        expected = expected_waves(payload, disp.get("wave_sizes"))
        payload["dispatch"] = dict(disp, waves_expected=expected)

        # **打点位置を誤った回の `duration_fleet_min` を実値として載せない**
        # （GitHub issue #207）。`span_sec` は transcript 由来の実測（agent の起動時刻の
        # 幅 / measure-tokens.sh）なので自己申告ではなく、fleet 区間がそれを覆えていない
        # 回は t1 か t2 の打点が区間の外にある。**汚染は欠測ではなく「もっともらしい
        # 小さい値」として入る**（`## 13.1`）ので、0 のまま中央値と相関の分母に混ざる。
        #
        # **窓が `since-t0` の回だけ判定する**。`session` は t0 が無く窓に下限が無い、
        # `since-t0-late` は t2 の後の修正作業で起動した agent が窓に入るため、
        # どちらも span が fleet を超えるのが正常。
        #
        # **丸め 1 分ぶんの余裕を見る**。区間の分は `review-timing.sh` が秒を 60 で割って
        # 切り捨てるので、真に等しい回でも span が最大 59 秒はみ出す。
        #
        # **倒すのは `duration_fleet_min` だけ**。矛盾が示すのは「区間 t1 から t2 が
        # agent の起動スパンを覆っていない」ことだけで、t1 と t2 のどちらが誤っているかは
        # 特定できない。t2 を早く打った回では triage と explore は正しいので、
        # そこまで倒すと**正しい実測を捨てる**ことになる。
        #
        # 副作用: `review-backfill.sh` は 3 区間から計測窓を再構成するので、-1 に倒した回は
        # 後付けの対象から外れる（もともと窓が壊れている回なので許容する）
        _fleet = payload.get("duration_fleet_min")
        _span = disp.get("span_sec")
        if (os.environ.get("REVIEW_TOKENS_WINDOW") == "since-t0"
                and isinstance(_fleet, int) and not isinstance(_fleet, bool) and _fleet >= 0
                and isinstance(_span, int) and not isinstance(_span, bool) and _span > 0
                and _span >= (_fleet + 1) * 60):
            payload["duration_fleet_min"] = -1
            gaps.append("fleet-span-mismatch")
            sys.stderr.write(
                "WARN: fleet 区間（%d 分）が agent の起動スパン（%d 秒）を覆えていない。"
                "t1 を一括発行の直前に、t2 を全 agent の回収後に打てているか確認する"
                "（→ orchestration-measurement.md `## 14`）。**この回の "
                "`duration_fleet_min` は欠測（-1）に倒した** — 0 のまま集計に入ると"
                "「体数のわりに速い回」として中央値と相関を歪める\n"
                % (_fleet, _span)
            )
        waves = disp.get("waves")
        # **`agents-mismatch` の回では判定しない** — 期待本数は `agents` の自己申告から作るので、
        # 申告が壊れている回に重ねると**原因の違う 2 つの信号**が混ざって是正先を指せなくなる
        # **判定は `waves_effective`（捨てられた試行・孫を除いた本数）で行う**（#154 / #192）。
        # 再試行は wave 本数を膨らませるので、`waves` のままだと存在しない違反を作る。
        # 逆に「再試行があったから」で抑止すると**本物の違反を隠す**（実測: このリポジトリの
        # 唯一の発火例では、清掃後も 5 本 > 期待 2 本で違反が残っていた）
        _we = disp.get("waves_effective")
        if isinstance(_we, int) and not isinstance(_we, bool):
            waves = _we
        if ("agents-mismatch" not in gaps and isinstance(waves, int)
                and not isinstance(waves, bool) and waves > expected):
            gaps.append("wave-split")
            # **WARN 化した**（v2.91.0 / #172）。偽陽性 2 件の型が両方同定でき（meta 項 = #166 で
            # 解決済み / skeptic fallback = 上の控除）、直近 5 レビュー中 4 件が**本物の違反**
            # だったので「まず発生率を測る」段階を抜けた。既存 2 経路（`verdict: serial` は
            # 単独 wave 3 連続を要求 / `explorer_waves` は explorer 層のみ）は 4 件とも
            # 取り逃している（`explorer_waves` は全件 1）。
            sys.stderr.write(
                "WARN: wave が %s 本で期待 %d 本を超えた（一括発行の規約違反 / 全層検出）。"
                "wave_sizes=%s。同一フェーズは 1 メッセージで一括発行する"
                "（別メッセージにすると main の往復が体数ぶん増え、計測が同じ層を別 wave と数える） — orchestration-guide.md `## 0`\n"
                "  → **レポート末尾に 1 行追記すること**: "
                "`⚠️ 計測: agent を %s wave に分けて発行した（期待 %d 本 / 一括発行の規約違反 / #172）`\n"
                % (waves, expected, json.dumps(disp.get("wave_sizes")), waves, expected)
            )
    else:
        # 判定できなかった（レビューの agent が 0 体 / transcript や meta.json を引けない）。**「一括だった」
        # にも「逐次だった」にも倒さない** — 規約が守られたことの証拠が無い回として残す
        gaps.append("dispatch")

    # 手書きの指示で起動した agent（GitHub issue #637）。テンプレート（`references/prompts/`）を
    # Read させずに指示を書き下ろすと、観点の手順と報告の形が agent に届かない。値は `measure-tokens.sh` が
    # transcript の Agent 呼び出しから数える。旧版の measure-tokens.sh は鍵を持たないので、そのときは載せない
    _ap = tok.get("agent_prompts") if isinstance(tok, dict) else None
    if (isinstance(_ap, dict) and isinstance(_ap.get("total"), int)
            and isinstance(_ap.get("handwritten"), int) and _ap["total"] > 0):
        # schema 2 から、レビュー以外の agent を数えない（#648）
        payload["agent_prompts"] = {"schema": 2, "total": _ap["total"], "handwritten": _ap["handwritten"]}
        if _ap["handwritten"] > 0:
            sys.stderr.write(
                "WARN: agent の指示を手書きした（%d 体 / %d 体中）。指示には `references/prompts/` の"
                "テンプレートのパスを渡し、agent 自身に Read させる（reviewer・specialist は共通指示と観点の"
                "テンプレートの両方）\n"
                "  → **レポート末尾に 1 行追記すること**: "
                "`⚠️ 計測: agent の指示を手書きした（%d 体 / テンプレートを Read させていない / #637）`\n"
                % (_ap["handwritten"], _ap["total"], _ap["handwritten"])
            )

# ---- mod がその場で数えた usage（`tokens_live`） ----------------------------------
# **呼び出し側が書いた値は捨てる**（機械計測の値だけ / `models` と同じ fail-closed）。transcript から
# 読んだ `tokens` と並べ、一致したかを `agree` に残す（どちらを正にするかは並走させて突き合わせてから決める）
payload.pop("tokens_live", None)
if os.environ.get("REVIEW_TOKENS_WANTED") == "1":
    try:
        _live = json.loads(os.environ.get("REVIEW_LIVE") or "")
    except ValueError:
        _live = None
    if isinstance(_live, dict) and _live.get("schema") == 1:
        _tk = payload.get("tokens")
        if isinstance(_tk, dict):
            _mo = _tk.get("main_output_k")
            _live["agree"] = {
                "sub_agents": _live.get("sub_agents") == _tk.get("sub_agents"),
                # transcript 側は subagent が窓に居ない回にキーごと無い
                "sub_turns": _live.get("sub_turns") == (_tk.get("sub_turns") or []),
                "main_output_ratio": (round(_live.get("main_output_k", 0) / _mo, 2)
                                      if isinstance(_mo, (int, float)) and _mo > 0 else None),
            }
        payload["tokens_live"] = _live

# ---- 組み込みのレビューと各 reviewer の実績（`*_run` / GitHub issue #691・#701・#712・#774）---
# self-review と review の中核は、包む agent が組み込みの `/code-review` を呼ぶ手順（self-review は Step 3、review は Step 4）。値は `measure-tokens.sh` が
# transcript の層（`layers`）から数え、呼び出し側が書いた値は捨てる（`models` と同じ fail-closed）。
# `layers` を持たない回（transcript を引けない・旧版の measure-tokens.sh）は載せず、gap も立てない
payload.pop("builtin_run", None)
payload.pop("spec_run", None)
payload.pop("comment_accuracy_run", None)
payload.pop("claude_md_compliance_run", None)
_br = payload.get("builtin_review")
if is_builtin_core and isinstance(_br, dict):
    # 発火記録の欠落（他の層の `payload:<field>.fired` / `.skip_reason` と同じ扱い）
    if "fired" not in _br:
        gaps.append("payload:builtin_review.fired")
    elif _br.get("fired") is False and _br.get("skip_reason") is None:
        gaps.append("payload:builtin_review.skip_reason")
try:
    _tok_layers = (json.loads(os.environ.get("REVIEW_TOKENS") or "") or {}).get("layers")
except (ValueError, AttributeError):
    _tok_layers = None
if (is_builtin_core and os.environ.get("REVIEW_TOKENS_WANTED") == "1"
        and "session-unresolved" not in gaps and isinstance(_tok_layers, dict)
        and isinstance(_tok_layers.get("builtin"), dict)):
    def _num(d, key):
        v = d.get(key) if isinstance(d, dict) else None
        is_count = (isinstance(v, int) and  # mutation-ok: measure-tokens.sh の値は int か None で、None はどちらでも None を返す
                    not isinstance(v, bool))
        return v if is_count else None

    def _kilo(d, key):
        v = _num(d, key)
        return round(v / 1000.0, 1) if v is not None else None

    def _strs(d, key):
        v = d.get(key) if isinstance(d, dict) else None
        names = v if isinstance(v, list) else []
        return sorted({x for x in names
                       if isinstance(x, str) and x})  # mutation-ok: measure-tokens.sh の版とモデルは空でない文字列だけ

    def _usage(d):
        return {"agents": _num(d, "agents"), "turns": _num(d, "turns"),
                "output_k": _kilo(d, "output"), "cache_write_k": _kilo(d, "cache_write"),
                "cache_read_k": _kilo(d, "cache_read"), "duration_sec": _num(d, "duration_sec")}

    _lb, _lw = _tok_layers["builtin"], _tok_layers.get("wrapper")
    _versions, _bmodels, _wmodels = _strs(_lb, "cc_versions"), _strs(_lb, "models"), _strs(_lw, "models")
    _invoked = _lb.get("invoked") is True
    # 版とモデルは値が 1 つに決まる回だけ載せる（混在を代表値に潰さない）
    payload["builtin_run"] = dict(
        {"schema": 1, "invoked": _invoked,
         "cc_version": _versions[0] if len(_versions) == 1 else None, "cc_versions": _versions,
         "model": _bmodels[0] if len(_bmodels) == 1 else None},
        **_usage(_lb),
        wrapper=dict(_usage(_lw), model=_wmodels[0] if len(_wmodels) == 1 else None))
    payload["spec_run"] = dict({"schema": 1}, **_usage(_tok_layers.get("spec_compliance")))
    # 申告（`<field>.fired`）と transcript の起動体数を突き合わせ、どちら向きの食い違いも拾う（#701・#774）。
    # どちらかが読めない回は比べない。窓が `since-t0` の回だけ比べる（`fleet-span-mismatch` と同じ理由。
    # `session` の窓には同じセッションの前の self-review が起動した reviewer も入る）
    for _field, _focus, _label, _issue in (
            ("comment_accuracy", "comment-accuracy", "コメント整合", "#701"),
            ("claude_md_compliance", "claude-md-compliance", "規約整合", "#774")):
        _run = dict({"schema": 1}, **_usage(_tok_layers.get(_field)))
        payload[_field + "_run"] = _run
        _decl = payload.get(_field)
        if os.environ.get("REVIEW_TOKENS_WINDOW") == "since-t0" \
                and isinstance(_decl, dict) and isinstance(_decl.get("fired"), bool) and _run["agents"] is not None \
                and _decl["fired"] != (_run["agents"] >= 1):
            gaps.append(_focus + "-mismatch")
            sys.stderr.write(
                "WARN: %s の reviewer の申告（fired=%s）と、transcript の起動体数（%d）が食い違う\n"
                "  → **レポート末尾に 1 行追記すること**: "
                "`⚠️ 計測: %sの起動の申告が transcript と合わない（%s）`\n"
                % (_focus, str(_decl["fired"]).lower(), _run["agents"], _label, _issue)
            )
    # 起動しなかったのが正当なのは、見る差分が無い回（none を出すのは delta の回で、delta と `--prior-files` のファイルがどちらも 0 件のときだけ）と、
    # self-review の Step 4 の 4.3（review は Step 5 の 5.3）どおり失敗として申告した回（Skill の呼び出し自体が失敗すると fork が作られない）。
    # 失敗の申告は包む agent が transcript にいる回だけ認め、いない回は手順外に数える（#691）
    _wrapper_ran = isinstance(_lw, dict) and isinstance(_lw.get("agents"), int) and _lw["agents"] >= 1
    _sr = _br.get("skip_reason") if isinstance(_br, dict) else None
    _excused = (_sr == "no-delta" and _kv.get("scope_mode") == "delta" and _kv.get("delta_files") == "0") or (_wrapper_ran and _sr in ("skill-error", "wrapper-failed", "unparsed"))
    if not _invoked and not _excused:
        gaps.append("builtin-not-invoked")
        sys.stderr.write(
            "WARN: 組み込みのレビュー（/code-review）を起動していない（fork の transcript が窓に無い）。"
            "self-review と review の中核は包む agent が組み込みを呼ぶ手順で（self-review は Step 3、review は Step 4）、"
            "飛ばした回は手順外として数える\n"
            "  → **レポート末尾に 1 行追記すること**: "
            "`⚠️ 計測: 組み込みのレビューを起動していない（手順外 / #691）`\n"
        )
    # 包む agent の戻り値（transcript）と、オーケストレーターが写した件数（payload）の突合。
    # どちらかが読めない回は比べない
    _ret_t = _lb.get("returned")
    _ret_p = _br.get("returned") if isinstance(_br, dict) else None
    _sev_keys = ("important", "pre_existing", "nit")
    # 失敗を申告した回（fired が偽）は payload の件数が ok の戻りを写したものではないので比べない。
    # 比べたかを残す（retro は比べた回だけを `builtin-relay-mismatch` の分母にする）
    _compared = isinstance(_ret_t, dict) and isinstance(_ret_p, dict) and _br.get("fired") is True
    payload["builtin_run"]["relay_compared"] = _compared
    if _compared and any(_ret_t.get(k) != _ret_p.get(k) for k in _sev_keys):
        gaps.append("builtin-relay-mismatch")
        sys.stderr.write(
            "WARN: 組み込みの戻り値の件数（transcript: %s）と builtin_review.returned（payload: %s）が"
            "食い違う。包む agent の戻り値の件数をそのまま写す\n"
            "  → **レポート末尾に 1 行追記すること**: "
            "`⚠️ 計測: 組み込みの戻り値の件数が受け渡しで変わった（#691）`\n"
            % (json.dumps({k: _ret_t.get(k) for k in _sev_keys}),
               json.dumps({k: _ret_p.get(k) for k in _sev_keys}))
        )

digest = os.environ.get("REVIEW_DIFF_DIGEST") or ""
files_key = os.environ.get("REVIEW_DIFF_FILES") or ""
if digest:
    payload["diff_digest"] = digest
    if files_key:
        payload["diff_files"] = files_key
else:
    # 突合キーを作れなかった＝重複検出が事後に効かない。**該当なしと区別できるよう
    # gap を立てる**（この経路を黙らせると「検出できなかった」が「重複が無かった」に潰れる）
    gaps.append("diff-digest")

# ---- 計測の出所: マシンとプラグイン版（v2.120.0） ----------------------------
# **結果の読みがマシン間・版間で食い違ったとき、payload だけで出所を言うため**。無いと
# 「打ち手を入れた日以降」を日付で切るしかなく、`claude plugin update` 前のマシンで旧版の
# 規約のまま走った回が混ざる（#220 の留保）。呼び出し側が渡していてもスクリプト側が勝つ
# （版マーカーと同じ方式）。**取れなければ null + gap** — 推測で埋めると誤った層に入る。
# マシンは label（`lib/machine_label.py`）で、生の hostname は入れない
_machine = (os.environ.get("REVIEW_MACHINE_ID") or "").strip()
payload["machine_id"] = _machine or None
if not _machine:
    gaps.append("machine-id")
try:
    with open(os.environ.get("REVIEW_PLUGIN_JSON") or "", encoding="utf-8") as _f:
        _version = json.load(_f).get("version")
except (OSError, ValueError, AttributeError):
    _version = None
if not (isinstance(_version, str) and _version):
    _version = None
    gaps.append("plugin-version")
payload["plugin_version"] = _version

# gaps の確定はここ（append する経路をすべて通した後に代入する）
payload["measurement_gaps"] = gaps
# **打点漏れを実測時刻で埋めたマーカー**（GitHub issue #161）。`measurement_gaps` の側は
# **消さない** — 打点漏れ率そのものが観測対象（#123 B）で、補完で消すと「打点規約が守られて
# いるか」が見えなくなる。2 つを別フィールドに分けることで「欠測率」と「打点漏れ率」が
# 分離して読める。**常に載せる**（フィールドの存在自体が補完機構の版マーカーになる）
payload["derived_markers"] = [m for m in (os.environ.get("REVIEW_DERIVED_MARKERS") or "").split(",") if m]

# 並列発行の担保と打点は**どちらもオーケストレーターの自己申告**で、破っても実行中は何も
# 起きない（GitHub issue #135）。しかも打点漏れは違反の証拠自体を消すので、`explorer-wave`
# gap は「打ち忘れ」であると同時に「直列発行だったかもしれないが確かめられない」を意味する。
# **独立した観測者（Agent の PostToolUse hook）が本命の解**だが未検証なので、当面は
# 「気づかず通過する」のを止める側に倒す — レポートへの追記を明示的に指示する
# （→ design-notes/pending-optimizations.md `## 8`）
if explorer_waves >= 2:
    sys.stderr.write(
        "WARN: explorer wave が %d 本ある（一括発行が破られた）。同一フェーズは 1 メッセージで一括発行する"
        "（別メッセージにすると main の往復が体数ぶん増え、計測が同じ層を別 wave と数える） — orchestration-guide.md `## 0`\n"
        "  → **レポート末尾に 1 行追記すること**: "
        "`⚠️ 計測: explorer を %d wave に分けて発行した（一括発行の規約違反 / #135）`\n" % (explorer_waves, explorer_waves)
    )
elif "explorer-wave" in gaps:
    sys.stderr.write(
        "WARN: explorer を %s 体起動したのに explorer wave の打点が見つからない（explorer_waves が欠測）。"
        "回収直後の `review-timing.sh mark wave --explorer` を打ち忘れたか、session id の無い環境で"
        "別の toplevel（`cd` 先）に打って打点ファイルが割れた（#247）\n"
        "  → **打点の欠測は一括発行違反の証拠も同時に消す**（#135）。レポート末尾に 1 行追記すること: "
        "`⚠️ 計測: explorer wave の打点が欠測（一括発行が守られたか事後に検証できない / #135）`\n" % launched
    )
# 補完できた回は「打点漏れ ＝ 欠測」ではないので、警告と同じ行で言う（issue #161）。
# **打点漏れの警告自体は消さない** — 埋まったかどうかと、規約が守られたかは別の話
derived_note = ("。うち %s は agent の実測時刻で補完済み（derived_markers）"
                % ", ".join(payload["derived_markers"])) if payload["derived_markers"] else ""
#: 汎用 WARN に載せない gap（欠測ではない / #248）。payload の `measurement_gaps` には残す
NOT_MISSING_GAPS = ("payload:appendix.exceeds-body", "payload:report_counts.exceeds-body")
_warn_gaps = [g for g in gaps if g not in NOT_MISSING_GAPS]
if _warn_gaps:
    sys.stderr.write(
        "WARN: 計測マーカーの欠測: %s（打点由来は agent の実測時刻で埋まらなければ "
        "duration_* が -1 / `payload:*` は payload 側の欠落 / `session-unresolved` は transcript を "
        "session id から引けなかった回 / `tokens` は引けたが main のメッセージを数えられなかった回）%s\n"
        % (", ".join(_warn_gaps), derived_note)
    )
# separators で空白・改行を排除し、1 行に収める
sys.stdout.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
PY
) || { echo "FATAL: payload を整形できない（publish 中止）" >&2; exit 1; }

# 念のための最終ガード。event_bus_publish は 1 行 1 イベント前提で追記する
case "$MERGED" in
  *$'\n'*) echo "FATAL: payload に改行が残っている（publish 中止）" >&2; exit 1 ;;
esac

# ---- dry-run: publish せずに組み立て結果だけ返す（GitHub issue #194） -------
# **動作確認の経路をここで打ち切る。** payload の組み立てまでは本番と同じ経路を通って
# いるので、検証したいものはこの時点で出揃っている。publish 済みマークも打たず、一時
# ファイルも消さない（dry-run が本番の状態を進めてしまわないようにする）。
# stdout は payload 1 行だけにして `| jq .` で読めるようにし、説明は stderr へ回す。
if [ "$DRY_RUN" = "1" ]; then
  {
    echo "dry-run: publish しない"
    echo "  書込先 : $MAIN_ROOT/.claude/events.jsonl"
    echo "  event  : review:completed"
    echo "  plugin : $PLUGIN"
    echo "  注記   : 一時ファイルは残し、publish 済みマークも打っていない"
  } >&2
  echo "$MERGED"
  exit 0
fi

# ---- publish（best-effort。失敗してもレビュー自体は成功扱い） ---------------
PUBLISHED=0
# shellcheck disable=SC1091
if source "${CLAUDE_PLUGIN_ROOT:-$HERE/..}/hooks/lib/safe-hook.sh" 2>/dev/null; then
  # event_bus_publish は書き込みに失敗しても 0 を返すので、書ける場所だったかも見る
  if CLAUDE_PROJECT_DIR="$MAIN_ROOT" SAFE_HOOK_NAME="$PLUGIN" \
       event_bus_publish "review:completed" "$MERGED" \
     && [ -f "$MAIN_ROOT/.claude/events.jsonl" ] && [ -w "$MAIN_ROOT/.claude/events.jsonl" ]; then
    PUBLISHED=1
    echo "published to $MAIN_ROOT/.claude/events.jsonl ($PLUGIN)"
  else
    echo "WARN: event_bus_publish に失敗した（計測データは欠測になる）" >&2
  fi
else
  echo "WARN: safe-hook.sh を読み込めず publish をスキップした" >&2
fi

# ---- 前回の指摘への修正の記録を消す（self-review のみ / GitHub issue #298） ----------
# 消すのは今回の diff に入った分だけ（この回の Step 1 が照合して reviewer に渡した分）で、直し残しは消さない。diff に入らなかった
# 分は渡っていないので残す。この回の Step 7 で指摘を直せば、その分を記録し直す（Step 7 は publish の後）。
# publish の成否には依らない
if [ "$PLUGIN" = "code-review:self-review" ]; then
  bash "$HERE/prior-fixes.sh" clear >/dev/null 2>&1 || true
fi

# ---- 前の Step 7 の結果を載せた印（self-review のみ / GitHub issue #643）-----------------------
# payload の `rerun.prev_fix` は 1 回の Step 7 につき 1 回だけ載せる。印を付けるのは publish が成功した回だけで、
# dry-run（上で exit する）と失敗の回は付けない — 同じ引数で publish し直せば、もう一度載る
if [ "$PLUGIN" = "code-review:self-review" ] && [ "$PUBLISHED" = "1" ] \
     && printf '%s\n' "$RERUN_STATE" | grep -qE '^prev_next=(none|rerun|stop)$'; then
  bash "$HERE/prior-fixes.sh" rerun-state --mark >/dev/null 2>&1 || true
fi

# ---- 作業中の帯の記録（self-review のみ / GitHub issue #574） -------------------------------
# code-review の mod（hooks/review-state.tsx）が「今の変更に対して self-review を済ませたか」を出すための記録。
# events.jsonl には branch が無く（載せると集計先に業務の語が入りうる）、全ブランチ分が 1 本に混ざるので、
# 作業ツリーごとの git dir に、最新の 1 回とブランチごとの回数を書く（guide-order.sh の claude-review-guide.json と同じ置き場所）。
# tree は payload に載せたもの（検証済み）を使い、無い回（tree を作れなかった）は書かない。記録は publish に失敗した回も書く（回数を足すのは成功した回だけ）
if [ "$PLUGIN" = "code-review:self-review" ]; then
  SR_GD=$(git rev-parse --absolute-git-dir 2>/dev/null || true)
  if [ -n "$SR_GD" ]; then
    REVIEW_PAYLOAD="$MERGED" SR_OUT="$SR_GD/claude-self-review.json" SR_SIZE="$(review_path size)" SR_PUBLISHED="$PUBLISHED" \
      SR_BRANCH="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || true)" \
      SR_HEAD="$(git rev-parse -q --verify HEAD 2>/dev/null || true)" \
      python3 - <<'PY' || echo "WARN: 帯の記録（claude-self-review.json）を書けなかった" >&2
import json, os, tempfile
from datetime import datetime, timezone
tree = json.loads(os.environ["REVIEW_PAYLOAD"]).get("reviewed_tree")
if tree:
    scope = "tracked"
    try:
        with open(os.environ["SR_SIZE"], encoding="utf-8") as f:
            for line in f.read().splitlines():
                if line in ("reviewed_scope=index", "reviewed_scope=tracked"):
                    scope = line.split("=", 1)[1]
    except OSError:
        pass
    record = {"schema": 1, "branch": os.environ["SR_BRANCH"], "head": os.environ["SR_HEAD"],
              "reviewed_tree": tree, "scope": scope,
              "reviewed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    out = os.environ["SR_OUT"]
    # runs: ブランチごとに回した回数（帯に出す / GitHub issue #685）。1 つの作業ツリーでブランチを行き来しても
    # 数え直しにならないよう、直近に回した 20 本分を持つ。回数を持たない古い記録は 1 回と数える。
    # publish に失敗した回は同じ引数で publish し直すので、成功した回だけ数える
    runs = {}
    try:
        with open(out, encoding="utf-8") as f:
            old = json.load(f)
        prev = old["runs"] if "runs" in old else {old["branch"]: 1}
        runs = {str(b): n for b, n in prev.items() if type(n) is int and n > 0}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    if os.environ["SR_PUBLISHED"] == "1":
        runs[record["branch"]] = runs.pop(record["branch"], 0) + 1
    record["runs"] = dict(list(runs.items())[-20:])
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(out), prefix=".claude-self-review.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(record, f)
    os.replace(tmp, out)
PY
  fi
fi

# ---- self-review Step 7 で直すもの（publish の成否に関わらず出す / GitHub issue #279・#589） ----
# 直すものは payload の件数だけで決まるので、ここで機械的に出す。記憶で選び直すと、指摘だけを
# 直して Markdown 推敲を落とした実例がある（#279 の頃は聞く質問を出していた）。直し方の正本は
# self-review の step-7.md と md-polish-guide.md の 6 節
if [ "$PLUGIN" = "code-review:self-review" ]; then
  REVIEW_PAYLOAD="$MERGED" python3 - <<'PY' || true
import json, os

p = json.loads(os.environ["REVIEW_PAYLOAD"])
md = p.get("md_polish") if isinstance(p.get("md_polish"), dict) else {}
head = "Step 7 で直すもの"
# no-md-prose が embed より先に判定されるので、embed で止まった回をすべては拾えない（下の注記で補う）
if md.get("skip_reason") == "embed":
    print(f"{head}: なし（--embed の回。Step 7 は直さずに終える）")
    raise SystemExit
a = sum(p.get(k) if isinstance(p.get(k), int) else 0
        for k in ("blocker_count", "critical_count", "major_count", "minor_count"))
cp = p.get("comment_polish") if isinstance(p.get("comment_polish"), dict) else {}
parts = []
if a > 0:
    parts.append(f"指摘 {a} 件（すべて直す。直し方が 1 つに決まらないものだけ、ほかを直した後に聞く）")
for label, n, how in (("コメント推敲", cp.get("suggested"), "全件適用"),
                      ("Markdown 推敲", md.get("suggested"), "md-polish-guide.md の 6 節の規則で適用")):
    if n == -1:
        parts.append(f"{label}（件数が測れていない。レポートに提案があれば{how}）")
    elif isinstance(n, int) and n > 0:
        parts.append(f"{label} {n} 件（{how}）")
if parts:
    print(f"{head}: " + " / ".join(parts) + "。どれも落とさない（--embed の回は直さない）")
else:
    print(f"{head}: なし（指摘・コメント推敲・Markdown 推敲がすべて 0 件。「問題なし」で完了）")
PY
fi

# ---- publish 直後の同期フック（任意） ------------------------------------------
# `<設定 dir>/post-publish`（既定 `~/.config/claude-review/post-publish`）が実行可能なら、
# **切り離して**起動する。計測ストア（private リポジトリ review-metrics）への送り出しを
# 手で回すと反映が中央値 7 日遅れていたため、publish を契機に同期を蹴る口を 1 つだけ置く。
# 中身（例: 同期ジョブの `launchctl kickstart`）はマシンごとの設定で、リポジトリには置かない。
# **待たない・結果を見ない** — 別セッションにして標準入出力を /dev/null へ付け替え、3 番以降の fd も
# 閉じるので、フックが遅くても失敗しても publish は成功のまま終わる（呼び出し側のパイプを握らない。
# 0〜2 だけ付け替えても、呼び出し側から継いだ 3 番以降のパイプをフックが握ると、その EOF を待つ
# 呼び出し側がフックの終了まで返らない）。
# 引数 1 に書き込んだ events.jsonl のパスを渡す。shebang の無いスクリプトはシェルと同じく /bin/sh で読む
if [ "$PUBLISHED" = "1" ]; then
  POST_PUBLISH="$(python3 "$HERE/lib/machine_label.py" config-dir 2>/dev/null)/post-publish"
  # 実行権の無いファイル・dir は execv が失敗して何も起きない（publish には影響しない）
  if [ -x "$POST_PUBLISH" ]; then
    python3 - "$POST_PUBLISH" "$MAIN_ROOT/.claude/events.jsonl" <<'PY' >/dev/null 2>&1 || true
import errno, os, sys


def close_inherited():
    """3 番以降の fd を閉じる（開いている fd を列挙できなければ上限まで閉じる）."""
    for fd_dir in ("/proc/self/fd", "/dev/fd"):
        try:
            fds = [int(name) for name in os.listdir(fd_dir)]
        except (OSError, ValueError):
            continue
        for fd in fds:
            if fd > 2:
                try:
                    os.close(fd)
                except OSError:
                    pass             # 列挙に使った dir の fd（列挙後に閉じている）
        return
    os.closerange(3, 4096)


# 子を setsid で publish のセッション・プロセスグループから切り離し、親は待たずに終わる
# （子は init に引き取られる）
if os.fork() == 0:
    try:
        os.setsid()
        null = os.open(os.devnull, os.O_RDWR)
        for fd in (0, 1, 2):
            os.dup2(null, fd)
        close_inherited()
        hook, args = sys.argv[1], sys.argv[1:]
        try:
            os.execv(hook, args)
        except OSError as e:
            if e.errno != errno.ENOEXEC:
                raise
        # shebang の無いスクリプト（ENOEXEC）。シェルが外部コマンドを起動するときと同じく /bin/sh で読む
        os.execv("/bin/sh", ["/bin/sh", hook] + args[1:])
    finally:
        os._exit(127)
PY
  fi
fi

# ---- 一時ファイルの掃除（**publish に成功したときだけ** / GitHub issue #133） -
# 旧版は成否に関わらず掃除していたため、**イベントが書かれなかった回ほど痕跡が残らない**という
# 逆向きの縮退になっていた（打点ごと消えるので後から publish し直せず、`publish-pending` も
# ファイル不在で無言になる）。失敗回は一時ファイルを残し、次のフェーズ冒頭のガードに拾わせる。
if [ "$PUBLISHED" = "1" ]; then
  # 掃除より先に成功マーカーを打つ（`--keep-temp` でファイルが残る回のため。KEEP=0 なら直後に消える）
  bash "$HERE/review-timing.sh" mark published ${PR_ARGS[@]+"${PR_ARGS[@]}"}
  if [ "$KEEP" = "0" ]; then
    bash "$HERE/review-timing.sh" cleanup ${PR_ARGS[@]+"${PR_ARGS[@]}"}
    rm -f "$(review_path prctx)" "$(review_path diff)" "$(review_path agentctx)" \
          "$(review_path oracles)" "$(review_path size)" "$(review_path corelist)" \
          "$(review_path pastrev)" "$(review_path delta)" "$(review_path plan)" \
          "$(review_path kinds)" "$(review_path ledger)"
  fi
else
  echo "WARN: publish に失敗したので一時ファイルを残した（同じ引数で再実行すれば復旧できる。" >&2
  echo "      次フェーズ冒頭の \`review-timing.sh publish-pending\` もこの回を検知する）" >&2
fi
exit 0

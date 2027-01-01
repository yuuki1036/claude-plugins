#!/usr/bin/env bash
# stale-check.sh — SessionStart hook（opt-in。compaction の後の source=compact では黙る）
# frontmatter 必須の project doc（.claude/designs/ ・ .claude/adr/ 等）を走査し、
# last-validated が phase 別閾値を超えた stale doc をまとめて 1 回警告する。
#
# 設計方針（issue #79）:
#   - opt-in（.claude/doc-freshness.json の sessionStartCheck: true が無ければ何もしない）。
#     stale 検出はノイズになりうるため、継続監視したい人だけ有効化する
#   - 同じリポジトリでは sessionStartIntervalDays（既定 7）日に 1 回まで（GitHub issue #870）
#   - 検出のみ。修正は既存 skill（/doc-freshness-check）に委ねる（hook は軽量読み出しに徹する）
#   - append_only: true / phase: superseded は stale 判定を免除（skill Phase 3 と同基準）

source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh"
safe_hook_init "doc-freshness:stale-check"

INPUT=$(safe_hook_input)
# subagent が compaction したときも、この hook は agent_id 付きで走る（CC 2.1.323+ / GitHub issue #543）。
# main 向けの stale な doc の一覧を sub の文脈に入れないよう、agent_id があれば黙る。
# payload の文字列値に出る "agent_id" は JSON で `\"` にエスケープされるので当たらない
if [[ "$INPUT" =~ \"agent_id\"[[:space:]]*:[[:space:]]*\"[^\"]+\" ]]; then
  safe_hook_error NotFound "subagent compaction"
fi

PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$PWD}"
CONFIG="${PROJECT_DIR}/.claude/doc-freshness.json"

# opt-in: config が無い、または sessionStartCheck が true でなければ silent exit
[ -f "$CONFIG" ] || safe_hook_error NotFound "no doc-freshness.json (session stale check is opt-in)"
command -v jq >/dev/null 2>&1 || safe_hook_error Dependency "jq required for session stale check"
[ "$(jq -r '.sessionStartCheck // false' "$CONFIG" 2>/dev/null)" = "true" ] \
  || safe_hook_error Validation "sessionStartCheck not enabled"

# compaction の後には、間隔を過ぎていても出し直さない。
# hooks.json の once: true には頼らない。公式 docs で once が効くのは skill の frontmatter の hook だけで、
# m1 の transcript でもこの hook は compaction の後に走っていた（GitHub issue #543）
if [ "$(jq -r '.source // empty' <<< "$INPUT" 2>/dev/null || true)" = "compact" ]; then
  safe_hook_error Validation "compaction (no repeat after compaction)"
fi

# 0 なら毎回出す。0〜99999 の整数でなければ既定の 7
INTERVAL_DAYS=$(jq -r '.sessionStartIntervalDays' "$CONFIG" 2>/dev/null || true)
[[ "$INTERVAL_DAYS" =~ ^(0|[1-9][0-9]{0,4})$ ]] || INTERVAL_DAYS=7

# 記録は worktree をまたいで共有する。チェックアウトの中に置くと、worktree を作るたびに通知が出る。
# キーは共有の .git の実パスと、その中での project の位置（1 つの repo に複数の project があれば別に数える）。git の外では project のパス
NOTIFY_KEY=$(
  cd "$PROJECT_DIR" 2>/dev/null || exit 0
  prefix=$(git rev-parse --show-prefix 2>/dev/null) || { pwd -P; exit 0; }
  CDPATH= cd "$(git rev-parse --git-common-dir)" && printf '%s:%s\n' "$(pwd -P)" "$prefix"
) || true
STATE_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/doc-freshness/last-notified"
STATE_FILE="${STATE_DIR}/$(printf '%s' "${NOTIFY_KEY:-$PROJECT_DIR}" | cksum | tr ' ' '-')"
now_epoch=$(date "+%s")
last_epoch=$(head -n 1 "$STATE_FILE" 2>/dev/null || true)
# 読めない記録と未来の時刻は、記録が無いものとして扱う（黙り続けない側に倒す）
if [[ "$last_epoch" =~ ^[1-9][0-9]{0,11}$ ]] && [ "$last_epoch" -le "$now_epoch" ] \
  && [ $(( now_epoch - last_epoch )) -lt $(( INTERVAL_DAYS * 86400 )) ]; then
  safe_hook_error Validation "notified within ${INTERVAL_DAYS} days"
fi

# 閾値と対象 prefix（config で上書き可、無ければデフォルト）
# jq 失敗（config 破損等）でも set -e で中断しないよう || true でガードし、空はデフォルトに倒す
CUR_THRESH=$(jq -r '.thresholds.current // 60' "$CONFIG" 2>/dev/null || true); CUR_THRESH=${CUR_THRESH:-60}
TGT_THRESH=$(jq -r '.thresholds.target // 15' "$CONFIG" 2>/dev/null || true); TGT_THRESH=${TGT_THRESH:-15}
TARGETS=$(jq -r '.hookTargets[]? // empty' "$CONFIG" 2>/dev/null | tr '\n' ' ' || true)
[ -z "$TARGETS" ] && TARGETS=".claude/designs/ .claude/adr/ .claude/living-specs/"

# 日付 → epoch 秒（macOS BSD date / Linux GNU date 両対応）。
# **必ず 00:00:00 に固定する。** BSD の `date -j -f "%Y-%m-%d"` は指定の無いフィールドに
# **現在時刻**を埋めるため、`now` を取ってから数ミリ秒後に評価されると差が
# 「20 日 − 数秒」になり、切り捨てで 19 日に落ちる（境界テストが実行時刻で揺れた実測）。
# 比較対象が日付だけなので、両辺を日境界に揃えるのが正しい。
date_to_ts() {
  local d="$1"
  date -j -f "%Y-%m-%d %H:%M:%S" "$d 00:00:00" "+%s" 2>/dev/null \
    || date -d "$d 00:00:00" "+%s" 2>/dev/null || echo ""
}
# `now` も今日の 00:00:00 に揃える（age は必ず整数日になる）
now=$(date_to_ts "$(date "+%Y-%m-%d")")

# 通知に並べるのは閾値を超えた日数の多い順にこの件数まで（GitHub issue #694）
STALE_LIST_MAX=5
stale_rows=""
stale_count=0

for t in $TARGETS; do
  dir="${PROJECT_DIR}/${t%/}"   # t 末尾の / を除去して find の二重スラッシュを防ぐ
  [ -d "$dir" ] || continue
  # 対象 dir 配下の .md を走査（サブディレクトリ含む）
  while IFS= read -r f; do
    [ -f "$f" ] || continue
    first_line=$(head -1 "$f" 2>/dev/null || true)
    [ "$first_line" = "---" ] || continue   # frontmatter 無しは frontmatter-guard の領分
    fm=$(awk 'NR==1{next} /^---[[:space:]]*$/{exit} {print}' "$f" 2>/dev/null || true)

    # 免除: append_only:true / phase:superseded は stale 判定しない
    echo "$fm" | grep -qE '^append_only:[[:space:]]*true' && continue
    # grep が空ヒット（exit 1）でも pipefail+set -e で中断しないよう || true でガードする
    # （phase / last-validated 行が無い doc で assignment が失敗し ERR trap が走ると走査全体が止まるため）
    phase=$(echo "$fm" | grep -E '^phase:' | head -1 | sed 's/^phase:[[:space:]]*//; s/[[:space:]].*$//' || true)
    [ "$phase" = "superseded" ] && continue

    validated=$(echo "$fm" | grep -E '^last-validated:' | head -1 | sed 's/^last-validated:[[:space:]]*//; s/[[:space:]].*$//' || true)
    [ -z "$validated" ] && continue   # last-validated 欠落は frontmatter-guard の領分
    ts=$(date_to_ts "$validated")
    [ -z "$ts" ] && continue

    age_days=$(( (now - ts) / 86400 ))
    case "$phase" in
      target) thresh=$TGT_THRESH ;;
      *)      thresh=$CUR_THRESH ;;   # current または未指定は current 扱い
    esac

    if [ "$age_days" -gt "$thresh" ]; then
      rel="${f#"$PROJECT_DIR"/}"
      # 並べ替えのキーは閾値を超えた日数。経過日数で並べると、閾値の短い phase: target の doc が先に切られる
      stale_rows="${stale_rows}$((age_days - thresh))	  - ${rel}（phase: ${phase:-current}, ${age_days}日 > ${thresh}日）
"
      stale_count=$((stale_count + 1))
    fi
  done < <(find "$dir" -type f -name '*.md' 2>/dev/null)
done

# stale が無ければ silent exit（ノイズを出さない）
[ "$stale_count" -eq 0 ] && safe_hook_error Validation "no stale docs"

stale_list=$(printf '%s' "$stale_rows" | sort -t '	' -k1,1 -rn | head -n "$STALE_LIST_MAX" | cut -f2- || true)
shown=$stale_count
rest=""
if [ "$stale_count" -gt "$STALE_LIST_MAX" ]; then
  shown=$STALE_LIST_MAX
  rest="
  - ほか $((stale_count - STALE_LIST_MAX)) 件（全件は /doc-freshness-check で一覧する）"
fi

safe_hook_emit_context "SessionStart" "[doc-freshness] stale な project doc が ${stale_count} 件あります（last-validated が phase 別閾値を超過。閾値を超えた日数の多い順に ${shown} 件）:
${stale_list}${rest}

内容を読み直して問題なければ last-validated を更新するか、/doc-freshness-check で一括対応してください。"

# 通知した回だけ記録する。書けなければ次のセッションでまた出す（2 行目は人が見て分かるためのキー）
{ mkdir -p "$STATE_DIR" && printf '%s\n%s\n' "$now_epoch" "${NOTIFY_KEY:-$PROJECT_DIR}" > "$STATE_FILE"; } 2>/dev/null || true

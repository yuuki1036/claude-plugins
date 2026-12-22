#!/usr/bin/env bash
# session-start-init.sh — SessionStart hook
# failure-journal 専用 journal ディレクトリの初期化 + 自己訂正の候補記録ルール注入
#
# 設計方針:
#   - 失敗の大半（実測 ~97.5%）は Claude の自己訂正で人間の目に触れず、手動 /log-failure
#     では拾えない。検知できる唯一の主体（Claude 自身）に、検知した瞬間 candidates.jsonl へ
#     1 行書かせる ambient ルールを毎セッション注入する（spec-advisor と同型のパターン）
#   - SessionStart は compaction の後にも source=compact で走るので、compaction で消えたルールもここで入れ直す
#     （PostCompact の stdout は context に入らないので登録しない / GitHub issue #543）

source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh"
safe_hook_init "failure-journal:session-start-init"

INPUT=$(safe_hook_input)

# subagent が compaction したときも、この hook は agent_id 付きで走る（CC 2.1.323+ / GitHub issue #486）。
# main 向けの規約を sub の文脈に入れないよう、agent_id があれば黙る（journal ディレクトリも作らない）。
# payload の文字列値に出る "agent_id" は JSON で `\"` にエスケープされるので当たらない
if [[ "$INPUT" =~ \"agent_id\"[[:space:]]*:[[:space:]]*\"[^\"]+\" ]]; then
  safe_hook_error NotFound "subagent compaction"
fi

RULES_DIR="${CLAUDE_PLUGIN_ROOT}/rules"

# retro で閾値を超えた、プロジェクトをまたぐ型の還流規約（GitHub issue #259）。
# 規約のファイルが無くても、自己申告ルールの注入は止めない
inject_concrete_rule() {
  if [ -f "${RULES_DIR}/concrete-value-rule.md" ]; then
    cat "${RULES_DIR}/concrete-value-rule.md"
  fi
}

# 台帳を用意する。worktree ではメインのチェックアウト側に置く（決め方は fj_write_dir）
# shellcheck source=../../scripts/lib/paths.sh
source "${CLAUDE_PLUGIN_ROOT}/scripts/lib/paths.sh"
if ! journal_dir="$(fj_write_dir)"; then
  # 具体値の規約は台帳が無くても効く
  inject_concrete_rule
  safe_hook_error NotFound ".claude/failure-journal の台帳を作れないか、追記で開けません"
fi

# 自己訂正の候補記録ルールを注入
[ -f "${RULES_DIR}/self-report-rule.md" ] || safe_hook_error NotFound "self-report-rule.md missing"

# 追記先を台帳の絶対パスに差し替える。空白や記号を含むパスでも動くよう、シングルクォートで包む。
# ${rule/…/…} は使わない: 置換後の文字列の & の扱いが、bash 5.2 とそれより前で違う
RULE_TARGET=".claude/failure-journal/candidates.jsonl"
rule="$(cat "${RULES_DIR}/self-report-rule.md")"
quote_path() {
  local escaped
  escaped="$(printf '%s' "$1" | LC_ALL=C sed "s/'/'\\\\''/g")"
  printf "'%s'" "$escaped"
}
quoted="$(quote_path "${journal_dir}/candidates.jsonl")"
printf '%s%s%s\n' "${rule%%"$RULE_TARGET"*}" "$quoted" "${rule#*"$RULE_TARGET"}"

# 台帳がセッションの dir の外にあると、hook は書けても Claude の Bash は sandbox に止められることがある
own_dir="${CLAUDE_PROJECT_DIR:-$PWD}/.claude/failure-journal"
if [ "$journal_dir" != "$own_dir" ]; then
  printf -- '- 上の追記が書き込みの制限（sandbox など）で失敗したら、`mkdir -p %s` をしてから、追記先を %s に替えて書く。権限の確認で断られたときは書かない\n' \
    "$(quote_path "$own_dir")" "$(quote_path "${own_dir}/candidates.jsonl")"
fi

# 未レビューの候補がたまっていたら /retro を促す（2026-09-25 の調査）。
# 自己申告は書かれ続けるのに retro を思い出す契機が無く、08-30 以降 39 件（うち 9 月分 31 件）が
# 未レビューのまま溜まっていた。セッションの開始時だけ出す（compaction のたびには繰り返さない / GitHub issue #543）。
# 数えるのは verdict と ts だけで、summary は読まない（journal / candidates の Read 制約）
EVENT=""
SOURCE=""
if command -v jq >/dev/null 2>&1; then
  EVENT=$(jq -r '.hook_event_name // empty' <<< "$INPUT" 2>/dev/null || true)
  SOURCE=$(jq -r '.source // empty' <<< "$INPUT" 2>/dev/null || true)
fi
if [ "$EVENT" = "SessionStart" ] && [ "$SOURCE" != "compact" ] && [ -s "$journal_dir/candidates.jsonl" ]; then
  PENDING=$(jq -nrR --argjson now "$(date -u +%s)" '
    [ inputs | fromjson? | select(type == "object" and .verdict == null) ] as $p
    | ($p | map(.ts | try fromdateiso8601 catch empty) | min) as $oldest
    | [ ($p | length),
        (if $oldest == null then 0 else (($now - $oldest) / 86400 | floor) end),
        (if $oldest == null then "" else ($oldest | todate | .[0:10]) end) ] | @tsv
  ' "$journal_dir/candidates.jsonl" 2>/dev/null || true)
  if [ -n "$PENDING" ]; then
    IFS=$'\t' read -r N_PENDING AGE_DAYS OLDEST <<< "$PENDING"
    if [ "${N_PENDING:-0}" -ge 15 ] || [ "${AGE_DAYS:-0}" -ge 14 ]; then
      echo ""
      echo "- 未レビューの候補が ${N_PENDING} 件たまっている（最古 ${OLDEST:-不明}）。区切りのよいところでユーザーに \`/retro\` を 1 回提案する（このセッションで 1 回だけ。候補の中身は読まない）"
    fi
  fi
fi

# 具体値の規約は、自己申告ルールの末尾に付く催促の行より後に出す
inject_concrete_rule

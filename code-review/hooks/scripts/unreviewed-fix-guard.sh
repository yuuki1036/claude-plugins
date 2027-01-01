#!/usr/bin/env bash
# unreviewed-fix-guard.sh — PreToolUse hook (Bash: git push)
# self-review の Step 7 で直した修正を見直さないまま push しようとしたら、初回の push を止める（GitHub issue #637）。
# 同じ作業ツリー（main を衝突なしで取り込んだだけのものを含む / #804）でもう一度 push すれば通す（見直さないと決めた回の逃げ道）。判定の本体は
# scripts/prior-fixes.sh の push-check で、ここは push かどうかの判定と止め方だけを持つ。
# 判定できない回（記録が無い・壊れている・git の外）は黙って通す。

source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh"
safe_hook_init "code-review:unreviewed-fix-guard"

# hooks.json の if: は best-effort で、push でないコマンドにも合う（CC の仕様）ので、ここでも自己判定する。
# if: を `Bash(*git*push*)` にしているのは、`Bash(git *)` だと `/usr/bin/git push` で起動しないため（CC 2.1.355 で実測 / #647）
INPUT=$(safe_hook_input)
# push の字が無い入力（`echo $(date)` など）は、jq と python3 を呼ぶ前に抜ける
case "$INPUT" in
  *push*) ;;
  *) safe_hook_error Validation "no push in the input" ;;
esac
if command -v jq &>/dev/null; then
  TOOL_NAME=$(echo "$INPUT" | jq -r '.tool_name // empty' 2>/dev/null || true)
  COMMAND=$(echo "$INPUT" | jq -r '.tool_input.command // empty' 2>/dev/null || true)
  HOOK_CWD=$(echo "$INPUT" | jq -r '.cwd // empty' 2>/dev/null || true)
else
  TOOL_NAME=$(echo "$INPUT" | grep -oE '"tool_name"[[:space:]]*:[[:space:]]*"[^"]+"' | head -1 | sed -E 's/.*:[[:space:]]*"([^"]+)"/\1/' || true)
  COMMAND=$(echo "$INPUT" | grep -oE '"command"[[:space:]]*:[[:space:]]*"[^"]+"' | head -1 | sed -E 's/.*"command"[[:space:]]*:[[:space:]]*"([^"]+)"/\1/' || true)
  HOOK_CWD=$(echo "$INPUT" | grep -oE '"cwd"[[:space:]]*:[[:space:]]*"[^"]+"' | head -1 | sed -E 's/.*"cwd"[[:space:]]*:[[:space:]]*"([^"]+)"/\1/' || true)
fi

if [ "$TOOL_NAME" != "Bash" ]; then
  safe_hook_error Validation "not a Bash tool"
fi
if [ -z "$COMMAND" ]; then
  safe_hook_error Validation "empty command"
fi

# push かどうかと push する作業ツリーは push-target.py が決める（近似の手順と、防いでいる取り違えはその docstring）。
# python3 が無い・判定できない（閉じていない引用など）回は止めない
command -v python3 >/dev/null 2>&1 || safe_hook_error Dependency "python3 missing"
if [ -z "$HOOK_CWD" ] || [ ! -d "$HOOK_CWD" ]; then
  HOOK_CWD="$(pwd)"
fi
PUSH_DIR="$(printf '%s' "$COMMAND" | python3 "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/push-target.py" "$HOOK_CWD" 2>/dev/null)" || true
case "$PUSH_DIR" in
  push*) ;;
  *) safe_hook_error Validation "not a git push command" ;;
esac
PUSH_DIR="${PUSH_DIR#push	}"
# 記録は push する作業ツリーのものを引く（hook の cwd と違う作業ツリーへ push する回）
cd "$PUSH_DIR" 2>/dev/null || safe_hook_error NotFound "push dir unavailable"
git rev-parse --git-dir >/dev/null 2>&1 || safe_hook_error NotFound "not a git repository"

CHECK="${CLAUDE_PLUGIN_ROOT}/scripts/prior-fixes.sh"
[ -f "$CHECK" ] || safe_hook_error NotFound "prior-fixes.sh missing"

OUT="$(bash "$CHECK" push-check 2>/dev/null)" && RC=0 || RC=$?
if [ "$RC" != 0 ] || ! printf '%s\n' "$OUT" | grep -qx 'push_check=block'; then
  safe_hook_error NotFound "no unreviewed fix"
fi
FIX_BASE=$(printf '%s\n' "$OUT" | sed -n 's/^fix_base=//p' | head -1)
FILES=$(printf '%s\n' "$OUT" | sed -n 's/^changed_files=//p' | head -1)
LINES=$(printf '%s\n' "$OUT" | sed -n 's/^changed_lines=//p' | head -1)

REASON="[code-review] self-review の Step 7 で直した修正（${FILES} ファイル・${LINES} 行）を、まだ見直していない。見直すかは、利用者に聞かずに直した中身で決める（利用者がこの会話で決めていればそれに従う）。コードの分岐・入出力か、Claude が従う手順書（SKILL.md・references など）の動きを変えた修正が 1 つでもあれば、/code-review:self-review --since=${FIX_BASE}（前の回で base を渡していれば同じ base も）で見直してから push する。呼び出し元のフロー（feature-dev・issue-workflow の軽量フローなど）に手順があれば、self-review の引数と、見直した後の検証・コミットはそれに従う。未追跡のファイルは見直しの対象に入らないので、先に git add する。見直しで直した行は、コミットしてから push する。テスト・コメント・説明の文書・言い回し・等価な書き換えだけなら、見直さずに同じ push をもう一度実行する（作業ツリーが変わっていないか、main を衝突なしで取り込んだだけなら止めない）。前に見直さないと決めた後の変更が、main の取り込みと版の上げ直しだけのときも見直さない（取り込みの衝突を直した行は、版と CHANGELOG のほかは中身で決める）。規約（CLAUDE.md など）の規則を変えた修正と、テストを弱めた修正（アサーションの削除・緩和、テストの削除・skip）も見直す。どちらか迷う修正も見直す。決めた結果と理由を 1 行で伝え、見直さない回・見直しでさらに直した回・見直しが失敗した回は、レビューを通していないファイルと行数を PR を作る前の報告に残す。"

printf '%s' "$REASON" | python3 -c 'import json,sys; print(json.dumps({"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":sys.stdin.read()}}, ensure_ascii=False))'

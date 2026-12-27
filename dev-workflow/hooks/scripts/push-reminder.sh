#!/usr/bin/env bash
# push-reminder.sh — PreToolUse hook (Bash: git push)
# push 前にセルフレビュー（/code-review:self-review）の実行を促す
#
# 注意: PreToolUse の plain stdout は Claude への到達保証が弱いため、
# additionalContext（safe_hook_emit_context）で確実に注入する（block しない）。
#
# hooks.json の `if: "Bash(*git*push*)"` は best-effort のフィルタで、`git log --grep=push` のように
# 語が並ぶだけのコマンドにも合う。`$()`・バッククォート・`$VAR` を含むコマンドと分解できないコマンドでは、
# 語が無くても合う（CC の仕様。2026-07 に push 以外の複合コマンドで発火する暴発を実測）。
# 先頭からの `Bash(git push *)` にしないのは、`git -C <dir> push` と `/usr/bin/git push` で起動しないため（GitHub issue #791）。
# if:/matcher に単独依存せず、スクリプト内で command を自己判定する（二重ゲート）。

source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh"
source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/command-match.sh"
safe_hook_init "dev-workflow:push-reminder"

INPUT=$(safe_hook_input)
if command -v jq &>/dev/null; then
  COMMAND=$(echo "$INPUT" | jq -r '.tool_input.command // empty' 2>/dev/null || true)
else
  COMMAND=$(echo "$INPUT" | grep -oE '"command"[[:space:]]*:[[:space:]]*"[^"]+"' | head -1 | sed -E 's/.*"command"[[:space:]]*:[[:space:]]*"([^"]+)"/\1/' || true)
fi
[ -z "$COMMAND" ] && safe_hook_error Validation "empty command"

command_match_git "$COMMAND" push >/dev/null || safe_hook_error Validation "not a git push command"

safe_hook_emit_context "PreToolUse" \
  "push 前にセルフレビュー（/code-review:self-review）の実行を検討してください。"

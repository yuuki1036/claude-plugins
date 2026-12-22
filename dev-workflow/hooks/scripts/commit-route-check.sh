#!/usr/bin/env bash
# commit-route-check.sh — PreToolUse hook (Bash: git commit)
# git-commit-helper を通らずに git commit しようとしたら、skill を通すよう知らせる（止めない / GitHub issue #633）
#
# skill を通ったかは transcript で見る（detect_skill_route.py）。止めないのは、組み込みの /ship のように
# skill を使わない正当なコミットがあり、transcript の境界の判定を外した回まで止めてしまうため（2026-12-09 決定）。
# hooks.json の `if:` は `$()`・`$VAR` を含むコマンドなどで commit でなくても合う（CC の仕様）ので、
# command をスクリプト内でも判定する（二重ゲート）。

source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh"
source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/command-match.sh"
safe_hook_init "dev-workflow:commit-route-check"

INPUT=$(safe_hook_input)
if command -v jq &>/dev/null; then
  COMMAND=$(echo "$INPUT" | jq -r '.tool_input.command // empty' 2>/dev/null || true)
else
  COMMAND=$(echo "$INPUT" | grep -oE '"command"[[:space:]]*:[[:space:]]*"[^"]+"' | head -1 | sed -E 's/.*"command"[[:space:]]*:[[:space:]]*"([^"]+)"/\1/' || true)
fi
[ -z "$COMMAND" ] && safe_hook_error Validation "empty command"

command_match_git "$COMMAND" commit >/dev/null || safe_hook_error Validation "not a git commit command"

command -v python3 &>/dev/null || safe_hook_error Dependency "python3 not found"
# 判定器が落ちたら（transcript の形が変わった等）黙らず Unexpected で知らせる。`set -e` 下なので `||` リストで受ける
ROUTE=$(python3 "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/detect_skill_route.py" commit <<< "$INPUT" 2>/dev/null) && RC=0 || RC=$?
[ "$RC" -eq 0 ] || safe_hook_error Unexpected "detect_skill_route.py exited with ${RC}"
[ "$ROUTE" = "bypassed" ] || safe_hook_error NotFound "commit is routed through git-commit-helper or undecidable"

safe_hook_emit_context "PreToolUse" \
  "[commit-route] 直近の利用者の発言の後に dev-workflow:git-commit-helper を起動しないまま git commit しようとしています。コミットの依頼なら、先に Skill tool で dev-workflow:git-commit-helper を起動し、その手順（作業単位への分割・メッセージの規約・AI 署名の扱い・コミット前の確認）でコミットしてください。利用者が git commit を直接打つよう指示した場合、別の手順がコミットまで持っている場合、マージの締めや --amend のように helper の手順に乗らないコミットの場合は、このまま進めてかまいません。"

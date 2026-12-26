#!/usr/bin/env bash
# ui-verify-gate.sh — PreToolUse hook (Bash: git commit)
# 今のブランチの確認済みでない動作確認の印があれば、commit 前に ui-verify 実行を促す。
# 別のブランチの印では、未コミットの UI の変更があるときだけ促す

source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh"
source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/command-match.sh"
safe_hook_init "dev-workflow:ui-verify-gate"

# hooks.json の `if:` は `$()`・`$VAR` を含むコマンドなどで commit でなくても合う
# （CC の仕様。push-reminder で暴発を実測）ので、スクリプト内でも command を自己判定する（二重ゲート）
INPUT=$(safe_hook_input)
if command -v jq &>/dev/null; then
  COMMAND=$(echo "$INPUT" | jq -r '.tool_input.command // empty' 2>/dev/null || true)
  HOOK_CWD=$(echo "$INPUT" | jq -r '.cwd // empty' 2>/dev/null || true)
else
  COMMAND=$(echo "$INPUT" | grep -oE '"command"[[:space:]]*:[[:space:]]*"[^"]+"' | head -1 | sed -E 's/.*"command"[[:space:]]*:[[:space:]]*"([^"]+)"/\1/' || true)
  HOOK_CWD=$(echo "$INPUT" | grep -oE '"cwd"[[:space:]]*:[[:space:]]*"[^"]+"' | head -1 | sed -E 's/.*"cwd"[[:space:]]*:[[:space:]]*"([^"]+)"/\1/' || true)
fi
[ -z "$COMMAND" ] && safe_hook_error Validation "empty command"
command_match_git "$COMMAND" commit >/dev/null || safe_hook_error Validation "not a git commit command"

# 印は、`-C` の先でなく hook が動いたディレクトリのものを見る（書く側の ui-change-reminder.sh も、編集したファイルの
# 場所によらずここに書く）。別の repo への commit と、`-C` の先を決められない回は知らせない（GitHub issue #791）。
# hook のディレクトリの配下にある repo（submodule など）は、編集の印がここに付くので同じ作業とみなす
[ -d "$HOOK_CWD" ] || HOOK_CWD=$PWD
COMMIT_DIRS=$(command_match_git_dirs "$COMMAND" commit "$HOOK_CWD") || safe_hook_error Validation "commit directory is undecidable"
HERE_REPO=$(command_match_repo "$PWD")
HERE=$(pwd -P)
SAME_REPO=0
while IFS= read -r dir; do
  REPO=$(command_match_repo "$dir")
  [ -n "$REPO" ] || continue
  if [ "$REPO" = "$HERE_REPO" ]; then SAME_REPO=1; fi
  case "$(cd "$dir" && pwd -P)" in "$HERE"/*) SAME_REPO=1 ;; esac
done <<< "$COMMIT_DIRS"
if [ "$SAME_REPO" = 0 ]; then safe_hook_error Validation "commit directory is not in this repository (another repository, missing, or not a repository)"; fi

STATE_DIR=".claude"
FLAG_SH="${CLAUDE_PLUGIN_ROOT}/scripts/ui-verify-flag.sh"
ENABLED_FLAG="${STATE_DIR}/.ui-verify-enabled"

[[ ! -f "$ENABLED_FLAG" ]] && safe_hook_error NotFound "ui-verify not enabled"
[[ ! -r "$FLAG_SH" ]] && safe_hook_error Dependency "ui-verify-flag.sh missing"

FLAG_OUT=$(bash "$FLAG_SH" state) || safe_hook_error Dependency "ui-verify-flag.sh failed"
STATE=$(sed -n 's/^STATE=//p' <<<"$FLAG_OUT")
SINCE=$(sed -n 's/^SINCE=//p' <<<"$FLAG_OUT")

TAIL="、UI に関わらないなら rm .claude/.ui-verify-pending で止められます"
case "$STATE" in
  none) safe_hook_error NotFound "no pending ui change" ;;
  verified-*) safe_hook_error NotFound "ui change already verified ($STATE)" ;;
  other-branch)
    # 未コミットの UI の変更が無ければ鳴らさない（印は作業ツリーに残り続ける）。判定できない回は鳴らす
    IMPACT=$(bash "${CLAUDE_PLUGIN_ROOT}/scripts/ui-impact.sh" --ext-only 2>/dev/null || true)
    grep -q '^UI_IMPACT=no$' <<<"$IMPACT" && safe_hook_error NotFound "no uncommitted ui change"
    WHY="今のブランチの動作確認の印がありません（残っている印は、別のブランチのものか、ブランチの分からない古い形）"
    # rm を勧めない。印は作業ツリーに 1 つなので、元のブランチの「未確認」まで消える
    TAIL=" で止められます。UI に関わらないなら、今回は無視してかまいません"
    ;;
  *) WHY="UI 変更（${SINCE:-時刻不明}）後、動作確認が記録されていません" ;;
esac

# PreToolUse の plain stdout は到達保証が弱いため additionalContext で注入する（push-reminder.sh と同方式）
safe_hook_emit_context "PreToolUse" "[ui-verify] ${WHY}。UI に関わる変更なら、コミット前に /ui-verify snap で screenshot + console チェックを検討してください。（既に目視確認済みなら bash \"${FLAG_SH}\" verified-local${TAIL}）"

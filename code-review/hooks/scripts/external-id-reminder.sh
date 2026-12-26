#!/usr/bin/env bash
# external-id-reminder.sh — PreToolUse hook (Bash: git commit)
# staged なコード内コメントに git 外の参照 ID（Linear ID / Linear URL）が残っていたら
# 非ブロッキングで通知する。ブロックはしない（除去は comment-polish skill が人間承認で行う）。
# 設計: .claude/designs/20260912-e2e-verify-comment-polish-pr-flow.md (B-3)

source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh"
safe_hook_init "code-review:external-id-reminder"

# hooks.json の if: は、語が並ぶだけのコマンド（`git log --grep=commit`）にも、`$()`・`$VAR` を含むコマンドなどにも合う
# （CC の仕様。dev-workflow で暴発を実測）ので、スクリプト内でも command を自己判定する二重ゲート。
INPUT=$(safe_hook_input)
# commit の字が無い入力（`echo $(date)` など）は、jq と python3 を呼ぶ前に抜ける
case "$INPUT" in
  *commit*) ;;
  *) safe_hook_error Validation "no commit in the input" ;;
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

[ "$TOOL_NAME" != "Bash" ] && safe_hook_error Validation "not a Bash tool"
[ -z "$COMMAND" ] && safe_hook_error Validation "empty command"

# commit かどうかと commit する作業ツリーは push-target.py が決める。heredoc の本文・引用の中・`echo git commit` は commit と
# 読まない。作業ツリーを決められない回（`git -C "$DIR" commit` など）は、別の repo の staged を見ないよう黙る（GitHub issue #791）
command -v python3 >/dev/null 2>&1 || safe_hook_error Dependency "python3 missing"
if [ -z "$HOOK_CWD" ] || [ ! -d "$HOOK_CWD" ]; then
  HOOK_CWD="$(pwd)"
fi
COMMIT_DIRS="$(printf '%s' "$COMMAND" | python3 "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/push-target.py" "$HOOK_CWD" commit 2>/dev/null)" || true
if [ -z "$COMMIT_DIRS" ]; then
  safe_hook_error Validation "not a git commit command, or the commit directory is undecidable"
fi

DETECT="${CLAUDE_PLUGIN_ROOT}/scripts/detect-external-ids.sh"
[ -f "$DETECT" ] || safe_hook_error NotFound "detector missing"

# 検出スクリプトは exit 1 = 検出あり。set -e 下で非ゼロを握り潰す。
COUNT=0
PLACES=""
SEEN=$'\n'
CHECKED=0
while IFS= read -r LINE; do
  COMMIT_DIR="${LINE#commit	}"
  TOP="$(git -C "$COMMIT_DIR" rev-parse --show-toplevel 2>/dev/null)" || continue
  # staged diff はどのサブディレクトリからでも repo 全体を出すので、同じ作業ツリーは 1 回だけ見る
  case "$SEEN" in *$'\n'"$TOP"$'\n'*) continue ;; esac
  SEEN="${SEEN}${TOP}"$'\n'
  OUT="$(cd "$COMMIT_DIR" && bash "$DETECT" --staged 2>/dev/null)" && RC=0 || RC=$?
  if [ "$RC" -le 1 ]; then CHECKED=1; fi
  if [ "$RC" = 1 ] && [ -n "$OUT" ]; then  # mutation-ok: detect の契約上 RC=1 ⟺ OUT 非空。2 条件は相関し && と || で結果不変（防御的二重確認）
    COUNT=$((COUNT + $(printf '%s\n' "$OUT" | grep -c . || true)))
    PLACES="${PLACES:+${PLACES}・}${COMMIT_DIR}"
  fi
done <<< "$COMMIT_DIRS"
[ "$CHECKED" -eq 0 ] && safe_hook_error NotFound "could not read staged comments in the commit directory"
[ "$COUNT" -eq 0 ] && safe_hook_error NotFound "no external id in staged comments"

# /comment-polish --staged は Claude の cwd の staged を見るので、commit 先が cwd と違うときは実行する場所を添える
WHERE=""
if ! [ "$PLACES" -ef "$HOOK_CWD" ]; then WHERE="${PLACES} で "; fi
safe_hook_emit_context "PreToolUse" "[comment] staged なコメントに git 外の参照 ID が ${COUNT} 件あります（Linear ID / URL）。コミット前に ${WHERE}/comment-polish --staged で精査・除去できます（背景の文は残し ID だけ落とします）。"

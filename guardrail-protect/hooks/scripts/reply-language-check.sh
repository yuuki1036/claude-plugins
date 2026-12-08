#!/usr/bin/env bash
# reply-language-check.sh — Stop hook
#
# 最終応答の地の文が settings の `language`（日本語）と違えば、日本語で返し直すよう additionalContext で
# 1 回だけ知らせる（GitHub issue #420）。`language` の設定は system prompt への指示にとどまり、
# m1 の transcript では 2026-10-01〜12-08 に英語の最終応答が 17 件あり、人が 2 回直していた。
# 判定と黙る条件は `detect-reply-language.py` の docstring。
#
# 同じ検出を繰り返し注入しない: Stop hook の注入で再開したターン（`stop_hook_active`。この hook 以外の
# 注入でも立つ）では検出器が黙る。
# Stop の additionalContext は会話を継続させるので、直らない検出を毎回出すとターンが終わらなくなる。
#
# fail-open: python3 が無ければ Unexpected を通知して通す。

source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh"
safe_hook_init "guardrail-protect:reply-language-check"

command -v python3 >/dev/null 2>&1 || safe_hook_error Unexpected "python3 not installed; reply-language-check skipped"

input=$(safe_hook_input)
[ -n "$input" ] || safe_hook_error Validation "empty hook input"

lang=$(printf '%s' "$input" | python3 "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/detect-reply-language.py") && rc=0 || rc=$?
if [ "$rc" -ne 0 ]; then
  safe_hook_error Unexpected "reply language detector failed (rc=${rc})"
fi
[ -n "$lang" ] || exit 0

safe_hook_emit_context Stop "[guardrail-protect] reply-language-check: 最終応答の地の文が設定の言語（${lang}）ではない。同じ内容を日本語で書き直して返す（識別子・コマンド・引用はそのままでよい。利用者が英語での出力を求めた回は書き直さない）。"
exit 0

#!/usr/bin/env bash
# zsh-trap-guard.sh
#
# Bash tool のシェルが zsh のとき、bash のつもりで書くと黙って壊れる書き方を PreToolUse で止める
# （GitHub issue #254）。判定は `detect-zsh-traps.py`（規則ごとの根拠はその docstring）。
#
# 実測（過去の transcript の Bash 呼び出し 22,307 回）: オプション値の未引用グロブ 296 回
# （うち 292 回が結果に no matches found）/ 語頭の = 100 回 / `$VAR:c` 10 回 / path・status への代入 4 回。
# 目視で誤検出は 0。後ろ 2 つはエラーが出ずに空出力・PATH 破壊で**黙って結果を誤る**型で、
# 止めないと気づけない。echo のエスケープは 3 回・実害未確認なので止めず、コンテキストに警告を出す。
# `PIPESTATUS`（137,887 回のうち 192 回。値が取れた回は無い）は止める。パイプの直後の `$?`（整形だけのコマンドで
# 終わるパイプで 696 回）は、前のコマンドの成否を問わない回にも当たるので、警告だけにする（GitHub issue #819）。
# 語頭の = は Claude Code 2.1.328 以降では壊れない（Bash tool が NO_EQUALS で実行する）ので、版が分かれば
# 検査しない。m1 の 2026-10-06〜11-29 の停止 154 件はこの規則だけで止めていた（GitHub issue #419）。
#
# 黙る条件: シェルが zsh でない（`CLAUDE_CODE_SHELL` → `SHELL` の順で見る）/ 事前フィルタに
# 当たらない / 解析できない（検出器が何も返さない）。
#
# fail-open: jq / python3 が無ければ Unexpected を通知して通す。このガードが守るのは結果の正しさで、
# 安全性ではない（止められなくても、壊れたコマンドが失敗するだけ）。

source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh"
safe_hook_init "guardrail-protect:zsh-trap-guard"

shell_path="${CLAUDE_CODE_SHELL:-${SHELL:-}}"
case "${shell_path##*/}" in
  zsh|zsh-*) ;;
  *) exit 0 ;;
esac

command -v jq      >/dev/null 2>&1 || safe_hook_error Unexpected "jq not installed; zsh-trap-guard skipped"
command -v python3 >/dev/null 2>&1 || safe_hook_error Unexpected "python3 not installed; zsh-trap-guard skipped"

input=$(safe_hook_input)
tool_name=$(jq -r '.tool_name // empty' <<< "$input" 2>/dev/null || true)
cmd=$(jq -r '.tool_input.command // empty' <<< "$input" 2>/dev/null || true)
# 語頭の = の検査を Claude Code の版で切り替えるのに使う（detect-zsh-traps.py の docstring）
transcript=$(jq -r '.transcript_path // empty' <<< "$input" 2>/dev/null || true)

# **matcher 単独に依存しない**（`.claude/rules/hooks.md` の二重ゲート規約）
if [ -n "$tool_name" ] && [ "$tool_name" != "Bash" ]; then
  safe_hook_error Validation "not a Bash tool: ${tool_name}"
fi
[ -z "$cmd" ] && safe_hook_error Validation "no command in tool_input"

# 安価な事前フィルタ: どの規則にも当たりえないコマンドは python を起動しない。
# 規則を足したら、ここにも当たる形を足すこと（漏れると検出器に届かない）
prefilter='\$[A-Za-z_0-9]+:|(^|[^A-Za-z0-9_])(path|status)([^A-Za-z0-9_]|$)|(^|[[:space:]])=[^[:space:]]|-[^[:space:]]*[][*?]|(^|[^A-Za-z0-9_])-i?(name|path|wholename|regex|lname)[[:space:]]|echo|PIPESTATUS'
# パイプと `$?` は別の行にあることが多いので、行ごとに見る grep でなくコマンド全体で見る。
# `*'|'*'$?'*` とまとめると、`|` の多い長いコマンドで所要時間が長さの 2 乗で伸びる
reads_exit_status=0
case "$cmd" in *'$?'*|*'${?'*|*'$status'*|*'${status'*) case "$cmd" in *'|'*) reads_exit_status=1 ;; esac ;; esac
if [ "$reads_exit_status" -eq 0 ]; then
  grep -Eq -- "$prefilter" <<< "$cmd" || exit 0
fi

detection=$(printf '%s' "$cmd" | python3 "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/detect-zsh-traps.py" "$transcript")
[ -n "$detection" ] || exit 0

advisory_rules='^(echo-escape|pipe-status)	'
blocking=$(grep -Ev "$advisory_rules" <<< "$detection" | cut -f2- || true)
advisory=$(grep -E "$advisory_rules" <<< "$detection" | cut -f2- || true)

if [ -n "$blocking" ]; then
  # `[ ] && …` を `$( )` の最後に置かない（`.claude/rules/shell.md`）
  lines=$(sed 's/^/  - /' <<< "$blocking")
  if [ -n "$advisory" ]; then lines="${lines}"$'\n'$(sed 's/^/  - /' <<< "$advisory"); fi
  cat >&2 <<EOF
[guardrail-protect] zsh で意図どおりに動かない書き方がある（zsh-trap-guard）

${lines}

Bash tool のシェルは ${shell_path} です。bash の前提で書くと、エラーになるか、黙って別の値になります。
上の箇所を書き直してから実行してください。
EOF
  exit 2
fi

safe_hook_emit_context PreToolUse "[guardrail-protect] zsh-trap-guard: $(tr '\n' ' ' <<< "$advisory")"
exit 0

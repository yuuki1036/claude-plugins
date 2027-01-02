#!/usr/bin/env bash
# bash-guards.sh
#
# PreToolUse(Bash) の入口（GitHub issue #884）。入力を 1 回だけ読み、事前フィルタ
# （`lib/bash-guard-filters.sh`）に当たった検査だけを起動する。
# 検査を 1 本ずつ hooks.json に登録すると、Bash のたびに 8 本が同時に起動し、PC が混んでいると
# 制限時間に間に合わず、検査なしで操作が進む。
#
# 検査は別プロセスのまま並列に動かす。1 つが途中で落ちても残りは最後まで動き、検査が自分で終わった回の
# 結果は、1 つずつ登録していたときと同じになる。
#   - 1 つでも exit 2 → exit 2。止めた検査の stderr を起動した順に全部出し、ほかの検査の知らせも続けて stderr に出す
#     （exit 2 の理由は stderr で Claude に渡る）
#   - どれも止めない → stdout の JSON を 1 つにまとめて返す
#   - 検査が異常終了した・期限までに終わらない → public-leak-guard なら exit 2、ほかは失敗の記録を残して通す
#
# 迷ったら多く動かす側に倒す: jq が無い・入力の JSON が壊れている回は、コマンドを見るフィルタを使わずに
# 検査を全部動かす（public-leak-guard だけは入力の文字列で決められるので、いつもフィルタを通す）。
# 入口自身の失敗は、公開につながる入力なら exit 2（public-leak-guard の fail-closed をここで弱めない）。

SECONDS=0    # 環境に SECONDS があると、その値から数え始める

source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh"
source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/bash-guard-filters.sh"
safe_hook_init "guardrail-protect:bash-guards"

input=$(safe_hook_input)

guards_fail() {
  if public_leak_relevant "$input"; then
    echo "[guardrail-protect] bash-guards: ${1}。公開先への送信かを判定できないので止めた" >&2
    exit 2
  fi
  echo "[guardrail-protect:bash-guards:Unexpected] ${1}" >&2
  exit 0
}

# safe-hook の ERR trap（exit 0）を上書きする。関数の中の失敗では ERR trap が呼ばれず、
# 失敗したコマンドの終了コードのまま終わる（2 以外は止めずに通る）ので、失敗しうる処理は関数に入れず、下の本体に置く
trap 'guards_fail "exit $? at line $LINENO"' ERR

# 起動からこの秒数で、終わっていない検査を打ち切る。hooks.json の timeout に達すると、ほかの検査が
# 出した「止める」ごと捨てられて操作が通るので、それより前に、public-leak-guard が自分で止まる時間より後に置く
deadline=11

scripts="${CLAUDE_PLUGIN_ROOT}/hooks/scripts"
guards=()
pids=()
rcs=()
outs=()
errs=()

# 検査ごとに出力を受けるファイル。mktemp の起動を省くため、名前だけ決めて noclobber で作る
# （同じ名前のファイルや symlink が先にあれば開けずに失敗し、上書きしない）。
# 置き場所に書けなければ、1 本ずつ動かす（stderr は分けずにそのまま流す）
work="${TMPDIR:-/tmp}"
work="${work%/}/bash-guards.$$.$RANDOM$RANDOM"
parallel=0
if [ -d "${work%/*}" ] && [ -w "${work%/*}" ]; then
  parallel=1
  guard_umask=$(umask)
  umask 077
  set -o noclobber
  trap 'if [ "${#pids[@]}" -gt 0 ]; then rm -f "$work".*; fi' EXIT
fi

start_guard() {
  local i=${#guards[@]}
  guards+=("$1")
  if [ "$parallel" -eq 1 ]; then
    # 出力のファイルだけを 0600 で作り、検査には元の umask を渡す（検査も記録やキャッシュを書く）
    printf '%s' "$input" | { umask "$guard_umask"; exec bash "$scripts/$1.sh"; } > "$work.$i.out" 2> "$work.$i.err" &
    pids+=("$!")
  fi
}

# 期限が来たら、終わっていない検査とその子孫を止める。引数は並列に動かした検査の pid（1 本ずつ動かす回は空で、
# 入口の子のうち自分以外を検査とみなす）。入口が先に終わらせた回は fd 9 に 1 行届くので、何もしない。
# 1 行も届かずに閉じた回は、入口が途中で死んでいるので、すぐに止める
watch_deadline() {
  local left=$((deadline - SECONDS)) self tree targets
  if [ "$left" -lt 1 ]; then left=1; fi
  if read -r -t "$left" _; then return 0; fi
  self=$(exec sh -c 'echo "$PPID"')
  if tree=$(ps -A -o pid= -o ppid=); then
    # 終わった検査の pid が別のプロセスに使われていても止めないように、親が入口か、入口が死んで 1 になったものだけを見る
    targets=$(awk -v root="$$" -v self="$self" -v guards="$*" '
      { parent[$1] = $2; kids[$2] = kids[$2] " " $1 }
      function take(p, list, n, i) {
        if (p == self) return
        print p
        n = split(kids[p], list, " ")
        for (i = 1; i <= n; i++) take(list[i])
      }
      END {
        n = split(guards == "" ? kids[root] : guards, top, " ")
        for (i = 1; i <= n; i++) if (parent[top[i]] == root || parent[top[i]] == 1) take(top[i])
      }' <<< "$tree")
  else
    # ps が無い・この書き方を受け付けない環境では子孫を引けず、検査だけを止める（1 本ずつ動かす回は止められない）
    targets="$*"
  fi
  # shellcheck disable=SC2086  # pid の並びを 1 つずつの引数に分ける
  if [ -n "$targets" ]; then kill -KILL $targets; fi
}

# 事前フィルタに当たったと検査に伝え、同じ照合を省かせる。最も時間のかかる public-leak-guard を、
# jq の前に始める
export BASH_GUARDS_MATCHED=1
if public_leak_relevant "$input"; then start_guard public-leak-guard; fi
if cmd=$(jq -r '.tool_input.command // empty' <<< "$input" 2>/dev/null); then
  if pre_commit_relevant "$cmd"; then start_guard pre-commit-guard; fi
  if gh_ref_relevant "$cmd"; then start_guard gh-ref-guard; fi
  if hook_isolation_relevant "$cmd"; then start_guard hook-isolation-guard; fi
  if gh_read_relevant "$cmd"; then start_guard gh-read-guard; fi
  if transcript_count_relevant "$cmd"; then start_guard transcript-count-guard; fi
  # grep を起動するフィルタは遅いので、ほかの検査を始めた後に置く
  if bash_tool_shell_is_zsh && zsh_trap_relevant "$cmd"; then start_guard zsh-trap-guard; fi
  if branch_drift_relevant "$cmd"; then start_guard branch-drift-guard; fi
else
  unset BASH_GUARDS_MATCHED
  for name in pre-commit-guard gh-ref-guard hook-isolation-guard gh-read-guard \
              transcript-count-guard zsh-trap-guard branch-drift-guard; do
    start_guard "$name"
  done
fi

count=${#guards[@]}
if [ "$count" -eq 0 ]; then exit 0; fi
set +o noclobber    # /dev/fd も「既にあるファイル」として断られる
exec 9> >(watch_deadline ${pids[@]+"${pids[@]}"} > /dev/null 2>&1)

for ((i = 0; i < count; i++)); do
  out=""
  err=""
  if [ "$parallel" -eq 1 ]; then
    # 打ち切った検査について bash が出す「Killed」の行は捨てる
    { wait "${pids[i]}" && rc=0 || rc=$?; } 2> /dev/null
    if [ -s "$work.$i.out" ]; then out=$(< "$work.$i.out"); fi
    if [ -s "$work.$i.err" ]; then err=$(< "$work.$i.err"); fi
  elif [ "$SECONDS" -ge "$deadline" ]; then
    rc=137
  else
    out=$(printf '%s' "$input" | bash "$scripts/${guards[i]}.sh" 9>&-) && rc=0 || rc=$?
  fi
  if [ "$rc" -eq 137 ] && [ "$SECONDS" -ge "$deadline" ]; then
    err="${err:+${err}$'\n'}[guardrail-protect] ${guards[i]}: ${deadline} 秒で終わらないので打ち切った"
  fi
  rcs+=("$rc")
  outs+=("$out")
  errs+=("$err")
done

# 見張りを終わらせる。期限が来た後は読む側がいないので、サブシェルで書く（入口で書くと SIGPIPE で落ちる。
# SIGPIPE を無視しても、bash 3.2 は書けなかった文字を残し、次の出力に混ぜる）
( echo done >&9 ) 2> /dev/null || true
exec 9>&-

blocked=0
failed_rc=0
failed=""
for ((i = 0; i < count; i++)); do
  case "${rcs[i]}" in
    0) ;;
    2) blocked=1 ;;
    *)
      # 想定外の終わり方（強制終了・スクリプトが無いなど）
      if [ "${guards[i]}" = "public-leak-guard" ]; then
        errs[i]="${errs[i]:+${errs[i]}$'\n'}[guardrail-protect] public-leak-guard: 異常終了した (rc=${rcs[i]})。公開先への送信かを判定できないので止めた"
        rcs[i]=2
        blocked=1
      else
        errs[i]="${errs[i]:+${errs[i]}$'\n'}[guardrail-protect:${guards[i]}:Unexpected] exit ${rcs[i]}"
        failed_rc=${rcs[i]}
        failed="${failed:+${failed}, }${guards[i]}"
      fi
      ;;
  esac
done

notes=()
for ((i = 0; i < count; i++)); do
  if [ -n "${outs[i]}" ]; then notes+=("${outs[i]}"); fi
done

if [ "$blocked" -eq 1 ]; then
  for ((i = 0; i < count; i++)); do
    if [ "${rcs[i]}" -eq 2 ] && [ -n "${errs[i]}" ]; then printf '%s\n' "${errs[i]}" >&2; fi
  done
  if [ "${#notes[@]}" -gt 0 ]; then
    text=$(printf '%s\n' "${notes[@]}" | jq -rs 'map(.hookSpecificOutput.additionalContext, .hookSpecificOutput.permissionDecisionReason, .systemMessage | select(. != null)) | join("\n")' 2>/dev/null) \
      || text=$(printf '%s\n' "${notes[@]}")
    printf '%s\n' "$text" >&2
  fi
  # 止めていない検査の stderr のうち、失敗の記録だけを残す（ほかは理由の文に混ざるだけ）
  for ((i = 0; i < count; i++)); do
    if [ "${rcs[i]}" -ne 2 ]; then
      case "${errs[i]}" in *Unexpected*) printf '%s\n' "${errs[i]}" >&2 ;; esac
    fi
  done
  exit 2
fi

for ((i = 0; i < count; i++)); do
  if [ -n "${errs[i]}" ]; then printf '%s\n' "${errs[i]}" >&2; fi
done

# 知らせがある回は exit 0 で返すので、失敗した検査の名前を利用者に見える欄に足す
if [ -n "$failed" ] && [ "${#notes[@]}" -gt 0 ]; then
  notes+=("{\"systemMessage\":\"[guardrail-protect] 検査が失敗した: ${failed}\"}")
fi

case "${#notes[@]}" in
  0) exit "$failed_rc" ;;
  1) printf '%s\n' "${notes[0]}" ;;
  *)
    # permissionDecision を返すのは public-leak-guard だけなので、add で重ねても判断は消えない
    merged=$(printf '%s\n' "${notes[@]}" | jq -cs '
      (map(.hookSpecificOutput.additionalContext // empty) | join("\n")) as $context
      | (map(.systemMessage // empty) | join("\n")) as $message
      | ((map(.hookSpecificOutput // {} | del(.additionalContext)) | add)
          + (if $context == "" then {} else {additionalContext: $context} end)) as $specific
      | (if $specific == {} then {} else {hookSpecificOutput: $specific} end)
        + (if $message == "" then {} else {systemMessage: $message} end)') \
      || guards_fail "検査の出力をまとめられない"
    printf '%s\n' "$merged"
    ;;
esac
exit 0

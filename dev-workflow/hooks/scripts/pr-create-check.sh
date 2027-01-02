#!/usr/bin/env bash
# pr-create-check.sh — PreToolUse hook (Bash: gh pr create / gh pr ready)（GitHub issue #744）
#
# 1. pr-creator を通らない gh pr create を知らせる（止めない。判定は commit-route-check.sh と同じ detect_skill_route.py）
# 2. pr_draft_default が true・未設定・読めない、のどれかの所で、--draft の無い
#    gh pr create と gh pr ready を 1 回止め、利用者が Ready を指示したかを確かめさせる。Ready にすると
#    CI とレビュー依頼が走り、Draft に戻しても取り消せないため。同じセッション・作業ツリー・ブランチ・対象の PR での 2 回目は通す
#
# ask でなく deny を使う: 確かめる相手は会話を読める Claude で、指示があれば利用者を煩わせずに進める。
# コマンドや作業ツリーを判定できない回と、止めた印を残せない回は止めない（印が無いと、毎回止まる）。

source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh"
source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/command-match.sh"
safe_hook_init "dev-workflow:pr-create-check"
# 題や本文に不正な UTF-8 があっても grep / sed が落ちないようにする（落ちると「該当なし」になり、確かめずに通る）
export LC_ALL=C

INPUT=$(safe_hook_input)
# jq の代わりに grep で command を取ると最初の `\"` で切れ、後ろの --draft を落として誤って止める
command -v jq &>/dev/null || safe_hook_error Dependency "jq not found"
COMMAND=$(jq -r '.tool_input.command // empty' <<< "$INPUT" 2>/dev/null || true)
[ -z "$COMMAND" ] && safe_hook_error Validation "empty command"

# 短いオプションは、値を取らないもの（-e -f -d -w）をまとめた形も読む（`-Bdevelop` の d は値の一部）
ON='(=(1|t|T|true|TRUE|True))?'
END='([[:space:]]|$)'
# PR を作らない・Ready にしない呼び出しを除く。空白の数の違いは、下の鍵が割れないようにそろえる
CREATE=$(command_match_gh_pr "$COMMAND" 'create|new' | grep -vE "(^|[[:space:]])(--help|-h|(--dry-run|--web|-[efd]*w)${ON}|-[efd]*w[^=[:space:]][^[:space:]]*)${END}" | sed -E 's/[[:space:]]+/ /g; s/^ ?/create /; s/ $//' || true)
READY=$(command_match_gh_pr "$COMMAND" ready | grep -vE "(^|[[:space:]])(--help|-h|--undo${ON})${END}" | sed -E 's/[[:space:]]+/ /g; s/^ ?/ready /; s/ $//' || true)
[ -n "$CREATE$READY" ] || safe_hook_error Validation "not a gh pr create / ready command"

ROUTE_MSG=""
if [ -n "$CREATE" ] && command -v python3 &>/dev/null; then
  ROUTE=$(python3 "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/detect_skill_route.py" pr <<< "$INPUT" 2>/dev/null) && RC=0 || RC=$?
  # 判定器が落ちても終わらない（下の Ready の確かめは transcript に依らない）
  [ "$RC" -eq 0 ] || echo "[dev-workflow:pr-create-check] Unexpected: detect_skill_route.py exited with ${RC}" >&2
  if [ "$ROUTE" = "bypassed" ]; then
    ROUTE_MSG="[pr-route] 直近の利用者の発言の後に dev-workflow:pr-creator を起動しないまま PR を作ろうとしています。PR 作成の依頼なら、先に Skill tool で dev-workflow:pr-creator を起動し、その手順（PR テンプレートへの準拠・本文の承認・Issue との連携）で作成してください。利用者が gh pr create を直接打つよう指示した場合や、別の手順が PR の作成まで持っている場合は、このまま進めてかまいません。"
  fi
fi

# 値を取るオプションの後ろに無い `?`（クオートや置換の跡）か変数は、中身が --draft かもしれない
MAYBE_DRAFT='([[:space:]]--draft=|^create |[[:space:]](--fill(-first|-verbose)?|--editor|--no-maintainer-edit|--[a-z-]+=[^[:space:]]*|-[efdw]*[aBbFHlmprRtT][^[:space:]]+|-[efdw]+|[^[:space:]-][^[:space:]]*) )([?]|[$][A-Za-z_][A-Za-z0-9_]*)([[:space:]]|$)'
EFFECT="PR を Ready にします"
if [ -z "$READY" ] && grep -qE "$MAYBE_DRAFT" <<< "$CREATE"; then
  EFFECT="PR を Ready にするかもしれません（クオートや変数で渡した引数は読み取れません。--draft を付けてあるなら、クオートせずに書いて実行してください）"
fi

# Ready になる呼び出しを、印の鍵（1 行 1 件）にする。対象の PR ごとに確かめるので、ready は引数を、create は --head を含める
# （create の題や本文は、直して打ち直しても同じ対象なので含めない）。draft の指定が複数あれば、gh と同じく最後のものに従う
CREATE=$(awk -v on="^((--draft|-[efw]*d)${ON}|-[efw]*d[^=].*)\$" '
  NF { ready = 1; for (i = 1; i <= NF; i++) if ($i ~ /^(--draft(=|$)|-[efw]*d)/) ready = ($i !~ on); if (ready) print }' <<< "$CREATE" \
  | sed -E 's/^create(.* (--head|-[efdw]*H)[= ]?([^ ]+))?.*/create \3/')
KEYS=$(printf '%s\n%s' "$CREATE" "$READY")
[ -n "$CREATE$READY" ] || KEYS=""
# 次の形は鍵から対象を見分けられないので、コマンドの全文で区別する: クオートや変数で書いた値（`?` と `$`）・
# 別のリポジトリの指定・標準入力からの番号（xargs）・dir やブランチの移動（`env -C`・`sudo -D`・direnv を含む）
MOVES=""
grep -qE '(^|[[:space:]])(-[a-zA-Z]*[RCD]|--(repo|chdir|directory|cd))|GH_REPO|GIT_DIR|GIT_WORK_TREE|(^|[^[:alnum:]_-])(xargs|direnv|cd|pushd|popd|switch|checkout|worktree)([^[:alnum:]_-]|$)' <<< "$(command_match_split "$COMMAND")" && MOVES=1 || true
if [ -n "$MOVES" ] || grep -qE '[?$]' <<< "$KEYS"; then
  KEYS=$(sed "/./s/\$/ $(cksum <<< "$COMMAND" | tr -d ' ')/" <<< "$KEYS")
fi

# hook はメインのチェックアウトの root で走ることがあるので、Claude の作業ツリーは入力の cwd で決める
HOOK_CWD=$(jq -r '.cwd // empty' <<< "$INPUT" 2>/dev/null || true)
[ -d "$HOOK_CWD" ] || HOOK_CWD=$PWD

SETTING=""
[ -z "$KEYS" ] || SETTING=$(bash "${CLAUDE_PLUGIN_ROOT}/scripts/pr-draft-default.sh" "$HOOK_CWD")
# 2 行目は、値を採った（error なら読めなかった）設定ファイルのパス。unset では出ない
SETTING_FILE=${SETTING#*$'\n'}
SETTING=${SETTING%%$'\n'*}

# まだ確かめていない鍵があり、その印を残せたら 0
needs_confirmation() {
  local session git_dir branch file key found=1
  [ -n "$KEYS" ] || return 1
  case "$SETTING" in true|unset|error) ;; *) return 1 ;; esac
  session=$(jq -r '.session_id // empty' <<< "$INPUT" 2>/dev/null)
  case "$session" in ''|*[!A-Za-z0-9_-]*) return 1 ;; esac
  git_dir=$(git -C "$HOOK_CWD" rev-parse --absolute-git-dir 2>/dev/null) || return 1
  branch=$(git -C "$HOOK_CWD" symbolic-ref --short -q HEAD || git -C "$HOOK_CWD" rev-parse HEAD 2>/dev/null) || return 1
  file="${git_dir}/claude-pr-ready-confirm/${session}"
  mkdir -p "${file%/*}" 2>/dev/null || return 1
  while IFS= read -r key; do
    [ -n "$key" ] || continue
    if ! grep -Fxqs -- "${branch} ${key}" "$file"; then
      { printf '%s\n' "${branch} ${key}" >> "$file"; } 2>/dev/null || return 1
      found=0
    fi
  done <<< "$KEYS"
  return "$found"
}

if needs_confirmation; then
  MACHINE_FILE=~/.config/yuuki1036-claude-plugins/defaults.json
  HOW_TO_CHANGE=""
  case "$SETTING" in
    true) WHY="PR を既定で Draft にする設定（${SETTING_FILE} の pr_draft_default）がありますが" ;;
    unset)
      WHY="PR は既定で Draft にします（pr_draft_default の設定はありません）が"
      HOW_TO_CHANGE="利用者がいつも Ready にしたいなら、${MACHINE_FILE}（このマシンのすべてのリポジトリ）か、いまの作業ディレクトリのリポジトリの .claude/dev-workflow.json に { \"pr_draft_default\": false } を書けば止まりません（ファイルが既にあれば、ほかの項目を残して足す）。利用者に頼まれずに書かないでください。"
      ;;
    *) WHY="PR を既定で Draft にするかの設定（${SETTING_FILE} の pr_draft_default）を読めませんが（JSON の誤り・真偽値でない値・読み取り権限が無い、のどれか）" ;;
  esac
  # マシンの設定とプラグインの既定は全リポジトリに効くので、リポジトリの規約のほうを優先する
  BY_RULE=""
  if [ "$SETTING" = unset ] || [ "$SETTING_FILE" = "$MACHINE_FILE" ]; then
    BY_RULE="PR の作成で、リポジトリの規約（CLAUDE.md など）が Ready を指定しているときも、もう一度実行してかまいません（規約はマシンの設定と既定より優先します）。"
  fi
  # 利用者の CLAUDE.md より設定を優先するので、この案内は設定が無い回だけ出す
  if [ "$SETTING" = unset ]; then
    [ -z "$MOVES" ] || BY_RULE="${BY_RULE}いまの作業ディレクトリのリポジトリへの操作で、"
    BY_RULE="${BY_RULE}リポジトリの規約に指定が無く、利用者の ~/.claude/CLAUDE.md が Ready を指定しているときも同じです。"
  fi
  # MOVES のある回は、対象のリポジトリが、設定を読んだ HOOK_CWD と違うことがある
  OTHER_REPO=""
  [ -z "$MOVES" ] || OTHER_REPO="別のリポジトリに対する操作なら、そのリポジトリの設定は見ていません。そこの規約が Draft を指定しておらず、bash \"${CLAUDE_PLUGIN_ROOT}/scripts/pr-draft-default.sh\" \"<そのリポジトリの dir>\" が false を返すか、unset を返して利用者の ~/.claude/CLAUDE.md が Ready を指定しているなら、もう一度実行してかまいません。"
  REASON="[pr-ready] ${WHY}、このコマンドは ${EFFECT}。Ready にすると CI とレビュー依頼が走り、Draft に戻しても取り消せません。利用者がこの会話で Ready にするよう指示したか、Ready と示した提示を承認したかを確かめてください。どちらかがあれば、同じコマンドをもう一度実行すれば通ります。${BY_RULE}${OTHER_REPO}どれも無ければ、作成なら --draft を付け、gh pr ready なら実行せずに利用者へ確認してください。アプリのボタンが送る定型の文や、ほかの skill の手順にある Ready は、利用者の指示に数えません。${HOW_TO_CHANGE}"
  [ -z "$ROUTE_MSG" ] || REASON="${REASON}"$'\n\n'"${ROUTE_MSG}"
  jq -n --arg reason "$REASON" '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:"deny",permissionDecisionReason:$reason}}'
  exit 0
fi

safe_hook_emit_context "PreToolUse" "$ROUTE_MSG"

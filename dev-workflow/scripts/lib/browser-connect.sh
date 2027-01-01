# shellcheck shell=bash
# browser_connect（chrome-devtools-mcp の接続方式）の読み取り（正本）。scripts/launch-chrome-devtools.sh
# （MCP の起動引数）と scripts/chrome-profile-lock.sh（起動前に見るプロファイル）が source する。
# **他所へ複製しない**: 読む順か値の解釈が片方だけ変わると、MCP が使うのと違うプロファイルの lock を見る
# （複製していた頃、`userDataDir=`（path が空）の扱いが既にずれていた / GitHub issue #306）。
#
# browser_connect_resolve: リポジトリの .claude/dev-workflow.json も読み、次の 2 つを設定する
#   BROWSER_CONNECT_MODE=autoConnect|userDataDir|default
#   BROWSER_CONNECT_DIR=<path>     userDataDir のときだけ。値は加工しない（相対・`~` もそのまま）
# 読む順: DEV_WORKFLOW_BROWSER_CONNECT（.mcp.json の env が ${user_config.browser_connect} を展開して
# MCP プロセスに渡す。userConfig は MCP config で展開される: code.claude.com/docs/en/plugins-reference）
# → .claude/dev-workflow.json の browser_connect（環境変数が空のとき。browser_connect_from_repo）→ default。
# userConfig の既定は空にする。`default` を既定に置くと、未設定の回も環境変数に値が入り、JSON が読まれない（GitHub issue #870）。
# 展開されずに残ったリテラル `${user_config...}` は値として扱わない。
# `userDataDir=`（path が空）と未知の値は default: chrome-devtools-mcp も空の userDataDir は既定の
# プロファイルにする（1.11.0 の BrowserManager で確認）ので、空の `--userDataDir=` を渡さずに揃える。
# default は起動ラッパが --isolated（一時プロファイル）で起動し、chrome-profile-lock.sh はプロファイルを見ない。
browser_connect_resolve() {
  local raw="${DEV_WORKFLOW_BROWSER_CONNECT:-}"
  case "$raw" in *'${user_config'*) raw="" ;; esac
  [ -n "$raw" ] || raw="$(browser_connect_from_repo)"
  BROWSER_CONNECT_DIR=""
  case "$raw" in
    autoConnect) BROWSER_CONNECT_MODE=autoConnect ;;
    userDataDir=?*) BROWSER_CONNECT_MODE=userDataDir; BROWSER_CONNECT_DIR="${raw#userDataDir=}" ;;
    *) BROWSER_CONNECT_MODE=default ;;
  esac
}

# browser_connect_from_repo: cwd から作業ツリーのルートまで上り、無ければメインのチェックアウトを見て、
# browser_connect の値がある最初の .claude/dev-workflow.json の値を出す。
# cwd だけを見ると、サブディレクトリや worktree へ移った後の chrome-profile-lock.sh が、実 Chrome につないだ回を
# isolated と報告する。メインも見るのは、設定を git から外している repo では worktree にファイルが無いため（GitHub issue #870）。
# 書いてあるのに読めない回は、stderr に知らせて何も出さない（default になる）。
browser_connect_from_repo() {
  local top common main dir config value jq candidate
  local dirs=()
  top="$(git rev-parse --show-toplevel 2>/dev/null)" || top=""
  dir="$(pwd -P)"
  dirs+=("$dir")
  while [ -n "$top" ] && [ "$dir" != "$top" ] && [ -n "$dir" ]; do
    dir="${dir%/*}"
    dirs+=("$dir")
  done
  if common="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)"; then
    # submodule の共通 dir は親リポジトリの .git/modules/ の下にあり、作業ツリーの場所は git だけが知っている
    main="$(env -u GIT_DIR -u GIT_WORK_TREE git -C "$common" rev-parse --show-toplevel 2>/dev/null)" || main="$(dirname "$common")"
    dirs+=("$main")
  fi
  for dir in "${dirs[@]}"; do
    config="${dir}/.claude/dev-workflow.json"
    # ほかの設定と共用のファイルなので、browser_connect が無ければ読まない
    grep -q '"browser_connect"' "$config" 2>/dev/null || continue
    # GUI アプリから起動した MCP の PATH には Homebrew が無いことがある。PATH だけで探すと、Bash 側と違う値に読む
    jq="$(command -v jq 2>/dev/null)" || jq=""
    for candidate in ${BROWSER_CONNECT_JQ_CANDIDATES-/opt/homebrew/bin/jq /usr/local/bin/jq}; do
      [ -z "$jq" ] && [ -x "$candidate" ] && jq="$candidate"
    done
    if [ -z "$jq" ]; then
      echo "browser-connect: jq が無いため ${config} の browser_connect を読めません。default（一時プロファイル）として扱います。" >&2
      return 0
    fi
    if ! value="$("$jq" -r '.browser_connect // empty' "$config" 2>/dev/null)"; then
      echo "browser-connect: ${config} を JSON として読めません。browser_connect は default（一時プロファイル）として扱います。" >&2
      return 0
    fi
    [ -n "$value" ] || continue
    printf '%s\n' "$value"
    return 0
  done
}

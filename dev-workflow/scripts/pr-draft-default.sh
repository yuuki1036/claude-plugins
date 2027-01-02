#!/usr/bin/env bash
# pr-draft-default.sh — PR を既定で Draft にする設定（pr_draft_default）を読む（GitHub issue #744・#853）
#
# pr-creator の Step 1 と、hook の pr-create-check.sh が呼ぶ（読み方を 1 つにして、skill と hook の判断をずらさない）。
#
# 使い方: pr-draft-default.sh [<作業ツリーの中の dir>]（省略時は cwd）
# 出力: 1 行目は true / false / unset（設定が無い。呼び出し側が、利用者の ~/.claude/CLAUDE.md の指定、無ければ Draft で決める）/ error（書いてあるのに読めない: JSON の誤り・真偽値でない値・読み取り権限が無い・jq が無い）。
#       2 行目は値を採ったファイル（error なら読めなかったファイル）のパス。unset では出ない
#       unset を true に寄せないのは、呼び出し側が「設定でなく既定で決まった」と示せるようにするため
# exit: 常に 0
#
# 作業ツリーのルート → メインのチェックアウト（どちらも .claude/dev-workflow.json）→ マシンの設定
# （~/.config/yuuki1036-claude-plugins/defaults.json）の順に見て、最初に値のあったものを採る。メインも見るのは、設定を git から
# 外している repo では worktree にファイルが無いため

set -uo pipefail
# UTF-8 のロケールだと、ファイルに不正なバイトがあるときに tr が失敗する。エラーの文言も固定する
export LC_ALL=C

dir="${1:-$PWD}"
# GIT_DIR だけが export されていると、サブディレクトリが自身を作業ツリーのルートとして返す
top="$([ -n "${GIT_WORK_TREE:-}" ] || unset GIT_DIR; git -C "$dir" rev-parse --show-toplevel 2>/dev/null)" || top="$dir"
files=("$top/.claude/dev-workflow.json")
if common="$(git -C "$dir" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)"; then
  # submodule の共通 dir は親リポジトリの .git/modules/ の下にあり、作業ツリーの場所は git だけが知っている
  # GIT_DIR が export されていると、共通 dir 自身が作業ツリーとして返る
  main="$(env -u GIT_DIR -u GIT_WORK_TREE git -C "$common" rev-parse --show-toplevel 2>/dev/null)" || main="$(dirname "$common")"
  files+=("$main/.claude/dev-workflow.json")
fi
files+=(~/.config/yuuki1036-claude-plugins/defaults.json)

for file in "${files[@]}"; do
  if [ ! -e "$file" ]; then
    # 権限の不足やリンクの循環でも -e は偽になるので、無いことを開くときのエラーで確かめる
    case "$(cat "$file" 2>&1 >/dev/null)" in
      *": No such file or directory" | *": Not a directory") continue ;;
    esac
    printf '%s\n%s\n' error "$file"
    exit 0
  fi
  # どのファイルもほかの設定と共用なので、pr_draft_default が無ければ、JSON が誤っていても error にしない。
  # NUL があれば UTF-16 などで、項目の有無を grep では判断できない
  if [ -r "$file" ] && ! grep -q pr_draft_default "$file" && tr -d '\0' < "$file" | cmp -s - "$file"; then continue; fi
  value="$(jq -rs 'if length == 1 then .[0].pr_draft_default else "error" end
    | if type == "boolean" then tostring elif . == null then empty else "error" end' \
    "$file" 2>/dev/null)" || value=error
  if [ -n "$value" ]; then
    printf '%s\n%s\n' "$value" "$file"
    exit 0
  fi
done
echo unset

#!/usr/bin/env bash
# review-guide が解説する対象（PR か、base との差分か）を決める（GitHub issue #834）。
#
# 使い方:
#   guide-target.sh                      # 今のブランチの PR。無ければ base モード
#   guide-target.sh --pr <番号|URL|ブランチ名>   # 渡された PR。取れなければ止まる
#   guide-target.sh --base <ref>         # base モード（--pr と両方あれば --base が勝つ）
#
# 出力（stdout）:
#   PR モード:   mode=pr / pr_number= / pr_title= / pr_url= / pr_head_ref= / pr_base= / pr_head_oid=
#   base モード: mode=base / base_branch= / base_source= / base_refresh=（後ろの 3 つは lib/base-branch.sh の出力のまま）
#                gh か jq が失敗して今のブランチに PR があるかを確かめられなかった回だけ、pr_lookup_error=<失敗の理由> も出す
# 終了コード: 0 決まった / 1 渡された PR を対象にできない / 2 引数の誤り・base を決められない・一時ファイルを作れない。
# 0 以外では stderr に `FATAL:` の理由を出し、stdout には何も出さない。
#
# 渡された PR を取れない回に base モードへ落とさない。頼まれた PR と違うコードを解説し、読み合わせでは
# 今の作業ツリーに修正まで入れてしまう
set -uo pipefail

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PR_ARG=""; BASE_ARG=""
while [ $# -gt 0 ]; do
  case "$1" in
    # 空の値を「引数なし」と読まない（変数の展開に失敗した回が、黙って今のブランチの解説になる）
    --pr)   [ -n "${2:-}" ] || { echo "FATAL: --pr に値が必要（今のブランチを対象にするなら --pr ごと省く）" >&2; exit 2; }; PR_ARG="$2"; shift 2 ;;
    --base) [ -n "${2:-}" ] || { echo "FATAL: --base に値が必要" >&2; exit 2; }; BASE_ARG="$2"; shift 2 ;;
    *) echo "FATAL: 未知の引数: $1" >&2; exit 2 ;;
  esac
done

ERR_FILE=$(mktemp "${TMPDIR:-/tmp}/guide-target.XXXXXX") || { echo "FATAL: 一時ファイルを作れない" >&2; exit 2; }
trap 'rm -f "$ERR_FILE"' EXIT

# 直前の gh か jq の理由を 1 行にする（`key=` の行を差し込ませない）
gh_error() {
  local e
  e=$(tr '\r\n\t' '   ' < "$ERR_FILE" | sed 's/  */ /g; s/^ //; s/ $//')
  printf '%s' "${e:-gh が理由を出さずに失敗した}"
}

base_mode() {
  local out
  out=$(bash "$HERE/lib/base-branch.sh" --refresh ${BASE_ARG:+"$BASE_ARG"}) || {
    if [ -n "$1" ]; then
      echo "今のブランチに PR があるかも確かめられなかった: $1" >&2
    fi
    exit 2
  }
  echo "mode=base"
  printf '%s\n' "$out"
  if [ -n "$1" ]; then
    echo "pr_lookup_error=$1"
  fi
}

if [ -n "$BASE_ARG" ]; then
  base_mode ""
  exit 0
fi

# 値は 1 行に畳む（題に改行が入っても行の形を崩さない）
FIELDS='def one: (. // "") | tostring | gsub("[\r\n]"; " ");
  "pr_number=\(.number | one)", "pr_title=\(.title | one)", "pr_url=\(.url | one)",
  "pr_head_ref=\(.headRefName | one)", "pr_base=\(.baseRefName | one)", "pr_head_oid=\(.headRefOid | one)"'
if [ -n "$PR_ARG" ]; then
  META=$(gh pr view --json number,title,url,headRefName,headRefOid,baseRefName -- "$PR_ARG" 2>"$ERR_FILE") && RC=0 || RC=$?
else
  META=$(gh pr view --json number,title,url,headRefName,headRefOid,baseRefName 2>"$ERR_FILE") && RC=0 || RC=$?
fi
OUT=""
if [ "$RC" -eq 0 ]; then
  OUT=$(printf '%s' "$META" | jq -r "$FIELDS" 2>"$ERR_FILE") || OUT=""
fi
NUMBER=$(printf '%s\n' "$OUT" | sed -n 's/^pr_number=//p')
URL=$(printf '%s\n' "$OUT" | sed -n 's/^pr_url=//p')

if [ -z "$NUMBER" ]; then
  if [ -n "$PR_ARG" ]; then
    echo "FATAL: 渡された PR（${PR_ARG}）を取れない: $(gh_error)" >&2
    exit 1
  fi
  REASON=$(gh_error)
  case "$REASON" in
    # PR が無いと分かった回。どの文面にも当たらない回（認証切れ・通信の失敗など）は有無が分からない
    *"no pull requests found"*|*"not on any branch"*|*"no git remotes found"*) REASON="" ;;
    # GitHub 以外の remote しか無い。未ログインの GitHub Enterprise でも同じ文面になるが、区別できないので黙って進む
    *"point to a known GitHub host"*) REASON="" ;;
  esac
  base_mode "$REASON"
  exit 0
fi

# URL は別のリポジトリの PR でも取れるが、後の手順（triage-signals.sh など）は番号だけを受け取り、今のリポジトリの
# 同じ番号の PR を読む。後の手順と同じ引き方で引き直し、頼まれた PR と同じものかを確かめる
case "$PR_ARG" in
  *://*)
    if ! HERE_URL=$(gh pr view --json url -q .url -- "$NUMBER" 2>"$ERR_FILE"); then
      REASON=$(gh_error)
      case "$REASON" in
        *"Could not resolve to a PullRequest"*)
          echo "FATAL: 渡された PR（${URL}）は別のリポジトリのもの（今のリポジトリに #${NUMBER} の PR は無い）。そのリポジトリで開き直す" >&2 ;;
        *"not a git repository"*|*"no git remotes found"*|*"point to a known GitHub host"*)
          echo "FATAL: 渡された PR（${URL}）を、今いる場所からは番号で引けない: ${REASON}。そのリポジトリで開き直す" >&2 ;;
        *)
          echo "FATAL: 渡された PR（${URL}）が今のリポジトリのものかを確かめられない: ${REASON}" >&2 ;;
      esac
      exit 1
    fi
    if [ "$HERE_URL" != "$URL" ]; then
      echo "FATAL: 渡された PR（${URL}）は別のリポジトリのもの（今のリポジトリの #${NUMBER} は ${HERE_URL}）。そのリポジトリで開き直す" >&2
      exit 1
    fi
    ;;
esac

echo "mode=pr"
printf '%s\n' "$OUT"

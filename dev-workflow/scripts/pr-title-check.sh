#!/usr/bin/env bash
# PR の題に残った Issue ID の接頭辞と gitignore されたパスを、公開前に見つける
# （pr-creator の Step 4.9 / GitHub issue #883）。
#
# 使い方: printf '%s\n' "$pr_body" | bash pr-title-check.sh [--allow-issue-id] [--allow-path] "$pr_title"
#   --allow-issue-id  題に Issue ID を付けてよい回。Issue ID を見ない
#   --allow-path      パスそのものが変更の主題の回（`dist/ を git の管理から外す`）。パスの ng を advisory に下げる
# 出力: 1 行目は TITLE_CHECK=ok か TITLE_CHECK=ng。続けて、ng の理由か [advisory]（止めない）を 1 行ずつ
# exit: 0 = ok / 1 = ng / 2 = 使い方の誤りか、検証できなかった（TITLE_CHECK の行を出さない）
#
# Issue ID は形だけでは `UTF-8: …` と見分けられないので、裏付けと位置で分ける。
#   ng        接頭辞の位置にあり、本文に Issue の URL（/issue/ID・/browse/ID）があるか、ブランチ名に大文字のまま入っている
#   advisory  接頭辞の位置にあるが裏付けが無いか弱い。または、ほかの位置にあって裏付けがある
#   弱い裏付け: 大文字小文字だけが違う形でブランチ名にある（`feat/team-3-x`）。規格の名前は、大文字で入っていてもこちら
set -uo pipefail

# shellcheck source=lib/ignored-paths.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib/ignored-paths.sh" || exit 2

ALLOW_ID=0
ALLOW_PATH=0
while :; do
  case "${1:-}" in
    --allow-issue-id) ALLOW_ID=1 ;;
    --allow-path) ALLOW_PATH=1 ;;
    *) break ;;
  esac
  shift
done
if [ $# -ne 1 ] || [ -z "$1" ]; then
  echo "usage: pr-title-check.sh [--allow-issue-id] [--allow-path] <title>  （本文は stdin）" >&2
  exit 2
fi
TITLE=$1
BODY=$(cat)

FOUND=$(ignored_paths "$TITLE") || { echo "pr-title-check.sh: 題からパスを取り出せない" >&2; exit 2; }
NG=""
ADVISORY=""
add_ng() { NG="${NG}$1"$'\n'; }
add_advisory() { ADVISORY="${ADVISORY}[advisory] $1"$'\n'; }

ID_ERE='[A-Z][A-Z0-9]*-[0-9]+'
# 全角の記号は [ ] に入れない。C ロケールの grep はバイト単位で読む
MARK_ERE='^[[:space:]]*(\[[A-Za-z]+\][[:space:]]*)?'  # `[WIP]` のような印
OPEN_ERE="${MARK_ERE}(\\[|\\(|（|【)?#?"
# Conventional Commits の `type(scope)!:`
TYPE_ERE="${MARK_ERE}[A-Za-z]+(\\([^)]*\\))?!?:"
# ブランチ名に入りうる、規格やアルゴリズムの名前
KNOWN_ERE='^(UTF|UCS|SHA|MD|CRC|AES|RSA|ISO|IEC|RFC|JIS|IEEE|PEP|CVE|HTTP|TLS|SSL|MP|GPT)-'

has_id() { grep -qE "(^|[^A-Za-z0-9])$1([^A-Za-z0-9]|\$)"; }

is_prefix() {
  has_id "$1" <<<"$TYPE" ||
    grep -qE "${OPEN_ERE}$1[[:space:]]*(\\]|\\)|）|】|:|：)|${MARK_ERE}$1[[:space:]]+(-|–|—|\\|)[[:space:]]" <<<"$LEAD"
}

# strong / weak（冒頭の「弱い裏付け」）/ known（規格の名前で、ブランチ名に無い）/ none
evidence() {
  local known=0 in_branch=0
  if grep -qE "$KNOWN_ERE" <<<"$1"; then known=1; fi
  if grep -qiE "(^|[^A-Za-z0-9])$1([^A-Za-z0-9]|\$)" <<<"$BRANCH"; then in_branch=1; fi
  if grep -qE "/(issue|browse)/$1([^A-Za-z0-9]|\$)" <<<"$BODY"; then echo strong
  elif [ "$known" = "1" ]; then if [ "$in_branch" = "1" ]; then echo weak-known; else echo known; fi
  elif has_id "$1" <<<"$BRANCH"; then echo strong
  elif [ "$in_branch" = "1" ]; then echo weak
  else echo none; fi
}

if [ "$ALLOW_ID" = "0" ]; then
  BRANCH=$(git branch --show-current 2>/dev/null) || BRANCH=""
  TYPE=$(grep -oE "$TYPE_ERE" <<<"$TITLE") || TYPE=""
  LEAD=${TITLE#"$TYPE"}
  for ID in $(grep -oE "$ID_ERE" <<<"$TITLE" | awk '!seen[$0]++'); do
    POSITION=other
    if is_prefix "$ID"; then POSITION=prefix; fi
    case "$POSITION:$(evidence "$ID")" in
      prefix:strong) add_ng "Issue ID の接頭辞: ${ID}" ;;
      # 接頭辞でない `TEAM-3 の対応を戻す` は文の一部かもしれないので、裏付けがあっても止めない
      prefix:weak|prefix:weak-known|prefix:none|other:strong|other:weak) add_advisory "題の ${ID} は Issue ID かもしれない" ;;
    esac
  done
fi

while IFS=$'\t' read -r kind path; do
  case "$kind:$ALLOW_PATH" in
    ignored:0) add_ng "gitignored: $path" ;;
    ignored:1|maybe:*) add_advisory "gitignore されたパスかもしれない: $path" ;;
    common:*) add_advisory "gitignore されることの多いパス: $path" ;;
  esac
done <<<"$FOUND"

if [ -n "$NG" ]; then printf 'TITLE_CHECK=ng\n%s' "$NG"; else echo "TITLE_CHECK=ok"; fi
printf '%s' "$ADVISORY"
[ -z "$NG" ]

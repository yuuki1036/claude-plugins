#!/usr/bin/env bash
# project-paths.sh — retro の手順書が使う置き場を 1 行で出す（導出は lib/paths.sh）
#
# exit 0 成功（置き場が実在するかは確かめない） / 2 判定不能（jq 不在・引数不正）
set -euo pipefail

usage() {
  cat <<'USAGE'
usage: project-paths.sh journal-dir | transcript-dir

  journal-dir     台帳の置き場（決め方は lib/paths.sh の fj_journal_dir。
                  候補のうち読まなかった台帳にしか無い行があれば、stderr に警告する）
  transcript-dir  今の dir で始めたセッションの transcript の置き場
USAGE
}

if ! command -v jq >/dev/null 2>&1; then
  printf 'jq が見つかりません（判定不能）\n' >&2
  exit 2
fi

# shellcheck source=lib/paths.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib/paths.sh"

case "${1:-}" in
  journal-dir)    fj_journal_dir ;;
  transcript-dir) fj_transcript_dir ;;
  -h|--help)      usage ;;
  *) usage >&2; exit 2 ;;
esac

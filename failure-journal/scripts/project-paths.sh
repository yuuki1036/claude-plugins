#!/usr/bin/env bash
# project-paths.sh — retro と log-failure の手順書が使う置き場を 1 行で出す（導出は lib/paths.sh）
#
# exit 0 成功（write-dir のほかは、置き場が実在するかを確かめない） / 2 判定不能（jq 不在・引数不正・write-dir の台帳を作れないか開けない）
set -euo pipefail

usage() {
  cat <<'USAGE'
usage: project-paths.sh journal-dir | write-dir | transcript-dir

  journal-dir     読む台帳の置き場（決め方は lib/paths.sh の fj_journal_dir。
                  候補のうち読まなかった台帳にしか無い行があれば、stderr に警告する）
  write-dir       セッション中に書く台帳の置き場。無ければ作る（worktree ではメインのチェックアウト側。
                  決め方は lib/paths.sh の fj_write_dir）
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
  write-dir)
    fj_write_dir || { printf '台帳を作れないか、追記で開けません\n' >&2; exit 2; } ;;
  transcript-dir) fj_transcript_dir ;;
  -h|--help)      usage ;;
  *) usage >&2; exit 2 ;;
esac

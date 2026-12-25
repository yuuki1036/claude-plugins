#!/usr/bin/env bash
# ui-verify-flag.sh — 動作確認の印（cwd の `.claude/.ui-verify-pending`）の読み書き。
#
# 印は作業ツリーに 1 つで、ブランチを切り替えても、`.claude/` ごと worktree へ写しても残る。
# どのブランチのものかを持たせないと、前のブランチの「済み」が今のブランチの確認として読まれる
# （GitHub issue #685）。帯（hooks/verify-band-lib.ts の parseFlag / flagState）も同じ形を読む。
#
# 印の形（1 行 1 値。値の意味の正本は skills/ui-verify/SKILL.md の Step 4）:
#   1 行目  unverified | verified-local | verified-snap
#   2 行目  書いた時刻
#   3 行目  ブランチ名（rebase の途中は rebase しているブランチ。ほかの detached HEAD は `HEAD`。git の外は空）
#   4 行目  書いた時点の HEAD（まだコミットが無ければ空）
#   5 行目  確認の後に最初に UI ファイルを変えた時刻（変えていなければ行ごと無い）
#
# 使い方:
#   ui-verify-flag.sh unverified|verified-local|verified-snap   印を書く
#   ui-verify-flag.sh ui-changed    UI ファイルを変えたことを記録する。確認済みの印には 5 行目だけを足し
#                                   （小修正のたびに確認済みを消さない）、未確認の印はそのまま残す。印が無い・
#                                   状態を読めない・別のブランチの印なら unverified で書き直す。detached HEAD
#                                   での編集は、名前のあるブランチの印も今のブランチの印と同じに扱う
#   ui-verify-flag.sh state         `STATE=` と `SINCE=`（2 行目）を出す
#     STATE  none          印が無い
#            unverified    今のブランチの印で、未確認か、状態を読めない
#            verified-*    今のブランチの確認済み
#            other-branch  別のブランチの印（detached HEAD では別のコミットの印も）か、ブランチの分からない古い形の印
#
# exit: 0 成功 / 1 印を書けない / 2 引数不正

set -uo pipefail

FLAG=".claude/.ui-verify-pending"

line() { sed -n "${1}p" "$FLAG" 2>/dev/null || true; }
# 名前は帯・verify の記録と同じ `rev-parse --abbrev-ref` で取る（`symbolic-ref --short` とは、remote の参照名と
# 重なるブランチで表記が違う）。まだコミットの無いブランチでは失敗するので、symbolic-ref で補う。
# rebase の途中は detached HEAD になるので、rebase しているブランチの名前を返す
current_branch() {
  local dir name
  if ! name="$(git rev-parse --abbrev-ref HEAD 2>/dev/null)"; then
    git symbolic-ref -q --short HEAD 2>/dev/null || true
    return 0
  fi
  if [ "$name" != HEAD ]; then echo "$name"; return; fi
  for dir in rebase-merge rebase-apply; do
    name="$(cat "$(git rev-parse --git-path "$dir/head-name")" 2>/dev/null)" || continue  # mutation-ok: 読めなければ name は空で、下の case に当たらず次の周へ進む
    case "$name" in
      refs/heads/*) git rev-parse --abbrev-ref "$name" 2>/dev/null || echo "${name#refs/heads/}"; return ;;
    esac
  done
  echo HEAD
}
current_head() { git rev-parse -q --verify HEAD 2>/dev/null || true; }
now() { date -u +%Y-%m-%dT%H:%M:%SZ; }

write() {
  mkdir -p .claude && printf '%s\n%s\n%s\n%s\n' "$1" "$(now)" "$(current_branch)" "$(current_head)" > "$FLAG"
}

mark_changed() {
  if [ -z "$(line 5)" ]; then now >> "$FLAG"; fi
}

state() {
  local status branch
  [ -f "$FLAG" ] || { echo none; return; }
  status="$(line 1)"
  branch="$(line 3)"
  # 古い形（3 行以下）はブランチが空で、git の外では今のブランチ（空）と一致してしまうので、行数で除く。
  # detached HEAD どうしは名前で区別できないので、head まで同じときだけ同じ場所とみなす
  if [ "$(wc -l < "$FLAG")" -lt 4 ] || [ "$branch" != "$(current_branch)" ] ||
    { [ "$branch" = HEAD ] && [ "$(line 4)" != "$(current_head)" ]; }; then
    echo other-branch
    return
  fi
  case "$status" in
    verified-local | verified-snap) echo "$status" ;;
    *) echo unverified ;;
  esac
}

case "${1:-}" in
  unverified | verified-local | verified-snap)
    write "$1" || exit 1
    ;;
  ui-changed)
    # bisect などの detached HEAD での編集で、元のブランチの印を消さない
    keep="$(state)"
    if [ "$keep" = other-branch ] && [ "$(current_branch)" = HEAD ]; then
      case "$(line 3)" in '' | HEAD) ;; *) keep=branch-mark ;; esac
    fi
    case "$keep:$(line 1)" in
      none:* | other-branch:*) write unverified || exit 1 ;;
      *:unverified) ;;
      *:verified-local | *:verified-snap) mark_changed || exit 1 ;;
      *) write unverified || exit 1 ;;
    esac
    ;;
  state)
    printf 'STATE=%s\nSINCE=%s\n' "$(state)" "$(line 2)"
    ;;
  *)
    echo "usage: ui-verify-flag.sh unverified|verified-local|verified-snap|ui-changed|state" >&2
    exit 2
    ;;
esac

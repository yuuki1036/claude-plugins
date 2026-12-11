#!/usr/bin/env bash
# launch-chrome-devtools.sh — 同梱 chrome-devtools MCP の起動ラッパ
#
# なぜラッパを噛ませるか:
#   GUI アプリ（Claude Desktop）の PATH には mise / nvm の shim が乗らず、素の
#   command: "npx" は ENOENT で落ちる（実測。node が mise 管理の機体で再現）。
#   npx の在り処を複数のバージョンマネージャ経路から探して exec する。
#   あわせて browser_connect（認証あり画面で実 Chrome のログイン状態を使う設定）を
#   引数に展開する。設計: .claude/designs/20260912-e2e-verify-comment-polish-pr-flow.md (A-5)
#   browser_connect=default では --isolated を付け、起動のたびに一時プロファイルを作る。既定の
#   プロファイル（~/.cache/chrome-devtools-mcp/chrome-profile）は同時に 1 ブラウザしか使えず、
#   セッション開始時に空いていても後から別のセッションに掴まれうるので、使用中かを見ずにいつも付ける
#   （2026-12-11 決定 / GitHub issue #684）。--isolated は --autoConnect と conflicts、userDataDir は
#   利用者の明示指定なので、どちらにも付けない
#   既存のブラウザ（別セッションがプロファイルを掴んでいる）の検知はここでしない。stdout は MCP の
#   通信路で、ブラウザは最初のツール呼び出しで起動する。検知と停止は ui-verify が
#   scripts/chrome-profile-lock.sh で行う（browser_connect の読み取りは scripts/lib/browser-connect.sh を共有する）

set -euo pipefail

# --- npx 解決 ---
# GUI app PATH では mise 本体すら引けないことがあるので、mise も既知 install 先まで探す。
resolve_mise() {
  if command -v mise >/dev/null 2>&1; then command -v mise; return 0; fi
  for c in "$HOME/.local/bin/mise" "/opt/homebrew/bin/mise" "/usr/local/bin/mise"; do
    [ -x "$c" ] && { printf '%s\n' "$c"; return 0; }
  done
  return 1
}

resolve_npx() {
  if command -v npx >/dev/null 2>&1; then command -v npx; return 0; fi
  local mise
  if mise=$(resolve_mise); then
    local p
    p="$("$mise" which npx 2>/dev/null)" && [ -n "$p" ] && { printf '%s\n' "$p"; return 0; }  # mutation-ok: 先頭 && の反転は代入成否と [ -n p ] が相関し net 不変（print ガードの && は mise 経路テストが押さえる）
  fi
  # nvm / volta の install 済み bin を直接探す（最初に見つかったものを使う。版は問わない）
  local d
  for d in "$HOME/.nvm/versions/node"/*/bin/npx "$HOME/.volta/bin/npx"; do
    [ -x "$d" ] && { printf '%s\n' "$d"; return 0; }
  done
  return 1
}

# --check: npx を解決できるかだけを見て exit（依存チェック用。MCP は起動しない）
if [ "${1:-}" = "--check" ]; then
  resolve_npx >/dev/null 2>&1 && exit 0 || exit 1
fi

NPX="$(resolve_npx)" || {
  echo "launch-chrome-devtools: npx が見つかりません（mise / nvm / volta いずれの経路でも解決できず）。Node.js を入れるか PATH を通してください。" >&2
  exit 1
}

# --- browser_connect 設定の読み取り（読む順と値の解釈は lib にある。chrome-profile-lock.sh と共有） ---
# shellcheck source=lib/browser-connect.sh
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/browser-connect.sh"
browser_connect_resolve

EXTRA_ARGS=()
case "$BROWSER_CONNECT_MODE" in
  autoConnect)
    # 実 Chrome のログイン状態を使う。Chrome 144+ 前提。
    # @latest がキャッシュの旧版（autoConnect 非対応）に解決すると黙殺されるので
    # 解決版を一度確認し、満たさなければ autoConnect を付けず、default と同じく --isolated に落とす。
    VER="$("$NPX" -y chrome-devtools-mcp@latest --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1 || true)"
    if [ -n "$VER" ] && [ "$(printf '%s\n1.7.0\n' "$VER" | sort -V | head -1)" = "1.7.0" ]; then
      EXTRA_ARGS+=(--autoConnect)
    else
      EXTRA_ARGS+=(--isolated)
      echo "launch-chrome-devtools: chrome-devtools-mcp が ${VER:-不明} で autoConnect（1.7.0+ 必須）に満たないため一時プロファイル（--isolated）で起動します。" >&2
    fi
    ;;
  userDataDir)
    EXTRA_ARGS+=("--userDataDir=${BROWSER_CONNECT_DIR}")
    ;;
  *)
    EXTRA_ARGS+=(--isolated)
    ;;
esac

# 空配列の "${EXTRA_ARGS[@]}" は set -u 下の bash 3.2（macOS /bin/bash）で unbound になる。
# 今はどの分岐も 1 つ以上足すが、引数を足さない分岐を増やしたときに落ちないよう ${arr[@]+...} のガードを残す。
exec "$NPX" -y chrome-devtools-mcp@latest ${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"}

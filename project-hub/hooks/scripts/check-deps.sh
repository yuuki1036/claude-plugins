#!/usr/bin/env bash
# check-deps.sh — SessionStart hook
# 外部依存の存在チェック。python3 が無いと状態ファイルの読み書きと注入が動かないので、そのときだけ知らせる。
# gh と Linear MCP は任意依存。取れなかったことは hub status が取得失敗として残す（gh は見張りの帯にも出る）ので黙る

source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh"
safe_hook_init "project-hub:check-deps"

errors=""

check_cli() {
  local name="$1" required="$2" desc="$3"
  if ! command -v "$name" >/dev/null 2>&1; then
    if [ "$required" = "true" ]; then
      errors="${errors}\n- [ERROR] ${desc}（${name}）がインストールされていません"
    fi
  fi
}

check_mcp() {
  # 任意依存。未設定でも警告しない（毎セッション鳴らさない）。_requirements との対応を保つためにだけ呼ぶ
  local name="$1" required="$2" desc="$3"
  return 0
}

check_plugin() {
  # 任意依存（living spec の鮮度 lint の委譲先）。未導入でも living spec は動くので警告しない
  local name="$1" required="$2" desc="$3"
  return 0
}

# --- チェック実行 ---
check_cli "python3" "true" "状態ファイルの読み書き・宛先の照合（scripts/hub.py）と注入 hook で使用"
check_cli "gh" "false" "GitHub の Issue・PR の取得（hub status。tracker が github のとき）と、待っている PR の見張り"
check_mcp "linear" "false" "Linear MCP サーバー（hub status。tracker が linear のとき）"
check_plugin "doc-freshness" "false" "living spec の鮮度 lint の委譲先"

# --- 結果出力 ---
if [ -n "$errors" ]; then
  echo "## 依存チェック (project-hub)"
  echo -e "$errors"
  echo ""
fi

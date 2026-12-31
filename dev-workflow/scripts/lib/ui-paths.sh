# shellcheck shell=bash
# 画面に影響するファイルの判定式（正本）。hooks/scripts/ui-change-reminder.sh（pending flag）・
# scripts/ui-impact.sh（動作確認を走らせるか）・scripts/verify-scope.sh（変更に要る確認の範囲。帯の色を決める）が source する。
# **他所へ複製しない**: 片方だけ直すと、flag は立つのに動作確認が skipped になる（またはその逆）。
# 照合は呼び出し側が `grep -iE` で行う（大文字小文字を区別しない。hook の従来の挙動）。

# 拡張子だけで画面のファイルと分かるもの。上の 3 つのスクリプトがどれも使う
UI_PATH_ERE='\.(tsx|jsx|vue|svelte|css|scss|sass|less|html|astro|mdx|module\.css|module\.scss)$'

# ui-impact.sh（--ext-only では足さない）と verify-scope.sh が足す式: 画面の層のディレクトリ配下の .ts / .js（React の
# hooks・store・route など。拡張子だけでは画面への影響が分からない / GitHub issue #306）。verify-scope.sh は、いちばん近い
# package.json が Web のものだけを数える。hook には使わない（画面に触れない編集でも reminder と commit 前の gate が
# 鳴りやすくなる）
UI_SCRIPT_ERE='(^|/)(components|pages|app|routes|views|layouts|hooks|composables|stores?)/(.*/)?[^/]+\.(ts|js|mts|mjs)$'

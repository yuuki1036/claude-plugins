# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.12] - 2026-12-28

### Changed

- `notebook-query-assistant` と `notebook-source-adder` をスキルの一覧から外し、トリガーを `/notebook-query` と `/notebook-add-source` の command の説明に移した。自然文での起動はこれまでどおり効く（GitHub issue #800）

## [0.2.11] - 2026-12-26

### Fixed

- `notebook-query-assistant` と `notebook-source-adder` を skill の名前で呼んだ後、呼び出し元の手順まで effort が `low` に変わる問題を修正した。frontmatter の `effort: low` は、呼んだ skill の手順が終わってもターンの終わりまで残る。外したので、呼んだ時点の値のまま動く（GitHub issue #631）

## [0.2.10] - 2026-10-19

### Fixed

- **`/notebook-add-source` と `/notebook-query` の本文に、対の SKILL.md（notebook-source-adder / notebook-query-assistant）を
  Read する 1 行を置いた**。command 名と skill 名が違うので、command を呼ぶと command 本文だけが返り、SKILL.md には届かない
  （GitHub issue #219 と同じ型）。読むために、command と skill の両方の allowed-tools に `Read` を足した。「引数がなければ
  対象ノートを確認」と SKILL.md の Step 2（一覧を取って 1 件ならそのまま、複数なら選ばせる）と食い違っていた説明も直した

## [0.2.9] - 2026-09-24

### Changed

- **`.mcp.json` の `alwaysLoad: true` を外した**。notebooklm-mcp の 39 ツールすべてのスキーマが、ツール検索の遅延ロードを経ずに
  毎セッション常駐していた（スキルが使うのは `notebook_list` / `notebook_query` / `source_add` の 3 つ）。セッション開始も
  このサーバーのツールを最大 5 秒待っていた。外すと他の MCP と同じく名前だけが載り、使うときに読み込まれる（初回の呼び出しに
  読み込みの 1 往復が入る）。スキルの「MCP 未起動」の判定は、関数一覧に無いだけで未導入と案内せず、先に `ToolSearch` で読み込む形にした

## [0.2.8] - 2026-08-28

### Fixed

- **doc と実装の乖離を掃引した**（GitHub issue #185）。旧 linear-workflow / indie-workflow の
  死んだ参照の張り替え、README が実装と食い違っていた記述（欠落していた表の行・設定キー・
  引数・エラー文言）の訂正が主な内容。挙動の変更は無い

## [0.2.7] - 2026-07-22

### Fixed
- **safe-hook.sh: `event_bus_publish` の payload 省略時デフォルトが壊れた JSON になるバグを修正**（`${2:-{\}}` が `{}` でなく文字列 `{\}` に展開され invalid JSON 行が書かれていた。正本 `.claude-plugin/lib/safe-hook.sh` の修正を全プラグインへ同期）

## [0.2.6] - 2026-07-16

### Changed

- `notebook-source-adder` skill の description の用途説明を 1 行に圧縮（常駐コンテキスト削減）。トリガーフレーズ・引数行は維持（eval pass^k=3 で非退行を確認）。

## [0.2.5] - 2026-07-02

### Fixed

- `hooks/scripts/check-deps.sh` の `check_mcp` が同梱 `.mcp.json` を検査対象に含めていたため `found` が常に true になり、MCP サーバー未導入でも ERROR が発火しない dead check だった問題を修正。設定ファイルの grep をやめ、同梱 `.mcp.json` の `command`（＝MCP サーバーバイナリ名 `notebooklm-mcp`）が PATH 上に実在するかを `command -v` で検査する実効チェックに変更（`_requirements` ↔ `check_mcp "notebooklm-mcp"` の形式同期は維持）
- `README.md` セットアップ手順の「プロジェクトルートにチェックアウトされた状態で」という誤記を修正（同梱 `.mcp.json` はプラグインインストールで有効になる）

### Changed

- `references/source-types.md` の `source_add` 呼び出し例を現行 notebooklm-mcp シグネチャに更新（`source_add(source_type=url|text|drive|file, url=/text=/document_id=/file_path=...)`）。旧位置引数例・「ローカルパス対応は実装次第」の記述を廃し、file/text/drive/複数 URL/`wait` を追記
- `commands/notebook-add-source.md` / `commands/notebook-query.md` に `argument-hint` を追加

## [0.2.4] - 2026-06-15

### Changed

- `hooks/lib/safe-hook.sh` を正本に同期（additionalContext 注入 helper `safe_hook_emit_context` 追加に伴う byte-identical 複製の更新）

## [0.2.3] - 2026-06-05

### Fixed
- `check-deps.sh` の `check_mcp` が user スコープ（`claude mcp add -s user` で `~/.claude.json` の `.mcpServers` に書かれる MCP）を検知できず、設定・接続済みでも「未設定」と誤検知していた問題を修正。既存の cfg ファイル（`~/.claude/mcp.json` / `.mcp.json` / 同梱 `.mcp.json`）の grep 近似チェックの前に、`jq` で `~/.claude.json` の `.mcpServers` を厳密に確認する処理を前置（grep ではなく `has($n)` を使うのは、`~/.claude.json` に会話ログ等が含まれ単純 grep だと無関係箇所に誤マッチするため）。dev-workflow / code-review / linear-workflow と共通の修正

## [0.2.2] - 2026-05-18

### Changed
- `hooks/lib/safe-hook.sh` を v2026-05-18+ に同期。`event_bus_publish` / `event_bus_tail` / `event_bus_clear` API を取得（正本由来、内部ライブラリ拡張）

## [0.2.1] - 2026-05-15

### Changed

- `hooks/hooks.json` を `args[]` exec 形式へ移行（CC 2.1.139+）
- `safe-hook.sh` に `safe_hook_emit_bell` / `safe_hook_emit_window_title` を追加（CC 2.1.141+ terminalSequence 対応）

## [0.2.0] - 2026-05-12

### Changed

- `.mcp.json` の notebooklm-mcp に `alwaysLoad: true` を追加（Claude Code v2.1.121 新機能）。SessionStart 時に MCP サーバーを即時ロードし、初回 tool 呼び出しのレイテンシを削減する。NotebookLM への問い合わせ・ソース追加が「最初の 1 回だけ遅い」体験を改善

## [0.1.1] - 2026-05-11

### Fixed

- skills / commands の MCP tool 参照を `mcp__notebooklm-mcp__*` から `mcp__plugin_notebooklm-workflow_notebooklm-mcp__*` に修正（プラグイン同梱 MCP の正式プレフィックス対応）
- SessionStart hook の依存チェックがプラグイン同梱の `${CLAUDE_PLUGIN_ROOT}/.mcp.json` を見ておらず false positive ERROR を出していた問題を修正

## [0.1.0] - 2026-05-10

### Added

- `notebook-add-source` コマンド: URL / YouTube / Google Drive / PDF を NotebookLM ノートに追加
- `notebook-query` コマンド: 既存ノートへの Q&A・要約取得（`--summarize` フラグ対応）
- `notebook-source-adder` スキル: 自然言語トリガーによるソース追加フロー
- `notebook-query-assistant` スキル: 自然言語トリガーによる Q&A・要約フロー
- SessionStart hook: `nlm` CLI と `notebooklm-mcp` MCP の依存チェック
- `.mcp.json`: `notebooklm-mcp`（[jacob-bd/notebooklm-mcp-cli](https://github.com/jacob-bd/notebooklm-mcp-cli) 製）を同梱配布

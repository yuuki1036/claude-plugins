# Claude Code プラグイン関連機能カタログ

CC Catch-Up スキルが Gap 分析で使用する、プラグイン開発に関連する Claude Code 機能の構造化リスト。
各機能には導入バージョン、適用可能性のシグナル、プラグインでの活用方法を記載する。

> **メンテナンス**: このカタログは harness-keeper の版上げで更新する（harness-keeper の source を持つ repo で直し、版を上げて配る）。
> キャッチアップの実行中には追記しない。見つけた新機能は Phase 5 のレポートに出すだけにする。インストール先のカタログに書いてもプラグインの更新で消えるうえ、ある repo だけの判断が配布物に入ってしまう。
>
> **カバー範囲**: v2.1.328（2026-11-21 時点）。v2.1.164〜v2.1.328 の分は、#488 で挙げた項目に絞って CHANGELOG の版の節で照合して足した（範囲の全機能を網羅してはいない）。

---

## 1. Hook System

### 1.1 Hook Events

| イベント | Since | フェーズ | 説明 | 適用シグナル |
|---------|-------|---------|------|------------|
| `PreToolUse` | 初期 | ツール実行前 | ツール呼び出しをブロック/修正 | 危険操作の防止が必要なプラグイン |
| `PostToolUse` | 初期 | ツール実行後 | 結果に基づくフィードバック注入 | 自動フォーマット、lint |
| `Stop` | 初期 | ターン終了時 | セッション終了時の処理 | 学習・レビュー系プラグイン |
| `SessionStart` | 初期 | セッション開始時（matcher が空か `compact` なら compaction の後も） | 依存チェック、ルール注入・compaction の後の再注入 | 外部依存があるプラグイン |
| `PostCompact` | v2.1.76 | compaction の後 | 要約のログ・外部状態の更新（stdout は context に入らないので再注入には使えない。再注入は SessionStart の `compact`） | compaction の要約を外に残したいプラグイン |
| `PreCompact` | v2.1.105 | コンパクション前 | コンパクションのブロック/前処理。exit code 2 または `{"decision":"block"}` でブロック | 重要コンテキスト保護が必要なプラグイン |
| `StopFailure` | v2.1.78 | APIエラー終了時 | エラーハンドリング | エラーリカバリが必要なワークフロー |
| `CwdChanged` | v2.1.83 | CWD変更時 | 環境切り替え | プロジェクトコンテキスト依存のプラグイン |
| `FileChanged` | v2.1.83 | ファイル変更時 | 監視ファイルの変更検知 | 設定ファイル/コンテキストファイル監視 |
| `InstructionsLoaded` | v2.1.69 | CLAUDE.md読み込み時 | 指示の拡張/変換 | 動的ルール生成 |
| `ConfigChange` | v2.1.50 | 設定変更時 | 設定検証 | 設定管理プラグイン |
| `WorktreeCreate` | v2.1.50 | ワークツリー作成時 | 環境セットアップ | ワークツリー使用プラグイン |
| `WorktreeRemove` | v2.1.50 | ワークツリー削除時 | クリーンアップ | ワークツリー使用プラグイン |
| `TaskCreated` | v2.1.84 | タスク作成時 | タスクのバリデーション/拡張 | タスク管理プラグイン |
| `TaskCompleted` | v2.1.84 | タスク完了時 | 完了時処理 | ワークフロー管理プラグイン |
| `Elicitation` | v2.1.76 | MCP エリシテーション要求時 | エリシテーション制御 | MCP 連携プラグイン |
| `ElicitationResult` | v2.1.76 | エリシテーション応答後 | 応答処理 | MCP 連携プラグイン |
| `TeammateIdle` | v2.1.84+ | チームメイトアイドル前 | タスク割り当て | マルチエージェント系 |
| `PermissionDenied` | v2.1.89 | auto mode denial 後 | リトライ制御 | auto mode 活用プラグイン |
| `SessionEnd` | v2.1.74+ | セッション終了時 | クリーンアップ処理 | セッション終了時の後処理が必要なプラグイン |
| `SubagentStart` | v2.0.43 | サブエージェント起動時 | 初期化処理 | エージェントチーム構成時 |
| `SubagentStop` | v1.0.41+ | サブエージェント停止時 | 完了時処理 | エージェント完了後のクリーンアップ |
| `PermissionRequest` | v2.0.45+ | 権限リクエスト時 | カスタム承認フロー | 承認フロー制御プラグイン |
| `UserPromptSubmit` | v2.1.69+ | ユーザープロンプト送信時 | プロンプト前処理、セッションタイトル設定 | セッション初期化、入力バリデーション |
| `DirectoryAdded` | v2.1.219 | `/add-dir` などで作業ディレクトリが加わった後 | 追加ディレクトリの初期化 | 作業ディレクトリ単位で状態を持つプラグイン |
| `PreModelSwitch` / `PostModelSwitch` | v2.1.251 | モデル切り替えの前 / 後 | 切り替えのブロック・確認・注記 | モデル世代でルーティングを変えるプラグイン |

### 1.2 Hook Handler Types

| タイプ | Since | 説明 | 適用シグナル |
|-------|-------|------|------------|
| `command` | 初期 | シェルコマンド実行 | 汎用（デフォルト） |
| `prompt` | 初期 | LLM に yes/no 判定させる | 複雑な条件判定が必要な場合 |
| `agent` | v2.1.50+ | ツールアクセス付きサブエージェント検証 | 高度な検証ロジック |
| `http` | v2.1.63 | URL に POST JSON → レスポンスで制御 | 外部サービス連携 |

### 1.3 Hook Fields

| フィールド | Since | 説明 | 適用シグナル |
|-----------|-------|------|------------|
| `if` | v2.1.85 | パーミッション構文での条件絞り込み | PreToolUse/PostToolUse でツール名フィルタ |
| `once` | v2.1.80+ | 最初に成功した後に hook を外す。スキルの frontmatter の hook でだけ効く（settings と agent の frontmatter では無視。m1 の transcript でも、プラグインの hooks.json の `once: true` 付きの hook が compaction の後に走っていた） | スキルの frontmatter の hook の初回のみ処理 |
| `async` | v2.1.76+ | バックグラウンド非同期実行 | ブロック不要な通知/ログ系 |
| `matcher` | v2.1.83 | FileChanged イベントのファイル名パターン | 特定ファイル監視 |
| `timeout` | 初期 | タイムアウト(ms) | 外部コマンド実行 |
| `model` | v2.1.92 | prompt タイプ hook の評価モデル指定 | hook 判定の精度調整 |
| `onFailure: "block"` | v2.1.295 | hook が起動できない・timeout・想定外の exit code のとき、通さずに止める（command / http。`mcp_tool` は v2.1.328） | 失敗時に素通しすると危ない block 系 hook。exit 0 と 2 以外の終了コードはすべて止めるので、`set -u` の未定義変数で exit 1 に落ちる hook も action を止める（付ける前に、hook が異常終了したときに止まる範囲を確かめる） |

### 1.4 Hook Capabilities

| 機能 | Since | 説明 | 適用シグナル |
|------|-------|------|------------|
| `updatedInput` | v2.1.85 | PreToolUse で入力パラメータを書き換え | 危険コマンドの安全化 |
| `CLAUDE_ENV_FILE` | v2.1.78+ | SessionStart/CwdChanged/FileChanged で環境変数を永続化 | セッション変数の保持 |
| `last_assistant_message` | v2.1.47 | Stop/SubagentStop で最終アシスタントレスポンス参照 | トランスクリプト解析不要の応答取得 |
| `permissionDecision: "defer"` | v2.1.89 | PreToolUse で判断を保留し `-p --resume` で再評価 | ヘッドレス CI/CD パイプライン |
| AskUserQuestion 自動回答 | v2.1.85 | PreToolUse で `updatedInput` + `permissionDecision: "allow"` | ヘッドレス環境での自動応答 |
| 大容量出力のディスク保存 | v2.1.89 | 50K 文字超の hook 出力はファイルに保存 | 大量データ返却フック |
| `sessionTitle` | v2.1.94 | UserPromptSubmit で `hookSpecificOutput.sessionTitle` を返すとセッション名を設定 | セッション自動命名 |
| `agent_id` / `agent_type` | v2.1.69 | hook 入力にエージェント識別情報を付与 | エージェント別の条件分岐 |
| `args[]` exec 形式 | v2.1.139 | `command: "bash", args: ["<path>"]` でシェル解釈を経ず直接 spawn。新規 hook は `command: "bash <path>"` より推奨 | 全 hook 定義（安全・高速） |
| `terminalSequence` helpers | v2.1.141 | `safe_hook_emit_bell` / `safe_hook_emit_window_title` で端末ベル・ウィンドウタイトルを JSON 出力で送る（plain text の `safe_hook_emit` とは混在不可） | 長時間処理の完了通知・警告アラート |
| `hookSpecificOutput.additionalContext` | v2.1.163 | Stop hook 等で stderr（ユーザー向け）と並行して Claude のコンテキストへ注入する | 警告を Claude に確実に届けたいフック |
| SessionStart の `source: "fork"` | v2.1.214 | fork で始まったセッションは `"resume"` ではなく `"fork"` を返す | resume と fork で注入内容を分けたい SessionStart hook |

---

## 2. Agent System

### 2.1 Agent Frontmatter Fields

| フィールド | Since | 説明 | 適用シグナル |
|-----------|-------|------|------------|
| `name` | 初期 | エージェント名 | 必須 |
| `description` | 初期 | 説明 | 必須 |
| `model` | 初期 | モデル指定 | タスク複雑度に応じた選択 |
| `effort` | v2.1.80 | エフォートレベル（`low`/`medium`/`high`/`xhigh`/`max`）。`xhigh` は v2.1.111 追加（Opus 4.7 以降で使用可） | タスク複雑度に応じた設定 |
| `tools` | 初期 | 使用可能ツール | 最小権限原則 |
| `disallowedTools` | v2.1.80+ | 拒否ツールリスト | ツールの明示的ブロック |
| `maxTurns` | v2.1.78+ | 最大ターン数 | 暴走防止 |
| `background` | v2.1.80+ | バックグラウンド実行 | 並列処理、ノンブロッキング |
| `isolation` | v2.1.50 | `"worktree"` で分離実行 | 破壊的操作の分離 |
| `memory` | v2.1.80+ | `user`/`project`/`local` メモリスコープ | 永続的な学習 |
| `mcpServers` | v2.1.80+ | エージェント固有 MCP サーバー | 特定 API 連携 |
| `skills` | v2.1.80+ | プリロードスキル | スキル依存エージェント |
| `initialPrompt` | v2.1.83 | `--agent` 起動時の自動送信プロンプト | スタンドアロンエージェント |
| `permissionMode` | v2.0.43 | エージェントの権限モード指定 | エージェントの自律度制御 |
| `hooks` | v2.1.0 | エージェント固有フック定義（Stop → SubagentStop 自動変換） | エージェント固有の後処理 |
| `experimental.cacheTtl` | v2.1.248 | agent ごとのプロンプトキャッシュ TTL（`"5m"` / `"1h"`）。subagent の TTL 設定が無いときに使われる | 繰り返し起動する agent のコスト調整 |
| `omitClaudeMd` | v2.1.271 | user / project / local の CLAUDE.md を読まずに動かす（managed policy は読む） | CLAUDE.md の規約が判断を歪める独立検証役 |
| `autoCompactWindow` | v2.1.296 | subagent をメインより早く auto-compact させる。v2.1.312 から `CLAUDE_CODE_AUTO_COMPACT_WINDOW` より下げる向きにも効く（上げはしない） | 長く走る探索 agent |

### 2.2 Agent の起動と effort

| 機能 | Since | 説明 | 適用シグナル |
|------|-------|------|------------|
| Agent tool の `effort` | v2.1.292 | spawn ごとに sub の effort を指定する | 実行時の effort に連動させたい層 |
| 別モデルの sub の effort | v2.1.317 | メインと別のモデルの sub / teammate は session の effort を継がず、そのモデルの保存値か既定値で動く | `model` を明示した agent は frontmatter に `effort` も書く |

---

## 3. Skill System

### 3.1 Skill Frontmatter Fields

| フィールド | Since | 説明 | 適用シグナル |
|-----------|-------|------|------------|
| `name` | v2.1.94 | スキル呼び出し名（ディレクトリ名の代わりに安定した名前を指定） | プラグインスキルの安定命名 |
| `description` | 初期 | 説明（トリガーフレーズ含む） | 必須 |
| `effort` | v2.1.80 | エフォートレベル（`low`/`medium`/`high`/`xhigh`/`max`）。`xhigh` は v2.1.111 追加（Opus 4.7 以降で使用可） | 単独で使い、深さを固定したいスキル。セッションの effort をターンの終わりまで上書きするので、途中で呼ばれるスキルには書かない。同名の command があれば command の側だけに、別名の command なら両方に書く（command から呼ぶと SKILL.md の側は効かない） |
| `allowed-tools` | 初期 | 使用可能ツール | 最小権限 |
| `paths` | v2.1.84 | glob パターンで自動アクティベーション | ファイルタイプ依存スキル |
| `context` | v2.1.80+ | `fork` でサブエージェント分離実行 | メインコンテキスト保護 |
| `agent` | v2.1.80+ | `context: fork` 時のエージェントタイプ | フォーク実行のカスタマイズ |
| `hooks` | v2.1.80+ | スキルスコープのフック | スキル実行中のみ有効なフック |
| `shell` | v2.1.84 | `bash` / `powershell` 指定 | クロスプラットフォーム |

### 3.2 Skill 制約

| 制約 | Since | 説明 | 適用シグナル |
|------|-------|------|------------|
| description 1,536 文字上限 | v2.1.105 | description の listing cap が 250→1,536 文字に拡大。超過時は起動時警告 | より詳細なトリガーフレーズ・使い分けガイドを記載可能 |
| `disableSkillShellExecution` | v2.1.91 | インラインシェル実行を無効化する設定 | セキュリティ要件の厳しい環境 |

### 3.3 Skill Variables

| 変数 | Since | 説明 | 適用シグナル |
|------|-------|------|------------|
| `${CLAUDE_PLUGIN_ROOT}` | 初期 | プラグインルートパス | パス参照（必須） |
| `${CLAUDE_SKILL_DIR}` | v2.1.69 | SKILL.md のディレクトリパス | references/ への相対パス |
| `${CLAUDE_PLUGIN_DATA}` | v2.1.78 | プラグイン永続データディレクトリ | 状態保存・キャッシュ |
| `${CLAUDE_SESSION_ID}` | v2.1.69+ | 現在のセッション ID | セッション追跡 |
| `$ARGUMENTS` / `$N` | v2.1.69+ | コマンド引数 | 引数付きコマンド |
| `${CLAUDE_EFFORT}` | v2.1.120 | SKILL.md / コマンド本文で実行時 effort（low/medium/high/xhigh/max）に展開。frontmatter の `effort:` があれば、上書き後の値になる。Read で読んだ SKILL.md では展開されないので、Bash の `printenv CLAUDE_EFFORT` で取る。effort に対応しないモデルでは空になるので、空のときの既定を決めておく | effort 別に処理を分岐させる適応スキル（例: low/medium → 速度優先、xhigh/max → 多重 agent） |

---

## 4. Command System

### 4.1 Command Frontmatter Fields

| フィールド | Since | 説明 | 適用シグナル |
|-----------|-------|------|------------|
| `description` | 初期 | コマンド説明 | 必須 |
| `allowed-tools` | 初期 | 使用可能ツール | 最小権限 |
| `argument-hint` | 初期 | 引数ヒント表示 | 引数付きコマンド |
| `shell` | v2.1.84 | シェル指定 | クロスプラットフォーム |
| `effort` | v2.1.84 | モデル effort レベルのオーバーライド（`xhigh` は v2.1.111 から Opus 4.7 以降で使用可能） | コマンド呼び出し時の思考深度制御 |
| `keep-coding-instructions` | v2.1.94 | 出力スタイルの制御 | コマンド出力のフォーマット指定 |

---

## 5. Plugin Manifest (plugin.json)

| フィールド | Since | 説明 | 適用シグナル |
|-----------|-------|------|------------|
| `name` | 初期 | プラグイン名 | 必須 |
| `version` | 初期 | セマンティックバージョン | 必須 |
| `description` | 初期 | プラグイン説明 | 必須 |
| `author` | 初期 | 作者情報 | 必須 |
| `agents` | v2.1.50+ | エージェント一覧 | agents/ ディレクトリ使用時 |
| `userConfig` | v2.1.69+ | ユーザー設定項目 | カスタマイズ可能なプラグイン |
| `channels` | v2.1.80+ | MCP メッセージチャンネル | リアルタイム通知 |
| `_requirements` | 慣習 | 依存情報（非公式） | 外部依存があるプラグイン |
| `bin/` | v2.1.91 | CLI ツール同梱ディレクトリ | Bash から直接呼び出せるツール配布 |
| `source: 'settings'` | v2.1.80 | settings.json 内インライン定義 | git 不要のプラグイン定義 |
| `git-subdir` | v2.1.84 | git リポジトリのサブディレクトリ指定 | モノレポ内プラグイン参照 |
| `monitors` | v2.1.105 | バックグラウンドモニター定義。セッション開始 or スキル invoke 時に自動起動 | 継続的なバックグラウンド監視が必要なプラグイン |
| `engines["claude-code"]` | v2.1.323 | 対応する CC の版の範囲。範囲外のクライアントは install / update / load しない（install と update は範囲に合う最新版を選ぶ） | 新しい CC の機能に依存するプラグイン。v2.1.323 より前のクライアントは無視するので、それより低い下限を書いても効かない。manifest をスキーマで検証している repo はスキーマにも足す |

### 5.1 userConfig

```json
{
  "userConfig": {
    "key_name": {
      "title": "表示タイトル",
      "description": "説明",
      "type": "string",
      "required": true,
      "sensitive": false,
      "default": "値"
    }
  }
}
```

- `title`: 必須。設定 UI に表示される名前
- `type`: 必須。`"string"` | `"number"` | `"boolean"` | `"directory"` | `"file"`
- `sensitive: true` でキーチェーン保存（API キー等）
- `${user_config.KEY}` でスキル/コマンド内から参照

---

## 6. MCP Integration

| 機能 | Since | 説明 | 適用シグナル |
|------|-------|------|------------|
| エリシテーション | v2.1.76 | MCP サーバーがインタラクティブ UI を要求 | MCP 連携プラグイン |
| エージェント固有 MCP | v2.1.80+ | エージェントフロントマターで MCP 定義 | エージェント専用の外部連携 |
| ツール説明 2KB 上限 | v2.1.84 | MCP ツール説明のサイズ制限 | MCP ツール提供プラグイン |
| サーバー重複排除 | v2.1.84 | ローカル/リモート設定の自動重複排除 | MCP 設定管理 |
| `CLAUDE_CODE_MCP_SERVER_NAME` | v2.1.85 | MCP サーバー名の環境変数 | MCP スクリプト内参照 |
| Tool result persistence | v2.1.91 | `_meta["anthropic/maxResultSizeChars"]` で最大 500K 保持 | 大規模 MCP 結果のトランケート防止 |

---

## 7. Runtime & CLI

| 機能 | Since | 説明 | 適用シグナル |
|------|-------|------|------------|
| `/reload-plugins` | v2.1.69 | セッション中プラグイン再読み込み（v2.1.98 でスキル追加も即時反映） | 開発時ホットリロード |
| `--worktree` (`-w`) | v2.1.49 | ワークツリー分離実行 | CI/並列実行 |
| `--bare` | v2.1.81 | 軽量モード | スクリプト用 |
| `claude agents` | v2.1.50 | エージェント一覧 CLI | エージェント管理 |
| Cron (`CronCreate` 等) | v2.1.71 | スケジュールタスク | 定期実行 |
| LSP サーバー (.lsp.json) | v2.1.80+ | 言語サーバー提供 | コード補完・診断プラグイン |
| `settings.json` 同梱 | v2.1.50 | プラグインに設定ファイルを同梱 | エージェント設定の配布 |
| `plugin_errors` in stream-json | v2.1.111 | `--output-format stream-json` の init event に依存未解決プラグインの情報を含む | CI/CD 診断、ヘッドレス実行時のデバッグ |
| Built-in slash via Skill tool | v2.1.108 | `/init`, `/review`, `/security-review` をモデルが Skill tool 経由で起動可能 | 組込コマンドとの名前重複時は独自価値を明示 |
| subagent stall fail | v2.1.113 | サブエージェントが 10 分ストールすると無応答ではなく明示的エラーで失敗 | 長時間実行エージェントの安全性自動強化 |
| plugin install range-conflict | v2.1.113 | 既存プラグインと依存バージョンが衝突すると `range-conflict` 報告 | プラグイン依存宣言の精度向上 |
| `claude plugin validate --json` | v2.1.259 | 検証結果を機械可読の JSON で出す | 検証結果をスクリプトで判定する品質ゲート |
| `--plugin-dir` に複数プラグインのフォルダ | v2.1.265 | 子フォルダのうち manifest を持つものを全部読む。実行中の追加・削除も拾う | marketplace repo 全体の手元読み込み |
| `claude plugin eval` | v2.1.269 | プラグインの eval スイートを回し、採点つきの結果（JSON + HTML）を出す | 出力品質の回帰を測りたいプラグイン |
| `/doctor prompt-audit` | v2.1.283 | CLAUDE.md・skills・agents・commands から古いモデル向けの書き方を洗い出す（`/checkup prompt-audit` も同じ） | Phase P（剪定）の下調べ。headless で動くかは未確認 |

---

## 8. 環境変数

| 変数 | Since | 説明 | 適用シグナル |
|------|-------|------|------------|
| `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB` | v2.1.78+ | サブプロセスから認証情報除去 | セキュリティ考慮 |
| `CLAUDE_STREAM_IDLE_TIMEOUT_MS` | v2.1.80+ | ストリーミングタイムアウト | 長時間処理 |
| `CLAUDE_CODE_DISABLE_CRON` | v2.1.71+ | スケジュール無効化 | Cron 制御 |
| `CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS` | v2.1.78 | 組み込みコミット/PR 指示を除去 | dev-workflow 等との競合防止 |
| `ENABLE_PROMPT_CACHING_1H` | v2.1.108 | API key / Bedrock / Vertex / Foundry で 1 時間プロンプトキャッシュを有効化 | 長時間セッションのコスト最適化 |
| `FORCE_PROMPT_CACHING_5M` | v2.1.108 | プロンプトキャッシュを 5 分 TTL に固定 | 短時間セッションのキャッシュ制御 |
| `OTEL_LOG_RAW_API_BODIES` | v2.1.111 | OpenTelemetry に API リクエスト/レスポンスの raw body を出力 | プラグインの API 呼び出しデバッグ |
| `CLAUDE_CODE_USE_POWERSHELL_TOOL` | v2.1.111 | Linux/macOS で PowerShell tool を有効化（`pwsh` 必須） | クロスプラットフォーム Bash 代替 |
| `CLAUDE_CODE_SUBAGENT_MODEL` | v2.1.251 で意味が変化 | 全 sub の上書きではなく、`model` を明示していない sub の既定値になった（agent 定義の `model:` と spawn ごとの指定が優先） | ロール別ルーティングを持つプラグイン |
| `CLAUDE_CODE_SUBAGENT_MODEL_FORCE` | v2.1.257 | `CLAUDE_CODE_SUBAGENT_MODEL`（無ければメインモデル）を全 sub に強制し、agent 定義と spawn の指定を無視する | ロール別ルーティングを潰すので既定では使わない |
| `CLAUDE_CODE_SUBAGENT_EFFORT` | v2.1.316 | effort を指定していない sub の effort を決める（session の effort を継ぐ代わり） | sub の effort を一律に揃えたい運用 |


# 個人開発プロジェクト管理ルール

このプロジェクトは issue-workflow で Issue を管理している。データディレクトリは backend により `.claude/indie/`（local）または `.claude/linear/`（linear）で、以下 `{DATA_DIR}` と表記する。以下のルールに従うこと。

セッションを始めたら `/start` で作業コンテキストを読み込む。各 skill の使いどころは skill の一覧の description にある。

## ブランチ命名規則

- `{type}/{PROJECT-N}-{description}` 形式を使う
- 例: `feat/MYAPP-3-add-auth`, `fix/BLOG-2-typo`

## Issue ファイル管理

- Issue ファイル: `{DATA_DIR}/{project}/issues/{PROJECT-N}.md`
- プロジェクト概要: `{DATA_DIR}/{project}/project.md`（linear backend では `{DATA_DIR}/{project}/projects/` 配下）
- 作業の進捗は Issue ファイルのチェックリストに反映する
- `last_active` を作業のたびに更新する
- 隔離された worktree のセッションでは、メインのチェックアウトの `{DATA_DIR}` への Edit / Write が Claude Code に止められることがある。止められたら Bash で書くなどの回り込みをせず、書けなかった項目を報告に「DATA_DIR に未反映」として並べる（反映は worktree の外のセッションで行う。採番・Issue や follow-up ファイルの新規作成は止められた時点で終える。正本は各スキルの Phase 0 の 2）
- セッション終了前に `/issue-maintain` で Issue ファイルを更新する

## Linear MCP 連携（backend=linear のみ）

- **Linear API は読み取り専用**: `get_issue`, `list_issues`, `get_project` 等の読み取りのみ使用する。`save_issue` 等の書き込み API は、ユーザーが「Linear の Issue を更新して」等と明示的に指示した場合のみ使用する
- 「Issue 更新」「Issue 整理」はローカルの Issue ファイル（`{DATA_DIR}/*/issues/*.md`）の更新を意味する。Linear API の更新ではない
- `/linear-maintain` で Linear → ローカルの一方向同期を実行する（プロジェクト doc、Issue ステータスの取得・更新）
- Linear 側のステータス変更は Linear UI で行う

## スコープ管理

- Issue の `scope_size` で宣言したサイズを守る（上限は `python3 {PLUGIN_ROOT}/scripts/scope-size.py limits` が正本。超えたら hook が警告する）
- タスクが増えてきたら分割を検討する
- 「スコープ外」セクションに除外理由を明記する

## Agent Team の活用

- 調査・実装・テストなど**独立した作業**は並列エージェントに分割してよい（起動に確認は不要）
- ただし**同時起動は 1 タスクあたり 4 体まで**。超える場合は段に分ける（委譲はコンテキスト再構築のコストを伴う。体数上限は暴走ガード）
- 数回のツール呼び出しで済む小さな作業は委譲せず直接実行する（委譲のオーバーヘッドが本体を上回る）

## Follow-up タスクの検知

作業中に以下のシグナルを検知した場合、follow-up タスクとして記録することを提案する:

**検知パターン:**
- 「これは別タスクで」「後でやる」「スコープ外だけど気になる」
- 「今は触らないけど」「技術的負債として残す」「TODO: 後で直す」
- ユーザーが作業を意図的に中断・保留する発言
- コードの TODO コメントを書いた・発見した
- Issue の「スコープ外」セクションに項目を追加した

提案には検知した内容の要約（タイトル）と推定 type を添え、`/follow-up new` で記録できると伝える。

**重要:** 提案は1回のみ行う。ユーザーが断った場合は再提案しない。
作業の流れを止めないことを優先する。

## Knowledge の活用

- セッション開始時・コンパクション後に knowledge インデックスが自動注入される（大きい index は一部だけ。省いた分は `/knowledge` で引く）
- 実装方針の検討時や問題解決時に、関連する knowledge を Read して活用する

## 日程・ペースの計算

期日・残り営業日・週ごとのベロシティは暗算せず、`python3 {PLUGIN_ROOT}/scripts/business-days.py` の `count` / `add` / `weeks` で数える。日本の祝日・振替休日・国民の休日に対応する（引数はスクリプト冒頭の docstring）。

- 起点・終点を含めるか（今日を 1 日と数えるか）は `--exclude-start` / `--exclude-end` で明示して決める
- 基準日は実行した日（`today`）にする。計画を作った日のまま据え置かない
- 週ごとのペースを比べるときは `weeks` で営業日数を揃えてから比べる（連休の週を通常週として扱わない）

## 文章の推敲（writing-polish 必須）

issue 作業中に生成・更新する**全ての自然言語テキスト**は、確定（ファイル書き込み・ユーザー提示・コミット）の前に writing-polish を通すこと。対象は Issue / knowledge / follow-up / retrospective といった `{DATA_DIR}/` 配下の管理ファイルだけでなく、**コードコメント・README・設計ドキュメント等あらゆる散文を含む**（gitignore 対象かどうかは問わない）。

- `writing-polish` プラグインが有効なら**必須**。無効か未導入のときだけ skip（プラグイン独立性のため）。
- 呼び出しは `Skill` tool で `writing-polish:writing-polish` を `--embed` 付きで実行し、文書種別に応じて `--tone`（issue/pr/commit/rfc/review）を選ぶ。
- 構造（コード構文・見出し階層・テンプレート・frontmatter）を壊す推敲結果は破棄し元案を使う。

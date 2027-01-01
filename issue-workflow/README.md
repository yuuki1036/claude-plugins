# issue-workflow

Issue 管理ワークフロープラグイン。旧 linear-workflow / indie-workflow の統合後継で、backend（local / linear）をデータディレクトリから自動判定して単一のスキル群で両方を扱う。

## backend の考え方

| backend | データディレクトリ | 用途 |
|---------|-------------------|------|
| local | `.claude/indie/{slug}/` | ローカル完結の Issue 管理（外部サービス不要） |
| linear | `.claude/linear/{slug}/` | Linear 連携の Issue 管理（Linear MCP と同期） |

- 全スキルは起動時にデータディレクトリの存在で backend を自動判定する（設定ファイルなし）
- 判定条件は「dir が存在し、かつプロジェクト slug サブディレクトリを 1 つ以上持つ」。両方有効な場合はエラー停止して片寄せを案内する
- ディレクトリ名（`indie` / `linear`)は旧プラグインのデータをそのまま引き継ぐ（移行コストゼロ）

## スキル

| スキル | 説明 |
|--------|------|
| init | プロジェクト初期セットアップ（backend 選択 + ディレクトリ作成） |
| start | セッション開始。引数の Issue ID を優先し、無ければブランチ名から判定（main ならダッシュボード）。新規か続きかを別の worktree・ブランチまで見て判定し、未着手なら進め方を Issue と会話から決める（決めきれなければ確認）。一覧から Issue を選んだ回も、ID を渡した回と同じに進める |
| issue-create | Issue 作成 + ブランチ作成（未コミットの変更か、既定ブランチに無いコミットがあれば worktree に分けてセッションごと移るのを推奨）。`--create-only` なら Issue ファイルを `status: backlog` で書き込んで終え、ブランチ作成以降に進まない（最後に `起票だけで終えた:` か `起票せずに終えた:` の 1 行を出す） |
| issue-design | Issue 本文を 9 セクションテンプレと設計判断ルールで設計・リライト |
| issue-maintain | Issue ファイルのセッション内容反映・品質整理・knowledge 切り出し |
| follow-up | Follow-up タスクの作成・一覧・Issue 昇格 |
| knowledge | 蓄積された知見の検索・参照 |
| knowledge-lint | knowledge グラフの健全性チェック |
| doc-sync | 仕様書・規約・ADR とコードコメント・実装・決めたことの整合を確かめ、文書への未反映を一覧にし、文書とコメントの側を承認なしで直す（軽量フロー・feature-dev・git-commit-helper のコミット前と completed 前にも回る） |
| maintain | 全プロジェクトの棚卸し（放置 Issue・frozen・負債・クリーンアップ） |
| discover | AI が多観点スキャンで課題を発見して issue を自動起票。`/discover` を入力したときだけ起動する |
| retrospective | 振り返り・見積もり精度分析 |
| dashboard | Linear プロジェクトのダッシュボード表示（linear backend 専用）。`/dashboard` を入力したときだけ起動する |
| linear-maintain | Linear MCP と同期してローカル管理ファイルを最新化（linear backend 専用） |

## agents

スキルから起動される内包 agent（単体では起動しない）。

| agent | 役割 |
|--------|------|
| code-context | Issue が言及するソースの現状と Git ブランチの作業状態を収集 |
| doc-resolver | Issue の参照リンクを辿って関連ドキュメントを読み込む |
| discover-verifier | discover の起票候補を、発見者の推論を渡さず独立にコードから検証する |
| linear-sync | Linear API から最新情報を取得しローカル Issue との差分を検出（linear backend 専用） |

## hooks

| イベント | スクリプト | 動作 |
|---|---|---|
| SessionStart（compaction の後の `source: compact` も） | `inject-rules.sh` | backend を判定し、プロジェクト管理ルール・knowledge インデックス・**7 日以上更新の無い in-progress Issue** を注入する（backend 衝突時は解消手順のみ。subagent の compaction で stdin に `agent_id` があるときは何も出さない / GitHub issue #486）。全体は 9,500 字に収め、規約は全文、knowledge インデックスは残りに入る分だけ出す（省いた分は件数と `/knowledge` の案内。python3 で字数を数えられなければインデックスは出さず案内だけ） |
| UserPromptSubmit（once） | `set-session-title.sh` | feature ブランチ名から Issue ID を拾い、セッション名を `<ID>: <title>` にする |
| PostToolUse | `check-scope-size.sh` | Issue 編集時にチェックリスト数が `scope_size` 上限を超えたら警告 |
| FileChanged | `on-issue-change.sh` / `on-knowledge-change.sh` | 外部変更を通知し、status が completed に遷移したら `issue:completed` を publish |
| SessionStart | `check-deps.sh` | 依存（Linear MCP 等）の充足を確認 |

## mod: 作業中の Issue を帯に出す

mods が有効な端末・Desktop（Claude Code 2.1.287 以降）では、作業中の Issue をプロンプトの上に 1 行で出す。例: `feature-dev · MYAPP-3 帯を出す · in-progress · feature · タスク 2/5 · feat/band`

- 先頭は作業モード（session-context の `work_mode`。feature-dev / 軽量フロー）。自分で進める回と、書いていない回は出さない。feature-dev は起動のたびに `work_mode` を書き、session-context が無ければ `issue_id` の無い形で作る。そのときは「作業モード · ブランチ」だけを出す

- どの Issue かは `/start` が書く `.claude/session-context.md` で決まる。そのブランチが今のブランチと違えば（別の作業に移った）出さない。Issue が完了済みの回と、作業のある場所へ移らずに案内だけした回は、`/start` は書かない
- タスクの数は `## 進捗`（無ければ `## 完了条件`）のチェックリスト。scope_size の上限（`scripts/scope-size.py` と同じ値。一致はテストが検証する）を超えたら警告も出す
- 読み直すのは、プロンプトを送ったとき・Issue / session-context を Edit / Write したとき・`git checkout` / `git switch` と feature-dev の `session-context.sh` の後。読むだけで何も書かない
- 「隠す」で消え、別の Issue に移るとまた出る。実装: `hooks/issue-band.tsx`
- worktree の中では、worktree に無い Issue ファイルをメインのチェックアウトから読む（Issue ファイルを gitignore している repo 向け）

## worktree での作業

start / issue-create / follow-up の promote がブランチを切るとき、今のチェックアウトに未コミットの変更があるか、既定ブランチに無いコミットが今のブランチにあれば、worktree に分けるのを推奨する（手順の正本: `references/branch-setup.md`）。今のチェックアウトで切るときも、そのコミットがあれば既定ブランチを起点にする。データ dir を git で追跡している repo では、Issue ファイルと採番の `counter.txt` を新しいブランチへ持っていく。前の作業の上に積みたいときは、そう伝える。

- `.claude/worktrees/<Issue ID>` に既定ブランチから作り、未追跡の `.env*` を写し、lockfile に合わせて依存を入れる（`scripts/branch-setup.sh`）
- 作った直後にセッションの作業ディレクトリを worktree へ移す（CLI は `EnterWorktree`）。diff ペイン・hook・CLAUDE.md が worktree 側の値になる
- worktree にデータ dir（`.claude/indie` / `.claude/linear`）が無ければ、スキルの Phase 0 と hook はメインのチェックアウトのものを使う。隔離された worktree のセッションでは、そこへの書き込みが Claude Code に止められることがある。そのときは回り込まず、書けなかった項目を報告の「DATA_DIR に未反映」に並べて進む（採番・起票は止められた時点で終える）。反映は worktree の外のセッションで行う
- issue-maintain が worktree の中で Issue を完了にしたら、`.claude/` の git 未追跡のファイルをメインのチェックアウトへ写す（`scripts/sync-claude-to-main.py`。内容が違えば新しい側を残し、`.jsonl` は足りない行だけを足す）。メイン側への書き込みを止められた回（隔離された worktree のセッション）は写さず、報告に「写していない」と出す
- start は、その Issue のブランチを別の worktree で checkout 済みなら、新しく作らずにそこへ移って続ける（`scripts/branch-setup.sh existing`。Claude アプリが作る detached HEAD の worktree は `.claude/session-context.md` で結び付けるが、別のセッションが使っていることがあるので移らずに案内だけする。作業がそこにしか無ければ、ここでブランチを作って新しく始めない。ディレクトリを消した worktree の登録が git に残っていてそのブランチへ移れないときは、登録の消し方（`git worktree prune`。locked なら unlock も、detached HEAD ならコミットを残す手順も）を案内して止まる）。引数で「新規タスク」と書いても、その Issue の作業（既定ブランチに無いコミットか未コミットの変更）が見つかれば、着手の選択を出さず続きとして扱う（「軽量フローで」のように進め方を指定した回は、その進め方で続ける）。新規か続きかの判定と根拠は報告の先頭に 1 行で出る

## 軽量フローの読み合わせの設定

軽量フローは、コミットの前の読み合わせで、読み順ガイドを表示するかを聞く。リポジトリの `.claude/review-guide.json` に答えを書くと、この質問を省ける。

```json
{ "show_guide": false }
```

`false` なら表示せず、`true` なら表示して進む。どちらでも読み合わせの工程は変わらない。設定が無い回と読めない回（JSON の誤り・真偽値でない値など）は聞く。利用者がその会話で指示した回は、設定より指示を優先する。worktree に値が無ければ、メインのチェックアウトのファイルを読む。リポジトリに値が無ければ、マシンの設定 `~/.config/yuuki1036-claude-plugins/defaults.json` の `show_guide` に従う（[リポジトリ直下の README](../README.md#マシンごとの既定値)。GitHub issue #853）。feature-dev の Phase 7 と、dev-workflow の git-commit-helper がコミットの前に提案する読み合わせも、同じファイルを読む（GitHub issue #820）。

## 軽量フローの push の前の見直し

self-review で直した修正を見直さないまま push しようとして code-review の hook に止められた回は、見直すかを利用者に聞かずに決め、結果と理由を 1 行で伝える。コードの分岐・入出力か、Claude が従う手順書の動きを変えた修正は見直してから push し、テスト・コメント・説明の文書・言い回しだけならそのまま push する。規約（CLAUDE.md など）の規則を変えた修正と、テストを弱めた修正も見直す。見直しは 1 回までで、レビューを通していない行は PR を作る前の報告に残る（GitHub issue #824）。

## 主な機能

- 放置 Issue 検知・スコープ管理（`scope_size` の上限と判定は `scripts/scope-size.py`。超過はリアルタイム警告）
- 技術的負債トラッキングと定期棚卸し
- knowledge の蓄積（source / concept / rejected の 3 種 + wikilink）と健全性 lint。rejected（却下記録）は「対応しない」と決めた提案を理由付きで永続化し、discover の再提案を機械的に抑止する
- AI 主導の課題発見（discover。起票前に外部オラクル + 独立検証 agent で誤検知を抑制）
- 振り返り（retrospective。完了実績・見積もり精度・反復テーマの concept 化提案）
- issue 作業の全散文成果物に writing-polish 推敲を必須連携（未インストール時は skip）
- maintain 系が完了 Issue を片付ける前に、git の追跡下かを確かめる（`scripts/issue-files.py`。HEAD に版があるファイルは削除し、それ以外（DATA_DIR を gitignore している repo のファイルや、add しただけのファイル）は削除せず `{DATA_DIR}/{slug}/archive/` へ移す。書き換えの前にも、git から戻せない内容（追跡外・未コミットの変更）は archive/ に控えを残す。「git から復元できる」と報告するのは削除したファイルだけ）
- 日本の祝日込みの営業日計算（`scripts/business-days.py`。営業日数 / N 営業日後 / 休日の列挙 / 週ごとの営業日数。2020〜2099 年）。期日・ペースを暗算せずこれで数えるよう、注入ルールが指示する

## 旧プラグインからの移行

旧 linear-workflow / indie-workflow は 2026-08-17 にリポジトリから削除した。まだ旧プラグインが入っているマシンでは:

1. 旧プラグインを uninstall する（`claude plugin uninstall linear-workflow@<marketplace>`）
2. issue-workflow を install する（新旧の同時 install は禁止。hook の二重発火とトリガー衝突が起きる）
3. データディレクトリはそのまま使える（rename 不要）

# claude-plugins INDEX

Claude Code プラグインのマーケットプレイスリポジトリ。各プラグインは独立して動作する（プラグイン間依存なし）。

- 最終更新: 2026-10-21
- プラグイン数: 18
- マニフェスト: `.claude-plugin/marketplace.json`（各 `plugin.json` から派生・SSoT 検証あり）

> 詳細な運用規約・設計判断は [CLAUDE.md](CLAUDE.md) と `.claude/rules/` を参照。本ファイルは各プラグインのコンポーネント構成の早見表。

## プラグイン一覧

| プラグイン | version | cmd | skill | agent | hooks | mcp | 概要 |
|-----------|---------|----:|------:|-------|-------|-----|------|
| [adr-keeper](#adr-keeper) | 0.4.5 | 1 | 1 | - | PreToolUse, SessionStart | - | 設計判断 (ADR) を append-only 蓄積 |
| [bdd-spec](#bdd-spec) | 0.4.5 | 3 | 3 | - | - | - | BDD spec 駆動の scaffold + 5 観点評価 + テストへの変換 |
| [harness-keeper](#harness-keeper) | 3.0.0 | 2 | 4 | - | - | - | CC 設定管理・CLAUDE.md 監査・eval 回帰 |
| [code-review](#code-review) | 2.202.1 | 6 | 6 | - | SessionStart, Stop, PreToolUse | - | 組み込みの /code-review を中核にしたコードレビュー |
| [design-doc](#design-doc) | 0.7.7 | 2 | 2 | 1 | - | - | 技術設計書を実装に入らず作成・永続化 + 4視点レビュー |
| [dev-workflow](#dev-workflow) | 1.61.1 | 4 | 7 | - | Pre/PostToolUse, SessionStart | ✓ | Git コミット・PR・UI 確認・バグ診断・worktree |
| [doc-freshness](#doc-freshness) | 0.6.0 | 1 | 1 | - | PostToolUse, SessionStart | - | frontmatter による doc 鮮度機械強制 |
| [failure-journal](#failure-journal) | 0.15.0 | 2 | 2 | - | SessionStart, SubagentStart | - | 再発失敗の fingerprint 集計・retro 還流 |
| [feature-dev](#feature-dev) | 2.36.5 | 1 | 1 | 2 | SessionStart | - | 8 phase 機能開発ワークフロー |
| [guardrail-protect](#guardrail-protect) | 0.12.10 | - | - | - | PreToolUse, PostToolUse, Stop | - | 設定骨抜き・--no-verify・実在しない見出し参照・隔離なしの hook 実行・公開先への業務情報送信・zsh で壊れる書き方・gh run list --commit への短縮 SHA・知らない間のブランチ切り替え後の git 書き込みを機械ブロック + gh の読み取りで本文が欠ける書き方・transcript の grep 集計・設定と違う言語の応答を知らせる |
| [issue-workflow](#issue-workflow) | 1.26.3 | 14 | 14 | 4 | 4 events | - | Issue 管理（linear/indie 統合後継・backend 自動判定） |
| [living-spec-workflow](#living-spec-workflow) | 0.7.5 | 2 | 2 | - | - | - | **deprecated → project-hub** |
| [notebooklm-workflow](#notebooklm-workflow) | 0.2.12 | 2 | 2 | - | SessionStart | ✓ | NotebookLM 連携（ソース追加・Q&A） |
| [plugin-feedback](#plugin-feedback) | 1.5.0 | 1 | 1 | - | SessionStart | - | プラグイン改善要望を GitHub Issue 化 |
| [plugin-manager](#plugin-manager) | 1.11.14 | 1 | - | - | SessionStart, PostToolUse, UserPromptSubmit | - | プラグイン一括更新・deprecated 自動移行・後発追加通知・動いているセッションへの更新通知 |
| [project-hub](#project-hub) | 0.32.2 | 4 | 5 | - | SessionStart, UserPromptSubmit | - | PJ の決定（living spec）と、複数の sub を 1 つの hub で束ねる段取り |
| [spec-advisor](#spec-advisor) | 0.2.1 | 1 | 1 | - | - | - | 開発タスクから設計・計画系 spec をルーティング提案 |
| [writing-polish](#writing-polish) | 0.13.2 | 2 | 2 | 1 | SessionStart | - | 文章を語句レベルで推敲・添削 + 計画書・報告書の組み立てレビュー |

旧 `indie-workflow` / `linear-workflow` は `issue-workflow` に統合され、2026-08-17 にリポジトリから削除した（移行の経緯: `docs/issue-workflow-migration.md`）。

---

## 各プラグイン詳細

### adr-keeper
設計判断 (ADR) を append-only で蓄積。YYYYMMDDhhmmss 秒精度命名 + 適用方法 (Enforcement) セクション必須。new 時は記録価値 3 条件ゲート（覆すコスト大 × 文脈なしで不可解 × 実在のトレードオフ。欠けたら 1 回だけ確認、supersede 経由は除外）。supersede 時は新規作成 + 旧 ADR 4フィールド更新（status/phase/superseded-by/last-validated）を機械化。append_only frontmatter で doc-freshness の stale 判定を免除。
- **commands**: `adr`
- **skills**: `adr`
- **hooks**: PreToolUse（adr-write-guard: `.claude/adr/` への新規作成で id・ファイル名・現在時刻・必須見出しを検査し、外れたら止める）, SessionStart（check-deps）

### bdd-spec
BDD spec 駆動の scaffold + 評価。create で user story dir + epic.md（Why/What 散文）+ spec.md（Feature/Scenario/Examples + 同値分割表 + 状態遷移表（stateful のみ・任意））を生成、evaluate で構文/粒度/網羅性（同値分割表⇔Scenario 双方向トレース）/トレーサビリティ/遷移カバレッジ（状態遷移表⇔Scenario、stateful のみ dormant）の 5 観点を severity×confidence で静的レビュー、to-test で埋めた spec から Vitest のテスト（Scenario → describe・Examples の行と同値分割表の代表値・境界値 → ケース）と照合表を起こす。
- **commands**: `bdd-spec-create`, `bdd-spec-evaluate`, `bdd-spec-to-test`
- **skills**: `create-spec`, `evaluate-spec`, `spec-to-test`

### harness-keeper
Claude Code 自体の設定管理・改善ツール。CLAUDE.md 監査改善、CC アップデート追従、eval 回帰テスト、新コンポーネント追加前の退路確保判断。
- **commands**: `catch-up`, `revise-claude-md`
- **skills**: `cc-catch-up`, `claude-md-improver`, `component-addition-advisor`, `eval-runner`

### code-review
組み込みの `/code-review`（effort high）を中核にしたコードレビュー。PR レビュー（GitHub issue #712）とセルフレビュー（#691）のどちらも、subagent が組み込みを 1 回呼んで指摘を JSON で返し、オーケストレーターが confidence × severity の 2 軸に写して報告マトリクスでフィルタする。Issue などの仕様に照らす spec-compliance、コードとコメントの食い違いと書いた値の読み戻しを見る comment-accuracy、CLAUDE.md が指す規約の文書に照らす claude-md-compliance の reviewer は、条件を満たした回に 1 体ずつ起動する。PR レビューは組み込みに届かない PR の会話（既指摘・同意・PR 本文の意図とスコープ）を組み込みの指摘に照らしてタグを付け、締めで精査・解説・返答のドラフトを出す（投稿は利用者）。explorer・観点別 reviewer・反証・冷や読み skeptic・meta-reviewer はどちらでも起動しない。所要時間とトークンは区間ごとに計測し、組み込みの起動と件数の受け渡しを transcript と突き合わせる。self-review は agent 起動前に**プロジェクトが宣言した機械層**（`.claude/review-oracles.sh` があるときだけ実行。`red` は続行可否を確認し、`timeout` / `error` は緑と区別して欠測扱い）を通す（原則 8 / ADR-20260817170000）。self-review は `--embed` で他プラグインから委譲可能。self-review のみコメント推敲（追加・変更コメントを「読み手に必要な情報のみか / 冗長表現が無いか」で推敲し before→after を別枠出力。diff の md の散文も writing-polish（dormant）に通す Markdown 推敲 agent を組み込みを包む agent と同じメッセージで相乗りさせ、同じく別枠に出して Step 7 で Edit 適用。severity マトリクスと好みクランプをバイパスする独立経路）。self-review の Step 7 で入れた修正を `--since` で見直さないまま push しようとすると、PreToolUse hook が 1 回だけ止める（同じ作業ツリーの再 push は通す）。
review-triage は PR に既に付いたレビューコメント（bot / 人間）を受け取る側で、指摘ごとにコードで妥当性を確かめて帰属（this-diff / pre-existing / cross-cutting）と対応（fix now / follow-up / 返信のみ / 要確認）に仕分け、reply-tone-guide に沿った返信の下書きを出す（投稿・修正・起票はしない）。続けて、レビューが見逃した指摘の原因を会話の記録から 7 つの区分で答え、仕組みの抜けを起票案にする（`--missed` ならこれだけを行う。回・差分・起動した係・開いた行は `scripts/review-miss.sh` が答え、残りを読み取り専用の agent 1 体が読む。起票は plugin-feedback に任せる）。
review-guide は PR（または `--base` のローカル diff）を人間が理解するための読み順ガイドを出す skill。triage-signals の分類 + リスク信号で候補を並べ、精読に値するものだけを選ぶ（件数では切らず、数合わせでも埋めない。表示するのは 3 件が目安で `--top N` で変えられ、残りは「ほかに難しい所」に並べる。5 件を超えたら分割の検討を出す。テストは実装の精読に畳む）。diff の hunk から組んだ呼び出し関係を「入口 → ロジック → 永続化 → テスト」のスレッド順に並べ、各精読ファイルに 何をした / 難点 / 見る行 / レビュー観点 を付ける。主張 vs diff 突合・テスト対応表・人間の判断が効く箇所（既存コメント + 同一セッションの review 閾値割れ）も出す。severity は付けず、出力はセッション内のみ（投稿・commit なし。base モードでは読み順と比較先を git dir に 1 件だけ記録する）。`--walkthrough` はコミット前の読み合わせで、self-review の後に精読をすべて確かめ、直せるものを直してから、表示する分を解説する（聞く問いがある精読は必ず表示する。止まるのは判断を聞くときと最後だけで、「1 件ずつ」と頼んだ回は 1 件ごと。editor を開かずに読めるよう関連ファイルとコードの引用を入れ、レビュー観点の問いには自分でコードを読んで答える。手元の実行と公開の文書で分かることは確かめてから答え、それでも決まらず直し方も変わらない問いは、締めに件数だけを書く。何で確かめたか（走らせたコマンドか読解のみか）を精読ごとに書き、「判断が要る」には「このまま」を必ず入れ、難点の言い換えだけの問いは答えの対象から外す）。直し方が 1 つに決まり diff の範囲で閉じる修正だけをその場で Edit で入れ（作業ツリーが diff の対象そのもののときだけ。それ以外は 1 問ずつ聞く）、以後の精読はその修正と利用者の要望を折り込む。本命を直したときは確かめ方と副作用を添える。1 精読 1 問の上限で聞けなかった問いは締めに持ち越し、締めでも 1 問ずつ聞く。締めで精読の外の気になる点を挙げ、`self-review 以降の変更: あり / なし / 不明` と `次の一手:` の 2 行を出す（呼び出し元が self-review をもう一度回すかの判断に使う。`あり` でも、変更をすべて挙げられ・解説で確かめ・実行時の挙動を変えないなら、次の一手を self-review ではなく決定的な検証（関連テスト・typecheck・lint）にする。review-guide 自身は self-review も commit も起動しない）。`--hide-guide` はガイドと解説を表示せずに読み合わせと同じ工程（精読の選抜・レビュー観点への答え・その場での修正・締めの判定）を 1 ターンで通し、精読ごとの結果と入れた修正の詳細を締めの前置きに出す（feature-dev の Phase 7 と issue-workflow の軽量フローは読み合わせを必須にし、選べるのは表示するかだけ。リポジトリの `.claude/review-guide.json` に答えがあれば聞かない）。mod `/guide-diff`（CC 2.1.287+ の mods）が base モードの読み順の記録を読み、分岐点からの diff を読み順どおりに 1 ファイルずつペインに送る（ペインを描けない場所ではテキストで一覧を返す）。mod はもう 1 つ、review / self-review のトークン消費をイベントからその場で数え、publish が transcript 由来の値と並べて `tokens_live` に載せる。review / self-review の間はプロンプトの上の帯に進み具合（段階・agent の完了数・経過分）を出し、self-review と review-guide を今の変更に対して済ませたか（記録した tree と作業ツリーの比較）も帯に出す。`/review-retro [引数]` は振り返り集計をモデルを呼ばずに出す。metrics-update は計測結果の更新を固定の手順で回す skill。`scripts/metrics-update.sh` が見た範囲・前回の記録からの差分・世代 × effort × size_tier × delta / full の比較表・前回の記録以降の層（前回以前の回との中央値の比較）・層どうしの食い違い（effort を上げた層で下がる指標）・self-review と review の組み込みの `/code-review` を CC の版ごとに分けた集計と、前回の記録以降に初めて現れた版・`orchestration-measurement.md ## 15` の更新条件・計測ストアで落とした語彙を出す。skill はコメントする issue・起票・ベースラインの取り直しを決める（比較表から立てた改善の仮説は確かめずに「未検証」として報告に並べる（検証 agent は起動しない）。コメントと起票は承認の後に投稿する）。
- **commands**: `review`, `self-review`, `comment-polish`, `review-triage`, `review-guide`, `metrics-update`
- **skills**: `review`, `self-review`, `comment-polish`, `review-triage`, `review-guide`, `metrics-update`
- **hooks**: SessionStart, Stop, PreToolUse
- **publishes**: `review:completed`（Event Bus）

### design-doc
技術設計書 (design doc) を実装に入らず作成・永続化。grill で前提確定 → 代替案トレードオフ比較 → 採用案を `.claude/designs/<YYYYMMDD>-<slug>.md` に保存。実装ブリッジ必須化 + supersede 機械化で死に文書化を防ぐ。doc-freshness と frontmatter 互換。export 非対話 API で他プラグインから doc 化可能。design-review で minimal/clean/pragmatic/risk 4 視点の静的レビュー（effort 別に agent 数をトリアージ、evidence-first）。
- **commands**: `design-doc`, `design-review`
- **skills**: `design-doc`, `design-review`
- **agents**: `design-reviewer`
- **soft 連携**: bdd-spec（WHAT 入力）/ adr-keeper（[→ADR候補] 切り出し）/ writing-polish（散文推敲）が dormant

### dev-workflow
Git 操作・PR 作成・UI 動作確認・バグ診断・git worktree 並列環境セットアップ。原子性重視コミット、Linear Issue 連携 PR、chrome-devtools MCP による UI 自動化、feedback loop 駆動の 6 Phase バグ診断（diagnose）、PostToolUse 自動 lint チェーン（opt-in）。
- **commands**: `commit`, `diagnose`, `pr`, `ui-verify`
- **skills**: `diagnose`, `git-commit-helper`, `pr-creator`, `ui-verify`, `worktree-setup`, `worktree-teardown`, `worktree-gc`
- **mod**: `/worktree-gc-pane`（worktree-gc の scan → 承認 → reap をモデルを呼ばずにペインで行う。mods が有効な端末・Desktop）/ 動作確認と PR の状態をプロンプトの上に色の付いた信号で出し、code-review のレビュー・ガイドの信号と 1 本につなぐ
- **hooks**: PreToolUse, PostToolUse, SessionStart
- **mcp**: chrome-devtools（同梱）
- **publishes**: `commit:created`（Event Bus）

### doc-freshness
ドキュメント鮮度の機械強制。last-validated / phase frontmatter による stale 検出、行数ガード、internal link 検証、新規 doc grace period。手動走査（skill）に加え、PostToolUse hook で frontmatter 必須の project doc（既定は .claude/designs・.claude/adr・.claude/living-specs）への frontmatter 欠落を非ブロッキング検知、SessionStart hook（opt-in）で stale を一括通知。
- **commands**: `doc-freshness-check`
- **skills**: `doc-freshness`
- **hooks**: PostToolUse（frontmatter-guard）, SessionStart（stale-check, opt-in）

### failure-journal
再発する失敗を JSON Lines に append し、30 日 × 3 回閾値超のパターンを retro で抽出して AGENTS.md/hook/skill へ還流。SessionStart hook が自己申告ルールを注入し、Claude が自己訂正した瞬間に candidates.jsonl へ候補を 1 行 append → retro が承認レビューで journal に昇格（verdict 書き戻しで却下候補の再浮上を防止）。retro は auto memory の feedback（人が直した内容）も規約・事後条件・hook への昇格候補として並べ、見せたものは台帳 `memory-reviews.jsonl`（本文は残さず digest だけ）で次回から外す（`scripts/memory-feedback.sh`）。候補が無い期間は transcript サルベージにフォールバック（実測値と測定条件は `skills/retro/references/transcript-salvage.md`）。閾値の分子は **最後の還流日以降の発生**（`remediations.jsonl`）で、対策を打った後も窓を抜けるまで鳴り続けて同じ手を再提案するのを防ぐ（分母・除外件数は併記／集計は `scripts/retro-aggregate.sh`）。umbrella tag の分割は `splits.jsonl` に宣言し、log-failure Phase 2 が `scripts/tag-split-lookup.sh` で照会してサブ tag へ寄せる（doc の表に書くだけでは起票側に降りない／retro は宣言後も umbrella へ起票され続ける tag を報告する）。
- **commands**: `log-failure`, `retro`
- **skills**: `log-failure`, `retro`
- **hooks**: SessionStart（自己申告ルールの注入。compaction の後も入れ直す）, SubagentStart（事実主張の規約を subagent に注入）
- **publishes**: `failure:logged`（Event Bus）

### feature-dev
コードベース理解・アーキテクチャ設計・runtime smoke test・品質レビューを 8 phase で進める機能開発ワークフロー。Phase 1.3 で bdd-spec から spec.md 生成、Phase 1.4 で bdd-spec:evaluate-spec に品質ゲート委譲（dormant）、Phase 2 の explorer の結果は作業ファイルに書いて Phase 4 の architect にパスで渡し（`scripts/exploration-file.sh`）、Phase 4.5 で採用設計を design-doc に export（dormant）、Phase 4.8 で worktree 分離（明示要求時のみ・worktree-setup 連携）、Phase 6 は code-review:self-review に `--embed` 委譲、Phase 6.7 で code-review:comment-polish にコメント精査を委譲（`--embed` が落とす B 系統の埋め戻し）。
- **commands**: `feature-dev`
- **skills**: `feature-dev`（command と同名の hop ペア。本体は SKILL.md 側）
- **agents**: `code-explorer`, `code-architect`
- **hooks**: SessionStart
- **publishes**: `feature:implemented`（Event Bus）
- **依存**: code-review（Phase 6、未インストール時 fail-fast）

### guardrail-protect
`git commit` の hook 迂回（`--no-verify`/`-n`・git 省略形・`-c core.hooksPath` 上書き・変数間接・`sh -c` スクリプト内）を常時ブロック + lint/hook/static check 設定ファイルの骨抜き編集を opt-in でブロック + `gh` の外向き書き込み（issue / PR の create・comment・edit・close・review）で **ファイルは実在するのに見出しが無い参照**を常時ブロック。パスの実在は検証しない（過去 issue 188 件 + コメント 213 件の実測で真の検出 0 件・偽陽性 41 件だったため）。実 md 297 件・実在見出し 3401 件の回帰テストで偽陽性 0 を毎回検証する。測定の一次記録は `docs/session-reports/2026-08-28-gh-ref-guard-measurement.md`。公開リポジトリ・gist への書き込み（gh の書き込み系・`gh api`・`git push`・GitHub MCP・`run_in_terminal`）で辞書の語とこのマシンのホスト名を常時ブロックする public-leak-guard（宛先は owner ではなく visibility で判定し、private と確定した宛先だけ素通し。本文は heredoc・`--body-file`・コマンド置換・標準入力まで解析し、解決できなければ止める fail-closed。汎用パターン・添付・非公開リポジトリからの書き込みは確認扱い。公開リポジトリ用の git pre-push も同梱）。Bash tool のシェルが zsh のときに bash 前提で壊れる書き方（`$VAR:c` の修飾子・`path` / `status` への代入・語頭の `=`（Claude Code 2.1.328 より前だけ）・オプション値の引用なしグロブ・`PIPESTATUS` の参照）を止める zsh-trap-guard（`PIPESTATUS` を除く 4 規則は過去の Bash 呼び出し 22,307 回で計 410 回当たり、目視の誤検出 0。echo のエスケープと、整形だけのコマンドで終わるパイプの直後の `$?` は警告のみ）。gh の読み取りで結果が黙って欠ける書き方を知らせる gh-read-guard（`gh run list --commit` への短縮 SHA は 0 件を返すので止め、`--json` なしの `gh issue|pr view --comments` は非 TTY で本文が出ないので注意だけ出す。Bash 呼び出し 27,575 回で前者 22 回・後者 81 回）。transcript を grep で数えて system prompt のツール定義・スキル一覧に当たる集計を知らせる transcript-count-guard（止めない。jq で tool_use に絞るよう出す。Bash 呼び出し 59,907 件で 18 件・偽陽性 0）。共有チェックアウトで別セッションがブランチを切り替えた後の git 書き込み（merge / commit / push / rebase / reset 等）を止める branch-drift-guard（照合元はセッションごとに記録した直前のブランチ。自分の checkout は止めない）。ターンの最終応答の地の文が settings の `language`（日本語）と違えば Stop で書き直しを促す reply-language-check（英単語が一定の数以上あり、引用とリンクのほかに日本語がほとんど無ければ当たる。日本語の行が 1 つでもある応答と、注入で再開したターンでは黙る）。config 自己保護・fail-loud（jq/perl/python3 不在時に無言で無効化しない）付き。
- **hooks**: PreToolUse, PostToolUse, Stop

### issue-workflow
Issue 管理ワークフロー（旧 linear-workflow / indie-workflow の統合後継）。backend（local: `.claude/indie/` / linear: `.claude/linear/`）をデータディレクトリの存在で自動判定し、単一のスキル群で両方を扱う。旧 indie 専用機能（discover / retrospective / scope_size）は両 backend に開放。knowledge に却下記録（`kind: rejected`）を持ち、人間が見送った提案の再提案を discover が概念類似照合で抑止する。
- **commands / skills**（同名ペア 14）: `init`, `start`, `issue-create`, `issue-design`, `issue-maintain`, `follow-up`, `knowledge`, `knowledge-lint`, `maintain`, `discover`, `retrospective`, `doc-sync`（文書・コメント・実装の整合。文書とコメントの側は承認なしで直す。軽量フロー・feature-dev・git-commit-helper のコミット前と completed 前に回る）, `dashboard`（linear 専用）, `linear-maintain`（linear 専用）
- **agents**: `code-context`, `doc-resolver`, `discover-verifier`, `linear-sync`（linear 専用）
- **mod**: 作業中の Issue（作業モード・ID・タイトル・状態・タスクの進み・ブランチ）をプロンプトの上の帯に出す（mods が有効な端末・Desktop）
- **hooks**: SessionStart, UserPromptSubmit, FileChanged, PostToolUse
- **publishes**: `issue:completed`（Event Bus）
- **subscribes**: `issue:completed`（retrospective）
- **移行**: 旧 2 プラグインとの同一マシン併存は禁止（uninstall → install を連続実行）

### living-spec-workflow
**deprecated → project-hub**（ADR-20261026090521。`/update-all` が自動で移行する。全マシンの移行後に削除）。以下は移行前の内容。
Issue 化前の設計収束ドキュメント (living spec) を `.claude/living-specs/` にフラット配置で運用。OQ 台帳と Decision log を両方 append-only の表として持ち、情報の move を設計から除いて消失を構造的に防ぐ。確度ラベル（確定 / 方向性(仮) / 未定）と since 日付でセクション粒度の収束を追跡。
- **commands / skills**（同名ペア 2）: `living-spec`（サブコマンド: `init` / `oq` / `oq list` / `decision` / `spec` / `status`）, `living-spec-maintain`（整合・鮮度の 8 段検証。`--spec` / `--all`）
- **references**: `living-spec/format-spec.md`（対象ファイル特定・表スキーマ・確度ラベル・採番規約・パース正規表現の正本）, `living-spec/template.md`, `living-spec-maintain/check-rules.md`（段 1-8 の判定内容・severity・修正方針の正本）
- **dormant 連携**: `doc-freshness` 0.4.0+（ファイル単位の鮮度 lint を委譲。未導入時は縮退 warning を出して動作）
- **設計の核心**: 採番は HTML コメント除去後の数値 max+1。`decision` が双方向参照（OQ の `関連 D#` ↔ Decision の `関連 OQ`）を 1 コマンドで書き、直後に Read で検証して片方向ならその場で直す。maintain は段 1-7 の機械判定を先頭に置き段 8 の LLM 判断は通過分にだけ当てる（effort 分岐）

### notebooklm-workflow
NotebookLM 連携。URL/PDF/YouTube/Drive のソース追加と既存ノートへの Q&A・要約を自然言語で操作。
- **commands**: `notebook-add-source`, `notebook-query`
- **skills**: `notebook-source-adder`, `notebook-query-assistant`
- **hooks**: SessionStart
- **mcp**: jacob-bd/notebooklm-mcp-cli（.mcp.json 同梱）

### plugin-feedback
プラグインへの改善要望・バグ報告を GitHub Issue として作成。コマンドと自然言語の両方で起動。別のプラグインが作った「レビューの見逃し」の起票案も受け取る。
- **commands**: `feedback`
- **skills**: `feedback-issue`
- **hooks**: SessionStart

### plugin-manager
インストール済みプラグインの一括更新と、マーケットプレイスの後発追加プラグイン取りこぼし通知。mods が有効な環境では `/update-all` を mod がモデルを呼ばずにその場で実行する（無効なら従来どおりモデルが手順を実行する）。長く動くセッションには、読んだ skill より新しい版が入ったら SKILL.md の読み直しを促す。
- **commands**: `update-all`
- **hooks**: SessionStart（check-missing-plugins / stale-skill）, PostToolUse（stale-skill: Read・Skill で読んだ版を記録）, UserPromptSubmit（stale-skill: 新しい版が入っていれば読み直しを促す。compaction の後は SessionStart の stale-skill が出し直す）

### project-hub
PJ の決定（living spec: repo の `.claude/living-specs/<slug>.md`。旧 living-spec-workflow を吸収 / ADR-20261026090521）と段取り（hub）を持つ。hub は 1 つのセッションを PJ の hub にして、複数の sub（作業セッション）で進める PJ の状態（sub・PR・Issue・確かめた事実）を `~/.claude/project-hub/<PJ>/` のファイルで持つ。hub は指示出しと進め方・仕様の相談役で実装せず、`start` で sub を起動する（Desktop）。sub の report は inbox にファイルで置き SendMessage は通知だけ。hub → sub の連絡は送る直前に ListAgents で宛先を引き直し、1 件に決まらなければ送らない。`approval.mode: auto`（既定）では、lead の確認が要る事柄を含まない連絡（質問への出典つきの答え・段取り・lead の言葉の伝達）を承認なしに送る。brief が渡す事実は出典つきで hub が確かめた facts だけから引く。
- **commands**: `hub`, `report`, `living-spec`, `living-spec-maintain`
- **skills**: `hub`（init / repo / status / start / brief / relay / fact / todo / close-sub / mode / tracker-write / issue-dir / sidebar-group / living-spec / takeover / close / reopen）, `report`, `living-spec`（init / oq / decision / spec / status。旧 living-spec-workflow）, `living-spec-maintain`（9 段検証）, `hub-living-spec`（living spec と hub を 1 セッションで併用する決まり）
- **dormant 連携**: `doc-freshness` 0.4.0+（living spec のファイル単位の鮮度 lint を委譲）
- **hooks**: SessionStart（check-deps / inject-state: hub のセッションには state.md を、PJ の repo にいる未登録の作業セッションには紐付けの案内を注入。compaction の後も入れ直す）, UserPromptSubmit（notify-pending: hub のセッションに未取り込みの report があるときだけ取り込みを促す）
- **mod**: hub-watch（hub のセッションで待っている PR を 5 分おきに見て、マージ・マージなしのクローズ・CI の失敗で会話を起こす。知らせには照合番号を付け、送る前に残した記録と照らせる。途中経過だけの知らせはターンを始めずに消す。帯に最後に見た時刻を出す）

### spec-advisor
開発タスクの内容から、実装着手前に書くべき設計・計画系成果物（WHAT=bdd-spec / HOW=design-doc / WHY=adr-keeper / Issue粒度=issue-design / 実装一気通貫=feature-dev）を判断して提案。判定の SSoT を `routing-rubric.md` に一元化。over-suggestion guard を先頭に置くファネルで bugfix/typo/設定変更には黙り、確信度が高い時だけ 1 文根拠で提案・迷う時のみ AskUserQuestion。dormant 判定で未導入プラグインは提案肢から除外、全て未導入なら沈黙。
- **commands**: `spec-advise`
- **skills**: `spec-advise`
- **dormant 連携**: bdd-spec / design-doc / adr-keeper / feature-dev / issue-design（issue-workflow）— すべて optional

### writing-polish
文章を語句レベルで推敲・添削する汎用スキル。最小差分 diff → 採否フロー。校正ルールは textlint（preset-ja-technical-writing/japanese/ai-writing/ai-words-ja/JTF-style）と Vale 由来のカテゴリを tone-guide 正本に内蔵、日英両対応。over-correction 抑制を中核原則に。
経営層向けの計画書・報告書の組み立て（節・表の行・文量・章どうしの論理・節ごとの粒度）を前例と突き合わせて見直す `structure-review` も持つ（読み手役 agent の独立レビュー・指摘ごとに 1 件ずつ採否）。
- **commands**: `writing-polish` / `structure-review`
- **skills**: `writing-polish` / `structure-review`
- **agents**: `reader-reviewer`（opus・Read のみ・CLAUDE.md を読まない読み手役。structure-review が起動する）
- **hooks**: SessionStart（check-deps: textlint 本体 + 同梱 textlintrc のルール解決可否）
- **soft 連携**: pr-creator / git-commit-helper / issue-design が `--embed` で dormant 委譲

---

## 共通基盤

| 要素 | 配置 | 役割 |
|------|------|------|
| marketplace マニフェスト | `.claude-plugin/marketplace.json` | plugin.json から派生（SSoT 検証） |
| hook 共通ラッパー（正本） | `.claude-plugin/lib/safe-hook.sh` | 各プラグインへ byte-identical 複製 |
| spec ルーティング 3 軸コア（正本） | `.claude-plugin/lib/routing-axes.md` | ROUTING-AXES 区間を spec-advisor routing-rubric / issue-workflow issue-create に複製（dedent 比較で同期検証） |
| 文書の所在検出（正本） | `.claude-plugin/lib/doc_locate.py` | code-review / issue-workflow の `scripts/lib/` へ byte-identical 複製（spec-compliance の照合元と doc-sync が使う） |
| 読み順ガイドの表示設定の読み取り（正本） | `.claude-plugin/lib/guide-display.py` | dev-workflow / feature-dev / issue-workflow の `scripts/` へ byte-identical 複製（読み合わせでガイドを表示するかを決める） |
| 文書整合の検出規則（正本） | `.claude-plugin/lib/doc-sync-rule.md` | DOC-SYNC 区間を code-review の spec-compliance / issue-workflow の doc-sync に複製（dedent 比較で同期検証） |
| レビューの見逃しの台帳 | `.claude-plugin/review-misses.json` | 見逃しを受けて足した決まりとテスト。消えると `validate_plugin_quality.py` が止める |
| JSON Schema | `.claude-plugin/schema/` | plugin.json / marketplace.json / hooks.json |
| SSoT 検証 | `.claude-plugin/scripts/validate-ssot.sh`, `validate_ssot.py` | バージョン・description・_requirements 同期 |
| 機械層（検査の並びの正本） | `.claude-plugin/scripts/machine-layer.sh` | exit 0 緑 / 1 検出 / 2 判定不能。Stop hook と self-review 前段が呼ぶ |
| 自動品質チェック | `.claude-plugin/scripts/auto-quality-check.sh` | Stop hook で非ブロッキング通知（機械層に委譲。いつ走らせるかと hook 向け出力だけを持つ） |
| 回帰テストの起動口 | `.claude-plugin/scripts/run-tests.py` | 新しいセッションで実行し、終了後に残ったプロセスを検出・回収する（CI / 引数なしの機械層が呼ぶ） |
| 検証スクリプトの回帰テスト | `.claude-plugin/scripts/tests/` | `python3 .claude-plugin/scripts/run-tests.py`（stdlib。依存は jsonschema / pyyaml だけ。期待値を実装から独立に構築する） |
| pre-commit | `.githooks/pre-commit` | バージョンバンプ・CHANGELOG・plugin eval の鮮度・SSoT 同期・プラグイン品質 (errors)（回帰テストは CI が回す） |
| eval 回帰テスト | `evals/`（runner.py / cases / reports） | トリガーフレーズ → スキル起動を pass^k=3 で検証 |

### Event Bus（`.claude/events.jsonl`）

`safe-hook.sh` の `event_bus_publish` / `event_bus_tail` で Pub/Sub。命名は `<domain>:<verb-past>`。

| イベント | publisher | 主な subscriber |
|---|---|---|
| `issue:completed` | issue-workflow | issue-workflow:retrospective |
| `feature:implemented` | feature-dev | -（fire-and-forget） |
| `commit:created` | dev-workflow | issue-workflow:issue-maintain |
| `review:completed` | code-review | issue-workflow:issue-maintain |
| `failure:logged` | failure-journal | issue-workflow:retrospective |

### Shared State（frontmatter で producer/consumer 明示）

| type | 配置 | producer |
|---|---|---|
| `session` | `.claude/session-context.md` | issue-workflow |
| `follow-up` | `{DATA_DIR}/{slug}/follow-ups/*.md` | issue-workflow |
| `knowledge` | `{DATA_DIR}/{slug}/knowledge/**/*.md` | issue-workflow |

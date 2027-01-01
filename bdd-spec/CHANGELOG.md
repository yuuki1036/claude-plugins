# Changelog

形式は [Keep a Changelog](https://keepachangelog.com/ja/1.0.0/) に基づく。

## [0.4.5] - 2027-01-02

### Removed

- `.claude/bdd-spec.json` の `language` の説明を消した。値を使う手順が無く、書いても何も変わらなかった。設定ファイルに残っていても動きは変わらない（GitHub issue #870）

## [0.4.4] - 2026-12-25

### Changed

- `evaluate-spec` は、effort によらず全 5 観点を評価する。以前は `medium` の回に粒度など、意味の判断が要る項目を飛ばしていた。`xhigh` 以上だけの追加の評価は廃止した（GitHub issue #631）

### Fixed

- `evaluate-spec` を skill の名前で呼んだ後、呼び出し元の手順まで effort が `medium` に変わる問題を修正した。frontmatter の `effort` を外した（GitHub issue #631）

## [0.4.3] - 2026-12-25

### Fixed

- `create-spec` を skill の名前で呼んだ後、呼び出し元の手順まで effort が `medium` に変わる問題を修正した。frontmatter の `effort: medium` は、呼んだ skill の手順が終わってもターンの終わりまで残る。外したので、呼んでも effort は変わらず、呼んだ時点の値のまま動く（GitHub issue #631）

## [0.4.2] - 2026-12-24

### Fixed

- create-spec が別のスキルの手順の途中（feature-dev の Phase 1.3 など）から呼ばれた回に、完了報告の後も同じターンのまま呼び出し元の次の手順へ進むことを書いた（GitHub issue #715）。引数がそろうと何も聞かずに完了報告まで進むので、そこで止まると spec.md のパスを受け取る手順から後ろが実行されない。単独で起動した回は、これまでどおり報告で終える

## [0.4.1] - 2026-12-20

### Fixed

- 実行時に読む SKILL.md・references が、このプラグインの開発 repo にしか無い CLAUDE.md の節を出典として名前で引いていた。別の repo では引いた先が無いので、出典の名前を消した（GitHub issue #726）。

## [0.4.0] - 2026-12-08

### Added

- **`spec-to-test` スキルと `/bdd-spec-to-test` コマンドを追加**（GitHub issue #89）。埋めた spec.md から Vitest のテストを起こす。
  Scenario を番号付きの `describe` に、Scenario Outline の Examples を 1 行 1 ケースに、同値分割表の代表値と境界値をケースの値に写す（low / medium は spec の値をラベルに入れた `it.todo`、high 以上はテストデータと `it.each`）。
  境界は両側を spec の値で直書きし、実装の定数を import しない。Examples と同値分割表の全行に id を振り、移し先と件数の照合表と、
  誤った実装でも通りうるデータ（恒等元・期待が一律・片側の境界など）を出す。テストの層の割り当て・条件の文を入力に翻訳すること・
  片側しか無い境界は人の判断が要る部分として、effort が low / medium なら `it.todo` で残して一覧にし、high 以上なら実装を読んで本体まで書く。
  対象は Vitest だけで（React Testing Library による画面のテストは範囲外）、テストは実行しない。規則は、spec からテストへ手で変換した 2 件（使い捨ての検証スクリプトと、それを移した Vitest のテスト）から一般化した。
  - blocker: evaluate-spec（静的レビュー）・create-spec（scaffold）の拡張では、出力（テストのファイル）・allowed-tools（Write）・トリガーが合わない。
    新プラグインにする理由も無い（入口は spec で、Playwright の E2E と Next.js 固有の層は spec からの変換と切り離せる）
  - fallback: このスキルが無い環境では、`skills/spec-to-test/references/conversion-rules.md` の M1〜M6 を手で通し、evaluate-spec の網羅性の観点で照合する

## [0.3.7] - 2026-10-19

### Fixed

- **`/bdd-spec-create` と `/bdd-spec-evaluate` の本文に、対の SKILL.md（create-spec / evaluate-spec）を Read する 1 行を置いた**。
  command 名と skill 名が違うので、command を呼ぶと command 本文だけが返り、SKILL.md には届かない（GitHub issue #219 と同じ型）。
  あわせて、command 本文に複製していた手順（「## 実行」の Phase 一覧）を消し、SKILL.md と食い違っていた引数の説明を直した
  （create は必須キーを SKILL.md の「API 安定保証」の表に任せる。evaluate の既定の探索先は `{featuresDir}/*/spec.md`）

## [0.3.6] - 2026-10-16

### Fixed

- **evaluate-spec を `--embed` で呼ぶと、Phase 5 のレポートを書いたところでターンが終わりうる**のを塞いだ。
  Skill tool で呼ばれたスキルは呼び出し元と同じ会話の中で動くので、レポートだけを書いてツールを呼ばずに止まると、
  呼び出し元（feature-dev Phase 1.4）の手順ごとターンが終わる。Phase 6 の冒頭と注意事項に「`--embed` では
  Phase 6 を skip し、レポートを返してもターンを終えずに呼び出し元の次の手順へ戻る（検出 0 件の回も同じ）」を足した

## [0.3.5] - 2026-09-24

### Fixed

- **`references/glossary-ssot.md`（`all_spec.md` の初期化テンプレート）が、実装の無い検査を約束していた**。「別名を使った時点で
  `bdd-spec-evaluate`（Phase 2）が warning を出す」とあったが、evaluate-spec に別名の検査は無い（v0.1.0 の計画にあったが、
  evaluate-spec の出荷時に入らなかった）。実際に見ているのは create-spec の Phase 6 が story 作成時に role / want の語を照合して
  表記揺れを提案するところだけ、と事実に合わせた。検査を実装する案は採らなかった（実データでは一般語が大量に当たる）
- 既存プロジェクトの `features/all_spec.md` には旧い 1 行が残るので、「別名禁止メタルール」の 2 番目を手で同じ文に直す

## [0.3.4] - 2026-09-20

### Removed

- **`claude plugin eval` のケース `evals/evaluate-planted-defects/` を削除**（0.3.3 で追加）。ケースを持つと
  skill / references を変える commit のたびに pre-commit が paid な eval（1 回 約 3 USD）を要求するが、
  このプラグインは利用頻度が低く、コストに見合わない。ケース自体も baseline が仕込んだ欠陥を全部拾うため
  （with 1.00 / without 1.00）、得られる情報は「壊れていない」に限られていた

## [0.3.3] - 2026-09-20

### Added

- **`claude plugin eval` のケース `evals/evaluate-planted-defects/` を追加**。欠陥を 4 つ仕込んだ
  spec.md / epic.md（未カバー AC / 存在しない Scenario を指す同値クラス / Examples 列見出しの不一致 /
  複合 When）をプロンプトに埋め込み、evaluate-spec が 4 つとも拾うかを grader 4 本（1 基準 1 ファイル）+
  レポートの型を見る with-only 1 本で見る。「無い欠陥を作らない」の grader は入れていない — judge が
  テンプレ書式への正当な指摘（アンカー不一致等）を捏造と区別できず、内容によらず毎回 FAIL した。
  実行は `bash .claude-plugin/scripts/plugin-eval.sh bdd-spec`

## [0.3.2] - 2026-08-28

### Fixed

- **doc と実装の乖離を掃引した**（GitHub issue #185）。旧 linear-workflow / indie-workflow の
  死んだ参照の張り替え、README が実装と食い違っていた記述（欠落していた表の行・設定キー・
  引数・エラー文言）の訂正が主な内容。挙動の変更は無い

## [0.3.1] - 2026-07-16

### Changed
- `evaluate-spec` skill の description を圧縮（常駐コンテキスト削減）。5 観点の各詳細説明（括弧内トレース定義）・create-spec 責務分離を SKILL.md 本文へ降ろし、観点名の列挙 + トリガーに絞った（eval pass^k=3 で非退行を確認）。

## [0.3.0] - 2026-07-08

### Added
- **`evaluate-spec` に第 5 観点「遷移カバレッジ」を追加**（design doc `.claude/designs/20260708-bdd-spec-transition-coverage.md`）。アプリのワークフローを DAG ではなく巡回する FSM としてモデル化し、状態遷移の網羅を検証する:
  - **状態遷移表 ⇔ Scenario の双方向トレース**（観点 3 と同型）: 未カバー辺 / orphan transition を confidence 100 で機械検出。カバレッジ基準は辺（全 transition を最低 1 Scenario でカバー）で、全パスは要求しない（巡回でパスが指数爆発するため）
  - **グラフは別成果物として保守せず、Scenario の構造化注記「カバーする辺」から再構成**（drift 回避）。再構成を決定的にするため注記を必須化した（自由文 Given/When/Then からの辺抽出は意味判定になり confidence 100 が成立しないため。注記欠落は fail-closed で 🟡）
  - **dormant 発火ゲート**: `spec-template.md` に状態遷移表が無い / 空なら観点 5 を丸ごと skip（stateless な CRUD/参照系にノイズを出さない）
  - **glossary 整合（任意オラクル）**: `all_spec.md` の `遷移可能先` があり該当 entity を触る場合のみ (遷移元, 遷移先) ペアの矛盾を照合
  - 未カバー巡回辺は既定 🟡（advisory）。stateful-but-acyclic への誤検知を避け、fail 方向を見逃し許容側に倒す
- `create-spec` の `spec-template.md` に状態遷移表（stateful のみ・任意）scaffold と Scenario の「カバーする辺」注記、テンプレ設計判断を追加
- `${CLAUDE_EFFORT}` 分岐に観点 5 を組み込み（low/medium=機械判定分、high=全 5 観点、xhigh/max=臨界パス path 観点まで）

### Changed
- evaluate-spec / create-spec / plugin.json / README / INDEX / ルート CLAUDE.md の「4 観点」表記を「5 観点」に更新（遷移カバレッジ追加に伴う SSoT 同期）

## [0.2.0] - 2026-07-07

### Added
- **`evaluate-spec` スキル + `bdd-spec-evaluate` コマンドを新設**（Phase 2 予約分の実装。GitHub issue #78）。埋めた spec.md / epic.md を 4 観点で静的レビューする品質ゲート:
  - **Gherkin 構文妥当性**（機械・ファネル第 1 段）: Feature/Scenario の Given-When-Then 構造・Scenario Outline の Examples・`<placeholder>` と列見出しの対応・フェンス開閉を grep で確定判定
  - **粒度一貫性**（意味）: When の単一アクション性・Then が実装詳細に踏み込んでいないか・1 Scenario 1 振る舞い
  - **網羅性**: 同値分割表 ⇔ Scenario の**双方向トレース**（表にあるのに未カバーの同値クラス / 表にない orphan scenario を検出）
  - **トレーサビリティ**: epic の AC ⇔ Scenario リンク解決・未カバー AC 検出・Why が Scenario 群で満たされるかの意味判断
- severity（🔴/🟡/🔵）× confidence（機械判定は 100、意味判断は不確実性に応じて 0-100）でフィルタ。機械判定をファネル第 1 段に置き、意味判断（LLM）を後段に回す（コスト×精度原則 1/8/10）
- **`${CLAUDE_EFFORT}` 実行時分岐**: low/medium=機械判定に絞る、high=全 4 観点、xhigh/max=依存 spec 横断・境界値精査・Why 十分性まで
- **scaffold ゲート**: プレースホルダだらけの空骨格は観点 1 のみ評価し、観点 2-4 は「埋めてから再実行」と案内（空骨格に網羅性を問うノイズを防ぐ）
- 修正は confidence 100 の機械確定分のみ AskUserQuestion 承認後に自動化（over-correction 抑制）
- `feature-dev` Phase 1.4 への dormant 連携用に安定 API（`spec=<path>` / `--embed`）を提供
- `create-spec`（Generator）と `evaluate-spec`（Evaluator）を責務分離（生成時の思い込みに引きずられず独立に穴を見つける）

## [0.1.2] - 2026-07-02

### Fixed
- **`allowed-tools` に `Bash` を復帰**（v0.1.1 で削除したが、全テンプレが `last-validated: {CREATED_DATE}` を要求しており日付取得手段が無くなっていた）。Phase 4 で `date +%Y-%m-%d` を取得して epic.md / spec.md の `last-validated` に入れる手順を明記。姉妹プラグイン adr-keeper / design-doc と同じ「日付は Bash で取得、擬似日付を作らない」規律に統一（command / skill のペアで一致）
- **`spec-template.md` / `common-spec-template.md` の外側フェンスをチルダ (`~~~`) 化**。内側の ```` ```gherkin ```` バッククォートフェンスがネストし、CommonMark 上で外側の ```` ```markdown ```` が早期に閉じてテンプレ本文の境界が壊れていた不具合を修正
- 未使用の `Grep` を `allowed-tools` から削除（scaffold は Read / Write / Edit / Glob / Bash で完結。allowed-tools 最小性 #14b）

### Changed
- scaffold 直後の stale 回避を SKILL.md Phase 5 に明記: epic.md / spec.md は `phase: current` で開始するが doc-freshness の grace period（新規 doc 保護、デフォルト 7 日）で守られる。spec は「埋めて育てる生きた文書」なので ADR のような `append_only` 免除は付けない
- 将来の評価系スキルの名称を `bdd-spec-evaluate` に統一（SKILL.md 内の `evaluate-spec` 表記を解消）。プラグインロードマップの「Phase 2」と処理フローの「Phase 2」の紛らわしさを注記で明確化
- README のスコープ記述を実態に統一（現状は scaffold のみ。静的構文レビューは `bdd-spec-evaluate` として将来リリースで追加予定）

## [0.1.1] - 2026-06-01

### Changed

- `skills/create-spec/SKILL.md` と `commands/bdd-spec-create.md` の `allowed-tools` から未使用の `Bash` を削除（allowed-tools 最小性 #14b）。scaffold は Read/Write/Edit/Glob で完結し、ディレクトリ作成は Write が親 dir を生成するため Bash 不要

## [0.1.0] - 2026-05-29

### Added
- **初版リリース** (#49)。Phase 1 として `bdd-spec-create` command + `create-spec` skill のみ実装。`bdd-spec-evaluate` は Phase 2 で別途検討
- `commands/bdd-spec-create.md`: user story dir + epic.md + spec.md scaffold
- `skills/create-spec/SKILL.md`: ヒアリング → dir 名決定 → template 流し込み → all_spec.md 用語整合チェックの処理フロー
- `references/story-naming.md`: 日本語フルパス / 短縮モード（`{role}-{verb}-{object}`）の切替と命名規約
- `references/epic-template.md`: Why / What を散文で書く 〜2KB 想定の epic.md テンプレ
- `references/spec-template.md`: BDD Feature / Scenario / Examples + 同値分割表 を含む 〜13KB 想定の spec.md テンプレ
- `references/glossary-ssot.md`: 用語 SSoT（`all_spec.md`）と別名禁止メタルール
- `references/common-spec-template.md`: 横断 Background / 権限・閾値・エラーメッセージのデフォルトを記述する `common_spec.md` テンプレ

### Notes
- 短縮モード（`.claude/bdd-spec.json` で `shortPath: true`）は Windows MAX_PATH / CI 互換のため
- 既存の評価系 skill（spec-evaluator など）とは責務分離。本 plugin は scaffold に専念
- `feature-dev` からの `Skill bdd-spec:create-spec` 呼び出しに対応する API を安定化

# Changelog

形式は [Keep a Changelog](https://keepachangelog.com/ja/1.0.0/) に基づく。

## [0.7.7] - 2026-12-27

### Fixed

- `design-review` の深さを決める実行時の effort を、Bash の `printenv CLAUDE_EFFORT` で取るようにした。これまでの本文の変数は、SKILL.md を Read で読む回には展開されず、値が渡っていなかった。空のときは `medium` として扱う。frontmatter の `effort` は、同名の command が先に使われて効いていなかったので外した（GitHub issue #631）。`--embed` の回は今までどおり `--effort` の値を使う

## [0.7.6] - 2026-12-25

### Changed

- `design-doc` の frontmatter から `effort` を外した。同名の command が先に使われるので、この値は効いていなかった。動作は変わらない（GitHub issue #631）

## [0.7.5] - 2026-12-24

### Fixed

- design-doc が別のスキルの手順の途中から呼ばれた回に、報告の後も同じターンのまま呼び出し元の次の手順へ進むことを書いた（GitHub issue #715）。export フローには「報告して終了」とあり、feature-dev の残りの Phase（worktree の分離と実装）へ進まずにターンを終えるように読めた。必須引数が欠けて中止した回は、呼び出し元の fallback へ進む。単独で起動した回は、これまでどおり報告で終える

## [0.7.4] - 2026-12-20

### Fixed

- 実行時に読む SKILL.md・references が、このプラグインの開発 repo にしか無い CLAUDE.md の節を出典として名前で引いていた。別の repo では引いた先が無いので、出典の名前を消した（GitHub issue #726）。同じ repo の文書でしか定義していない「Clearwing 原則」という呼び名も、「コスト×精度の原則」に改めた。

## [0.7.3] - 2026-11-20

### Fixed

- **`design-reviewer` に `effort: high` を指定し、design-review の perspective mode の起動で実行時 effort に連動した `effort`（low〜high → `high`、xhigh / max → `xhigh`）を、verification mode では `high` を spawn ごとに渡すようにした**（GitHub issue #483）。Claude Code 2.1.317 から、main と別のモデルで動く sub は session の effort を継がず、そのモデルに保存された effort か既定値で動く。main を Sonnet にした日は reviewer が `${CLAUDE_EFFORT}` と無関係の effort で走っていた

## [0.7.2] - 2026-11-08

### Fixed

- **bdd-spec / writing-polish / adr-keeper の有効判定を、同梱した `scripts/plugin-enabled.sh`（正本 `.claude-plugin/lib/plugin-enabled.sh` の複製）に寄せた**（GitHub issue #423）。以前は user の settings でキーの有無だけを見ており、`false` で無効化したものを有効と誤り、project / local の settings だけで有効化したものを取りこぼしていた

## [0.7.1] - 2026-10-31

### Changed

- **design-review の agent 起動から `run_in_background: false` の指示を外し、全 perspective の findings が届くまで Phase 4 へ
  進まないと書いた**（GitHub issue #347）。CC 2.1.302 から Agent は常に background で走り、指定は効かない

## [0.7.0] - 2026-10-28

### Added

- **design-review: `--path <file>` と `--embed` / `--effort <level>` を足した**（GitHub issue #334）。
  `--path` で `.claude/designs/` の外の doc（`docs/rfcs/` の RFC・ADR など）を対象にし、design-doc の frontmatter や節が無くてもレビューする。`Doc kind` は doc のパスで決め、`.claude/designs/` の外の doc には `Doc kind: external` を渡して design-doc の書式の契約（実装ブリッジ・open の形式・判断ログのマーカー）を検査させない（`.claude/designs/` の doc は `--path` で渡されても `design-doc`）。
  `--embed` は code-review の review / self-review から呼ぶためのもので、Phase 4 のレポート（反証を含む）だけを返し、doc への反映・完了報告・AskUserQuestion を行わず、ターンを終えずに呼び出し元へ戻る。視点の構成は `--effort` の値で決める（省略時は high）

## [0.6.0] - 2026-10-06

### Added

- **design-doc の Phase 2 と design-review の Phase 1 で、knowledge vault の過去の設計判断・落とし穴を引く手順を足す**（任意・後方互換）。MCP ツール `search_knowledge` か `kvault` CLI があれば `purpose=design` で recall し、関連ありの結果だけを代替案・リスク・reviewer のコンテキストの材料にする。doc と findings には vault の title や本文を書き写さない

## [0.5.3] - 2026-09-25

### Changed

- **実装ブリッジの feature-dev 起動引数に `design=<この doc のパス>` を入れるようにした**（feature-dev が `design=` を
  受けるようになったため）。これまでは design doc のパスを要約の文中に書くしかなく、feature-dev は再設計から始めていた

## [0.5.2] - 2026-09-24

### Changed

- **grill の前提確認に「既存 ADR との矛盾」を足した**（grill-protocol.md の複製と Phase 3）
- **Phase 6 から adr を呼ぶときは、adr 側の記録価値 3 条件ゲートが掛からない**と明記した（候補の選別はここで済んでいる）

## [0.5.1] - 2026-09-24

### Fixed

- **実装ブリッジの `feature-dev ... spec=<path>` が、何のパスを書くのか曖昧だった**（SKILL.md・section-guide.md・template.md・完了報告）。
  feature-dev の `spec=` は BDD spec.md のパスで、渡されると Phase 1.3 の BDD spec 生成を飛ばし、設計と spec-compliance の照合元に使う。
  design doc のパスを入れると生成が誤って飛ばされる。4 か所とも「BDD spec.md のパス（無ければ省く）」と明記し、design doc のパスは
  要約の文中に書くよう添えた。既に作った design doc の実装ブリッジは書き換わらない

## [0.5.0] - 2026-09-24

### Changed

- **grill の原則①を「事実は自分で調べ、決定はユーザーに委ねる」に改めた**（正本 feature-dev と同期した
  `references/grill-protocol.md` と Phase 3）。mattpocock/skills の grilling の一般則（`e5932a7`: 事実と決定の分離）の翻案。これまでは「コードで答えられる問いは聞かない」で、コードに前例があるだけの決定まで自分で決めていた。Phase 3 に「未決を埋めない」（自動継続・分からない・他者が決める
  問いは未解決事項として確定のタイミングと担当を書く）を足し、正本への SSoT pin を置いた

## [0.4.8] - 2026-09-24

### Fixed

- **`references/grill-protocol.md` の複製が正本（feature-dev）より古かった**。「byte-identical 複製」と宣言していたが、
  正本に #233 で足された「採用する決定の前提を問う」節（14 行）が入っていなかった。正本と同期し、
  以後のずれは `validate_plugin_quality.py` の byte-replica 検査が error で止める

## [0.4.7] - 2026-09-06

### Fixed

- **同名 command の本文に SKILL.md への Read 誘導を置いた**（GitHub issue #219）。command 名と skill 名が
  同名だと `Skill plugin:name` で呼んでも**注入されるのは command 本文**で、SKILL.md には到達しない
  （#206 の本文版）。本文が「X スキルを使って」だけだと model は記憶で手順を再現するか cache を
  `ls | head -1` で掴む — 実測（2026-09-06）では辞書順で旧版を掴み、publish まで丸ごと落ちた。
  `${CLAUDE_PLUGIN_ROOT}` が展開されていない場合の解決先（`installed_plugins.json` の `installPath`）も
  本文に書いた。`validate_plugin_quality.py` の `skill-hop-cmd` が error で強制する。対象: `design-doc` / `design-review`

## [0.4.6] - 2026-09-05

### Fixed

- **同名 command の description に `トリガー:` を複製した**（GitHub issue #206）。command 名と skill 名が
  同名だと、スキル選択の一覧に載るのは `commands/*.md` の description だけで **`SKILL.md` 側は
  router に届かない**。`トリガー:` 必須の規約は SKILL.md にだけ掛かっていたので、字面は通るが
  ルーティングには効いていなかった。対象: `design-doc` / `design-review`。
  - **移動ではなく複製**（SKILL.md 側は残す） — `check_router_trigger_drift` が SKILL.md の
    `トリガー:` を入力にしており、移動するとその機械ガードが沈黙する
  - 引用符なしの description に `トリガー:` を足すと YAML の `key: value` と解釈されて frontmatter が
    壊れるので、二重引用符で囲んだ（既存の書式に揃えた）
  - `validate_plugin_quality.py` が同名ペアの commands 側にも `トリガー:` 必須を error で強制する
    （`[trigger-cmd]`）

## [0.4.5] - 2026-08-28

### Fixed

- **doc と実装の乖離を掃引した**（GitHub issue #185）。旧 linear-workflow / indie-workflow の
  死んだ参照の張り替え、README が実装と食い違っていた記述（欠落していた表の行・設定キー・
  引数・エラー文言）の訂正が主な内容。挙動の変更は無い

## [0.4.4] - 2026-08-17

### Changed
- 削除された `linear-workflow` / `indie-workflow` への参照を `issue-workflow` に張り替えた（旧 2 プラグインは統合後継への移行完了に伴いリポジトリから削除）

## [0.4.3] - 2026-07-16

### Changed
- `design-doc` skill の description を圧縮（常駐コンテキスト削減）。実装ブリッジ必須化の詳細・issue-design/bdd-spec/adr-keeper/feature-dev への責務分離文（4 連文）を SKILL.md 本文（責務境界表）へ降ろし、what + トリガーに絞った（eval pass^k=3 で非退行を確認）。

## [0.4.2] - 2026-07-16

### Fixed
- **design-review で並列起動した design-reviewer の findings 取りこぼしを修正**。CC 2.1.198 で Agent tool の既定が background 実行に変わったため、Phase 3 の perspective agent 並列起動と Phase 4.5 の独立検証 agent に `run_in_background: false` の明示を追加（省略すると findings を待たずに集約へ進み取りこぼす）
- **design-review の allowed-tools に `Agent` が欠落していた問題を修正**（skill / command 両方）。本文は Phase 3 / 4.5 で design-reviewer agent の起動を指示しているのに宣言が無く、agent 構成（effort high 以上）が起動できない状態だった。command↔skill ペア一致検証は両方に同じ欠落があるため素通りしていた

## [0.4.1] - 2026-07-07

### Changed
- `design-review` SKILL.md に **コスト×精度パイプライン 10 原則の採用/不採用宣言を追加**（ルート CLAUDE.md 規約への準拠）。採用: 2（severity × confidence）/ 3（effort→視点数）/ 4（design-reviewer:opus）/ 7（Phase 4.5 独立反証）/ 10（confidence 必須）。捨てた: 1 / 5 / 6 / 8（単一 doc 対象・単発レビュー・機械オラクル不在のため）。実装済みの挙動を宣言として明文化したもので挙動の変更なし

## [0.4.0] - 2026-07-02

### Added
- `design-reviewer` agent に **verification mode（反証）の入出力契約**を明記。従来は perspective（minimal/clean/pragmatic/risk）モードの契約しか無く、design-review Phase 4.5 が渡す「perspective なし・中立プロンプト・支持/反証/保留 で返す」反証モードが agent 定義に未対応だった。2 モード（perspective / verification）を明示し、それぞれの Input contract / Output format / Rules を定義。description も 2 モード対応に更新
- `plugin.json` `_requirements` に `doc-freshness`（`required: false`）を宣言。design doc の鮮度 lint を委譲する soft 依存を明示（他の soft 依存 bdd-spec/adr-keeper/writing-polish は宣言済みだった。hooks 非所持プラグインのため check-deps.sh は不要）

### Changed
- **export の指定方法を `mode=export` に一本化**（Phase 0 サブコマンド表・`commands/design-doc.md`）。呼び出し元の feature-dev / issue-design が `mode=export` を渡すのに対し、Phase 0 表は先頭語 `export` 形式を併記していた齟齬を解消。先頭語 `export ...` も後方互換で受理する旨を明記
- **Phase 6 の ADR 相互リンク追記を「Write/Edit は `.claude/designs/` のみ」規律の明示的な例外として許可**。切り出した ADR ファイル（`.claude/adr/*.md`）の「関連」該当行のみ Edit してよいと SKILL 本文・注意事項に追記（規律文との矛盾を解消）
- `commands/design-review.md` の処理フローを skill 実装（Phase 4.5 反証 + confidence フィルタ）に同期。design-review Phase 3 / 4.5 に agent 起動モード（perspective / verification）を明示
- README の design-review 節に **confidence フィルタ + 反証 phase（v0.3.0+）** の説明を追記

## [0.3.0] - 2026-07-01

### Added
- `design-review` に **Phase 4.5「反証（敵対的独立検証）」**を新設（`high` effort 以上）。集約後の BLOCKER / MAJOR finding を、元 reviewer の suggestion / rationale を渡さず独立 agent に反証させ、過剰指摘（偽陽性）を落とす（Clearwing 原則 7）。反証された finding は severity を下げるかレポートで明示、BLOCKER は fail-closed で消さず「反証あり（要判断）」注記。反証 agent は 1 体・1 ラウンドの暴走ガード付き
- `design-reviewer` agent の finding schema に `confidence: 0-100` を追加。Phase 4 集約で confidence < 50 を MINOR 降格（過剰指摘の抑制。BLOCKER は例外で残す）。複数視点が独立に同じ指摘を挙げたら confidence 引き上げ

### Changed
- `design-reviewer` agent に `model: opus` を明示（従来は親から継承＝指定漏れ。モデルルーティング規約: レビュー役は強モデル。ルート CLAUDE.md「コスト×精度パイプライン設計指針」準拠）
- Phase 4 集約表に confidence 列・反証列を追加

## [0.2.3] - 2026-06-25

### Changed
- CHANGELOG.md 冒頭に Keep a Changelog 宣言行を追加（他プラグインと形式統一）

## [0.2.2] - 2026-06-15

### Changed

- supersede フローに **実行前の最終確認 (AskUserQuestion)** を追加。旧 doc の id / title / 現 status を提示してから実行し、誤った old-id 指定による別 doc の巻き込みを防ぐ（新規作成フローの既存 doc 検出時の確認とあった非対称を解消）

## [0.2.1] - 2026-06-11

### Changed

- README の export API 説明を「想定」から実呼び出し元（feature-dev v2.7.0+ Phase 4.5 / indie・linear issue-design の昇格導線）に更新

## [0.2.0] - 2026-06-11

### Added

- `design-review` スキル + `/design-review` コマンド（design doc の複数視点静的レビュー）
- `design-reviewer` agent（minimal / clean / pragmatic / risk の 1 視点を担当、evidence-first で findings を返す）
- 視点定義の正本 `references/review-perspectives.md`（effort 別構成: low/medium → メイン 2 視点 / high → agent ×3 / xhigh,max → agent ×4、`--focus` で単一視点指定）
- findings の doc 反映フロー（open 追記 / 設計判断ログ追記 / 本文修正 + last-validated 更新、採否は AskUserQuestion）

## [0.1.0] - 2026-06-11

### Added

- `design-doc` スキル + `/design-doc` コマンド（new / list / supersede / export）
- grill 3 原則による前提確定（grill-protocol.md は feature-dev 正本の byte-identical 複製）
- 代替案トレードオフ比較 → 採用案を `.claude/designs/<YYYYMMDD>-<slug>.md` に永続化
- 実装ブリッジ (Implementation Bridge) セクション必須化（死に文書化防止）
- supersede 機械化（新規作成 + 旧 doc 4 箇所更新 + 相互参照検証、adr-keeper と同機構）
- doc-freshness 互換 frontmatter（last-validated / phase: target→current→superseded）
- dormant 連携: bdd-spec（spec.md を WHAT 入力に）/ adr-keeper（[→ADR候補] 切り出し）/ writing-polish（散文推敲）
- export 非対話 API（他プラグインからの doc 化、feature-dev 連携想定）

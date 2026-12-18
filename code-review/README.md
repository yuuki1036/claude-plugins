# code-review

Phase 0 トリアージ + 動的エージェント構成のコードレビュープラグイン。diff を分析して explorer（探索）→ reviewer（レビュー）を動的に構成する。explorer: sonnet、reviewer: opus。各指摘に severity × confidence の 2 軸スコアを付与し、報告マトリクスでフィルタする。

## 含まれるスキル

### review

PR ベースのコードレビュー。PR が必須（`gh pr diff` で差分を取得）。

**トリガー**: 「レビューして」「/review」「コードレビュー」

**引数**:
- `[PR番号]` — 省略時は現在のブランチに紐づく PR を自動取得
- `--emergency` — 本番ホットフィックス向けの最小構成レビュー（reviewer-bugs + reviewer-security の 2 体のみ。explorer / 冗長ペア / 動的ラウンドをスキップ。レポート冒頭に「マージ後に通常の /review を実施」バナーを表示）
- `--reviewer-model <opus|sonnet>` — reviewer の行だけを起動するモデル（既定は opus）。skeptic・反証・meta・specialist は替えない。recall fixture でモデルを比べるために足した口（GitHub issue #674）。recall fixture は self-review を回すので、#691 からは review の reviewer の比較には使えない

### self-review

セルフレビュー。PR 不要でコミット前・PR 作成前に自分の変更をチェックする。base branch からの全差分（コミット済み + 未コミット）が対象。

中核は Claude Code 組み込みの `/code-review`（effort high）で、subagent が呼び出して指摘を JSON で返す。self-review はその指摘を severity × confidence のマトリクスに写し（important → CRITICAL、nit → MINOR、pre-existing は「既存の問題」の節に分けて件数に入れない）、Issue・spec との照合（spec-compliance の reviewer）・コードとコメントの食い違い（comment-accuracy の reviewer。コメントか挙動を変えた回だけ / GitHub issue #701）・コメント推敲・Markdown 推敲・計測（`review:completed`）を足す。explorer・観点別 reviewer・反証・冷や読み skeptic・meta-reviewer は self-review では起動しない（GitHub issue #691）

組み込みの docs によれば、level を付けずに打った `/code-review` は利用者が最後に打った level を使い、`--max-findings` も利用者が打った値を覚える。`claude -p` で渡した値は覚えないとある。self-review のように Skill として呼んだときに渡した値を覚えるかは書いていない。2026-12-17 に m1 で確かめたのは、self-review の後に `--max-findings all` が残らないことだけで、level が残るかは確かめていない。

**トリガー**: 「セルフレビュー」「/self-review」「自分の変更を確認」「コミット前にチェック」

**引数**:
- `[base branch]` — 省略時は自動検出、不明なら確認
- `--staged` — ステージ済みの変更（`git diff --cached`）のみを対象にする
- `--focus <観点>` — 仕様整合・コメント整合・コメント推敲の起動を絞る（組み込みの /code-review には効かない。Markdown 推敲は止めない — 止めるのは `--exclude md-polish`。カンマ区切りで複数指定可）
- `--exclude <観点1,観点2>` — 同一セッションで既に検証済みの観点をスキップする（組み込みの /code-review には効かない）
- `--embed` — 他 plugin からの呼び出し用。終端の Step 7（指摘の修正と報告）を skip し、レポート + 機械可読 findings JSON を return する（feature-dev Phase 6 等で使用）
- `--since=<tree>` — その tree の後に変えた分（delta）を主な対象にする。組み込みの /code-review には delta のパスと前回の対象のファイルを渡す（feature-dev の G-V ループと Phase 6.9 が渡す）
- `--rereview` — 直前のレビューの指摘を直した後の確認の回であることを申告する（構成は変わらない。計測で修正確認の回を見分けるために使う）
- `--prior-findings=<path>` — 前回の対象（`[{file, line, focus, title}]` の JSON）。範囲を絞った回でも確認対象に戻す
- `--reviewer-model <opus|sonnet>` — spec-compliance の reviewer の行だけを起動するモデル（既定は opus）。組み込みを包む agent・comment-accuracy の reviewer・Markdown 推敲は替えない。recall fixture は仕様ソースを持たないので、fixture でモデルを比べるのには使えない（evals/fixtures/recall/README.md）

### review-triage

PR に既に付いているレビューコメント（AI レビュー bot・人間の inline / 全体コメント）への対応を仕分ける。review / self-review が指摘を出す側なのに対し、こちらは受け取った指摘に応える側。

- 指摘ごとに HEAD のコードで妥当性を確かめ（コメントの主張をそのまま採用しない）、帰属（this-diff / pre-existing / cross-cutting）と対応（fix now / follow-up / 返信のみ / 要確認）を決める
- fix now に決める前に、提案どおりに直すと触る範囲（呼び出し元・テストが頼っている性質・副作用・既定の挙動）を書き出し、失われる役割の代わりを決める。決まらなければ要確認に回す
- fix now には修正後に返す `2.1` の返信へ足す 1 行（修正の影響をどう見たか）を付け、fix now 以外には `reply-tone-guide.md` に沿った返信の下書きを付け、follow-up には起票文面を付ける
- agent は起動せず、裏取りはメインコンテキストで行う（2026-12-10 決定 / #655。「直さない」判定を反証 agent に回す分岐はやめた）
- 投稿・push・コード修正・Issue 起票は行わない

**トリガー**: 「レビューコメントを精査」「レビュー対応を仕分けて」「review comment 精査」「/review-triage」

**引数**:
- `[PR番号]` — 省略時は現在のブランチに紐づく PR を自動取得

### metrics-update

code-review の計測結果（`review:completed` の蓄積）を更新し、関連 issue へのコメントと改善案の起票までを固定の手順で回す。集計は `scripts/metrics-update.sh` が出し、skill はどの issue にコメントするか・起票するか・`orchestration-measurement.md ## 15` のベースラインを取り直すかを決める。

- 集計（`metrics-update.sh`）: 見た範囲（計測ストアと手元のログの件数・main の commit・版）、前回の記録からの差分（マシン別・plugin 別・版別の新しい回と、`code-review/` を触った commit）、世代 × effort × size_tier × delta / full で割った比較表（区間・トークン・報告件数・dispatch の欠測率。再レビューを除く。`--split-version` で版の前後に割る）、前回の記録以降の層（前回以前の回との中央値の比較）、層どうしの食い違い（effort を上げた層で下がる指標）、self-review の組み込みの `/code-review` を CC の版ごとに分けた集計（起動・fork と包む agent のモデルの不一致・報告件数）と前回の記録以降に初めて現れた版（前回以前の最新の版より新しいものだけ）、`## 15` の更新条件、計測ストアの同期で落とした語彙
- 計測ストア（`REVIEW_METRICS_DIR`、既定 `~/.claude/review-metrics`）は任意。無ければ手元の `events.jsonl` だけで回す
- 既定は読むだけで、`--record` を付けたときだけ前回の実行時点を `~/.claude/code-review/metrics-update-state.json` に書く
- コメントと起票は、本文ファイルを書いてから承認を得て投稿する。本文には retro の「集計」行と「マシン / 版」行を付け、業務情報を置き換える

**トリガー**: 「計測を更新」「計測結果を更新して」「metrics update」「/metrics-update」

**引数**:
- `--split-version <版>` — 比較表をその版の前後に割る（打ち手の効果を見るとき）

## mod: `/guide-diff`（review-guide の読み順で diff を送る）

review-guide を base モード（PR を作る前）で回すと、読み順と比較先（base branch との分岐点のコミット）が git dir に記録される。`/guide-diff` はそれを読み、**分岐点からの diff を読み順どおりに 1 ファイルずつ**ペインに出す（`n` 次へ / `p` 前へ / `c` 比較先の commit をコピー）。`/guide-diff N` で N 番目から開く。組み込みの `/diff` は比較先を default branch までしか選べないので、統合ブランチから切ったブランチでも統合ブランチの他の変更が混ざらない。

- Claude Code 2.1.287 以降の mods（`hooks/hooks.json` の `modules`）で動く。ペインを描けるのは端末と Desktop。VS Code や `-p` では、コマンドの答えとして読み順・行数・比較先のテキストを返す
- mods が無効（`disableAllHooks` / `--safe-mode` / 組織の `allowManagedModsOnly`）でも review-guide 自体は変わらない。記録は読まれないだけ
- 実装: `hooks/guide-diff.tsx`（型の契約は `types/index.d.ts`）。記録を書くのは `scripts/guide-order.sh`

## mod: レビューの進み具合（プロンプトの上の帯）

review / self-review の間、プロンプトの上に 1 行で進み具合を出す。例: `self-review · agent 実行中（完了 4 / 起動 6） · 12 分`

- 段階は「トリアージ中 → agent 実行中 → 統合中 → レポート出力済み・publish 待ち」。レビューが打つ計測の打点（`review-timing.sh` の start / t2）と、agent の起動・完了の数だけから決める（SKILL は変えていない）
- publish か `discard` で消える。2 時間何も起きなければ、止まったレビューとみなして消える。「隠す」で次のレビューまで消せる
- 帯を描けるのは端末と Desktop。実装: `hooks/review-progress.tsx`

## mod: self-review と review-guide を済ませたか（プロンプトの上の帯）

今のブランチで self-review と review-guide を済ませたかを 1 行で出す。例: `レビュー: self-review 済み（後に変更あり） · review-guide 未`

- 記録は作業ツリーごとの git dir にある 2 つのファイル。self-review は publish（`scripts/publish-review-event.sh`）が `claude-self-review.json` に、review-guide は `scripts/guide-order.sh` が `claude-review-guide.json` に書く。どちらもレビューした内容の tree とブランチを持つ
- 記録した tree と今の作業ツリーを `git diff --quiet` で比べる（`--staged` の self-review は index と比べる）。同じなら「済み」、違えば「済み（後に変更あり）」、tree が消えて比べられなければ「照合できない」。tree を作れなかった review-guide の記録は head を比べ、違えば「済み（後にコミットあり）」。branch を持たない古い版の記録は、どのブランチのものか分からないので使わない（回し直すと出る）。未追跡のファイルは比べない
- 別のブランチの記録は使わない。どちらの記録も無ければ出さず、片方だけなら他方を「未」と出す
- 読み直すのはセッションの開始と、main のターンの終わり。「隠す」で消え、どちらかを回し直すとまた出る。実装: `hooks/review-state.tsx`

## mod: `/review-retro`（振り返り集計をモデルを呼ばずに出す）

`/review-retro [引数]` で `scripts/review-retro.sh` をそのまま走らせ、出力を返す。手で集計を回すとき（`--logs ~/Projects/*/.claude/events.jsonl` で合算・`--min-plugin-version <版>` で版を絞る・`--last N`）にモデルを挟まない。引数はシェルで展開するので、`~` と glob は端末と同じに効く。読み方は `references/orchestration-measurement.md` `## 18`。publish の直後にレビューのレポートへ付ける集計は今までどおり SKILL の手順で出る。実装: `hooks/review-retro.ts`

## mod: 計測の記録（`tokens_live`）

review / self-review の publish に載せるトークン消費を、transcript から事後に読むだけでなく**イベントからその場で数える**。モデルへのリクエスト 1 回ごとの usage と subagent の起動を記録し、publish の直前に `~/.config/claude-review/live/<session id>.json` へ書き出す（`CLAUDE_REVIEW_CONFIG_DIR` で差し替え可）。publish はそれを `tokens_live` として transcript 由来の `tokens` と並べて載せ、一致したかを `agree` に残す。

- transcript を引けない・取り違える回（#246 / #263）にも値が残る。background で起動した体の数も分かる
- 記録は数値と agent の種類だけ。prompt・description・本文は持たない
- mods が無効な環境では記録が無く、`tokens_live` も載らない（欠測扱いにもしない）。契約は `references/orchestration-measurement.md` `## 16`
- 記録する step は 20000 件（`MAX_STEPS`）まで。超えた分は数えず `truncated` を立てる。上限は `CLAUDE_REVIEW_LEDGER_MAX_STEPS` で下げられる（テスト用。上げる向きには効かない）。下げると `tokens_live` は実際より小さく出る
- 実装: `hooks/review-ledger.ts`。mods の入口は `hooks/mod.ts`（`modules` はプラグインに 1 つしか書けない）

## 機械層の先行実行（self-review のみ / opt-in）

**agent の担当を「機械が決められないもの」に限る**ための前段。プロジェクトのリポジトリルートに `.claude/review-oracles.sh` を置くと、self-review は agent の起動の**前に**（Step 1.7）それを実行する。置かなければ何も起きない（完全 no-op）。

```bash
#!/usr/bin/env bash
# .claude/review-oracles.sh — 存在自体が宣言
# exit 0 = 緑 / 1 = 検出あり（stdout に内容）/ 2 = 判定不能（緑と区別される）
npm run lint && npm run typecheck && npm test
```

- **`red` でも自動停止はしない**。「直してから」「このまま続行」を確認する（機械層が赤くても設計レビューを先に受けたいことがある）
- **`timeout`（既定 300 秒）/ `error` は緑と区別**して欠測として扱う。倒すと「機械層が死んでいる」と「通っている」が区別できなくなる
- 続行時は出力を reviewer に「既知」として渡すが、抑制は **同一 file:line × 同一ルール**に限る（同じ箇所の別欠陥は報告させる）
- コマンドはプラグイン側で推測しない（`package.json` からの推測は誤検出時に任意コマンドの実行になる）

設計判断と撤回条件: `.claude/adr/20260817170000-machine-layer-before-self-review-agents.md` / 運用の正本: `references/machine-layer.md`

## 読み合わせの後の変異テスト（review-guide / opt-in）

review-guide の読み合わせ（`--walkthrough`）は、締めに `変異テスト: <提案する / 不要 / 道具なし> — <理由>` の 1 行を出す。変更が分岐・境界・検証ロジックを（SQL・設定値などの文字列の中でなく、ソースの式・文として。正規表現のリテラルと宣言のある回は例外）触り、その振る舞いにテストがあるときだけ `提案する` になり、回し方と所要の目安が付く。review-guide は回さない。回すかと、回す前に聞くかは締めを読む呼び出し元（feature-dev の Phase 7・issue-workflow の軽量フロー・dev-workflow の git-commit-helper）が決める（聞かずに回す呼び出し元も、回すかを聞いて承認を得てから回す呼び出し元も、回すかを聞くだけで自分では回さない呼び出し元もある）。回した呼び出し元は生存した変異を報告する。

道具は、リポジトリのルートに `.claude/mutation-test.sh` があればそれを使う（存在自体が宣言）。無ければルートの設定ファイル（Stryker の `stryker.config.*` 等か `package.json` の `@stryker-mutator/*`、`pyproject.toml` の `[tool.mutmut]` / `setup.cfg` の `[mutmut]`、`.cargo/mutants.toml`）から推測する。どれも無ければ `道具なし` で、導入は提案しない。

```bash
#!/usr/bin/env bash
# .claude/mutation-test.sh — 存在自体が宣言。呼ばれ方: bash .claude/mutation-test.sh --base <ref>
# 対象は `git diff <ref>` に出る変更（未追跡のファイルは対象外）。範囲を絞るのは宣言の側
# exit 0 = 実行した変異に生存なし（上限・タイムアウトで未実行が残った回を含む）、
#          または未計測（対象行・変異が 0 個）。どれかは stdout で見分ける
# exit 1 = 生存あり（stdout に file:line と変異）か、途中で止まった（stderr に中断の FATAL と実行済みの件数）。stdout と stderr の両方で見分ける
# exit 2 = 判定不能
# 見分ける手がかりは宣言が出す: 未実行が残った回は実行した数と未実行の数を stdout の集計に、
#   未計測の回は集計の代わりに未計測と分かる 1 行を stdout に、途中で止まった回はその旨と実行済みの件数を stderr に出す
# 所要の目安: 変異 1 個あたり約 20 秒・上限 25 個
exec python3 scripts/mutate_changed.py "$@"
```

手がかりの語は宣言が決める。この repo の宣言（mutation-test.py を呼ぶ）では、集計の「上限で未実行 N」「タイムアウト N」、集計の代わりに出る「変異対象の変更行が無い」「変異 0 個」の行、stderr の中断の FATAL がそれに当たる。

契約の正本: `references/review-guide-format.md` の「変異テストの提案」

## レビュー構成

### Phase 0: トリアージ（メインコンテキスト）

diff の特性を分析し、エージェント構成を動的に決定する。

- **Stage 0**: PR 種別分岐（doc-only / migration / lockfile / generated code 等の特殊 PR を先に判定）
- **Stage 1**: タイプ判定（explorer が必要か、どの reviewer 観点が必要か）
- **Stage 2**: 体数・フォーカス決定（体数上限は固定で explorer 2 / reviewer 4 / specialist 3 と規模キャップの小さい方。冗長ペアは起動せず、specialist は束ねて起動し、収まらない観点は欠損観点としてレポートに明示 / 2026-12-10 決定・#655）

危険パターン（インジェクション・破壊的操作・シークレット漏洩・信頼境界・ガードレール骨抜き）を検出すると、対応する specialist reviewer を自動起動する。

### 探索フェーズ: explorer（0-2 体）

事実収集に特化。問題の判定は行わず、コードフロー・依存関係・副作用を構造化サマリとして収集する。

| focus | 役割 |
|-------|------|
| function-flow | 関数の全フロー追跡（分岐・副作用含む） |
| dependency-trace | import/依存関係の追跡 |
| branch-impact | 条件分岐の既存動作と新条件の影響調査 |
| history-context | git blame/履歴による文脈収集 |
| shared-module-impact | 共通モジュールの影響範囲調査 |
| value-flow-trace | 層をまたぐ値の流れ追跡（cross-layer。triage-guide が最優先とする一級 focus） |

### レビューフェーズ: reviewer（2-4 体・冗長ペアなし）

問題検出 + 2 軸スコアリング。explorer 結果を入力として活用する。

| focus | 条件 |
|-------|------|
| bug-detection | 常時必須 |
| claude-md-compliance | 常時必須 |
| error-handling | エラー処理の変更時 |
| comment-accuracy | コメント変更時 |
| test-quality | テストファイル変更時 |
| type-design | 型定義変更時 |
| security | セキュリティ関連の変更時 |
| performance | DB/ループ/キャッシュ関連の変更時 |
| api-design | API/ルート変更時 |
| dependency | 依存関係ファイルの変更時 |
| migration | マイグレーションファイルの変更時 |
| config | 設定ファイルの変更時 |
| cross-cutting | 共通モジュールの変更時 |
| layer-responsibility | AGENTS.md / CLAUDE.md が層（ディレクトリ）の役割を文書化しているとき。置き場所・判断の持ち場・層をまたぐ重複を見る |
| pattern-consistency | 変更ファイル数 ≥ 10、またはコードのファイルに import を足したとき（足した依存の向きが同じ層の既存ファイルと揃っているかを見る） |
| spec-compliance | Issue/knowledge が存在する時、または diff が触った・Issue や PR 本文が言及した repo の仕様書（`docs/` `adr/` `designs/` `features/` など）がある時。決定が仕様書に反映されているか・同じ節に古い説明が残っていないかも見る |
| ui-quality | UI/フロントエンドの変更時 |
| doc-substance | 高価値 doc（CLAUDE.md / ADR / design doc / README）の prose 変更、または実質 prose 変更が概ね 10 行以上のとき |

React/Next.js プロジェクトでは ui-quality に modern-web-checklist の観点が自動追加される。

### 冗長化（同一観点の複数体起動）

同一観点の reviewer を異なる angle（分析の切り口）で複数体起動する冗長ペアは、起動しない（2026-12-10 決定 / #655）。切り口は 1 体の reviewer のプロンプトに内挿する。

### 動的ラウンド

- **Phase 5.5 Adaptive deepening**: 廃止（Round 2 は起動しない / 2026-12-10 決定・#655）。番号は残している
- **Phase 5.6 Meta-reviewer**: BLOCKER / CRITICAL が 1 件以上あるときに、他 reviewer の見落とし観点を探すメタレビューを 1 ラウンド実行する（2026-12-10 決定 / #655 で effort の条件と MAJOR 3 件の経路を外した）。**反証レイヤー (Phase 5.9) と同一 wave で発行**し、meta が足した指摘だけを上限 5 件の追加反証バッチに回す（v2.61.0）

- **Phase 5.8 冷や読み skeptic**: high-risk surface（DB 書込 / 金銭・数量 / 認可）を含む変更に限り、findings を渡さない独立 reviewer を 1 体起動して fleet 共通の盲点を探す。reviewer wave に相乗りで発火する（findings 非注入なので reviewer 出力に依存しない）
- **Phase 5.9 反証レイヤー**: reviewer の指摘を独立エージェントが 5 件ずつのバッチで反証し、偽陽性を先回りで摘出する（反証の対象（高 band と、high-risk surface の緩和帯 CRITICAL 70-79 / MAJOR 85-94）が 1 件以上あるとき / 2026-12-10 決定・#655）。**高 severity は消さず係争注記**にとどめ、MAJOR 以下のみ取り下げる

いずれも `plugin.json` の userConfig（`enable_meta_reviewer` / `enable_adversarial_verify` / `enable_recall_skeptic`）で無効化できる。どれも PR の review だけの層で、self-review は起動しない（GitHub issue #691）。

## severity × confidence の 2 軸スコアリング

各指摘に 2 つの独立した軸でスコアを付与し、その組み合わせで報告可否を決める。

- **confidence（確信度）** — 指摘が事実として正しい確率（0-100）。reviewer が diff・ファイル Read・explorer 結果でどれだけ裏付けられるか
- **severity（重大度）** — 指摘が当たっていた場合の影響の大きさ。BLOCKER / CRITICAL / MAJOR / MINOR の 4 段階

単一軸（confidence のみ）では「重大だが不確実」（race condition の疑い）と「軽微だが確実」（typo）を区別できなかった。2 軸化により、重大な疑いは不確実でも人間に届け、軽微な指摘はほぼ確実な時だけ出す非対称運用ができる。

### 報告マトリクス

| severity \ confidence | <60 | 60-79 | 80-94 | 95+ |
|---|:---:|:---:|:---:|:---:|
| **BLOCKER** | skip | 報告 | 報告 | 報告 |
| **CRITICAL** | skip | skip | 報告 | 報告 |
| **MAJOR** | skip | skip | skip | 報告 |
| **MINOR** | skip | skip | skip | 報告 |

- BLOCKER は confidence 60+ で報告（見落としの代償が大きいため不確実でも人間判断を促す）
- MAJOR / MINOR は confidence 95+ のみ報告（根拠の薄い nitpick を自動除外）。報告閾値を `MINOR` に下げた回は MINOR を 80+ で報告する

confidence は explorer の裏付け（+10）・冗長ペア合意（+10）・CLAUDE.md 記載（+20）等で加減算する。根拠が個人的好みのみの指摘は 40 で、repo で検証できない外部状態に依拠する指摘は 75 で上限クランプする。詳細は `references/scoring-guide.md` を参照。

### 総合判定

報告マトリクス通過後の残存指摘から、`Approve` / `Approve with nits` / `Needs work` を決定的に導出する（BLOCKER/CRITICAL 残 → Needs work、MAJOR/MINOR のみ → Approve with nits、ゼロ → Approve）。MINOR / nit の積み残しを理由に承認を保留しない。

### userConfig による閾値カスタマイズ

| キー | デフォルト | 説明 |
|------|-----------|------|
| `review_severity_threshold` | review は `MAJOR`・self-review は `MINOR` | 報告対象の最低 severity（BLOCKER / CRITICAL / MAJOR / MINOR）。実効値は triage-signals.sh が決める（self-review は Step 1、review は Step 2） |
| `review_confidence_threshold` | `80` | CRITICAL 以下の最低 confidence（後方互換のため残置） |
| `enable_meta_reviewer` | `true` | Phase 5.6 meta-reviewer ラウンドの有効化（review のみ） |
| `enable_adversarial_verify` | `true` | Phase 5.9 反証レイヤーの有効化（review のみ。反証の対象が 1 件以上あるときに動作） |
| `enable_recall_skeptic` | `true` | Phase 5.8 冷や読み skeptic の有効化（review のみ。high-risk surface を含む回で動作） |

## Event Bus 連携

review / self-review は完了時に `review:completed` イベントを Event Bus（`.claude/events.jsonl`）に publish する。payload は `pr` / `missing_coverage` / `result_grid`（high/medium/low/skip/error の集計）等。後段の集計・PR コメント自動投稿の土台として使う。

### 振り返り集計（v2.62.0）

publish の直後に `scripts/review-retro.sh` が蓄積イベントを集計し、レポートの後ろに出す。effort × 規模帯の所要時間、体数と壁時計の相関、検出 → 報告の歩留まり、反証 verdict 分布、動的層の発火率、**トークン消費と体数の相関**（v2.65.0 / review のみ）、self-review の回し直し（回し直しの回数・上限に達した回・前の Step 7 で直した行が次の回の見直しに数えられたか / GitHub issue #643）、計測マーカーの欠測率を出し、**各層のロールバック条件・再監視条件に該当したときだけ ⚠️ シグナル行**を立てる。単体でも実行できる:

```bash
bash <plugin>/scripts/review-retro.sh              # 全期間 + 直近 30 日
bash <plugin>/scripts/review-retro.sh --last 20    # 直近 N 件
bash <plugin>/scripts/review-retro.sh --json       # 機械可読
bash <plugin>/scripts/review-retro.sh --logs ~/Projects/*/.claude/events.jsonl   # 複数リポジトリを合算
bash <plugin>/scripts/review-retro.sh --logs ... --show-paths   # 母集団行に生のパスを出す（手元の調査用。公開先に貼らない）
```

出力にはマシンの生の名前とリポジトリのパスを出さない。マシンは label（`~/.config/claude-review/machine-label` に置いた `m1` などの値。未設定なら salt 付き HMAC の `m-xxxxxxxx`）で、`--logs` のパスは `<repo sha=xxxxxxxx>/.claude/events.jsonl` の形で出る。`~/.config/claude-review/post-publish` を実行可能にして置くと、publish が成功するたびに切り離して起動する（計測ストアへの同期を蹴る任意のフック。publish は待たない。shebang の無いスクリプトは `/bin/sh` で読む）。計測ストアとローカルのログを `--logs` で合算しても、同じイベントは `(ts, plugin)` で 1 件に数える。

### 直した修正を見直さないままの push を止める（v2.176.0）

self-review の Step 7 で直した修正を回し直さないまま push すると、最初の push を 1 回止める（GitHub issue #637）。直した行に入った退行が、push の後に外のレビューで見つかった実例がある。

- Step 7 の `prior-fixes.sh after-fix` が、回し直すべきか（`next=`）を記録に残す。次の self-review の Step 1 が見直しの開始を記録する
- `git push` の前の PreToolUse hook（`hooks/scripts/unreviewed-fix-guard.sh`）が `prior-fixes.sh push-check` を呼び、回し直すべきなのに見直しが始まっていなければ push を止めて、`--since=<tree>` を付けた回し直しを案内する
- 同じ作業ツリーのまま push をもう一度実行すれば通す。回し直しの上限に達した回（`next=stop`）・記録が無い回・判定できない回・`--dry-run`・ブランチを消すだけの push は止めない

### commit 時のレビュー照合の記録（v2.172.0 / 実験）

commit の時点で、その内容が self-review を通ったかを照合する警告を入れたら、どれだけ鳴るかを測るための記録（GitHub issue #429）。止めない・警告しない・会話に何も注入しない。

- self-review の Step 1 が、レビューした内容の tree（追跡しているファイルの作業ツリー。`--staged` なら index）を作り、`review:completed` の `reviewed_tree` に載せる
- `git commit` の後の PostToolUse hook（`hooks/scripts/receipt-log.sh`）が、commit が変えたファイルごとに直近の self-review の tree と比べる。結果は `commit:receipt_checked`（`sha` と `checked` / `matched` / `would_fire` だけ）として `review:completed` と同じ events.jsonl に書く。照合は hook の入力の `cwd`（Claude が commit した作業ツリー。worktree のセッションでは worktree）で行う。メインのチェックアウトに `.claude/` が無い repo・merge の commit・空の commit には書かない
- 集計は `scripts/receipt-report.sh`。区分ごとの件数と「鳴るはずだった」割合を出す。self-review の Step 7 の修正（publish の後に直す）・`git add -p` での部分的な commit・pre-commit の formatter の書き換えは「レビューの後に変わった」に入る。誤って鳴る側の候補はそこから読む。一致しないファイルをどのレビューでも見ていない commit は「レビューの記録が無い」に入る（レビューを飛ばした commit の候補）。見ていたかは、レビューの tree でそのファイルが commit の親と違うかで決める

```bash
bash <plugin>/scripts/receipt-report.sh                      # 全期間
bash <plugin>/scripts/receipt-report.sh --since 2026-12-06   # その日（UTC）以降
bash <plugin>/scripts/receipt-report.sh --logs a.jsonl b.jsonl   # 複数のログを合算（sha で重複を除く）
bash <plugin>/scripts/receipt-report.sh --json               # 機械可読
```

同一 diff への二重レビュー（self-review 直後に PR レビューを回す等）は `scripts/detect-recent-review.sh` が diff の内容ダイジェスト（同じ skill の再実行で一致）と変更ファイルの集合（skill を跨いでも一致するが、中身が同じとは限らない）で突合し、検出時に一致の強さに応じた文で続行可否を確認する。同じ skill の回し直しで中身が変わった（ファイル集合だけが一致した）回は重複と見なさず、確認を出さない。

# bdd-spec

BDD spec 駆動の scaffold プラグイン。user story ディレクトリ + epic / spec 2 ファイル粒度 + BDD 階層化 + 同値分割表テンプレを生成し、埋めた spec を静的レビューし、Vitest のテストに写す。

## 使い方

```
/bdd-spec-create                                                    # 対話ヒアリング
/bdd-spec-create role=契約管理者 want=契約書を一括承認 why=月末処理短縮   # 非対話（ヒアリング skip）
```

ヒアリングで `{role}` / `{want}` / `{why}` を入力すると（または上の key=value で渡すと）、以下が生成される:

```
features/
  Userは、{role}として、{want}したい/       # 日本語パス（短縮モードあり）
    epic.md                                  # Why/What（散文、〜2KB）
    spec.md                                  # BDD Feature/Scenario/Examples + 同値分割表
```

## ディレクトリ命名

デフォルトは **日本語フルパス**（`ls features/` で機能カタログになる）。
Windows MAX_PATH や CI 環境向けに **短縮モード**を切り替え可能:

```json
// .claude/bdd-spec.json
{
  "shortPath": true,
  "featuresDir": "features",
  "language": "ja"
}
```

`featuresDir` は spec の配置先（既定 `features`）、`language` は生成言語（既定 `ja`）。

- `shortPath: false`（デフォルト）: `features/Userは、{role}として、{want}したい/`
- `shortPath: true`: `features/{role}-{verb}-{object}/`

詳細は `skills/create-spec/references/story-naming.md` を参照。

## ファイル構造

| ファイル | 役割 | 想定サイズ |
|---|---|---|
| `features/{story}/epic.md` | Why / What を散文で記述 | 〜2KB |
| `features/{story}/spec.md` | BDD Feature / Scenario / Examples / 同値分割表 | 〜13KB |
| `features/all_spec.md` | **用語 SSoT**（全ストーリー横断） | プロジェクトに 1 つ |
| `features/common_spec.md` | 共通仕様（権限・閾値・エラーメッセージのデフォルト） | プロジェクトに 1 つ |

## BDD 階層

```
features/
├ all_spec.md          # Layer 1: 用語 SSoT（別名禁止メタルール込み）
├ common_spec.md       # Layer 2: 横断 Background / 共通閾値
└ {story}/
    ├ epic.md          # Why/What
    └ spec.md          # Layer 3: Feature / Scenario
                       # Layer 4: #### Examples テーブル + 同値分割表
```

## 品質検証

scaffold した spec を埋めた後、`bdd-spec-evaluate` で 5 観点の静的レビューをかけられる:

```
/bdd-spec-evaluate                          # features/*/spec.md を選択して評価
/bdd-spec-evaluate features/{story}/spec.md # 対象を明示
/bdd-spec-evaluate spec=features/{story}/spec.md --embed  # 他プラグインからの非対話委譲（feature-dev Phase 1.4）
```

- **Gherkin 構文妥当性**（機械・ファネル第 1 段）: Feature / Scenario の Given-When-Then 構造・Scenario Outline の Examples・プレースホルダ対応
- **粒度一貫性**（意味）: When の単一アクション性・Then が実装詳細に踏み込んでいないか・1 Scenario 1 振る舞い
- **網羅性**: 同値分割表 ⇔ Scenario の**双方向トレース**（表にあるのに未カバーの同値クラス / 表にない orphan scenario を検出）
- **トレーサビリティ**: epic の AC ⇔ Scenario のリンク解決・未カバー AC の検出・Why が Scenario 群で満たされるか
- **遷移カバレッジ**（stateful のみ・dormant）: 状態遷移表 ⇔ Scenario の**双方向トレース**（未カバー辺 / orphan transition を検出）。アプリのワークフローを FSM とみなし巡回辺（差し戻し・再編集・リトライ）の網羅を辺カバレッジで検証。状態遷移表が無ければ発火しない

severity（🔴/🟡/🔵）× confidence（機械判定は 100、意味判断は不確実性に応じて）でフィルタし、修正は confidence 100 の機械確定分のみ承認後に自動化する（over-correction 抑制）。

## テストへの変換

evaluate を通した spec を、`bdd-spec-to-test` で Vitest のテストに写せる:

```
/bdd-spec-to-test spec=features/{story}/spec.md                          # 出力先は既存のテストの置き方から決める
/bdd-spec-to-test spec=features/{story}/spec.md out=lib/foo.test.ts      # 出力先を明示
```

- **機械で写す部分**: Scenario → 番号付きの `describe`、Scenario Outline の Examples → 1 行 1 ケース、同値分割表の代表値と境界値 → ケースの値（境界は両側を spec の値で直書きし、実装の定数を import しない）。effort が low / medium なら各行を spec の値をラベルに入れた `it.todo` で起こし、high 以上ならテストデータと `it.each` にする
- **照合表**: Examples と同値分割表の全行に id を振り、移し先のケースがあるか・件数が合うかを出す。誤った実装でも通りうるデータ（恒等元・期待が一律・片側の境界など）も挙げる
- **人の判断が要る部分**: テストの層の割り当て・条件の文を入力に翻訳すること・片側しか無い境界・外部サービスの偽物と時計。effort が low / medium なら `it.todo` で残して一覧にし、high 以上なら実装を読んで本体まで書く
- 対象は Vitest だけ。`vitest` が依存に無ければテストのファイルは書かず、照合表と骨格の案だけを出す。テストは実行しない

## スコープ

### v0.1.0 (Phase 1)

- ✅ `bdd-spec-create` で user story dir + epic.md + spec.md scaffold
- ✅ `all_spec.md` / `common_spec.md` テンプレ提供
- ✅ 短縮モード切替

### v0.2.0 (Phase 2)

- ✅ `bdd-spec-evaluate` で BDD 構文 / 粒度 / 網羅性 / トレーサビリティの 4 観点静的レビュー
- ✅ 同値分割表 ↔ Scenario の双方向 trace 検証

### v0.3.0 (Phase 3)

- ✅ `bdd-spec-evaluate` に遷移カバレッジ観点（第 5 観点）を追加。状態遷移表 ⇔ Scenario の双方向トレース（stateful spec のみ dormant 発火）
- ✅ アプリのワークフローを DAG ではなく巡回する FSM としてモデル化し、巡回辺の網羅を辺カバレッジで検証（グラフは Scenario の「カバーする辺」注記から再構成し別管理しない）

### v0.4.0 (Phase 4)

- ✅ `bdd-spec-to-test` で、埋めた spec から Vitest のテストと照合表を起こす（Scenario → describe・Examples → 1 行 1 ケース・同値分割表 → ケースの値）

テストのファイルは起こすが、実行はしない。Playwright の E2E・Next.js 固有の層（Server Component / Route Handler / Server Actions）のテスト戦略・React Testing Library による画面のテストはスコープ外。

## 既存 plugin との関係

- `feature-dev` から `Skill bdd-spec:create-spec`（Phase 1.3 scaffold）と `Skill bdd-spec:evaluate-spec`（Phase 1.4 品質ゲート）の呼び出しを前提に API を安定化
- create-spec（Generator）と evaluate-spec（Evaluator）は責務分離。生成時の思い込みに引きずられず独立に穴を見つける設計
- spec-to-test は evaluate-spec を通した spec を前提にする。自分では evaluate-spec を呼ばず、scaffold 段階の spec は変換せずに案内する（判定は evaluate-spec の rubric と同じ）

## 構成

| 種別 | 名前 | 説明 |
|------|------|------|
| コマンド | `/bdd-spec-create` | user story dir + epic/spec scaffold |
| コマンド | `/bdd-spec-evaluate` | 埋めた spec を 5 観点で静的レビュー |
| コマンド | `/bdd-spec-to-test` | 埋めた spec から Vitest のテストと照合表を起こす |
| スキル | `create-spec` | scaffold ロジック + template 流し込み |
| スキル | `evaluate-spec` | 5 観点評価（構文/粒度/網羅性/トレーサビリティ/遷移カバレッジ） |
| スキル | `spec-to-test` | spec → Vitest の変換（機械で写す部分 + effort に応じた人の判断の部分）と照合表 |

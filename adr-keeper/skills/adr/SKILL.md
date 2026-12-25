---
name: adr
description: >
  Architecture Decision Record (ADR) を append-only で蓄積し、設計判断の WHY を記録する。
  YYYYMMDDhhmmss 秒精度のファイル名で命名し、適用方法 (Enforcement) セクションを必須化して死に文書化を防ぐ。
  supersede 時は新規作成 + 旧 ADR の 4 フィールド更新（status / phase / superseded-by / last-validated）を機械的に踏ませて整合漏れを防ぐ。
  トリガー: 「ADR作成」「設計判断記録」「アーキテクチャ決定記録」「ADR supersede」「ADR一覧」
  「決定の理由を残す」「/adr」「architecture decision record」
effort: medium
allowed-tools:
  - Read
  - Write
  - Edit
  - Glob
  - Bash
  - AskUserQuestion
---

# ADR

Architecture Decision Record (ADR) を append-only で蓄積するスキル。設計判断の **WHY** を記録し、supersede 時の整合を機械的に担保する。

詳細は `references/` を参照:

- `references/template.md` — ADR 本文テンプレ + frontmatter 雛形（プレースホルダ方式）
- `references/naming.md` — 命名規約（秒精度 timestamp / kebab / 衝突回避の理由）
- `references/examples.md` — 良い ADR の記入例

---

## Phase 0: 保存先確認

1. `.claude/adr/` の存在を確認（Glob または Bash の `test -d`）
2. 不在なら Bash で作成:
   ```bash
   mkdir -p .claude/adr
   ```
3. ADR は **committed 前提**（プロジェクトローカルに永続化）

---

## Phase 1: サブコマンド判定

引数を解析して 3 つのモードに振り分ける:

| サブコマンド | 引数 | 遷移先 |
|---|---|---|
| `list`（または未指定） | - | Phase 2 |
| `new` | `<title>` | Phase 3 |
| `supersede` | `<old-id> <new-title>` | Phase 4 |

`new` / `supersede` で title が未指定なら、会話文脈から決定を推定し、確定できなければユーザーに 1 度だけ確認する。

**別のスキルの手順の途中から呼ばれた回は、どのモードでも、結果を出した後に同じターンのまま呼び出し元の次の手順へ進む**（一覧が 0 件の回、「記録しない」「中止」が選ばれた回も同じ）。design-doc の Phase 6 なら、残りの候補の ADR を作り、id を doc の `adrs:` に書き足して完了報告まで進む。Skill tool で呼ばれたスキルは呼び出し元と同じ会話の中で動くので、結果だけ書いて止まると呼び出し元の残りの手順が実行されない（GitHub issue #715）。単独で起動した回は、結果を出して終える。

---

## Phase 2: list（一覧表示）

1. `.claude/adr/*.md` を Glob
2. **0 件** → 「ADR がまだありません」と報告して終了
3. 各ファイルの frontmatter を Read で解析し、`id` / `title` / `status` / `phase` / `last-validated` / `supersedes` / `superseded-by` を抽出
4. **id 降順**（新しい順）で表に整形:

```
## ADR 一覧（N 件）

| id | title | status | phase | last-validated | 置き換え |
|----|-------|--------|-------|----------------|----------|
| 20260529143012 | API バージョニング方針 | accepted | current | 2026-05-29 | ← 20260520091500 |
| 20260520091500 | 認証方式の選定 | superseded | superseded | 2026-05-29 | → 20260529143012 |
```

> 置き換えの列: `superseded-by` があれば `→ <id>`（置き換え先）、`supersedes` があれば `← <id>`（置き換え元。複数なら `, ` で並べる）。両方あれば `← <id> / → <id>` の順で並べ、どちらも無ければ `-`。値は引用符の有無（`"20261021140738"` と `20261021140738`）を区別せず id として読み、`null` と `[]` は無いものとして扱う。鎖をたどるときは `→` を追えば今の決定に着く

> id は `YYYYMMDDhhmmss`（T 区切りなし）。ファイル名の timestamp と同一値にする（`references/naming.md`）。

> title は `# ADR-<id>: <title>` の見出しから取得してもよい（frontmatter に title が無い場合）。

---

## Phase 3: new（新規作成）

**記録価値の 3 条件セルフチェック**（手順に入る前に自問する。ゲートの目的は ADR の希釈防止 — 些末な記録が混ざるほど、重要な ADR が読まれなくなる。**Phase 4 supersede からの呼び出しと、design-doc Phase 6 からの切り出しでは適用しない** — 前者は覆される決定が既に ADR として存在すること自体が 3 条件の充足を示し、後者は design doc の `[→ADR候補]` からユーザーが選んだ時点で選別が済んでいるため）:

1. **覆すコストが大きい** — 後からこの判断を変えるのに意味のある作業・調整が要る
2. **文脈なしでは不可解** — 将来の読者が「なぜこうしたのか」と疑問に思う
3. **実在したトレードオフの結果** — 本物の代替案があり、理由を持って選んだ

（3 条件は mattpocock/skills の domain-modeling「Offer ADRs sparingly」を翻案。Copyright (c) 2026 Matt Pocock / MIT License、許諾文は repo 直下の NOTICE）

3 つすべて YES なら黙って手順 1 へ進む。**1 つでも NO なら** AskUserQuestion で 1 回だけ確認する（再確認はしない。ユーザーが「記録する」を選んだらそれ以上異を唱えない）:
- question: "この判断は {満たさない条件} を満たさないように見えます。ADR として記録しますか？"
- header: "ADR ゲート"
- options:
  1. label: "記録しない (Recommended)" / description: "design doc の決定事項・knowledge・コミットメッセージ等の軽い置き場で足りる"
  2. label: "ADR として記録する" / description: "3 条件の判定に誤りがある、または記録する独自の理由がある"

1. **kebab タイトル生成**: `<title>` を小文字 kebab-case に変換（日本語タイトルは romaji 化せず、英語の要約 slug をユーザー意図から作る。語間はハイフン）
2. **ファイル名**: `<timestamp>-<kebab-title>.md`（保存先 `.claude/adr/`。`<timestamp>` は手順 7 で取る）
3. **id**: frontmatter の `id` は `<timestamp>` をそのまま使う（命名規約は `references/naming.md`）
4. **status 確定**: 会話文脈から決定済み（accepted）か検討中（proposed）かが自明ならそれを使う。曖昧なら **AskUserQuestion** で確認する:
   - question: "この ADR は決定済みですか、まだ検討中（提案）ですか？"
   - header: "ADR status"
   - options:
     1. label: "accepted（決定済み）" / description: "既に採用が決まった判断を記録する（既定。phase: current）"
     2. label: "proposed（提案）" / description: "まだ決定していない案を記録する（phase: current のまま、後で accepted に更新）"
5. `references/template.md` を Read し、以下を置換したうえで手順 6 のとおり本文を埋める:
   - `{ID}` → `<timestamp>`（手順 7 で取る値。frontmatter の id と H1 の 2 か所）
   - `{TITLE}` → `<title>`（原文ママ）
   - `{STATUS}` → 上記で確定した `accepted` / `proposed`
   - `{PHASE}` → `current`
   - `{TODAY}` → `date +%Y-%m-%d` の結果
   - `{SUPERSEDES}` → `[]`
   - `{SUPERSEDED_BY}` → `null`
   - `append_only: true` はテンプレの固定値（置換不要）。doc-freshness に stale 判定を免除させるマーカーとして必ず残す
6. **本文の節はすべて必須**: `references/template.md` のコンテキスト / 背景・決定・影響・適用方法・検討した代替案・関連。会話文脈から埋め、テンプレのコメントは本文に置き換える:
   - **適用方法 (Enforcement)**: 「この決定を lint / test / hook で機械強制できないか」を検討した結果を書く（できない場合はその理由）
   - **検討した代替案**: 採らなかった案と理由（new では 3 条件の 3 で確かめた代替案。supersede では覆される旧 ADR の決定も代替案に含める）。3 条件の 3 が NO のまま記録した場合は、実在の代替案が無いまま記録した旨を書く
   - **関連**: テンプレの 4 項目（ADR / Issue / design doc / knowledge）のラベル行は残す。確かめて無い項目は「なし」と書く。関連 ADR は `.claude/adr/*.md` の見出しから当たりを付ける
   - 文脈から埋められない節・項目は推測で埋めない。テンプレのコメントを残し、Phase 5 で未記入として挙げる（コメントが 1 つでも残る節は未記入）
7. **タイムスタンプを取って Write する**（必ず Bash で取る。擬似時刻を作らない）。取るのは **Write の直前** — 手順 4 の確認で待つ間に古くならないように。hook（adr-write-guard）が、現在時刻の 5 分前から 1 分後に入らない id と、テンプレの見出しの欠けた新規 ADR を止める:
   ```bash
   date +%Y%m%d%H%M%S
   ```
   取った値を `<timestamp>` としてファイル名・`{ID}` に入れ、`.claude/adr/<timestamp>-<kebab-title>.md` に Write する。hook に止められたら、表示された理由を直して `date` から取り直す（本文は書き直さず id とファイル名だけ差し替えてよい。取り直しても合わないときは、止めたメッセージにある hook 側の現在時刻を使う）

---

## Phase 4: supersede（置き換え）

旧 ADR を新 ADR で置き換える。「新規作成 + 旧 ADR の 4 フィールド更新（status / phase / superseded-by / last-validated）」を機械的に踏ませて漏れを防ぐのが核心。

1. **旧 ADR 特定**: `.claude/adr/*<old-id>*.md` を Glob。見つからなければ error として中止
2. **最終確認（AskUserQuestion）**: supersede は旧 ADR を superseded に落とす後戻りしにくい操作。誤った old-id 指定による別 ADR の巻き込みを防ぐため、特定した旧 ADR の id / title / 現 status を提示して実行可否を確認する:
   - question: 「ADR-<old-id>「<title>」（現 status: <status>）を superseded にして新 ADR で置き換えますか？」
   - header: 「supersede 確認」
   - options:
     1. label: 「supersede 実行 (Recommended)」 / description: 「旧 ADR を superseded に更新し、新 ADR を作成する」
     2. label: 「中止」 / description: 「何も変更しない（旧 ADR はそのまま残す）」
   - 「中止」が選ばれたら一切変更せず終了する
3. **新 ADR 作成**（Phase 3 と同手順）。ただし frontmatter の `supersedes` に `<old-id>` を入れる:
   - `{SUPERSEDES}` → `["<old-id>"]`
4. **旧 ADR を Edit**（4 箇所）:
   - `status:` → `superseded`
   - `phase:` → `superseded`
   - `superseded-by:` → `<new-id>`（新 ADR の timestamp）
   - `last-validated:` → 本日（`date +%Y-%m-%d`）
5. **両方を Read で確認**: 新 ADR の `supersedes` と旧 ADR の `superseded-by` が相互参照になっていることを検証
6. 結果を報告（例: 「旧 ADR-20260520091500 を superseded、新 ADR-20260529143012 を作成」）

> supersede は append-only 原則を守る: 旧 ADR は **削除しない**。履歴として残し、phase/status のみ更新する。

---

## Phase 5: 完了報告

```
✅ ADR <id> を作成しました

📄 .claude/adr/<timestamp>-<kebab-title>.md
  id: <timestamp>
  status: accepted
  phase: current

未記入の節（すべて必須）:
- 「## <節名>」: <埋めるのに何が要るか>
```

未記入の節が無ければ「未記入の節」のブロックごと省く。

supersede 時は旧 ADR の更新結果も併記する。報告の後の進み方は Phase 1 の末尾に従う。

---

## 処理フロー

```
1. Phase 0: .claude/adr/ 存在確認（無ければ mkdir）
2. Phase 1: サブコマンド判定（list / new / supersede）
3. Phase 2: list → frontmatter 解析 → id 降順の表
4. Phase 3: new → 記録価値 3 条件ゲート（supersede 経由は除外）→ kebab → template の本文を文脈で埋める（埋められない節は推測で埋めない）→ 直前に date +%Y%m%d%H%M%S → Write（hook が id・見出しを検査）
5. Phase 4: supersede → 新 ADR 作成 + 旧 ADR 4 フィールド更新 + 相互参照確認
6. Phase 5: 完了報告（未記入の節があれば挙げる）
```

---

## 注意事項

- **タイムスタンプは必ず Bash で取得**: Claude が擬似乱数 / 時刻を作らず `date +%Y%m%d%H%M%S` を実行する。秒精度でファイル名衝突を回避（`references/naming.md`）
- **適用方法 (Enforcement) セクション必須**: ADR の死に文書化を防ぐため、「lint / test / hook で機械強制できないか」を必ず検討させる欄を設ける。決定的検証で守れる決定はそちらに昇格させる
- **append-only 原則**: supersede 時も旧 ADR を削除しない。status / phase を `superseded` に更新して履歴として残す
- **doc-freshness との住み分け**: adr-keeper は ADR の作成・命名・supersede 整合のみ担当。鮮度 lint（last-validated stale 判定）は doc-freshness が `.claude/adr/` を走査して担う。frontmatter（`last-validated` / `phase`）を共通化しているので連携可能。ただし ADR は append-only 履歴文書のため `phase: current` の stale 閾値を当てると閾値経過後から恒常 stale になる。これを避けるためテンプレに `append_only: true` を付け、doc-freshness 側で stale 判定を免除させる（doc-freshness v0.2.0+）
- **status と phase の対応**: `accepted` → `phase: current`、`superseded` → `phase: superseded`。`proposed`（未決定）も許容するが、ADR は通常「決定済み」を記録するため既定は `accepted`

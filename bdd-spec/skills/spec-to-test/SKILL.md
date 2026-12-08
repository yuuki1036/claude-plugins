---
name: spec-to-test
description: >
  埋めた BDD spec（spec.md）から Vitest のテストを起こす。Scenario → describe、Examples の行と同値分割表の代表値・境界値 → ケース
  （low / medium は it.todo、high 以上は it.each とテストデータ）に写し、照合表と人の判断が要る項目の一覧を出す。
  トリガー: 「spec からテストを起こす」「spec.md をテストに変換」「Examples を it.each に」「BDD spec からテスト」「/bdd-spec-to-test」
allowed-tools:
  - Read
  - Write
  - Glob
  - Grep
  - AskUserQuestion
---

# Spec to Test

`create-spec` で作り、`evaluate-spec` を通した spec.md を、Vitest のテストに写すスキル。**spec を写す場であって、spec を直す場ではない**。spec の値を正とし、境界の数値は spec から直書きする（実装の定数を import しない）。spec の穴や実装との食い違いは、直さずに一覧に挙げる。

## いつ使う / いつ使わない

| 状況 | 使うもの |
|------|---------|
| 埋めた spec.md からテストを起こす | **spec-to-test**（本スキル） |
| spec.md の品質（構文・網羅性・トレーサビリティ）を検証する | `evaluate-spec` |
| user story を新規に scaffold する | `create-spec` |
| Playwright の E2E・Next.js 固有の層（Server Component / Route Handler / Server Actions）のテスト戦略・React Testing Library による画面のテスト | 範囲外 |
| Vitest 以外のランナー（Jest・pytest など） | テストのファイルは書かない。照合表と骨格の案だけを出す |

## 参照する規範（references）

- `${CLAUDE_SKILL_DIR}/references/conversion-rules.md` — 変換規則の表（正本）。**Phase 1 に入ったら最初に Read する（effort によらず必須。id の振り方と構造の破れの種類もここにある）**。high 以上では Phase 3 の判断もこのファイルの「人の判断が要る部分」に従う

## コスト×精度パイプライン設計（採用/不採用）

ルート CLAUDE.md「コスト×精度パイプライン設計指針」の 10 原則のうち **採用: 1（ファネル = 機械で変換する部分を先に済ませ、人の判断が要る部分は high 以上だけで取り組む）/ 3（段階予算 = `${CLAUDE_EFFORT}` で「骨格と照合表」か「条件の翻訳まで」かを決める）/ 8（外部オラクル + fail-closed = 件数は id を Grep で数えて照合する。翻訳できない行は推測で埋めず `it.todo` に倒す。vitest が無ければテストのファイルを書かない。テストは実行せず、実行コマンドは次の一手で示す）/ 10（確信度フィールド化 = 推測を含む翻訳と弱いデータの疑いは、人の判断の一覧に送る）**。**捨てた**: 2（出力はテストのファイルで、指摘の採否を決める場ではない）、4・5・7・9（agent を起動しない単一コンテキストの変換）、6（変換は単発で蓄積しない）。

---

## Phase 0: 対象と出力先を決める

1. `.claude/bdd-spec.json` を Read する（無ければ既定）。`featuresDir`（既定 `features`）を得る
2. 対象の spec を決める
   - `spec=<path>` があればそれを使う。story ディレクトリなら配下の `spec.md`
   - 無ければ `{featuresDir}/*/spec.md` を Glob する。1 件なら自動で選ぶ。複数なら AskUserQuestion で選ばせる（`phase: current` を優先し最新を先頭に `(Recommended)`）。0 件なら「変換する spec.md がありません。/bdd-spec-create で作成してください」と案内して終わる
   - spec は gitignore されていることがあるので、Glob で見つからなくてもパスを渡されたら Read で確かめる
3. spec.md を Read する。Background が `common_spec.md` の閾値を参照していれば、それも Read する
4. **scaffold ゲート**: `${CLAUDE_PLUGIN_ROOT}/skills/evaluate-spec/references/evaluation-rubric.md` の「scaffold 状態の扱い」の判定に当たれば、変換せずに「spec を埋めて /bdd-spec-evaluate を通してから実行してください」と案内して終わる（判定の文言はこのファイルに写さず、evaluate-spec と同じ判定を使う）
5. **出力先を決める**: `out=<path>` があればそれを使う。無ければ既存の `*.test.ts` / `*.spec.ts`（`node_modules` を除く）の置き方と、vitest の設定ファイルの `include` を見て決める（後から直せる値なので聞かない）。Phase 3 で層ごとにファイルを分けたときは、同じディレクトリに `<基本名>.<層>.test.ts` で置く。決めた根拠を 1 行、Phase 5 の報告に残す
6. **ランナーを判定する**: 出力先のディレクトリから repo 直下まで `package.json` を上へ辿り、どれかの `dependencies` / `devDependencies` に `vitest` があれば Vitest とする（workspace のルートに置く形も拾う）。どこにも無ければ **案のみ** にする（Phase 4 で Write しない）
7. 案のみでなく、出力先にファイルが既にあれば、AskUserQuestion で確かめる（上書き / 別名で作る / 中止）

**完了基準**: spec のパス・出力先（または「案のみ」）・ランナーの判定の 3 つが値として決まっている。

## Phase 1: spec を分解する（機械）

**入ったら最初に `${CLAUDE_SKILL_DIR}/references/conversion-rules.md` を Read する。**

1. Scenario を全部挙げる（番号・題・Outline か単独か）
2. Examples の各行に `S{n}-E{m}`、同値分割表の各行に上から `EQ{k}` の id を振る（振り方は conversion-rules.md の「id の付け方」）
3. Examples の列を、条件（Given / When に出る `<placeholder>`）・期待（Then に出るもの）・因子（ラベルの手がかり）に分ける
4. J9 に当たる構造の破れは、変換を止めずに人の判断の一覧へ「spec の穴」として積む

**完了基準**: Scenario 数・Scenario ごとの Examples の行数・同値分割表の行数が数値で出ていて、すべての行に id がある。

## Phase 2: 機械で変換する（全 effort）

1. 「機械で変換する部分」の M1〜M6 で、`describe` の骨格を作る。low / medium は行ごとの `it.todo` で、spec の値（条件・期待・境界値）はラベルに入れる。high 以上はテストデータを作り、ケースのデータに `id` を持たせる。どちらもラベルの先頭を `[S2-E3]` の形にする
2. 代表値が Examples のどの行にも出ない同値分割表の行は、カバー Scenario の `describe` に `[EQk]` のケースとして起こす
3. 「弱いデータの型」を Examples と同値分割表の全行に当てる
4. low / medium は全行を `it.todo("[S2-E3] …")` で残す。high 以上はここで `it.todo` を作らず、Phase 3 で翻訳が決まらなかった行をデータから外して `it.todo` に移す

**完了基準**: Phase 1 のすべての id に、移し先のケースか「起こさない理由」がある。

## Phase 3: 人の判断が要る部分（high 以上）

low / medium では本 Phase を飛ばし、`it.todo` の各行を人の判断の一覧へ「条件の翻訳」として送る。

- `high`: 実装を Grep / Read し、conversion-rules.md の J1〜J5 を行う。決まった行はテストデータのまま本体を書き、決まらなかった行はデータから外して `it.todo` に移す（Phase 2 の 4）。推測を含む翻訳は、本体を書いたうえで一覧にも載せる。弱いデータは、ありそうな誤った実装でも通るかまで確かめる
- `xhigh` / `max`: 上に加えて J6（spec に無いテスト候補を番号の無い `describe` に `it.todo` で起こす）。spec の「関連」セクションにある依存 spec と `common_spec.md` の共通閾値も突き合わせる

**完了基準**: 残った `it.todo` と推測を含む翻訳が、すべて理由と一緒に一覧に載っている。

## Phase 4: 書き出しと照合（機械）

1. 案のみでなければ、出力先へ Write する。Phase 3 で層ごとに増えたファイルが既にあれば、Phase 0 の 7 と同じく AskUserQuestion で確かめてから書く
2. 書いたファイルで、conversion-rules.md の「id の付け方」の Grep の形で照合する
   - Examples: Scenario ごとに id の件数を数え、Phase 1 の行数と比べる。層を分けて同じ id を複数のファイルに置いたときは、ファイルごとに数えて比べる
   - 同値分割表: 件数は比べない。各行に移し先（その行の `EQ{k}` のケース、または代表値を写した Examples のケース）が 1 つ以上あるかを確かめる
   - 案のみの回は Write しないので、目で確かめて照合表に「目視」と書く
3. 食い違えば直してから Phase 5 に進む。これは id の数え合わせで、全体の見直しではない

**完了基準**: 照合表の件数の行がすべて一致している。一致しないものには理由が付いている。

## Phase 5: レポート

次の形式で出す。

```
## Spec to Test Report

**spec**: {spec のパス}
**出力**: {出力先 | 案のみ（理由: vitest が無い 等）}（出力先の決め方: {根拠 1 行}）
**effort**: {low/medium: 骨格と照合表 | high 以上: 条件の翻訳まで}
件数: Examples 計 X 行 / ケース計 Y（todo Z）/ 同値分割表 W 行中 移し先あり V

### 照合表 A: Scenario
| Scenario | 種別 | 移し先 describe | Examples の行数 | ケース数 | うち todo | 一致 | 起こさない理由 |

### 照合表 B: Examples の行
| id | 条件（要約） | 期待 | 因子 | 移し先ケースのラベル | 状態（本体 / todo / 起こさない） | 弁別の疑い |

### 照合表 C: 同値分割表の行
| id | 因子 | 同値クラス | 代表値 | カバー Scenario | 移し先ケース | 境界の両側 | 状態 |

### 人の判断が要る項目
| # | 種別 | 対象（id / Scenario） | 何が決まっていないか | 今置いているもの（todo / 仮の入力 / 仮の値 / なし） | 見る場所（spec.md:行 / 実装 file:line） |

### 次の一手
- テストを走らせるコマンドの案（そのプロジェクトの vitest で出力先を指定する形）
- /bdd-spec-evaluate をまだ通していない、または spec の穴が 1 件以上あるなら、その案内
- spec を直す候補（弱いデータ・spec の穴・spec と実装の食い違い）
```

- 「境界の両側」には「両側あり / 片側のみ / 境界でない」のどれかを書く
- 人の判断の種別は conversion-rules.md の J1〜J10 の語だけを使う
- low / medium の回は「条件の翻訳まで要るなら effort を上げて再実行」と添える

**ここで終わり。**

---

## effort 適応

effort は command の本文が渡した値で引く（この SKILL.md は Read で読むので、本文の変数は展開されない）。値が空なら `medium` として扱う。

| effort | 構成 |
|---|---|
| `low` / `medium` | Phase 0・1・2・4・5。`describe` の骨格・件数の照合まで。ケースは spec の値をラベルに入れた `it.todo` で残し、テストデータは書かない。弱いデータは型の条件を機械的に当てるだけ。J7（spec の文面で分かる範囲）・J8・J9 を一覧に送る |
| `high` | 上に加えて Phase 3 の J1〜J5。条件を入力に翻訳して本体を書き、弱いデータは実装を読んで確かめる。片側の境界は J3 でもう一方を足す。実装を読んで見つけた J7（削除済みの機能）・J10 も一覧に送る |
| `xhigh` / `max` | 上に加えて J6（spec に無いテスト候補）と、依存 spec・共通閾値との突き合わせ |

## API（他のスキルから呼ぶとき）

| 引数 | 省略時 |
|---|---|
| `spec=<path>` | Phase 0 の 2 で選ぶ |
| `out=<path>` | Phase 0 の 5 で決める |

両方そろえば AskUserQuestion を出さずに実行する（出力先が既にある回だけ聞く）。

## 注意事項

- spec.md・epic.md・`common_spec.md` を書き換えない。直す候補は Phase 5 の一覧に挙げる
- テストは実行しない。走らせるコマンドは Phase 5 の次の一手で示す
- 弱いデータに当たった行も、テストのデータは spec の値のまま書く（件数の照合を保つ）。spec に無い値のケースを足してよいのは J3 だけ（id は conversion-rules.md の「id の付け方」）。層の重複・M5 のクラスごとの分割・M6 の両側は spec の行を写すもの、J6 は id を持たない `it.todo` で照合の外

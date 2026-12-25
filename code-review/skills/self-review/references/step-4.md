<!-- 正本依存（SSoT pin）。この Step の本文が要約している正本。正本が変わったら本ファイルへの伝播を確認して pin を書き換える。`--update-ssot-pins` は repo 全体の pin を一括で打ち直すので、全消費サイトを確認したときだけ使う -->
<!-- SSOT: code-review/references/orchestration-measurement.md#16 @c0d81d21 -->
### 4. 戻り値の写し替えとスコープの判定

**メインコンテキストで行う（agent を起動しない）。** 包む agent の JSON 配列を self-review の指摘の形に写し（単位 1）、仕様ソースがある回は Issue に記録された決定に照らして外す・下げる（単位 2）。仕様整合・コメント整合・規約整合の reviewer の出力は写さず Step 5 へ渡す（規約整合と `[読み戻し]` の指摘だけは 4.2 を通す）。

#### 4.1 写し替え（単位 1）

包む agent の `<!-- BUILTIN_REVIEW_JSON_START -->` と `<!-- BUILTIN_REVIEW_JSON_END -->` の間の配列を読み、1 要素（`file` / `line` / `summary` / `failure_scenario` / `severity`）ずつ次の表で写す。`severity` は大文字小文字と `-` / `_` の違いを同じ値とみなす（`Pre-existing` は `pre_existing`）:

| 組み込みの `severity` | 行き先 | severity / confidence | focus | 表示のカテゴリ |
|---|---|---|---|---|
| `important` | 本文 | CRITICAL / 90 | `builtin-review` | `[組み込み]` |
| `nit` | 本文 | MINOR / 80 | `builtin-review` | `[組み込み]` |
| `pre_existing` | Step 6 の「既存の問題」の節 | なし | なし | なし |
| 上のどれでもない・欠けている | 本文（安全側） | CRITICAL / 90 | `builtin-review` | `[組み込み]` |

- **報告の形**（Step 6 の定型の 2 行形。番号は仕様整合・コメント整合・規約整合の指摘と通し）:

  ```
  N. [confidence: 90][severity: CRITICAL][組み込み] <summary>
     ファイル: <file>:<line>
     影響: <failure_scenario>
  ```

  `line` が無い要素は `ファイル: <file>` だけにする
- **FINDINGS_JSON**（Step 6.5）: `title` ← `summary`、`impact` ← `failure_scenario`、`focus` ← `builtin-review`、`file` と `line`（無ければ `0`）。`suggested_fix` は省く。仕様整合の指摘は今のまま `focus` が `spec-compliance`、コメント整合の指摘は `comment-accuracy`、規約整合の指摘は `claude-md-compliance`
- **`pre_existing` は数えない**: 報告件数・`pre_adjust_counts`・FINDINGS_JSON・`finding_ledger` に入れない。payload の `builtin_review.returned.pre_existing` にだけ数える（この diff より前からある問題で、Step 7 で直す対象でも G-V ループの対象でもない）
- **重複**: 同じ `file:line` で要旨が同じ指摘が仕様整合と組み込みの両方にあれば、仕様整合の方を残し、`finding_ledger` の `agreement` を 2 にする（仕様の典拠を持つ側を残す）。コメント整合と組み込みの両方にあれば、**組み込みの方を残し**、`agreement` を 2 にする（GitHub issue #701）。コメント整合は仕様の典拠を持たないので、reviewer の方を残す理由が無い。組み込みの方を残せば、severity は組み込みから写した値のまま、4.2 のスコープの判定も通り、`focus` も回ごとに変わらない（feature-dev の G-V ループは `file:line:focus` で同じ指摘を見分ける）
- **規約整合との重複**（GitHub issue #774 / 2026-12-24 決定）: 規約整合と組み込みの両方にあれば、**規約整合の方を残す**（規約の行を引用しているので）。組み込みが `pre_existing` で返した箇所でも同じで、「既存の問題」の節には載せない。仕様整合と重なれば仕様整合の方を残し、理由に規約の `path:line` を足す。コメント整合と重なれば規約整合の方を残す
  - severity は高い方、confidence はその severity を付けた側の値を採る（軽い側に合わせると、重い指摘が報告の閾値を割って消える）。残した指摘は reviewer の指摘として全手順の加減算を通す。組み込みか仕様整合とまとめた指摘からは `[解釈が分かれる]` を外す（75 の上限が掛かり、相手が単独なら本文に出た指摘が消えるため）
  - `agreement` には、まとめた係の数を書く（組み込みも 1 と数える）
- **読み戻しの重複**（GitHub issue #709 / 2026-12-25 決定）: コメント整合の指摘のうち冒頭に `[読み戻し]` があるものは、上の「コメント整合と組み込み」ではなくこの項に従う。組み込みと重なれば **`[読み戻し]` の方を残す**（書く側と読む側の行を両方引用しているので）。組み込みが読む側の行に付けた指摘と、`pre_existing` で返した指摘も、同じ組なら重複とみなす。仕様整合と重なれば仕様整合の方を、規約整合と重なれば規約整合の方を残す
  - severity は高い方、confidence はその severity を付けた側の値を採る。severity が同じなら confidence は高い方を採る。組み込みとまとめた指摘からは、係が付けた `[unverified: <ライブラリ>]` を外す（75 の上限が掛かり、組み込みだけなら本文に出た指摘が消えるため）
  - `agreement` には、まとめた係の数を書く

#### 4.2 スコープの判定（単位 2）

**仕様ソースがある回だけ**行う（Step 2.1 の `spec_source` が `none` の回は、Step 6 に「スコープの判定: 仕様ソースなし」と書いて飛ばす）。オーケストレーター自身が Issue・session-context のスコープ外の記述と、記録された決定を読み、組み込みの指摘（4.1 で本文に写したもの）と規約整合・`[読み戻し]` の指摘を 1 件ずつ当てる:

- **外す**: Issue・session-context が「スコープ外」「別 Issue」「後の PR」と**明記している**事柄を求める指摘（典拠として Issue の `file:line` を添える）。外した指摘は本文から抜き、`finding_ledger` に `report: "withdrawn"` で残す
- **下げる**: diff の中の指摘でも、失敗の筋書きが Issue に記録された決定と矛盾して起きないことを Issue の `file:line` で示せるもの。`important` から写した指摘は MINOR / 80 に、`nit` から写した指摘は 🔁 付録へ移す。規約整合と `[読み戻し]` の指摘は MINOR / 80 にし、もともと MINOR なら 🔁 付録へ移す
- **直し残しと同じ問題を外す**（prior-fixes-guide.md の 1 節 / GitHub issue #755）: 見送った理由がまだ成り立つ直し残しと同じ問題を、組み込み・仕様整合・コメント整合・規約整合が指摘として返したら、上と同じに抜く。典拠は前回の理由で、仕様ソースの無い回も行う。組み込みの分は `excluded` に数える
- **典拠を示せない指摘は動かさない**（迷ったら残す）。推測で外すと、組み込みが見つけた本物のバグを報告から消す

外した・下げた指摘は、Step 6 の節「### 🚫 スコープで外した・下げた指摘」に 1 件 1 行で書く:

```
- <file>:<line> <summary> — 外した|下げた: <理由>（<Issue の file:line>）
```

この節に `[severity:` と `ファイル:` の字面を書かない（judge.py と feature-dev のパーサに指摘として拾われる。Step 7 の報告と同じ理由）。

#### 4.3 組み込みのレビューが失敗した回

Step 3 で起動し直しても `BUILTIN_REVIEW_STATUS` が `ok` にならなかった回:

- payload の `builtin_review` を `fired: false` にし、`skip_reason` に理由（`skill-error` / `unparsed` / agent がエラーで終わった回は `wrapper-failed`）を書く
- `missing_coverage` に `builtin-review` を記録し、レポートの「⚠️ 欠損観点」に理由を書く
- **総合判定は Needs work にする**（組み込みのレビューが失敗したので、指摘 0 件でも通してよいかを判定できない）

#### 4.4 payload に書く `builtin_review`

Step 6.4 の publish に渡す（意味の正本は orchestration-measurement.md `## 16`）:

```json
"builtin_review":{"fired":<bool>,"skip_reason":<"skill-error"|"unparsed"|"wrapper-failed"|"no-delta"|null>,
  "launched":<n>,"target":<"range"|"default"|"paths"|"none">,"pushed_skipped":<n>,
  "returned":{"important":<n>,"pre_existing":<n>,"nit":<n>},"excluded":<n>,"demoted":<n>}
```

- `launched` は包む agent を起動した回数（起動し直した回は 2。`no-delta` の回は 0）。`target` は最後に起動したときの mode（`paths` から既定に落とした回は `default`）。`pushed_skipped` は Step 2.3 で 0 として扱った回（組み込みを動かすモデルが Opus 5 でない回）と `range` / `paths` のまま終えた回は 0、それ以外は Step 2.3 の値
- `returned` は最後の `ok` の戻りの件数（4.1 の表の語彙の外は `important` に数える）。`excluded` / `demoted` は 4.2 で外した・下げた組み込みの指摘の件数（規約整合だけの指摘は数えない）
- 版マーカー（`gate_schema`）は publish が注入するので書かない（Step 6.4）

**次は Step 5**（SKILL.md に戻り、その見出しを見る）

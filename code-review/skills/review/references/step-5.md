<!-- 正本依存（SSoT pin）。この Step の本文が要約している正本。正本が変わったら本ファイルへの伝播を確認して pin を書き換える。`--update-ssot-pins` は repo 全体の pin を一括で打ち直すので、全消費サイトを確認したときだけ使う -->
<!-- SSOT: code-review/references/orchestration-measurement.md#16 @c0d81d21 -->
### 5. 戻り値の写し替え・スコープの判定・PR の会話との照合

**メインコンテキストで行う（agent を起動しない）。** 包む agent の JSON 配列を review の指摘の形に写し（5.1）、仕様ソースがある回は Issue に記録された決定に照らして外す・下げる（5.2）、PR の会話と過去のレビューに照らしてタグを付ける（5.4）。仕様整合・コメント整合・規約整合の reviewer の出力は写さず Step 6 へ渡す（規約整合と `[読み戻し]` の指摘だけは 5.2 を通す。PR の会話のタグは reviewer が自分で付ける / `pr-context-rules.md`）。

#### 5.1 写し替え

包む agent の `<!-- BUILTIN_REVIEW_JSON_START -->` と `<!-- BUILTIN_REVIEW_JSON_END -->` の間の配列を読み、1 要素（`file` / `line` / `summary` / `failure_scenario` / `severity`）ずつ次の表で写す。`severity` は大文字小文字と `-` / `_` の違いを同じ値とみなす（`Pre-existing` は `pre_existing`）。表は self-review の Step 4 の 4.1 と同じ:

| 組み込みの `severity` | 行き先 | severity / confidence | focus | 表示のカテゴリ |
|---|---|---|---|---|
| `important` | 本文 | CRITICAL / 90 | `builtin-review` | `[組み込み]` |
| `nit` | 本文 | MINOR / 80 | `builtin-review` | `[組み込み]` |
| `pre_existing` | Step 7 の「既存の問題」の節 | なし | なし | なし |
| 上のどれでもない・欠けている | 本文（安全側） | CRITICAL / 90 | `builtin-review` | `[組み込み]` |

- **報告の形**（Step 7 の定型。番号は仕様整合・コメント整合・規約整合の指摘と通し）:

  ```
  N. [confidence: 90][severity: CRITICAL][組み込み] <summary>
     ファイル: <file>:<line>
     影響: <failure_scenario>
  ```

  `line` が無い要素は `ファイル: <file>` だけにする。5.4 のタグは `[severity: ...]` の後・カテゴリの前に置く
- **`pre_existing` は数えない**: 報告件数・`pre_adjust_counts`・`finding_ledger` に入れない。payload の `builtin_review.returned.pre_existing` にだけ数える（この PR より前からある問題で、著者に直させる対象ではない）
- **重複**: 同じ `file:line` で要旨が同じ指摘が仕様整合と組み込みの両方にあれば、仕様整合の方を残し、`finding_ledger` の `agreement` を 2 にする（仕様の典拠を持つ側を残す）。コメント整合と組み込みの両方にあれば、組み込みの方を残し、`agreement` を 2 にする（コメント整合は仕様の典拠を持たない / GitHub issue #701）
- **規約整合との重複**（GitHub issue #774 / 2026-12-24 決定）: 規約整合と組み込みの両方にあれば、**規約整合の方を残す**（規約の行を引用しているので）。組み込みが `pre_existing` で返した箇所でも同じで、「既存の問題」の節には載せない。仕様整合と重なれば仕様整合の方を残し、理由に規約の `path:line` を足す。コメント整合と重なれば規約整合の方を残す
  - severity は高い方、confidence はその severity を付けた側の値を採る（軽い側に合わせると、重い指摘が報告の閾値を割って消える）。残した指摘は reviewer の指摘として全手順の加減算を通す。組み込みか仕様整合とまとめた指摘からは `[解釈が分かれる]` を外す（75 の上限が掛かり、相手が単独なら本文に出た指摘が消えるため）
  - `agreement` には、まとめた係の数を書く（組み込みも 1 と数える）
- **読み戻しの重複**（GitHub issue #709 / 2026-12-25 決定）: コメント整合の指摘のうち冒頭に `[読み戻し]` があるものは、上の「コメント整合と組み込み」ではなくこの項に従う。組み込みと重なれば **`[読み戻し]` の方を残す**（書く側と読む側の行を両方引用しているので）。組み込みが読む側の行に付けた指摘と、`pre_existing` で返した指摘も、同じ組なら重複とみなす。仕様整合と重なれば仕様整合の方を、規約整合と重なれば規約整合の方を残す
  - severity は高い方、confidence はその severity を付けた側の値を採る。severity が同じなら confidence は高い方を採る。組み込みとまとめた指摘からは、係が付けた `[unverified: <ライブラリ>]` を外す（75 の上限が掛かり、組み込みだけなら本文に出た指摘が消えるため）。`[unverified: HEAD 不一致]` は外さない
  - `agreement` には、まとめた係の数を書く

#### 5.2 スコープの判定

**仕様ソースがある回だけ**行う（Step 3 の 3.2 の `spec_source` が `none` の回と `emergency` の回は、Step 7 に「スコープの判定: 仕様ソースなし」と書いて飛ばす）。オーケストレーター自身が Issue・session-context・PR 本文のスコープ外の記述と、記録された決定を読み、組み込みの指摘（5.1 で本文に写したもの）と規約整合・`[読み戻し]` の指摘を 1 件ずつ当てる:

- **外す**: Issue・session-context が「スコープ外」「別 Issue」「後の PR」と**明記している**事柄を求める指摘（典拠として Issue の `file:line` を添える）。外した指摘は本文から抜き、`finding_ledger` に `report: "withdrawn"` で残す。PR 本文が明記している範囲外は、外さずに 5.4 の `[scope:out]` を付ける
- **下げる**: diff の中の指摘でも、失敗の筋書きが Issue に記録された決定と矛盾して起きないことを Issue の `file:line` で示せるもの。`important` から写した指摘は MINOR / 80 に、`nit` から写した指摘は 🔁 付録へ移す。規約整合と `[読み戻し]` の指摘は MINOR / 80 にし、もともと MINOR なら 🔁 付録へ移す
- **典拠を示せない指摘は動かさない**（迷ったら残す）。推測で外すと、組み込みが見つけた本物のバグを報告から消す

外した指摘と、`important` か、規約整合・`[読み戻し]` の MAJOR 以上から下げた指摘は、Step 7 の節「### 🚫 スコープで外した・下げた指摘」に 1 件 1 行で書く（`nit` と、もともと MINOR の規約整合・`[読み戻し]` の指摘から**下げた**ものはこの節に書かず、🔁 付録にだけ並べる / Step 6 の手順 6.5）（`- <file>:<line> <summary> — 外した|下げた: <理由>（<Issue の file:line>）`。この節に `[severity:` と `ファイル:` の字面を書かない）。

#### 5.3 組み込みのレビューが失敗した回

Step 4 で起動し直しても `BUILTIN_REVIEW_STATUS` が `ok` にならなかった回:

- payload の `builtin_review` を `fired: false` にし、`skip_reason` に理由（`skill-error` / `unparsed` / agent がエラーで終わった回は `wrapper-failed`）を書く
- `missing_coverage` に `builtin-review` を記録し、レポートの「⚠️ 欠損観点」に理由を書く
- **総合判定は Needs work にする**（組み込みのレビューが失敗したので、指摘 0 件でも通してよいかを判定できない）

#### 5.4 PR の会話・過去のレビューとの照合

組み込みには PR の会話が届かないので、5.1 で本文に写した組み込みの指摘（5.2 で外した指摘を除く）に、オーケストレーターがタグを付ける。読むのは Step 1 で Read した PR コンテキスト（`$PR_CTX_FILE`）と、Step 2 で `past_reviews_file` が出た回はそのファイル。検出ルールとタグの語彙は `${CLAUDE_PLUGIN_ROOT}/references/prompts/pr-context-rules.md` の表と同じ（reviewer に渡している規約をオーケストレーターも使う）:

| 状況 | 扱い |
|---|---|
| 行単位の review comment で既に指摘され、diff で修正済み | 本文から抜き、`finding_ledger` に `report: "withdrawn"` で残す |
| 行単位の review comment で既に指摘され、diff で未修正 | `[re-flag: @<既指摘者>]` |
| 返信チェーンで LGTM・resolved・解決済み等の同意がある | `[resolved: @<同意者>]` |
| PR 説明で著者が明示した意図と矛盾する | `[intent-conflict]` |
| PR 説明が「この PR ではやらない」「別 PR」と明記した範囲 | `[scope:out]` |

- 同じファイルの近傍の行（前後 5 行）で類似の指摘を探す。迷ったらタグを付けない（タグは Step 6 で confidence と severity を動かす）
- 過去のレビューは、同じ型の指摘が過去の merged PR で既に議論されていれば、Step 7 の「総括」に 1 行添えるだけにする（タグは付けない。読み方は `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「過去 PR の指摘」）
- `emergency` の回も行う（PR の会話は既に読んである）

#### 5.5 payload に書く `builtin_review`

締めフロー 4 の publish に渡す（意味の正本は orchestration-measurement.md `## 16`）:

```json
"builtin_review":{"fired":<bool>,"skip_reason":<"skill-error"|"unparsed"|"wrapper-failed"|null>,
  "launched":<n>,"target":"pr","pushed_skipped":0,
  "returned":{"important":<n>,"pre_existing":<n>,"nit":<n>},"excluded":<n>,"demoted":<n>}
```

- `launched` は包む agent を起動した回数（起動し直した回は 2）
- `returned` は最後の `ok` の戻りの件数（5.1 の表の語彙の外は `important` に数える）。`excluded` / `demoted` は 5.2 で外した・下げた組み込みの指摘の件数（規約整合だけの指摘は数えない。5.4 で抜いた修正済みの指摘も `excluded` に数えない）
- 版マーカー（`gate_schema`）は publish が注入するので書かない

**次は Step 6**（SKILL.md に戻り、その見出しを見る）

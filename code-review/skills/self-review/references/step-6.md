<!-- 正本依存（SSoT pin）。この Step の本文が要約している正本。正本が変わったら本ファイルへの伝播を確認して pin を書き換える。`--update-ssot-pins` は repo 全体の pin を一括で打ち直すので、全消費サイトを確認したときだけ使う -->
<!-- SSOT: code-review/references/triage-guide.md#3 @499b6809 -->
<!-- SSOT: code-review/references/scoring-guide.md#報告閾値を割った指摘の記録 @bc3dcb2c -->
<!-- SSOT: code-review/references/orchestration-measurement.md#16 @59967078 -->
### 6. レポート出力

**他 skill からオーケストレーションされても定型と publish は省かない**（GitHub issue #232）: feature-dev 等の親 skill が self-review を呼び、手順を親のコンテキストで回す場合でも、**下のテンプレートどおりのレポート → `mark t2` → 6.4 の publish** は self-review の手順として踏む（`--embed` の有無を問わない）。親の集約・要約はこの定型レポートを**出した後に**足すもので、置き換えない。publish を踏まずに Edit / Write / Skill / Agent を呼ぶと publish-guard hook（PreToolUse）が鳴る。

`missing_coverage` リストが空でない場合は「⚠️ 欠損観点」セクションを追加する（空なら省略）。**理由・補足はこのセクション本文に書き、payload の `missing_coverage` 配列には識別子のみを入れる**（語彙は orchestration-measurement.md `## 16`。自由文を入れると綴りが割れて集計不能になる）。

```
## セルフレビュー結果

**総合判定**: {Approve | Approve with nits | Needs work}（scoring-guide.md「レビュー結論（総合判定）」の表に従う。例外は `[BLOCKER]` の付いた直し残しがまだ残る回で、指摘が 0 件でも Needs work にする。コミット前ゲートとして「このままコミットしてよいか」の指針）
**総合評価**: X/10 点
**レビュー構成**: 組み込みのレビュー（/code-review high・{range: <base>...HEAD | 既定 | パス N 件}）+ 仕様整合 {1 体|なし} + コメント整合 {1 体|なし} + 規約整合 {1 体|なし} + コメント推敲 {1 体|なし} + Markdown 推敲 {1 体|なし}{`--focus` / `--exclude` に組み込みに効かない語彙内の値があった回は末尾に `（--focus / --exclude の <値> は組み込みのレビューには効かない）`}
**組み込みのレビュー**: {起動した回: `返った N 件（important a / pre_existing b / nit c）→ 外した x 件・下げた y 件`（仕様ソースが無い回は `→ スコープの判定: 仕様ソースなし`） | 起動しなかった回: `起動していない（<理由: delta が空 / 起動し直しても失敗（skill-error・unparsed・agent の失敗）>）`}（失敗した回は総合判定を Needs work にする。Step 4 の 4.3）
**範囲**: {`--since` を渡した回: `delta（N ファイル・M 行 / 起点 <tree の先頭 8 桁>）` | `diff 全体（<縮退の理由>）`。`--since` が無く Step 2.3 の `pushed_skipped` が 1 以上（0 として扱った回を除く）か `default_base_differs` が `0` 以外の回か `--staged` の回: `diff 全体`。どれでもない回はこの行を省く}{target を省いて組み込みを起動した回（`builtin_target_mode=default` か、Step 3 で `paths` から既定に落とした回）だけ、`pushed_skipped` が 1 以上（Step 2 で 0 として扱った回を除く）なら `。組み込みのレビュー: push 済みの N commit は見ていない` を、`default_base_differs` が `1` なら `。組み込みのレビュー: origin の既定ブランチからの差を見た（base と起点が違う）` を、`unknown` なら `。組み込みのレビュー: origin/HEAD が無く、組み込みが見た起点を確かめられない` を後ろに足す。`--since` の回に Step 3 で `paths` から既定に落とした回は、delta の記述を残して `。組み込みのレビュー: パスを渡せず既定の範囲で見た` を後ろに足す。`--staged` の回は `。組み込みのレビュー: staged 以外（未ステージ・コミット済み）も見た` を後ろに足す}（GitHub issue #313・#691。縮退の理由は `fallback=` の値を `--staged と併用` / `起点が tree の ID でない` / `起点の tree を引けない` / `--prior-findings を読めない` / `delta を取れない` / `PR のレビュー` と書く。呼び出し元はこの行の有無で code-review が `--since` を知る版かを見分ける）
**指摘件数**: BLOCKER N 件 / CRITICAL N 件 / MAJOR N 件 / MINOR N 件
**前回の指摘への修正**: {Step 1 で `## prior-fixes` が出た回: `N 箇所を確認対象に戻した（観点: <キー>, …）` | 出なかった回はこの行を省く}{4 列目に `直し残し:` のある行があれば、すぐ下に 1 問題 1 行で `- 直し残し: …` を足す。書式と分け方は prior-fixes-guide.md の 1 節（GitHub issue #755）}（GitHub issue #298。絞り込んだ回でも、前回の指摘で入れた修正を見たかが読み手に見えるように）
**仕様整合**: {spec-compliance を起動した回: `<仕様ソース>`（Issue / session-context / knowledge / `--spec` / repo の仕様書 N 件（diff が触った M 件））と照合し、仕様違反 N 件（うち文書への未反映 K 件） | 起動しなかった回: Step 2.1 の plan から写す — `spec_source	none` なら `仕様ソースなし`、`spec_source` の行を出さずに失敗した回は `判定できず（⚠️ 欠損観点）`、`--exclude` に `spec-compliance` がある回か `--focus` に無い回は `--focus / --exclude で対象外`、delta が空で前回の対象にも無い回は `delta が空・前回の対象なし`}（spec-compliance の結論を 1 行で。起動の有無が読み手に見えないと、指摘 0 件が「仕様どおり」と読まれる）
**コメント整合**: {comment-accuracy を起動した回: `コードとコメントの食い違い N 件・読み戻せない値 M 件（確かめた組 A / 確かめられない: <file:line>（理由））`（N と M は報告した件数、M は `[読み戻し]` の付いた指摘。A と理由は出力の `## write-readback` から写し、確かめられない組が無ければその部分を省く。`none` の回は後半を `読み戻し: 対象なし（<理由>）`、節が無い回は `読み戻し: 未確認（出力に節が無い）` にし、⚠️ 欠損観点に書いて `missing_coverage` に `comment-accuracy` を入れる） | 起動しなかった回: Step 2.2 の `skip_reason` から写す — `skip_reason` が空（Step 1 のスクリプトが失敗した回）なら `判定できず（⚠️ 欠損観点）`、`no-signal` なら `起動していない（コメントの変更も挙動の変更も無い。値を書く候補: 語の一覧に当たる行なし | <path>（採らなかった理由））`、`scope` なら `--focus / --exclude で対象外`、`no-delta` なら `delta が空・前回の対象なし`}（GitHub issue #701・#709。`no-signal` の回に `format-write-omitted` の行があれば、末尾に `候補のうち N ファイルは見ていない` を足す。コメント推敲は文面だけを見るので、食い違いを見たかはこの行で分かる）
**規約整合**: {書式は `rule-docs-guide.md` の 6 節。`skip_reason` が `scope` か `no-delta` か空なら、下の `rule` の有無によらず、その値の文を書く。`rule` も `unknown` も無かった回は、上から見て最初に当たった文を書く — `changed` に `削除` の行がある: `起動していない（この変更が規約の文書を消したか移した: <path>）` / `dropped` の行がある: `起動していない（CLAUDE.md が指す規約に、この変更と照合できるものが無い: <path>（<理由>））` / どちらも無い: `起動していない（CLAUDE.md が規約の文書を指していない）`、`skip_reason` が空の回は `判定できず（⚠️ 欠損観点）`、`scope` なら `--focus / --exclude で対象外`、`no-delta` なら `delta が空・前回の対象なし`}（GitHub issue #774）

### 🚨 BLOCKER 指摘

1. [confidence: 85][severity: BLOCKER][仕様整合] 受入条件「削除は管理者だけ」の権限チェックが無い
   ファイル: src/routes/item.ts:30
   影響: 一般ユーザーが他人の項目を消せる

### ⚠️ CRITICAL 指摘

2. [confidence: 90][severity: CRITICAL][組み込み] Missing null check
   ファイル: src/utils.ts:42
   影響: 特定入力で関数が落ちる

3. [confidence: 90][severity: CRITICAL][組み込み] 空文字の draft が numeric 列へ素通りする
   ファイル: src/repo.ts:88
   影響: 22P02 で INSERT が落ちる
   {組み込みの指摘は Step 4 の 4.1 の形で写す。番号は他の指摘と通し連番にする}

### 📋 MAJOR 指摘

4. [confidence: 95][severity: MAJOR][仕様整合] ...

### ✏️ コメント推敲（severity 対象外・Step 7 で comment-polish が全件適用する）
{Step 2 でコメント推敲の agent を起動した回は必ず見出しを出す（0 件なら「該当なし」。省略すると silent skip と区別できない）。起動しなかった回は見出しごと省略し、**Step 2.2 で起動すると決めたのに起動しなかった場合のみ** `comment-accuracy` を欠損観点に記録する（`skip_reason` が付く未起動は正常系。記録すると `missing_coverage` の偏り集計が潰れる）。掲載上限 10 件、超過分は末尾に「他 N 件」}

1. src/foo.ts:12 [不要]
   before: `// カウンタをインクリメント`
   after: (削除)
   理由: `count++` が自明でコードの同語反復
{タグは 2 種: `[不要]`=読み手に必要な情報を含まない / `[冗長]`=情報は必要だが表現が冗長。以降も同形式}

### 📝 Markdown 推敲（severity 対象外・Step 7 でメインが `[確実]` の分を Edit で適用する）
{見出しを出す・省く規則と 1 件の書式の正本は `md-polish-guide.md` の 4 節。起動した回は 0 件でも「該当なし」を出す。`no-md-prose` の回は見出しごと省く}

{決定系 doc の design-review 委譲を起動した回は、「🧭 決定の品質」の節を Step 6.4 の publish の後に足す（この位置には書かない。書式の正本は `design-review-guide.md` の 4 節）}

### 🗂 既存の問題（この diff より前からある問題・severity 対象外・Step 7 では直さない）
{組み込みが `pre_existing` で返した指摘を 1 件 1 行で並べる（Step 4 の 4.1）。番号も `ファイル:` も書かない（指摘として集計され、feature-dev のパーサにも拾われる）。0 件なら見出しごと省く}
- src/legacy.ts:120 タイムアウトの値を秒とミリ秒で取り違えている — 再試行が 1000 倍遅れる

### 🚫 スコープで外した・下げた指摘
{Step 4 の 4.2 で外した・下げた指摘を 1 件 1 行で並べる。`[severity:` と `ファイル:` の字面を書かない。0 件なら見出しごと省く}
- src/export.ts:44 CSV の列順が旧版と違う — 外した: Issue が CSV の互換を後の PR に回している（.claude/issues/x/ISSUE-12.md:31）

### ⚠️ 欠損観点（Agent 失敗による未カバー領域）
- builtin-review: 起動し直しても unparsed → 組み込みのレビューの指摘は 0 件ではなく未検査（総合判定は Needs work）
- spec-compliance: agent がエラーで終了 → 仕様との食い違いは未検査
- comment-accuracy: agent がエラーで終了 → コードとコメントの食い違いと、書いた値の読み戻しは未検査
- comment-accuracy: 出力に `## write-readback` の節が無い → 書いた値の読み戻しは未確認
- claude-md-compliance: 規約の文書の抽出に失敗（<理由>） → CLAUDE.md が指す規約との食い違いは未検査

### 🔎 閾値未満の候補
{**報告が 4 バケツすべて 0 件 かつ `below_threshold_counts` の合計が 1 件以上の回だけ出す**（それ以外は見出しごと省略）。件数だけ返った閾値未満は 🔁 付録に載らないので、この 1 行が無いと「何も見つからなかった回」と区別がつかない → scoring-guide.md `### 閾値未満の件数通知`}
- 報告閾値 {実効 `review_severity_threshold`} 未満の候補が N 件あります（CRITICAL a / MAJOR b / MINOR c。本文は reviewer が書いていないため省略）。見る場合は `review_severity_threshold` を下げて再実行してください

### 🔁 報告閾値を割った指摘（参考・人間が覆せる）
{reviewer が `#### 指摘事項` に列挙した指摘が報告マトリクスを通過しなかった場合に載る（総括・related-observations の記述からは起こさない）。**経路（加減算 / 最初から閾値未満 / Step 4 の 4.2 でスコープにより下げた指摘）を問わず記録し、severity 別の扱いは正本に従う** → scoring-guide.md `## 報告閾値を割った指摘の記録`。0 件なら省略}
- [調整前: confidence XX / severity MAJOR] xxx の指摘
  ファイル: path/to/file:行番号
  脱落理由: <加減算: 規則名> — confidence XX → YY ／ <調整なし: reviewer の値のまま閾値未満> ／ <スコープ: Issue の決定と矛盾して起きない（Issue の file:line）>
  ※ 判断が誤りと思えばこの指摘は有効。再評価してよい
  ※ 推奨: <見送るのが惜しい理由。修正コストが小さい項目にだけ付ける。閾値を割った理由は上の欄にあるので繰り返さない>

### 総括
- 変更の概要
- コミット前に修正すべき項目（特に BLOCKER）
- 確認推奨の観点
```

**レポートを出力した直後に fleet 区間の終了マーカーを記録する**（Step 7 の修正作業と、直し方が決まらない指摘への応答待ちを混ぜないため。orchestration-measurement.md `## 14`。`TS_FILE` は Step 1 と同じ導出式）:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" mark t2
```

> **「レポート出力 → `mark t2` → 6.4 の publish」は不可分の締めで、Step 6 はここまで**（GitHub issue #133）。番号は分かれているが 6.4 は独立した任意ステップではない。**publish を踏む前に Step 7（指摘の修正）へ進まないこと** — publish は副作用のみで標準出力に何も足さないため、**脱落しても実行中は誰も気づかない**（実測: MAJOR 4 件を報告して全件修正した回が丸ごと欠測になった）。Step 7 は聞かずにすぐ修正へ入るので、どの回でも落ちやすい。

**次は Step 6.4**（SKILL.md に戻り、その見出しを見る）

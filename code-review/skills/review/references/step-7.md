<!-- 正本依存（SSoT pin）。この Step の本文が要約している正本。正本が変わったら本ファイルへの伝播を確認して pin を書き換える。`--update-ssot-pins` は repo 全体の pin を一括で打ち直すので、全消費サイトを確認したときだけ使う -->
<!-- SSOT: code-review/references/triage-guide.md#3 @1b6e6e1b -->
<!-- SSOT: code-review/references/orchestration-measurement.md#16 @f9db4e7a -->
<!-- SSOT: code-review/references/scoring-guide.md#報告閾値を割った指摘の記録 @d14da2be -->
### 7. レポート出力

**決定系 doc の design-review の行を点検する（レポートを出す前 / 必須 / GitHub issue #607）**: ダイジェストの `## decision-docs` に doc の行（`<数>\t<path>`）があるのに、Step 3 の構成表に `design-review` の行が無ければ、レポートを出さずにここで止まる。`design-review-guide.md` の 1 節で起動するかを決め、構成表を出し直してからレポートへ進む。行は起動しない回にも要る（起動しない理由を書く）。行が無いと、design-review を呼ぶ予定があるかをレポートから読めない。

`missing_coverage` リストが空でない場合は「⚠️ 欠損観点」セクションを追加する（空なら省略）。**理由・補足はこのセクション本文に書き、payload の `missing_coverage` 配列には識別子のみを入れる**（語彙は orchestration-measurement.md `## 16`。自由文を入れると綴りが割れて集計不能になる）。

```
## レビュー結果

{emergency モード時のみ先頭に: **⚠️ 緊急レビュー（最小構成）: マージ後に通常の /review を必ず実施すること**}

**[mode: {default|emergency}, size: {small|medium|large} (core N files / N lines)]**

**総合判定**: {Approve | Approve with nits | Needs work}（scoring-guide.md「レビュー結論（総合判定）」の表に従って決定）
**総合評価**: X/10 点
**レビュー構成**: 組み込みのレビュー（/code-review high・target PR #<PR番号>）+ 仕様整合 {1 体|なし} + コメント整合 {1 体|なし} + 規約整合 {1 体|なし}
**組み込みのレビュー**: {`返った N 件（important a / pre_existing b / nit c）→ 外した x 件・下げた y 件`（仕様ソースが無い回は `→ スコープの判定: 仕様ソースなし`）。PR の会話で修正済みと分かって抜いた指摘があれば `・修正済み z 件` を足す | 失敗した回: `起動し直しても失敗（skill-error・unparsed・agent の失敗）`}（失敗した回は総合判定を Needs work にする。Step 5 の 5.3）
**指摘件数**: BLOCKER N 件 / CRITICAL N 件 / MAJOR N 件 / MINOR N 件
**仕様整合**: {spec-compliance を起動した回: `<仕様ソース>`（Issue / session-context / knowledge / PR に紐づく Issue / repo の仕様書 N 件（diff が触った M 件））と照合し、仕様違反 N 件（うち文書への未反映 K 件） | 起動しなかった回: `仕様ソースなし`（Step 3 の plan の `spec_source	none`）、`判定できず（⚠️ 欠損観点）`（plan が `spec_source` の行を出さずに失敗した回）、`緊急レビューのため未起動` のどれか}（spec-compliance の結論を 1 行で。起動の有無が読み手に見えないと、指摘 0 件が「仕様どおり」と読まれる）
**コメント整合**: {comment-accuracy を起動した回: `コードとコメントの食い違い N 件・読み戻せない値 M 件（確かめた組 A / 確かめられない: <file:line>（理由））`（N と M は報告した件数、M は `[読み戻し]` の付いた指摘。A と理由は出力の `## write-readback` から写し、確かめられない組が無ければその部分を省く。`none` の回は後半を `読み戻し: 対象なし（<理由>）`、節が無い回は `読み戻し: 未確認（出力に節が無い）` にし、⚠️ 欠損観点に書いて `missing_coverage` に `comment-accuracy` を入れる） | 起動しなかった回: Step 3 の `skip_reason` から写す — `skip_reason` が空（Step 2 のスクリプトが失敗した回）なら `判定できず（⚠️ 欠損観点）`、`no-signal` なら `起動していない（コメントの変更も挙動の変更も無い。値を書く候補: 語の一覧に当たる行なし | <path>（採らなかった理由））`、`emergency` なら `緊急レビューのため未起動`}（GitHub issue #701・#712・#709。`no-signal` の回に `format-write-omitted` の行があれば、末尾に `候補のうち N ファイルは見ていない` を足す）
**規約整合**: {書式は `rule-docs-guide.md` の 6 節。`skip_reason` が空か `emergency` なら、下の `rule` の有無によらず、その値の文を書く。`rule` も `unknown` も無かった回は、上から見て最初に当たった文を書く — `changed` に `削除` の行がある: `起動していない（この変更が規約の文書を消したか移した: <path>）` / `dropped` の行がある: `起動していない（CLAUDE.md が指す規約に、この変更と照合できるものが無い: <path>（<理由>））` / どちらも無い: `起動していない（CLAUDE.md が規約の文書を指していない）`、`skip_reason` が空の回は `判定できず（⚠️ 欠損観点）`、`emergency` なら `緊急レビューのため未起動`}（GitHub issue #774）

### 🚨 BLOCKER 指摘

1. [confidence: 85][severity: BLOCKER][仕様整合] 受入条件「削除は管理者だけ」の権限チェックが無い
   ファイル: src/routes/item.ts:30
   影響: 一般ユーザーが他人の項目を消せる

### ⚠️ CRITICAL 指摘

2. [confidence: 90][severity: CRITICAL][組み込み] Missing error handling
   ファイル: src/auth.ts:67-72
   影響: 認証失敗時に null 参照で落ちる

3. [confidence: 100][severity: CRITICAL][re-flag: @reviewer-1][組み込み] xxx（2026-04-22 に既指摘、diff で未修正）
   ファイル: src/api.ts:30-35

4. [confidence: 90][severity: CRITICAL][組み込み] 空文字の draft が numeric 列へ素通りする
   ファイル: src/repo.ts:88
   影響: 22P02 で INSERT が落ちる
   {組み込みの指摘は Step 5 の 5.1 の形で写す。番号は他の指摘と通し連番にする}

### 📋 MAJOR 指摘

5. [confidence: 95][severity: MAJOR][仕様整合] ...

### ⚠️ 欠損観点（Agent 失敗による未カバー領域）
- builtin-review: 起動し直しても `skill-error` → 組み込みのレビューの指摘は無い（総合判定は Needs work）
- spec-compliance: timeout → 仕様との照合は未検査
- comment-accuracy: 出力に `## write-readback` の節が無い → 書いた値の読み戻しは未確認

### 🔎 閾値未満の候補
{**報告が 4 バケツすべて 0 件 かつ `below_threshold_counts` の合計が 1 件以上の回だけ出す**（それ以外は見出しごと省略）。件数だけ返った閾値未満は 🔁 付録に載らないので、この 1 行が無いと「何も見つからなかった回」と区別がつかない → scoring-guide.md `### 閾値未満の件数通知`}
- 報告閾値 {実効 `review_severity_threshold`} 未満の候補が N 件あります（CRITICAL a / MAJOR b / MINOR c。本文は reviewer が書いていないため省略）。見る場合は `review_severity_threshold` を下げて再実行してください

### 🔁 報告閾値を割った指摘（参考・人間が覆せる）
{reviewer が `#### 指摘事項` に列挙した指摘が報告マトリクスを通過しなかった場合に載る（総括・related-observations の記述からは起こさない）。組み込みの nit が実効閾値で落ちた回と、Step 5 の 5.2 で下げた組み込みの nit・もともと MINOR の規約整合・`[読み戻し]` の指摘も載る（Step 6 の手順 6.5）。**経路（加減算 / 最初から閾値未満 / 組み込みの nit / スコープで下げた指摘）を問わず記録し、severity 別の扱いは正本に従う** → scoring-guide.md `## 報告閾値を割った指摘の記録`。0 件なら省略}
- [調整前: confidence XX / severity MAJOR] xxx の指摘
  ファイル: path/to/file:行番号
  脱落理由: <加減算: 規則名> — confidence XX → YY ／ <調整なし: reviewer の値のまま閾値未満> ／ <調整なし: 実効閾値 <値> 未満（組み込みの nit）> ／ <スコープ: Issue の決定と矛盾して起きない（Issue の file:line）>
  ※ 判断が誤りと思えばこの指摘は有効。再評価してよい
  ※ 推奨: <見送るのが惜しい理由。修正コストが小さい項目にだけ付ける。閾値を割った理由は上の欄にあるので繰り返さない>

### 🚫 スコープで外した・下げた指摘
{Step 5 の 5.2 で外した・下げた指摘を 1 件 1 行で並べる。この節に `[severity:` と `ファイル:` の字面を書かない。0 件なら見出しごと省く}
- src/export.ts:40 CSV の列の順を固定していない — 外した: Issue がスコープ外と明記（.claude/issues/X-1.md:22）

### 🗂 既存の問題（この PR より前からある問題・severity 対象外）
{組み込みが `pre_existing` で返した指摘を 1 件 1 行で並べる（Step 5 の 5.1）。番号も `ファイル:` も書かない。0 件なら見出しごと省く。返答のドラフトには入れない（著者がこの PR で直す対象ではない）}
- src/legacy.ts:120 タイムアウトの値を秒とミリ秒で取り違えている — 再試行が 1000 倍遅れる

### 良かった点
- [src/auth.ts:67-72] 認証失敗の異常系を網羅的に分岐していて堅牢
- [src/parser.ts] 境界値テストが追加されており回帰検知が効く

### 総括
- 変更の目的と全体像
- 影響範囲
- 人間が最終確認すべき観点（特に BLOCKER の低 confidence 指摘）
- 過去の merged PR のレビューで同じ型の指摘が議論されていれば 1 行（Step 5 の 5.4）
```

**重要**: BLOCKER は confidence が低くても報告される設計。「疑わしい」段階で人間判断を促す目的なので、必ず「影響」フィールドで重大度の根拠を示すこと。

**良かった点の扱い**: 著者が意図的に良くした箇所を **0〜2 件** 具体的に挙げる（該当ファイル:行を添える）。設計判断・テストの充実・エッジケース対応・可読性の工夫など、レビューを通して見えた優れた点を拾う。指摘ばかりに偏らずメンタリング効果を持たせる狙いだが、「全体的に良い」のような中身のない称賛はノイズになるので書かない。特筆すべき点がなければセクションごと省略する。

**レポートを出力した直後に fleet 区間の終了マーカーを記録する**（締めフロー＝人間の応答待ちを混ぜないため。orchestration-measurement.md `## 14`。`TS_FILE` は Step 1 と同じ導出式）:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" mark t2 --pr <PR番号>
```

レポート出力後、以下の順で締める。締めフロー 0〜3 の詳細手順（AskUserQuestion の文言・options 提示条件・3 分類の判定基準・解説の観点・ドラフトのパターン×voice・メタ行・署名・writing-polish 推敲・出力フォーマット）の正本:
→ Read `${CLAUDE_PLUGIN_ROOT}/references/closing-flow-guide.md`（以下「closing-flow-guide」。0 は毎回通るので必ず読む）

0. **head と会話の取り直し（必須）**: 締めフロー 1 の前に、closing-flow-guide `## 0` に従って `refresh-pr-head.sh` で PR の head と会話を取り直し、Step 1 の後に増えたコミット・コメントと、解消済みの可能性がある re-flag の指摘を利用者に示す（締めの応答待ちの間に著者が直しを push しても、直った指摘を re-flag と報告しないため / GitHub issue #608）。3 でドラフトを書く前にももう一度通す。Step 1 の `headRefOid` は書き換えない（子 agent の HEAD 検証と `head_verified` は Step 1 の値との突き合わせのまま）。`--emergency` でも通す

   **0 の後: 決定系 doc の design-review 委譲**（Step 3 で起動すると決めた回だけ）: 先に次の打点を打ち、`Skill` tool で `design-doc:design-review` を `--path <path> --embed --effort ${CLAUDE_EFFORT}` で doc ごとに呼ぶ。戻りは「🧭 決定の品質」の節として出す（PR の worktree の中で呼ぶ）。出したら 1 の前に、0 の `## files` と doc のパスを突き合わせ、変わっていれば「直っている可能性」を添える（closing-flow-guide の「決定の品質の指摘（D 番号）の扱い」）。Step 6 のスコアリングには入れない。呼び方・失敗の扱い・節の書式の正本は `design-review-guide.md` の 2〜4 節。締めフロー 1 より前に置くのは、利用者が決定の質の指摘を見てから精査とドラフトを決められるようにするため（GitHub issue #607）

   ```bash
   bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" mark ext --pr <PR番号>
   ```

   `mark ext` は、これより後に起動した agent を 4 の publish の計測（体数・wave・sub のトークン）から外す打点（orchestration-measurement.md `## 14`）。落とすと design-reviewer の agent が `dispatch.agents` と sub のトークンに入り、1 体あたりのコストがずれる（gap は立たないので、後から気づけない）

1. **指摘の精査（必要性ゲート / 任意）**: 報告マトリクス通過後の指摘が **1 件以上** ある場合のみ実行（指摘 0 件、または `--emergency` 時はスキップして 2 へ）。Step 6 の機械フィルタ（閾値を超えるか）に対し（正しさを独立に確かめる層は無い。反証の層は #712 で外した）、**第 3 軸＝必要性（signal/noise）** を人間に委ねるステップ。closing-flow-guide `## 1` に従い AskUserQuestion で要否を確認し、「精査する」なら各指摘を取り下げ / 降格 / 残存に 3 分類して `## 精査結果` と調整後レポートを再出力する。**精査を行わなかった場合は報告マトリクス通過後の全指摘を「残存」とみなす**（以降のステップが参照する「残存・降格した指摘」はこの確定集合を指す）。以降の返答ドラフト・publish は精査後（post）の確定値を使う。

2. **PR・指摘の解説（任意）**: 返答ドラフトの前に PR の全体像や指摘の背景を解説して判断材料を揃える（チャット出力のみ・投稿はしない）。`--emergency` 時はスキップして 3 へ。closing-flow-guide `## 2` に従い AskUserQuestion で対象（PR について / 指摘について）を確認して解説する。「🧭 決定の品質」の節の指摘（D 番号）も対象で、先に挙げる。解説の結果ユーザーが本体の指摘の取り下げ・降格を望んだ場合は 1 の 3 分類に差し戻して調整後レポートを再出力してから 3 へ進む。

3. **投稿コメントのドラフト生成（任意）**: 精査後に残存／降格した指摘が **1 件以上** ある、取り下げずに残った「🧭 決定の品質」の節の指摘（D 番号）が **1 件以上** ある、**または** 総合判定が **Approve / Approve with nits** の場合に実行（どれにも該当しなければスキップして 4 へ）。closing-flow-guide `## 3` に従い AskUserQuestion で要否と対象を確認し、`reply-tone-guide.md` `## 0 必須ルール` を厳守した文面を生成する（パターン×voice 選定・メタ行・署名・断定抑止・`Skill` tool 経由の writing-polish 推敲を含む）。**投稿は行わずドラフト出力のみ**。ユーザーが GitHub UI で手動投稿する。「🧭 決定の品質」の節の指摘も選択肢の対象に入る（番号・`all` の範囲・提示条件は closing-flow-guide の「決定の品質の指摘（D 番号）の扱い」と `## 3`）

4. **このステップの直前に `${CLAUDE_PLUGIN_ROOT}/references/orchestration-measurement.md` を Read する**（publish 先の固定・`TS_FILE` のパス導出・区間の算出式・payload 契約の正本。レビュー本体の実行には不要なのでここまで読まない）。**Event Bus publish (`review:completed`)**: 集計結果を `.claude/events.jsonl` に追記する fire-and-forget の publisher。**指摘の精査を行った場合は精査後（post）の確定件数を使う**（取り下げ・降格を反映）。レポートに必要な数値（critical = confidence ≥ 90 件数、warning = 80 ≤ confidence < 90 件数、missing_coverage 配列）は既に手元にあるはず。

   **publish は専用スクリプトで行う**（書込先の固定・所要時間の算出・一時ファイルの掃除をまとめて担当する）。`duration_*` と **`agents.explorer_waves`** は**渡さない** — スクリプトが計測ファイル（explorer wave の打点）から算出して注入する:

   **publish の直前に `finding_ledger` の入力ファイルを書く**（GitHub issue #677）: Step 2 の `## meta` の `ledger_file=` のパスへ、本文と 🔁 付録の指摘を Write する（形と各キーの意味は orchestration-measurement.md `## 16` の「`finding_ledger` の入力ファイル」）。**値は 1 の精査の後の値を使い、精査で取り下げた指摘は `report: "withdrawn"` で残す**。**指摘が 0 件の回も `{"findings": []}` を書く**。publish は本文の件数を `<sev>_count` と突き合わせ、合わなければ `FATAL` で止める — メッセージにある N 件目の、そのキーの値を直して再実行する。`finding_ledger` を payload に書かない（書いても捨てる）

   ```bash
   bash "${CLAUDE_PLUGIN_ROOT}/scripts/publish-review-event.sh" \
     --plugin code-review:review --pr <PR番号> --payload '<orchestration-measurement.md `## 16` の review 用テンプレートを実値で埋めたもの。effort は '"${CLAUDE_EFFORT}"' の実値>'
   ```

   - **報告した指摘を `findings_class` に分類して入れる**（`lint` / `test` / `judgement`。合計は報告件数と一致。分類の基準と「0 件を目標にしない」理由は orchestration-measurement.md `## 16` の「`findings_class` の使い方」）
   - **publish の WARN に `⚠️ 計測:` の追記指示が出たら、レポート末尾にその 1 行を追記する**（#135 / #172。wave 打点漏れ・**全層の wave 分割**（`wave-split`）は実行中に何も起きず、しかも打点漏れは違反の証拠自体を消す）
   - スクリプトが payload の JSON 妥当性検証・**`missing_coverage` の語彙検証**（識別子以外＝理由つき自由文は `FATAL` で弾く。**理由はレポートの「⚠️ 欠損観点」に書き、フィールドごと落として通さない** / issue #132）・**動的層の `skip_reason` の語彙検証**（`adversarial_verify` / `recall_skeptic` / `meta_reviewer` / `builtin_review` / `comment_accuracy` / `claude_md_compliance` の許容値は orchestration-measurement.md `## 16` が正本。**外れると `FATAL` で publish せず落ちる**ので、理由の補足はレポート本文に書く。`fired=false` で理由を書き忘れた回だけは落とさず `measurement_gaps` に倒す）・書込先のメインリポジトリ固定・一時ファイルの掃除まで行う（→ orchestration-measurement.md `## 13`）。**`measurement_gaps` / `derived_markers` / `diff_digest` / `tokens` / `agent_prompts` / `models`（**モデル世代**。transcript の `message.model` からの機械計測で、渡しても捨てられる / issue #169）/ `review_kinds`（review の種類。triage-signals.sh が size ファイルに書いた割り当てから作る / #676）と版マーカーの整数（`schema` / `gate_schema` / `attribution_schema` / `calibration_schema`）も渡さない**（`derived_markers` は**打点が落ちた区間を agent の実測時刻で埋めた記録**で、`measurement_gaps` とは排他ではない / issue #161） — 計測ファイル・一時 diff・transcript から算出して注入される（定数の手書きは version drift 中に落ち、サンプルが逆の版バケツに入るため v2.65.0 で移した / issue #125）。**渡すのは実行時の事実だけ**で、層のオブジェクト自体（`adversarial_verify` / `recall_skeptic` / `meta_reviewer` / `builtin_review` / `comment_accuracy` / `claude_md_compliance` / `pre_adjust_counts` / `below_threshold_counts`）と各層の `fired` は**必ず入れる**（落ちると `measurement_gaps` に `payload:<field>` が立つ）。**`agents` の内訳は transcript 由来の `dispatch.agents` と突合される**（issue #154）— 合わないと `agents-mismatch` が立つので、起動した仕様整合・コメント整合・規約整合の reviewer を数え漏らさない（publish は止まらないが、`agents` は体数と時間・トークンの相関すべての分母なので申告漏れがそのまま集計を歪める）

   **payload 契約の正本は orchestration-measurement.md `## 16`**（フィールドの意味・版マーカー・後方互換をここに複写しない）。review 固有の点のみ:
   - `review_mode` は Step 3 の 3.1 で決めたモード（`default` / `emergency`）。**省かない** — publish はこの値が `default` の回だけ、plan ファイルが無ければ `measurement_gaps` に `plan` として立てる（GitHub issue #387）。欠けた回は `payload:review_mode` が立ち、語彙外は publish が `FATAL` で止める
   - `pr` は Step 1 で取得した PR 番号の文字列（失敗時は `"local"`）。`duration_closing_min` は締めフロー（人間の応答待ち）を捉えるが**改善の効果測定には使わない**（人間の都合で 10 倍振れる）
   - **組み込みが中核の回の層の書き方**（GitHub issue #712。self-review の Step 6.4 と同じ）: `agents` は `explorer` 0・`reviewer` は仕様整合・コメント整合・規約整合の reviewer の体数（0〜3）・`specialist` / `round2` / `verify` / `verify_findings` は 0。`adversarial_verify` / `recall_skeptic` / `meta_reviewer` はオブジェクトごと入れ、`fired: false`・`skip_reason: "builtin"` にする（`recall_skeptic.surface` は Step 3 の 3.5 で控えた値）。Step 5 の 5.5 の `builtin_review` を足す。包む agent を `agents` に数えない（`builtin_review.launched` で申告する）
   - **`comment_accuracy`** は `fired` がコメント整合の reviewer を起動したか、`skip_reason` が起動しなかった回の理由（Step 3 の `no-signal` / `emergency`。Step 2 のスクリプトが失敗した回は空のままにし、`missing_coverage` に `comment-accuracy` を入れる）。**起動しなかった回も必ず入れる**（落とすと `payload:comment_accuracy` が立つ）
   - **`claude_md_compliance`** は `fired` が規約整合の reviewer を起動したか、`skip_reason` が起動しなかった回の理由（`no-rule-docs` / `not-rules` / `emergency`。Step 2 のスクリプトか規約の抽出が失敗した回は空のままにし、`missing_coverage` に `claude-md-compliance` を入れる）。**起動しなかった回も必ず入れる**（GitHub issue #774）
   - `head_verified` は仕様整合・コメント整合・規約整合の reviewer の `HEAD 検証:` 行の集計（包む agent は数えない。どれも起動しなかった回は全部 0）

   **publish の直後に `bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-retro.sh"` を実行する**（→ 同 `## 18`）。出力は**そのままレポートの後ろに出す**（要約・再解釈をしない）。**⚠️ シグナル行が出たときだけ**戻り先ドキュメントを示して 1〜2 行の所見を添え、無い回は集計表だけ出す。失敗しても続行（best-effort）。

5. **agent worktree の掃除（ExitWorktree の直前 / 必須）**: 仕様整合・コメント整合・規約整合の reviewer は `isolation: "worktree"` で起動するため体数ぶんの worktree が配下に残り、**この状態では `ExitWorktree(remove)` が state 検証に失敗して worktree を畳めない**（GitHub issue #105）。**同じブロックで publish 済みかを確認する**（4 の publish は副作用のみで出力に何も足さないため、脱落しても実行中は気づけない。ここは必須ステップなので通過が保証される / GitHub issue #133。**警告が出たら ExitWorktree の前に 4 へ戻る** — session id が無い環境では `TS_FILE` の slug が worktree のパス由来になり、抜けた後では同じ計測ファイルを引けなくなる / orchestration-measurement.md `## 13.1`）:

   ```bash
   bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" publish-pending --pr <PR番号>
   bash "${CLAUDE_PLUGIN_ROOT}/scripts/cleanup-agent-worktrees.sh"
   ```

   削除対象は **①現在の worktree の配下 ②未コミット変更なし ③自分自身ではない** の 3 条件を満たすものだけ（並行レビューや開発用 worktree には触れない）。**出力の件数をレポートに 1 行残し**、失敗が 1 件以上なら手動 remove を案内する。掃除に失敗しても続行する（best-effort）。→ 残留する理由: `design-notes/orchestration-rationale.md`

6. **ExitWorktree** で worktree から抜ける。

7. **関連 worktree の teardown 案内（任意・非ブロッキング）**: ExitWorktree 後（main clone 上）、PR ブランチに紐づく**開発用 worktree**（dev-workflow:worktree-setup で作成したもの）が残っていないか検出する。ブランチ名一致だけではレビュー用に EnterWorktree した一時 worktree（`.claude/worktrees/` 配下）と区別できないため、**パス除外 + worktree-setup マーカーの 2 条件**で開発用 worktree に限定する:

   ```bash
   # ブランチ名を SKILL 本文に埋めない（PR 作者が制御する文字列がシェルで評価される経路になる）。
   # PR 番号だけ渡し、ブランチ名の取得はスクリプト内に閉じる
   bash "${CLAUDE_PLUGIN_ROOT}/scripts/detect-dev-worktree.sh" --pr <PR番号>
   ```

   - 検出した場合のみ、最後に一言案内する: 「関連する開発用 worktree が残っています: `<path>`。作業が完了していれば該当 worktree 内で `/worktree-teardown` を実行して片付けられます」
   - dev-workflow の有効判定は self-review Step 8 と同じ enabled-only 判定（`grep -Eq '"dev-workflow@[^"]*"[[:space:]]*:[[:space:]]*true'` を global / project / local の settings 3 ファイルに対して実行）。無効なら `git worktree remove <path>` の手動案内に切り替える
   - worktree-teardown は worktree 内からしか実行できないため、ここでは**自動起動しない**（案内のみ）
   - 未検出なら何も出力しない
   - 補足: 開発用 worktree が PR ブランチを checkout したままだと、Step 1 の `gh pr checkout` は二重チェックアウト禁止で失敗する（レビュー自体は `gh pr diff` ベースで劣化続行できる）。その経路でも本ステップの検出は機能する

**ここで終わり**

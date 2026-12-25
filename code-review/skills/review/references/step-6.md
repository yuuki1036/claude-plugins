<!-- 正本依存（SSoT pin）。この Step の本文が要約している正本。正本が変わったら本ファイルへの伝播を確認して pin を書き換える。`--update-ssot-pins` は repo 全体の pin を一括で打ち直すので、全消費サイトを確認したときだけ使う -->
<!-- SSOT: code-review/references/scoring-guide.md#報告閾値を割った指摘の記録 @d14da2be -->
<!-- SSOT: code-review/references/orchestration-measurement.md#16 @c0d81d21 -->
<!-- SSOT: code-review/references/orchestration-guide.md#2 @11ebf3e5 -->
<!-- SSOT: code-review/references/orchestration-guide.md#5 @583c2628 -->
### 6. スコアリングとフィルタリング（2軸: confidence × severity）

仕様整合・コメント整合・規約整合の reviewer の出力と、Step 5 で写した組み込みの指摘を統合し、`${CLAUDE_PLUGIN_ROOT}/references/scoring-guide.md` を Read で読み込んでスコアリングする。**組み込みの指摘は、Step 5 の 5.4 で付けたタグの加減算と降格（手順 3〜4）、脱落の記録（手順 4.5）、手順 5 のマトリクス、手順 6 の userConfig だけを通す**（写し替えで値を決めてあり、組み込みは reviewer の申告の形を持たない。複数エージェント検出（Step 5 の 5.1 でコメント整合との重複から組み込みの方を残した指摘を含む）とセッションコンテキストの加減算は掛けない）。タグで閾値を割った組み込みの指摘も、手順 4.5 で 🔁 付録に残す。仕様整合・コメント整合・規約整合の指摘は全手順を通す。

1. **各指摘の base confidence と severity を取得**
   - 仕様整合・コメント整合・規約整合の reviewer の出力の `[confidence: XX]` と `[severity: BLOCKER|CRITICAL|MAJOR|MINOR]` をパースする。組み込みの指摘は Step 5 で写した値を使う
   - severity が欠落している指摘は **CRITICAL とみなす**（後方互換 / 安全側デフォルト）
   - **この時点の severity 別件数を控える**（= `pre_adjust_counts`。組み込みの指摘は写した後の値（CRITICAL と MINOR）で数え、`pre_existing` と Step 5 で外した指摘は入れない。統合・dedup 後、手順 2 以降の verdict 反映・加減算・降格・フィルタを**一切かける前**の生の分布）。締めフロー 4 の publish で使う。**手順 5 通過後の件数との差が「調整で消えた分」**であり、これが無いと「reviewer が検出しなかった」と「検出したが調整で消えた」を事後に区別できない（orchestration-measurement.md `## 16`）
   - **指摘ごとの申告も控える**（`finding_ledger` の入力。締めフロー 4 の publish の直前に書く）: 指摘ごとに、出した reviewer の観点名・dedup でまとめた reviewer の数・この時点の severity / confidence・reviewer の出力の「根拠の種類」「根拠の行」「発現の条件」。組み込みの指摘は観点名 `builtin-review`、根拠の種類と発現の条件は `undeclared`、根拠の行は `[]` にする（組み込みは申告しない）。Step 5 で外した指摘も `report: "withdrawn"` で入れる。最終の severity / confidence は、決まったところで足す（書き方は orchestration-measurement.md `## 16` の「`finding_ledger` の入力ファイル」/ GitHub issue #677）
   - **base 検算は `pre_adjust_counts` を控えた後に行う**（降格が「調整で消えた分」として会計されるため）。`退行` / 「変更前は X だった」を根拠にする仕様整合・コメント整合・規約整合の指摘は `git show <base>:<path>` で base 側を検算する（orchestration-guide.md `## 5`「origin 主張の base 検算」/ #124 (d)）
2. **反証 verdict の反映**: review は反証の層を持たない（何もしない / GitHub issue #712）
3. **confidence への加算・減算ルールを適用**
   - PR コンテキストタグ（`[re-flag: ...]` / `[resolved: ...]` / `[intent-conflict]` / `[scope:out]`）の加減算
   - 複数エージェント検出（Step 5 の 5.1 で `agreement` を 2 以上にし、reviewer の方を残した指摘）/ セッションコンテキスト等の加減算（仕様整合・コメント整合・規約整合の指摘だけ）
   - 最終 confidence を 0-100 にクランプ
4. **severity 調整**: `[scope:out]` / `[resolved: ...]` タグ付きは severity を 1 段階下げる
4.5. **加減算で報告閾値を割った指摘を控える**（issue #128）: 手順 3〜4 の減算・クランプ・降格の結果、手順 5 の報告マトリクスを通過しなくなる指摘は、**severity を問わず** 🔁 付録に「調整前の (severity, confidence) / 適用した規則名 / 遷移後の値」を記録する。review は反証の層を持たないので、本経路と手順 6.5 が脱落の全量になる。**加減算を受けずに reviewer の付けた値のまま閾値を割っている指摘（③）も同じ枠に記録する**（組み込みの nit は手順 6.5 だけが記録する。ここで重ねて載せない）。正本: scoring-guide.md `## 報告閾値を割った指摘の記録`
5. **報告マトリクスでフィルタ**:

   | severity \ confidence | <60 | 60-79 | 80-94 | 95+ |
   |---|:---:|:---:|:---:|:---:|
   | BLOCKER | skip | 報告 | 報告 | 報告 |
   | CRITICAL | skip | skip | 報告 | 報告 |
   | MAJOR | skip | skip | skip | 報告 |
   | MINOR | skip | skip | skip | 報告 |

   **実効報告閾値が `MINOR` の回は MINOR 行を 80+ で通す**（手順 6 の実効値。scoring-guide.md `### 実効報告閾値が MINOR の回` / GitHub issue #295）。95+ のままだと、閾値を下げて reviewer に本文を書かせた MINOR が付録に落ちる

6. **userConfig 適用**: `review_severity_threshold` (default: `MAJOR`) の**実効値**より低い severity は除外。実効値は Step 2 の `## threshold` の `severity_threshold=` をそのまま使う。規則を読んで決め直さない（doc だけの diff（`## size` の `doc_only=1`）では、既定の `MAJOR` から `MINOR` に下げた値が出る。計算は `lib/severity_threshold.py` / orchestration-guide.md `## 2` / #275・#657）。**`pre_adjust_counts` には各 reviewer の `## below-threshold` の件数を同名 severity のバケツへ足し、`severity_threshold` を併せて記録する**（足し込む分は dedup されないため版で非可換。版マーカー `schema` は**スクリプトが注入する**ので書かない。orchestration-measurement.md `## 16`）。**足し込んだその件数を `below_threshold_counts` にも同じバケツで再掲し、`## below-threshold` の `demoted-across-threshold:` 行の型名を `below_threshold_counts.demoted_types` に型別で数える**（**親オブジェクトの中に置く** — トップレベルに書くと集計されない / GitHub issue #208）（どちらも 0 件でもキーを省かない / GitHub issue #146・#150）。合算しか残らないと **(a) 本文を書いてから捨てた**（出力トークンの純損失）と **(b) 件数だけ返した**（既に節約できている）が分離できず、閾値注入の効果を判定できない。**`pre_adjust_counts` を超える値は publish が fail-fast する**。**`below_threshold_counts` に入れるのは reviewer の `## below-threshold` 件数行の数字だけ**。`#### 指摘事項` に列挙された指摘は、加減算・報告マトリクス（手順 3〜5）で閾値を割っても足さない — それらは 🔁 付録の側に載る指摘で、`pre_adjust − below` の「本文を書いた」に入る。足すと付録の上限が縮み、正規の付録行で `payload:appendix.exceeds-body` が偽陽性になる（実測 1 回 / GitHub issue #248）。**`## below-threshold` の件数行の後に reviewer が本文を書いていても、その指摘は below に数えるだけで本文にも 🔁 付録にも載せない**（付録の対象は閾値以上で列挙された指摘だけ ＝ 契約 (a)。組み込みの nit は手順 6.5。載せると本文を書いた数の上限を超え、publish が `payload:appendix.exceeds-body` を立てる / GitHub issue #248）。**🔁 付録の件数は `appendix` に載せる**（`{listed, recommended}`。`listed` は付録に並べた行数、`recommended` はそのうち `※ 推奨:` を付けた行数。0 件でもキーを省かない / GitHub issue #168）— **付録に列挙しただけでは「報告 0 件の回」と「価値 0 の回」が payload 上で同じ形になる**（実測: severity 4 バケツすべて 0 なのに付録 18 件・うち 4 件を人間に推していた回がある）。`recommended` が `listed` を超えると publish が fail-fast する。マーカーの規約は scoring-guide.md `## 報告閾値を割った指摘の記録` の「推奨マーカー」。**`adversarial_verify.inflated_axes` の各型は、review では反証が無いので 0 を書く**（キーは省かない）。`demoted_types` は仕様整合・コメント整合・規約整合の reviewer の申告から数える
6.5. **組み込みの nit の行き先**: 実効報告閾値が `MINOR` より上の回（既定の `MAJOR` など）は、組み込みの nit（MINOR / 80）が手順 5・6 で落ちる。`--include-nits` で取った指摘を件数だけ残して消さないよう、落ちた nit は 🔁 付録に 1 件 1 行で並べる（脱落理由は「調整なし: 実効閾値 <値> 未満（組み込みの nit）」）。付録の件数は `appendix.listed` に数え、`below_threshold_counts` には入れない（組み込みは件数行を返さない）。Step 5 の 5.2 で `important` か、規約整合・`[読み戻し]` の MAJOR 以上から下げた指摘（MINOR / 80）が閾値で落ちた回は、🚫 の節にだけ書いて付録には並べない（`appendix.listed` に数えない）。Step 5 の 5.2 で下げた nit と、もともと MINOR の規約整合・`[読み戻し]` の指摘は、この付録にだけ並べる（脱落理由は「スコープ: Issue の決定と矛盾して起きない（<Issue の file:line>）」）。どちらも `pre_adjust_counts` には、下げる前の値（MINOR）で数える
6.6. **`[読み戻し]` の重複をまとめる**（GitHub issue #709）: `[読み戻し]` と、組み込み・仕様整合・規約整合の指摘が同じ書く側と読む側の食い違いを指すもの（片方が読む側の行に付いた指摘も含む）を 1 件にする
   - 両方が本文に残った: severity の高い方を残し、同じなら `[読み戻し]` の方を残す。残した指摘に、もう一方の根拠の行を足す
   - 片方だけが残った: その指摘を出し、落ちた方は 🔁 付録に載せない。両方が落ちた回は、付録に 1 行だけ載せる
   - 組み込みが `pre_existing` で返した指摘は、`[読み戻し]` が本文に残った回だけ「既存の問題」の節から外す
   - 1 件にした組は `finding_ledger` でも `pre_adjust_counts` でも残した方の 1 件で数え、`agreement` にまとめた係の数を書く（`pre_existing` は数えない）
7. **出力**: タグ（`[re-flag: @user]` 等）と severity ラベルを指摘文冒頭にそのまま残す

**次は Step 7**（SKILL.md に戻り、その見出しを見る）

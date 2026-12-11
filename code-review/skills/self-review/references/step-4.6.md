<!-- 正本依存（SSoT pin）。この Step の本文が要約している正本。正本が変わったら本ファイルへの伝播を確認して pin を書き換える。`--update-ssot-pins` は repo 全体の pin を一括で打ち直すので、全消費サイトを確認したときだけ使う -->
<!-- SSOT: code-review/references/orchestration-measurement.md#16 @38addca0 -->
<!-- SSOT: code-review/references/triage-guide.md#6.3 @d4950ada -->
<!-- SSOT: code-review/references/triage-guide.md#6.5 @4f482761 -->
<!-- SSOT: code-review/references/triage-dynamic-gates.md#8 @e4a49bdd -->
<!-- SSOT: code-review/references/triage-dynamic-gates.md#9 @a0503469 -->
### 4.6 Meta-reviewer ラウンド（v2.12.0 / 動的・**4.9 反証と同一 wave**。実行順は `4.8 の skeptic 統合 → 4.6 の冒頭で起動を判定 → 4.6 meta + 4.9 反証を同一メッセージで一括発行 → mark wave → [meta 由来の追加反証バッチ] → 4.7 → Step 5`。両者は互いの出力に依存しないので直列に置かない / **片方がスキップでも他方はそのまま発行する** / #122）

**まず数える（meta と反証の判定はここで 1 回だけ / 2026-12-10 決定 / #655）**: reviewer wave（相乗りした skeptic と specialist を含む）の結果を Step 4.8 で統合し終えた後、報告閾値フィルタ（Step 5）の前に、フィルタリング前の全指摘から次の 2 つを数える（メインコンテキストの算術で、agent を要さない。正本は triage-dynamic-gates.md `## 8` の「判定の時点」）:
- **`bc`** = severity が BLOCKER か CRITICAL の指摘の件数（confidence は問わない）。この Step の判定に使う
- **反証の対象** = triage-dynamic-gates.md `## 9` の選定ルールに当たる指摘（高 band BLOCKER 60-94 / CRITICAL 80-94 と、high-risk surface の指摘に限り緩和帯 CRITICAL 70-79 / MAJOR 85-94。specialist 由来と 95+ は除く）。Step 4.9 の判定に使う

**スキップ条件**（いずれか満たせばスキップし、同一 wave の 4.9 だけを発行する）:
- userConfig `enable_meta_reviewer` が `false`（`skip_reason: "config"`）
- `--focus` / `--exclude` でスコープを絞り込んでいる（`"scope"`）
- **`bc` が 0 件**（`skip_reason: "no-high-severity"` / `gate_schema: 4`）。実行時 effort・規模帯・MAJOR の件数は見ない（旧ゲートの xhigh/max 起点・報告見込み MAJOR 3 件の経路・`small` 帯の除外は外した。経緯は `design-notes/orchestration-rationale.md` の「meta-reviewer の旧ゲート」）

**実行する場合**: **Read** `orchestration-dynamic-rounds.md` してその `## 7` の手順に従う（meta-reviewer を 1 体 `model: opus`, `effort: max` で **Step 4.9 の反証バッチと同一メッセージ内で**起動 → 追加指摘を dedup して統合。失敗時は missing_coverage に追記して続行）。**回収した直後に `mark wave` を記録する**（Step 4 と同じ呼び出し。後勝ち。反証と同一 wave なので打点は 1 回で足りる）。

**起動はここでは発行しない**: 起動すると決めたら、そのことと反証の対象を持って Step 4.9 へ進み、反証バッチと同じメッセージで発行する（4.9 がスキップでも、4.9 の手順で meta だけを発行する）。Step ごとにファイルを読む構成では、4.6 を読んだ時点で 4.9 の本文はまだ読んでいない（GitHub issue #426）

**次は Step 4.9**（SKILL.md に戻り、その見出しを見る）

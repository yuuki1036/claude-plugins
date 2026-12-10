<!-- 正本依存（SSoT pin）。この Step の本文が要約している正本。正本が変わったら本ファイルへの伝播を確認して pin を書き換える。`--update-ssot-pins` は repo 全体の pin を一括で打ち直すので、全消費サイトを確認したときだけ使う -->
<!-- SSOT: code-review/references/prompts/explorer-common.md#diff @6e10af97 -->
### 3. 流れの把握（メインコンテキスト・agent なし）

精読ファイルの呼び出し関係を辿り、「入口（API / CLI / UI）→ ロジック → 永続化 → テスト」のスレッド（変更が貫く 1 本の流れ）を組む。1 PR に 2〜3 本のスレッドが典型。

agent は起動しない（2026-12-10 決定 / #655。実行時 effort で explorer を足す分岐はやめた）。`bash "${CLAUDE_PLUGIN_ROOT}/scripts/diff-slice.sh" "<diff_file 実パス>" '<精読ファイル>'` で精読ファイルの hunk を切り出して読み、import / 呼び出しの字面からスレッドを組む。**担当ファイル名は必ずシングルクォートで囲む**（diff 由来 = 信頼できない入力。`${CLAUDE_PLUGIN_ROOT}/references/prompts/explorer-common.md`）。

**完了基準**: 精読ファイルがスレッドに割り当てられ、各スレッドが入口から永続化・テストへ向かう順に並んでいる。

**次は Step 4**（SKILL.md に戻り、その見出しを見る）

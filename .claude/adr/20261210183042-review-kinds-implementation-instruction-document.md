---
id: 20261210183042
status: accepted
phase: current
last-validated: 2026-12-10
supersedes: []
superseded-by: null
append_only: true
tags: [code-review, scoring, calibration, triage]
---

# ADR-20261210183042: code-review の review の種類は実装 / LLM 向けの指示文 / 文書の 3 つで、triage が回に設定する

## ステータス

accepted（2026-12-10）

## コンテキスト / 背景

- ADR-20261210183041 で、確信度の校正の区分を「何を当たりとするか」で切ると決めた。その定義で区分を並べる必要があった
- 今の code-review の review は、md が 80% 以上の回を doc-review-mode にする（`code-review/references/triage-guide.md` の `## 2.5`）。self-review にはこのモードが無く、md のファイルは `triage-signals.sh` の分類で doc になる。どちらでも SKILL.md や prompt の変更は md なので文書として見られ、モデルが実行する手順としては見られていない
- review の回の種類（`review_mode`）を計測に残しているのは review だけで、self-review は publish が捨てている（`code-review/scripts/publish-review-event.sh`）
- 実装の review には、コード・テスト・設定・migration・依存が 1 回に混ざるのが普通で、実装と文書が混ざる回もある
- design-doc の design-review は、設計書を見る文書の review として別にある

## 決定

- review の種類は次の 3 つにする
  - **実装**: 機械が実行するもの（コード・テスト・スクリプト・インフラと設定・migration・依存）。当たりは「示した条件のとき、実行すると誤る・壊れる」
  - **LLM 向けの指示文**: モデルが実行する手順（SKILL.md・commands・agents・prompts・プラグインの references）。当たりは「このとおりに動いたモデルが誤った行動をとる」。文書ではなく手順として扱う
  - **文書**: 人とモデルが判断の拠り所にするもの（仕様書・設計書・ADR・規約・README）。当たりは「事実・コード・決定・ほかの規約と食い違う、内部で矛盾する、このとおりにすると誤る」。好みや別案は当たりにしない。規約（CLAUDE.md・rules）を文書のままにするか指示文に寄せるかは、設計書の open で段 3 の後に決め、それまでは文書として数える
- triage が diff の各ファイルに種類を 1 つ割り当て、その値の集まりを回の種類にする。混ざった回は複数の種類を持つ。self-review にも持たせる
- 割り当てはパスの規則で、次の順に決める。md 以外は実装。md のうち、`SKILL.md` と、`commands/`・`agents/`・`prompts/`・プラグインの `references/`（実行時に読まない `design-notes/` を除く）の下にあるものは指示文。それ以外の md は文書。repo ごとに割り当てを宣言できるようにするかは、設計書の open で決める
- 指摘の種類は、その指摘のファイルに triage が割り当てた種類にする（観点を持たない agent の指摘も同じ）。diff の外のファイルを指す指摘も、同じ規則で決める
- 実装の中のコード・テスト・設定・migration・依存は、種類ではなく要素として、パスで機械的に記録する
- design-review は文書の種類の review として、同じ定義を写す（プラグインの間に依存を作らないので、正本と複製で持つ）

## 影響 (Consequences)

- **良い影響**: 混ざった回でも、指摘ごとに正しい当たりの定義で数えられる。指示文の指摘を、文書の基準ではなく手順の基準で数えられる
- **悪い影響**: triage にファイルから種類への表を作る手間が増える。指示文を見る専用の観点はまだ無い（今の doc-review の構成を当てるか、bug-detection を読み替えるかは、測った後に決める）
- **トレードオフ**: 回に 1 つの種類を付ける単純さと、指摘ごとに正しい基準で数える正確さを天秤にかけ、正確さを取った

## 適用方法 (Enforcement)

- 実装の後、ファイルから種類への割り当てを triage のスクリプトで機械的に決め、パスの規則の表を回帰テストで固定する（設計書の実装の単位 1）
- `review:completed` の `review_kinds` と `finding_ledger` の種類が 3 つの語彙に限られることを、publish の検証と回帰テストで強制する
- 割り当ての規則に当てはまらない新しい種類のファイル（新しい成果物）が出たとき、どれに入れるかは人の判断で、機械強制できない

## 検討した代替案

- **成果物の拡張子で 7 種類**: ADR-20261210183041 の代替案と同じ理由で採らない
- **実装と文書の 2 区分**: 指示文が文書に入り、モデルが実行する手順の誤り（参照切れ・分岐が割れる曖昧さ）を文書の基準で数えてしまう
- **回の種類だけ（指摘は回の種類を継ぐ）**: 混ざった回で、文書の指摘を実装の基準で数えてしまう
- **指摘ごとに agent が種類を決める**: 同じファイルへの指摘が agent によって違う種類になりうる。triage がファイルに割り当てる方が決定的

## 関連

- 関連 ADR: [[20261210183041-calibration-strata-by-hit-definition]]（区分を当たりの定義で切る）/ [[20261210183043-confidence-score-from-indicator-table]]
- 関連 Issue: なし
- 関連 design doc: `.claude/designs/20261210-confidence-calibration.md`（採用案の 1・2）
- 関連 knowledge: なし

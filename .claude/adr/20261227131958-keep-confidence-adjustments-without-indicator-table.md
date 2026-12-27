---
id: 20261227131958
status: accepted
phase: current
last-validated: 2026-12-27
supersedes: ["20261210183043"]
superseded-by: null
append_only: true
tags: [code-review, scoring, calibration]
---

# ADR-20261227131958: code-review の確信度は指標の表へ切り替えず、今の加減算を続ける

## ステータス

accepted（2026-12-27。校正の残りは、単位 3〜7 を 2026-12-19、単位 8 を 2026-12-22 に行わないと決めた）

## コンテキスト / 背景

- ADR-20261210183043 は、確信度（0〜100）の中身を「検証・根拠の種類・発現の条件」の組で表を引いて決め、ラベルが溜まったら今の方式と比べて切り替えると決めた
- その後、self-review と review の中核を Claude Code の組み込みの `/code-review` に置き換えた（GitHub #691・#712）。組み込みの出力には根拠の種類も発現の条件も無い
- 表の材料だった反証の判定も出ない。反証を含む、reviewer の結果を確かめ直す層を外したため
- 校正の単位 3〜7（抜き取りの確かめ役・ラベルの記録・精度の集計・種類に合わせた構成・方式の比較）は、reviewer の構成全体の校正を前提にしていた。その構成が無くなったので行わない（2026-12-19 決定 / GitHub #677）
- 単位 8（design-review への展開）も行わない。単位 3 をやめたので写す元の仕組みができず、design-doc には指摘を計測する経路が無い（2026-12-22 決定 / GitHub #677）

## 決定

- 確信度の中身を指標の組の表で決める方式へは切り替えない。`code-review/references/scoring-guide.md` の「confidence スコア加減算ルール」を使い続ける。対象は自前の reviewer の指摘で、組み込みの指摘は写し替えの固定値（`important` は 90、`nit` は 80）を使う（review では PR の会話のタグの分だけ加減算する）
- 確信度という 0〜100 の統合値と、報告マトリクスは残す（ADR-20261210183043 から引き継ぐ）
- 指標の記録（`finding_ledger`）は続ける。根拠の種類と発現の条件は、自前の reviewer（仕様整合・コメント整合・規約整合）の指摘に今も付き、機械で確かめて落とす規則も効いている
- 確信度と実際の当たり外れのずれが問題になったら、この ADR を supersede して扱い直す

## 影響 (Consequences)

- **良い影響**: 自前の reviewer の指摘の確信度は今の加減算だけで決まり、2 つの方式の値を並べて記録する必要が無い
- **悪い影響**: 確かめた結果・根拠の種類・自己申告が 1 本の数に混ざる問題は残る。外れた指摘のどこが悪かったかは、`finding_ledger` の指標を別に見る
- **トレードオフ**: 校正の精度と、対象の指摘が減った後に計測の仕組みを足す費用を比べ、費用の側を避けた

## 適用方法 (Enforcement)

- `finding_ledger` の記録は、publish の検証と回帰テスト（`.claude-plugin/scripts/tests/test_code_review_finding_ledger.py`）で強制済み
- 加減算の適用はオーケストレーターが行うので、機械では強制できない。規則の正本を `scoring-guide.md` の 1 か所に置き、手順（review の Step 6・self-review の Step 5）がそこを読む

## 検討した代替案

- **ADR-20261210183043 をそのまま残し、設計書だけに書く**: ADR だけを読んだ人が、表への切り替えがまだ予定にあると受け取る
- **自前の reviewer の指摘だけを校正して切り替える**: 対象が自前の reviewer 3 種の指摘だけになり、校正の仕組みを足す費用に見合わない
- **`finding_ledger` もやめる**: 自前の reviewer の根拠を確かめる規則と、指摘ごとの振り返りの材料が無くなる

## 関連

- 関連 ADR: [[20261210183043-confidence-score-from-indicator-table]]（置き換えた決定）/ [[20261210183041-calibration-strata-by-hit-definition]]（区分の切り方は今も種類の定義に使うので残す。severity ごとの目標の精度は、測らないので使わない）/ [[20261210183042-review-kinds-implementation-instruction-document]]（3 つの種類と記録は続くので残す。ファイルの割り当ては「プラグインの `references/`」ではなくディレクトリ名で決めていて、正本は `code-review/references/triage-guide.md` の `## 2.6`。design-review へ定義は写さない）
- 関連 Issue: GitHub #677・#691・#712・#718
- 関連 design doc: `.claude/designs/20261210-confidence-calibration.md`
- 関連 knowledge: なし

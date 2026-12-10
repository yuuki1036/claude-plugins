---
id: 20261210183041
status: accepted
phase: current
last-validated: 2026-12-10
supersedes: []
superseded-by: null
append_only: true
tags: [code-review, scoring, calibration]
---

# ADR-20261210183041: code-review の確信度の校正は「何を当たりとするか」で区分を切る

## ステータス

accepted（2026-12-10）

## コンテキスト / 背景

- code-review の確信度（0〜100）は、reviewer の自己申告に加減算と上限を当てた 1 本の数。これを報告マトリクスの切り線に当てて、報告するかを決める（`code-review/references/scoring-guide.md`）。報告した指摘のうち当たりだった割合は測っていない
- 精度を測るには、指摘を区分に分けて数える。区分の候補は、成果物の拡張子（コード・テスト・指示文・文書・設定・migration・依存の 7 つ）、review の回の種類（今の `review_mode`）、当たりの定義の 3 つだった
- 区分ごとにラベルの基準（当たりの定義）が要る。区分を誤るとラベルの基準が混ざり、細かくしすぎるとラベルが割れて層の件数が足りなくなる

## 決定

- 校正の区分は「何を当たりとするか」で切る。当たりの定義が同じものは 1 つの区分にまとめる
- 外したときの代償の差（migration のデータ損失と命名の不統一など）は、区分では分けず、区分ごとの severity の目安と、severity ごとの目標の精度で扱う
- 確かめやすさの差（repo の外の仕様やデータに頼る設定・依存など）は、区分では分けず、指摘ごとの指標（根拠の種類・発現の条件）で扱う
- 報告した指摘の目標の精度は severity ごとに 1 つで、区分には同じ値を当てる（BLOCKER 50% / CRITICAL 70% / MAJOR 80% / MINOR 90%）。区分ごとに変えるのは、測った結果に理由が出てから

## 影響 (Consequences)

- **良い影響**: 区分の中で当たりの定義が揃う。1 区分あたりのラベルが多くなり、層の精度が早く出る
- **悪い影響**: 代償の大きい要素（migration・依存）の精度は、区分としては出ない。要素ごとの精度は、ラベルが溜まった後に細かく測るまで分からない
- **トレードオフ**: 区分の細かさと、ラベルの集まりやすさを天秤にかけ、集まりやすさを取った

## 適用方法 (Enforcement)

- 実装の後は、指摘ごとの記録（`review:completed` の `finding_ledger`）の種類の値を、決めた語彙に限る。publish の検証（語彙の外の値で止まる）と回帰テスト（`.claude-plugin/scripts/tests/`）で強制する（設計書の実装の単位 1・2）
- 「区分を何で切るか」の判断そのものは、新しい区分を足すときに人が下すもので、機械強制できない。区分の切り方を変えるときは、この ADR を supersede する

## 検討した代替案

- **成果物の拡張子で 7 種類**: 当たりの定義はコード・設定・migration・依存で同じで、違うのは代償と確かめやすさだけ。区分を細かくするとラベルが割れ、migration・依存は長く件数が足りない
- **回の種類だけで数える（指摘は回の種類を継ぐ）**: md が 80% 未満の回は default-mode 1 つになり、その中の文書の指摘を実装の基準で数えてしまう

## 関連

- 関連 ADR: [[20261210183042-review-kinds-implementation-instruction-document]]（区分を 3 種類にした）/ [[20261210183043-confidence-score-from-indicator-table]]（統合値の作り方）/ [[20260703204045-surface-aware-report-threshold]]（high-risk surface の報告閾値）
- 関連 Issue: なし
- 関連 design doc: `.claude/designs/20261210-confidence-calibration.md`（「確定した前提」「検討した代替案」の区分の切り方）
- 関連 knowledge: なし

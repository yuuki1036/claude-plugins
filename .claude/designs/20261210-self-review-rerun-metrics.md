---
id: 20261210-self-review-rerun-metrics
title: self-review の回し直しの回数を review:completed に載せる
status: draft
phase: target
last-validated: 2026-12-10
supersedes: []
superseded-by: null
issue: "GitHub #643"
spec: null
adrs: []
tags: [code-review, metrics]
---

# self-review の回し直しの回数を review:completed に載せる

## TL;DR

self-review の publish が、その回が何回目の回し直しか（`reruns`・`max_reruns`・`at_cap`）と、同じ作業ツリーの前の Step 7 の結果（`prev_fix`）を payload の `rerun` に載せる。review-retro.sh の「self-review の回し直し」の節で、上限に達した回の割合と、直した行が次の回の見直しに数えられなかった回の割合を読む。

## 背景 / 課題

#446 で self-review の回し直しに上限を入れた（2026-11-29）。ところが回し直しの回数は review:completed の payload に入っておらず、metrics-update の比較表にも retro にもこの切り方が無い。上限で収まったかを計測で確かめられない（GitHub #643）。

## ゴール / 非ゴール

- **ゴール**: 回し直しの回数と、前の Step 7 の結果（直した行数と、次の回の見直しに数えられたか）を payload に載せ、retro で回数ごとの件数と割合を読めるようにする
- **非ゴール**: #446 より前の版との比較（回数を記録していないので比べられない）。新しいイベントの追加（2026-12-10 決定）

## 確定した前提

- publish（self-review の Step 6.4）は、その回の Step 7（`prior-fixes.sh before-fix` → 修正 → `after-fix`）より前に走る（`code-review/skills/self-review/references/step-7.md`）。その回が上限で止めたか・残った行は、publish の時点では決まらない
- 回し直しの状態は作業ツリーごとの記録（`review_path fixbase`）に `tree=` / `reruns=` / `next=` / `reviewed=` で残る（`code-review/scripts/prior-fixes.sh`）
- triage-signals.sh は `--since` の tree を size ファイルに書いていない（stdout の `## delta` にだけ出す）

## 採用案

- payload のトップレベル `rerun`（self-review の回だけ。`--embed` の回は Step 7 を通らないので載せない。publish が注入し、呼び出し側の値は捨てる）: `{schema: 1, reruns, max_reruns, at_cap, prev_fix?: {next, reruns, max_reruns, changed_files, changed_lines, rereviewed}}`
  - `reruns`: before-fix と同じ式（この回の `--since` が記録の tree と一致すれば記録の `reruns` + 1、それ以外は 0）
  - `max_reruns`: payload の `effort` から、prior-fixes.sh の `max_reruns()` と同じ表で決める。`at_cap` は `reruns` が `max_reruns` 以上の回
  - `prev_fix`: 記録に after-fix の `next=` があり、まだ載せていない回だけ載せる。`rereviewed` は記録の `reviewed=1`（Step 1 の review-started が書く。push-check の「見直し済み」と同じ判定）
- triage-signals.sh: `--since` を受けた回は、縮退した回も含めて size ファイルに `since_tree=` を書く（値が tree の ID の形のときだけ）
- prior-fixes.sh: after-fix が `changed_files` / `changed_lines` / `max_reruns` を記録に残す。新しいサブコマンド `rerun-state [--since] [--effort] [--mark]` が上の値を出し、`--mark` で記録に `reported=1` を付ける（同じ `prev_fix` を 2 回載せない。次の before-fix が消す）
- publish-review-event.sh: self-review の回に `rerun-state` を読み、payload に注入する。`--mark` を呼ぶのは publish が成功した回だけ（dry-run と失敗の回は印を付けない）
- review-retro.sh: 「self-review の回し直し」の節を足す（回し直し 0 回 / 1 回 / 2 回以上 / 上限に達した回の件数、前の Step 7 の `next` の内訳、直した行が次の回の見直しに数えられなかった回の割合）。⚠️ は出さない
- `orchestration-measurement.md` の `## 16` に `rerun` の行と効果の読み方を書く。計測ストアの語彙にも `rerun` を足す

## 検討した代替案

| 観点 | 案 A（採用）回数＋前回の結果 | 案 B Step 7 の後に別イベント | 案 C 回数だけ |
|------|------------|------|------|
| 上限で止めたか | 次の self-review の publish で分かる | 欠測なく分かる | 「上限に達した回」で近似 |
| 残った行 | 同上 | 分かる | 分からない |
| 欠測 | 系列の最後の Step 7 は、同じ作業ツリーで次の self-review が無いと欠ける | 無い | - |
| 変更の範囲 | code-review の script と `## 16` | イベントの表・event-bus・計測ストアの収集・集計の突き合わせ | 最小 |

- 案 B: 範囲が広がるので採らない
- 案 C: 残った行が読めないので採らない

## 設計判断ログ

- [local] `rerun` はトップレベルに置く（`review_scope` の下に入れない。範囲と回し直しは別の量）
- [local] `rereviewed` は `reruns` ではなく記録の `reviewed=1` で決める（`--since` の無い diff 全体の見直しも見直しに数える。push-check と揃える）
- [local] `--embed` の回には `rerun` を載せない。embed かどうかは transcript の申告（`lib/invocation.py` の `embed`）で決める（self-review の指摘で分かった。embed の回は `reruns` が 0 になり、分母に混ざる）
- [2026-12-10 決定] 2 つ目の指標は「直した行が次の回の見直しに数えられなかった回の割合」と言い直して残す。`prev_fix` を載せる回の Step 1 が publish より先に見直しを記録するので、偽になるのは次の回が `--staged` か別の tree を `--since` に渡した回だけ。見直さずに push した系列は `prev_fix` ごと載らない。その系列を数える経路（push-check が止めた回を数える）は別の作業にする
- [local] 載せた `prev_fix` には印を付け、二重に数えない。印を書けない回は二重に載りうるが受け入れる

## 未解決事項 (open)

- 計測ストア（private リポジトリ）の `vocab/payload_keys.txt` への `rerun` の追加は、この repo の外で行う。入れ子のキーと `next` の値まで語彙に要るかは、ストアの検査を読んで決める

## 実装ブリッジ (Implementation Bridge)

1. 実装着手の単位: 呼び出し元ワークフロー（feature-dev、GitHub #643）内で実装に継続する
2. 検証方法: `.claude-plugin/scripts/tests/` の `test_code_review_prior_fixes.py`・`test_code_review_scripts.py`・`test_code_review_diff_scripts.py` に足すテストと、`publish-review-event.sh --plugin code-review:self-review --dry-run` の stdout に `rerun` が載ること
3. 実装完了時の doc 更新手順: frontmatter の `phase: target` を `current` に、`last-validated` を更新する。実装と離れた箇所があれば追記する

## 関連

- 関連 Issue: GitHub #643 / #446 / #637
- 関連 spec: なし
- 関連 ADR: なし
- 関連 design doc: なし

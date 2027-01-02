---
id: 20270102111343
status: accepted
phase: current
last-validated: 2027-01-02
supersedes: []
superseded-by: null
append_only: true
tags: [guardrail-protect, hooks, performance]
---

# ADR-20270102111343: guardrail-protect の Bash の検査は 1 本の入口から起動し、public-leak-guard の異常終了は止める

## ステータス

accepted（2027-01-02）

## コンテキスト / 背景

- guardrail-protect は PreToolUse（Bash）に検査を 8 本登録していて、`ls` でも 8 本が同時に起動した。PC が混んでいると制限時間に間に合わず、検査なしで操作が進んだ（GitHub issue #884）
- 入口を 1 本にすると、1 つの検査が固まっただけで hook 全体が時間切れになり、ほかの検査が出した「止める」も失われる
- ADR-20261121162654 の影響の項は「guardrail-protect の hook が異常終了すると guard は黙って素通しになる」と書いている

## 決定

- Bash の PreToolUse には `bash-guards.sh` だけを登録する。8 本のスクリプトは残し、事前フィルタに当たったものだけを、入口が別プロセスで並列に起動する
- 事前フィルタは `hooks/lib/bash-guard-filters.sh` に置き、入口と各検査が同じ関数を呼ぶ
- 入口は、11 秒で終わらない検査を打ち切る（hook の timeout は 15 秒、public-leak-guard が自分で止まるのは既定 7 秒）
- public-leak-guard が強制終了や打ち切りで結果を返せなかった回は、Bash では止める。入口が途中で失敗した回も、公開につながる入力なら止める。ほかの検査の異常終了は、失敗を知らせて通す
- `onFailure: "block"` を使わないという ADR-20261121162654 の決定は変えない

## 影響 (Consequences)

- **良い影響**: 対象でないコマンドの CPU 時間が 1 回 121 ms から 14 ms になった（m1 で計測）
- **悪い影響**: public-leak-guard が強制終了した回は、`git diff` のような読むだけのコマンドも止まる
- **残る経路**: 入口そのものが起動できない・強制終了された回、入口が 15 秒の timeout に達した回（検査が全部抜ける）、`ps` が無く一時ファイルも作れない環境で検査が固まった回、MCP・ブラウザのツールでの異常終了は、今までどおり素通しになる

## 適用方法 (Enforcement)

- `.claude-plugin/scripts/tests/test_guardrail_protect_bash_guards.py` が、登録が 1 本であること、検査の一覧、打ち切り、異常終了の扱いを検査する

## 検討した代替案

- **8 本の判定を 1 つのスクリプトに書き直す**: プロセスは減るが、判定と文面のコードを動かすので、結果が変わらないことを確かめる範囲が広がる。1 つの失敗もほかの検査に及ぶ
- **hooks.json の `if:` で絞り込む**: 分解できないコマンドなどで起動する条件が検査ごとの判定とずれ、MCP の matcher と条件を 2 か所に持つことになる

## 関連

- 関連 ADR: [[20261121162654-defer-cc-engines-and-guardrail-onfailure-block]]（影響の項のうち、Bash での public-leak-guard の異常終了と、入口の途中の失敗だけがこの ADR で変わる）
- 関連 Issue: GitHub #884

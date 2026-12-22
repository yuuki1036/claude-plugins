---
id: 20261221-living-spec-ls-check-script
title: living spec の機械判定を ls_check.py にする（#738）
status: draft
phase: current
last-validated: 2026-12-22
supersedes: []
superseded-by: null
issue: "GitHub #738"
spec: null
adrs: []
tags: [project-hub, living-spec, maintain]
---

# living spec の機械判定を ls_check.py にする（#738）

## TL;DR

living spec の maintain が行う機械判定（段 1〜3・5〜8 と今も有効な決定）を、読むだけの Python スクリプト `project-hub/scripts/ls_check.py` にする。maintain の Phase 2 と hub skill の status の両方がこれを呼ぶ。判定の定義は `check-rules.md`、入力の契約は `format-spec.md` 9・10 節が正本のまま。

## 背景 / 課題

maintain は利用者が呼んだときにしか動かず、手元の living spec に maintain が拾えるはずの古さが残っていた（#738）。hub skill の status で living spec が変わるたびに回したいが、LLM が Bash で判定すると、1 回に SKILL.md・check-rules.md・format-spec.md の約 74KB と living spec 本体を読み、Bash を 10 回前後回す（概算。測っていない）。status のたびに回すには重い。

## ゴール / 非ゴール

- **ゴール**: 段 1〜3・5〜8 と今も有効な決定を、1 回の呼び出しで JSON に返すスクリプトを作り、maintain の Phase 2 をそれに差し替える
- **非ゴール**: 段 4（外部 URL の HTTP 確認）と段 9（LLM の判断）はスクリプトに入れない。段 4 はネットワークに依存し、段 9 は判断なので機械にできない。`/living-spec decision` の後には回さない

## 確定した前提

- 判定の定義は `project-hub/skills/living-spec-maintain/references/check-rules.md`、入力の契約は `project-hub/skills/living-spec/references/format-spec.md` 9・10 節が正本
- 段 6 の N は、living spec のある repo の `.claude/doc-freshness.json` の `thresholds.target`、無ければ 15（check-rules.md 段 6）。この repo の値は 15
- `.py` には SSoT pin を置けない（pin の走査は `*.md` だけ）
- 状態ファイルの書き込みは hub.py だけで行う（`project-hub/skills/hub/SKILL.md` の「状態ファイル」）
- 2026-12-21 決定（利用者）:
  - 判定はスクリプトで行い、maintain と hub skill の status の両方が呼ぶ。maintain の「専用スクリプトは起こさない」と、設計書 `20260715-living-spec-workflow.md` の同じ判断を取り下げる
  - `/living-spec decision` の後には回さない。decision は段 3 を書き込んだ直後に確かめており、書き込んだファイルは次の status で検査される
  - PR を 2 つに分ける。PR1 はスクリプト・テスト・maintain の差し替え、PR2 は hub.py の `ls-check` と status 9.6 の 1 行
  - 前回の hash は hub.py のサブコマンドが PJ の dir に書く

## 採用案

- CLI: `ls_check.py <path> [--today YYYY-MM-DD] [--repo-root DIR]`。読むだけで、ファイルには書かない
- 出力（JSON）: `path`・`today`・`findings`（stage・severity・code・line・message・fix）・`counts`・`by_stage`・`skipped`・`freeze`・`stale_days`・`active_decisions`・`source_urls`（コメントを除いた「参照ソース」の外部 URL と行番号・段 4 で渡す形の `request_url`・途中で切ったかを示す `truncated`。`parsed: false` なら null）・`parsed`・`stages_run`
- 出力の大きさ: maintain が JSON をそのまま読むので、欠番の一覧を ID の番号の大きさで膨らませない。欠番は範囲でまとめ、並べる番号は 20 件までにする
- exit code:
  - 0: 判定できた（指摘の有無によらない）。frontmatter・必須セクションが取れない fail-closed も 0 にして、`parsed: false` と段 1 の Critical を返す
  - 2: 引数の誤り（argparse と、`--today` が日付として読めない回）。python3 がスクリプトを開けない回も 2 になるので、SKILL 側は living spec の指摘にしない
  - 3: 対象のファイルが無い・読めない。SKILL 側が段 1 の Critical として報告する
  - 4: 想定外の例外
- 前処理: HTML コメントを perl の `s/<!--.*?-->//gs` と同じく除去し、残った各行に元の行番号を持たせる。行は `split("\n")` で割る
- 正規表現: `format-spec.md` 9 節の文字列をテンプレートとして持ち、`CELL`・`ISSUES`・`ISSUE` を展開する。9 節は `perl -CSD` で読むので、`\s` は全角空白も含め、`\d` だけ ASCII の数字に絞る。テストが 9・10 節との一致を確かめ、pin の代わりにする
- 段 6 の N: living spec のある repo（`.claude/living-specs/` の 2 つ上か、`--repo-root`）の `.claude/doc-freshness.json` の `thresholds.target`（正の整数）。無ければ 15。経過日数が N を超えた行を出す
- 呼び出し元:
  - maintain の Phase 2 が段 1〜3・5〜8 をこのスクリプトで判定し、段 4 は従来の curl のまま。URL は出力の `source_urls` から取る
  - hub.py の `ls-check`（PR2）は `check()` を import して呼ぶ。hub skill の status の 9.6 が、タイムラインに書いた後に（書くものが無かった回も）毎回呼ぶ

### hub.py の `ls-check`（PR2）

- 前回との比較: living spec の中身の sha256・段 6 の閾値・判定した日付・スクリプト（`ls_check.py` と hub.py）の sha256 と、出した `line` を PJ の dir の `ls_check.json` に持つ。`line` のほかの 4 つがすべて同じなら回さない。段 6 は経過日数で判定するので、中身だけを比べると、ファイルが変わらないまま閾値を超えた行が出てこない（2026-12-22 決定）。スクリプトの sha256 は、判定や文面を直した版に更新した日に旧版の結果を返さないために比べる
- 出力の `status`: `checked` / `unchanged` / `unreadable`（CLI の exit 3 にあたる）/ `failed`（exit 4 にあたる）/ `no_living_spec`。どれも exit 0。`unreadable` と `failed` は記録を書かず、次の status で回し直す。判定できたのに記録を書けなかった回は `checked` のまま、`line` に記録できない理由を添え、次の status で回し直す
- 出力の `line`: 利用者に出す 1 行。件数と段、または判定できなかった理由。書式の不備か番号の重複で判定できなかった段（`parsed: false` の段 2 以降と、`skipped` の `undecided` が true のもの）があれば、その旨も添える。凍結・先送りで段 6 の対象から外した分は添えず、`checked` の回の `skipped` にだけ出す。`unchanged` は前回の `line` を返す（前の回が利用者に出す前に途切れても、残っている指摘が消えないように）。指摘も添える事柄も無い回と `no_living_spec` は null

## 検討した代替案

| 観点 | 案 A: スクリプト（採用） | 案 B: hub skill だけスクリプト | 案 C: LLM が Bash で判定 |
|------|------------|------|------|
| 1 回の消費 | Bash 1 回・出力数行 | 案 A と同じ | 文書と living spec を読み、Bash を 10 回前後回す |
| 判定の実装 | 1 つ（テストで固定） | 2 つ（スクリプトと maintain の手順） | 1 つ（手順の文書） |
| ずれの止め方 | テストと 9 節の一致の検査 | 片方だけ直るとずれる | 実行のたびに LLM が読む |

- 案 B: 同じ判定の実装が 2 つになり、片方だけ直したときにずれる
- 案 C: status のたびに回すには重い

## 設計判断ログ

- [local] 読めないファイルは exit 3 にし、findings の JSON を偽造しない（2 は python3 と argparse も使うので、スクリプトの側の失敗と分ける）
- [local] 暦として成り立たない日付（`2026-13-40`）は段 1 の Critical にする
- [local] `last_updated` が無い・2 行以上あるときは、段 7 を skip したと明示する
- [local] 段 6 で先送りとして外した件数は、確定でない行だけを数える
- [local] 段 6 の N を cwd ではなく living spec のある repo から読む。挙動が変わるので CHANGELOG に書く
- [local] 段 6 の repo は symlink を辿らずにパスから決める。辿ると、共有の dir へのリンクで別の repo の設定を読む
- [local] HTML コメントを改行に置き換える方式は採らない。コメントで 1 行にまとまる行を割ってしまい、段 1 が偽陽性を出す

## 未解決事項 (open)

なし。

## 実装ブリッジ (Implementation Bridge)

1. 実装着手の単位: CP-177 の feature-dev で実装する（PR1）。触るファイル:
   - 新規: `project-hub/scripts/ls_check.py`・`.claude-plugin/scripts/tests/test_project_hub_ls_check.py`
   - 変更: `project-hub/skills/living-spec-maintain/SKILL.md`（Phase 1・2）・`project-hub/skills/living-spec-maintain/references/check-rules.md`・`project-hub/README.md`・`.claude/designs/20260715-living-spec-workflow.md`
2. 検証方法:
   - 回帰テストの内容: 正しい文書で 0 件になる基準、段ごとの fixture、偽陽性の境界（コメント内の記入例・`D20` の中の `D2`・子 bullet・旧 4 列・凍結・先送り・見直しの連なり）
   - 実物の確認: template を展開したファイルで 0 件になること
3. 実装完了時の doc 更新手順: PR1 がマージされたら `phase: current` に、`last-validated` をその日に更新する。PR2 で変えた点は追記する

## 関連

- 関連 Issue: GitHub #738
- 関連 spec: なし
- 関連 ADR: なし
- 関連 design doc: `20260715-living-spec-workflow.md`

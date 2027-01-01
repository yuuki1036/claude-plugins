---
id: 20261217-self-review-builtin-core
title: self-review の中核を組み込みの /code-review high に置き換える（#691 PR1）
status: approved
phase: current
last-validated: 2026-12-18
supersedes: []
superseded-by: null
issue: "#691"
spec: null
adrs: []
tags: [code-review, self-review]
---

# self-review の中核を組み込みの /code-review high に置き換える（#691 PR1）

## TL;DR

self-review の指摘を探す部分（triage・explorer・観点別 reviewer・反証・meta・skeptic）を、subagent で包んだ Claude Code 組み込みの `/code-review high` の呼び出しに置き換える。仕様違反を探す spec-compliance の reviewer は包む側で 1 体残す。レポートの定型・FINDINGS_JSON・引数の約束は保ち、計測に組み込みの分を足す。

## 背景 / 課題

GitHub #691。main に入った後でバグが見つかった 3 つのコミットで比べると、組み込みの high は期待した指摘を self-review と同じだけ見つけ、費用は約 1/11、時間は約 1/7 だった。この結果から、中核を組み込みに置き換えると決めた（2026-12-15 決定）。組み込みには回ごとの文脈が届かないので、Issue の仕様に照らす spec-compliance の reviewer は包む側で 1 体残す（2026-12-17 決定）。

## ゴール / 非ゴール

- **ゴール**: PR1 として、#691 の単位 1〜3、コメントの 3 点（仕様違反を探す段・組み込みを呼ばずに終えた回の表示・包む指示の手書き判定）、spec-compliance の reviewer、#665 を入れる
- **非ゴール**: 単位 4 の整理（review と共有の references・scripts・テスト・recall fixture）は PR2。単位 5（feature-dev）は PR3。PR の `/code-review:review` の中核は #693 で別に決める

## 確定した前提

- 組み込みを subagent から呼ぶと fork で動く。fork の meta.json は `parentAgentId`（包んだ subagent の agentId。ファイル名の id と一致）と `spawnDepth: 2` を持ち、`toolUseId` と forked-skill の sidecar は無い。各行に `version`（CC の版）と usage がある（2026-12-17 の実測）
- target にブランチ名だけを渡すと、そのブランチと origin/HEAD の差だけを見る（同じ実測）
- target 省略時は、現在のブランチの commit と未コミットの変更を見る。Opus 5 の medium / high では upstream と比べ、push 済みの commit を飛ばす。Opus 5.5 で max 未満は pre_existing と nit を既定で隠し、`--include-nits --include-pre-existing` で出す（https://code.claude.com/docs/en/code-review-local ）
- 外向きの約束の読み手: Step 6 の定型は `evals/fixtures/recall/judge.py`・`code-review/scripts/lib/report_template.py`・`code-review/hooks/scripts/publish-guard.sh`・feature-dev（**範囲** 行）が、FINDINGS_JSON は `feature-dev/scripts/gv-loop.py` が読む。feature-dev は `step-1.md#1` と `step-6.md#6` を pin している
- `measure-tokens.sh` の `_handwritten` は、`focus/` でも `specialist/` でもない prompts のテンプレートを渡した指示を手書きに数えない

## 採用案

minimal-changes。既存の部品（triage-signals・plan の spec_source・md-polish・design-review・機械層・Step 5〜8・publish・finding_ledger）をそのまま使い、指摘を探す部分だけを置き換える。

- Step の並び: 1 → 1.7 → 2（構成の判定）→ 3（一括発行）→ 4（写し替えとスコープの判定）→ 5 → 6 → 6.4 → 6.5 → 7 → 8。step-1.4・1.5・3.9・4.5・4.6・4.7・4.8・4.9 を消す
- 包む agent: `code-review/references/prompts/builtin-review.md`。opus・effort high。Skill `code-review` を args `high --include-nits --include-pre-existing --max-findings all [target]` で 1 回呼び、JSON 配列を改変せずに囲みで返す。Agent は起動しない
- target: `code-review/scripts/builtin-target.sh` が git の状態から決める。未コミットが無ければ `<base>...HEAD`。あれば省略し、push 済みの commit を飛ばした数（組み込みを動かすモデルが Opus 5 の回だけ。公開 docs では Opus 5 の medium / high だけが upstream と比べる）と、base が origin の既定ブランチと違って起点がずれたこと（`default_base_differs`。origin/HEAD が無ければ `unknown`）を **範囲** 行に書く。`--since` の回は前回から変わったファイルのパスに、前回の指摘のファイル（`## prior-fixes`）を足して渡す（前回の修正を組み込みにも見せる）。削除したファイルは除き、全部が削除なら target を省く。paths で失敗して既定に落としたときのために同じ 2 つの値も出す。`--staged` は組み込みには同じ規則の範囲を渡し、自作の部分は staged の diff を見て、広く見たことを **範囲** 行に書く
- 一括発行の wave: 包む agent（必須）・spec-compliance（仕様ソースがあるとき。`plan-reviewers.sh` の spec_source を流用）・コメント推敲の専任 agent（diff でコメントの行を変えたとき）・Markdown 推敲（今の条件）
- 写し替え: important → CRITICAL / 90、nit → MINOR / 80、pre_existing → 「既存の問題」の節（番号なし・FINDINGS_JSON に入れない）。focus は `builtin-review`。組み込みの指摘はマトリクスと閾値だけを通す
- 単位 2: オーケストレーターが、Issue の典拠（file:line）を示せた指摘だけを外す・下げる。理由はレポートの節に残し、finding_ledger には withdrawn で記録する
- 引数: `--focus` / `--exclude` は spec-compliance と別枠にだけ効く（組み込みには効かないと引数の説明に書く）。`--reviewer-model` は spec-compliance のモデル
- 計測: `measure-tokens.sh` に `layers`（builtin / wrapper / spec_compliance の usage・所要・CC の版・モデル）を足す。fork は `parentAgentId` で包む agent の部分木として数える。publish に `builtin_run` / `spec_run` を載せ、gap に `builtin-not-invoked`（レポート末尾に 1 行追記）と `builtin-relay-mismatch` を足す
- #665: spec-compliance は仕様を全文読む。節を絞って読むときは、その節で使う語を定義している節も「定義のために足した」と示して読む

## 検討した代替案

| 観点 | 案 A（採用）: 1 PR | 案 B: 計測を先に別 PR | 案 C: 写し替えをスクリプトで |
|------|------------|------|------|
| PR の数 | 1 | 2 | 1 |
| 後方互換 | 手順と計測を同時に変える | 計測だけで単独にマージできる | A と同じ |
| 写し替えの正しさ | LLM が表に従って写し、publish が件数を突き合わせる | A と同じ | 機械で決まるが、spec-compliance と通し番号を混ぜられない |

- 案 B は PR が増えるので採らなかった
- 案 C は報告の通し番号の振り方が合わないので採らなかった
- 包む agent を sonnet にする案は採らなかった。2026-12-18 の計測で、fork は包む側のモデルと effort を継いだ（下の「確かめたこと」）。sonnet で包むと組み込みのレビューまで Sonnet で動く

## 設計判断ログ

- [local] 包む agent は opus。fork のモデル・effort が包む側に依るかを `builtin_run.model` と `builtin_run.wrapper.model` で記録する
- [local] 包む agent は opus のまま据え置く（2026-12-18 決定）。fork は包む側のモデルと effort を継ぐので、下げると組み込みのレビューの重さまで下がる
- [local] 包む agent が失敗したら 1 回だけ起動し直し、それでも失敗した回は総合判定を Needs work にする
- [local] pre_existing は G-V ループに入れない（FINDINGS_JSON に入れない）

## 確かめたこと（2026-12-17 の self-review の実行）

- `review:completed` に `builtin_run.invoked=true` が載った。fork と包む agent のモデルはどちらも `claude-opus-5-5`（セッションも Opus 5.5）で、CC は 2.1.347
- target に複数のパスを空白区切りで渡すと、組み込みはそのパスを見て ok を返した
- 公開 docs の target の例に revision range（`main...my-feature`）がある
- 組み込みの docs によれば、level を付けずに打った `/code-review` は利用者が最後に打った level を使い、`--max-findings` も利用者が打った値を覚える。`claude -p` で渡した値は覚えないとある。self-review のように Skill として呼んだときに渡した値を覚えるかは書いていない。2026-12-17 に m1 で確かめたのは、self-review の後に `--max-findings all` が残らないことだけで、level が残るかは確かめていない（PR1 では「level は残る」と書いていた。2026-12-18 に訂正）

## 確かめたこと（2026-12-18 の包む agent のモデルの計測）

- sonnet・effort high で包んだ agent から組み込みを `high code-review/scripts/builtin-target.sh` で 1 回呼んだ（m1・CC 2.1.347）
- fork の meta.json は model `claude-sonnet-5-5`・`modelNotNamed: true`・spawnDepth 2 で、親は包む agent だった。fork の transcript の応答 12 件はどれも `claude-sonnet-5-5`、effort は high だった
- PR1 以降の `review:completed` 4 件（2026-12-17）は、`builtin_run.model` と `builtin_run.wrapper.model` がどれも `claude-opus-5-5` だった
- 結論: fork は包む側のモデルと effort を継ぐ。公開 docs（skills・sub-agents・code-review）は継承先を書いていないので、CC の版が変わったら `builtin_run.model` で見直す
- 見直しの経路（2026-12-18 決定 / #706）: metrics-update が `builtin_run` を CC の版ごとに集計し、前回の記録以降に初めて現れた版を前の版と並べる。cc-catch-up の無人モード（`--unattended`）は、版が上がった日に CHANGELOG を読み、組み込みの `/code-review` について確かめる点をレポートに出す

## 未解決事項 (open)

- ~~コードとコメントの食い違い（旧 comment-accuracy の A 系統）を見る係が無い~~ → #701 で解消（2026-12-18 決定）。comment-accuracy の reviewer を、置き換えの前と同じ条件（コメントの追加・変更か `behavior-change`）で 1 体足した。出すのは A 系統だけで、推敲（B 系統）は専任の agent のまま。上の採用案の一括発行の wave・`--focus` / `--exclude` の効く範囲・`layers` と publish の注入にも、この reviewer（`comment_accuracy` / `comment_accuracy_run`）が加わる。組み込みと同じ箇所を指摘したときは組み込みの指摘を残す（仕様整合との重複は今までどおり仕様整合を残す。2026-12-18 決定）。組み込みがこの種の食い違いを十分に拾うと測れたら、外すかを見直す（#701 の案 4）
- ~~CLAUDE.md が指す先の規約の文書と照合する係が無い~~ → #774 で解消（2026-12-24 決定）。組み込みは CLAUDE.md の本文を見るが、リンク先の文書を読むとは限らない。CLAUDE.md / AGENTS.md が規約の文書を指す回だけ、claude-md-compliance の reviewer を 1 体足す。候補はスクリプト（`rule_links.py`）が出し、名前で決められないものは進行役が行を読んで決める。組み込みと同じ箇所を指摘したときは規約整合の側を残し、severity は高い方を採る（残した指摘の `focus` は `claude-md-compliance` になるので、feature-dev の G-V ループは、組み込みだけが出した回の同じ指摘と結び付けられない。受け入れる）。一括発行の wave・`--focus` / `--exclude` の効く範囲・単位 2（スコープの判定）・`layers` と publish の注入にも、この reviewer が加わる。コメント推敲には同じ文書を渡し、規約に反する文面を提案させない（2 観点は変えない）。規約が判断を任せた先は開かない決まりだったが、任せた先の規約に修正案が反した実例があり、指摘か修正案に関わる箇所だけは reviewer が読むようにした（#869）。機械の抽出は 1 段のままにし、起動の条件は変えない
- ~~書いた値が、読む側で同じ値に読み戻せるかを見る係が無い~~ → #709 で解消（2026-12-25 決定）。係は増やさず、comment-accuracy の reviewer に「書いた値の読み戻し」を足した（指摘の冒頭に `[読み戻し]`、出力に `## write-readback`）。起動条件に、別の箇所で読まれる形式へ値を書いた回を加えた。候補は `triage-signals.sh` の `format-write` が出し、既存の 2 シグナルが無い回だけ進行役が候補を見て決める。候補を見ても決められない回は、見逃さないように起動する。組み込みなど、ほかの指摘と重なるときは、別々に採点してから 1 件にまとめる（先にまとめると、一方のタグや上限がもう一方にも効き、単独なら報告に載る指摘が消える）。severity の高い方を残し、同じなら `[読み戻し]` の側を残す。残した指摘の `focus` は `comment-accuracy` になるので、feature-dev の G-V ループで結び付かないことがあるのは #774 と同じに受け入れる。単位 2（スコープの判定）も `[読み戻し]` の指摘に当てる。#784 までの直近 60 件のマージで測ると、`format-write` に当たる 18 件はどれも既存のシグナルがあり、起動は増えない。この係が起動した回で読み戻しの見逃しが 2 件見つかったら、専任の係に分ける
- SSoT pin だけを打ち直し、本文が古いままの消費サイトがある。feature-dev の phase-6.md・review-loop.md ほかは PR3 で本文を合わせた（2026-12-18）。共有 references は PR2 で、Issue と self-review の指摘が挙げた行を直し、self-review の節の多いファイル（orchestration-guide・orchestration-dynamic-rounds・triage-dynamic-gates）の冒頭に「self-review の記述は #691 より前のもの」と注記した。ほかのファイルの self-review の記述は全行を見ていない。self-review だけの節・分岐（triage-guide.md `### 6.5`・reviewer_plan.py の `--prior` / `--focus` / `--exclude`）は PR の review の中核の置き換え（#693）と合わせて片付ける

- 組み込みを Skill ではなく `claude -p` で呼ぶ案。docs によれば `-p` で渡した level と `--max-findings` は記憶されないので、利用者の次の `/code-review` に self-review の値は残らなくなる。費用と transcript の取り方（fork の計測が別セッションになる）を見て決める
- ~~`--embed` で組み込みが失敗した回に、feature-dev の gv-loop が 0 件を成功と読む~~ → PR3 で解消（2026-12-18）。gv-loop は FINDINGS_JSON の `missing_coverage` の `builtin-review` を読み、`reason=builtin-failed` で止める。self-review の出力は変えていない

## 実装ブリッジ (Implementation Bridge)

1. 実装着手の単位: feature-dev の中で実装に継続する（PR1）。commit の順は、計測の下地 → `builtin-target.sh` → 新しい手順 → docs → 版上げ
2. 検証方法: 回帰テスト（`builtin-target.sh`・measure-tokens の `layers`・publish の新しい gap）と、`/code-review:self-review` の実行で `review:completed` に `builtin_run.invoked=true` が載ること
3. 実装完了時の doc 更新手順: frontmatter の `phase: target` を `current` に、`last-validated` を更新する。実装と乖離した箇所は追記し、方式ごと変わったなら supersede する

## 関連

- 関連 Issue: #691、#665、#667、#648、#693
- 関連 spec: なし
- 関連 ADR: なし
- 関連 design doc: 20261210-confidence-calibration

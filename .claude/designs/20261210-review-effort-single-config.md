---
id: 20261210-review-effort-single-config
title: review 系の effort 分岐をやめ medium の構成 1 本にする
status: draft
phase: target
last-validated: 2026-12-10
supersedes: []
superseded-by: null
issue: "GitHub #655"
spec: null
adrs: []
tags: [code-review, effort]
---

# review 系の effort 分岐をやめ medium の構成 1 本にする

## TL;DR

code-review の review 系スキルから実行時 effort（`${CLAUDE_EFFORT}`）による分岐を外し、いまの medium の値（explorer 2 / reviewer 4 / specialist 3・回し直し 1 回）に固定する。止まっていた動的層は変更の内容で起動する。skeptic は high-risk surface で、反証は BLOCKER/CRITICAL か緩和帯の指摘があるときに、meta は BLOCKER/CRITICAL があるときに起動する。Round 2 は経緯だけを残して外す。

## 背景 / 課題

opus-5-5 以降、self-review は medium で直接起動するのが標準になり、xhigh/max でしか動かない層（meta・skeptic・Round 2）と high 以上でしか動かない反証は、ほぼ起動しなくなった。effort ごとの分岐は手順と測定の母集団を割るだけで、変更の中身に応じた深さの調整になっていない（GitHub #655）。

## ゴール / 非ゴール

- **ゴール**: review / self-review / review-guide / review-triage / metrics-update から `${CLAUDE_EFFORT}` の分岐を消す。動的層は変更の内容（surface・指摘の重さ）で起動する。計測は gate_schema で新旧の母集団を分ける
- **非ゴール**: 他プラグインの effort 分岐（別 issue）、frontmatter の `effort: high`（#631）、MAJOR の膨張（#221）。reviewer の effort をどの値にするかは recall fixture の計測で決め、この変更には入れない

## 確定した前提

1. 反証レイヤーは「BLOCKER/CRITICAL が 1 件以上」または「high-risk surface の緩和帯（CRITICAL 70-79 / MAJOR 85-94）の指摘が 1 件以上」で起動する（利用者が決定）。meta-reviewer は BLOCKER/CRITICAL があるときだけ（#655 のとおり）。
2. metrics-update は、検証 agent を使わない分岐では high の経路を残す（候補を絞らない・`## 15` を書き換える）。外すのは検証 agent だけ。
3. feature-dev/ への変更は 2 つに限る。pin の打ち直しと、phase-6.md の effort 連動の記述の書き換え。feature-dev は PATCH で上げる。
4. skeptic の起動条件が変わるので、gate_schema を 5 に上げて別の母集団として集計する（#264 のロールバック条件はこの母集団に掛け直す）。
5. Round 2 は本文を消し、経緯だけを残す（利用者が決定）。
6. reviewer の effort を決める recall fixture の計測（有料・約 130 USD）は PR の後に回す（利用者が決定）。

## 採用案

### 1. 変更リスト（file:line）

凡例:
- **[正本 PIN]** = SSoT pin が掛かった節の変更。消費サイトの打ち直しが要る。
- **[消費 PIN]** = その pin を持つ側。
- **[pin 削除]** = 要約先が消えるので pin 行を消す。

#### A. スクリプト

| ファイル | 行 | 変更 |
|---|---|---|
| `code-review/scripts/lib/reviewer_plan.py` | :42 / :54-58 / :65 / :67 | `DESIGN_EFFORTS`・`EFFORT_CAP`・`EFFORTS`・`REDUNDANT_EFFORTS` を消し、`CAP = {"reviewer": 4, "explorer": 2, "specialist": 3}` に置き換える（2 節で詳述） |
| 同 | :87 / :95 | RULE_HINT `redundant-not-allowed` / `not-plan-row` から xhigh/max の言及を消す。「冗長ペアは起動しない（#655）」にする |
| 同 | :129-207 `_assign` | `effort` 引数を外す。:137 / :162 / :164 / :182 の design_effort 条件を消す |
| 同 | :225-319 `compute_plan` | `effort` 引数と effort_source を消す（:228-230）。:254 は CAP を参照する。reason を `effort-cap` から `fixed-cap` に、cap_source を `effort` から `fixed` に変える（:270-286） |
| 同 | :331-333 render_plan | 出力キーから `effort` / `effort_source` / `effort_cap` / `redundant_pairs` を消す |
| 同 | :382-463 check_table | :385-386 の effort / design_effort と :424 / :443 の REDUNDANT_EFFORTS を消す。重複行は常にエラーにする |
| 同 | :608-611 / :692 | `--effort` の検証と argparse を消す（allow_abbrev=False なので、残った呼び出しは exit 2 で落ちる） |
| `code-review/scripts/plan-reviewers.sh` | :5 | usage から `--effort` を消す |
| `code-review/scripts/prior-fixes.sh` | :10 / :13 / :99 / :325 | usage から `--effort` を消す |
| 同 | :23 / :27（コメント）/ :59-67 `max_reruns()` / :84 / :94 / :96 | 関数と EFFORT の解析を消す。`readonly MAX_RERUNS=1` を置き、「feature-dev の G-V ループの表とは別の値（#655）」と 1 行添える |
| 同 | :156 / :264 | `MAX=$MAX_RERUNS` にする。:277 のコメント「hook からは effort が見えない」は「hook は上限を再計算しない」に直す |
| `code-review/scripts/publish-review-event.sh` | :375-395 | RR_EFFORT と `RR_ARGS=(--effort …)` を消す。:378 のコメントも直す |
| 同 | :699-705 SKIP_REASONS | **値は残す**（旧 payload の語彙）。コメントで `effort`（3 層）と `size-tier`（meta）を退役語彙と明記する |
| 同 | 新規（SKIP_REASONS の直後） | `RETIRED_SKIP_REASONS = {"adversarial_verify": ("effort",), "recall_skeptic": ("effort",), "meta_reviewer": ("effort", "size-tier")}` を足す。該当したら gap `payload:<field>.skip_reason.retired` と stderr の WARN を出す（fail-fast にはしない。3 節の Hook-first の判断） |
| 同 | :798-807 SCHEMA_MARKERS | adversarial_verify の gate を 2 から 3、recall_skeptic を 4 から 5、meta_reviewer を 3 から 4 に上げる |
| 同 | :956-962（コメント） | 「Round 2 の圧縮を決める `cap_source` を得るための呼び出し」を消す（ロジックは変えない） |
| 同 | :1060（コメント） | 「effort / config / scope / emergency」から effort を外し、「旧版は effort もありえた」と添える |
| `code-review/scripts/review-retro.sh` | :859-886 apx_layer_of / EFFORT_SPLIT_NOTE | `effort_fixed(p)` を足す。新しい構成の回は effort を問わず主層に入れる。注記の文言も直す |
| 同 | :1402-1413 effort_band / :1416 layer_stats | adversarial の gate_schema 3 以上の回は帯 `fixed` に入れる |
| 同 | :1592-1605 | skeptic_gated の下限を 3 から 5 に、meta を 3 から 4 に上げる。adversarial は 2 のまま |
| 同 | :2287 / :2306 / :2317 | シグナル文言を直す。「gate_schema 3 以上 = xhigh/max 起点」を「gate_schema 5 以上 = surface 起点（effort 非依存 / #655）」にする。meta も同様に直す |
| 同 | :2990-3010 | 反証の不発の effort 帯の注記に `fixed` 帯を加える |
| 同 | :1606-1613 round2 | **触らない**（過去データ）。新しい回は `agents.round2: 0` を書くので「round2 0/N」が出続けるが、事実なので残す |

#### B. 参照ドキュメント（code-review/references）

| ファイル | 行 | 変更 |
|---|---|---|
| `triage-dynamic-gates.md` | :4 / :5 | dynamic-rounds#6 の pin を **[pin 削除]**（#10 の pin は残し、打ち直す） |
| 同 | :13-15 節表 | Round 2 を「起動しない」と書く |
| 同 `## 8` **[正本 PIN: dynamic-rounds:6]** | :21-54 | Phase 5.5 を 2〜3 行に縮める：「起動しない（2026-12-10 決定 / #655）。手順と根拠は design-notes/orchestration-rationale.md の新節」 |
| 同 | :58-63 | meta の起動条件を「BLOCKER/CRITICAL が 1 件以上」だけにする。effort・MAJOR 3 件経路・small 帯除外を消す |
| 同 | :67-71（MAJOR 経路の根拠） | design-notes へ移す |
| 同 | :73-76 | ロールバック・retro の層分けを gate_schema 4 以上に直す |
| 同 | :78-83 | 起動タイミングは「reviewer wave の後、反証と同じ wave」のまま。Round 2 後の記述を消す |
| 同 | :93-103（effort 適応表と small 帯の説明） | 削除 |
| 同 | :105-110 | `enable_adaptive_rounds` の行を削除 |
| 同 `## 8.5` **[正本 PIN: dynamic-rounds:7]** | :139-140 | effort ゲートを「high-risk surface を含む回だけ（effort を問わず）」に変える |
| 同 | :143 | `--since` / `--rereview` の例外は残す |
| 同 | :144 / :146-193 | ロールバック節の gate 3/4 の記述（:163）に「gate 5 = surface 起点（#655）」を足す |
| 同 | :165-185 監視 jq | ①を「gate_schema 5 の回で surface=false かつ再レビュー・delta でないのに fired=true が 0 件」に書き換える。②の価値率は母集団を gate 5 に替える |
| 同 | :187 / :210 | 撤去条件と userConfig の文言を直す |
| 同 `## 9` **[正本 PIN: dynamic-rounds:8]** | :227-231 / :310-318 | effort 表と effort 適応を削除 |
| 同 | ゲート | 「BLOCKER/CRITICAL が 1 件以上（F4 は未決事項 1）かつ高 band（BLOCKER 60-94 / CRITICAL 80-94）の対象が 1 件以上。対象 0 件は `no-eligible-findings`」 |
| 同 | :273-287 再監視 | :286 の skip 理由の列挙から effort を外す |
| 同 | :289-292 | 「全 effort 共通」を「常に」にする |
| 同 | :294-296 F4 | 「high でも」を消す。条件は未決事項 1 に従う |
| 同 | :320-322（xhigh の緊張） | 削除 |
| 同 | :324-326 | userConfig を直す |
| `orchestration-dynamic-rounds.md` | :4-10 pin | 正本側の変更に合わせて打ち直す。消える節を指すものは削る |
| 同 | :14-19 表 | `## 6` を「起動しない」と書く |
| 同 `## 6` **[正本 PIN: triage-dynamic-gates:4、review step-5.5:3、self-review step-4.5:5]** | :29-47 | 見出しだけ残し（節番号を維持）、本文は「起動しない（2026-12-10 決定 / #655）」の 1 段落にする。手順本体は design-notes へ移す |
| 同 `## 7` | :51 / :54 | 実行順の「Round 2 後」を消す |
| 同 `## 9` | :68-69 / :71 / :83 | effort ゲートと effort skip の言及を消す |
| 同 `## 10` **[正本 PIN: triage-dynamic-gates:5]** | :87 / :89 / :101-103 | 「Round 2 後」を「reviewer wave の後」に直す。high/xhigh の対象選定を高 band に一本化する。「他の 4 つの skip 理由（effort/config/scope/emergency）」を config/scope/emergency に直し、「既定 high」を消す |
| `orchestration-guide.md` | :5 / :14 | 「effort 適応」の参照と、表の `## 6` Round 2 を「起動しない」に直す |
| 同 `## 0` **[正本 PIN: dynamic-rounds:4、review-guide step-3:2、review step-4:2 / step-5:2、self-review step-3:2 / step-4:2]** | :34 | 「追加 explorer / 再起動 reviewer」を削除 |
| 同 `## 0` | :38 | 「次の wave（Round 2）へ回すか」を消し、「列挙をやり直して 1 メッセージで出し直す」だけにする |
| 同 `## 5` **[正本 PIN: triage-dynamic-gates:6、review SKILL.md:22、self-review SKILL.md:20、review-guide step-3:4、review step-4:5 / step-5:6 / step-6:5、self-review step-3:3 / step-4:5 / step-5:5]** | :155 | reviewer の effort は固定 `high`。連動の記述を消す |
| 同 `## 5` | :160-168 表 | 列「既定 high で起動するか」を「起動条件」に替える。行を「explorer medium（Round 2 の追加分を削除）/ reviewer high / skeptic max：surface / meta max：BLOCKER/CRITICAL 1 件以上 / 反証 high：BLOCKER/CRITICAL かつ band / md 推敲 high」にする |
| 同 `## 5` | :170-172 | 根拠を書き直す：「起動は変更の中身で決める。実行時 effort はオーケストレーター本人の思考量だけに効く」 |
| 同 `## 5` | :241 | 「反証は effort が high 以上でしか走らない」を「BLOCKER/CRITICAL がある回だけ走る」にする |
| 同 `### 8a` | :264 | Round 2 の cap_source を得るための plan の呼び出しを削除 |
| `triage-guide.md` `## 3` **[正本 PIN: review step-2:3 / step-3:8、self-review step-1:7 / step-2:8]** | :130 / :134 | 「low / medium では設計バンドル」を「常に設計バンドル」にする |
| 同 | :150-156 | doc-substance の effort 表を消し、「高価値 doc パスに触れる回だけ起動」の 1 文にする |
| 同 | :191 | specialist は常に束ね起動（guardrail-bypass は単独）で上限 3 |
| 同 | :188 | 触らない（トリガー感度の不変宣言。分岐ではない） |
| 同 `## 4` **[正本 PIN: review step-3:5 / step-5:7 / step-7:5、self-review step-1:3 / step-2:4 / step-4:6 / step-6:4]** | :216 / :228 / :242 / :243 / :246 / :247 / :250 / :251 | 上限を「固定 2 / 4 / 3 と規模キャップの min」にする。冗長ペアは起動せず Angle A/B を内挿する。`effort-cap` を `fixed-cap`（固定上限で未起動）に、cap_source を `fixed` / `size` / `scope` に替える。:244 の #351 の逸話は残す |
| 同 `## 5` **[正本 PIN: review step-2:6 / step-3:6 / step-7:6、self-review step-2:5 / step-6:5]** | :263 / :264 | 「effort {値} 上限」を「固定上限 4/2/3」にする。wave 書式から `[Round 2 ×{1\|2}]` を消す |
| 同 `### 5.1`（`## 5` 内） | :295 / :296 / :300-303 | Round 2 の行を削除する。meta+反証の行を新しい条件に替える。例を「下限 2・上限 4（explorer → reviewer+skeptic → [meta+反証] → [追加反証]）」にする。wave 単価は medium/high の値だけにする |
| 同 `## 6` | :350 / :352-354 | 「effort 上限」を「固定上限」にする。:354 の切り分けの原則を「体数は規模で決め、effort では変えない」に直す。#96 の実測は残す |
| 同 `### 6.2` **[正本 PIN: review step-2:5 / step-7:7、self-review step-1:5 / step-6:6]** | :375 / :378 | 「effort 上限」を「固定上限」にする |
| 同 `### 6.3` **[正本 PIN: triage-dynamic-gates:7、dynamic-rounds:9、review step-3:7 / step-5.5:4 / step-5.6:3、self-review step-2:6 / step-4.5:3 / step-4.6:3]** | :383 / :385-387 / :389-391 | 「effort の指定どおり」を「起動条件どおり」にする。Round 2 の圧縮（:385-387）と meta の small 帯例外（:389-391）を削除する。:388 は残す |
| 同 `### 6.5` **[正本 PIN: dynamic-rounds:10、self-review step-1:6 / step-2:7 / step-4.5:4 / step-4.6:4、feature-dev の 4 本]** | :412 / :414 / :416 | :414 の meta の size-tier（delta_size_tier）と「Round 2 は圧縮しない」、:416 の delta が空の回の plan 呼び出しを削除する。:412 の「effort 上限」を「固定上限」にする（:412 は内容要確認） |
| 同 `## 7` **[正本 PIN: review SKILL.md:23]** | :421-445 | 見出しを例えば `## 7. 体数の固定上限` にする。表を 2 列（項目 \| 上限）にする：explorer 2 / reviewer 4 / specialist 3（束ね）。冗長ペアと設計バンドルは「常時」とする。:425 の「本表が effort 側上限の正本」を「固定上限の正本」にする。**GuideTableTest が見出しと行を文字列で読む** |
| `orchestration-measurement.md` `## 16` **[正本 PIN: review step-3 / 5.5 / 5.6 / 5.8 / 5.9 / 6 / 7、self-review step-2 / 4.5 / 4.6 / 4.8 / 4.9 / 5 / 6 / 6.4]** | :259-270 | 版マーカーの現行値を 3 / 5 / 4 に上げ、SCHEMA_MARKERS と一致させる（`schema-markers` が Critical で検査する） |
| 同 | :328 | `effort` の定義を「記録のみ。#655 以降は体数・起動に効かない」にする |
| 同 | :370 | `round2` を「#655 以降は常に 0（キーは版プロキシとして残す）」にする |
| 同 | :443-447 / :455-456 / :460 / :464-472 | 各層の skip_reason の現行語彙から effort / size-tier を外し、「旧版のみ」と明記する。gate_schema の定義に新しい版の意味を足す。`.retired` の gap を語彙表に追加する（`measurement_gaps` の語彙表の場所は要確認） |
| 同 | :333 / :355 | plan / cap_source の言及（要確認） |
| 同 `## 15` | :178 | Round 2 を含む wave の説明（要確認） |
| 同 `## 14` | :82 | 同上（要確認） |
| `orchestration-optional-flows.md` | :19 | `--effort` と「Round 2 の圧縮を決める `cap_source` の行」と「`--effort` を省くと…」を削除する。spec_source の呼び出しは残す |
| `prior-fixes-guide.md` | :13 | 「effort 上限の内側」を「固定上限の内側」にする |
| 同 | :47 / :50 / :51 | 上限を「1 回固定（#655）」にする。`after-fix` の usage から `--effort` を消す。「G-V と同値」を「G-V の max_iterations とは別（G-V は feature-dev 側の effort 表）」にする（`## 4` の pin は掛からない） |
| 同 | :57 / :60 | 要確認 |
| `scoring-guide.md` | :89 | 「effort=high でも」を削除（F4 は未決事項 1） |
| 同 | :147 | 「xhigh/max に escalation した場合のみ…」の文を削除する |
| 同 | :221 | 「全 effort で」を「常に」にする |
| 同 | :243 | 「Round 2 の判断材料としてだけ」を「付録にも使わない」にする。**`#報告閾値を割った指摘の記録` 節の内側なら [正本 PIN: review step-6:2 / step-7:3、self-review step-5:2 / step-6:2]**（節の境界は要確認） |
| 同 | :215 | 触らない（反証の effort は high のまま） |
| `design-review-guide.md` | :24 | low の行を削除して常に委譲する |
| 同 | :29 / :37 | `--effort <実行時 effort>` はそのまま渡す（design-doc 側の分岐は範囲外） |
| `md-polish-guide.md` | :28 | 「effort 上限」を「固定上限」にする |
| `explorer-prompts.md` | :12 | focus 一覧から `re-explore` を外す |
| 同 | :27 | Round 2 の追加 explorer の文を削除 |
| `prompts/explorer/re-explore.md` | 全体 | **削除**（Round 2 専用の focus） |
| `prompts/reviewer-common.md` | :100 | 「unmet は回収経路が無い（Round 2 は起動しない / #655）。`## 総括` の未確認の記載が唯一の可視化」にする |
| 同 | :433 | focus 列挙から `re-explore` を外す |
| `prompts/explorer-common.md` | :33 | 「Round 2 が走る構成でしか回収されない」を「回収されない」にする |
| `prompts/meta-reviewer.md` | :3 | 「effort = xhigh / max でのみ実行」を削除する |
| `design-notes/orchestration-rationale.md` | `## 5` :170-193 | reviewer の xhigh/high 連動の根拠を、固定 high の根拠に書き換える。1 体層の max は据え置く |
| 同 | 末尾に新節 | 「Round 2（廃止 / 2026-12-10 / #655）」：旧手順の要約（1 段 / 2 段、到達不能の分類、cap_source=size の圧縮）、meta の MAJOR 経路の根拠（gates :67-71 から移す）、effort 適応表の要約、廃止理由 |
| `design-notes/triage-rationale.md`・`pending-optimizations.md`・`scoring-rationale.md` | — | 触らない（履歴） |

#### C. スキル本体

| ファイル | 行 | 変更 |
|---|---|---|
| review `SKILL.md` | :20-23 | pin は残して打ち直す |
| 同 | :32-37「前提」 | `${CLAUDE_EFFORT}` は体数と動的層の起動に効かず、payload の `effort` に記録するだけと書く |
| 同 | :41 原則 3 | 「段階予算 = 規模帯・surface・BLOCKER/CRITICAL の有無で層を足す」にする |
| 同 | :51 / :98 | Round 2 の言及を直す。5.5 の見出しは残す |
| review `step-3.md` | :34 / :37 | `--effort` と Round 2 用の cap_source の呼び出しを削除 |
| 同 | :48 / :49 / :53 / :63 / :73 | redundant_pairs、cap_source=size から Round 2、「xhigh/max で冗長ペア」、5.8 の skip 条件の effort を削除 |
| review `step-5.md` | :12 | reviewer の effort は `high` 固定 |
| 同 | :29 | 要確認 |
| review `step-5.5.md` | 全体 | 「起動しない（2026-12-10 決定 / #655）。`agents.round2` は 0 を書く」の短い段落にする。pin :2-4 は **[pin 削除]** |
| review `step-5.6.md` | :8 / :9 / :10 | 条件を「BLOCKER/CRITICAL が 1 件以上」だけにする。skip は `no-high-severity` |
| review `step-5.8.md` | :10 / :14 / :20 | effort の行と列挙から effort を削除。起動は surface のみ |
| review `step-5.9.md` | :8 / :10 | 「既定 high」と effort の行を削除。ゲートを新しい条件にする |
| review `step-6.md` | :14 | 「反証は effort が high 以上でしか走らない」を新しい条件にする |
| review `step-7.md` | :33 / :37 | cap_source を `fixed` に、`effort-cap` を `fixed-cap` にする |
| 同 | :34 / :35 | 「実行時 effort に連動」の行と、動的ラウンドの行の Round 2 と skip 理由 effort / size-tier を削除 |
| 同 | :106 / :126 | 残す |
| self-review `SKILL.md` | :19-20 | pin は残して打ち直す |
| 同 | :35 / :49-51 / :62 / :104 | review と同様に直す |
| self-review `step-1.md` | :98 / :107 | 「effort と surface を問わず」を「surface を問わず」にする（`--since` / `--rereview` の例外は残す） |
| 同 | :116 | cap_source の言及（要確認） |
| self-review `step-2.md` | :29 / :36 / :38 / :40 / :44 / :45 / :51 / :67-68 | `--effort`、delta が空の回の cap_source 用の plan 呼び出し、冗長ペア、effort 上限の言及を削除・直す |
| self-review `step-4.md` | :11 | reviewer の effort は `high` 固定 |
| self-review `step-4.5.md` | 全体 | 短い段落にする。pin :2-5 は **[pin 削除]** |
| self-review `step-4.6.md` | :9 / :10 / :11 | effort と MAJOR 経路と size-tier（delta_size_tier）を削除 |
| self-review `step-4.8.md` | :9 / :11 / :13 / :15 / :21 | effort の行を削除。:13 の「effort と surface を問わず」を「surface を問わず」にする |
| self-review `step-4.9.md` | :7 / :9 | review の 5.9 と同じ |
| self-review `step-5.md` | :14 | 要確認（#657 の :33 には触らない） |
| self-review `step-6.md` | :29 / :30 / :31 / :34 | cap_source、動的ラウンドの行、`effort-cap` を直す |
| self-review `step-6.4.md` | :13 / :31 | 残す |
| self-review `step-7.md` | :63 | `after-fix --effort` の引数を削除 |
| 同 | :68 | 「（effort <effort>）」を削除 |
| review-guide `SKILL.md` | :41（要確認）/ :61 / :91 | 見出しから effort 分岐を外す。:91 の「Step 3 の high 以上で Read」を削除 |
| review-guide `references/step-3.md` | :2-6 | pin を **[pin 削除]**（agent を起動しなくなり、要約先が無い） |
| 同 | :7 / :11-15 | 見出しを「### 3. 流れの把握」にする。本文は :11 の no-agent 手順だけにし、:12-15 を削除 |
| review-guide のペア | allowed-tools | Agent を外せるかは要確認（Step 3 以外で使っていなければ、SKILL.md と commands の対で外す） |
| review-triage `SKILL.md` | :38 | 原則の 3/4/7 を「捨てた」に移す（理由：メインコンテキストの確認だけで足りる / #655） |
| 同 | :117-121 | 深さの列挙を削除し、「上の手順をメインコンテキストで行う」の 1 文にする |
| 同 | :125-131 Step 3 | 見出しだけ残し、「起動しない（#655）」の 1 行にする（Step 4 / 5 の番号は維持） |
| 同 | :157 | 「/ 反証: …」の欄を削除 |
| 同 | :179 | 「規模と effort で」を「規模で」にする |
| 同 | allowed-tools | Agent を SKILL.md と `commands/review-triage.md` の対で外す |
| metrics-update `SKILL.md` | :27 | 原則の 3/5/7 を「捨てた」に移す（4 も agent が無いので外す） |
| 同 | :97 / :109 | 未決事項 2 の推奨では、分岐文を削除して high 側の本文だけ残す |
| 同 | :118-119 / :146 / :174-182 | 検証 agent と「投稿前の検証」節を削除 |
| 同 | :138-144 | 仮説は検証せず「未検証」として扱う、の medium 本文だけ残す |
| 同 | :143 / :152 / :171 | 参照を整理する |
| 同 | allowed-tools | Agent を外せるかは要確認（対の commands も） |
| metrics-update `references/hypothesis-check.md` | 全体 | **削除**（参照元は :143 だけ） |

#### D. プラグイン外・メタデータ

| ファイル | 行 | 変更 |
|---|---|---|
| `code-review/README.md` | :30 | 「effort と surface を問わず」を「surface を問わず」にする |
| 同 | :40 | 「xhigh / max のときは」を新しい条件にする |
| 同 | :151 | Stage 2 の体数を固定上限にする |
| 同 | :167 | re-explore の行を削除 |
| 同 | :200-206 | 見出し「動的ラウンド（effort 適応）」を「動的ラウンド」にし、5.5 は廃止と書く |
| 同 | :208 / :243 | `enable_adaptive_rounds` を削除 |
| 同 | :245 / :246 | 条件の文言を直す |
| 同 | :52 / :254 | 残す（retro / 集計の effort 層別は過去データの読み方） |
| `code-review/.claude-plugin/plugin.json` | :4 | 「diff の性質と effort に応じて」を「diff の性質と規模に応じて」にする |
| 同 | :65-70 `enable_adaptive_rounds` | 削除（既に設定している利用者には no-op。CHANGELOG に明記） |
| 同 | :73 / :79 / :85 | 条件の文言を新しいゲートにする |
| `.claude-plugin/marketplace.json` | :11 | plugin.json の :4 と同期 |
| `INDEX.md` | :57 / :59 | 本文の effort 記述（体数上限、review-guide の 0/2/3 体、metrics-update の検証）を直す。版は bump-version が更新する |
| `CLAUDE.md` | :221 | 例外を追記する：「code-review の review 系スキル（review / self-review / review-guide / review-triage / metrics-update）は分岐を持たない。体数と動的層の起動は変更の中身（規模帯・surface・BLOCKER/CRITICAL）で決める（2026-12-10 決定 / #655。根拠は orchestration-guide.md `## 5`）」 |
| `docs/pipeline-design.md` | :11 | 原則 3 の行に「effort ではなく入力の性質で段を足す設計も可」を足す |
| 同 | :27 / :41 | reviewer の「実行時連動」を「固定 high」にする。spawn 時連動の手本から code-review を外す |
| 同 | :76 / :116 | 要確認 |
| `feature-dev/skills/feature-dev/references/phase-6.md` | :57-60 | self-review 内部の説明を新しい構成に直す（未決事項 3） |
| 同 | :6 | pin を打ち直す |
| feature-dev の `review-loop.md:6`・`phase-6.9.md:6`・`phase-7.md:3` | — | 打ち直しのみ。review-loop.md:96 は真のままなので触らない |
| `evals/fixtures/recall/README.md` | :31 | 「effort xhigh」の前提を「skeptic の発火は surface で決まる」にする |
| `evals/fixtures/recall/expected.yaml` | :13 / :42 | `skeptic_should_fire` のコメントを同様に直す |
| `evals/fixtures/recall/setup.sh` | :65 | echo の「(effort=xhigh 時)」を削除 |
| `evals/fixtures/recall/judge.py` | :49 | 触らない（旧ログの解析） |

---

### 2. 新しいゲートの置き場所と skip_reason

#### 数える時点
- 判定は 1 か所に寄せる：review Step 5.6 / self-review Step 4.6 の冒頭（既存の meta の判定点）。
- 時点は、reviewer wave（相乗りした skeptic と specialist を含む）の結果が全部届いて統合した後で、報告閾値フィルタ（review Step 6 / self-review Step 5）の前。
- 数え方は、現行の meta の数え方（`triage-dynamic-gates.md` `## 8` Phase 5.6 の :58-63）をそのまま使う。外すのは effort・MAJOR 3 件経路・small 帯除外の 3 つだけ。confidence は問わず、severity が BLOCKER か CRITICAL の指摘を数える。
- この件数 `bc` を meta と反証の両方の判定に使う。payload には既存の `blocker_count` 等があるので、新しいフィールドは足さない。

#### 各層の起動条件と skip 理由

| 層 | 起動条件 | 起動しないときの skip_reason（新しい回） |
|---|---|---|
| skeptic（5.8 / 4.8） | high-risk surface あり（`--since` / `--rereview` は surface を問わない）。reviewer wave に相乗り。reviewer のフラグからの fallback 経路は現状のまま | `no-surface` / `config` / `scope` / `emergency` |
| meta（5.6 / 4.6） | bc が 1 件以上 | `no-high-severity` / `config` / `scope` / `emergency` |
| 反証（5.9 / 4.9） | bc が 1 件以上（F4 は未決事項 1）かつ高 band（BLOCKER 60-94 / CRITICAL 80-94）の対象が 1 件以上。meta と同じメッセージで発行する。meta 由来の追加バッチは現状のまま | 対象 0 件（bc が 0 件の回を含む）は `no-eligible-findings`。ほかに `config` / `scope` / `emergency` |
| Round 2（5.5 / 4.5） | 起動しない | skip_reason を持つオブジェクトは無い。`agents.round2: 0` を書く |

- **新しい語彙は足さない。** 既存の `no-high-severity` と `no-eligible-findings` で足りるので、SKIP_REASONS・`## 16`・語彙テスト（`test_code_review_scripts.py:408-410`）は説明の更新だけで済む。
- `effort` と `size-tier` は SKIP_REASONS に残す（旧 payload の検証用）。新しい回が出すのは publish の `RETIRED_SKIP_REASONS` が検知する。

#### Hook-first の配置判断
- 「新しい回は退役語彙を出さない」は文字列の一致で判定できるので、決定的検査として publish に置く。publish は新しい回しか通さないので、ここで止めれば旧データを巻き込まない。
- fail-fast にしない理由：計測の 1 回分を丸ごと失うより、gap と WARN で可視化する方が既存の方針（#132「黙って正規化しない」と gap の運用）に合う。
- 「BLOCKER/CRITICAL を数えて起動するか」はオーケストレーターの判断として step 本文に置く（publish 時には遅い）。

#### gate_schema と retro の層分け
- 版マーカーを adversarial 3 / skeptic 5 / meta 4 に上げる。前例は `triage-dynamic-gates.md:163` の gate 3/4。
- retro:
  - skeptic_gated は 5 以上だけで価値率を判定する（xhigh/max 起点の 3〜4 は除外。母集団が変わったため）。
  - meta は 4 以上だけで判定する。
  - adversarial は 2 以上のままにし、`effort_band` で gate 3 以上の回を `fixed` 帯に入れる（high / xhigh+ の帯と混ぜない）。
  - `apx_layer_of` は `effort_fixed(p)` で真なら effort を問わず主層に入れる。
- `effort_fixed(p)` は **`adversarial_verify.gate_schema` が 3 以上かだけ**で判定する。publish が 3 層とも常に注入するので 1 マーカーで足りる。`or` で連結すると等価変異が生き残る。

---

### 3. reviewer_plan.py の簡素化とテストの直し方

#### 形
- `CAP = {"reviewer": 4, "explorer": 2, "specialist": 3}` を置く（triage-guide `## 7` と GuideTableTest が突き合わせる）。
- 削除するもの：`DESIGN_EFFORTS` / `EFFORT_CAP` / `EFFORTS` / `REDUNDANT_EFFORTS`。
- `_assign(cands, prior, main_cap, total_cap, delta)`（effort を外す）:
  - :162 は `if k != "layer-responsibility": continue` にする。
  - :164 は `if k == "layer-responsibility":` にする（design_effort の条件を外す）。
  - :179-182 は `rest = [k for k in pool if k not in taken]` にする。SOLO と DESIGN は上のループで taken 済みだとコメントする。旧来の `if … if` を残すと `and`/`or` の等価変異が生き残る。
- `compute_plan(size_tier, …)`:
  - reason は `elif k in SOLO or k in DESIGN` で `fixed-cap` を付ける。
  - cap_source は `scope` / `size` / `fixed`。
  - size_binds の mutation-ok コメントは CAP=4 でも成り立つ（small の 3 は 4 より小さく、medium の 5 は小さくない）。そのため cap_source=size になるのは small 帯だけ。
- 出力キーから `effort` / `effort_source` / `effort_cap` / `redundant_pairs` を消す。固定値は `## 7` が持つので `fixed_cap` は出さない。cap_source は payload のフィールドではなく、plan ファイルも毎回の冒頭で消すので、互換の問題は無い。
- check_table:
  - is_design から design_effort を外す。
  - 同じ focus の重複行は常に `redundant-not-allowed` にする。
  - `not-plan-row` から冗長ペアの許容を外す。
- argparse の `--effort` を削除する。

#### テスト（`.claude-plugin/scripts/tests/test_code_review_reviewer_plan.py`）
- GuideTableTest（:67-77）:
  - 見出し定数を新しい `## 7` の見出しに替える。
  - 行の解析を 2 列にし、`rp.CAP` と突き合わせる。
  - :103-107 の設計バンドルの行の文字列を新しい文言に替える。
- ヘルパ `plan(effort="high", tier, …)`（:120）を `plan(tier, …)` にする。
- effort ごとの期待値（:145-515 の各所）は次のように直す:
  - high を前提にした数値は 6 から 4 に替え、設計バンドルが付く前提で直す。
  - xhigh/max 専用のテスト（冗長ペア、specialist の個別 6、reviewer 10）は削除する。
  - low/medium の設計バンドルのテストは effort の引数を外して残す。
  - 「high は束ねない」系は反転させる。
- CLI テスト（:542 以降、`--effort` 31 箇所、:620 の `${CLAUDE_EFFORT}` リテラル）:
  - 引数から `--effort` を外す。
  - **「`--effort` を渡すと exit 2」のテストを 1 本足す**。
- **呼び出し側の残骸ガードを 1 本足す**（決定的検査なので Hook-first）。`code-review/skills/**` と `references/**` の md に、`plan-reviewers.sh plan … --effort` と `prior-fixes.sh … --effort` が 0 件であることを見る。
- 新規：small 帯は cap_source=size、medium / large 帯は fixed。

#### prior-fixes 側（`test_code_review_prior_fixes.py`）
- `fix_round(effort=…)`（:519-525）の引数を外す。
- `test_the_limit_follows_effort`（:565-572）を `test_the_limit_is_one` にする。
- low で即 stop を前提にしたテスト（:574-575, :674-677, :702, :1087）は 2 巡目で stop を見る形にする。
- `--effort=medium`（:599-605）と bad-arg（:643-644）は「`--effort` は未知の引数で exit 2」にする。
- high の上限（:618-623）と at_cap（:765-792）は上限 1 で直す。
- :899-906 は「payload の effort が xhigh でも max_reruns=1」に反転させる（publish が `--effort` を渡さなくなった回帰の確認）。

#### その他のテスト
- `test_code_review_scripts.py`:
  - :3427-3430 の版マーカーを 3/4/5 にする。
  - :7638-7641 の meta gate を 4 にする。
  - :8013-8042 の skeptic gate の対を 5 と 4 にする。
  - :9371-9454 に `fixed` 帯のケースを足す。
  - :8726-8760 に「gate 3 の medium の回は主層に入る」を足す。
  - 退役語彙の gap のテストを新規に足す（effort を出したら `.retired` の gap が立ち、終了コードは 0）。
  - :2614 は docstring を直す。
  - :59 / :66 / :515 / :1462 の effort の fixture は旧 payload として有効なので残す。
- `test_recall_judge.py:106` は触らない（旧ログの解析）。
- `test_code_review_metrics_update.py:741` / `:760` は要確認（探索結果に effort 言及として載っていたが未読）。

---

### 4. 段階的な実装順（各段で `python3 .claude-plugin/scripts/run-tests.py` が緑になる区切り）

1. **plan**
   - reviewer_plan.py、plan-reviewers.sh、テスト。
   - triage-guide の `## 7`、`## 4`、`### 6.2`、`## 6`、`## 5` の :263（GuideTableTest が `## 7` を読むので同じ段で直す）。
   - 呼び出し側：review step-3、self-review step-2、optional-flows :19、review step-7 :33/:37、self-review step-6 :29/:34、orchestration-guide `### 8a`。
2. **prior-fixes**
   - prior-fixes.sh、publish :375-395、テスト、prior-fixes-guide、self-review step-7。
   - **publish と prior-fixes は必ず同じ段にする**（片方だけ変えると rerun-state が exit 2 になり、rerun が欠測する）。
3. **ゲートと計測**
   - SCHEMA_MARKERS、RETIRED_SKIP_REASONS、retro の層分け、`## 16`（版マーカー表と語彙。`schema-markers` は Critical なので SCHEMA_MARKERS と同じ段）、scripts テスト。
4. **動的層の文書**
   - triage-dynamic-gates、dynamic-rounds、orchestration-guide の `## 0` / `## 5`、triage-guide の `## 3` / `### 5.1` / `### 6.3` / `### 6.5`。
   - review 5.5〜5.9・step-5・step-6、self-review 4.5〜4.9・step-4・step-1。
   - SKILL.md ×2、scoring-guide、prompts 群。
   - re-explore.md の削除と design-notes への移設。
5. **他のスキル**
   - review-guide（+ step-3 の pin 削除）、review-triage（+ commands の allowed-tools）、metrics-update（+ hypothesis-check.md の削除）、design-review-guide、md-polish-guide。
6. **外側**
   - README、plugin.json、marketplace.json、INDEX.md、CLAUDE.md、pipeline-design.md、feature-dev phase-6.md、evals/fixtures/recall。
7. **仕上げ**
   - CHANGELOG（code-review は MINOR：起動条件と userConfig が変わる。feature-dev は PATCH：docs と pin）。
   - `bump-version.sh <plugin> --sync` を 2 プラグインで実行する。
   - **その後に** `validate_plugin_quality.py --update-ssot-pins` を実行する。
   - `machine-layer.sh --no-tests` を実行し、push して CI の ubuntu / macOS 両方を確認する。

コミットについて：pre-commit は pin の不一致（Critical）と bump の欠如で止まる。段ごとに commit するなら、各 commit で pin を打ち直し、1 本目で bump する。**pin が掛かった節には vNEXT を書かない**（「2026-12-10 決定 / #655」と書く）。こうすれば bump と pin の順序の問題が消える。

#### 壊れやすい点
- **pin の打ち直しは bump の後。** `## 16` には vNEXT が残っている可能性がある。消費サイトの中身を確認してから一括で打ち直す。
- **節を消すと pin が壊れる。** dynamic-rounds の `## 6` と review-guide step-3 は見出しを残すか pin 行を消す。split-skill-pin の warning にも注意。
- **GuideTableTest は文字列一致で読む。** `## 7` の見出しと設計バンドルの行の文言は、テストと同じ段で変える。
- **allow_abbrev=False。** `--effort` の消し忘れは exit 2 で落ちる。md の呼び出し側は機械的に見つからないので、上の残骸ガードのテストで拾う。
- **変異テスト。**
  - `rest` は単一条件にする。`effort_fixed` は単一マーカーにする。
  - `MAX_RERUNS` の比較（`-ge`）は reruns=1 のケースで殺す。
  - 散文に `>=` / `<=` を書かない（`.sh` の文字列、retro の文言、`## 8.5` の jq 説明）。
- **schema-markers。** SCHEMA_MARKERS と `## 16` の表は同じ commit で直す。
- **allowed-tools のペア。** review-triage / metrics-update（review-guide は要確認）は commands/*.md と同時に直す。
- **references の参照整合。** hypothesis-check.md と re-explore.md を消すときは、参照元（metrics-update SKILL.md:143、explorer-prompts.md:12、reviewer-common.md:433、README:167）を同じ段で消す。
- **回帰テストはローカルの pre-commit では回らない。** 各段の終わりに run-tests.py を手で回し、最後は CI で両 OS を確認する。

---

### 5. 見積もり

- **ファイル数**：約 60。内訳は code-review 約 47（scripts 5、references 約 20、skills 約 22、うち削除 2）、feature-dev 4〜6、root 3（CLAUDE.md / pipeline-design / INDEX + marketplace）、evals 3、tests 3〜4。
- **変更行**：約 1,000〜1,400 行。削除が多く、正味 −300〜−500 行の見込み。主に Round 2 と effort 表と検証手順。
  - 大きいのは test_code_review_reviewer_plan.py（約 150〜250 行）、triage-dynamic-gates.md（約 150 行の縮小）、reviewer_plan.py（約 60〜80 行）、test_code_review_prior_fixes.py（約 60〜100 行）。
- **作業時間**：1 セッションで実装 3〜5 時間程度（pin の確認が 1 時間ほど）＋ CI 1 周（両 OS、約 12 分）。変異テストは nightly に任せ、手動では回さない。
- **リスクが高い順**：GuideTableTest と reviewer_plan のテストの書き換え量 > pin の一括打ち直しの確認漏れ > retro の層分けの境界（gate_schema の下限）。

### 要確認（未読・推測を避けた箇所）
- `orchestration-measurement.md`:82 / :178 / :333 / :355
- `prior-fixes-guide.md`:57 / :60
- `scoring-guide.md`:243 が `#報告閾値を割った指摘の記録` 節に入るか
- `triage-guide.md`:412 の本文
- self-review `step-1.md`:116、`step-5.md`:14、review `step-5.md`:29
- review-guide `SKILL.md`:41
- `docs/pipeline-design.md`:76 / :116
- review-guide / metrics-update の Agent がほかの Step で使われているか
- `test_code_review_metrics_update.py`:741 / :760
- `## 16` の `measurement_gaps` の語彙表の位置

## 検討した代替案

| 観点 | 案 A（採用）medium の構成に固定し動的層は内容で起動 | 案 B effort 分岐を残し既定を medium に | 案 C high の構成に固定 |
|------|------------|------|------|
| 手順の分岐 | 消える | 残る | 消える |
| 動的層の起動 | 変更の内容で決まる | xhigh/max 以外では止まったまま | 常に起動しコストが上がる |
| 計測の母集団 | gate_schema で 1 本にまとまる | effort ごとに割れたまま | 1 本だが medium の実測と切れる |

- 案 B: 分岐を残しても medium 以外で起動されないので、保守だけが残る
- 案 C: high の構成は reviewer・explorer の体数が medium より多く、high で skeptic を回したときの価値率の実測（#264 の 15%）に見合わない

## 設計判断ログ

- [→ADR候補] review 系の深さは実行時 effort ではなく変更の内容（surface・指摘の重さ）で決める
- [local] 反証は F4 の緩和帯も起動条件に含め、緩めた recall を反証が吸収する二段構えを残す
- [local] metrics-update の非 agent 分岐は high の経路を残す
- [local] gate_schema を上げ、#264 のロールバック条件は新しい母集団に掛け直す

## 未解決事項 (open)

- reviewer の effort を high のままにするか medium に下げるか。(a) high のまま: recall を保つがコストは据え置き (b) medium: コストが下がるが recall が落ちる恐れ。方向性: 計測するまで high のまま。確定タイミング: PR のマージ後に recall fixture を high と medium で 24 回測る（有料・約 130 USD）。下げる場合は別 PR

## 実装ブリッジ (Implementation Bridge)

1. 実装着手の単位: 呼び出し元の feature-dev（GitHub #655・ブランチ refactor/655-review-effort-branches）の Phase 5 でそのまま実装する。順序は採用案の「実装順」に従う
2. 検証方法: `machine-layer.sh`（SSoT pin・品質検査）と回帰テスト（CI の validate）。self-review で差分を見る
3. 実装完了時の doc 更新手順: frontmatter の `phase: target` を `current` に、`last-validated` を更新する。recall の計測結果で reviewer の effort を変えたら、未解決事項を閉じて追記する

## 関連

- 関連 Issue: GitHub #655
- 関連 spec: なし
- 関連 ADR: なし
- 関連 design doc: [[20261210-self-review-rerun-metrics]]

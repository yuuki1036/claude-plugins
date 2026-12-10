---
id: 20261210-confidence-calibration
title: code-review の確信度の校正（統合値・複数の指標・review の種類ごとの目標精度）
status: draft
phase: target
last-validated: 2026-12-11
supersedes: []
superseded-by: null
issue: null
spec: null
adrs: [20261210183041, 20261210183042, 20261210183043]
tags: [code-review, scoring, calibration, metrics]
---

# code-review の確信度の校正（統合値・複数の指標・review の種類ごとの目標精度）

## TL;DR

指摘の確信度（0〜100 の 1 本の数）は残し、その中身を「検証・根拠の種類・発現の条件」などの指標の組で表を引いて決める方式へ移す。精度を数える区分は review の種類（実装 / LLM 向けの指示文 / 文書）で、目標の精度は severity ごとに置く（BLOCKER 50% / CRITICAL 70% / MAJOR 80% / MINOR 90%）。まず指標とラベルを記録するだけにして挙動は変えず、ラベルが溜まったら今の方式と比べてから切り替える。

## 背景 / 課題

- **確信度は 1 本の数で、中身が混ざっている**。reviewer の自己申告（0〜100）にオーケストレーターが加減算と上限を当て、その値を報告マトリクスの切り線に当てて報告するかを決めている（`code-review/references/scoring-guide.md` の「報告マトリクス」「confidence スコア加減算ルール」）。加減算は CLAUDE.md の明記 +20・複数 agent の合意 +15・テストコード −10 など、上限は repo の外の状態に頼る指摘で 75・好みと拡張提案で 40。切り線は BLOCKER 60 / CRITICAL 80 / MAJOR 95 / MINOR 95 で、報告閾値が MINOR の回は MINOR 80。high-risk surface（DB 書込・金銭や数量の計算・認可と認証）を含む指摘は、recall を優先して CRITICAL 70 / MAJOR 85 に緩める（ADR-20260703204045）。確かめた結果も、根拠の種類も、自己申告も、同じ 1 本に足し合わさる
- **当たりの割合を測れていない**。計測（`review:completed`）は回ごとの件数だけを持ち、指摘ごとの記録が無い。2026-11-01 以降、報告閾値が MINOR の 385 回で、reviewer が列挙した 2592 件のうち報告に通ったのは 1076 件（約 41%）。これは通った割合で、当たりの割合ではない（計測ストア m1・m2 の合算。業務リポジトリの回を含む）
- **独立した判定が少ない**。同じ期間の 461 回のうち 435 回が effort medium で、反証レイヤーが動いたのは 7 回（判定 15 件）。#655 で、反証は effort を見ずに、対象の帯の指摘が 1 件以上ある回で動くようになった（2026-12-10 決定）。対象の帯は BLOCKER 60〜94 / CRITICAL 80〜94 と、high-risk surface の緩めた帯（CRITICAL 70〜79 / MAJOR 85〜94）。通常の surface の MAJOR と MINOR には独立した判定がほとんど付かない
- **review の種類を数える単位が無い**。review の回の種類（`review_mode`）を計測に残しているのは review だけで、計測ストア全体の 947 回のうち 34 回。self-review には種類が無い（`code-review/scripts/publish-review-event.sh` は self-review の回の `review_mode` を捨てる）。review では、SKILL.md や prompt の変更は md の比率で doc-review-mode になり、LLM が実行する手順が文書として見られている（`code-review/references/triage-guide.md` の `## 2.5`）。self-review にはこのモードが無く、md のファイルは `triage-signals.sh` の分類で doc になり、構成は観点の判定（plan）で決まる。計測の大半は self-review の回なので、こちらでも指示文は文書と区別されていない
- **外の先行例は、確信度と重大度を分け、確かめる段を別に置き、目標の精度に合わせて規則ごとに切り線を決めている**
  - Anthropic の `/code-review`（anthropics/claude-plugins-official の `plugins/code-review/commands/code-review.md`）は、指摘ごとに別の subagent が確かめ、確かめられなかった指摘を出さない。今の版に 0〜100 の採点は無い
  - OpenAI Codex のレビューの rubric（openai/codex の `codex-rs/prompts/templates/review/rubric.md`）は `confidence_score`（0〜1）と `priority`（0〜3）を別に出し、P0 を入力についての仮定に依存しない問題に限る
  - AWS Security Hub の ASFF（https://docs.aws.amazon.com/securityhub/latest/userguide/asff-top-level-attributes.html）は Confidence と Criticality を別の属性に持ち、検証の状態を `VerificationState` で別に持つ
  - Google の修正提案（https://research.google/blog/resolving-code-review-comments-with-ml/）は目標 precision 50% に合わせて較正した
  - Google AutoCommenter（https://arxiv.org/html/2405.13565）は閾値 0.98 で始めたが、閾値未満の約 80% が正しかったので、規則（URL）ごとの閾値に変えた。広く出す目標の有用率は 80%
  - Google の Tricorder（https://abseil.io/resources/swe-book/html/ch20.html）は新しい検査に実効偽陽性 10% 未満を求める。実効偽陽性は、開発者が見て何も行動しなかった指摘
  - ByteDance BitsAI-CR（https://arxiv.org/html/2501.15134v1）は規則ごとの precision と Outdated Rate（指摘した行が後のコミットで変わった割合）を週ごとに追い、14 日間 precision 約 65%（±5%）・Outdated Rate 約 25%（±5%）を残す基準にしている

## ゴール / 非ゴール

- **ゴール**
  - 指摘ごとに、統合値（確信度）の材料になる指標と、review の種類を記録する
  - 当たりかどうかのラベルを、独立した確かめ役と利用者の判断で取る
  - 種類 × severity ごとに、報告した指摘の精度を幅つきで出し、目標と比べて切り線を変える案を出せるようにする
  - 統合値を指標の組で決める方式へ、今の方式と比べたうえで切り替える
- **非ゴール**
  - 見落とし（recall）の校正。recall fixture（`evals/fixtures/recall/`）の拡張は別に扱う。この設計は報告した指摘の精度を対象にする
  - LLM 向けの指示文を見る専用の観点（focus）の新設。種類を記録し、測った結果で要るかを決める
  - 報告の文面・レポートの体裁の変更。統合値は 0〜100 のまま見せる
  - 有料の実行（eval・recall fixture の計測）を校正の手順に組み込むこと
  - review（報告閾値 MAJOR）の MINOR の切り線。reviewer は閾値未満の指摘を件数だけ返し（`code-review/references/prompts/reviewer-common.md` の「実効報告閾値」）、本文が無いのでラベルを付けられない

## 確定した前提

- 確信度という統合値は残し、内部では複数の指標で判断する（2026-12-10 決定）
- 精度を数える区分は「何を当たりとするか」で分ける。外したときの代償の差は severity の目安と目標の精度で、確かめやすさの差は指摘ごとの指標で扱う（2026-12-10 決定）
- 区分は「実装 / LLM 向けの指示文 / 文書」の 3 種類。triage が review の回に種類を設定し、混ざった回は複数の種類を持つ。指摘は、その指摘のファイルに triage が割り当てた種類を継ぐ。実装の中のコード・テスト・設定・migration・依存は要素として記録する。design-doc の design-review は文書の種類の review として設計に含める（2026-12-10 決定）
- 正解ラベルは、抜き取った回に足す独立した確かめ役を主にし、利用者の判断（review-triage・読み合わせ・design-review の採否）でそのずれを補正する（2026-12-10 決定）
- 報告した指摘の目標の精度は severity ごとに 1 つで、3 つの種類に同じ値を当てる。BLOCKER 50% / CRITICAL 70% / MAJOR 80% / MINOR 90%。「確かめられない」のラベルは除いて数える（2026-12-10 決定）
- 統合値は指標の組で表を引いて帯を決め、帯の中を自己申告で並べる方式（下の採用案の 4）を目指す（2026-12-10 決定）
- #655（マージ済み）の後、反証は effort を見ずに、対象の帯の指摘が 1 件以上ある回で動く。対象の帯は BLOCKER 60〜94 / CRITICAL 80〜94 で、high-risk surface の指摘は CRITICAL 70〜79 / MAJOR 85〜94 も入る。95 以上の BLOCKER・CRITICAL だけの回には動かない。#655 の本文の決定（BLOCKER か CRITICAL が 1 件以上ある回で起動）とはここが違う。この設計は、マージされた実装を前提にする。meta-reviewer は BLOCKER か CRITICAL がある回に動く（`code-review/references/triage-dynamic-gates.md` の `## 8`・`## 9`。2026-12-10 決定）
- self-review の Step 7 は報告した指摘を自動で直すので、「直したか」は当たりの代わりにならない（`code-review/skills/self-review/references/step-7.md`）
- design-review は severity を BLOCKER / MAJOR / MINOR の 3 段で持ち、0〜100 の確信度が 50 未満の指摘を MINOR に下げる（BLOCKER は下げずに注記で残し、Phase 4.5 で反証されても消さない）。Phase 4.5 の反証は 支持 / 反証 / 保留 を返し、Phase 5 で利用者が指摘ごとに反映するかを選ぶ（`design-doc/skills/design-review/SKILL.md`）
- プラグインの間に依存を作らない（ルートの CLAUDE.md の「プラグイン開発ルール」）。code-review と design-doc で同じ定義を使うときは、正本と複製で持つ
- 計測ストアには業務リポジトリの回も入る。指摘ごとの記録に、ファイルのパス・指摘の本文・repo 名を入れない

## 採用案

### 1. review の種類（校正の区分）

| 種類 | 対象 | 当たりの定義 | 確かめ方 |
|---|---|---|---|
| 実装 | 機械が実行するもの。コード・テスト・スクリプト・インフラと設定・migration・依存。1 回の review に複数の要素が混ざるのが普通 | 示した条件のとき、実行すると誤る・壊れる（規約違反の指摘は、その違反が実在する） | 経路をたどる・テスト・再現。設定・migration・依存は repo の外の仕様やデータが要ることが多い |
| LLM 向けの指示文 | モデルが実行する手順。SKILL.md・commands・agents・prompts・プラグインの references | このとおりに動いたモデルが誤った行動をとる（手順の矛盾・参照切れ・分岐が割れる曖昧さ） | 読んで矛盾・参照切れを示す。挙動そのものは eval（有料）でしか確かめられない |
| 文書 | 人とモデルが判断の拠り所にするもの。仕様書・設計書・ADR・規約（CLAUDE.md・rules・指針）・README | 事実・コード・決定・ほかの規約と食い違う、内部で矛盾する、このとおりにすると誤る。好みや別案は当たりにしない | コード・決定・ほかの文書と突き合わせる |

- **種類は triage が回に設定する**。triage は diff の各ファイルに種類を 1 つ割り当て（ファイルから種類への表）、その表の値の集まりがその回の種類になる。割り当てはパスの規則で、次の順に決める。md 以外は実装。md のうち、`SKILL.md` と、`commands/`・`agents/`・`prompts/`・プラグインの `references/`（実行時に読まない `design-notes/` を除く）の下にあるものは指示文。それ以外の md（`docs/`・ADR・設計書・CLAUDE.md・rules・README）は文書。今の `review_mode` を広げ、self-review にも持たせる。段 0 では割り当てを記録するだけで、起動する agent の構成は変えない（構成を種類に合わせるのは段 4）
- **指摘の種類は、その指摘のファイルに triage が割り当てた種類**。観点を持たない recall-skeptic・meta-reviewer の指摘も同じ表で決まる。diff の外のファイルを指す指摘は、triage と同じ割り当ての規則で決める
- **要素**は実装の中の内訳で、コード・テスト・設定・migration・依存の 5 つ。指摘のファイルのパスで機械的に付ける。種類としては分けず、severity の目安を置く単位と、ラベルが溜まった後に細かく測る単位にする
- 生成物・vendor は今の skip-mode のまま対象外

### 2. 種類ごとの severity の目安

今の severity の定義（`scoring-guide.md` の「severity (重大度) の定義」）はコード向けなので、種類ごとに目安を置く。目標の精度は severity ごとに 1 つなので、代償の差はこの目安で揃える。段 2 では確かめ役の判定の基準として渡すだけで、reviewer に渡して severity の付け方を変えるのは段 4。

| severity | 実装 | LLM 向けの指示文 | 文書 |
|---|---|---|---|
| BLOCKER | データ損失・秘密の漏れ・認証の迂回・取り返せない migration・本番や CI 全体の停止 | 破壊的な操作（データの削除・強制 push・公開先への送信）を確認なしに実行させる | このとおりに実装・運用すると BLOCKER 級の事故になる記述 |
| CRITICAL | 機能不全・誤動作。CLAUDE.md の明示違反 | 手順が実行できない（参照切れ・前提の欠落）、または手順の矛盾でモデルが誤った成果物を出す | 決定・コードと食い違い、読み手がそのとおりに作ると誤動作する |
| MAJOR | 設計上の問題・負債。当面は動く | 一部の状況で手順を飛ばす・分岐が割れる。費用や時間を大きく無駄にする | 節の間の矛盾・受入条件と本文のずれ・規約どうしの衝突 |
| MINOR | 命名・軽微な不統一 | 言い回し・重複で、挙動は変わらない | 表記・軽微な抜け |

要素ごとの補足（実装の中）: migration のデータ損失と依存の既知の悪性 package は BLOCKER、テストが何も検証していない（常に通る）は CRITICAL を目安にする。

### 3. 指摘ごとに記録する指標

| 指標 | 値 | 出どころ |
|---|---|---|
| 種類 | 実装 / 指示文 / 文書 | triage の割り当て（1） |
| 要素 | コード / テスト / 設定 / migration / 依存 / なし | パス（実装のときだけ） |
| 観点 | focus キー（`bug-detection` など） | 指摘を出した reviewer の focus。今は `--embed` の出力の `findings[].focus` と、Step 7 の `prior-fixes.sh record`（直した指摘だけ）が持つ。報告したすべての指摘には無いので、オーケストレーターが統合するときに載せる |
| surface | high-risk / 通常 | triage の surface 判定（`scoring-guide.md` の「surface-aware 閾値」） |
| severity | BLOCKER / CRITICAL / MAJOR / MINOR | reviewer（調整後の値も残す） |
| 自己申告の確信度 | 0〜100 | reviewer の付けた値（加減算の前） |
| 検証 | 確認済み（反証の `confirmed`・機械で再現）/ 未確認（反証なし・`uncertain`）/ severity 過大（反証の `severity-inflated`）/ 退けられた（反証の `refuted`） | 反証レイヤー・機械層。機械で再現は、テスト・lint などの決定的な検査が指摘と同じ箇所で落ちたこと。severity 過大は、表（4）では未確認と同じ行を引き、severity の降格は今の規則のまま当てる。抜き取りの確かめ役の判定はここに入れない（5） |
| 根拠の種類 | 挙動をたどった（file:line）/ 規約・仕様の条文 / 計測・実行結果 / repo の外でしか確かめられない / 好み・拡張提案 | reviewer の申告。今のタグ（`[unverified]`・`[extension]`）と好みの上限はここへ写る |
| 発現の条件 | 入力によらず起きる / 起きる経路を示した / 推測 | reviewer の申告（Codex の P0 の考え方） |
| 独立の合意 | 同じ指摘を出した agent の数 | dedup の結果。加点ではなく数のまま残す |
| 報告 | 本文 / 🔁 付録 | Step 6 の結果（閾値未満で件数だけ返った指摘は本文が無いので記録しない） |
| 抜き取り | 選んだか・選んだ確率 | 確かめ役を起動する回に、main が publish（Step 6.4）の時点で選んで記録する。結果が届かなかった回を欠測として数える材料（5） |
| 統合値 | 今の方式の値と、表の方式の値（4）の両方 | オーケストレーター |

根拠の種類と発現の条件も reviewer の申告で、自己申告の確信度と同じく高めに出うる。そこで機械で確かめられる条件を付け、満たさない申告は一段下の値に落として記録する。

- 根拠「挙動をたどった」: 指摘の evidence に、repo に実在する file:line がある
- 根拠「規約・仕様の条文」: 規約・仕様のファイルのパスと、そのファイルに実在する引用がある
- 発現「経路を示した」: 入口から指摘の行までの file:line が 2 つ以上ある

あわせて、抜き取りの確かめ役（5）に根拠の種類と発現の条件も判定させ、申告との一致率を記録する。一致率が低い値は、表（4）の行の条件に使わない。

### 4. 統合値の作り方（指標の組で表を引く）

検証・根拠の種類・発現の条件の組で表の行を引いて帯を決め、帯の中の位置を自己申告で決める。帯は今の報告マトリクスの範囲に写すので、マトリクスの形はそのまま使える。切り線の値は段 5 まで変えず、切り替えるときに帯との対応を決め直す（下の「切り線と帯の重なり」）。

| 帯 | 範囲 | 行（初期の仮説） |
|---|---|---|
| S | 95〜100 | 検証が確認済み（反証の支持か機械での再現。抜き取りの確かめ役の判定は使わない） |
| A | 80〜94 | 未確認で、根拠が「挙動をたどった」か「条文」、発現が「入力によらない」か「経路を示した」 |
| B | 41〜79 | S・A・C のどれにも当たらないもの（既定の行）。根拠が「repo の外」なら上限 75（今の未検証の上限と同じ） |
| C | 0〜40 | 根拠が「好み・拡張提案」。または MAJOR / MINOR で検証が退けられた |

- BLOCKER / CRITICAL で検証が退けられた指摘は帯 C に入れず、ほかの指標で決まる帯のまま反証メモを付ける。今の不変条件（`scoring-guide.md` の「反証レイヤーの verdict 反映」。高い severity の指摘を報告から消さない）と同じで、帯 C に入れると報告マトリクスで消える
- 帯の中の位置は、自己申告を帯の範囲へ線形に写す（帯 A で自己申告 50 なら 87）。帯 B は範囲が広いので、根拠「計測」の指摘や発現「推測」の指摘も自己申告で 41〜79 に並ぶ
- high-risk surface の緩めた切り線（CRITICAL 70 / MAJOR 85）も、帯を同じ範囲に写すのでそのまま使える
- 切り線と帯の重なり: MAJOR・MINOR の切り線 95 に届くのは帯 S だけで、帯 S には反証の支持か機械での再現が要る。反証が MAJOR を対象にするのは high-risk surface の緩めた帯だけなので、表の方式では通常の surface の MAJOR がほとんど報告されなくなる。閾値 MINOR の回の MINOR は切り線が 80 なので、帯 A で届く。段 5 の比較では、方式ごとに層別の報告件数の変化も並べ、切り替えるなら帯と切り線の対応も一緒に決め直す
- 行と帯の対応は仮説で、ラベルで行ごとの精度を測って動かす（5・7）。行を細かくするのは、その行のラベルが足りてから
- 今の加減算のうち、観点や文脈による項（テストコード −10・スコープ外 −50・PR 会話の同意 −30 など）は、この表の外の補正として残すか、指標へ移すかを段 5 の比較で決める

### 5. ラベル

- **値**: 当たり / 外れ / 確かめられない。精度は「確かめられない」を除いて数え、その割合も並べて出す
- **判定の基準**: 指摘の種類の当たりの定義（1）と severity の目安（2）。severity が過大なだけの指摘は「当たり（severity 過大）」とし、精度では当たりに数え、層ごとにその割合を別に出す
- **抜き取りの確かめ役（主）**: 抜き取った回と、BLOCKER・CRITICAL を報告した回で、報告の publish の後に agent を 1 体足し、その回の指摘を種類 × severity の層から数件ずつ判定する。報告した指摘だけでなく、🔁 付録に落ちた指摘も含める（切り線を下げる判断に要る）。指摘を出した reviewer の推論は渡さず、指摘の場所・主張・種類の定義だけを渡す（今の反証レイヤーと同じ独立性）。判定は報告に反映せず、指標の「検証」（3）にも入れない。ラベル（`review:labeled`）としてだけ残す
  - 起動: `model: opus`（判断・検証の層）で、`effort` は spawn ごとに明示する（ルートの CLAUDE.md の「モデルルーティング」）
  - 読むファイル: self-review は Step 7 が報告した指摘を直し、`--embed` の回は呼び出し元（feature-dev など）が直す。そこで直す前の tree を publish（Step 6.4）の時点で記録し、確かめ役は publish の後に起動して、その tree を `git show <tree>:<path>` で読む。直した後のファイルを読むと、当たりの指摘が外れに見える。Step 7 の `prior-fixes.sh before-fix` に頼らないのは、`--embed` の回は Step 7 を飛ばして tree が記録されないから（`code-review/skills/self-review/references/step-7.md`）。tree を記録できなかった回は確かめ役を起動しない（BLOCKER・CRITICAL を報告した回なら、その指摘を欠測として数える）。review は指摘した時点の head を読む
  - 待つ位置: main は Step 7（review は締めフロー、`--embed` の回は呼び出し元へ戻る前）の後に確かめ役の結果を待ち、`review:labeled` を出す。届かなかった回（待つ前にセッションが閉じられたなど）は、ledger の「抜き取り」（3）と突き合わせて欠測として数える。待ちで延びる時間は段 2 で測り、長ければ確かめ役自身が publish する形に変える
  - 選び方: 層の中では無作為に選び、選んだ確率を指摘ごとに記録する。確率は、回を抜き取る確率と層の中で選ぶ確率の積にする（回の抜き取りは前の記録に応じて変わりうる）。層をまとめた精度は、この確率の逆数で重みを付けて出す
  - BLOCKER・CRITICAL は抜き取らず、報告した指摘を全件判定する。2026-11-01 以降の 467 回で、報告は BLOCKER 3 件・CRITICAL 8 件・MAJOR 188 件・MINOR 966 件（計測ストア m1・m2。背景の 461 回より後の時点で集計したので、回数が 6 回多い）。全件なので、選んだ確率は 1 として記録する。抜き取るとこの 2 つの層にはラベルがほとんど溜まらず、件数が少ないので全件でも費用は小さい
  - 規模の目安: medium の回の sub agent 1 体は、中央値で cache read 約 1.3M・出力約 9k トークン（2026-11-01 以降の medium 438 回。背景の数より少し後の時点で集計したので、回数が 3 回多い）。今の sub agent の実測なので、確かめ役のモデルと effort で測り直す。回全体（中央値 約 11.7M）の 1 割強
  - 抜き取りの割合と 1 体あたりの件数は、記録だけを足した後に種類 × severity ごとの件数を見て決める。ラベルが足りた層は抜き取らない
- **既存の反証の判定（使い回し）**: 反証レイヤーの verdict を、その指摘のラベルとして記録する。`confirmed` は当たり、`refuted`（BLOCKER・CRITICAL で報告に残した `contested` を含む）は外れ、`severity-inflated` は当たり（severity 過大）、`uncertain` は確かめられない。反証が動くのは対象の帯の指摘がある回だけで、95 以上の指摘と通常の surface の MAJOR・MINOR には付かない。反証の支持は統合値の帯 S の材料にもなるので、方式の比較（段 5）ではこのラベルを外す（7）
- **利用者の判断（補正）**: review-triage の仕分け・読み合わせ（`review-guide --walkthrough`）で直す・直さないと決めた指摘・design-review の Phase 5 の採否。確かめ役と同じ指摘に両方のラベルが付いた組で、確かめ役のずれ（利用者が外れとした指摘を当たりとした割合など）を出し、精度の推定を補正する
  - 写し方: 利用者が「指摘が誤り」と判断したものだけを外れにし、直した・採用したものを当たりにする。見送り・後回し・follow-up・費用に見合わないとした指摘は「確かめられない」にする。当たりの定義（1）は直すかどうかでは決まらないので、直さない判断を外れに数えると補正が外れの側に偏る
- **補助（review だけ）**: 他人の PR の review で、指摘した行がその後のコミットで変わったか（BitsAI-CR の Outdated Rate）。ラベルにはせず、確かめ役との食い違いを見る材料に使う

### 6. 記録の置き場所

- **回の記録**: `review:completed` の payload に、その回の種類の集まり（`review_kinds`）と、指摘ごとの記録の配列（`finding_ledger`。3 の指標とラベル）を足す。ファイルのパス・指摘の本文・repo 名は入れない（種類・要素は記録する時点で決めて値だけを残す）
- **後から付くラベル**: 確かめ役の判定と利用者の判断は publish の後に付くので、別のイベント（`review:labeled`。回の識別子と指摘の番号・ラベル・出どころ。確かめ役なら選んだ確率も）で足す。新しいイベントなので、ルートの CLAUDE.md の Event Bus の表と `docs/event-bus.md` に publisher・subscriber を登録する
- 計測ストア（`~/.claude/review-metrics/`）と、マシンをまたいだ集約（secret gist）は今の経路をそのまま使う

### 7. 校正の回し方

- metrics-update（`code-review/skills/metrics-update/SKILL.md`）が、種類 × severity ごと、表の行ごと、観点ごとに精度を出す。幅は 95% の Wilson 区間で出す
- 目標と比べる: 区間の上端が目標を下回る層は、切り線を上げる（または行の帯を下げる）案を出す。区間の下端が目標を上回り、🔁 付録に当たりが多い層は、切り線を下げる案を出す。案は今の手順どおり issue で出し、起票は承認を取ってから
- ラベルが一定数（初期値 30 件）に届かない層は判断せず、件数だけ出す
- BLOCKER は種類と surface をまたいでまとめる。CRITICAL は種類をまたいでまとめ、high-risk surface の緩めた帯（70〜79）の指摘は分けて数える（下の high-risk surface の行）。どちらも severity ごとに比べる。全件を判定しても、今の件数では BLOCKER は 30 件に届くまで 1 年以上かかる見込みなので、届くまでは件数と区間だけを出す
- 段 5 の「主な層」は、通常の surface の MAJOR・MINOR の、種類ごとの層とする
- 統合値の方式を比べる（段 5）ときは、その方式の材料に使ったラベル（反証の判定）を外し、抜き取りの確かめ役と利用者のラベルだけで比べる。材料とラベルの出どころが同じだと、その方式が当たりと外れをよく分けるように見える
- reviewer に severity の目安を渡す段 4 の前と後では、層を分けて数える
- high-risk surface の指摘は、切り線を緩めた層なので、通常の surface と分けて精度を出す
- モデルの世代が変わったら測り直す（`orchestration-measurement.md` の `## 15` と同じ考え方）

### 8. 段階

| 段 | やること | 挙動 |
|---|---|---|
| 0 | 種類の定義・当たりの定義・severity の目安を `scoring-guide.md`・`triage-guide.md` に書く。triage がファイルから種類への表を作り、payload に `review_kinds` を載せる（self-review にも） | 報告も、起動する agent の構成も変えない（記録だけ） |
| 1 | 指摘ごとの記録（`finding_ledger`）を足す。reviewer に根拠の種類・発現の条件を申告させる | 報告は変えない |
| 2 | 抜き取りの確かめ役と、ラベルの記録（`review:labeled`）を足す | 報告は変えない（トークンは増える） |
| 3 | metrics-update に種類 × severity の精度・幅・目標との比較を足す | 報告は変えない |
| 4 | 起動する agent の構成を種類に合わせる（review は指示文の変更を doc-review-mode から外し、self-review は観点の判定（plan）に種類を渡す）。種類ごとの severity の目安（2）を reviewer に渡す | 構成と severity の付け方が変わる。前後の精度を段 3 の集計で比べる |
| 5 | ラベルが溜まったら、今の方式・表の方式（4）・自己申告だけの方式で、当たりと外れをどれだけよく分けるかを比べ、よい方へ切り替える | 報告が変わる |
| 6 | design-review に同じ定義・指標・ラベルを写す（design-doc プラグイン） | design-review の記録が増える |

## 検討した代替案

統合値の作り方:

| 観点 | A. 指標の組で表を引く（採用） | B. 今の加減算を残し、加減の値を測って直す | C. 自己申告のまま、切り線だけ種類 × severity ごとに動かす |
|---|---|---|---|
| 校正の単位 | 表の行ごと。どの組が外れやすいかが読める | 加減の項ごと。項が足し合わさり、どれが効いたか読みにくい | 種類 × severity の切り線だけ |
| 今の報告マトリクスとのつながり | 帯を範囲に写すのでそのまま | そのまま | そのまま |
| 弱み | 行が増えるとラベルが割れる | 性質の違う根拠を 1 本に足す今の問題が残る | 申告は高めに出る（OpenAI SimpleQA の報告）。検証の有無を使わない |

- B を採らない理由: 確かめた結果と自己申告と文脈の補正が同じ数に混ざったままで、外れた指摘のどこが悪かったかを読めない
- C を採らない理由: 最も簡単だが、検証（反証の支持・機械での再現）の結果を統合値に使えない。段 5 の比較には候補として残す

区分の切り方:

| 観点 | 当たりの定義で 3 種類、回に設定（採用） | 成果物の拡張子で 7 種類（コード・テスト・指示文・文書・設定・migration・依存） | 回の種類だけ（指摘は回の種類を継ぐ） |
|---|---|---|---|
| 混ざった回 | ファイルごとに割り当てるので誤らない | 誤らない | 文書の指摘が実装の基準で数えられる |
| 1 区分あたりのラベル | 多い | migration・依存は長く足りない | 多い |
| 代償の差 | severity の目安で揃える | 区分で分ける | 揃えない |

- 拡張子で 7 種類を採らない理由: 当たりの定義はコード・設定・migration・依存で同じで、違うのは代償と確かめやすさ。区分を細かくするとラベルが割れる
- 回の種類だけを採らない理由: md が 80% 未満の回は default-mode 1 つになり、その中の文書の指摘を実装の基準で数えてしまう

## 設計判断ログ

- [→ADR候補→ADR-20261210183041] 校正の区分は「何を当たりとするか」で切る。外したときの代償は severity の目安と目標の精度で、確かめやすさは指摘ごとの指標で扱う
- [→ADR候補→ADR-20261210183042] review の種類は実装 / LLM 向けの指示文 / 文書の 3 つで、triage が回に設定し、指摘は自分のファイルの割り当てを継ぐ。LLM 向けの指示文は文書ではなく、モデルが実行する手順として扱う
- [→ADR候補→ADR-20261210183043] 統合値（0〜100）は残し、中身は指標の組で表を引いて決める。切り替えは記録とラベルで今の方式と比べてから
- [local] 目標の精度は severity ごとに 1 つ（BLOCKER 50% / CRITICAL 70% / MAJOR 80% / MINOR 90%）で、種類ごとに変えるのは測った結果に理由が出てから
- [local] 「確かめられない」は精度の分母から外し、割合を別に出す。外れに数えると repo の外に頼る要素（設定・migration・依存）の精度が不当に低く出る
- [local] 指摘ごとの記録にパス・本文・repo 名を入れない。計測ストアが業務リポジトリの回を含み、マシンをまたいで集約されるため
- [local] 確かめ役の判定は報告に反映しない（段 5 の切り替えまでは記録だけ）。反映すると、測りたい今の方式の精度が変わる
- [local] 段 0 は種類を記録するだけで、起動する agent の構成は変えない。構成を変えるのは、今の構成での精度を段 3 で測った後（段 4）
- [local] 精度の幅は 95% の Wilson 区間。件数が少ない層で正規近似の幅が 0〜100% の外へ出るのを避ける
- [local] BLOCKER・CRITICAL は抜き取らず全件を確かめ役にかけ、種類をまたいでまとめて比べる（surface もまたぐのは BLOCKER だけで、CRITICAL の緩めた帯は分ける）。報告が 40 日で BLOCKER 3 件・CRITICAL 8 件しかなく、層に分けるとラベルが溜まらない
- [local] 直す前の tree は publish の時点で記録する。Step 7 の before-fix は `--embed` の回に走らない
- [local] 利用者の判断は「指摘が誤り」だけを外れにし、見送り・後回しは「確かめられない」にする。直さない判断は当たりの定義と別の理由でも起きる

## 未解決事項 (open)

- **comment-accuracy の指摘の種類**: コードの中のコメントの誤りは、読み手が誤る点では文書の定義に近い。(a) ファイルの割り当てどおり実装で数える — Pros: 規則が 1 つで済む / Cons: 実装の層に文書の定義の指摘が混ざる (b) comment-accuracy の指摘だけ文書で数える — Pros: 当たりの定義が揃う / Cons: 割り当ての例外が生まれる。現時点の方向性: (a)（件数が少なければ層の精度は動かない）。確定タイミング: 段 1 の記録で comment-accuracy の件数を見た後
- **CLAUDE.md・rules を見る観点**: 今の doc-substance は CLAUDE.md・AGENTS.md を高価値の文書として見ている。この設計でも規約は文書に入るが、モデルが従う点では指示文にも近い。(a) 文書のまま — Pros: 利用者の分類（規約は文書）どおり / Cons: 指示文としての矛盾（手順が割れる）を doc-substance の観点で見落としうる (b) 規約だけ指示文に寄せる — Pros: モデルの行動への影響で判定できる / Cons: 規約の事実との食い違いを見る観点が薄くなる。現時点の方向性: (a)。確定タイミング: 段 3 で文書の層の外れの中身を見た後
- **指示文の種類の agent 構成**: 段 4 で、review は指示文の変更を doc-review-mode から外し、self-review は観点の判定（plan）に種類を渡す。しかし指示文を見る専用の観点は無い。(a) 今の doc-review の構成（整合性 reviewer・doc-substance）をそのまま当てる — Pros: 新しい観点が要らない / Cons: 手順の矛盾・分岐の割れを見る指示が無い (b) bug-detection を指示文の文脈に読み替えて足す — Pros: 「実行すると誤る」の定義に合う / Cons: prompt の読み替えの手当てが要る。現時点の方向性: 段 3 までは今の構成のまま種類だけを記録し、その精度と付録の当たりを見て段 4 で (a) か (b) を選ぶ。確定タイミング: 段 4 の着手時
- **確かめ役と reviewer の誤りの重なり**: 確かめ役も同じ系統のモデルなので、reviewer と同じ方向に誤りうる。(a) 利用者のラベルとの組で補正する（採用の 5）— Pros: 追加の費用が無い / Cons: 組の件数が少ない間は補正が粗い (b) 確かめ役に別のモデルを使う — Pros: 誤りの重なりを減らせる / Cons: ルートの CLAUDE.md のモデルの方針（`fable` を使わない・具体 ID を固定しない）とぶつかりうる。現時点の方向性: (a)。確定タイミング: 段 2 で利用者のラベルとの組が 30 件に届いた後
- **抜き取りの割合**: (a) 回の一定の割合（例: 3 回に 1 回）— Pros: 単純 / Cons: 多い層ばかり溜まる (b) 層ごとの不足に応じて抜き取る — Pros: 少ない層に先に溜まる / Cons: 抜き取りの判定に前の記録が要る。現時点の方向性: (b)。確定タイミング: 段 1 の記録で層ごとの件数が出た後
- **high-risk surface の層の目標**: ADR-20260703204045 は、この層で精度を下げて recall を取ることを選んでいる。(a) 通常の層と同じ目標で比べる — Pros: 規則が 1 つで済む / Cons: 緩めた切り線を上げる案が出続け、ADR の決定と食い違う (b) 目標とは比べず、精度と区間だけ出す — Pros: ADR の決定と食い違わない / Cons: この層の外れが多すぎても案が出ない。現時点の方向性: (b)。確定タイミング: 段 3 でこの層の精度が出た後
- **repo ごとの種類の割り当て**: 指示文の置き場所は repo ごとに違う（`.claude/`・`AGENTS.md`・独自のディレクトリ）。(a) 既定のパスの規則だけで決める — Pros: 設定が要らない / Cons: 規則に当たらない指示文が文書に数えられる (b) repo が割り当てを宣言するファイルを置けるようにする（`.claude/review-oracles.sh` と同じく、置いたことが opt-in）— Pros: repo の構成に合わせられる / Cons: 宣言の形と検証が要る。現時点の方向性: (a)。確定タイミング: 段 1 の記録で、どれにも当たらず文書にしたファイルの件数を見た後
- **design-review の severity の写し方**: design-review には CRITICAL が無い。(a) BLOCKER / MAJOR / MINOR をそのまま 3 段で測る — Pros: design-review を変えない / Cons: 目標の CRITICAL 70% の層が無い (b) design-review に CRITICAL を足す — Pros: code-review と同じ表で比べられる / Cons: design-review の報告の段が変わる。現時点の方向性: (a)。確定タイミング: 段 6 の着手時

## 実装ブリッジ (Implementation Bridge)

1. **実装着手の単位**（依存の順）
   1. 種類の定義と severity の目安を `scoring-guide.md`・`triage-guide.md` に書き、triage がファイルから種類への表を作って payload に `review_kinds` を載せる（self-review にも）。起動する agent の構成は変えない。段 0。#657（報告閾値の実効値を Step 1 で機械的に決める）と同じ Step 1 を触るので、#657 の後に着手する
   2. reviewer の出力に根拠の種類・発現の条件を足し、publish が `finding_ledger` を payload に載せる（機械で確かめる条件・検証・`review-retro.sh` の集計を含む）。段 1。1 の後
   3. 抜き取りの確かめ役（prompt・model と effort の指定・起動と待つ位置・層の中の無作為な選び方・publish の時点の tree の記録と読み方）。段 2。2 と、#655 のマージの後（反証の起動条件が決まってから重なりを避ける）
   4. ラベルを `review:labeled` で記録する（確かめ役・review-triage・読み合わせ）。ルートの CLAUDE.md の Event Bus の表と `docs/event-bus.md` への登録を含む。段 2。2 の後。3 と並べてよい
   5. metrics-update に種類 × severity・表の行ごとの精度・Wilson 区間・目標との比較と起票の案を足す。段 3。3 の後
   6. 起動する agent の構成を種類に合わせ、種類ごとの severity の目安を reviewer に渡す。段 4。5 で今の構成の精度が出た後
   7. 今の方式・表の方式・自己申告だけの方式を比べ、切り替える。段 5。6 の後で、主な層のラベルが 30 件に届いた後
   8. design-review へ同じ定義・指標・ラベルを写す（design-doc プラグイン。正本と複製）。段 6。3 の後
2. **検証方法**
   - 1・2・4: publish の検証（語彙の外の値で止まる）と `review-retro.sh` の集計を回帰テストで確かめる（`.claude-plugin/scripts/tests/`）。指摘ごとの記録にパス・本文が入らないことをテストで固定する。ファイルから種類への割り当ての規則もテストで固定する
   - 2: reviewer に申告の欄を足すと prompt が変わり、列挙する指摘や確信度が動きうる。段 1 の前後で `pre_adjust_counts` と報告件数の severity 別の分布を比べる。動いていたら、段 5 の比較は段 1 以降の回だけで行う
   - 3: 確かめ役が reviewer の推論を受け取らないこと（渡すフィールドの固定）と、直す前の tree を読むことをテストで確かめる。判定が報告を変えないことを、記録の前後の件数で確かめる
   - 5: 期待値をテスト側で独立に組んだ小さな記録の集合で、精度・重み・区間の計算を確かめる
   - 6: 構成を変える前と後の層ごとの精度を設計書に追記する
   - 7: 切り替えの前に、比べた結果（各方式の層ごとの精度と区間。反証のラベルを外した値）を設計書に追記する
3. **実装完了時の doc 更新手順**
   - 段 5 の切り替えまで済んだら frontmatter の `phase: target` を `current` に、`last-validated` を更新する
   - 段ごとに、実装と食い違った箇所（帯の行・抜き取りの割合・層の件数の下限）をこの設計書に追記する。方式ごと変わったら supersede する

## 関連

- 関連 Issue: #655（effort の分岐をやめる・反証と meta-reviewer の起動条件）、#657（報告閾値の実効値を Step 1 で機械的に決める）
- 関連 spec: なし
- 関連 ADR: [ADR-20261210183041](../adr/20261210183041-calibration-strata-by-hit-definition.md)（区分を当たりの定義で切る）、[ADR-20261210183042](../adr/20261210183042-review-kinds-implementation-instruction-document.md)（review の種類の 3 つ）、[ADR-20261210183043](../adr/20261210183043-confidence-score-from-indicator-table.md)（統合値を指標の組で決める）、[ADR-20260703204045](../adr/20260703204045-surface-aware-report-threshold.md)（high-risk surface の報告閾値）
- 関連 design doc: [20260703-code-review-recall-high-risk-surface](20260703-code-review-recall-high-risk-surface.md)（recall fixture の設計）、[20261121-metrics-update-skill](20261121-metrics-update-skill.md)（計測の更新の手順）
- 関連ファイル: `code-review/references/scoring-guide.md`、`code-review/references/triage-guide.md`（`## 2.5`）、`code-review/references/triage-dynamic-gates.md`（`## 9`）、`code-review/references/orchestration-measurement.md`（`## 16`）、`code-review/skills/metrics-update/SKILL.md`、`design-doc/skills/design-review/SKILL.md`

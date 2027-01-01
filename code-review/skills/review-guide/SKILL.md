---
name: review-guide
description: >
  PR（または base 指定のローカル diff）を人間が後から理解するための読み順ガイドを出す。精読に値するファイルを選んで実装の流れ順（入口 → ロジック → 永続化 → テスト）に並べ、表示する精読（3 件が目安）に 何をした / 難点 / 見る行 / レビュー観点 を付ける。投稿・永続化はしない。--walkthrough では精読をすべて確かめて、見つけた修正をその場で入れ、3 件を目安に解説する（読み合わせ。止まるのは判断を聞くときと最後だけ）。--hide-guide はガイドと解説を表示せずに読み合わせと同じ工程を踏み、締めだけを出す。
  トリガー: 「PR の読み方」「読み順」「この PR を解説して」「このPR何やってる」「PR を理解したい」「読み合わせ」「/review-guide」
  引数: [PR番号 | --base <ref>] [--top N] [--walkthrough] [--hide-guide]（省略時は現在ブランチの PR）
allowed-tools:
  - Bash
  - Read
  - Grep
  - Glob
  - Edit
  - WebFetch
  - WebSearch
  - AskUserQuestion
---

<!-- 正本依存（SSoT pin）。表示する件数と選び方の説明は review-guide-format.md の節の要約。正本が変わったら本ファイルを確認して pin を打ち直す -->
<!-- SSOT: code-review/references/review-guide-format.md#精読の解説 @bda3de4c -->
<!-- SSOT: code-review/references/review-guide-format.md#表示する精読の選び方 @af3f26b3 -->

# review-guide

PR を**読む人間**を支援する skill。指摘を出す（review / self-review）でも付いた指摘に応える（review-triage）でもなく、**diff のどこをどの順で読めばよいか**を案内する。主用途は自分の PR を後から理解すること、副用途は他者 PR に review を回した後の学習。もう 1 つの用途が**コミット前の読み合わせ**（`--walkthrough`）: self-review の後に精読をすべて読んで確かめ、見つかった修正をその場で入れてから、3 件を目安に解説する（止まるのは判断を聞くときと最後だけ）。難しい所の説明を組み立てる過程で実装の抜けや仕様の漏れが見つかるので、追加のレビューを兼ねる。読み合わせの工程（精読を選び、レビュー観点に答え、直せるものを直す）はガイドを読まない回にもコードの質を上げる。そのため `--hide-guide` ではガイドと解説を表示せずに同じ工程を踏み、締めだけを出す。

正本設計: `.claude/designs/20260916-code-review-review-guide-skill.md`。

## review / self-review / review-triage との違い

- review / self-review は severity 付き findings を**出す**。本 skill は findings を出さない。「レビュー観点」は「このファイルで何を見るか」の問いであって判定ではない。読み合わせ（Step 6）では、その問いに自分で答えた結果を解説に添える（判定の一覧は作らない）
- 出力は**セッション内のみ**。ファイルを書かない（例外は絶対厳守ルールの 4 つだけ）・コメントを投稿しない。コードを直すのは読み合わせの中だけ（Step 6・7。条件は絶対厳守ルール）。他の書き込みは base モードの読み順の記録 1 件（Step 5。読み合わせの締めで Step 7 が書き足す）と、作業ツリーの外に作る図の画像・確かめるための一時ファイルだけ
- **確かめる範囲と、表示する量を分ける**（GitHub issue #855）。精読は**精読に値するものだけ**を選び（数合わせで埋めない）、件数では切らない。読み合わせでは、そのすべてを読んで確かめる。利用者に見せるのは 3 件が目安（`--top N` で変えられる。判断を聞く精読は、超えても必ず見せる）で、残りは「ほかに難しい所」に 1 行ずつ並べ、番号で頼まれたら解説を出す。精読に値しないファイルは 1 行で流し読み / 不要に振る

## 絶対厳守ルール

- **書き込みは 4 つに限る**。ファイル作成・コメント投稿・push・commit・Issue 起票は一切しない。許される書き込みは次の 4 つだけ:
  1. base モードの Step 5 で `guide-order.sh` が git dir（作業ツリーの外。diff にも status にも出ない）に書く読み順の記録 1 件。`/guide-diff`（code-review の mod）の入力になる。毎回上書きし、読み合わせの締め（Step 7）で入れた変更の数を足す。mods が無い環境では読まれないだけ
  2. 読み合わせ（Step 6・7）で入れるコードの修正。`--walkthrough` / `--hide-guide` で起動した回（`WALKTHROUGH=1`）か、利用者が解説の途中で直すよう言った回に限り、**対象が今チェックアウトしている作業ツリーの変更のとき**だけ Edit で直す（Step 0 の `FIX_OK`）。直してよい範囲と、直さずに聞くものの線引きは Step 6
  3. 解説に付ける図を画像にする回の、画像ファイル。`mktemp -d` で作った作業ツリーの外のディレクトリにだけ、Bash で書く（`review-guide-format.md` の「図」）
  4. 答えを確かめるための写しと一時ファイル。`mktemp -d` で作った作業ツリーの外のディレクトリにだけ、Bash で書く（Step 6 の「どこで実行するか」）。作業ツリーのファイルは、確かめるためには書き換えない。作業ツリーで走らせた検査が作った未追跡のファイルは、自分の実行が作ったと言い切れるものだけ消す。使い終えたら、自分が作ったディレクトリを消す
- **各主張に `file:line` を添える**。「この PR で何をした」「難点」「主張 vs diff」に書く事実は、確認した `file:line` を根拠にする。確かめられないことは書かない（「難点: 特になし」を許す）。記録・コミットメッセージ・PR 本文の主張をそのまま採用せず、diff とコードで確かめる。例外は同じセッションでユーザーが伝えた前提・決定で、根拠を「セッション中の決定」と書く（Step 1.5）。コードの事実の根拠をこれで置き換えない
- **精読を数合わせで埋めない**。精読に値するものが 2 件なら 2 件で出す（Step 2）
- **表示の上限で、確かめる範囲を狭めない**。表示しない精読も、読む・答える・直すを同じに通す（Step 6）。core は流し読みに回しても「不要」には落とさない

## コスト×精度パイプライン設計（採用/不採用）

コスト×精度の 10 原則のうち **採用: 1（ファネル = triage-signals の分類と「精読に値するか」の線で、読むファイルを絞る。絞った後は件数で切らず、利用者に見せる段でもう一度、3 件を目安に絞る）**。**捨てた**: 5（精読の件数に上限を置かない。上限が確かめる範囲まで狭めていた。量は「値するか」の線と、5 件を超えた回に出す分割の検討で抑える / GitHub issue #855）/ 3・4・9（agent を起動しない。流れの把握もメインコンテキストで diff-slice の hunk から組む / 2026-12-10 決定・#655）/ 2・10（severity / confidence を付けない。判定ではなく説明）/ 6（蓄積しない。永続化なし）/ 7（反証レイヤーなし。説明文の根拠を `file:line` で強制し、無い主張は書かない。読み合わせで入れた修正は利用者が解説と並べて確かめ（`--hide-guide` の回は締めの前置きに変更前後と確かめ方を並べ）、Step 7 の判断で 2 回目の self-review か決定的な検証に回す）/ 8（静的な読解に機械判定オラクルが無い。読み合わせの締めで変異テストを提案するが、提案だけで回すのは呼び出し元なので捨てたまま）。

## 実行手順

### 0. 入力確定と diff 収集

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review-guide/references/step-0.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 1. PR コンテキスト（PR モードのみ）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review-guide/references/step-1.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 1.5 セッション中に伝えられた前提・決定（PR / base モード共通 / GitHub issue #291）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review-guide/references/step-1.5.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 2. 重要度スコアと 3 段振り分け（メインコンテキスト・agent なし）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review-guide/references/step-2.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 3. 流れの把握（メインコンテキスト・agent なし）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review-guide/references/step-3.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 4. 統合・執筆（メインコンテキスト）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review-guide/references/step-4.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 5. レポート出力

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review-guide/references/step-5.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 6. 精読の解説（読み合わせ / レポートの後 / GitHub issue #291）

`WALKTHROUGH=1` の回、または利用者がレポートの後に精読の解説を頼んだ回だけ入る（それ以外の回は Step 5 で終える）。

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review-guide/references/step-6.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 7. 読み合わせの締め（最後の精読の後）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review-guide/references/step-7.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

## Additional Resources

- `${CLAUDE_PLUGIN_ROOT}/scripts/guide-target.sh` — 解説する対象（PR か base との差分か）の決定（Step 0。渡された PR を取れなければ止まる）
- `${CLAUDE_PLUGIN_ROOT}/scripts/triage-signals.sh` — diff 収集と分類・リスク信号（`--pr` / `--base`）
- `${CLAUDE_PLUGIN_ROOT}/scripts/fetch-pr-context.sh` — PR 本文・コメントの取得（`--save`）
- `${CLAUDE_PLUGIN_ROOT}/scripts/diff-slice.sh` — 精読ファイルの hunk 切り出し
- `${CLAUDE_PLUGIN_ROOT}/scripts/guide-order.sh` — base モードの読み順の記録（Step 5。`/guide-diff` の入力）と、読み合わせで入れた変更の記録（Step 7。帯に出す）
- `${CLAUDE_PLUGIN_ROOT}/scripts/detect-recent-review.sh` — 直近のレビューとの突き合わせ（Step 7 の self-review 以降の変更）
- `${CLAUDE_PLUGIN_ROOT}/scripts/detect-mutation-tool.sh` — 変異テストの道具の検出（Step 7 の 4.。宣言 `.claude/mutation-test.sh` か、ルートの設定ファイルからの推測）
- `${CLAUDE_PLUGIN_ROOT}/references/review-guide-format.md` — レポート形式と 4 項目の書き方（Step 4 で Read）・精読の解説と締めの形式（Step 6・7）
- `${CLAUDE_PLUGIN_ROOT}/references/triage-guide.md` `## 3` — レビュー観点判定表（正本・複製しない）

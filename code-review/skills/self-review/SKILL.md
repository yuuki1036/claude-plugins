---
name: self-review
description: >
  組み込みの /code-review を中核に、仕様整合・推敲・計測を足すセルフレビュー。
  組み込みの指摘を severity×confidence マトリクスに写し、Issue・spec との食い違いは spec-compliance の reviewer が、CLAUDE.md が指す規約の文書との食い違いは claude-md-compliance の reviewer が見る。
  トリガー: 「セルフレビュー」「/self-review」「自分の変更を確認」「コミット前にチェック」
  引数: [base branch] [--staged] [--focus <観点>] [--exclude <観点1,観点2>] [--embed] (省略時は自動検出)
allowed-tools:
  - Bash
  - Read
  - Write
  - Edit
  - Agent
  - AskUserQuestion
  - Skill
---

<!-- 正本依存（SSoT pin）。「前提」の節の effort の説明（実行時の `${CLAUDE_EFFORT}` が体数と起動に効かず、agent の effort は high に固定すること）は orchestration-guide.md `## 5` の effort 設計意図を要約したもの。正本が変わったら「前提」を確認して pin を打ち直す -->
<!-- SSOT: code-review/references/orchestration-guide.md#5 @c18992bf -->

# Self Review

> **各 Step の手順は Step ごとのファイルにある**（`skills/self-review/references/step-<番号>.md`）。Step の見出しに来たら Read の行が指すファイルを最初に読み、スキップの条件もそのファイルで判定する。読んだら手順を終え、SKILL.md に戻ってファイル末尾の「次は」が指す Step の見出しへ進む（本文の分岐が戻り先を書いている回はそちらに従う）。見出しだけを見て、本文を読まずに進めない（Step 6 の定型と 6.4 の publish を読まずに締めた回は定型を出さなかった / GitHub issue #250・#426）。Step ファイルの中の `${CLAUDE_PLUGIN_ROOT}` は、この SKILL.md を Read したパスのプラグインのルートに読み替える

## review との違い

- PR 不要。ローカルのみで完結
- コミット前・PR 作成前の品質ゲートとして使用
- **指摘を探す中核は Claude Code 組み込みの `/code-review`**（GitHub issue #691）。review は自前の triage・reviewer・動的層で探す
- **コメント推敲（B 系統）を出すのは self-review だけ**（v2.45.0）。diff で追加・変更したコメントを**コードコメント規約の 2 観点**（正本: `.claude-plugin/lib/comment-rule.md` / 連結先の複製: `${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md`）で推敲し、severity マトリクスを通さない別枠セクションに before→after で出す。他人の PR に文面の推敲を投稿するのは越権になりやすいため review 側には入れない（**観点をここに書き下ろさない** — 軸の複製が増えると「2 観点のみ」が崩れる）
- **Markdown 推敲を出すのも self-review だけ**（v2.131.0 / GitHub issue #243）。diff で追加・変更した md の散文を writing-polish（未導入なら skip）に通す推敲 agent を Step 3 の一括発行に 1 体足し、B 系統と同じく severity マトリクスの外に before→after で出す。review に入れない理由は B 系統と同じ。起動条件・結果の扱い・適用の正本は `${CLAUDE_PLUGIN_ROOT}/references/md-polish-guide.md`（**推敲の基準はここにも guide にも書かない** — writing-polish の規約が正本）

## 組み込みのレビューとの分担

組み込みの `/code-review` は Claude Code に同梱の skill（`code-review`）で、手順は Claude Code が持つ（公開 docs: https://code.claude.com/docs/en/code-review-local ）。self-review はそれを subagent（包む agent）から Skill tool で 1 回呼び、戻った指摘を写す。

- **組み込みが見るもの**: target の差分の正しさのバグと、CLAUDE.md の規約に反する箇所。指摘の severity は Important / Pre-existing / Nit の 3 つ。Opus 5.5 以降では max 未満の effort で Pre-existing と Nit を既定で隠すので、`--include-nits --include-pre-existing` で出させる。target を省くと origin の既定ブランチから先の commit と未コミットの変更を見るが、Opus 5 の medium・high では upstream と比べて push 済みの commit を飛ばす。target には PR 番号・ブランチ名・パス・revision range（`a...b`）を渡せる（範囲の決め方は `scripts/builtin-target.sh`）
- **組み込みに届かないもの**: Issue・session-context・`--spec` の仕様、CLAUDE.md が指す先の規約の文書（読むとは限らない）、前回の指摘、`--focus` / `--exclude`。仕様との食い違いは spec-compliance の reviewer（仕様ソースがある回だけ）が、コードとコメントの食い違いと、書いた値を読む側が同じ値に戻せるかは comment-accuracy の reviewer（コメントか挙動を変えた回と、別の箇所で読まれる形式へ値を書いた回だけ / GitHub issue #701・#709）が、規約の文書との食い違いは claude-md-compliance の reviewer（CLAUDE.md が規約の文書を指す回だけ / GitHub issue #774）が、文面の推敲はコメント推敲と Markdown 推敲の agent が見る
- **実測した挙動**（2026-12-17）: subagent から呼ぶと組み込みは fork で動き、包む agent の下の孫として transcript に残る。target にブランチ名だけを渡すと、そのブランチと origin/HEAD の差だけを見る。複数のパスを空白区切りで渡すと、そのパスを見て ok を返した
- 組み込みの指示文は repo に写さない（Claude Code の版で変わる。挙動は公開 docs と実測で書く）

## コスト×精度パイプライン設計（採用/不採用）

コスト×精度の 10 原則のうち **採用: 2（2 軸スコア化 = 組み込みの指摘と仕様整合・コメント整合・規約整合の指摘を confidence × severity マトリクスで同じ報告に並べる。**コメント推敲（B 系統）と Markdown 推敲は 2 軸を持たずマトリクスを通さない別枠経路** / v2.45.0・v2.131.0）/ 4（モデルルーティング = 包む agent・仕様整合・コメント整合・規約整合・コメント推敲・Markdown 推敲はどれも opus）/ 8（外部オラクル = Step 1.7 の機械層先行実行。**プロジェクトが `.claude/review-oracles.sh` で宣言したときのみ**。宣言が無ければ no-op で、コマンドはプラグイン側で推測しない / v2.69.0・ADR-20260817170000）/ 9（構造化受け渡し = 包む agent は組み込みの戻り値の JSON 配列を囲みに入れて改変せずに返す）**。**捨てた**: 1（ファネル）・3（段階予算）・7（敵対的独立検証）は組み込みの中にあり、中身は公開 docs に無いので self-review 側で持たない。5（暴走ガード）は反復・起票を持たない単発レビューのため不要（例外は 2 つ。包む agent は Skill を 1 回だけ呼び Agent を起動しない。規約整合は 1 体・規約の文書を読む件数とたどる段数を限る（上限は `references/prompts/focus/claude-md-compliance.md` の手順 3 と 5））。6（証拠ラダー）は指摘蓄積・昇格の責務を failure-journal に委ねた。10（確信度フィールド化）は組み込みが確信度を返さないので、写し替えの固定値で置く（Step 4）。

## 設計原則: Generator と分離された Evaluator

self-review は `dev-workflow:git-commit-helper`（Generator: 変更を生成・コミットする側）から独立した Evaluator として機能する。同一コンテキストで生成と判定を行うと confirmation bias で見落としが増えるため、以下のフローを推奨する:

1. 実装・変更 → `/self-review` （別コンテキストで起動）
2. 指摘事項を修正
3. `/git-commit-helper` でコミット

包む agent と仕様整合・コメント整合・規約整合の reviewer も同じ思想で、どれも別コンテキストで diff を読み、オーケストレーターの推論を受け取らない。

## 前提

- **実行時の effort は体数にも起動にも効かない**（2026-12-10 決定 / #655）。オーケストレーター本人の思考量にだけ効き、payload の `effort` に記録するだけ:
  - 包む agent・仕様整合・コメント整合・規約整合の reviewer・推敲の agent の effort は spawn ごとに `high` を渡す（main と別のモデルで動く sub は session の effort を継がない。正本: orchestration-guide.md `## 5`）。組み込みの effort は args の先頭の `high` で渡す

## 実行手順

実行フェーズの共通詳細の正本:
→ Read `${CLAUDE_PLUGIN_ROOT}/references/orchestration-guide.md`（以下「orchestration-guide」）

**orchestration-guide は分冊されている。冒頭の「この分割の読み方」に従い、必要になった分冊だけをその時点で Read する**:

| 分冊 | Read するタイミング |
|---|---|
| `orchestration-measurement.md` | **publish の直前**（Step 6.4） |
| `orchestration-optional-flows.md` | 訂正の伝播前ガード（Step 7）/ embed mode（Step 6.5）の**適用条件を満たしたとき** |
| `md-polish-guide.md` | Markdown 推敲を**起動すると決まったとき**（Step 2。self-review 限定） |
| `rule-docs-guide.md` | ダイジェストの `## rule-docs` に**候補の行があるとき**か、`## prior-fixes` に観点 `claude-md-compliance` の行があるとき。`rule_docs=failed` の回は 5 節だけ（Step 2。規約整合の起動判定） |
| `design-review-guide.md` | ダイジェストの `## decision-docs` に**doc の行があるとき**（Step 2。決定系 doc の design-review 委譲） |

self-review では `isolation: "worktree"` を使わない等の差分は orchestration-guide `## 0` を参照。

**途中の Step で終える回**（Step 1 で変更が無い・diff が空で `FATAL:` が出た、など）は Step 8 を読まない。`git status --porcelain` に未追跡のファイルがあれば、今回の変更が diff に入っていないだけかもしれない。今回の変更に当たるファイルがあれば `git add -N -- <path>` で diff に入れて Step 1 からやり直す（どれが今回の変更か決められなければ、利用者に聞いて返信を待つ）。変更が本当に無い回は、呼び出し元のフローの途中なら、レビューしていないことと理由を 1 行で伝え、同じターンのまま呼び出し元の次の手順へ進む（GitHub issue #715）。利用者に base を聞く回は、返信を待つ。回し直しの上限で止めた回（Step 1 の `RERUN_LIMIT:`）は、この段落ではなく `${CLAUDE_PLUGIN_ROOT}/references/prior-fixes-guide.md` の 6 節の手順で締める（GitHub issue #860）。

### 1. diff 収集とコンテキスト準備

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/self-review/references/step-1.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 1.7 機械層の先行実行（原則 8 / `.claude/review-oracles.sh` を置いたプロジェクトのみ・`--embed` では skip）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/self-review/references/step-1.7.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 2. 構成の判定（仕様ソース・推敲・design-review・組み込みの範囲 / メインコンテキスト）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/self-review/references/step-2.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 3. 一括発行（組み込みを包む agent + 仕様整合 + コメント整合 + 規約整合 + 推敲）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/self-review/references/step-3.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 4. 戻り値の写し替えとスコープの判定

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/self-review/references/step-4.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 5. スコアリングとフィルタリング（2軸: confidence × severity）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/self-review/references/step-5.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 6. レポート出力

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/self-review/references/step-6.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 6.4. Event Bus publish（`review:completed` / 計測用）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/self-review/references/step-6.4.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 6.5. 構造化 findings JSON（embed mode のみ）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/self-review/references/step-6.5.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 7. 指摘の修正と報告

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/self-review/references/step-7.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 8. worktree teardown 連携（非 embed のみ）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/self-review/references/step-8.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

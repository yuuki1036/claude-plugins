---
name: review
description: >
  PRのコードレビューを実行する（組み込みの /code-review を中核に仕様整合と PR の会話との照合を足す）
  トリガー: 「レビューして」「/review」「コードレビュー」
  引数: [PR番号] [--emergency] (省略時は現在ブランチのPRを自動取得。--emergency は本番ホットフィックス向けの最小構成レビュー)
effort: high
allowed-tools:
  - Bash
  - Read
  - Write
  - Agent
  - EnterWorktree
  - ExitWorktree
  - AskUserQuestion
  - Skill
---

<!-- 正本依存（SSoT pin）。「前提」の節の effort の説明（実行時の `${CLAUDE_EFFORT}` が体数と起動に効かず、agent の effort は high に固定すること）は orchestration-guide.md `## 5` の effort 設計意図を要約したもの。正本が変わったら「前提」を確認して pin を打ち直す -->
<!-- SSOT: code-review/references/orchestration-guide.md#5 @583c2628 -->

# Review

> **各 Step の手順は Step ごとのファイルにある**（`skills/review/references/step-<番号>.md`）。Step の見出しに来たら Read の行が指すファイルを最初に読み、スキップの条件もそのファイルで判定する。読んだら手順を終え、SKILL.md に戻ってファイル末尾の「次は」が指す Step の見出しへ進む（本文の分岐が戻り先を書いている回はそちらに従う）。見出しだけを見て、本文を読まずに進めない（Step 7 のレポートの定型を読まないまま締めた回は定型を出さなかった / GitHub issue #250・#447）。Step ファイルの中の `${CLAUDE_PLUGIN_ROOT}` は、この SKILL.md を Read したパスのプラグインのルートに読み替える

## 前提

- 現在のブランチに PR が存在すること（PR がなければ終了）
- **指摘を探す中核は Claude Code 組み込みの `/code-review`**（GitHub issue #712。self-review と同じ形 / #691）。PR 固有の部分（PR の取得と前提確認・PR の会話・過去のレビューコメント・締めの流れ・`--emergency`）は、包む側の前後に置く
- **実行時 `${CLAUDE_EFFORT}` は体数にも起動にも効かない**（2026-12-10 決定 / #655）。オーケストレーター本人の思考量にだけ効き、payload の `effort` に記録するだけ:
  - **skill frontmatter の `effort`** — オーケストレーター（メインループ）の既定値。agent には効かない
  - 包む agent・仕様整合・コメント整合・規約整合の reviewer の effort は spawn ごとに `high` を渡す（main と別のモデルで動く sub は session の effort を継がない。正本: orchestration-guide.md `## 5`）。組み込みの effort は args の先頭の `high` で渡す

## 組み込みのレビューとの分担

組み込みの `/code-review` は Claude Code に同梱の skill（`code-review`）で、手順は Claude Code が持つ（公開 docs: https://code.claude.com/docs/en/code-review-local ）。review はそれを subagent（包む agent）から Skill tool で 1 回呼び、target に PR 番号を渡して、戻った指摘を写す。

- **組み込みが見るもの**: PR の差分の正しさのバグと、CLAUDE.md の規約に反する箇所。指摘の severity は Important / Pre-existing / Nit の 3 つ
- **組み込みに届かないもの**: PR の本文・会話・行単位のコメント、過去にマージされた PR のレビューコメント、Issue などの仕様（回ごとの文脈は届かない / #691 で確認）。仕様との食い違いは spec-compliance の reviewer（仕様ソースがある回だけ）が、コードとコメントの食い違いと、書いた値を読む側が同じ値に戻せるかは comment-accuracy の reviewer（コメントか挙動を変えた回と、別の箇所で読まれる形式へ値を書いた回だけ / GitHub issue #701・#709）が、CLAUDE.md が指す規約の文書との食い違いは claude-md-compliance の reviewer（規約の文書を指す回だけ / GitHub issue #774）が見る。この 3 体には PR の会話と過去のレビューコメントも渡す。組み込みの指摘は、オーケストレーターが写した後に PR の会話に照らしてタグを付ける（Step 5 の 5.4）
- **PR へ投稿しない**: 組み込みの `--comment` は使わない。review は返答のドラフトを出すだけで、投稿は利用者が GitHub の画面で行う（締めフロー 3）
- 組み込みの指示文は repo に写さない（Claude Code の版で変わる。挙動は公開 docs と実測で書く）

## コスト×精度パイプライン設計（採用/不採用）

コスト×精度の 10 原則のうち **採用: 2（2 軸スコア化 = 組み込みの指摘と仕様整合・コメント整合・規約整合の指摘を confidence × severity マトリクスで同じ報告に並べる）/ 4（モデルルーティング = 包む agent・仕様整合・コメント整合・規約整合はどれも opus）/ 9（構造化受け渡し = 包む agent は組み込みの戻り値の JSON 配列を囲みに入れて改変せずに返す）**。**捨てた**: 1（ファネル）・3（段階予算）・7（敵対的独立検証）は組み込みの中にあり、中身は公開 docs に無いので review 側で持たない（GitHub issue #712）。5（暴走ガード）は反復・起票を持たない単発レビューのため不要（例外は 2 つ。包む agent は Skill を 1 回だけ呼び Agent を起動しない。規約整合は 1 体・規約の文書 10 件・リンク 1 段で止める）。6（証拠ラダー）は指摘蓄積・昇格の責務を failure-journal に委ねた。8（外部オラクル）は PR diff レビューが対象で、型/テスト実行は feature-dev Phase 5.3 の役割と分離した。10（確信度フィールド化）は組み込みが確信度を返さないので、写し替えの固定値で置く（Step 5）。

## 実行手順

実行フェーズの共通詳細の正本 → Read `${CLAUDE_PLUGIN_ROOT}/references/orchestration-guide.md`（以下「orchestration-guide」）

**分冊されている。必要になった分冊だけをその時点で Read する**:

| 分冊 | Read するタイミング |
|---|---|
| `orchestration-measurement.md` | **publish の直前**（締めフロー 4） |
| `orchestration-optional-flows.md` | Issue 必読 / 訂正の伝播前ガード / embed mode の**適用条件を満たしたとき** |
| `rule-docs-guide.md` | ダイジェストの `## rule-docs` に**候補の行があるとき**。`rule_docs=failed` の回は 5 節だけ（Step 3。規約整合の起動判定） |
| `design-review-guide.md` | ダイジェストの `## decision-docs` に**doc の行があるとき**（Step 3。決定系 doc の design-review 委譲） |

### 0. Worktree への移動

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review/references/step-0.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 1. PR の取得と前提確認

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review/references/step-1.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 2. diff の保存とシグナルダイジェストの取得

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review/references/step-2.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 2.4. 直近レビューとの重複検出（skill 跨ぎ / 常時実行・agent なし）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review/references/step-2.4.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 2.5. PR コンテキストの扱い

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review/references/step-2.5.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 3. 構成の判定（モード・仕様ソース・コメント整合・規約整合・design-review・組み込みの args / メインコンテキスト）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review/references/step-3.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 4. 一括発行（組み込みを包む agent + 仕様整合 + コメント整合 + 規約整合）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review/references/step-4.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 5. 戻り値の写し替え・スコープの判定・PR の会話との照合

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review/references/step-5.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 6. スコアリングとフィルタリング（2軸: confidence × severity）

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review/references/step-6.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

### 7. レポート出力

入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/review/references/step-7.md` を Read する（手順・分岐・次の Step はそのファイルにある。見出しだけで進めない）。

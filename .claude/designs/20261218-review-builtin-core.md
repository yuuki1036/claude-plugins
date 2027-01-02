---
id: 20261218-review-builtin-core
title: PR の review の中核を組み込みの /code-review high に置き換える（#712 PR1）
status: approved
phase: current
last-validated: 2026-12-18
supersedes: []
superseded-by: null
issue: "#712"
spec: null
adrs: []
tags: [code-review, review]
---

# PR の review の中核を組み込みの /code-review high に置き換える（#712 PR1）

## TL;DR

`/code-review:review` の指摘を探す部分（Phase 0 のトリアージ・explorer・観点別 reviewer・specialist・反証・meta・冷や読み skeptic）を、Claude Code 組み込みの `/code-review high` の呼び出し 1 回に置き換える。呼び出しは subagent で包む。形は self-review（#691）に揃える。Issue の仕様に照らす spec-compliance の reviewer と、コードとコメントの食い違いを見る comment-accuracy の reviewer は、包む側に残す。PR に固有の部分（PR の取得・PR の会話との突き合わせ・締めのフロー・`--emergency`）は包む側の前後に置く。

## 背景 / 課題

GitHub #712（#693 から分けた）。self-review は #691 で中核を組み込みに置き換えた。PR の review も同じ形にすると、2026-12-18 に利用者が決めた。比較の計測は回さずに置き換える。組み込みには回ごとの文脈（PR の会話・Issue の仕様）が届かないので、その部分は包む側が持つ。

## ゴール / 非ゴール

- **ゴール**: review の SKILL と Step ファイルを新しい構成に書き換え、計測（publish・retro・metrics-update・`## 16`）が review の組み込みの層を self-review と同じ経路で数えるようにする
- **非ゴール**: 使われなくなった共有の references・prompts・scripts・userConfig の片付けは PR2。review-guide・review-triage・self-review の挙動は変えない

## 確定した前提

- 比較を回さずに置き換える。spec-compliance の reviewer は包む側で 1 体残す（2026-12-18 利用者決定）
- 組み込みは target に PR 番号を取れる（組み込みの skill の説明「a PR number/branch/path target」）。review は Step 1 で PR のブランチを checkout した worktree の中で呼ぶ

## 採用案

| Step | 中身 |
|---|---|
| 0〜2.5 | 今のまま（worktree・PR の取得と会話の保存・diff とシグナル・重複検出・過去のレビューコメント）。Vault 照合（旧 2.6）は外した（self-review も #691 で外している） |
| 3 | 構成の判定。モードは `default` と `emergency` だけ。`default` は plan で仕様ソースを探し、コメント整合の起動を `## focus-signals` で決める。組み込みの args は `high --include-nits --include-pre-existing --max-findings all <PR番号>` で固定 |
| 4 | 包む agent（opus・high・isolation なし）と、条件を満たした spec-compliance・comment-accuracy（isolation: worktree・`pr-context-rules.md` 付き）を 1 メッセージで発行 |
| 5 | 写し替え（self-review と同じ表）・スコープの判定・失敗の扱い・PR の会話との照合（組み込みの指摘にオーケストレーターがタグを付ける）・payload の `builtin_review` |
| 6 | スコアリング。組み込みの指摘はタグの加減算・降格・脱落の記録・マトリクス・userConfig だけを通す。実効閾値が MINOR より上の回（userConfig で `MAJOR` などを設定した回）は、組み込みの nit を 🔁 付録に並べる |
| 7 | レポート（「既存の問題」「スコープで外した」の節を足す）と締めフロー（今のまま） |

計測: publish は `builtin_review` / `comment_accuracy` の欠落と `builtin-not-invoked` を review でも判定する。`builtin_run` / `spec_run` / `comment_accuracy_run` も review に注入する。動的 3 層は `skip_reason: "builtin"`。retro の組み込みの層の分母に review の回を入れる。

## 設計判断ログ

| 判断 | 採った案 | 理由 |
|---|---|---|
| 組み込みの `--comment` | 使わない | review は返答のドラフトを出すだけで、投稿は利用者が行う約束（締めフロー 3）。`--comment` は組み込みがその場で投稿する |
| comment-accuracy | review でも self-review と同じ条件で残す | 組み込みが見るのは正しさのバグと CLAUDE.md の規約で、コメントと挙動の食い違いは専任の reviewer が見ていた（#701 で self-review に戻したのと同じ理由） |
| claude-md-compliance | review でも self-review と同じ条件で起動する（2026-12-24 決定 / #774） | 組み込みは CLAUDE.md の本文を見るが、リンク先の規約の文書を読むとは限らない。規約の文書を指さない repo では起動しない。`--emergency` でも起動しない。PR の会話と過去のレビューは、仕様整合・コメント整合と同じに渡す。組み込みと重なった指摘は規約整合の側を残す。手順 3〜7 と計測（`claude_md_compliance` / `claude_md_compliance_run`）にも同じ形で加わる（手順 5 では、重複の扱いとスコープの判定を規約整合の指摘にも当てる） |
| 書いた値の読み戻し | review でも self-review と同じ条件で、コメント整合の reviewer に見させる（2026-12-25 決定 / #709） | 係は増やさず、指示と起動条件（`triage-signals.sh` の `format-write`）を足す。diff の `+` 行が別の箇所で読まれる形式へ値を書くとき、読む側が同じ値に戻せるかを読むだけで確かめる。組み込みなど、ほかの指摘と重なるときは、別々に採点してから 1 件にまとめる（先にまとめると、一方のタグや上限がもう一方にも効き、単独なら報告に載る指摘が消える）。severity の高い方を残し、同じなら `[読み戻し]` の側を残す。スコープの判定（手順 5）も `[読み戻し]` の指摘に当てる。`--emergency` では起動しない。この係が起動した回で読み戻しの見逃しが 2 件見つかったら、専任の係に分ける |
| 報告閾値の既定 | `MINOR`（2027-01-02 決定 / #882。それまでは `MAJOR`） | review は PR に投稿せず、何を投稿するかは利用者が下書きから選ぶので、軽い指摘も本文で見せる |
| `--emergency` | 包む agent 1 体だけ。仕様整合・コメント整合・締めの 1・2 を飛ばし、バナーは残す | 旧版の最小構成（bugs + security の 2 体）に当たるものが組み込み 1 回で足りる |
| PR の会話・過去のレビュー | 仕様整合・コメント整合の reviewer に渡し、組み込みの指摘には後段でオーケストレーターがタグを付ける。REVIEW.md は書かない | 組み込みに回ごとの文脈は届かない（#691 で確認）。REVIEW.md は repo に書くファイルで、他人の PR の review で書くものではない |
| モード | `default` / `emergency` だけ | `doc-review` / `dba` / `supply-chain` / `skip` は観点別 reviewer を選ぶためのモードで、組み込みは diff の種類を問わず見る。publish の語彙は旧版の回を読むために残す |
| PR の分け方 | PR1 = 中核の置き換えと計測・doc（kvault は Vault 照合の Step 2.6 を消すのと同時に `_requirements` と SessionStart の確認から外し、userConfig の 3 キーは説明だけ「今は効かない」に直す）。PR2 = 使わなくなった共有のファイルと userConfig のキーの片付け（2026-12-19 決定: 起動しない agent のプロンプトは消し、旧版の記録を判定する根拠の `orchestration-dynamic-rounds.md`・`triage-dynamic-gates.md` は design-notes へ移す。triage-guide の旧節は `plan-reviewers.sh plan` の reviewer_plan.py とそのテストが読むので残し、reviewer_plan.py を仕様ソース探しだけに縮める作業と組みで別に扱う） | 置き換えと削除を分けると、PR1 の差分を手順の読み比べだけで確かめられる |

## 未解決事項 (open)

- 置き換えた review を実際の PR で回した結果（指摘の質・費用・時間）はまだ見ていない。回す前に利用者に聞く

## 実装ブリッジ (Implementation Bridge)

- `code-review/skills/review/SKILL.md` と `references/step-*.md`（2.6・4.9・5.5〜5.9 を消した）
- `code-review/scripts/publish-review-event.sh`（`BUILTIN_CORE_PLUGINS`）・`review-retro.sh`（`_builtin_core`）・`lib/metrics_update.py`
- `code-review/references/orchestration-measurement.md` `## 16`・`prompts/builtin-review.md`・README・共有 references の冒頭の注記
- `code-review/.claude-plugin/plugin.json`（kvault を外し、userConfig の 3 キーの説明を直す）・`hooks/scripts/check-deps.sh`（kvault の確認を外す）
- テスト: `.claude-plugin/scripts/tests/test_code_review_scripts.py`・`test_code_review_metrics_update.py`

## 関連

- `.claude/designs/20261217-self-review-builtin-core.md`（#691。手本にした形）

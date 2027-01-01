---
description: "PR（または base 指定のローカル diff）を人間が後から理解するための読み順ガイドを出す。精読に値するファイルを選んで実装の流れ順に並べ、表示する精読（3 件が目安）に 何をした / 難点 / 見る行 / レビュー観点 を付ける。投稿・永続化はしない。--walkthrough では精読をすべて確かめて、見つけた修正をその場で入れ、3 件を目安に解説する（読み合わせ。止まるのは判断を聞くときと最後だけ）。--hide-guide はガイドと解説を表示せずに読み合わせと同じ工程を踏み、締めだけを出す トリガー: 「PR の読み方」「読み順」「この PR を解説して」「このPR何やってる」「PR を理解したい」「読み合わせ」「/review-guide」 引数: [PR番号 | --base <ref>] [--top N] [--walkthrough] [--hide-guide]（省略時は現在ブランチの PR）"
allowed-tools:
  - Bash
  - Read
  - Grep
  - Glob
  - Edit
  - WebFetch
  - WebSearch
  - AskUserQuestion
argument-hint: "[PR番号 | --base <ref>] [--top N] [--walkthrough] [--hide-guide]"
---

**まず `${CLAUDE_PLUGIN_ROOT}/skills/review-guide/SKILL.md` を Read し、その手順に従う**（同名の command と skill は `Skill` tool で呼んでもこの本文が返り、SKILL.md には到達しない。`${CLAUDE_PLUGIN_ROOT}` が展開されていなければ `~/.claude/plugins/installed_plugins.json` の `code-review@…` の `installPath` を使う — cache を `ls` して選ばない（辞書順で旧版を掴む）。記憶から手順を再現しない / GitHub issue #219）。**SKILL.md が持つのは、全 Step に効く節（違い・絶対厳守ルール・パイプライン設計など）と、Step の並び・Read の行だけで、各 Step の手順は `${CLAUDE_PLUGIN_ROOT}/skills/review-guide/references/step-<番号>.md` にある。Step に入るたびに、その見出しの下の Read の行が指すファイルを読んでから進む**（GitHub issue #447）。

review-guide スキルを使用して、対象 PR（または `--base <ref>` のローカル diff）の読み順ガイドをセッションに出力してください。ファイル作成・コメント投稿・push・commit・Issue 起票は行いません。書き込みは base モードの読み順の記録 1 件（Step 5 で書き、読み合わせの締めの Step 7 で書き足す。`skills/review-guide/references/step-5.md`・`step-7.md`）と、読み合わせ（`--walkthrough` / `--hide-guide` の回か、解説の途中で直すよう言われた回）で入れるコードの修正（Step 6・7。`skills/review-guide/references/step-6.md`・`step-7.md`。作業ツリーが diff の対象そのものの回だけ）と、図を画像にする回の画像ファイルと、答えを確かめるための写し・一時ファイル（どちらも作業ツリーの外の一時ディレクトリ）だけです。

引数が渡されていればそれも考慮してください（PR 番号 / `--base <ref>` / `--top N` / `--walkthrough` / `--hide-guide`）。

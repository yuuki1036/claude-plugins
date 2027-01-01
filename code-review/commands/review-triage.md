---
description: "PR に付いたレビューコメント（bot / 人間）への対応を仕分ける。指摘ごとにコードで妥当性を確かめ、帰属と対応（fix now / follow-up / 返信のみ / 要確認）を決めて返信の下書きまで出す。投稿・修正はしない。レビューが見逃した指摘の原因を会話の記録から調べ、プラグインの改善の起票案にする トリガー: 「レビューコメントを精査」「レビュー対応を仕分けて」「review comment 精査」「レビューの見逃しの原因を調べて」「なぜレビューで見逃した」「/review-triage」 引数: [PR番号] [--missed [PR番号 | 場所と説明]]（省略時は現在ブランチの PR）"
allowed-tools:
  - Bash
  - Read
  - Grep
  - Glob
  - Skill
  - Agent
  - AskUserQuestion
argument-hint: "[PR番号] [--missed [PR番号 | 場所と説明]]"
---

**まず `${CLAUDE_PLUGIN_ROOT}/skills/review-triage/SKILL.md` を Read し、その手順に従う**（同名の command と skill は `Skill` tool で呼んでもこの本文が返り、SKILL.md には到達しない。`${CLAUDE_PLUGIN_ROOT}` が展開されていなければ `~/.claude/plugins/installed_plugins.json` の `code-review@…` の `installPath` を使う — cache を `ls` して選ばない（辞書順で旧版を掴む）。記憶から手順を再現しない / GitHub issue #219）。

review-triage スキルを使用して、PR に付いているレビューコメントを精査し、対応を仕分けて返信の下書きを出してください。投稿・push・コード修正は行いません。

引数が渡されていればそれも考慮してください（PR 番号・`--missed`）。`--missed` がある回は仕分けをせず、SKILL.md の Step 6（見逃しの原因調べ）だけを行います。

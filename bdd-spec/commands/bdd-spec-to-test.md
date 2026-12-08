---
description: 埋めた BDD spec（spec.md）から Vitest のテストと照合表を起こす
user_invocable: true
allowed-tools:
  - Read
  - Write
  - Glob
  - Grep
  - AskUserQuestion
---

**まず `${CLAUDE_PLUGIN_ROOT}/skills/spec-to-test/SKILL.md` を Read し、その手順に従う**（command 名と skill 名が違うので、`/bdd-spec-to-test` でも `Skill` tool の `bdd-spec:bdd-spec-to-test` でもこの本文が返り、SKILL.md には到達しない。`${CLAUDE_PLUGIN_ROOT}` が展開されていなければ `~/.claude/plugins/installed_plugins.json` の `bdd-spec@…` の `installPath` を使う — cache を `ls` して選ばない（辞書順で旧版を掴む）。記憶から手順を再現しない / GitHub issue #219）。

spec-to-test スキルを使って、埋めた BDD spec から Vitest のテストを起こしてください。

実行時の effort は ${CLAUDE_EFFORT} です（Read した SKILL.md の中の変数は展開されないので、SKILL.md の「effort 適応」はこの値で読む）。

## 引数

`$ARGUMENTS`:
- `spec=<path>` → 変換する spec.md（story ディレクトリでもよい）。省略時の選び方は SKILL.md の Phase 0
- `out=<path>` → テストの出力先。省略時は既存のテストの置き方から決める（SKILL.md の Phase 0）

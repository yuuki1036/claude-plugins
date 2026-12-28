---
description: "Claude Code の最新アップデートをキャッチアップし、既存プラグインへの改善を提案・適用する トリガー: 「キャッチアップ」「CC更新確認」「プラグイン改善」「新機能適用」 「Claude Codeの更新についていく」「プラグインをアップデート対応」「新機能を取り込む」 「リリースノート確認」「CC最新バージョンの機能確認」「/catch-up」"
allowed-tools:
  - WebSearch
  - WebFetch
  - Read
  - Write
  - Edit
  - Bash
  - AskUserQuestion
  - Agent
  - ToolSearch
effort: high
argument-hint: "[version-range | --unattended]"
---

**まず `${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/SKILL.md` を Read し、その手順に従う**（command 名と skill 名が違うので、`/catch-up` でも `Skill` tool の `harness-keeper:catch-up` でもこの本文が返り、SKILL.md には到達しない。`${CLAUDE_PLUGIN_ROOT}` が展開されていなければ `~/.claude/plugins/installed_plugins.json` の `harness-keeper@…` の `installPath` を使う — cache を `ls` して選ばない（辞書順で旧版を掴む）。記憶から手順を再現しない / GitHub issue #219）。

Claude Code の最新アップデートからプラグイン開発に関連する新機能を抽出し、開発中の全プラグインへの改善を提案・適用する。

引数に `--unattended` があれば、SKILL.md の「無人モード」の節に従う（AskUserQuestion を出さず、レポートを出して終える。予定タスクから回す形）。このときバージョン範囲の引数は使わない（範囲は無人モードが基準の版から決める）。`--unattended` が無く、バージョン範囲を渡したら（例: `/catch-up 2.1.80-2.1.86`）、SKILL.md の Phase 0 のモード選択は「特定バージョン範囲」で確定する。省略時は Phase 0 のとおりにモードを選ぶ。

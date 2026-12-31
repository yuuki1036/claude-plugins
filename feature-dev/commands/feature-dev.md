---
description: "新機能をコードベース理解 → 設計 → 実装 → 検証まで 8 phase で一気通貫に進める（explorer/architect agent・BDD spec ゲート・静的オラクル・self-review 委譲つき） トリガー: 「機能開発」「新機能を実装」「この機能を作りたい」「実装計画を立てて」「設計から実装まで」「一気通貫で実装」「/feature-dev」 引数: [機能の説明・Issue ID（省略可）]"
argument-hint: "[機能の説明 | Issue ID]（省略時は Phase 1 でヒアリング）"
allowed-tools:
  - Bash
  - Read
  - Edit
  - Write
  - Glob
  - Grep
  - Agent
  - TodoWrite
  - AskUserQuestion
  - Skill
  - EnterWorktree
  - ExitWorktree
---

**まず `${CLAUDE_PLUGIN_ROOT}/skills/feature-dev/SKILL.md` を Read し、その手順に従う**（同名の command と skill は `Skill` tool で呼んでもこの本文が返り、SKILL.md には到達しない。`${CLAUDE_PLUGIN_ROOT}` が展開されていなければ `~/.claude/plugins/installed_plugins.json` の `feature-dev@…` の `installPath` を使う — cache を `ls` して選ばない（辞書順で旧版を掴む）。記憶から手順を再現しない / GitHub issue #219）。**SKILL.md が持つのは、全 phase に効く節（適用範囲・原則）と、phase の並び・入口の条件・Read の行だけで、各 phase の手順は `${CLAUDE_PLUGIN_ROOT}/skills/feature-dev/references/phase-<番号>.md` にある。phase に入るたびに、その見出しの下の Read の行のファイルを読んでから進む** — 手順を読まずに進めた回は、Phase 6 の self-review を手順を通さずに呼び、Phase 6.7 を self-review の Step 7 で代わりに済ませ、Phase 6.9 と Phase 7（読み合わせ）を飛ばしてコミットの確認を出した（GitHub issue #350 / #426）。

feature-dev スキルを使用して、機能開発ワークフローを実行してください。

初期リクエスト: $ARGUMENTS

- 引数が Issue ID（`[A-Z]+-\d+` 形式）なら Phase 1.5 の Issue Context Detection で該当 Issue ファイルを読み、そこを要件の出発点にしてください。
- 引数が空なら Phase 1 でユーザーに何を作るのかをヒアリングしてください。
- 引数に `spec=<path>` が含まれていれば Phase 1.3 で spec を作らず、そのパスを `BDD_SPEC_PATH` に採用して Phase 1.4 へ進んでください（Phase 1.4〜3 は飛ばさない）。SKILL.md の「適用範囲」で足切りした回だけは設計までの phase を通らないので、パスを `BDD_SPEC_PATH` に採用して Phase 6 の `--spec` に渡し、「足切りしたこと」に「渡された spec は評価していない」と添えてください。渡された spec は、利用者が Phase 3 か Phase 6 以降の質問で直し方を選ぶまで書き換えないでください。
- 引数に `design=<path>` が含まれていれば Phase 1.5 でその design doc を baseline として読み、Phase 3 は前提確認（と、Phase 1.4 で spec に残った指摘）だけ、Phase 4 は delta 提案にしてください。
- 引数や会話で `worktree` が明示されていれば Phase 4.8 で worktree を作成し、実装以降をその中で進めてください（明示がなければ worktree は作らない）。

---
description: "セッション開始。引数の Issue ID を優先し、無ければブランチ名から判定（main ならダッシュボード）。新規着手で既存の作業が無ければ進め方を Issue と会話から決め（決めきれなければ確認を出す） トリガー: 「作業開始」「セッション開始」「今日の作業」「/start」 引数: [Issue ID] [今回の意図]（省略可）"
allowed-tools:
  - Agent
  - Skill
  - AskUserQuestion
  - EnterWorktree
  - mcp__linear__get_issue
  - mcp__linear__list_issues
  - Read
  - Write
  - Edit
  - Glob
  - Grep
  - Bash
  - TodoWrite
argument-hint: "[Issue ID] [今回の意図（「新規タスク」or やること）]（すべて省略可）"
---

<!-- 正本依存（SSoT pin）。進め方を指定した回の扱いは work-mode.md の「既存の作業がある回の指定」を要約したもの -->
<!-- SSOT: issue-workflow/skills/start/references/work-mode.md#既存の作業がある回の指定 @1159a025 -->

**まず `${CLAUDE_PLUGIN_ROOT}/skills/start/SKILL.md` を Read し、その手順に従う**（同名の command と skill は `Skill` tool で呼んでもこの本文が返り、SKILL.md には到達しない。`${CLAUDE_PLUGIN_ROOT}` が展開されていなければ `~/.claude/plugins/installed_plugins.json` の `issue-workflow@…` の `installPath` を使う — cache を `ls` して選ばない（辞書順で旧版を掴む）。記憶から手順を再現しない / GitHub issue #219）。

start スキルを使って、セッション開始時の作業準備をしてください。

引数: $ARGUMENTS

引数は `{Issue ID} [今回の意図（自由記述）]` の形で解釈してください。

- 第 1 トークンが Issue ID（`[A-Z][A-Z0-9]*-\d+` 形式）なら、**ブランチ名より優先**してその Issue を対象にしてください（ブランチが main のままでも Feature ブランチモードで読み込む）。その Issue の作業が別の worktree やブランチに既にあるか、そこへ移るかは Phase F2.5 が決めます（session-context だけで結び付いた（Claude アプリが作る）detached HEAD の worktree には移らず案内だけする。判定の細部は Feature ブランチモードのファイル（`${CLAUDE_PLUGIN_ROOT}/skills/start/references/modes/feature-branch.md`）の F2.5 に従い、ここから推測しない）。
- 残りの文字列は「今回の意図」です。**やることの中身が書かれていなければ新規着手**（例: `TEAM-123 新規タスク`）、**書かれていれば継続作業**（例: `TEAM-123 ログイン画面のバリデーション直す`）として Phase 1 の `TASK_INTENT` に分類してください。
- 新規着手の場合、Phase F2.5 でその Issue の既存の作業が見つからなければ（`none` / `fresh`）、Phase F7 で **進め方を決める**こと（基準も、決めきれない回だけ聞くときの聞き方も、同じファイルの F7 が読む work-mode.md に従い、ここから推測しない）。`feature_dev_plan:` を理由にスキップしないでください。既存の作業（既定ブランチに無いコミットか未コミットの変更）が見つかったら（`here` / `moved` / `branch`）、**確認を出さずブランチも作らず、続きとして扱う**（判定行に「続き（引数は新規）」と書く。GitHub issue #305。既存を捨てて新しく始めたいと言われたら、こちらでは消さずに手順を案内する）。ただし利用者が進め方を指定した回（「軽量フローで」など）は、既存の作業があってもその指定で進む（F7 に従う）。ほかに確認を出さずに報告・案内だけする回 — Issue が completed / canceled、作業が session-context だけで結び付いた detached HEAD の worktree にしか無い、など — は同じファイルの F7 に従う。
- 引数が空なら従来どおりブランチ名から判定してください。

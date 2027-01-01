---
description: "Web UI の動作確認（実機 E2E）・画面を使わないバックエンドと DB の確認・スタイル調整・スクリーンショット取得を行う。verify は正常・準正常・異常系を実機ブラウザで通し合否と証跡を残す トリガー: 「動作確認」「UIチェック」「E2E」「スクリーンショット」「スタイル調整」「見た目確認」「レスポンシブ確認」「/ui-verify」「visual check」「screenshot」「UI verification」「responsive check」「バックエンドの動作確認」「API の動作確認」 引数: [verify|backend|tune|snap] [target-url-or-path] [--screenshot=need|none] [--caller=<feature-dev|lightweight-flow>]"
allowed-tools:
  - Bash
  - Read
  - Edit
  - AskUserQuestion
  - Skill
  - mcp__plugin_dev-workflow_chrome-devtools__navigate_page
  - mcp__plugin_dev-workflow_chrome-devtools__new_page
  - mcp__plugin_dev-workflow_chrome-devtools__list_pages
  - mcp__plugin_dev-workflow_chrome-devtools__take_screenshot
  - mcp__plugin_dev-workflow_chrome-devtools__take_snapshot
  - mcp__plugin_dev-workflow_chrome-devtools__get_css_styles
  - mcp__plugin_dev-workflow_chrome-devtools__list_console_messages
  - mcp__plugin_dev-workflow_chrome-devtools__list_network_requests
  - mcp__plugin_dev-workflow_chrome-devtools__resize_page
  - mcp__plugin_dev-workflow_chrome-devtools__emulate
  - mcp__plugin_dev-workflow_chrome-devtools__click
  - mcp__plugin_dev-workflow_chrome-devtools__hover
  - mcp__plugin_dev-workflow_chrome-devtools__fill
  - mcp__plugin_dev-workflow_chrome-devtools__press_key
  - mcp__plugin_dev-workflow_chrome-devtools__wait_for
  - mcp__claude-in-chrome__navigate
  - mcp__claude-in-chrome__computer
  - mcp__claude-in-chrome__find
  - mcp__claude-in-chrome__read_page
  - mcp__claude-in-chrome__form_input
  - mcp__claude-in-chrome__read_console_messages
  - mcp__claude-in-chrome__read_network_requests
  - mcp__claude-in-chrome__tabs_context_mcp
  - mcp__claude-in-chrome__tabs_create_mcp
---

**モードが `verify` で引数に `--caller=` もあるときは、SKILL.md を Read する前に下の「呼び出し元からの早期終了」を先に見る**（verify 以外のモードの `--caller` は SKILL.md の定義どおり無視し、早期終了しない）。それ以外は（早期終了しなかった回も）**まず `${CLAUDE_PLUGIN_ROOT}/skills/ui-verify/SKILL.md` を Read し、その手順に従う**（同名の command と skill は `Skill` tool で呼んでもこの本文が返り、SKILL.md には到達しない。`${CLAUDE_PLUGIN_ROOT}` が展開されていなければ `~/.claude/plugins/installed_plugins.json` の `dev-workflow@…` の `installPath` を使う — cache を `ls` して選ばない（辞書順で旧版を掴む）。記憶から手順を再現しない / GitHub issue #219）。**SKILL.md が持つのは、どのモードでも通る節と、Step 3 の各モードの見出しと Read の行だけで、モードごとの手順は `${CLAUDE_PLUGIN_ROOT}/skills/ui-verify/references/modes/<モード>.md` にある。Step 3 で呼ばれたモードの見出しに来たら、その下の Read の行のファイルを読んでから進む**（1 本のままだと Read 1 回で読み切れず、後ろの節を読まないまま進めうる / GitHub issue #447）。

ui-verify スキルを使用して、Web UI の動作確認・バックエンドの確認・スタイル調整・スクリーンショット取得を実行してください。

引数が渡されていればそれも考慮してください（例: `verify`, `backend`, `tune`, `snap`, 対象 URL やパス、`--screenshot=need|none`、呼び出し元のワークフローからの `--caller=<feature-dev|lightweight-flow>`。`--caller` は確認を省く意味を持たない — 他スキルの `--embed` と違う）。
引数がなければユーザーに使用モードを確認してください。

## 接続方式（`chrome-profile-lock.sh` に渡す値）

`browser_connect` の userConfig の値: `${user_config.browser_connect}`

SKILL.md の `chrome-profile-lock.sh status` / `stop` は、この値を `DEV_WORKFLOW_BROWSER_CONNECT='<値>'` として前に付けて呼ぶ（GitHub issue #684）。値はこの command の本文が読み込まれたときに置き換わる。userConfig の値は `.mcp.json` の env で MCP プロセスにだけ渡り、Bash の環境には無い。渡さないと、userConfig だけで `autoConnect` / `userDataDir=<path>` にした環境を status が default として読む。上の値が空（userConfig が未設定）なら、空のまま `DEV_WORKFLOW_BROWSER_CONNECT=''` と渡す。同梱の lib がリポジトリの `.claude/dev-workflow.json` の `browser_connect` を読み、そこにも無ければ default になる。`default` と読み替えて渡さない（読み替えると、リポジトリの設定が無視される）。値が `${user_config` で始まるまま（置き換わらなかった）なら、そのまま渡してよい（同梱の lib が値として扱わない）。値に `'` が入っていれば `'\''` に置き換える。

## 呼び出し元からの早期終了（`verify --caller` のときだけ）

feature-dev / 軽量フローは UI に影響しない変更でも毎回この口を呼ぶので、SKILL.md を読む前に事前判定だけを済ませる（判定の正本は `scripts/ui-impact.sh`。SKILL.md の「事前判定」と同じ判定を先に行うだけ）:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/ui-impact.sh"
```

モードが `verify` で `UI_IMPACT=no`、引数に `--require` も `--targets` も無ければ、SKILL.md を読まずに、呼び出し元への結果として次の 5 行を出し、ui-verify の手順を終える（ブラウザも dev server も起こさない。verification.md も pending flag も書かない）:

```
UI_VERIFY_RESULT=skipped
UI_VERIFY_REASON=<ui-impact.sh の REASON の値>
UI_VERIFY_BROWSER=none
UI_VERIFY_RECORD=none
UI_VERIFY_UNCOVERED=none
```

5 行を出した後も**ターンを終えない**。終えるのは ui-verify の手順だけだ。呼び出し元（feature-dev の Phase 5.5・軽量フローの Step 3）の手順へ戻り、`UI_VERIFY_RESULT=` の分岐から同じターンで続ける。5 行で止まると呼び出し元の残りの手順（self-review 以降）が消え、最後の応答が 5 行だけになるので、どこで止まったかも分かりにくい（GitHub issue #697）。利用者が `--caller` を付けて直接呼んだ回（戻る先の手順が無い）は、5 行で終えてよい。直接呼んだ回とは、この会話で呼び出し元の手順の途中ではない回をいう。

それ以外（`UI_IMPACT=yes` / `UI_IMPACT=unknown` / `--require` か `--targets` あり）は SKILL.md を Read して続ける（事前判定はこの結果をそのまま使い、引き直さない）。

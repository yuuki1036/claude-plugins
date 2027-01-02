---
paths:
  - "*/hooks/**"
  - ".claude-plugin/lib/safe-hook.sh"
  - ".claude-plugin/scripts/auto-quality-check.sh"
  - ".claude-plugin/scripts/tests/hook_harness.py"
  - ".claude-plugin/scripts/tests/test_*_hooks.py"
---

# hook を書く・直すときの規約

- `hooks/` の下は `hooks.json` と `scripts/`（hook スクリプト）と `lib/`（`safe-hook.sh` などの複製）。hook スクリプトを `hooks/` の直下に置かない（/quality-check が warning を出す）。mods（`hooks.json` の `modules`）は 1 プラグインに 1 つなので、入口の `hooks/mod.ts` で束ねる。型の契約は `types/`
- hook スクリプトは `source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh"` を通して書く。`safe_hook_init` が stdin を消費する（消費しないと hook がハングする）
- stdout は Claude のコンテキストに入る。条件付きで黙るときは `safe_hook_error <category>` で exit 0 する（Validation / Dependency / Auth / NotFound は黙り、Unexpected だけ stderr に出す）
- 各プラグインの `hooks/lib/safe-hook.sh` は `.claude-plugin/lib/safe-hook.sh` の byte 一致の複製。正本を直して全複製へ反映する（`validate_plugin_quality.py` が不一致を止める）
- 注入・block 系の hook は、hooks.json の `if:` / `matcher` だけに頼らず、`INPUT=$(safe_hook_input)` で tool_input を読んで発火条件を自分でも判定する（手本: `dev-workflow/hooks/scripts/on-commit.sh`）。`if:` は best-effort のフィルタ。`git -C <dir> push` や `/usr/bin/git push` でも起動するよう、`Bash(git push *)` でなく `Bash(*git*push*)` の形で書く（#791）。この形は `git log --grep=push` のように語が並ぶだけのコマンドにも合う。どの形のパターンも、`$()`・バッククォート・`$VAR` を含むコマンドや分解できないコマンドで hook を起動する（公式 docs の「How `if` patterns match Bash commands」）。2026-07 の push-reminder の暴発は Bash 181 回中 33 回の発火で、`git push` 以外の 25 回はこの型だった。逆に、起動しない形もある: `Bash(git *)` は `timeout`・`env`・`xargs` を前に付けた git には合うが、`/usr/bin/git`・`bash -c "git …"`・`eval` には合わない（CC 2.1.355 で実測 / #647）。`safe_hook_input` を参照しない hook は `hook-self-judge` の warning が拾う。FileChanged の path-glob も想定外のパスに合いうるが、tool_input が無いので検査の対象外。一度も合わない matcher は CC 2.1.327+ の `/status` に出る
- guardrail-protect の PreToolUse(Bash) の検査は `hooks.json` に 1 本ずつ登録せず、`bash-guards.sh` から起動する（Bash のたびに全部が起動すると、PC が混んだときに時間切れで検査が抜ける / #884）。足すときは `hooks/lib/bash-guard-filters.sh` にフィルタの関数を、入口に起動の行を足し、全部を動かす回の一覧にも名前を足す
- 新しい hook は `command: "bash", args: ["<path>"]` の exec 形式で書く（CC 2.1.139+。シェル解釈を通さない）。スキーマは `.claude-plugin/schema/hooks.schema.json`
- 端末ベル・ウィンドウタイトルは `safe_hook_emit_bell` / `safe_hook_emit_window_title`（CC 2.1.141+）。単独の JSON 出力なので `safe_hook_emit`（plain text）と混ぜない
- テストは `hook_harness.py` で hooks.json を経由せずに直接叩き、発火する条件より黙る条件を厚く書く（暴発の影響範囲が最も広い）。正常系も ERR trap も exit 0 なので、rc ではなく stderr の `Unexpected` の有無で見分ける。不正 JSON は `run_hook(raw=...)` で流す。詳細は `docs/testing-pitfalls.md`
- hook スクリプトを直接実行しない（`guardrail-protect` の hook-isolation-guard が止める）。動かして確かめるときは `hook_harness.py` で隔離して叩く
- イベントを publish / subscribe する hook は `docs/event-bus.md` の命名規約とイベント表に従う

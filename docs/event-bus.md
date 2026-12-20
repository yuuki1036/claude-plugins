# Event Bus 規約（命名・イベント表・永続化・API・責務）

Claude Code の hook を Pub/Sub の Message Bus として使うための規約。Classmethod「Claude Code マルチエージェントオーケストレーションパターン」記事の Message Bus パターンをローカルで実装したもの。イベント命名規約・イベント表・永続化フォーマット・API はここが正本。イベント表は `validate_plugin_quality.py` の event-bus-sync が実際の `event_bus_publish` の呼び出しと照合する（2026-12-20 に CLAUDE.md から移した。CLAUDE.md には要点だけを残す）。

## イベント命名規約とイベント表（正本）

`<domain>:<verb-past>` の snake_case。プラグインプレフィックスは **付けない**（subscriber が publisher を意識しない疎結合設計）。

| イベント | 発火タイミング | publisher | 主な subscriber |
|---|---|---|---|
| `issue:completed` | Issue ファイルの status が completed に遷移 | issue-workflow | **issue-workflow:retrospective**（実装済） |
| `feature:implemented` | feature-dev Phase 7 完了 | **feature-dev**（実装済） | -（fire-and-forget） |
| `commit:created` | git commit 成功（PostToolUse Bash matcher で検知） | **dev-workflow**（実装済） | **issue-workflow:issue-maintain**（実装済） |
| `review:completed` | code-review Step 7（レポート出力後） | **code-review**（実装済） | **issue-workflow:issue-maintain**（実装済） |
| `failure:logged` | 再発しうる失敗を journal に記録 | **failure-journal**（実装済） | **issue-workflow:retrospective**（実装済） |
| `commit:receipt_checked` | git commit の後に、commit した内容を直近の self-review でレビューした内容と照合（記録だけ） | **code-review**（実装済） | -（`code-review/scripts/receipt-report.sh` で集計） |

### 責務の要点（詳細は下の「Publisher の責務」「Subscriber の責務」）

- Publisher: payload は最小限の JSON（識別子のみ、本文を含めない）。副作用がある場合は冪等性キーを含める
- Subscriber: `event_bus_tail` で読み出し自前で dedup。Hook 内での重い処理は禁止（別 skill / agent に委譲）

## 永続化

- イベントログ: `.claude/events.jsonl`（プロジェクトローカル、gitignored、JSON Lines 形式）
- 1 行 = 1 イベント: `{"ts":"<ISO8601>","plugin":"<name>","event":"<name>","payload":<obj>}`
- `plugin` は `SAFE_HOOK_NAME` がそのまま入る。hook 系は `dev-workflow:on-commit` のような
  `<plugin>:<hook>` 複合値、skill / command 系は素のプラグイン名になる（書式は publisher 依存）。
  **subscriber 側はプラグイン名の完全一致で絞らない** — 前方一致か event 名で絞る

## API（`safe-hook.sh` に含まれる）

```bash
# 発行
event_bus_publish "<event-name>" '<json-payload>'

# 直近 N 件取得（オプションで event 名フィルタ）
event_bus_tail "<event-name>" 10
event_bus_tail "" 20  # 全イベント

# ログクリア（テスト用）
event_bus_clear
```

## Publisher の責務

- 自プラグインから `event_bus_publish` を呼ぶ。**呼び出し元は hook とは限らない**（GitHub issue #185）:
  現在の 6 publisher のうち hook は 3 つで、残りは skill（`failure-journal:log-failure`）・
  command（`feature-dev`）・同梱スクリプト（`code-review/scripts/publish-review-event.sh`）
- payload は最小限の JSON（issue_id / file path / 識別子のみ。本文は含めない）
- 副作用がある場合は payload に冪等性キーを含める
- **`plugin` 欄の書式は publisher 側が決める**。hook 系は `SAFE_HOOK_NAME` をそのまま入れるので
  `dev-workflow:on-commit` のような `<plugin>:<hook>` 複合値になり、skill / command 系は素の
  プラグイン名になる。**subscriber はプラグイン名の完全一致で絞らない**（前方一致か event 名で絞る）
- **skill / command から呼ぶときは `safe_hook_init` を通さない**。あれは hook の stdin を消費する
  初期化で、stdin の来ない文脈で呼ぶとハングする。`SAFE_HOOK_NAME` を直接設定して
  `event_bus_publish` だけを使う（手本: `failure-journal/skills/log-failure/SKILL.md`）

## Subscriber の責務

- `event_bus_tail` で読み出し、自前で dedup（ts + event 名 + payload のハッシュ等）
- イベントログのフォーマットが将来変わる可能性があるので JSON Lines パーサ前提で実装
- Hook 内での重い処理は禁止（必要なら別 skill / agent に委譲）
- **`tail`/`grep` で直接読む経路を作らない**。`event_bus_tail` は `${CLAUDE_PROJECT_DIR:-$PWD}`
  を解決するので、worktree 内で実行したときの読み先が揃う。相対パスで直読みすると worktree と
  メインリポジトリで別のログを見る（`code-review/references/orchestration-measurement.md` に同型の実測）

## デバッグ

```bash
# 直近 10 件
tail -n 10 .claude/events.jsonl

# 特定イベントを追う
grep '"event":"issue:completed"' .claude/events.jsonl | jq .
```

## 設計判断: なぜ JSON Lines + ファイル？

- Claude Code はローカル CLI なので EventBridge / Redis Pub/Sub は過剰
- 記事の「デバッグ困難」リスクは `tail` / `grep` でカバー
- セッション跨ぎで参照可能（git にコミットしないが project-local には残る）
- 全プラグインに既に配布されている `safe-hook.sh` に乗せられるので追加配布物なし

# Shared State 規約（cross-plugin な永続ファイル）

複数プラグインが読み書きする shared state ファイルに **producer / consumer を明示する frontmatter** を必須化する。Classmethod「Claude Code マルチエージェントオーケストレーションパターン」記事の Shared State パターンを軽量実装したもの。

> Event Bus（時系列イベント）と shared state（最新状態の永続）は使い分ける。シグナル通知は events.jsonl、現在値の参照は shared state frontmatter を読む。

## frontmatter フォーマット

shared state markdown の冒頭に YAML frontmatter を置く。各 type のドメイン固有フィールドは別途追加してよい（衝突しない限り）。

```yaml
---
shared_state_type: session | follow-up | knowledge | verification | glossary | event-cache
producer: <plugin-name>           # 主な書き込み元
consumers: [<plugin>, ...]        # 読み出し側プラグイン
schema_version: 1                 # フィールド変更時に bump
last_updated: <ISO8601>           # 書き込み時に更新（producer が責任を持つ）
---
```

## type 一覧

| type | 配置 | producer | 主な consumers | 永続性 |
|---|---|---|---|---|
| `session` | `.claude/session-context.md` | issue-workflow（feature-dev は起動のたびに `work_mode` を書く。branch が一致する session-context が無ければ `issue_id` の無い最小形を作る） | code-review / issue-workflow（start の F2.5。branch-setup.sh existing が detached HEAD の worktree の issue_id を読む / issue-band が帯に出す Issue と作業モードを決める） | セッション単位（gitignored） |
| `follow-up` | `{DATA_DIR}/{slug}/follow-ups/*.md` | issue-workflow | issue-workflow（dashboard / issue-maintain） | 永続（committed） |
| `knowledge` | `{DATA_DIR}/{slug}/knowledge/**/*.md` | issue-workflow | issue-workflow（knowledge / knowledge-lint / start）/ code-review（spec-compliance の照合元）/ dev-workflow（diagnose が探索前に読む）/ feature-dev・design-doc（grill で決定記録として参照） | 永続（committed）。knowledge は共通契約フィールドではなくドメイン固有 frontmatter（kind/status/verified/updated/tags）で代替し、consumer 側も契約フィールド（shared_state_type 等）を読まない |
| `verification` | `.claude/verification/<branch>.md` | dev-workflow（ui-verify） | dev-workflow（pr-creator / verify-band の帯） | ブランチ単位（gitignored）。実施ケース・合否・どこまで起動したか（`scope`）・証跡パスを残し pr-creator が動作確認セクションに読む。帯は合否（`result`）・`scope`・確かめた内容（`tree`）・head・環境を読む |
| `glossary` | `{featuresDir}/all_spec.md`（既定 `features/`） | bdd-spec（create-spec が初期化し、用語を追加する） | bdd-spec（evaluate-spec の遷移の整合）/ feature-dev（code-architect が用語に従う・grill が別名禁止語を指摘する）/ dev-workflow（diagnose が探索前に読む） | 永続（committed）。プロジェクト側の文書で、knowledge と同じく契約フィールドの frontmatter は持たない（テンプレートは bdd-spec の `glossary-ssot.md`）。consumer も契約フィールドを読まない |
| （JSON・契約外） | project-hub のデータの置き場所（`$PROJECT_HUB_DIR`。既定 `${CLAUDE_CONFIG_DIR:-~/.claude}/project-hub`）の `<PJ>/config.json`（`status`）と `<PJ>/hub.json`（`session_id` / `host_session_id` / `name`） | project-hub（`scripts/hub.py`） | plugin-manager（update-all が project-hub の更新後に hub 系のセッションへ読み直しを頼む宛先にする / GitHub #460） | 利用者のホーム（repo の外）。JSON なので契約の frontmatter は持たない。plugin-manager は読むだけで、読めない PJ は飛ばす。キー名や `status` の値を変えると plugin-manager の宛先が黙って 0 件になるので、変えるときは update-all（`hooks/update-all-lib.ts` の `hubTargets`・`commands/update-all.md` の Phase 4.8）も直す |
| `event-cache` | （予約。events.jsonl の集計結果キャッシュ用） | - | - | - |

`{DATA_DIR}` は backend で決まる（local: `.claude/indie` / linear: `.claude/linear`）。
issue-workflow の backend 分岐規約に合わせた表記で、consumers は**プラグイン名**で書く
（frontmatter の `consumers` がプラグイン名を取るため。括弧内は主に読む skill）。

## Producer の責務

- 書き込み時に **必ず frontmatter を更新**する（`last_updated` の更新を含む）
- `schema_version` を変える場合は consumers 側の対応を確認してから bump する
- ファイル削除時は frontmatter を消すのではなく**ファイル自体を削除**する

## Consumer の責務

- frontmatter 不在のファイルも読める実装にする（**後方互換**: 既存ファイルが移行されるまで warning に留める）
- `shared_state_type` が想定外なら処理をスキップして warning 出力
- `last_updated` が極端に古い場合は stale 判定の判断材料に使ってよい

## 設計判断: なぜ frontmatter？なぜ flat な `.claude/shared/` に移行しない？

- 既存ファイルは **slug-scoped** な構造（`.claude/{workflow}/{slug}/knowledge/`）を持っており、flat 移行は 100+ 箇所のパス参照書き換えが必要でリスク高（2026-08 実測 114 箇所）
- frontmatter 規約だけなら配置はそのままで producer/consumer を明示でき、移行コストが極小
- 必要性が顕在化したタイミング（例: cross-plugin で同名ファイル衝突が頻発したら）に flat 移行を再検討する

## Gotcha

- session-context.md は **gitignored** なので frontmatter 不在のまま動くケースがある。consumer は frontmatter 必須を前提にしない
- follow-up は **committed** なので新規ファイルは frontmatter 付き必須
- **knowledge に共通契約フィールドの検査は無い**（GitHub issue #185）。`knowledge-lint` の 9 項目は
  broken link / 孤立知見 / index 不整合 / tags 表記ゆれ / 重複概念を見るもので、`shared_state_type` 等は
  対象外。上表のとおり knowledge はドメイン固有 frontmatter で代替する設計なので、これは欠落ではなく仕様

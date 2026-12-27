# 改善パターン集: 機能 → プラグイン改善デシジョンツリー

CC Catch-Up の Phase 4（Gap 分析）で使用するデシジョンツリーと具体的な before/after パターン。

---

## デシジョンツリー

各プラグインコンポーネントに対して、以下の判定を順に適用する。

### DT-1: Hook 改善

```
プラグインに hooks/hooks.json がある？
├─ Yes → DT-1a: 既存フック改善
│   ├─ PreToolUse/PostToolUse がある？
│   │   ├─ `if` 条件なし → [適用推奨] if 条件で発火を絞り込み（スクリプト簡素化）
│   │   └─ スクリプトで入力チェックしている → [検討] updatedInput で入力書き換えが有効か？
│   ├─ SessionStart で依存チェックしている？
│   │   └─ startup 以外でも走る？ → [検討] matcher `startup` で絞る（`once: true` はスキルの frontmatter の hook でしか効かない。P-2）
│   ├─ Stop フックがある？
│   │   └─ ブロック不要な処理？ → [検討] async: true で非同期化
│   └─ コンテキストにルール/状態を注入している？
│       └─ SessionStart が compaction の後に走らない（matcher が startup などに限られている）？ → [適用推奨] matcher を空にするか、matcher `compact` の entry を別に足して compaction の後にも再注入（PostCompact の stdout は context に入らないので使わない）
├─ No → DT-1b: 新規フック追加の検討
│   ├─ 外部依存がある？ → [検討] SessionStart で依存チェック
│   ├─ 設定ファイルを監視したい？ → [検討] FileChanged フック
│   ├─ セッション変数を保持したい？ → [検討] CLAUDE_ENV_FILE 活用
│   └─ タスク管理機能がある？ → [検討] TaskCreated/TaskCompleted フック
```

### DT-2: Agent 改善

```
プラグインに agents/ がある？
├─ Yes → 各エージェントについて:
│   ├─ maxTurns 未設定？ → [適用推奨] 暴走防止の安全弁追加
│   ├─ disallowedTools 未設定？
│   │   └─ 不要なツール（Write, Edit 等）がある？ → [検討] 明示的ブロック
│   ├─ effort 未設定？ → [適用推奨] タスク複雑度に応じた effort 設定
│   ├─ memory フィールド未使用？
│   │   └─ セッション間で学習すべき？ → [検討] memory スコープ設定
│   ├─ 外部 API を使う？
│   │   └─ mcpServers 未設定？ → [検討] エージェント固有 MCP 定義
│   └─ 他スキルに依存？ → [検討] skills フィールドでプリロード
├─ No → スキル内で Agent ツールを使っている？
│   └─ Yes → 複数スキルから呼ばれる？ → [検討] agents/ ディレクトリに抽出して再利用性向上
```

### DT-3: Skill 改善

```
プラグインに skills/ がある？
└─ Yes → 各スキルについて:
    ├─ effort 設定済み？（未設定は正常なので追加を勧めない）
    │   ├─ 別の手順の途中から呼ばれる？ → [検討] 外す（呼び出し元の後の手順まで effort が変わる。command の側へも移さない）
    │   ├─ 単独で使い、同名の command がある？ → [検討] command の側へ移すか外す（SKILL.md の側は効かない）
    │   └─ 単独で使い、別名の command がある？ → [検討] 両方に書くか、両方から外す（command から呼ぶと SKILL.md の側は効かない）
    ├─ paths 未設定？
    │   └─ 特定ファイルタイプに関連？ → [検討] paths で自動アクティベーション
    ├─ references/ で ${CLAUDE_PLUGIN_ROOT} 使用？
    │   └─ ${CLAUDE_SKILL_DIR} の方が適切？ → [検討] 変数の最適化
    ├─ 重い処理でメインコンテキストを消費？
    │   └─ context: fork 未使用？ → [検討] フォーク実行でコンテキスト保護
    └─ スキル実行中のみ有効なフックが欲しい？
        └─ hooks フィールド未使用？ → [検討] スキルスコープドフック
```

### DT-4: Manifest 改善

```
plugin.json を確認:
├─ userConfig 未使用？
│   └─ ユーザーがカスタマイズしたい設定がある？ → [検討] userConfig 追加
├─ agents フィールド未記載？
│   └─ agents/ ディレクトリがある？ → [適用推奨] agents フィールドに記載
├─ channels 未使用？
│   └─ リアルタイム通知が有効？ → [検討] channels 追加
└─ ${CLAUDE_PLUGIN_DATA} 未活用？
    └─ 永続データ保存が必要？ → [検討] PLUGIN_DATA でキャッシュ/状態管理
```

---

## Before/After パターン

### P-1: `if` 条件によるフック簡素化

**Before** (スクリプトでツール名を判定):
```json
{
  "hooks": {
    "PreToolUse": [{
      "type": "command",
      "command": "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/check-push.sh"
    }]
  }
}
```
```bash
# check-push.sh
cat > /dev/null
TOOL_NAME=$(echo "$CLAUDE_TOOL_USE_TOOL_NAME" | tr -d '\n')
if [[ "$TOOL_NAME" != "Bash" ]]; then exit 0; fi
INPUT="$CLAUDE_TOOL_USE_INPUT"
if echo "$INPUT" | grep -q "git push"; then
  echo "..."
fi
```

**After** (if 条件で直接絞り込み):
```json
{
  "hooks": {
    "PreToolUse": [{
      "type": "command",
      "command": "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/check-push.sh",
      "if": "Bash(git push*)"
    }]
  }
}
```
```bash
# check-push.sh（簡素化）
cat > /dev/null
echo "⚠️ push 前にセルフレビューを推奨"
```

### P-2: 依存チェックを startup に限定

`once: true` は公式 docs で、スキルの frontmatter に書いた hook でだけ効き、settings と agent の frontmatter では無視されると書かれている。docs が挙げるのはスキルの frontmatter だけで、m1 の transcript でも、プラグインの hooks.json で `once: true` を付けた hook が compaction の後に走っていた（GitHub issue #543）。1 回に絞りたいなら matcher で起動の種類を選ぶ。

**Before**:
```json
{
  "hooks": {
    "SessionStart": [{
      "matcher": "",
      "hooks": [{
        "type": "command",
        "command": "bash",
        "args": ["${CLAUDE_PLUGIN_ROOT}/hooks/scripts/check-deps.sh"]
      }]
    }]
  }
}
```

**After**:
```json
{
  "hooks": {
    "SessionStart": [{
      "matcher": "startup",
      "hooks": [{
        "type": "command",
        "command": "bash",
        "args": ["${CLAUDE_PLUGIN_ROOT}/hooks/scripts/check-deps.sh"]
      }]
    }]
  }
}
```

### P-3: `async: true` でノンブロッキング化

**Before** (Stop フックがセッション終了をブロック):
```json
{
  "hooks": {
    "Stop": [{
      "type": "command",
      "command": "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/session-review.sh"
    }]
  }
}
```

**After**:
```json
{
  "hooks": {
    "Stop": [{
      "type": "command",
      "command": "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/session-review.sh",
      "async": true
    }]
  }
}
```

### P-4: Agent `maxTurns` 追加

**Before**:
```yaml
---
name: doc-resolver
description: ドキュメント解決エージェント
model: opus
effort: high
tools: Read, Glob, Grep
---
```

**After**:
```yaml
---
name: doc-resolver
description: ドキュメント解決エージェント
model: opus
effort: high
maxTurns: 15
tools: Read, Glob, Grep
---
```

### P-5: `${CLAUDE_SKILL_DIR}` でパス参照最適化

**Before**:
```markdown
Read `${CLAUDE_PLUGIN_ROOT}/skills/my-skill/references/guide.md`
```

**After**:
```markdown
Read `${CLAUDE_SKILL_DIR}/references/guide.md`
```

### P-6: `userConfig` でユーザーカスタマイズ

**Before** (ハードコードされた設定):
```markdown
## 設定
コミットメッセージは日本語で記述する。
```

**After** (plugin.json):
```json
{
  "userConfig": {
    "commit_language": {
      "description": "コミットメッセージの言語 (ja/en)",
      "required": false,
      "default": "ja"
    }
  }
}
```
```markdown
## 設定
コミットメッセージは ${user_config.commit_language} で記述する。
```

### P-7: `${CLAUDE_PLUGIN_DATA}` で永続データ

**Before** (auto memory に依存):
```markdown
Write instinct data to `~/.claude/projects/.../memory/instincts.md`
```

**After**:
```markdown
Write instinct data to `${CLAUDE_PLUGIN_DATA}/instincts.json`
```

### P-8: `paths` で自動アクティベーション

**Before** (description のトリガーフレーズのみ):
```yaml
---
name: review
description: コードレビュースキル。トリガー: 「レビュー」
---
```

**After**:
```yaml
---
name: review
description: コードレビュースキル。トリガー: 「レビュー」
paths:
  - "**/*.ts"
  - "**/*.tsx"
  - "**/*.py"
---
```

### P-9: `context: fork` でコンテキスト保護

**Before** (重いスキルがメインコンテキストを消費):
```yaml
---
name: session-start
description: セッション開始スキル
allowed-tools: Agent, Read, Glob, Grep, ...
---
```

**After**:
```yaml
---
name: session-start
description: セッション開始スキル
context: fork
allowed-tools: Agent, Read, Glob, Grep, ...
---
```

### P-10: `FileChanged` で設定ファイル監視

**Before** (変更検知なし):
```json
{
  "hooks": {
    "SessionStart": [{ "type": "command", "command": "..." }]
  }
}
```

**After** (設定変更をリアルタイム検知):
```json
{
  "hooks": {
    "SessionStart": [{ "type": "command", "command": "..." }],
    "FileChanged": [{
      "type": "command",
      "command": "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/on-config-change.sh",
      "matcher": ".claude/session-context.md"
    }]
  }
}
```

### P-11: Opus 4.7 以降の effort 調整 (`max` → `xhigh`)

Opus 4.7 で `xhigh` が新設され、以降の世代（Opus 4.8 / Opus 5 / Sonnet 5 含む）でコーディング・エージェント用途の推奨設定。`max` は overthinking の傾向があり、diminishing returns が出やすい。

**Before** (Opus 4.6 までの設定):
```yaml
---
name: code-reviewer
description: コードレビューエージェント
effort: max
---
```

**After** (Opus 4.7 以降向け):
```yaml
---
name: code-reviewer
description: コードレビューエージェント
effort: xhigh
---
```

判定基準:
- **コーディング / エージェント系** → `xhigh`（推奨デフォルト）
- **intelligence-sensitive な軽作業** → `high`（従来維持）
- **max 継続が妥当な場面** → 明確に精度>コストで、overthinking が許容されるケースのみ
- **`low` / `medium`** → Opus 4.7/4.8 では複雑タスクに under-thinking リスクがあったが、**Opus 5 世代では low/medium が旧世代の high 級に強い**。ルーチン作業・探索段は積極的に下げてよい（複雑な判断段は引き続き `high` 以上）
- **段の意味は世代で変わる** → Opus 5.6 は 5.5 と同じ 5 段を持つが、同じ段でも思考の量は違う。公式は既定の `medium` から始め、`low` を含む複数の段を自分のタスクで比べるよう勧めている（https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-6 ）。上の `xhigh` / `high` は Opus 5 までの世代で決めた基準で、5.5 からは既定が `medium` に変わった。5.5 以降で新しく段を決めるときは `medium` から比べる。決めてある段は、費用か質が合わなくなったら測り直す

---

## 優先度判定ガイド

| 優先度 | 基準 | 例 |
|-------|------|-----|
| **High** | 安全性向上 or UX の明確な改善 | maxTurns（暴走防止）、if条件（不要発火の排除） |
| **Medium** | 機能強化 or 開発効率向上 | userConfig、PLUGIN_DATA、CLAUDE_SKILL_DIR、SessionStart の matcher（重複実行の抑制） |
| **Low** | 最適化 or 将来対応 | paths、context:fork、async、channels |

# 閾値設定

doc-freshness が使う各種閾値のデフォルト値と、プロジェクト側で上書きする方法。

## デフォルト値

| 項目 | デフォルト | 意味 |
|---|---|---|
| `thresholds.current` | `60` 日 | `phase: current` の stale 閾値（超過は **warn**） |
| `thresholds.target` | `15` 日 | `phase: target` の stale 閾値（超過は **error**） |
| `gracePeriodDays` | `7` 日 | 新規ファイルの猶予期間 |
| `lineLimits.warn` | `200` 行 | harness doc の行数 warn 閾値 |
| `lineLimits.error` | `300` 行 | harness doc の行数 error 閾値 |
| `harnessDocs` | `["CLAUDE.md", "AGENTS.md"]` | 行数ガード対象ファイル名 |

## プロジェクト側の上書き

`.claude/doc-freshness.json` を置けば全項目を上書きできる:

```json
{
  "thresholds": {
    "current": 7,
    "target": 30
  },
  "gracePeriodDays": 14,
  "lineLimits": {
    "warn": 100,
    "error": 150
  },
  "harnessDocs": ["CLAUDE.md", "AGENTS.md", "docs/conventions.md"]
}
```

- 部分上書きは可（指定したキーのみ反映、未指定はデフォルト）
- JSON が parse できない場合はデフォルトで続行し warn 出力

## 閾値の根拠

### `thresholds.current = 60`（0.5.0 で 5 → 60・error → warn に変更）

旧デフォルト（5 日 / error）は「current doc は週次でレビューされる」前提だったが、実運用では成立しなかった: 実装済みスナップショットとして安定した doc に週次再検証を要求した結果、自リポジトリで design doc 全件が恒常 stale error のまま放置される「誰も見ない信号」が実測された（2026-07 精査）。current の乖離は時間でなく**コード変更**で生じるため、時間閾値は「四半期レビュー未満の安全網」（60 日）+ warn に緩め、error は target に限定する。

### `thresholds.target = 15`

将来計画は週次レビュー対象にならないが、2-3 週間放置すると古い前提のまま残り mismatch を生む。15 日は週次の 3 倍で「半月レビュー」の感覚。

### `gracePeriodDays = 7`

新規 doc 作成直後は frontmatter / レビューが整っていない。観察事例で「PreToolUse hook が新規 doc 作成を阻害する failure mode」が報告されているため、frontmatter 検知は PostToolUse hook（非ブロッキング警告）のみで行い、grace period 内の欠落は skill 側でも warn 止まりにする。7 日は「次の週次レビューまで」の意。hook の設定は `hook-config.md` を参照。

### `lineLimits = {200, 300}`

harness doc は毎セッション読まれるため、長いほど context を使い、指示も守られにくくなる。

- 200 行: 公式ドキュメントは 1 ファイル 200 行未満を勧めている（https://code.claude.com/docs/en/memory ）
- 300 行: 内容の整理では足りず、ファイルの分割（`.claude/rules/` やサブディレクトリの CLAUDE.md）を検討する水準

## 上書き例

### 厳しめに運用したい（doc を週次レビューするチーム等）

```json
{
  "thresholds": { "current": 7, "target": 7 },
  "lineLimits": { "warn": 100, "error": 150 }
}
```

### ゆるめに運用したい（個人プロジェクト等）

```json
{
  "thresholds": { "current": 180, "target": 60 },
  "gracePeriodDays": 30
}
```

### harness doc を増やしたい

```json
{
  "harnessDocs": [
    "CLAUDE.md",
    "AGENTS.md",
    ".cursor/rules/main.md",
    "docs/coding-conventions.md"
  ]
}
```

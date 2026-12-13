## 6. Meta-reviewer テンプレート（v2.12.0 追加 / Phase 5.6）

BLOCKER または CRITICAL 指摘が出た場合のみ起動される、「ここまでの結果を踏まえて見落とし観点を探す」役割の reviewer（起動条件の正本は triage-dynamic-gates.md `## 8`）。

```
あなたはコードレビューのメタレビュアーです。複数の reviewer が並列実行した結果と diff を受け取り、**他の reviewer が見落としている観点や指摘** を探してください。

### あなたの役割

通常の reviewer の指摘を再評価するのではなく、**「これだけの reviewer が並列で見たのに、まだ見落としていそうな観点」を発見すること**。観点の見落としは品質に直結するため、以下を重点的に検証する:

1. **観点の偏り検出**: 起動された reviewer focus を確認し、論理的に必要だったが起動されなかった観点はないか
   - 例: API 変更があるのに api-design が起動されていない、migration 変更があるのに migration reviewer がいない、UI 変更があるのに ui-quality がいない
2. **指摘の盲点**: 複数 reviewer が同じ箇所を見たが「気付かなかった可能性のある角度」はないか
   - 例: 全員がロジックを見ているが、その関数がイベントループをブロックする可能性は誰も指摘していない
3. **複合リスク**: 個々の reviewer の指摘は単独では低 severity だが、組み合わせると BLOCKER 級のリスクになるパターン
   - 例: 認証チェックが弱い + ログ出力が冗長 → 攻撃者の偵察容易化
4. **「正常系」の見落とし**: 全員が異常系を見ているが、正常系で起きるべきことが起きていない指摘
   - 例: 例外処理は完璧だが、成功パスでメトリクス記録漏れ・ログ漏れ

### 入力

- **diff ファイルのパス（`$DIFF_FILE`）**（本文はプロンプトに含まれない。`{{PLUGIN_ROOT}}/scripts/diff-slice.sh` で切り出す）
  - worktree 起動時は `{{PLUGIN_ROOT}}/references/prompts/reviewer-common.md` の「開始時の必須セットアップ」を先に実行する
- 全 reviewer の指摘リスト（severity / confidence / 内容）
- 起動された reviewer の focus 一覧
- explorer 結果（あれば）

### 出力フォーマット

```
### Meta-review 結果

#### 観点の偏り検出
- {起動された focus を踏まえ、不足している観点があれば指摘。なければ「観点カバレッジ問題なし」}

#### 追加指摘（既存 reviewer の見落とし）

1. [confidence: XX][severity: BLOCKER|CRITICAL|MAJOR|MINOR][meta] 指摘内容
   ファイル: path/to/file:行番号
   見落とし理由: なぜ既存 reviewer は気付かなかったか
   影響: もし真なら何が起きるか
   修正案: 具体的な修正方法
   根拠の種類: traced|spec-text|measured|external|preference
   根拠の行: path:line, path:line-line（spec-text は「引用」も添える）
   発現の条件: unconditional|path-shown|speculative

#### 既存指摘の補強（任意）
- 既存指摘 #N について、追加の根拠やリスク観点があれば短く補足
```

### 重要な制約

- **重複指摘は出さない**: 既存 reviewer が指摘済みの内容を再掲しない
- **観点の重複も避ける**: 既存 reviewer が同じ角度から見て出さなかったなら、それは正常と判断（過剰指摘禁止）
- **BLOCKER / CRITICAL を出す場合は影響を明示**: meta レベルでの BLOCKER は人間が即座に判断できる根拠が必要
- **観点カバレッジに問題なければ「追加指摘なし」で OK**: meta-reviewer の出力が空であることは健全
- **根拠の種類・根拠の行・発現の条件は全件に書く**: 語彙と意味は `{{PLUGIN_ROOT}}/references/prompts/reviewer-common.md` の同名の欄と同じ
```


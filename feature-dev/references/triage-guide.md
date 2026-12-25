# Phase 1.7 トリアージガイド（feature-dev）

Phase 1.7 は実装開始前にメインコンテキストで feature 要件・Issue context・プロジェクト特性を分析し、
explorer / architect の構成を動的に決定するフェーズ。Phase 6 の reviewer 構成はここでは決めない（Section 6）。

## 1. Phase 1.7 概要

- **メインコンテキストで実行する**（Agent ツールは使わない）
- 2 段階判定: Stage 1（タイプ判定）→ Stage 2（体数・フォーカス・冗長度決定）
- 出力はエージェント構成テーブル
- code-review の Phase 0 トリアージと同じ思想だが、「実装前なので diff がない」差分に適応

**code-review との違い:**

| 観点 | code-review Phase 0 | feature-dev Phase 1.7 |
|---|---|---|
| 入力 | diff + PR コンテキスト | feature 要件 + Issue context + プロジェクト特性 |
| Agent 種 | 2（explorer / reviewer） | 2（explorer / architect） |

## 2. 入力情報

Phase 1.7 実行前に以下の情報を収集する:

| 情報 | 取得方法 | 必須 |
|---|---|---|
| feature 要望 | `$ARGUMENTS` + Phase 1 Discovery の確認結果 | Yes |
| Issue context | Phase 1.5 で検出した Issue ファイル（あれば） | 任意 |
| `feature_dev_plan:` frontmatter | Issue ファイルから抽出（あれば） | 任意 |
| CLAUDE.md | プロジェクトルートから読み込み | 存在する場合 |
| プロジェクト特性シグナル | `package.json` 主要依存、ディレクトリ構造 | 存在する場合 |
| 実行時 effort | `${CLAUDE_EFFORT}` | Yes |

## 3. Stage 1: タイプ判定

### feature タイプ判定

要望文と Issue context から以下のタイプを判定する（複数該当可）:

| タイプ | シグナル |
|---|---|
| **bugfix** | 「修正」「直す」「fix」「バグ」「動かない」 |
| **extension** | 「追加」「拡張」「〜にも対応」既存機能の延長 |
| **new-feature** | 「新しい」「新規」「導入」既存に類似のないもの |
| **refactor** | 「リファクタ」「整理」「分割」機能変更なし |
| **migration** | 「移行」「アップグレード」「v2 → v3」など |
| **cross-cutting** | 認証・ログ・エラー処理・i18n など横断的関心事 |

### explorer の必要性判定

以下のいずれかに該当する場合、explorer が必要:

- 既存コードベースに **似た機能が存在**（参照すべきパターンあり）
- 変更対象が **複数モジュールに跨がる** 可能性
- **共通モジュール**（`utils/`, `shared/`, `lib/`, `common/`, `helpers/`）への影響あり
- **migration / refactor タイプ**（既存実装の完全理解が必須）
- Issue context が **不在 or 不十分**（`feature_dev_plan:` がない or 内容が薄い）

以下に該当する場合、explorer をスキップ可能:

- Issue context に **完備された `feature_dev_plan:`** が存在
- 単純な **typo / コピペ修正** レベルの bugfix
- 完全に **隔離されたモジュール** への isolated 追加

### architect の観点判定

architect は常に最低 1 体必要。複数観点を起動する条件:

| 観点 | 起動条件 |
|---|---|
| **minimal-changes** | 常時必須（最小変更案を必ず 1 つ提示） |
| **clean-architecture** | new-feature / refactor タイプ、または cross-cutting（prompt に `Module design vocabulary: ${CLAUDE_PLUGIN_ROOT}/references/module-design.md` を渡す。本文は貼らず architect に Read させる） |
| **pragmatic-balance** | high effort 以上、かつ minimal vs clean のトレードオフが顕著 |
| **migration-strategy** | migration タイプ専用（段階移行・ロールバック戦略） |

### React/Next.js 判定

`package.json` に `react` / `next` が含まれる場合:
- architect に **vercel-best-practices** 観点を追加する

### 外部ライブラリ最新仕様の参照

新規・変更で外部ライブラリ（React, Next.js, Prisma, Vue, FastAPI 等）の利用が含まれる場合、
Phase 4 で architect を起動する前に、メインコンテキストが context7 で最新の仕様を引き、要点を各 architect に渡す
（モデル学習データの cutoff を越える破壊的変更の誤判定を避けるため）。architect は Glob / Grep / Read しか持たず、自分では引けない。
手順は `skills/feature-dev/references/phase-4.md` の "Library docs injection"。Phase 1.7 では引かない。

## 4. Stage 2: 体数・フォーカス決定

### explorer の体数と focus

| feature 特性 | 体数 | focus の切り方 |
|---|---|---|
| Issue context 完備 + 単純追加 | 0 | スキップ |
| 単一モジュールへの isolated 追加 | 1 | 類似機能トレース |
| 既存機能の拡張（中規模） | 2 | 類似機能 + アーキ層マッピング |
| cross-cutting / 複数モジュール | 2-3 | + 共通モジュール影響範囲 |
| refactor / migration | 3-4 | + 履歴コンテキスト + 依存追跡 |
| 大規模 greenfield 機能 | 3-5 | レイヤー別（UI / API / DB） |

### architect の体数と focus

| feature 特性 | 体数 | focus の切り方 |
|---|---|---|
| Issue context に既存 `feature_dev_plan:` あり、または `design=` で design doc を受け取った | 1 | delta 提案（再設計しない） |
| 標準的な機能追加 | 1-2 | minimal-changes [+ clean-architecture] |
| トレードオフが顕著 | 2-3 | + pragmatic-balance |
| migration タイプ | 2 | migration-strategy + minimal-changes |

## 5. Effort 適応

実行時 effort = `${CLAUDE_EFFORT}` に応じて上限を調整する:

| effort | explorer 上限 | architect 上限 | 備考 |
|---|---|---|---|
| `low` | **0**（Phase 2 skip） | 1 | 速度優先。clarifying questions も最小化 |
| `medium` | 2 | 1 | 軽量だが explorer は許可 |
| `high`（既定） | 3 | 2 | 標準構成 |
| `xhigh` | 5 | 3 | 多角的検証 |
| `max` | 6 | 3 | 上限まで使い、深掘り優先 |

Phase 6 のレビューの構成は self-review が持つ（組み込みの `/code-review` を包む agent と、条件を満たしたときの仕様整合・コメント整合・規約整合・推敲。体数の上限も実行時 effort との連動も無い / #655・#691）。

## 6. Phase 6 のレビューの構成は code-review の self-review に任せる

Phase 1.7 はレビューの構成を決めない。Phase 6 の self-review は `--focus` を付けずに呼び、構成は self-review が決める（組み込みを包む agent が必須で、仕様整合・コメント整合・規約整合・コメント推敲・Markdown 推敲は条件を満たしたときだけ。Markdown 推敲は `--embed` では起動しない / self-review の step-2.md 2.2）。

- **`--focus` を付けない理由**: self-review の `--focus` は組み込みのレビューには効かず、付けると `--focus` に含めなかった仕様整合・コメント整合・規約整合・コメント推敲が外れる（GitHub issue #691・#701）。旧構成でも、付けると反証が `scope` でスキップされ、auto-fix 対象の CRITICAL が反証を通らずに残った（GitHub issue #283）
- **feature-dev が持つ情報の渡し方**: BDD spec は `--spec=<path>` で渡す（self-review の plan が仕様ソースとして拾い、spec-compliance を起動する）。Issue ファイル・`.claude/session-context.md` は self-review 側が自分で読んで spec-compliance の起動条件に使う
- **`--focus` はどの呼び出しでも付けない**。G-V ループの再レビュー（Section 10）は `--since` / `--prior-findings` で範囲を delta に絞り、組み込みの target は delta のパスと前回の対象のファイルになる（self-review の step-1.md / GitHub issue #313）。`--focus` で絞っても組み込みの範囲は変わらず、`--focus` に含めなかった仕様整合・コメント整合・規約整合・コメント推敲が外れるだけになる

## 7. 出力フォーマット

Phase 1.7 の出力はエージェント構成テーブルとして表示する。

```
## Phase 1.7 トリアージ結果

### 特性
- スコープ: {small|medium|large}
- 種別: {bugfix|extension|new-feature|refactor|migration|cross-cutting}
- リスク因子: [auth, migration, ...]
- Issue context: [available|absent|partial]
- React/Next.js: [yes|no]

### エージェント構成

#### Phase 2 探索（explorer）
| # | focus | 対象 | 指示 |
|---|---|---|---|
| E1 | similar-features | src/auth/ | OAuth ハンドラの既存実装トレース |
| E2 | architecture-mapping | - | 認証フロー全体の抽象層マッピング |

#### Phase 4 設計（architect）
| # | focus | 指示 |
|---|---|---|
| A1 | minimal-changes | 既存 middleware を再利用する最小案 |
| A2 | clean-architecture | 新規 Provider 抽象を導入したクリーン案 |
```

## 8. フォールバック構成

Phase 1.7 が明確な判断を下せない場合のデフォルト構成（effort=high 想定）:

### small（単一モジュール、単純追加）

- explorer: 1 体（similar-features）
- architect: 1 体（minimal-changes）

### medium（複数ファイル、標準的な機能）

- explorer: 2 体（similar-features, architecture-mapping）
- architect: 2 体（minimal-changes, clean-architecture）

### large（cross-cutting / migration）

- explorer: 3 体（+ cross-cutting / history-context）
- architect: 2-3 体（+ pragmatic-balance or migration-strategy）

## 9. 最小保証とフェーズ上限

- **最小保証（全 effort 共通）**:
  - architect: ≥ 1 体
  - explorer: 0 体 OK（Issue context 完備時）
- **上限**: Section 5 の effort 別上限に従う

## 10. Generator-Verifier ループ予算（Phase 6 自動 fix）

v2.0.0 で Phase 6 のレビューは `code-review:self-review` skill に委譲されたため、トリガー判定は self-review の **severity × confidence 2 軸出力** に基づく。
Phase 5 (Implementation) に自動差し戻して修正を試行する点は変わらない。

### effort 別ループ予算

| effort | max_iterations | 動作 |
|---|---|---|
| `low` | **0** | 自動 fix を行わない。BLOCKER と `CRITICAL && confidence ≥ 90` はユーザに即提示し判断を仰ぎ、それ以外は Phase 6 Step 4 の 6. でまとめて直す（速度・透明性優先） |
| `medium` | 1 | 最大 1 回まで自動 fix 試行 |
| `high`（既定） | 2 | 最大 2 回まで自動 fix |
| `xhigh` | 3 | 最大 3 回まで自動 fix |
| `max` | 3 | 最大 3 回（深掘り優先） |

### Auto-fix トリガー（severity × confidence マッピング）

| self-review 出力 | feature-dev 扱い |
|---|---|
| `BLOCKER` (any confidence) | **auto-fix 対象**（最高優先度。security/data-loss class なので confidence を問わず即修正） |
| `CRITICAL && confidence ≥ 90` | **auto-fix 対象**（従来の高 confidence 閾値を維持して誤検知防止） |
| `CRITICAL && confidence < 90` | ループに入れず、Phase 6 Step 4 の 6. でまとめて直す |
| `MAJOR` / `MINOR` (any confidence) | ループに入れず、Phase 6 Step 4 の 6. でまとめて直す（GitHub issue #658） |

self-review 内部の confidence しきい値（BLOCKER は 60+、CRITICAL は 80+ で報告される）は v2.0.0 では尊重し、feature-dev 側で再フィルタしない。`CRITICAL && confidence ≥ 90` の閾値で外れるのは、仕様整合・規約整合・`[読み戻し]` の CRITICAL のうち 90 に届かないもの。組み込みの important は写し替えで CRITICAL / 90 になるので、self-review が Issue の典拠で外した・下げたものを除いて auto-fix 対象になる（GitHub issue #691）。ただし行番号の無いものは、どの回もループに入れず `deferred` に回す（GitHub issue #703）。

### Regression 検知と delta

ループの状態と判定は `scripts/gv-loop.py` が持つ（状態は作業ツリーごとの git dir。手順は `review-loop.md` Step 3）。fingerprint は `file:line:focus` のタプル。**前の回（どの回でも）の対象と同じ指摘がまた出た場合（行はその後の修正で動いた分を写して比べる）は「自動 fix 不能」と判定し、即座にループを break してユーザに提示**する（再帰的に同じ修正を試みても無駄なため）。

2 回目以降は、ループの起点から変えた行の近く（delta）にある対象だけでループを続ける。delta の外の対象と、行番号の無い対象（初回から）は `deferred` として Step 4 に回し、回をまたいで残す。直した指摘が行番号の無い形で出直しても regression では止めず、前の回に直した対象とファイル・観点が同じもの（直す前から同じ要旨で deferred に出ていた指摘は除く）を regression の候補として Step 4 で目立たせる（GitHub issue #708）。再レビューは直前の修正からの delta を主に見る（`--since=<直前の修正の前の tree>` / GitHub issue #313）が、delta の外の指摘も出うるので、delta で絞らないと修正と関係ない箇所の新しい指摘でループが延び、収束しない（GitHub issue #310）。

### ループ終了条件

以下のいずれかでループを終了し Step 4（Final consolidation）へ進む（`reason=`）:

1. auto-fix 対象（`BLOCKER` または `CRITICAL && conf ≥ 90`）が 0 件になった（`success`）
2. 残った対象がすべて delta の外（2 回目以降）か行番号の無い対象（`deferred`）
3. `current_iteration == max_iterations` に到達（`budget`）
4. Regression 検知（前の回の対象と同じ指摘が残存。`regression`）
5. メインスレッドが「修正不能」と判断した、または上限の回の確認で利用者が止めた（`manual`）
6. 組み込みのレビューが失敗した（FINDINGS_JSON の `missing_coverage` に `builtin-review`。`builtin-failed`。1〜4 より先に判定する / GitHub issue #691）

### Fix の責務分離

- **メインスレッドが直接修正**（Edit ツール）: reviewer が `file:line` + 修正サジェスチョンを明示している場合の標準パス
- **code-architect agent を起動して再設計**: メインスレッドが「修正には設計変更が必要」と判断した場合の逃げ道。設計変更後は Phase 5 で再実装、loop budget は **1 回分消費**

### Phase 5 Fix Mode

Phase 5 は通常モードと Fix Mode の 2 形態を持つ:

| モード | 起動元 | 動作 |
|---|---|---|
| 通常 | Phase 4 完了後 | architect の設計に従い feature を実装 |
| Fix Mode | Phase 6 G-V ループ / Phase 5.3 の赤から | `gv-loop.py review` が出した `target` の行（5.3 の赤から来た回はエラー出力が指す file:line）のみを対象に修正。**スコープ拡大禁止**、reviewer の指摘した範囲のみ（対象外の指摘は近くにあっても直さず Step 4 へ。範囲外の変更は次の `review` が数える） |

Fix Mode では:
- 元の architect 設計（Phase 4 で user が選んだ approach）は維持
- 修正は ピンポイント（reviewer が指摘した file:line ベース。5.3 の赤から来た回はエラー出力が指す file:line）
- G-V ループから来た回は、修正後 Phase 5.5 (Smoke Test) を skip（既に通過済みのため。Phase 5.3 の赤から来た回は 5.3 を再実行し、緑の行き先は phase-5.3.md の Step 3 に従う）— ただし `low` 以外の effort で修正が runtime-sensitive なら再実行を推奨

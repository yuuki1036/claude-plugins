---
name: cc-catch-up
description: >-
  Claude Code の最新アップデートをキャッチアップし、既存プラグインへの改善を提案・適用する。
  トリガー: 「キャッチアップ」「CC更新確認」「プラグイン改善」「新機能適用」「/catch-up」
  「Claude Codeの更新についていく」「プラグインをアップデート対応」「新機能を取り込む」
  「リリースノート確認」「CC最新バージョンの機能確認」
effort: high
allowed-tools:
  - WebSearch
  - WebFetch
  - Read
  - Write
  - Edit
  - Bash
  - AskUserQuestion
  - Agent
  - ToolSearch
---

# CC Catch-Up: Claude Code アップデート追従スキル

Claude Code の最新リリースからプラグイン開発に関連する新機能を抽出し、開発中の全プラグインに対する改善を提案・適用するワークフロー。

## 前提

- 作業ディレクトリがプラグインリポジトリ（marketplace 構成）であること
- `${CLAUDE_PROJECT_DIR:-$HOME}/.claude/harness-keeper/cc-catch-up-state.json` で前回キャッチアップ状態を追跡（以降 **state file** と呼ぶ）。プラグイン本体ディレクトリには置かない（marketplace 更新でキャッシュごと消えるのを防ぐため）。個人の実行状態なので git commit しない。Phase 0 が置く `.gitignore` で、作業 repo の追跡から外す

## ワークフロー

### 無人モード（`--unattended`）

引数に `--unattended` があれば、この節の手順で回す。予定タスクから 1 日 1 回呼ぶ想定で、利用者は応答しない。AskUserQuestion を出さず、改善を適用せず、本体の state file（`lastCatchUpVersion`）を進めない（2026-12-18 決定）。範囲の引数を一緒に渡されても使わず、使わなかったことをレポートに 1 行書く。

1. Phase 0 の 1 と同じく、`init-state-dir.sh` を回してから、旧パスにだけ state file があれば新パスへ `mv` する（移さないと `check` が初回と判定し、`lastCatchUpVersion` からの差分を無人のレポートに一度も出さない）。`init-state-dir.sh` が exit 1 なら、理由を 1 行出して終える（記録しない）。`tracked=` の行は、レポートに書く（利用者に聞かない）。レポートを書かずに終える回（下の 3 の unchanged・downgraded・exit 2、5 の CHANGELOG を取れなかった回と載っていない回）は、終わりの 1 行に `tracked=` の内容と、使わなかった範囲の引数を添える（書かないと、版が上がるまでどこにも残らない）
2. デスクトップアプリのツールを比べる。`python3 "${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/scripts/cc-version-watch.py" app-tools list --repo .` を回し、`tools=0` なら 3 へ進む。1 以上なら、`${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/references/feature-refs-checks.md` を Read し、「デスクトップアプリのツールを比べる」の手順を `--kind unattended` で回す。アプリの更新は CC の版と関係なく起きるので、版が同じ回も飛ばさない。`changed` なら、出力の `report_path` に変化を Write し（既にあれば Read してから書き足す）、`--record --report <report_path>` で記録して、レポートのパスを終わりの出力に添える。ここが exit 2 でも 3 へ進む
3. 版を比べる:
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/scripts/cc-version-watch.py" check
   ```
   - `status=unchanged` → 「CC <current> は報告済み」と 1 行出して終える（Phase 1 以降に進まない）
   - `status=downgraded` → 「CC <current> は基準 <baseline> より古い（版を戻した）」と 1 行出して終える（記録しない）
   - `status=first` → 比べる版が無い。全範囲を無人で回さず、`report_path` に「CC <current> を基準として記録した」と 1 行書き、下の 6 の `record --version <current>` だけを回して終える（CHANGELOG を取らない回なので、`covered_to` ではなく `current` で記録する）
   - exit 2 → stderr の理由を 1 行出して終える（記録しない）
   - `status=changed` → 4 へ
4. Phase 0 の 2〜6 を、次のとおりに読み替えて回す。範囲は `baseline` より後から `current` まで（`baseline` の版の項目は報告済みなので含めない。`lastCatchUpVersion` から、ではない）。モードは差分キャッチアップに決め、7 の AskUserQuestion は出さない。3 のモデルを取れなければ「未取得」と書く（利用者に聞かない）。5 で剪定を勧める条件に当たれば、レポートに 1 行書くだけにする
5. Phase 1〜5 を回す（Phase 3 のアプリのツールの比較は 2 で済んでいるので回さない）。Phase 1 で changelog を取れなければ、フルスキャンにも進まない。「取得できなかった」と出し、記録せずに終える（翌日の実行でやり直す）。取れても、Phase 3 の `feature-refs` の `covered_to` が `null` なら、「CC <current> は CHANGELOG にまだ載っていない」と 1 行出し、同じく記録せずに終える
6. Phase 5 のレポートを `report_path` に Write し（同じ日の回で既にあれば Read し、範囲が今回と同じなら上書きし、違えば消さずに末尾へ書き足す。範囲の違う回のレポートは、消すと二度と作られない）、同じ本文をセッションにも出す。「対象範囲」の終わりは `covered_to` にし、`current` より古ければ「<current> は CHANGELOG にまだ載っていない」と 1 行書く。そのうえで記録する:
   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/scripts/cc-version-watch.py" record --version <covered_to> --report <report_path>
   ```
   `covered_to` は、CHANGELOG を読み終えたとみなせる版。`current` で記録すると、後から載った `current` の項目を次の回が読まない。`feature-refs` が exit 2 の回は、取った CHANGELOG の見出しから、範囲の中で最も新しい版を読んで渡す。見出しが無ければ、「どの版まで載っているか分からない」と 1 行出し、記録せずに終える（翌日の実行でやり直す）
7. Phase 6・Phase P・Phase 7 には入らない。改善を当てるかは、人がレポートを読んで決める（`/catch-up` を手動で回せば、`lastCatchUpVersion` からの差分で提案が出る）

**完了基準**: どの回も、アプリのツールの比較を終えた（`tools=0`・`same`・`none-visible`・exit 2 のどれかか、`changed` を `reports/` に書いて記録した）。そのうえで、unchanged・downgraded・exit 2 の回は 1 行を出した。first の回は、`report_path` に基準の 1 行を書いて `record` が exit 0 で終わった。changed の回は、レポートを `report_path` に書いて `record` が exit 0 で終わったか、changelog を取れなかったこと（CHANGELOG にまだ載っていないこと、どの版まで載っているか分からないことを含む）を出して記録せずに終えた。

### Phase 0: スコープ決定

1. state file（`${CLAUDE_PROJECT_DIR:-$HOME}/.claude/harness-keeper/cc-catch-up-state.json`）を読み込む（存在しなければ初回）。読む前に、置き場所の dir を次のスクリプトで用意する。dir が無ければ作り、中身が `*` の 1 行の `.gitignore` が無ければ置く（dir を新しく作った回も、既にあった回も）。repo の `.gitignore` を書き換えずに、state file と `.gitignore` 自身を git の追跡から外せる。`$HOME/.claude` を git で同期している環境でも効く:
   ```bash
   bash "${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/scripts/init-state-dir.sh"
   ```
   `.gitignore` は既に commit した state file を追跡から外さない。出力に `tracked=<パス>` の行があれば、そのパスを `git rm --cached <パス>` で外すよう利用者に伝える（旧パスの行は、下の `mv` の後に残る旧パスの削除と合わせて commit してもらう）。`tracked=` の行が無ければ何も伝えない
   **state file が無くて旧パス（`.claude/claude-meta/cc-catch-up-state.json`）にあれば、新パスへ `mv` してから読む**（プラグイン名を claude-meta から改名した。移さないと前回の状態を失い、全範囲を初回として扱ってしまう）
2. 現在の Claude Code バージョンを取得: `claude --version` (Bash)
3. 現在のモデル ID を取得する。このセッションのシステムプロンプトに書かれたモデル ID を、小数点の後ろに当たる番号まで使う（例: `claude-opus-5-6`）。`[1m]` や日付の接尾辞は落とす。別名（`opus` など）しか分からなければ取れなかったとみなし、ユーザーに確認する
4. 前回のキャッチアップバージョンとの差分範囲を特定
5. **モデル世代変更の検知**: state file の `lastCatchUpModel` と現在のモデル ID を比較（接尾辞は落として比べる。`lastCatchUpModel` に小数点の後ろが無く、違いがそこだけなら、省略形かもしれないので「異なる」に数えない）
   - 異なる場合、または `lastPruningDate` から 90 日以上経過している場合は **剪定モードを推奨** として提示
6. **effort 適応の既定値**: 現在の effort = `${CLAUDE_EFFORT}`
   - `low` / `medium`: 既定モードを **差分キャッチアップ** にし、提案数を High 優先度のみに絞る
   - `high`: 既定モードを **差分キャッチアップ**、Medium まで含める
   - `xhigh` / `max`: 既定モードを **キャッチアップ + 剪定**、Low まで含めて深掘り
7. AskUserQuestion でモードを選択（上記既定値を Recommended として提示。無人モードでは出さない — 上の節）:
   - **差分キャッチアップ**: 前回バージョン以降の新機能のみ（Phase 1-7）
   - **フルスキャン**: 全機能カタログに対してプラグインを評価（Phase 1-7）
   - **剪定モード**: 不要になった制約の棚卸しのみ（Phase P → Phase 7）
   - **キャッチアップ + 剪定**: 両方実行（Phase 1-7 → Phase P）
   - **特定バージョン範囲**: ユーザー指定の範囲（Phase 1-7）

### Phase 1: Changelog 取得

1. 生の本文をファイルに取る。Phase 3 の `feature-refs` が、このファイルを読む。1 MB を超えるので全文は Read せず、範囲の見出しの間だけを読む:
   ```bash
   gh api -H 'Accept: application/vnd.github.raw' repos/anthropics/claude-code/contents/CHANGELOG.md > /tmp/cc-changelog.md
   ```
2. 1 が失敗したら（`gh` が無い・認証が無いなど）、WebSearch で `"Claude Code changelog"` を探し、WebFetch で changelog ページを取得する。範囲の項目を `## <版>` の見出しと `- <項目の原文>` の行で `/tmp/cc-changelog.md` に書き、レポートに「CHANGELOG の全文を取れなかったので、名前で頼る機能の節に漏れがありうる」と 1 行書く
3. Phase 0 で決定した範囲のエントリを抽出
4. 取得に失敗した場合: `references/plugin-features.md` のカタログをベースにフルスキャンへフォールバック

### Phase 2: プラグイン関連機能の抽出

取得した changelog エントリから、以下のカテゴリに分類して抽出:

| カテゴリ | 対象 |
|---------|------|
| **Hook** | 新イベント、ハンドラタイプ、条件フィールド |
| **Agent** | フロントマターフィールド、実行オプション |
| **Skill** | フロントマターフィールド、変数、ライフサイクル |
| **Command** | フロントマターフィールド、引数処理 |
| **Manifest** | plugin.json フィールド、userConfig、channels |
| **Variable** | 新しい `${...}` 変数、環境変数 |
| **MCP** | 統合機能、エリシテーション、サーバー設定 |
| **Runtime** | CLI フラグ、実行モード |

抽出基準: `references/plugin-features.md` のカテゴリ構造に照合し、既知の機能は差分のみ、未知の機能は新規としてマーク。新規の機能はレポートに出すだけで、カタログには書き足さない（カタログは harness-keeper の版上げで更新する。カタログの冒頭の注記を参照）。

### Phase 3: プラグインスキャン（決定的 pre-pass）

frontmatter / manifest / hooks の**生抽出は LLM ではなく決定的スクリプトで行う**（決定的 hook > LLM 判定。grep/jq で機械的に取れるものに Agent fan-out を使わない）:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/scripts/scan-frontmatter.sh" . > /tmp/cc-profiles.json
```

出力は全プラグインの **機能使用プロファイル** JSON 配列。各要素のフィールド:

- `plugin` — プラグイン名
- `manifest_keys` — `plugin.json` トップレベルキー（`userConfig` / `_requirements` / `channels` 等の使用有無）
- `hooks` — `{events: [...], handler_types: [...], has_condition: bool}`（不使用なら `null`）
- `skills` / `agents` / `commands` — `[{name|file, frontmatter_keys: [...]}]`（各 frontmatter のトップレベルキー）

あわせて、組み込みの `/code-review` を呼ぶスキルがあるかを調べる（Phase 5 の「組み込みの /code-review」の節に使う）:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/scripts/cc-version-watch.py" builtin-callers --repo .
```

md の説明文から引数が消えても拾えるように、`scripts/` の下の sh・py も見る（引数を組み立てるスクリプト）。exit 2（`callers=` の行が無い）なら、`callers=0` と読まない。Phase 5 の節に「呼び出し元を判定できなかった」と stderr の理由を 1 行書く（無人モードでは誰も気づけないので、節を黙って落とさない）。

続けて、プラグインが名前で頼っている Claude Code の機能を、CHANGELOG の項目と照らす（Phase 5 の「名前で頼る機能」の節に使う。フルスキャンの回は、比べる範囲が無いので回さない）:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/scripts/cc-version-watch.py" feature-refs --repo . \
  --changelog /tmp/cc-changelog.md --after <範囲の始まりの 1 つ前の版> --to <範囲の終わりの版>
```

`--after` の版の項目は含めない（差分キャッチアップなら `lastCatchUpVersion`、無人モードなら `baseline` を渡す）。2 つが同じ版なら、新しい項目が無いだけなので `items` が空で返る。exit 2 なら、節に「照らせなかった」と stderr の理由を 1 行書く。

手動の回は、フルスキャンも含めて、デスクトップアプリのツールもここで比べる。`${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/references/feature-refs-checks.md` の「デスクトップアプリのツールを比べる」の手順を `--kind interactive` で回し、`changed` なら、Phase 5 のレポートの「デスクトップアプリのツール」の節に書く。記録は、レポートを出した後に行う。

機能使用プロファイルを Phase 4 の Gap 分析にそのまま入力する。**Agent は判断・要約層に限定**する: frontmatter に現れない使用実態（hook 発火条件の意味、skill 本文での `${...}` 変数利用、agents の効果的な model 選択等）で文脈判断が要る場合**のみ**、該当プラグインに絞って Agent を起動する（結果を Phase 4 の入力にするので、届くまで Phase 4 へ進まない）。全プラグイン一律の 5 並列 fan-out は行わない（生抽出が pre-pass で済むため）。

> `feature-refs` は、Phase 1 が `/tmp/cc-changelog.md` を書き終えてから回す（前の回のファイルが残っていると、古い見出しで照らしてしまう）。ほかの抽出は Phase 1-2 と並列に進めてよい。

### Phase 4: Gap 分析

Phase 2 の新機能リストと Phase 3 のプラグインプロファイルを突合する。**この Phase は設計判断を含むため段階的に検討すること:**

1. まず Phase 2 × Phase 3 のマトリクスを構築（新機能 × プラグイン数）
2. `references/improvement-patterns.md` のデシジョンツリーを機械的に適用。ただし、作業 repo で前に見送った機能（state file の `skippedFeatures`、または作業 repo の ADR などに見送りの記録があるもの。プラグインを限った見送りはそのプラグインだけ）は、記録にある見直す条件が満たされたかだけを判定し、満たされていなければ対象外として見送りの理由を引く（同じ検討を繰り返さない）
3. 各改善提案について根拠を 1 文で書けるか確認（書けなければ判定を見直す）
4. 各プラグイン × 各新機能について **適用可能性** を判定:
   - **適用推奨** — 明確なメリットがある
   - **検討余地** — ユースケース次第
   - **対象外** — プラグインの機能スコープに合わない
5. 優先度を付与: **High** (安全性・UX 改善) > **Medium** (機能強化) > **Low** (最適化)

### Phase 5: Gap レポート出力

**改善を適用する前に、必ずレポートを出力する。**

出力フォーマット:

```markdown
## CC Catch-Up レポート
**対象範囲**: v{from} → v{to}
**新機能数**: {n} 件（プラグイン関連）
**改善提案数**: {m} 件

### 新機能サマリ
| # | 機能 | カテゴリ | 概要 |
|---|------|---------|------|

### Gap マトリクス
| 新機能 | plugin-a | plugin-b | ... | 適用方法 |
|--------|----------|----------|-----|---------|
| if条件フック | - | ✅ High | ... | PreToolUse簡素化 |

### 改善提案（優先度順）
#### 1. [High] {plugin-name}: {改善タイトル}
- **新機能**: {feature}
- **現状**: {current}
- **改善後**: {improved}
- **変更ファイル**: {files}

### 組み込みの /code-review
**呼び出し元**: {caller の行}
**モデルの世代**: {前のモデル → 今のモデル（変わった） | 今のモデル（変わっていない） | 比べられない（理由）}

| # | CHANGELOG の項目 | 版 | 確かめる点 |
|---|------------------|----|-----------|

### 名前で頼る機能

| # | CHANGELOG の項目 | 版 | 語 | プラグイン | 確かめる点 |
|---|------------------|----|----|-----------|-----------|

### デスクトップアプリのツール
{変化ごとの箇条書き}
```

「組み込みの /code-review」の節は、Phase 3 の `builtin-callers` が `callers=0` なら節ごと出さない（exit 2 の回は Phase 3 の 1 行だけを書く）。1 以上なら、書く前に `${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/references/builtin-code-review-checks.md` を Read し、その拾い方で対象の範囲の CHANGELOG の項目を拾い、確かめる点と並べる。該当する項目が無ければ、表の代わりに「該当なし」の 1 行を書く。「モデルの世代」の行は、項目の有無によらず同じファイルの比べ方で書く。変わった回は、その行の下に確かめる点の 5 番を箇条書きで書く（表の行にはしない。箇条書きと表の間には空行を入れる。空行が無いと表が崩れる）。

「名前で頼る機能」の節は、Phase 3 の `feature-refs` の `depends` が 0 で `premises` も空なら節ごと出さない（exit 2 の回は Phase 3 の 1 行だけを書く）。`feature-refs` を回さないフルスキャンの回も出さない。それ以外は、書く前に `${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/references/feature-refs-checks.md` を Read し、「CHANGELOG の項目と照らす」の手順で書く。`depends` が 0 で `premises` だけがある回は、前提に当たる項目が無ければ節を出さない。

「デスクトップアプリのツール」の節は、手動の回で `app-tools compare` が `changed` のときだけ出す（「名前で頼る機能」の節の有無によらない）。書き方は `feature-refs-checks.md` の「デスクトップアプリのツールを比べる」に従う。無人モードでは、変化を別のレポートに書くので、この節は出さない。

### Phase 6: 適用（ユーザー承認制）

1. AskUserQuestion で適用スコープを確認（無人モードではこの Phase に入らない）:
   - **全件適用**: 全提案を適用
   - **選択適用**: 番号指定で個別選択
   - **レポートのみ**: 適用せず終了
2. 選択された改善を適用（Edit/Write）
3. 各プラグインの `plugin.json` バージョンバンプ
4. `CHANGELOG.md` に変更を追記
5. `.claude-plugin/marketplace.json` を同期

### Phase P: 剪定モード（モデル世代ごとの制約棚卸し）

**トリガー**: Phase 0 で「剪定モード」または「キャッチアップ + 剪定」が選択された場合。

**参照**: `${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/references/pruning-heuristics.md`（剪定カテゴリ C-1〜C-5、判定フロー、レポート形式、対話フロー）

#### P.1: 剪定候補スキャン

各プラグインに対して並列 Agent で以下を走査（起動は常に非同期なので、全 agent の走査結果が届くまで P.2 へ進まない）:

1. `hooks/hooks.json` + `hooks/scripts/*` — C-2（ハーネス重複）候補
2. `skills/*/SKILL.md` — C-1（モデル挙動ガード）、C-4（旧 effort 設定）、C-5（過剰手順）候補
3. `agents/*.md` — C-1、C-4（retired model ID）候補
4. `rules/*.md` / `CLAUDE.md` — C-1、C-3（組み込み置換可能）、C-5 候補
5. state file の `prunedConstraints` — **復活候補**（剪定済み制約を現世代の C-1 表で再判定し、方向反転を検出。`pruning-heuristics.md` の「復活判定」参照。剪定済み制約はファイルに存在しないため 1〜4 の走査ではヒットしない）

**除外**: state file の `preservedConstraints` にマークされた項目はスキップ

#### P.2: カテゴリ分類と優先度付与

各候補を C-1〜C-5 に分類し、`pruning-heuristics.md` の判定フローを適用:

1. 決定的検証として残す価値があるか？ → あれば保持 or hook 化
2. 新モデルで自然に守られるか？ → はい なら剪定候補
3. モデル非依存のドメインルールか？ → はい なら保持

優先度:
- **High**: C-2（ハーネス重複、機械的に安全）、C-4（retired ID 等の明確な dead code）
- **Medium**: C-1（挙動ガード、効果測定しづらい）、C-3（組み込み置換）
- **Low**: C-5（ワークフロー簡素化、影響範囲大）

#### P.3: 剪定レポート出力

`pruning-heuristics.md` の「レポート形式」に従って出力。必ず適用前にユーザーへ提示する。

#### P.4: 対話的レビュー（AskUserQuestion）

候補ごとに以下 4 択で確認（`pruning-heuristics.md` の「対話フロー」準拠）:

- **削除する**（推奨・該当行/ファイルを削除）
- **hook 化する**（決定的検証に格上げ → 新規 hook は、違反を if / grep / diff で判定できるかを確かめてから別の作業で作る）
- **保留**（今回は触らない。次回も候補化）
- **保持する**（永続的に剪定対象外としてマーク → `preservedConstraints` 追加）

復活候補（P.1 の 5 で検出した方向反転項目）には「復活する / 保留 / 破棄」の 3 択を提示する（`pruning-heuristics.md` の「対話フロー」準拠。復活時は該当行を戻し `prunedConstraints` から削除する）。

候補が 10 件超の場合、High のみ個別確認、Medium/Low は「全件まとめて削除 / 全件保留」の 2 択に集約。

#### P.5: 適用と記録

1. 「削除」選択分を Edit で適用
2. 影響プラグインの `plugin.json` バージョンバンプ（PATCH 相当）
3. 各 `CHANGELOG.md` に `### Removed` セクションで記録
4. `.claude-plugin/marketplace.json` 同期
5. state file の `prunedConstraints` / `preservedConstraints` に追記
6. 剪定後は `claude plugin validate <プラグインのディレクトリ>`（repo に品質チェックの command があればそれも）と eval-runner 実行を案内

### Phase 7: 状態更新

キャッチアップ完了後、state file（`${CLAUDE_PROJECT_DIR:-$HOME}/.claude/harness-keeper/cc-catch-up-state.json`）を更新:

```json
{
  "lastCatchUpVersion": "2.1.86",
  "lastCatchUpModel": "claude-opus-5-6",
  "lastCatchUpDate": "2026-03-29",
  "lastPruningDate": "2026-03-29",
  "appliedFeatures": ["if-conditional-hooks", "effort-frontmatter", ...],
  "skippedFeatures": ["lsp-server", ...],
  "prunedConstraints": [
    {"id": "dev-workflow/rules/no-grep-bash", "category": "C-1", "reason": "...", "at": "2026-03-29"}
  ],
  "preservedConstraints": [
    {"id": "issue-workflow/SKILL.md/scope-size-warning", "reason": "...", "at": "2026-03-29"}
  ]
}
```

`lastCatchUpVersion` には、今の版ではなく `feature-refs` の `covered_to` を書く（CHANGELOG にまだ載っていない版を書くと、後から載った項目を、手動の回も無人の回も読まない）。`feature-refs` を回さなかった回と exit 2 の回は、CHANGELOG の見出しのうち今の版以下で最も新しい版を書く。次の回は値を変えない: 版を決められない回、記録済みの版より古くなる回、範囲が記録済みの版より先から始まり、間に読んでいない版が残る回、剪定だけの回。これらの回でも、記録がまだ無ければ、今の版を基準として書く（必須の欄なので空にできない。無人モードの初回と同じ扱い）。

見送った機能は `skippedFeatures` に ID を入れる。理由と見直す条件は、作業 repo の設計判断の記録（ADR など）に残す（state file は commit しないのでマシン間で共有されず、ID だけでは条件を残せない。プラグイン同梱の `references/` には書かない — 他の repo の提案まで抑えてしまう）。

**書き込み後は必ず決定的バリデータで schema 準拠を確認する**（structure drift を機械的に弾く）。バリデータは state file パスを引数で受け取れる（引数省略時は `${CLAUDE_PROJECT_DIR:-$HOME}/.claude/harness-keeper/cc-catch-up-state.json` を既定で解決）:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/scripts/validate-state.py" \
  "${CLAUDE_PROJECT_DIR:-$HOME}/.claude/harness-keeper/cc-catch-up-state.json"
```

exit 1（schema 違反）の場合は state file を修正してから完了とする。スキーマ自体（フィールド追加等）を変える場合は `${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/references/state-schema.json` を先に更新し、バリデータが追従することを確認する。

## Reference Files

- **`${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/references/plugin-features.md`** — CC のプラグイン関連機能カタログ（カテゴリ別・バージョン付き）。フルスキャン時のベースライン、および changelog 解析時の分類基準として使用
- **`${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/references/improvement-patterns.md`** — 機能→改善のデシジョンツリーと before/after パターン集。Gap 分析（Phase 4）の判定ロジックとして使用
- **`${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/references/pruning-heuristics.md`** — モデル世代ごとの制約棚卸し基準（C-1〜C-5 カテゴリ、判定フロー、レポート/対話仕様）。Phase P（剪定モード）で使用
- **`${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/references/state-schema.json`** — state file の JSON Schema（draft-07）。run 間差分照合に使う状態構造の single source。Phase 7 の書き込み後に `scripts/validate-state.py` が照合。schema はプラグイン同梱（state file 本体はプロジェクト/ユーザー配下）
- **`${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/scripts/validate-state.py`** — state file を state-schema.json に照合する決定的バリデータ（標準ライブラリのみ）。Phase 7 末尾で実行。引数省略時は `${CLAUDE_PROJECT_DIR:-$HOME}/.claude/harness-keeper/cc-catch-up-state.json` を既定で解決
- **`${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/scripts/init-state-dir.sh`** — state file の dir を用意し、中身が `*` の `.gitignore` を置く。新旧どちらかのパスの state file が既に追跡されていれば `tracked=` で報告する。Phase 0 の 1 で実行。引数省略時は `${CLAUDE_PROJECT_DIR:-$HOME}` を root にする
- **`${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/scripts/cc-version-watch.py`** — 無人モードの決定的な部分。`check`（今の版を、無人で最後にレポートした版 `cc-catch-up-unattended.json` と `lastCatchUpVersion` の新しい方と比べる）/ `record`（レポートを書いた回だけ無人の記録を書く。記録済みより古い版では記録を戻さない。本体の state file は触らない）/ `builtin-callers`（組み込みの `/code-review` に固有のフラグを書いた、スキル・コマンド・agent・references の md か、引数を組み立てるスクリプトを探す）/ `feature-refs`（CHANGELOG の項目が触れる機能の名前を、プラグインの記述から探す。版を前提にした文も出す）/ `app-tools`（デスクトップアプリのツールの必須の引数と引数の一覧を、`cc-catch-up-app-tools.json` の前回の記録と比べる）。出力と exit code はスクリプト冒頭の docstring が正本
- **`${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/references/builtin-code-review-checks.md`** — Phase 5 の「組み込みの /code-review」の節の、CHANGELOG の項目の拾い方・モデルの世代の比べ方・確かめる点。`builtin-callers` が 1 以上のときだけ読む
- **`${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/references/feature-refs-checks.md`** — Phase 5 の「名前で頼る機能」の節の書き方と、デスクトップアプリのツールの比べ方。`feature-refs` の `depends` が 1 以上か `premises` がある回と、`app-tools list` が 1 以上の回に読む
- **`${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/scripts/scan-frontmatter.sh`** — 全プラグインの manifest/hooks/skills/agents/commands の使用フィールドを grep/jq で機械抽出する Phase 3 の決定的 pre-pass（jq 依存）

## 注意事項

- Changelog 取得に失敗した場合は `plugin-features.md` ベースのフルスキャンにフォールバック
- 改善適用時は既存の pre-commit hook（バージョンバンプ・CHANGELOG 必須）に従う
- `marketplace.json` の同期を忘れないこと
- 適用後は `claude plugin validate <プラグインのディレクトリ>`（repo に品質チェックの command があればそれも）での検証を推奨

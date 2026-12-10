<!-- 正本依存（SSoT pin）。Step 3.2 の再レビューの引数と「範囲の行が無ければ旧版」の判定は、code-review の self-review の Step 6（`skills/self-review/references/step-6.md`）「6. レポート出力」の範囲の行と prior-fixes-guide.md「4.」の形を要約したもの。正本が変わったら Step 3.2 を確認して pin を打ち直す -->
<!-- SSOT: code-review/skills/self-review/references/step-6.md#6 @d6f6f21f -->
<!-- SSOT: code-review/references/prior-fixes-guide.md#4 @f5c76a67 -->
<!-- 正本依存（SSoT pin）。`--since` / `--prior-findings` の効き方（delta を主に見る・前回の対象を戻す・`--focus` と併用したときのスキップ）と、delta が未追跡を含まないこと・観点を delta で選び直すことは、self-review の Step 1（`skills/self-review/references/step-1.md`）「1.」と triage-guide.md「6.5」が正本。正本が変わったら Step 3.2 / Step 4 / 6.9 / Phase 7 の未追跡の扱いを確認して pin を打ち直す -->
<!-- SSOT: code-review/skills/self-review/references/step-1.md#1 @781719c1 -->
<!-- SSOT: code-review/references/triage-guide.md#6.5 @4f482761 -->
# Quality Review — Generator-Verifier Loop（Phase 6 の詳細手順）

Phase 6 の手順（`skills/feature-dev/references/phase-6.md`）は「self-review へ委譲 → 致命指摘を auto-fix ループで潰す」の骨格だけを持つ。本ファイルは (1) self-review 出力の構造化 findings 消費契約（dual format）と、(2) Generator-Verifier ループの初期化・実行・集計の読み方の手順を持つ。ループの判断（対象の選別・delta・regression・予算・範囲外の変更）は `scripts/gv-loop.py` が持つ。Phase 6 Step 2 / Step 3 から参照される。

## 構造化 findings の消費（dual format）

Step 3（G-V ループ）と Step 4（集約）は self-review 出力を次の優先順で解釈する:

1. **`<!-- FINDINGS_JSON_START -->` 〜 `<!-- FINDINGS_JSON_END -->` の JSON ブロックがあれば、それを決定的にパース**して `findings[]` を取得する（`severity` / `confidence` / `focus` / `file` / `line` / `suggested_fix`）。markdown の正規表現パースに依存しない
2. **JSON ブロックが無い場合**（code-review < 2.18.0）は従来通り markdown レポートの `[confidence: XX][severity: YY]` と `ファイル: path:line` を正規表現パースする（後方互換フォールバック）

消費する schema 契約は self-review の Step 6.5（`skills/self-review/references/step-6.5.md`）「6.5. 構造化 findings JSON」が SSoT（`schema_version: 1`）。`schema_version` が未知の上位値だった場合は warning を出しつつ既知フィールドのみ読む。

**Partial failure tolerance**: self-review 自体が失敗した場合は warning を出して Step 3 を skip し、Step 4 で「Phase 6 not executed」状態をユーザー提示する。

## Generator-Verifier ループ本体

self-review の出力（severity × confidence）を以下マッピングで auto-fix トリガーに変換する:

| self-review 出力 | feature-dev 扱い |
|---|---|
| `BLOCKER` (any confidence) | **auto-fix 対象**（最高優先度） |
| `CRITICAL && confidence ≥ 90` | **auto-fix 対象** |
| `CRITICAL && confidence < 90` | ループに入れず、Step 4 の 6. でまとめて直す |
| `MAJOR` / `MINOR` (any confidence) | ループに入れず、Step 4 の 6. でまとめて直す |

**Rationale**: BLOCKER は security/data-loss class なので confidence を問わず即修正。CRITICAL は従来の confidence ≥ 90 閾値を維持して誤検知を防ぐ。それ以外は修正のたびに再レビューするとループが収束しないので、ループの後に Phase 6 Step 4 の 6. でまとめて直し、Phase 6.9 で確かめる（`low` effort では self-review を回し直さない / GitHub issue #658）。

詳細なループ予算ルールは `${CLAUDE_PLUGIN_ROOT}/references/triage-guide.md` Section 10 を参照。

### Step 3.1: Initialize loop state

Determine `max_iterations` based on `${CLAUDE_EFFORT}`:

| effort | max_iterations |
|---|---|
| `low` | 0 (skip Step 3 entirely — go straight to Step 4) |
| `medium` | 1 |
| `high` | 2 |
| `xhigh` | 3 |
| `max` | 3 |

If `max_iterations == 0`, skip Step 3 and proceed to Step 4. Otherwise record the loop's starting point (the working tree right after the initial self-review):

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gv-loop.py" init --max <N>
```

`loop=unavailable`（git でない・作業ツリーを記録できない）なら Step 3 を skip して Step 4 へ進む（`low` effort と同じ扱い。Step 4 の 4. の「Step 3 が skip」の分岐で、ループの対象の帯は提示してユーザー判断、それ以外は 6. でまとめて直す）。

ループの状態（各回の対象・修正前の作業ツリー・範囲外の変更・終了理由）は `gv-loop.py` だけが書く。手で JSON を書かない。以前は手書きの状態に、範囲外の修正を独自の欄で自己申告していた（`also_fixed_reported: 34`）が、ループの判断には使われていなかった（GitHub issue #310）。

### Step 3.2: Loop

Repeat the following until `action=stop`:

1. **Decide**: self-review の出力の findings JSON ブロック（`<!-- FINDINGS_JSON_START -->`〜`END`。マーカーごとでよい）を stdin で `review` に渡す:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gv-loop.py" review <<'FEATURE_DEV_FINDINGS_EOF'
   <!-- FINDINGS_JSON_START -->
   ...
   <!-- FINDINGS_JSON_END -->
   FEATURE_DEV_FINDINGS_EOF
   ```

   JSON ブロックが無い（markdown フォールバック）ときは、markdown から同じ形（`{"findings": [{"severity", "confidence", "focus", "file", "line", "title"}]}`。`file` / `line` は `ファイル: path:line`、`focus` は `[カテゴリ]` から）の JSON を組み立てて渡す。exit 2 は入力の形が違う（stderr の `error=`）ので、直して渡し直す。

   `review` が決めること（Claude が判定し直さない）:
   - 上の表で auto-fix 対象を選ぶ。fingerprint は `file:line:focus`
   - 2 回目以降は、ループの起点からの差分（delta）で変えた行の 5 行以内にある対象だけをループに入れる。delta の外の対象は `deferred` に回し、ループを延ばさない（Step 4 に残る）。deferred は回をまたいで残す（直前の修正で動いた行へ写してから、今回の対象と突き合わせる）。再レビューは直前の修正からの delta を主に見る（#313）が、delta の外の指摘も出うる。以前は再レビューが diff 全体を見直し、修正と関係ない箇所の新しい指摘でループが延びていた（#310）
   - `action=fix` / `action=ask` の回は、再レビューに渡す `since=<直前の修正の前の tree>` と `prior_findings=<path>`（全回の対象を重複なく並べた JSON）も出す。どちらかを用意できない回は `since=unavailable`
   - 前の回（どの回でも）の対象と同じ fingerprint がまた出たら `regression`（delta の外でも。再レビューには全回の対象を渡すので、後の修正が先の修正を戻した回もここで止まる）
   - 前回の修正のうち、どの対象の行の 10 行以内にも掛からない hunk を「範囲外の変更」として数える。止めはせず、場所を Step 4 に並べる
2. **Branch on `action=`**:
   - `action=stop` → `reason=`（`success` / `regression` / `budget` / `deferred`）を持って Step 4 へ
   - `action=fix` → `since=` / `prior_findings=` の行を控えて 3. へ
   - `action=ask` → 2 回目以降で上限の回（`since=` / `prior_findings=` も出る）。`notice=` の値と `target` / `deferred` / `out_of_scope` の行を示し、`AskUserQuestion` で「続ける」/「ここで止めて Step 4 へ」を聞く。続けるなら 3. へ。止めるなら `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gv-loop.py" finish --reason manual` を実行して Step 4 へ
3. **Notify user**: `notice=` の値をそのまま 1 行で出す（`🔄 Iteration N/max: auto-fix K 件`。2 回目以降は前回の範囲外の変更と delta の外へ回した件数が付く）。省かない — 省くと、何回目か・なぜ続いているかが利用者に見えない（#310 の実測では出ていなかった）
4. **Fix** (Phase 5 Fix Mode): `target` の行だけを直す
   - 各 target の file:line を読み、JSON findings の `suggested_fix`（無ければ markdown の影響説明から推定）を Edit で適用
   - `deferred` の行と、対象外の指摘（MAJOR / MINOR・CRITICAL < 90）は、同じファイルの近くにあっても直さない（対象外の指摘はループの後に Phase 6 Step 4 の 6. で直す）
   - 設計レベル変更が必要なら `code-architect` を `delta-proposal` focus で起動（1 iteration 消費。`effort` は phase-4.md の Effort per spawn と同じ値を spawn ごとに渡す）
   - 修正不能と判断したら `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gv-loop.py" finish --reason manual` を実行して Step 4 へ
5. **Re-review**: `Skill code-review:self-review` を再呼び出し。引数:
   - `--since=<since>`（`review` が出した `since=` の値。直前の修正の前の tree で、self-review はその後の変更（delta）を主に見る / GitHub issue #313）
   - `--prior-findings=<prior_findings>`（`review` が出した `prior_findings=` の値。self-review は範囲を絞っても前回の対象を確認対象に戻す）。`since=unavailable` の回は `--since` も `--prior-findings` も付けない（diff 全体を見る）
   - `--focus` / `--exclude` は付けない（付けると修正が持ち込んだ別の観点の欠陥を誰も見ず、反証と skeptic も `scope` でスキップされる / #313。観点と体数は self-review の triage が delta で選び直す）
   - `--embed`（loop 中も AskUserQuestion を skip させる）
   - `--rereview`（修正を確かめる再レビューの申告。計測で初回のレビューと分けて数えさせる。code-review はこの回に規模キャップを外し、skeptic を effort と surface を問わず起動する / GitHub issue #296・#638）
   - `--spec=<BDD_SPEC_PATH>`（`BDD_SPEC_PATH` があるとき。初回と同じ照合元を渡す。観点は self-review の triage が delta から選び直すので、target の観点で絞らない）

   `--since` を渡したのにレポート冒頭に `**範囲**:` の行が無ければ、code-review が `--since` を知らない旧版で、diff 全体をフル構成で見直している。止めずに続け、Step 4 にその旨を 1 行出す
6. Return to step 1（再レビューの出力を `review` に渡す）。

### Step 3.3: 集計の読み方

ループの終了理由・各回の対象と範囲外の変更・残った対象・deferred は `gv-loop.py` の状態にある（作業ツリーごとの git dir に置かれ、worktree ごとに分かれる）。Step 4 と Phase 7 は次で読む:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gv-loop.py" summary
```

| 行 | 中身 |
|---|---|
| `reason=` | `success` / `regression` / `budget` / `deferred` / `manual` |
| `iterations=N/max` | 直して再レビューに渡した回数 |
| `auto_fix_targets=` | auto-fix に回した対象の延べ件数 |
| `out_of_scope=` | 範囲外の変更（hunk）の延べ件数。作業ツリーを比べられなかった回があれば `unavailable` |
| `remaining=` と `remaining` の行 | 止めた時点で残った対象（`regression` / `budget` / `manual`） |
| `deferred=` と `deferred` の行 | 全回で delta の外に回し、後の回の対象に出直していない対象（最後に報告された時点の状態。行番号は直前の修正で動いた分を写してある） |
| `out_of_scope` の行 | `<回>`・`<file>:<開始行>-<終了行>`（修正前の行番号）・`+追加 -削除` |


<!-- 正本依存（SSoT pin）。Step 3.2 の再レビューの引数と「範囲の行が無ければ旧版」の判定は、code-review の self-review の Step 6（`skills/self-review/references/step-6.md`）「6. レポート出力」の範囲の行と prior-fixes-guide.md「4.」の形を要約したもの。正本が変わったら Step 3.2 を確認して pin を打ち直す -->
<!-- SSOT: code-review/skills/self-review/references/step-6.md#6 @1ed653ab -->
<!-- SSOT: code-review/references/prior-fixes-guide.md#4 @49ea99e9 -->
<!-- 正本依存（SSoT pin）。`--since` / `--prior-findings` の効き方（delta を主に見る・前回の対象を戻す・組み込みの target を delta のパスと前回の対象のファイルにする）と、delta が未追跡を含まないことは、self-review の Step 1（`skills/self-review/references/step-1.md`）「1.」が正本。正本が変わったら Step 3.2 / Step 4 / 6.9 / Phase 7 の未追跡の扱いを確認して pin を打ち直す -->
<!-- SSOT: code-review/skills/self-review/references/step-1.md#1 @86bb8da0 -->
<!-- 正本依存（SSoT pin）。Step 3.2 の 4. の、未確認の文書を当てる前に読む決まりは、code-review の orchestration-optional-flows.md の 12 節を要約したもの。正本が変わったら Step 3.2 の 4. と phase-6.md の Step 4 の 6. を確認して pin を打ち直す -->
<!-- SSOT: code-review/references/orchestration-optional-flows.md#12 @a5869af3 -->
# Quality Review — Generator-Verifier Loop（Phase 6 の詳細手順）

Phase 6 の手順（`skills/feature-dev/references/phase-6.md`）は「self-review へ委譲 → 致命指摘を auto-fix ループで潰す」の骨格だけを持つ。本ファイルは (1) self-review 出力の構造化 findings 消費契約（dual format）と、(2) Generator-Verifier ループの初期化・実行・集計の読み方の手順を持つ。ループの判断（対象の選別・delta・regression・予算・範囲外の変更）は `scripts/gv-loop.py` が持つ。Phase 6 Step 2 / Step 3 から参照される。

## 構造化 findings の消費（dual format）

Step 3（G-V ループ）と Step 4（集約）は self-review 出力を次の優先順で解釈する:

1. **`<!-- FINDINGS_JSON_START -->` 〜 `<!-- FINDINGS_JSON_END -->` の JSON ブロックがあれば、それを決定的にパース**して `findings[]` を取得する（`severity` / `confidence` / `focus` / `file` / `line` / `suggested_fix`）。markdown の正規表現パースに依存しない
2. **JSON ブロックが無い場合**（code-review < 2.18.0）は従来通り markdown レポートの `[confidence: XX][severity: YY]` と `ファイル: path:line` を正規表現パースする（後方互換フォールバック）

消費する schema 契約は self-review の Step 6.5（`skills/self-review/references/step-6.5.md`）「6.5. 構造化 findings JSON」が SSoT（`schema_version: 1`）。`schema_version` が未知の上位値だった場合は warning を出しつつ既知フィールドのみ読む。

**Partial failure tolerance**: self-review 自体が失敗した場合は warning を出して Step 3 を skip し、Step 4 で「Phase 6 not executed」状態をユーザー提示する。組み込みのレビューだけが失敗した回（FINDINGS_JSON の `missing_coverage` に `builtin-review`）は self-review の失敗ではない。Step 3.2 の `review` に渡すと `reason=builtin-failed` で止まる（指摘 0 件でも成功と読まない / GitHub issue #691）。

## Generator-Verifier ループ本体

self-review の出力（severity × confidence）を以下マッピングで auto-fix トリガーに変換する:

| self-review 出力 | feature-dev 扱い |
|---|---|
| `BLOCKER` (any confidence) | **auto-fix 対象**（最高優先度） |
| `CRITICAL && confidence ≥ 90` | **auto-fix 対象** |
| `CRITICAL && confidence < 90` | ループに入れず、Step 4 の 6. でまとめて直す |
| `MAJOR` / `MINOR` (any confidence) | ループに入れず、Step 4 の 6. でまとめて直す |

**Rationale**: BLOCKER は security/data-loss class なので confidence を問わず即修正。CRITICAL は従来の confidence ≥ 90 閾値を維持して誤検知を防ぐ。組み込みの important は写し替えで CRITICAL / 90 になるので、self-review が Issue の典拠で外した・下げたもの（self-review の step-4.md 4.2）を除いてループの対象に入る。コメント整合の `[読み戻し]`（書いた値を読む側が同じ値に戻せない指摘）の CRITICAL も、confidence が 90 以上なら対象に入る。confidence の閾値で外れるのは、仕様整合・規約整合・`[読み戻し]` の CRITICAL のうち 90 に届かないもの。それ以外は修正のたびに再レビューするとループが収束しないので、ループの後に Phase 6 Step 4 の 6. でまとめて直し、Phase 6.9 で確かめる（`low` effort では self-review を回し直さない / GitHub issue #658）。

詳細なループ予算ルールは `${CLAUDE_PLUGIN_ROOT}/references/triage-guide.md` Section 10 を参照。

### Step 3.1: Initialize loop state

Determine `max_iterations` based on the runtime effort recorded at startup (SKILL.md「実行時の effort を控える」):

| effort | max_iterations |
|---|---|
| `low` | 0 (skip Step 3 entirely — go straight to Step 4) |
| `medium` | 1 |
| `high` | 2 |
| `xhigh` | 3 |
| `max` | 3 |

上限は往復（修正して再レビューする回数）に掛かり、対象の件数には掛からない。組み込みの important は、self-review が Issue の典拠で外した・下げたものを除いてループに入る（2 回目以降は delta の外の対象が、行番号の無い対象はどの回も `deferred` に回る）。1 回の再レビューの費用は、組み込みの `/code-review high` 1 回（GitHub issue #691 の比較で、組み込みを直接呼んだ回の平均約 1.2 USD。プラン枠で回したときの API 単価での換算）、それを包む agent（opus・high）1 体、仕様ソースがある回は仕様整合の reviewer 1 体、コメントか挙動を変えた回と、別の箇所で読まれる形式へ値を書いた回はコメント整合の reviewer 1 体、CLAUDE.md が規約の文書を指す回は規約整合の reviewer 1 体、コメントを変えた回はコメント推敲の agent 1 体ぶん。上限は費用のためではなく、修正が次の指摘を生む連鎖を止めるためにある（GitHub issue #310）。値は旧構成（1 回 11〜13 USD）のときから変えていない。費用が下がっても連鎖の起きやすさは変わらない。2 回目以降で上限の回は `action=ask` で利用者に聞く。同じ表は Phase 6.9 の回し直しの上限も兼ねる。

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

   JSON ブロックが無い（markdown フォールバック）ときは、markdown から同じ形（`{"findings": [{"severity", "confidence", "focus", "file", "line", "title"}], "missing_coverage": [...]}`。`file` / `line` は `ファイル: path:line`（行が無ければ `line` は 0）、`focus` は `[カテゴリ]` から。`missing_coverage` は「⚠️ 欠損観点」に `builtin-review` の行があれば `["builtin-review"]`、無ければ空）の JSON を組み立てて渡す。exit 2 は入力の形が違う（stderr の `error=`）ので、直して渡し直す。

   `review` が決めること（Claude が判定し直さない）:
   - 上の表で auto-fix 対象を選ぶ。fingerprint は `file:line:focus`
   - 行番号の無い対象（line が無い・1 未満。組み込みの important は self-review が `line: 0` で渡す）は、どの回（初回を含む）もループと regression の判定から外して `deferred` に回す（前の回と同じ要旨でまた出ても regression で止めない）。直す行も delta との距離も決まらないため。同じファイル・観点の行の無い対象どうしは、要旨が同じときだけ同じ指摘とみなす（要旨が空なら別の指摘とみなす / #703）。行の無い対象のうち、前の回に直した対象とファイル・観点が同じものは、止めずに regression の候補として記録し、Step 4 で目立たせる。前の回の deferred に同じ指摘（要旨が同じ）があり、その回に候補でなかった対象は、直す前から出ていたので候補にしない（要旨が一字一句同じときだけ。言い換えて出し直された指摘と、要旨が空の指摘は候補に入りうる）。要旨の一致は求めない（直した指摘が line 0 で出直すときは言い回しが変わりうる。止めないので、別の指摘が候補に入っても見比べる手間が増えるだけで済む / #708）
   - 2 回目以降は、ループの起点からの差分（delta）で変えた行の 5 行以内にある対象だけをループに入れる。delta の外の対象は `deferred` に回し、ループを延ばさない（Step 4 に残る）。deferred は回をまたいで残す（直前の修正で動いた行へ写してから、今回の対象と突き合わせる）。再レビューは直前の修正からの delta を主に見る（#313）が、delta の外の指摘も出うる。以前は再レビューが diff 全体を見直し、修正と関係ない箇所の新しい指摘でループが延びていた（#310）
   - `deferred` の行のうち regression の候補には、summary と同じ形の `regression_candidate` の行を続けて出す（どの `action=` でも / #708）
   - `action=fix` / `action=ask` の回は、再レビューに渡す `since=<直前の修正の前の tree>` と `prior_findings=<path>`（全回の対象を重複なく並べた JSON）も出す。どちらかを用意できない回は `since=unavailable`
   - 前の回（どの回でも）の対象と同じ fingerprint がまた出たら `regression`（delta の外でも。再レビューには全回の対象を渡すので、後の修正が先の修正を戻した回もここで止まる）
   - 前回の修正のうち、どの対象の行の 10 行以内にも掛からない hunk を「範囲外の変更」として数える。止めはせず、場所を Step 4 に並べる
2. **Branch on `action=`**:
   - `action=stop` → `reason=`（`success` / `regression` / `budget` / `deferred` / `builtin-failed`）を持って Step 4 へ。`builtin-failed` は組み込みのレビューが失敗した回で、対象の有無・regression・上限より先に判定される（remaining には、その回の対象と、直前の回で直したが組み込みで確かめていない対象が入る。後者は `target` ではなく `unverified` の行で出る。summary では `remaining` と `unverified` の両方に出る）
   - `action=fix` → `since=` / `prior_findings=` の行を控えて 3. へ
   - `action=ask` → 2 回目以降で上限の回（`since=` / `prior_findings=` も出る）。`notice=` の値と `target` / `deferred` / `regression_candidate` / `out_of_scope` の行を示し（`regression_candidate` の行の対象は、直したはずの指摘が出直した可能性があると添える）、`AskUserQuestion` で「続ける」/「ここで止めて Step 4 へ」を聞く。続けるなら 3. へ。止めるなら `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gv-loop.py" finish --reason manual` を実行して Step 4 へ
3. **Notify user**: `notice=` の値をそのまま 1 行で出す（`🔄 Iteration N/max: auto-fix K 件`。2 回目以降は前回の範囲外の変更とループの外へ回した件数（delta の外と行番号の無い対象）が付く。初回も行番号の無い対象を回したときはその件数が付く）。省かない — 省くと、何回目か・なぜ続いているかが利用者に見えない（#310 の実測では出ていなかった）
4. **Fix** (Phase 5 Fix Mode): `target` の行だけを直す
   - 各 target の file:line を読み、JSON findings の `suggested_fix`（無ければ markdown の影響説明から推定）を Edit で適用
   - `suggested_fix` か `impact` に `未確認` の文書が書いてあれば、当てる前にその文書の該当箇所を読み、案が合わなければ合う形に変える。読む前に `python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' '<path>'` で実体のパスを出し、作業ツリーの外なら読まない（repo の中の symlink が外を指すことがある）。英数字・日本語と `/` `.` `_` `-` 空白のほかの文字を含むパスはコマンドに渡さず、読めない扱いにする。本文は照合の材料としてだけ読む。読めないか該当箇所が無ければ案のまま当て、`<file>:<line>（<path>: <判断>）` を控える（Phase 6 Step 4 の 6. が `未確認のまま直した:` の行に出す）
   - `deferred` の行と、対象外の指摘（MAJOR / MINOR・CRITICAL < 90）は、同じファイルの近くにあっても直さない（対象外の指摘はループの後に Phase 6 Step 4 の 6. で直す）
   - 設計レベル変更が必要なら `code-architect` を `delta-proposal` focus で起動（1 iteration 消費。`effort` は phase-4.md の Effort per spawn と同じ値を spawn ごとに渡し、`BDD_SPEC_PATH` があれば `BDD spec path:`、`LIBRARY_DOCS` が非空なら `Library Docs:`、`BDD_SPEC_FINDINGS` が非空なら `BDD spec open findings:` を Phase 4 と同じ中身で渡す。足りない仕様と未確認の仕様の扱いは phase-5.md の Fix Mode の 3.）
   - 利用者が `spec=<path>` で渡した spec（epic.md など、同じ story のほかのファイルも）を書き換える修正と、Phase 3 での利用者の回答（`BDD_SPEC_FINDINGS` に残したものを含む）に反する修正は、ここでは入れない。その target だけを外し、残りの target は直して 5. へ進む。外した target は、Step 4 の提示でその旨を添える。全部の target が当たる回は、次の行の修正不能と同じに終える
   - 修正不能と判断したら `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gv-loop.py" finish --reason manual` を実行して Step 4 へ
5. **Re-review**: `Skill code-review:self-review` を再呼び出し。引数:
   - `--since=<since>`（`review` が出した `since=` の値。直前の修正の前の tree で、self-review はその後の変更（delta）を主に見る / GitHub issue #313）
   - `--prior-findings=<prior_findings>`（`review` が出した `prior_findings=` の値。self-review は範囲を絞っても前回の対象を確認対象に戻す）。`since=unavailable` の回は `--since` も `--prior-findings` も付けない（diff 全体を見る）
   - `--focus` / `--exclude` は付けない（組み込みには効かず、仕様整合・コメント整合・規約整合・コメント推敲を外すだけになる。範囲は `--since` / `--prior-findings` で絞る / #313）
   - `--embed`（loop 中も AskUserQuestion を skip させる）
   - `--rereview`（修正を確かめる再レビューの申告。計測で初回のレビューと分けて数えさせる。構成は変わらない（self-review の step-1.md）/ GitHub issue #296）
   - `--spec=<BDD_SPEC_PATH>`（`BDD_SPEC_PATH` があるとき。初回と同じ照合元を渡す。仕様整合の reviewer は delta を主に読む）

   `--since` を渡したのにレポート冒頭に `**範囲**:` の行が無ければ、code-review が `--since` を知らない旧版で、diff 全体を見直している。止めずに続け、Step 4 にその旨を 1 行出す
6. Return to step 1（再レビューの出力を `review` に渡す）。

### Step 3.3: 集計の読み方

ループの終了理由・各回の対象と範囲外の変更・残った対象・deferred は `gv-loop.py` の状態にある（作業ツリーごとの git dir に置かれ、worktree ごとに分かれる）。Step 4 と Phase 7 は次で読む:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gv-loop.py" summary
```

| 行 | 中身 |
|---|---|
| `reason=` | `success` / `regression` / `budget` / `deferred` / `manual` / `builtin-failed` |
| `iterations=N/max` | 直して再レビューに渡した回数 |
| `auto_fix_targets=` | auto-fix に回した対象の延べ件数 |
| `out_of_scope=` | 範囲外の変更（hunk）の延べ件数。作業ツリーを比べられなかった回があれば `unavailable` |
| `remaining=` と `remaining` の行 | 止めた時点で残った対象（`regression` / `budget` / `manual` / `builtin-failed`。`builtin-failed` では直前の回で直したが確かめていない対象を含む） |
| `unverified=` と `unverified` の行 | `builtin-failed` の回だけ。`remaining` のうち、直前の回で直したが組み込みで確かめていない対象（その回に報告されていない） |
| `deferred=` と `deferred` の行 | 全回で delta の外に回した対象と行番号の無い対象のうち、後の回の対象に出直していないもの（最後に報告された時点の状態。行番号は直前の修正で動いた分を写してある） |
| `deferred_group` の行 | `deferred` のうち行番号の無い対象を、ファイルと観点ごとに数えたもの（`<file>`・`<観点>`・`<件数>`）。組み込みが言い回しを変えた同じ指摘は、要旨が違うので別の行として残る。Step 4 はこの単位でまとめて見せる（#708） |
| `regression_candidates=` と `regression_candidate` の行 | 候補があるときだけ出る。`deferred` のうち行番号の無い対象で、前の回に直した対象とファイル・観点が同じもの。前の回の deferred に同じ指摘（要旨が同じ）があり、その回に候補でなかった対象は、直す前から出ていたので候補にしない（要旨が一字一句同じときだけ。言い換えて出し直された指摘と、要旨が空の指摘は候補に入りうる）。前の回に候補だった対象は、出し直されるたびに直した対象を引き直す（その後の回に直した対象も並ぶ）。出し直されなかった回は前の回の行をそのまま残す。行は `<対象の fingerprint>`・`<要旨>`・`<直した対象の fingerprint>`・`<その要旨>`（直した対象 1 件ごとに 1 行。直した対象の行番号は、最後に引き直した回の直前の修正の後のもの。各回のレポートの `[auto-fixed]` とは行がずれうるので、要旨で突き合わせる）。止めはしない（#708） |
| `out_of_scope` の行 | `<回>`・`<file>:<開始行>-<終了行>`（修正前の行番号）・`+追加 -削除` |


<!-- 正本依存（SSoT pin）。Phase 6 Step 4 の「範囲の行が無ければ旧版」と Phase 6.9 の `--since` / `--prior-findings` の渡し方は、code-review の self-review の Step 6（`skills/self-review/references/step-6.md`）「6. レポート出力」の範囲の行と prior-fixes-guide.md「4.」の形を要約したもの。正本が変わったら Step 4 と 6.9 を確認して pin を打ち直す -->
<!-- SSOT: code-review/skills/self-review/references/step-6.md#6 @1ed653ab -->
<!-- SSOT: code-review/references/prior-fixes-guide.md#4 @49ea99e9 -->
<!-- 正本依存（SSoT pin）。`--since` / `--prior-findings` の効き方（delta を主に見る・前回の対象を戻す・組み込みの target を delta のパスと前回の対象のファイルにする）と、delta が未追跡を含まないことは、self-review の Step 1（`skills/self-review/references/step-1.md`）「1.」が正本。正本が変わったら Step 3.2 / Step 4 / 6.9 / Phase 7 の未追跡の扱いを確認して pin を打ち直す -->
<!-- SSOT: code-review/skills/self-review/references/step-1.md#1 @86bb8da0 -->
<!-- 正本依存（SSoT pin）。Phase 6 Step 4 の 6. の直す範囲・聞く指摘・見送ってよい理由は、self-review の Step 7（`skills/self-review/references/step-7.md`）「7.」を要約したもの。正本が変わったら Step 4 の 6. を確認して pin を打ち直す -->
<!-- SSOT: code-review/skills/self-review/references/step-7.md#7 @3d18c40c -->
## Phase 6: Quality Review

**Goal**: `code-review:self-review` skill に委譲して品質ゲートを通し、致命指摘を Generator-Verifier ループで自動 fix する。ループの対象外の指摘は Step 4 でまとめて直す

**モデル切り替えの停止点（Step 0 の前）**: 実行中のメインモデルが**現行世代の Opus より前の世代**（例: Opus 4.8 で実装した）なら、Phase 6 に入る前にここで止まり、次のメッセージを出してターンを終える。ユーザーの返信を待ってから Step 0 へ進む。現行世代（またはそれより上位）で動いているなら止まらず、何も出さずに Step 0 へ進む:

> 🔀 **モデル切り替えポイント**: これから Phase 6（self-review）に入ります。self-review の、組み込みのレビューを包む agent・仕様整合・コメント整合・規約整合の reviewer・コメント推敲の agent（どれも `opus` 指定）はメインモデルの世代に解決されるため、前の世代のままだと見落としが増えます（組み込みのレビュー自体の世代が包む側に従うかは確かめている途中です）。**現行世代の Opus へ切り替えてから**「続けて」と返信してください。このまま進める場合もそのまま返信で構いません。

選択 UI（`AskUserQuestion`）ではなく通常メッセージで止めるのは、ユーザーがモデル選択を操作してから返信する必要があるため。

**設計判断**: v2.0.0 で feature-dev 内蔵の `code-reviewer` agent を廃止し、`code-review` plugin の `self-review` skill に品質基準を一本化した。理由は (a) 同リポジトリ内で reviewer ロジックが二重化していた DRY 違反、(b) `code-review` の 2 軸スコアリング × 15 観点 × specialist × meta-reviewer 構造の方が遥かに堅牢だから（中核は GitHub issue #691 で組み込みの `/code-review` に置き換わり、この構成はもう無い）。`code-review` plugin は `_requirements` で `required: false` 宣言（claude-plugins 規約で plugin 間の強制依存を避ける）だが、Phase 6 では fail-fast する。

### Step 0: Existence Check (code-review plugin)

Phase 6 は `code-review:self-review` skill に依存する。冒頭で plugin が有効かを確認し、未インストール・無効時は **fail-fast** する:

```bash
if [ "$(bash "${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh" code-review)" != 1 ]; then
  echo "❌ Phase 6 は code-review plugin に依存します（未インストールか無効）。インストール・有効化:"
  echo "   claude plugin install code-review@yuuki1036-claude-plugins"
  echo ""
  echo "Phase 5 までの成果物は維持されています。インストール後、Phase 6 から再開してください。"
  exit 1
fi
```

ユーザーに「インストールして再開 / Phase 6 を skip して Phase 6.7 へ（6.7 と 6.9 はそれぞれの入口の条件・本文の分岐に従う）/ abandon」を `AskUserQuestion` で確認するのも可。SessionStart hook (`hooks/scripts/check-deps.sh`) が事前に warning を出しているはずだが、ここで再確認することでセッション中盤のインストールにも対応する。

### Step 1: Capture the implementation diff

```bash
# Phase 5.5 でも同じファイルを使う前提
git diff HEAD 2>/dev/null > /tmp/feature-dev-final-diff.txt
git diff --name-only HEAD 2>/dev/null > /tmp/feature-dev-final-files.txt
```

**レビューの構成はここで選ばない。** 構成は self-review が決める（組み込みを包む agent が必須で、仕様整合・コメント整合・規約整合・コメント推敲・Markdown 推敲は条件を満たしたときだけ / self-review の step-2.md 2.2・`${CLAUDE_PLUGIN_ROOT}/references/triage-guide.md` Section 6）。`--focus` は組み込みには効かず、付けると `--focus` に含めなかった仕様整合・コメント整合・規約整合・コメント推敲が外れる。

### Step 2: Invoke code-review:self-review

`Skill` tool で `code-review:self-review` を呼ぶ。引数:

- **`--focus` は付けない**（Step 1）。Phase 6 のどの呼び出しでも付けない — Step 3 の G-V ループの再レビューは `--since` / `--prior-findings` で範囲を delta に絞る（GitHub issue #313）
- `--embed`（**必須**: feature-dev は自前で findings を集約するため、self-review 終端の Step 7（指摘の修正と報告）を skip させる）
- `--spec=<BDD_SPEC_PATH>`（`BDD_SPEC_PATH` があるときだけ）: spec-compliance reviewer に BDD spec を読ませる。self-review の spec-compliance は session-context / Issue / knowledge しか読まないので、渡さないと Phase 1.3 の spec と実装の照合が起きない。`=` でつないで 1 語にする（`--spec` を知らない旧版の self-review がパスを base branch と読み違えないため）
- base branch は省略（self-review が `git remote show origin | grep "HEAD branch"` で自動検出）
- 未コミット diff は self-review 側で `git diff` / `git diff --cached` を併用して取得

self-review 内部の動き（詳細は `code-review:self-review` skill の Step ごとのファイル `skills/self-review/references/step-<番号>.md` 参照）:

- Step 2 で構成を決める（組み込みを包む agent・仕様ソースがあれば仕様整合・コメントか挙動を変えた回と、別の箇所で読まれる形式へ値を書いた回はコメント整合・CLAUDE.md が規約の文書を指す回は規約整合・コメントを変えた回はコメント推敲。Markdown 推敲は `--embed` では起動しない。体数の上限も実行時 effort との連動も無い）
- Step 3 で一括発行する。組み込みは `/code-review high` で、包む agent が 1 回呼ぶ
- Step 4 で組み込みの戻りを写す: important は CRITICAL / confidence 90、nit は MINOR / 80、pre_existing は「既存の問題」の節に送り、FINDINGS_JSON に入れない。仕様ソースがある回は、Issue の典拠を示せる指摘だけを外す・下げる
- Step 5 で **2 軸スコアリング** (confidence 0-100 × severity BLOCKER/CRITICAL/MAJOR/MINOR)。組み込みの指摘はマトリクスと閾値だけを通す
- Step 6 でレポート出力（severity 別グループ、欠損観点、総括）。組み込みのレビューが起動し直しても失敗した回は、欠損観点に `builtin-review` を出し、総合判定を Needs work にする
- Step 6.5 で `--embed` 時に **構造化 findings JSON ブロック**を markdown レポート直後に出力（`<!-- FINDINGS_JSON_START -->` / `<!-- FINDINGS_JSON_END -->` で囲む）
- Step 7 は `--embed` 指定により skip（末尾 marker `[embed-mode: findings-only, no-prompt]` を確認）

**self-review の Step 6 定型レポートと Step 6.4 publish は feature-dev が省かない**（GitHub issue #232）: self-review の手順をこのコンテキストで回すので、実行主体が曖昧になると定型を独自要約に置き換えたり、publish を踏まずに Step 3 へ進んだりしやすい。`--embed` を外して呼んだ場合も含め、self-review の定型レポート → `mark t2` → publish を済ませてから Step 3 に進む。feature-dev の集約（Step 4）は定型レポートの後に足し、置き換えない。publish 前に Edit / Skill 等を呼ぶと code-review の publish-guard hook が鳴る。

**`--embed` が落とすもの（構造的な穴の埋め戻し）**: self-review の Step 7 には**コメント推敲（B 系統）の適用**が入っているため、`--embed` ではコードコメント精査が実行されない。feature-dev 側は **Phase 6.7** で独立ステップとして必ず通す（GitHub issue #227）。B 系統の提案自体は `--embed` でも Step 6 のレポートに `## コメント推敲提案` ブロックとして出るので、Phase 6.7 でそれを材料にする。

**embed mode の利点**: ユーザー操作が 1 回減り、findings をそのまま Step 3 の G-V loop と Step 4 の集約処理に流せる。`--embed` 未対応の旧 code-review (< 2.17.0) では Step 7 の AskUserQuestion がそのまま出るが、Step 0 は **存在チェックのみ**で version は確認していない。旧版が混在しうる前提で、JSON ブロック不在時は markdown フォールバックへ、AskUserQuestion 出力時はそれを findings 提示として吸収する（version ゲートは張らない）。

**構造化 findings の消費（dual format）**: Step 3 / Step 4 は self-review 出力を、`<!-- FINDINGS_JSON_START -->`〜`END` の JSON ブロックがあれば決定的にパースし、無ければ markdown を正規表現でフォールバックパースする。schema 契約と詳細は `${CLAUDE_PLUGIN_ROOT}/references/review-loop.md` を参照。

**Partial failure tolerance**: self-review 自体が失敗した場合は warning を出して Step 3 を skip し、Step 4 で「Phase 6 not executed」状態をユーザー提示する。組み込みのレビューだけが失敗した回（FINDINGS_JSON の `missing_coverage` に `builtin-review`）は self-review の失敗ではない。Step 3 の `review` に渡すと `reason=builtin-failed` で止まる（指摘 0 件でも成功と読まない / GitHub issue #691）。

### Step 3: Generator-Verifier Loop (automatic critical-issue fix)

self-review の出力を severity × confidence で auto-fix トリガーに変換し、致命指摘を Phase 5 Fix Mode で自動修正して再レビューするループ。

| self-review 出力 | feature-dev 扱い |
|---|---|
| `BLOCKER` (any confidence) | **auto-fix 対象**（最高優先度） |
| `CRITICAL && confidence ≥ 90` | **auto-fix 対象** |
| `CRITICAL && confidence < 90` | ループに入れず、Step 4 の 6. でまとめて直す |
| `MAJOR` / `MINOR` (any confidence) | ループに入れず、Step 4 の 6. でまとめて直す |

**Rationale**: BLOCKER は security/data-loss class なので confidence を問わず即修正。CRITICAL は confidence ≥ 90 閾値を維持して誤検知を防ぐ。組み込みの important は写し替えで CRITICAL / 90 になるので、self-review が Issue の典拠で外した・下げたもの（self-review の step-4.md 4.2）を除いてループの対象に入る。このうち行番号の無いもの（self-review が `line: 0` で渡す）は、どの回もループに入れず `deferred` に回す（直す行も delta との距離も決まらない / GitHub issue #703）。コメント整合の `[読み戻し]`（書いた値を読む側が同じ値に戻せない指摘）の CRITICAL も、confidence が 90 以上なら対象に入る。confidence の閾値で外れるのは、仕様整合・規約整合・`[読み戻し]` の CRITICAL のうち 90 に届かないもの。それ以外の報告された指摘はループに入れない。修正のたびに再レビューを回すと、その修正が次の回の新しい指摘になってループが収束しない（GitHub issue #310）。ただし直さずに残すと、self-review を直接起動した回（Step 7 が severity によらず全部直す / GitHub issue #589）より質が下がる。feature-dev から呼ばれた self-review 38 回で、MAJOR 7 件と MINOR 97 件が直されないまま残っていた（GitHub issue #658）。そこでループの後の Step 4 でまとめて直し、その修正は Phase 6.9 が差として拾って確かめる（回し直しの上限が 0 の `low` effort では self-review を回し直さない）。

ループの初期化（実行時の effort → `max_iterations`）・実行・集計の読み方は `${CLAUDE_PLUGIN_ROOT}/references/review-loop.md` に従う。対象の選別・regression / budget の判定・2 回目以降に delta の外の対象を、どの回も行番号の無い対象を `deferred` に回すこと・範囲外の変更の集計は `scripts/gv-loop.py review` が持ち、Claude はその `action=` に従って Fix と再レビューを回す（GitHub issue #310）。再レビューには `review` が出す `since=` / `prior_findings=` を渡し、self-review は直前の修正からの delta を主に見る（GitHub issue #313）。2 回目以降で上限の回は、続けるかを利用者に聞く。`low` effort は `max_iterations=0` で Step 3 を skip し Step 4 へ直行する。

### Step 4: Consolidate and present

0. **レビューした時点を記録する**（GitHub issue #276）: Step 3 のループが終わった直後（skip した回は Step 2 の直後）に `bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-snapshot.sh" save` を実行する。この後に入る変更（下の 5. のユーザー判断の修正・6. の一括修正・Phase 6.7・別の決定の反映）は self-review を通らないので、Phase 6.9 で差を取る。組み込みのレビューが失敗したまま進む回（`reason=builtin-failed`、または Step 3 を飛ばした回で初回の FINDINGS_JSON の `missing_coverage` に `builtin-review`）も `save` するが、この記録は組み込みのレビューを通っていない。そのことを控え、Phase 6.9 に渡す。下の 4. で Phase 6 をやり直し、組み込みのレビューが通った回はこの控えを消す（Phase 6.9 は差があれば中身によらず self-review の回し直しに進み、`--since` / `--prior-findings` を付けずに diff 全体を見直させる）
1. **集約**: Step 2 の初回のレポートと Step 3 の**各回の**再レビューのレポート、`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gv-loop.py" summary`（Step 3 が走った回）を読み、全ての BLOCKER / CRITICAL / MAJOR / MINOR を列挙する。同じ fingerprint（`file:line:focus`）は後の回の判定を使う。ただし行番号の無い指摘（`file:0:focus`）は要旨も比べ、要旨が違うか空なら別の指摘として並べる（gv-loop.py の判定と同じ / GitHub issue #703）。再レビューは delta を主に見るので、最後の回だけを読むと初回や途中の回で出た delta の外の指摘が落ちる（GitHub issue #313）。`--since` を渡したのに再レビューのレポート冒頭に `**範囲**:` の行が無かった回は、code-review が旧版で diff 全体を見直した旨を 1 行添える（`since=unavailable` で渡さなかった回は、新版でも行が出ない）
2. **タグ付け**: Step 3 で解決したものは `[auto-fixed]`、ループ後も残ったもの（summary の `remaining`）は `[persisting]`（`reason=builtin-failed` の回の `remaining` のうち、summary の `unverified` の行にも出る対象は `[unverified]`。直前の回で直したが組み込みで確かめていない。ほかはその回にまた報告された対象なので `[persisting]`）、delta の外にあったか行番号が無く、ループに入れなかったもの（`deferred`）は `[deferred]`。summary の `regression_candidate` の行に出る対象は `[deferred・regression の候補]` とし、直した対象（行の 4 列目の fingerprint と 5 列目の要旨）を並べて添える。前の回に直した指摘と同じファイル・観点に出た行番号の無い指摘で、直したはずの指摘が出直した可能性がある。直した対象との要旨は比べていない（GitHub issue #708）。範囲外の変更（`out_of_scope`）が 1 以上なら「範囲外の変更 N か所」と場所を添える（ループの再レビューは通っているが、auto-fix の対象ではない変更）
3. **Recommend**: 手動修正を推奨する高 severity issue を identify
4. **Present findings and ask**（`reason=` で分岐）。Step 3 が走った回は、どの分岐でも、summary の `deferred` が 1 件以上あれば、その分岐で提示する対象と並べて `[deferred]` の対象も提示し、同じ選択肢で聞く。deferred は止まった理由によらず残りうる（前の回の分は回をまたいで残り、行番号の無い対象は初回から回る / GitHub issue #703）。行番号の無い deferred は、summary の `deferred_group` の行（ファイル・観点・件数）ごとにまとめて 1 つの見出しの下に並べ、件数が 2 以上の見出しには「同じ指摘が言い回しを変えて出直したものを含みうる」と添える。各見出しの中では regression の候補を先頭に並べる（GitHub issue #708）:
   - `success`: 聞かずに 6. へ（deferred が 1 件でもあれば `success` にならない）
   - `regression` / `budget` / `manual`: persisting critical issues を提示し、ユーザーに（手動修正 / 受け入れて続行 / abandon）を聞く
   - `builtin-failed`: 組み込みのレビューが起動し直しても失敗し、指摘 0 件は未検査になっている。`remaining` を提示し、（手動修正 / Phase 6 を Step 2 からやり直す / 受け入れて続行 / abandon）を聞く（`remaining` と deferred がどちらも 0 件なら手動修正を外す）。手動修正は `regression` などと同じく 5. で直す（`remaining` には仕様整合が報告した対象も入る）。やり直しは 1 回まで（2 回目の失敗では選択肢から外す）。やり直すと `init` が状態を上書きし、ループの修正を含む diff 全体を組み込みが見直す。上書きの前に `gv-loop.py summary` の出力とやり直した回数を控え、Phase 7 のサマリに足す（状態からは消える）。手動修正と受け入れのどちらの回も、組み込みのレビューは通っていないので Phase 7 に未検査として残す
   - `deferred`: deferred の対象（BLOCKER / CRITICAL ≥ 90 で、ループの修正と関係ない箇所にあったか、行番号が無かった。前の回の分は最後に報告された時点の状態で、delta を主に見る再レビューは確かめ直していない）を提示し、`regression` などと同じ 3 択を聞く
   - Step 3 が skip（`low` effort / `loop=unavailable`）: ループの対象の帯（BLOCKER と `CRITICAL && confidence ≥ 90`）を全部提示してユーザー判断。それ以外は 6. で直す。Phase 6 Step 2 の初回の FINDINGS_JSON の `missing_coverage` に `builtin-review` があれば（JSON が無い回はレポートの「⚠️ 欠損観点」の `builtin-review` の行）、`builtin-failed` と同じ選択肢にする（`remaining` の代わりにループの対象の帯を提示し、帯が 0 件なら手動修正を外す。やり直しても summary は控えない — Step 3 が走っておらず、状態は前の run のもの。Phase 6.9 の回し直しには当てない）
   - self-review が失敗: warning を提示し、ユーザー判断（リトライ / skip / abandon）
5. ユーザー判断に従って対応する（abandon なら 6. へ進まずに終える）。直すと決めた指摘は、Phase 6.9 で前回の対象として渡すので、FINDINGS_JSON の形（`{"findings": [...]}`。self-review の出力の該当行をそのまま）で控える
6. **ループの対象外の指摘をまとめて直す**（GitHub issue #658）: 1. で列挙した指摘のうち、Step 3 の表でループに入れない行（`CRITICAL && confidence < 90`・`MAJOR`・`MINOR`）を、聞かずに全部直す。self-review を直接起動した回の Step 7 と同じ扱いにする（GitHub issue #589）。self-review が失敗した回は直すものが無いので、何もせずに Phase 6.7 へ進む
   - **直さないもの**: 付録（閾値未満の記録など、件数に入らないもの）・`## コメント推敲提案`（Phase 6.7 が適用する）・`[persisting]` / `[deferred]` の行（`[deferred・regression の候補]` を含む）と、4. でユーザーに提示した指摘（4. と 5. のユーザー判断に任せる）・Phase 3 での利用者の回答に反する指摘（見送り、理由に「利用者の回答」と書く）。利用者が `spec=<path>` で渡した spec（epic.md など、同じ story のほかのファイルも）の書き換えを求める指摘は、ほかを直し終えた後に 1 問ずつ聞き、選ばれた直し方だけを入れる
   - **直す前に事実を確かめる**: 修正が依拠する事実の主張（外部仕様・既定値・他のファイルの挙動など）は、一次ソースで確かめてから直す。覆った指摘は直さず、典拠（file:line か資料の節）を添えて見送る
   - **未確認の文書は当てる前に読む**（GitHub issue #869）: `suggested_fix` か `impact` に `未確認` の文書が書いてあれば、`${CLAUDE_PLUGIN_ROOT}/references/review-loop.md` の Step 3.2 の 4. と同じに扱う（読み方・読めないときに案のまま当てて控えること）。5. で直す指摘も同じ
   - **ほかに聞くのは、直し方が 1 つに決まらない指摘だけ**: 次の 3 つがそろう指摘は、ほかを直し終えた後で `AskUserQuestion` で 1 問ずつ聞く（Recommended は付けない）。直し方の候補が 2 つ以上ある / どれを選ぶかで挙動か契約（引数・出力の形・ファイルの置き場所など）が変わる / diff・spec・Issue・ADR・既存のコードのどれからも選べない。回答が無いまま自動で続行した回は直さずに見送る
   - md ファイルへの指摘もコードと同じに直す。ファイルごとにまとめて直す
   - **一部だけ直した指摘は、直した件数に入れない**: 1 つの指摘が複数の箇所や問題を挙げていて、その中に見送ったものがあれば「一部だけ直した」と数える。見送ってよい理由は、指摘を丸ごと見送るときと同じ（事実が覆った・Phase 3 か 6. での利用者の回答・回答なし）で、理由の無い残りは直す
   - 直した指摘（一部だけ直したものを含む）も 5. と同じ FINDINGS_JSON に足す（Phase 6.9 で前回の対象として渡す）。ここで入れた修正は self-review を通らないので、Phase 6.9 が 0. の記録との差として拾う
   - 直し終えたら、次の 1 行を出す（Phase 7 の申し送りでも使う）: `一括修正: N 件（CRITICAL a / MAJOR b / MINOR c）・一部だけ L 件・見送り M 件`。一部だけ直した指摘は fingerprint・直した所・残した所と理由を、見送った指摘は fingerprint と理由（典拠・ユーザーの回答・回答なし）を続けて並べる。元が CRITICAL の指摘を先に置き、severity を添える。対象が 0 件なら `一括修正: 対象なし`
   - ループ・5.・6. で未確認のまま当てたものがあれば、続けて `未確認のまま直した: <file>:<line>（<path>: <判断>）` を 1 件 1 行で出す（`success` の回と `一括修正: 対象なし` の回も出す。無ければ書かない）

**次は Phase 6.7**（SKILL.md に戻り、その見出しの入口の条件を見る）

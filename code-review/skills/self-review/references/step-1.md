<!-- 正本依存（SSoT pin）。この Step の本文が要約している正本。正本が変わったら本ファイルへの伝播を確認して pin を書き換える。`--update-ssot-pins` は repo 全体の pin を一括で打ち直すので、全消費サイトを確認したときだけ使う -->
<!-- SSOT: code-review/references/orchestration-guide.md#3.5 @9ec85aa6 -->
<!-- SSOT: code-review/references/triage-guide.md#6.1 @7499225b -->
<!-- SSOT: code-review/references/triage-guide.md#6.2 @61604c4b -->
<!-- SSOT: code-review/references/triage-guide.md#3 @499b6809 -->
<!-- 正本依存（SSoT pin）。「回し直しの上限」と `OVER_ARG` を付ける条件は prior-fixes-guide.md の 6 節を要約したもの -->
<!-- SSOT: code-review/references/prior-fixes-guide.md#6 @8827b9df -->
<!-- 正本依存（SSoT pin）。「見直しに数えられなかった回」と、delta に取り込んだ main の分が入らないことは、同じ guide の 5 節を要約したもの -->
<!-- SSOT: code-review/references/prior-fixes-guide.md#5 @16ee0115 -->
### 1. diff 収集とコンテキスト準備

**Step 1 のスクリプトは 1 つの Bash 呼び出しにまとめる**（GitHub issue #147）。間に LLM の判断が挟まらない — 後段は前段の**出力を読んで決める**のではなく、同じシェルの変数とファイルを使うだけなので、分けると往復ぶんの `cache_read` を払うだけになる。**1.7 の機械層はここに含めない**（理由は 1.7 側に記載）。

```bash
# base branch: 引数 → このブランチを作ったときの reflog（統合ブランチから切ったなら統合ブランチ）→
# default branch の順で決める（正本: scripts/lib/base-branch.sh / GitHub issue #274）
BASE_ARG="<引数で指定された base branch。指定が無ければ空のまま>"
# GitHub issue #313。シングルクォートで埋める（値の検査はシェルの展開の後なので、`$(…)` を評価させない。値に `'` があれば渡さない）
SINCE_ARG='<引数の --since= の値。無ければ空のまま>'
PRIOR_ARG='<引数の --prior-findings= の値。無ければ空のまま>'
# 利用者がこの会話で回し直しを指示した回と `--embed` の回だけ `--over-limit`。ほかは空のまま（下の「回し直しの上限」）
OVER_ARG=''
# 引数に `--staged` がある回だけ `--staged`（下の 4 つの呼び出しに渡る。staged だけの回は見直しに数えない）
STAGED_ARG=''
STARTED=""
BASE_OUT=$(bash "${CLAUDE_PLUGIN_ROOT}/scripts/lib/base-branch.sh" ${BASE_ARG:+"$BASE_ARG"})
printf '%s\n' "$BASE_OUT"
BASE=$(printf '%s\n' "$BASE_OUT" | sed -n 's/^base_branch=//p')

if [ -n "$BASE" ]; then
  # 回し直しの上限に達していれば `review_started=limit` を出す。確かめるだけで記録はしない（GitHub issue #860）。
  # 計測の開始より前に置くのは、止まる回に publish の無い計測を残さないため。
  STARTED=$(bash "${CLAUDE_PLUGIN_ROOT}/scripts/prior-fixes.sh" review-started --check ${SINCE_ARG:+--since} ${SINCE_ARG:+"$SINCE_ARG"} ${OVER_ARG:+"$OVER_ARG"} ${STAGED_ARG:+"$STAGED_ARG"} 2>/dev/null)
  printf '%s\n' "$STARTED"
fi

if [ -z "$BASE" ]; then
  echo "FATAL: base branch を特定できない（後続 6 本はスキップした）"
elif printf '%s\n' "$STARTED" | grep -q '^review_started=limit$'; then
  echo "RERUN_LIMIT: 回し直しの上限に達している（後続 5 本はスキップした）"
else
  # 所要時間計測の開始マーカー t0 を記録（Step 6.4 の payload で使用）。
  # 以降 t1（一括発行の直前）/ wave（agent wave 回収の直後・毎回）/ t2（レポート出力直後）を
  # 同じスクリプトで追記する。パス導出・区間の意味の正本: orchestration-measurement.md `## 13.1` `## 14`
  bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" start

  # diff を $DIFF_FILE に保存し、シグナルダイジェストのみ stdout に出す
  # （`--staged` の回は --since-tree を渡しても無視される）
  # 条件付きの引数は 1 語ずつ書く（zsh は展開を語に分けないので、`${X:+--flag "$X"}` は 1 語になる）
  bash "${CLAUDE_PLUGIN_ROOT}/scripts/triage-signals.sh" --base "$BASE" \
    ${SINCE_ARG:+--since-tree} ${SINCE_ARG:+"$SINCE_ARG"} ${PRIOR_ARG:+--prior-findings} ${PRIOR_ARG:+"$PRIOR_ARG"} \
    ${STAGED_ARG:+"$STAGED_ARG"}

  # Markdown 推敲の起動判定の材料（`## md-polish`。md の散文の追加・変更行数と writing-polish の有無）
  bash "${CLAUDE_PLUGIN_ROOT}/scripts/md-prose-lines.sh" --base "$BASE" ${STAGED_ARG:+"$STAGED_ARG"} --count

  # 前回の self-review の Step 7 で直した指摘のうち、今回の diff に入った分と、直し残し（diff の外でも出る / #755）（GitHub issue #298）。
  # `--prior-findings` の分も合わせて出す（#313）。triage-signals.sh が書いた diff を読むのでこの順序。
  # 該当が無ければ何も出さない
  bash "${CLAUDE_PLUGIN_ROOT}/scripts/prior-fixes.sh" match ${PRIOR_ARG:+--extra} ${PRIOR_ARG:+"$PRIOR_ARG"}

  # 前回の Step 7 の修正を見直す回が始まったことを記録する（GitHub issue #637）。記録が無ければ何もしない。
  # push の前の hook（unreviewed-fix-guard.sh）が、見直していない修正の push を 1 回止めるのに使う。
  # 受けた `--since` も残し、Step 7 の before-fix が回し直しの回数を数えるのに使う（GitHub issue #895）。
  # 最後に置くのは、収集の途中でシェルごと止まった回を見直し済みにしないためと、集めた差分に
  # その修正が入っているかを確かめるため（入っていなければ見直し済みにしない / GitHub issue #868）
  bash "${CLAUDE_PLUGIN_ROOT}/scripts/prior-fixes.sh" review-started ${SINCE_ARG:+--since} ${SINCE_ARG:+"$SINCE_ARG"} ${OVER_ARG:+"$OVER_ARG"} ${STAGED_ARG:+"$STAGED_ARG"} 2>/dev/null | sed -n -e '/^review_started=/p' -e '/^since_recorded=/p'
fi
```

**回し直しの上限（`review_started=` の行 / GitHub issue #860）** → `RERUN_LIMIT:` か `prev_next=stop` が出た回だけ、Read `${CLAUDE_PLUGIN_ROOT}/references/prior-fixes-guide.md` の 6 節に従う。`RERUN_LIMIT:` の回は、そこにある手順で締め、**Step 1.7 以降へ進まない**（レビュー役を起動しない）。`OVER_ARG` に `--over-limit` を入れるのは、`--embed` の回と、利用者の発話に回し直しの指示がある回（`--since` を自分で打った回を含む）だけにする。push を hook が止めた・直した行が気になる、といった自分の判断では付けない

**見直しに数えられなかった回（最後の `review_started=` の行 / GitHub issue #868）** → `not-in-diff` か `empty-diff` で、前回の修正が未追跡のファイルにある（`git ls-files --others --exclude-standard` に出る）回は、レビュー役を起動する前に、今回の変更に当たるファイルだけを `git add -- <path>` して Step 1 をやり直す。未追跡のままではレビューに入らず、見直しにも数えられない。修正の途中でできたログや出力は `git add` しない（残っている間は数えられないので、不要なら消すかを利用者に聞く）。ほかの値は、そのまま進める

**`## prior-fixes` が出たら（前回の指摘への修正 / GitHub issue #298）** → Read `${CLAUDE_PLUGIN_ROOT}/references/prior-fixes-guide.md` の 1 節。前回の対象のファイルは組み込みのレビューの範囲に入れ（Step 2。diff に入っていない直し残しは除き、メインが確かめる）、観点が `spec-compliance` の行は仕様整合の reviewer に、`comment-accuracy` の行はコメント整合の reviewer に、`claude-md-compliance` の行は規約整合の reviewer に `prior_fixes:` としてインラインで渡す（共通ブロックに入れない / #313）。`--prior-findings` の分もこの節に合流している（出なければ読まない）

**`set -e` を張らないこと**、そして**分岐を `[ 条件 ] && コマンド` で書かないこと**。base が決まらないとき `base-branch.sh` は exit 2 を返すので、`set -e` 下では `BASE_OUT=$(...)` の行でシェルごと落ち、**以降の 6 本を実行せずに終わる**。`if` なら BASE が空でも 0 で終わり、`FATAL:` の 1 行が出力に残る。`[ 条件 ] && コマンド` は条件が偽なら exit 1 を返すので、`set -e` の下で関数か `$( )` の最後に置くとシェルごと落ちる。

`base_source=` が `reflog` なら、このブランチを作った起点（統合ブランチ等）を base にしている。`default` なら起点が分からず default branch に倒した — 統合ブランチから切ったブランチでは、統合ブランチの他の変更まで対象に混ざるので、Step 2 の構成表にこの 1 行を載せる。

`FATAL:` が出たら base branch を特定できていない（後続 6 本は実行していない）。利用者に base branch を確認してから呼び直す。

**diff 全文をメインコンテキストに載せない。** `triage-signals.sh` が diff（コミット済み + 未コミット）をファイルへ保存し、構成の判定に必要な**事実だけ**を compact に出力する。diff は agent へ**パスで渡す**（本文を転記しない。orchestration-guide.md `## 3.5`）。

出力セクション（`## meta` / `## size` / `## files` / `## hunks` / `## focus-signals` / `## red-flags` / `## surface` / `## explorer-signals` / `## agents-md` / `## rules-unreadable` / `## rule-docs` / `## issue-ids`）の意味の正本 → `${CLAUDE_PLUGIN_ROOT}/skills/review/references/step-2.md`。self-review では `## issue-ids` はブランチ名から抽出され、`## meta` の `base` は指定した base branch になる（ローカルの base が origin より遅れていれば `origin/<base>`）。あわせて出る **`diff_base=`**（diff の起点のコミット）を、共通ブロックの base ref と base 検算に使う（`git show <diff_base>:<path>` が diff の変更前と一致する / orchestration-guide.md `## 3.5`）。self-review が使うのは `## meta`・`## size`・`## files`・`## focus-signals`（コメント整合とコメント推敲の起動判定）・`## surface`（payload の記録）・`## rules-unreadable`（構成表の下に載せる）・`## rule-docs`（規約整合の起動判定）と、self-review だけにある **`## md-polish`**（`md_prose_lines=` / `writing_polish=`。Markdown 推敲の起動判定）・**`## decision-docs`**（決定系 doc の design-review 委譲の起動判定）・`## threshold`。**`## delta`** は `--since` の回だけに最後の節として出る（読み方は下の `--since` の節）。

- **`size_tier`** はスクリプトが triage-guide.md `### 6.2` の帯定義を機械適用した値をそのまま使う（core = lock・生成物・テスト・doc を除いた実質規模。GitHub issue #96）。Step 2 の構成表・Step 6 レポート・Step 6.4 の `size_tier` に記録する
- **`diff_file=` と `agent_ctx_file=` と `ledger_file=` の値はパス文字列そのものを控えておく**（`agent_ctx_file` は Step 3 の共通ブロックの書き出し先。**slug は不透明な cksum 値なので、控え損ねると復元できない**）（シェル変数は Bash 呼び出し間で消えるため、`$DIFF_FILE` として引き回さず実パスを毎回書く）
- **判断が付かない場合のみ** `bash "${CLAUDE_PLUGIN_ROOT}/scripts/diff-slice.sh" "<diff_file の実パス>" <path>` で必要なファイルの diff だけを読む（全文 Read はしない）
- **diff の起点は base branch の先端ではなく HEAD との分岐点**で、ローカルの base と `origin/<base>` のうち HEAD に近い方から取る（正本: `scripts/lib/diff-base.sh` / GitHub issue #253）。ローカルの base が遅れていて origin 側を使った回は stderr に `WARN: ⚠️ base:` が出る。止めずに続け、Step 2 の構成表にその 1 行を載せる
- **スクリプトが失敗した場合**は `git diff "origin/${BASE}...HEAD" --name-only`（取れなければ `"${BASE}...HEAD"`）と `--stat` でファイル一覧と規模を取り、Step 2 では組み込みのレビューだけを起動する。仕様整合・コメント整合・規約整合・推敲は diff ファイルが無いと渡せないので起動せず、そのことをレポートの「⚠️ 欠損観点」に書く。payload の `comment_accuracy`・`claude_md_compliance`・`comment_polish` は `fired: false` にし、`skip_reason` は空のままにする（判定できていないので `no-signal` や `no-rule-docs` にしない。publish が `payload:comment_accuracy.skip_reason`・`payload:claude_md_compliance.skip_reason`・`payload:comment_polish.skip_reason` を立てて可視化する。`md_polish` と同じ扱い）。**diff 全文の Read はこの経路でも行わない**

`## size` の `total_files` が 0 なら変更なしとして終了。

`--staged` 引数が指定されている場合は `triage-signals.sh --base "${BASE}" --staged` を使う（`git diff --cached` のみが対象になり、未ステージの変更とコミット済みの差分は除外される）。組み込みのレビューは staged だけを見られないので、Step 2 の範囲で広く見る（Step 6 の **範囲** の行に書く）。

**`--embed`（他 plugin からの呼び出し）:**

`--embed` 引数が指定されている場合は、本 skill が他 plugin（例: feature-dev Phase 6）からプログラム的に呼び出されたと判断する。Step 7（指摘の修正と報告）と、Step 8 の worktree teardown 連携を skip し、Step 6 のレポートをそのまま return する。呼び出し元側で findings を集約・後処理する前提。

**return してもターンを終えない**（指摘 0 件の回も同じ）。Skill tool で呼ばれた skill は subagent ではなく呼び出し元と同じ会話の中で動くので、marker を書いてツールを呼ばずに止まると、呼び出し元の手順ごとターンが終わる（writing-polish の embed で実際に起きた）。marker の後は同じターンのまま、呼び出し元の次の手順（feature-dev なら Phase 6 の Step 3 以降）を実行する。marker は呼び出し元が戻りを確かめるためのもので、完了の合図ではない。

return 仕様（**dual format**: 人間可読 markdown ＋ 機械可読 JSON、marker の位置、後方互換）の正本 → orchestration-optional-flows.md `## 15`。AskUserQuestion は呼ばない（呼び出し元の UX を阻害しない）。

**`--rereview`（修正を確かめる再レビューの申告）:**

直前のレビューの指摘を直した後、直ったかを確かめるために回し直す回であることを申告する（feature-dev の G-V ループが渡す / GitHub issue #296）。構成は変わらない（組み込みのレビューと仕様整合はどの回も同じ条件で起動する）。publish が transcript からこの引数を読んで payload の `invocation.rereview` に載せるので、SKILL から payload に書かない。retro は再レビューを真の空振り・報告 0 件率・歩留まりの主層から外す — 0 件が望ましい回を初回と同じ母集団で数えると、1 回の再レビューで ⚠️ の有無が入れ替わる。

**付けるのは利用者か呼び出し元 skill の手順だけ**。利用者が手で直したあとの回し直しは、利用者が slash の引数か発話（「再レビュー」）で指定する。**利用者が「self-review 回して」としか言っていない回に、Skill を呼ぶモデルが前回の構成から推して足さない**（実測: 素の「回して」に `--rereview` を足した 3 回のうち 2 回は修正確認ではなく、主層から外れた / GitHub issue #300）。publish も、利用者の発話を挟んだ `Skill` の `--rereview` は、その発話が再レビューを明示していなければ申告として読まない

**`--since=<tree>` / `--prior-findings=<path>`（再レビューの範囲を delta に絞る / GitHub issue #313）:**

直前の修正の前（feature-dev の G-V ループ）やレビューした時点（Phase 6.9）の作業ツリーの tree を受け、その後に変えた分（delta）を主な対象にする。delta は Step 1 の triage-signals.sh が作る。対象のファイルは、diff 全体に入るファイルと、起点の tree から変わったファイル（base の状態へ戻したファイルを含む。いま未追跡のものは除く）。Step 7 が記録した tree なら、その後に取り込んだ main だけの変更は入らない（GitHub issue #868）。`--prior-findings` は前回の対象（`[{file, line, focus, title}]`。形の正本は prior-fixes-guide.md の 4 節）で、`## prior-fixes` に合流する。**付けるのは利用者か呼び出し元 skill の手順だけ**で、利用者が「self-review 回して」としか言っていない回にモデルが推して足さない（`--rereview` と同じ / #300）。例外は Step 7 の報告の「レビューを通していない修正」が出した `--since=<fix_base>`。利用者がその修正を確かめる回し直しを指示した回と、push の前に Step 7 の基準で見直すと決めた回は、モデルが付けてよい（報告が回し方として示した値で、前回の構成から推したものではない / GitHub issue #446・#824）。

- Step 1 の `## delta` が `scope_mode=delta` なら、delta のパスと前回の対象のファイル（diff に入っていない直し残しを除く）を組み込みのレビューの target に渡す（Step 2 の `builtin-target.sh`。両方とも 0 件なら組み込みを呼ばない）。仕様整合の reviewer には共通ブロックの `delta_file` で delta を主に読ませる
- `scope_mode=full` と `fallback=` が出た回は、理由を Step 6 の **範囲** の行に書いて diff 全体で続ける（`pr` / `staged` / `bad-tree-id` / `tree-not-found` / `prior-findings-unreadable` / `delta-diff-failed`）

**`--focus` / `--exclude`（同一セッションでの重複レビュー回避）:**

同一セッションで既に reviewer agent を走らせた後（コミット前並列レビュー等）に self-review を再実行する場合、既検証の観点を再報告しないよう以下の引数でスコープを制御する。**付けるのは利用者か呼び出し元 skill の手順だけ**（feature-dev の G-V ループは付けない — `--since` / `--prior-findings` で絞る / #313）で、利用者が「self-review 回して」としか言っていない回に、Skill を呼ぶモデルが前回の構成から推して足さない（GitHub issue #300）:

- `--focus <観点>`: レビュー対象を特定の観点に絞る（例: `--focus "spec-compliance"`）。複数指定はカンマ区切り
- `--exclude <観点1,観点2>`: 既に他 agent でカバー済みの観点をスキップする
- **値は triage-guide.md `## 3` の観点判定表のキーに限る**（例外は `--exclude md-polish` と `--exclude design-review` で、それぞれ Markdown 推敲と決定系 doc の design-review 委譲を止める。観点ではないので `--focus` には書けない）
- **効くのは self-review が自分で起動する部分だけ**: 仕様整合（`spec-compliance`）・コメント整合とコメント推敲（どちらも `comment-accuracy`）・規約整合（`claude-md-compliance`）・別枠（`md-polish` / `design-review`）。語彙内のそれ以外の値は組み込みのレビューには効かない（組み込みは引数で観点を絞れない）。効かなかった値は Step 6 の **レビュー構成** の行に注記する（`missing_coverage` には入れない — 組み込みが見ているので欠損ではない）
- 語彙外の値（例: `migration-safety`）は何も起動せず、レポートの「⚠️ 欠損観点」に `語彙外の focus: <値>` と書く（payload の `missing_coverage` には入れない。識別子の語彙検証で publish が落ちる）。黙って捨てると、呼び出し側の名前違いが「その観点は問題なし」に見える（GitHub issue #388・#535）

注入先は仕様整合・コメント整合・規約整合の reviewer だけ（Step 3 の `review focus` / `already verified`）。**例外は Step 1 の `## prior-fixes` の行**（前回の指摘への修正。`--prior-findings` の分を含む）で、絞り込みの外に置く。

**`--spec <path>` / `--spec=<path>`（仕様ファイルの明示 / 他 plugin からの呼び出し向け）:**

呼び出し側が仕様ファイル（BDD `spec.md`・design doc など）のパスを渡したときは、Step 2 の plan に `--spec <path>` で渡して `spec_source` を得て、spec-compliance の reviewer にだけパスを渡して Read させる（本文は転記しない）。組み込みのレビューには渡さない。session-context / Issue / knowledge が無い repo でも、spec と実装の照合が起きる。ファイルが実在しなければ plan が `spec_missing` 行を出すので、レポートの「⚠️ 欠損観点」に `--spec のファイルが無い: <path>` と書く。`--focus` を併用する場合、`spec-compliance` が focus に含まれていなければ起動しない（呼び出し側が focus に入れる）

**コンテキスト収集:**
- `.claude/session-context.md` と Issue / knowledge ファイルの探索（spec-compliance の reviewer に渡すため）。**spec-compliance を起動するかは自分で決めない** — session-context（frontmatter の `branch` が現在のブランチと一致し、`issue_id` か本文があるもの）と Issue ファイル（ブランチ名の Issue ID）は Step 2 の plan が自分で探す。knowledge は見つけたら plan に `--spec-source knowledge:<path>` で渡す

**次は Step 1.7**（SKILL.md に戻り、その見出しを見る）

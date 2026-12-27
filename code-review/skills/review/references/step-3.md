<!-- 正本依存（SSoT pin）。この Step の本文が要約している正本。正本が変わったら本ファイルへの伝播を確認して pin を書き換える。`--update-ssot-pins` は repo 全体の pin を一括で打ち直すので、全消費サイトを確認したときだけ使う -->
<!-- SSOT: code-review/references/orchestration-measurement.md#16 @f9db4e7a -->
<!-- SSOT: code-review/references/triage-guide.md#3 @1b6e6e1b -->
### 3. 構成の判定（モード・仕様ソース・コメント整合・規約整合・design-review・組み込みの args / メインコンテキスト）

**メインコンテキストで決める（Agent ツールは使わない）。** 起動する agent は、組み込みを包む agent（必須）と、条件を満たしたときの仕様整合・コメント整合・規約整合の 4 種だけ。体数の上限は無い（各 1 体）。組み込みが PR の差分全体を見るので、観点ごとの reviewer・explorer・specialist・冷や読み skeptic・meta-reviewer・反証の層は起動しない（GitHub issue #712）。

#### 3.1 モード

- 引数に `--emergency` があれば `emergency`、無ければ `default`。payload の `review_mode` にこの名前を書く
- PR の中身（doc だけ・生成物だけ・migration を含む）でモードを分けない。組み込みは diff の種類を問わず見るので、構成を変える理由が無い（旧版の `doc-review` / `dba` / `supply-chain` / `skip` は、観点ごとの reviewer を選ぶためのモードだった）
- `emergency` の回は組み込みを包む agent だけを起動する（3.2 の plan を呼ばず、仕様整合・コメント整合・規約整合を起動しない）。Step 7 のレポート冒頭にバナーを出し、締めフローの 1・2 を飛ばす

#### 3.2 仕様ソース（`default` の回だけ）

仕様ソースは自分で判定せず、`plan-reviewers.sh plan` に探させる（session-context / Issue ファイル / PR に紐づく Issue / knowledge / repo の仕様書 / GitHub issue #351・#352・#389・#391）:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/plan-reviewers.sh" plan --pr <PR番号> \
  --issue-id <## issue-ids の ID>... [--spec-source pr-issue:#N --pr-issue-body <本文を保存したファイル>]... [--spec-source knowledge:<path>]
```

- `--issue-id` は `## issue-ids` の ID ごとに 1 つ（PR の head / base のブランチ名から取った ID。plan は worktree の今のブランチ名からも取る）。`--pr` を渡せば plan が Step 1 の PR コンテキストから PR 本文を読み、本文が言及した仕様書を探す
- 読むのは `spec_source` の行。plan を呼ぶと plan ファイルが残り、publish の `plan` の gap は立たない
- exit 1 で `spec_source` の行が出ている回は、plan ファイルを書けなかっただけなので、出た行をそのまま使う（publish は `plan` の gap を立てる）。行が 1 つも出ていない回は検出の失敗で、「仕様ソースなし」と読まない。仕様整合は起動せず、`missing_coverage` に `spec-compliance` を入れ、レポートの「⚠️ 欠損観点」に stderr の理由を書く
- exit 2 は引数の誤り（理由は stderr）。直して呼び直す

#### 3.3 起動の判定

| agent | 起動する条件 | しない回に記録するもの |
|---|---|---|
| 組み込みを包む agent | 常に（`emergency` の回も） | — |
| 仕様整合（spec-compliance） | `default` の回で、3.2 の `spec_source` の行があり、`none` でない | Step 7 の **仕様整合** の行 |
| コメント整合（comment-accuracy） | `default` の回で、`## focus-signals` に `comment-accuracy` か `behavior-change` の行が 1 件以上あるか、`format-write` の行だけがあって、`${CLAUDE_PLUGIN_ROOT}/references/triage-guide.md` の `### format-write だけの回の判定` で起動すると決めた。条件は観点判定表（`${CLAUDE_PLUGIN_ROOT}/references/triage-guide.md` `## 3` の comment-accuracy の行）と同じで、self-review の Step 2 の 2.2 とも同じ | `comment_accuracy.fired=false` と `skip_reason`（`no-signal` = シグナルが無いか、`format-write` の候補がどれも当たらない / `emergency` = `--emergency` の回。Step 2 のスクリプトが失敗した回は空のまま / Step 2）、Step 7 の **コメント整合** の行 |
| 規約整合（claude-md-compliance） | `default` の回で、`## rule-docs` に `rule` か `unknown` の行があるとき、`${CLAUDE_PLUGIN_ROOT}/references/rule-docs-guide.md` を Read して 2・3 節で決める（`rule_docs=ok` でどちらの行も無い回は読まずに `no-rule-docs`）。`rule_docs=failed` の回は同 guide の 5 節 | `claude_md_compliance.fired=false` と `skip_reason`（`emergency` / `no-rule-docs` / `not-rules`。意味と順番は同 guide の 3 節）、Step 7 の **規約整合** の行 |

コメントの文面の推敲（コメント推敲・Markdown 推敲）は review では起動しない（他人の PR に文面の推敲を投稿するのは越権になりやすい。self-review の層）。

**決定系 doc の design-review 委譲**（`default` の回だけ。`emergency` の回も `## decision-docs` に doc の行があれば、構成表に `design-review` の行を「なし（emergency）」で出す）: `## decision-docs` に doc の行（`<数>\t<path>`）があれば `${CLAUDE_PLUGIN_ROOT}/references/design-review-guide.md` を Read し、1 節で起動するかを決めて構成表に `design-review` の行を足す（呼ぶのは Step 7 の締めフロー 0 の後・1 の前）。行は起動しない回にも必須で、無ければ Step 7 がレポートの前に止まる。

#### 3.4 組み込みの args

組み込みに渡す args は次の固定の形にする（target は PR 番号。組み込みが PR の差分を自分で読む）:

```
high --include-nits --include-pre-existing --max-findings all <PR番号>
```

- `--comment` は付けない（組み込みが PR にインラインコメントを投稿する。review は投稿をしない約束で、投稿は利用者が締めフロー 3 のドラフトから行う）
- `--fix` も付けない（review は他人の PR を直さない）
- payload の `builtin_review.target` は `pr`、`pushed_skipped` は 0（target を渡すので、push 済みの commit を飛ばす挙動は掛からない）

#### 3.5 surface の記録

`## surface` の値（high-risk surface を含むか）を控える。起動には使わず、payload の `recall_skeptic.surface` にだけ書く。

#### 3.6 構成表

起動を決めたら、次の表を出してから Step 4 へ進む（起動しない行も理由を書いて残す）:

```
| 層 | 構成 |
|---|---|
| モード | {default / emergency（最小構成）} |
| 組み込み | /code-review high・target PR #<PR番号> |
| 仕様整合 | {spec-compliance 1 体（<仕様ソース>） / なし（<理由>）} |
| コメント整合 | {comment-accuracy 1 体 / なし（<理由>）} |
| 規約整合 | {claude-md-compliance 1 体（<規約の文書>） / なし（<理由>。採らなかった候補: <path>（理由））} |
| design-review | {締めフロー 0 の後に N 件 / なし（<理由>）} |
```

`design-review` の行は `## decision-docs` に doc の行がある回は、起動しない回も含めて必ず出す（design-review-guide.md の 1 節）。

Step 2 で `## rules-unreadable` が出た回は、その行を表の下に載せる。

**次は Step 4**（SKILL.md に戻り、その見出しを見る）

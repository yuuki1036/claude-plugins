<!-- 正本依存（SSoT pin）。この Step の本文が要約している正本。正本が変わったら本ファイルへの伝播を確認して pin を書き換える。`--update-ssot-pins` は repo 全体の pin を一括で打ち直すので、全消費サイトを確認したときだけ使う -->
<!-- SSOT: code-review/references/triage-guide.md#3 @499b6809 -->
<!-- SSOT: code-review/references/orchestration-measurement.md#16 @817bb94b -->
### 2. 構成の判定（仕様ソース・推敲・design-review・組み込みの範囲 / メインコンテキスト）

**メインコンテキストで決める（Agent ツールは使わない）。** 起動する agent は、組み込みを包む agent（必須）と、条件を満たしたときの仕様整合・コメント整合・規約整合・コメント推敲・Markdown 推敲の 6 種だけ。体数の上限は無い（各 1 体）。

#### 2.1 仕様ソース

仕様ソースは自分で判定せず、`plan-reviewers.sh plan` に探させる（session-context / Issue ファイル / `--spec` / `--spec-source` / repo の仕様書 / GitHub issue #351・#352）:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/plan-reviewers.sh" plan \
  [--spec <path>] [--spec-source knowledge:<path>]
```

- self-review の `--focus` / `--exclude` / `--since` / `--rereview` は plan に渡さない（受け付けない。起動は下の 2.2 で決める）
- 読むのは `spec_source` と `spec_missing` の行。plan を呼ぶと plan ファイルが残り、publish の `plan` の gap は立たない
- `spec_missing` の行は、レポートの「⚠️ 欠損観点」に `--spec のファイルが無い: <path>` と書く
- **delta が空（`delta_files=0`）の回は plan を呼ばない**。仕様整合は前回の対象に `spec-compliance` の行があるときだけ、その行を確かめに起動する（仕様ソースは前回と同じなので、Issue ファイルなどを読み直させる）
- exit 1 で `spec_source` の行が出ている回は、plan ファイルを書けなかっただけなので、出た `spec_source` と `spec_missing` の行をそのまま使う（publish は `plan` の gap を立てる）。行が 1 つも出ていない回は検出の失敗で、「仕様ソースなし」と読まない。仕様整合は起動せず、`missing_coverage` に `spec-compliance` を入れ、レポートの「⚠️ 欠損観点」に stderr の理由を書く
- exit 2 は引数の誤り（理由は stderr）。直して呼び直す

#### 2.2 起動の判定

| agent | 起動する条件 | しない回に記録するもの |
|---|---|---|
| 組み込みを包む agent | 2.3 の `builtin_target_mode` が `none` でない | `builtin_review.skip_reason="no-delta"` |
| 仕様整合（spec-compliance） | delta が空（`delta_files=0`）の回は、`## prior-fixes` に観点 `spec-compliance` の行があるときだけ（plan を呼ばないので `spec_source` を見ない。2.1）。それ以外は `spec_source` の行があり `none` でない、かつ「`--focus` が無いか `spec-compliance` を含み、`--exclude` に `spec-compliance` を含まない」か「`## prior-fixes` に観点 `spec-compliance` の行がある」（前回の対象は絞り込みの外 / prior-fixes-guide.md の 1 節） | Step 6 の **仕様整合** の行 |
| コメント整合（comment-accuracy） | delta が空（`delta_files=0`）の回は、`## prior-fixes` に観点 `comment-accuracy` の行があるときだけ。それ以外は「`## focus-signals` に `comment-accuracy` か `behavior-change` の行が 1 件以上あるか、`format-write` の行だけがあって、`${CLAUDE_PLUGIN_ROOT}/references/triage-guide.md` の `### format-write だけの回の判定` で起動すると決めた（`--since` の回は `## delta` の `### focus-signals` で見る）、かつ `--focus` が無いか `comment-accuracy` を含み、`--exclude` に `comment-accuracy` を含まない」か「`## prior-fixes` に観点 `comment-accuracy` の行がある」。条件は review の観点判定表（`${CLAUDE_PLUGIN_ROOT}/references/triage-guide.md` `## 3` の comment-accuracy の行）と同じ。`--embed` でも起動する | `comment_accuracy.fired=false` と `skip_reason`（`no-signal` = シグナルが無いか、`format-write` の候補がどれも当たらない / `scope` = `--focus` / `--exclude` で対象外 / `no-delta` = delta が空で前回の対象にも無い）、Step 6 の **コメント整合** の行 |
| 規約整合（claude-md-compliance） | `## rule-docs` に `rule` か `unknown` の行があるか、`## prior-fixes` に観点 `claude-md-compliance` の行がある回は、`${CLAUDE_PLUGIN_ROOT}/references/rule-docs-guide.md` を Read して 2・3 節で決める（`rule_docs=ok` でどちらも無い回は読まない。`skip_reason` は、delta が空なら `no-delta`、`--focus` / `--exclude` で対象外なら `scope`、それ以外は `no-rule-docs`）。`rule_docs=failed` の回は同 guide の 5 節。`--embed` でも起動する | `claude_md_compliance.fired=false` と `skip_reason`（`no-delta` / `scope` / `no-rule-docs` / `not-rules`。意味と順番は同 guide の 3 節）、Step 6 の **規約整合** の行 |
| コメント推敲 | delta が空（`delta_files=0`）の回は起動しない。それ以外は `## focus-signals` に `comment-accuracy` の行が 1 件以上、かつ `## files` に md 以外のファイルがある、かつ `--exclude` に `comment-accuracy` を含まない。`--focus` を指定した回は `comment-accuracy` を含むときだけ。`--embed` でも起動する（feature-dev の Phase 6.7 が使う） | `comment_polish.fired=false` と `skip_reason`。上から見て最初に当たった値を書く: `no-delta` = delta が空 / `no-code-file` = `## files` が md だけ / `no-signal` = `comment-accuracy` の行が無い / `scope` = `--focus` / `--exclude` で対象外。再レビュー（`--rereview`・`--since`）であること自体は起動しない理由にならない |
| Markdown 推敲 | `## md-polish` と引数から決める。起動するなら `${CLAUDE_PLUGIN_ROOT}/references/md-polish-guide.md` を Read する（判定表と `skip_reason` の正本は同 guide の 1 節） | `md_polish.skip_reason` |

コメント整合とコメント推敲は同じ観点のキー `comment-accuracy` を見るので、`--exclude comment-accuracy` は両方を止める（`--focus` も両方に効く）。

**決定系 doc の design-review 委譲**: `## decision-docs` に doc の行（`<数>\t<path>`）があれば `${CLAUDE_PLUGIN_ROOT}/references/design-review-guide.md` を Read し、1 節で起動するかを決める（呼ぶのは Step 6.4 の後）。

表の「`## prior-fixes` に観点の行がある」は、4 列目に `直し残し:` があり今回の diff に入っていないファイルの行を数えない（メインが確かめる。`prior_fixes:` にも並べない / prior-fixes-guide.md の 1 節 / GitHub issue #755）。

#### 2.3 組み込みのレビューの範囲

組み込みに渡す args（effort・出す指摘の種類・件数の上限・target）は自分で組み立てず、スクリプトに決めさせる（push 済みの commit の飛ばしと `--staged` の広がりを数える / GitHub issue #691）:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/builtin-target.sh" --base "<## meta の base>" [--staged] \
  [--delta-file <path>] [--prior-files <path>]
```

- **`--since` の回（`scope_mode=delta`）だけ** `--delta-file` を渡す。中身は delta のパスの一覧で、`bash "${CLAUDE_PLUGIN_ROOT}/scripts/diff-slice.sh" "<delta_file>" --list` の出力を `mktemp` のファイルに書く（`delta_files=0` の回は空のファイル）。`## prior-fixes` が出た回は、その行の file（`file:line` の `:` より前）を 1 行 1 件で別のファイルに書いて `--prior-files` で渡す（4 列目に `直し残し:` があり、今回の diff に入っていないファイルの行は除く。メインが確かめる / #755）
- `--staged` の回は `--staged` を足す
- 出力の `builtin_args=` / `builtin_target_mode=`（`range` / `default` / `paths` / `none`）/ `builtin_target=` / `pushed_skipped=` / `default_base_differs=` / `staged_wider=` を控える。`pushed_skipped` は upstream にある commit の数で、組み込みが実際に飛ばすのは Opus 5 の medium / high で動いた回だけ（公開 docs の code-review-local）。組み込みを動かすモデル（包む agent の `opus` が解決する世代。親のセッションと同じ世代になる）が Opus 5 でなければ、以降のすべての判定で 0 として扱う（fork のモデルが包む側に依るかは `builtin_run.model` で確かめている途中）。`pushed_skipped` と `default_base_differs` は `paths` の回にも出る（Step 3 で既定に落として起動し直したときの値）。`builtin_args` は Step 3 で包む agent にそのまま渡す。`pushed_skipped` は payload の `builtin_review` に写し（Step 4 の 4.4）、`default_base_differs` と `staged_wider` は Step 6 の **範囲** の行にだけ写す
- exit 2 は base を解決できない・引数の誤り（理由は stderr）。直して呼び直す

#### 2.4 surface の記録

`## surface` の値（high-risk surface を含むか）を控える。起動には使わず、payload の `recall_skeptic.surface` にだけ書く。

#### 2.5 構成表

起動を決めたら、次の表を出してから Step 3 へ進む（起動しない行も理由を書いて残す）:

```
| 層 | 構成 |
|---|---|
| 組み込み | /code-review high・target {range: base...HEAD / 既定（Opus 5 なら push 済み N commit は見ない / base が既定ブランチでなければ origin の既定ブランチから見る）/ パス N 件 / なし（delta が空）} |
| 仕様整合 | {spec-compliance 1 体（<仕様ソース>） / なし（<理由>）} |
| コメント整合 | {comment-accuracy 1 体 / なし（<理由>）} |
| 規約整合 | {claude-md-compliance 1 体（<規約の文書>） / なし（<理由>。採らなかった候補: <path>（理由））} |
| コメント推敲 | {1 体 / なし（<理由>）} |
| md-polish | {Step 3 の一括発行に相乗り / なし（<skip_reason>）} |
| design-review | {Step 6.4 の後に N 件 / なし（<理由>）} |
```

- `md-polish` の行は Markdown 推敲を判定した回は必ず出す（md-polish-guide.md の 1 節）。`design-review` の行は `## decision-docs` に doc の行がある回は起動しない回も含めて必ず出す（design-review-guide.md の 1 節）
- Step 1 で `base_source=default` や `WARN: ⚠️ base:` が出た回は、表の下にその 1 行を載せる。`## rules-unreadable` が出た回も、その行を同じ所に載せる

**次は Step 3**（SKILL.md に戻り、その見出しを見る）

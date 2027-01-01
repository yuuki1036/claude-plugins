<!-- 正本依存（SSoT pin）。この Step の本文が要約している正本。正本が変わったら本ファイルへの伝播を確認して pin を書き換える。`--update-ssot-pins` は repo 全体の pin を一括で打ち直すので、全消費サイトを確認したときだけ使う -->
<!-- SSOT: code-review/references/orchestration-guide.md#3.5 @9ec85aa6 -->
<!-- SSOT: code-review/references/review-guide-format.md#表示する精読の選び方 @af3f26b3 -->
<!-- SSOT: code-review/references/review-guide-format.md#変異テストの提案 @89619304 -->
### 0. 入力確定と diff 収集

引数を解析する。**`--base <ref>` の値を `BASE_REF`、`--top N` の値を表示する精読の上限 N（省略時 3。確かめる件数は変わらない）、`--walkthrough` の有無を `WALKTHROUGH`、`--hide-guide` の有無を `HIDE_GUIDE`（1 なら `WALKTHROUGH` も 1 にする）、残りの非オプション引数（PR 番号・URL・ブランチ名）を `PR_ARG` に入れる**。「1 件ずつ」のような進め方の指示は `PR_ARG` に入れず、下の `ONE_BY_ONE` で受ける。説明の文も入れない（PR を指さない値を渡すと、下の `guide-target.sh` が止まる）。PR モードと base モードのどちらで進むかは、下の `guide-target.sh` の出力で決まる。N は 1 以上の整数で、それ以外の値なら 3 に戻し、レポート冒頭に 1 行で書く。

対象は `guide-target.sh` が決める。両方あれば `--base` だけを渡し、`PR_ARG` も `--base` も無ければ引数を付けない（変数は Bash 呼び出し間で消えるので、値はそのまま書く）:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/guide-target.sh" [--pr '<PR_ARG>' | --base '<BASE_REF>']
```

- **0 以外で終わったら、解説を始めずに止まる**（GitHub issue #834）。stderr の `FATAL:` の理由をそのまま伝えて終了する。base モードで続けない・引数を外して呼び直さない・番号だけにして呼び直さない（頼まれた PR と違うコードを解説し、読み合わせでは今の作業ツリーに修正を入れてしまう）。終了コードで案内を分ける:
  - 1（渡された PR を対象にできない）→ 理由に「そのリポジトリで開き直す」とあれば、そのリポジトリで開き直すよう案内する。それ以外は、番号・ブランチ名か `gh` の認証を確かめて呼び直すよう案内する
  - 2（引数の誤り・base を決められない・一時ファイルを作れない）→ 理由が「base branch を決められない」なら、base branch を指定して呼び直すよう案内する。続けて「PR があるかも確かめられなかった」と出ていれば、先に `gh` の認証を確かめるよう案内する。`値が必要` と `未知の引数` は渡し方の誤りなので、頼まれた `PR_ARG` / `BASE_REF` の値で引数を直して 1 回だけ呼び直す
- 止まるのが呼び出し元のフローの途中なら、理由を伝えたあと同じターンのまま呼び出し元の「review-guide が失敗した回」の手順へ進む（GitHub issue #715）
- `mode=pr` なら PR モード。以降の `PR_NUMBER` は `pr_number=` の値、題と URL は `pr_title=` / `pr_url=` の値を使う。この出力を `META` と呼び、`pr_base=` が `baseRefName`、`pr_head_oid=` が `headRefOid` に当たる
- `mode=base` なら base モード。以降の `BASE_REF` は `base_branch=` の値を使う
- `pr_lookup_error=` の行が出たら（引数なしの回に `gh` か `jq` が失敗した）、base モードのまま続け、レポート冒頭に「今のブランチに PR があるかを確かめられなかった（<行の値>）」と 1 行で書く
- 出力の `base_branch=` / `base_source=`（`arg` 引数指定 / `reflog` このブランチを作った起点 / `default` default branch へのフォールバック）/ `base_refresh=` は Step 5 のレポート冒頭の「base」行と読み順の記録にそのまま使う

- **PR モード**（`PR_NUMBER` あり）: `bash "${CLAUDE_PLUGIN_ROOT}/scripts/triage-signals.sh" --pr "$PR_NUMBER"` で diff 収集とシグナル出力を得る
- **base モード**（`BASE_REF` あり）: `bash "${CLAUDE_PLUGIN_ROOT}/scripts/triage-signals.sh" --base "$BASE_REF"`。この場合 Step 1 の PR コンテキストは無い。`## meta` の `diff_base=`（分岐点のコミット）と、stderr の `WARN: ⚠️ base:` をレポート冒頭の「base」行に使う
- `triage-signals.sh` が `FATAL: diff が空` を出したら、base の誤りではなく「変更なし」とみなし、下の完了基準の `total_files` が 0 の回と同じに扱う（`git status --porcelain` に未追跡のファイルがあれば、それを見ていないことも伝える）
- **diff 全文をメインコンテキストに載せない**。`triage-signals.sh` が diff をファイルへ保存し、`## meta` の `diff_file=` にパスが出る。**このパスの実値を控える**（シェル変数は Bash 呼び出し間で消える）

出力の各セクション（`## files` = 分類 + review の種類 + 行数 / `## red-flags` `## surface` = リスク信号 / `## hunks` = core の関数コンテキスト / `## focus-signals` = 観点判定ヒット）を読む。**diff 全文の Read はしない**。

**読み合わせで直してよいか（`FIX_OK`）を決める**。Step 6・7 で修正を入れてよいのは、diff の対象が今の作業ツリーそのものの回だけ:

- base モード → `FIX_OK=1`（diff は分岐点から今の作業ツリーまで）
- PR モード → 今の `HEAD`（`git rev-parse HEAD`）が `META` の `headRefOid` と一致するときだけ `FIX_OK=1`。diff は PR head のものなので、ブランチ名が同じでも手元が head と違えば（別のマシンから push して手元が古い・未 push のコミットがある・fork の同名ブランチ）、解説したコードと Edit する作業ツリーが食い違う。一致しない回は `FIX_OK=0` で修正は提案に留め、理由（HEAD が PR head と違う）をレポート冒頭に 1 行で書く。一致していても、追跡中のファイルに未コミットの変更がある回（`git status --porcelain -uno` に出力がある）は手元のコードが PR と違うので、同じく `FIX_OK=0` にし、理由に「手元に未コミットの変更がある」と書く

**ガイド非表示（`HIDE_GUIDE=1`）**: Step 1〜7 の工程は `WALKTHROUGH=1` の回と同じで、省くのは**表示とターンの区切りだけ**。精読の選抜・スレッドの組み立て・精読すべての番号と難点とレビュー観点（Step 4）・読み順の記録（Step 5）・精読ごとの読解とレビュー観点への答え・修正（Step 6）・締めの判定（Step 7）を 1 つも飛ばさない。表示しない分、利用者が解説で見るはずだったもの（入れた修正の確かめ方と副作用・何で確かめたか・持ち越した問い）は締めに集めて出す（未確認の点は、表示する回と同じく件数だけ）。各 Step の差分はその Step に書く。

**1 件ずつ進めるか（`ONE_BY_ONE`）を決める**（GitHub issue #826）: 読み合わせは、聞く問いが無い精読では止まらずに解説を続けて出す（Step 5・6）。利用者が会話か引数で「1 件ずつ」「1 つずつ止まって」のように頼んだ回だけ `ONE_BY_ONE=1` にし、概要の後と精読 1 件ごとに止まる。既定は 0。呼び出し元の質問の選択肢や手順の文にある「1 件ずつ」は、利用者の頼みとして数えない。読み合わせの途中で頼まれたら、そこから 1 にする。`HIDE_GUIDE=1` の回は、頼まれていても 0 のままにする（解説を表示しないので、止まる所が無い）。

**完了基準**: `diff_file` の実パス・`size_tier`・見出しに使う `## size` の値（`total_files` / `total_added` / `total_deleted` / `core_files` / `core_lines`）・`## files` の分類済みファイル一覧・PR/base モードの別・`WALKTHROUGH` / `HIDE_GUIDE` / `ONE_BY_ONE` / `FIX_OK` が確定している。PR モードでは `META` の `baseRefName` と `headRefOid` の実値を控えている（Step 7 の 4. で変異テストの `<ref>` を手元の `HEAD` ではなく PR head から求める。シェル変数は Bash 呼び出し間で消える）。`## size` の `total_files` が 0 なら「変更なし」で終了（呼び出し元のフローの途中なら、そう伝えて同じターンのまま呼び出し元の次の手順へ進む）。

**次は Step 1**（SKILL.md に戻り、その見出しを見る）

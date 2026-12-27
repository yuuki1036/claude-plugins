<!-- 正本依存（SSoT pin）。この Step の本文が要約している正本。正本が変わったら本ファイルへの伝播を確認して pin を書き換える。`--update-ssot-pins` は repo 全体の pin を一括で打ち直すので、全消費サイトを確認したときだけ使う -->
<!-- SSOT: code-review/references/orchestration-guide.md#0 @b6ec1020 -->
<!-- SSOT: code-review/references/orchestration-guide.md#3.5 @9ec85aa6 -->
<!-- SSOT: code-review/references/orchestration-guide.md#5 @c18992bf -->
### 3. 一括発行（組み込みを包む agent + 仕様整合 + コメント整合 + 規約整合 + 推敲）

**プロンプトテンプレートは Read しない。パスを渡して agent 自身に読ませる**（orchestration-guide.md `## 3.5`）。**パスは `${CLAUDE_PLUGIN_ROOT}` の部分だけをプラグインの実パス（この SKILL.md を Read したパスの `skills/` より手前）に置き換え、`/references/prompts/...` 以降は下に書いたまま渡す**（agent の Read は変数を展開しない。`references/` を省いて短く書き直すと agent が最初の Read に失敗し、プロンプト探しに往復を使う — #282）。`isolation: "worktree"` は使用しない。

1. **共通ブロックを書く**（仕様整合・コメント整合・規約整合・コメント推敲・Markdown 推敲のどれかを起動する回だけ）: Step 1 の `## meta` が出す `agent_ctx_file=` のパスに **Write で 1 回だけ**書き出し、各プロンプトには「まず `<agent_ctx_file>` を Read せよ」の 1 行だけを置く。**入れる項目・フォールバックの正本は orchestration-guide.md `## 3.5`「可変部の共通ブロックに入れるもの」**
   - **self-review 固有**: **PR 番号・HEAD SHA・`{{MAIN_ROOT}}` は入れない**（PR を持たず worktree も使わないので、テンプレートの worktree セットアップ節は適用外である旨を共通ブロックに明記する）
   - **`--since` の回は `delta_file=<## delta の delta_file>` を入れる**（diff 全体の `diff_file` はそのまま。読み方は reviewer-common.md「delta が主な対象」）
   - `prior_fixes:` は入れない（下の仕様整合・コメント整合・規約整合の行に、それぞれの観点の分だけインラインで渡す / #313）
2. **列挙する**: 書き出した応答（書かない回は次の `mark t1` の応答）の中で、この wave に出す Agent call を列挙する（発行直前チェックポイント / orchestration-guide.md `## 0`。列挙より後に思いついた agent は後追いせず、列挙をやり直して 1 メッセージで出し直す — #220）
3. **fleet 区間の開始マーカーを打つ**（orchestration-measurement.md `## 14`）:

   ```bash
   bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" mark t1
   ```

4. **1 つのメッセージで一括発行する**（orchestration-guide.md `## 0`。起動は常に非同期で、結果は完了通知で届く）:
   - **組み込みを包む agent（必須）**: `model: opus`・`effort: high` で 1 体起動する。プロンプトは「`${CLAUDE_PLUGIN_ROOT}/references/prompts/builtin-review.md` を Read して従う」と `args: <Step 2.3 の builtin_args の値>` の 2 行だけで、diff・仕様・Issue・共通ブロックは渡さない（組み込みが自分で差分を読む）。Step 2.3 の `builtin_target_mode` が `none` の回は起動しない
   - **仕様整合（Step 2.2 で起動すると決めた回）**: spec-compliance の reviewer を `model: opus` で起動する（引数に `--reviewer-model sonnet` があれば spec-compliance の行だけ `model: sonnet`）。effort は `high` を spawn ごとに渡す（実行時 `${CLAUDE_EFFORT}` には連動させない / orchestration-guide.md `## 5`）
     - **Read させる**: `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` と `${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/spec-compliance.md`、共通ブロック。セッションコンテキストが有効なときは `${CLAUDE_PLUGIN_ROOT}/references/prompts/session-context.md` も（confidence −30 の規約はここにある）。`pr-context-rules.md` は渡さない（self-review は PR を持たない）
     - **仕様ファイル**: delta が空の回は plan を呼ばない（Step 2.1）ので、session-context の `issue_id` の Issue ファイルと `--spec` のファイルを同じ形で添える。それ以外の回は Step 2.1 の plan の `spec_source` 行のうち `spec`（`--spec`）/ `repo-spec-touched` / `repo-spec-ref` のパスを「仕様ファイル: `<path>`（`<label>`。Read して照合元にする）」で 1 行ずつ添える（本文は転記しない）。`repo-spec-touched` には「変更した行の節を節ごと読み、同じ節の古い説明も見る」を添える
     - **担当ファイル**: diff の全ファイル（`--since` の回は delta のファイルを先に挙げる）
     - **スコープの注入**（`md-polish` と `design-review` は観点ではないので `exclude` の値から外す）:

       ```
       review focus: {{ focus or "全件" }}
       already verified (do not re-report): {{ exclude or "none" }}
       ```

     - **前回の指摘への修正**: `## prior-fixes` の行のうち観点が `spec-compliance` の行だけを（diff に入っていない直し残しは除く。Step 2 の 2.2）`prior_fixes:` としてインラインで並べる（読み方は reviewer-common.md「前回の指摘への修正」）
   - **コメント整合（Step 2.2 で起動すると決めた回）**: comment-accuracy の reviewer を `model: opus`・`effort: high` で 1 体起動する（`--reviewer-model` は効かない。替わるのは spec-compliance の行だけ）。出すのはコードとコメントの食い違い（A 系統。severity 付き）と、書いた値の読み戻し（冒頭に `[読み戻し]`。severity 付き / GitHub issue #709）で、文面の推敲（B 系統）は上のコメント推敲の agent が出す（comment-accuracy.md が文体を担当外と決めている）
     - **Read させる**: `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` と `${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-accuracy.md`、共通ブロック。`pr-context-rules.md` と `session-context.md` は渡さない（仕様と照らす観点ではない）
     - **担当ファイル**: diff の全ファイル（`--since` の回は delta のファイルを先に挙げる）。diff の外のコメントは、comment-accuracy.md の「挙動変更の波及」の手順で reviewer が自分で grep する
     - **スコープの注入**: 仕様整合と同じ 2 行（`review focus` / `already verified`）
     - **前回の指摘への修正**: `## prior-fixes` の行のうち観点が `comment-accuracy` の行だけを（diff に入っていない直し残しは除く。Step 2 の 2.2）`prior_fixes:` としてインラインで並べる
   - **規約整合（Step 2.2 で起動すると決めた回）**: claude-md-compliance の reviewer を `model: opus`・`effort: high` で 1 体起動する（`--reviewer-model` は効かない）
     - **Read させる**: `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` と `${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/claude-md-compliance.md`、共通ブロック（規約の文書のパスは共通ブロックの `rule_docs:` にある）。`pr-context-rules.md` と `session-context.md` は渡さない
     - **担当ファイル**: diff の全ファイル（`--since` の回は delta のファイルを先に挙げる）。どの規約がどのファイルに効くかは、規約の文書を読むまで決まらない
     - **スコープの注入**: 仕様整合と同じ 2 行（`review focus` / `already verified`）
     - **前回の指摘への修正**: `## prior-fixes` の行のうち観点が `claude-md-compliance` の行だけを（diff に入っていない直し残しは除く。Step 2 の 2.2）`prior_fixes:` としてインラインで並べる
   - <!-- COMMENT-POLISH: attach --> **コメント推敲（Step 2.2 で起動すると決めた回）**: 専任の agent を 1 体 `model: opus`・`effort: high` で起動し、`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md` と共通ブロックを Read させる（B 系統は Focus テンプレートではないので、reviewer の起動とは別に渡す。渡し漏れは機能の silent な不発になるため、comment-polish 連結チェックが宣言とパスの両方を Critical で検証する）。severity を付けない別枠の `## コメント推敲提案` だけを返させる
   - **Markdown 推敲の相乗り**: Step 2.2 で起動すると決めた回は、推敲 agent 1 体（`model: opus`, `effort: high`、プロンプトは `${CLAUDE_PLUGIN_ROOT}/references/prompts/md-polish.md` をパス渡し）を **この一括発行に含める**。`agents` の内訳には数えない。組み立てと結果の扱いは `md-polish-guide.md` の 2・3 節

**`--reviewer-model <opus|sonnet>` / `--reviewer-model=<opus|sonnet>`（仕様整合の reviewer のモデルの指定 / GitHub issue #674）:**

spec-compliance の reviewer を起動するモデルを指定する。既定は `opus` で、指定しない回の挙動は変わらない。値は `opus` と `sonnet` だけを受け付け、それ以外（`haiku`・フルのモデル ID・空）は command の本文のとおりレビューを始める前に止まる（`opus` で続けると、比べるつもりの腕が Opus のまま記録される）。替わるのは spec-compliance の行だけで、組み込みを包む agent・コメント推敲・Markdown 推敲は `opus` のまま起動する。effort も今と同じく spawn ごとに `high` を渡す（main と別のモデルで動く sub は session の effort を継がない）。

recall fixture で Opus と Sonnet の見逃し・誤検知・費用を比べるために足した口で、既定を替えるものではない（2026-12-11 決定）。GitHub issue #691 から替わるのは spec-compliance の行だけになり、recall fixture は仕様ソースを持たないので、fixture での比較には使えない。payload は reviewer のモデルを持たないので（sub のモデルは集合の `models.sub_distinct` だけ）、`sonnet` で回して publish した回は retro で Opus の回と分けられない。**付けるのは利用者か呼び出し元 skill の手順だけ**で、モデルが自分の判断で足さない

**回収**: 全員の結果が届くまで次へ進まない（一部の結果で写し替えを始めない／届いていない体の結果を推測で埋めない）。**回収した直後**に `bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" mark wave` を実行する（打点→`t2` = agent 非稼働が保証される synthesis 区間。後勝ちなので、下の起動し直しの後にも打つ / orchestration-measurement.md `## 14`）。

**起動する agent が 0 体の回**（delta が空で、agent に渡す前回の対象も無い）: `mark t1` と `mark wave` を続けて打つ。`## prior-fixes` に直し残しの行（4 列目がある行）があれば、先にメインが今のコードで確かめる（prior-fixes-guide.md の 1 節）。残っていて直すべき問題は通常の指摘として Step 5 へ渡し、無ければ指摘 0 件で Step 6 へ進む。payload の `builtin_review` は Step 4 の 4.4 の `no-delta` の形（`launched` は 0、`target` は `"none"`）で書く。

**包む agent の起動し直し**: 包む agent の出力の `BUILTIN_REVIEW_STATUS:` が `ok` でない（`skill-error` / `unparsed`）、`<!-- BUILTIN_REVIEW_JSON_START -->` と `<!-- BUILTIN_REVIEW_JSON_END -->` の間の JSON 配列を読めない、または agent がエラーで終わった回は、**包む agent 1 体だけを 1 回だけ**起動し直し、回収した直後にもう一度 `mark wave` を打つ。`builtin_target_mode` が `paths` で `skill-error` だった回は、args から `builtin_target` の部分を除いた値で起動し直す（target を省いた既定の範囲に落とす。複数のパスを受け付けない版への備え）。この回の Step 6 の **範囲** の行と payload の `pushed_skipped` には、Step 2.3 が `paths` の回にも出した `pushed_skipped` / `default_base_differs`（既定に落としたときの値）を使う。起動し直しても `ok` にならなければ、Step 4 の失敗の扱いに進む。仕様整合・コメント整合・規約整合・推敲の agent の失敗は起動し直さず、`missing_coverage` に記録して続行する（コメント整合の失敗は `comment-accuracy`、規約整合の失敗は `claude-md-compliance`。部分失敗耐性 / orchestration-guide.md `## 5`）

**次は Step 4**（SKILL.md に戻り、その見出しを見る）

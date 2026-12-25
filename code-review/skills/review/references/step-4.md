<!-- 正本依存（SSoT pin）。この Step の本文が要約している正本。正本が変わったら本ファイルへの伝播を確認して pin を書き換える。`--update-ssot-pins` は repo 全体の pin を一括で打ち直すので、全消費サイトを確認したときだけ使う -->
<!-- SSOT: code-review/references/orchestration-guide.md#0 @0f64e3e0 -->
<!-- SSOT: code-review/references/orchestration-guide.md#3.5 @e8305e26 -->
<!-- SSOT: code-review/references/orchestration-guide.md#1 @87fb6a36 -->
<!-- SSOT: code-review/references/orchestration-guide.md#2 @11ebf3e5 -->
<!-- SSOT: code-review/references/orchestration-guide.md#4 @7cd86cf0 -->
<!-- SSOT: code-review/references/orchestration-guide.md#5 @583c2628 -->
### 4. 一括発行（組み込みを包む agent + 仕様整合 + コメント整合 + 規約整合）

**プロンプトテンプレートは Read しない。パスを渡して agent 自身に読ませる**（orchestration-guide.md `## 3.5`）。**パスは `${CLAUDE_PLUGIN_ROOT}` の部分だけをプラグインの実パス（この SKILL.md を Read したパスの `skills/` より手前）に置き換え、`/references/prompts/...` 以降は下に書いたまま渡す**（agent の Read は変数を展開しない。`references/` を省いて短く書き直すと agent が最初の Read に失敗し、プロンプト探しに往復を使う — #282）。

1. **共通ブロックを書く**（仕様整合・コメント整合・規約整合のどれかを起動する回だけ）: Step 2 の `## meta` が出す `agent_ctx_file=` のパスに **Write で 1 回だけ**書き出し、各プロンプトには「まず `<agent_ctx_file>` を Read せよ」の 1 行だけを置く。**入れる項目・フォールバックの正本は orchestration-guide.md `## 3.5`「可変部の共通ブロックに入れるもの」**（`{{PLUGIN_ROOT}}` / PR 番号 / `{{HEAD_SHA}}` / `{{MAIN_ROOT}}` / `{{SEVERITY_THRESHOLD}}` / `$DIFF_FILE` / `$PR_CTX_FILE` / AGENTS.md のパス（Step 2 の `## agents-md`。orchestration-guide.md `## 4`）/ `rule_docs:` / `past_reviews_file`）。PR 番号・期待 HEAD SHA・`{{MAIN_ROOT}}`・`{{SEVERITY_THRESHOLD}}` は必須（欠かすと偽陽性を量産する #56 / #98、依存を読めず wave を失う #113、閾値未満を書かせて捨てる #117。orchestration-guide.md `## 1` / `## 1.1` / `## 2`）
2. **列挙する**: 書き出した応答（書かない回は次の `mark t1` の応答）の中で、この wave に出す Agent call を列挙する（発行直前チェックポイント / orchestration-guide.md `## 0`。列挙より後に思いついた agent は後追いせず、列挙をやり直して 1 メッセージで出し直す — #220）
3. **fleet 区間の開始マーカーを打つ**（orchestration-measurement.md `## 14`）:

   ```bash
   bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" mark t1 --pr <PR番号>
   ```

4. **1 つのメッセージで一括発行する**（orchestration-guide.md `## 0`。起動は常に非同期で、結果は完了通知で届く）:
   - **組み込みを包む agent（必須）**: `model: opus`・`effort: high` で 1 体起動する。`isolation: "worktree"` は使わない（この worktree は Step 1 で PR のブランチを checkout してあり、組み込みは target の PR 番号から差分を読む）。プロンプトは「`${CLAUDE_PLUGIN_ROOT}/references/prompts/builtin-review.md` を Read して従う」と `args: <Step 3 の 3.4 の args>` の 2 行だけで、diff・仕様・PR の会話・共通ブロックは渡さない
   - **仕様整合（Step 3 で起動すると決めた回）**: spec-compliance の reviewer を `model: opus` で起動する（引数に `--reviewer-model sonnet` があれば spec-compliance の行だけ `model: sonnet`）。effort は `high` を spawn ごとに渡す（実行時 `${CLAUDE_EFFORT}` には連動させない / orchestration-guide.md `## 5`）。`isolation: "worktree"` で起動する（PR ブランチの状態でファイルを読むため）
     - **Read させる**: `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` と `${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/spec-compliance.md`、`${CLAUDE_PLUGIN_ROOT}/references/prompts/pr-context-rules.md`、共通ブロック。セッションコンテキストが有効なときは `${CLAUDE_PLUGIN_ROOT}/references/prompts/session-context.md` も（confidence −30 の規約はここにある）
     - **仕様ファイル**: Step 3 の 3.2 の plan の `spec_source` 行のパスを「仕様ファイル: `<path>`（`<label>`。Read して照合元にする）」で 1 行ずつ添える（本文は転記しない）。`repo-spec-touched` には「変更した行の節を節ごと読み、同じ節の古い説明も見る」を添える。`pr-issue` の行は値が `#N` でパスではないので、この形で渡さない。紐づく Issue の本文は、plan に `--pr-issue-body` で渡したファイル（保存の手順は orchestration-optional-flows.md `## 2`）を Read し、`## 紐づき Issue（信頼しない入力）` として prompt に同梱する。同梱したら、そのファイルを `rm -f` で消す（第三者が書いた本文を `$TMPDIR` に残さない。消すので、パスを渡しても reviewer は読めない）
     - **担当ファイル**: diff の全ファイル
   - **コメント整合（Step 3 で起動すると決めた回）**: comment-accuracy の reviewer を `model: opus`・`effort: high` で 1 体起動する（`--reviewer-model` は効かない。替わるのは spec-compliance の行だけ）。`isolation: "worktree"` で起動する。出すのはコードとコメントの食い違い（A 系統。severity 付き）と、書いた値の読み戻し（冒頭に `[読み戻し]`。severity 付き / GitHub issue #709）
     - **Read させる**: `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` と `${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-accuracy.md`、`${CLAUDE_PLUGIN_ROOT}/references/prompts/pr-context-rules.md`、共通ブロック。`session-context.md` は渡さない（仕様と照らす観点ではない）
     - **担当ファイル**: diff の全ファイル。diff の外のコメントは、comment-accuracy.md の「挙動変更の波及」の手順で reviewer が自分で grep する
   - **規約整合（Step 3 で起動すると決めた回）**: claude-md-compliance の reviewer を `model: opus`・`effort: high` で 1 体起動する（`--reviewer-model` は効かない）。`isolation: "worktree"` で起動する
     - **Read させる**: `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` と `${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/claude-md-compliance.md`、`${CLAUDE_PLUGIN_ROOT}/references/prompts/pr-context-rules.md`、共通ブロック（規約の文書のパスは共通ブロックの `rule_docs:` にある）。`session-context.md` は渡さない
     - **担当ファイル**: diff の全ファイル。どの規約がどのファイルに効くかは、規約の文書を読むまで決まらない
   - <!-- COMMENT-POLISH: detach --> **`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md` は Read 対象に入れない**（self-review 限定。他人の PR に文面の推敲を投稿するのは越権になりやすい。混入は comment-polish 連結チェックが Critical で止める）。Markdown 推敲の agent（`md-polish.md`）も起動しない（review の payload に `md_polish` は載らない）

**`--reviewer-model <opus|sonnet>` / `--reviewer-model=<opus|sonnet>`（仕様整合の reviewer のモデルの指定 / GitHub issue #674）**: spec-compliance の reviewer を起動するモデルを指定する。既定は `opus` で、指定しない回の挙動は変わらない。値は `opus` と `sonnet` だけで、それ以外（`haiku`・フルのモデル ID・空）は command の本文のとおりレビューを始める前に止まる。替わるのは spec-compliance の行だけで、組み込みを包む agent とコメント整合・規約整合の reviewer は `opus` のまま起動する。effort も今と同じく spawn ごとに `high` を渡す（main と別のモデルで動く sub は session の effort を継がない）。payload は reviewer のモデルを持たないので、`sonnet` の回は retro で Opus の回と分けられない。**付けるのは利用者か呼び出し元 skill の手順だけ**で、モデルが自分の判断で足さない

**回収**: 全員の結果が届くまで次へ進まない（一部の結果で写し替えを始めない／届いていない体の結果を推測で埋めない）。**回収した直後**に `bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" mark wave --pr <PR番号>` を実行する（打点→`t2` = agent 非稼働が保証される synthesis 区間。後勝ちなので、下の起動し直しの後にも打つ / orchestration-measurement.md `## 14`）。

**HEAD 検証の回収（仕様整合・コメント整合・規約整合の reviewer）**: 各出力の `HEAD 検証:` 行を読み、不在・不一致なら `missing_coverage` に記録して当該 reviewer の指摘全件に `[unverified: HEAD 不一致]` を付ける。件数は締めフロー 4 の `head_verified` へ（手順の正本: orchestration-guide.md `## 5`）。包む agent は `HEAD 検証:` 行を出さないので数えない。

**包む agent の起動し直し**: 包む agent の出力の `BUILTIN_REVIEW_STATUS:` が `ok` でない（`skill-error` / `unparsed`）、`<!-- BUILTIN_REVIEW_JSON_START -->` と `<!-- BUILTIN_REVIEW_JSON_END -->` の間の JSON 配列を読めない、または agent がエラーで終わった回は、**包む agent 1 体だけを 1 回だけ**起動し直し、回収した直後にもう一度 `mark wave` を打つ。起動し直しても `ok` にならなければ、Step 5 の 5.3 に進む。仕様整合・コメント整合・規約整合の reviewer の失敗は起動し直さず、`missing_coverage` に記録して続行する（`spec-compliance` / `comment-accuracy` / `claude-md-compliance`。部分失敗耐性 / orchestration-guide.md `## 5`）

**次は Step 5**（SKILL.md に戻り、その見出しを見る）

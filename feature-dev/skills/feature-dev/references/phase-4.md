## Phase 4: Architecture Design

**Goal**: Design implementation approaches with different trade-offs

**Actions**:
1. Launch the N code-architect agents specified by the Phase 1.7 configuration table in parallel (single message; wait for every architect's result, as in Phase 2). Each agent receives its assigned `focus`:
   - `minimal-changes`: smallest change, maximum reuse of existing code
   - `clean-architecture`: maintainability, elegant abstractions, long-term evolvability. Pass `Module design vocabulary: ${CLAUDE_PLUGIN_ROOT}/references/module-design.md` in its prompt (the agent Reads it; do not paste the body)
   - `pragmatic-balance`: speed + quality tradeoff explicitly weighed
   - `migration-strategy`: phased migration steps with rollback points (migration tasks only)
   - `delta-proposal`: when Issue context provides existing `feature_dev_plan:` or `design=` passed a design doc — propose deltas only, do not redesign

   **Effort per spawn**: pass the Agent tool's `effort` parameter on every architect spawn, mapped from the runtime effort recorded at startup (SKILL.md「実行時の effort を控える」): `low` / `medium` / `high` → `high`, `xhigh` / `max` → `xhigh`. frontmatter の `effort: high` は session の effort より優先し、main と別のモデルで動く回は frontmatter が無くても session の effort を継がない（CC 2.1.317）。実行時の effort に連動させられるのは spawn ごとの指定だけなので、省かない。Phase 5 の `delta-proposal` と、案の作り直しで起動し直す回も同じ値を渡す

   **BDD spec injection**: Phase 1.3 で `BDD_SPEC_PATH` が設定された場合、各 architect の prompt に以下を追加する:
   - `BDD spec path: <BDD_SPEC_PATH>` — architect は冒頭でこのファイルを Read し、Feature / Scenario / Examples / 同値分割表を **authoritative requirements** として扱う
   - 設計は spec.md の AC ↔ Scenario マッピングを保つこと（架空の Scenario を増やさない、削らない）
   - Phase 3 の後も `BDD_SPEC_FINDINGS` が非空なら、`BDD spec open findings:` ブロックとして**全件**（位置 / 内容 / Phase 3 での利用者の回答か「未決」）を続ける。spec のこの箇所は穴が残ったままなので、architect が推測で埋めないようにする。4. の案の作り直しと Phase 5 の `delta-proposal` にも同じブロックを渡す
   - 詳細は `agents/code-architect.md` の "BDD Spec Injection" セクション

   **Exploration results injection**: Phase 2 で `EXPLORATION_PATH` を書いた回は、各 architect の prompt に `Exploration results: <EXPLORATION_PATH>` の 1 行を追加する。本文は prompt に貼らず、architect 自身に Read させる（BDD spec と同じ渡し方）。explorer が 0 体の回（Phase 2 を skip した回）は何も渡さない — 前の run のファイルが残っていても渡さない。詳細は `agents/code-architect.md` の "Exploration Results Injection" セクション

   **Required docs injection**: Phase 1.8 で `REQUIRED_DOCS` が非空の場合、各 architect の prompt に `Required Docs:` ブロックとして**全件**（パス / 節 / 当てはまった種別）を列挙する。architect 自身に Read させる。一部だけ選んで渡さない。詳細は `agents/code-architect.md` の "Required Docs Injection" セクション

   **Vault knowledge injection**: Phase 1.6 で `VAULT_KNOWLEDGE` が非空の場合、各 architect の prompt に以下を追加する:
   - `Vault Knowledge:` ブロックとして関連知見（`path` / `title` / `excerpt`）を列挙する
   - これは **別プロジェクト横断の参考知見 (advisory)** であり、BDD spec のような authoritative requirement ではない。現コードベースのパターンと矛盾する場合は **現コードベースを優先** する
   - 関連する過去の落とし穴があれば設計の Critical Details に反映させ、採用した知見は出典 (`title`) を明記させる
   - 詳細は `agents/code-architect.md` の "Vault Knowledge Injection" セクション

   **Library docs injection**: 新規・変更で外部ライブラリの利用が含まれる場合、architect を起動する**前に**、メインコンテキストが context7 で仕様を引き、結果を `LIBRARY_DOCS` として持つ。使うのは MCP ツールの `resolve-library-id` → `query-docs`（deferred なら ToolSearch で `context7` を探して読み込む）:
   - 引くのは公開されているライブラリの、設計を左右する点（使う API・廃止や破壊的変更・推奨パターン）だけ。社内 scope や private registry のパッケージは引かない（名前が外部のサービスに送られる）。query にも業務のコードや固有名詞を書かない
   - プロジェクトが使っている版（manifest / lockfile。新しく入れるライブラリは入れる予定の版）を確かめ、その版を指定して引く。指定した版が無いと近い版の文書が返るので、実際に返った版を控える
   - `LIBRARY_DOCS` が非空なら、各 architect の prompt に `Library Docs:` ブロックとして要点（ライブラリ名と、返った文書の版 / 確かめた仕様 / 出典）を列挙する。プロジェクトの版と違えば、それも書く。文書の本文は貼らない
   - 必要なライブラリは起動の前にまとめて引き、同じ内容を引き直さない。fallback の単体起動・4. の案の作り直し・Phase 5 の `delta-proposal` にも同じ `LIBRARY_DOCS` を渡す。作り直しと `delta-proposal` で、まだ引いていないライブラリ・版・API が要るようになったら、起動の前にその分だけ引いて足す
   - 引けなかったライブラリ（社内のパッケージ・該当する文書が無い・エラー）は、名前を挙げて「未確認」と書き、引けた分と一緒に渡す。context7 が無い・使う権限が拒否された・1 つも引けなかった回は、`LIBRARY_DOCS=""` として何も渡さない。どちらも理由を 1 行 notify し、止まらずに進む
   - 詳細は `agents/code-architect.md` の "Library Docs Injection" セクション

2. Review all approaches and form your opinion on which fits best for this specific task。案の Critical Details に未確認のライブラリの仕様があれば、上の Library docs injection の決まりに従ってメインコンテキストが確かめ、結果を `LIBRARY_DOCS` に足す。結果で案が成り立たなくなれば、3. の提示にそう書いて推奨から外す。確かめられなければ、3. の提示に未確認として出す（Phase 7 の申し送りにも出す）
3. Present to user: brief summary of each approach, trade-offs comparison (include **depth / locality / seam placement** per approach — the axes in `${CLAUDE_PLUGIN_ROOT}/references/module-design.md`), **your recommendation with reasoning**, concrete implementation differences
4. **Ask user which approach they prefer**。案の作り直しを求められて architect を起動し直すときも、1. と同じ注入（`BDD spec open findings:`・`Exploration results:`・`Library Docs:` を含む）で起動する

**Partial failure tolerance**: If individual architects fail and at least 1 succeeded, continue with the successful results. If all architects failed, fall back to a single architect invocation with `minimal-changes` focus before surfacing the issue.

**探索結果の作業ファイルを消す**: 4. で案が決まったら（Partial failure tolerance の fallback の単体起動と、4. の回答で案の作り直しを求められて architect を起動し直した回を含め、この phase の architect がすべて結果を返してから）、explorer の体数によらず `bash "${CLAUDE_PLUGIN_ROOT}/scripts/exploration-file.sh" clear` を実行する。読むのはこの phase の architect だけで、残すと未追跡ファイルとして Phase 5.5 の判定と Phase 7 のコミットに入りうる（phase-2.md の 3.）。explorer が 0 体の回も、中断した前の run の残りを消すために実行する

**次は Phase 4.5**（SKILL.md に戻り、その見出しの入口の条件を見る）

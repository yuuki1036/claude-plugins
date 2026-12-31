## Phase 1.4: BDD Spec Evaluation (bdd-spec:evaluate-spec handoff)

**Goal**: `BDD_SPEC_PATH` の spec.md（Phase 1.3 で生成したものか、利用者が `spec=<path>` で渡したもの）を architect の入力にする前に品質ゲート（網羅性・トレーサビリティ）を通す。穴のある spec を真実として渡すと穴が実装に伝播するため、安いオラクルを実装前に挟む。

- Phase 1.3 で `BDD_SPEC_AVAILABLE=0` だった（bdd-spec が無効で、`spec=<path>` を渡された回）→ 評価できない。「渡された spec は評価していない（bdd-spec が無効）」と 1 行伝えて Phase 1.5 へ
- それ以外 → `${CLAUDE_PLUGIN_ROOT}/references/plugin-handoffs.md` の「Phase 1.4」を読み、その手順（`bdd-spec:evaluate-spec --embed` 呼び出し → 🔴 critical があれば、この回に生成した spec は自分で直して 1 回だけ再評価する。利用者が渡した spec は書き換えない。🟡 以下は情報提示のみ → fallback）に従う。**ここでは利用者に聞かない**

**Output**: `BDD_SPEC_FINDINGS=<spec に残った 🔴 の一覧>` または `""`。Phase 3 で利用者に聞く候補になり、その後も spec に残るものを Phase 4 の architect に渡す

**次は Phase 1.5**（SKILL.md に戻り、その見出しの入口の条件を見る）

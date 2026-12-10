### 4.5 Adaptive deepening: Round 2（起動しない / #655）

**起動しない（2026-12-10 決定 / #655）。** agent を起動せず、`mark wave` も打たない。publish の `agents.round2` には 0 を書く。reviewer の `## unmet_information` は回収しない（`## 総括` の「未確認」の記載が唯一の可視化）。userConfig `enable_adaptive_rounds` は廃止した。旧手順と廃止の理由は `${CLAUDE_PLUGIN_ROOT}/references/design-notes/orchestration-rationale.md` の「Round 2（廃止）」（実行時には読まない）。

**次は Step 4.8**（SKILL.md に戻り、その見出しを見る）

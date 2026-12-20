#!/usr/bin/env python3
"""doc-freshness の hook スクリプトの回帰テスト.

この 2 本は**毎セッション / 毎編集で鳴りうる**ので、誤発火のコストが特に高い
（「⚠️ が出たときだけ行動する」契約が壊れると、既存の全警告の信頼度が落ちる）。

- `frontmatter-guard.sh` — 対象 prefix 配下の .md だけを見る。プラグイン内部 doc は
  .claude/rules/skills.md の規約で frontmatter 対象外なので、**そこで鳴らないこと**が仕様
- `stale-check.sh` — opt-in。config が無ければ**何もしない**。閾値は phase 別で、
  境界（ちょうど閾値なら鳴らない / 1 日超えたら鳴る）を両側から測る

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import datetime
import json
import unittest
from pathlib import Path

from hook_harness import HookTestCase, TempGitRepo


def days_ago(n: int) -> str:
    return (datetime.date.today() - datetime.timedelta(days=n)).isoformat()


class FrontmatterGuardTest(HookTestCase):
    PLUGIN = "doc-freshness"
    SCRIPT = "hooks/scripts/frontmatter-guard.sh"

    def payload(self, path: Path, tool: str = "Edit") -> dict:
        return {"tool_name": tool, "tool_input": {"file_path": str(path)}}

    def _doc(self, root: Path, rel: str, body: str) -> Path:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)
        return p

    def _run(self, root: Path, p: Path, tool: str = "Edit"):
        return self.run_hook(self.payload(p, tool), cwd=root,
                             env_extra={"CLAUDE_PROJECT_DIR": str(root)})

    def test_fires_when_frontmatter_missing(self):
        with TempGitRepo() as root:
            p = self._doc(root, ".claude/designs/x.md", "# 設計\n\n本文\n")
            self.assertFired(self._run(root, p), "frontmatter")

    def test_fires_when_only_one_key_missing(self):
        with TempGitRepo() as root:
            p = self._doc(root, ".claude/adr/y.md", "---\nphase: current\n---\n\n本文\n")
            res = self._run(root, p)
            self.assertFired(res, "last-validated")
            self.assertNotIn("phase", res.context.split("不足しています:")[1].split("。")[0])

    def test_silent_when_both_keys_present(self):
        with TempGitRepo() as root:
            p = self._doc(root, ".claude/designs/z.md",
                          f"---\nlast-validated: {days_ago(0)}\nphase: current\n---\n\n本文\n")
            self.assertSilent(self._run(root, p))

    def test_silent_outside_target_prefixes(self):
        """**プラグイン内部 doc で鳴らない**（.claude/rules/skills.md の規約で frontmatter 対象外）."""
        for rel in ("code-review/skills/review/SKILL.md", "README.md",
                    "docs/pipeline-design.md", ".claude/notes/memo.md"):
            with self.subTest(rel=rel), TempGitRepo() as root:
                p = self._doc(root, rel, "# 見出し\n")
                self.assertSilent(self._run(root, p), rel)

    def test_silent_for_non_markdown(self):
        with TempGitRepo() as root:
            p = self._doc(root, ".claude/designs/x.json", "{}")
            self.assertSilent(self._run(root, p))

    def test_silent_for_non_edit_tool(self):
        with TempGitRepo() as root:
            p = self._doc(root, ".claude/designs/x.md", "# 見出し\n")
            for tool in ("Bash", "Read", "Glob"):
                with self.subTest(tool=tool):
                    self.assertSilent(self._run(root, p, tool=tool))

    def test_config_can_disable(self):
        with TempGitRepo() as root:
            (root / ".claude").mkdir(exist_ok=True)
            (root / ".claude" / "doc-freshness.json").write_text(
                json.dumps({"postToolUseCheck": False}))
            p = self._doc(root, ".claude/designs/x.md", "# 見出し\n")
            self.assertSilent(self._run(root, p))

    def test_config_can_override_targets(self):
        with TempGitRepo() as root:
            (root / ".claude").mkdir(exist_ok=True)
            (root / ".claude" / "doc-freshness.json").write_text(
                json.dumps({"hookTargets": ["docs/"]}))
            self.assertFired(self._run(root, self._doc(root, "docs/a.md", "# a\n")))
            self.assertSilent(self._run(root, self._doc(root, ".claude/designs/b.md", "# b\n")))

    # --- `jq` が引けない環境（GitHub issue #181）--------------------------
    def _run_without_jq(self, root: Path, p: Path):
        return self.run_hook(self.payload(p), cwd=root,
                             env_extra={"CLAUDE_PROJECT_DIR": str(root),
                                        "PATH": self.path_with_only()})

    def test_opt_out_is_honored_without_jq(self):
        """`jq` が無くても `postToolUseCheck: false` は効く.

        以前は設定の読み込み全体を `jq` の有無で囲っていたため、opt-out が**無言で
        無視されて既定のまま動き続けた**（利用者は止めたつもりで警告が出続ける）。
        """
        with TempGitRepo() as root:
            (root / ".claude").mkdir(exist_ok=True)
            (root / ".claude" / "doc-freshness.json").write_text(
                json.dumps({"postToolUseCheck": False}))
            p = self._doc(root, ".claude/designs/x.md", "# 見出し\n")
            self.assertSilent(self._run_without_jq(root, p))

    def test_configured_targets_are_not_ignored_without_jq(self):
        """`hookTargets` を読めないときは既定の広い対象で走らせない.

        利用者が対象を絞っているのに既定で警告するのは誤警告そのもので、
        「⚠️ が出たときだけ行動する」契約を壊す。
        """
        with TempGitRepo() as root:
            (root / ".claude").mkdir(exist_ok=True)
            (root / ".claude" / "doc-freshness.json").write_text(
                json.dumps({"hookTargets": ["docs/"]}))
            p = self._doc(root, ".claude/designs/x.md", "# 見出し\n")
            self.assertSilent(self._run_without_jq(root, p))

    def test_without_a_config_the_defaults_still_apply_without_jq(self):
        """設定ファイルが無ければ従来どおり既定で走る（倒しすぎの禁止）."""
        with TempGitRepo() as root:
            p = self._doc(root, ".claude/designs/x.md", "# 見出し\n")
            self.assertFired(self._run_without_jq(root, p), "frontmatter")

    def test_missing_file_is_silent(self):
        with TempGitRepo() as root:
            self.assertSilent(self._run(root, root / ".claude/designs/none.md"))

    def test_malformed_input_is_silent(self):
        self.assertSilent(self.run_hook({}))

    def test_never_blocks(self):
        with TempGitRepo() as root:
            p = self._doc(root, ".claude/designs/x.md", "# 見出し\n")
            self.assertNotEqual(self._run(root, p).returncode, 2)


class StaleCheckTest(HookTestCase):
    PLUGIN = "doc-freshness"
    SCRIPT = "hooks/scripts/stale-check.sh"

    def _setup(self, root: Path, config: dict | None):
        (root / ".claude").mkdir(exist_ok=True)
        if config is not None:
            (root / ".claude" / "doc-freshness.json").write_text(json.dumps(config))

    def _doc(self, root: Path, rel: str, *, validated: str | None, phase: str = "current",
             append_only: bool = False) -> Path:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        fm = ["---"]
        if validated:
            fm.append(f"last-validated: {validated}")
        fm.append(f"phase: {phase}")
        if append_only:
            fm.append("append_only: true")
        fm += ["---", "", "本文", ""]
        p.write_text("\n".join(fm))
        return p

    def _run(self, root: Path, **extra):
        return self.run_hook({"hook_event_name": "SessionStart", **extra}, cwd=root,
                             env_extra={"CLAUDE_PROJECT_DIR": str(root)})

    # --- compaction（GitHub issue #543）---
    def _stale_root(self, root: Path):
        self._setup(root, {"sessionStartCheck": True, "thresholds": {"current": 1}})
        self._doc(root, ".claude/designs/old.md", validated=days_ago(99))

    def test_subagent_compaction_is_silent(self):
        """sub の compaction でも agent_id 付きで走る。main 向けの一覧を sub に入れない."""
        with TempGitRepo() as root:
            self._stale_root(root)
            res = self._run(root, source="compact", agent_id="a1b2", agent_type="Explore")
            self.assertSilent(res)
            self.assertEqual(res.returncode, 0)
            self.assertNotIn("Unexpected", res.stderr)
            self.assertIn(":NotFound] subagent compaction", res.stderr,
                          "agent_id の判定で黙った（opt-in や source の判定ではない）")

    def test_subagent_startup_is_silent(self):
        """agent_id の判定は source に依らない."""
        with TempGitRepo() as root:
            self._stale_root(root)
            res = self._run(root, source="startup", agent_id="a1b2")
            self.assertSilent(res)
            self.assertIn(":NotFound] subagent compaction", res.stderr)

    def test_main_compaction_is_silent(self):
        """compaction の後には出し直さない."""
        with TempGitRepo() as root:
            self._stale_root(root)
            res = self._run(root, source="compact")
            self.assertSilent(res)
            self.assertNotIn("Unexpected", res.stderr)
            self.assertIn(":Validation] compaction", res.stderr, "source の判定で黙った")

    def test_non_compact_sources_still_fire(self):
        for source in ("startup", "resume", "clear"):
            with self.subTest(source=source), TempGitRepo() as root:
                self._stale_root(root)
                self.assertFired(self._run(root, source=source), "stale")

    def test_empty_agent_id_still_fires(self):
        with TempGitRepo() as root:
            self._stale_root(root)
            self.assertFired(self._run(root, source="startup", agent_id=""), "stale")

    def test_agent_id_and_compact_only_in_text_still_fire(self):
        """本文に字面として出る agent_id / source（JSON では \\" にエスケープされる・入れ子）では黙らない."""
        with TempGitRepo() as root:
            self._stale_root(root)
            res = self._run(root, source="startup", note='"agent_id": "x"',
                            nested={"source": "compact"})
            self.assertFired(res, "stale")

    # --- opt-in（既定で鳴らないことが第一の仕様） ---
    def test_silent_without_config(self):
        with TempGitRepo() as root:
            self._doc(root, ".claude/designs/old.md", validated=days_ago(999))
            self.assertSilent(self._run(root))

    def test_silent_when_not_opted_in(self):
        with TempGitRepo() as root:
            self._setup(root, {"sessionStartCheck": False})
            self._doc(root, ".claude/designs/old.md", validated=days_ago(999))
            self.assertSilent(self._run(root))

    # --- 閾値の境界 ---
    def test_current_threshold_boundary(self):
        with TempGitRepo() as root:
            self._setup(root, {"sessionStartCheck": True, "thresholds": {"current": 60}})
            self._doc(root, ".claude/designs/a.md", validated=days_ago(60))
            self.assertSilent(self._run(root), "60 日ちょうどは stale でない")
            self._doc(root, ".claude/designs/a.md", validated=days_ago(61))
            self.assertFired(self._run(root), "stale")

    def test_target_phase_uses_its_own_threshold(self):
        with TempGitRepo() as root:
            self._setup(root, {"sessionStartCheck": True,
                               "thresholds": {"current": 60, "target": 15}})
            self._doc(root, ".claude/designs/t.md", validated=days_ago(20), phase="target")
            self.assertFired(self._run(root), "20日 > 15日")

    def test_age_is_a_whole_number_of_days_regardless_of_the_time_of_day(self):
        """**日数は実行時刻で揺れない。**

        BSD `date -j -f "%Y-%m-%d"` は指定の無い時刻フィールドに現在時刻を埋めるので、
        両辺を日境界に揃えないと「20 日 − 数秒」が切り捨てで 19 日になる（実測で
        境界テストが実行時刻によって落ちた）。閾値ぴったりの日数で 2 回測って固定する。
        """
        for _ in range(2):
            with TempGitRepo() as root:
                self._setup(root, {"sessionStartCheck": True, "thresholds": {"current": 30}})
                self._doc(root, ".claude/designs/a.md", validated=days_ago(30))
                self.assertSilent(self._run(root), "30 日ちょうどは stale でない")
                self._doc(root, ".claude/designs/a.md", validated=days_ago(31))
                self.assertFired(self._run(root), "31日 > 30日")

    def test_phase_missing_is_treated_as_current(self):
        with TempGitRepo() as root:
            self._setup(root, {"sessionStartCheck": True, "thresholds": {"current": 10}})
            p = root / ".claude/designs/n.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"---\nlast-validated: {days_ago(30)}\n---\n\n本文\n")
            self.assertFired(self._run(root))

    # --- 免除 ---
    def test_append_only_is_exempt(self):
        with TempGitRepo() as root:
            self._setup(root, {"sessionStartCheck": True, "thresholds": {"current": 1}})
            self._doc(root, ".claude/adr/a.md", validated=days_ago(999), append_only=True)
            self.assertSilent(self._run(root))

    def test_superseded_phase_is_exempt(self):
        with TempGitRepo() as root:
            self._setup(root, {"sessionStartCheck": True, "thresholds": {"current": 1}})
            self._doc(root, ".claude/designs/s.md", validated=days_ago(999), phase="superseded")
            self.assertSilent(self._run(root))

    def test_missing_last_validated_is_left_to_frontmatter_guard(self):
        with TempGitRepo() as root:
            self._setup(root, {"sessionStartCheck": True, "thresholds": {"current": 1}})
            self._doc(root, ".claude/designs/m.md", validated=None)
            self.assertSilent(self._run(root))

    def test_no_frontmatter_is_left_to_frontmatter_guard(self):
        with TempGitRepo() as root:
            self._setup(root, {"sessionStartCheck": True, "thresholds": {"current": 1}})
            p = root / ".claude/designs/x.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("# 見出しだけ\n")
            self.assertSilent(self._run(root))

    def test_counts_multiple_stale_docs(self):
        with TempGitRepo() as root:
            self._setup(root, {"sessionStartCheck": True, "thresholds": {"current": 1}})
            for i in range(3):
                self._doc(root, f".claude/designs/d{i}.md", validated=days_ago(99))
            self.assertFired(self._run(root), "3 件")

    def test_lists_only_the_five_most_overdue(self):
        """件数が増えても通知に並べるのは閾値を超えた日数の多い 5 件まで。残りは件数だけ出す（GitHub issue #694）."""
        with TempGitRepo() as root:
            self._setup(root, {"sessionStartCheck": True, "thresholds": {"current": 1}})
            for i in range(7):
                self._doc(root, f".claude/designs/d{i}.md", validated=days_ago(10 + i))
            res = self._run(root)
            self.assertFired(res, "7 件")
            ctx = res.context
            listed = [f"d{i}.md" for i in range(7) if f"d{i}.md" in ctx]
            self.assertEqual(listed, [f"d{i}.md" for i in range(2, 7)], "超えた日数の多い 5 件だけを並べる")
            self.assertLess(ctx.index("d6.md"), ctx.index("d2.md"), "超えた日数の多い順に並べる")
            self.assertIn("ほか 2 件", ctx)

    def test_target_doc_far_over_its_short_threshold_is_not_cut(self):
        """経過日数でなく閾値を超えた日数で選ぶ。閾値の短い target の doc が、経過日数の長い current の doc に押し出されない."""
        with TempGitRepo() as root:
            self._setup(root, {"sessionStartCheck": True, "thresholds": {"current": 60, "target": 15}})
            for i in range(5):
                self._doc(root, f".claude/designs/c{i}.md", validated=days_ago(61 + i))
            self._doc(root, ".claude/designs/t.md", validated=days_ago(50), phase="target")
            ctx = self._run(root).context
            self.assertIn("t.md", ctx, "35 日超えの target を並べる")
            self.assertNotIn("c0.md", ctx, "1 日超えの current が切られる")
            self.assertIn("ほか 1 件", ctx)

    def test_five_or_fewer_are_all_listed_without_the_rest_line(self):
        with TempGitRepo() as root:
            self._setup(root, {"sessionStartCheck": True, "thresholds": {"current": 1}})
            for i in range(5):
                self._doc(root, f".claude/designs/d{i}.md", validated=days_ago(10 + i))
            ctx = self._run(root).context
            self.assertTrue(all(f"d{i}.md" in ctx for i in range(5)))
            self.assertNotIn("ほか", ctx)

    def test_broken_config_falls_back_to_defaults(self):
        """config が壊れていても走査が止まらない（既定閾値に倒す）."""
        with TempGitRepo() as root:
            (root / ".claude").mkdir(exist_ok=True)
            (root / ".claude" / "doc-freshness.json").write_text("{ 壊れている")
            self._doc(root, ".claude/designs/a.md", validated=days_ago(999))
            res = self._run(root)
            self.assertNotEqual(res.returncode, 2)

    def test_missing_target_dirs_do_not_crash(self):
        with TempGitRepo() as root:
            self._setup(root, {"sessionStartCheck": True})
            self.assertSilent(self._run(root))


if __name__ == "__main__":
    unittest.main()

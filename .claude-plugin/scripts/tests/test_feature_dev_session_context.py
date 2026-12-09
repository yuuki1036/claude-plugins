#!/usr/bin/env python3
"""feature-dev の scripts/session-context.sh — 作業モードを session-context に書く（GitHub issue #574）.

issue-workflow の issue-band mod は session-context の `work_mode` を読んで帯に作業モードを出す。
`/feature-dev` を直接起動した回はこのスクリプトだけが書く。壊れ方は 2 つ: start が書いた issue_id と本文を
消す（帯から Issue が消える）、gitignore されていない repo にファイルを作る（未追跡のファイルがコミットに入る）。
**書かない条件を厚く**書く。

実行:
  python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from git_env import scrub

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "feature-dev" / "scripts" / "session-context.sh"

START_WRITTEN = """---
shared_state_type: session
producer: issue-workflow
consumers: [code-review, issue-workflow]
schema_version: 1
last_updated: 2026-01-01T00:00:00+09:00
branch: feat/x
issue_id: CP-1
work_mode: self
---
# セッションコンテキスト

## Issue サマリー
本文
"""


class SessionContextTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "repo"
        self.root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")
        (self.root / ".gitignore").write_text(".claude/session-context.md\n")
        self.git("add", ".gitignore")
        self.git("commit", "-qm", "init")
        self.git("checkout", "-qb", "feat/x")
        self.file = self.root / ".claude" / "session-context.md"

    def git(self, *args: str) -> str:
        res = subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True, env=scrub())
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def run_script(self, cwd: Path | None = None) -> str:
        res = subprocess.run(["bash", str(SCRIPT)], cwd=cwd or self.root, capture_output=True, text=True, env=scrub())
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stderr, "")
        return res.stdout.strip()

    def frontmatter(self) -> dict[str, str]:
        lines = self.file.read_text(encoding="utf-8").split("\n")
        end = lines.index("---", 1)
        return dict(line.split(": ", 1) for line in lines[1:end])

    def test_creates_the_minimal_form_without_an_issue_id(self):
        self.assertEqual(self.run_script(), "session_context=created")
        fm = self.frontmatter()
        self.assertEqual(
            {k: fm[k] for k in ("shared_state_type", "producer", "consumers", "schema_version", "branch", "work_mode")},
            {"shared_state_type": "session", "producer": "feature-dev", "consumers": "[code-review, issue-workflow]",
             "schema_version": "1", "branch": "feat/x", "work_mode": "feature-dev"})
        self.assertNotIn("issue_id", fm)
        self.assertRegex(fm["last_updated"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(self.git("status", "--porcelain"), "", "gitignore された場所にだけ書く")

    def test_from_a_subdirectory_writes_at_the_top(self):
        sub = self.root / "src"
        sub.mkdir()
        self.assertEqual(self.run_script(cwd=sub), "session_context=created")
        self.assertTrue(self.file.is_file())
        self.assertFalse((sub / ".claude").exists())

    def test_does_not_create_where_it_is_not_ignored(self):
        (self.root / ".gitignore").write_text("other\n")
        self.assertEqual(self.run_script(), "session_context=skipped:not-ignored")
        self.assertFalse(self.file.exists())

    def test_does_not_create_on_a_detached_head(self):
        self.git("checkout", "-q", "--detach")
        self.assertEqual(self.run_script(), "session_context=skipped:detached-head")
        self.assertFalse(self.file.exists())

    def test_does_not_create_on_the_default_branch(self):
        # origin/HEAD が無ければ main / master を既定とみなす。origin/HEAD があればそれが指すブランチだけ
        self.git("checkout", "-q", "main")
        self.assertEqual(self.run_script(), "session_context=skipped:default-branch")
        self.assertFalse(self.file.exists())
        self.git("checkout", "-qb", "trunk")
        self.assertEqual(self.run_script(), "session_context=created")
        self.file.unlink()
        self.git("update-ref", "refs/remotes/origin/trunk", "HEAD")
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
        self.assertEqual(self.run_script(), "session_context=skipped:default-branch")
        self.git("checkout", "-q", "main")
        self.assertEqual(self.run_script(), "session_context=created")

    def test_updates_an_existing_one_on_the_default_branch(self):
        self.git("checkout", "-q", "main")
        self.file.parent.mkdir()
        self.file.write_text(START_WRITTEN.replace("branch: feat/x", "branch: main"))
        self.assertEqual(self.run_script(), "session_context=updated")

    def test_outside_git_is_skipped(self):
        outside = self.root.parent / "plain"
        outside.mkdir()
        self.assertEqual(self.run_script(cwd=outside), "session_context=skipped:not-a-git-repo")

    def test_updates_only_the_mode_and_keeps_the_issue_and_body(self):
        self.file.parent.mkdir()
        self.file.write_text(START_WRITTEN, encoding="utf-8")
        self.assertEqual(self.run_script(), "session_context=updated")
        got = self.file.read_text(encoding="utf-8")
        expected = START_WRITTEN.replace("work_mode: self", "work_mode: feature-dev")
        # last_updated の行だけが違う
        self.assertEqual([l for l in got.split("\n") if not l.startswith("last_updated:")],
                         [l for l in expected.split("\n") if not l.startswith("last_updated:")])
        self.assertNotEqual(self.frontmatter()["last_updated"], "2026-01-01T00:00:00+09:00")
        self.assertEqual(sum(l.startswith("last_updated:") for l in got.split("\n")), 1, "書き換えて、足さない")

    def test_adds_last_updated_inside_the_frontmatter_when_missing(self):
        self.file.parent.mkdir()
        self.file.write_text(START_WRITTEN.replace("last_updated: 2026-01-01T00:00:00+09:00\n", ""), encoding="utf-8")
        self.assertEqual(self.run_script(), "session_context=updated")
        self.assertRegex(self.frontmatter()["last_updated"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_adds_the_mode_inside_the_frontmatter_when_missing(self):
        self.file.parent.mkdir()
        self.file.write_text(START_WRITTEN.replace("work_mode: self\n", ""), encoding="utf-8")
        self.assertEqual(self.run_script(), "session_context=updated")
        fm = self.frontmatter()
        self.assertEqual((fm["work_mode"], fm["issue_id"]), ("feature-dev", "CP-1"))
        self.assertIn("## Issue サマリー\n本文\n", self.file.read_text(encoding="utf-8"))

    def test_already_feature_dev_is_left_byte_for_byte(self):
        self.file.parent.mkdir()
        text = START_WRITTEN.replace("work_mode: self", "work_mode: feature-dev  # start が書いた")
        self.file.write_text(text, encoding="utf-8")
        self.assertEqual(self.run_script(), "session_context=unchanged")
        self.assertEqual(self.file.read_text(encoding="utf-8"), text)

    def test_another_branch_or_no_frontmatter_is_replaced_by_the_minimal_form(self):
        self.file.parent.mkdir()
        # 3 つ目: 先頭が `---` でなければ、後ろの `---` までを frontmatter とみなさない
        for text in (START_WRITTEN.replace("branch: feat/x", "branch: feat/old"), "# frontmatter が無い\n",
                     "# 見出し\nbranch: feat/x\nissue_id: CP-1\n---\n"):
            with self.subTest(text=text[:20]):
                self.file.write_text(text, encoding="utf-8")
                self.assertEqual(self.run_script(), "session_context=created")
                fm = self.frontmatter()
                self.assertEqual((fm["branch"], fm["work_mode"]), ("feat/x", "feature-dev"))
                self.assertNotIn("issue_id", fm)

    def test_another_branch_is_not_replaced_where_it_is_not_ignored(self):
        self.file.parent.mkdir()
        text = START_WRITTEN.replace("branch: feat/x", "branch: feat/old")
        self.file.write_text(text, encoding="utf-8")
        (self.root / ".gitignore").write_text("other\n")
        self.assertEqual(self.run_script(), "session_context=skipped:not-ignored")
        self.assertEqual(self.file.read_text(encoding="utf-8"), text)


if __name__ == "__main__":
    unittest.main()

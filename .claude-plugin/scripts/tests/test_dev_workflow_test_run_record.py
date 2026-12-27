"""dev-workflow の test-run-record.sh（自動テストを走らせた記録）のテスト（GitHub issue #685）."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from git_env import scrub

SCRIPT = Path(__file__).resolve().parents[3] / "dev-workflow" / "scripts" / "test-run-record.sh"


class TestRunRecordTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve() / "repo"
        self.root.mkdir()
        self.git("init", "-q", "-b", "feat/x")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@example.com")
        (self.root / "src").mkdir()
        (self.root / "a.txt").write_text("1\n")
        (self.root / "src" / "b.txt").write_text("1\n")
        self.git("add", ".")
        self.git("commit", "-qm", "init")
        self.out = self.root / ".git" / "claude-test-run.json"

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, env=scrub(), capture_output=True, text=True,
                              check=True).stdout

    def run_script(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(SCRIPT), *args], cwd=cwd or self.root, env=scrub(),
                              capture_output=True, text=True)

    def tree(self, cwd: Path | None = None) -> str:
        r = self.run_script("tree", cwd=cwd)
        self.assertEqual(r.returncode, 0, r.stderr)
        branch, tree = r.stdout.splitlines()
        self.assertEqual(branch, self.git("rev-parse", "--abbrev-ref", "HEAD").strip())
        return tree

    def record(self, result: str, *pairs: str, branch: str = "feat/x", tree: str = "a" * 40) -> list[tuple[str, str]]:
        r = self.run_script("record", branch, tree, result, *pairs)
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        self.assertEqual([p.name for p in self.out.parent.glob("claude-test-run*")], ["claude-test-run.json"])
        return [(x["tool"], x["result"]) for x in json.loads(self.out.read_text(encoding="utf-8"))["runs"]]

    def test_tree_is_the_whole_worktree_with_untracked_files_and_leaves_nothing(self):
        self.assertEqual(self.tree(), self.git("rev-parse", "HEAD^{tree}").strip())
        (self.root / ".gitignore").write_text("*.log\n")
        (self.root / "x.log").write_text("無視するファイル\n")
        (self.root / "a.txt").write_text("2\n")
        (self.root / "new.txt").write_text("x\n")
        before = self.git("count-objects")
        got = self.tree(cwd=self.root / "src")
        self.assertEqual(self.git("status", "--porcelain"), " M a.txt\n?? .gitignore\n?? new.txt\n", "本物の index を書き換えない")
        self.assertEqual(self.git("count-objects"), before, "未追跡のファイルの中身を object に残さない")
        self.assertEqual(list(self.out.parent.glob("claude-test-run*")), [])
        (self.root / "new.txt").write_text("y\n")
        self.assertNotEqual(self.tree(), got, "未追跡のファイルの書き換えを見落とさない")
        (self.root / "new.txt").write_text("x\n")
        self.git("add", ".")
        self.git("commit", "-qm", "b")
        self.assertEqual(got, self.git("rev-parse", "HEAD^{tree}").strip())
        self.assertEqual(self.tree(), got, "中身を変えずにコミットしただけなら同じ")

    def test_tree_ignores_plugin_state_large_dumps_and_nested_repos(self):
        before = self.tree()
        for d in (self.root / ".claude", self.root / "src" / ".claude"):
            (d / "verification").mkdir(parents=True)
            for name in (".ui-verify-pending", "events.jsonl", "session-context.md", "verification/x.md"):
                (d / name).write_text("x\n")
        with (self.root / "dump.bin").open("wb") as f:
            f.truncate(10_000_001)
        nested = self.root / "nested"
        nested.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=nested, env=scrub(), check=True)
        (nested / "c.txt").write_text("1\n")
        self.assertEqual(self.tree(), before)
        (self.root / ".claude" / "settings.json").write_text("{}\n")
        self.assertNotEqual(self.tree(), before, "設定やルールなど、状態でないファイルは数える")

    def test_tree_counts_an_untracked_file_of_exactly_the_limit(self):
        """数えないのは 10 MB を超えたファイルだけで、ちょうど 10 MB なら数える."""
        before = self.tree()
        with (self.root / "data.bin").open("wb") as f:
            f.truncate(10_000_000)
        self.assertNotEqual(self.tree(), before)

    def test_tree_removes_what_a_killed_run_left(self):
        old, new = (self.out.parent / f"claude-test-run.{s}" for s in ("aaaaaa", "bbbbbb"))
        for d in (old, new):
            (d / "objects").mkdir(parents=True)
        os.utime(old, (0, 0))
        self.tree()
        self.assertEqual((old.exists(), new.exists()), (False, True), "いま走っている回の置き場は消さない")

    def test_records_the_given_branch_tree_and_only_a_hash_of_the_target(self):
        self.record("pass", "npm test:unit", "KEY=secret npm test:unit", 'a "b" $c', "")
        text = self.out.read_text(encoding="utf-8")
        self.assertNotIn("secret", text)
        data = json.loads(text)
        self.assertRegex(data.pop("at"), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        for run in data["runs"]:
            self.assertRegex(run.pop("target"), r"^[0-9a-f]{12}$")
        self.assertEqual(data, {"schema": 1, "branch": "feat/x", "tree": "a" * 40,
                                "runs": [{"tool": "npm test:unit", "result": "pass"},
                                         {"tool": 'a "b" $c', "result": "pass"}]})

    def test_a_pass_replaces_only_the_same_tool_and_target(self):
        self.record("fail", "vitest", "vitest run")
        self.assertEqual(self.record("pass", "vitest", "vitest run a"), [("vitest", "fail"), ("vitest", "pass")])
        self.assertEqual(self.record("pass", "vitest", "vitest run"), [("vitest", "pass"), ("vitest", "pass")])

    def test_unknown_does_not_replace_a_known_result(self):
        for known in ("fail", "pass"):
            with self.subTest(known):
                self.record(known, "vitest", "vitest run")
                self.assertEqual(self.record("unknown", "vitest", "vitest run"), [("vitest", known)])
        self.assertEqual(self.record("unknown", "vitest", "a", "pytest", ""),
                         [("vitest", "pass"), ("vitest", "unknown"), ("pytest", "unknown")])
        self.assertEqual(self.record("unknown", "vitest", "vitest run", tree="b" * 40), [("vitest", "unknown")])

    def test_keeps_the_failure_when_the_list_is_cut(self):
        self.record("fail", "pytest", "all")
        for i in range(25):
            runs = self.record("pass", "pytest", str(i))
        self.assertEqual((len(runs), runs.count(("pytest", "fail"))), (20, 1))

    def test_starts_over_after_a_change_or_on_another_branch(self):
        for name, over in {"ファイルの変更": {"tree": "b" * 40}, "別のブランチ": {"branch": "feat/y"}}.items():
            with self.subTest(name):
                self.record("pass", "vitest", "")
                self.assertEqual(self.record("pass", "pytest", "", **over), [("pytest", "pass")])
        for text in ("{x", '{"schema": 1, "runs": 3}'):
            with self.subTest(text):
                self.out.write_text(text)
                self.assertEqual(self.record("pass", "pytest", ""), [("pytest", "pass")])

    def test_writes_nothing_when_it_cannot_tell_the_branch_or_arguments_are_bad(self):
        for args in ((), ("x",), ("tree", "x"), ("record", "b", "t", "ok", "vitest", ""), ("record", "b", "t", "pass"),
                     ("record", "b", "t", "pass", "vitest")):
            with self.subTest(args=args):
                r = self.run_script(*args)
                self.assertEqual((r.returncode, r.stdout), (2, ""))
                self.assertRegex(r.stderr, r"\AFATAL: .+\n\Z", "何が足りないかを stderr で伝える")
        self.git("checkout", "-q", "--detach")
        self.assertEqual(self.run_script("tree").returncode, 1)
        self.assertFalse(self.out.exists())
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.run_script("tree", cwd=Path(d)).returncode, 1)


if __name__ == "__main__":
    unittest.main()

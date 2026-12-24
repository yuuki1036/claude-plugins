"""dev-workflow の ui-verify-flag.sh（動作確認の印の読み書き / GitHub issue #685）のテスト.

書いた印が別のブランチ・別の worktree で確認済みと読まれないことを見る。
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hook_harness import TempGitRepo

SCRIPT = Path(__file__).resolve().parents[3] / "dev-workflow" / "scripts" / "ui-verify-flag.sh"


class UiVerifyFlagTest(unittest.TestCase):
    def run_script(self, cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(SCRIPT), *args], cwd=cwd, capture_output=True, text=True,
                              env=TempGitRepo.ENV)

    def state(self, cwd: Path) -> str:
        res = self.run_script(cwd, "state")
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.splitlines()[0]

    def flag(self, root: Path) -> Path:
        return root / ".claude" / ".ui-verify-pending"

    def test_writes_status_time_branch_and_head(self):
        with TempGitRepo() as root:
            repo = TempGitRepo.at(root)
            repo.commit("feat: a")
            repo.branch("feat/x")
            for status in ("unverified", "verified-local", "verified-snap"):
                with self.subTest(status=status):
                    self.assertEqual(self.run_script(root, status).returncode, 0)
                    lines = self.flag(root).read_text().splitlines()
                    self.assertEqual([lines[0], *lines[2:]], [status, "feat/x", repo.head_sha()])
                    self.assertRegex(lines[1], r"\A\d{4}-\d\d-\d\dT[\d:]+Z\Z")
                    self.assertEqual(self.state(root), f"STATE={status}")

    def test_verified_mark_does_not_carry_to_another_branch(self):
        with TempGitRepo() as root:
            repo = TempGitRepo.at(root)
            repo.commit("feat: a")
            repo.branch("feat/a")
            self.run_script(root, "verified-snap")
            repo.commit("feat: b")
            self.assertEqual(self.state(root), "STATE=verified-snap")
            repo.branch("feat/b")
            self.assertEqual(self.state(root), "STATE=other-branch")
            repo.checkout("feat/a")
            self.assertEqual(self.state(root), "STATE=verified-snap")

    def test_mark_copied_into_a_worktree_is_not_of_that_branch(self):
        with TempGitRepo() as root:
            repo = TempGitRepo.at(root)
            repo.commit("feat: a")
            self.run_script(root, "verified-snap")
            tree = repo.worktree("feat/w")
            (tree / ".claude").mkdir(exist_ok=True)
            shutil.copy(self.flag(root), self.flag(tree))
            self.assertEqual(self.state(tree), "STATE=other-branch")
            self.assertEqual(self.state(root), "STATE=verified-snap")

    def test_detached_head_matches_only_the_same_commit(self):
        with TempGitRepo() as root:
            repo = TempGitRepo.at(root)
            repo.commit("feat: a")
            repo.git("checkout", "-q", "--detach")
            self.run_script(root, "verified-snap")
            self.assertEqual(self.state(root), "STATE=verified-snap")
            repo.commit("feat: b")
            self.assertEqual(self.state(root), "STATE=other-branch")

    def test_edit_during_rebase_keeps_the_verified_mark(self):
        for tag in (None, "feat/x"):
            with self.subTest(tag=tag):
                self._edit_during_rebase(tag)

    def _edit_during_rebase(self, tag: str | None):
        """tag はブランチと同名のタグ。重なるとブランチ名の表記が `heads/feat/x` になる."""
        with TempGitRepo() as root:
            repo = TempGitRepo.at(root)
            repo.branch("trunk")
            repo.commit("base", "a.tsx", "0\n")
            repo.branch("feat/x")
            repo.commit("x", "a.tsx", "x\n")
            repo.checkout("trunk")
            repo.commit("main", "a.tsx", "m\n")
            repo.checkout("feat/x")
            if tag:
                repo.git("tag", tag)
            for args in (("rebase", "trunk"), ("rebase", "--apply", "trunk")):
                with self.subTest(args=args):
                    self.run_script(root, "verified-snap")
                    self.assertNotEqual(repo.git(*args).returncode, 0)
                    self.assertEqual(self.state(root), "STATE=verified-snap")
                    self.run_script(root, "ui-changed")
                    repo.git("rebase", "--abort")
                    self.assertEqual(self.state(root), "STATE=verified-snap")
                    self.assertEqual(len(self.flag(root).read_text().splitlines()), 5)

    def test_edit_on_detached_head_keeps_the_mark_of_the_branch(self):
        with TempGitRepo() as root:
            repo = TempGitRepo.at(root)
            repo.commit("feat: a")
            repo.branch("feat/x")
            self.run_script(root, "verified-snap")
            repo.git("checkout", "-q", "--detach")
            self.run_script(root, "ui-changed")
            self.assertEqual(self.state(root), "STATE=other-branch")
            repo.checkout("feat/x")
            self.assertEqual(self.state(root), "STATE=verified-snap")
            self.assertEqual(len(self.flag(root).read_text().splitlines()), 5)
            self.run_script(root, "unverified")
            repo.git("checkout", "-q", "--detach")
            self.run_script(root, "ui-changed")
            repo.checkout("feat/x")
            self.assertEqual(self.state(root), "STATE=unverified")

    def test_branch_name_overlapping_a_remote_ref(self):
        """帯・verify の記録と同じ表記（`rev-parse --abbrev-ref`）で書く."""
        with TempGitRepo() as root:
            repo = TempGitRepo.at(root)
            repo.commit("feat: a")
            repo.branch("origin/x")
            repo.fake_origin("x", head=False)
            self.run_script(root, "verified-snap")
            name = repo.git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
            self.assertEqual(name, "heads/origin/x")
            self.assertEqual(self.flag(root).read_text().splitlines()[2], name)

    def test_outside_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.run_script(root, "verified-local")
            self.assertEqual(self.state(root), "STATE=verified-local")
            self.run_script(root, "ui-changed")
            self.assertEqual(self.state(root), "STATE=verified-local")
            # ブランチの行が無い古い形
            self.flag(root).write_text("verified-local\nt\n")
            self.assertEqual(self.state(root), "STATE=other-branch")

    def test_branch_without_commits(self):
        with TempGitRepo() as root:
            TempGitRepo.at(root).branch("first")
            self.run_script(root, "verified-local")
            self.assertEqual(self.flag(root).read_text().splitlines()[2:], ["first", ""])
            self.assertEqual(self.state(root), "STATE=verified-local")

    def test_unreadable_status_and_missing_mark(self):
        with TempGitRepo() as root:
            TempGitRepo.at(root).branch("work")
            self.assertEqual(self.state(root), "STATE=none")
            self.flag(root).parent.mkdir()
            self.flag(root).write_text("maybe\nt\nwork\n\n")
            self.assertEqual(self.state(root), "STATE=unverified")
            self.run_script(root, "ui-changed")
            self.assertEqual(self.flag(root).read_text().splitlines()[0], "unverified")

    def test_rejects_unknown_arguments(self):
        with TempGitRepo() as root:
            for args in ((), ("verified",)):
                with self.subTest(args=args):
                    self.assertEqual(self.run_script(root, *args).returncode, 2)
            self.assertFalse(self.flag(root).exists())


if __name__ == "__main__":
    unittest.main()

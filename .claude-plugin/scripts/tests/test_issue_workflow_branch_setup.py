#!/usr/bin/env python3
"""issue-workflow 同梱 `scripts/branch-setup.sh` の CLI 境界テスト（GitHub issue #280 / #305）.

start / issue-create がブランチを worktree に分けるときの決定的な部分を見る。
厚く見るのは「写してはいけないもの」の側（追跡済みの .env*・深すぎる階層・node_modules /
.claude 配下・既にあるファイル）と、「今いるブランチから切らない」こと — どちらも壊れても
worktree はできるので、出力を眺めただけでは気づけない。

existing（既存の作業の検知）で厚く見るのは、別の作業を Issue の作業と取り違えない側（似た ID・
main の session-context・ブランチを持つ worktree の session-context・.claude/ の未追跡・自分で写した
.env*）と、該当なしで found=0 だけを出す側。どれも壊れても候補が 1 件増えるだけで、出力を眺めても
気づけない。逆向きに、数えられなかった値（git の失敗）を 0 と書く側も作業なしに化けて気づけない。
黙る側のテストには、同じ入力で鳴る側の対を置く（docs/testing-pitfalls.md の 6）。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from git_env import scrub
from skill_flow import flow_text

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "issue-workflow" / "scripts" / "branch-setup.sh"
START = REPO / "issue-workflow" / "skills" / "start" / "SKILL.md"
START_COMMAND = REPO / "issue-workflow" / "commands" / "start.md"
EXISTING_DOC = REPO / "issue-workflow" / "skills" / "start" / "references" / "existing-work.md"
BRANCH_DOC = REPO / "issue-workflow" / "references" / "branch-setup.md"
ISSUE_CREATE = REPO / "issue-workflow" / "skills" / "issue-create" / "SKILL.md"
FOLLOW_UP = REPO / "issue-workflow" / "skills" / "follow-up" / "SKILL.md"
ENV = scrub()
#: existing が候補ごとに出すキー（この順で 1 件 9 行）
KEYS = ("worktree", "branch", "ahead", "dirty", "matched", "current", "prunable", "locked", "head")


def git(cwd: Path, *args: str) -> str:
    res = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=ENV)
    if res.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {res.stderr}")
    return res.stdout.strip()


def run(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(SCRIPT), *args], cwd=cwd, capture_output=True,
                          text=True, env=ENV, timeout=60)


def parse(stdout: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in stdout.splitlines():
        k, _, v = line.partition("=")
        out.setdefault(k, []).append(v)
    return out


class RepoTestCase(unittest.TestCase):
    """main に 1 コミットある使い捨てリポジトリ（author と署名はリポジトリ側で固定する）."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "repo"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        for k, v in (("user.email", "t@example.com"), ("user.name", "t"),
                     ("commit.gpgsign", "false")):
            git(self.root, "config", k, v)
        self.commit("init", {"a.txt": "a"})
        self.main_sha = git(self.root, "rev-parse", "HEAD")

    def commit(self, message: str, files: dict[str, str], cwd: Path | None = None) -> None:
        cwd = cwd or self.root
        for name, body in files.items():
            p = cwd / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body)
            git(cwd, "add", "--", name)
        git(cwd, "commit", "-qm", message)

    def write(self, name: str, body: str = "x") -> Path:
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)
        return p

    def worktree(self, branch: str = "feat/TEAM-1-x", name: str = "TEAM-1",
                 *extra: str) -> dict[str, list[str]]:
        res = run(self.root, "worktree", branch, "--name", name, *extra)
        self.assertEqual(res.returncode, 0, res.stderr)
        return parse(res.stdout)

    def existing(self, issue: str = "TEAM-1", cwd: Path | None = None) -> dict[str, list[str]]:
        res = run(cwd or self.root, "existing", issue)
        self.assertEqual(res.returncode, 0, res.stderr)
        return parse(res.stdout)

    def records(self, out: dict[str, list[str]]) -> list[dict[str, str]]:
        """同じキーの n 番目どうしを 1 件にまとめる（found と各キーの数が揃うことも見る）."""
        n = int(out["found"][0])
        self.assertEqual(set(out), ({"found", *KEYS} if n else {"found"}), out)
        for k in KEYS:
            self.assertEqual(len(out.get(k, [])), n, (k, out))
        return [{k: out[k][i] for k in KEYS} for i in range(n)]

    def add_worktree(self, *args: str) -> None:
        git(self.root, "worktree", "add", "-q", *args)

    def branch_with_commit(self, branch: str, cwd: Path | None = None) -> str:
        """<branch> を今の HEAD から切って 1 コミット積み、元のブランチへ戻る."""
        cwd = cwd or self.root
        back = git(cwd, "symbolic-ref", "--short", "HEAD")
        git(cwd, "checkout", "-qb", branch)
        self.commit(f"work on {branch}", {f"{branch.replace('/', '_')}.txt": branch}, cwd)
        sha = git(cwd, "rev-parse", "HEAD")
        git(cwd, "checkout", "-q", back)
        return sha

    def write_sc(self, root: Path, issue: str) -> None:
        """start の Phase CTX が書く形の session-context.md を置く."""
        p = root / ".claude" / "session-context.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"---\nshared_state_type: session\nissue_id: {issue}\n---\n")

    def vanished_worktree(self, branch: str = "feat/TEAM-1-x",
                          path: Path | None = None, *, locked: bool = False) -> Path:
        """<branch> の worktree を作ってディレクトリだけ消す（git に登録が残り、porcelain が prunable を付ける）.

        locked にすると porcelain は prunable を付けず、`git worktree prune` も登録を消さない。
        """
        path = path or self.root.parent / "sibling"
        self.add_worktree("-b", branch, str(path))
        if locked:
            git(self.root, "worktree", "lock", "--reason", "usb", str(path))
        shutil.rmtree(path)
        return path


class StatusTest(RepoTestCase):
    def test_clean_main_checkout(self):
        res = run(self.root, "status")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(parse(res.stdout), {
            "in_worktree": ["0"], "dirty": ["0"], "branch": ["main"],
            "main_root": [str(self.root)], "default_branch": ["main"],
            "ahead": ["0"], "base": ["main"], "overlap": ["0"],
        })

    def test_overlap_counts_changes_that_block_starting_from_the_base(self):
        """数えた回は base を起点にした checkout が実際に失敗し、0 の回は通る（GitHub issue #849）."""
        git(self.root, "checkout", "-q", "-b", "feat/OTHER-1-x")
        self.write("counter.txt", "6")
        self.write("sub/keep.txt", "1")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "other")
        self.write("free.txt", "x")
        self.assertEqual(self.status()["overlap"], ["0"], "base と同じ中身のファイルを数えている")
        self.write("counter.txt", "7")
        self.write("sub/keep.txt", "2")
        for cwd in (self.root, self.root / "sub"):
            self.assertEqual(parse(run(cwd, "status").stdout)["overlap"], ["2"])
        res = subprocess.run(["git", "checkout", "-q", "--no-track", "-b", "feat/TEAM-1-x", "main"],
                             cwd=self.root, capture_output=True, text=True, env=ENV)
        self.assertNotEqual(res.returncode, 0)
        self.write("counter.txt", "6")
        self.write("sub/keep.txt", "1")
        self.assertEqual(self.status()["overlap"], ["0"])
        git(self.root, "checkout", "-q", "--no-track", "-b", "feat/TEAM-1-x", "main")

    def test_overlap_sees_an_untracked_file_that_exists_only_in_the_base(self):
        git(self.root, "checkout", "-q", "-b", "feat/OTHER-1-x")
        git(self.root, "rm", "-q", "a.txt")
        git(self.root, "commit", "-q", "-m", "rm")
        self.write("a.txt", "mine")
        self.assertEqual(self.status()["overlap"], ["1"])

    def test_overlap_ignores_a_file_of_the_base_that_is_not_here(self):
        git(self.root, "checkout", "-q", "-b", "feat/OTHER-1-x")
        git(self.root, "rm", "-q", "a.txt")
        git(self.root, "commit", "-q", "-m", "rm")
        self.assertEqual(self.status()["overlap"], ["0"])

    def test_dirty_counts_modified_and_untracked(self):
        (self.root / "a.txt").write_text("changed")
        self.write("new.txt")
        self.assertEqual(parse(run(self.root, "status").stdout)["dirty"], ["2"])

    def test_inside_a_worktree_points_at_the_main_checkout(self):
        wt = Path(self.worktree()["worktree"][0])
        st = parse(run(wt, "status").stdout)
        self.assertEqual(st["in_worktree"], ["1"])
        self.assertEqual(st["main_root"], [str(self.root)])
        self.assertEqual(st["branch"], ["feat/TEAM-1-x"])

    def test_default_branch_follows_origin_head(self):
        git(self.root, "update-ref", "refs/remotes/origin/trunk", "HEAD")
        git(self.root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
        self.assertEqual(parse(run(self.root, "status").stdout)["default_branch"], ["trunk"])

    def status(self) -> dict[str, list[str]]:
        res = run(self.root, "status")
        self.assertEqual(res.returncode, 0, res.stderr)
        return parse(res.stdout)

    def test_ahead_counts_commits_of_another_work_branch(self):
        """別の作業のブランチにいることを知らせる。base を起点に切れば、そのコミットは入らない（GitHub issue #849）."""
        git(self.root, "checkout", "-qb", "feat/OTHER-1-x")
        self.assertEqual(self.status()["ahead"], ["0"], "コミットの無いブランチは別の作業と見なさない")
        self.commit("other work", {"b.txt": "b"})
        self.write("a.txt", "uncommitted")
        st = self.status()
        self.assertEqual((st["ahead"], st["base"]), (["1"], ["main"]))
        git(self.root, "checkout", "-q", "--no-track", "-b", "feat/TEAM-1-x", st["base"][0])
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), self.main_sha)
        self.assertEqual((self.root / "a.txt").read_text(), "uncommitted")

    def test_ahead_ignores_commits_on_either_default_and_base_prefers_origin(self):
        git(self.root, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.commit("unpushed on main", {"b.txt": "b"})
        st = self.status()
        self.assertEqual((st["ahead"], st["base"]), (["0"], ["origin/main"]))
        git(self.root, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(self.root, "checkout", "-q", "--detach")
        git(self.root, "branch", "-f", "main", self.main_sha)
        self.assertEqual(self.status()["ahead"], ["0"], "ローカルの既定ブランチが遅れているだけで数えている")

    def test_unknown_default_branch_reports_ahead_as_dash_and_no_base(self):
        git(self.root, "branch", "-m", "main", "trunk")
        st = self.status()
        self.assertEqual((st["default_branch"], st["ahead"], st["base"]), ([""], ["-"], [""]))
        self.assertEqual(st["overlap"], ["-"])

    def test_default_branch_without_a_local_ref_reports_no_base(self):
        """origin/HEAD が指す先の ref が手元に無い回に、overlap=0 や fatal を出さない."""
        git(self.root, "branch", "-m", "main", "trunk")
        git(self.root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        res = run(self.root, "status")
        self.assertEqual((res.returncode, res.stderr), (0, ""))
        st = parse(res.stdout)
        self.assertEqual((st["base"], st["overlap"], st["ahead"]), ([""], ["-"], ["-"]))
        self.assertEqual(run(self.root, "worktree", "feat/TEAM-1-x", "--name", "TEAM-1").returncode, 2)

    def test_outside_git_is_an_argument_error(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run(Path(d), "status").returncode, 2)

    def test_git_without_path_format_still_resolves_the_main_checkout(self):
        """`--path-format` は git 2.31 から。無い git では相対の common dir を cwd 基準で解決する."""
        real_git = shutil.which("git", path=ENV.get("PATH"))
        self.assertIsNotNone(real_git)
        bindir = self.root.parent / "bin"
        bindir.mkdir()
        stub = bindir / "git"
        stub.write_text('#!/bin/sh\ncase " $* " in *" --path-format="*) exit 129 ;; esac\n'
                        f'exec "{real_git}" "$@"\n')
        stub.chmod(0o755)
        wt = Path(self.worktree()["worktree"][0])
        env = {**ENV, "PATH": f"{bindir}{os.pathsep}{ENV.get('PATH', '')}"}
        for cwd in (self.root / "sub", wt):
            cwd.mkdir(exist_ok=True)
            with self.subTest(cwd=cwd):
                res = subprocess.run(["bash", str(SCRIPT), "status"], cwd=cwd, capture_output=True,
                                     text=True, env=env, timeout=60)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(parse(res.stdout)["main_root"], [str(self.root)])


class CarryTest(RepoTestCase):
    """既定ブランチを起点に切っても、Issue ファイルと採番を失わない（GitHub issue #849）."""

    ISSUE = ".claude/indie/team/issues/TEAM-1.md"
    COUNTER = ".claude/indie/team/counter.txt"

    def setUp(self) -> None:
        super().setUp()
        self.commit("data", {self.ISSUE: "v1\n", self.COUNTER: "5\n"})

    def read(self, name: str, root: Path | None = None) -> str:
        return ((root or self.root) / name).read_text()

    def carry(self) -> list[str]:
        return ["--carry", self.ISSUE, "--carry", self.COUNTER]

    def cut(self, *args: str) -> dict[str, list[str]]:
        res = run(self.root, "cut", "feat/TEAM-1-x", "--base", "main", *args)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(git(self.root, "branch", "--show-current"), "feat/TEAM-1-x")
        self.assertEqual(git(self.root, "rev-list", "--count", "main..HEAD"), "0", "別の作業のコミットが入った")
        return parse(res.stdout)

    def other_work(self, files: dict[str, str]) -> None:
        git(self.root, "checkout", "-qb", "feat/OTHER-1-x")
        self.commit("other", files)

    def advance_main(self, files: dict[str, str]) -> None:
        back = git(self.root, "branch", "--show-current")
        git(self.root, "checkout", "-q", "main")
        self.commit("main moves", files)
        git(self.root, "checkout", "-q", back)

    def test_issue_file_only_on_this_branch_with_edits_can_be_cut(self):
        new = ".claude/indie/team/issues/TEAM-2.md"
        self.other_work({new: "v1\n"})
        self.write(new, "v1\nwork_mode\n")
        plain = parse(run(self.root, "status").stdout)
        self.assertEqual(plain["overlap"], ["1"])
        self.assertEqual(parse(run(self.root, "status", "--carry", new).stdout)["overlap"], ["0"])
        out = self.cut("--carry", new)
        self.assertEqual(out["carried"], [new])
        self.assertNotIn("diverged", out)
        self.assertEqual(self.read(new), "v1\nwork_mode\n")

    def test_newer_version_here_is_carried_and_newer_base_is_kept(self):
        self.other_work({self.ISSUE: "v2\n"})
        self.advance_main({"b.txt": "b"})
        self.assertEqual(self.cut(*self.carry())["carried"], [self.ISSUE])
        self.assertEqual(self.read(self.ISSUE), "v2\n")

    def test_base_version_wins_when_only_the_base_moved(self):
        self.other_work({"c.txt": "c"})
        self.advance_main({self.ISSUE: "main\n"})
        self.assertNotIn("carried", self.cut(*self.carry()))
        self.assertEqual(self.read(self.ISSUE), "main\n")

    def test_both_sides_moved_is_reported(self):
        self.other_work({self.ISSUE: "mine\n"})
        self.advance_main({self.ISSUE: "main\n"})
        out = self.cut(*self.carry())
        self.assertEqual((out["carried"], out["diverged"]), ([self.ISSUE], [self.ISSUE]))
        self.assertEqual(self.read(self.ISSUE), "mine\n")

    def test_counter_takes_the_larger_number(self):
        start = git(self.root, "rev-parse", "main")
        for here, main, want in (("10", "9", "10"), ("9", "10", "10"), ("08", "7", "08")):
            with self.subTest(here=here, main=main):
                git(self.root, "checkout", "-qB", "main", start)
                for b in ("feat/OTHER-1-x", "feat/TEAM-1-x"):
                    subprocess.run(["git", "branch", "-D", b], cwd=self.root, capture_output=True, env=ENV)
                self.other_work({self.COUNTER: f"{here}\n"})
                self.advance_main({self.COUNTER: f"{main}\n"})
                self.cut(*self.carry())
                self.assertEqual(self.read(self.COUNTER).strip(), want)
                git(self.root, "checkout", "-q", "--", ".")

    def test_failed_cut_leaves_everything_in_place(self):
        self.other_work({self.ISSUE: "v2\n", "a.txt": "other"})
        self.write(self.ISSUE, "edited\n")
        self.write("a.txt", "dirty")
        res = run(self.root, "cut", "feat/TEAM-1-x", "--base", "main", *self.carry())
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertEqual(git(self.root, "branch", "--show-current"), "feat/OTHER-1-x")
        self.assertEqual(git(self.root, "branch", "--list", "feat/TEAM-1-x"), "")
        self.assertEqual((self.read(self.ISSUE), self.read("a.txt")), ("edited\n", "dirty"))

    def test_new_worktree_gets_the_files_and_the_source_is_untouched(self):
        self.other_work({self.ISSUE: "v2\n", self.COUNTER: "9\n"})
        self.write(self.ISSUE, "edited\n")
        out = self.worktree("feat/TEAM-1-x", "TEAM-1", *self.carry())
        wt = Path(out["worktree"][0])
        self.assertEqual(out["carried"], [self.ISSUE, self.COUNTER])
        self.assertEqual((self.read(self.ISSUE, wt), self.read(self.COUNTER, wt)), ("edited\n", "9\n"))
        self.assertEqual(self.read(self.ISSUE), "edited\n")

    def test_existing_branch_keeps_its_own_progress(self):
        git(self.root, "checkout", "-qb", "feat/TEAM-1-x")
        self.commit("progress", {self.ISSUE: "progress\n"})
        git(self.root, "checkout", "-q", "main")
        self.write(self.ISSUE, "edited on main\n")
        self.write(self.COUNTER, "8\n")
        out = self.worktree("feat/TEAM-1-x", "TEAM-1", *self.carry())
        wt = Path(out["worktree"][0])
        self.assertEqual(out["carried"], [self.COUNTER])
        self.assertEqual((self.read(self.ISSUE, wt), self.read(self.COUNTER, wt)), ("progress\n", "8\n"))

    def test_existing_branch_keeps_a_counter_that_is_ahead_or_not_a_number(self):
        for n, theirs in enumerate(("9\n", "\n", "9 # next\n")):
            with self.subTest(theirs=theirs):
                branch, name = f"feat/TEAM-{n + 1}-x", f"TEAM-{n + 1}"
                git(self.root, "checkout", "-qb", branch)
                self.commit("progress", {self.COUNTER: theirs})
                git(self.root, "checkout", "-q", "main")
                self.write(self.COUNTER, "8\n")
                out = self.worktree(branch, name, *self.carry())
                self.assertNotIn("carried", out)
                self.assertEqual(self.read(self.COUNTER, Path(out["worktree"][0])), theirs)
                git(self.root, "checkout", "-q", "--", self.COUNTER)

    def test_ignored_missing_and_outside_files_are_skipped(self):
        self.commit("ignore", {".gitignore": "secret/\n"})
        self.write("secret/x.md")
        outside = self.root.parent / "outside.md"
        outside.write_text("x")
        out = self.cut("--carry", "secret/x.md", "--carry", "nope.md", "--carry", str(outside))
        self.assertNotIn("carried", out)
        self.assertTrue((self.root / "secret/x.md").exists())
        self.assertEqual(run(self.root, "status", "--carry", "../outside.md").returncode, 2)

    def test_absolute_path_and_non_ascii_name(self):
        name = ".claude/indie/team/follow-ups/後で.md"
        self.other_work({name: "v1\n"})
        self.write(name, "v2\n")
        p = str(self.root / name)
        self.assertEqual(parse(run(self.root, "status", "--carry", p).stdout)["overlap"], ["0"])
        self.assertEqual(self.cut("--carry", p)["carried"], [name])

    def untrack_data(self) -> None:
        """データ dir を gitignore に変えたブランチへ移る（main では追跡したまま。手元のファイルは残る）."""
        git(self.root, "checkout", "-qb", "chore/untrack")
        git(self.root, "rm", "-rq", "--cached", ".claude/indie")
        self.commit("untrack", {".gitignore": ".claude/indie/\n"})

    def test_file_ignored_here_but_tracked_in_the_base_is_carried(self):
        self.untrack_data()
        self.write(self.ISSUE, "progress\n")
        self.write(self.COUNTER, "9\n")
        self.assertEqual(parse(run(self.root, "status").stdout)["overlap"], ["2"])
        self.assertEqual(parse(run(self.root, "status", *self.carry()).stdout)["overlap"], ["0"])
        self.assertEqual(self.cut(*self.carry())["carried"], [self.ISSUE, self.COUNTER])
        self.assertEqual((self.read(self.ISSUE), self.read(self.COUNTER)), ("progress\n", "9\n"))

    def test_ignored_file_that_is_not_carried_is_never_overwritten(self):
        self.untrack_data()
        self.write(self.ISSUE, "progress\n")
        res = run(self.root, "cut", "feat/TEAM-1-x", "--base", "main", "--carry", self.COUNTER)
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertEqual(git(self.root, "branch", "--show-current"), "chore/untrack")
        self.assertEqual((self.read(self.ISSUE), self.read(self.COUNTER)), ("progress\n", "5\n"))

    def test_new_worktree_gets_files_ignored_here_but_tracked_in_the_base(self):
        self.untrack_data()
        self.write(self.ISSUE, "progress\n")
        out = self.worktree("feat/TEAM-1-x", "TEAM-1", *self.carry())
        self.assertEqual(out["carried"], [self.ISSUE])
        self.assertEqual(self.read(self.ISSUE, Path(out["worktree"][0])), "progress\n")

    def test_path_that_cannot_exist_in_the_base_stops_before_any_change(self):
        for base_has, carried in (("notes", "notes/TEAM-1.md"), ("notes/TEAM-1.md/x", "notes/TEAM-1.md")):
            with self.subTest(base_has=base_has):
                git(self.root, "checkout", "-q", "main")
                self.commit("base", {base_has: "x"})
                git(self.root, "checkout", "-qb", "feat/OTHER-1-x")
                git(self.root, "rm", "-rq", "notes")
                git(self.root, "commit", "-qm", "rm")
                self.write(carried, "draft\n")
                for args in (["cut", "feat/TEAM-1-x"], ["worktree", "feat/TEAM-1-x", "--name", "TEAM-1"]):
                    res = run(self.root, *args, "--base", "main", "--carry", carried)
                    self.assertEqual(res.returncode, 1, res.stdout)
                    self.assertIn(f"ERROR: {carried}", res.stderr)
                    self.assertEqual(self.read(carried), "draft\n")
                    self.assertEqual(git(self.root, "branch", "--list", "feat/TEAM-1-x"), "")
                shutil.rmtree(self.root / "notes")
                git(self.root, "checkout", "-q", "main")
                git(self.root, "branch", "-qD", "feat/OTHER-1-x")
                git(self.root, "rm", "-rq", "notes")
                git(self.root, "commit", "-qm", "clean")

    def post_checkout(self, body: str) -> None:
        # rm -rf するフックもあるので、切り替えの回（$3 = 1）だけ動かす
        hook = self.write(".git/hooks/post-checkout", f'#!/bin/sh\n[ "$3" = 1 ] || exit 0\n{body}\n')
        hook.chmod(0o755)

    def test_copy_is_kept_when_a_file_cannot_be_put_back(self):
        new = "notes/TEAM-1.md"
        self.other_work({"b.txt": "b"})
        self.write(new, "draft\n")
        self.post_checkout("rm -rf notes; echo x > notes")
        res = run(self.root, "cut", "feat/TEAM-1-x", "--base", "main", "--carry", new)
        self.assertEqual(res.returncode, 1, res.stdout)
        kept = Path(res.stderr.strip().splitlines()[-1].rpartition("控えは ")[2])
        self.addCleanup(shutil.rmtree, kept, ignore_errors=True)
        self.assertEqual((kept / new).read_text(), "draft\n")

    def test_counter_that_is_not_a_plain_number_is_treated_like_other_files(self):
        self.other_work({"b.txt": "b"})
        self.write(self.COUNTER, "12 # next\n")
        out = self.cut(*self.carry())
        self.assertEqual(out["carried"], [self.COUNTER])
        self.assertNotIn("diverged", out)
        self.assertEqual(self.read(self.COUNTER), "12 # next\n")

    def test_counter_with_inner_space_is_not_joined_and_a_moved_base_is_reported(self):
        self.other_work({self.COUNTER: "1 2\n"})
        self.advance_main({self.COUNTER: "9\n"})
        out = self.cut(*self.carry())
        self.assertEqual((out["carried"], out["diverged"]), ([self.COUNTER], [self.COUNTER]))
        self.assertEqual(self.read(self.COUNTER), "1 2\n")

    def test_glob_characters_in_a_name_do_not_touch_other_files(self):
        for name, other in (("n[1].md", "n1.md"), ("n*.md", "nx.md"), ("n?.md", "ny.md")):
            for tracked in (True, False):
                with self.subTest(name=name, tracked=tracked):
                    git(self.root, "checkout", "-q", "main")
                    self.commit("base", {other: f"{name}{tracked}", **({name: f"{tracked}"} if tracked else {})})
                    self.other_work({"b.txt": f"{name}{tracked}"})
                    self.write(name, "edit\n")
                    self.write(other, "edit\n")
                    git(self.root, "--literal-pathspecs", "add", "--", other)
                    self.assertEqual(self.cut("--carry", name)["carried"], [name])
                    self.assertEqual((self.read(name), self.read(other)), ("edit\n", "edit\n"))
                    self.assertEqual(git(self.root, "diff", "--cached", "--name-only"), other, "staged が外れた")
                    git(self.root, "checkout", "-qf", "main")
                    git(self.root, "branch", "-qD", "feat/OTHER-1-x", "feat/TEAM-1-x")
                    (self.root / name).unlink()
                    git(self.root, "checkout", "-q", "--", ".")

    def test_failing_post_checkout_hook_does_not_lose_the_result(self):
        self.other_work({self.COUNTER: "6\n"})
        self.advance_main({self.COUNTER: "9\n"})
        self.write(self.ISSUE, "edited\n")
        self.post_checkout("echo hook-says-no >&2; exit 1")
        res = run(self.root, "cut", "feat/TEAM-1-x", "--base", "main", *self.carry())
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertRegex(res.stderr, r"WARN: .*hook-says-no")
        self.assertEqual(git(self.root, "branch", "--show-current"), "feat/TEAM-1-x")
        self.assertEqual((self.read(self.COUNTER), self.read(self.ISSUE)), ("9\n", "edited\n"))
        res = run(self.root, "worktree", "feat/TEAM-2-x", "--name", "TEAM-2", *self.carry())
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("WARN:", res.stderr)
        self.assertEqual(self.read(self.ISSUE, Path(parse(res.stdout)["worktree"][0])), "edited\n")

    def test_new_file_edited_after_staging_can_be_cut(self):
        new = ".claude/indie/team/issues/TEAM-2.md"
        self.other_work({"b.txt": "b"})
        self.write(new, "v1\n")
        git(self.root, "add", "--", new)
        self.write(new, "v2\n")
        self.assertEqual(self.cut("--carry", new)["carried"], [new])
        self.assertEqual(self.read(new), "v2\n")

    @unittest.skipUnless(hasattr(os, "symlink"), "symlink が要る")
    def test_data_dir_behind_a_symlink_is_left_alone(self):
        outside = self.root.parent / "data"
        outside.mkdir()
        (outside / "T.md").write_text("v1\n")
        (self.root / "link").symlink_to(outside)
        self.commit("ignore", {".gitignore": "link\n"})
        self.other_work({"b.txt": "b"})
        self.assertNotIn("carried", self.cut("--carry", "link/T.md"))
        self.assertEqual((outside / "T.md").read_text(), "v1\n")

    def test_cut_refuses_an_existing_branch_and_an_unknown_base(self):
        git(self.root, "branch", "feat/TEAM-1-x")
        self.assertEqual(run(self.root, "cut", "feat/TEAM-1-x", "--base", "main").returncode, 1)
        self.assertEqual(run(self.root, "cut", "feat/TEAM-2-x", "--base", "nope").returncode, 2)


class WorktreeCreateTest(RepoTestCase):
    def test_branches_from_the_default_branch_not_from_the_current_one(self):
        git(self.root, "checkout", "-qb", "feat/OTHER-1")
        self.commit("other work", {"b.txt": "b"})
        out = self.worktree()
        wt = Path(out["worktree"][0])
        self.assertEqual(wt, self.root / ".claude" / "worktrees" / "TEAM-1")
        self.assertEqual(out["created"], ["1"])
        self.assertEqual(out["base"], ["main"])
        self.assertEqual(git(wt, "rev-parse", "HEAD"), self.main_sha)
        self.assertEqual(git(wt, "symbolic-ref", "--short", "HEAD"), "feat/TEAM-1-x")

    def test_prefers_origin_default_and_does_not_track_it(self):
        self.commit("local only", {"b.txt": "b"})
        git(self.root, "update-ref", "refs/remotes/origin/main", self.main_sha)
        out = self.worktree()
        wt = Path(out["worktree"][0])
        self.assertEqual(out["base"], ["origin/main"])
        self.assertEqual(git(wt, "rev-parse", "HEAD"), self.main_sha)
        upstream = subprocess.run(["git", "rev-parse", "--abbrev-ref", "@{u}"], cwd=wt,
                                  capture_output=True, text=True, env=ENV)
        self.assertNotEqual(upstream.returncode, 0, "新しいブランチが origin/main を追跡している")

    def test_explicit_base(self):
        git(self.root, "checkout", "-qb", "feat/OTHER-1")
        self.commit("other work", {"b.txt": "b"})
        other = git(self.root, "rev-parse", "HEAD")
        out = self.worktree("feat/TEAM-1-x", "TEAM-1", "--base", "feat/OTHER-1")
        self.assertEqual(out["base"], ["feat/OTHER-1"])
        self.assertEqual(git(Path(out["worktree"][0]), "rev-parse", "HEAD"), other)

    def test_existing_branch_is_checked_out_as_is(self):
        git(self.root, "branch", "feat/TEAM-1-x")
        out = self.worktree()
        self.assertEqual(out["base"], ["-"])
        self.assertEqual(git(Path(out["worktree"][0]), "symbolic-ref", "--short", "HEAD"),
                         "feat/TEAM-1-x")

    def test_rerun_reuses_the_worktree(self):
        first = self.worktree()
        second = self.worktree()
        self.assertEqual(second["worktree"], first["worktree"])
        self.assertEqual(second["created"], ["0"])

    def test_path_that_is_not_a_worktree_is_refused(self):
        self.write(".claude/worktrees/TEAM-1/keep.txt")
        res = run(self.root, "worktree", "feat/TEAM-1-x", "--name", "TEAM-1")
        self.assertEqual(res.returncode, 1)
        self.assertIn("worktree ではない", res.stderr)
        self.assertEqual(git(self.root, "branch", "--list", "feat/TEAM-1-x"), "")

    def test_branch_checked_out_at_another_path_is_reused(self):
        """Claude アプリの worktree や `../<name>` で checkout 済みなら、作らずにそこを返す（#305）."""
        self.commit("lock", {"package-lock.json": "{}"})
        self.write(".env.local", "SECRET=1")
        sibling = self.root.parent / "sibling"
        self.add_worktree("-b", "feat/TEAM-1-x", str(sibling))
        out = self.worktree()
        self.assertEqual(out["worktree"], [str(sibling)])
        self.assertEqual(out["created"], ["0"])
        self.assertEqual(out["base"], ["-"])
        self.assertEqual(out["excluded"], ["0"])
        # 既存のチェックアウトなので .env* を写さず、依存のインストールも出さない
        self.assertNotIn("env_copied", out)
        self.assertNotIn("install", out)
        self.assertFalse((sibling / ".env.local").exists())
        self.assertFalse((self.root / ".claude" / "worktrees" / "TEAM-1").exists())
        listed = git(self.root, "worktree", "list", "--porcelain").splitlines()
        self.assertEqual(sum(1 for line in listed if line.startswith("worktree ")), 2)
        self.assertNotIn(".claude/worktrees/", (self.root / ".git" / "info" / "exclude").read_text())

    def test_branch_checked_out_in_the_main_checkout_is_returned(self):
        """メインのチェックアウトが持っていても同じ。install= を出すと npm ci を打ち直させてしまう."""
        self.commit("lock", {"package-lock.json": "{}"})
        git(self.root, "checkout", "-qb", "feat/TEAM-1-x")
        out = self.worktree()
        self.assertEqual(out["worktree"], [str(self.root)])
        self.assertEqual(out["created"], ["0"])
        self.assertNotIn("install", out)
        self.assertNotIn("env_copied", out)
        self.assertFalse((self.root / ".claude" / "worktrees" / "TEAM-1").exists())

    def test_a_branch_sharing_the_prefix_is_not_taken_for_it(self):
        self.add_worktree("-b", "feat/TEAM-1-x-2", str(self.root.parent / "sibling"))
        git(self.root, "branch", "feat/TEAM-1-x")
        out = self.worktree()
        wt = self.root / ".claude" / "worktrees" / "TEAM-1"
        self.assertEqual(out["created"], ["1"])
        self.assertEqual(out["worktree"], [str(wt)])
        self.assertEqual(git(wt, "symbolic-ref", "--short", "HEAD"), "feat/TEAM-1-x")

    def assert_stopped_for_prune(self, res: subprocess.CompletedProcess, gone: Path) -> None:
        """登録だけが残った worktree の回は、何も書き換える前に prune を案内して止まる."""
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertIn(str(gone), res.stderr)
        self.assertIn("git worktree prune", res.stderr)
        self.assertNotIn("worktree=", res.stdout)
        self.assertNotIn(".claude/worktrees/", (self.root / ".git" / "info" / "exclude").read_text())
        self.assertFalse((self.root / ".claude" / "worktrees" / "TEAM-1").exists())

    def test_branch_held_by_a_vanished_worktree_stops_before_writing(self):
        """ディレクトリが消えた worktree のパスは返さない（移動が壊れる）。git worktree add も
        already used で落ちるので、info/exclude に書く前に prune を案内して止める."""
        sibling = self.vanished_worktree()
        res = run(self.root, "worktree", "feat/TEAM-1-x", "--name", "TEAM-1")
        self.assert_stopped_for_prune(res, sibling)
        # locked でないので unlock は案内しない。ブランチを持つ登録なのでコミットを残す git branch も案内しない
        self.assertNotIn("unlock", res.stderr)
        self.assertNotIn("git branch", res.stderr)
        # 鳴る側の対: prune すれば同じ呼び出しでそのブランチの worktree ができる
        git(self.root, "worktree", "prune")
        out = self.worktree()
        self.assertEqual((out["created"], out["base"]), (["1"], ["-"]))

    def test_vanished_worktree_at_the_path_stops_before_writing(self):
        """`.claude/worktrees/<name>` に登録だけが残っていると、別のブランチでも add は already registered で落ちる."""
        gone = self.vanished_worktree("feat/OTHER-1", self.root / ".claude" / "worktrees" / "TEAM-1")
        res = run(self.root, "worktree", "feat/TEAM-1-x", "--name", "TEAM-1")
        self.assert_stopped_for_prune(res, gone)
        self.assertNotIn("git branch", res.stderr)
        self.assertEqual(git(self.root, "branch", "--list", "feat/TEAM-1-x"), "")
        # 鳴る側の対: 登録の無い別の名前なら作れる
        self.assertEqual(self.worktree("feat/TEAM-1-x", "TEAM-1b")["created"], ["1"])

    def test_locked_vanished_worktree_points_to_unlock(self):
        """locked な登録は git worktree prune では消えない。prune だけを案内すると、打っても同じ所で止まり続ける."""
        sibling = self.vanished_worktree(locked=True)
        res = run(self.root, "worktree", "feat/TEAM-1-x", "--name", "TEAM-1")
        self.assert_stopped_for_prune(res, sibling)
        self.assertIn("git worktree unlock", res.stderr)
        git(self.root, "worktree", "prune")
        self.assert_stopped_for_prune(
            run(self.root, "worktree", "feat/TEAM-1-x", "--name", "TEAM-1"), sibling)
        # 鳴る側の対: unlock してから prune すれば作れる
        git(self.root, "worktree", "unlock", str(sibling))
        git(self.root, "worktree", "prune")
        self.assertEqual(self.worktree()["created"], ["1"])

    def test_vanished_detached_worktree_names_the_commit_to_keep(self):
        """detached HEAD のコミットは登録の HEAD からしか辿れないことがあり、prune で一緒に辿れなくなる."""
        wt = self.root / ".claude" / "worktrees" / "TEAM-1"
        self.add_worktree("--detach", str(wt))
        self.commit("w1", {"w1.txt": "1"}, wt)
        sha = git(wt, "rev-parse", "HEAD")
        shutil.rmtree(wt)
        res = run(self.root, "worktree", "feat/TEAM-1-x", "--name", "TEAM-1")
        self.assert_stopped_for_prune(res, wt)
        self.assertIn(f"git branch <名前> {sha}", res.stderr)

    def test_worktree_without_its_git_file_stops_before_writing(self):
        """ディレクトリが残っていても中の .git が消えれば、porcelain は prunable を付け、git は add を断る."""
        sibling = self.root.parent / "sibling"
        self.add_worktree("-b", "feat/TEAM-1-x", str(sibling))
        (sibling / ".git").unlink()
        self.assert_stopped_for_prune(
            run(self.root, "worktree", "feat/TEAM-1-x", "--name", "TEAM-1"), sibling)
        self.assertTrue(sibling.is_dir())
        rec = parse(run(self.root, "existing", "TEAM-1").stdout)
        self.assertEqual((rec["worktree"], rec["prunable"]), (["-"], [str(sibling)]))

    def test_path_with_another_branch_is_refused(self):
        """同じパスの worktree が別のブランチなら、頼まれたブランチの名前で created=0 を返さない（#305）."""
        self.write(".env.local", "SECRET=1")
        wt = self.root / ".claude" / "worktrees" / "TEAM-1"
        self.add_worktree("-b", "feat/OTHER-1", str(wt))
        res = run(self.root, "worktree", "feat/TEAM-1-x", "--name", "TEAM-1")
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertIn("別のブランチ", res.stderr)
        self.assertNotIn("worktree=", res.stdout)
        self.assertEqual(git(self.root, "branch", "--list", "feat/TEAM-1-x"), "")
        self.assertFalse((wt / ".env.local").exists())
        # detached HEAD でも同じ
        git(wt, "checkout", "-q", "--detach")
        self.assertEqual(run(self.root, "worktree", "feat/TEAM-1-x", "--name", "TEAM-1").returncode, 1)
        # 鳴る側の対: そのパスの worktree が頼まれたブランチなら、作らずにそこを返す
        git(wt, "checkout", "-qb", "feat/TEAM-1-x")
        out = self.worktree()
        self.assertEqual((out["worktree"], out["created"]), ([str(wt)], ["0"]))

    def test_remote_only_branch_is_tracked_not_recut(self):
        """origin にだけあるブランチを既定ブランチから切り直すと、別のマシンで積んだコミットと分岐する."""
        git(self.root, "remote", "add", "origin", str(self.root.parent / "none.git"))
        sha = self.branch_with_commit("tmp")
        git(self.root, "update-ref", "refs/remotes/origin/feat/TEAM-1-x", sha)
        git(self.root, "branch", "-D", "tmp")
        out = self.worktree()
        wt = Path(out["worktree"][0])
        self.assertEqual(out["base"], ["origin/feat/TEAM-1-x"])
        self.assertEqual(out["created"], ["1"])
        self.assertEqual(git(wt, "rev-parse", "HEAD"), sha)
        self.assertEqual(git(wt, "rev-parse", "--abbrev-ref", "@{u}"), "origin/feat/TEAM-1-x")

    def test_bad_names_are_argument_errors(self):
        for name in ("", ".", "..", "../x", "a/b", "a b"):
            with self.subTest(name=name):
                res = run(self.root, "worktree", "feat/TEAM-1-x", "--name", name)
                self.assertEqual(res.returncode, 2, res.stderr)
        self.assertFalse((self.root / ".claude").exists())

    def test_bad_branch_and_missing_args_are_argument_errors(self):
        for args in (("worktree", "bad..branch", "--name", "T"), ("worktree", "--name", "T"),
                     ("worktree", "b", "--name"), ("worktree", "a", "b", "--name", "T"), ()):
            with self.subTest(args=args):
                self.assertEqual(run(self.root, *args).returncode, 2)


class IgnoreTest(RepoTestCase):
    def test_worktrees_dir_is_excluded_locally_once(self):
        self.assertEqual(self.worktree()["excluded"], ["1"])
        self.assertEqual(git(self.root, "status", "--porcelain"), "")
        self.assertEqual(self.worktree("feat/TEAM-2-x", "TEAM-2")["excluded"], ["0"])
        exclude = (self.root / ".git" / "info" / "exclude").read_text()
        self.assertEqual(exclude.count(".claude/worktrees/"), 1)
        self.assertFalse((self.root / ".gitignore").exists(), ".gitignore を書き換えた")

    def test_already_ignored_by_gitignore_is_left_alone(self):
        self.commit("ignore", {".gitignore": ".claude/\n"})
        before = (self.root / ".git" / "info" / "exclude").read_text()
        self.assertEqual(self.worktree()["excluded"], ["0"])
        self.assertEqual((self.root / ".git" / "info" / "exclude").read_text(), before)


class EnvCopyTest(RepoTestCase):
    def test_copies_untracked_env_files_up_to_depth_three(self):
        self.write(".env.local", "SECRET=1")
        self.write("apps/web/.env", "W=1")
        self.write("a/b/c/.env", "deep")
        out = self.worktree()
        wt = Path(out["worktree"][0])
        self.assertEqual(sorted(out.get("env_copied", [])), [".env.local", "apps/web/.env"])
        self.assertEqual((wt / ".env.local").read_text(), "SECRET=1")
        self.assertFalse((wt / "a/b/c/.env").exists())

    def test_skips_tracked_files_even_when_missing_from_the_worktree(self):
        git(self.root, "checkout", "-qb", "feat/OTHER-1")
        self.commit("other env", {".env.shared": "OTHER"})
        out = self.worktree()
        self.assertNotIn(".env.shared", out.get("env_copied", []))
        self.assertFalse((Path(out["worktree"][0]) / ".env.shared").exists())

    def test_skips_node_modules_and_dot_claude(self):
        self.write("node_modules/pkg/.env")
        self.write(".claude/.env")
        self.assertEqual(self.worktree().get("env_copied", []), [])

    def test_does_not_overwrite_an_existing_file(self):
        self.write(".env.local", "v1")
        wt = Path(self.worktree()["worktree"][0])
        self.write(".env.local", "v2")
        self.assertEqual(self.worktree().get("env_copied", []), [])
        self.assertEqual((wt / ".env.local").read_text(), "v1")


class InstallDetectTest(RepoTestCase):
    def install(self, files: dict[str, str]) -> list[str]:
        self.commit("lock", files)
        return self.worktree().get("install", [])

    def test_no_lockfile_no_command(self):
        self.assertEqual(self.worktree().get("install", []), [])

    def test_pnpm(self):
        self.assertEqual(self.install({"pnpm-lock.yaml": ""}), ["pnpm install --frozen-lockfile"])

    def test_npm(self):
        self.assertEqual(self.install({"package-lock.json": "{}"}), ["npm ci"])

    def test_pnpm_wins_over_npm_and_other_ecosystems_are_added(self):
        self.assertEqual(
            self.install({"pnpm-lock.yaml": "", "package-lock.json": "{}", "uv.lock": ""}),
            ["pnpm install --frozen-lockfile", "uv sync --frozen"])

    def test_lockfile_only_on_the_current_branch_is_not_used(self):
        git(self.root, "checkout", "-qb", "feat/OTHER-1")
        self.commit("lock", {"package-lock.json": "{}"})
        self.assertEqual(self.worktree().get("install", []), [])


class ExistingTest(RepoTestCase):
    """`existing <ISSUE-ID>`（start の Phase F2.5 が新規か続きかを決める材料）."""

    def one(self, out: dict[str, list[str]]) -> dict[str, str]:
        recs = self.records(out)
        self.assertEqual(len(recs), 1, out)
        return recs[0]

    # --- 黙る側（別の作業を Issue の作業と取り違えない）---

    def test_nothing_found_in_a_fresh_repo(self):
        self.assertEqual(self.existing(), {"found": ["0"]})

    def test_lookalike_and_unrelated_branches_are_not_matched(self):
        for b in ("feat/TEAM-12-x", "feat/XTEAM-1", "user/team-1-title", "feat/OTHER-1"):
            self.branch_with_commit(b)
        git(self.root, "update-ref", "refs/remotes/origin/feat/TEAM-10-y", self.main_sha)
        sibling = self.root.parent / "sibling"
        self.add_worktree("-b", "feat/OTHER-2", str(sibling))
        (sibling / "wip.txt").write_text("wip")
        self.assertEqual(self.existing(), {"found": ["0"]})
        # 鳴る側の対: 同じ repo に ID を含むブランチを 1 本足すと、それだけが出る
        git(self.root, "branch", "feat/TEAM-1-x")
        self.assertEqual(self.records(self.existing()), [{
            "worktree": "-", "branch": "feat/TEAM-1-x", "ahead": "0", "dirty": "-",
            "matched": "branch", "current": "0", "prunable": "-", "locked": "0",
            "head": self.main_sha}])

    def test_main_checkout_session_context_and_dirty_changes_are_not_work(self):
        """main で `/start {ID}` を呼ぶと Phase CTX がメイン側に issue_id を書く。main の変更は続きではない."""
        self.write_sc(self.root, "TEAM-1")
        (self.root / "a.txt").write_text("changed")
        self.write("new.txt")
        self.assertEqual(self.existing(), {"found": ["0"]})
        # 鳴る側の対: 同じ session-context を detached HEAD の worktree に置くと結び付く
        wt = self.root / ".claude" / "worktrees" / "happy-x"
        self.add_worktree("--detach", str(wt))
        self.write_sc(wt, "TEAM-1")
        self.assertEqual(self.one(self.existing()), {
            "worktree": str(wt), "branch": "detached", "ahead": "0", "dirty": "0",
            "matched": "session-context", "current": "0", "prunable": "-", "locked": "0",
            "head": self.main_sha})

    def test_session_context_on_a_branch_worktree_is_ignored(self):
        wt = self.root.parent / "sibling"
        self.add_worktree("-b", "feat/OTHER-1", str(wt))
        self.write_sc(wt, "TEAM-1")
        self.assertEqual(self.existing(), {"found": ["0"]})
        # 鳴る側の対: 同じ worktree を detached HEAD にすると session-context で結び付く
        git(wt, "checkout", "-q", "--detach")
        rec = self.one(self.existing())
        self.assertEqual((rec["matched"], rec["branch"]), ("session-context", "detached"))

    def test_session_context_of_another_issue_is_ignored(self):
        wt = self.root / ".claude" / "worktrees" / "happy-x"
        self.add_worktree("--detach", str(wt))
        (wt / ".claude").mkdir()
        (wt / ".claude" / "session-context.md").write_text('---\nissue_id: "TEAM-12"\n---\n')
        self.assertEqual(self.existing("TEAM-1"), {"found": ["0"]})
        self.assertEqual(self.one(self.existing("TEAM-12"))["matched"], "session-context")

    def test_untracked_files_under_dot_claude_are_not_counted_as_dirty(self):
        """start と hook が書くファイルを gitignore していない repo で、/start しただけの worktree を作業ありにしない."""
        self.commit("settings", {".claude/settings.json": "{}"})
        wt = self.root.parent / "sibling"
        self.add_worktree("-b", "feat/TEAM-1-x", str(wt))
        self.write_sc(wt, "TEAM-1")
        (wt / ".claude" / "events.jsonl").write_text("{}\n")
        self.assertEqual(self.one(self.existing())["dirty"], "0")
        # 鳴る側の対: .claude/ の下でも追跡済みのファイルの変更は数える（除くのは未追跡だけ）
        (wt / ".claude" / "settings.json").write_text('{"changed": 1}')
        self.assertEqual(self.one(self.existing())["dirty"], "1")
        # .claude/ の外の未追跡と追跡済みの変更も数える
        (wt / "x.txt").write_text("x")
        (wt / "a.txt").write_text("changed")
        self.assertEqual(self.one(self.existing())["dirty"], "3")

    def test_env_files_copied_by_worktree_are_not_counted_as_dirty(self):
        """worktree サブコマンドが写した .env* で、作った直後の worktree を作業ありにしない（新規の選択が出なくなる）."""
        self.commit("web", {"apps/web/index.js": ""})
        self.write(".env.local", "SECRET=1")
        self.write("apps/web/.env", "W=1")
        out = self.worktree()
        self.assertEqual(sorted(out["env_copied"]), [".env.local", "apps/web/.env"])
        wt = Path(out["worktree"][0])
        self.assertEqual(self.one(self.existing())["dirty"], "0")
        # 鳴る側の対: 写した後に中身が変われば数える（worktree 側でもメイン側でも）
        (wt / ".env.local").write_text("SECRET=2")
        self.assertEqual(self.one(self.existing())["dirty"], "1")
        self.write("apps/web/.env", "W=2")
        self.assertEqual(self.one(self.existing())["dirty"], "2")
        # .env* でない未追跡は、メイン側に同じ中身があっても数える
        self.write("notes.txt", "n")
        (wt / "notes.txt").write_text("n")
        self.assertEqual(self.one(self.existing())["dirty"], "3")
        # 通常のファイルでない .env*（壊れたリンク）は写したものではないので数える
        os.symlink("missing", wt / ".env.broken")
        self.assertEqual(self.one(self.existing())["dirty"], "4")

    def test_untracked_env_in_the_main_checkout_still_counts(self):
        """メインのチェックアウト自身は比べる相手が自分なので、未追跡の .env* も数える."""
        git(self.root, "checkout", "-qb", "feat/TEAM-1-x")
        self.assertEqual(self.one(self.existing())["dirty"], "0")
        self.write(".env.local", "SECRET=1")
        self.assertEqual(self.one(self.existing())["dirty"], "1")

    def test_failed_counts_are_reported_as_unknown_not_zero(self):
        """数えられなかった値を 0 と書くと作業なしに化ける。- は start が作業ありに倒す."""
        # まだコミットの無い HEAD（orphan のブランチ）は rev-list が 0000… を読めない
        wt = self.root.parent / "orphan"
        self.add_worktree("--detach", str(wt))
        git(wt, "checkout", "-q", "--orphan", "feat/TEAM-1-x")
        rec = self.one(self.existing())
        # porcelain の HEAD は 0000… — それを head= に出すと git branch <名前> 0000… を案内してしまう
        self.assertEqual((rec["ahead"], rec["head"], rec["worktree"]), ("-", "-", str(wt)))
        # 鳴る側の対: 1 つでもコミットがあれば数える
        self.commit("first", {"o.txt": "o"}, wt)
        rec = self.one(self.existing())
        self.assertEqual((rec["ahead"], rec["head"]), ("1", git(wt, "rev-parse", "HEAD")))
        # index が壊れた worktree は git status が失敗する
        self.assertEqual(self.one(self.existing())["dirty"], "0")
        (Path(git(wt, "rev-parse", "--absolute-git-dir")) / "index").write_text("garbage")
        self.assertEqual(self.one(self.existing())["dirty"], "-")

    def test_a_vanished_worktree_is_reported_as_prunable(self):
        """ディレクトリが消えた worktree のパスを worktree= に出さない（そこへ移ると壊れる）。ブランチだけの
        候補に見せると、start は git switch / worktree の作成に進んでどちらも already used で落ちる."""
        sibling = self.vanished_worktree()
        self.assertEqual(self.records(self.existing()), [{
            "worktree": "-", "branch": "feat/TEAM-1-x", "ahead": "0", "dirty": "-",
            "matched": "branch", "current": "0", "prunable": str(sibling), "locked": "0",
            "head": self.main_sha}])
        # 鳴る側の対: prune した後はブランチだけの候補になる
        git(self.root, "worktree", "prune")
        self.assertEqual(self.one(self.existing())["prunable"], "-")

    def test_a_vanished_locked_worktree_is_marked_locked(self):
        """locked な登録は prune で消えない。start が prune だけを案内しないよう locked=1 で知らせる."""
        sibling = self.vanished_worktree(locked=True)
        rec = self.one(self.existing())
        self.assertEqual((rec["worktree"], rec["prunable"], rec["locked"]), ("-", str(sibling), "1"))
        git(self.root, "worktree", "prune")
        self.assertEqual(self.one(self.existing())["prunable"], str(sibling))
        # 鳴る側の対: unlock してから prune すればブランチだけの候補になる
        git(self.root, "worktree", "unlock", str(sibling))
        git(self.root, "worktree", "prune")
        rec = self.one(self.existing())
        self.assertEqual((rec["prunable"], rec["locked"]), ("-", "0"))

    def test_locked_is_not_carried_over_to_the_next_worktree(self):
        """porcelain は worktree ごとに locked の行を持つ。前の worktree の値を次へ持ち越さない."""
        # git worktree list はパスの順に並べる（実測 git 2.50）ので、locked の方を先に置く
        self.vanished_worktree("feat/TEAM-1-a", self.root.parent / "a-locked", locked=True)
        self.vanished_worktree("feat/TEAM-1-b", self.root.parent / "b-open")
        self.assertEqual({r["branch"]: r["locked"] for r in self.records(self.existing())},
                         {"feat/TEAM-1-a": "1", "feat/TEAM-1-b": "0"})

    def test_a_locked_worktree_that_is_still_there_is_not_prunable(self):
        """locked は prune を止めるだけで、ディレクトリがあればそこへ移れる."""
        sibling = self.root.parent / "sibling"
        self.add_worktree("-b", "feat/TEAM-1-x", str(sibling))
        git(self.root, "worktree", "lock", str(sibling))
        rec = self.one(self.existing())
        self.assertEqual((rec["worktree"], rec["prunable"], rec["locked"]), (str(sibling), "-", "1"))

    def test_a_vanished_detached_worktree_reports_its_head(self):
        """prune の前に git branch で残すコミットを start が案内できるよう、head= に HEAD を出す."""
        wt = self.root / ".claude" / "worktrees" / "TEAM-1"
        self.add_worktree("--detach", str(wt))
        self.commit("w1", {"w1.txt": "1"}, wt)
        sha = git(wt, "rev-parse", "HEAD")
        shutil.rmtree(wt)
        rec = self.one(self.existing())
        self.assertEqual(
            {k: rec[k] for k in ("branch", "ahead", "matched", "prunable", "head")},
            {"branch": "detached", "ahead": "1", "matched": "path", "prunable": str(wt), "head": sha})
        # prune すると候補ごと消え（次の /start は新規になる）、そのコミットはどの ref からも辿れない
        git(self.root, "worktree", "prune")
        self.assertEqual(self.existing(), {"found": ["0"]})
        self.assertEqual(git(self.root, "for-each-ref", "--contains", sha), "")

    def test_a_vanished_worktree_is_found_without_the_prunable_note(self):
        """porcelain の `prunable` は git 2.31 から。無い git でもディレクトリの有無で見分ける."""
        real_git = shutil.which("git", path=ENV.get("PATH"))
        self.assertIsNotNone(real_git)
        bindir = self.root.parent / "bin"
        bindir.mkdir()
        stub = bindir / "git"
        stub.write_text('#!/bin/sh\ncase " $* " in *" worktree list "*)\n'
                        f'  "{real_git}" "$@" | grep -v "^prunable"; exit 0 ;;\nesac\n'
                        f'exec "{real_git}" "$@"\n')
        stub.chmod(0o755)
        sibling = self.root.parent / "sibling"
        self.add_worktree("-b", "feat/TEAM-1-x", str(sibling))
        shutil.rmtree(sibling)
        env = {**ENV, "PATH": f"{bindir}{os.pathsep}{ENV.get('PATH', '')}"}
        listed = subprocess.run(["git", "worktree", "list", "--porcelain"], cwd=self.root,
                                capture_output=True, text=True, env=env).stdout
        self.assertIn(f"worktree {sibling}", listed)
        self.assertNotIn("prunable", listed)
        res = subprocess.run(["bash", str(SCRIPT), "existing", "TEAM-1"], cwd=self.root,
                             capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        rec = self.one(parse(res.stdout))
        self.assertEqual((rec["worktree"], rec["prunable"]), ("-", str(sibling)))
        # worktree サブコマンドも同じ見分け方で、git に落とされる前に止まる
        res = subprocess.run(["bash", str(SCRIPT), "worktree", "feat/TEAM-1-x", "--name", "TEAM-1"],
                             cwd=self.root, capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertIn("git worktree prune", res.stderr)

    def test_unknown_default_branch_reports_ahead_as_dash(self):
        """既定ブランチが分からない回に 0 と書くと「作業なし」と取り違える."""
        git(self.root, "branch", "-m", "main", "trunk")
        self.branch_with_commit("feat/TEAM-1-x")
        self.assertEqual(self.one(self.existing())["ahead"], "-")

    def test_bad_issue_ids_are_argument_errors(self):
        """正規表現に埋め込む前に弾く."""
        for args in ((), ("team-1",), ("TEAM-",), ("TEAM-1.*",), ("-1",),
                     ("MY-TEAM-3",), ("2TEAM-3",), ("TEAM-1", "x")):
            with self.subTest(args=args):
                res = run(self.root, "existing", *args)
                self.assertEqual(res.returncode, 2, res.stderr)
                self.assertNotIn("found=", res.stdout)

    # --- 鳴る側 ---

    def test_digits_in_the_prefix_are_read(self):
        self.branch_with_commit("feat/TEAM2-3-x")
        self.assertEqual(self.one(self.existing("TEAM2-3"))["branch"], "feat/TEAM2-3-x")
        self.assertEqual(self.existing("TEAM-3")["found"], ["0"])

    def test_branch_checked_out_in_another_worktree_is_reported(self):
        elsewhere = self.root.parent / "elsewhere"
        self.add_worktree("-b", "feat/TEAM-1-x", str(elsewhere))
        self.commit("w1", {"w1.txt": "1"}, elsewhere)
        self.commit("w2", {"w2.txt": "2"}, elsewhere)
        (elsewhere / "wip.txt").write_text("wip")
        # ブランチだけの候補と二重に出さない
        self.assertEqual(self.records(self.existing()), [{
            "worktree": str(elsewhere), "branch": "feat/TEAM-1-x", "ahead": "2", "dirty": "1",
            "matched": "branch", "current": "0", "prunable": "-", "locked": "0",
            "head": git(elsewhere, "rev-parse", "HEAD")}])
        self.assertEqual(self.one(self.existing(cwd=elsewhere))["current"], "1")

    def test_issue_named_worktree_is_matched_even_when_detached(self):
        wt = self.root / ".claude" / "worktrees" / "TEAM-1"
        self.add_worktree("--detach", str(wt))
        self.commit("w1", {"w1.txt": "1"}, wt)
        rec = self.one(self.existing())
        self.assertEqual((rec["matched"], rec["branch"], rec["ahead"]), ("path", "detached", "1"))

    def test_id_at_either_end_of_the_name_is_matched(self):
        """`feat/TEAM-1`（F1 の例の形）と `TEAM-1-x`。境界の `$` と `^` はどちらも引用符の中で変異ツールが触らない."""
        git(self.root, "branch", "feat/TEAM-12")
        self.assertEqual(self.existing(), {"found": ["0"]})
        # 鳴る側の対: 末尾が ID の名前と、先頭が ID の名前
        git(self.root, "branch", "feat/TEAM-1")
        git(self.root, "branch", "TEAM-1-x")
        recs = self.records(self.existing())
        self.assertEqual(sorted(r["branch"] for r in recs), ["TEAM-1-x", "feat/TEAM-1"])
        self.assertEqual({r["matched"] for r in recs}, {"branch"})

    def test_worktree_made_by_branch_setup_matches_by_branch_and_path(self):
        self.worktree()
        self.assertEqual(self.one(self.existing())["matched"], "branch,path")

    def test_commits_already_on_origin_default_are_not_counted(self):
        """worktree は origin/<既定> から切るので、ローカルの main が遅れていても作業のコミットだけを数える."""
        self.commit("c2", {"c2.txt": "2"})
        git(self.root, "update-ref", "refs/remotes/origin/main", "HEAD")
        self.branch_with_commit("feat/TEAM-1-x")
        git(self.root, "reset", "-q", "--hard", self.main_sha)
        self.assertEqual(self.one(self.existing())["ahead"], "1")

    def test_remote_only_branch_is_reported_and_local_wins(self):
        sha = self.branch_with_commit("tmp")
        git(self.root, "update-ref", "refs/remotes/origin/feat/TEAM-1-r", sha)
        git(self.root, "branch", "-D", "tmp")
        self.assertEqual(self.records(self.existing()), [{
            "worktree": "-", "branch": "origin/feat/TEAM-1-r", "ahead": "1", "dirty": "-",
            "matched": "branch", "current": "0", "prunable": "-", "locked": "0", "head": sha}])
        # 同名のローカルができたら origin 側は重ねて出さない
        git(self.root, "branch", "feat/TEAM-1-r", "origin/feat/TEAM-1-r")
        self.assertEqual(self.one(self.existing())["branch"], "feat/TEAM-1-r")

    def test_main_checkout_on_the_issue_branch_is_current(self):
        git(self.root, "checkout", "-qb", "feat/TEAM-1-x")
        rec = self.one(self.existing())
        self.assertEqual((rec["worktree"], rec["current"]), (str(self.root), "1"))

    def test_candidates_are_ordered_worktree_then_local_then_remote(self):
        """辞書順と逆に名前を付け、並びが出力の規約から来ていることを見る."""
        self.add_worktree("-b", "feat/TEAM-1-c", str(self.root.parent / "sibling"))
        git(self.root, "branch", "feat/TEAM-1-b")
        git(self.root, "update-ref", "refs/remotes/origin/feat/TEAM-1-a", self.main_sha)
        # worktree が持つブランチと同名の origin のブランチは重ねて出さない
        git(self.root, "update-ref", "refs/remotes/origin/feat/TEAM-1-c", self.main_sha)
        self.assertEqual([r["branch"] for r in self.records(self.existing())],
                         ["feat/TEAM-1-c", "feat/TEAM-1-b", "origin/feat/TEAM-1-a"])

    def test_vanished_worktree_is_listed_with_the_worktrees_not_with_the_branches(self):
        """登録だけが残った worktree のブランチは worktree の並びに 1 回だけ出す（ブランチだけの候補と重ねない）.

        ブランチだけの並びは refname の辞書順なので、辞書順と逆に名前を付けて、どちらの並びから出たかを見る。
        """
        self.vanished_worktree("feat/TEAM-1-c")
        git(self.root, "branch", "feat/TEAM-1-b")
        recs = self.records(self.existing())
        self.assertEqual([(r["branch"], r["prunable"] != "-") for r in recs],
                         [("feat/TEAM-1-c", True), ("feat/TEAM-1-b", False)])


class WorktreesListTest(RepoTestCase):
    """`worktrees`（start の Phase D2 が「worktree で作業中」に出す一覧）."""

    def listed(self) -> list[tuple[str, str, str]]:
        res = run(self.root, "worktrees")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = parse(res.stdout)
        self.assertLessEqual(set(out), {"id", "branch", "worktree"}, out)
        ids, branches, paths = (out.get(k, []) for k in ("id", "branch", "worktree"))
        self.assertEqual(len(ids), len(branches))
        self.assertEqual(len(ids), len(paths))
        return list(zip(ids, branches, paths))

    def test_lists_linked_worktrees_whose_branch_has_an_issue_id(self):
        team = self.root.parent / "team"
        self.add_worktree("-b", "feat/TEAM-12-x", str(team))
        self.add_worktree("-b", "TEAM-3", str(self.root.parent / "bare-id"))
        digits = self.root.parent / "digits"
        self.add_worktree("-b", "feat/TEAM2-3-x", str(digits))
        self.write(".claude/indie/team2/project.md")
        # worktree どうしの並びは git worktree list の順（作った順とは限らない）なので並べ替えて比べる
        self.assertEqual(sorted(self.listed()), [
            ("TEAM-12", "feat/TEAM-12-x", str(team)),
            ("TEAM-3", "TEAM-3", str(self.root.parent / "bare-id")),
            ("TEAM2-3", "feat/TEAM2-3-x", str(digits))])

    def test_skips_main_detached_vanished_and_branches_without_an_id(self):
        git(self.root, "checkout", "-qb", "feat/MAIN-1-x")
        self.add_worktree("--detach", str(self.root.parent / "detached"))
        self.vanished_worktree("feat/GONE-1-x")
        for name, branch in (("lower", "user/team-1-title"), ("glued", "fix/abcTEAM-1"),
                             ("plain", "chore/cleanup")):
            self.add_worktree("-b", branch, str(self.root.parent / name))
        self.assertEqual(self.listed(), [])
        # 鳴る側の対: 同じ repo に ID を含むブランチの worktree を 1 つ足すと、それだけが出る
        self.add_worktree("-b", "feat/TEAM-1-x", str(self.root.parent / "team"))
        self.assertEqual([i for i, _, _ in self.listed()], ["TEAM-1"])

    def test_picks_the_word_whose_project_dir_exists(self):
        """ID の形の語が先にあっても、プロジェクトの dir がある方を ID にする（GitHub issue #849）."""
        for name, branch in (("a", "fix/H2-1-TEAM-3-y"), ("b", "fix/OTHER-9-TEAM-4-y"), ("c", "fix/S3-403-error")):
            self.add_worktree("-b", branch, str(self.root.parent / name))
        # dir がどこにも無ければ、接頭辞に数字の無い最初の語
        self.assertEqual(sorted(i for i, _, _ in self.listed()), ["OTHER-9", "TEAM-3"])
        self.write(".claude/linear/team/project.md")
        self.assertEqual(sorted(i for i, _, _ in self.listed()), ["TEAM-3", "TEAM-4"])

    def test_arguments_are_refused(self):
        self.assertEqual(run(self.root, "worktrees", "TEAM-1").returncode, 2)


def section(text: str, start: str, end: str) -> str:
    i = text.index(start)
    return text[i:text.index(end, i)]


class StartSkillContractTest(RepoTestCase):
    """start が読むキーと WORK_STATE が、スクリプトの出力・判定の正本とずれない."""

    STATES = ("none", "fresh", "here", "moved", "branch", "detached", "closed", "prunable")

    def test_dashboard_lists_worktrees_through_the_script(self):
        """D2 は porcelain を散文で読み分けず、スクリプトの出力を表示するだけにする（除外条件と ID の当て方がずれる）."""
        self.add_worktree("-b", "feat/TEAM-1-x", str(self.root.parent / "team"))
        res = run(self.root, "worktrees")
        self.assertEqual(res.returncode, 0, res.stderr)
        keys = set(parse(res.stdout))
        self.assertEqual(keys, {"id", "branch", "worktree"})
        d2 = section(flow_text(START), "### Phase D2:", "### Phase D2.5")
        self.assertIn('branch-setup.sh" worktrees', d2)
        self.assertNotIn("git worktree list", d2)
        for k in sorted(keys):
            with self.subTest(key=k):
                self.assertIn(f"`{k}=`", d2)

    def test_start_skill_names_every_key_the_script_prints(self):
        git(self.root, "branch", "feat/TEAM-1-x")
        keys = set(self.existing())
        self.assertEqual(keys, {"found", *KEYS})
        f25 = section(flow_text(START), "### Phase F2.5", "### Phase F3:")
        doc = EXISTING_DOC.read_text(encoding="utf-8")
        self.assertIn('branch-setup.sh" existing', f25)
        self.assertIn("skills/start/references/existing-work.md", f25)
        for k in sorted(keys):
            with self.subTest(key=k):
                self.assertIn(f"`{k}=`", f25)
                self.assertIn(f"`{k}=`", doc)

    def test_every_work_state_is_defined_and_handled_by_f7(self):
        skill = flow_text(START)
        f7 = section(skill, "### Phase F7", "\n---\n")
        table = section(EXISTING_DOC.read_text(encoding="utf-8"), "## 2.", "## 3.")
        for st in self.STATES:
            with self.subTest(state=st):
                self.assertIn(f"`{st}`", table)
                # F7 は単独の `here` と、分岐の見出しの `WORK_STATE = branch` の両方で書く
                self.assertRegex(f7, rf"`(WORK_STATE = )?{st}`")
                # F2.5 の要点の一覧にも並べる（F7 と表にだけ足して F2.5 から漏れた値を拾う）
                self.assertIn(f"`{st}`", section(skill, "### Phase F2.5", "### Phase F3:"))
        # F7 の節は Feature ブランチモードの終わりで閉じる（区切りの `---` を落とすと Phase CTX まで F7 に数え、F7 から漏れた値を拾えない）
        self.assertNotIn("### Phase CTX", f7)
        self.assertNotIn("## セッションコンテキスト書き出し", f7)

    #: Phase CTX が session-context を書かない WORK_STATE（start の Phase CTX（skills/start/references/modes/session-context-write.md）と existing-work.md の表）
    NO_CTX = ("detached", "closed", "prunable")

    def test_phase_ctx_is_skipped_where_writing_would_make_this_checkout_current(self):
        """detached HEAD の今のチェックアウトに Phase CTX が issue_id を書くと、次の /start でそこが current=1 になる.

        existing-work.md の表は current=1 の行が detached より先に当たるので、書くと detached の歯止めが
        1 回目の /start でしか効かない。前提をスクリプトで確かめてから、Phase CTX のスキップ条件を見る。
        スキップする値は過不足なく見る — here / fresh などで書かないと code-review と issue-band が Issue を引けない.
        """
        other = self.root / ".claude" / "worktrees" / "happy-a"
        self.add_worktree("--detach", str(other))
        self.commit("w1", {"w1.txt": "1"}, other)
        self.write_sc(other, "TEAM-1")
        here = self.root / ".claude" / "worktrees" / "happy-b"
        self.add_worktree("--detach", str(here))
        cols = ("worktree", "current", "ahead")
        self.assertEqual([tuple(r[k] for k in cols) for r in self.records(self.existing(cwd=here))],
                         [(str(other), "0", "1")])
        # 鳴る側の対: Phase CTX の形で今のチェックアウトに書くと、作業の無いここが current=1 の候補になる
        self.write_sc(here, "TEAM-1")
        self.assertEqual(sorted(tuple(r[k] for k in cols) for r in self.records(self.existing(cwd=here))),
                         sorted([(str(other), "0", "1"), (str(here), "1", "0")]))

        ctx = section(flow_text(START), "### Phase CTX", "1. 以下の情報")
        m = re.search(r"`WORK_STATE`[^。\n]*?が ((?:`[a-z]+` / )*`[a-z]+`) の回もスキップする", ctx)
        self.assertIsNotNone(m, "Phase CTX のスキップ条件に WORK_STATE が無い")
        self.assertEqual(set(re.findall(r"`([a-z]+)`", m.group(1))), set(self.NO_CTX))
        self.assertIn("決め直した後の値", ctx, "F7 で決め直した回にどの値で判断するかが無い")
        self.assertIn("`current=1`", ctx, "スキップする理由が無い")
        # F7 の冒頭（closed / detached / prunable で黙る段落）も同じことを言う
        f7_head = section(flow_text(START), "### Phase F7", "**`TASK_INTENT = new`")
        self.assertIn("Phase CTX も書かない", f7_head)

    def test_phase_ctx_timing_is_the_f7_close_from_every_entry(self):
        """Phase CTX を書く時機（F7 の締め。F6 の後には書かない）を、Phase CTX・SKILL.md の Feature ブランチモード・F7 の節のどれからも引ける（#566）.

        F7 は feature-dev・軽量フローへ処理を渡して start に戻らないので、時機が F7 の側に無いと起動した後に書く
        (= 書かない) か、ブランチを作る前に書いて `branch:` が古くなる。起動する 2 つの選択肢の行にも置く.
        """
        skill_raw = START.read_text(encoding="utf-8")
        mode = section(skill_raw, "## Feature ブランチモード", "入ったら最初に")
        self.assertIn("F7 の締め", mode)
        self.assertIn("F6 の後・F7 の前には書かない", mode)

        flow = flow_text(START)
        ctx = section(flow, "### Phase CTX", "1. 以下の情報")
        self.assertIn("F7 の締め", ctx)
        self.assertIn("F6 の後・F7 の前には書かない", ctx)
        self.assertIn("決め直さなかった回も同じ", ctx)

        f7 = section(flow, "### Phase F7", "\n---\n")
        block = section(f7, "**Phase CTX の書き出し**", "\n\n")
        self.assertIn("F7 の締め", block)
        self.assertIn("F6 の後", block)
        for option in ("「feature-dev」→", "「軽量フロー」→"):
            with self.subTest(option=option):
                line = next(ln for ln in f7.splitlines() if ln.startswith(f"- {option}"))
                self.assertIn("「Phase CTX の書き出し」を行う", line)
                # 「ブランチ未作成なら」の条件の外に置く（worktree へ移り済みの fresh でも書く）
                self.assertIn("作った・移った回も", line)
                # ブランチ作成を「スキップ」した回は書かない（#580）
                self.assertIn("ブランチ作成を「スキップ」した回は書かない", line)

    def test_phase_ctx_skips_branch_creation_skipped_before_launch(self):
        """`none` / ブランチだけの `fresh` で、feature-dev・軽量フローの前のブランチ作成を「スキップ」した回は Phase CTX を書かない（#580）.

        ブランチは利用者が後で自分で作るので、今のチェックアウトに書くと `branch:` が後で作るブランチと合わない。
        Phase CTX の書かない条件・F7 の締めの節・existing-work.md の表の `none` / `fresh` の行の 3 か所で揃える。
        黙る側の対: 「自分で進める」・`continue`・`feature_dev_plan:` の回は書く側に残す（detached HEAD の worktree を
        Issue に結び付ける手がかりが session-context だけのため）.
        """
        flow = flow_text(START)
        ctx = section(flow, "### Phase CTX", "1. 以下の情報")
        line = next(ln for ln in ctx.splitlines() if "#580" in ln)
        self.assertIn("`none`", line)
        self.assertIn("ブランチだけの `fresh`", line)
        self.assertIn("「スキップ」した回もスキップする", line)
        self.assertIn("書く（", line)
        f7 = section(flow, "### Phase F7", "\n---\n")
        block = section(f7, "**Phase CTX の書き出し**", "\n\n")
        self.assertIn("「ブランチ未作成のとき」でブランチ作成を「スキップ」した回", block)
        self.assertNotIn("「自分で進める」", block)
        table = section(EXISTING_DOC.read_text(encoding="utf-8"), "## 2.", "## 3.")
        for marker in ("| `none` |", "ブランチだけなら移らず"):
            with self.subTest(row=marker):
                row = next(ln for ln in table.splitlines() if marker in ln)
                self.assertIn("「スキップ」した回は Phase CTX を書かない / GitHub issue #580", row)

    def test_phase_ctx_skips_branch_left_unswitched(self):
        """`branch` でブランチ作成を「スキップ」して移らなかった回も Phase CTX を書かない（#566）.

        作業はそのブランチにあり今のチェックアウトには無い。今のチェックアウトが detached HEAD の worktree なら、書くと `detached` と同じく次の /start で
        ここが current=1 の候補になって `fresh` に決まる。Phase CTX・F7 の締めの節・existing-work.md の表の 3 か所で揃える.
        """
        flow = flow_text(START)
        ctx = section(flow, "### Phase CTX", "1. 以下の情報")
        self.assertIn("`branch` で作業のあるブランチへ移らなかった回", ctx)
        f7 = section(flow, "### Phase F7", "\n---\n")
        block = section(f7, "**Phase CTX の書き出し**", "\n\n")
        self.assertIn("`branch` で移らなかった回", block)
        table = section(EXISTING_DOC.read_text(encoding="utf-8"), "## 2.", "## 3.")
        row = next(ln for ln in table.splitlines() if "`branch` は F7 でそのブランチへ移る" in ln)
        self.assertIn("移らなかった回は Phase CTX を書かない", row)

    def test_existing_work_rows_say_where_phase_ctx_is_not_written(self):
        """表の行のうち NO_CTX に決まりうる行だけが「Phase CTX は書かない」と無条件に書く（here / fresh / none の行は既定で書く側。#580 の条件付きの除外は「を書かない」と書き分ける）."""
        table = section(EXISTING_DOC.read_text(encoding="utf-8"), "## 2.", "## 3.")
        rows = []
        for ln in table.splitlines():
            cells = ln.split("|")
            if not ln.startswith("| ") or len(cells) < 5:
                continue
            states = set(re.findall(r"`([a-z]+)`", cells[2])) & set(self.STATES)
            if states:
                rows.append((states, cells[3]))
        self.assertEqual(set().union(*(s for s, _ in rows)), set(self.STATES), rows)
        for states, how in rows:
            with self.subTest(states=sorted(states)):
                if states & set(self.NO_CTX):
                    self.assertIn("Phase CTX は書かない", how)
                else:
                    self.assertNotIn("Phase CTX は書かない", how)

    def test_discard_guidance_names_every_clue_that_keeps_the_candidate(self):
        """既存を捨てたいと言われた回の案内は、候補を結び付ける手がかり（matched=）を全部挙げる（#305）.

        ブランチの名前を変えるだけでは `.claude/worktrees/<ID>` のパスと origin に push 済みのブランチが残り、
        案内どおりにしても次の /start でまた同じ候補に決まる。前提をスクリプトで確かめてから文言を見る.
        """
        seen: set[str] = set()

        def candidates() -> list[tuple[str, str]]:
            recs = self.records(self.existing())
            seen.update(m for r in recs for m in r["matched"].split(","))
            return sorted((r["branch"], r["matched"]) for r in recs)

        wt = Path(self.worktree()["worktree"][0])
        self.commit("w1", {"w1.txt": "1"}, wt)
        git(self.root, "update-ref", "refs/remotes/origin/feat/TEAM-1-x", git(wt, "rev-parse", "HEAD"))
        # 鳴る側: ローカルの名前を変えても、パスと origin のブランチで候補に残る
        git(self.root, "branch", "-m", "feat/TEAM-1-x", "feat/renamed")
        self.assertEqual(candidates(), [("feat/renamed", "path"), ("origin/feat/TEAM-1-x", "branch")])
        git(self.root, "worktree", "move", str(wt), str(self.root.parent / "renamed"))
        self.assertEqual(candidates(), [("origin/feat/TEAM-1-x", "branch")])
        # 黙る側の対: 手がかりがどれも残らなければ該当なし（次の /start は none で新規になる）
        git(self.root, "update-ref", "-d", "refs/remotes/origin/feat/TEAM-1-x")
        self.assertEqual(self.existing(), {"found": ["0"]})
        # detached HEAD の worktree は、パスを動かしても session-context で結び付く
        det = self.root / ".claude" / "worktrees" / "TEAM-1"
        self.add_worktree("--detach", str(det))
        self.commit("w2", {"w2.txt": "2"}, det)
        self.write_sc(det, "TEAM-1")
        moved = self.root.parent / "moved"
        git(self.root, "worktree", "move", str(det), str(moved))
        self.assertEqual(candidates(), [("detached", "session-context")])
        (moved / ".claude" / "session-context.md").unlink()
        self.assertEqual(self.existing(), {"found": ["0"]})

        #: matched= の値ごとに、それを外す手順の行にだけ出る語
        clues = {"branch": "`origin/<名前>`", "path": "`.claude/worktrees/<ID>`",
                 "session-context": "`.claude/session-context.md`"}
        self.assertEqual(set(clues), seen)
        lines = section(EXISTING_DOC.read_text(encoding="utf-8"), "## 2.", "## 3.").splitlines()
        i = next((n for n, ln in enumerate(lines) if "既存は捨てて新しく始めたい" in ln), None)
        self.assertIsNotNone(i, "既存を捨てたいと言われた回の案内が無い")
        self.assertIn("どれも残らなければ `none`", lines[i])
        self.assertNotIn("候補が無くなれば", lines[i])
        subs = []
        for ln in lines[i + 1:]:
            if not ln.startswith("  - "):
                break
            subs.append(ln)
        self.assertEqual(len(subs), len(clues), subs)
        for m, marker in clues.items():
            with self.subTest(matched=m):
                self.assertEqual(sum(marker in s for s in subs), 1, subs)
        by_clue = {m: next(s for s in subs if marker in s) for m, marker in clues.items()}
        self.assertIn("こちらで打たない", by_clue["branch"])
        for cmd in ("`git worktree remove`", "`git worktree move`"):
            self.assertIn(cmd, by_clue["path"])


def states_in(text: str) -> set[str]:
    """text の中の `値` のうち、WORK_STATE の値だけを取り出す."""
    return set(re.findall(r"`([a-z]+)`", text)) & set(StartSkillContractTest.STATES)


class StartNewIntentContractTest(unittest.TestCase):
    """TASK_INTENT = new でも、F2.5 が既存の作業を見つけた回は着手の選択 UI もブランチ作成も無い（#305 の完了条件 2）.

    既存の作業が無い回（none / fresh）は work-mode.md の判断基準で進め方を決め、決めきれない回だけ聞く（#587・#816）。
    同名 command なので `Skill` で呼んでも command 本文が先に注入される（#219）。SKILL.md と command の両方を見る.
    """

    WORK = {"here", "moved", "branch"}
    NO_WORK = {"none", "fresh"}
    LIST = r"((?:`[a-z]+` / )*`[a-z]+`)"

    def new_section(self) -> str:
        return section(flow_text(START), "**`TASK_INTENT = new` のとき", "```")

    def test_f7_asks_only_when_there_is_no_existing_work(self):
        s = self.new_section()
        head = s.splitlines()[0]
        self.assertIn("決めきれない回だけ、同 doc の「決めた後」に従って聞く", head)
        self.assertIn("work-mode.md", head)
        self.assertEqual(states_in(head), self.NO_WORK)
        m = re.search(rf"見つかった回（{self.LIST}）だけで、そのときは選択 UI を出さずブランチも作らず、続きとして扱う", s)
        self.assertIsNotNone(m, "既存の作業がある回に選択 UI を出さないことが書かれていない")
        self.assertEqual(states_in(m.group(1)), self.WORK)
        self.assertIn("`auto` の 2・3 と同じく", s, "auto の続きの扱い（進捗が未記入なら案内）にそろえていない")
        self.assertIn("続き（引数は新規）", s)
        self.assertIn("既存は捨てて新しく始めたい", s)
        self.assertNotIn("この選択は出す", s)
        skill = flow_text(START)
        # new + branch でも選択を出す前提だった旧い文（選択より先にブランチへ移る）が残っていない
        self.assertNotIn("進め方の選択より先に行う", skill)
        # 続きとして扱う new の案内も、auto の 2 と同じく F6 の冒頭に置く
        placement = section(skill, "**表示位置**", "\n")
        self.assertIn("（`auto` の 2 と、既存の作業がある `new`）", placement)
        self.assertIn("冒頭", placement)

    def test_command_body_agrees_with_f7(self):
        body = START_COMMAND.read_text(encoding="utf-8")
        line = next((ln for ln in body.splitlines() if ln.startswith("- 新規着手の場合")), None)
        self.assertIsNotNone(line, "command 本文に新規着手の行が無い")
        asks = re.search(rf"見つからなければ（{self.LIST}）、Phase F7 で \*\*進め方を決める\*\*こと（[^\n]*決めきれない回だけ", line)
        self.assertIsNotNone(asks, line)
        self.assertEqual(states_in(asks.group(1)), self.NO_WORK)
        silent = re.search(rf"見つかったら（{self.LIST}）、\*\*確認を出さずブランチも作らず、続きとして扱う\*\*", line)
        self.assertIsNotNone(silent, line)
        self.assertEqual(states_in(silent.group(1)), self.WORK)
        self.assertIn("続き（引数は新規）", line)
        self.assertIn("既存を捨てて新しく始めたいと言われたら、こちらでは消さずに手順を案内する", line)
        self.assertNotIn("既存のコミットがあっても確認は出す", body)

    def test_descriptions_of_skill_and_command_say_the_same(self):
        """router に載るのは command の description（#206）。片方だけ直すと選択の挙動と本文がずれる."""
        phrase = "新規着手で既存の作業が無ければ進め方を Issue と会話から決め（決めきれなければ確認を出す）"
        for path in (START, START_COMMAND):
            with self.subTest(path=path.name):
                desc = section(path.read_text(encoding="utf-8"), "description:", "allowed-tools:")
                self.assertIn(phrase, desc)

    def test_existing_work_doc_names_the_mismatch_and_the_discard_request(self):
        doc = EXISTING_DOC.read_text(encoding="utf-8")
        line = next((ln for ln in section(doc, "## 4.", "## 5.").splitlines()
                     if ln.startswith("- `TASK_INTENT = new`")), None)
        self.assertIsNotNone(line, "判定行の書式に TASK_INTENT = new の食い違いの書き方が無い")
        self.assertIn("続き（引数は新規）", line)
        self.assertIn("着手の選択は出さず", line)
        self.assertEqual(states_in(line), self.WORK)
        redecide = next((ln for ln in section(doc, "## 2.", "## 3.").splitlines()
                         if "既存は捨てて新しく始めたい" in ln), None)
        self.assertIsNotNone(redecide, "既存を捨てたいと言われた回の決め直しが無い")
        self.assertIn("こちらで消さない", redecide)
        self.assertIn("済ませた後の /start で決め直す", redecide)


class StartPointContractTest(unittest.TestCase):
    """別の作業のブランチにいる回に、推奨のまま答えればそのコミットが入らない（GitHub issue #849）."""

    def test_branch_doc_recommends_and_starts_from_the_default_branch(self):
        text = BRANCH_DOC.read_text(encoding="utf-8")
        keys = section(text, "## 1.", "## 2.")
        for key in ("`ahead`", "`base`"):
            self.assertIn(key, keys)
        sec = section(text, "## 2.", "## 3.")
        self.assertRegex(sec, r"(?m)^- `ahead` が 1 以上 → \*\*worktree を推奨\*\*")
        self.assertIn('branch-setup.sh" cut "{BRANCH}" --base "{base}"` に 1 と同じ `--carry` を付けて', sec)
        self.assertRegex(sec, r"前の作業の上に積むのは、利用者がそう言った回だけ.*\n*.*")
        self.assertIn("起点を外してやり直さずに", sec)

    def test_branch_doc_keeps_what_the_default_branch_lacks(self):
        """既定ブランチから切ると失うもの（この Issue のコミット・Issue ファイル）を残す."""
        text = BRANCH_DOC.read_text(encoding="utf-8")
        sec = section(text, "## 2.", "## 3.")
        self.assertRegex(sec, r"`here` / `moved` で、今が detached HEAD）→ `ahead` を 0 として扱い")
        self.assertRegex(sec, r"\*\*`overlap` が 1 以上\*\*[^\n]*→ 「このチェックアウトで切る」を選択肢から外し")
        self.assertIn('--base "$(git rev-parse HEAD)"', sec)
        for name, body in (("1", section(text, "## 1.", "## 2.")), ("3", section(text, "## 3.", "## 4."))):
            with self.subTest(section=name):
                self.assertIn('--carry "{Issue ファイル}"', body)
        for key in ("`carried=`", "`diverged=`"):
            self.assertIn(key, sec)
        guide = sec[sec.index("**スキップした回の案内**"):]
        self.assertIn("git checkout --no-overwrite-ignore --no-track -b {BRANCH} {base}", guide)

    def test_lightweight_flow_verifies_again_on_the_new_base(self):
        flow = (START.parent / "references" / "lightweight-flow.md").read_text(encoding="utf-8")
        step6 = section(flow, "### Step 6", "### Step 7")
        self.assertRegex(step6, r"既定ブランチを起点に切り直した[\s\S]*Step 2（検証）をもう一度通す")

    def test_callers_leave_the_recommendation_to_the_branch_doc(self):
        for path in (ISSUE_CREATE, FOLLOW_UP):
            with self.subTest(path=path):
                text = path.read_text(encoding="utf-8")
                self.assertIn("どこに作るかは同 doc の 2 で 1 回聞く", text)
                self.assertNotIn("あれば worktree を推奨", text)


class IssueIdShapeTest(unittest.TestCase):
    """ID を読む側の式がそろい、init が受け付けるスラッグがどれも読める（GitHub issue #849）."""

    PLUGIN = REPO / "issue-workflow"

    def test_every_reader_uses_the_same_shape(self):
        want, seen = "[A-Z][A-Z0-9]*", 0
        for path in sorted(self.PLUGIN.rglob("*")):
            if path.suffix not in (".md", ".sh", ".py", ".ts", ".tsx") or path.name == "CHANGELOG.md":
                continue
            for m in re.finditer(r"((?:\[A-Z[^\]]*\][*+]?)+)-(?:\\d|\[0-9\])\+", path.read_text(encoding="utf-8")):
                seen += 1
                with self.subTest(path=path, found=m.group(0)):
                    self.assertEqual(m.group(1), want)
        self.assertGreater(seen, 10, "読む側の式を拾えていない")

    def test_slugs_accepted_by_init_are_readable(self):
        shape = (self.PLUGIN / "references" / "issue-id.md").read_text(encoding="utf-8")
        init = (self.PLUGIN / "skills" / "init" / "SKILL.md").read_text(encoding="utf-8")
        slug_re = "[a-z][a-z0-9]*"
        self.assertIn(f"`{slug_re}`", init)
        self.assertIn(f"`{slug_re}`", shape)
        self.assertNotIn("英数字とハイフンのみ", init)
        id_re = re.search(r"\*\*Issue ID\*\*: `([^`]+)`", shape).group(1)
        for slug, ok in (("team", True), ("team2", True), ("my-team", False), ("2team", False)):
            with self.subTest(slug=slug):
                self.assertEqual(bool(re.fullmatch(slug_re, slug)), ok)
                if ok:
                    got = re.search(id_re, f"feat/{slug.upper()}-3-x")
                    self.assertEqual(got.group(0), f"{slug.upper()}-3")

    def test_hyphenated_slug_is_guided_not_rewritten(self):
        shape = (self.PLUGIN / "references" / "issue-id.md").read_text(encoding="utf-8")
        self.assertIn("データもブランチもこちらでは書き換えない", shape)
        for path in (START, START.parent / "references" / "modes" / "feature-branch.md",
                     self.PLUGIN / "skills" / "init" / "SKILL.md"):
            with self.subTest(path=path):
                self.assertIn("references/issue-id.md", path.read_text(encoding="utf-8"))


class SkipChoiceContractTest(unittest.TestCase):
    """「スキップ」を選んだ回も、書いたファイルの置き場所を伝える（GitHub issue #392）.

    3 つの選択肢のうち「スキップ」だけ DATA_DIR の扱いが抜けていた。手で切った worktree に
    Issue ファイルが入らず、counter.txt も古い版のまま作業が進む。
    """

    def test_branch_doc_tells_where_the_written_files_are(self):
        sec = section(BRANCH_DOC.read_text(encoding="utf-8"), "## 2.", "## 3.")
        self.assertNotIn("「スキップ」→ 何もしない", sec)
        self.assertIn("「スキップ」→ ブランチは作らず、下の「スキップした回の案内」を出して終わる", sec)
        guide = sec[sec.index("**スキップした回の案内**"):]
        for phrase in ("5 の DATA_DIR の項と同じ判定", "`counter.txt`", "絶対パスで挙げ",
                       "同じパスへ写して", "写さなくてよい", "gitignore している repo ではファイルの置き場所を案内しない",
                       "作った・書き換えた内容が入っていない"):
            self.assertIn(phrase, guide)
        # 書き換えたファイルは worktree に古い版がある。「無い」と書くと写さずに古い採番をコミットされる
        self.assertNotIn("書いたチェックアウトにしか無く", guide)

    def test_issue_create_points_to_the_guide(self):
        phase7 = section(ISSUE_CREATE.read_text(encoding="utf-8"), "### Phase 7", "### Phase 8")
        self.assertIn("「スキップ」を選んだ回の案内は同 doc が正本", phase7)


class FollowUpPromoteContractTest(unittest.TestCase):
    """follow-up の promote も branch-setup.md の手順でブランチを作る（GitHub issue #398）.

    promote は自前の「作成する / スキップ」を持ち、worktree の選択肢も「スキップ」の案内も無かった。
    """

    def test_promote_points_to_the_branch_doc_after_updating_the_follow_up(self):
        text = FOLLOW_UP.read_text(encoding="utf-8")
        p5 = section(text, "### P5", "### P6")
        self.assertNotIn('label: "作成する"', p5)
        self.assertIn("P6.5 で作る", p5)
        p65 = section(text, "### P6.5", "### P7")
        self.assertIn("`${CLAUDE_PLUGIN_ROOT}/references/branch-setup.md` を Read", p65)
        self.assertIn("「スキップ」を選んだ回の案内は同 doc が正本", p65)
        # 写す対象を同 doc が決められるよう、書いたファイルを列挙する
        for name in ("Issue ファイル", "`counter.txt`", "follow-up ファイル"):
            self.assertIn(name, p65)
        # P6 の書き換えが済んでからブランチを作る（先に移ると follow-up ファイルが写らない）
        self.assertLess(text.index("### P6:"), text.index("### P6.5"))

    def test_branch_doc_covers_follow_up(self):
        doc = BRANCH_DOC.read_text(encoding="utf-8")
        self.assertIn("follow-up の promote（Phase P6.5）", doc.splitlines()[2])
        self.assertIn("idea → `feat`", section(doc, "## 0.", "## 1."))
        self.assertIn("follow-up ファイル", section(doc, "## 2.", "## 3."))

    def test_promote_can_move_into_a_worktree(self):
        for path in (FOLLOW_UP, REPO / "issue-workflow" / "commands" / "follow-up.md"):
            front = path.read_text(encoding="utf-8").split("---")[1]
            self.assertIn("- EnterWorktree", front, path)


if __name__ == "__main__":
    unittest.main()

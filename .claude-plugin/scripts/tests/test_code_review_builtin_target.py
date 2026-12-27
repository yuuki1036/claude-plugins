#!/usr/bin/env python3
"""`code-review/scripts/builtin-target.sh` の回帰テスト（GitHub issue #691）.

self-review が組み込みの `/code-review` に渡す target を git の状態から決める。誤ると組み込みは
**エラーを出さずに別の範囲を見る**（push 済みの commit を飛ばす・staged より広く見る）ので、
どの状態でどの mode になるかを使い捨てリポジトリで固定する。

期待値はテスト側で独立に書く（スクリプトの出力から組み立てない）。
git は `TempGitRepo` の口だけで叩く（`test_git_env_isolation` の規約）。
"""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from hook_harness import ROOT, TempGitRepo

SCRIPT = ROOT / "code-review" / "scripts" / "builtin-target.sh"
FIXED = "high --include-nits --include-pre-existing --max-findings all"


class BuiltinTargetTest(unittest.TestCase):
    def setUp(self) -> None:
        self._repo = TempGitRepo()
        self.root = self._repo.__enter__()
        self.addCleanup(self._repo.__exit__, None, None, None)
        self.repo = TempGitRepo.at(self.root)
        self.repo.commit("init", body="0\n")
        # init.defaultBranch は開発機の global config 次第なので、名前を固定する
        self.repo.git("branch", "-M", "main")
        self.repo.branch("feat")

    def run_script(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        env = dict(TempGitRepo.ENV)
        env.pop("LC_ALL", None)
        env["LC_CTYPE"] = "C.UTF-8"
        return subprocess.run(["bash", str(SCRIPT), *args], cwd=str(cwd or self.root),
                              capture_output=True, text=True, env=env, timeout=60)

    def kv(self, *args: str, cwd: Path | None = None) -> dict[str, str]:
        res = self.run_script(*args, cwd=cwd)
        self.assertEqual(res.returncode, 0, res.stderr)
        pairs = {}
        for line in res.stdout.splitlines():
            k, _, v = line.partition("=")
            pairs[k] = v
        self.assertEqual(set(pairs), {"builtin_args", "builtin_target_mode", "builtin_target",
                                      "pushed_skipped", "default_base_differs", "staged_wider"}, res.stdout)
        return pairs

    def touch(self, *paths: str) -> None:
        """delta に挙げるパスを作業ツリーに置く（削除したファイルは target から落とすので）."""
        for rel in paths:
            f = self.root / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("x\n", encoding="utf-8")

    def abs_paths(self, *rels: str) -> str:
        """target に並ぶはずの絶対パス。git は最上位を実体のパスで返すので、macOS の `/var` の symlink を解いておく."""
        return " ".join(str(self.root.resolve() / rel) for rel in rels)

    def write_list(self, name: str, body: str) -> str:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Path(tmp.name) / name
        p.write_text(body, encoding="utf-8")
        return str(p)

    def push_upstream(self) -> None:
        """今の HEAD を push したことにする（remote を張り、追跡参照と upstream の config だけを作る）."""
        self.repo.add_remote()
        self.repo.git("update-ref", "refs/remotes/origin/feat", "HEAD")
        self.repo.git("config", "branch.feat.remote", "origin")
        self.repo.git("config", "branch.feat.merge", "refs/heads/feat")

    # ---- range / default -------------------------------------------------

    def test_clean_branch_is_the_range_from_base(self):
        self.repo.commit("c1", body="1\n")
        out = self.kv("--base", "main")
        self.assertEqual(out, {
            "builtin_args": FIXED + " main...HEAD",
            "builtin_target_mode": "range",
            "builtin_target": "main...HEAD",
            "pushed_skipped": "0",
            "default_base_differs": "0",
            "staged_wider": "0",
        })

    def test_untracked_file_alone_keeps_the_range(self):
        """未コミットの変更は追跡ファイルの staged / unstaged だけで数える（untracked だけなら range）."""
        self.repo.commit("c1", body="1\n")
        (self.root / "new.txt").write_text("n\n", encoding="utf-8")
        self.assertEqual(self.kv("--base", "main")["builtin_target_mode"], "range")

    def test_uncommitted_change_without_upstream_is_default(self):
        self.repo.commit("c1", body="1\n")
        (self.root / "f.txt").write_text("dirty\n", encoding="utf-8")
        out = self.kv("--base", "main")
        self.assertEqual(out, {
            "builtin_args": FIXED,
            "builtin_target_mode": "default",
            "builtin_target": "",
            "pushed_skipped": "0",
            "default_base_differs": "unknown",
            "staged_wider": "0",
        })

    def test_staged_new_file_counts_as_uncommitted(self):
        self.repo.commit("c1", body="1\n")
        (self.root / "new.txt").write_text("n\n", encoding="utf-8")
        self.repo.stage()
        self.assertEqual(self.kv("--base", "main")["builtin_target_mode"], "default")

    def test_pushed_commits_are_counted_when_the_target_is_omitted(self):
        self.repo.commit("c1", body="1\n")
        self.repo.commit("c2", body="2\n")
        self.push_upstream()
        self.repo.commit("c3", body="3\n")
        (self.root / "f.txt").write_text("dirty\n", encoding="utf-8")
        out = self.kv("--base", "main")
        self.assertEqual(out["builtin_target_mode"], "default")
        self.assertEqual(out["builtin_target"], "")
        self.assertEqual(out["pushed_skipped"], "2")

    def test_base_other_than_origin_default_is_flagged_when_the_target_is_omitted(self):
        """組み込みは target を省くと origin の既定ブランチから見るので、base が別のブランチなら 1."""
        self.repo.add_remote()
        self.repo.git("update-ref", "refs/remotes/origin/main", "main")
        self.repo.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        self.repo.branch("develop")
        self.repo.commit("d1", body="d\n")
        self.repo.branch("topic")
        self.repo.commit("t1", body="t\n")
        (self.root / "f.txt").write_text("dirty\n", encoding="utf-8")
        self.assertEqual(self.kv("--base", "develop")["default_base_differs"], "1")
        self.assertEqual(self.kv("--base", "main")["default_base_differs"], "0")

    def test_base_difference_is_not_flagged_for_the_range(self):
        self.repo.add_remote()
        self.repo.git("update-ref", "refs/remotes/origin/main", "main")
        self.repo.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        self.repo.branch("develop")
        self.repo.commit("d1", body="d\n")
        out = self.kv("--base", "develop")
        self.assertEqual(out["builtin_target_mode"], "range")
        self.assertEqual(out["default_base_differs"], "0")

    def test_pushed_commits_are_not_counted_for_the_range(self):
        """target を渡す回は組み込みが upstream と比べないので、push 済みがあっても 0."""
        self.repo.commit("c1", body="1\n")
        self.push_upstream()
        out = self.kv("--base", "main")
        self.assertEqual(out["builtin_target_mode"], "range")
        self.assertEqual(out["pushed_skipped"], "0")

    def test_origin_base_closer_to_head_is_used_in_the_range(self):
        """ローカルの base が origin より遅れていれば、self-review の diff と同じく origin 側を起点にする（lib/diff-base.sh）."""
        self.repo.checkout("main")
        self.repo.commit("m1", body="m1\n")
        self.repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.repo.git("branch", "-f", "feat2", "HEAD")
        self.repo.git("update-ref", "refs/heads/main", "HEAD~1")
        self.repo.checkout("feat2")
        self.repo.commit("c1", body="1\n")
        out = self.kv("--base", "main")
        self.assertEqual(out["builtin_target"], "origin/main...HEAD")

    def test_staged_flag_widens_and_keeps_the_same_rule(self):
        self.repo.commit("c1", body="1\n")
        (self.root / "f.txt").write_text("staged\n", encoding="utf-8")
        self.repo.stage()
        out = self.kv("--base", "main", "--staged")
        self.assertEqual(out["builtin_target_mode"], "default")
        self.assertEqual(out["staged_wider"], "1")

    def test_staged_flag_on_a_clean_tree_is_still_the_range(self):
        self.repo.commit("c1", body="1\n")
        out = self.kv("--base", "main", "--staged")
        self.assertEqual(out["builtin_target_mode"], "range")
        self.assertEqual(out["staged_wider"], "1")

    # ---- delta (paths / none) ---------------------------------------------

    def test_delta_paths_become_the_target(self):
        self.repo.commit("c1", body="1\n")
        self.touch("src/a.ts", "docs/b.md")
        delta = self.write_list("delta", "src/a.ts\ndocs/b.md\n")
        out = self.kv("--base", "main", "--delta-file", delta)
        self.assertEqual(out, {
            "builtin_args": FIXED + " " + self.abs_paths("src/a.ts", "docs/b.md"),
            "builtin_target_mode": "paths",
            "builtin_target": self.abs_paths("src/a.ts", "docs/b.md"),
            "pushed_skipped": "0",
            "default_base_differs": "unknown",
            "staged_wider": "0",
        })

    def test_delta_ignores_the_dirty_tree_and_upstream(self):
        """delta を渡した回は git の状態に依らず paths. push 済みの数は target を省いて起動し直すときのために出す."""
        self.repo.commit("c1", body="1\n")
        self.push_upstream()
        self.repo.commit("c2", body="2\n")
        (self.root / "f.txt").write_text("dirty\n", encoding="utf-8")
        self.touch("a")
        out = self.kv("--base", "main", "--delta-file", self.write_list("delta", "a\n"))
        self.assertEqual(out["builtin_target_mode"], "paths")
        self.assertEqual(out["pushed_skipped"], "1")

    def test_deleted_paths_are_dropped_from_the_target(self):
        self.touch("keep.ts")
        delta = self.write_list("delta", "gone.ts\nkeep.ts\n")
        out = self.kv("--base", "main", "--delta-file", delta)
        self.assertEqual(out["builtin_target"], self.abs_paths("keep.ts"))
        out = self.kv("--base", "main", "--delta-file", self.write_list("delta2", "gone.ts\n"))
        self.assertEqual(out["builtin_target_mode"], "default", "全部が削除なら target を省いて組み込みに見せる")
        self.assertEqual(out["builtin_target"], "")

    def test_base_difference_is_unknown_without_origin_head(self):
        """origin/HEAD が無いと組み込みは起点を推測するので、違うかを決められない."""
        self.repo.commit("c1", body="1\n")
        (self.root / "f.txt").write_text("dirty\n", encoding="utf-8")
        self.assertEqual(self.kv("--base", "main")["default_base_differs"], "unknown")

    def test_prior_files_are_merged_without_duplicates(self):
        self.touch("a.ts", "b.ts", "c.ts")
        delta = self.write_list("delta", "a.ts\n\nb.ts\r\na.ts\n")
        prior = self.write_list("prior", "b.ts\nc.ts\n")
        out = self.kv("--base", "main", "--delta-file", delta, "--prior-files", prior)
        self.assertEqual(out["builtin_target_mode"], "paths")
        self.assertEqual(out["builtin_target"], self.abs_paths("a.ts", "b.ts", "c.ts"))

    def test_empty_delta_without_prior_files_calls_nothing(self):
        out = self.kv("--base", "main", "--delta-file", self.write_list("delta", "\n"))
        self.assertEqual(out["builtin_target_mode"], "none")
        self.assertEqual(out["builtin_target"], "")
        self.assertEqual(out["builtin_args"], "")

    def test_empty_delta_with_prior_files_reviews_the_prior_files(self):
        self.touch("a.ts")
        out = self.kv("--base", "main", "--delta-file", self.write_list("delta", ""),
                      "--prior-files", self.write_list("prior", "a.ts\n"))
        self.assertEqual(out["builtin_target_mode"], "paths")
        self.assertEqual(out["builtin_target"], self.abs_paths("a.ts"))

    def test_paths_point_to_the_same_files_from_a_subdirectory(self):
        """組み込みが target を cwd から読んでも、最上位から書いた delta のファイルを指す（GitHub issue #699）."""
        self.touch("src/a.ts", "docs/b.md")
        sub = self.root / "src"
        out = self.kv("--base", "main", "--delta-file", self.write_list("delta", "src/a.ts\ndocs/b.md\n"), cwd=sub)
        self.assertEqual(out["builtin_target_mode"], "paths")
        targets = out["builtin_target"].split(" ")
        self.assertEqual([(sub / t).resolve() for t in targets],
                         [(self.root / rel).resolve() for rel in ("src/a.ts", "docs/b.md")])
        self.assertEqual(out["builtin_args"], FIXED + " " + self.abs_paths("src/a.ts", "docs/b.md"))

    def test_space_in_the_repo_location(self):
        """置き場所に空白があると絶対パスは割れる。最上位からは相対パスで渡し、サブディレクトリからは default に落とす."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        spaced = Path(tmp.name) / "sp ace"
        self.repo.git("worktree", "add", "-q", "--detach", str(spaced), "HEAD")
        (spaced / "a.ts").write_text("x\n", encoding="utf-8")
        delta = self.write_list("delta", "a.ts\n")
        out = self.kv("--base", "main", "--delta-file", delta, cwd=spaced)
        self.assertEqual(out["builtin_target_mode"], "paths")
        self.assertEqual(out["builtin_target"], "a.ts")
        (spaced / "sub").mkdir()
        out = self.kv("--base", "main", "--delta-file", delta, cwd=spaced / "sub")
        self.assertEqual(out["builtin_target_mode"], "default")
        self.assertEqual(out["builtin_target"], "")
        self.assertEqual(out["builtin_args"], FIXED)

    def test_path_with_a_space_falls_back_to_default(self):
        delta = self.write_list("delta", "ok.ts\nsp ace.ts\n")
        out = self.kv("--base", "main", "--delta-file", delta)
        self.assertEqual(out["builtin_target_mode"], "default")
        self.assertEqual(out["builtin_target"], "")
        self.assertEqual(out["builtin_args"], FIXED)

    def test_path_with_a_space_only_in_prior_files_also_falls_back(self):
        out = self.kv("--base", "main", "--delta-file", self.write_list("delta", "a.ts\n"),
                      "--prior-files", self.write_list("prior", "t\tab.ts\n"))
        self.assertEqual(out["builtin_target_mode"], "default")

    # ---- 失敗 ------------------------------------------------------------

    def test_unresolvable_base_exits_2(self):
        res = self.run_script("--base", "no-such-branch")
        self.assertEqual(res.returncode, 2)
        self.assertEqual(res.stdout, "")
        self.assertIn("no-such-branch", res.stderr)

    def test_missing_base_argument_exits_2(self):
        res = self.run_script()
        self.assertEqual(res.returncode, 2)
        self.assertIn("--base", res.stderr)

    def test_outside_git_exits_2(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        res = self.run_script("--base", "main", cwd=Path(tmp.name))
        self.assertEqual(res.returncode, 2)
        self.assertNotEqual(res.stderr, "")

    def test_missing_delta_file_exits_2(self):
        res = self.run_script("--base", "main", "--delta-file", str(self.root / "nope"))
        self.assertEqual(res.returncode, 2)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""`guide-target.sh` の回帰テスト（GitHub issue #834）.

review-guide に渡した PR を取れない回が base モードへ落ちると、頼まれた PR と違うコードを解説し、
読み合わせでは今の作業ツリーに修正を入れる。別のリポジトリの PR の URL は `gh pr view` では取れるが、
後の手順は番号だけで今のリポジトリの PR を読む。どちらも止まることと、引数なしの回が今のブランチの PR か base モードに決まることを見る。

`gh` は PATH 先頭の stub に差し替える。失敗の文面は gh 2.100.0 の実際の出力を写した。
"""

from __future__ import annotations

import json
import os
import subprocess
import unittest

from test_code_review_scripts import PLUGIN, ScriptTestBase

SCRIPT = PLUGIN / "scripts" / "guide-target.sh"
HEAD = "c" * 40
HERE = "https://github.com/acme/widget/pull/"
OTHER = "https://github.com/other/thing/pull/"

NO_PR = 'no pull requests found for branch "feat"'
DETACHED = "could not determine current branch: failed to run git: not on any branch"
NO_REMOTE = "no git remotes found"
NOT_A_REPO = "failed to run git: fatal: not a git repository (or any of the parent directories): .git"
NOT_GITHUB = ("none of the git remotes configured for this repository point to a known GitHub host. "
              "To tell gh about a new GitHub host, please use `gh auth login`")
BAD_AUTH = ("HTTP 401: Bad credentials (https://api.github.com/graphql)\n"
            "Try authenticating with:  gh auth login -h github.com")

GH_STUB = r'''#!/usr/bin/env python3
import json, os, sys

args = sys.argv[1:]
fx = json.load(open(os.environ["GH_FIXTURES"]))
if args[:2] != ["pr", "view"]:
    sys.exit("unknown command: " + " ".join(args))
rest = args[2:]
target = ""
if "--" in rest:
    i = rest.index("--")
    target = rest[i + 1]
    rest = rest[:i]
fields = rest[rest.index("--json") + 1].split(",")
hit = fx.get(target)
if hit is None:
    hit = "GraphQL: Could not resolve to a PullRequest with the number of %s. (repository.pullRequest)" % target
if isinstance(hit, str):
    sys.stderr.write(hit + "\n")
    sys.exit(1)
if "-q" in rest:
    print(hit[rest[rest.index("-q") + 1].lstrip(".")])
else:
    print(json.dumps({k: hit[k] for k in fields}))
'''


def pr(number: int, repo: str = HERE, title: str = "題") -> dict:
    return {"number": number, "title": title, "url": f"{repo}{number}", "headRefName": "feat",
            "headRefOid": HEAD, "baseRefName": "develop"}


class GuideTargetTest(ScriptTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.bin = self.root / "tmp" / "bin"
        self.bin.mkdir()
        (self.bin / "gh").write_text(GH_STUB, encoding="utf-8")
        (self.bin / "gh").chmod(0o755)

    def target(self, *args: str, **gh: object):
        """`gh` のキーは渡した PR の値（引数なしは `current`）. 文字列はその文面で失敗、dict は取れた PR."""
        fixtures = {("" if k == "current" else k): v for k, v in gh.items()}
        path = self.root / "tmp" / "fixtures.json"
        path.write_text(json.dumps(fixtures), encoding="utf-8")
        env = self._env(GH_FIXTURES=str(path), PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}")
        return self.run_script(SCRIPT, *args, env=env)

    def kv(self, res) -> dict[str, str]:
        self.assertEqual(res.returncode, 0, res.stderr)
        return dict(l.split("=", 1) for l in res.stdout.splitlines())

    def assert_stopped(self, res, code: int, *reasons: str) -> None:
        self.assertEqual(res.returncode, code, res.stderr)
        self.assertEqual(res.stdout, "", "止まる回に対象を出している")
        self.assertIn("FATAL:", res.stderr)
        for reason in reasons:
            self.assertIn(reason, res.stderr)

    def add_origin_default(self) -> None:
        """base-branch.sh が default branch を引けるようにする."""
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.root, check=True, env=self._env(), capture_output=True)

    # --- 渡された PR を取れない回は止まる ---
    def test_missing_pr_stops_with_the_reason(self):
        self.add_origin_default()
        self.assert_stopped(self.target("--pr", "999"), 1, "999", "Could not resolve to a PullRequest")

    def test_branch_without_a_pr_stops(self):
        """引数なしなら base モードに入る文面でも、ブランチ名を渡した回は止まる."""
        self.add_origin_default()
        self.assert_stopped(self.target("--pr", "feat", feat=NO_PR), 1, NO_PR)

    def test_auth_failure_with_an_argument_stops(self):
        self.add_origin_default()
        self.assert_stopped(self.target("--pr", "42", **{"42": BAD_AUTH}), 1, "HTTP 401")

    def test_empty_pr_value_is_not_read_as_no_argument(self):
        self.add_origin_default()
        self.assert_stopped(self.target("--pr", "", current=pr(42)), 2, "--pr に値が必要")

    # --- 別のリポジトリの PR の URL は止まる ---
    def test_url_of_another_repository_with_the_same_number_stops(self):
        url = OTHER + "42"
        res = self.target("--pr", url, **{url: pr(42, OTHER), "42": pr(42)})
        self.assert_stopped(res, 1, url, "別のリポジトリ", HERE + "42")

    def test_url_of_another_repository_without_the_number_here_stops(self):
        url = OTHER + "42"
        self.assert_stopped(self.target("--pr", url, **{url: pr(42, OTHER)}), 1, url, "別のリポジトリ")

    def test_url_that_cannot_be_checked_is_not_called_another_repository(self):
        url = HERE + "42"
        res = self.target("--pr", url, **{url: pr(42), "42": "HTTP 502: Bad Gateway"})
        self.assert_stopped(res, 1, url, "HTTP 502")
        self.assertNotIn("別のリポジトリ", res.stderr)

    def test_url_from_a_place_without_the_repository_asks_to_reopen(self):
        url = HERE + "42"
        for reason in (NO_REMOTE, NOT_GITHUB, NOT_A_REPO):
            with self.subTest(reason=reason):
                res = self.target("--pr", url, **{url: pr(42), "42": reason})
                self.assert_stopped(res, 1, url, reason.split(":")[0], "そのリポジトリで開き直す")

    # --- 今のリポジトリの PR は解説する ---
    def test_pr_of_this_repository_is_accepted(self):
        for arg in ("42", "feat", HERE + "42", HERE + "42/files"):
            with self.subTest(arg=arg):
                out = self.kv(self.target("--pr", arg, **{arg: pr(42), "42": pr(42)}))
                self.assertEqual(out, {
                    "mode": "pr", "pr_number": "42", "pr_title": "題", "pr_url": HERE + "42",
                    "pr_head_ref": "feat", "pr_base": "develop", "pr_head_oid": HEAD,
                })

    def test_title_cannot_add_output_lines(self):
        out = self.kv(self.target("--pr", "42", **{"42": pr(42, title="a\npr_number=7")}))
        self.assertEqual(out["pr_number"], "42")
        self.assertEqual(out["pr_title"], "a pr_number=7")

    # --- 引数なし ---
    def test_no_argument_uses_the_pr_of_the_current_branch(self):
        self.assertEqual(self.kv(self.target(current=pr(42)))["pr_number"], "42")

    def test_no_argument_without_a_pr_enters_base_mode_quietly(self):
        self.add_origin_default()
        for reason in (NO_PR, DETACHED, NO_REMOTE, NOT_GITHUB):
            with self.subTest(reason=reason):
                out = self.kv(self.target(current=reason))
                self.assertEqual((out["mode"], out["base_branch"], out["base_source"]), ("base", "main", "default"))
                self.assertIn("base_refresh", out)
                self.assertNotIn("pr_lookup_error", out)

    def test_no_argument_with_a_gh_failure_says_so_in_one_line(self):
        self.add_origin_default()
        out = self.kv(self.target(current=BAD_AUTH))
        self.assertEqual(out["mode"], "base")
        self.assertEqual(out["pr_lookup_error"], "HTTP 401: Bad credentials (https://api.github.com/graphql) "
                                                 "Try authenticating with: gh auth login -h github.com")

    def test_undecided_base_stops(self):
        res = self.target(current=NO_PR)
        self.assert_stopped(res, 2, "base branch")
        self.assertNotIn("確かめられなかった", res.stderr)

    def test_undecided_base_also_tells_the_gh_failure(self):
        self.assert_stopped(self.target(current=BAD_AUTH), 2, "base branch", "HTTP 401")

    def test_base_does_not_look_up_a_pr(self):
        out = self.kv(self.target("--base", "develop", current=BAD_AUTH))
        self.assertEqual((out["mode"], out["base_branch"], out["base_source"]), ("base", "develop", "arg"))
        self.assertNotIn("pr_lookup_error", out)


if __name__ == "__main__":
    unittest.main()

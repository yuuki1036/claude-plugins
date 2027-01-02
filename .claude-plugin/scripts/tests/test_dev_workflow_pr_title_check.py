#!/usr/bin/env python3
"""PR の題の機械検証（`pr-title-check.sh`）のテスト（GitHub issue #883）.

**何を守るか**: 本文の確認を設定で省く回は、題を利用者に見せずに公開する。Issue ID の接頭辞と gitignore された
パスを見逃すと、気づくのは公開の後になる。逆に `UTF-8: …` のような普通の題を止めると、PR を作れない。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from git_env import scrub
from skill_flow import flow_text
from utf8_locale import UTF8, has_utf8

PLUGIN = Path(__file__).resolve().parents[3] / "dev-workflow"
SCRIPT = PLUGIN / "scripts" / "pr-title-check.sh"
PR_CREATOR = PLUGIN / "skills" / "pr-creator" / "SKILL.md"


class RepoCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve()
        self.git("init", "-q", "-b", "feat/TEAM-3-x")
        self.git("config", "core.excludesFile", "/dev/null")
        (self.path / ".gitignore").write_text("secret/\n/docs/private/\nローカル/\n*.local.md\n.env\n", encoding="utf-8")

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.path, capture_output=True, text=True, env=scrub(), check=True)

    def branch(self, name: str) -> None:
        self.git("symbolic-ref", "HEAD", f"refs/heads/{name}")


class ScriptTest(RepoCase):
    def check(self, title: str, *opts: str, body: str = "", **env: str) -> tuple[int, list[str]]:
        r = subprocess.run(["bash", str(SCRIPT), *opts, title], cwd=self.path, input=body, capture_output=True,
                           text=True, env=scrub(**env), timeout=30)
        self.assertEqual(r.stderr, "", title)
        return r.returncode, r.stdout.splitlines()

    def test_issue_id_of_the_branch_is_ng(self):
        for title in ("TEAM-3: 直す", "TEAM-3：直す", "TEAM-3 : 直す", "[TEAM-3] 直す", "(TEAM-3) 直す", "（TEAM-3）直す",
                      "【TEAM-3】直す", "TEAM-3 - 直す", "TEAM-3 | 直す", "TEAM-3 — 直す", " TEAM-3: 直す",
                      "fix: [TEAM-3] 直す", "fix(TEAM-3): 直す", "fix(api)!: TEAM-3: 直す", "feat(api, TEAM-3): 直す",
                      "feat(UTF-8): TEAM-3: 直す", "feat(GPT-5, TEAM-3): 直す", "feat(GPT-5): [TEAM-3] 直す",
                      "[WIP] TEAM-3: 直す", "[fix] TEAM-3: 直す", "[WIP] fix(TEAM-3): 直す", "#TEAM-3: 直す", "feat: #TEAM-3: 直す"):
            for locale in ("C", UTF8) if has_utf8() else ("C",):
                with self.subTest(title=title, locale=locale):
                    self.assertEqual(self.check(title, LC_ALL=locale),
                                     (1, ["TITLE_CHECK=ng", "Issue ID の接頭辞: TEAM-3"]))

    def test_issue_url_in_the_body_is_evidence(self):
        self.branch("topic")
        for url in ("https://linear.app/x/issue/TEAM-3/slug", "https://example.com/browse/TEAM-3"):
            with self.subTest(url=url):
                self.assertEqual(self.check("TEAM-3: 直す", body=f"関連: {url}\n")[0], 1)
        # 番号の前方一致や、URL でない言及は裏付けにしない
        for body in ("https://linear.app/x/issue/TEAM-30/slug", "TEAM-3 の続き"):
            with self.subTest(body=body):
                self.assertEqual(self.check("TEAM-3: 直す", body=body)[0], 0)

    def test_unproven_prefix_is_only_advisory(self):
        for branch in ("topic", "feat/TEAM-30-x", "feat/XTEAM-3-x", "feat/team-3-x"):
            self.branch(branch)
            with self.subTest(branch=branch):
                rc, out = self.check("TEAM-3: 直す")
                self.assertEqual((rc, out[0]), (0, "TITLE_CHECK=ok"))
                self.assertTrue(out[1].startswith("[advisory] 題の TEAM-3 "), out)

    def test_proven_id_in_another_position_is_advisory(self):
        titles = ("TEAM-3 直す", "TEAM-3 の対応を戻す", "fix: TEAM-3 直す", "TEAM-3, TEAM-4: 直す", "TEAM-3/TEAM-4: 直す",
                  'Revert "TEAM-3: 直す"', "WIP TEAM-3: 直す", "「TEAM-3」直す", "対応表に TEAM-3: を足す")
        for branch in ("feat/TEAM-3-x", "feat/team-3-x"):
            self.branch(branch)
            for title in titles:
                with self.subTest(title=title, branch=branch):
                    self.assertEqual(self.check(title), (0, ["TITLE_CHECK=ok", "[advisory] 題の TEAM-3 は Issue ID かもしれない"]))
        for branch in ("topic", "feat/team-30-x"):
            self.branch(branch)
            for title in titles:
                with self.subTest(title=title, branch=branch):
                    self.assertEqual(self.check(title), (0, ["TITLE_CHECK=ok"]))

    def test_issue_url_beats_the_standard_names(self):
        self.branch("feat/ISO-12-x")
        self.assertEqual(self.check("ISO-12: 権限を直す", body="https://linear.app/x/issue/ISO-12/s"),
                         (1, ["TITLE_CHECK=ng", "Issue ID の接頭辞: ISO-12"]))

    def test_detached_head_does_not_break(self):
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "c")
        self.git("checkout", "-q", "--detach")
        self.assertEqual(self.check("TEAM-3: 直す")[0], 0)

    def test_ordinary_titles_pass_silently(self):
        for title in ("文字化けを直す", "UTF-8: 文字化けを直す", "SHA-256: 比較を直す", "ISO-8601: 日付の形を直す",
                      "fix(api): 再試行を直す", "feat(GPT-5): 対応する", "再試行を直す（#12）", "#12: 再試行を直す",
                      "src/app の構成を直す"):
            with self.subTest(title=title):
                self.assertEqual(self.check(title), (0, ["TITLE_CHECK=ok"]))

    def test_standard_name_in_the_branch_is_only_advisory(self):
        """Issue のキーが規格名と同じこともあるので、接頭辞の位置にあるときだけ知らせる."""
        for name in ("UTF-8", "HTTP-2", "CRC-32", "MP-123"):
            for branch in (f"fix/{name}-x", f"fix/{name.lower()}-x"):
                self.branch(branch)
                with self.subTest(name=name, branch=branch):
                    self.assertEqual(self.check(f"{name}: 直す"),
                                     (0, ["TITLE_CHECK=ok", f"[advisory] 題の {name} は Issue ID かもしれない"]))
                    self.assertEqual(self.check(f"{name} の扱いを直す"), (0, ["TITLE_CHECK=ok"]))

    def test_bare_name_is_ng_only_when_the_file_exists(self):
        (self.path / ".gitignore").write_text("*.log\n", encoding="utf-8")
        for name in ("console.log", "debug.log"):
            with self.subTest(name=name):
                self.assertEqual(self.check(f"残った {name} を消す"),
                                 (0, ["TITLE_CHECK=ok", f"[advisory] gitignore されたパスかもしれない: {name}"]))
        (self.path / "debug.log").write_text("x\n", encoding="utf-8")
        self.assertEqual(self.check("残った debug.log を消す"), (1, ["TITLE_CHECK=ng", "gitignored: debug.log"]))

    def test_allow_path_lowers_the_paths_to_advisory(self):
        for path in ("secret/", ".env", "CI/secret/a"):
            title = f"{path} を git の管理から外す"
            with self.subTest(path=path):
                self.assertEqual(self.check(title), (1, ["TITLE_CHECK=ng", f"gitignored: {path}"]))
                self.assertEqual(self.check(title, "--allow-path"),
                                 (0, ["TITLE_CHECK=ok", f"[advisory] gitignore されたパスかもしれない: {path}"]))
        self.assertEqual(self.check("TEAM-3: 直す", "--allow-path")[0], 1)
        self.assertEqual(self.check("TEAM-3: .env を足す", "--allow-path", "--allow-issue-id")[0], 0)

    def test_paths_are_ng(self):
        (self.path / "memo.local.md").write_text("x\n", encoding="utf-8")
        for path in ("secret/a.md", "docs/private/a.md", "ローカル/a.md", "memo.local.md", ".env"):
            for title in (f"{path} を直す", f"対象（{path}）を直す", f"`{path}`、ほかを直す"):
                with self.subTest(title=title):
                    self.assertEqual(self.check(title), (1, ["TITLE_CHECK=ng", f"gitignored: {path}"]))
        self.assertIn("gitignored: secret/a.md", self.check("secret/a.mdを直す")[1])

    def test_paths_are_read_from_the_repository_root(self):
        sub = self.path / "sub"
        sub.mkdir()
        self.path = sub
        self.assertEqual(self.check("docs/private/a.md を直す"), (1, ["TITLE_CHECK=ng", "gitignored: docs/private/a.md"]))

    def test_unproven_path_is_only_advisory(self):
        for path in (".claude/plans/a.md", "apps/web/dist/a.js", "node_modules/x"):
            with self.subTest(path=path):
                self.assertEqual(self.check(f"{path} を直す"),
                                 (0, ["TITLE_CHECK=ok", f"[advisory] gitignore されることの多いパス: {path}"]))

    def test_tracked_path_and_ordinary_words_pass_silently(self):
        rules = self.path / ".claude" / "rules"
        rules.mkdir(parents=True)
        (rules / "a.md").write_text("x\n", encoding="utf-8")
        self.git("add", ".claude")
        for title in ("規約を .claude/rules へ移す", ".claude/rules/a.md を直す", "process.env を読む", ".env.example を足す",
                      "rebuild/cache を直す", "v1.2.3 を出す"):
            with self.subTest(title=title):
                self.assertEqual(self.check(title), (0, ["TITLE_CHECK=ok"]))

    def test_words_that_are_not_paths_are_not_matched(self):
        """パスに見えない語は、.gitignore のパターンに当たっても止めない."""
        (self.path / ".gitignore").write_text("*.env\nmemo\n", encoding="utf-8")
        for title in ("process.env を読む", "memo を足す"):
            with self.subTest(title=title):
                self.assertEqual(self.check(title), (0, ["TITLE_CHECK=ok"]))

    def test_every_reason_is_listed(self):
        self.assertEqual(self.check("TEAM-3: secret/a と .claude/b を直す"),
                         (1, ["TITLE_CHECK=ng", "Issue ID の接頭辞: TEAM-3", "gitignored: secret/a",
                              "[advisory] gitignore されることの多いパス: .claude/b"]))

    def test_allow_issue_id_keeps_the_path_check(self):
        self.assertEqual(self.check("TEAM-3: 直す", "--allow-issue-id"), (0, ["TITLE_CHECK=ok"]))
        self.assertEqual(self.check("TEAM-3: secret/a を直す", "--allow-issue-id")[0], 1)

    def test_missing_title_is_usage_error(self):
        for args in ([], [""], ["--allow-issue-id"], ["a", "b"]):
            with self.subTest(args=args):
                r = subprocess.run(["bash", str(SCRIPT), *args], cwd=self.path, input="", capture_output=True, text=True,
                                   env=scrub(), timeout=30)
                self.assertEqual((r.returncode, r.stdout), (2, ""))


class ProcedureTest(RepoCase):
    """手順書のコードをそのまま動かす."""

    def run_step(self, title: str, body: str, *shell: str) -> str:
        text = flow_text(PR_CREATOR)
        step = text[text.index("### 4.9 "):text.index("### 4.93 ")]
        code = step.split("```bash\n")[1].split("\n```")[0]
        env = scrub(CLAUDE_PLUGIN_ROOT=str(PLUGIN), pr_title=title, pr_body=body, PATH=os.environ["PATH"])
        return subprocess.run([*(shell or ("bash",)), "-c", code], cwd=self.path, env=env, capture_output=True, text=True,
                              timeout=30).stdout

    def test_title_is_checked_with_the_body(self):
        self.assertEqual(self.run_step("直す", "本文\n"), "TITLE_CHECK=ok\n")
        self.assertIn("TITLE_CHECK=ng\nIssue ID の接頭辞: TEAM-3", self.run_step("TEAM-3: 直す", "本文\n"))
        self.branch("topic")
        self.assertIn("TITLE_CHECK=ng", self.run_step("TEAM-3: 直す", "https://linear.app/x/issue/TEAM-3\n"))

    def test_body_is_still_checked(self):
        out = self.run_step("直す", "- `.claude/plans/a.md` と secret/a.md を直した\n")
        self.assertIn("PR body に gitignored パスが含まれています:", out)
        self.assertIn("gitignored: secret/a.md", out)
        self.assertIn("TITLE_CHECK=ok", out)

    @unittest.skipUnless(shutil.which("zsh"), "zsh が無い")
    def test_runs_in_zsh(self):
        """macOS の既定のシェルでも、本文と title の両方を最後まで検証する."""
        out = self.run_step("TEAM-3: 直す", "secret/a.md を直した\n", "zsh", "-f")
        self.assertIn("gitignored: secret/a.md", out)
        self.assertIn("TITLE_CHECK=ng\nIssue ID の接頭辞: TEAM-3", out)

    def test_body_is_checked_from_the_repository_root(self):
        sub = self.path / "sub"
        sub.mkdir()
        self.path = sub
        self.assertIn("gitignored: docs/private/a.md", self.run_step("直す", "docs/private/a.md を直した\n"))

    def test_every_step_names_the_title(self):
        text = flow_text(PR_CREATOR)
        self.assertRegex(text, r"\| 8 \| Step 4\.9: title と body の機械検証[^\n]*`TITLE_CHECK=ok`")
        self.assertRegex(text, r"3\. 作成に使う title と body が、Step 4\.9 の機械検証を検出 0 件で通っている（title は `TITLE_CHECK=ok` で、`\[advisory\]` の行も無い）")
        self.assertRegex(text, r"title / base / draft 種別のみの修正 → \*\*Step 4\.9 → 4\.95\*\*（4\.9 は title も検証する")


if __name__ == "__main__":
    unittest.main()

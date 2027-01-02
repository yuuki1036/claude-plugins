#!/usr/bin/env python3
"""PR の題と本文の機械検証（`pr-title-check.sh`・`pr-body-check.sh`）のテスト（GitHub issue #883 / #897）.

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
BODY_SCRIPT = PLUGIN / "scripts" / "pr-body-check.sh"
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


class BodyScriptTest(RepoCase):
    def check(self, body: str, *args: str, **env: str) -> tuple[int, list[str]]:
        r = subprocess.run(["bash", str(BODY_SCRIPT), *args], cwd=self.path, input=body, capture_output=True, text=True,
                           env=scrub(**env), timeout=30)
        self.assertEqual(r.stderr, "", body)
        return r.returncode, r.stdout.splitlines()

    def test_the_same_paths_as_the_title(self):
        rules = self.path / ".claude" / "rules"
        rules.mkdir(parents=True)
        (rules / "a.md").write_text("x\n", encoding="utf-8")
        self.git("add", ".claude")
        (self.path / "NOTES.local.md").write_text("x\n", encoding="utf-8")
        for path in ("NOTES.local.md", "ローカル/設計.md", "secret/a.md", ".env"):
            for body in (f"- `{path}` を直した\n", f"概要\n\n**{path}**\n", f"| {path} | 直した |\r\n", f"\t{path}\n"):
                for locale in ("C", UTF8) if has_utf8() else ("C",):
                    with self.subTest(body=body, locale=locale):
                        self.assertEqual(self.check(body, LC_ALL=locale), (1, ["BODY_CHECK=ng", f"gitignored: {path}"]))
        self.assertEqual(self.check("See NOTES.local.md.\n"), (1, ["BODY_CHECK=ng", "gitignored: NOTES.local.md"]))
        self.assertEqual(self.check("`.claude/rules/a.md` と .claude/rules/ を直した\n"), (0, ["BODY_CHECK=ok"]))

    def test_unproven_paths_are_only_advisory(self):
        self.assertEqual(self.check("`.claude/plans/a.md` を見る\nprocess.env を読む\n"),
                         (0, ["BODY_CHECK=ok", "[advisory] gitignore されることの多いパス: .claude/plans/a.md"]))
        self.assertEqual(self.check("memo.local.md\n"),
                         (0, ["BODY_CHECK=ok", "[advisory] gitignore されたパスかもしれない: memo.local.md"]))

    def test_urls_are_not_paths(self):
        for url in ("https://github.com/o/r/blob/main/secret/a.md", "http://example.com/dist/a.js?x=1#L3"):
            for body in (f"{url}\n", f"[資料]({url})\n", f"<{url}>を見る\n"):
                with self.subTest(body=body):
                    self.assertEqual(self.check(body), (0, ["BODY_CHECK=ok"]))
        for url in ("https://github.com/o/r/blob/main/ローカル/設計.md", "https://example.com/a_(b)/dist/c.js",
                    "https://example.com/a,secret/b.md", "https://example.com/資料/secret/a.md",
                    "https://example.com/01_設計/secret/a.md", "https://example.com/?q=設計/secret/a.md",
                    "https://example.com/app/[id]/dist/a.ts", "https://example.com/users/{id}/secret/x"):
            with self.subTest(url=url):
                self.assertEqual(self.check(f"- [資料]({url}) を見る\n{url}\n"), (0, ["BODY_CHECK=ok"]))
        for body in ("https://example.com/xを見て、secret/a.md を直した\n", "https://example.com/xを見てsecret/a.mdを直した\n",
                     "https://example.com/を見てsecret/a.mdを直した\n", "https://example.com/のsecret/a.md\n",
                     "https://example.com/x(secret/a.md)\n", "https://example.com/x[a](secret/a.md)\n",
                     "[a](https://example.com/x) と [b](secret/a.md)\n", "|https://example.com/x|secret/a.md|\n"):
            with self.subTest(body=body):
                self.assertEqual(self.check(body), (1, ["BODY_CHECK=ng", "gitignored: secret/a.md"]))

    def test_an_existing_env_file_is_found(self):
        (self.path / ".gitignore").write_text("*.env\n*.log\n", encoding="utf-8")
        self.assertEqual(self.check("`prod.env` と process.env を読む\n"), (0, ["BODY_CHECK=ok"]))
        (self.path / "prod.env").write_text("x\n", encoding="utf-8")
        self.assertEqual(self.check("`prod.env` と process.env を読む\n"), (1, ["BODY_CHECK=ng", "gitignored: prod.env"]))

    def test_globs_and_expressions_are_not_dotfiles(self):
        for word in ("*.env", "${NAME}.env", "process?.env", "load().env", "a[0].env", "f(g(x)).env", "a[b[0]].env"):
            with self.subTest(word=word):
                self.assertEqual(self.check(f"`{word}` を読む\n"), (0, ["BODY_CHECK=ok"]))
        for body in ("**.env** を読む\n", "(.env) を読む\n", "(root).env を読む\n", "[root].env を読む\n", ".env... を読む\n", "FILE=.env\n", ".envを読む\n"):
            with self.subTest(body=body):
                self.assertEqual(self.check(body), (1, ["BODY_CHECK=ng", "gitignored: .env"]))
        self.assertEqual(self.check("(資料).claude/plans/a.md\n"),
                         (0, ["BODY_CHECK=ok", "[advisory] gitignore されることの多いパス: .claude/plans/a.md"]))

    def test_paths_from_the_root_are_found(self):
        for path in ("/secret/a.md", "app/[id]/secret/a.md", f"{self.path}/secret/a.md"):
            with self.subTest(path=path):
                self.assertEqual(self.check(f"[メモ]({path}) と `{path}`\n"), (1, ["BODY_CHECK=ng", f"gitignored: {path}"]))
        (self.path / ".gitignore").write_text("/build/\n", encoding="utf-8")
        self.assertEqual(self.check("`app/[id]/build/` を直した\n"),
                         (0, ["BODY_CHECK=ok", "[advisory] gitignore されることの多いパス: app/[id]/build/"]))

    def test_extensions_are_only_advisory(self):
        (self.path / ".gitignore").write_text("*.log\n.env\n", encoding="utf-8")
        for name in ("結果.log", "設定.env"):
            (self.path / name).write_text("x\n", encoding="utf-8")
            self.git("add", "-f", name)
        for body, word in (("拡張子を `.log` に変える\n", ".log"), ("`結果.log` を直した\n", ".log"), ("`設定.env` を直した\n", ".env")):
            with self.subTest(body=body):
                self.assertEqual(self.check(body), (0, ["BODY_CHECK=ok", f"[advisory] gitignore されたパスかもしれない: {word}"]))
        self.assertEqual(self.check("`設定.env` と `.env` を直した\n"), (1, ["BODY_CHECK=ng", "gitignored: .env"]))

    def test_japanese_name_followed_by_a_particle(self):
        for body in ("ローカル/設計.mdを直した\n", "ローカル/設計.md！\n"):
            with self.subTest(body=body):
                code, lines = self.check(body)
                self.assertEqual((code, lines[0]), (1, "BODY_CHECK=ng"))
                self.assertIn("gitignored: ローカル/設計.md", lines)

    def test_env_variants_are_told(self):
        self.assertEqual(self.check("`.env.local` と `.env.example` を見る\n"),
                         (0, ["BODY_CHECK=ok", "[advisory] gitignore されることの多いパス: .env.local"]))

    def test_product_names_are_not_files(self):
        (self.path / ".gitignore").write_text("*.js\n", encoding="utf-8")
        self.assertEqual(self.check("Node.js 22 と Next.js に上げる\n"), (0, ["BODY_CHECK=ok"]))
        self.assertEqual(self.check("Dist/Main.js\n"), (1, ["BODY_CHECK=ng", "gitignored: Dist/Main.js"]))
        (self.path / "Main.js").write_text("x\n", encoding="utf-8")
        self.assertEqual(self.check("Main.js を直す\n"), (1, ["BODY_CHECK=ng", "gitignored: Main.js"]))

    def test_the_tail_of_a_word_is_not_another_path(self):
        (self.path / "資料" / "build").mkdir(parents=True)
        (self.path / "資料" / "build" / "a.md").write_text("x\n", encoding="utf-8")
        self.git("add", "資料")
        self.assertEqual(self.check("`資料/build/a.md` を直した\n"), (0, ["BODY_CHECK=ok"]))
        self.assertEqual(self.check("~/.claude/CLAUDE.md\n"),
                         (0, ["BODY_CHECK=ok", "[advisory] gitignore されることの多いパス: ~/.claude/CLAUDE.md"]))

    def test_a_long_body_is_checked_in_time(self):
        line = "- `src/a.ts` の「処理」を、`lib/b.ts`（共通）へ移した。呼び出し側は変えていない\n"
        body = line * (65_000 // len(line)) + "secret/a.md\n"
        self.assertEqual(self.check(body), (1, ["BODY_CHECK=ng", "gitignored: secret/a.md"]))

    def test_a_failed_extraction_is_not_ok(self):
        fake = self.path / "bin"
        fake.mkdir()
        (fake / "awk").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        (fake / "awk").chmod(0o755)
        env = scrub(PATH=f"{fake}:{os.environ['PATH']}")
        for script, args in ((BODY_SCRIPT, ()), (SCRIPT, ("secret/a.md を直す",))):
            with self.subTest(script=script.name):
                r = subprocess.run(["bash", str(script), *args], cwd=self.path, input="secret/a.md\n", capture_output=True,
                                   text=True, env=env, timeout=30)
                self.assertEqual((r.returncode, r.stdout), (2, ""))

    def test_only_the_attached_references_are_skipped(self):
        body = "![a](secret/a.png)\n![b](secret/b [1].png)\n"
        self.assertEqual(self.check(body, "secret/a.png", "secret/b [1].png"), (0, ["BODY_CHECK=ok"]))
        self.assertEqual(self.check(body, "secret/b [1].png"), (1, ["BODY_CHECK=ng", "gitignored: secret/a.png"]))
        self.assertEqual(self.check("secret/a.png を直した\n", "secret/a.png")[0], 1)
        self.assertEqual(self.check("直した\n", ""), (0, ["BODY_CHECK=ok"]))

    def test_allow_path_lowers_the_paths_to_advisory(self):
        self.assertEqual(self.check("`.env` を外す ![a](secret/a.png)\n", "--allow-path", "secret/a.png"),
                         (0, ["BODY_CHECK=ok", "[advisory] gitignore されたパスかもしれない: .env"]))

    def test_wording_is_told_with_the_line_number(self):
        self.assertEqual(self.check("概要\n設計メモを参照\n"), (0, ["BODY_CHECK=ok", "[wording] 2:設計メモを参照"]))

    def test_empty_body_is_not_ok(self):
        r = subprocess.run(["bash", str(BODY_SCRIPT)], cwd=self.path, input="", capture_output=True, text=True,
                           env=scrub(), timeout=30)
        self.assertEqual((r.returncode, r.stdout), (2, ""))


class ProcedureTest(RepoCase):
    """手順書のコードをそのまま動かす."""

    def code(self, start: str, end: str) -> str:
        text = flow_text(PR_CREATOR)
        step = text[text.index(start):text.index(end)]
        return step.split("```bash\n")[1].split("\n```")[0]

    def run_step(self, title: str, body: str, *shell: str) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            body_file = Path(tmp) / "body.md"
            body_file.write_text(body, encoding="utf-8")
            env = scrub(CLAUDE_PLUGIN_ROOT=str(PLUGIN), pr_title=title, pr_body_file=str(body_file), PATH=os.environ["PATH"])
            return subprocess.run([*(shell or ("bash",)), "-c", self.code("### 4.9 ", "### 4.93 ")], cwd=self.path, env=env,
                                  capture_output=True, text=True, timeout=30).stdout

    def test_title_is_checked_with_the_body(self):
        self.assertEqual(self.run_step("直す", "本文\n"), "BODY_CHECK=ok\nTITLE_CHECK=ok\n")
        self.assertIn("TITLE_CHECK=ng\nIssue ID の接頭辞: TEAM-3", self.run_step("TEAM-3: 直す", "本文\n"))
        self.branch("topic")
        self.assertIn("TITLE_CHECK=ng", self.run_step("TEAM-3: 直す", "https://linear.app/x/issue/TEAM-3\n"))

    @unittest.skipUnless(shutil.which("zsh"), "zsh が無い")
    def test_runs_in_zsh(self):
        """macOS の既定のシェルでも、本文と title の両方を最後まで検証する."""
        out = self.run_step("TEAM-3: 直す", "secret/a.md を直した\n", "zsh", "-f")
        self.assertIn("BODY_CHECK=ng\ngitignored: secret/a.md", out)
        self.assertIn("TITLE_CHECK=ng\nIssue ID の接頭辞: TEAM-3", out)

    def test_body_is_checked_from_the_repository_root(self):
        sub = self.path / "sub"
        sub.mkdir()
        self.path = sub
        self.assertIn("gitignored: docs/private/a.md", self.run_step("直す", "docs/private/a.md を直した\n"))

    def test_title_and_body_reach_gh_as_written(self):
        """`gh` を引数の記録に置き換え、手順書の形で渡した title と本文が変わらないことを見る."""
        title = "it's $(echo x) `echo y` \"z\" $HOME を直す"
        body = "$(echo x) `echo y` it's \\n $HOME\n"
        fake = self.path / "bin"
        fake.mkdir()
        (fake / "gh").write_text('#!/bin/sh\nfor a in "$@"; do printf "%s\\0" "$a"; done\n', encoding="utf-8")
        (fake / "gh").chmod(0o755)
        body_file = self.path / "body.md"
        body_file.write_text(body, encoding="utf-8")
        command = self.code("### 5. PR", "## 厳守ルール")
        command = command[command.index("gh pr create"):].split(" \\\n")[0]
        command = command.replace("<title>", title.replace("'", "'\\''")).replace("<body.md の絶対パス>", str(body_file))
        out = subprocess.run(["bash", "-c", command], cwd=self.path, env=scrub(PATH=f"{fake}:{os.environ['PATH']}"),
                             capture_output=True, text=True, timeout=30, check=True).stdout
        args = out.split("\0")[:-1]
        self.assertEqual(args, ["pr", "create", "--draft", "--title", title, "--body-file", str(body_file)])
        self.assertEqual(body_file.read_text(encoding="utf-8"), body)

    def test_every_step_names_the_title(self):
        text = flow_text(PR_CREATOR)
        self.assertRegex(text, r"\| 8 \| Step 4\.9: title と body の機械検証[^\n]*`TITLE_CHECK=ok`")
        self.assertRegex(text, r"3\. 作成に使う title と body が、Step 4\.9 の機械検証を通っている（`BODY_CHECK=ok` と `TITLE_CHECK=ok` で、どちらにも `\[advisory\]` の行が無い")
        self.assertRegex(text, r"title / base / draft 種別のみの修正 → \*\*Step 4\.9 → 4\.95\*\*（4\.9 は title も検証する")


if __name__ == "__main__":
    unittest.main()

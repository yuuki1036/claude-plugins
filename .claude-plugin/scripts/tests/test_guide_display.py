#!/usr/bin/env python3
"""読み順ガイドを表示するかの設定を読む guide-display.py（正本 .claude-plugin/lib/）の CLI 境界テスト（GitHub issue #820）.

dev-workflow / feature-dev / issue-workflow の複製との一致は validate_plugin_quality.py の BYTE_REPLICAS が見る。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from git_env import scrub

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / ".claude-plugin" / "lib" / "guide-display.py"


class GuideDisplayTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "repo"
        self.root.mkdir()
        self.git("init", "-q")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                 "commit", "-q", "--allow-empty", "-m", "init")

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.root, env=scrub(), check=True, capture_output=True)

    def config(self, text: str, root: Path | None = None) -> Path:
        path = (root or self.root) / ".claude" / "review-guide.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_script(self, cwd: Path | None = None, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        res = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd or self.root, env={**scrub(), **env},
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(res.returncode, 0, res.stderr)
        return res

    def assertDisplay(self, expected: str, cwd: Path | None = None, *args: str, **env: str) -> None:
        res = self.run_script(cwd, *args, **env)
        self.assertEqual(res.stdout, expected + "\n")
        self.assertEqual(res.stderr, "")

    def assertUnreadable(self, cwd: Path | None = None) -> None:
        res = self.run_script(cwd)
        self.assertEqual(res.stdout, "error\n")
        self.assertIn("review-guide.json", res.stderr)
        self.assertNotIn("Traceback", res.stderr)

    def test_boolean_is_the_answer(self):
        for text, expected in (('{"show_guide": false}', "hide"), ('{"show_guide": true}', "show")):
            with self.subTest(text=text):
                self.config(text)
                self.assertDisplay(expected)

    def test_no_value_is_unset(self):
        self.assertDisplay("unset")
        for text in ("{}", '{"show_guide": null}', '{"other": false}'):
            with self.subTest(text=text):
                self.config(text)
                self.assertDisplay("unset")

    def test_unreadable_value_is_not_taken_as_unset(self):
        """黙って unset にすると、設定が効いていないことに気づけない."""
        for text in ("", '{"show_guide": false,}', '{"show_guide": "false"}', '{"show_guide": 0}', '["show_guide"]', "null"):
            with self.subTest(text=text):
                self.config(text)
                self.assertUnreadable()

    def test_non_utf8_file_is_an_error(self):
        self.config("").write_bytes(b'{"show_guide": false, "x": "\xff"}')
        self.assertUnreadable()

    @unittest.skipIf(os.geteuid() == 0, "root は権限に関係なく読める")
    def test_file_without_permission_is_an_error(self):
        path = self.config('{"show_guide": false}')
        path.chmod(0)
        self.addCleanup(path.chmod, 0o644)
        self.assertUnreadable()

    def test_subdirectory_reads_the_root(self):
        self.config('{"show_guide": false}')
        sub = self.root / "a" / "b"
        sub.mkdir(parents=True)
        self.assertDisplay("hide", sub)
        self.assertDisplay("hide", self.base, str(sub))

    def test_worktree_falls_back_to_the_main_checkout(self):
        self.config('{"show_guide": false}')
        tree = self.base / "wt"
        self.git("worktree", "add", "-q", "--detach", str(tree))
        self.assertDisplay("hide", tree)
        self.config("{}", root=tree)
        self.assertDisplay("hide", tree)
        self.config('{"show_guide": true}', root=tree)
        self.assertDisplay("show", tree)
        self.config("{", root=tree)
        self.assertUnreadable(tree)

    def test_worktree_of_a_bare_repository_ignores_the_directory_around_it(self):
        for name in ("bare.git", ".git"):
            with self.subTest(name=name):
                around = self.base / f"around-{name}"
                self.git("clone", "-q", "--bare", str(self.root), str(around / name))
                tree = around / "wt"
                self.git("-C", str(around / name), "worktree", "add", "-q", "--detach", str(tree))
                self.config('{"show_guide": false}', root=around)
                self.assertDisplay("unset", tree)

    def test_worktree_of_a_submodule_falls_back_to_its_checkout(self):
        parent = self.base / "parent"
        self.git("init", "-q", str(parent))
        self.git("-C", str(parent), "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(self.root), "sub")
        self.config('{"show_guide": false}', root=parent / "sub")
        tree = self.base / "wt"
        self.git("-C", str(parent / "sub"), "worktree", "add", "-q", "--detach", str(tree))
        self.assertDisplay("hide", tree)

    def test_non_ascii_path_is_read_in_any_locale(self):
        """git の出力をロケールの文字コードで復号すると、別のパスになって unset を返す."""
        installed = set(subprocess.run(["locale", "-a"], capture_output=True, text=True, errors="replace").stdout.split())
        root = self.base / "日本 語"
        self.git("init", "-q", str(root))
        self.config('{"show_guide": false}', root=root)
        for locale in ("C", "en_US.ISO8859-1", "ja_JP.SJIS"):
            if locale == "C" or locale in installed:
                with self.subTest(locale=locale):
                    self.assertDisplay("hide", root, LC_ALL=locale)

    def test_outside_git_reads_the_given_directory(self):
        plain = self.base / "plain"
        plain.mkdir()
        self.assertDisplay("unset", plain)
        self.config('{"show_guide": false}', root=plain)
        self.assertDisplay("hide", plain)


if __name__ == "__main__":
    unittest.main()

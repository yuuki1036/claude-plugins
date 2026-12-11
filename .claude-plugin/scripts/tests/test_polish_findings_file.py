#!/usr/bin/env python3
"""code-review と feature-dev の `polish-findings-file.sh path|clear` を CLI 境界越しに叩く（GitHub issue #671）.

self-review の Step 7 と feature-dev の Phase 6.7・6.9 は、`## コメント推敲提案` を作業ファイルに書いて
comment-polish の `--from-findings` に渡す。消す手順が無く、利用者の作業ツリーに未追跡のファイルとして
残っていた。path が作業ツリーの中の固定パスを出して前の回の残りを消すこと、clear が同じパスを消すこと、
手順のファイルがパスを書き下ろさずにこのスクリプトを呼ぶことを、両プラグインの複製について見る。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from git_env import scrub

REPO = Path(__file__).resolve().parents[3]
SCRIPTS = {
    "code-review": REPO / "code-review" / "scripts" / "polish-findings-file.sh",
    "feature-dev": REPO / "feature-dev" / "scripts" / "polish-findings-file.sh",
}
# 作業ファイルを書いて comment-polish に渡す手順と、その手順が呼ぶモード
CALLERS = {
    "code-review": [REPO / "code-review" / "skills" / "self-review" / "references" / "step-7.md"],
    "feature-dev": [REPO / "feature-dev" / "skills" / "feature-dev" / "references" / "phase-6.7.md"],
}
# plugin ごとに分ける（両方が同じ作業ツリーで動いても互いの提案を消さない。exploration-file.sh と同じ）
FILENAMES = {
    "code-review": ".comment-polish-findings.txt",
    "feature-dev": ".feature-dev-polish-findings.txt",
}


class PolishFindingsFileTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        # 手元の gitignore（global / system と XDG の既定 ~/.config/git/ignore）が作業ファイルを隠すと
        # git status の確認が素通りする. XDG の既定は GIT_CONFIG_GLOBAL では外れないので excludesFile も空にする
        self.env = dict(scrub(), GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True, env=self.env)
        subprocess.run(["git", "config", "core.excludesFile", "/dev/null"], cwd=self.root, check=True, env=self.env)

    def run_script(self, plugin: str, mode: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(SCRIPTS[plugin]), mode], cwd=cwd or self.root,
                              capture_output=True, text=True, env=self.env, timeout=30)

    def test_path_prints_toplevel_file_and_removes_leftover(self):
        for plugin in SCRIPTS:
            with self.subTest(plugin=plugin):
                expected = self.root / ".claude" / FILENAMES[plugin]
                expected.parent.mkdir(exist_ok=True)
                expected.write_text("前の回の提案\n", encoding="utf-8")
                sub = self.root / "src"
                sub.mkdir(exist_ok=True)
                res = self.run_script(plugin, "path", cwd=sub)  # サブディレクトリから呼んでも toplevel の下
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(res.stdout.strip(), f"FINDINGS_PATH={expected}")
                self.assertFalse(expected.exists())

    def test_path_creates_claude_dir_when_missing(self):
        for plugin in SCRIPTS:
            with self.subTest(plugin=plugin):
                claude = self.root / ".claude"
                if claude.exists():
                    claude.rmdir()
                res = self.run_script(plugin, "path")
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertTrue(claude.is_dir())

    def test_clear_removes_the_file_path_wrote(self):
        for plugin in SCRIPTS:
            with self.subTest(plugin=plugin):
                out = self.run_script(plugin, "path").stdout.strip()
                written = Path(out.split("=", 1)[1])
                written.write_text("提案\n", encoding="utf-8")
                # 消し忘れると git status に未追跡として出る（#671 の症状）
                status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"],
                                        cwd=self.root, capture_output=True, text=True, env=self.env).stdout
                self.assertIn(FILENAMES[plugin], status)
                res = self.run_script(plugin, "clear")
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertFalse(written.exists())
                status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"],
                                        cwd=self.root, capture_output=True, text=True, env=self.env).stdout
                self.assertNotIn(FILENAMES[plugin], status)
                self.assertEqual(self.run_script(plugin, "clear").returncode, 0)  # 無くても止めない

    def test_path_falls_back_to_cwd_outside_git(self):
        for plugin in SCRIPTS:
            with self.subTest(plugin=plugin):
                tmp = tempfile.TemporaryDirectory()
                self.addCleanup(tmp.cleanup)
                plain = Path(tmp.name).resolve()
                env = dict(self.env, GIT_CEILING_DIRECTORIES=str(plain.parent))  # 上位のリポジトリを拾わない
                res = subprocess.run(["bash", str(SCRIPTS[plugin]), "path"], cwd=plain,
                                     capture_output=True, text=True, env=env, timeout=30)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(res.stdout.strip(), f"FINDINGS_PATH={plain}/.claude/{FILENAMES[plugin]}")

    def test_unknown_mode_is_usage_error(self):
        for plugin in SCRIPTS:
            with self.subTest(plugin=plugin):
                self.assertEqual(self.run_script(plugin, "bogus").returncode, 2)

    def test_callers_use_the_script_for_both_path_and_clear(self):
        for plugin, files in CALLERS.items():
            for f in files:
                with self.subTest(file=f.name):
                    text = f.read_text(encoding="utf-8")
                    for mode in ("path", "clear"):
                        self.assertIn(f'scripts/polish-findings-file.sh" {mode}', text)
                    self.assertNotIn(FILENAMES[plugin], text, f"{f.name} がパスを書き下ろしている")


if __name__ == "__main__":
    unittest.main()

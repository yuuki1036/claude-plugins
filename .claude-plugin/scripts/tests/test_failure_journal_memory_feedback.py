#!/usr/bin/env python3
"""`failure-journal/scripts/memory-feedback.sh` の回帰テスト（CLI 境界越しの subprocess テスト）.

**なぜあるか**（GitHub issue #430）: retro の Phase 0.7 は auto memory の feedback を読み、
一度見せたものを台帳（memory-reviews.jsonl）で次の retro から外す。壊れ方が
「feedback を 0 件と読む」「見せたものがまた出る」「直した feedback が出ない」で、
どれも**出力を見ても異常に見えない**。期待値はテスト側で独立に組む（digest は hashlib で計算）。

memory は架空のものを一時ディレクトリに作る（実際の memory の本文を fixture に写さない）。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import git_env

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "failure-journal" / "scripts" / "memory-feedback.sh"
BASH = shutil.which("bash") or "/bin/bash"

FEEDBACK_NESTED = """---
name: feedback-a
description: 架空の規則 A
metadata:
  type: feedback
---

架空の本文 A
"""

FEEDBACK_FLAT_FOLDED = """---
name: "feedback-b"
description: >
  架空の規則 B の
  折り返し
type: feedback
---

架空の本文 B
"""

PROJECT = """---
name: project-c
description: 架空の project
metadata:
  type: project
---

本文 C
"""

NO_FRONTMATTER = "type: feedback\n本文 D（frontmatter が無い）\n"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class MemoryFeedbackTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.mem = self.dir / "memory"
        self.mem.mkdir()
        (self.mem / "MEMORY.md").write_text("---\ntype: feedback\n---\n索引\n", encoding="utf-8")
        (self.mem / "feedback_a.md").write_text(FEEDBACK_NESTED, encoding="utf-8")
        (self.mem / "feedback_b.md").write_text(FEEDBACK_FLAT_FOLDED, encoding="utf-8")
        (self.mem / "project_c.md").write_text(PROJECT, encoding="utf-8")
        (self.mem / "loose_d.md").write_text(NO_FRONTMATTER, encoding="utf-8")
        self.reviews = self.dir / "fj" / "memory-reviews.jsonl"

    def run_script(self, *args: str, env: dict | None = None,
                   cwd: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [BASH, str(SCRIPT), *args],
            capture_output=True, text=True, cwd=str(cwd or self.dir),
            env=env if env is not None else self.base_env(),
        )

    @staticmethod
    def base_env() -> dict:
        # CLAUDE_PROJECT_DIR は台帳の既定の書き込み先を決めるので、継承すると実 repo に書きうる
        env = git_env.scrub(os.environ.copy())
        env.pop("CLAUDE_PROJECT_DIR", None)
        return env

    def list_json(self) -> dict:
        r = self.run_script("list", "--memory-dir", str(self.mem), "--reviews", str(self.reviews))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def mark(self, file: str, digest: str, verdict: str = "accepted", *extra: str
             ) -> subprocess.CompletedProcess:
        return self.run_script("mark", "--file", file, "--digest", digest, "--verdict", verdict,
                               "--reviews", str(self.reviews), "--now", "2026-12-08T00:00:00Z",
                               *extra)

    # --- list ---

    def test_lists_only_feedback_with_frontmatter(self) -> None:
        out = self.list_json()
        self.assertTrue(out["exists"])
        self.assertEqual(out["feedback_total"], 2)
        self.assertEqual(out["already_reviewed"], 0)
        self.assertEqual(sorted(i["file"] for i in out["items"]), ["feedback_a.md", "feedback_b.md"])

    def test_reads_name_description_and_digest(self) -> None:
        items = {i["file"]: i for i in self.list_json()["items"]}
        self.assertEqual(items["feedback_a.md"]["name"], "feedback-a")
        self.assertEqual(items["feedback_a.md"]["description"], "架空の規則 A")
        self.assertEqual(items["feedback_b.md"]["name"], "feedback-b")
        self.assertEqual(items["feedback_b.md"]["description"], "架空の規則 B の 折り返し")
        self.assertEqual(items["feedback_a.md"]["digest"], sha(self.mem / "feedback_a.md"))
        self.assertFalse(items["feedback_a.md"]["changed"])

    def test_missing_memory_dir_reports_path(self) -> None:
        missing = self.dir / "nope"
        r = self.run_script("list", "--memory-dir", str(missing), "--reviews", str(self.reviews))
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertFalse(out["exists"])
        self.assertEqual(out["memory_dir"], str(missing))
        self.assertEqual(out["items"], [])

    def test_memory_dir_without_md_files_is_empty(self) -> None:
        empty = self.dir / "empty"
        (empty / "dir.md").mkdir(parents=True)
        for d in (empty, self.dir / "none"):
            d.mkdir(exist_ok=True)
            with self.subTest(dir=d.name):
                r = self.run_script("list", "--memory-dir", str(d), "--reviews", str(self.reviews))
                self.assertEqual((r.returncode, r.stderr), (0, ""))
                out = json.loads(r.stdout)
                self.assertTrue(out["exists"])
                self.assertEqual((out["feedback_total"], out["items"]), (0, []))

    # --- 台帳 ---

    def test_reviewed_item_is_hidden(self) -> None:
        r = self.mark("feedback_a.md", sha(self.mem / "feedback_a.md"), "rejected")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = self.list_json()
        self.assertEqual(out["already_reviewed"], 1)
        self.assertEqual([i["file"] for i in out["items"]], ["feedback_b.md"])

    def test_edited_item_reappears_as_changed(self) -> None:
        self.mark("feedback_a.md", sha(self.mem / "feedback_a.md"), "accepted", "--target", "hook")
        with (self.mem / "feedback_a.md").open("a", encoding="utf-8") as f:
            f.write("追記\n")
        items = {i["file"]: i for i in self.list_json()["items"]}
        self.assertIn("feedback_a.md", items)
        self.assertTrue(items["feedback_a.md"]["changed"])
        self.assertFalse(items["feedback_b.md"]["changed"])
        self.assertEqual(items["feedback_a.md"]["previous"], {
            "reviewed_at": "2026-12-08T00:00:00Z", "verdict": "accepted", "target": "hook"})
        self.assertIsNone(items["feedback_b.md"]["previous"])

    def test_previous_is_the_last_review_of_the_file(self) -> None:
        self.mark("feedback_a.md", "0" * 64, "accepted", "--target", "hook")
        self.mark("feedback_b.md", "2" * 64, "accepted", "--target", "skill")
        self.mark("feedback_a.md", "1" * 64, "rejected")
        items = {i["file"]: i for i in self.list_json()["items"]}
        # rejected では target を省ける
        self.assertEqual(items["feedback_a.md"]["previous"], {
            "reviewed_at": "2026-12-08T00:00:00Z", "verdict": "rejected", "target": None})
        self.assertEqual(items["feedback_b.md"]["previous"]["target"], "skill")

    def test_same_digest_under_other_file_is_not_hidden(self) -> None:
        self.mark("other.md", sha(self.mem / "feedback_a.md"), "rejected")
        files = [i["file"] for i in self.list_json()["items"]]
        self.assertIn("feedback_a.md", files)

    def test_invalid_ledger_lines_are_skipped(self) -> None:
        self.reviews.parent.mkdir(parents=True)
        digest = sha(self.mem / "feedback_a.md")
        self.reviews.write_text(
            # 文字列でない file / digest と object でない行も読み飛ばす（素通しすると後段の文字列の連結で jq が落ちる）
            "not json\n\n5\n[]\n" + json.dumps({"file": "feedback_b.md"}) + "\n"
            + json.dumps({"file": 1, "digest": digest}) + "\n"
            + json.dumps({"file": "feedback_b.md", "digest": 1}) + "\n"
            + json.dumps({"file": "feedback_a.md", "digest": digest}) + "\n",
            encoding="utf-8")
        out = self.list_json()
        self.assertEqual([i["file"] for i in out["items"]], ["feedback_b.md"])

    def test_mark_writes_schema_without_body(self) -> None:
        digest = sha(self.mem / "feedback_a.md")
        r = self.mark("feedback_a.md", digest, "accepted", "--target", "hook")
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = [json.loads(x) for x in self.reviews.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(rows, [{"reviewed_at": "2026-12-08T00:00:00Z", "file": "feedback_a.md",
                                 "digest": digest, "verdict": "accepted", "target": "hook"}])
        r = self.mark("feedback_b.md", sha(self.mem / "feedback_b.md"), "rejected")
        self.assertEqual(r.returncode, 0, r.stderr)
        last = json.loads(self.reviews.read_text(encoding="utf-8").splitlines()[-1])
        self.assertNotIn("target", last)

    def test_mark_rejects_bad_arguments(self) -> None:
        good = sha(self.mem / "feedback_a.md")
        cases = [
            ("feedback_a.md", good, "maybe", ()),
            ("feedback_a.md", good[:-1], "rejected", ()),
            ("feedback_a.md", good.upper(), "rejected", ()),
            ("feedback_a.md", good, "accepted", ("--target", "agents")),
            ("feedback_a.md", good, "accepted", ()),
            ("feedback_a.md", good, "accepted", ("--target", "none")),
            ("sub/feedback_a.md", good, "rejected", ()),
        ]
        for file, digest, verdict, extra in cases:
            with self.subTest(digest=digest[:8], verdict=verdict, extra=extra):
                r = self.mark(file, digest, verdict, *extra)
                self.assertEqual(r.returncode, 2)
        self.assertFalse(self.reviews.exists())
        r = self.run_script("mark", "--file", "feedback_a.md", "--reviews", str(self.reviews))
        self.assertEqual(r.returncode, 2)

    def test_unknown_subcommand_is_undecidable(self) -> None:
        self.assertEqual(self.run_script().returncode, 2)
        self.assertEqual(self.run_script("list", "--bogus").returncode, 2)

    # --- memory の置き場の導出 ---

    def test_default_paths_use_main_checkout_from_worktree(self) -> None:
        env = git_env.scrub(os.environ.copy())
        env["HOME"] = str(self.dir / "home")
        env.pop("CLAUDE_PROJECT_DIR", None)
        main = self.dir / "repo.main x"
        main.mkdir()
        git = ["git", "-C", str(main)]
        subprocess.run([*git, "init", "-q", "-b", "main"], check=True, env=env)
        subprocess.run([*git, "config", "user.email", "t@example.com"], check=True, env=env)
        subprocess.run([*git, "config", "user.name", "t"], check=True, env=env)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "init"], check=True, env=env)
        wt = self.dir / "wt"
        subprocess.run([*git, "worktree", "add", "-q", str(wt)], check=True, env=env)

        # 期待値はテスト側で独立に組む（英数字以外を - に置き換える。空白も含む）
        resolved = str(main.resolve())
        slug = "".join(c if c.isascii() and c.isalnum() else "-" for c in resolved)
        expected = Path(env["HOME"]) / ".claude" / "projects" / slug / "memory"
        for cwd in (main, wt):
            with self.subTest(cwd=cwd.name):
                r = self.run_script("list", "--reviews", str(self.reviews), env=env, cwd=cwd)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(json.loads(r.stdout)["memory_dir"], str(expected))

        # 台帳も worktree からメインのチェックアウトに書く（worktree ごとに分かれると見せ直しが起きる）
        r = self.run_script("mark", "--file", "feedback_a.md", "--digest", "0" * 64,
                            "--verdict", "rejected", env=env, cwd=wt)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((main / ".claude" / "failure-journal" / "memory-reviews.jsonl").is_file())
        self.assertFalse((wt / ".claude").exists())

    def test_separate_git_dir_uses_work_tree(self) -> None:
        # git dir が作業ツリーの外にある repo では、git dir の親ではなく作業ツリーの根に台帳を置く
        env = self.base_env()
        env["HOME"] = str(self.dir / "home")
        wt = self.dir / "sep-wt"
        gd = self.dir / "sep-gitdir"
        subprocess.run(["git", "init", "-q", f"--separate-git-dir={gd}", str(wt)], check=True, env=env)
        r = self.run_script("mark", "--file", "feedback_a.md", "--digest", "0" * 64,
                            "--verdict", "rejected", env=env, cwd=wt)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((wt / ".claude" / "failure-journal" / "memory-reviews.jsonl").is_file())
        self.assertFalse((self.dir / ".claude").exists())

    def test_jq_missing_is_undecidable(self) -> None:
        bindir = self.dir / "bin"
        bindir.mkdir()
        for tool in ("dirname", "basename", "sed", "awk", "git", "date", "mkdir"):
            p = shutil.which(tool)
            if p:
                (bindir / tool).symlink_to(p)
        env = git_env.scrub(os.environ.copy())
        env["PATH"] = str(bindir)
        r = self.run_script("list", "--memory-dir", str(self.mem), env=env)
        self.assertEqual(r.returncode, 2)
        self.assertIn("jq", r.stderr)


if __name__ == "__main__":
    unittest.main()

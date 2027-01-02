#!/usr/bin/env python3
"""dev-workflow の `verify-scope.sh`（変更に要る動作確認の範囲の判定）の CLI テスト（GitHub issue #831）.

**何を守るか**: 帯の動作確認の色がこの結果で決まる。`backend` に倒れすぎると、画面を見ていない変更が緑になり、
`ui` に倒れすぎると、バックエンドだけの変更がいつまでも緑にならない。**どちらも対で見る**。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from git_env import scrub
from utf8_locale import JAPANESE_NAMES, UTF8, needs_utf8

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "dev-workflow" / "scripts" / "verify-scope.sh"

WEB = json.dumps({"scripts": {"dev": "next dev"}, "dependencies": {"next": "15"}})
API = json.dumps({"scripts": {"start": "node ."}, "dependencies": {"express": "5"}})


class VerifyScopeTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")
        self.git("config", "core.excludesFile", "/dev/null")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.path, capture_output=True, text=True, env=scrub(),
                              check=True).stdout

    def write(self, rel: str, body: str = "x\n") -> None:
        p = self.path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")

    def commit(self) -> None:
        self.git("add", "-A")
        self.git("commit", "-qm", "c")

    def start(self, files: dict[str, str]) -> None:
        """既定ブランチに files を置き、作業ブランチへ移る."""
        for rel, body in files.items():
            self.write(rel, body)
        self.commit()
        self.git("switch", "-qc", "feat/x")

    def raw(self, *args: str, cwd: Path | None = None, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(SCRIPT), *args], cwd=cwd or self.path, capture_output=True, text=True,
                              env=scrub(**env))

    def run_scope(self, *args: str, cwd: Path | None = None, **env: str) -> dict[str, str]:
        r = self.raw(*args, cwd=cwd, **env)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return dict(line.split("=", 1) for line in r.stdout.splitlines())

    def reset(self) -> None:
        self.git("reset", "-q", "--hard", "main")
        self.git("clean", "-fdq")

    @needs_utf8
    def test_japanese_directories_are_all_examined(self):
        """1 つだけ混ざる画面の package は、並び順のどこにあっても、ほかの名前に隠れない."""
        self.start({f"{name}/package.json": API for name in JAPANESE_NAMES})
        for web in JAPANESE_NAMES:
            with self.subTest(web=web):
                self.write(f"{web}/package.json", WEB)
                for name in JAPANESE_NAMES:
                    self.write(f"{name}/util.ts")
                self.assertEqual(self.run_scope(LC_ALL=UTF8)["NEED"], "unknown")
                self.reset()

    def test_kind_of_each_file(self):
        self.start({"web/package.json": WEB, "api/package.json": API})
        cases = {
            "web/src/page.tsx": "ui",
            "web/src/a.CSS": "ui",
            "web/src/hooks/use-x.ts": "ui",
            "web/app/route.ts": "ui",
            "web/app/api/users/route.ts": "backend",
            # 画面とサーバーを 1 つで持つ枠組みでは、共通のコードがどちらで動くかを決められない
            "web/src/lib/util.ts": "unknown",
            "web/tailwind.config.ts": "ui",
            "web/prisma/schema.prisma": "backend",
            # 同じ名前のディレクトリでも、Web の package でなければ画面ではない
            "api/src/routes/users.ts": "backend",
            "scripts/hooks/x.ts": "backend",
            "api/src/main.go": "backend",
            "api/db/migrate.sql": "backend",
            "api/src/日本語.py": "backend",
            "web/src/日本語.tsx": "ui",
            "README.md": "none",
            "docs/index.html": "none",
            "web/src/page.test.tsx": "none",
            "api/tests/test_x.py": "none",
            ".github/workflows/ci.yml": "none",
            ".claude/state.json": "none",
            "api/src/testing.py": "backend",
            # 依存とビルドの定義は .txt でも動作を変える
            "api/requirements.txt": "backend",
            "CMakeLists.txt": "backend",
            "web/README.txt": "none",
            # 文書・テストと同じ名前のディレクトリでも、製品の一部なら数える
            "apps/docs/app/page.tsx": "ui",
            "packages/test/run.py": "backend",
            "apps/web/docs/index.html": "none",
            "backend/docs/service.py": "backend",
            "web/app/docs/page.tsx": "ui",
            "web/src/components/test/Button.tsx": "ui",
            "api/specs/model.py": "backend",
            "web/docs/guide.html": "none",
            "api/tests/fixtures/a.json": "none",
            "api/src/test/java/A.java": "none",
            "docs/src/index.html": "none",
            "server/test/run.py": "none",
            "web/src/__snapshots__/a.test.tsx.snap": "none",
            "playwright.config.ts": "none",
            "web/.storybook/preview.tsx": "none",
            ".gitlab-ci.yml": "none",
            # サーバーが組み立てる画面
            "app/views/users/index.html.erb": "ui",
            "api/templates/mail.ejs": "ui",
            "config/database.yml.erb": "backend",
            # 画面と同じ package.json を使うサーバーのコード
            "web/server/routes/users.ts": "backend",
            "web/src/routes/users/+server.ts": "backend",
            "web/src/routes/users/+page.ts": "ui",
        }
        for rel, want in cases.items():
            for committed in (False, True):
                with self.subTest(rel, committed=committed):
                    self.write(rel)
                    if committed:
                        self.commit()
                    self.assertEqual(self.run_scope()["NEED"], want)
                    self.reset()

    def test_package_decides_where_a_script_runs(self):
        react, nest = {"react": "19"}, {"@nestjs/core": "11"}
        cases = [
            (react, "src/main.ts", "ui"), (react, "src/lib/format.ts", "ui"), (react, "server/index.ts", "backend"),
            (react, "a.py", "backend"), (nest, "src/app/x.ts", "backend"),
            # 画面とサーバーが 1 つの package.json を分け合う repo（Nx など）
            ({**react, **nest}, "apps/api/src/app/x.ts", "backend"),
            ({**react, **nest}, "apps/billing-api/src/app/x.ts", "backend"),
            ({**react, **nest}, "src/routes/users.ts", "unknown"),
            ({**react, **nest}, "apps/web/src/a.tsx", "ui"),
        ]
        self.start({"README.md": "x\n"})
        for deps, rel, want in cases:
            with self.subTest(rel, deps=sorted(deps)):
                self.git("switch", "-q", "main")
                self.write("package.json", json.dumps({"scripts": {"dev": "x"}, "dependencies": deps}))
                self.git("add", "-A")
                self.git("commit", "-q", "--allow-empty", "-m", "c")
                self.git("switch", "-qC", "feat/x")
                self.write(rel)
                got = self.run_scope()
                self.assertEqual((got["NEED"], got["REASON"] != ""), (want, want == "unknown"))
                self.reset()

    def test_real_index_is_not_rewritten(self):
        self.start({"package.json": API, "a.py": "1\n"})
        index = self.path / ".git" / "index"
        before = index.stat()
        # 中身は同じで時刻だけが違うファイルがあると、git diff は index を書き直す
        os.utime(self.path / "a.py", (1, 1))
        self.assertEqual(self.run_scope()["NEED"], "none")
        after = index.stat()
        self.assertEqual((after.st_ino, after.st_mtime_ns), (before.st_ino, before.st_mtime_ns))

    def test_any_ui_file_makes_the_whole_change_ui(self):
        self.start({"web/package.json": WEB})
        self.write("api/a.py")
        self.commit()
        self.assertEqual(self.run_scope()["NEED"], "backend")
        self.write("web/src/a.tsx")
        self.assertEqual(self.run_scope()["NEED"], "ui")

    def test_long_list_is_still_ui(self):
        self.start({"package.json": WEB})
        self.write("a/first.tsx")
        for i in range(1500):
            self.write(f"z/{'long-directory-name-' * 4}/file-{i}.py")
        self.assertEqual(self.run_scope()["NEED"], "ui")

    def test_no_change_and_deletion(self):
        self.start({"package.json": WEB, "src/a.tsx": "x\n"})
        self.assertEqual(self.run_scope()["NEED"], "none")
        self.git("rm", "-q", "src/a.tsx")
        self.assertEqual(self.run_scope()["NEED"], "ui")

    def test_commits_on_the_default_branch_after_the_fork_do_not_count(self):
        self.start({"package.json": WEB})
        self.git("switch", "-q", "main")
        self.write("src/a.tsx")
        self.commit()
        self.git("switch", "-q", "feat/x")
        self.write("server/a.py")
        self.assertEqual(self.run_scope()["NEED"], "backend")

    def test_app_is_something_that_starts(self):
        cases = {
            "compose.yaml": "yes", "deploy/docker-compose.dev.yml": "yes", "api/Dockerfile": "yes",
            "manage.py": "yes", "cmd/x/main.go": "yes", "src/lib.py": "no",
            # テスト用の置き場にある起動設定は、この repo のアプリではない
            "tests/compose.yaml": "no",
        }
        self.start({"README.md": "x\n"})
        for rel, want in cases.items():
            with self.subTest(rel):
                self.write(rel)
                self.assertEqual(self.run_scope()["APP"], want)
                self.reset()
        nx = json.dumps({"targets": {"serve": {"executor": "@nx/vite:dev-server"}}})
        for name, body, want in (("package.json", WEB, "yes"), ("project.json", nx, "yes"),
                                 ("package.json", json.dumps({"scripts": {"build": "tsc"}}), "no")):
            with self.subTest(body):
                self.write(f"pkg/{name}", body)
                self.assertEqual(self.run_scope()["APP"], want)
                self.reset()

    def test_deleted_package_is_not_an_app(self):
        """消しただけの package.json は index に残る。無いファイルを読んでも、標準エラーに何も出さない."""
        self.start({"package.json": WEB})
        (self.path / "package.json").unlink()
        self.assertEqual(self.run_scope()["APP"], "no")

    def test_changed_after_compares_contents(self):
        self.start({"package.json": API, "a.py": "1\n", "sub/keep.py": "x\n"})
        self.write("a.py", "2\n")
        self.write("new.py")
        staged = self.git("diff", "--cached", "--name-only")
        git_dir = sorted(p.name for p in (self.path / ".git").iterdir())
        tree = self.raw("--snapshot", cwd=self.path / "sub").stdout.strip()
        self.assertRegex(tree, r"^[0-9a-f]{40}$")
        self.assertEqual(self.git("diff", "--cached", "--name-only"), staged)
        self.assertEqual(sorted(p.name for p in (self.path / ".git").iterdir()), git_dir)
        after = lambda: self.run_scope("--since", tree)["CHANGED_AFTER"]
        self.assertEqual(after(), "no")
        # ターンのたびに呼ばれるので、repo に object を溜めない
        self.write("draft.py", "not stored\n")
        self.assertEqual(after(), "yes")
        blob = self.git("hash-object", "draft.py").strip()
        self.assertNotEqual(subprocess.run(["git", "cat-file", "-e", blob], cwd=self.path, capture_output=True,
                                           env=scrub()).returncode, 0)
        (self.path / "draft.py").unlink()
        self.commit()
        self.assertEqual(after(), "no")
        self.write("README.md")
        self.write("tests/test_a.py")
        self.assertEqual(after(), "no")
        self.write("a.py", "3\n")
        self.assertEqual(after(), "yes")
        self.write("a.py", "2\n")
        self.assertEqual(after(), "no")
        self.write("untracked.py")
        self.assertEqual(after(), "yes")

    def test_nested_worktree_is_not_this_branch(self):
        self.start({"package.json": API})
        tree = self.raw("--snapshot").stdout.strip()
        self.git("worktree", "add", "-q", "-b", "other", "wt")
        self.assertEqual(self.run_scope("--since", tree), {"NEED": "none", "APP": "yes", "REASON": "", "CHANGED_AFTER": "no"})

    def test_large_untracked_file_is_not_stored(self):
        self.start({"package.json": API})
        for size, stored in ((10_000_000, True), (10_000_001, False)):
            with self.subTest(size):
                (self.path / "dump.sql").write_bytes(b"\0" * size)
                tree = self.raw("--snapshot").stdout.strip()
                self.assertEqual("dump.sql" in self.git("ls-tree", "--name-only", tree).split(), stored)
        # 控えたときに除いたファイルをコミットしても、後の変更に数えない
        self.commit()
        self.assertEqual(self.run_scope("--since", tree)["CHANGED_AFTER"], "no")
        self.write("a.py")
        self.assertEqual(self.run_scope("--since", tree)["CHANGED_AFTER"], "yes")

    def test_leftover_of_a_killed_run_is_removed(self):
        self.start({"package.json": API})
        with tempfile.TemporaryDirectory() as d:
            old, new, other = (Path(d) / n for n in ("dev-workflow-verify-scope.old", "dev-workflow-verify-scope.new", "keep"))
            for p in (old, new, other):
                p.mkdir()
            for p in (old, other):
                os.utime(p, (0, 0))
            subprocess.run(["bash", str(SCRIPT), "--snapshot"], cwd=self.path, capture_output=True, check=True,
                           env={**scrub(), "TMPDIR": d})
            # 動いている途中の別の回（新しいもの）は消さない
            self.assertEqual({p.name for p in Path(d).iterdir()}, {new.name, other.name})

    def test_default_branch_without_remote_is_undecidable(self):
        for rel, body in {"package.json": API, "api/a.py": "1\n"}.items():
            self.write(rel, body)
        self.commit()
        self.write("api/a.py", "2\n")
        self.assertEqual(self.run_scope()["NEED"], "unknown")
        self.commit()
        self.assertEqual(self.run_scope()["NEED"], "unknown")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD~1")
        self.assertEqual(self.run_scope()["NEED"], "backend")

    def test_undecidable(self):
        self.start({"package.json": API})
        self.assertEqual(self.run_scope("--since", "f" * 40)["CHANGED_AFTER"], "unknown")
        self.git("branch", "-qm", "main", "trunk")
        self.assertEqual(self.run_scope()["NEED"], "unknown")
        (self.path / ".git" / "index").write_bytes(b"broken")
        self.assertEqual(self.raw().stdout.splitlines()[:2], ["NEED=unknown", "APP=yes"])
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.run_scope(cwd=Path(d))["NEED"], "unknown")
            self.assertEqual(self.raw("--snapshot", cwd=Path(d)).returncode, 1)
        for args in (["--since"], ["--x"]):
            self.assertEqual(self.raw(*args).returncode, 2)


if __name__ == "__main__":
    unittest.main()

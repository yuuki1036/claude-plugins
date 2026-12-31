#!/usr/bin/env python3
"""`harness-keeper` 同梱スクリプトの回帰テスト（CLI 境界越しの subprocess テスト）.

**なぜあるか**（GitHub issue #187）: どちらも「決定的検査で LLM 判断を代替する」ために
置かれたスクリプトなのに、テストが 1 件も無かった。壊れても cc-catch-up の実行中にしか
分からず、しかも壊れ方が「schema 違反を見逃す」「プロファイルが空で返る」なので
**LLM 側が異常に気づけない**（空の入力を受け取ってもそれらしい判断を返す）。

置き場所が `skills/*/scripts/` で、`*/scripts/**` にも `*/hooks/**` にも掛からない位置に
あったため構文検査からも漏れていた（#177 で glob を広げて解消済み）。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from git_env import scrub

ROOT =Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "harness-keeper" / "skills" / "cc-catch-up" / "scripts"
VALIDATE = SCRIPTS / "validate-state.py"
SCAN = SCRIPTS / "scan-frontmatter.sh"
INIT = SCRIPTS / "init-state-dir.sh"
WATCH = SCRIPTS / "cc-version-watch.py"
SCHEMA = ROOT / "harness-keeper" / "skills" / "cc-catch-up" / "references" / "state-schema.json"


def _valid_state() -> dict:
    """schema を満たす最小の state（**期待値はテスト側で独立に組む**）."""
    return {
        "lastCatchUpVersion": "2.1.100",
        "lastCatchUpModel": "claude-opus-5",
        "lastCatchUpDate": "2026-08-28",
        "lastPruningDate": "2026-08-28",
        "appliedFeatures": [],
        "skippedFeatures": [],
        "prunedConstraints": [],
        "preservedConstraints": [],
    }


class ValidateStateTest(unittest.TestCase):
    """`validate-state.py` の exit code 契約: 0 valid / 1 違反 / 2 読めない."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _run(self, state: object, *, raw: str | None = None) -> subprocess.CompletedProcess[str]:
        p = self.dir / "state.json"
        p.write_text(raw if raw is not None else json.dumps(state, ensure_ascii=False),
                     encoding="utf-8")
        return subprocess.run(
            ["python3", str(VALIDATE), str(p), "--schema", str(SCHEMA)],
            capture_output=True, text=True, timeout=30)

    def test_a_valid_state_passes(self):
        r = self._run(_valid_state())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_a_missing_required_key_is_a_violation(self):
        state = _valid_state()
        del state["appliedFeatures"]
        r = self._run(state)
        self.assertEqual(r.returncode, 1, "required 欠落を通している")
        self.assertIn("appliedFeatures", r.stdout + r.stderr)

    def test_an_unknown_key_is_a_violation(self):
        """`additionalProperties: false` — schema drift をここで弾くのが目的."""
        state = _valid_state()
        state["totallyNewField"] = 1
        r = self._run(state)
        self.assertEqual(r.returncode, 1, "未知キーを通している（drift を検出できない）")

    def test_a_wrong_type_is_a_violation(self):
        state = _valid_state()
        state["appliedFeatures"] = "配列であるべき"
        self.assertEqual(self._run(state).returncode, 1)

    def test_a_broken_json_is_unreadable_not_a_violation(self):
        """壊れた JSON は 2（読めない）。1 に畳むと「直せる違反」と区別できない."""
        r = self._run(None, raw="{ not json")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_a_missing_file_is_unreadable(self):
        r = subprocess.run(
            ["python3", str(VALIDATE), str(self.dir / "none.json"), "--schema", str(SCHEMA)],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 2)

    def test_the_shipped_schema_itself_is_loadable(self):
        """schema が壊れていたら全検証が無意味になるので、それ自体を読めることを見る."""
        data = json.loads(SCHEMA.read_text(encoding="utf-8"))
        self.assertIn("properties", data)
        self.assertIs(data.get("additionalProperties"), False,
                      "additionalProperties が false でないと drift を弾けない")


class ScanFrontmatterTest(unittest.TestCase):
    """`scan-frontmatter.sh` は Phase 3 の入力を作る。**空を返しても LLM は気づけない**."""

    def _run(self, *args: str, cwd: Path | None = None,
             env: dict | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(SCAN), *args], capture_output=True, text=True,
                              timeout=120, cwd=str(cwd or ROOT), env=env)

    def test_the_repository_scan_returns_every_plugin(self):
        r = self._run(str(ROOT))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        data = json.loads(r.stdout)
        expected = {p.parents[1].name for p in ROOT.glob("*/.claude-plugin/plugin.json")}
        self.assertEqual({d["plugin"] for d in data}, expected,
                         "走査対象のプラグインが欠けている（空振りに気づけない型）")

    def test_a_single_plugin_can_be_selected(self):
        r = self._run(str(ROOT), "--plugin", "adr-keeper")
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        data = json.loads(r.stdout)
        self.assertEqual([d["plugin"] for d in data], ["adr-keeper"])

    def test_the_profile_carries_frontmatter_keys(self):
        """キー抽出が空だと Phase 3 が「機能を使っていない」と誤判断する."""
        r = self._run(str(ROOT), "--plugin", "adr-keeper")
        skills = json.loads(r.stdout)[0]["skills"]
        self.assertTrue(skills, "skills が空")
        self.assertIn("allowed-tools", skills[0]["frontmatter_keys"])

    def test_an_unknown_plugin_yields_an_empty_array(self):
        """存在しない名前でも壊れた JSON を吐かない（下流が JSON パース前提）."""
        r = self._run(str(ROOT), "--plugin", "no-such-plugin")
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertEqual(json.loads(r.stdout), [])

    def test_output_is_valid_json_even_for_an_empty_repository(self):
        with tempfile.TemporaryDirectory() as t:
            r = self._run(t)
            self.assertEqual(r.returncode, 0, r.stderr[-2000:])
            self.assertEqual(json.loads(r.stdout), [])

    def test_without_jq_it_reports_that_it_could_not_run(self):
        """`jq` 不在は 2（判定不能）。0 で空配列を返すと「機能ゼロ」と区別できない.

        **「このディレクトリには無いはず」に頼らない**（.claude/rules/tests.md）— 引ける側を
        列挙して PATH を作る。
        """
        with tempfile.TemporaryDirectory() as t:
            bin_dir = Path(t)
            for name in ("bash", "grep", "sed", "awk", "cat", "find", "sort", "head", "basename",
                         "dirname", "cut", "tr", "ls"):
                real = shutil.which(name)
                if real:
                    (bin_dir / name).symlink_to(real)
            r = self._run(str(ROOT), env={"PATH": str(bin_dir)})
            self.assertEqual(r.returncode, 2, "jq 不在を緑で返している: " + r.stdout[:200])


class InitStateDirTest(unittest.TestCase):
    """`init-state-dir.sh`: state dir の用意と、追跡済みの state file の報告（GitHub issue #540）."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.state_dir = self.root / ".claude" / "harness-keeper"

    def tearDown(self):
        self._tmp.cleanup()

    def _env(self, **extra: str) -> dict[str, str]:
        # 作業中のセッションの CLAUDE_PROJECT_DIR を継承させない（既定の root が実 repo を指す）
        env = {k: v for k, v in scrub().items() if k != "CLAUDE_PROJECT_DIR"}
        env["HOME"] = str(self.root / "home")
        env.update(extra)
        return env

    def _run(self, *args: str, env: dict[str, str] | None = None):
        return subprocess.run(["bash", str(INIT), *args], capture_output=True, text=True,
                              env=env if env is not None else self._env(), timeout=30)

    def _git(self, *args: str):
        subprocess.run(["git", *args], cwd=self.root, env=self._env(), check=True,
                       capture_output=True, text=True)

    def _init_repo(self):
        self._git("init", "-q")
        self._git("config", "user.email", "t@example.com")
        self._git("config", "user.name", "t")

    def _tracked(self, out: str) -> list[str]:
        return [line.split("=", 1)[1] for line in out.splitlines() if line.startswith("tracked=")]

    def test_it_creates_the_dir_and_an_ignore_all_gitignore(self):
        r = self._run(str(self.root))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.state_dir / ".gitignore").read_text(), "*\n")
        self.assertIn(f"state_dir={self.state_dir}", r.stdout.splitlines())

    def test_an_existing_gitignore_is_left_as_is(self):
        self.state_dir.mkdir(parents=True)
        (self.state_dir / ".gitignore").write_text("own-rule\n")
        r = self._run(str(self.root))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.state_dir / ".gitignore").read_text(), "own-rule\n")

    def test_an_untracked_state_file_stays_out_of_git_status_and_is_not_reported(self):
        self._init_repo()
        r = self._run(str(self.root))
        (self.state_dir / "cc-catch-up-state.json").write_text("{}\n")
        status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"],
                                cwd=self.root, env=self._env(), capture_output=True, text=True)
        self.assertEqual(status.stdout, "", "state file か .gitignore が未追跡として出ている")
        self.assertEqual(self._tracked(r.stdout), [])

    def test_a_tracked_state_file_is_reported(self):
        self._init_repo()
        self.state_dir.mkdir(parents=True)
        (self.state_dir / "cc-catch-up-state.json").write_text("{}\n")
        self._git("add", ".")
        self._git("commit", "-q", "-m", "init")
        r = self._run(str(self.root))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self._tracked(r.stdout), [".claude/harness-keeper/cc-catch-up-state.json"])

    def test_a_tracked_state_file_at_the_old_path_is_reported(self):
        self._init_repo()
        old = self.root / ".claude" / "claude-meta"
        old.mkdir(parents=True)
        (old / "cc-catch-up-state.json").write_text("{}\n")
        self._git("add", ".")
        self._git("commit", "-q", "-m", "init")
        r = self._run(str(self.root))
        self.assertEqual(self._tracked(r.stdout), [".claude/claude-meta/cc-catch-up-state.json"])

    def test_a_root_outside_git_reports_nothing_and_succeeds(self):
        r = self._run(str(self.root))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self._tracked(r.stdout), [])
        self.assertEqual(r.stderr, "")

    def test_without_an_argument_it_uses_claude_project_dir(self):
        project = self.root / "project"
        project.mkdir()
        r = self._run(env=self._env(CLAUDE_PROJECT_DIR=str(project)))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((project / ".claude" / "harness-keeper" / ".gitignore").is_file())
        self.assertFalse((self.root / "home" / ".claude").exists(), "HOME 側にも書いている")

    def test_an_uncreatable_dir_fails_with_exit_1(self):
        (self.root / ".claude").write_text("not a dir\n")
        r = self._run(str(self.root))
        self.assertEqual(r.returncode, 1)
        self.assertIn("FATAL", r.stderr)


class _WatchBase(unittest.TestCase):
    """`cc-version-watch.py` の共通の土台（GitHub issue #706）. 実機の state dir と claude に当てない."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.state_dir = self.root / "state"
        self.state_dir.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.addCleanup(self._tmp.cleanup)

    def stub_claude(self, out: str = "2.1.348 (Claude Code)", rc: int = 0) -> None:
        # bash builtin だけで書く（PATH を作った bin だけに絞る場面でも動く / testing-pitfalls ③）
        p = self.bin / "claude"
        p.write_text("#!/bin/bash\necho '%s'\nexit %d\n" % (out, rc), encoding="utf-8")
        p.chmod(0o755)

    def env(self, **extra: str) -> dict[str, str]:
        env = {k: v for k, v in scrub().items() if k != "CLAUDE_PROJECT_DIR"}
        env["HOME"] = str(self.root / "home")
        env["PATH"] = str(self.bin) + os.pathsep + env.get("PATH", "")
        # 一時 dir が git の作業ツリーの中にあっても、上の repo を見に行かせない（testing-pitfalls の「環境の不在」）
        env["GIT_CEILING_DIRECTORIES"] = str(self.root)
        env.update(extra)
        return env

    def run_watch(self, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(WATCH), *args], capture_output=True, text=True,
                              env=env if env is not None else self.env(), timeout=60)

    @staticmethod
    def kv(out: str) -> dict[str, str]:
        return dict(line.split("=", 1) for line in out.splitlines() if "=" in line)

    def write(self, name: str, data: object, raw: str | None = None) -> Path:
        p = self.state_dir / name
        p.write_text(raw if raw is not None else json.dumps(data), encoding="utf-8")
        return p

    def check(self, *args: str) -> subprocess.CompletedProcess[str]:
        return self.run_watch("check", "--state-dir", str(self.state_dir), *args)


class CcVersionWatchCheckTest(_WatchBase):
    def test_same_as_the_unattended_record_is_unchanged_and_a_new_version_is_changed(self):
        self.write("cc-catch-up-unattended.json", {"schema_version": 1, "lastReportedVersion": "2.1.348"})
        r = self.check("--current", "2.1.348")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.kv(r.stdout), {"current": "2.1.348", "baseline": "2.1.348",
                                             "baseline_source": "unattended", "status": "unchanged"})
        r = self.check("--current", "2.1.349")
        self.assertEqual(r.returncode, 0, r.stderr)
        kv = self.kv(r.stdout)
        self.assertEqual(kv["status"], "changed")
        # 日付はテスト側の today() と比べない（日付の変わり目で落ちる）
        self.assertRegex(kv["report_path"], r"^%s%s\d{4}-\d{2}-\d{2}-2\.1\.349\.md$"
                         % (re.escape(str(self.state_dir / "reports")), re.escape(os.sep)))
        self.assertTrue((self.state_dir / "reports").is_dir(), "reports/ は check が作る")

    def test_an_older_current_is_downgraded_without_a_report_path(self):
        self.write("cc-catch-up-unattended.json", {"schema_version": 1, "lastReportedVersion": "2.1.350"})
        r = self.check("--current", "2.1.349")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.kv(r.stdout), {"current": "2.1.349", "baseline": "2.1.350",
                                             "baseline_source": "unattended", "status": "downgraded"})
        # 大小は数で比べる（文字列なら 2.1.10 は 2.1.9 より小さい）
        self.write("cc-catch-up-unattended.json", {"schema_version": 1, "lastReportedVersion": "2.1.9"})
        self.assertEqual(self.kv(self.check("--current", "2.1.10").stdout)["status"], "changed")
        # 同じかどうかも数で比べる
        self.write("cc-catch-up-unattended.json", {"schema_version": 1, "lastReportedVersion": "2.1.0348"})
        self.assertEqual(self.kv(self.check("--current", "2.1.348").stdout)["status"], "unchanged")

    def test_without_the_unattended_record_the_catch_up_state_is_the_baseline(self):
        self.write("cc-catch-up-state.json", _valid_state())
        kv = self.kv(self.check("--current", "2.1.100").stdout)
        self.assertEqual((kv["baseline"], kv["baseline_source"], kv["status"]), ("2.1.100", "catch-up", "unchanged"))

    def test_the_newer_of_the_two_records_is_the_baseline(self):
        self.write("cc-catch-up-state.json", _valid_state())
        self.write("cc-catch-up-unattended.json", {"schema_version": 1, "lastReportedVersion": "2.1.348"})
        kv = self.kv(self.check("--current", "2.1.348").stdout)
        self.assertEqual((kv["baseline_source"], kv["status"]), ("unattended", "unchanged"))
        # 手動の catch-up が無人の記録より先へ進んだら、当て済みの範囲を無人でまた報告しない
        self.write("cc-catch-up-state.json", dict(_valid_state(), lastCatchUpVersion="2.1.350"))
        kv = self.kv(self.check("--current", "2.1.350").stdout)
        self.assertEqual((kv["baseline"], kv["baseline_source"], kv["status"]), ("2.1.350", "catch-up", "unchanged"))
        # 同じ版なら無人の記録を出所にする
        self.write("cc-catch-up-state.json", dict(_valid_state(), lastCatchUpVersion="2.1.348"))
        self.assertEqual(self.kv(self.check("--current", "2.1.348").stdout)["baseline_source"], "unattended")

    def test_no_record_at_all_is_the_first_run(self):
        r = self.check("--current", "2.1.348")
        self.assertEqual(r.returncode, 0, r.stderr)
        kv = self.kv(r.stdout)
        self.assertEqual((kv["baseline"], kv["baseline_source"], kv["status"]), ("", "none", "first"))
        self.assertTrue(kv["report_path"].endswith("-2.1.348.md"), "初回も基準の 1 行を書く先を出す")

    def test_a_broken_unattended_record_is_undecidable_and_does_not_fall_back(self):
        self.write("cc-catch-up-state.json", _valid_state())
        self.write("cc-catch-up-unattended.json", None, raw="{not json")
        r = self.check("--current", "2.1.100")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "", "判定できない回に status を出さない")
        self.write("cc-catch-up-unattended.json", {"schema_version": 1, "lastReportedVersion": "latest"})
        self.assertEqual(self.check("--current", "2.1.100").returncode, 2)

    def test_an_unattended_record_of_another_schema_is_undecidable(self):
        self.write("cc-catch-up-unattended.json", {"schema_version": 2, "lastReportedVersion": "2.1.348"})
        self.assertEqual(self.check("--current", "2.1.348").returncode, 2)
        self.write("cc-catch-up-unattended.json", {"lastReportedVersion": "2.1.348"})
        self.assertEqual(self.check("--current", "2.1.348").returncode, 2)

    def test_a_broken_catch_up_state_without_the_unattended_record_is_undecidable(self):
        self.write("cc-catch-up-state.json", ["2.1.100"])
        self.assertEqual(self.check("--current", "2.1.100").returncode, 2)

    def test_a_malformed_current_is_undecidable(self):
        self.assertEqual(self.check("--current", "2.1").returncode, 2)

    def test_the_version_is_read_from_claude(self):
        self.stub_claude("2.1.351 (Claude Code)")
        kv = self.kv(self.check().stdout)
        self.assertEqual(kv["current"], "2.1.351")

    def test_without_claude_on_path_it_is_undecidable(self):
        # 引ける側を作る: python だけを置いた bin に絞る（「無いはず」に頼らない / testing-pitfalls ①）
        only = self.root / "only-python"
        only.mkdir()
        (only / "python3").symlink_to(sys.executable)
        r = self.run_watch("check", "--state-dir", str(self.state_dir), env=self.env(PATH=str(only)))
        self.assertEqual(r.returncode, 2)
        self.assertIn("claude --version", r.stderr)
        self.stub_claude("not a version")
        self.assertEqual(self.check().returncode, 2, "版を読めない出力も判定できない")

    def test_without_state_dir_it_uses_claude_project_dir(self):
        proj = self.root / "proj"
        d = proj / ".claude" / "harness-keeper"
        d.mkdir(parents=True)
        (d / "cc-catch-up-unattended.json").write_text(
            json.dumps({"schema_version": 1, "lastReportedVersion": "2.1.348"}), encoding="utf-8")
        r = self.run_watch("check", "--current", "2.1.348", env=self.env(CLAUDE_PROJECT_DIR=str(proj)))
        self.assertEqual(self.kv(r.stdout)["baseline_source"], "unattended")


class CcVersionWatchRecordTest(_WatchBase):
    def test_it_writes_the_record_and_the_next_check_is_unchanged(self):
        report = self.state_dir / "reports" / "r.md"
        report.parent.mkdir()
        report.write_text("# report\n", encoding="utf-8")
        r = self.run_watch("record", "--state-dir", str(self.state_dir), "--version", "2.1.349",
                           "--report", str(report))
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads((self.state_dir / "cc-catch-up-unattended.json").read_text(encoding="utf-8"))
        self.assertRegex(data.pop("lastReportedAt"), r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual(data, {"schema_version": 1, "lastReportedVersion": "2.1.349",
                                "lastReportPath": os.path.join("reports", "r.md")})
        self.assertEqual(self.kv(self.check("--current", "2.1.349").stdout)["status"], "unchanged")

    def test_a_japanese_report_name_stays_readable_in_the_record(self):
        report = self.state_dir / "調査.md"
        report.write_text("x", encoding="utf-8")
        r = self.run_watch("record", "--state-dir", str(self.state_dir), "--version", "2.1.349",
                           "--report", str(report))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("調査.md", (self.state_dir / "cc-catch-up-unattended.json").read_text(encoding="utf-8"))

    def test_the_catch_up_state_is_left_byte_for_byte(self):
        state = self.write("cc-catch-up-state.json", _valid_state())
        before = state.read_bytes()
        report = self.root / "r.md"
        report.write_text("x", encoding="utf-8")
        r = self.run_watch("record", "--state-dir", str(self.state_dir), "--version", "2.1.349",
                           "--report", str(report))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(state.read_bytes(), before, "本体の state file（lastCatchUpVersion）は進めない")
        self.assertTrue((self.state_dir / "cc-catch-up-unattended.json").is_file())

    def test_a_missing_report_or_a_malformed_version_writes_nothing(self):
        report = self.root / "r.md"
        r = self.run_watch("record", "--state-dir", str(self.state_dir), "--version", "2.1.349",
                           "--report", str(report))
        self.assertEqual(r.returncode, 2)
        report.write_text("x", encoding="utf-8")
        r = self.run_watch("record", "--state-dir", str(self.state_dir), "--version", "v2",
                           "--report", str(report))
        self.assertEqual(r.returncode, 2)
        self.assertEqual(list(self.state_dir.iterdir()), [])

    def test_an_older_version_does_not_rewind_the_record(self):
        report = self.root / "r.md"
        report.write_text("x", encoding="utf-8")
        args = ("record", "--state-dir", str(self.state_dir), "--report", str(report), "--version")
        self.assertEqual(self.run_watch(*args, "2.1.350").returncode, 0)
        before = (self.state_dir / "cc-catch-up-unattended.json").read_bytes()
        self.assertEqual(self.run_watch(*args, "2.1.340").returncode, 2)
        self.assertEqual((self.state_dir / "cc-catch-up-unattended.json").read_bytes(), before)
        self.assertEqual(self.run_watch(*args, "2.1.350").returncode, 0, "同じ版の書き直しは通す")

    def test_a_failed_write_leaves_no_temp_file(self):
        # 置き換え先を dir にして os.replace を落とす
        (self.state_dir / "cc-catch-up-unattended.json").mkdir()
        report = self.root / "r.md"
        report.write_text("x", encoding="utf-8")
        r = self.run_watch("record", "--state-dir", str(self.state_dir), "--version", "2.1.349",
                           "--report", str(report))
        self.assertEqual(r.returncode, 2)
        self.assertEqual(sorted(p.name for p in self.state_dir.iterdir()), ["cc-catch-up-unattended.json"])


class BuiltinCallersTest(_WatchBase):
    def callers(self) -> tuple[int, list[str]]:
        r = self.run_watch("builtin-callers", "--repo", str(self.root / "repo"))
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        self.assertTrue(lines and lines[-1].startswith("callers="), r.stdout)
        return int(lines[-1].split("=", 1)[1]), [x.split("=", 1)[1] for x in lines if x.startswith("caller=")]

    def put(self, rel: str, text: str) -> None:
        p = self.root / "repo" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def test_a_skill_that_passes_a_builtin_flag_is_a_caller(self):
        self.put("p/skills/s/SKILL.md", "/code-review high --max-findings all\n")
        self.assertEqual(self.callers(), (1, [os.path.join("p", "skills", "s", "SKILL.md")]))

    def test_without_the_flag_there_is_no_caller(self):
        self.put("p/skills/s/SKILL.md", "/code-review high\n")
        self.assertEqual(self.callers(), (0, []))

    def test_an_unreadable_file_is_not_counted_with_the_text_of_the_previous_one(self):
        self.put("a/skills/s/SKILL.md", "/code-review high --max-findings all\n")
        self.put("b/skills/s/SKILL.md", "")
        path = self.root / "repo" / "b" / "skills" / "s" / "SKILL.md"
        path.unlink()
        path.symlink_to(self.root / "missing.md")
        self.assertEqual(self.callers(), (1, [os.path.join("a", "skills", "s", "SKILL.md")]))

    def test_changelog_and_readme_are_not_callers(self):
        self.put("p/CHANGELOG.md", "--max-findings all\n")
        self.put("p/README.md", "--include-nits\n")
        self.assertEqual(self.callers(), (0, []))
        self.put("p/references/r.md", "--include-nits\n")
        self.assertEqual(self.callers()[0], 1)

    def test_harness_keeper_itself_is_not_a_caller(self):
        self.put("hk/.claude-plugin/plugin.json", json.dumps({"name": "harness-keeper"}))
        self.put("hk/skills/cc-catch-up/references/checks.md", "--max-findings\n")
        self.assertEqual(self.callers(), (0, []))
        self.put("hk/.claude-plugin/plugin.json", json.dumps({"name": "other"}))
        self.assertEqual(self.callers()[0], 1)

    def test_a_script_that_builds_the_args_is_a_caller_but_tests_are_not(self):
        self.put("p/scripts/target.sh", 'ARGS="--max-findings all"\n')
        self.put("p/scripts/tests/test_target.py", '"--max-findings"\n')
        self.put("p/lib/other.py", '"--max-findings"\n')
        self.assertEqual(self.callers(), (1, [os.path.join("p", "scripts", "target.sh")]))

    def test_a_failing_ls_files_in_a_git_repo_is_undecidable(self):
        self.put("p/skills/s/SKILL.md", "--max-findings all\n")
        (self.root / "repo" / ".git").write_text("gitdir: /nonexistent\n", encoding="utf-8")
        r = self.run_watch("builtin-callers", "--repo", str(self.root / "repo"))
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("callers=", r.stdout)

    def test_design_notes_are_not_callers(self):
        self.put("p/references/design-notes/why.md", "--max-findings の経緯\n")
        self.assertEqual(self.callers(), (0, []))

    def test_in_a_git_repo_untracked_files_count_and_ignored_ones_do_not(self):
        repo = self.root / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True, env=self.env())
        self.put(".gitignore", "ignored/\n")
        self.put("p/skills/new/SKILL.md", "--max-findings all\n")
        self.put("ignored/skills/x/SKILL.md", "--max-findings all\n")
        self.assertEqual(self.callers(), (1, [os.path.join("p", "skills", "new", "SKILL.md")]))

    def test_a_non_dir_repo_is_undecidable(self):
        r = self.run_watch("builtin-callers", "--repo", str(self.root / "missing"))
        self.assertEqual(r.returncode, 2)


class _RepoBase(_WatchBase):
    def put(self, rel: str, text: str) -> None:
        p = self.root / "repo" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def plugin(self, name: str, body: str, rel: str = "skills/s/SKILL.md") -> None:
        self.put("%s/.claude-plugin/plugin.json" % name, json.dumps({"name": name}))
        self.put("%s/%s" % (name, rel), body)


class FeatureRefsTest(_RepoBase):
    """CHANGELOG の項目 × 各プラグインが名前で頼る機能（GitHub issue #740）."""

    CHANGELOG = (
        "# Changelog\n\n## 2.1.12\n\n- Fixed long ListAgents results hiding sessions\n- Fixed GitHub login\n"
        "\n## 2.1.10\n\n- Added `effort` to the Agent tool\n- Fixed `claude plugin prune` crash\n"
        "\n## 2.1.9\n\n- Added `ListAgents`, `Agent`, `SessionStart` and `ToolSearch`\n"
        "- `CLAUDE_PLUGIN_ROOT` and `CLAUDE_CONFIG_DIR` are now read\n- Added `claude plugin list --json`\n")

    def setUp(self) -> None:
        super().setUp()
        (self.root / "repo").mkdir()

    def refs(self, after: str = "2.1.9", to: str = "2.1.12", changelog: str | None = None) -> dict:
        r = self.run_refs(after, to, changelog)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def run_refs(self, after: str, to: str, changelog: str | None = None) -> subprocess.CompletedProcess[str]:
        f = self.root / "CHANGELOG-cc.md"
        f.write_text(self.CHANGELOG if changelog is None else changelog, encoding="utf-8")
        return self.run_watch("feature-refs", "--repo", str(self.root / "repo"), "--changelog", str(f),
                              "--after", after, "--to", to)

    @staticmethod
    def rows(d: dict) -> list[tuple[str, list[str], list[str | None]]]:
        return [(i["version"], i["terms"], [p["plugin"] for p in i["plugins"]]) for i in d["items"]]

    def test_an_unreadable_file_does_not_borrow_the_text_of_the_previous_one(self):
        self.plugin("a", "`ListAgents` を引く\n")
        self.plugin("b", "")
        path = self.root / "repo" / "b" / "skills" / "s" / "SKILL.md"
        path.unlink()
        path.symlink_to(self.root / "missing.md")
        self.assertEqual(self.rows(self.refs()), [("2.1.12", ["ListAgents"], ["a"])])

    def test_an_item_about_a_tool_lists_the_plugins_that_name_it(self):
        self.plugin("hubby", "`ListAgents` を引く\n")
        self.plugin("other", "何も頼らない\n")
        d = self.refs()
        self.assertEqual(self.rows(d), [("2.1.12", ["ListAgents"], ["hubby"])])
        self.assertEqual(d["items"][0]["text"], "Fixed long ListAgents results hiding sessions")
        self.assertEqual(d["items"][0]["plugins"][0]["files"], [os.path.join("hubby", "skills", "s", "SKILL.md")])
        self.assertEqual((d["depends"], d["covered_to"]), (1, "2.1.12"))

    def test_a_file_outside_any_plugin_is_listed_before_the_plugins(self):
        self.put("skills/s/SKILL.md", "`ListAgents` を引く\n")
        self.plugin("a", "`ListAgents` を引く\n")
        self.assertEqual(self.rows(self.refs()), [("2.1.12", ["ListAgents"], [None, "a"])])

    def test_only_list_lines_under_a_version_are_items(self):
        self.plugin("p", "`ListAgents` を引く\n")
        log = ("- ListAgents before any version\n## 2.1.12\n\nListAgents in a paragraph\n- Fixed `ListAgents`\n"
               "## Notes\n- ListAgents outside a version\n")
        self.assertEqual([(i["version"], i["text"]) for i in self.refs(changelog=log)["items"]],
                         [("2.1.12", "Fixed `ListAgents`")])

    def test_a_repo_that_names_nothing_has_no_section(self):
        self.plugin("other", "GitHub に push する。SessionStart hook は ${CLAUDE_PLUGIN_ROOT} を使う\n")
        d = self.refs(after="2.1.8")
        self.assertEqual((d["depends"], d["items"], d["premises"]), (0, [], []))
        self.plugin("other", "SessionStart hook は CLAUDE_CONFIG_DIR を使う\n")
        self.assertEqual(self.refs(after="2.1.8")["depends"], 1)

    def test_a_bare_name_needs_to_be_written_as_code_in_the_changelog(self):
        self.plugin("p", "`GitHub` の PR を読む\n")
        self.assertEqual(self.refs()["depends"], 0)
        self.assertEqual(self.refs()["items"], [])
        self.assertEqual(self.rows(self.refs(changelog=self.CHANGELOG + "- Added `GitHub`\n")),
                         [("2.1.12", ["GitHub"], ["p"])])

    def test_names_are_matched_next_to_japanese_but_not_inside_longer_names(self):
        self.plugin("p", "ListAgentsX と MyListAgents\n")
        self.assertEqual(self.refs()["items"], [])
        self.plugin("p", "先にListAgentsを引く\n")
        self.assertEqual(len(self.refs()["items"]), 1)

    def test_a_one_word_tool_needs_the_word_tool(self):
        self.plugin("p", "Agent を起動する\n")
        self.assertEqual(self.refs()["items"], [])
        self.plugin("p", "the `Agent` tool\n")
        self.assertEqual(self.rows(self.refs()), [("2.1.10", ["Agent tool"], ["p"])])

    def test_a_name_the_changelog_never_writes_as_code_counts_when_a_plugin_declares_it(self):
        log = "## 2.1.12\n\n- Fixed the Skill tool and TodoWrite\n- The tool is faster\n"
        self.plugin("p", "The tool。Skill tool で呼び、TodoWrite に書く\n")
        self.assertEqual(self.refs(changelog=log)["items"], [])
        both = [("2.1.12", ["Skill tool", "TodoWrite"], ["p"])]
        self.plugin("p", "---\nallowed-tools:\n  - Skill\n  - TodoWrite\n---\nThe tool。Skill tool で呼ぶ\n")
        self.assertEqual(self.rows(self.refs(changelog=log)), both)
        for line in ("tools: Skill, TodoWrite", 'allowed-tools: ["Skill", "TodoWrite(a:*)"]', "tools:\n  - Skill(x:*)\n  - TodoWrite"):
            with self.subTest(line=line):
                self.plugin("p", "---\n%s\n---\nSkill tool で呼ぶ。TodoWrite\n" % line)
                self.assertEqual(self.rows(self.refs(changelog=log)), both)
        self.plugin("p", "`Skill` tool で呼ぶ\n\n- TodoWrite\n")
        self.assertEqual(self.rows(self.refs(changelog=log)), [("2.1.12", ["Skill tool"], ["p"])])
        self.plugin("p", '{"matcher": "Edit|TodoWrite"}', "hooks/hooks.json")
        self.assertEqual(self.rows(self.refs(changelog=log)), both)

    def test_every_tool_in_a_list_is_a_name(self):
        log = "## 2.1.12\n\n- Fixed `Glob`, WebFetch and `Bash` tools\n- Added `Glob`\n- Added `Bash`\n"
        for text in ("the Glob tool\n", "the Glob / Read tools\n", "`Glob`・`Read` ツール\n"):
            with self.subTest(text=text):
                self.plugin("p", text)
                self.assertEqual(self.rows(self.refs(changelog=log)), [("2.1.12", ["Glob tool"], ["p"])])

    def test_a_subcommand_passed_as_an_argument_list_is_a_name(self):
        for code in ('run(["claude", "plugin", "prune"])\n', "spawn('claude', ['plugin', 'prune'])\n"):
            with self.subTest(code=code):
                self.plugin("p", code, "scripts/a.py")
                self.assertEqual(self.rows(self.refs()), [("2.1.10", ["claude plugin prune"], ["p"])])

    def test_a_long_premise_is_cut_around_its_version(self):
        self.plugin("p", "あ" * 400 + "（CC 2.1.10 で実測）" + "い" * 400 + "\n")
        (p,) = self.refs()["premises"]
        self.assertIn("CC 2.1.10 で実測", p["text"])
        self.assertEqual((len(p["text"]), p["text"][0], p["text"][-1]), (302, "…", "…"))

    def test_an_env_var_with_digits_is_a_name(self):
        self.plugin("p", "CLAUDE_CODE_DISABLE_1M_CONTEXT\n")
        d = self.refs(changelog="## 2.1.12\n\n- Fixed CLAUDE_CODE_DISABLE_1M_CONTEXT\n")
        self.assertEqual(self.rows(d), [("2.1.12", ["CLAUDE_CODE_DISABLE_1M_CONTEXT"], ["p"])])

    def test_a_tsx_mod_is_read(self):
        self.plugin("p", "なし\n")
        mod = self.root / "repo" / "p" / "hooks" / "a.tsx"
        mod.parent.mkdir(parents=True)
        mod.write_text('if (t === "ListAgents") {}\n', encoding="utf-8")
        self.assertEqual(self.rows(self.refs()), [("2.1.12", ["ListAgents"], ["p"])])

    def test_a_bare_version_is_a_premise_only_when_the_changelog_has_it(self):
        self.plugin("p", "v2.1.10+: ベルを鳴らす\n\nv2.1.11+: このプラグインの版\n\nv2.1.9 で直した\n")
        self.assertEqual([p["version"] for p in self.refs()["premises"]], ["2.1.10"])

    def test_a_premise_folded_over_comment_lines_is_joined(self):
        self.plugin("p", "なし\n")
        f = self.root / "repo" / "p" / "scripts" / "a.sh"
        f.parent.mkdir(parents=True)
        f.write_text("#!/bin/bash\n# 別の文。memory の dir は\n# 同じになる（CC 2.1.10 の実測）\nx=1\n# 続きでない\n",
                     encoding="utf-8")
        (p,) = self.refs()["premises"]
        self.assertEqual(p["text"], "memory の dir は同じになる（CC 2.1.10 の実測）")
        self.assertEqual(p["places"], [{"plugin": "p", "at": os.path.join("p", "scripts", "a.sh") + ":3"}])

    def test_an_unused_subcommand_does_not_match_its_siblings(self):
        self.plugin("p", "claude plugin list\n")
        self.assertEqual(self.refs()["items"], [])
        self.plugin("p", "claude plugin prune\n")
        self.assertEqual(self.rows(self.refs()), [("2.1.10", ["claude plugin prune"], ["p"])])

    def test_the_range_excludes_after_and_includes_to(self):
        self.plugin("p", "ListAgents\n")
        self.assertEqual([r[0] for r in self.rows(self.refs(after="2.1.8", to="2.1.12"))], ["2.1.12", "2.1.9"])
        self.assertEqual([r[0] for r in self.rows(self.refs(after="2.1.9", to="2.1.12"))], ["2.1.12"])
        self.assertEqual(self.rows(self.refs(after="2.1.9", to="2.1.11")), [])

    def test_covered_to_is_the_newest_heading_until_to_can_no_longer_appear(self):
        self.assertEqual(self.refs(to="2.1.13")["covered_to"], "2.1.12")
        # 2.1.11 の見出しは無いが、より新しい 2.1.12 が載っている
        self.assertEqual(self.refs(to="2.1.11")["covered_to"], "2.1.11")
        self.assertEqual(self.refs(after="2.1.10", to="2.1.11")["covered_to"], "2.1.11")
        self.assertIsNone(self.refs(after="2.1.12", to="2.1.13")["covered_to"])

    def test_a_file_without_versions_or_a_backward_range_is_undecidable(self):
        for args in (("2.1.9", "2.1.12", "<html></html>"), ("2.1.12", "2.1.9"), ("x", "2.1.9")):
            with self.subTest(args=args):
                r = self.run_refs(*args)
                self.assertEqual((r.returncode, r.stdout), (2, ""))

    def test_the_same_version_on_both_ends_is_an_empty_range(self):
        self.plugin("p", "ListAgents\n")
        d = self.refs(after="2.1.12", to="2.1.12")
        self.assertEqual((d["items"], d["depends"]), ([], 1))

    def test_tests_design_notes_and_harness_keeper_are_not_dependents(self):
        self.plugin("p", "ListAgents\n", "scripts/tests/test_x.py")
        self.plugin("p", "ListAgents\n", "references/design-notes/why.md")
        self.plugin("p", "ListAgents\n", "CHANGELOG.md")
        self.plugin("harness-keeper", "ListAgents\n")
        self.assertEqual(self.refs()["depends"], 0)
        self.plugin("p", "ListAgents\n", "scripts/x.py")
        self.assertEqual(self.refs()["depends"], 1)

    def test_hook_matchers_and_mods_are_dependents(self):
        self.plugin("a", '{"matcher": "ListAgents"}', "hooks/hooks.json")
        self.plugin("b", 'if (tool === "ListAgents") {}', "hooks/band.ts")
        self.assertEqual(self.rows(self.refs()), [("2.1.12", ["ListAgents"], ["a", "b"])])

    def test_premises_older_than_to_are_listed_and_copies_are_merged(self):
        self.plugin("a", "# compaction でも走る（CC 2.1.10+ / GitHub issue #1）。\nx=1\n", "hooks/a.sh")
        self.plugin("b", "x=1\n# compaction でも走る（CC 2.1.10+ / GitHub issue #22）。\n", "hooks/b.sh")
        self.plugin("c", "前の文。Claude Code 2.1.12 で実測。後の文\n")
        self.plugin("d", "SDK 2.1.10 の話\n")
        premises = self.refs(to="2.1.12")["premises"]
        self.assertEqual([(p["version"], [(x["plugin"], x["at"]) for x in p["places"]]) for p in premises],
                         [("2.1.10", [("a", os.path.join("a", "hooks", "a.sh") + ":1"),
                                      ("b", os.path.join("b", "hooks", "b.sh") + ":2")])])
        self.assertEqual([(p["version"], p["text"]) for p in self.refs(to="2.1.13")["premises"]][1],
                         ("2.1.12", "Claude Code 2.1.12 で実測"))


class AppToolsTest(_RepoBase):
    """アプリのツールの比較. 見えないだけの回を「消えた」と知らせない（GitHub issue #740）."""

    A, B = "mcp__ccd_side__list_groups", "mcp__ccd_session__start"
    DEF = {"required": ["id"], "properties": ["id", "name"]}

    def setUp(self) -> None:
        super().setUp()
        self.plugin("hubby", "`%s` と `%s`。`mcp__ccd_side__*` と `mcp__other__x` は数えない\n" % (self.A, self.B))
        self.record = self.state_dir / "cc-catch-up-app-tools.json"

    def compare(self, day: int, observed: dict, *args: str, kind: str = "unattended"):
        f = self.root / "observed.json"
        f.write_text(json.dumps(observed), encoding="utf-8")
        return self.run_watch("app-tools", "compare", "--repo", str(self.root / "repo"), "--state-dir",
                              str(self.state_dir), "--kind", kind, "--observed", str(f),
                              "--today", "2026-01-%02d" % day, *args)

    def out(self, day: int, a: dict | None, b: dict | None, *args: str, kind: str = "unattended") -> dict:
        r = self.compare(day, {self.A: a, self.B: b}, *args, kind=kind)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_list_names_the_referenced_app_tools(self):
        r = self.run_watch("app-tools", "list", "--repo", str(self.root / "repo"))
        self.assertEqual(r.stdout.splitlines(), ["tool=%s" % self.B, "tool=%s" % self.A, "tools=2"])

    def test_a_repo_without_app_tools_writes_nothing(self):
        self.plugin("hubby", "なし\n")
        r = self.compare(1, {})
        self.assertEqual((r.returncode, json.loads(r.stdout)["status"]), (0, "no-refs"))
        self.assertFalse(self.record.exists())

    def test_a_tool_that_was_never_visible_is_only_listed_as_not_compared(self):
        for day in range(1, 7):
            o = self.out(day, self.DEF, None)
            self.assertEqual((o["status"], o["changes"], o["not_compared"]), ("same", [], [self.B]))

    def test_missing_is_reported_once_on_the_third_day(self):
        self.out(1, self.DEF, self.DEF)
        self.out(2, self.DEF, self.DEF)
        self.assertEqual(self.out(3, None, self.DEF)["status"], "same")
        self.assertEqual(self.out(4, None, self.DEF)["status"], "same")
        self.assertEqual(self.out(4, None, self.DEF)["status"], "same")
        o = self.out(5, None, self.DEF)
        self.assertEqual((o["status"], o["recorded"]), ("changed", False))
        self.assertEqual([(c["tool"], c["kind"], c["last_seen"], c["days"]) for c in o["changes"]],
                         [(self.A, "missing", "2026-01-02", 3)])
        # 知らせて記録するまでは、次の回も同じ変化を出す
        report = self.state_dir / "r.md"
        report.write_text("x", encoding="utf-8")
        self.assertTrue(self.out(6, None, self.DEF, "--record", "--report", str(report))["recorded"])
        self.assertEqual(self.out(7, None, self.DEF)["status"], "same")

    def test_seeing_the_tool_again_restarts_the_count(self):
        self.out(1, self.DEF, self.DEF)
        self.out(2, self.DEF, self.DEF)
        for day, a in ((3, None), (4, None), (5, self.DEF), (6, None), (7, None)):
            self.assertEqual(self.out(day, a, self.DEF)["status"], "same", day)
        self.assertEqual(self.out(8, None, self.DEF)["status"], "changed")

    def test_a_tool_seen_on_a_single_day_is_never_reported_missing(self):
        self.out(1, self.DEF, self.DEF)
        self.out(1, self.DEF, self.DEF)
        for day in range(2, 8):
            o = self.out(day, None, self.DEF)
            self.assertEqual((o["status"], o["not_compared"]), ("same", [self.A]), day)

    def kind_record(self, kind: str = "unattended") -> dict:
        (kinds,) = json.loads(self.record.read_text(encoding="utf-8"))["repos"].values()
        return kinds[kind]

    def test_runs_that_see_nothing_are_reported_once_and_never_as_missing(self):
        self.out(1, self.DEF, self.DEF)
        self.out(2, self.DEF, self.DEF)
        tools = self.kind_record()["tools"]
        for day in (3, 4, 4):
            o = self.out(day, None, None)
            self.assertEqual((o["status"], o["changes"], o["last_compared"]), ("none-visible", [], "2026-01-02"))
        report = self.state_dir / "r.md"
        report.write_text("x", encoding="utf-8")
        o = self.out(5, None, None, "--record", "--report", str(report))
        self.assertEqual((o["status"], o["recorded"]), ("changed", True))
        self.assertEqual([(c["tool"], c["kind"], c["last_seen"], c["days"], c["file_count"]) for c in o["changes"]],
                         [(None, "none-visible", "2026-01-02", 3, 1)])
        self.assertEqual(self.out(6, None, None)["status"], "none-visible")
        self.assertEqual(self.kind_record()["tools"], tools)
        # 1 つでも見えたら数え直す
        self.assertEqual(self.out(7, self.DEF, self.DEF)["status"], "same")
        self.assertEqual([self.out(d, None, None)["status"] for d in (8, 9, 10)],
                         ["none-visible", "none-visible", "changed"])

    def test_seeing_nothing_from_the_start_writes_nothing(self):
        for day in range(1, 6):
            self.assertEqual(self.out(day, None, None)["status"], "none-visible")
        self.assertFalse(self.record.exists())

    def test_another_repo_keeps_its_own_record(self):
        self.out(1, self.DEF, self.DEF)
        other = self.root / "other" / "p" / "skills" / "s"
        other.mkdir(parents=True)
        (other / "SKILL.md").write_text("`%s`\n" % self.A, encoding="utf-8")
        f = self.root / "o.json"
        f.write_text(json.dumps({self.A: self.DEF}), encoding="utf-8")
        r = self.run_watch("app-tools", "compare", "--repo", str(self.root / "other"), "--state-dir",
                           str(self.state_dir), "--kind", "unattended", "--observed", str(f), "--today", "2026-01-02")
        self.assertIsNone(json.loads(r.stdout)["last_compared"], r.stderr)
        o = self.out(3, self.DEF, {"required": ["id", "name"], "properties": ["id", "name"]})
        self.assertEqual([(c["tool"], c["required_added"]) for c in o["changes"]], [(self.B, ["name"])])

    def test_required_and_removed_arguments_are_changes_but_a_new_optional_one_is_not(self):
        self.out(1, self.DEF, self.DEF)
        self.assertEqual(self.out(2, {"required": ["id"], "properties": ["id", "name", "color"]}, self.DEF)["status"],
                         "same")
        o = self.out(3, {"required": ["color"], "properties": ["id", "color"]}, self.DEF)
        self.assertEqual(o["status"], "changed")
        c = o["changes"][0]
        self.assertEqual((c["tool"], c["kind"], c["required_added"], c["required_removed"], c["properties_removed"]),
                         (self.A, "params", ["color"], ["id"], ["name"]))
        self.assertEqual((c["files"], c["file_count"]), ([os.path.join("hubby", "skills", "s", "SKILL.md")], 1))
        self.assertTrue(o["report_path"].endswith("2026-01-03-app-tools.md"))

    def test_unattended_changes_are_recorded_only_with_a_written_report(self):
        self.out(1, self.DEF, self.DEF)
        new = {"required": ["id", "name"], "properties": ["id", "name"]}
        before = self.record.read_bytes()
        for args in (("--record",), ("--record", "--report", str(self.root / "missing.md"))):
            r = self.compare(2, {self.A: new, self.B: self.DEF}, *args)
            self.assertEqual((r.returncode, r.stdout), (2, ""))
        self.assertEqual(self.record.read_bytes(), before)
        report = self.state_dir / "r.md"
        report.write_text("x", encoding="utf-8")
        self.assertEqual(self.out(2, new, self.DEF, "--record", "--report", str(report))["status"], "changed")
        self.assertEqual(self.out(3, new, self.DEF)["status"], "same")

    def test_the_two_kinds_of_run_keep_separate_records(self):
        self.out(1, self.DEF, self.DEF, kind="interactive")
        o = self.out(2, self.DEF, None)
        self.assertEqual((o["last_compared"], o["not_compared"]), (None, [self.B]))
        new = {"required": [], "properties": ["id"]}
        o = self.out(3, self.DEF, new, "--record", kind="interactive")
        self.assertEqual((o["status"], o["recorded"], o["last_compared"]), ("changed", True, "2026-01-01"))
        self.assertNotIn("report_path", o)
        self.assertEqual(self.out(4, self.DEF, None)["not_compared"], [self.B])

    def test_worktrees_share_a_record_but_directories_in_a_repo_do_not(self):
        def git(*args):
            subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                           check=True, capture_output=True)

        def last(path):
            r = self.run_watch("app-tools", "compare", "--repo", str(path), "--state-dir", str(self.state_dir),
                               "--kind", "unattended", "--observed", str(f), "--today", "2026-01-02")
            self.assertEqual(r.returncode, 0, r.stderr)
            return json.loads(r.stdout)["last_compared"]

        repo = self.root / "repo"
        git("init", "-q")
        for d in ("a", "b"):
            p = repo / d / "p" / "skills" / "s"
            p.mkdir(parents=True)
            (p / "SKILL.md").write_text("`%s`\n" % self.A, encoding="utf-8")
        git("add", "-A")
        git("commit", "-qm", "x")
        git("worktree", "add", "-q", str(self.root / "wt"))
        f = self.root / "o.json"
        f.write_text(json.dumps({self.A: self.DEF, self.B: self.DEF}), encoding="utf-8")
        self.assertIsNone(last(repo / "a"))
        self.assertIsNone(last(repo / "b"))
        self.assertIsNone(last(repo))
        self.assertEqual(last(repo / "a"), "2026-01-02")
        self.assertEqual(last(self.root / "wt"), "2026-01-02")

    def test_a_tool_no_longer_referenced_is_dropped_from_the_record(self):
        self.out(1, self.DEF, self.DEF)
        self.plugin("hubby", "`%s`\n" % self.A)
        self.out(2, self.DEF, None)
        self.assertEqual(list(self.kind_record()["tools"]), [self.A])

    def test_incomplete_or_malformed_observations_are_undecidable(self):
        for bad in ({self.A: self.DEF}, [], {self.A: self.DEF, self.B: {"required": []}},
                    {self.A: self.DEF, self.B: {"required": [1], "properties": []}}):
            with self.subTest(bad=bad):
                r = self.compare(1, bad)
                self.assertEqual((r.returncode, r.stdout), (2, ""))
        self.assertFalse(self.record.exists())

    def test_a_broken_record_is_undecidable_and_kept(self):
        for raw in ("{", '{"schema_version": 2, "repos": {}}', '{"schema_version": 1, "repos": {"r": {"unattended": {}}}}',
                    '{"schema_version": 1, "repos": {"r": {"unattended": {"last_compared": "2026-01-01", "blind_days": 0,'
                    ' "last_blind": null, "blind_notified": false, "tools": {"t": {"required": [["id"]], "properties": [],'
                    ' "seen_days": 1, "misses": 0, "notified": false, "last_seen": "2026-01-01", "last_miss": null}}}}}}'):
            with self.subTest(raw=raw):
                self.record.write_text(raw, encoding="utf-8")
                self.assertEqual(self.compare(1, {self.A: self.DEF, self.B: self.DEF}).returncode, 2)
                self.assertEqual(self.record.read_text(encoding="utf-8"), raw)


class CcVersionWatchContractTest(_WatchBase):
    """呼び出し元（SKILL.md の手順）が exit code と stderr で分岐するための約束."""

    def test_a_second_check_works_when_the_reports_dir_is_already_there(self):
        self.write("cc-catch-up-unattended.json", {"schema_version": 1, "lastReportedVersion": "2.1.348"})
        for n in (1, 2):
            with self.subTest(run=n):
                r = self.check("--current", "2.1.349")
                self.assertEqual((r.returncode, self.kv(r.stdout).get("status")), (0, "changed"), r.stderr)

    def test_the_reason_ls_files_failed_is_told(self):
        repo = self.root / "repo"
        repo.mkdir()
        (repo / ".git").write_text("gitdir: /nonexistent\n", encoding="utf-8")
        r = self.run_watch("builtin-callers", "--repo", str(repo))
        self.assertEqual(r.returncode, 2)
        # 続きの文面は git の版で違うので、git の stderr が載ることだけを見る
        self.assertIn("失敗した: fatal: ", r.stderr)
        # git を引けない PATH では git の stderr が無いので、スクリプトが理由を補う
        r = self.run_watch("builtin-callers", "--repo", str(repo), env=self.env(PATH=str(self.bin)))
        self.assertEqual(r.returncode, 2)
        self.assertIn("git が無い", r.stderr)

    def test_a_call_without_a_needed_argument_is_a_usage_error(self):
        report = self.state_dir / "r.md"
        report.write_text("x", encoding="utf-8")
        record = ("record", "--state-dir", str(self.state_dir))
        for args, missing in (((), "cmd"), ((*record, "--report", str(report)), "--version"),
                              ((*record, "--version", "2.1.349"), "--report")):
            with self.subTest(missing=missing):
                r = self.run_watch(*args)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn("required: " + missing, r.stderr)
                self.assertNotIn("Traceback", r.stderr)
        self.assertFalse((self.state_dir / "cc-catch-up-unattended.json").exists())

    def test_help_succeeds_and_an_unknown_option_does_not(self):
        self.assertEqual(self.run_watch("--help").returncode, 0)
        self.assertEqual(self.run_watch("check", "--no-such-option").returncode, 2)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""dev-workflow の `attach-check.sh`（pr-creator Step 4.5 / 4.6 が `gh pr create --attach` で添付できるか）の CLI テスト.

**何を守るか**: guardrail-protect の public-leak-guard は、private と確定しない宛先への `--attach` を止め、
`gh pr create` ごと失敗させる（GitHub issue #573）。guardrail-protect が有効なときは、PUBLIC だけでなく
INTERNAL と visibility が取れない回も**外す側**に倒すこと、無効なときと PRIVATE のときは外さないことを対にする。
gh の `--attach` 非対応・権限不足が guard の判定より先に効くこと（理由の取り違え）も見る。

gh は PATH の stub で、guardrail-protect が有効かは HOME と CLAUDE_PROJECT_DIR の settings で決める
（環境の不在に頼らない）。pr-creator の手順がこのスクリプトを呼んでいることも見る（古いインラインの判定に戻さない）。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from git_env import scrub
from skill_flow import flow_text

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "dev-workflow" / "scripts" / "attach-check.sh"
PR_CREATOR = REPO / "dev-workflow" / "skills" / "pr-creator" / "SKILL.md"
KEYS = {"ATTACH_OK", "ATTACH_REASON", "VISIBILITY"}

# 呼ばれた引数を記録し、STUB_* の値で応答を変える gh
GH_STUB = """#!/bin/sh
echo "$*" >> "$STUB_LOG"
case "$1 $2" in
  "pr create")
    echo "Usage: gh pr create [flags]"
    if [ "$STUB_ATTACH" = 1 ]; then echo "  -a, --attach file   Attach a file"; fi
    # --attach の後にも長く出す（grep -q が先に抜けても判定が崩れないこと）
    i=0; while [ $i -lt 5000 ]; do echo "  --flag-$i"; i=$((i + 1)); done
    exit 0 ;;
  "repo view")
    if [ "$STUB_REPO_FAIL" = 1 ]; then echo "no repo" >&2; exit 1; fi
    echo "$STUB_PERM $STUB_VIS"
    exit 0 ;;
esac
exit 1
"""


def parse(stdout: str) -> dict[str, str]:
    return dict(line.split("=", 1) for line in stdout.splitlines() if "=" in line)


def section(text: str, start: str, end: str) -> str:
    i = text.index(start)
    return text[i:text.index(end, i + len(start))]


class AttachCheckTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        gh = self.bin / "gh"
        gh.write_text(GH_STUB, encoding="utf-8")
        gh.chmod(0o755)
        self.home = self.root / "home"
        (self.home / ".claude").mkdir(parents=True)
        self.project = self.root / "project"
        (self.project / ".claude").mkdir(parents=True)
        self.log = self.root / "gh.log"

    def guard(self, enabled: bool | None) -> None:
        f = self.home / ".claude" / "settings.json"
        if enabled is None:
            f.write_text("{}", encoding="utf-8")
        else:
            f.write_text('{"enabledPlugins": {"guardrail-protect@m": %s}}' % ("true" if enabled else "false"),
                         encoding="utf-8")

    def run_check(self, *, attach: bool = True, perm: str = "WRITE", vis: str = "PUBLIC",
                  repo_fail: bool = False) -> dict[str, str]:
        env = scrub(
            PATH=f"{self.bin}{os.pathsep}/usr/bin{os.pathsep}/bin",
            HOME=str(self.home),
            CLAUDE_PROJECT_DIR=str(self.project),
            STUB_LOG=str(self.log),
            STUB_ATTACH="1" if attach else "0",
            STUB_PERM=perm,
            STUB_VIS=vis,
            STUB_REPO_FAIL="1" if repo_fail else "0",
        )
        r = subprocess.run(["bash", str(SCRIPT)], cwd=str(self.project), capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = parse(r.stdout)
        self.assertEqual(set(out), KEYS)
        return out

    def verdict(self, out: dict[str, str]) -> tuple[str, str, str]:
        return out["ATTACH_OK"], out["ATTACH_REASON"], out["VISIBILITY"]

    # --- guardrail-protect が有効: private と確定しない宛先は外す ---

    def test_guard_on_public_drops_attach(self):
        self.guard(True)
        self.assertEqual(self.verdict(self.run_check(vis="PUBLIC")), ("0", "public-leak-guard", "PUBLIC"))

    def test_guard_on_internal_drops_attach(self):
        """guard の既定で素通しするのは private だけ。internal も止まる."""
        self.guard(True)
        self.assertEqual(self.verdict(self.run_check(vis="INTERNAL")), ("0", "public-leak-guard", "INTERNAL"))

    def test_guard_on_unknown_visibility_drops_attach(self):
        """visibility が取れない（想定外の値）宛先を guard は公開先として扱う."""
        self.guard(True)
        self.assertEqual(self.verdict(self.run_check(vis="")), ("0", "public-leak-guard", "unknown"))

    def test_guard_on_private_keeps_attach(self):
        self.guard(True)
        self.assertEqual(self.verdict(self.run_check(vis="PRIVATE")), ("1", "", "PRIVATE"))

    # --- guardrail-protect が無い・無効: visibility では外さない ---

    def test_guard_absent_public_keeps_attach(self):
        self.guard(None)
        self.assertEqual(self.verdict(self.run_check(vis="PUBLIC")), ("1", "", "PUBLIC"))

    def test_guard_disabled_public_keeps_attach(self):
        self.guard(False)
        self.assertEqual(self.verdict(self.run_check(vis="PUBLIC")), ("1", "", "PUBLIC"))

    def test_guard_enabled_in_project_settings_counts(self):
        self.guard(None)
        (self.project / ".claude" / "settings.json").write_text(
            '{"enabledPlugins": {"guardrail-protect@m": true}}', encoding="utf-8")
        self.assertEqual(self.verdict(self.run_check(vis="PUBLIC")), ("0", "public-leak-guard", "PUBLIC"))

    # --- 先に効く理由 ---

    def test_no_attach_flag_wins_and_skips_repo_query(self):
        self.guard(True)
        self.assertEqual(self.verdict(self.run_check(attach=False)), ("0", "gh-no-attach", "unknown"))
        self.assertNotIn("repo view", self.log.read_text(encoding="utf-8"))

    def test_permission_wins_over_guard(self):
        self.guard(True)
        for perm in ("READ", "TRIAGE", ""):
            with self.subTest(perm=perm):
                self.assertEqual(self.verdict(self.run_check(perm=perm, vis="PUBLIC")),
                                 ("0", "no-permission", "PUBLIC"))

    def test_write_maintain_admin_are_enough(self):
        self.guard(None)
        for perm in ("WRITE", "MAINTAIN", "ADMIN"):
            with self.subTest(perm=perm):
                self.assertEqual(self.run_check(perm=perm)["ATTACH_OK"], "1")

    def test_repo_view_failure_is_no_permission(self):
        self.guard(None)
        self.assertEqual(self.verdict(self.run_check(repo_fail=True)), ("0", "no-permission", "unknown"))

    # --- pr-creator の手順がこのスクリプトを使う ---

    def test_steps_call_the_script(self):
        text = flow_text(PR_CREATOR)
        self.assertIn('scripts/attach-check.sh"', text)
        self.assertNotIn("viewerPermission", text)       # 古いインラインの判定をどの Step にも戻さない
        for reason in ("gh-no-attach", "no-permission", "public-leak-guard"):
            self.assertIn(f"`{reason}`", text)
        s46 = section(text, "### 4.6", "### 4.7")
        self.assertIn("attach-check.sh", s46)
        self.assertIn("ATTACH_REASON", section(text, "### 5.", "**ここで終わり**"))


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""ui-verify のブラウザ基盤の文言の契約テスト（GitHub issue #684 / ADR-20261211182534）.

**何を守るか**: verify の基盤は chrome-devtools で、Claude Browser（デスクトップアプリのブラウザ pane）は使わない。
allowed-tools に Claude Browser のツールが戻ると、手順が外したはずの基盤をモデルが使える。記録の `browser` 欄
（verify.md の (e)）と呼び出し元への `UI_VERIFY_BROWSER=`（(f)）は同じ値の集合を持ち、一時プロファイル
（`--isolated`）の回を `chrome-devtools(isolated)` で区別する。値の集合がずれると、帯や pr-creator が
読む記録と呼び出し元が受け取る値とで基盤の名前が食い違う。userConfig の値は command の本文から
chrome-profile-lock.sh に渡す（渡さないと userConfig だけの autoConnect を isolated と記録する）。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from skill_flow import flow_text

REPO = Path(__file__).resolve().parents[3]
UI_VERIFY = REPO / "dev-workflow" / "skills" / "ui-verify" / "SKILL.md"
COMMAND = REPO / "dev-workflow" / "commands" / "ui-verify.md"


def allowed_tools(path: Path) -> list[str]:
    head = path.read_text(encoding="utf-8").split("---", 2)[1]
    block = head[head.index("allowed-tools:"):]
    return re.findall(r"^\s+-\s+(\S+)", block, flags=re.M)


def values(text: str, prefix: str) -> set[str]:
    found = [l.strip() for l in text.splitlines() if l.strip().startswith(prefix)]
    if len(found) != 1:
        raise AssertionError(f"{prefix!r} で始まる行が 1 行でない: {len(found)} 行")
    return {v.strip() for v in found[0][len(prefix):].split("|")}


class BrowserBaseTest(unittest.TestCase):
    def setUp(self) -> None:
        self.text = flow_text(UI_VERIFY)  # verify.md を差し込んで読む（#447）

    def test_claude_browser_is_not_allowed(self):
        for path in (UI_VERIFY, COMMAND):
            with self.subTest(path=path.name):
                tools = allowed_tools(path)
                self.assertIn("mcp__plugin_dev-workflow_chrome-devtools__navigate_page", tools)  # 抜き出しの対照
                self.assertEqual([t for t in tools if t.startswith("mcp__Claude_Browser__")], [])

    def test_record_and_caller_share_the_browser_values(self):
        record = values(self.text, "browser:")
        caller = values(self.text, "UI_VERIFY_BROWSER=") - {"none", "unselected"}
        self.assertEqual(record, caller)
        self.assertIn("chrome-devtools(isolated)", record)
        self.assertNotIn("browser-pane", record)

    def test_command_passes_user_config_to_lock_status(self):
        # userConfig の値は MCP プロセスにだけ渡る。command の本文で置き換わった値を status に渡さないと、
        # userConfig だけで autoConnect にした回が chrome-devtools(isolated) と記録され、実 Chrome 向けの歯止めが外れる
        command = COMMAND.read_text(encoding="utf-8")
        self.assertIn("${user_config.browser_connect}", command)
        self.assertIn("DEV_WORKFLOW_BROWSER_CONNECT=", command)
        calls = [l for l in UI_VERIFY.read_text(encoding="utf-8").splitlines()
                 if "chrome-profile-lock.sh\" status" in l or "chrome-profile-lock.sh\" stop" in l]
        self.assertEqual(len(calls), 2)  # 抜き出しの対照
        for line in calls:
            with self.subTest(line=line):
                self.assertTrue(line.startswith("DEV_WORKFLOW_BROWSER_CONNECT="))


if __name__ == "__main__":
    unittest.main()

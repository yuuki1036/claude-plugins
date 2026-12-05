#!/usr/bin/env python3
"""code-review の `scripts/receipt-report.sh`（`commit:receipt_checked` の集計 / GitHub issue #429）を CLI 境界越しに叩く.

4 区分の件数と率・`--since` の境界・sha の重複除去・壊れた行と別のイベントの無視・ログ不在・引数の誤りを見る。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from git_env import scrub
from hook_harness import ROOT, TempGitRepo

REPORT = ROOT / "code-review" / "scripts" / "receipt-report.sh"


def receipt(sha: str, checked: bool, matched: bool, would_fire: bool, ts: str = "2026-12-06T01:00:00Z") -> dict:
    return {"ts": ts, "plugin": "code-review:receipt-log", "event": "commit:receipt_checked",
            "payload": {"sha": sha, "checked": checked, "matched": matched, "would_fire": would_fire}}


MATCHED = (True, True, False)
CHANGED = (True, False, True)
NO_RECEIPT = (False, False, True)
UNVERIFIABLE = (False, False, False)


class ReceiptReportTest(unittest.TestCase):
    def setUp(self) -> None:
        self._repo = TempGitRepo()
        self.root = self._repo.__enter__()
        self.addCleanup(self._repo.__exit__, None, None, None)
        (self.root / ".claude").mkdir()
        self.log = self.root / ".claude" / "events.jsonl"

    def write(self, *rows: dict, raw: bytes = b"") -> None:
        with self.log.open("ab") as f:
            f.write(raw)
            for r in rows:
                f.write((json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n").encode())

    def run_report(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(REPORT), *args], cwd=self.root, capture_output=True,
                              text=True, env=scrub(), timeout=60)

    def as_json(self, *args: str) -> dict:
        res = self.run_report("--json", *args)
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def test_counts_each_kind_and_the_rate(self):
        self.write(receipt("a1", *MATCHED), receipt("a2", *MATCHED), receipt("b1", *CHANGED),
                   receipt("c1", *NO_RECEIPT), receipt("d1", *UNVERIFIABLE))
        got = self.as_json()
        self.assertEqual(got["n"], 5)
        self.assertEqual(got["counts"], {"matched": 2, "changed": 1, "no_receipt": 1, "unverifiable": 1,
                                         "other": 0})
        self.assertEqual((got["would_fire"], got["would_fire_rate"]), (2, 0.4))
        text = self.run_report().stdout
        self.assertIn("commit 5 件", text)
        self.assertIn("鳴るはずだった: 2 件（40.0%）", text)
        self.assertIn("| レビューの後に変わった | 1 | 20.0% |", text)
        self.assertNotIn("その他", text)

    def test_unknown_combination_is_counted_as_other(self):
        self.write(receipt("x1", True, True, True))
        got = self.as_json()
        self.assertEqual((got["counts"]["other"], got["would_fire"]), (1, 0))
        self.assertIn("その他", self.run_report().stdout)

    def test_since_includes_the_day_itself(self):
        self.write(receipt("old", *CHANGED, ts="2026-12-05T23:59:59Z"),
                   receipt("on", *MATCHED, ts="2026-12-06T00:00:00Z"),
                   receipt("new", *NO_RECEIPT, ts="2026-12-07T00:00:00Z"))
        got = self.as_json("--since", "2026-12-06")
        self.assertEqual((got["n"], got["counts"]["matched"], got["counts"]["changed"]), (2, 1, 0))
        self.assertEqual(self.as_json()["n"], 3)

    def test_same_sha_is_counted_once_across_logs(self):
        self.write(receipt("a1", *MATCHED))
        with tempfile.TemporaryDirectory() as d:
            other = Path(d) / "events.jsonl"
            other.write_text(json.dumps(receipt("a1", *MATCHED)) + "\n" + json.dumps(receipt("b1", *CHANGED)) + "\n")
            got = self.as_json("--logs", str(self.log), str(other))
        self.assertEqual((got["n"], got["would_fire"]), (2, 1))

    def test_broken_lines_and_other_events_are_ignored(self):
        self.write(receipt("a1", *MATCHED),
                   {"ts": "2026-12-06T00:00:00Z", "plugin": "x", "event": "commit:created", "payload": {"sha": "zz"}},
                   raw=b'{"event":"commit:receipt_checked" broken\n\xff\xfe\n')
        self.assertEqual(self.as_json()["n"], 1)

    def test_no_log_is_not_an_error(self):
        res = self.run_report()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("まだ無い", res.stdout)
        self.assertEqual(self.as_json(), {"n": 0, "reason": "no-events-log"})

    def test_empty_period_says_so(self):
        self.write(receipt("a1", *MATCHED, ts="2026-01-01T00:00:00Z"))
        res = self.run_report("--since", "2026-12-01")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("この期間の記録が無い", res.stdout)

    def test_bad_arguments_exit_2(self):
        for args in (("--since", "2026/12/06"), ("--since",), ("--logs",), ("--logs", "/no/such/file"),
                     ("--what",)):
            with self.subTest(args=args):
                self.assertEqual(self.run_report(*args).returncode, 2)

    def test_output_has_no_paths(self):
        self.write(receipt("a1", *MATCHED))
        out = self.run_report().stdout
        self.assertNotIn(str(self.root), out)
        self.assertNotIn("events.jsonl", out)


if __name__ == "__main__":
    unittest.main()

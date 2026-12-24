#!/usr/bin/env python3
"""pr-creator の Screenshots と説明図のゲート（Step 4.93 の 5・6 行目）の文言契約テスト（GitHub issue #692）.

6 行目の `N-A` に自由な理由を許すと、Step 4.6 のシグナルに当たった回でも聞かずに通る。測るもの:

- 6 行目の `N-A` が決まった 4 つだけで、「シグナルなし」が Step 4.6 のシグナルを全部、同じ名前と順で挙げている
- 5 行目の `N-A` が、Step 4.5 の撮影を飛ばす条件に合わせた 8 つだけ
- 決まった理由以外を認めないことと、聞いていない回を Step 4.6 へ戻すことが、Step 4.93 と SKILL.md の両方に書かれている

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from skill_flow import flow_text

PR_CREATOR = Path(__file__).resolve().parents[3] / "dev-workflow" / "skills" / "pr-creator" / "SKILL.md"

SIGNALS = ["流れ・順序", "範囲の境界", "層・モジュール"]


def section(start: str, end: str) -> str:
    """分けた Step の本文を戻した SKILL.md から、``start`` の見出しから ``end`` の見出しの手前までを返す."""
    text = flow_text(PR_CREATOR)
    i = text.index(start)
    return text[i:text.index(end, i)]


def gate() -> str:
    return section("### 4.93 ", "### 4.95 ")


def row(number: int, name: str) -> str:
    rows = [line for line in gate().splitlines() if line.startswith(f"| {number} |")]
    if len(rows) != 1 or name not in rows[0]:
        raise AssertionError(f"Step 4.93 の {number} 行目が {name} の 1 行でない: {rows}")
    return rows[0]


def diagram_row() -> str:
    return row(6, "説明図")


def na_reasons(line: str) -> list[str]:
    return [reason.split("（")[0] for reason in re.findall(r"`N-A: ([^`]*)`", line)]


class DiagramGateTest(unittest.TestCase):
    def test_na_reasons_are_the_fixed_four(self) -> None:
        self.assertEqual(na_reasons(diagram_row()),
                         ["ユーザーが不要と回答", "--no-diagrams", "ATTACH_OK=0", "シグナルなし"])

    def test_screenshot_na_reasons_are_the_fixed_eight(self) -> None:
        self.assertEqual(na_reasons(row(5, "Screenshots")),
                         ["FE 変更なし", ".ui-verify-enabled なし", "--no-screenshots", "gh 未認証", "PR タイプ",
                          "ユーザーがスキップを選択", "機密の画面", "ATTACH_OK=0"])
        # 理由の元になる Step 4.5 の条件（変わったら 5 行目も見直す）
        shots = section("### 4.5 ", "### 4.6 ")
        conditions = re.findall(r"(?m)^- (.+)$", shots[:shots.index("#### PR タイプ判定")])
        for keyword, condition in zip([".ui-verify-enabled", "UI 拡張子", "認証済み", "--no-screenshots", "ATTACH_OK=1"],
                                      conditions, strict=True):
            self.assertIn(keyword, condition)
        self.assertIn("- 5 の Screenshots は、上の 8 つ以外の理由で `N-A` にできない", gate())

    def test_no_signal_reason_lists_every_signal(self) -> None:
        reason = re.search(r"`N-A: シグナルなし（([^`]*)）`", diagram_row())
        self.assertIsNotNone(reason)
        self.assertEqual([part.split(":")[0].strip() for part in reason.group(1).split(" / ")], SIGNALS)

    def test_step_46_defines_the_same_signals(self) -> None:
        judge = section("#### 判定（作るかを提案するか）", "#### 作成")
        self.assertEqual(re.findall(r"(?m)^  - \*\*(.+?)\*\*:", judge), SIGNALS)

    def test_missing_images_reach_the_approval(self) -> None:
        self.assertIn("`未撮影` / `未作成` の行は、Step 4.95 の提示で", gate())
        self.assertIn("`未撮影` か `未作成` の行があるとき", section("### 4.95 ", "### 5. "))

    def test_unasked_signal_goes_back_to_step_46(self) -> None:
        rule = gate()[gate().index("- 6 の説明図は"):]
        self.assertIn("4 つ以外の理由で `N-A` にできない", rule)
        self.assertIn("Step 4.6 に戻って `AskUserQuestion` を出す", rule)
        text = flow_text(PR_CREATOR)
        rules = text[text.index("## 厳守ルール"):]
        self.assertIn("Screenshots と説明図の `N-A` は、Step 4.93 が挙げる理由に限る", rules)
        self.assertIn("答えを得ていなければ Step 4.6 に戻って聞く", rules)


if __name__ == "__main__":
    unittest.main()

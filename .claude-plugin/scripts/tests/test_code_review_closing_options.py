#!/usr/bin/env python3
"""締めフロー 3 の選択肢の表が AskUserQuestion の上限に収まることを確かめる（GitHub issue #682）.

本体の指摘と決定の品質の指摘（D 番号）の組み合わせで提示する選択肢が変わる。提示条件を足したときに、
どれかの状態で 2〜4 個を外れると質問そのものが出せない。

実行:
  python3 .claude-plugin/scripts/run-tests.py -p 'test_code_review_closing_options.py'
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
GUIDE = REPO / "code-review" / "references" / "closing-flow-guide.md"
TONE = REPO / "code-review" / "references" / "reply-tone-guide.md"


def expected_options(verdict: str, body_blocker: bool, residual: bool, design: str) -> list[str]:
    """提示条件から選択肢を組み立てる。design は none / refuted / live / blocker."""
    shown = ["不要"]
    if verdict.startswith("Approve") and design != "blocker":
        shown.append("承認コメント")
    if body_blocker or design == "blocker":
        shown.append("重要指摘のみ")
    if residual or design in ("live", "blocker"):
        shown.append("全件")
    if residual or design != "none":
        shown.append("個別選択")
    return shown


class ReviewerTemplateTest(unittest.TestCase):
    """初めて伝える指摘に、再返信の文例（対応を確認した文）を当てない（GitHub issue #895）."""

    def templates(self, heading: str) -> list[str]:
        text = TONE.read_text(encoding="utf-8")
        section = re.split(r"(?m)^#{2,4} ", text[text.index(f"#### {heading}"):])[1]
        return re.findall(r"(?ms)^```\n(.*?)^```", section)

    def test_the_first_comment_does_not_confirm_a_fix(self) -> None:
        (first,) = self.templates("2.6.1")
        self.assertTrue(first.startswith("**重大度: "), first)
        self.assertNotIn("確認しました", first)

    def test_the_follow_up_templates_are_kept(self) -> None:
        resolved, partial = self.templates("2.6.2")
        self.assertTrue(resolved.startswith("{確認した範囲} を確認しました。"), resolved)
        self.assertIn("{対応された範囲} の修正は確認しました。", partial)

    def test_the_pattern_table_sends_the_two_cases_apart(self) -> None:
        rows = [line for line in GUIDE.read_text(encoding="utf-8").splitlines() if "| レビュアー視点で、" in line]
        self.assertEqual(
            [("まだ伝えていない" in r, "著者の対応がまだ無い" in r, "D の指摘を含む" in r, re.findall(r"\b2\.6\.\d", r)) for r in rows],
            [(True, True, True, ["2.6.1"]), (False, False, True, ["2.6.2"])],
        )

    def test_our_own_findings_are_matched_before_the_author_rows(self) -> None:
        """著者の対応 commit がある PR でも、自分の指摘に著者の文面を当てない."""
        lines = GUIDE.read_text(encoding="utf-8").splitlines()
        table = lines[next(i for i, line in enumerate(lines) if line.startswith("  | 状況 | パターン |")) + 2:]
        voices = [line.split("|")[3].strip().strip("*") for line in table[:5]]
        self.assertEqual(voices, ["レビュアー"] * 3 + ["著者"] * 2)

    def test_our_own_unanswered_re_flag_goes_to_the_first_comment(self) -> None:
        """自分が伝えて著者が未対応の指摘にも re-flag が付く。先に当たる行で 2.5 に送らない."""
        row = next(line for line in GUIDE.read_text(encoding="utf-8").splitlines() if line.startswith("  | `[re-flag: @user]`"))
        self.assertIn("`@user` が自分で、著者の対応がまだ無いものは次の行", row)


class ClosingOptionsTest(unittest.TestCase):
    def setUp(self) -> None:
        text = GUIDE.read_text(encoding="utf-8")
        draft = text[text.index("## 3. 投稿コメントのドラフト生成"):]
        self.labels = re.findall(r'(?m)^  \d+\. label: "([^"]+)"', draft)
        self.conditions = dict(re.findall(r'(?m)^  \d+\. label: "([^"]+)" / (.+)$', draft))
        table = draft[draft.index("| 総合判定 | D の指摘 |"):].split("\n\n", 1)[0]
        self.rows = [[c.strip() for c in line.strip("|").split("|")] for line in table.splitlines()[2:]]

    def test_every_state_fits_the_option_limit(self) -> None:
        self.assertTrue(self.rows)
        for verdict, design, options, count in self.rows:
            with self.subTest(verdict=verdict, design=design):
                shown = options.split(" / ")
                self.assertEqual(len(shown), int(count))
                self.assertIn(len(shown), range(2, 5))
                self.assertLessEqual(set(shown), set(self.labels))
                # 両方が出ると選択肢が 5 個になる
                self.assertFalse({"承認コメント", "重要指摘のみ"} <= set(shown))

    def test_table_matches_the_conditions(self) -> None:
        for verdict, design, options, _ in self.rows:
            body_blocker = "BLOCKER か CRITICAL が 1 件以上" in verdict
            residual = "報告指摘ゼロ" not in verdict and "残存なし" not in verdict
            if design == "問わない":
                states = [(residual, d) for d in ("none", "refuted", "live", "blocker")]
            elif design == "反証済みだけ":
                states = [(residual, "refuted")]
            elif design == "BLOCKER あり":
                states = [(True, "blocker"), (False, "blocker")]
            elif design == "BLOCKER なし":
                states = [(residual, "live")]
            elif design == "なし":
                states = [(residual, "none")]
            else:
                self.assertTrue(design.startswith("なし・BLOCKER なし"), design)
                states = [(True, "none"), (True, "refuted"), (True, "live")]
            for has_residual, state in states:
                with self.subTest(verdict=verdict, design=state, residual=has_residual):
                    self.assertEqual(
                        options.split(" / "), expected_options(verdict, body_blocker, has_residual, state)
                    )

    def test_conditions_are_the_ones_encoded_here(self) -> None:
        """提示条件の文が変わったら expected_options も見直す."""
        for label, phrase in {
            "承認コメント": "総合判定が Approve / Approve with nits で、D の指摘に BLOCKER が無いときのみ提示",
            "重要指摘のみ": "本体の残存指摘か D の指摘に BLOCKER / CRITICAL が 1 件以上あるときのみ提示",
            "全件": "残存指摘か、反証済みを除く D の指摘があるときのみ",
            "個別選択": "残存指摘か D の指摘があるときのみ",
        }.items():
            with self.subTest(label=label):
                self.assertIn(phrase, self.conditions[label])

    def test_blocker_replaces_approval_with_important_only(self) -> None:
        rows = [r for r in self.rows if r[1] == "BLOCKER あり"]
        self.assertEqual({r[0].split("（")[0] for r in rows}, {"Approve", "Approve with nits", "Needs work"})
        for verdict, _, options, _ in rows:
            with self.subTest(verdict=verdict):
                self.assertIn("重要指摘のみ", options)
                self.assertNotIn("承認コメント", options)
        for verdict, design, options, _ in self.rows:
            if verdict.startswith("Needs work"):
                with self.subTest(verdict=verdict, design=design):
                    self.assertNotIn("承認コメント", options)

    def test_design_findings_are_selectable_without_main_findings(self) -> None:
        rows = [r for r in self.rows if r[0].startswith("Approve（") and r[1] != "なし"]
        self.assertEqual(len(rows), 3)
        for _, design, options, _ in rows:
            with self.subTest(design=design):
                self.assertIn("個別選択", options)
                # 反証済みの指摘は、番号で選ばれたときだけドラフトにする
                self.assertEqual("全件" in options, design != "反証済みだけ")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""`project-hub/scripts/ls_check.py` の回帰テスト（CLI 境界越しの subprocess テスト）.

なぜあるか（GitHub issue #738）: living spec の maintain の段 1-3・5-8 を、LLM の Bash の手順から
このスクリプトに移した。判定の定義は check-rules.md、入力の契約は format-spec.md 9・10 節が正本で、
スクリプトはその実装になる。偽陽性（HTML コメントの記入例・`D20` の中の `D2`・子 bullet）は
出力を見ても誤りに見えないので、境界を fixture と期待する (段, code, 行) の組で固定する。
期待する行番号はテスト側で文字列から数える（スクリプトの数え方を期待値に使わない）。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LS_CHECK = ROOT / "project-hub" / "scripts" / "ls_check.py"
FORMAT_SPEC = ROOT / "project-hub" / "skills" / "living-spec" / "references" / "format-spec.md"
TODAY = "2026-12-21"

SPEC6 = "| 項目 | 内容 | 確度 | phase | 関連 Issue | since |\n|------|------|------|-------|------------|-------|"
SPEC4 = "| 項目 | 内容 | 確度 | since |\n|------|------|------|-------|"
OQ = "| OQ# | 問い | status | 関連 D# | since |\n|-----|------|--------|---------|-------|"


def dec(n: int, title: str = "決定", date: str = "2026-12-01", basis: str = "理由", rel_oq: str = "-",
        children: str = "", extra: str = "") -> str:
    """6 bullet の Decision。children は 根拠 の直後に入れる子 bullet の行（改行区切り）."""
    lines = [f"### D{n}: {title}", f"- 日付: {date}", "- 確信度: 高", f"- 根拠: {basis}"]
    if children:
        lines += children.split("\n")
    lines += ["- 出典: 会話", "- 残: なし", f"- 関連 OQ: {rel_oq}"]
    if extra:
        lines += extra.split("\n")
    return "\n".join(lines)


def doc(spec: str = "", oq: str = "", decisions: str = "", fm: str = "", spec_header: str = SPEC6,
        last_updated: str = "2026-12-20") -> str:
    fm_lines = ["phase: target", "last-validated: 2026-12-01", f"last_updated: {last_updated}",
                "notion_page_id: null", "sync: null"]
    if fm:
        fm_lines.append(fm)
    return "\n".join([
        "---", *fm_lines, "---", "", "# PJ", "", "## 現在地サマリ", "", "要約", "",
        "## 仕様", "", spec_header, *([spec] if spec else []), "",
        "## Open Questions", "", OQ, *([oq] if oq else []), "",
        "## Decision log", "", *([decisions] if decisions else []), "",
        "## 進め方フェーズ", "", "## タイムライン", "", "## 参照ソース", "",
    ])


def line_of(text: str, needle: str, nth: int = 1) -> int:
    count = 0
    for i, line in enumerate(text.split("\n"), 1):
        if needle in line:
            count += 1
            if count == nth:
                return i
    raise AssertionError(f"{needle!r} が {nth} 回目まで見つからない")


class LsCheckBase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        self.specs = self.repo / ".claude" / "living-specs"
        self.specs.mkdir(parents=True)

    def run_cli(self, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(LS_CHECK), *args], capture_output=True, text=True, timeout=30,
                              encoding="utf-8", env={**os.environ, **env} if env else None)

    def check(self, text: str, *extra: str, name: str = "pj.md") -> dict:
        path = self.specs / name
        path.write_text(text, encoding="utf-8")
        res = self.run_cli(str(path), "--today", TODAY, *extra)
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    @staticmethod
    def codes(out: dict) -> set[tuple]:
        return {(f["stage"], f["severity"], f["code"], f["line"]) for f in out["findings"]}

    def assertFindings(self, out: dict, expected: set[tuple]) -> None:
        self.assertEqual(self.codes(out), expected, json.dumps(out["findings"], ensure_ascii=False, indent=1))


class TestBaseline(LsCheckBase):
    def test_valid_document_has_no_findings(self):
        text = doc(spec="| 認証方式 | OAuth | 確定 | P1 | #308 | 2026-12-01 |\n| 通知 | - | 確定 | - | ABC-1, #2 | 2026-12-02 |",
                   oq="| OQ1 | 認証は? | closed | D1 | 2026-12-01 |\n| OQ2 | 通知は? | open | - | 2026-12-02 |",
                   decisions=dec(1, rel_oq="OQ1", children="  - 前提: API の上限は 60 回（出典: docs/api.md）",
                                 extra="  - 補足\n- 関連 Issue: #308") + "\n\n" + dec(2, title="D1 の見直し: 方針"))
        out = self.check(text)
        self.assertTrue(out["parsed"])
        self.assertEqual(out["findings"], [])
        self.assertEqual(out["skipped"], [])
        self.assertEqual(out["stages_run"], [1, 2, 3, 5, 6, 7, 8])
        self.assertEqual([i["id"] for i in out["active_decisions"]["items"]], [2])
        self.assertEqual(out["active_decisions"]["items"][0]["title"], "D1 の見直し: 方針")
        self.assertEqual(out["active_decisions"]["total"], 2)

    def test_empty_tables_are_valid(self):
        out = self.check(doc())
        self.assertEqual(out["findings"], [])
        self.assertEqual(out["active_decisions"], {"total": 0, "excluded_duplicates": [], "items": []})


class TestPreprocess(LsCheckBase):
    def test_examples_inside_comments_are_ignored(self):
        text = doc(oq="<!--\n| OQ1 | 例 | open | D1 | 2026-12-01 |\n-->", decisions="<!-- 記入例\n### D1: 例\n- 関連 OQ: OQ1\n-->")
        self.assertEqual(self.check(text)["findings"], [])

    def test_line_numbers_follow_the_original_file(self):
        text = doc(oq="<!--\n一\n二\n-->\n| OQ1 | 壊れ | pending | - | 2026-12-01 |")
        self.assertFindings(self.check(text), {(1, "Critical", "schema.row", line_of(text, "| OQ1 |"))})

    def test_comment_spanning_lines_joins_them_like_perl(self):
        text = doc(decisions=dec(1, basis="a <!--\n補足\n--> b"))
        self.assertEqual(self.check(text)["findings"], [])

    def test_unclosed_comment_is_kept(self):
        text = doc(decisions=dec(1) + "\n<!-- 閉じていない")
        self.assertIn((1, "Critical", "schema.dec_line", line_of(text, "<!-- 閉じていない")), self.codes(self.check(text)))


class TestStage1(LsCheckBase):
    def test_bad_rows(self):
        text = doc(spec="| A | x | 方向性（仮） | - | - | 2026-12-01 |\n| B |   | 確定 | - | - | 2026-12-01 |\n"
                        "| C | a | b | 確定 | - | - | 2026-12-01 |\n| D | a \\| b | 確定 | - | - | 2026-12-01 |")
        self.assertFindings(self.check(text), {(1, "Critical", "schema.row", line_of(text, f"| {k} |")) for k in "ABC"})

    def test_old_four_column_table(self):
        self.assertEqual(self.check(doc(spec="| A | x | 確定 | 2026-12-01 |", spec_header=SPEC4))["findings"], [])
        text = doc(spec="| A | x | 確定 | 2026-12-01 |\n| B | x | 確定 | - | - | 2026-12-01 |", spec_header=SPEC4)
        self.assertFindings(self.check(text), {(1, "Critical", "schema.row", line_of(text, "| B |"))})

    def test_header_separator_duplicate_item_and_date(self):
        text = doc(spec_header="| 項目 | 内容 | 確度 | phase | 関連Issue | since |\n|---|---|---|---|---|---|")
        self.assertFindings(self.check(text), {(1, "Critical", "schema.header", line_of(text, "関連Issue"))})
        text = doc(spec_header="| 項目 | 内容 | 確度 | since |\n|---|---|---|")
        self.assertFindings(self.check(text), {(1, "Critical", "schema.separator", line_of(text, "|---|---|---|"))})
        text = doc(spec="| A | x | 確定 | - | - | 2026-12-01 |\n| A | y | 確定 | - | - | 2026-12-01 |\n| B | x | 確定 | - | - | 2026-13-40 |")
        self.assertFindings(self.check(text), {(1, "Critical", "schema.dup_item", line_of(text, "| A |", 2)),
                                               (1, "Critical", "schema.date", line_of(text, "| B |"))})

    def test_decision_shapes(self):
        no_source = "\n".join(l for l in dec(1).split("\n") if not l.startswith("- 出典"))
        swapped = dec(2).replace("- 根拠: 理由", "- 出典: 会話\n- 根拠: 理由").replace("- 出典: 会話\n- 残", "- 残")
        issue_first = dec(3).replace("- 関連 OQ: -", "- 関連 Issue: #1\n- 関連 OQ: -")
        child_before = dec(4).replace("- 日付:", "  - 早すぎる子\n- 日付:")
        prose = dec(5) + "\n散文の行"
        text = doc(decisions="\n\n".join([no_source, swapped, issue_first, child_before, prose, "### D6: ", "#### 補足"]))
        out = self.check(text)
        self.assertEqual(self.codes(out), {
            (1, "Critical", "schema.dec_order", line_of(text, "### D1:")),
            (1, "Critical", "schema.dec_order", line_of(text, "### D2:")),
            (1, "Critical", "schema.dec_order", line_of(text, "### D3:")),
            (1, "Critical", "schema.dec_child_pos", line_of(text, "早すぎる子")),
            (1, "Critical", "schema.dec_line", line_of(text, "散文の行")),
            (1, "Critical", "schema.dec_heading", line_of(text, "### D6:")),
            (1, "Critical", "schema.dec_order", line_of(text, "### D6:")),
            (1, "Critical", "schema.dec_line", line_of(text, "#### 補足")),
        })

    def test_a_bullet_before_the_first_decision_does_not_stop_the_check(self):
        text = doc(decisions="- 残: 見出しより前\n\n" + dec(1))
        self.assertFindings(self.check(text), {(1, "Critical", "schema.dec_line", line_of(text, "- 残: 見出しより前"))})

    def test_child_bullets_belong_to_their_parent(self):
        text = doc(decisions=dec(1, children="  - 内訳", extra="  - 関連 OQ の補足\n- 関連 Issue: #1"))
        self.assertEqual(self.check(text)["findings"], [])

    def test_frontmatter_freeze_and_phase(self):
        text = doc(fm="spec_table: frozen")
        self.assertFindings(self.check(text), {(1, "Critical", "schema.freeze", line_of(text, "spec_table: frozen"))})
        text = doc(fm='spec_table: frozen\nspec_table_frozen_by: "D1"', decisions=dec(1))
        self.assertFindings(self.check(text), {(1, "Critical", "schema.freeze", line_of(text, "spec_table_frozen_by"))})
        text = doc(fm="current_phase: P0")
        self.assertFindings(self.check(text), {(1, "Critical", "schema.phase", line_of(text, "current_phase"))})

    def test_fail_closed(self):
        for text, code in ((doc()[4:], "parse.frontmatter"), (doc().replace("## Decision log", "## 決定"), "parse.section"),
                           (doc().replace("## 進め方フェーズ", "## 仕様"), "parse.section")):
            out = self.check(text)
            self.assertFalse(out["parsed"])
            self.assertEqual([f["code"] for f in out["findings"]], [code])
            self.assertEqual(out["stages_run"], [1])
            self.assertIsNone(out["active_decisions"])


class TestStage2(LsCheckBase):
    def oq_rows(self, nums):
        return "\n".join(f"| OQ{n} | 問い{i} | open | - | 2026-12-01 |" for i, n in enumerate(nums))

    def test_gaps_and_duplicates(self):
        for nums, expected in (([1, 3], "OQ2 が欠番"), ([3], "OQ1, OQ2 が欠番")):
            out = self.check(doc(oq=self.oq_rows(nums)))
            self.assertEqual([(f["code"], f["message"].split("（")[0]) for f in out["findings"]], [("number.gap", expected)])
        text = doc(oq=self.oq_rows([1, 2, 2]))
        self.assertFindings(self.check(text), {(2, "Critical", "number.dup", line_of(text, "| OQ2 |"))})
        # 最大の ID を消した削除は検出できない（check-rules の既知の限界）
        self.assertEqual(self.check(doc(oq=self.oq_rows([1, 2])))["findings"], [])
        text = doc(decisions=dec(1) + "\n\n" + dec(1))
        self.assertFindings(self.check(text), {(2, "Critical", "number.dup", line_of(text, "### D1:"))})

    def test_broken_row_does_not_cascade_into_a_gap(self):
        text = doc(oq="| OQ1 | a | open | - | 2026-12-01 |\n| OQ2 | b | pending | - | 2026-12-01 |\n| OQ3 | c | open | - | 2026-12-01 |")
        self.assertFindings(self.check(text), {(1, "Critical", "schema.row", line_of(text, "| OQ2 |"))})


class TestStage3And5(LsCheckBase):
    def test_cross_references(self):
        text = doc(oq="| OQ1 | a | open | D1 | 2026-12-01 |\n| OQ2 | b | closed | D2 | 2026-12-01 |",
                   decisions=dec(1, rel_oq="OQ9") + "\n\n" + dec(2))
        self.assertFindings(self.check(text), {
            (3, "Critical", "xref.missing", line_of(text, "### D1:")),
            (3, "Critical", "xref.oneway", line_of(text, "| OQ1 |")),
            (3, "Critical", "xref.oneway", line_of(text, "| OQ2 |")),
            (5, "Warning", "oq.open_with_d", line_of(text, "| OQ1 |")),
        })

    def test_another_decision_naming_the_question_does_not_hide_the_missing_side(self):
        text = doc(oq="| OQ1 | a | closed | D1 | 2026-12-01 |", decisions=dec(1) + "\n\n" + dec(2, rel_oq="OQ1"))
        self.assertFindings(self.check(text), {(3, "Critical", "xref.oneway", line_of(text, "| OQ1 |")),
                                               (3, "Critical", "xref.oneway", line_of(text, "### D2:"))})

    def test_child_bullet_references_are_not_cross_references(self):
        text = doc(decisions=dec(1, children="  - 関連 OQ: OQ5"))
        self.assertEqual(self.check(text)["findings"], [])

    def test_freeze_pointing_nowhere_is_invalid(self):
        text = doc(fm="spec_table: frozen\nspec_table_frozen_by: D99", spec="| A | x | 未定 | - | - | 2026-11-01 |")
        self.assertFindings(self.check(text), {(3, "Critical", "xref.freeze", None),
                                               (6, "Warning", "stale.label", line_of(text, "| A |"))})

    def test_review_heading_targets(self):
        text = doc(decisions="\n\n".join([dec(1), dec(2), dec(3, title="D5 の見直し: x"), dec(4, title="D4 の見直し"),
                                          dec(5, title="D2 の見直し, D9 の見直し"), dec(6, title="方針: D1 の見直し")]))
        out = self.check(text)
        self.assertFindings(out, {(3, "Critical", "xref.review_order", line_of(text, "### D3:")),
                                  (3, "Critical", "xref.review_order", line_of(text, "### D4:")),
                                  (3, "Critical", "xref.review_missing", line_of(text, "### D5:"))})
        # 壊れた目印は見直しに数えず、同じ見出しの正しい D2 は数える。要約の途中の目印は数えない
        self.assertEqual([i["id"] for i in out["active_decisions"]["items"]], [1, 3, 4, 5, 6])

    def test_closed_without_decision(self):
        text = doc(oq="| OQ1 | a | closed | - | 2026-12-01 |")
        self.assertFindings(self.check(text), {(5, "Warning", "oq.closed_no_d", line_of(text, "| OQ1 |"))})


class TestStage6(LsCheckBase):
    def rows(self, *rows):
        return "\n".join(f"| {item} | x | {label} | {phase} | - | {since} |" for item, label, phase, since in rows)

    def test_threshold_is_exceeded_not_reached(self):
        text = doc(spec=self.rows(("A", "未定", "-", "2026-12-05"), ("B", "方向性(仮)", "-", "2026-12-06"),
                                  ("C", "確定", "-", "2026-09-01")))
        out = self.check(text)
        self.assertFindings(out, {(6, "Warning", "stale.label", line_of(text, "| A |"))})
        self.assertEqual(out["stale_days"]["value"], 15)

    def test_a_row_with_an_impossible_date_does_not_stop_the_check(self):
        text = doc(spec=self.rows(("A", "未定", "-", "2026-02-30"), ("B", "未定", "-", "2026-12-05")))
        self.assertFindings(self.check(text), {(1, "Critical", "schema.date", line_of(text, "| A |")),
                                               (6, "Warning", "stale.label", line_of(text, "| B |"))})

    def test_threshold_comes_from_the_repo_of_the_file(self):
        text = doc(spec=self.rows(("A", "未定", "-", "2026-12-05")))
        (self.repo / ".claude" / "doc-freshness.json").write_text('{"thresholds": {"target": 30}}', encoding="utf-8")
        out = self.check(text)
        self.assertEqual(out["findings"], [])
        self.assertEqual(out["stale_days"]["value"], 30)
        other = Path(self.repo.parent) / "other"
        (other / ".claude").mkdir(parents=True)
        (other / ".claude" / "doc-freshness.json").write_text('{"thresholds": {"target": 10}}', encoding="utf-8")
        self.assertEqual(self.check(text, "--repo-root", str(other))["stale_days"]["value"], 10)
        for broken in ('{"thresholds": {"target": "30"}}', "{壊れた", '{"thresholds": {"target": true}}'):
            (self.repo / ".claude" / "doc-freshness.json").write_text(broken, encoding="utf-8")
            self.assertEqual(self.check(text)["stale_days"]["value"], 15)

    def test_file_outside_living_specs_uses_default(self):
        path = self.repo / "pj.md"
        path.write_text(doc(), encoding="utf-8")
        res = self.run_cli(str(path), "--today", TODAY)
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        self.assertEqual(out["stale_days"]["value"], 15)
        self.assertIn("living-specs", out["stale_days"]["source"])

    def test_deferred_rows(self):
        spec = self.rows(("A", "未定", "先送り", "2026-11-01"), ("B", "未定", "P2", "2026-11-01"), ("C", "未定", "P1", "2026-11-01"))
        text = doc(fm="current_phase: P1", spec=spec)
        out = self.check(text)
        self.assertFindings(out, {(6, "Warning", "stale.label", line_of(text, "| C |"))})
        self.assertEqual(out["skipped"], [{"stage": 6, "reason": "段 6: 先送りの 2 行を対象外（先送り 1 / P2 以降 1）", "undecided": False}])
        text = doc(spec=spec)
        self.assertEqual({f["line"] for f in self.check(text)["findings"]}, {line_of(text, "| B |"), line_of(text, "| C |")})

    def test_frozen_table(self):
        text = doc(fm="spec_table: frozen\nspec_table_frozen_by: D1", decisions=dec(1, date="2026-12-01"),
                   spec=self.rows(("A", "未定", "-", "2026-10-01"), ("B", "未定", "-", "2026-12-01"), ("C", "未定", "-", "2026-12-02")))
        out = self.check(text)
        self.assertFindings(out, {(6, "Warning", "stale.frozen_edit", line_of(text, "| C |"))})
        self.assertEqual(out["skipped"], [{"stage": 6, "reason": "段 6（塩漬け判定）: skip（仕様表は凍結済み / D1）", "undecided": False}])
        self.assertTrue(out["freeze"]["valid"])


class TestStage7(LsCheckBase):
    def test_last_updated(self):
        text = doc(spec="| A | x | 確定 | - | - | 2026-12-21 |", last_updated="2026-12-20")
        self.assertFindings(self.check(text), {(7, "Info", "lu.stale", line_of(text, "| A |"))})
        text = doc(decisions=dec(1, date="2026-12-21"), last_updated="2026-12-20")
        self.assertFindings(self.check(text), {(7, "Info", "lu.stale", line_of(text, "### D1:"))})
        self.assertEqual(self.check(doc(decisions=dec(1, date="2026-12-20")))["findings"], [])
        out = self.check(doc().replace("last_updated: 2026-12-20\n", ""))
        self.assertEqual(out["skipped"], [{"stage": 7, "reason": "段 7: skip（frontmatter の last_updated が無いか、日付でない）", "undecided": True}])


class TestStage8(LsCheckBase):
    def test_citing_a_reviewed_decision(self):
        text = doc(decisions="\n\n".join([dec(1), dec(2), dec(3), dec(4, basis="D2 を踏まえる"),
                                          dec(5, title="D2 の見直し: 新方針", basis="D2 を改める"), dec(9, basis="D2 による")]),
                   )
        out = self.check(text)
        self.assertIn((8, "Warning", "review.cited", line_of(text, "D2 による")), self.codes(out))
        cited = [f for f in out["findings"] if f["code"] == "review.cited"]
        self.assertEqual(len(cited), 1)
        self.assertIn("D5 で見直されている", cited[0]["message"])

    def chain(self, last_title: str, basis: str = "D2 を引く", children: str = "") -> str:
        return doc(decisions="\n\n".join([dec(1), dec(2), dec(3), dec(4), dec(5, title="D2 の見直し"), dec(6),
                                          dec(7, title=last_title, basis=basis, children=children)]))

    def review_cited(self, text: str) -> list[int]:
        return [f["line"] for f in self.check(text)["findings"] if f["code"] == "review.cited"]

    def test_heading_that_names_every_prior_review_is_excluded(self):
        text = doc(decisions="\n\n".join([dec(1), dec(2), dec(3), dec(4), dec(5, title="D2 の見直し"), dec(6),
                                          dec(7, title="D2 の見直し, D5 の見直し: 再見直し", basis="D2 を引く")]))
        self.assertEqual(self.review_cited(text), [])
        text = self.chain("D2 の見直し: 枝分かれ")
        self.assertEqual(self.review_cited(text), [line_of(text, "- 根拠: D2 を引く")])

    def test_heading_that_names_only_the_prior_review_is_excluded(self):
        self.assertEqual(self.review_cited(self.chain("D5 の見直し: 再見直し")), [])

    def test_citation_boundaries(self):
        for basis in ("D20 を引く", "ADR-D2", "path/D2", "#D2"):
            self.assertEqual(self.review_cited(self.chain("後の決定", basis=basis)), [], basis)
        text = self.chain("後の決定", basis="方針はD2のまま")
        self.assertEqual(self.review_cited(text), [line_of(text, "方針はD2のまま")])

    def test_only_basis_and_its_children_are_scanned(self):
        text = self.chain("後の決定", basis="理由").replace("- 出典: 会話\n- 残: なし\n- 関連 OQ: -\n\n## 進め方",
                                                         "- 出典: D2\n- 残: なし\n- 関連 OQ: -\n\n## 進め方")
        self.assertEqual(self.review_cited(text), [])
        text = self.chain("後の決定", basis="理由", children="  - D2 の内訳")
        self.assertEqual(self.review_cited(text), [line_of(text, "D2 の内訳")])

    def test_reviewed_decision_itself_is_not_checked(self):
        text = doc(decisions="\n\n".join([dec(1), dec(2, basis="D1", children="  - 前提: 出典なし"), dec(3, title="D2 の見直し")]))
        self.assertEqual(self.check(text)["findings"], [])

    def test_duplicates_are_not_counted_as_reviews(self):
        text = doc(decisions="\n\n".join([dec(1), dec(2), dec(2), dec(5, title="D2 の見直し"), dec(6, basis="D2")]))
        out = self.check(text)
        self.assertEqual({f["code"] for f in out["findings"]}, {"number.dup", "number.gap"})
        self.assertEqual(out["active_decisions"]["excluded_duplicates"], [2])
        self.assertNotIn(2, [i["id"] for i in out["active_decisions"]["items"]])

    def test_premises_without_a_source(self):
        premises = ["前提: X", "前提: X（出典: 未確認）", "前提: X（出典: ）", "前提：X(出典：a)  ", "前提: X（出典: a）。"]
        children = "\n".join(f"  - {p}" for p in premises)
        text = doc(decisions=dec(1, children=children, extra="  - 前提: 確信度の下（出典: 不明）"))
        expected = {(8, "Warning", "premise.no_source", line_of(text, f"  - {p}")) for i, p in enumerate(premises) if i != 3}
        expected.add((8, "Warning", "premise.no_source", line_of(text, "確信度の下")))
        self.assertFindings(self.check(text), expected)


class TestReviewFixes(LsCheckBase):
    def test_missing_oq_header_does_not_cascade_into_xref(self):
        text = doc(oq="", decisions=dec(1, rel_oq="OQ1")).replace(OQ, "| OQ1 | a | closed | D1 | 2026-12-01 |")
        out = self.check(text)
        # 表の形は段 1 が報告し、OQ1 は存在するので段 3 は参照切れを出さない
        self.assertFalse({f["code"] for f in out["findings"]} & {"xref.missing", "xref.oneway"}, out["findings"])
        self.assertTrue({f["code"] for f in out["findings"]} & {"schema.header", "schema.row"})

    def test_children_of_unknown_bullet_are_not_basis(self):
        text = doc(decisions="\n\n".join([dec(1), dec(2), dec(3, title="D2 の見直し"),
                                          dec(4, children="").replace("- 出典: 会話", "- 補足: x\n  - D2 の話\n- 出典: 会話")]))
        self.assertNotIn("review.cited", {f["code"] for f in self.check(text)["findings"]})

    def test_heading_without_number_has_no_xref_message(self):
        text = doc(oq="| OQ1 | a | closed | D1 | 2026-12-01 |",
                   decisions=dec(1, rel_oq="OQ1") + "\n\n" + dec(2).replace("### D2: 決定", "### D: 何か").replace("関連 OQ: -", "関連 OQ: OQ1"))
        out = self.check(text)
        self.assertFalse([f for f in out["findings"] if "None" in f["message"]])

    def test_duplicate_frontmatter_lines(self):
        text = doc(fm="current_phase: P1\ncurrent_phase: P2")
        self.assertIn("2 行ある", self.check(text)["findings"][0]["message"])
        text = doc(fm="last_updated: 2026-12-21")
        out = self.check(text)
        self.assertEqual(out["skipped"], [{"stage": 7, "reason": "段 7: skip（frontmatter の last_updated が 2 行ある）", "undecided": True}])

    def test_malformed_heading_is_still_listed_as_active(self):
        text = doc(decisions=dec(1) + "\n\n" + dec(2).replace("### D2: 決定", "### D2:"))
        items = self.check(text)["active_decisions"]["items"]
        self.assertEqual([(i["id"], i["title"]) for i in items], [(1, "決定"), (2, None)])

    def test_review_by_duplicate_decision_keeps_target_active(self):
        text = doc(decisions="\n\n".join([dec(1), dec(2), dec(3, title="D2 の見直し"), dec(3, title="別件")]))
        self.assertEqual([i["id"] for i in self.check(text)["active_decisions"]["items"]], [1, 2])


class TestLooseInput(LsCheckBase):
    def test_fullwidth_colon_heading_does_not_cascade(self):
        text = doc(oq="| OQ1 | a | closed | D2 | 2026-12-01 |",
                   decisions="\n\n".join([dec(1), dec(2, rel_oq="OQ1").replace("### D2: 決定", "### D2：決定"), dec(3)]))
        codes = {f["code"] for f in self.check(text)["findings"]}
        self.assertIn("schema.dec_heading", codes)
        self.assertFalse(codes & {"number.gap", "xref.missing"}, codes)

    def test_spaced_oq_id_does_not_cascade(self):
        text = doc(oq="| OQ1 | a | open | - | 2026-12-01 |\n| OQ 2 | b | open | - | 2026-12-01 |\n| OQ3 | c | open | - | 2026-12-01 |")
        codes = {f["code"] for f in self.check(text)["findings"]}
        self.assertIn("schema.row", codes)
        self.assertNotIn("number.gap", codes)

    def test_fullwidth_digits_are_not_ids(self):
        text = doc(oq="| OQ１ | a | open | - | 2026-12-01 |")
        self.assertIn("schema.row", {f["code"] for f in self.check(text)["findings"]})

    def test_bom_is_ignored(self):
        self.assertEqual(self.check("\ufeff" + doc())["findings"], [])

    def test_source_urls_skip_comments(self):
        text = doc() + "\n## 参照ソース\n\n- https://example.com/a。\n<!-- - https://example.com/old -->\n"
        out = self.check(text)
        self.assertEqual([u["url"] for u in out["source_urls"]], ["https://example.com/a"])
        self.assertEqual(out["source_urls"][0]["line"], line_of(text, "https://example.com/a"))

    def test_non_utf8_stdout_still_writes_json(self):
        path = self.specs / "good.md"
        path.write_text(doc(), encoding="utf-8")
        res = self.run_cli(str(path), "--today", TODAY, env={"PYTHONIOENCODING": "ascii"})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["counts"]["Critical"], 0)


class TestSecondReviewFixes(LsCheckBase):
    def test_urls_stop_at_fullwidth_brackets(self):
        text = doc() + "\n## 参照ソース\n\n- 仕様書（https://example.com/spec）\n- 「https://example.com/a」を参照\n"
        self.assertEqual([u["url"] for u in self.check(text)["source_urls"]],
                         ["https://example.com/spec", "https://example.com/a"])

    def test_fullwidth_space_cell_is_critical(self):
        text = doc(spec="| a | \u3000 | 確定 | - | - | 2026-12-01 |")
        self.assertIn("schema.row", {f["code"] for f in self.check(text)["findings"]})

    def test_trailing_fullwidth_space_is_trimmed_for_duplicates(self):
        text = doc(spec="| b\u3000 | x | 確定 | - | - | 2026-12-01 |\n| b | y | 確定 | - | - | 2026-12-01 |")
        self.assertIn("schema.dup_item", {f["code"] for f in self.check(text)["findings"]})

    def test_huge_id_gap_is_summarized(self):
        text = doc(oq="| OQ1 | a | open | - | 2026-12-01 |\n| OQ20000000 | b | open | - | 2026-12-01 |")
        gaps = [f for f in self.check(text)["findings"] if f["code"] == "number.gap"]
        self.assertEqual(len(gaps), 1)
        self.assertTrue(gaps[0]["message"].startswith("OQ2〜OQ19999999 が欠番"), gaps[0]["message"])

    def test_heading_without_colon_does_not_cascade(self):
        text = doc(oq="| OQ1 | a | closed | D2 | 2026-12-01 |",
                   decisions="\n\n".join([dec(1), dec(2, rel_oq="OQ1").replace("### D2: 決定", "### D2 決定"), dec(3)]))
        codes = {f["code"] for f in self.check(text)["findings"]}
        self.assertIn("schema.dec_heading", codes)
        self.assertFalse(codes & {"number.gap", "xref.missing"}, codes)

    def test_misplaced_premise_is_still_checked(self):
        text = doc(decisions=dec(1).replace("### D1: 決定", "### D1: 決定\n  - 前提: foo（出典: -）"))
        codes = {f["code"] for f in self.check(text)["findings"]}
        self.assertIn("schema.dec_child_pos", codes)
        self.assertIn("premise.no_source", codes)

    def test_oneway_message_names_the_status(self):
        text = doc(oq="| OQ1 | a | open | D1 | 2026-12-01 |", decisions=dec(1, rel_oq="OQ1"))
        msgs = [f["message"] for f in self.check(text)["findings"] if f["code"] == "xref.oneway"]
        self.assertTrue(any("status が open" in m and "D1 を挙げている" in m for m in msgs), msgs)

    def test_symlinked_specs_dir_uses_the_linking_repo(self):
        shared = self.repo.parent / "shared"
        shared.mkdir()
        (self.repo / ".claude" / "doc-freshness.json").write_text('{"thresholds": {"target": 30}}', encoding="utf-8")
        link_repo = self.repo.parent / "linker"
        (link_repo / ".claude").mkdir(parents=True)
        (link_repo / ".claude" / "doc-freshness.json").write_text('{"thresholds": {"target": 40}}', encoding="utf-8")
        (link_repo / ".claude" / "living-specs").symlink_to(shared, target_is_directory=True)
        path = link_repo / ".claude" / "living-specs" / "pj.md"
        path.write_text(doc(), encoding="utf-8")
        res = self.run_cli(str(path), "--today", TODAY)
        self.assertEqual(json.loads(res.stdout)["stale_days"]["value"], 40)


class TestMutationGaps(LsCheckBase):
    def test_unclosed_frontmatter_is_reported_as_such(self):
        text = "---\nphase: target\n\n## 仕様\n"
        out = self.check(text)
        self.assertFalse(out["parsed"])
        self.assertIn("閉じていない", out["findings"][0]["message"])

    def test_messages_name_the_table(self):
        # 片方ずつ壊す。両方を同時に壊すと、ラベルを取り違えても集合が同じになって検知できない
        for table, label in ((SPEC6, "仕様表"), (OQ, "Open Questions 台帳")):
            out = self.check(doc().replace(table, "表ではない行"))
            headers = [f["message"] for f in out["findings"] if f["code"] == "schema.header"]
            self.assertEqual(headers, [f"{label}のヘッダ行が無い"])


class TestThirdReviewFixes(LsCheckBase):
    def test_heading_without_space_does_not_cascade(self):
        text = doc(oq="| OQ1 | a | closed | D2 | 2026-12-01 |",
                   decisions="\n\n".join([dec(1), dec(2, rel_oq="OQ1").replace("### D2: 決定", "###D2: 決定"), dec(3)]))
        codes = {f["code"] for f in self.check(text)["findings"]}
        self.assertIn("schema.dec_heading", codes)
        self.assertFalse(codes & {"number.gap", "xref.missing", "xref.oneway", "schema.dec_order"}, codes)

    def test_broken_basis_still_checked_for_citations(self):
        text = doc(decisions="\n\n".join([dec(1), dec(2, title="D1 の見直し"),
                                          dec(3).replace("- 根拠: 理由", "- 根拠:D1 を踏まえる")]))
        codes = {f["code"] for f in self.check(text)["findings"]}
        self.assertIn("schema.dec_value", codes)
        self.assertIn("review.cited", codes)

    def test_urls_keep_balanced_parentheses(self):
        text = doc() + "\n## 参照ソース\n\n- https://en.wikipedia.org/wiki/Foo_(bar)\n- 仕様 (https://example.com/a).\n"
        self.assertEqual([u["url"] for u in self.check(text)["source_urls"]],
                         ["https://en.wikipedia.org/wiki/Foo_(bar)", "https://example.com/a"])

    def source_urls(self, *lines: str) -> list[dict]:
        return self.check(doc() + "\n## 参照ソース\n\n" + "\n".join(lines) + "\n")["source_urls"]

    def test_urls_are_taken_as_written(self):
        """GitHub issue #757。期待する (url, truncated) はスクリプトの出力から作らず、手で書く."""
        a, b = "https://a.example/x", "https://b.example/y"
        ja = "https://example.com/docs/設計"
        cases = {
            f"[設計]({ja})": [(ja, False)],
            f"<{ja}>": [(ja, False)],
            f"[設計](<{ja}>)": [(ja, False)],
            f'[設計]({ja} "表題")': [(ja, False)],
            f"[{ja}]({ja})": [(ja, False)],
            f"[{a}]({a})": [(a, False)],
            f"[{a[:-1]}...]({a})": [(a, False)],
            f"[{a}](./local.md)": [(a, False)],
            f"[{a}][ref]": [(a, False)],
            f"[A]({a})、[B]({b})": [(a, False), (b, False)],
            f"[名前]({a}_(z))です": [(f"{a}_(z)", False)],
            f"[閉じ忘れ]({a}": [(a, False)],
            f"{a},{b}": [(a, False), (b, False)],
            f"{a};{b}": [(a, False), (b, False)],
            f"**{a}**": [(a, False)],
            f"**{a}**です": [(a, False)],
            f"**[A]({a})**": [(a, False)],
            f"*{a}*": [(a, False)],
            f"~~{a}~~": [(a, False)],
            f"({a}),({b})": [(a, False), (b, False)],
            f"{a}[1]": [(f"{a}[1]", False)],
            f"https://web.example/2020/{a}": [(f"https://web.example/2020/{a}", False)],
            ja: [("https://example.com/docs/", True)],
            f"{a}です。": [(a, True)],
            f"{a}。次の文": [(a, False)],
            f"{a} です": [(a, False)],
            f"（{a}）": [(a, False)],
            # 隣の記法と、URL の中の同じ文字
            "https://a.example/glob/**/x": [("https://a.example/glob/**/x", False)],
            "https://a.example/~~b/x": [("https://a.example/~~b/x", False)],
            f"https://p.example/?u={a},{b}": [(f"https://p.example/?u={a},{b}", False)],
            "**出典**https://a.example/glob/**/x": [("https://a.example/glob/**/x", False)],
            "*注*https://a.example/s?q=*&p=1": [("https://a.example/s?q=*&p=1", False)],
            "*https://a.example/x?q=a*b*": [("https://a.example/x?q=a*b", False)],
            "**https://a.example/x/**/b**": [("https://a.example/x/**/b", False)],
            f"_{a}_": [(a, False)],
            f"__{a}__です": [(a, False)],
            f"**_{a}_**": [(a, False)],
            f"* *{a}*(注)": [(a, False)],
            "https://a.example/1)intro": [("https://a.example/1)intro", False)],
            f"({a})intro": [(a, False)],
            f"https://p.example/?u={a},[B]({b})": [(f"https://p.example/?u={a}", False), (b, False)],
            f"**参照 {a}**": [(a, False)],
            f"**{a}**(注)": [(a, False)],
            f"{a},[B]({b})": [(a, False), (b, False)],
            f"{a}({b})です": [(a, False), (b, False)],
            f"{a}[^1]": [(a, False)],
            f"{a}(see below)": [(a, False)],
            f"<{a}|表示名>": [(a, False)],
            f"[設計]( {ja} )": [(ja, False)],
            f"[a [b] {b}]({a})": [(a, False)],
            f"[n]({a}(b(c)設計))": [(f"{a}(b(c)設計)", False)],
            r"[x](https://a.example/foo\_bar)": [("https://a.example/foo_bar", False)],
            r"[x](https://a.example/a\)b)": [("https://a.example/a)b", False)],
            r"[x](<https://a.example/foo\_bar>)": [("https://a.example/foo_bar", False)],
            rf"| <{a}\|名前> |": [(a, False)],
            "[x](<https://a.example/my doc.pdf>)": [("https://a.example/my doc.pdf", False)],
            "[x](https://a.example/s?x=1&amp;y=2)": [("https://a.example/s?x=1&y=2", False)],
            "Https://a.example/x": [("Https://a.example/x", False)],
            # 続きが URL の一部かどうか
            f"*{a}*です": [(a, False)],
            f"'{a}'です": [(a, False)],
            f"{a},次": [(a, True)],
            "https://a.example/wiki/Category:日本": [("https://a.example/wiki/Category", True)],
            "https://a.example/wiki/A・B": [("https://a.example/wiki/A", True)],
            f"{a}・{b}": [(a, False), (b, False)],
            "https://a.example/{id}/x": [("https://a.example/", True)],
            r"https://a.example/foo\_bar": [("https://a.example/foo", True)],
            f"{a}/（公式）": [(f"{a}/", False)],
            f"{a}(公式)": [(a, True)],
            "https://a.example/v1.設計": [("https://a.example/v1", True)],
            "https://a.example/wiki/『設計』": [("https://a.example/wiki/", True)],
            "「https://a.example/」": [("https://a.example/", False)],
            "https://日本.example/x": [("https://", True)],
            "https:// だけ": [],
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                self.assertEqual([(u["url"], u["truncated"]) for u in self.source_urls(f"- {line}")], expected)

    def test_request_url_is_safe_in_single_quotes(self):
        cases = {
            "<https://example.com/docs/設計>": "https://example.com/docs/%E8%A8%AD%E8%A8%88",
            "<https://example.com/%E8%A8%AD?q=a&b=c#d>": "https://example.com/%E8%A8%AD?q=a&b=c#d",
            "<https://bücher.example:8080/a>": "https://xn--bcher-kva.example:8080/a",
            "<https://例え.テスト:8080/>": "https://xn--r8jz45g.xn--zckzah:8080/",
            "<https://user:パス@a.example/>": "https://user:%E3%83%91%E3%82%B9@a.example/",
            "[x](<https://a.example/my doc.pdf>)": "https://a.example/my%20doc.pdf",
            "<https://straße.example/>": "https://xn--strae-oqa.example/",
            "<https://[::1]:80/a[1]>": "https://[::1]:80/a%5B1%5D",
            "<https://a.example/$(id)`id`'\"{1,2}[3]\\>":
                "https://a.example/$(id)%60id%60%27%22%7B1,2%7D%5B3%5D%5C",
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                got = self.source_urls(f"- {line}")[0]["request_url"]
                self.assertEqual(got, expected)
                res = subprocess.run(["sh", "-c", f"printf %s '{got}'"], capture_output=True, text=True)
                self.assertEqual((res.returncode, res.stdout), (0, expected))
        for line in ("https://日本.example/x", "https://user@例え.テスト/x", "https://で始まる URL"):
            with self.subTest(line=line):
                self.assertEqual([(u["request_url"], u["truncated"]) for u in self.source_urls(f"- {line}")],
                                 [(None, True)])

    def test_repeated_reference_is_reported_once(self):
        text = doc(oq="| OQ1 | a | open | - | 2026-12-01 |", decisions=dec(1, rel_oq="OQ1, OQ1"))
        self.assertEqual(len([f for f in self.check(text)["findings"] if f["code"] == "xref.oneway"]), 1)

    def test_dotdot_path_still_finds_the_repo(self):
        (self.repo / ".claude" / "doc-freshness.json").write_text('{"thresholds": {"target": 30}}', encoding="utf-8")
        (self.specs / "sub").mkdir()
        path = self.specs / "pj.md"
        path.write_text(doc(), encoding="utf-8")
        res = self.run_cli(str(self.specs / "sub" / ".." / "pj.md"), "--today", TODAY)
        self.assertEqual(json.loads(res.stdout)["stale_days"]["value"], 30)


class TestCli(LsCheckBase):
    def test_input_errors_exit_3_with_empty_stdout(self):
        bad = self.specs / "bad.md"
        bad.write_bytes(b"\xff\xfe\x00")
        good = self.specs / "good.md"
        good.write_text(doc(), encoding="utf-8")
        for args in ((str(self.specs / "missing.md"),), (str(bad),)):
            res = self.run_cli(*args)
            self.assertEqual(res.returncode, 3, args)
            self.assertEqual(res.stdout, "")
            self.assertIn("ls_check:", res.stderr)

    def test_argument_errors_exit_2(self):
        # 呼び出し側の誤りは living spec の Critical（exit 3）と分ける
        good = self.specs / "good.md"
        good.write_text(doc(), encoding="utf-8")
        for args in ((), (str(good), "--today", "2026/12/21"), (str(good), "--today", "2026-02-30")):
            res = self.run_cli(*args)
            self.assertEqual(res.returncode, 2, args)
            self.assertEqual(res.stdout, "")


class TestContractDrift(unittest.TestCase):
    """format-spec.md 9・10 節の正規表現とスクリプトの定数が一致するか（.py には SSoT pin を置けない代わり）."""

    def test_templates_match_format_spec(self):
        spec = FORMAT_SPEC.read_text(encoding="utf-8")
        start = spec.index("## 9. パース用正規表現")
        # ```yaml のような言語つきの開きもあるので、開きと閉じを行で対にする
        fences, block = [], None
        for line in spec[start:].split("\n"):
            if line.startswith("```"):
                if block is None:
                    block = []
                else:
                    fences.append("\n".join(block))
                    block = None
            elif block is not None:
                block.append(line)
        labels = {"仕様表行（6 列）": "spec6", "仕様表行（旧 4 列）": "spec4", "OQ 行": "oq", "Decision 見出し": "dec_head",
                  "Decision 見直しの見出し": "dec_review_head", "Decision 子 bullet": "dec_child",
                  "Decision 前提の子 bullet": "dec_premise", "^spec_table:": "fm_spec_table",
                  "^spec_table_frozen_by:": "fm_frozen_by", "^current_phase:": "fm_current_phase"}
        regexes = {}
        for block in fences:
            for line in block.split("\n"):
                m = re.search(r"(\^.*\$)", line)
                if not m:
                    continue
                label = line[:m.start()].strip().rstrip(":").strip()
                key = labels.get(label) or next((v for k, v in labels.items() if m.group(1).startswith(k)), None)
                if key is None and m.group(1).startswith("^- "):
                    key = m.group(1)[3:].split(":")[0]
                self.assertIsNotNone(key, line)
                regexes[key] = m.group(1)
        defs = {m.group(1): m.group(2) for block in fences for m in re.finditer(r"^(CELL|ISSUE|ISSUES)\s+=\s+(.+)$", block, re.M)}
        loader = importlib.util.spec_from_file_location("ls_check", LS_CHECK)
        module = importlib.util.module_from_spec(loader)
        loader.loader.exec_module(module)
        # キーごとに比べる（値の集合だけだと、2 つの正規表現の取り違えが通る）
        self.assertEqual(module.TEMPLATES, regexes)
        self.assertEqual(defs, {"CELL": module.CELL, "ISSUE": module.ISSUE, "ISSUES": module.ISSUES})


if __name__ == "__main__":
    unittest.main()

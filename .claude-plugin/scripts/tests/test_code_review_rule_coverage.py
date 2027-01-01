#!/usr/bin/env python3
"""規約整合の reviewer が読まなかった文書を、修正案とレポートの両方へ届ける文言契約のテスト（GitHub issue #869）.

担当への指示が「未確認に残す」と書き、出力の節は `unread:` と書いていた。共通の指示では「未確認」を
`## 総括` に書くので、レポートの「読まなかった」には写されない。レポートに修正案の欄も無く、案が
読んでいない文書に左右されることが利用者に届かなかった。書く側・写す側・直す側の 3 か所をここで見る。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

from git_env import scrub
from hook_harness import TempGitRepo
from skill_flow import flow_text

PLUGIN = Path(__file__).resolve().parents[3] / "code-review"
FOCUS = (PLUGIN / "references" / "prompts" / "focus" / "claude-md-compliance.md").read_text(encoding="utf-8")
GUIDE = (PLUGIN / "references" / "rule-docs-guide.md").read_text(encoding="utf-8")


def between(text: str, start: str, end: str) -> str:
    i = text.index(start)
    return text[i:text.index(end, i)]


class ReviewerTest(unittest.TestCase):
    def setUp(self):
        self.step5 = between(FOCUS, "\n5. ", "\n必須の引用:")

    def test_delegated_judgement_is_read_when_it_matters(self):
        self.assertIn("出す指摘か修正案がその判断に関わるときは、X の該当箇所だけを読み", self.step5)
        self.assertIn("置き場や名前も、関わる判断に数える", self.step5)

    def test_reading_stays_bounded(self):
        """任せた先も、第三者が書き換えられる。repo の外を除くコマンドを通し、上限に数え、その先へは進まない."""
        self.assertIn("X も手順 1 のコマンドに通し、出たものだけを読む", self.step5)
        self.assertIn("手順 3 の 10 ファイルとは別に 3 ファイルまで", self.step5)
        self.assertIn("X がさらに任せている先と、指摘にも修正案にも関わらない文書は開かない", self.step5)

    def test_link_is_resolved_before_the_command(self):
        """`files` はルートからのパスだけを受ける。相対リンクやアンカーをそのまま渡すと、実在しても読めない."""
        self.assertIn("`#...`・末尾の `:<行>`・先頭の `/`（ルートからのパスの印）を外し、相対パスは X を指している文書の dir から解決して", self.step5)
        self.assertIn("始まらないパスは、そこに無ければルートからのパスとして渡す", self.step5)
        with TempGitRepo() as root:
            (root / "docs" / "rules").mkdir(parents=True)
            (root / "docs" / "rules" / "b.md").write_text("x\n", encoding="utf-8")
            for path, total in (("docs/rules/b.md", 1), ("./b.md", 0), ("docs/rules/b.md#x", 0),
                                ("/docs/rules/b.md", 0), ("docs/rules/b.md:3", 0)):
                with self.subTest(path=path):
                    out = subprocess.run([sys.executable, str(PLUGIN / "scripts" / "lib" / "rule_links.py"),
                                          "files", str(root), path], capture_output=True, text=True,
                                         check=True, env=scrub()).stdout
                    self.assertIn("files_total=%d" % total, out)

    def test_dropped_documents_are_written_as_unread(self):
        self.assertIn("`dropped` の行も `unread: <path> — 読めない（<理由>）` の形に直して書き", FOCUS)
        self.assertIn("`read:` ではなく `unread: <X> — 該当箇所が見つからない`", self.step5)

    def test_unread_document_is_written_in_the_fix_proposal(self):
        self.assertIn("修正案の末尾に `未確認: <X>（<X が決めている判断>）` と書く", self.step5)

    def test_unread_documents_go_to_one_place(self):
        """「未確認」に書けという指示が戻ると、総括に書かれてレポートに載らない."""
        steps = between(FOCUS, "手順:", "\n必須の引用:")
        for old in ("「未確認」に残す", "「未確認」に件数", "「未確認」に写す"):
            self.assertNotIn(old, steps)
        self.assertIn("どれも `## rule-coverage` に `unread:` で書く", self.step5)
        reasons = next(l for l in FOCUS.splitlines() if l.startswith("unread: <path>"))
        self.assertIn("任せた先の先", reasons)
        self.assertIn("任せた先で、指摘に関わらない", reasons)


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.section = GUIDE[GUIDE.index("## 6. レポートの行"):]

    def test_every_coverage_line_is_copied(self):
        self.assertIn("`read:` / `unread:` の行を、選ばずにすべて写す", self.section)
        self.assertIn("`## 総括` の「未確認」に規約の文書の名前があり、`unread:` に無ければ", self.section)

    def test_fix_proposal_note_reaches_the_reader(self):
        """レポートの指摘に修正案の欄は無い。載る欄（影響）に添える."""
        self.assertIn("「影響」の行の末尾に `（修正案は <path> を未確認: <判断>）`", self.section)

    def test_both_skills_take_the_row_from_the_guide(self):
        for skill in ("self-review", "review"):
            with self.subTest(skill=skill):
                text = flow_text(PLUGIN / "skills" / skill / "SKILL.md")
                row = next(l for l in text.splitlines() if l.startswith("**規約整合**: "))
                self.assertIn("`rule-docs-guide.md` の 6 節", row)

    def test_fixer_reads_the_document_before_applying(self):
        text = flow_text(PLUGIN / "skills" / "self-review" / "SKILL.md")
        guard = next(l for l in text.splitlines() if l.startswith("**訂正の伝播前ガード"))
        self.assertIn("orchestration-optional-flows.md `## 12`", guard)
        flows = (PLUGIN / "references" / "orchestration-optional-flows.md").read_text(encoding="utf-8")
        rule = next(l for l in between(flows, "\n## 12. ", "\n## 15. ").splitlines() if "未確認の文書が書いてあれば" in l)
        for form in ("`未確認: <path>（<判断>）`", "`（修正案は <path> を未確認: <判断>）`", "直す前にその文書の該当箇所を読む"):
            self.assertIn(form, rule)
        self.assertIn("指摘の修正案か「影響」に未確認の文書があれば直す前に読む", guard)
        self.assertIn("\n- 未確認のまま直した: <file>:<line>（<path>: <判断>）", text)

    def test_fixer_does_not_open_what_the_reviewer_refused(self):
        flows = (PLUGIN / "references" / "orchestration-optional-flows.md").read_text(encoding="utf-8")
        guard = between(flows, "\n## 12. ", "\n## 15. ")
        self.assertIn("rule_links.py", guard)
        self.assertIn("出たものだけを読む", guard)
        self.assertIn("のほかの文字を含むパスは渡さず", guard)
        self.assertIn("未確認のまま直した: <file>:<line>", guard)

    def test_note_survives_embed_and_merge(self):
        flows = (PLUGIN / "references" / "orchestration-optional-flows.md").read_text(encoding="utf-8")
        row = next(l for l in flows.splitlines() if l.startswith("| `findings[].suggested_fix`"))
        self.assertIn("落とさずに末尾へ入れる", row)
        self.assertIn("残した指摘の「影響」に同じ形で添える", self.section)

    def test_feature_dev_reads_it_on_both_fix_paths(self):
        """MAJOR / MINOR はループに入らず一括修正を通る。片方だけに書くと、多くの指摘で読まれない."""
        root = PLUGIN.parent / "feature-dev"
        loop = (root / "references" / "review-loop.md").read_text(encoding="utf-8")
        phase6 = (root / "skills" / "feature-dev" / "references" / "phase-6.md").read_text(encoding="utf-8")
        phase7 = (root / "skills" / "feature-dev" / "references" / "phase-7.md").read_text(encoding="utf-8")
        self.assertIn("当てる前にその文書の該当箇所を読み", loop)
        self.assertIn("os.path.realpath", loop)
        bulk = phase6[phase6.index("6. **ループの対象外の指摘をまとめて直す**"):]
        self.assertIn("**未確認の文書は当てる前に読む**", bulk)
        self.assertIn("`success` の回と `一括修正: 対象なし` の回も出す", bulk)
        self.assertIn("`未確認のまま直した:` の行を出す", phase7)


if __name__ == "__main__":
    unittest.main()

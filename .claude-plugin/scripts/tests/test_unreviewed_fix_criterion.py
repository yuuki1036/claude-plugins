#!/usr/bin/env python3
"""push の前に見直すかの基準が、判断する場所すべてで同じことのテスト（GitHub issue #824）.

1 か所だけ「利用者に確かめる」に戻ったり、手順書の動きを数えなくなったりすると、同じ修正の扱いが入口で変わる。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]

#: ファイルと、基準の段落の始まり・終わり
SITES = {
    "code-review/hooks/scripts/unreviewed-fix-guard.sh": ('REASON="', "printf"),
    "code-review/skills/self-review/references/step-7.md": ("- `next=rerun` のまま", "- `--since` を付けた"),
    "code-review/references/prior-fixes-guide.md": ("- **見直すかの基準", "- `--embed` の回は"),
    "issue-workflow/skills/start/references/lightweight-flow.md": ("**push を code-review の hook", "### Step 8"),
    "feature-dev/skills/feature-dev/references/phase-7.md": ("- **push を code-review の hook", "- **コミット・PR は"),
}


class CriterionTest(unittest.TestCase):
    def test_every_site_states_the_same_criterion(self):
        for path, (start, end) in SITES.items():
            text = (REPO / path).read_text(encoding="utf-8")
            i = text.index(start)
            part = "".join(text[i:text.index(end, i)].split())
            for phrase in ("利用者に聞かずに", "コードの分岐・入出力か、Claudeが従う手順書（SKILL.md・referencesなど）の動きを変えた修正が1つでも",
                           "テスト・コメント・説明の文書・言い回し・等価な書き換えだけ", "mainの取り込みと版の上げ直しだけ",
                           "取り込みの衝突を直した行は、版とCHANGELOGのほかは中身で決める",
                           "迷う修正", "規約（CLAUDE.mdなど）の規則を変えた修正と、テストを弱めた修正（アサーションの削除・緩和、テストの削除・skip）も見直す",
                           "理由を1行で伝え", "PRを作る前の報告"):
                with self.subTest(path=path, phrase=phrase):
                    self.assertIn(phrase, part)
            with self.subTest(path=path):
                self.assertNotIn("利用者に確かめる", part)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""`validate_plugin_quality.py` の hype-words（文書の煽りの語）の回帰テスト（GitHub issue #730）.

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "validate_plugin_quality.py"


def _load():
    spec = importlib.util.spec_from_file_location("_vq_for_hype_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


v = _load()


class HypeWordsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        patcher = unittest.mock.patch.object(v, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self._write("demo/.claude-plugin/plugin.json", "{}")

    def _write(self, rel: str, body: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    def _errors(self) -> list[str]:
        errors: list[str] = []
        v.check_hype_words(errors)
        return errors

    def test_each_word_in_prose_is_reported_with_its_line(self):
        for word in ("本気で", "フル活用", "圧倒的", "徹底的"):
            with self.subTest(word=word):
                self._write("README.md", f"# 題\n\nこの機能を{word}に使う\n")
                errors = self._errors()
                self.assertEqual(len(errors), 1, errors)
                self.assertIn(word, errors[0])
                self.assertIn("README.md:3", errors[0])

    def test_words_given_as_examples_are_not_reported(self):
        self._write("demo/references/guide.md",
                    "「圧倒的」や『本気で』は避ける。`フル活用` も書かない\n\n```\n徹底的に調べる\n```\n")
        self.assertEqual(self._errors(), [])

    def test_a_quote_may_wrap_onto_the_next_line(self):
        self._write("README.md", "避ける例は「圧倒的に\n速い」のような文\n")
        self.assertEqual(self._errors(), [])

    def test_the_line_after_a_wrapped_quote_keeps_its_number(self):
        self._write("README.md", "例は「長い\n文」\n圧倒的に速い\n")
        self.assertIn("README.md:3", self._errors()[0])

    def test_a_nested_quote_and_wrapped_inline_code_are_examples_too(self):
        self._write("README.md", "「人は「速い」と言い、圧倒的と書いた」という例\n\n例は `圧倒的に\n速い` の形\n")
        self.assertEqual(self._errors(), [])

    def test_an_unclosed_quote_does_not_hide_the_next_block(self):
        for body in ("閉じ忘れた「引用\n\n圧倒的に速い」\n", "- 閉じ忘れた「引用\n- 圧倒的に速い」\n",
                     "| 「 | 開き |\n| 圧倒的に速い | 」 |\n", "> 「開き\n>\n> 圧倒的に速い」\n", "1. 「開き\n2. 圧倒的に速い」\n",
                     "「開き\n## 圧倒的に速い」\n"):
            with self.subTest(body=body):
                self._write("README.md", body)
                self.assertEqual(len(self._errors()), 1)

    def test_prose_beside_a_quoted_example_is_still_reported(self):
        self._write("README.md", "「本気で」は避け、圧倒的に速くする\n")
        self.assertEqual(len(self._errors()), 1)

    def test_documents_people_read_are_covered(self):
        docs = ("INDEX.md", "docs/a/b.md", ".claude/adr/a.md", ".claude/designs/a.md", ".claude/rules/a.md",
                ".claude/skills/s/SKILL.md", ".claude/commands/c.md", ".claude-plugin/lib/a.md", "evals/README.md",
                "evals/fixtures/recall/README.md",
                "demo/CHANGELOG.md", "demo/skills/s/SKILL.md")
        for rel in docs:
            self._write(rel, "圧倒的に速い\n")
        errors = self._errors()
        self.assertEqual(sorted(e.rsplit(": ", 1)[1] for e in errors), sorted(f"{rel}:1" for rel in docs))

    def test_eval_samples_and_local_data_are_not_covered(self):
        for rel in ("demo/evals/c/prompt.md", "evals/fixtures/recall/x.md", ".claude/indie/p/issues/P-1.md"):
            self._write(rel, "圧倒的に速い\n")
        self.assertEqual(self._errors(), [])

    def test_a_hit_fails_the_whole_validation(self):
        """直接呼ぶテストだけでは、main() から外れて検査が黙っても気づけない."""
        def one_hit(errors):
            errors.append("[hype-words] x")

        with unittest.mock.patch.object(v, "ROOT", SCRIPT.parents[2]), \
                unittest.mock.patch.object(v, "check_hype_words", one_hit), \
                unittest.mock.patch.object(sys, "argv", [SCRIPT.name, "harness-keeper"]), \
                unittest.mock.patch("sys.stdout"), unittest.mock.patch("sys.stderr"):
            self.assertEqual(v.main(), 1)


if __name__ == "__main__":
    unittest.main()

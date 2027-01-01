#!/usr/bin/env python3
"""validate_plugin_quality.py の決定的ロジックに対する回帰テスト.

**なぜこのファイルがあるか（v2.63.1 の失敗から）**

SSoT pin 機構は「消費サイトの pin」と「正本の実ハッシュ」を突合するが、
**pin の初期値も同じ `_slice_section` で生成する**。つまり切り出しが壊れていても
pin と検証が自己整合し、全 pin が `ok` に見える。実際 v2.63.1 の初稿では
`_slice_section` がフェンス付きコードブロックを認識せず、bash 片のコメント行
（`# ...`）を見出しと誤検出して節を途中で打ち切っていた
（`orchestration-measurement.md ## 16` は 156 行中 85 行しかハッシュされず、
両 SKILL の payload 契約の 46% が無保護だった）にもかかわらず、
実リポジトリに対する検証は 14 pin すべて pass していた。

したがってこのテストの要件は「実装を実装で確かめない」こと:
**期待値は `_slice_section` を呼ばずにテスト側で独立に構築する**
（`test_digest_matches_independently_computed_expectation` がその核）。

実行:
  python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import importlib.util
import sys
import tempfile
import textwrap
import os
import subprocess
import unittest
import unittest.mock
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "validate_plugin_quality.py"
Q = '"' * 3   # fixture 内に docstring を書くための三重引用符（入れ子を避ける）


def _load_module():
    spec = importlib.util.spec_from_file_location("_vpq_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


v = _load_module()


def _write(root: Path, rel: str, body: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(body).lstrip("\n"), encoding="utf-8")
    return path


class IterUnfencedLinesTest(unittest.TestCase):
    """フェンスの外の行の取り出し（`_iter_unfenced_lines`）."""

    def _indexes(self, *lines: str) -> list[int]:
        return [i for i, _ in v._iter_unfenced_lines(list(lines))]

    def test_inline_code_at_line_start_does_not_open_a_fence(self):
        for inline in (
            "```x``` は行内コード",
            "``` `<file>.md ## <見出し>` ``` 形式の参照",
            "  ```x```",
            "````x```` は行内コード",
        ):
            with self.subTest(inline=inline):
                self.assertEqual(self._indexes("前", inline, "後ろ"), [0, 1, 2])

    def test_real_fence_after_inline_code_is_still_tracked(self):
        self.assertEqual(
            self._indexes("```x``` は行内コード", "```bash", "# 中", "```", "後ろ"), [0, 4]
        )

    def test_tilde_fence_with_backtick_in_info_string_still_opens(self):
        self.assertEqual(self._indexes("~~~ `x`", "# 中", "~~~", "後ろ"), [3])


class SliceSectionTest(unittest.TestCase):
    """節の切り出し（`_slice_section`）."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_fenced_bash_comment_is_not_a_heading(self):
        """フェンス内の `# ...` で節が打ち切られない（v2.63.1 の実バグの回帰テスト）."""
        doc = _write(
            self.root,
            "canon.md",
            """
            # Title

            ## 5. reviewer 起動

            前半の説明。

            ```bash
            # ローカルに同名ブランチが無い場合があるので origin 側を先に試す
            git show "origin/$BASE:$FILE"
            ```

            後半の説明（フェンスより後ろ）。

            ## 8. 次の節

            ここは含まれない。
            """,
        )
        section = v._slice_section(doc, "5")
        self.assertIn("前半の説明。", section)
        self.assertIn("後半の説明（フェンスより後ろ）。", section)
        self.assertNotIn("ここは含まれない。", section)

    def test_tilde_fence_is_also_tracked(self):
        doc = _write(
            self.root,
            "canon.md",
            """
            ## 1. 節

            ~~~sh
            # コメント
            ~~~

            末尾。

            ## 2. 次
            """,
        )
        self.assertIn("末尾。", v._slice_section(doc, "1"))

    def test_longer_fence_is_not_closed_by_shorter_one(self):
        """````  で開いたフェンスは ``` では閉じない（ネストしたコードブロックの表記）."""
        doc = _write(
            self.root,
            "canon.md",
            """
            ## 1. 節

            ````md
            ```bash
            # 内側のコメント
            ```
            ````

            末尾。

            ## 2. 次
            """,
        )
        section = v._slice_section(doc, "1")
        self.assertIn("末尾。", section)
        self.assertNotIn("## 2.", section)

    def test_anchor_requires_a_delimiter_after_it(self):
        """anchor `1` が `13.` に当たらない（前方一致の暴発防止）."""
        doc = _write(
            self.root,
            "canon.md",
            """
            ## 13. 先に出てくる節

            thirteen

            ## 1. 本命の節

            one
            """,
        )
        section = v._slice_section(doc, "1")
        self.assertIn("one", section)
        self.assertNotIn("thirteen", section)

    def test_sibling_subsection_is_not_included(self):
        """`#8` は同レベルの `## 8.5` を含まない（仕様。含めたいなら別 pin）."""
        doc = _write(
            self.root,
            "canon.md",
            """
            ## 8. 本体

            eight

            ## 8.5. 兄弟

            eight-and-a-half
            """,
        )
        self.assertNotIn("eight-and-a-half", v._slice_section(doc, "8"))
        self.assertIn("eight-and-a-half", v._slice_section(doc, "8.5"))

    def test_nested_deeper_heading_stays_inside(self):
        """より深いレベルの見出しは節の内側に留まる."""
        doc = _write(
            self.root,
            "canon.md",
            """
            ## 7. 本体

            seven

            ### 7.1 子

            child

            ## 8. 次
            """,
        )
        section = v._slice_section(doc, "7")
        self.assertIn("child", section)
        self.assertNotIn("## 8.", section)

    def test_anchor_does_not_stick_to_a_deeper_sibling(self):
        """`## 8.` が無い文書で anchor `8` が `## 8.5.` へ黙って吸着しない.

        吸着すると `#8` と `#8.5` が同一節をハッシュし, 打ち直しで「pin は ok なのに
        `## 8.` 本体は無保護」が恒久化する（v2.63.1 と同型の自己整合の盲点）.
        """
        doc = _write(
            self.root,
            "canon.md",
            """
            ## 2. two

            two

            ## 8.5. 兄弟だけがある

            eight-and-a-half
            """,
        )
        self.assertIsNone(v._slice_section(doc, "8"))
        self.assertIn("eight-and-a-half", v._slice_section(doc, "8.5"))

    def test_ambiguous_anchor_returns_none(self):
        """同一 anchor に一致する見出しが 2 件あれば, 先頭を黙って採らず None を返す."""
        doc = _write(
            self.root,
            "canon.md",
            """
            ## 3.5. 対象の節

            first

            ## 3.5. 同名の節

            second
            """,
        )
        self.assertIsNone(v._slice_section(doc, "3.5"))

    def test_anchor_none_returns_whole_file(self):
        doc = _write(self.root, "canon.md", "# A\n\nbody\n\n## B\n\nmore\n")
        section = v._slice_section(doc, None)
        self.assertIn("body", section)
        self.assertIn("more", section)

    def test_unknown_anchor_returns_none(self):
        doc = _write(self.root, "canon.md", "## 1. あ\n\nx\n")
        self.assertIsNone(v._slice_section(doc, "99"))


class FullWidthParenAnchorTest(unittest.TestCase):
    """全角括弧 `（` も前方一致の区切りにする（GitHub issue #538）.

    `（Step 6 / …）` や行内コードを括弧書きに含む見出しは, anchor に空白を書けず行内コードも
    pin の走査で消えるため, 括弧の前で切った anchor でしか引けない. 期待値はテスト側で組む.
    """

    CANON = textwrap.dedent(
        """\
        # 正本

        ## 精読の解説（Step 6 / 読み合わせ）

        解説の冒頭。

        ### 置き場所

        置き場所の本文。

        ## 読み合わせの締め（Step 7）

        締めの本文。

        ### 読み合わせの締め

        同じ文言の子。

        ## 精読の解説書

        別の節。
        """
    )

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self._orig_root = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig_root))
        self.canon = _write(self.root, "canon.md", self.CANON)

    def test_anchor_before_full_width_paren_slices_the_section(self):
        expected_section = "\n".join(
            ["## 精読の解説（Step 6 / 読み合わせ）", "", "解説の冒頭。", "", "### 置き場所", "", "置き場所の本文。"]
        )
        self.assertEqual(v._slice_section(self.canon, "精読の解説"), expected_section)

    def test_pin_with_paren_anchor_is_checked_against_an_independent_digest(self):
        section = "## 精読の解説（Step 6 / 読み合わせ）\n\n解説の冒頭。\n\n### 置き場所\n\n置き場所の本文。"
        digest = hashlib.sha256(section.encode("utf-8")).hexdigest()[: v.SSOT_PIN_LEN]
        _write(self.root, "consumer.md", f"# 消費サイト\n\n<!-- SSOT: canon.md#精読の解説 @{digest} -->\n")
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertEqual(errors, [])

    def test_text_continuing_without_a_delimiter_does_not_match(self):
        """`精読の解説` は `精読の解説書` に当たらない（括弧の前で切れていない）."""
        self.assertFalse(v._anchor_matches("精読の解説", "精読の解説書"))
        self.assertEqual(v._anchor_hit_count(self.canon, "精読の解説"), 1)

    def test_same_text_child_heading_makes_the_paren_anchor_ambiguous(self):
        """括弧の前で切った anchor が同じ文言の見出しにも当たれば曖昧として扱う（先頭を黙って採らない）."""
        self.assertEqual(v._anchor_hit_count(self.canon, "読み合わせの締め"), 2)
        self.assertIsNone(v._slice_section(self.canon, "読み合わせの締め"))
        _write(self.root, "consumer.md", "# 消費サイト\n\n<!-- SSOT: canon.md#読み合わせの締め @00000000 -->\n")
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertEqual(len(errors), 1)
        self.assertIn("見出し 2 件に一致（曖昧）", errors[0])

    def test_section_contains_uses_the_same_rule(self):
        """split-skill-pin の包含判定も同じ区切りで外側の節を引く."""
        self.assertTrue(v._section_contains(self.canon, "精読の解説", "置き場所"))
        self.assertFalse(v._section_contains(self.canon, "精読の解説書", "置き場所"))

    def test_digit_after_the_paren_is_still_excluded(self):
        """数字の除外は区切りの種類によらない（`8` が `8（…` の続きの番号に吸着しない規則と同じ扱い）."""
        self.assertFalse(v._anchor_matches("8", "8（2）補足"))
        self.assertTrue(v._anchor_matches("8", "8（補足）"))


class NormalizeSectionTest(unittest.TestCase):
    def test_absorbs_trailing_whitespace_and_edge_blank_lines(self):
        self.assertEqual(
            v._normalize_section("\n\n  a  \nb\t\n\n\n"),
            v._normalize_section("  a\nb"),
        )

    def test_does_not_absorb_interior_blank_lines(self):
        self.assertNotEqual(v._normalize_section("a\n\nb"), v._normalize_section("a\nb"))


class PinRegexTest(unittest.TestCase):
    def test_parses_with_and_without_anchor(self):
        m = v.SSOT_PIN_RE.search("<!-- SSOT: a/b.md#3.5 @deadbeef -->")
        self.assertEqual((m.group("path"), m.group("anchor"), m.group("hash")), ("a/b.md", "3.5", "deadbeef"))
        m = v.SSOT_PIN_RE.search("<!-- SSOT: a/b.md @deadbeef -->")
        self.assertEqual((m.group("path"), m.group("anchor")), ("a/b.md", None))

    def test_does_not_match_documentation_placeholder(self):
        """doc が書式を説明する `@<hash8>` を pin として拾わない."""
        self.assertIsNone(v.SSOT_PIN_RE.search("`<!-- SSOT: <path>#<anchor> @<hash8> -->` を置く"))


class CheckSsotPinsTest(unittest.TestCase):
    """pin 突合の end-to-end（`ROOT` を一時ディレクトリへ差し替える）."""

    CANON = """
        # 正本

        ## 3.5. 対象の節

        本文の前半。

        ```bash
        # フェンス内のコメント
        echo hi
        ```

        本文の後半。

        ## 4. 別の節

        無関係。
        """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self._orig_root = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig_root))
        self.canon = _write(self.root, "canon.md", self.CANON)

    def _consumer(self, pin_hash: str, anchor: str = "#3.5", canon: str = "canon.md") -> Path:
        return _write(self.root, "consumer.md", f"# 消費サイト\n\n<!-- SSOT: {canon}{anchor} @{pin_hash} -->\n")

    def test_digest_matches_independently_computed_expectation(self):
        """期待ハッシュを `_slice_section` を使わずに構築する.

        生成と検証が同じ関数を共有する自己整合の盲点（v2.63.1）を塞ぐ要のテスト。
        ここだけは実装の出力を期待値にしないこと。
        """
        expected_section = "\n".join(
            [
                "## 3.5. 対象の節",
                "",
                "本文の前半。",
                "",
                "```bash",
                "# フェンス内のコメント",
                "echo hi",
                "```",
                "",
                "本文の後半。",
            ]
        )
        expected = hashlib.sha256(expected_section.encode("utf-8")).hexdigest()[: v.SSOT_PIN_LEN]
        self.assertEqual(v._canonical_digest(self.canon, "3.5"), expected)

    def test_matching_pin_produces_no_error(self):
        self._consumer(v._canonical_digest(self.canon, "3.5"))
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertEqual(errors, [])

    def test_stale_pin_is_reported(self):
        self._consumer("00000000")
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertEqual(len(errors), 1)
        self.assertIn("[ssot-pin]", errors[0])

    def test_edit_after_fenced_block_is_detected(self):
        """フェンスより後ろの編集が pin を発火させる（無保護区間を作らない）."""
        self._consumer(v._canonical_digest(self.canon, "3.5"))
        self.canon.write_text(self.canon.read_text().replace("本文の後半。", "本文の後半（改）。"), encoding="utf-8")
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertEqual(len(errors), 1)

    def test_edit_in_unrelated_section_is_not_detected(self):
        """節単位のスコープ: 無関係な節の編集では発火しない."""
        self._consumer(v._canonical_digest(self.canon, "3.5"))
        self.canon.write_text(self.canon.read_text().replace("無関係。", "無関係（改）。"), encoding="utf-8")
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertEqual(errors, [])

    def test_missing_canonical_is_reported(self):
        self._consumer("00000000", canon="nope.md")
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertIn("canonical missing", errors[0])

    def test_non_md_canonical_is_reported(self):
        _write(self.root, "lib.sh", "echo hi\n")
        self._consumer("00000000", anchor="", canon="lib.sh")
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertIn("md のみ対応", errors[0])

    def test_self_reference_is_reported(self):
        _write(self.root, "consumer.md", "# c\n\n<!-- SSOT: consumer.md#1 @00000000 -->\n")
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertIn("自己参照", errors[0])

    def test_unknown_anchor_is_reported(self):
        self._consumer("00000000", anchor="#99")
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertIn("見つからない", errors[0])

    def test_a_pin_inside_a_nested_checkout_is_ignored(self):
        """`.claude/worktrees/` の別セッションの pin は本体の正本と突き合わせず, 打ち直しでも触らない.

        直下の入れ子（`wt/`）と `.git` の中も同じく見ない.
        """
        nested = self.root / ".claude" / "worktrees" / "other"
        _write(nested, ".git", "gitdir: /elsewhere\n")
        _write(self.root / "wt", ".git", "gitdir: /elsewhere\n")
        body = "# 消費サイト\n\n<!-- SSOT: canon.md#3.5 @00000000 -->\n"
        consumer = _write(nested, "consumer.md", body)
        _write(self.root / "wt", "consumer.md", body)
        _write(self.root / ".git", "notes.md", body)
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertEqual(errors, [])
        v.check_ssot_pins(errors, update=True)
        self.assertEqual(consumer.read_text(encoding="utf-8"), body, "別セッションのファイルを書き換えた")
        # 対照: 同じ pin を本体側に置けば検出される（入れ子の判定が何でも黙らせているのではない）
        self._consumer("00000000")
        v.check_ssot_pins(errors)
        self.assertEqual(len(errors), 1, errors)

    def test_whole_file_pin_of_a_pinning_canonical_is_reported(self):
        """全ファイル pin の正本が自身も pin を持つと打ち直しが収束しないので error."""
        _write(self.root, "a.md", "# a\n\n<!-- SSOT: b.md#1 @00000000 -->\n")
        _write(self.root, "b.md", "# b\n\n<!-- SSOT: a.md @00000000 -->\n\n## 1. x\n\ny\n")
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertTrue(any("収束しない" in e for e in errors), errors)

    def test_pin_in_a_fenced_block_is_not_collected(self):
        """解説のコードブロックに書いた記法例は「生きた pin」にならない.

        収集がフェンスを見ないと, 具体的なハッシュ入りの例を doc に 1 つ書いた瞬間に
        repo 全体が 3 経路で落ち, `--update-ssot-pins` が解説文のハッシュを書き換える.
        """
        _write(
            self.root,
            "consumer.md",
            """
            # 消費サイト

            ```md
            <!-- SSOT: canon.md#3.5 @00000000 -->
            ```
            """,
        )
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertEqual(errors, [])

    def test_pin_in_inline_code_is_not_collected(self):
        """行内コード片の記法説明（CLAUDE.md / ADR の書式例）も収集しない."""
        _write(self.root, "consumer.md", "# c\n\n`<!-- SSOT: canon.md#3.5 @00000000 -->` を置く\n")
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertEqual(errors, [])

    def test_pin_outside_fence_is_still_collected(self):
        """フェンス除外が「全部拾わない」に倒れていないことの対（negative の相方）."""
        self._consumer("00000000")
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertEqual(len(errors), 1)

    def test_malformed_pin_is_reported(self):
        """記法を外した pin を「pin ではない」と黙って捨てない（無警告の無効化を作らない）."""
        for bad in ("DEADBEEF", "TBD", "<hash8>"):
            with self.subTest(hash=bad):
                self._consumer(bad)
                errors: list[str] = []
                v.check_ssot_pins(errors)
                self.assertEqual(len(errors), 1, errors)
                self.assertIn("記法が不正", errors[0])

    def test_pin_inside_the_pinned_section_is_reported(self):
        """anchor 付きでも, pin した節が pin を含めば収束しないので error.

        「pin はそれが効く節の直上に置く」という自然な整理で踏む（旧ガードは
        anchor 省略時にしか掛かっておらず, 現行 pin が無事なのは配置の慣習のおかげだった）.
        """
        _write(self.root, "a.md", "# a\n\n## 1. 節\n\n<!-- SSOT: b.md#1 @00000000 -->\n\nx\n")
        _write(self.root, "b.md", "# b\n\n## 1. 節\n\n<!-- SSOT: a.md#1 @00000000 -->\n\ny\n")
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertTrue(all("収束しない" in e for e in errors), errors)
        self.assertEqual(len(errors), 2, errors)

    def test_pin_in_a_nested_directory_is_collected(self):
        """走査はサブディレクトリまで再帰する（実 pin は全件サブディレクトリにある）.

        `rglob` → `glob` の 1 文字改変で pin 機構が 3 経路とも沈黙するが,
        消費サイトを ROOT 直下にしか置かない fixture ではこの改変が素通りする.
        """
        _write(self.root, "nested/deep/consumer.md", "# c\n\n<!-- SSOT: canon.md#3.5 @00000000 -->\n")
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("nested/deep/consumer.md", errors[0])

    def test_update_rewrites_every_pin_in_a_file(self):
        """1 ファイルに複数 pin がある実形状（実 repo は最大 5 pin/ファイル）を打ち直す."""
        consumer = _write(
            self.root,
            "consumer.md",
            """
            # 消費サイト

            <!-- SSOT: canon.md#3.5 @00000000 -->
            <!-- SSOT: canon.md#4 @00000000 -->
            """,
        )
        updated = v.check_ssot_pins([], update=True)
        self.assertEqual(updated, 2)
        body = consumer.read_text()
        self.assertIn(v._canonical_digest(self.canon, "3.5"), body)
        self.assertIn(v._canonical_digest(self.canon, "4"), body)
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertEqual(errors, [])

    def test_update_rewrites_pin_and_converges(self):
        consumer = self._consumer("00000000")
        updated = v.check_ssot_pins([], update=True)
        self.assertEqual(updated, 1)
        self.assertIn(v._canonical_digest(self.canon, "3.5"), consumer.read_text())
        errors: list[str] = []
        v.check_ssot_pins(errors)
        self.assertEqual(errors, [])

    def test_update_still_reports_broken_pins(self):
        """打ち直し経路でも壊れた pin を握り潰さない（v2.63.1 の初稿は捨てていた）."""
        self._consumer("00000000", anchor="#99")
        errors: list[str] = []
        v.check_ssot_pins(errors, update=True)
        self.assertEqual(len(errors), 1)




class CheckSchemaMarkersSyncTest(unittest.TestCase):
    """版マーカー定数の script <-> doc 突合（GitHub issue #134）.

    **期待値をテスト側で独立に構築する**（.claude/rules/tests.md「検証機構の期待値をその機構自身で
    生成すると、壊れていても全件 pass する」）。fixture の script / doc はどちらも
    下の `MARKERS` リテラルから組み立て、実装のパーサは一切通さない。
    """

    # 唯一の真値。script fixture も doc fixture もここから機械的に生成する
    MARKERS = {
        ("pre_adjust_counts", "schema"): 2,
        ("adversarial_verify", "calibration_schema"): 2,
        ("adversarial_verify", "gate_schema"): 3,
        ("meta_reviewer", "gate_schema"): 3,
    }

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self._orig = (v.ROOT, v.SCHEMA_MARKERS_SCRIPT, v.SCHEMA_MARKERS_DOC, v.SCHEMA_MARKERS_PLUGIN)
        v.ROOT = self.root
        v.SCHEMA_MARKERS_SCRIPT = self.root / "publish.sh"
        v.SCHEMA_MARKERS_DOC = self.root / "doc.md"
        v.SCHEMA_MARKERS_PLUGIN = self.root / "plugin.json"
        # skip の判定は「プラグインが在るか」なので, 既定では在る状態にしておく
        v.SCHEMA_MARKERS_PLUGIN.write_text("{}", encoding="utf-8")

        def _restore() -> None:
            (v.ROOT, v.SCHEMA_MARKERS_SCRIPT, v.SCHEMA_MARKERS_DOC,
             v.SCHEMA_MARKERS_PLUGIN) = self._orig

        self.addCleanup(_restore)

    def _write_script(self, markers: dict[tuple[str, str], int]) -> None:
        """実スクリプトと同じ形（heredoc python ブロック内の dict）で書き出す."""
        by_field: dict[str, dict[str, int]] = {}
        for (field, key), value in markers.items():
            by_field.setdefault(field, {})[key] = value
        body = "\n".join(
            '    "%s": {%s},' % (f, ", ".join('"%s": %d' % kv for kv in m.items()))
            for f, m in by_field.items()
        )
        v.SCHEMA_MARKERS_SCRIPT.write_text(
            "#!/usr/bin/env bash\n"
            "python3 - <<'PY'\n"
            "# 版マーカー（定数）の注入\n"
            "SCHEMA_MARKERS = {\n" + body + "\n}\n"
            "PY\n",
            encoding="utf-8",
        )

    # 実データ相当のノイズ. **対象節の「中」に置く** — 実ファイルの anchor 節は次の
    # 同レベル以上の見出しまで（実測 193 行）に及び, `## 16` は payload 契約の本体なので
    # 非対象テーブルが同一節内に実在する. 節の「外」に置く fixture では,
    # 実際に効いている防御（テーブルブロック限定 + 行書式の厳格さ）を一度も通らない.
    IN_SECTION_NOISE = (
        "\n"
        "| フィールド | 内容 |\n|---|---|\n"
        "| `diff_digest` | diff 全文の cksum |\n"
        "\n"
        "| `schema` | 算出方法 | 粒度 |\n|---|---|---|\n"
        "| `1`（v2.44.0〜） | reviewer が列挙した指摘のみ | 統合・dedup 後 |\n"
    )

    # **対象テーブルの中**に置く非マーカー行（バッククォート無し × 3 列目が数値）。
    # テーブルブロック限定は「ブロックの外」を守るだけなので, **行書式の厳格さ**を試すには
    # ブロックの中にノイズが要る。これが無いとバッククォート要求を外す変異を検知できない
    IN_TABLE_NOISE = "\n| 備考 | 旧ゲート | 2 |"

    def _write_doc(
        self,
        markers: dict[tuple[str, str], int],
        anchor: str = "版マーカーの現行値",
        trailing_rows: str = "",
        noise: bool = True,
    ) -> None:
        rows = "\n".join("| `%s` | `%s` | %d |" % (f, k, val) for (f, k), val in markers.items())
        v.SCHEMA_MARKERS_DOC.write_text(
            "# 計測\n\n"
            "## 16. payload 契約\n\n"
            "本文。\n\n"
            f"### {anchor}\n\n"
            "| payload フィールド | 版マーカー | 現行値 |\n|---|---|---|\n"
            + rows + (self.IN_TABLE_NOISE if noise else "") + trailing_rows + "\n\n"
            "- 注記。\n"
            + (self.IN_SECTION_NOISE if noise else "") +
            "\n### 別の節\n\n"
            "| payload フィールド | 版マーカー | 現行値 |\n|---|---|---|\n"
            "| `無関係` | `dummy` | 99 |\n",
            encoding="utf-8",
        )

    def test_matching_values_produce_no_error(self):
        """ノイズ無しの最小 doc での baseline（ノイズ耐性は別テストが見る）."""
        self._write_script(self.MARKERS)
        self._write_doc(self.MARKERS, noise=False)
        errors: list[str] = []
        v.check_schema_markers_sync(errors)
        self.assertEqual(errors, [])

    def test_value_drift_is_reported(self):
        drifted = dict(self.MARKERS)
        drifted[("meta_reviewer", "gate_schema")] = 4     # doc だけ据え置き
        self._write_script(drifted)
        self._write_doc(self.MARKERS)
        errors: list[str] = []
        v.check_schema_markers_sync(errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("meta_reviewer.gate_schema", errors[0])
        self.assertIn("script=4", errors[0])
        self.assertIn("doc=3", errors[0])

    def test_marker_missing_from_doc_is_reported(self):
        partial = {k: val for k, val in self.MARKERS.items() if k != ("adversarial_verify", "gate_schema")}
        self._write_script(self.MARKERS)
        self._write_doc(partial)
        errors: list[str] = []
        v.check_schema_markers_sync(errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("adversarial_verify.gate_schema", errors[0])
        self.assertIn("doc の表に無い", errors[0])

    def test_marker_only_in_doc_is_reported(self):
        partial = {k: val for k, val in self.MARKERS.items() if k != ("pre_adjust_counts", "schema")}
        self._write_script(partial)
        self._write_doc(self.MARKERS)
        errors: list[str] = []
        v.check_schema_markers_sync(errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("pre_adjust_counts.schema", errors[0])
        self.assertIn("SCHEMA_MARKERS に無い", errors[0])

    def test_noise_tables_in_the_same_section_are_not_read(self):
        """**同一節内の非対象テーブルを拾わないこと**（実データのレイアウト）.

        `_write_doc` は対象表の後ろに 2 列表と「3 列目が非数値」の表を置く.
        テーブルブロック限定 + 行書式の厳格さのどちらかを緩めるとここが落ちる.
        """
        self._write_script(self.MARKERS)
        self._write_doc(self.MARKERS)          # 既定でノイズ入り
        errors: list[str] = []
        v.check_schema_markers_sync(errors)
        self.assertEqual(errors, [])

    def test_a_later_row_in_the_section_does_not_override(self):
        """**節の後方に同型行を足しても正本を上書きしないこと**.

        節全体に findall を掛けていた版は dict の後勝ちで `3` が `2` に化けた（実測）.
        対象表の外に置いた行は「拾わない」のが正しい挙動なので errors は空.
        """
        self._write_script(self.MARKERS)
        self._write_doc(self.MARKERS)
        doc = v.SCHEMA_MARKERS_DOC.read_text(encoding="utf-8")
        # **対象節の中・最初のテーブルブロックの外**に置く（節末尾に足すのと同じ位置）。
        # ファイル末尾に足すと「別の節」に入ってしまい, 節境界だけを見るテストに退化する
        assert "\n### 別の節" in doc
        doc = doc.replace("\n### 別の節", "\n| `meta_reviewer` | `gate_schema` | 2 |\n\n### 別の節", 1)
        v.SCHEMA_MARKERS_DOC.write_text(doc, encoding="utf-8")
        errors: list[str] = []
        v.check_schema_markers_sync(errors)
        self.assertEqual(errors, [])

    def test_duplicate_row_in_the_table_is_reported(self):
        """**対象表の中の重複は後勝ちで黙らせない**（どちらが正本か決められない）."""
        self._write_script(self.MARKERS)
        self._write_doc(self.MARKERS, trailing_rows="\n| `meta_reviewer` | `gate_schema` | 2 |")
        errors: list[str] = []
        v.check_schema_markers_sync(errors)
        self.assertTrue(any("重複" in e and "meta_reviewer.gate_schema" in e for e in errors), errors)

    def test_one_sided_missing_file_is_reported(self):
        """**片方だけ欠けているのは error**（リネームで保護が無言で外れるのを防ぐ）."""
        self._write_script(self.MARKERS)
        self._write_doc(self.MARKERS)
        v.SCHEMA_MARKERS_SCRIPT.unlink()
        errors: list[str] = []
        v.check_schema_markers_sync(errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("突合対象が見つからない", errors[0])

    def test_bool_value_is_rejected(self):
        """`isinstance(True, int)` は真なので, bool を通すと `True == 1` で一致扱いになる."""
        self._write_doc(self.MARKERS)
        v.SCHEMA_MARKERS_SCRIPT.write_text(
            "python3 - <<'PY'\nSCHEMA_MARKERS = {\n    \"pre_adjust_counts\": {\"schema\": True},\n}\nPY\n",
            encoding="utf-8",
        )
        errors: list[str] = []
        v.check_schema_markers_sync(errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("整数ではない", errors[0])

    def test_unreadable_dict_is_reported(self):
        v.SCHEMA_MARKERS_SCRIPT.write_text("#!/usr/bin/env bash\necho no markers here\n", encoding="utf-8")
        self._write_doc(self.MARKERS)
        errors: list[str] = []
        v.check_schema_markers_sync(errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("SCHEMA_MARKERS を読めない", errors[0])

    def test_missing_doc_section_is_reported(self):
        self._write_script(self.MARKERS)
        self._write_doc(self.MARKERS, anchor="別名の節")
        errors: list[str] = []
        v.check_schema_markers_sync(errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("節が無い", errors[0])

    def test_missing_plugin_is_skipped(self):
        """**黙るのはプラグインごと無いときだけ**（code-review を消した repo で誤爆させない）."""
        v.SCHEMA_MARKERS_PLUGIN.unlink()
        errors: list[str] = []
        v.check_schema_markers_sync(errors)
        self.assertEqual(errors, [])


class TestDiscoveryTest(unittest.TestCase):
    """**このファイルのテストが全部収集されているか**を自分で確かめる.

    `if __name__ == "__main__": unittest.main()` より後ろにクラスを足すと,
    `unittest.main()` が `sys.exit()` するため後続のクラス定義自体が評価されず,
    **直接実行だけ静かに件数が減る**（実測: discover 41 件 / 直接実行 33 件で
    どちらも `OK`）. 強制経路（CI）は discover なので
    実害は出ないが, 「OK が出るのに走っていない」はこのファイルが存在する理由そのもの.
    """

    def test_every_testcase_in_this_module_is_collected(self):
        import __main__  # noqa: F401  （直接実行時のモジュール差異を吸収する意図はない）

        module = sys.modules[__name__]
        defined = {
            name
            for name, obj in vars(module).items()
            if isinstance(obj, type) and issubclass(obj, unittest.TestCase)
        }
        collected = {
            type(t).__name__
            for t in unittest.defaultTestLoader.loadTestsFromModule(module)._tests
            for t in getattr(t, "_tests", [t])
        }
        self.assertEqual(defined - collected, set(), "収集されていない TestCase がある")


class DocStructureTest(unittest.TestCase):
    """番号見出しの重複と blockquote 分断（doc lint）.

    どちらも**実際にセルフレビューをすり抜けた / agent 8 体を要した**型なので,
    「lint が見つけるべきものを agent に探させない」の実装として入れた.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))
        self.plugin = self.root / "demo"
        (self.plugin / "references").mkdir(parents=True)

    def _doc(self, body: str) -> None:
        _write(self.plugin / "references", "guide.md", body)

    def test_clean_doc_produces_no_error(self):
        self._doc("""
            # ガイド

            ## 1. 最初

            > 引用の 1 段落目。
            >
            > 2 段落目。

            ## 2. 次
            """)
        errors: list[str] = []
        v.check_doc_structure(self.plugin, errors)
        self.assertEqual(errors, [])

    def test_duplicate_numbered_heading_is_reported(self):
        self._doc("""
            # ガイド

            ## 5. これ

            ## 4. あれ

            ## 5. 重複
            """)
        errors: list[str] = []
        v.check_doc_structure(self.plugin, errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("番号見出し `5` が重複", errors[0])

    def test_orphan_blockquote_line_is_reported(self):
        self._doc("""
            # ガイド

            ## 1. これ

            > 引用。
            >

            通常の段落。
            """)
        errors: list[str] = []
        v.check_doc_structure(self.plugin, errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("孤立した `>` 行", errors[0])

    def test_skill_md_is_also_scanned(self):
        """**`*/skills/*/SKILL.md` 経路**（glob からこちらを落としても気づけない状態にしない）."""
        (self.plugin / "skills" / "demo").mkdir(parents=True)
        _write(self.plugin / "skills" / "demo", "SKILL.md", """
            # スキル

            ## 3. これ

            ## 3. 重複
            """)
        errors: list[str] = []
        v.check_doc_structure(self.plugin, errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("SKILL.md", errors[0])

    def test_orphan_is_found_even_when_the_section_ends_with_a_quote(self):
        """探索は**最初の非空行で打ち切る**（打ち切りを外すと節末尾の引用に吸われて見逃す）."""
        self._doc("""
            # ガイド

            ## 1. これ

            > 引用の途中。
            >

            通常の段落（ここで分断されている）。

            > 別の引用が節末尾にある。
            """)
        errors: list[str] = []
        v.check_doc_structure(self.plugin, errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("孤立した `>` 行", errors[0])

    def test_quote_ending_before_a_heading_is_not_reported(self):
        """**節末尾で引用が終わるのは正常**（探索が節境界を越えると誤検知になる）."""
        self._doc("""
            # ガイド

            ## 1. これ

            > 引用。
            >

            ## 2. 次の節
            """)
        errors: list[str] = []
        v.check_doc_structure(self.plugin, errors)
        self.assertEqual(errors, [])

    def test_fenced_block_is_not_scanned(self):
        """**フェンス内の `##` と `>` は見出しでも引用でもない**（誤検知の主因）."""
        self._doc("""
            # ガイド

            ## 1. これ

            ```markdown
            ## 1. フェンス内の同番号
            > 引用の例
            >
            ```

            本文。
            """)
        errors: list[str] = []
        v.check_doc_structure(self.plugin, errors)
        self.assertEqual(errors, [])


class TestFileLintTest(unittest.TestCase):
    """テストファイル自身の lint（収集漏れ / 本体重複）."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))
        (self.root / "tests").mkdir()

    def _test_file(self, body: str) -> None:
        _write(self.root / "tests", "test_demo.py", body)

    def test_class_before_main_is_fine(self):
        self._test_file("""
            import unittest


            class A(unittest.TestCase):
                def test_x(self):
                    self.assertTrue(True)


            if __name__ == "__main__":
                unittest.main()
            """)
        errors: list[str] = []
        v.check_test_collection(errors)
        self.assertEqual(errors, [])

    def test_test_files_in_a_nested_checkout_are_not_collected(self):
        self._test_file("import unittest\n")
        nested = self.root / ".claude" / "worktrees" / "other"
        _write(nested, ".git", "gitdir: /elsewhere\n")
        _write(nested, "tests/test_copy.py", "import unittest\n")
        self.assertEqual(v._test_files(), [self.root / "tests" / "test_demo.py"])

    def test_class_after_main_is_reported(self):
        self._test_file("""
            import unittest


            if __name__ == "__main__":
                unittest.main()


            class Late(unittest.TestCase):
                def test_x(self):
                    self.assertTrue(True)
            """)
        errors: list[str] = []
        v.check_test_collection(errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("`if __name__` より後ろ", errors[0])

    def test_class_with_docstring_and_attributes_is_handled(self):
        """**クラス本体に関数以外がある**実データ形（docstring / 属性）で壊れないこと.

        `isinstance(n, ast.FunctionDef) and n.name.startswith("test")` の `and` を緩めると
        属性ノードで `.name` を触って落ちる。fixture が関数だけだとこの変異が生き残る。
        """
        self._test_file("""
            import unittest


            class A(unittest.TestCase):
                MARKER = {"a": 1}

                def test_one(self):
                    self.assertEqual(1, 1)

                def helper(self):
                    return 2
            """)
        errors: list[str] = []
        v.check_duplicate_test_bodies(errors)
        self.assertEqual(errors, [])

    def test_identical_test_bodies_are_reported(self):
        self._test_file("""
            import unittest


            class A(unittest.TestCase):
                def test_one(self):
                    self.assertEqual(1, 1)

                def test_two(self):
                    # 名前は別のことを主張しているが中身は同じ
                    self.assertEqual(1, 1)
            """)
        errors: list[str] = []
        v.check_duplicate_test_bodies(errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("`A.test_two` の本体が `test_one` と同一", errors[0])

    def test_decorator_difference_is_not_a_duplicate(self):
        """`@patch` 違いは**本体が同じでも独立に失敗しうる**正当なテスト."""
        self._test_file("""
            import unittest
            from unittest.mock import patch


            class A(unittest.TestCase):
                @patch("mod.a")
                def test_one(self, m):
                    self.assertEqual(1, 1)

                @patch("mod.b")
                def test_two(self, m):
                    self.assertEqual(1, 1)
            """)
        errors: list[str] = []
        v.check_duplicate_test_bodies(errors)
        self.assertEqual(errors, [])

    def test_placeholder_pass_bodies_are_not_duplicates(self):
        """`pass` のみのプレースホルダは対象外（3 つあると 2 件目以降が全部誤検知になる）."""
        self._test_file("""
            import unittest


            class A(unittest.TestCase):
                def test_one(self):
                    pass

                def test_two(self):
                    pass

                def test_three(self):
                    pass
            """)
        errors: list[str] = []
        v.check_duplicate_test_bodies(errors)
        self.assertEqual(errors, [])

    def test_docstring_only_difference_is_still_a_duplicate(self):
        """説明だけ違うのは同一とみなす（docstring 剥がしが効いていること）."""
        body = "\n".join([
            "",
            "            import unittest",
            "",
            "",
            "            class A(unittest.TestCase):",
            "                def test_one(self):",
            "                    " + Q + "ある観点。" + Q,
            "                    self.assertEqual(1, 1)",
            "",
            "                def test_two(self):",
            "                    " + Q + "別の観点のつもり。" + Q,
            "                    self.assertEqual(1, 1)",
            "            ",
        ])
        self._test_file(body)
        errors: list[str] = []
        v.check_duplicate_test_bodies(errors)
        self.assertEqual(len(errors), 1, errors)

    def test_different_bodies_are_fine(self):
        self._test_file("""
            import unittest


            class A(unittest.TestCase):
                def test_one(self):
                    self.assertEqual(1, 1)

                def test_two(self):
                    self.assertEqual(2, 2)
            """)
        errors: list[str] = []
        v.check_duplicate_test_bodies(errors)
        self.assertEqual(errors, [])


class VersionPlaceholderTest(unittest.TestCase):
    """`vNEXT` の残存検査.

    **開発中の残存は正常**（bump 前）なので、bump が起きた作業ツリーでだけ鳴ること —
    ここを間違えると毎ターン鳴る warning になり、このリポジトリが繰り返し避けてきた
    「⚠️ が出たときだけ行動する」契約の破壊になる。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))
        self.plugin = self.root / "demo"
        (self.plugin / ".claude-plugin").mkdir(parents=True)
        (self.plugin / "references").mkdir()
        self._head_version = "1.0.0"
        self._orig_head = v._version_at_head
        v._version_at_head = lambda _p: self._head_version
        self.addCleanup(lambda: setattr(v, "_version_at_head", self._orig_head))

    def _plugin_json(self, version: str) -> None:
        (self.plugin / ".claude-plugin" / "plugin.json").write_text(
            json.dumps({"name": "demo", "version": version}), encoding="utf-8")

    def _doc(self, body: str) -> None:
        (self.plugin / "references" / "note.md").write_text(body, encoding="utf-8")

    def test_placeholder_before_bump_is_allowed(self):
        """**bump 前の `vNEXT` は正常**（開発中に毎回鳴らさない）."""
        self._plugin_json("1.0.0")           # HEAD と同じ = 未 bump
        self._doc("この挙動は vNEXT で入った。")
        errors: list[str] = []
        v.check_pending_version_placeholder(self.plugin, errors)
        self.assertEqual(errors, [])

    def test_placeholder_after_bump_is_reported(self):
        self._plugin_json("1.1.0")           # HEAD と違う = bump 済み
        self._doc("この挙動は vNEXT で入った。")
        errors: list[str] = []
        v.check_pending_version_placeholder(self.plugin, errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("vNEXT", errors[0])
        self.assertIn("note.md", errors[0])

    def test_resolved_placeholder_after_bump_is_clean(self):
        self._plugin_json("1.1.0")
        self._doc("この挙動は v1.1.0 で入った。")
        errors: list[str] = []
        v.check_pending_version_placeholder(self.plugin, errors)
        self.assertEqual(errors, [])

    def test_unknown_head_version_is_skipped(self):
        """HEAD に無い（新規プラグイン）回は判定しない."""
        v._version_at_head = lambda _p: None
        self._plugin_json("0.1.0")
        self._doc("vNEXT")
        errors: list[str] = []
        v.check_pending_version_placeholder(self.plugin, errors)
        self.assertEqual(errors, [])

    def test_placeholder_in_inline_code_is_not_reported(self):
        """**規約そのものを説明する文章は対象外**（`vNEXT` を行内コードで書いた場合）.

        SSoT pin と同じ扱い。これを入れないと「置換も検出も、規約の説明文を壊す」
        （実測: bump が説明文の 7 箇所を実版に書き換えた）。
        """
        self._plugin_json("1.1.0")
        self._doc("\n".join([
            "版ラベルは `vNEXT` と書く（行内コード）。",
            "",
            "```markdown",
            "この挙動は vNEXT で入った   <- フェンス内の記法例",
            "```",
            "",
        ]))
        errors: list[str] = []
        v.check_pending_version_placeholder(self.plugin, errors)
        self.assertEqual(errors, [])

    def test_only_md_sh_py_are_scanned(self):
        """走査対象は md / sh / py（JSON の中の文字列などは見ない）."""
        self._plugin_json("1.1.0")
        (self.plugin / "data.json").write_text('{"note": "vNEXT"}', encoding="utf-8")
        errors: list[str] = []
        v.check_pending_version_placeholder(self.plugin, errors)
        self.assertEqual(errors, [])

class TextAtBaseTest(unittest.TestCase):
    """比較基準時点のファイル内容の取得.

    **`git show` の失敗を空文字として返すと、差分検査が「基準では空だった」と読んで
    全ファイルを『新規追加』扱いする**（鳴りっぱなしか、逆に沈黙しっぱなしになる）。
    不在と取得失敗は None で表現する契約をここで固定する。
    """

    def test_a_tracked_file_comes_back(self):
        self.assertIn("claude-plugins", v.text_at_base(v.ROOT / "CLAUDE.md") or "")

    def test_a_path_absent_from_the_base_is_none(self):
        """空文字ではなく None（`git show` の非ゼロ終了を値として通さない）."""
        self.assertIsNone(v.text_at_base(v.ROOT / "no-such-file-for-tests.md"))


class VersionBaseTest(unittest.TestCase):
    """比較基準の解決（`QUALITY_VERSION_BASE`）.

    **既定が壊れると検査が構造的に no-op になる**（`git show None:...` が必ず失敗し、
    version が読めない → 早期 return → 何も鳴らない）。しかも「エラーが出ない」ので
    壊れていることに気づけない — CI で一度も発火しなかった原因と同じ形。
    """

    SCRIPT = Path(__file__).resolve().parents[1] / "validate_plugin_quality.py"

    def _base_with_env(self, value):
        env = dict(os.environ)
        env.pop("QUALITY_VERSION_BASE", None)
        if value is not None:
            env["QUALITY_VERSION_BASE"] = value
        code = (
            "import importlib.util,sys;"
            f"spec=importlib.util.spec_from_file_location('vq', r'{self.SCRIPT}');"
            "m=importlib.util.module_from_spec(spec);sys.modules['vq']=m;"
            "spec.loader.exec_module(m);print(m.VERSION_BASE)"
        )
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def test_defaults_to_head(self):
        self.assertEqual(self._base_with_env(None), "HEAD")

    def test_empty_env_falls_back_to_head(self):
        """CI が空文字を渡しうる（初回コミットで base が決まらない場合）."""
        self.assertEqual(self._base_with_env(""), "HEAD")

    def test_env_overrides(self):
        self.assertEqual(self._base_with_env("origin/main"), "origin/main")


class HookScriptRefsTest(unittest.TestCase):
    """hooks.json が参照する `.sh` の実在検査（GitHub issue #176）.

    実在しない参照は解決側が黙って落とすので、パスのタイポやスクリプト移動で
    hooks 安全性 / hook 自己判定の検査が**無言で対象ゼロ**になる（hook は配布された
    ままで検査だけ消える）。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))
        self.plugin = self.root / "demo"
        (self.plugin / "hooks" / "scripts").mkdir(parents=True)

    def _hooks_json(self, script_ref: str) -> None:
        _write(self.plugin, "hooks/hooks.json", json.dumps({
            "hooks": {"SessionStart": [{"hooks": [
                {"type": "command", "command": "bash", "args": [script_ref]}]}]}}))

    def _script(self, rel: str) -> None:
        _write(self.plugin, rel, "#!/usr/bin/env bash\nsource lib/safe-hook.sh\n")

    def test_an_existing_reference_is_accepted(self):
        self._hooks_json("${CLAUDE_PLUGIN_ROOT}/hooks/scripts/ok.sh")
        self._script("hooks/scripts/ok.sh")
        errors: list[str] = []
        v.check_hook_script_refs(self.plugin, errors)
        self.assertEqual(errors, [])

    def test_a_missing_reference_is_an_error(self):
        self._hooks_json("${CLAUDE_PLUGIN_ROOT}/hooks/scripts/gone.sh")
        errors: list[str] = []
        v.check_hook_script_refs(self.plugin, errors)
        self.assertEqual(len(errors), 1, "実在しない参照を黙って落としている")
        self.assertIn("gone.sh", errors[0])

    def test_a_renamed_script_is_caught(self):
        """スクリプトを改名すると宣言だけが残る（この型が検査を無言で消す）."""
        self._hooks_json("${CLAUDE_PLUGIN_ROOT}/hooks/scripts/old-name.sh")
        self._script("hooks/scripts/new-name.sh")
        errors: list[str] = []
        v.check_hook_script_refs(self.plugin, errors)
        self.assertEqual(len(errors), 1)
        self.assertIn("old-name.sh", errors[0])

    def test_the_legacy_command_form_is_also_checked(self):
        """`command: "bash <path>"` の旧記法も対象（新旧が混在している）."""
        _write(self.plugin, "hooks/hooks.json", json.dumps({
            "hooks": {"SessionStart": [{"hooks": [
                {"type": "command",
                 "command": "bash ${CLAUDE_PLUGIN_ROOT}/hooks/scripts/gone.sh"}]}]}}))
        errors: list[str] = []
        v.check_hook_script_refs(self.plugin, errors)
        self.assertEqual(len(errors), 1)

    def test_a_plugin_without_hooks_is_silent(self):
        errors: list[str] = []
        v.check_hook_script_refs(self.root / "no-hooks", errors)
        self.assertEqual(errors, [])

    # ---- 解決側（`_hook_script_paths`）---------------------------------------
    def test_resolution_returns_the_existing_scripts(self):
        """**空のリストを返していないこと**を直接見る.

        ここが空になると `check_hooks_safety` と `check_hook_self_judgement` が
        無言で対象ゼロになる — 検査は緑のまま hook だけが無検証で配布される。
        """
        _write(self.plugin, "hooks/hooks.json", json.dumps({"hooks": {"SessionStart": [
            {"hooks": [{"type": "command", "command": "bash",
                        "args": ["${CLAUDE_PLUGIN_ROOT}/hooks/scripts/a.sh"]},
                       {"type": "command", "command": "bash",
                        "args": ["${CLAUDE_PLUGIN_ROOT}/hooks/scripts/b.sh"]}]}]}}))
        self._script("hooks/scripts/a.sh")
        self._script("hooks/scripts/b.sh")
        found = v._hook_script_paths(self.plugin, None)
        self.assertEqual([p.name for p in found], ["a.sh", "b.sh"])

    def test_resolution_dedups_repeated_references(self):
        """同じスクリプトを 2 イベントから参照しても 1 回だけ返す."""
        entry = {"hooks": [{"type": "command", "command": "bash",
                            "args": ["${CLAUDE_PLUGIN_ROOT}/hooks/scripts/a.sh"]}]}
        _write(self.plugin, "hooks/hooks.json", json.dumps({
            "hooks": {"SessionStart": [entry], "PostCompact": [entry]}}))
        self._script("hooks/scripts/a.sh")
        found = v._hook_script_paths(self.plugin, None)
        self.assertEqual([p.name for p in found], ["a.sh"])


class CheckScopeTest(unittest.TestCase):
    """検査の走査範囲が正本の宣言どおりか（GitHub issue #177）.

    範囲の穴は「検出ゼロ」と見分けがつかない — 対象に入っていないファイルは
    何を書いても緑になる。**範囲そのものを表明する**テストで塞ぐ。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))
        self.plugin = self.root / "demo"

    def test_skill_bundled_scripts_are_syntax_checked(self):
        """`skills/*/scripts/` は配布物なのに `scripts/**` にも `hooks/**` にも掛からない."""
        _write(self.plugin, "skills/s/scripts/broken.sh", "#!/usr/bin/env bash\nif [ 1 ; then\n")
        errors: list[str] = []
        v.check_shell_syntax(self.plugin, errors)
        self.assertEqual(len(errors), 1, "skill 同梱スクリプトが構文検査の外にある")
        self.assertIn("broken.sh", errors[0])

    def test_skill_bundled_scripts_are_multibyte_checked(self):
        _write(self.plugin, "skills/s/scripts/x.sh", '#!/usr/bin/env bash\necho "$VAR（説明）"\n')
        errors: list[str] = []
        v.check_shell_multibyte_expansion(self.plugin, errors)
        self.assertEqual(len(errors), 1, "skill 同梱スクリプトが多バイト検査の外にある")

    def test_skill_bundled_references_are_doc_linted(self):
        """`skills/*/references/` は実測 76 ファイルが doc lint の外にあった."""
        _write(self.plugin, "skills/s/references/note.md", """
            ## 1. あ

            ## 1. い
            """)
        errors: list[str] = []
        v.check_doc_structure(self.plugin, errors)
        self.assertTrue(errors, "skill 配下 references が doc lint の外にある")

    def test_repo_local_scripts_are_checked(self):
        """repo 直下の共通スクリプトはプラグイン版に属さないが、壊れるとゲートが死ぬ."""
        _write(self.root, ".claude-plugin/scripts/gate.sh", "#!/usr/bin/env bash\nif [ 1 ; then\n")
        errors: list[str] = []
        v.check_shell_repo_local(errors)
        self.assertTrue(any("gate.sh" in e for e in errors),
                        "repo 直下スクリプトが構文検査の外にある")

    def test_repo_local_scripts_are_multibyte_checked(self):
        _write(self.root, ".claude/oracles.sh", '#!/usr/bin/env bash\necho "$OUT（結果）"\n')
        errors: list[str] = []
        v.check_shell_repo_local(errors)
        self.assertTrue(any("shell-multibyte" in e for e in errors),
                        "repo 直下スクリプトが多バイト検査の外にある")


class DocAnchorFormsTest(unittest.TestCase):
    """節参照の書き方ごとの拾い漏れ（GitHub issue #177）."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))
        self.plugin = self.root / "demo"
        _write(self.plugin, "references/target.md", "## 8.5 実在する節\n\n本文\n")

    def _refs(self, body: str) -> list[str]:
        _write(self.plugin, "references/src.md", body)
        errors: list[str] = []
        v.check_doc_anchors(self.plugin, errors)
        return errors

    def test_a_section_title_after_the_number_is_still_checked(self):
        """`foo.md \\`## 9 反証レイヤー\\`` 形式（実測 14 箇所が無検証だった）."""
        self.assertTrue(self._refs("詳細は `target.md `## 9 反証レイヤー`` を読む\n"),
                        "節番号の後ろに節タイトルが続く形を拾えていない")

    def test_a_bare_reference_is_checked(self):
        self.assertTrue(self._refs("詳細は target.md ## 9 を読む\n"),
                        "裸形式を拾えていない")

    def test_an_existing_section_is_accepted(self):
        self.assertEqual(self._refs("詳細は `target.md `## 8.5 実在する節`` を読む\n"), [])

    def test_a_reference_does_not_span_a_newline(self):
        """ファイル名で終わる行の次に来る**自ファイルの見出し**を参照と誤認しない."""
        self.assertEqual(
            self._refs("→ 根拠: `target.md`\n\n## 9. この見出しは src.md 自身のもの\n"), [],
            "改行をまたいで見出しを参照と誤認している")


class PluginDescriptionSizeTest(unittest.TestCase):
    """`plugin.json` の description 上限（設計 20260610-plugin-description-diet の Phase 3）.

    規約に「短く書け」と書いても再発したので機械強制に昇格させた検査
    （実測: code-review が 915 → 2177 字までリリースノート化した）。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))
        self.plugin = self.root / "demo"
        (self.plugin / ".claude-plugin").mkdir(parents=True)

    def _desc(self, n: int) -> list[str]:
        (self.plugin / ".claude-plugin" / "plugin.json").write_text(
            json.dumps({"name": "demo", "description": "あ" * n}), encoding="utf-8")
        warnings: list[str] = []
        v.check_plugin_description_size(self.plugin, warnings)
        return warnings

    def test_over_the_limit_warns(self):
        self.assertEqual(len(self._desc(v.PLUGIN_DESC_CHAR_LIMIT + 1)), 1)

    def test_exactly_at_the_limit_is_accepted(self):
        """境界の片側だけ測ると `>` と `>=` の取り違えが素通りする."""
        self.assertEqual(self._desc(v.PLUGIN_DESC_CHAR_LIMIT), [])

    def test_a_short_description_is_silent(self):
        self.assertEqual(self._desc(50), [])

    def test_a_missing_description_is_silent(self):
        (self.plugin / ".claude-plugin" / "plugin.json").write_text(
            json.dumps({"name": "demo"}), encoding="utf-8")
        warnings: list[str] = []
        v.check_plugin_description_size(self.plugin, warnings)
        self.assertEqual(warnings, [])

    def test_a_broken_plugin_json_is_left_to_the_ssot_check(self):
        (self.plugin / ".claude-plugin" / "plugin.json").write_text("{ not json",
                                                                   encoding="utf-8")
        warnings: list[str] = []
        v.check_plugin_description_size(self.plugin, warnings)
        self.assertEqual(warnings, [])

    def test_the_repository_itself_is_within_the_limit(self):
        """**この検査を入れた時点で全プラグインが上限内**であること.

        既存 corpus で鳴り続ける warning は「⚠️ が出たときだけ行動する」契約を壊す
        （`docs/rule-placement.md`）。閾値を下げるなら先にリライトする。
        """
        v.ROOT = self._orig
        offenders = []
        for pj in sorted(self._orig.glob("*/.claude-plugin/plugin.json")):
            warnings: list[str] = []
            v.check_plugin_description_size(pj.parent.parent, warnings)
            offenders += warnings
        self.assertEqual(offenders, [], "上限を超えるプラグインが残っている")


class PluginEnabledKeyOnlyTest(unittest.TestCase):
    """他プラグインの有効判定をキーの有無だけで書いた行の検出（GitHub issue #423）.

    鳴る条件より黙る条件を厚くする（値まで見る判定・説明文の行内コード・CHANGELOG を拾うと
    「⚠️ が出たときだけ行動する」契約を壊す）.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))
        self.plugin = self.root / "demo"
        (self.plugin / ".claude-plugin").mkdir(parents=True)

    def _scan(self, rel: str, body: str) -> list[str]:
        path = self.plugin / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        warnings: list[str] = []
        v.check_plugin_enabled_key_only(self.plugin, warnings)
        return warnings

    def test_md_key_only_grep_warns_with_line_number(self):
        body = "# x\n\n```bash\nif grep -q '\"bdd-spec@' \"$HOME/.claude/settings.json\" 2>/dev/null; then X=1; fi\n```\n"
        warnings = self._scan("skills/x/SKILL.md", body)
        self.assertEqual(len(warnings), 1)
        self.assertIn("demo/skills/x/SKILL.md:4 ", warnings[0])
        self.assertIn("[plugin-enabled-key-only:demo]", warnings[0])

    def test_sh_key_only_grep_warns(self):
        body = 'check_plugin() {\n  if grep -q "\\"${name}@" "$HOME/.claude/settings.json"; then return 0; fi\n}\n'
        warnings = self._scan("hooks/scripts/check-deps.sh", body)
        self.assertEqual(len(warnings), 1)
        self.assertIn("check-deps.sh:2 ", warnings[0])

    def test_combined_flags_warn(self):
        self.assertEqual(len(self._scan("a.sh", "grep -qF '\"x@' f\n")), 1)

    def test_value_checking_grep_is_silent(self):
        body = "grep -Eq '\"x@[^\"]*\"[[:space:]]*:[[:space:]]*true' \"$f\"\n"
        self.assertEqual(self._scan("a.sh", body), [])
        self.assertEqual(self._scan("b.md", body), [])

    def test_inline_code_in_md_is_silent(self):
        body = "キーの存在だけを見る `grep -q '\"doc-freshness@'` は使わない。\n"
        self.assertEqual(self._scan("skills/x/SKILL.md", body), [])

    def test_inline_code_in_sh_is_not_stripped(self):
        """行内コードの除去は md だけ（sh のバッククォートはコマンド置換）."""
        self.assertEqual(len(self._scan("a.sh", "x=`grep -q '\"x@' f`\n")), 1)

    def test_changelog_is_silent(self):
        self.assertEqual(self._scan("CHANGELOG.md", "grep -q '\"x@' f\n"), [])

    def test_sh_comment_line_is_silent(self):
        self.assertEqual(self._scan("a.sh", "  # grep -q '\"x@' f\n"), [])

    def test_md_hash_line_is_still_scanned(self):
        """`#` で始まる行を飛ばすのは sh だけ（md の見出しやフェンス内のコメントは対象）."""
        self.assertEqual(len(self._scan("a.md", "# grep -q '\"x@' f\n")), 1)

    def test_the_bundled_replica_is_exempt(self):
        self.assertEqual(self._scan("scripts/plugin-enabled.sh", "grep -q '\"x@' f\n"), [])

    def test_other_scripts_named_alike_are_not_exempt(self):
        self.assertEqual(len(self._scan("hooks/scripts/plugin-enabled.sh", "grep -q '\"x@' f\n")), 1)

    def test_eval_results_are_exempt(self):
        self.assertEqual(self._scan("evals/results/run/out.md", "grep -q '\"x@' f\n"), [])

    def test_eval_results_outside_the_plugin_root_are_not_exempt(self):
        """除外は plugin_dir からの相対パスで見る（祖先のパスに同じ綴りがあっても外さない）."""
        self.assertEqual(len(self._scan("skills/evals/results/x.md", "grep -q '\"x@' f\n")), 1)

    def test_calling_the_bundled_script_is_silent(self):
        body = 'echo "X=$(bash "${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh" x)"\n'
        self.assertEqual(self._scan("skills/x/SKILL.md", body), [])

    def test_other_extensions_are_not_scanned(self):
        self.assertEqual(self._scan("a.py", "grep -q '\"x@' f\n"), [])

    def test_the_repository_itself_has_no_key_only_checks(self):
        """この検査を入れた時点で全プラグインが 0 件であること（以後は新しく書かれた行だけが鳴る）."""
        v.ROOT = self._orig
        plugins = sorted(self._orig.glob("*/.claude-plugin/plugin.json"))
        self.assertGreater(len(plugins), 0, "プラグインの走査が空振りしている")
        offenders = []
        for pj in plugins:
            warnings: list[str] = []
            v.check_plugin_enabled_key_only(pj.parent.parent, warnings)
            offenders += warnings
        self.assertEqual(offenders, [], "キーの有無だけで判定する行が残っている")


class RepoLocalRefTest(unittest.TestCase):
    """実行時に読む文書が repo にしか無い文書を名前で引く行の検出（GitHub issue #726）.

    名前は一時 ROOT の CLAUDE.md の `##` 見出しと .claude/rules/・docs/ の中身から作られる.
    鳴る条件と同じだけ黙る条件（利用者の CLAUDE.md を指す汎用の書き方・SSoT pin・対象外の置き場所）を確かめる.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))
        (self.root / "CLAUDE.md").write_text(
            "# x\n\n## セットアップ\n\n## ルール配置の意思決定（決定的 hook > LLM 判定）\n\n## 品質チェック手順\n\n## Gotchas\n",
            encoding="utf-8")
        (self.root / ".claude" / "rules").mkdir(parents=True)
        (self.root / ".claude" / "rules" / "skills.md").write_text("x\n", encoding="utf-8")
        (self.root / "docs").mkdir()
        (self.root / "docs" / "pipeline-design.md").write_text("x\n", encoding="utf-8")
        self.plugin = self.root / "demo"
        (self.plugin / ".claude-plugin").mkdir(parents=True)
        (self.plugin / ".claude-plugin" / "plugin.json").write_text('{"name": "demo"}', encoding="utf-8")

    def _scan(self, rel: str, body: str) -> list[str]:
        path = self.plugin / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        warnings: list[str] = []
        v.check_repo_local_refs(self.plugin, warnings)
        return warnings

    def test_quoted_section_name_warns_with_line_number(self):
        warnings = self._scan("skills/x/SKILL.md", "# x\n判断は CLAUDE.md の「ルール配置の意思決定」に従う。\n")
        self.assertEqual(len(warnings), 1)
        self.assertIn("[repo-local-ref:demo]", warnings[0])
        self.assertIn("demo/skills/x/SKILL.md:2 ", warnings[0])

    def test_root_claude_md_warns(self):
        self.assertEqual(len(self._scan("commands/x.md", "ルート CLAUDE.md の注記に従う。\n")), 1)

    def test_root_with_no_and_backticks_warn(self):
        self.assertEqual(len(self._scan("agents/a.md", "このリポジトリのルートの `CLAUDE.md` の表に足す。\n")), 1)

    def test_repository_claude_md_warns(self):
        self.assertEqual(len(self._scan("agents/b.md", "出典: リポジトリ CLAUDE.md の表。\n")), 1)

    def test_long_section_name_without_quotes_warns(self):
        self.assertEqual(len(self._scan("rules/r.md", "CLAUDE.md のルール配置の意思決定に従う。\n")), 1)

    def test_section_name_of_exactly_min_length_warns_without_quotes(self):
        """括弧なしで数える節名の長さの下限（8 字）ちょうどの節名も数える."""
        self.assertEqual(len(self._scan("rules/s.md", "CLAUDE.md の品質チェック手順に従う。\n")), 1)

    def test_double_corner_quotes_warn(self):
        self.assertEqual(len(self._scan("skills/x/SKILL.md", "CLAUDE.md の『Gotchas』を読む。\n")), 1)

    def test_dot_slash_docs_path_warns(self):
        self.assertEqual(len(self._scan("skills/x/SKILL.md", "./docs/pipeline-design.md を読む。\n")), 1)

    def test_english_root_and_curly_quotes_and_nested_docs_warn(self):
        (self.root / "docs" / "reports").mkdir()
        (self.root / "docs" / "reports" / "r1.md").write_text("x\n", encoding="utf-8")
        self.assertEqual(len(self._scan("references/p.md", "Follow the root CLAUDE.md rule.\n")), 1)
        self.assertEqual(len(self._scan("references/q.md", "CLAUDE.md の “Gotchas” を読む。\n")), 2)
        self.assertEqual(len(self._scan("references/r.md", "docs/reports/r1.md を引く。\n")), 3)
        self.assertEqual(len(self._scan("references/s.md", "[x](../../../CLAUDE.md#gotchas)\n")), 4)
        self.assertEqual(len(self._scan("references/t.md", "CLAUDE.md の「Gotchas\" を読む。\n")), 4)

    def test_fenced_heading_is_not_a_section_name(self):
        (self.root / "CLAUDE.md").write_text("# x\n\n```\n## 例\n```\n\n## Gotchas\n", encoding="utf-8")
        self.assertEqual(self._scan("skills/x/SKILL.md", "利用者の CLAUDE.md の「例」に従う。\n"), [])

    def test_relative_link_to_docs_warns(self):
        self.assertEqual(len(self._scan("skills/x/SKILL.md", "[判定フロー](../../../docs/pipeline-design.md)\n")), 1)

    def test_user_project_root_and_repository_no_are_silent(self):
        """持ち主を付けた「プロジェクト(の)ルート」「リポジトリの」「project root」は利用者の repo を指す."""
        body = "プロジェクトルートの CLAUDE.md と、プロジェクトのルートの CLAUDE.md と、各リポジトリの CLAUDE.md と project root CLAUDE.md と Project root CLAUDE.md を監査する。\n"
        self.assertEqual(self._scan("skills/x/SKILL.md", body), [])

    def test_quoted_prefix_of_section_name_is_silent(self):
        """閉じ括弧まで見る: 「セットアップ手順」は節「セットアップ」を引いていない."""
        self.assertEqual(self._scan("skills/x/SKILL.md", "利用者の CLAUDE.md の「セットアップ手順」に従う。\n"), [])

    def test_unquoted_gotchas_is_silent(self):
        """Gotchas は多くの CLAUDE.md にある節名なので, 括弧で囲まなければ利用者の節として黙る."""
        self.assertEqual(self._scan("skills/x/SKILL.md", "CLAUDE.md の Gotchas 節に失敗を足す提案をする。\n"), [])

    def test_rules_path_warns(self):
        self.assertEqual(len(self._scan("references/a.md", "`.claude/rules/skills.md` に従う。\n")), 1)

    def test_docs_path_warns(self):
        self.assertEqual(len(self._scan("skills/x/references/b.md", "（docs/pipeline-design.md の 10 原則）\n")), 1)

    def test_names_absent_from_repo_are_silent(self):
        """名前は repo の中身から作るので, repo に無い文書の名前は利用者側の文書として黙る."""
        body = "`.claude/rules/api.md` と docs/setup.md を読む。CLAUDE.md の「ビルド手順」を見る。\n"
        self.assertEqual(self._scan("skills/x/SKILL.md", body), [])

    def test_generic_user_claude_md_is_silent(self):
        body = "利用者の CLAUDE.md の規約を読む。CLAUDE.md のセットアップ手順があれば従う。\n"
        self.assertEqual(self._scan("skills/x/SKILL.md", body), [])

    def test_path_suffix_of_other_docs_dir_is_silent(self):
        self.assertEqual(self._scan("skills/x/SKILL.md", "project/docs/pipeline-design.md を読む。\n"), [])

    def test_ssot_pin_is_silent(self):
        body = "<!-- SSOT: docs/pipeline-design.md#原則 @0123abcd -->\n"
        self.assertEqual(self._scan("skills/x/SKILL.md", body), [])

    def test_exempt_places_are_silent(self):
        body = "docs/pipeline-design.md を参照。\n"
        self.assertEqual(self._scan("references/design-notes/a.md", body), [])
        self.assertEqual(self._scan("skills/x/references/design-notes/b.md", body), [])
        # プラグイン直下の CHANGELOG と README は実行時に読まないので, 対象の glob に入れていない
        self.assertEqual(self._scan("CHANGELOG.md", body), [])
        self.assertEqual(self._scan("README.md", body), [])

    def test_superseded_plugin_is_silent(self):
        (self.plugin / ".claude-plugin" / "plugin.json").write_text(
            '{"name": "demo", "_superseded_by": "other"}', encoding="utf-8")
        self.assertEqual(self._scan("skills/x/SKILL.md", "docs/pipeline-design.md を参照。\n"), [])


class AgentEffortTest(unittest.TestCase):
    """model を指定して effort を指定していない agent の検出（GitHub issue #483）.

    main と別のモデルの sub は session の effort を継がない（CC 2.1.317）。
    鳴る条件より黙る条件を厚くする.
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))
        self.plugin = self.root / "demo"
        (self.plugin / ".claude-plugin").mkdir(parents=True)

    def _scan(self, frontmatter: str, rel: str = "agents/a.md") -> list[str]:
        path = self.plugin / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\n{frontmatter}\n---\n\n# body\n", encoding="utf-8")
        warnings: list[str] = []
        v.check_agent_effort(self.plugin, warnings)
        return warnings

    def test_model_without_effort_warns(self):
        warnings = self._scan("name: a\nmodel: opus\ntools: Read")
        self.assertEqual(len(warnings), 1)
        self.assertIn("[agent-effort:demo]", warnings[0])
        self.assertIn("demo/agents/a.md", warnings[0])
        self.assertIn("model: opus", warnings[0])

    def test_quoted_model_warns_with_unquoted_value(self):
        warnings = self._scan('name: a\nmodel: "sonnet"')
        self.assertEqual(len(warnings), 1)
        self.assertIn("model: sonnet ", warnings[0])

    def test_model_with_effort_is_silent(self):
        self.assertEqual(self._scan("name: a\nmodel: opus\neffort: high"), [])

    def test_effort_before_model_is_silent(self):
        self.assertEqual(self._scan("name: a\neffort: medium\nmodel: sonnet"), [])

    def test_no_model_is_silent(self):
        self.assertEqual(self._scan("name: a\ntools: Read"), [])

    def test_inherit_is_silent(self):
        """inherit は main と同じモデルで動き session の effort を継ぐ."""
        self.assertEqual(self._scan("name: a\nmodel: inherit"), [])

    def test_quoted_inherit_is_silent(self):
        for value in ("'inherit'", '"inherit"', "inherit  # main と同じ"):
            with self.subTest(value=value):
                self.assertEqual(self._scan(f"name: a\nmodel: {value}"), [])

    def test_yaml_empty_model_values_are_silent(self):
        """model の値が無い書き方は model を書いていないのと同じ（GitHub issue #516）."""
        for value in ("", "''", '""', "null", "Null", "NULL", "~", "# TODO", "  # TODO", "''  # 後で"):
            with self.subTest(value=value):
                self.assertEqual(self._scan(f"name: a\nmodel: {value}"), [])

    def test_model_comment_right_after_colon_is_silent(self):
        self.assertEqual(self._scan("name: a\nmodel:# TODO"), [])

    def test_model_with_trailing_comment_warns_with_bare_name(self):
        warnings = self._scan("name: a\nmodel: opus  # 判断の層")
        self.assertEqual(len(warnings), 1)
        self.assertIn("model: opus ", warnings[0])

    def test_empty_effort_value_still_warns(self):
        self.assertEqual(len(self._scan("name: a\nmodel: opus\neffort:")), 1)

    def test_yaml_empty_effort_values_warn(self):
        """YAML で値が無い書き方は effort を書いていないのと同じ（GitHub issue #510）."""
        for value in ("''", '""', "null", "Null", "NULL", "~", "# TODO", "  # TODO", "''  # 後で"):
            with self.subTest(value=value):
                self.assertEqual(len(self._scan(f"name: a\nmodel: opus\neffort: {value}")), 1)

    def test_comment_right_after_colon_warns(self):
        """`effort:` の直後に空白なしで # が来ても, 値の先頭の # はコメント."""
        self.assertEqual(len(self._scan("name: a\nmodel: opus\neffort:# TODO")), 1)

    def test_effort_with_trailing_comment_is_silent(self):
        self.assertEqual(self._scan("name: a\nmodel: opus\neffort: high  # 判断の層"), [])

    def test_quoted_effort_is_silent(self):
        for value in ("'high'", '"medium"'):
            with self.subTest(value=value):
                self.assertEqual(self._scan(f"name: a\nmodel: opus\neffort: {value}"), [])

    def test_hash_inside_value_is_not_a_comment(self):
        """YAML のコメントは空白の後の # だけ. 値に続く # はコメントではない."""
        self.assertEqual(self._scan("name: a\nmodel: opus\neffort: high#x"), [])

    def test_keys_in_description_do_not_count(self):
        """行頭のキーだけを見る（description の中の model: / effort: の字面は数えない）."""
        fm = "name: a\ndescription: uses effort: high\nmodel: opus"
        self.assertEqual(len(self._scan(fm)), 1)
        self.assertEqual(self._scan("name: a\ndescription: model: opus を使う"), [])

    def test_body_effort_does_not_count(self):
        path = self.plugin / "agents" / "a.md"
        path.parent.mkdir(parents=True)
        path.write_text("---\nname: a\nmodel: opus\n---\n\neffort: high\n", encoding="utf-8")
        warnings: list[str] = []
        v.check_agent_effort(self.plugin, warnings)
        self.assertEqual(len(warnings), 1)

    def test_outside_agents_dir_is_silent(self):
        self.assertEqual(self._scan("name: a\nmodel: opus", rel="skills/x/SKILL.md"), [])

    def test_file_without_frontmatter_is_silent(self):
        path = self.plugin / "agents" / "a.md"
        path.parent.mkdir(parents=True)
        path.write_text("# no frontmatter\nmodel: opus\n", encoding="utf-8")
        warnings: list[str] = []
        v.check_agent_effort(self.plugin, warnings)
        self.assertEqual(warnings, [])

    def test_each_offending_agent_warns_once(self):
        (self.plugin / "agents").mkdir(parents=True)
        for n in ("a", "b"):
            (self.plugin / "agents" / f"{n}.md").write_text(f"---\nname: {n}\nmodel: opus\n---\n", encoding="utf-8")
        (self.plugin / "agents" / "c.md").write_text("---\nname: c\nmodel: opus\neffort: high\n---\n", encoding="utf-8")
        warnings: list[str] = []
        v.check_agent_effort(self.plugin, warnings)
        self.assertEqual(len(warnings), 2)
        self.assertIn("agents/a.md", warnings[0])
        self.assertIn("agents/b.md", warnings[1])

    def test_the_check_is_registered(self):
        """直接呼ぶテストだけでは, main() から外れて検査が丸ごと黙っても気づけない."""
        with unittest.mock.patch.object(v, "check_agent_effort") as check, \
                unittest.mock.patch.object(sys, "argv", ["validate_plugin_quality.py", str(SCRIPT.parents[2] / "feature-dev")]), \
                unittest.mock.patch("sys.stdout"), unittest.mock.patch("sys.stderr"):
            v.ROOT = SCRIPT.parents[2]
            v.main()
        check.assert_called_once()

    def test_the_repository_itself_has_no_agent_without_effort(self):
        """この検査を入れた時点で全プラグインが 0 件であること（以後は新しく書かれた agent だけが鳴る）."""
        v.ROOT = self._orig
        plugins = sorted(self._orig.glob("*/.claude-plugin/plugin.json"))
        self.assertGreater(len(plugins), 0, "プラグインの走査が空振りしている")
        offenders = []
        for pj in plugins:
            warnings: list[str] = []
            v.check_agent_effort(pj.parent.parent, warnings)
            offenders += warnings
        self.assertEqual(offenders, [], "effort を指定していない agent が残っている")


class WarningChannelTest(unittest.TestCase):
    """warning の出し分け（GitHub issue #182）.

    人手確認の助言は 2026-06-01 の導入以来 42〜73 件が毎回そのまま出続け、
    **行動につながる警告を埋めていた**（実測: skill-size 2 件が 8 日間・毎日リリースの
    中で放置）。既定では件数だけにして S/N を戻す。
    """

    ADVISORY = "[minimality:demo] 要確認 'Read'（本文に直接言及なし）: demo/skills/s/SKILL.md"
    ACTIONABLE = "[skill-size] SKILL.md 本文 505 行（references へ）: demo/skills/s/SKILL.md"

    def _render(self, warnings: list[str], *, verbose: bool) -> str:
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            v._print_warnings(warnings, verbose=verbose)
        return buf.getvalue()

    def test_advisories_are_summarised_by_default(self):
        out = self._render([self.ADVISORY] * 42, verbose=False)
        self.assertIn("42 件", out)
        self.assertNotIn("要確認 'Read'", out, "既定で全件出している")

    def test_actionable_warnings_are_always_listed(self):
        out = self._render([self.ADVISORY] * 42 + [self.ACTIONABLE], verbose=False)
        self.assertIn("SKILL.md 本文 505 行", out, "行動できる警告が助言に埋もれている")

    def test_verbose_lists_every_advisory(self):
        out = self._render([self.ADVISORY] * 3, verbose=True)
        self.assertEqual(out.count("要確認 'Read'"), 3)

    def test_only_advisory_tags_are_summarised(self):
        """助言として畳むのは既知のタグだけ（新しい検査を黙って隠さない）."""
        out = self._render(["[new-check:demo] 要確認: 新しい検査の指摘"], verbose=False)
        self.assertIn("新しい検査の指摘", out)

    def test_the_verbose_flag_is_not_mistaken_for_a_plugin_name(self):
        """`--verbose` を付けても全プラグインを検査する（CLI 境界越しに見る）.

        フラグを引数リストから落とし損ねると、`--verbose` がプラグイン名として
        解決されて「指定されたプラグインが無い」で落ちる。
        """
        r = subprocess.run([sys.executable, str(SCRIPT), "--verbose"],
                           capture_output=True, text=True, cwd=str(v.ROOT))
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertNotIn("[args]", r.stderr, "フラグをプラグイン名として解決している")


class ResolvePluginsTest(unittest.TestCase):
    """引数のプラグイン解決（GitHub issue #176）.

    CWD 相対で解くと、リポジトリ外から起動したときに存在しないパスへ解決され、
    **プラグイン別検査を 1 つも走らせずに passed** になる。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))
        self._cwd = os.getcwd()
        self.addCleanup(lambda: os.chdir(self._cwd))

    def test_a_relative_name_resolves_against_the_repo_not_the_cwd(self):
        (self.root / "demo" / ".claude-plugin").mkdir(parents=True)
        other = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: other.rmdir())
        os.chdir(other)
        self.assertEqual(v.resolve_plugins(["demo"]), [self.root / "demo"])

    def test_an_absolute_path_is_kept(self):
        (self.root / "demo" / ".claude-plugin").mkdir(parents=True)
        target = self.root / "demo"
        self.assertEqual(v.resolve_plugins([str(target)]), [target])

    def test_no_arguments_lists_every_plugin(self):
        for name in ("alpha", "beta"):
            d = self.root / name / ".claude-plugin"
            d.mkdir(parents=True)
            (d / "plugin.json").write_text("{}", encoding="utf-8")
        self.assertEqual(v.resolve_plugins([]),
                         [self.root / "alpha", self.root / "beta"])


class ByteReplicaSyncTest(unittest.TestCase):
    """ファイルごと複製した md の byte 比較（`ROOT` と `BYTE_REPLICAS` を一時ディレクトリへ差し替える）.

    壊れ方は「消したら黙って通る」なので、欠落を error にすることと、末尾の改行 1 つの差でも
    拾うことを固定する。fixture は `_write` を通さず bytes で書く（dedent / lstrip が差を消すため）。
    """

    BODY = "# Grill\n\n## 採用する決定の前提を問う\n\n本文\n".encode("utf-8")

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        for name in ("ROOT", "BYTE_REPLICAS"):
            self.addCleanup(lambda n=name, o=getattr(v, name): setattr(v, n, o))
        v.ROOT = self.root
        self.canonical = self.root / "feature-dev" / "grill.md"
        self.replica = self.root / "design-doc" / "grill.md"
        v.BYTE_REPLICAS = {self.canonical: [self.replica]}

    def _run(self, *, canonical: bytes | None = BODY, replica: bytes | None = BODY) -> list[str]:
        for path, body in ((self.canonical, canonical), (self.replica, replica)):
            if body is not None:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
        errors: list[str] = []
        v.check_byte_replicas(errors)
        return errors

    def test_identical_replica_passes(self):
        self.assertEqual(self._run(), [])

    def test_missing_section_in_replica_is_caught(self):
        """実際に起きた型: 正本にだけ節が足され、複製が古いまま残る."""
        errors = self._run(replica="# Grill\n".encode("utf-8"))
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("diverged", errors[0])
        self.assertIn("design-doc/grill.md", errors[0])

    def test_trailing_newline_difference_is_caught(self):
        errors = self._run(replica=self.BODY + b"\n")
        self.assertEqual(len(errors), 1, errors)

    def test_missing_replica_is_an_error(self):
        errors = self._run(replica=None)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("replica missing", errors[0])

    def test_missing_canonical_is_an_error(self):
        errors = self._run(canonical=None)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("canonical missing", errors[0])

    def test_real_config_still_declares_the_grill_protocol_pair(self):
        """表から行を消すと検査が黙って対象ゼロになるので、実設定の中身も固定する."""
        real = _load_module()
        pairs = {
            (c.relative_to(real.ROOT).as_posix(), r.relative_to(real.ROOT).as_posix())
            for c, rs in real.BYTE_REPLICAS.items() for r in rs
        }
        self.assertIn(
            ("feature-dev/references/grill-protocol.md",
             "design-doc/skills/design-doc/references/grill-protocol.md"),
            pairs,
        )

    def test_real_config_still_declares_the_plugin_enabled_pairs(self):
        """導入判定の複製（code-review / design-doc / dev-workflow / feature-dev / issue-workflow）も正本と突き合わせ続ける."""
        real = _load_module()
        pairs = {
            (c.relative_to(real.ROOT).as_posix(), r.relative_to(real.ROOT).as_posix())
            for c, rs in real.BYTE_REPLICAS.items() for r in rs
        }
        for plugin in ("code-review", "design-doc", "dev-workflow", "feature-dev", "issue-workflow"):
            replica = f"{plugin}/scripts/plugin-enabled.sh"
            self.assertIn((".claude-plugin/lib/plugin-enabled.sh", replica), pairs)


    def test_real_config_still_declares_the_guide_display_pairs(self):
        """ガイドの表示の設定を読むスクリプトの複製も正本と突き合わせ続ける."""
        real = _load_module()
        pairs = {
            (c.relative_to(real.ROOT).as_posix(), r.relative_to(real.ROOT).as_posix())
            for c, rs in real.BYTE_REPLICAS.items() for r in rs
        }
        for plugin in ("dev-workflow", "feature-dev", "issue-workflow"):
            self.assertIn((".claude-plugin/lib/guide-display.py", f"{plugin}/scripts/guide-display.py"), pairs)

    def test_real_config_still_declares_the_doc_locate_pairs(self):
        """文書の所在検出の複製（code-review / issue-workflow）も正本と突き合わせ続ける."""
        real = _load_module()
        pairs = {
            (c.relative_to(real.ROOT).as_posix(), r.relative_to(real.ROOT).as_posix())
            for c, rs in real.BYTE_REPLICAS.items() for r in rs
        }
        for replica in ("code-review/scripts/lib/doc_locate.py", "issue-workflow/scripts/lib/doc_locate.py"):
            self.assertIn((".claude-plugin/lib/doc_locate.py", replica), pairs)


class BackendDetectSyncTest(unittest.TestCase):
    """issue-workflow の Phase 0 区間同期. 消費サイトは走査で集めるので、最低件数の下限も固定する."""

    REGION = "1. Glob で確認する\n2. 片方だけ有効なら採用\n\n以後の `{DATA_DIR}` は検出結果"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        for name in ("ROOT", "CANONICAL_BACKEND_DETECT", "BACKEND_DETECT_MIN_CONSUMERS"):
            self.addCleanup(lambda n=name, o=getattr(v, name): setattr(v, n, o))
        v.ROOT = self.root
        v.CANONICAL_BACKEND_DETECT = self.root / "lib" / "backend-detect.md"
        v.BACKEND_DETECT_MIN_CONSUMERS = 2

    def _block(self, region: str | None = None) -> str:
        body = self.REGION if region is None else region
        return "\n".join([v.BACKEND_DETECT_START, *body.split("\n"), v.BACKEND_DETECT_END])

    def _run(self, skills: dict[str, str]) -> list[str]:
        _write(self.root, "lib/backend-detect.md", "# 正本\n\n" + self._block() + "\n")
        for name, body in skills.items():
            _write(self.root, f"issue-workflow/skills/{name}/SKILL.md", "## Phase 0\n\n" + body + "\n")
        errors: list[str] = []
        v.check_backend_detect_sync(errors)
        return errors

    def test_identical_regions_pass(self):
        self.assertEqual(self._run({"a": self._block(), "b": self._block()}), [])

    def test_divergent_consumer_is_caught(self):
        errors = self._run({"a": self._block(), "b": self._block(self.REGION.replace("採用", "停止"))})
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("skills/b/SKILL.md", errors[0])

    def test_skills_without_the_region_are_ignored(self):
        """init / dashboard のように意図的に別の形を持つスキルは対象外（区間を持たない）."""
        self.assertEqual(self._run({"a": self._block(), "b": self._block(), "init": "別の手順"}), [])

    def test_dropping_below_the_minimum_is_an_error(self):
        """マーカーを消して走査から外れると黙って通るので、件数の下限で止める."""
        errors = self._run({"a": self._block(), "b": "マーカーを消した"})
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("1 件", errors[0])

    def test_orphan_end_marker_is_an_error(self):
        """END だけ残っても走査に拾い、壊れた区間として止める（START だけで拾うと黙って外れる）."""
        errors = self._run({"a": self._block(), "b": self._block(), "c": "本文\n" + v.BACKEND_DETECT_END})
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("marker count invalid", errors[0])

    def test_orphan_start_marker_is_an_error(self):
        errors = self._run({"a": self._block(), "b": self._block(), "c": v.BACKEND_DETECT_START + "\n本文"})
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("marker count invalid", errors[0])


class CommentRuleSyncTest(unittest.TestCase):
    """コードコメント規約の区間同期（`ROOT` と定数を一時ディレクトリへ差し替える）.

    **消したら黙って通る**のがこの手の検査の壊れ方なので、マーカー欠落・重複・逆順を
    個別に固定する。区間がフェンスの中にあっても拾うことも固定する — 消費サイトの片方
    （reviewer プロンプト）は本文がフェンス内にあり、将来 `_iter_unfenced_lines` を
    挟むと**検査対象が静かにゼロになる**。
    """

    REGION = "軸は 2 つだけ。\n\n観点 1 — 必要な情報のみか\n観点 2 — 冗長表現の排除"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        for name in ("ROOT", "CANONICAL_COMMENT_RULE", "COMMENT_RULE_CONSUMERS"):
            self.addCleanup(lambda n=name, o=getattr(v, name): setattr(v, n, o))
        v.ROOT = self.root
        v.CANONICAL_COMMENT_RULE = self.root / "lib" / "comment-rule.md"
        v.COMMENT_RULE_CONSUMERS = [self.root / "CLAUDE.md", self.root / "prompt.md"]

    def _block(self, region: str | None = None, indent: str = "") -> str:
        body = self.REGION if region is None else region
        lines = [v.COMMENT_RULE_START, *body.split("\n"), v.COMMENT_RULE_END]
        return "\n".join(indent + l if l else l for l in lines)

    def _setup(self, *, canonical: str | None = None, claude: str | None = None,
               prompt: str | None = None) -> list[str]:
        _write(self.root, "lib/comment-rule.md", "# 正本\n\n" + (canonical or self._block()) + "\n")
        _write(self.root, "CLAUDE.md", "# 規約\n\n" + (claude or self._block()) + "\n")
        _write(self.root, "prompt.md", "### B 系統\n\n```\n" + (prompt or self._block()) + "\n```\n")
        errors: list[str] = []
        v.check_comment_rule_sync(errors)
        return errors

    def test_identical_regions_pass(self):
        self.assertEqual(self._setup(), [])

    def test_region_inside_a_fence_is_still_compared(self):
        """フェンス内でも拾う（拾わなくなると prompt.md 側の検査が黙って消える）."""
        errors = self._setup(prompt=self._block("軸は 2 つだけ。\n\n観点 1 — 別物\n観点 2 — 別物"))
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("prompt.md", errors[0])

    def test_one_character_difference_in_claude_md_is_caught(self):
        errors = self._setup(claude=self._block(self.REGION.replace("2 つ", "3 つ")))
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("CLAUDE.md", errors[0])

    def test_uniform_indent_is_allowed(self):
        """消費サイトはリスト内などで一様なインデントを付けてよい（dedent の契約）."""
        self.assertEqual(self._setup(claude=self._block(indent="   ")), [])

    def test_non_uniform_indent_is_a_divergence(self):
        body = "\n".join(("  " + l if i == 0 else l) for i, l in enumerate(self.REGION.split("\n")))
        errors = self._setup(claude=self._block(body))
        self.assertEqual(len(errors), 1, errors)

    def test_missing_markers_are_an_error(self):
        errors = self._setup(claude="規約は無い")
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("marker count invalid", errors[0])

    def test_duplicated_start_marker_is_an_error(self):
        errors = self._setup(claude=v.COMMENT_RULE_START + "\n" + self._block())
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("marker count invalid", errors[0])

    def test_reversed_markers_are_an_error(self):
        errors = self._setup(claude=v.COMMENT_RULE_END + "\n本文\n" + v.COMMENT_RULE_START)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("precedes", errors[0])

    def test_missing_consumer_file_is_an_error(self):
        self._setup()
        (self.root / "CLAUDE.md").unlink()
        errors: list[str] = []
        v.check_comment_rule_sync(errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("consumer missing", errors[0])

    def test_missing_canonical_is_an_error(self):
        errors: list[str] = []
        v.check_comment_rule_sync(errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("canonical missing", errors[0])

    def test_extracted_region_matches_an_independently_built_expectation(self):
        """期待値を `_extract_marked_region` で作らない.

        検証機構の期待値をその機構自身で生成すると、壊れていても全件 pass する（v2.63.1）。
        """
        self._setup()
        got = v._extract_marked_region(self.root / "CLAUDE.md", v.COMMENT_RULE_START,
                                       v.COMMENT_RULE_END, "t", [])
        self.assertEqual(got, self.REGION)


class DocSyncRuleSyncTest(unittest.TestCase):
    """文書整合の検出規則の区間同期（GitHub issue #352 / #365）.

    比較の本体は comment-rule と共有しているので、ここでは「正本と 2 つの消費サイトを見ているか」と
    「COMMENT-RULE の区間を取り違えないか」を固定する。片側だけ直すと、レビューと単独のチェックで
    検出する範囲が静かに食い違う。
    """

    REGION = "1. 決定の未反映\n2. 同じ節の古い説明"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        for name in ("ROOT", "CANONICAL_DOC_SYNC_RULE", "DOC_SYNC_RULE_CONSUMERS"):
            self.addCleanup(lambda n=name, o=getattr(v, name): setattr(v, n, o))
        v.ROOT = self.root
        v.CANONICAL_DOC_SYNC_RULE = self.root / "lib" / "doc-sync-rule.md"
        v.DOC_SYNC_RULE_CONSUMERS = [self.root / "spec.md", self.root / "SKILL.md"]

    def _block(self, region: str | None = None) -> str:
        body = self.REGION if region is None else region
        return "\n".join(["<!-- DOC-SYNC:START -->", *body.split("\n"), "<!-- DOC-SYNC:END -->"])

    def _setup(self, *, spec: str | None = None, skill: str | None = None) -> list[str]:
        _write(self.root, "lib/doc-sync-rule.md", "# 正本\n\n" + self._block() + "\n")
        _write(self.root, "spec.md", "```\n" + (spec if spec is not None else self._block()) + "\n```\n")
        if skill is not False:
            _write(self.root, "SKILL.md", "# doc-sync\n\n" + (skill if skill is not None else self._block()) + "\n")
        errors: list[str] = []
        v.check_doc_sync_rule_sync(errors)
        return errors

    def test_identical_regions_pass(self):
        self.assertEqual(self._setup(), [])

    def test_divergence_in_either_consumer_is_caught(self):
        for kw in ("spec", "skill"):
            with self.subTest(kw):
                errors = self._setup(**{kw: self._block("1. 決定の未反映")})
                self.assertEqual(len(errors), 1, errors)
                self.assertIn("doc-sync-rule-sync", errors[0])

    def test_comment_rule_markers_do_not_count_as_the_region(self):
        """別の規約の区間（COMMENT-RULE）を置いても、DOC-SYNC の区間が無ければ欠落として止める."""
        other = "<!-- COMMENT-RULE:START -->\n" + self.REGION + "\n<!-- COMMENT-RULE:END -->"
        errors = self._setup(skill=other)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("SKILL.md", errors[0])

    def test_missing_consumer_is_an_error(self):
        errors = self._setup(skill=False)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("consumer missing", errors[0])

    def test_real_config_points_at_both_plugins(self):
        real = _load_module()
        consumers = {c.relative_to(real.ROOT).as_posix() for c in real.DOC_SYNC_RULE_CONSUMERS}
        self.assertEqual(consumers, {"code-review/references/prompts/focus/spec-compliance.md",
                                     "issue-workflow/skills/doc-sync/SKILL.md"})
        self.assertEqual(real.CANONICAL_DOC_SYNC_RULE.relative_to(real.ROOT).as_posix(),
                         ".claude-plugin/lib/doc-sync-rule.md")


class CommentPolishWiringTest(unittest.TestCase):
    """B 系統の連結宣言（消失 = silent な不発 / 混入 = 他人の PR への越権）."""

    ATTACH = "- <!-- COMMENT-POLISH: attach --> reviewer に ${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md を渡す\n"
    DETACH = "- <!-- COMMENT-POLISH: detach --> ${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md は渡さない\n"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        for name in ("ROOT", "COMMENT_POLISH_WIRING"):
            self.addCleanup(lambda n=name, o=getattr(v, name): setattr(v, n, o))
        v.ROOT = self.root
        self.self_review = self.root / "self.md"
        self.review = self.root / "review.md"
        v.COMMENT_POLISH_WIRING = {self.self_review: "attach", self.review: "detach"}

    def _run(self, attach: str | None = None, detach: str | None = None) -> list[str]:
        _write(self.root, "self.md", "# self-review\n\n" + (self.ATTACH if attach is None else attach))
        _write(self.root, "review.md", "# review\n\n" + (self.DETACH if detach is None else detach))
        errors: list[str] = []
        v.check_comment_polish_wiring(errors)
        return errors

    def test_correct_wiring_passes(self):
        self.assertEqual(self._run(), [])

    def _run_split(self, skill_body: str, phase_body: str) -> list[str]:
        """分けた skill（SPLIT_SKILLS）はマーカーを phase ファイルに持つ（GitHub issue #426）."""
        self.addCleanup(lambda o=v.SPLIT_SKILLS: setattr(v, "SPLIT_SKILLS", o))
        rel = "p/skills/s/SKILL.md"
        v.SPLIT_SKILLS = ((rel, r"^### (?P<num>\d+)\.\s", "Step {num}"),)
        v.COMMENT_POLISH_WIRING = {self.root / rel: "attach", self.review: "detach"}
        _write(self.root, rel, "# s\n\n### 1. 準備\n\n"
               "入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/s/references/step-1.md` を Read する\n" + skill_body)
        _write(self.root, "p/skills/s/references/step-1.md", "### 1. 準備\n\n" + phase_body + "\n**ここで終わり**\n")
        _write(self.root, "review.md", "# review\n\n" + self.DETACH)
        errors: list[str] = []
        v.check_comment_polish_wiring(errors)
        return errors

    def test_a_marker_in_a_phase_file_of_a_split_skill_passes(self):
        self.assertEqual(self._run_split("", self.ATTACH), [])

    def test_a_split_skill_without_the_marker_anywhere_is_an_error(self):
        errors = self._run_split("", "- reviewer に渡す\n")
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("ちょうど 1 個", errors[0])

    def test_a_split_skill_counts_markers_in_skill_md_and_phase_files_together(self):
        errors = self._run_split(self.ATTACH, self.ATTACH)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("実際 2 個", errors[0])

    def test_spacing_variants_are_accepted(self):
        self.assertEqual(
            self._run(attach="<!--COMMENT-POLISH:attach--> ${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md\n"), [])

    def test_missing_declaration_is_an_error(self):
        errors = self._run(attach="- reviewer に ${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md を渡す\n")
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("ちょうど 1 個", errors[0])

    def test_attach_without_the_prompt_path_is_an_error(self):
        """**silent 不発の本体**: 宣言はあるが実際には渡していない."""
        errors = self._run(attach="- <!-- COMMENT-POLISH: attach --> 連結する\n")
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("silent", errors[0])

    def test_attach_with_only_the_short_path_is_an_error(self):
        """短い形では agent の Read が失敗する（`references/` が落ちる / GitHub issue #282）."""
        errors = self._run(attach="- <!-- COMMENT-POLISH: attach --> prompts/focus/comment-polish.md を渡す\n")
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("silent", errors[0])
        self.assertIn("フルパス `${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md`", errors[0],
                      "正しい形を示さないと直し方が分からない")

    def test_a_path_on_a_continuation_line_is_accepted(self):
        """長い箇条を折り返してパスが次の行へ移っても, 同じ箇条なら渡している."""
        self.assertEqual(self._run(attach="- <!-- COMMENT-POLISH: attach --> **reviewer には\n"
                                          "  ${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md を渡す**\n"), [])

    def test_the_item_of_a_text_without_a_marker_is_empty(self):
        """呼び出し元はマーカーが 1 個あることを確かめてから呼ぶが, 単体で呼ばれても例外にしない."""
        self.assertEqual(v._marker_item("# 見出し\n\n- 箇条\n  続き\n"), "")

    def test_a_marker_spanning_lines_is_accepted(self):
        """箇条はマーカーの終わりの行まで含む（始まりの行だけを見るとパスに届かない）."""
        self.assertEqual(self._run(attach="- <!--\nCOMMENT-POLISH: attach --> "
                                          "${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md\n"), [])

    def test_attach_with_the_path_missing_references_is_an_error(self):
        """#282 で実際に agent へ渡っていた誤パス（`${CLAUDE_PLUGIN_ROOT}/prompts/...`）."""
        errors = self._run(attach="- <!-- COMMENT-POLISH: attach --> "
                                  "${CLAUDE_PLUGIN_ROOT}/prompts/focus/comment-polish.md を渡す\n")
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("silent", errors[0])

    def test_a_full_path_elsewhere_does_not_cover_the_attach_line(self):
        """実物の SKILL.md は attach 行の外（説明文）にもフルパスを持つ. 見るのはマーカーの行."""
        errors = self._run(attach="- <!-- COMMENT-POLISH: attach --> prompts/focus/comment-polish.md を渡す\n"
                                  "- 正本は ${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md\n")
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("silent", errors[0])

    def test_review_declaring_attach_is_an_error(self):
        errors = self._run(detach=self.ATTACH)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("期待 detach", errors[0])

    def test_duplicated_marker_is_an_error(self):
        errors = self._run(attach=self.ATTACH + self.ATTACH)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("ちょうど 1 個", errors[0])

    def test_missing_skill_file_is_an_error(self):
        self._run()
        self.self_review.unlink()
        errors: list[str] = []
        v.check_comment_polish_wiring(errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("SKILL.md missing", errors[0])


class ReferencesTest(unittest.TestCase):
    """`${CLAUDE_PLUGIN_ROOT}/...` の参照切れ（テンプレート表記を含むパスは手前のディレクトリ）.

    テンプレート表記の扱いは GitHub issue #282 で足した: オーケストレーターが `references/` を
    落としたパスで agent を起動していた。`<focus>` を含むパスは丸ごと検査外だったので,
    同じ形を SKILL.md に書いても素通りした。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(lambda o=v.ROOT: setattr(v, "ROOT", o))
        v.ROOT = self.root
        self.plugin = self.root / "demo"
        _write(self.plugin, "references/prompts/focus/bug.md", "# bug\n")
        _write(self.plugin, "references/guide.md", "# guide\n")

    def _run(self, body: str, rel: str = "skills/x/SKILL.md") -> list[str]:
        _write(self.plugin, rel, body)
        errors: list[str] = []
        v.check_references(self.plugin, errors)
        return errors

    def test_an_existing_file_is_accepted(self):
        self.assertEqual(self._run("`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/bug.md`\n"), [])

    def test_a_missing_file_is_an_error(self):
        errors = self._run("`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/gone.md`\n")
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("gone.md", errors[0])

    def test_a_path_without_references_is_an_error(self):
        """#282 の誤パスそのもの（実在しない `prompts/` 直下）."""
        errors = self._run("`${CLAUDE_PLUGIN_ROOT}/prompts/focus/bug.md`\n")
        self.assertEqual(len(errors), 1, errors)
        self.assertNotIn("テンプレート表記の手前", errors[0], "テンプレート表記の無いパスに付けない")

    def test_trailing_markdown_decoration_is_not_a_template(self):
        """太字の `**` / autolink の `>` を表記と取り違えると, 実在しないファイルが手前のディレクトリだけで通る."""
        self.assertEqual(self._run("**${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/bug.md**\n"), [])
        for body in ("**${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/gone.md**\n",
                     "<${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/gone.md>\n",
                     "**${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/gone.md**（注）\n",
                     "**${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/gone.md**。\n",
                     "**${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/gone.md**. 次\n",
                     "| ${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/gone.md<br>x |\n"):
            with self.subTest(body=body):
                errors = self._run(body)
                self.assertEqual(len(errors), 1, errors)
                self.assertIn("/references/prompts/focus/gone.md", errors[0])
                self.assertNotIn("テンプレート表記の手前", errors[0])

    def test_text_right_after_a_path_is_not_part_of_it(self):
        """日本語や句読点が空白なしで続いても, パスはそこで終わる."""
        self.assertEqual(self._run("${CLAUDE_PLUGIN_ROOT}/references/guide.mdを Read する\n"
                                   "${CLAUDE_PLUGIN_ROOT}/references/guide.md. 次に "
                                   "${CLAUDE_PLUGIN_ROOT}/references/guide.md, "
                                   "${CLAUDE_PLUGIN_ROOT}/references/guide.md: 説明\n"
                                   "**参照: ${CLAUDE_PLUGIN_ROOT}/references/guide.md.**\n"), [])

    def test_a_trailing_glob_is_still_a_template(self):
        """太字の `**` は落とすが, グロブの末尾 `*` は残して手前のディレクトリを見る."""
        _write(self.plugin, "scripts/run-a.sh", "echo\n")
        self.assertEqual(self._run("`${CLAUDE_PLUGIN_ROOT}/scripts/run-*`\n"), [])

    def test_a_file_in_front_of_a_template_is_an_error(self):
        """表記の手前はディレクトリでなければならない（ファイルの下にファイルは置けない）."""
        errors = self._run("`${CLAUDE_PLUGIN_ROOT}/references/guide.md/<x>.md`\n")
        self.assertEqual(len(errors), 1, errors)

    def test_a_template_under_an_existing_directory_is_accepted(self):
        """`<focus>` は実在を問えないので, 手前のディレクトリがあれば黙る."""
        self.assertEqual(self._run("`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/<focus>.md`\n"), [])

    def test_a_template_at_the_end_keeps_its_closing_bracket(self):
        """`<focus>` の `>` は autolink の閉じではない. 剥がすとメッセージのパスが壊れる."""
        errors = self._run("${CLAUDE_PLUGIN_ROOT}/prompts/focus/<focus>\n")
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/prompts/focus/<focus>（テンプレート表記の手前", errors[0])

    def test_the_same_path_under_both_roots_is_reported_for_each(self):
        errors = self._run("${CLAUDE_PLUGIN_ROOT}/prompts/a.md と {{PLUGIN_ROOT}}/prompts/a.md\n")
        self.assertEqual(len(errors), 2, errors)

    def test_a_template_without_references_is_an_error(self):
        """**テンプレート表記を丸ごと検査外にしていた頃は素通りした形.**"""
        errors = self._run("`${CLAUDE_PLUGIN_ROOT}/prompts/focus/<focus>.md`\n")
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("missing reference ${CLAUDE_PLUGIN_ROOT}/prompts/focus/<focus>.md"
                      "（テンプレート表記の手前 /prompts/focus/ が無い）", errors[0])

    def test_plugin_root_placeholder_paths_are_checked(self):
        """agent が読むプロンプトの `{{PLUGIN_ROOT}}/...` も同じ規則で見る（#282 の誤パスはこちらにも書ける）."""
        self.assertEqual(self._run("`{{PLUGIN_ROOT}}/references/prompts/focus/bug.md`\n",
                                   rel="references/prompts/x.md"), [])
        errors = self._run("`{{PLUGIN_ROOT}}/prompts/focus/bug.md`\n", rel="references/prompts/x.md")
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("missing reference {{PLUGIN_ROOT}}/prompts/focus/bug.md", errors[0])

    def test_a_template_inside_the_file_name_checks_its_directory(self):
        self.assertEqual(self._run("`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/bug-<n>.md`\n"), [])
        errors = self._run("`${CLAUDE_PLUGIN_ROOT}/references/promts/bug-<n>.md`\n")
        self.assertEqual(len(errors), 1, errors)

    def test_other_template_forms_are_handled_alike(self):
        """`{{...}}` と `*` も `<...>` と同じくテンプレート表記として扱う."""
        self.assertEqual(self._run("`${CLAUDE_PLUGIN_ROOT}/references/prompts/{{X}}.md` "
                                   "`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/*.md`\n"), [])
        errors = self._run("`${CLAUDE_PLUGIN_ROOT}/prompts/{{X}}.md`\n")
        self.assertEqual(len(errors), 1, errors)

    def test_a_template_in_the_first_segment_is_silent(self):
        """手前にディレクトリが無い表記はプラグイン直下を指すだけで, 判定できない."""
        self.assertEqual(self._run("`${CLAUDE_PLUGIN_ROOT}/<dir>/a.md`\n"), [])

    def test_a_repeated_missing_reference_is_reported_once(self):
        errors = self._run("`${CLAUDE_PLUGIN_ROOT}/prompts/a.md` `${CLAUDE_PLUGIN_ROOT}/prompts/a.md`\n")
        self.assertEqual(len(errors), 1, errors)

    def test_references_directory_files_are_scanned(self):
        errors = self._run("`${CLAUDE_PLUGIN_ROOT}/prompts/focus/bug.md`\n", rel="references/flow.md")
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("references/flow.md", errors[0])


class PromptPathFormTest(unittest.TestCase):
    """プロンプトのパスを短い形（`prompts/...` / `focus/<name>.md` 等）で書かない（GitHub issue #282）.

    短い形に `${CLAUDE_PLUGIN_ROOT}/` だけを足すと `references/` が落ち, agent は最初の Read に
    失敗してプロンプト探しに 2〜4 往復を使う（reviewer 665 体中 39 体）。
    """

    SHORT = "- Read させる: `prompts/reviewer-common.md`\n"
    FULL = "- Read させる: `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`\n"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.real_root = v.ROOT
        self.addCleanup(lambda o=v.ROOT: setattr(v, "ROOT", o))
        v.ROOT = self.root
        self.plugin = self.root / "demo"
        _write(self.plugin, "references/prompts/reviewer-common.md", "# common\n")
        _write(self.plugin, "references/prompts/focus/bug.md", "# bug\n")
        _write(self.plugin, "references/prompts/explorer/flow.md", "# flow\n")

    def _run(self, files: dict[str, str]) -> list[str]:
        for rel, body in files.items():
            _write(self.plugin, rel, body)
        errors: list[str] = []
        v.check_prompt_path_form(self.plugin, errors)
        return errors

    def test_the_full_path_is_accepted(self):
        self.assertEqual(self._run({"skills/x/SKILL.md": self.FULL}), [])

    def test_the_short_path_in_skill_md_is_an_error(self):
        errors = self._run({"skills/x/SKILL.md": "# x\n\n" + self.SHORT})
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith("[prompt-path:demo] "), errors[0])
        self.assertIn("skills/x/SKILL.md:3", errors[0], "行番号が無いと直す場所が分からない")
        self.assertIn("`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` と書く", errors[0])

    def test_commands_agents_and_references_are_scanned(self):
        rels = ["commands/c.md", "agents/a.md", "references/flow.md", "references/sub/deep.md"]
        errors = self._run({rel: self.SHORT for rel in rels})
        self.assertEqual(len(errors), 4, errors)
        for rel in rels:
            self.assertTrue(any(f"demo/{rel}:1:" in e for e in errors), (rel, errors))

    def test_each_occurrence_is_reported(self):
        errors = self._run({"skills/x/SKILL.md": "`prompts/a.md` と `prompts/focus/<focus>.md`\n"})
        self.assertEqual(len(errors), 2, errors)

    def test_bare_fenced_and_relative_short_paths_are_errors(self):
        """散文・日本語の直後・フェンス内・`./` 始まりも, オーケストレーターが Read 先に使う."""
        body = ("- 正本 → prompts/focus/bug.md の区間を Read\n"
                "- 正本はprompts/a.md\n"
                "```\nRead prompts/b.md\n```\n"
                "- `./prompts/c.md`\n")
        errors = self._run({"skills/x/SKILL.md": body})
        self.assertEqual(len(errors), 4, errors)
        self.assertIn(": `prompts/focus/bug.md` は ", errors[0], "空白で区切らないと後ろの散文まで巻き込む")
        self.assertIn(": `prompts/a.md` は ", errors[1])
        self.assertIn("`./prompts/c.md` は `${CLAUDE_PLUGIN_ROOT}/references/prompts/c.md` と書く", errors[3])

    def test_a_path_starting_at_a_prompts_subdirectory_is_an_error(self):
        """`focus/<name>.md` は `prompts/` 相対の短い形. 足すと `references/prompts/` の両方が落ちる."""
        errors = self._run({"skills/x/SKILL.md": "`focus/<name>.md` と explorer/flow.md\n"})
        self.assertEqual(len(errors), 2, errors)
        self.assertIn("`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/<name>.md` と書く", errors[0])
        self.assertIn("`${CLAUDE_PLUGIN_ROOT}/references/prompts/explorer/flow.md` と書く", errors[1])

    def test_subdirectory_names_in_prose_are_not_paths(self):
        """サブディレクトリ名は散文の語と重なるので, `*.md` で終わらないもの（並記・ディレクトリへの言及）は拾わない."""
        self.assertEqual(self._run({"skills/x/SKILL.md":
                                    "explorer/reviewer の 2 層. `focus/` 配下. focus/angle の組\n"}), [])

    def test_a_mention_of_the_prompts_directory_is_an_error(self):
        """`prompts/` は語と紛れず, そこから `${CLAUDE_PLUGIN_ROOT}/prompts/` を組み立てうるのでディレクトリへの言及も止める."""
        errors = self._run({"skills/x/SKILL.md": "本文は `prompts/` 配下に置く\n"})
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("`${CLAUDE_PLUGIN_ROOT}/references/prompts/` と書く", errors[0])

    def test_templates_and_parent_relative_forms_are_short(self):
        """テンプレート表記は中に空白があっても 1 つのパス. `../` 始まりも cwd から解決されて外れる."""
        errors = self._run({"skills/x/SKILL.md": "`focus/<focus キー>.md` と ../prompts/a.md\n"})
        self.assertEqual(len(errors), 2, errors)
        self.assertIn("`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/<focus キー>.md` と書く", errors[0])
        self.assertIn("`../prompts/a.md` は `${CLAUDE_PLUGIN_ROOT}/references/prompts/a.md` と書く", errors[1])

    def test_a_path_ends_at_prose_and_markdown_delimiters(self):
        """パスの後ろの日本語・装飾・区切りを含めない（含めると修正案のパスが壊れる）."""
        body = ("prompts/a.mdの区間\n（prompts/b.md）\nprompts/c.md・prompts/d.md\nprompts/e.md:12\n"
                "**prompts/f.md**\n| prompts/g.md|\n[prompts/h.md]\nprompts/i.md, prompts/j.md;\n"
                "(prompts/k.md)\n")
        errors = self._run({"skills/x/SKILL.md": body})
        tokens = [e.split(": `", 1)[1].split("` は ", 1)[0] for e in errors]
        self.assertEqual(tokens, [f"prompts/{c}.md" for c in "abcdefghijk"])

    def test_prompts_inside_a_longer_name_or_path_is_not_short(self):
        """直前が英数・`_`・`-`・`.`（名前の一部）や `/`（長いパスの途中）の `prompts/` は短い形ではない."""
        self.assertEqual(self._run({"skills/x/SKILL.md":
                                    "`references/prompts/a.md` docs/prompts/b.md reviewer-prompts.md "
                                    "${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/bug.md "
                                    "subprompts/c.md v2prompts/c.md agent_prompts/c.md agent-prompts/d.md "
                                    "my.prompts/d.md pre-focus/e.md\n"}), [])

    def test_a_plugin_without_prompt_subdirectories_only_checks_prompts(self):
        """サブディレクトリが無ければ `prompts/` 側だけを見る（空の選択肢から `/x.md` を拾わない）."""
        shutil.rmtree(self.plugin / "references" / "prompts" / "focus")
        shutil.rmtree(self.plugin / "references" / "prompts" / "explorer")
        errors = self._run({"skills/x/SKILL.md": "see /tmp/x.md and focus/bug.md, `prompts/a.md`\n"})
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("`prompts/a.md`", errors[0])

    def test_the_prompts_directory_itself_is_not_scanned(self):
        """プロンプト本体. パスを組み立てて渡すのはオーケストレーターだけ."""
        self.assertEqual(self._run({"references/prompts/focus/bug.md": self.SHORT}), [])

    def test_design_notes_are_not_scanned(self):
        """実行時には読まない（.claude/rules/skills.md の design-notes の項）."""
        self.assertEqual(self._run({"references/design-notes/why.md": self.SHORT}), [])

    def test_a_plugin_without_a_prompts_directory_is_silent(self):
        """`prompts/` が何を指すか決まらないので見ない."""
        shutil.rmtree(self.plugin / "references" / "prompts")
        self.assertEqual(self._run({"skills/x/SKILL.md": self.SHORT}), [])

    def test_the_check_is_registered(self):
        """直接呼ぶテストだけでは, CHECKS から外れて検査が丸ごと黙っても気づけない."""
        self.assertIn(v.check_prompt_path_form, v.CHECKS)

    def test_the_real_plugin_has_no_short_path(self):
        """実リポジトリの code-review に短い形が残っていない（修正前は 107 件）.

        前提も表明する: `references/prompts/` が改名されると検査は即 return し, 空の結果で通ってしまう.
        """
        plugin = self.real_root / "code-review"
        self.assertTrue((plugin / "references" / "prompts").is_dir(), "前提: 検査対象のディレクトリ")
        full = [p for p in plugin.glob("skills/*/SKILL.md")
                if "${CLAUDE_PLUGIN_ROOT}/references/prompts/" in p.read_text(encoding="utf-8")]
        self.assertTrue(full, "前提: 正しい形が実データ（SKILL.md）にある")
        v.ROOT = self.real_root
        errors: list[str] = []
        v.check_prompt_path_form(plugin, errors)
        self.assertEqual(errors, [])


class RouterVisibleDescriptionsTest(unittest.TestCase):
    """スキル選択の一覧に実際に載る description の集合（GitHub issue #206）.

    **期待値は実装を呼ばずにテスト側で組み立てる**（このファイル冒頭の要件）。
    同名判定を実装から借りると「同名なら commands 側」という当の契約が
    自己整合して素通りする。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))

    def _plugin(self, name: str) -> Path:
        d = self.root / name
        (d / ".claude-plugin").mkdir(parents=True, exist_ok=True)
        (d / ".claude-plugin" / "plugin.json").write_text(
            json.dumps({"name": name, "version": "1.0.0"}), encoding="utf-8")
        return d

    def _command(self, plugin: Path, stem: str, desc: str) -> None:
        _write(plugin, f"commands/{stem}.md", f"---\ndescription: {desc}\n---\n\nbody\n")

    def _skill(self, plugin: Path, name: str, desc: str) -> None:
        _write(plugin, f"skills/{name}/SKILL.md",
               f"---\nname: {name}\ndescription: {desc}\n---\n\nbody\n")

    def _visible(self) -> dict[str, str]:
        return {label: text for label, _path, text in v.router_visible_descriptions()}

    def test_same_name_hides_the_skill_description(self):
        """同名ペアで載るのは commands 側だけ（#205 の 6/6 恒常 fail の原因）."""
        plug = self._plugin("demo")
        self._command(plug, "thing", "COMMAND SIDE")
        self._skill(plug, "thing", "SKILL SIDE")
        self.assertEqual(self._visible(), {"demo:thing": "COMMAND SIDE"})

    def test_differently_named_pairs_expose_both(self):
        """名前が衝突しなければ両方載る（同名時の非対称の裏取りになっている観測）."""
        plug = self._plugin("demo")
        self._command(plug, "do-thing", "COMMAND SIDE")
        self._skill(plug, "thing-doer", "SKILL SIDE")
        self.assertEqual(self._visible(),
                         {"demo:do-thing": "COMMAND SIDE", "demo:thing-doer": "SKILL SIDE"})

    def test_a_command_without_a_skill_is_counted(self):
        """command 単独のプラグイン（feature-dev / plugin-manager）も常駐する."""
        plug = self._plugin("demo")
        self._command(plug, "solo", "COMMAND SIDE")
        self.assertEqual(self._visible(), {"demo:solo": "COMMAND SIDE"})

    def test_a_directory_without_a_manifest_is_skipped(self):
        """docs/ や evals/ をプラグインとして数えない."""
        (self.root / "docs" / "commands").mkdir(parents=True)
        _write(self.root / "docs", "commands/x.md", "---\ndescription: NOT A PLUGIN\n---\n")
        self.assertEqual(self._visible(), {})

    def test_a_block_scalar_description_drops_the_indicator(self):
        """`description: >` の `>` は値ではないので字数に数えない."""
        plug = self._plugin("demo")
        _write(plug, "skills/folded/SKILL.md",
               "---\nname: folded\ndescription: >\n  first line\n  second line\n---\n\nbody\n")
        self.assertEqual(self._visible(), {"demo:folded": "first line second line"})

    # `disable-model-invocation: true` を付けたときの一覧（期待値は CC 2.1.355 の実測. GitHub issue #752 の表）

    def _disable(self, plugin: Path, rel: str, line: str = "disable-model-invocation: true") -> None:
        p = plugin / rel
        p.write_text(p.read_text(encoding="utf-8").replace("---\n", f"---\n{line}\n", 1), encoding="utf-8")

    def test_a_disabled_skill_without_a_command_is_hidden(self):
        plug = self._plugin("demo")
        self._skill(plug, "solo", "SKILL SIDE")
        self._disable(plug, "skills/solo/SKILL.md")
        self.assertEqual(self._visible(), {})

    def test_disabling_both_sides_of_a_same_name_pair_hides_it(self):
        plug = self._plugin("demo")
        self._command(plug, "thing", "COMMAND SIDE")
        self._skill(plug, "thing", "SKILL SIDE")
        self._disable(plug, "commands/thing.md")
        self._disable(plug, "skills/thing/SKILL.md")
        self.assertEqual(self._visible(), {})

    def test_disabling_only_the_same_name_skill_keeps_the_command(self):
        plug = self._plugin("demo")
        self._command(plug, "thing", "COMMAND SIDE")
        self._skill(plug, "thing", "SKILL SIDE")
        self._disable(plug, "skills/thing/SKILL.md")
        self.assertEqual(self._visible(), {"demo:thing": "COMMAND SIDE"})

    def test_disabling_only_the_same_name_command_reveals_the_skill(self):
        plug = self._plugin("demo")
        self._command(plug, "thing", "COMMAND SIDE")
        self._skill(plug, "thing", "SKILL SIDE")
        self._disable(plug, "commands/thing.md")
        self.assertEqual(self._visible(), {"demo:thing": "SKILL SIDE"})

    def test_disabling_an_aliased_skill_keeps_the_command(self):
        plug = self._plugin("demo")
        self._command(plug, "do-thing", "COMMAND SIDE")
        self._skill(plug, "thing-doer", "SKILL SIDE")
        self._disable(plug, "skills/thing-doer/SKILL.md")
        self.assertEqual(self._visible(), {"demo:do-thing": "COMMAND SIDE"})

    def test_every_true_spelling_cc_accepts_hides(self):
        plug = self._plugin("demo")
        for i, value in enumerate(("True", "yes", "ON", "1", "true  # 理由")):
            self._skill(plug, f"s{i}", "HIDDEN")
            self._disable(plug, f"skills/s{i}/SKILL.md", f"disable-model-invocation: {value}")
        self.assertEqual(self._visible(), {})

    def test_false_or_a_mention_in_the_body_does_not_hide(self):
        plug = self._plugin("demo")
        self._skill(plug, "off", "VISIBLE")
        self._disable(plug, "skills/off/SKILL.md", "disable-model-invocation: false")
        _write(plug, "skills/body/SKILL.md",
               "---\nname: body\ndescription: ALSO VISIBLE\n---\n\ndisable-model-invocation: true\n")
        self.assertEqual(self._visible(), {"demo:off": "VISIBLE", "demo:body": "ALSO VISIBLE"})


class DisabledPairTest(unittest.TestCase):
    """同名ペアの片方だけに `disable-model-invocation: true` が付いた状態（GitHub issue #800）."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.plugin = self.root / "demo"
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))

    def _run(self, *, command: bool, skill: bool, skill_dir: str = "thing") -> list[str]:
        def md(off: bool) -> str:
            return "---\ndescription: d\n" + ("disable-model-invocation: true\n" if off else "") + "---\n\nbody\n"
        _write(self.plugin, "commands/thing.md", md(command))
        _write(self.plugin, f"skills/{skill_dir}/SKILL.md", md(skill))
        warnings: list[str] = []
        v.check_disabled_pair(self.plugin, warnings)
        return warnings

    def test_only_the_skill_names_the_command_as_missing(self):
        warnings = self._run(command=False, skill=True)
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("disabled-pair:demo", warnings[0])
        self.assertIn("demo/commands/thing.md にも", warnings[0])

    def test_only_the_command_names_the_skill_as_missing(self):
        warnings = self._run(command=True, skill=False)
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("demo/skills/thing/SKILL.md にも", warnings[0])

    def test_both_or_neither_is_silent(self):
        self.assertEqual(self._run(command=True, skill=True), [])
        self.assertEqual(self._run(command=False, skill=False), [])

    def test_an_aliased_pair_is_not_checked(self):
        """別名のペアは skill だけ外す形が正しい."""
        self.assertEqual(self._run(command=False, skill=True, skill_dir="thing-doer"), [])

    def test_a_command_without_a_skill_is_not_checked(self):
        """対の skill が無い command は, 外しても付ける相手がいない."""
        self.assertEqual(self._run(command=True, skill=False, skill_dir="thing-doer"), [])


class ContextBudgetTest(unittest.TestCase):
    """常駐 description の予算（GitHub issue #206 で分母を実態に合わせた）.

    旧実装は `SKILL.md` だけを数えていたので、**同名 26 スキルぶんを過大計上する一方
    commands 側には上限が一つも掛かっていなかった**。そのずれは実際に空振りを生んで
    いる（`6138179` は削減 1,564 chars の 88%、`fa16377` は 722 chars の 80% が
    そもそも常駐しないテキストだった）。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))
        self.plugin = self.root / "demo"
        (self.plugin / ".claude-plugin").mkdir(parents=True)
        (self.plugin / ".claude-plugin" / "plugin.json").write_text(
            json.dumps({"name": "demo", "version": "1.0.0"}), encoding="utf-8")

    def _run(self) -> list[str]:
        warnings: list[str] = []
        v.check_context_budget(warnings)
        return warnings

    def _pair(self, name: str, cmd_len: int, skill_len: int) -> None:
        _write(self.plugin, f"commands/{name}.md",
               "---\ndescription: " + "c" * cmd_len + "\n---\n\nbody\n")
        _write(self.plugin, f"skills/{name}/SKILL.md",
               f"---\nname: {name}\ndescription: " + "s" * skill_len + "\n---\n\nbody\n")

    def test_a_shadowed_skill_description_is_not_measured(self):
        """同名 skill の description は常駐しないので上限を超えても鳴らない."""
        self._pair("thing", cmd_len=10, skill_len=v.SKILL_DESC_CHAR_LIMIT + 1)
        self.assertEqual(self._run(), [])

    def test_a_command_description_is_measured(self):
        """commands 側にも単体上限が掛かる（旧実装はここを一切見ていなかった）."""
        self._pair("thing", cmd_len=v.SKILL_DESC_CHAR_LIMIT + 1, skill_len=10)
        warnings = self._run()
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("commands/thing.md", warnings[0])

    def test_exactly_at_the_limit_is_accepted(self):
        """境界の片側だけ測ると `>` と `>=` の取り違えが素通りする."""
        self._pair("thing", cmd_len=v.SKILL_DESC_CHAR_LIMIT, skill_len=10)
        self.assertEqual(self._run(), [])

    def test_an_unshadowed_skill_description_is_measured(self):
        _write(self.plugin, "skills/solo/SKILL.md",
               "---\nname: solo\ndescription: " + "s" * (v.SKILL_DESC_CHAR_LIMIT + 1)
               + "\n---\n\nbody\n")
        warnings = self._run()
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("skills/solo/SKILL.md", warnings[0])

    def test_the_total_counts_only_what_resides(self):
        """合計は「commands 全部 + 非同名 skill」。同名 skill は分母に入れない."""
        self._pair("thing", cmd_len=100, skill_len=v.SKILL_DESC_TOTAL_LIMIT)
        self.assertEqual([w for w in self._run() if "合計" in w], [])

    def test_the_total_exactly_at_the_limit_is_accepted(self):
        """合計側も境界の片側だけ測ると `>` と `>=` の取り違えが素通りする."""
        half = v.SKILL_DESC_TOTAL_LIMIT // 2
        _write(self.plugin, "commands/a.md", "---\ndescription: " + "c" * half + "\n---\n")
        _write(self.plugin, "commands/b.md",
               "---\ndescription: " + "c" * (v.SKILL_DESC_TOTAL_LIMIT - half) + "\n---\n")
        self.assertEqual([w for w in self._run() if "合計" in w], [])

    def test_the_total_over_the_limit_warns(self):
        for i in range(3):
            _write(self.plugin, f"commands/c{i}.md",
                   "---\ndescription: " + "c" * (v.SKILL_DESC_TOTAL_LIMIT // 2) + "\n---\n")
        self.assertEqual(len([w for w in self._run() if "合計" in w]), 1)

    def test_the_repository_itself_is_within_the_budget(self):
        """**この分母に切り替えた時点で** repo 全体が予算内であること."""
        v.ROOT = self._orig
        self.assertEqual(self._run(), [])


class SameNameCommandSkillHopTest(unittest.TestCase):
    """同名 command の本文に SKILL.md への Read 誘導を必須にする（GitHub issue #219）.

    同名ペアは `Skill` tool で呼んでも command 本文が返る（#206 の本文版）。誘導が無いと
    model が記憶で手順を再現するか cache を `ls | head -1` で辞書順に掴む。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.plugin = Path(self._tmp.name) / "demo"
        _write(self.plugin, ".claude-plugin/plugin.json", '{"name": "demo", "version": "0.0.1"}')
        self._orig_root = v.ROOT
        v.ROOT = Path(self._tmp.name)
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig_root))
        for attr in ("COMMAND_SKILL_ALIASES", "ALIAS_COMMANDS_WITH_OWN_PROCEDURE"):
            self.addCleanup(setattr, v, attr, getattr(v, attr))
            setattr(v, attr, {})  # 本物の別名表に demo が無いことに頼らない
        _write(self.plugin, "skills/thing/SKILL.md", "---\ndescription: 説明 トリガー: 「A」\n---\n\n手順\n")

    def _cmd(self, body: str) -> None:
        _write(self.plugin, "commands/thing.md", f"---\ndescription: 説明 トリガー: 「A」\n---\n\n{body}\n")

    def test_a_horizontal_rule_in_the_body_does_not_hide_the_path(self):
        """frontmatter の切り出しは最初の閉じ区切りだけ。本文の `---` の前にある誘導を捨てない."""
        self._cmd("**まず `${CLAUDE_PLUGIN_ROOT}/skills/thing/SKILL.md` を Read し、その手順に従う**\n\n---\n\n補足")
        self.assertEqual(self._run(), [])

    def _run(self) -> list[str]:
        errors: list[str] = []
        v.check_same_name_command_reads_skill(self.plugin, errors)
        return errors

    def test_a_thin_wrapper_without_the_path_is_an_error(self):
        self._cmd("thing スキルを使って作業してください。")
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("[skill-hop-cmd:demo]", errors[0])
        self.assertIn("commands/thing.md", errors[0])

    def test_a_body_that_reads_the_skill_passes(self):
        self._cmd("**まず `${CLAUDE_PLUGIN_ROOT}/skills/thing/SKILL.md` を Read し、その手順に従う**")
        self.assertEqual(self._run(), [])

    def test_the_path_must_name_this_skill(self):
        """別 skill のパスでは通らない（`skills/` を含むだけでは足りない）."""
        self._cmd("`${CLAUDE_PLUGIN_ROOT}/skills/other/SKILL.md` を Read する")
        self.assertEqual(len(self._run()), 1)

    def test_the_path_in_the_frontmatter_does_not_count(self):
        """description に書いても本文には無いので誘導にならない."""
        _write(self.plugin, "commands/thing.md",
               "---\ndescription: skills/thing/SKILL.md を読む\n---\n\nthing スキルを使って\n")
        self.assertEqual(len(self._run()), 1)

    def test_a_command_without_a_same_name_skill_is_not_checked(self):
        _write(self.plugin, "commands/alone.md", "---\ndescription: x\n---\n\nalone スキルを使って\n")
        self._cmd("`${CLAUDE_PLUGIN_ROOT}/skills/thing/SKILL.md` を Read")
        self.assertEqual(self._run(), [])


class AliasCommandSkillHopTest(unittest.TestCase):
    """別名ペア（COMMAND_SKILL_ALIASES）の command 本文にも SKILL.md への Read 誘導を必須にする.

    `/commit` も `Skill dev-workflow:commit` も command 本文だけが返り、名前の違う skill の SKILL.md には
    届かない。誘導が無いと手順を記憶で再現する（同名ペアの #219 と同じ型）。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.plugin = Path(self._tmp.name) / "demo"
        _write(self.plugin, ".claude-plugin/plugin.json", '{"name": "demo", "version": "0.0.1"}')
        _write(self.plugin, "skills/thing/SKILL.md", "---\ndescription: 説明 トリガー: 「A」\n---\n\n手順\n")
        for attr, value in (
            ("ROOT", Path(self._tmp.name)),
            ("COMMAND_SKILL_ALIASES", {("demo", "do"): "thing", ("other", "do"): "thing"}),
            ("ALIAS_COMMANDS_WITH_OWN_PROCEDURE", {}),
        ):
            orig = getattr(v, attr)
            setattr(v, attr, value)
            self.addCleanup(setattr, v, attr, orig)

    def _cmd(self, body: str, name: str = "do") -> None:
        _write(self.plugin, f"commands/{name}.md", f"---\ndescription: 説明\n---\n\n{body}\n")

    def _run(self) -> list[str]:
        errors: list[str] = []
        v.check_same_name_command_reads_skill(self.plugin, errors)
        return errors

    def test_a_thin_alias_wrapper_without_the_path_is_an_error(self):
        self._cmd("thing スキルを使って作業してください。")
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("[skill-hop-cmd:demo]", errors[0])
        self.assertIn("別名の command（do → thing）", errors[0])
        self.assertIn("commands/do.md", errors[0])

    def test_an_alias_body_that_reads_the_skill_passes(self):
        self._cmd("**まず `${CLAUDE_PLUGIN_ROOT}/skills/thing/SKILL.md` を Read し、その手順に従う**")
        self.assertEqual(self._run(), [])

    def test_the_path_must_name_the_aliased_skill(self):
        """command 名のパス（`skills/do/SKILL.md`）では通らない。対応づけた skill の名前で見る."""
        self._cmd("`${CLAUDE_PLUGIN_ROOT}/skills/do/SKILL.md` を Read する")
        self.assertEqual(len(self._run()), 1)

    def test_a_command_with_its_own_procedure_is_exempt(self):
        v.ALIAS_COMMANDS_WITH_OWN_PROCEDURE = {("demo", "do"): "skill と別の手順"}
        self._cmd("## Step 1\n独自の手順")
        self.assertEqual(self._run(), [])

    def test_a_missing_aliased_skill_is_left_to_the_tools_check(self):
        """参照先 skill が無い対応づけは check_allowed_tools_pair が error にする（二重に数えない）."""
        v.COMMAND_SKILL_ALIASES = {("demo", "do"): "missing"}
        self._cmd("missing スキルを使って")
        self.assertEqual(self._run(), [])
        tools_errors: list[str] = []
        v.check_allowed_tools_pair(self.plugin, tools_errors)
        self.assertTrue(any("参照先 skill が存在しない" in e for e in tools_errors), tools_errors)

    def test_an_alias_without_its_command_file_is_silent(self):
        """対応表に残っていても command ファイルが無ければ黙る（読もうとして validator ごと落ちない）."""
        self.assertEqual(self._run(), [])

    def test_aliases_of_other_plugins_are_not_checked_here(self):
        v.COMMAND_SKILL_ALIASES = {("demo", "do"): "thing", ("other", "do2"): "thing"}
        self._cmd("`${CLAUDE_PLUGIN_ROOT}/skills/thing/SKILL.md` を Read")
        self._cmd("thing スキルを使って", name="do2")  # other の別名。demo の検査では見ない
        self.assertEqual(self._run(), [])

    def test_a_same_name_skill_wins_over_the_alias(self):
        """同名 skill があれば同名ペアとして見る（check_allowed_tools_pair と同じ同名優先）."""
        _write(self.plugin, "skills/do/SKILL.md", "---\ndescription: 説明 トリガー: 「A」\n---\n\n手順\n")
        self._cmd("`${CLAUDE_PLUGIN_ROOT}/skills/do/SKILL.md` を Read")
        self.assertEqual(self._run(), [])


class AliasExemptionsAreRealTest(unittest.TestCase):
    """除外は実在する別名ペアだけに付ける（対応表から消えた除外が残ると、何を外しているか分からなくなる）."""

    def test_every_exemption_is_an_alias_pair(self):
        for key, reason in v.ALIAS_COMMANDS_WITH_OWN_PROCEDURE.items():
            self.assertIn(key, v.COMMAND_SKILL_ALIASES, f"{key} は別名ペアではない")
            self.assertTrue(reason.strip(), f"{key} に除外の理由が無い")


class SameNameCommandTriggerTest(unittest.TestCase):
    """同名 command の description にも `トリガー:` を必須にする（GitHub issue #206）.

    同名ペアでは router に載るのは `commands/*.md` 側だけ（`router_visible_descriptions`）。
    SKILL.md にだけ `トリガー:` があっても選択挙動は変わらない。**SKILL 側の必須は残す** —
    `check_router_trigger_drift` が SKILL.md の `トリガー:` を入力にしており、移動すると
    その機械ガードが沈黙する（複製であって移動ではない）。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.plugin = Path(self._tmp.name) / "demo"
        _write(self.plugin, ".claude-plugin/plugin.json", '{"name": "demo", "version": "0.0.1"}')
        # エラー文は `relative_to(ROOT)` で相対化するので、一時ディレクトリを ROOT に向ける
        self._orig_root = v.ROOT
        v.ROOT = Path(self._tmp.name)
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig_root))

    def _md(self, desc: str) -> str:
        return f"---\ndescription: {desc}\n---\n\nbody\n"

    def _run(self) -> list[str]:
        errors: list[str] = []
        v.check_trigger_phrases(self.plugin, errors)
        return errors

    def test_a_same_name_command_without_a_trigger_is_an_error(self):
        _write(self.plugin, "skills/thing/SKILL.md", self._md("説明 トリガー: 「A」"))
        _write(self.plugin, "commands/thing.md", self._md("説明だけ"))
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("trigger-cmd:demo", errors[0])
        self.assertIn("commands/thing.md", errors[0])

    def test_a_same_name_command_with_a_trigger_is_clean(self):
        _write(self.plugin, "skills/thing/SKILL.md", self._md("説明 トリガー: 「A」"))
        _write(self.plugin, "commands/thing.md", self._md("説明 トリガー: 「A」"))
        self.assertEqual(self._run(), [])

    def test_a_command_without_a_same_name_skill_is_not_checked(self):
        """非同名の command は SKILL.md が router に見えるので対象外（欠陥が無い）."""
        _write(self.plugin, "skills/thing/SKILL.md", self._md("説明 トリガー: 「A」"))
        _write(self.plugin, "commands/other.md", self._md("説明だけ"))
        self.assertEqual(self._run(), [])

    def test_the_skill_side_requirement_is_kept(self):
        """複製であって移動ではない — SKILL 側の必須は残る（drift 検査の入力を消さない）."""
        _write(self.plugin, "skills/thing/SKILL.md", self._md("説明だけ"))
        _write(self.plugin, "commands/thing.md", self._md("説明 トリガー: 「A」"))
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("[trigger:demo]", errors[0])


class RouterTriggerDriftTest(unittest.TestCase):
    """同名ペアで `SKILL.md` のトリガーフレーズだけを直した変更の検出（issue #206 案 B）.

    水準は履歴で測って決めた: 素朴な案（トリガー代表語が command description にあるか）は
    同名 26 件中 12 件で鳴る一方、実害の無い対照群でも 10 件中 6 件で鳴って判別して
    いなかった。本検査は 498 コミット中 9 コミット・15 ペアで鳴り、**うち 1 件が
    #205 の混入コミット `a3c6ad3` そのもの**。

    比較基準の取得（`text_at_base`）は差し替える。ここで確かめたいのは git の引き方では
    なく「何に鳴って何に黙るか」の判断。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))
        self.plugin = self.root / "demo"
        (self.plugin / ".claude-plugin").mkdir(parents=True)
        (self.plugin / ".claude-plugin" / "plugin.json").write_text(
            json.dumps({"name": "demo", "version": "1.0.0"}), encoding="utf-8")
        self.base: dict[str, str] = {}
        self._orig_base = v.text_at_base
        v.text_at_base = lambda path: self.base.get(path.relative_to(v.ROOT).as_posix())
        self.addCleanup(lambda: setattr(v, "text_at_base", self._orig_base))

    def _md(self, desc: str) -> str:
        return f"---\ndescription: {desc}\n---\n\nbody\n"

    def _setup(self, *, cmd_now, cmd_base, skill_now, skill_base, name="thing",
               skill_dir=None) -> None:
        skill_dir = skill_dir or name
        _write(self.plugin, f"commands/{name}.md", self._md(cmd_now))
        _write(self.plugin, f"skills/{skill_dir}/SKILL.md", self._md(skill_now))
        if cmd_base is not None:
            self.base[f"demo/commands/{name}.md"] = self._md(cmd_base)
        if skill_base is not None:
            self.base[f"demo/skills/{skill_dir}/SKILL.md"] = self._md(skill_base)

    def _run(self) -> list[str]:
        warnings: list[str] = []
        v.check_router_trigger_drift(warnings)
        return warnings

    def test_a_trigger_added_only_to_the_skill_warns(self):
        """#205 の型: 逐語トリガーを SKILL.md にだけ足した変更."""
        self._setup(cmd_now="取り込む", cmd_base="取り込む",
                    skill_now="説明 トリガー: 「A」「B」", skill_base="説明 トリガー: 「A」")
        warnings = self._run()
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("router-drift", warnings[0])
        self.assertIn("'B'", warnings[0])
        self.assertIn("commands/thing.md", warnings[0])

    def test_a_trigger_removed_only_from_the_skill_warns(self):
        self._setup(cmd_now="取り込む", cmd_base="取り込む",
                    skill_now="説明 トリガー: 「A」", skill_base="説明 トリガー: 「A」「B」")
        self.assertEqual(len(self._run()), 1)

    def test_a_disabled_pair_is_silent(self):
        """command の description を直しても一覧に載らないので黙る（#800）."""
        self._setup(cmd_now="取り込む", cmd_base="取り込む",
                    skill_now="説明 トリガー: 「A」「B」", skill_base="説明 トリガー: 「A」")
        _write(self.plugin, "commands/thing.md",
               "---\ndescription: 取り込む\ndisable-model-invocation: true\n---\n\nbody\n")
        _write(self.plugin, "skills/thing/SKILL.md",
               "---\ndescription: 説明 トリガー: 「A」「B」\ndisable-model-invocation: true\n---\n\nbody\n")
        self.assertEqual(self._run(), [])

    def _disabled_alias(self) -> None:
        orig = v.COMMAND_SKILL_ALIASES
        self.addCleanup(lambda: setattr(v, "COMMAND_SKILL_ALIASES", orig))
        v.COMMAND_SKILL_ALIASES = {("demo", "do-thing"): "thing-doer"}
        self._setup(cmd_now="c トリガー: 「A」", cmd_base="c トリガー: 「A」",
                    skill_now="説明 トリガー: 「A」「B」", skill_base="説明 トリガー: 「A」",
                    name="do-thing", skill_dir="thing-doer")
        _write(self.plugin, "skills/thing-doer/SKILL.md",
               "---\ndescription: 説明 トリガー: 「A」「B」\ndisable-model-invocation: true\n---\n\nbody\n")

    def test_a_trigger_added_to_a_disabled_alias_skill_warns(self):
        """別名でも, skill を一覧から外したら command にも足さないと届かない（#800）."""
        self._disabled_alias()
        warnings = self._run()
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("commands/do-thing.md", warnings[0])

    def test_a_disabled_alias_skill_requires_a_trigger_on_the_command(self):
        """残した command に `トリガー:` が無ければ, 自然文で起動できない（#800）."""
        self._disabled_alias()
        errors: list[str] = []
        v.check_trigger_phrases(self.plugin, errors)
        self.assertEqual(errors, [])
        _write(self.plugin, "commands/do-thing.md", self._md("c"))
        v.check_trigger_phrases(self.plugin, errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("commands/do-thing.md", errors[0])

    def test_a_disabled_alias_skill_is_paired_with_its_own_command(self):
        """同じプラグインに別名のペアが複数あっても, 対の command を見る."""
        self._disabled_alias()
        v.COMMAND_SKILL_ALIASES = {("demo", "do-other"): "other-doer", ("demo", "do-thing"): "thing-doer"}
        _write(self.plugin, "commands/do-other.md", self._md("c トリガー: 「C」"))
        _write(self.plugin, "commands/do-thing.md", self._md("c"))
        errors: list[str] = []
        v.check_trigger_phrases(self.plugin, errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("commands/do-thing.md", errors[0])

    def test_editing_both_sides_is_silent(self):
        """対で直したなら黙る（案 A で決めた規約を満たしている）."""
        self._setup(cmd_now="取り込む NEW", cmd_base="取り込む",
                    skill_now="説明 トリガー: 「A」「B」", skill_base="説明 トリガー: 「A」")
        self.assertEqual(self._run(), [])

    def test_an_unchanged_trigger_set_is_silent(self):
        """散文だけ直したのは対象外（鳴らすと 44 件に膨らんで判別が落ちる）."""
        self._setup(cmd_now="取り込む", cmd_base="取り込む",
                    skill_now="説明を書き直した トリガー: 「A」", skill_base="説明 トリガー: 「A」")
        self.assertEqual(self._run(), [])

    def test_reordering_the_same_triggers_is_silent(self):
        """集合で比べる（並べ替えは選択挙動を変えない）."""
        self._setup(cmd_now="取り込む", cmd_base="取り込む",
                    skill_now="説明 トリガー: 「B」「A」", skill_base="説明 トリガー: 「A」「B」")
        self.assertEqual(self._run(), [])

    def test_a_differently_named_pair_is_silent(self):
        """非同名なら SKILL.md の description も router に載るので実害が無い."""
        self._setup(cmd_now="c", cmd_base="c",
                    skill_now="説明 トリガー: 「A」「B」", skill_base="説明 トリガー: 「A」",
                    name="do-thing", skill_dir="thing-doer")
        self.assertEqual(self._run(), [])

    def test_a_new_skill_is_silent(self):
        """基準に無い新規 skill は「直した」ではないので黙る."""
        self._setup(cmd_now="c", cmd_base="c",
                    skill_now="説明 トリガー: 「A」", skill_base=None)
        self.assertEqual(self._run(), [])

    def test_a_skill_without_a_trigger_section_is_silent(self):
        """`トリガー:` を持たない側は比較できない（不在は error 側の担当）."""
        self._setup(cmd_now="c", cmd_base="c",
                    skill_now="説明だけ", skill_base="説明 トリガー: 「A」")
        self.assertEqual(self._run(), [])

    def test_the_repository_is_clean_against_head(self):
        """作業ツリーと HEAD が同じなら鳴らない（毎ターン鳴る warning にしない）."""
        v.ROOT = self._orig
        v.text_at_base = self._orig_base
        self.assertEqual(self._run(), [])


class TriggerPhrasesTest(unittest.TestCase):
    """`トリガー:` 節の逐語フレーズ抽出."""

    def test_missing_section_is_none(self):
        self.assertIsNone(v.trigger_phrases("説明だけ"))

    def test_none_input_is_none(self):
        self.assertIsNone(v.trigger_phrases(None))

    def test_phrases_before_the_section_are_ignored(self):
        """`トリガー:` より前の鉤括弧はトリガーではない."""
        self.assertEqual(v.trigger_phrases("「用語」の説明 トリガー: 「A」"), frozenset({"A"}))

    def test_double_angle_brackets_are_collected(self):
        self.assertEqual(v.trigger_phrases("x トリガー: 『A』「B」"), frozenset({"A", "B"}))

    def test_a_section_without_phrases_is_an_empty_set(self):
        """空集合と None を潰さない（前者は「宣言はあるが空」）."""
        self.assertEqual(v.trigger_phrases("x トリガー: なし"), frozenset())


class MetricsVocabDriftTest(unittest.TestCase):
    """計測ストアの語彙と publish が送りうる名前の突き合わせ（GitHub issue #345）."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        self.store = Path(self._tmp.name) / "store"
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))
        for plugin in ("demo", "code-review"):
            _write(self.root, f"{plugin}/.claude-plugin/plugin.json", "{}")
        _write(self.root, "demo/skills/alpha/SKILL.md", "x")
        _write(self.root, "demo/commands/beta.md", "x")
        _write(self.root, "code-review/skills/self-review/SKILL.md", "x")
        _write(self.root, "code-review/references/prompts/focus/logic.md", "x")
        _write(self.root, "code-review/references/prompts/explorer/trace.md", "x")
        _write(self.root, "code-review/references/prompts/specialist/security.md", "x")

    def _store(self, parents=("demo:alpha", "demo:beta"),
               coverage=("logic", "trace", "security", "specialist-security")) -> None:
        _write(self.store, "vocab/string_values.txt",
               "# コメント\neffort low\n" + "".join(f"invocation.parent {p}\n" for p in parents))
        _write(self.store, "vocab/missing_coverage.txt",
               "# コメント\n" + "".join(f"{c}\n" for c in coverage))

    def _run(self, store: Path | None = None) -> list[str]:
        warnings: list[str] = []
        v.check_metrics_vocab_drift(warnings, store=self.store if store is None else store)
        return warnings

    def test_no_clone_is_silent(self):
        """clone が無い機（CI・他人の機）では何も出さない."""
        self.assertEqual(self._run(), [])

    def test_partial_clone_is_silent(self):
        """語彙ファイルが片方しか無い clone（古い版など）は判定せずに飛ばす."""
        for name in ("missing_coverage.txt", "string_values.txt"):
            with self.subTest(removed=name):
                self._store(parents=(), coverage=())
                (self.store / "vocab" / name).unlink()
                self.assertEqual(self._run(), [])

    def test_all_names_present_is_silent(self):
        self._store()
        self.assertEqual(self._run(), [])

    def test_missing_parent_is_reported_without_code_review(self):
        """欠けた skill / command 名を出す. code-review 自身は parent にならないので数えない."""
        self._store(parents=("demo:alpha",))
        warnings = self._run()
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("invocation.parent", warnings[0])
        self.assertIn("1 件", warnings[0])
        self.assertIn("demo:beta", warnings[0])
        self.assertNotIn("code-review:self-review", warnings[0])

    def test_parent_value_of_another_key_does_not_count(self):
        """別のパスの行に同じ値があっても, invocation.parent の値とは見なさない."""
        self._store(parents=("demo:alpha",))
        with (self.store / "vocab/string_values.txt").open("a", encoding="utf-8") as f:
            f.write("skill demo:beta\n")
        self.assertIn("demo:beta", " ".join(self._run()))

    def test_missing_focus_is_reported(self):
        """focus / explorer / specialist の各ディレクトリと, specialist の `specialist-<名前>` の綴りを見る."""
        full = ("logic", "trace", "security", "specialist-security")
        for absent in full:
            with self.subTest(absent=absent):
                self._store(coverage=tuple(c for c in full if c != absent))
                warnings = self._run()
                self.assertEqual(len(warnings), 1, warnings)
                self.assertIn("missing_coverage", warnings[0])
                self.assertIn(f": {absent}", warnings[0])

    def test_inline_comment_is_stripped(self):
        """値の後ろの `# 注記` は値に含めない（計測ストアの sanitize.py と同じ読み方）."""
        self._store(parents=())
        with (self.store / "vocab/string_values.txt").open("a", encoding="utf-8") as f:
            f.write("invocation.parent demo:alpha  # 注記\ninvocation.parent demo:beta # 注記\n")
        _write(self.store, "vocab/missing_coverage.txt",
               "logic  # 注記\ntrace\nsecurity\nspecialist-security # 注記\n")
        self.assertEqual(self._run(), [])

    def test_vocab_only_names_are_not_reported(self):
        """語彙にだけある値（改名前の旧名など）は意図して残すので出さない."""
        self._store(parents=("demo:alpha", "demo:beta", "old:gone"),
                    coverage=("logic", "trace", "security", "specialist-security", "gone"))
        self.assertEqual(self._run(), [])

    def test_tilde_path_hides_home(self):
        """ホーム配下は `~/` 始まりにし, 外はそのまま出す."""
        home = Path("/home/someone")
        self.assertEqual(v.tilde_path(home / ".claude/x.txt", home=home), "~/.claude/x.txt")
        self.assertEqual(v.tilde_path(Path("/srv/x.txt"), home=home), "/srv/x.txt")

    def test_env_points_at_the_store(self):
        """`store` を渡さなければ環境変数の場所を見る."""
        self._store(parents=())
        warnings: list[str] = []
        with unittest.mock.patch.dict(os.environ, {v.METRICS_STORE_ENV: str(self.store)}):
            v.check_metrics_vocab_drift(warnings)
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("demo:alpha", warnings[0])


class MetricsPayloadKeysTest(unittest.TestCase):
    """`## 16` の表のキー名と計測ストアの payload_keys の突き合わせ（GitHub issue #417）.

    期待値は表と語彙の文字列リテラルから組む（検査の解析部で期待値を作らない）.
    """

    DOC = textwrap.dedent("""\
        ## 15. 前の節

        | フィールド | 内容 |
        |---|---|
        | `outside` | 別の節の表は見ない |

        ## 16. payload 契約

        | フィールド | 意味 |
        |---|---|
        | `agents_abandoned` | 入れ子の子（語彙では dispatch.agents_abandoned） |

        ### 本体

        | フィールド | 内容 |
        |---|---|
        | `pr` | DENY_KEYS |
        | `effort` | 実行時の effort |
        | `duration_min` ほか `duration_*` | wildcard は見ない |
        | `blocker_count` / `major_count` | 1 行に 2 つ |
        | `measurement_gaps` | 配列 |

        | `schema` | 算出方法 |
        |---|---|
        | `1` | 値の表は見ない |
        | `enum_value` | 値の表は見ない |

        | サブフィールド | 内容 |
        |---|---|
        | `session` / `first_ts` | 入れ子 |

        ## 17. 次の節

        | フィールド | 内容 |
        |---|---|
        | `later` | 別の節の表は見ない |
        """)
    PRESENT = ("dispatch.agents_abandoned", "effort", "duration_min", "blocker_count", "major_count",
               "measurement_gaps", "tokens.session", "tokens.first_ts")
    SANITIZE = 'import os\nDENY_KEYS = frozenset({\n    "pr", "base",\n})\nOTHER = 1\n'

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        self.store = Path(self._tmp.name) / "store"
        self._orig = v.ROOT
        v.ROOT = self.root
        self.addCleanup(lambda: setattr(v, "ROOT", self._orig))
        _write(self.root, "code-review/references/orchestration-measurement.md", self.DOC)
        _write(self.store, "bin/sanitize.py", self.SANITIZE)

    def _keys(self, keys=PRESENT) -> None:
        _write(self.store, "vocab/payload_keys.txt", "# コメント\n" + "".join(f"{k}\n" for k in keys))

    def _run(self) -> list[str]:
        warnings: list[str] = []
        v.check_metrics_payload_keys(warnings, self.store)
        return warnings

    def test_contract_keys_are_read_from_field_tables_of_section_16(self):
        self.assertEqual(
            v.metrics_contract_keys(self.DOC),
            {"agents_abandoned", "pr", "effort", "duration_min", "blocker_count", "major_count",
             "measurement_gaps", "session", "first_ts"},
        )

    def test_all_keys_present_is_silent(self):
        """入れ子のパス・配列の `[]` は末尾一致で拾い, DENY_KEYS の `pr` は語彙に無くても出さない."""
        self._keys()
        self.assertEqual(self._run(), [])

    def test_missing_key_is_reported(self):
        for absent in self.PRESENT:
            with self.subTest(absent=absent):
                self._keys(tuple(k for k in self.PRESENT if k != absent))
                warnings = self._run()
                self.assertEqual(len(warnings), 1, warnings)
                self.assertIn("payload_keys", warnings[0])
                self.assertIn("1 件", warnings[0])
                name = absent.replace("[]", "").rsplit(".", 1)[-1]
                self.assertTrue(warnings[0].endswith(f": {name}"), warnings[0])

    def test_array_element_path_does_not_count_as_the_key(self):
        """`x[]` の行だけではキー `x` は残らない（sanitize.py は `x` の行で判定する）. `x[].y` の `y` は数える."""
        keys = tuple(k for k in self.PRESENT if k not in ("measurement_gaps", "effort"))
        self._keys(keys + ("measurement_gaps[]", "items[].effort"))
        warnings = self._run()
        self.assertEqual(len(warnings), 1, warnings)
        self.assertTrue(warnings[0].endswith(": measurement_gaps"), warnings[0])

    def test_prefix_of_a_path_does_not_count(self):
        """パスの途中の段（`tokens.session` の `tokens`）は末尾一致に当たらない."""
        self._keys(tuple(k for k in self.PRESENT if k != "effort") + ("effort.sub",))
        self.assertIn(": effort", " ".join(self._run()))

    def test_deny_key_is_reported_if_store_does_not_deny_it(self):
        """DENY_KEYS は計測ストアの sanitize.py から読む（複製を持たない）."""
        self._keys()
        _write(self.store, "bin/sanitize.py", 'DENY_KEYS = frozenset({"base"})\n')
        self.assertTrue(self._run()[0].endswith(": pr"))

    def test_section_at_end_of_file_is_read(self):
        """`## 16` が最後の節で, 表の行で終わる（末尾に改行も無い）文書も読む."""
        doc = "## 16. x\n\n| フィールド | 内容 |\n|---|---|\n| `effort` | 最後の行 |"
        self.assertEqual(v.metrics_contract_keys(doc), {"effort"})

    def test_table_before_any_section_is_not_read(self):
        """最初の `## ` より前の表は `## 16` の外."""
        doc = "| フィールド | 内容 |\n|---|---|\n| `before` | 節の外 |\n" + self.DOC
        self.assertNotIn("before", v.metrics_contract_keys(doc))

    def test_plain_set_deny_keys_is_read(self):
        """`frozenset(...)` で包まない集合の書き方も読む."""
        self._keys()
        _write(self.store, "bin/sanitize.py", 'DENY_KEYS = {"pr"}\n')
        self.assertEqual(self._run(), [])

    def test_unreadable_deny_keys_warns_and_skips(self):
        self._keys(())
        for body in ("OTHER = 1\n", "DENY_KEYS = frozenset({x})\n", "DENY_KEYS = frozenset({\n",
                     'DENY_KEYS = frozenset("pr")\n', 'DENY_KEYS = frozenset({"pr", 1})\n',
                     'DENY_KEYS = {[1]}\n'):
            with self.subTest(body=body):
                _write(self.store, "bin/sanitize.py", body)
                warnings = self._run()
                self.assertEqual(len(warnings), 1, warnings)
                self.assertIn("DENY_KEYS を読めない", warnings[0])
        (self.store / "bin/sanitize.py").unlink()
        self.assertIn("DENY_KEYS を読めない", " ".join(self._run()))

    def test_no_keys_file_or_doc_is_silent(self):
        """clone が無い機（CI・他人の機）と, 正本の文書が無い repo では何も出さない."""
        self.assertEqual(self._run(), [])
        self._keys(())
        (self.root / "code-review/references/orchestration-measurement.md").unlink()
        self.assertEqual(self._run(), [])

    def test_drift_check_runs_the_payload_check(self):
        """`check_metrics_vocab_drift` から呼ばれる（他の語彙ファイルが無くても走る）."""
        self._keys(())
        warnings: list[str] = []
        v.check_metrics_vocab_drift(warnings, store=self.store)
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("payload_keys", warnings[0])


class SplitSkillTest(unittest.TestCase):
    """phase ごとに分けた SKILL.md の上限と phase の鎖（#426）.

    期待値はテスト側の文字列リテラルと byte 数で組む（検査の解析部で期待値を作らない）.
    """

    REL = "demo/skills/demo/SKILL.md"
    REF = "skills/demo/references"
    HEADING = r"^## Phase (?P<num>\d+(?:\.\d+)?): "

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        for name in ("ROOT", "SPLIT_SKILLS", "SPLIT_SKILL_MAX_BYTES", "SPLIT_SKILL_PHASE_DIRS"):
            self.addCleanup(lambda n=name, o=getattr(v, name): setattr(v, n, o))
        v.ROOT = self.root
        v.SPLIT_SKILLS = ((self.REL, self.HEADING, "Phase {num}"),)
        v.SPLIT_SKILL_PHASE_DIRS = {}
        v.SPLIT_SKILL_MAX_BYTES = 2_000
        (self.root / "demo" / ".claude-plugin").mkdir(parents=True)
        (self.root / "demo" / ".claude-plugin" / "plugin.json").write_text("{}")

    def _read(self, f: str) -> str:
        return f"入ったら最初に `${{CLAUDE_PLUGIN_ROOT}}/{self.REF}/{f}` を Read する（本文はそのファイルにある）。\n"

    def _skill(self, phases: list[tuple[str, str]], extra: str = "") -> None:
        body = "---\nname: demo\n---\n\n# demo\n\n" + extra
        for num, f in phases:
            body += f"## Phase {num}: 段 {num}\n\n入口の条件: なし。\n\n" + self._read(f) + "\n---\n\n"
        _write(self.root, self.REL, body)

    def _phase(self, num: str, last: str, head: str | None = None, body: str = "本文\n") -> None:
        _write(self.root, f"demo/{self.REF}/phase-{num}.md",
               f"<!-- 正本依存のコメント -->\n{head or f'## Phase {num}: 段 {num}'}\n\n{body}\n{last}\n")

    def _three(self) -> None:
        self._skill([("1", "phase-1.md"), ("2", "phase-2.md"), ("3", "phase-3.md")])
        self._phase("1", "**次は Phase 2**（SKILL.md に戻る）")
        self._phase("2", "**次は Phase 3**")
        self._phase("3", "**ここで終わり**")

    def _run(self) -> list[str]:
        errors: list[str] = []
        v.check_split_skills(errors)
        return errors

    def test_closed_chain_passes(self):
        self._three()
        self.assertEqual(self._run(), [])

    def test_trailing_note_and_blank_lines_after_the_next_line_pass(self):
        self._three()
        p = self.root / "demo" / self.REF / "phase-2.md"
        p.write_text(p.read_text() + "\n\n")
        self.assertEqual(self._run(), [])

    def test_skill_md_at_the_limit_passes_and_one_byte_over_fails(self):
        self._three()
        path = self.root / self.REL
        base = path.read_bytes()
        path.write_bytes(base + b"x" * (2_000 - len(base)))
        self.assertEqual(self._run(), [])
        path.write_bytes(base + b"x" * (2_001 - len(base)))
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("2,001 byte", errors[0])
        self.assertIn(self.REL, errors[0])

    def test_counts_bytes_not_characters(self):
        """日本語は 1 字 3 byte. 字数では上限の内側でも byte で超えれば止める."""
        self._three()
        self._phase("2", "**次は Phase 3**", body="あ" * 700 + "\n")
        self.assertLess(len((self.root / "demo" / self.REF / "phase-2.md").read_text()), 2_000)
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("phase のファイル", errors[0])

    def test_missing_skill_md(self):
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("分けた SKILL.md が無い", errors[0])

    def test_no_phase_heading(self):
        _write(self.root, self.REL, "# demo\n\n## 段 1\n\n" + self._read("phase-1.md"))
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("見出しが 1 つも無い", errors[0])

    def test_zero_or_two_read_lines(self):
        self._three()
        path = self.root / self.REL
        text = path.read_text()
        text = text.replace(self._read("phase-1.md"), "")
        text = text.replace(self._read("phase-2.md"), self._read("phase-2.md") * 2)
        path.write_text(text)
        (self.root / "demo" / self.REF / "phase-1.md").unlink()   # Read されなくなったファイルは孤立の検査が拾う
        errors = self._run()
        self.assertEqual(len(errors), 2, errors)
        self.assertIn("「## Phase 1: 段 1」の下に Read の行が 0 本", errors[0])
        self.assertIn("「## Phase 2: 段 2」の下に Read の行が 2 本", errors[1])

    def test_read_line_after_a_higher_heading_is_not_counted(self):
        """phase の節は同じレベルの見出しで閉じる. 後ろの別の節に置いた Read の行は phase のものにしない."""
        self._skill([("1", "phase-1.md")])
        self._phase("1", "**ここで終わり**")
        path = self.root / self.REL
        path.write_text(path.read_text().replace(self._read("phase-1.md"), "") + "## 付録\n\n" + self._read("phase-1.md"))
        errors = self._run()
        errors = [e for e in errors if "Read されない" not in e]   # 付録の Read の行は phase のものではないので孤立は正しい
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("Read の行が 0 本", errors[0])

    def test_fenced_heading_and_read_line_are_not_counted(self):
        self._three()
        path = self.root / self.REL
        path.write_text(path.read_text() + "```\n## Phase 9: 例\n" + self._read("phase-1.md") + "```\n")
        self.assertEqual(self._run(), [])

    def test_orphan_file_in_references_is_an_error(self):
        """references/ にあるのにどの見出しからも Read されない md は, 検査も読み手も届かないので止める."""
        self._three()
        _write(self.root, f"demo/{self.REF}/sub/note.md", "## メモ\n")
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("demo/skills/demo/references/sub/note.md はどの phase の見出しからも Read されない", errors[0])

    def _three_in_steps(self) -> None:
        """phase ファイルを references/steps/ に置き, references/ の直下に phase でない参照文書を 1 本置く."""
        v.SPLIT_SKILL_PHASE_DIRS = {self.REL: "references/steps"}
        self.REF = "skills/demo/references/steps"
        self._three()
        _write(self.root, "demo/skills/demo/references/guide.md", "## 書き方\n")

    def test_reference_doc_outside_the_phase_dir_is_not_an_orphan(self):
        """phase の置き場を references/steps にした skill では, references/ 直下の参照文書を孤立に数えない."""
        self._three_in_steps()
        self.assertEqual(self._run(), [])

    def test_reference_doc_is_an_orphan_when_the_phase_dir_is_the_default(self):
        """置き場の一覧に載せなければ references/ 全体を見るので, 同じ参照文書が孤立になる."""
        self._three_in_steps()
        v.SPLIT_SKILL_PHASE_DIRS = {}
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("demo/skills/demo/references/guide.md はどの phase の見出しからも Read されない", errors[0])

    def test_orphan_inside_the_phase_dir_is_an_error(self):
        self._three_in_steps()
        _write(self.root, f"demo/{self.REF}/phase-9.md", "## Phase 9: 段 9\n")
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("demo/skills/demo/references/steps/phase-9.md はどの phase の見出しからも Read されない", errors[0])

    def test_read_target_outside_the_phase_dir_is_an_error(self):
        """references/ の中でも, 置き場（references/steps）の外の Read 先は phase ファイルにしない."""
        self._three_in_steps()
        path = self.root / self.REL
        path.write_text(path.read_text().replace(f"{self.REF}/phase-2.md", "skills/demo/references/guide.md"))
        (self.root / "demo" / self.REF / "phase-2.md").unlink()
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("demo/skills/demo/references/steps/ の外にある", errors[0])

    def test_split_skill_files_are_the_read_targets_only(self):
        """他の検査に渡す phase ファイルの集合は Read 先から作る（references/ 全体ではない）."""
        self._three()
        _write(self.root, f"demo/{self.REF}/note.md", "## メモ\n")
        names = [p.name for p in v.split_skill_files(self.root / "demo")]
        self.assertEqual(names, ["phase-1.md", "phase-2.md", "phase-3.md"])

    def test_split_skill_files_skip_missing_and_duplicate_targets(self):
        """不合格の Read 先は返さず, 2 つの phase が同じファイルを Read しても 1 回だけ返す."""
        self._three()
        (self.root / "demo" / self.REF / "phase-3.md").unlink()
        self.assertEqual([p.name for p in v.split_skill_files(self.root / "demo")], ["phase-1.md", "phase-2.md"])
        path = self.root / self.REL
        path.write_text(path.read_text().replace(f"{self.REF}/phase-3.md", f"{self.REF}/phase-2.md"))
        self.assertEqual([p.name for p in v.split_skill_files(self.root / "demo")], ["phase-1.md", "phase-2.md"])

    def test_split_skill_files_with_only_returns_that_skill_alone(self):
        """同じプラグインに分けた skill が 2 つあっても, only で指定した skill の phase ファイルだけを返す."""
        other = "demo/skills/other/SKILL.md"
        v.SPLIT_SKILLS = ((self.REL, self.HEADING, "Phase {num}"), (other, self.HEADING, "Phase {num}"))
        self._three()
        _write(self.root, other, "# other\n\n## Phase 1: 段 1\n\n"
               "入ったら最初に `${CLAUDE_PLUGIN_ROOT}/skills/other/references/o-1.md` を Read する\n")
        _write(self.root, "demo/skills/other/references/o-1.md", "## Phase 1: 段 1\n\n**ここで終わり**\n")
        self.assertEqual([p.name for p in v.split_skill_files(self.root / "demo", only=other)], ["o-1.md"])
        self.assertEqual([p.name for p in v.split_skill_files(self.root / "demo")],
                         ["phase-1.md", "phase-2.md", "phase-3.md", "o-1.md"])

    def test_heading_regex_matching_a_non_heading_line_does_not_crash(self):
        """一覧の正規表現が見出しでない行にも当たる形でも, 見出しの行だけを phase にする."""
        v.SPLIT_SKILLS = ((self.REL, r".*Phase (?P<num>\d+(?:\.\d+)?): ", "Phase {num}"),)
        self._three()
        path = self.root / self.REL
        path.write_text(path.read_text().replace("# demo\n", "# demo\n\n本文の Phase 9: 言及\n", 1))
        self.assertEqual(self._run(), [])

    def test_no_phase_heading_does_not_also_report_orphans(self):
        """見出しが無ければ phase の検査はそこで止める. references/ の md を孤立として重ねて出さない."""
        _write(self.root, self.REL, "# demo\n\n## 段 1\n\n" + self._read("phase-1.md"))
        self._phase("1", "**ここで終わり**")
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("見出しが 1 つも無い", errors[0])

    def test_phase_file_at_the_limit_passes(self):
        self._three()
        path = self.root / "demo" / self.REF / "phase-2.md"
        pad = 2_000 - len(path.read_bytes()) + len("本文".encode())
        self._phase("2", "**次は Phase 3**", body="x" * pad + "\n")
        self.assertEqual(len(path.read_bytes()), 2_000)
        self.assertEqual(self._run(), [])

    def test_outside_target_that_does_not_exist_is_one_error(self):
        """references/ の外の Read 先は, 実在しなくても「外にある」の 1 件で止める（中身を読みに行かない）."""
        self._three()
        path = self.root / self.REL
        path.write_text(path.read_text().replace(f"{self.REF}/phase-2.md", "references/none.md"))
        (self.root / "demo" / self.REF / "phase-2.md").unlink()
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("の外にある", errors[0])

    def test_missing_target(self):
        self._three()
        (self.root / "demo" / self.REF / "phase-2.md").unlink()
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("phase-2.md が無い", errors[0])

    def test_target_outside_the_skill_references(self):
        self._three()
        _write(self.root, "demo/references/phase-2.md", "## Phase 2: 段 2\n\n**次は Phase 3**\n")
        path = self.root / self.REL
        path.write_text(path.read_text().replace(f"{self.REF}/phase-2.md", "references/phase-2.md"))
        (self.root / "demo" / self.REF / "phase-2.md").unlink()
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("の外にある", errors[0])

    def test_two_phases_reading_the_same_file(self):
        self._three()
        path = self.root / self.REL
        path.write_text(path.read_text().replace(f"{self.REF}/phase-3.md", f"{self.REF}/phase-2.md"))
        (self.root / "demo" / self.REF / "phase-3.md").unlink()
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("「## Phase 3: 段 3」と「## Phase 2: 段 2」が同じ", errors[0])

    def test_first_heading_differs(self):
        self._three()
        self._phase("2", "**次は Phase 3**", head="## Phase 2: 改名した段")
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("最初の見出し「## Phase 2: 改名した段」", errors[0])

    def test_missing_next_line(self):
        self._three()
        self._phase("2", "おわり")
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("phase-2.md の末尾に「**次は <phase>**」", errors[0])

    def test_skipping_a_phase_breaks_the_chain(self):
        """#350 の型: Phase 1 の末尾が Phase 3 を指すと Phase 2 を飛ばす."""
        self._three()
        self._phase("1", "**次は Phase 3**")
        errors = self._run()
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("末尾は「次は Phase 3」", errors[0])
        self.assertIn("の次は Phase 2", errors[0])

    def test_last_phase_must_end_and_middle_must_not(self):
        self._three()
        self._phase("2", "**ここで終わり**")
        self._phase("3", "**次は Phase 4**")
        errors = self._run()
        self.assertEqual(len(errors), 2, errors)
        self.assertIn("phase-2.md の末尾は「ここで終わり」", errors[0])
        self.assertIn("の次は Phase 3", errors[0])
        self.assertIn("phase-3.md の末尾は「次は Phase 4」", errors[1])
        self.assertIn("無い（ここで終わり）", errors[1])

    def test_step_shaped_skill(self):
        """self-review の形（`### 1.4 ...` / `Step {num}`）でも同じ検査が通る（2 本目は一覧に 1 行足すだけ）."""
        v.SPLIT_SKILLS = ((self.REL, r"^### (?P<num>\d+(?:\.\d+)?)\.?\s", "Step {num}"),)
        body = "# demo\n\n## 実行手順\n\n"
        for num in ("1", "1.4", "2"):
            body += f"### {num}. 段 {num}\n\n" + self._read(f"step-{num}.md") + "\n"
        _write(self.root, self.REL, body)
        for num, last in (("1", "**次は Step 1.4**"), ("1.4", "**次は Step 2**"), ("2", "**ここで終わり**")):
            _write(self.root, f"demo/{self.REF}/step-{num}.md", f"### {num}. 段 {num}\n\n本文\n\n{last}\n")
        self.assertEqual(self._run(), [])

    def test_phase_file_reference_is_checked(self):
        """phase ファイルの `${CLAUDE_PLUGIN_ROOT}/...` も check_references が見る."""
        self._three()
        self._phase("2", "**次は Phase 3**", body="`${CLAUDE_PLUGIN_ROOT}/references/none.md` を読む\n")
        errors: list[str] = []
        v.check_references(self.root / "demo", errors)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("references/none.md", errors[0])
        self.assertIn("phase-2.md", errors[0])

    def test_phase_file_publish_is_collected(self):
        """Phase 7 の publish は phase ファイルへ移る. publisher として拾い続ける."""
        self._three()
        self._phase("3", "**ここで終わり**", body='event_bus_publish "demo:done" \'{}\'\n')
        self.assertIn(("demo", "demo:done"), v._collect_published_pairs())

    def test_phase_file_counts_for_tool_minimality(self):
        """本文が phase ファイルへ移っても, そこで使っているツールを未使用候補にしない."""
        _write(self.root, self.REL, "---\nname: demo\nallowed-tools:\n  - AskUserQuestion\n---\n\n"
               "## Phase 1: 段 1\n\n" + self._read("phase-1.md"))
        self._phase("1", "**ここで終わり**", body="AskUserQuestion で聞く\n")
        warnings: list[str] = []
        v.check_allowed_tools_minimality(self.root / "demo", warnings)
        self.assertEqual(warnings, [])

    def test_flow_text_restores_the_phase_body_once_in_place(self):
        """テスト補助 flow_text: phase の本文を Read の行の位置に 1 回だけ差し込み, phase ファイルの見出しは落とす."""
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from skill_flow import flow_text
        repo = SCRIPT.parents[2]
        skill = repo / "feature-dev" / "skills" / "feature-dev" / "SKILL.md"
        text = flow_text(skill)
        self.assertEqual(text.count("## Phase 5.3: "), 1)
        body = "### Step 3: 判定（fail-closed）"
        self.assertEqual(text.count(body), 1)
        self.assertLess(text.index("## Phase 5.3: "), text.index(body))
        self.assertLess(text.index(body), text.index("## Phase 5.5: "))
        other = repo / "code-review" / "skills" / "review-triage" / "SKILL.md"
        self.assertEqual(flow_text(other), other.read_text(encoding="utf-8"))

    def _unchained(self) -> None:
        self.addCleanup(lambda o=v.UNCHAINED_SPLIT_SKILLS: setattr(v, "UNCHAINED_SPLIT_SKILLS", o))
        v.UNCHAINED_SPLIT_SKILLS = frozenset({self.REL})

    def test_unchained_skill_does_not_need_the_next_line(self):
        """節を順に踏まない skill（hub のサブコマンド / #447）は, 節のファイルの末尾に「次は」を求めない."""
        self._skill([("1", "phase-1.md"), ("2", "phase-2.md")])
        self._phase("1", "末尾は本文のまま")
        self._phase("2", "**次は Phase 9**")   # 鎖を見ないので, 並びと合わない「次は」も止めない
        self.assertEqual(len(self._run()), 2)   # 一覧に無ければ, 同じファイルが鎖の error を 2 件出す
        self._unchained()
        self.assertEqual(self._run(), [])

    def test_unchained_skill_still_checks_the_rest(self):
        """鎖だけを外す. 上限・最初の見出し・孤立ファイルの検査は同じに掛ける."""
        self._unchained()
        self._skill([("1", "phase-1.md"), ("2", "phase-2.md")])
        self._phase("1", "本文", head="## Phase 1: 別の名前")
        self._phase("2", "本文", body="x" * 2_001 + "\n")
        _write(self.root, f"demo/{self.REF}/note.md", "## メモ\n")
        errors = self._run()
        self.assertEqual(len(errors), 3, errors)
        self.assertIn("最初の見出し「## Phase 1: 別の名前」が SKILL.md の「## Phase 1: 段 1」と違う", errors[0])
        self.assertIn("phase のファイル", errors[1])
        self.assertIn("note.md はどの phase の見出しからも Read されない", errors[2])

    def test_hub_heading_regex_takes_every_section_but_the_three_kept(self):
        """hub の一覧の正規表現は, SKILL.md に残す 3 節を除く `## ` 見出しを節にし, 名前を見出しの語で取る."""
        rel = "project-hub/skills/hub/SKILL.md"
        heading_re = next(h for r, h, _l in _load_module().SPLIT_SKILLS if r == rel)
        self.assertIn(rel, _load_module().UNCHAINED_SPLIT_SKILLS)
        pat = re.compile(heading_re)
        for line in ("## hub の役割", "## 共通", "## 自動の連絡（`approval_mode` が `auto` の PJ）", "### status", "# hub"):
            self.assertIsNone(pat.match(line), line)
        cases = {
            "## init `<PJ>`": "init",
            "## status": "status",
            "## close-sub `<Issue>`": "close-sub",
            "## サイドバーのグループ（`sidebar_group` が `on` の PJ）": "サイドバーのグループ",
            "## Issue の保守（repo hub だけ）": "Issue の保守",
            "## 共通の追記": "共通の追記",   # 残す節の名前で始まるだけの節は除外しない
        }
        for line, name in cases.items():
            m = pat.match(line)
            self.assertIsNotNone(m, line)
            self.assertEqual(m.group("num"), name)

    def test_start_heading_regex_takes_every_mode_but_the_workflow(self):
        """start の一覧の正規表現は, SKILL.md に残す「ワークフロー」を除く `## ` 見出しをモードの節にする（#447）."""
        rel = "issue-workflow/skills/start/SKILL.md"
        mod = _load_module()
        heading_re = next(h for r, h, _l in mod.SPLIT_SKILLS if r == rel)
        self.assertIn(rel, mod.UNCHAINED_SPLIT_SKILLS)
        self.assertEqual(mod.SPLIT_SKILL_PHASE_DIRS[rel], "references/modes")
        pat = re.compile(heading_re)
        for line in ("## ワークフロー", "### Phase F7: 進め方の確認", "# Session Start"):
            self.assertIsNone(pat.match(line), line)
        cases = {
            "## Quick Pick モード（BACKEND=linear・Issue ID なしブランチ）": "Quick Pick モード",
            "## 親 Issue 軽量サマリーモード（BACKEND=linear・子 Issue あり）": "親 Issue 軽量サマリーモード",
            "## ダッシュボードモード（BACKEND=local・main/master ブランチ時）": "ダッシュボードモード",
            "## Feature ブランチモード": "Feature ブランチモード",
            "## セッションコンテキスト書き出し（Feature ブランチモード共通）": "セッションコンテキスト書き出し",
            "## ワークフローの補足": "ワークフローの補足",   # 残す節の名前で始まるだけの節は除外しない
        }
        for line, name in cases.items():
            m = pat.match(line)
            self.assertIsNotNone(m, line)
            self.assertEqual(m.group("num"), name)

    def test_living_spec_heading_regex_takes_every_phase_but_phase_0(self):
        """living-spec の一覧の正規表現は, SKILL.md に残す Phase 0 を除く `## Phase N: ` をサブコマンドの節にする（#447）."""
        rel = "project-hub/skills/living-spec/SKILL.md"
        mod = _load_module()
        heading_re = next(h for r, h, _l in mod.SPLIT_SKILLS if r == rel)
        self.assertIn(rel, mod.UNCHAINED_SPLIT_SKILLS)
        self.assertEqual(mod.SPLIT_SKILL_PHASE_DIRS[rel], "references/subcommands")
        pat = re.compile(heading_re)
        for line in (
            "## Phase 0: 保存先確認 + サブコマンド判定",
            "## 共通手順: 書き込み前後の規律（Phase 4-6・8 が従う）",
            "### 6a. `spec <項目> <確度>` — 確度の更新",
            "### W1. 日付は Bash で取る",
            "## 処理フロー",
            "# Living Spec",
        ):
            self.assertIsNone(pat.match(line), line)
        cases = {
            "## Phase 1: init — 引数解析と slug / タイトルの確定": "1",
            "## Phase 4: oq — OQ 台帳への追加 / 一覧": "4",
            "## Phase 8: timeline — タイムラインへの 1 項目の append": "8",
            "## Phase 10: 後から足す節": "10",   # 0 で始まらない 2 桁は節にする
        }
        for line, num in cases.items():
            m = pat.match(line)
            self.assertIsNotNone(m, line)
            self.assertEqual(m.group("num"), num)

    def test_living_spec_reads_one_file_per_subcommand(self):
        """本物の living-spec の SKILL.md は, Phase 1・4〜8 の見出しごとにサブコマンドのファイルを 1 本ずつ読む（#447）."""
        rel = "project-hub/skills/living-spec/SKILL.md"
        mod = _load_module()
        entry = next(e for e in mod.SPLIT_SKILLS if e[0] == rel)
        base = "skills/living-spec/references/subcommands/"
        expected = [
            ("Phase 1", base + "init.md"),
            ("Phase 4", base + "oq.md"),
            ("Phase 5", base + "decision.md"),
            ("Phase 6", base + "spec.md"),
            ("Phase 7", base + "status.md"),
            ("Phase 8", base + "timeline.md"),
        ]
        got = [(name, [p for _i, p in reads]) for name, _h, reads in mod.split_skill_phases(mod.ROOT / entry[0], entry[1], entry[2])]
        self.assertEqual(got, [(name, [path]) for name, path in expected])

    def test_ui_verify_heading_regex_takes_only_step_3_modes(self):
        """ui-verify の一覧の正規表現は, Step 3 の `#### <モード> モード` だけを節にする（#447）."""
        rel = "dev-workflow/skills/ui-verify/SKILL.md"
        mod = _load_module()
        heading_re = next(h for r, h, _l in mod.SPLIT_SKILLS if r == rel)
        self.assertIn(rel, mod.UNCHAINED_SPLIT_SKILLS)
        self.assertEqual(mod.SPLIT_SKILL_PHASE_DIRS[rel], "references/modes")
        pat = re.compile(heading_re)
        for line in (
            "## 3つのモード",
            "### Step 3: モード別の実行",
            "### verify は実機 E2E（役割分担）",
            "#### dev server ライフサイクル（セッション中は保持する）",
            "##### (a) ブラウザ基盤の選択",
            "####verify モード",
        ):
            self.assertIsNone(pat.match(line), line)
        cases = {
            "#### verify モード（実機 E2E）": "verify",
            "#### tune モード": "tune",
            "#### snap モード": "snap",
        }
        for line, num in cases.items():
            m = pat.match(line)
            self.assertIsNotNone(m, line)
            self.assertEqual(m.group("num"), num)

    def test_ui_verify_reads_one_file_per_mode(self):
        """本物の ui-verify の SKILL.md は, Step 3 のモードの見出しごとにモードのファイルを 1 本ずつ読む（#447）."""
        rel = "dev-workflow/skills/ui-verify/SKILL.md"
        mod = _load_module()
        entry = next(e for e in mod.SPLIT_SKILLS if e[0] == rel)
        base = "skills/ui-verify/references/modes/"
        expected = [
            ("verify モード", base + "verify.md"),
            ("backend モード", base + "backend.md"),
            ("tune モード", base + "tune.md"),
            ("snap モード", base + "snap.md"),
        ]
        got = [(name, [p for _i, p in reads]) for name, _h, reads in mod.split_skill_phases(mod.ROOT / entry[0], entry[1], entry[2])]
        self.assertEqual(got, [(name, [path]) for name, path in expected])

    def test_real_repo_has_no_error(self):
        """本物の repo と既定の一覧・上限で error が出ない."""
        for name in ("ROOT", "SPLIT_SKILLS", "SPLIT_SKILL_MAX_BYTES", "SPLIT_SKILL_PHASE_DIRS"):
            setattr(v, name, getattr(_load_module(), name))
        v.ROOT = SCRIPT.parents[2]
        self.assertEqual(self._run(), [])

    def test_the_check_is_registered(self):
        """直接呼ぶテストだけでは, main() から外れて検査が丸ごと黙っても気づけない."""
        with unittest.mock.patch.object(v, "check_split_skills") as check, \
                unittest.mock.patch.object(sys, "argv", ["validate_plugin_quality.py", str(SCRIPT.parents[2] / "feature-dev")]), \
                unittest.mock.patch("sys.stdout"), unittest.mock.patch("sys.stderr"):
            v.ROOT = SCRIPT.parents[2]
            v.main()
        check.assert_called_once()


class SplitSkillPinGapTest(unittest.TestCase):
    """分けた skill で, 別のファイルが pin している節を引くのに pin を持たないファイル（#493）.

    期待する warning はテスト側でファイル名・行番号・節の文字列から組む（検査の抽出部で作らない）.
    """

    REL = "demo/skills/demo/SKILL.md"
    REF = "skills/demo/references"
    CANON = "docs/canon.md"
    PIN8 = "<!-- SSOT: docs/canon.md#8 @00000000 -->\n"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        for name in ("ROOT", "SPLIT_SKILLS"):
            self.addCleanup(lambda n=name, o=getattr(v, name): setattr(v, n, o))
        v.ROOT = self.root
        v.SPLIT_SKILLS = ((self.REL, r"^## Phase (?P<num>\d+): ", "Phase {num}"),)
        _write(self.root, self.CANON, "# canon\n\n## 8. 規則\n\n本文\n\n### 8.2 細則\n\n本文\n\n## 8.5. 別\n\n本文\n")

    def _skill(self, skill: str = "demo", phases: dict[str, str] | None = None, head: str = "") -> None:
        """SKILL.md と phase ファイル（{番号: 本文}）を書く. 既定は phase 1 が pin を持ち, phase 2 は本文だけ."""
        phases = phases if phases is not None else {"1": self.PIN8 + "規則の言い換え\n", "2": "本文\n"}
        rel = f"{skill}/skills/{skill}/SKILL.md"
        body = f"---\nname: {skill}\n---\n\n# {skill}\n\n{head}"
        for num, text in phases.items():
            body += (f"## Phase {num}: 段\n\n入ったら最初に `${{CLAUDE_PLUGIN_ROOT}}/skills/{skill}/references/"
                     f"phase-{num}.md` を Read する。\n\n")
            _write(self.root, f"{skill}/skills/{skill}/references/phase-{num}.md", f"## Phase {num}: 段\n\n{text}")
        _write(self.root, rel, body)

    def _run(self) -> list[str]:
        warnings: list[str] = []
        v.check_split_skill_pin_gaps(warnings)
        return warnings

    def _expected(self, file: str, line: int, anchor: str = "8") -> str:
        return (
            f"[split-skill-pin] {file}:{line} が {self.CANON} `## {anchor}` を引くが, "
            f"その節の pin が無い（同じ skill の別のファイルは持つ）. 節の中身を言い換えているなら "
            f"<!-- SSOT: {self.CANON}#{anchor} @00000000 --> を置き, 版上げの後に --update-ssot-pins で確定する. "
            f"指しているだけなら置かず, 正本のファイル名と節を別の行に書き分ける（docs/ssot-pin.md の判定と落とし穴）"
        )

    def test_sibling_section_pin_does_not_cover(self):
        """`## 8` の節は同じレベルの `## 8.5` の手前で終わる."""
        self._skill(phases={"1": "<!-- SSOT: docs/canon.md#8.5 @00000000 -->\n", "2": self.PIN8 + "canon.md `## 8.5`\n"})
        self.assertEqual(self._run(), [self._expected(f"demo/{self.REF}/phase-2.md", 4, "8.5")])

    def test_pin_to_a_missing_section_does_not_cover(self):
        missing = "<!-- SSOT: docs/canon.md#9 @00000000 -->\n"
        self._skill(phases={"1": "<!-- SSOT: docs/canon.md#8.2 @00000000 -->\n", "2": missing + "canon.md `### 8.2`\n"})
        self.assertEqual(self._run(), [self._expected(f"demo/{self.REF}/phase-2.md", 4, "8.2")])

    def test_plugin_root_reference_to_own_plugin_warns(self):
        pin = "<!-- SSOT: demo/references/guide.md#8 @00000000 -->\n"
        self._skill(phases={"1": pin, "2": "本文\n`${CLAUDE_PLUGIN_ROOT}/references/guide.md` の `## 8`\n"})
        self.assertEqual(self._run(), [self._expected(f"demo/{self.REF}/phase-2.md", 4).replace(
            self.CANON, "demo/references/guide.md")])

    def test_plugin_root_reference_in_another_plugin_is_quiet(self):
        pin = "<!-- SSOT: other/references/guide.md#8 @00000000 -->\n"
        self._skill(phases={"1": pin, "2": "`${CLAUDE_PLUGIN_ROOT}/references/guide.md` の `## 8`\n"})
        self.assertEqual(self._run(), [])

    def test_relative_reference_warns(self):
        self._skill(phases={"1": self.PIN8, "2": "../../docs/canon.md `## 8`\n"})
        self.assertEqual(self._run(), [self._expected(f"demo/{self.REF}/phase-2.md", 3)])

    def test_parent_section_pin_covers_the_child_section(self):
        child = "<!-- SSOT: docs/canon.md#8.2 @00000000 -->\n"
        self._skill(phases={"1": child, "2": self.PIN8 + "canon.md `### 8.2`\n"})
        self.assertEqual(self._run(), [])
        self._skill(phases={"1": child, "2": "<!-- SSOT: docs/canon.md#8.5 @00000000 -->\ncanon.md `### 8.2`\n"})
        self.assertEqual(self._run(), [self._expected(f"demo/{self.REF}/phase-2.md", 4, "8.2")])

    def test_whole_file_pin_in_the_same_file_covers_the_section(self):
        whole = "<!-- SSOT: docs/canon.md @00000000 -->\n"
        self._skill(phases={"1": self.PIN8, "2": whole + "canon.md `## 8`\n"})
        self.assertEqual(self._run(), [])

    def test_anchor_with_trailing_dot_is_the_same_section(self):
        self._skill(phases={"1": self.PIN8, "2": "<!-- SSOT: docs/canon.md#8. @00000000 -->\ncanon.md `## 8`\n"})
        self.assertEqual(self._run(), [])
        self._skill(phases={"1": "<!-- SSOT: docs/canon.md#8. @00000000 -->\n", "2": "canon.md `## 8`\n"})
        self.assertEqual(self._run(), [self._expected(f"demo/{self.REF}/phase-2.md", 3)])

    def test_longer_file_name_ending_in_the_name_is_quiet(self):
        self._skill(phases={"1": self.PIN8, "2": "mycanon.md `## 8`\nmy-canon.md `## 8`\n"})
        self.assertEqual(self._run(), [])

    def test_same_name_in_another_directory_is_quiet(self):
        self._skill(phases={"1": self.PIN8, "2": "other/canon.md `## 8`\n"})
        self.assertEqual(self._run(), [])

    def test_path_qualified_reference_to_the_canonical_warns(self):
        self._skill(phases={"1": self.PIN8, "2": "本文\ndocs/canon.md `## 8`\n"})
        self.assertEqual(self._run(), [self._expected(f"demo/{self.REF}/phase-2.md", 4)])

    def test_name_glued_to_japanese_text_warns(self):
        self._skill(phases={"1": self.PIN8, "2": "正本はcanon.mdの## 8. 規則\n"})
        self.assertEqual(self._run(), [self._expected(f"demo/{self.REF}/phase-2.md", 3)])

    def test_name_at_the_end_of_a_sentence_warns(self):
        self._skill(phases={"1": self.PIN8, "2": "`## 8` の規則は canon.md.\n"})
        self.assertEqual(self._run(), [self._expected(f"demo/{self.REF}/phase-2.md", 3)])

    def test_reference_without_pin_warns_once_at_first_line(self):
        self._skill(phases={"1": self.PIN8, "2": "一行目\n規則を書く（canon.md `## 8`）\nまた canon.md `## 8` の話\n"})
        self.assertEqual(self._run(), [self._expected(f"demo/{self.REF}/phase-2.md", 4)])

    def test_anchor_before_file_name_also_warns(self):
        self._skill(phases={"1": self.PIN8, "2": "`## 8` の規則（canon.md）\n"})
        self.assertEqual(self._run(), [self._expected(f"demo/{self.REF}/phase-2.md", 3)])

    def test_reference_in_skill_md_warns(self):
        self._skill(head="冒頭で canon.md `## 8` を言い換える\n\n")
        self.assertEqual(self._run(), [self._expected(self.REL, 7)])

    def test_file_holding_the_pin_is_quiet(self):
        self._skill(phases={"1": self.PIN8 + "canon.md `## 8` の言い換え\n", "2": self.PIN8 + "canon.md `## 8`\n"})
        self.assertEqual(self._run(), [])

    def test_section_no_file_of_the_skill_pins_is_quiet(self):
        self._skill(phases={"1": "canon.md `## 8` の言い換え\n", "2": "canon.md `## 8`\n"})
        self.assertEqual(self._run(), [])

    def test_neighbouring_section_numbers_do_not_match(self):
        self._skill(phases={"1": self.PIN8, "2": "canon.md `## 8.5`\ncanon.md `## 80`\ncanon.md `## 18`\n"})
        self.assertEqual(self._run(), [])

    def test_heading_style_reference_with_title_matches(self):
        self._skill(phases={"1": self.PIN8, "2": "canon.md の ## 8. 規則 に従う\n"})
        self.assertEqual(self._run(), [self._expected(f"demo/{self.REF}/phase-2.md", 3)])

    def test_file_name_or_anchor_alone_is_quiet(self):
        self._skill(phases={"1": self.PIN8, "2": "canon.md を読む\n`## 8` の話\nother.md `## 8`\n"})
        self.assertEqual(self._run(), [])

    def test_reference_inside_fence_is_quiet(self):
        self._skill(phases={"1": self.PIN8, "2": "```\ncanon.md `## 8`\n```\n"})
        self.assertEqual(self._run(), [])

    def test_whole_file_pin_is_not_demanded(self):
        self._skill(phases={"1": "<!-- SSOT: docs/canon.md @00000000 -->\n", "2": "canon.md `## 8`\n"})
        self.assertEqual(self._run(), [])

    def test_pin_in_fence_does_not_count_as_held_or_pinned(self):
        fenced = "```\n" + self.PIN8 + "```\n"
        self._skill(phases={"1": self.PIN8, "2": fenced + "canon.md `## 8`\n"})
        self.assertEqual(self._run(), [self._expected(f"demo/{self.REF}/phase-2.md", 6)])
        self._skill(phases={"1": fenced, "2": "canon.md `## 8`\n"})
        self.assertEqual(self._run(), [])

    def test_canonical_inside_the_skill_is_not_demanded_of_itself(self):
        canon = f"demo/{self.REF}/phase-2.md"
        self._skill(phases={"1": f"<!-- SSOT: {canon}#規則 @00000000 -->\n", "2": "## 規則\n\nphase-2.md `## 規則` は自分\n"})
        self.assertEqual(self._run(), [])

    def test_pins_of_another_split_skill_do_not_count(self):
        other = "other/skills/other/SKILL.md"
        v.SPLIT_SKILLS = (*v.SPLIT_SKILLS, (other, r"^## Phase (?P<num>\d+): ", "Phase {num}"))
        self._skill(phases={"1": "本文\n", "2": "canon.md `## 8`\n"})
        self._skill("other", phases={"1": self.PIN8})
        self.assertEqual(self._run(), [])

    def test_missing_skill_md_is_skipped(self):
        self.assertEqual(self._run(), [])

    def test_real_repo_has_no_warning(self):
        """本物の repo と既定の一覧で warning が出ない（#489 で pin を足し終えた状態）."""
        v.SPLIT_SKILLS = _load_module().SPLIT_SKILLS
        v.ROOT = SCRIPT.parents[2]
        self.assertEqual(self._run(), [])

    def test_the_check_is_registered(self):
        """直接呼ぶテストだけでは, main() から外れて検査が丸ごと黙っても気づけない."""
        with unittest.mock.patch.object(v, "check_split_skill_pin_gaps") as check, \
                unittest.mock.patch.object(sys, "argv", ["validate_plugin_quality.py", str(SCRIPT.parents[2] / "feature-dev")]), \
                unittest.mock.patch("sys.stdout"), unittest.mock.patch("sys.stderr"):
            v.ROOT = SCRIPT.parents[2]
            v.main()
        check.assert_called_once()


class ReviewMissesTest(unittest.TestCase):
    """見逃しの台帳の検査（GitHub issue #872）."""

    LEDGER = ".claude-plugin/review-misses.json"
    RULE = "demo/references/rule.md"
    TESTS = ".claude-plugin/scripts/tests/test_demo.py"

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        patcher = unittest.mock.patch.object(v, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        _write(self.root, "code-review/scripts/lib/review_miss.py",
               'ROLES = {"other": "x"}\nLABELS = CATEGORIES = {\n    "not-opened": "a",\n    "judged-ok": "b",\n}\n')
        _write(self.root, self.RULE, "# 決まり\n\n- **リンク先を 1 段読む**: 規約の文書を開く\n")
        _write(self.root, self.TESTS, """
            import unittest

            class LinkTest(unittest.TestCase):
                def test_reads_the_link(self):
                    pass

                def test_reads_nothing_else(self):
                    pass

            class OtherTest(unittest.TestCase):
                def test_other(self):
                    pass
            """)
        self.ledger()

    def row(self, **change) -> dict:
        return {"issue": 7, "miss": "リンク先を読まない", "category": "not-opened",
                "rule": {"file": self.RULE, "text": "**リンク先を 1 段読む**"},
                "test": "test_demo.py::LinkTest.test_reads_the_link", **change}

    def ledger(self, *rows) -> None:
        _write(self.root, self.LEDGER, json.dumps({"misses": list(rows) or [self.row()]}, ensure_ascii=False))

    def errors(self) -> list[str]:
        out: list[str] = []
        v.check_review_misses(out)
        return out

    def assert_one(self, *parts: str) -> None:
        got = self.errors()
        self.assertEqual(len(got), 1, got)
        for part in ("[review-misses]", *parts):
            self.assertIn(part, got[0])

    def test_rule_and_test_in_place(self):
        self.assertEqual(self.errors(), [])
        self.ledger(self.row(test=None))
        self.assertEqual(self.errors(), [])

    def test_removed_rule(self):
        _write(self.root, self.RULE, "# 決まり\n")
        self.assert_one("0 回出る", self.RULE, "1 件目（#7 リンク先を読まない）")
        (self.root / self.RULE).unlink()
        self.assert_one("ファイルが無い", self.RULE)

    def test_rule_written_twice_cannot_be_watched(self):
        path = self.root / self.RULE
        path.write_text(path.read_text(encoding="utf-8") * 2, encoding="utf-8")
        self.assert_one("2 回出る")

    def test_removed_test(self):
        path = self.root / self.TESTS
        body = path.read_text(encoding="utf-8")
        for name, text in (("改名", body.replace("test_reads_the_link", "test_reads")),
                           ("別のクラスへ移動", body.replace("LinkTest", "MovedTest")),
                           ("コメントだけ残る", body.replace("def test_reads_the_link(self):", "# def test_reads_the_link(self):\n    def helper(self):")),
                           ("メソッドを常に飛ばす", body.replace("    def test_reads_the_link", "    @unittest.skip('後で')\n    def test_reads_the_link")),
                           ("クラスを常に飛ばす", body.replace("class LinkTest", "@skip('後で')\nclass LinkTest")),
                           ("本体の先頭で飛ばす", body.replace("link(self):\n", "link(self):\n        '''説明.'''\n        self.skipTest('後で')\n")),
                           ("本体の先頭で SkipTest を投げる", body.replace("link(self):\n", "link(self):\n        raise unittest.SkipTest('後で')\n")),
                           ("定数の条件で飛ばす", body.replace("    def test_reads_the_link", "    @unittest.skipIf(True, 'x')\n    def test_reads_the_link")),
                           ("定数の条件で走らせない", body.replace("    def test_reads_the_link", "    @unittest.skipUnless(False, 'x')\n    def test_reads_the_link")),
                           ("失敗しても通る", body.replace("    def test_reads_the_link", "    @unittest.expectedFailure\n    def test_reads_the_link")),
                           ("同名のクラスで上書き", body + "\nclass LinkTest(unittest.TestCase):\n    pass\n"),
                           ("代入で上書き", body.replace("    def test_reads_nothing_else", "    test_reads_the_link = None\n\n    def test_reads_nothing_else")),
                           ("TestCase を継がない", body.replace("class LinkTest(unittest.TestCase)", "class LinkTest")),
                           ("構文が壊れた", body + "def (\n")):
            with self.subTest(name):
                path.write_text(text, encoding="utf-8")
                self.assert_one("再発を確かめるテストが無い", "LinkTest.test_reads_the_link")
        path.unlink()
        self.assert_one("再発を確かめるテストが無い")

    def test_test_that_can_still_fail(self):
        path = self.root / self.TESTS
        body = path.read_text(encoding="utf-8")
        for line in ("@unittest.skipIf(False, 'x')", "@unittest.skipUnless(True, 'x')", "@unittest.skipIf(sys.platform == 'win32', 'x')", "@helper"):
            with self.subTest(line):
                path.write_text(body.replace("    def test_reads_the_link", f"    {line}\n    def test_reads_the_link"), encoding="utf-8")
                self.assertEqual(self.errors(), [])
        for name, text in (("async", body.replace("def test_reads_the_link", "async def test_reads_the_link")),
                           ("後ろに別の名前の代入", body.replace("    def test_reads_nothing_else", "    other = None\n\n    def test_reads_nothing_else"))):
            with self.subTest(name):
                path.write_text(text, encoding="utf-8")
                self.assertEqual(self.errors(), [])

    def test_rule_inside_an_html_comment_does_not_count(self):
        _write(self.root, self.RULE, "# 決まり\n\n<!-- 止めた\n- **リンク先を 1 段読む**: 規約の文書を開く\n-->\n")
        self.assert_one("HTML コメントの外に 0 回出る")
        _write(self.root, self.RULE, "<!-- a -->\n- **リンク先を 1 段読む**: 規約の文書を開く\n<!-- b -->\n")
        self.assertEqual(self.errors(), [])

    def test_test_reference_form(self):
        for ref in ("", "test_demo.py", "test_demo.py::test_reads_the_link", "../tests/test_demo.py::LinkTest.test_reads_the_link"):
            with self.subTest(ref):
                self.ledger(self.row(test=ref))
                self.assert_one("再発を確かめるテストが無い")

    def test_every_row_is_checked(self):
        self.ledger(self.row(), self.row(issue=8, test="test_demo.py::LinkTest.test_gone"),
                    self.row(issue=9, rule={"file": self.RULE, "text": "無い文"}))
        got = self.errors()
        self.assertEqual(len(got), 2, got)
        self.assertIn("2 件目（#8", got[0])
        self.assertIn("3 件目（#9", got[1])

    def test_category_comes_from_the_script(self):
        self.ledger(self.row(category="other"))
        self.assert_one("区分 `other`")
        (self.root / "code-review/scripts/lib/review_miss.py").unlink()
        self.assert_one("CATEGORIES を読めない")

    def test_malformed_row(self):
        short = self.row()
        del short["test"]
        for bad in ("x", short, self.row(extra=1), self.row(issue="7"), self.row(issue=True), self.row(miss=" "),
                    self.row(category=None), self.row(test=1), self.row(rule="x"), self.row(rule={"file": self.RULE}),
                    self.row(rule={"file": self.RULE, "text": ""}),
                    self.row(rule={"file": str(self.root / self.RULE), "text": "**リンク先を 1 段読む**"}),
                    self.row(rule={"file": f"demo/../{self.RULE}", "text": "**リンク先を 1 段読む**"})):
            with self.subTest(bad=bad):
                self.ledger(bad)
                self.assert_one("行の形が違う", "1 件目")

    def test_ledger_that_cannot_be_read(self):
        for body in ("{", "[]", "{}", '{"misses": []}', '{"misses": {}}'):
            with self.subTest(body):
                _write(self.root, self.LEDGER, body)
                self.assert_one("台帳")
        (self.root / self.LEDGER).unlink()
        self.assert_one("台帳を読めない")

    def test_the_check_is_registered(self):
        """直接呼ぶテストだけでは, main() から外れて検査が丸ごと黙っても気づけない."""
        with unittest.mock.patch.object(v, "ROOT", SCRIPT.parents[2]), \
                unittest.mock.patch.object(v, "check_review_misses") as check, \
                unittest.mock.patch.object(sys, "argv", ["validate_plugin_quality.py", str(SCRIPT.parents[2] / "feature-dev")]), \
                unittest.mock.patch("sys.stdout"), unittest.mock.patch("sys.stderr"):
            v.main()
        check.assert_called_once()


class EventBusSyncTest(unittest.TestCase):
    """実 publish される event と docs/event-bus.md・INDEX.md の表の照合.

    publish の走査は差し替え、表の 2 ファイルだけを一時ディレクトリに置く。検査が別の
    ファイルを読むと、publish した event が全部「未記載」になるか、ファイル欠落になる。
    """

    PAIRS = {("code-review", "review:completed"), ("dev-workflow", "commit:created")}

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        for name in ("EVENT_BUS_DOC", "INDEX_MD", "_collect_published_pairs", "_collect_index_publishes"):
            self.addCleanup(lambda n=name, o=getattr(v, name): setattr(v, n, o))
        v.EVENT_BUS_DOC = self.root / "docs" / "event-bus.md"
        v.INDEX_MD = self.root / "INDEX.md"
        v._collect_published_pairs = lambda: set(self.PAIRS)
        v._collect_index_publishes = lambda: set(self.PAIRS)

    @staticmethod
    def _table(*events: str) -> str:
        rows = "\n".join(f"| `{e}` | x | y |" for e in events)
        return "| イベント | publisher | subscriber |\n|---|---|---|\n" + rows + "\n"

    def _run(self, doc_events: tuple[str, ...] | None) -> list[str]:
        _write(self.root, "INDEX.md", self._table("review:completed", "commit:created"))
        if doc_events is not None:
            _write(self.root, "docs/event-bus.md",
                   "# Event Bus\n\n## イベント命名規約とイベント表（正本）\n\n" + self._table(*doc_events)
                   + "\n## デバッグ\n\n" + self._table("example:shown"))
        errors: list[str] = []
        v.check_event_bus_sync(errors)
        return errors

    def test_matching_tables_pass(self):
        self.assertEqual(self._run(("review:completed", "commit:created")), [])

    def test_published_event_missing_from_event_bus_doc_is_caught(self):
        errors = self._run(("review:completed",))
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("commit:created", errors[0])
        self.assertIn("docs/event-bus.md", errors[0])

    def test_unpublished_event_in_event_bus_doc_is_caught(self):
        errors = self._run(("review:completed", "commit:created", "issue:completed"))
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("issue:completed", errors[0])

    def test_tables_outside_the_canonical_section_are_ignored(self):
        """正本の節の外にある例の表（デバッグの節の `example:shown`）は照合しない."""
        self.assertEqual(self._run(("review:completed", "commit:created")), [])
        self.assertNotIn("example:shown", v._events_in_table(v.EVENT_BUS_DOC, v.EVENT_BUS_TABLE_SECTION))

    def test_a_renamed_canonical_section_reports_every_event_as_missing(self):
        """正本の節の見出しが変わっても、例外で止まらず、全部の event を未記載として出す."""
        _write(self.root, "INDEX.md", self._table("review:completed", "commit:created"))
        _write(self.root, "docs/event-bus.md",
               "# Event Bus\n\n## 別の見出し\n\n" + self._table("review:completed", "commit:created"))
        errors: list[str] = []
        v.check_event_bus_sync(errors)
        for event in ("review:completed", "commit:created"):
            self.assertTrue([e for e in errors if event in e and "docs/event-bus.md" in e], errors)

    def test_missing_event_bus_doc_is_an_error(self):
        errors = self._run(None)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("ファイル欠落", errors[0])


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""`mutation-test.py` 自身の回帰テスト.

**このツールは「検証コードの検証が無い」問題への対応なのに、自分自身が無検証だった**
（セルフレビューの MAJOR 指摘）。指標を計算するツールが静かに壊れると、
`changed_lines` が空を返すだけで「変異対象の変更行が無い」＝生存 0%＝満点に見え、
exit 0 で通る。

**特に `apply_and_test` の復元経路は、失敗するとユーザーの未コミット変更が消える**。
docstring 自身が「実測で事故った」と書いている箇所なので、ここを厚く見る。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import textwrap
import time
import tokenize
import unittest
from unittest import mock
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "mutation-test.py"


def _load():
    # ハイフン付きファイル名なので importlib 経由。**`sys.modules` へ先に登録する** —
    # 登録前に exec すると Python 3.14 で `@dataclass` が AttributeError で落ちる
    spec = importlib.util.spec_from_file_location("_mutation_test_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


mt = _load()


class CodeEndTest(unittest.TestCase):
    """行末コメントの判定（`#` の扱い）."""

    def test_trailing_comment_is_excluded(self):
        line = "FC_MIN = 1    # `>=` で前方互換にする"
        self.assertEqual(mt._code_end(line), line.index("#"))

    def test_bash_positional_count_is_not_a_comment(self):
        """`$#` はコメントではない（実測でここが `-gt` を丸ごと未計測にしていた）."""
        line = "while [ $# -gt 0 ]; do"
        self.assertEqual(mt._code_end(line), len(line))

    def test_anchor_in_a_path_is_not_a_comment(self):
        line = 'echo "see doc.md#anchor"'
        self.assertEqual(mt._code_end(line), len(line))

    def test_hash_inside_a_string_is_not_a_comment(self):
        line = 'x = "a >= b # not a comment"'
        self.assertEqual(mt._code_end(line), len(line))


class BuildMutantsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _file(self, name: str, body: str) -> Path:
        p = self.root / name
        p.write_text(textwrap.dedent(body).lstrip(), encoding="utf-8")
        return p

    def _rules(self, path: Path) -> list[str]:
        n = len(path.read_text().splitlines())
        return [m.rule for m in mt.build_mutants({path: set(range(1, n + 1))})]

    def test_docstring_prose_is_not_mutated(self):
        """**複数行文字列の散文は変異させない**（書き換えても落ちない＝ 100% 生存の偽陽性）."""
        p = self._file("a.py", '''
            def f(a):
                """説明.

                a >= 1 のとき True を返す（散文）。
                """
                return a >= 1
            ''')
        # 実コード行の 1 個だけ（docstring 内の `>=` と `True` は出ない）
        self.assertEqual(self._rules(p), [">= を > に（境界を 1 つ狭める）"])

    def test_multiline_string_start_column_is_respected(self):
        """**複数行文字列の開始行は「開始桁より前」を守る**（変異ランで生き残った境界）.

        `lo = scol if ln == srow else 0` を反転すると、開始行の桁が 0 になって
        **文字列より前にあるコードまで除外される**。ここに実コードを置いて固定する。
        """
        p = self._file("g.py", '\n            x = 1 if a >= b else """\n            散文の中の c >= d\n            """\n            ')
        # **行番号まで固定する**: 規則名だけ見ると、1 行目が除外されて 2 行目の散文から
        # 同じ規則が出ても同一リストになり、境界の反転を検知できない（実測でここを踏んだ）。
        # 1 行目の条件式には条件式の規則も当たるので `>=` の規則に絞る
        got = [(m.lineno, m.rule) for m in mt.build_mutants({p: {1, 2, 3}})
               if m.rule.startswith(">=")]
        self.assertEqual(got, [(1, ">= を > に（境界を 1 つ狭める）")])

    def test_fstring_content_is_not_mutated(self):
        """**f-string の中身も伏せる**（3.12 以降は STRING ではなく FSTRING_* で出る / 3.14 で実測）.

        入れ子の f-string の後ろにも外側の散文が続く形にして、内側の終了で範囲を閉じないことも見る。
        """
        p = self._file("i.py", '''
            x = f"{a} {f'{b}'} does not exist, a >= b"
            y = rf"(?:<[^<>]*>)"
            z = not w
            ''')
        got = [(m.lineno, m.rule) for m in mt.build_mutants({p: {1, 2, 3}})]
        self.assertEqual(got, [(3, "not を外す（条件を反転）")])

    def test_sh_falls_back_to_the_approximation(self):
        """`.sh` は tokenize が使えないので近似（`_code_end`）に落ちること.

        `masked is not None` を反転すると .sh が「tokenize 済み」扱いになり、
        行末コメント内まで変異対象になる。
        """
        p = self._file("h.sh", 'x=1   # a >= b はコメント\n[ "$n" -ge 2 ] || exit 2\n')
        rules = self._rules(p)
        self.assertNotIn(">= を > に（境界を 1 つ狭める）", rules, "コメント内を変異させている")
        self.assertIn("-ge を -gt に（bash の境界を 1 つ狭める）", rules)

    def test_comment_only_line_is_skipped(self):
        p = self._file("b.py", "# a >= 1 のとき\nx = 1\n")
        self.assertEqual(self._rules(p), [])

    def test_mutation_ok_marker_skips_the_line(self):
        p = self._file("c.py", "x = 1 if y >= 2 else 0  # mutation-ok: 等価変異\n")
        self.assertEqual(self._rules(p), [])

    def test_marked_line_collects_what_it_would_have_yielded(self):
        """印の行で外した変異を、印が無い行と同じ規則で集める（#363）."""
        p = self._file("c.py", "x = 1 if y >= 2 else 0  # mutation-ok: 等価変異\n")
        bare = self._file("bare.py", "x = 1 if y >= 2 else 0\n")
        skipped: dict = {}
        self.assertEqual(mt.build_mutants({p: {1}}, skipped=skipped), [])
        got = [m.rule for m in skipped[(p, 1)]]
        self.assertEqual(got, [">= を > に（境界を 1 つ狭める）", "条件式の条件を反転（if → if not）"])
        self.assertEqual(got, self._rules(bare))

    def test_marked_line_without_hits_is_kept_with_zero(self):
        """規則に当たらない印の行も 0 個として残す。印の理由文の中は数えない."""
        p = self._file("c.py", "x = 1  # mutation-ok: a >= b and c\n")
        s = self._file("c.sh", "x=1  # mutation-ok: a -ge b && c\n")
        skipped: dict = {}
        mt.build_mutants({p: {1}, s: {1}}, skipped=skipped)
        self.assertEqual(skipped, {(s, 1): [], (p, 1): []})

    def test_comment_only_marker_is_not_collected(self):
        """コメントだけの行の印は集めない（直前の行に置いた印は次の行に効かない）."""
        p = self._file("c.py", "# mutation-ok: 理由\nx = 1 >= 2\n")
        skipped: dict = {}
        got = [(m.lineno, m.rule) for m in mt.build_mutants({p: {1, 2}}, skipped=skipped)]
        self.assertEqual(got, [(2, ">= を > に（境界を 1 つ狭める）")])
        self.assertEqual(skipped, {})

    def test_marker_inside_a_string_is_not_a_marker(self):
        """文字列の中の `# mutation-ok:` は印に数えない。同じファイルのコメントの印は効く（#393）."""
        p = self._file("c.py", '''
            print("# mutation-ok: 説明", a >= b)
            print("説明", a >= b)  # mutation-ok: 等価
            ''')
        skipped: dict = {}
        got = [(m.lineno, m.rule) for m in mt.build_mutants({p: {1, 2}}, skipped=skipped)]
        self.assertEqual(got, [(1, ">= を > に（境界を 1 つ狭める）")])
        self.assertEqual(list(skipped), [(p, 2)])
        self.assertEqual([m.rule for m in skipped[(p, 2)]], [">= を > に（境界を 1 つ狭める）"])

    def test_sh_marker_inside_quotes_is_not_a_marker(self):
        """bash の行は近似（引用符の外の `#` から後ろ）で印を探す（#393）."""
        s = self._file("c.sh", '''
            echo "# mutation-ok: 説明"; [ "$n" -ge 2 ] || exit 2
            [ "$n" -ge 2 ] || exit 2  # mutation-ok: 等価
            ''')
        skipped: dict = {}
        got = [(m.lineno, m.rule) for m in mt.build_mutants({s: {1, 2}}, skipped=skipped)]
        self.assertIn((1, "-ge を -gt に（bash の境界を 1 つ狭める）"), got)
        self.assertEqual([ln for ln, _ in got if ln == 2], [])
        self.assertEqual(list(skipped), [(s, 2)])
        self.assertIn("-ge を -gt に（bash の境界を 1 つ狭める）", [m.rule for m in skipped[(s, 2)]])

    def test_bash_argument_guard_is_covered(self):
        """`while [ $# -gt 0 ]` は bash の fail-open ゲートの最頻形（実測で 0 個だった）."""
        p = self._file("d.sh", "while [ $# -gt 0 ]; do\n  shift\ndone\n")
        self.assertIn("-gt を -ge に（bash の境界を 1 つ広げる）", self._rules(p))

    def test_one_mutant_per_rule_not_per_line(self):
        """**1 行から規則数ぶんの変異が出る**（コメントが「1 行 1 規則」と誤記していた）."""
        p = self._file("e.py", "if a >= b and c == d:\n    pass\n")
        rules = self._rules(p)
        self.assertEqual(len(rules), 3, rules)      # >= / == / and

    def test_same_rule_twice_on_a_line_yields_one(self):
        """同一規則の 2 個目は変異されない（既知の制約。仕様として固定する）."""
        p = self._file("f.py", "if a >= b and c >= d:\n    pass\n")
        self.assertEqual(sum(1 for r in self._rules(p) if r.startswith(">=")), 1)

    def test_test_files_are_excluded(self):
        """テストは判定者であって被験者ではない."""
        self.assertTrue(mt.is_test_file(Path("x/tests/test_a.py")))
        self.assertTrue(mt.is_test_file(Path("x/a_test.py")))
        self.assertFalse(mt.is_test_file(Path("x/scripts/mutation-test.py")))

    def test_marker_inside_a_multiline_string_is_not_a_marker(self):
        """複数行文字列の 2 行目以降の範囲は 0 桁目から始まる。その中の印は数えない（#399）."""
        p = self._file("c.py", '''
            s = """
            x # mutation-ok: 説明"""; t = a >= b
            u = """
            y"""; v = a >= b  # mutation-ok: 等価
            ''')
        skipped: dict = {}
        got = [(m.lineno, m.rule) for m in mt.build_mutants({p: {1, 2, 3, 4}}, skipped=skipped)]
        self.assertEqual(got, [(2, ">= を > に（境界を 1 つ狭める）")])
        self.assertEqual(list(skipped), [(p, 4)])

    def test_word_at_the_start_of_a_string_span_is_not_mutated(self):
        """範囲の先頭の桁も伏せる（複数行文字列の 2 行目以降は 0 桁目から始まる）."""
        p = self._file("c.py", '''
            s = """
            not a >= b"""
            ''')
        self.assertEqual(mt.build_mutants({p: {2}}), [])

    def test_operator_right_after_a_string_is_mutated(self):
        """範囲の終わりは開区間。閉じ引用符の直後から始まる演算子は伏せずに変異させる."""
        p = self._file("c.py", "x = 'a'== b\n")
        self.assertEqual([(m.lineno, m.rule) for m in mt.build_mutants({p: {1}})],
                         [(1, "== を != に（判定を反転）")])


class MaskedSpansTest(unittest.TestCase):
    """`_masked_spans` が桁範囲にコメントか文字列かを持たせること（#399）."""

    @staticmethod
    def _spans(src: str) -> dict:
        return mt._masked_spans(tokenize.generate_tokens(io.StringIO(textwrap.dedent(src)).readline))

    def test_comment_and_string_have_their_kind(self):
        line = 'x = "#a" + y  # b'
        self.assertEqual(self._spans(line + "\n"),
                         {1: [mt.Span(4, 8, mt.STRING), mt.Span(14, 17, mt.COMMENT)]})

    def test_fstring_is_one_string_span(self):
        """入れ子の f-string も外側の 1 範囲（`{式}` の中の文字列を別に積まない）."""
        self.assertEqual(self._spans('x = f"{y!r:>{w}} {\'#\'}"\n'),
                         {1: [mt.Span(4, 23, mt.STRING)]})

    def test_multiline_string_spans_every_line_as_string(self):
        spans = self._spans('s = """\n# a\nb""" # c\n')
        self.assertEqual(spans[2], [mt.Span(0, 10 ** 9, mt.STRING)])
        self.assertEqual(spans[3], [mt.Span(0, 4, mt.STRING), mt.Span(5, 8, mt.COMMENT)])

    def test_comment_start_picks_the_comment_span(self):
        """文字列の範囲は、先頭が `#` でもコメントの開始にしない."""
        line = '# a""" # c'
        self.assertEqual(mt._comment_start(line, [mt.Span(0, 6, mt.STRING), mt.Span(7, 10, mt.COMMENT)]), 7)
        self.assertEqual(mt._comment_start(line, [mt.Span(0, 6, mt.STRING)]), len(line))
        self.assertEqual(mt._comment_start(line, []), len(line))


class SpreadTest(unittest.TestCase):
    """`--max` で切るときにファイルが偏らないこと（push 側の CI は浅く回すため）."""

    @staticmethod
    def _m(name: str, lineno: int):
        return mt.Mutant(path=Path(name), lineno=lineno, original="x", mutated="y", rule="r")

    def test_files_are_interleaved(self):
        mutants = [self._m("a.sh", i) for i in range(1, 4)]
        mutants += [self._m("b.sh", i) for i in range(1, 4)]
        got = [m.path.name for m in mt.spread(mutants)]
        self.assertEqual(got, ["a.sh", "b.sh", "a.sh", "b.sh", "a.sh", "b.sh"])

    def test_the_first_n_cover_every_file(self):
        """**先頭 N 件で全ファイルに触れる**のが目的（偏ると片方が無検証のまま緑になる）."""
        mutants = [self._m("%d.sh" % f, i) for f in range(4) for i in range(1, 6)]
        head = mt.spread(mutants)[:4]
        self.assertEqual(sorted(m.path.name for m in head),
                         ["0.sh", "1.sh", "2.sh", "3.sh"])

    def test_uneven_counts_do_not_drop_mutants(self):
        mutants = [self._m("a.sh", i) for i in range(1, 5)] + [self._m("b.sh", 1)]
        self.assertEqual(len(mt.spread(mutants)), 5, "並べ替えで落ちている")


class ShellRedirectTest(unittest.TestCase):
    """シェルの `>` はリダイレクトであって比較ではない.

    `2>/dev/null` を `2>=/dev/null` にしても**テストが落ちない**ので生存扱いになるが、
    これは「検証していない挙動」ではなく偽の生存。生存リストは行動を促す信号なので、
    ここにノイズが混ざると一覧そのものが読まれなくなる（実測で 2/10 が偽の生存だった）。
    """

    def _rules(self, path: Path):
        return [m.rule for m in mt.build_mutants(
            {path: set(range(1, len(path.read_text().splitlines()) + 1))})]

    def test_redirects_are_not_mutated(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.sh"
            p.write_text("jq -r .a f 2>/dev/null || true\necho hi > out.log\ncat <in.txt\n")
            self.assertEqual([r for r in self._rules(p) if ">" in r or "<" in r], [])

    def test_a_redirect_after_a_closed_expression_is_not_mutated(self):
        """`(( ))` / `[[ ]]` が閉じた後ろの `>` は比較ではない（GitHub issue #803）."""
        for src in ('echo "$((n + 1))" >&2\n', 'echo $(( (a + b) * 2 )) > out.log\n',
                    '[[ -n "$x" ]] && echo "$x" > out.log\n', '[[ -n "$(cmd 2>&1)" ]] && echo x\n',
                    'tr -d [[:space:]] <in.txt > out.log\n'):
            with self.subTest(src=src.strip()), tempfile.TemporaryDirectory() as d:
                p = Path(d) / "x.sh"
                p.write_text(src)
                self.assertEqual([r for r in self._rules(p) if "> を" in r], [])

    def test_a_comparison_after_an_inner_parenthesis_is_mutated(self):
        for src in ("if (( (a + b) > c )); then echo x; fi\n", "if (( $(count) > c )); then echo x; fi\n",
                    'if [[ -n "$z" ]] && [[ "$a" > "$b" ]]; then echo x; fi\n',
                    'if [[ $x =~ [[:digit:]]+ && $a > $b ]]; then echo x; fi\n'):
            with self.subTest(src=src.strip()), tempfile.TemporaryDirectory() as d:
                p = Path(d) / "x.sh"
                p.write_text(src)
                self.assertTrue(any("> を >= に" in r for r in self._rules(p)))

    def test_command_flags_are_not_mutated_as_comparisons(self):
        """`ls -lt` の `-lt` は**フラグ**。変異させると `ls -le` という有効な別コマンドになり、
        テストは落ちないので偽の生存が並ぶ（実測: `measure-tokens.sh` の `ls -lt`）。
        """
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.sh"
            p.write_text('ls -lt "${FILES[@]}" | head -20\nsort -n out.txt\n')
            self.assertEqual([r for r in self._rules(p) if "-lt" in r or "-le" in r], [])

    def test_numeric_comparison_in_a_test_expression_is_mutated(self):
        """`[ ... ]` / `test ...` の中の `-lt` は比較なので変異させる（両側から測る）."""
        for src in ('if [ "$n" -lt 3 ]; then echo x; fi\n',
                    'if [[ "$n" -lt 3 ]]; then echo x; fi\n',
                    'if test "$n" -lt 3; then echo x; fi\n'):
            with self.subTest(src=src.strip()):
                with tempfile.TemporaryDirectory() as d:
                    p = Path(d) / "x.sh"
                    p.write_text(src)
                    self.assertTrue(any("-lt を -le に" in r for r in self._rules(p)))

    def test_numeric_comparison_in_python_is_unaffected_by_the_shell_guard(self):
        """`.py` の `==` は素通し（この抑制は `-lt` 系の綴りにだけ効く）."""
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.py"
            p.write_text('flag = "-lt"\nif n == 1:\n    pass\n')
            rules = self._rules(p)
            self.assertTrue(any("== を != に" in r for r in rules))
            # `.py` の文字列に入っている `-lt` も test 式の外なので変異させない
            self.assertFalse(any("-lt を -le に" in r for r in rules))

    def test_comparison_inside_double_brackets_is_mutated(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.sh"
            p.write_text('if [[ "$a" > "$b" ]]; then echo x; fi\n')
            self.assertTrue(any("> を >= に" in r for r in self._rules(p)))

    def test_arithmetic_comparison_is_mutated(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.sh"
            p.write_text("if (( count > limit )); then echo x; fi\n")
            self.assertTrue(any("> を >= に" in r for r in self._rules(p)))

    def test_python_comparison_is_unaffected(self):
        """この抑制は .sh 限定（.py の `>` は比較）."""
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.py"
            p.write_text("if count > limit:\n    pass\n")
            self.assertTrue(any("> を >= に" in r for r in self._rules(p)))

    def test_shell_numeric_test_operators_still_mutate(self):
        """`-gt` 等は文脈に関係なく比較."""
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.sh"
            p.write_text('[ "$n" -gt 3 ] && echo big\n')
            self.assertTrue(any("-gt" in r for r in self._rules(p)))


class PythonBranchRulesTest(unittest.TestCase):
    """Python の分岐の形（`not` / 条件式 / `any`・`all` / `continue` / 早期 return）.

    RULES が比較演算子と and/or だけだった頃、Python の分岐 55 行に「変異 0 個」を返し、
    生存 0 が検証済みに見えた（実測 2026-10-07）。**変異が出ること**と、**同じ綴りの別物
    （`not in` / `is not` / 行頭の if 文 / 複数行の return）に当たらないこと**の両側を見る。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _mutants(self, name: str, body: str):
        p = self.root / name
        p.write_text(textwrap.dedent(body).lstrip("\n"), encoding="utf-8")
        n = len(p.read_text().splitlines())
        return [(m.lineno, m.rule, m.mutated.strip()) for m in mt.build_mutants({p: set(range(1, n + 1))})]

    def _of(self, mutants, rule_prefix: str):
        return [(ln, mutated) for ln, rule, mutated in mutants if rule.startswith(rule_prefix)]

    def test_not_is_removed(self):
        got = self._mutants("a.py", """
            if not x:
                pass
            y = not(z)
            """)
        self.assertEqual(self._of(got, "not を外す"), [(1, "if x:"), (3, "y = (z)")])

    def test_not_in_and_is_not_are_left_to_their_own_rules(self):
        """`not in` / `is not` から `not` だけを外すと既存の規則と重複する（別物にもなる）."""
        got = self._mutants("a.py", """
            if a not in b:
                pass
            if a is not b:
                pass
            """)
        self.assertEqual(self._of(got, "not を外す"), [])
        self.assertEqual(len(self._of(got, "not in を in に")), 1)
        self.assertEqual(len(self._of(got, "is not を is に")), 1)

    def test_any_and_all_are_swapped(self):
        got = self._mutants("a.py", """
            ok = any(x for x in xs)
            ng = all(x for x in xs)
            ar = arr.any()
            """)
        self.assertEqual(self._of(got, "any を all に"), [(1, "ok = all(x for x in xs)")])
        self.assertEqual(self._of(got, "all を any に"), [(2, "ng = any(x for x in xs)")])

    def test_conditional_expression_is_inverted_but_if_statement_is_not(self):
        got = self._mutants("a.py", """
            if c:
                y = a if c else b
            z = a if not c else b
            """)
        self.assertEqual(self._of(got, "条件式の条件を反転"), [(2, "y = a if not c else b")],
                         "行頭の if 文と、既に not の付いた条件式には当てない")

    def test_continue_becomes_pass_in_python(self):
        got = self._mutants("a.py", """
            for x in xs:
                if x:
                    continue
                if y: continue
            """)
        self.assertEqual(self._of(got, "continue を pass に"), [(3, "pass"), (4, "if y: pass")])

    def test_early_return_directly_under_if_becomes_pass(self):
        got = self._mutants("a.py", """
            def f(x):
                if x:
                    # コメントを挟んでも if 直下とみなす
                    return ")"
                elif x is None: return 2
                return 3
            """)
        self.assertEqual(self._of(got, "if 直下の return"),
                         [(4, "pass"), (5, "elif x is None: pass")])

    def test_return_not_directly_under_if_is_left_alone(self):
        """if 直下でない return と、行で閉じない return は外さない（後者は構文エラーの変異になる）."""
        got = self._mutants("a.py", """
            def f(x):
                if x:
                    y = 1
                    return y
                else:
                    return 0
            def g(x):
                if x:
                    return (1,
                            2)
                if x: return \\
                    3
            """)
        self.assertEqual(self._of(got, "if 直下の return"), [])

    def test_return_on_the_first_line_has_no_header(self):
        self.assertEqual(self._of(self._mutants("a.py", "return 1\n"), "if 直下の return"), [])

    def test_untokenizable_python_still_gets_early_return(self):
        """tokenize できない（閉じていない三重引用符がある）ファイルでも近似で当てる."""
        got = self._mutants("a.py", """
            if x:
                return 1
            s = '''
            """)
        self.assertEqual(self._of(got, "if 直下の return"), [(2, "pass")])

    def test_python_rules_do_not_touch_bash(self):
        """`find -not` / jq の `if ... else` / bash の英文は python の構文ではない."""
        got = self._mutants("a.sh", """
            find . -not -path '*/x/*'
            jq '.a' f | if [ -n "$x" ]; then echo a; else echo b; fi
            echo "does not exist" >&2
            [ -f "$f" ] || continue
            """)
        rules = {rule for _, rule, _ in got}
        for prefix in ("not を外す", "条件式", "any を", "all を", "continue を pass", "if 直下"):
            self.assertFalse(any(r.startswith(prefix) for r in rules), prefix)
        self.assertEqual(self._of(got, "continue を : に"), [(4, '[ -f "$f" ] || :')])


class ShellEmbeddedPythonTest(unittest.TestCase):
    """`.sh` に埋め込まれた python（ヒアドキュメント / `python3 -c '...'`）.

    **docstring の散文を変異させない**（.claude/rules/shell.md「散文に `>=` / `<=` を書かない」の
    原因: 行内の近似は複数行文字列を追えず、散文の比較演算子が定義上 100% 生存する）ことと、
    **python の行には python の規則を当てる**ことを見る。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _mutants(self, body: str):
        p = self.root / "x.sh"
        p.write_text(textwrap.dedent(body).lstrip("\n"), encoding="utf-8")
        n = len(p.read_text().splitlines())
        return [(m.lineno, m.rule) for m in mt.build_mutants({p: set(range(1, n + 1))})]

    def test_heredoc_docstring_prose_is_not_mutated(self):
        got = self._mutants('''
            X="$1" python3 - "$2" <<'PY'
            """説明.

            a >= b のとき not で反転する（散文）。
            """
            if not x and a > b:
                pass
            PY
            [ -f "$f" ] || continue
            ''')
        self.assertEqual([ln for ln, _ in got if ln in (2, 3, 4, 5)], [], "docstring を変異させている")
        line6 = {rule for ln, rule in got if ln == 6}
        self.assertIn("not を外す（条件を反転）", line6)
        # bash のリダイレクト扱いにしない（python の `>` は比較）
        self.assertIn("> を >= に（境界を 1 つ広げる）", line6)
        self.assertIn((9, "continue を : に（読み飛ばしを外す）"), got, "終端の後は bash に戻る")

    def test_dash_c_body_is_python_but_its_boundary_lines_are_not(self):
        """`python3 -c '` の開始行・終了行は bash と同居するので python の行に数えない."""
        lines = textwrap.dedent('''
            V=$(printf x | python3 -c 'import sys
            if not sys.argv:
                pass
            print(1 if x else 2)') || V=""
            ''').lstrip("\n").splitlines()
        self.assertEqual(sorted(mt._sh_python_lines(lines)), [2, 3])

    def test_untokenizable_body_is_still_python(self):
        """tokenize できない塊（`$x` を展開する unquoted のヒアドキュメント等）も python の規則で見る."""
        lines = ["python3 <<PY", "x = '''", "if not y: pass", "PY"]
        spans = mt._sh_python_lines(lines)
        self.assertEqual(spans, {2: None, 3: None})

    def test_unclosed_dash_c_is_not_a_region(self):
        """閉じる `'` がどこにも無ければ領域にしない（その先の走査も止めない）."""
        lines = ["python3 -c 'import sys", "print(1)", "python3 <<PY", "x = 1", "PY"]
        self.assertEqual(mt._sh_python_lines(lines), {4: []})

    def test_here_string_is_not_a_region(self):
        self.assertEqual(mt._sh_python_lines(['python3 -c "$p" <<< "$x"', "if not y; then :; fi"]), {})

    def test_heredoc_marker_inside_a_string_is_not_a_marker(self):
        """埋め込み python も tokenize のコメントの中だけで印を探す（#393）."""
        p = self.root / "x.sh"
        p.write_text(textwrap.dedent('''
            python3 - <<'PY'
            print("# mutation-ok: 説明", a >= b)
            print("説明", a >= b)  # mutation-ok: 等価
            PY
            ''').lstrip("\n"), encoding="utf-8")
        skipped: dict = {}
        got = [(m.lineno, m.rule) for m in mt.build_mutants({p: {1, 2, 3, 4}}, skipped=skipped)]
        self.assertEqual(got, [(2, ">= を > に（境界を 1 つ狭める）")])
        self.assertEqual(list(skipped), [(p, 3)])
        self.assertEqual([m.rule for m in skipped[(p, 3)]], [">= を > に（境界を 1 つ狭める）"])


class ApplyAndTestTest(unittest.TestCase):
    """**復元経路**（失敗するとユーザーの未コミット変更が消える）."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self._orig_root = mt.ROOT
        mt.ROOT = self.root
        self.addCleanup(lambda: setattr(mt, "ROOT", self._orig_root))
        self.target = self.root / "target.py"
        self.target.write_text("x = 1\nif a >= b:\n    pass\n", encoding="utf-8")
        self.original = self.target.read_bytes()

    def _mutant(self) -> mt.Mutant:
        return mt.Mutant(self.target, 2, "if a >= b:", "if a > b:", "テスト用")

    def test_restores_the_original_bytes(self):
        v = mt.apply_and_test(self._mutant(), ["true"], 30)
        self.assertEqual(v, "survived")
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_failing_tests_are_killed_and_restored(self):
        v = mt.apply_and_test(self._mutant(), ["false"], 30)
        self.assertEqual(v, "killed")
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_timeout_is_its_own_verdict(self):
        """**hang は想定内**（`break` → `continue` の変異は無限ループを作りうる）.

        1 個の hang で run 全体を落とすと残りが未実行のままサマリも出ない。
        """
        v = mt.apply_and_test(self._mutant(), ["sleep", "5"], 1)
        self.assertEqual(v, "timeout")
        self.assertEqual(self.target.read_bytes(), self.original, "タイムアウトでも復元される")

    def test_timeout_kills_the_whole_process_tree(self):
        """**孫プロセスを置き去りにしない.**

        `subprocess.run(timeout=...)` は直接の子だけを殺す。テストランナーが起動した
        被験スクリプトが変異で無限ループ化していると、そちらは生き残って回り続ける
        （実測: `triage-signals.sh` が **12 本・4 時間**、各 14% CPU で残っていた）。
        timeout は想定内の結果なので、後始末まで含めて想定内にする。

        ここでは「子が孫を産んでから自分は待つだけ」という構造を作り、timeout 後に
        **孫が生きていないこと**を pid で直接確かめる（`kill -0` 相当）。
        """
        marker = self.root / "grandchild.pid"
        script = self.root / "spawn.sh"
        script.write_text(
            "#!/usr/bin/env bash\n"
            # 孫: 自分の pid を書いてから延々と回る（無限ループ化した被験スクリプトの代役）
            "bash -c 'echo $$ > \"%s\"; while :; do sleep 0.2; done' &\n"
            "wait\n" % marker, encoding="utf-8")
        verdict = mt.apply_and_test(self._mutant(), ["bash", str(script)], 2)
        self.assertEqual(verdict, "timeout")
        self.assertTrue(marker.is_file(), "前提: 孫が起動して pid を書く")
        pid = int(marker.read_text().strip())
        deadline = time.time() + 5
        while time.time() < deadline:
            try:
                os.kill(pid, 0)
            except (ProcessLookupError, PermissionError):
                break                      # 回収済み
            time.sleep(0.1)
        else:
            os.kill(pid, 9)                # テストが CPU を焼き続けないよう始末する
            self.fail("孫プロセス %d が timeout 後も生きている" % pid)

    def test_external_edit_is_not_overwritten(self):
        """**外部が編集していたら書き戻さない**（黙って作業を消さない）."""
        script = self.root / "edit.sh"
        script.write_text('printf "\\n# 外部からの追記\\n" >> "%s"\n' % self.target, encoding="utf-8")
        with self.assertRaises(mt.ExternalEditError):
            mt.apply_and_test(self._mutant(), ["bash", str(script)], 30)
        body = self.target.read_text(encoding="utf-8")
        self.assertIn("外部からの追記", body, "外部の編集が消えている")

    def test_external_edit_message_carries_recovery_info(self):
        """**復旧に必要な情報を全部出す**（行番号 + 元テキスト）.

        「`git diff` で確認」だけだと実際に見落とし、変異が残ったまま次の run の
        baseline を壊した（実測）。
        """
        script = self.root / "edit2.sh"
        script.write_text('printf "\n# 追記\n" >> "%s"\n' % self.target, encoding="utf-8")
        with self.assertRaises(mt.ExternalEditError) as cm:
            mt.apply_and_test(self._mutant(), ["bash", str(script)], 30)
        msg = str(cm.exception)
        self.assertIn("target.py:2", msg)
        self.assertIn("if a >= b:", msg)      # 元のテキスト
        self.assertIn("if a > b:", msg)       # 変異後のテキスト

    def test_readonly_file_no_longer_blocks_the_write(self):
        """**アトミック書き込みにしたので読み取り専用ファイルでも変異できる**.

        旧実装（`write_text`）はここで `PermissionError` を出し、`finally` が
        「外部から変更された」と**誤診断**していた。`os.replace` は対象ファイルの権限では
        なくディレクトリの権限で決まるので、この失敗経路自体が消えた。
        """
        os.chmod(self.target, stat.S_IRUSR)
        self.addCleanup(lambda: os.chmod(self.target, stat.S_IRUSR | stat.S_IWUSR))
        self.assertEqual(mt.apply_and_test(self._mutant(), ["true"], 30), "survived")
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_write_failure_propagates_the_real_exception(self):
        """**書けなかった回に「外部から変更された」と誤診断しない**.

        誤診断は原因の調査先を誤らせるうえ、`SystemExit` は CPython が特別扱いするので
        真の例外が表示されずに消える。書けていないなら整合ガードを通さず素通しする。
        """
        target = self.root / "t.py"
        target.write_text("if a >= b:\n    pass\n", encoding="utf-8")
        before = target.read_bytes()
        # 一時ファイルの位置を、存在しない dir を指す symlink で塞ぐ。dir を書込不可にする手は
        # root（クラウドのコンテナ）では権限を素通りして書けてしまうので使わない
        (self.root / "t.py.mutant.tmp").symlink_to(self.root / "missing" / "x")
        m = mt.Mutant(target, 1, "if a >= b:", "if a > b:", "テスト用")
        with self.assertRaises(OSError) as cm:
            mt.apply_and_test(m, ["true"], 30)
        self.assertNotIsInstance(cm.exception, mt.ExternalEditError)
        self.assertEqual(target.read_bytes(), before, "書けていないのに原本が変わった")

    def test_partial_write_cannot_truncate_the_original(self):
        """**アトミック書き込み**（`write_text` は先に truncate するので途中失敗で原本が壊れる）."""
        mt._atomic_write(self.target, b"new content")
        self.assertEqual(self.target.read_bytes(), b"new content")
        self.assertFalse(list(self.root.glob("*.mutant.tmp")), "一時ファイルが残っている")


class ChangedLinesTest(unittest.TestCase):
    """diff の追加行の拾い方（ここが静かに壊れると「対象なし」＝満点に見える）."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self._orig_root, self._orig_run = mt.ROOT, mt.run
        mt.ROOT = self.root
        self.addCleanup(lambda: (setattr(mt, "ROOT", self._orig_root),
                                 setattr(mt, "run", self._orig_run)))

    def _diff(self, text: str) -> dict:
        class _P:
            stdout = textwrap.dedent(text).lstrip()
            stderr = ""
            returncode = 0
        mt.run = lambda *a, **k: _P()
        return {p.name: sorted(v) for p, v in mt.changed_lines("HEAD").items()}

    def test_a_failing_diff_is_none_not_empty(self):
        """「変更行が無い」（空）と「git diff が失敗した」（None）を分ける."""
        class _Ok:
            stdout, stderr, returncode = "", "", 0

        class _Ng:
            stdout, stderr, returncode = "", "fatal: bad revision", 128
        mt.run = lambda cmd, *a, **k: _Ng() if cmd[:2] == ["git", "diff"] else _Ok()
        self.assertIsNone(mt.changed_lines("nope"))
        self.assertIn("判定できない（git diff nope が失敗）", mt.file_mode_breakdown([], "nope"))
        mt.run = lambda cmd, *a, **k: _Ok()
        self.assertEqual(mt.changed_lines("HEAD"), {})

    def test_multiple_hunks_keep_their_own_line_numbers(self):
        got = self._diff("""
            +++ b/pkg/a.py
            @@ -2,0 +3 @@
            +x = 1
            @@ -20,0 +22,2 @@
            +y = 2
            +z = 3
            """)
        self.assertEqual(got, {"a.py": [3, 22, 23]})

    def test_test_files_are_not_targeted(self):
        got = self._diff("""
            +++ b/pkg/tests/test_a.py
            @@ -1,0 +2 @@
            +x = 1
            """)
        self.assertEqual(got, {})

    def test_non_target_suffix_is_ignored(self):
        got = self._diff("""
            +++ b/README.md
            @@ -1,0 +2 @@
            +文章
            """)
        self.assertEqual(got, {})



class AtomicWriteTest(unittest.TestCase):
    def test_preserves_file_mode(self):
        """実行ビットを落とさない（落とすと `.sh` のガードが無言で外れる）.

        `write_bytes` は新しい inode を umask 既定で作り `os.replace` がメタデータごと
        差し替える。**バイト列は原本に戻るがモードは戻らない**ので、変異テストを
        1 回回すだけで `.githooks/` 配下の実行ビットが 755 → 644 に落ちていた。"""
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "hook.sh"
            f.write_text("echo ok\n")
            os.chmod(f, 0o755)
            mt._atomic_write(f, b"echo mutated\n")
            self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o755)
            mt._atomic_write(f, b"echo ok\n")
            self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o755)

    def test_keeps_non_executable_as_is(self):
        """644 のファイルを勝手に 755 にしない（逆方向の取り違えを防ぐ）."""
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "mod.py"
            f.write_text("x = 1\n")
            os.chmod(f, 0o644)
            mt._atomic_write(f, b"x = 2\n")
            self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o644)

    def test_no_tmp_file_left_behind(self):
        """一時ファイルを残さない（次回の走査対象に混ざる）."""
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.py"
            f.write_text("x = 1\n")
            mt._atomic_write(f, b"x = 2\n")
            self.assertEqual([p.name for p in Path(d).iterdir()], ["a.py"])


class JournalRecoveryTest(unittest.TestCase):
    """中断で残った変異をディスク経由で戻せること.

    復元は `try/finally` に閉じているので Python 例外は全部通るが、**SIGTERM / SIGHUP は
    `finally` を走らせない**。原本がプロセスメモリにしか無いと、その瞬間に
    「fail-open 方向へ書き換わった未コミットのファイル」が作業ツリーに残る。
    しかも変異は survived 型＝**テストが定義上検知しない**ので、緑のまま commit される。"""

    def setUp(self):
        self._orig_root = mt.ROOT
        # **周囲の env に依存させない**。このテスト群は変異 run の子プロセスとしても走るので,
        # 所有者マーカーが立ったまま復旧を期待すると baseline が赤くなる
        self._orig_owner = os.environ.get(mt.OWNER_ENV)
        os.environ[mt.OWNER_ENV] = str(os.getpid())
        self._tmp = tempfile.TemporaryDirectory()
        mt.ROOT = Path(self._tmp.name)
        self.target = mt.ROOT / "guard.sh"
        self.original = b"[ $# -gt 2 ] || exit 2\n"
        self.target.write_bytes(self.original)
        os.chmod(self.target, 0o755)

    def tearDown(self):
        mt.ROOT = self._orig_root
        os.environ.pop(mt.OWNER_ENV, None)
        if self._orig_owner is not None:
            os.environ[mt.OWNER_ENV] = self._orig_owner
        self._tmp.cleanup()

    def _leave_mutation(self):
        """「変異を書いた直後に殺された」状態を作る."""
        mt._journal_write(self.target, self.original)
        mt._atomic_write(self.target, b"[ $# -ge 2 ] || exit 2\n")

    def test_recovers_content_and_mode(self):
        self._leave_mutation()
        self.assertTrue(mt.recover_from_journal())
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(stat.S_IMODE(self.target.stat().st_mode), 0o755)
        self.assertFalse(mt._journal_path().exists())

    def test_no_journal_is_a_noop(self):
        self.assertFalse(mt.recover_from_journal())

    def test_already_restored_only_clears_journal(self):
        """正常終了直後にジャーナルだけ残った場合は書き戻さない."""
        mt._journal_write(self.target, self.original)
        self.assertFalse(mt.recover_from_journal())
        self.assertFalse(mt._journal_path().exists())
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_live_owner_journal_is_left_alone(self):
        """実行中の run のジャーナルは触らない（自己干渉の回帰テスト）.

        テストコマンドがこのツール自身のテストを含むと, 子プロセスの起動時復旧が
        **親が当てている最中の変異を戻す**。親からは外部編集に見えて計測が止まる
        （実測: 9 変異中 0 件で中断した）。
        """
        self._leave_mutation()
        mutated = self.target.read_bytes()
        raw = json.loads(mt._journal_path().read_text())
        raw["pid"] = os.getpid() + 0          # 生存中の別 pid として自分自身を書く
        mt._journal_path().write_text(json.dumps(raw), encoding="utf-8")
        # 自分自身の pid は「自分が所有者」なので復旧してよい
        self.assertTrue(mt.recover_from_journal())

        self._leave_mutation()
        raw = json.loads(mt._journal_path().read_text())
        raw["pid"] = os.getppid()             # 親プロセス = 生存している別 pid
        mt._journal_path().write_text(json.dumps(raw), encoding="utf-8")
        self.assertFalse(mt.recover_from_journal(), "生存所有者のジャーナルは戻さない")
        self.assertEqual(self.target.read_bytes(), mutated, "他 run の変異を横取りしない")
        self.assertTrue(mt._journal_path().exists(), "他 run のジャーナルを消さない")

    def test_pid_alive_predicate(self):
        """生存判定そのものを直接測る（変異が harness 経由でしか効かないため）."""
        self.assertTrue(mt._pid_alive(os.getpid()))
        self.assertTrue(mt._pid_alive(os.getppid()))
        self.assertFalse(mt._pid_alive(2 ** 22))

    def test_owner_env_blocks_recovery(self):
        """親 run の実行中は子プロセスが復旧しない（env 経路）."""
        self._leave_mutation()
        mutated = self.target.read_bytes()
        old = os.environ.get(mt.OWNER_ENV)
        os.environ[mt.OWNER_ENV] = str(os.getpid() + 1)
        try:
            self.assertFalse(mt.recover_from_journal())
            self.assertEqual(self.target.read_bytes(), mutated)
        finally:
            os.environ.pop(mt.OWNER_ENV, None)
            if old is not None:
                os.environ[mt.OWNER_ENV] = old

    def test_owner_env_matching_self_allows_recovery(self):
        """自分が所有者なら復旧してよい（env が付いていても止めない）."""
        self._leave_mutation()
        old = os.environ.get(mt.OWNER_ENV)
        os.environ[mt.OWNER_ENV] = str(os.getpid())
        try:
            self.assertTrue(mt.recover_from_journal())
            self.assertEqual(self.target.read_bytes(), self.original)
        finally:
            os.environ.pop(mt.OWNER_ENV, None)
            if old is not None:
                os.environ[mt.OWNER_ENV] = old

    def test_dead_owner_journal_is_recovered(self):
        """所有者が死んでいれば戻す（SIGKILL / クラッシュ経路）."""
        self._leave_mutation()
        raw = json.loads(mt._journal_path().read_text())
        raw["pid"] = 2 ** 22                  # 存在しない pid
        mt._journal_path().write_text(json.dumps(raw), encoding="utf-8")
        self.assertTrue(mt.recover_from_journal())
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_journal_clear_is_idempotent(self):
        """ジャーナルが無くても落ちない（正常終了経路で二重に呼ばれる）."""
        mt._journal_clear()
        mt._journal_clear()
        self.assertFalse(mt._journal_path().exists())

    def test_missing_target_reports_and_does_not_claim_recovery(self):
        """対象が消えていたら「復旧した」と言わない（呼び出し側の判断が変わる）."""
        self._leave_mutation()
        self.target.unlink()
        self.assertFalse(mt.recover_from_journal())
        self.assertFalse(mt._journal_path().exists())

    def test_broken_journal_is_not_swallowed(self):
        """壊れたジャーナルは黙って消さない（消すと復旧手段が無くなる）."""
        self._leave_mutation()
        mt._journal_path().write_text("{ 壊れている", encoding="utf-8")
        self.assertFalse(mt.recover_from_journal())
        self.assertTrue(mt._journal_path().exists())

    def test_apply_and_test_clears_journal_on_success(self):
        """復元できた回はジャーナルを残さない（残ると次回に誤検出する）."""
        mutant = mt.Mutant(path=self.target, lineno=1, rule="test",
                           original="[ $# -gt 2 ] || exit 2",
                           mutated="[ $# -ge 2 ] || exit 2")
        mt.apply_and_test(mutant, ["true"], timeout=30)
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertFalse(mt._journal_path().exists())


class RootContainmentTest(unittest.TestCase):
    """`--file` が repo 外を受け付けないこと.

    テストコマンドは repo 固定なので repo 外を変異させても全部 survived になり、
    「生存率 100%」という無意味な数字が出る。加えて表示・復旧経路が ROOT 相対前提で、
    `relative_to` が **メッセージを組み立てる前に** 例外を投げると
    「どのファイルの何行目が原本だったか」という復旧情報ごと消える。"""

    def test_rejects_path_outside_root(self):
        with tempfile.TemporaryDirectory() as d:
            outside = Path(d) / "x.py"
            outside.write_text("x = 1 > 2\n")
            rc = mt.main(["--file", str(outside)])
            self.assertEqual(rc, 2)

    def test_rel_does_not_raise_outside_root(self):
        """表示用パスは repo 外でも落ちない（復旧情報を守る最後の砦）."""
        self.assertEqual(mt._rel(Path("/nowhere/x.py")), "/nowhere/x.py")
        self.assertEqual(mt._rel(mt.ROOT / "a/b.py"), "a/b.py")

class ShellCmdGuardTest(unittest.TestCase):
    """`--test-cmd` の shell 構文を弾く（実測 2026-09-11）.

    `cd x && ...` は先頭の `cd` が exit 0 で終わるので、split して直接 spawn すると
    baseline が 0.0s で緑・全変異 SURVIVED という嘘の結果になる。**黙って緑にする経路**
    なので、baseline チェックの前に落とす。
    """

    def test_a_plain_unittest_command_is_accepted(self):
        for cmd in (mt.DEFAULT_TEST_CMD,
                    "python3 -m unittest discover -s x -p test_y.py -k SomeTest"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(mt.shell_cmd_reason(cmd.split()))

    def test_leading_cd_is_rejected(self):
        """`cd x && ...` / `cd x; ...` の両方を先頭 cd で捕まえる（演算子の綴りに依らない）."""
        self.assertIsNotNone(mt.shell_cmd_reason("cd x && python3 -m unittest".split()))
        self.assertIsNotNone(mt.shell_cmd_reason("cd x; python3 -m unittest".split()))

    def test_shell_operators_are_rejected(self):
        for cmd in ("pytest | tee log", "a && b", "a || b", "run > out.txt"):
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(mt.shell_cmd_reason(cmd.split()))

    def test_empty_command_is_rejected(self):
        self.assertIsNotNone(mt.shell_cmd_reason([]))

    def test_main_rejects_shell_cmd_before_touching_files(self):
        """main() が shell 構文を **file 処理より前に** FATAL で落とす（順序の回帰）.

        repo 外のパスを渡すので、ガードを素通りした場合は「リポジトリ外」で落ちる。
        **stderr で判定する** — どちらの経路も exit 2 なので rc だけでは分岐の反転
        （`is not None` → `is None`）を殺せない。ガード非通過側も baseline を走らせない
        （SCRIPT 自身を --file にすると変異機構が再帰起動して結果が不安定になる）。
        """
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as d:
            outside = Path(d) / "x.py"
            outside.write_text("x = 1 > 2\n")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = mt.main(["--file", str(outside),
                              "--test-cmd", "cd foo && python3 -m unittest"])
            self.assertEqual(rc, 2)
            # shell ガードが先に鳴る（file 処理の「リポジトリ外」ではない）
            self.assertIn("shell 演算子", err.getvalue())
            self.assertNotIn("リポジトリ外", err.getvalue())


class BudgetTest(unittest.TestCase):
    """`--budget-sec`（実測: nightly が job timeout 180 分で cancelled になり、結果もログも残らなかった）."""

    def test_zero_budget_is_unlimited(self):
        self.assertFalse(mt.over_budget(10_000.0, [100.0], 100.0, 0))

    def test_estimate_before_any_mutant_is_the_baseline(self):
        self.assertTrue(mt.over_budget(5.0, [], 6.0, 10.0))
        self.assertFalse(mt.over_budget(5.0, [], 4.0, 10.0))

    def test_estimate_is_the_mean_of_executed_mutants(self):
        """baseline ではなく実行済みの平均で見積もる（baseline 1 秒でも 1 変異 6 秒なら止まる）."""
        self.assertTrue(mt.over_budget(5.0, [4.0, 8.0], 1.0, 10.0))
        self.assertFalse(mt.over_budget(5.0, [2.0, 4.0], 100.0, 10.0))

    def test_landing_exactly_on_the_budget_still_runs(self):
        self.assertFalse(mt.over_budget(8.0, [2.0], 2.0, 10.0))


class BudgetMainTest(unittest.TestCase):
    """main() が予算で打ち切った分を「予算で未実行」として数える（配線の確認）."""

    def setUp(self) -> None:
        import signal
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self._orig_root = mt.ROOT
        mt.ROOT = self.root
        self.addCleanup(lambda: setattr(mt, "ROOT", self._orig_root))
        # main() は変異を書く区間の前に SIGTERM / SIGHUP の handler を差し替える
        for sig in (signal.SIGTERM, signal.SIGHUP):
            self.addCleanup(signal.signal, sig, signal.getsignal(sig))
        (self.root / "t.py").write_text("x = 1 > 2\ny = 3 < 4\n", encoding="utf-8")

    def _main(self, *extra: str) -> tuple[int, str]:
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            rc = mt.main(["--file", "t.py", "--test-cmd", "true", *extra])
        return rc, out.getvalue()

    def test_exhausted_budget_counts_the_rest_as_unexecuted(self):
        rc, out = self._main("--budget-sec", "0.000001")
        self.assertEqual(rc, 0)
        self.assertIn("殺した 0 / 生存 0", out)
        self.assertIn("予算で未実行 2", out)
        self.assertNotIn("SURVIVED", out, "打ち切ったのに変異を当てている")

    def test_without_budget_every_mutant_runs(self):
        rc, out = self._main()
        self.assertEqual(rc, 0)
        self.assertIn("生存 2", out)
        self.assertNotIn("予算", out)

    def test_marked_lines_are_listed_after_the_tally(self):
        """印の行で外した変異の数と規則を、集計行の後ろに行ごとに出す（#363）."""
        (self.root / "t.py").write_text(
            "x = 1 > 2\ny = 3 < 4  # mutation-ok: 等価\nz = 5  # mutation-ok: 理由\n", encoding="utf-8")
        rc, out = self._main()
        self.assertEqual(rc, 0)
        self.assertIn("生存 1 /", out, "印の行の変異を実行している")
        self.assertIn("\n印（# mutation-ok:）で外した: 1 個（2 行）\n"
                      "  t.py:2  1 個（< を <= に（境界を 1 つ広げる））\n"
                      "  t.py:3  0 個\n", out)
        self.assertLess(out.index("殺した"), out.index("印（"))

    def test_no_marker_prints_nothing(self):
        _, out = self._main()
        self.assertNotIn("印（", out)

    # 1 行から 2 個（`<` → `<=` と `and` → `or`）出る行。期待する WARN の文面はテスト側で組む（#569）
    TWO = "y = 3 < 4 and w"

    def _marked_out(self, mark: str) -> str:
        (self.root / "t.py").write_text(f"x = 1 > 2\n{self.TWO}  {mark}\n", encoding="utf-8")
        rc, out = self._main()
        self.assertEqual(rc, 0)
        self.assertIn("  t.py:2  2 個（", out, "2 個外す行になっていない（テストの前提が崩れた）")
        return out

    def test_two_mutants_without_a_count_warn(self):
        """数を書かない印が 2 個以上外したら WARN を添える（#569）."""
        out = self._marked_out("# mutation-ok: 等価")
        self.assertIn("    WARN: 1 行の印で 2 個を外した。全部等価と確かめたら印を "
                      "`# mutation-ok(2): ` と書く。等価でない変異があれば行を分ける\n", out)

    def test_matching_count_silences_the_warning(self):
        """印に書いた数が外した数と同じなら黙る。数を書いた印も変異を外す."""
        out = self._marked_out("# mutation-ok(2): 等価")
        self.assertNotIn("WARN", out)
        self.assertIn("印（# mutation-ok:）で外した: 2 個（1 行）\n", out)
        self.assertIn("生存 1 /", out, "数を書いた印の行の変異を実行している")

    def test_count_that_differs_from_the_mutants_warns(self):
        """印に書いた数と外した数が違えば、多くても少なくても WARN を出す."""
        for want in (1, 3):
            with self.subTest(want=want):
                out = self._marked_out(f"# mutation-ok({want}): 等価")
                self.assertIn(f"    WARN: 印に書いた数は {want} 個だが、外したのは 2 個。"
                              "外した変異が全部等価かを確かめ直し、数を書き直す\n", out)

    def test_count_on_a_line_with_no_mutants_warns(self):
        """数を書いた印の行がコードの変更で変異を出さなくなったら WARN を出す（0 個の行も比べる）."""
        (self.root / "t.py").write_text("x = 1 > 2\nz = 5  # mutation-ok(2): 理由\n", encoding="utf-8")
        _, out = self._main()
        self.assertIn("  t.py:2  0 個\n    WARN: 印に書いた数は 2 個だが、外したのは 0 個。", out)

    def test_count_is_read_on_the_zero_mutant_return(self):
        """全行に印があって変異 0 個で早期に終わる回も、印に書いた数で黙る / 数が無ければ鳴る."""
        for mark, warns in (("# mutation-ok(2): 等価", False), ("# mutation-ok: 等価", True)):
            with self.subTest(mark=mark):
                (self.root / "t.py").write_text(f"{self.TWO}  {mark}\n", encoding="utf-8")
                _, out = self._main()
                self.assertIn("変異 0 個: 対象の行はあるが、当たった変異はすべて印で外した", out)
                self.assertEqual("WARN: 1 行の印で 2 個を外した。" in out, warns)

    def test_single_mutant_without_a_count_is_silent(self):
        """1 個だけ外す印は数を書かなくても黙る（今ある印の 92 行はこの形）."""
        (self.root / "t.py").write_text("x = 1 > 2\ny = 3 < 4  # mutation-ok: 等価\n", encoding="utf-8")
        _, out = self._main()
        self.assertIn("  t.py:2  1 個（", out)
        self.assertNotIn("WARN", out)

    def test_marked_lines_are_listed_on_the_zero_mutant_return(self):
        """変異 0 個で早期に終わる回も、印で外した数を出す（全行に印があると変異 0 個になる）."""
        (self.root / "t.py").write_text("x = 1 > 2  # mutation-ok: 等価\n", encoding="utf-8")
        rc, out = self._main()
        self.assertEqual(rc, 0)
        self.assertIn("1 行のうち変異規則に当たった行 0（ほかに印で外した行 1）\n", out)
        self.assertIn("変異 0 個: 対象の行はあるが、当たった変異はすべて印で外した（内訳は下）。", out)
        self.assertNotIn("どの変異規則にも当たらなかった", out)
        self.assertIn("印（# mutation-ok:）で外した: 1 個（1 行）\n"
                      "  t.py:1  1 個（> を >= に（境界を 1 つ広げる））\n", out)
        self.assertNotIn("殺した", out)

    def test_the_baseline_reaps_what_its_test_command_left(self):
        """baseline もグループごと回す。取りまとめ役の単位は別の python で、`run` では取りまとめ役しか殺せない（#318）."""
        pid_file = self.root / "leaked.pid"
        (self.root / "leak.py").write_text(
            "import subprocess, sys\n"
            "p = subprocess.Popen(['sleep', '30'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
            f"open({str(pid_file)!r}, 'a').write(str(p.pid) + '\\n')\n", encoding="utf-8")
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            mt.main(["--file", "t.py", "--test-cmd", f"{sys.executable} leak.py"])
        pid = int(pid_file.read_text().split()[0])   # 最初の行が baseline（後は変異ごとの判定が足す）
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            state = RunGroupSweepTest.state(pid)
            if not state or state.startswith("Z"):
                return
            time.sleep(0.1)
        subprocess.run(["kill", "-9", str(pid)], capture_output=True)
        self.fail("baseline のテストコマンドが残した sleep が生きている")


class BudgetCapTest(unittest.TestCase):
    """予算の残りで 1 変異の timeout を頭打ちにし、baseline の timeout を予算まで延ばす（GitHub issue #288）.

    見積もりは平均なので、最後の 1 個が hang すると予算 + timeout まで走り、CI の job timeout に当たって
    cancelled になる（結果もログも残らない）。
    """

    setUp = BudgetMainTest.setUp
    _main = BudgetMainTest._main

    def _hang_on_mutation(self) -> str:
        """変異を当てた回だけ hang するテストコマンド（baseline は即座に緑）."""
        (self.root / "check.py").write_text(textwrap.dedent("""\
            import pathlib, time
            if pathlib.Path("t.py").read_text() != "x = 1 > 2\\ny = 3 < 4\\n":
                time.sleep(60)
            """), encoding="utf-8")
        return "python3 check.py"

    def _summary(self, *extra: str) -> tuple[int, dict, float]:
        path = self.root / "s.json"
        t0 = time.monotonic()
        rc, _ = self._main("--summary-json", str(path), *extra)
        return rc, json.loads(path.read_text(encoding="utf-8")), time.monotonic() - t0

    def test_a_hang_is_cut_at_the_budget_and_counted_as_unexecuted(self):
        """本来の timeout（30 秒）に届く前に予算の残りで切り、timeout ではなく未実行に数える."""
        rc, s, took = self._summary("--test-cmd", self._hang_on_mutation(), "--budget-sec", "1.5")
        self.assertEqual(rc, 0)
        self.assertEqual((s["executed"], s["timeout"], s["unexecuted_budget"]), (0, 0, 2))
        self.assertLess(took, 20, "予算を超えて本来の timeout まで待った")

    def test_the_mutant_cut_at_the_budget_is_named_in_the_log(self):
        """どの変異で切ったかを残す（hang の疑いがある変異を回し直すときの手がかり）."""
        _, out = self._main("--test-cmd", self._hang_on_mutation(), "--budget-sec", "1.5")
        self.assertRegex(out, r"\[1/2\] 予算切れ .*t\.py:1 — ")

    def test_a_timeout_within_the_budget_is_still_a_timeout(self):
        """予算に余裕があれば、本来の timeout で切れた変異は従来どおり timeout（無限ループ化の疑い）."""
        rc, s, _ = self._summary("--test-cmd", self._hang_on_mutation(), "--budget-sec", "100",
                                 "--timeout", "1")
        self.assertEqual(rc, 0)
        self.assertEqual((s["executed"], s["timeout"], s["unexecuted_budget"]), (2, 2, 0))

    def test_without_a_budget_a_slow_mutant_is_not_cut(self):
        """予算なし（既定）では頭打ちにしない — 1 秒を超えて落ちる変異は killed のまま."""
        (self.root / "check.py").write_text(textwrap.dedent("""\
            import pathlib, sys, time
            if pathlib.Path("t.py").read_text() != "x = 1 > 2\\ny = 3 < 4\\n":
                time.sleep(1.2)
                sys.exit(1)
            """), encoding="utf-8")
        rc, s, _ = self._summary("--test-cmd", "python3 check.py")
        self.assertEqual(rc, 0)
        self.assertEqual((s["executed"], s["killed"], s["unexecuted_budget"]), (2, 2, 0))

    def test_the_baseline_timeout_follows_the_budget(self):
        """固定のままだと、スイートが伸びて timeout を超えた晩から baseline が毎晩 FATAL になる."""
        seen: list[int] = []
        orig = mt.run_group      # baseline は run_group で回す（単位をグループごと回収する / #318）

        def spy(cmd, cwd, timeout):
            if cmd == ["true"]:
                seen.append(timeout)
            return orig(cmd, cwd, timeout=timeout)

        mt.run_group = spy
        self.addCleanup(setattr, mt, "run_group", orig)
        baselines = []
        for extra in (("--budget-sec", "5000"), (), ("--budget-sec", "10")):
            before = len(seen)
            self._main(*extra)
            baselines.append(seen[before])   # 各回の最初の呼び出しが baseline（その後は変異ごとの判定）
        self.assertEqual(baselines, [5000, 1800, 1800])

    def test_the_default_test_command_stops_at_the_first_failure(self):
        """落ちる変異は最初の失敗で止める（1 変異 = フルスイートの所要を縮める / #288）."""
        self.assertIn("-f", mt.DEFAULT_TEST_CMD.split())


class SkipKeysTest(unittest.TestCase):
    """`--skip-keys` と集計のキー（nightly が済みの変異を晩をまたいで持ち越す / GitHub issue #288）."""

    setUp = BudgetMainTest.setUp
    _main = BudgetMainTest._main

    def _keys(self) -> list[str]:
        """main と同じ方法で数えた、t.py の 2 変異のキー（行順）."""
        ms = mt.build_mutants({self.root / "t.py": {1, 2}})
        k = mt.mutant_keys(ms)
        return [k[id(m)] for m in ms]

    def _summary(self, *extra: str) -> tuple[int, dict]:
        path = self.root / "s.json"
        rc, _ = self._main("--summary-json", str(path), *extra)
        return rc, json.loads(path.read_text(encoding="utf-8"))

    def test_a_full_run_records_every_key_as_executed(self):
        keys = self._keys()
        self.assertEqual(len(set(keys)), 2)
        rc, s = self._summary()
        self.assertEqual((s["schema"], s["keys_all"], s["keys_executed"], s["skipped_done"]),
                         (2, sorted(keys), sorted(keys), 0))

    def test_marked_line_mutants_stay_out_of_the_summary(self):
        """印の行の変異をキーにも件数にも入れない（入れると実行されないキーが持ち越しに残り続ける / #363）."""
        keys = self._keys()
        (self.root / "t.py").write_text("x = 1 > 2\ny = 3 < 4  # mutation-ok: 等価\n", encoding="utf-8")
        rc, s = self._summary()
        self.assertEqual((s["generated"], s["executed"], s["keys_all"], s["keys_executed"]),
                         (1, 1, [keys[0]], [keys[0]]))

    def test_marked_lines_are_listed_when_everything_is_done(self):
        """済みで全件除外して早期に終わる回も、印で外した数を出す."""
        keys = self._keys()
        (self.root / "t.py").write_text(
            "x = 1 > 2\ny = 3 < 4\nz = 5 >= 6  # mutation-ok: 等価\n", encoding="utf-8")
        (self.root / "done.txt").write_text("\n".join(keys), encoding="utf-8")
        rc, out = self._main("--skip-keys", str(self.root / "done.txt"))
        self.assertEqual(rc, 0)
        self.assertIn("未実行の変異は無い", out)
        self.assertIn("印（# mutation-ok:）で外した: 1 個（1 行）\n"
                      "  t.py:3  1 個（>= を > に（境界を 1 つ狭める））\n", out)

    def test_count_is_read_when_everything_is_done(self):
        """済みで全件除外して早期に終わる回も、印に書いた数で黙る / 数が無ければ鳴る（#569）."""
        keys = self._keys()
        for mark, warns in (("# mutation-ok(2): 等価", False), ("# mutation-ok: 等価", True)):
            with self.subTest(mark=mark):
                (self.root / "t.py").write_text(
                    f"x = 1 > 2\ny = 3 < 4\nw = 5 < 6 and v  {mark}\n", encoding="utf-8")
                (self.root / "done.txt").write_text("\n".join(keys), encoding="utf-8")
                _, out = self._main("--skip-keys", str(self.root / "done.txt"))
                self.assertIn("未実行の変異は無い", out)
                self.assertIn("  t.py:3  2 個（", out)
                self.assertEqual("WARN: 1 行の印で 2 個を外した。" in out, warns)

    def test_done_keys_are_skipped(self):
        keys = self._keys()
        (self.root / "done.txt").write_text(keys[0] + "\n", encoding="utf-8")
        rc, s = self._summary("--skip-keys", str(self.root / "done.txt"))
        self.assertEqual(rc, 0)
        self.assertEqual((s["executed"], s["skipped_done"]), (1, 1))
        self.assertEqual(s["keys_all"], sorted(keys), "範囲内の全キー（済みを含む）が無いと済み集合を刈り込めない")
        self.assertEqual(s["keys_executed"], [keys[1]])

    def test_when_everything_is_done_the_baseline_is_not_run(self):
        """全部済みなら baseline（フルスイート 1 回）も回さない。赤いテストコマンドでも FATAL にならない."""
        keys = self._keys()
        (self.root / "done.txt").write_text("\n".join(keys), encoding="utf-8")
        path = self.root / "s.json"
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            rc = mt.main(["--file", "t.py", "--test-cmd", "false", "--skip-keys", str(self.root / "done.txt"),
                          "--summary-json", str(path)])
        s = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(rc, 0)
        self.assertEqual((s["generated"], s["executed"], s["skipped_done"], s["keys_executed"]), (0, 0, 2, []))
        self.assertEqual(s["keys_all"], sorted(keys))
        self.assertIn("未実行の変異は無い", out.getvalue())

    def test_the_shards_cover_every_mutant_exactly_once(self):
        """どの台も範囲内の全キーを書き、回した分は重ならず、合わせて全部になる（GitHub issue #803）."""
        keys = self._keys()
        got = [self._summary("--shard", f"{i}/2")[1] for i in (1, 2)]
        self.assertEqual([s["keys_all"] for s in got], [sorted(keys)] * 2)
        self.assertEqual([s["generated"] for s in got], [1, 1])
        self.assertEqual([s["keys_executed"] for s in got], [[keys[0]], [keys[1]]])

    def test_a_shard_divides_what_is_left_after_the_done_keys(self):
        """済みを除く前に配ると、済みの変異が多い台だけ早く終わる."""
        keys = self._keys()
        (self.root / "done.txt").write_text(keys[0] + "\n", encoding="utf-8")
        _, s = self._summary("--skip-keys", str(self.root / "done.txt"), "--shard", "1/2")
        self.assertEqual((s["keys_executed"], s["skipped_done"]), ([keys[1]], 1))

    def test_an_empty_shard_still_records_the_range(self):
        """どの台も範囲全体を書く、という merge の前提を、割り当てが無い台でも守る."""
        path = self.root / "s.json"
        rc, out = self._main("--shard", "3/3", "--summary-json", str(path))
        s = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual((rc, s["generated"], s["keys_executed"]), (0, 0, []))
        self.assertEqual(s["keys_all"], sorted(self._keys()))
        self.assertIn("割り当てる変異が無い", out)

    def test_only_the_first_shard_lists_the_marked_lines(self):
        """印の一覧は範囲全体の分なので、どの台も出すと起票の本文に同じ一覧が台数ぶん並ぶ."""
        (self.root / "t.py").write_text(
            "x = 1 > 2\ny = 3 < 4\nz = 5 >= 6  # mutation-ok: 等価\n", encoding="utf-8")
        for shard, want in (("1/3", True), ("2/3", False), ("3/3", False)):
            with self.subTest(shard=shard):
                _, out = self._main("--shard", shard)
                self.assertEqual("で外した: 1 個" in out, want)

    def test_a_malformed_shard_is_rejected(self):
        for raw in ("0/3", "4/3", "1", "a/b"):
            with self.subTest(raw=raw), self.assertRaises(SystemExit) as e:
                self._main("--shard", raw)
            self.assertEqual(e.exception.code, 2)

    def test_an_unreadable_skip_file_stops(self):
        rc, _ = self._main("--skip-keys", str(self.root / "missing.txt"))
        self.assertEqual(rc, 2)


class JudgeTest(unittest.TestCase):
    """2 段判定（関連テスト → フルスイート / GitHub issue #288 の E'）.

    関連テストで落ちる変異はフルスイートでも落ちるので killed を確定してよい。生存と timeout は
    フルスイートでだけ確定する（関連テストの漏れは遅くなるだけで、判定を変えない）。
    """

    setUp = ApplyAndTestTest.setUp
    _mutant = ApplyAndTestTest._mutant

    def sh(self, body: str) -> list[str]:
        script = self.root / ("s%d.sh" % len(list(self.root.glob("s*.sh"))))
        script.write_text(body, encoding="utf-8")
        return ["bash", str(script)]

    def second(self) -> list[str]:
        """2 段目: 呼ばれたら印を残して落ちる."""
        return self.sh('touch "%s"; exit 1\n' % (self.root / "second-ran"))

    def test_a_kill_in_the_first_stage_is_final(self):
        got = mt.judge(self._mutant(), [(["false"], 30), (self.second(), 30)], None)
        self.assertEqual(got, ("killed", 0, False))
        self.assertFalse((self.root / "second-ran").exists(), "関連テストで落ちたのにフルスイートを回した")
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_a_pass_in_the_first_stage_is_checked_by_the_second(self):
        self.assertEqual(mt.judge(self._mutant(), [(["true"], 30), (["true"], 30)], None), ("survived", 1, False))
        self.assertEqual(mt.judge(self._mutant(), [(["true"], 30), (self.second(), 30)], None)[:2], ("killed", 1))

    def test_a_first_stage_that_ran_nothing_is_not_a_kill(self):
        """`-k` が当たらない unittest は 0 件で exit 5。落ちたと読むと変異を殺したことになる."""
        empty = self.sh('echo "Ran 0 tests in 0.000s" >&2; exit 5\n')
        self.assertEqual(mt.judge(self._mutant(), [(empty, 30), (["true"], 30)], None)[:2], ("survived", 1))
        ran = self.sh('echo "Ran 3 tests in 0.010s" >&2; exit 1\n')
        self.assertEqual(mt.judge(self._mutant(), [(ran, 30), (["true"], 30)], None)[:2], ("killed", 0))

    def test_a_first_stage_timeout_is_settled_by_the_second(self):
        self.assertEqual(mt.judge(self._mutant(), [(["sleep", "5"], 1), (["true"], 30)], None),
                         ("survived", 1, False))
        self.assertEqual(mt.judge(self._mutant(), [(["true"], 30), (["sleep", "5"], 1)], None),
                         ("timeout", 1, False))

    def test_a_syntax_error_in_the_first_stage_is_invalid(self):
        broken = self.sh('echo "SyntaxError: invalid syntax" >&2; exit 1\n')
        self.assertEqual(mt.judge(self._mutant(), [(broken, 30), (self.second(), 30)], None)[:2], ("invalid", 0))
        self.assertFalse((self.root / "second-ran").exists())

    def test_a_first_stage_cut_by_the_deadline_does_not_run_the_second(self):
        """予算で切った段の後に次の段へ進んでも残りが無い。予算切れとしてその場で止める."""
        got = mt.judge(self._mutant(), [(["sleep", "5"], 30), (self.second(), 30)], time.monotonic() + 1)
        self.assertEqual(got, ("timeout", 0, True))
        self.assertFalse((self.root / "second-ran").exists())

    def test_the_deadline_caps_the_stage_and_says_so(self):
        got = mt.judge(self._mutant(), [(["sleep", "5"], 30)], time.monotonic() + 1)
        self.assertEqual(got, ("timeout", 0, True))
        self.assertEqual(mt.judge(self._mutant(), [(["true"], 30)], time.monotonic() + 100), ("survived", 0, False))


class RelatedModulesTest(unittest.TestCase):
    """関連テストの選び方（外れても判定は変わらず、遅くなるだけ）."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self._orig_root = mt.ROOT
        mt.ROOT = self.root
        self.addCleanup(lambda: setattr(mt, "ROOT", self._orig_root))
        (self.root / "plug" / "lib").mkdir(parents=True)
        (self.root / "plug" / "lib" / "a.sh").write_text("x=1\n", encoding="utf-8")
        (self.root / "plug" / "b.sh").write_text('source "$(dirname "$0")/lib/a.sh"\n', encoding="utf-8")
        (self.root / "other").mkdir()
        (self.root / "other" / "c.sh").write_text("source a.sh\n", encoding="utf-8")
        self.tests = self.root / "tests"
        self.tests.mkdir()

    def strings(self, **mods: str) -> dict[str, str]:
        return {name: mt._strings_of(textwrap.dedent(src)) for name, src in mods.items()}

    def test_docstrings_and_comments_are_not_references(self):
        got = mt._strings_of(textwrap.dedent('''\
            """実行: python3 a.py"""
            # a.py を叩く
            def f():
                """a.py の docstring"""
                return "scripts/b.py"
            '''))
        self.assertIn("scripts/b.py", got)
        self.assertNotIn("a.py", got)
        self.assertEqual(mt._strings_of("def ("), "")

    def test_a_sourced_file_is_reached_through_its_caller_in_the_same_plugin(self):
        strings = self.strings(test_b='SCRIPT = "plug/b.sh"\n', test_doc='"""a.sh を見る"""\n',
                               test_c='SCRIPT = "other/c.sh"\n', test_a='SCRIPT = "lib/a.sh"\n')
        got = mt.related_modules(self.root / "plug" / "lib" / "a.sh", strings)
        self.assertEqual(got, ["test_a", "test_b"], "別のプラグインの c.sh はたどらない・docstring は数えない")

    def test_only_source_files_are_followed(self):
        """md・テスト・読めないもの（拡張子が .sh のディレクトリ）は、参照していても 1 段たどる先にしない."""
        (self.root / "plug" / "README.md").write_text("a.sh を使う\n", encoding="utf-8")
        (self.root / "plug" / "tests").mkdir()
        (self.root / "plug" / "tests" / "test_helper.py").write_text('X = "a.sh"\n', encoding="utf-8")
        (self.root / "plug" / "d.sh").mkdir()      # b.sh（a.sh を参照）の直後に並ぶ
        strings = self.strings(test_readme='P = "plug/README.md"\n', test_th='P = "test_helper.py"\n',
                               test_d='P = "plug/d.sh"\n', test_b='P = "plug/b.sh"\n')
        self.assertEqual(mt.related_modules(self.root / "plug" / "lib" / "a.sh", strings), ["test_b"])

    def test_discover_dir_is_read_from_the_test_command(self):
        self.assertEqual(mt.discover_dir("python3 -m unittest discover -s x/tests -f".split()), "x/tests")
        self.assertEqual(mt.discover_dir("python3 -m unittest discover -f -s x/tests".split()), "x/tests")
        self.assertEqual(mt.discover_dir("python3 -m unittest discover -s x/tests".split()), "x/tests")
        self.assertIsNone(mt.discover_dir("python3 -m unittest discover".split()))
        self.assertIsNone(mt.discover_dir("pytest -s x y z w".split()))
        self.assertIsNone(mt.discover_dir("python3 -m unittest discover -s".split()))

    def test_a_narrowed_test_command_disables_it(self):
        """1 段目は -k で組み直すので、利用者の絞り込みの外まで回して「絞った範囲では生存」を killed にする."""
        for narrowed in ("-p test_x.py", "-k SomeTest", "-t .", "-v"):
            with self.subTest(narrowed=narrowed):
                cmd = ("python3 -m unittest discover -s x/tests -f " + narrowed).split()
                self.assertIsNone(mt.discover_dir(cmd))

    def test_a_python_file_is_found_through_its_imports(self):
        """`from report_counts import ...` は名前（.py）を書かないので、文字列だけでは見つからない."""
        (self.root / "plug" / "lib" / "rc.py").write_text("def f():\n    return 1\n", encoding="utf-8")
        (self.root / "plug" / "tool.sh").write_text("python3 - <<'PY'\nfrom rc import f\nPY\n", encoding="utf-8")
        raws = {"test_rc": "from rc import f\n", "test_pkg": "from lib.rc import f\n",
                "test_from": "from lib import rc\n", "test_tool": 'S = "plug/tool.sh"\n',
                "test_other": "from rcx import f\nimport rc_more\n"}
        strings = {mod: mt._strings_of(src) for mod, src in raws.items()}
        got = mt.related_modules(self.root / "plug" / "lib" / "rc.py", strings, raws)
        self.assertEqual(got, ["test_from", "test_pkg", "test_rc", "test_tool"])
        self.assertEqual(mt.related_modules(self.root / "plug" / "lib" / "rc.py", strings), ["test_tool"],
                         "raws が無ければ import では探さない")


class RelatedFirstMainTest(unittest.TestCase):
    """--related-first の配線（関連テストで決着した数とフルスイートの回数を集計に残す）."""

    setUp = BudgetMainTest.setUp

    def write_tests(self, check_y: bool) -> None:
        # 境界上の値にする（`1 > 2` の `>=` 化は結果が同じで、どのテストでも殺せない等価変異になる）
        (self.root / "t.py").write_text("x = 2 > 2\ny = 4 < 4\n", encoding="utf-8")
        tests = self.root / "tests"
        tests.mkdir(exist_ok=True)
        body = textwrap.dedent("""\
            import pathlib, unittest
            SRC = pathlib.Path(__file__).resolve().parent.parent / "t.py"
            class T(unittest.TestCase):
                def ns(self):
                    ns = {}
                    exec(SRC.read_text(), ns)
                    return ns
                def test_x(self):
                    self.assertIs(self.ns()["x"], False)
            """)
        if check_y:
            body += "    def test_y(self):\n        self.assertIs(self.ns()[\"y\"], False)\n"
        (tests / "test_t.py").write_text(body, encoding="utf-8")
        # 関連しない重いモジュール（関連テストの組がフルスイートの半分を超えないようにする）。
        # 差は sleep の秒数しか無いので、python の起動がその秒数を超えると組が捨てられる。1 秒では
        # run-tests.py の 8 並列で CPU が混んだ回に足りなかった（2026-10-25 の実測で 1 回）ので 3 秒にした
        (tests / "test_other.py").write_text("import time, unittest\nclass O(unittest.TestCase):\n"
                                             "    def test_o(self):\n        time.sleep(3)\n", encoding="utf-8")

    def stage(self, name: str, cmd: str = "python3 -m unittest discover -s tests -f", full_sec: float = 1000.0,
              timeout: int = 0, deadline: float | None = None, unit_sec: dict | None = None):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            got = mt.Related(cmd.split(), full_sec, timeout, deadline, unit_sec).stage(self.root / name)
        return got, out.getvalue()

    def run_main(self, *extra: str) -> tuple[int, str, dict]:
        import contextlib
        import io
        path = self.root / "s.json"
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            rc = mt.main(["--file", "t.py", "--test-cmd", "python3 -m unittest discover -s tests -f",
                          "--summary-json", str(path), *extra])
        return rc, out.getvalue(), json.loads(path.read_text(encoding="utf-8"))

    def test_kills_are_settled_by_the_related_tests(self):
        self.write_tests(check_y=True)
        rc, out, s = self.run_main("--related-first")
        self.assertEqual((s["killed"], s["survived"]), (2, 0))
        self.assertEqual((s["related_decided"], s["full_runs"]), (2, 0))
        self.assertIn("関連テスト test_t: baseline", out)
        self.assertIn("（関連テスト）", out)

    def test_a_survivor_of_the_related_tests_is_settled_by_the_full_suite(self):
        self.write_tests(check_y=False)
        rc, out, s = self.run_main("--related-first")
        self.assertEqual((s["killed"], s["survived"], s["related_decided"], s["full_runs"]), (1, 1, 1, 1))
        survivor = next(l for l in out.splitlines() if "SURVIVED" in l)
        self.assertNotIn("（関連テスト）", survivor, "フルスイートで決めた変異を関連テストの決着と表示している")

    def test_without_the_flag_every_mutant_runs_the_full_suite(self):
        self.write_tests(check_y=True)
        rc, out, s = self.run_main()
        self.assertEqual((s["killed"], s["related_decided"], s["full_runs"]), (2, 0, 2))
        self.assertNotIn("関連テスト", out)

    def test_a_red_related_set_falls_back_to_the_full_suite(self):
        """関連テストが変異前から赤い組を 1 段目に使うと、どの変異も「落ちた」に見える."""
        self.write_tests(check_y=True)
        (self.root / "tests" / "test_t.py").write_text(
            (self.root / "tests" / "test_t.py").read_text(encoding="utf-8")
            + "    def test_red(self):\n        if SRC.read_text() == 'x = 2 > 2\\ny = 4 < 4\\n':\n"
              "            self.fail('baseline で赤い')\n", encoding="utf-8")
        stage, out = self.stage("t.py")
        self.assertIsNone(stage)
        self.assertIn("変異前に緑でない", out)

    def test_a_file_without_related_tests_goes_straight_to_the_full_suite(self):
        """関連テストが無いファイルで 1 段目を組むと、-k の無い（＝全件の）コマンドを 2 回回すことになる."""
        self.write_tests(check_y=True)
        (self.root / "u.py").write_text("z = 1\n", encoding="utf-8")
        stage, out = self.stage("u.py")
        self.assertIsNone(stage)
        self.assertIn("見つからない", out)
        self.assertNotIn("baseline", out)

    def test_a_test_command_that_is_not_discover_disables_it(self):
        self.write_tests(check_y=True)
        stage, out = self.stage("t.py", cmd="true")
        self.assertIsNone(stage)
        self.assertIn("WARN: --related-first", out)
        self.assertNotIn("baseline", out)
        self.assertNotIn("見つからない", out, "無効なのにファイルごとの対応付けを始めている")

    def test_a_related_set_near_the_full_suite_cost_is_not_used(self):
        """生存する変異は 1 段目とフルスイートの両方を払う。半分を超える組では速くならない."""
        self.write_tests(check_y=True)
        stage, out = self.stage("t.py", full_sec=0.0001)
        self.assertIsNone(stage)
        self.assertIn("フルスイートの半分を超える", out)

    def test_a_set_that_clearly_exceeds_the_full_suite_is_dropped_without_running(self):
        """測っては捨てる組に、毎晩予算の 2〜3 割を使っていた（GitHub issue #803）."""
        self.write_tests(check_y=True)
        with mock.patch.object(mt, "run_group", side_effect=AssertionError("測っている")):
            stage, out = self.stage("t.py", full_sec=10.0, unit_sec={"test_t.A": 6.0, "test_t.B": 5.0})
        self.assertIsNone(stage)
        self.assertIn("見積もり 11.0s がフルスイートを超える", out)

    def test_a_set_estimated_at_exactly_the_full_suite_is_measured(self):
        self.write_tests(check_y=True)
        _, out = self.stage("t.py", full_sec=10.0, unit_sec={"test_t.A": 6.0, "test_t.B": 4.0})
        self.assertNotIn("見積もり", out)
        self.assertIn("関連テスト test_t: baseline", out)

    def test_a_set_that_may_fit_is_still_measured(self):
        """並列で測った秒数は長めに出るので、超えるか微妙な組は測って決める。関係の無い単位は数えない."""
        self.write_tests(check_y=True)
        stage, out = self.stage("t.py", unit_sec={"test_t": 900.0, "test_other": 5000.0, "test_t2.A": 5000.0})
        self.assertIsNotNone(stage)
        self.assertIn("関連テスト test_t: baseline", out)

    def test_main_estimates_from_the_units_of_the_baseline(self):
        self.write_tests(check_y=True)
        with mock.patch.object(mt, "read_unit_seconds", return_value={"test_t.T": 99999.0}) as read:
            _, out, s = self.run_main("--related-first")
        self.assertEqual(read.call_count, 1)
        self.assertEqual((s["killed"], s["related_decided"], s["full_runs"]), (2, 0, 2))
        self.assertIn("見積もり 99999.0s", out)

    def test_unit_seconds_come_from_the_coordinator(self):
        self.write_tests(check_y=True)
        seen: list[dict] = []
        orig = mt.read_unit_seconds
        with mock.patch.object(mt, "read_unit_seconds", side_effect=lambda p: seen.append(orig(p)) or seen[-1]):
            self.run_main("--related-first", "--jobs", "2")
            self.run_main("--related-first", "--jobs", "1")
        self.assertEqual(sorted(seen[0]), ["test_other", "test_t"])
        self.assertGreater(seen[0]["test_other"], 3)
        self.assertEqual(seen[1], {}, "1 プロセスで回した回は単位ごとの所要が無い")

    def test_broken_unit_seconds_are_read_as_empty(self):
        path = self.root / "u.json"
        for body in ("{", "[1]"):
            path.write_text(body, encoding="utf-8")
            self.assertEqual(mt.read_unit_seconds(path), {})

    def test_the_stage_is_built_once_on_first_use(self):
        """予算で手が届かないファイルの分まで、関連テストの baseline を先払いしない。同じ組は 1 回だけ回す."""
        self.write_tests(check_y=True)
        (self.root / "t2.py").write_text("w = 1\n", encoding="utf-8")
        tt = self.root / "tests" / "test_t.py"
        tt.write_text(tt.read_text(encoding="utf-8") + 'OTHER = "t2.py"\n', encoding="utf-8")
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rel = mt.Related("python3 -m unittest discover -s tests -f".split(), 1000.0, 0, None)
            self.assertEqual(rel.by_set, {})
            first = rel.stage(self.root / "t.py")
            self.assertIs(rel.stage(self.root / "t.py"), first)
            self.assertIs(rel.stage(self.root / "t2.py"), first, "同じ組の baseline を回し直している")
        self.assertEqual(first[0][-2:], ["-k", "test_t.*"])
        self.assertEqual(out.getvalue().count("baseline"), 1)

    def test_an_unreadable_test_module_is_skipped(self):
        """壊れたシンボリックリンクなど。読めないモジュールに前のモジュールの中身を当てない."""
        self.write_tests(check_y=True)
        (self.root / "tests" / "test_u_broken.py").symlink_to(self.root / "missing.py")
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            rel = mt.Related("python3 -m unittest discover -s tests -f".split(), 1000.0, 0, None)
        self.assertIn("test_t", rel.strings)
        self.assertNotIn("test_u_broken", rel.strings)
        self.assertNotIn("test_u_broken", rel.raws)

    def test_an_explicit_timeout_applies_to_the_first_stage(self):
        self.write_tests(check_y=True)
        stage, _ = self.stage("t.py", timeout=7)
        self.assertEqual(stage[1], 7)
        stage, _ = self.stage("t.py")
        self.assertGreaterEqual(stage[1], 30)

    def test_the_baseline_of_a_set_is_cut_at_the_deadline(self):
        self.write_tests(check_y=True)
        (self.root / "tests" / "test_t.py").write_text(
            (self.root / "tests" / "test_t.py").read_text(encoding="utf-8")
            + "    def test_slow(self):\n        import time\n        time.sleep(5)\n", encoding="utf-8")
        t0 = time.monotonic()
        stage, out = self.stage("t.py", deadline=time.monotonic() + 1)
        self.assertIsNone(stage)
        self.assertLess(time.monotonic() - t0, 4)

    def test_the_full_suite_runs_in_parallel_unless_jobs_is_1(self):
        """判定はどちらでも同じ。並列で回したかは見出しに出す（#318）."""
        self.write_tests(check_y=False)
        # 回るたびに起動の形を 1 行残す（取りまとめ役の単位は `python -c`、1 プロセスは `-m unittest`）
        how = self.root / "how.txt"
        (self.root / "tests" / "test_how.py").write_text(
            "import sys, unittest\n\n\nclass H(unittest.TestCase):\n    def test_how(self):\n"
            f"        with open({str(how)!r}, 'a') as f:\n            f.write(sys.argv[0] + '\\n')\n",
            encoding="utf-8")
        for jobs, parallel in (("2", True), ("1", False)):
            with self.subTest(jobs=jobs):
                how.unlink(missing_ok=True)
                rc, out, s = self.run_main("--jobs", jobs)
                self.assertEqual((s["killed"], s["survived"], s["full_runs"]), (1, 1, 2))
                self.assertEqual("run-tests.py の取りまとめ役で" in out, parallel)
                # baseline と、変異ごとの最後の段のどちらも同じ経路で回す
                runs = how.read_text(encoding="utf-8").split()
                self.assertGreaterEqual(len(runs), 2)
                self.assertEqual({r == "-c" for r in runs}, {parallel}, runs)


class FullSuiteCmdTest(unittest.TestCase):
    """フルスイートの判定を run-tests.py の取りまとめ役に渡す条件（GitHub issue #318）."""

    def setUp(self) -> None:
        self._orig_root = mt.ROOT
        mt.ROOT = Path("/repo")
        self.addCleanup(lambda: setattr(mt, "ROOT", self._orig_root))

    def test_a_plain_discover_goes_to_the_coordinator(self):
        self.assertEqual(mt.full_suite_cmd("python3 -m unittest discover -s tests -f".split(), 0),
                         ["python3", str(mt.RUN_TESTS), "--_coordinator", "0", "--tests-dir", "/repo/tests",
                          "--cwd", "/repo", "--failfast"])

    def test_failfast_only_follows_the_f_flag(self):
        self.assertNotIn("--failfast", mt.full_suite_cmd("python3 -m unittest discover -s tests".split(), 4))

    def test_one_job_or_a_narrowed_command_stays_as_given(self):
        for cmd, jobs in (("python3 -m unittest discover -s tests -f", 1),
                          ("python3 -m unittest discover -s tests -f -k Foo", 4),
                          ("python3 check.py", 4)):
            with self.subTest(cmd=cmd, jobs=jobs):
                self.assertEqual(mt.full_suite_cmd(cmd.split(), jobs), cmd.split())

    def test_the_coordinator_arg_matches_run_tests(self):
        """引数の名前を複製しているので、run-tests.py 側の正本とずれたら落とす."""
        self.assertIn(f'COORDINATOR_ARG = "{mt.RUN_TESTS_COORDINATOR_ARG}"', mt.RUN_TESTS.read_text(encoding="utf-8"))

    def test_the_command_parses_with_run_tests_own_parser(self):
        """引数の形（位置引数とオプション）も正本の `coordinator_args` で解釈できること.

        期待値を mutation-test 側で組むだけだと、run-tests 側でオプション名が変わっても緑のまま、nightly の
        baseline が argparse の exit 2 で毎晩 FATAL になる。
        """
        spec = importlib.util.spec_from_file_location("_run_tests_for_mutation_test", mt.RUN_TESTS)
        rt = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rt)
        cmd = mt.full_suite_cmd("python3 -m unittest discover -s tests -f".split(), 3)
        self.assertEqual(cmd[2], rt.COORDINATOR_ARG)
        self.assertEqual(rt.coordinator_args([*cmd[3:], "--durations", "/tmp/u.json"]).durations, Path("/tmp/u.json"))
        a = rt.coordinator_args(cmd[3:])
        self.assertEqual((a.jobs, a.failfast, a.tests_dir, a.cwd), (3, True, Path("/repo/tests"), Path("/repo")))


class LastStageTest(unittest.TestCase):
    """最後の段は取りまとめ役で回す。ただし取りまとめ役そのものの変異は 1 プロセスで判定する（#318）."""

    TEST = "python3 -m unittest discover -s tests -f".split()

    def setUp(self) -> None:
        self.full = mt.full_suite_cmd(self.TEST, 4)

    def test_other_files_use_the_coordinator(self):
        self.assertEqual(mt.last_stage(mt.ROOT / "x.py", self.TEST, self.full, 60, 0), (self.full, 60))

    def test_run_tests_itself_runs_in_one_process_with_a_longer_timeout(self):
        self.assertEqual(mt.last_stage(mt.RUN_TESTS, self.TEST, self.full, 60, 0),
                         (self.TEST, mt.BASELINE_TIMEOUT))

    def test_an_explicit_timeout_wins(self):
        self.assertEqual(mt.last_stage(mt.RUN_TESTS, self.TEST, self.full, 60, 90), (self.TEST, 90))

    def test_without_the_coordinator_nothing_changes(self):
        self.assertEqual(mt.last_stage(mt.RUN_TESTS, self.TEST, self.TEST, 60, 0), (self.TEST, 60))


class RunGroupSweepTest(unittest.TestCase):
    """正常に終わった回もグループの残りを落とす（並列判定で止めた単位の孫を残さない / #318）."""

    @staticmethod
    def state(pid: int) -> str:
        return subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()

    def test_a_leftover_grandchild_is_killed(self):
        # 孫がパイプを握ると communicate が EOF を待ち続けるので、出力は捨てさせる（単位の出力は一時ファイルに向く）
        code = ("import subprocess; p = subprocess.Popen(['sleep', '30'], stdout=subprocess.DEVNULL, "
                "stderr=subprocess.DEVNULL); print(p.pid)")
        res = mt.run_group([sys.executable, "-c", code], Path.cwd(), timeout=30)
        pid = int(res.stdout.strip())
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            state = self.state(pid)
            if not state or state.startswith("Z"):
                return
            time.sleep(0.1)
        # 生きていると確かめた経路でだけ落とす（消えた pid は別のプロセスに再利用されうる）
        subprocess.run(["kill", "-9", str(pid)], capture_output=True)
        self.fail("グループに残った sleep が生きている")


class SummaryJsonTest(unittest.TestCase):
    """`--summary-json` が未実行の件数を残す（GitHub issue #288）.

    nightly は生存が無ければ success で終わるので、予算で打ち切った分はログの 1 行にしか出なかった。
    起票の判定（mutation-nightly-report.py）はこの JSON を読む。exit 0 の回は必ず書く。
    """

    # fixture だけ借りる（継承すると BudgetMainTest のテストがこの名前でもう一度走る）
    setUp = BudgetMainTest.setUp
    _main = BudgetMainTest._main

    def _summary(self, *extra: str) -> tuple[int, dict]:
        path = self.root / "s.json"
        rc, _ = self._main("--summary-json", str(path), *extra)
        return rc, json.loads(path.read_text(encoding="utf-8"))

    def test_budget_exhaustion_is_counted(self):
        rc, s = self._summary("--budget-sec", "0.000001")
        self.assertEqual(rc, 0)
        self.assertEqual((s["generated"], s["executed"], s["unexecuted_budget"], s["unexecuted_max"]),
                         (2, 0, 2, 0))

    def test_max_cut_is_counted(self):
        rc, s = self._summary("--max", "1")
        self.assertEqual((s["generated"], s["executed"], s["unexecuted_max"], s["unexecuted_budget"]),
                         (2, 1, 1, 0))
        self.assertEqual(s["survived"], 1)

    def test_a_full_run_has_nothing_unexecuted(self):
        rc, s = self._summary()
        self.assertEqual((s["generated"], s["executed"], s["survived"], s["killed"]), (2, 2, 2, 0))
        self.assertEqual((s["unexecuted_max"], s["unexecuted_budget"], s["aborted"]), (0, 0, False))

    def test_zero_mutants_still_writes_a_summary(self):
        """exit 0 の早期 return でも書く（書かないと report が「集計が読めない」で起票する）."""
        (self.root / "t.py").write_text("x = 1\n", encoding="utf-8")
        rc, s = self._summary()
        self.assertEqual(rc, 0)
        self.assertEqual((s["generated"], s["executed"], s["aborted"]), (0, 0, False))

    def test_no_summary_without_the_option(self):
        self._main()
        self.assertEqual(list(self.root.glob("*.json")), [])


class RunReportTest(unittest.TestCase):
    """実行の冒頭に出す対象モード・変更行の内訳・走ったテストの件数（GitHub issue #256）.

    どれも読み違えを結果の数字だけで気づけなかった実例への対策。main() を本物の git リポジトリで
    回して出力を見る（git は hook 由来の変数を落とした env で叩く / `git_env`）。
    """

    def setUp(self) -> None:
        import signal
        import subprocess
        from git_env import scrub
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self._orig_root = mt.ROOT
        mt.ROOT = self.root
        self.addCleanup(lambda: setattr(mt, "ROOT", self._orig_root))
        for sig in (signal.SIGTERM, signal.SIGHUP):
            self.addCleanup(signal.signal, sig, signal.getsignal(sig))
        patcher = mock.patch.dict(os.environ, scrub(), clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.git = lambda *a: subprocess.run(["git", *a], cwd=self.root, check=True,
                                             capture_output=True)
        self.git("init", "-q")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")
        (self.root / "t.py").write_text("a = 1 > 2\nb = 3 < 4\nc = 5 > 6\n", encoding="utf-8")
        self.git("add", "t.py")
        self.git("commit", "-qm", "init")
        # unittest の出力を真似る小さなテストコマンド（件数と rc を env で決める）
        (self.root / "fake_tests.py").write_text(
            "import os, sys\n"
            "n = int(os.environ.get('FAKE_RAN', '3'))\n"
            "sys.stderr.write('-' * 70 + '\\nRan %d test%s in 0.001s\\n' % (n, '' if n == 1 else 's'))\n"
            "sys.exit(5 if n == 0 else 0)\n", encoding="utf-8")

    def _main(self, *args: str, ran: int = 3) -> tuple[int, str, str]:
        import contextlib
        import io
        os.environ["FAKE_RAN"] = str(ran)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = mt.main(list(args))
        return rc, out.getvalue(), err.getvalue()

    CMD = ("--test-cmd", "python3 fake_tests.py")

    def test_file_mode_says_it_is_not_a_diff_and_counts_changed_lines(self):
        (self.root / "t.py").write_text("a = 1 > 2\nb = 3 <= 4\nc = 5 > 6\n", encoding="utf-8")
        rc, out, _ = self._main("--file", "t.py", *self.CMD)
        self.assertEqual(rc, 0)
        self.assertIn("対象: ファイル全体（--file。差分ではない）", out)
        # 2 行目（変更行）の <= に当たる変異が 1 個、1・3 行目の > が 2 個
        self.assertIn("未追跡ファイル）1 個 / 既存行 2 個", out)
        self.assertNotIn("変更行に当たる変異が 0 個", out)

    def test_file_mode_warns_when_no_mutant_hits_a_changed_line(self):
        rc, out, _ = self._main("--file", "t.py", *self.CMD)
        self.assertIn("未追跡ファイル）0 個 / 既存行 3 個", out)
        self.assertIn("変更行に当たる変異が 0 個", out)

    def test_an_untracked_file_counts_every_line_as_changed(self):
        (self.root / "new.py").write_text("x = 1 > 2\n", encoding="utf-8")
        rc, out, _ = self._main("--file", "new.py", *self.CMD)
        self.assertIn("未追跡ファイル）1 個 / 既存行 0 個", out)

    def test_diff_mode_names_its_base_and_size(self):
        (self.root / "t.py").write_text("a = 1 > 2\nb = 3 <= 4\nc = 5 >= 6\n", encoding="utf-8")
        rc, out, _ = self._main(*self.CMD)
        self.assertEqual(rc, 0)
        self.assertIn("対象: 差分（--base HEAD）の追加行 — 1 ファイル・2 行のうち変異規則に当たった行 2", out)
        self.assertNotIn("既存行", out, "差分モードに --file の内訳を出している")

    def test_zero_mutants_says_unmeasured_and_skips_the_baseline(self):
        """**変異 0 個を「殺した 0 / 生存 0」と出さない**（検証済みに見える / 実測 2026-10-07）.

        テストコマンドを `false` にしておく — baseline を回していれば「失敗している」で exit 2 になる。
        """
        (self.root / "t.py").write_text("a = 1 > 2\nb = 3\nc = 5 > 6\n", encoding="utf-8")
        rc, out, err = self._main("--test-cmd", "false", "--strict")
        self.assertEqual(rc, 0, err)
        self.assertIn("1 行のうち変異規則に当たった行 0", out)
        self.assertIn("変異 0 個: 対象の行はあるが、どの変異規則にも当たらなかった。", out)
        self.assertIn("未計測", out)
        self.assertNotIn("殺した", out)
        self.assertNotIn("失敗している", err, "変異が無いのに baseline を回している")

    def test_the_number_of_tests_ran_is_shown_with_the_k_filter(self):
        rc, out, _ = self._main("--file", "t.py", "--max", "1", "--test-cmd",
                                "python3 fake_tests.py -k Foo", ran=1)
        self.assertEqual(rc, 0)
        self.assertIn("・1 件 / timeout", out)
        self.assertIn("-k Foo（部分一致）で 1 件", out)

    def test_zero_tests_ran_is_fatal_and_names_the_k_filter(self):
        rc, out, err = self._main("--file", "t.py", "--test-cmd", "python3 fake_tests.py -k Foo", ran=0)
        self.assertEqual(rc, 2)
        self.assertIn("1 件も走っていない", err)
        self.assertIn("-k Foo", err)
        self.assertNotIn("失敗している", err, "0 件を「テストが失敗」と誤って伝えている")
        self.assertNotRegex(out, r"変異 \d+ 個を実行する", "0 件のまま変異を当てている")
        self.assertNotIn("殺した", out, "0 件のまま変異を当てている")

    def test_zero_tests_without_k_is_still_fatal(self):
        rc, _, err = self._main("--file", "t.py", *self.CMD, ran=0)
        self.assertEqual(rc, 2)
        self.assertIn("1 件も走っていない", err)
        self.assertNotIn("-k", err)

    def test_every_option_has_help(self):
        """`--help` にオプション名しか出ないと、実行時に意味が見えない（#256 の 3 件）."""
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            mt.main(["--help"])
        for opt, words in (("--file", "差分ではなくファイル全体"), ("--test-cmd", "shell を通さず"),
                           ("--base", "差分の起点"), ("--max", "上限"), ("--strict", "exit 1")):
            with self.subTest(opt=opt):
                self.assertIn(words, out.getvalue())


class ReportHelperTest(unittest.TestCase):
    def test_tests_ran_reads_unittest_output(self):
        self.assertEqual(mt.tests_ran("...\nRan 12 tests in 0.5s\n\nOK\n"), 12)
        self.assertEqual(mt.tests_ran("Ran 1 test in 0.1s\n"), 1)
        self.assertEqual(mt.tests_ran("Ran 0 tests in 0.000s\n\nNO TESTS RAN\n"), 0)
        self.assertIsNone(mt.tests_ran("5 passed in 0.12s"), "unittest 以外は判定しない")
        self.assertIsNone(mt.tests_ran("log: Ran 3 tests in x"), "行頭でない Ran は拾わない")

    def test_k_patterns(self):
        self.assertEqual(mt.k_patterns("python3 -m unittest -k A -k B".split()), ["A", "B"])
        self.assertEqual(mt.k_patterns("python3 -m unittest -k".split()), [])
        self.assertEqual(mt.k_patterns("python3 -m unittest".split()), [])


class MutantKeyTest(unittest.TestCase):
    """晩をまたいで同じ変異を同定するキー（行の由来 = blame / GitHub issue #288）."""

    setUp = RunReportTest.setUp
    _main = RunReportTest._main

    def keys_of(self, path: str, lines: set[int]) -> dict[tuple[int, str], str]:
        ms = mt.build_mutants({self.root / path: lines})
        k = mt.mutant_keys(ms)
        return {(m.lineno, m.mutated): k[id(m)] for m in ms}

    def test_a_line_keeps_its_keys_when_lines_are_added_above(self):
        before = self.keys_of("t.py", {1})
        t = self.root / "t.py"
        t.write_text("import os\n" + t.read_text(encoding="utf-8"), encoding="utf-8")
        self.git("commit", "-qam", "add a line above")
        after = self.keys_of("t.py", {2})
        self.assertTrue(before)
        self.assertEqual(sorted(before.values()), sorted(after.values()))

    def test_a_renamed_file_keeps_its_keys(self):
        before = self.keys_of("t.py", {1})
        self.git("mv", "t.py", "u.py")
        self.git("commit", "-qm", "rename")
        self.assertEqual(sorted(before.values()), sorted(self.keys_of("u.py", {1}).values()))

    def test_identical_lines_get_different_keys(self):
        """内容で同定すると片方を回しただけで両方が済みになる."""
        (self.root / "t.py").write_text("a = 1 > 2\na = 1 > 2\n", encoding="utf-8")
        self.git("commit", "-qam", "duplicate")
        k = self.keys_of("t.py", {1, 2})
        first = {v for (ln, _), v in k.items() if ln == 1}
        second = {v for (ln, _), v in k.items() if ln == 2}
        self.assertTrue(first)
        self.assertEqual(first & second, set())

    def test_a_rewritten_line_gets_new_keys(self):
        before = self.keys_of("t.py", {1})
        (self.root / "t.py").write_text("a = 1 > 9\nb = 3 < 4\nc = 5 > 6\n", encoding="utf-8")
        self.git("commit", "-qam", "rewrite")
        self.assertEqual(set(before.values()) & set(self.keys_of("t.py", {1}).values()), set())

    def test_the_same_line_in_two_files_gets_different_keys(self):
        """同じコミットで同じ行番号に同じ内容を入れた 2 ファイルは、由来のパスで分かれる."""
        for name in ("p.py", "q.py"):
            (self.root / name).write_text("a = 1 > 2\n", encoding="utf-8")
        self.git("add", "p.py", "q.py")
        self.git("commit", "-qm", "twins")
        p, q = self.keys_of("p.py", {1}), self.keys_of("q.py", {1})
        self.assertTrue(p)
        self.assertEqual(set(p.values()) & set(q.values()), set())

    def test_a_failing_git_diff_is_fatal_not_an_empty_range(self):
        """範囲 0 個で exit 0 すると、nightly は回し切ったと判定して持ち越しを捨てる."""
        path = self.root / "s.json"
        rc, out, err = self._main("--base", "no-such-ref", "--summary-json", str(path))
        self.assertEqual(rc, 2)
        self.assertIn("git diff --unified=0 no-such-ref が失敗した", err)
        self.assertFalse(path.exists(), "集計を書くと advance が範囲を回し切ったと読む")
        rc, out, _ = self._main("--base", "HEAD", "--summary-json", str(path))
        self.assertEqual(rc, 0, "対: 存在する起点では変更行なしで正常に終わる")

    def test_an_uncommitted_line_is_keyed_by_its_content(self):
        import hashlib
        (self.root / "t.py").write_text("a = 7 > 2\nb = 3 < 4\nc = 5 > 6\n", encoding="utf-8")
        k = self.keys_of("t.py", {1})
        self.assertTrue(k)
        for (_, mutated), key in k.items():
            want = hashlib.sha1("\0".join(("worktree", "t.py", "1", "a = 7 > 2", mutated)).encode()).hexdigest()[:16]
            self.assertEqual(key, want)

    def test_identical_uncommitted_lines_get_different_keys(self):
        (self.root / "t.py").write_text("a = 7 > 2\na = 7 > 2\n", encoding="utf-8")
        k = self.keys_of("t.py", {1, 2})
        first = {v for (ln, _), v in k.items() if ln == 1}
        self.assertTrue(first)
        self.assertEqual(first & {v for (ln, _), v in k.items() if ln == 2}, set())

    def test_a_file_that_cannot_be_blamed_is_warned(self):
        import contextlib
        import io
        (self.root / "new.py").write_text("a = 1 > 2\n", encoding="utf-8")     # 未追跡
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertTrue(self.keys_of("new.py", {1}))
        self.assertIn("WARN: new.py を blame できない", err.getvalue())
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.keys_of("t.py", {1})
        self.assertEqual(err.getvalue(), "")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""`project-hub/references/roles.json`（hub と sub の役割の表）と `hub.py` の一致の回帰テスト.

なぜあるか（GitHub issue #734）: hub の役割は表と SKILL.md の文面で縛り、hub.py の中だけを
`require_hub` で機械的に守る（hook は入れない / 2026-12-21 決定）。表で hub だけが使うとした
サブコマンドが `require_hub` を呼ばなくなる・新しいサブコマンドを表に足し忘れる、のどちらも
出力を見ても異常に見えないので、表と hub.py の構文木を突き合わせて固定する。

期待値は hub.py を実行せずに、テスト側で構文木から独立に作る（`build_parser` の `add("<名前>", <関数>, ...)`
と、その関数の本体の `require_hub(...)` の呼び出し）。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HUB = ROOT / "project-hub" / "scripts" / "hub.py"
ROLES = ROOT / "project-hub" / "references" / "roles.json"
SKILL = ROOT / "project-hub" / "skills" / "hub" / "SKILL.md"

BY = {"hub", "sub", "any", "hook"}
GUARDS = {"require_hub", "require_hub_when", "none"}
EXEMPT = {"init", "takeover", "reopen"}


def _calls_require_hub(node: ast.AST) -> bool:
    return any(isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == "require_hub"
               for c in ast.walk(node))


SIMPLE = (ast.Expr, ast.Assign, ast.AnnAssign, ast.Return)
SHORT_CIRCUIT = (ast.IfExp, ast.BoolOp)
# 呼ばれないことがある入れ子（関数・lambda・内包表記）。この中の require_hub は無条件に数えない
DEFERRED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp,
            ast.GeneratorExp)
# hub.py の状態を書く関数。require_hub より前で呼ぶと、hub でないセッションの書き込みが残る
WRITERS = {"write_json", "append_jsonl", "journal_append", "write_state", "save_resolve"}


def _name(call: ast.Call) -> str | None:
    f = call.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None


def _is_require_hub(node: ast.AST) -> bool:
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "require_hub"


def _guarded_directly(stmt: ast.stmt) -> bool:
    """文の中の require_hub が、分岐（IfExp・and / or）や呼ばれないことがある入れ子の外にあるか.

    require_hub の引数の中の分岐（`require_hub(p, a.x or y)`）は、呼び出し自体を条件つきにしないので数えない
    """
    def visit(node: ast.AST, conditional: bool) -> bool:
        if _is_require_hub(node):
            return not conditional
        cond = conditional or isinstance(node, SHORT_CIRCUIT + DEFERRED)
        return any(visit(c, cond) for c in ast.iter_child_nodes(node))
    return visit(stmt, False)


def _leaves_early(stmt: ast.stmt) -> bool:
    """require_hub より前に置いたこの文が、require_hub を通らずに抜ける・状態を書くことがあるか."""
    for n in ast.walk(stmt):
        if isinstance(n, ast.Return):
            return True
        if isinstance(n, ast.Call) and _name(n) in WRITERS | {"exit"}:
            return True
        if isinstance(n, ast.Raise) and isinstance(n.exc, (ast.Name, ast.Call)) \
                and "SystemExit" in ast.unparse(n.exc):
            return True
    return False


def _unconditional_in(body: list[ast.stmt]) -> bool:
    """body を上から実行して、require_hub を必ず通ると構文で示せるか.

    無条件とみなすのは、require_hub が分岐の外にある Expr・Assign・AnnAssign・Return の文と、with の本体・
    except の無い try の本体の中の同じ形の文だけ。それより前の文が return・sys.exit・状態の書き込みを含めば、
    require_hub の前に抜けるか書くことがあるので無条件とみなさない
    """
    for stmt in body:
        if _calls_require_hub(stmt):
            if isinstance(stmt, SIMPLE):
                return _guarded_directly(stmt)
            if isinstance(stmt, ast.With):
                return _unconditional_in(stmt.body)
            if isinstance(stmt, ast.Try) and not stmt.handlers:
                return _unconditional_in(stmt.body)
            return False
        if _leaves_early(stmt):
            return False
    return False


def guard_of(fn: ast.FunctionDef) -> str:
    """require_hub を必ず通ると構文で示せれば require_hub、示せなければ require_hub_when、呼ばなければ none."""
    if not _calls_require_hub(fn):
        return "none"
    return "require_hub" if _unconditional_in(fn.body) else "require_hub_when"


def guard_flags(fn: ast.FunctionDef) -> set[str]:
    """条件つきの require_hub を囲む分岐の条件に出る `args.<名前>` の集合."""
    flags: set[str] = set()

    def args_attrs(node: ast.AST) -> set[str]:
        return {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)
                and isinstance(n.value, ast.Name) and n.value.id == "args"}

    for node in ast.walk(fn):
        if isinstance(node, (ast.If, ast.IfExp)) and _calls_require_hub(node):
            flags |= args_attrs(node.test)
        elif isinstance(node, ast.BoolOp) and _calls_require_hub(node):
            flags |= set().union(*(args_attrs(v) for v in node.values if not _calls_require_hub(v)))
    return flags


def _when_flags(when: str) -> set[str]:
    return {w[2:].replace("-", "_") for w in when.split() if w.startswith("--")}


def _parse_hub():
    tree = ast.parse(HUB.read_text(encoding="utf-8"))
    return tree, {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}


def hub_commands() -> dict[str, str]:
    """サブコマンドの名前 → require_hub の呼び方."""
    _, funcs = _parse_hub()
    out = {}
    for node in ast.walk(funcs["build_parser"]):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "add"
                and len(node.args) >= 2 and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[1], ast.Name)):
            out[node.args[0].value] = guard_of(funcs[node.args[1].id])
    return out


def unparsed_registrations() -> list[str]:
    """build_parser の中で、hub_commands が読めない形のサブコマンドの登録.

    `add("<名前>", <関数名>, ...)` の形でない add の呼び出しと、ヘルパーの add の外で直に呼んだ add_parser
    """
    _, funcs = _parse_hub()
    bp = funcs["build_parser"]
    helper = next((n for n in bp.body if isinstance(n, ast.FunctionDef) and n.name == "add"), None)
    inside_helper = {id(n) for n in ast.walk(helper)} if helper else set()
    bad = []
    for node in ast.walk(bp):
        if not isinstance(node, ast.Call) or id(node) in inside_helper:
            continue
        if isinstance(node.func, ast.Name) and node.func.id == "add":
            if not (len(node.args) >= 2 and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[1], ast.Name)):
                bad.append(ast.unparse(node)[:80])
        elif _name(node) == "add_parser":
            bad.append(ast.unparse(node)[:80])
    return bad


class GuardOfTest(unittest.TestCase):
    """構文木の判定そのものが、無条件・条件つき・呼ばないを見分けること（期待値を作る側の検査）."""

    def _guard(self, src: str) -> str:
        return guard_of(ast.parse(src).body[0])

    def test_unconditional(self):
        self.assertEqual(self._guard("def f(a):\n    x = 1\n    require_hub(p, a)\n"), "require_hub")
        self.assertEqual(self._guard("def f(a):\n    hub = require_hub(p, a)\n"), "require_hub")

    def test_conditional(self):
        self.assertEqual(self._guard("def f(a):\n    if a.add:\n        require_hub(p, a)\n"), "require_hub_when")
        self.assertEqual(self._guard("def f(a):\n    hub = require_hub(p, a) if a.mark else {}\n"),
                         "require_hub_when")

    def test_other_unconditional_forms(self):
        self.assertEqual(self._guard("def f(a):\n    hub: dict = require_hub(p, a)\n"), "require_hub")
        self.assertEqual(self._guard("def f(a):\n    return require_hub(p, a)\n"), "require_hub")
        self.assertEqual(self._guard("def f(a):\n    with lock():\n        require_hub(p, a)\n"), "require_hub")

    def test_bypass_paths(self):
        # require_hub より前に return する分岐があれば、hub でなくても通り抜けられる
        self.assertEqual(self._guard("def f(a):\n    if a.list:\n        return 0\n    require_hub(p, a)\n"),
                         "require_hub_when")
        self.assertEqual(self._guard("def f(a):\n    hub = a.mark and require_hub(p, a)\n"), "require_hub_when")
        self.assertEqual(self._guard("def f(a):\n    if a.list:\n        sys.exit(0)\n    require_hub(p, a)\n"),
                         "require_hub_when")
        # 例外を握りつぶせば、hub でなくても except の後へ進める
        self.assertEqual(self._guard("def f(a):\n    try:\n        require_hub(p, a)\n"
                                     "    except HubError:\n        pass\n"), "require_hub_when")
        self.assertEqual(self._guard("def f(a):\n    g = lambda: require_hub(p, a)\n"), "require_hub_when")

    def test_write_before_guard(self):
        # require_hub より前に状態を書くと、hub でないセッションの書き込みが残る
        self.assertEqual(self._guard("def f(a):\n    append_jsonl(p, row)\n    require_hub(p, a)\n"),
                         "require_hub_when")

    def test_branch_inside_arguments(self):
        # 引数の中の or は、呼び出し自体を条件つきにしない
        self.assertEqual(self._guard("def f(a):\n    require_hub(p, a.sid or env)\n"), "require_hub")
        self.assertEqual(self._guard("def f(a):\n    try:\n        require_hub(p, a)\n"
                                     "    finally:\n        done()\n"), "require_hub")

    def test_guard_flags(self):
        fn = ast.parse("def f(args):\n    if args.add or args.done:\n        require_hub(p, args)\n").body[0]
        self.assertEqual(guard_flags(fn), {"add", "done"})
        fn = ast.parse("def f(args):\n    hub = require_hub(p, args) if args.mark else {}\n").body[0]
        self.assertEqual(guard_flags(fn), {"mark"})

    def test_none(self):
        self.assertEqual(self._guard("def f(a):\n    read(p)\n"), "none")


class RolesTableTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.roles = json.loads(ROLES.read_text(encoding="utf-8"))
        cls.table = cls.roles["commands"]
        cls.actual = hub_commands()

    def test_parser_found(self):
        # 構文木の読み方が hub.py の形とずれて 0 件になると、下の検査が空のまま通る
        self.assertGreater(len(self.actual), 20)
        # 読めない形で登録したサブコマンドは、表にも actual にも出ないまま検査の外に出る
        self.assertEqual(unparsed_registrations(), [])

    def test_every_subcommand_is_in_table(self):
        self.assertEqual(sorted(set(self.actual) - set(self.table)), [], "表に無いサブコマンド")
        self.assertEqual(sorted(set(self.table) - set(self.actual)), [], "hub.py に無いサブコマンド")

    def test_fields(self):
        for name, row in self.table.items():
            with self.subTest(name=name):
                self.assertIn(row.get("by"), BY)
                self.assertIn(row.get("guard"), GUARDS)
                if row["guard"] == "require_hub_when":
                    self.assertTrue(row.get("when"), "条件つきの guard には when が要る")

    def test_when_matches_hub_py(self):
        _, funcs = _parse_hub()
        for node in ast.walk(funcs["build_parser"]):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "add"
                    and len(node.args) >= 2 and isinstance(node.args[0], ast.Constant)):
                name = node.args[0].value
                if self.table.get(name, {}).get("guard") == "require_hub_when":
                    with self.subTest(name=name):
                        self.assertEqual(_when_flags(self.table[name]["when"]),
                                         guard_flags(funcs[node.args[1].id]))

    def test_guard_matches_hub_py(self):
        for name, guard in self.actual.items():
            with self.subTest(name=name):
                self.assertEqual(self.table[name]["guard"], guard)

    def test_hub_only_commands_match_require_hub(self):
        """表で hub だけが使うとしたサブコマンド（init / takeover / reopen を除く）と、require_hub を必ず通るサブコマンドが一致する."""
        guarded = {n for n, g in self.actual.items() if g == "require_hub"}
        hub_only = {n for n, row in self.table.items() if row["by"] == "hub"}
        # hub を作る・付け替える・closed から戻す側は、今のセッションがまだ hub として登録されていないことが
        # あるので require_hub を通せない。名前で固定し、表を guard none に書き換えるだけでは守りを外せなくする
        exempt = {n for n in hub_only if self.table[n]["guard"] == "none"}
        self.assertEqual(exempt, EXEMPT)
        for name in exempt:
            with self.subTest(name=name):
                self.assertTrue(self.table[name].get("why"), "require_hub を呼ばない hub のサブコマンドには why が要る")
        self.assertEqual(sorted(hub_only - exempt), sorted(guarded))

    def test_conditional_guard_is_not_hub_only(self):
        for name, row in self.table.items():
            if row["guard"] == "require_hub_when":
                with self.subTest(name=name):
                    self.assertEqual(row["by"], "any")

    def test_roles_have_writes(self):
        for role in ("hub", "sub"):
            with self.subTest(role=role):
                writes = self.roles["roles"][role]["writes"]
                self.assertTrue(writes)
                for w in writes:
                    self.assertTrue(w.get("path") and w.get("why"))

    def test_skill_points_to_table(self):
        self.assertIn("references/roles.json", SKILL.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

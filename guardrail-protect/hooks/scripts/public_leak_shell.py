#!/usr/bin/env python3
"""公開先ガード（`detect-public-leak.py`）用の bash 部分集合パーサ.

**なぜ shlex では足りないか**: 公開される本文は `--body "$(cat <<'EOF' … EOF)"` の形で
渡されることが最も多い。shlex はコマンド置換も heredoc も知らないので、本文の中の `)` や
改行でトークン化が崩れる。ここでは次を解釈する:

- 引用符（'…' / "…" / $'…'）とバックスラッシュ、行継続
- `$(…)` / `` `…` `` / `<(…)`（再帰的に解析して、中身をコマンドとして返す）
- heredoc（`<<` / `<<-`、引用付き区切りは展開なし）と here-string（`<<<`）
- リダイレクト（`>` / `>>` / `>|` / `&>` / `<` / fd 付き）
- `;` `&&` `||` `|` `&` 改行 と `( )` `{ }` による区切り（制御構造は平坦化する）

**解決できないものは解決できないと返す**（`Word.static()` が None）。推測で埋めない —
呼び出し側はそれを「本文を静的に決められない」として fail-closed に扱う。
"""

from __future__ import annotations

import itertools
import re

#: `$VAR` / `${…}` / `$(…)` / バッククォートのいずれか（引用なし heredoc の展開検出用）
EXPANSION_RE = re.compile(r"(?<!\\)(\$[A-Za-z_{(0-9@*#?$!-]|`)")

ASSIGN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")
REDIR_RE = re.compile(r"(\d+|&)?(>>|>\||>&|&>|>|<<<|<<-|<<|<>|<&|<)")

#: 直後がコマンドの先頭になる予約語（後ろの `NAME=値` は引数でなく代入）
COMMAND_PREFIXES = {"!", "{", "if", "then", "elif", "else", "while", "until", "do", "time"}
#: 中のコマンドの実行回数が決まらない（または別のシェルで動く）構文の、開きと閉じ。
#: `{` は関数の本体のことがあるので、ただのグループも同じに扱う
BLOCK_CLOSE = {"if": "fi", "while": "done", "until": "done", "for": "done", "select": "done", "case": "esac", "{": "}"}
LOOP_OPEN = {"while", "until", "for", "select"}
#: `function NAME` / `function NAME()`。後ろの `{` か `(` から本体が始まる
FUNCTION_RE = re.compile(r"function[ \t]+[^\s(){};&|<>]+(?:[ \t]*\([ \t]*\))?")

ANSI_C = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", "'": "'", '"': '"',
          "a": "\a", "b": "\b", "f": "\f", "v": "\v", "e": "\x1b", "E": "\x1b", "0": "\0"}


class Part:
    """語の構成要素. kind: lit / param / cmdsub / procsub / arith."""

    __slots__ = ("kind", "text", "script", "name", "quoted")

    def __init__(self, kind, text="", script=None, name=None, quoted=False):  # mutation-ok: 既定値に頼るのは procsub と引用なしの `…` だけで、Part.quoted を読むのは lit 同士を結合する add_lit だけ
        self.kind = kind
        self.text = text          # lit: 値 / param: 元の表記
        self.script = script      # cmdsub / procsub: 中身の Script
        self.name = name          # param: 単純な変数名（`$X` / `${X}`）なら名前、それ以外は None
        self.quoted = quoted


class Word:
    def __init__(self):
        self.parts: list[Part] = []
        self.raw = ""
        self.quoted = False       # 引用符・エスケープを含んだか
        self.glob = False         # 引用なしの * ? [ を含むか
        self.tilde = False        # 引用なしの ~ で始まるか
        # `NAME+=値` の代入か
        self.append = False       # mutation-ok: 読むのは代入の語だけで、代入の語は parse_word が必ず入れ直す
        self.array = False        # `NAME=(…)` の代入か
        self.elements = None      # `NAME=(…)` の要素（Word の列）。読めないか、読んでいなければ None
        self.line_start = False   # 配列の要素のうち、行の先頭にあるものか
        self.no_repo = False      # 中身を追うのをやめた配列のうち、`--repo` が入らないと分かっているものか
        self.fixed = False        # 配列に入れた時点の値で固めた要素か（後の代入で読み直さない）

    def add_lit(self, text, quoted=False):
        if self.parts and self.parts[-1].kind == "lit" and self.parts[-1].quoted == quoted:
            self.parts[-1].text += text
        else:
            self.parts.append(Part("lit", text, quoted=quoted))

    def static(self, env=None):
        """展開後の値。展開できない部分があれば None.

        `env` を渡すと `$NAME` / `${NAME}` をその値で解決する（同じコマンド内の代入を追う用）。
        """
        out = []
        for p in self.parts:
            if p.kind == "lit":
                out.append(p.text)
            elif p.kind == "param" and env is not None and p.name is not None and p.name in env \
                    and env[p.name] is not None:
                out.append(env[p.name])
            else:
                return None
        return "".join(out)

    def literal_text(self):
        """展開部分を除いた字面（検査用の近似。展開部分は元の表記のまま残す）."""
        out = []
        for p in self.parts:
            out.append(p.text if p.kind in ("lit", "param", "arith") else "")
        return "".join(out)

    def substitutions(self):
        return [p for p in self.parts if p.kind in ("cmdsub", "procsub")]

    def __repr__(self):
        return "Word(%r)" % self.raw


class Heredoc:
    def __init__(self, delim, strip_tabs, quoted):
        self.delim = delim
        self.strip_tabs = strip_tabs
        self.quoted = quoted
        self.body = None           # 読み終えるまで None

    @property
    def dynamic(self):
        """引用なし区切りで本文に展開があるか（展開後の値は静的に決まらない）."""
        return (not self.quoted) and self.body is not None and bool(EXPANSION_RE.search(self.body))


class Redir:
    def __init__(self, fd, op, target=None, heredoc=None):
        self.fd = fd
        self.op = op
        self.target = target       # Word（heredoc では区切り語）
        self.heredoc = heredoc


class Command:
    def __init__(self):
        self.assigns: list[tuple[str, Word]] = []
        self.words: list[Word] = []
        self.redirs: list[Redir] = []
        self.piped = False         # 直前のコマンドの stdout がこのコマンドの stdin に繋がる
        self.prev = None           # パイプ元の Command
        # 囲むブロック（if の枝・ループ・関数・サブシェル・`&&` の後ろ）の識別子を外側から並べたもの。
        # 先に書かれた A の scope が B の scope の前方一致なら、B が動くときは A も動いている
        self.scope: tuple[int, ...] = ()
        self.function = None       # このコマンドから関数の本体が始まるなら、(関数の名前, 外側の scope の長さ)
        self.body = None           # 関数の本体の中の scope の共通部分
        self.body_subshell = False # 関数の本体の先頭のコマンドで、本体が `( … )` か
        self.defines = False       # `NAME()` の NAME か（コマンドの列には入るが、呼び出しではない）
        self.subshells = ()        # 囲んでいる `( … )` の、中の scope の共通部分を外側から並べたもの
        self.groups = ()           # 囲むブロックのうち、外が動けばこのコマンドも動くもの → (Block, 外の scope の長さ)。内側から
        self.lists = ()            # 囲むブロックごとの、このコマンドが入っている AndOrList。外側から
        self.loop = None           # このコマンドがループを開くなら、ループの中の scope の共通部分

    def empty(self):
        return not (self.assigns or self.words or self.redirs)

    def sure_scope(self):
        """このコマンドが必ず動く範囲. `{ a; b; }` の a と b や `if a; b; then` の a と b は、そのブロックの外まで広がる."""
        size = len(self.scope)
        for block, outside in self.groups:
            if block.own_shell:            # `{ …; } | cat`: 中で変わったものは外に残らない
                break
            size = outside
        return self.scope[:size]

    def keywords(self):
        """先頭に並ぶ予約語（`do for` など。`for` と `select` と `case` の後ろは語なのでそこで切る）."""
        out = []
        for w in self.words:
            if w.quoted or w.raw not in COMMAND_PREFIXES.union(BLOCK_CLOSE, BLOCK_CLOSE.values()):
                break
            out.append(w.raw)
            if w.raw in ("for", "select", "case"):
                break
        return out

    def simple_words(self):
        return self.words[len(self.keywords()):]


class ParseError(Exception):
    pass


#: `eval` や `sh -c` の中身は別の Parser が読むので、識別子は通しで振る
_IDS = itertools.count(1)


def in_and_or_list(scope):
    """`scope` の一番内側が `&&` / `||` の後ろか（その識別子は負の数）."""
    return scope[-1] < 0      # mutation-ok: 識別子は 1 から振り、0 は無い


class AndOrList:
    """`a && b || c` の列."""

    def __init__(self):
        self.own_shell = False     # 最後に `&` が付き、全体が別のシェルで動くか（終わるまで決まらない）


class Block:
    """開いているブロック. `kind` は開いた語か `(`、一番外側は空."""

    def __init__(self, kind=""):
        self.kind = kind
        self.ids = (next(_IDS),) if kind else ()
        self.arm = ()              # 今いる腕（then / do / else / case）の識別子
        self.chain = ()            # `&&` / `||` の後ろにいる間の識別子
        self.list = AndOrList()    # 今いる `&&` / `||` の列
        # 直前の演算子が `||`
        self.after_or = False      # mutation-ok: 最初の extend_chain では chain が空なので、どちらでも結果は同じ
        self.own_shell = False     # パイプか `&` が付き、別のシェルで動くか（閉じるまで決まらない）
        self.pattern = kind == "case"   # case の、腕のパターンを読むところ

    def next_arm(self):
        self.arm = (next(_IDS),)
        self.end_chain()

    def end_chain(self):
        self.chain, self.after_or, self.list = (), False, AndOrList()

    def extend_chain(self, op):
        # `a && b && c` の c が動くなら b も動いている。`a || b && c` の c は b が動かなくても動く
        keep = self.chain if op == "&&" and not self.after_or else ()
        self.chain, self.after_or = keep + (-next(_IDS),), op == "||"


class Parser:
    def __init__(self, src: str, arrays: bool = False):
        self.arrays = arrays
        self.s = src
        self.n = len(src)
        self.i = 0
        self.pending: list[Heredoc] = []

    # ---- 入口 ---------------------------------------------------------------
    def parse(self):
        cmds = self.parse_script(None)
        if self.pending:
            # 改行が来ないまま終わった heredoc は本文が空（bash も同じく EOF まで）
            for hd in self.pending:
                hd.body = hd.body or ""
            self.pending = []
        return cmds

    def parse_script(self, stop):
        """`stop` は None（末尾まで）/ ')'（`$(`・`<(` の中）/ '`'（バッククォートの中）."""
        cmds: list[Command] = []
        cur = Command()
        pipe_next = False
        waiting = False            # `&&` / `||` / `|` の直後（改行してもコマンドの列が続く）
        blocks = [Block()]

        def close(kinds, own_shell):
            """`kinds` のブロックまで閉じる. `own_shell`: 閉じた後ろに `|` か `&` が続く. サブシェルの外のブロックは閉じない."""
            for k in range(len(blocks) - 1, 0, -1):
                if blocks[k].kind in kinds:
                    blocks[k].own_shell |= own_shell
                    del blocks[k:]
                    return
                if blocks[k].kind == "(":
                    return

        def finish(own_shell=False):
            """読んだ語を 1 つのコマンドとして閉じる. `own_shell`: 後ろに `|` か `&` が続き、別のシェルで動く."""
            nonlocal cur, pipe_next
            function = cur.function if cur.empty() else None      # `f()` と `{` の間の改行
            if not cur.empty():
                depth = len(blocks)
                for k in cur.keywords():
                    if k in BLOCK_CLOSE:
                        blocks.append(Block(k))
                        blocks[-1].own_shell = pipe_next
                        if k in LOOP_OPEN and cur.loop is None:
                            cur.loop = scope()
                    elif k in ("then", "do", "else", "elif"):
                        blocks[-1].next_arm()
                    elif k in BLOCK_CLOSE.values():
                        close({o for o, c in BLOCK_CLOSE.items() if c == k}, own_shell)
                if empty_case():
                    close({"case"}, own_shell)
                if cur.function and len(scope()) > cur.function[1]:
                    cur.body = scope()[:cur.function[1] + 1]
                    cur.body_subshell = cur.body in subshells()
                # `a | { b; }` の b は、`{` の中にいるだけで外と分かれている
                alone = own_shell or pipe_next and len(blocks) <= depth
                cur.scope = scope() + ((next(_IDS),) if alone else ())
                cur.lists = tuple(b.list for b in blocks)
                cur.subshells = subshells()
                if not alone:
                    cur.groups = groups()
                if pipe_next and cmds:
                    cur.piped = True
                    cur.prev = cmds[-1]
                cmds.append(cur)
            cur = Command()
            cur.function = function
            pipe_next = False

        def scope():
            return sum((b.ids + b.arm + b.chain for b in blocks), ())

        def subshells():
            return tuple(sum((b.ids + b.arm + b.chain for b in blocks[:k]), ()) + b.ids
                         for k, b in enumerate(blocks) if b.kind == "(")

        def groups():
            out, size = [], len(scope())
            for b in reversed(blocks[1:]):
                if b.kind not in ("{", "if", "while", "until") or b.arm or b.chain:
                    break
                size -= len(b.ids)
                out.append((b, size))
            return tuple(out)

        def in_pattern():
            """case の腕のパターンを読んでいるか（`esac` からは腕でなく case の閉じ）."""
            if cur.keywords()[-1:] == ["case"]:
                return not empty_case()
            return blocks[-1].pattern and [w.raw for w in cur.words[:1]] != ["esac"]

        def empty_case():
            """`case X in esac` か."""
            return cur.keywords()[-1:] == ["case"] and [w.raw for w in cur.simple_words()[1:3]] == ["in", "esac"]

        def end_pattern_word():
            """パターンの語を、予約語として数えずに閉じる."""
            nonlocal cur
            if cur.keywords()[-1:] == ["case"]:
                finish()
            elif not cur.empty():
                cur.scope = scope()
                cmds.append(cur)
                cur = Command()

        s = self.s
        testing = False            # `[[` から `]]` までの間にいるか
        while self.i < self.n:
            c = s[self.i]
            if testing and (c in "()" or c == "|" and "||" not in (s[self.i:self.i + 2], s[self.i - 1:self.i + 1])):
                self.i += 1                # `[[ $x =~ ^(a|b)[(] ]]` の括弧と `|` は、コマンドを区切らない
                continue
            if stop == ")" and c == ")" and not in_pattern() and all(b.kind != "(" for b in blocks):
                self.i += 1
                finish()
                return cmds
            if stop == "`" and c == "`":
                self.i += 1
                finish()
                return cmds
            if c in " \t":
                self.i += 1
                continue
            if c == "\\" and self.i + 1 < self.n and s[self.i + 1] == "\n":
                self.i += 2
                continue
            if c == "\n":
                self.i += 1
                self.read_heredocs(stop)
                if not waiting:
                    finish()
                    blocks[-1].end_chain()
                continue
            if c == "#" and not (testing and s[self.i - 1] not in " \t\n"):      # `[[ $x =~ (#[0-9]+) ]]`
                while self.i < self.n and s[self.i] != "\n":
                    self.i += 1
                continue
            waiting = False
            m = REDIR_RE.match(s, self.i)
            if m is not None:
                fd, op = m.group(1), m.group(2)
                if op in ("<", ">") and fd is None and m.end() < self.n and s[m.end()] == "(":
                    m = None       # `<(` / `>(` はプロセス置換（語として読む）
                elif fd == "&" and op not in (">", ">>"):
                    m = None
            if m is not None:
                self.parse_redirect(m, cur, stop)
                continue
            if c in ";&|":
                two = s[self.i:self.i + 2]
                op = two if two in ("&&", "||", ";;", ";&", "|&") else c
                self.i += len(op)
                if op == "|" and in_pattern():
                    end_pattern_word()
                    continue
                finish(own_shell=op in ("|", "|&", "&"))
                if op in ("|", "|&"):
                    pipe_next = waiting = True
                elif op in ("&&", "||"):
                    blocks[-1].extend_chain(op)
                    waiting = True
                else:
                    blocks[-1].list.own_shell = op == "&"
                    blocks[-1].end_chain()
                    if op in (";;", ";&") and blocks[-1].kind == "case":
                        blocks[-1].pattern = True
                continue
            if c in "()":
                # サブシェル・グループ・関数定義。中身は平坦化して順に並べる
                self.i += 1
                if in_pattern():
                    if c == "(" and s[self.i - 2:self.i - 1] in tuple("@?*+!"):
                        cur.words += self.parse_glob(stop)
                        continue
                    end_pattern_word()
                    if c == ")":
                        blocks[-1].pattern = False
                        blocks[-1].next_arm()
                    continue
                defined = re.compile(r"[ \t]*\)").match(s, self.i) if c == "(" else None
                name = cur.words[-1].raw if defined and len(cur.simple_words()) == 1 else None
                finish()
                if name:
                    cmds[-1].defines = True
                    self.i = defined.end()
                    cur.function = name, len(scope())
                elif c == "(":
                    blocks.append(Block("("))
                elif any(b.kind == "(" for b in blocks):
                    while blocks.pop().kind != "(":
                        pass
                continue
            at_start = all(not x.quoted and x.raw in COMMAND_PREFIXES for x in cur.words)
            m = FUNCTION_RE.match(s, self.i) if at_start else None
            if m:
                self.i = m.end()
                cur.function = m.group(0).split()[1].split("(")[0], len(scope())
                continue
            w = self.parse_word(stop, at_command_start=at_start)
            if w is None:
                continue
            bare = w.raw.replace("\\\n", "")
            testing = bare == "[[" and at_start or testing and bare != "]]"
            # `declare NAME=(…)` は代入の語にならない
            if ASSIGN_RE.fullmatch(w.raw) and self.i < self.n and s[self.i] == "(":
                w.array = True
            if w.array and self.arrays:
                w.elements = self.parse_elements(stop)
            if at_start and getattr(w, "assign_name", None):
                cur.assigns.append((w.assign_name, w))
            else:
                cur.words.append(w)
        if stop is not None or testing:
            raise ParseError("unterminated %s" % (stop or "[["))
        finish()
        return cmds

    def parse_glob(self, stop):
        """`@(a|b)` のような拡張グロブの `(` の直後から、閉じる `)` までの語を読む."""
        out, depth = [], 1
        while depth:
            if self.i >= self.n:
                raise ParseError("unterminated glob")
            c = self.s[self.i]
            if c in "()":
                depth += 1 if c == "(" else -1
            if c in "()|;&<> \t\n":
                self.i += 1
            else:
                out.append(self.parse_word(stop, allow_assign=False))
        return [w for w in out if w]

    # ---- 配列 ----------------------------------------------------------------
    def parse_elements(self, stop):
        """`NAME=` の直後の `(…)` の要素を読む. 要素を並べただけの形でなければ、読まずに None を返す."""
        start, pending = self.i, list(self.pending)
        self.i += 1
        out = []
        line_start = False
        while self.i < self.n:
            c = self.s[self.i]
            if c == ")":
                self.i += 1
                return out
            if c in " \t\n":
                self.i += 1
                if c == "\n":
                    line_start = True
                    self.read_heredocs(stop)      # 同じ行で開いた heredoc の本文が、要素の間に挟まる
            elif c == "#":
                while self.i < self.n and self.s[self.i] != "\n":
                    self.i += 1
            elif self.s.startswith("\\\n", self.i):
                self.i += 2
            elif c in ";&|([" or c == stop or (c in "<>" and self.s[self.i + 1:self.i + 2] != "("):
                break              # 添え字つきの要素（連想配列）や、zsh のグロブの修飾子
            else:
                out.append(self.parse_word(stop, allow_assign=False))
                out[-1].line_start, line_start = line_start, False
        self.i, self.pending = start, pending
        return None

    # ---- heredoc -------------------------------------------------------------
    def read_heredocs(self, stop):
        s = self.s
        while self.pending:
            hd = self.pending.pop(0)
            lines = []
            while True:
                if self.i >= self.n:
                    break
                j = s.find("\n", self.i)
                line = s[self.i:] if j < 0 else s[self.i:j]
                cmp = line.lstrip("\t") if hd.strip_tabs else line
                if cmp == hd.delim:
                    self.i = self.n if j < 0 else j + 1
                    break
                if stop == ")" and cmp.startswith(hd.delim) and cmp[len(hd.delim):].lstrip().startswith(")"):
                    # `EOF)` の形（区切り語の直後で置換が閉じる）
                    self.i += (len(line) - len(cmp)) + len(hd.delim)
                    break
                lines.append(cmp)
                self.i = self.n if j < 0 else j + 1
            hd.body = "".join(line + "\n" for line in lines)

    # ---- リダイレクト --------------------------------------------------------
    def parse_redirect(self, m, cur, stop):
        fd, op = m.group(1), m.group(2)
        self.i = m.end()
        if op == "&>" or (fd == "&" and op in (">", ">>")):
            fd, op = "&", ">>" if op == ">>" else ">"
        while self.i < self.n and self.s[self.i] in " \t":
            self.i += 1
        target = self.parse_word(stop, at_command_start=False, allow_assign=False)
        if target is None:
            raise ParseError("redirect without target")
        if op in ("<<", "<<-"):
            delim = "".join(p.text if p.kind == "lit" else p.text for p in target.parts)
            hd = Heredoc(delim, op == "<<-", target.quoted)
            self.pending.append(hd)
            cur.redirs.append(Redir(fd, op, target, hd))
        else:
            cur.redirs.append(Redir(fd, op, target))

    # ---- 語 ------------------------------------------------------------------
    def parse_word(self, stop, at_command_start=False, allow_assign=True):
        s = self.s
        w = Word()
        start = self.i
        if allow_assign and at_command_start:
            m = ASSIGN_RE.match(s, self.i)
            if m:
                w.assign_name = m.group(0).rstrip("=").rstrip("+")
                w.append = m.group(0).endswith("+=")
                self.i = m.end()
                w.array = self.i < self.n and s[self.i] == "("
        # プロセス置換 `<(…)` / `>(…)`
        if self.i + 1 < self.n and s[self.i] in "<>" and s[self.i + 1] == "(":
            self.i += 2
            sub = self.parse_script(")")
            w.parts.append(Part("procsub", "", script=sub))
            w.raw = s[start:self.i]
            return w
        if self.i < self.n and s[self.i] == "~":
            w.tilde = True
        while self.i < self.n:
            c = s[self.i]
            if c in " \t\n;&|()<>":
                break
            if stop == "`" and c == "`":
                break
            if c == "\\":
                if self.i + 1 < self.n:
                    if s[self.i + 1] == "\n":
                        self.i += 2
                        continue
                    w.add_lit(s[self.i + 1], quoted=True)
                    w.quoted = True
                    self.i += 2
                else:
                    self.i += 1
                continue
            if c == "'":
                j = s.find("'", self.i + 1)
                if j < 0:
                    raise ParseError("unterminated single quote")
                w.add_lit(s[self.i + 1:j], quoted=True)
                w.quoted = True
                self.i = j + 1
                continue
            if c == "$" and self.i + 1 < self.n and s[self.i + 1] == "'":
                self.i += 2
                buf = []
                while self.i < self.n and s[self.i] != "'":
                    if s[self.i] == "\\" and self.i + 1 < self.n:
                        m = re.compile(r"x([0-9A-Fa-f]{1,2})|([0-7]{1,3})").match(s, self.i + 1)
                        if m:
                            buf.append(chr(int(m.group(1), 16) if m.group(1) else int(m.group(2), 8)))
                            self.i = m.end()
                            continue
                        buf.append(ANSI_C.get(s[self.i + 1], s[self.i + 1]))
                        self.i += 2
                        continue
                    buf.append(s[self.i])
                    self.i += 1
                if self.i >= self.n:
                    raise ParseError("unterminated $'")
                self.i += 1
                w.add_lit("".join(buf), quoted=True)
                w.quoted = True
                continue
            if c == "$" and self.i + 1 < self.n and s[self.i + 1] == '"':
                self.i += 1
                continue       # $"…"（ロケール文字列）は "…" と同じに扱う
            if c == '"':
                self.parse_dquote(w)
                continue
            if c == "$":
                self.parse_dollar(w, quoted=False)
                continue
            if c == "`":
                self.i += 1
                sub = self.parse_script("`")
                w.parts.append(Part("cmdsub", "", script=sub))
                continue
            if c in "*?[":
                w.glob = True
            w.add_lit(c)
            self.i += 1
        w.raw = s[start:self.i]
        if not w.parts and not getattr(w, "assign_name", None) and self.i == start:
            # 進めない文字（呼び出し側の分岐漏れ）。無限ループを避ける
            self.i += 1
            return None
        return w

    def parse_dquote(self, w):
        s = self.s
        self.i += 1
        w.quoted = True
        while self.i < self.n:
            c = s[self.i]
            if c == '"':
                self.i += 1
                return
            if c == "\\" and self.i + 1 < self.n:
                nxt = s[self.i + 1]
                if nxt == "\n":
                    self.i += 2
                    continue
                if nxt in '$`"\\':
                    w.add_lit(nxt, quoted=True)
                    self.i += 2
                    continue
                w.add_lit("\\", quoted=True)
                self.i += 1
                continue
            if c == "$":
                self.parse_dollar(w, quoted=True)
                continue
            if c == "`":
                self.i += 1
                sub = self.parse_script("`")
                w.parts.append(Part("cmdsub", "", script=sub, quoted=True))
                continue
            w.add_lit(c, quoted=True)
            self.i += 1
        raise ParseError("unterminated double quote")

    def parse_dollar(self, w, quoted):
        s = self.s
        start = self.i
        nxt = s[self.i + 1] if self.i + 1 < self.n else ""
        if s.startswith("$((", self.i):
            depth = 0
            j = self.i + 1
            while j < self.n:
                if s[j] == "(":
                    depth += 1
                elif s[j] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            self.i = min(j + 1, self.n)
            w.parts.append(Part("arith", s[start:self.i], quoted=quoted))
            return
        if nxt == "(":
            self.i += 2
            sub = self.parse_script(")")
            w.parts.append(Part("cmdsub", "", script=sub, quoted=quoted))
            return
        if nxt == "{":
            depth = 0
            j = self.i + 1
            while j < self.n:
                if s[j] == "{":
                    depth += 1
                elif s[j] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                elif s[j] == "\\":
                    j += 1
                j += 1
            if j >= self.n:
                raise ParseError("unterminated ${")
            self.i = j + 1
            inner = s[start + 2:j]
            name = inner if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", inner) else None
            w.parts.append(Part("param", s[start:self.i], name=name, quoted=quoted))
            return
        m = re.compile(r"[A-Za-z_][A-Za-z0-9_]*").match(s, self.i + 1)
        if m:
            self.i = m.end()
            w.parts.append(Part("param", s[start:self.i], name=m.group(0), quoted=quoted))
            return
        if nxt and nxt in "0123456789@*#?$!-":
            self.i += 2
            w.parts.append(Part("param", s[start:self.i], quoted=quoted))
            return
        w.add_lit("$", quoted=quoted)
        self.i += 1


def parse(src: str, arrays: bool = False):
    """コマンド文字列を解析して Command の列を返す. 解析できなければ ParseError.

    `arrays`: `NAME=(…)` の要素を `Word.elements` に入れる。False なら、括弧の中を別のコマンドとして並べる
    """
    return Parser(src, arrays).parse()

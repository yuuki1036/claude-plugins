#!/usr/bin/env python3
r"""Bash tool のシェルが zsh のとき、bash のつもりで書くと黙って壊れる書き方を検出する（GitHub issue #254）.

stdin にコマンド文字列を、引数に transcript のパス（省略可。Claude Code の版を読むのに使う）を受け取り、
当たった罠を 1 行ずつ stdout に出す（無ければ何も出さない）。
常に exit 0 — 止めるかどうかは呼び出し側（zsh-trap-guard.sh）が決める。

検出するもの（どれもコマンド文字列だけで決まり、zsh で実測して壊れることを確かめた）:
- `$VAR:c` — 波括弧なしの展開の直後の `:` + 修飾子の文字を zsh は修飾子として読む
  （`"$sha:code-review/x"` は `:c` が食われて `<sha>ode-review/x` になる）。
  修飾子でない文字（`:b` `:8080`）と、引用の外に出た `:`（`"$sha":code`）は字面のまま残るので対象外
- `path` / `status` への代入 — `path` は PATH と連動する配列で、上書きや `local path` で以降の
  コマンドが command not found になる。`status` は読み取り専用で代入がエラーになる
- `echo` の引数のエスケープ — zsh の echo は `\n` `\t` `\c` などを解釈する（`-e` / `-E` を付けた回は対象外）
- 語頭の `=`（`[ a == b ]` の `==`、区切りの `=====`）— `=cmd` 展開で「= not found」になる。
  `[[ ]]` の中は条件式として読まれるので対象外。Claude Code 2.1.328 以降は Bash tool が
  `setopt NO_EQUALS` を付けて実行し（同版の CHANGELOG・m1 で実行行を確かめた）、字面のまま動くので、
  版が分かってその版以降なら検査しない。版が分からなければ検査する（GitHub issue #419）
- オプションの値の引用なしグロブ（`--include=*.sh` / `find -name *.py`）— zsh は一致しない
  グロブをエラーにする（bash は字面のまま渡す）。ファイルを指すグロブ（`ls *.md`）は一致する
  ことが多く判定できないので対象外
- `PIPESTATUS` の参照 — zsh では未設定で、空になる（`[[ ${PIPESTATUS[0]} -eq 0 ]]` は常に真）。zsh の配列は
  小文字の `pipestatus` で 1 始まり。算術式の `$` なしの参照と、区切りを引用しない heredoc の中（zsh が先に展開する）も
  見る。対象外は、両方に対応した形（1 つのコマンドの中で `pipestatus` も読む / どちらのシェルかを調べた分岐の中。
  範囲は `_ShellBranch`）、自分で `PIPESTATUS` に代入した後、シングルクォートや区切りを引用した heredoc で bash に渡す
  スクリプトの中（GitHub issue #819）
- パイプの直後の `$?`（`$status` も同じ） — 最後のコマンドの終了コードになり、前のコマンドの失敗が 0 に見える。bash でも同じだが、
  直し方（`pipestatus`）が zsh で違うのでここで知らせる。対象は末尾が `PASSTHROUGH` のパイプだけで、`grep` や
  `python3` で終わるパイプは、その終了コードを見たいことが多いので外す。`pipefail` を付けた後も対象外（同 #819）。
  パーサが `( )` を捨て、`|` の直後の改行でパイプを切るので、次は正しく判定できない: サブシェルの中で `pipefail` を
  付け外しした後の、外のパイプ / 行末の `|` で折り返したパイプ / `make | (tail)` / 関数の定義（`f() { … }` は本体を
  その場で実行したと読むので、定義の直後の `$?` に警告し、呼んだ後の `$?` は見逃す） / `(( a | cat ))`（算術式の `|` を
  パイプと読む） / 単独の `> f`（`$?` を 0 に戻すが、`( … ) > f` と見分けられない）

**解析できないコマンドは黙る**（ParseError）。推測で当てにいくと、止めてはいけないコマンドを止める。
"""

from __future__ import annotations

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import public_leak_shell as sh  # noqa: E402

#: zsh で `$VAR:<文字>ode/x` の形が字面のまま残らない文字（zsh 5.9 で a-z / A-Z / & を総当たりして実測）。
#: `s` は区切りが無いと bad substitution で落ちる。`f` `F` `g` `w` は後ろに続く形次第なので外した
MODIFIER_RE = re.compile(r":[acehlqrstuAPQ&]")
#: 代入すると壊れる zsh の特殊変数
SPECIAL_VARS = {"path": "PATH と連動する配列で、以降のコマンドが command not found になる",
                "status": "読み取り専用で、代入がエラーになる"}
DECLARERS = {"local", "typeset", "declare", "export", "readonly", "integer", "float"}
LOOP_WORDS = {"for", "select"}
#: `for` の前などに付き、パーサがコマンド名として読んでしまう予約語
RESERVED = {"then", "do", "else", "elif", "if", "while", "until", "!", "{", "time"}
#: zsh の echo が解釈するエスケープ（`\\` を含む）
ECHO_ESCAPE_RE = re.compile(r"\\[abcefnrtv0\\]")
#: Bash tool が `setopt NO_EQUALS` を付けるようになった Claude Code の版
NO_EQUALS_SINCE = (2, 1, 328)
#: `AI_AGENT` の値（例: `claude-code_2-1-330_agent`）と transcript の行の `"version":"2.1.330"`
AI_AGENT_VERSION_RE = re.compile(r"^claude-code_(\d+)-(\d+)-(\d+)(?:_|$)")
TRANSCRIPT_VERSION_RE = re.compile(r'"version"\s*:\s*"(\d+)\.(\d+)\.(\d+)"')
#: transcript の末尾から版を探すときに読む量（行が長いので行数でなく byte で切る）
TRANSCRIPT_TAIL_BYTES = 256 * 1024

#: 値にパターンを取る find のオプション
FIND_PATTERN_OPTS = {"-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename",
                     "-regex", "-iregex", "-lname", "-ilname"}


#: 出力を整形するだけで、終了コードを見る意味がほとんど無いコマンド
PASSTHROUGH = {"tail", "head", "sed", "cut", "tr", "cat", "sort", "uniq", "tee", "column", "fold", "nl", "wc"}
PIPESTATUS_RE = re.compile(r"\$\{?[#!]?PIPESTATUS(?![A-Za-z0-9_])")
#: 算術式の中の `$` なしの参照
ARITH_PIPESTATUS_RE = re.compile(r"(?<![A-Za-z0-9_])PIPESTATUS(?![A-Za-z0-9_])")
#: `(( … ))` はパーサが語に分けるので、引用なしの語の `PIPESTATUS[` も参照として扱う
BARE_PIPESTATUS_RE = re.compile(r"(?<![A-Za-z0-9_])PIPESTATUS\[[^\]]*\]?")
#: `(( PIPESTATUS ))` の先頭の語。`PIPESTATUS=` は代入なので外し、`PIPESTATUS==0` は比較として含める
ARITH_HEAD_RE = re.compile(r"[!~+-]*PIPESTATUS(?![A-Za-z0-9_\[]|=(?!=))")
ARITH_TEST_OPS = {"-eq", "-ne", "-lt", "-le", "-gt", "-ge"}
#: どちらのシェルかを調べる展開。`${PIPESTATUS+x}` は、変数があるかで見分ける形
SHELL_TEST_RE = re.compile(r"\$\{?\+?(?:ZSH_VERSION|BASH_VERSION|BASH_VERSINFO|SHELL)(?![A-Za-z0-9_])"
                           r"|\$\{\+PIPESTATUS\b|\$\{PIPESTATUS(?:\[[^\]]*\])?:?\+")
SHELL_VARS = {"ZSH_VERSION", "BASH_VERSION", "BASH_VERSINFO", "PIPESTATUS"}
#: zsh でだけ真になる条件（`[[ -n $ZSH_VERSION ]]` / `[[ -v ZSH_VERSION ]]` / `(( ${+ZSH_VERSION} ))`）
ZSH_ONLY_RE = re.compile(r"(?:\[\[?|test) (?:-n \"?\$(?:ZSH_VERSION|\{ZSH_VERSION(?::?-)?\})\"?|-v ZSH_VERSION)(?: \]\]?)?"
                         r"|\$\{\+ZSH_VERSION\}")
#: zsh の `$status` は `$?` の別名
EXIT_STATUS_RE = re.compile(r"\$\{?(?:\?|status(?![A-Za-z0-9_]))")
#: 直前のコマンドの終了コードをそのまま外へ渡す語
CLOSERS = {"}", "done", "fi", "esac"}
#: 失敗を見る意味がほとんど無い、`tee` の前段（`echo x | tee f; echo $?` は書き込みの成否を見ている）
TEE_SOURCES = {"echo", "printf", "print", "cat"}
#: 後ろのコマンドをそのまま実行する前置き
PREFIXES = {"command", "builtin", "noglob", "env"}
#: 次の語を値に取る env のオプション
ENV_VALUE_OPTS = {"-u", "-C", "-S", "--unset", "--chdir"}
#: 並べ替えずに、整列済みかを終了コードで返す sort のオプション
SORT_CHECK_RE = re.compile(r"-[bdfgiMhnRrVsuz]*[cC]|--check(?:=.*)?")


def _modifier_hits(word):
    """波括弧なしの `$NAME` / `$1` の直後が `:` + 修飾子の文字か."""
    for prev, nxt in zip(word.parts, word.parts[1:]):
        if (prev.kind == "param" and not prev.text.startswith("${") and nxt.kind == "lit"
                and prev.quoted == nxt.quoted and MODIFIER_RE.match(nxt.text)):
            yield "%s%s" % (prev.text, nxt.text[:2])


def _lit_value(word):
    """展開部分を除いた字面（引用は外した後の値）."""
    return "".join(p.text for p in word.parts if p.kind == "lit")


def _unquoted_head(word):
    """語頭の引用されていない字面（先頭の part が引用なしの lit なら、その text）."""
    if word.parts and word.parts[0].kind == "lit" and not word.parts[0].quoted:
        return word.parts[0].text
    return ""


def claude_code_version(transcript_path=None):
    """実行中の Claude Code の版（分からなければ None）.

    hook の環境に `AI_AGENT` があればそれを、無ければ transcript の末尾（`TRANSCRIPT_TAIL_BYTES`）に出る最後の `version` を使う。
    """
    m = AI_AGENT_VERSION_RE.match(os.environ.get("AI_AGENT", ""))
    if m:
        return tuple(int(x) for x in m.groups())
    if not transcript_path:
        return None
    try:
        with open(transcript_path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - TRANSCRIPT_TAIL_BYTES))
            tail = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    hits = TRANSCRIPT_VERSION_RE.findall(tail)
    return tuple(int(x) for x in hits[-1]) if hits else None


def _check_command(cmd, out, check_equals):
    for word in [w for _, w in cmd.assigns] + cmd.words + [r.target for r in cmd.redirs if r.target]:
        for hit in _modifier_hits(word):
            out.append("modifier\t%s — zsh は `:%s` を修飾子として読む。`${%s}%s` と波括弧で囲む"
                       % (hit, hit[-1], hit[1:hit.index(":")], hit[hit.index(":"):]))
        for part in word.substitutions():
            for sub in part.script or []:
                _check_command(sub, out, check_equals)

    for name, _ in cmd.assigns:
        if name in SPECIAL_VARS:
            out.append("special-var\t%s= — zsh の `%s` は、%s。別の名前にする" % (name, name, SPECIAL_VARS[name]))

    words = cmd.words
    vals = [w.static() for w in words]
    i = 0
    while i < len(words) and vals[i] in RESERVED:
        i += 1
    rest, rest_vals = words[i:], vals[i:]
    if not rest:
        return
    head = rest_vals[0]

    # 予約語の後ろの代入（`then path=x`）はパーサが語として読む
    if i and rest[0].static() and re.match(r"(path|status)\+?=", rest_vals[0] or ""):
        name = rest_vals[0].split("=")[0].rstrip("+")
        out.append("special-var\t%s= — zsh の `%s` は、%s。別の名前にする" % (name, name, SPECIAL_VARS[name]))
    if head in LOOP_WORDS and len(rest) > 1 and rest_vals[1] in SPECIAL_VARS:
        name = rest_vals[1]
        out.append("special-var\t%s %s — zsh の `%s` は、%s。別の名前にする" % (head, name, name, SPECIAL_VARS[name]))
    if head in DECLARERS or head == "read":
        for v in rest_vals[1:]:
            name = (v or "").split("=")[0]
            if name in SPECIAL_VARS:
                out.append("special-var\t%s %s — zsh の `%s` は、%s。別の名前にする"
                           % (head, name, name, SPECIAL_VARS[name]))

    if head == "echo":
        opts = set()
        for v in rest_vals[1:]:
            if v and re.fullmatch(r"-[neE]+", v):
                opts.update(v[1:])
            else:
                break
        # `-e` は bash でも解釈させる意図なので、zsh で挙動が変わらない
        if not opts & {"e", "E"}:
            for w in rest[1:]:
                m = ECHO_ESCAPE_RE.search(_lit_value(w))
                if m:
                    out.append("echo-escape\techo の引数の `%s` — zsh の echo はエスケープを解釈する。"
                               "printf '%%s\\n' を使う" % m.group(0))

    if check_equals and head not in ("[[",):
        for w in rest[1:]:
            h = _unquoted_head(w)
            if len(h) > 1 and h[0] == "=" and not w.raw.startswith("=("):
                out.append("equals\t%s — zsh は語頭の = をコマンドのパスに展開する（= not found）。"
                           "引用する（`[ ]` の比較は = を使う）" % w.raw)

    prev_val = None
    for w, v in zip(rest[1:], rest_vals[1:]):
        if w.glob and not w.quoted and (w.raw.startswith("-") or prev_val in FIND_PATTERN_OPTS):
            out.append("option-glob\t%s — zsh は一致しないグロブをエラーにする（no matches found）。"
                       "引用する" % w.raw)
        prev_val = v


def _all_words(cmd):
    return [w for _, w in cmd.assigns] + cmd.words + [r.target for r in cmd.redirs if r.target]


def _read_text(text):
    """引用なし heredoc の本文や `${…}` の中身を、zsh が展開する部分と、それを除いた字面に分ける."""
    parser, word = sh.Parser(text), sh.Word()
    own, pos = [], 0
    try:
        while True:
            m = re.compile(r"[\\$`]").search(text, parser.i)
            if m is None:
                break
            parser.i = m.start()
            if m.group() == "\\":
                parser.i += 2
                continue
            if m.group() == "$":
                parser.parse_dollar(word, quoted=True)  # mutation-ok: quoted を読むのは lit の判定だけで、ここの lit は使わない
            else:
                parser.i += 1
                word.parts.append(sh.Part("cmdsub", script=parser.parse_script("`"), quoted=True))  # mutation-ok: 同上
            own.append(text[pos:m.start()])
            pos = parser.i
    except sh.ParseError:
        pass
    return word.parts, "".join(own) + text[pos:]


def _split_parts(parts):
    """展開の表記と、コマンド置換の中のコマンドの並びに分ける（`${x:-$(…)}` の中の置換も取り出す）."""
    texts, scripts = [], []
    for part in parts:
        if part.kind in ("cmdsub", "procsub"):
            scripts.append(part.script or [])
        elif part.kind in ("param", "arith"):
            if not re.search(r"\$\((?!\()|`", part.text):
                texts.append(part.text)
                continue
            inner_parts, own = _read_text(part.text[2:])
            inner_texts, inner_scripts = _split_parts(inner_parts)
            texts += [part.text[:2] + own] + inner_texts
            scripts += inner_scripts
    return texts, scripts


def _expansions(cmd):
    """コマンドが直接読む展開の表記と、コマンド置換の中のコマンドの並び."""
    parts = [p for w in _all_words(cmd) for p in w.parts]
    for redir in cmd.redirs:
        if redir.heredoc is not None and not redir.heredoc.quoted:
            parts += _read_text(redir.heredoc.body or "")[0]
    return _split_parts(parts)


def _after_reserved(cmd):
    """先頭の予約語（`then`・`do`・`{` など）を除いた語."""
    words = cmd.words
    while words and words[0].static() in RESERVED:
        words = words[1:]
    return words


def _is_assignment(word):
    return sh.ASSIGN_RE.match(word.raw) is not None


def _only_assigns(cmd):
    """代入だけのコマンドか（予約語の後ろの代入は、パーサが語として読む）."""
    words = _after_reserved(cmd)
    return bool(cmd.assigns or words) and all(_is_assignment(w) for w in words)


def _command_vals(cmd):
    """予約語・代入・前置き（`env -u X` など）を除いた、実行するコマンドの語の値."""
    words = _after_reserved(cmd)
    prefix = None
    while words:
        val = words[0].static() or ""
        if val in PREFIXES:
            prefix = val
        elif prefix and val.startswith("-"):
            if prefix == "env" and val in ENV_VALUE_OPTS:
                words = words[1:]
        elif not _is_assignment(words[0]):
            break
        words = words[1:]
    return [w.static() or "" for w in words]


def _command_name(cmd):
    return "".join(_command_vals(cmd)[:1]).rsplit("/", 1)[-1]


def _bare_arith_refs(cmd):
    """`(( PIPESTATUS ))` と `[[ PIPESTATUS -ne 0 ]]` の、`$` も添字も無い参照."""
    raws = [w.raw for _, w in cmd.assigns] + [w.raw for w in _after_reserved(cmd)]
    if not raws:
        return []
    if ARITH_HEAD_RE.match(raws[0]):
        return ["PIPESTATUS"]
    in_arith = raws[0].isdigit() or (raws[0] == "[[" and ARITH_TEST_OPS & set(raws))
    return ["PIPESTATUS"] if in_arith and "PIPESTATUS" in raws else []


def _bash_pipestatus_refs(cmd, texts):
    if any("pipestatus" in t for t in texts):
        return []
    refs = [t for t in texts if PIPESTATUS_RE.search(t) or ("$((" in t and ARITH_PIPESTATUS_RE.search(t))]
    for word in _all_words(cmd):
        for part in word.parts:
            if part.kind == "lit" and not part.quoted:
                refs += BARE_PIPESTATUS_RE.findall(part.text)
    return refs + _bare_arith_refs(cmd)


def _sets_pipestatus(cmd):
    return any(re.match(r"PIPESTATUS\+?=(?!=)", w.raw) for w in _all_words(cmd))


def _tests_shell(cmd, texts):
    """`[[ -n $ZSH_VERSION ]]` のように、どちらのシェルかを調べる条件か."""
    words = _after_reserved(cmd)
    if not words:
        return False
    if words[0].static() not in ("[", "[[", "test", "case"):
        return SHELL_TEST_RE.match(words[0].raw) is not None     # `(( ${+ZSH_VERSION} ))` の中身
    return (any(SHELL_TEST_RE.search(t) for t in texts)
            or any(p.raw == "-v" and w.raw in SHELL_VARS for p, w in zip(words, words[1:])))


class _ShellBranch:
    """どちらのシェルかを調べた後の、`PIPESTATUS` を読んでよい範囲を追う.

    `if` / `case` で調べたら、その `fi` / `esac` まで。`[[ … ]] && a || b` の形なら、続く 2 コマンド（パイプと `{ }` は
    まとめて 1 つ）まで。パーサが `&&` と `;` を区別しないので、2 つ目が `;` の後でも読んでよいとみなす。
    """

    def __init__(self):
        self.depth = 0             # `if` / `case` の深さ
        self.in_condition = False  # `if` / `elif` から `then` まで
        self.tested_at = None      # シェルを調べた `if` / `case` の深さ
        self.zsh_side = False      # zsh でだけ通る側にいる
        self.left = 0              # `[[ … ]] &&` の後ろの、残りのコマンド数
        self.braces = 0
        self.readable = False

    def step(self, cmd, texts):
        """`cmd` の中で `PIPESTATUS` を読んでよいか."""
        vals = [w.static() for w in cmd.words]
        opener = next((v for v in vals if v not in RESERVED - {"if"}), None)
        first = vals[0] if vals else None
        if opener in ("if", "case"):
            self.depth += 1
            self.in_condition = opener == "if"
        elif first == "elif":
            self.in_condition = True
        elif first == "then":
            self.in_condition = False
        elif first in ("fi", "esac"):
            self.depth -= 1
            if self.tested_at is not None and self.depth < self.tested_at:
                self.tested_at = None
        if first in ("else", "elif") and self.depth == self.tested_at:
            self.zsh_side = False
        if self.tested_at is not None:
            return not self.zsh_side
        if _tests_shell(cmd, texts):
            self.zsh_side = "!" not in vals and ZSH_ONLY_RE.fullmatch(
                " ".join(w.raw for w in _after_reserved(cmd))) is not None
            if self.in_condition or opener == "case":
                self.tested_at = self.depth
            else:
                self.left = 2
            return True
        if cmd.piped:
            return self.readable
        self.readable = self.left > 0 and not (self.zsh_side and self.left == 2)
        self.braces += (first == "{") - (first == "}")
        if self.left and self.braces <= 0:
            self.left -= 1
        return self.readable


def _pipefail_after(cmd, current):
    """このコマンドを実行した後に pipefail が有効か（`set -o` / `setopt` の付け外しだけを追う）."""
    vals = _command_vals(cmd)
    if not vals or vals[0] not in ("set", "setopt", "unsetopt"):
        return current
    for prev, v in zip(vals, vals[1:]):
        joined = re.match(r"([-+])[A-Za-z]*?o(.+)$", v)     # `-opipefail`
        prev, v = joined.groups() if joined else (prev, v)
        name = v.replace("_", "").lower()
        if name in ("pipefail", "nopipefail"):
            turned_on = vals[0] != "unsetopt" and not prev.startswith("+")
            return turned_on == (name == "pipefail")
    return current


def _pipe_stages(cmd):
    """`cmd` で終わるパイプの、先頭からのコマンドの並び."""
    stages = [cmd]
    while stages[0].piped:
        stages.insert(0, stages[0].prev)
    return stages


def _masking_tail(cmd, pipefail):
    """`cmd` がパイプの前段の失敗を隠す末尾なら、そのコマンド名とパイプの段数."""
    name = _command_name(cmd)
    if not cmd.piped or pipefail or name not in PASSTHROUGH:
        return None
    if name == "sort" and any(SORT_CHECK_RE.fullmatch(v) for v in _command_vals(cmd)):
        return None
    stages = _pipe_stages(cmd)
    if name == "tee" and len(stages) == 2 and _command_name(stages[0]) in TEE_SOURCES:
        return None
    # `case` の選択肢（`case $1 in head|tail)` / `head|tail)`）も、パーサはパイプとして返す
    if _command_name(stages[0]) == "case" or (
            _command_name(stages[0]) in PASSTHROUGH and all(len(c.words) == 1 and not c.redirs for c in stages)):
        return None
    return name, len(stages)


def _pipe_status_fix(name, stages):
    if name == "tee":     # tee の失敗（書き込めない）は `pipestatus` の前の段では見えない
        return "先に `set -o pipefail` を付ける"
    fix = "先に `set -o pipefail` を付けるか、パイプのすぐ後（`if`・`( )`・`{ }`・`$( )` を出る前）に "
    if stages > 2:
        fix += "`$pipestatus` の全部の段か、失敗を見たい段の番号（1 始まり）の `${pipestatus[N]}` を読む"
    else:
        fix += "`${pipestatus[1]}`（1 始まり）を読む"
    if name == "head":
        fix += "。head が先に閉じると前のコマンドは 141（SIGPIPE）で終わるので、141 は失敗に数えない"
    return fix


def _check_pipe_status(cmds, out, pipefail=False, masking=None, readable=False):
    """`PIPESTATUS` の参照と、パイプの直後の `$?` を探す（コマンドの並びを見るので `_check_command` と分ける）.

    `masking` は、いまの `$?` が前段の失敗を隠すパイプの値なら、その末尾のコマンド名と段数。戻り値は `cmds` を読み終えた時点の
    `masking`。`readable` は、いまの `PIPESTATUS` の参照が正しく読めるか（シェルを調べた後か、自分で代入した後）。
    """
    branch = _ShellBranch()
    before_array = None     # `rcs=(` の前の `masking`
    for cmd in cmds:
        texts, scripts = _expansions(cmd)
        vals = [w.static() for w in cmd.words]
        readable_here = branch.step(cmd, texts) or readable
        for ref in [] if readable_here else _bash_pipestatus_refs(cmd, texts):
            out.append("bash-pipestatus\t%s — zsh に PIPESTATUS は無く、空になる。`${pipestatus[1]}`（1 始まり）を使う。"
                       "bash に渡す文字列の中なら、シングルクォートで囲む（heredoc なら区切りを `<<'EOF'` と引用する）"
                       % " ".join(ref.split()))
        readable = readable or _sets_pipestatus(cmd)
        # `else` / `elif` の後ろの `$?` は、直前に並ぶコマンドではなく条件の終了コード
        if vals[:1] in (["else"], ["elif"]):
            masking = None
        # `rcs=($?)` はパーサが `(` で切るので、`$?` が次のコマンドの先頭に来る
        if before_array and cmd.words and EXIT_STATUS_RE.match(cmd.words[0].raw.lstrip('"')):
            masking = before_array
        before_array = None
        if (masking and any(EXIT_STATUS_RE.search(t) for t in texts)
                and not any("pipestatus" in t.lower() for t in texts)):
            out.append("pipe-status\tパイプの直後の `$?` は %s の終了コードで、前のコマンドが失敗しても 0 になる。%s"
                       % (masking[0], _pipe_status_fix(*masking)))
        assigned = None
        for script in scripts:
            assigned = _check_pipe_status(script, out, pipefail, masking, readable_here)
            if len(script) == 1 and not (script[0].words or script[0].assigns):
                assigned = None     # `$(<f)` はファイルを読むだけで、前の `$?` を引き継がない
        pipefail = _pipefail_after(cmd, pipefail)
        if _only_assigns(cmd):
            if _all_words(cmd)[-1].raw.endswith("="):
                before_array = masking
            masking = assigned     # 代入だけのコマンドの `$?` は、最後のコマンド置換の値
        elif not all(v in RESERVED | CLOSERS for v in vals):     # 語の無いコマンド（`( … ) > log` の `> log`）は `$?` を変えない
            masking = _masking_tail(cmd, pipefail)
    return masking


def find_traps(command: str, cc_version=None) -> list[str]:
    try:
        cmds = sh.parse(command)
    except (sh.ParseError, RecursionError):
        return []
    check_equals = cc_version is None or cc_version < NO_EQUALS_SINCE
    out: list[str] = []
    for cmd in cmds:
        _check_command(cmd, out, check_equals)
    try:
        _check_pipe_status(cmds, out)
    except RecursionError:
        pass
    return list(dict.fromkeys(out))


def main() -> int:
    transcript = sys.argv[1] if len(sys.argv) > 1 else None
    for line in find_traps(sys.stdin.read(), claude_code_version(transcript)):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""変更ファイルに効く `.claude/rules/` の規約を列挙する（triage-signals.sh の `## agents-md` が使う / GitHub issue #694）。

Claude Code は `.claude/rules/` の下の md（サブディレクトリを含む）を、frontmatter の `paths:` が無ければ常に、
あれば当たるファイルを読んだときに読み込む。reviewer には、変更ファイルを触ったときに読み込まれる規約だけを渡す。

  rules_for_paths.py <repo root>   （stdin に repo ルート相対の変更ファイルのパスを 1 行 1 件）

出力は repo ルート相対の規約のパス（辞書順）。規約の dir が無ければ何も出さない。
`paths:` を読めなかった規約も外さずに出し、続けてタブで始まる行にパスと理由を出す（Claude Code も、frontmatter を
YAML として読めない規約を `paths:` の無い規約として読み込む / GitHub issue #756）。判定に使うのは `paths:` の値だけで、引用符の無い
`**/*.ts` や `{a,b}.py` は、YAML としては読めないが glob として読む。UTF-8 で読めないファイルは出さない。
`paths:` の glob は `**`・`*`・`?`・`{a,b}` を扱う（公式 docs の例が使う範囲）。
"""

from __future__ import annotations

import itertools
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True    # mutation-ok: `lib/` に `__pycache__` を作らせないだけで、判定にも出力にも効かない


# 1 つの規約の `paths:` から作るパターンの上限。規約は第三者の PR も持ち込むので、`{a,b}` を並べて
# 展開数を指数で増やす入力で Phase 0 を止めさせない（上限を超えた分は当てない）
MAX_PATTERNS = 1000


def expand_braces(pattern: str, limit: int = MAX_PATTERNS) -> list[str]:
    out, todo = [], [pattern]
    while todo and len(out) < limit:
        cur = todo.pop()
        m = re.search(r"\{([^{}]*)\}", cur)
        if not m:
            out.append(cur)
            continue
        todo += [cur[:m.start()] + alt + cur[m.end():] for alt in reversed(m.group(1).split(","))]
    return out


def glob_regex(pattern: str) -> re.Pattern:
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")  # 0 段以上のディレクトリ（`**/*.md` は直下の `a.md` にも当たる）
            i += 3
            # 続く `**/` は同じ意味なので 1 つに畳む（並べると正規表現の総当たりが段数の冪で増える）
            while pattern.startswith("**/", i):
                i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


# 引用符なしの値のうち、YAML で glob の文字列にならないもの: 配列・複数行の文字列・アンカー・タグの始まり、
# 入れ子の `- `、エイリアス（`*名前`）、マッピング、真偽値、数値
NOT_A_GLOB = re.compile(
    r"""[\[|>&!]|[-?](\s|\Z)|\*[\w-]+\Z|\{\s*("[^"]*"|'[^']*')\s*:|.*:(\s|\Z)|([Tt]rue|TRUE|[Ff]alse|FALSE|[-+]?\d+(\.\d+)?)\Z""",
    re.S)


class Unreadable(Exception):
    """`paths:` の値が、このスクリプトの読める形でない（メッセージは理由）."""


def scalar(item: str) -> str:
    """YAML の 1 項目の値。引用符で囲まれていれば閉じ引用符まで、囲まれていなければ行末コメント（` #`）の前まで.

    空の値（`~`・`null`）は空文字にする。
    """
    item = item.strip()
    if item[:1] in ("'", '"'):
        end = item.find(item[0], 1)
        # エスケープは解かずに読めない形とする。`''` は閉じ引用符の後ろに文字が残るので分かる
        if (end < 0  # mutation-ok: 1 文字目より後ろを探すので 0 は返らない
                or not re.fullmatch(r"\s*|\s+#.*", item[end + 1:]) or (item[0] == '"' and "\\" in item[1:end])):
            raise Unreadable("引用符の囲みを読めない（`\\` と `''` のエスケープは扱わない）")
        return item[1:end]
    value = re.split(r"\s#", item, maxsplit=1)[0].strip()
    if NOT_A_GLOB.match(value):
        raise Unreadable("glob の文字列でない値は読めない")
    return "" if value in ("~", "null", "Null", "NULL") else value


def split_commas(text: str) -> list[str]:
    """カンマ区切りの文字列を割る。`{a,b}` と `[a,b]` の中の `,` では割らない."""
    items, start, depth = [], 0, 0
    for i, c in enumerate(text):
        depth += (c in "{[") - (c in "}]")
        if c == "," and not depth:
            items.append(text[start:i])
            start = i + 1
    if depth:
        raise Unreadable("括弧の対応を読めない")
    return items + [text[start:]]


def flow_items(text: str) -> list[str]:
    """`[` で始まる配列の項目。`]` までは複数行にまたがってよい."""
    items, buf = [], []
    braces = brackets = 0
    i = 1
    while i < len(text):
        c = text[i]
        if c == "#" and (not buf or text[i - 1].isspace()):
            i = text.find("\n", i)
            if i < 0:  # mutation-ok: `i` は 1 から始まるので、そこから探して 0 は返らない
                break
            continue
        if c in "'\"" and not buf:
            end = text.find(c, i + 1)
            if end < 0:  # mutation-ok: 2 文字目より後ろを探すので 0 は返らない
                break
            buf.append(text[i:end + 1])
            i = end + 1
            continue
        if c == "]" and not brackets:
            if braces or not re.match(r"\s*(\n|\Z)|\s+#", text[i + 1:]):
                break
            items.append("".join(buf))
            # 項目の途中の改行は、YAML と同じく前後の字下げごと空白 1 つに畳む
            return [scalar(" ".join(part.strip() for part in item.split("\n"))) for item in items if item.strip()]
        # `{a,b}` と `[a,b]` の中の `,` では割らない
        if c == "," and not braces and not brackets:
            items.append("".join(buf))
            buf = []
        elif buf or not c.isspace():
            braces += (c == "{") - (c == "}")
            brackets += (c == "[") - (c == "]")
            buf.append(c)
        i += 1
    raise Unreadable("配列の終わりを読めない")


def rule_paths(text: str) -> list[str] | None:
    """frontmatter の `paths:` の glob。frontmatter か `paths:` が無ければ None（常に読み込まれる）.

    読むのは `- ` の列・`[...]`（複数行も可）・カンマ区切りの文字列。それ以外の形と空の値は Unreadable。
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    front = list(itertools.takewhile(lambda line: line.strip() != "---", lines[1:]))
    starts = [i for i, line in enumerate(front) if re.match(r"paths\s*:", line)]
    if not starts:
        return None
    at = starts[-1]
    rest = [front[at].split(":", 1)[1]] + front[at + 1:]
    # 値の行の番号。字下げの無い行は、`- ` の列でなければ次のキー
    content = []
    for i, line in enumerate(rest):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if i and not line[0].isspace() and line[0] != "-":
            break
        content.append(i)
    if not content:
        raise Unreadable("値が空")
    first = rest[content[0]].strip()
    if first.startswith("["):
        # 閉じの `]` は字下げなしでも書けるので、次のキーで切った content ではなく残り全部を渡す
        globs = flow_items("\n".join(rest[content[0]:]).lstrip())
    elif content[0] and first.startswith("-"):
        items = [re.match(r"\s*-\s*(.*)", rest[i]) for i in content]
        if not all(items):
            raise Unreadable("`- ` の列に続きの行がある")
        globs = [scalar(m.group(1)) for m in items if not m.group(1).startswith("#")]
    elif len(content) > 1:
        raise Unreadable("複数行の値は読めない")
    else:
        globs = [g.strip() for g in split_commas(scalar(first))]
    globs = [g for g in globs if g]
    if not globs:
        raise Unreadable("値が空")
    return globs


def compile_globs(globs: list[str]) -> list[re.Pattern]:
    """規約の glob を正規表現にする。展開は規約全体で MAX_PATTERNS 個まで."""
    pats: list[str] = []
    for g in globs:
        pats += expand_braces(g, MAX_PATTERNS - len(pats))
    return [glob_regex(p) for p in pats]


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: rules_for_paths.py <repo root>", file=sys.stderr)
        return 2
    # ロケールの文字コードのままだと、日本語のパスや理由を扱えない環境で列挙ごと止まる
    sys.stdin.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    root = Path(argv[1])
    rules_dir = root / ".claude" / "rules"
    if not rules_dir.is_dir():
        return 0
    changed = [line.strip() for line in sys.stdin if line.strip()]
    real_rules = rules_dir.resolve()
    for rule in sorted(rules_dir.rglob("*.md")):
        # 出したパスは reviewer が Read する。規約の dir の外を指す symlink（第三者の diff が置いた
        # `.claude/rules/x.md -> ~/.aws/credentials` や、repo の中の `../../.env`）は出さない
        if not rule.resolve().is_relative_to(real_rules):
            continue
        try:
            text = rule.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        try:
            globs = rule_paths(text)
        except Unreadable as e:
            path = rule.relative_to(root).as_posix()
            print(f"{path}\n\t{path}\t{e}")
            continue
        if globs is None or any(r.match(p) for r in compile_globs(globs) for p in changed):
            print(rule.relative_to(root).as_posix())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

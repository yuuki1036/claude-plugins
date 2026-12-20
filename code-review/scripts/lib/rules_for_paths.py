#!/usr/bin/env python3
"""変更ファイルに効く `.claude/rules/` の規約を列挙する（triage-signals.sh の `## agents-md` が使う / GitHub issue #694）。

Claude Code は `.claude/rules/` の下の md（サブディレクトリを含む）を、frontmatter の `paths:` が無ければ常に、
あれば当たるファイルを読んだときに読み込む。reviewer には、変更ファイルを触ったときに読み込まれる規約だけを渡す。

  rules_for_paths.py <repo root>   （stdin に repo ルート相対の変更ファイルのパスを 1 行 1 件）

出力は repo ルート相対の規約のパス（辞書順）。規約の dir が無ければ何も出さない。
`paths:` の glob は `**`・`*`・`?`・`{a,b}` を扱う（公式 docs の例が使う範囲）。
"""

from __future__ import annotations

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


def scalar(item: str) -> str:
    """YAML の 1 項目の値。引用符で囲まれていれば閉じ引用符まで、囲まれていなければ行末コメント（` #`）の前まで."""
    item = item.strip()
    if item[:1] in ("'", '"'):
        end = item.find(item[0], 1)
        return item[1:end] if end > 0 else item[1:]  # mutation-ok: 2 文字目から探すので end は 0 にならず、`>= 0` と同じ
    return re.split(r"\s#", item, maxsplit=1)[0].strip()


def rule_paths(text: str) -> list[str] | None:
    """frontmatter の `paths:` の glob。frontmatter か `paths:` が無ければ None（常に読み込まれる）."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    globs, in_paths = None, False
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if re.match(r"paths\s*:", line):
            globs, in_paths = [], True
            inline = line.split(":", 1)[1].strip()
            if inline.startswith("[") and "]" in inline:
                # `{a,b}` の中の `,` では割らない
                body = inline[1:inline.rindex("]")]
                globs += [scalar(g) for g in re.split(r",(?![^{]*\})", body) if g.strip()]
                in_paths = False
            elif inline and not inline.startswith("#"):
                globs.append(scalar(inline))
                in_paths = False
            continue
        if in_paths:
            m = re.match(r"\s*-\s*(.+)", line)
            if m:
                globs.append(scalar(m.group(1)))
            elif line.strip():
                in_paths = False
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
            globs = rule_paths(rule.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        if globs is None or any(r.match(p) for r in compile_globs(globs) for p in changed):
            print(rule.relative_to(root).as_posix())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

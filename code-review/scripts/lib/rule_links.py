#!/usr/bin/env python3
"""CLAUDE.md / AGENTS.md が指す repo 内の文書を、規約と不明に分けて出す（triage-signals.sh の `## rule-docs` が使う / GitHub issue #774）.

  rule_links.py links <root> [--active-rules <改行区切り>]
      stdin は 1 行 1 件で、起点の文書（root 相対）と、タブで始まる変更ファイルのパス
  rule_links.py diff <root>                stdin の変更ファイルだけから、起点と `.claude/rules/` の当たる規約を求めて `links` と同じ形で出す
  rule_links.py files <root> <path>...     指定した文書と、dir の下の文書を列挙する

`links` の出力（タブ区切り）:
  rule_total=<N> / unknown_total=<N> / dropped_total=<N>       打ち切る前の数。dropped は、変更ファイルに当たらないだけのものを数えない
  rule     <文書>            <起点:行[,行...]>                 規約の dir は中の文書に展開する
  unknown  <文書か dir/>     <起点:行[,行...]>  <最初の行の前後>
  dropped  <パス>            <起点:行か ->      <理由>         名前は規約なのに読めないもの・コマンドに渡せない名前の文書・読み残した起点。
                                                               実在しないか、書かれた字面で repo の外を指すものは、root 相対に直さない。変更ファイルに当たらないだけのものは最後
  changed  <文書>            [削除]                            起点・上の候補・参照された規約のうち、この diff が変えたもの。削除が先
  changed_total=<N>                                            changed の行を打ち切ったときだけ出す

`files` も、列挙できなかったパスとコマンドに渡せない名前の文書を、同じ形の `dropped`（起点は `-`）で最後に出す。

たどるのは 1 段だけで、リンク先の本文は読まない。リンクも起点も第三者の PR が書き換えられるので、
実体が root の外か `.git` の中にあるものは読まず、候補にしない（`dropped` に出すのもパスと理由だけ）。
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from itertools import islice
from pathlib import Path
from urllib.parse import unquote

sys.dont_write_bytecode = True    # mutation-ok: `lib/` に `__pycache__` を作らせないだけで、判定にも出力にも効かない
sys.path.insert(0, str(Path(__file__).resolve().parent))
import doc_locate  # noqa: E402

MAX_SOURCE_BYTES = 512 * 1024
MAX_REFS = 5000        # 参照 1 件ごとにファイルシステムを引くので、数を切る
MAX_LINE = 4000        # 1 行に記号を並べて正規表現の総当たりを増やす入力を切る
MAX_RULES = 40
MAX_UNKNOWN = 30
MAX_DROPPED = 10
MAX_CHANGED = 20
MAX_FILES = 40
MAX_WHERE = 10         # 1 つの文書に付ける起点の行の数
EXCERPT = 80

UNSAFE = "コマンドに渡せない名前"
NOT_MATCHED = "変更ファイルに当たらない"
NO_MATCH_IN_DIR = "変更ファイルに当たる規約が無い"
OUT_OF_SCOPE = (NOT_MATCHED, NO_MATCH_IN_DIR)    # この理由の dropped は正常な対象外で、レポートに書かない

DOC_EXTS = doc_locate.DOC_EXTS | {".mdc"}
ENTRY_NAMES = ("claude.md", "agents.md")
RULES_DIR = ".claude/rules"
RULE_DIRS = frozenset(("rules", "conventions", "guidelines", "standards", "規約"))
# `rules` をファイル名の語に入れない（`business-rules.md` のような業務仕様で起動が増える。不明として出る）
RULE_NAME_RE = re.compile(
    r"(?:^|[^a-z])(?:contributing|conventions?|guidelines?|style[-_]?guides?)(?:[^a-z]|$)|規約|ガイドライン")

FENCE_RE = re.compile(r"\s*(?:>\s*|(?:[-*+]|\d{1,9}[.)])\s+)*(`{3,}|~{3,})(.*)")
FENCE_END_RE = re.compile(r"\s*(?:>\s*)*(`{3,}|~{3,})\s*\Z")
CODE_RE = re.compile(r"(?<!`)(`{1,9})(?!`)(.+?)(?<!`)\1(?!`)")
LINK_RE = re.compile(r"\]\(\s*(<[^<>]{1,500}>|(?:[^\s()]|\([^\s()]{0,500}\)){1,500})")
LINK_DEF_RE = re.compile(r"\s{0,3}\[(?!\^)[^\]]+\]:\s*(<[^<>]{1,500}>|\S{1,500})")
AT_RE = re.compile(r"(?:^|(?<=[\s(（「、。*_:：]))@([^\s`()（）「」、。]{1,500})")
BARE_RE = re.compile(r"[^\s`'\"()<>\[\]（）「」、。,;|*:=]{3,300}")
BARE_DIR_RE = re.compile(r"(?:^|(?<=[^\x00-\x7f]))[A-Za-z0-9_.-]*(?:/[A-Za-z0-9_.-]+)+/?")
LABEL_RE = re.compile(r"\[[^\[\]]*\](?=[(\[])")
# 依存の一覧やビルドの設定は、`.txt` でも規約の候補にしない
CONFIG_RE = re.compile(r"(?:requirements|constraints)[\w.-]*\.txt|cmakelists\.txt|robots\.txt")
README_RE = re.compile(r"readme(?:\.[a-z-]+)*\.[a-z]+")


def blank_comments(line, inside):
    """HTML コメントを空白に置き換える。行内コードの中の `<!--` はコメントにしない。戻り値は (行, 続きがコメントの中か)."""
    out, pos, code = [], 0, CODE_RE.search(line)
    while pos < len(line):
        if inside:
            end = line.find("-->", pos)
            stop = len(line) if end < 0 else end + 3
            out.append(" " * (stop - pos))
            inside, pos = end < 0, stop
            continue
        start = line.find("<!--", pos)
        # コメントの中で始まる行内コードは数えず、閉じた後ろから取り直す
        if code and (
                code.start() < pos):  # mutation-ok: `<=` にしても、pos から取り直すと同じ行内コードに当たる
            code = CODE_RE.search(line, pos)
        in_code = (code is not None and
                   code.start() < start)  # mutation-ok: 行内コードは「`」、コメントは「<」で始まるので、同じ位置にならない
        stop = code.end() if in_code else (start if start >= 0 else len(line))
        out.append(line[pos:stop])
        pos, inside = stop, start >= 0 and not in_code
    return "".join(out), inside


def skip_tail(line, inside):
    """MAX_LINE で切った後ろを見て (続きがコメントの中か, コメントの外に文があるか) を返す."""
    pos, seen = MAX_LINE, False
    while pos < len(line):
        # 区切りの記号が切れ目をまたぐことがある
        at = line.find("-->" if inside else "<!--", max(0, pos - (2 if inside else 3)))
        if not inside and line[pos:at if at >= 0 else None].strip():
            seen = True
        if at < 0:
            break
        pos, inside = at + (3 if inside else 4), not inside
    return inside, seen


def prose_lines(text):
    """コードフェンスと HTML コメントの外の行を (行番号, 行, 後ろを読み残した理由) で返す."""
    fence, quoted, comment, opened = "", False, False, 0
    for no, full in enumerate(text.split("\n"), 1):
        line, seen = full[:MAX_LINE], False
        # 引用の中のフェンスは、閉じの行が無くても引用と一緒に終わる
        if fence and quoted and not line.lstrip().startswith(">"):
            fence = ""
        if fence:
            end = FENCE_END_RE.match(line)
            if end and end.group(1).startswith(fence):
                fence = ""
            continue
        m = None if comment else FENCE_RE.match(line)
        # 開始の行の残りにバッククォートがあれば、フェンスではなく行内コード
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence, quoted, opened = m.group(1), ">" in line[:m.start(1)], no
            continue
        was_open = comment
        line, comment = blank_comments(line, comment)
        if len(full) > MAX_LINE:
            comment, seen = skip_tail(full, comment)
        if comment and not was_open:
            opened = no
        yield no, line, "行が長すぎて、後ろを読んでいない" if seen else ""
    # 箇条書きの項目と一緒に終わるフェンスもここに来る。読み残したことを黙っていると、規約が無いように見える
    if comment or (fence and not quoted):
        yield opened, "", "%sが閉じていないので、この行から後ろを読んでいない" % ("コメント" if comment else "コードフェンス")


def bare_paths(line):
    """地の文に書かれたパスらしい字句を (字句, 始まり, 終わり) で返す。実在するかは呼び出し側が確かめる."""
    for m in BARE_RE.finditer(line):
        token = m.group(0).rstrip(".!?")
        if "/" not in token or token[0] == "@":
            continue
        docs = list(islice(doc_locate._mention_candidates(token), 8))
        # 文書名が続くなら、その手前の dir は規約の置き場所として書かれたものではない
        for cand in docs or [d.group(0) for d in islice(BARE_DIR_RE.finditer(token), 8)]:
            if "/" in cand:
                yield cand, m.start(), m.end()


def references(line):
    """行の中の参照を (書き方, 字句, 始まり, 終わり) で返す。書き方は link / code / label / at / bare."""
    out, labels = [], [m.span() for m in LABEL_RE.finditer(line)]

    def code(m):
        whole = re.sub(r":\d+(?:-\d+)?\Z", "", m.group(2).split("#", 1)[0].strip())
        token = re.split(r"[\s#]", m.group(2).strip(), maxsplit=1)[0]
        how = "label" if any(a < m.start() and m.end() < b for a, b in labels) else "code"
        out.append((how, re.sub(r":\d+(?:-\d+)?\Z", "", token.lstrip("@")), *m.span()))
        # 空白を含むファイル名。コマンドと見分けられないので、実在するものだけを拾う bare にする
        if re.search(r"\s", whole) and is_doc(whole):
            out.append(("bare", whole.lstrip("@"), *m.span()))
        # コマンドの引数（`cat docs/rules/a.md`）
        args = m.group(2).split(None, 1)[1:]
        out.extend(("bare", cand, *m.span()) for cand, _, _ in bare_paths("".join(args)) if is_doc(cand) or is_rule(cand))
        return " " * len(m.group(0))

    def link(m):
        out.append(("link", unquote(re.split(r"[#?]", m.group(1).strip("<>"), maxsplit=1)[0]), *m.span(1)))
        return " " * len(m.group(0))

    def at(m):
        token = m.group(1).split("#", 1)[0]
        ext = doc_locate._EXT_END_RE.search(token)
        out.append(("at", token[:ext.end()] if ext else token.rstrip(".,:;*_"), *m.span()))
        return " " * len(m.group(0))

    rest = CODE_RE.sub(code, line)
    for pattern, take in ((LINK_RE, link), (LINK_DEF_RE, link), (AT_RE, at)):
        rest = pattern.sub(take, rest)
    out += [("bare", *found) for found in bare_paths(rest)]
    return sorted(out, key=lambda r: r[2])


def is_doc(rel):
    return os.path.splitext(rel.lower())[1] in DOC_EXTS


def real_path(root, rel):
    """実体の root 相対パス。root の外・root 自身・`.git` の中なら None."""
    root = os.path.realpath(root)
    real = os.path.realpath(os.path.join(root, rel))
    if not real.startswith(root + os.sep):
        return None
    out = os.path.relpath(real, root).replace(os.sep, "/")
    return None if ".git" in out.split("/") else out


def readable(root, rel):
    """root の中に実体がある文書か。doc_locate の判定に `.mdc`（Cursor の規約）を足す."""
    real = real_path(root, rel)
    return doc_locate._exists(root, rel) or bool(
        real and real.lower().endswith(".mdc") and os.path.isfile(os.path.join(root, rel)))


def is_rule(rel):
    parts = rel.lower().rstrip("/").split("/")
    dirs = parts[:-1] if is_doc(rel) else parts
    return any(p in RULE_DIRS for p in dirs) or bool(RULE_NAME_RE.search(os.path.splitext(parts[-1])[0]))


def glob_dir(token):
    """文書を指す glob を、その dir にする。文書以外を選ぶ glob と、規約と分からない dir の README や書式の例（`<名前>.md`）は空."""
    head, tail = re.match(r"([^*{<]*)(.*)", token).groups()
    parent = head[:head.rfind("/") + 1]
    ext = os.path.splitext(tail)[1].lower()
    if re.fullmatch(r"\.\w+", ext) and ext not in DOC_EXTS:
        return ""
    name = tail.rsplit("/", 1)[-1].lower()
    selects = re.match(r"\*|\{[^}]*,", tail) and name not in ENTRY_NAMES and not README_RE.fullmatch(name)
    return parent if is_rule(parent) or selects else ""


def with_parents(rel):
    parts = rel.split("/")
    return {"/".join(parts[:i]) for i in range(1, len(parts) + 1)}


def under(rel, directory):
    return rel == directory or rel.startswith(directory + "/")


def is_unsafe(rel):
    """agent は出したパスを `'...'` で囲んでシェルに渡す。囲みを破る名前や、命令に読める名前を第三者の PR が付けられる."""
    return rel.startswith("-") or bool(re.search(r"[\x00-\x1f\x7f'\"`$\\;&|<>\ud800-\udfff]", rel))


def shown(rel):
    return re.sub(r"[\x00-\x1f\x7f\ud800-\udfff]", "?", rel)


class Repo:
    def __init__(self, root, active_rules=()):
        self.root = root
        self.active = [r for r in active_rules if r and not doc_locate._has_control(r)]
        self._files = None
        self._docs = {}
        self._located = {}
        # 参照のたびに引き直すと、同じ dir や文書を何度も書いた入力で時間がかかる
        self._real = {}
        self._is_dir = {}
        self.rule_refs = set()    # 参照された規約の文書と dir。実在しないものと、symlink の実体も含む

    def files(self):
        """追跡済みと、gitignore されていない未追跡のファイル。dir の中身はここから選ぶ（依存の dir を歩かない）."""
        if self._files is None:
            # doc_locate._git は text で読むので、UTF-8 でない名前が 1 つあると落ちる
            proc = subprocess.run(["git", "-C", self.root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                                  capture_output=True)
            if proc.returncode != 0:
                raise doc_locate.UsageError("git ls-files に失敗: %s" % proc.stderr.decode("utf-8", "replace").strip())
            self._files = sorted(set(proc.stdout.decode("utf-8", "surrogateescape").split("\0")) - {""})
        return self._files

    def real_dir(self, rel):
        if rel not in self._real:
            self._real[rel] = real_path(self.root, rel)
        return self._real[rel]

    def is_dir(self, rel):
        if rel not in self._is_dir:
            self._is_dir[rel] = os.path.isdir(os.path.join(self.root, rel))
        return self._is_dir[rel]

    def in_rules(self, rel):
        """`.claude/rules/` の下を指すなら、そのパス（別の場所からの symlink は実体のパス）。違えば None."""
        if under(rel, RULES_DIR):
            return rel
        real = self.real_dir(rel)
        return real if real and under(real, RULES_DIR) else None

    def docs_in(self, rel):
        """dir の下の文書。`.claude/rules/` の下は、変更ファイルに当たる規約だけ."""
        if rel not in self._docs:
            self._docs[rel] = self._list_docs(rel)
        return self._docs[rel]

    def _list_docs(self, rel):
        rules = self.in_rules(rel)
        if rules:
            return [r for r in self.active if under(r, rules)]
        real = self.real_dir(rel)
        if real is None:
            return []
        return [f for f in self.files()
                if f.startswith(real + "/") and is_doc(f) and not under(f, RULES_DIR)
                and f.rsplit("/", 1)[-1].lower() not in ENTRY_NAMES
                and not f.rsplit("/", 1)[-1].lower().startswith("changelog")
                and readable(self.root, f)]

    def refer(self, rel):
        self.rule_refs.update({rel, self.real_dir(rel)} - {None})

    def locate(self, how, token, base):
        key = (how, token, base)
        if key not in self._located:
            self._located[key] = self._locate(*key)
        return self._located[key]

    def full(self):
        return len(self._located) >= MAX_REFS

    def _locate(self, how, token, base):
        """参照の字句を (root 相対パス, 読めない理由) にする。候補にならない字句は (None, None).

        実在しないか、字面で root の外を指す参照は、root 相対に直さずに返す（起点からの相対のことがある）。
        symlink で外へ出る dir は root 相対で返す。
        """
        if re.search(r"[*{<]", token):
            token = glob_dir(token)
        if not token or token[0] == "~" or re.match(r"[A-Za-z][A-Za-z0-9+.-]*:|//", token) \
                or re.search(r"[}$>|\\]", token) or doc_locate._has_control(token):
            return None, None
        # 行内コードの語（`commands` など）は、`/` があるか文書の拡張子で終わるときだけパスとみなす
        if how in ("code", "label") and "/" not in token and not is_doc(token):
            return None, None
        bases = [""] if token[0] == "/" else ([base, ""] if how in ("code", "label", "bare") and base else [base])
        rels = [doc_locate._normalize(os.path.join(b, token.lstrip("/")), self.root) for b in bases]
        for rel in rels:
            if rel and os.path.lexists(os.path.join(self.root, rel)):
                if os.path.isdir(os.path.join(self.root, rel)):
                    if self.real_dir(rel) is None:
                        return rel, "repo の外を指す"
                    if self.docs_in(rel):
                        return rel, None
                    if self.in_rules(rel):
                        return rel, NO_MATCH_IN_DIR
                    # `src/rules/` のようなコードの置き場所。最後の規約を消した dir のこともあるので、参照は残す
                    real = self.real_dir(rel)
                    if any(under(f, real) for f in self.files()):
                        if is_rule(rel):
                            self.refer(rel)
                        return None, None
                    return rel, "文書が無い"
                if not is_doc(rel):
                    return None, None
                if not readable(self.root, rel):
                    return rel, "読める文書でない"
                rel = self.in_rules(rel) or rel
                if under(rel, RULES_DIR) and rel not in self.active:
                    return rel, NOT_MATCHED
                return rel, None
        for rel in rels:
            if rel and is_rule(rel):
                self.refer(rel)
        # リンクの文字（label）はリンク先の側で確かめる
        if how in ("bare", "label"):
            return None, None
        # 行内コードの `rules/` 1 語は、dir の役割の説明であることが多い
        if how == "code" and not is_doc(token) and (token[0] == "/" or "/" not in token.strip("/")):
            return None, None
        # 切れたリンクとして出すのは文書と dir だけ。package 名（`@scope/style-guide`）や API のパスは出さない
        last = token.rstrip("/").rsplit("/", 1)[-1].lower()
        if not (is_doc(token) or token.endswith("/") or (how == "link" and last in RULE_DIRS)):
            return None, None
        return token, "実在しない" if any(rels) else "repo の外を指す"


def read_source(root, rel):
    """起点の本文。読めなければ (None, 理由)."""
    if not readable(root, rel):
        return None, "起点を読めない（repo の外を指すか、実在しない）"
    path = os.path.join(root, rel)
    try:
        if os.path.getsize(path) > MAX_SOURCE_BYTES:
            return None, "起点を読めない（大きすぎる）"
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read(), None
    except OSError as exc:
        return None, "起点を読めない（%s）" % exc.strerror


def excerpt(line, start, end):
    text = line[max(0, start - EXCERPT):end + EXCERPT]
    return "".join(" " if doc_locate._has_control(c) else c for c in text).strip()


def collect(repo, sources):
    """起点を読んで (rule, unknown, dropped) を返す。どれも {パス: [起点:行 の列, 抜粋か理由]}."""
    rules, unknown, dropped = {}, {}, {}
    entries, expanded = set(sources), {}

    def add(table, path, where, note):
        sources_of = table.setdefault(path, [[], note])[0]
        if len(sources_of) <= MAX_WHERE and where not in sources_of:
            sources_of.append(where)

    def take(how, token, where, span):
        rel, reason = repo.locate(how, token, os.path.dirname(where[0]))
        if rel is None:
            return
        parent, name = os.path.split(rel.rstrip("/").lower())
        readme = bool(README_RE.fullmatch(name))
        # 規約の dir の README は目次なので、dir を指したのと同じに扱う
        index = readme and is_rule(parent + "/")
        if name in ENTRY_NAMES or name.startswith("changelog") or (readme and not parent) or CONFIG_RE.fullmatch(name):
            return
        target = os.path.dirname(rel) if index else rel
        if index or is_rule(rel):
            repo.refer(target)
            if reason:
                add(dropped, rel, where, reason)
                return
            is_dir = repo.is_dir(target)
            if is_dir:
                # 同じ dir への参照を並べると、参照の数と文書の数の積で時間がかかる
                seen_at = expanded.setdefault(target, set())
                if len(seen_at) > MAX_WHERE:
                    return
                seen_at.add(where)
            for doc in repo.docs_in(target) if is_dir else [rel]:
                add(*((dropped, doc, where, UNSAFE) if is_unsafe(doc) else (rules, doc, where, "")))
        elif not reason:
            is_dir = repo.is_dir(rel)
            if is_unsafe(rel):
                add(dropped, rel, where, UNSAFE)
            # 地の文の `src/foo` は dir の役割の説明であることが多い。末尾の `/` まで書いたものだけを候補にする
            elif not (is_dir and how == "bare" and not token.endswith("/")):
                path = rel + "/" if is_dir else rel
                # 抜粋は 1 文字ずつ調べるので、参照のたびに作ると記号を並べた入力で時間がかかる
                add(unknown, path, where, "" if path in unknown else excerpt(*span))

    # 上限で切れたときに、最も広く効く root の起点の分が残る順にする
    for src in sorted(entries, key=lambda s: (s.count("/"), s)):
        text, reason = (None, "起点を読めない（%s）" % UNSAFE) if is_unsafe(src) else read_source(repo.root, src)
        if text is None:
            add(dropped, src, (src, None), reason)
            continue
        for no, line, unread in prose_lines(text):
            if repo.full():
                add(dropped, src, (src, no), "参照が多すぎて、この行から後ろを読んでいない")
                break
            for how, token, start, end in references(line):
                take(how, token, (src, no), (line, start, end))
            if unread:
                add(dropped, src, (src, no), unread)
    for path in rules:
        unknown.pop(path, None)
    return rules, unknown, dropped


def show_sources(sources):
    lines = {}
    for src, no in sources[:MAX_WHERE]:
        lines.setdefault(src, []).append(no)
    shown_lines = ["%s:%s" % (src, ",".join(map(str, nos))) if nos != [None] else "-" for src, nos in lines.items()]
    return ",".join(shown_lines + ["…"] * (len(sources) > MAX_WHERE))


def cmd_links(repo, stdin_lines):
    sources = [s for s in stdin_lines if s and not s.startswith("\t")]
    # `gh pr diff` の `rename from` は、日本語の名前を git の引用のまま持つ
    changed = {doc_locate._unquote_git_path(s[1:]) for s in stdin_lines if s.startswith("\t")} - {None}
    tables = collect(repo, sources)
    # 正常な対象外が、切れたリンクや読み残しを打ち切りの外へ押し出さないようにする
    tables[2].update({p: tables[2].pop(p) for p in [p for p, (_, why) in tables[2].items() if why in OUT_OF_SCOPE]})
    kinds = (("rule", MAX_RULES), ("unknown", MAX_UNKNOWN), ("dropped", MAX_DROPPED))
    for (kind, _), table in zip(kinds, tables):
        print("%s_total=%d" % (kind, sum(why not in OUT_OF_SCOPE for _, why in table.values())))
    for (kind, limit), table in zip(kinds, tables):
        for path, (where, note) in list(table.items())[:limit]:
            print("\t".join([kind, shown(path), show_sources(where)] + ([note] if note else [])))
    rules, unknown, _ = tables
    gone, kept, seen = [], [], set()
    for path in dict.fromkeys([*sources, *rules, *unknown]):
        forms = {path.rstrip("/"), repo.real_dir(path)} - {None}
        if forms & changed or (path.endswith("/") and any(is_doc(c) and under(c, f) for c in changed for f in forms)):
            seen |= forms
            kept.append(path)
    for path in sorted(changed - seen):
        name = path.rsplit("/", 1)[-1].lower()
        exists = os.path.lexists(os.path.join(repo.root, path))
        if name in ENTRY_NAMES:
            # 消した起点は stdin の起点の一覧に無い
            gone += [] if exists else [path]
        elif is_doc(path) and not name.startswith("changelog") and with_parents(path) & repo.rule_refs:
            (kept if exists else gone).append(path)
    if len(gone) + len(kept) > MAX_CHANGED:
        print("changed_total=%d" % (len(gone) + len(kept)))
    for path, mark in [*((p, "\t削除") for p in gone), *((p, "") for p in kept)][:MAX_CHANGED]:
        print("changed\t%s%s" % (shown(path), mark))


def cmd_diff(root, changed):
    changed = [c for c in changed if c]
    dirs = {""}.union(*(with_parents(os.path.dirname(c)) for c in changed))
    sources = [p for d in sorted(dirs) for p in (os.path.join(d, n) for n in ("AGENTS.md", "CLAUDE.md", ".claude/CLAUDE.md"))
               if os.path.isfile(os.path.join(root, p))]
    proc = subprocess.run([sys.executable, str(Path(__file__).with_name("rules_for_paths.py")), root],
                          input="\n".join(changed), capture_output=True, encoding="utf-8", errors="surrogateescape")
    if proc.returncode != 0:
        raise doc_locate.UsageError("rules_for_paths.py に失敗: %s" % proc.stderr.strip())
    cmd_links(Repo(root, proc.stdout.split("\n")), sources + ["\t" + c for c in changed])


def list_path(repo, path):
    """1 つの引数を (文書の列, 列挙できなかった理由) にする."""
    rel = doc_locate._normalize(path, repo.root)
    if rel is None:
        return [], "repo の外を指す"
    if not os.path.lexists(os.path.join(repo.root, rel)):
        return [], "実在しない"
    if os.path.isdir(os.path.join(repo.root, rel)):
        if repo.in_rules(rel):
            return [], "変更ファイルに当たる規約を選べない"
        docs = repo.docs_in(rel)
        return docs, None if docs else "文書が無い"
    return ([rel], None) if readable(repo.root, rel) else ([], "読める文書でない")


def cmd_files(repo, paths):
    docs, dropped = [], {}
    for path in paths:
        found, reason = list_path(repo, path)
        docs += [d for d in found if not is_unsafe(d)]
        dropped.update({d: UNSAFE for d in found if is_unsafe(d)})
        if reason:
            dropped[path] = reason
    docs = list(dict.fromkeys(docs))
    print("files_total=%d" % len(docs))
    for doc in docs[:MAX_FILES]:
        print(doc)
    for path, reason in list(dropped.items())[:MAX_DROPPED]:
        print("dropped\t%s\t-\t%s" % (shown(path), reason))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="rule_links.py", description="CLAUDE.md が指す規約の文書を出す")
    sub = ap.add_subparsers(dest="cmd", required=True)
    links = sub.add_parser("links")
    links.add_argument("root")
    links.add_argument("--active-rules", default="")
    sub.add_parser("diff").add_argument("root")
    files = sub.add_parser("files")
    files.add_argument("root")
    files.add_argument("paths", nargs="+")
    ns = ap.parse_args(argv)
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="surrogateescape")
    try:
        if ns.cmd == "links":
            cmd_links(Repo(ns.root, ns.active_rules.split("\n")), sys.stdin.read().split("\n"))
        elif ns.cmd == "diff":
            cmd_diff(ns.root, sys.stdin.read().split("\n"))
        else:
            cmd_files(Repo(ns.root), ns.paths)
    except doc_locate.UsageError as exc:
        print("rule_links: %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

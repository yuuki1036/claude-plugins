"""指摘ごとの記録（`finding_ledger`）を組む（publish が呼ぶ / GitHub issue #677）。

オーケストレーターは publish の直前に、本文と 🔁 付録に入った指摘（review の締めフロー 1 で取り下げた指摘を含む）の
申告を入力ファイル（`review_path ledger`。triage-signals.sh の `## meta` が `ledger_file=` で配る）へ書く。
入力はファイルのパス・根拠の行・条文の引用を含んでよい。payload に載せるのは `build` が許可したキーだけで、
パスと本文は落とす（設計書 `.claude/designs/20261210-confidence-calibration.md` の 6）。

根拠の種類と発現の条件は reviewer の申告なので、機械で確かめられる条件を当て、満たさない申告を下げて記録する
（同 3）。申告値も残すのは、段 2 の確かめ役の判定と申告の一致率を出すため。

- 根拠 `traced`: 実在する file:line が 1 つ以上。無ければ `unsupported`
- 根拠 `spec-text`: 引用が、実在する根拠の行のどれかのファイルにある（空白を畳んで比べる）。無ければ `unsupported`
- 発現 `path-shown`: 実在する file:line が 2 つ以上（重複を除く）。無ければ `speculative`

実在の基準は publish の時点の作業ツリー（review は PR の head の worktree、self-review は Step 7 で直す前の
作業ツリー）と、diff の旧側の行（消した行を引く指摘を下げないため）。
"""

from __future__ import annotations

import json
import os
import re

SEVERITIES = ("BLOCKER", "CRITICAL", "MAJOR", "MINOR")
REPORTS = ("body", "appendix", "withdrawn")
VERIFICATIONS = ("confirmed", "reproduced", "refuted", "severity-inflated", "uncertain", "unverified")
EVIDENCE = ("traced", "spec-text", "measured", "external", "preference", "undeclared")
TRIGGERS = ("unconditional", "path-shown", "speculative", "undeclared")
KINDS = ("implementation", "instruction", "document", "unknown")
ELEMENTS = ("code", "test", "config", "migration", "dependency", "none")
SURFACES = ("high-risk", "normal", "unknown")
FOCUS_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
#: 根拠の行 1 つ。パスに `:` を含めない（`path:12:5` の列を行と読まない）。行番号は 9 桁まで
REF_RE = re.compile(r"([^:]+):(\d{1,9})(?:-(\d{1,9}))?(?::\d{1,9})?")
#: 根拠の行の後ろの注記（括弧・鉤括弧）は、行番号の直後から行末までを外す（注記の中の `f()` で括弧の対応が崩れても外せる）
_REF_NOTE_RE = re.compile(r"(.*?:\d{1,9}(?:-\d{1,9})?(?::\d{1,9})?)`?\s*[（(「].*")
#: 指摘の file の後ろの注記。半角の括弧は空白を挟むときだけ外す（`app/(group)/page.tsx` のようなパスを削らない）
_FILE_NOTE_RE = re.compile(r"(.*?)(?:\s+[（(「]|[（「]).*")
#: 範囲の区切りに使われがちな文字を `-` に寄せる
_DASHES = str.maketrans({"–": "-", "—": "-", "〜": "-", "～": "-"})
#: これより長い値は照合しない（正規表現の後戻りで publish を止めない）
MAX_REF_LEN = 1024
#: 引用は空白を畳んでこの長さ未満なら、どのファイルにも当たりやすいので条文の裏付けにしない
MIN_QUOTE = 8
#: 実在の検査で読むファイルの上限（バイト）。巨大なファイルで publish を止めない
MAX_READ = 5 * 1024 * 1024

# 要素の規則（種類が implementation のときだけ当てる。上から最初に当たったもの）。
# test は triage-signals.sh の classify、migration・config は focus-signals の `sig` から写した。
# dependency は focus-signals の `.*lock.*` を使わない（`clock.ts` も拾う。lock ファイルは生成物で種類が unknown になる）
_ELEMENT_RULES = (
    ("migration", re.compile(r"(^|/)(migrations|db/migrate)/|prisma/migrations/")),
    ("dependency", re.compile(
        r"(^|/)(package\.json|requirements[^/]*\.txt|pyproject\.toml|Pipfile|setup\.py|setup\.cfg|Gemfile|"
        r"[^/]+\.gemspec|go\.mod|Cargo\.toml|composer\.json|pom\.xml|build\.gradle(\.kts)?)$")),
    ("test", re.compile(r"\.(test|spec)\.|(^|/)(__tests__|tests)/")),
    ("config", re.compile(r"\.env|\.config\.|Dockerfile|docker-compose\.|\.github/workflows/|\.(ya?ml|toml|ini)$")),
)

# payload に載せるキーの並び（この順で組む。入力のキーを素通しにしない）
OUT_KEYS = ("report", "kind", "element", "focus", "surface", "severity_declared", "severity",
            "confidence_declared", "confidence", "verification", "agreement",
            "evidence_declared", "evidence", "trigger_declared", "trigger")


class LedgerError(ValueError):
    """入力が契約に合わない（publish は止める）。"""


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def validate(doc) -> list:
    """入力の JSON を検査し、指摘の配列を返す。合わなければ LedgerError（要素の番号とキーを添える）。"""
    if not isinstance(doc, dict) or not isinstance(doc.get("findings"), list):
        raise LedgerError("入力が {\"findings\": [...]} の形でない")
    items = doc["findings"]
    enums = (("report", REPORTS), ("severity_declared", SEVERITIES), ("severity", SEVERITIES),
             ("verification", VERIFICATIONS), ("evidence", EVIDENCE), ("trigger", TRIGGERS))
    for i, f in enumerate(items, 1):
        if not isinstance(f, dict):
            raise LedgerError("%d 件目がオブジェクトでない" % i)
        for key, allowed in enums:
            if f.get(key) not in allowed:
                raise LedgerError("%d 件目の %s が語彙の外: %s（許容値は %s）"
                                  % (i, key, _show(f.get(key)), " / ".join(allowed)))
        for key in ("confidence_declared", "confidence"):
            v = f.get(key)
            if not (_is_int(v) and 0 <= v <= 100):
                raise LedgerError("%d 件目の %s が 0〜100 の整数でない: %s" % (i, key, _show(v)))
        if not (_is_int(f.get("agreement")) and f["agreement"] >= 1):
            raise LedgerError("%d 件目の agreement が 1 以上の整数でない: %s" % (i, _show(f.get("agreement"))))
        if not (isinstance(f.get("focus"), str) and FOCUS_RE.fullmatch(f["focus"])):
            raise LedgerError("%d 件目の focus が識別子の形（英小文字・数字・-）でない: %s" % (i, _show(f.get("focus"))))
        if f.get("file") is not None and not isinstance(f.get("file"), str):
            raise LedgerError("%d 件目の file が文字列か null でない" % i)
        refs = f.get("evidence_refs", [])
        if not isinstance(refs, list) or [r for r in refs if not isinstance(r, str)]:
            raise LedgerError("%d 件目の evidence_refs が文字列の配列でない" % i)
        if f.get("evidence_quote") is not None and not isinstance(f.get("evidence_quote"), str):
            raise LedgerError("%d 件目の evidence_quote が文字列か null でない" % i)
        # NUL はパスの解決（os.path.realpath）が ValueError を投げ、どのキーを直すかの案内が出ないので先に弾く
        for key, vals in (("file", [f.get("file")]), ("evidence_refs", refs), ("evidence_quote", [f.get("evidence_quote")])):
            if any(isinstance(v, str) and "\x00" in v for v in vals):
                raise LedgerError("%d 件目の %s に NUL 文字がある" % (i, key))
    return items


def _show(v) -> str:
    # 申告の値だけを見せる。パスや本文は入らないキーなので、そのまま出してよい
    return json.dumps(v, ensure_ascii=False)


def count_mismatch(items: list, payload: dict) -> list:
    """本文の指摘を severity ごとに数え、報告件数（`<sev>_count`）と食い違う severity を返す。

    付録と取り下げは数えない。報告件数は publish が先に fail-fast で揃えているので、ここでは整数として読む。
    """
    out = []
    for sev in SEVERITIES:
        n = sum(1 for f in items if f["report"] == "body" and f["severity"] == sev)
        want = payload.get(sev.lower() + "_count")
        if n != want:
            out.append("%s: 記録 %d 件 / 報告件数 %s" % (sev, n, want))
    return out


def _norm(p: str) -> str:
    while p.startswith("./"):
        p = p[2:]
    return p


def read_kinds(path: str) -> dict:
    """triage-signals.sh が書いたファイルごとの種類の表（`<種類>\\t<パス>`）を読む。無い・読めなければ空。"""
    table = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                kind, sep, p = line.rstrip("\n").partition("\t")
                if sep and p:  # mutation-ok: パスの無い行が表に入っても、`kind_of` は空のパスを引かずに unknown を返す
                    table[_norm(p)] = kind
    except (OSError, UnicodeDecodeError):
        return {}
    return table


def kind_of(file, table: dict) -> str:
    if not file:
        return "unknown"
    k = table.get(_norm(file))
    return k if k in KINDS else "unknown"


def element_of(file, kind: str) -> str:
    if kind != "implementation" or not file:
        return "none"
    p = _norm(file)
    for name, rx in _ELEMENT_RULES:
        if rx.search(p):
            return name
    return "code"


def old_side(diff_path: str) -> tuple:
    """diff の旧側。(パス → 行の範囲 [(始め, 終わり)], パス → 消した行の本文)。読めなければ空。"""
    ranges, removed = {}, {}
    cur = None
    # `--- ` は見出し（`diff --git` から最初の `@@` まで）の中でだけ読む。hunk の中の削除行 `-- x`
    # （SQL などのコメント）も `--- x` と出るので、見出しの外で読むと後続の hunk を落とす
    in_hdr = False
    try:
        with open(diff_path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.startswith("diff --git "):
                    in_hdr, cur = True, None
                elif in_hdr and line.startswith("--- "):
                    p = line[4:].rstrip("\n").split("\t", 1)[0]
                    cur = _norm(p[2:]) if p.startswith("a/") else None
                elif line.startswith("@@ "):
                    in_hdr = False
                    if not cur:
                        continue  # mutation-ok: 見出しのパスは空にならず cur は None。None の範囲はどのパスからも引かれない
                    m = re.match(r"@@ -(\d+)(?:,(\d+))? ", line)
                    if m:
                        start, n = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
                        if n > 0:  # mutation-ok: 0 行の範囲は終わりが始めより小さく、`exists` のどの行も含まない
                            ranges.setdefault(cur, []).append((start, start + n - 1))
                elif cur and not in_hdr and line.startswith("-"):
                    removed.setdefault(cur, []).append(line[1:].rstrip("\n"))
    except OSError:
        return {}, {}
    return ranges, {k: "\n".join(v) for k, v in removed.items()}


class _Tree:
    """作業ツリーの中のファイルだけを読む（root の外・特殊ファイル・巨大なファイルは読まない）。"""

    def __init__(self, root: str, old: tuple):
        self.root = os.path.realpath(root) if root else ""
        self.old, self.removed = old
        self._lines = {}
        self._text = {}

    def _resolve(self, rel: str):
        if not self.root or not rel or os.path.isabs(rel):
            return None
        try:
            full = os.path.realpath(os.path.join(self.root, rel))
        except ValueError:
            return None
        if full != self.root and not full.startswith(self.root + os.sep):
            return None
        # symlink を辿った先が /dev/zero のような特殊ファイルだと読み切れないので、通常のファイルに限る
        if not os.path.isfile(full) or os.path.getsize(full) > MAX_READ:
            return None
        return full

    def text(self, rel: str):
        if rel not in self._text:
            full = self._resolve(rel)
            t = None
            if full:
                try:
                    with open(full, encoding="utf-8", errors="replace") as fh:
                        t = fh.read()
                except OSError:
                    t = None
            self._text[rel] = t
        return self._text[rel]

    def exists(self, rel: str, first: int, last: int) -> bool:
        if first < 1 or last < first:
            return False
        for a, b in self.old.get(rel, ()):
            if a <= first and last <= b:
                return True
        t = self.text(rel)
        if t is None:
            return False
        n = t.count("\n") + (0 if t.endswith("\n") or not t else 1)
        return last <= n


def _unquote(s: str) -> str:
    return s.strip().strip("`").strip()


def clean_path(p, root: str = ""):
    """指摘の file を repo からの相対に揃える（バッククォート・注記・root の中の絶対パス）。"""
    if not isinstance(p, str) or len(p) > MAX_REF_LEN:
        return p
    p = _unquote(p)
    m = _FILE_NOTE_RE.fullmatch(p)
    if m:
        p = _unquote(m.group(1))
    return _relative(p, root)


def _relative(p: str, root: str) -> str:
    if root and os.path.isabs(p):
        r = os.path.realpath(root)
        try:
            full = os.path.realpath(p)
        except ValueError:
            return _norm(p)
        # symlink を経由した絶対パスも、実体が root の中なら相対に直す（外なら絶対パスのまま残し、_resolve が弾く）
        if full == r or full.startswith(r + os.sep):
            return os.path.relpath(full, r)
    return _norm(p)


def _split_refs(refs: list, root: str = "") -> list:
    """`a:1、b:2` のような並びを 1 つずつに分け、`:12` や `12` の省略形には直前のパスを継ぐ。"""
    out = []
    prev = None
    for r in refs:
        if len(r) > MAX_REF_LEN:
            continue
        for part in re.split(r"[、,，]", r):
            part = _unquote(part).translate(_DASHES)
            m = _REF_NOTE_RE.fullmatch(part)
            if m:
                part = _unquote(m.group(1))
            if not part:
                continue  # mutation-ok: 空の要素は REF_RE に合わず、唯一の呼び出し元 `_existing_refs` が捨てる
            if prev and re.fullmatch(r"\d{1,9}(?:-\d{1,9})?", part):
                part = ":" + part
            if part.startswith(":") and prev:
                part = prev + part
            m = REF_RE.fullmatch(part)
            if m:
                prev = m.group(1)
                part = "%s:%s" % (_relative(_unquote(m.group(1)), root), part[len(m.group(1)) + 1:])
            out.append(part)
    return out


def _existing_refs(refs: list, tree: _Tree) -> list:
    out = []
    for r in _split_refs(refs, tree.root):
        m = REF_RE.fullmatch(r)
        if not m:
            continue
        rel = _norm(m.group(1))
        first = int(m.group(2))
        last = int(m.group(3)) if m.group(3) else first
        if tree.exists(rel, first, last):
            key = (rel, first, last)
            if key not in out:
                out.append(key)
    return out


def _collapse(s: str) -> str:
    return " ".join(s.split())


def check_evidence(f: dict, existing: list, tree: _Tree) -> str:
    ev = f["evidence"]
    if ev == "traced":
        return ev if existing else "unsupported"
    if ev == "spec-text":
        q = _collapse(f.get("evidence_quote") or "")
        if len(q) < MIN_QUOTE:
            return "unsupported"
        # 消した条文を引く指摘も下げない（旧側の行を実在に数えるのと揃える）
        for rel in dict.fromkeys(r[0] for r in existing):
            for t in (tree.text(rel), tree.removed.get(rel)):
                if t is not None and q in _collapse(t):
                    return ev
        return "unsupported"
    return ev


def check_trigger(f: dict, existing: list) -> str:
    if f["trigger"] == "path-shown":
        return "path-shown" if len(existing) >= 2 else "speculative"
    return f["trigger"]


def surface_of(payload: dict) -> str:
    rs = payload.get("recall_skeptic")
    s = rs.get("surface") if isinstance(rs, dict) else None
    if s is True:
        return "high-risk"
    if s is False:
        return "normal"
    return "unknown"


def build(items: list, payload: dict, kinds: dict, root: str, old: tuple) -> list:
    """検査済みの入力から payload の `finding_ledger` を組む（許可したキーだけ・入力の順）。"""
    tree = _Tree(root, old)
    surface = surface_of(payload)
    out = []
    for f in items:
        file = clean_path(f.get("file"), root)
        # 指摘の file に `:12` が付いて来ても表を引けるように、根拠の行と同じ形なら行番号を外す
        m = REF_RE.fullmatch(file) if isinstance(file, str) else None
        if m:
            file = m.group(1)
        kind = kind_of(file, kinds)
        existing = _existing_refs(f.get("evidence_refs", []), tree)
        row = {
            "report": f["report"],
            "kind": kind,
            "element": element_of(file, kind),
            "focus": f["focus"],
            "surface": surface,
            "severity_declared": f["severity_declared"],
            "severity": f["severity"],
            "confidence_declared": f["confidence_declared"],
            "confidence": f["confidence"],
            "verification": f["verification"],
            "agreement": f["agreement"],
            "evidence_declared": f["evidence"],
            "evidence": check_evidence(f, existing, tree),
            "trigger_declared": f["trigger"],
            "trigger": check_trigger(f, existing),
        }
        out.append({k: row[k] for k in OUT_KEYS})
    return out

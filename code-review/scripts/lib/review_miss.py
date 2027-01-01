#!/usr/bin/env python3
"""レビューが見逃した指摘の原因を、会話の記録と git から調べる（GitHub issue #872）.

機械で決まること（レビューの回・差分に行があったか・起動した係・行を開いた係・近い記載）だけを答え、
文を読まないと決まらない区分は `needs-reading` を返す。

会話の記録は 1 行 1 JSON として読む。文字列の検索で数えると、レビューの指示文や道具の定義にある同じ語を
拾う。係の記録には起動より前の時刻の行もあるので、時刻で絞らない。
"""

from __future__ import annotations

import argparse
import difflib
import functools
import glob
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

BAD_INPUT, LEAK, NO_PR = 2, 3, 4
SKILLS = {"code-review:self-review": "self-review", "code-review:review": "review"}
#: 会話の記録を見る範囲（PR を作った日より前の日数）。全部の会話を読むと GB 単位になる
LOOKBACK_DAYS = 14
LAUNCH_MINUTES = 10
#: これより短い行（`}` や `fi`）は、ほかの場所の同じ行と区別できない
SHORT = 6
#: レポートと PR 本文で、後回しにした件が載る節の見出し（推敲の節の「severity 対象外」は後回しではない）
KNOWN = re.compile(r"既存の問題|付録|割った|外した|下げた|(?<!severity )対象外|スコープ外")
MAX_MENTIONS = 40
SHA = r"[0-9a-f]{40}"


class Fatal(Exception):
    def __init__(self, msg: str, code: int = BAD_INPUT):
        super().__init__(msg)
        self.code = code


@functools.lru_cache(maxsize=None)
def toplevel() -> str:
    res = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return res.stdout.strip() or "."


def run(cmd: list[str], timeout: int = 60) -> str | None:
    try:
        # パスはルートからの形で渡されるのに、blame と grep は今いる場所を基準に読む
        if cmd[0] == "git":
            cmd = ["git", "-C", toplevel(), *cmd[1:]]
        res = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return res.stdout.decode("utf-8", "replace") if res.returncode == 0 else None


def parse_ts(value) -> datetime | None:
    try:
        ts = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


# ---- 記録の読み込み --------------------------------------------------------

def events_path() -> str:
    gcd = (run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]) or "").strip()
    return os.path.join(os.path.dirname(gcd), ".claude", "events.jsonl") if gcd else ".claude/events.jsonl"


def load_rounds(path: str) -> list[dict]:
    """`review:completed` を時刻順に返す。壊れた行は飛ばす."""
    rounds = []
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return []
    with fh:
        for line in fh:
            if "review:completed" not in line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict) or row.get("event") != "review:completed":
                continue
            skill, end, payload = SKILLS.get(row.get("plugin")), parse_ts(row.get("ts")), row.get("payload")
            if not skill or not end or not isinstance(payload, dict):
                continue
            tokens = payload.get("tokens") if isinstance(payload.get("tokens"), dict) else {}
            minutes = payload.get("duration_min")
            minutes = minutes if isinstance(minutes, (int, float)) and minutes > 0 else 60
            rounds.append({
                "skill": skill, "pr": str(payload.get("pr")), "end": end,
                # 窓が会話全体の回は、`first_ts` が会話の先頭を指す
                "start": (parse_ts(tokens.get("first_ts")) if tokens.get("window") != "session" else None) or end - timedelta(minutes=minutes),
                "session": str(tokens.get("session") or "").removesuffix(".jsonl"), "payload": payload,
            })
    rounds.sort(key=lambda r: r["end"])
    last: dict[str, datetime] = {}
    for r in rounds:
        r["prev_end"] = last.get(r["session"])
        r["start"] = max(r["start"], r["prev_end"] or r["start"])
        last[r["session"]] = r["end"]
    return rounds


class Transcripts:
    def __init__(self, root: str):
        self.root = root
        self._files: dict[str, str | None] = {}
        self._rows: dict[str, list[dict]] = {}
        self._agents: dict[str, list[dict]] = {}

    def file(self, session: str) -> str | None:
        if session not in self._files:
            hits = glob.glob(os.path.join(self.root, "*", glob.escape(session) + ".jsonl")) if session else []
            self._files[session] = max(hits, key=os.path.getsize) if hits else None
        return self._files[session]

    def contains(self, session: str, needle: str) -> bool:
        path = self.file(session)
        if not path:
            return False
        with open(path, "rb") as fh:
            return needle.encode() in fh.read()

    def read(self, path: str) -> list[dict]:
        if path not in self._rows:
            rows = []
            with open(path, encoding="utf-8", errors="replace") as fh:
                for n, line in enumerate(fh, 1):
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(row, dict):
                        row["_n"], row["_ts"] = n, parse_ts(row.get("timestamp"))
                        rows.append(row)
            self._rows[path] = rows
        return self._rows[path]

    def main(self, session: str) -> list[dict]:
        path = self.file(session)
        return self.read(path) if path else []

    def agents(self, session: str) -> list[dict]:
        """係の記録."""
        if session not in self._agents:
            out, path = [], self.file(session)
            pattern = os.path.join(glob.escape(path[:-len(".jsonl")]), "subagents", "**", "agent-*.jsonl") if path else ""
            for f in sorted(glob.glob(pattern, recursive=True)) if path else []:
                try:
                    with open(f[:-len(".jsonl")] + ".meta.json", encoding="utf-8") as fh:
                        meta = json.load(fh)
                except (OSError, ValueError):
                    meta = {}
                out.append({"id": os.path.basename(f)[len("agent-"):-len(".jsonl")], "path": f,
                            "tool_use": meta.get("toolUseId"), "parent": meta.get("parentAgentId"),
                            "description": meta.get("description")})
            self._agents[session] = out
        return self._agents[session]


def blocks(row: dict) -> list[dict]:
    content = (row.get("message") or {}).get("content") if isinstance(row.get("message"), dict) else None
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content or [] if isinstance(b, dict)]


def result_text(block: dict) -> str:
    content = block.get("content")
    if isinstance(content, str):
        return content
    return "\n".join(str(c.get("text", "")) for c in content or [] if isinstance(c, dict))


def shown(rows: list[dict]):
    """係か本体に表示された中身を `(行番号, 道具, 入力の要約, 本文)` で返す."""
    tools: dict[str, tuple[str, str]] = {}
    for row in rows:
        for b in blocks(row):
            if b.get("type") == "tool_use":
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                # 1 ファイルを指定した Grep は結果にファイル名を出さないので、`path` も残す
                brief = " ".join(str(inp[k]) for k in ("file_path", "command", "pattern", "path") if inp.get(k))
                tools[str(b.get("id"))] = (str(b.get("name")), " ".join(brief.split()))
            elif b.get("type") == "tool_result":
                name, brief = tools.get(str(b.get("tool_use_id")), ("?", ""))
                yield row["_n"], name, brief, result_text(b)
        att = row.get("attachment")
        if row.get("type") == "attachment" and isinstance(att, dict) and att.get("type") in ("nested_memory", "edited_text_file", "instructions"):
            files = [f for f in att.get("files") or [] if isinstance(f, dict)] if att["type"] == "instructions" else [att]
            for f in files:
                yield row["_n"], "自動で読み込み", str(f.get("path") or f.get("filename") or ""), flatten(f)


def flatten(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return "\n".join(flatten(v) for v in value.values())
    if isinstance(value, list):
        return "\n".join(flatten(v) for v in value)
    return ""


# ---- 該当の行 --------------------------------------------------------------

def file_at(ref: str, path: str) -> str | None:
    return run(["git", "show", "%s:%s" % (ref, path)])


def has_object(ref: str) -> bool:
    return run(["git", "cat-file", "-e", ref]) is not None


@functools.lru_cache(maxsize=None)
def same_tail(path: str) -> tuple[str, ...]:
    """末尾がこのパスと同じ、別のファイル（`README.md` に対する `docs/README.md`）."""
    names = (run(["git", "ls-tree", "-r", "-z", "--name-only", "HEAD"]) or "").split("\0")
    return tuple(n for n in names if n.endswith("/" + path))


def renamed_from(base: str, ref: str, path: str) -> str | None:
    """改名元のパス。改名でなければ空文字、調べられなければ None."""
    out = run(["git", "diff-tree", "-r", "-M", "-z", "--diff-filter=R", "--name-status", base, ref])
    if out is None:
        return None
    parts = out.split("\0")
    return next((parts[i + 1] for i in range(0, len(parts) - 2, 3) if parts[i + 2] == path), "")


def remote_file(sha: str, path: str) -> str | None:
    return run(["gh", "api", "-H", "Accept: application/vnd.github.raw",
                "repos/{owner}/{repo}/contents/%s?ref=%s" % (quote(path), sha)])


def parse_target(spec: str, is_text: bool) -> dict:
    if is_text:
        path, sep, text = spec.partition("::")
        if not sep or not path or not text.strip():
            raise Fatal("--text / --related-text は <path>::<行の文字列> の形で渡す: %s" % spec)
        return {"path": path, "line": None, "ref": None, "text": text.strip(), "count": None, "ambiguous": len(text.strip()) < SHORT}
    # ref を省けるようにすると、直した後の中身の行を「見逃した行」として調べてしまう
    m = re.fullmatch(r"(.+?):(\d+)@(.+)", spec)
    if not m:
        raise Fatal("--line / --related は <path>:<行>@<ref> の形で渡す（ref は問題があった時点の版）: %s" % spec)
    path, number, ref = m.group(1), int(m.group(2)), m.group(3)
    body = file_at(ref, path)
    if body is None:
        body = remote_file(ref, path)
    if body is None:
        raise Fatal("%s を %s で読めない" % (path, ref))
    lines = body.split("\n")
    if not 1 <= number <= len(lines) or not lines[number - 1].strip():
        raise Fatal("%s:%d（%s）は空行か範囲の外" % (path, number, ref))
    text = lines[number - 1].strip()
    count = count_line(body, text)
    return {"path": path, "line": number, "ref": ref, "text": text, "count": count,
            "ambiguous": count > 1 or len(text) < SHORT}


def introduced_at(target: dict) -> datetime | None:
    """該当の行が書かれた時刻。rebase と amend で動かない author の時刻を使う."""
    if not target["ref"]:
        return None
    out = run(["git", "blame", "--porcelain", "-L", "%d,%d" % (target["line"], target["line"]), target["ref"], "--", target["path"]])
    m = re.search(r"(?m)^author-time (\d+)$", out or "")
    return datetime.fromtimestamp(int(m.group(1)), timezone.utc) if m else None


def came_after(head: str, ref: str | None) -> bool:
    """該当の行がある版が、レビューした PR の head より先に進んだ版か."""
    if not ref:
        return False
    if has_object(head + "^{commit}") and has_object(ref + "^{commit}"):
        return run(["git", "merge-base", "--is-ancestor", head, ref]) is not None
    return (run(["gh", "api", "repos/{owner}/{repo}/compare/%s...%s" % (head, quote(ref, safe="")), "-q", ".status"]) or "").strip() == "ahead"


def shows_path(text: str, paths: tuple[str, ...]) -> bool:
    for path in paths:
        for m in re.finditer(r"(?<![\w.-])%s(?![\w-])" % re.escape(path), text):
            if not any(text[:m.end()].endswith(longer) for longer in same_tail(path)):
                return True
    return False


def located(body: str, brief: str, paths: tuple[str, ...], text: str, added: bool = False) -> str:
    """表示された中身に該当の行があるか。`yes` / `unclear`（どのファイルの行か分からない）/ `no`.

    差分の見出しと grep の `<パス>:<行番号>:` が別のファイルを指す行は数えない。`added` は差分の `+` の行だけを見る。
    """
    found, section, left = "no", None, None
    for raw in body.split("\n"):
        line = re.sub(r"^\s*\d+[\t→]", "", raw)  # Read の出力は行頭に行番号とタブが付く
        hunk = re.match(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@", line)
        if hunk:
            left = [int(n or 1) for n in hunk.groups()]
            continue
        inside = bool(left and max(left) > 0)
        if not inside and re.match(r"diff --git |\+\+\+ ", line):
            section, left = shows_path(line, paths), None
            continue
        if left is not None and not inside and not line.startswith(("--- ", "index ", "\\")):
            section, left = None, None  # 差分の後に別のコマンドの出力が続くことがある
        if inside:
            left = [left[0] - (line[:1] != "+"), left[1] - (line[:1] != "-")]
        if added:
            known = section if line.startswith("+") and line[1:].strip() == text else False
        elif text in (line.strip(), line[1:].strip() if line[:1] in ("+", "-") else ""):
            known = section
        elif line.rstrip().endswith(text):
            # 中身がパスや日付で始まる行もあるので、残りが該当の行と一致するときだけ grep の接頭辞とみなす
            rest = re.escape(text) + r"\s*$"
            grep = re.match(r"([^\s:]*[./][^\s:]*?)[:-](?:\d+[:-])?\s*" + rest, line)
            known = shows_path(grep.group(1), paths) if grep else (section if re.match(r"\s*\d+[:-]\s*" + rest, line) else "?")
        else:
            continue
        if known is None:
            known = True if shows_path(brief, paths) else "?"
        if known is True:
            return "yes"
        if known == "?":
            found = "unclear"
    return found


def count_line(body: str, text: str) -> int:
    return sum(1 for line in body.split("\n") if line.strip() == text)


def rewritten(reviewed: str, later: str, number: int) -> bool:
    """該当の行が、レビューした中身にあった行の書き換えか（整形や改名で少し変わっただけの行を「後で入った」と読まないため）."""
    old, new = ([line.strip() for line in t.split("\n")] for t in (reviewed, later))
    return any(op == "replace" and j1 < number <= j2
               for op, _, _, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes())


# ---- 1 回ぶんの調査 --------------------------------------------------------

class Round:
    def __init__(self, event: dict, transcripts: Transcripts, default_branch: str | None, head: str | None):
        self.event, self.tr, self.default, self.head = event, transcripts, default_branch, head
        rows = transcripts.main(event["session"])
        self.has_record = bool(rows)
        start = self._launched_at(rows) or event["start"]
        self.window = [r for r in rows if r["_ts"] and start <= r["_ts"] <= event["end"]]
        self.rows = rows
        self._shown = list(shown(self.window))
        self._agents = self._find_agents()

    def _launched_at(self, rows: list[dict]) -> datetime | None:
        """計測の始点より前にある skill の呼び出し。差分の起点はその直後の出力に出る."""
        start, prev = self.event["start"], self.event["prev_end"]
        for row in reversed(rows):
            if row["_ts"] and prev and row["_ts"] <= prev:
                continue
            if row["_ts"] and start - timedelta(minutes=LAUNCH_MINUTES) <= row["_ts"] <= start and any(
                    b.get("name") == "Skill" and str((b.get("input") or {}).get("skill", "")).split(":")[-1] == self.event["skill"]
                    for b in blocks(row) if b.get("type") == "tool_use"):
                return row["_ts"]
        return None

    def _find_agents(self) -> list[dict]:
        known, found = self.tr.agents(self.event["session"]), []
        for row in self.window:
            for b in blocks(row):
                if b.get("type") != "tool_use" or b.get("name") not in ("Agent", "Task"):
                    continue
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                prompts = re.findall(r"prompts/(?:focus/)?([\w-]+)\.md", str(inp.get("prompt", "")))
                rec = next((a for a in known if a["tool_use"] == b.get("id")), None)
                found.append({"id": rec["id"] if rec else None, "path": rec["path"] if rec else None,
                              "description": inp.get("description"), "parent": None, "launched_line": row["_n"],
                              "prompts": [p for p in dict.fromkeys(prompts) if p != "reviewer-common"]})
        queue = [a["id"] for a in found if a["id"]]
        while queue:
            parent = queue.pop(0)
            for a in known:
                if a["parent"] == parent and a["id"] not in [f["id"] for f in found]:
                    found.append({"id": a["id"], "path": a["path"], "description": a["description"] or "（%s が起動）" % parent[:8],
                                  "parent": parent, "launched_line": None, "prompts": []})
                    queue.append(a["id"])
        for a in found:
            a["shown"] = list(shown(self.tr.read(a["path"]))) if a["path"] else []
        return found

    def reviewed_ref(self) -> tuple[str, str] | None:
        if self.event["skill"] == "self-review":
            tree = str(self.event["payload"].get("reviewed_tree") or "")
            return (tree, "reviewed_tree") if re.fullmatch(SHA, tree) else None
        texts = [flatten(b.get("input")) for r in self.window for b in blocks(r) if b.get("type") == "tool_use"]
        for _, _, brief, body in self._shown:
            other = re.search(r"\bpr \w+ (\d+)", brief)
            if not other or other.group(1) == self.event["pr"]:
                texts.append(body)
        text = "\n".join(texts)
        hits = re.findall(r'"headRefOid"\s*:\s*"(%s)"' % SHA, text) or re.findall(
            r"(?:headRefOid|HEAD[ _]SHA)[^0-9a-f\n]{1,20}(%s)" % SHA, text)
        return (hits[0], "PR の head") if len(set(hits)) == 1 else None

    def printed(self, key: str) -> str | None:
        """本体に表示された `<key>=<sha>` の最後の値。手元に無い版は None."""
        hits = re.findall(r"(?m)^%s=(%s)\s*$" % (key, SHA), "\n".join(t for _, _, _, t in self._shown))
        return hits[-1] if hits and has_object(hits[-1]) else None

    def base_ref(self) -> str | None:
        base, main = self.printed("diff_base"), self.main_then()
        if base or not main:
            return base
        if self.event["skill"] == "review":
            head = (self.reviewed_ref() or (None,))[0]
        else:
            # レビューの後に base を取り込んだ PR では、今の head からは当時の分岐点を引けない
            head = self.head and (run(["git", "rev-list", "-1", "--first-parent", "--before=" + self.event["end"].isoformat(), self.head]) or "").strip()
        if not head:
            return None
        return ((run(["git", "merge-base", main, head]) or "").strip() or (run(
            ["gh", "api", "repos/{owner}/{repo}/compare/%s...%s" % (main, head), "-q", ".merge_base_commit.sha"]) or "").strip() or None)

    def main_then(self) -> str | None:
        if not self.default:
            return None
        out = run(["git", "rev-list", "-1", "--first-parent", "--before=" + self.event["end"].isoformat(), self.default])
        return (out or "").strip() or None

    def count_before(self, base: str | None, after: str | None, path: str, text: str) -> int | None:
        """起点にある同じ行の数。起点を読めないか、改名されたファイルかが分からなければ None."""
        if not base:
            return None
        if not has_object(base):
            body = remote_file(base, path)
            return None if body is None else count_line(body, text)
        body = file_at(base, path)
        if body is None:
            old = renamed_from(base, after, path) if after else None
            if old is None:
                return None
            body = file_at(base, old) if old else None
        return count_line(body or "", text)

    def names(self, target: dict) -> tuple[str, ...]:
        """該当のファイルのパスと、この回から見た改名前のパス."""
        origins = [(self.reviewed_ref() or (None,))[0], self.base_ref()]
        old = [renamed_from(o, target["ref"], target["path"]) for o in origins if o and target["ref"]]
        return tuple(dict.fromkeys([target["path"]] + [o for o in old if o]))

    def is_delta(self) -> bool:
        scope = self.event["payload"].get("review_scope")
        return isinstance(scope, dict) and scope.get("mode") == "delta"

    def scope(self, target: dict) -> dict:
        text, ref, paths = target["text"], self.reviewed_ref(), self.names(target)
        base, path, basis = self.base_ref(), target["path"], "レビューした中身も差分の表示も残っていない"
        body = None
        if ref:
            sha, label = ref
            readable = has_object(sha)
            for path in paths:
                body = file_at(sha, path) if readable else (remote_file(sha, path) if label == "PR の head" else None)
                if body is not None:
                    break
        before = self.count_before(base, ref[0] if ref else None, path, text)
        if ref and (body is not None or readable):
            after = count_line(body or "", text)
            basis = "%s %s と起点 %s の比較" % (label, sha[:8], (base or "不明")[:8])
            if not after:
                return self._scope_absent(target, sha, label, body, basis)
            if before is not None and after <= before:
                return {"state": "pre-existing", "basis": basis}
            if self.is_delta():
                return self._scope_in_delta(path, text, sha, after, basis)
            if before is not None:
                return {"state": "in-diff", "basis": basis}
            basis += "（起点を読めない）"
        if not self.is_delta():
            for who, items in [("本体", self._shown)] + [(a["id"] or "?", a["shown"]) for a in self._agents]:
                for n, _, brief, body in items:
                    if located(body, brief, paths, text, added=True) == "yes":
                        return {"state": "in-diff", "basis": "表示された差分（%s:%d）" % (who[:8], n)}
        # 同じ文字列の行がほかにもあると、起点にあったのが該当の行かどうかは決まらない
        if before and target["count"] and before >= target["count"]:
            return {"state": "pre-existing", "basis": "その時点の起点 %s に行がある" % str(base)[:8]}
        written = self._first_written(text)
        if written and written["_ts"] > self.event["end"]:
            # 別の会話や手元のエディタで先に書いた行かもしれないので、後で入ったとは断定しない
            basis += "。この会話で初めて書いたのは回の後（本体:%d）" % written["_n"]
        return {"state": "unknown", "basis": basis}

    def _scope_in_delta(self, path: str, text: str, sha: str, after: int, basis: str) -> dict:
        since = self.printed("since_tree")
        seen = self.count_before(since, sha, path, text)
        if seen is None:
            return {"state": "unknown", "basis": basis + "（変えた分だけを見直した回で、その起点を読めない）"}
        return {"state": "in-diff" if after > seen else "outside-delta", "basis": basis + "と、見直しの起点 %s の比較" % str(since)[:8]}

    def _scope_absent(self, target: dict, sha: str, label: str, body: str | None, basis: str) -> dict:
        """レビューした中身に行が無い回。後で入ったと示せるときだけ `after-review` にする."""
        def unknown(why: str) -> dict:
            return {"state": "unknown", "basis": "%s（%s）" % (basis, why)}

        if has_object(sha) and run(["git", "grep", "-qF", "-e", target["text"], sha]) is not None:
            return unknown("別のファイルに同じ行がある。移動か改名")
        if label == "reviewed_tree" and body is None:
            # reviewed_tree は git に未追跡のファイルを含まない
            return unknown("ファイルが無い。回の後に作ったのか、未追跡だったのかは決まらない")
        later = (file_at(target["ref"], target["path"]) or remote_file(target["ref"], target["path"])) if target["ref"] else None
        if later is None:
            return unknown("行が無い。該当の版が分からないので、いつ入ったかは決まらない")
        if body is not None and rewritten(body, later, target["line"]):
            return unknown("回の後に書き換えられた行。元の行に同じ問題があったかは決まらない")
        if label == "PR の head" and came_after(sha, target["ref"]):
            return {"state": "after-review", "basis": basis + "（行が無く、該当の版はその head より後）"}
        written, seen = introduced_at(target), self._first_written(target["text"])
        if not written or written <= self.event["end"] or (seen and seen["_ts"] <= self.event["end"]):
            return unknown("行が無い。回の後に入ったのか、直して消した後の回なのかは決まらない")
        return {"state": "after-review", "basis": basis + "（行が無く、コミットの作成時刻は回の後）"}

    def _first_written(self, text: str) -> dict | None:
        for row in self.rows:
            for b in blocks(row):
                if row["_ts"] and b.get("type") == "tool_use" and b.get("name") in ("Edit", "Write", "MultiEdit", "Bash") \
                        and any(line.strip() == text for line in flatten(b.get("input")).split("\n")):
                    return row
        return None

    def opened(self, target: dict) -> dict:
        """該当の行が表示された係・同じ文字列が出たがどのファイルの行か分からない係・ファイルには触れたが行は出ていない係."""
        hit, unclear, touched = [], [], []
        paths = self.names(target)
        for a in self._agents:
            who = (a["id"] or "?")[:8]
            lines = [(located(body, brief, paths, target["text"]), n, tool, brief) for n, tool, brief, body in a["shown"]]
            for state, into in (("yes", hit), ("unclear", unclear)):
                at = ["%d %s %s" % (n, t, b[:100]) for got, n, t, b in lines if got == state]
                if at:
                    into.append({"agent": who, "at": at[:3]})
                    break
            else:
                if any(os.path.basename(p) in brief for p in paths for _, _, brief, _ in a["shown"]):
                    touched.append(who)
        # 実装や読み合わせの表示もある本体は、係が開いたかの答えに混ぜない
        state = "yes" if hit else ("no" if self.coverage() == "full" and not unclear else "unknown")
        return {"by_agents": state, "displayed": hit, "path_unclear": unclear, "file_only": touched,
                "main": [n for n, _, _, body in self._shown if target["text"] in body][:3]}

    def coverage(self) -> str:
        """係の記録がそろっているか。欠けた回の「開いていない」は答えにならない."""
        if not self.has_record:
            return "none"
        tokens = self.event["payload"].get("tokens")
        expected = tokens.get("sub_agents") if isinstance(tokens, dict) else None
        kept = sum(1 for a in self._agents if a["path"])
        short = not isinstance(expected, int) or kept < expected
        return "partial" if short or kept < len(self._agents) else "full"

    def report(self, targets: list[dict], related: list[dict]) -> dict:
        p = self.event["payload"]
        out = {
            "skill": self.event["skill"], "start": self.event["start"].isoformat(), "end": self.event["end"].isoformat(),
            "session": self.event["session"], "has_record": self.has_record, "coverage": self.coverage(), "match": self.event.get("match"),
            "plugin_version": p.get("plugin_version"), "mode": p.get("review_mode"),
            "delta": self.is_delta(),
            "not_launched": {k: v.get("skip_reason") for k, v in p.items()
                             if isinstance(v, dict) and v.get("fired") is False},
            "missing_coverage": p.get("missing_coverage") or [],
        }
        if not self.has_record:
            return out
        out["transcript"] = self.tr.file(self.event["session"])
        out["agents"] = [{k: a[k] for k in ("id", "description", "prompts", "parent", "launched_line", "path")} for a in self._agents]
        out["base"], out["reviewed"] = self.base_ref(), (self.reviewed_ref() or (None,))[0]
        out["targets"] = [dict(t, scope=self.scope(t), opened=self.opened(t)) for t in targets]
        out["related"] = [dict(t, opened=self.opened(t)) for t in related]
        return out


# ---- 近い記載 --------------------------------------------------------------

def mentions(rounds: list[Round], words: list[str], pr_body: str, before: datetime | None) -> list[dict]:
    """語を含む行を、レビューのレポート・係の発言・利用者の発言・PR 本文から集める（後回しと近い指摘の手がかり）."""
    out: dict[tuple[str, str], dict] = {}

    def scan(where: str, n: int | None, text: str) -> None:
        headings: dict[int, str] = {}
        fenced = False
        for line in text.split("\n"):
            s = line.strip()
            if s.startswith("```"):
                fenced = not fenced
            elif not fenced and (m := re.match(r"(#{1,6}) |\*\*[^*]+\*\*[:：]?$", s)):
                level = len(m.group(1) or "") or 7
                headings = {k: v for k, v in headings.items() if k < level} | {level: s[:60]}
            if any(w in line for w in words):
                got = {"where": where, "line": n, "heading": " > ".join(headings[k] for k in sorted(headings)), "text": s[:240],
                       "known": any(KNOWN.search(h) for h in headings.values())}
                # 同じ行が指摘の節と後回しの節の両方に出ることがある
                if (where, s) not in out or (got["known"] and not out[where, s]["known"]):
                    out[where, s] = got

    scan("PR の本文", None, pr_body)
    for session in dict.fromkeys(r.event["session"] for r in rounds if r.has_record):
        mine = [r for r in rounds if r.event["session"] == session]
        start = min(r.event["start"] for r in mine)
        asked = {b.get("id") for row in mine[0].rows for b in blocks(row) if b.get("name") == "AskUserQuestion"}
        for row in mine[0].rows:
            if row["_ts"] and not (before and row["_ts"] > before):
                # 係の結果の通知と会話の要約も user の行に入るので、利用者の発言とは書かない
                who = "本体" if row.get("type") == "assistant" else "受信"
                # 利用者が別の作業に分けると決めるのは、レビューの前のこともある
                for text in spoken(row) if who == "受信" or row["_ts"] >= start else []:
                    scan("%s %s" % (who, session[:8]), row["_n"], text)
                for b in blocks(row):
                    if b.get("type") == "tool_result" and b.get("tool_use_id") in asked:
                        scan("利用者の選択 %s" % session[:8], row["_n"], result_text(b))
        for a in (a for r in mine for a in r._agents if a["path"]):
            for row in mine[0].tr.read(a["path"]):
                if row.get("type") == "assistant":
                    for text in spoken(row):
                        scan("係 %s" % a["id"][:8], row["_n"], text)
    # 件数の上限で切られても、係の報告と利用者の選択が残る順にする
    order = ["PR", "利用者の選択", "係", "本体", "受信"]
    return sorted(out.values(), key=lambda m: (not m["known"], order.index(m["where"].split()[0])))


def spoken(row: dict) -> list[str]:
    """行にある発言。係の最終報告は `SubagentHandback` の入力に、作業中に届いた発言は attachment に入る."""
    out = []
    if row.get("type") in ("assistant", "user"):
        for b in blocks(row):
            if b.get("type") == "text":
                out.append(str(b.get("text", "")))
            elif b.get("type") == "tool_use" and b.get("name") == "SubagentHandback":
                out.append(flatten(b.get("input")))
    att = row.get("attachment")
    if isinstance(att, dict) and att.get("type") == "queued_command":
        out.append(flatten(att.get("prompt")))
    return out


# ---- PR と回の結び付け ------------------------------------------------------

def pr_info(number: str) -> dict:
    raw = run(["gh", "pr", "view", number, "--json", "number,author,headRefName,headRefOid,baseRefName,createdAt,mergedAt,body,url"])
    try:
        info = json.loads(raw or "")
    except ValueError:
        raise Fatal("PR %s の情報を取れない（gh の認証・番号を確かめる）" % number, NO_PR)
    return info


def base_branch(info: dict, default: str) -> str | None:
    """PR の base。手元に無ければ None（既定ブランチで代えると、積んだ PR の親の変更まで差分に見える）."""
    base = str(info.get("baseRefName") or "")
    if not base:
        return default
    if run(["git", "rev-parse", "-q", "--verify", "origin/" + base]) is not None:
        return "origin/" + base
    return default if default.split("/")[-1] == base else None


def rounds_for_pr(events: list[dict], tr: Transcripts, info: dict) -> list[dict]:
    number, branch = str(info["number"]), str(info.get("headRefName") or "")
    until = parse_ts(info.get("mergedAt")) or datetime.max.replace(tzinfo=timezone.utc)
    since = (parse_ts(info.get("createdAt")) or datetime.now(timezone.utc)) - timedelta(days=LOOKBACK_DAYS)
    out = [dict(e, match="PR 番号") for e in events if e["skill"] == "review" and e["pr"] == number]
    local = [e for e in events if e["skill"] == "self-review" and since <= e["end"] <= until]
    by_branch, orphans, unbranched = [], [], 0
    for e in local:
        if not tr.file(e["session"]):
            orphans.append(e)
        elif branch and tr.contains(e["session"], branch):
            names = [r.get("gitBranch") for r in tr.main(e["session"])
                     if r["_ts"] and e["start"] <= r["_ts"] <= e["end"] and r.get("gitBranch")]
            if names.count(branch) * 2 > len(names):
                by_branch.append(dict(e, match="ブランチ"))
            elif not names or max(set(names), key=names.count) in ("HEAD", "main", "master", info.get("baseRefName")):
                unbranched += 1
    info["_orphans"], info["_unbranched"] = len(orphans), unbranched
    return sorted(out + by_branch, key=lambda e: e["end"])


def verdict(reports: list[dict], orphans: int, unbranched: int, by_session: bool) -> dict:
    doubts = []
    if orphans:
        doubts.append("同じ時期の self-review のうち %d 回は会話の記録が無く、どのブランチの回か分からない" % orphans)
    if unbranched:
        doubts.append("ブランチを切る前か detached HEAD の self-review で、この PR のブランチ名が会話に出るものが %d 回ある" % unbranched)
    note = "（%s）" % "。".join(doubts) if doubts else ""
    if not reports:
        what = "この会話の ID に当たるレビューの回" if by_session else "この PR のレビューの回"
        return {"category": "undetermined", "reason": "この PC の記録に、%sが見つからない%s" % (what, note)}
    kept = [r for r in reports if r["has_record"]]
    if not kept:
        return {"category": "undetermined", "reason": "レビューの回はあるが、会話の記録が残っていない" + note}
    states = [t["scope"]["state"] for r in kept for t in r["targets"]]
    if len(kept) == len(reports) and not doubts and all(s == "after-review" for s in states):
        return {"category": "after-last-review", "reason": "どの回の中身にも該当の行が無く、後から入った"}
    return {"category": "needs-reading", "reason": "機械では決まらない。近い記載と係の記録を読んで決める" + note}


def cmd_trace(args) -> dict:
    targets = [parse_target(s, False) for s in args.line] + [parse_target(s, True) for s in args.text]
    related = [parse_target(s, False) for s in args.related] + [parse_target(s, True) for s in args.related_text]
    if not targets:
        raise Fatal("--line か --text で該当の行を渡す")
    # 日付だけを 0 時と読むと、同じ日のレビューが全部外れる
    before = parse_ts(args.before) if "T" in (args.before or "") else None
    if args.before and not before:
        raise Fatal("--before は 2027-01-02T03:04:05Z の形の時刻で渡す: %s" % args.before)
    tr, events = Transcripts(args.projects_dir), load_rounds(args.events or events_path())
    events = [e for e in events if not before or e["end"] <= before]
    info: dict = {}
    if args.pr:
        info = pr_info(args.pr)
        picked = rounds_for_pr(events, tr, info)
    else:
        picked = [dict(e, match="会話の ID") for e in events if e["session"].startswith(args.session)]
        if len({e["session"] for e in picked}) > 1:
            raise Fatal("--session に当たる会話が 2 つ以上ある: %s" % args.session)
    base = base_branch(info, args.default_branch)
    rounds = [Round(e, tr, base, info.get("headRefOid") or targets[0]["ref"]) for e in picked]
    reports = [r.report(targets, related) for r in rounds]
    words = list(dict.fromkeys([os.path.basename(t["path"]) for t in targets] + args.keyword))
    found = mentions(rounds, words, str(info.get("body") or ""), before)
    return {"pr": info.get("number"), "branch": info.get("headRefName"), "targets": targets, "related": related,
            "verdict": verdict(reports, info.get("_orphans", 0), info.get("_unbranched", 0), not args.pr), "rounds": reports,
            "mentions": found[:MAX_MENTIONS], "mentions_total": len(found)}


# ---- 候補の収集 ------------------------------------------------------------

def loads_many(text: str) -> list:
    out, dec, i = [], json.JSONDecoder(), 0
    while True:
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            return out
        value, i = dec.raw_decode(text, i)
        out.extend(value if isinstance(value, list) else [value])


def cmd_candidates(args) -> dict:
    info = pr_info(args.pr)
    me = (run(["gh", "api", "user", "-q", ".login"]) or "").strip()
    if not me:
        raise Fatal("自分の GitHub のアカウント名を取れない", NO_PR)
    events = load_rounds(args.events or events_path())
    author = (info.get("author") or {}).get("login")
    rounds = (rounds_for_pr(events, Transcripts(args.projects_dir), info) if author == me else
              [e for e in events if e["skill"] == "review" and e["pr"] == str(info["number"])])
    out = {"pr": info["number"], "author": author, "me": me, "orphans": info.get("_orphans", 0), "unbranched": info.get("_unbranched", 0),
           "rounds": [e["end"].isoformat() for e in rounds], "candidates": []}
    if not rounds:
        return out
    for kind, path, when in (("line", "pulls/%s/comments", "created_at"), ("review", "pulls/%s/reviews", "submitted_at"),
                             ("issue", "issues/%s/comments", "created_at")):
        raw = run(["gh", "api", "--paginate", "repos/{owner}/{repo}/" + path % info["number"]])
        if raw is None:
            raise Fatal("PR %s の会話を取れない（%s）" % (info["number"], kind), NO_PR)
        for c in loads_many(raw):
            who, ts = (c.get("user") or {}).get("login"), parse_ts(c.get(when))
            before = [e for e in rounds if ts and e["end"] < ts]
            if who in (me, None) or not before or c.get("in_reply_to_id") or not str(c.get("body") or "").strip():
                continue
            out["candidates"].append({"id": c.get("id"), "kind": kind, "user": who, "at": ts.isoformat(),
                                      "after_round": before[-1]["end"].isoformat(), "path": c.get("path"),
                                      **comment_line(c), "body": c["body"]})
    return out


def comment_line(c: dict) -> dict:
    """指摘の行と、その行番号が指す版。`line` は最新の版、`original_line` は指摘が付いた版の番号なので混ぜない."""
    original, latest = c.get("original_commit_id"), c.get("commit_id")
    if c.get("side") == "LEFT":
        return {"line": None, "commit": original or latest}
    if original and c.get("original_line"):
        return {"line": c["original_line"], "commit": original}
    return {"line": c.get("line"), "commit": latest} if latest and c.get("line") else {"line": None, "commit": original or latest}


# ---- 起票案 ----------------------------------------------------------------

CATEGORIES = {
    "no-reviewer": "係がいない・起動しない",
    "not-opened": "必要な文書やコードを開かない",
    "dropped": "閾値や統合で落ちた",
    "not-reported": "レポートに出ない・伝わらない",
    "after-last-review": "最後のレビューの後に入った",
    "judged-ok": "開いたが問題なしとした",
    "undetermined": "記録からは決まらない",
}
ROLES = {
    "builtin-review": "組み込みの /code-review", "spec-compliance": "仕様整合", "claude-md-compliance": "規約整合",
    "comment-accuracy": "コメント整合", "comment-polish": "コメント推敲", "md-polish": "Markdown 推敲",
    "design-review": "設計書の点検", "orchestrator": "レビューをまとめる本体", "other": "今は無い係",
}
EVIDENCE = {
    "not-launched": "その係が起動していないことを、回の記録と会話の記録で確かめた",
    "skip-reason": "起動しなかった理由が、回の記録に残っている",
    "line-not-displayed": "必要な行が、どの係の記録にも表示されていない",
    "line-displayed": "該当の行が、係の記録に表示されている",
    "judged-in-report": "係の最終報告が、その箇所を問題なしと書いている",
    "reported-then-dropped": "係の報告にはあり、最終のレポートに無い",
    "in-report-not-told": "レポートにはあるが、利用者に伝えた記録が無い",
    "line-absent-in-review": "レビューした中身に該当の行が無い",
    "missed-again": "今の版でもう一度レビューし、同じ問題をまた見逃した",
}
FOUND_BY = {"review-comment": "PR に付いた指摘", "user": "利用者", "ci": "CI", "other-review": "別のレビュー"}
VERSION = re.compile(r"\d+\.\d+\.\d+")
FREE = ("title", "pattern", "suggestion")
#: 形だけで外へ出せないと分かるもの
#: `\b` は日本語の文字も単語の文字とみなし、「ABC-1の件」で切れないので使わない
SHAPES = {
    "URL": r"https?://", "絶対パス": r"(?<![A-Za-z0-9_.-])~?/[A-Za-z0-9_.-]+/", "メールアドレス": r"[A-Za-z0-9_.+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9]+",
    "相対パス": r"(?=[A-Za-z0-9_./-]*[a-z])[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",
    "Issue の ID": r"(?i)(?<![a-z0-9])(?!(?:utf|sha|iso|rfc)-)[a-z][a-z0-9]*-\d+(?![a-z0-9])",
    "PR か issue の番号": r"(?i)#\d+|(?<![a-z])(?:pr|issue)\s*\d+(?!\d|\s*[本件])",
    "コミットの SHA": r"(?<![A-Za-z0-9])(?=[a-f]*\d)[0-9a-f]{7,40}(?![A-Za-z0-9])",
    "ファイル名": r"[A-Za-z0-9_-]+\.(?:py|sh|md|[cm]?[jt]sx?|json|ya?ml|go|rb|rs|java|kt|swift|sql|html|s?css|toml|vue|svelte|php|cs|c|h|cc|cpp|hpp|tf|proto|ipynb|graphql|prisma|xml|csv|txt|lock)(?![A-Za-z0-9])",
    "コードの引用": r"`[^`]+`",
}
#: パスとコードの照合から外す語。名前だけでは業務の内容が分からないパスの部品と、言語の予約語
COMMON = frozenset("""
agents api app assets client commands common components config core docs hooks index init lib main models pages public
references scripts server shared skills src static test tests types utils views
async await break case catch class const continue default delete echo elif else enum except export extends false final
finally from func function global import interface lambda local none null pass print private protected raise return self
static struct super switch then this throw true type typeof undefined void while with yield
""".split())
COPY_CHARS = 12
#: これより短い語は一般の言葉と区別できない（リポジトリ名と組織名は長さによらず照合する）
MIN_WORD = 4


def secrets(traces: list[dict], findings: list[str]) -> list[tuple[str, str]]:
    """起票案に出してはいけない語を `(種類, 語)` で返す."""
    names: list[tuple[str, str]] = []
    top = (run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]) or "").strip()
    if top:
        names.append(("リポジトリ名", os.path.basename(os.path.dirname(top))))
    remote = (run(["git", "remote", "get-url", "origin"]) or "").strip()
    names += [("リポジトリ名", p) for p in re.split(r"[/:]", remote.removesuffix(".git"))[-2:]]
    out, code = [("ブランチ名", str(t.get("branch") or "")) for t in traces], []
    for t in lines_of(traces):
        base = os.path.basename(t["path"])
        parts = [os.path.splitext(base)[0], base.lstrip(".").split(".")[0], *t["path"].split("/")[:-1]]
        out += [("パス", t["path"]), ("パス", base)] + [("パス", p) for p in parts if p.lower() not in COMMON]
        code.append(t["text"])
    out += [("コードの識別子", w) for text in code for w in re.findall(r"[A-Za-z_$][A-Za-z0-9_$]*", text) if w.lower() not in COMMON]
    for text in findings:
        for word in re.findall(r"[A-Za-z_$][A-Za-z0-9_$]*", text):
            if "_" in word.strip("_") or re.search(r"[a-z][A-Z]|[A-Za-z]\d", word):
                out.append(("コードの識別子", word))
    out += [("コードの識別子", w) for f in findings for span in re.findall(r"`([^`]+)`", f)
            for w in re.findall(r"[A-Za-z_$][A-Za-z0-9_$.-]*", span)]
    out = list(dict.fromkeys(out))
    short = {v for _, v in out if 0 < len(v) < MIN_WORD}
    if short:
        print("WARN: %d 文字未満の語 %d 個は照合していない。残っていないかを読んで確かめる" % (MIN_WORD, len(short)), file=sys.stderr)
    return list(dict.fromkeys([(k, v) for k, v in names if v] + [(k, v) for k, v in out if len(v) >= MIN_WORD]))


def lines_of(traces: list[dict]) -> list[dict]:
    return [t for trace in traces for t in (trace.get("targets") or []) + (trace.get("related") or [])]


def squeeze(text: str) -> str:
    return re.sub(r"\s+", "", text)


def leaks(text: str, traces: list[dict], findings: list[str]) -> list[str]:
    """残っている語の種類（語そのものは返さない。案内の文から漏れるため）."""
    kinds = [k for k, pat in SHAPES.items() if re.search(pat, text)]
    low = text.lower()
    kinds += [k for k, v in secrets(traces, findings) if re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(v.lower()), low)]
    flat = squeeze(text)
    sources = [("指摘の本文の写し", f) for f in findings] + [("コードの写し", t["text"]) for t in lines_of(traces)]
    for kind, src in sources:
        s = squeeze(src)
        size = min(COPY_CHARS, len(s))
        if size >= 6 and any(s[i:i + size] in flat for i in range(len(s) - size + 1)):
            kinds.append(kind)
    return list(dict.fromkeys(kinds))


def shared_words(text: str, traces: list[dict], findings: list[str]) -> int:
    """指摘の本文・ブランチ名・パスの一部と、起票案の両方にある英字の語の数。一般の言葉か業務の名前かは、形では決まらない."""
    def words(s: str) -> set[str]:
        return {w.lower() for w in re.findall(r"[A-Z]?[a-z]{3,}|[A-Z]{4,}", s) if len(w) >= MIN_WORD}
    names = [str(t.get("branch") or "") for t in traces] + [t["path"] for t in lines_of(traces)]
    return len(words(text) & (words("\n".join(findings)) | (words("\n".join(names)) - COMMON)))


def pick(data: dict, key: str, table: dict, many: bool = False):
    value = data.get(key)
    values = value if many else [value]
    if not isinstance(values, list) or not values or any(not isinstance(v, str) or v not in table for v in values):
        raise Fatal("%s は次から選ぶ: %s" % (key, " / ".join(table)))
    return value


def read_text(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def cmd_draft(args) -> str:
    # 材料が足りない候補の語は照合できず、検査を通ってしまう
    if len(args.trace) != len(args.finding):
        raise Fatal("--trace と --finding は、まとめた候補の全部について 1 つずつ渡す（%d 個と %d 個）" % (len(args.trace), len(args.finding)))
    try:
        data = json.loads(read_text(args.input))
        traces, findings = [json.loads(read_text(p)) for p in args.trace], [read_text(p) for p in args.finding]
    except (OSError, ValueError) as e:
        raise Fatal("入力を読めない: %s" % e)
    if not isinstance(data, dict):
        raise Fatal("--input は JSON のオブジェクトで渡す")
    for t in traces:
        rows = t.get("targets") if isinstance(t, dict) else None
        if not rows or not all(isinstance(x, dict) and x.get("path") and x.get("text") for x in lines_of([t])):
            raise Fatal("--trace は trace の出力をそのまま渡す（該当の行が無い）")
    if not all(f.strip() for f in findings):
        raise Fatal("--finding が空。指摘の本文を書いたファイルを渡す")
    extra = set(data) - {"category", "skill", "roles", "evidence", "found_by", "plugin_version", "cc_version", *FREE}
    if extra:
        raise Fatal("知らないキーがある: %s" % " / ".join(sorted(extra)))
    category = pick(data, "category", CATEGORIES)
    evidence = pick(data, "evidence", EVIDENCE, many=True)
    roles = pick(data, "roles", ROLES, many=True)
    skill = pick(data, "skill", {"self-review": 1, "review": 1})
    found_by = pick(data, "found_by", FOUND_BY)
    if category == "undetermined":
        raise Fatal("記録からは決まらない回は起票しない")
    if category == "judged-ok" and "missed-again" not in evidence:
        raise Fatal("判断の誤りは、今の版でもう一度見逃したとき（evidence に missed-again）だけ起票する")
    for key in ("plugin_version", "cc_version"):
        if data.get(key) is not None and not VERSION.fullmatch(str(data[key])):
            raise Fatal("%s は 1.2.3 の形で書く" % key)
    for key in FREE:
        if not isinstance(data.get(key), str) or not data[key].strip() or "\n" in data[key]:
            raise Fatal("%s は 1 行の文で書く" % key)
    found = ["%s: %s" % (k, "・".join(kinds)) for k in FREE if (kinds := leaks(data[k], traces, findings))]
    if found:
        raise Fatal("外へ出せない語が残っている（%s）。汎用の言葉に書き換える" % " / ".join(found), LEAK)
    both = shared_words("\n".join(data[k] for k in FREE), traces, findings)
    if both:
        print("WARN: 指摘の本文・ブランチ名・パスにもある英字の語が %d 個残っている。業務の名前でないかを読んで確かめる" % both, file=sys.stderr)
    return "\n".join([
        "タイトル: " + data["title"].strip(), "", "## 対象プラグイン", "code-review", "",
        "## 見逃しの型", data["pattern"].strip(), "",
        "## 原因の区分", CATEGORIES[category], "",
        "## 根拠", *("- " + EVIDENCE[e] for e in evidence), "",
        "## レビューの回", "- 種類: " + skill, "- 関わる係: " + "・".join(ROLES[r] for r in roles),
        "- 見つけたのは: " + FOUND_BY[found_by],
        "- 版: code-review %s / Claude Code %s" % (data.get("plugin_version") or "不明", data.get("cc_version") or "不明"), "",
        "## 直し方の案", data["suggestion"].strip()])


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="review-miss.sh", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t, c, d = sub.add_parser("trace"), sub.add_parser("candidates"), sub.add_parser("draft")
    one = t.add_mutually_exclusive_group(required=True)
    one.add_argument("--pr")
    one.add_argument("--session")
    for name in ("--line", "--text", "--related", "--related-text", "--keyword"):
        t.add_argument(name, action="append", default=[])
    t.add_argument("--before")
    t.add_argument("--default-branch", default="origin/HEAD")
    for p in (t, c):
        p.add_argument("--events")
        p.add_argument("--projects-dir", default=os.path.join(
            os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "projects"))
    c.add_argument("--pr", required=True)
    d.add_argument("--input", required=True)
    d.add_argument("--trace", action="append", required=True)
    d.add_argument("--finding", action="append", required=True)
    args = ap.parse_args(argv)
    try:
        out = {"trace": cmd_trace, "candidates": cmd_candidates, "draft": cmd_draft}[args.cmd](args)
    except Fatal as e:
        print("FATAL: %s" % e, file=sys.stderr)
        return e.code
    text = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False, indent=1)
    print(text.encode("utf-8", "replace").decode("utf-8"))  # 途中で切れた絵文字が記録にあると、そのままでは書けない
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

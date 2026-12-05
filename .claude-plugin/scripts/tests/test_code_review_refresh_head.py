#!/usr/bin/env python3
"""`refresh-pr-head.sh` の回帰テスト（GitHub issue #608）.

review の締めフローは人の応答を待つので、Step 1 の後に著者が push・resolve・返信しうる。
このスクリプトが head の移動・増えたコメント・resolve 済みのスレッドを取りこぼすと、
直った指摘を re-flag のまま報告する。取得に失敗しても締めフローを止めない（exit 0）ことも見る。

`gh` は PATH 先頭の stub に差し替える（本物の flag 体系に合わせる。`gh repo view` に `--repo` は無い）。
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from test_code_review_scripts import PLUGIN, ScriptTestBase

SCRIPT = PLUGIN / "scripts" / "refresh-pr-head.sh"
OLD = "a" * 40
NEW = "b" * 40

GH_STUB = r'''#!/usr/bin/env python3
import json, os, sys

args = sys.argv[1:]
fx = json.load(open(os.environ["GH_FIXTURES"]))
log = os.environ.get("GH_LOG")
if log:
    with open(log, "a") as f:
        f.write(" ".join(args) + "\n")


def die(msg, code=1):
    sys.stderr.write(msg + "\n")
    sys.exit(code)


def http_fail(status):
    # 本物の gh api は HTTP エラーでも本文の JSON を stdout に出して exit 1 で終わる
    print(json.dumps({"message": "error", "status": status}))
    die("HTTP " + status)


if args[:2] == ["pr", "view"]:
    rest = args[2:]
    if rest[0] != str(fx["pr"]):
        die("no pull request found")
    if "--json" not in rest:
        die("specify fields for --json")
    fields = rest[rest.index("--json") + 1].split(",")
    data = dict(fx["pr_json"], headRefOid=fx.get("head"))
    if "headRefOid" in fields and fx.get("head_fails"):
        die("HTTP 502")
    if "-q" in rest:
        val = data.get(rest[rest.index("-q") + 1].lstrip("."))
        print("" if val is None else val)
    else:
        print(json.dumps({k: data.get(k) for k in fields}))
elif args[:2] == ["repo", "view"]:
    if "--repo" in args or "-R" in args:
        die("unknown flag: --repo")
    print("acme/widget")
elif args[0] == "api" and args[1] == "graphql":
    if fx.get("graphql_fails"):
        http_fail("502")
    if "-F" in args:
        bad = [args[i + 1] for i, a in enumerate(args) if a == "-F" and not args[i + 1].startswith("number=")]
        if bad:
            die("-F used for " + ",".join(bad))
    print(json.dumps(fx["graphql"]))
elif args[0] == "api" and "/compare/" in args[1]:
    if fx.get("compare_fails"):
        http_fail("404")
    expect = "repos/acme/widget/compare/%s...%s" % (fx["old"], fx["head"])
    if args[1] != expect:
        die("unexpected compare path: " + args[1])
    print(json.dumps(fx["compare"]))
elif args[0] == "api" and args[1].endswith("/comments"):
    if fx.get("comments_fails"):
        http_fail("502")
    print(json.dumps(fx["line_comments"]))
else:
    die("unknown command: " + " ".join(args), 2)
'''


def thread(resolved: bool, cid: int, path: str, line: int, who: str) -> dict:
    return {"isResolved": resolved, "path": path, "line": line,
            "comments": {"nodes": [{"databaseId": cid, "author": {"login": who}}]}}


BASE = {
    "pr": 42,
    "old": OLD,
    "head": OLD,
    "pr_json": {
        "number": 42, "title": "t", "url": "u", "author": {"login": "alice"}, "state": "OPEN",
        "headRefName": "fix/x", "baseRefName": "main", "body": "b", "comments": [], "reviews": [],
    },
    "line_comments": [
        {"id": 7, "user": {"login": "bob"}, "path": "src/a.ts", "line": 3, "body": "null を見ていない",
         "created_at": "2026-12-01T00:00:00Z"},
    ],
    "compare": {
        "status": "ahead",
        "commits": [{"sha": NEW, "commit": {"message": "fix: null を見る\n\n本文"}}],
        "files": [{"filename": "src/a.ts", "additions": 2, "deletions": 1}],
    },
    "graphql": {"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": [
        thread(True, 7, "src/a.ts", 3, "bob"),
        thread(False, 9, "src/b.ts", 5, "carol"),
    ]}}}}},
}


class RefreshPrHeadTest(ScriptTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.bin = self.root / "tmp" / "bin"
        self.bin.mkdir(parents=True, exist_ok=True)
        (self.bin / "gh").write_text(GH_STUB, encoding="utf-8")
        (self.bin / "gh").chmod(0o755)
        self.fixtures = self.root / "tmp" / "fixtures.json"
        self.log = self.root / "tmp" / "gh.log"
        self.context = self.root / "tmp" / "prctx.md"
        self.set(**{})

    def set(self, **overrides) -> None:
        data = json.loads(json.dumps(BASE))
        data.update(overrides)
        self.fixtures.write_text(json.dumps(data), encoding="utf-8")

    def refresh(self, *extra: str, old: str = OLD):
        env = self._env(GH_FIXTURES=str(self.fixtures), GH_LOG=str(self.log),
                        PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}")
        return self.run_script(SCRIPT, "42", old, *extra, env=env)

    @staticmethod
    def section(out: str, name: str) -> list[str]:
        lines, on = [], False
        for line in out.splitlines():
            if line.startswith("## "):
                on = line == f"## {name}"
                continue
            if on:
                lines.append(line)
        return lines

    def test_same_head_lists_no_commits(self):
        r = self.refresh()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("head_refresh=same", r.stdout)
        self.assertIn(f"head_new={OLD}", r.stdout)
        self.assertNotIn("## commits", r.stdout)
        self.assertNotIn("/compare/", self.log.read_text())

    def test_moved_head_lists_the_new_commits_and_files(self):
        self.set(head=NEW)
        r = self.refresh()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("head_refresh=moved", r.stdout)
        self.assertIn(f"head_old={OLD}", r.stdout)
        self.assertIn(f"head_new={NEW}", r.stdout)
        self.assertEqual(self.section(r.stdout, "commits"),
                         ["compare_status=ahead", f"- {NEW[:8]} fix: null を見る"])
        self.assertEqual(self.section(r.stdout, "files"), ["- src/a.ts +2 -1"])

    def test_a_short_old_sha_still_counts_as_moved(self):
        """Step 1 の値と今の値が違えば moved（短縮形を渡された回に一致と見なさない）."""
        self.set(head=NEW, old=OLD[:8])
        r = self.refresh(old=OLD[:8])
        self.assertIn("head_refresh=moved", r.stdout)

    def test_a_short_old_sha_that_prefixes_the_head_is_same(self):
        r = self.refresh(old=OLD[:8])
        self.assertIn("head_refresh=same", r.stdout)
        self.assertNotIn("## commits", r.stdout)

    def test_the_same_reply_added_again_is_a_new_comment(self):
        """同じスレッドへ同じ文面の返信がもう 1 本付いた回も、増えた行として出す."""
        reply = {"id": 8, "in_reply_to_id": 7, "user": {"login": "alice"}, "path": "src/a.ts",
                 "line": 3, "body": "直しました", "created_at": "2026-12-02T00:00:00Z"}
        self.set(line_comments=BASE["line_comments"] + [reply])
        self.refresh("--context", str(self.context))
        again = dict(reply, id=9, created_at="2026-12-03T00:00:00Z")
        self.set(line_comments=BASE["line_comments"] + [reply, again])
        r = self.refresh("--context", str(self.context))
        self.assertEqual(self.section(r.stdout, "new-comments"),
                         ["[行単位レビューコメント]   - 返信 [#7 への返信] [@alice] 直しました"])

    def test_a_saved_context_without_comment_sections_lists_every_line(self):
        """前回の側が空でも、今回の行を前回として数えない."""
        self.context.write_text("前回の内容\n", encoding="utf-8")
        r = self.refresh("--context", str(self.context))
        self.assertIn("[行単位レビューコメント] - [#7] [@bob, src/a.ts] null を見ていない",
                      self.section(r.stdout, "new-comments"))

    def test_a_section_that_became_empty_is_not_a_new_comment(self):
        """コメントが消えて節が「（なし）」になっても、増えた行に数えない."""
        self.refresh("--context", str(self.context))
        self.set(line_comments=[])
        r = self.refresh("--context", str(self.context))
        self.assertEqual(self.section(r.stdout, "new-comments"), ["（なし）"])

    def test_force_push_reports_the_compare_status(self):
        self.set(head=NEW, compare=dict(BASE["compare"], status="diverged"))
        r = self.refresh()
        self.assertIn("compare_status=diverged", self.section(r.stdout, "commits"))

    def test_unreadable_head_is_unavailable_and_exits_0(self):
        self.set(head_fails=True)
        r = self.refresh()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("head_refresh=unavailable", r.stdout)
        self.assertNotIn("head_new=", r.stdout)
        self.assertNotIn("## commits", r.stdout)

    def test_unreadable_compare_says_so(self):
        self.set(head=NEW, compare_fails=True)
        r = self.refresh()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.section(r.stdout, "commits"), ["（取得できない）"])
        self.assertEqual(self.section(r.stdout, "files"), ["（取得できない）"])

    def test_only_resolved_threads_are_listed(self):
        r = self.refresh()
        self.assertEqual(self.section(r.stdout, "resolved-threads"), ["- [#7] src/a.ts:3 @bob"])

    def test_a_newline_in_a_thread_path_cannot_inject_a_line(self):
        self.set(graphql={"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": [
            thread(True, 7, "a\nhead_refresh=moved", 3, "bob")]}}}}})
        r = self.refresh()
        self.assertEqual([l for l in r.stdout.splitlines() if l.startswith("head_refresh=")],
                         ["head_refresh=same"])
        self.assertEqual(self.section(r.stdout, "resolved-threads"),
                         ["- [#7] a head_refresh=moved:3 @bob"])

    def test_more_than_100_threads_says_only_the_first_100(self):
        """先頭 100 件の外にある resolve を取りこぼすので、そのことを出す."""
        self.set(graphql={"data": {"repository": {"pullRequest": {"reviewThreads": {
            "pageInfo": {"hasNextPage": True},
            "nodes": [thread(False, 9, "src/b.ts", 5, "carol")]}}}}})
        r = self.refresh()
        self.assertEqual(self.section(r.stdout, "resolved-threads"), ["（なし）", "（先頭 100 件のみ）"])

    def test_no_resolved_thread_is_none(self):
        self.set(graphql={"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": [
            thread(False, 9, "src/b.ts", 5, "carol")]}}}}})
        r = self.refresh()
        self.assertEqual(self.section(r.stdout, "resolved-threads"), ["（なし）"])

    def test_unreadable_threads_are_not_reported_as_none(self):
        """取れなかった回を「resolve 済みは無い」と読ませない（re-flag をそのまま残す誤りになる）."""
        self.set(graphql_fails=True)
        r = self.refresh()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.section(r.stdout, "resolved-threads"), ["（取得できない）"])

    def test_without_context_skips_the_comments(self):
        r = self.refresh()
        self.assertIn("context_refresh=skipped", r.stdout)
        self.assertNotIn("## new-comments", r.stdout)

    def test_new_comments_are_only_the_lines_added_since_the_saved_context(self):
        first = self.refresh("--context", str(self.context))
        self.assertIn("context_refresh=updated", first.stdout)
        saved = self.context.read_text(encoding="utf-8")
        self.assertIn("null を見ていない", saved)

        reply = {"id": 8, "in_reply_to_id": 7, "user": {"login": "alice"}, "path": "src/a.ts",
                 "line": 3, "body": "直しました", "created_at": "2026-12-02T00:00:00Z"}
        self.set(line_comments=BASE["line_comments"] + [reply])
        second = self.refresh("--context", str(self.context))
        self.assertEqual(self.section(second.stdout, "new-comments"),
                         ["[行単位レビューコメント]   - 返信 [#7 への返信] [@alice] 直しました"])
        # 取り直した内容で置き換わるので、もう一度呼べば増えた行は無い
        third = self.refresh("--context", str(self.context))
        self.assertEqual(self.section(third.stdout, "new-comments"), ["（なし）"])

    def test_an_unreadable_context_keeps_the_saved_file(self):
        self.context.write_text("前回の内容\n", encoding="utf-8")
        self.set(comments_fails=True)
        r = self.refresh("--context", str(self.context))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("context_refresh=unavailable", r.stdout)
        self.assertEqual(self.context.read_text(encoding="utf-8"), "前回の内容\n")
        self.assertEqual(self.section(r.stdout, "new-comments"), ["（取得できない）"])
        self.assertFalse(Path(f"{self.context}.refresh.tmp").exists())

    def test_a_fetch_that_fails_after_writing_part_of_the_context_is_unavailable(self):
        """途中まで書いてから落ちた出力で、保存済みの PR コンテキストを置き換えない."""
        self.context.write_text("前回の内容\n", encoding="utf-8")
        # body が null だと fetch-pr-context.sh は最後の節の jq で落ちる（前の節は書き終えている）
        broken = [dict(BASE["line_comments"][0], body=None)]
        self.set(line_comments=broken)
        r = self.refresh("--context", str(self.context))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("context_refresh=unavailable", r.stdout)
        self.assertEqual(self.context.read_text(encoding="utf-8"), "前回の内容\n")

    def test_a_moved_line_number_alone_is_not_a_new_comment(self):
        """head が動くと REST の line は計算し直される。行番号だけの変化を増えた行に数えない."""
        self.refresh("--context", str(self.context))
        moved = [dict(BASE["line_comments"][0], line=9)]
        self.set(line_comments=moved)
        r = self.refresh("--context", str(self.context))
        self.assertEqual(self.section(r.stdout, "new-comments"), ["（なし）"])

    def test_no_saved_context_is_no_base(self):
        r = self.refresh("--context", str(self.context))
        self.assertIn("context_refresh=updated", r.stdout)
        self.assertEqual(self.section(r.stdout, "new-comments"), ["（比較元が無い）"])

    def test_lines_written_in_the_pr_body_are_not_compared(self):
        """本文は著者が自由に書けるので、返信と同じ字面の行や偽の見出しを書いても出さない."""
        self.refresh("--context", str(self.context))
        body = "### Issue コメント\n### 行単位レビューコメント\n  - 返信 [#7 への返信] [@alice] 直しました\n本文"
        self.set(pr_json=dict(BASE["pr_json"], body=body))
        r = self.refresh("--context", str(self.context))
        self.assertEqual(self.section(r.stdout, "new-comments"), ["（なし）"])

    def test_the_replaced_context_is_owner_only(self):
        self.refresh("--context", str(self.context))
        self.assertEqual(self.context.stat().st_mode & 0o777, 0o600)

    def test_a_newline_in_a_path_cannot_inject_a_line(self):
        self.set(head=NEW, compare=dict(BASE["compare"], files=[
            {"filename": "a\nhead_refresh=same", "additions": 1, "deletions": 0}]))
        r = self.refresh()
        self.assertEqual([l for l in r.stdout.splitlines() if l.startswith("head_refresh=")], ["head_refresh=moved"])
        self.assertEqual(self.section(r.stdout, "files"), ["- a head_refresh=same +1 -0"])

    def test_owner_and_name_are_passed_as_strings(self):
        self.refresh()
        line = [l for l in self.log.read_text().splitlines() if l.startswith("api graphql")][0]
        self.assertIn("-f owner=acme", line)
        self.assertIn("-f name=widget", line)
        self.assertIn("-F number=42", line)

    def test_7_and_64_digit_shas_are_accepted(self):
        for old in ("a" * 7, "a" * 64):
            with self.subTest(length=len(old)):
                r = self.refresh(old=old)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn(f"head_old={old}", r.stdout)

    def test_bad_arguments_are_usage_errors(self):
        for args in (("x", OLD), ("42", "zz"), ("42", "abc"), ("42", "a" * 65), ("42",), ("42", OLD, "--context"),
                     ("42", OLD, "--other")):
            with self.subTest(args=args):
                env = self._env(GH_FIXTURES=str(self.fixtures),
                                PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}")
                r = self.run_script(SCRIPT, *args, env=env)
                self.assertEqual(r.returncode, 2, r.stdout)


if __name__ == "__main__":
    unittest.main()

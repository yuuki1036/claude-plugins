#!/usr/bin/env python3
"""`review-miss.sh` の回帰テスト（GitHub issue #872）.

会話の記録・計測の記録・git の履歴を使い捨ての場所に組み立て、CLI 越しに確かめる。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import unittest
from pathlib import Path

from test_code_review_scripts import PLUGIN, ScriptTestBase

SCRIPT = PLUGIN / "scripts" / "review-miss.sh"
BRANCH = "feat/widget"
LINE = "total = price * quantity_left"
OTHER = "quantity_left = 0  # reset"

GH_STUB = r'''#!/usr/bin/env python3
import json, os, sys

args = sys.argv[1:]
fx = json.load(open(os.environ["GH_FIXTURES"]))
if args[:2] == ["pr", "view"]:
    if args[2] != str(fx["pr"]["number"]):
        sys.exit(1)
    fields = args[args.index("--json") + 1].split(",")
    print(json.dumps({k: fx["pr"].get(k) for k in fields}))
elif args[:2] == ["api", "user"]:
    print("me")
elif args[0] == "api" and "/contents/" in args[-1]:
    path, _, ref = args[-1].split("/contents/", 1)[1].partition("?ref=")
    if ref + ":" + path not in fx.get("files", {}):
        sys.exit(1)
    sys.stdout.write(fx["files"][ref + ":" + path])
elif args[0] == "api" and "--paginate" in args:
    print(json.dumps(fx["api"].get(args[-1].split("/", 3)[-1], [])))
else:
    sys.exit(1)
'''


def ts(minute: int) -> str:
    return "2026-12-20T%02d:%02d:00.000Z" % (10 + minute // 60, minute % 60)


def text(body: str) -> dict:
    return {"type": "text", "text": body}


def use(tool_id: str, name: str, **inp) -> dict:
    return {"type": "tool_use", "id": tool_id, "name": name, "input": inp}


def result(tool_id: str, body: str) -> dict:
    return {"type": "tool_result", "tool_use_id": tool_id, "content": [{"type": "text", "text": body}]}


class ReviewMissBase(ScriptTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.home = self.review_config / "home"
        self.projects = self.home / "projects" / "-work-widget"
        self.projects.mkdir(parents=True)
        self.events = self.home / "events.jsonl"
        self.events.write_text("", encoding="utf-8")
        bin_dir = self.home / "bin"
        bin_dir.mkdir()
        (bin_dir / "gh").write_text(GH_STUB, encoding="utf-8")
        (bin_dir / "gh").chmod(0o755)
        self.fixtures = {"pr": {"number": 7, "author": {"login": "me"}, "headRefName": BRANCH, "baseRefName": "trunk",
                                "createdAt": "2026-12-20T09:00:00Z", "mergedAt": None, "body": "", "url": ""}, "api": {}}
        self.env = self._env(PATH="%s:%s" % (bin_dir, os.environ["PATH"]), GH_FIXTURES=str(self.home / "gh.json"))
        self.base = self.commit({"app.py": "start = 1\n" + OTHER + "\n"}, "2026-12-20T08:00:00Z")
        self.git("branch", "trunk")
        self.head = self.commit({"app.py": "start = 1\n" + OTHER + "\n" + LINE + "\n"}, "2026-12-20T09:30:00Z")
        self.fixtures["pr"]["headRefOid"] = self.head

    # ---- 組み立て ----

    def git(self, *args: str, **extra: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, text=True,
                              env=dict(self.env, **extra)).stdout.strip()

    def commit(self, files: dict[str, str], when: str) -> str:
        for name, body in files.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(body, encoding="utf-8")
            self.git("add", name)
        self.git("commit", "-q", "-m", "change", GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
        return self.git("rev-parse", "HEAD")

    def event(self, start: int, end: int, session: str = "sess-one", skill: str = "self-review", pr: str = "local",
              agents: int = 1, **payload) -> None:
        row = {"ts": ts(end), "event": "review:completed", "plugin": "code-review:" + skill,
               "payload": dict({"pr": pr, "plugin_version": "2.0.0",
                                "tokens": {"session": session, "first_ts": ts(start), "sub_agents": agents}}, **payload)}
        with self.events.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")

    def session(self, rows: list[tuple[int, str, list[dict]]], name: str = "sess-one", branch: str = BRANCH) -> Path:
        path = self.projects / (name + ".jsonl")
        with path.open("a", encoding="utf-8") as fh:
            for minute, role, content in rows:
                fh.write(json.dumps({"type": role, "timestamp": ts(minute), "gitBranch": branch,
                                     "message": {"content": content}}) + "\n")
        return path

    def agent(self, agent_id: str, tool_use: str, content: list[list[dict]], name: str = "sess-one",
              parent: str | None = None) -> None:
        d = self.projects / name / "subagents"
        d.mkdir(parents=True, exist_ok=True)
        with (d / ("agent-%s.jsonl" % agent_id)).open("w", encoding="utf-8") as fh:
            for i, blocks in enumerate(content):
                role = "user" if blocks[0]["type"] == "tool_result" else "assistant"
                fh.write(json.dumps({"type": role, "timestamp": ts(5 + i), "message": {"content": blocks}}) + "\n")
        meta = {"toolUseId": tool_use, "description": "係"}
        if parent:
            meta["parentAgentId"] = parent
        (d / ("agent-%s.meta.json" % agent_id)).write_text(json.dumps(meta), encoding="utf-8")

    def launch(self, minute: int = 5, tool_id: str = "t1", name: str = "sess-one") -> None:
        self.session([(minute, "assistant", [use(tool_id, "Agent", description="組み込み",
                                                 prompt="/x/references/prompts/builtin-review.md を Read して従う")])], name)

    def call(self, *args: str):
        (self.home / "gh.json").write_text(json.dumps(self.fixtures), encoding="utf-8")
        return self.run_script(SCRIPT, *args, env=self.env)

    def trace(self, *args: str) -> dict:
        res = self.call("trace", "--events", str(self.events), "--projects-dir", str(self.home / "projects"),
                        "--default-branch", "trunk", *args)
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def trace_line(self, *extra: str) -> dict:
        return self.trace("--pr", "7", "--line", "app.py:3@" + self.head, *extra)


class TraceTest(ReviewMissBase):
    def read_by_agent(self, body: str) -> None:
        self.launch()
        self.agent("aaaaaaaa1", "t1", [[text("起動")]])
        self.agent("bbbbbbbb2", "none", [[use("r1", "Read", file_path="/w/app.py")], [result("r1", body)]],
                   parent="aaaaaaaa1")

    def test_opened_line_in_reviewed_diff_needs_reading(self) -> None:
        """#804 の型: 差分にあり、2 段目の実行役が行を開いている."""
        self.event(1, 30, reviewed_tree=self.git("rev-parse", self.head + "^{tree}"), agents=2)
        self.read_by_agent("1\tstart = 1\n3\t" + LINE)
        out = self.trace_line()
        self.assertEqual(out["verdict"]["category"], "needs-reading")
        [r] = out["rounds"]
        self.assertEqual(r["coverage"], "full")
        self.assertEqual(r["targets"][0]["scope"]["state"], "in-diff")
        self.assertEqual(r["targets"][0]["opened"]["by_agents"], "yes")
        self.assertEqual([d["agent"] for d in r["targets"][0]["opened"]["displayed"]], ["bbbbbbbb"])
        self.assertEqual(r["agents"][0]["prompts"], ["builtin-review"])
        self.assertEqual(r["agents"][1]["parent"], "aaaaaaaa1")

    def test_related_line_nobody_opened(self) -> None:
        """#702 の型: 該当の行は開いたが、要る別の行は誰も開いていない."""
        self.event(1, 30, agents=2)
        self.read_by_agent("3\t" + LINE)
        out = self.trace_line("--related", "app.py:2@" + self.head)
        opened = out["rounds"][0]["related"][0]["opened"]
        self.assertEqual((opened["by_agents"], opened["file_only"]), ("no", ["bbbbbbbb"]))

    def test_missing_agent_record_is_unknown_not_unopened(self) -> None:
        self.event(1, 30, agents=3)
        self.read_by_agent("3\t" + LINE)
        out = self.trace_line("--related", "app.py:2@" + self.head)
        self.assertEqual(out["rounds"][0]["coverage"], "partial")
        self.assertEqual(out["rounds"][0]["related"][0]["opened"]["by_agents"], "unknown")

    def test_default_event_log_with_broken_rows(self) -> None:
        """`--events` を省いた回は repo の記録を読み、壊れた行・別のイベント・別のプラグインの行を飛ばす."""
        self.event(1, 30, duration_min=0)
        row = json.loads(self.events.read_text(encoding="utf-8"))
        del row["payload"]["tokens"]["first_ts"]
        rows = ["review:completed {", json.dumps(["review:completed"]), json.dumps(dict(row, event="commit", note="review:completed")),
                json.dumps(dict(row, plugin="other:review")), json.dumps(row)]
        log = self.root / ".claude" / "events.jsonl"
        log.parent.mkdir()
        log.write_text("\n".join(rows) + "\n", encoding="utf-8")
        said = {"type": "user", "timestamp": ts(3), "gitBranch": BRANCH, "message": {"content": "app.py は後で直す"}}
        shown = {"type": "user", "timestamp": ts(4), "gitBranch": BRANCH, "message": {"content": [
            {"type": "tool_result", "tool_use_id": "m1", "content": "3\t" + LINE}]}}
        path = self.session([(2, "assistant", [use("m1", "Read", file_path="/w/app.py")])])
        with path.open("a", encoding="utf-8") as fh:
            fh.write("{\n" + json.dumps(said) + "\n" + json.dumps(shown) + "\n")
        res = self.call("trace", "--projects-dir", str(self.home / "projects"), "--default-branch", "trunk",
                        "--pr", "7", "--line", "app.py:3@" + self.head, "--before", "2026-12-20T12:00:00")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        [r] = out["rounds"]
        self.assertEqual(r["start"][:16], "2026-12-20T09:30")  # 所要が 0 の回は 60 分とみなす
        self.assertEqual(len(r["targets"][0]["opened"]["main"]), 1)
        self.assertEqual([m["text"] for m in out["mentions"]], ["app.py は後で直す"])

    def test_a_subdirectory_reads_the_log_and_the_files_of_the_root(self) -> None:
        # LINE は、レビューの時点では別のファイルにあった行
        moved_from = self.commit({"app.py": "start = 1\n", "old.py": LINE + "\n"}, "2026-12-20T09:40:00Z")
        self.event(1, 30, reviewed_tree=self.git("rev-parse", moved_from + "^{tree}"))
        self.session([(3, "assistant", [text("始める")])])
        args = ("trace", "--projects-dir", str(self.home / "projects"), "--default-branch", "trunk",
                "--pr", "7", "--line", "app.py:3@" + self.head)
        sub = self.root / "sub"
        (self.root / ".claude").mkdir()
        sub.mkdir()
        (self.root / ".claude" / "events.jsonl").write_text(self.events.read_text(encoding="utf-8"), encoding="utf-8")
        outs = []
        self.call(*args)    # gh の stub が読むファイルを作る
        for cwd in (self.root, sub):
            res = subprocess.run(["bash", str(SCRIPT), *args], cwd=cwd, capture_output=True, text=True, env=self.env,
                                 timeout=60)
            self.assertEqual(res.returncode, 0, res.stderr)
            outs.append(json.loads(res.stdout))
        self.assertIn("別のファイルに同じ行がある", outs[0]["rounds"][0]["targets"][0]["scope"]["basis"])
        self.assertEqual(outs[1], outs[0])

    def test_main_display_is_not_counted_as_agent(self) -> None:
        self.event(1, 30)
        self.session([(3, "assistant", [use("m1", "Read", file_path="/w/app.py")]), (3, "user", [result("m1", "3\t" + LINE)])])
        self.launch()
        self.agent("aaaaaaaa1", "t1", [[text("なし")]])
        opened = self.trace_line()["rounds"][0]["targets"][0]["opened"]
        self.assertEqual(opened["by_agents"], "no")
        self.assertEqual(len(opened["main"]), 1)

    def test_known_issue_is_listed_first(self) -> None:
        """#848 の型: 前からある行で、レポートの「既存の問題」に載っている."""
        self.event(1, 30, reviewed_tree=self.git("rev-parse", self.head + "^{tree}"))
        self.launch()
        self.agent("aaaaaaaa1", "t1", [[text("- app.py の別の件")]])
        self.session([(28, "assistant", [text("### 指摘\n- app.py:1 別の件\n### 🗂 既存の問題\n- app.py:2 リセットが漏れる")])])
        out = self.trace("--pr", "7", "--line", "app.py:2@" + self.head)
        self.assertEqual(out["rounds"][0]["targets"][0]["scope"]["state"], "pre-existing")
        first = out["mentions"][0]
        self.assertEqual((first["known"], first["text"]), (True, "- app.py:2 リセットが漏れる"))
        self.assertEqual([m["known"] for m in out["mentions"][1:]].count(True), 0)
        self.assertEqual(out["mentions_total"], len(out["mentions"]))

    def test_out_of_scope_section_of_pr_body_is_known(self) -> None:
        self.fixtures["pr"]["body"] = "## 対象外\n- app.py のリセット"
        self.event(1, 30)
        self.session([(3, "assistant", [text("始める")])])
        self.assertEqual(self.trace_line()["mentions"][0]["where"], "PR の本文")
        self.assertTrue(self.trace_line()["mentions"][0]["known"])

    def test_added_line_in_displayed_diff(self) -> None:
        """tree が残っていない回は、表示された差分の + の行で決める（Read の行番号が付いた差分も読む）."""
        self.event(1, 30)
        self.read_by_agent("@@ -1 +1 @@\n12\t+" + LINE)
        scope = self.trace_line()["rounds"][0]["targets"][0]["scope"]
        self.assertEqual(scope["state"], "in-diff")
        self.assertIn("bbbbbbbb", scope["basis"])

    def test_line_written_later_is_not_asserted_without_reviewed_content(self) -> None:
        self.event(1, 30)
        self.session([(3, "assistant", [text("始める")]), (50, "assistant", [use("e1", "Edit", new_string=LINE)])])
        out = self.trace_line()
        self.assertEqual(out["rounds"][0]["targets"][0]["scope"]["state"], "unknown")
        self.assertIn("回の後", out["rounds"][0]["targets"][0]["scope"]["basis"])
        self.assertEqual(out["verdict"]["category"], "needs-reading")

    def test_absent_from_every_reviewed_tree_is_after_last_review(self) -> None:
        self.event(1, 30, reviewed_tree=self.git("rev-parse", self.base + "^{tree}"))
        self.session([(3, "assistant", [text("始める")])])
        later = self.commit({"app.py": "start = 1\n" + OTHER + "\n" + LINE + "\nlate = total + 1\n"}, "2026-12-20T11:00:00Z")
        out = self.trace("--pr", "7", "--line", "app.py:4@" + later)
        self.assertEqual(out["rounds"][0]["targets"][0]["scope"]["state"], "after-review")
        self.assertEqual(out["verdict"]["category"], "after-last-review")

    def test_line_written_before_the_round_may_have_been_fixed_already(self) -> None:
        """直して消した後の回しか無いとき、行が無いことを「後から入った」と読まない."""
        self.event(1, 30, reviewed_tree=self.git("rev-parse", self.base + "^{tree}"))
        self.session([(3, "assistant", [text("始める")])])
        out = self.trace_line()
        self.assertEqual(out["rounds"][0]["targets"][0]["scope"]["state"], "unknown")
        self.assertEqual(out["verdict"]["category"], "needs-reading")

    def test_same_text_in_another_file_is_not_an_opening(self) -> None:
        self.event(1, 30, agents=1)
        self.launch()
        self.agent("aaaaaaaa1", "t1", [[use("r1", "Read", file_path="/w/other_app.py")], [result("r1", LINE)]])
        opened = self.trace_line()["rounds"][0]["targets"][0]["opened"]
        self.assertEqual((opened["by_agents"], opened["displayed"], opened["path_unclear"][0]["agent"]), ("unknown", [], "aaaaaaaa"))

    def test_previous_round_is_not_mixed_into_the_next(self) -> None:
        """Skill を呼び直さずに続けた 2 回目は、前の回の起動まで遡らない."""
        self.event(2, 10)
        self.event(12, 30)
        self.session([(1, "assistant", [use("s1", "Skill", skill="code-review:self-review")])])
        self.launch(5, "t1")
        self.launch(15, "t2")
        self.agent("aaaaaaaa1", "t1", [[text("1 回目")]])
        self.agent("cccccccc3", "t2", [[text("2 回目")]])
        self.assertEqual([[a["id"] for a in r["agents"]] for r in self.trace_line()["rounds"]], [["aaaaaaaa1"], ["cccccccc3"]])

    def test_commit_missing_locally_is_read_from_github(self) -> None:
        sha = "e" * 40
        self.fixtures["files"] = {sha + ":app.py": "start = 1\nremote_only = 2\n"}
        self.event(1, 30)
        self.session([(3, "assistant", [text("始める")])])
        self.assertEqual(self.trace("--pr", "7", "--line", "app.py:2@" + sha)["targets"][0]["text"], "remote_only = 2")

    def test_headings_of_the_report(self) -> None:
        self.event(1, 30)
        self.session([(28, "assistant", [text("### 🔁 報告閾値を割った指摘（参考・人間が覆せる）\n- app.py:1 閾値\n"
                                              "### ✏️ コメント推敲（severity 対象外・全件適用する）\n- app.py:2 推敲")])])
        got = {m["text"]: m["known"] for m in self.trace_line()["mentions"]}
        self.assertEqual(got, {"- app.py:1 閾値": True, "- app.py:2 推敲": False})

    def test_one_round_without_record_blocks_after_last_review(self) -> None:
        tree = self.git("rev-parse", self.base + "^{tree}")
        self.event(1, 30, reviewed_tree=tree, skill="review", pr="7", session="gone")
        self.event(31, 40, reviewed_tree=tree)
        self.session([(33, "assistant", [text("始める")])])
        self.assertEqual(self.trace_line()["verdict"]["category"], "needs-reading")

    def test_duplicate_line_is_not_called_pre_existing(self) -> None:
        """同じ文字列の行が起点にもあり、対象の版で増えている."""
        twice = self.commit({"app.py": "start = 1\n" + OTHER + "\n" + LINE + "\n" + OTHER + "\n"}, "2026-12-20T09:40:00Z")
        self.event(1, 30)
        self.session([(3, "assistant", [text("始める")])])
        target = self.trace("--pr", "7", "--line", "app.py:4@" + twice)["rounds"][0]["targets"][0]
        self.assertEqual((target["scope"]["state"], target["ambiguous"], target["count"]), ("unknown", True, 2))

    def test_line_in_base_is_pre_existing_without_reviewed_content(self) -> None:
        self.event(1, 30)
        self.session([(3, "assistant", [text("始める")])])
        out = self.trace("--pr", "7", "--line", "app.py:2@" + self.head)
        self.assertEqual(out["rounds"][0]["targets"][0]["scope"]["state"], "pre-existing")

    def test_diff_base_just_before_the_measured_window_is_used(self) -> None:
        """起点は計測の始点より前に出ることがある。既定ブランチが先に進んでいても、その回の起点で比べる."""
        self.git("branch", "-f", "trunk", self.head)
        self.event(10, 30, reviewed_tree=self.git("rev-parse", self.head + "^{tree}"))
        self.session([(5, "assistant", [use("s1", "Skill", skill="code-review:self-review")]),
                      (6, "assistant", [use("b1", "Bash", command="triage")]), (6, "user", [result("b1", "diff_base=" + self.base)]),
                      (12, "assistant", [text("始める")])])
        self.assertEqual(self.trace_line()["rounds"][0]["targets"][0]["scope"]["state"], "in-diff")

    def test_rounds_of_other_branches_are_not_mixed(self) -> None:
        self.event(1, 30)
        self.session([(3, "assistant", [text("始める")])])
        self.event(1, 30, session="sess-two")
        self.session([(3, "assistant", [text("main の本文に " + BRANCH + " が出る")])], "sess-two", branch="feat/other")
        self.assertEqual([r["session"] for r in self.trace_line()["rounds"]], ["sess-one"])

    def test_rounds_after_merge_and_long_before_pr_are_excluded(self) -> None:
        self.fixtures["pr"].update(createdAt="2027-01-10T00:00:00Z")
        self.event(1, 30)
        self.session([(3, "assistant", [text("始める")])])
        self.assertEqual(self.trace_line()["rounds"], [])
        self.fixtures["pr"].update(createdAt="2026-12-20T09:00:00Z", mergedAt="2026-12-20T10:10:00Z")
        self.assertEqual(self.trace_line()["rounds"], [])

    def test_no_round_is_undetermined(self) -> None:
        out = self.trace_line()
        self.assertEqual((out["verdict"]["category"], out["rounds"]), ("undetermined", []))

    def test_lost_transcript_is_undetermined_and_says_so(self) -> None:
        self.event(1, 30, session="gone")
        self.assertIn("1 回は会話の記録が無く", self.trace_line()["verdict"]["reason"])
        out = self.trace("--session", "gone", "--line", "app.py:3@" + self.head)
        self.assertEqual(out["verdict"]["category"], "undetermined")
        self.assertEqual((out["rounds"][0]["coverage"], "targets" in out["rounds"][0]), ("none", False))

    def test_broken_rows_are_skipped(self) -> None:
        with self.events.open("a", encoding="utf-8") as fh:
            fh.write('broken\n[1]\n{"event":"review:completed","plugin":"code-review:self-review","ts":"x","payload":{}}\n')
        self.event(1, 30)
        self.session([(3, "assistant", [text("始める")])])
        with (self.projects / "sess-one.jsonl").open("a", encoding="utf-8") as fh:
            fh.write("broken\n")
        self.assertEqual(len(self.trace_line()["rounds"]), 1)

    def test_review_round_compares_with_the_pr_head_in_the_transcript(self) -> None:
        self.event(1, 30, skill="review", pr="7", review_mode="emergency",
                   recall_skeptic={"fired": False, "skip_reason": "emergency"})
        self.launch()
        self.agent("aaaaaaaa1", "t1", [[use("r1", "Read", file_path="/w/app.py")], [result("r1", LINE)]])
        self.session([(2, "assistant", [use("b1", "Bash", command="gh pr view")]),
                      (2, "user", [result("b1", '{"headRefOid": "%s"}' % self.head)])])
        [r] = self.trace_line()["rounds"]
        self.assertEqual((r["match"], r["mode"], r["not_launched"]), ("PR 番号", "emergency", {"recall_skeptic": "emergency"}))
        self.assertEqual(r["targets"][0]["scope"]["state"], "in-diff")
        self.assertIn("PR の head", r["targets"][0]["scope"]["basis"])

    def review_with_head(self, line: str) -> dict:
        self.event(1, 30, skill="review", pr="7")
        self.session([(2, "assistant", [use("b1", "Bash", command="gh pr view")]),
                      (2, "user", [result("b1", '{"headRefOid": "%s"}' % self.head)])])
        return self.trace("--pr", "7", "--line", line + self.head)["rounds"][0]["targets"][0]["scope"]

    def test_review_round_starts_from_the_branch_point(self) -> None:
        """分岐の後に base が行を消していても、PR が触っていない行は前からあった行."""
        self.git("checkout", "-q", "trunk")
        self.commit({"app.py": "start = 1\n"}, "2026-12-20T09:45:00Z")
        self.git("checkout", "-q", "-")
        self.assertEqual(self.review_with_head("app.py:2@")["state"], "pre-existing")

    def test_unknown_base_branch_is_not_replaced_with_the_default(self) -> None:
        self.fixtures["pr"]["baseRefName"] = "feat/parent"
        scope = self.review_with_head("app.py:3@")
        self.assertEqual(scope["state"], "unknown")
        self.assertIn("起点を読めない", scope["basis"])

    def scope_of(self, *args: str) -> dict:
        return self.trace("--pr", "7", *args)["rounds"][0]["targets"][0]["scope"]

    def tree(self, commit: str) -> str:
        return self.git("rev-parse", commit + "^{tree}")

    def started(self) -> None:
        self.session([(3, "assistant", [text("始める")])])

    def test_untracked_file_is_not_called_later(self) -> None:
        """未追跡のファイルは reviewed_tree に無く、コミットの時刻はいつも回の後になる."""
        self.event(1, 30, reviewed_tree=self.tree(self.head))
        self.started()
        new = self.commit({"new.py": "fresh = 1\n"}, "2026-12-20T11:00:00Z")
        scope = self.scope_of("--line", "new.py:1@" + new)
        self.assertEqual(scope["state"], "unknown")
        self.assertIn("未追跡", scope["basis"])

    def test_line_written_in_the_session_before_the_end_is_not_called_later(self) -> None:
        self.event(1, 30, reviewed_tree=self.tree(self.head))
        self.session([(3, "assistant", [use("e1", "Edit", new_string="late = 1")])])
        later = self.commit({"app.py": "start = 1\nlate = 1\n"}, "2026-12-20T11:00:00Z")
        self.assertEqual(self.scope_of("--line", "app.py:2@" + later)["state"], "unknown")

    def test_delta_round_separates_lines_outside_the_delta(self) -> None:
        late = self.commit({"app.py": "start = 1\n" + OTHER + "\n" + LINE + "\nlate = 1\n"}, "2026-12-20T09:50:00Z")
        self.event(1, 30, reviewed_tree=self.tree(late), review_scope={"schema": 1, "mode": "delta"})
        shown = "diff_base=%s\nsince_tree=%s" % (self.base, self.tree(self.head))
        self.session([(2, "assistant", [use("b1", "Bash", command="triage")]), (2, "user", [result("b1", shown)])])
        self.assertEqual([self.scope_of("--line", "app.py:%d@%s" % (n, late))["state"] for n in (2, 3, 4)],
                         ["pre-existing", "outside-delta", "in-diff"])

    def test_delta_round_without_its_start_is_unknown(self) -> None:
        self.event(1, 30, reviewed_tree=self.tree(self.head), review_scope={"schema": 1, "mode": "delta"})
        self.started()
        self.assertEqual(self.scope_of("--line", "app.py:3@" + self.head)["state"], "unknown")

    def test_rounds_and_mentions_after_the_finding_are_left_out(self) -> None:
        self.event(1, 10)
        self.event(31, 40)
        self.session([(3, "assistant", [text("- app.py 前")]), (35, "assistant", [text("## 既存の問題\n- app.py 後")])])
        out = self.trace_line("--before", ts(20))
        self.assertEqual((len(out["rounds"]), [m["text"] for m in out["mentions"]]), (1, ["- app.py 前"]))
        self.assertEqual(len(self.trace_line()["rounds"]), 2)

    def test_self_review_without_diff_base_starts_from_the_branch_point(self) -> None:
        self.git("checkout", "-q", "trunk")
        self.commit({"app.py": "start = 1\n"}, "2026-12-20T09:45:00Z")
        self.git("checkout", "-q", "-")
        self.event(1, 30, reviewed_tree=self.tree(self.head))
        self.started()
        self.assertEqual([self.scope_of("--line", "app.py:%d@%s" % (n, self.head))["state"] for n in (2, 3)],
                         ["pre-existing", "in-diff"])

    def test_renamed_file_keeps_its_lines_pre_existing(self) -> None:
        self.git("branch", "-f", "trunk", self.head)
        self.git("mv", "app.py", "moved.py")
        moved = self.commit({"moved.py": "start = 1\n" + OTHER + "\n" + LINE + "\nadded = 1\n"}, "2026-12-20T09:50:00Z")
        self.fixtures["pr"]["headRefOid"] = moved
        self.event(1, 30, reviewed_tree=self.tree(moved))
        self.started()
        self.assertEqual([self.scope_of("--line", "moved.py:%d@%s" % (n, moved))["state"] for n in (3, 4)],
                         ["pre-existing", "in-diff"])

    def test_added_line_of_another_file_is_not_in_diff(self) -> None:
        self.event(1, 30)
        self.launch()
        diff = "diff --git a/b.py b/b.py\n--- a/b.py\n+++ b/b.py\n@@ -1 +1 @@\n+" + OTHER
        self.agent("aaaaaaaa1", "t1", [[use("r1", "Bash", command="git diff -- app.py b.py")], [result("r1", diff)]])
        [r] = self.trace("--pr", "7", "--line", "app.py:2@" + self.head)["rounds"]
        self.assertEqual(r["targets"][0]["scope"]["state"], "pre-existing")
        self.assertEqual((r["targets"][0]["opened"]["by_agents"], r["targets"][0]["opened"]["file_only"]), ("no", ["aaaaaaaa"]))

    def test_added_line_that_starts_with_plus_signs(self) -> None:
        self.event(1, 30)
        self.launch()
        self.agent("aaaaaaaa1", "t1", [[use("r1", "Bash", command="git diff")],
                                       [result("r1", "diff --git a/app.py b/app.py\n+++ b/app.py\n+++counter;")]])
        self.assertEqual(self.scope_of("--text", "app.py::++counter;")["state"], "in-diff")

    def test_opened_by_each_kind_of_display(self) -> None:
        """同じ文字列でも、どのファイルの行かで答えが変わる."""
        self.commit({"docs/app.py": "x = 1\n"}, "2026-12-20T09:40:00Z")
        diff = "diff --git a/%s b/%s\n+++ b/%s\n " + LINE
        cases = [
            (use("r1", "Grep", pattern="total", path="/w/app.py"), "3:" + LINE, "yes"),
            (use("r1", "Grep", pattern="total", path="/w"), "app.py:3:" + LINE, "yes"),
            (use("r1", "Grep", pattern="total", path="/w"), "docs/app.py:3:" + LINE, "no"),
            (use("r1", "Read", file_path="/w/docs/app.py"), "3\t" + LINE, "unknown"),
            (use("r1", "Bash", command="git diff"), diff % ("app.py", "app.py", "app.py"), "yes"),
            (use("r1", "Bash", command="git diff"), diff % ("b.py", "b.py", "b.py"), "no"),
            (use("r1", "Bash", command="git diff -- b.py; cat app.py"),
             "diff --git a/b.py b/b.py\n+++ b/b.py\n@@ -1,2 +1,2 @@\n x\n-y\n+z\n" + LINE, "yes"),
            (use("r1", "Read", file_path="/w/app.py"), "3\t" + LINE + "_total", "no"),
            (use("r1", "Read", file_path="/w/app.py"), "3\told " + LINE, "unknown"),
            (use("r1", "Bash", command="grep -n total app.py"), "3:" + LINE, "yes"),
            (use("r1", "Bash", command="grep -r total ."), "b.py:" + LINE, "no"),
        ]
        self.event(1, 30)
        self.launch()
        for call, body, want in cases:
            with self.subTest(body=body, call=call["input"]):
                self.agent("aaaaaaaa1", "t1", [[call], [result("r1", body)]])
                self.assertEqual(self.trace_line()["rounds"][0]["targets"][0]["opened"]["by_agents"], want)

    def test_files_loaded_automatically_count_as_opened(self) -> None:
        self.event(1, 30)
        self.launch()
        for att in ({"type": "instructions", "files": [{"path": "/w/other.md", "content": "x"}, {"path": "/w/app.py", "content": LINE}]},
                    {"type": "edited_text_file", "filename": "/w/app.py", "snippet": LINE},
                    {"type": "nested_memory", "path": "/w/app.py", "content": {"content": LINE}}):
            with self.subTest(kind=att["type"]):
                self.agent("aaaaaaaa1", "t1", [[text("始める")]])
                with (self.projects / "sess-one" / "subagents" / "agent-aaaaaaaa1.jsonl").open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"type": "attachment", "timestamp": ts(6), "attachment": att}) + "\n")
                self.assertEqual(self.trace_line()["rounds"][0]["targets"][0]["opened"]["by_agents"], "yes")

    def test_mentions_read_every_place_people_and_agents_speak(self) -> None:
        self.event(1, 30)
        self.launch()
        self.agent("aaaaaaaa1", "t1", [[use("h1", "SubagentHandback", message="- app.py 係の報告")]])
        path = self.session([(20, "assistant", [use("q1", "AskUserQuestion", questions=[])]), (21, "user", [result("q1", "app.py は別 issue にする")])])
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "attachment", "timestamp": ts(22), "attachment": {"type": "queued_command", "prompt": "app.py は後で"}}) + "\n")
        got = {m["text"]: m["where"].split()[0] for m in self.trace_line()["mentions"]}
        self.assertEqual(got, {"- app.py 係の報告": "係", "app.py は別 issue にする": "利用者の選択", "app.py は後で": "受信"})

    def test_known_survives_repeats_bold_rows_and_fences(self) -> None:
        self.event(1, 30)
        self.session([(5, "assistant", [text("### 指摘\n- app.py:2 リセット")]),
                      (28, "assistant", [text("### 既存の問題\n**app.py:1** 太字で始まる行\n```\n# app.py のコメント\n```\n- app.py:2 リセット\n#### 詳細\n- app.py:4 小見出し\n### 指摘\n- app.py:3 別")])])
        got = {m["text"]: m["known"] for m in self.trace_line()["mentions"]}
        self.assertEqual(got, {"**app.py:1** 太字で始まる行": True, "# app.py のコメント": True, "- app.py:2 リセット": True, "- app.py:4 小見出し": True, "- app.py:3 別": False})

    def test_skill_with_the_same_ending_does_not_start_the_round(self) -> None:
        self.event(10, 30, skill="review", pr="7")
        self.session([(4, "assistant", [use("s1", "Skill", skill="design-doc:design-review")])])
        self.launch(5, "t1")
        self.launch(12, "t2")
        self.agent("aaaaaaaa1", "t1", [[text("別のスキルの係")]])
        self.agent("cccccccc3", "t2", [[text("係")]])
        self.assertEqual([a["id"] for a in self.trace_line()["rounds"][0]["agents"]], ["cccccccc3"])

    def test_head_of_another_pr_is_not_compared(self) -> None:
        self.event(1, 30, skill="review", pr="7")
        rows = [(2, "assistant", [use("b0", "Bash", command="gh pr view 5 --json headRefOid")]), (2, "user", [result("b0", '{"headRefOid": "%s"}' % self.base)]),
                (3, "assistant", [use("b1", "Bash", command="gh pr view 7 --json headRefOid")]), (3, "user", [result("b1", '{"headRefOid": "%s"}' % self.head)])]
        self.session(rows)
        self.assertEqual(self.scope_of("--line", "app.py:3@" + self.head)["state"], "in-diff")
        self.session([(4, "assistant", [use("b2", "Bash", command="cat x")]), (4, "user", [result("b2", '{"headRefOid": "%s"}' % self.base)])])
        self.assertEqual(self.scope_of("--line", "app.py:3@" + self.head)["state"], "unknown")

    def test_later_push_is_after_review_even_if_committed_earlier(self) -> None:
        """レビューが終わる前に手元でコミットし、後で push した行."""
        later = self.commit({"app.py": "start = 1\n" + OTHER + "\n" + LINE + "\nlate = 1\n"}, "2026-12-20T09:50:00Z")
        self.event(1, 30, skill="review", pr="7")
        self.session([(2, "assistant", [use("b1", "Bash", command="gh pr view")]), (2, "user", [result("b1", '{"headRefOid": "%s"}' % self.head)])])
        out = self.trace("--pr", "7", "--line", "app.py:4@" + later)
        self.assertEqual(out["verdict"]["category"], "after-last-review")

    def head_shown(self) -> None:
        self.event(1, 30, skill="review", pr="7")
        self.session([(2, "assistant", [use("b1", "Bash", command="gh pr view")]), (2, "user", [result("b1", '{"headRefOid": "%s"}' % self.head)])])

    def test_rename_after_the_review_keeps_the_reviewed_line(self) -> None:
        self.head_shown()
        self.launch()
        diff = "diff --git a/app.py b/app.py\n+++ b/app.py\n@@ -2 +2,2 @@\n " + OTHER + "\n+" + LINE
        self.agent("aaaaaaaa1", "t1", [[use("r1", "Bash", command="git diff")], [result("r1", diff)]])
        self.git("mv", "app.py", "moved.py")
        moved = self.commit({"moved.py": "start = 1\n" + OTHER + "\n" + LINE + "\n"}, "2026-12-20T11:00:00Z")
        out = self.trace("--pr", "7", "--line", "moved.py:3@" + moved, "--line", "moved.py:2@" + moved)
        self.assertEqual([t["scope"]["state"] for t in out["rounds"][0]["targets"]], ["in-diff", "pre-existing"])
        self.assertEqual([t["opened"]["by_agents"] for t in out["rounds"][0]["targets"]], ["yes", "yes"])

    def test_line_moved_to_another_file_after_the_review_is_unknown(self) -> None:
        self.head_shown()
        moved = self.commit({"part.py": LINE + "\n"}, "2026-12-20T11:00:00Z")
        scope = self.scope_of("--line", "part.py:1@" + moved)
        self.assertEqual(scope["state"], "unknown")
        self.assertIn("移動か改名", scope["basis"])

    def test_line_reformatted_after_the_review_is_unknown(self) -> None:
        later = self.commit({"app.py": "start = 1\n" + OTHER + "\ntotal = price*quantity_left\n"}, "2026-12-20T11:00:00Z")
        self.head_shown()
        self.event(31, 35, reviewed_tree=self.tree(self.head))
        self.session([(33, "assistant", [text("2 回目")])])
        out = self.trace("--pr", "7", "--line", "app.py:3@" + later)
        self.assertEqual([r["targets"][0]["scope"]["state"] for r in out["rounds"]], ["unknown", "unknown"])
        self.assertIn("書き換え", out["rounds"][0]["targets"][0]["scope"]["basis"])

    def test_displayed_diff_is_used_when_the_start_is_unreadable(self) -> None:
        self.fixtures["pr"]["baseRefName"] = "feat/parent"
        self.head_shown()
        self.launch()
        self.agent("aaaaaaaa1", "t1", [[use("r1", "Bash", command="git diff")], [result("r1", "diff --git a/app.py b/app.py\n+++ b/app.py\n+" + LINE)]])
        self.assertEqual(self.scope_of("--line", "app.py:3@" + self.head)["state"], "in-diff")

    def test_round_measured_over_the_whole_session_is_cut_at_the_previous_round(self) -> None:
        self.event(2, 10)
        self.event(12, 30, duration_min=60)
        rows = [json.loads(line) for line in self.events.read_text(encoding="utf-8").splitlines()]
        rows[1]["payload"]["tokens"].update(window="session", first_ts=ts(1))
        self.events.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        self.launch(5, "t1")
        self.launch(15, "t2")
        self.agent("aaaaaaaa1", "t1", [[text("1 回目")]])
        self.agent("cccccccc3", "t2", [[text("2 回目")]])
        self.assertEqual([[a["id"] for a in r["agents"]] for r in self.trace_line()["rounds"]], [["aaaaaaaa1"], ["cccccccc3"]])

    def test_decision_before_the_round_and_agent_reports_survive_the_limit(self) -> None:
        self.event(10, 30)
        self.launch(12)
        self.agent("aaaaaaaa1", "t1", [[text("- app.py 係の報告")]])
        self.session([(3, "user", [text("app.py は別 issue にする")]), (4, "assistant", [text("app.py 実装中")]),
                      (20, "assistant", [text("\n".join("app.py %d" % i for i in range(45)))])])
        out = self.trace_line()
        self.assertEqual((out["mentions_total"], len(out["mentions"]), out["mentions"][0]["text"]), (47, 40, "- app.py 係の報告"))

    def test_text_target_does_not_claim_pre_existing(self) -> None:
        self.event(1, 30)
        self.started()
        self.assertEqual(self.scope_of("--text", "app.py::" + OTHER)["state"], "unknown")

    def test_start_and_reviewed_version_are_in_the_output(self) -> None:
        self.head_shown()
        [r] = self.trace_line()["rounds"]
        self.assertEqual((r["base"], r["reviewed"]), (self.base, self.head))

    def test_rounds_that_cannot_be_tied_block_after_last_review(self) -> None:
        later = self.commit({"app.py": "start = 1\nlate = 1\n" + OTHER + "\n"}, "2026-12-20T11:00:00Z")
        self.event(1, 30, reviewed_tree=self.tree(self.base))
        self.started()
        self.assertEqual(self.trace("--pr", "7", "--line", "app.py:2@" + later)["verdict"]["category"], "after-last-review")
        self.event(1, 30, session="sess-two")
        self.session([(3, "assistant", [text(BRANCH + " を切る")])], "sess-two", branch="main")
        got = self.trace("--pr", "7", "--line", "app.py:2@" + later)["verdict"]
        self.assertEqual(got["category"], "needs-reading")
        self.assertIn("1 回ある", got["reason"])
        self.event(1, 30, session="gone")
        self.assertIn("1 回は会話の記録が無く", self.trace("--pr", "7", "--line", "app.py:2@" + later)["verdict"]["reason"])

    def test_missing_session_is_not_described_as_a_pr(self) -> None:
        got = self.trace("--session", "nosuch", "--line", "app.py:3@" + self.head)["verdict"]["reason"]
        self.assertIn("会話の ID", got)
        self.assertNotIn("PR", got)

    def test_broken_character_in_the_record_does_not_stop_the_output(self) -> None:
        self.event(1, 30)
        self.session([(3, "assistant", [text("app.py \ud83d x")])])
        self.assertEqual(self.trace_line()["mentions"][0]["text"], "app.py ? x")

    def test_bad_input(self) -> None:
        common = ("trace", "--events", str(self.events), "--projects-dir", str(self.home), "--pr", "7")
        for args in (("--line", "app.py:3"), ("--line", "app.py:99@" + self.head), ("--line", "none.py:1@" + self.head),
                     ("--text", "app.py"), (), ("--line", "app.py:3@" + self.head, "--before", "昨日"),
                     ("--line", "app.py:3@" + self.head, "--before", "2026-12-20")):
            with self.subTest(args=args):
                res = self.call(*common, *args)
                self.assertEqual((res.returncode, res.stdout), (2, ""))
                self.assertIn("FATAL", res.stderr)

    def test_unknown_pr_is_reported(self) -> None:
        self.assertEqual(self.call("trace", "--pr", "8", "--line", "app.py:3@" + self.head).returncode, 4)


class CandidatesTest(ReviewMissBase):
    def comment(self, cid: int, who: str, minute: int, **extra) -> dict:
        return dict({"id": cid, "user": {"login": who}, "created_at": ts(minute), "submitted_at": ts(minute),
                     "body": "指摘 %d" % cid, "path": "app.py", "line": 9, "original_line": 3,
                     "original_commit_id": self.head, "commit_id": "f" * 40}, **extra)

    def run_candidates(self) -> dict:
        res = self.call("candidates", "--pr", "7", "--events", str(self.events), "--projects-dir", str(self.home / "projects"))
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def test_only_others_comments_after_my_first_review(self) -> None:
        self.event(1, 30, skill="review", pr="7")
        self.event(1, 5, skill="review", pr="70")
        self.fixtures["api"] = {
            "pulls/7/comments": [self.comment(1, "bob", 40), self.comment(2, "me", 41), self.comment(3, "bob", 20),
                                 self.comment(4, "bob", 42, in_reply_to_id=1)],
            "pulls/7/reviews": [self.comment(5, "amy", 43, body=""), self.comment(6, "amy", 44)],
            "issues/7/comments": [self.comment(7, "bot", 45)]}
        got = self.run_candidates()
        self.assertEqual([(c["id"], c["kind"]) for c in got["candidates"]], [(1, "line"), (6, "review"), (7, "issue")])
        self.assertEqual((got["candidates"][0]["line"], got["candidates"][0]["commit"]), (3, self.head))

    def test_line_and_commit_come_from_the_same_version(self) -> None:
        self.event(1, 30, skill="review", pr="7")
        self.fixtures["api"] = {"pulls/7/comments": [
            self.comment(1, "bob", 40), self.comment(2, "bob", 41, original_line=None), self.comment(3, "bob", 42, side="LEFT"),
            self.comment(4, "bob", 43, line=None, original_line=None)]}
        self.assertEqual([(c["line"], c["commit"]) for c in self.run_candidates()["candidates"]],
                         [(3, self.head), (9, "f" * 40), (None, self.head), (None, self.head)])

    def test_my_own_pr_uses_self_review_rounds(self) -> None:
        self.event(1, 30)
        self.session([(3, "assistant", [text("始める")])])
        self.fixtures["api"] = {"pulls/7/comments": [self.comment(1, "bob", 40)]}
        self.assertEqual([c["id"] for c in self.run_candidates()["candidates"]], [1])
        self.fixtures["pr"]["author"] = {"login": "bob"}
        self.assertEqual(self.run_candidates()["rounds"], [])

    def test_no_round_returns_no_candidate(self) -> None:
        self.fixtures["api"] = {"pulls/7/comments": [self.comment(1, "bob", 40)]}
        got = self.run_candidates()
        self.assertEqual((got["rounds"], got["candidates"]), ([], []))

    def test_later_comment_goes_through_to_the_reading_step(self) -> None:
        """受け入れ条件: 後から付いた指摘 1 件で、回の特定から区分の手前まで通る."""
        self.event(1, 30, skill="review", pr="7")
        self.launch()
        self.agent("aaaaaaaa1", "t1", [[use("r1", "Read", file_path="/w/app.py")], [result("r1", LINE)]])
        self.session([(2, "assistant", [text("HEAD SHA: " + self.head)])])
        self.fixtures["api"] = {"pulls/7/comments": [self.comment(1, "bob", 40)]}
        [c] = self.run_candidates()["candidates"]
        out = self.trace("--pr", "7", "--line", "%s:%d@%s" % (c["path"], c["line"], c["commit"]))
        self.assertEqual(out["verdict"]["category"], "needs-reading")
        self.assertEqual(out["rounds"][0]["targets"][0]["opened"]["by_agents"], "yes")


class DraftTest(ReviewMissBase):
    GOOD = {"category": "not-opened", "skill": "self-review", "roles": ["builtin-review"], "evidence": ["line-not-displayed"],
            "found_by": "user", "plugin_version": "2.0.0", "cc_version": None, "title": "離れた場所の同じ名前を見ない",
            "pattern": "最上位の変数を足す変更で、離れた所にある同じ名前の代入と衝突する",
            "suggestion": "足した変数の名前を、同じファイルの全体で引く段を置く"}
    FINDING = "`quantity_left` が 0 に戻るので合計がいつも消えてしまいます。calcTotal も同じです。"

    def draft(self, finding: str = FINDING, trace=None, **change):
        data = {k: v for k, v in dict(self.GOOD, **change).items() if v != "DROP"}
        if trace is None:
            trace = {"branch": BRANCH, "targets": [{"path": "billing/invoice.py", "text": LINE}], "related": []}
        for name, body in (("in.json", json.dumps(data)), ("trace.json", json.dumps(trace)), ("finding.txt", finding)):
            (self.home / name).write_text(body, encoding="utf-8")
        return self.draft_files()

    def draft_files(self):
        return self.call("draft", "--input", str(self.home / "in.json"), "--trace", str(self.home / "trace.json"),
                         "--finding", str(self.home / "finding.txt"))

    def test_draft_has_only_fixed_values_and_generic_words(self) -> None:
        res = self.draft()
        self.assertEqual(res.returncode, 0, res.stderr)
        for want in ("タイトル: 離れた場所の同じ名前を見ない", "## 原因の区分\n必要な文書やコードを開かない", "- 種類: self-review",
                     "- 関わる係: 組み込みの /code-review", "code-review 2.0.0 / Claude Code 不明"):
            self.assertIn(want, res.stdout)
        for secret in (self.root.name, BRANCH, "invoice", "billing", "quantity_left", "calcTotal", LINE, "合計がいつも"):
            self.assertNotIn(secret, res.stdout)

    def test_secret_words_are_refused(self) -> None:
        self.git("remote", "add", "origin", "git@github.com:acme-corp/widget-shop.git")
        for bad in (self.root.name, "widget-shop", "ACME-Corp", BRANCH, "billing の処理", "invoice の行", "quantity_left を戻す",
                    "calcTotal も", "total=price*quantity", "戻るので合計がいつも消えてしまいます", "TEAM-12 の件", "#345 の件",
                    "helper.py の件", "`x` の件", "/Users/a/b の件", "https://example.com", "a@example.com", "commit 1a2b3c4d5",
                    "TEAM-12の件", "修正1a2b3c4d5で入った", "helper.pyの件", "calcTotalが戻る", "場所は/Users/a/b"):
            for key in ("title", "pattern", "suggestion"):
                with self.subTest(bad=bad, key=key):
                    res = self.draft(**{key: "これは " + bad})
                    self.assertEqual((res.returncode, res.stdout), (3, ""))
                    self.assertNotIn(bad, res.stderr)

    def test_shapes_and_single_word_names_are_refused(self) -> None:
        for bad in ("Price の計算", "Billing.vue の件", "src/orders の件", "team-123 の件", "PR 345 の件", "issue 12の件"):
            with self.subTest(bad=bad):
                res = self.draft(pattern=bad)
                self.assertEqual(res.returncode, 3)
                self.assertIn("pattern: ", res.stderr)
                self.assertNotIn("title: ", res.stderr)

    def test_generic_words_pass(self) -> None:
        for good in ("UTF-8 の文字が壊れる変更", "hooks の登録を変える変更", "main の取り込み", "PR 2 本に分けた変更", "return の前"):
            with self.subTest(good=good):
                res = self.draft(trace={"targets": [{"path": "hooks/main.py", "text": "return None"}]}, pattern=good)
                self.assertEqual(res.returncode, 0, res.stderr)

    def test_name_before_a_double_extension_is_refused(self) -> None:
        trace = {"targets": [{"path": "src/InvoiceForm.test.tsx", "text": "x = 1"}]}
        self.assertEqual(self.draft(trace=trace, pattern="InvoiceForm の表示を変える変更").returncode, 3)

    def test_part_of_the_branch_name_is_reported(self) -> None:
        res = self.draft(trace={"branch": "feat/payroll-tax", "targets": [{"path": "src/a.py", "text": "x = 1"}]}, pattern="payroll の計算を変える")
        self.assertEqual(res.returncode, 0)
        self.assertIn("英字の語が 1 個", res.stderr)

    def test_words_shared_with_the_finding_are_reported(self) -> None:
        res = self.draft(finding="Payroll の計算が違います。", pattern="payroll を触る変更")
        self.assertEqual(res.returncode, 0)
        self.assertIn("英字の語が 1 個", res.stderr)

    def test_empty_or_malformed_material_is_refused(self) -> None:
        for change in ({"finding": " \n"}, {"trace": {}}, {"trace": []}, {"trace": {"targets": []}}, {"trace": {"targets": [{"path": "a.py"}]}},
                       {"roles": [{}]}, {"category": ["dropped"]}):
            with self.subTest(change=change):
                res = self.draft(**change)
                self.assertEqual((res.returncode, res.stdout), (2, ""))
                self.assertIn("FATAL", res.stderr)
        self.draft()
        (self.home / "in.json").write_text("[]", encoding="utf-8")
        self.assertEqual(self.draft_files().returncode, 2)

    def test_short_repository_and_owner_names_are_refused(self) -> None:
        self.git("remote", "add", "origin", "git@github.com:abc/crm.git")
        for bad in ("crm の変更", "abcの変更"):
            with self.subTest(bad=bad):
                self.assertEqual(self.draft(title=bad).returncode, 3)

    def test_identifier_followed_by_japanese_in_the_finding(self) -> None:
        res = self.draft(finding="calcSumも同じです。`row_idを`見る", title="calcSum が戻る")
        self.assertEqual(res.returncode, 3)
        self.assertEqual(self.draft(finding="calcSumも同じです。`rowsを`見る", title="rows が戻る").returncode, 3)

    def test_short_words_are_reported_as_unchecked(self) -> None:
        self.assertEqual(self.draft().stderr, "")
        res = self.draft(finding="`ab` と `cd` が逆です。")
        self.assertEqual(res.returncode, 0)
        self.assertIn("語 2 個は照合していない", res.stderr)

    def test_merged_candidates_are_all_checked(self) -> None:
        self.draft(title="payroll の処理")
        trace, finding = self.home / "trace2.json", self.home / "finding2.txt"
        trace.write_text(json.dumps({"targets": [{"path": "payroll/run.py", "text": "x = 1"}]}), encoding="utf-8")
        finding.write_text("二件目の指摘です。", encoding="utf-8")
        one = ["--input", str(self.home / "in.json"), "--trace", str(self.home / "trace.json"), "--finding", str(self.home / "finding.txt")]
        self.assertEqual(self.call("draft", *one).returncode, 0)
        self.assertEqual(self.call("draft", *one, "--trace", str(trace), "--finding", str(finding)).returncode, 3)
        self.assertEqual(self.call("draft", *one, "--trace", str(trace)).returncode, 2)

    def test_values_outside_the_vocabulary_are_refused(self) -> None:
        for change in ({"category": "x"}, {"category": "undetermined"}, {"category": "judged-ok"}, {"roles": []}, {"roles": "other"},
                       {"evidence": ["自由な文"]}, {"found_by": "bob"}, {"skill": "design-review"}, {"plugin_version": "main"},
                       {"title": "DROP"}, {"title": " "}, {"pattern": "1 行目\n2 行目"}, {"repo": "widget"}):
            with self.subTest(change=change):
                res = self.draft(**change)
                self.assertEqual((res.returncode, res.stdout), (2, ""))

    def test_judged_ok_needs_a_second_miss(self) -> None:
        res = self.draft(category="judged-ok", evidence=["line-displayed", "missed-again"])
        self.assertEqual(res.returncode, 0, res.stderr)


class VocabularyTest(unittest.TestCase):
    """手順書と読む係のプロンプトに写した語彙が、`draft` の受け付ける値と一致する."""

    def setUp(self) -> None:
        self.script = (PLUGIN / "scripts" / "lib" / "review_miss.py").read_text(encoding="utf-8")
        self.guide = (PLUGIN / "references" / "miss-trace-guide.md").read_text(encoding="utf-8")

    def keys(self, name: str) -> list[str]:
        body = re.search(r"(?ms)^%s = \{(.*?)\}$" % name, self.script).group(1)
        return sorted(re.findall(r'"([a-z-]+)":', body))

    def test_draft_values_in_the_guide(self) -> None:
        for key, table in (("roles", "ROLES"), ("evidence", "EVIDENCE"), ("found_by", "FOUND_BY")):
            with self.subTest(key=key):
                line = re.search(r"(?m)^ +- `%s`: (.*)$" % key, self.guide).group(1)
                self.assertEqual(sorted(re.findall(r"`([a-z-]+)`", line)), self.keys(table))

    def test_categories_in_the_guide_and_the_reader(self) -> None:
        reader = (PLUGIN / "references" / "prompts" / "miss-reader.md").read_text(encoding="utf-8")
        self.assertEqual(sorted(re.findall(r"(?m)^\| [^|]*（`((?!category)[a-z-]+)`）\s*\|", self.guide)), self.keys("CATEGORIES"))
        extra = {"deferred", "already-reported"}
        self.assertEqual(sorted(set(re.findall(r"(?m)^\| `([a-z-]+)` \|", reader)) - extra), self.keys("CATEGORIES"))

    def test_scope_states_are_all_explained(self) -> None:
        states = set(re.findall(r'"state": "([a-z-]+)"', self.script)) | {"outside-delta"}
        row = next(line for line in self.guide.splitlines() if "scope.state" in line)
        self.assertEqual(sorted(re.findall(r"`([a-z-]+)` =", row)), sorted(states))


if __name__ == "__main__":
    unittest.main()

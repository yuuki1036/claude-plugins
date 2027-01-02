"""measure-interventions.py — transcript から人の介入点を数える計測の CLI テスト.

使い捨ての `projects/<slug>/<session>.jsonl` を組み立てて本物を走らせ、summary.json と events.jsonl を見る。
期待値は各テストが fixture から独立に書く（スクリプトの集計関数で期待値を作らない）。
CLI では入力を作りにくい分岐だけは `load_script()` で関数を直接呼ぶ（MarketplacePlugins / Helpers / HookCommands と
HookInjections の public_plugin のテスト）。
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import git_env

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / ".claude-plugin" / "scripts" / "measure-interventions.py"
SLUG = "-Users-someone-Projects-secret-app"
PLUGINS_SLUG = "-Users-someone-Projects-claude-plugins"
# 使い捨てのリポジトリで git commit を打つ環境。利用者のグローバル設定（署名・hooksPath）を読ませない
GIT_TEST_ENV = dict(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
                    GIT_COMMITTER_EMAIL="t@example.com", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")


def human(text, ts="2026-11-01T00:00:00Z", **kw):
    row = {"type": "user", "timestamp": ts, "origin": {"kind": "human"}, "message": {"role": "user", "content": text}}
    row.update(kw)
    return row


def assistant(*blocks, ts="2026-11-01T00:00:01Z"):
    return {"type": "assistant", "timestamp": ts, "message": {"role": "assistant", "content": list(blocks)}}


def say(text):
    return {"type": "text", "text": text}


def tool_use(name, tid, inp=None):
    return {"type": "tool_use", "id": tid, "name": name, "input": inp or {}}


def tool_result(tid, content, ts="2026-11-01T00:00:02Z", **kw):
    row = {"type": "user", "timestamp": ts,
           "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": content}]}}
    row.update(kw)
    return row


def pr_url(n):
    return f"https://github.com/o/claude-plugins/pull/{n}"


def wrap(ask, *labels):
    return tool_use("mcp__ccd_turn__wrap_up", "w", {"recap": "r", "ask": ask, "actions": [{"label": x} for x in labels]})


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "projects"
        self.out = Path(self.tmp.name) / "out"

    def write(self, rows, session="s1", slug=SLUG):
        d = self.root / slug
        d.mkdir(parents=True, exist_ok=True)
        with open(d / f"{session}.jsonl", "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write((r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)) + "\n")
        return d

    def run_script(self, *args, expect=0):
        # スクリプトは repo の git の履歴を読むので、git hook の中から回しても外の GIT_DIR を継がない
        p = subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root), "--out", str(self.out), *args],
                           capture_output=True, text=True, timeout=60, env=git_env.scrub())
        self.assertEqual(p.returncode, expect, p.stderr)
        return p

    def summary(self, *args):
        self.run_script(*args)
        return json.loads((self.out / "summary.json").read_text(encoding="utf-8"))

    def events(self):
        return [json.loads(x) for x in (self.out / "events.jsonl").read_text(encoding="utf-8").splitlines()]


class HumanDetection(Base):
    def test_only_origin_human_rows_count(self):
        self.write([
            {"type": "user", "timestamp": "2026-11-01T00:00:00Z", "promptSource": "sdk",
             "message": {"content": "eval のプロンプト"}},
            human("最初の依頼"),
            {"type": "user", "timestamp": "2026-11-01T00:01:00Z", "origin": {"kind": "peer"},
             "message": {"content": "別セッションからの連絡"}},
            {"type": "user", "timestamp": "2026-11-01T00:02:00Z", "origin": {"kind": "task-notification"},
             "message": {"content": "<task-notification>x</task-notification>"}},
        ])
        s = self.summary()
        self.assertEqual(s["human_prompts"], 1)
        self.assertEqual(s["by_kind"], {"prompt:start": 1})

    def test_session_without_human_is_counted_as_without_human(self):
        self.write([assistant(say("hi"))], session="auto")
        self.write([human("依頼")], session="manual")
        s = self.summary()
        self.assertEqual(s["sessions"], {"total": 2, "with_human": 1, "without_human": 1})

    def test_system_reminder_is_stripped_and_reminder_only_rows_skipped(self):
        self.write([
            human("<system-reminder>\nLinked sessions now\n</system-reminder>"),
            human("<system-reminder>x</system-reminder>\n本当の依頼"),
        ])
        self.run_script()
        self.assertEqual([(e["sub"], e["text"]) for e in self.events()], [("start", "本当の依頼")])

    def test_sidechain_rows_and_subagent_files_are_ignored(self):
        self.write([human("依頼"), human("subagent への指示", isSidechain=True)])
        sub = self.root / SLUG / "s1" / "subagents"
        sub.mkdir(parents=True)
        (sub / "agent-a.jsonl").write_text(json.dumps(human("agent")) + "\n", encoding="utf-8")
        self.assertEqual(self.summary()["human_prompts"], 1)

    def test_meta_rows_are_not_human(self):
        self.write([human("依頼"), human("<local-command-stdout>x</local-command-stdout>", isMeta=True)])
        self.assertEqual(self.summary()["human_prompts"], 1)

    def test_resume_is_not_counted_as_a_prompt(self):
        self.write([human("依頼"), human("I hit my usage limit while you were working, but it has reset now.")])
        s = self.summary()
        self.assertEqual(s["human_prompts"], 1)
        self.assertEqual(s["by_kind"].get("prompt:resume"), 1)

    def test_rows_other_than_user_and_assistant_are_skipped(self):
        self.write([human("作業して"), {**human("system の行"), "type": "system"}])
        self.assertEqual(self.summary()["human_prompts"], 1)

    def test_row_without_timestamp_is_outside_the_window(self):
        self.write([{k: v for k, v in human("時刻なし").items() if k != "timestamp"}, human("作業して")])
        self.run_script()
        # 窓の外でも発話の順番には数える
        self.assertEqual([(e["sub"], e["text"]) for e in self.events()], [("free", "作業して")])

    def test_non_dict_blocks_in_content_are_skipped(self):
        self.write([
            human(["plain", {"type": "text", "text": "作業して"}]),
            {"type": "assistant", "timestamp": "2026-11-01T00:00:01Z", "message": {"content": ["plain", say("x")]}},
        ])
        self.assertEqual(self.summary()["human_prompts"], 1)


class PromptKinds(Base):
    def test_start_free_reply_and_buttons(self):
        self.write([
            human("作業して", ts="2026-11-01T00:00:00Z"),
            assistant(say("やりました。"), ts="2026-11-01T00:00:10Z"),
            human("そこは違う、元に戻して", ts="2026-11-01T00:01:00Z"),
            assistant(say("戻しました。\nコミットしますか？"), ts="2026-11-01T00:01:10Z"),
            human("する", ts="2026-11-01T00:02:00Z"),
            assistant(wrap("どうしますか？", "進めて", "やめる"), ts="2026-11-01T00:02:10Z"),
            human("進めて", ts="2026-11-01T00:03:00Z"),
            assistant(wrap("次は？", "A 案", "B 案"), ts="2026-11-01T00:03:10Z"),
            human("B 案", ts="2026-11-01T00:04:00Z"),
            assistant(wrap("次は？", "A 案", "B 案"), ts="2026-11-01T00:04:10Z"),
            human("どちらでもなく C で", ts="2026-11-01T00:05:00Z"),
        ])
        self.run_script()
        self.assertEqual([e["sub"] for e in self.events()],
                         ["start", "free", "reply", "button-primary", "button-alt", "reply"])

    def test_wrap_without_ask_does_not_make_a_reply(self):
        self.write([
            human("作業して"),
            assistant(tool_use("mcp__ccd_turn__wrap_up", "w", {"recap": "done"})),
            human("次もやって"),
        ])
        self.run_script()
        self.assertEqual([e["sub"] for e in self.events()], ["start", "free"])

    def test_ask_tail_without_question_mark(self):
        self.write([human("作業して"), assistant(say("2 件あります。\n直すかどうか決めてください。")), human("直して")])
        self.run_script()
        self.assertEqual(self.events()[-1]["sub"], "reply")

    def test_button_matches_action_message(self):
        self.write([
            human("作業して"),
            assistant(tool_use("mcp__ccd_turn__wrap_up", "w", {
                "recap": "r", "ask": "どうする？",
                "actions": [{"label": "dismiss", "message": "アラートを dismiss して"}, {"label": "残す"}]})),
            human("アラートを dismiss して"),
        ])
        self.run_script()
        self.assertEqual(self.events()[-1]["sub"], "button-primary")

    def test_empty_text_block_keeps_the_previous_question(self):
        self.write([human("作業して"), assistant(say("直しますか？"), say("")), human("直して")])
        self.run_script()
        self.assertEqual(self.events()[-1]["sub"], "reply")

    def test_slash_bash_and_card(self):
        self.write([
            human("<command-message>code-review:self-review</command-message>\n<command-name>/code-review:self-review</command-name>"),
            human("<bash-input>ls</bash-input>"),
            human("このタスクをここで実行してください：「直す」"),
        ])
        self.run_script()
        self.assertEqual([e["sub"] for e in self.events()], ["slash", "bash", "card"])

    def test_forms(self):
        texts = ["次", "ok", "ｙ", "1", "1,2", "A", "n", "no", "ng", "commit push", "merged", "まだ？",
                 "<pasted_content id=\"x\">a</pasted_content>", "README も直して"]
        rows = [human("作業して")] + [human(t) for t in texts]
        self.write(rows)
        self.run_script()
        forms = [e["form"] for e in self.events()[1:]]
        self.assertEqual(forms, ["continue", "continue", "continue", "choice", "choice", "choice", "text", "text", "text",
                                 "routine", "routine", "poll", "pasted", "text"])


class Questions(Base):
    def auq(self, tid, questions, answers, ts="2026-11-01T00:00:05Z"):
        return [
            assistant(tool_use("AskUserQuestion", tid, {"questions": questions})),
            {"type": "user", "timestamp": ts, "toolUseResult": {"questions": questions, "answers": answers},
             "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": "answered"}]}},
        ]

    def test_answer_classes(self):
        marked = {"question": "Q1", "header": "方針", "options": [{"label": "A"}, {"label": "B (Recommended)"}]}
        first = {"question": "Q2", "header": "進め方", "options": [{"label": "X"}, {"label": "Y"}]}
        multi = {"question": "Q3", "header": "対象", "multiSelect": True, "options": [{"label": "m"}, {"label": "n"}]}
        rows = [human("作業して")]
        rows += self.auq("q1", [marked], {"Q1": "B (Recommended)"})
        rows += self.auq("q2", [first], {"Q2": "X"})
        rows += self.auq("q3", [first], {"Q2": "Y"})
        rows += self.auq("q4", [marked], {"Q1": "どちらでもない"})
        rows += self.auq("q5", [multi], {"Q3": ["m", "n"]})
        rows += self.auq("q6", [multi], {"Q3": "m, n"})
        rows += self.auq("q7", [first], {})
        self.write(rows)
        s = self.summary("--names")
        self.assertEqual(s["by_kind"]["question:recommended"], 2)
        self.assertEqual(s["by_kind"]["question:alternative"], 1)
        self.assertEqual(s["by_kind"]["question:free-text"], 1)
        self.assertEqual(s["by_kind"]["question:multi"], 2)
        self.assertEqual(s["by_kind"]["question:unanswered"], 1)
        self.assertEqual(s["question_headers"]["方針"], {"recommended": 1, "free-text": 1})
        self.assertIn("| 方針 | 2 | 1 | 50% |", (self.out / "summary.md").read_text(encoding="utf-8"))
        q = [e for e in self.events() if e["kind"] == "question"]
        self.assertTrue(q[0]["recommended_marked"])
        self.assertFalse(q[1]["recommended_marked"])

    def test_headers_are_hidden_without_names(self):
        rows = [human("作業して")] + self.auq("q1", [{"question": "Q", "header": "社内の画面名",
                                                         "options": [{"label": "a"}]}], {"Q": "a"})
        self.write(rows)
        s = self.summary()
        self.assertEqual(s["by_kind"]["question:recommended"], 1)
        self.assertNotIn("question_headers", s)
        self.assertNotIn("社内の画面名", (self.out / "summary.md").read_text(encoding="utf-8"))
        self.assertIn("社内の画面名", self.summary("--names")["question_headers"])

    def test_comma_answers_are_multi_only_when_multi_select_and_all_match(self):
        single = {"question": "Q1", "options": [{"label": "X"}, {"label": "Y"}]}
        multi = {"question": "Q2", "multiSelect": True, "options": [{"label": "m"}, {"label": "n"}]}
        rows = [human("作業して")]
        rows += self.auq("q1", [single], {"Q1": "X, Y"})
        rows += self.auq("q2", [multi], {"Q2": "m, zzz"})
        self.write(rows)
        self.assertEqual(self.summary()["by_kind"]["question:free-text"], 2)

    def test_options_count_and_non_dict_questions(self):
        q = {"question": "Q", "options": [{"label": "a"}, {"label": "b"}]}
        rows = [human("作業して"), assistant(tool_use("AskUserQuestion", "q", {"questions": [q]})),
                {"type": "user", "timestamp": "2026-11-01T00:00:05Z",
                 "toolUseResult": {"questions": ["壊れた行", q], "answers": {"Q": "a"}},
                 "message": {"content": [{"type": "tool_result", "tool_use_id": "q", "content": "answered"}]}}]
        self.write(rows)
        self.run_script()
        self.assertEqual([(e["qi"], e["options"]) for e in self.events() if e["kind"] == "question"], [(1, 2)])


class OtherInterventions(Base):
    def test_interrupt_reject_and_hook_block(self):
        self.write([
            human("作業して"),
            {"type": "user", "timestamp": "2026-11-01T00:00:03Z",
             "message": {"content": [{"type": "text", "text": "[Request interrupted by user]"}]}},
            {"type": "user", "timestamp": "2026-11-01T00:00:04Z",
             "message": {"content": [{"type": "text", "text": "[Request interrupted by user for tool use]"}]}},
            assistant(tool_use("Bash", "b1"), tool_use("AskUserQuestion", "a1"), tool_use("Edit", "e1"),
                      tool_use("Bash", "b2"), tool_use("Bash", "b3")),
            tool_result("b1", "The user doesn't want to proceed with this tool use. The tool use was rejected"),
            tool_result("a1", "The user doesn't want to proceed with this tool use. The tool use was rejected"),
            tool_result("e1", "PreToolUse:Edit hook error: [bash /x/.claude/plugins/cache/mp/guardrail-protect/0.8.0/"
                              "hooks/scripts/g.sh]: [guardrail-protect] だめ"),
            tool_result("b2", "PreToolUse:Bash hook error: [command hook 3]: [adr-keeper] だめ"),
            tool_result("b3", "PreToolUse:Bash hook error: [/opt/guard/deny.sh]: Error: 拒否"),
        ])
        s = self.summary()
        self.assertEqual(s["human_prompts"], 1)
        for key, n in {"interrupt:turn": 1, "interrupt:tool-use": 1, "reject:Bash": 1, "reject:AskUserQuestion": 1,
                       "hook-block:guardrail-protect": 1, "hook-block:adr-keeper": 1,
                       "hook-block:(other)": 1}.items():
            self.assertEqual(s["by_kind"].get(key), n, key)
        s = self.summary("--names")
        self.assertEqual(s["by_kind"].get("hook-block:(non-plugin)"), 1)

    def test_mcp_tool_server_is_hidden(self):
        self.write([human("作業して"), assistant(tool_use("mcp__workserver__deploy", "m1")),
                    tool_result("m1", "The user doesn't want to proceed with this tool use.")])
        self.assertEqual(self.summary()["by_kind"], {"prompt:start": 1, "reject:mcp__(server)__deploy": 1})
        self.assertIn("reject:mcp__workserver__deploy", self.summary("--names")["by_kind"])

    def test_interrupt_is_not_also_counted_as_a_prompt(self):
        self.write([human("[Request interrupted by user]")])
        self.assertEqual(self.summary()["by_kind"], {"interrupt:turn": 1})

    def test_pretooluse_without_hook_error_is_not_a_block(self):
        self.write([human("作業して"), assistant(tool_use("Bash", "b1"), tool_use("Bash", "b2")),
                    tool_result("b1", "PreToolUse:Bash 通過"),
                    tool_result("b2", "Error: hook error が出た")])
        self.assertEqual(self.summary()["by_kind"], {"prompt:start": 1})


class SkillAttribution(Base):
    def test_window_and_builtin_commands(self):
        rows = [human("作業して"), assistant(tool_use("Skill", "k", {"skill": "code-review:self-review"}))]
        rows += [human(f"直して {i}") for i in range(6)]
        rows += [human("<command-name>/clear</command-name>"), human("直して 7")]
        self.write(rows)
        self.run_script("--names")
        skills = [e["skill"] for e in self.events()]
        # 起動の後の 5 回目までが帰属。/clear は帰属を上書きしない
        self.assertEqual(skills, ["(no-skill)"] + ["code-review:self-review"] * 5 + ["(no-skill)"] * 3)
        self.assertEqual(self.summary("--names")["skill_activations"], {"code-review:self-review": 1})

    def test_slash_command_sets_the_skill(self):
        self.write([human("<command-name>/issue-workflow:start</command-name>"), human("次")])
        self.run_script()
        self.assertEqual(self.events()[-1]["skill"], "issue-workflow:start")

    def test_skill_input_on_another_tool_is_not_an_activation(self):
        self.write([human("作業して"), assistant(tool_use("Read", "r", {"skill": "code-review:self-review"})),
                    human("直して")])
        s = self.summary("--names")
        self.assertEqual(s["skill_activations"], {})
        self.assertEqual([e["skill"] for e in self.events()], ["(no-skill)"] * 2)

    def test_slash_window_counts_five_after_the_launch(self):
        rows = [human("<command-name>/issue-workflow:start</command-name>")] + [human(f"直して {i}") for i in range(6)]
        self.write(rows)
        self.run_script()
        # Skill tool と同じく、起動の後の 5 回目までが帰属（slash 自身も帰属する）
        self.assertEqual([e["skill"] for e in self.events()], ["issue-workflow:start"] * 6 + ["(no-skill)"])

    def test_skills_outside_the_marketplace_are_hidden(self):
        self.write([human("作業して"), assistant(tool_use("Skill", "k", {"skill": "work-plugin:deploy"})),
                    assistant(tool_use("Skill", "k2", {"skill": "local-skill"})), human("直して")])
        s = self.summary()
        self.assertEqual(s["skill_activations"], {"(other-skill)": 2})
        self.assertNotIn("work-plugin", (self.out / "summary.md").read_text(encoding="utf-8"))
        self.assertEqual(self.summary("--names")["skill_activations"], {"work-plugin:deploy": 1, "local-skill": 1})


class Output(Base):
    def test_project_names_hidden_and_events_private(self):
        self.write([human("作業して")])
        self.write([human("作業して"), human("直して")], session="s2", slug="-Users-someone-Projects-other")
        s = self.summary()
        self.assertEqual(sorted(s["projects"]), ["P1", "P2"])
        for name in ("summary.json", "summary.md"):
            self.assertNotIn("secret-app", (self.out / name).read_text(encoding="utf-8"))
        self.assertEqual(os.stat(self.out / "events.jsonl").st_mode & 0o777, 0o600)
        self.assertIn(SLUG, self.summary("--names")["projects"])

    def test_since_until_filter(self):
        self.write([human("古い", ts="2026-10-01T00:00:00Z"), human("新しい", ts="2026-11-02T00:00:00Z"),
                    human("後", ts="2026-11-05T00:00:00Z")])
        self.run_script("--since", "2026-11-01", "--until", "2026-11-05")
        # 窓の外の「古い」もセッション内の発話の順番には数える（「新しい」は 2 回目の発話なので free）
        self.assertEqual([(e["sub"], e["text"]) for e in self.events()], [("free", "新しい")])

    def test_since_is_inclusive_and_until_is_exclusive(self):
        self.write([human("境界の始まり", ts="2026-11-01T00:00:00Z"), human("境界の終わり", ts="2026-11-02T00:00:00Z")])
        self.run_script("--since", "2026-11-01T00:00:00Z", "--until", "2026-11-02T00:00:00Z")
        self.assertEqual([e["text"] for e in self.events()], ["境界の始まり"])

    def test_nested_out_dir_is_created_and_events_keep_non_ascii(self):
        self.write([human("作業して")])
        self.out = Path(self.tmp.name) / "a" / "b" / "out"
        self.run_script()
        self.assertIn("作業して", (self.out / "events.jsonl").read_text(encoding="utf-8"))

    def test_history_copied_into_another_file_is_counted_once(self):
        shared = [human("作業して", uuid="u1"), {**assistant(say("やりました")), "uuid": "u2"}, human("直して", uuid="u3")]
        self.write(shared, session="orig")
        self.write(shared + [human("続きも", ts="2026-11-01T00:05:00Z", uuid="u4")], session="fork")
        self.write(shared, session="orig", slug="-Users-someone-Projects-other")
        s = self.summary()
        # 複製された u1・u3 は 1 回だけ。fork の続き（u4）は複製の後ろの発話として free になる
        self.assertEqual(s["by_kind"], {"prompt:start": 1, "prompt:free": 2})
        self.assertEqual(s["sessions"]["total"], 2)

    def test_project_filter(self):
        self.write([human("a")])
        self.write([human("b")], session="s2", slug="-Users-someone-Projects-other")
        self.assertEqual(self.summary("--project", "other")["human_prompts"], 1)

    def test_broken_lines_are_counted_not_fatal(self):
        self.write(["{broken", human("作業して")])
        self.assertEqual(self.summary()["unreadable_lines"], 1)

    def test_missing_root_and_empty_root_exit_2(self):
        p = self.run_script(expect=2)
        self.assertIn("transcript の dir がありません", p.stderr)
        self.root.mkdir()
        p = self.run_script(expect=2)
        self.assertIn("1 件もありません", p.stderr)

    def test_empty_window_exits_2(self):
        self.write([human("古い", ts="2026-01-01T00:00:00Z")])
        p = self.run_script("--since", "2027-01-01", expect=2)
        self.assertIn("期間に入るセッションがありません", p.stderr)
        self.assertFalse((self.out / "summary.json").exists())
        self.run_script("--since", "2025-12-31")

    def test_out_inside_a_git_worktree_is_refused(self):
        self.write([human("作業して")])
        repo = Path(self.tmp.name) / "repo"
        (repo / ".git").mkdir(parents=True)
        p = subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root), "--out", str(repo / "m1")],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertIn("git の作業ツリーの中", p.stderr)
        self.assertFalse((repo / "m1").exists())
        self.run_script()

    def test_tilde_in_out_is_expanded_before_the_check_and_the_write(self):
        self.write([human("作業して")])
        home = Path(self.tmp.name) / "home"
        repo = Path(self.tmp.name) / "repo"
        (repo / ".git").mkdir(parents=True)
        home.mkdir()
        env = {**os.environ, "HOME": str(home)}
        p = subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root), "--out=~/m1"],
                           capture_output=True, text=True, timeout=60, cwd=repo, env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue((home / "m1" / "events.jsonl").exists())
        self.assertFalse((repo / "~").exists())
        (home / ".git").mkdir()
        p = subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root), "--out=~/m2"],
                           capture_output=True, text=True, timeout=60, cwd=repo, env=env)
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertFalse((home / "m2").exists())

    def test_default_out_is_a_fresh_private_dir(self):
        self.write([human("作業して")])
        dirs = []
        for _ in range(2):
            p = subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root)],
                               capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            line = next(x for x in p.stdout.splitlines() if x.startswith("events:"))
            events = Path(line.split()[1])
            self.addCleanup(shutil.rmtree, events.parent, ignore_errors=True)
            dirs.append(events.parent)
            self.assertEqual(os.stat(events.parent).st_mode & 0o777, 0o700)
        self.assertNotEqual(dirs[0], dirs[1])


class Labels(Base):
    def test_labels_join_by_session_and_ts(self):
        self.write([
            human("作業して", ts="2026-11-01T00:00:00Z"),
            assistant(tool_use("Skill", "k", {"skill": "code-review:self-review"}), ts="2026-11-01T00:00:01Z"),
            human("そこは違う", ts="2026-11-01T00:01:00Z"),
            human("README も", ts="2026-11-01T00:02:00Z"),
            human("どうなった", ts="2026-11-01T00:03:00Z"),
        ])
        labels = Path(self.tmp.name) / "labels.jsonl"
        rows = [
            {"session": "s1", "ts": "2026-11-01T00:01:00Z", "label": "修正", "target": "決定的な検査", "check": "社内の値"},
            {"session": "s1", "ts": "2026-11-01T00:02:00Z", "label": "追加の依頼"},
            {"session": "s1", "ts": "2026-11-01T00:03:00Z", "label": "しつもん", "target": "なんとなく"},
            {"session": "s1", "ts": "2026-11-09T00:00:00Z", "label": "修正"},
        ]
        labels.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        s = self.summary("--labels", str(labels))
        self.assertEqual(s["labels"], {"修正": 1, "追加の依頼": 1, "(語彙外)": 1})
        self.assertEqual(s["label_targets"], {"修正": {"決定的な検査": 1}, "(語彙外)": {"(語彙外)": 1}})
        self.assertEqual(s["labels_by_skill"]["code-review:self-review"], {"修正": 1, "追加の依頼": 1, "(語彙外)": 1})
        self.assertEqual(s["unmatched_labels"], 1)
        for name in ("summary.json", "summary.md"):
            self.assertNotIn("社内の値", (self.out / name).read_text(encoding="utf-8"))

    def test_free_text_answers_in_one_call_are_labelled_apart(self):
        qs = [{"question": f"Q{i}", "header": "h", "options": [{"label": "a"}]} for i in range(2)]
        self.write([
            human("作業して"),
            assistant(tool_use("AskUserQuestion", "q", {"questions": qs})),
            {"type": "user", "timestamp": "2026-11-01T00:00:05Z",
             "toolUseResult": {"questions": qs, "answers": {"Q0": "違う案で", "Q1": "それも違う"}},
             "message": {"content": [{"type": "tool_result", "tool_use_id": "q", "content": "answered"}]}},
        ])
        labels = Path(self.tmp.name) / "labels.jsonl"
        rows = [
            {"session": "s1", "ts": "2026-11-01T00:00:05Z", "qi": 0, "label": "修正", "target": "人の判断"},
            {"session": "s1", "ts": "2026-11-01T00:00:05Z", "qi": 1, "label": "質問"},
            {"session": "s1", "ts": "2026-11-01T00:00:05Z", "qi": 1, "label": "修正"},
            {"session": "s1", "ts": "2026-11-01T00:00:05Z", "label": "修正"},
        ]
        labels.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        s = self.summary("--labels", str(labels))
        self.assertEqual(s["labels"], {"修正": 1, "質問": 1})
        self.assertEqual(s["duplicate_labels"], 1)
        self.assertEqual(s["unmatched_labels"], 1)
        self.assertEqual([e["qi"] for e in self.events() if e["kind"] == "question"], [0, 1])

    def test_missing_target_is_counted_as_unfilled(self):
        self.write([human("作業して", ts="2026-11-01T00:00:00Z"), human("違う", ts="2026-11-01T00:01:00Z")])
        labels = Path(self.tmp.name) / "labels.jsonl"
        labels.write_text(json.dumps({"session": "s1", "ts": "2026-11-01T00:01:00Z", "label": "差し戻し"},
                                     ensure_ascii=False) + "\n", encoding="utf-8")
        s = self.summary("--labels", str(labels))
        self.assertEqual(s["label_targets"], {"差し戻し": {"(未記入)": 1}})

    def test_non_object_label_rows_exit_2(self):
        self.write([human("作業して")])
        bad = Path(self.tmp.name) / "labels.jsonl"
        bad.write_text('["x"]\n', encoding="utf-8")
        p = self.run_script("--labels", str(bad), expect=2)
        self.assertIn("object ではない", p.stderr)

    def test_malformed_keys_are_unmatched_and_blank_lines_skipped(self):
        self.write([human("作業して", ts="2026-11-01T00:00:00Z")])
        labels = Path(self.tmp.name) / "labels.jsonl"
        rows = [{"session": "s1", "ts": ["2026-11-01T00:00:00Z"], "label": "修正"},
                {"ts": "2026-11-01T00:00:00Z", "label": "修正"}]
        labels.write_text("\n\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        s = self.summary("--labels", str(labels))
        self.assertEqual(s["unmatched_labels"], 2)
        self.assertEqual(s["labels"], {})

    def test_slash_prompts_are_not_labelled(self):
        self.write([human("<command-name>/issue-workflow:start</command-name>", ts="2026-11-01T00:00:00Z")])
        labels = Path(self.tmp.name) / "labels.jsonl"
        labels.write_text(json.dumps({"session": "s1", "ts": "2026-11-01T00:00:00Z", "label": "修正"},
                                     ensure_ascii=False) + "\n", encoding="utf-8")
        s = self.summary("--labels", str(labels))
        self.assertEqual((s["labels"], s["unmatched_labels"]), ({}, 1))

    def test_without_labels_the_keys_are_absent(self):
        self.write([human("作業して")])
        s = self.summary()
        self.assertNotIn("labels", s)
        self.assertNotIn("unmatched_labels", s)

    def test_broken_labels_exit_2(self):
        self.write([human("作業して")])
        bad = Path(self.tmp.name) / "labels.jsonl"
        bad.write_text("{", encoding="utf-8")
        p = self.run_script("--labels", str(bad), expect=2)
        self.assertIn("分類の JSONL を読めません", p.stderr)


class Merge(Base):
    def run_machine(self, rows, label, *args):
        self.write(rows, session=label, slug=f"-Users-someone-{label}")
        out = Path(self.tmp.name) / label
        subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root), "--out", str(out),
                        "--project", label, *args], check=True, capture_output=True, timeout=60)
        return out / "summary.json"

    def test_counts_add_up_and_projects_stay_apart(self):
        a = self.run_machine([human("依頼", ts="2026-11-01T00:00:00Z"), human("次", ts="2026-11-02T00:00:00Z")], "m1")
        b = self.run_machine([human("依頼", ts="2026-10-01T00:00:00Z"), human("直して", ts="2026-10-02T00:00:00Z"),
                              human("<bash-input>ls</bash-input>", ts="2026-10-03T00:00:00Z")], "m2")
        self.run_script("--merge", str(a), str(b))
        s = json.loads((self.out / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(s["merged_from"], 2)
        self.assertEqual(s["human_prompts"], 5)
        self.assertEqual(s["by_kind"], {"prompt:start": 2, "prompt:free": 2, "prompt:bash": 1})
        self.assertEqual(s["prompt_forms"]["free"], {"continue": 1, "text": 1})
        self.assertEqual(s["sessions"], {"total": 2, "with_human": 2, "without_human": 0})
        self.assertEqual(sorted(s["projects"]), ["M1-P1", "M2-P1"])
        self.assertEqual((s["window"]["first_ts"][:10], s["window"]["last_ts"][:10]), ("2026-10-01", "2026-11-02"))
        self.assertTrue(s["anonymized"])
        self.assertNotIn("labels", s)
        self.assertFalse((self.out / "events.jsonl").exists())

    def test_unreadable_input_exits_2(self):
        bad = Path(self.tmp.name) / "bad.json"
        for body in ("{", "[1]"):
            bad.write_text(body, encoding="utf-8")
            p = self.run_script("--merge", str(bad), expect=2)
            self.assertIn("summary.json を読めません", p.stderr)

    def test_malformed_summary_exits_2_without_partial_output(self):
        bad = Path(self.tmp.name) / "bad.json"
        for body in ('{"sessions": {}}', '{"sessions": {"total": 1, "with_human": 1, "without_human": 0}, "projects": {"P1": 5}}'):
            bad.write_text(body, encoding="utf-8")
            p = self.run_script("--merge", str(bad), expect=2)
            self.assertIn("形が違います", p.stderr)
            self.assertFalse((self.out / "summary.json").exists())

    def test_mismatched_windows_and_plain_parts_warn(self):
        rows = [human("依頼", ts="2026-11-02T00:00:00Z")]
        a = self.run_machine(rows, "m1", "--since", "2026-11-01")
        b = self.run_machine(rows, "m2", "--since", "2026-11-01")
        p = self.run_script("--merge", str(a), str(b))
        self.assertNotIn("WARN", p.stderr)
        self.assertEqual(json.loads((self.out / "summary.json").read_text(encoding="utf-8"))["window"]["since"],
                         "2026-11-01")
        c = self.run_machine(rows, "m3", "--names")
        p = self.run_script("--merge", str(a), str(c))
        self.assertIn("since が揃っていない", p.stderr)
        self.assertIn("伏せ字なしの summary", p.stderr)
        self.assertFalse(json.loads((self.out / "summary.json").read_text(encoding="utf-8"))["anonymized"])
        self.assertIsNone(json.loads((self.out / "summary.json").read_text(encoding="utf-8"))["window"]["since"])


def load_script():
    spec = importlib.util.spec_from_file_location("measure_interventions", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class MarketplacePlugins(unittest.TestCase):
    """marketplace.json から名前を持つ dict の要素だけを拾う（どれか 1 件が崩れていても全体を空にしない）."""

    def test_entries_without_a_name_are_skipped(self):
        mod = load_script()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "marketplace.json"
            path.write_text(json.dumps({"plugins": [{"name": "a"}, {"source": "./b"}, "name"]}), encoding="utf-8")
            self.assertEqual(mod.load_marketplace_plugins(path), frozenset({"a"}))


class Helpers(unittest.TestCase):
    """CLI 経由では入力を作りにくい分岐を、関数を直接呼んで見る."""

    @classmethod
    def setUpClass(cls):
        cls.mod = load_script()

    def test_tool_result_list_content_joins_texts(self):
        block = {"content": [{"text": "a"}, {"type": "image"}, "x", {"text": "b"}]}
        self.assertEqual(self.mod.tool_result_text(block), "a\n\nb")

    def test_the_end_of_a_substitution_skips_quoted_and_escaped_parentheses(self):
        """`$(` の中身を渡し、対応する `)` の次の位置を期待する。`)` は、その位置の手前に置いた."""
        for inside in ("echo a)", "echo ab)", "echo ')' b)", "echo '(' b)", 'echo ")" b)', 'echo "(" b)',
                       "echo \\) b)", "echo \\( b)", "echo (a) b)"):
            with self.subTest(inside=inside):
                self.assertEqual(self.mod.substitution_end(inside + " tail) x", 0), len(inside))
        self.assertIsNone(self.mod.substitution_end("echo ')'", 0))

    def test_routine_needs_every_word_routine(self):
        self.assertEqual(self.mod.form_of("commit push"), "routine")
        self.assertEqual(self.mod.form_of("commit の前に直して"), "text")

    def test_button_index_skips_non_dict_actions(self):
        self.assertEqual(self.mod.button_index("はい", {"actions": ["はい", {"label": "はい"}]}), 1)

    def test_list_answer_with_unknown_label_is_free_text(self):
        q = {"options": [{"label": "A"}, {"label": "B"}]}
        self.assertEqual(self.mod.classify_answer(q, ["A", "B"]), ("multi", False))
        self.assertEqual(self.mod.classify_answer(q, ["A", "C"]), ("free-text", False))
        self.assertEqual(self.mod.classify_answer(q, ["C"]), ("free-text", False))


def attachment(atype, content, ts="2026-11-01T00:00:00Z", event="SessionStart", command=None, **kw):
    att = {"type": atype, "hookEvent": event, "content": content}
    if command is not None:
        att["command"] = command
    row = {"type": "attachment", "timestamp": ts, "attachment": att}
    row.update(kw)
    return row


def skill(name, tid="k", ts="2026-11-01T00:00:01Z"):
    return assistant(tool_use("Skill", tid, {"skill": name}), ts=ts)


class SkillRoutes(Base):
    def test_each_route(self):
        self.write([
            skill("dev-workflow:pr", "k0"),  # 人の発話の前
            human("作業して"),
            skill("dev-workflow:diagnose", "k1"),
            skill("dev-workflow:commit", "k2"),
            human("次"),
            attachment("hook_success", "issue-workflow:start で始めてください", event="UserPromptSubmit"),
            human("続けて"),
            skill("issue-workflow:start", "k3"),
            human("<command-name>/code-review:self-review</command-name>"),
            skill("code-review:comment-polish", "k4"),
        ])
        s = self.summary("--names")
        self.assertEqual(s["skill_routes"], {
            "dev-workflow:pr": {"none": 1}, "dev-workflow:diagnose": {"prompt": 1}, "dev-workflow:commit": {"skill": 1},
            "issue-workflow:start": {"hook": 1}, "code-review:self-review": {"slash": 1},
            "code-review:comment-polish": {"skill": 1},
        })
        for k, c in s["skill_routes"].items():
            self.assertEqual(sum(c.values()), s["skill_activations"][k])

    def test_none_wins_over_chain_and_chain_wins_over_hook(self):
        self.write([skill("dev-workflow:pr", "k0"), skill("dev-workflow:commit", "k1")], session="auto")
        self.write([human("作業して"), skill("dev-workflow:pr", "k0"),
                    attachment("hook_additional_context", ["dev-workflow:commit を使う"], event="PostToolUse"),
                    skill("dev-workflow:commit", "k1")], session="chain")
        s = self.summary("--names")
        self.assertEqual(s["skill_routes"]["dev-workflow:commit"], {"none": 1, "skill": 1})

    def test_injection_of_an_earlier_turn_is_not_a_hook_route(self):
        self.write([
            human("作業して"),
            assistant(say("はい")),
            attachment("hook_additional_context", ["dev-workflow:commit を使う"], event="PostToolUse"),
            assistant(say("終わり")),
            human("別の依頼"),
            skill("dev-workflow:commit"),
        ])
        self.assertEqual(self.summary("--names")["skill_routes"], {"dev-workflow:commit": {"prompt": 1}})

    def test_short_name_needs_a_word_boundary(self):
        for text, route in (("self-review を回す", "prompt"), ("/review を回す", "hook")):
            with self.subTest(text=text):
                self.write([human("作業して"), attachment("hook_additional_context", [text], event="PreToolUse"),
                            skill("code-review:review")])
                self.assertEqual(self.summary("--names")["skill_routes"], {"code-review:review": {route: 1}})

    def test_session_start_and_stop_injections_are_not_hook_routes(self):
        self.write([
            attachment("hook_success", "issue-workflow:start で始めてください"),
            human("作業開始"),
            skill("issue-workflow:start", "k1"),
            assistant(say("終わり")),
            attachment("hook_additional_context", ["/code-review:self-review を回す"], event="Stop"),
            human("別の依頼"),
            skill("code-review:self-review", "k2"),
            attachment("hook_success", "issue-workflow:start を使う", event="SessionStart"),
            skill("issue-workflow:start", "k3"),
        ])
        self.assertEqual(self.summary("--names")["skill_routes"], {
            "issue-workflow:start": {"prompt": 1, "skill": 1}, "code-review:self-review": {"prompt": 1}})

    def test_session_start_in_the_middle_of_a_turn_is_not_a_hook_route(self):
        # compact の後の SessionStart は人の発話の後・連鎖の外に届く
        self.write([human("作業して"), attachment("hook_success", "issue-workflow:start を使う", event="SessionStart"),
                    skill("issue-workflow:start")])
        self.assertEqual(self.summary("--names")["skill_routes"], {"issue-workflow:start": {"prompt": 1}})

    def test_prompt_submit_injection_is_carried_one_turn_only(self):
        self.write([attachment("hook_success", "issue-workflow:start で始めて", event="UserPromptSubmit"),
                    human("次"), human("別件"), skill("issue-workflow:start")])
        self.assertEqual(self.summary("--names")["skill_routes"], {"issue-workflow:start": {"prompt": 1}})

    def test_short_slash_name_is_deduplicated_and_resume_is_not_none(self):
        self.write([human("<command-name>/self-review</command-name>"), skill("code-review:self-review", "k1")],
                   session="a")
        self.write([human("This session is being continued from a previous conversation."),
                    skill("dev-workflow:commit", "k2")], session="b")
        s = self.summary("--names")
        self.assertEqual(s["skill_routes"], {"self-review": {"slash": 1}, "dev-workflow:commit": {"prompt": 1}})

    def test_slash_body_calling_the_same_skill_counts_once(self):
        self.write([human("<command-name>/code-review:self-review</command-name>"), skill("code-review:self-review", "k1"),
                    skill("code-review:self-review", "k2")])
        s = self.summary("--names")
        self.assertEqual(s["skill_routes"], {"code-review:self-review": {"slash": 1, "skill": 1}})
        self.assertEqual(s["skill_activations"], {"code-review:self-review": 2})

    def test_bare_short_name_in_prose_is_not_a_hook_route(self):
        for text, route in (("code-review の計測が start されたまま", "prompt"), ("git commit を直接打たない", "prompt"),
                            ("issue-workflow:start で始める", "hook"), ("/start で始める", "hook"),
                            ("/issue-workflow:start で始める", "hook"), ("x-issue-workflow:start", "prompt")):
            with self.subTest(text=text):
                self.write([human("作業して"), attachment("hook_additional_context", [text], event="PreToolUse"),
                            skill("issue-workflow:start")])
                self.assertEqual(self.summary("--names")["skill_routes"], {"issue-workflow:start": {route: 1}})

    def test_resume_does_not_break_the_chain(self):
        self.write([human("作業して"), skill("dev-workflow:pr", "k0"),
                    human("I hit my usage limit while you were working, but it has reset now."),
                    skill("dev-workflow:commit", "k1")])
        self.assertEqual(self.summary("--names")["skill_routes"]["dev-workflow:commit"], {"skill": 1})

    def test_builtin_slash_has_no_route_and_outside_names_are_hidden(self):
        self.write([human("<command-name>/clear</command-name>"), human("作業して"), skill("work-plugin:deploy")])
        s = self.summary()
        self.assertEqual(s["skill_routes"], {"(other-skill)": {"prompt": 1}})
        self.assertNotIn("work-plugin", (self.out / "summary.md").read_text(encoding="utf-8"))

    def test_duplicate_uuid_and_out_of_window_are_not_counted(self):
        row = {**skill("dev-workflow:pr"), "uuid": "u1"}
        self.write([human("作業して"), row], session="a")
        self.write([human("作業して"), row, skill("dev-workflow:commit", ts="2026-10-01T00:00:00Z")], session="b")
        s = self.summary("--names", "--since", "2026-10-15")
        self.assertEqual(s["skill_routes"], {"dev-workflow:pr": {"prompt": 1}})


class PhaseReads(Base):
    def read(self, path, tid="r"):
        return assistant(tool_use("Read", tid, {"file_path": path}))

    def test_reads_with_and_without_version_dir(self):
        self.write([
            human("作業して"),
            self.read("/x/cache/mp/feature-dev/1.2.0/skills/feature-dev/references/phase-1.3.md", "r1"),
            self.read("/repo/feature-dev/skills/feature-dev/references/phase-5.md", "r2"),
            self.read("/repo/x/skills/other/references/phase-1.md", "r3"),
            self.read("/repo/feature-dev/skills/feature-dev/references/phase-1.md.bak", "r4"),
            self.read("/repo/feature-dev/skills/feature-dev/references/phase-8.md", "r5"),
            assistant(tool_use("Bash", "b", {"file_path": "/repo/feature-dev/skills/feature-dev/references/phase-2.md"})),
        ])
        reads = self.summary()["phase_reads"]
        self.assertEqual({p: n for p, n in reads.items() if n}, {"1.3": 1, "5": 1, "8": 1})
        self.assertEqual(len(reads), 20)  # 19 の phase（0 件を含む）と定数に無い phase 8
        md = (self.out / "summary.md").read_text(encoding="utf-8")
        self.assertIn("| 4.8 | 追加 | 0 |", md)
        self.assertIn("| 1 |  | 0 |", md)
        self.assertIn("| 8 |  | 1 |", md)


class HookInjections(Base):
    def test_types_and_empty_content(self):
        self.write([
            attachment("hook_success", ""), attachment("hook_success", "  \n"),
            attachment("hook_success", "[doc-freshness] stale"),
            attachment("hook_additional_context", [], event="PreToolUse"),
            attachment("hook_additional_context", [" ", ""], event="PostToolUse"),
            attachment("hook_non_blocking_error", "[doc-freshness] x"),
            # PreToolUse の素の stdout は Claude の文脈に入らない
            attachment("hook_success", "[doc-freshness] /code-review:self-review を回す", event="PreToolUse"),
            human("作業して"),
        ])
        self.assertEqual(self.summary()["hook_injections"], {"doc-freshness": {"SessionStart": 1}})

    def test_attribution_by_command_and_by_text(self):
        self.write([
            attachment("hook_success", "Web プロジェクトを検出",
                       command="bash ${CLAUDE_PLUGIN_ROOT}/hooks/scripts/detect-web-project.sh"),
            # 消えた indie-workflow / linear-workflow も持っていた command なので、command では引かない
            # （この repo の git の全履歴が要る。CI は fetch-depth: 0 で取る）
            attachment("hook_success", "⚠️ プラグイン排他警告",
                       command="bash ${CLAUDE_PLUGIN_ROOT}/hooks/scripts/inject-rules.sh"),
            attachment("hook_success", "issue-workflow backend: local",
                       command="bash ${CLAUDE_PLUGIN_ROOT}/hooks/scripts/inject-rules.sh"),
            # 本文の名前が command の持ち主と違えば本文を採る
            attachment("hook_success", "[guardrail-protect] x",
                       command="bash ${CLAUDE_PLUGIN_ROOT}/hooks/scripts/detect-web-project.sh"),
            # 9 つのプラグインが同じ command を持つので、本文の表記で引く
            attachment("hook_success", "## 依存チェック (writing-polish)\n- x",
                       command="bash ${CLAUDE_PLUGIN_ROOT}/hooks/scripts/check-deps.sh"),
            attachment("hook_success", "## 自己訂正の候補記録（failure-journal）", command="command hook 4"),
            attachment("hook_success", "## project-hub: 未取り込み", event="UserPromptSubmit"),
            attachment("hook_additional_context", ["code-review の計測が start されたまま"], event="Stop"),
            human("作業して"),
        ])
        self.assertEqual(self.summary()["hook_injections"], {
            "dev-workflow": {"SessionStart": 1}, "(unattributed)": {"SessionStart": 1},
            "issue-workflow": {"SessionStart": 1}, "guardrail-protect": {"SessionStart": 1},
            "writing-polish": {"SessionStart": 1},
            "failure-journal": {"SessionStart": 1}, "project-hub": {"UserPromptSubmit": 1},
            "code-review": {"Stop": 1},
        })

    def test_list_content_counts_each_element(self):
        self.write([
            attachment("hook_additional_context", ["[doc-freshness] stale", "[guardrail-protect] x", "push 前に"],
                       event="PostToolUse"),
            attachment("hook_additional_context", [{"text": "[doc-freshness] y"}], event="PostToolUse"),
            human("作業して"),
        ])
        self.assertEqual(self.summary()["hook_injections"], {
            "doc-freshness": {"PostToolUse": 2}, "guardrail-protect": {"PostToolUse": 1},
            "(unattributed)": {"PostToolUse": 1}})

    def test_empty_list_elements_are_not_counted(self):
        self.write([attachment("hook_additional_context", ["[doc-freshness] x", " "], event="PostToolUse"),
                    human("作業して")])
        self.assertEqual(self.summary()["hook_injections"], {"doc-freshness": {"PostToolUse": 1}})

    def test_unattributed_is_counted_and_visible(self):
        self.write([
            attachment("hook_success", "push 前にセルフレビュー", command="command hook 3"),
            attachment("hook_additional_context", ["[work-plugin] x"], event="PreToolUse"),
            human("作業して"),
        ])
        s = self.summary()
        self.assertEqual(s["hook_injections"], {"(unattributed)": {"SessionStart": 1, "PreToolUse": 1}})
        md = (self.out / "summary.md").read_text(encoding="utf-8")
        self.assertIn("帰属不明: 2 件", md)
        self.assertNotIn("work-plugin", md)

    def test_public_plugin_hides_outside_names_but_not_unattributed(self):
        mod = load_script()
        self.assertEqual(mod.public_plugin("work-plugin", frozenset({"a"}), False), "(other)")
        self.assertEqual(mod.public_plugin("work-plugin", frozenset({"a"}), True), "work-plugin")
        self.assertEqual(mod.public_plugin("(unattributed)", frozenset({"a"}), False), "(unattributed)")
        self.assertEqual(mod.public_plugin("(non-plugin)", frozenset({"a"}), False), "(other)")
        self.assertEqual(mod.public_plugin("gone", frozenset({"a"}), False, frozenset({"gone"})), "gone")

    def test_duplicate_uuid_out_of_window_and_sidechain(self):
        row = attachment("hook_success", "[doc-freshness] x", uuid="u1")
        self.write([row, human("作業して")], session="a")
        self.write([row, attachment("hook_success", "[doc-freshness] x", ts="2026-10-01T00:00:00Z"),
                    attachment("hook_success", "[doc-freshness] x", isSidechain=True), human("作業して")], session="b")
        self.assertEqual(self.summary("--since", "2026-10-15")["hook_injections"], {"doc-freshness": {"SessionStart": 1}})

    def test_hook_block_comes_from_line_wins(self):
        self.write([
            human("作業して"), assistant(tool_use("Bash", "b1")),
            tool_result("b1", "PreToolUse:Bash hook error: [bash /x/.claude/plugins/cache/mp/guardrail-protect/0.8.0/"
                              "hooks/scripts/g.sh]: だめ\n\nThis hook comes from the adr-keeper@mp plugin."),
        ])
        self.assertEqual(self.summary()["by_kind"].get("hook-block:adr-keeper"), 1)


class Events(Base):
    def log(self, *lines):
        path = Path(self.tmp.name) / "events.jsonl"
        path.write_text("\n".join(x if isinstance(x, str) else json.dumps(x) for x in lines) + "\n", encoding="utf-8")
        return path

    def test_counts_in_window_unreadable_and_payload_kept_private(self):
        self.write([human("作業して", ts="2026-11-01T00:00:00Z")])
        ev = self.log(
            {"ts": "2026-11-01T00:00:00Z", "plugin": "code-review", "event": "review:completed", "payload": {"x": "秘密"}},
            {"ts": "2026-11-02T00:00:00Z", "plugin": "code-review", "event": "review:completed", "payload": {}},
            {"ts": "2026-09-01T00:00:00Z", "plugin": "code-review", "event": "review:completed", "payload": {}},
            {"plugin": "x", "event": "commit:created"},
            "{broken", "[1]", {"ts": "2026-11-01T00:00:00Z", "payload": {}},
        )
        s = self.summary("--since", "2026-10-01", "--events", str(ev), str(ev))
        self.assertEqual(s["events"], {"review:completed": 2})
        self.assertEqual(s["unreadable_event_lines"], 3)
        for name in ("summary.json", "summary.md"):
            self.assertNotIn("秘密", (self.out / name).read_text(encoding="utf-8"))

    def test_a_broken_line_does_not_count_the_event_before_it_again(self):
        self.write([human("作業して")])
        ev = self.log({"ts": "2026-11-01T00:00:00Z", "plugin": "code-review", "event": "review:completed"}, "{broken")
        s = self.summary("--events", str(ev))
        self.assertEqual((s["events"], s["unreadable_event_lines"]), ({"review:completed": 1}, 1))

    def test_completion_rate(self):
        self.write([human("作業して"), skill("code-review:review", "k1"), skill("code-review:self-review", "k2")])
        ev = self.log({"ts": "2026-11-01T00:00:00Z", "plugin": "code-review:self-review", "event": "review:completed"},
                      {"ts": "2026-11-01T00:00:00Z", "plugin": "issue-workflow", "event": "issue:completed"})
        self.summary("--events", str(ev))
        md = (self.out / "summary.md").read_text(encoding="utf-8")
        self.assertIn("| review:completed | 1 | 2 | 50% |", md)
        self.assertIn("| issue:completed | 1 | - | - |", md)

    def test_lines_copied_into_a_worktree_log_are_counted_once(self):
        self.write([human("作業して")])
        line = {"ts": "2026-11-01T00:00:00Z", "plugin": "code-review", "event": "review:completed"}
        main = self.log(line, line)  # 同じファイルの中の同じ行は、同じ秒に 2 回出たイベントとして数える
        wt = Path(self.tmp.name) / "wt.jsonl"
        wt.write_text(json.dumps(line) + "\n" + json.dumps({**line, "ts": "2026-11-02T00:00:00Z"}) + "\n", encoding="utf-8")
        self.assertEqual(self.summary("--events", str(main), str(wt))["events"], {"review:completed": 3})

    def test_event_names_outside_the_marketplace_are_hidden(self):
        self.write([human("作業して")])
        ev = self.log({"ts": "2026-11-01T00:00:00Z", "plugin": "work-plugin:x", "event": "billing:sent"},
                      {"ts": "2026-11-01T00:00:00Z", "event": "noplugin:done"},
                      {"ts": "2026-11-01T00:00:00Z", "plugin": "code-review", "event": "review:completed"},
                      {"ts": "2026-11-01T00:00:01Z", "plugin": "work-plugin", "event": "review:completed"})
        # 同じイベント名でも、マーケットプレイス外のプラグインの行は (other) に入る
        self.assertEqual(self.summary("--events", str(ev))["events"], {"(other)": 3, "review:completed": 1})
        self.assertEqual(self.summary("--events", str(ev), "--names")["events"],
                         {"billing:sent": 1, "noplugin:done": 1, "review:completed": 2})

    def test_events_with_merge_exit_2_and_with_project_warn(self):
        self.write([human("作業して")])
        ev = self.log({"ts": "2026-11-01T00:00:00Z", "event": "review:completed"})
        p = self.run_script("--merge", str(ev), "--events", str(ev), expect=2)
        self.assertIn("併用できません", p.stderr)
        p = self.run_script("--project", "secret", "--events", str(ev))
        self.assertIn("--project は events.jsonl を絞らない", p.stderr)

    def test_missing_file_exits_2_and_absent_without_flag(self):
        self.write([human("作業して")])
        p = self.run_script("--events", str(Path(self.tmp.name) / "none.jsonl"), expect=2)
        self.assertIn("Event Bus のログを読めません", p.stderr)
        s = self.summary()
        self.assertNotIn("events", s)
        self.assertNotIn("unreadable_event_lines", s)


class UsageMerge(Base):
    run_machine = Merge.run_machine

    def test_old_summary_merges_and_warns(self):
        a = self.run_machine([human("作業して"), skill("dev-workflow:pr")], "m1", "--names")
        old = json.loads(a.read_text(encoding="utf-8"))
        for k in ("skill_routes", "phase_reads", "hook_injections", "procedures"):
            old.pop(k)
        b = Path(self.tmp.name) / "old.json"
        b.write_text(json.dumps(old), encoding="utf-8")
        p = self.run_script("--merge", str(a), str(b))
        self.assertIn("古い版の集計", p.stderr)
        s = json.loads((self.out / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(s["skill_routes"], {"dev-workflow:pr": {"prompt": 1}})
        self.assertEqual(s["skill_activations"], {"dev-workflow:pr": 2})

    def usage_warnings(self, *lacking):
        """欄を 1 つも欠かない集計から、引数ごとにその欄を除いた集計を作って足し、欄の欠けの警告だけを返す."""
        full = json.loads(self.run_machine([human("作業して")], "m1").read_text(encoding="utf-8"))
        paths = []
        for i, keys in enumerate(lacking, 1):
            paths.append(Path(self.tmp.name) / f"part{i}.json")
            paths[-1].write_text(json.dumps({k: v for k, v in full.items() if k not in keys}), encoding="utf-8")
        stderr = self.run_script("--merge", *map(str, paths)).stderr
        return [line.split("（")[0] for line in stderr.splitlines() if "古い版の集計。これらの" in line]

    def test_one_missing_field_is_the_only_one_named(self):
        self.assertEqual(self.usage_warnings((), ("skill_routes",)),
                         ["WARN: 2 番目の summary に skill_routes が無い"])

    def test_missing_fields_are_named_per_summary(self):
        self.assertEqual(self.usage_warnings(("phase_reads", "procedures"), (), ("hook_injections",)),
                         ["WARN: 1 番目の summary に phase_reads / procedures、3 番目の summary に hook_injections が無い"])

    def test_a_summary_without_any_usage_field_does_not_widen_the_others(self):
        every = ("skill_routes", "phase_reads", "hook_injections", "procedures")
        self.assertEqual(self.usage_warnings((), every, ("procedures",)),
                         ["WARN: 2 番目の summary に skill_routes / phase_reads / hook_injections / procedures、"
                          "3 番目の summary に procedures が無い"])

    def test_a_field_missing_from_every_summary_is_not_named(self):
        self.assertEqual(self.usage_warnings(("procedures",), ("procedures", "phase_reads")),
                         ["WARN: 2 番目の summary に phase_reads が無い"])
        self.assertEqual(self.usage_warnings(("procedures",), ("procedures",)), [])

    def test_events_on_only_some_machines_warn(self):
        a = self.run_machine([human("作業して")], "m1")
        b = Path(self.tmp.name) / "b.json"
        with_events = json.loads(a.read_text(encoding="utf-8"))
        with_events["events"] = {"review:completed": 1}
        b.write_text(json.dumps(with_events), encoding="utf-8")
        p = self.run_script("--merge", str(a), str(b))
        self.assertIn("1 番目の summary に events が無い", p.stderr)
        self.assertNotIn("events が無い", self.run_script("--merge", str(b), str(b)).stderr)

    def test_only_old_summaries_render_without_usage_sections(self):
        a = self.run_machine([human("作業して")], "m1")
        old = json.loads(a.read_text(encoding="utf-8"))
        for k in ("skill_routes", "phase_reads", "hook_injections", "procedures"):
            old.pop(k)
        a.write_text(json.dumps(old), encoding="utf-8")
        p = self.run_script("--merge", str(a), str(a))
        self.assertNotIn("古い版", p.stderr)
        self.assertNotIn("起動経路", (self.out / "summary.md").read_text(encoding="utf-8"))

    def test_usage_counts_add_up(self):
        rows = [attachment("hook_success", "[doc-freshness] x"), human("作業して"), skill("dev-workflow:pr"),
                assistant(tool_use("Read", "r", {"file_path": "/f/skills/feature-dev/references/phase-6.md"}))]
        a = self.run_machine(rows, "m1")
        b = self.run_machine(rows, "m2")
        self.run_script("--merge", str(a), str(b))
        s = json.loads((self.out / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(s["skill_routes"], {"dev-workflow:pr": {"prompt": 2}})
        self.assertEqual(s["phase_reads"]["6"], 2)
        self.assertEqual(s["hook_injections"], {"doc-freshness": {"SessionStart": 2}})
        self.assertIn("| 6 |  | 2 |", (self.out / "summary.md").read_text(encoding="utf-8"))


def hook_row(atype, event="PreToolUse", ts="2026-11-01T00:00:00Z", row=None, **att):
    """失敗の記録の 1 行。種類ごとに違う欄は、会話の記録にあった形を各テストが渡す."""
    return {"type": "attachment", "timestamp": ts, "attachment": {"type": atype, "hookEvent": event, **att}, **(row or {})}


class HookFailures(Base):
    NOT_FOUND = ("Failed to run: Plugin directory does not exist: /Users/someone/.claude/plugins/cache/yuuki1036-claude-plugins/{0}/1.0.0 "
                 "({0}@{1} — run /plugin to reinstall)")
    PLUGIN_COMMAND = "bash ${CLAUDE_PLUGIN_ROOT}/hooks/scripts/"
    PROJECT_COMMAND = "bash ${CLAUDE_PROJECT_DIR}/.claude-plugin/scripts/auto-quality-check.sh"
    KINDS = ("not_found", "python_error", "unexpected", "cancelled_timeout", "cancelled", "cancelled_unknown", "other")

    def failures(self, rows, *args):
        self.write([*rows, human("作業して")])
        return self.summary(*args)["hook_failures"]

    def expect(self, **kinds):
        """どの種類のキーも必ずある（0 件と、数えていない古い集計を見分けるため）."""
        return {k: kinds.get(k, {}) for k in self.KINDS}

    def test_each_kind_is_told_apart(self):
        got = self.failures([
            hook_row("hook_non_blocking_error", stderr=self.NOT_FOUND.format("dev-workflow", "inline"), exitCode=1),
            hook_row("hook_non_blocking_error", event="Stop", exitCode=1, command="command hook 2",
                     stderr="Failed with non-blocking status code: Traceback"),
            hook_row("hook_success", exitCode=0, command="command hook 14",
                     stderr="[guardrail-protect:gh-ref-guard:Unexpected] exit 1 at line 47\n"),
            hook_row("hook_cancelled", event="Stop", command="command hook 1", timedOut=True),
            hook_row("hook_cancelled", event="Stop", command="command hook 1", timedOut=False),
            hook_row("hook_cancelled", event="PostToolUse"),
            hook_row("hook_non_blocking_error", stderr="command not found", exitCode=127),
            hook_row("hook_error_of_a_future_version", event="Stop"),
        ])
        self.assertEqual(got, self.expect(
            not_found={"dev-workflow": {"PreToolUse": 1}}, python_error={"(unattributed)": {"Stop": 1}},
            unexpected={"guardrail-protect": {"PreToolUse": 1}}, cancelled_timeout={"(unattributed)": {"Stop": 1}},
            cancelled={"(unattributed)": {"Stop": 1}}, cancelled_unknown={"(unattributed)": {"PostToolUse": 1}},
            other={"(unattributed)": {"PreToolUse": 1, "Stop": 1}}))

    def test_a_guard_cut_off_by_the_entry_is_a_timeout(self):
        line = ("[guardrail-protect] gh-ref-guard: 11 秒で終わらないので打ち切った\n"
                "[guardrail-protect:gh-ref-guard:Unexpected] exit 137\n")
        got = self.failures([
            hook_row("hook_success", exitCode=0, command="command hook 3", stderr=line),
            hook_row("hook_non_blocking_error", exitCode=137, command="command hook 3", stderr=line),
            # 行頭に無ければ数えない
            hook_row("hook_success", exitCode=0, command="command hook 3", stderr="x " + line.splitlines()[0]),
        ])
        self.assertEqual(got, self.expect(cancelled_timeout={"guardrail-protect": {"PreToolUse": 2}}))

    def test_a_row_matching_two_kinds_is_counted_once(self):
        got = self.failures([
            hook_row("hook_success", exitCode=0, stderr="Traceback\n[guardrail-protect:zsh-trap-guard:Unexpected] exit 1\n"),
            hook_row("hook_non_blocking_error", stderr="Traceback\n" + self.NOT_FOUND.format("code-review", "yuuki1036-claude-plugins")),
        ])
        self.assertEqual(got, self.expect(unexpected={"guardrail-protect": {"PreToolUse": 1}},
                                          not_found={"code-review": {"PreToolUse": 1}}))

    def test_hooks_that_did_not_fail_are_not_counted(self):
        got = self.failures([
            hook_row("hook_success", stderr="", exitCode=0),
            hook_row("hook_success", stderr="[dev-workflow:push-reminder:Validation] not a push\n", exitCode=0),
            # 検出したテストの失敗を stderr に出した回（hook 自身は落ちていない）
            hook_row("hook_success", event="Stop", exitCode=0, command=self.PROJECT_COMMAND,
                     stderr="[unit-tests] Traceback (most recent call last):\n  '[a:b:Unexpected] exit 1' not found\n"),
            hook_row("hook_blocking_error", stderr="だめ"),
            hook_row("hook_system_message", content="Traceback [a:b:Unexpected]"),
            hook_row("hook_additional_context", content=["run /plugin to reinstall"]),
            {"type": "attachment", "timestamp": "2026-11-01T00:00:00Z", "attachment": {"type": "read_error"}},
            assistant(say("Traceback\n[a:b:Unexpected] run /plugin to reinstall")),
        ])
        self.assertEqual(got, self.expect())
        md = (self.out / "summary.md").read_text(encoding="utf-8")
        self.assertIn("| Python の例外 | 0 |", md)

    def test_project_hooks_and_unattributable_rows_stay_apart(self):
        got = self.failures([
            hook_row("hook_cancelled", event="Stop", timedOut=True, command=self.PROJECT_COMMAND),
            hook_row("hook_success", event="Stop", exitCode=0, command=self.PROJECT_COMMAND,
                     stderr="[auto-quality-check:Unexpected] exit 1 at line 9\n"),
            hook_row("hook_cancelled", timedOut=True, command=self.PLUGIN_COMMAND + "public-leak-guard.sh"),
            # 複数のプラグインが同じ command を持つので、持ち主を決められない
            hook_row("hook_cancelled", event="SessionStart", timedOut=True, command=self.PLUGIN_COMMAND + "check-deps.sh"),
            hook_row("hook_cancelled", event="Stop", timedOut=True, command="command hook 1"),
        ])
        self.assertEqual(got, self.expect(
            cancelled_timeout={"(project)": {"Stop": 1}, "guardrail-protect": {"PreToolUse": 1},
                               "(unattributed)": {"SessionStart": 1, "Stop": 1}},
            unexpected={"(project)": {"Stop": 1}}))

    def test_project_dir_is_recognized_in_every_spelling(self):
        got = self.failures([
            hook_row("hook_cancelled", timedOut=True, command=f'"{var}"/.claude/hooks/x.sh')
            for var in ("$CLAUDE_PROJECT_DIR", "${CLAUDE_PROJECT_DIR}", "${CLAUDE_PROJECT_DIR:-.}")
        ] + [hook_row("hook_cancelled", timedOut=True, command="$CLAUDE_PROJECT_DIRECTORY/x.sh")])
        self.assertEqual(got["cancelled_timeout"], {"(project)": {"PreToolUse": 3}, "(unattributed)": {"PreToolUse": 1}})

    def test_same_plugin_name_in_another_marketplace_is_not_ours(self):
        inline = self.NOT_FOUND.format("code-review", "inline")
        got = self.failures([
            hook_row("hook_non_blocking_error", stderr=self.NOT_FOUND.format("code-review", "other-market")),
            hook_row("hook_non_blocking_error", stderr=inline.replace("yuuki1036-claude-plugins", "someone")),
            hook_row("hook_non_blocking_error", stderr=inline),
        ])
        self.assertEqual(got["not_found"], {"(other)": {"PreToolUse": 2}, "code-review": {"PreToolUse": 1}})

    def test_unexpected_line_names(self):
        """1 語の名前はプラグイン名のことがある。command の hook に合わない名前の行は数えない."""
        plugin = self.PLUGIN_COMMAND + "public-leak-guard.sh"
        got = self.failures([
            hook_row("hook_success", command="command hook 3", stderr="[guardrail-protect:Unexpected] public-leak-guard: x\n"),
            hook_row("hook_success", command="command hook 3", stderr="[some-hook:Unexpected] exit 1\n"),
            hook_row("hook_success", command=plugin, stderr="[a:b:Unexpected] x\n[guardrail-protect:Unexpected] y\n"),
            hook_row("hook_success", command=plugin, stderr="[dev-workflow:commit-route-check:Unexpected] x\n"),
            hook_row("hook_success", command=self.PROJECT_COMMAND, stderr="[dev-workflow:commit-route-check:Unexpected] x\n"),
            hook_row("hook_success", command=self.PROJECT_COMMAND, stderr="[some-hook:Unexpected] x\n"),
            hook_row("hook_success", command="$CLAUDE_PROJECT_DIR/.claude/hooks/lint.sh", stderr="[some-repo:lint:Unexpected] x\n"),
            # スクリプト名の一部だけの名前
            hook_row("hook_success", command=self.PROJECT_COMMAND, stderr="[check:Unexpected] x\n[a:sh:Unexpected] y\n"),
        ])
        self.assertEqual(got, self.expect(unexpected={
            "guardrail-protect": {"PreToolUse": 2}, "(unattributed)": {"PreToolUse": 1}, "(project)": {"PreToolUse": 1}}))

    def test_other_shapes_of_the_unexpected_line(self):
        plugin = self.PLUGIN_COMMAND + "public-leak-guard.sh"
        got = self.failures([
            hook_row("hook_success", command="command hook 3", stderr="[dev-workflow:pr-create-check] Unexpected: x\n"),
            hook_row("hook_success", command=plugin, stderr="[public-leak-guard:Unexpected] x\n"),
            hook_row("hook_success", command=plugin, stderr="[unknown:Unexpected] x\n"),
            hook_row("hook_success", command=plugin, stderr="[other-hook:Unexpected] x\n"),
            hook_row("hook_non_blocking_error", command="command hook 3", stderr="Traceback\n[code-review:x:Unexpected] y\n"),
        ])
        self.assertEqual(got, self.expect(
            unexpected={"dev-workflow": {"PreToolUse": 1}, "guardrail-protect": {"PreToolUse": 2}},
            python_error={"code-review": {"PreToolUse": 1}}))

    def test_not_found_without_a_plugin_name_falls_back_to_the_command(self):
        got = self.failures([hook_row("hook_non_blocking_error", command=self.PLUGIN_COMMAND + "public-leak-guard.sh",
                                      stderr="Plugin directory does not exist: run /plugin to reinstall\n")])
        self.assertEqual(got["not_found"], {"guardrail-protect": {"PreToolUse": 1}})

    def test_another_plugins_command_with_project_dir_is_not_a_project_hook(self):
        got = self.failures([hook_row("hook_cancelled", timedOut=True,
                                      command="${CLAUDE_PLUGIN_ROOT}/x.sh ${CLAUDE_PROJECT_DIR}")])
        self.assertEqual(got["cancelled_timeout"], {"(unattributed)": {"PreToolUse": 1}})

    def test_stderr_command_and_outside_plugin_names_are_not_written(self):
        self.write([
            hook_row("hook_non_blocking_error", stderr=self.NOT_FOUND.format("work-plugin", "work-market")),
            hook_row("hook_non_blocking_error", stderr="Traceback secret-body", command="bash /work/secret-command.sh"),
            human("作業して"),
        ])
        s = self.summary()
        self.assertEqual(s["hook_failures"]["not_found"], {"(other)": {"PreToolUse": 1}})
        written = "".join(p.read_text(encoding="utf-8") for p in self.out.iterdir())
        for word in ("work-plugin", "work-market", "secret-body", "secret-command"):
            self.assertNotIn(word, written)
        named = self.summary("--names")["hook_failures"]
        self.assertEqual(named["not_found"], {"work-plugin@work-market": {"PreToolUse": 1}})

    def test_copied_rows_rows_out_of_the_window_and_sidechains_are_not_counted(self):
        row = hook_row("hook_cancelled", timedOut=True, row={"uuid": "u1"})
        self.write([row, human("作業して")], session="a")
        self.write([row, hook_row("hook_cancelled", timedOut=True, ts="2026-10-01T00:00:00Z"),
                    hook_row("hook_cancelled", timedOut=True, row={"isSidechain": True}), human("作業して")], session="b")
        self.assertEqual(self.summary("--since", "2026-10-15")["hook_failures"],
                         self.expect(cancelled_timeout={"(unattributed)": {"PreToolUse": 1}}))

    def test_table_shows_totals_and_plugins(self):
        self.failures([
            hook_row("hook_cancelled", event="Stop", timedOut=True, command=self.PROJECT_COMMAND),
            hook_row("hook_cancelled", event="Stop", timedOut=True, command=self.PROJECT_COMMAND),
            hook_row("hook_cancelled", event="PreToolUse", timedOut=True, command="command hook 1"),
        ])
        md = (self.out / "summary.md").read_text(encoding="utf-8")
        self.assertIn("| 取り消し（時間切れ） | 3 |", md)
        self.assertIn("| 種類 | プラグイン | PreToolUse | Stop | 合計 |", md)
        self.assertIn("| 取り消し（時間切れ） | (project) | 0 | 2 | 2 |", md)


class HookFailuresMerge(Base):
    run_machine = Merge.run_machine

    def machines(self):
        """失敗 1 件の集計と、そこから失敗の欄を除いた古い版の集計."""
        new = self.run_machine([hook_row("hook_cancelled", timedOut=True), human("作業して")], "m1")
        data = json.loads(new.read_text(encoding="utf-8"))
        del data["hook_failures"]
        old = Path(self.tmp.name) / "old.json"
        old.write_text(json.dumps(data), encoding="utf-8")
        return new, old

    def merge(self, *paths):
        p = self.run_script("--merge", *map(str, paths))
        return p.stderr, json.loads((self.out / "summary.json").read_text(encoding="utf-8"))

    def test_counts_add_up_by_kind_plugin_and_event(self):
        new, _ = self.machines()
        stderr, s = self.merge(new, new)
        self.assertEqual(s["hook_failures"]["cancelled_timeout"], {"(unattributed)": {"PreToolUse": 2}})
        self.assertEqual(s["hook_failures"]["unexpected"], {})
        self.assertNotIn("hook_failures", stderr)

    def test_a_kind_this_version_does_not_know_is_shown(self):
        new, _ = self.machines()
        data = json.loads(new.read_text(encoding="utf-8"))
        data["hook_failures"]["future_kind"] = {"code-review": {"Stop": 4}}
        new.write_text(json.dumps(data), encoding="utf-8")
        self.merge(new, new)
        md = (self.out / "summary.md").read_text(encoding="utf-8")
        self.assertIn("| future_kind | 8 |", md)
        self.assertIn("| future_kind | code-review | 0 | 8 | 8 |", md)

    def test_a_machine_that_did_not_count_failures_is_named(self):
        new, old = self.machines()
        stderr, s = self.merge(new, old)
        self.assertIn("2 番目の summary に hook_failures が無い", stderr)
        self.assertNotIn("skill_routes", stderr)
        self.assertEqual(s["hook_failures"]["cancelled_timeout"], {"(unattributed)": {"PreToolUse": 1}})

    def test_a_machine_that_lacks_one_usage_field_is_named(self):
        new, _ = self.machines()
        data = json.loads(new.read_text(encoding="utf-8"))
        del data["procedures"]
        old = Path(self.tmp.name) / "no-procedures.json"
        old.write_text(json.dumps(data), encoding="utf-8")
        stderr, _ = self.merge(new, old)
        self.assertRegex(stderr, r"WARN: 2 番目の summary に .*\bprocedures\b.* が無い")

    def test_no_machine_counted_failures_leaves_the_section_out(self):
        _, old = self.machines()
        stderr, s = self.merge(old, old)
        self.assertNotIn("hook_failures", s)
        self.assertNotIn("hook_failures", stderr)
        self.assertNotIn("hook の失敗", (self.out / "summary.md").read_text(encoding="utf-8"))


class Procedures(Base):
    def write(self, rows, **kw):
        """bash / auto_merge / call が返す [呼び出しの行, 結果の行] を並べ直して書く."""
        return super().write([x for r in rows for x in (r if isinstance(r, list) else [r])], **kw)

    def call(self, name, inp, tid, out="", error=False, ts=None):
        """tool の呼び出しと結果の 2 行。is_error は Bash ならいつも、MCP の tool なら失敗のときだけ付く（m1 の記録の形）."""
        kw = {"ts": ts} if ts else {}
        result = tool_result(tid, out, **kw)
        if error or name == "Bash":
            result["message"]["content"][0]["is_error"] = error
        return [assistant(tool_use(name, tid, inp), **kw), result]

    def bash(self, cmd, tid="b", out="", **kw):
        return self.call("Bash", {"command": cmd}, tid, out, **kw)

    def auto_merge(self, n, tid="a", enabled=True, **kw):
        return self.call("mcp__ccd_pr__set_auto_merge", {"enabled": enabled, "url": pr_url(n), "merge_method": "merge"},
                         tid, [{"type": "text", "text": f"Auto-merge is enabled for o/claude-plugins#{n}"}], **kw)

    def procedures(self, *args):
        return self.summary(*args)["procedures"]

    def test_three_procedures(self):
        self.write([
            human("作業して"),
            self.bash("git commit -m x", "c1"),
            skill("dev-workflow:git-commit-helper"),
            self.bash("cd /r/claude-plugins && git -C /r/claude-plugins commit -m y", "c2"),
            self.bash("git commit-tree abc", "c3"),
            self.bash("gh issue view 1 --json title,body,comments", "i1"),
            self.bash("gh issue view 2 --comments", "i2"),
            self.bash("gh issue view 3 --json state", "i3"),
            self.bash("gh pr create --fill", "p1", pr_url(1) + "\n"),
            self.auto_merge(1),
        ], session="s1", slug=PLUGINS_SLUG)
        self.write([human("作業して"), self.call("mcp__github__create_pull_request", {"title": "t"}, "p2",
                                             json.dumps({"number": 2, "html_url": pr_url(2)}))],
                   session="s2", slug=PLUGINS_SLUG)
        self.write([human("作業して"), self.bash("git commit -m z"), self.bash("gh pr create", out=pr_url(3))], session="s3")
        self.assertEqual(self.summary()["procedures"], {
            "commit_via_helper": {"met": 1, "total": 2}, "issue_view_json": {"met": 1, "total": 2},
            "pr_auto_merge": {"met": 1, "total": 2}})
        self.assertIn("| pr_auto_merge | 1 | 2 | 50% |", (self.out / "summary.md").read_text(encoding="utf-8"))

    def test_strings_in_heredocs_and_quotes_are_not_commands(self):
        self.write([
            human("作業して"),
            self.bash("python3 - <<'EOF'\nrun('gh issue view 1')\ngit commit -m x\nEOF", "h1"),
            self.bash("echo 'gh pr create' && echo \"git commit\"", "h2"),
            self.bash("cat > f <<EOF\ngh pr create\nEOF\ngh issue view 2 --comments", "h3"),
            self.bash("GIT_EDITOR=true git -c core.editor=true commit --amend", "h4"),
            self.bash("for n in 1 2; do /opt/homebrew/bin/gh issue view $n --json body; done", "h5"),
        ], slug=PLUGINS_SLUG)
        self.assertEqual(self.summary()["procedures"], {
            "commit_via_helper": {"met": 0, "total": 1}, "issue_view_json": {"met": 1, "total": 2},
            "pr_auto_merge": {"met": 0, "total": 0}})

    def test_commits_in_throwaway_and_other_repos_are_out_of_scope(self):
        self.write([
            human("作業して"),
            self.bash("cd $T && git init -q && git commit -qm init", "t1"),
            self.bash("git -c user.email=a@b commit -qm base", "t2"),
            self.bash("cd ~/.claude/review-metrics && git commit -qm vocab", "t3"),
            self.bash("git -C /x/other commit -m y", "t4"),
            self.bash("cd /Users/x/claude-plugins && git commit -m z", "t5"),
            self.bash("cd .claude-plugin/scripts/tests && git commit -m r", "t6"),
            self.bash('cd "/Users/x/claude-plugins" && git commit -m q', "t7"),
            self.bash("git commit -m a && cd /tmp", "t8"),
            self.bash('echo "x; cd /tmp"; git commit -m e', "t9"),
        ], slug=PLUGINS_SLUG)
        # t5〜t9 は repo の中（絶対パスに claude-plugins / 相対パス / 引用符つき / commit の後の cd / 文字列の中の cd）
        self.assertEqual(self.summary()["procedures"]["commit_via_helper"], {"met": 0, "total": 5})

    def test_commit_command_parsing_edge_cases(self):
        self.write([
            human("作業して"),
            self.bash("cat <<EOF > msg.txt && git commit -F msg.txt\nbody\nEOF", "h1"),
            self.bash("tr a b <<<x\ngit commit -m y", "h2"),
            self.bash("cd /tmp/x && ls\ncd /Users/y/claude-plugins && git commit -m z", "h3"),
            self.bash("cd /Users/y/claude-plugins && ls; cd /tmp/x && git commit -m w", "h4"),
            self.bash("gh issue view 12 --comments; gh pr view 3 --json body", "h5"),
        ], slug=PLUGINS_SLUG)
        p = self.summary()["procedures"]
        self.assertEqual(p["commit_via_helper"], {"met": 0, "total": 3})  # h4 は最後の cd が外
        self.assertEqual(p["issue_view_json"], {"met": 0, "total": 1})

    def test_auto_merge_in_a_resumed_session_counts_for_the_original_pr(self):
        create, created = self.bash("gh pr create --fill", "p1", pr_url(1))
        shared = [human("作業して", uuid="u1"), {**create, "uuid": "u2"}, {**created, "uuid": "u3"}]
        self.write(shared, session="a", slug=PLUGINS_SLUG)
        self.write(shared + self.auto_merge(1), session="b", slug=PLUGINS_SLUG)
        self.assertEqual(self.summary()["procedures"]["pr_auto_merge"], {"met": 1, "total": 1})

    def test_failed_calls_are_not_counted(self):
        self.write([
            human("作業して"),
            self.bash("git commit -m a", "c1", "Exit code 1", error=True),
            self.bash("gh issue view 1 --comments", "i1", "Exit code 1", error=True),
            self.bash("gh pr create --fill", "p1", f"Exit code 1\na pull request already exists:\n{pr_url(1)}", error=True),
            self.bash("gh pr create --fill", "p2", pr_url(2)),
            self.auto_merge(2, error=True),
        ], slug=PLUGINS_SLUG)
        self.assertEqual(self.procedures(), {
            "commit_via_helper": {"met": 0, "total": 0}, "issue_view_json": {"met": 0, "total": 0},
            "pr_auto_merge": {"met": 0, "total": 1}})

    def test_calls_without_a_result_are_not_counted(self):
        call_only = [self.bash("git commit -m a", "c1")[0], self.bash("gh issue view 1 --json body", "i1")[0],
                     self.bash("gh pr create --fill", "p1")[0]]
        self.write([human("作業して"), *call_only, self.bash("gh pr create --fill", "p2", pr_url(2)), self.auto_merge(2)[0]],
                   slug=PLUGINS_SLUG)
        self.assertEqual(self.procedures(), {
            "commit_via_helper": {"met": 0, "total": 0}, "issue_view_json": {"met": 0, "total": 0},
            "pr_auto_merge": {"met": 0, "total": 1}})

    def test_auto_merge_counts_only_for_the_pr_it_points_to(self):
        self.write([
            human("作業して"),
            self.bash("gh pr create --fill", "p1", pr_url(1)),
            self.bash("gh pr create --fill", "p2", pr_url(2)),
            self.auto_merge(2),
            self.auto_merge(99, "a2"),  # このセッションで作っていない PR
        ], slug=PLUGINS_SLUG)
        self.assertEqual(self.procedures()["pr_auto_merge"], {"met": 1, "total": 2})

    def test_auto_merge_from_an_unrelated_session_does_not_count(self):
        self.write([human("作業して"), self.bash("gh pr create --fill", "p1", pr_url(1))], session="a", slug=PLUGINS_SLUG)
        self.write([human("作業して"), self.auto_merge(1)], session="b", slug=PLUGINS_SLUG)
        self.assertEqual(self.procedures()["pr_auto_merge"], {"met": 0, "total": 1})

    def test_last_successful_auto_merge_setting_decides(self):
        self.write([
            human("作業して"),
            self.bash("gh pr create --fill", "p1", pr_url(1)),
            self.auto_merge(1, "a1"), self.auto_merge(1, "a2", enabled=False), self.auto_merge(1, "a3"),
            self.bash("gh pr create --fill", "p2", pr_url(2)),
            self.auto_merge(2, "a4"), self.auto_merge(2, "a5", enabled=False), self.auto_merge(2, "a6", error=True),
        ], slug=PLUGINS_SLUG)
        self.assertEqual(self.procedures()["pr_auto_merge"], {"met": 1, "total": 2})

    def test_created_pr_is_taken_from_the_line_with_only_its_url(self):
        self.write([
            human("作業して"),
            # ほかの出力に混ざった PR の URL は、作った PR ではない
            self.bash("cat notes.md; gh pr create --fill", "p1", f"前の PR は {pr_url(8)} を見る\n{pr_url(1)}\n"),
            self.auto_merge(1, "a1"),
            # どれが作った PR か決められない回は数えない
            self.bash("gh pr list --json url -q '.[].url'; gh pr create --fill", "p2", f"{pr_url(9)}\n{pr_url(2)}"),
            self.bash("gh pr create --fill >/dev/null", "p3"),
        ], slug=PLUGINS_SLUG)
        self.assertEqual(self.procedures()["pr_auto_merge"], {"met": 1, "total": 1})

    def test_every_pr_created_in_a_loop_is_counted(self):
        self.write([
            human("作業して"),
            self.bash("for b in a b; do gh pr create --head $b --fill; done", "p1", f"{pr_url(1)}\n{pr_url(2)}\n"),
            self.bash("cat heads | xargs -n1 gh pr create --fill --head", "p2", f"{pr_url(3)}\n{pr_url(4)}\n"),
            self.bash("if true; then for a in x y; do echo; done; for a in x y; do for b in z; do echo; done; "
                      "gh pr create --head $a; done; fi", "p4", f"{pr_url(6)}\n{pr_url(7)}\n"),
            self.auto_merge(2),
            # 作成がループの外なら、URL の数で決める
            self.bash("for n in 8 9; do gh pr view $n --json url -q .url; done; gh pr create --fill", "p3",
                      f"{pr_url(8)}\n{pr_url(9)}\n{pr_url(5)}"),
            self.bash("for n in 8 9; do gh pr view $n & done; wait; gh pr create --fill", "p5",
                      f"{pr_url(8)}\n{pr_url(9)}\n{pr_url(5)}"),
        ], slug=PLUGINS_SLUG)
        self.assertEqual(self.procedures()["pr_auto_merge"], {"met": 1, "total": 6})

    def test_copied_older_setting_does_not_override_the_last_one(self):
        def at(rows, uuid, ts):
            return [{**row, "uuid": f"{uuid}{i}", "timestamp": ts} for i, row in enumerate(rows)]

        created = at(self.bash("gh pr create --fill", "p1", pr_url(1)), "c", "2026-11-01T00:00:01Z")
        enabled = at(self.auto_merge(1, "a1"), "e", "2026-11-01T00:00:02Z")
        disabled = at(self.auto_merge(1, "a2", enabled=False), "d", "2026-11-01T00:00:03Z")
        for name, first, second in (("copy-last", created + enabled + disabled, created + enabled),
                                    ("copy-first", created + enabled, created + enabled + disabled)):
            with self.subTest(name):
                self.write(first, session="a", slug=PLUGINS_SLUG)
                self.write(second, session="b", slug=PLUGINS_SLUG)
                self.assertEqual(self.procedures()["pr_auto_merge"], {"met": 0, "total": 1})

    def test_help_and_dry_run_are_not_counted(self):
        self.write([
            human("作業して"),
            self.bash("gh pr create --help 2>&1 | grep attach; gh pr list --json url -q '.[].url'", "p1", pr_url(1)),
            self.bash("gh pr create --fill \\\n  --dry-run", "p2", pr_url(2)),
            self.bash("git commit --dry-run -m a; git commit -h; x=$(gh issue view --help)", "c1"),
            # 本文とコメントの中の語は引数ではない
            self.bash('git commit -m "-h"', "c2"),
            self.bash("git commit -m '#758: a' # --dry-run は済み; git commit -m b", "c3"),
        ], slug=PLUGINS_SLUG)
        self.assertEqual(self.procedures(), {
            "commit_via_helper": {"met": 0, "total": 2}, "issue_view_json": {"met": 0, "total": 0},
            "pr_auto_merge": {"met": 0, "total": 0}})

    def test_every_command_in_one_bash_is_counted(self):
        self.write([
            human("作業して"),
            self.bash("gh issue view 1 --json body; gh issue view 2 --comments\ngh issue view 3 --json state", "i1"),
            self.bash("git add a && git commit -m a && git add b && git commit -m b; cd /tmp/x && git commit -m c", "c1"),
            self.bash("gh pr create --head a --fill && gh pr create --head b --fill", "p1", f"{pr_url(1)}\n{pr_url(2)}\n"),
            self.auto_merge(2),
        ], slug=PLUGINS_SLUG)
        self.assertEqual(self.procedures(), {
            "commit_via_helper": {"met": 0, "total": 2}, "issue_view_json": {"met": 1, "total": 2},
            "pr_auto_merge": {"met": 1, "total": 2}})

    def test_arguments_on_a_continued_line_are_read(self):
        self.write([
            human("作業して"),
            self.bash("gh issue view 1 \\\n  --json body", "i1"),
            self.bash("gh issue view 1 --json title,\\\nbody", "i2"),
        ], slug=PLUGINS_SLUG)
        self.assertEqual(self.procedures()["issue_view_json"], {"met": 2, "total": 2})

    def test_arguments_after_a_command_substitution_are_read(self):
        self.write([
            human("作業して"),
            self.bash("gh issue view $(cat n | head -1) --json title,body", "i1"),
            self.bash("x=$(gh issue view 2 --comments) --json body", "i2"),  # 閉じ括弧の後は別のコマンド
            self.bash("gh pr create --head $(git branch --show-current) --dry-run", "p1", pr_url(1)),
        ], slug=PLUGINS_SLUG)
        p = self.procedures()
        self.assertEqual(p["issue_view_json"], {"met": 1, "total": 2})
        self.assertEqual(p["pr_auto_merge"], {"met": 0, "total": 0})

    def test_commands_after_shell_words_and_repo_option_are_found(self):
        self.write([
            human("作業して"),
            self.bash("if git commit -m a; then echo ok; fi", "c1"),
            self.bash("! git commit -m b", "c2"),
            self.bash("{ git commit -m c; }", "c3"),
            self.bash("gh -R o/r issue view 1 --json body", "i1"),
            self.bash("gh issue --repo=o/r view 2 --json body", "i2"),
            self.bash("echo 3 4 | xargs -n 1 gh issue view --json body", "i3"),
            self.bash("echo 5 | xargs -I{} gh issue view {} --json body", "i4"),
            self.bash("echo 6 | xargs -d ',' gh issue view --json body", "i6"),
            self.bash("gh -Ro/r issue view 7 --json body", "i7"),
            self.bash("echo gh -R o/r issue view 6", "i5"),  # コマンドの位置にない
        ], slug=PLUGINS_SLUG)
        p = self.procedures()
        self.assertEqual(p["commit_via_helper"], {"met": 0, "total": 3})
        self.assertEqual(p["issue_view_json"], {"met": 6, "total": 6})

    def test_retry_after_or_is_one_command(self):
        self.write([
            human("作業して"),
            self.bash("git commit -m a || git commit -m a", "c1"),
            self.bash("git diff --quiet || git commit -m b", "c2"),
            self.bash("git commit -m c || true; git commit -m d", "c3"),
            self.bash("git commit -m e 2>&1 || git commit -m e", "c4"),
            self.bash("git commit --dry-run -m f || git commit -m f", "c5"),
            self.bash("gh issue view 1 2>&1 --json body", "i1"),
        ], slug=PLUGINS_SLUG)
        p = self.procedures()
        self.assertEqual(p["commit_via_helper"], {"met": 0, "total": 6})
        self.assertEqual(p["issue_view_json"], {"met": 1, "total": 1})

    def test_quotes_inside_a_command_substitution_do_not_hide_later_commands(self):
        self.write([
            human("作業して"),
            self.bash("git commit -m \"$(printf \"fix # 758\")\" && git commit -m b", "c1"),
            self.bash("git commit -m 'don'\\''t' && git commit -m 'b'", "c2"),
            self.bash("echo \"cost $( \" && git commit -m c", "c3"),  # 閉じない `$(` は文字として読む
        ], slug=PLUGINS_SLUG)
        self.assertEqual(self.procedures()["commit_via_helper"], {"met": 0, "total": 5})

    def test_a_commit_written_inside_quotes_is_not_counted(self):
        """引用符の中の文は、`;` や `&&` を含んでいても実行されたコマンドではない."""
        inner = ("; git commit -m b", "&& git commit -m b")
        # 中身の長さが奇数・偶数のどちらでも、閉じ引用符の位置を読み違えない
        quoted = [f"echo {q}{pad}{i}{q}" for q in "'\"" for pad in ("", "x") for i in inner]
        quoted += [f'echo "a \\" {i}"' for i in inner]  # `\"` は引用を閉じない
        self.write([human("作業して"), *(self.bash(c, f"q{i}") for i, c in enumerate(quoted))], slug=PLUGINS_SLUG)
        self.assertEqual(self.procedures()["commit_via_helper"], {"met": 0, "total": 0})
        # 同じ文でも、引用符の外なら数える
        self.write([human("作業して"), *(self.bash("echo x " + i, f"c{n}") for n, i in enumerate(inner))], slug=PLUGINS_SLUG)
        self.assertEqual(self.procedures()["commit_via_helper"], {"met": 0, "total": 2})

    def test_directory_of_another_command_does_not_apply_to_the_commit(self):
        self.write([
            human("作業して"),
            self.bash("git -C /tmp/x commit -m a; git commit -m b", "c1"),
            self.bash("(cd /tmp/x && git commit -m a) && git commit -m b", "c2"),
            self.bash("cd /tmp/x && (git commit -m a)", "c3"),
        ], slug=PLUGINS_SLUG)
        self.assertEqual(self.procedures()["commit_via_helper"], {"met": 0, "total": 2})

    def test_call_copied_while_running_is_counted_once(self):
        call, result = self.bash("git commit -m a && gh pr create --fill", "b1", pr_url(1))
        call["uuid"], result["uuid"] = "u1", "u2"
        self.write([call], session="a", slug=PLUGINS_SLUG)
        for session in ("b", "c"):
            self.write([call, result], session=session, slug=PLUGINS_SLUG)
        p = self.procedures()
        self.assertEqual(p["commit_via_helper"], {"met": 0, "total": 1})
        self.assertEqual(p["pr_auto_merge"], {"met": 0, "total": 1})

    def test_pr_created_by_mcp_is_taken_from_html_url(self):
        out = json.dumps({"html_url": pr_url(2), "body": f"follow-up of {pr_url(1)}"})
        self.write([human("作業して"), self.call("mcp__github__create_pull_request", {}, "p1", out)], slug=PLUGINS_SLUG)
        self.assertEqual(self.procedures()["pr_auto_merge"], {"met": 0, "total": 1})

    def test_commit_skill_of_another_plugin_is_not_the_helper(self):
        self.write([human("作業して"), skill("other-plugin:commit"), self.bash("git commit -m a")], slug=PLUGINS_SLUG)
        self.assertEqual(self.summary()["procedures"]["commit_via_helper"], {"met": 0, "total": 1})

    def test_helper_by_slash_and_short_name(self):
        self.write([human("<command-name>/dev-workflow:commit</command-name>"), self.bash("git commit -m a")],
                   session="a", slug=PLUGINS_SLUG)
        self.write([human("作業して"), skill("git-commit-helper"), self.bash("git commit -m b")],
                   session="b", slug=PLUGINS_SLUG)
        self.assertEqual(self.summary()["procedures"]["commit_via_helper"], {"met": 2, "total": 2})

    def test_only_this_repo_and_its_worktrees_are_in_scope(self):
        rows = [human("作業して"), self.bash("git commit -m a")]
        self.write(rows, session="a", slug="-Users-x-my-claude-plugins-fork")
        self.write(rows, session="b", slug=PLUGINS_SLUG + "--claude-worktrees-feat-1")
        self.assertEqual(self.summary()["procedures"]["commit_via_helper"], {"met": 0, "total": 1})

    def test_helper_before_the_window_counts_and_commits_outside_do_not(self):
        self.write([human("作業して", ts="2026-10-01T00:00:00Z"),
                    assistant(tool_use("Skill", "k", {"skill": "dev-workflow:commit"}), ts="2026-10-01T00:00:01Z"),
                    self.bash("git commit -m a", "c0", ts="2026-10-01T00:00:02Z"),
                    self.bash("git commit -m b", "c1", ts="2026-11-01T00:00:00Z")],
                   slug=PLUGINS_SLUG)
        self.assertEqual(self.summary("--since", "2026-10-15")["procedures"]["commit_via_helper"], {"met": 1, "total": 1})

    def test_procedures_add_up_in_merge(self):
        rows = [human("作業して"), self.bash("gh issue view 1 --json body")]
        self.write(rows, session="m1", slug="-Users-m1-claude-plugins")
        self.write(rows, session="m2", slug="-Users-m2-claude-plugins")
        outs = []
        for label in ("m1", "m2"):
            out = Path(self.tmp.name) / label
            subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root), "--out", str(out),
                            "--project", f"{label}-claude"], check=True, capture_output=True, timeout=60)
            outs.append(str(out / "summary.json"))
        self.run_script("--merge", *outs)
        s = json.loads((self.out / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(s["procedures"]["issue_view_json"], {"met": 2, "total": 2})
        self.assertEqual(s["procedures_version"], 2)

    def test_merge_warns_when_the_counting_versions_differ(self):
        self.write([human("作業して"), self.bash("gh issue view 1 --json body")], slug=PLUGINS_SLUG)
        new = self.summary()
        old = {k: v for k, v in new.items() if k != "procedures_version"}  # 版の欄が無い、前の数え方の集計
        paths = []
        for name, body in (("new", new), ("new2", new), ("old", old)):
            paths.append(Path(self.tmp.name) / f"{name}.json")
            paths[-1].write_text(json.dumps(body), encoding="utf-8")
        self.assertNotIn("数え方の版", self.run_script("--merge", str(paths[0]), str(paths[1])).stderr)
        self.assertIn("数え方の版が揃っていない", self.run_script("--merge", str(paths[0]), str(paths[2])).stderr)
        mixed = json.loads((self.out / "summary.json").read_text(encoding="utf-8"))
        self.assertIsNone(mixed["procedures_version"])
        paths[0].write_text(json.dumps(mixed), encoding="utf-8")
        self.assertIn("数え方の版が揃っていない", self.run_script("--merge", str(paths[0]), str(paths[0])).stderr)


class HookCommands(unittest.TestCase):
    def test_exec_form_ambiguity_and_broken_files(self):
        mod = load_script()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)

            def put(plugin, body):
                (root / plugin / "hooks").mkdir(parents=True)
                (root / plugin / "hooks" / "hooks.json").write_text(body, encoding="utf-8")

            def hooks(*cmds):
                return json.dumps({"hooks": {"SessionStart": [{"hooks": list(cmds)}]}})

            put("a", hooks({"type": "command", "command": "bash", "args": ["${CLAUDE_PLUGIN_ROOT}/hooks/scripts/a.sh"]},
                           {"type": "command", "command": "bash", "args": ["${CLAUDE_PLUGIN_ROOT}/hooks/scripts/dup.sh"]},
                           {"type": "command", "command": "bash", "args": ["${CLAUDE_PLUGIN_ROOT}/hooks/scripts/dup.sh"]},
                           {"type": "command"}, "not-a-dict",  # command の無い要素は読み飛ばす
                           {"type": "command", "command": "sh", "args": ["x.sh", 1]}))  # 文字列でない args はつながない
            put("a2", "{broken")  # a の直後に読む壊れたファイル。a の中身を使い回さない
            put("b", hooks({"type": "command", "command": 'bash "${CLAUDE_PLUGIN_ROOT}/hooks/scripts/b.sh"'},
                           {"type": "command", "command": "bash", "args": ["${CLAUDE_PLUGIN_ROOT}/hooks/scripts/common.sh"]}))
            put("c", hooks({"type": "command", "command": "bash", "args": ["${CLAUDE_PLUGIN_ROOT}/hooks/scripts/common.sh"]}))
            put("d", "{broken")
            with mock.patch.dict(os.environ, git_env.scrub(), clear=True):
                got = mod.load_hook_commands(root)
            self.assertEqual(got, {
                "bash ${CLAUDE_PLUGIN_ROOT}/hooks/scripts/a.sh": "a",
                "bash ${CLAUDE_PLUGIN_ROOT}/hooks/scripts/dup.sh": "a",
                "sh": "a",
                "bash ${CLAUDE_PLUGIN_ROOT}/hooks/scripts/b.sh": "b",
            })
            # 履歴の中の壊れた hooks.json も、前のファイルの中身を使い回さずに読み飛ばす
            ok = json.dumps({"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "old.sh"}]}]}})
            empty = Path(d) / "empty"
            empty.mkdir()
            self.assertEqual(mod.load_hook_commands(empty, removed=[("x", ok), ("y", "{broken")]), {"old.sh": "x"})

    def test_hooks_of_removed_plugins_make_commands_ambiguous(self):
        mod = load_script()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            env = git_env.scrub(**GIT_TEST_ENV)

            def git(*a):
                subprocess.run(["git", *a], cwd=root, env=env, check=True, capture_output=True)

            def put(plugin, *scripts):
                (root / plugin / "hooks").mkdir(parents=True, exist_ok=True)
                hooks = [{"type": "command", "command": "bash", "args": [f"${{CLAUDE_PLUGIN_ROOT}}/hooks/scripts/{x}"]}
                         for x in scripts]
                (root / plugin / "hooks" / "hooks.json").write_text(
                    json.dumps({"hooks": {"SessionStart": [{"hooks": hooks}]}}), encoding="utf-8")

            git("init", "-q")
            put("new", "rules.sh", "own.sh")
            put("old", "rules.sh")
            put("evals/fixture", "own.sh")  # 直下でない hooks.json は消えても持ち主に数えない
            git("add", "-A")
            git("commit", "-qm", "a")
            git("rm", "-rq", "old", "evals")
            git("commit", "-qm", "b")
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(mod.load_hook_commands(root), {"bash ${CLAUDE_PLUGIN_ROOT}/hooks/scripts/own.sh": "new"})

    def test_commands_of_past_versions_keep_their_owner(self):
        mod = load_script()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            env = git_env.scrub(**GIT_TEST_ENV)

            def git(*a):
                subprocess.run(["git", *a], cwd=root, env=env, check=True, capture_output=True)

            def put(plugin, *cmds, broken=False):
                (root / plugin / "hooks").mkdir(parents=True, exist_ok=True)
                body = json.dumps({"hooks": {"PreToolUse": [{"hooks": [
                    {"type": "command", "command": c} for c in cmds]}]}}, ensure_ascii=False)
                (root / plugin / "hooks" / "hooks.json").write_text("{broken" if broken else body, encoding="utf-8")
                git("add", "-A")
                git("commit", "-qm", "x")

            git("init", "-q")
            put("a", "one.sh", "日本語.sh", "both.sh", "moved.sh")
            put("b", "both.sh", "b.sh")
            put("a", broken=True)
            put("a", "merged.sh")
            put("b", "b.sh", "moved.sh")
            with mock.patch.dict(os.environ, env, clear=True):
                got = mod.load_hook_commands(root)
            # both.sh は過去に 2 つのプラグインが持っていたので引かない。moved.sh は今の持ち主のまま
            self.assertEqual(got, {"one.sh": "a", "日本語.sh": "a", "merged.sh": "a", "b.sh": "b", "moved.sh": "b"})

    def test_shallow_clone_warns(self):
        mod = load_script()
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "src", Path(d) / "dst"
            src.mkdir()
            env = git_env.scrub(**GIT_TEST_ENV)

            def git(*a, cwd=src):
                subprocess.run(["git", *a], cwd=cwd, env=env, check=True, capture_output=True)

            git("init", "-q")
            for i in range(2):
                (src / "a.txt").write_text(str(i), encoding="utf-8")
                git("add", "-A")
                git("commit", "-qm", str(i))
            git("clone", "-q", "--depth", "1", f"file://{src}", str(dst), cwd=d)
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertIsNone(mod.shallow_warning(src))
                self.assertIn("hook の注入と失敗の持ち主", mod.shallow_warning(dst) or "")


if __name__ == "__main__":
    unittest.main()

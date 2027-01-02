#!/usr/bin/env python3
"""guardrail-protect の PreToolUse(Bash) の入口 `bash-guards.sh` の回帰テスト（GitHub issue #884）.

検査ごとの判定は `test_guardrail_protect_hooks.py` / `test_guardrail_protect_public_leak.py` が
スクリプトを直接叩いて見る。ここで見るのは入口の受け持ちだけ:
  - どの検査を起動するか（狭いと、検査が何も出さずに抜ける）
  - 2 つ以上の検査が当たった回に、理由と知らせが欠けないか
  - 検査や入口が失敗した回に、ほかの検査が動き、公開につながる入力は止まるか
どれも、検査を stub に差し替えたプラグインの写しで見る。本物の検査との一致は `RealGuardsTest` が見る。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hook_harness import ROOT, HookResult, HookTestCase, TempGitRepo

PLUGIN_ROOT = ROOT / "guardrail-protect"

#: 入口が起動する順。止める理由と知らせもこの順に出す
GUARDS = ("public-leak-guard", "pre-commit-guard", "gh-ref-guard", "hook-isolation-guard",
          "gh-read-guard", "transcript-count-guard", "zsh-trap-guard", "branch-drift-guard")

#: 起動を記録し、`$STUB_DIR/<検査>.{out,err,rc}` があればそのとおりに振る舞う。`.hang` があれば子を待って固まる。
#: `.kill` があれば、固まった検査の子が動き、入口が見張りを始める（`watching` ができる）のを待ってから、入口を強制終了する
STUB = '''#!/usr/bin/env bash
name=$(basename "$0" .sh)
cat > "$STUB_DIR/$name.in"
if [ -f "$STUB_DIR/$name.out" ]; then cat "$STUB_DIR/$name.out"; fi
if [ -f "$STUB_DIR/$name.err" ]; then cat "$STUB_DIR/$name.err" >&2; fi
if [ -f "$STUB_DIR/$name.hang" ]; then sleep 60 & echo "$!" > "$STUB_DIR/$name.child"; wait; fi
if [ -f "$STUB_DIR/$name.kill" ]; then
  for _ in $(seq 100); do if [ -f "$STUB_DIR/watching" ] && cat "$STUB_DIR"/*.child > /dev/null 2>&1; then break; fi; sleep 0.1; done
  kill -KILL "$PPID"
fi
if [ -f "$STUB_DIR/$name.rc" ]; then exit "$(cat "$STUB_DIR/$name.rc")"; fi
exit 0
'''


def context(text: str) -> str:
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": text}})


ASK = json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                         "permissionDecisionReason": "確認の理由"}})


class StubbedEntryBase(HookTestCase):
    PLUGIN = "guardrail-protect"
    SCRIPT = "hooks/scripts/bash-guards.sh"

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.copy = self.tmp / "plugin"
        scripts = self.copy / "hooks" / "scripts"
        scripts.mkdir(parents=True)
        shutil.copytree(PLUGIN_ROOT / "hooks" / "lib", self.copy / "hooks" / "lib")
        shutil.copy(PLUGIN_ROOT / self.SCRIPT, scripts)
        for name in GUARDS:
            (scripts / f"{name}.sh").write_text(STUB, encoding="utf-8")
        self.stub = self.tmp / "stub"
        self.stub.mkdir()

    @property
    def plugin_root(self) -> Path:
        return self.copy

    def guard(self, name: str, out: str = "", err: str = "", rc: int = 0) -> None:
        for ext, value in (("out", out), ("err", err)):
            if value:
                (self.stub / f"{name}.{ext}").write_text(value + "\n", encoding="utf-8")
        (self.stub / f"{name}.rc").write_text(str(rc), encoding="utf-8")

    def entry(self, command: str | None = None, raw: str | None = None, **env: str) -> HookResult:
        for f in self.stub.glob("*.in"):
            f.unlink()
        base = {"STUB_DIR": str(self.stub), "SHELL": "/bin/zsh", "CLAUDE_CODE_SHELL": "",
                "GUARDRAIL_SENSITIVE_DICT": "", "GUARDRAIL_PUBLIC_LEAK_CONFIG": "",
                "CLAUDE_REVIEW_CONFIG_DIR": "", "REVIEW_METRICS_CONFIG_DIR": ""}
        # cwd に github、transcript_path に .claude/projects を入れ、これらの欄の中身では検査が起動しないことも見る
        payload = None if raw is not None else self.bash_payload(
            command or "", cwd="/x/github/repo", transcript_path="/h/.claude/projects/p/s.jsonl")
        return self.run_hook(payload, cwd=self.tmp, env_extra={**base, **env}, raw=raw)

    def started(self) -> list[str]:
        return [g for g in GUARDS if (self.stub / f"{g}.in").exists()]


class DispatchTest(StubbedEntryBase):
    def test_which_guards_start(self):
        leak, ref = "public-leak-guard", "gh-ref-guard"
        cases = {
            "ls -la docs": [],
            "sed -n 1,20p README.md | head -3": [],
            "git diff --stat": [leak],
            "git status --short": [leak, "zsh-trap-guard"],
            "git push": [leak, "branch-drift-guard"],
            "commit を git に": ["pre-commit-guard", leak],
            "git -c a=b merge x": [leak, "branch-drift-guard"],
            "git commit -m x": ["pre-commit-guard", leak, "branch-drift-guard"],
            "cat ~/.config/guardrail-protect/x": ["pre-commit-guard", leak],
            "ls ~/.config/claude-review": ["pre-commit-guard", leak],
            "gh pr list": [ref, leak],
            "gh pr view 1 --comments": [ref, leak, "gh-read-guard"],
            "gh run list \\\n  --commit abc": [ref, leak, "gh-read-guard"],
            # 引用符・バックスラッシュ・大文字で崩した名前は public-leak-guard が拾う
            'g"h" issue create': [leak],
            "g\\it push": [leak],
            "GH issue create": [leak],
            "bash a/hooks/scripts/b.sh": ["hook-isolation-guard"],
            "grep -c x ~/.claude/projects/p/s.jsonl": ["transcript-count-guard"],
            "cat ~/.claude/projects/p/s.jsonl": [],
            "echo a": ["zsh-trap-guard"],
            "ls --include=*.py": ["zsh-trap-guard"],
            "make |\ntail\nfalse || exit $?": ["zsh-trap-guard"],
        }
        for command, expected in cases.items():
            with self.subTest(command=command):
                res = self.entry(command)
                self.assertCountEqual(self.started(), expected)
                self.assertEqual((res.returncode, res.stdout, res.stderr), (0, "", ""))

    def test_zsh_guard_follows_the_shell_of_the_bash_tool(self):
        for env, expected in (({"SHELL": "/bin/bash"}, []), ({"SHELL": ""}, []),
                              ({"SHELL": "/bin/bash", "CLAUDE_CODE_SHELL": "/opt/zsh-5.9"}, ["zsh-trap-guard"]),
                              ({"SHELL": "/bin/zsh", "CLAUDE_CODE_SHELL": "/bin/bash"}, [])):
            with self.subTest(env=env):
                res = self.entry("echo a", **env)
                self.assertEqual(self.started(), expected)
                self.assertEqual((res.returncode, res.stdout, res.stderr), (0, "", ""))

    def test_names_taken_from_the_environment(self):
        both = ["pre-commit-guard", "public-leak-guard"]
        for name, expected in (("GUARDRAIL_SENSITIVE_DICT", both), ("CLAUDE_REVIEW_CONFIG_DIR", both),
                               ("REVIEW_METRICS_CONFIG_DIR", both),
                               ("GUARDRAIL_PUBLIC_LEAK_CONFIG", ["pre-commit-guard"])):
            with self.subTest(name=name):
                self.entry("rm /a/my-words.txt", **{name: "/a/my-words.txt/"})
                self.assertCountEqual(self.started(), expected)

    def test_the_guards_get_the_same_input(self):
        raw = json.dumps(self.bash_payload("git push # \\n 日本語 \"x\"", cwd="/x"), ensure_ascii=False)
        self.entry(raw=raw)
        for name in ("public-leak-guard", "branch-drift-guard"):
            self.assertEqual((self.stub / f"{name}.in").read_text(encoding="utf-8"), raw)

    def test_all_guards_start_when_the_input_cannot_be_read(self):
        self.entry(raw='{"tool_name":"Bash","tool_input":{"command":"gh x')
        self.assertEqual(self.started(), list(GUARDS))
        # public-leak-guard だけは入力の文字列で決まる
        self.entry(raw='{"tool_name":"Bash","tool_input":{"command":"ls')
        self.assertEqual(self.started(), list(GUARDS[1:]))
        # jq が無い環境でも、jq に頼らない public-leak-guard は動く
        path = self.path_with_only("tr", "rm")
        self.entry("git x", PATH=path)
        self.assertEqual(self.started(), list(GUARDS))


class CombineTest(StubbedEntryBase):
    ALL = "git commit -m \"$(gh pr view 1 --comments)\"; echo; grep x ~/.claude/projects/a hooks/scripts/b"

    def test_the_command_reaches_every_guard(self):
        self.entry(self.ALL)
        self.assertEqual(self.started(), list(GUARDS))

    def test_one_guard_passes_through_unchanged(self):
        self.guard("zsh-trap-guard", out=context("知らせ"))
        res = self.entry("echo a")
        self.assertEqual((res.returncode, res.stdout, res.stderr), (0, context("知らせ") + "\n", ""))
        self.guard("zsh-trap-guard", err="理由\n\n2 行目", rc=2)
        (self.stub / "zsh-trap-guard.out").unlink()
        res = self.entry("echo a")
        self.assertEqual((res.returncode, res.stdout, res.stderr), (2, "", "理由\n\n2 行目\n"))

    def test_every_reason_and_note_survives_a_block(self):
        self.guard("branch-drift-guard", err="理由 B", rc=2)
        self.guard("pre-commit-guard", err="理由 A", rc=2)
        self.guard("zsh-trap-guard", out=context("知らせ 1"))
        self.guard("gh-read-guard", out=context("知らせ 2"), err="[x:Validation] 雑音")
        self.guard("public-leak-guard", out=ASK)
        self.guard("gh-ref-guard", err="[guardrail-protect:gh-ref-guard:Unexpected] x")
        res = self.entry(self.ALL)
        self.assertEqual((res.returncode, res.stdout), (2, ""))
        self.assertEqual(res.stderr, "理由 A\n理由 B\n確認の理由\n知らせ 2\n知らせ 1\n"
                                     "[guardrail-protect:gh-ref-guard:Unexpected] x\n")
        self.assertEqual(self.started(), list(GUARDS), "止めた検査があっても、残りを最後まで動かす")

    def test_notes_and_ask_become_one_json(self):
        self.guard("zsh-trap-guard", out=context("知らせ 1"))
        self.guard("transcript-count-guard", out=context("知らせ 2"))
        self.guard("public-leak-guard", out=ASK)
        res = self.entry(self.ALL)
        self.assertEqual(res.returncode, 0)
        self.assertEqual(json.loads(res.stdout), {"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "ask",
            "permissionDecisionReason": "確認の理由", "additionalContext": "知らせ 2\n知らせ 1"}})

    def test_a_system_message_is_kept(self):
        self.guard("zsh-trap-guard", out=context("知らせ"))
        self.guard("public-leak-guard", out=json.dumps({"systemMessage": "警告"}))
        self.assertEqual(json.loads(self.entry(self.ALL).stdout), {
            "systemMessage": "警告",
            "hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "知らせ"}})

    def test_system_messages_alone_do_not_add_an_empty_output(self):
        self.guard("zsh-trap-guard", out=json.dumps({"systemMessage": "警告 1"}))
        self.guard("public-leak-guard", out=json.dumps({"systemMessage": "警告 2"}))
        self.assertEqual(json.loads(self.entry(self.ALL).stdout), {"systemMessage": "警告 2\n警告 1"})

    def test_without_a_temporary_directory_the_guards_run_one_by_one(self):
        self.guard("pre-commit-guard", err="理由 A", rc=2)
        self.guard("branch-drift-guard", err="理由 B", rc=2)
        self.guard("zsh-trap-guard", out=context("知らせ"))
        res = self.entry(self.ALL, TMPDIR=str(self.tmp / "missing"))
        self.assertEqual((res.returncode, res.stdout), (2, ""))
        self.assertEqual(res.stderr, "理由 A\n理由 B\n知らせ\n")
        self.assertEqual(self.started(), list(GUARDS))

    def test_no_temporary_files_are_left(self):
        left = self.tmp / "t"
        left.mkdir()
        self.guard("pre-commit-guard", err="理由", rc=2)
        res = self.entry(self.ALL, TMPDIR=str(left))
        self.assertEqual((res.returncode, res.stdout, res.stderr), (2, "", "理由\n"))
        self.assertEqual(list(left.iterdir()), [])

    def test_output_files_are_private_and_guards_keep_the_umask(self):
        seen = self.stub / "seen"
        script = self.copy / "hooks" / "scripts" / "zsh-trap-guard.sh"
        script.write_text('umask > "%s"\nls -l "$TMPDIR" | grep -c "^-rw-------" >> "%s"\n' % (seen, seen),
                          encoding="utf-8")
        private = self.tmp / "private"
        private.mkdir()
        before = os.umask(0o027)
        self.addCleanup(os.umask, before)
        self.entry("echo a", TMPDIR=str(private))
        self.assertEqual(seen.read_text(encoding="utf-8").split(), ["0027", "2"])


class FailureTest(StubbedEntryBase):
    def test_a_failed_guard_does_not_hide_the_others(self):
        self.guard("gh-ref-guard", err="bash: 何か", rc=1)
        self.guard("gh-read-guard", out=context("知らせ"))
        res = self.entry("gh pr view 1 --comments")
        self.assertEqual((res.returncode, res.context), (0, "知らせ"))
        self.assertEqual(res.stderr, "bash: 何か\n[guardrail-protect:gh-ref-guard:Unexpected] exit 1\n")
        self.assertEqual(json.loads(res.stdout)["systemMessage"], "[guardrail-protect] 検査が失敗した: gh-ref-guard")
        self.guard("public-leak-guard", err="理由", rc=2)
        res = self.entry("gh pr view 1 --comments")
        self.assertEqual(res.returncode, 2)
        self.assertTrue(res.stderr.startswith("理由\n知らせ\n"), res)

    def test_a_failed_guard_without_output_keeps_its_exit_code(self):
        # 1 本ずつ登録していたときと同じく、利用者に hook の失敗として見せる
        self.guard("hook-isolation-guard", rc=7)
        self.assertEqual(self.entry("cat hooks/scripts/a.sh").returncode, 7)

    def test_public_leak_guard_that_dies_blocks(self):
        self.guard("public-leak-guard", rc=137)
        for command in ("git push", "git diff"):    # 2 本のときと 1 本だけのとき
            with self.subTest(command=command):
                res = self.entry(command)
                self.assertEqual(res.returncode, 2)
                self.assertIn("rc=137", res.stderr)

    def test_a_failure_of_the_entry_blocks_only_publishing_input(self):
        """出力をまとめる jq だけが失敗する環境で、入口の fail-closed を見る."""
        fake = self.tmp / "bin"
        fake.mkdir()
        (fake / "jq").write_text('#!/bin/sh\ncase "$1" in -cs) exit 5 ;; esac\nexec %s "$@"\n'
                                 % shutil.which("jq"), encoding="utf-8")
        (fake / "jq").chmod(0o755)
        path = f"{fake}:{self.path_with_only('tr', 'rm')}"
        self.guard("zsh-trap-guard", out=context("知らせ 1"))
        self.guard("transcript-count-guard", out=context("知らせ 2"))
        command = "echo; grep x ~/.claude/projects/a"
        res = self.entry(command, PATH=path)
        self.assertEqual((res.returncode, res.stdout), (0, ""))
        self.assertIn("[guardrail-protect:bash-guards:Unexpected]", res.stderr)
        res = self.entry(command + "; git push", PATH=path)
        self.assertEqual(res.returncode, 2)
        self.assertIn("判定できないので止めた", res.stderr)


class DeadlineTest(StubbedEntryBase):
    """期限を変えた入口で、固まった検査があっても、ほかの検査の結果が残ることを見る."""

    #: 固まらない検査は、遅い CI の Mac でもこの秒数までに終わる必要がある
    DEADLINE = 4

    def setUp(self) -> None:
        super().setUp()
        self.set_deadline(self.DEADLINE)

    def set_deadline(self, seconds: int) -> None:
        text = (PLUGIN_ROOT / self.SCRIPT).read_text(encoding="utf-8")
        self.assertEqual(text.count("\ndeadline=11\n"), 1)
        (self.copy / self.SCRIPT).write_text(
            text.replace("\ndeadline=11\n", f"\ndeadline={seconds}\n"), encoding="utf-8")

    def hang(self, name: str) -> None:
        (self.stub / f"{name}.hang").touch()

    def timed(self, command: str, **env: str) -> HookResult:
        start = time.monotonic()
        res = self.entry(command, **env)
        self.assertLess(time.monotonic() - start, 15)
        return res

    def assert_child_is_gone(self, name: str) -> None:
        pid = int((self.stub / f"{name}.child").read_text())
        for _ in range(50):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.1)
        self.fail(f"{name} の子プロセスが残っている")

    def test_a_hanging_guard_does_not_lose_a_block(self):
        self.guard("public-leak-guard", err="理由", rc=2)
        self.hang("gh-ref-guard")
        for env in ({}, {"TMPDIR": str(self.tmp / "missing")}):    # 並列と、1 本ずつ
            with self.subTest(env=env):
                res = self.timed("gh pr list", **env)
                self.assertEqual(res.returncode, 2)
                self.assertTrue(res.stderr.startswith("理由\n"), res)
                self.assertIn(f"gh-ref-guard: {self.DEADLINE} 秒で終わらないので打ち切った", res.stderr)
                self.assertNotIn("Killed", res.stderr)
                self.assert_child_is_gone("gh-ref-guard")

    def test_the_deadline_ignores_seconds_in_the_environment(self):
        self.set_deadline(60)
        self.guard("public-leak-guard", err="理由", rc=2)
        for env in ({}, {"TMPDIR": str(self.tmp / "missing")}):
            with self.subTest(env=env):
                res = self.timed("git diff", SECONDS="500", **env)
                self.assertEqual((res.returncode, res.stderr), (2, "理由\n"))

    def test_guards_do_not_outlive_a_killed_entry(self):
        # 期限を `timed` の上限（15 秒）より後に置く。短いと、強制終了の前に期限で終わるか、どちらで打ち切られたかを
        # 見分けられない
        self.set_deadline(60)
        entry = self.copy / self.SCRIPT
        text, count = re.subn(r"^exec 9> >\(watch_deadline .*$", r'\g<0>\ntouch "$STUB_DIR/watching"',
                              entry.read_text(encoding="utf-8"), flags=re.M)
        self.assertEqual(count, 1)
        entry.write_text(text, encoding="utf-8")
        (self.stub / "public-leak-guard.kill").touch()
        self.hang("gh-ref-guard")
        self.assertEqual(self.timed("gh pr list").returncode, -signal.SIGKILL)
        self.assert_child_is_gone("gh-ref-guard")

    def test_the_cut_off_line_is_the_one_the_measurement_counts(self):
        source = (ROOT / ".claude-plugin/scripts/measure-interventions.py").read_text(encoding="utf-8")
        pattern = re.search(r'^GUARD_CUT_OFF = re\.compile\(r"(.+)", re\.M\)$', source, re.M).group(1)
        self.hang("gh-ref-guard")
        self.assertRegex(self.timed("gh pr list").stderr, re.compile(pattern, re.M))

    def test_the_deadline_works_without_ps(self):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        (bin_dir / "ps").write_text("#!/bin/sh\nexit 127\n", encoding="utf-8")
        (bin_dir / "ps").chmod(0o755)
        self.guard("public-leak-guard", err="理由", rc=2)
        self.hang("gh-ref-guard")
        res = self.timed("gh pr list", PATH=f"{bin_dir}:{os.environ['PATH']}")
        os.kill(int((self.stub / "gh-ref-guard.child").read_text()), signal.SIGKILL)    # ps が無いと子孫は残るので、ここで片付ける
        self.assertEqual(res.returncode, 2)
        self.assertIn(f"gh-ref-guard: {self.DEADLINE} 秒で終わらないので打ち切った", res.stderr)

    def test_the_stop_signal_never_leaks_into_the_output(self):
        self.guard("gh-read-guard", out=context("知らせ"))
        self.hang("gh-ref-guard")
        for _ in range(5):    # 見張りが先に終わった回だけ漏れうるので、繰り返す
            res = self.timed("gh pr view 1 --comments")
            self.assertNotIn("done", res.stderr)
            self.assertEqual(res.context, "知らせ")

    def test_a_hanging_guard_does_not_lose_a_note(self):
        self.guard("gh-read-guard", out=context("知らせ"))
        self.hang("gh-ref-guard")
        res = self.timed("gh pr view 1 --comments")
        self.assertEqual((res.returncode, res.context), (0, "知らせ"))
        self.assertIn("gh-ref-guard", json.loads(res.stdout)["systemMessage"])

    def test_a_hanging_public_leak_guard_blocks(self):
        self.hang("public-leak-guard")
        res = self.timed("git diff")
        self.assertEqual(res.returncode, 2)
        self.assertIn("判定できないので止めた", res.stderr)

    def test_a_long_command_does_not_slow_the_filters(self):
        self.guard("public-leak-guard", err="理由", rc=2)
        start = time.monotonic()
        res = self.entry("gh issue create; echo '" + "git com | " * 30000 + "'")
        self.assertEqual((res.returncode, res.stderr), (2, "理由\n"))
        self.assertLess(time.monotonic() - start, 8)


class RealGuardsTest(HookTestCase):
    """検査を差し替えずに、1 本ずつ動かした結果と入口の結果を比べる."""

    PLUGIN = "guardrail-protect"
    SCRIPT = "hooks/scripts/bash-guards.sh"

    def run_each(self, payload: dict, cwd: Path, env: dict) -> list[HookResult]:
        def one(name: str) -> HookResult:
            case = HookTestCase()
            case.PLUGIN, case.SCRIPT = self.PLUGIN, f"hooks/scripts/{name}.sh"
            return case.run_hook(payload, cwd=cwd, env_extra=env)
        with ThreadPoolExecutor(4) as pool:
            return list(pool.map(one, GUARDS))

    def test_same_result_as_the_guards_one_by_one(self):
        env = {"SHELL": "/bin/zsh", "CLAUDE_CODE_SHELL": ""}
        with TempGitRepo() as repo:
            for command, blocks, notes in (
                    ("ls -la docs", 0, 0),
                    ("git status --short", 0, 0),
                    ("git commit --no-verify -m x", 1, 0),
                    ("git commit --no-verify -m x; ls --include=*.py; echo 'a\\nb'", 2, 0),
                    ("gh run list --commit 66f6abb", 1, 0),
                    ("gh pr view 1 --comments", 0, 1),
                    ("gh pr view 1 --comments; grep -c '\"name\":\"Bash\"' ~/.claude/projects/p/s.jsonl", 0, 2)):
                with self.subTest(command=command):
                    payload = self.bash_payload(command, cwd=str(repo), session_id="s1")
                    each = self.run_each(payload, repo, env)
                    res = self.run_hook(payload, cwd=repo, env_extra=env)
                    reasons = [r.stderr for r in each if r.returncode == 2]
                    texts = [r.context for r in each if r.context]
                    self.assertEqual((len(reasons), len(texts)), (blocks, notes), each)
                    self.assertEqual(res.returncode, 2 if reasons else 0, res)
                    if reasons:
                        self.assertEqual(res.stderr, "".join(reasons))
                    else:
                        self.assertEqual(res.context or "", "\n".join(texts))
                        for r in (res, *each):
                            self.assertNotIn("Unexpected", r.stderr)

    def test_branch_drift_is_recorded_even_when_another_guard_blocks(self):
        with TempGitRepo() as repo:
            git = TempGitRepo.at(repo)
            git.commit("init")
            git.branch("theirs")
            record = repo / ".git" / "claude-session-branch" / "s1"
            record.parent.mkdir()
            record.write_text("mine\n", encoding="utf-8")
            payload = self.bash_payload("git commit --no-verify -m x", cwd=str(repo), session_id="s1")
            res = self.run_hook(payload, cwd=repo)
            self.assertEqual(res.returncode, 2)
            self.assertLess(res.stderr.index("Refusing to bypass git hooks"), res.stderr.index("直前: mine"))
            self.assertEqual(record.read_text(encoding="utf-8"), "theirs\n")


class RegistrationTest(unittest.TestCase):
    def test_bash_starts_only_the_entry(self):
        data = json.loads((PLUGIN_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        hooks = [h for m in data["hooks"]["PreToolUse"] if m["matcher"] == "Bash" for h in m["hooks"]]
        self.assertEqual(hooks, [{"type": "command", "command": "bash", "timeout": 15,
                                  "args": ["${CLAUDE_PLUGIN_ROOT}/hooks/scripts/bash-guards.sh"]}])

    def test_every_guard_script_is_known_here(self):
        """検査を足したら、入口とこのテストの両方に足す（pre-config-guard は Edit / Write の検査）."""
        found = {p.stem for p in (PLUGIN_ROOT / "hooks" / "scripts").glob("*-guard.sh")} - {"pre-config-guard"}
        self.assertEqual(found, set(GUARDS))

    def test_every_guard_reads_the_input_through_safe_hook(self):
        """`validate_plugin_quality.py` は hooks.json にあるスクリプトだけを見るので、入口から起動する検査はここで見る."""
        for name in GUARDS:
            text = (PLUGIN_ROOT / "hooks" / "scripts" / f"{name}.sh").read_text(encoding="utf-8")
            for call in ("safe_hook_init", "safe_hook_input"):
                with self.subTest(name=name, call=call):
                    self.assertIn(call, text)


if __name__ == "__main__":
    unittest.main()

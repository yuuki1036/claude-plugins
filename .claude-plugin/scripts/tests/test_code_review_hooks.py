#!/usr/bin/env python3
"""code-review の hook スクリプトを CLI 境界越しに叩く（`hook_harness.py`）.

`publish-guard.sh`（Stop）: `review-timing.sh start` の打点ファイルが「t0 あり・pub なし」の
ままターンが終わったら 1 回だけ鳴らす（GitHub issue #219）。**黙る条件を厚く**書く —
Stop は全ターンで走るので、暴発すると毎ターン additionalContext が注入される。

`receipt-log.sh`（PostToolUse / Bash: git commit）: commit した内容を self-review の `reviewed_tree` と照合し、
`commit:receipt_checked` を記録する（GitHub issue #429）。stdout には何も出さない。
"""

from __future__ import annotations

import fnmatch
import json
import os
import shutil
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from git_env import scrub
from hook_harness import HookTestCase, TempGitRepo


class PublishGuardTest(HookTestCase):
    PLUGIN = "code-review"
    SCRIPT = "hooks/scripts/publish-guard.sh"

    def setUp(self) -> None:
        # **TMPDIR を隔離する** — 打点ファイルは `$TMPDIR/claude-code-review-<uid>/` に置かれる
        # ので、隔離しないと開発機の実レビューの打点を読んで鳴る / 消す
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmpdir = self._tmp.name
        self._repo = TempGitRepo()
        self.repo = self._repo.__enter__()
        self.addCleanup(self._repo.__exit__, None, None, None)

    def _timing(self, *args: str, cwd: Path | None = None,
                sid: str | None = None) -> subprocess.CompletedProcess[str]:
        env = scrub(TMPDIR=self.tmpdir)
        # 実行中のセッションの id を継承させない（識別子になる / #247）
        env.pop("CLAUDE_CODE_SESSION_ID", None)
        if sid is not None:
            env["CLAUDE_CODE_SESSION_ID"] = sid
        return subprocess.run(
            ["bash", str(self.plugin_root / "scripts" / "review-timing.sh"), *args],
            cwd=str(cwd or self.repo), capture_output=True, text=True, env=env, timeout=30)

    def _stop(self, raw: str | None = None):
        return self.run_hook({"hook_event_name": "Stop"} if raw is None else None,
                             cwd=self.repo, env_extra={"TMPDIR": self.tmpdir}, raw=raw)

    def _timing_files(self) -> list[Path]:
        root = Path(self.tmpdir) / ("claude-code-review-%d" % os.getuid())
        return sorted(root.glob("review-start-*")) if root.is_dir() else []

    def test_silent_when_no_review_was_started(self):
        res = self._stop()
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr)

    def test_fires_once_when_start_has_no_publish(self):
        self.assertEqual(self._timing("start").returncode, 0)
        res = self._stop()
        self.assertTrue(res.fired, res)
        self.assertIn("publish", res.context or "")
        self.assertIn("WARN", res.stderr)
        # **2 回目は黙る**（`nag` 行で 1 回に抑える）
        again = self._stop()
        self.assertSilent(again, "同じ打点ファイルで 2 度鳴っている")
        files = self._timing_files()
        self.assertEqual(len(files), 1)
        self.assertIn("nag ", files[0].read_text())

    def test_silent_after_publish_was_marked(self):
        self._timing("start")
        self._timing("mark", "t2")
        self._timing("mark", "published")
        self.assertSilent(self._stop(), "pub があるのに鳴っている")

    def test_fires_even_if_t2_was_never_marked(self):
        """SKILL.md を読まずに走った回は `mark t2` も落ちる — `publish-pending`（t2 前提）では拾えない形."""
        self._timing("start")
        res = self._stop()
        self.assertTrue(res.fired, "t2 が無いと鳴らない（実測の落ち方を取りこぼす）")

    def test_stop_is_silent_while_agents_run(self):
        """fleet の最中（t1 あり・t2 なし）のターン終了は agent の結果待ちで、鳴らさない（#347）.

        **`nag` を書かないことまで見る** — 書くと、後で t2 の後に publish を飛ばしたときの
        PreToolUse 経路（#232）が「既に鳴らした」で黙る。
        """
        self._timing("start")
        self._timing("mark", "t1")
        res = self._stop()
        self.assertSilent(res, "agent の結果待ちのターン終了で鳴っている")
        self.assertNotIn("Unexpected", res.stderr)
        self.assertNotIn("nag ", self._timing_files()[0].read_text())
        self._timing("mark", "t2")
        self.assertTrue(self._pre("Edit").fired, "待ちの後で #232 の検知が死んでいる")

    def test_stop_fires_after_the_report_without_publish(self):
        """fleet を抜けて t2 を打った後に publish せずターンが終わったら鳴る（#219 の窓は残す）."""
        self._timing("start")
        self._timing("mark", "t1")
        self._timing("mark", "t2")
        self.assertTrue(self._stop().fired, "レポート後の publish 漏れを拾えていない")

    def test_stop_is_silent_while_a_pr_reviews_agents_run(self):
        self._timing("start", "--pr", "42")
        self._timing("mark", "t1", "--pr", "42")
        self.assertSilent(self._stop(), "review の agent 待ちで鳴っている")

    def test_a_pr_scoped_timing_file_is_also_covered(self):
        self._timing("start", "--pr", "42")
        res = self._stop()
        self.assertTrue(res.fired, res)
        self.assertIn("-pr42", res.context or "")

    def test_malformed_stdin_is_silent(self):
        self._timing("start")
        res = self._stop(raw="{not json")
        # stdin は消費するだけで判定に使わないので、壊れていても**打点の判定は変わらない**
        self.assertNotIn("Unexpected", res.stderr)

    def test_does_not_touch_the_timing_file_when_silent(self):
        self._timing("start")
        self._timing("mark", "t2")
        self._timing("mark", "published")
        before = self._timing_files()[0].read_text()
        self._stop()
        self.assertEqual(self._timing_files()[0].read_text(), before)

    # --- PreToolUse 経路（#232）: t2 後・publish 前に次のフェーズへ進むとその場で鳴る ---

    def _pre(self, tool: str, cwd: Path | None = None, session_id: str | None = None,
             tool_input: dict | None = None):
        payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input or {}}
        if session_id is not None:
            payload["session_id"] = session_id
        return self.run_hook(payload, cwd=cwd or self.repo, env_extra={"TMPDIR": self.tmpdir})

    # --- セッション単位の識別子（#247）: cd 先が混ざっても 1 レビュー = 1 ファイル ---

    SID = "aaaaaaaa-1111-2222-3333-444444444444"

    def test_pre_tool_silent_after_a_split_run_was_published(self):
        """start / publish は main、t2 は worktree で打った回（09-18 の型）。publish 済みなら鳴らない.

        toplevel 由来の識別子では worktree 側に「t2 あり・pub なし」のファイルが残り、publish の
        8 分後に誤った nag が出ていた。hook は env ではなく stdin の `session_id` で同じ識別子を作る。
        """
        wt = self._repo.worktree("wt")
        self._timing("start", sid=self.SID)
        self._timing("mark", "t2", cwd=wt, sid=self.SID)
        self._timing("mark", "published", sid=self.SID)
        # **囮**: id 無し（toplevel 由来）の wt 側に「t2 あり・pub なし」を置く。hook が stdin の
        # id を拾えないとこちらを見て鳴るので、「黙る」が id を拾えた結果だと言える
        self._timing("start", cwd=wt)
        self._timing("mark", "t2", cwd=wt)
        res = self._pre("Edit", cwd=wt, session_id=self.SID)
        self.assertSilent(res, "publish 済みなのに鳴っている（id を拾えず toplevel 側を見た）")
        self.assertNotIn("Unexpected", res.stderr)

    def test_pre_tool_still_fires_for_this_session_across_worktrees(self):
        """識別子を変えても本来の脱落（t2 あり・pub なし）は cd 先からでも拾う."""
        wt = self._repo.worktree("wt")
        self._timing("start", sid=self.SID)
        self._timing("mark", "t2", sid=self.SID)
        self.assertTrue(self._pre("Edit", cwd=wt, session_id=self.SID).fired)

    def test_session_id_is_read_from_stdin_without_jq(self):
        """jq の無い環境でも stdin の `session_id` を拾う.

        **鳴る側で測る** — 拾えなかった回は cwd の toplevel 由来の識別子に落ちてファイルが
        見つからず黙るので、「黙る」を期待にすると拾えても拾えなくても緑になる。
        """
        wt = self._repo.worktree("wt")
        self._timing("start", sid=self.SID)
        self._timing("mark", "t2", sid=self.SID)
        path = self.path_with_only("cksum", "id", "mkdir", "chmod", "date", "awk")
        res = self.run_hook({"hook_event_name": "PreToolUse", "tool_name": "Edit",
                             "tool_input": {}, "session_id": self.SID},
                            cwd=wt, env_extra={"TMPDIR": self.tmpdir, "PATH": path})
        self.assertTrue(res.fired, "jq が無いと session_id を拾えていない")
        self.assertNotIn("Unexpected", res.stderr)

    def test_stop_is_silent_after_an_aborted_review_was_discarded(self):
        """中止した review（start の後に publish せず ExitWorktree）は discard で捨てれば鳴らない.

        識別子がセッション単位になったので、worktree を抜けた後の Stop からも中止した回の
        打点ファイルが見える。捨てないと中止したレビューを publish させる誘導になる。
        """
        wt = self._repo.worktree("wt")
        self._timing("start", "--pr", "5", cwd=wt, sid=self.SID)
        stop = {"hook_event_name": "Stop", "session_id": self.SID}
        self._timing("discard", "--pr", "5", cwd=wt, sid=self.SID)
        res = self.run_hook(stop, cwd=self.repo, env_extra={"TMPDIR": self.tmpdir})
        self.assertSilent(res, "捨てた打点ファイルで鳴っている")
        self.assertEqual(self._timing_files(), [])

    def test_the_stop_message_offers_discard_for_an_aborted_review(self):
        """鳴ったときの文言に「中止したなら publish せず捨てる」経路がある."""
        self._timing("start", "--pr", "5", sid=self.SID)
        res = self.run_hook({"hook_event_name": "Stop", "session_id": self.SID},
                            cwd=self.repo, env_extra={"TMPDIR": self.tmpdir})
        self.assertTrue(res.fired)
        self.assertIn("discard", res.context or "")

    def test_stop_only_looks_at_this_sessions_files(self):
        """並行セッションの打点ファイルで鳴らない（識別子がセッション単位になったので分けられる）."""
        self._timing("start", sid="bbbbbbbb-1111-2222-3333-444444444444")
        res = self.run_hook({"hook_event_name": "Stop", "session_id": self.SID},
                            cwd=self.repo, env_extra={"TMPDIR": self.tmpdir})
        self.assertSilent(res, "別セッションの打点ファイルで鳴っている")
        mine = self.run_hook({"hook_event_name": "Stop",
                              "session_id": "bbbbbbbb-1111-2222-3333-444444444444"},
                             cwd=self.repo, env_extra={"TMPDIR": self.tmpdir})
        self.assertTrue(mine.fired, "自分のセッションの打点ファイルを拾えていない")

    def test_pre_tool_fires_once_after_t2_without_publish(self):
        self._timing("start")
        self._timing("mark", "t2")
        res = self._pre("Skill")
        self.assertFired(res, "publish")
        self.assertIn("Skill", res.context or "")
        self.assertIn("定型", res.context or "")
        self.assertIn("PreToolUse", res.stdout)  # Stop として注入すると PreToolUse では捨てられる
        self.assertSilent(self._pre("Edit"), "同じ打点ファイルで 2 度鳴っている")
        # Stop とも nag を共有する（ターン終端で重ねて鳴らさない）
        self.assertSilent(self._stop(), "PreToolUse で鳴らした後に Stop でも鳴っている")

    def test_pre_tool_fires_for_each_phase_advancing_tool(self):
        for tool in ("Edit", "Write", "MultiEdit", "NotebookEdit", "Skill", "Agent", "Task"):
            with self.subTest(tool=tool):
                for f in self._timing_files():
                    f.unlink()
                self._timing("start")
                self._timing("mark", "t2")
                self.assertTrue(self._pre(tool).fired, tool)

    def _ledger_path(self) -> str:
        env = scrub(TMPDIR=self.tmpdir)
        env.pop("CLAUDE_CODE_SESSION_ID", None)
        lib = self.plugin_root / "scripts" / "lib" / "review-paths.sh"
        return subprocess.run(
            ["bash", "-c", '. "$1" && review_paths_init "" && review_path ledger', "_", str(lib)],
            cwd=self.repo, env=env, capture_output=True, text=True, check=True).stdout.strip()

    def test_pre_tool_silent_on_the_ledger_write(self):
        """self-review Step 6.4 は publish の直前に ledger の入力ファイルを Write する（#677）.

        手順どおりの Write で鳴ると偽の警告が入り、共有の nag を使い切って、その後に publish を
        飛ばしても PreToolUse・Stop の両方が黙る。
        """
        self._timing("start")
        self._timing("mark", "t2")
        res = self._pre("Write", tool_input={"file_path": self._ledger_path(), "content": "{}"})
        self.assertSilent(res, "ledger の入力ファイルへの Write で鳴っている")
        self.assertNotIn("Unexpected", res.stderr)
        self.assertNotIn("nag ", self._timing_files()[0].read_text())
        # 本来の脱落はその後も拾う
        self.assertTrue(self._pre("Edit").fired, "ledger の Write の後に Edit で鳴らない")

    def test_pre_tool_silent_on_the_ledger_path_with_slashes_folded(self):
        """macOS の TMPDIR は末尾が `/` で、`ledger_file=` は `T//…` になる。写すときに `/` を畳んでも黙る.

        FATAL の後に値を直す Edit も手順の一部なので同じく黙る。
        """
        self.tmpdir = self.tmpdir + "/"
        self._timing("start")
        self._timing("mark", "t2")
        raw = self._ledger_path()
        self.assertIn("//", raw, "TMPDIR の末尾の / が効いていない（この試験の前提）")
        folded = re.sub("/+", "/", raw)
        for tool, path in (("Write", folded), ("Edit", raw), ("MultiEdit", folded)):
            with self.subTest(tool=tool, path=path):
                res = self._pre(tool, tool_input={"file_path": path})
                self.assertSilent(res, "%s で ledger のパスを書いて鳴っている" % tool)
        self.assertNotIn("nag ", self._timing_files()[0].read_text())

    def test_ledger_path_is_read_from_stdin_without_jq(self):
        """jq の無い環境でも `file_path` を拾って黙る（鳴る側も見る: 別のパスなら鳴る）."""
        self._timing("start")
        self._timing("mark", "t2")
        path = self.path_with_only("cksum", "id", "mkdir", "chmod", "date", "awk", "grep", "sed", "head", "tr")
        env = {"TMPDIR": self.tmpdir, "PATH": path}
        ok = self.run_hook({"hook_event_name": "PreToolUse", "tool_name": "Write",
                            "tool_input": {"file_path": self._ledger_path(), "content": "{}"}},
                           cwd=self.repo, env_extra=env)
        self.assertSilent(ok, "jq が無いと ledger のパスを拾えていない")
        self.assertNotIn("Unexpected", ok.stderr)
        other = self.run_hook({"hook_event_name": "PreToolUse", "tool_name": "Write",
                               "tool_input": {"file_path": self._ledger_path() + ".other"}},
                              cwd=self.repo, env_extra=env)
        self.assertTrue(other.fired, "jq が無い経路で別のファイルの Write に鳴らない")

    def test_pre_tool_fires_on_other_writes_after_t2(self):
        self._timing("start")
        self._timing("mark", "t2")
        other = self._ledger_path() + ".other"
        self.assertTrue(self._pre("Write", tool_input={"file_path": other}).fired)

    def test_pre_tool_silent_on_bash(self):
        # publish 自体が Bash なので、Bash で鳴らすと publish を止める誘導になる
        self._timing("start")
        self._timing("mark", "t2")
        self.assertSilent(self._pre("Bash"))
        self.assertNotIn("nag ", self._timing_files()[0].read_text())

    def test_pre_tool_silent_before_t2(self):
        # レポート前の Agent 起動（reviewer fan-out）では鳴らない
        self._timing("start")
        res = self._pre("Agent")
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr)
        # 黙った回に nag を立てると、後の本当の脱落で鳴らなくなる
        self.assertNotIn("nag ", self._timing_files()[0].read_text())

    def test_pre_tool_silent_after_publish(self):
        # self-review Step 7 の comment-polish（Skill）は publish 後
        self._timing("start")
        self._timing("mark", "t2")
        self._timing("mark", "published")
        self.assertSilent(self._pre("Skill"))

    def test_pre_tool_silent_without_timing_file(self):
        res = self._pre("Edit")
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr)

    def test_pre_tool_ignores_pr_scoped_review(self):
        # review は t2 と publish の間に締めフロー（writing-polish を Skill で呼ぶ）がある
        self._timing("start", "--pr", "42")
        self._timing("mark", "t2", "--pr", "42")
        self.assertSilent(self._pre("Skill"))


class ExternalIdReminderTest(HookTestCase):
    """external-id-reminder.sh（PreToolUse: git commit）.

    staged なコード内コメントに git 外 ID が残っていたら 1 回通知する。**黙る条件を厚く** —
    git commit 以外・検出 0 件・git 外では必ず黙る（PreToolUse の暴発は全 Bash 呼び出しに及ぶ）。
    """

    PLUGIN = "code-review"
    SCRIPT = "hooks/scripts/external-id-reminder.sh"

    def setUp(self) -> None:
        self._repo = TempGitRepo()
        self.repo = self._repo.__enter__()
        self.addCleanup(self._repo.__exit__, None, None, None)
        self._repo.commit("init")  # base を作る（staged diff が取れるように）

    def _stage(self, filename: str, body: str) -> None:
        (self.repo / filename).write_text(body)
        subprocess.run(["git", "add", filename], cwd=str(self.repo),
                       capture_output=True, env=scrub())

    def _commit_hook(self, command: str = "git commit -m x"):
        return self.run_hook(self.bash_payload(command), cwd=self.repo)

    def test_fires_on_staged_linear_id_in_comment(self):
        self._stage("f.ts", "// ABC-123 対応\nconst x = 1;\n")
        res = self._commit_hook()
        self.assertFired(res, "comment-polish")
        self.assertIn("1 件", res.context or "")

    def test_silent_when_no_external_id(self):
        self._stage("f.ts", "// 普通のコメント\nconst x = 1;\n")
        res = self._commit_hook()
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr)

    def test_silent_when_id_in_code_not_comment(self):
        # コメントでないコード行の ID 様文字列は拾わない
        self._stage("f.ts", 'const u = "ABC-123";\n')
        res = self._commit_hook()
        self.assertSilent(res)

    def test_silent_on_non_commit_bash(self):
        self._stage("f.ts", "// ABC-123\n")
        res = self._commit_hook("git status")
        self.assertSilent(res)

    def test_silent_on_non_git_repo(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        res = self.run_hook(self.bash_payload("git commit -m x"), cwd=Path(tmp.name))
        self.assertSilent(res)

    def test_malformed_stdin_is_silent(self):
        res = self.run_hook(cwd=self.repo, raw="{not json")
        self.assertNotIn("Unexpected", res.stderr)

    def test_fires_for_prefixed_commit(self):
        """`if` を広げて起動するようになった形と、push-target.py が読めるようになった形（GitHub issue #791）."""
        self._stage("f.ts", "// ABC-123\n")
        for cmd in ("git -C . commit -m x", "/usr/bin/git commit -m x", "git -c user.name=x commit -m x",
                    "cd . && git commit -m x", "git add f.ts\ngit commit -F - <<'EOF'\nfix: it's\nEOF",
                    "git commit -m \"$(cat <<'EOF'\nfix: a\nEOF\n)\"", "git commit -m \"$(cat <<'EOF'\nfix: it's\nEOF)\"",
                    "git commit -m $'it\\'s'", "cd -P . && git commit -m x", "GIT_DIR=x git status; git commit -m x",
                    "GIT_DIR=x; git commit -m x", 'git -C "$X" commit -m a; git commit -m b',
                    'echo "a << b"\ngit commit -m x', 'git commit -m "$(printf "%s" "it\'s")"',
                    "pushd / && ls; popd && git commit -m x"):
            with self.subTest(cmd=cmd):
                self.assertFired(self._commit_hook(cmd), "comment-polish")

    def test_silent_for_unrelated_commands_reached_by_the_widened_condition(self):
        self._stage("f.ts", "// ABC-123\n")
        for cmd in ("git log --grep=commit", "git log --grep commit", "git -C . log --grep=commit", 'echo "git commit"',
                    "echo git commit", "rg git commit", "legit pr commit", "legit commit", "git commit-graph write",
                    "git show commit", "git add commit.txt", "cat .git/commit", "git status # git commit",
                    "cat > f <<'EOF'\ngit commit -m x\nEOF", "cat <<EOF\n/usr/bin/git -C . commit\nEOF",
                    "gh pr create --title 'git commit'", "git commit --dry-run", "git push"):
            with self.subTest(cmd=cmd):
                res = self._commit_hook(cmd)
                self.assertSilent(res)
                self.assertNotIn("Unexpected", res.stderr)

    def test_reads_the_staged_diff_of_the_tree_being_committed(self):
        """cwd に ID があっても、別の repo への commit では知らせない。指した先に ID があれば知らせる."""
        self._stage("f.ts", "// ABC-123\n")
        with TempGitRepo() as other:
            TempGitRepo.at(other).commit("init")
            for cmd in (f"git -C {other} commit -m x", f"cd {other} && git commit -m x", 'git -C "$DIR" commit -m x',
                        f"git --git-dir={other}/.git commit -m x", f"git --work-tree={other} commit -m x",
                        f"git -C {other}/gone commit -m x", "cd - && git commit -m x", "GIT_DIR=x git commit -m x",
                        f"if cd {other}; then git commit -m x; fi", f'for d in {other}; do cd "$d" && git commit -m x; done',
                        "export GIT_WORK_TREE=x; git commit -m x", f"env -C {other} git commit -m x", f"cd -P {other} && git commit -m x"):
                with self.subTest(cmd=cmd):
                    self.assertSilent(self._commit_hook(cmd))
            res = self.run_hook(self.bash_payload(f"git -C {self.repo} commit -m x", cwd=str(other)), cwd=other)
            self.assertFired(res, f"{self.repo} で /comment-polish")
            # commit が複数あれば、どの作業ツリーも見る
            both = f"git -C {other} commit -m x && git -C {self.repo} commit -m y"
            self.assertFired(self._commit_hook(both), "1 件")
            self.assertFired(self.run_hook(self.bash_payload(both, cwd=str(other)), cwd=other), f"{self.repo} で /comment-polish")
            # 同じ作業ツリーを違うパスで 2 回 commit しても、1 回だけ数える
            (self.repo / "sub").mkdir()
            res = self._commit_hook("git commit -m x && git -C sub commit -m y")
            self.assertFired(res, "1 件")
            self.assertNotIn(f"{self.repo}/sub", res.stdout)
            # 読めなかった回を、見て 0 件だった回と同じ理由で記録しない
            self.assertIn("could not read", self._commit_hook(f"git -C {other}/gone commit -m x").stderr)
            self.assertIn("no external id", self._commit_hook(f"git -C {other} commit -m x").stderr)
            # hook がメインのチェックアウトで走る回は、入力の cwd の作業ツリーを見る
            res = self.run_hook(self.bash_payload("git commit -m x", cwd=str(self.repo)), cwd=other)
            self.assertFired(res, "comment-polish")

    def test_hooks_json_condition_matches_prefixed_commit(self):
        # `*` の一致だけを近似する（照合は Claude Code の中にある）
        data = json.loads((self.plugin_root / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        conds = [h["if"] for g in data["hooks"]["PreToolUse"] for h in g["hooks"]
                 if "external-id-reminder.sh" in h["args"][0]]
        self.assertEqual(len(conds), 1)
        pattern = conds[0].removeprefix("Bash(").removesuffix(")")
        for cmd, want in (("git commit", True), ("git -C . commit -m x", True), ("/usr/bin/git commit", True),
                          ("git status", False), ("ls", False)):
            with self.subTest(cmd=cmd):
                self.assertEqual(fnmatch.fnmatchcase(cmd, pattern), want)


class ReceiptLogTest(HookTestCase):
    """commit を self-review の `reviewed_tree` と照合して記録する（記録するだけで、何も注入しない）."""

    PLUGIN = "code-review"
    SCRIPT = "hooks/scripts/receipt-log.sh"
    CMD = 'git commit -m "feat: x"'

    def _repo(self, path: Path) -> TempGitRepo:
        repo = TempGitRepo.at(path)
        (path / ".claude").mkdir(exist_ok=True)
        # 実際の repo と同じく events.jsonl は追跡しない（commit に入ると、レビューの後に変わったファイルとして数えられる）
        (path / ".git" / "info").mkdir(parents=True, exist_ok=True)
        (path / ".git" / "info" / "exclude").write_text(".claude/\n")
        return repo

    def _review(self, root: Path, tree: str | None, plugin: str = "code-review:self-review",
                spaced: bool = False) -> None:
        """review:completed を 1 行足す。publish-review-event.sh と同じく区切りを詰めて書く（`spaced` で空白入り）."""
        payload = {"pr": "local"}
        if tree is not None:
            payload["reviewed_tree"] = tree
        line = {"ts": "2026-12-05T00:00:00Z", "plugin": plugin, "event": "review:completed",
                "payload": payload}
        with (root / ".claude" / "events.jsonl").open("a", encoding="utf-8") as f:
            sep = None if spaced else (",", ":")
            f.write(json.dumps(line, ensure_ascii=False, separators=sep) + "\n")

    def _receipts(self, root: Path) -> list[dict]:
        log = root / ".claude" / "events.jsonl"
        if not log.is_file():
            return []
        rows = [json.loads(l) for l in log.read_text(encoding="utf-8", errors="replace").splitlines()
                if '"commit:receipt_checked"' in l]
        return [r["payload"] for r in rows]

    def _run(self, cwd: Path, cmd: str | None = None):
        res = self.run_hook(self.bash_payload(cmd or self.CMD), cwd=cwd)
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr)
        self.assertNotEqual(res.returncode, 2)
        return res

    @staticmethod
    def _flags(p: dict) -> tuple:
        return (p["checked"], p["matched"], p["would_fire"])

    # --- 鳴る側（記録する） ---
    def test_reviewed_content_committed_as_is_matches(self):
        """レビューした内容のまま commit した: `git add` と commit を挟んでも一致する."""
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("init", filename="a.txt", body="1")
            (root / "a.txt").write_text("2")
            self._review(root, repo.write_tree())
            repo.commit("feat: x", filename="a.txt", body="2")
            self._run(root)
            got = self._receipts(root)
            self.assertEqual(len(got), 1, got)
            self.assertEqual(self._flags(got[0]), (True, True, False))
            self.assertEqual(got[0]["sha"], repo.head_sha())
            # 記録は sha と 3 値だけ（メッセージ・パスを入れない）
            self.assertEqual(set(got[0]), {"sha", "checked", "matched", "would_fire"})

    def test_change_after_review_would_fire(self):
        """一部のファイルはレビューのまま、残りをレビューの後に直して commit した."""
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("init", filename="a.txt", body="1")
            (root / "a.txt").write_text("2")
            (root / "b.txt").write_text("b")
            self._review(root, repo.write_tree())
            repo.commit("feat: x", filename="b.txt", body="b2")
            self._run(root)
            self.assertEqual(self._flags(self._receipts(root)[0]), (True, False, True))

    def test_worktree_commit_recorded_when_hook_runs_in_main_checkout(self):
        """Desktop の worktree のセッション: hook はメインのチェックアウトで走り、commit した作業ツリーは入力の cwd にある.

        cwd を見ずに hook の作業ディレクトリで reflog を読むと、メインの HEAD を見て 1 件も記録しない（GitHub issue #429）
        """
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("init", filename="a.txt", body="1")
            wt = root.parent / (root.name + "-wt")
            self.addCleanup(shutil.rmtree, wt, True)
            repo.git("worktree", "add", "-q", "-b", "wt", str(wt))
            wt_repo = TempGitRepo.at(wt)
            (wt / "a.txt").write_text("2")
            self._review(root, wt_repo.write_tree())
            wt_repo.commit("feat: x", filename="a.txt", body="2")
            res = self.run_hook(self.bash_payload(self.CMD, cwd=str(wt)), cwd=root)
            self.assertNotIn("Unexpected", res.stderr)
            got = self._receipts(root)
            self.assertEqual(len(got), 1, res.stderr)
            self.assertEqual(got[0]["sha"], wt_repo.head_sha())
            self.assertEqual(self._flags(got[0]), (True, True, False))
            self.assertFalse((wt / ".claude" / "events.jsonl").exists(), "worktree の側へ書いている")

    def test_missing_input_cwd_falls_back_to_hook_directory(self):
        """入力の cwd が無いディレクトリなら移らず、hook の作業ディレクトリで照合する（黙って落とさない）."""
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("init", filename="a.txt", body="1")
            (root / "a.txt").write_text("2")
            self._review(root, repo.write_tree())
            repo.commit("feat: x", filename="a.txt", body="2")
            res = self.run_hook(self.bash_payload(self.CMD, cwd=str(root / "gone")), cwd=root)
            self.assertNotIn("Unexpected", res.stderr)
            got = self._receipts(root)
            self.assertEqual(len(got), 1, res.stderr)
            self.assertEqual(self._flags(got[0]), (True, True, False))

    def test_skipped_review_counts_as_no_receipt(self):
        """別のファイルのレビューの tree しか無い commit（レビューを飛ばした）は「記録が無い」."""
        for files in (("a.txt",), ("a.txt", "c.txt")):
            with self.subTest(files=files), TempGitRepo() as root:
                repo = self._repo(root)
                repo.commit("init", filename="a.txt", body="1")
                repo.commit("init b", filename="b.txt", body="1")
                (root / "b.txt").write_text("2")
                self._review(root, repo.write_tree())
                (root / "b.txt").write_text("1")
                for f in files[1:]:
                    (root / f).write_text("new")
                repo.commit("feat: x", filename="a.txt", body="3")
                self._run(root)
                self.assertEqual(self._flags(self._receipts(root)[0]), (False, False, True))

    def test_all_files_fixed_after_review_would_fire_as_changed(self):
        """レビューで見たファイルを全部直してから commit した（Step 7 の修正だけの commit）は「レビューの後に変わった」."""
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("init", filename="a.txt", body="1")
            (root / "a.txt").write_text("2")
            self._review(root, repo.write_tree())
            repo.commit("fix: x", filename="a.txt", body="3")
            self._run(root)
            self.assertEqual(self._flags(self._receipts(root)[0]), (True, False, True))

    def test_file_outside_review_would_fire(self):
        """レビューした tree に無いファイル（後から作ったファイル）が commit に入った: どのレビューも見ていないので「記録が無い」."""
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("init", filename="a.txt", body="1")
            (root / "a.txt").write_text("2")
            self._review(root, repo.write_tree())
            (root / "b.txt").write_text("new")
            repo.commit("feat: x", filename="a.txt", body="2")
            self._run(root)
            self.assertEqual(self._flags(self._receipts(root)[0]), (False, False, True))

    def test_no_self_review_would_fire(self):
        """self-review の tree が無い: ログが無い / PR レビューだけ / tree の無い self-review だけ."""
        cases = {
            "no-log": [],
            "pr-review-only": [("code-review:review", "a" * 40)],
            "no-tree": [("code-review:self-review", None)],
        }
        for name, reviews in cases.items():
            with self.subTest(name), TempGitRepo() as root:
                repo = self._repo(root)
                repo.commit("init", filename="a.txt", body="1")
                for plugin, tree in reviews:
                    self._review(root, tree, plugin=plugin)
                repo.commit("feat: x", filename="a.txt", body="2")
                self._run(root)
                got = self._receipts(root)
                self.assertEqual(len(got), 1, got)
                self.assertEqual(self._flags(got[0]), (False, False, True))

    def test_files_matched_across_two_reviews(self):
        """ファイルごとに別のレビューの tree と一致すれば一致。どのレビューも見ていないファイルが入れば鳴る."""
        for extra, want in ((None, (True, True, False)), ("c.txt", (False, False, True))):
            with self.subTest(extra=extra), TempGitRepo() as root:
                repo = self._repo(root)
                repo.commit("init", filename="a.txt", body="1")
                (root / "a.txt").write_text("2")
                self._review(root, repo.write_tree())
                (root / "a.txt").write_text("1")
                (root / "b.txt").write_text("b")
                self._review(root, repo.write_tree(), spaced=True)
                (root / "a.txt").write_text("2")
                if extra:
                    (root / extra).write_text("c")
                repo.commit("feat: x", filename="b.txt", body="b")
                self._run(root)
                self.assertEqual(self._flags(self._receipts(root)[0]), want)

    def test_missing_tree_is_unverifiable(self):
        """tree が消えた（gc）: 一致の相手だったかもしれないので鳴る側に数えない."""
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("init", filename="a.txt", body="1")
            self._review(root, "0" * 40)
            repo.commit("feat: x", filename="a.txt", body="2")
            self._run(root)
            self.assertEqual(self._flags(self._receipts(root)[0]), (False, False, False))

    def test_missing_tree_with_a_later_match_still_matches(self):
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("init", filename="a.txt", body="1")
            self._review(root, "0" * 40)
            (root / "a.txt").write_text("2")
            self._review(root, repo.write_tree())
            repo.commit("feat: x", filename="a.txt", body="2")
            self._run(root)
            self.assertEqual(self._flags(self._receipts(root)[0]), (True, True, False))

    def test_missing_tree_with_an_unmatched_tree_is_unverifiable(self):
        """消えた tree と、比べられたが一致しなかった tree が並ぶ: 消えた方が一致の相手だったかもしれないので鳴らさない."""
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("init", filename="a.txt", body="1")
            self._review(root, "0" * 40)
            (root / "a.txt").write_text("2")
            self._review(root, repo.write_tree())
            repo.commit("feat: x", filename="a.txt", body="3")
            self._run(root)
            self.assertEqual(self._flags(self._receipts(root)[0]), (False, False, False))

    def _failing_git(self, tree: str, parent: str) -> dict:
        """`tree` と `parent` を両方引数に持つ git の呼び出しだけを失敗させる env_extra（PATH の差し替え）を返す（親との比較の失敗の再現）."""
        real = shutil.which("git")
        self.assertIsNotNone(real, "git が見つからない（テストの前提）")
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        wrapper = Path(d.name) / "git"
        wrapper.write_text(
            "#!/bin/bash\n"
            "a=0; b=0\n"
            'for x in "$@"; do [ "$x" = "%s" ] && a=1; [ "$x" = "%s" ] && b=1; done\n'
            'if [ "$a" = 1 ] && [ "$b" = 1 ]; then exit 128; fi\n'
            'exec "%s" "$@"\n' % (tree, parent, real))
        wrapper.chmod(0o755)
        return {"PATH": d.name + os.pathsep + os.environ.get("PATH", "")}

    def _two_unmatched_reviews(self, root: Path) -> tuple:
        """古い順に 2 つのレビュー（どちらも commit と一致せず、どちらも親と違う）を残して commit する."""
        repo = self._repo(root)
        repo.commit("init", filename="a.txt", body="1")
        parent = repo.head_sha()
        (root / "a.txt").write_text("2")
        older = repo.write_tree()
        self._review(root, older)
        (root / "a.txt").write_text("3")
        newer = repo.write_tree()
        self._review(root, newer)
        repo.commit("fix: x", filename="a.txt", body="4")
        return older, newer, parent

    def test_git_error_against_parent_stops_at_unverifiable(self):
        """親との比較が git のエラーで決められなければ、残りの tree を見ずに「照合できない」で止める."""
        with TempGitRepo() as root:
            older, newer, parent = self._two_unmatched_reviews(root)
            res = self.run_hook(self.bash_payload(self.CMD), cwd=root,
                                env_extra=self._failing_git(newer, parent))
            self.assertSilent(res)
            self.assertNotIn("Unexpected", res.stderr)
            self.assertEqual(self._flags(self._receipts(root)[0]), (False, False, False))

    def test_change_found_before_a_git_error_still_fires(self):
        """レビューで見ていたと分かった時点で止める: その後ろの tree で git が失敗しても結果を変えない."""
        with TempGitRepo() as root:
            older, newer, parent = self._two_unmatched_reviews(root)
            res = self.run_hook(self.bash_payload(self.CMD), cwd=root,
                                env_extra=self._failing_git(older, parent))
            self.assertSilent(res)
            self.assertNotIn("Unexpected", res.stderr)
            self.assertEqual(self._flags(self._receipts(root)[0]), (True, False, True))

    def test_amend_is_checked(self):
        """amend は commit の内容を変えるので照合する（新しい sha で記録される）."""
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("init", filename="a.txt", body="1")
            (root / "a.txt").write_text("2")
            self._review(root, repo.write_tree())
            repo.commit("feat: x", filename="a.txt", body="2")
            self._run(root)
            (root / "a.txt").write_text("3")
            repo.stage()
            repo.git("commit", "-q", "--amend", "--no-edit")
            self._run(root, "git commit --amend --no-edit")
            got = self._receipts(root)
            self.assertEqual([self._flags(p) for p in got], [(True, True, False), (True, False, True)])
            self.assertEqual(got[1]["sha"], repo.head_sha())

    def test_root_commit_and_deletion_and_unusual_paths(self):
        """最初の commit・削除だけの commit・空白や `*` を含むパスでも照合できる."""
        with TempGitRepo() as root:
            repo = self._repo(root)
            (root / "a b.txt").write_text("1")
            (root / "*.txt").write_text("2")
            (root / "日本語.txt").write_text("3")
            self._review(root, repo.write_tree())
            repo.git("commit", "-qm", "init")
            self._run(root)
            (root / "a b.txt").unlink()
            self._review(root, repo.write_tree())
            repo.git("commit", "-qm", "rm")
            self._run(root)
            self.assertEqual([self._flags(p) for p in self._receipts(root)],
                             [(True, True, False), (True, True, False)])

    def test_commit_from_linked_worktree_logs_to_main_root(self):
        """worktree のセッションでも、review:completed と同じメインのチェックアウトの events.jsonl に書く."""
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("init", filename="a.txt", body="1")
            wt_path = repo.worktree("wt")
            wt = TempGitRepo.at(wt_path)
            (wt_path / "a.txt").write_text("2")
            self._review(root, wt.write_tree())
            wt.commit("feat: x", filename="a.txt", body="2")
            self._run(wt_path)
            self.assertEqual(self._flags(self._receipts(root)[0]), (True, True, False))
            self.assertFalse((wt_path / ".claude" / "events.jsonl").exists())
            self.assertFalse((self.isolated_project_dir() / ".claude" / "events.jsonl").exists())

    def test_broken_lines_in_log_do_not_stop_logging(self):
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("init", filename="a.txt", body="1")
            (root / "a.txt").write_text("2")
            tree = repo.write_tree()
            with (root / ".claude" / "events.jsonl").open("ab") as f:
                f.write(b'{"broken\n\xff\xfe not utf-8\n')
            self._review(root, tree)
            repo.commit("feat: x", filename="a.txt", body="2")
            self._run(root)
            self.assertEqual(self._flags(self._receipts(root)[0]), (True, True, False))

    def test_works_without_jq(self):
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("init", filename="a.txt", body="1")
            repo.commit("feat: x", filename="a.txt", body="2")
            res = self.run_hook(self.bash_payload("git commit -m x"), cwd=root,
                                env_extra={"PATH": self.path_with_only(
                                    "date", "awk", "tail", "mktemp", "rm", "pwd", "tr", "printf")})
            self.assertSilent(res)
            self.assertNotIn("Unexpected", res.stderr)
            self.assertEqual(self._flags(self._receipts(root)[0]), (False, False, True))

    # --- 黙る側（記録しない） ---
    def test_non_commit_commands_are_not_logged(self):
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("init", filename="a.txt", body="1")
            for payload in (
                {"tool_name": "Edit", "tool_input": {"command": self.CMD}},
                self.bash_payload("git status"),
                self.bash_payload('echo "git commit"'),
                self.bash_payload("npm run commit-lint"),
            ):
                with self.subTest(payload=payload):
                    self.assertSilent(self.run_hook(payload, cwd=root))
            self.assertEqual(self._receipts(root), [])
            # 対: 同じ repo で commit のコマンドなら記録する
            self._run(root)
            self.assertEqual(len(self._receipts(root)), 1)

    def test_stale_or_non_commit_reflog_is_not_logged(self):
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("old", committed_at="2020-01-01T00:00:00")
            self._run(root)
            repo.commit("new", filename="b.txt")
            repo.branch("other")
            self._run(root)
            self.assertEqual(self._receipts(root), [])

    def test_same_sha_is_logged_once(self):
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("init")
            self._run(root)
            self._run(root)
            self.assertEqual(len(self._receipts(root)), 1)
            # 対: 次の commit は記録する（記録済みの判定が「以後黙る」に化けていない）
            repo.commit("next", filename="b.txt")
            self._run(root)
            self.assertEqual(len(self._receipts(root)), 2)

    def test_merge_and_empty_commits_are_not_logged(self):
        with TempGitRepo() as root:
            repo = self._repo(root)
            repo.commit("init", filename="a.txt", body="1")
            repo.git("commit", "-q", "--allow-empty", "-m", "empty")
            self._run(root)
            repo.branch("topic")
            repo.commit("topic", filename="t.txt", body="t")
            repo.git("checkout", "-q", "-")
            repo.commit("main side", filename="m.txt", body="m")
            repo.git("merge", "-q", "--no-ff", "--no-commit", "topic")
            repo.git("commit", "-q", "--no-edit")
            self._run(root)
            self.assertEqual(self._receipts(root), [])

    def test_repo_without_claude_dir_is_left_alone(self):
        """self-review を使っていない repo（メインのチェックアウトに `.claude/` が無い）には書かない."""
        with TempGitRepo() as root:
            repo = TempGitRepo.at(root)
            repo.commit("init")
            self._run(root)
            self.assertFalse((root / ".claude").exists())

    def test_outside_git_and_malformed_input(self):
        with tempfile.TemporaryDirectory() as d:
            self._run(Path(d))
        with TempGitRepo() as root:
            self._repo(root)
            res = self.run_hook(raw="{not json", cwd=root)
            self.assertSilent(res)
            self.assertNotIn("Unexpected", res.stderr)
            self.assertEqual(self._receipts(root), [])


if __name__ == "__main__":
    unittest.main()

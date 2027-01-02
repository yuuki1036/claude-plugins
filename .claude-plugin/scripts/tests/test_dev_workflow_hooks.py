#!/usr/bin/env python3
"""dev-workflow の hook スクリプトの回帰テスト.

**通す条件より、黙る条件を厚く**書く。hook の失敗様式は「鳴らない」より
「鳴りすぎる」方が高コストで（全ツール呼び出しに影響する）、実際に踏んだのもそちら。

- `push-reminder.sh` — 暴発の当事者（`if: "Bash(git push *)"` が `$()`・`$VAR` を含む push 以外のコマンドにも合い、注入した）
- `on-commit.sh` — Event Bus の `commit:created` publisher。誤発火すると subscriber が空振りする
- `detect-web-project.sh` — フラグの**立て方だけでなく消し方**（Web でなくなった時）
- `ui-verify-gate.sh` / `ui-change-reminder.sh` — 3 値フラグ（unverified / verified-local / verified-snap）
- `commit-route-check.sh` — 知らせるだけなので、transcript から判定できない回はすべて黙る
- `pr-create-check.sh` — `pr_draft_default` が false の所では止めない。止めるのは印を残せた 1 回だけ
- `tdd-phase-gate.sh` — opt-in なので**既定で絶対に鳴らない**ことが第一の仕様

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import fnmatch
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from git_env import scrub
from hook_harness import HookTestCase, TempGitRepo


class PushReminderTest(HookTestCase):
    PLUGIN = "dev-workflow"
    SCRIPT = "hooks/scripts/push-reminder.sh"

    # --- 通すべきもの ---
    def test_plain_push(self):
        self.assertFired(self.run_hook(self.bash_payload("git push")), "self-review")

    def test_push_with_remote_and_branch(self):
        self.assertFired(self.run_hook(self.bash_payload("git push origin main")))

    def test_push_with_flags(self):
        self.assertFired(self.run_hook(self.bash_payload("git push --force-with-lease origin main")))

    def test_push_via_global_option(self):
        """`git -C <dir> push` / `git -c k=v push` も push."""
        self.assertFired(self.run_hook(self.bash_payload("git -C /tmp/x push")))
        self.assertFired(self.run_hook(self.bash_payload("git -c core.pager=cat push")))

    def test_push_in_compound_command(self):
        self.assertFired(self.run_hook(self.bash_payload("git add -A && git push")))

    # --- 黙るべきもの（暴発の反対側） ---
    def test_unrelated_command_is_silent(self):
        for cmd in ("ls -la", "npm test", "git status", "git log -5", "cat README.md"):
            with self.subTest(cmd=cmd):
                self.assertSilent(self.run_hook(self.bash_payload(cmd)), cmd)

    def test_push_inside_quotes_is_silent(self):
        """コミットメッセージ中の "git push" で発火しない（実際に踏んだ形）."""
        for cmd in ('git commit -m "git push の説明"',
                    "git commit -m 'git push を追加'",
                    'echo "git push"'):
            with self.subTest(cmd=cmd):
                self.assertSilent(self.run_hook(self.bash_payload(cmd)), cmd)

    def test_push_at_command_positions(self):
        """区切りの直後・環境変数の代入や env / command を挟んだ位置の push も拾う."""
        for cmd in ("git status; git push", "true || git push", "(cd x && git push)",
                    "out=$(git push 2>&1)", "if true; then git push; fi",
                    "GIT_TRACE=1 git push", "env GIT_TRACE=1 git push", "command git push",
                    "git --no-pager push", "echo start\ngit push origin main"):
            with self.subTest(cmd=cmd):
                self.assertFired(self.run_hook(self.bash_payload(cmd)))

    def test_push_as_argument_is_silent(self):
        """クオートの外でも、引数として並んだだけの `git push` では鳴らさない（S16 の誤発火）."""
        for cmd in ("echo git push", "printf '%s' x; echo run git push later",
                    "grep -rn git push docs/", "man git push"):
            with self.subTest(cmd=cmd):
                self.assertSilent(self.run_hook(self.bash_payload(cmd)), cmd)

    def test_push_in_heredoc_body_is_silent(self):
        """heredoc の本文（コミットメッセージ・ファイル内容）に行頭の git push があっても鳴らさない."""
        cmds = (
            "git commit -F - <<'EOF'\nfix: 手順を直す\n\ngit push は後で行う\nEOF",
            'git commit -m "$(cat <<EOF\ndocs: 説明\ngit push origin main\nEOF\n)"',
            "cat > notes.md <<-DOC\n\tgit push\n\tDOC",
        )
        for cmd in cmds:
            with self.subTest(cmd=cmd):
                self.assertSilent(self.run_hook(self.bash_payload(cmd)), cmd)

    def test_push_after_heredoc_still_fires(self):
        """heredoc が閉じた後の git push は拾う（本文の除去が後続まで飲み込まない）."""
        cmd = "cat > f <<'EOF'\nbody\nEOF\ngit push"
        self.assertFired(self.run_hook(self.bash_payload(cmd)))
        self.assertFired(self.run_hook(self.bash_payload("x=$(cat <<< word)\ngit push")))
        # `<<-` はタブ付きの終端行で閉じる
        self.assertFired(self.run_hook(self.bash_payload("cat > f <<-DOC\n\tbody\n\tDOC\ngit push")))

    def test_push_in_multiline_quote_is_silent(self):
        """複数行にまたがるクオートの中の行頭 git push で鳴らさない."""
        cmd = 'git commit -m "fix: 直す\n\ngit push は CI 後に"'
        self.assertSilent(self.run_hook(self.bash_payload(cmd)), cmd)

    def test_large_command_still_fires(self):
        """64KB を超えるコマンドでも拾う（pipefail 下で grep -q にパイプすると SIGPIPE で「一致なし」に化けた）."""
        cmd = "git push\n" + "echo " + "x" * 200_000
        res = self.run_hook(self.bash_payload(cmd))
        self.assertFired(res)
        self.assertNotIn("Unexpected", res.stderr)

    def test_word_boundary(self):
        """`push` を部分文字列に含むだけのコマンドで発火しない."""
        for cmd in ("npm run pushall", "git pushx", "./pusher.sh", "git push-all-the-things"):
            with self.subTest(cmd=cmd):
                self.assertSilent(self.run_hook(self.bash_payload(cmd)), cmd)

    def test_empty_command_is_silent(self):
        self.assertSilent(self.run_hook({"tool_name": "Bash", "tool_input": {}}))

    def test_malformed_input_is_silent(self):
        """壊れた入力でも黙って終わる（hook が例外で騒がない）."""
        self.assertSilent(self.run_hook({}))

    def test_never_blocks(self):
        """PreToolUse でも**ブロックしない**（exit 2 を返さない）."""
        for cmd in ("git push", "ls"):
            with self.subTest(cmd=cmd):
                self.assertNotEqual(self.run_hook(self.bash_payload(cmd)).returncode, 2)


class OnCommitTest(HookTestCase):
    PLUGIN = "dev-workflow"
    SCRIPT = "hooks/scripts/on-commit.sh"

    def _events(self, repo: Path) -> list[dict]:
        log = repo / ".claude" / "events.jsonl"
        if not log.is_file():
            return []
        return [json.loads(l) for l in log.read_text().splitlines() if l.strip()]

    def test_publishes_commit_created(self):
        with TempGitRepo() as repo_path:
            repo = TempGitRepo.__new__(TempGitRepo)
            repo.path = repo_path
            repo.commit("feat(x): 追加")
            self.run_hook(self.bash_payload('git commit -m "feat(x): 追加"'), cwd=repo_path)
            events = self._events(repo_path)
            self.assertEqual([e["event"] for e in events], ["commit:created"])
            self.assertEqual(events[0]["payload"]["type"], "feat")
            self.assertEqual(events[0]["payload"]["files"], 1)

    def test_events_never_land_in_the_ambient_project_dir(self):
        """**環境の `CLAUDE_PROJECT_DIR` を継承しない**（この変数は書き込み先を決める）.

        継承すると publish は `${CLAUDE_PROJECT_DIR}/.claude/events.jsonl` へ飛ぶ。
        本スイートを Claude Code のセッションの中から走らせると**この変数が入る**ので（2026-11-08 までは
        Stop hook からも回していた / #436）、
        publish を見るテストは落ち、黙る側のテストは**緑のまま**実リポジトリの計測データを汚す
        （実測: 偽イベント 20 件が `.claude/events.jsonl` に混入していた）。
        """
        with TempGitRepo() as repo_path:
            repo = TempGitRepo.__new__(TempGitRepo); repo.path = repo_path
            repo.commit("feat(x): 追加")
            decoy = repo_path / "decoy"
            decoy.mkdir()
            with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(decoy)}):
                self.run_hook(self.bash_payload('git commit -m "feat(x): 追加"'), cwd=repo_path)
            self.assertEqual([e["event"] for e in self._events(repo_path)], ["commit:created"])
            self.assertFalse((decoy / ".claude" / "events.jsonl").exists(),
                             "環境変数が指す先へ publish している")

    def test_type_falls_back_to_other(self):
        with TempGitRepo() as repo_path:
            repo = TempGitRepo.__new__(TempGitRepo); repo.path = repo_path
            repo.commit("メッセージだけ")
            self.run_hook(self.bash_payload("git commit -m x"), cwd=repo_path)
            self.assertEqual(self._events(repo_path)[0]["payload"]["type"], "other")

    def test_amend_and_dry_run_are_skipped(self):
        """--amend / --dry-run は新規 commit ではない（dedup の責務がここにある）."""
        with TempGitRepo() as repo_path:
            repo = TempGitRepo.__new__(TempGitRepo); repo.path = repo_path
            repo.commit("feat: x")
            for cmd in ("git commit --amend --no-edit", "git commit --dry-run", "git commit --help"):
                with self.subTest(cmd=cmd):
                    self.run_hook(self.bash_payload(cmd), cwd=repo_path)
            self.assertEqual(self._events(repo_path), [])

    def test_non_bash_tool_is_ignored(self):
        with TempGitRepo() as repo_path:
            repo = TempGitRepo.__new__(TempGitRepo); repo.path = repo_path
            repo.commit("feat: x")
            self.run_hook({"tool_name": "Edit", "tool_input": {"command": "git commit -m x"}},
                          cwd=repo_path)
            self.assertEqual(self._events(repo_path), [])

    def test_commit_word_inside_quotes_is_ignored(self):
        with TempGitRepo() as repo_path:
            repo = TempGitRepo.__new__(TempGitRepo); repo.path = repo_path
            repo.commit("feat: x")
            self.run_hook(self.bash_payload('echo "git commit を実行する"'), cwd=repo_path)
            self.assertEqual(self._events(repo_path), [])

    def test_unrelated_commands_are_ignored(self):
        with TempGitRepo() as repo_path:
            repo = TempGitRepo.__new__(TempGitRepo); repo.path = repo_path
            repo.commit("feat: x")
            for cmd in ("git status", "ls", "git rebase -i HEAD~2", "npm run commit-lint"):
                with self.subTest(cmd=cmd):
                    self.run_hook(self.bash_payload(cmd), cwd=repo_path)
            self.assertEqual(self._events(repo_path), [])

    def test_outside_git_repo_is_silent(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            res = self.run_hook(self.bash_payload("git commit -m x"), cwd=Path(d))
            self.assertSilent(res)
            self.assertNotEqual(res.returncode, 2)

    # --- このコマンドがこの repo に commit を作っていないとき（別 repo / 失敗）は黙る ---
    def test_stale_head_is_not_republished(self):
        """`cd <別 repo> && git commit` / 失敗した commit: HEAD の reflog が古いので出さない.

        以前はコマンド文字列だけで判定し、この repo の古い HEAD を commit:created として発行していた。
        """
        with TempGitRepo() as repo_path:
            repo = TempGitRepo.__new__(TempGitRepo); repo.path = repo_path
            repo.commit("feat: 昔のコミット", committed_at="2020-01-01T00:00:00")
            for cmd in ("cd /tmp/other-repo && git commit -qm init",
                        "git -C /tmp/other-repo commit -m x",
                        "git commit -m 'nothing to commit'"):
                with self.subTest(cmd=cmd):
                    self.assertSilent(self.run_hook(self.bash_payload(cmd), cwd=repo_path), cmd)
            self.assertEqual(self._events(repo_path), [])

    def test_worktree_commit_published_when_hook_runs_in_main_checkout(self):
        """Desktop の worktree のセッション: hook はメインのチェックアウトで走り、commit した作業ツリーは入力の cwd にある.

        cwd を見ずに hook の作業ディレクトリで reflog を読むと、メインの HEAD を見て発行しない（GitHub issue #429）
        """
        with TempGitRepo() as main:
            repo = TempGitRepo.at(main)
            repo.commit("init", committed_at="2020-01-01T00:00:00")
            wt = main.parent / (main.name + "-wt")
            self.addCleanup(shutil.rmtree, wt, True)
            repo.git("worktree", "add", "-q", "-b", "wt", str(wt))
            sha = TempGitRepo.at(wt).commit("feat: worktree で追加", filename="w.txt")
            res = self.run_hook(self.bash_payload('git commit -m "feat: x"', cwd=str(wt)), cwd=main)
            self.assertNotIn("Unexpected", res.stderr)
            events = self._events(main)
            self.assertEqual([e["payload"]["sha"] for e in events], [sha], res.stderr)
            self.assertEqual(events[0]["payload"]["type"], "feat")
            self.assertFalse((wt / ".claude" / "events.jsonl").exists(), "worktree の側へ書いている")

    def test_dash_c_publishes_the_commit_of_that_worktree(self):
        """`git -C <worktree> commit`: cwd でなく、指した作業ツリーの commit を出す（GitHub issue #791）."""
        with TempGitRepo() as main:
            repo = TempGitRepo.at(main)
            repo.commit("init", committed_at="2020-01-01T00:00:00")
            wt = main.parent / (main.name + "-wt")
            self.addCleanup(shutil.rmtree, wt, True)
            repo.git("worktree", "add", "-q", "-b", "wt", str(wt))
            sha = TempGitRepo.at(wt).commit("feat: a", filename="w.txt")
            res = self.run_hook(self.bash_payload(f'git -C "{wt}" commit -m x', cwd=str(main)), cwd=main)
            self.assertEqual([e["payload"]["sha"] for e in self._events(main)], [sha], res.stderr)

    def test_dash_c_to_another_repository_is_not_published(self):
        """`git -C <別の repo> commit`: この repo に新しい commit があっても、それを今の commit として出さない."""
        with TempGitRepo() as main, TempGitRepo() as other:
            TempGitRepo.at(main).commit("feat: この repo")
            TempGitRepo.at(other).commit("feat: 別の repo")
            res = self.run_hook(self.bash_payload(f"git -C {other} commit -m y", cwd=str(main)), cwd=main)
            self.assertIn("commit in another repository", res.stderr)
            self.assertEqual(self._events(main), [])

    def test_later_commit_to_this_repository_is_published(self):
        """先に別の repo への commit や --dry-run があっても、この repo の作業ツリーの commit を出す."""
        with TempGitRepo() as main, TempGitRepo() as other:
            repo = TempGitRepo.at(main)
            repo.commit("init", committed_at="2020-01-01T00:00:00")
            wt = main.parent / (main.name + "-wt")
            self.addCleanup(shutil.rmtree, wt, True)
            repo.git("worktree", "add", "-q", "-b", "wt", str(wt))
            TempGitRepo.at(other).commit("feat: 別の repo")
            sha = TempGitRepo.at(wt).commit("feat: a", filename="w.txt")
            for first in (f"git -C {other} commit -m y", f"git -C {main} commit --dry-run"):
                with self.subTest(first=first):
                    shutil.rmtree(main / ".claude", True)
                    res = self.run_hook(self.bash_payload(f"{first}; git -C {wt} commit -m x", cwd=str(main)), cwd=main)
                    self.assertEqual([e["payload"]["sha"] for e in self._events(main)], [sha], res.stderr)

    def test_first_worktree_with_a_new_commit_is_published(self):
        """先の commit が作られなかった回・発行済みの回も、後の作業ツリーの commit を出す（GitHub issue #791）."""
        with TempGitRepo() as main:
            repo = TempGitRepo.at(main)
            repo.commit("init", committed_at="2020-01-01T00:00:00")
            wt = main.parent / (main.name + "-wt")
            self.addCleanup(shutil.rmtree, wt, True)
            repo.git("worktree", "add", "-q", "-b", "wt", str(wt))
            sha = TempGitRepo.at(wt).commit("feat: a", filename="w.txt")
            both = f"git -C {main} commit -m a; git -C {wt} commit -m b"
            res = self.run_hook(self.bash_payload(both, cwd=str(main)), cwd=main)
            self.assertEqual([e["payload"]["sha"] for e in self._events(main)], [sha], res.stderr)
            res = self.run_hook(self.bash_payload(both, cwd=str(main)), cwd=main)
            self.assertIn("already published", res.stderr)
            self.assertEqual(len(self._events(main)), 1)

    def test_only_the_first_new_commit_is_published(self):
        """2 つの作業ツリーに続けて commit した回は、先の commit を出す。後ろの commit が失敗していても変わらない."""
        with TempGitRepo() as main:
            repo = TempGitRepo.at(main)
            repo.commit("init", committed_at="2020-01-01T00:00:00")
            wt, stale = (main.parent / (main.name + s) for s in ("-wt", "-stale"))
            for path in (wt, stale):
                self.addCleanup(shutil.rmtree, path, True)
            repo.git("worktree", "add", "-q", "-b", "stale", str(stale))
            sha = repo.commit("feat: 先", filename="a.txt")
            repo.git("worktree", "add", "-q", "-b", "wt", str(wt))
            TempGitRepo.at(wt).commit("fix: 後", filename="b.txt")
            for name, second in (("どちらも新しい", wt), ("後ろは作られていない", stale)):
                with self.subTest(name):
                    shutil.rmtree(main / ".claude", True)
                    cmd = f"git -C {main} commit -m a; git -C {second} commit -m b"
                    res = self.run_hook(self.bash_payload(cmd, cwd=str(main)), cwd=main)
                    self.assertEqual([(e["payload"]["sha"], e["payload"]["type"]) for e in self._events(main)],
                                     [(sha, "feat")], res.stderr)

    def test_without_a_project_dir_the_event_is_written_where_the_commit_was_made(self):
        """CLAUDE_PROJECT_DIR が無い環境では、hook が動いた dir でなく commit した repo に、その commit の中身で書く."""
        with TempGitRepo() as here, TempGitRepo() as other:
            TempGitRepo.at(here).commit("init", committed_at="2020-01-01T00:00:00")
            sha = TempGitRepo.at(other).commit("feat: a")
            res = self.run_hook(self.bash_payload(f"git -C {other} commit -m x", cwd=str(here)), cwd=here,
                                env_extra={"CLAUDE_PROJECT_DIR": ""})
            self.assertEqual([e["payload"] for e in self._events(other)],
                             [{"sha": sha, "type": "feat", "files": 1}], res.stderr)
            self.assertEqual(self._events(here), [])

    def test_undecidable_directory_falls_back_to_the_input_cwd(self):
        """読み取れない dir が混じる回と、後ろの cd で cwd が動いた回は、入力の cwd を見る（GitHub issue #791）."""
        with TempGitRepo() as main, TempGitRepo() as other:
            sha = TempGitRepo.at(main).commit("feat: a")
            TempGitRepo.at(other).commit("feat: 別の repo")
            for cmd in ('git -C "$PWD" commit -m a', f'git -C "$PWD" commit -m a; git -C {other} commit -m b',
                        "git -C .. commit -m x && cd .."):
                with self.subTest(cmd=cmd):
                    shutil.rmtree(main / ".claude", True)
                    res = self.run_hook(self.bash_payload(cmd, cwd=str(main)), cwd=main)
                    self.assertEqual([e["payload"]["sha"] for e in self._events(main)], [sha], res.stderr)

    def test_missing_input_cwd_falls_back_to_hook_directory(self):
        """入力の cwd が無いディレクトリなら移らず、hook の作業ディレクトリで判定する（黙って落とさない）."""
        with TempGitRepo() as repo_path:
            sha = TempGitRepo.at(repo_path).commit("feat: x")
            res = self.run_hook(self.bash_payload('git commit -m "feat: x"', cwd=str(repo_path / "gone")),
                                cwd=repo_path)
            self.assertNotIn("Unexpected", res.stderr)
            self.assertEqual([e["payload"]["sha"] for e in self._events(repo_path)], [sha], res.stderr)

    def test_commit_in_another_repository_is_not_published(self):
        """cwd が Claude の `cd` で別の repo に動いた回: その repo の commit をこの project の commit として出さない."""
        with TempGitRepo() as main, TempGitRepo() as other:
            TempGitRepo.at(main).commit("init", committed_at="2020-01-01T00:00:00")
            TempGitRepo.at(other).commit("feat: 別の repo")
            res = self.run_hook(self.bash_payload("cd x && git commit -m y", cwd=str(other)), cwd=main)
            self.assertIn("commit in another repository", res.stderr)
            self.assertEqual(self._events(main), [])

    def test_latest_reflog_entry_must_be_a_commit(self):
        """commit の直後でも、最新の reflog がブランチ切り替えなら新しい commit とは扱わない."""
        with TempGitRepo() as repo_path:
            repo = TempGitRepo.__new__(TempGitRepo); repo.path = repo_path
            repo.commit("feat: x")
            repo.branch("other")
            self.run_hook(self.bash_payload("git commit -m x"), cwd=repo_path)
            self.assertEqual(self._events(repo_path), [])

    def test_same_sha_is_published_once(self):
        """窓の中で別 repo の commit が続いても、同じ sha を 2 度出さない."""
        with TempGitRepo() as repo_path:
            repo = TempGitRepo.__new__(TempGitRepo); repo.path = repo_path
            sha = repo.commit("feat: x")
            for _ in range(2):
                self.run_hook(self.bash_payload('git commit -m "feat: x"'), cwd=repo_path)
            events = self._events(repo_path)
            self.assertEqual(len(events), 1, events)
            self.assertEqual(events[0]["payload"]["sha"], sha)

    def test_new_commit_after_a_published_one_is_published(self):
        """発行済み判定が「過去に何か発行したら以後黙る」に化けていないこと."""
        with TempGitRepo() as repo_path:
            repo = TempGitRepo.__new__(TempGitRepo); repo.path = repo_path
            first = repo.commit("feat: a", filename="a.txt")
            self.run_hook(self.bash_payload("git commit -m a"), cwd=repo_path)
            second = repo.commit("fix: b", filename="b.txt")
            self.run_hook(self.bash_payload("git commit -m b"), cwd=repo_path)
            self.assertEqual([e["payload"]["sha"] for e in self._events(repo_path)], [first, second])

    def test_post_tool_use_emits_nothing_to_context(self):
        """PostToolUse なので stdout 注入しない（無音が仕様）."""
        with TempGitRepo() as repo_path:
            repo = TempGitRepo.__new__(TempGitRepo); repo.path = repo_path
            repo.commit("feat: x")
            self.assertSilent(self.run_hook(self.bash_payload("git commit -m x"), cwd=repo_path))


class CheckDepsUiVerifyTest(HookTestCase):
    """`check-deps.sh` の ui-verify 依存検査.

    元の実装は **設定の有無しか見ておらず、起動可能性を一度も見ていなかった**:
    `check_mcp` の探索対象に同梱 `${CLAUDE_PLUGIN_ROOT}/.mcp.json` が入っているため
    `found` が恒真になり、`check_cli` は `required=false` の else が無く完全に無言だった。
    結果、npx を持たない機体で chrome-devtools が ENOENT で落ちているのに
    **ERROR も WARN も 0 件**という状態が成立していた。

    ここで見るのは 2 つ。**Web プロジェクトでだけ鳴る**こと（node の無い機体で毎セッション
    鳴らすと「WARN が出たときだけ行動する」契約が壊れる）と、**設定済みでも launcher が
    引けなければ鳴る**こと。
    """

    PLUGIN = "dev-workflow"
    SCRIPT = "hooks/scripts/check-deps.sh"

    def _project(self, *, ui_verify_enabled: bool) -> Path:
        """使い捨ての作業ディレクトリ（実リポジトリの .claude を見に行かせない）."""
        proj = self.isolated_project_dir()
        flag = proj / ".claude" / ".ui-verify-enabled"
        flag.parent.mkdir(parents=True, exist_ok=True)
        if ui_verify_enabled:
            flag.write_text("1\n", encoding="utf-8")
        elif flag.exists():
            flag.unlink()
        return proj

    def _run(self, *, ui_verify_enabled: bool, with_npx: bool, with_jq: bool = True):
        # **引ける側を列挙する**（環境に npx が無いことに頼らない / 有ることにも頼らない）。
        # `path_with_only` は同一テスト内で `_tool_bin_path` を memo 共有するので、stub の
        # 有無を **with_npx で必ず対称に**する（片方向だけ書くと、1 テスト内で
        # `with_npx=True` → `False` の順に呼んだ 2 回目が前の stub を掴んで静かに壊れる）。
        # `with_jq=False` は launcher 検査の graceful skip（jq 不在で丸ごと無効化）を突く。
        # 各テストは with_jq を 1 値でしか使わない（memo dir に jq が混ざらないため）。
        path = self.path_with_only("jq") if with_jq else self.path_with_only()
        stub = Path(path) / "npx"
        if with_npx:
            if not stub.exists():
                stub.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
                stub.chmod(0o755)
        elif stub.exists():
            stub.unlink()
        # **HOME も隔離する**: launcher は npx を mise / nvm / volta から引くので、実 HOME だと
        # 実マシンの mise 経由で npx が解決され（`/opt/homebrew/bin/mise` を絶対パスで拾う）、
        # with_npx=False でも「起動できません」が出ない。HOME を temp にして mise の global node を
        # 中和する（`path_with_only` が環境の不在に頼らないのと同じ思想で、HOME 経路も列挙で閉じる）。
        home = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(home, ignore_errors=True))
        return self.run_hook(
            {"hook_event_name": "SessionStart"},
            cwd=self._project(ui_verify_enabled=ui_verify_enabled),
            env_extra={"PATH": path, "HOME": home},
        )

    # --- 黙るべきとき（こちらを先に固定する） ---
    def test_silent_about_ui_verify_when_not_a_web_project(self):
        """`.ui-verify-enabled` が無ければ chrome-devtools / node には一切触れない."""
        out = self._run(ui_verify_enabled=False, with_npx=False).stdout
        self.assertNotIn("chrome-devtools", out)
        self.assertNotIn("Node.js", out)

    def test_silent_about_launcher_when_it_resolves(self):
        """launcher が PATH から引けるなら起動不能の警告は出さない."""
        out = self._run(ui_verify_enabled=True, with_npx=True).stdout
        self.assertNotIn("起動できません", out)

    # --- 鳴るべきとき ---
    def test_warns_when_bundled_mcp_launcher_is_missing(self):
        """同梱設定されていても launcher が引けなければ鳴る（これが元の穴）."""
        out = self._run(ui_verify_enabled=True, with_npx=False).stdout
        self.assertIn("chrome-devtools", out)
        self.assertIn("起動できません", out)

    def test_optional_cli_absence_is_reported(self):
        """`check_cli` の `required=false` が無言だった回帰（node が落ちても黙っていた）."""
        out = self._run(ui_verify_enabled=True, with_npx=False).stdout
        self.assertIn("Node.js", out)

    # --- jq 非依存（launcher 検査は jq を使わず launcher --check に委ねる） ---
    def test_launcher_check_is_jq_independent(self):
        """launcher 検査は jq を使わない（`bash launcher --check` に委ねる）.

        旧実装は `.mcp.json` を jq で parse して command を読んでいたため jq 不在で
        検査を丸ごと skip していた（silent な穴）。新実装は jq なしでも launcher --check が
        npx 解決可否を返すので、jq 不在でも正しく警告する（穴が塞がった）。
        """
        res = self._run(ui_verify_enabled=True, with_npx=False, with_jq=False)
        self.assertEqual(res.returncode, 0)
        self.assertIn("起動できません", res.stdout)

    def test_never_blocks(self):
        """依存不足でも起動は止めない（safe-hook は exit 0 に収束する）."""
        # rc≠2 では緩い（rc=1 でも通る）。safe-hook が正常系を exit 0 にするので == 0 で固定する。
        self.assertEqual(self._run(ui_verify_enabled=True, with_npx=False).returncode, 0)


class DetectWebProjectTest(HookTestCase):
    """SessionStart: package.json の依存で ui-verify 連携フラグを管理する（無音）."""

    PLUGIN = "dev-workflow"
    SCRIPT = "hooks/scripts/detect-web-project.sh"

    def _run_in(self, root: Path, package: dict | None):
        if package is not None:
            (root / "package.json").write_text(json.dumps(package))
        return self.run_hook({"hook_event_name": "SessionStart"}, cwd=root)

    def test_enables_for_web_framework(self):
        for dep in ("next", "react", "vue", "svelte", "@angular/core", "astro"):
            with self.subTest(dep=dep), TempGitRepo() as root:
                self._run_in(root, {"dependencies": {dep: "^1.0.0"}})
                self.assertTrue((root / ".claude" / ".ui-verify-enabled").is_file(), dep)

    def test_enables_from_dev_dependencies(self):
        with TempGitRepo() as root:
            self._run_in(root, {"devDependencies": {"vue": "^3"}})
            self.assertTrue((root / ".claude" / ".ui-verify-enabled").is_file())

    def test_does_not_enable_for_non_web(self):
        with TempGitRepo() as root:
            self._run_in(root, {"dependencies": {"express": "^4", "lodash": "^4"}})
            self.assertFalse((root / ".claude" / ".ui-verify-enabled").exists())

    def test_partial_name_does_not_match(self):
        """`react-native-cli` のような部分一致で有効化しない（完全一致が仕様）."""
        with TempGitRepo() as root:
            self._run_in(root, {"dependencies": {"preact-compat-shim": "^1"}})
            self.assertFalse((root / ".claude" / ".ui-verify-enabled").exists())

    def test_removes_flag_when_package_json_disappears(self):
        """**有効化だけでなく無効化も**する（Web でなくなったのに残ると誤って gate が働く）."""
        with TempGitRepo() as root:
            flag = root / ".claude" / ".ui-verify-enabled"
            flag.parent.mkdir(exist_ok=True); flag.touch()
            self._run_in(root, None)
            self.assertFalse(flag.exists())

    def test_removes_flag_when_web_dep_removed(self):
        with TempGitRepo() as root:
            flag = root / ".claude" / ".ui-verify-enabled"
            flag.parent.mkdir(exist_ok=True); flag.touch()
            self._run_in(root, {"dependencies": {"express": "^4"}})
            self.assertFalse(flag.exists())

    def test_is_silent(self):
        with TempGitRepo() as root:
            self.assertSilent(self._run_in(root, {"dependencies": {"next": "^14"}}))


class UiVerifyGateTest(HookTestCase):
    """PreToolUse(commit): 未確認の UI 変更があれば促す（ブロックはしない）."""

    PLUGIN = "dev-workflow"
    SCRIPT = "hooks/scripts/ui-verify-gate.sh"

    def _setup(self, root: Path, *, enabled: bool, pending: str | None, branch: str | None = "work"):
        TempGitRepo.at(root).branch("work")
        d = root / ".claude"; d.mkdir(exist_ok=True)
        if enabled:
            (d / ".ui-verify-enabled").touch()
        if pending is not None:
            origin = "" if branch is None else f"{branch}\n{'a' * 40}\n"
            (d / ".ui-verify-pending").write_text(f"{pending}\n2026-08-17T00:00:00Z\n{origin}")

    def test_fires_when_unverified(self):
        with TempGitRepo() as root:
            self._setup(root, enabled=True, pending="unverified")
            self.assertFired(self.run_hook(self.bash_payload("git commit -m x"), cwd=root),
                             "ui-verify")

    def test_silent_when_already_verified(self):
        for status in ("verified-local", "verified-snap"):
            with self.subTest(status=status), TempGitRepo() as root:
                self._setup(root, enabled=True, pending=status)
                self.assertSilent(self.run_hook(self.bash_payload("git commit -m x"), cwd=root))

    def test_fires_when_the_verified_mark_is_not_of_this_branch(self):
        """別のブランチの確認済みと、ブランチの無い古い形では黙らない（GitHub issue #685）."""
        for status in ("verified-local", "verified-snap"):
            for branch in ("other", "work2", None):
                with self.subTest(status=status, branch=branch), TempGitRepo() as root:
                    self._setup(root, enabled=True, pending=status, branch=branch)
                    # UI を触っていないブランチでは鳴らさない
                    (root / "routes").mkdir()
                    (root / "routes" / "users.ts").touch()
                    self.assertSilent(self.run_hook(self.bash_payload("git commit -m x"), cwd=root))
                    (root / "a.tsx").touch()
                    res = self.run_hook(self.bash_payload("git commit -m x"), cwd=root)
                    self.assertFired(res, "今のブランチの動作確認の印がありません")
                    self.assertNotIn("rm .claude", res.stdout)

    def test_silent_after_ui_change_or_commit_on_the_verified_branch(self):
        """確認した後の小修正とコミットでは「未」に戻さない（帯が注記する）."""
        with TempGitRepo() as root:
            self._setup(root, enabled=True, pending="verified-snap")
            with (root / ".claude" / ".ui-verify-pending").open("a") as f:
                f.write("2026-08-18T00:00:00Z\n")
            TempGitRepo.at(root).commit("feat: a")
            self.assertSilent(self.run_hook(self.bash_payload("git commit -m x"), cwd=root))

    def test_silent_when_not_enabled(self):
        with TempGitRepo() as root:
            self._setup(root, enabled=False, pending="unverified")
            self.assertSilent(self.run_hook(self.bash_payload("git commit -m x"), cwd=root))

    def test_silent_without_pending(self):
        with TempGitRepo() as root:
            self._setup(root, enabled=True, pending=None)
            self.assertSilent(self.run_hook(self.bash_payload("git commit -m x"), cwd=root))

    def test_silent_for_non_commit_command(self):
        with TempGitRepo() as root:
            self._setup(root, enabled=True, pending="unverified")
            for cmd in ("git push", "ls", 'echo "git commit"'):
                with self.subTest(cmd=cmd):
                    self.assertSilent(self.run_hook(self.bash_payload(cmd), cwd=root))

    def test_silent_outside_a_repository(self):
        """repo でない dir での commit は失敗するので、そこに未確認の印が残っていても促さない."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mark = root / ".claude"
            mark.mkdir()
            (mark / ".ui-verify-enabled").touch()
            (mark / ".ui-verify-pending").write_text("unverified\n2026-08-17T00:00:00Z\n")
            (root / "a.tsx").touch()
            res = self.run_hook(self.bash_payload("git commit -m x", cwd=tmp), cwd=root)
            self.assertSilent(res)
            self.assertIn("not in this repository", res.stderr)
            # 同じ印でも、repo になれば促す
            TempGitRepo.at(root).git("init", "-q")
            self.assertFired(self.run_hook(self.bash_payload("git commit -m x", cwd=tmp), cwd=root), "ui-verify")

    def test_dash_c_reads_the_mark_where_the_hook_runs(self):
        """印は書く側と同じく hook の作業ディレクトリのものを見る。別の repo への commit では黙る（GitHub issue #791）."""
        with TempGitRepo() as here, TempGitRepo() as other, tempfile.TemporaryDirectory() as plain:
            TempGitRepo.at(here).commit("init")
            wt = here.parent / (here.name + "-wt")
            self.addCleanup(shutil.rmtree, wt, True)
            TempGitRepo.at(here).git("worktree", "add", "-q", "-b", "wt", str(wt))
            web = here / "web"
            web.mkdir()
            self._setup(web, enabled=True, pending="unverified")
            for form in ("git commit -m x", "git -C . commit -m x", "git -C .. commit", f"git -C {web} commit",
                         f"git -C {wt} commit -m x", f'git -C "{wt}" commit -m x', "GIT_DIR=x git status; git commit",
                         f"git -C {other} commit; git -C {wt} commit"):
                with self.subTest(form=form):
                    self.assertFired(self.run_hook(self.bash_payload(form, cwd=str(web)), cwd=web), "ui-verify")
            for form in (f"git -C {other} commit -m x", f"git -C {plain} commit", f"git -C {other}/gone commit",
                         'git -C "$DIR" commit -m x', "GIT_DIR=x git commit"):
                with self.subTest(form=form):
                    res = self.run_hook(self.bash_payload(form, cwd=str(web)), cwd=web)
                    self.assertSilent(res)
                    self.assertNotIn("Unexpected", res.stderr)
            # hook のディレクトリの配下の別の repo は、印がここに付くので知らせる
            inner = web / "inner"
            inner.mkdir()
            TempGitRepo.at(inner).git("init", "-q")
            self.assertFired(self.run_hook(self.bash_payload("git -C inner commit", cwd=str(web)), cwd=web), "ui-verify")
            # hook がメインのチェックアウトで走る回も、書き方で結果が変わらない
            for form in ("git commit", "git -C . commit", f"git -C {wt} commit"):
                with self.subTest(form=form, cwd="wt"):
                    self.assertFired(self.run_hook(self.bash_payload(form, cwd=str(wt)), cwd=web), "ui-verify")

    def test_never_blocks(self):
        with TempGitRepo() as root:
            self._setup(root, enabled=True, pending="unverified")
            self.assertNotEqual(
                self.run_hook(self.bash_payload("git commit -m x"), cwd=root).returncode, 2)


class CommitRouteCheckTest(HookTestCase):
    """PreToolUse(commit): git-commit-helper を通らない git commit を知らせる（止めない / GitHub issue #633）.

    transcript は実物と同じ形の行（`origin.kind` / Skill の tool_use / compaction の要約）を組んで渡す。
    知らせるだけの hook なので、判定できない回はすべて黙る側に倒れることを厚く見る。
    """

    PLUGIN = "dev-workflow"
    SCRIPT = "hooks/scripts/commit-route-check.sh"

    @staticmethod
    def human(text: str) -> dict:
        return {"type": "user", "origin": {"kind": "human"}, "message": {"role": "user", "content": text}}

    @staticmethod
    def skill(name: str) -> dict:
        return {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "t1", "name": "Skill", "input": {"skill": name}}]}}

    @staticmethod
    def bash(command: str) -> dict:
        return {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "t2", "name": "Bash", "input": {"command": command}}]}}

    def _transcript(self, *entries: dict) -> str:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "t.jsonl"
        # 実物の transcript と同じく区切りに空白を入れない
        path.write_text("".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n"
                                for e in entries))
        return str(path)

    def _run(self, command: str, *entries: dict, **kw):
        payload = self.bash_payload(command)
        if entries:
            payload["transcript_path"] = self._transcript(*entries)
        return self.run_hook(payload, **kw)

    # --- 知らせるもの ---
    def test_fires_on_direct_commit_after_request(self):
        """issue の再現: コミットボタンの依頼文の後に skill を通らず git commit."""
        res = self._run("git commit -m x",
                        self.human("作業ツリーの変更を、内容に合ったメッセージでコミットしてください"),
                        self.bash("git status"))
        self.assertFired(res, "git-commit-helper")

    def test_fires_for_commit_forms(self):
        for cmd in ("git add -A && git commit -m x", "git -C /tmp/x commit -m x",
                    "git commit -F - <<'EOF'\nmsg\nEOF", "FOO=1 git commit -m x"):
            with self.subTest(cmd=cmd):
                self.assertFired(self._run(cmd, self.human("コミットして")))

    def test_fires_when_helper_ran_before_the_window(self):
        """直近 2 つの発言より前の起動は数えない."""
        res = self._run("git commit -m x", self.human("コミットして"),
                        self.skill("dev-workflow:git-commit-helper"),
                        self.human("次の作業"), self.human("またコミットして"))
        self.assertFired(res)

    # --- 黙るもの ---
    def test_silent_after_helper_in_this_turn(self):
        for name in ("dev-workflow:git-commit-helper", "dev-workflow:commit", "git-commit-helper"):
            with self.subTest(name=name):
                res = self._run("git commit -m x", self.human("コミットして"), self.skill(name))
                self.assertSilent(res)
                self.assertNotIn("Unexpected", res.stderr)

    def test_silent_when_user_confirmed_after_helper_asked(self):
        """skill が確認を出してターンを終え、利用者の「y」の後にコミットする回（実測の誤検知の主因）."""
        self.assertSilent(self._run("git commit -m x", self.human("コミットして"),
                                    self.skill("dev-workflow:git-commit-helper"), self.human("y")))

    def test_silent_after_slash_command(self):
        for tag in ("/dev-workflow:commit", "/commit", "/dev-workflow:git-commit-helper"):
            with self.subTest(tag=tag):
                text = f"<command-message>commit</command-message>\n<command-name>{tag}</command-name>"
                self.assertSilent(self._run("git commit -m x", self.human(text)))

    def test_command_tag_outside_a_prompt_does_not_count(self):
        """ツールの入出力に載った `<command-name>` は起動とみなさない."""
        res = self._run("git commit -m x", self.human("コミットして"),
                        self.bash("echo '<command-name>/dev-workflow:commit</command-name>'"))
        self.assertFired(res)

    def test_other_skill_does_not_count(self):
        self.assertFired(self._run("git commit -m x", self.human("コミットして"),
                                   self.skill("code-review:self-review")))

    def test_reminder_only_prompt_is_not_a_boundary(self):
        """アプリが `human` の名で差し込む `<system-reminder>` だけの行は利用者の発言に数えない."""
        res = self._run("git commit -m x", self.human("コミットして"),
                        self.skill("dev-workflow:git-commit-helper"), self.human("y"),
                        self.human("<system-reminder>\nLinked sessions now\n</system-reminder>"))
        self.assertSilent(res)

    def test_shell_and_local_command_lines_are_not_prompts(self):
        """`!` のシェル入出力・ローカルのコマンドの出力だけの行は利用者の発言に数えない."""
        for text in ("<bash-input>git status</bash-input>",
                     "<bash-stdout>clean</bash-stdout><bash-stderr></bash-stderr>",
                     "<local-command-stdout>Set model</local-command-stdout>"):
            with self.subTest(text=text):
                res = self._run("git commit -m x", self.human("コミットして"),
                                self.skill("dev-workflow:git-commit-helper"), self.human("y"),
                                self.human(text))
                self.assertSilent(res)
                self.assertNotIn("Unexpected", res.stderr)

    def test_non_object_lines_are_skipped(self):
        """オブジェクトでない JSON 行（配列・文字列）で判定器が落ちない."""
        path = self._transcript(self.human("コミットして"))
        with open(path, "a") as fh:
            fh.write('["Skill","human"]\n"human Skill"\n')
        res = self.run_hook({**self.bash_payload("git commit -m x"), "transcript_path": path})
        self.assertFired(res)
        self.assertNotIn("Unexpected", res.stderr)

    def test_skill_body_line_is_not_a_prompt(self):
        """skill の本文の差し込み（`type: user` で `origin` が無く、`turnOrigin: human` を持つ行）は利用者の発言に数えない.

        数えると、helper を起動した直後の行で窓が埋まり、その手前の起動に届かない。
        """
        body = {"type": "user", "isMeta": True, "turnOrigin": "human",
                "message": {"role": "user", "content": [{"type": "text", "text": "git-commit-helper の手順"}]}}
        res = self._run("git commit -m x", self.human("コミットして"),
                        self.skill("dev-workflow:git-commit-helper"), body, self.human("y"))
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr)

    def test_skill_named_line_without_content_list_is_not_an_invocation(self):
        """`"Skill"` を含んでも content が配列でない行（進捗の行など）は起動に数えず、判定器も落ちない."""
        progress = {"type": "progress", "data": {"tool": "Skill"}}
        res = self._run("git commit -m x", self.human("コミットして"), progress)
        self.assertFired(res)
        self.assertNotIn("Unexpected", res.stderr)

    def test_silent_without_human_prompt(self):
        """別のセッションから始まった会話など、利用者の発言が無ければ判定しない."""
        peer = {"type": "user", "origin": {"kind": "peer"}, "message": {"role": "user", "content": "コミットして"}}
        self.assertSilent(self._run("git commit -m x", peer))

    def test_silent_when_compaction_comes_first(self):
        boundary = {"type": "system", "subtype": "compact_boundary"}
        self.assertSilent(self._run("git commit -m x", self.human("コミットして"), boundary))
        summary = {"type": "user", "isCompactSummary": True,
                   "message": {"role": "user", "content": "This session is being continued"}}
        self.assertSilent(self._run("git commit -m x", self.human("コミットして"), summary))

    def test_silent_when_compaction_sits_between_prompts(self):
        """発言 1 つの後で compaction の境界に当たったら、窓が埋まる前でも判定しない."""
        boundary = {"type": "system", "subtype": "compact_boundary"}
        res = self._run("git commit -m x", self.human("コミットして"), boundary, self.human("y"))
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr)

    def test_fires_on_prompt_with_content_list(self):
        """画像や貼り付けを含む発言は content が配列で入る。その text を読まないと発言に数えず、判定しないまま黙る."""
        prompt = {"type": "user", "origin": {"kind": "human"},
                  "message": {"role": "user", "content": [{"type": "text", "text": "コミットして"}]}}
        self.assertFired(self._run("git commit -m x", prompt))

    def test_silent_without_transcript(self):
        res = self._run("git commit -m x")
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr)
        res = self.run_hook({**self.bash_payload("git commit -m x"), "transcript_path": "/nonexistent/t.jsonl"})
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr)

    def test_broken_lines_are_skipped(self):
        """壊れた行は読み飛ばし、ERR trap で落ちない."""
        path = self._transcript(self.human("コミットして"))
        with open(path, "a") as fh:
            fh.write('{"type":"user","origin":{"kind":"human"\n')
        res = self.run_hook({**self.bash_payload("git commit -m x"), "transcript_path": path})
        self.assertFired(res)
        self.assertNotIn("Unexpected", res.stderr)

    def test_silent_for_non_commit_command(self):
        for cmd in ("git push", "git status", 'echo "git commit"', "git log --grep commit",
                    "git commit-tree HEAD^{tree}", "cat <<'EOF'\ngit commit -m x\nEOF",
                    # 本文の 2 行目以降も heredoc の中（終わりの行を「区切りと違う行」と取り違えると 1 行目で抜ける）
                    "cat <<'EOF'\nmemo\ngit commit -m x\nEOF"):
            with self.subTest(cmd=cmd):
                self.assertSilent(self._run(cmd, self.human("コミットして")))

    def test_silent_without_python3(self):
        res = self._run("git commit -m x", self.human("コミットして"),
                        env_extra={"PATH": self.path_with_only("awk", "jq")})
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr)

    def test_never_blocks(self):
        res = self._run("git commit -m x", self.human("コミットして"))
        self.assertEqual(res.returncode, 0)
        self.assertNotIn('"decision"', res.stdout)
        self.assertNotIn("permissionDecision", res.stdout)


class CommandMatchTest(HookTestCase):
    """4 つの hook が共有する、コマンドの位置にある git の見分け方（hooks/lib/command-match.sh / GitHub issue #650）.

    形の一覧は push-reminder に全数を当て、ほかの 3 つは SPLIT_* だけを当てる（同じ関数を呼ぶ配線の確認）。
    """

    PLUGIN = "dev-workflow"

    FIRES = (
        "{g}", "{g};ls", "(cd a && {g})", "x=$({g})", "a && {g} -q | tail -1", "/usr/bin/{g}",
        "timeout 60 {g}", "! {g}", "if ! {g} -q; then exit 1; fi", "while true; do {g}; done",
        "echo a | xargs {g}", "sudo {g}", "mise exec -- {g}", "A=1 B='x y' env C=2 {g}",
        "true \\\n  && {g}", "git add -A\n{g} \\\n  -q",
        # コメントとクオートの中の引用符が、後ろのコマンドを飲み込まない
        "# don't stop\n{g} -q 'x'", "echo \"it's\" && {g} \"that's\"", 'echo "a \\" b" && {g}',
        "echo \\' && {g} 'x'", "echo a#b && {g}",
        "cat <<\\EOF\nbody\nEOF\n{g}",
        # 前置きのコマンドと、値を取るオプション
        "x=$((1 << n))\n{g}", "((i<<2)); {g}", "uv run {g}", "direnv exec . {g}", "stdbuf -oL {g}", "eval {g}",
        "xargs -I {} {g}", "env -C /tmp {g}", "timeout --signal KILL 60 {g}", "nix develop -c {g}",
        # `$( )` の中は別のコマンドとして読み、外側の引数を切らない
        'x="$({g})"', "echo `{g}`", "diff <({g}) x", 'x="$(case a in y) echo "b";; esac)"; {g}',
        "case $x in\n a|b) :;;\n c) {g};;\nesac", "f() { {g}; }",
        # heredoc の開始に見えるだけの `<<` と、記号を含む区切り語・2 つ続く heredoc
        "echo a # <<EOF\n{g}", "cat <<<'<<EOF'\n{g}", "cat <<A <<B\n1\nA\n2\nB\n{g}", ">log {g}",
        "let x=1<<2\n{g}", "a[1<<n]=x\n{g}", "cat 3<<EOF\nx\nEOF\n{g}", "cat<<EOF\nx\nEOF\n{g}",
        # `${ }` と `$[ ]` の中の記号・バッククォートの中のコメント・heredoc を開いた行の続き
        "echo ${x%%<<*}\n{g}", "x=$[1<<2]; y=$[a[1]<<2]\n{g}", 'echo "${x:-don\'t}"; {g} "it\'s"', "echo ${x:-(a;b)}; {g}",
        "echo \"${x%'\"'}\"; {g}", "echo a `# note` && {g}", "cat > f <<'EOF' && \\\n{g}\nbody\nEOF",
        # 値の分からない語・小数・引数を取る前置き
        "timeout 1.5 {g}", 'timeout "$T" {g}', "timeout $T {g}", "xargs -d '\\n' {g}", '>"$LOG" {g}', "A[0]=1 {g}",
        "mise x node@20 -- {g}", "nix shell nixpkgs#git -c {g}", "function f { {g}; }", "gtimeout 60 {g}",
        # heredoc の終わりの行に続く閉じ括弧・クオートしていない heredoc の本文の `$( )`
        "x=$(cat <<EOF\nb\nEOF)\n{g}", 'x="$(cat <<\'EOF\'\nit\'s\nEOF)" && {g}', "cat <<EOF\na $({g}) b\nEOF",
        "cat <<EOF\n`{g}`\nEOF", "cat <<EOF\ndon't ${x:-it's} \\$(\nEOF\n{g}", "cat <<A <<'B'\n$(ls\n)\nA\n$(\nB\n{g}",
        # リダイレクト先の置換・配列
        "ls > >(tee x); {g}", "a=(x y); {g}", "cmd=({g} -q)",
    )
    SILENT = (
        "echo {g}", "grep -rn {g} docs/", "echo pseudo {g}", "echo do {g}", "{g}-x", "echo '{g}'",
        "# {g}", "ls # ; {g}", "echo 'a\n{g}\nb'", 'echo "a \\" ; {g}"',
        "cat > f <<'EOF'\n{g}\nEOF", "cat > f <<\\EOF\n{g}\nEOF", "cat <<-DOC\n\t{g}\n\tDOC",
        'echo "$(cat <<\'EOF\'\nit\'s\n{g}\nEOF\n)"',
        "echo ${x:-; {g}}", 'echo "${x:-; {g}}"', "echo $[1; {g}]", "echo `# {g}` a", "cat <<A \\\n b\n{g}\nA",
        "cat <<'A B'\n{g}\nA B", "cat<<EOF\n{g}\nEOF", "cat <<1\n{g}\n1", "xargs -I{} echo {g}", 'echo "a; {g}"',
        "cat <<EOF\n{g}\nEOF", "cat <<EOF\n\\$({g})\nEOF", "cat <<'EOF'\n$({g})\nEOF", "cat <<EOF)\n{g}\nEOF)", "cat <<EOF\nEOF)\n{g}\nEOF",
        "a=(x\n{g}\n)", "echo 'a' \"b\n{g}\"",
    )

    #: 共通化の前に、commit の 3 つの hook の間で結果が割れていた形
    SPLIT_FIRES = ("/usr/bin/{g}", "timeout 60 {g}", "{g};ls", "(cd a && {g})",
                   # 共通化で、新しく 3 つとも拾うようになった形
                   "case $a in y) {g};; esac",
                   # 位置を見る判定に替えても、on-commit と ui-verify-gate が拾い続ける形
                   "FOO=$(date +%s) {g}", 'timeout "$T" {g}', "cat > m <<'END-MSG'\nit's\nEND-MSG\n{g}",
                   "sudo -u me {g}", "env -u GIT_DIR {g}", "grep '<<EOF' f\n{g}", "\\{g}", "echo $'it\\'s'; {g}")
    SPLIT_SILENT = ("echo {g}", "cat > f <<'EOF'\n{g}\nEOF")

    def _cases(self):
        """(スクリプト, コマンドの語, 発火したかを返す関数) を順に返す."""
        def fired(script, command):
            self.SCRIPT = script
            with TempGitRepo() as root:
                TempGitRepo.at(root).branch("work")
                TempGitRepo.at(root).commit("feat: a")
                claude = root / ".claude"
                claude.mkdir()
                (claude / ".ui-verify-enabled").touch()
                (claude / ".ui-verify-pending").write_text("unverified\nt\nwork\n\n")
                transcript = claude / "t.jsonl"
                transcript.write_text(json.dumps(CommitRouteCheckTest.human("コミットして")) + "\n")
                res = self.run_hook(self.bash_payload(command, transcript_path=str(transcript), cwd=str(root)),
                                    cwd=root)
                self.assertNotIn("Unexpected", res.stderr)
                if script.endswith("on-commit.sh"):
                    return (claude / "events.jsonl").exists()
                return res.fired
        for script, git in (("push-reminder", "git push"), ("commit-route-check", "git commit"),
                            ("ui-verify-gate", "git commit"), ("on-commit", "git commit")):
            yield f"hooks/scripts/{script}.sh", git, fired

    def test_fires_at_command_positions(self):
        for script, git, fired in self._cases():
            for form in self.FIRES if git == "git push" else self.SPLIT_FIRES:
                cmd = form.replace("{g}", git)
                with self.subTest(script=script, cmd=cmd):
                    self.assertTrue(fired(script, cmd))

    def test_silent_elsewhere(self):
        for script, git, fired in self._cases():
            for form in self.SILENT if git == "git push" else self.SPLIT_SILENT:
                cmd = form.replace("{g}", git)
                with self.subTest(script=script, cmd=cmd):
                    self.assertFalse(fired(script, cmd))

    def test_quoted_directory_does_not_hide_the_subcommand(self):
        """`git -C "$DIR" commit` のように、値がクオートの中でも拾う.

        ui-verify-gate だけは、別の repo への commit で知らせないよう、dir を決められない形で黙る（GitHub issue #791）
        """
        for script, git, fired in self._cases():
            sub = git.split()[1]
            for cmd in (f'git -C "$DIR" {sub}', f'git --git-dir "$D/.git" --work-tree "$D" {sub}'):
                with self.subTest(script=script, cmd=cmd):
                    self.assertEqual(fired(script, cmd), "ui-verify-gate" not in script)
            for cmd in (f"git -c 'user.name=a b' {sub} -q", f'"$BIN"/git {sub}'):
                with self.subTest(script=script, cmd=cmd):
                    self.assertTrue(fired(script, cmd))

    #: `if` を `*` で挟む形に広げて、hook が起動するようになった形（GitHub issue #791）
    PREFIXED = ("git -C . {s}", "git -c user.name=x {s}", "/usr/bin/git {s}", "git --no-pager -C . {s}")
    #: 広げた `if` に合うが、commit・push でないコマンド
    WIDENED_SILENT = (
        "git log --grep={s}", "git log --grep {s}", "git -C . log --grep={s}", 'echo "git {s}"', "echo 'git -C . {s}'",
        "echo /usr/bin/git {s}", "legit pr {s}", "legit {s}", "git {s}-graph write", "git show {s}", "git help {s}",
        "git add {s}.txt", "cat .git/{s}.txt", "rg 'git {s}' docs", "ls .github/{s}", "git status # {s}",
        "cat > f <<'EOF'\ngit -C . {s}\nEOF", "cat <<EOF\n/usr/bin/git {s}\nEOF", "git config alias.c {s}",
        "gh pr create --title 'git {s}'", "git tag -m 'git {s}' v1", "python3 -c 'print(\"git {s}\")'",
    )

    def test_prefixed_forms_fire(self):
        for script, git, fired in self._cases():
            for form in self.PREFIXED:
                cmd = form.replace("{s}", git.split()[1])
                with self.subTest(script=script, cmd=cmd):
                    self.assertTrue(fired(script, cmd))

    def test_unrelated_commands_reached_by_the_widened_condition_are_silent(self):
        for script, git, fired in self._cases():
            for form in self.WIDENED_SILENT:
                cmd = form.replace("{s}", git.split()[1])
                with self.subTest(script=script, cmd=cmd):
                    self.assertFalse(fired(script, cmd))

    def test_a_case_branch_inside_a_substitution_starts_a_command(self):
        """分岐の `)` を `$( )` の閉じ括弧に数えると、続く git が外側の echo の引数に見える."""
        for script, git, fired in self._cases():
            with self.subTest(script=script):
                self.assertTrue(fired(script, f"echo $(case $a in y) {git};; esac)"))

    def test_directory_with_a_newline_is_undecidable(self):
        """1 行 1 件で出すので、改行を含む dir は出さない."""
        lib = self.plugin_root / "hooks" / "lib" / "command-match.sh"
        proc = subprocess.run(["bash", "-c", 'set -euo pipefail; source "$1"; command_match_git_dirs "git commit" commit "$2"',
                               "_", str(lib), "/a\nb"], capture_output=True, text=True, timeout=30)
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (1, "", ""))

    def test_directory_of_the_call(self):
        """command_match_git_dirs: git が見る dir を呼び出しごとに出し、決められなければ 1 を返す."""
        lib = self.plugin_root / "hooks" / "lib" / "command-match.sh"
        home = str(Path.home())
        for cmd, want in (
            ("git commit", "/w"), ("/usr/bin/git commit -m x", "/w"), ("git -c a=b --no-pager commit", "/w"),
            ("git -C /a commit", "/a"), ("git -C sub commit", "/w/sub"), ("git -C /a -C b commit", "/a/b"),
            ('git -C "/a/b" commit -m "x"', "/a/b"), ("git -C '/a/b' commit", "/a/b"),
            ("git -C ~/r commit", home + "/r"), ("git -C ~ commit", home), ("git -c 'x=a b' -C /a commit", "/a"),
            ("cd q && git -C /a commit", "/a"), ("git -C /a push && git -C /b commit", "/b"),
            ("git -C /a commit; git -C /b commit", "/a\n/b"), ('git -C "$X" commit; git -C /b commit', "/b"),
            ("git -C /a commit && git commit", "/a\n/w"), ('git commit -m "GIT_DIR=x"', "/w"),
            ("cd q && git commit", "/w"),
            ('git commit -m "cd x"; git -C r commit', "/w\n/w/r"), ('echo "cd x"; git -C r commit', "/w/r"),
            ('git -C "$X" commit', None), ("git -C $X commit", None), ("git -C '/a b' commit", None),
            ('git -C "$X" -C b commit', None), ("git --git-dir=/x commit", None),
            ("git --git-dir /x --work-tree /y commit", None), ("GIT_DIR=/x git commit", None),
            ("GIT_WORK_TREE=/x git commit", None), ("cd q && git -C r commit", None),
            ("git -C /a commit --dry-run; git -C /b commit -m x", "/b"), ("git -C /a commit --amend", None),
            ("GIT_DIR=/x git status; git commit", "/w"), ("MY_GIT_DIR=/x git commit", "/w"),
            ("export GIT_DIR=/x; git commit", None), ("GIT_DIR=/x; git commit", "/w"),
            ("GIT_DIR=/x; export GIT_DIR; git commit", None), ("declare -gx GIT_DIR=/x; git commit", None),
            ("export GIT_DIR=/x; unset GIT_DIR; git commit", "/w"), ("export GIT_DIR=/x; (unset GIT_DIR); git commit", None),
            ("env -C /b git commit", None),
            ("sudo -D /b git commit", None), ("env --chdir=/b git commit", None), ("direnv exec /b git commit", None),
            ("env X=1 git -C /a commit", "/a"), ("sudo -u me git commit", "/w"), ("GIT_DIR=/x ls; git commit", "/w"),
            ("git commit; export GIT_DIR=/x", "/w"), ("git -C r commit && cd q", "/w/r"),
            ('git -C "/プロジェクト" commit', "/プロジェクト"), ("git -C /プロジェクト commit", "/プロジェクト"),
            ('git -C "/a/b(c)" commit', None), ('git -C "~/r" commit', None), ('git -C "/a/$X" commit', None),
            ("pushd q; git -C . commit", None), ("if cd q; then git -C r commit; fi", None), ("git -C /a push", None), ("ls", None),
        ):
            with self.subTest(cmd=cmd):
                proc = subprocess.run(
                    ["bash", "-c", 'set -euo pipefail; source "$1"; command_match_git_dirs "$2" commit /w "--dry-run|--amend"', "_", str(lib), cmd],
                    capture_output=True, text=True, timeout=30)
                self.assertEqual(proc.stderr, "")
                self.assertEqual((proc.returncode, proc.stdout.strip()), (1, "") if want is None else (0, want))

    CONDITIONS = {"on-commit.sh": "commit", "ui-verify-gate.sh": "commit", "commit-route-check.sh": "commit",
                  "push-reminder.sh": "push"}

    def test_hooks_json_conditions_match_prefixed_forms(self):
        """`if:` の照合は Claude Code の中にあるので、`*` の一致だけを近似し、期待値は実機で確かめた形に合わせる."""
        data = json.loads((self.plugin_root / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        conds: dict[str, list[str]] = {}
        for groups in data["hooks"].values():
            for hook in (h for g in groups for h in g["hooks"] if "if" in h):
                conds.setdefault(Path(hook["args"][0]).name, []).append(hook["if"])
        self.assertEqual(set(conds), {*self.CONDITIONS, "pr-create-check.sh"})
        for name, patterns in conds.items():
            # 同じ hook を `if` 違いで 2 つ登録すると、1 つのコマンドで 2 回動きうる
            self.assertEqual(len(patterns), 1, name)
            pattern = patterns[0].removeprefix("Bash(").removesuffix(")")
            if name == "pr-create-check.sh":
                hit = ("gh pr create", "gh pr ready 5", "/opt/homebrew/bin/gh pr create", "gh -R o/r pr new")
                miss = ("gh issue list", "gh api x", "git status", "ls")
            else:
                sub = self.CONDITIONS[name]
                hit = (f"git {sub}", *(f.replace("{s}", sub) for f in self.PREFIXED))
                miss = ("git status", "git log -1", "ls", f"echo {sub}")
            for cmd in hit:
                with self.subTest(name=name, cmd=cmd):
                    self.assertTrue(fnmatch.fnmatchcase(cmd, pattern))
            for cmd in miss:
                with self.subTest(name=name, cmd=cmd):
                    self.assertFalse(fnmatch.fnmatchcase(cmd, pattern))

    def test_on_commit_reads_flags_of_the_commit_only(self):
        """除外する `--amend` などは、commit の引数にあるときだけ効く."""
        fired = next(f for s, _, f in self._cases() if s.endswith("on-commit.sh"))
        script = "hooks/scripts/on-commit.sh"
        for cmd in ("git commit -qm x && gh pr create --help", "git log --help; git commit",
                    "git commit -F - <<'EOF'\nfix: --amend を直す\nEOF"):
            with self.subTest(cmd=cmd):
                self.assertTrue(fired(script, cmd))
        for cmd in ("git commit -q \\\n  --amend", "git commit --dry-run; git commit --help"):
            with self.subTest(cmd=cmd):
                self.assertFalse(fired(script, cmd))


class SkillRouteDetectorTest(unittest.TestCase):
    SCRIPT = Path(__file__).resolve().parents[3] / "dev-workflow" / "hooks" / "scripts" / "detect_skill_route.py"

    def test_a_past_call_that_cannot_be_judged_is_not_read_as_a_created_pr(self):
        """作ったと読むと、pr-creator で本文を直している途中の作成に「通っていない」と誤って知らせる."""
        human, skill = CommitRouteCheckTest.human, CommitRouteCheckTest.skill
        entries = [human("PR 作って"), skill("dev-workflow:pr-creator"),
                   {"message": {"content": [
                       {"type": "tool_use", "id": "c", "name": "Bash", "input": {"command": "gh pr create"}}]}},
                   {"message": {"content": [
                       {"type": "tool_result", "tool_use_id": "c", "content": "https://github.com/o/r/pull/3"}]}},
                   human("短くして"), human("OK")]
        with tempfile.TemporaryDirectory() as tmp:
            transcript = Path(tmp) / "t.jsonl"
            transcript.write_text("".join(json.dumps(e, separators=(",", ":")) + "\n" for e in entries))
            no_bash = Path(tmp) / "bin"
            no_bash.mkdir()
            for path, expected in ((os.environ["PATH"], "bypassed\n"), (str(no_bash), "")):
                with self.subTest(path=path):
                    res = subprocess.run([sys.executable, str(self.SCRIPT), "pr"],
                                         input=json.dumps({"transcript_path": str(transcript)}),
                                         capture_output=True, text=True, timeout=60, env={**os.environ, "PATH": path})
                    self.assertEqual((res.returncode, res.stdout, res.stderr), (0, expected, ""))

    def test_a_creation_beside_a_dry_run_is_a_created_pr(self):
        """同じコマンドの --dry-run は PR を作らないが、並んだ本番の作成まで無かったことにしない."""
        human, skill = CommitRouteCheckTest.human, CommitRouteCheckTest.skill
        for command, expected in (("gh pr create --dry-run && gh pr create", "bypassed\n"),
                                  ("gh pr create --dry-run", "")):
            entries = [human("PR 作って"), skill("dev-workflow:pr-creator"),
                       {"message": {"content": [
                           {"type": "tool_use", "id": "c", "name": "Bash", "input": {"command": command}}]}},
                       {"message": {"content": [
                           {"type": "tool_result", "tool_use_id": "c", "content": "https://github.com/o/r/pull/3"}]}},
                       human("短くして"), human("OK")]
            with self.subTest(command), tempfile.TemporaryDirectory() as tmp:
                transcript = Path(tmp) / "t.jsonl"
                transcript.write_text("".join(json.dumps(e, separators=(",", ":")) + "\n" for e in entries))
                res = subprocess.run([sys.executable, str(self.SCRIPT), "pr"],
                                     input=json.dumps({"transcript_path": str(transcript)}),
                                     capture_output=True, text=True, timeout=60)
                self.assertEqual((res.returncode, res.stdout, res.stderr), (0, expected, ""))


class PrCreateCheckTest(HookTestCase):
    """PreToolUse(gh pr create / ready): pr-creator を通らない作成を知らせ、意図しない Ready を 1 回止める（GitHub issue #744）."""

    PLUGIN = "dev-workflow"
    SCRIPT = "hooks/scripts/pr-create-check.sh"

    human = staticmethod(CommitRouteCheckTest.human)
    skill = staticmethod(CommitRouteCheckTest.skill)

    def setUp(self):
        repo = TempGitRepo()
        self.root = repo.__enter__()
        self.addCleanup(repo.__exit__)
        self.repo = TempGitRepo.at(self.root)
        self.repo.commit("init")
        # 開発機の設定を読まないようにする
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        # 経路の知らせだけを見るテストで Ready の確かめが働かないよう、止めない設定を置く（_config で置くリポジトリの設定が優先する）
        self._machine('{"pr_draft_default": false}')
        # 既定は pr-creator を通った回（Ready の確かめだけを見る）
        self.entries = [self.human("PR 作って"), self.skill("dev-workflow:pr-creator")]

    def _machine(self, text: str) -> Path:
        path = self.home / ".config" / "yuuki1036-claude-plugins" / "defaults.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def _config(self, text: str, root: Path | None = None):
        path = (root or self.root) / ".claude" / "dev-workflow.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)

    def _run(self, command: str, cwd: Path | None = None, session: str | None = "s1", **kw):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        transcript = Path(tmp.name) / "t.jsonl"
        transcript.write_text("".join(json.dumps(e, separators=(",", ":")) + "\n" for e in self.entries))
        payload = self.bash_payload(command, transcript_path=str(transcript), cwd=str(cwd or self.root))
        if session is not None:
            payload["session_id"] = session
        kw["env_extra"] = {"HOME": str(self.home), **kw.get("env_extra", {})}
        # Desktop の worktree のセッションと同じく、hook 自身はメインのチェックアウトで走らせる
        res = self.run_hook(payload, cwd=self.root, **kw)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res

    def _reason(self, res) -> str | None:
        out = json.loads(res.stdout)["hookSpecificOutput"] if res.stdout.strip() else {}
        return out.get("permissionDecisionReason") if out.get("permissionDecision") == "deny" else None

    def assertDenied(self, res, contains: str = "[pr-ready]"):
        self.assertIn(contains, self._reason(res) or "", res)

    def assertPasses(self, res):
        """止めず、知らせもせず、途中で死んでもいない."""
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr)

    # --- 経路の知らせ ---
    def test_tells_when_pr_creator_was_not_used(self):
        self.entries = [self.human("PR 作って")]
        for cmd in ("gh pr create --fill", "gh pr new -t x", "git push && gh pr create", "gh -R o/r pr create",
                    "gh pr -R o/r create", "GH_TOKEN=x gh pr create", "gh pr create --draft"):
            with self.subTest(cmd=cmd):
                res = self._run(cmd)
                self.assertFired(res, "dev-workflow:pr-creator")
                self.assertIsNone(self._reason(res))

    def test_other_skills_do_not_count_as_pr_creator(self):
        for name in ("dev-workflow:git-commit-helper", "other:pr", "commit"):
            with self.subTest(name=name):
                self.entries = [self.human("PR 作って"), self.skill(name)]
                self.assertFired(self._run("gh pr create"), "pr-creator")

    def test_silent_when_pr_creator_was_used(self):
        for entries in ([self.human("PR 作って"), self.skill("dev-workflow:pr-creator")],
                        [self.human("PR 作って"), self.skill("dev-workflow:pr")],
                        [self.human("PR 作って"), self.skill("pr-creator"), self.human("y")],
                        [self.human("<command-name>/dev-workflow:pr</command-name>")]):
            with self.subTest(entries=entries):
                self.entries = entries
                self.assertPasses(self._run("gh pr create --fill"))

    def test_a_result_line_with_a_bare_string_is_still_judged(self):
        url = "https://github.com/o/r/pull/3"
        self.entries = [self.human("PR 作って"), self.skill("pr-creator"),
                        {"message": {"role": "assistant", "content": [
                            {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "gh pr create"}}]}},
                        {"message": {"role": "user", "content": [
                            "text", {"type": "tool_result", "tool_use_id": "t1", "content": url}]}},
                        *(self.human(t) for t in ("a", "b", "c", "もう 1 本 PR 作って"))]
        self.assertFired(self._run("gh pr create"), "pr-creator")

    def test_revising_the_body_does_not_lose_the_route(self):
        """本文の直しをチャットで何度受けても、作るまでは pr-creator の続き."""
        started = [self.human("PR 作って"), self.skill("pr-creator")]
        talk = [self.human("短くして"), self.human("もう少し"), self.human("OK")]
        url = "https://github.com/o/r/pull/3"

        def call(command, result, error=False, name="Bash"):
            return [{"message": {"role": "assistant", "content": [
                        {"type": "tool_use", "id": "t1", "name": name, "input": {"command": command}}]}},
                    {"message": {"role": "user", "content": [
                        {"type": "tool_result", "tool_use_id": "t1", "content": result, "is_error": error}]}}]
        create = call("gh pr create --draft", url)
        for entries in (started + talk, started + create[:1] + talk,
                        started + call("gh pr view", url) + talk,
                        # 止められた・失敗した作成と、PR を作らないコマンド
                        started + call("gh pr create", f"a pull request for branch x already exists:\n{url}", error=True) + talk,
                        started + call("gh pr create", "GraphQL: error", error=True) + talk,
                        started + call("gh pr create --dry-run=true", url) + talk,
                        started + call("gh pr create", f"[pr-ready] {url}", error=True) + talk,
                        started + call("gh pr create --dry-run", "Would have created") + talk,
                        started + call('git commit -m "gh pr create を直す" && gh pr view 3', url) + talk,
                        started + call("grep -rn 'gh pr create' docs", url) + talk,
                        started + call("gh pr create --dry-run -b x", url) + talk,
                        # 起動が要約に畳まれたかもしれない
                        started + [{"isCompactSummary": True}] + talk):
            with self.subTest(entries=entries):
                self.entries = entries
                self.assertPasses(self._run("gh pr create"))
        # 作った後は、次の PR に改めて起動が要る
        mcp = call(None, json.dumps({"html_url": url}), name="mcp__github__create_pull_request")
        for entries in (started + create + talk, started + talk[:1] + create + talk[1:], started + mcp + talk, talk,
                        # 添付だけが失敗した作成は、PR ができている
                        started + call("gh pr create --attach a.png", f"{url}\nupload failed", error=True) + talk):
            with self.subTest(entries=entries):
                self.entries = entries
                self.assertFired(self._run("gh pr create"), "pr-creator")

    def test_a_call_before_the_created_pr_does_not_reopen_the_route(self):
        """transcript は後ろから読む。PR の作成を見つけた後に、それより前の呼び出しで判定を戻さない."""
        def call(tid, command, result):
            return [{"message": {"content": [{"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": command}}]}},
                    {"message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": result}]}}]
        self.entries = [self.human("PR 作って"), self.skill("pr-creator"), self.human("短くして"), self.human("もう少し"),
                        self.human("OK"), *call("t1", "ls", "a"),
                        *call("t2", "gh pr create", "https://github.com/o/r/pull/3"), self.human("もう 1 本 PR 作って")]
        self.assertFired(self._run("gh pr create"), "pr-creator")

    def test_many_past_calls_do_not_exhaust_the_timeout(self):
        """判定は過去の呼び出しごとに bash を起動しうる。hook の timeout に届くと、Ready の確かめまで動かない."""
        def calls(command, n):
            return [e for i in range(n) for e in (
                {"message": {"content": [{"type": "tool_use", "id": f"c{i}", "name": "Bash", "input": {"command": command}}]}},
                {"message": {"content": [{"type": "tool_result", "tool_use_id": f"c{i}", "content": "https://github.com/o/r/pull/3"}]}})]
        # PR を作りえないコマンドは数えない
        self.entries = [self.human("PR 作って"), *calls("gh pr view", 400)]
        self.assertFired(self._run("gh pr create"), "pr-creator")
        self.entries = [self.human("PR 作って"), *calls("gh pr create --dry-run", 400)]
        self.assertPasses(self._run("gh pr create"))

    def test_lone_surrogate_in_the_transcript(self):
        self.entries = [self.human("PR 作って"),
                        {"message": {"content": [{"type": "tool_use", "id": "c", "name": "Bash", "input": {"command": "gh pr create -t \ud83d"}}]}},
                        {"message": {"content": [{"type": "tool_result", "tool_use_id": "c", "content": "https://github.com/o/r/pull/3"}]}}]
        res = self._run("gh pr create")
        self.assertFired(res, "pr-creator")
        self.assertNotIn("Unexpected", res.stderr)

    def test_silent_when_the_route_is_undecidable(self):
        for entries in ([], [self.skill("other")], [self.human("PR 作って"), {"isCompactSummary": True}]):
            with self.subTest(entries=entries):
                self.entries = entries
                self.assertPasses(self._run("gh pr create"))

    def test_silent_for_other_commands(self):
        """設定があり pr-creator も通っていない（＝create なら必ず鳴る）状態で、PR を作らない形は黙る."""
        self.entries = [self.human("PR 作って")]
        self._config('{"pr_draft_default": true}')
        for cmd in ("gh pr view", "gh pr list", "gh pr edit 1", "gh pr create-x", "gh issue create", "echo gh pr create",
                    'git commit -m "gh pr create を直す"', "cat > f <<'EOF'\ngh pr create\ngh pr ready\nEOF",
                    "gh pr create --help", "gh pr create -h", "gh pr create --dry-run", "gh pr create --web",
                    "gh pr create -w", "gh pr create -fw", "gh pr create --web=true", "gh pr create -wB=x",
                    "gh pr ready 1 --undo=true", "gh pr ready --help", "gh pr ready 1 --undo", "gh pr ready --undo", "", "ls"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self._run(cmd))
        self.assertDenied(self._run("gh pr create"))

    # --- Ready の確かめ ---
    def test_stops_ready_once_when_draft_is_the_default(self):
        self._config('{"pr_draft_default": true}')
        for cmd in ("gh pr create --title x --body y", "gh pr ready 12"):
            with self.subTest(cmd=cmd):
                self.assertDenied(self._run(cmd))
                self.assertPasses(self._run(cmd))

    def test_ready_alone_is_not_told_the_creation_route(self):
        """gh pr ready は PR を作らないので、pr-creator を通るようには言わない."""
        self.entries = [self.human("Ready にして")]
        self.assertPasses(self._run("gh pr ready 12"))
        self.assertFired(self._run("gh pr create"), "pr-creator")

    def test_ready_confirmed_together_with_create_is_not_asked_again(self):
        self._config('{"pr_draft_default": true}')
        self.assertDenied(self._run("gh pr create --fill && gh pr ready"))
        self.assertPasses(self._run("gh pr ready"))

    def test_escaped_multibyte_does_not_slip_through(self):
        self._config('{"pr_draft_default": true}')
        for i, cmd in enumerate(("gh pr create --title \\「x --fill", "gh pr ready \\日本")):
            with self.subTest(cmd=cmd):
                self.assertDenied(self._run(cmd, session=f"s{i}"))

    def test_words_in_the_body_do_not_ask_again(self):
        self._config('{"pr_draft_default": true}')
        self.assertDenied(self._run('gh pr create --title "x" --body "fix checkout flow"'))
        self.assertPasses(self._run('gh pr create --title "x" --body "fix checkout flow; cd a --repo b"'))

    def test_reason_when_draft_may_be_hidden(self):
        self._config('{"pr_draft_default": true}')
        for i, cmd in enumerate(('gh pr create "--draft"', 'gh pr create --draft="true"', "gh pr create --fill $DRAFT",
                                 'gh pr create --title "x" $DRAFT', 'gh pr create --title="x" $DRAFT', 'gh pr create -t"x" "--draft"',
                                 'cmd=(gh pr create --title "$T"); cmd+=(--draft); "${cmd[@]}"',
                                 'cmd=(\n gh pr create\n --fill\n)\n"${cmd[@]}"')):
            with self.subTest(cmd=cmd):
                self.assertDenied(self._run(cmd, session=f"s{i}"), "読み取れません")
        for i, cmd in enumerate(('gh pr create --title "x" --body "y"', "gh pr create -t $T", 'gh pr create --fill -b "y"', 'gh pr create -ft "y"',
                                 'gh pr create --title="x"', 'gh pr create --fill > "$LOG"', 'gh pr create --fill -F - <<< "$B"')):
            with self.subTest(cmd=cmd):
                self.assertDenied(self._run(cmd, session=f"t{i}"), "PR を Ready にします")

    def test_stops_when_draft_is_only_mentioned_or_disabled(self):
        """`--draft` が create の引数でない回は Ready になる."""
        self._config('{"pr_draft_default": true}')
        for i, cmd in enumerate(('gh pr create --title "--draft を直す"', "gh pr create --draft=false", "gh pr create -d=false", "gh pr create --draft --draft=false", "gh pr create --fill --web=false",
                                 "gh pr create --fill; echo --draft", "gh pr create --fill # --draft は付けない",
                                 "gh pr create -Bdevelop", "gh pr create -rdave --fill", 'URL="$(gh pr create --fill)"',
                                 "cat > b <<'END-DOC'\nx\nEND-DOC\ngh pr create --fill",
                                 "gh pr create --draft && gh pr ready", "cat <<EOF > out\nPR: $(gh pr create --fill)\nEOF", "gh pr create -t x; gh pr create --draft")):
            with self.subTest(cmd=cmd):
                self.assertDenied(self._run(cmd, session=f"s{i}"))

    def test_draft_creation_passes(self):
        self._config('{"pr_draft_default": true}')
        for cmd in ("gh pr create --draft", "gh pr create -d", "gh pr create -fd", "gh pr create --draft=true", "gh pr create --draft=false --draft",
                    'gh pr create --body "$(cat <<\'EOF\'\nbody\nEOF)" --draft', "cmd=(gh pr create --draft)", "gh pr create --draft=1",
                    "gh pr create -dB=main", "gh pr create --title a `# c` --draft", "gh pr create --title ${T:-(x)} --draft",
                    "gh pr create \\\n  --title x \\\n  --draft", 'gh pr create --title "don\'t" --draft --body "it\'s"',
                    "gh pr create --title x 2>&1 --draft", "gh pr create -dfBdevelop", "gh pr create --draft>log",
                    "URL=$(gh pr create --title x --draft)", "(cd . && gh pr create --draft)", "N=$(gh pr ready 5 --undo)",
                    "gh pr create --title $(git log -1 | head -1) --draft",
                    'gh pr create --title "$(echo "a; b")" --draft', 'gh pr create --body "a\ncat <<EOF\nb" --draft',
                    'gh pr create --body "$(cat <<\'EOF\'\nit\'s; done\nEOF\n)" --draft'):
            with self.subTest(cmd=cmd):
                self.assertPasses(self._run(cmd))
        self.assertDenied(self._run("gh pr create --title x"))

    def assertStoppedByDefault(self, session: str, command: str = "gh pr create"):
        """設定なしの回は 1 回止め、設定でなく既定で決まったことと、Ready を既定にする書き方を示す."""
        res = self._run(command, session=session)
        for phrase in ("[pr-ready]", "pr_draft_default の設定はありません", "ほかの項目を残して", '{ "pr_draft_default": false }',
                       f"{self.home}/.config/yuuki1036-claude-plugins/defaults.json", ".claude/dev-workflow.json"):
            self.assertDenied(res, phrase)
        self.assertNotIn("がありますが", self._reason(res))
        self.assertNotIn("読めません", self._reason(res))
        self.assertPasses(self._run(command, session=session))

    def test_stops_once_without_the_setting(self):
        (self.home / ".config" / "yuuki1036-claude-plugins" / "defaults.json").unlink()
        self.assertStoppedByDefault("none")
        self.assertStoppedByDefault("none", "gh pr ready")
        self.assertPasses(self._run("gh pr create --draft", session="draft"))
        # 最後の 2 つは、設定として読めないが、`pr_draft_default` を書いていないファイル
        for i, text in enumerate(("{}", '{"pr_draft_default": null}', '', '{"lint": {},}', '[]')):
            with self.subTest(text=text):
                self._config(text)
                self.assertStoppedByDefault(f"s{i}")

    def test_tells_that_another_repository_is_not_read(self):
        """設定は作業ディレクトリのものしか読まないので、移動や -R のある回は、対象の設定を確かめるよう伝える."""
        phrase = "そのリポジトリの設定は見ていません"
        self._machine("{}")
        for i, cmd in enumerate(("cd ../other && gh pr create --fill", "gh pr create -R o/r --fill", "gh pr ready 1 --repo o/r")):
            with self.subTest(cmd=cmd):
                res = self._run(cmd, session=f"s{i}")
                self.assertDenied(res, phrase)
                self.assertDenied(res, "いまの作業ディレクトリのリポジトリの")
                self.assertDenied(res, "そこの規約が Draft を指定しておらず")
        for i, cmd in enumerate(("gh pr create --fill", 'gh pr ready "1"')):
            with self.subTest(cmd=cmd):
                res = self._run(cmd, session=f"t{i}")
                self.assertDenied(res, "[pr-ready]")
                self.assertNotIn(phrase, self._reason(res))

    def test_passes_when_ready_is_the_default(self):
        machine = self.home / ".config" / "yuuki1036-claude-plugins" / "defaults.json"
        for cmd in ("gh pr create", "gh pr ready"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self._run(cmd))
        machine.unlink()
        self._config('{"pr_draft_default": false}')
        for cmd in ("gh pr create", "gh pr ready"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self._run(cmd))

    def test_unreadable_setting_is_not_taken_as_unset(self):
        """読めない設定を飛ばすと、マシンの設定が false の所で、Draft を指定した repo の PR が黙って Ready になる."""
        for i, text in enumerate(('{"pr_draft_default": true,}', '{"pr_draft_default": "true"}',
                                  '{"pr_draft_default": 1}', '["pr_draft_default"]')):
            with self.subTest(text=text):
                self._config(text)
                self.assertDenied(self._run("gh pr create", session=f"s{i}"), "読めません")
                self.assertPasses(self._run("gh pr create", session=f"s{i}"))

    @unittest.skipIf(os.geteuid() == 0, "root は権限に関係なく読める")
    def test_unreadable_file_is_not_taken_as_unset(self):
        self._config('{"pr_draft_default": true}')
        path = self.root / ".claude" / "dev-workflow.json"
        path.chmod(0)
        self.addCleanup(path.chmod, 0o644)
        self.assertDenied(self._run("gh pr create"), "読めません")

    # --- マシンの設定（#853） ---
    def test_repository_wins_over_the_machine(self):
        """片方だけ・両方の組み合わせ（どちらも無い回は test_stops_once_without_the_setting）."""
        machine = self._machine('{"pr_draft_default": true}')
        self.assertDenied(self._run("gh pr create", session="s1"), f"{machine} の pr_draft_default")
        self._config('{"pr_draft_default": false}')
        self.assertPasses(self._run("gh pr create", session="s2"))
        self._machine('{"pr_draft_default": false}')
        self._config('{"pr_draft_default": true}')
        res = self._run("gh pr create", session="s3")
        self.assertDenied(res, "/.claude/dev-workflow.json の pr_draft_default")
        self.assertNotIn(str(machine), self._reason(res))
        machine.unlink()
        self.assertDenied(self._run("gh pr create", session="s4"), "/.claude/dev-workflow.json の pr_draft_default")

    def test_main_checkout_wins_over_the_machine(self):
        self._machine('{"pr_draft_default": true}')
        self._config('{"pr_draft_default": false}')
        self.assertPasses(self._run("gh pr create", cwd=self.repo.worktree("wt")))

    def test_unreadable_machine_setting_is_not_taken_as_unset(self):
        for i, text in enumerate(('{"pr_draft_default": true,}', '{"pr_draft_default": "true"}')):
            with self.subTest(text=text):
                machine = self._machine(text)
                res = self._run("gh pr create", session=f"s{i}")
                self.assertDenied(res, "読めません")
                self.assertDenied(res, str(machine))

    def test_machine_file_without_the_key_is_stopped_by_default(self):
        for i, text in enumerate(("", "{}", '{"pr_draft_default": null}', '{"show_guide": true,}')):
            with self.subTest(text=text):
                self._machine(text)
                self.assertStoppedByDefault(f"s{i}")

    def test_encoding_of_the_machine_file(self):
        """BOM 付きの UTF-8 は読む。UTF-16 は項目の有無を判断できないので、読めないとして止める."""
        text = '{"pr_draft_default": true}'
        machine = self._machine(text)
        for encoding, phrase in (("utf-8-sig", "がありますが"), ("utf-16", "読めません"), ("utf-16-le", "読めません")):
            with self.subTest(encoding=encoding):
                machine.write_bytes(text.encode(encoding))
                self.assertDenied(self._run("gh pr create", session=encoding), phrase)

    @unittest.skipIf(os.geteuid() == 0, "root は権限を無視する")
    def test_machine_directory_without_permission_is_not_taken_as_unset(self):
        parent = self._machine('{"pr_draft_default": true}').parent
        self.addCleanup(parent.chmod, 0o755)
        parent.chmod(0)
        self.assertDenied(self._run("gh pr create"), "読めません")

    def test_link_to_the_machine_file(self):
        """リンク先に入れなければ読めないとして止め、リンク先が無ければ設定なしとして扱う."""
        path = self._machine('{"pr_draft_default": true}')
        hidden = self.home / "hidden"
        hidden.mkdir()
        path.replace(hidden / "defaults.json")
        path.symlink_to(hidden / "defaults.json")
        if os.geteuid() != 0:  # root は権限を無視する
            self.addCleanup(hidden.chmod, 0o755)
            hidden.chmod(0)
            self.assertDenied(self._run("gh pr create"), "読めません")
            hidden.chmod(0o755)
        (hidden / "defaults.json").unlink()
        self.assertStoppedByDefault("s2")

    def test_two_json_documents_are_unreadable(self):
        self._machine('{"pr_draft_default": false}{"pr_draft_default": true}')
        self.assertDenied(self._run("gh pr create"), "読めません")

    def test_exported_git_dir_does_not_hide_the_main_checkout(self):
        self._machine('{"pr_draft_default": false}')
        self._config('{"pr_draft_default": true}')
        tree = self.repo.worktree("wt")
        git_dir = subprocess.run(["git", "-C", str(tree), "rev-parse", "--absolute-git-dir"], check=True,
                                 capture_output=True, text=True, env=scrub()).stdout.strip()
        self.assertDenied(self._run("gh pr create", cwd=tree, env_extra={"GIT_DIR": git_dir}), "がありますが")
        # サブディレクトリからでも、作業ツリーの設定を読む
        self._config('{"pr_draft_default": false}', root=tree)
        (tree / "sub").mkdir()
        self.assertPasses(self._run("gh pr create", cwd=tree / "sub", session="s2", env_extra={"GIT_DIR": git_dir}))

    def test_invalid_bytes_without_the_key_are_unset_in_any_locale(self):
        """hook は LC_ALL=C で呼ぶので、pr-creator と同じく素のロケールでも読む."""
        self._machine("{}").write_bytes('{"show_guide": true, // 設定\n}'.encode("shift_jis"))
        script = self.plugin_root / "scripts" / "pr-draft-default.sh"
        for locale in ("C", "en_US.UTF-8", "C.UTF-8"):
            with self.subTest(locale=locale):
                res = subprocess.run(["bash", str(script), str(self.root)], capture_output=True, text=True,
                                     env={**scrub(), "HOME": str(self.home), "LC_ALL": locale})
                self.assertEqual(res.stdout, "unset\n")

    def test_the_machine_setting_and_the_default_yield_to_the_repository_rule(self):
        phrase = "リポジトリの規約（CLAUDE.md など）が Ready を指定しているときも"
        self._machine("{}")
        self.assertDenied(self._run("gh pr create", session="s0"), phrase)
        self._machine('{"pr_draft_default": true}')
        self.assertDenied(self._run("gh pr create", session="s1"), phrase)
        self._config('{"pr_draft_default": true}')
        res = self._run("gh pr create", session="s2")
        self.assertDenied(res, "[pr-ready]")
        self.assertNotIn(phrase, self._reason(res))

    def test_the_users_claude_md_is_named_only_without_the_setting(self):
        """設定は利用者の CLAUDE.md より優先するので、設定のある回の案内には出さない（GitHub issue #897）."""
        phrase = "利用者の ~/.claude/CLAUDE.md が Ready を指定しているときも"
        self._machine("{}")
        self.assertDenied(self._run("gh pr create", session="s0"), phrase)
        res = self._run("gh pr create -R o/r", session="s1")
        self.assertDenied(res, "unset を返して利用者の ~/.claude/CLAUDE.md が Ready を指定しているなら")
        self.assertIn(f"いまの作業ディレクトリのリポジトリへの操作で、リポジトリの規約に指定が無く、{phrase}", self._reason(res))
        for i, put in enumerate((self._machine, self._config)):
            put('{"pr_draft_default": true}')
            res = self._run("gh pr create", session=f"t{i}")
            self.assertDenied(res, "[pr-ready]")
            self.assertNotIn(phrase, self._reason(res))

    def test_the_documented_command_is_read_as_draft(self):
        self._config('{"pr_draft_default": true}')
        self.assertPasses(self._run("gh pr create --draft --title 'it'\\''s $(x) `y` を直す' --body-file '/tmp/b/body.md'"))

    def test_worktree_of_a_submodule_reads_its_checkout_before_the_machine(self):
        base = self.home / "src"
        parent, tree = base / "parent", base / "wt"
        for args in (("init", "-q", str(parent)),
                     ("-C", str(parent), "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(self.root), "sub"),
                     ("-C", str(parent / "sub"), "worktree", "add", "-q", "--detach", str(tree))):
            subprocess.run(["git", *args], check=True, capture_output=True, env=scrub())
        self._machine('{"pr_draft_default": true}')
        self._config('{"pr_draft_default": false}', root=parent / "sub")
        self.assertPasses(self._run("gh pr create", cwd=tree))

    def test_unreadable_repository_setting_does_not_fall_through_to_the_machine(self):
        self._machine('{"pr_draft_default": false}')
        self._config('{"pr_draft_default": "true"}')
        self.assertDenied(self._run("gh pr create"), "読めません")

    def test_each_new_target_is_confirmed(self):
        """通るのは同じセッション・ブランチ・対象の 2 回目だけ."""
        self._config('{"pr_draft_default": true}')
        self.assertDenied(self._run("gh pr create"))
        self.assertDenied(self._run("gh pr create", session="s2"))
        self.assertDenied(self._run("gh pr ready"))
        self.assertDenied(self._run("gh pr ready 13"))
        self.assertDenied(self._run("gh pr ready 1"))
        self.repo.branch("feat/other")
        self.assertDenied(self._run("gh pr create"))
        self.assertPasses(self._run("gh pr create --title 本文を直した"))

    def test_target_is_told_apart_however_it_is_written(self):
        """クオート・変数・オプションで指した対象も、1 件ずつ確かめる."""
        self._config('{"pr_draft_default": true}')
        for cmd in ('gh pr ready "12"', 'gh pr ready "13"', "gh pr ready $N", 'gh pr ready "$(cat n)"', "gh pr ready ${N}",
                    "gh pr create --fill", "gh pr create --title a --head x", "gh pr create --head=y", "gh pr create -H z",
                    "gh -R a/b pr ready 12", "gh -R c/d pr ready 12", "gh pr ready 12 --repo e/f",
                    "GH_REPO=a/b gh pr create", "gh -R a/b pr create", "gh pr create -fR a/b", "gh pr create -fR c/d",
                    "gh pr create -fH p", "gh pr create -fH q", "echo 12 | xargs gh pr ready",
                    "echo 13 | xargs gh pr ready", "git switch other && gh pr create -f", "cd ../wt2 && gh pr create -f",
                    "(cd ../wt2; gh pr ready)", "env -C ../wt2 gh pr ready", "env --chdir=../wt3 gh pr ready",
                    "direnv exec ../wt3 gh pr ready", "sudo -D ../wt2 gh pr ready", "gh pr create --head feat_x -t a"):
            with self.subTest(cmd=cmd):
                self.assertDenied(self._run(cmd))
                self.assertPasses(self._run(cmd))
        for cmd in ("gh pr create --title b --head x --body c", "gh pr create --head feat_x -t b"):
            with self.subTest(cmd=cmd):
                self.assertPasses(self._run(cmd))

    def test_same_target_is_not_confirmed_twice(self):
        """リダイレクトやパイプを足しても、対象は同じ."""
        self._config('{"pr_draft_default": true}')
        self.assertDenied(self._run("gh pr ready 12"))
        for cmd in ("gh pr ready 12 2>&1", "gh pr ready  12 | cat", "(gh pr ready 12 )", 'gh pr ready 12 > "$LOG"'):
            with self.subTest(cmd=cmd):
                self.assertPasses(self._run(cmd))

    def test_worktree_reads_the_main_checkout_setting(self):
        self._config('{"pr_draft_default": true}')
        tree = self.repo.worktree("wt")
        sub = tree / "a"
        sub.mkdir()
        self.assertDenied(self._run("gh pr create", cwd=sub))
        # 印は作業ツリーごと
        self.assertDenied(self._run("gh pr create"))
        # worktree 側の値が優先
        self._config('{"pr_draft_default": false}', root=tree)
        self.assertPasses(self._run("gh pr create", cwd=tree, session="s2"))

    def test_passes_when_the_stop_cannot_be_remembered(self):
        """印を残せない回に止めると、2 回目も止まって先へ進めない."""
        self._config('{"pr_draft_default": true}')
        for session in (None, "", "../x", "a b"):
            with self.subTest(session=session):
                self.assertPasses(self._run("gh pr create", session=session))
        blocker = self.root / ".git" / "claude-pr-ready-confirm"
        blocker.write_text("")
        self.assertPasses(self._run("gh pr create"))
        blocker.unlink()
        self.assertDenied(self._run("gh pr create"))

    def test_passes_outside_git(self):
        with tempfile.TemporaryDirectory() as d:
            self._config('{"pr_draft_default": true}', root=Path(d))
            self.assertPasses(self._run("gh pr create", cwd=Path(d)))

    def test_stop_also_tells_the_route(self):
        """1 回に出せる JSON は 1 つなので、止める理由に経路の知らせを含める."""
        self.entries = [self.human("PR 作って")]
        self._config('{"pr_draft_default": true}')
        res = self._run("gh pr create")
        self.assertDenied(res)
        self.assertDenied(res, "[pr-route]")
        self.assertFired(self._run("gh pr create"), "[pr-route]")

    def test_works_without_optional_tools(self):
        """python3 が無くても Ready は確かめる。jq が無ければ command を正しく読めないので黙る."""
        self._config('{"pr_draft_default": true}')
        self.entries = [self.human("PR 作って")]
        base = ("awk", "mkdir")
        res = self._run("gh pr create", env_extra={"PATH": self.path_with_only(*base)})
        self.assertPasses(res)
        res = self._run("gh pr create", env_extra={"PATH": self.path_with_only(*base, "jq")})
        self.assertDenied(res)
        self.assertNotIn("[pr-route]", self._reason(res))

    def test_malformed_payload_is_silent(self):
        res = self.run_hook(raw='{"tool_input": {"command": "gh pr create"')
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr)


class UiChangeReminderTest(HookTestCase):
    PLUGIN = "dev-workflow"
    SCRIPT = "hooks/scripts/ui-change-reminder.sh"

    def _enable(self, root: Path):
        d = root / ".claude"; d.mkdir(exist_ok=True); (d / ".ui-verify-enabled").touch()

    def payload(self, path: str, tool: str = "Edit") -> dict:
        return {"tool_name": tool, "tool_input": {"file_path": path}}

    def test_fires_for_ui_extensions(self):
        for name in ("a.tsx", "b.vue", "c.svelte", "d.css", "e.scss", "f.astro", "g.mdx"):
            with self.subTest(name=name), TempGitRepo() as root:
                self._enable(root)
                res = self.run_hook(self.payload(str(root / name)), cwd=root)
                self.assertIn("[ui-verify]", res.stdout, name)

    def test_creates_pending_flag_as_unverified(self):
        with TempGitRepo() as root:
            self._enable(root)
            self.run_hook(self.payload(str(root / "a.tsx")), cwd=root)
            self.assertEqual((root / ".claude" / ".ui-verify-pending")
                             .read_text().splitlines()[0], "unverified")

    def test_keeps_the_verified_mark_of_this_branch_and_records_the_change(self):
        """1 セッション中の小修正で verified を毎回消さない（意図的な仕様）。変えたことは 5 行目に 1 回だけ残す."""
        with TempGitRepo() as root:
            TempGitRepo.at(root).branch("work")
            self._enable(root)
            pending = root / ".claude" / ".ui-verify-pending"
            before = f"verified-snap\n2026-08-17T00:00:00Z\nwork\n{'a' * 40}\n"
            pending.write_text(before)
            self.run_hook(self.payload(str(root / "a.tsx")), cwd=root)
            after = pending.read_text()
            self.assertTrue(after.startswith(before))
            self.assertRegex(after[len(before):], r"\A\d{4}-\d\d-\d\dT[\d:]+Z\n\Z")
            self.run_hook(self.payload(str(root / "b.tsx")), cwd=root)
            self.assertEqual(pending.read_text(), after)

    def test_replaces_a_mark_that_is_not_of_this_branch(self):
        """別のブランチの印とブランチの無い古い印は、このブランチの未確認で書き直す（GitHub issue #685）."""
        head = "a" * 40
        for old in (f"verified-snap\nt\nother\n{head}\n", "verified-local\nt\n", f"unverified\nt\nother\n{head}\n"):
            with self.subTest(old=old), TempGitRepo() as root:
                TempGitRepo.at(root).branch("work")
                self._enable(root)
                pending = root / ".claude" / ".ui-verify-pending"
                pending.write_text(old)
                self.run_hook(self.payload(str(root / "a.tsx")), cwd=root)
                lines = pending.read_text().splitlines()
                self.assertEqual((lines[0], lines[2]), ("unverified", "work"))

    def test_silent_for_non_ui_file(self):
        with TempGitRepo() as root:
            self._enable(root)
            for name in ("a.ts", "b.py", "README.md", "c.json"):
                with self.subTest(name=name):
                    self.assertSilent(self.run_hook(self.payload(str(root / name)), cwd=root))

    def test_silent_when_not_enabled(self):
        with TempGitRepo() as root:
            self.assertSilent(self.run_hook(self.payload(str(root / "a.tsx")), cwd=root))

    def test_silent_for_non_edit_tool(self):
        with TempGitRepo() as root:
            self._enable(root)
            self.assertSilent(self.run_hook(self.payload(str(root / "a.tsx"), tool="Bash"), cwd=root))

    def test_silent_without_the_shared_extension_list(self):
        """拡張子の式は scripts/lib/ui-paths.sh にある（ui-impact.sh と共有 / GitHub issue #306）.

        lib を欠いた配布では Dependency に分類して exit 0 で黙り、pending flag を立てない。
        読めるかを先に見るガードが無いと、bash 3.2 は set -e 下の `.` でその場で exit 1 する
        （returncode で拾う）。式の変数を定義前に使う書き方（unbound）と、ERR trap に落ちる書き方
        （Unexpected）も拒む。
        """
        with TempGitRepo() as root, tempfile.TemporaryDirectory() as bare:
            self._enable(root)
            lib = Path(bare) / "hooks" / "lib"
            lib.mkdir(parents=True)
            shutil.copy(self.plugin_root / "hooks" / "lib" / "safe-hook.sh", lib / "safe-hook.sh")
            res = self.run_hook(self.payload(str(root / "a.tsx")), cwd=root,
                                env_extra={"CLAUDE_PLUGIN_ROOT": bare})
            self.assertSilent(res)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertNotIn("Unexpected", res.stderr)
            self.assertNotIn("unbound", res.stderr)
            self.assertIn("Dependency", res.stderr)
            self.assertFalse((root / ".claude" / ".ui-verify-pending").exists())
            # 対照: 同じ編集を本物のプラグインで流すと鳴る
            self.assertIn("[ui-verify]", self.run_hook(self.payload(str(root / "a.tsx")), cwd=root).stdout)


class TddPhaseGateTest(HookTestCase):
    """opt-in なので**既定では絶対に鳴らない**ことが第一の仕様."""

    PLUGIN = "dev-workflow"
    SCRIPT = "hooks/scripts/tdd-phase-gate.sh"

    def _enable(self, root: Path):
        d = root / ".claude"; d.mkdir(exist_ok=True); (d / ".tdd-phase-gate-enabled").touch()

    def payload(self, path: Path, tool: str = "Edit") -> dict:
        return {"tool_name": tool, "tool_input": {"file_path": str(path)}}

    def test_silent_when_not_enabled(self):
        with TempGitRepo() as root:
            src = root / "a.ts"; src.write_text("export const a = 1\n")
            self.assertSilent(self.run_hook(self.payload(src), cwd=root))

    def test_fires_for_source_without_test(self):
        with TempGitRepo() as root:
            self._enable(root)
            src = root / "a.ts"; src.write_text("export const a = 1\n")
            self.assertFired(self.run_hook(self.payload(src), cwd=root), "tdd-phase-gate")

    def test_silent_when_sibling_test_exists(self):
        for test_name in ("a.test.ts", "a.spec.ts"):
            with self.subTest(test_name=test_name), TempGitRepo() as root:
                self._enable(root)
                src = root / "a.ts"; src.write_text("x\n")
                (root / test_name).write_text("test\n")
                self.assertSilent(self.run_hook(self.payload(src), cwd=root))

    def test_silent_when_test_in_tests_dir(self):
        with TempGitRepo() as root:
            self._enable(root)
            src = root / "a.ts"; src.write_text("x\n")
            (root / "__tests__").mkdir()
            (root / "__tests__" / "a.test.ts").write_text("t\n")
            self.assertSilent(self.run_hook(self.payload(src), cwd=root))

    def test_silent_for_test_and_config_files(self):
        with TempGitRepo() as root:
            self._enable(root)
            for name in ("a.test.ts", "a.spec.ts", "test_a.py", "vite.config.ts",
                         "next.config.js", "a.d.ts", "a.stories.tsx"):
                with self.subTest(name=name):
                    f = root / name; f.write_text("x\n")
                    self.assertSilent(self.run_hook(self.payload(f), cwd=root))

    def test_silent_inside_test_directories(self):
        with TempGitRepo() as root:
            self._enable(root)
            for d in ("__tests__", "tests", "test", "__mocks__"):
                with self.subTest(dir=d):
                    (root / d).mkdir(exist_ok=True)
                    f = root / d / "a.ts"; f.write_text("x\n")
                    self.assertSilent(self.run_hook(self.payload(f), cwd=root))

    def test_silent_for_non_source_extension(self):
        with TempGitRepo() as root:
            self._enable(root)
            for name in ("README.md", "a.json", "a.css", "a.yaml"):
                with self.subTest(name=name):
                    f = root / name; f.write_text("x\n")
                    self.assertSilent(self.run_hook(self.payload(f), cwd=root))

    def test_new_file_write_is_allowed(self):
        """テストより先に空の実装ファイルを作るのは Red phase の正常フロー."""
        with TempGitRepo() as root:
            self._enable(root)
            self.assertSilent(self.run_hook(self.payload(root / "new.ts", tool="Write"), cwd=root))

    def test_never_blocks(self):
        with TempGitRepo() as root:
            self._enable(root)
            src = root / "a.ts"; src.write_text("x\n")
            self.assertNotEqual(self.run_hook(self.payload(src), cwd=root).returncode, 2)

    # --- 場所 × 命名の直積（GitHub issue #180）---
    def test_every_documented_layout_silences_the_gate(self):
        """README が宣言する「場所 × 命名」の全組み合わせで黙ること.

        以前は手書きの 9 通りで直積になっておらず、`tests/` 配下は `.test.` と `test_`
        しか探していなかった。**`tests/foo.spec.ts` 構成はテストが実在しても常に警告**
        が出る状態で、恒常的な誤警告は「⚠️ が出たときだけ行動する」契約を壊す。
        """
        layouts = [(d, n) for d in ("", "__tests__", "tests")
                   for n in ("a.test.ts", "a.spec.ts", "test_a.ts", "a_test.ts")]
        layouts += [("__tests__", "a.ts"), ("tests", "a.ts")]   # ミラー配置
        for subdir, test_name in layouts:
            with self.subTest(layout=f"{subdir or '.'}/{test_name}"), TempGitRepo() as root:
                self._enable(root)
                src = root / "a.ts"; src.write_text("x\n")
                target = root / subdir if subdir else root
                target.mkdir(exist_ok=True)
                (target / test_name).write_text("t\n")
                self.assertSilent(self.run_hook(self.payload(src), cwd=root))


class JqAbsentFallbackTest(HookTestCase):
    """`jq` を引けない環境での自己判定（GitHub issue #180）.

    jq 分岐は `|| true` 済みだったが、grep fallback 側に無かった。対象キーを欠く
    payload（**まさに自己判定が受け持つべきケース**）で grep の exit 1 が safe-hook の
    ERR trap を踏み、自己判定ごと死んでいた。`rc` は同じ 0 なので stderr で見分ける。
    """

    PLUGIN = "dev-workflow"

    SCRIPTS = {
        "hooks/scripts/on-commit.sh": {"tool_input": {}},
        "hooks/scripts/push-reminder.sh": {"tool_input": {}},
        "hooks/scripts/ui-verify-gate.sh": {"tool_input": {}},
        "hooks/scripts/commit-route-check.sh": {"tool_input": {}},
        "hooks/scripts/pr-create-check.sh": {"tool_input": {}},
        "hooks/scripts/tdd-phase-gate.sh": {"tool_input": {}},
        "hooks/scripts/ui-change-reminder.sh": {"tool_input": {}},
    }

    def test_a_missing_key_does_not_trip_the_err_trap(self):
        path = self.path_with_only()          # jq を含めない
        for script, payload in self.SCRIPTS.items():
            with self.subTest(script=script), TempGitRepo() as root:
                # tdd-phase-gate / ui-verify-gate は opt-in なので有効化して経路に入れる
                d = root / ".claude"; d.mkdir(exist_ok=True)
                (d / ".tdd-phase-gate-enabled").touch()
                (d / ".ui-verify-enabled").touch()
                self.SCRIPT = script
                res = self.run_hook(payload, cwd=root, env_extra={"PATH": path})
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertNotIn("Unexpected", res.stderr,
                                 f"{script}: ERR trap で落ちている（自己判定に到達しない）")


class PostFormatLintTest(HookTestCase):
    """opt-in の 3 段チェーン（fmt → lint → check）。**check だけが block を出す**."""

    PLUGIN = "dev-workflow"
    SCRIPT = "hooks/scripts/post-format-lint.sh"

    def _config(self, root: Path, cfg: dict):
        d = root / ".claude"; d.mkdir(exist_ok=True)
        (d / "dev-workflow.json").write_text(json.dumps(cfg))

    def payload(self, path: Path, tool: str = "Edit") -> dict:
        return {"tool_name": tool, "tool_input": {"file_path": str(path)}}

    def _lang(self, *, fmt="", lint="", check="", enabled=None) -> dict:
        lang: dict = {"extensions": ["ts"]}
        if fmt:
            lang["fmt"] = fmt
        if lint:
            lang["lint"] = lint
        if check:
            lang["check"] = check
        if enabled is not None:
            lang["enabled"] = enabled
        return {"lint": {"enabled": True, "languages": {"typescript": lang}}}

    def test_dormant_without_config(self):
        """**設定が無ければ完全 dormant**（opt-in の第一要件）."""
        with TempGitRepo() as root:
            src = root / "a.ts"; src.write_text("x\n")
            self.assertSilent(self.run_hook(self.payload(src), cwd=root))

    def test_dormant_when_disabled(self):
        with TempGitRepo() as root:
            self._config(root, {"lint": {"enabled": False,
                                         "languages": {"typescript": {"extensions": ["ts"],
                                                                      "check": "false"}}}})
            src = root / "a.ts"; src.write_text("x\n")
            self.assertSilent(self.run_hook(self.payload(src), cwd=root))

    def test_language_can_be_disabled_individually(self):
        """`enabled: false` の言語だけ止まる（jq の `//` 罠を踏んでいないこと）."""
        with TempGitRepo() as root:
            self._config(root, self._lang(check="false", enabled=False))
            src = root / "a.ts"; src.write_text("x\n")
            self.assertSilent(self.run_hook(self.payload(src), cwd=root))

    def test_blocks_when_check_fails(self):
        with TempGitRepo() as root:
            self._config(root, self._lang(check="sh -c 'echo 違反あり >&2; exit 1' --"))
            src = root / "a.ts"; src.write_text("x\n")
            out = self.run_hook(self.payload(src), cwd=root).stdout
            self.assertIn("block", out)
            self.assertIn("post-format-lint", out)

    def test_silent_when_check_passes(self):
        with TempGitRepo() as root:
            self._config(root, self._lang(check="true"))
            src = root / "a.ts"; src.write_text("x\n")
            self.assertSilent(self.run_hook(self.payload(src), cwd=root))

    def test_fmt_and_lint_failures_do_not_block(self):
        """fmt / lint 段は黙って直す係。**失敗しても block しない**."""
        with TempGitRepo() as root:
            self._config(root, self._lang(fmt="false", lint="false", check="true"))
            src = root / "a.ts"; src.write_text("x\n")
            self.assertSilent(self.run_hook(self.payload(src), cwd=root))

    def test_unknown_extension_is_silent(self):
        with TempGitRepo() as root:
            self._config(root, self._lang(check="false"))
            src = root / "a.py"; src.write_text("x\n")
            self.assertSilent(self.run_hook(self.payload(src), cwd=root))

    def test_non_edit_tool_is_silent(self):
        with TempGitRepo() as root:
            self._config(root, self._lang(check="false"))
            src = root / "a.ts"; src.write_text("x\n")
            self.assertSilent(self.run_hook(self.payload(src, tool="Bash"), cwd=root))

    def test_missing_file_is_silent(self):
        with TempGitRepo() as root:
            self._config(root, self._lang(check="false"))
            self.assertSilent(self.run_hook(self.payload(root / "none.ts"), cwd=root))

    def test_never_exits_two(self):
        """block は JSON で表現する。exit 2 は使わない."""
        with TempGitRepo() as root:
            self._config(root, self._lang(check="false"))
            src = root / "a.ts"; src.write_text("x\n")
            self.assertNotEqual(self.run_hook(self.payload(src), cwd=root).returncode, 2)


if __name__ == "__main__":
    unittest.main()

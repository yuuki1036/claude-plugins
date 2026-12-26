#!/usr/bin/env python3
"""worktree の掃除・検出系 3 本の回帰テスト（GitHub issue #138）.

- `cleanup-agent-worktrees.sh` … **worktree を消す = 不可逆**。誤爆すると作業中の
  worktree が消えるので、「**消さない**条件」を肯定側より厚く書く。
- `detect-dev-worktree.sh` … 判定を誤ると teardown 案内が別 worktree を指す。
  ブランチ名は PR 作者が完全に制御する外部入力なので**シェルで再評価されない**ことも測る。
- `detect-recent-review.sh` … 判定を誤ると二重レビュー（費用）か未検出（重複）。
  **書き手（`publish-review-event.sh`）と読み手が同じキーを見ているか**は 2 本を通さないと
  分からないので、実際に publish した event を読ませる。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from test_code_review_scripts import BASE_PAYLOAD, PLUGIN, PUBLISH, TIMING, ScriptTestBase
from skill_flow import flow_text

CLEANUP = PLUGIN / "scripts" / "cleanup-agent-worktrees.sh"
DETECT_DEV = PLUGIN / "scripts" / "detect-dev-worktree.sh"
DETECT_RECENT = PLUGIN / "scripts" / "detect-recent-review.sh"
TRIAGE = PLUGIN / "scripts" / "triage-signals.sh"


class WorktreeTestBase(ScriptTestBase):
    """本物の worktree を張る（`git worktree list --porcelain` の出力を模造しない）."""

    def git(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], cwd=str(cwd or self.root), capture_output=True,
                              text=True, env=self._env())

    def run_in(self, script: Path, *args: str, cwd: Path | None = None,
               env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(script), *args], cwd=str(cwd or self.root),
                              capture_output=True, text=True, env=env or self._env(), timeout=60)

    def add_worktree(self, rel: str, branch: str | None = None, detach: bool = False) -> Path:
        path = self.root / rel
        args = ["worktree", "add", "-q"]
        if branch:
            args += ["-b", branch]
        if detach:
            args += ["--detach"]
        res = self.git(*args, str(path))
        self.assertEqual(res.returncode, 0, res.stderr)
        return path

    def worktrees(self) -> list[str]:
        out = self.git("worktree", "list", "--porcelain").stdout
        return [l[len("worktree "):] for l in out.splitlines() if l.startswith("worktree ")]

    def branches(self) -> list[str]:
        return self.git("branch", "--format=%(refname:short)").stdout.split()


class CleanupSafetyTest(WorktreeTestBase):
    """**消してはいけないもの**（誤爆の blast radius が最大なので肯定側より先に置く）."""

    def test_refuses_to_run_on_the_main_repository(self):
        """メインリポジトリ上で走らせると、レビュー用 worktree と開発用 worktree を巻き込む."""
        review = self.add_worktree("review-wt", branch="agent-review")
        agent = self.add_worktree("review-wt/agents/a1", branch="agent-a1")
        res = self.run_in(CLEANUP)
        self.assertEqual(res.returncode, 0)
        self.assertIn("skip", res.stderr)
        self.assertTrue(review.is_dir())
        self.assertTrue(agent.is_dir())

    def test_keeps_a_sibling_worktree_that_is_not_underneath(self):
        """並行する別レビュー / 開発用 worktree（配下でないもの）には触れない."""
        review = self.add_worktree("review-wt", branch="agent-review")
        sibling = self.add_worktree("other-wt", branch="agent-other")
        res = self.run_in(CLEANUP, cwd=review)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(sibling.is_dir(), "配下でない worktree を消してはいけない")
        self.assertIn(str(sibling), self.worktrees())

    def test_never_removes_itself(self):
        review = self.add_worktree("review-wt", branch="agent-review")
        res = self.run_in(CLEANUP, cwd=review)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(review.is_dir())

    def test_keeps_an_agent_worktree_with_uncommitted_changes(self):
        """agent が何か書いていたら残す（消すと成果物が消える）."""
        review = self.add_worktree("review-wt", branch="agent-review")
        agent = self.add_worktree("review-wt/agents/a1", branch="agent-a1")
        (agent / "notes.md").write_text("agent の作業結果\n", encoding="utf-8")
        res = self.run_in(CLEANUP, cwd=review)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(agent.is_dir())
        self.assertIn("keep", res.stdout)
        self.assertIn("保持 1 件", res.stdout)

    def test_keeps_an_agent_branch_checked_out_by_a_live_worktree(self):
        """並行レビューの生きた worktree が使っているブランチは削除しない."""
        review = self.add_worktree("review-wt", branch="agent-review")
        self.add_worktree("other-wt", branch="agent-live")
        res = self.run_in(CLEANUP, cwd=review)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("agent-live", self.branches())

    def test_never_deletes_a_non_agent_branch(self):
        review = self.add_worktree("review-wt", branch="agent-review")
        self.git("branch", "feature/keep-me")
        res = self.run_in(CLEANUP, cwd=review)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("feature/keep-me", self.branches())

    def test_dry_run_removes_nothing(self):
        review = self.add_worktree("review-wt", branch="agent-review")
        agent = self.add_worktree("review-wt/agents/a1", branch="agent-a1")
        res = self.run_in(CLEANUP, "--dry-run", cwd=review)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(agent.is_dir(), "--dry-run で消してはいけない")
        self.assertIn("agent-a1", self.branches())
        self.assertIn("would remove", res.stdout)
        self.assertIn("(dry-run)", res.stdout)
        # **dry-run では「消す予定の worktree が使っているブランチ」も報告する**。
        # 実削除時は INUSE を削除後に数えるので自然に落ちるが、dry-run では残るため
        # 別集合（FREED）で拾わないと「消せるブランチ」が 0 件に見える
        self.assertIn("would delete branch  agent-a1", res.stdout)
        self.assertIn("agent-* ブランチ: 1 件 (dry-run)", res.stdout)

    def test_unknown_argument_exits_2(self):
        res = self.run_in(CLEANUP, "--force")
        self.assertEqual(res.returncode, 2)
        self.assertIn("usage", res.stderr)

    def test_outside_a_git_repository_exits_2(self):
        outside = self.root / "tmp" / "not-a-repo"
        outside.mkdir(parents=True)
        env = {**self._env(), "GIT_CEILING_DIRECTORIES": str(outside.parent)}
        res = self.run_in(CLEANUP, cwd=outside, env=env)
        self.assertEqual(res.returncode, 2)
        self.assertIn("FATAL", res.stderr)


class CleanupRemovalTest(WorktreeTestBase):
    """**消すべきもの**（片付かないと worktree とブランチが恒久的に残る）."""

    def setUp(self) -> None:
        super().setUp()
        self.review = self.add_worktree("review-wt", branch="agent-review")

    def test_removes_a_clean_agent_worktree_underneath(self):
        agent = self.add_worktree("review-wt/agents/a1", branch="agent-a1")
        res = self.run_in(CLEANUP, cwd=self.review)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertFalse(agent.is_dir())
        self.assertNotIn(str(agent), self.worktrees())

    def test_removes_a_detached_agent_worktree(self):
        """agent は detach で作業する（issue #98 のブランチ誤読対策）."""
        agent = self.add_worktree("review-wt/agents/a1", detach=True)
        res = self.run_in(CLEANUP, cwd=self.review)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertFalse(agent.is_dir())

    def test_deletes_the_branch_freed_by_the_removed_worktree(self):
        """自分が今 free にしたブランチは削除する（`INUSE` の一覧は削除前の状態）."""
        self.add_worktree("review-wt/agents/a1", branch="agent-a1")
        res = self.run_in(CLEANUP, cwd=self.review)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn("agent-a1", self.branches())

    def test_deletes_an_orphaned_agent_branch(self):
        """どの worktree にも checkout されていない `agent-*` は残骸."""
        self.git("branch", "agent-orphan")
        res = self.run_in(CLEANUP, cwd=self.review)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn("agent-orphan", self.branches())

    def test_reports_counts_even_when_there_is_nothing_to_do(self):
        """silent skip で「片付いたつもり」を作らない（必ず件数を報告する）."""
        res = self.run_in(CLEANUP, cwd=self.review)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("agent worktree: 0 件", res.stdout)
        self.assertIn("保持 0 件", res.stdout)
        self.assertIn("失敗 0 件", res.stdout)

    def test_counts_multiple_removals(self):
        self.add_worktree("review-wt/agents/a1", branch="agent-a1")
        self.add_worktree("review-wt/agents/a2", branch="agent-a2")
        res = self.run_in(CLEANUP, cwd=self.review)
        self.assertIn("agent worktree: 2 件 削除", res.stdout)
        self.assertIn("agent-* ブランチ: 2 件 削除", res.stdout)

    def test_reports_a_failed_branch_deletion(self):
        """**削除できなかったブランチを黙って件数から落とさない.**

        報告が「0 件 削除」だけだと、残骸が積もっても誰も気づかない
        （worktree 側は `失敗 N 件` を報告しているので非対称だった）。
        ref の lock ファイルを先に置いて `git branch -D` を実際に失敗させる。ref 置き場を書込不可に
        する手は root（クラウドのコンテナ）では権限を素通りして削除が通るので使わない。
        """
        self.git("branch", "agent-orphan")
        heads = self.root / ".git" / "refs" / "heads"
        self.assertTrue((heads / "agent-orphan").is_file(), "前提: loose ref として存在する")
        (heads / "agent-orphan.lock").write_text("", encoding="utf-8")
        res = self.run_in(CLEANUP, cwd=self.review)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("agent-orphan", self.branches(), "前提: 削除が失敗している")
        self.assertIn("agent-* ブランチ: 0 件 削除 / 失敗 1 件", res.stdout)
        self.assertIn("FAILED branch agent-orphan", res.stderr)


class DetectDevWorktreeTest(WorktreeTestBase):
    """開発用 worktree の検出（レビュー用の一時 worktree と混同しないこと）."""

    def marker(self, wt: Path, which: str = "backend") -> None:
        (wt / "envs").mkdir(parents=True, exist_ok=True)
        (wt / "envs" / (".%s.env.worktree" % which)).write_text("PORT=1\n", encoding="utf-8")

    def gh_stub(self, branch: str = "", rc: int = 0) -> dict[str, str]:
        bin_dir = self.root / "tmp" / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        stub = bin_dir / "gh"
        stub.write_text("#!/bin/sh\ncat <<'EOF'\n{branch}\nEOF\nexit {rc}\n".format(
            branch=branch, rc=rc), encoding="utf-8")
        stub.chmod(0o755)
        env = self._env()
        env["PATH"] = "%s:%s" % (bin_dir, env["PATH"])
        return env

    def test_reports_a_worktree_with_the_worktree_setup_marker(self):
        wt = self.add_worktree("dev-wt", branch="feat/x")
        self.marker(wt)
        res = self.run_in(DETECT_DEV, "--branch", "feat/x")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), str(wt))

    def test_accepts_the_frontend_marker_too(self):
        wt = self.add_worktree("dev-wt", branch="feat/x")
        self.marker(wt, "frontend")
        res = self.run_in(DETECT_DEV, "--branch", "feat/x")
        self.assertEqual(res.stdout.strip(), str(wt))

    def test_ignores_a_worktree_without_the_marker(self):
        self.add_worktree("dev-wt", branch="feat/x")
        res = self.run_in(DETECT_DEV, "--branch", "feat/x")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), "")

    def test_ignores_the_review_temporary_worktree(self):
        """`.claude/worktrees/` 配下は EnterWorktree の一時 worktree（teardown 案内の対象外）."""
        wt = self.add_worktree(".claude/worktrees/review-1", branch="feat/x")
        self.marker(wt)
        res = self.run_in(DETECT_DEV, "--branch", "feat/x")
        self.assertEqual(res.stdout.strip(), "")

    def test_unknown_branch_prints_nothing(self):
        res = self.run_in(DETECT_DEV, "--branch", "feat/absent")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), "")

    def test_branch_name_is_never_evaluated_by_the_shell(self):
        """**ブランチ名は PR 作者が制御する外部入力**（`$(...)` は有効な ref 名）.

        `feat/$(pwn)` は `git check-ref-format` を通る。評価されたら PATH 上の `pwn` が
        走るので、canary の有無で「評価されたか」を直接測れる。
        """
        canary = self.root / "tmp" / "pwned"
        bin_dir = self.root / "tmp" / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        pwn = bin_dir / "pwn"
        pwn.write_text("#!/bin/sh\ntouch '%s'\n" % canary, encoding="utf-8")
        pwn.chmod(0o755)
        env = self._env()
        env["PATH"] = "%s:%s" % (bin_dir, env["PATH"])

        name = "feat/$(pwn)"
        wt = self.add_worktree("dev-wt", branch=name)
        self.marker(wt)
        res = self.run_in(DETECT_DEV, "--branch", name, env=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertFalse(canary.exists(), "ブランチ名がシェルで評価された")
        self.assertEqual(res.stdout.strip(), str(wt), "評価せずに一致させられること")

    def test_no_argument_exits_2(self):
        res = self.run_in(DETECT_DEV)
        self.assertEqual(res.returncode, 2)
        self.assertIn("usage", res.stderr)

    def test_flag_without_value_exits_2(self):
        for flag in ("--pr", "--branch"):
            with self.subTest(flag=flag):
                res = self.run_in(DETECT_DEV, flag)
                self.assertEqual(res.returncode, 2)
                self.assertIn("値が必要", res.stderr)

    def test_non_numeric_pr_exits_2(self):
        res = self.run_in(DETECT_DEV, "--pr", "12; rm -rf /")
        self.assertEqual(res.returncode, 2)
        self.assertIn("数値のみ", res.stderr)

    def test_pr_resolves_the_branch_through_gh(self):
        wt = self.add_worktree("dev-wt", branch="feat/from-pr")
        self.marker(wt)
        res = self.run_in(DETECT_DEV, "--pr", "42", env=self.gh_stub("feat/from-pr"))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), str(wt))

    def test_pr_without_a_resolvable_head_ref_exits_1(self):
        """取得失敗を「該当なし」に潰さない（無いことの証明にならない）."""
        res = self.run_in(DETECT_DEV, "--pr", "42", env=self.gh_stub("", rc=1))
        self.assertEqual(res.returncode, 1)
        self.assertIn("head ref を取得できない", res.stderr)


class DetectRecentReviewTest(ScriptTestBase):
    """直近レビューの検出。**publish 側と読み側のキー一致**を 2 本通しで測る."""

    def setUp(self) -> None:
        super().setUp()
        (self.root / "src").mkdir(exist_ok=True)
        (self.root / "src" / "a.ts").write_text("const x = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=self.root, capture_output=True, env=self._env())

    def save_diff(self) -> Path:
        """`triage-signals.sh` に実際の diff を保存させる（パス導出も本物を通す）."""
        res = self.run_script(TRIAGE, "--base", "HEAD")
        self.assertEqual(res.returncode, 0, res.stderr)
        for line in res.stdout.splitlines():
            if line.startswith("diff_file="):
                return Path(line.split("=", 1)[1])
        self.fail("diff_file が出力されていない")

    def detect(self, *args: str) -> subprocess.CompletedProcess[str]:
        return self.run_script(DETECT_RECENT, *args)

    def previous_review(self, payload: dict | None = None,
                        plugin: str = "code-review:self-review") -> Path:
        """「直前のレビューが終わっている」状態を作る.

        **publish は成功時に diff / prctx / agentctx を掃除する**ので、検出側が読む diff は
        「次のレビューが保存したもの」になる。この順序（保存 → publish → 保存）が実フロー。
        """
        self.save_diff()
        pub = self.publish(payload, plugin)
        self.assertEqual(pub.returncode, 0, pub.stderr)
        return self.save_diff()

    def log(self) -> Path:
        path = self.root / ".claude" / "events.jsonl"
        self.assertTrue(path.is_file(), "publish が events.jsonl を書いていない")
        return path

    def test_a_delta_review_is_labelled(self):
        """delta に絞った回の digest も diff 全体のもの。少ない件数を diff 全体の結果と読ませない（#313）."""
        diff = self.previous_review()
        log = self.log()
        lines = log.read_text(encoding="utf-8").splitlines()
        ev = json.loads(lines[-1])
        ev["payload"]["review_scope"] = {"schema": 1, "mode": "delta", "delta_lines": 3, "delta_size_tier": "small"}
        log.write_text("\n".join(lines[:-1] + [json.dumps(ev)]) + "\n", encoding="utf-8")
        res = self.detect("--diff", str(diff))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("[完全一致]", res.stdout)
        self.assertIn("範囲=delta", res.stdout)

    def test_a_full_review_has_no_scope_label(self):
        diff = self.previous_review()
        self.assertNotIn("範囲=", self.detect("--diff", str(diff)).stdout)

    def test_silent_without_any_event_log(self):
        self.save_diff()
        res = self.detect()
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stdout.strip(), "", "no-op を報告させない")

    def test_silent_without_a_saved_diff(self):
        """自力導出が空なのは「まだ diff を保存していない」だけ（silent）."""
        res = self.detect()
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stdout.strip(), "")
        self.assertEqual(res.stderr.strip(), "")

    def test_explicit_missing_diff_warns(self):
        """明示指定の不在は caller のバグなので黙らない.

        **UTF-8 ロケールでのみ再現する経路**だった: `$DIFF（` は `（` の先頭バイトまで
        変数名に取り込まれ、`set -u` で WARN を出さず exit 1 していた。
        """
        res = self.detect("--diff", str(self.root / "absent.diff"))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("WARN", res.stderr)
        self.assertIn("absent.diff", res.stderr)
        self.assertNotIn("unbound variable", res.stderr)

    def test_flag_without_value_exits_2(self):
        for flag in ("--diff", "--window-hours", "--pr", "--skill"):
            with self.subTest(flag=flag):
                res = self.detect(flag)
                self.assertEqual(res.returncode, 2)
                self.assertIn("値が必要", res.stderr)

    def test_flag_with_a_value_as_the_last_argument_is_accepted(self):
        """**境界を両側から測る**: 値が最後の引数でも「値が必要」にしない.

        `[ $# -ge 2 ]` を `-gt 2` と取り違えると、`--pr 123` のように**値を渡しているのに**
        FATAL になる（引数を 1 つも足さずに呼ぶのが通常経路なので気づきにくい）。
        """
        for args in (("--pr", "123"), ("--window-hours", "48"), ("--skill", "code-review:review")):
            with self.subTest(args=args):
                res = self.detect(*args)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertNotIn("値が必要", res.stderr)

    def test_non_numeric_window_exits_2(self):
        res = self.detect("--window-hours", "abc")
        self.assertEqual(res.returncode, 2)
        self.assertIn("数値のみ", res.stderr)

    def test_unknown_argument_exits_2(self):
        res = self.detect("--nope")
        self.assertEqual(res.returncode, 2)

    def test_detects_the_event_written_by_publish(self):
        """**書き手と読み手が同じ digest を見ているか**（片方だけの単体テストでは分からない）."""
        self.previous_review()
        res = self.detect()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("## recent-review", res.stdout)
        self.assertIn("完全一致 1 件", res.stdout)
        self.assertIn("code-review:self-review", res.stdout)
        # 明細の強弱ラベル（件数行とは別経路。取り違えると弱いキーの警告文と矛盾する）
        self.assertIn("[完全一致]", res.stdout)
        self.assertNotIn("[ファイル集合のみ]", res.stdout)

    def test_files_only_match_is_labelled_as_the_weak_key(self):
        """skill を跨ぐと diff のバイト列が変わる（`gh pr diff` vs 3 本連結）."""
        diff = self.previous_review()
        # 同じファイル集合・別バイト列（review 側の diff の作り方を模す）
        body = diff.read_text(encoding="utf-8")
        diff.write_text(body.replace("index ", "index~"), encoding="utf-8")
        res = self.detect()
        self.assertIn("## recent-review", res.stdout)
        self.assertIn("ファイル集合のみ一致 1 件", res.stdout)
        self.assertIn("[ファイル集合のみ]", res.stdout)
        self.assertNotIn("[完全一致]", res.stdout)
        self.assertIn("重複の証明ではない", res.stdout)

    def rewrite_diff_keeping_files(self, diff: Path) -> None:
        """同じファイル集合・別バイト列にする（修正の後の回し直しを模す）."""
        body = diff.read_text(encoding="utf-8")
        diff.write_text(body.replace("index ", "index~"), encoding="utf-8")

    def test_same_skill_rerun_with_changed_content_is_silent(self):
        """修正の後の回し直し。同じ skill は diff を同じ作り方で作るので、digest 違い = 中身が変わった."""
        diff = self.previous_review()
        self.rewrite_diff_keeping_files(diff)
        res = self.detect("--skill", "code-review:self-review")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), "", "中身が変わった回し直しで確認を出させない")

    def test_same_skill_rerun_with_the_same_diff_is_still_reported(self):
        """**黙るのはファイル集合だけの一致**。同じ diff の回し直しは今までどおり聞く."""
        self.previous_review()
        out = self.detect("--skill", "code-review:self-review").stdout
        self.assertIn("[完全一致]", out)

    def test_files_only_match_from_another_skill_is_still_reported(self):
        """skill 跨ぎ（self-review の後の PR レビュー）は弱いキーでしか拾えないので残す."""
        diff = self.previous_review()
        self.rewrite_diff_keeping_files(diff)
        out = self.detect("--skill", "code-review:review").stdout
        self.assertIn("[ファイル集合のみ]", out)
        self.assertIn("code-review:self-review", out)

    def test_without_skill_the_files_only_match_is_kept(self):
        """review-guide は `--skill` を渡さず、この行で self-review 後の変更の有無を読む."""
        diff = self.previous_review()
        self.rewrite_diff_keeping_files(diff)
        self.assertIn("[ファイル集合のみ]", self.detect().stdout)

    def test_only_the_same_skill_row_is_dropped(self):
        """同じ skill の行だけ落とし、別 skill の行と件数は残す."""
        diff = self.previous_review()
        log = self.log()
        rows = log.read_text(encoding="utf-8").splitlines()
        ev = json.loads(rows[-1])
        ev["plugin"] = "code-review:review"
        log.write_text("\n".join(rows + [json.dumps(ev, ensure_ascii=False)]) + "\n",
                       encoding="utf-8")
        self.rewrite_diff_keeping_files(diff)
        out = self.detect("--skill", "code-review:self-review").stdout
        self.assertIn("ファイル集合のみ一致 1 件", out)
        self.assertIn("code-review:review", out)
        self.assertNotIn("code-review:self-review", out)

    def test_files_key_reads_past_bytes_that_are_not_utf8(self):
        """UTF-8 でない行の後ろのファイルもキーに入り、キーはロケールで変わらない."""
        def key(name: str, locale: str) -> str:
            diff = self.root / "latin.diff"
            diff.write_bytes(b"diff --git a/a.txt b/a.txt\n+caf\xe9 \x83\x65\n"
                             + f"diff --git a/{name} b/{name}\n+x\n".encode())
            res = subprocess.run(["bash", "-c", '. "$1"; review_diff_keys "$2"', "_",
                                  str(PLUGIN / "scripts/lib/review-paths.sh"), str(diff)],
                                 capture_output=True, text=True, env={**os.environ, "LC_ALL": locale}, timeout=60)
            self.assertEqual(res.returncode, 0, res.stderr)
            return res.stdout.split(" ")[1]

        for locale in ("en_US.UTF-8", "C.UTF-8", "C"):
            with self.subTest(locale=locale):
                self.assertNotEqual(key("b.ts", locale), key("c.ts", locale))
                self.assertEqual(key("b.ts", locale), key("b.ts", "C"))

    def test_a_different_file_set_is_not_reported(self):
        self.previous_review()
        (self.root / "src" / "other.ts").write_text("const y = 2\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=self.root, capture_output=True, env=self._env())
        self.save_diff()
        res = self.detect()
        self.assertEqual(res.stdout.strip(), "")

    def test_events_outside_the_window_are_ignored(self):
        self.previous_review()
        log = self.log()
        rows = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines() if l.strip()]
        old = (datetime.now(timezone.utc) - timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows[-1]["ts"] = old
        log.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                       encoding="utf-8")
        self.assertEqual(self.detect().stdout.strip(), "", "24h の既定窓の外")
        self.assertIn("## recent-review", self.detect("--window-hours", "48").stdout)

    def test_a_broken_line_does_not_hide_the_rest(self):
        self.previous_review()
        log = self.log()
        good = log.read_text(encoding="utf-8")
        log.write_text('{"ts":"broken\n' + good, encoding="utf-8")
        self.assertIn("## recent-review", self.detect().stdout)

    def test_a_non_utf8_byte_does_not_crash_the_scan(self):
        """events.jsonl は全プラグイン共有の追記ログ。1 バイトで恒久クラッシュさせない."""
        self.previous_review()
        log = self.log()
        with open(log, "rb") as fh:
            good = fh.read()
        with open(log, "wb") as fh:
            fh.write(b'{"ts":"\xff\xfe"}\n' + good)
        res = self.detect()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("## recent-review", res.stdout)

    def test_reviews_from_two_plugins_are_both_reported(self):
        """self-review 直後に review を回す経路（`--focus` / `--exclude` では防げない重複）."""
        self.previous_review()
        log = self.log()
        rows = log.read_text(encoding="utf-8").splitlines()
        ev = json.loads(rows[-1])
        ev["plugin"] = "code-review:review"
        log.write_text("\n".join(rows + [json.dumps(ev, ensure_ascii=False)]) + "\n",
                       encoding="utf-8")
        out = self.detect().stdout
        self.assertIn("2 件", out)
        self.assertIn("code-review:review", out)

    def test_payload_counts_are_surfaced(self):
        # 明細に出るのは severity 別の `*_count`（`pre_adjust_counts` は調整前の値で別物）
        payload = dict(BASE_PAYLOAD, blocker_count=1, critical_count=2, major_count=3,
                       minor_count=4)
        payload["findings_class"] = {"lint": 0, "test": 0, "judgement": 10}
        self.previous_review(payload)
        out = self.detect().stdout
        self.assertIn("B1/C2/M3/m4", out)
        self.assertIn("effort=high", out)

    def test_at_most_five_hits_are_listed(self):
        """出力は 5 件まで（件数は全件、明細は打ち切り）."""
        self.previous_review()
        log = self.log()
        base = json.loads(log.read_text(encoding="utf-8").splitlines()[-1])
        rows = []
        for i in range(7):
            ev = dict(base)
            ev["ts"] = (datetime.now(timezone.utc) - timedelta(minutes=i + 1)
                        ).strftime("%Y-%m-%dT%H:%M:%SZ")
            rows.append(json.dumps(ev, ensure_ascii=False))
        log.write_text("\n".join(rows) + "\n", encoding="utf-8")
        out = self.detect().stdout
        self.assertIn("7 件", out)
        rows = [l for l in out.splitlines() if l.startswith("- 20")]
        self.assertEqual(len(rows), 5)
        # **新しい順**（直近を先に見せる。打ち切りが「古い 5 件」になると意味が反転する）
        stamps = [l.split()[1] for l in rows]
        self.assertEqual(stamps, sorted(stamps, reverse=True))



class DuplicateReviewQuestionContractTest(unittest.TestCase):
    """重複検出の質問文（review 2.4）がスクリプトの出すラベルに合い、呼び出し元はこの質問を指さない.

    self-review は組み込みの /code-review を中核にしてから重複検出の質問を持たない（GitHub issue #691）。
    質問文は明細のラベルで書き分ける。ラベルの綴りがずれると、どちらの文を出すかを決められない。
    読み合わせの後に self-review を回す呼び出し元（issue-workflow の軽量フロー・feature-dev の Phase 7）は、
    この質問（header「重複レビュー」）を指して案内しない.
    """

    REPO = PLUGIN.parent
    SECTIONS = {
        PLUGIN / "skills" / "review" / "SKILL.md": ("### 2.4.", "### 2.5."),
    }
    # 節の始まりと終わりの正規表現。軽量フローの Step は挿入で番号が動くので、見出しの名前で探す
    # （test_issue_workflow_lightweight_flow.py の step() と同じ形）
    CALLERS = {
        REPO / "issue-workflow" / "skills" / "start" / "references" / "lightweight-flow.md":
            (r"(?m)^### Step \d+: 読み合わせ", r"(?m)^### Step \d+(?:\.\d+)?:"),
        REPO / "feature-dev" / "skills" / "feature-dev" / "SKILL.md":
            (re.escape("4. **読み合わせで入った修正を self-review に通す**"), re.escape("5. **従来のサマリ**")),
    }

    @staticmethod
    def section(path: Path, start: str, end: str) -> str:
        # 分けた SKILL.md は phase の本文を差し込んで読む（skill_flow.py / #426）
        text = flow_text(path) if path.name == "SKILL.md" else path.read_text(encoding="utf-8")
        i = text.index(start)
        return text[i:text.index(end, i)]

    def test_labels_match_the_script_output(self):
        script = DETECT_RECENT.read_text(encoding="utf-8")
        self.assertIn('label = "完全一致" if strength == "exact" else "ファイル集合のみ"', script)
        for path, (start, end) in self.SECTIONS.items():
            with self.subTest(path=path.parent.name):
                s = self.section(path, start, end)
                for label in ("[完全一致]", "[ファイル集合のみ]"):
                    self.assertIn(f"`{label}`", s)
                self.assertIn("「同一の diff が直近にレビュー済みです", s)
                self.assertIn("中身が同じとは限らない", s)

    def test_header_and_options_are_kept(self):
        for path, (start, end) in self.SECTIONS.items():
            with self.subTest(path=path.parent.name):
                s = self.section(path, start, end)
                for word in ("header:「重複レビュー」", "label「続行する」", "label「中止する」"):
                    self.assertIn(word, s)

    @staticmethod
    def caller_section(path: Path, start: str, end: str) -> str:
        text = flow_text(path) if path.name == "SKILL.md" else path.read_text(encoding="utf-8")
        m = re.search(start, text)
        if m is None:
            raise AssertionError(f"{path.name} に {start} の節が無い")
        n = re.compile(end).search(text, m.end())
        if n is None:
            raise AssertionError(f"{path.name} の {start} の節の終わり（{end}）が無い")
        return text[m.start():n.start()]

    def test_callers_do_not_point_at_a_question_self_review_lacks(self):
        for path, (start, end) in self.CALLERS.items():
            with self.subTest(path=path.parent.name):
                self.assertNotIn("重複レビュー", self.caller_section(path, start, end))

class TimingSessionSlugTest(WorktreeTestBase):
    """一時ファイルの識別子をセッション単位にする（GitHub issue #247）.

    Bash tool は呼び出しのたびに cwd をセッション開始 dir へ戻すので、一部の呼び出しにだけ
    `cd <別 toplevel>` が付くと、toplevel 由来の識別子では start / mark / publish が別ファイルに
    割れる（打点欠測 16 件中 6 件）。publish は割れた側の打点を「打ち忘れ」と誤診していた。
    """

    SID = "aaaaaaaa-1111-2222-3333-444444444444"

    def setUp(self) -> None:
        super().setUp()
        # publish は id から transcript も引くので、開発機の実 transcript に届かない HOME にする
        self.home = self.root / "home"
        self.home.mkdir()
        self.wt = self.add_worktree("wt", branch="feature")

    def env_sid(self, sid: str | None = SID) -> dict[str, str]:
        env = self._env(HOME=str(self.home))
        if sid is not None:
            env["CLAUDE_CODE_SESSION_ID"] = sid
        return env

    def timing(self, *args: str, cwd: Path | None = None, sid: str | None = SID):
        res = self.run_in(TIMING, *args, cwd=cwd, env=self.env_sid(sid))
        self.assertEqual(res.returncode, 0, res.stderr)
        return res

    def split_run(self, sid: str | None = SID) -> None:
        """start だけ main で、以降の打点を worktree で打つ（09-18 / 09-20 の並び）."""
        self.timing("start", sid=sid)
        for args in (("mark", "t1"), ("mark", "wave", "--explorer"), ("mark", "wave"),
                     ("mark", "t2")):
            self.timing(*args, cwd=self.wt, sid=sid)

    def timing_files(self) -> list[Path]:
        root = self.root / "tmp" / ("claude-code-review-%d" % os.getuid())
        return sorted(root.glob("review-start-*"))

    def test_markers_split_across_worktrees_land_in_one_file(self):
        self.split_run()
        self.assertEqual(len(self.timing_files()), 1, "cd 先で打点ファイルが割れている")
        self.assertEqual(self.timing("gaps").stdout.strip(), "")

    def test_publish_does_not_call_a_split_run_a_missed_marker(self):
        """割れた回を「打ち忘れ」と断定しない（09-18 / 09-20 は打点を実際に打っていた）."""
        self.split_run()
        payload = dict(BASE_PAYLOAD, agents={"explorer": 2, "reviewer": 2})
        res = self.run_in(PUBLISH, "--plugin", "code-review:self-review", "--dry-run",
                          "--payload", json.dumps(payload), env=self.env_sid())
        self.assertEqual(res.returncode, 0, res.stderr)
        gaps = json.loads(res.stdout)["measurement_gaps"]
        for marker in ("start", "t1", "wave", "t2", "explorer-wave"):
            self.assertNotIn(marker, gaps)
        self.assertNotIn("explorer wave の打点が見つからない", res.stderr)

    def test_the_diff_written_in_one_worktree_is_found_from_the_other(self):
        """triage（diff を書く）と publish が別 toplevel で走っても突合キーが載る（09-07 / 09-09）."""
        (self.wt / "a.ts").write_text("export const a = 1\n", encoding="utf-8")
        self.git("add", "a.ts", cwd=self.wt)
        res = self.run_in(PLUGIN / "scripts" / "triage-signals.sh", "--base", "HEAD",
                          cwd=self.wt, env=self.env_sid())
        self.assertEqual(res.returncode, 0, res.stderr)
        self.timing("start")
        res = self.run_in(PUBLISH, "--plugin", "code-review:self-review", "--dry-run",
                          "--payload", json.dumps(BASE_PAYLOAD), env=self.env_sid())
        payload = json.loads(res.stdout)
        self.assertTrue(payload.get("diff_digest"), "diff を見つけられず突合キーが欠けている")
        self.assertNotIn("diff-digest", payload["measurement_gaps"])

    def test_two_sessions_in_one_worktree_stay_apart(self):
        """#99 の不変条件: 並行セッションが同じ worktree で互いの t0 を消さない."""
        self.timing("start", sid=self.SID)
        self.timing("start", sid="bbbbbbbb-1111-2222-3333-444444444444")
        self.assertEqual(len(self.timing_files()), 2)

    def test_without_a_session_id_the_worktree_root_decides(self):
        """env が無ければ従来どおり toplevel から作る（割れうるが、他セッションの値は拾わない）."""
        self.split_run(sid=None)
        self.assertEqual(len(self.timing_files()), 2)
        self.assertIn("t1", self.timing("gaps", sid=None).stdout.split())

    def test_a_split_run_without_a_session_id_is_not_called_a_missed_marker(self):
        """env が無い経路ではまだ割れうるので、WARN は「打ち忘れ」と断定しない."""
        self.split_run(sid=None)
        payload = dict(BASE_PAYLOAD, agents={"explorer": 2, "reviewer": 2})
        res = self.run_in(PUBLISH, "--plugin", "code-review:self-review", "--dry-run",
                          "--payload", json.dumps(payload), env=self.env_sid(None))
        self.assertIn("explorer wave の打点が見つからない", res.stderr, "前提: 割れた回")
        self.assertNotIn("打ち忘れている", res.stderr)
        self.assertIn("#247", res.stderr, "割れた可能性を是正先に挙げていない")

    def test_an_id_that_is_not_a_single_path_component_falls_back(self):
        """id はファイル名に入るので、英数字・`_`・`-` 以外を含む値は採らない."""
        self.timing("start", sid="../x")
        files = self.timing_files()
        self.assertEqual(len(files), 1)
        self.assertNotIn("x", files[0].name.replace("review-start-", ""),
                         "不正な id をファイル名に使っている")
        self.assertTrue(self.timing("t0", sid=None).stdout.strip(),
                        "不正な id の回が toplevel の識別子に落ちていない")


if __name__ == "__main__":
    unittest.main()

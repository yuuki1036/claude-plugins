#!/usr/bin/env python3
"""前回の指摘への修正の記録と照合（`code-review/scripts/prior-fixes.sh`）の回帰テスト（GitHub issue #298）.

self-review を「前回以降」に絞ると、前回の指摘を受けて入れた修正が検証済みに入り、どのレビューにも
見られなかった。Step 7 で直した指摘を記録し、次の self-review の Step 1 が今回の diff と照合する。
記録はセッションをまたいで読むので作業ツリーで鍵を作り、publish が消す。

実行:
  python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from skill_flow import flow_text
from test_code_review_scripts import BASE_PAYLOAD, PLUGIN, ScriptTestBase

PRIOR = PLUGIN / "scripts" / "prior-fixes.sh"
TRIAGE = PLUGIN / "scripts" / "triage-signals.sh"


class PriorFixesFixture(ScriptTestBase):
    """土台だけ（テストを持たない）。テストを持つクラスを継承すると、そのテストが子の名前でもう一度走る."""

    def _env(self, **extra: str) -> dict[str, str]:
        return super()._env(**{"CLAUDE_CODE_SESSION_ID": "s1", **extra})

    def write(self, rel: str, body: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, env=self._env())

    def prior(self, cmd: str, stdin: str = "", session: str = "s1", cwd=None,
              args: tuple = ()) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(PRIOR), cmd, *args], cwd=cwd or self.root, input=stdin,
                              capture_output=True, text=True, env=self._env(CLAUDE_CODE_SESSION_ID=session),
                              timeout=60)

    def record_path(self) -> str:
        return subprocess.run(
            ["bash", "-c", '. "$1/scripts/lib/review-paths.sh"; review_paths_init ""; review_path priorfix',
             "_", str(PLUGIN)], cwd=self.root, capture_output=True, text=True, env=self._env()).stdout.strip()

    def record(self, fixes: list, session: str = "s1") -> subprocess.CompletedProcess[str]:
        return self.prior("record", json.dumps(fixes, ensure_ascii=False), session)

    def triage(self, session: str = "s1") -> None:
        self.git("add", "-A")
        r = subprocess.run(["bash", str(TRIAGE), "--base", "HEAD"], cwd=self.root, capture_output=True,
                           text=True, env=self._env(CLAUDE_CODE_SESSION_ID=session), timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)

    def match(self, session: str = "s1") -> str:
        self.triage(session)
        r = self.prior("match", session=session)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def extra_file(self, body) -> str:
        """`--prior-findings` のファイル（作業ツリーの外。diff に入らないように）."""
        p = Path(self._cfg_tmp.name) / "prior-findings.json"
        p.write_text(body if isinstance(body, str) else json.dumps(body, ensure_ascii=False), encoding="utf-8")
        return str(p)

    def match_extra(self, body, session: str = "s1") -> subprocess.CompletedProcess[str]:
        self.triage(session)
        return self.prior("match", session=session, args=("--extra", self.extra_file(body)))

    FIX_A = {"file": "src/a.ts", "line": 3, "focus": "bug-detection", "title": "種類 X のときだけ下げる"}
    FIX_B = {"file": "src/other.ts", "line": 9, "focus": "error-handling", "title": "握りつぶし"}


class PriorFixesTest(PriorFixesFixture):
    def test_a_recorded_fix_in_the_diff_is_listed(self):
        self.assertEqual(self.record([self.FIX_A, self.FIX_B]).stdout.strip(), "recorded=2")
        self.write("src/a.ts", "fixed\n")
        self.assertEqual(self.match().splitlines(),
                         ["## prior-fixes", "recorded=2 in_diff=1",
                          "src/a.ts:3\tbug-detection\t種類 X のときだけ下げる"])

    def test_silent_without_a_record(self):
        """記録が無い回は stdout にも stderr にも何も出さない（毎回の self-review で鳴らない）."""
        self.write("src/a.ts", "x\n")
        self.triage()
        r = self.prior("match")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        r = self.prior("clear")
        self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_silent_when_no_recorded_file_is_in_the_diff(self):
        self.record([self.FIX_B])
        self.write("src/a.ts", "x\n")
        self.assertEqual(self.match(), "")

    def test_a_record_from_another_branch_is_not_listed(self):
        self.record([self.FIX_A])
        self.git("checkout", "-q", "-b", "feat/other")
        self.write("src/a.ts", "x\n")
        self.assertEqual(self.match(), "")

    def test_the_record_outlives_the_session(self):
        """次のセッションの self-review が読む（記録の鍵はセッション id ではなく作業ツリー）."""
        self.record([self.FIX_A], session="s1")
        self.write("src/a.ts", "x\n")
        self.assertIn("src/a.ts:3\tbug-detection", self.match(session="s2"))

    def test_clear_removes_only_what_this_diff_covered(self):
        """消すのは今回の diff に入った分（reviewer に渡した分）だけ。入らなかった分は次の回へ残す."""
        self.record([self.FIX_A, self.FIX_B])
        self.write("src/a.ts", "x\n")
        self.triage()
        self.assertEqual(self.prior("clear").returncode, 0)
        self.write("src/other.ts", "y\n")
        self.assertEqual(self.match().splitlines()[1:],
                         ["recorded=1 in_diff=1", "src/other.ts:9\terror-handling\t握りつぶし"])

    def test_clear_removes_the_record_when_everything_was_covered(self):
        self.record([self.FIX_A])
        self.write("src/a.ts", "x\n")
        self.triage()
        self.prior("clear")
        self.assertFalse(__import__("os").path.exists(self.record_path()))

    def test_clear_without_a_diff_keeps_the_record(self):
        """照合できなかった回（diff が無い）は、どの分も reviewer に渡っていないので消さない."""
        self.record([self.FIX_A])
        self.prior("clear")
        self.write("src/a.ts", "x\n")
        self.assertIn("## prior-fixes", self.match())

    def test_clear_keeps_the_record_of_another_branch(self):
        """別ブランチの記録は、そのブランチへ戻ったときの self-review が読む."""
        self.record([self.FIX_A])
        self.git("checkout", "-q", "-b", "feat/other")
        self.write("src/a.ts", "x\n")
        self.triage()
        self.prior("clear")
        self.git("checkout", "-q", "-")
        self.assertIn("## prior-fixes", self.match())

    def test_recording_on_another_branch_keeps_this_branch(self):
        """記録はブランチ別に持つ。別ブランチで record しても、元のブランチの分は上書きされない."""
        self.record([self.FIX_A])
        self.git("checkout", "-q", "-b", "feat/other")
        self.record([self.FIX_B])
        self.write("src/other.ts", "y\n")
        self.assertIn("src/other.ts:9", self.match())
        self.git("checkout", "-q", "-")
        self.write("src/a.ts", "x\n")
        out = self.match()
        self.assertIn("src/a.ts:3", out)
        self.assertNotIn("src/other.ts", out)

    def test_an_empty_record_drops_only_this_branch(self):
        """修正しなかった回は、このブランチの前回の分を残さない（他のブランチの分は残す）."""
        self.record([self.FIX_A])
        self.git("checkout", "-q", "-b", "feat/other")
        self.record([self.FIX_B])
        self.assertEqual(self.record([]).stdout.strip(), "recorded=0")
        self.write("src/other.ts", "y\n")
        self.assertEqual(self.match(), "")
        self.git("checkout", "-q", "-")
        self.write("src/a.ts", "x\n")
        self.assertIn("src/a.ts:3", self.match())

    def test_an_empty_record_on_the_only_branch_removes_the_file(self):
        self.record([self.FIX_A])
        self.record([])
        self.assertFalse(__import__("os").path.exists(self.record_path()))

    def test_a_schema_1_record_is_read_as_its_branch(self):
        """1 ブランチ分だけを持っていた形（schema 1）の記録も、そのブランチの分として読む."""
        branch = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=self.root, capture_output=True,
                                text=True, env=self._env()).stdout.strip()
        self.record([self.FIX_B])
        with open(self.record_path(), "w", encoding="utf-8") as f:
            json.dump({"schema": 1, "branch": branch, "recorded_at": "x", "fixes": [self.FIX_A]}, f)
        self.write("src/a.ts", "x\n")
        self.assertIn("src/a.ts:3", self.match())

    def test_invalid_input_is_rejected_and_keeps_the_record(self):
        self.record([self.FIX_A])
        for bad in ("not json", json.dumps({"file": "src/a.ts"})):
            with self.subTest(bad=bad):
                r = self.prior("record", bad)
                self.assertEqual(r.returncode, 2)
                self.assertIn("FATAL", r.stderr)
        self.write("src/a.ts", "x\n")
        self.assertIn("src/a.ts:3", self.match())

    def test_entries_are_cleaned_for_one_line_output(self):
        """改行・タブを潰し、bool の行番号・ファイルの無い項目・repo の外の絶対パスを弾く."""
        self.record([{"file": str(self.root / "src" / "a.ts"), "line": True, "focus": "bug detection",
                      "title": "一行目\n二行目\tタブ"},
                     {"line": 1, "focus": "x", "title": "file が無い"},
                     {"file": "/elsewhere/z.ts", "line": 1, "focus": "x", "title": "repo の外"},
                     {"file": "./src/b.ts", "line": 0, "focus": "", "title": 5},
                     "辞書でない項目",
                     {"file": "src/c.ts", "line": 1, "focus": "x", "title": "1 行目は有効"}])
        for f in ("src/a.ts", "src/b.ts", "src/c.ts"):
            self.write(f, "x\n")
        self.assertEqual(self.match().splitlines()[1:],
                         ["recorded=3 in_diff=3",
                          "src/a.ts:?\tbugdetection\t一行目 二行目 タブ",
                          "src/b.ts:?\t?\t",
                          "src/c.ts:1\tx\t1 行目は有効"])

    def test_what_was_left_unfixed_is_listed_in_a_fourth_column(self):
        """一部だけ直した指摘の残りを次の回に出す。`remaining` の無い指摘の行は 3 列のまま（GitHub issue #755）."""
        r = self.record([dict(self.FIX_A, remaining=["存在を照らしていない — 参照先を\n読めない", "件数の\t上限"]),
                         self.FIX_B])
        self.assertEqual(r.stdout.splitlines(), ["recorded=2", "partial=1"])
        self.write("src/a.ts", "x\n")
        self.write("src/other.ts", "y\n")
        self.assertEqual(self.match().splitlines()[2:],
                         ["src/a.ts:3\tbug-detection\t種類 X のときだけ下げる\t"
                          "直し残し: 存在を照らしていない — 参照先を 読めない / 件数の 上限",
                          "src/other.ts:9\terror-handling\t握りつぶし"])

    def test_remaining_accepts_a_string_and_ignores_empty_or_broken_values(self):
        cases = ((" 残り ", "\t直し残し: 残り"), ([], ""), ("", ""), (["", "  "], ""), (None, ""), (5, ""),
                 ({"text": "x"}, ""), ([1, "有効", None], "\t直し残し: 有効"))
        self.write("src/a.ts", "x\n")
        for value, suffix in cases:
            with self.subTest(value=value):
                r = self.record([dict(self.FIX_A, remaining=value)])
                self.assertEqual(r.stdout.splitlines(), ["recorded=1"] + (["partial=1"] if suffix else []))
                self.assertEqual(self.match().splitlines()[2],
                                 "src/a.ts:3\tbug-detection\t種類 X のときだけ下げる" + suffix)

    def test_each_remaining_item_is_cut_at_its_limit_and_later_items_survive(self):
        self.record([dict(self.FIX_A, remaining=["い" * 600, "あ" * 601, "次の問題"])])
        self.write("src/a.ts", "x\n")
        self.assertTrue(self.match().splitlines()[2].endswith(
            "\t直し残し: " + "い" * 600 + " / " + "あ" * 599 + "…" + " / 次の問題"))

    LEFT_ROW = "src/a.ts:3\tbug-detection\t種類 X のときだけ下げる\t直し残し: 残り"

    def test_what_was_left_is_listed_outside_the_diff_and_survives_clear(self):
        """直していないファイルは diff に入らないので、直し残しは diff で絞らない。消すのは次の record."""
        self.record([dict(self.FIX_A, remaining=["残り"]), self.FIX_B])
        self.write("src/c.ts", "y\n")
        listed = ["## prior-fixes", "recorded=2 in_diff=0 left_outside_diff=1", self.LEFT_ROW]
        self.assertEqual(self.match().splitlines(), listed)
        self.prior("clear")
        self.assertEqual(self.match().splitlines(), listed)
        self.write("src/a.ts", "x\n")
        self.match()
        self.prior("clear")
        self.assertEqual(self.match().splitlines()[1:], ["recorded=2 in_diff=1", self.LEFT_ROW])

    def test_recording_a_new_fix_drops_the_fixes_of_the_previous_round(self):
        """直し残しと新しい修正が混ざる回は、新しい回の記録に置き換える."""
        self.record([self.FIX_B])
        new = dict(self.FIX_A, line=30, title="新しい修正")
        self.assertEqual(self.record([dict(self.FIX_A, remaining=["残り"]), new]).stdout.splitlines(),
                         ["recorded=2", "partial=1"])
        self.write("src/other.ts", "y\n")
        self.assertNotIn("src/other.ts", self.match())

    def test_recording_only_what_was_left_keeps_the_unreviewed_fixes(self):
        """直した指摘が 0 件の回に直し残しの理由だけを書き換えても、まだ見直していない修正は残る."""
        self.record([dict(self.FIX_A, remaining=["残り"]), self.FIX_B])
        self.assertEqual(self.record([dict(self.FIX_A, remaining=["別の理由"])]).stdout.splitlines(),
                         ["recorded=2", "partial=1"])
        self.write("src/other.ts", "y\n")
        self.assertEqual(self.match().splitlines()[2:],
                         ["src/a.ts:3\tbug-detection\t種類 X のときだけ下げる\t直し残し: 別の理由",
                          "src/other.ts:9\terror-handling\t握りつぶし"])
        self.record([self.FIX_B])
        self.assertEqual(self.match().splitlines()[1], "recorded=1 in_diff=1")

    def test_cut_or_dropped_text_is_warned_about(self):
        r = self.record([dict(self.FIX_A, title="あ" * 201, remaining=["い" * 601] + ["残り"] * 10)])
        for word in ("`title` を 200 字で切った", "`remaining` を 600 字で切った", "`remaining` の 1 個を捨てた"):
            self.assertIn(word, r.stderr)
        self.write("src/a.ts", "x\n")
        self.assertIn("\t" + "あ" * 199 + "…\t直し残し: ", self.match())
        self.assertEqual(self.record([dict(self.FIX_A, title="あ" * 200, remaining=["い" * 600] * 10)]).stderr, "")

    def test_the_separator_inside_a_remaining_item_is_replaced(self):
        self.record([dict(self.FIX_A, remaining=["作成 / 更新 — 権限が無い", "a/b"])])
        self.write("src/a.ts", "x\n")
        self.assertTrue(self.match().splitlines()[2].endswith("\t直し残し: 作成 ／ 更新 — 権限が無い / a/b"))

    def test_over_the_limit_keeps_what_was_left_and_warns(self):
        r = self.record([dict(self.FIX_B, line=i) for i in range(1, 51)] + [dict(self.FIX_A, remaining=["残り"])])
        self.assertEqual(r.stdout.splitlines(), ["recorded=50", "partial=1"])
        self.assertIn("1 件を捨てた", r.stderr)
        self.write("src/a.ts", "x\n")
        self.assertIn(self.LEFT_ROW, self.match())

    def test_unusable_remaining_values_are_warned_about(self):
        for value, warned in (([{"problem": "x"}], True), ({"text": "x"}, True), (5, True), (["残り", 1], True),
                              (["残り"], False), ("残り", False), ([], False), (None, False)):
            with self.subTest(value=value):
                self.assertEqual("remaining" in self.record([dict(self.FIX_A, remaining=value)]).stderr, warned)

    def test_a_relative_path_is_taken_from_the_repo_root_wherever_it_runs(self):
        """相対パスは repo のルート相対として記録する（サブディレクトリから呼んでも直さない）."""
        (self.root / "sub").mkdir()
        self.prior("record", json.dumps([self.FIX_A]), cwd=self.root / "sub")
        self.write("src/a.ts", "x\n")
        self.assertIn("src/a.ts:3\tbug-detection", self.match())

    def test_a_record_of_another_schema_is_not_read(self):
        """形の違う記録（版が違う・辞書でない）は読まずに WARN を出す."""
        for body in ({"schema": 3, "branches": {}}, {"schema": 2, "branches": {"x": {"fixes": "x"}, "y": {"fixes": []}}},
                     {"schema": 2, "branch": "x", "fixes": [self.FIX_A]}, [self.FIX_A]):
            with self.subTest(body=type(body).__name__):
                self.record([self.FIX_A])
                with open(self.record_path(), "w", encoding="utf-8") as f:
                    json.dump(body, f)
                self.write("src/a.ts", "x\n")
                self.triage()
                r = self.prior("match")
                self.assertEqual((r.returncode, r.stdout), (0, ""))
                self.assertIn("WARN", r.stderr)

    def test_paths_are_taken_from_the_file_header_lines(self):
        """` b/` を含むパス・引用符で囲まれるパス・削除したファイルも照合する（`diff --git` 行から取らない）."""
        self.write("src/a b/c.ts", "keep\n")
        self.write("src/gone.ts", "keep\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        self.record([{"file": "src/a b/c.ts", "line": 1, "focus": "x", "title": "空白と b/"},
                     {"file": "src/q\"uote.ts", "line": 1, "focus": "x", "title": "引用符"},
                     {"file": "src/gone.ts", "line": 1, "focus": "x", "title": "削除"}])
        self.write("src/a b/c.ts", "changed\n")
        self.write("src/q\"uote.ts", "new\n")
        (self.root / "src" / "gone.ts").unlink()
        out = self.match()
        self.assertIn("recorded=3 in_diff=3", out)
        self.assertIn("src/a b/c.ts:1", out)
        self.assertIn('src/q"uote.ts:1', out)
        self.assertIn("src/gone.ts:1", out)

    def test_detached_head_does_nothing(self):
        """detached HEAD ではブランチ名が常に "HEAD" になるので、記録も照合もしない."""
        self.git("checkout", "-q", "--detach")
        r = self.record([self.FIX_A])
        self.assertIn("recorded=0", r.stdout)
        self.assertFalse(__import__("os").path.exists(self.record_path()))
        self.git("checkout", "-q", "-")
        self.record([self.FIX_A])
        self.git("checkout", "-q", "--detach")
        self.write("src/a.ts", "x\n")
        self.assertEqual(self.match(), "")
        self.prior("clear")
        self.assertTrue(__import__("os").path.exists(self.record_path()), "detached HEAD の clear が記録を消した")

    def test_a_branch_without_commits_is_treated_like_detached_head(self):
        """rev-parse に失敗した回に空のブランチ名で記録すると、match が読まない記録が残る."""
        self.git("checkout", "-q", "--orphan", "fresh")
        r = self.record([self.FIX_A])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("recorded=0", r.stdout)
        self.assertFalse(__import__("os").path.exists(self.record_path()))

    def test_an_unwritable_record_warns_and_exits_1(self):
        """記録を書けない回は traceback ではなく WARN と exit 1（終了コードの約束どおり）.

        一時ディレクトリの親を通常ファイルにして作れなくする（chmod は root で効かないので使わない）.
        """
        blocker = self.root / "not-a-dir"
        blocker.write_text("x", encoding="utf-8")
        env = self._env(TMPDIR=str(blocker / "sub"))
        r = subprocess.run(["bash", str(PRIOR), "record"], cwd=self.root, input=json.dumps([self.FIX_A]),
                           capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("WARN", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_wrong_argument_counts_are_usage_errors(self):
        """呼び出し口（prior-fixes.sh）を通らない呼び方でも落ちずに usage を返す."""
        lib = PLUGIN / "scripts" / "lib" / "prior_fixes.py"
        for args in (["match", "p", "b"], ["match", "p", "b", "d", "e"], ["clear", "p", "b"], ["record", "p", "b"],
                     ["check", "p"], []):
            with self.subTest(args=args):
                r = subprocess.run(["python3", str(lib), *args], capture_output=True, text=True, timeout=30)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn("usage", r.stderr)

    def test_a_broken_record_warns_and_continues(self):
        self.record([self.FIX_A])
        path = self.record_path()
        with open(path, "w", encoding="utf-8") as f:
            f.write("{broken")
        self.write("src/a.ts", "x\n")
        self.triage()
        r = self.prior("match")
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertIn("WARN", r.stderr)
        self.prior("clear")
        self.assertFalse(__import__("os").path.exists(path), "壊れた記録が clear で消えていない")

    def test_an_unknown_command_is_an_error(self):
        self.assertEqual(self.prior("bogus").returncode, 2)


class PriorFixesLimitTest(PriorFixesFixture):
    def test_exactly_the_limit_is_recorded_without_a_warning(self):
        """捨てていないのに「0 件を捨てた」と出すと、記録が欠けたと読まれる."""
        r = self.record([dict(self.FIX_B, line=i) for i in range(1, 51)])
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "recorded=50\n", ""))
        r = self.record([dict(self.FIX_B, line=i) for i in range(1, 52)])
        self.assertEqual(r.stdout, "recorded=50\n")
        self.assertIn("1 件を捨てた", r.stderr)


class PriorFindingsExtraTest(PriorFixesFixture):
    """self-review の `--prior-findings` の分（`match --extra`）を記録分と合わせて出す（GitHub issue #313）."""

    def test_extra_is_listed_with_the_record(self):
        self.record([self.FIX_B])
        self.write("src/a.ts", "x\n")
        self.write("src/other.ts", "y\n")
        r = self.match_extra([self.FIX_A])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(),
                         ["## prior-fixes", "recorded=1 extra=1 in_diff=2",
                          "src/other.ts:9\terror-handling\t握りつぶし",
                          "src/a.ts:3\tbug-detection\t種類 X のときだけ下げる"])

    def test_extra_with_remaining_is_listed_too(self):
        self.write("src/a.ts", "x\n")
        r = self.match_extra([dict(self.FIX_A, remaining=["残り"])])
        self.assertEqual(r.stdout.splitlines()[2:],
                         ["src/a.ts:3\tbug-detection\t種類 X のときだけ下げる\t直し残し: 残り"])

    def test_a_left_over_row_does_not_hide_another_finding_on_the_same_line(self):
        """直し残しのある行は、同じ行・同じ観点の別の指摘と互いに捨て合わない."""
        self.record([dict(self.FIX_A, remaining=["残り"])])
        self.write("src/a.ts", "x\n")
        other = {**self.FIX_A, "title": "別の指摘"}
        r = self.match_extra([other, dict(other, remaining=["別の残り"]), dict(self.FIX_A, remaining=["残り"])])
        self.assertEqual(r.stdout.splitlines()[2:],
                         ["src/a.ts:3\tbug-detection\t種類 X のときだけ下げる\t直し残し: 残り",
                          "src/a.ts:3\tbug-detection\t別の指摘",
                          "src/a.ts:3\tbug-detection\t別の指摘\t直し残し: 別の残り"])

    def test_the_same_file_line_focus_is_one_line(self):
        """記録分と同じ file:line:focus は記録分の 1 行だけにする（観点が違えば別の行）."""
        self.record([self.FIX_A])
        self.write("src/a.ts", "x\n")
        r = self.match_extra([{**self.FIX_A, "title": "別の要旨"}, {**self.FIX_A, "focus": "security"},
                              {**self.FIX_A, "focus": "security"}])
        self.assertEqual(r.stdout.splitlines(),
                         ["## prior-fixes", "recorded=1 extra=3 in_diff=2",
                          "src/a.ts:3\tbug-detection\t種類 X のときだけ下げる",
                          "src/a.ts:3\tsecurity\t種類 X のときだけ下げる"])

    def test_extra_outside_the_diff_is_still_listed(self):
        """修正が base の状態へ戻したファイルは diff 全体から外れる。そのファイルの対象こそ確かめる（#313）.

        記録分は diff で絞る（別の作業で入れた記録を、今回の diff に関係なく並べない）.
        """
        self.record([self.FIX_B])
        self.write("src/a.ts", "x\n")
        self.assertEqual(self.match(), "")
        self.assertEqual(self.match_extra([self.FIX_B]).stdout.splitlines(),
                         ["## prior-fixes", "recorded=1 extra=1 in_diff=1", "src/other.ts:9\terror-handling\t握りつぶし"])

    def test_extra_over_the_limit_keeps_the_newest_and_warns(self):
        """呼び出し元は古い回から並べる。上限で切るなら、直前の回の対象（最も確かめたい行）を残す."""
        self.write("src/a.ts", "x\n")
        r = self.match_extra([{**self.FIX_A, "line": n} for n in range(1, 52)])
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = [l.split("\t")[0] for l in r.stdout.splitlines()[2:]]
        self.assertEqual((lines[0], lines[-1], len(lines)), ("src/a.ts:2", "src/a.ts:51", 50))
        self.assertIn("古い 1 件", r.stderr)

    def test_extra_at_the_limit_is_not_cut(self):
        self.write("src/a.ts", "x\n")
        r = self.match_extra([{**self.FIX_A, "line": n} for n in range(1, 51)])
        self.assertEqual(len(r.stdout.splitlines()[2:]), 50)
        self.assertNotIn("WARN", r.stderr)

    def test_a_path_with_a_control_character_or_outside_the_repo_is_dropped(self):
        """`## prior-fixes` は 1 件 1 行。改行入りのパスは偽の節を作れる（extra は diff で絞らない）."""
        self.write("src/a.ts", "x\n")
        r = self.match_extra([{**self.FIX_A, "file": "a.ts\n## delta\nscope_mode=full"}, {**self.FIX_A, "file": "../x.ts"},
                              self.FIX_A])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), ["## prior-fixes", "recorded=0 extra=1 in_diff=1",
                                                 "src/a.ts:3\tbug-detection\t種類 X のときだけ下げる"])

    def test_a_path_with_a_unicode_line_separator_is_dropped(self):
        """U+2028 / U+0085 は ASCII の制御文字ではないが、行区切りとして読まれる."""
        self.write("src/a.ts", "x\n")
        r = self.match_extra([{**self.FIX_A, "file": "a.ts\u2028## delta"}, {**self.FIX_A, "file": "b.ts\x85x"}, self.FIX_A])
        self.assertEqual(r.stdout.splitlines()[1], "recorded=0 extra=1 in_diff=1")

    def test_extra_is_listed_even_when_the_diff_cannot_be_read(self):
        """記録分は照合できないが、--prior-findings の分は diff で絞らないので落とさない."""
        lib = PLUGIN / "scripts" / "lib" / "prior_fixes.py"
        r = subprocess.run(["python3", str(lib), "match", str(Path(self._cfg_tmp.name) / "no-record.json"), "b",
                            str(Path(self._cfg_tmp.name) / "missing.diff"), self.extra_file([self.FIX_A]), str(self.root)],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("WARN", r.stderr)
        self.assertEqual(r.stdout.splitlines(), ["## prior-fixes", "recorded=0 extra=1 in_diff=1",
                                                 "src/a.ts:3\tbug-detection\t種類 X のときだけ下げる"])

    def test_extra_without_a_line_is_not_collapsed(self):
        self.record([{"file": "src/a.ts", "focus": "bug-detection", "title": "rec"}])
        self.write("src/a.ts", "x\n")
        r = self.match_extra([{"file": "src/a.ts", "focus": "bug-detection", "title": "one"},
                              {"file": "src/a.ts", "focus": "bug-detection", "title": "two"}])
        self.assertEqual(r.stdout.splitlines()[1:], ["recorded=1 extra=2 in_diff=3", "src/a.ts:?\tbug-detection\trec",
                                                     "src/a.ts:?\tbug-detection\tone", "src/a.ts:?\tbug-detection\ttwo"])

    def test_records_with_the_same_key_are_not_collapsed(self):
        """重複を畳むのは `--prior-findings` の分だけ。記録分どうしを畳むと、行の無い 2 件が 1 件に潰れる."""
        two = [{"file": "src/a.ts", "focus": "bug-detection", "title": "one"},
               {"file": "src/a.ts", "focus": "bug-detection", "title": "two"}]
        self.record(two)
        self.write("src/a.ts", "x\n")
        self.assertEqual(self.match().splitlines()[1:],
                         ["recorded=2 in_diff=2", "src/a.ts:?\tbug-detection\tone", "src/a.ts:?\tbug-detection\ttwo"])

    def test_extra_is_listed_on_detached_head(self):
        """detached HEAD では記録を使わないが、`--extra` の分は記録に頼らないので出す."""
        self.record([self.FIX_B])
        self.git("checkout", "-q", "--detach")
        self.write("src/a.ts", "x\n")
        self.write("src/other.ts", "y\n")
        self.assertEqual(self.match(), "")
        r = self.match_extra([self.FIX_A])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(),
                         ["## prior-fixes", "recorded=0 extra=1 in_diff=1",
                          "src/a.ts:3\tbug-detection\t種類 X のときだけ下げる"])

    def test_broken_extra_warns_and_lists_only_the_record(self):
        self.record([self.FIX_A])
        self.write("src/a.ts", "x\n")
        r = self.match_extra("{broken")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("WARN", r.stderr)
        self.assertEqual(r.stdout.splitlines()[1:],
                         ["recorded=1 extra=0 in_diff=1", "src/a.ts:3\tbug-detection\t種類 X のときだけ下げる"])

    def test_extra_is_neither_recorded_nor_cleared(self):
        self.write("src/a.ts", "x\n")
        self.assertIn("src/a.ts:3", self.match_extra([self.FIX_A]).stdout)
        self.assertFalse(__import__("os").path.exists(self.record_path()), "--extra の分が記録に書かれた")

    def test_extra_without_a_path_is_a_usage_error(self):
        r = self.prior("match", args=("--extra",))
        self.assertEqual(r.returncode, 2)
        self.assertIn("usage", r.stderr)

    def test_unexpected_match_arguments_are_usage_errors(self):
        """黙って捨てると、前回の対象が reviewer に届かないまま delta だけを見るレビューになる."""
        path = self.extra_file([self.FIX_A])
        for args in (("--extra=" + path,), ("--extra " + path,), ("--extra", path, "x"), ("--extra", ""), ("x",)):
            with self.subTest(args=args):
                r = self.prior("match", args=args)
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertIn("usage", r.stderr)

    def test_check_tells_whether_the_file_is_usable(self):
        """`check` は triage-signals.sh が `--since` を効かせるかを決める（使えなければ exit 2）."""
        lib = PLUGIN / "scripts" / "lib" / "prior_fixes.py"
        cases = [([self.FIX_A], 0), ([], 0), ([self.FIX_A, "辞書でない"], 0), ("not json", 2),
                 ({"file": "src/a.ts"}, 2), ([{"line": 1}], 2), (None, 2)]
        for body, want in cases:
            with self.subTest(body=body):
                path = str(Path(self._cfg_tmp.name) / "missing.json") if body is None else self.extra_file(body)
                r = subprocess.run(["python3", str(lib), "check", path, str(self.root)], capture_output=True,
                                   text=True, timeout=30)
                self.assertEqual(r.returncode, want, r.stderr)
                self.assertNotIn("Traceback", r.stderr)


class PriorFixesPublishTest(PriorFixesFixture):
    """self-review の publish が、この回が照合した分を記録から消す（次の回へ持ち越さない）."""

    def publish(self, plugin: str) -> subprocess.CompletedProcess[str]:
        r = subprocess.run(["bash", str(PLUGIN / "scripts" / "publish-review-event.sh"), "--plugin", plugin,
                            "--payload", json.dumps(BASE_PAYLOAD, ensure_ascii=False)],
                           cwd=self.root, capture_output=True, text=True, env=self._env(), timeout=120)
        self.assertNotIn("Traceback", r.stderr)
        return r

    def test_self_review_publish_clears_what_it_covered(self):
        self.record([self.FIX_A])
        self.write("src/a.ts", "x\n")
        self.triage()
        r = self.publish("code-review:self-review")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.match(), "")

    def test_review_publish_keeps_the_record(self):
        """PR のレビュー（review）は記録を照合しないので、消さない."""
        self.record([self.FIX_A])
        self.write("src/a.ts", "x\n")
        self.triage()
        self.publish("code-review:review")
        self.assertIn("## prior-fixes", self.match())


class FixBaseFixture(PriorFixesFixture):
    """before-fix / after-fix の土台（テストを持たない）."""

    def setUp(self) -> None:
        super().setUp()
        # 土台は TMPDIR を使い捨てリポジトリの中（`tmp/`）に置く。記録のファイルが「直した行」に混ざらないように外す
        self.write(".gitignore", "tmp/\n")
        self.git("add", ".gitignore")
        self.git("commit", "-q", "-m", "ignore")

    @staticmethod
    def kv(out: str) -> dict[str, str]:
        return dict(line.split("=", 1) for line in out.splitlines() if "=" in line and "\t" not in line)

    def fixbase_path(self) -> Path:
        return Path(subprocess.run(
            ["bash", "-c", '. "$1/scripts/lib/review-paths.sh"; review_paths_init ""; review_path fixbase',
             "_", str(PLUGIN)], cwd=self.root, capture_output=True, text=True, env=self._env()).stdout.strip())

    def fixbase(self) -> dict[str, str]:
        try:
            return self.kv(self.fixbase_path().read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}

    def fix_round(self, since: str = "", edit: str = "fixed") -> dict[str, str]:
        """before-fix → 直す（1 ファイル書き換え）→ after-fix を 1 回分回す."""
        r = self.prior("before-fix", args=("--since", since) if since else ())
        self.assertEqual(r.returncode, 0, r.stderr)
        before = self.kv(r.stdout)
        self.write("src/a.ts", edit + "\n")
        r = self.prior("after-fix")
        self.assertEqual(r.returncode, 0, r.stderr)
        after = self.kv(r.stdout)
        after["_before"] = before["fix_base"]
        after["_before_reruns"] = before["reruns"]
        after["_raw"] = r.stdout
        return after

    def stopped_round(self) -> dict[str, str]:
        """上限（1 回）まで回し直した 2 巡目。after-fix は `next=stop` を出す."""
        first = self.fix_round(edit="v1")
        return self.fix_round(since=first["fix_base"], edit="v2")


class FixBaseTest(FixBaseFixture):
    """Step 7 が直した行（レビューを通していない行）と、回し直しの上限（GitHub issue #446）.

    指摘を直すたびに回し直し、回すたびに新しい指摘を直して 11 回続いた。直す前の作業ツリーを記録し、
    `--since` でその修正を確かめる回し直しだけを数え、上限（1 回固定 / #655）で `next=stop` を出す。
    """

    def test_after_fix_lists_the_lines_changed_since_before_fix(self):
        self.write("src/a.ts", "one\n")
        a = self.fix_round(edit="one\ntwo")
        self.assertEqual((a["changed_files"], a["changed_lines"]), ("1", "1"))
        self.assertIn("1\t0\tsrc/a.ts", a["_raw"].splitlines())
        self.assertEqual(a["fix_base"], a["_before"])

    def test_a_first_review_may_be_rerun_once(self):
        a = self.fix_round()
        self.assertEqual((a["reruns"], a["max_reruns"], a["next"]), ("0", "1", "rerun"))

    def test_a_rerun_with_since_counts_and_stops_at_the_limit(self):
        first = self.fix_round(edit="v1")
        second = self.fix_round(since=first["fix_base"], edit="v2")
        self.assertEqual(second["_before_reruns"], "1")
        self.assertEqual((second["reruns"], second["next"]), ("1", "stop"))

    def test_a_rerun_without_the_recorded_tree_starts_over(self):
        """`--since` が前回の記録と違う（別の起点・付けない）回は、回し直しに数えない."""
        first = self.fix_round(edit="v1")
        self.assertEqual(self.fix_round(since="0" * 40, edit="v2")["reruns"], "0")
        self.assertEqual(self.fix_round(edit="v3")["reruns"], "0")
        self.assertNotEqual(first["fix_base"], "")

    def test_the_limit_is_one(self):
        """上限は実行時 effort に依らず 1 回（#655）. after-fix は `--effort` を受けない."""
        self.prior("before-fix")
        self.write("src/a.ts", "x\n")
        self.assertEqual(self.kv(self.prior("after-fix").stdout)["max_reruns"], "1")

    def test_effort_is_an_unknown_argument(self):
        """`--effort` の消し忘れ（呼び出し側の残骸）は黙って通さず exit 2 で落とす."""
        for cmd in ("before-fix", "after-fix", "review-started", "rerun-state"):
            for args in (("--effort", "high"), ("--effort=medium",)):
                with self.subTest(cmd=cmd, args=args):
                    self.assertEqual(self.prior(cmd, args=args).returncode, 2)

    def test_reruns_beyond_the_limit_stay_stopped(self):
        """上限を超えて回し直した回（上限の後も `--since` で回した）も stop のまま."""
        second = self.stopped_round()
        third = self.fix_round(since=second["fix_base"], edit="v3")
        self.assertEqual((third["reruns"], third["next"]), ("2", "stop"))

    def test_nothing_changed_is_none(self):
        self.write("src/a.ts", "same\n")
        a = self.fix_round(edit="same")
        self.assertEqual((a["changed_files"], a["next"]), ("0", "none"))

    def test_after_fix_without_before_fix_is_missing(self):
        r = self.prior("after-fix")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "fix_base=missing"))

    def test_an_untracked_new_file_counts_as_unreviewed(self):
        self.prior("before-fix")
        self.write("src/new.ts", "n\n")
        out = self.prior("after-fix").stdout
        self.assertIn("1\t0\tsrc/new.ts", out.splitlines())
        self.assertEqual(self.kv(out)["untracked_files"], "1")

    def test_a_tracked_change_is_not_counted_as_untracked(self):
        self.write("src/a.ts", "tracked\n")
        self.git("add", "src/a.ts")
        self.git("commit", "-q", "-m", "a")
        self.assertEqual(self.fix_round()["untracked_files"], "0")

    def test_since_with_equals_counts_the_rerun(self):
        """self-review は `--since=<tree>` の形で受けるので、その形のまま渡しても数える."""
        first = self.fix_round(edit="v1")
        r = self.prior("before-fix", args=("--since=" + first["fix_base"],))
        self.assertEqual((r.returncode, self.kv(r.stdout)["reruns"]), (0, "1"))
        self.write("src/a.ts", "v2\n")
        r = self.prior("after-fix")
        self.assertEqual(self.kv(r.stdout)["next"], "stop")

    def test_a_failed_before_fix_does_not_leave_the_previous_record(self):
        """tree を作れなかった回に前回の記録が残ると、前回の起点からの変更を今回直した分として出す."""
        self.fix_round(edit="v1")
        bad = self.root / ".git" / "index"
        bad.write_bytes(b"broken")
        r = self.prior("before-fix")
        self.assertEqual(r.stdout.strip(), "fix_base=unavailable")
        r = self.prior("after-fix")
        self.assertEqual(r.stdout.strip(), "fix_base=missing")

    def test_before_fix_leaves_the_index_alone(self):
        self.write("src/a.ts", "staged\n")
        self.git("add", "src/a.ts")
        self.write("src/b.ts", "untracked\n")
        before = subprocess.run(["git", "status", "--porcelain"], cwd=self.root, capture_output=True,
                                text=True, env=self._env()).stdout
        self.prior("before-fix")
        self.prior("after-fix")
        after = subprocess.run(["git", "status", "--porcelain"], cwd=self.root, capture_output=True,
                               text=True, env=self._env()).stdout
        self.assertEqual(before, after)

    def test_the_record_outlives_the_session(self):
        """次のセッションの self-review が `--since` で回し直しても数える（作業ツリーで鍵を作る）."""
        first = self.fix_round(edit="v1")
        r = self.prior("before-fix", session="s2", args=("--since", first["fix_base"]))
        self.assertEqual(self.kv(r.stdout)["reruns"], "1")

    def test_bad_arguments_are_rejected(self):
        for args in (("--since",), ("--effort",), ("--effort", "high"), ("--bogus",)):
            with self.subTest(args=args):
                self.assertEqual(self.prior("before-fix", args=args).returncode, 2)


class RerunCountWithoutSinceTest(FixBaseFixture):
    """before-fix の `--since` を付け忘れても回数が 0 に戻らない（GitHub issue #895）.

    回数が 0 に戻ると `next=rerun` が出て、見直しが上限を超えて回る。review-started が残した tree で数える。
    """

    def started(self, *args: str) -> None:
        r = self.prior("review-started", args=args)
        self.assertEqual(r.returncode, 0, r.stderr)

    def before(self, *args: str) -> str:
        return self.kv(self.prior("before-fix", args=args).stdout)["reruns"]

    def test_the_tree_of_the_started_review_is_used(self):
        first = self.fix_round(edit="v1")
        self.started("--since", first["fix_base"])
        second = self.fix_round(edit="v2")
        self.assertEqual((second["reruns"], second["next"]), ("1", "stop"))

    def test_a_review_that_is_not_marked_is_counted_too(self):
        """印（reviewed）を付けない回でも、`--since` を渡した before-fix と同じに数える."""
        self.write("src/a.ts", "v0\n")
        first = self.fix_round(edit="v1")
        self.started("--since", first["fix_base"], "--staged")
        self.assertNotIn("reviewed", self.fixbase())
        self.assertEqual(self.before(), "1")

    def test_a_whole_review_starts_over(self):
        """`--since` の無い全体の self-review は 0 に戻す。途中でやめた見直しの tree も使わない."""
        first = self.fix_round(edit="v1")
        self.started("--since", first["fix_base"])
        self.started()
        second = self.fix_round(edit="v2")
        self.assertEqual((second["reruns"], second["next"]), ("0", "rerun"))

    def test_a_whole_review_after_an_unfinished_step7_starts_over(self):
        first = self.fix_round(edit="v1")
        self.assertEqual(self.before("--since", first["fix_base"]), "1")
        self.started()
        self.assertEqual(self.before(), "0")

    def test_a_given_since_wins_over_the_recorded_one(self):
        first = self.fix_round(edit="v1")
        self.started("--since", first["fix_base"])
        self.assertEqual(self.before("--since", "0" * 40), "0")

    def test_a_review_from_another_tree_starts_over(self):
        self.fix_round(edit="v1")
        self.started("--since", "0" * 40)
        self.assertEqual(self.before(), "0")

    def test_a_since_that_is_not_a_tree_id_adds_no_key(self):
        """改行を含む値をそのまま書くと、`reviewed=1` の行が紛れて push が通る."""
        self.fix_round(edit="v1")
        self.started("--since", "zzz\nreviewed=1")
        self.assertEqual(self.fixbase()["since"], "")
        self.assertNotIn("reviewed", self.fixbase())
        self.assertEqual(self.kv(self.prior("push-check").stdout)["push_check"], "block")

    def test_calling_before_fix_again_keeps_the_count(self):
        """after-fix の前の呼び直しは、引数の有無と間の編集によらず回数を変えない."""
        for again in ((), ("--since",)):
            for edited in (False, True):
                with self.subTest(again=again, edited=edited):
                    self.fixbase_path().unlink(missing_ok=True)
                    self.write("src/a.ts", "v0\n")
                    first = self.fix_round(edit="v1")
                    self.started("--since", first["fix_base"])
                    self.assertEqual(self.before(), "1")
                    if edited:
                        self.write("src/a.ts", "half\n")
                    args = ("--since", first["fix_base"]) if again else ()
                    self.assertEqual(self.before(*args), "1")
                    self.write("src/a.ts", "v2\n")
                    self.assertEqual(self.kv(self.prior("after-fix").stdout)["next"], "stop")

    def test_calling_before_fix_again_in_the_first_round_stays_zero(self):
        self.assertEqual((self.before(), self.before()), ("0", "0"))

    def test_calling_before_fix_again_with_the_recorded_tree_keeps_the_count(self):
        """直した分を元に戻すと、1 回目が記録した tree と `--since` が同じになる."""
        self.write("src/a.ts", "v0\n")
        tree = self.kv(self.prior("before-fix").stdout)["fix_base"]
        self.assertEqual(self.before("--since", tree), "0")
        self.write("src/a.ts", "v1\n")
        self.prior("after-fix")
        self.write("src/a.ts", "v0\n")
        self.started("--since", tree)
        self.assertEqual((self.before(), self.before("--since", tree)), ("1", "1"))

    def test_a_tree_that_cannot_be_recorded_is_reported(self):
        """黙って進むと before-fix が 0 に戻す。知らせれば、Step 7 が `--since` を付けて数えられる."""
        tree = self.fix_round(edit="v1")["fix_base"]
        bindir = self.root / "tmp" / "nomktemp"
        bindir.mkdir(parents=True)
        stub = bindir / "mktemp"
        stub.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        stub.chmod(0o755)
        env = self._env(CLAUDE_CODE_SESSION_ID="s1", PATH=f"{bindir}{os.pathsep}{self._env()['PATH']}")
        out = subprocess.run(["bash", str(PRIOR), "review-started", "--since", tree], cwd=self.root,
                             capture_output=True, text=True, env=env, timeout=60).stdout
        self.assertEqual(self.kv(out).get("since_recorded"), "unavailable", out)
        self.assertNotIn("since", self.fixbase())
        self.assertEqual(self.before("--since", tree), "1")

    def test_a_fix_after_the_limit_without_a_review_starts_over(self):
        """上限で止まった回は見直しを始めていないので、続く修正の数え方を変えない."""
        second = self.stopped_round()
        self.started("--since", second["fix_base"])
        self.started("--check", "--since", second["fix_base"])
        self.assertNotIn("since", self.fixbase())
        self.assertEqual(self.before(), "0")

    def test_check_does_not_record_the_tree(self):
        first = self.fix_round(edit="v1")
        self.started("--check", "--since", first["fix_base"])
        self.assertNotIn("since", self.fixbase())

    def test_no_record_stays_without_a_record(self):
        self.started("--since", "0" * 40)
        self.assertEqual(self.fixbase(), {})



class PushCheckTest(FixBaseFixture):
    """直した修正を見直さないまま push したら 1 回止める（GitHub issue #637）.

    Step 7 で直した約 130 行を見直さずに push し、外部のレビューの指摘 2 件がどちらもその行から出た。
    止めるのは `next=rerun` で、見直しが始まっておらず、記録の後に作業ツリーが変わっている回だけ。
    """

    def check(self) -> dict[str, str]:
        r = self.prior("push-check")
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.kv(r.stdout)

    def test_an_unreviewed_fix_is_blocked_once(self):
        a = self.fix_round()
        got = self.check()
        self.assertEqual(got["push_check"], "block")
        self.assertEqual((got["fix_base"], got["changed_files"], got["changed_lines"]),
                         (a["fix_base"], "1", "1"))
        # 同じ作業ツリーの 2 回目は通す
        self.assertEqual(self.check(), {"push_check": "pass", "reason": "already-blocked"})
        # 止めた後にさらに変えたら、もう一度止める
        self.write("src/a.ts", "more\n")
        self.assertEqual(self.check()["push_check"], "block")

    def test_after_fix_records_next(self):
        first = self.fix_round(edit="v1")
        self.assertEqual(self.fixbase()["next"], "rerun")
        self.fix_round(since=first["fix_base"], edit="v2")
        self.assertEqual(self.fixbase()["next"], "stop")
        self.write("src/a.ts", "same\n")
        self.fix_round(edit="same")
        self.assertEqual(self.fixbase()["next"], "none")

    def test_missing_after_fix_writes_nothing(self):
        r = self.prior("after-fix")
        self.assertEqual(r.stdout.strip(), "fix_base=missing")
        self.assertEqual(self.fixbase(), {})

    def test_before_fix_clears_the_push_keys(self):
        a = self.fix_round(edit="v1")
        self.check()
        self.prior("review-started", args=("--since", a["fix_base"]))
        self.assertEqual({k for k in ("next", "reviewed", "blocked") if k in self.fixbase()},
                         {"next", "reviewed", "blocked"})
        self.prior("before-fix", args=("--since", a["fix_base"]))
        self.assertEqual(set(self.fixbase()), {"tree", "reruns", "branch", "head"})
        self.assertEqual(self.fixbase()["reruns"], "1")

    def test_silent_without_a_record(self):
        self.assertEqual(self.check(), {"push_check": "pass", "reason": "no-record"})

    def test_silent_at_the_rerun_limit(self):
        self.stopped_round()
        self.assertEqual(self.check(), {"push_check": "pass", "reason": "next-stop"})

    def test_silent_when_nothing_changed(self):
        self.write("src/a.ts", "same\n")
        self.fix_round(edit="same")
        self.assertEqual(self.check(), {"push_check": "pass", "reason": "next-none"})

    def test_silent_without_after_fix(self):
        """after-fix を回していない記録（前の版の記録を含む）は、判定の材料が無いので通す."""
        self.prior("before-fix")
        self.write("src/a.ts", "x\n")
        self.assertEqual(self.check(), {"push_check": "pass", "reason": "next-missing"})

    def test_review_started_with_the_recorded_tree_counts_as_reviewed(self):
        for args in (lambda t: ("--since", t), lambda t: ("--since=" + t,), lambda t: ()):
            with self.subTest(args=args(":")):
                self.fixbase_path().unlink(missing_ok=True)
                a = self.fix_round(edit="v-%d" % id(args))
                r = self.prior("review-started", args=args(a["fix_base"]))
                self.assertEqual(r.stdout.strip(), "review_started=marked")
                self.assertEqual(self.check(), {"push_check": "pass", "reason": "reviewed"})

    def test_review_started_that_does_not_cover_the_fix_still_blocks(self):
        """別の起点の `--since` と `--staged` は直した行を見ないので、見直しに数えない（対）."""
        for args, want in ((("--since", "0" * 40), "other-since"), (("--staged",), "staged")):
            with self.subTest(want=want):
                self.fix_round(edit=want)
                r = self.prior("review-started", args=args)
                self.assertEqual(r.stdout.strip(), "review_started=" + want)
                self.assertEqual(self.check()["push_check"], "block")

    def test_review_started_without_a_record(self):
        self.assertEqual(self.prior("review-started").stdout.strip(), "review_started=no-record")

    def test_silent_when_the_fix_was_reverted(self):
        self.write("src/a.ts", "orig\n")
        self.fix_round(edit="changed")
        self.write("src/a.ts", "orig\n")
        self.assertEqual(self.check(), {"push_check": "pass", "reason": "unchanged"})

    def test_silent_when_the_recorded_tree_is_gone(self):
        self.fix_round()
        path = self.fixbase_path()
        path.write_text(path.read_text(encoding="utf-8").replace(self.fixbase()["tree"], "0" * 40), encoding="utf-8")
        self.assertEqual(self.check(), {"push_check": "pass", "reason": "unavailable"})

    def test_push_check_rejects_arguments(self):
        self.assertEqual(self.prior("push-check", args=("--since", "x")).returncode, 2)


class RerunLimitAtStartTest(FixBaseFixture):
    """上限に達した後の回を、レビュー役を起動する前に止める（GitHub issue #860）.

    会話の圧縮の後に、`next=stop` の回からもう一度 self-review が始まり、レビュー役 6 体が起動した。
    """

    NOTICE = {"prev_next": "stop", "reruns": "1", "max_reruns": "1"}
    LIMIT = {"review_started": "limit", **NOTICE, "rereviewed": "0", "changed_files": "1", "changed_lines": "2"}
    SKILL = PLUGIN / "skills" / "self-review" / "SKILL.md"

    def started(self, *args: str) -> dict[str, str]:
        r = self.prior("review-started", args=args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.kv(r.stdout)

    def test_the_recorded_tree_at_the_limit_stops_without_a_mark(self):
        tree = self.stopped_round()["fix_base"]
        before = self.fixbase()
        for args in (("--since", tree), ("--since=" + tree,), ("--check", "--since", tree)):
            with self.subTest(args=args):
                self.assertEqual(self.started(*args), self.LIMIT)
                self.assertEqual(self.fixbase(), before)

    def test_the_limit_is_still_seen_after_publish_reported_it(self):
        tree = self.stopped_round()["fix_base"]
        self.prior("rerun-state", args=("--mark",))
        self.assertEqual(self.started("--since", tree)["review_started"], "limit")

    def test_the_limit_lists_the_same_lines_as_after_fix(self):
        self.write("note.txt", "1\n2\n3\n")
        after = self.stopped_round()
        rows = [x for x in after["_raw"].splitlines() if "\t" in x]
        r = self.prior("review-started", args=("--check", "--since", after["fix_base"]))
        self.assertEqual([x for x in r.stdout.splitlines() if "\t" in x], rows)
        self.assertEqual(self.kv(r.stdout)["changed_files"], after["changed_files"])
        self.assertNotIn("note.txt", r.stdout)

    def test_the_limit_tells_whether_a_review_started_after_it(self):
        tree = self.stopped_round()["fix_base"]
        self.assertEqual(self.started()["review_started"], "marked")
        self.assertEqual(self.started("--since", tree), {**self.LIMIT, "rereviewed": "1"})

    def test_a_staged_round_with_the_recorded_tree_is_only_noticed(self):
        tree = self.stopped_round()["fix_base"]
        self.assertEqual(self.started("--since", tree, "--staged"), {"review_started": "staged", **self.NOTICE})
        self.assertNotIn("reviewed", self.fixbase())

    def test_the_limit_shows_a_non_ascii_path_as_is(self):
        self.stopped_round()
        tree = self.fixbase()["tree"]
        self.write("設計.md", "1\n")
        r = self.prior("review-started", args=("--check", "--since", tree))
        self.assertIn("1\t0\t設計.md", r.stdout.splitlines())

    def test_a_tree_git_no_longer_has_is_only_noticed(self):
        tree = self.stopped_round()["fix_base"]
        path = self.fixbase_path()
        gone = "1" * 40
        path.write_text(path.read_text(encoding="utf-8").replace(f"tree={tree}", f"tree={gone}"), encoding="utf-8")
        self.assertEqual(self.started("--check", "--since", gone), {"review_started": "check", **self.NOTICE})

    def test_check_does_not_mark(self):
        tree = self.fix_round()["fix_base"]
        before = self.fixbase()
        for args in ((), ("--since", tree), ("--since", tree, "--over-limit")):
            with self.subTest(args=args):
                self.assertEqual(self.started("--check", *args), {"review_started": "check"})
                self.assertEqual(self.fixbase(), before)

    def test_over_limit_proceeds_and_marks(self):
        tree = self.stopped_round()["fix_base"]
        self.assertEqual(self.started("--since", tree, "--over-limit"), {"review_started": "marked", **self.NOTICE})
        self.assertEqual(self.fixbase()["reviewed"], "1")

    def test_without_since_it_proceeds_with_a_notice(self):
        self.stopped_round()
        self.assertEqual(self.started("--staged"), {"review_started": "staged", **self.NOTICE})
        self.assertEqual(self.started(), {"review_started": "marked", **self.NOTICE})

    def test_the_notice_ends_with_the_next_review_and_on_another_branch(self):
        self.stopped_round()
        self.git("checkout", "-q", "-b", "another")
        self.assertEqual(self.started("--check"), {"review_started": "check"})
        self.git("checkout", "-q", "-")
        self.assertEqual(self.started("--check"), {"review_started": "check", **self.NOTICE})
        self.started()
        self.assertEqual(self.started("--check"), {"review_started": "check"})

    def test_another_tree_is_neither_stopped_nor_noticed(self):
        self.stopped_round()
        self.assertEqual(self.started("--since", "0" * 40), {"review_started": "other-since"})

    def test_below_the_limit_is_not_stopped(self):
        tree = self.fix_round()["fix_base"]
        self.assertEqual(self.started("--since", tree), {"review_started": "marked"})

    def test_no_record_or_an_unreadable_one_is_not_stopped(self):
        self.assertEqual(self.started("--since", "0" * 40), {"review_started": "no-record"})
        tree = self.stopped_round()["fix_base"]
        path = self.fixbase_path()
        path.write_text(path.read_text(encoding="utf-8").replace("next=stop", "next=broken"), encoding="utf-8")
        self.assertEqual(self.started("--since", tree), {"review_started": "marked"})
        path.write_text("next=stop\n", encoding="utf-8")
        self.assertEqual(self.started("--since", tree), {"review_started": "no-record"})
        self.assertEqual(self.started(), {"review_started": "no-record"})

    def step1(self, since: str = "", over: str = "", staged: str = "", cut: str = "") -> str:
        """step-1.md の bash を、引数の欄だけ埋めて走らせる。cut を含む行の前で打ち切れる（中断の再現）."""
        m = re.search(r"^### 1\. .*?^```bash\n(.*?)^```$", flow_text(self.SKILL), re.S | re.M)
        script = m.group(1)
        for name, value in (("BASE_ARG", "HEAD"), ("SINCE_ARG", since), ("PRIOR_ARG", ""), ("OVER_ARG", over),
                            ("STAGED_ARG", staged)):
            script, n = re.subn(rf"^{name}=.*$", f"{name}='{value}'", script, flags=re.M)
            self.assertEqual(n, 1, name)
        if cut:
            self.assertEqual(script.count(cut), 1, cut)
            script = script.replace(cut, "exit 1; " + cut)
        return subprocess.run(["bash", "-c", script], cwd=self.root, capture_output=True, text=True,
                              env=self._env(CLAUDE_PLUGIN_ROOT=str(PLUGIN)), timeout=120).stdout

    def timing_started(self) -> bool:
        r = subprocess.run(["bash", str(PLUGIN / "scripts" / "review-timing.sh"), "t0"], cwd=self.root,
                           capture_output=True, text=True, env=self._env(), timeout=60)
        return bool(r.stdout.strip())

    def test_step_1_stops_before_the_measurement_and_the_diff(self):
        out = self.step1(since=self.stopped_round()["fix_base"])
        self.assertIn("RERUN_LIMIT:", out)
        self.assertIn("base_branch=", out)
        self.assertNotIn("## meta", out)
        self.assertFalse(self.timing_started())

    def test_step_1_marks_only_after_the_diff_is_collected(self):
        tree = self.fix_round()["fix_base"]
        self.git("add", "-A")
        self.step1(since=tree, cut='bash "${CLAUDE_PLUGIN_ROOT}/scripts/triage-signals.sh"')
        self.assertNotIn("reviewed", self.fixbase())
        self.step1(since=tree, staged="--staged")
        self.assertNotIn("reviewed", self.fixbase())
        self.step1(since=tree)
        self.assertEqual(self.fixbase()["reviewed"], "1")

    def test_step_1_passes_staged_to_the_collection(self):
        self.write("src/staged.ts", "s\n")
        self.git("add", "src/staged.ts")
        self.write("src/staged.ts", "s\nunstaged\n")
        self.assertRegex(self.step1(), r"(?m)^core .*\+2 .*src/staged\.ts$")
        self.assertRegex(self.step1(staged="--staged"), r"(?m)^core .*\+1 .*src/staged\.ts$")

    def test_step_1_goes_on_when_it_is_not_stopped(self):
        tree = self.stopped_round()["fix_base"]
        self.git("add", "-A")
        # `--since` の無い回が先（見直しの印が付いた後では知らせが出ない）
        for kwargs in ({}, {"since": tree, "over": "--over-limit"}):
            with self.subTest(kwargs=kwargs):
                out = self.step1(**kwargs)
                self.assertNotIn("RERUN_LIMIT:", out)
                self.assertIn("prev_next=stop", out)
                self.assertIn("## meta", out)
        self.assertTrue(self.timing_started())


class MergedMainFixture(FixBaseFixture):
    """main と origin/main を持ち、feat に 1 コミットある repo."""

    BODY = "".join(f"l{i}\n" for i in range(1, 21))

    def setUp(self) -> None:
        super().setUp()
        self.git("branch", "-M", "main")
        self.write("src/a.ts", self.BODY)
        self.commit("base")
        self.publish_main()
        self.git("switch", "-q", "-c", "feat")
        self.write("src/own.ts", "own\n")
        self.commit("own")

    def out(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, text=True,
                              env=self._env()).stdout.strip()

    def commit(self, msg: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", msg)

    def publish_main(self, ref: str = "refs/remotes/origin/main") -> None:
        self.git("update-ref", ref, "main")

    def main_adds(self, rel: str, body: str, publish: bool = True) -> None:
        """main に 1 コミット足して、元のブランチへ戻る（作業ツリーはコミット済みであること）."""
        back = self.out("symbolic-ref", "--short", "HEAD")
        self.git("switch", "-q", "main")
        self.write(rel, body)
        self.commit("main: " + rel)
        if publish:
            self.publish_main()
        self.git("switch", "-q", back)

    def merge_main(self) -> None:
        self.git("merge", "-q", "--no-edit", "main")

    def fix(self, commit: bool = True) -> None:
        """a.ts を 1 行直す Step 7（追加 1・削除 1）. 前の見直しの続きに数えないよう、記録は消してから始める."""
        self.fixbase_path().unlink(missing_ok=True)
        self.prior("before-fix")
        self.write("src/a.ts", self.BODY.replace("l2\n", "FIX\n"))
        self.assertEqual(self.kv(self.prior("after-fix").stdout)["next"], "rerun")
        if commit:
            self.commit("fix")

    def check(self, **env: str) -> dict[str, str]:
        r = subprocess.run(["bash", str(PRIOR), "push-check"], cwd=self.root, capture_output=True, text=True,
                           env=self._env(**env), timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr, "")
        return self.kv(r.stdout)

    def assertBlocked(self, files: int, lines: int, **env: str) -> None:
        got = self.check(**env)
        self.assertEqual((got["push_check"], got.get("changed_files"), got.get("changed_lines")),
                         ("block", str(files), str(lines)), got)

    def assertPassed(self, reason: str) -> None:
        self.assertEqual(self.check(), {"push_check": "pass", "reason": reason})


class PushCheckMergedMainTest(MergedMainFixture):
    """取り込んだ main の変更と別のブランチの記録を、見直していない修正に数えない（GitHub issue #804）.

    直す前の作業ツリーと今の作業ツリーを丸ごと比べていたので、main を取り込むたびに main の分まで数え、
    1 回止めた修正でもまた止まっていた。
    """

    # ---- main の分を除いて数える ----

    def test_merged_main_is_not_counted(self):
        self.fix()
        self.main_adds("src/m.ts", "m\n" * 50)
        self.merge_main()
        self.assertBlocked(1, 2)

    def test_main_changes_in_the_fixed_file_are_not_counted(self):
        self.fix()
        self.main_adds("src/a.ts", self.BODY.replace("l19\n", "MAIN\n"))
        self.merge_main()
        self.assertBlocked(1, 2)

    def test_main_merged_twice_before_the_push_is_not_counted(self):
        self.fix()
        for i in range(2):
            self.main_adds(f"src/m{i}.ts", "m\n" * 5)
            self.merge_main()
        self.assertBlocked(1, 2)

    def test_main_taken_in_before_committing_the_fix_is_not_counted(self):
        self.fix(commit=False)
        self.git("stash")
        self.main_adds("src/m.ts", "m\n" * 5)
        self.merge_main()
        self.git("stash", "pop")
        self.commit("fix")
        self.assertBlocked(1, 2)

    def test_rebasing_onto_main_is_not_counted(self):
        self.fix()
        self.main_adds("src/m.ts", "m\n" * 5)
        self.git("rebase", "-q", "main")
        self.assertBlocked(1, 2)

    def test_the_default_branch_is_read_from_origin_head(self):
        self.publish_main("refs/remotes/origin/trunk")
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
        self.fix()
        self.main_adds("src/m.ts", "m\n" * 5, publish=False)
        self.publish_main("refs/remotes/origin/trunk")
        self.merge_main()
        self.assertBlocked(1, 2)

    def test_lines_written_to_resolve_a_conflict_are_counted(self):
        """修正と関係のない衝突でも、解消で書いた行は誰も見ていない."""
        self.write("src/own2.ts", "feat\n")
        self.commit("own2")
        self.fix()
        self.main_adds("src/own2.ts", "main\n")
        r = subprocess.run(["git", "merge", "-q", "main"], cwd=self.root, capture_output=True, env=self._env())
        self.assertNotEqual(r.returncode, 0)
        self.write("src/own2.ts", "resolved\n")
        self.commit("merge")
        got = self.check()
        self.assertEqual((got["push_check"], got["changed_files"]), ("block", "2"))

    def test_main_changes_outside_the_conflict_are_not_counted(self):
        own = self.BODY.replace("l2\n", "OWN\n")
        self.write("src/a.ts", own)
        self.commit("own line")
        self.prior("before-fix")
        self.write("src/a.ts", own.replace("OWN\n", "FIX\n"))
        self.prior("after-fix")
        self.commit("fix")
        main = self.BODY.replace("l18\n", "MAIN18\n")
        self.main_adds("src/a.ts", main.replace("l2\n", "MAIN\n"))
        # 開発機の設定が diff3 だと、目印の行が増える
        subprocess.run(["git", "config", "merge.conflictStyle", "merge"], cwd=self.root, check=True, env=self._env())
        r = subprocess.run(["git", "merge", "-q", "--no-edit", "main"], cwd=self.root, capture_output=True, env=self._env())
        self.assertEqual(r.returncode, 1)
        self.write("src/a.ts", main.replace("l2\n", "FIX\n"))
        self.commit("merge")
        # 衝突した所の両側 2 行と目印 3 行が消え、直した 1 行が入る。main だけが変えた l18 は入らない
        self.assertBlocked(1, 6)

    def test_a_line_slipped_into_the_merge_commit_is_counted(self):
        self.fix()
        self.main_adds("src/m.ts", "m\n" * 5)
        self.git("merge", "-q", "--no-commit", "--no-ff", "main")
        self.write("src/m.ts", "m\n" * 5 + "mine\n")
        self.commit("merge")
        self.assertBlocked(2, 3)

    # ---- 上限の記録を残した別のブランチ（GitHub issue #860） ----

    def test_the_limit_of_another_branch_stops_only_when_the_fix_is_carried(self):
        self.fix()
        first = self.fixbase()["tree"]
        self.prior("before-fix", args=("--since", first))
        self.write("src/a.ts", self.BODY.replace("l2\n", "FIX2\n"))
        self.assertEqual(self.kv(self.prior("after-fix").stdout)["next"], "stop")
        self.commit("fix2")
        tree = self.fixbase()["tree"]
        self.git("switch", "-q", "-c", "carried")
        self.assertEqual(self.kv(self.prior("review-started", args=("--check", "--since", tree)).stdout)
                         ["review_started"], "limit")
        self.git("switch", "-q", "-c", "other", "main")
        self.write("src/b.ts", "b\n")
        self.commit("b")
        self.assertEqual(self.kv(self.prior("review-started", args=("--check", "--since", tree)).stdout),
                         {"review_started": "check"})

    # ---- 1 回止めた修正 ----

    def test_a_blocked_fix_is_not_blocked_again_after_merging_main(self):
        self.fix()
        self.assertBlocked(1, 2)
        for i in range(2):
            self.main_adds(f"src/m{i}.ts", "m\n" * 5)
            self.merge_main()
            self.assertPassed("already-blocked")

    def test_a_fix_blocked_after_a_merge_is_not_blocked_after_the_next_merge(self):
        self.fix()
        self.main_adds("src/m0.ts", "m\n")
        self.merge_main()
        self.assertBlocked(1, 2)
        self.main_adds("src/m1.ts", "m\n")
        self.merge_main()
        self.assertPassed("already-blocked")

    def test_a_new_fix_after_merging_main_is_blocked(self):
        self.fix()
        self.assertBlocked(1, 2)
        self.main_adds("src/m.ts", "m\n" * 5)
        self.merge_main()
        self.write("src/own.ts", "own\nmore\n")
        self.assertBlocked(2, 3)

    def test_a_conflict_resolved_by_keeping_our_side_is_blocked_again(self):
        """変更と削除の衝突は tree に目印が入らず、自分の側を残すと取り込んだだけの tree と同じになる."""
        self.write("src/old.ts", "old\n")
        self.commit("old")
        self.merge_to_main()
        self.git("switch", "-q", "feat")
        self.write("src/old.ts", "ours\n")
        self.commit("ours")
        self.fix()
        self.assertBlocked(1, 2)
        self.git("switch", "-q", "main")
        self.git("rm", "-q", "src/old.ts")
        self.write("src/m.ts", "m\n")
        self.commit("rm")
        self.publish_main()
        self.git("switch", "-q", "feat")
        r = subprocess.run(["git", "merge", "-q", "main"], cwd=self.root, capture_output=True, env=self._env())
        self.assertNotEqual(r.returncode, 0)
        self.commit("merge")
        self.assertBlocked(1, 2)

    # ---- main の分を見分けられない回は、main の分も数えて止める ----

    def test_without_the_recorded_head_everything_is_counted(self):
        """前の版の記録には branch も head も無い."""
        self.fix()
        path = self.fixbase_path()
        path.write_text("".join(line for line in path.read_text(encoding="utf-8").splitlines(True)
                                if not line.startswith(("branch=", "head="))), encoding="utf-8")
        self.main_adds("src/m.ts", "m\n" * 5)
        self.merge_main()
        self.assertBlocked(2, 7)

    def test_without_a_remote_default_branch_everything_is_counted(self):
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        self.fix()
        self.main_adds("src/m.ts", "m\n" * 5, publish=False)
        self.merge_main()
        self.assertBlocked(2, 7)

    def test_unpushed_commits_of_the_local_main_are_counted(self):
        self.fix()
        self.main_adds("src/m.ts", "m\n" * 5, publish=False)
        self.merge_main()
        self.assertBlocked(2, 7)

    def test_a_git_without_merge_tree_write_tree_counts_everything(self):
        self.fix()
        self.main_adds("src/m.ts", "m\n" * 5)
        self.merge_main()
        # --write-tree の無い版は、それを rev と読んで失敗する（128）
        bindir = self.root / "tmp" / "oldgit"
        bindir.mkdir(parents=True)
        stub = bindir / "git"
        stub.write_text('#!/bin/sh\n[ "$1" = merge-tree ] && exit 128\nexec "%s" "$@"\n' % shutil.which("git"),
                        encoding="utf-8")
        stub.chmod(0o755)
        self.assertBlocked(2, 7, PATH=f"{bindir}{os.pathsep}{self._env()['PATH']}")

    def test_merging_another_branch_is_counted(self):
        """main 以外から入った変更は、レビュー済みかが分からない."""
        self.fix()
        self.git("switch", "-q", "-c", "other", "main")
        self.write("src/o.ts", "o\n" * 5)
        self.commit("other")
        self.git("switch", "-q", "feat")
        self.git("merge", "-q", "--no-edit", "other")
        self.assertBlocked(2, 7)

    # ---- 別のブランチの記録 ----

    def test_a_record_of_another_branch_is_not_used(self):
        self.fix()
        self.git("switch", "-q", "-c", "next", "main")
        self.write("src/n.ts", "n\n")
        self.commit("next")
        self.assertPassed("other-branch")
        # 元のブランチに戻れば、記録はまだ効いている
        self.git("switch", "-q", "feat")
        self.assertBlocked(1, 2)

    def merge_to_main(self) -> None:
        """今のブランチを merge commit で main へ入れ、main の上に残る."""
        branch = self.out("symbolic-ref", "--short", "HEAD")
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--no-ff", "--no-edit", branch)
        self.publish_main()

    def start_next(self) -> None:
        """今の位置から、修正と同じファイルの別の行も変える次のブランチを始める."""
        self.git("switch", "-q", "-c", "next")
        body = (self.root / "src/a.ts").read_text(encoding="utf-8")
        self.write("src/a.ts", body.replace("l19\n", "NEXT\n"))
        self.commit("next")

    def test_a_record_of_a_merged_branch_is_not_used(self):
        for name, delete in (("kept", False), ("deleted", True)):
            with self.subTest(name):
                self.git("switch", "-q", "-C", "feat")
                self.prior("before-fix")
                self.write("src/a.ts", self.BODY.replace("l2\n", name + "\n"))
                self.prior("after-fix")
                self.commit("fix")
                self.merge_to_main()
                if delete:
                    self.git("branch", "-D", "feat")
                self.git("branch", "-f", "next")
                self.git("branch", "-D", "next")
                self.start_next()
                self.assertPassed("other-branch")
                self.git("switch", "-q", "main")

    def test_a_line_shared_with_another_branch_is_not_the_fix(self):
        """記録したブランチが修正の前に足した見出しと、記号だけの行は、別のブランチも書く."""
        head = "## [vNEXT] - 2026-12-27\n"
        self.write("src/a.ts", head + self.BODY)
        self.commit("changelog")
        self.prior("before-fix")
        self.write("src/a.ts", head + self.BODY + "if (a) {\nfoo()\n}\n")
        self.prior("after-fix")
        self.commit("fix")
        self.git("switch", "-q", "-c", "next", "main")
        self.write("src/a.ts", head + self.BODY + "while (b) {\nbar()\n}\n")
        self.commit("next")
        self.assertPassed("other-branch")

    def test_a_record_is_not_used_on_a_branch_cut_from_an_older_main(self):
        self.git("branch", "old", "main")
        self.main_adds("src/m.ts", "m\n")
        self.git("switch", "-q", "-C", "feat", "main")
        self.write("src/own2.ts", "own\n")
        self.commit("own")
        self.fix()
        self.git("switch", "-q", "old")
        self.write("src/n.ts", "n\n")
        self.commit("n")
        self.assertPassed("other-branch")

    def test_a_reworked_fix_on_a_branch_cut_from_the_recorded_one_is_blocked(self):
        """直した行がそのままの形で残っていなくても、記録したブランチのコミットを引き継いでいれば止める."""
        def reworded():
            self.write("src/a.ts", self.BODY + "foo(1);\n")

        def moved():
            self.write("src/a.ts", self.BODY)
            self.write("src/new.ts", "foo(1)\n")

        for flow in (reworded, moved):
            with self.subTest(flow.__name__):
                self.git("switch", "-q", "-C", "feat")
                self.prior("before-fix")
                self.write("src/a.ts", self.BODY + "foo(1)\n")
                self.prior("after-fix")
                self.git("switch", "-q", "-C", "b")
                flow()
                self.commit("fix")
                self.assertEqual(self.check()["push_check"], "block")

    def test_a_fix_that_deletes_a_file_is_blocked_on_a_branch_cut_from_the_recorded_one(self):
        self.write("src/k.ts", "k\n")
        self.commit("k")
        self.prior("before-fix")
        (self.root / "src/own.ts").unlink()
        self.prior("after-fix")
        self.git("switch", "-q", "-c", "b")
        self.commit("fix")
        self.assertBlocked(1, 1)

    def test_the_number_of_git_calls_does_not_depend_on_the_number_of_files(self):
        """hook は 10 秒で打ち切られる。1 ファイルごとに git を起動すると、60 ファイルほどで間に合わない."""
        real, counts = shutil.which("git"), []
        for files in (1, 30):
            self.git("switch", "-q", "-C", "feat", "main")
            self.prior("before-fix")
            for i in range(files):
                self.write(f"src/f{i}.ts", f"fix {i}\n")
            self.prior("after-fix")
            self.commit("fix")
            self.git("switch", "-q", "-C", "next", "main")
            for i in range(files):
                self.write(f"src/f{i}.ts", f"other {i}\n")
            self.commit("next")
            bindir = self.root / "tmp" / f"count{files}"
            bindir.mkdir(parents=True)
            log = bindir / "log"
            stub = bindir / "git"
            stub.write_text('#!/bin/sh\necho x >> "%s"\nexec "%s" "$@"\n' % (log, real), encoding="utf-8")
            stub.chmod(0o755)
            self.assertEqual(self.check(PATH=f"{bindir}{os.pathsep}{self._env()['PATH']}"),
                             {"push_check": "pass", "reason": "other-branch"})
            counts.append(len(log.read_text(encoding="utf-8").splitlines()))
        self.assertEqual(counts[0], counts[1])

    def test_a_fix_made_while_merging_main_counts_only_the_fix(self):
        """マージをコミットする前の作業ツリーには main と衝突の解消が入っているので、もう一度合わせない."""
        self.write("src/o.ts", "ours\n")
        self.commit("o")
        self.main_adds("src/o.ts", "theirs\n")
        r = subprocess.run(["git", "merge", "-q", "main"], cwd=self.root, capture_output=True, env=self._env())
        self.assertNotEqual(r.returncode, 0)
        self.write("src/o.ts", "both\n")
        self.git("add", "-A")
        self.fix()
        self.assertBlocked(1, 2)

    def test_a_merged_fix_that_only_drops_a_line_is_not_used(self):
        self.prior("before-fix")
        self.write("src/a.ts", self.BODY.replace("l2\n", ""))
        self.prior("after-fix")
        self.commit("fix")
        self.merge_to_main()
        self.start_next()
        self.assertPassed("other-branch")

    def test_a_carried_fix_that_only_restores_a_line_of_main_is_blocked(self):
        """戻した行は main にもあるので、持ち越したかの手がかりにならない."""
        self.write("src/a.ts", self.BODY.replace("l2\n", "").replace("l9\n", ""))
        self.commit("drop two")
        self.prior("before-fix")
        self.write("src/a.ts", self.BODY.replace("l9\n", ""))
        self.prior("after-fix")
        self.git("switch", "-q", "-c", "b")
        self.commit("fix")
        self.assertBlocked(1, 1)

    def test_a_record_made_on_main_is_not_used_after_the_fix_was_merged(self):
        self.git("switch", "-q", "main")
        self.fix(commit=False)
        self.git("switch", "-q", "-c", "cut")
        self.commit("fix")
        self.assertBlocked(1, 2)
        self.merge_to_main()
        self.git("branch", "-D", "cut")
        self.start_next()
        self.assertPassed("other-branch")

    def test_a_record_of_a_deleted_branch_is_not_used(self):
        self.fix()
        self.git("switch", "-q", "main")
        self.git("branch", "-D", "feat")
        self.start_next()
        self.assertPassed("other-branch")

    def test_a_stashed_fix_does_not_block_another_branch(self):
        self.fix(commit=False)
        self.git("stash")
        self.git("switch", "-q", "main")
        self.start_next()
        self.assertPassed("other-branch")

    def test_a_record_of_another_branch_is_used_without_a_remote_default_branch(self):
        """main が分からなければ、修正が push に入るかを決められない."""
        self.fix()
        self.git("switch", "-q", "main")
        self.start_next()
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        self.assertEqual(self.check()["push_check"], "block")

    def test_a_fix_carried_to_another_branch_is_blocked(self):
        """修正が今のブランチの変更に入っていれば、記録したブランチの先端がどこにあっても止める."""
        def uncommitted():
            self.fix(commit=False)
            self.git("switch", "-q", "-c", "b")
            self.commit("fix")

        def uncommitted_over_a_newer_main():
            self.fix(commit=False)
            self.git("stash")
            self.main_adds("src/m.ts", "m\n")
            self.merge_main()
            self.git("stash", "pop")
            self.git("switch", "-q", "-c", "b")
            self.commit("fix")

        def stacked_and_the_first_branch_moved_on():
            self.fix()
            self.git("switch", "-q", "-c", "b")
            self.git("switch", "-q", "feat")
            self.write("src/later.ts", "later\n")
            self.commit("later")
            self.git("switch", "-q", "b")

        def cherry_picked():
            self.fix()
            self.git("switch", "-q", "-c", "b", "main")
            self.git("cherry-pick", "feat")

        def rebased_and_renamed():
            self.fix()
            self.main_adds("src/m.ts", "m\n")
            self.git("rebase", "-q", "main")
            self.git("branch", "-m", "b")

        def moved_to_another_path():
            self.fix()
            self.git("switch", "-q", "-c", "b")
            self.git("mv", "src/a.ts", "src/moved.ts")
            self.commit("mv")

        base = self.out("rev-parse", "main")
        for flow in (uncommitted, uncommitted_over_a_newer_main, stacked_and_the_first_branch_moved_on,
                     cherry_picked, rebased_and_renamed, moved_to_another_path):
            with self.subTest(flow.__name__):
                self.git("switch", "-q", "-C", "main", base)
                self.publish_main()
                self.git("switch", "-q", "-C", "feat")
                flow()
                self.assertEqual(self.check()["push_check"], "block")
                self.git("switch", "-q", "main")
                for name in ("b", "feat"):
                    subprocess.run(["git", "branch", "-D", name], cwd=self.root, capture_output=True, env=self._env())

    def test_a_carried_fix_that_only_removes_lines_is_blocked(self):
        for name, own in (("line of main", False), ("own line", True)):
            with self.subTest(name):
                self.git("switch", "-q", "-C", "feat", "main")
                body = self.BODY
                if own:
                    body += "OWN\n"
                    self.write("src/a.ts", body.replace("l19\n", "KEPT\n"))
                    self.commit("own")
                self.prior("before-fix")
                text = (self.root / "src/a.ts").read_text(encoding="utf-8")
                self.write("src/a.ts", text.replace("OWN\n" if own else "l2\n", ""))
                self.prior("after-fix")
                self.git("switch", "-q", "-C", "b")
                self.commit("fix")
                self.assertBlocked(1, 1)

    def test_a_cherry_picked_fix_that_only_removes_own_lines_is_blocked(self):
        """消した行は main にも直した後にも無く、持ち越したかの手がかりにならない."""
        self.write("src/a.ts", self.BODY.replace("l19\n", "KEPT\n") + "OWN\n")
        self.commit("own lines")
        self.prior("before-fix")
        self.write("src/a.ts", self.BODY.replace("l19\n", "KEPT\n"))
        self.prior("after-fix")
        self.commit("fix")
        self.git("switch", "-q", "-c", "b", "main")
        self.git("cherry-pick", "feat~1", "feat")
        self.assertEqual(self.check()["push_check"], "block")

    def test_the_default_branch_is_found_when_only_origin_master_exists(self):
        self.fix()
        self.git("switch", "-q", "main")
        self.start_next()
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        self.publish_main("refs/remotes/origin/master")
        self.assertPassed("other-branch")

    def test_a_fix_made_on_a_detached_head_is_blocked(self):
        self.git("switch", "-q", "--detach")
        self.fix()
        self.git("switch", "-q", "-c", "named")
        self.assertBlocked(1, 2)


class RecordMatchesFixTest(MergedMainFixture):
    """見直し済みの印と見直しの範囲を、実際の修正に合わせる（GitHub issue #868）."""

    def new_work(self, rel: str = "src/new.ts") -> None:
        self.write(rel, "new1\nnew2\n")
        self.commit("new work")

    def merge_feat(self, squash: bool = False) -> None:
        """今の位置（ブランチか detached HEAD）を main へ入れ、main の上に残る."""
        tip = self.out("rev-parse", "HEAD")
        self.git("switch", "-q", "main")
        if squash:
            self.git("merge", "-q", "--squash", tip)
            self.git("commit", "-q", "-m", "squash")
        else:
            self.git("merge", "-q", "--no-ff", "--no-edit", tip)
        self.publish_main()

    def triage(self, *args: str, base: str = "main", cwd: str = ".") -> str:
        r = subprocess.run(["bash", str(TRIAGE), "--base", base, *args], cwd=self.root / cwd, capture_output=True,
                           text=True, env=self._env(), timeout=120)
        self.last_triage = r
        return r.stdout

    def review(self, since: str = "", base: str = "main") -> str:
        """Step 1 と同じ順で、差分を集めてから review-started を呼ぶ."""
        self.triage(*(("--since-tree", since) if since else ()), base=base)
        r = self.prior("review-started", args=("--since", since) if since else ())
        return self.kv(r.stdout)["review_started"]

    def delta(self, tree: str, cwd: str = ".") -> tuple[list[str], str]:
        out = self.triage("--since-tree", tree, cwd=cwd)
        self.assertEqual(self.last_triage.returncode, 0, self.last_triage.stderr)
        patch = Path(self.kv(out)["delta_file"]).read_text(encoding="utf-8")
        return sorted(re.findall(r"^diff --git a/(\S+) ", patch, re.M)), patch

    # ---- `--since` の範囲から main だけの変更を外す ----

    def test_delta_leaves_out_what_only_main_changed(self):
        self.fix()
        tree = self.fixbase()["tree"]
        before = self.delta(tree)
        self.assertEqual(before[0], ["src/a.ts"])
        self.main_adds("src/m.ts", "m\n")
        self.main_adds("src/a.ts", self.BODY.replace("l19\n", "MAIN\n"))
        self.merge_main()
        files, patch = self.delta(tree)
        self.assertEqual(files, ["src/a.ts"])
        self.assertIn("+FIX", patch)
        self.assertNotIn("+MAIN", patch)
        self.assertEqual(self.kv(self.triage("--since-tree", tree))["since_tree"], tree)

    def test_delta_keeps_a_file_put_back_to_main_after_the_merge(self):
        self.write("src/a.ts", self.BODY.replace("l9\n", "OWN\n"))
        self.commit("own line")
        self.prior("before-fix")
        self.write("src/a.ts", self.BODY)
        self.prior("after-fix")
        self.commit("put back")
        tree = self.fixbase()["tree"]
        self.main_adds("src/m.ts", "m\n")
        self.merge_main()
        files, patch = self.delta(tree)
        self.assertEqual(files, ["src/a.ts"])
        self.assertIn("-OWN", patch)

    def test_delta_shows_a_conflicted_file_as_before(self):
        """衝突したファイルは起点の tree のまま比べる。衝突の目印の行は出さず、main だけのファイルは外す."""
        self.write("src/a.ts", self.BODY.replace("l2\n", "OURS\n"))
        self.commit("ours")
        self.prior("before-fix")
        self.write("src/own.ts", "own2\n")
        self.prior("after-fix")
        self.commit("fix")
        tree = self.fixbase()["tree"]
        self.main_adds("src/a.ts", self.BODY.replace("l2\n", "THEIRS\n"))
        self.main_adds("src/日本.ts", "m\n")
        r = subprocess.run(["git", "merge", "-q", "main"], cwd=self.root, capture_output=True, env=self._env())
        self.assertNotEqual(r.returncode, 0)
        self.write("src/a.ts", self.BODY.replace("l2\n", "BOTH\n"))
        self.commit("merge")
        files, patch = self.delta(tree)
        self.assertEqual(files, ["src/a.ts", "src/own.ts"])
        self.assertIn("-OURS\n+BOTH\n", patch)
        self.assertNotIn("<<<<", patch)
        self.assertEqual([p.name for p in (self.root / ".git").glob("cr-*")], [])

    def test_delta_keeps_a_deletion_given_up_in_a_conflict(self):
        """自分が消し、main が直したファイルを main の側で残した回。起点の tree には無いので、増えた行として出る."""
        (self.root / "src/a.ts").unlink()
        self.commit("drop")
        self.prior("before-fix")
        self.write("src/own.ts", "own2\n")
        self.prior("after-fix")
        self.commit("fix")
        tree = self.fixbase()["tree"]
        theirs = self.BODY.replace("l2\n", "THEIRS\n")
        self.main_adds("src/a.ts", theirs)
        subprocess.run(["git", "merge", "-q", "main"], cwd=self.root, capture_output=True, env=self._env())
        self.write("src/a.ts", theirs)
        self.commit("merge")
        self.assertEqual(self.delta(tree)[0], ["src/a.ts", "src/own.ts"])

    def test_delta_from_a_subdirectory_is_the_same(self):
        self.write("src/a.ts", self.BODY.replace("l2\n", "OURS\n"))
        self.commit("ours")
        self.prior("before-fix")
        self.write("src/own.ts", "own2\n")
        self.prior("after-fix")
        self.commit("fix")
        tree = self.fixbase()["tree"]
        self.main_adds("src/a.ts", self.BODY.replace("l2\n", "THEIRS\n"))
        subprocess.run(["git", "merge", "-q", "main"], cwd=self.root, capture_output=True, env=self._env())
        self.write("src/a.ts", self.BODY.replace("l2\n", "BOTH\n"))
        self.commit("merge")
        files, patch = self.delta(tree, cwd="src")
        self.assertEqual(files, ["src/a.ts", "src/own.ts"])
        self.assertIn("-OURS\n+BOTH\n", patch)
        self.assertNotIn("<<<<", patch)

    def test_delta_keeps_a_file_lost_to_a_directory_of_main(self):
        """自分のファイルと main のディレクトリが同じ名前でぶつかった回."""
        self.write("src/foo", "mine\n")
        self.commit("foo")
        self.prior("before-fix")
        self.write("src/own.ts", "own2\n")
        self.prior("after-fix")
        self.commit("fix")
        tree = self.fixbase()["tree"]
        self.main_adds("src/foo/x.ts", "theirs\n")
        self.git("merge", "-q", "-s", "ours", "--no-commit", "main")
        (self.root / "src/foo").unlink()
        self.write("src/foo/x.ts", "theirs\n")
        self.commit("merge")
        files, patch = self.delta(tree)
        self.assertIn("src/foo", files)
        self.assertIn("-mine", patch)
        self.assertEqual([p.name for p in (self.root / ".git").glob("cr-*")], [])

    def test_delta_from_a_tree_without_a_record_is_unchanged(self):
        """HEAD が分からない tree（feature-dev が渡す起点など）では、main の分を見分けられない."""
        self.fix()
        tree = self.out("rev-parse", "HEAD~1^{tree}")
        self.fixbase_path().unlink()
        self.main_adds("src/m.ts", "m\n")
        self.merge_main()
        self.assertEqual(self.delta(tree)[0], ["src/a.ts", "src/m.ts"])

    # ---- 同じ名前で作り直したブランチ ----

    def test_a_recreated_branch_of_the_same_name_is_not_blocked(self):
        base = self.out("rev-parse", "main")
        for squash in (False, True):
            with self.subTest(squash=squash):
                self.git("switch", "-q", "-C", "main", base)
                self.publish_main()
                self.git("switch", "-q", "-C", "feat")
                self.write("src/own2.ts", "own\n")
                self.commit("own")
                self.fix()
                self.merge_feat(squash)
                self.git("branch", "-D", "feat")
                self.git("switch", "-q", "-c", "feat")
                self.new_work()
                self.assertPassed("other-branch")
                # 修正と同じファイルの別の行を変えた回も、修正は main に入っている
                body = (self.root / "src/a.ts").read_text(encoding="utf-8")
                self.write("src/a.ts", body.replace("l19\n", "NEXT\n"))
                self.commit("same file")
                self.assertPassed("other-branch")

    def test_another_detached_head_is_not_blocked(self):
        for merged in (True, False):
            with self.subTest(merged=merged):
                self.git("switch", "-q", "--detach", "feat")
                self.fix()
                if merged:
                    self.merge_feat()
                self.git("switch", "-q", "--detach", "main")
                self.new_work(f"src/new{merged}.ts")
                self.assertPassed("other-branch")

    def test_a_branch_that_goes_on_after_the_merge_is_not_blocked(self):
        self.fix()
        self.merge_feat()
        self.git("switch", "-q", "feat")
        self.git("merge", "-q", "--ff-only", "main")
        self.new_work()
        self.assertPassed("other-branch")

    def test_a_fix_rewritten_on_the_same_branch_is_blocked(self):
        """まだコミットの無いブランチ・rebase した後・detached HEAD のどれでも、書き換えた修正を見逃さない."""
        def rewritten():
            self.write("src/a.ts", self.BODY.replace("l2\n", "REWRITTEN\n"))

        def moved():
            self.write("src/a.ts", self.BODY)
            self.write("src/moved.ts", "FIX\n")

        def rewritten_and_moved():
            self.write("src/a.ts", self.BODY)
            self.write("src/moved.ts", "REWRITTEN\n")

        for start in ("fresh", "detached", "rebased"):
            for flow in (rewritten, moved, rewritten_and_moved):
                if start == "rebased" and flow is rewritten_and_moved:
                    continue    # 履歴も行も残らないので見分けられない
                with self.subTest(start=start, flow=flow.__name__):
                    if start == "rebased":
                        self.git("switch", "-q", "-C", "feat", "main")
                        self.write("src/own3.ts", start + flow.__name__ + "\n")
                        self.commit("own")
                    elif start == "fresh":
                        self.git("switch", "-q", "-C", "fresh", "main")
                    else:
                        self.git("switch", "-q", "--detach", "main")
                    self.fix(commit=False)
                    flow()
                    self.commit("rework")
                    if start == "rebased":
                        self.main_adds("src/m.ts", flow.__name__ + "\n")
                        self.git("rebase", "-q", "main")
                    self.assertEqual(self.check()["push_check"], "block")

    def test_a_fix_partly_in_main_is_blocked(self):
        """修正の一部だけが main に入った回は、残りをまだ持っている."""
        self.prior("before-fix")
        self.write("src/a.ts", self.BODY.replace("l2\n", "FIX\n"))
        self.write("src/rest.ts", "REST\n")
        self.prior("after-fix")
        self.commit("fix")
        self.main_adds("src/a.ts", self.BODY.replace("l2\n", "FIX\n"))
        self.git("rebase", "-q", "main")
        self.assertEqual(self.check()["push_check"], "block")

    def test_a_punctuation_only_fix_is_not_taken_as_merged(self):
        self.prior("before-fix")
        self.write("src/a.ts", self.BODY + "}\n")
        self.prior("after-fix")
        self.commit("fix")
        self.git("commit", "-q", "--amend", "-m", "own and fix")
        self.assertEqual(self.check()["push_check"], "block")

    def test_the_limit_of_a_merged_fix_does_not_stop_the_recreated_branch(self):
        self.fix()
        self.prior("before-fix", args=("--since", self.fixbase()["tree"]))
        self.write("src/a.ts", self.BODY.replace("l2\n", "FIX2\n"))
        self.assertEqual(self.kv(self.prior("after-fix").stdout)["next"], "stop")
        self.commit("fix2")
        args = ("--check", "--since", self.fixbase()["tree"])
        self.assertEqual(self.kv(self.prior("review-started", args=args).stdout)["review_started"], "limit")
        self.merge_feat()
        self.git("branch", "-D", "feat")
        self.git("switch", "-q", "-c", "feat")
        self.new_work()
        for again in (args, ("--check",), ("--check", "--staged")):
            with self.subTest(again):
                out = self.kv(self.prior("review-started", args=again).stdout)
                self.assertEqual((out["review_started"], "prev_next" in out), ("check", False))

    # ---- 見直し済みの印 ----

    def assertMarked(self, got: str) -> None:
        self.assertEqual(got, "marked")
        self.assertPassed("reviewed")

    def test_a_review_of_the_fix_is_marked(self):
        for since in (True, False):
            with self.subTest(since=since):
                self.fix(commit=False)
                self.assertMarked(self.review(self.fixbase()["tree"] if since else ""))
                self.git("checkout", "-q", "--", "src/a.ts")

    def test_a_review_after_merging_main_is_marked(self):
        self.fix()
        self.main_adds("src/m.ts", "m\n")
        self.merge_main()
        tree = self.fixbase()["tree"]
        self.assertMarked(self.review(tree))

    def test_a_review_on_another_branch_does_not_mark(self):
        self.fix()
        tree = self.fixbase()["tree"]
        self.git("switch", "-q", "-c", "next", "main")
        self.new_work()
        for since in ("", tree):
            with self.subTest(since=bool(since)):
                self.assertEqual(self.review(since), "other-branch")
        self.git("switch", "-q", "feat")
        self.assertBlocked(1, 2)

    def test_a_review_on_a_branch_stacked_on_the_fix_does_not_mark(self):
        """起点が元のブランチになると、修正は差分に入らない。同じファイルの別の行を変えた回も同じ."""
        for name, fix in (("other file", "FIX\n"), ("same file", "FIX\n"), ("only removes", "")):
            with self.subTest(name):
                self.git("switch", "-q", "-C", "feat", "main")
                self.write("src/own4.ts", name + "\n")
                self.commit("own")
                self.prior("before-fix")
                fixed = self.BODY.replace("l2\n", fix)
                self.write("src/a.ts", fixed)
                self.prior("after-fix")
                self.commit("fix")
                self.git("switch", "-q", "-C", "feat2")
                if name != "other file":
                    self.write("src/a.ts", fixed.replace("l19\n", "NEXT\n"))
                self.new_work()
                self.assertEqual(self.review(base="feat"), "not-in-diff")
                self.assertEqual(self.check()["push_check"], "block")
                # main からの差分なら、修正も入る
                self.assertEqual(self.review(), "marked")

    def test_a_review_on_a_branch_stacked_on_an_amended_fix_does_not_mark(self):
        """amend で取り込んだ修正は、記録した時の HEAD の続きにならない."""
        self.fix(commit=False)
        self.git("commit", "-q", "-a", "--amend", "-m", "own and fix")
        self.git("switch", "-q", "-c", "feat2")
        self.write("src/a.ts", (self.root / "src/a.ts").read_text(encoding="utf-8").replace("l19\n", "NEXT\n"))
        self.commit("next")
        self.assertEqual(self.review(base="feat"), "not-in-diff")
        self.assertEqual(self.review(), "marked")

    def test_a_review_on_a_sibling_cut_before_the_fix_does_not_mark(self):
        for name, fix in (("adds", "FIX\n"), ("only removes", "")):
            with self.subTest(name):
                self.git("switch", "-q", "feat")
                body = self.BODY + name + "\n"
                self.write("src/a.ts", body)
                self.commit(name)
                self.fixbase_path().unlink(missing_ok=True)
                self.prior("before-fix")
                self.write("src/a.ts", body.replace("l2\n", fix))
                self.prior("after-fix")
                self.commit("fix")
                tree = self.fixbase()["tree"]
                self.git("switch", "-q", "-C", "sibling", "feat~1")
                self.write("src/a.ts", body.replace("l19\n", "NEXT\n"))
                self.commit("same file")
                for since in ("", tree):
                    self.assertEqual(self.review(since), "not-in-diff")
                self.git("switch", "-q", "feat")
                self.assertEqual(self.check()["push_check"], "block")

    def test_a_review_on_another_branch_without_a_default_branch_does_not_mark(self):
        self.fix()
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        self.git("switch", "-q", "-c", "next", "main")
        self.write("src/a.ts", self.BODY.replace("l19\n", "NEXT\n"))
        self.commit("same file")
        self.assertEqual(self.review(), "not-in-diff")
        self.git("switch", "-q", "feat")
        self.assertEqual(self.review(), "marked")

    def test_a_fix_moved_or_dropped_later_is_marked(self):
        for moved in (True, False):
            with self.subTest(moved=moved):
                self.git("switch", "-q", "-C", "feat", "main")
                self.write("src/own5.ts", f"{moved}\n")
                self.commit("own")
                self.fix()
                tree = self.fixbase()["tree"]
                self.write("src/a.ts", self.BODY)
                self.write("src/moved.ts" if moved else "src/own5.ts", "FIX\n")
                if moved:
                    for since in (tree, ""):
                        self.assertEqual(self.review(since), "not-in-diff")
                self.commit("rework")
                for since in (tree, ""):
                    self.assertEqual(self.review(since), "marked")

    def test_a_fix_that_puts_a_file_back_to_a_base_other_than_main_is_marked(self):
        feat = self.BODY.replace("l2\n", "FEAT\n")
        self.write("src/a.ts", feat)
        self.commit("feat")
        self.git("switch", "-q", "-c", "feat2")
        self.write("src/a.ts", self.BODY.replace("l2\n", "BAD\n"))
        self.write("src/b.ts", "b\n")
        self.commit("bad")
        self.prior("before-fix")
        self.write("src/a.ts", feat)
        self.prior("after-fix")
        self.commit("fix")
        self.assertMarked(self.review(base="feat"))

    def test_a_removed_own_line_is_marked_after_merging_the_integration_branch(self):
        self.git("branch", "-f", "develop", "main")
        self.git("switch", "-q", "-C", "topic", "develop")
        self.write("src/n.ts", "keep\nbug\n")
        self.prior("before-fix")
        self.write("src/n.ts", "keep\n")
        self.prior("after-fix")
        self.commit("fix")
        self.git("switch", "-q", "develop")
        self.write("src/d.ts", "d\n")
        self.commit("develop")
        self.git("switch", "-q", "topic")
        self.git("merge", "-q", "--no-edit", "develop")
        self.assertMarked(self.review(base="develop"))

    def test_a_fix_partly_in_main_is_marked_after_merging_main(self):
        self.prior("before-fix")
        fixed = self.BODY.replace("l2\n", "FIX\n")
        self.write("src/a.ts", fixed)
        self.write("src/rest.ts", "REST\n")
        self.prior("after-fix")
        self.commit("fix")
        self.main_adds("src/a.ts", fixed)
        self.merge_main()
        self.write("src/a.ts", fixed.replace("l19\n", "NEXT\n"))
        self.commit("next")
        self.assertMarked(self.review())

    def test_a_record_without_a_fix_is_marked(self):
        self.git("switch", "-q", "-c", "fresh", "main")
        self.write("src/a.ts", self.BODY + "own\n")
        self.prior("before-fix")
        self.assertEqual(self.kv(self.prior("after-fix").stdout)["next"], "none")
        self.assertEqual(self.review(), "marked")

    def test_a_review_on_a_renamed_branch_is_marked(self):
        self.fix()
        self.git("branch", "-m", "renamed")
        self.assertMarked(self.review())

    def test_an_empty_diff_does_not_mark(self):
        self.git("switch", "-q", "-C", "fresh", "main")
        self.prior("before-fix")
        self.write("src/new.ts", "new\n")
        self.prior("after-fix")
        self.assertEqual(self.review(), "empty-diff")
        self.assertIn("diff が空", self.last_triage.stderr)
        self.assertBlocked(1, 1)

    def test_a_fix_in_an_untracked_file_is_marked_only_after_it_is_added(self):
        for both in (False, True):
            with self.subTest(both=both):
                self.fixbase_path().unlink(missing_ok=True)
                self.prior("before-fix")
                self.write(f"src/新{both}.ts", "new\n")
                if both:
                    self.write("src/a.ts", self.BODY.replace("l2\n", "FIX\n"))
                self.prior("after-fix")
                tree = self.fixbase()["tree"]
                for since in (tree, ""):
                    self.assertEqual(self.review(since), "not-in-diff")
                self.git("add", "-A")
                self.assertMarked(self.review(tree))

    def test_a_fix_that_puts_a_file_back_to_main_is_marked(self):
        """main の中身へ戻したファイルは差分に出ないが、見直すものが残っていない."""
        self.write("src/a.ts", self.BODY.replace("l9\n", "OWN\n"))
        self.commit("own line")
        self.prior("before-fix")
        self.write("src/a.ts", self.BODY)
        self.write("src/own.ts", "own2\n")
        self.prior("after-fix")
        self.commit("fix")
        self.assertMarked(self.review())

    def test_a_failed_collection_still_marks(self):
        """差分を集められなかった回は「未検査」と報告する決まりで、印は今までどおり付ける."""
        self.fix()
        self.assertEqual(self.review(base="no-such-ref"), "marked")
        self.assertEqual(self.last_triage.returncode, 2)

    def test_a_fix_that_only_undoes_own_work_is_blocked_on_the_same_branch(self):
        for name in ("deletes own file", "puts back main"):
            with self.subTest(name):
                self.git("switch", "-q", "-C", "feat", "main")
                self.write("src/h.ts", "helper\n")
                self.write("src/u.ts", "use helper\n")
                self.write("src/a.ts", self.BODY.replace("l2\n", "OWN\n"))
                self.prior("before-fix")
                if name == "deletes own file":
                    (self.root / "src/h.ts").unlink()
                else:
                    self.write("src/a.ts", self.BODY)
                self.prior("after-fix")
                self.commit("work")
                self.assertEqual(self.check()["push_check"], "block")

    def test_a_review_on_a_sibling_does_not_mark_a_fix_it_cannot_tell(self):
        own = self.BODY.replace("l2\n", "")
        cases = (("puts back a line of main", own, self.BODY),
                 ("puts it back and keeps own", own + "feat line\n", self.BODY + "feat line\n"),
                 ("drops own line", self.BODY + "debug\n", self.BODY),
                 ("shares one line", self.BODY, self.BODY + "import os\nos.check()\n"))
        for name, before, after in cases:
            with self.subTest(name):
                self.git("switch", "-q", "-C", "feat", "main")
                self.write("src/a.ts", before)
                self.write("src/n.ts", name + "\n")
                self.commit("own")
                self.prior("before-fix")
                self.write("src/a.ts", after)
                self.prior("after-fix")
                self.commit("fix")
                self.git("switch", "-q", "-C", "sibling", "main")
                self.write("src/a.ts", "import os\nos.other()\n" + self.BODY)
                self.commit("same file")
                self.assertIn(self.review(), ("not-in-diff", "other-branch"))
                self.git("switch", "-q", "feat")
                self.assertEqual(self.check()["push_check"], "block")

    def test_a_fix_is_marked_after_taking_in_an_integration_branch(self):
        cases = (("back to the base", self.BODY.replace("l2\n", "BAD\n"), self.BODY, "src/d.ts", "d\n"),
                 ("one line in common", self.BODY, self.BODY + "import os\nos.check()\n",
                  "src/a.ts", "import os\n" + self.BODY))
        for name, before, after, rel, body in cases:
            with self.subTest(name):
                self.git("switch", "-q", "-C", "develop", "main")
                self.write("src/dev.ts", name + "\n")
                self.commit("develop")
                self.git("switch", "-q", "-C", "topic")
                self.write("src/a.ts", before)
                self.write("src/t.ts", "t\n")
                self.commit("topic")
                self.prior("before-fix")
                self.write("src/a.ts", after)
                self.prior("after-fix")
                self.commit("fix")
                self.git("switch", "-q", "develop")
                self.write(rel, body)
                self.commit("develop goes on")
                self.git("switch", "-q", "topic")
                self.git("merge", "-q", "--no-edit", "develop")
                self.assertEqual(self.review(base="develop"), "marked")

    def test_a_record_whose_tree_is_gone_is_marked(self):
        self.fix()
        record = self.fixbase_path()
        record.write_text(re.sub(r"(?m)^tree=.*$", "tree=" + "1" * 40, record.read_text(encoding="utf-8")),
                          encoding="utf-8")
        self.assertEqual(self.review(), "marked")

    def test_delta_shows_own_lines_given_up_in_a_file_main_renamed(self):
        self.write("src/a.ts", self.BODY.replace("l2\n", "OURS\n"))
        self.commit("ours")
        self.prior("before-fix")
        self.write("src/a.ts", self.BODY.replace("l2\n", "OURS\n").replace("l15\n", "FIX\n"))
        self.prior("after-fix")
        self.commit("fix")
        tree = self.fixbase()["tree"]
        self.git("switch", "-q", "main")
        self.git("mv", "src/a.ts", "src/b.ts")
        self.write("src/b.ts", self.BODY.replace("l2\n", "THEIRS\n"))
        self.commit("rename")
        self.publish_main()
        self.git("switch", "-q", "feat")
        subprocess.run(["git", "merge", "-q", "--no-edit", "main"], cwd=self.root, capture_output=True, env=self._env())
        self.write("src/b.ts", self.BODY.replace("l2\n", "").replace("l15\n", "FIX\n"))
        self.commit("merge")
        files, patch = self.delta(tree)
        self.assertIn("src/a.ts", files)
        self.assertIn("-OURS", patch)

    # ---- 未追跡のファイルの件数 ----

    def test_untracked_files_are_counted_the_same_in_any_locale(self):
        names = ["設計", "設定", "計測", "記録", "修正", "範囲", "見直", "a", "b"]
        self.prior("before-fix")
        for name in names:
            self.write(f"src/{name}.md", "x\n")
        for loc in ("C", "en_US.UTF-8", "ja_JP.UTF-8"):
            with self.subTest(loc):
                r = subprocess.run(["bash", str(PRIOR), "after-fix"], cwd=self.root, capture_output=True, text=True,
                                   env=self._env(LC_ALL=loc), timeout=60)
                self.assertEqual(self.kv(r.stdout)["untracked_files"], str(len(names)))


class RerunStateTest(FixBaseFixture):
    """publish が payload の `rerun` に載せる値（GitHub issue #643）.

    #446 で回し直しに上限を入れたが、回数が review:completed に載らず効果を確かめられなかった。publish は
    その回の Step 7 より前に走るので、この回の回数と、同じ作業ツリーの前の Step 7 の結果を出す。
    """

    def state(self, *args: str) -> dict[str, str]:
        r = self.prior("rerun-state", args=args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.kv(r.stdout)

    def test_no_record_is_a_first_run(self):
        self.assertEqual(self.state(), {"reruns": "0", "max_reruns": "1", "at_cap": "0"})

    def test_a_rerun_with_the_recorded_tree_counts_like_before_fix(self):
        first = self.fix_round(edit="v1")
        for args in (("--since", first["fix_base"]), ("--since=" + first["fix_base"],)):
            with self.subTest(args=args):
                self.assertEqual(self.state(*args)["reruns"], "1")
        # before-fix が同じ --since で数える値と一致する
        second = self.fix_round(since=first["fix_base"], edit="v2")
        self.assertEqual(second["_before_reruns"], "1")
        self.assertEqual(self.state("--since", second["fix_base"])["reruns"], "2")

    def test_a_different_or_missing_since_is_zero(self):
        self.fix_round(edit="v1")
        for args in ((), ("--since", "0" * 40)):
            with self.subTest(args=args):
                got = self.state(*args)
                self.assertEqual(got["reruns"], "0")
                self.assertEqual(got["prev_rereviewed"], "0")

    def test_at_cap_is_reached_by_one_rerun(self):
        first = self.fix_round(edit="v1")
        for since, want in (("", "0"), ("0" * 40, "0"), (first["fix_base"], "1")):
            with self.subTest(since=since):
                args = ("--since", since) if since else ()
                self.assertEqual(self.state(*args)["at_cap"], want)

    def test_prev_fix_reports_the_previous_step7(self):
        self.write("src/a.ts", "one\n")
        a = self.fix_round(edit="one\ntwo\nthree")
        got = self.state()
        self.assertEqual({k: v for k, v in got.items() if k.startswith("prev_")},
                         {"prev_next": a["next"], "prev_reruns": a["reruns"], "prev_max_reruns": "1",
                          "prev_changed_files": a["changed_files"], "prev_changed_lines": a["changed_lines"],
                          "prev_rereviewed": "0"})
        self.assertEqual(a["changed_lines"], "2")

    def test_prev_rereviewed_follows_review_started(self):
        a = self.fix_round(edit="v1")
        self.prior("review-started", args=("--since", a["fix_base"]))
        self.assertEqual(self.state()["prev_rereviewed"], "1")

    def test_no_prev_fix_without_after_fix(self):
        self.prior("before-fix")
        got = self.state()
        self.assertFalse([k for k in got if k.startswith("prev_")], got)

    def test_mark_hides_prev_fix_once_and_before_fix_clears_it(self):
        a = self.fix_round(edit="v1")
        r = self.prior("rerun-state", args=("--mark",))
        self.assertEqual(r.stdout.strip(), "rerun_mark=marked")
        got = self.state("--since", a["fix_base"])
        self.assertFalse([k for k in got if k.startswith("prev_")], got)
        self.assertEqual(got["reruns"], "1")
        self.assertEqual(self.prior("rerun-state", args=("--mark",)).stdout.strip(), "rerun_mark=none")
        # 次の Step 7 の結果は、また 1 回載る
        self.fix_round(since=a["fix_base"], edit="v2")
        self.assertIn("prev_next", self.state())

    def test_mark_without_prev_fix_creates_no_file(self):
        self.assertEqual(self.prior("rerun-state", args=("--mark",)).stdout.strip(), "rerun_mark=none")
        self.assertFalse(self.fixbase_path().exists())

    def test_an_old_record_without_changed_lines(self):
        """前の版の after-fix は行数と上限を残していない。無いキーは出さない."""
        self.fix_round(edit="v1")
        body = self.fixbase_path().read_text(encoding="utf-8")
        old = "".join(l + "\n" for l in body.splitlines()
                      if l.split("=", 1)[0] not in ("changed_files", "changed_lines", "max_reruns"))
        self.fixbase_path().write_text(old, encoding="utf-8")
        got = self.state()
        self.assertEqual({k for k in got if k.startswith("prev_")},
                         {"prev_next", "prev_reruns", "prev_rereviewed"})

    def test_corrupt_values_are_not_passed_through(self):
        self.fix_round(edit="v1")
        path = self.fixbase_path()
        tree = self.fixbase()["tree"]
        path.write_text("tree=%s\nreruns=abc\nnext=bogus\nchanged_lines=1x\n" % tree, encoding="utf-8")
        got = self.state("--since", tree)
        self.assertEqual(got, {"reruns": "1", "max_reruns": "1", "at_cap": "1"})

    def test_without_mark_the_record_is_unchanged(self):
        self.fix_round(edit="v1")
        before = self.fixbase_path().read_bytes()
        self.state()
        self.assertEqual(self.fixbase_path().read_bytes(), before)

    def test_bad_arguments(self):
        r = self.prior("rerun-state", args=("--bogus",))
        self.assertEqual(r.returncode, 2)


class RerunPublishTest(FixBaseFixture):
    """publish が `rerun` を注入し、前の Step 7 の結果を 1 回だけ載せる（GitHub issue #643）."""

    def since_triage(self, tree: str) -> None:
        self.git("add", "-A")
        r = subprocess.run(["bash", str(TRIAGE), "--base", "HEAD", "--since-tree", tree], cwd=self.root,
                           capture_output=True, text=True, env=self._env(), timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)

    def touch_triage(self) -> None:
        """diff が空だと triage が止まるので、記録と関係の無いファイルを足してから回す."""
        self.write("src/other.ts", "%d\n" % len(self.events()))
        self.triage()

    def publish_payload(self, plugin: str = "code-review:self-review", payload=None, *extra: str) -> dict:
        r = self.publish(payload if payload is not None else BASE_PAYLOAD, plugin, *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return self.last_payload()

    def test_a_rerun_carries_the_count_and_the_previous_step7_once(self):
        self.write("src/a.ts", "one\n")
        a = self.fix_round(edit="one\ntwo")
        self.since_triage(a["fix_base"])
        got = self.publish_payload()
        self.assertEqual(got["rerun"], {
            "schema": 1, "reruns": 1, "max_reruns": 1, "at_cap": True,
            "prev_fix": {"next": "rerun", "reruns": 0, "max_reruns": 1, "changed_files": 1,
                         "changed_lines": 1, "rereviewed": False}})
        # 同じ Step 7 の結果は 2 回目の publish には載らない。回数は載り続ける
        self.since_triage(a["fix_base"])
        self.assertEqual(self.publish_payload()["rerun"],
                         {"schema": 1, "reruns": 1, "max_reruns": 1, "at_cap": True})

    def test_a_first_run_without_record(self):
        self.touch_triage()
        self.assertEqual(self.publish_payload()["rerun"],
                         {"schema": 1, "reruns": 0, "max_reruns": 1, "at_cap": False})

    def test_effort_in_payload_does_not_change_max(self):
        """publish は rerun-state に effort を渡さない（#655。渡すと rerun-state が exit 2 で rerun が欠測する）."""
        for effort in ("low", "medium", "xhigh", None):
            with self.subTest(effort=effort):
                p = dict(BASE_PAYLOAD)
                if effort is None:
                    p.pop("effort")
                else:
                    p["effort"] = effort
                self.touch_triage()
                r = self.publish_payload(payload=p).get("rerun") or {}
                self.assertEqual((r.get("max_reruns"), r.get("at_cap")), (1, False))

    def test_dry_run_does_not_mark(self):
        a = self.fix_round(edit="v1")
        self.touch_triage()
        r = self.publish(BASE_PAYLOAD, "code-review:self-review", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("prev_fix", json.loads(r.stdout.strip().splitlines()[-1])["rerun"])
        self.assertNotIn("reported", self.fixbase())
        self.touch_triage()
        self.assertIn("prev_fix", self.publish_payload()["rerun"])
        self.assertEqual(self.fixbase()["reported"], "1")
        self.assertNotEqual(a["fix_base"], "")

    def test_failed_publish_does_not_mark(self):
        # env は `_env()` に足す形で渡す。`CLAUDE_PLUGIN_ROOT` だけの env に差し替えると TMPDIR が消え、
        # 印が `fixbase()` の見ない置き場所に書かれて、`&&` を `||` にした変異が生き残った（GitHub issue #687）
        self.fix_round(edit="v1")
        self.touch_triage()
        # 前提は publish の前に確かめる（印が付くと rerun-state は prev_next を出さないので、後だと回帰と区別できない）
        self.assertIn("prev_next", self.kv(self.prior("rerun-state").stdout),
                      "前の Step 7 の結果が無い（印を付ける条件の前提が立っていない）")
        before = len(self.events())
        self.publish(BASE_PAYLOAD, "code-review:self-review",
                     env=self._env(CLAUDE_PLUGIN_ROOT="/nonexistent"))
        self.assertEqual(len(self.events()), before, "publish が失敗していない（テストが空振りする）")
        self.assertNotIn("reported", self.fixbase(), "失敗した publish が印を付けた")

    def test_pr_review_carries_no_rerun_and_does_not_mark(self):
        self.fix_round(edit="v1")
        self.touch_triage()
        p = dict(BASE_PAYLOAD, rerun={"schema": 1, "reruns": 9})
        got = self.publish_payload("code-review:review", p)
        self.assertNotIn("rerun", got)
        self.assertNotIn("reported", self.fixbase())

    def embed_transcript(self, args: str) -> dict[str, str]:
        """呼び出しの申告（Skill の args）を持つ transcript を置き、それを引く env を返す."""
        home = self.root / "tmp" / "home"
        slug = "".join(c if c.isalnum() else "-" for c in str(self.root))
        d = home / ".claude" / "projects" / slug
        d.mkdir(parents=True, exist_ok=True)
        entries = [
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Skill",
                                                           "input": {"skill": "code-review:self-review",
                                                                     "args": args}}]}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {
                "command": 'bash "$R/scripts/review-timing.sh" start'}}]}},
        ]
        (d / "s1.jsonl").write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")
        return self._env(HOME=str(home))

    def test_embed_carries_no_rerun_and_keeps_the_previous_step7(self):
        """`--embed` の回は Step 7 を通らないので載せず、前の Step 7 の結果は次の回へ残す."""
        a = self.fix_round(edit="v1")
        self.since_triage(a["fix_base"])
        r = self.publish(BASE_PAYLOAD, "code-review:self-review", env=self.embed_transcript("--embed"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("rerun", self.last_payload())
        self.assertNotIn("reported", self.fixbase())
        # 申告が無い回は従来どおり載せて印を付ける（transcript を引けた回の対照）
        self.touch_triage()
        r = self.publish(BASE_PAYLOAD, "code-review:self-review", env=self.embed_transcript("--focus x"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("prev_fix", self.last_payload()["rerun"])
        self.assertEqual(self.fixbase()["reported"], "1")

    def test_incomplete_state_carries_no_rerun(self):
        """rerun-state の値が 1 つでも欠けた回（旧版の prior-fixes.sh など）は `rerun` を載せない.

        今の prior-fixes.sh は 3 つを必ず出すので、複製したプラグインの prior-fixes.sh を stub に差し替えて流す.
        """
        copy = self.root / "tmp" / "plugin"
        shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
        stub = copy / "scripts" / "prior-fixes.sh"
        for state in ("max_reruns=1\nat_cap=0", "reruns=0\nat_cap=0", "reruns=0\nmax_reruns=1",
                      "reruns=0\nmax_reruns=1\nat_cap=2"):
            with self.subTest(state=state):
                stub.write_text('[ "$1" = rerun-state ] && printf "%%s\\n" "%s"\nexit 0\n'
                                % state.replace("\n", '" "'), encoding="utf-8")
                self.touch_triage()
                r = subprocess.run(["bash", str(copy / "scripts" / "publish-review-event.sh"),
                                    "--plugin", "code-review:self-review",
                                    "--payload", json.dumps(BASE_PAYLOAD, ensure_ascii=False)],
                                   cwd=self.root, capture_output=True, text=True,
                                   env=self._env(CLAUDE_PLUGIN_ROOT=str(copy)), timeout=120)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertNotIn("Traceback", r.stderr)
                self.assertNotIn("rerun", self.last_payload())

    def test_caller_value_is_discarded_and_no_gap(self):
        self.touch_triage()
        p = dict(BASE_PAYLOAD, rerun={"schema": 1, "reruns": 9, "max_reruns": 9, "at_cap": True})
        got = self.publish_payload(payload=p)
        self.assertEqual(got["rerun"]["reruns"], 0)
        self.assertFalse([g for g in got.get("measurement_gaps", []) if "rerun" in g])


class UnreviewedFixGuardTest(FixBaseFixture):
    """hooks/scripts/unreviewed-fix-guard.sh（PreToolUse: git push / #637）.

    push-check の記録を使うので、土台は FixBaseFixture と同じ（hook_harness の TempGitRepo では記録の置き場が揃わない）。
    **黙る条件を厚く** — PreToolUse の暴発は Bash の呼び出しすべてに及ぶ。
    """

    GUARD = PLUGIN / "hooks" / "scripts" / "unreviewed-fix-guard.sh"

    def hook(self, command: str = "git push", tool: str = "Bash", cwd: str | None = None,
             raw: str | None = None) -> subprocess.CompletedProcess[str]:
        payload = {"tool_name": tool, "tool_input": {"command": command}}
        if cwd is not None:
            payload["cwd"] = cwd
        r = subprocess.run(["bash", str(self.GUARD)], cwd=self.root,
                           input=raw if raw is not None else json.dumps(payload, ensure_ascii=False),
                           capture_output=True, text=True, timeout=60,
                           # 書き込み先を決める変数は継承させない（docs/testing-pitfalls.md ⑤）
                           env=self._env(CLAUDE_PLUGIN_ROOT=str(PLUGIN), CLAUDE_PROJECT_DIR=str(self.root)))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Unexpected", r.stderr)
        return r

    def denied(self, r: subprocess.CompletedProcess[str]) -> str:
        out = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual((out["hookEventName"], out["permissionDecision"]), ("PreToolUse", "deny"))
        return out["permissionDecisionReason"]

    def test_denies_the_first_push_of_an_unreviewed_fix(self):
        a = self.fix_round()
        reason = self.denied(self.hook())
        self.assertIn(f"--since={a['fix_base']}", reason)
        self.assertIn("1 ファイル・1 行", reason)
        # 見直すかの基準（#824）
        self.assertIn("利用者に聞かずに直した中身で決める", reason)
        self.assertRegex(reason, r"コードの分岐・入出力か、Claude が従う手順書[^。]*見直してから push")
        self.assertRegex(reason, r"テスト・コメント・説明の文書・言い回し・等価な書き換えだけなら、見直さずに")
        self.assertIn("PR を作る前の報告に残す", reason)
        # 同じ作業ツリーの 2 回目は通す
        self.assertEqual(self.hook().stdout.strip(), "")

    def test_matches_push_with_git_options(self):
        for cmd in ("git -C . push origin HEAD", "cd . && git push -u origin b", "git --no-pager push",
                    # 後ろのコマンドや前のコマンドの -n / -d を push の --dry-run / --delete と取り違えない
                    "git push -u origin HEAD 2>&1 | tail -n 20", "git log -n 3 && git push",
                    "git branch -d old && git push -u origin HEAD",
                    "timeout 120 git push", "env X=1 git push", "/usr/bin/git push"):
            with self.subTest(cmd=cmd):
                self.fix_round(edit=cmd)
                self.denied(self.hook(cmd))

    def test_silent_for_commands_that_are_not_push(self):
        self.fix_round()
        for cmd in ("git status", "git commit -m 'git push later'", 'echo "git push"',
                    "git pushx", "legit push", "git log --grep push", "",
                    # 文字列や heredoc でシェルに渡す push は止めない（README の既知の限界 / #647）
                    'bash -c "git push"', "sh -c 'git push'", 'eval "git push"', "bash <<'EOF'\ngit push\nEOF"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.hook(cmd).stdout.strip(), "")

    def test_mention_without_quotes_neither_denies_nor_spends_the_block(self):
        # 引数として書いた push で止めると、blocked= を使い切って本物の push が素通りする（#647）
        self.fix_round()
        for cmd in ("echo git push", "rg git push", "gh pr create --title git push"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.hook(cmd).stdout.strip(), "")
        self.denied(self.hook())

    def test_hooks_json_condition_matches_prefixed_push(self):
        # `if:` の照合は Claude Code の中にあるので、`*` の一致だけを近似し、期待値は実機で確かめた形に合わせる（#647）。
        # Claude Code は `$()` を含むコマンドなら合わなくても起動する。それを落とすのは hook の中の判定
        data = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        conds = [h["if"] for g in data["hooks"]["PreToolUse"] for h in g["hooks"]
                 if any("unreviewed-fix-guard.sh" in a for a in h["args"])]
        self.assertEqual(len(conds), 1)
        m = re.fullmatch(r"Bash\((.*)\)", conds[0])
        self.assertIsNotNone(m)
        for cmd in ("git push", "timeout 120 git push", "cd /a && git push", "env X=1 git push",
                    "/usr/bin/git push", "git -C /a push origin main"):
            with self.subTest(cmd=cmd):
                self.assertTrue(fnmatch.fnmatchcase(cmd, m.group(1)))
        for cmd in ("git status", "git log --oneline -1", "ls", "grep -rn push ."):
            with self.subTest(cmd=cmd):
                self.assertFalse(fnmatch.fnmatchcase(cmd, m.group(1)))

    def test_heredoc_body_mentioning_push_neither_denies_nor_spends_the_block(self):
        # 本文に push と書いたコミット・PR 作成を push とみなすと、blocked= を使い切って本物の push が素通りする
        self.fix_round()
        push = "git " + "push"
        for cmd in (f"git commit -m \"$(cat <<'EOF'\nfix: 見直していない修正の {push} を止める\nEOF\n)\"",
                    f"gh pr create --body \"$(cat <<EOF\n手順: {push} origin b\nEOF\n)\""):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.hook(cmd).stdout.strip(), "")
        self.denied(self.hook())

    def test_silent_when_quotes_are_unbalanced(self):
        self.fix_round()
        self.assertEqual(self.hook("git " + "push 'origin").stdout.strip(), "")

    def test_silent_for_dry_run_and_delete(self):
        self.fix_round()
        for cmd in ("git push --dry-run", "git push -n origin b", "git push --delete origin b",
                    "git push origin -d b"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.hook(cmd).stdout.strip(), "")

    def test_silent_for_other_tools_and_bad_input(self):
        self.fix_round()
        self.assertEqual(self.hook(tool="Edit").stdout.strip(), "")
        self.assertEqual(self.hook(raw="not json").stdout.strip(), "")

    def test_silent_without_a_record_or_after_review(self):
        self.assertEqual(self.hook().stdout.strip(), "")
        a = self.fix_round()
        self.prior("review-started", args=("--since", a["fix_base"]))
        self.assertEqual(self.hook().stdout.strip(), "")

    def test_silent_when_next_is_stop(self):
        self.stopped_round()
        self.assertEqual(self.hook().stdout.strip(), "")

    def test_reads_the_record_of_the_tree_being_pushed(self):
        # git -C / cd で別の作業ツリーへ push する回は、hook の cwd ではなく push 先の記録を引く
        self.fix_round()
        other = Path(self._cfg_tmp.name) / "other"
        other.mkdir()
        subprocess.run(["git", "init", "-q", str(other)], check=True, capture_output=True,
                       env=self._env())
        for cmd in (f"git -C {other} push", f"cd {other} && git push"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.hook(cmd).stdout.strip(), "")
        self.denied(self.hook())

    def test_silent_outside_git_and_uses_payload_cwd(self):
        self.fix_round()
        outside = Path(self._cfg_tmp.name) / "plain"
        outside.mkdir()
        self.assertEqual(self.hook(cwd=str(outside)).stdout.strip(), "")
        self.denied(self.hook(cwd=str(self.root)))



class PushTargetTest(unittest.TestCase):
    """hooks/scripts/push-target.py（push の判定と push する作業ツリー / #637）.

    hook を通さず CLI を直接叩く。**push でない形を厚く**（見逃しは止まらないだけだが、誤検出は blocked= を使い切る）.
    """

    SCRIPT = PLUGIN / "hooks" / "scripts" / "push-target.py"
    PUSH = "git " + "push"

    def target(self, command: str, cwd: str = "/w") -> str | None:
        r = subprocess.run([sys.executable, str(self.SCRIPT), cwd], input=command,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout.strip()
        if not out:
            return None
        kind, _, path = out.partition("\t")
        self.assertEqual(kind, "push")
        return path

    def test_finds_push_behind_wrappers_comments_and_continuations(self):
        p = self.PUSH
        for cmd in (p, f"# 枝を送る\n{p} -u origin HEAD", f"git log --format=%h#%s -1 && {p}",
                    f"timeout 120 {p} origin HEAD", f"if {p} origin HEAD; then echo ok; fi",
                    f"for b in a c; do {p} origin $b; done", f"{{ {p}; }}", f"env FOO=1 {p}",
                    f"! {p}", f"/usr/bin/{p}", f"git --no-pager push", f"git -c a.b=c push",
                    f"{p} -u origin HEAD 2>&1 | tail -n 20", f"git log -n 3 && {p}",
                    f"git branch -d old && {p}", f"grep x <<<\"word\"\n{p}",
                    f"git commit -m \"$(cat <<'EOF'\nfix: a \\\nEOF\n)\" && {p}",
                    f"X=1 {p}", f'X="a b" {p}', f"echo origin | xargs -n1 {p}", f"nice -n 10 {p}", f"command {p}",
                    f"eval {p}", f"/usr/bin/env X=1 {p}", f"if ! {p}; then echo ng; fi",
                    f"2>/dev/null {p}", f"> log {p}", f"&>log {p}", f"2>&1 {p}", f"a[0]=1 {p}",
                    f"PATH=$(pwd)/bin:$PATH {p}", f"timeout ${{T}}s {p}", f"GIT_SSH_COMMAND=ssh\\ -i\\ k {p}",
                    f"$SUDO {p}", f'"$T" 5 {p}', f"op run -- {p}", f"git submodule foreach {p}"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.target(cmd), "/w")

    def test_silent_for_commands_that_are_not_push(self):
        p = self.PUSH
        for cmd in ("git status", f"git commit -m '{p} later'", f'echo "{p}"', "git pushx", "legit push",
                    "git log --grep push", f"echo {p}", f"rg {p}", f"X=1 echo {p}", f">log echo {p}", f"timeout 5 echo {p}", f"/bin/echo {p}", f"git log | xargs grep {p}", f"gh pr create --title {p}",
                    "", f"{p} --dry-run", f"{p} -n origin b", f"{p} --delete origin b",
                    f"{p} origin -d b", f"{p} origin HEAD \\\n  --dry-run", f"{p} 'origin",
                    f"git commit -m \"$(cat <<'EOF'\nfix: {p} を止める\nEOF\n)\"",
                    f"gh pr create --body \"$(cat <<EOF\n手順: {p} origin b\nEOF\n)\"",
                    f"cat <<\\EOF > f\n{p}\nEOF", f"{p} -nv", f"{p} origin :old",
                    f'cd "$WT" && {p}', f'git -C "$(pwd)" push',
                    # 区切りが無いので後ろの語は cd の余分な引数で、push は走らない
                    f"cd /a {p}"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.target(cmd))

    def test_resolves_the_tree_from_cd_and_dash_c(self):
        p = self.PUSH
        self.assertEqual(self.target(f"git -C /tmp \\\n  push"), "/tmp")
        self.assertEqual(self.target(f"cd a && cd b && {p}"), "/w/a/b")
        self.assertEqual(self.target(f"cd /a && git -C sub push"), "/a/sub")
        self.assertEqual(self.target(f"(cd /a && make) ; {p}"), "/w")
        self.assertEqual(self.target(f"cd ~/repo && {p}"), str(Path.home() / "repo"))
        self.assertEqual(self.target(f'cd "/repo/b c" && {p}'), "/repo/b c")
        self.assertEqual(self.target(f"git -C '/repo/b' push origin main"), "/repo/b")
        self.assertEqual(self.target(f"cd /repo/b 2>/dev/null && {p}"), "/repo/b")
        self.assertEqual(self.target(f"cd -- /repo/b && {p}"), "/repo/b")
        self.assertEqual(self.target(f"pushd /repo/b && {p}"), "/repo/b")
        self.assertEqual(self.target(f"cd -P /repo/b && {p}"), "/repo/b")
        self.assertEqual(self.target(f"cd -L -- /repo/b && {p}"), "/repo/b")
        self.assertIsNone(self.target(f"cd - && {p}"))
        self.assertEqual(self.target(f"(cd - && make); {p}"), "/w")

    def test_ansi_quotes_and_heredoc_closed_with_a_parenthesis(self):
        """`$'…'` の `\\'` と、`$( )` の中の `EOF)"` を、閉じていない引用と読まない（GitHub issue #791）."""
        p = self.PUSH
        self.assertEqual(self.target(f"git commit -m $'it\\'s' && {p}"), "/w")
        self.assertEqual(self.target(f"git commit -m \"$(cat <<'EOF'\nfix: it's\nEOF)\" && {p}"), "/w")
        self.assertIsNone(self.target(f"git -C $'/a' push"))
        # `$( )` の外の heredoc では、`EOF)` は本文
        self.assertIsNone(self.target(f"cat <<EOF > f\nEOF)\n{p}\nEOF"))

    def test_shift_and_quoted_markers_are_not_heredocs(self):
        """引用・コメント・算術式の中の `<<` に続く行を、heredoc の本文と読まない（GitHub issue #791）."""
        p = self.PUSH
        for first in ('echo "a << b"', "git add -A # see <<EOF", "x=$((1 << N))", "((x <<= n))", 'echo "$((1 << N))"',
                      "sed -i '' 's/<<EOF/x/' f", "cat <<EOF-X\nit's\nEOF-X", "cat <<'E O F'\nit's\nE O F",
                      "cat <<A <<B\none\nA\nit's\nB"):
            with self.subTest(first=first):
                self.assertEqual(self.target(f"{first}\n{p}"), "/w")
        for cmd in (f"cat <<A <<B\nx\nA\n{p}\nB", f"echo $(date) > f; cat <<EOF > g\nEOF) note\n{p}\nEOF"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.target(cmd))

    def test_heredoc_terminator_ignores_trailing_whitespace_of_the_word(self):
        """改行が CRLF のコマンドと、区切りの語の端に空白がある形でも、本文の終わりを見つける（GitHub issue #791）."""
        p = self.PUSH
        self.assertEqual(self.target(f'cat <<"EOF"\r\nit\'s\r\nEOF\r\n{p}'), "/w")
        self.assertEqual(self.target(f"cat <<'EOF '\nit's\nEOF \n{p}"), "/w")
        self.assertIsNone(self.target(f'cat <<"EOF"\r\n{p}\r\nEOF\r\n'))

    def test_quotes_nested_in_a_substitution(self):
        """`"$( … "…" … )"` の中の引用は、外側の引用を閉じない（GitHub issue #791）."""
        p = self.PUSH
        for first in ('git commit -m "$(printf "%s" "it\'s")"', 'x="$(a "$(b "c\'d")")"', 'x="$( (a "it\'s") )"',
                      'x="$(a # it\'s\n)"', "x=\"$(cat <<'EOF'\n(a))\nit's\nEOF\n)\"", "x=\"$(a $'it\\'s')\""):
            with self.subTest(first=first):
                self.assertEqual(self.target(f"{first} && {p}"), "/w")
        self.assertIsNone(self.target(f'x="$(a && {p}'))

    def test_popd_returns_to_the_directory_before_pushd(self):
        p = self.PUSH
        self.assertEqual(self.target(f"pushd /b && make; popd && {p}"), "/w")
        self.assertEqual(self.target(f"pushd /b; pushd c; popd; {p}"), "/b")
        self.assertEqual(self.target(f"pushd /b; (popd; ls); {p}"), "/b")
        for cmd in (f"popd; {p}", f"pushd; {p}", f"pushd /b; popd +1; {p}"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.target(cmd))

    def test_absolute_move_decides_the_tree_again(self):
        """移動先が分からなくなっても、絶対パスか `~` で移れば決まる（GitHub issue #791）."""
        p = self.PUSH
        for cmd in (f"cd - && cd /b && {p}", f"popd; cd /b && {p}", f"pushd; cd /b; {p}", "cd -; git -C /b push",
                    f'cd "$X" && cd /b && {p}', 'git -C "$X" -C /b push'):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.target(cmd), "/b")
        self.assertEqual(self.target(f"cd - && cd ~/r && {p}"), str(Path.home() / "r"))
        self.assertIsNone(self.target(f"cd /b && cd - && cd sub && {p}"))

    def test_cd_behind_reserved_words(self):
        p = self.PUSH
        for cmd in (f"if cd /b; then {p}; fi", f"if true; then cd /b && {p}; fi", f"for d in a; do cd /b; {p}; done",
                    f"command cd /b && {p}", f"builtin cd /b && {p}", f"if ! cd /b; then exit; fi; {p}"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.target(cmd), "/b")
        self.assertIsNone(self.target(f'for d in a b; do cd "$d" && {p}; done'))
        self.assertEqual(self.target(f"echo cd /b; {p}"), "/w")

    def test_heredoc_body_is_skipped_until_its_terminator(self):
        # 本文の 2 行目以降の push も拾わない（終わりの行を「区切りと違う行」と取り違えると 1 行目で抜ける）
        self.assertIsNone(self.target(f"cat <<EOF > f\nmemo\n{self.PUSH}\nEOF"))

    def test_backslash_escapes_follow_bash(self):
        p = self.PUSH
        # `\git` は bash では git（エイリアスを避ける書き方）。外した文字を落とすと push を見逃す
        self.assertEqual(self.target(f"\\{p} origin HEAD"), "/w")
        # 末尾の `\` は続きが無いので文字のまま残す（次の文字を読みに行って落ちない）
        self.assertEqual(self.target(f"{p} \\"), "/w")
        # `'…'` の中の `\` は文字のまま（`\'` で引用が閉じる）。`"…"` の中の `\"` は引用を閉じない
        self.assertEqual(self.target(f"echo 'a\\' && {p}"), "/w")
        self.assertEqual(self.target(f'echo "say \\"hi\\"" && {p}'), "/w")
        # `"…"` の中の偶数個の `\` は互いを外すだけなので、直後の `"` は引用を閉じる（直前の 1 個だけを見ると後ろの push を見逃す）
        self.assertEqual(self.target(f'echo "C:\\\\" && {p}'), "/w")
        self.assertEqual(self.target(f'echo "a\\\\\\"b" && {p}'), "/w")
        # `"…"` が閉じないまま終わる形（末尾が `\` の回を含む）は push と見なさない
        for cmd in (f'{p} "origin', f'{p} "origin\\'):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.target(cmd))

    def test_comment_at_the_start_or_after_a_separator_hides_push(self):
        p = self.PUSH
        for cmd in (f"# {p}", f"echo a # {p}", f"true;# {p}"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.target(cmd))

    def test_unresolvable_tree_stays_unresolved_through_later_cd(self):
        # 解けなかった cd の後の cd も起点が無いので解けない（相対パスを None に継ぎ足して落ちない）
        p = self.PUSH
        for cmd in (f'cd "$WT" && cd sub && {p}', f'cd "$WT" && git -C sub push'):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.target(cmd))

    def test_falls_back_to_the_process_cwd_without_a_cwd_argument(self):
        # hook の cwd が空か渡されない回は、スクリプトを起動した作業ディレクトリを push 先にする
        with tempfile.TemporaryDirectory() as d:
            here = os.path.realpath(d)
            for argv in ([], [""]):
                with self.subTest(argv=argv):
                    r = subprocess.run([sys.executable, str(self.SCRIPT), *argv], input=self.PUSH,
                                       capture_output=True, text=True, timeout=30, cwd=here)
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.assertEqual(r.stdout.strip(), "push\t" + here)


class PushTargetHeredocWordTest(unittest.TestCase):
    """`<<` の後ろの語の読み取りで、同じコマンドの push を見落とさない."""

    SCRIPT, PUSH, target = PushTargetTest.SCRIPT, PushTargetTest.PUSH, PushTargetTest.target

    def test_a_heredoc_word_at_the_very_end_does_not_hide_the_push(self):
        # 本文の無い heredoc を bash は警告だけで実行するので、前の push は走る
        for cmd in (f"{self.PUSH}; cat <<EOF", f"{self.PUSH} && cat <<-EOF"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.target(cmd), "/w")

    def test_a_shift_by_a_number_does_not_swallow_the_next_line(self):
        for first in ("echo $[1<<2]", "a[1<<2]=x"):
            with self.subTest(first=first):
                self.assertEqual(self.target(f"{first}\n{self.PUSH}"), "/w")


class PushTargetScopeTest(unittest.TestCase):
    SCRIPT = PushTargetTest.SCRIPT

    def found(self, command: str, sub: str) -> str:
        r = subprocess.run([sys.executable, str(self.SCRIPT), "/w", sub], input=command,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout.strip()

    def test_a_heredoc_closed_by_the_parenthesis_of_an_unquoted_substitution(self):
        self.assertEqual(self.found(f"x=$(cat <<EOF\nbody\nEOF) && {PushTargetTest.PUSH}", "push"), "push\t/w")

    def test_an_exported_git_dir_lasts_until_it_is_unset(self):
        commit = "git " + "commit -m x"
        self.assertEqual(self.found(f"export GIT_DIR=/x; ls; {commit}", "commit"), "", "別の repo へのコミットかもしれない")
        self.assertEqual(self.found(f"export GIT_DIR=/x; unset GIT_DIR; {commit}", "commit"), "commit\t/w")


class FixCarriedCliTest(FixBaseFixture):
    def test_a_git_failure_prints_no_verdict(self):
        """`carried=no` を出すと、呼び出し側が見直していない修正の push を通す."""
        r = subprocess.run([sys.executable, str(PLUGIN / "scripts/lib/fix_carried.py"), *["0" * 40] * 5],
                           cwd=self.root, capture_output=True, text=True, env=self._env(), timeout=60)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("CalledProcessError", r.stderr, "git まで届かずに終わった")
        self.assertEqual(r.stdout, "")

    def tree(self, **files: str) -> str:
        """`src/` の中身を `files` だけにした tree の ID."""
        shutil.rmtree(self.root / "src", ignore_errors=True)
        for name, body in files.items():
            self.write(f"src/{name}.ts", body)
        self.git("add", "-A")
        return subprocess.run(["git", "write-tree"], cwd=self.root, check=True, capture_output=True, text=True,
                              env=self._env()).stdout.strip()

    def verdict(self, *args: str) -> str:
        r = subprocess.run([sys.executable, str(PLUGIN / "scripts/lib/fix_carried.py"), *args], cwd=self.root,
                           capture_output=True, text=True, env=self._env(), timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def test_a_merged_fix_is_not_carried_by_a_later_change_to_the_same_file(self):
        main, fixed = self.tree(a="l1\n"), self.tree(a="l1\nFIX\n")
        new_main, now = self.tree(a="l1\nFIX\nMAIN\n"), self.tree(a="l1\nFIX\nMAIN\nNEXT\n")
        self.assertEqual(self.verdict("--same-name", main, fixed, now, main, new_main), "carried=no")
        self.assertEqual(self.verdict("--same-name", main, fixed, now, main, main), "carried=yes")

    def test_one_of_two_fixed_files_is_enough_to_carry_the_fix(self):
        main, fixed = self.tree(a="l1\n", b="l1\n"), self.tree(a="l1\nFIXA\n", b="l1\nFIXB\n")
        for name, now in (("rewritten", self.tree(a="l1\nREWRITTEN\n", b="l1\n")),
                          ("moved", self.tree(a="l1\n", b="l1\n", moved="FIXA\n"))):
            with self.subTest(name):
                self.assertEqual(self.verdict("--same-name", main, fixed, now, main, main), "carried=yes")
        self.assertEqual(self.verdict("--same-name", main, fixed, main, main, main), "carried=no")

    def test_a_fix_already_in_the_base_is_not_reviewed_even_with_other_own_lines(self):
        fork, prev, fixed = self.tree(a="l1\n"), self.tree(a="l1\nOWN\n"), self.tree(a="l1\nOWN\nFIX\n")
        for base, want in ((self.tree(a="l1\nFIX\n"), "no"), (self.tree(a="l1\nBASE\n"), "yes")):
            with self.subTest(want):
                self.assertEqual(self.verdict("--reviewed", prev, fixed, fixed, prev, fixed, base, fork, ""),
                                 "reviewed=" + want)
        fork, fixed = self.tree(a="old\n"), self.tree(a="new\n")    # 差分の起点の中身が、修正で足した行とちょうど同じ回
        self.assertEqual(self.verdict("--reviewed", fork, fixed, fixed, fork, fixed, fixed, fork, ""), "reviewed=no")


if __name__ == "__main__":
    unittest.main()

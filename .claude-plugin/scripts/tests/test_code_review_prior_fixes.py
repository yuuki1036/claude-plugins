#!/usr/bin/env python3
"""前回の指摘への修正の記録と照合（`code-review/scripts/prior-fixes.sh`）の回帰テスト（GitHub issue #298）.

self-review を「前回以降」に絞ると、前回の指摘を受けて入れた修正が検証済みに入り、どのレビューにも
見られなかった。Step 7 で直した指摘を記録し、次の self-review の Step 1 が今回の diff と照合する。
記録はセッションをまたいで読むので作業ツリーで鍵を作り、publish が消す。

実行:
  python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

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

    def fix_round(self, since: str = "", effort: str = "medium", edit: str = "fixed") -> dict[str, str]:
        """before-fix → 直す（1 ファイル書き換え）→ after-fix を 1 回分回す."""
        r = self.prior("before-fix", args=("--since", since) if since else ())
        self.assertEqual(r.returncode, 0, r.stderr)
        before = self.kv(r.stdout)
        self.write("src/a.ts", edit + "\n")
        r = self.prior("after-fix", args=("--effort", effort))
        self.assertEqual(r.returncode, 0, r.stderr)
        after = self.kv(r.stdout)
        after["_before"] = before["fix_base"]
        after["_before_reruns"] = before["reruns"]
        after["_raw"] = r.stdout
        return after


class FixBaseTest(FixBaseFixture):
    """Step 7 が直した行（レビューを通していない行）と、回し直しの上限（GitHub issue #446）.

    指摘を直すたびに回し直し、回すたびに新しい指摘を直して 11 回続いた。直す前の作業ツリーを記録し、
    `--since` でその修正を確かめる回し直しだけを数え、effort の上限で `next=stop` を出す。
    """

    def test_after_fix_lists_the_lines_changed_since_before_fix(self):
        self.write("src/a.ts", "one\n")
        a = self.fix_round(edit="one\ntwo")
        self.assertEqual((a["changed_files"], a["changed_lines"]), ("1", "1"))
        self.assertIn("1\t0\tsrc/a.ts", a["_raw"].splitlines())
        self.assertEqual(a["fix_base"], a["_before"])

    def test_a_first_review_may_be_rerun_once_at_medium(self):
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

    def test_the_limit_follows_effort(self):
        for effort, limit in (("low", "0"), ("medium", "1"), ("high", "2"), ("xhigh", "3"), ("max", "3"),
                              ("", "1"), ("unknown", "1")):
            with self.subTest(effort=effort):
                self.prior("before-fix")
                self.write("src/a.ts", effort + "-x\n")
                r = self.prior("after-fix", args=("--effort", effort) if effort else ())
                self.assertEqual(self.kv(r.stdout)["max_reruns"], limit)

    def test_low_effort_stops_after_the_first_review(self):
        self.assertEqual(self.fix_round(effort="low")["next"], "stop")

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
        r = self.prior("after-fix", args=("--effort=medium",))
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

    def test_high_effort_stops_at_its_limit(self):
        first = self.fix_round(effort="high", edit="v1")
        second = self.fix_round(since=first["fix_base"], effort="high", edit="v2")
        self.assertEqual(second["next"], "rerun")
        third = self.fix_round(since=second["fix_base"], effort="high", edit="v3")
        self.assertEqual((third["reruns"], third["next"]), ("2", "stop"))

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
        for args in (("--since",), ("--effort",), ("--bogus",)):
            with self.subTest(args=args):
                self.assertEqual(self.prior("before-fix", args=args).returncode, 2)



class PushCheckTest(FixBaseFixture):
    """直した修正を見直さないまま push したら 1 回止める（GitHub issue #637）.

    Step 7 で直した約 130 行を見直さずに push し、外部のレビューの指摘 2 件がどちらもその行から出た。
    止めるのは `next=rerun` で、見直しが始まっておらず、記録の後に作業ツリーが変わっている回だけ。
    """

    def check(self) -> dict[str, str]:
        r = self.prior("push-check")
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.kv(r.stdout)

    def fixbase_path(self) -> Path:
        return Path(subprocess.run(
            ["bash", "-c", '. "$1/scripts/lib/review-paths.sh"; review_paths_init ""; review_path fixbase',
             "_", str(PLUGIN)], cwd=self.root, capture_output=True, text=True, env=self._env()).stdout.strip())

    def fixbase(self) -> dict[str, str]:
        try:
            return self.kv(self.fixbase_path().read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}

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
        for effort, edit, want in (("medium", "v1", "rerun"), ("low", "v2", "stop")):
            with self.subTest(effort=effort):
                self.fix_round(effort=effort, edit=edit)
                self.assertEqual(self.fixbase()["next"], want)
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
        self.assertEqual(set(self.fixbase()), {"tree", "reruns"})
        self.assertEqual(self.fixbase()["reruns"], "1")

    def test_silent_without_a_record(self):
        self.assertEqual(self.check(), {"push_check": "pass", "reason": "no-record"})

    def test_silent_at_the_rerun_limit(self):
        self.fix_round(effort="low")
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
        # 同じ作業ツリーの 2 回目は通す
        self.assertEqual(self.hook().stdout.strip(), "")

    def test_matches_push_with_git_options(self):
        for cmd in ("git -C . push origin HEAD", "cd . && git push -u origin b", "git --no-pager push",
                    # 後ろのコマンドや前のコマンドの -n / -d を push の --dry-run / --delete と取り違えない
                    "git push -u origin HEAD 2>&1 | tail -n 20", "git log -n 3 && git push",
                    "git branch -d old && git push -u origin HEAD"):
            with self.subTest(cmd=cmd):
                self.fix_round(edit=cmd)
                self.denied(self.hook(cmd))

    def test_silent_for_commands_that_are_not_push(self):
        self.fix_round()
        for cmd in ("git status", "git commit -m 'git push later'", 'echo "git push"',
                    "git pushx", "legit push", "git log --grep push", ""):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.hook(cmd).stdout.strip(), "")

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
        self.fix_round(effort="low")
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
                    f"git commit -m \"$(cat <<'EOF'\nfix: a \\\nEOF\n)\" && {p}"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.target(cmd), "/w")

    def test_silent_for_commands_that_are_not_push(self):
        p = self.PUSH
        for cmd in ("git status", f"git commit -m '{p} later'", f'echo "{p}"', "git pushx", "legit push",
                    "git log --grep push", "", f"{p} --dry-run", f"{p} -n origin b", f"{p} --delete origin b",
                    f"{p} origin -d b", f"{p} origin HEAD \\\n  --dry-run", f"{p} 'origin",
                    f"git commit -m \"$(cat <<'EOF'\nfix: {p} を止める\nEOF\n)\"",
                    f"gh pr create --body \"$(cat <<EOF\n手順: {p} origin b\nEOF\n)\"",
                    f"cat <<\\EOF > f\n{p}\nEOF", f"{p} -nv", f"{p} origin :old",
                    f'cd "$WT" && {p}', f'git -C "$(pwd)" push'):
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

if __name__ == "__main__":
    unittest.main()

"""mutation-nightly-report.py — nightly の起票判定と本文（GitHub issue #288）.

予算や上限で打ち切った変異は、生存が無ければ success で終わって起票されず、翌晩の範囲からも外れて
検証されないまま消えていた。**黙る条件を厚く見る**: 起票しない回は stdout が空で本文も書かない。
"""

from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / ".claude-plugin" / "scripts" / "mutation-nightly-report.py"

FULL = {"schema": 1, "generated": 16, "executed": 16, "killed": 16, "survived": 0, "invalid": 0,
        "timeout": 0, "unexecuted_max": 0, "unexecuted_budget": 0, "aborted": False}


class MutationNightlyReportTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        (self.d / "mutation.log").write_text("\n".join("line %d" % i for i in range(60)) + "\n",
                                             encoding="utf-8")

    def run_report(self, outcome: str, summary: dict | str | None, state: dict | None = None,
                   lost: bool = False, held: bool = False) -> tuple[str, str | None]:
        """(stdout のタイトル, 本文 or None)."""
        s = self.d / "s.json"
        if isinstance(summary, dict):
            s.write_text(json.dumps(summary), encoding="utf-8")
        elif isinstance(summary, str):
            s.write_text(summary, encoding="utf-8")
        out = self.d / "body.md"
        out.unlink(missing_ok=True)   # 同じテストで 2 回呼ぶとき、前の本文を「書いた」と読まない
        extra = []
        if state is not None:
            (self.d / "state.json").write_text(json.dumps(state), encoding="utf-8")
            extra += ["--state", str(self.d / "state.json")]
        if lost:
            extra.append("--state-lost")
        if held:
            extra.append("--state-held")
        res = subprocess.run(
            [sys.executable, str(SCRIPT), "--outcome", outcome, "--summary", str(s),
             "--log", str(self.d / "mutation.log"), "--base", "abc1234", "--head", "def5678",
             "--run-url", "https://example.invalid/run/1", "--out", str(out), *extra],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.strip(), (out.read_text(encoding="utf-8") if out.exists() else None)

    # --- 黙る ---
    def test_a_full_success_is_silent(self):
        title, body = self.run_report("success", FULL)
        self.assertEqual(title, "")
        self.assertIsNone(body)

    def test_zero_mutants_is_silent(self):
        title, body = self.run_report("success", dict(FULL, generated=0, executed=0, killed=0))
        self.assertEqual((title, body), ("", None))

    # --- 打ち切り（#288 の本題）---
    def test_a_budget_cut_on_success_is_reported(self):
        """10-03 の形: 36 個中 26 個で予算切れ・生存 0 ＝ success だが 10 個が検証されずに消える."""
        title, body = self.run_report("success", dict(FULL, generated=36, executed=26, killed=26,
                                                      unexecuted_budget=10))
        self.assertEqual(title, "[mutation-nightly] 検証しきれなかった変異がある")
        self.assertIn("生成 36 個のうち実行 26 個。**予算で未実行 10 / 上限で未実行 0**", body)
        self.assertIn("abc1234..def5678", body)
        self.assertNotIn("生存した変異がある", body)

    def test_a_single_unexecuted_mutant_is_enough(self):
        """境界: 1 個でも起票する（0 との比較を緩める変異を殺す）."""
        for key in ("unexecuted_budget", "unexecuted_max"):
            with self.subTest(key):
                title, _ = self.run_report("success", dict(FULL, **{key: 1}))
                self.assertEqual(title, "[mutation-nightly] 検証しきれなかった変異がある")

    def test_survivors_and_a_cut_share_one_body(self):
        """09-30 の形: 生存 3・予算で未実行 37・上限で未実行 8 → タイトルは生存、本文に両方."""
        title, body = self.run_report("failure", dict(FULL, generated=68, executed=23, survived=3,
                                                      killed=20, unexecuted_budget=37,
                                                      unexecuted_max=8))
        self.assertEqual(title, "[mutation-nightly] 生存した変異がある")
        self.assertIn("## 生存した変異がある", body)
        self.assertIn("**予算で未実行 37 / 上限で未実行 8**", body)

    # --- step の失敗（従来の起票）---
    def test_a_failure_without_a_summary_is_reported_as_not_run(self):
        """テストが最初から赤（exit 2）だと集計は書かれない。生存の見出しで出すと実態と食い違う。
        集計が無いことは騒がない（落ちた回は無くて当然）."""
        title, body = self.run_report("failure", None)
        self.assertEqual(title, "[mutation-nightly] 変異テストを回せなかった")
        self.assertIn("## 変異テストを回せなかった", body)
        self.assertNotIn("生存した変異がある", body)
        self.assertNotIn("集計を読めなかった", body)
        self.assertNotIn("検証しきれなかった", body)

    def test_a_failure_without_survivors_is_not_reported_as_survivors(self):
        """中断（外部編集）は集計を書いて exit 1 になる。生存 0 なら生存の見出しにしない."""
        title, _ = self.run_report("failure", dict(FULL, aborted=True))
        self.assertEqual(title, "[mutation-nightly] 変異テストが途中で中断した")
        title, _ = self.run_report("failure", dict(FULL, survived=1, killed=15))
        self.assertEqual(title, "[mutation-nightly] 生存した変異がある")

    # --- 集計が読めない（判定できないことを黙らせない）---
    def test_success_without_a_summary_is_reported(self):
        title, body = self.run_report("success", None)
        self.assertEqual(title, "[mutation-nightly] 検証しきれなかった変異がある")
        self.assertIn("集計を読めなかった", body)

    def test_a_broken_summary_is_not_read_as_zero(self):
        for name, summary in (("not-json", "{"), ("not-object", "[]"),
                              ("string-count", json.dumps(dict(FULL, unexecuted_budget="3"))),
                              ("negative", json.dumps(dict(FULL, unexecuted_max=-1))),
                              ("bool", json.dumps(dict(FULL, unexecuted_budget=True)))):
            with self.subTest(name):
                title, body = self.run_report("success", summary)
                self.assertNotEqual(title, "", "壊れた集計を「未実行 0」と読んで黙っている")
                self.assertIn("集計を読めなかった", body)

    # --- 持ち越しの状態がある晩（#288 の D）---
    @staticmethod
    def state(days_ago: float, remaining: int = 5) -> dict:
        since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days_ago)
        return {"schema": 1, "base": "0123456789abcdef", "done": [], "remaining": remaining,
                "since": since.strftime("%Y-%m-%dT%H:%M:%SZ")}

    def test_a_cut_that_is_carried_over_is_silent(self):
        """持ち越しがあれば打ち切った変異は翌晩に回る。毎晩起票すると騒音になる."""
        cut = dict(FULL, generated=36, executed=26, killed=26, unexecuted_budget=10)
        self.assertEqual(self.run_report("success", cut, state=self.state(1)), ("", None))
        # 対: 状態が無ければ従来どおり起票する（同じ集計が判定に届いていることを確かめる）
        self.assertNotEqual(self.run_report("success", cut)[0], "")

    def test_a_carry_over_that_does_not_clear_for_a_week_is_reported(self):
        title, body = self.run_report("success", FULL, state=self.state(7.01))
        self.assertEqual(title, "[mutation-nightly] 検証しきれなかった変異がある")
        self.assertIn("## 持ち越しが 7 日以上解消していない", body)
        self.assertIn("残り 5 個", body)
        self.assertIn("0123456789ab", body)

    def test_a_single_carried_mutant_is_enough_to_be_stale(self):
        self.assertNotEqual(self.run_report("success", FULL, state=self.state(8, remaining=1))[0], "")

    def test_build_is_silent_by_default_for_a_clean_night(self):
        """呼び出し側が state_lost を渡さないときは「失っていない」と読む（既定値）."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("mutation_nightly_report", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertIsNone(mod.build("success", FULL, "", "a", "b", "u"))
        self.assertIsNone(mod.build("success", FULL, "", "a", "b", "u", state=self.state(1)))

    def test_six_days_of_carry_over_is_still_silent(self):
        self.assertEqual(self.run_report("success", FULL, state=self.state(6.9)), ("", None))

    def test_an_old_state_without_anything_left_is_silent(self):
        self.assertEqual(self.run_report("success", FULL, state=self.state(30, remaining=0)), ("", None))

    def test_a_lost_state_is_reported(self):
        title, body = self.run_report("success", FULL, state=self.state(0), lost=True)
        self.assertEqual(title, "[mutation-nightly] 持ち越しの状態を読めなかった")
        title, _ = self.run_report("success", dict(FULL, unexecuted_budget=2), lost=True)
        self.assertEqual(title, "[mutation-nightly] 検証しきれなかった変異がある")
        self.assertIn("## 持ち越しの状態を失った", body)
        self.assertEqual(self.run_report("success", FULL, state=self.state(0)), ("", None))

    def test_a_held_state_says_the_carry_over_resumes(self):
        """API の失敗で読めなかった晩は前の状態を残している。「回らない」と書くと原因の切り分けを誤らせる."""
        title, body = self.run_report("success", FULL, lost=True, held=True)
        self.assertEqual(title, "[mutation-nightly] 持ち越しの状態を読めなかった")
        self.assertIn("## 持ち越しの状態を読めなかった", body)
        self.assertIn("再開する", body)
        self.assertNotIn("回らない", body)
        _, body = self.run_report("success", FULL, state=self.state(0), lost=True)
        self.assertIn("回らない", body)

    def test_a_naive_since_is_read_as_utc(self):
        state = self.state(8)
        state["since"] = state["since"].rstrip("Z")
        self.assertNotEqual(self.run_report("success", FULL, state=state)[0], "")

    def test_an_unreadable_state_falls_back_to_reporting_the_cut(self):
        """状態を読めない晩は持ち越しを当てにしない（従来どおり打ち切りを起票する）."""
        cut = dict(FULL, unexecuted_budget=3)
        (self.d / "state.json").write_text("{", encoding="utf-8")
        s = self.d / "s.json"
        s.write_text(json.dumps(cut), encoding="utf-8")
        res = subprocess.run([sys.executable, str(SCRIPT), "--outcome", "success", "--summary", str(s),
                              "--log", str(self.d / "mutation.log"), "--base", "a", "--head", "b",
                              "--run-url", "u", "--out", str(self.d / "body.md"), "--state",
                              str(self.d / "state.json")], capture_output=True, text=True, timeout=30)
        self.assertEqual(res.stdout.strip(), "[mutation-nightly] 検証しきれなかった変異がある")

    # --- 本文 ---
    def test_the_body_carries_the_log_tail(self):
        _, body = self.run_report("failure", None)
        self.assertIn("line 59", body)
        self.assertIn("line 20", body)
        self.assertNotIn("line 19\n", body, "ログの末尾 40 行より前まで貼っている")
        self.assertIn("https://example.invalid/run/1", body)

    def write_log(self, lines: list[str]) -> None:
        (self.d / "mutation.log").write_text("\n".join(lines) + "\n", encoding="utf-8")

    @staticmethod
    def survivors_log(n: int, killed: int = 36, pad: int = 0) -> list[str]:
        """mutation-test.py の出力の形: 進捗 → 集計行 → 生存の一覧（1 件 3 行）."""
        out = ["  [%d/60] killed    a.py:%d — x" % (i, i) for i in range(1, 61)]
        out += ["", "殺した %d / 生存 %d / 構文エラーで対象外 0" % (killed, n), "生存率 40%", "",
                "生存した変異（テストがこの変更を検知しない）:"]
        for i in range(1, n + 1):
            out += ["  a.py:%d  or を and に" % i, "    - x or y" + "z" * pad, "    + x and y"]
        return out

    def test_every_survivor_reaches_the_body_past_the_tail(self):
        """#311 の形: 生存 24 件 = 72 行。末尾 40 行だけだと先頭の 11 件が本文に出なかった."""
        self.write_log(self.survivors_log(24))
        _, body = self.run_report("failure", dict(FULL, generated=60, executed=60, killed=36, survived=24))
        self.assertIn("殺した 36 / 生存 24", body)
        for i in (1, 24):
            self.assertIn("  a.py:%d  or を and に\n" % i, body)
        self.assertNotIn("[60/60]", body, "集計行より前の進捗まで貼っている")
        self.assertNotIn("ここで切った", body)

    def test_a_summary_inside_the_tail_keeps_the_tail(self):
        """集計行が末尾 40 行の内側にあるときは、その手前の行を削らない（起点は前にしか動かさない）."""
        lines = ["line %d" % i for i in range(60)]
        lines[55] = "殺した 3 / 生存 0 / 構文エラーで対象外 0"
        self.write_log(lines)
        _, body = self.run_report("failure", None)
        self.assertIn("line 20\n", body)
        self.assertNotIn("line 19\n", body)

    def test_an_oversized_list_is_cut_with_a_note(self):
        """生存が数百件の晩でも本文が 65536 文字（issue 本文・コメントの上限）を超えて起票ごと失敗しない.
        切ったことは本文に書く（黙って欠けると #311 と同じく、載っている分だけ直して閉じられる）."""
        self.write_log(self.survivors_log(2000, pad=40))
        _, body = self.run_report("failure", dict(FULL, survived=2000))
        self.assertLessEqual(len(body), 65536)
        self.assertIn("殺した 36 / 生存 2000", body)
        self.assertIn("  a.py:1  or を and に\n", body)
        self.assertRegex(body, r"（ここで切った。残り \d+ 行は run のログで見る）")
        self.assertNotIn("  a.py:2000  or を and に", body)

    def test_the_char_limit_boundary(self):
        """上限ちょうどは切らず、1 文字超えたら最後の 1 行を切って「残り 1 行」と書く."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("mutation_nightly_report", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        head = "殺した 0 / 生存 1 / 構文エラーで対象外 0"
        rest = mod.LOG_MAX_CHARS - (len(head) + 1)
        lines = [head] + ["x" * 99] * (rest // 100)
        last = rest % 100 - 1 if rest % 100 else 99
        if not rest % 100:
            lines.pop()
        lines.append("y" * last)
        self.assertEqual(sum(len(line) + 1 for line in lines), mod.LOG_MAX_CHARS)
        self.write_log(lines)
        self.assertEqual(mod.log_tail(str(self.d / "mutation.log")), "\n".join(lines))
        self.write_log(lines[:-1] + ["y" * (last + 1)])
        got = mod.log_tail(str(self.d / "mutation.log")).splitlines()
        self.assertEqual(got[:-1], lines[:-1])
        self.assertEqual(got[-1], "（ここで切った。残り 1 行は run のログで見る）")

    def test_every_argument_is_required(self):
        """1 つでも欠けたら argparse で止める（`None` のまま進むと本文に `None` が入るか例外で死ぬ）."""
        args = {"--outcome": "success", "--summary": "s.json", "--log": "mutation.log",
                "--base": "a", "--head": "b", "--run-url": "u", "--out": "body.md"}
        for drop in args:
            with self.subTest(drop):
                argv = [x for k, v in args.items() if k != drop for x in (k, v)]
                res = subprocess.run([sys.executable, str(SCRIPT), *argv], cwd=self.d,
                                     capture_output=True, text=True, timeout=30)
                self.assertEqual(res.returncode, 2, res.stderr)
                self.assertIn(drop, res.stderr)

    def test_a_missing_log_is_named(self):
        (self.d / "mutation.log").unlink()
        _, body = self.run_report("failure", None)
        self.assertIn("(ログを取得できなかった)", body)


class ShardedNightTest(unittest.TestCase):
    """変異を分担して回した晩（GitHub issue #803）."""

    setUp = MutationNightlyReportTest.setUp
    write_log = MutationNightlyReportTest.write_log
    survivors_log = staticmethod(MutationNightlyReportTest.survivors_log)

    def report(self, summary: dict, logs: list[str], *extra: str) -> str:
        """タイトル + 本文."""
        (self.d / "s.json").write_text(json.dumps(summary), encoding="utf-8")
        out = self.d / "body.md"
        res = subprocess.run(
            [sys.executable, str(SCRIPT), "--outcome", "failure", "--summary", str(self.d / "s.json"),
             "--log", *logs, "--base", "abc1234", "--head", "def5678", "--run-url", "u", "--out", str(out),
             *extra], capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout + out.read_text(encoding="utf-8")

    def shard_logs(self, n: int, pad: int = 0) -> list[str]:
        paths = []
        for i in range(1, 4):
            self.write_log([line.replace("a.py", "s%d.py" % i) for line in self.survivors_log(n, pad=pad)])
            paths.append(str((self.d / "mutation.log").rename(self.d / ("%d.log" % i))))
        return paths

    def test_the_survivors_of_every_shard_reach_the_body(self):
        body = self.report(dict(FULL, survived=72), self.shard_logs(24))
        for i in (1, 2, 3):
            self.assertIn("==== %d/3 台目\n" % i, body)
            self.assertIn("  s%d.py:1  or を and に\n" % i, body)
            self.assertIn("  s%d.py:24  or を and に\n" % i, body)

    def test_oversized_logs_share_the_limit(self):
        body = self.report(dict(FULL, survived=6000), self.shard_logs(2000, pad=40))
        self.assertLessEqual(len(body), 65536)
        for i in (1, 2, 3):
            self.assertIn("  s%d.py:1  or を and に\n" % i, body)

    def test_a_missing_shard_is_named(self):
        logs = self.shard_logs(1)[:2] + [str(self.d / "none.log")]
        body = self.report(dict(FULL, survived=2, aborted=True, shards=3, missing_shards=1), logs)
        self.assertIn("3 台のうち 1 台の結果が無い", body)
        self.assertIn("==== 3/3 台目\n(ログを取得できなかった)", body)
        self.assertIn("生存した変異がある", body)

    def test_a_missing_shard_without_survivors_is_not_a_night_that_did_not_run(self):
        """残りの台の分で状態は進んでいるので、「回せなかった」「前の晩のまま」と書かない."""
        body = self.report(dict(FULL, survived=0, aborted=True, shards=3, missing_shards=1), self.shard_logs(1))
        self.assertTrue(body.startswith("[mutation-nightly] 一部の台の結果が無い\n"), body[:200])
        self.assertNotIn("回せなかった", body)
        self.assertNotIn("前の晩のまま残る", body)

    def test_an_aborted_shard_without_survivors_is_not_a_night_that_did_not_run(self):
        body = self.report(dict(FULL, survived=0, aborted=True, shards=3, missing_shards=0), self.shard_logs(1))
        self.assertTrue(body.startswith("[mutation-nightly] 変異テストが途中で中断した\n"), body[:200])
        self.assertNotIn("回せなかった", body)

    def test_room_left_by_short_logs_goes_to_the_long_one(self):
        """生存が 1 台に偏った晩に、全体の上限に余裕があるのに一覧が切れないように."""
        logs = self.shard_logs(1)
        lines = ["殺した 0 / 生存 700"] + ["生存-%04d %s" % (i, "x" * 60) for i in range(700)]
        Path(logs[1]).write_text("\n".join(lines) + "\n", encoding="utf-8")
        body = self.report(dict(FULL, survived=700, shards=3, missing_shards=0), logs)
        self.assertIn("生存-0699", body)
        self.assertNotIn("ここで切った", body)

    def test_the_fate_of_the_unrun_mutants_follows_the_state(self):
        """手動起動の晩は持ち越さない。そこで「翌晩に持ち越す」と書くと、誰も回し直さないまま消える."""
        (self.d / "st.json").write_text(json.dumps(
            {"schema": 1, "base": "B", "done": [], "since": "2099-01-01T00:00:00Z", "remaining": 3}), encoding="utf-8")
        logs = self.shard_logs(1)
        fates = ("翌晩に持ち越す", "そこから再開する", "翌晩以降に回る保証は無い")
        missing = dict(FULL, survived=0, aborted=True, shards=3, missing_shards=1)
        aborted = dict(missing, missing_shards=0)
        cut = dict(FULL, survived=1, unexecuted_budget=5)
        for summary, extra, want in ((missing, ("--state", str(self.d / "st.json")), 0),
                                     (missing, ("--state-held",), 1), (missing, (), 2),
                                     (aborted, ("--state", str(self.d / "st.json")), 0), (aborted, (), 2),
                                     (cut, ("--state-held",), 1), (cut, (), 2)):
            with self.subTest(extra=extra, want=want):
                body = self.report(summary, logs, *extra)
                self.assertEqual([f in body for f in fates], [i == want for i in range(3)])


class WorkflowWiringTest(unittest.TestCase):
    """ワークフローが集計を書かせ、report が成功の回にも走ること（配線の確認）."""

    WF = REPO / ".github" / "workflows" / "mutation-nightly.yml"

    def test_the_test_step_writes_the_summary_the_report_reads(self):
        text = self.WF.read_text(encoding="utf-8")
        self.assertIn("--summary-json mutation-summary.json", text)
        self.assertIn("--summary mutation-summary.json", text)

    def test_the_report_step_is_not_limited_to_failures(self):
        """`if: failure()` のままだと打ち切った success の回で report が走らない."""
        text = self.WF.read_text(encoding="utf-8")
        report = text[text.index("- name: report"):]
        cond = next(l for l in report.splitlines() if l.strip().startswith("if:"))
        self.assertNotIn("failure()", cond)
        self.assertIn("!cancelled()", cond)
        self.assertIn('--outcome "${MUT_OUTCOME:-failure}"', report)
        self.assertIn('--log "${logs[@]}"', report)
        self.assertIn('logs+=("mutation-shards/mutation-shard-$i/mutation.log")', report)


if __name__ == "__main__":
    unittest.main()

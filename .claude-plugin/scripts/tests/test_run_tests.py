#!/usr/bin/env python3
"""`run-tests.py`（回帰テストの起動口 + 残留プロセスの回収）のテスト（GitHub issue #140）.

**測るのは「テストが緑でも外に副作用が残る」型を検出できるか**。実測の事故は
テスト全件 green のまま 12 本のプロセスが 4 時間回り続けたもので、**テストの成否では
検出できない**（発覚はユーザーの体感だった）。ここでは意図的に孫を置き去りにする
偽テストを走らせ、①検出して報告するか ②回収するか ③**緑判定を変えないか**を見る。

対象は実物をコピーしたもの（`ROOT` はスクリプト自身の位置から決まる）。
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / ".claude-plugin" / "scripts" / "run-tests.py"

PASSING = """import unittest


class T(unittest.TestCase):
    def test_ok(self):
        self.assertTrue(True)
"""

FAILING = """import unittest


class T(unittest.TestCase):
    def test_ng(self):
        self.fail('わざと失敗')
"""

#: 孫を置き去りにする偽テスト（無限ループ化した被験スクリプトの代役）。
#: **待たずに終わる**ので、テスト自体は緑のまま孫だけが残る
LEAKING = """import os
import subprocess
import time
import unittest

MARKER = os.path.join(os.path.dirname(__file__), "leaked.pid")


class T(unittest.TestCase):
    def test_spawns_and_walks_away(self):
        # **stdout/stderr は切っておく**: 孫がパイプを掴んだままだと、回収されない回に
        # 呼び出し側の capture が EOF 待ちで止まり、「検出できなかった」ではなく
        # 「ハングした」になって観測できない（変異テストが 4 件 TIMEOUT で表れた）
        subprocess.Popen(["bash", "-c",
                          'echo $$ > "%s"; while :; do sleep 1; done' % MARKER],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            if os.path.exists(MARKER):
                break
            time.sleep(0.05)
        self.assertTrue(os.path.exists(MARKER), "前提: 孫が起動して pid を書く")
"""


#: **SIGTERM を無視する**孫（回収に SIGKILL が要る回。実運用の残留はこちら側が普通で、
#: bash の `while :; do sleep N; done` も前景の sleep が終わるまで TERM を保留する）
LEAKING_STUBBORN = LEAKING.replace('echo $$ > "%s";', 'trap "" TERM; echo $$ > "%s";')

#: 孫を残したまま**長く走り続ける**偽テスト（上位層から殺される回の再現用）
LEAKING_SLOW = LEAKING.replace(
    '        self.assertTrue(os.path.exists(MARKER), "前提: 孫が起動して pid を書く")',
    '        self.assertTrue(os.path.exists(MARKER), "前提: 孫が起動して pid を書く")\n'
    '        time.sleep(60)   # ここで上位層に殺される')

#: 上の 2 つの組み合わせ（TERM を無視する孫を残したまま長く走る）。回収が SIGKILL まで
#: 上げないと孫が残るので、回収の途中で抜けたかどうかが孫の生死に出る
LEAKING_SLOW_STUBBORN = LEAKING_SLOW.replace('echo $$ > "%s";', 'trap "" TERM; echo $$ > "%s";')

#: 孫が**親の stdout/stderr をそのまま継承する**偽テスト（現実の残留はこちら）
LEAKING_INHERIT = LEAKING.replace(
    """,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)""", ")")


class RunTestsBase(unittest.TestCase):
    """使い捨てリポジトリに `run-tests.py` の実物を置く fixture（テストは持たない）."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)
        self.scripts = self.root / ".claude-plugin" / "scripts"
        self.tests = self.scripts / "tests"
        self.tests.mkdir(parents=True)
        shutil.copy2(SCRIPT, self.scripts / "run-tests.py")
        # `run-tests.py` は起動口で git hook 由来の env を落とすのに `git_env` を読む
        shutil.copy2(SCRIPT.parent / "tests" / "git_env.py", self.tests / "git_env.py")
        self.marker = self.tests / "leaked.pid"
        self.addCleanup(self.kill_leftovers)

    def kill_leftovers(self) -> None:
        """**テストが失敗した回でも孫を残さない**（このテスト自身が事故の再現なので）."""
        if not self.marker.exists():
            return
        try:
            pid = int(self.marker.read_text().strip())
        except (ValueError, OSError):
            return
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    def write_test(self, body: str, name: str = "test_stub.py") -> None:
        (self.tests / name).write_text(body, encoding="utf-8")

    def run_wrapper(self, env: dict[str, str] | None = None, args: tuple[str, ...] = ()
                    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(self.scripts / "run-tests.py"), *args],
                              capture_output=True, text=True, timeout=120,
                              cwd=str(self.root), env=env or dict(os.environ))

    def alive(self, pid: int) -> bool:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True

    def running_test_pids(self, parent: int) -> list[int]:
        """`run-tests.py`（pid `parent`）が起動した unittest プロセスの pid.

        **コマンドラインで引かない**: unittest は `-s .claude-plugin/scripts/tests` と相対パスで
        起動されるので、使い捨てリポジトリの絶対パスで `pgrep -f` すると孫（marker の絶対パスを
        持つ）しか当たらず、テスト本体の生死を見ないまま通っていた。
        """
        out = subprocess.run(["pgrep", "-P", str(parent)], capture_output=True, text=True)
        return [int(x) for x in out.stdout.split() if x.isdigit()]

    def leaked_pid_is_alive(self) -> bool:
        pid = int(self.marker.read_text().strip())
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        # ゾンビは死んでいる（PID 1 がすぐ wait しないコンテナでは、SIGKILL 後もしばらく残る）
        stat = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)],
                              capture_output=True, text=True).stdout.strip()
        return not stat.startswith("Z")


class RunTestsTest(RunTestsBase):
    """既定の起動（並列）での契約. 1 プロセスの経路は `SingleProcessTest`."""

    # ---- 終了コードは素通し（緑判定を変えない） -----------------------------
    def test_passing_tests_exit_0(self):
        self.write_test(PASSING)
        res = self.run_wrapper()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_collecting_nothing_never_looks_green(self):
        """1 件も収集されなかったら 5（測れていない）を返す（GitHub issue #176）.

        machine-layer は 5 を「判定不能」として扱う契約。**この終了コードは Python の版に
        依存してはいけない** — unittest 自身が no-tests で 5 を返すのは 3.12 以降で、
        それ以前は 0 なので、版差に任せると古い開発機だけ収集ゼロが緑に見える。
        """
        res = self.run_wrapper()          # tests/ に test_*.py を 1 つも置かない
        self.assertEqual(res.returncode, 5, res.stdout + res.stderr)
        self.assertIn("1 件も収集されなかった", res.stderr,
                      "「測れていない」を黙って返している（通知が出る条件が死んでいる）")

    def test_failing_tests_keep_their_exit_code(self):
        self.write_test(FAILING)
        res = self.run_wrapper()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("わざと失敗", res.stderr)

    def test_a_clean_run_says_nothing_about_processes(self):
        self.write_test(PASSING)
        res = self.run_wrapper()
        self.assertNotIn("残っている", res.stderr, "残留が無い回は黙る")
        self.assertNotIn("skip", res.stderr)

    # ---- 残留の検出と回収 ---------------------------------------------------
    def test_a_leaked_grandchild_is_reported_and_reaped(self):
        self.write_test(LEAKING)
        res = self.run_wrapper()
        self.assertTrue(self.marker.exists(), "前提: 孫が起動している")
        self.assertIn("残っている", res.stderr, "テストは緑なので、ここでしか気づけない")
        self.assertNotIn("回収できなかった", res.stderr, "回収できたのに誤報している")
        self.assertFalse(self.leaked_pid_is_alive(), "残留プロセスを回収していない")

    def test_a_grandchild_that_needs_sigkill_is_not_reported_as_unreapable(self):
        """**SIGKILL で落とせたものを「回収できなかった」と言わない**（GitHub issue #140 / M1）.

        送出の成否と生死は別物。再確認せずに「手動で kill しろ」と出すと、
        本当に落とせなかった回（権限不足・D state）と区別できず、
        唯一のエスカレーション経路がノイズになる。
        """
        self.write_test(LEAKING_STUBBORN)
        res = self.run_wrapper()
        self.assertIn("残っている", res.stderr, "前提: 残留として検出できている")
        self.assertNotIn("回収できなかった", res.stderr,
                         "SIGKILL で落とせたものを誤報している")
        self.assertFalse(self.leaked_pid_is_alive(), "SIGKILL まで上げても残っている")

    def test_a_leak_does_not_turn_a_green_run_red(self):
        """残留は「テストの失敗」ではなく後始末の漏れ（ここで赤にすると commit が止まる）."""
        self.write_test(LEAKING)
        res = self.run_wrapper()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_being_killed_from_above_still_reaps_the_test_group(self):
        """**自分が上位層に殺される回**でも、テスト木を残さない（GitHub issue #140 / C1）.

        `mutation-test.py` は timeout でプロセスグループごと回収する。テストを別**セッション**に
        置くとその killpg が届かず、こちらが即死してテスト木が孤児になる
        （実測: 孫 3 本が ppid=1 で 2 時間残っていた）。グループだけ分けて同一セッションに
        留まり、シグナルを受けたら**自分のグループを回収してから死ぬ**ことを固定する。
        """
        self.write_test(LEAKING_SLOW)
        with subprocess.Popen([sys.executable, str(self.scripts / "run-tests.py")],
                              cwd=str(self.root), stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as proc:
            self.addCleanup(proc.kill)
            for _ in range(200):
                if self.marker.exists():
                    break
                time.sleep(0.05)
            self.assertTrue(self.marker.exists(), "前提: 孫が起動している")
            child = self.running_test_pids(proc.pid)
            self.assertTrue(child, "前提: テスト本体が走っている")
            os.kill(proc.pid, signal.SIGTERM)
            proc.wait(timeout=30)
        time.sleep(1)
        self.assertFalse(self.leaked_pid_is_alive(), "孫を置き去りにしている")
        for pid in child:
            self.assertFalse(self.alive(pid), "テスト本体 %d が走り続けている" % pid)

    def test_being_killed_after_the_caller_died_still_reaps_the_test_group(self):
        """**stderr の読み手が先に死んだ回**でも、テスト木を残さない.

        machine-layer は `OUT="$(run-tests.py 2>&1)"` で呼ぶ。上位層（self-review の
        `run-oracles.sh` の timeout）がグループごと TERM すると bash が先に死に、stderr の
        パイプに読み手がいなくなる。回収の前に出す警告が BrokenPipeError で抜けると、
        テストに TERM すら届かない（実測: 機械層を 300 秒で打ち切った回に unittest が ppid=1 で残った）。
        上の DEVNULL のテストはこの経路を通らない。
        """
        self.write_test(LEAKING_SLOW_STUBBORN)
        r, w = os.pipe()
        with subprocess.Popen([sys.executable, str(self.scripts / "run-tests.py")],
                              cwd=str(self.root), stdout=w, stderr=w) as proc:
            os.close(w)
            self.addCleanup(proc.kill)
            for _ in range(200):
                if self.marker.exists():
                    break
                time.sleep(0.05)
            self.assertTrue(self.marker.exists(), "前提: 孫が起動している")
            child = self.running_test_pids(proc.pid)
            self.assertTrue(child, "前提: テスト本体が走っている")
            for pid in child:
                self.addCleanup(lambda p=pid: self.alive(p) and os.kill(p, signal.SIGKILL))
            os.close(r)   # 呼び出し側の bash が先に死んだ状態
            os.kill(proc.pid, signal.SIGTERM)
            proc.wait(timeout=30)
        time.sleep(1)
        self.assertFalse(self.leaked_pid_is_alive(), "TERM を無視する孫に SIGKILL が届いていない")
        for pid in child:
            self.assertFalse(self.alive(pid), "テスト本体 %d が走り続けている" % pid)

    def test_a_leak_holding_the_output_pipe_does_not_hang_the_caller(self):
        """呼び出し側は `OUT="$(run-tests.py 2>&1)"` で使う（#140 / C2）.

        子の stdio をそのまま継承させると、残留した孫がパイプの write 端を握り続け、
        こちらが終了してもコマンド置換が EOF を待って**無言でハングする**（＝`git commit`
        が固まる）。回収できない状況（`pgrep` 不在）でも返ることを固定する。
        """
        bash = shutil.which("bash")
        self.assertIsNotNone(bash)
        no_pgrep = self.root / "no-pgrep"
        no_pgrep.mkdir()
        (no_pgrep / "bash").symlink_to(bash)
        self.write_test(LEAKING_INHERIT)
        res = self.run_wrapper(env={**os.environ, "PATH": str(no_pgrep)})   # timeout=120
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("skip", res.stderr, "前提: 回収できない状況を作れている")
        self.assertTrue(self.marker.exists(), "前提: 孫が残っている")
        self.assertTrue(self.leaked_pid_is_alive(), "前提: 回収されずに生きている")

    def test_without_pgrep_detection_is_skipped_not_silently_passed(self):
        """`pgrep` が引けない環境では**判定を skip したと言う**（黙って緑にしない）."""
        empty_bin = self.root / "empty-bin"
        empty_bin.mkdir()
        self.write_test(PASSING)
        res = self.run_wrapper(env={**os.environ, "PATH": str(empty_bin)})
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("skip", res.stderr)


#: 相手のモジュールが同時に走っていないと通らない偽テスト（`{me}` と `{peer}` を埋める）。
#: 所要の差で並列を見ると、CPU が混んだ回に落ちる。互いの印を待ち合わせれば決定的に分かる
RENDEZVOUS = """import os
import time
import unittest

HERE = os.path.dirname(__file__)


class T(unittest.TestCase):
    def test_meet(self):
        open(os.path.join(HERE, "{me}.here"), "w").close()
        for _ in range(600):
            if os.path.exists(os.path.join(HERE, "{peer}.here")):
                return
            time.sleep(0.05)
        self.fail("{peer} が同時に走っていない")
"""


class ParallelTest(RunTestsBase):
    """並列の経路（単位の作り方・出力・1 プロセスへの戻り方）."""

    def jobs_env(self, jobs: int) -> dict[str, str]:
        return {**os.environ, "RUN_TESTS_JOBS": str(jobs)}

    def plan(self, threshold: int) -> list[list]:
        """`plan_units` を別プロセスで呼ぶ（test モジュールの import でこのプロセスの sys.modules を汚さない）."""
        code = ("import importlib.util, json, sys; from pathlib import Path; "
                "spec = importlib.util.spec_from_file_location('rt', sys.argv[1]); "
                "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); "
                "print(json.dumps(m.plan_units(Path(sys.argv[2]), int(sys.argv[3]))))")
        res = subprocess.run([sys.executable, "-c", code, str(self.scripts / "run-tests.py"),
                              str(self.tests), str(threshold)],
                             capture_output=True, text=True, timeout=60, cwd=str(self.root))
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def test_modules_run_at_the_same_time(self):
        self.write_test(RENDEZVOUS.format(me="a", peer="b"), "test_a.py")
        self.write_test(RENDEZVOUS.format(me="b", peer="a"), "test_b.py")
        res = self.run_wrapper(env=self.jobs_env(2))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("Ran 2 tests in", res.stderr, "単位の件数を合わせて数える")
        self.assertIn("2 並列", res.stderr)

    def test_only_failing_units_are_shown(self):
        self.write_test(PASSING.replace("self.assertTrue(True)",
                                        "print('緑の単位の出力')\n        self.assertTrue(True)"), "test_a.py")
        self.write_test(FAILING, "test_b.py")
        res = self.run_wrapper(env=self.jobs_env(2))
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("わざと失敗", res.stderr)
        self.assertIn("落ちた単位 1: test_b", res.stderr)
        self.assertNotIn("緑の単位の出力", res.stderr, "緑の単位の出力まで流すと失敗が埋もれる")

    def test_a_module_that_fails_to_import_fails_the_run(self):
        self.write_test(PASSING, "test_a.py")
        self.write_test("raise RuntimeError('壊れた import')\n", "test_bad.py")
        res = self.run_wrapper(env=self.jobs_env(2))
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("壊れた import", res.stderr)

    def test_one_job_or_extra_arguments_run_a_single_process(self):
        self.write_test(PASSING)
        for env, args in ((self.jobs_env(1), ()), (self.jobs_env(4), ("-k", "test_ok"))):
            with self.subTest(args=args):
                res = self.run_wrapper(env=env, args=args)
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertIn("Ran 1 test", res.stderr)
                self.assertNotIn("並列", res.stderr)

    def test_a_module_without_tests_is_not_a_unit(self):
        self.write_test(PASSING, "test_a.py")
        self.write_test("import unittest\n", "test_empty.py")
        self.assertEqual(self.plan(100), [["test_a", 1]])

    def test_a_leak_is_reaped_in_a_single_process_too(self):
        self.write_test(LEAKING)
        res = self.run_wrapper(env=self.jobs_env(1))
        self.assertIn("残っている", res.stderr)
        self.assertFalse(self.leaked_pid_is_alive(), "残留プロセスを回収していない")

    def test_a_large_module_is_split_by_class(self):
        self.write_test("import unittest\n\n"
                        "class A(unittest.TestCase):\n    def test_1(self): pass\n    def test_2(self): pass\n\n"
                        "class B(unittest.TestCase):\n    def test_1(self): pass\n\n"
                        "class Base(unittest.TestCase):\n    pass\n", "test_big.py")
        self.write_test(PASSING, "test_small.py")
        self.assertEqual(self.plan(threshold=2),
                         [["test_big.A", 2], ["test_big.B", 1], ["test_small", 1]],
                         "テストの無いクラスは単位にしない。件数の多い順")
        self.assertEqual(self.plan(threshold=3), [["test_big", 3], ["test_small", 1]], "閾値以下は割らない")

    def test_a_split_keeps_every_test_the_module_would_run(self):
        # 別のモジュールから import したクラスも、モジュールを丸ごと回せば走る（loadTestsFromModule と同じ数え方）
        self.write_test("import unittest\n\nclass Shared(unittest.TestCase):\n    def test_s(self): pass\n",
                        "test_lib.py")
        self.write_test("import unittest\nfrom test_lib import Shared\n\n"
                        "class Own(unittest.TestCase):\n    def test_o(self): pass\n", "test_user.py")
        self.assertIn(["test_user.Shared", 1], self.plan(threshold=1))

    def test_a_module_with_load_tests_is_not_split(self):
        self.write_test("import unittest\n\n"
                        "class A(unittest.TestCase):\n    def test_1(self): pass\n\n"
                        "class B(unittest.TestCase):\n    def test_1(self): pass\n\n"
                        "def load_tests(loader, tests, pattern):\n    return tests\n", "test_lt.py")
        self.assertEqual(self.plan(threshold=1), [["test_lt", 2]])

    def test_a_module_without_tests_is_not_a_unit(self):
        self.write_test("X = 1\n", "test_empty.py")
        self.write_test(PASSING, "test_a.py")
        self.assertEqual(self.plan(threshold=100), [["test_a", 1]])


SLOW = """import time, unittest


class T(unittest.TestCase):
    def test_slow(self):
        time.sleep(60)
"""

#: 1 つの単位の中で失敗が先に走る（unittest はメソッド名の辞書順）。単位に `-f` が渡らないと sleep まで回る
FAIL_THEN_SLOW = """import time, unittest


class T(unittest.TestCase):
    def test_a_fail(self):
        self.fail('わざと失敗')

    def test_b_slow(self):
        time.sleep(60)
"""


class CoordinatorTest(RunTestsBase):
    """取りまとめ役を直接起動する形（`mutation-test.py` のフルスイート判定が使う / GitHub issue #318）."""

    def coordinate(self, *args: str) -> subprocess.CompletedProcess[str]:
        return self.run_wrapper(args=("--_coordinator", *args))

    def test_failfast_stops_the_running_units(self):
        self.write_test(FAILING, "test_a.py")
        self.write_test(SLOW, "test_b.py")
        t0 = time.monotonic()
        res = self.coordinate("2", "--failfast")
        self.assertLess(time.monotonic() - t0, 30, "走っている単位を止めていない")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("落ちた単位 1: test_a", res.stdout)
        self.assertIn("最初の失敗で止めた単位 1", res.stdout)

    def test_failfast_does_not_start_the_remaining_units(self):
        self.write_test(FAILING, "test_a.py")
        self.write_test(SLOW, "test_b.py")
        t0 = time.monotonic()
        res = self.coordinate("1", "--failfast")
        self.assertLess(time.monotonic() - t0, 30)
        self.assertIn("最初の失敗で止めた単位 1", res.stdout)

    def test_failfast_stops_inside_a_unit_too(self):
        """クラスごとに割った大きいモジュールも、1 単位の中で最初の失敗で止める（単位に -f を渡す）."""
        self.write_test(FAIL_THEN_SLOW, "test_a.py")
        t0 = time.monotonic()
        res = self.coordinate("1", "--failfast")
        self.assertLess(time.monotonic() - t0, 30, "単位の中で残りのテストを回している")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)

    def test_without_failfast_every_unit_runs(self):
        self.write_test(FAILING, "test_a.py")
        self.write_test(PASSING, "test_b.py")
        res = self.coordinate("1")
        self.assertEqual(res.returncode, 1)
        self.assertIn("Ran 2 tests", res.stdout)
        self.assertNotIn("止めた単位", res.stdout)

    def test_a_green_failfast_run_counts_every_test(self):
        self.write_test(PASSING, "test_a.py")
        self.write_test(PASSING, "test_b.py")
        res = self.coordinate("2", "--failfast")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("Ran 2 tests", res.stdout)

    def test_tests_dir_and_cwd_point_at_another_tree(self):
        other = self.root / "other"
        (other / "t").mkdir(parents=True)
        (other / "t" / "test_cwd.py").write_text(
            "import os, unittest\n\n\nclass T(unittest.TestCase):\n    def test_cwd(self):\n"
            "        with open('cwd.txt', 'w') as f:\n            f.write(os.getcwd())\n", encoding="utf-8")
        res = self.coordinate("2", "--tests-dir", str(other / "t"), "--cwd", str(other))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(Path((other / "cwd.txt").read_text()).resolve(), other.resolve())

    def test_durations_lists_the_seconds_of_every_finished_unit(self):
        """`mutation-test.py` が関連テストの所要を見積もる材料（GitHub issue #803）."""
        self.write_test(PASSING, "test_a.py")
        self.write_test(PASSING, "test_b.py")
        path = self.root / "units.json"
        res = self.coordinate("2", "--durations", str(path))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        got = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(sorted(got), ["test_a", "test_b"])
        self.assertTrue(all(0 < sec < 60 for sec in got.values()), got)

    def test_durations_leave_out_the_units_that_were_stopped(self):
        self.write_test(FAILING, "test_a.py")
        self.write_test(SLOW, "test_b.py")
        path = self.root / "units.json"
        self.coordinate("1", "--failfast", "--durations", str(path))
        self.assertEqual(list(json.loads(path.read_text(encoding="utf-8"))), ["test_a"])

    def test_zero_jobs_uses_the_default(self):
        self.write_test(PASSING)
        res = self.run_wrapper(env={**os.environ, "RUN_TESTS_JOBS": "3"}, args=("--_coordinator", "0"))
        self.assertIn("3 並列", res.stdout)


class ShardTest(RunTestsBase):
    """`--shard <i>/<n>`: CI の複数の実行機で分担する。全部の組を足すと全件になり、重なりも無い."""

    NAMES = ("test_a.py", "test_b.py", "test_c.py")

    def write_marked(self) -> None:
        """走った単位の名前を ran.txt に残すテストを置く."""
        for name in self.NAMES:
            self.write_test("import os, unittest\n\n\nclass T(unittest.TestCase):\n    def test_x(self):\n"
                            "        with open(os.path.join(os.path.dirname(__file__), 'ran.txt'), 'a') as f:\n"
                            "            f.write(__name__ + '\\n')\n", name)

    def ran(self) -> list[str]:
        path = self.tests / "ran.txt"
        names = path.read_text(encoding="utf-8").split() if path.exists() else []
        path.unlink(missing_ok=True)
        return names

    def test_the_shards_cover_every_unit_exactly_once(self):
        self.write_marked()
        seen: list[str] = []
        for shard, count in (("1/2", 2), ("2/2", 1)):
            res = self.run_wrapper(args=("--shard", shard))
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("・%s 組目だけ" % shard, res.stderr)
            names = self.ran()
            self.assertEqual(len(names), count)
            seen += names
        self.assertEqual(sorted(seen), ["test_a", "test_b", "test_c"])

    def test_one_of_one_is_the_whole_suite(self):
        self.write_marked()
        res = self.run_wrapper(args=("--shard", "1/1"))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn("組目だけ", res.stderr)
        self.assertEqual(sorted(self.ran()), ["test_a", "test_b", "test_c"])

    def test_one_job_still_runs_only_its_shard(self):
        self.write_marked()
        env = {**os.environ, "RUN_TESTS_JOBS": "1"}
        self.assertEqual(self.run_wrapper(env, args=("--shard", "2/2")).returncode, 0)
        self.assertEqual(len(self.ran()), 1)

    def test_a_failure_in_the_shard_fails_the_run(self):
        self.write_test(FAILING)
        self.assertEqual(self.run_wrapper(args=("--shard", "1/2")).returncode, 1)

    def test_a_broken_import_fails_every_shard(self):
        """片方の実行機でだけ import に失敗すると並びがずれ、どの組にも入らない単位が出うる."""
        for broken in ("import no_such_module_xyz\n", "def (:\n", "raise RuntimeError('x')\n"):
            with self.subTest(broken):
                self.write_marked()
                self.write_test(broken, "test_broken.py")
                for shard in ("1/2", "2/2"):
                    res = self.run_wrapper(args=("--shard", shard))
                    self.assertEqual(res.returncode, 1, res.stderr)
                    self.assertIn("test_broken を import できず", res.stderr)
                    self.assertIn("落ちた単位 1: test_broken", res.stderr)
                self.assertEqual(sorted(self.ran()), ["test_a", "test_b", "test_c"])

    def test_a_broken_import_is_reported_once_without_shards(self):
        self.write_test("import no_such_module_xyz\n", "test_broken.py")
        res = self.run_wrapper(args=("--shard", "1/1"))
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertNotIn("組の分け方", res.stderr)

    def test_an_empty_shard_never_looks_green(self):
        self.write_test(PASSING)
        self.assertEqual(self.run_wrapper(args=("--shard", "2/2")).returncode, 5)

    def test_a_bad_shard_runs_nothing(self):
        self.write_marked()
        for args in (("--shard", "0/2"), ("--shard", "3/2"), ("--shard", "1"), ("--shard", ""), ("--shard", "1/2x"),
                     ("--shard",), ("--shard=1/2",), ("--shard", "1/2", "-v"), ("-v", "--shard", "1/2")):
            with self.subTest(args):
                res = self.run_wrapper(args=args)
                self.assertEqual(res.returncode, 2, res.stderr)
                self.assertIn("--shard は <i>/<n>", res.stderr)
                self.assertEqual(self.ran(), [])
                if len(args) != 2 or args[0] != "--shard":
                    self.assertIn(" ".join(args), res.stderr)


class ValidateWorkflowTest(unittest.TestCase):
    """validate.yml の分担に抜けがあると、走らないテストがあるまま緑になる."""

    def setUp(self) -> None:
        self.yml = (ROOT / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8")
        found = re.search(r"fromJSON\(github\.event_name == 'pull_request' && '(.*?)' \|\| '(.*?)'\)", self.yml, re.S)
        self.assertIsNotNone(found)
        self.pull_request, self.push = (json.loads(g) for g in found.groups())

    def test_every_runner_covers_the_whole_suite(self):
        for event, jobs in (("pull_request", self.pull_request), ("push", self.push)):
            shards: dict[str, list[str]] = {}
            for job in jobs:
                shards.setdefault(job["runner"], []).append(job["shard"])
            for runner, got in shards.items():
                with self.subTest(event=event, runner=runner):
                    self.assertEqual(sorted(got), ["%d/%d" % (i + 1, len(got)) for i in range(len(got))])
        self.assertEqual({j["runner"] for j in self.pull_request}, {"ubuntu-latest", "macos-26-intel"})
        self.assertEqual({j["runner"] for j in self.push}, {"ubuntu-latest"})
        self.assertIn('run-tests.py --shard "$SHARD"', self.yml)
        self.assertIn("SHARD: ${{ matrix.shard }}", self.yml)

    def test_the_required_check_names_are_kept(self):
        """ルールセットの必須のチェック名。変わると auto-merge がマージしない."""
        self.assertIn("name: validate (${{ matrix.name }})", self.yml)
        self.assertEqual([j["name"] for j in self.pull_request].count("ubuntu-latest"), 1)
        self.assertNotIn("macos-latest", [j["name"] for j in self.pull_request])
        self.assertEqual(self.yml.count("\n    name: validate (macos-latest)\n"), 1)

    def test_the_macos_check_is_red_unless_every_shard_passed(self):
        """飛ばされた必須のチェックは成功扱いになるので、`always()` で必ず走らせて結果を見る."""
        gate = self.yml[self.yml.index("\n  validate-macos:\n"):]
        for needle in ("needs: validate\n", "if: ${{ always() && github.event_name == 'pull_request' }}",
                       "RESULT: ${{ needs.validate.result }}"):
            self.assertIn(needle, gate)
        script = gate[gate.index("run: |\n") + len("run: |\n"):]
        for result, want in (("success", 0), ("failure", 1), ("cancelled", 1), ("skipped", 1), ("", 1)):
            with self.subTest(result):
                res = subprocess.run(["bash", "-e", "-c", script], env={**os.environ, "RESULT": result},
                                     capture_output=True)
                self.assertEqual(res.returncode, want)


class JobsFromEnvTest(unittest.TestCase):
    """並列数の決め方（`RUN_TESTS_JOBS` が正の整数でなければ CPU 数、上限 `MAX_JOBS`）."""

    def setUp(self) -> None:
        spec = importlib.util.spec_from_file_location("_run_tests_under_test", SCRIPT)
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)

    def jobs(self, raw: str, cpus) -> int:
        with mock.patch.dict(os.environ, {"RUN_TESTS_JOBS": raw}), \
                mock.patch.object(self.mod.os, "cpu_count", return_value=cpus):
            return self.mod.jobs_from_env()

    def test_a_positive_value_wins(self):
        self.assertEqual(self.jobs("3", 8), 3)

    def test_zero_falls_back_to_the_cpu_count(self):
        """0 並列では何も回らない。正の整数でない値は未指定と同じに扱う."""
        self.assertEqual(self.jobs("0", 4), 4)

    def test_the_cpu_count_is_capped_and_unknown_is_one(self):
        self.assertEqual(self.jobs("", 4), 4)
        self.assertEqual(self.jobs("", 64), self.mod.MAX_JOBS)
        self.assertEqual(self.jobs("", None), 1)


class ReapTest(unittest.TestCase):
    """`reap` / `sweep` を直接呼ぶ（E2E の `RunTestsTest` では作れない状況を作る）.

    - ゾンビ: 孤児を引き取る PID 1 がすぐ wait しないコンテナでは、死んだ孫がしばらくゾンビで
      残り `pgrep` にも出る（Linux）。E2E はその環境でしか再現しないので、親が wait しないゾンビを作る
    - kill の拒否: root ではどの pid に撃っても拒否されないので、`os.kill` を差し替えて起こす
    """

    def setUp(self) -> None:
        spec = importlib.util.spec_from_file_location("_run_tests_under_test", SCRIPT)
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.mod.GRACE_SEC = 0
        self.mod.KILL_CONFIRM_SEC = 0

    def zombie(self) -> int:
        """親が wait しないゾンビを作る. `list_group` がそれを列挙しない環境では列挙させる.

        macOS の `pgrep` はゾンビを列挙しない（実測: `ps` は `Z` を出すが `pgrep -g` には出ない）.
        そのままではゾンビが最初から居ないことになり, ゾンビを数える分岐を通らない.
        列挙する環境（Linux）では本物の `pgrep` のまま通す.
        """
        pid = os.fork()
        if pid == 0:
            os._exit(0)
        self.addCleanup(os.waitpid, pid, 0)
        for _ in range(100):
            if self.mod._is_zombie(pid):
                break
            time.sleep(0.05)
        else:
            self.fail("前提: 子がゾンビにならない")
        pgid = os.getpgid(0)
        if pid not in (self.mod.list_group(pgid) or []):
            patcher = mock.patch.object(
                self.mod, "list_group", side_effect=lambda g: [pid] if g == pgid else [])
            patcher.start()
            self.addCleanup(patcher.stop)
        return pid

    def test_a_zombie_is_counted_as_reaped(self):
        pid = self.zombie()
        self.assertEqual(self.mod.reap(os.getpgid(0), [pid]), [])

    def test_a_process_we_may_not_kill_is_reported_not_crashed(self):
        """権限が無い相手は **traceback ではなく「回収できなかった」**として報告する（M2）.

        `os.kill` の `PermissionError` を捕まえないと `main` を貫通し、**緑のテストが
        traceback + exit 1** に化ける（「終了コードはテストのものをそのまま返す」契約違反）。
        **本物の pid には撃たない**: 以前は pid 1 を返す `pgrep` の stub で E2E にしていたが、
        root で走らせると PID 1 に SIGTERM / SIGKILL が実際に届き、しかも拒否されないので
        確かめたい経路を通っていなかった。`os.kill` を差し替えて、どのユーザーでも拒否を起こす。
        """
        pid = 4_000_000
        with mock.patch.object(self.mod, "list_group", return_value=[pid]), \
                mock.patch.object(self.mod.os, "kill", side_effect=PermissionError) as kill, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.mod.sweep(os.getpgid(0))
        self.assertIn("回収できなかった: %d（" % pid, err.getvalue(), "落とせなかったものは人に渡す")
        self.assertEqual({c.args[0] for c in kill.call_args_list}, {pid}, "対象外の pid に撃った")

    def test_a_live_process_is_not_a_zombie(self):
        self.assertFalse(self.mod._is_zombie(os.getpid()))

    def test_a_waited_pid_is_not_a_zombie(self):
        pid = os.fork()
        if pid == 0:
            os._exit(0)
        os.waitpid(pid, 0)
        self.assertFalse(self.mod._is_zombie(pid))

    def test_without_ps_a_zombie_is_still_reported(self):
        """`ps` が引けないときは判定できない側に倒す（生き残りとして人に渡す）."""
        pid = self.zombie()
        real_run = subprocess.run

        def run(argv, *a, **kw):
            if argv[0] == "ps":
                raise FileNotFoundError(argv[0])
            return real_run(argv, *a, **kw)

        with mock.patch.object(self.mod.subprocess, "run", side_effect=run):
            self.assertEqual(self.mod.reap(os.getpgid(0), [pid]), [pid])


class RanCountTest(unittest.TestCase):
    """集計行から件数を読む処理（GitHub issue #176）.

    E2E では新しい Python が自前で 5 を返すため**この判定を一度も通らない**ので、
    版差を吸収する当の処理はここで直接表明する（期待値はテスト側で独立に組む）。
    """

    @staticmethod
    def _module():
        spec = importlib.util.spec_from_file_location("_run_tests_under_test", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_reads_the_summary_line(self):
        self.assertEqual(self._module()._ran_count(b"Ran 12 tests in 1.2s\n\nOK\n"), 12)

    def test_a_single_test_uses_the_singular_form(self):
        self.assertEqual(self._module()._ran_count(b"Ran 1 test in 0.1s\n\nOK\n"), 1)

    def test_zero_is_zero(self):
        self.assertEqual(
            self._module()._ran_count(b"Ran 0 tests in 0.000s\n\nNO TESTS RAN\n"), 0)

    def test_a_missing_summary_counts_as_zero(self):
        """集計行が無い（収集前にクラッシュした等）＝走ったと見なさない."""
        self.assertEqual(
            self._module()._ran_count(b"Traceback (most recent call last):\n"), 0)

    # ---- 終了コードの決定（rc と件数の組み合わせ）--------------------------
    def test_green_with_no_tests_becomes_unmeasured(self):
        self.assertEqual(self._module()._exit_code(0, b"Ran 0 tests in 0.0s\n"), 5)

    def test_green_with_tests_stays_green(self):
        self.assertEqual(self._module()._exit_code(0, b"Ran 7 tests in 0.1s\n"), 0)

    def test_a_failure_keeps_its_own_code_even_with_no_tests(self):
        """失敗の rc を 5 に塗り潰さない（直しどころが分からなくなる）."""
        self.assertEqual(self._module()._exit_code(1, b"Ran 0 tests in 0.0s\n"), 1)

    def test_a_failure_with_tests_keeps_its_code(self):
        self.assertEqual(self._module()._exit_code(1, b"Ran 7 tests in 0.1s\n"), 1)


class MutationGuardTest(RunTestsTest):
    """変異テストの実行中は測らない（GitHub issue #154 のセルフレビューで踏んだ誤診）.

    `mutation-test.py` は変異体を**作業ツリーの実ファイルへ in-place で書き込み**、
    1 変異ごとにフルスイートを回してから復元する。つまりファイルはほぼ 100% の時間
    mutant 状態で、その間に別セッションで測った結果は**緑にも赤にも化ける**。

    実測: 48 分の run 中、3 秒間隔 44 サンプルすべてが変異体だった。そこで測った失敗は
    「テスト間の順序干渉」に見え、二分探索に時間を溶かした（フルスイート 6 回 +
    診断ワークフロー 1 本）。`pgrep` 1 回で判別できたものを、確認せずに進んだ結果。
    """

    def write_journal(self, pid: int, path: str = "code-review/scripts/x.sh") -> None:
        (self.root / ".mutation-test-journal.json").write_text(
            json.dumps({"path": path, "mode": 420, "original_b64": "", "pid": pid}),
            encoding="utf-8")

    def test_a_live_mutation_run_blocks_the_suite(self):
        """生存している run の journal があれば走らせない（判定不能で返す）."""
        self.write_test("import unittest\n\n"
                        "class T(unittest.TestCase):\n"
                        "    def test_ok(self):\n        pass\n")
        self.write_journal(os.getpid())          # このテスト自身は生きている
        r = self.run_wrapper()
        self.assertEqual(r.returncode, 2, "判定不能（2）で返していない: %r" % (r,))
        self.assertIn("変異テストの実行中", r.stderr)
        self.assertNotIn("Ran 1 test", r.stderr + r.stdout,
                         "止めると言いながらテストを走らせている")

    def test_the_message_names_the_recovery_path(self):
        """**何をすればよいか**を出す（待つ / クローンで測る / 殺さない）."""
        self.write_test("import unittest\n")
        self.write_journal(os.getpid())
        err = self.run_wrapper().stderr
        self.assertIn("git checkout-index", err, "回避手順が出ていない")
        self.assertIn("Ctrl-C で殺さないこと", err, "復元が飛ぶ注意が出ていない")

    def test_the_message_falls_back_when_the_path_is_missing(self):
        """`path` を持たない journal でもメッセージを出せる（欠測で落とさない）.

        journal は外部が書く JSON なので、フィールドの有無は保証されない。
        ここで例外になると**ガード自体が落ちてテストが素通りする**。
        """
        (self.root / ".mutation-test-journal.json").write_text(
            json.dumps({"pid": os.getpid()}), encoding="utf-8")   # path なし
        self.write_test("import unittest\n")
        r = self.run_wrapper()
        self.assertEqual(r.returncode, 2)
        self.assertIn("変異テストの実行中", r.stderr)
        self.assertIn("?", r.stderr, "path 欠測のフォールバックが出ていない")
        self.assertNotIn("Traceback", r.stderr, "ガードが例外で落ちている")

    def test_a_dead_mutation_run_does_not_block(self):
        """書いた run が既に死んでいれば止めない（変異は復元済み or 次回起動で復旧）.

        止めると**永久にテストが走らなくなる**（journal は中断時に残る）。
        """
        self.write_test("import unittest\n\n"
                        "class T(unittest.TestCase):\n"
                        "    def test_ok(self):\n        pass\n")
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        self.write_journal(dead.pid)
        r = self.run_wrapper()
        self.assertIn("Ran 1 test", r.stderr + r.stdout,
                      "死んだ pid の journal で止めている: %r" % (r,))

    def test_a_broken_journal_does_not_block(self):
        """壊れた / pid の無い journal では止めない（fail-open）.

        ここで止めると、journal の書式が変わっただけでテストが走らなくなる。
        """
        self.write_test("import unittest\n\n"
                        "class T(unittest.TestCase):\n"
                        "    def test_ok(self):\n        pass\n")
        for body in ("{ broken", '{"path": "x"}', "[]"):
            with self.subTest(body=body):
                (self.root / ".mutation-test-journal.json").write_text(
                    body, encoding="utf-8")
                r = self.run_wrapper()
                self.assertIn("Ran 1 test", r.stderr + r.stdout,
                              "壊れた journal で止めている: %r" % (body,))

    def test_no_journal_does_not_block(self):
        """journal が無ければ従来どおり走る（既定経路を塞がない）."""
        self.write_test("import unittest\n\n"
                        "class T(unittest.TestCase):\n"
                        "    def test_ok(self):\n        pass\n")
        r = self.run_wrapper()
        self.assertIn("Ran 1 test", r.stderr + r.stdout)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""回帰テストを**新しいセッションで**起動し、終わったあとに生き残った子孫を回収する.

**なぜ要るか**（GitHub issue #140 事例 2）: テストが全件 green でも、テストが起動した
プロセスが生き残ることがある。実測では `mutation-test.py` の timeout が直接の子しか
殺さず、無限ループ化した孫が **12 本 × 4 時間 × 各 14% CPU** で回り続けた。
**テストは緑のまま**で、発覚は「PC が重い」というユーザーの体感だった。
既存のどの層（CI / 機械層 / self-review 前段）にも掛からない型なので、
**テストを起動する場所**に置く。原因側の対処（プロセスグループごと回収）は済んでいるが、
それは同じ原因を塞いだだけで、**次に同種の後始末漏れを入れたときには効かない**。

契約:
  - 終了コードは**テストのものをそのまま返す**（緑判定を変えない）。唯一の例外が
    「1 件も収集されなかった」で、これは 5（測れなかった）に倒す — unittest 自身が 5 を
    返すのは Python 3.12 以降で、それ以前は 0 なので**古い開発機だけ緑に見える**（#176）
  - 残留プロセスは stderr に **`[run-tests:leak]`** で警告して kill する。
    **exit code には反映しない** —
    残留は「テストの失敗」ではなく後始末の漏れで、ここで赤にすると commit が通らない
  - `pgrep` が無い環境では残留判定だけを skip する（テスト自体は走らせる）

**セッションではなくプロセスグループだけを分ける**（`process_group=0`）:
  グループを分けるのは「テストが起動したものだけ」を数えるため。**セッションまで分けると
  上位層の `killpg` が届かなくなり、自分が殺された回のリークを誰も回収できない**
  （実測: `mutation-test.py` が timeout でグループごと回収した際、別セッションに逃げた孫が
  3 本 ppid=1 で残った。#140 の原因である mutation-test 経路そのものが対象外になっていた）。
  同一セッションに留まれば上位の `killpg` は自分に届くので、シグナルを受けたら
  **自分のグループを回収してから死ぬ**（下の `_install_signal_forwarding`）。

**子の出力はパイプではなく一時ファイルへ向ける**:
  呼び出し側は `OUT="$(run-tests.py 2>&1)"` の形で使う（`machine-layer.sh`）。
  子の stdio をそのまま継承させると**残留した孫がそのパイプの write 端を握り続け**、
  こちらが終了してもコマンド置換が EOF を待って**無言でハングする**（＝`git commit` が固まる）。
  ファイルなら握られても EOF は待たれない。回収後に本文をこちらの stderr へ流す。

**既定は並列で回す**（2026-10-25）: 1 プロセスの `unittest discover` は
3436 件に 915 秒かかり、当時テストを回していた pre-commit・Stop hook・CI の待ち時間の大半だった。テストモジュール
（件数の多いモジュールはクラス）を単位に、別プロセスで並べて回す（実測: モジュール単位 8 並列で
320 秒。律速は 815 件・295 秒の `test_code_review_scripts` だったので、クラスまで割る）。
- 単位は**この起動口が子として立てた取りまとめ役**が起動する。取りまとめ役はテストと同じ
  プロセスグループに居続けるので、残留の判定と回収（下の `sweep`）は並列でも 1 グループ分で済む
- 単位の出力も一時ファイルへ向ける（上と同じ理由）。緑の単位の出力は捨て、落ちた単位の出力だけを流す
- `RUN_TESTS_JOBS=1` か、unittest への追加引数を渡したときは、従来どおり 1 プロセスで回す
  （`--shard` を付けたときは、並列数 1 でも単位ごとに別プロセスで回す）

使い方:
  python3 .claude-plugin/scripts/run-tests.py [unittest への追加引数...]
  RUN_TESTS_JOBS=<N> python3 .claude-plugin/scripts/run-tests.py   # 並列数（既定は CPU 数、上限 8）
  python3 .claude-plugin/scripts/run-tests.py --shard <i>/<n>      # 単位を n 組に分けた i 組目だけ（1 始まり）

`--shard` は CI が複数の実行機で分担するとき用（2026-12-23 決定）。全件の緑と読めるのは、1/n から n/n までが
全部緑のときだけ。unittest への追加引数とは併用できない（exit 2）。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TESTS_DIR = ".claude-plugin/scripts/tests"

sys.path.append(str(ROOT / TESTS_DIR))
from git_env import scrub   # noqa: E402  （テスト側と同じ正本を使う。複製しない）

#: SIGTERM を送ってから SIGKILL に上げるまでの猶予（秒）
GRACE_SEC = 2.0

#: SIGKILL を送ってから生死を確かめるまでの猶予（秒）
KILL_CONFIRM_SEC = 0.5


def list_group(pgid: int) -> list[int] | None:
    """プロセスグループ `pgid` に残っている pid（判定できなければ None）."""
    try:
        res = subprocess.run(["pgrep", "-g", str(pgid)], capture_output=True, text=True)
    except (FileNotFoundError, OSError):
        return None
    # pgrep は「該当なし」で 1 を返す。それ以外の非ゼロは使い方が違う＝判定不能
    if res.returncode not in (0, 1):
        return None
    return [int(pid) for pid in res.stdout.split() if pid.isdigit()]


def _signal(pid: int, sig: int) -> str:
    """`pid` にシグナルを送る（`gone` / `sent` / `denied`）.

    **`PermissionError` を捕まえること**: 捕まえないと `main` を貫通して traceback で
    exit 1 になり、「終了コードはテストのものをそのまま返す」という契約を後始末の側が破る
    （＝緑のテストが CI の失敗に化ける）。
    """
    try:
        os.kill(pid, sig)
    except ProcessLookupError:
        return "gone"
    except PermissionError:
        return "denied"
    return "sent"


def _is_zombie(pid: int) -> bool:
    """`pid` がゾンビ（終了済みで、親の wait を待っているだけ）か。判定できなければ False.

    孤児の親になる PID 1 がすぐ wait しない環境（コンテナ）では、SIGKILL で死んだ孫が
    しばらくゾンビのまま残り、`pgrep` にも出る（実測: SIGKILL の 0.5 秒後に `Z`、3.5 秒後に消えた）。
    """
    try:
        res = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    except (FileNotFoundError, OSError):
        return False
    return res.stdout.strip().startswith("Z")


def reap(pgid: int, pids: list[int]) -> list[int]:
    """`pids` を落とす。**本当に生き残ったものだけ**を返す。

    - **SIGKILL を送れたことを「落とせた」と読まない**: 送出の成否と生死は別で、
      再確認しないと回収成功を「回収できなかった（手動で kill しろ）」と誤報する。
      唯一のエスカレーション経路がノイズになるので、最後にもう一度生死を見る
    - **昇格の前にグループ再列挙で pid の同一性を確かめる**: SIGTERM 直後は対象が死ぬ
      確率が最も高く、`GRACE_SEC` はその pid が別プロセスに再利用されうる窓。
      `os.kill(pid, 0)` は「別プロセスが同じ pid を取った」場合も成功するので同一性の
      保証にならない。**まだ自分のグループに居ること**を条件にする
    """
    denied = {pid for pid in pids if _signal(pid, signal.SIGTERM) == "denied"}
    time.sleep(GRACE_SEC)

    still = list_group(pgid)
    if still is None:
        # 再列挙できない＝同一性を確認できない。**撃たない側に倒す**（無関係な
        # プロセスを殺すより、残留を報告して人に渡す方が安全）
        return sorted(set(pids))
    hard = [pid for pid in pids if pid in set(still)]
    for pid in hard:
        if _signal(pid, signal.SIGKILL) == "denied":
            denied.add(pid)
    time.sleep(KILL_CONFIRM_SEC)

    final = list_group(pgid)
    # ゾンビはもう動いていないので回収済みに数える（「手動で kill しろ」と言っても kill できない）
    survivors = set(hard) if final is None else {
        pid for pid in set(hard) & set(final) if not _is_zombie(pid)}
    return sorted(survivors | denied)


def _warn(msg: str) -> None:
    """stderr に書く。**書けなくても回収は止めない**.

    上位層に殺される回は、呼び出し側（`OUT="$(run-tests.py 2>&1)"` の bash）が先に死んで
    stderr のパイプに読み手がいない。素の `print` は BrokenPipeError を投げてシグナル
    ハンドラを抜け、`reap` に届かないままテストのグループが孤児になる
    （実測: self-review の機械層を 300 秒で打ち切った回に unittest が ppid=1 で残った）。
    """
    try:
        print(msg, file=sys.stderr)
    except (OSError, ValueError):   # 読み手のいないパイプ / 閉じた stderr
        pass


def sweep(pgid: int, exclude: int | None = None) -> None:
    """`pgid` の残留を報告して回収する（**何度呼んでも安全**）.

    `exclude` はテスト本体の pid。**正常終了の経路でだけ渡す**（既に wait 済みなので
    残っていれば別物）。シグナルで死ぬ経路では `None` を渡してテスト本体ごと回収する
    — 自分が死んだあとテストだけが走り続けるのが、回収したい状態そのものだから。
    """
    leaked = list_group(pgid)
    if leaked is None:
        _warn("[run-tests] pgrep が使えないため残留プロセスの判定を skip した")
        return
    leaked = [pid for pid in leaked if pid != exclude]
    if not leaked:
        return
    _warn("[run-tests:leak] テスト終了後に %d 個のプロセスが残っている: %s"
          % (len(leaked), ", ".join(str(p) for p in leaked)))
    _warn("[run-tests] テストが起動したプロセスの後始末が漏れている"
          "（timeout は直接の子しか殺さない）。回収してから続行する")
    stubborn = reap(pgid, leaked)
    if stubborn:
        _warn("[run-tests:leak] 回収できなかった: %s（手動で kill すること）"
              % ", ".join(str(p) for p in stubborn))


def _install_signal_forwarding(pgid: int) -> None:
    """自分が止められた回も、**死ぬ前にテストのグループを回収する**.

    上位層（`mutation-test.py` の timeout 回収など）は自分のプロセスグループ宛に
    シグナルを撃つ。同一セッションに留まっているのでこちらには届くが、既定動作のまま
    即死するとテスト側のグループが孤児になる（実測: 孫が 3 本 ppid=1 で残った）。
    """
    def handler(signum, _frame):
        sweep(pgid)   # exclude なし = テスト本体ごと落とす
        signal.signal(signum, signal.SIG_DFL)
        os.kill(os.getpid(), signum)

    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        try:
            signal.signal(sig, handler)
        except (ValueError, OSError):   # メインスレッド以外・未対応シグナル
            pass


def _spawn(cmd: list[str], log) -> subprocess.Popen:
    """テストを**別プロセスグループ・同一セッション**で起動する（出力は `log` へ）.

    **git hook 由来の環境変数はここで落とす**（GitHub issue #158）。この起動口を git hook から
    呼ぶと（2026-11-08 までは pre-commit が呼んでいた / GitHub issue #436）、linked worktree で
    commit すると `GIT_DIR` に **実リポジトリの絶対パス**が入って渡ってくる。個々のテストも `git_env.scrub()` を
    通す規約だが（`python3 -m unittest discover` で直に走らせる経路が残るため）、
    **壊れ方が実リポジトリの破壊**なので、強制される経路は入口でも落とす。
    """
    kwargs = {"cwd": str(ROOT), "stdout": log, "stderr": log, "env": scrub()}
    if sys.version_info >= (3, 11):  # mutation-ok: 境界をずらしても fallback が同じグループを作る
        kwargs["process_group"] = 0
    else:  # 3.10 以下には process_group が無い
        kwargs["preexec_fn"] = os.setpgrp   # noqa: PLW1509
    return subprocess.Popen(cmd, **kwargs)


#: unittest の集計行（`Ran 12 tests in 0.4s`）。**版差を吸収するために自分で数える**
_RAN_RE = re.compile(rb"^Ran (\d+) tests? in ", re.M)


def _ran_count(out: bytes) -> int:
    """走ったテスト件数を出力から読む（集計行が無ければ 0 とみなす）."""
    m = _RAN_RE.search(out)
    return int(m.group(1)) if m else 0


def _exit_code(rc: int, out: bytes) -> int:
    """返す終了コードを決める.

    **「1 件も収集されなかった」を Python の版差に任せない**（GitHub issue #176）:
    unittest が no-tests で 5 を返すのは 3.12 以降で、それ以前は 0（実測: 3.9 は 0 /
    3.14 は 5）。古い python3 の開発機では収集ゼロが緑に見えるので自分で 5 に倒す。

    **失敗した実行の rc は握り潰さない**: `rc` が非ゼロなら、収集数に関わらず
    そのまま返す（失敗の理由を 5 に塗り潰すと直しどころが分からなくなる）。
    """
    if rc == 0 and _ran_count(out) == 0:
        return 5
    return rc


#: `mutation-test.py` が「変異を当てている区間」を示す状態ファイル（正本はあちら側）。
#: **パスを複製しているのは依存を作らないため** — run-tests は mutation-test を import せず、
#: ファイルの有無と pid の生存だけを見る
MUTATION_JOURNAL = ".mutation-test-journal.json"


def mutation_in_progress() -> str | None:
    """変異テストが対象ファイルを書き換えている最中なら、その説明を返す.

    **変異が乗っている間に走らせたテスト結果は緑にも赤にも化ける。** 実測では、
    別セッションが `mutation-test.py` を回している 48 分の間、作業ツリーはほぼ 100% の
    時間 mutant 状態で、3 秒間隔 44 サンプルすべてが変異体だった。そこで測った結果は
    「テスト間の干渉」に見え、順序の二分探索に時間を溶かす（実測: 誤診 1 件）。

    journal が残っていても**書いた run が既に死んでいれば**変異は復元済みか、
    次回の `mutation-test.py` 起動時に復旧される。生存している pid のときだけ止める。
    """
    j = ROOT / MUTATION_JOURNAL
    try:
        data = json.loads(j.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None            # 無い / 壊れている journal では止めない（fail-open）
    if not isinstance(data, dict):
        return None            # 形が違う journal でも止めない（書式が変わっただけで
                               # テストが走らなくなる方が高くつく）
    pid = data.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool):
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None            # 書いた run は終了済み
    except PermissionError:
        pass                   # 別ユーザーの生存プロセス。止める側に倒す
    return "pid %d が %s に変異を当てている" % (pid, data.get("path") or "?")


#: 並列数の上限。CPU が多くても上げない（開発機で他の作業を止めない）
MAX_JOBS = 8

#: これより件数の多いモジュールはクラスごとの単位に割る（件数を所要の代わりに使う）
SPLIT_THRESHOLD = 100

#: 取りまとめ役として起動されたことを示す内部の引数（利用者は渡さない）。`mutation-test.py` もこの名前と
#: `coordinator_args` の形で起動するので、変えるときはあちらの `full_suite_cmd` も直す（テストが突き合わせる / #318）
COORDINATOR_ARG = "--_coordinator"

#: 単位を回すコマンド。`discover -s` と同じく tests の dir を `sys.path` の先頭に置く（cwd は取りまとめ役の `--cwd`。既定 ROOT）。
#: 3 つ目以降の引数（`-f`）は unittest のオプションとして単位名の前に渡す
_UNIT_CODE = ("import sys, unittest; sys.path.insert(0, sys.argv[1]); "
              "unittest.main(module=None, argv=['unittest', *sys.argv[3:], sys.argv[2]])")


def jobs_from_env() -> int:
    """並列数。`RUN_TESTS_JOBS` が正の整数ならそれ、無ければ CPU 数（上限 `MAX_JOBS`）."""
    raw = os.environ.get("RUN_TESTS_JOBS", "").strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    return max(1, min(os.cpu_count() or 1, MAX_JOBS))


def class_units(modname: str, module, loader: unittest.TestLoader) -> list[tuple[str, int]] | None:
    """モジュールをクラスごとの単位にする。モジュールを丸ごと回したときと件数が合わなければ None.

    **数え方は `loadTestsFromModule` に合わせる**（`dir(module)` の TestCase の派生クラス。別の
    モジュールから import したクラスも含む）。`load_tests` を持つモジュールは何が走るかを
    モジュール自身が決めるので割らない。
    """
    if hasattr(module, "load_tests"):
        return None
    units = []
    for name in dir(module):
        obj = getattr(module, name)
        if (isinstance(obj, type) and issubclass(obj, unittest.TestCase)
                and obj not in (unittest.TestCase, unittest.FunctionTestCase)):
            count = loader.loadTestsFromTestCase(obj).countTestCases()
            if count:
                units.append((f"{modname}.{name}", count))
    return units


def plan_units(tests_dir: Path, threshold: int = SPLIT_THRESHOLD,
               broken: list[str] | None = None) -> list[tuple[str, int]]:
    """回す単位（unittest に渡す名前）と件数を、件数の多い順に返す.

    対象は `discover` の既定と同じ `test*.py`。import に失敗したモジュールは丸ごと 1 単位にする
    （単位の側で失敗として出る。`broken` を渡せば名前を足す）。テストが 1 件も無いモジュールは単位にしない。
    """
    sys.path.insert(0, str(tests_dir))
    loader = unittest.TestLoader()
    units: list[tuple[str, int]] = []
    for path in sorted(tests_dir.glob("test*.py")):
        modname = path.stem
        errors = len(loader.errors)
        try:
            suite = loader.loadTestsFromName(modname)
            failed = len(loader.errors) > errors
        except Exception:   # noqa: BLE001  ImportError 以外（SyntaxError 等）は loader が投げる
            failed = True
        if failed:
            if broken is not None:
                broken.append(modname)
            units.append((modname, 1))
            continue
        total = suite.countTestCases()
        if not total:
            continue
        split = None
        module = sys.modules.get(modname)
        if total > threshold and module is not None:
            split = class_units(modname, module, loader)
            if split is not None and sum(n for _, n in split) != total:
                split = None
        units.extend(split or [(modname, total)])
    return sorted(units, key=lambda u: -u[1])


def parse_shard(raw: str) -> tuple[int, int]:
    """`<i>/<n>`（1 始まり）を (i, n) にする。不正なら ValueError."""
    m = re.fullmatch(r"([0-9]+)/([0-9]+)", raw)
    if m is None or not 1 <= int(m[1]) <= int(m[2]):
        raise ValueError("--shard は <i>/<n>（1 始まり）で渡す: %r" % raw)
    return int(m[1]), int(m[2])


def shard_units(units: list[tuple[str, int]], shard: tuple[int, int]) -> list[tuple[str, int]]:
    """n 組に分けた i 組目。件数の多い順に 1 つずつ配るので、大きい単位が 1 組に固まらない."""
    i, n = shard
    return units[i - 1::n]


class FailFast:
    """最初に落ちた単位で残りを止める（`unittest -f` の並列版 / GitHub issue #318）.

    変異テストのフルスイート判定が使う。落ちる変異は 1 単位が落ちた時点で killed と決まるので、
    まだ始めていない単位は始めず、走っている単位には SIGTERM を送る。止めた単位は失敗に数えない
    （落ちたのは止めた側の都合で、テストの結果ではない）。止めた単位が起動した孫は取りまとめ役と同じ
    プロセスグループに残るので、`--failfast` を付けて起動する `mutation-test.py` の `run_group` が、
    終わった後にグループごと回収する（この起動口の `main` は `--failfast` を付けない）。
    """

    def __init__(self) -> None:
        self.stopped = threading.Event()
        self._lock = threading.Lock()
        self._running: set[subprocess.Popen] = set()
        self._terminated: set[subprocess.Popen] = set()

    def started(self, proc: subprocess.Popen) -> None:
        with self._lock:
            if self.stopped.is_set():
                self._stop(proc)    # 始める前の判定と Popen の間に止まった
            else:
                self._running.add(proc)

    def finished(self, proc: subprocess.Popen, rc: int) -> int | None:
        """単位の rc。こちらが止めた単位は None."""
        with self._lock:
            self._running.discard(proc)
            if proc in self._terminated:
                return None
            if rc != 0 and not self.stopped.is_set():
                self.stopped.set()
                for other in list(self._running):
                    self._stop(other)
            return rc

    def _stop(self, proc: subprocess.Popen) -> None:
        self._terminated.add(proc)
        try:
            proc.terminate()
        except ProcessLookupError:
            pass


def _run_unit(unit: str, tests_dir: Path, cwd: Path = ROOT,
              failfast: FailFast | None = None,
              seconds: dict[str, float] | None = None) -> tuple[str, int | None, bytes]:
    """単位を 1 つ回す。rc が None なら `failfast` で始めなかった・止めた単位.

    `seconds` を渡せば、最後まで走った単位の所要（秒）を単位名で書く。
    """
    if failfast is not None and failfast.stopped.is_set():
        return unit, None, b""  # mutation-ok: 外しても started() が止めるので結果は同じ（止める単位の起動を省くだけ）
    started = time.monotonic()
    with tempfile.TemporaryFile("w+b") as log:
        proc = subprocess.Popen([sys.executable, "-c", _UNIT_CODE, str(tests_dir), unit,
                                 *(["-f"] if failfast is not None else [])],
                                cwd=str(cwd), stdout=log, stderr=log)
        if failfast is not None:
            failfast.started(proc)
        rc = proc.wait()
        if failfast is not None:
            rc = failfast.finished(proc, rc)
        if seconds is not None and rc is not None:
            seconds[unit] = time.monotonic() - started
        log.seek(0)
        return unit, rc, log.read()


def coordinate(jobs: int, tests_dir: Path | None, cwd: Path, failfast: bool,
               shard: tuple[int, int] = (1, 1), durations: Path | None = None) -> int:
    """単位を `jobs` 並列で回し、落ちた単位の出力と、全体の集計行を stdout に出す.

    集計行は unittest と同じ形（`Ran N tests in Xs`）にする。呼び出し側の `_ran_count` がそれを読む。
    単位がテストを 1 件も走らせずに終わる（rc 5）のも失敗に数える — 単位は 1 件以上あるものだけを作る。
    `failfast` は最初に落ちた単位で残りを止める（`FailFast`）。`Ran` の件数は最後まで走った単位の分だけになる。
    分担する回は、import に失敗したモジュールが 1 つでもあれば、どの組も失敗にする。件数が変わって並びがずれ、
    ほかの実行機の組と合わせても全件にならないことがあるため。
    `durations` を渡せば、単位ごとの所要を JSON（単位名 → 秒）で書く（`mutation-test.py` が関連テストの所要の
    見積もりに使う / GitHub issue #803）。
    """
    tests_dir = tests_dir or ROOT / TESTS_DIR
    started = time.monotonic()
    broken: list[str] = []
    units = shard_units(plan_units(tests_dir, broken=broken), shard)
    gate = FailFast() if failfast else None
    seconds: dict[str, float] = {}
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        results = list(pool.map(lambda u: _run_unit(u[0], tests_dir, cwd, gate, seconds), units))
    if durations is not None:
        durations.write_text(json.dumps(seconds), encoding="utf-8")
    out = sys.stdout.buffer
    failed = [unit for unit, rc, _ in results if rc not in (0, None)]
    if shard[1] > 1:
        for modname in broken:
            out.write(("[run-tests] %s を import できず、組の分け方を決められない\n" % modname).encode())
            if modname not in failed:
                failed.append(modname)
    stopped = sum(1 for _, rc, _ in results if rc is None)
    for unit, rc, body in results:
        if rc not in (0, None):
            out.write(("======== %s（exit %d）\n" % (unit, rc)).encode() + body + b"\n")
    ran = sum(_ran_count(body) for _, rc, body in results if rc is not None)
    out.write(("-" * 70 + "\nRan %d test%s in %.3fs（%d 並列・%d 単位%s%s）\n\n"
               % (ran, "" if ran == 1 else "s", time.monotonic() - started, jobs, len(units),
                  "・%d/%d 組目だけ" % shard if shard[1] > 1 else "",
                  "・最初の失敗で止めた単位 %d" % stopped if stopped else "")).encode())
    out.write(("FAILED（落ちた単位 %d: %s）\n" % (len(failed), ", ".join(failed)) if failed
               else "OK\n").encode())
    out.flush()
    return 1 if failed else 0


def coordinator_args(argv: list[str]) -> argparse.Namespace:
    """取りまとめ役の引数. `mutation-test.py` もこの形で起動する（フルスイートの判定 / #318）.

    並列数の 0 は `jobs_from_env` の既定に従う。`--tests-dir` / `--cwd` は使い捨てリポジトリに向けるとき用。
    """
    ap = argparse.ArgumentParser(prog="run-tests.py " + COORDINATOR_ARG)
    ap.add_argument("jobs", type=int)
    ap.add_argument("--failfast", action="store_true")
    ap.add_argument("--tests-dir", type=Path, default=None)
    ap.add_argument("--cwd", type=Path, default=ROOT)
    ap.add_argument("--shard", type=parse_shard, default=(1, 1))
    ap.add_argument("--durations", type=Path, default=None)
    return ap.parse_args(argv)


def main(argv: list[str]) -> int:
    if argv[:1] == [COORDINATOR_ARG]:
        a = coordinator_args(argv[1:])
        return coordinate(a.jobs if a.jobs > 0 else jobs_from_env(), a.tests_dir, a.cwd, a.failfast, a.shard,
                          a.durations)
    busy = mutation_in_progress()
    if busy:
        print("[run-tests] **変異テストの実行中**（%s）。\n"
              "  この状態で測った結果は緑にも赤にも化けるので走らせない。\n"
              "  完走を待つか、index の内容を使い捨てクローンへ取り出して測ること:\n"
              "    git checkout-index -a --prefix=/tmp/clone/\n"
              "  **Ctrl-C で殺さないこと** — 復元が飛んで変異が作業ツリーに残る。"
              % busy, file=sys.stderr)
        return 2               # 判定不能（machine-layer と同じ流儀）
    jobs = jobs_from_env()
    if any(a == "--shard" or a.startswith("--shard=") for a in argv):
        try:
            if len(argv) != 2 or argv[0] != "--shard":
                raise ValueError("--shard は <i>/<n> と 2 語で、ほかの引数を付けずに渡す: %s" % " ".join(argv))
            parse_shard(argv[1])
        except ValueError as exc:
            print("[run-tests] %s" % exc, file=sys.stderr)
            return 2
        cmd = [sys.executable, str(Path(__file__).resolve()), COORDINATOR_ARG, str(jobs), *argv]
    elif argv or jobs == 1:
        cmd = [sys.executable, "-m", "unittest", "discover", "-s", TESTS_DIR, *argv]
    else:
        cmd = [sys.executable, str(Path(__file__).resolve()), COORDINATOR_ARG, str(jobs)]
    out = b""
    with tempfile.TemporaryFile("w+b") as log:
        proc = _spawn(cmd, log)
        pgid = proc.pid   # グループリーダーなので pgid == pid
        _install_signal_forwarding(pgid)
        try:
            rc = proc.wait()
        finally:
            # **回収は必ず通す**（例外・中断で飛ばさない）。出力も必ず流す
            log.seek(0)
            out = log.read()
            sys.stderr.buffer.write(out)
            sys.stderr.flush()
            try:
                sweep(pgid, proc.pid)
            except Exception as exc:   # noqa: BLE001
                # **後始末の失敗を rc に載せない**。ここで例外を通すと traceback + exit 1 に
                # なり、緑のテストが CI の失敗に化ける（pre-commit で回していた頃に 1 度踏んだ）
                print("[run-tests] 残留の回収に失敗した: %r"
                      "（テストの結果には影響させない）" % (exc,), file=sys.stderr)
    # 判定は `_exit_code`（版差の吸収。machine-layer はこの 5 を「判定不能」として扱う）
    #
    # **`rc != 5` で通知を絞らないこと**: unittest 自身が 5 を返す Python 3.12 以降では
    # その条件が常に偽になり、**通知が一度も出ない**（「測れていない」を黙って返すのは
    # この 5 を入れた目的そのものに反する）
    final = _exit_code(rc, out)
    if final == 5:
        print("[run-tests] テストが 1 件も収集されなかった（緑ではなく『測れていない』）",
              file=sys.stderr)
    return final


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

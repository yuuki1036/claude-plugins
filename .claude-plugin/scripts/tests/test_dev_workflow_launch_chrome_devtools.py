#!/usr/bin/env python3
"""dev-workflow の chrome-devtools MCP 起動ラッパ（launch-chrome-devtools.sh）の CLI 境界テスト.

ラッパの存在意義は「GUI app の痩せた PATH でも npx を引けること」なので、
**PATH を絞った状態**で mise 経路に落ちることを測る（環境の不在に頼らず stub を置く）:

- `--check` は npx を解決できたら 0 / できなければ 1。MCP は起動しない。
- PATH に npx が無く mise stub が `which npx` を返せば --check は 0。
- mise も npx も引けなければ --check は 1（silent に素通りさせない）。
- browser_connect=default（と未知の値・`userDataDir=`（path が空））は --isolated を 1 回だけ付ける
  （起動のたびに一時プロファイル。別セッションと既定のプロファイルを取り合わない / GitHub issue #684）。
- browser_connect=autoConnect で、旧版 npx stub を掴んだら autoConnect を付けず
  --isolated に落とす（@latest がキャッシュ旧版に解決する事故の歯止め）。
- browser_connect=userDataDir=<path> は --userDataDir=<path> に（値の解釈は chrome-profile-lock.sh と
  共有の scripts/lib/browser-connect.sh）。autoConnect と userDataDir には --isolated を付けない
  （autoConnect とは conflicts、userDataDir は利用者の明示指定）。

実行:
  python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
LAUNCHER = REPO / "dev-workflow" / "scripts" / "launch-chrome-devtools.sh"


class LaunchWrapperTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)
        self.bin = self.root / "bin"
        self.bin.mkdir()

    def _stub(self, name: str, body: str) -> None:
        p = self.bin / name
        p.write_text("#!/usr/bin/env bash\n" + textwrap.dedent(body))
        p.chmod(0o755)

    def _env(self, **extra: str) -> dict[str, str]:
        # bash / coreutils は引けないと困るので元 PATH の代表だけ足す。
        # npx は「置いていない」ので PATH から引けない状態を作る。
        env = {
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "HOME": str(self.root),  # ~/.nvm ~/.volta ~/.local/bin を空にする
        }
        env.update(extra)
        return env

    def _run(self, *args: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(LAUNCHER), *args],
            capture_output=True, text=True, env=env, timeout=30,
        )

    @staticmethod
    def _exec_args(stdout: str) -> list[str]:
        # npx stub が exec で受けた引数（`ARGS: ...` の行）を語に分ける。行が無ければ失敗させる
        line = next((ln for ln in stdout.splitlines() if ln.startswith("ARGS:")), None)
        if line is None:
            raise AssertionError(f"exec に到達していない: {stdout!r}")
        return line[len("ARGS:"):].split()

    def _new_npx(self, version: str = "1.7.0") -> None:
        self._stub("npx", rf'''
            for a in "$@"; do
              if [ "$a" = "--version" ]; then echo "{version}"; exit 0; fi
            done
            echo "ARGS: $*"
            exit 0
        ''')

    def test_check_succeeds_via_mise_when_npx_not_on_path(self) -> None:
        # npx は PATH に無いが mise which npx が在り処を返す
        fake_npx = self.bin / "real-npx"
        fake_npx.write_text("#!/usr/bin/env bash\n")
        fake_npx.chmod(0o755)
        self._stub("mise", f'[ "$1" = which ] && echo "{fake_npx}" && exit 0\nexit 1\n')
        res = self._run("--check", env=self._env())
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_check_fails_when_npx_unresolvable(self) -> None:
        # mise も無く npx も無い → --check は 1（素通りさせない）
        res = self._run("--check", env=self._env())
        self.assertEqual(res.returncode, 1)

    def test_default_connect_reaches_exec_without_crash(self) -> None:
        # 既定 browser_connect=default（EXTRA_ARGS 空）で exec に到達すること。
        # bash 3.2 + set -u では空配列の "${arr[@]}" が unbound で落ちるので、
        # exec が成功して npx stub の ARGS 行が stdout に出るまでを確認する（vacuous pass を防ぐ）。
        self._stub("npx", 'echo "ARGS: $*"\nexit 0\n')
        res = self._run(env=self._env(DEV_WORKFLOW_BROWSER_CONNECT=""))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("ARGS:", res.stdout)
        self.assertNotIn("unbound", res.stderr)
        self.assertEqual(self._exec_args(res.stdout).count("--isolated"), 1)

    def test_unknown_connect_value_uses_isolated(self) -> None:
        self._stub("npx", 'echo "ARGS: $*"\nexit 0\n')
        res = self._run(env=self._env(DEV_WORKFLOW_BROWSER_CONNECT="bogus"))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self._exec_args(res.stdout).count("--isolated"), 1)

    def test_autoconnect_with_unknown_version_falls_back_to_isolated(self) -> None:
        # --version が何も返さない（版が分からない）autoConnect は付けずに --isolated へ落とす
        self._new_npx(version="")
        res = self._run(env=self._env(DEV_WORKFLOW_BROWSER_CONNECT="autoConnect"))
        self.assertEqual(res.returncode, 0, res.stderr)
        args = self._exec_args(res.stdout)
        self.assertIn("--isolated", args)
        self.assertNotIn("--autoConnect", args)

    def test_autoconnect_dropped_on_old_npx_version(self) -> None:
        # npx が chrome-devtools-mcp 1.2.0 を返す（autoConnect 非対応）。
        # launcher は --autoConnect を付けず、警告を stderr に出す。
        self._new_npx(version="1.2.0")
        env = self._env(DEV_WORKFLOW_BROWSER_CONNECT="autoConnect")
        res = self._run(env=env)
        self.assertEqual(res.returncode, 0, res.stderr)  # exec 到達（crash しない）
        self.assertIn("ARGS:", res.stdout)               # exec 成功を確認（vacuous pass 防止）
        self.assertIn("autoConnect", res.stderr)         # 落とした旨の警告
        self.assertIn("--isolated", res.stderr)
        self.assertNotIn("--autoConnect", res.stdout)    # 実起動引数に付いていない
        self.assertEqual(self._exec_args(res.stdout).count("--isolated"), 1)

    def test_check_resolves_mise_from_known_install_path(self) -> None:
        # mise は PATH に無いが ~/.local/bin/mise に在る（GUI app の痩せた PATH を模す）。
        # resolve_mise の known-path ループ `[ -x "$c" ] && { print; return }` が死ぬと
        # 実行可能な mise を拾えず npx 解決に失敗する。
        local_bin = self.root / ".local" / "bin"
        local_bin.mkdir(parents=True)
        fake_npx = self.bin / "real-npx"
        fake_npx.write_text("#!/usr/bin/env bash\n")
        fake_npx.chmod(0o755)
        mise = local_bin / "mise"
        mise.write_text(f'#!/usr/bin/env bash\n[ "$1" = which ] && echo "{fake_npx}" && exit 0\nexit 1\n')
        mise.chmod(0o755)
        res = self._run("--check", env=self._env())  # HOME=self.root なので ~/.local/bin = local_bin
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_connect_read_from_project_config_when_env_unset(self) -> None:
        # DEV_WORKFLOW_BROWSER_CONNECT 未設定でも .claude/dev-workflow.json の
        # browser_connect を読む（lib/browser-connect.sh の browser_connect_from_repo）。
        # jq スタブと新しめの npx スタブを置き、autoConnect が実起動引数に乗ることを測る。
        self._stub("jq", 'echo autoConnect\n')  # .browser_connect の値として返す
        self._new_npx()
        cfg = self.root / ".claude"
        cfg.mkdir()
        (cfg / "dev-workflow.json").write_text('{"browser_connect":"autoConnect"}\n')
        env = self._env()  # DEV_WORKFLOW_BROWSER_CONNECT は入れない
        res = subprocess.run(["bash", str(LAUNCHER)], cwd=str(self.root),
                             capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("--autoConnect", res.stdout)
        self.assertNotIn("--isolated", self._exec_args(res.stdout))  # autoConnect とは conflicts

    def test_unset_user_config_follows_project_config(self) -> None:
        """userConfig が未設定の回に環境変数へ入る値（plugin.json の既定）で、リポジトリの JSON が読まれる（#870）."""
        manifest = json.loads((LAUNCHER.parents[1] / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        default = manifest["userConfig"]["browser_connect"]["default"]
        self._stub("jq", 'echo autoConnect\n')
        self._new_npx()
        cfg = self.root / ".claude"
        cfg.mkdir()
        (cfg / "dev-workflow.json").write_text('{"browser_connect":"autoConnect"}\n')
        res = subprocess.run(["bash", str(LAUNCHER)], cwd=str(self.root), capture_output=True, text=True,
                             env=self._env(DEV_WORKFLOW_BROWSER_CONNECT=default), timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("--autoConnect", res.stdout)

    def test_missing_jq_is_reported_when_project_config_exists(self) -> None:
        """jq が無くて JSON を読めない回は、一時プロファイルで起動し、理由を stderr に出す."""
        self._new_npx()
        for name in ("bash", "dirname", "env", "git", "grep"):
            (self.bin / name).symlink_to(shutil.which(name))
        (self.root / ".claude").mkdir()
        (self.root / ".claude" / "dev-workflow.json").write_text('{"browser_connect":"autoConnect"}\n')
        res = subprocess.run(["bash", str(LAUNCHER)], cwd=str(self.root), capture_output=True, text=True,
                             env=self._env(PATH=str(self.bin), BROWSER_CONNECT_JQ_CANDIDATES=""), timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("--isolated", self._exec_args(res.stdout))
        self.assertIn("jq", res.stderr)

        # PATH に無くても既知の場所にあれば読む（GUI アプリから起動した MCP の PATH）
        elsewhere = self.root / "elsewhere-jq"
        elsewhere.write_text("#!/bin/sh\necho userDataDir=/p\n")
        elsewhere.chmod(0o755)
        res = subprocess.run(["bash", str(LAUNCHER)], cwd=str(self.root), capture_output=True, text=True,
                             env=self._env(PATH=str(self.bin), BROWSER_CONNECT_JQ_CANDIDATES=str(elsewhere)),
                             timeout=30)
        self.assertEqual(res.stderr, "")
        self.assertIn("--userDataDir=/p", self._exec_args(res.stdout))

    def test_env_connect_wins_over_project_config(self) -> None:
        # 環境変数 DEV_WORKFLOW_BROWSER_CONNECT が設定済みなら .claude/dev-workflow.json は
        # 読まない（lib/browser-connect.sh の browser_connect_resolve が、値があれば JSON を見ない）。env=default なのに
        # file の autoConnect を拾うと env より file が勝ってしまう。
        self._stub("jq", 'echo autoConnect\n')
        self._new_npx()
        cfg = self.root / ".claude"
        cfg.mkdir()
        (cfg / "dev-workflow.json").write_text('{"browser_connect":"autoConnect"}\n')
        env = self._env(DEV_WORKFLOW_BROWSER_CONNECT="default")  # 明示 default（file を読ませない）
        res = subprocess.run(["bash", str(LAUNCHER)], cwd=str(self.root),
                             capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("ARGS:", res.stdout)            # exec 到達
        self.assertNotIn("--autoConnect", res.stdout)  # env=default が file の autoConnect に勝つ
        self.assertIn("--isolated", self._exec_args(res.stdout))

    def test_user_data_dir_is_passed_through(self) -> None:
        self._stub("npx", 'echo "ARGS: $*"\nexit 0\n')
        res = self._run(env=self._env(DEV_WORKFLOW_BROWSER_CONNECT="userDataDir=/abs/prof"))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("--userDataDir=/abs/prof", res.stdout)
        self.assertNotIn("--isolated", self._exec_args(res.stdout))  # 明示指定のプロファイルを潰さない

    def test_empty_user_data_dir_falls_back_to_default(self) -> None:
        # `userDataDir=`（path が空）は default と同じく --isolated。空の --userDataDir を渡さない
        # （chrome-profile-lock.sh もプロファイルを見ない。解釈は scripts/lib/browser-connect.sh を共有）
        self._stub("npx", 'echo "ARGS: $*"\nexit 0\n')
        res = self._run(env=self._env(DEV_WORKFLOW_BROWSER_CONNECT="userDataDir="))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("ARGS:", res.stdout)
        self.assertNotIn("--userDataDir", res.stdout)
        self.assertIn("--isolated", self._exec_args(res.stdout))

    def test_autoconnect_kept_on_new_npx_version(self) -> None:
        self._new_npx()
        env = self._env(DEV_WORKFLOW_BROWSER_CONNECT="autoConnect")
        res = self._run(env=env)
        self.assertIn("--autoConnect", res.stdout)
        self.assertNotIn("--isolated", self._exec_args(res.stdout))  # autoConnect とは conflicts


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""hook スクリプトを CLI 境界越しに叩く共通ハーネス.

**なぜ必要か**: hook は blast radius が最大のコンポーネントで、暴発すると
**関係ないツール呼び出しにまで**影響する（2026-07 の push-reminder が
`if: "Bash(git push *)"` が `$()`・`$VAR` を含む push 以外のコマンドにも合い、additionalContext を注入した実績）。
それなのにリポジトリ内 38 本の hook スクリプトにテストが 1 本も無かった。

`validate_plugin_quality.py` の hook-self-judge チェックは「`safe_hook_input` を
参照しているか」しか見ない。**その自己判定が実際に効くか**は実行しないと分からない。

ここでは hooks.json を経由せず**スクリプトを直接叩く**。hooks.json の if: は仕様で
関係ないコマンドにも合い、matcher も想定外のツールに合ったときに備える（多層防御）以上、**スクリプト単体で正しく黙る**ことが要求仕様だから。
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from git_env import scrub

ROOT = Path(__file__).resolve().parents[3]


class HookResult:
    def __init__(self, proc: subprocess.CompletedProcess[str]):
        self.returncode = proc.returncode
        self.stdout = proc.stdout
        self.stderr = proc.stderr

    @property
    def context(self) -> str | None:
        """additionalContext として注入された文字列（無ければ None）."""
        out = self.stdout.strip()
        if not out:
            return None
        try:
            data = json.loads(out)
        except ValueError:
            return None
        return data.get("hookSpecificOutput", {}).get("additionalContext")

    @property
    def fired(self) -> bool:
        return self.context is not None or bool(self.stdout.strip())

    def __repr__(self) -> str:
        return f"HookResult(rc={self.returncode}, stdout={self.stdout!r}, stderr={self.stderr!r})"


class HookTestCase(unittest.TestCase):
    """hook スクリプト 1 本を対象にするテストの基底."""

    PLUGIN = ""      # 例: "dev-workflow"
    SCRIPT = ""      # 例: "hooks/scripts/push-reminder.sh"

    @property
    def plugin_root(self) -> Path:
        return ROOT / self.PLUGIN

    def run_hook(self, payload: dict | None = None, cwd: Path | None = None,
                 env_extra: dict | None = None, raw: str | None = None,
                 args: tuple[str, ...] = ()) -> HookResult:
        """hook を 1 回叩く.

        `args` は hooks.json の `args` でスクリプトの後ろに渡す引数（1 本のスクリプトを
        モード違いで複数のイベントにつなぐ hook 向け）.

        `raw` は **JSON として壊れた stdin** を流すための逃がし口（`payload` の代わり）。
        不正 payload で hook がどちらへ倒れるかは block 系 hook の要の挙動なのに、
        `json.dumps` を通す経路だけでは**構造上テストできなかった**（GitHub issue #178）。
        """
        # git hook 由来の変数を落とす（正本と理由は `git_env` の docstring）
        env = scrub()
        env["CLAUDE_PLUGIN_ROOT"] = str(self.plugin_root)
        # **`CLAUDE_PROJECT_DIR` を継承させない**。event bus の書き込み先は
        # `${CLAUDE_PROJECT_DIR:-$PWD}` なので、この変数が入った環境（＝Claude Code のセッションの
        # 中から本スイートを走らせた経路。2026-11-08 までは Stop hook からも回していた / #436）では、
        # publish が**実リポジトリの `.claude/events.jsonl`** へ飛ぶ:
        #   - publish を見るテストは「イベントが無い」で落ちる（実測 3 件）
        #   - **黙るはずのテストは緑のまま**「publish しなかった」と「別の場所へ publish した」
        #     を区別できない（偽の緑。こちらの方が危ない）
        #   - 実リポジトリの計測データに偽イベントが混ざる（review-retro / #141 の母数）
        #
        # **既定を実リポジトリにしない**: `cwd` 未指定でも `ROOT` を指すと、publish する
        # hook のテストを `cwd=` 無しで 1 本足した瞬間に同じ汚染が復活する（書いた側は
        # stdout しか見ない `assertSilent` が通るので**緑のまま**気づけない）。
        # 指定が無ければテスト専用の使い捨てディレクトリへ逃がす
        env["CLAUDE_PROJECT_DIR"] = str(cwd) if cwd else str(self.isolated_project_dir())
        # **実行中の Claude Code セッションの id も継承させない**（GitHub issue #247）。一時ファイルの
        # 識別子になるので、継承すると開発機のセッションの打点を読む / CI と手元で別の経路を通る。
        # 要るテストは `env_extra` か stdin の `session_id` で渡す
        env.pop("CLAUDE_CODE_SESSION_ID", None)
        # Desktop の会話の ID も同じ扱い（project-hub の hook が開き直しの判定に使う / GitHub issue #325）
        env.pop("CLAUDE_CODE_HOST_SESSION_ID", None)
        env.update(env_extra or {})
        proc = subprocess.run(
            ["bash", str(self.plugin_root / self.SCRIPT), *args],
            input=raw if raw is not None else json.dumps(payload or {}),
            capture_output=True, text=True,
            cwd=str(cwd or ROOT), env=env, timeout=30,
        )
        return HookResult(proc)

    #: PATH を絞るときに最低限引けるようにするもの（safe-hook 自身が使う）
    BASE_TOOLS = ("bash", "cat", "grep", "sed", "head", "cut", "dirname", "basename", "git")

    def path_with_only(self, *extra: str) -> str:
        """**指定したコマンドだけ**を引ける PATH を作って返す（`jq` 不在の再現などに使う）.

        **「このディレクトリには無いはず」に頼らない**（.claude/rules/tests.md）: Linux の
        `/bin` は `/usr/bin` の symlink で、CI には `jq` も `python3` も入っている。
        **引ける側を列挙する**方向で作る。
        """
        if getattr(self, "_tool_bin_path", None) is None:
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            self._tool_bin_path = Path(tmp.name)
        for name in (*self.BASE_TOOLS, *extra):
            real = shutil.which(name)
            self.assertIsNotNone(real, "%s が見つからない（テストの前提）" % name)
            dest = self._tool_bin_path / name
            if not dest.exists():
                dest.symlink_to(real)
        return str(self._tool_bin_path)

    def isolated_project_dir(self) -> Path:
        """`CLAUDE_PROJECT_DIR` の逃がし先（テストごとに 1 つ・使い捨て）."""
        if getattr(self, "_isolated_project_dir_path", None) is None:
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            self._isolated_project_dir_path = Path(tmp.name)
        return self._isolated_project_dir_path

    def bash_payload(self, command: str, **extra) -> dict:
        return {"tool_name": "Bash", "tool_input": {"command": command}, **extra}

    def assertSilent(self, res: HookResult, msg: str = ""):
        """**何も注入しない**こと。hook の既定はこちら（暴発の反対側）."""
        self.assertEqual(res.stdout.strip(), "", f"注入してはいけない: {msg or res!r}")

    def assertFired(self, res: HookResult, contains: str = ""):
        ctx = res.context
        self.assertIsNotNone(ctx, f"注入されるはず: {res!r}")
        if contains:
            self.assertIn(contains, ctx)


class TempGitRepo:
    """使い捨ての git リポジトリ（hook が git を叩くので本物が要る）."""

    #: git hook 由来の変数を落とした環境（外側のリポジトリを掴まないため / `git_env`）
    ENV = scrub()

    def __enter__(self) -> Path:
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name)
        self._init()
        return self.path

    def _init(self) -> None:
        for args in (["init", "-q"], ["config", "user.email", "t@example.com"],
                     ["config", "user.name", "t"]):
            subprocess.run(["git", *args], cwd=self.path, capture_output=True, env=self.ENV)

    @classmethod
    def create_at(cls, path: Path) -> "TempGitRepo":
        """path に repo を作る（tempdir の名前は選べないので、dir の名前を見るテスト向け。片付けは呼ぶ側の tmp）."""
        path.mkdir(parents=True, exist_ok=True)
        repo = cls.at(path)
        repo._init()
        return repo

    def __exit__(self, *exc):
        self._tmp.cleanup()

    def branch(self, name: str) -> None:
        """新しいブランチを切って移る.

        **テスト側に `git` を直接叩かせない**ための口。直接呼ぶと
        `test_git_env_isolation` の「git を叩くモジュールは汚染環境の代表テストを持つ」
        規約に引っかかり、隔離の担保が harness の外へ漏れる（GitHub issue #158 の網）。
        """
        subprocess.run(["git", "checkout", "-qb", name], cwd=self.path,
                       capture_output=True, env=self.ENV)

    def checkout(self, name: str) -> None:
        """既存のブランチへ移る（`branch` と同じく、テスト側に git を直接叩かせないための口）."""
        subprocess.run(["git", "checkout", "-q", name], cwd=self.path,
                       capture_output=True, env=self.ENV)

    def stage(self) -> None:
        """作業ツリーの変更を commit せずに index へ載せる（`git add -A`。rename を staged で作るときに使う）."""
        subprocess.run(["git", "add", "-A"], cwd=self.path, capture_output=True, env=self.ENV)

    def write_tree(self) -> str:
        """`git add -A` してから実 index の tree の ID を返す（`branch` と同じく git を直接叩かせないための口）.

        code-review の `reviewed_tree` の期待値を、実装（一時 index の `add -u`）と別の手順で作るのに使う
        """
        self.stage()
        return subprocess.run(["git", "write-tree"], cwd=self.path, capture_output=True,
                              text=True, env=self.ENV).stdout.strip()

    def head_sha(self) -> str:
        """HEAD の完全な sha（`commit` が返すのは短縮形）."""
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.path, capture_output=True,
                              text=True, env=self.ENV).stdout.strip()

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        """上の口で足りない操作（amend・merge・空の commit など）を、汚染を落とした環境で叩く."""
        return subprocess.run(["git", *args], cwd=self.path, capture_output=True, text=True,
                              env=self.ENV)

    def is_ignored(self, path: Path) -> bool:
        """`git check-ignore` が path を ignore 扱いにするか（`branch` と同じく git を直接叩かせないための口）.

        rc 128（リポジトリ外のパスなど git の失敗）を「ignore されていない」と取り違えると、
        否定の assert が git の失敗でも通る。0 / 1 以外は例外にする
        """
        proc = subprocess.run(["git", "check-ignore", "-q", str(path)], cwd=self.path,
                              capture_output=True, text=True, env=self.ENV)
        if proc.returncode not in (0, 1):
            raise AssertionError(f"git check-ignore が失敗した（rc {proc.returncode}）: {proc.stderr}")
        return proc.returncode == 0

    def fake_origin(self, branch: str, head: bool = True) -> None:
        """remote を張らずに `origin/<branch>`（head なら origin/HEAD も）の参照だけを今の HEAD に作る."""
        subprocess.run(["git", "update-ref", f"refs/remotes/origin/{branch}", "HEAD"], cwd=self.path,
                       capture_output=True, env=self.ENV)
        if head:
            subprocess.run(["git", "symbolic-ref", "refs/remotes/origin/HEAD",
                            f"refs/remotes/origin/{branch}"], cwd=self.path, capture_output=True,
                           env=self.ENV)

    def set_upstream(self, branch: str, upstream: str) -> None:
        """branch の upstream を upstream（`origin/main` など。remote と参照は先に作っておく）にする."""
        subprocess.run(["git", "branch", f"--set-upstream-to={upstream}", branch], cwd=self.path,
                       capture_output=True, env=self.ENV)

    def add_remote(self, name: str = "origin", url: str = "https://example.invalid/r.git") -> None:
        """remote を足す（fetch はしない。`git remote` に名前が出ればよいテスト向け）."""
        subprocess.run(["git", "remote", "add", name, url], cwd=self.path, capture_output=True,
                       env=self.ENV)

    @classmethod
    def at(cls, path: Path) -> "TempGitRepo":
        """既存の作業ツリー（worktree・別のテスト用リポジトリ）をこのクラスの口で操作する."""
        repo = cls.__new__(cls)
        repo.path = path
        return repo

    def worktree(self, name: str) -> Path:
        """linked worktree を `name` ブランチで張ってパスを返す（HEAD が無ければ先に commit する）."""
        if subprocess.run(["git", "rev-parse", "-q", "--verify", "HEAD"], cwd=self.path,
                          capture_output=True, env=self.ENV).returncode != 0:
            self.commit("init")
        path = self.path / name
        subprocess.run(["git", "worktree", "add", "-q", "-b", name, str(path)], cwd=self.path,
                       capture_output=True, env=self.ENV)
        return path

    def commit(self, message: str, filename: str = "f.txt", body: str = "x",
               committed_at: str | None = None) -> str:
        """`committed_at`（例: "2020-01-01T00:00:00"）は commit と HEAD の reflog の両方の時刻になる."""
        (self.path / filename).write_text(body)
        subprocess.run(["git", "add", "-A"], cwd=self.path, capture_output=True, env=self.ENV)
        env = self.ENV if committed_at is None else {**self.ENV, "GIT_COMMITTER_DATE": committed_at}
        subprocess.run(["git", "commit", "-qm", message], cwd=self.path, capture_output=True,
                       env=env)
        return subprocess.run(["git", "log", "-1", "--format=%h"], cwd=self.path,
                              capture_output=True, text=True, env=self.ENV).stdout.strip()

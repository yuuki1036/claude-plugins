#!/usr/bin/env python3
"""読み合わせで読み順ガイドを表示するかの設定（show_guide）を読む（GitHub issue #820・#853）.

正本は .claude-plugin/lib/guide-display.py。dev-workflow・feature-dev・issue-workflow の scripts/guide-display.py は
byte 一致の複製で、validate_plugin_quality.py の BYTE_REPLICAS が一致を検証する（複製側だけを直さない）。

使い方: guide-display.py [<作業ツリーの中の dir>]（省略時は cwd）
出力: 1 行目は show / hide / unset（設定が無い）/ error（書いてあるのに読めない。理由は stderr）。2 行目は値を採ったファイル（error なら読めなかったファイル）のパス。unset では出ない
exit: 常に 0

作業ツリーのルート → メインのチェックアウト（どちらも .claude/review-guide.json）→ マシンの設定（~/.config/yuuki1036-claude-plugins/defaults.json）
の順に見て、最初に値のあったものを採る。メインも見るのは、設定を
git から外している repo では worktree にファイルが無いため。メインのチェックアウトが無い bare リポジトリと、
git から場所を引けない `--separate-git-dir` のリポジトリの worktree では、メインのチェックアウトを飛ばす。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


KEY = "show_guide"
MACHINE_CONFIG = "~/.config/yuuki1036-claude-plugins/defaults.json"


def rev_parse(start: Path, *args: str, env: dict[str, str] | None = None) -> str | None:
    try:
        res = subprocess.run(["git", "-C", str(start), "rev-parse", *args], capture_output=True, env=env)
    except OSError:
        return None
    # ロケールの文字コードで復号すると、UTF-8 でないロケールで日本語のパスが壊れる
    return os.fsdecode(res.stdout.rstrip(b"\n")) or None if res.returncode == 0 else None


def environ_without(*names: str) -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in names}


def main_checkout(start: Path) -> str | None:
    common = rev_parse(start, "--path-format=absolute", "--git-common-dir")
    if not common:
        return None
    # GIT_DIR が export されていると、共通 dir 自身が作業ツリーとして返る
    env = environ_without("GIT_DIR", "GIT_WORK_TREE")
    # submodule の共通 dir は親リポジトリの .git/modules/ の下にあり、作業ツリーの場所は git だけが知っている
    top = rev_parse(Path(common), "--show-toplevel", env=env)
    if top:
        return top
    if Path(common).name == ".git" and rev_parse(Path(common), "--is-bare-repository", env=env) == "false":
        return str(Path(common).parent)
    return None


def answer(word: str, path: Path) -> None:
    # print だと、UTF-8 でないロケールで日本語のパスを書けずに落ちる
    sys.stdout.buffer.write(word.encode() + b"\n" + os.fsencode(path) + b"\n")


def main() -> None:
    start = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    # GIT_DIR だけが export されていると、サブディレクトリが自身を作業ツリーのルートとして返す
    env = None if os.environ.get("GIT_WORK_TREE") else environ_without("GIT_DIR")
    roots = (rev_parse(start, "--show-toplevel", env=env) or start, main_checkout(start))
    machine = Path(os.path.expanduser(MACHINE_CONFIG))
    for path in [*(Path(root) / ".claude" / "review-guide.json" for root in roots if root is not None), machine]:
        try:
            raw = path.read_bytes()
            # マシンの設定はほかの項目と共用なので、この項目が書かれていなければ、JSON が誤っていても error にしない。
            # NUL があれば UTF-16 などで、項目の有無をバイト列では判断できない
            if path == machine and KEY.encode() not in raw and b"\0" not in raw:
                continue
            value = json.loads(raw.decode("utf-8-sig"))[KEY]
        except (FileNotFoundError, NotADirectoryError, KeyError):
            continue
        except (OSError, ValueError, TypeError) as e:
            print(f"{path}: {e}", file=sys.stderr)
            answer("error", path)
            return
        if value is None:
            continue
        if not isinstance(value, bool):
            print(f"{path}: {KEY} が真偽値でない", file=sys.stderr)
            answer("error", path)
            return
        answer("show" if value else "hide", path)
        return
    print("unset")


if __name__ == "__main__":
    main()

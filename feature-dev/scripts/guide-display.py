#!/usr/bin/env python3
"""読み合わせで読み順ガイドを表示するかの設定（.claude/review-guide.json の show_guide）を読む（GitHub issue #820）.

正本は .claude-plugin/lib/guide-display.py。dev-workflow・feature-dev・issue-workflow の scripts/guide-display.py は
byte 一致の複製で、validate_plugin_quality.py の BYTE_REPLICAS が一致を検証する（複製側だけを直さない）。

使い方: guide-display.py [<作業ツリーの中の dir>]（省略時は cwd）
出力: 1 行。show / hide / unset（設定が無い）/ error（書いてあるのに読めない。理由は stderr）
exit: 常に 0

作業ツリーのルート → メインのチェックアウトの順に見て、最初に値のあったものを採る。メインも見るのは、設定を
git から外している repo では worktree にファイルが無いため。メインのチェックアウトが無い bare リポジトリと、
git から場所を引けない `--separate-git-dir` のリポジトリの worktree では、作業ツリーのルートだけを見る。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def rev_parse(start: Path, *args: str) -> str | None:
    try:
        res = subprocess.run(["git", "-C", str(start), "rev-parse", *args], capture_output=True)
    except OSError:
        return None
    # ロケールの文字コードで復号すると、UTF-8 でないロケールで日本語のパスが壊れる
    return os.fsdecode(res.stdout.rstrip(b"\n")) or None if res.returncode == 0 else None


def main_checkout(start: Path) -> str | None:
    common = rev_parse(start, "--path-format=absolute", "--git-common-dir")
    if not common:
        return None
    # submodule の共通 dir は親リポジトリの .git/modules/ の下にあり、作業ツリーの場所は git だけが知っている
    top = rev_parse(Path(common), "--show-toplevel")
    if top:
        return top
    if Path(common).name == ".git" and rev_parse(Path(common), "--is-bare-repository") == "false":
        return str(Path(common).parent)
    return None


def main() -> None:
    start = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    for root in (rev_parse(start, "--show-toplevel") or start, main_checkout(start)):
        if root is None:
            continue
        path = Path(root) / ".claude" / "review-guide.json"
        try:
            value = json.loads(path.read_text(encoding="utf-8"))["show_guide"]
        except (FileNotFoundError, NotADirectoryError, KeyError):
            continue
        except (OSError, ValueError, TypeError) as e:
            print(f"{path}: {e}", file=sys.stderr)
            print("error")
            return
        if value is None:
            continue
        if not isinstance(value, bool):
            print(f"{path}: show_guide が真偽値でない", file=sys.stderr)
            print("error")
            return
        print("show" if value else "hide")
        return
    print("unset")


if __name__ == "__main__":
    main()

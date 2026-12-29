#!/usr/bin/env python3
"""PR 本文の確認を省いてよいリポジトリかを、利用者のホームの設定から決める（GitHub issue #824）.

使い方: python3 -I pr-approval-skip.py（pr-creator と同じ cwd で呼ぶ。base リポジトリを `gh repo view` が cwd で決めるため）
出力: 1 行。skip（設定に載っている）/ ask（設定が無い・載っていない）/ error（決められない。理由は stderr）
exit: 常に 0

設定は ~/.config/dev-workflow/pr-approval.json の `skip_approval_repos` に、GitHub.com のリポジトリを `owner/name` で並べる。
場所は環境変数で変えられず、ホームも HOME ではなく OS の利用者情報から引く。作業中のリポジトリが
`.claude/settings.json` の環境変数で自分のファイルを指し、確認を外すのを防ぐため。
PYTHONPATH で標準ライブラリを差し替えられないよう、`python3 -I` で起動する。PATH で gh や python3 を差し替える経路は防げない。
"""

from __future__ import annotations

import json
import os
import pwd
import re
import subprocess
import sys
from pathlib import Path

CONFIG = Path(".config") / "dev-workflow" / "pr-approval.json"


def load_repos() -> list[str] | None:
    """skip_approval_repos を返す。無ければ None。書いてあるのに読めなければ ValueError / OSError."""
    try:
        home = pwd.getpwuid(os.getuid()).pw_dir
    except KeyError as e:
        raise ValueError(f"OS の利用者情報からホームを引けない: {e}") from e
    try:
        data = json.loads((Path(home) / CONFIG).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    if not isinstance(data, dict):
        raise ValueError("JSON のオブジェクトでない")
    repos = data.get("skip_approval_repos")
    if repos is None:
        return None
    if not isinstance(repos, list) or not all(
            isinstance(r, str) and re.fullmatch(r"[\w.-]+/[\w.-]+", r) for r in repos):
        raise ValueError("skip_approval_repos が `owner/name` の配列でない")
    return repos


def base_repo_url() -> str:
    # `gh repo view` は GH_REPO を見ないが、`gh pr create` は従う。違うリポジトリの名前で判定しないよう、決められない側に倒す
    if os.environ.get("GH_REPO"):
        raise ValueError("GH_REPO が設定されていて、PR の作成先を cwd から決められない")
    try:
        res = subprocess.run(["gh", "repo", "view", "--json", "url", "-q", ".url"],
                             capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ValueError(f"gh repo view を実行できない: {e}") from e
    url = res.stdout.strip()
    if res.returncode != 0 or not url:
        raise ValueError(f"gh repo view が失敗した: {res.stderr.strip()}")
    return url


def main() -> None:
    try:
        repos = load_repos()
    except (OSError, ValueError) as e:
        print(f"~/{CONFIG}: {e}", file=sys.stderr)
        print("error")
        return
    if not repos:
        print("ask")
        return
    try:
        url = base_repo_url()
    except ValueError as e:
        print(e, file=sys.stderr)
        print("error")
        return
    # GitHub の owner と name は大文字と小文字を区別しない
    listed = {f"https://github.com/{r}".lower() for r in repos}
    print("skip" if url.lower() in listed else "ask")


if __name__ == "__main__":
    main()

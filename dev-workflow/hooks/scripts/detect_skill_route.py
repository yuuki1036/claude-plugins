#!/usr/bin/env python3
"""コミットや PR 作成の前に、担当の skill を通ったかを transcript から判定する（GitHub issue #633・#744）.

使い方: detect_skill_route.py commit|pr（commit は git-commit-helper、pr は pr-creator を探す。ほかの引数は exit 2）

stdin に PreToolUse の payload（JSON）を受け取り、`transcript_path` の transcript を末尾から遡る。
直近 2 つの利用者の発言（`origin.kind` が `human` の行）より後に skill の起動が無ければ
`bypassed` を 1 行出す。pr では、それより前の起動でも、その後にまだ PR を作っていなければ（結果に PR の URL が無ければ）
通ったとみなす。`URL=$(gh pr create …)` のように URL を表示しない作成は、作ったと数えられない。判定できない回（transcript が無い・読めない・compaction の境界に当たった・利用者の発言が 1 行も無い）は何も出さない — 知らせるだけの hook なので、迷ったら知らせない側に倒す。
JSON として読めない行と、オブジェクトでない行は読み飛ばす。

利用者の発言に数えないもの: アプリが差し込む `<system-reminder>` と、`!` で打ったシェルの入出力・
ローカルのコマンドの出力（`<bash-input>` / `<local-command-stdout>` など）だけの行。

起動とみなすもの:
- Skill tool の呼び出し（`input.skill` が下の SKILLS の名前。`dev-workflow:` の有無は問わない）
- 利用者が打ったスラッシュコマンド（`<command-name>/dev-workflow:commit</command-name>` など）。
  境界にした発言の本文だけを見る（ツールの入出力に同じ文字列が載っても数えない）
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

# 対象ごとの skill と、その別名の command
SKILLS = {
    "commit": ("git-commit-helper", "commit"),
    "pr": ("pr-creator", "pr"),
}
NOT_A_PROMPT_RE = re.compile(
    r"<(system-reminder|bash-input|bash-stdout|bash-stderr|local-command-stdout|local-command-stderr|local-command-caveat)>"
    r".*?</\1>", re.S)
# 遡る利用者の発言の数。skill が確認を出してターンを終え、利用者の「y」の後にコミットする回があるので、
# 直近の発言 1 つでは足りない（過去の transcript で測った誤検知の主因）
PROMPT_WINDOW = 2
# pr-creator は本文の直しをチャットで受けて出し直すので、発言の数では区切れない。PR を作るまでは、前の起動を有効とみなす
COMMAND_MATCH = Path(__file__).resolve().parent.parent / "lib" / "command-match.sh"
NOT_CREATED_RE = re.compile(r"(?:^|\s)(?:--dry-run|--help|-h)(?:\s|$)")
PR_URL_RE = re.compile(rb"/pull/[0-9]")
# compaction の境界より前の起動は要約に畳まれて transcript から読めない。境界に当たったら判定をやめる（unknown）
COMPACT_RE = re.compile(rb'"isCompactSummary"\s*:\s*true|"subtype"\s*:\s*"compact_boundary"')


def invoked_skill(entry: dict, names: tuple[str, ...]) -> bool:
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return False
    for item in content:
        if (isinstance(item, dict) and item.get("type") == "tool_use" and item.get("name") == "Skill"
                and str((item.get("input") or {}).get("skill")).removeprefix("dev-workflow:") in names):
            return True
    return False


def tool_items(line: bytes, kind: str) -> list[dict]:
    try:
        content = json.loads(line)["message"]["content"]
    except (ValueError, KeyError, TypeError):
        return []
    return [x for x in content if isinstance(x, dict) and x.get("type") == kind] if isinstance(content, list) else []


def is_pr_create(item: dict) -> bool:
    """gh か GitHub MCP（pr-creator が gh の代わりに使う）で PR を作る呼び出しか."""
    if str(item.get("name")).endswith("create_pull_request"):
        return True
    command = str((item.get("input") or {}).get("command"))
    if "gh" not in command:
        return False
    try:
        res = subprocess.run(
            ["bash", "-c", 'source "$1"; command_match_gh_pr "$(cat)" "create|new"', "_", str(COMMAND_MATCH)],
            input=command.encode(), capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return res.returncode == 0 and any(
        not NOT_CREATED_RE.search(args) for args in res.stdout.decode(errors="replace").splitlines())


def is_human_prompt(entry: dict) -> bool:
    """利用者が書いた発言か。`human` の名で入る行のうち、上の NOT_A_PROMPT_RE のタグだけの行は数えない."""
    origin = entry.get("origin")
    if not (entry.get("type") == "user" and isinstance(origin, dict) and origin.get("kind") == "human"):
        return False
    return bool(NOT_A_PROMPT_RE.sub("", prompt_text(entry)).strip())


def prompt_text(entry: dict) -> str:
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(x.get("text", "")) for x in content if isinstance(x, dict))
    return ""


def judge(transcript: bytes, names: tuple[str, ...], until_created: bool = False) -> str:
    """`bypassed`（起動が無い）/ `routed`（起動あり）/ `unknown`（判定できない）を返す."""
    command_re = re.compile(rf"<command-name>/(?:dev-workflow:)?(?:{'|'.join(names)})</command-name>")
    prompts = 0
    created = False
    # 結果に PR の URL がある呼び出しの id。添付だけが失敗した作成は、URL を出してからエラーで終わるので数える。
    # pr-create-check.sh が止めた作成は数えない
    with_url: set = set()
    # bytes のまま改行で分ける（str にして splitlines すると U+2028 などでも切れる）
    for line in reversed(transcript.split(b"\n")):
        if b'"Skill"' in line:
            try:
                entry = json.loads(line)
            except ValueError:
                entry = None
            if isinstance(entry, dict) and invoked_skill(entry, names):
                return "routed"
        if until_created and not created:
            if b'"tool_result"' in line and PR_URL_RE.search(line):
                with_url.update(x.get("tool_use_id") for x in tool_items(line, "tool_result")
                                if not (x.get("is_error") and "[pr-ready]" in str(x.get("content"))))
            if with_url and b'"tool_use"' in line:
                created = any(x.get("id") in with_url and is_pr_create(x) for x in tool_items(line, "tool_use"))
        if created and prompts >= PROMPT_WINDOW:
            return "bypassed"
        if COMPACT_RE.search(line):
            return "unknown"
        if b'"human"' in line:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict) and is_human_prompt(entry):
                if command_re.search(prompt_text(entry)):
                    return "routed"
                prompts += 1
                if prompts >= PROMPT_WINDOW and (created or not until_created):
                    return "bypassed"
    # 会話の先頭まで遡った（発言が窓より少ないか、pr でまだ PR を作っていない）。発言が 1 つも無ければ判定しない
    return "bypassed" if prompts else "unknown"


def main() -> int:
    names = SKILLS.get(sys.argv[1]) if len(sys.argv) == 2 else None
    if names is None:
        print("usage: detect_skill_route.py commit|pr", file=sys.stderr)
        return 2
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return 0
    path = payload.get("transcript_path") if isinstance(payload, dict) else None
    if not path:
        return 0
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        return 0
    if judge(data, names, until_created=sys.argv[1] == "pr") == "bypassed":
        print("bypassed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

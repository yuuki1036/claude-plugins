#!/usr/bin/env python3
"""git commit の前に、このターンで git-commit-helper を通ったかを transcript から判定する（GitHub issue #633）.

stdin に PreToolUse の payload（JSON）を受け取り、`transcript_path` の transcript を末尾から遡る。
直近 2 つの利用者の発言（`origin.kind` が `human` の行）より後に git-commit-helper / commit の起動が無ければ
`bypassed` を 1 行出す。判定できない回（transcript が無い・読めない・利用者の発言に届く前に compaction の
境界に当たった・利用者の発言が 1 行も無い）は何も出さない — 知らせるだけの hook なので、迷ったら知らせない側に倒す。
JSON として読めない行と、オブジェクトでない行は読み飛ばす。

利用者の発言に数えないもの: アプリが差し込む `<system-reminder>` と、`!` で打ったシェルの入出力・
ローカルのコマンドの出力（`<bash-input>` / `<local-command-stdout>` など）だけの行。

起動とみなすもの:
- Skill tool の呼び出し（`input.skill` が下の SKILL_NAMES のどれか）
- 利用者が打ったスラッシュコマンド（`<command-name>/dev-workflow:commit</command-name>` など）。
  境界にした発言の本文だけを見る（ツールの入出力に同じ文字列が載っても数えない）
"""

from __future__ import annotations

import json
import re
import sys

SKILL_NAMES = {
    "dev-workflow:git-commit-helper",
    "dev-workflow:commit",
    "git-commit-helper",
    "commit",
}
COMMAND_RE = re.compile(r"<command-name>/(?:dev-workflow:)?(?:git-commit-helper|commit)</command-name>")
NOT_A_PROMPT_RE = re.compile(
    r"<(system-reminder|bash-input|bash-stdout|bash-stderr|local-command-stdout|local-command-stderr|local-command-caveat)>"
    r".*?</\1>", re.S)
# 遡る利用者の発言の数。skill が確認を出してターンを終え、利用者の「y」の後にコミットする回があるので、
# 直近の発言 1 つでは足りない（過去の transcript で測った誤検知の主因）
PROMPT_WINDOW = 2
# compaction の境界より前の起動は要約に畳まれて transcript から読めない。境界に当たったら判定をやめる（unknown）
COMPACT_RE = re.compile(rb'"isCompactSummary"\s*:\s*true|"subtype"\s*:\s*"compact_boundary"')


def invoked_skill(entry: dict) -> bool:
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return False
    for item in content:
        if (isinstance(item, dict) and item.get("type") == "tool_use" and item.get("name") == "Skill"
                and (item.get("input") or {}).get("skill") in SKILL_NAMES):
            return True
    return False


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


def judge(transcript: bytes) -> str:
    """`bypassed`（起動が無い）/ `routed`（起動あり）/ `unknown`（判定できない）を返す."""
    prompts = 0
    # bytes のまま改行で分ける（str にして splitlines すると U+2028 などでも切れる）
    for line in reversed(transcript.split(b"\n")):
        if b'"Skill"' in line:
            try:
                entry = json.loads(line)
            except ValueError:
                entry = None
            if isinstance(entry, dict) and invoked_skill(entry):
                return "routed"
        if COMPACT_RE.search(line):
            return "unknown"
        if b'"human"' in line:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict) and is_human_prompt(entry):
                if COMMAND_RE.search(prompt_text(entry)):
                    return "routed"
                prompts += 1
                if prompts == PROMPT_WINDOW:
                    return "bypassed"
    # 会話の先頭まで遡った（発言が窓より少ない）。発言が 1 つも無ければ判定しない
    return "bypassed" if prompts else "unknown"


def main() -> int:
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
    if judge(data) == "bypassed":
        print("bypassed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

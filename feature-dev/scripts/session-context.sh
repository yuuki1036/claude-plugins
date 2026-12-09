#!/usr/bin/env bash
# session-context.sh — `.claude/session-context.md` の作業モード（`work_mode: feature-dev`）を書く（GitHub issue #574）
#
# 作業中の帯（issue-workflow の issue-band mod）は session-context の work_mode を読んで作業モードを出す。
# issue-workflow の start から起動した回は start が書いているが、`/feature-dev` を直接起動した回はどこにも残らない。
#
#   branch が今のブランチと同じ session-context がある
#     → work_mode が feature-dev なら何もしない（unchanged）。違えば work_mode と last_updated だけ書き換える
#       （issue_id と本文はそのまま。キーが無ければ frontmatter の閉じの前に足す）
#   無い・branch が違う・frontmatter が無い
#     → issue_id 無しの最小形を新しく書く（created）。ただし detached HEAD と、`.claude/session-context.md` が
#       gitignore されていない repo では書かない（skipped。未追跡のファイルとしてコミットに入る）。既定ブランチでも
#       新しく作らない（消す手順が無いので、以後そのブランチで開く別の作業の帯にも feature-dev と出続ける）
#
# 出力は `session_context=created|updated|unchanged|skipped:<理由>` の 1 行。手順を止めないので常に exit 0。
set -uo pipefail

top=$(git rev-parse --show-toplevel 2>/dev/null) || { echo "session_context=skipped:not-a-git-repo"; exit 0; }
branch=$(git -C "$top" rev-parse --abbrev-ref HEAD 2>/dev/null) || { echo "session_context=skipped:no-head"; exit 0; }
if [ "$branch" = "HEAD" ] || [ -z "$branch" ]; then
  echo "session_context=skipped:detached-head"
  exit 0
fi
command -v python3 >/dev/null 2>&1 || { echo "session_context=skipped:no-python3"; exit 0; }

file="$top/.claude/session-context.md"
ignored=0
if git -C "$top" check-ignore -q .claude/session-context.md 2>/dev/null; then
  ignored=1
fi
# 既定ブランチ: origin/HEAD が指すもの。引けなければ main / master
default=$(git -C "$top" symbolic-ref --short -q refs/remotes/origin/HEAD 2>/dev/null) || default=""
default=${default#origin/}
is_default=0
if [ "$branch" = "$default" ] || { [ -z "$default" ] && { [ "$branch" = "main" ] || [ "$branch" = "master" ]; }; }; then
  is_default=1
fi

SC_FILE="$file" SC_BRANCH="$branch" SC_IGNORED="$ignored" SC_DEFAULT="$is_default" \
  SC_NOW="$(date -u +%Y-%m-%dT%H:%M:%SZ)" python3 - <<'PY' || echo "session_context=skipped:write-failed"
import os
import re
import tempfile

path = os.environ["SC_FILE"]
branch = os.environ["SC_BRANCH"]
now = os.environ["SC_NOW"]

try:
    with open(path, encoding="utf-8") as f:
        text = f.read()
except OSError:
    text = None


def frontmatter_bounds(t):
    """先頭の `---` と閉じの `---` の行番号。frontmatter が無ければ None."""
    lines = t.split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return lines, i
    return None


def value(lines, end, key):
    for line in lines[1:end]:
        m = re.match(r"^%s:\s*(.*)$" % re.escape(key), line)
        if m:
            # 行末の ` # 注釈` と囲みの引用符を外す（issue-band の frontmatter() と同じ読み方）
            raw = m.group(1).strip()
            q = re.match(r"""^(["'])(.*?)\1(\s+#.*)?$""", raw)
            return q.group(2) if q else re.sub(r"\s+#(\s.*)?$", "", raw).strip()
    return None


def write(t):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".session-context.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(t)
    os.replace(tmp, path)


fm = frontmatter_bounds(text) if text is not None else None
if fm is not None and value(fm[0], fm[1], "branch") == branch:
    lines, end = fm
    if value(lines, end, "work_mode") == "feature-dev":
        print("session_context=unchanged")
        raise SystemExit(0)
    out, has_mode, has_updated = [], False, False
    for i, line in enumerate(lines):
        in_fm = 0 < i < end  # mutation-ok: i が 0 の行は frontmatter_bounds が確かめた開きの `---` で、下のキーに一致しない
        if in_fm and re.match(r"^work_mode:", line):
            out.append("work_mode: feature-dev")
            has_mode = True
        elif in_fm and re.match(r"^last_updated:", line):
            out.append("last_updated: %s" % now)
            has_updated = True
        else:
            out.append(line)
    insert = [] if has_updated else ["last_updated: %s" % now]
    if not has_mode:
        insert.append("work_mode: feature-dev")
    out[end:end] = insert
    write("\n".join(out))
    print("session_context=updated")
    raise SystemExit(0)

if os.environ["SC_DEFAULT"] == "1":
    print("session_context=skipped:default-branch")
    raise SystemExit(0)
if os.environ["SC_IGNORED"] != "1":
    print("session_context=skipped:not-ignored")
    raise SystemExit(0)
write(
    "---\n"
    "shared_state_type: session\n"
    "producer: feature-dev\n"
    "consumers: [code-review, issue-workflow]\n"
    "schema_version: 1\n"
    "last_updated: %s\n"
    "branch: %s\n"
    "work_mode: feature-dev\n"
    "---\n" % (now, branch)
)
print("session_context=created")
PY
exit 0

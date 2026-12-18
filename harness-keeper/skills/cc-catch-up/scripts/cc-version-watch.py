#!/usr/bin/env python3
"""cc-catch-up の無人モード（`--unattended`）の決定的な部分。GitHub issue #706.

  python3 cc-version-watch.py check [--state-dir DIR] [--current VER]
  python3 cc-version-watch.py record --version VER --report PATH [--state-dir DIR]
  python3 cc-version-watch.py builtin-callers [--repo DIR]

state dir の既定は `${CLAUDE_PROJECT_DIR:-$HOME}/.claude/harness-keeper`（init-state-dir.sh と同じ）。

check: 今の CC の版（既定は `claude --version`）を、無人で最後にレポートした版（`cc-catch-up-unattended.json`）と
  本体の state file の `lastCatchUpVersion` の新しい方と比べる（手動で当て済みの範囲を無人でまた報告しない）。`key=value` を 1 行ずつ出す:
  current= / baseline=（初回は空）/ baseline_source=unattended|catch-up|none /
  status=unchanged|changed|first|downgraded / report_path=（changed と first のとき。reports/ はここで作る）
  downgraded は今の版が基準より古い回（CC を戻した）。逆向きの範囲を回さず、記録も戻さない。
  「変わった」も exit 0 で返す（呼び出し側が `set -e` の下で受け取り損ねないように）。
  無人の記録か state file が読めないとき（無人の記録の schema_version が違うときも）は、もう一方へ落とさずに
  exit 2 にする（壊れたことに気づかせる）。
record: レポートのファイルがあるときだけ無人の記録を書く。記録済みの版より古い版は書かない（exit 2）。本体の state file（lastCatchUpVersion）は進めない
  （レポートだけ出して当てていない範囲を、次の手動の catch-up の差分から消さない / 2026-12-18 決定）。
builtin-callers: 作業 repo の skills/ commands/ agents/ references/ の下の md と、scripts/ の下の sh・py（引数を
  組み立てるスクリプトがあるため。tests/ の下は除く）のうち、組み込みの /code-review に固有のフラグを書いたものを `caller=` で出し、最後に `callers=N` を必ず出す（0 件と、走査が死んだのとを
  区別する）。未追跡のファイルも見て、design-notes/ の下は除く。harness-keeper 自身のファイルは数えない
  （確かめる点の references がこのフラグを書いているので、数えると常に 1 以上になる）。git の作業ツリー
  （`.git` がある dir）で `git ls-files` が失敗した回は exit 2（walk に落とすと `.gitignore` した複製まで数える）。

exit: 0 = 判定できた / 2 = 判定できない（引数の誤り・版を読めない・記録が壊れている・書けない）
"""

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile

STATE_NAME = "cc-catch-up-state.json"
UNATTENDED_NAME = "cc-catch-up-unattended.json"
UNATTENDED_SCHEMA = 1
VERSION_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
#: 組み込みの /code-review が受け付け、ほかのコマンドではまず書かれないフラグ
BUILTIN_FLAGS = ("--max-findings", "--include-pre-existing", "--include-nits")
SELF_PLUGIN = "harness-keeper"
#: エージェントが読む文書の置き場所。CHANGELOG・README・設計書はフラグを書いていても呼び出しではないので数えない
CALLER_DIRS = frozenset(("skills", "commands", "agents", "references"))
#: 実行時には読まない設計の根拠の置き場所（フラグの経緯を書いても呼び出しではない）
NON_CALLER_DIRS = frozenset(("design-notes",))
#: 組み込みへ渡す引数を組み立てるスクリプトの置き場所（md の説明文から消えても拾えるように）
SCRIPT_DIRS, SCRIPT_EXTS, NON_SCRIPT_DIRS = frozenset(("scripts",)), (".sh", ".py"), frozenset(("tests",))


class Undecidable(Exception):
    pass


def default_state_dir():
    root = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.expanduser("~")
    return os.path.join(root, ".claude", "harness-keeper")


def current_version(arg):
    if arg is not None:
        if not VERSION_RE.fullmatch(arg):
            raise Undecidable("--current の形が違う: %s" % arg)
        return arg
    try:
        r = subprocess.run(["claude", "--version"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        raise Undecidable("claude --version を実行できない: %s" % e)
    m = VERSION_RE.search(r.stdout or "")
    if r.returncode != 0 or not m:
        raise Undecidable("claude --version から版を読めない（exit %d）" % r.returncode)
    return m.group(0)


def version_tuple(v):
    return tuple(int(x) for x in v.split("."))


def read_version(path, key, schema=None):
    """ファイルが無ければ None。あるのに読めない・形が違う（schema を渡せば schema_version が違う）なら Undecidable."""
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise Undecidable("%s を読めない: %s" % (path, e))
    if not isinstance(data, dict):
        raise Undecidable("%s が JSON の object でない" % path)
    if schema is not None and data.get("schema_version") != schema:
        raise Undecidable("%s の schema_version が %s でない" % (path, schema))
    v = data.get(key)
    if not isinstance(v, str) or not VERSION_RE.fullmatch(v):
        raise Undecidable("%s の %s が版の形でない" % (path, key))
    return v


def cmd_check(args):
    cur = current_version(args.current)
    found = [(v, src) for v, src in (
        (read_version(os.path.join(args.state_dir, UNATTENDED_NAME), "lastReportedVersion", UNATTENDED_SCHEMA),
         "unattended"),
        (read_version(os.path.join(args.state_dir, STATE_NAME), "lastCatchUpVersion"), "catch-up")) if v]
    # 同じ版なら無人の記録を出所にする（max は先に出た方を返す）
    base, source = max(found, key=lambda x: version_tuple(x[0])) if found else (None, "none")
    if base is None:
        status = "first"
    elif version_tuple(base) == version_tuple(cur):
        status = "unchanged"
    elif version_tuple(cur) < version_tuple(base):
        status = "downgraded"
    else:
        status = "changed"
    lines = ["current=%s" % cur, "baseline=%s" % (base or ""), "baseline_source=%s" % source, "status=%s" % status]
    if status in ("changed", "first"):
        # 出力を始める前に作る（作れない回に status だけを出して止まらない）
        reports = os.path.join(args.state_dir, "reports")
        try:
            os.makedirs(reports, exist_ok=True)
        except OSError as e:
            raise Undecidable("%s を作れない: %s" % (reports, e))
        lines.append("report_path=%s" % os.path.join(reports, "%s-%s.md" % (datetime.date.today().isoformat(), cur)))
    print("\n".join(lines))


def cmd_record(args):
    if not VERSION_RE.fullmatch(args.version):
        raise Undecidable("--version の形が違う: %s" % args.version)
    if not os.path.isfile(args.report):
        raise Undecidable("レポートのファイルが無い: %s" % args.report)
    report = os.path.abspath(args.report)
    state_dir = os.path.abspath(args.state_dir)
    target = os.path.join(state_dir, UNATTENDED_NAME)
    prev = read_version(target, "lastReportedVersion", UNATTENDED_SCHEMA) if os.path.isfile(target) else None
    if prev is not None and version_tuple(args.version) < version_tuple(prev):
        raise Undecidable("記録済みの %s より古い %s は書かない（記録を戻さない）" % (prev, args.version))
    rel = os.path.relpath(report, state_dir)
    data = {"schema_version": UNATTENDED_SCHEMA, "lastReportedVersion": args.version,
            "lastReportedAt": datetime.date.today().isoformat(),
            "lastReportPath": report if rel.startswith("..") else rel}
    tmp = None
    try:
        os.makedirs(state_dir, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=state_dir, prefix=".unattended-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, target)
        tmp = None
    except OSError as e:
        raise Undecidable("無人の記録を書けない: %s" % e)
    finally:
        if tmp is not None and os.path.exists(tmp):
            os.unlink(tmp)
    print("recorded=%s" % os.path.join(state_dir, UNATTENDED_NAME))


def plugin_name_of(path, repo):
    """path から repo の root までを遡り、最も近い `.claude-plugin/plugin.json` の name を返す."""
    d = os.path.dirname(path)
    while True:
        pj = os.path.join(d, ".claude-plugin", "plugin.json")
        if os.path.isfile(pj):
            try:
                with open(pj, encoding="utf-8") as f:
                    name = json.load(f).get("name")
                return name if isinstance(name, str) else None
            except (OSError, ValueError, AttributeError):
                return None
        if os.path.samefile(d, repo) or os.path.dirname(d) == d:
            return None
        d = os.path.dirname(d)


def is_candidate(rel):
    parts = rel.split(os.sep)[:-1]
    if NON_CALLER_DIRS.intersection(parts):
        return False
    if rel.endswith(".md"):
        return bool(CALLER_DIRS.intersection(parts))
    return rel.endswith(SCRIPT_EXTS) and bool(SCRIPT_DIRS.intersection(parts)) \
        and not NON_SCRIPT_DIRS.intersection(parts)


def candidate_files(repo):
    try:
        # --others: commit 前の新しいスキルも呼び出し元に数える（.gitignore した物は除く）
        r = subprocess.run(["git", "-C", repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                            "--", "*.md", "*.sh", "*.py"], capture_output=True)
    except OSError:
        r = None
    if r is not None and r.returncode == 0:
        return [os.path.join(repo, p) for p in r.stdout.decode("utf-8", "replace").split("\0") if p]
    if os.path.exists(os.path.join(repo, ".git")):
        raise Undecidable("git ls-files が失敗した: %s" % (r.stderr.decode("utf-8", "replace").strip() if r else "git が無い"))
    out = []
    for d, dirs, files in os.walk(repo):
        dirs[:] = [x for x in dirs if x != ".git"]
        out.extend(os.path.join(d, n) for n in files if n.endswith((".md",) + SCRIPT_EXTS))
    return sorted(out)


def cmd_builtin_callers(args):
    repo = os.path.abspath(args.repo)
    if not os.path.isdir(repo):
        raise Undecidable("--repo が dir でない: %s" % args.repo)
    n = 0
    for path in candidate_files(repo):
        if not is_candidate(os.path.relpath(path, repo)):
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        if not any(flag in text for flag in BUILTIN_FLAGS):
            continue
        if plugin_name_of(path, repo) == SELF_PLUGIN:
            continue
        n += 1
        print("caller=%s" % os.path.relpath(path, repo))
    print("callers=%d" % n)


def main(argv):
    ap = argparse.ArgumentParser(prog="cc-version-watch.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--state-dir", default=None)
    c.add_argument("--current")
    r = sub.add_parser("record")
    r.add_argument("--state-dir", default=None)
    r.add_argument("--version", required=True)
    r.add_argument("--report", required=True)
    b = sub.add_parser("builtin-callers")
    b.add_argument("--repo", default=".")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    if getattr(args, "state_dir", "") is None:
        args.state_dir = default_state_dir()
    try:
        {"check": cmd_check, "record": cmd_record, "builtin-callers": cmd_builtin_callers}[args.cmd](args)
    except Undecidable as e:
        print("cc-version-watch: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

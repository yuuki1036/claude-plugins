#!/usr/bin/env python3
"""cc-catch-up の無人モード（`--unattended`）の決定的な部分。GitHub issue #706.

  python3 cc-version-watch.py check [--state-dir DIR] [--current VER]
  python3 cc-version-watch.py record --version VER --report PATH [--state-dir DIR]
  python3 cc-version-watch.py builtin-callers [--repo DIR]
  python3 cc-version-watch.py feature-refs --changelog FILE --after VER --to VER [--repo DIR]
  python3 cc-version-watch.py app-tools list [--repo DIR]
  python3 cc-version-watch.py app-tools compare --kind unattended|interactive --observed FILE [--repo DIR]
                                                [--state-dir DIR] [--record [--report PATH]] [--today YYYY-MM-DD]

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
feature-refs: CHANGELOG（`## <版>` の見出しと `- ` の項目の生の本文）のうち、after より後で to までの版の項目が触れる
  機能の名前を、作業 repo のプラグインの記述から探して JSON で出す（GitHub issue #740）。
  {after, to, covered_to, depends, items: [{version, text, terms, plugins: [{plugin, files, file_count}]}],
   premises: [{version, text, places: [{plugin, at}]}]}
  covered_to は読み終えたと記録してよい版: to 以上の見出しがあれば to、無ければ範囲の中で最も新しい見出し、それも無ければ
  null（to がまだ載っていない）。after と to が同じ版なら items は空。depends は repo が頼る名前の数で、範囲によらない。
  premises は版を書いて挙動を前提にした文（to 以上の版で確かめたものは除く）で、項目との照合は呼び出し側がする。
app-tools list: 作業 repo が名前で呼ぶデスクトップアプリのツール（`mcp__ccd_*`）を `tool=` で、最後に `tools=N` を出す。
app-tools compare: observed を、同じ repo・同じ kind の前回の記録（`cc-catch-up-app-tools.json`）と比べて JSON で出す。
  observed は {"<ツール名>": {"required": [...], "properties": [...]} か、引いて見つからなければ null}。参照中の全ツールが要る。
  {status: no-refs|none-visible|same|changed, recorded, last_compared, changes, not_compared}。unattended の changed には
  report_path も付く。
  必須の引数の増減と引数の消滅は、見つけた回に出す。SEEN_DAYS 日以上見えたことのあるツールが見えなくなったら、日付の違う
  MISS_DAYS 回続いたときに 1 度だけ出す（回の種類でツールの集まりが違い、接続の失敗でも見えなくなるので、見えない 1 回を
  「消えた」と扱わない）。1 つも見えない回はツールごとの回数に入れず、同じ条件で kind=none-visible の変化を 1 度だけ出す。
  same はその場で記録する。changed は --record を付けた回だけ記録する（知らせる前に基準を進めない）。unattended の
  --record には、書いたレポートの --report が要る。status が none-visible の回は、見えない日の数だけを記録する。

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
APP_TOOLS_NAME = "cc-catch-up-app-tools.json"
APP_TOOLS_SCHEMA = 1
#: 使い方は冒頭の app-tools compare。SEEN_DAYS を置くのは、対話の回を 1 度だけ unattended として手で回すと、
#: 無人の回に元から出ないツールが記録に入るため
MISS_DAYS, SEEN_DAYS = 3, 2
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

#: feature-refs と app-tools が見る場所。builtin-callers と違い、名前で頼る箇所は hook の matcher や mod にもある
FEATURE_DIRS = CALLER_DIRS | frozenset(("scripts", "hooks", "rules"))
FEATURE_EXTS = (".md", ".sh", ".py", ".ts", ".tsx", ".mts", ".js", ".jsx", ".mjs", ".cjs", ".json")
#: 単語の境界。`\b` は日本語も単語の文字とみなすので「前にListAgents」に一致しない
_B, _E = r"(?<![A-Za-z0-9_])", r"(?![A-Za-z0-9_])"
CAMEL_RE = re.compile(_B + r"[A-Z][a-z]+(?:[A-Z][a-z]+)+" + _E)
ENV_RE = re.compile(_B + r"CLAUDE_[A-Z0-9_]*[A-Z0-9]" + _E)
#: `Agent` や `Read` は文中の普通の語と区別できないので、「Agent tool」「Read and Grep tools」の形だけを名前として扱う
NAMED_TOOL_RE = re.compile(
    _B + r"((?:[A-Z][A-Za-z]+(?:, and |, or |, | and | or | ?/ ?|・|、|と))*[A-Z][A-Za-z]+) ?(?:tools?|ツール)" + _E)
CLI_RE = re.compile(_B + r"claude ([a-z][a-z-]*)(?: ([a-z][a-z-]*))?" + _E)
#: 引数を配列で渡す呼び出し（`["claude", "plugin", "list"]`・`spawn("claude", ["plugin", "list"])`）
ARGV_RE = re.compile(r"""["']claude["'],\s*\[?\s*["']([a-z][a-z-]*)["'](?:,\s*["']([a-z][a-z-]*)["'])?""")
APP_TOOL_RE = re.compile(_B + r"mcp__ccd_[a-z0-9_]*?[a-z0-9]__[a-z0-9_]*[a-z0-9]" + _E)
#: feature-refs で数えない名前。hook のイベントとプラグインの変数は、cc-catch-up の Phase 2 で Hook / Variable に
#: 分類され、Phase 4 で全プラグインと突き合わせる。新しいイベントをここに足し忘れても、項目が余分に出るだけ
COVERED_ELSEWHERE = frozenset((
    "SessionStart", "SessionEnd", "UserPromptSubmit", "UserPromptExpansion", "PreToolUse", "PostToolUse",
    "PostToolUseFailure", "PostToolBatch", "PermissionRequest", "PermissionDenied", "StopFailure", "SubagentStart",
    "SubagentStop", "PreCompact", "PostCompact", "TaskCreated", "TaskCompleted", "TeammateIdle", "ConfigChange",
    "CwdChanged", "DirectoryAdded", "FileChanged", "MessageDisplay", "PreModelSwitch", "PostModelSwitch",
    "InstructionsLoaded", "WorktreeCreate", "WorktreeRemove", "ElicitationResult",
    "CLAUDE_PLUGIN_ROOT", "CLAUDE_PLUGIN_DATA", "CLAUDE_PROJECT_DIR"))
#: premises に出す文の長さの上限
EXCERPT = 300
PREMISE_RE = re.compile(_B + r"(?:CC|Claude Code) ?v?([0-9]+\.[0-9]+\.[0-9]+)(?![0-9])")
#: 「v2.1.141+」は、CHANGELOG に見出しのある版だけを CC の版と読む（プラグインの版も同じ形で書かれる）
BARE_PREMISE_RE = re.compile(_B + r"v([0-9]+\.[0-9]+\.[0-9]+)\+")
COMMENT_LINE_RE = re.compile(r"\s*(#+|//+|\*)(?:\s|$)")
HEADING_RE = re.compile(r"##\s+\[?v?([0-9]+\.[0-9]+\.[0-9]+)(?![0-9.])")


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


def write_json_atomic(target, data, what):
    tmp = None
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(target), prefix=".tmp-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, target)
        tmp = None
    except OSError as e:
        raise Undecidable("%sを書けない: %s" % (what, e))
    finally:
        if tmp is not None and os.path.exists(tmp):
            os.unlink(tmp)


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
    elif version_tuple(cur) < version_tuple(base):  # mutation-ok: 同じ版は直前の分岐が受ける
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
    write_json_atomic(target, data, "無人の記録")
    print("recorded=%s" % target)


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


def candidate_files(repo, exts=(".md",) + SCRIPT_EXTS):
    try:
        # --others: commit 前の新しいスキルも呼び出し元に数える（.gitignore した物は除く）
        r = subprocess.run(["git", "-C", repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                            "--"] + ["*" + x for x in exts], capture_output=True)
    except OSError:
        r = None
    if r is not None and r.returncode == 0:
        return [os.path.join(repo, p) for p in r.stdout.decode("utf-8", "replace").split("\0") if p]
    if os.path.exists(os.path.join(repo, ".git")):
        raise Undecidable("git ls-files が失敗した: %s" % (r.stderr.decode("utf-8", "replace").strip() if r else "git が無い"))
    out = []
    for d, dirs, files in os.walk(repo):
        dirs[:] = [x for x in dirs if x != ".git"]
        out.extend(os.path.join(d, n) for n in files if n.endswith(exts))
    return sorted(out)


def cmd_builtin_callers(args):
    repo = repo_dir(args.repo)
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


def repo_dir(arg):
    repo = os.path.abspath(arg)
    if not os.path.isdir(repo):
        raise Undecidable("--repo が dir でない: %s" % arg)
    return repo


def feature_files(repo):
    """(相対パス, プラグイン名か None, 本文) を返す. harness-keeper 自身は builtin-callers と同じ理由で除く."""
    for path in sorted(set(candidate_files(repo, FEATURE_EXTS))):
        rel = os.path.relpath(path, repo)
        dirs = rel.split(os.sep)[:-1]
        if not FEATURE_DIRS.intersection(dirs) or (NON_CALLER_DIRS | NON_SCRIPT_DIRS).intersection(dirs):
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        plugin = plugin_name_of(path, repo)
        if plugin != SELF_PLUGIN:
            yield rel, plugin, text


def names_in(text):
    out = set(CAMEL_RE.findall(text)) | set(ENV_RE.findall(text))
    for run in NAMED_TOOL_RE.findall(text.replace("`", "")):
        out.update("%s tool" % w for w in re.findall(r"[A-Za-z]+", run) if re.fullmatch(r"[A-Z][a-z]+", w))
    return out - COVERED_ELSEWHERE


def file_terms(text):
    """ファイルにある名前の候補. 普通の語も混ざるので、vocabulary と突き合わせて使う."""
    out = names_in(text)
    for first, second in CLI_RE.findall(text) + ARGV_RE.findall(text):
        # `claude plugin list` を呼ぶなら、`claude plugin` 全般の項目にも当たる
        out.update(("claude %s" % first, "claude %s %s" % (first, second)) if second else ("claude %s" % first,))
    return out


def item_terms(text):
    """CHANGELOG の項目にある名前. ファイル側と違い `claude plugin prune` を `claude plugin` に広げない."""
    out = names_in(text)
    for code in re.findall(r"`([^`]+)`", text):
        # 行内コードの先頭だけを見る（地の文の「claude is …」をサブコマンドと読まない）
        m = CLI_RE.match(code)
        if m:
            out.add(" ".join(("claude",) + tuple(x for x in m.groups() if x)))
    return out


def parse_changelog(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError as e:
        raise Undecidable("CHANGELOG を読めない: %s" % e)
    versions, items, cur = [], [], None
    for line in lines:
        m = HEADING_RE.match(line)
        if m:
            cur = m.group(1)
            versions.append(cur)
        elif line.startswith("## "):
            cur = None
        elif cur is not None and re.match(r"\s*[-*] ", line):
            items.append((cur, line.strip()[2:].strip()))
    if not versions:
        raise Undecidable("CHANGELOG に版の見出しが無い: %s" % path)
    return versions, items


def declared_tools(text):
    """作業 repo の記述がツール名として宣言した語（frontmatter の tools 系の欄と一覧の行、hook の matcher）."""
    front = re.match(r"---\n(.*?)\n---", text, re.S)
    out = set()
    if front:
        # `Bash(git:*)` は括弧の前を名前とする
        body = re.sub(r"\([^)\n]*\)", "", front.group(1))
        out.update(re.findall(r"(?m)^\s*- [\"']?([A-Z][A-Za-z]+)[\"']?\s*$", body))
        for value in re.findall(r"(?mi)^[a-z-]*tools:(.*)$", body):
            out.update(re.findall(_B + r"[A-Z][A-Za-z]+" + _E, value))
    for matcher in re.findall(r'"matcher"\s*:\s*"([^"]*)"', text):
        out.update(re.findall(r"[A-Z][A-Za-z]+", matcher))
    return out


def vocabulary(items, texts):
    """CHANGELOG 全体から、Claude Code の機能の名前と読める語を集める.

    CamelCase と「X tool」は、CHANGELOG がその語だけの行内コードで書いたか、作業 repo の記述（texts）がツール名として
    宣言したものに限る。製品名（GitHub・PowerShell）や普通の語（The tool）を、名前の表を持たずに落とすため。
    CHANGELOG だけで決めると、行内コードで書かれたことの無い名前（Skill・TodoWrite）が落ちる。記述の行内コードは
    「X tool」にだけ認める（CamelCase に認めると、`GitHub` と書いただけの repo で GitHub の項目が並ぶ）。
    """
    coded, seen = set().union(*map(declared_tools, texts)), set()
    ticked = set().union(*(re.findall(r"`([A-Z][a-z]+)`", t) for t in texts))
    for _, text in items:
        coded.update(re.findall(r"`([^`]+)`", text))
        seen |= item_terms(text)
    return {t for t in seen if t.startswith(("claude ", "CLAUDE_"))
            or (t[:-len(" tool")] in coded | ticked if t.endswith(" tool") else t in coded and not t.endswith("Error"))}


def text_blocks(text, join_comments):
    """[(行番号, 行)] のまとまりを返す. join_comments なら、同じ記号の行コメントが続く間を 1 つにする.

    折り返しかどうかは見分けないので、句点の無い独立した行もつながる。
    """
    block, mark = [], None
    for no, line in enumerate(text.splitlines(), 1):
        m = COMMENT_LINE_RE.match(line) if join_comments else None
        body = line[m.end():].strip() if m else line
        if block and not (m and body and m.group(1) == mark):
            yield block
            block = []
        block.append((no, body))
        mark = m.group(1) if m and body else None
    if block:
        yield block


def premise_sentences(text, versions, join_comments):
    """版を書いた文を (行番号, 版, 文, 文の中の版の位置) で返す. 文に版が複数あれば新しい方を取る."""
    for block in text_blocks(text, join_comments):
        joined, starts = "", []
        for no, body in block:
            if joined and joined[-1].isascii() and body[:1].isascii():
                joined += " "
            starts.append((len(joined), no))
            joined += body
        pos = 0
        for sentence in joined.split("。"):
            found = [(m.group(1), m.start()) for m in PREMISE_RE.finditer(sentence)]
            found += [(m.group(1), m.start()) for m in BARE_PREMISE_RE.finditer(sentence) if m.group(1) in versions]
            if found:
                ver, at = max(found, key=lambda f: version_tuple(f[0]))
                no = [n for start, n in starts if start <= pos + at][-1]
                body = re.sub(r"^[\s#/*>:|-]+", "", sentence)
                yield no, ver, body.rstrip(), at - (len(sentence) - len(body))
            pos += len(sentence) + 1


def excerpt(sentence, at):
    """長い文は、版の位置（at）が入るように切り出す."""
    if len(sentence) <= EXCERPT:
        return sentence
    start = max(0, min(at - EXCERPT // 2, len(sentence) - EXCERPT))
    end = start + EXCERPT
    return ("…" if start else "") + sentence[start:end] + ("…" if end < len(sentence) else "")


def cmd_feature_refs(args):
    for name in ("after", "to"):
        if not VERSION_RE.fullmatch(getattr(args, name)):
            raise Undecidable("--%s の形が違う: %s" % (name, getattr(args, name)))
    after, to = version_tuple(args.after), version_tuple(args.to)
    if after > to:
        raise Undecidable("--after が --to より新しい")
    repo = repo_dir(args.repo)
    versions, items = parse_changelog(args.changelog)
    files = list(feature_files(repo))
    vocab = vocabulary(items, [text for _, _, text in files])
    refs, premises = {}, {}
    for rel, plugin, text in files:
        for t in file_terms(text) & vocab:
            refs.setdefault(t, {}).setdefault(plugin, []).append(rel)
        for no, ver, sentence, at in premise_sentences(text, set(versions), not rel.endswith(".md")):
            if version_tuple(ver) >= to:
                continue
            # 同じ注記の複製は、issue 番号と空白だけが違うことが多い
            key = (ver, re.sub(r"\s+", "", re.sub(r"/?\s*(?:GitHub )?(?:issue )?#[0-9]+", "", sentence)))
            entry = premises.setdefault(key, {"version": ver, "text": excerpt(sentence, at), "places": []})
            entry["places"].append({"plugin": plugin, "at": "%s:%d" % (rel, no)})
    newest = max(versions, key=version_tuple)
    in_range = [v for v in versions if after < version_tuple(v) <= to]
    # CHANGELOG に見出しが作られない版もある。より新しい見出しがあれば、to はもう載らないとみなす
    covered = args.to if version_tuple(newest) >= to else max(in_range, key=version_tuple) if in_range else None
    rows = []
    for ver, text in items:
        terms = sorted(item_terms(text) & set(refs)) if after < version_tuple(ver) <= to else []
        if not terms:
            continue
        hit = {}
        for t in terms:
            for plugin, paths in refs[t].items():
                hit.setdefault(plugin, set()).update(paths)
        rows.append({"version": ver, "text": text, "terms": terms,
                     "plugins": [{"plugin": p, "files": sorted(hit[p])[:3], "file_count": len(hit[p])}
                                 for p in sorted(hit, key=lambda p: p or "")]})
    print(json.dumps({"after": args.after, "to": args.to,
                      "covered_to": covered, "depends": len(refs),
                      "items": rows, "premises": [premises[k] for k in sorted(premises, key=lambda k: (
                          version_tuple(k[0]), k[1]))]}, ensure_ascii=False, indent=1))


def app_tool_refs(repo):
    refs = {}
    for rel, _, text in feature_files(repo):
        for name in set(APP_TOOL_RE.findall(text)):
            refs.setdefault(name, []).append(rel)
    return refs


def cmd_app_tools_list(args):
    refs = app_tool_refs(repo_dir(args.repo))
    for name in sorted(refs):
        print("tool=%s" % name)
    print("tools=%d" % len(refs))


def read_observed(path, refs):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise Undecidable("--observed を読めない: %s" % e)
    if not isinstance(data, dict):
        raise Undecidable("--observed が JSON の object でない")
    lacking = sorted(set(refs) - set(data))
    if lacking:
        raise Undecidable("--observed に引いた結果の無いツールがある: %s" % ", ".join(lacking))
    out = {}
    for name in refs:
        v = data[name]
        if v is not None:
            if not isinstance(v, dict) or not all(
                    isinstance(v.get(k), list) and all(isinstance(x, str) for x in v[k])
                    for k in ("required", "properties")):
                raise Undecidable("--observed の %s に required と properties の一覧が無い" % name)
            v = {k: sorted(set(v[k])) for k in ("required", "properties")}
        out[name] = v
    return out


def repo_key(repo):
    """記録を分ける鍵. worktree どうしは同じ repo とみなし、repo の中の別の dir は分ける（git の無い dir はそのパス）."""
    try:
        r = subprocess.run(["git", "-C", repo, "rev-parse", "--git-common-dir", "--show-prefix"],
                           capture_output=True, text=True)
    except OSError:
        return os.path.realpath(repo)
    if r.returncode != 0:
        return os.path.realpath(repo)
    common, prefix = r.stdout.split("\n")[:2]
    return os.path.realpath(os.path.join(repo, common)) + (":" + prefix if prefix else "")


def read_app_tools(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if data["schema_version"] != APP_TOOLS_SCHEMA:
            raise ValueError("schema_version が %s でない" % APP_TOOLS_SCHEMA)
        for kind in [k for kinds in data["repos"].values() for k in kinds.values()]:
            datetime.date.fromisoformat(kind["last_compared"])
            if not (isinstance(kind["blind_days"], int) and isinstance(kind["blind_notified"], bool)
                    and "last_blind" in kind):
                raise ValueError("見えない日の記録の形が違う")
            for t in kind["tools"].values():
                if not (all(isinstance(t[k], list) and all(isinstance(x, str) for x in t[k])
                            for k in ("required", "properties"))
                        and isinstance(t["seen_days"], int) and isinstance(t["misses"], int)
                        and isinstance(t["notified"], bool) and "last_seen" in t and "last_miss" in t):
                    raise ValueError("ツールの記録の形が違う")
        return data["repos"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise Undecidable("%s を読めない: %r" % (path, e))


def compare_tools(prev, observed, today):
    """(次の記録, 知らせる変化, 今回見えず比べていないツール) を返す. prev は書き換えない."""
    tools, changes, unseen = {}, [], []
    for name in sorted(observed):
        now, old = observed[name], prev.get(name)
        if now is not None:
            days = old["seen_days"] + (old["last_seen"] != today) if old else 1
            tools[name] = dict(now, seen_days=days, last_seen=today, misses=0, last_miss=None, notified=False)
            if old:
                diff = {"required_added": sorted(set(now["required"]) - set(old["required"])),
                        "required_removed": sorted(set(old["required"]) - set(now["required"])),
                        "properties_removed": sorted(set(old["properties"]) - set(now["properties"]))}
                if any(diff.values()):
                    changes.append(dict({"tool": name, "kind": "params"}, **diff))
            continue
        unseen.append(name)
        if old:
            cur = tools[name] = dict(old)
            if old["seen_days"] >= SEEN_DAYS and old["last_miss"] != today:
                cur.update(misses=old["misses"] + 1, last_miss=today)
            if cur["misses"] >= MISS_DAYS and not cur["notified"]:
                cur["notified"] = True
                changes.append({"tool": name, "kind": "missing", "last_seen": cur["last_seen"], "days": cur["misses"]})
    return tools, changes, unseen


def compare_blind(prev, today):
    """1 つも見えない回の (次の記録, 知らせる変化) を返す. SEEN_DAYS 日以上見えたツールが 1 つも無いうちは数えない."""
    cur = dict(prev)
    if any(t["seen_days"] >= SEEN_DAYS for t in prev["tools"].values()) and prev["last_blind"] != today:
        cur.update(blind_days=prev["blind_days"] + 1, last_blind=today)
    if cur["blind_days"] < MISS_DAYS or cur["blind_notified"]:
        return cur, []
    cur["blind_notified"] = True
    return cur, [{"tool": None, "kind": "none-visible", "last_seen": prev["last_compared"], "days": cur["blind_days"]}]


def cmd_app_tools_compare(args):
    try:
        today = datetime.date.fromisoformat(args.today or datetime.date.today().isoformat()).isoformat()
    except ValueError:
        raise Undecidable("--today の形が違う: %s" % args.today)
    repo = repo_dir(args.repo)
    refs = app_tool_refs(repo)
    out = {"status": "no-refs", "recorded": False, "last_compared": None, "changes": [], "not_compared": []}
    if refs:
        state_dir = os.path.abspath(args.state_dir)
        target = os.path.join(state_dir, APP_TOOLS_NAME)
        observed = read_observed(args.observed, refs)
        repos = read_app_tools(target)
        kinds = repos.setdefault(repo_key(repo), {})
        sighted = {"blind_days": 0, "last_blind": None, "blind_notified": False}
        prev = kinds.get(args.kind, dict(sighted, last_compared=None, tools={}))
        out["last_compared"] = prev["last_compared"]
        if any(observed.values()):
            tools, changes, unseen = compare_tools(prev["tools"], observed, today)
            cur = dict(sighted, last_compared=today, tools=tools)
            out.update(status="same", not_compared=unseen)
        else:
            cur, changes = compare_blind(prev, today)
            out.update(status="none-visible", not_compared=sorted(refs))
        for c in changes:
            files = refs[c["tool"]] if c["tool"] else sorted(set().union(*refs.values()))
            c.update(files=files[:3], file_count=len(files))
        if changes:
            out.update(status="changed", changes=changes)
        unattended = args.kind == "unattended"
        if changes and unattended:
            reports = os.path.join(state_dir, "reports")
            try:
                os.makedirs(reports, exist_ok=True)
            except OSError as e:
                raise Undecidable("%s を作れない: %s" % (reports, e))
            out["report_path"] = os.path.join(reports, "%s-app-tools.md" % today)
        if changes and args.record and unattended and not (args.report and os.path.isfile(args.report)):
            raise Undecidable("知らせるレポートのファイルが無いので記録しない: %s" % args.report)
        if cur != prev and (args.record or not changes):
            kinds[args.kind] = cur
            write_json_atomic(target, {"schema_version": APP_TOOLS_SCHEMA, "repos": repos}, "アプリのツールの記録")
            out["recorded"] = True
    print(json.dumps(out, ensure_ascii=False, indent=1))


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
    f = sub.add_parser("feature-refs")
    f.add_argument("--repo", default=".")
    f.add_argument("--changelog", required=True)
    f.add_argument("--after", required=True)
    f.add_argument("--to", required=True)
    a = sub.add_parser("app-tools").add_subparsers(dest="app_cmd", required=True)
    al = a.add_parser("list")
    al.add_argument("--repo", default=".")
    ac = a.add_parser("compare")
    ac.add_argument("--repo", default=".")
    ac.add_argument("--state-dir", default=None)
    ac.add_argument("--kind", required=True, choices=("unattended", "interactive"))
    ac.add_argument("--observed", required=True)
    ac.add_argument("--record", action="store_true")
    ac.add_argument("--report")
    ac.add_argument("--today")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    if getattr(args, "state_dir", "") is None:
        args.state_dir = default_state_dir()
    try:
        {"check": cmd_check, "record": cmd_record, "builtin-callers": cmd_builtin_callers,
         "feature-refs": cmd_feature_refs, "list": cmd_app_tools_list,
         "compare": cmd_app_tools_compare}[getattr(args, "app_cmd", args.cmd)](args)
    except Undecidable as e:
        print("cc-version-watch: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

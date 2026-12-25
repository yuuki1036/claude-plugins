#!/usr/bin/env python3
"""読んだ skill の版を記録し、新しい版が入ったら読み直すよう知らせる（GitHub issue #416）.

入口は stale-skill.sh（前段の判定はそちら）。stdin に hook の payload、argv[1] にモード。

- record: PostToolUse の Read / Skill から、このセッションが読んだ版を記録する。stdout には何も書かない
  （PostToolUse の stdout が漏れると、プラグインのファイルを Read するたびに注入される）
- prompt / session-start: 記録とインストール済みの版を比べ、違うものを plain stdout で知らせる。
  同じ (プラグイン, 新しい版) は 1 回だけ。compaction の後（SessionStart の compact）は通知も消えているので、もう一度出す
- session-start が fork で届いたら状態ファイルを作り、親が読んだ版を、transcript が書かれた後の hook で拾う
  （adopt_fork_transcript）。デスクトップアプリの fork は resume として届くので、状態ファイルが無く
  transcript が別のセッションから写されたもの（copied_transcript）なら、同じ取り込みを通す

どの失敗も黙って exit 0 にする（hook の失敗でセッションを止めない）。
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import sys
from pathlib import Path

# パストラバーサル防止を兼ねる（状態ファイル名に使う）。stale-skill.sh の前段の grep と同じ文字種にする
SID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
# .../plugins/cache/<marketplace>/<plugin>/<version>/<版の中のファイル>
CACHE_RE = re.compile(r"/plugins/cache/([^/]+)/([^/]+)/([^/]+)/(.+)$")
SKILL_RE = re.compile(r"^skills/([^/]+)/SKILL\.md$")
# Skill tool が skill の本文を注入した transcript の行の先頭（パスは .../skills/<name> まで。
# CLAUDE_CONFIG_DIR に空白があってもよいよう、パスは行末まで取る）
SKILL_BASE = "Base directory for this skill: "
SKILL_BASE_RE = re.compile(re.escape(SKILL_BASE) + r"([^\n]*/skills/[^/\n]+?)[ \t]*(?:\n|$)")
# invoked_skills の content の行頭にある Base directory（content の 1 行目とは限らない）
SKILL_BASE_LINE_RE = re.compile(r"(?m)^" + SKILL_BASE_RE.pattern)
# compaction の後の transcript に残る attachment のうち、親が読んだ版を持つもの（GitHub issue #541）
ATTACHMENT_MARKERS = ('"compact_file_reference"', '"invoked_skills"')
HEADING_RE = re.compile(r"^## \[([^\]]+)\]")
SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)")
CHANGELOG_LIMIT = 5
# 写された transcript かを見るのは先頭のこの行数まで（sessionId の無い行が先頭に並ぶことがある）。
# stale-skill.sh の前段の head -n と揃える
COPIED_HEAD_LINES = 5
SCHEMA_VERSION = 1

GUIDE = (
    "読み直したら、新しい版で足された手順のうち今の作業に効くもの（前段の確認・名前の直しなど）は、"
    "利用者に確かめずに先に済ませてから続ける。後から戻しにくい変更（設定やデータの移行など）だけは利用者に聞く。"
)


# 状態の置き場所は stale-skill.sh の DIR と揃える（bash の前段が見つけられないと通知だけが黙って消える）
def config_dir() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env) if env else Path.home() / ".claude"


def state_path(sid: object) -> Path | None:
    if not isinstance(sid, str) or not SID_RE.match(sid):
        return None
    return config_dir() / "plugin-manager" / "sessions" / f"{sid}.json"


def load_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def load_state(path: Path) -> dict | None:
    """形の違う状態（壊れた・別の schema_version）は None。値の型が崩れた記録は捨てて読む."""
    data = load_json(path)
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        return None
    plugins = data.get("plugins") if isinstance(data.get("plugins"), dict) else {}
    for key, rec in list(plugins.items()):
        if not isinstance(rec, dict):
            del plugins[key]
            continue
        if not isinstance(rec.get("version", ""), str):
            del rec["version"]
        if "skills" in rec:
            skills = rec["skills"] if isinstance(rec["skills"], dict) else {}
            rec["skills"] = {k: v for k, v in skills.items() if isinstance(v, str)}
        if "skills_from_skill" in rec:
            names = rec["skills_from_skill"] if isinstance(rec["skills_from_skill"], list) else []
            rec["skills_from_skill"] = [n for n in names if isinstance(n, str)]
        if "version_candidates" in rec:
            rec["version_candidates"] = str_list(rec["version_candidates"])
        if "skill_candidates" in rec:
            cands = rec["skill_candidates"] if isinstance(rec["skill_candidates"], dict) else {}
            rec["skill_candidates"] = {k: str_list(v) for k, v in cands.items()}
    data["plugins"] = plugins
    if not isinstance(data.get("notified"), dict):
        data["notified"] = {}
    return data


def str_list(value: object) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def new_state(sid: str) -> dict:
    return {"schema_version": SCHEMA_VERSION, "session_id": sid, "plugins": {}, "notified": {}}


def lock(path: Path):
    """同じターンの並列の Read で PostToolUse が重なると、読んで書くあいだに片方の記録が消えるので排他する."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path.parent / ".lock", os.O_CREAT | os.O_RDWR, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)  # mutation-ok: 呼び出し元はどれも先に lock() が parents=True で親を作っている
    # stale-skill.sh の掃除はこの `.*.tmp` の形を前提に書きかけを消す
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    # ensure_ascii は既定（True）のまま。False だと payload の `\ud800` のような対のないサロゲートが
    # utf-8 に符号化できず、その回の記録ごと落ちる（GitHub issue #455）
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def load_installed() -> dict | None:
    """plugins の値が entry の list の形（installed_plugins.json の version 2）だけを受け付ける."""
    data = load_json(config_dir() / "plugins" / "installed_plugins.json")
    if not isinstance(data, dict) or not isinstance(data.get("plugins"), dict):
        return None
    out = {}
    for key, entries in data["plugins"].items():
        if not isinstance(entries, list):
            return None
        valid = [e for e in entries if isinstance(e, dict) and isinstance(e.get("version"), str)]
        if valid:
            out[key] = valid
    return out


def pick_entry(entries: list[dict]) -> dict:
    """scope が user の entry を優先する（project scope は別の repo の分かもしれない）."""
    for e in entries:
        if e.get("scope") == "user":
            return e
    return entries[0]


def keep_recorded(rec: dict, ver: str, skill: str | None, pending: bool) -> None:
    """記録済みの版は上書きせず、まだ無いものだけ書く（Skill の呼び出しと subagent の Read）.

    どちらも main がその版を読んだ証拠ではない。fork の取り込み（adopt_fork_transcript）が transcript の版より
    優先しないよう、取り込み前（pending）の記録にだけ印を付ける（印の名前は Skill 由来だが、状態ファイルの形を
    変えないので改名しない）
    """
    if "version" not in rec and "version_candidates" not in rec:
        rec["version"] = ver
        if pending:
            rec["version_from"] = "skill"
    if skill is not None:
        skills = rec.setdefault("skills", {})
        if skill not in skills and skill not in rec.get("skill_candidates", {}):
            skills[skill] = ver
            if pending:
                rec.setdefault("skills_from_skill", []).append(skill)


def record(payload: dict, state: dict, installed: dict | None) -> bool:
    tool = payload.get("tool_name")
    tin = payload.get("tool_input")
    if not isinstance(tin, dict):
        return False
    plugins = state["plugins"]
    if tool == "Read":
        path = tin.get("file_path")
        if not isinstance(path, str):
            return False
        parsed = parse_cache_path(path)
        if not parsed:
            return False
        key, ver, skill = parsed
        rec = plugins.setdefault(key, {})
        # subagent・in-process teammate の Read も main と同じ session_id で届く（GitHub issue #542）。
        # 記録は続ける（パスだけ渡されて agent が読んだ skill の記録が抜けないように）が、main が読んだ版は上書きしない。
        # payload を JSON として読むので、読んだファイルの中身に出る "agent_id" の字面には当たらない
        agent = payload.get("agent_id")
        if isinstance(agent, str) and agent:
            keep_recorded(rec, ver, skill, bool(state.get("fork_pending")))
            return True
        rec["version"] = ver
        rec.pop("version_from", None)
        rec.pop("version_candidates", None)
        if skill is not None:
            rec.setdefault("skills", {})[skill] = ver
            rec.get("skill_candidates", {}).pop(skill, None)
            if skill in rec.get("skills_from_skill", []):
                rec["skills_from_skill"].remove(skill)
        return True
    if tool == "Skill":
        name = tin.get("skill")
        if not isinstance(name, str) or ":" not in name or installed is None:
            return False
        plugin, skill = name.split(":", 1)
        keys = [k for k in installed if k.startswith(f"{plugin}@")]
        # 同じ名前のプラグインが 2 つの marketplace にあると、どちらを読んだか決められない
        if len(keys) != 1 or not skill:
            return False
        entry = pick_entry(installed[keys[0]])
        ver = entry["version"]
        rec = plugins.setdefault(keys[0], {})
        # Read で記録した版を上書きしない。Skill の時点の installed は、更新済み・未再起動の
        # セッションでは実際に注入された版より新しいことがある
        # command だけの名前（SKILL.md が無い）は skills に入れない。入れると読み直す先の無い
        # skill として外され、プラグイン単位の判定まで止まる
        install_path = entry.get("installPath")
        has_md = isinstance(install_path, str) and (Path(install_path) / "skills" / skill / "SKILL.md").is_file()
        keep_recorded(rec, ver, skill if has_md else None, bool(state.get("fork_pending")))
        return True
    return False


def adopt_fork_transcript(payload: dict, state: dict) -> bool:
    """fork したセッションの transcript に写った親の会話から、親が読んだ版を記録する（GitHub issue #487）.

    SessionStart の入力に親の session_id は無いので、親の状態ファイルは引けない。fork 先の transcript
    には親の会話が写っているが、SessionStart と最初の UserPromptSubmit の時点ではまだ書かれていない
    （CC 2.1.328 の `claude -p --resume --fork-session` で実測）。そこで SessionStart(fork) で
    `fork_pending` を立て、transcript が現れた hook（SessionStart の時点で既にあればその場）でここを 1 回通す。
    デスクトップアプリの fork は SessionStart(fork) を通らず、main が copied_transcript で見分けて
    fork_pending を立てる。
    CLI の 2 つの経路も測った（CC 2.1.337 / GitHub issue #541）:
    - 対話モードの `/branch`: SessionStart は fork で届き、その時点で fork 先の transcript は書き終わっている。
      親の Read の tool_use と Skill の注入行が写り（compaction の後の `/branch` でも compaction の前の行まで写る）、
      写した行の sessionId は fork 先の id に書き換わる。SessionStart のその場で取り込める
    - compaction の後の `--resume <id> --fork-session`: 冒頭の `claude -p --resume --fork-session` と同じく、
      SessionStart と最初の UserPromptSubmit の時点では transcript が無い。fork 先は compact_boundary から始まり、
      compaction の前の行は attachment にしか残らない（attachment_reads）
    拾うのは、プラグインのキャッシュのファイルへの Read と、Skill tool が注入した skill の
    `Base directory for this skill: <パス>` の行（パスに版が入っている）と、compaction が残した attachment
    （attachment_reads。transcript の Read が無いところだけ埋める / fill_from_attachments）。同名の command の本文の注入には
    パスが残らないので拾えない（今の installed で埋めると、更新後に fork した回の旧版を新しい版と取り違えて黙る）。
    親の session_id は状態ファイルに残さない（GitHub issue #630）。`--resume` / `--continue` では session_id が
    変わらず（公式 docs と CC 2.1.355 の実測）、自分の状態ファイルをそのまま引ける。デスクトップアプリの rewind では
    変わるが、CC 2.1.353 では SessionStart(fork) で届くのでここで拾える。CC 2.1.335 では SessionStart が来ず、写した行の
    sessionId も新しい id に書き換わっていて copied_transcript でも見分けられないので、記録を引き継げない
    返り値は state を書き換えたか。transcript がまだ無ければ何もせず、次の hook で試し直す
    """
    if not state.get("fork_pending"):
        return False
    tp = payload.get("transcript_path")
    if not isinstance(tp, str) or not os.path.isfile(tp):
        return False
    found: dict = {}
    late: list[str] = []
    with open(tp, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            # json.loads は該当しうる行にだけかける（数十 MB の transcript を 5 秒の timeout に収める）
            # 2 つの if に分けるのは、or を and にする変異（等価）を無くし、等価でない変異を印の無い行に置くため
            if "/plugins/cache/" not in line:
                continue  # mutation-ok(1): 速さのための前段。外しても後段の判定で同じ結果になる
            if '"tool_use"' not in line and SKILL_BASE not in line and not any(m in line for m in ATTACHMENT_MARKERS):
                continue  # mutation-ok(1): 上と同じ前段の読み飛ばし
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not isinstance(entry, dict):
                continue
            if entry.get("type") == "attachment" and isinstance(entry.get("attachment"), dict):
                late.extend(attachment_reads(entry["attachment"]))
            else:
                for path in transcript_reads(entry):
                    # 順に上書きするので、同じプラグインを何度か読んでいれば最後に読んだ版が残る
                    record({"tool_name": "Read", "tool_input": {"file_path": path}}, {"plugins": found}, None)
    fill_from_attachments(found, late)
    # fork した後に PostToolUse が記録した分は transcript の分より新しいので、そちらを勝たせる。
    # ただし Skill の記録の版は呼んだ時点の installed の値で、読み直した証拠ではないので、
    # transcript（attachment から埋めた分と、決めきれない候補を含む）に版があればそちらを残す（plugin 単位の version も
    # skill 単位も同じ）。Read の記録が勝つときは候補を消す（build_notices は version を候補より先に見るが、状態を小さく保つ）
    for key, rec in state["plugins"].items():
        base = found.setdefault(key, {})
        if "version" in rec and (
            rec.get("version_from") != "skill" or ("version" not in base and "version_candidates" not in base)
        ):
            base["version"] = rec["version"]
            base.pop("version_candidates", None)
        from_skill = set(rec.get("skills_from_skill", []))
        skills = base.setdefault("skills", {})
        cands = base.get("skill_candidates", {})
        for name, ver in rec.get("skills", {}).items():
            if name not in from_skill or (name not in skills and name not in cands):
                skills[name] = ver
                cands.pop(name, None)
        if not skills:
            del base["skills"]
        if "skill_candidates" in base and not cands:
            del base["skill_candidates"]
    state["plugins"] = found
    del state["fork_pending"]
    return True


def parse_cache_path(path: str) -> tuple[str, str, str | None] | None:
    """プラグインのキャッシュのパスを (`<plugin>@<marketplace>`, 版, skill 名か None) に分ける。キャッシュの外なら None."""
    m = CACHE_RE.search(path)
    if not m:
        return None
    mp, plugin, ver, rest = m.groups()
    sm = SKILL_RE.match(rest)
    return f"{plugin}@{mp}", ver, sm.group(1) if sm else None


def fill_from_attachments(found: dict, paths: list[str]) -> None:
    """compaction が残した attachment の版を、transcript の Read の記録が無いところにだけ埋める.

    attachment は compaction の時点でまとめて書かれた写しで、行の並びは読んだ順ではない（compact_file_reference は
    新しい順のことが多く、invoked_skills の content は skill を呼んだ時点の版）。行順に上書きすると、compaction の前に
    読み直した新しい版を古い版で消す。compaction の前の行も写る経路（`/branch`・デスクトップアプリの fork）では
    transcript の Read を優先する。attachment どうしで同じプラグイン・skill の版が割れたら、並びからは最後に読んだ版を
    決められないので、semver の最大を採る（版は上がる一方なので、最大が最後に読んだ版になる）。割れた版がどれも
    installed より古い回（1.0.0 → 1.1.0 と読み直した後に 1.2.0 が入った）も知らせられる。semver として読めない版が
    混じるか、最大の組に版が 2 つ以上ある（1.0.0-rc1 と 1.0.0）と、最後に読んだ版は決められない。そのときは
    候補（最大の組と、semver として読めない版。最大の組より古い semver の版は最後に読んだ版になりえないので外す）を
    記録し（version_candidates / skill_candidates）、古いかは build_notices が発言のたびに installed と比べて決める。
    取り込みの時点の installed で決めると、fork の後に入った更新を知らせられない
    """
    versions: dict = {}
    for path in paths:
        parsed = parse_cache_path(path)
        if not parsed:
            continue
        key, ver, skill = parsed
        versions.setdefault((key, None), set()).add(ver)
        if skill:
            versions.setdefault((key, skill), set()).add(ver)
    for (key, skill), vers in versions.items():
        newest = newest_group(vers)
        rec = found.setdefault(key, {})
        # semver として読めない版は読める版との前後を決められない。SEMVER_RE は前方一致で、1.0.0-rc1 と 1.0.0 は
        # 同じ組になるので、最大の組に版が 2 つ以上あってもどちらが新しいか決められない
        decided = len(newest) == 1 and all(semver(v) is not None for v in vers)
        cands = sorted(set(newest) | {v for v in vers if semver(v) is None})
        if skill is None:
            if "version" in rec:
                continue
            if decided or len(vers) == 1:
                rec["version"] = newest[0]
            else:
                rec["version_candidates"] = cands
        elif skill not in rec.get("skills", {}):
            if decided or len(vers) == 1:
                rec.setdefault("skills", {})[skill] = newest[0]
            else:
                rec.setdefault("skill_candidates", {})[skill] = cands


def newest_group(vers: set[str] | list[str]) -> list[str]:
    """semver として読める版の最大の組を辞書順で返す（読める版が無いときだけ全部）.

    先頭が、決めきれない候補の代表（最後に読んだ版に近い版）。通知の旧版と CHANGELOG の見出しの起点に使う
    """
    semvers = [(sv, v) for sv, v in ((semver(v), v) for v in vers) if sv is not None]
    if not semvers:
        return sorted(vers)
    top = max(sv for sv, _ in semvers)
    return sorted(v for sv, v in semvers if sv == top)


def copied_transcript(payload: dict) -> bool:
    """transcript が別のセッションから写されたものか（先頭の行の sessionId が自分のものでない）.

    デスクトップアプリの fork は、fork した時点で親の transcript を丸ごと新しいファイルへ写し（1 回で
    書き終わる。写した行の sessionId は親のまま）、最初の発言で CLI を `--resume=<fork 先の id>` で
    起動する（`--fork-session` は付かない）。SessionStart の source は fork にならず、fork 先には状態
    ファイルも無いので、ここで見分けて adopt_fork_transcript に回す（CC 2.1.330 のデスクトップアプリで
    実測。compaction の後の fork も、compaction の前の行まで写る / GitHub issue #517）
    """
    tp = payload.get("transcript_path")
    if not isinstance(tp, str) or not os.path.isfile(tp):
        return False
    with open(tp, encoding="utf-8", errors="replace") as fh:
        for _, line in zip(range(COPIED_HEAD_LINES), fh):
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict) and isinstance(entry.get("sessionId"), str):
                return entry["sessionId"] != payload.get("session_id")
    return False


def transcript_reads(entry: dict) -> list[str]:
    """transcript の 1 行から、読んだファイルのパスを返す（assistant の Read と、Skill が注入した行。attachment は attachment_reads）."""
    if not isinstance(entry.get("message"), dict):
        return []
    content = entry["message"].get("content")
    if not isinstance(content, list):
        return []
    out = []
    if entry.get("type") == "assistant":
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == "Read":
                tin = block.get("input")
                if isinstance(tin, dict) and isinstance(tin.get("file_path"), str):
                    out.append(tin["file_path"])
    # 利用者の発言に同じ字面が引用されても拾わないよう、CC が注入した行（isMeta）の先頭だけを見る
    elif entry.get("type") == "user" and entry.get("isMeta") is True:
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
                m = SKILL_BASE_RE.match(block["text"])
                if m:
                    out.append(f"{m.group(1)}/SKILL.md")
    return out


def attachment_reads(att: dict) -> list[str]:
    """compaction が残した attachment から、読んだファイルのパスを返す（GitHub issue #541）.

    `claude --resume <id> --fork-session` で compaction の後に fork すると、fork 先の transcript は compact_boundary
    から始まり、compaction の前の Read の tool_use も Skill が注入した行も写らない（CC 2.1.337 で実測）。残るのは
    次の 2 つだけなので、ここから版を拾う:
    - compact_file_reference: compaction の前に読んだファイル（最近のものから数件だけ。8 件読んだ回は 5 件だった）。
      `filename` に版つきのパスがある
    - invoked_skills: compaction の前に使った skill（`skills[]` の `name` は `<plugin>:<skill>`、`path` は版を持たない）。
      `content` の行頭に `Base directory for this skill:` があればそのパスを使う。無ければ、`content` に出る自分の
      プラグインのキャッシュのパスが 1 つの版だけのときにその版を使う（2 つ以上あればどれを読んだか決められない）。
      対話モードの compaction だけが書き、`claude -p` の compaction は書かない
    """
    kind = att.get("type")
    if kind == "compact_file_reference":
        name = att.get("filename")
        return [name] if isinstance(name, str) else []
    if kind != "invoked_skills" or not isinstance(att.get("skills"), list):
        return []
    out = []
    for item in att["skills"]:
        if not isinstance(item, dict) or not isinstance(item.get("content"), str):
            continue
        content = item["content"]
        m = SKILL_BASE_LINE_RE.search(content)
        if m:
            out.append(f"{m.group(1)}/SKILL.md")
            continue
        name = item.get("name")
        if not isinstance(name, str) or ":" not in name:
            continue
        plugin, skill = name.split(":", 1)
        if not plugin or not skill:
            continue
        found = set(re.findall(r"/plugins/cache/([^/\s]+)/" + re.escape(plugin) + r"/([^/\s]+)/", content))
        if len(found) == 1:
            mp, ver = found.pop()
            out.append(f"/plugins/cache/{mp}/{plugin}/{ver}/skills/{skill}/SKILL.md")
    return out


def semver(ver: str) -> tuple[int, int, int] | None:
    m = SEMVER_RE.match(ver)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def changelog_headings(install_path: str, old_versions: set[str]) -> list[str]:
    try:
        text = (Path(install_path) / "CHANGELOG.md").read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    seen: set[str] = set()
    parsed = [semver(v) for v in old_versions]
    oldest = min(parsed) if parsed and None not in parsed else None
    for line in text.splitlines():
        m = HEADING_RE.match(line)
        if not m:
            continue
        ver = m.group(1)
        # 古さを比べられない（semver でない旧版がある）ときだけ、並び順に頼って旧版の見出しで止める
        if ver in old_versions:
            seen.add(ver)
            if oldest is None and seen >= old_versions:
                break
        # Unreleased や版ラベルのままの見出しは、入っている版の変更ではない
        if not SEMVER_RE.match(ver):
            continue
        # 並び順に頼らず、一番古い旧版より新しい見出しを全部拾う。backport を時系列の位置に挟んだ
        # CHANGELOG では、旧版以下の見出しの下にも新しい見出しがある（GitHub issue #464）。
        # 旧版が複数ある（skill ごとに読んだ版が違う）ときは、新しい方の旧版の見出しも出す
        # （古い版で読んだ skill から見れば新しい変更）
        if oldest is not None and semver(ver) <= oldest:
            continue
        out.append(line.strip())
        if len(out) >= CHANGELOG_LIMIT:
            break
    return out


def build_notices(state: dict, installed: dict) -> list[str]:
    lines: list[str] = []
    notified = state["notified"]
    for key, rec in sorted(state["plugins"].items()):
        if not isinstance(rec, dict) or key not in installed:
            continue
        entries = installed[key]
        versions = {e["version"] for e in entries}
        entry = pick_entry(entries)
        new_ver = entry["version"]
        if notified.get(key) == new_ver:
            continue
        install_path = entry.get("installPath")
        if not isinstance(install_path, str):
            continue
        plugin = key.split("@", 1)[0]
        skills = rec.get("skills") if isinstance(rec.get("skills"), dict) else {}
        # 決めきれない候補（fill_from_attachments）は、どれも installed に無ければ、どれを最後に読んだにせよ古い。
        # どれかがあれば、それを最後に読んだかもしれないので古いとしない
        cands = rec.get("skill_candidates") if isinstance(rec.get("skill_candidates"), dict) else {}
        read = dict(skills)
        for s, vs in cands.items():
            if s not in read and vs and not set(vs) & versions:
                read[s] = newest_group(vs)[0]
        stale = {}
        for s, v in sorted(read.items()):
            if v in versions:
                continue
            # 新しい版でその skill が消えていれば、読み直す先が無い
            if (Path(install_path) / "skills" / s / "SKILL.md").is_file():
                stale[s] = v
        if stale:
            old = set(stale.values())
            body = [
                f"  - {plugin}:{s} → {install_path}/skills/{s}/SKILL.md" for s in stale
            ]
        else:
            # skill 単位で古いものが無くても、Read で読んだ旧版のファイル（references など）が残っていれば知らせる
            v = rec.get("version")
            vs = rec.get("version_candidates")
            if not v and vs and not set(vs) & versions:
                v = newest_group(vs)[0]
            if not isinstance(v, str) or not v or v in versions:
                continue
            old = {v}
            body = [f"  - {install_path}/skills/ の、使う skill の SKILL.md"]
        lines.append(f"- {plugin}: {', '.join(sorted(old))} → {new_ver}")
        lines.extend(body)
        headings = changelog_headings(install_path, old)
        if headings:
            lines.append("  更新内容（CHANGELOG の見出し）:")
            lines.extend(f"    {h}" for h in headings)
        notified[key] = new_ver
    if not lines:
        return []
    return [
        "[plugin-manager] このセッションで読んだ skill より新しい版のプラグインが入った。"
        "次にその skill を使う前に、下の SKILL.md（新しい版）を Read し直してから続ける。",
        *lines,
        GUIDE,
    ]


def notify(payload: dict, mode: str, path: Path, state: dict) -> None:
    # 発言のたびに更新し、Read の無い日が続く常設のセッションの記録を 14 日の掃除で消さない
    os.utime(path)
    rearm = False
    if mode == "session-start":
        source = payload.get("source")
        if source == "compact":
            rearm = True
        elif source not in ("resume", "fork"):
            return
    changed = adopt_fork_transcript(payload, state)
    if changed and not state["plugins"]:
        # 前段（stale-skill.sh）は状態ファイルがあれば python を起動するので、記録の無いファイルを残さない
        # （写された transcript の経路だけは main が残し直す。理由はそちら）
        path.unlink(missing_ok=True)  # mutation-ok: 冒頭の os.utime(path) がファイルの無い回を例外で先に止めるので、ここでは必ずある
        return
    if rearm:
        state["notified"] = {}
        changed = True
    installed = load_installed()
    if installed is None:
        if changed:
            save_state(path, state)
        return
    out = build_notices(state, installed)
    if out or changed:
        save_state(path, state)
    if out:
        print("\n".join(out))


def main(argv: list[str]) -> int:
    # 長さは「2 以上」で比べる。stale-skill.sh は mode を 1 個だけ渡すので argv は常に 2 要素で、「1 より大きい」と
    # 書くと境界を広げる変異が等価になる（「2 以上」なら境界を狭める変異がテストで落ちる）
    mode = argv[1] if len(argv) >= 2 else ""
    try:
        payload = json.loads(sys.stdin.read())
    except ValueError:
        print("[plugin-manager:stale-skill] stdin is not JSON", file=sys.stderr)
        return 0
    if not isinstance(payload, dict):
        return 0
    path = state_path(payload.get("session_id"))
    if path is None:
        return 0
    try:
        if mode == "record":
            fd = lock(path)
            try:
                state = load_state(path) or new_state(payload["session_id"])
                installed = load_installed() if payload.get("tool_name") == "Skill" else None
                if record(payload, state, installed):
                    save_state(path, state)
            finally:
                os.close(fd)
        elif (forked := mode == "session-start" and payload.get("source") == "fork") or (
            (mode == "prompt" or (mode == "session-start" and payload.get("source") == "resume"))
            and not path.exists()
            and copied_transcript(payload)
        ):
            # fork 先は session_id が新しく、状態ファイルがまだ無い。親の記録は adopt_fork_transcript が拾う
            fd = lock(path)
            try:
                state = load_state(path) or new_state(payload["session_id"])
                state["fork_pending"] = True
                save_state(path, state)
                notify(payload, mode, path, state)
                # 写された transcript から親の Read が 1 件も出なくても、記録の無い状態ファイルを残す。
                # 消すと前段は次の発言でもまた写された transcript と判定し、そのたびに transcript を
                # 最後まで読み直す。残せば次からは取り込み済みの経路を通る
                if not forked and not path.exists():
                    save_state(path, state)
            finally:
                os.close(fd)
        elif mode in ("prompt", "session-start") and path.exists():
            fd = lock(path)
            try:
                state = load_state(path)
                if state is not None:
                    notify(payload, mode, path, state)
            finally:
                os.close(fd)
    except Exception as exc:  # hook の失敗でセッションを止めない
        print(f"[plugin-manager:stale-skill] {type(exc).__name__}: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

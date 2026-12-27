"""仕様ソース（仕様整合の reviewer が照らす相手）を探す。

探す対象は、session-context・Issue ファイル・`--spec`・repo の仕様書（GitHub issue #351・#352・#389・#391）。
呼び出し側が見つけたもの（PR に紐づく Issue・knowledge）は `--spec-source` で受けて並べる。

入口は `plan-reviewers.sh`（一時ファイルのパス・作業ツリー・ブランチを解決して渡す）。
終了コード: 0 = 正常 / 1 = plan ファイルを書けない（結果は stdout に出す）か、
想定外の例外（結果は出ない）/ 2 = 引数・入力の誤り。
"""

import argparse
import contextlib
import json
import os
import re
import sys

sys.dont_write_bytecode = True    # mutation-ok: 配布物の `lib/` に `__pycache__` を作らせないだけで、判定にも出力にも効かない

# 上の行より後に import する（前に置くと、この import で `lib/__pycache__` が作られる）
import doc_locate  # noqa: E402

SPEC_SOURCE_LABELS = ("pr-issue", "knowledge")
# plan が diff と参照から見つける repo の仕様書（GitHub issue #352）。`--spec-source` では渡せない
# （SPEC_SOURCE_LABELS に入れない）: touched = diff が触った、ref = session-context・Issue ファイル・PR 本文・
# PR に紐づく GitHub Issue の本文が言及した
SPEC_DOC_LABELS = ("repo-spec-touched", "repo-spec-ref")
PR_BODY_HEADING = "### PR 説明"
# fetch-pr-context.sh が PR 本文の次に出す見出し。PR 本文の中の `### ` 見出しでは打ち切らない
PR_BODY_END_HEADING = "### Issue コメント"
ISSUE_ID_RE = re.compile(r"[A-Z]+-[0-9]+")


class UsageError(Exception):
    pass


def _frontmatter(path):
    """先頭 40 行の frontmatter から branch と issue_id を読む（無ければ空の dict）。"""
    out = {}
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return out
    if not lines or lines[0].strip() != "---":
        return out
    for line in lines[1:40]:
        if line.strip() == "---":
            break
        m = re.match(r"^(branch|issue_id):\s*['\"]?([^'\"#]+?)['\"]?\s*$", line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def _pr_body(path):
    """fetch-pr-context.sh の保存先から PR 本文の節（`### PR 説明` から `### Issue コメント` の手前まで）を返す。

    コメント・レビューの節は読まない（参照を拾うのは著者が書いた本文だけ）。ファイルが無ければ空。
    """
    if not path:
        return ""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return ""
    out, inside = [], False
    for line in lines:
        if line.startswith(PR_BODY_HEADING):
            inside = True
            continue
        if inside and line.startswith(PR_BODY_END_HEADING):
            break
        if inside:
            out.append(line)
    return "\n".join(out)


def _read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _body_after_frontmatter(path):
    """frontmatter の後に空白以外の本文があるか（frontmatter が無ければ全体を本文とみなす）."""
    text = _read_text(path)
    lines = text.split("\n")
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                return "\n".join(lines[i + 1:]).strip() != ""
        return False
    return text.strip() != ""


def detect_spec_sources(roots, branch, issue_ids, specs, diff_text="", pr_body="", issue_bodies=()):
    """仕様ソースを探す。戻り値は (sources, missing)。sources は [(label, detail)]。

    roots は作業ツリーとメインのチェックアウト（Issue ファイルを gitignore した repo では worktree に無い）。
    repo の仕様書は作業ツリー（roots[0]）で探す: diff が触ったもの（repo-spec-touched）と、session-context・
    Issue ファイル・PR 本文・PR に紐づく GitHub Issue の本文（issue_bodies）が言及したもの（repo-spec-ref）。
    規約（CLAUDE.md 等）は claude-md-compliance の担当なので足さない。
    """
    sources, missing, seen = [], [], set()
    ids = list(issue_ids)

    def add(label, detail):
        # plan は TSV で出すので、改行・タブを含むパス（第三者の diff が置いた名前）は行を壊す。仕様ソースにしない
        if any(c in detail for c in "\t\n\r"):
            return
        if (label, detail) not in seen:
            seen.add((label, detail))
            sources.append((label, detail))

    # detached HEAD（"HEAD"）では branch の一致が無関係な作業と重なるので session-context を見ない
    if branch and branch != "HEAD":
        for root in roots:
            path = os.path.join(root, ".claude", "session-context.md")
            meta = _frontmatter(path)
            # feature-dev が `/feature-dev` の直接起動で書く最小形（branch と work_mode だけ / GitHub issue #574）は
            # 仕様を持たないので数えない。数えると spec-compliance が仕様の無い回にも起動する
            if meta.get("branch") == branch and (meta.get("issue_id") or _body_after_frontmatter(path)):
                add("session-context", os.path.abspath(path))
                # ブランチ名に Issue ID が無い回（GitHub の番号で切ったブランチ）も、session-context の issue_id で Issue ファイルを探す
                if meta.get("issue_id"):
                    ids.append(meta["issue_id"])
    ids = list(dict.fromkeys(ids + ISSUE_ID_RE.findall(branch or "")))
    for root in roots:
        for backend in ("indie", "linear"):
            base = os.path.join(root, ".claude", backend)
            try:
                slugs = sorted(os.listdir(base))
            except OSError:
                continue
            for slug in slugs:
                for issue_id in ids:
                    path = os.path.join(base, slug, "issues", issue_id + ".md")
                    if os.path.isfile(path):
                        add("issue-file", os.path.abspath(path))
    for spec in specs:
        if os.path.isfile(spec):
            add("spec", os.path.abspath(spec))
        else:
            missing.append(spec)
    if roots:
        root = roots[0]
        known = {os.path.realpath(d) for label, d in sources if label == "spec"}
        for kind, rel in doc_locate.touched_docs(diff_text, root):
            path = os.path.join(root, rel)
            if kind == "spec" and os.path.realpath(path) not in known:
                known.add(os.path.realpath(path))
                add("repo-spec-touched", path)
        refs = [_read_text(d) for label, d in list(sources) if label in ("session-context", "issue-file")]
        for kind, rel in doc_locate.mentioned_docs("\n".join(refs + [pr_body] + list(issue_bodies)), root):
            path = os.path.join(root, rel)
            if kind == "spec" and os.path.realpath(path) not in known:
                known.add(os.path.realpath(path))
                add("repo-spec-ref", path)
    return sources, missing


def main(argv=None):
    # 省略形（--plan-f など）を受けると、plan-reviewers.sh の内部引数のガードをすり抜けて保存先が差し替わる
    ap = argparse.ArgumentParser(prog="reviewer_plan.py", allow_abbrev=False)
    ap.add_argument("--plan-file", required=True)
    ap.add_argument("--wt", default="")
    ap.add_argument("--main-root", default="")
    ap.add_argument("--branch", default="")
    ap.add_argument("--spec", action="append")
    ap.add_argument("--spec-source", action="append")
    ap.add_argument("--issue-id", action="append")
    ap.add_argument("--diff-file", default="")
    ap.add_argument("--pr-context", default="")
    ap.add_argument("--pr-issue-body", action="append")
    try:
        ns = ap.parse_args(argv)
    except SystemExit as e:
        if e.code:
            # argparse が出すのは usage と理由だけなので、UsageError と同じ FATAL の行を足す
            print("FATAL: 引数の誤り（上の usage を見る）", file=sys.stderr)
            return 2
        return 0
    try:
        return _plan(ns)
    except UsageError as e:
        print("FATAL: %s" % e, file=sys.stderr)
        return 2


def _plan(ns):
    extra = []
    for s in ns.spec_source or []:
        label, _, detail = s.partition(":")
        if label not in SPEC_SOURCE_LABELS:
            raise UsageError("--spec-source のラベルは %s。受領: %r" % ("|".join(SPEC_SOURCE_LABELS), s))
        extra.append((label, detail or "-"))
    roots = [r for r in (ns.wt, ns.main_root) if r]
    roots = list(dict.fromkeys(os.path.abspath(r) for r in roots))
    diff_text = _read_text(ns.diff_file) if ns.diff_file else ""
    # PR に紐づく GitHub Issue の本文（review が gh issue view で保存したもの / GitHub issue #391）。
    # 第三者が書く入力だが、パスの解決は PR 本文と同じ doc_locate の検査を通る
    issue_bodies = [_read_text(f) for f in ns.pr_issue_body or []]
    found, missing = detect_spec_sources(roots, ns.branch, ns.issue_id or [], ns.spec or [],
                                         diff_text=diff_text, pr_body=_pr_body(ns.pr_context),
                                         issue_bodies=issue_bodies)
    sources = found + extra
    lines = ["## reviewer-plan", "plan_file=%s" % ns.plan_file]
    lines += ["spec_source\t%s\t%s" % s for s in sources] or ["spec_source\tnone\t-"]
    lines += ["spec_missing\t%s" % path for path in missing]
    rc = 0
    try:
        with open(ns.plan_file, "w", encoding="utf-8") as f:
            json.dump({"spec_sources": sources, "spec_missing": missing}, f, ensure_ascii=False)  # mutation-ok: 妥当な Unicode 文字列なら、エスケープの有無によらず読み戻した値は同じ
    except (OSError, UnicodeError) as e:
        # publish はファイルの有無だけを見るので、書きかけを残さない
        with contextlib.suppress(OSError):
            os.remove(ns.plan_file)
        print("WARN: plan を書けない（publish が plan の欠測として記録する）: %s" % e, file=sys.stderr)
        rc = 1
    sys.stdout.write("\n".join(lines) + "\n")
    return rc


if __name__ == "__main__":
    sys.exit(main())

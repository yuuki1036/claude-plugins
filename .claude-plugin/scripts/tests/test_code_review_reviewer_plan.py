#!/usr/bin/env python3
"""仕様ソースの検出（`code-review/scripts/plan-reviewers.sh` / `lib/reviewer_plan.py`）の回帰テスト（GitHub issue #351 / #352 / #389 / #391）.

- 検出と終了コードは CLI 越しに見る（CLI の出力に出ない戻り値は内部関数を直接呼ぶ）

実行:
  python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_code_review_scripts import PLUGIN, ScriptTestBase

sys.path.insert(0, str(PLUGIN / "scripts" / "lib"))

import reviewer_plan as rp  # noqa: E402

PLAN = PLUGIN / "scripts" / "plan-reviewers.sh"
TRIAGE = PLUGIN / "scripts" / "triage-signals.sh"


class CallerResidueTest(unittest.TestCase):
    """消した引数とサブコマンドを、呼び出し側の md が使い続けていないか。allow_abbrev=False なので
    残った呼び出しは exit 2 で落ちるが、実行されるまで誰も気づかない.

    見るのはスクリプト名から同じコード（行内コードの 1 区間・フェンスの中）に続くものだけ。
    「`prior-fixes.sh` は `--effort` を受けない」のような散文はバッククォートで区間が切れるので拾わない。
    """

    # `--effort`（GitHub issue #655）と、plan-reviewers.sh の構成用の引数・`check`（GitHub issue #718）
    PAT = re.compile(r"(?:plan-reviewers|prior-fixes)\.sh\b[^`\n]*?--effort\b"
                     r"|plan-reviewers\.sh\b[^`\n]*?(?:\scheck\b"
                     r"|--(?:size-tier|activated|prior|delta|rereview|focus|exclude)(?![\w-]))")

    def test_pattern_catches_invocations_but_not_prose(self):
        hit = ['bash "${CLAUDE_PLUGIN_ROOT}/scripts/plan-reviewers.sh" plan --effort "${CLAUDE_EFFORT}"',
               "`prior-fixes.sh rerun-state [--since <tree>] [--effort <effort>]`",
               'bash "${CLAUDE_PLUGIN_ROOT}/scripts/plan-reviewers.sh" plan --pr 7 --size-tier small',
               "`plan-reviewers.sh plan --activated security`",
               "`plan-reviewers.sh plan [--spec <path>] [--rereview]`",
               "`plan-reviewers.sh check`"]
        miss = ["`prior-fixes.sh` の上限は固定。`--effort` は受けない",
                "`prior-fixes.sh rerun-state --rereview`",
                "`plan-reviewers.sh plan` を呼ぶ。`--delta` の回は別",
                'bash "${CLAUDE_PLUGIN_ROOT}/scripts/plan-reviewers.sh" plan --pr 7 --spec-source pr-issue:#1']
        self.assertEqual([bool(self.PAT.search(l)) for l in hit + miss], [True] * len(hit) + [False] * len(miss))

    def test_no_caller_uses_removed_arguments(self):
        hits = []
        for top in ("skills", "references"):
            for md in sorted((PLUGIN / top).rglob("*.md")):
                # 行末の `\` で続けたコマンドは 1 行として読む（行番号は続けた先頭の行）
                start, buf = 0, ""
                for n, line in enumerate(md.read_text(encoding="utf-8").splitlines(), 1):
                    if not buf:
                        start = n
                    if line.endswith("\\"):
                        buf += line[:-1] + " "
                        continue
                    if self.PAT.search(buf + line):
                        hits.append("%s:%d" % (md.relative_to(PLUGIN), start))
                    buf = ""
        self.assertEqual(hits, [])


class PlanCliTest(ScriptTestBase):
    def _env(self, **extra: str) -> dict[str, str]:
        return super()._env(**{"CLAUDE_CODE_SESSION_ID": "s1", **extra})

    def git(self, *args: str, cwd=None) -> None:
        subprocess.run(["git", *args], cwd=cwd or self.root, check=True, capture_output=True, env=self._env())

    def write(self, rel: str, body: str, root=None) -> None:
        p = (root or self.root) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")

    def cli(self, *args: str, cwd=None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(PLAN), *args], cwd=cwd or self.root, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, env=self._env(), timeout=60)

    def sources(self, out: str) -> list[str]:
        return [l.split("\t")[1] for l in out.splitlines() if l.startswith("spec_source\t")]

    def test_session_context_counts_only_when_branch_matches(self):
        self.git("checkout", "-q", "-b", "feat/x")
        self.write(".claude/session-context.md", "---\nbranch: feat/x\nissue_id: CP-1\n---\n")
        r = self.cli("plan")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.sources(r.stdout), ["session-context"])
        self.write(".claude/session-context.md", "---\nbranch: feat/other\n---\n")
        r = self.cli("plan")
        self.assertEqual(self.sources(r.stdout), ["none"])

    def test_feature_dev_minimal_session_context_is_not_a_spec_source(self):
        """`/feature-dev` の直接起動で feature-dev が書く最小形（branch と work_mode だけ）は数えない（GitHub issue #574）.

        数えると、仕様の無い回にも spec-compliance が起動する。issue_id か本文があれば今までどおり数える.
        """
        self.git("checkout", "-q", "-b", "feat/x")
        minimal = "---\nshared_state_type: session\nproducer: feature-dev\nbranch: feat/x\nwork_mode: feature-dev\n---\n"
        for text, expected in ((minimal, ["none"]), (minimal + "\n  \n", ["none"]),
                               (minimal + "# 設計判断\n- x\n", ["session-context"]),
                               # 閉じの `---` が無い frontmatter は本文を持たない
                               (minimal[:-len("---\n")], ["none"]),
                               (minimal.replace("work_mode", "issue_id: CP-1\nwork_mode"), ["session-context"])):
            with self.subTest(text=text):
                self.write(".claude/session-context.md", text)
                r = self.cli("plan")
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.sources(r.stdout), expected)

    def test_issue_file_found_from_session_context_issue_id(self):
        """ブランチ名に Issue ID が無くても（GitHub の番号で切ったブランチ）、一致した session-context の issue_id で探す."""
        self.git("checkout", "-q", "-b", "fix/351-x")
        self.write(".claude/session-context.md", "---\nbranch: fix/351-x\nissue_id: CP-9\n---\n")
        self.write(".claude/indie/cp/issues/CP-9.md", "# CP-9\n")
        r = self.cli("plan")
        self.assertEqual(self.sources(r.stdout), ["session-context", "issue-file"])

    def test_issue_file_found_from_worktree_in_main_checkout(self):
        self.write(".gitignore", ".claude/\nwt/\n")
        self.git("add", ".gitignore")
        self.git("commit", "-q", "-m", "ignore")
        self.write(".claude/indie/cp/issues/CP-1.md", "# CP-1\n")
        self.write(".claude/indie/cp/issues/CP-2.md", "# CP-2\n")
        self.git("worktree", "add", "-q", "-b", "feat/CP-1-x", str(self.root / "wt"))
        r = self.cli("plan", cwd=self.root / "wt")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = [l for l in r.stdout.splitlines() if l.startswith("spec_source\t")]
        self.assertEqual(len(lines), 1, r.stdout)
        self.assertTrue(lines[0].endswith("/.claude/indie/cp/issues/CP-1.md"), lines)

    def test_missing_spec_path_is_reported(self):
        r = self.cli("plan", "--spec", "nope/spec.md")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("spec_missing\tnope/spec.md", r.stdout)
        self.write("features/a/spec.md", "Feature: a\n")
        r = self.cli("plan", "--spec", "features/a/spec.md")
        self.assertEqual(self.sources(r.stdout), ["spec"])

    def test_spec_source_argument(self):
        r = self.cli("plan", "--spec-source", "pr-issue:#12")
        self.assertIn("spec_source\tpr-issue\t#12", r.stdout)
        self.assertEqual(self.cli("plan",
                                  "--spec-source", "wiki:x").returncode, 2)

    def test_usage_errors_exit_2(self):
        for args in (["--plan-file", "/tmp/x.json"], ["--branch=feat/CP-1"], ["--diff-file", "/tmp/x.diff"],
                     ["--pr-context=/tmp/x.md"], ["--spec-source", "repo-spec-touched:docs/a.md"],
                     ["--plan-f", "/tmp/x.json"]):
            r = self.cli("plan", *args)
            self.assertEqual(r.returncode, 2, (args, r.stdout))
            self.assertIn("FATAL", r.stderr)

    def test_removed_arguments_and_check_are_rejected(self):
        """`--effort` は GitHub issue #655、残りの引数と `check` は #718 で消した."""
        for args in (["--effort", "medium"], ["--effort=high"], ["--size-tier", "large"], ["--activated", ""],
                     ["--prior", "security"], ["--delta"], ["--rereview"], ["--focus", "security"],
                     ["--exclude", "config"]):
            r = self.cli("plan", *args)
            self.assertEqual(r.returncode, 2, (args, r.stdout))
            self.assertIn("FATAL", r.stderr, args)
            self.assertEqual(r.stdout, "", args)
        for args in (["check"], ["check", "--pr", "7"], []):
            r = self.cli(*args)
            self.assertEqual((r.returncode, r.stdout), (2, ""), args)
            self.assertIn("usage: plan-reviewers.sh plan", r.stderr, args)

    def test_output_is_the_plan_file_and_the_sources(self):
        r = self.cli("plan", "--spec", "nope.md", "--spec-source", "knowledge:k.md")
        lines = r.stdout.splitlines()
        self.assertEqual(lines[0], "## reviewer-plan")
        self.assertTrue(lines[1].startswith("plan_file="), lines)
        self.assertEqual(lines[2:], ["spec_source\tknowledge\tk.md", "spec_missing\tnope.md"])
        self.assertEqual(self.cli("plan").stdout.splitlines()[2:], ["spec_source\tnone\t-"])

    # ---- repo の仕様書（GitHub issue #352） ----

    def triage(self) -> None:
        t = subprocess.run(["bash", str(TRIAGE), "--base", "HEAD"], cwd=self.root, capture_output=True,
                           text=True, env=self._env(), timeout=60)
        self.assertEqual(t.returncode, 0, t.stderr)

    def plan(self, *extra: str) -> subprocess.CompletedProcess[str]:
        r = self.cli("plan", *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def source_lines(self, out: str) -> list[tuple[str, str]]:
        return [tuple(l.split("\t")[1:3]) for l in out.splitlines() if l.startswith("spec_source\t")]

    def test_touched_spec_doc_alone_is_a_source(self):
        self.write("docs/a.md", "# a\n")
        self.git("add", "docs/a.md")
        self.triage()
        r = self.plan()
        self.assertEqual(self.source_lines(r.stdout), [("repo-spec-touched", str(self.root / "docs/a.md"))])

    def test_non_spec_changes_stay_silent(self):
        """README・CLAUDE.md・CHANGELOG・コードだけの diff では仕様ソースが増えない."""
        for rel in ("README.md", "CLAUDE.md", "CHANGELOG.md", "src/docs/a.ts", "design-notes/x.md"):
            self.write(rel, "x\n")
        self.git("add", "-A")
        self.triage()
        r = self.plan()
        self.assertEqual(self.sources(r.stdout), ["none"])

    def test_no_diff_file_stays_silent(self):
        """triage-signals.sh を通らずに plan だけ呼んだ回（diff ファイルが無い）も、これまでどおり none."""
        self.write("docs/a.md", "# a\n")
        r = self.plan()
        self.assertEqual(self.sources(r.stdout), ["none"])

    def test_spec_doc_mentioned_by_issue_file(self):
        self.git("checkout", "-q", "-b", "feat/CP-3-x")
        self.write("docs/spec.md", "# spec\n")
        self.write("docs/other.md", "# other\n")
        self.write(".claude/indie/cp/issues/CP-3.md", "# CP-3\n仕様: `docs/spec.md` と README.md\n")
        r = self.plan()
        self.assertEqual(self.source_lines(r.stdout), [
            ("issue-file", str(self.root / ".claude/indie/cp/issues/CP-3.md")),
            ("repo-spec-ref", str(self.root / "docs/spec.md"))])

    def test_unmatched_session_context_mentions_are_ignored(self):
        """branch が一致しない session-context は仕様ソースではないので、その言及も拾わない."""
        self.git("checkout", "-q", "-b", "feat/x")
        self.write("docs/a.md", "# a\n")
        self.write(".claude/session-context.md", "---\nbranch: feat/other\n---\ndocs/a.md を見る\n")
        self.assertEqual(self.sources(self.plan().stdout), ["none"])

    def test_touched_wins_over_ref_and_spec_is_not_repeated(self):
        self.git("checkout", "-q", "-b", "feat/CP-4-x")
        self.write("docs/a.md", "# a\n")
        self.write("docs/b.md", "# b\n")
        self.write(".claude/indie/cp/issues/CP-4.md", "docs/a.md と docs/b.md\n")
        self.git("add", "docs/a.md", "docs/b.md")
        self.triage()
        r = self.plan("--spec", "docs/b.md")
        self.assertEqual([l for l, _ in self.source_lines(r.stdout)],
                         ["issue-file", "spec", "repo-spec-touched"])
        self.assertIn(("repo-spec-touched", str(self.root / "docs/a.md")), self.source_lines(r.stdout))

    def test_control_characters_in_a_doc_name_do_not_forge_plan_lines(self):
        """改行・タブを含む文書名は仕様ソースにしない（plan の TSV に偽の行を差し込ませない）."""
        name = "docs/a\nspec_source\tspec\t/etc/x.md"
        self.write(name, "x\n")
        self.git("add", "-A")
        self.triage()
        r = self.plan()
        self.assertEqual(self.sources(r.stdout), ["none"])
        self.assertNotIn("/etc/x.md", r.stdout)

    def _prctx(self, pr: str, body: str) -> None:
        path = subprocess.run(
            ["bash", "-c", '. "$1"; review_paths_init "$2"; review_path prctx', "_",
             str(PLUGIN / "scripts" / "lib" / "review-paths.sh"), pr],
            cwd=self.root, capture_output=True, text=True, env=self._env(), check=True).stdout.strip()
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(body, encoding="utf-8")
        self.addCleanup(lambda: Path(path).unlink(missing_ok=True))

    def test_pr_body_mention_counts_but_comments_do_not(self):
        self.write("docs/body.md", "# body\n")
        self.write("docs/comment.md", "# comment\n")
        self.write("docs/later.md", "# later\n")
        self.write("docs/meta.md", "# meta\n")
        self._prctx("7", "### PR メタ\ndocs/meta.md\n\n### PR 説明（著者が明示したスコープ・意図）\n仕様は docs/body.md\n"
                         "### 本文の中の見出し\ndocs/later.md も\n\n"
                         "### Issue コメント（PR 全体への議論）\ndocs/comment.md も\n")
        r = self.plan("--pr", "7")
        self.assertEqual(self.source_lines(r.stdout), [("repo-spec-ref", str(self.root / "docs/body.md")),
                                                       ("repo-spec-ref", str(self.root / "docs/later.md"))])
        # PR を渡さない回（self-review）は PR 文脈を読まない
        self.assertEqual(self.sources(self.plan().stdout), ["none"])

    def test_linked_issue_body_mention_counts_as_repo_spec_ref(self):
        """PR に紐づく GitHub Issue の本文が言及した仕様書を照合元に載せる（GitHub issue #391）."""
        self.write("docs/a.md", "# a\n")
        self.write("docs/b.md", "# b\n")
        # repo の外の仕様書らしいパス（要素に docs を持つ）。分類では落ちず、repo の外の拒否まで届く
        out = Path(tempfile.mkdtemp(prefix="issue-body-", dir=self.root.parent))
        self.addCleanup(shutil.rmtree, out, True)
        (out / "docs").mkdir()
        (out / "docs" / "outside.md").write_text("# outside\n", encoding="utf-8")
        rel_out = "../%s/docs/outside.md" % out.name
        body1, body2 = out / "body1.md", out / "body2.md"
        body1.write_text("受入条件は docs/a.md\n%s と %s/docs/outside.md も\n" % (rel_out, out), encoding="utf-8")
        body2.write_text("docs/b.md を見る\n", encoding="utf-8")
        r = self.plan("--spec-source", "pr-issue:#5", "--pr-issue-body", str(body1),
                      "--spec-source", "pr-issue:#6", "--pr-issue-body", str(body2))
        self.assertEqual(self.source_lines(r.stdout), [
            ("repo-spec-ref", str(self.root / "docs/a.md")),
            ("repo-spec-ref", str(self.root / "docs/b.md")),
            ("pr-issue", "#5"), ("pr-issue", "#6")])
        # 本文を渡さない回は数えない。読めないファイルは空の本文として扱う
        self.assertEqual(self.source_lines(self.plan("--spec-source", "pr-issue:#5").stdout), [("pr-issue", "#5")])
        self.assertEqual(self.sources(self.plan("--pr-issue-body", str(self.root / "nope.md")).stdout), ["none"])

    def test_pr_body_heading_is_what_fetch_pr_context_prints(self):
        """`_pr_body` が頼る見出しを fetch-pr-context.sh が出し続けていること（変えると黙って拾わなくなる）."""
        script = (PLUGIN / "scripts" / "fetch-pr-context.sh").read_text(encoding="utf-8")
        self.assertIn('echo "' + rp.PR_BODY_HEADING, script)
        self.assertIn('echo "' + rp.PR_BODY_END_HEADING, script)

    def test_pr_selects_its_own_plan_file(self):
        """--pr が引数の末尾にあっても値を受け取り、PR ごとの保存先に書く。値が無ければ exit 2."""
        r = self.cli("plan", "--pr", "7")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("-pr7.json", r.stdout)
        self.assertNotIn("-pr7.json", self.cli("plan").stdout)
        bad = self.cli("plan", "--pr")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("FATAL", bad.stderr)

    def test_plan_file_is_json_and_triage_signals_removes_it(self):
        r = self.cli("plan", "--spec-source", "pr-issue:#1")
        path = Path(next(l.split("=", 1)[1] for l in r.stdout.splitlines() if l.startswith("plan_file=")))
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")),
                         {"spec_sources": [["pr-issue", "#1"]], "spec_missing": []})
        self.write("a.txt", "x\n")
        self.git("add", "a.txt")
        t = subprocess.run(["bash", str(TRIAGE), "--base", "HEAD"], cwd=self.root, capture_output=True,
                           text=True, env=self._env(), timeout=60)
        self.assertEqual(t.returncode, 0, t.stderr)
        self.assertFalse(path.exists())

    def test_detached_head_ignores_session_context_naming_head(self):
        """plan-reviewers.sh は detached HEAD で branch に "HEAD" を渡す。その値の session-context を拾わない."""
        self.git("checkout", "-q", "--detach")
        self.write(".claude/session-context.md", "---\nbranch: HEAD\n---\n")
        self.assertEqual(self.sources(self.plan().stdout), ["none"])

    def test_spec_path_with_a_tab_is_not_a_source(self):
        self.write("features/a\tb.md", "Feature: a\n")
        r = self.plan("--spec", "features/a\tb.md")
        self.assertEqual(self.sources(r.stdout), ["none"])
        self.assertNotIn("spec_missing", r.stdout)

    # ---- lib の引数（plan-reviewers.sh を通らない呼び出し） ----

    def lib(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(PLUGIN / "scripts" / "lib" / "reviewer_plan.py"), *args],
                              cwd=self.root, stdin=subprocess.DEVNULL, capture_output=True, text=True, env=self._env(),
                              timeout=60)

    def test_lib_rejects_missing_and_abbreviated_options(self):
        for args in ([], ["--he"], ["--plan-f", "/tmp/x.json"]):
            r = self.lib(*args)
            self.assertEqual(r.returncode, 2, (args, r.stderr))
            self.assertIn("FATAL", r.stderr, args)

    def test_unwritable_plan_file_still_prints_the_sources(self):
        r = self.lib("--plan-file", str(self.root / "no-dir" / "p.json"), "--spec-source", "pr-issue:#1")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("WARN", r.stderr)
        self.assertIn("spec_source\tpr-issue\t#1\n", r.stdout)

    def test_partly_written_plan_file_is_removed(self):
        """publish は plan ファイルの有無だけを見るので、書きかけを残すと欠測が立たない."""
        path = self.root / "p.json"
        script = PLUGIN / "scripts" / "lib" / "reviewer_plan.py"
        # `ulimit -f 0` では open は通り、書き込みだけが失敗する
        r = subprocess.run(["bash", "-c", 'ulimit -f 0; exec "$@"', "_", sys.executable, "-B", str(script),
                            "--plan-file", str(path), "--spec-source", "pr-issue:#1"],
                           cwd=self.root, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           env=self._env(), timeout=60)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertFalse(path.exists())
        self.assertIn("WARN", r.stderr)
        self.assertIn("spec_source\tpr-issue\t#1\n", r.stdout)

    def test_unencodable_path_leaves_no_plan_file(self):
        path = self.root / "p.json"
        script = PLUGIN / "scripts" / "lib" / "reviewer_plan.py"
        r = subprocess.run([sys.executable, "-B", str(script), "--plan-file", str(path), "--spec", b"docs/\xff.md"],
                           cwd=self.root, stdin=subprocess.DEVNULL, capture_output=True, env=self._env(), timeout=60)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertFalse(path.exists())


class FrontmatterTest(unittest.TestCase):
    """`_frontmatter` が返す dict は CLI の出力に出ないので直接呼ぶ."""

    def test_reads_only_the_block_at_the_top(self):
        cases = {"": {}, "branch: feat/x\n": {}, "x\nbranch: feat/x\n": {},
                 "---\nissue_id: CP-1\n---\nbranch: feat/x\n": {"issue_id": "CP-1"},
                 "---\nbranch: feat/x\nissue_id: CP-1\n---\n": {"branch": "feat/x", "issue_id": "CP-1"}}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sc.md"
            for body, want in cases.items():
                path.write_text(body, encoding="utf-8")
                self.assertEqual(rp._frontmatter(str(path)), want, repr(body))


class BodyAfterFrontmatterTest(unittest.TestCase):
    """`_body_after_frontmatter` を直接呼ぶ。CLI からは branch の一致した frontmatter のあるファイルにしか届かず、
    frontmatter の無いファイルを全体を本文とみなす分岐を通せない."""

    def test_body_is_what_follows_the_closing_line_or_the_whole_text(self):
        cases = {"": False, " \n\n": False, "本文\n": True,
                 "---\nbranch: feat/x\n---\n": False, "---\nbranch: feat/x\n---\n \n": False,
                 "---\nbranch: feat/x\n---\n本文\n": True,
                 # 閉じの行が無ければ本文は無い（frontmatter の続きとみなす）
                 "---\nbranch: feat/x\n本文\n": False}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sc.md"
            for body, want in cases.items():
                path.write_text(body, encoding="utf-8")
                self.assertIs(rp._body_after_frontmatter(str(path)), want, repr(body))


class PrBodyTest(unittest.TestCase):
    """`_pr_body` を直接呼ぶ。返すのは `### PR 説明` の見出しの次の行から `### Issue コメント` の手前まで."""

    def test_returns_only_the_lines_between_the_headings(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "prctx.md"
            path.write_text("### PR メタ\nmeta\n### PR 説明（著者が明示したスコープ・意図）\nbody 1\nbody 2\n"
                            "### Issue コメント（PR 全体への議論）\ncomment\n", encoding="utf-8")
            self.assertEqual(rp._pr_body(str(path)), "body 1\nbody 2")

    def test_no_path_or_missing_file_is_empty(self):
        self.assertEqual(rp._pr_body(None), "")
        self.assertEqual(rp._pr_body(""), "")
        self.assertEqual(rp._pr_body("/nonexistent/prctx.md"), "")



class IssueIdRegexTest(unittest.TestCase):
    """Issue ID の抽出の正規表現は `reviewer_plan.ISSUE_ID_RE` が正本。triage-signals.sh の `## issue-ids` が
    同じ入力で同じ ID の集合を返すことを縛る（片方だけ直すと、plan が探す Issue ファイルと digest の ID がずれる /
    GitHub issue #389）."""

    CORPUS = (
        "feat/CP-23-reviewer-plan main",
        "fix/utf-8-sha-1-base-64 ipv6-1",
        "TEAM-12 ABC-3x Abc-4 abc-5",
        "release/RC-4-AB-12-CD-3",
        "feature/ENG-1234 ENG-1234",
    )

    def _section_patterns(self) -> list[str]:
        lines = TRIAGE.read_text(encoding="utf-8").splitlines()
        start = lines.index('echo "## issue-ids"')
        end = next(i for i in range(start + 1, len(lines)) if lines[i].startswith('if [ "$SINCE_GIVEN"'))
        return re.findall(r"grep -oE '([^']+)'", "\n".join(lines[start:end]))

    def test_triage_signals_uses_the_same_pattern(self):
        pats = self._section_patterns()
        self.assertEqual(len(pats), 2, pats)  # PR の head / base と、作業ツリーのブランチ名
        self.assertEqual(set(pats), {rp.ISSUE_ID_RE.pattern})

    def test_grep_and_python_return_the_same_ids(self):
        for pat in self._section_patterns():
            for text in self.CORPUS:
                out = subprocess.run(["grep", "-oE", pat], input=text, capture_output=True, text=True).stdout
                self.assertEqual(set(out.split()), set(rp.ISSUE_ID_RE.findall(text)), text)


if __name__ == "__main__":
    unittest.main()

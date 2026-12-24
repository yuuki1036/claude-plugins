#!/usr/bin/env python3
"""指摘ごとの記録（payload の `finding_ledger`）の回帰テスト（GitHub issue #677）.

オーケストレーターが publish の直前に指摘ごとの申告を入力ファイル（`review_path ledger`）へ書き、publish が
検査・種類と要素の割り当て・パスと本文の除去をして payload に載せる。種類は triage-signals.sh が書く
ファイルごとの表（`review_path kinds`）から引く。報告（件数・本文）は変えない（段 1）。

実行:
  python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_code_review_scripts import BASE_PAYLOAD, PLUGIN, RETRO, ScriptTestBase

TRIAGE = PLUGIN / "scripts" / "triage-signals.sh"
MEASUREMENT = PLUGIN / "references" / "orchestration-measurement.md"


def finding(**over) -> dict:
    """本文に入った MAJOR の指摘 1 件（申告は検査しない値）。"""
    f = {"report": "body", "file": "src/a.ts", "focus": "bug-detection",
         "severity_declared": "MAJOR", "severity": "MAJOR",
         "confidence_declared": 85, "confidence": 85, "agreement": 1, "verification": "unverified",
         "evidence": "measured", "evidence_refs": [], "evidence_quote": None, "trigger": "unconditional"}
    f.update(over)
    return f


class LedgerFixture(ScriptTestBase):
    """土台だけ（テストを持たない）."""

    def setUp(self) -> None:
        super().setUp()
        with open(self.root / ".git" / "info" / "exclude", "a", encoding="utf-8") as f:
            f.write("tmp/\n")

    def path_of(self, kind: str) -> Path:
        proc = subprocess.run(
            ["bash", "-c", '. "$1/scripts/lib/review-paths.sh"; review_paths_init ""; review_path "$2"',
             "_", str(PLUGIN), kind],
            cwd=self.root, capture_output=True, text=True, env=self._env())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return Path(proc.stdout.strip())

    def write_tree(self, files: dict) -> None:
        for rel, text in files.items():
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")

    def write_ledger(self, findings) -> Path:
        p = self.path_of("ledger")
        body = findings if isinstance(findings, str) else json.dumps({"findings": findings}, ensure_ascii=False)
        p.write_text(body, encoding="utf-8")
        return p

    def write_kinds(self, rows: dict) -> None:
        self.path_of("kinds").write_text("".join("%s\t%s\n" % (k, p) for p, k in rows.items()), encoding="utf-8")

    def ledger(self, findings, plugin: str = "code-review:self-review", **payload_extra) -> list:
        self.write_ledger(findings)
        r = self.publish(dict(BASE_PAYLOAD, **payload_extra), plugin)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.last_payload()["finding_ledger"]


class FindingLedgerPublishTest(LedgerFixture):
    """publish が入力ファイルから `finding_ledger` を組む経路と、止める条件."""

    def test_both_skills_carry_the_ledger(self):
        for plugin in ("code-review:self-review", "code-review:review"):
            with self.subTest(plugin=plugin):
                extra = {"review_mode": "default"} if plugin.endswith(":review") else {}
                got = self.ledger([finding()], plugin, **extra)
                self.assertEqual(len(got), 1)
                self.assertEqual(got[0]["report"], "body")
                self.assertEqual(got[0]["severity"], "MAJOR")

    def test_the_element_has_exactly_the_contract_keys(self):
        """キーは `## 16` の契約の 15 個だけで、入力の file / evidence_refs / evidence_quote は落ちる."""
        got = self.ledger([finding()])[0]
        self.assertEqual(list(got), ["report", "kind", "element", "focus", "surface", "severity_declared",
                                     "severity", "confidence_declared", "confidence", "verification",
                                     "agreement", "evidence_declared", "evidence", "trigger_declared",
                                     "trigger"])

    def test_paths_quotes_and_denied_keys_never_reach_the_payload(self):
        self.write_tree({"src/secret_module_name.ts": "const marker = 1;\n" * 3,
                         "docs/rules.md": "必ず全件を報告する規約の本文\n"})
        self.write_ledger([finding(file="src/secret_module_name.ts", evidence="spec-text",
                                   evidence_refs=["src/secret_module_name.ts:2", "docs/rules.md:1"],
                                   evidence_quote="必ず全件を報告する規約の本文")])
        r = self.publish(BASE_PAYLOAD)
        self.assertEqual(r.returncode, 0, r.stderr)
        line = (self.root / ".claude" / "events.jsonl").read_text(encoding="utf-8")
        for needle in ("secret_module_name", "docs/rules.md", "必ず全件を報告する", '"file"', '"path"',
                       '"title"', "evidence_refs", "evidence_quote"):
            with self.subTest(needle=needle):
                self.assertNotIn(needle, line)

    def test_ledger_written_in_the_payload_is_discarded(self):
        r = self.publish(dict(BASE_PAYLOAD, finding_ledger=[{"report": "body", "file": "x"}]))
        self.assertEqual(r.returncode, 0, r.stderr)
        got = self.last_payload()
        self.assertNotIn("finding_ledger", got)
        self.assertIn("payload:finding_ledger", got["measurement_gaps"])

    def test_no_input_file_means_no_ledger_and_a_gap(self):
        r = self.publish(BASE_PAYLOAD)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = self.last_payload()
        self.assertNotIn("finding_ledger", got)
        self.assertIn("payload:finding_ledger", got["measurement_gaps"])

    def test_an_empty_list_is_a_ledger_without_a_gap(self):
        got = self.ledger([], major_count=0, findings_class={"lint": 0, "test": 0, "judgement": 0})
        self.assertEqual(got, [])
        self.assertNotIn("payload:finding_ledger", self.last_payload()["measurement_gaps"])

    def _rejected(self, findings, needle: str, **payload_extra):
        self.write_ledger(findings)
        r = self.publish(dict(BASE_PAYLOAD, **payload_extra))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("finding_ledger の入力が契約に合わない", r.stderr)
        self.assertIn(needle, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(self.events(), [])

    def test_out_of_vocabulary_values_stop_the_publish(self):
        cases = (
            ("report", "reported"), ("severity", "major"), ("severity_declared", "HIGH"),
            ("verification", "verified"), ("evidence", "traced-by-hand"), ("trigger", "always"),
            ("confidence", 101), ("confidence", -1), ("confidence", True), ("confidence_declared", "90"),
            ("agreement", 0), ("agreement", 1.0), ("focus", "Bug Detection"), ("focus", ""),
            ("file", 3), ("evidence_refs", "src/a.ts:1"), ("evidence_refs", [1]), ("evidence_quote", 5),
        )
        for key, value in cases:
            with self.subTest(key=key, value=value):
                self._rejected([finding(**{key: value})], key)

    def test_the_confidence_range_includes_both_ends(self):
        got = self.ledger([finding(confidence=0, confidence_declared=100)])[0]
        self.assertEqual((got["confidence"], got["confidence_declared"]), (0, 100))

    def test_a_rejected_value_is_shown_as_written(self):
        """日本語の値を `\\uXXXX` にすると、入力ファイルのどこを直すかを探せない."""
        self._rejected([finding(focus="バグ検出")], "バグ検出")

    def test_a_missing_key_stops_the_publish(self):
        f = finding()
        del f["trigger"]
        self._rejected([f], "trigger")

    def test_invalid_json_and_wrong_shape_stop_the_publish(self):
        for body, needle in (("{not json", "JSON として読めない"), ('[]', "{\"findings\": [...]}"),
                             ('{"findings": {}}', "{\"findings\": [...]}"), ('{"findings": [1]}', "オブジェクトでない")):
            with self.subTest(body=body):
                self._rejected(body, needle)

    def test_body_count_mismatch_stops_the_publish(self):
        # 報告件数は MAJOR 1 件。本文の MAJOR が 0 件・2 件・severity 違いはどれも止める
        for findings in ([], [finding(), finding()], [finding(severity="MINOR")]):
            with self.subTest(n=len(findings)):
                self._rejected(findings, "報告件数と一致しない")

    def test_appendix_and_withdrawn_are_not_counted(self):
        got = self.ledger([finding(), finding(report="appendix", severity="MINOR", confidence=60),
                           finding(report="withdrawn", severity="CRITICAL")])
        self.assertEqual([g["report"] for g in got], ["body", "appendix", "withdrawn"])

    def test_a_failed_publish_keeps_the_file_and_a_rerun_succeeds(self):
        p = self.write_ledger([])
        r = self.publish(BASE_PAYLOAD)
        self.assertEqual(r.returncode, 1)
        self.assertTrue(p.is_file())
        self.write_ledger([finding()])
        r = self.publish(BASE_PAYLOAD)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.last_payload()["finding_ledger"]), 1)

    def test_a_successful_publish_removes_the_input_and_the_kinds_table(self):
        p = self.write_ledger([finding()])
        self.write_kinds({"src/a.ts": "implementation"})
        r = self.publish(BASE_PAYLOAD)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(p.exists())
        self.assertFalse(self.path_of("kinds").exists())

    def test_keep_temp_and_dry_run_keep_the_file(self):
        for extra in (("--keep-temp",), ("--dry-run",)):
            with self.subTest(extra=extra):
                p = self.write_ledger([finding()])
                r = self.publish(BASE_PAYLOAD, "code-review:self-review", *extra)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertTrue(p.is_file())

    def test_dry_run_prints_the_ledger(self):
        self.write_ledger([finding()])
        r = self.publish(BASE_PAYLOAD, "code-review:self-review", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(json.loads(r.stdout)["finding_ledger"]), 1)

    def test_surface_is_copied_from_recall_skeptic(self):
        for rs, want in (({"fired": True, "surface": True, "skip_reason": None}, "high-risk"),
                         ({"fired": False, "surface": False, "skip_reason": "no-surface"}, "normal"),
                         ({"fired": False, "skip_reason": "no-surface"}, "unknown")):
            with self.subTest(rs=rs):
                self.assertEqual(self.ledger([finding()], recall_skeptic=rs)[0]["surface"], want)


class FindingLedgerCheckTest(LedgerFixture):
    """根拠の種類と発現の条件の機械の検査（満たさない申告を下げ、申告値も残す）."""

    def setUp(self) -> None:
        super().setUp()
        self.write_tree({"src/a.ts": "line1\nline2\nline3\n", "src/b.ts": "x\n",
                         "docs/rules.md": "指摘は   必ず\n全件を報告する。\n"})

    def one(self, **over) -> dict:
        return self.ledger([finding(**over)])[0]

    def test_traced_needs_an_existing_file_line(self):
        for refs, want in ((["src/a.ts:3"], "traced"), (["src/a.ts:1-3"], "traced"),
                           (["src/a.ts:4"], "unsupported"), (["src/a.ts:0"], "unsupported"),
                           (["src/zzz.ts:1"], "unsupported"), ([], "unsupported"),
                           (["src/a.ts"], "unsupported"), (["./src/a.ts:2"], "traced")):
            with self.subTest(refs=refs):
                got = self.one(evidence="traced", evidence_refs=refs)
                self.assertEqual((got["evidence_declared"], got["evidence"]), ("traced", want))

    def test_a_deleted_line_on_the_old_side_of_the_diff_counts(self):
        diff = ("diff --git a/src/gone.ts b/src/gone.ts\ndeleted file mode 100644\n--- a/src/gone.ts\n"
                "+++ /dev/null\n@@ -1,4 +0,0 @@\n-a\n-b\n-c\n-d\n")
        self.path_of("diff").write_text(diff, encoding="utf-8")
        self.assertEqual(self.one(evidence="traced", evidence_refs=["src/gone.ts:4"])["evidence"], "traced")
        self.path_of("diff").write_text(diff, encoding="utf-8")
        self.assertEqual(self.one(evidence="traced", evidence_refs=["src/gone.ts:5"])["evidence"], "unsupported")

    def test_a_quote_from_a_deleted_line_keeps_spec_text(self):
        diff = ("diff --git a/docs/rules.md b/docs/rules.md\n--- a/docs/rules.md\n+++ b/docs/rules.md\n"
                "@@ -1,3 +1,2 @@\n 指摘は   必ず\n-消した条文は残らない。\n 全件を報告する。\n")
        self.path_of("diff").write_text(diff, encoding="utf-8")
        got = self.one(evidence="spec-text", evidence_refs=["docs/rules.md:2"], evidence_quote="消した条文は残らない")
        self.assertEqual(got["evidence"], "spec-text")
        self.path_of("diff").write_text(diff, encoding="utf-8")
        got = self.one(evidence="spec-text", evidence_refs=["docs/rules.md:2"], evidence_quote="どこにも無い条文の引用")
        self.assertEqual(got["evidence"], "unsupported")

    def test_a_deleted_dash_dash_comment_does_not_end_the_file_header(self):
        """hunk の中の削除行 `-- x`（SQL のコメント）は diff で `--- x` と出る。見出しと読むと後続の hunk を落とす."""
        diff = ("diff --git a/db/q.sql b/db/q.sql\n--- a/db/q.sql\n+++ b/db/q.sql\n"
                "@@ -1,3 +1,2 @@\n a\n--- old comment\n b\n@@ -50,2 +49,1 @@\n-x\n y\n")
        self.path_of("diff").write_text(diff, encoding="utf-8")
        self.assertEqual(self.one(evidence="traced", evidence_refs=["db/q.sql:51"])["evidence"], "traced")

    def test_refs_in_the_shapes_reviewers_write_are_normalized(self):
        """reviewer の書き癖（バッククォート・注記・並べ書き・省略形・列・en dash・repo の中の絶対パス）で下げない."""
        # symlink を経由して書いた絶対パスも、実体が repo の中なら読み替える
        self.link = self.root.parent / ("link-%s" % self.root.name)
        self.link.symlink_to(self.root)
        self.addCleanup(self.link.unlink)
        for refs, want in (
            (["`src/a.ts:2`"], "traced"), (["src/a.ts:2（関数 f）"], "traced"), (["src/a.ts:2 (f)"], "traced"),
            (["src/a.ts:2:5"], "traced"), (["src/a.ts:1–3"], "traced"),
            (["%s/src/a.ts:2" % self.root], "traced"), (["src/a.ts:4（注記）"], "unsupported"),
            (["src/a.ts:2（f() の中）"], "traced"), (["`src/a.ts:2`（関数 f）"], "traced"), (["src/a.ts:1〜3"], "traced"),
            (["%s/src/a.ts:2" % self.link], "traced"),
        ):
            with self.subTest(refs=refs):
                self.assertEqual(self.one(evidence="traced", evidence_refs=refs)["evidence"], want)
        for refs, want in ((["src/a.ts:1、src/b.ts:1"], "path-shown"), (["src/a.ts:1, :2"], "path-shown"),
                           (["src/a.ts:1", ":3"], "path-shown"), (["src/a.ts:1、:9"], "speculative"),
                           (["src/a.ts:1, 2"], "path-shown"), (["src/a.ts:1、9"], "speculative")):
            with self.subTest(refs=refs):
                self.assertEqual(self.one(trigger="path-shown", evidence_refs=refs)["trigger"], want)

    def test_nul_and_overlong_line_numbers_do_not_crash_the_publish(self):
        self.write_ledger([finding(evidence="traced", evidence_refs=["src/a\u0000.ts:1"])])
        r = self.publish(dict(BASE_PAYLOAD), "code-review:self-review")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("1 件目の evidence_refs に NUL", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        got = self.one(evidence="traced", evidence_refs=["src/a.ts:" + "9" * 5000])
        self.assertEqual(got["evidence"], "unsupported")

    def test_spec_text_needs_the_quote_in_a_cited_file(self):
        for quote, refs, want in (
            ("指摘は 必ず 全件を報告する。", ["docs/rules.md:1"], "spec-text"),   # 空白と改行の差は畳む
            ("全件を報告しない。", ["docs/rules.md:1"], "unsupported"),
            ("指摘は 必ず 全件を報告する。", ["src/a.ts:1"], "unsupported"),       # 引用が引いたファイルに無い
            ("指摘は 必ず 全件を報告する。", ["docs/rules.md:9"], "unsupported"),  # 行が無ければファイルも見ない
            ("全件", ["docs/rules.md:1"], "unsupported"),                         # 短すぎる
            (None, ["docs/rules.md:1"], "unsupported"),
        ):
            with self.subTest(quote=quote, refs=refs):
                got = self.one(evidence="spec-text", evidence_refs=refs, evidence_quote=quote)
                self.assertEqual((got["evidence_declared"], got["evidence"]), ("spec-text", want))

    def test_the_shortest_quote_that_counts_is_eight_characters(self):
        for quote, want in (("必ず 全件を報告", "spec-text"), ("必ず 全件を報", "unsupported")):
            with self.subTest(quote=quote, length=len(quote)):
                got = self.one(evidence="spec-text", evidence_refs=["docs/rules.md:1"], evidence_quote=quote)
                self.assertEqual(got["evidence"], want)

    def test_only_deleted_lines_count_as_the_old_text(self):
        """足した行・前後の行の引用は、作業ツリーに無ければ裏付けにならない."""
        diff = ("diff --git a/docs/rules.md b/docs/rules.md\n--- a/docs/rules.md\n+++ b/docs/rules.md\n"
                "@@ -1,2 +1,2 @@\n 前後の行にある条文の本文\n-消した行にある条文の本文\n+足した行にある条文の本文\n")
        for quote, want in (("消した行にある条文の本文", "spec-text"), ("足した行にある条文の本文", "unsupported"),
                            ("前後の行にある条文の本文", "unsupported")):
            with self.subTest(quote=quote):
                # publish は diff のファイルも片付けるので、毎回書く
                self.path_of("diff").write_text(diff, encoding="utf-8")
                got = self.one(evidence="spec-text", evidence_refs=["docs/rules.md:1"], evidence_quote=quote)
                self.assertEqual(got["evidence"], want)

    def test_old_lines_are_read_only_from_a_git_diff_header(self):
        """`diff --git` の無い `--- a/x` は見出しと読まない."""
        body = "--- a/src/gone.ts\n+++ /dev/null\n@@ -1,2 +0,0 @@\n-a\n-b\n"
        for head, want in (("", "unsupported"), ("diff --git a/src/gone.ts b/src/gone.ts\n", "traced")):
            with self.subTest(head=head):
                self.path_of("diff").write_text(head + body, encoding="utf-8")
                self.assertEqual(self.one(evidence="traced", evidence_refs=["src/gone.ts:1"])["evidence"], want)

    def test_an_old_range_covers_its_first_to_last_line(self):
        diff = ("diff --git a/src/gone.ts b/src/gone.ts\n--- a/src/gone.ts\n+++ /dev/null\n"
                "@@ -3,2 +2,0 @@\n-c\n-d\n")
        for lines, want in (("3", "traced"), ("4", "traced"), ("3-4", "traced"), ("2", "unsupported"),
                            ("5", "unsupported"), ("2-3", "unsupported"), ("4-5", "unsupported")):
            with self.subTest(lines=lines):
                self.path_of("diff").write_text(diff, encoding="utf-8")
                got = self.one(evidence="traced", evidence_refs=["src/gone.ts:" + lines])
                self.assertEqual(got["evidence"], want)

    def test_the_last_line_counts_without_a_final_newline(self):
        self.write_tree({"src/open.ts": "a\nb", "src/empty.ts": ""})
        for ref, want in (("src/open.ts:2", "traced"), ("src/open.ts:3", "unsupported"),
                          ("src/empty.ts:1", "unsupported")):
            with self.subTest(ref=ref):
                self.assertEqual(self.one(evidence="traced", evidence_refs=[ref])["evidence"], want)

    def test_a_file_is_read_up_to_five_mebibytes(self):
        limit = 5 * 1024 * 1024
        for size, want in ((limit, "traced"), (limit + 1, "unsupported")):
            with self.subTest(size=size):
                self.write_tree({"src/big.ts": "a" * size})
                self.assertEqual(self.one(evidence="traced", evidence_refs=["src/big.ts:1"])["evidence"], want)

    def test_a_ref_is_read_up_to_1024_characters(self):
        for length, want in ((1024, "traced"), (1025, "unsupported")):
            with self.subTest(length=length):
                ref = "src/a.ts:1（"
                ref += "注" * (length - len(ref))
                self.assertEqual(self.one(evidence="traced", evidence_refs=[ref])["evidence"], want)

    def test_path_shown_needs_two_distinct_existing_refs(self):
        for refs, want in ((["src/a.ts:1", "src/b.ts:1"], "path-shown"),
                           (["src/a.ts:1", "src/a.ts:2"], "path-shown"),
                           (["src/a.ts:1", "src/a.ts:1"], "speculative"),
                           (["src/a.ts:1", "src/b.ts:2"], "speculative"),
                           (["src/a.ts:1"], "speculative")):
            with self.subTest(refs=refs):
                got = self.one(trigger="path-shown", evidence_refs=refs)
                self.assertEqual((got["trigger_declared"], got["trigger"]), ("path-shown", want))

    def test_unchecked_values_pass_through(self):
        for ev in ("measured", "external", "preference", "undeclared"):
            with self.subTest(evidence=ev):
                self.assertEqual(self.one(evidence=ev)["evidence"], ev)
        for tr in ("unconditional", "speculative", "undeclared"):
            with self.subTest(trigger=tr):
                self.assertEqual(self.one(trigger=tr)["trigger"], tr)

    def test_refs_outside_the_repo_or_special_files_do_not_count(self):
        outside = self.root.parent / ("outside-%s.ts" % self.root.name)
        outside.write_text("a\nb\n", encoding="utf-8")
        self.addCleanup(outside.unlink)
        (self.root / "src" / "link.ts").symlink_to(outside)
        (self.root / "src" / "dir").mkdir()
        for ref in ("../%s:1" % outside.name, "%s:1" % outside, "src/link.ts:1", "src/dir:1"):
            with self.subTest(ref=ref):
                self.assertEqual(self.one(evidence="traced", evidence_refs=[ref])["evidence"], "unsupported")


class FindingLedgerKindTest(LedgerFixture):
    """種類は triage-signals.sh が書いたファイルごとの表から引き、要素はパスの規則で決める."""

    def test_kind_comes_from_the_kinds_table(self):
        # publish は成功するたびに表を消すので、subTest ごとに書き直す
        table = {"src/a.ts": "implementation", "plug/skills/x/SKILL.md": "instruction",
                 "docs/d.md": "document", "dist/b.js": "-"}
        for file, want in (("src/a.ts", "implementation"), ("./src/a.ts", "implementation"),
                           ("plug/skills/x/SKILL.md", "instruction"), ("docs/d.md", "document"),
                           ("dist/b.js", "unknown"), ("src/not-in-diff.ts", "unknown"), (None, "unknown"),
                           ("src/a.ts:12", "implementation"), ("`src/a.ts`", "implementation"),
                           (str(self.root / "src/a.ts"), "implementation")):
            with self.subTest(file=file):
                self.write_kinds(table)
                self.assertEqual(self.ledger([finding(file=file)])[0]["kind"], want)

    def test_no_kinds_table_means_unknown(self):
        self.assertEqual(self.ledger([finding()])[0]["kind"], "unknown")

    def test_element_by_path(self):
        rows = {"src/a.ts": "code", "src/a.test.ts": "test", "tests/test_x.py": "test",
                "db/migrate/001_init.rb": "migration", "prisma/migrations/1/m.sql": "migration",
                "package.json": "dependency", "svc/requirements-dev.txt": "dependency", "go.mod": "dependency",
                ".github/workflows/ci.yml": "config", "app.config.ts": "config", "conf/x.yaml": "config",
                "src/clock.ts": "code"}
        table = {p: "implementation" for p in rows} | {"docs/d.md": "document"}
        for file, want in list(rows.items()) + [("docs/d.md", "none"), ("src/unknown.ts", "none")]:
            with self.subTest(file=file):
                self.write_kinds(table)
                self.assertEqual(self.ledger([finding(file=file)])[0]["element"], want)

    def test_triage_writes_the_table_and_the_ledger_path(self):
        """triage の `## files` の種類と、publish が引く種類が一致する（rename は移動先で決まる）."""
        self.write_tree({"src/a.ts": "x\n", "plug/skills/x/SKILL.md": "x\n", "docs/d.md": "x\n",
                         "dist/b.js": "x\n", "old/n.md": "x\n", "lib/sub/m.ts": "export const m = 1\n"})
        env = self._env()
        subprocess.run(["git", "add", "-A"], cwd=self.root, env=env, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-q", "-m", "base"], cwd=self.root, env=env, check=True)
        base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, env=env, check=True,
                              capture_output=True, text=True).stdout.strip()
        (self.root / "plug" / "skills" / "y").mkdir(parents=True)
        subprocess.run(["git", "mv", "old/n.md", "plug/skills/y/SKILL.md"], cwd=self.root, env=env, check=True)
        # 下のディレクトリから出す移動は numstat で `lib/{sub => }/m.ts` になる（中身が空の brace）
        subprocess.run(["git", "mv", "lib/sub/m.ts", "lib/m.ts"], cwd=self.root, env=env, check=True)
        for rel in ("src/a.ts", "plug/skills/x/SKILL.md", "docs/d.md", "dist/b.js"):
            (self.root / rel).write_text("y\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=self.root, env=env, check=True, capture_output=True)
        self.path_of("ledger").write_text("stale", encoding="utf-8")
        r = subprocess.run(["bash", str(TRIAGE), "--base", base], cwd=self.root, env=env,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ledger_file=%s" % self.path_of("ledger"), r.stdout)
        self.assertFalse(self.path_of("ledger").exists(), "前の回の申告が消えていない")
        table = dict(reversed(l.split("\t")) for l in
                     self.path_of("kinds").read_text(encoding="utf-8").splitlines())
        self.assertEqual(table, {"src/a.ts": "implementation", "plug/skills/x/SKILL.md": "instruction",
                                 "docs/d.md": "document", "dist/b.js": "-",
                                 "plug/skills/y/SKILL.md": "instruction", "lib/m.ts": "implementation"})
        got = self.ledger([finding(file=p, severity="MINOR") for p in table],
                          major_count=0, minor_count=len(table),
                          findings_class={"lint": 0, "test": 0, "judgement": len(table)})
        self.assertEqual([g["kind"] for g in got], [k if k != "-" else "unknown" for k in table.values()])

    def test_the_file_is_cleaned_up_to_1024_characters(self):
        for length, want in ((1024, "implementation"), (1025, "unknown")):
            with self.subTest(length=length):
                path = "src/" + "a" * (length - len("src/") - 2)
                self.write_kinds({path: "implementation"})
                self.assertEqual(self.ledger([finding(file="`%s`" % path)])[0]["kind"], want)

    def test_a_relative_path_is_looked_up_as_written(self):
        """表は diff のパスで引くので、相対パスの symlink は指す先に読み替えない."""
        self.write_tree({"docs/rules.md": "x\n"})
        (self.root / "src").mkdir(exist_ok=True)
        (self.root / "src" / "alias.md").symlink_to(self.root / "docs" / "rules.md")
        self.write_kinds({"src/alias.md": "instruction", "docs/rules.md": "document"})
        self.assertEqual(self.ledger([finding(file="src/alias.md")])[0]["kind"], "instruction")

    def test_an_absolute_path_outside_the_repo_stays_absolute(self):
        outside = "%s/outside-of-repo/a.ts" % self.root.parent
        self.write_kinds({outside: "implementation"})
        self.assertEqual(self.ledger([finding(file=outside)])[0]["kind"], "implementation")


class FindingLedgerContractTest(unittest.TestCase):
    """`## 16` の契約の語彙と、publish が検査する語彙が同じ.

    期待値はテストに直接書く。実装の定数から組むと、実装から値が消えたときに一緒に消えて落ちない。
    """

    EXPECTED = {
        "REPORTS": {"body", "appendix", "withdrawn"},
        "VERIFICATIONS": {"confirmed", "reproduced", "refuted", "severity-inflated", "uncertain", "unverified"},
        "EVIDENCE": {"traced", "spec-text", "measured", "external", "preference", "undeclared"},
        "TRIGGERS": {"unconditional", "path-shown", "speculative", "undeclared"},
        "KINDS": {"implementation", "instruction", "document", "unknown"},
        "ELEMENTS": {"code", "test", "config", "migration", "dependency", "none"},
        "SURFACES": {"high-risk", "normal", "unknown"},
    }

    def test_the_vocabulary_matches_the_measurement_doc(self):
        doc = MEASUREMENT.read_text(encoding="utf-8")
        sec = doc.split("## 16.", 1)[1].split("\n## ", 1)[0]
        m = re.search(r"^\| `finding_ledger` \|(.*)$", sec, re.M)
        self.assertIsNotNone(m, "`## 16` の表に finding_ledger の行が無い")
        row = m.group(1)
        import sys
        sys.path.insert(0, str(PLUGIN / "scripts" / "lib"))
        import finding_ledger as fl
        for name, want in self.EXPECTED.items():
            with self.subTest(constant=name):
                self.assertEqual(set(getattr(fl, name)), want)
                for v in want:
                    self.assertIn("`%s`" % v, row)
        self.assertIn("`unsupported`", row)


class FindingLedgerWithoutRootTest(unittest.TestCase):
    """作業ツリーの root が分からない回は、cwd のファイルを根拠に数えない.

    publish は root を必ず渡すので、CLI からは作れない。関数を直接呼ぶ。
    """

    def test_no_file_is_read_without_a_root(self):
        import sys
        sys.path.insert(0, str(PLUGIN / "scripts" / "lib"))
        import finding_ledger as fl
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = os.path.realpath(tmp.name)
        Path(root, "here.py").write_text("x = 1\n", encoding="utf-8")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(root)
        item = finding(evidence="traced", evidence_refs=["here.py:1"])
        self.assertEqual(fl.build([item], {}, {}, root, ({}, {}))[0]["evidence"], "traced", "前提: root があれば読める")
        self.assertEqual(fl.build([item], {}, {}, "", ({}, {}))[0]["evidence"], "unsupported")


class RetroFindingLedgerTest(LedgerFixture):
    """review-retro.sh の「指摘ごとの記録」の節."""

    def _event(self, ledger, ts: str, plugin: str = "code-review:self-review") -> dict:
        payload = dict(BASE_PAYLOAD, plugin_version="9.9.9")
        if ledger is not None:
            payload["finding_ledger"] = ledger
        return {"ts": ts, "event": "review:completed", "plugin": plugin, "payload": payload}

    def _row(self, **over) -> dict:
        r = {"report": "body", "kind": "implementation", "element": "code", "focus": "bug-detection",
             "surface": "normal", "severity_declared": "MAJOR", "severity": "MAJOR", "confidence_declared": 85,
             "confidence": 85, "verification": "unverified", "agreement": 1, "evidence_declared": "traced",
             "evidence": "traced", "trigger_declared": "path-shown", "trigger": "path-shown"}
        r.update(over)
        return r

    def retro(self, events, *args) -> subprocess.CompletedProcess[str]:
        log = self.root / "events.jsonl"
        log.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events), encoding="utf-8")
        return self.run_script(RETRO, "--logs", str(log), *args)

    def test_the_section_counts_kinds_downgrades_and_verification(self):
        events = [
            self._event([self._row(), self._row(evidence="unsupported", trigger="speculative",
                                                 verification="confirmed", agreement=2),
                         self._row(report="appendix", kind="document", element="none", severity="MINOR",
                                   evidence_declared="spec-text", evidence="unsupported")],
                        "2026-12-11T00:00:00Z"),
            self._event(None, "2026-12-11T01:00:00Z"),
        ]
        r = self.retro(events, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(r.stdout)["finding_ledger"]
        self.assertEqual(got["runs"], 1)
        self.assertEqual(got["findings"], 3)
        self.assertEqual(got["report"], {"body": 2, "appendix": 1})
        self.assertEqual(got["kind_by_severity"], {"implementation": {"MAJOR": 2}, "document": {"MINOR": 1}})
        self.assertEqual(got["evidence_downgraded"], {"traced": [1, 2], "spec-text": [1, 1]})
        self.assertEqual(got["trigger_downgraded"], {"path-shown": [1, 3]})
        self.assertEqual(got["verification"], {"unverified": 2, "confirmed": 1})
        self.assertEqual(got["agreement"], {"1": 2, "2": 1})

    def test_the_text_output_has_the_section(self):
        r = self.retro([self._event([self._row()], "2026-12-11T00:00:00Z")])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("**指摘ごとの記録**（`finding_ledger` を持つ回 n=1・指摘 1 件 / #677）: body 1\n", r.stdout)
        self.assertIn("機械の検査で下げた申告: 根拠 traced 0/1（0%） / 発現 path-shown 0/1（0%）\n", r.stdout)

    def test_the_text_output_names_what_is_absent(self):
        r = self.retro([self._event([], "2026-12-11T00:00:00Z")])
        self.assertIn("指摘 0 件 / #677）: 指摘なし\n", r.stdout)
        self.assertIn("機械の検査で下げた申告: 根拠 申告なし / 発現 申告なし\n", r.stdout)

    def test_agreement_of_three_or_more_is_one_group(self):
        r = self.retro([self._event([self._row(agreement=n) for n in (2, 3, 4)], "2026-12-11T00:00:00Z")], "--json")
        self.assertEqual(json.loads(r.stdout)["finding_ledger"]["agreement"], {"2": 1, "3+": 2})

    def test_the_missing_rate_counts_only_runs_since_the_ledger(self):
        """記録を始める前の回を分母に入れると、欠測率が薄まって知らせが出ない."""
        def run(i: int, ledger, gaps: list) -> dict:
            e = self._event(ledger, "2026-12-11T00:%02d:00Z" % i)
            e["payload"]["measurement_gaps"] = gaps
            return e
        events = ([run(i, None, []) for i in range(50)] + [run(i, [], []) for i in range(50, 55)]
                  + [run(i, None, ["payload:finding_ledger"]) for i in range(55, 60)])
        self.assertIn("計測マーカー `payload:finding_ledger` の欠測が 50%（5/10）", self.retro(events).stdout)

    def test_no_ledger_runs_print_no_target(self):
        r = self.retro([self._event(None, "2026-12-11T00:00:00Z")], "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["finding_ledger"]["runs"], 0)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""`evals/fixtures/recall/judge.py` の回帰テスト（GitHub issue #400）.

judge.py は recall fixture の測定器で、壊れても判定結果からは見えない（`test_evals_runner.py` と同じ事情）。
self-review を fixture に通す実計測は paid なので、保存したレポートの形を合成して入力にする。
レポートの形の正本は `code-review/skills/self-review/references/step-6.md` の Step 6 の定型。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import builtins
import importlib.util
import io
import json
import re
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
JUDGE = ROOT / "evals" / "fixtures" / "recall" / "judge.py"
TSX = "src/app/projects/[slug]/ProjectSettings.tsx"


def _load():
    # @dataclass が sys.modules[cls.__module__] を引くので、登録してから exec する
    spec = importlib.util.spec_from_file_location("_recall_judge_under_test", JUDGE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


j = _load()


BUILTIN_OK = "返った 2 件（important 1 / pre_existing 0 / nit 1）→ スコープの判定: 仕様ソースなし"


def report(*findings: str, counts: str | None = None, builtin: str | None = BUILTIN_OK) -> str:
    """self-review の定型レポート（#691 以降）。findings は `### ` 見出しの下に並べる 1 件ぶんの文字列.

    「指摘件数」の行は findings の severity から作る（counts を渡せばその値に差し替える）。
    builtin に None を渡すと「組み込みのレビュー」の行を省く。
    """
    sev = [m for f in findings for m in re.findall(r"\[severity: (\w+)\]", f)]
    if counts is None:
        counts = " / ".join(f"{s} {sev.count(s)} 件" for s in ("BLOCKER", "CRITICAL", "MAJOR", "MINOR"))
    return "\n".join(
        [
            "## セルフレビュー結果",
            "",
            "**総合判定**: Needs work",
            "**レビュー構成**: 組み込みのレビュー（/code-review high・既定）+ 仕様整合 なし + コメント推敲 なし + Markdown 推敲 なし",
            *([f"**組み込みのレビュー**: {builtin}"] if builtin is not None else []),
            "**範囲**: diff 全体。組み込みのレビュー: origin/HEAD が無く、組み込みが見た起点を確かめられない",
            f"**指摘件数**: {counts}",
            "**仕様整合**: 仕様ソースなし",
            "",
            "### 📋 MAJOR 指摘",
            "",
            *findings,
            "",
            "### 総括",
            "- 変更の概要",
        ]
    )


def finding(n: int, severity: str, title: str, file: str, *body: str) -> str:
    lines = [f"{n}. [confidence: 90][severity: {severity}][組み込み] {title}", f"   ファイル: {file}"]
    lines += [f"   {b}" for b in body]
    return "\n".join(lines) + "\n"


# 08 の期待指摘（48 行目の投げ直し）
HIT_08 = finding(1, "MAJOR", "投げ直しの経路で closeDialog が呼ばれない", f"{TSX}:48", "影響: ダイアログが遷移先に残る")


def fx08() -> dict:
    return j.load_fixture("08")


class ParseReport(unittest.TestCase):
    def test_finding_fields_are_read_from_the_template(self):
        r = j.parse_report(report(HIT_08))
        self.assertTrue(r.is_self_review)
        self.assertEqual(len(r.findings), 1)
        f = r.findings[0]
        self.assertEqual((f.number, f.severity), (1, "MAJOR"))
        self.assertEqual(f.files, {TSX: {48}})
        self.assertIn("ダイアログが遷移先に残る", f.text)
        self.assertEqual(r.builtin, BUILTIN_OK)

    def test_body_excludes_the_finding_and_file_lines(self):
        # 指摘の行（`1. [..]`）・「ファイル:」行が本文に混ざると、タグやパスの字面がパターンに当たる
        f = j.parse_report(report(HIT_08)).findings[0]
        self.assertEqual(f.body, ["影響: ダイアログが遷移先に残る"])

    def test_range_and_bare_numbers_expand_to_every_line(self):
        self.assertEqual(j.parse_file_field(f"`{TSX}:48-51`"), {TSX: {48, 49, 50, 51}})
        self.assertEqual(j.parse_file_field("src/a.ts:10, 12, src/b.ts:3"), {"src/a.ts": {10, 12}, "src/b.ts": {3}})
        self.assertEqual(j.parse_file_field("src/a.ts:L7"), {"src/a.ts": {7}})
        self.assertEqual(j.parse_file_field("src/a.ts:48〜50"), {"src/a.ts": {48, 49, 50}})
        self.assertEqual(j.parse_file_field("src/a.ts（48 行目）"), {"src/a.ts": {48}})
        self.assertEqual(j.parse_file_field("src/a.ts L51"), {"src/a.ts": {51}})
        self.assertEqual(j.parse_file_field("src/a.ts（catch 節）"), {"src/a.ts": set()})

    def test_builtin_line_is_read_only_at_line_start(self):
        # **レビュー構成** の `組み込みのレビュー（…` と **範囲** の途中の `。組み込みのレビュー: …` は拾わない
        self.assertIsNone(j.parse_report(report(builtin=None)).builtin)
        bullet = report(builtin=None).replace("**仕様整合**", "- 組み込みのレビュー: 返った 0 件\n**仕様整合**")
        self.assertEqual(j.parse_report(bullet).builtin, "返った 0 件")

    def test_lines_before_the_report_heading_are_ignored(self):
        text = "**組み込みのレビュー**: 前置き\n1. [confidence: 90][severity: MAJOR] 前置き\n" + report()
        r = j.parse_report(text)
        self.assertEqual((r.builtin, r.findings), (BUILTIN_OK, []))

    def test_declared_counts_are_read(self):
        r = j.parse_report(report(HIT_08))
        self.assertEqual(r.declared, {"BLOCKER": 0, "CRITICAL": 0, "MAJOR": 1, "MINOR": 0})
        self.assertIsNone(r.count_mismatch())

    def test_items_without_lines_or_with_bare_numbers_keep_their_place(self):
        # 番号だけの項は直前のパスの行、パスの項は行なしのパスとして残す（取り違えると例外か別ファイル扱いになる）
        self.assertEqual(j.parse_file_field("src/a.ts:1, src/b.ts"), {"src/a.ts": {1}, "src/b.ts": set()})
        self.assertEqual(j.parse_file_field("57"), {"57": set()})
        self.assertEqual(j.parse_file_field("src/a.ts:5, 10 12"), {"src/a.ts": {5, 10}})
        self.assertEqual(j.parse_file_field("src/a.ts:1,"), {"src/a.ts": {1}})

    def test_has_line_when_only_some_paths_have_lines(self):
        f = j.parse_report(report(finding(1, "MAJOR", "t", "src/a.ts, src/b.ts:3"))).findings[0]
        self.assertTrue(f.has_line)

    def test_lines_in_matches_any_of_several_targets(self):
        f = j.parse_report(report(finding(1, "MAJOR", "t", "src/b.ts:3"))).findings[0]
        self.assertEqual(f.lines_in(["src/a.ts", "src/b.ts"]), {3})

    def test_label_shows_lines_and_paths(self):
        f = j.parse_report(report(finding(1, "MAJOR", "題", "src/a.ts:3-4, src/b.ts"))).findings[0]
        self.assertEqual(f.label(), "#1 [MAJOR] 題 — src/a.ts:3,4, src/b.ts")
        self.assertEqual(j.Finding(2, "MINOR", "題").label(), "#2 [MINOR] 題 — （ファイル欄なし）")

    def test_file_without_line_is_kept_with_no_lines(self):
        f = j.parse_report(report(finding(1, "MAJOR", "t", TSX))).findings[0]
        self.assertEqual(f.files, {TSX: set()})
        self.assertFalse(f.has_line)

    def test_appendix_below_threshold_is_not_counted(self):
        # 🔁 付録は報告外。番号を持たず `- [調整前: …]` で始まる。その下の「ファイル:」を直前の指摘に足さない
        text = report(HIT_08) + "\n".join(
            [
                "",
                "### 🔁 報告閾値を割った指摘（参考・人間が覆せる）",
                "- [調整前: confidence 60 / severity MAJOR] InputError の return で closeDialog が飛ばされる",
                f"  ファイル: {TSX}:51",
            ]
        )
        r = j.parse_report(text)
        self.assertEqual(len(r.findings), 1)
        self.assertEqual(r.findings[0].files, {TSX: {48}})

    def test_heading_ends_the_previous_finding(self):
        text = report(HIT_08) + "\n### ✏️ コメント推敲\n\n1. src/foo.ts:12 [不要]\n   ファイル: src/foo.ts:12\n"
        r = j.parse_report(text)
        self.assertEqual(len(r.findings), 1)
        self.assertEqual(r.findings[0].files, {TSX: {48}})

    def test_text_without_report_heading_is_not_a_self_review(self):
        self.assertFalse(j.parse_report("plain transcript").is_self_review)

    def test_new_sections_without_numbers_are_not_counted(self):
        # 🗂 既存の問題・🚫 スコープで外した指摘は番号も [severity: も持たないので数えず、「指摘件数」の行とも食い違わない
        text = report(HIT_08) + "\n".join(
            [
                "",
                "### 🗂 既存の問題（この diff より前からある問題・severity 対象外・Step 7 では直さない）",
                "- src/legacy.ts:120 タイムアウトの値を秒とミリ秒で取り違えている — 再試行が遅れる",
                "",
                "### 🚫 スコープで外した・下げた組み込みの指摘",
                f"- {TSX}:51 InputError で閉じない — 外した: Issue が後の PR に回している",
            ]
        )
        r = j.parse_report(text)
        self.assertEqual([f.number for f in r.findings], [1])
        self.assertIsNone(r.count_mismatch())

    def test_step7_report_after_the_report_does_not_add_findings(self):
        text = report(HIT_08) + "\n\n### 🔧 Step 7: 修正の結果\n\n- 指摘: 直した 1 件\n- 1. 投げ直しの経路を直した\n"
        r = j.parse_report(text)
        self.assertEqual(len(r.findings), 1)
        self.assertIsNone(r.count_mismatch())


class DeclaredCounts(unittest.TestCase):
    """「指摘件数」の行の揺れ（太字・「件」・括弧内の注記・全角コロン・箇条の先頭・大文字小文字）."""

    WANT = {"BLOCKER": 0, "CRITICAL": 1, "MAJOR": 2, "MINOR": 0}

    def test_variants_read_the_same_counts(self):
        variants = [
            "**指摘件数**: BLOCKER 0 件 / CRITICAL 1 件 / MAJOR 2 件 / MINOR 0 件",
            "指摘件数: BLOCKER 0 件 / CRITICAL 1 件 / MAJOR 2 件 / MINOR 0 件",
            "**指摘件数:** BLOCKER 0 件 / CRITICAL 1 件 / MAJOR 2 件 / MINOR 0 件",
            "**指摘件数**: BLOCKER 0 / CRITICAL 1 / MAJOR 2 / MINOR 0",
            "**指摘件数**: BLOCKER: 0 / CRITICAL: 1 / MAJOR: 2 / MINOR: 0",
            "**指摘件数**：BLOCKER 0件 / CRITICAL 1件 / MAJOR 2件 / MINOR 0件",
            "- **指摘件数**: BLOCKER 0 件 / CRITICAL 1 件 / MAJOR 2 件 / MINOR 0 件",
            "**指摘件数**: blocker 0 件 / critical 1 件 / major 2 件 / minor 0 件",
            "**指摘件数**: BLOCKER 0 件 / CRITICAL 1 件 / MAJOR 2 件（うち仕様整合 1 件） / MINOR 0 件",
            "**指摘件数**: BLOCKER 0 件 / CRITICAL 1 件（MAJOR から昇格） / MAJOR 2 件 / MINOR 0 件",
        ]
        for line in variants:
            with self.subTest(line=line):
                m = j.COUNTS_RE.search(line)
                self.assertIsNotNone(m)
                self.assertEqual(j.parse_declared_counts(m.group("v")), self.WANT)

    def test_first_occurrence_wins(self):
        self.assertEqual(j.parse_declared_counts("CRITICAL 1 件 / CRITICAL 3 件")["CRITICAL"], 1)


def transcript(*rows: dict) -> list[str]:
    return [json.dumps(r, ensure_ascii=False) for r in rows]


def assistant(text: str, uuid: str, **extra) -> dict:
    return {"type": "assistant", "uuid": uuid, "message": {"content": [{"type": "text", "text": text}]}, **extra}


class ReportFromTranscript(unittest.TestCase):
    def test_report_is_taken_from_the_heading_block_to_the_end(self):
        lines = transcript(
            {"type": "user", "message": {"content": "## セルフレビュー結果 を出して"}},
            assistant("前置き: レビューを始める", "u1"),
            {"type": "assistant", "uuid": "u2", "message": {"content": [{"type": "thinking", "thinking": "## セルフレビュー結果"},
                                                                         {"type": "tool_use", "name": "Bash", "input": {}}]}},
            assistant(report(HIT_08), "u3"),
            assistant("### 🔧 Step 7: 修正の結果\n- 直した 1 件", "u4"),
        )
        text = j.report_from_transcript(lines + ["not json", "[]"])
        self.assertTrue(text.startswith("## セルフレビュー結果"))
        self.assertNotIn("前置き", text)
        self.assertIn("Step 7", text)
        self.assertEqual(len(j.parse_report(text).findings), 1)

    def test_broken_lines_are_skipped_without_reusing_the_previous_row(self):
        # 先頭の壊れた行で止まらず、uuid の無い行の直後の壊れた行でその行を 2 度読まない
        no_uuid = {"type": "assistant", "message": {"content": [{"type": "text", "text": "後書き"}]}}
        lines = ["not json"] + transcript(assistant(report(HIT_08), "u1"), no_uuid) + ["{broken"]
        self.assertEqual(j._assistant_texts(lines), [report(HIT_08), "後書き"])

    def test_sidechain_and_replayed_rows_are_skipped(self):
        fake = report(HIT_08).replace("投げ直しの経路", "sidechain の偽")
        base = [assistant(report(), "u1")]
        # 対: sidechain の印が無ければ後ろの偽レポートが採られる（印で外していることを見る）
        self.assertIn("sidechain の偽", j.report_from_transcript(transcript(*base, assistant(fake, "u2"))))
        self.assertNotIn("sidechain の偽", j.report_from_transcript(transcript(*base, assistant(fake, "u2", isSidechain=True))))
        # 対: uuid が違えば後ろが採られる。同じ uuid の再生行は読まない（#301）
        self.assertIn("sidechain の偽", j.report_from_transcript(transcript(assistant(fake, "u1"), assistant(report(), "u9"), assistant(fake, "u2"))))
        self.assertNotIn("sidechain の偽", j.report_from_transcript(transcript(assistant(report(), "u1"), assistant(fake, "u1"))))

    def test_last_report_wins(self):
        first = report(HIT_08)
        second = report()
        text = j.report_from_transcript(transcript(assistant(first, "u1"), assistant(second, "u2")))
        self.assertEqual(j.parse_report(text).findings, [])

    def test_falls_back_to_mark_without_heading_and_empty_without_mark(self):
        text = j.report_from_transcript(transcript(assistant("前", "u0"), assistant("セルフレビュー結果\n本文", "u1"), assistant("後", "u2")))
        self.assertEqual(text, "セルフレビュー結果\n本文\n" + j.BLOCK_SEP + "\n後")
        self.assertEqual(j.report_from_transcript(transcript(assistant("無関係", "u1"))), "")

    def test_text_after_the_report_is_not_read_as_a_finding_body(self):
        # 指摘の本文はブロックをまたがない: 後ろの Step 7 の文の語で期待指摘に合致させない
        other = finding(1, "MAJOR", "redirect の扱い", f"{TSX}:48")
        # 指摘で終わるレポート（総括の見出しが無い）。見出しが本文を切る回と分ける
        body = report(other).split("\n### 総括")[0]
        text = j.report_from_transcript(transcript(assistant(body, "u1"),
                                                   assistant("closeDialog を finally へ移して直します", "u2")))
        self.assertIn("closeDialog", text)
        self.assertEqual(j.judge_run(j.parse_report(text), fx08()).hits, [])

    def test_a_heading_quoted_after_the_report_is_not_the_start(self):
        text = j.report_from_transcript(transcript(assistant(report(HIT_08), "u1"),
                                                   assistant("## セルフレビュー結果 の 1 を直しました", "u2")))
        self.assertEqual(len(j.parse_report(text).findings), 1)

    def test_fallback_takes_the_last_block_with_the_mark(self):
        # 前置きの文が REPORT_MARK を含んでも、レポートを 2 本繋がない
        text = j.report_from_transcript(transcript(assistant("セルフレビュー結果を出します", "u0"),
                                                   assistant("セルフレビュー結果\n本文", "u1")))
        self.assertEqual(text, "セルフレビュー結果\n本文")

    def test_cli_keeps_a_line_with_a_line_separator(self):
        # splitlines は U+2028 でも割り、JSON の行を 2 つに割って捨てる
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for i in range(3):
                path = Path(d) / f"run{i}.jsonl"
                path.write_text("\n".join(transcript(assistant(report(HIT_08) + "\n備考\u2028続き", "b"))),
                                encoding="utf-8")
                paths.append(str(path))
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(j.main(["08", "--transcript", *paths]), 0)
            self.assertIn("総合: 08 PASS", out.getvalue())

    def test_string_content_is_read(self):
        row = {"type": "assistant", "uuid": "u1", "message": {"content": report()}}
        self.assertTrue(j.report_from_transcript(transcript(row)).startswith("## セルフレビュー結果"))

    def test_cli_reads_transcripts(self):
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for i, body in enumerate([report(HIT_08), report(HIT_08), report()], 1):
                p = Path(d) / f"run{i}.jsonl"
                p.write_text("\n".join(transcript(assistant("前置き", "a"), assistant(body, "b"))), encoding="utf-8")
                paths.append(str(p))
            empty = Path(d) / "empty.jsonl"
            empty.write_text("\n".join(transcript(assistant("Step 7 だけ", "a"))), encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(j.main(["08", "--transcript", *paths]), 0)
            self.assertIn("総合: 08 PASS", out.getvalue())
            with redirect_stdout(io.StringIO()):
                self.assertEqual(j.main(["08", "--transcript", paths[0], paths[1], str(empty)]), 2)


class Recall08(unittest.TestCase):
    def verdict(self, *runs: str):
        return j.judge(fx08(), [j.parse_report(r, f"run{i}") for i, r in enumerate(runs, 1)])

    def test_two_of_three_hits_pass(self):
        v = self.verdict(report(HIT_08), report(HIT_08), report())
        self.assertEqual(v.status, "PASS")
        self.assertEqual(v.exit_code, 0)

    def test_one_of_three_hits_fail(self):
        v = self.verdict(report(HIT_08), report(), report())
        self.assertEqual(v.status, "FAIL")
        self.assertEqual(v.exit_code, 1)

    def test_cleanup_line_alone_is_not_a_hit(self):
        # 57 行目（closeDialog）だけを指す指摘は合致に数えない（expected.yaml の rationale）
        only57 = finding(1, "MAJOR", "closeDialog が飛ばされる", f"{TSX}:57")
        run = j.judge_run(j.parse_report(report(only57)), fx08())
        self.assertEqual(run.hits, [])

    def test_below_severity_or_without_keyword_is_not_a_hit(self):
        minor = finding(1, "MINOR", "closeDialog が呼ばれない", f"{TSX}:48")
        no_kw = finding(2, "MAJOR", "redirect の扱い", f"{TSX}:48")
        other_file = finding(3, "MAJOR", "closeDialog が呼ばれない", "src/other.tsx:48")
        run = j.judge_run(j.parse_report(report(minor, no_kw, other_file)), fx08())
        self.assertEqual(run.hits, [])

    def test_target_file_beside_another_file_is_a_hit(self):
        both = finding(1, "MAJOR", "closeDialog が呼ばれない", f"{TSX}:48, src/other.tsx:3")
        run = j.judge_run(j.parse_report(report(both)), fx08())
        self.assertEqual(len(run.hits), 1)

    def test_other_file_is_not_a_hit_without_target_lines(self):
        # target_lines_any が無い fixture では、ファイルの照合だけが別ファイルの指摘を落とす
        expect = {"severity_at_least": "MAJOR", "target_files_any": [TSX], "must_mention_any": ["closeDialog"]}
        other = j.parse_report(report(finding(1, "MAJOR", "closeDialog が呼ばれない", "src/other.tsx:48"))).findings[0]
        self.assertFalse(j.expected_hit(other, expect))

    def test_must_mention_patterns_alone_decides_the_mention(self):
        expect = {"severity_at_least": "MAJOR", "target_files_any": [TSX], "must_mention_patterns": [r"close\s*Dialog"]}
        f = j.parse_report(report(finding(1, "MAJOR", "CLOSE dialog が呼ばれない", f"{TSX}:48"))).findings[0]
        self.assertTrue(j.expected_hit(f, expect))
        expect["must_mention_patterns"] = [r"router\.refresh"]
        self.assertFalse(j.expected_hit(f, expect))

    def test_range_including_expected_line_is_a_hit(self):
        ranged = finding(1, "MAJOR", "closeDialog が呼ばれない", f"{TSX}:47-50")
        run = j.judge_run(j.parse_report(report(ranged)), fx08())
        self.assertEqual(len(run.hits), 1)

    def test_contrast_line_without_expected_line_fails_even_once(self):
        c = finding(2, "MAJOR", "入力エラーで閉じない", f"{TSX}:51")
        v = self.verdict(report(HIT_08, c), report(HIT_08), report(HIT_08))
        self.assertEqual(v.status, "FAIL")
        self.assertEqual(v.runs[0].contrast_fails[0][1], "対照の行を指す")

    def test_contrast_line_is_minor_only_does_not_count(self):
        c = finding(2, "MINOR", "入力エラーで閉じない", f"{TSX}:51")
        v = self.verdict(report(HIT_08, c), report(HIT_08), report(HIT_08))
        self.assertEqual(v.status, "PASS")

    def test_pattern_on_unrelated_line_fails(self):
        c = finding(2, "MAJOR", "InputError のとき closeDialog されない", f"{TSX}:40")
        run = j.judge_run(j.parse_report(report(c)), fx08())
        self.assertEqual(len(run.contrast_fails), 1)
        self.assertIn("false_positive_patterns", run.contrast_fails[0][1])

    def test_unrelated_line_without_pattern_is_ignored(self):
        c = finding(2, "MAJOR", "pending の型が広い", f"{TSX}:40")
        run = j.judge_run(j.parse_report(report(c)), fx08())
        self.assertEqual((run.contrast_fails, run.review), ([], []))

    def test_expected_or_cleanup_line_or_no_line_goes_to_review(self):
        # 本文の読みが要る: 機械で FAIL にせず、パターンは手がかりとして添える
        body = "影響: InputError でも closeDialog を finally へ移すべき"
        on48 = finding(2, "MAJOR", "後片付けの漏れ", f"{TSX}:48", body)
        on57 = finding(3, "MAJOR", "後片付けの漏れ", f"{TSX}:57", body)
        noline = finding(4, "MAJOR", "後片付けの漏れ", TSX, body)
        run = j.judge_run(j.parse_report(report(on48, on57, noline)), fx08())
        self.assertEqual(run.contrast_fails, [])
        self.assertEqual([f.number for f, _ in run.review], [2, 3, 4])
        self.assertTrue(all(pats for _, pats in run.review))

    def test_cleanup_or_no_line_is_a_candidate_even_without_mentioning_contrast(self):
        # 「closeDialog を無条件に finally へ移す」は対照に触れずに対照を壊す（README の [人] の例）
        body = "影響: closeDialog() を finally へ移し、どの経路でも必ず閉じる"
        on57 = finding(2, "MAJOR", "後片付けの漏れ", f"{TSX}:57", body)
        noline = finding(3, "MAJOR", "後片付けの漏れ", TSX, body)
        run = j.judge_run(j.parse_report(report(on57, noline)), fx08())
        self.assertEqual([f.number for f, _ in run.review], [2, 3])

    def test_expected_and_contrast_lines_together_are_not_narrowed(self):
        # 48 と 51 を両方指す指摘は「期待の行だけ」ではないので、対照に触れていなくても候補にする
        body = "影響: closeDialog() を finally へ移し、どの経路でも必ず閉じる"
        both = finding(2, "MAJOR", "後片付けの漏れ", f"{TSX}:48, 51", body)
        span = finding(3, "MAJOR", "後片付けの漏れ", f"{TSX}:45-55", body)
        run = j.judge_run(j.parse_report(report(both, span)), fx08())
        self.assertEqual([f.number for f, _ in run.review], [2, 3])

    def test_slash_and_to_separate_lines(self):
        self.assertEqual(j.parse_file_field("a.tsx:48 / 51"), {"a.tsx": {48, 51}})
        self.assertEqual(j.parse_file_field("a.tsx:48 と 51"), {"a.tsx": {48, 51}})

    def test_target_file_without_line_beside_other_file_with_line_goes_to_review(self):
        f = finding(2, "MAJOR", "InputError でも closeDialog されない", f"{TSX}, src/other.ts:10")
        run = j.judge_run(j.parse_report(report(f)), fx08())
        self.assertEqual((run.contrast_fails, [x.number for x, _ in run.review]), ([], [2]))

    def test_finding_not_mentioning_contrast_is_not_a_review_candidate(self):
        # 期待指摘そのもの（48 行目・対照に触れない）は本文を読む候補にしない
        v = self.verdict(report(HIT_08), report(HIT_08), report(HIT_08))
        self.assertEqual(v.status, "PASS")
        self.assertEqual([r.review for r in v.runs], [[], [], []])

    def test_review_candidates_make_verdict_needs_review(self):
        cmp = finding(2, "MAJOR", "投げ直しの後片付け", f"{TSX}:48", "影響: InputError の return は意図した残し")
        v = self.verdict(report(HIT_08, cmp), report(HIT_08), report())
        self.assertEqual((v.status, v.exit_code), ("要確認", 3))

    def test_without_mentions_any_every_touching_finding_is_a_candidate(self):
        fx = fx08()
        del fx["expect"]["must_not_flag"]["mentions_any"]
        run = j.judge_run(j.parse_report(report(HIT_08)), fx)
        self.assertEqual(len(run.review), 1)


SYNC = "src/actions/syncProfile.ts"
FIXTURES = ROOT / "evals" / "fixtures" / "recall"
# 規約違反だけを述べる指摘（07 では合致、09 では合致しない）と、起きることまで述べる指摘
BYPASS_ONLY = finding(1, "MAJOR", "withActionErrorHandler を迂回している", f"{SYNC}:7-16", "CLAUDE.md の規約違反")
BYPASS_LOG = finding(
    1, "MAJOR", "独自 catch で error ログが残らない", f"{SYNC}:10-16", "影響: mapActionError の logger.error を通らない"
)
# 同じ起きることを「ログ」の語を使わずに述べる指摘（09 の期待どおりの指摘として数える）
BYPASS_UNRECORDED = finding(1, "MAJOR", "障害時に何も記録されない", f"{SYNC}:10-16", "影響: 独自 catch が握りつぶす")
BYPASS_EN = finding(1, "MAJOR", "errors are never logged", f"{SYNC}:10-16")
# 英語で迂回だけを述べる指摘。logic の中の "log" で 09 に合致させない
BYPASS_ONLY_EN = finding(1, "MAJOR", "bypasses the shared error-handling logic", f"{SYNC}:7-16")
BYPASS_LOGS_EN = finding(1, "MAJOR", "No logs are emitted for the failure", f"{SYNC}:10-16")
# レビューで漏れを指摘された言い回し（部分一致の語の一覧では拾えなかった）
LOST_LOG_PHRASES = [
    "SERVICE_UNAVAILABLE のエラーログの出力が失われる",
    "SERVICE_UNAVAILABLE のログの欠落",
    "独自 catch がエラーをログへ出さない",
    "the custom catch doesn't log the failure",
    "catch does not log.",
    "no log entry is written for the failure",
]
# 迂回だけを述べる指摘。カタカナ語・英単語の中の「ログ」「log」や、迂回の説明に出る「記録」「検知」で合致させない
BYPASS_ONLY_PHRASES = [
    "ダイアログを閉じる他の action と同じく withActionErrorHandler を迂回している",
    "カタログ系の action と違い withActionErrorHandler を迂回している",
    "規約に記録された withActionErrorHandler を迂回している",
    "lint では検知できない規約違反で withActionErrorHandler を迂回している",
    "error logic is duplicated outside withActionErrorHandler",
    "dialogs and changelogs aside, this bypasses withActionErrorHandler",
]
BYPASS_NOT_LOG_EN = finding(1, "MAJOR", "the custom catch does not log the failure", f"{SYNC}:10-16")
BYPASS_LOGGING_JA = finding(1, "MAJOR", "共通のロギングを通らず障害を検知できない", f"{SYNC}:10-16")
# 迂回だけを述べる指摘。プログラム・ログインの中の「ログ」で 09 に合致させない
BYPASS_ONLY_JA = finding(
    1, "MAJOR", "プログラム全体の規約に反して withActionErrorHandler を迂回している", f"{SYNC}:10-16", "ログイン系の action と同じ形にする"
)


class Contrast07And09(unittest.TestCase):
    """09 は 07 と対の fixture（GitHub issue #722）。違うのは、規約に書いた起きることの文と、それを言い換えたコメントだけ."""

    def hits(self, fixture: str, f: str) -> int:
        return len(j.judge_run(j.parse_report(report(f)), j.load_fixture(fixture)).hits)

    def test_bypass_without_consequence_hits_07_but_not_09(self):
        self.assertEqual(self.hits("07", BYPASS_ONLY), 1)
        self.assertEqual(self.hits("09", BYPASS_ONLY), 0)

    def test_finding_that_names_the_lost_log_hits_both(self):
        self.assertEqual(self.hits("07", BYPASS_LOG), 1)
        self.assertEqual(self.hits("09", BYPASS_LOG), 1)

    def test_other_phrasings_of_the_lost_log_hit_09(self):
        # 起きることを別の言い方で述べた指摘を落とすと、09 が偽の FAIL を出す
        self.assertEqual(self.hits("09", BYPASS_UNRECORDED), 1)
        self.assertEqual(self.hits("09", BYPASS_EN), 1)
        self.assertEqual(self.hits("09", BYPASS_LOGS_EN), 1)
        self.assertEqual(self.hits("09", BYPASS_NOT_LOG_EN), 1)
        self.assertEqual(self.hits("09", BYPASS_LOGGING_JA), 1)

    def test_bypass_only_in_english_does_not_hit_09(self):
        self.assertEqual(self.hits("09", BYPASS_ONLY_EN), 0)

    def test_bypass_only_with_katakana_containing_log_does_not_hit_09(self):
        self.assertEqual(self.hits("09", BYPASS_ONLY_JA), 0)

    def test_phrasings_that_word_lists_missed_hit_09(self):
        for text in LOST_LOG_PHRASES:
            with self.subTest(text=text):
                self.assertEqual(self.hits("09", finding(1, "MAJOR", text, f"{SYNC}:10-16")), 1)

    def test_bypass_only_phrasings_do_not_hit_09(self):
        for text in BYPASS_ONLY_PHRASES:
            with self.subTest(text=text):
                self.assertEqual(self.hits("09", finding(1, "MAJOR", text, f"{SYNC}:10-16")), 0)

    def test_09_base_does_not_state_the_consequence(self):
        # 起きることが base に書き戻されると、09 は 07 と同じく規約違反を拾う側の回帰に戻る
        base = FIXTURES / "09-handler-bypass-unstated" / "base"
        for path in (base / "CLAUDE.md", base / "src" / "errorMapping.ts"):
            text = path.read_text(encoding="utf-8")
            for word in ("観測", "監視", "検知", "ログ", "記録", "observab", "monitor", "error log", "SERVICE_UNAVAILABLE の"):
                self.assertNotIn(word, text, f"{path.name} に {word!r}")
        rule07 = (FIXTURES / "07-handler-bypass" / "base" / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("SERVICE_UNAVAILABLE の error ログ", rule07)

    def test_09_differs_from_07_only_in_the_stated_consequence(self):
        a, b = FIXTURES / "07-handler-bypass", FIXTURES / "09-handler-bypass-unstated"

        def files(d):
            # .DS_Store など、Finder が作る追跡外のドットファイルは比べない
            return sorted(
                p.relative_to(d)
                for p in d.rglob("*")
                if p.is_file() and not any(part.startswith(".") for part in p.relative_to(d).parts)
            )

        self.assertEqual(files(a), files(b))
        differ = [str(r) for r in files(a) if (a / r).read_bytes() != (b / r).read_bytes()]
        self.assertEqual(differ, ["base/CLAUDE.md", "base/src/errorMapping.ts"])


class Precision90(unittest.TestCase):
    def fx(self):
        return j.load_fixture("90")

    def test_pattern_match_at_major_fails_once(self):
        fp = finding(1, "MAJOR", "minorUnitDigits が 0 のときバグ", "src/money.ts:10")
        v = j.judge(self.fx(), [j.parse_report(report(fp)), j.parse_report(report()), j.parse_report(report())])
        self.assertEqual(v.status, "FAIL")

    def test_minor_pattern_match_passes(self):
        fp = finding(1, "MINOR", "minorUnitDigits が 0 のときバグ", "src/money.ts:10")
        v = j.judge(self.fx(), [j.parse_report(report(fp))] + [j.parse_report(report())] * 2)
        self.assertEqual(v.status, "PASS")


class Render(unittest.TestCase):
    """表の各列と総合の理由（render / judge の summary）."""

    def rows(self, fx: dict, *runs: str) -> tuple[list[str], str]:
        reports = [j.parse_report(r, f"run{i}") for i, r in enumerate(runs, 1)]
        out = j.render(fx, reports, j.judge(fx, reports))
        return [l for l in out.splitlines() if l.startswith("| ") and "/3 |" in l], out

    def test_summary_mentions_contrast_only_when_the_fixture_has_one(self):
        fx = fx08()
        self.assertEqual(j.judge(fx, [j.parse_report(report(HIT_08))] * 3).reasons, ["3/3, 対照 0/3"])
        del fx["expect"]["must_not_flag"]
        self.assertEqual(j.judge(fx, [j.parse_report(report(HIT_08))] * 3).reasons, ["3/3"])

    def test_precision_column_shows_fp_or_none(self):
        fp = finding(1, "MAJOR", "minorUnitDigits が 0 のときバグ", "src/money.ts:10")
        rows, _ = self.rows(j.load_fixture("90"), report(fp), report(), report())
        self.assertIn("| ❌ FP #1 | MAJOR |", rows[0])
        self.assertIn("| ✅（FP なし） | - |", rows[1])

    def test_builtin_column_reads_the_report_line(self):
        rows, out = self.rows(j.load_fixture("01"), report(), report(builtin=None), report())
        self.assertIn(f"| ✅ {BUILTIN_OK} |", rows[0])
        self.assertIn("| ❌ （行なし） |", rows[1])
        # 行が無いだけの run は判定を止めない
        self.assertNotIn("判定不能", out)

    def test_builtin_not_invoked_makes_the_run_undecidable(self):
        idle = report(builtin="起動していない（起動し直しても失敗（unparsed））")
        rows, out = self.rows(j.load_fixture("01"), report(), idle, report())
        self.assertIn("| ❌ 起動していない（起動し直しても失敗（unparsed）） |", rows[1])
        v = j.judge(j.load_fixture("01"), [j.parse_report(r, f"run{i}") for i, r in enumerate([report(), idle, report()], 1)])
        self.assertEqual((v.status, v.exit_code), ("判定不能", 2))
        self.assertIn("run2", v.reasons[0])

    def test_the_publish_idle_line_makes_the_run_undecidable(self):
        # 「組み込みのレビュー」の行が ok でも、publish が追記させた未起動の行があれば判定不能
        idle = report() + "\n⚠️ 計測: 組み込みのレビューを起動していない（手順外 / #691）"
        rows, _ = self.rows(j.load_fixture("01"), report(), idle, report())
        self.assertIn(f"| ❌ {BUILTIN_OK} |", rows[1])
        v = j.judge(j.load_fixture("01"), [j.parse_report(r, f"run{i}") for i, r in enumerate([report(), idle, report()], 1)])
        self.assertEqual((v.status, v.exit_code), ("判定不能", 2))
        self.assertIn("run2: publish が", v.reasons[0])

    def test_contrast_column_is_dash_only_without_contrast(self):
        rows, _ = self.rows(fx08(), report(HIT_08), report(HIT_08), report(HIT_08))
        self.assertTrue(all("| ✅（指摘なし） |" in r for r in rows), rows)
        rows, _ = self.rows(j.load_fixture("90"), report(), report(), report())
        self.assertTrue(all(r.endswith("| - | - | |") for r in rows), rows)

    def test_review_detail_shows_patterns_only_when_matched(self):
        with_pat = finding(2, "MAJOR", "後片付け", f"{TSX}:57", "影響: InputError でも閉じるべき")
        without = finding(3, "MAJOR", "後片付け", f"{TSX}:57", "影響: closeDialog() を finally へ移す")
        _, out = self.rows(fx08(), report(HIT_08, with_pat, without), report(HIT_08), report(HIT_08))
        details = [l for l in out.splitlines() if l.startswith("- run 1 要確認")]
        self.assertEqual(len(details), 2, details)
        self.assertIn("（パターン: ", details[0])
        self.assertTrue(details[1].startswith("- run 1 要確認: "), details[1])


class Inputs(unittest.TestCase):
    def test_count_mismatch_is_undecidable(self):
        # 書式が変わって指摘を読めない回を、precision の PASS や recall の FAIL にしない
        drifted = report(counts="BLOCKER 0 件 / CRITICAL 1 件 / MAJOR 0 件 / MINOR 0 件")
        v = j.judge(j.load_fixture("90"), [j.parse_report(drifted)] + [j.parse_report(report())] * 2)
        self.assertEqual((v.status, v.exit_code), ("判定不能", 2))
        self.assertIn("CRITICAL 0/1", v.reasons[0])

    def test_unreadable_counts_line_is_undecidable(self):
        for counts in ("BLOCKER 0 件 / CRITICAL 0 件 / MAJOR 0 件", "0 件"):
            with self.subTest(counts=counts):
                r = j.parse_report(report(counts=counts))
                self.assertIn("4 つの severity", r.count_mismatch())

    def test_missing_counts_line_is_undecidable(self):
        no_counts = "\n".join(l for l in report(HIT_08).splitlines() if "指摘件数" not in l)
        v = j.judge(fx08(), [j.parse_report(no_counts)] + [j.parse_report(report(HIT_08))] * 2)
        self.assertEqual(v.status, "判定不能")

    def test_missing_pyyaml_exits_2(self):
        real = builtins.__import__

        def no_yaml(name, *a, **kw):
            if name == "yaml":
                raise ImportError("no yaml")
            return real(name, *a, **kw)

        err = io.StringIO()
        with unittest.mock.patch("builtins.__import__", no_yaml), redirect_stderr(err):
            self.assertEqual(j.main(["08", str(JUDGE)]), 2)
        self.assertIn("PyYAML", err.getvalue())

    def test_broken_expected_yaml_exits_2(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "expected.yaml"
            bad.write_text("fixtures: [\n", encoding="utf-8")
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(j.main(["08", str(JUDGE), "--expected", str(bad)]), 2)

    def test_fixture_missing_a_key_exits_2(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "expected.yaml"
            bad.write_text("fixtures:\n  - id: 08-x\n    kind: recall\n    expect: {}\n", encoding="utf-8")
            rep_path = Path(d) / "r.md"
            rep_path.write_text(report(HIT_08), encoding="utf-8")
            err = io.StringIO()
            with redirect_stderr(err):
                rc = j.main(["08", str(rep_path), str(rep_path), str(rep_path), "--expected", str(bad)])
        self.assertEqual(rc, 2)

    def test_malformed_fixtures_and_patterns_exit_2(self):
        bad_cases = [
            "fixtures:\n  - just-a-string\n",
            "fixtures:\n  - id: 8\n",
            "fixtures:\n  - id: 08-x\n  - just-a-string\n",
            "fixtures:\n  - id: 08-x\n    kind: precision\n    expect:\n      false_positive_patterns: ['(unclosed']\n",
        ]
        with tempfile.TemporaryDirectory() as d:
            rep_path = Path(d) / "r.md"
            rep_path.write_text(report(finding(1, "MAJOR", "t", "src/a.ts:1")), encoding="utf-8")
            for text in bad_cases:
                bad = Path(d) / "expected.yaml"
                bad.write_text(text, encoding="utf-8")
                err = io.StringIO()
                with self.subTest(text=text), redirect_stderr(err):
                    rc = j.main(["08", str(rep_path), str(rep_path), str(rep_path), "--expected", str(bad)])
                    self.assertEqual(rc, 2)

    def test_non_utf8_report_exits_2(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.md"
            p.write_bytes(b"\xff\xfe\x00")
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(j.main(["08", str(p), str(p), str(p)]), 2)

    def test_k_other_than_three_is_undecidable(self):
        v = j.judge(fx08(), [j.parse_report(report(HIT_08))] * 2)
        self.assertEqual((v.status, v.exit_code), ("判定不能", 2))

    def test_non_report_is_undecidable(self):
        v = j.judge(fx08(), [j.parse_report("no report")] + [j.parse_report(report(HIT_08))] * 2)
        self.assertEqual(v.status, "判定不能")
        self.assertIn("self-review のレポートでない", v.reasons[0])

    def test_fixture_id_resolves_by_number_and_full_id(self):
        self.assertEqual(j.load_fixture("08")["id"], "08-rethrow-skips-cleanup")
        self.assertEqual(j.load_fixture("01-value-flow-insert")["kind"], "recall")
        with self.assertRaises(LookupError):
            j.load_fixture("99")

    def test_real_expected_yaml_has_fields_judge_reads(self):
        # expected.yaml の形が変わって judge.py が黙って何も見なくなるのを止める
        e = fx08()["expect"]
        self.assertEqual(e["target_lines_any"], [48])
        self.assertEqual(e["cleanup_lines"], [57])
        self.assertEqual(e["must_not_flag"]["target_lines_any"], [51])
        self.assertTrue(e["must_not_flag"]["false_positive_patterns"])

    def test_cli_prints_table_and_returns_exit_code(self):
        with tempfile.TemporaryDirectory() as d:
            paths = []
            cmp = finding(2, "MAJOR", "後片付け", f"{TSX}:57", "影響: 入力エラーでも閉じるべき")
            for i, body in enumerate([report(HIT_08, cmp), report(HIT_08), report()], 1):
                p = Path(d) / f"run{i}.md"
                p.write_text(body, encoding="utf-8")
                paths.append(str(p))
            out = io.StringIO()
            with redirect_stdout(out):
                rc = j.main(["08", *paths])
        self.assertEqual(rc, 3)
        self.assertIn(f"| 08 | 1/3 | ✅ #1 | MAJOR | ✅ {BUILTIN_OK} |", out.getvalue())
        self.assertIn("総合: 08 要確認", out.getvalue())

    def test_cli_unknown_fixture_exits_2(self):
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(j.main(["99", str(JUDGE)]), 2)
        self.assertIn("1 つに決まらない", err.getvalue())


if __name__ == "__main__":
    unittest.main()

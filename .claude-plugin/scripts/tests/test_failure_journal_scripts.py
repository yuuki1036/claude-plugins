#!/usr/bin/env python3
"""`failure-journal` 同梱スクリプトの回帰テスト（CLI 境界越しの subprocess テスト）.

**なぜあるか**（GitHub issue #193）: retro の閾値判定が「還流済みの発生」を除外しない
ため、対策を打った後も 30 日窓を抜けるまで同じ tag が鳴り続け、次の retro が同じ手を
再提案していた。除外を入れると今度は**黙って分子を減らす**危険が出る（「収まった」と
誤読される）ので、分母・除外件数の併記まで含めて契約として固定する。

壊れ方が「閾値の境界が 1 つずれる」「還流日ちょうどの発生が落ちる」なので、
**出力を見ても異常に見えない**。境界は必ずテスト側で独立に組んだ期待値と突き合わせる。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import git_env

ROOT = Path(__file__).resolve().parents[3]
AGGREGATE = ROOT / "failure-journal" / "scripts" / "retro-aggregate.sh"
LOOKUP = ROOT / "failure-journal" / "scripts" / "tag-split-lookup.sh"
PATHS = ROOT / "failure-journal" / "scripts" / "project-paths.sh"
CANDIDATE = ROOT / "dev-workflow" / "scripts" / "append-journal-candidate.sh"
FEEDBACK = ROOT / "failure-journal" / "scripts" / "memory-feedback.sh"
# PATH を絞るテストのために解決しておく（絞ってから探すと bash 自身が引けない）
BASH = shutil.which("bash") or "/bin/bash"

NOW = "2026-08-30T12:00:00Z"
# NOW から 30 日窓の境界（テスト側で独立に算出した値。スクリプトの計算とは別経路）
WINDOW_SINCE = "2026-07-31T12:00:00Z"


def isolated_env(**extra: str) -> dict[str, str]:
    """既定のパスが実 repo の台帳を指さない env（使い捨て dir を cwd にして使う）."""
    env = git_env.scrub(os.environ.copy())
    env.pop("CLAUDE_PROJECT_DIR", None)
    env.update(extra)
    return env


def occ(ts: str, tag: str) -> str:
    return json.dumps({"timestamp": ts, "tag": tag, "phenomenon": "x", "context": {}},
                      ensure_ascii=False)


def rem(ts: str, tag: str, target: str = "convention", ref: str = "abc1234") -> str:
    return json.dumps({"timestamp": ts, "tag": tag, "target": target, "ref": ref},
                      ensure_ascii=False)


def spl(declared_at: str, umbrella: str, subs: list[str] | None = None,
        redirects: list[str] | None = None) -> str:
    row: dict = {"declared_at": declared_at, "umbrella": umbrella,
                 "sub_tags": [{"tag": t, "mechanism": f"{t} の機構"} for t in (subs or ["sub-a"])]}
    if redirects is not None:
        row["redirects"] = [{"when": "他者の出力を検算せず採用", "tag": t} for t in redirects]
    return json.dumps(row, ensure_ascii=False)


class AggregateTestCase(unittest.TestCase):
    """`retro-aggregate.sh` の集計契約."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def run_agg(self, journal: list[str] | None = None, remediations: list[str] | None = None,
                *, splits: list[str] | None = None, args: list[str] | None = None,
                now: str | None = NOW,
                env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        cmd = ["bash", str(AGGREGATE)]
        if splits is not None:
            p = self.dir / "splits.jsonl"
            p.write_text("".join(line + "\n" for line in splits), encoding="utf-8")
            cmd += ["--splits", str(p)]
        if journal is not None:
            p = self.dir / "journal.jsonl"
            p.write_text("".join(line + "\n" for line in journal), encoding="utf-8")
            cmd += ["--journal", str(p)]
        if remediations is not None:
            p = self.dir / "remediations.jsonl"
            p.write_text("".join(line + "\n" for line in remediations), encoding="utf-8")
            cmd += ["--remediations", str(p)]
        if now is not None:
            cmd += ["--now", now]
        cmd += args or []
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60, cwd=self.dir,
                              env=isolated_env() if env is None else env)

    def tags(self, proc: subprocess.CompletedProcess[str]) -> dict[str, dict]:
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return {t["tag"]: t for t in json.loads(proc.stdout)["tags"]}


class WindowTest(AggregateTestCase):
    """窓の境界（還流記録が無いときの後方互換）."""

    def test_window_boundary_is_inclusive(self):
        """窓境界ちょうどの発生は**窓内**に数える（`>=` の境界）."""
        t = self.tags(self.run_agg([occ(WINDOW_SINCE, "alpha")], []))
        self.assertEqual(t["alpha"]["count_window"], 1)

    def test_occurrence_before_window_is_excluded(self):
        t = self.tags(self.run_agg([occ("2026-07-31T11:59:59Z", "alpha"),
                                    occ("2026-08-01T00:00:00Z", "alpha")], []))
        self.assertEqual(t["alpha"]["count_window"], 1)
        self.assertEqual(t["alpha"]["count_all_time"], 2)

    def test_days_option_moves_the_window(self):
        t = self.tags(self.run_agg([occ("2026-08-20T00:00:00Z", "alpha")], [],
                                   args=["--days", "5"]))
        self.assertEqual(t["alpha"]["count_window"], 0)
        self.assertEqual(t["alpha"]["count_all_time"], 1)

    def test_window_since_is_reported(self):
        """分母の境界を出力に載せる（読む側が窓を再現できないと件数を検算できない）."""
        proc = self.run_agg([occ("2026-08-20T00:00:00Z", "alpha")], [])
        self.assertEqual(json.loads(proc.stdout)["window"]["since"], WINDOW_SINCE)


class ThresholdTest(AggregateTestCase):
    """閾値の境界."""

    def test_exactly_at_threshold_is_over(self):
        """3 件ちょうどで閾値超え（`>=` を `>` にすると落ちる）."""
        t = self.tags(self.run_agg(
            [occ(f"2026-08-2{i}T00:00:00Z", "alpha") for i in (1, 2, 3)], []))
        self.assertEqual(t["alpha"]["count_effective"], 3)
        self.assertTrue(t["alpha"]["over_threshold"])

    def test_one_below_threshold_is_not_over(self):
        t = self.tags(self.run_agg(
            [occ(f"2026-08-2{i}T00:00:00Z", "alpha") for i in (1, 2)], []))
        self.assertFalse(t["alpha"]["over_threshold"])

    def test_threshold_option(self):
        t = self.tags(self.run_agg(
            [occ(f"2026-08-2{i}T00:00:00Z", "alpha") for i in (1, 2)], [],
            args=["--threshold", "2"]))
        self.assertTrue(t["alpha"]["over_threshold"])


class RemediationTest(AggregateTestCase):
    """還流済みの発生の除外（本 issue の主眼）."""

    def test_no_remediation_file_keeps_previous_behaviour(self):
        """還流記録が無い環境では分子＝分母（後方互換）."""
        proc = self.run_agg([occ(f"2026-08-2{i}T00:00:00Z", "alpha") for i in (1, 2, 3)],
                            remediations=None)
        t = self.tags(proc)
        self.assertEqual(t["alpha"]["count_effective"], t["alpha"]["count_window"])
        self.assertEqual(t["alpha"]["excluded_by_remediation"], 0)
        self.assertTrue(t["alpha"]["over_threshold"])

    def test_occurrences_before_remediation_leave_the_numerator(self):
        """#193 の実例: 窓内 3 件がすべて還流日より前なら閾値を鳴らさない."""
        t = self.tags(self.run_agg(
            [occ("2026-08-20T00:00:00Z", "alpha"),
             occ("2026-08-25T00:00:00Z", "alpha"),
             occ("2026-08-27T00:00:00Z", "alpha")],
            [rem("2026-08-28T00:00:00Z", "alpha")]))
        self.assertEqual(t["alpha"]["count_window"], 3)
        self.assertEqual(t["alpha"]["count_effective"], 0)
        self.assertEqual(t["alpha"]["excluded_by_remediation"], 3)
        self.assertFalse(t["alpha"]["over_threshold"])

    def test_denominator_and_exclusion_are_always_reported(self):
        """**黙って分子を減らさない**。分母と除外件数が消えたら誤読が形を変えて残る."""
        t = self.tags(self.run_agg(
            [occ("2026-08-20T00:00:00Z", "alpha")],
            [rem("2026-08-28T00:00:00Z", "alpha")]))["alpha"]
        self.assertEqual(t["count_window"] - t["count_effective"], t["excluded_by_remediation"])
        self.assertEqual(t["effective_since"], "2026-08-28T00:00:00Z")
        self.assertEqual(t["window_since"], WINDOW_SINCE)

    def test_occurrence_at_remediation_timestamp_counts(self):
        """還流日**ちょうど**の発生は分子に残す（`>=` の境界。落とすと再発を見逃す）."""
        t = self.tags(self.run_agg(
            [occ("2026-08-28T00:00:00Z", "alpha")],
            [rem("2026-08-28T00:00:00Z", "alpha")]))
        self.assertEqual(t["alpha"]["count_effective"], 1)
        self.assertEqual(t["alpha"]["excluded_by_remediation"], 0)

    def test_occurrence_after_remediation_still_fires(self):
        t = self.tags(self.run_agg(
            [occ("2026-08-20T00:00:00Z", "alpha")]
            + [occ(f"2026-08-2{i}T00:00:00Z", "alpha") for i in (8, 9)]
            + [occ("2026-08-30T00:00:00Z", "alpha")],
            [rem("2026-08-27T00:00:00Z", "alpha")]))
        self.assertEqual(t["alpha"]["count_window"], 4)
        self.assertEqual(t["alpha"]["count_effective"], 3)
        self.assertTrue(t["alpha"]["over_threshold"])
        self.assertFalse(t["alpha"]["quiet_since_remediation"])

    def test_remediation_older_than_window_does_not_shrink_the_window(self):
        """窓より古い還流は有効境界を動かさない（窓境界の方が遅い）."""
        t = self.tags(self.run_agg(
            [occ(f"2026-08-2{i}T00:00:00Z", "alpha") for i in (1, 2, 3)],
            [rem("2026-06-01T00:00:00Z", "alpha")]))["alpha"]
        self.assertEqual(t["effective_since"], WINDOW_SINCE)
        self.assertEqual(t["excluded_by_remediation"], 0)
        self.assertTrue(t["over_threshold"])

    def test_latest_remediation_wins_and_all_are_listed(self):
        t = self.tags(self.run_agg(
            [occ("2026-08-26T00:00:00Z", "alpha")],
            [rem("2026-08-28T00:00:00Z", "alpha", "hook", "df00462"),
             rem("2026-08-10T00:00:00Z", "alpha", "convention", "ac8214d")]))["alpha"]
        self.assertEqual(t["last_remediated_at"], "2026-08-28T00:00:00Z")
        self.assertEqual(t["effective_since"], "2026-08-28T00:00:00Z")
        self.assertEqual([r["ref"] for r in t["remediations"]], ["ac8214d", "df00462"])
        self.assertEqual([r["target"] for r in t["remediations"]], ["convention", "hook"])

    def test_remediation_only_tag_is_listed_as_quiet(self):
        """還流後 1 件も出ていない tag も行として出す（**シグナルはここにしか現れない**）."""
        t = self.tags(self.run_agg([occ("2026-08-20T00:00:00Z", "beta")],
                                   [rem("2026-08-10T00:00:00Z", "alpha")]))
        self.assertIn("alpha", t)
        self.assertEqual(t["alpha"]["count_window"], 0)
        self.assertTrue(t["alpha"]["quiet_since_remediation"])
        self.assertEqual(t["alpha"]["days_since_remediation"], 20)

    def test_quiet_requires_a_remediation(self):
        """還流していない tag は、発生が 0 件でも「還流後 0 件」ではない."""
        t = self.tags(self.run_agg([occ("2026-01-01T00:00:00Z", "alpha")], []))["alpha"]
        self.assertEqual(t["count_effective"], 0)
        self.assertIsNone(t["last_remediated_at"])
        self.assertFalse(t["quiet_since_remediation"])
        self.assertIsNone(t["days_since_remediation"])

    def test_remediation_of_another_tag_does_not_leak(self):
        t = self.tags(self.run_agg(
            [occ(f"2026-08-2{i}T00:00:00Z", "alpha") for i in (1, 2, 3)],
            [rem("2026-08-28T00:00:00Z", "beta")]))
        self.assertTrue(t["alpha"]["over_threshold"])
        self.assertEqual(t["alpha"]["excluded_by_remediation"], 0)


class MalformedInputTest(AggregateTestCase):
    """壊れた入力で集計を落とさない・混ぜない."""

    def test_broken_lines_are_skipped(self):
        t = self.tags(self.run_agg(
            ["これは JSON ではない", occ("2026-08-20T00:00:00Z", "alpha"), "{"], []))
        self.assertEqual(t["alpha"]["count_window"], 1)
        self.assertEqual(list(t), ["alpha"])

    def test_records_without_timestamp_are_dropped(self):
        """tag だけの行を通すと、集計に幽霊 tag が生える."""
        t = self.tags(self.run_agg(
            ['{"tag":"ghost"}', occ("2026-08-20T00:00:00Z", "alpha")], []))
        self.assertNotIn("ghost", t)

    def test_records_without_tag_are_dropped(self):
        t = self.tags(self.run_agg(
            ['{"timestamp":"2026-08-20T00:00:00Z"}', occ("2026-08-20T00:00:00Z", "alpha")], []))
        self.assertEqual(list(t), ["alpha"])

    def test_skipped_lines_are_counted_per_file(self):
        """読み飛ばした行を数えて出す（GitHub issue #266）。空行は数えない."""
        proc = self.run_agg(
            ["これは JSON ではない", "", '{"ts":"2026-08-20T00:00:00Z","tags":["alpha"]}',
             occ("2026-08-20T00:00:00Z", "alpha")],
            ['{"tag":"alpha"}'], splits=['{"umbrella":"alpha"}', "{"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["skipped_invalid"],
                         {"journal": 2, "remediations": 1, "splits": 2})

    def test_nothing_skipped_is_zero(self):
        proc = self.run_agg([occ("2026-08-20T00:00:00Z", "alpha")], [], splits=[])
        self.assertEqual(json.loads(proc.stdout)["skipped_invalid"],
                         {"journal": 0, "remediations": 0, "splits": 0})

    def test_missing_journal_is_not_an_error(self):
        """初回実行（journal 未作成）は「失敗 0 件」であって判定不能ではない."""
        proc = subprocess.run(
            ["bash", str(AGGREGATE), "--journal", str(self.dir / "nope.jsonl"),
             "--remediations", str(self.dir / "nope2.jsonl"), "--now", NOW],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["tags"], [])

    def test_single_option_pair_is_accepted(self):
        """フラグ + 値がちょうど 1 組でも値なしと誤判定しない."""
        proc = subprocess.run(
            ["bash", str(AGGREGATE), "--journal", str(self.dir / "nope.jsonl")],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)


class ArgumentContractTest(AggregateTestCase):
    """exit code の契約: 0 集計成功 / 2 判定不能."""

    def _expect_rc2(self, args: list[str], needle: str) -> None:
        proc = subprocess.run(["bash", str(AGGREGATE), *args],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn(needle, proc.stderr)

    def test_non_numeric_days(self):
        self._expect_rc2(["--days", "thirty", "--now", NOW], "days")

    def test_non_numeric_threshold(self):
        self._expect_rc2(["--threshold", "-1", "--now", NOW], "threshold")

    def test_bad_now_format(self):
        self._expect_rc2(["--now", "2026-08-30"], "now")

    def test_unknown_flag(self):
        self._expect_rc2(["--nope"], "不明な引数")

    def test_flag_without_value(self):
        self._expect_rc2(["--days"], "値がありません")

    def test_missing_jq_is_undecidable_not_empty(self):
        """jq が引けないときに空の集計を返すと「失敗 0 件」に化ける.

        **bash は絶対パスで起動する**。PATH を空にしてから探すと bash 自身が引けず、
        「jq が無いから落ちた」ではない理由で落ちる（stderr の突合で見分けている）。
        """
        empty_bin = self.dir / "empty-bin"
        empty_bin.mkdir()
        journal = self.dir / "journal.jsonl"
        journal.write_text(occ("2026-08-20T00:00:00Z", "alpha") + "\n", encoding="utf-8")
        proc = subprocess.run(
            [BASH, str(AGGREGATE), "--journal", str(journal), "--now", NOW],
            capture_output=True, text=True, timeout=60, env={"PATH": str(empty_bin)})
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn("jq", proc.stderr)


class SplitLookupTest(unittest.TestCase):
    """`tag-split-lookup.sh` の照会契約（GitHub issue #195）.

    **壊れ方が「分割されていない」に化ける**のがこのスクリプトの怖いところで、
    起票側は黙って umbrella へ寄せる。落ちたことが分かる形（exit 2）を契約として固定する。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def run_lookup(self, lines: list[str] | None = None, *, raw: str | None = None,
                   args: list[str] | None = None,
                   env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        cmd = [BASH, str(LOOKUP)]
        if lines is not None or raw is not None:
            p = self.dir / "splits.jsonl"
            p.write_text(raw if raw is not None else "".join(l + "\n" for l in lines),
                         encoding="utf-8")
            cmd += ["--splits", str(p)]
        cmd += args or []
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60, cwd=self.dir,
                              env=isolated_env() if env is None else env)

    def splits(self, proc: subprocess.CompletedProcess[str]) -> list[dict]:
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)["splits"]

    def test_missing_file_answers_empty(self):
        """新規プロジェクトでは宣言が無い。**毎回 Phase 2 を止めない**."""
        proc = self.run_lookup(args=["--splits", str(self.dir / "nope.jsonl")])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout), {"splits": []})

    def test_declaration_is_returned_with_mechanism(self):
        """`mechanism` は起票側が読む唯一の行。projection で落とさない."""
        got = self.splits(self.run_lookup([spl("2026-08-20T00:00:00Z", "umb", ["sub-a"])]))
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["umbrella"], "umb")
        self.assertEqual(got[0]["declared_at"], "2026-08-20T00:00:00Z")
        self.assertEqual([t["tag"] for t in got[0]["sub_tags"]], ["sub-a"])
        self.assertEqual(got[0]["sub_tags"][0]["mechanism"], "sub-a の機構")

    def test_latest_row_wins_but_the_oldest_date_is_the_origin(self):
        """**2 つの畳み込みを 1 つのテストで固定する**（min と last の取り違え）.

        内容は最新行（サブ tag を後から足せる）、`declared_at` は最古
        （足すたびに採用計測の起点が動くと、非追随の観測が毎回リセットされる）。
        """
        got = self.splits(self.run_lookup([
            spl("2026-08-20T00:00:00Z", "umb", ["sub-a"]),
            spl("2026-08-25T00:00:00Z", "umb", ["sub-a", "sub-b"]),
        ]))
        self.assertEqual(got[0]["declared_at"], "2026-08-20T00:00:00Z")
        self.assertEqual([t["tag"] for t in got[0]["sub_tags"]], ["sub-a", "sub-b"])

    def test_same_timestamp_resolves_to_the_last_line(self):
        """同時刻の 2 行は**ファイル末尾**が勝つ（append-only の「最後に書いた方」）."""
        got = self.splits(self.run_lookup([
            spl("2026-08-20T00:00:00Z", "umb", ["old"]),
            spl("2026-08-20T00:00:00Z", "umb", ["new"]),
        ]))
        self.assertEqual([t["tag"] for t in got[0]["sub_tags"]], ["new"])

    def test_broken_line_is_undecidable_not_empty(self):
        """**捨てると「分割なし」に化ける**。行番号つきで止める（fail-loud）."""
        proc = self.run_lookup(raw=spl("2026-08-20T00:00:00Z", "umb") + "\nこわれた行\n")
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn("2 行目", proc.stderr)

    def test_row_missing_required_fields_is_undecidable(self):
        proc = self.run_lookup(raw='{"declared_at":"2026-08-20T00:00:00Z"}\n')
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn("1 行目", proc.stderr)

    def test_row_with_non_string_fields_is_undecidable(self):
        """型が違う行も「読めない」に含める（数値の日時は比較で静かに化ける）."""
        for raw in ('{"umbrella":"umb","declared_at":20260820}\n',
                    '{"umbrella":123,"declared_at":"2026-08-20T00:00:00Z"}\n'):
            with self.subTest(raw=raw):
                proc = self.run_lookup(raw=raw)
                self.assertEqual(proc.returncode, 2, proc.stdout)
                self.assertIn("1 行目", proc.stderr)

    def test_blank_lines_are_skipped(self):
        got = self.splits(self.run_lookup(raw="\n" + spl("2026-08-20T00:00:00Z", "umb") + "\n\n"))
        self.assertEqual(len(got), 1)

    def test_missing_redirects_is_an_empty_array(self):
        """キー欠落で落ちない（`redirects` は任意）."""
        got = self.splits(self.run_lookup([spl("2026-08-20T00:00:00Z", "umb")]))
        self.assertEqual(got[0]["redirects"], [])
        got = self.splits(self.run_lookup([
            spl("2026-08-20T00:00:00Z", "umb", redirects=["misread-or-trusted-bad-output"])]))
        self.assertEqual([r["tag"] for r in got[0]["redirects"]], ["misread-or-trusted-bad-output"])

    def test_umbrellas_are_sorted(self):
        got = self.splits(self.run_lookup([
            spl("2026-08-20T00:00:00Z", "zulu"),
            spl("2026-08-21T00:00:00Z", "alpha"),
        ]))
        self.assertEqual([g["umbrella"] for g in got], ["alpha", "zulu"])

    def test_the_journal_next_door_is_not_read(self):
        """**起票側の Read 制約と衝突しない根拠**: 件数を 1 つも出力しない.

        journal を読む実装に退行したら、この tag 名か件数が出力に現れて落ちる。
        """
        (self.dir / "journal.jsonl").write_text(
            "".join(occ("2026-08-2%dT00:00:00Z" % (i % 10), "leaked-tag") + "\n"
                    for i in range(50)), encoding="utf-8")
        proc = self.run_lookup([spl("2026-08-20T00:00:00Z", "umb")])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("leaked-tag", proc.stdout)
        self.assertEqual(len(self.splits(proc)), 1)

    def test_unknown_flag_is_undecidable(self):
        proc = self.run_lookup(args=["--nope"])
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn("不明な引数", proc.stderr)

    def test_flag_without_value_is_undecidable(self):
        proc = self.run_lookup(args=["--splits"])
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn("値がありません", proc.stderr)

    def test_help_is_not_an_error(self):
        proc = self.run_lookup(args=["--help"])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--splits", proc.stdout)

    def test_missing_jq_is_undecidable_not_empty(self):
        """jq が引けないときに `{\"splits\":[]}` を返すと「分割なし」に化ける.

        **bash は絶対パスで起動する**（PATH を空にしてから探すと bash 自身が引けない）。
        """
        empty_bin = self.dir / "empty-bin"
        empty_bin.mkdir()
        p = self.dir / "splits.jsonl"
        p.write_text(spl("2026-08-20T00:00:00Z", "umb") + "\n", encoding="utf-8")
        proc = subprocess.run([BASH, str(LOOKUP), "--splits", str(p)],
                              capture_output=True, text=True, timeout=60,
                              env={"PATH": str(empty_bin)})
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn("jq", proc.stderr)


class SplitFieldTest(AggregateTestCase):
    """集計側の分割フィールド（GitHub issue #195）.

    **分割は語彙の宣言であって還流ではない。** 分子を動かしたら、対策を打っていない
    tag のアラームが消えて「還流後に再発なし」として報告される（#193 が避けた失敗）。
    """

    DECL = "2026-08-20T00:00:00Z"

    def test_without_splits_the_fields_are_null_and_false(self):
        t = self.tags(self.run_agg([occ("2026-08-25T00:00:00Z", "umb")], []))["umb"]
        self.assertIsNone(t["split_declared_at"])
        self.assertIsNone(t["sub_tags"])
        self.assertIsNone(t["count_after_split"])
        self.assertFalse(t["split_not_adopted"])

    def test_splits_do_not_move_the_numerator(self):
        """**本設計の要**: remediations 相乗りへの退行を止める.

        分割宣言があってもなくても、閾値判定に効くフィールドは 1 つも変わらない。
        """
        journal = [occ("2026-08-05T00:00:00Z", "umb"), occ("2026-08-25T00:00:00Z", "umb")]
        keys = ("count_window", "count_effective", "excluded_by_remediation",
                "effective_since", "over_threshold", "quiet_since_remediation",
                "last_remediated_at")
        without = self.tags(self.run_agg(journal, []))["umb"]
        with_splits = self.tags(self.run_agg(journal, [], splits=[spl(self.DECL, "umb")]))["umb"]
        self.assertEqual({k: without[k] for k in keys}, {k: with_splits[k] for k in keys})

    def test_occurrence_at_the_declaration_timestamp_counts(self):
        """宣言と同時刻の起票は「宣言後」に数える（境界を 1 つ狭める変異を殺す）."""
        t = self.tags(self.run_agg([occ(self.DECL, "umb")], [],
                                   splits=[spl(self.DECL, "umb")]))["umb"]
        self.assertEqual(t["count_after_split"], 1)
        self.assertTrue(t["split_not_adopted"])

    def test_occurrence_one_second_before_the_declaration_does_not_count(self):
        t = self.tags(self.run_agg([occ("2026-08-19T23:59:59Z", "umb")], [],
                                   splits=[spl(self.DECL, "umb")]))["umb"]
        self.assertEqual(t["count_after_split"], 0)
        self.assertFalse(t["split_not_adopted"], "宣言前の umbrella 起票は append-only どおり正しい")

    def test_declared_but_not_used_is_flagged(self):
        t = self.tags(self.run_agg([occ("2026-08-25T00:00:00Z", "umb")], [],
                                   splits=[spl(self.DECL, "umb", ["sub-a", "sub-b"])]))["umb"]
        self.assertEqual(t["split_declared_at"], self.DECL)
        self.assertEqual(t["sub_tags"], ["sub-a", "sub-b"])
        self.assertTrue(t["split_not_adopted"])

    def test_occurrence_after_the_declaration_but_outside_the_window_is_not_counted(self):
        """窓スコープで判定する。全期間にすると一度鳴った tag が永久に鳴る."""
        t = self.tags(self.run_agg([occ("2026-07-01T00:00:00Z", "umb")], [],
                                   splits=[spl("2026-06-01T00:00:00Z", "umb")]))["umb"]
        self.assertEqual(t["count_window"], 0)
        self.assertEqual(t["count_after_split"], 0)
        self.assertFalse(t["split_not_adopted"])

    def test_declaration_origin_is_the_oldest_row(self):
        """サブ tag を後から足しても採用計測の起点は動かない."""
        t = self.tags(self.run_agg([occ("2026-08-22T00:00:00Z", "umb")], [], splits=[
            spl(self.DECL, "umb", ["sub-a"]),
            spl("2026-08-24T00:00:00Z", "umb", ["sub-a", "sub-b"]),
        ]))["umb"]
        self.assertEqual(t["split_declared_at"], self.DECL)
        self.assertEqual(t["sub_tags"], ["sub-a", "sub-b"])
        self.assertEqual(t["count_after_split"], 1, "起点が最新行だと 0 になる")

    def test_the_sub_tag_row_is_not_marked_as_declared(self):
        t = self.tags(self.run_agg([occ("2026-08-25T00:00:00Z", "sub-a")], [],
                                   splits=[spl(self.DECL, "umb", ["sub-a"])]))["sub-a"]
        self.assertIsNone(t["split_declared_at"])
        self.assertFalse(t["split_not_adopted"])

    def test_broken_split_line_does_not_break_the_aggregation(self):
        """集計は fail-soft（照会側の fail-loud と非対称。理由は doc に明記）."""
        proc = self.run_agg([occ("2026-08-25T00:00:00Z", "umb")], [],
                            splits=["こわれた行", spl(self.DECL, "umb")])
        t = self.tags(proc)["umb"]
        self.assertTrue(t["split_not_adopted"])

    def test_a_row_with_a_non_string_declared_at_is_ignored(self):
        """**JSON としては読めるがスキーマが壊れている行**を弾く.

        読めない行は `_stream` の手前で落ちるので、スキーマ判定（`ok_split`）まで届く
        のはこの形だけ。受理すると `declared_at` が数値のまま比較に入り、jq は数値を
        文字列より小さく扱うので**窓内の全件が「宣言後」に化ける**。
        """
        broken = json.dumps({"umbrella": "umb", "declared_at": 20260820}, ensure_ascii=False)
        t = self.tags(self.run_agg([occ("2026-08-25T00:00:00Z", "umb")], [],
                                   splits=[broken]))["umb"]
        self.assertIsNone(t["split_declared_at"])
        self.assertIsNone(t["count_after_split"])
        self.assertFalse(t["split_not_adopted"])

    def test_an_umbrella_with_no_occurrences_is_not_synthesised(self):
        """splits にしか出てこない tag の行を作らない（発生も還流も無い行が並ぶ）."""
        t = self.tags(self.run_agg([occ("2026-08-25T00:00:00Z", "other")], [],
                                   splits=[spl(self.DECL, "umb")]))
        self.assertNotIn("umb", t)


class JournalLocationTest(unittest.TestCase):
    """既定で読む台帳の置き場（GitHub issue #727）.

    壊れ方が「古い複製を集計して再発なしと読める」なので、メインと worktree に違う中身を置いて
    どちらを読んだかを件数で見分ける。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        # macOS の一時 dir は symlink の下にあり、git は実体のパスを返す
        self.dir = Path(self._tmp.name).resolve()
        self.repo = self.dir / "repo"
        self.repo.mkdir()

    def git(self, *args: str, cwd: Path | None = None) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "-c", "commit.gpgsign=false", *args],
                       cwd=cwd or self.repo, check=True, capture_output=True, timeout=60,
                       env=isolated_env())

    def init_repo(self) -> None:
        self.git("init", "-q")
        self.git("commit", "-q", "--allow-empty", "-m", "init")

    def add_worktree(self) -> Path:
        wt = self.dir / "wt"
        self.git("worktree", "add", "-q", "--detach", str(wt))
        return wt

    def put_ledger(self, root: Path, count: int, umbrella: str) -> Path:
        d = root / ".claude" / "failure-journal"
        d.mkdir(parents=True)
        (d / "journal.jsonl").write_text(
            (occ("2026-08-20T00:00:00Z", "alpha") + "\n") * count, encoding="utf-8")
        (d / "splits.jsonl").write_text(spl("2026-08-01T00:00:00Z", umbrella) + "\n",
                                        encoding="utf-8")
        return d

    def put_empty_ledger(self, root: Path) -> Path:
        d = root / ".claude" / "failure-journal"
        d.mkdir(parents=True)
        for name in ("journal", "candidates", "remediations", "splits"):
            (d / f"{name}.jsonl").touch()
        return d

    def read_from(self, cwd: Path, **env: str) -> tuple[dict, str, str]:
        def run(script: Path, *args: str) -> str:
            p = subprocess.run([BASH, str(script), *args], cwd=cwd, capture_output=True, text=True,
                               timeout=60, env=isolated_env(**env))
            self.assertEqual(p.returncode, 0, p.stderr)
            return p.stdout
        return (json.loads(run(AGGREGATE, "--now", NOW)),
                self.looked_up(cwd, **env),
                run(PATHS, "journal-dir").rstrip("\n"))

    def looked_up(self, cwd: Path, **env: str) -> str:
        """照会が答えた umbrella。読まなかった側にしか無い宣言で止まったときは、答えずに示した splits のパス."""
        p = subprocess.run([BASH, str(LOOKUP)], cwd=cwd, capture_output=True, text=True,
                           timeout=60, env=isolated_env(**env))
        if p.returncode == 2:
            self.assertEqual(p.stdout, "")
            return re.search(r"宣言があります。(\S+) だけで", p.stderr).group(1)
        self.assertEqual(p.returncode, 0, p.stderr)
        return ",".join(x["umbrella"] for x in json.loads(p.stdout)["splits"])

    def assert_reads(self, cwd: Path, ledger: Path, count: int, umbrella: str, **env: str) -> None:
        agg, looked_up, journal_dir = self.read_from(cwd, **env)
        self.assertEqual([t["count_window"] for t in agg["tags"]], [count])
        self.assertEqual(agg["sources"], {
            "journal": str(ledger / "journal.jsonl"),
            "remediations": str(ledger / "remediations.jsonl"),
            "splits": str(ledger / "splits.jsonl")})
        self.assertEqual(looked_up, umbrella)
        self.assertEqual(journal_dir, str(ledger))

    def test_worktree_reads_the_main_checkout(self):
        self.init_repo()
        main = self.put_ledger(self.repo, 3, "main-umbrella")
        wt = self.add_worktree()
        self.put_ledger(wt, 1, "stale-umbrella")
        stopped_at = str(main / "splits.jsonl")
        self.assert_reads(wt, main, 3, stopped_at)
        self.assert_reads(self.dir, main, 3, stopped_at, CLAUDE_PROJECT_DIR=str(wt))

    def test_worktree_without_a_main_ledger_reads_its_own(self):
        self.init_repo()
        wt = self.add_worktree()
        self.assert_reads(wt, self.put_ledger(wt, 2, "own"), 2, "own")

    def test_reviewing_memory_does_not_switch_the_ledger(self):
        """mark がメイン側に作る dir には memory-reviews.jsonl しか無い."""
        self.init_repo()
        wt = self.add_worktree()
        own = self.put_ledger(wt, 2, "own")
        p = subprocess.run(
            [BASH, str(FEEDBACK), "mark", "--file", "a.md", "--digest", "0" * 64,
             "--verdict", "rejected"],
            cwd=wt, capture_output=True, text=True, timeout=60, env=isolated_env())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(
            (self.repo / ".claude" / "failure-journal" / "memory-reviews.jsonl").is_file())
        self.assert_reads(wt, own, 2, "own")

    def test_worktree_subdirectory_finds_the_worktree_root(self):
        self.init_repo()
        wt = self.add_worktree()
        own = self.put_ledger(wt, 2, "own")
        (wt / "pkg").mkdir()
        self.assert_reads(wt / "pkg", own, 2, "own")

    def test_empty_ledger_does_not_hide_a_filled_one(self):
        """SessionStart hook は、セッションを始めた dir に空の台帳を作る."""
        self.init_repo()
        self.put_empty_ledger(self.repo)
        wt = self.add_worktree()
        own = self.put_ledger(wt, 2, "own")
        self.assert_reads(wt, own, 2, "own")

    def test_empty_subdirectory_ledger_does_not_hide_the_root(self):
        self.init_repo()
        root = self.put_ledger(self.repo, 3, "root")
        self.put_empty_ledger(self.repo / "pkg")
        self.assert_reads(self.repo / "pkg", root, 3, "root")

    def test_candidates_alone_do_not_hide_the_records(self):
        self.init_repo()
        main = self.put_empty_ledger(self.repo)
        (main / "candidates.jsonl").write_text('{"verdict":null}\n', encoding="utf-8")
        wt = self.add_worktree()
        own = self.put_empty_ledger(wt)
        self.assertEqual(self.read_from(wt)[2], str(main))
        (own / "journal.jsonl").write_text(occ("2026-08-20T00:00:00Z", "alpha") + "\n",
                                           encoding="utf-8")
        self.assertEqual(self.read_from(wt)[2], str(own))

    def test_unread_ledgers_are_reported(self):
        self.init_repo()
        root = self.put_ledger(self.repo, 3, "root")
        sub = self.put_empty_ledger(self.repo / "pkg")
        self.assertEqual(self.journal_dir_stderr(self.repo / "pkg"), "")
        (sub / "candidates.jsonl").write_text('{"verdict":null}\n' * 2, encoding="utf-8")
        self.assertEqual(self.read_from(self.repo / "pkg")[2], str(root))
        self.assertEqual(self.journal_dir_stderr(self.repo / "pkg"),
                         f"警告: 読まなかった台帳に行があります: {sub}（candidates=2）\n")
        (sub / "journal.jsonl").write_text(occ("2026-08-19T00:00:00Z", "alpha") + "\n",
                                           encoding="utf-8")
        self.assertEqual(self.read_from(self.repo / "pkg")[2], str(sub))
        self.assertEqual(self.journal_dir_stderr(self.repo / "pkg"),
                         f"警告: 読まなかった台帳に行があります: {root}（journal=3 splits=1）\n")
        # 根で始めたセッションは、サブディレクトリの台帳を候補にしない
        self.assertEqual(self.journal_dir_stderr(self.repo), "")

    def test_rows_also_in_the_chosen_ledger_are_not_reported(self):
        self.init_repo()
        root = self.put_ledger(self.repo, 3, "root")
        pkg = self.put_empty_ledger(self.repo / "pkg")
        (root / "candidates.jsonl").write_text(
            '{"ts":"t1","summary":"日本語 \\\\ a","verdict":"rejected"}\n', encoding="utf-8")
        copied = '{"ts":"t1","summary":"日本語 \\\\ a","verdict":null}\n'
        (pkg / "candidates.jsonl").write_text(copied, encoding="utf-8")
        self.assertEqual(self.journal_dir_stderr(self.repo / "pkg"), "")
        (pkg / "candidates.jsonl").write_text(
            copied + '{"ts":"t2","summary":"b","verdict":null}\n', encoding="utf-8")
        self.assertEqual(self.journal_dir_stderr(self.repo / "pkg"),
                         f"警告: 読まなかった台帳に行があります: {pkg}（candidates=1）\n")

    def test_reviewed_or_reformatted_candidates_are_not_reported(self):
        self.init_repo()
        root = self.put_ledger(self.repo, 3, "root")
        pkg = self.put_empty_ledger(self.repo / "pkg")
        (root / "candidates.jsonl").write_text(
            json.dumps({"ts": "t1", "summary": "日本語", "verdict": "rejected"}) + "\n", encoding="utf-8")
        (pkg / "candidates.jsonl").write_text(
            '{"ts":"t1","summary":"日本語","verdict":null}\n'
            '{"ts":"t2","summary":"b","verdict":"accepted"}\n', encoding="utf-8")
        self.assertEqual(self.journal_dir_stderr(self.repo / "pkg"), "")

    @unittest.skipIf(os.geteuid() == 0, "root は権限の無いファイルも読める")
    def test_unreadable_ledger_does_not_hide_the_chosen_one(self):
        self.init_repo()
        root = self.put_ledger(self.repo, 3, "root")
        pkg = self.put_empty_ledger(self.repo / "pkg")
        locked = pkg / "candidates.jsonl"
        locked.write_text('{"verdict":null}\n', encoding="utf-8")
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o600)
        self.assertEqual(self.read_from(self.repo / "pkg")[2], str(root))
        self.assertIn("candidates=読めない", self.journal_dir_stderr(self.repo / "pkg"))

    def test_unread_split_declaration_is_not_answered_as_no_split(self):
        self.init_repo()
        root = self.put_ledger(self.repo, 3, "root")
        pkg = self.put_empty_ledger(self.repo / "pkg")
        copy = pkg / "splits.jsonl"
        copy.write_bytes((root / "splits.jsonl").read_bytes())
        self.assertEqual(self.lookup_raw(self.repo / "pkg").returncode, 0)
        copy.write_bytes(b"")
        (pkg / "journal.jsonl").write_text(
            occ("2026-08-19T00:00:00Z", "alpha") + "\n", encoding="utf-8")
        out = self.lookup_raw(self.repo / "pkg")
        self.assertEqual((out.returncode, out.stdout), (2, ""))
        self.assertIn("読まなかった台帳にしか無い分割宣言", out.stderr)

    def test_main_is_preferred_when_every_ledger_is_empty(self):
        self.init_repo()
        main = self.put_empty_ledger(self.repo)
        wt = self.add_worktree()
        self.put_empty_ledger(wt)
        self.assertEqual(self.read_from(wt)[2], str(main))

    def test_an_empty_ledger_is_chosen_over_a_place_without_one(self):
        """記録がまだ無くても、台帳の無いメイン側でなく、台帳のある側を読む."""
        self.init_repo()
        wt = self.add_worktree()
        own = self.put_empty_ledger(wt)
        self.assertEqual(self.read_from(wt)[2], str(own))
        main = self.put_empty_ledger(self.repo)
        self.assertEqual(self.read_from(wt)[2], str(main))

    def test_bare_repo_worktree_ignores_the_parent_directory(self):
        """common dir の親は、bare では無関係な置き場."""
        self.init_repo()
        self.git("clone", "-q", "--bare", str(self.repo), str(self.dir / "bare.git"))
        wt = self.dir / "wt"
        self.git("worktree", "add", "-q", "--detach", str(wt), cwd=self.dir / "bare.git")
        self.put_ledger(self.dir, 3, "unrelated")
        self.assert_reads(wt, self.put_ledger(wt, 2, "own"), 2, "own")

    def test_submodule_worktree_reads_the_submodule_checkout(self):
        self.init_repo()
        sup = self.dir / "sup"
        self.git("init", "-q", str(sup))
        self.git("-c", "protocol.file.allow=always", "submodule", "--quiet", "add",
                 str(self.repo), "sub", cwd=sup)
        wt = self.dir / "wt"
        self.git("worktree", "add", "-q", "--detach", str(wt), cwd=sup / "sub")
        main = self.put_ledger(sup / "sub", 3, "main-umbrella")
        self.put_ledger(wt, 1, "stale-umbrella")
        self.assert_reads(wt, main, 3, str(main / "splits.jsonl"))

    def test_unknown_main_checkout_is_reported(self):
        """--separate-git-dir の repo は、git に作業ツリーの場所が残らない."""
        src, wt = self.dir / "src", self.dir / "wt"
        self.git("init", "-q", f"--separate-git-dir={self.dir / 'sgd'}", str(src))
        self.git("commit", "-q", "--allow-empty", "-m", "init", cwd=src)
        self.git("worktree", "add", "-q", "--detach", str(wt), cwd=src)
        self.assert_reads(wt, self.put_ledger(wt, 2, "own"), 2, "own")
        self.assertIn("特定できない", self.journal_dir_stderr(wt))
        self.assertEqual(self.journal_dir_stderr(src), "")

    def test_a_known_main_checkout_is_not_reported_as_unknown(self):
        self.init_repo()
        wt = self.add_worktree()
        self.put_ledger(self.repo, 1, "main")
        for cwd in (self.repo, wt):
            with self.subTest(cwd=cwd.name):
                self.assertEqual(self.journal_dir_stderr(cwd), "")

    def test_candidates_in_the_worktree_win_over_an_empty_main_ledger(self):
        self.init_repo()
        wt = self.add_worktree()
        self.put_empty_ledger(self.repo)
        own = self.put_empty_ledger(wt)
        (own / "candidates.jsonl").write_text('{"verdict":null}\n', encoding="utf-8")
        p = subprocess.run([BASH, str(PATHS), "journal-dir"], cwd=wt, capture_output=True, text=True,
                           timeout=60, check=True, env=isolated_env())
        self.assertEqual(p.stdout.strip(), str(own))

    def lookup_raw(self, cwd: Path) -> subprocess.CompletedProcess:
        return subprocess.run([BASH, str(LOOKUP)], cwd=cwd, capture_output=True, text=True,
                              timeout=60, env=isolated_env())

    def journal_dir_stderr(self, cwd: Path) -> str:
        return subprocess.run([BASH, str(PATHS), "journal-dir"], cwd=cwd, capture_output=True,
                              text=True, timeout=60, check=True, env=isolated_env()).stderr

    def test_memory_paths_of_unusual_repos(self):
        """memory_dir の期待値は Claude Code 2.1.354 を各構成で起動して観測した dir 名."""
        self.init_repo()
        (self.repo / "pkg").mkdir()
        self.git("worktree", "add", "-q", "--detach", str(self.dir / "repowt"))
        sup = self.dir / "sup"
        self.git("init", "-q", str(sup))
        self.git("-c", "protocol.file.allow=always", "submodule", "--quiet", "add",
                 str(self.repo), "sub", cwd=sup)
        self.git("worktree", "add", "-q", "--detach", str(self.dir / "subwt"), cwd=sup / "sub")
        for bare, wt in (("b.git", "bwt"), ("proj/.git", "proj/main")):
            self.git("clone", "-q", "--bare", str(self.repo), str(self.dir / bare))
            self.git("worktree", "add", "-q", "--detach", str(self.dir / wt), cwd=self.dir / bare)
        base = re.sub("[^A-Za-z0-9]", "-", str(self.dir))
        # cwd: (memory の slug の末尾, レビューの台帳を置く根)
        cases = {
            "repo/pkg": ("-repo", "repo"),
            "repowt": ("-repo", "repo"),
            "sup/sub": ("-sup-sub", "sup/sub"),
            "subwt": ("-sup--git-modules-sub", "sup/sub"),
            "bwt": ("-b-git", "b.git"),
            "proj/main": ("-proj", "proj"),
        }
        for cwd, (slug, root) in cases.items():
            with self.subTest(cwd=cwd):
                def run(*args: str) -> str:
                    return subprocess.run([BASH, str(FEEDBACK), *args], cwd=self.dir / cwd,
                                          capture_output=True, text=True, timeout=60, check=True,
                                          env=isolated_env(HOME="/h")).stdout
                self.assertEqual(json.loads(run("list"))["memory_dir"],
                                 f"/h/.claude/projects/{base}{slug}/memory")
                reviews = self.dir / root / ".claude" / "failure-journal" / "memory-reviews.jsonl"
                reviews.unlink(missing_ok=True)
                run("mark", "--file", "a.md", "--digest", "0" * 64, "--verdict", "rejected")
                self.assertTrue(reviews.is_file())

    def test_normal_checkout_reads_its_own(self):
        self.init_repo()
        self.assert_reads(self.repo, self.put_ledger(self.repo, 2, "own"), 2, "own")

    def test_subdirectory_ledger_wins_over_the_root(self):
        """サブディレクトリで始めたセッションの台帳はそこにある（SessionStart hook が作る）."""
        self.init_repo()
        root = self.put_ledger(self.repo, 3, "root")
        sub = self.put_ledger(self.repo / "pkg", 1, "sub")
        (self.repo / "other").mkdir()
        self.assert_reads(self.repo / "pkg", sub, 1, str(sub / "splits.jsonl"))
        self.assert_reads(self.repo / "other", root, 3, "root")
        wt = self.add_worktree()
        (wt / "pkg").mkdir()
        self.assert_reads(wt / "pkg", sub, 1, str(sub / "splits.jsonl"))

    # --- 書く側（GitHub issue #751）---

    def write_dir(self, cwd: Path, **env: str) -> str:
        p = subprocess.run([BASH, str(PATHS), "write-dir"], cwd=cwd, capture_output=True, text=True,
                           timeout=60, env={**isolated_env(), **env})
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return p.stdout.rstrip("\n")

    def assert_writes(self, cwd: Path, root: Path) -> None:
        ledger = root / ".claude" / "failure-journal"
        self.assertEqual(self.write_dir(cwd), str(ledger))
        self.assertEqual(sorted(f.stem for f in ledger.glob("*.jsonl")),
                         ["candidates", "journal", "remediations", "splits"])

    def test_worktree_writes_to_the_main_checkout(self):
        """worktree の側に記録があっても、メイン側に書く."""
        self.init_repo()
        wt = self.add_worktree()
        self.put_ledger(wt, 2, "own")
        self.assert_writes(wt, self.repo)

    def test_inherited_git_dir_does_not_move_the_ledger(self):
        """git hook の中から起動されると、worktree の git dir を指す GIT_DIR が残っている."""
        self.init_repo()
        wt = self.add_worktree()
        git_dir = self.repo / ".git" / "worktrees" / "wt"
        self.assertTrue(git_dir.is_dir())
        self.assertEqual(self.write_dir(wt, GIT_DIR=str(git_dir)),
                         str(self.repo / ".claude" / "failure-journal"))

    def test_worktree_subdirectory_writes_to_an_existing_ledger_only(self):
        self.init_repo()
        wt = self.add_worktree()
        for d in (self.repo / "pkg", wt / "pkg"):
            d.mkdir()
        sub = self.put_empty_ledger(self.repo / "pkg")
        (sub / "candidates.jsonl").write_text('{"verdict":null}\n', encoding="utf-8")
        self.assert_writes(wt / "pkg", self.repo / "pkg")
        root = self.repo / ".claude" / "failure-journal" / "journal.jsonl"
        root.parent.mkdir(parents=True)
        root.write_text(occ("2026-08-19T00:00:00Z", "alpha") + "\n", encoding="utf-8")
        self.assert_writes(wt / "pkg", self.repo)
        (sub / "journal.jsonl").write_text(occ("2026-08-19T00:00:00Z", "alpha") + "\n", encoding="utf-8")
        self.assert_writes(wt / "pkg", self.repo / "pkg")

    def test_unusual_worktrees_write_to_a_known_checkout(self):
        """bare と --separate-git-dir ではメインを引けないので、worktree の側に書く."""
        self.init_repo()
        self.git("clone", "-q", "--bare", str(self.repo), str(self.dir / "bare.git"))
        self.git("worktree", "add", "-q", "--detach", str(self.dir / "bwt"),
                 cwd=self.dir / "bare.git")
        self.assert_writes(self.dir / "bwt", self.dir / "bwt")

        sep = self.dir / "sep"
        self.git("clone", "-q", "--separate-git-dir", str(self.dir / "sep.gitdir"),
                 str(self.repo), str(sep))
        self.git("worktree", "add", "-q", "--detach", str(self.dir / "swt"), cwd=sep)
        self.assert_writes(self.dir / "swt", self.dir / "swt")

    def test_submodule_worktree_writes_to_the_submodule_checkout(self):
        self.init_repo()
        parent = self.dir / "parent"
        parent.mkdir()
        self.git("init", "-q", cwd=parent)
        self.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", str(self.repo),
                 "sub", cwd=parent)
        self.git("worktree", "add", "-q", "--detach", str(self.dir / "subwt"), cwd=parent / "sub")
        self.assert_writes(self.dir / "subwt", parent / "sub")

    @unittest.skipIf(os.geteuid() == 0, "root は権限を無視して書ける")
    def test_unwritable_main_ledger_falls_back_to_the_worktree(self):
        self.init_repo()
        wt = self.add_worktree()
        ledger = self.put_empty_ledger(self.repo)
        candidates = ledger / "candidates.jsonl"
        candidates.chmod(0o444)
        self.assert_writes(wt, wt)
        candidates.chmod(0o644)
        # 還流と分割の台帳は、作れなくてもメイン側のまま
        (ledger / "splits.jsonl").unlink()
        ledger.chmod(0o555)
        self.addCleanup(ledger.chmod, 0o755)
        self.assertEqual(self.write_dir(wt), str(ledger))
        ledger.chmod(0o755)
        candidates.unlink()
        ledger.chmod(0o555)
        self.assert_writes(wt, wt)

    def test_parallel_worktrees_do_not_lose_or_mix_rows(self):
        """台帳を用意する処理と追記が重なっても、行が消えず、混ざらない."""
        self.init_repo()
        trees = []
        for i in range(4):
            trees.append(self.dir / f"wt{i}")
            self.git("worktree", "add", "-q", "--detach", str(trees[-1]))
        script = (f'for n in 1 2 3 4 5 6 7 8; do d="$({shlex.quote(BASH)} {shlex.quote(str(PATHS))} write-dir)" '
                  '&& jq -nc --arg s "$1-$n-$2" "{summary:\\$s}" >> "$d/candidates.jsonl"; done')
        procs = [subprocess.Popen([BASH, "-c", script, "_", str(i), "あ" * 600], cwd=t,
                                  env=isolated_env()) for i, t in enumerate(trees)]
        self.assertEqual([p.wait(timeout=60) for p in procs], [0] * 4)
        rows = [json.loads(line)["summary"].rsplit("-", 1)[0] for line in
                (self.repo / ".claude" / "failure-journal" / "candidates.jsonl")
                .read_text(encoding="utf-8").splitlines()]
        self.assertEqual(sorted(rows), sorted(f"{i}-{n}" for i in range(4) for n in range(1, 9)))

    def test_lookup_mentions_splits_only_and_its_fix_works(self):
        self.init_repo()
        main = self.put_ledger(self.repo, 3, "main-umbrella")
        wt = self.add_worktree()
        own = self.put_ledger(wt, 1, "own-umbrella")
        (own / "candidates.jsonl").write_text('{"ts":"x","summary":"y","verdict":null}\n')
        p = subprocess.run([BASH, str(LOOKUP)], cwd=wt, capture_output=True, text=True,
                           timeout=60, env=isolated_env())
        self.assertEqual(p.returncode, 2)
        self.assertIn(f"{own}（splits=1）", p.stderr)
        self.assertIn("直し方", p.stderr)
        with (main / "splits.jsonl").open("a", encoding="utf-8") as f:
            f.write((own / "splits.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(self.looked_up(wt), "main-umbrella,own-umbrella")

    @unittest.skipIf(os.geteuid() == 0, "root は権限を無視して読める")
    def test_unreadable_chosen_splits_is_named(self):
        self.init_repo()
        splits = self.put_ledger(self.repo, 1, "u") / "splits.jsonl"
        splits.chmod(0)
        self.addCleanup(splits.chmod, 0o644)
        p = subprocess.run([BASH, str(LOOKUP)], cwd=self.repo, capture_output=True, text=True,
                           timeout=60, env=isolated_env())
        self.assertEqual((p.returncode, p.stdout), (2, ""))
        self.assertIn(f"{splits} を読めません", p.stderr)
        self.assertNotIn("直し方", p.stderr)

    def diagnose(self, cwd: Path, **env: str) -> int:
        return subprocess.run([BASH, str(CANDIDATE), "HEAD", "x"], cwd=cwd, capture_output=True, text=True,
                              timeout=60, env={**isolated_env(), **env}).returncode

    def commit_by_claude(self, cwd: Path) -> None:
        self.git("commit", "-q", "--allow-empty", "-m", "x\n\nCo-Authored-By: Claude <c@example.com>",
                 cwd=cwd)

    def test_diagnose_procedure_reaches_the_submodule_checkout(self):
        self.init_repo()
        self.commit_by_claude(self.repo)
        parent = self.dir / "parent"
        parent.mkdir()
        self.git("init", "-q", cwd=parent)
        self.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", str(self.repo),
                 "sub", cwd=parent)
        self.git("worktree", "add", "-q", "--detach", str(self.dir / "subwt"), cwd=parent / "sub")
        self.put_empty_ledger(parent / "sub")
        self.assertEqual(self.diagnose(self.dir / "subwt"), 0)
        self.assertTrue((parent / "sub/.claude/failure-journal/candidates.jsonl").read_text())

    @unittest.skipIf(os.geteuid() == 0, "root は権限を無視して書ける")
    def test_diagnose_procedure_falls_back_when_the_main_ledger_is_read_only(self):
        self.init_repo()
        self.commit_by_claude(self.repo)
        wt = self.add_worktree()
        main = self.put_empty_ledger(self.repo) / "candidates.jsonl"
        main.chmod(0o444)
        self.assertEqual(self.diagnose(wt), 0)
        self.assertEqual(main.read_text(), "")
        self.assertTrue((wt / ".claude/failure-journal/candidates.jsonl").read_text())

    def test_diagnose_procedure_chooses_the_directory_write_dir_chooses(self):
        self.init_repo()
        self.commit_by_claude(self.repo)
        wt = self.add_worktree()
        for d in (self.repo / "pkg", self.repo / "other", wt / "pkg"):
            d.mkdir()
        self.put_empty_ledger(self.repo)
        for name in ("pkg", "other"):
            self.put_empty_ledger(self.repo / name)
        (self.repo / "pkg/.claude/failure-journal/candidates.jsonl").write_text('{"verdict":null}\n', encoding="utf-8")
        for start in (self.repo / "other", self.repo / "pkg", wt / "pkg", wt):
            with self.subTest(start=start.relative_to(self.dir)):
                path = Path(self.write_dir(start)) / "candidates.jsonl"
                before = path.read_text(encoding="utf-8").count("\n")
                self.assertEqual(self.diagnose(start), 0)
                self.assertEqual(path.read_text(encoding="utf-8").count("\n"), before + 1)

    def test_diagnose_procedure_prefers_the_root_that_has_records(self):
        """worktree からは、サブディレクトリに候補だけ、根に記録があれば、retro が読む根の台帳に書く."""
        self.init_repo()
        self.commit_by_claude(self.repo)
        wt = self.add_worktree()
        for d in (self.repo / "pkg", wt / "pkg"):
            d.mkdir()
        root = self.put_empty_ledger(self.repo)
        (root / "journal.jsonl").write_text(occ("2026-08-19T00:00:00Z", "alpha") + "\n", encoding="utf-8")
        sub = self.put_empty_ledger(self.repo / "pkg") / "candidates.jsonl"
        sub.write_text('{"verdict":null}\n', encoding="utf-8")
        self.assertEqual(self.diagnose(wt / "pkg"), 0)
        self.assertEqual(sub.read_text(encoding="utf-8"), '{"verdict":null}\n')
        self.assertEqual((root / "candidates.jsonl").read_text(encoding="utf-8").count("\n"), 1)

    def test_diagnose_procedure_skips_the_parent_of_a_separate_git_dir(self):
        """--separate-git-dir の worktree では、git dir の隣にある無関係な台帳に書かない."""
        src, wt = self.dir / "src", self.dir / "wt"
        self.git("init", "-q", f"--separate-git-dir={self.dir / 'sgd'}", str(src))
        self.commit_by_claude(src)
        self.git("worktree", "add", "-q", "--detach", str(wt), cwd=src)
        unrelated, own = self.put_empty_ledger(self.dir), self.put_empty_ledger(wt)
        self.assertEqual(self.diagnose(wt), 0)
        self.assertEqual((unrelated / "candidates.jsonl").read_text(encoding="utf-8"), "")
        self.assertEqual((own / "candidates.jsonl").read_text(encoding="utf-8").count("\n"), 1)

    @unittest.skipIf(os.geteuid() == 0, "root は権限を無視して書ける")
    def test_diagnose_procedure_says_why_when_no_ledger_is_writable(self):
        self.init_repo()
        self.commit_by_claude(self.repo)
        candidates = self.put_empty_ledger(self.repo) / "candidates.jsonl"
        candidates.chmod(0o444)
        p = subprocess.run([BASH, str(CANDIDATE), "HEAD", "x"], cwd=self.repo, capture_output=True, text=True,
                           timeout=60, env=isolated_env())
        self.assertEqual(p.returncode, 1)
        self.assertIn("書ける台帳がありません", p.stderr)

    def test_diagnose_procedure_ignores_inherited_git_dir(self):
        self.init_repo()
        self.commit_by_claude(self.repo)
        wt = self.add_worktree()
        ledger = self.put_empty_ledger(self.repo)
        git_dir = (wt / ".git").read_text(encoding="utf-8").split(": ", 1)[1].strip()
        self.assertEqual(self.diagnose(wt, GIT_DIR=git_dir), 0)
        self.assertTrue((ledger / "candidates.jsonl").read_text(encoding="utf-8"))

    def test_diagnose_procedure_writes_beside_a_bare_repository(self):
        self.init_repo()
        self.commit_by_claude(self.repo)
        proj = self.dir / "proj"
        proj.mkdir()
        self.git("clone", "-q", "--bare", str(self.repo), str(proj / ".bare"))
        (proj / ".git").write_text("gitdir: ./.bare\n", encoding="utf-8")
        path = Path(self.write_dir(proj)) / "candidates.jsonl"
        self.assertEqual(path.parent.parent.parent, proj)
        self.assertEqual(self.diagnose(proj), 0)
        self.assertTrue(path.read_text(encoding="utf-8"))

    def test_diagnose_procedure_skips_the_parent_of_a_bare_git_dir(self):
        """bare repo を proj/.git に置いた構成では、proj でなく worktree の側に書く."""
        self.init_repo()
        self.commit_by_claude(self.repo)
        proj = self.dir / "proj"
        proj.mkdir()
        self.git("clone", "-q", "--bare", str(self.repo), str(proj / ".git"))
        wt = proj / "wt"
        self.git("--git-dir", str(proj / ".git"), "worktree", "add", "-q", "--detach", str(wt))
        parent = self.put_empty_ledger(proj)
        path = Path(self.write_dir(wt)) / "candidates.jsonl"
        self.assertEqual(path.parent.parent.parent, wt)
        self.assertEqual(self.diagnose(wt), 0)
        self.assertTrue(path.read_text(encoding="utf-8"))
        self.assertEqual((parent / "candidates.jsonl").read_text(encoding="utf-8"), "")

    def test_write_dir_leaves_a_row_being_written(self):
        """ほかのセッションが書いている途中の行に、改行を足さない."""
        path = self.put_empty_ledger(self.repo) / "candidates.jsonl"
        path.write_text('{"summary":"途中', encoding="utf-8")
        self.write_dir(self.repo)
        self.assertEqual(path.read_text(encoding="utf-8"), '{"summary":"途中')

    def test_diagnose_procedure_skips_commits_it_cannot_attribute(self):
        self.init_repo()
        self.commit_by_claude(self.repo)
        self.git("commit", "-q", "--allow-empty", "-m", "人の commit", cwd=self.repo)
        candidates = self.put_empty_ledger(self.repo) / "candidates.jsonl"
        for args, code, reason in ((("HEAD", "x"), 1, "trailer がありません"),
                                   (("no-such", "x"), 1, "解決できません"),
                                   (("^HEAD~1", "x"), 1, "^ 付き"),
                                   (("HEAD~1",), 2, "usage")):
            with self.subTest(args=args):
                p = subprocess.run([BASH, str(CANDIDATE), *args], cwd=self.repo, capture_output=True,
                                   text=True, timeout=60, env=isolated_env())
                self.assertEqual(p.returncode, code)
                self.assertIn(reason, p.stderr)
        self.assertEqual(candidates.read_text(), "")

    def test_diagnose_procedure_writes_to_the_same_ledger(self):
        """diagnose のスクリプトも、書く側と同じ台帳に書く。台帳がどこにも無ければ書かない."""
        self.init_repo()
        self.commit_by_claude(self.repo)
        self.git("clone", "-q", "--bare", str(self.repo), str(self.dir / "bare.git"))
        bare_wt = self.dir / "bwt"
        self.git("worktree", "add", "-q", "--detach", str(bare_wt), cwd=self.dir / "bare.git")
        wt = self.add_worktree()
        for d in (self.repo / "pkg", self.repo / "other", wt / "pkg"):
            d.mkdir()
        run = self.diagnose
        self.assertNotEqual(run(wt), 0)
        self.assertEqual(list(self.dir.rglob("candidates.jsonl")), [])
        for start in (wt, self.repo, self.repo / "other", bare_wt):
            with self.subTest(start=start.name):
                ledger = bare_wt if start == bare_wt else self.repo
                self.write_dir(bare_wt if start == bare_wt else wt)
                path = ledger / ".claude" / "failure-journal" / "candidates.jsonl"
                before = len(path.read_text(encoding="utf-8").splitlines())
                self.assertEqual(run(start), 0)
                self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), before + 1)
        sub = self.put_empty_ledger(self.repo / "pkg")
        (sub / "journal.jsonl").write_text(occ("2026-08-19T00:00:00Z", "alpha") + "\n", encoding="utf-8")
        for start in (self.repo / "pkg", wt / "pkg"):
            self.assertEqual(run(start), 0)
        self.assertEqual(len((sub / "candidates.jsonl").read_text(encoding="utf-8").splitlines()), 2)

    def test_outside_git_reads_the_current_directory(self):
        self.assert_reads(self.repo, self.put_ledger(self.repo, 2, "own"), 2, "own")

    def test_explicit_option_wins(self):
        self.init_repo()
        self.put_ledger(self.repo, 3, "main")
        other = self.dir / "other.jsonl"
        other.write_text(occ("2026-08-20T00:00:00Z", "beta") + "\n", encoding="utf-8")
        p = subprocess.run([BASH, str(AGGREGATE), "--now", NOW, "--journal", str(other)],
                           cwd=self.repo, capture_output=True, text=True, timeout=60,
                           env=isolated_env())
        self.assertEqual(p.returncode, 0, p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual([t["tag"] for t in out["tags"]], ["beta"])
        self.assertEqual(out["sources"]["journal"], str(other))
        self.assertEqual(out["sources"]["splits"],
                         str(self.repo / ".claude" / "failure-journal" / "splits.jsonl"))


class TranscriptDirTest(unittest.TestCase):
    """slug の規則（GitHub issue #629）.

    期待値は Claude Code 2.1.354 を実際に起動して観測した dir 名の写し（パスの先頭だけ替えた）。
    AZ の行だけは観測ではなく、英数字の範囲の両端とそのすぐ外の文字の確認用。
    """

    CASES = {
        "/w/a b/日本_x.y": "-w-a-b----x-y",
        "/w/e/😀z": "-w-e---z",
        "/w/AZ/az09/@[`{:": "-w-AZ-az09------",
        "/w/.claude/worktrees/x-1": "-w--claude-worktrees-x-1",
    }

    def run_paths(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([BASH, str(PATHS), *args], cwd="/", capture_output=True, text=True,
                              timeout=60, env=isolated_env(HOME="/h", **env))

    def test_slug_is_independent_of_the_locale(self):
        for path, slug in self.CASES.items():
            for loc in ("C", "en_US.UTF-8"):
                with self.subTest(path=path, locale=loc):
                    p = self.run_paths("transcript-dir", CLAUDE_PROJECT_DIR=path, LC_ALL=loc)
                    self.assertEqual(p.stdout, f"/h/.claude/projects/{slug}\n", p.stderr)

    def test_unknown_subcommand_is_undecidable(self):
        for args in ([], ["nope"]):
            with self.subTest(args=args):
                p = self.run_paths(*args)
                self.assertEqual((p.returncode, p.stdout), (2, ""))
                self.assertIn("usage", p.stderr)

    def test_missing_jq_is_undecidable(self):
        with tempfile.TemporaryDirectory() as empty:
            p = subprocess.run([BASH, str(PATHS), "transcript-dir"], capture_output=True, text=True,
                               timeout=60, env={"PATH": empty})
        self.assertEqual((p.returncode, p.stdout), (2, ""))
        self.assertIn("jq", p.stderr)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""issue-workflow start の F7 の「進め方の判断と記録」（work-mode.md）の文言契約テスト（#587）.

F7 は Issue ファイルから進め方（feature-dev / 軽量フロー）を決め、決めきれない回だけ AskUserQuestion を出す。
決めた進め方は Issue の frontmatter（work_mode / work_mode_by）と更新履歴の行に残し、retrospective が数える。
ここでは次を本文で確かめる: 判断基準の記号がそろうこと / 要約元（feature-dev の「適用範囲」・軽量フローの「対象」）が
要約の語を持ち続けること / 記録の値と行の語が retrospective・テンプレート・issue-maintain と一致すること /
F7・軽量フロー・session-context が work-mode.md を引くこと / 記録しない回と Event Bus を使わないこと。
期待値（値の集合）は work-mode.md から読み、読む側と突き合わせる。
モデルが本当に判断するかはここでは確かめられない（実機で確かめる）。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from skill_flow import flow_text

REPO = Path(__file__).resolve().parents[3]
IW = REPO / "issue-workflow"
START_REF = IW / "skills" / "start" / "references"
WORK_MODE = START_REF / "work-mode.md"
FEATURE_BRANCH = START_REF / "modes" / "feature-branch.md"
LIGHTWEIGHT = START_REF / "lightweight-flow.md"
SESSION_CTX = START_REF / "modes" / "session-context-write.md"
RETRO = IW / "skills" / "retrospective" / "SKILL.md"
RETRO_TEMPLATE = IW / "skills" / "retrospective" / "references" / "retrospective-template.md"
CLEANUP = IW / "skills" / "issue-maintain" / "references" / "cleanup-criteria.md"
CHECKLIST = IW / "skills" / "issue-maintain" / "references" / "quality-checklist.md"
FEATURE_DEV = REPO / "feature-dev" / "skills" / "feature-dev" / "SKILL.md"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def section(text: str, start: str, end: str | None) -> str:
    """start を含む行から、end を含む次の行の手前まで（end が None なら末尾まで）."""
    i = text.find(start)
    if i < 0:
        raise AssertionError(f"「{start}」が無い")
    if end is None:
        return text[i:]
    j = text.find(end, i + len(start))
    if j < 0:
        raise AssertionError(f"「{end}」が無い")
    return text[i:j]


def before_first_heading(text: str) -> str:
    """frontmatter を除いた本文の、最初の見出しより前の部分."""
    if text.startswith("---\n"):
        text = text[text.index("\n---\n", 4) + 5:]
    m = re.search(r"(?m)^#{1,6} ", text)
    return text[:m.start()] if m else text


def values_of(text: str, key: str) -> set[str]:
    """`- `key`: `a` / `b` ...` の行から値の集合を読む."""
    line = next((ln for ln in text.splitlines() if ln.lstrip().startswith(f"- `{key}`:")), None)
    if line is None:
        raise AssertionError(f"`{key}` の値の行が無い")
    return set(re.findall(r"`([a-z-]+)`（", line)) | set(re.findall(r"`([a-z-]+)` /", line)) | set(
        re.findall(r"/ `([a-z-]+)`", line))


WM = read(WORK_MODE)
MODES = values_of(WM, "work_mode") - {"work_mode"}
BYS = values_of(WM, "work_mode_by") - {"work_mode_by"}
VERBS = set(re.findall(r"- `(決めた|覆した|変えた)`:", WM))


class CriteriaTest(unittest.TestCase):
    def test_all_criteria_symbols_are_listed(self):
        crit = section(WM, "## 判断基準", "## 決めた後")
        for sym in [f"F{i}" for i in range(1, 6)] + [f"L{i}" for i in range(1, 4)] + [f"U{i}" for i in range(1, 5)]:
            with self.subTest(sym=sym):
                self.assertRegex(crit, rf"(?m)^- {sym} ")
        self.assertIn("どれか 1 つに当たる", section(crit, "**feature-dev にする**", "\n"))
        self.assertIn("全部に当たる", section(crit, "**軽量フローにする**", "\n"))
        self.assertIn("「自分で進める」は自動では選ばない", crit)

    def test_order_reuses_existing_record_then_u_then_f_and_l(self):
        """見る順が無いと F と U・L3 と U1 がぶつかり、境界の回が確認なしで feature-dev に入る（#587 のセルフレビュー）."""
        order = section(WM, "**見る順**", "**feature-dev にする**")
        steps = re.findall(r"(?m)^(\d)\. (.+)$", order)
        self.assertEqual([n for n, _ in steps], ["1", "2", "3"])
        self.assertIn("`work_mode` が既にある", steps[0][1])
        self.assertIn("判断し直さず", steps[0][1])
        self.assertIn("U2・U3", steps[1][1])
        self.assertIn("両方に当たる・どちらにも当たらない → U1", steps[2][1])
        self.assertIn("U4", steps[2][1])
        l3 = next(ln for ln in WM.splitlines() if ln.startswith("- L3 "))
        self.assertNotRegex(l3, r"F\d|F の|F に", "L3 が F に当たらないことを含むと U1 の「割れる」が起きない")
        reuse = steps[0][1]
        self.assertIn("U4 として聞く", reuse, "前回の feature-dev を使い回すと、無効な feature-dev を起動する")
        self.assertIn("「自分で進める」→", reuse)
        self.assertIn("plugin-enabled.sh", section(WM, "## 判断基準", "**見る順**"))

    def test_decided_case_does_not_ask_and_undecided_case_asks(self):
        after = section(WM, "## 決めた後", "## 記録")
        decided = section(after, "**決めた回**", "**決めきれない回**")
        self.assertIn("確認を出さずに", decided)
        self.assertIn("Issue から判断", decided)
        undecided = section(after, "**決めきれない回**", None)
        self.assertIn("AskUserQuestion", undecided)
        self.assertIn("U4", undecided)

    def test_sources_still_carry_the_summarized_wording(self):
        """要約元の語が消えたら、要約（判断基準）を見直す合図にする."""
        fd = section(flow_text(FEATURE_DEV), "## 適用範囲", "## Core Principles")
        for word in ("設計判断が未確定", "複数レイヤー", "新しい部品やモジュール", "既存パターンの調査"):
            with self.subTest(source="feature-dev", word=word):
                self.assertIn(word, fd)
        lw = section(read(LIGHTWEIGHT), "## 対象", "## 前提")
        for word in ("方針が既に決まっている", "影響範囲が読めている"):
            with self.subTest(source="lightweight", word=word):
                self.assertIn(word, lw)

    def test_pins_are_before_the_first_heading(self):
        for path, targets in (
            (WORK_MODE, ("feature-dev/skills/feature-dev/SKILL.md#適用範囲",
                         "issue-workflow/skills/start/references/lightweight-flow.md#対象")),
            (RETRO, ("issue-workflow/skills/start/references/work-mode.md#記録",)),
        ):
            head = before_first_heading(read(path))
            for t in targets:
                with self.subTest(path=path.name, target=t):
                    self.assertIn(f"<!-- SSOT: {t} @", head)


class RecordTest(unittest.TestCase):
    def test_value_sets(self):
        self.assertEqual(MODES, {"feature-dev", "lightweight", "self"})
        self.assertEqual(BYS, {"auto", "asked", "user"})
        self.assertEqual(VERBS, {"決めた", "覆した", "変えた"})

    def test_readers_agree_with_the_values(self):
        retro = section(read(RETRO), "### 9. 進め方", "---")
        tmpl = section(read(RETRO_TEMPLATE), "## 進め方", "## knowledge")
        checklist = read(CHECKLIST)
        for key, vals in (("work_mode", MODES), ("work_mode_by", BYS)):
            line = next((ln for ln in checklist.splitlines() if ln.startswith(f"{key}:")), "")
            with self.subTest(checklist=key):
                self.assertEqual(set(re.findall(r"[a-z-]+", line.split("#")[0].split(":", 1)[1])), vals)
        for v in MODES | BYS:
            with self.subTest(value=v):
                self.assertIn(f"`{v}`", retro)
                self.assertIn(v, tmpl)
        for verb in VERBS - {"決めた"}:
            with self.subTest(verb=verb):
                self.assertIn(f"`進め方を{verb}:`", retro)

    def test_retro_effort_table_includes_indicator_9(self):
        text = read(RETRO)
        low = next(ln for ln in text.splitlines() if ln.startswith("| low / medium |"))
        self.assertIn("9", low)
        self.assertIn("指標 1〜9", text)
        self.assertIn("各指標（1〜9）", text)

    def test_write_timing_and_blocked_case(self):
        rec = section(WM, "## 記録", None)
        self.assertIn("「ブランチ未作成のとき」より前に書く", rec)
        self.assertIn("後回しの回", rec)
        self.assertIn("DATA_DIR に未反映", rec)

    def test_silent_cases_and_no_event_bus(self):
        silent = section(WM, "**記録しない回**", None)
        for word in ("continue", "feature_dev_plan:", "`here`", "`moved`", "`branch`"):
            with self.subTest(word=word):
                self.assertIn(word, silent)
        self.assertIn("Event Bus には publish しない", silent)
        self.assertIn("見る順の 1 で前回の値をそのまま使った回", silent)

    def test_every_feature_dev_launch_records_changes(self):
        line = next(ln for ln in WM.splitlines() if ln.startswith("- **feature-dev を起動した回**"))
        for word in ("聞いて決めた回", "見る順の 1", "`覆した`", "`変えた`"):
            with self.subTest(word=word):
                self.assertIn(word, line)
        self.assertNotIn("event_bus_publish", WM)

    def test_issue_maintain_keeps_the_rows(self):
        text = read(CLEANUP)
        keep = section(text, "## 残すもの", "## 圧縮するもの")
        self.assertIn("`進め方を`", keep)
        merge = section(text, "## 更新履歴の統合", "**Before:**")
        self.assertIn("`進め方を` で始まる行はまとめずに", merge)
        self.assertIn("表なら内容の列", merge)


class WiringTest(unittest.TestCase):
    def test_f7_reads_work_mode_for_new_and_auto(self):
        fb = read(FEATURE_BRANCH)
        new = section(fb, "**`TASK_INTENT = new` のとき", "\n")
        self.assertIn("work-mode.md", new)
        auto1 = section(fb, "1. **新規**（`none` / `fresh`）", "2. **続き**")
        self.assertIn("work-mode.md で決め", auto1)
        self.assertIn("`feature_dev_plan:` frontmatter が既に埋まっている場合は", auto1)
        cont = section(fb, "**`TASK_INTENT = continue` のとき**", "\n")
        self.assertIn("feature-dev の案内は出さない", cont)
        self.assertIn("「自分で進める」（自動では選ばない）", fb)
        later = section(fb, "**Phase F3.2 の後回しの回**", "\n")
        self.assertIn("「記録」も同じ時点・同じファイルで行う", later)

    def test_lightweight_flow_records_changes(self):
        lw = read(LIGHTWEIGHT)
        target = section(lw, "## 対象", "## 前提")
        self.assertIn("`進め方を変えた`", target)
        step1 = section(lw, "### Step 1", "### Step 2")
        self.assertIn("`進め方を覆した`", step1)
        self.assertIn("`進め方を変えた`", step1)

    def test_session_context_carries_work_mode_without_bumping_schema(self):
        text = read(SESSION_CTX)
        block = section(text, "```yaml", "```\n\n")
        self.assertIn("work_mode:", block)
        self.assertIn("schema_version: 1", block)


if __name__ == "__main__":
    unittest.main()

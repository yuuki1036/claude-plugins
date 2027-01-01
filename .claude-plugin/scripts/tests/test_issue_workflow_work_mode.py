#!/usr/bin/env python3
"""issue-workflow start の F7 の「進め方の判断と記録」（work-mode.md）の文言契約テスト（#587）.

F7 は Issue ファイルとセッションの会話から進め方（feature-dev / 軽量フロー）を決め、決めきれない回だけ聞く。
答えが割れただけの回（U1〜U3）は既定で決め、聞くのは U4〜U6 だけ（#816）。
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
ISSUE_CREATE = IW / "skills" / "issue-create" / "SKILL.md"
START_SKILL = IW / "skills" / "start" / "SKILL.md"
START_COMMAND = IW / "commands" / "start.md"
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
        for sym in [f"F{i}" for i in range(1, 6)] + [f"L{i}" for i in range(1, 4)] + [f"U{i}" for i in range(1, 7)]:
            with self.subTest(sym=sym):
                self.assertRegex(crit, rf"(?m)^- {sym} ")
        self.assertIn("どれか 1 つに当たる", section(crit, "**feature-dev にする**", "\n"))
        self.assertIn("全部に当たる", section(crit, "**軽量フローにする**", "\n"))
        self.assertIn("「自分で進める」は自動では選ばない", crit)

    def test_order_reuses_record_then_asks_then_defaults_then_f_and_l(self):
        """見る順が無いと F と U・L3 と U1 がぶつかり、境界の回が確認なしで feature-dev に入る（#587 のセルフレビュー）."""
        order = section(WM, "**見る順**", "**feature-dev にする**")
        steps = re.findall(r"(?m)^(\d)\. (.+)$", order)
        self.assertEqual([n for n, _ in steps], ["1", "2", "3", "4", "5"])
        reuse = steps[0][1]
        self.assertIn("`work_mode` が既にある", reuse)
        self.assertIn("判断し直さず", reuse)
        self.assertIn("U4 として聞く", reuse, "前回の feature-dev を使い回すと、無効な feature-dev を起動する")
        self.assertIn("「自分で進める」→", reuse)
        self.assertIn("使い回すのは進め方だけ", reuse, "材料の無い Issue の 2 回目の /start が、中身を聞かずに実装へ進む（#816）")
        self.assertIn("U5・U6 に当たる → 聞く", steps[1][1])
        self.assertRegex(steps[2][1], r"U3 に当たる.*U2 に当たる")
        self.assertIn("U1 に当たる", steps[3][1])
        self.assertIn("F → feature-dev / L → 軽量フロー", steps[4][1])
        self.assertIn("feature-dev が有効でなければ U4 として聞く", order[order.index("\n5. "):])
        l3 = next(ln for ln in WM.splitlines() if ln.startswith("- L3 "))
        self.assertNotRegex(l3, r"F\d|F の|F に", "L3 が F に当たらないことを含むと U1 の「割れる」が起きない")
        self.assertIn("plugin-enabled.sh", section(WM, "## 判断基準", "**見る順**"))

    def test_only_u4_to_u6_ask(self):
        defaults = section(WM, "**割れたときの既定**", "**決めきれない**")
        asks = section(WM, "**決めきれない**（どれか", "「自分で進める」は自動では選ばない")
        self.assertEqual(re.findall(r"(?m)^- (U\d) ", defaults), ["U1", "U2", "U3"])
        self.assertEqual(re.findall(r"(?m)^- (U\d) ", asks), ["U4", "U5", "U6"])
        self.assertIn("聞かずに決める", defaults)
        self.assertIn("材料が無い", asks)
        self.assertIn("戻せない操作", asks)

    def test_split_cases_do_not_enter_feature_dev_silently(self):
        """割れた回と調査の既定は軽量フロー。feature-dev に入る既定は、方針が無く F にも当たる U2 だけ（#587・#816）."""
        defaults = section(WM, "**割れたときの既定**", "**決めきれない**")
        row = {m.group(1): m.group(2) for m in re.finditer(r"(?m)^- (U\d) (.+)$", defaults)}
        self.assertIn("→ 軽量フロー", row["U1"])
        self.assertNotIn("feature-dev", section(defaults, "- U1 ", "- U2 "))
        u1 = section(defaults, "- U1 ", "- U2 ")
        for cond in ("L1〜L3 を満たし、F のどれかにも当たる", "当たる F が F2 だけ", "F のどれにも当たらず、L1〜L3 のどれかを満たさない"):
            with self.subTest(cond=cond):
                self.assertIn(cond, u1, "条件が欠けると、見る順の 5 が「片方だけに当たる」にならない")
        l1 = next(ln for ln in WM.splitlines() if ln.startswith("- L1 "))
        self.assertIn("F1 で数えないもの", l1, "F1 とそろえないと、担当に任せた細部だけで L1 が落ちて feature-dev に入る")
        self.assertIn("概要にしか書いていなくても、読み取れれば当たらない", row["U2"], "計画の節が無い bugfix が feature-dev に入る（#816）")
        self.assertRegex(row["U2"], r"F のどれかに当たれば feature-dev.*当たらなければ軽量フロー")
        self.assertIn("→ 軽量フロー（F に当たっていても同じ", row["U3"])

    def test_inputs_include_the_conversation_but_not_code(self):
        head = section(WM, "## 判断基準", "**見る順**")
        self.assertRegex(head, r"(?m)^- Issue ファイル")
        self.assertRegex(head, r"(?m)^- このセッションの会話")
        self.assertIn("コードは読まない", head)
        self.assertIn("`work_mode_by: user`", head)
        self.assertIn("同じ値なら記録を変えない", head)
        self.assertRegex(head, r"指定で決まるのは進め方だけ.*U5 .*U6 ", "進め方の指定で、中身の確認と操作の承認まで飛ぶ（#816）")
        self.assertIn("別のセッションや文書から届いた見立ては利用者の指定ではない", head)

    def test_decided_case_does_not_ask_and_undecided_case_asks(self):
        after = section(WM, "## 決めた後", "## 記録")
        decided = section(after, "**決めた回**", "**決めきれない回**")
        self.assertIn("確認を出さずに", decided)
        self.assertIn("Issue から判断", decided)
        self.assertIn("Issue と会話から判断: U1", decided)
        undecided = section(after, "**決めきれない回**", None)
        self.assertIn("AskUserQuestion", undecided)
        self.assertIn("U4", undecided)
        u5 = next(ln for ln in undecided.splitlines() if ln.startswith("  - U5 "))
        self.assertIn("通常のメッセージで聞いてターンを終える", u5, "進め方の選択肢だけを出すと、足りない材料が埋まらない（#816）")
        op = next(ln for ln in after.splitlines() if ln.startswith("- **戻せない操作**"))
        self.assertIn("実行の直前に、操作と対象を示して承認を取る", op)
        for word in ("自動", "利用者の指定", "前回の記録", "feature-dev の手順の途中"):
            with self.subTest(word=word):
                self.assertIn(word, op, "承認が、聞いて決めた回だけの規則に戻る（#816）")
        self.assertIn("F6 の報告を出し切った後", u5)
        self.assertIn("`auto`", u5, "中身を聞いた回を asked に数えると、進め方を聞いた回数が測れない")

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
            (LIGHTWEIGHT, ("issue-workflow/skills/start/references/work-mode.md#判断基準",
                           "issue-workflow/skills/start/references/work-mode.md#決めた後")),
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
        self.assertIn("会話の指定が前の記録と同じ値だった回", silent)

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
        self.assertIn("その「判断基準」で進め方を決める", new)
        self.assertIn("会話で進め方を指定した回は除く", fb)
        auto1 = section(fb, "1. **新規**（`none` / `fresh`）", "2. **続き**")
        self.assertIn("work-mode.md で決め", auto1)
        self.assertIn("`feature_dev_plan:` frontmatter が既に埋まっている場合は", auto1)
        cont = section(fb, "**`TASK_INTENT = continue` のとき**", "\n")
        self.assertIn("feature-dev の案内は出さない", cont)
        self.assertRegex(cont, r"進め方を指定し.*work-mode\.md を Read", "中身と進め方を両方書いた引数で、指定が無視される（#816）")
        light = next(ln for ln in fb.splitlines() if ln.startswith("- 「軽量フロー」→"))
        self.assertIn("`type: investigation` の回は作らずに調べ始め", light)
        self.assertRegex(fb, r"(?m)^\*\*戻せない操作\*\*.*work-mode\.md の「決めた後」")
        self.assertIn("「自分で進める」（自動では選ばない）", fb)
        later = section(fb, "**Phase F3.2 の後回しの回**", "\n")
        self.assertIn("「記録」も同じ時点・同じファイルで行う", later)

    def test_named_mode_also_works_on_existing_work(self):
        """既存の作業があると指定が無視されていた（中身も書いた `continue` に限らない）."""
        cont = section(read(FEATURE_BRANCH), "**`TASK_INTENT = continue` のとき**", "\n")
        self.assertIn("`new` と `auto` も含め、既存の作業があっても", cont)
        rule = section(WM, "## 既存の作業がある回の指定", "## 判断基準")
        self.assertIn("`TASK_INTENT` によらず", rule)
        self.assertRegex(rule, r"既存の作業（`here` / `moved` / `branch`）があっても、続きの作業を指定の進め方で進め")
        self.assertIn("「スキップ」で移らなかった回は、作業の無いチェックアウトなので始めず", rule)
        head = WM[:WM.index("## 判断基準")]
        self.assertIn("利用者が進め方を指定した回（`TASK_INTENT` と既存の作業の有無によらない）", head)
        silent = section(WM, "**記録しない回**", None)
        self.assertRegex(silent, r"利用者が進め方を指定した回と、[^）]*「はい」と答えた回は除く")
        self.assertRegex(silent, r"`TASK_INTENT = continue` で進め方の指定が無い回（[^）]*「はい」と答えた回は除く）")
        self.assertRegex(section(WM, "**書く時機**", "\n"), r"`branch` で進め方を指定した回は、そのブランチへ移った後に")
        self.assertIn("進め方を指定した回（「軽量フローで」など）は、既存の作業があってもその指定で進む", read(START_COMMAND))

    def test_issue_create_answers_are_carried_to_f7(self):
        """F4 の issue-create で答えた質問を F7 が聞き直さず、feature-dev へ引き継ぐ回にも記録が残る."""
        fb = read(FEATURE_BRANCH)
        self.assertIn("work-mode.md の「issue-create から戻った回」を Read して従う", section(fb, "### Phase F4", "### Phase F5"))
        back = section(WM, "## issue-create から戻った回", "## 既存の作業がある回の指定")
        self.assertIn("F7 は同じことを聞き直さない", back)
        rows = {m.group(1): m.group(2) for m in re.finditer(r"(?m)^- \*\*(.+?)\*\*(.+)$", back)}
        self.assertRegex(rows["ブランチの答え"], r"「スキップ」は、この /start の終わりまで有効.*聞かずに")
        for word in ("`TASK_INTENT` と `WORK_STATE` によらず", "聞き直さずに", "`work_mode_by: asked`", "Phase CTX の書き出しと起動"):
            with self.subTest(word=word):
                self.assertIn(word, rows["feature-dev の答え"])
        self.assertRegex(rows["ブランチの答え"], r"既定ブランチのままコミットするとき（`type` によらない）は.*改めて聞く", "ブランチの無いままコミットへ進む")
        self.assertRegex(rows["ブランチの答え"], r"feature-dev を起動する回は、引数に「ブランチは未作成。")
        self.assertRegex(rows["feature-dev の答え"], r"移った先の軽量フローも feature-dev を勧め直さない")
        self.assertRegex(rows["feature-dev の答え"], r"「いいえ」の回は.*feature-dev は選ばない")
        self.assertRegex(rows["作った Issue ファイル"], r"`\{ISSUE-ID\}` は作った Issue の ID.*`none` / `fresh` なら `none` として扱う.*`WORK_STATE` を変えず")
        self.assertIn("Phase 7 の 3 にある引き継ぎの prompt を渡す", rows["作った Issue ファイル"])
        self.assertIn("F4 の issue-create で答えを受けた回は聞かない", section(fb, "**ブランチ未作成のとき**（", "\n"))
        self.assertIn("issue-create が Issue ファイルを作って戻った回を含む", read(SESSION_CTX))

    def test_picking_from_a_list_joins_the_feature_branch_mode(self):
        """一覧から選ぶと issue-create へ移ったまま start に戻らず、work_mode も session-context も残らなかった."""
        skill = flow_text(START_SKILL)
        join = section(skill, "### Phase 1.7", "\n---")
        self.assertIn("`/start {選んだ ID}` と同じに扱う", join)
        self.assertRegex(join, r"Phase F2 から F7 まで通す。issue-create・feature-dev・実装へ直接進まない")
        self.assertRegex(join, r"着手の宣言（[^）]*）[^）]*なら `new`、それ以外は `auto`", "宣言した回の `new` が落ちる")
        self.assertIn("`continue` は使わない", join, "ブランチも進め方の記録も無いまま始まる")
        self.assertIn("Issue ファイルを作らずに終えたら、F6 の報告で終え、F7 へ進まない", join)
        self.assertRegex(join, r"2 件以上を選んだ回は、返信で最初に挙げた 1 件で進め")
        self.assertRegex(join, r"BACKEND=linear で、選んだ ID が Linear から取得した一覧（[^）]*）にある回は、選んだことを F4 の承認とみなし")
        self.assertRegex(join, r"BACKEND=local の回と、一覧に無い ID の回は、F4 のとおり聞く", "打ち間違いの ID で採番が進む")
        self.assertRegex(join, r"\*\*子 Issue のある Issue\*\*: Phase 1\.5 には戻らず")
        self.assertRegex(join, r"\*\*Issue ファイルや作業が既にある Issue\*\*: F3 と F2\.5 がふだんどおり扱う")
        for name in ("quick-pick", "parent-summary", "dashboard"):
            with self.subTest(mode=name):
                body = read(START_REF / "modes" / f"{name}.md")
                self.assertIn("SKILL.md の Phase 1.7 に従", body)
                self.assertNotIn("git checkout -b", body, "start を通らずに着手し、記録が残らない")
        self.assertNotIn("Issue を選択 → `/issue-create`", read(START_REF / "modes" / "quick-pick.md"))
        f4 = section(read(FEATURE_BRANCH), "### Phase F4", "### Phase F5")
        self.assertIn("SKILL.md の Phase 1.7 が承認とみなす回は聞かない", f4)
        self.assertIn("引数は F2 のスラッグ", f4, "選んだ直後にプロジェクトを聞き直す")
        self.assertRegex(read(SESSION_CTX), r"Issue を選ばずに終えた回（選んだ回は[^）]*合流するので書く）")

    def test_issue_create_hands_feature_dev_back_to_start(self):
        ic = read(ISSUE_CREATE)
        ask = section(ic, "3. **feature-dev 連携確認**", "4. 次のアクション")
        skip = ask[:ask.index("   質問:")]
        for word in ("聞かずに 4 へ進む", "plugin-enabled.sh", "進め方を指定している", "`detached` / `prunable`"):
            with self.subTest(word=word):
                self.assertIn(word, skip)
        back = section(ask, "**start の Phase F4 から呼ばれた回の「はい」**", "\n")
        self.assertIn("ここでは feature-dev を起動しない", back)
        self.assertIn("同じターンのまま start の Phase F5 へ進む", back)
        self.assertRegex(ic, r"start に渡された ID と違う回は.*`none` / `fresh` は、作った ID で新しいブランチ名を作る.*`here` / `moved` は.*聞かずに 3 へ進む")
        self.assertNotIn("start には戻らない", ic)
        self.assertIn("feature-dev を指定し、feature-dev が有効な回）は", section(ic, "### Phase 8", "1. **dormant 判定**"))

    def test_entries_outside_start_also_leave_the_record(self):
        """/dashboard・/discover・単独の issue-create から始めると work_mode が残らなかった（#849）."""
        dash = read(IW / "skills" / "dashboard" / "SKILL.md")
        for head in ("### Phase D3", "### Phase S3"):
            with self.subTest(head=head):
                self.assertRegex(section(dash, head, "\n### "), r"`Skill` ツールで `issue-workflow:start` を、引数 `\{[A-Z]+-ID\}` で起動する")
        for path in (IW / "skills" / "dashboard" / "SKILL.md", IW / "commands" / "dashboard.md"):
            self.assertRegex(read(path).split("\n---\n")[0], r"(?m)^  - Skill$")
        for name in ("dashboard-full", "dashboard-scoped"):
            self.assertNotIn("git checkout -b", read(IW / "skills" / "dashboard" / "references" / f"{name}.md"))
        disc = read(IW / "skills" / "discover" / "SKILL.md")
        self.assertIn("着手するなら `/start {ISSUE-ID}`", disc)
        self.assertNotIn("/feature-dev {ISSUE-ID}", disc)
        ic = read(ISSUE_CREATE)
        alone = section(ic, "**単独で起動した回の「はい」**", "\n")
        for word in ("feature-dev を起動する前に", "work-mode.md` の「記録」", "`work_mode: feature-dev`", "`work_mode_by: asked`", "進め方を決めた: feature-dev（asked）"):
            with self.subTest(word=word):
                self.assertIn(word, alone)
        self.assertIn("単独で起動した issue-create で feature-dev に「はい」と答えた回も", section(WM, "## 記録", None))
        for path in (ISSUE_CREATE, IW / "commands" / "issue-create.md"):
            self.assertRegex(read(path).split("\n---\n")[0], r"(?m)^  - Edit$")

    def test_issue_create_does_not_ask_for_a_branch_when_work_is_elsewhere(self):
        step = section(read(ISSUE_CREATE), "2. **ブランチ作成（両 backend）**", "3. **feature-dev 連携確認**")
        self.assertRegex(step, r"`detached` / `prunable` の回は、[^\n]*聞かずにブランチも作らず 3 へ進む")

    def test_lightweight_flow_checks_feature_dev_before_recommending(self):
        lw = read(LIGHTWEIGHT)
        self.assertIn('FD=$(bash "$P" feature-dev)', section(lw, "## 前提", "## 手順"))
        self.assertRegex(section(lw, "## 対象", "## 前提"), r"`FD=1`）だけにする。`FD=0` の回と、この /start の issue-create で\s*feature-dev に「いいえ」と答えた回は、勧めずに")

    def test_lightweight_flow_checks_the_branch_before_committing(self):
        """「スキップ」が /start の間ずっと有効なので、コミットの前に確かめないと既定ブランチへ入る."""
        step6 = section(read(LIGHTWEIGHT), "### Step 6", "### Step 7")
        self.assertRegex(step6.split("- `DW=1`")[0], r"detached HEAD・\s*既定ブランチのままなら[^。]*改めて聞く")
        self.assertRegex(step6, r"「このチェックアウトで切る」を推奨にし、\s*worktree の選択肢は出さない", "未コミットの実装が元の checkout に残る")
        self.assertRegex(step6, r"もう一度「スキップ」 → コミットせず、Step 7 にも進まない")

    def test_lightweight_flow_records_changes(self):
        lw = read(LIGHTWEIGHT)
        target = section(lw, "## 対象", "## 前提")
        self.assertIn("`進め方を変えた`", target)
        self.assertIn("分かっていたこと", target, "既定で軽量フローに決めた直後に、同じ理由で勧め直して聞くことになる（#816）")
        self.assertIn("勧め直さない", target)
        step1 = section(lw, "### Step 1", "### Step 2")
        self.assertIn("`進め方を覆した`", step1)
        self.assertIn("`進め方を変えた`", step1)
        self.assertIn("**調査の回**", step1, "調査の既定は軽量フローなので、差分の無い回の終わり方が要る（#816）")
        self.assertIn("Step 2〜7 を飛ばし", step1)
        self.assertIn("調べ始める前は、effort・モデル・`CR` によらず止まらない", step1)
        self.assertRegex(section(lw, "### Step 5: ", "### Step 5.5"), r"起動が失敗し、方針を Step 1 で新しく立て[^#]*返信を待つ")
        self.assertIn("変更方針と従う規約を出し直し", step1, "調べ方だけを見せて、直し方を見せずに実装に入る（#816）")
        self.assertRegex(step1, r"`CR=0` の回は読み合わせが無い[^#]*止まる")
        self.assertRegex(step1, r"\*\*戻せない操作\*\*[^#]*止まらない回でも[^#]*承認を取る")

    def test_session_context_carries_work_mode_without_bumping_schema(self):
        text = read(SESSION_CTX)
        block = section(text, "```yaml", "```\n\n")
        self.assertIn("work_mode:", block)
        self.assertIn("schema_version: 1", block)


if __name__ == "__main__":
    unittest.main()

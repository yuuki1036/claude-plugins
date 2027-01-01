#!/usr/bin/env python3
"""review-guide の読み合わせで「答える側」が利用者に確かめる入口を渡す、という文言契約のテスト.

読み合わせは難点とレビュー観点を作った本人がその場で答えるので、手元で決まらない問いまで「問題なし」で
閉じ、読解だけの答えを実行したかのように書き、本命を直しても確かめ方を渡さない回があった
（recall fixture での再現: 設計書 `.claude/designs/20260916-code-review-review-guide-skill.md` の追記 (g)）。
手順（Step 6・7。分けた SKILL.md は flow_text で 1 本に戻して読む）と書式（review-guide-format.md）の両方にその出口があることを見る。
締めの契約行（`変異テスト:` / `self-review 以降の変更:` / `次の一手:`）の並びと、変異テストを提案するかの
判断（「変異テストの提案」の節 / GitHub issue #307）もここで見る。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import unittest
from pathlib import Path

from skill_flow import flow_text

REPO = Path(__file__).resolve().parents[3]
SKILL = REPO / "code-review" / "skills" / "review-guide" / "SKILL.md"
FORMAT = REPO / "code-review" / "references" / "review-guide-format.md"


def between(text: str, start: str, end: str) -> str:
    i = text.index(start)
    return text[i:text.index(end, i)]


def step6() -> str:
    return between(flow_text(SKILL), "### 6. 精読の解説", "### 7. 読み合わせの締め")


def step7() -> str:
    return between(flow_text(SKILL), "### 7. 読み合わせの締め", "## Additional Resources")


def explain_template() -> str:
    return between(FORMAT.read_text(encoding="utf-8"), "## 精読の解説", "### 置き場所")


def closing_template() -> str:
    return between(FORMAT.read_text(encoding="utf-8"), "## 読み合わせの締め", "## 回し直すかの判断")


def mutation_section() -> str:
    return between(FORMAT.read_text(encoding="utf-8"), "## 変異テストの提案", "## 誤ガイド抑制")


class TemplateLineMixin:
    def template_line(self, text: str, marker: str) -> str:
        line = next((l for l in text.splitlines() if marker in l), None)
        self.assertIsNotNone(line, f"書式に `{marker}` の行が無い")
        return line


class AnswerValuesTest(TemplateLineMixin, unittest.TestCase):
    def test_unconfirmed_is_an_answer_value(self):
        self.assertIn("「未確認」のどれか", step6(), "答えの値に未確認が無い")
        self.assertIn("未確認にする前に、手元で決められるか", step6(), "読めば決まる問いを未確認に逃がせる")
        self.assertIn("公開の文書のどれからも決まらない", step6(), "文書で分かることを未確認に逃がせる")
        self.assertNotIn("→ 未確認:", explain_template(), "直し方の変わらない未確認を、解説に並べている（#855）")
        self.assertIn("- 確かめられなかった点: <K> 件", closing_template(), "未確認の件数が締めから消える")

    def test_unconfirmed_does_not_absorb_judgement(self):
        """答えしだいでコードを変えるかが分かれる問いは「判断が要る」（このまま を含む）。未確認に逃がさない."""
        self.assertIn("仕様が未決でも「判断が要る」", step6())

    def test_how_it_was_checked_is_written_once_per_reading(self):
        self.assertIn("**費用がかかる・元に戻せない・権限が無い、の 3 つだけ**", step6(), "走らせない理由を広げている（#855）")
        self.assertIn("**`FIX_OK=0` の回**は手元のコードが対象と違うので、手元で走らせた結果を答えに使わず", step6())
        line = self.template_line(explain_template(), "確かめた手段:")
        self.assertIn("読解のみ", line)
        self.assertNotIn("読解のみ", self.template_line(explain_template(), "→ 問題なし:"),
                         "答えの行ごとに読解のみを繰り返す書式に戻っている")

    def test_moved_checks_are_counted_with_expanded_input(self):
        """検査をループの中へ移すと、1 か所の誤りにエラーが N 件並ぶ。順序の説明だけで閉じない（GitHub issue #869）."""
        points = between(FORMAT.read_text(encoding="utf-8"), "### レビュー観点\n", "### 前提・決定")
        self.assertIn("次の 2 つの問いを必ず立てる", points)
        self.assertIn("1 つの入力に何回走るか（移した変更なら、移す前と後）", points)
        self.assertIn("その入力のものか", points)
        self.assertIn("1 つの入力が 2 件以上に展開される入力を流し", step6())
        self.assertIn("この 2 つは「言い換え」（次の項と、「精読の解説」の同じ規則）に数えず", points)
        self.assertIn("難点に書いてあっても外さない", step6())
        self.assertIn("新しく書いた処理なら 1 つの入力で何回が正しいかを先に決めて", step6())
        self.assertIn("展開が 1 件だけの既存のテストが通っても、確かめたことにしない", step6())

    def test_moved_checks_are_chosen_as_a_reading(self):
        """移した後に見る diff では、移動でなくループの中の新しい検査に見えることがある."""
        step2 = between(flow_text(SKILL), "### 2. 重要度スコア", "### 3. ")
        line = next(l for l in step2.splitlines() if l.startswith("- **値する**"))
        self.assertIn("検査か副作用のある処理を移したか、展開・ループの中に置いた", line)

    def test_needs_judgement_always_offers_keep_as_is(self):
        self.assertIn("**`このまま`（変えない）を必ず含め**", step6())
        self.assertIn("このまま", self.template_line(explain_template(), "→ 判断が要る:"))

    def test_unfixed_defects_have_their_own_line(self):
        self.assertIn("「直すべき（未修正）」", step6())
        self.template_line(explain_template(), "→ 直すべき（未修正）:")

    def test_restated_questions_are_not_answered(self):
        self.assertIn("難点の言い換えだけの問いは答えの対象から外す", step6())
        self.template_line(explain_template(), "（言い換え: 答えは難点")
        report_points = between(FORMAT.read_text(encoding="utf-8"), "### レビュー観点\n", "### 前提・決定")
        self.assertIn("難点の言い換えだけの問いは書かない", report_points)
        self.assertIn("難点に含む", report_points, "言い換えしか立たない精読の書き方が無い")


class MainFixTest(unittest.TestCase):
    def test_behavior_changing_fix_has_how_to_verify_and_side_effects(self):
        self.assertIn("確かめ方と副作用も添える", step6())
        fix = between(explain_template(), "修正:", "確認したいこと:")
        for label in ("確かめ方:", "副作用:"):
            self.assertIn(label, fix, f"修正の書式に {label} が無い")

    def test_fix_by_user_instruction_also_has_them(self):
        self.assertIn("直して結果を示す（挙動を変える修正なら確かめ方と副作用も）", step6())


class CarryOverTest(unittest.TestCase):
    def test_one_question_per_reading_is_kept(self):
        self.assertIn("解説の最後に**1 問だけ**聞く", step6())

    def test_unasked_and_unanswered_questions_are_carried(self):
        s = step6()
        self.assertIn("聞いたのに答えが返らなかった問いは、**持ち越した確認**として控えに積み", s)
        self.assertIn("「次」と返しても捨てない", s)

    def test_resolved_items_leave_the_notes(self):
        self.assertIn("答えに書き換えて控えから外す", step6())


class PacingTest(TemplateLineMixin, unittest.TestCase):
    """聞く問いが無い精読では止まらない（GitHub issue #826）."""

    def block(self, start: str, end: str) -> str:
        return between(step6(), start, end)

    def test_stops_only_at_readings_with_a_question(self):
        s = self.block("**止まるのは聞く問いがある精読だけ**", "各精読で行うこと:")
        self.assertIn("ターンを終えずに次の精読へ進む", s)
        self.assertIn("1 問だけ聞いてターンを終える。答えを受けたら残りの精読を続ける", s)
        self.assertIn("同じターンのまま Step 7 の 1. へ進み", s, "最後の精読の後にもう 1 回止まる")
        self.assertIn("ターンの最後の 1 通にまとめて", s)

    def test_report_does_not_stop_by_default(self):
        s5 = between(flow_text(SKILL), "### 5. レポート出力", "### 6. 精読の解説")
        self.assertIn("ターンを終えずに Step 6 へ進む**（GitHub issue #826）", s5)
        self.assertIn("この回だけ、前段の後にレポートだけを出し、レポートの末尾に読み合わせの案内を 1 行出してターンを終える", s5)

    def test_one_by_one_keeps_the_old_pacing(self):
        step0 = between(flow_text(SKILL), "### 0. 入力確定と diff 収集", "### 1. PR コンテキスト")
        self.assertIn("既定は 0", step0)
        self.assertIn("呼び出し元の質問の選択肢や手順の文にある「1 件ずつ」は、利用者の頼みとして数えない", step0)
        s = self.block("**`ONE_BY_ONE=1` の回**: ", "**`HIDE_GUIDE=1` の回**: ")
        self.assertIn("1 精読 = 1 ターン", s)
        self.assertIn("聞く問いが無くてもターンを終えて", s)
        self.template_line(explain_template(), "次: 「次」で精読 <次に表示する番号>")

    def test_hide_guide_pacing_is_unchanged(self):
        s = self.block("**`HIDE_GUIDE=1` の回**: ", "**利用者の返信の扱い**")
        self.assertIn("ターンを終えずに次の精読へ進む（全精読を 1 ターンで通す）", s)
        self.assertIn("すべて持ち越した確認に積む", s)

    def test_numbered_replies_return_to_the_flow(self):
        s = step6()
        self.assertIn("もう出した精読ならどれでも受ける", s)
        self.assertIn("同じ問いをもう一度示してターンを終える", s, "質問に答えただけで、止まった問いが消える")
        self.assertIn("残っていなければ同じターンで締めを出す", s, "番号の質問に答えた後に締めが出ない")
        self.assertIn("番号で書いてください", self.template_line(explain_template(), "続き: "))
        self.assertIn("番号で書いてください", closing_template())

    def test_question_with_explanations_is_a_plain_message(self):
        s7 = step7()
        self.assertIn("精読の解説か「解説を出していない修正の詳細」と同じターンで聞く回は、`AskUserQuestion` を使わず", s7)
        self.assertIn("質問への答え・解説への追記・直した結果を同じターンで出す回も、同じ形で聞く", s7)

    def test_reply_without_an_answer_keeps_the_closing_question(self):
        s = self.block("- Step 7 の 1. で受けた", "最後の精読の後も Step 7 へ")
        self.assertIn("聞いた問いの答えが返信に無い（質問や別の指示だけ。「ほかに気になるところ」への指示や補足は、それが答えになる） → 同じ問いをもう一度示してターンを終える", s)
        self.assertIn("質問か解説の依頼があった回は、聞くものが残っていなくても締めへ進まない", s, "答えが締めの前に埋もれる")

    def test_report_is_refreshed_after_fixes(self):
        s = self.block("**出す前に見直す**", "**精読を指定して解説だけを頼まれた回**")
        self.assertIn("まだ出していないレポート・解説・控えを今のコードに合わせる", s)

    def test_single_reading_request_stops_after_it(self):
        s = self.block("**精読を指定して解説だけを頼まれた回**", "各精読で行うこと:")
        self.assertIn("`WALKTHROUGH=0`", s)
        self.assertIn("頼まれた精読だけを解説してターンを終える", s)
        after = self.block("**返信を扱った後の進み方**", "- 止まった問いに答えが出たか")
        self.assertIn("残りの精読へは続きを頼まれたときに進む", after, "問いに答えると残りの精読まで続く")

    def test_hide_guide_closing_is_unchanged(self):
        s = self.block("- Step 7 の 1. で受けた", "最後の精読の後も Step 7 へ")
        self.assertIn("`HIDE_GUIDE=1` の回は下の 3 つを当てず、返信ごとに次の 1 問へ進み", s)
        self.assertIn("`HIDE_GUIDE=1` の回は、同じターンに出す文によらず `AskUserQuestion` で聞き", step7())
        self.assertIn("`HIDE_GUIDE=1` の回は返信ごとに判断する", step7())
        self.assertIn("（`--hide-guide` の回は返信ごとに）次の 1 問へ進む", closing_template())

    def test_mid_reading_question_is_a_plain_message(self):
        s = self.block("- **直さずに聞く**", "- 前提・決定（控え）と食い違う")
        self.assertIn("`HIDE_GUIDE=1` 以外の回では `AskUserQuestion` を使わず", s, "1 件ずつの回も含めて画面で聞かない")
        self.assertIn("繰り返さない", s)

    def test_answers_to_replies_lead_the_last_message(self):
        s = self.block("**止まるのは聞く問いがある精読だけ**", "- 聞く問いがある精読に着いた")
        self.assertIn("質問への答え・追記・直した結果を、その 1 通の先頭に置く", s, "答えが途中の文に埋もれる")

    def test_pacing_words_do_not_become_the_pr_argument(self):
        step0 = between(flow_text(SKILL), "### 0. 入力確定と diff 収集", "### 1. PR コンテキスト")
        self.assertIn("進め方の指示は `PR_ARG` に入れず", step0)

    def test_reading_without_explanation_is_answered_on_the_spot(self):
        self.assertIn("その場でコードを読んで答える", step6())


class ShowThreeTest(TemplateLineMixin, unittest.TestCase):
    """精読はすべて確かめ、件数で絞るのは表示だけにする（GitHub issue #855）."""

    def selection(self) -> str:
        return between(FORMAT.read_text(encoding="utf-8"), "## 表示する精読の選び方", "## 4 項目の書き方")

    def test_all_readings_are_checked_before_showing(self):
        s = between(step6(), "**先に全部を確かめ、表示する分だけを解説する**", "**止まるのは聞く問いがある精読だけ**")
        self.assertIn("精読すべてで、下の 1.〜4. を番号順に行う。件数で切らず", s)
        self.assertLess(s.index("**前段**"), s.index("**表示する分を選ぶ**"))
        self.assertLess(s.index("**表示する分を選ぶ**"), s.index("**後段**"))

    def test_limit_is_only_for_display(self):
        flow = flow_text(SKILL)
        self.assertIn("表示する精読の上限 N（省略時 3。確かめる件数は変わらない）", flow)
        self.assertIn("をすべて取る（件数で切らない）", flow)
        self.assertNotIn("上限超え", flow + FORMAT.read_text(encoding="utf-8"), "上限で流し読みに落とす扱いが残っている")

    def test_readings_with_a_question_are_always_shown(self):
        s = self.selection()
        self.assertIn("N 件を超えても全部を表示する", s, "4 件目以降の判断が表示から落ちる")
        self.assertIn("精読が N 件以下なら全部を表示し、下の手順は要らない", s, "少ない回まで重くなる")
        self.assertIn("番号は振り直さない", s)

    def test_hidden_readings_are_listed_and_can_be_asked(self):
        self.assertIn("### ほかに難しい所", FORMAT.read_text(encoding="utf-8"))
        s = between(step6(), "- 表示しなかった精読の解説を頼まれた", "- 切り上げ")
        self.assertIn("止まった問いの答えには数えない", s, "解説を頼んだだけで締めへ進む")

    def test_order_record_has_all_readings_and_comes_before_fixes(self):
        s5 = between(flow_text(SKILL), "### 5. レポート出力", "### 6. 精読の解説")
        self.assertIn("**精読をすべて番号順**", s5, "`/guide-diff N` の番号が精読の番号とずれる")
        self.assertIn("Step 6 で修正を入れる前に済ませておく", s5, "前段の修正が締めの変更数から漏れる")

    def test_split_hint_does_not_follow_the_display_limit(self):
        self.assertIn("**精読が 5 件を超えたら**（`--top N` の値によらない）", flow_text(SKILL))
        self.assertIn("分割の検討（精読が 5 件を超えた回だけ", FORMAT.read_text(encoding="utf-8"))

    def test_fix_depending_on_an_open_question_waits(self):
        self.assertIn("まだ答えの無い問いの答えしだいで要らなくなるか形が変わる修正は入れず", step6())

    def test_fixes_without_explanation_are_shown_before_the_last_question(self):
        s7 = step7()
        self.assertLess(s7.index("「解説を出していない修正の詳細」を出す"), s7.index("1. **精読の外で気になるところを挙げ"))
        self.assertIn("### 解説を出していない修正の詳細", closing_template())

    def test_figure_is_optional_and_readable_as_text(self):
        fmt = FORMAT.read_text(encoding="utf-8")
        s = between(fmt, "### 図\n", "### コード\n")
        self.assertIn("図にすると説明が短くなる所だけ", s)
        self.assertIn("無ければ行ごと省く", self.template_line(explain_template(), "図: <"))
        self.assertIn("文字のままでも読める形にする", s)
        self.assertIn("作業ツリーの外のディレクトリ", s)


class ClosingTest(unittest.TestCase):
    def test_closing_lists_open_checks_then_asks_one(self):
        closing = closing_template()
        listed = closing.index("まだ答えの無い確認:")
        ask = closing.index("確認したいこと: <1 問だけ")
        self.assertLess(listed, ask, "一覧より先に聞いている")
        self.assertIn("残った確認（", closing)
        s7 = step7()
        self.assertIn("**1 問だけ**聞く（1 回に 1 問。まとめて聞かない）", s7, "締めで確認をまとめて聞いている")
        self.assertIn("「要確認」を含む", s7, "解説の要確認が締めに集まらない")
        self.assertIn("「残った確認」に残す", s7)

    def test_outside_points_are_fixed_before_asking(self):
        """精読の外の点も、直し方が 1 つに決まるものは聞く前に直し、残りだけ対応可否を選ばせる."""
        s7 = step7()
        self.assertIn("**聞く前に直し**", s7, "直せる点まで利用者に聞いている")
        self.assertIn("行に「対応を聞く」と付ける", s7)
        for option in ("`直す`", "`別チケット候補にする`", "`このまま`"):
            self.assertIn(option, s7, f"対応可否の選択肢に {option} が無い")
        self.assertIn("`このまま` は外さない", s7)
        self.assertIn("`AskUserQuestion`", s7)
        self.assertIn("直さずに「残った確認」へ回す", s7, "無操作の自動続行の回答で直してしまう")
        self.assertIn("`FIX_OK=1` で、`WALKTHROUGH=1` か利用者が直すよう言っていて", s7,
                      "--walkthrough なしで解説だけ頼まれた回にも直してしまう")
        self.assertIn("`FIX_OK=0` の点は手元で直せないので `直す` を出さず", s7)
        self.assertIn("選択肢は 4 個まで", s7, "AskUserQuestion の上限を超える選択肢を作る")
        self.assertIn("直し方が 1 つに決まり、この diff の範囲で閉じる修正は**聞く前に直し**", s7,
                      "直し方が複数ある点まで聞かずに直す")
        self.assertIn("直し方が複数ある・仕様の判断が要る・diff の外へ広がる・新しい仕組みが要る", s7)
        self.assertIn("聞かずに終えたか答えが返らなかった「対応を聞く」の点", s7, "聞かなかった精読の外の点が締めから消える")
        self.assertIn("- 精読の外 — <path or 観点> — <要旨>（対応を聞く: 未回答）", closing_template())
        for path in (SKILL, REPO / "code-review" / "commands" / "review-guide.md"):
            head = path.read_text(encoding="utf-8").split("---")[1]
            self.assertIn("- AskUserQuestion", head, f"{path.name} の allowed-tools に AskUserQuestion が無い")
        closing = closing_template()
        self.assertIn("— 直した: <変更前 → 変更後の要旨>", closing)
        self.assertIn("— 対応を聞く", closing)
        self.assertIn("`（締め）` として数える", FORMAT.read_text(encoding="utf-8"))

    def test_same_check_is_not_restated(self):
        """同じ確認を解説の答え・確認したいこと・持ち越し・締めで言い直すと、読む量が繰り返しの分だけ増える（再現で最大 9 回）."""
        fmt = FORMAT.read_text(encoding="utf-8")
        self.assertIn("同じ事実・同じ問いは 1 か所に書く", fmt)
        self.assertIn("選択肢は繰り返さない", explain_template())
        self.assertIn("前の精読から持ち越しているものは載せ直さない", explain_template())
        self.assertIn("下の「確認したいこと」で聞く 1 問は載せない", closing_template())

    def test_contract_lines_stay_last(self):
        """呼び出し元が読む 2 行（`self-review 以降の変更:` / `次の一手:`）の後ろに新しい行を足していない."""
        block = closing_template().split("```")[1]
        lines = [l for l in block.splitlines() if l.strip()]
        self.assertTrue(lines[-2].startswith("self-review 以降の変更:"), lines[-2])
        self.assertTrue(lines[-1].startswith("次の一手:"), lines[-1])

    def test_mutation_line_sits_just_before_the_contract_lines(self):
        """`変異テスト:` は 3 本目の契約行（#307）。既存の 2 行の後ろではなく直前に置く."""
        block = closing_template().split("```")[1]
        lines = [l for l in block.splitlines() if l.strip()]
        self.assertTrue(lines[-3].startswith("変異テスト:"), lines[-3])
        for value in ("提案する", "不要", "道具なし"):
            self.assertIn(value, lines[-3], f"締めの変異テストの値から {value} が消えた")
        self.assertIn("回し方:", lines[-3])
        self.assertIn("所要の目安:", lines[-3])
        bullets = closing_template().split("```")[2]
        self.assertIn("`変異テスト:` の行も呼び出し元", bullets, "変異テストの行が契約だと書いていない")

    def test_mutation_section_follows_the_pinned_section(self):
        """新しい節は SSoT pin 先（回し直すかの判断）の後ろに同じ `##` で置く。`###` にすると pin 先の節に入る."""
        fmt = FORMAT.read_text(encoding="utf-8")
        heads = [l for l in fmt.splitlines() if l.startswith("## ")]
        names = [h.split("（")[0] for h in heads]
        i = names.index("## 回し直すかの判断")
        self.assertEqual(names[i + 1], "## 変異テストの提案", heads)
        self.assertEqual(names[i + 2], "## 誤ガイド抑制", heads)
        self.assertIn("## 変異テストの提案", heads,
                      "見出しが変わると、呼び出し元 2 か所の SSoT pin（#変異テストの提案）が当たらない")
        section = mutation_section()
        self.assertIn("要るときだけ", section)
        self.assertIn("導入は提案しない", section, "道具が無いプロジェクトに導入を勧める余地が残っている")
        self.assertIn("detect-mutation-tool.sh", section)
        self.assertIn("`npx --no stryker run --mutate", section,
                      "ローカルに無い Stryker を npx が registry から取りに行く")
        self.assertIn("判定不能", section)

    def test_mutmut_is_narrowed_to_changed_modules(self):
        """mutmut 3 の `run` は mutant 名のワイルドカードを受ける。素の `mutmut run` は設定の範囲全体を変異させる."""
        bullet = next((l for l in mutation_section().splitlines() if l.startswith("- mutmut")), None)
        self.assertIsNotNone(bullet, "推測した道具の回し方に mutmut の行が無い")
        self.assertIn("`mutmut run '<module>.*'", bullet, "変更したモジュールに絞っていない")
        self.assertIn("先頭の `src.` を落とした", bullet, "モジュール名の作り方が無い")
        self.assertIn("判定不能", bullet, "名前が当たらずに止まった回の扱いが無い")

    def test_mutation_section_does_not_start_contract_lines(self):
        """呼び出し元のテストは締めから最初に一致した行を拾う。節の本文に同じ書き出しの行を置かない."""
        for line in mutation_section().splitlines():
            for key in ("変異テスト:", "self-review 以降の変更:", "次の一手:"):
                self.assertFalse(line.startswith(key), line)

    def test_test_coverage_none_is_a_reason_not_to_propose(self):
        """テスト対応表の「なし」は提案の理由ではなく `不要` の理由（壊せば全部生存すると分かっている）."""
        need = between(mutation_section(), "### 要るか", "### 道具")
        self.assertIn("テスト対応表で「あり」", need)
        self.assertIn("すべて「なし」", need)
        self.assertIn("先にテストを足す", need)

    def test_unmeasured_exit_zero_is_not_survivor_zero(self):
        """宣言の exit 0 は「生存 0」のほかに一部未実行（上限・タイムアウト）と未計測を含む。呼び出し元に分けて報告させる."""
        contract = mutation_section()[mutation_section().index("### 宣言の契約"):]
        self.assertIn("0 は実行した変異に生存なし（上限・タイムアウトで未実行が残った回を含む", contract)
        self.assertIn("または未計測（対象行・変異が 0 個）", contract)
        self.assertIn("呼び出し元は exit 0 だけで「生存 0」と書かない", contract)
        self.assertIn("全件を実行して生存が無い回だけを生存 0 とし、一部未実行", contract)
        self.assertNotIn("exit 0 を「生存 0」と書かず", contract,
                         "全件を実行して生存が無い回まで「生存 0」と書かせない文言に読める（呼び出し元と食い違う）")
        self.assertIn("途中で止まった（stderr に中断の FATAL", contract, "途中で止まった回の手がかりが stderr にあると書いていない")
        self.assertIn("未追跡のファイルは対象外", contract)

    def test_unquotable_paths_are_left_out_of_the_command(self):
        """パスの `'` で単引用符が閉じ、承認したコマンドの中でコマンド置換が走る（実測）。引用を組み立てさせず、外す."""
        section = mutation_section()
        for tool in ("- Stryker", "- mutmut"):
            bullet = next((l for l in section.splitlines() if l.startswith(tool)), None)
            self.assertIsNotNone(bullet, f"推測した道具の回し方に {tool} の行が無い")
            self.assertRegex(bullet, r"'<(file|module)>", f"{tool} の名前を単引用符で囲んでいない")
        self.assertIn("パスに `'`・改行・制御文字を含むファイルは回し方に入れず", section)
        self.assertIn("理由に外したことを書く", section)
        self.assertIn("`'` を `'\\''` に置き換えて引用を組み立て直すことはしない", section)
        self.assertIn("回せるファイルが 1 つも残らなければ `道具なし`", section)

    def test_pr_mode_ref_is_taken_from_the_pr_head(self):
        """PR モードの `<ref>` を手元の HEAD から求めると、手元が PR head でない回に base のコミットが対象に混ざる.

        式が本物の git で PR の変更だけを選ぶかは test_code_review_mutation_tool.py の PrModeRefTest で見る.
        """
        bullet = next((l for l in mutation_section().splitlines() if l.startswith("- `<ref>` は")), None)
        self.assertIsNotNone(bullet, "道具の節に `<ref>` の決め方の行が無い")
        self.assertIn("PR モードなら `git merge-base origin/<baseRefName> <headRefOid>` の値", bullet)
        self.assertNotIn("`git merge-base origin/<baseRefName> HEAD`", bullet, "手元の HEAD から求めている")
        self.assertIn("手元の `HEAD` で求めない", bullet)
        self.assertIn("`FIX_OK=0` なら理由に「PR head を checkout してから回す」を添える", bullet,
                      "手元が PR head と違う回に checkout を促す規則が消えた（起点が正しくても別のコードを測る）")
        self.assertIn("merge-base が失敗する", bullet, "手元に PR head のコミットが無い回の扱いが無い")
        self.assertIn("`HEAD` で代えない", bullet, "式が失敗した回に手元の HEAD へ戻る余地が残っている")
        skill = flow_text(SKILL)
        step0 = between(skill, "### 0. 入力確定と diff 収集", "### 1. PR コンテキスト")
        # 値を実際に出すかは test_code_review_guide_target.py が見る
        self.assertIn("`pr_base=` が `baseRefName`、`pr_head_oid=` が `headRefOid` に当たる", step0,
                      "式に埋める値を、対象を決めるスクリプトの出力のどの行から取るかが分からない")
        self.assertIn("`baseRefName` と `headRefOid` の実値を控えている", step0,
                      "Step 7 まで値が残らない（シェル変数は Bash 呼び出し間で消える）")

    def test_branches_inside_strings_do_not_make_it_needed(self):
        """「要るか」の 1 は、道具が変異できる行（ソースの式・文）の分岐だけを数える（GitHub issue #505）.

        SQL・正規表現などの文字列の中の分岐で 1 を満たすと、言語から選んだ道具（Stryker 等）が
        その分岐を 1 つも壊さないのに `提案する` になり、理由（対象外）と結論が食い違った.
        """
        section = mutation_section()
        needed = between(section, "### 要るか", "### 道具")
        cond1 = next(l for l in needed.splitlines() if l.startswith("1. "))
        self.assertIn("ソースの言語の式・文として書かれている行", cond1)
        for kind in ("SQL", "設定値"):
            self.assertIn(kind, cond1, f"数えない文字列の例から {kind} が消えた")
        # 道具が変異させる文字列まで外すと、測れる変異テストが黙って抜ける（偽陰性）
        exceptions = cond1[cond1.index("例外が 2 つある"):]
        self.assertIn("正規表現のリテラル", exceptions, "Stryker が変異させる正規表現まで数えない側に入っている")
        self.assertIn("`.claude/mutation-test.sh`", exceptions, "宣言の回も文字列の中の分岐を数えない")
        self.assertIn("判定を宣言に任せる", exceptions)
        self.assertIn("文字列の外の変更だけでこの条件を見直す", cond1, "文字列の中の分岐がある hunk の見直し方が無い")
        examples = needed[needed.index("当たらなければ `不要`"):]
        bullet = next((l for l in examples.splitlines() if "文字列の中にだけあり" in l), None)
        self.assertIsNotNone(bullet, "`不要` の例に、分岐が文字列の中にだけある回が無い")
        self.assertIn("結論と理由を食い違わせない", bullet)
        self.assertLess(needed.index("1. "), needed.index("当たらなければ"))

    def test_unresolvable_ref_is_not_proposed(self):
        """`<ref>` が求まらない回に `提案する` を出すと、`<ref>` が残った回し方を呼び出し元が承認後にそのまま回して必ず失敗する.

        `提案する` の回し方は「そのまま実行できるコマンド」という契約を崩さず、その回は `道具なし` に倒す。
        倒す対象は回し方に `<ref>` を埋める道具だけで、その一覧は回し方の書式から数え直して突き合わせる.
        """
        bullets = closing_template().split("```")[2]
        self.assertIn("`回し方:`（リポジトリのルートでそのまま実行できるコマンド）", bullets,
                      "`提案する` の回し方が実行できるコマンドだという契約が消えた")
        section = mutation_section()
        bullet = next((l for l in section.splitlines() if l.startswith("- `<ref>` は")), None)
        self.assertIsNotNone(bullet, "道具の節に `<ref>` の決め方の行が無い")
        self.assertIn("`道具なし` にして回し方を付けない", bullet, "`<ref>` が求まらない回にも `提案する` を出せる")
        self.assertNotIn("埋めずに残し", bullet, "`<ref>` が埋まらない回し方を出させている（承認しても必ず失敗する）")
        self.assertIn("PR head を checkout してから `git merge-base origin/<baseRefName> <headRefOid>`", bullet,
                      "回さない回に利用者が自分で回す手順を渡していない")
        no_tool = next((l for l in section.splitlines() if l.startswith("- `道具なし` では")), None)
        self.assertIsNotNone(no_tool, "道具の節に `道具なし` の理由の行が無い")
        self.assertIn("`<ref>` を求められない", no_tool, "`道具なし` の理由の並びにこの回が無い")

        lines = section.splitlines()
        commands = {
            "宣言": next(l for l in lines if l.startswith("| `declared`")),
            "Stryker": next(l for l in lines if l.startswith("- Stryker")),
            "cargo-mutants": next(l for l in lines if l.startswith("- cargo-mutants")),
            "mutmut": next(l for l in lines if l.startswith("- mutmut")),
        }
        uses_ref = [name for name, line in commands.items() if "<ref>" in line]
        self.assertEqual(uses_ref, ["宣言", "cargo-mutants"], "回し方に `<ref>` を埋める道具が変わった")
        self.assertIn("回し方が `<ref>` を使う道具（" + "・".join(uses_ref) + "）", bullet,
                      "`道具なし` に倒す道具の一覧が、回し方に `<ref>` を埋める道具と合っていない")

    def test_cargo_mutants_writes_the_diff_to_a_fresh_temp_dir(self):
        """決め打ちの一時ファイル名は、同時に回した worktree と上書きし合い、共有の /tmp では先回りされうる."""
        bullet = next((l for l in mutation_section().splitlines() if l.startswith("- cargo-mutants")), None)
        self.assertIsNotNone(bullet, "推測した道具の回し方に cargo-mutants の行が無い")
        self.assertIn('`d=$(mktemp -d) && git diff <ref> > "$d/mutants.diff" && '
                      'cargo mutants --in-diff "$d/mutants.diff"`', bullet)
        self.assertNotIn("${TMPDIR:-/tmp}/mutants.diff", bullet)

    def test_review_guide_only_proposes(self):
        s7 = step7()
        self.assertIn("detect-mutation-tool.sh", s7)
        self.assertIn("**この skill からは回さない**", s7)
        done = s7[s7.index("**完了基準**"):]
        self.assertIn("決定的な検証も変異テストも commit も起動していない", done)
        self.assertIn("`変異テスト:` が `提案する` / `不要` / `道具なし` のどれかで始まり", done)
        skill = flow_text(SKILL)
        cost = between(skill, "## コスト×精度パイプライン設計", "## 実行手順")
        self.assertIn("提案だけで回すのは呼び出し元なので捨てたまま", cost,
                      "原則 8（外部オラクル）の扱いを書いていない")

    def test_step7_numbers_stay_consistent(self):
        """締めを出すのは 6.。1. の「残った確認」の参照が番号のずれに追随している."""
        s7 = step7()
        self.assertIn("4. **変異テストを提案するかを決める**", s7)
        self.assertIn("5. **読み合わせで入れた変更を記録する**", s7)
        self.assertIn("6. **締めを出す**", s7)
        self.assertIn("6. の締めの「残った確認」", s7)


class CheckPlaceTest(unittest.TestCase):
    """確かめる場所と、全部を先に確かめることで生まれた隙間（GitHub issue #855）."""

    def test_checks_do_not_rewrite_the_working_tree(self):
        """作業ツリーの行を壊して戻すと、利用者の未コミットの変更まで消しうる."""
        s6 = step6()
        self.assertIn("**作業ツリーのファイルは、確かめるために書き換えない**", s6)
        self.assertIn("要るファイルを `mktemp -d` のディレクトリへ写し、そこで行う", s6)
        self.assertIn("写しの側が読み込まれたことを", s6, "写したテストが元のコードを読んでも気づけない")
        self.assertIn("`git status --porcelain -uall`", s6, "未追跡のディレクトリの中に増えた出力が見えない")

    def test_fork_code_is_not_executed(self):
        self.assertIn("isCrossRepository", step6())
        self.assertIn("手元が PR head でも実行しない", step6())

    def test_not_running_is_not_an_answer(self):
        """「走らせていない」と書けば済む形に戻すと、確かめられる問いが残る（#855 の発端）."""
        self.assertNotIn("走らせていない（<事実>）", step6() + FORMAT.read_text(encoding="utf-8"))

    def test_waiting_fix_is_shown_at_the_end(self):
        """元の問いに答えが返らないと、見つけてある修正が黙って消える."""
        self.assertEqual(closing_template().count("（精読 <i> の答え待ち）"), 2)

    def test_missing_pr_head_is_not_replaced_by_the_working_tree(self):
        self.assertIn("git cat-file -e '<headRefOid>^{commit}'", step6())
        self.assertIn("作業ツリーの同じファイルで代えない", step6())

    def test_late_answers_and_cutoff_reach_every_reading(self):
        """前段は答えを待たずに全部を済ませるので、後から来た答えと切り上げを、済んだ分にも効かせる."""
        s6 = step6()
        self.assertIn("表示しない精読も含めて、控えた答えと入れた修正を補足と突き合わせる", s6)
        self.assertIn("次の「前提の補足」と同じに突き合わせる", s6, "問いへの答えが、済んだ修正に反映されない")
        self.assertIn("飛ばした精読の聞く問い（「直すべき（未修正）」を含む）は、すべて持ち越した確認に積む", s6)

    def test_hidden_closing_counts_all_readings(self):
        """N は表示の目安になったので、総数に使うと「精読 5/3」になる."""
        self.assertNotIn("<i>/<N>", FORMAT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

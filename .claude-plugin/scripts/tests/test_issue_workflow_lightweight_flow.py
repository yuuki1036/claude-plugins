#!/usr/bin/env python3
"""issue-workflow 軽量フローの文言契約テスト（Step 3 の動作確認・Step 5 の読み合わせ）.

軽量フローは `code-review:review-guide` を名前と引数で呼び、締めの `self-review 以降の変更:` の行で
2 回目の self-review を回すかを、`変異テスト:` の行で変異テストを提案するかを決める（#307）。
動作確認は `dev-workflow:ui-verify` を `--caller` 付きで呼び、最後の `UI_VERIFY_RESULT=` の行で分岐する（#306）。
どれも他プラグイン側の文言なので、向こうで名前や値が変わったらここで気づけるよう突き合わせる。
Step の数は見出しのほか TodoWrite の指示と start の F7 にも書かれているので、3 つを突き合わせる。
番号は Step の挿入で動くので、節は見出しの名前で探す。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path
from guide_display_contract import assert_display_branches
from skill_flow import flow_text

REPO = Path(__file__).resolve().parents[3]
FLOW = REPO / "issue-workflow" / "skills" / "start" / "references" / "lightweight-flow.md"
START = REPO / "issue-workflow" / "skills" / "start" / "SKILL.md"
GUIDE = REPO / "code-review" / "skills" / "review-guide" / "SKILL.md"
FORMAT = REPO / "code-review" / "references" / "review-guide-format.md"
COMMAND = REPO / "code-review" / "commands" / "review-guide.md"
UI_VERIFY = REPO / "dev-workflow" / "skills" / "ui-verify" / "SKILL.md"
UI_VERIFY_COMMAND = REPO / "dev-workflow" / "commands" / "ui-verify.md"
UI_PATHS = REPO / "dev-workflow" / "scripts" / "lib" / "ui-paths.sh"
MUTATION_TOOL = REPO / ".claude-plugin" / "scripts" / "mutation-test.py"

CLOSING_KEY = "self-review 以降の変更:"
VALUES = ("あり", "なし", "不明")
MUTATION_KEY = "変異テスト:"
MUTATION_VALUES = ("提案する", "不要", "道具なし")
MUTATION_OUTCOMES = ("生存 N 件", "一部未実行", "未計測", "判定不能")
MUTATION_PIN = re.compile(
    r"<!-- SSOT: code-review/references/review-guide-format\.md#変異テストの提案 @[0-9a-f]{8} -->")


def between(text: str, start: str, end: str) -> str:
    i = text.index(start)
    return text[i:text.index(end, i)]


def step(name: str) -> str:
    """見出しが `### Step <N>: <name>` の節を、次の `### Step` の見出しの手前まで返す."""
    flow = FLOW.read_text(encoding="utf-8")
    m = re.search(rf"(?m)^### Step \d+(?:\.\d+)?: {re.escape(name)}", flow)
    if m is None:
        raise AssertionError(f"軽量フローに「{name}」の Step が無い")
    # 小数の Step（5.5）も節の切れ目に数える（数えないと前の Step の節に吸収される）
    nxt = re.compile(r"(?m)^### Step \d+(?:\.\d+)?:").search(flow, m.end())
    return flow[m.start():nxt.start() if nxt else len(flow)]


def walkthrough_step() -> str:
    return step("読み合わせ")


def report() -> str:
    flow = FLOW.read_text(encoding="utf-8")
    return flow[flow.index("## 報告"):]


def format_closing() -> str:
    return between(FORMAT.read_text(encoding="utf-8"), "## 読み合わせの締め", "## 回し直すかの判断")


def ui_verify_result_values() -> list[str]:
    """ui-verify の SKILL.md にある `UI_VERIFY_RESULT=` の定義行（値を `|` で並べた行）から値を独立に読む."""
    line = next((ln.strip() for ln in flow_text(UI_VERIFY).splitlines()
                 if ln.strip().startswith("UI_VERIFY_RESULT=") and "|" in ln), None)
    if line is None:
        raise AssertionError("ui-verify の SKILL.md から `UI_VERIFY_RESULT=` の定義行が消えた")
    return [v.strip(" <>`") for v in line.split("=", 1)[1].split("|")]


def ui_verify_browser_values() -> list[str]:
    """ui-verify の SKILL.md にある `UI_VERIFY_BROWSER=` の定義行から値を独立に読む."""
    line = next((ln.strip() for ln in flow_text(UI_VERIFY).splitlines()
                 if ln.strip().startswith("UI_VERIFY_BROWSER=") and "|" in ln), None)
    if line is None:
        raise AssertionError("ui-verify の SKILL.md から `UI_VERIFY_BROWSER=` の定義行が消えた")
    return [v.strip(" <>`") for v in line.split("=", 1)[1].split("|")]


def ui_script_dirs_and_exts() -> tuple[list[str], list[str]]:
    """ui-paths.sh の `UI_SCRIPT_ERE` から、画面の層のディレクトリと拡張子を読む（`stores?` は散文で `store(s)` と書く）."""
    line = next((ln for ln in UI_PATHS.read_text(encoding="utf-8").splitlines()
                 if ln.startswith("UI_SCRIPT_ERE=")), None)
    if line is None:
        raise AssertionError("ui-paths.sh から `UI_SCRIPT_ERE=` が消えた")
    groups = re.findall(r"\(([^()]*)\)", line)
    dirs = [d.replace("s?", "(s)") for d in groups[1].split("|")]
    return dirs, groups[-1].split("|")


def sentences_mentioning(text: str, word: str) -> list[str]:
    return [s for s in re.split(r"[。\n]", text) if word in s]


class WalkthroughCallTest(unittest.TestCase):
    """呼び出す skill と引数が review-guide の宣言と合っている."""

    def test_invokes_review_guide_with_walkthrough(self):
        s = walkthrough_step()
        self.assertIn("`code-review:review-guide`", s)
        self.assertRegex(s, r"--base <[^>]+> --walkthrough")

    def test_display_choice_keeps_the_same_steps(self):
        """読み合わせは必須で、選ばせるのは表示するかだけ。表示しない回も `--walkthrough` に `--hide-guide` を足して同じ工程を通す."""
        s = walkthrough_step()
        self.assertIn("`AskUserQuestion`", s)
        self.assertIn("\"表示しない\"", s)
        self.assertIn("「表示しない」なら `--hide-guide` も付ける", s)
        cr1 = between(s, "- `CR=1`", "- `CR=0`")
        options = between(cr1, "- options:", "どちらでも")
        self.assertEqual(re.findall(r'"([^"]+)"', options), ["表示する (Recommended)", "表示しない"],
                         "CR=1 に読み合わせを外す選択肢がある")
        self.assertNotIn("Step 6", cr1, "CR=1 の枝から読み合わせを飛ばして Step 6 へ進む道がある")

    def test_repo_setting_answers_the_display_question(self):
        """設定があれば聞かずに進み、無い回と読めない回だけ聞く。会話での指示は設定より先に見る（#820）."""
        assert_display_branches(self, between(walkthrough_step(), "- `CR=1`", "- `CR=0`"))

    def test_review_guide_still_declares_arguments(self):
        """引数の宣言行だけを見る（description の散文にも同じ語があるので frontmatter 全体では外れても気づけない）.

        同名 command があるので `Skill` で呼ぶと command 本文が返る（#219）。skill と command の両方を見る.
        """
        decl = {
            GUIDE: r"(?m)^\s*引数: (.+)$",
            COMMAND: r"(?m)^argument-hint: (.+)$",
        }
        for path, pattern in decl.items():
            m = re.search(pattern, path.read_text(encoding="utf-8"))
            self.assertIsNotNone(m, f"{path.name} に引数の宣言が無い")
            for arg in ("--walkthrough", "--base <ref>", "--hide-guide"):
                self.assertIn(arg, m.group(1), f"{path.name} の引数から {arg} が消えた")


class ClosingLineTest(unittest.TestCase):
    """分岐に使う締めの行の文字列と値が review-guide-format.md の正本と一致する."""

    def test_key_and_values_match_format(self):
        closing = between(FORMAT.read_text(encoding="utf-8"), "## 読み合わせの締め", "## 誤ガイド抑制")
        line = next((ln for ln in closing.splitlines() if ln.startswith(CLOSING_KEY)), None)
        self.assertIsNotNone(line, f"review-guide-format.md の締めから `{CLOSING_KEY}` の行が消えた")
        s = walkthrough_step()
        self.assertIn(f"締めの `{CLOSING_KEY}` の行で分岐する", s)
        for value in VALUES:
            self.assertIn(value, line, f"締めの値から {value} が消えた")
            self.assertRegex(s, rf"(?m)^- `{value}", f"軽量フローに {value} の分岐が無い")

    def test_second_self_review_takes_base_only(self):
        """2 回目は修正確認の再レビューではないので、--focus / --rereview / --embed を付けない."""
        s = walkthrough_step()
        branch = between(s, "- `あり`", "\n- `なし`")
        self.assertIn("`--focus` / `--rereview` / `--embed` を付けない", branch)

    def test_skips_self_review_only_on_deterministic_next_step(self):
        """`あり` でも締めの `次の一手:` が `決定的な検証` なら Step 2 だけ通す（#304）。先頭の文言は format の正本と突き合わせる."""
        closing = between(FORMAT.read_text(encoding="utf-8"), "## 読み合わせの締め", "## 誤ガイド抑制")
        line = next((ln for ln in closing.splitlines() if ln.startswith("次の一手:")), None)
        self.assertIsNotNone(line, "review-guide-format.md の締めから `次の一手:` の行が消えた")
        self.assertIn("決定的な検証", line)
        branch = between(walkthrough_step(), "- `あり`", "\n- `なし`")
        self.assertIn("`次の一手:` が `決定的な検証` で始まるなら、Step 2（検証）だけ", branch)
        self.assertIn("それ以外なら Step 2（検証）と Step 4（self-review）をもう一度通す", branch)


class DocSyncStepTest(unittest.TestCase):
    """Step 5.5 は読み合わせの後・コミットの前で doc-sync を呼び、Step 8 と issue-maintain が同じ語で二重実行を省く（GitHub issue #365）."""

    MAINTAIN = REPO / "issue-workflow" / "skills" / "issue-maintain"
    DOC_SYNC = REPO / "issue-workflow" / "skills" / "doc-sync" / "SKILL.md"

    def test_step_5_5_sits_between_walkthrough_and_commit(self):
        heads = re.findall(r"(?m)^### Step (\d+(?:\.\d+)?): (\S+)", FLOW.read_text(encoding="utf-8"))
        order = [n for n, _ in heads]
        self.assertIn("5.5", order)
        i = order.index("5.5")
        self.assertEqual((heads[i - 1][1], heads[i + 1][1]), ("読み合わせ（review-guide）", "コミット"))

    def test_step_5_5_calls_doc_sync_with_base_and_branches_on_result(self):
        body = step("文書整合（doc-sync）")
        self.assertIn("`issue-workflow:doc-sync` を `--base", body)
        for value in ("`skipped`", "`clean`", "`findings`"):
            self.assertIn(value, body)

    def test_result_values_exist_in_doc_sync(self):
        skill = self.DOC_SYNC.read_text(encoding="utf-8")
        self.assertIn("DOC_SYNC_RESULT=<clean | findings | skipped>", skill)

    def test_record_word_and_flag_spelling_agree(self):
        """記録語（`doc-sync:`）と引数の綴りがずれると、ガードが黙って二重に回るか不発になる."""
        guards = (self.MAINTAIN / "references" / "detection-guards.md").read_text(encoding="utf-8")
        self.assertIn("`doc-sync: <結果>`", step("Issue 更新"))
        self.assertIn("`doc-sync:` の行が**無い**", guards)
        self.assertIn("`issue-workflow:doc-sync --issue", guards)
        self.assertIn("`--report-only`", self.DOC_SYNC.read_text(encoding="utf-8"))

    def test_doc_sync_fixes_docs_without_approval(self):
        """コードの変更で要る文書の更新は承認を取らずに直す（2026-11-07 決定）。直した件数を呼び出し元が読む."""
        skill = self.DOC_SYNC.read_text(encoding="utf-8")
        phase4 = skill[skill.index("## Phase 4"):]
        self.assertIn("**承認を取らずに** Edit で直す", phase4)
        self.assertIn("DOC_SYNC_FIXED=<直した件数>", phase4)
        self.assertNotIn("適用する番号", skill)
        # 承認を取らないので、repo のスクリプトを変更したばかりの回は確認なしで走らせない
        self.assertIn("回さず、`doc-checks: 未実行（doc-checks.sh 自体が変更に入っている）`", skill)
        for consumer in (step("文書整合（doc-sync）"),
                         (self.MAINTAIN / "references" / "detection-guards.md").read_text(encoding="utf-8")):
            self.assertIn("`DOC_SYNC_FIXED=` が 1 以上", consumer)
        # completed にするときも直すので、report-only で呼ばない
        self.assertNotIn("doc-sync --report-only", (self.MAINTAIN / "references" / "detection-guards.md").read_text(encoding="utf-8"))
        self.assertNotIn("`--report-only` で呼", (self.MAINTAIN / "SKILL.md").read_text(encoding="utf-8"))


class DocSyncOtherCallersTest(unittest.TestCase):
    """軽量フローの外のコミット（feature-dev・git-commit-helper）でも、コミットの前に doc-sync を回す（2026-11-07 決定）."""

    FEATURE_DEV = REPO / "feature-dev" / "skills" / "feature-dev" / "SKILL.md"
    COMMIT = REPO / "dev-workflow" / "skills" / "git-commit-helper" / "SKILL.md"

    def test_feature_dev_runs_doc_sync_before_commit_when_issue_workflow_is_enabled(self):
        text = flow_text(self.FEATURE_DEV)  # 分けた SKILL.md は phase の本文を差し込んで読む（#426）
        phase7 = text[text.index("## Phase 7"):]
        block = phase7[phase7.index("**コミットの前に文書整合を通す**"):phase7.index("   - 2 回目の self-review の後は")]
        self.assertIn('plugin-enabled.sh" issue-workflow` が `1` なら', block)
        self.assertIn("`issue-workflow:doc-sync` を `--base <BASE>`", block)
        self.assertIn("`DOC_SYNC_FIXED=` が 1 以上", block)
        self.assertIn("`doc-sync: <DOC_SYNC_RESULT の値>`", block)
        # コミットの案内（dev-workflow の skill で行う）より前にある
        self.assertLess(phase7.index("**コミットの前に文書整合を通す**"), phase7.index("**コミット・PR は dev-workflow の skill で行う**"))

    def test_git_commit_helper_runs_doc_sync_between_review_offer_and_split(self):
        text = self.COMMIT.read_text(encoding="utf-8")
        i5, i7, i2 = (text.index(h) for h in ("### 1.5 ", "### 1.7 ", "### 2. "))
        self.assertLess(i5, i7)
        self.assertLess(i7, i2)
        block = text[i7:i2]
        self.assertIn("`issue-workflow:doc-sync`", block)
        self.assertIn("使える skill に `issue-workflow:doc-sync` が無い", block)
        # 二重に回さない判定はフロー経由かではなく、このセッションで回した証拠の行で決める（#450）
        skip = block[block.index("**回さない回**"):block.index("それ以外は")]
        self.assertIn("`DOC_SYNC_RESULT=` の行があり、その後にコミットする変更へコード（文書・コメント以外）の変更を足していない", skip)
        self.assertNotIn("から起動された（そのフローがコミットの前に doc-sync を回している）", skip)
        self.assertIn("呼び出し元のフロー（issue-workflow の軽量フロー・feature-dev）から起動されたことは、回さない理由にしない", skip)
        self.assertIn("「doc-sync を飛ばした（理由: <当たった条件>）」と 1 行出す", skip)
        self.assertIn("`DOC_SYNC_FIXED=` が 1 以上", block)

    def test_ci_fix_path_runs_doc_sync_once(self):
        """CI の修正後に Step 8 で回し直すかは、Step 6 で doc-sync が回った証拠の行で決める（DW や版で決め打ちしない / #450）."""
        self.assertIn("Step 6 の git-commit-helper が回せばそれで足り、回らなければ Step 8 で回す", step("文書整合（doc-sync）"))
        s8 = step("Issue 更新")
        self.assertIn("Step 6 で `DOC_SYNC_RESULT=` の行が出ていれば", s8)
        self.assertIn("出ていなければ（`DW=0`・git-commit-helper が回さなかった・古い版）、completed に移す前に", s8)
        self.assertNotIn("修正を入れた回だけ、completed に移す前に", s8)

    def test_doc_sync_reports_the_base_it_used(self):
        """base を省いて呼ばれても、比べた起点を呼び出し元が読める（#463）。早く終わる回も出す."""
        skill = (REPO / "issue-workflow" / "skills" / "doc-sync" / "SKILL.md").read_text(encoding="utf-8")
        phase0 = skill[skill.index("## Phase 0"):skill.index("## Phase 1")]
        for reason in ("no-docs", "no-diff"):
            line = next(l for l in phase0.splitlines() if "`DOC_SYNC_REASON=%s`" % reason in l)
            self.assertIn("`DOC_SYNC_BASE=<base>`", line)
        phase4 = skill[skill.index("## Phase 4"):]
        self.assertIn("DOC_SYNC_BASE=<Phase 0 の base= の値>", phase4)

    def test_git_commit_helper_passes_the_callers_base_to_doc_sync(self):
        """1.7 は呼び出し元の base を --base で渡し、渡せない回は doc-sync が使った base を出す（#463）."""
        text = self.COMMIT.read_text(encoding="utf-8")
        block = text[text.index("### 1.7 "):text.index("### 2. ")]
        call = block[block.index("それ以外は"):]
        self.assertNotIn("`issue-workflow:doc-sync` を引数なしで起動する（base は doc-sync が決める）。応答の最後の行で分岐する", call)
        self.assertIn("`--base <値>` で渡す", call)
        order = next(l for l in call.splitlines() if "探す順:" in l)
        keys = ("1.5 で控えた `base_branch=`", "self-review の応答の `base_branch=`", "呼び出し元のフローが doc-sync に渡した `--base` の値")
        self.assertEqual([order.index(k) for k in keys], sorted(order.index(k) for k in keys))
        self.assertIn("`DOC_SYNC_BASE=` の値を「doc-sync の base: <値>", call)
        # 前回の doc-sync が違う base で見た回は、回さない理由にしない
        skip = block[block.index("**回さない回**"):block.index("それ以外は")]
        self.assertIn("その応答の `DOC_SYNC_BASE=` がそれと違う（行が無い回を含む", skip)
        self.assertIn("`origin/` の有無だけの違いは同じとみなす）なら、回さない理由にしない", skip)

    def test_callers_read_doc_sync_base(self):
        """doc-sync の応答に足した base の行を、軽量フローと feature-dev が読む（#463）."""
        self.assertIn("`DOC_SYNC_BASE=` の値を報告に残す", step("文書整合（doc-sync）"))
        s8 = step("Issue 更新")
        self.assertIn("`DOC_SYNC_BASE=` が Step 4 の `base_branch=` の値と違えば", s8)
        self.assertIn("その結果は使わず", s8)
        self.assertIn("Step 4 に `base_branch=` が無い回は比べず", s8)
        text = flow_text(self.FEATURE_DEV)
        phase7 = text[text.index("## Phase 7"):]
        self.assertIn("`DOC_SYNC_BASE=` の値も次の一手に", phase7)
        guards = (REPO / "issue-workflow" / "skills" / "issue-maintain" / "references" / "detection-guards.md").read_text(encoding="utf-8")
        self.assertIn("その値を `--base <値>` で添える", guards)
        self.assertIn("「doc-sync の base: <`DOC_SYNC_BASE=` の値>」を 1 行載せる", guards)

    def test_callers_do_not_copy_git_commit_helpers_skip_condition(self):
        """1.7 の「回さない回」の条件は呼び出し側に書き写さない（正本が変わると古いまま残る / #462）."""
        text = flow_text(self.FEATURE_DEV)
        phase7 = text[text.index("## Phase 7"):]
        self.assertNotIn("その後にコードの変更を足していなければ doc-sync を回さない", phase7)
        self.assertIn("git-commit-helper の 1.7 が決める", phase7)

    def test_feature_dev_does_not_rely_on_flow_origin_skip(self):
        text = flow_text(self.FEATURE_DEV)
        phase7 = text[text.index("## Phase 7"):]
        self.assertNotIn("呼び出し元のフローから起動されたときに doc-sync を回さない", phase7)
        self.assertIn("ここを通らずにコミットへ進んだ回は git-commit-helper が回す", phase7)



class StepCountTest(unittest.TestCase):
    """「以下 N Step」・見出し・start F7 の「その N Step（…）」がずれない."""

    def test_counts_agree(self):
        flow = FLOW.read_text(encoding="utf-8")
        declared = int(re.search(r"以下 (\d+) Step", flow).group(1))
        headings = [int(n) for n in re.findall(r"(?m)^### Step (\d+):", flow)]
        self.assertEqual(headings, list(range(1, declared + 1)))
        m = re.search(r"その (\d+) Step（([^）]+)）", flow_text(START))
        self.assertIsNotNone(m, "start の F7（skills/start/references/modes/feature-branch.md）に「その N Step（…）」が無い")
        self.assertEqual(int(m.group(1)), declared)
        self.assertEqual(len(m.group(2).split("→")), declared, m.group(2))


class UiVerifyStepTest(unittest.TestCase):
    """Step 3 の動作確認は ui-verify を `--caller` で呼び、`UI_VERIFY_RESULT=` の全値で分岐する（GitHub issue #306）."""

    def test_step3_is_ui_verify_right_after_verification(self):
        names = re.findall(r"(?m)^### Step \d+: (\S+)", FLOW.read_text(encoding="utf-8"))
        self.assertEqual(names[1:4], ["検証", "動作確認", "セルフレビュー"],
                         "動作確認が検証の直後・セルフレビューの前に無い")

    def test_invokes_ui_verify_with_caller(self):
        """`DW=1` なら無条件に呼ぶ。UI に影響するかの判定を呼び出し元に複製しない（拡張子などの条件を挟ませない）."""
        s = step("動作確認")
        dw1 = next((ln for ln in s.splitlines() if ln.startswith("- `DW=1`")), None)
        self.assertIsNotNone(dw1, "動作確認の Step に `DW=1` の分岐が無い")
        self.assertTrue(
            dw1.startswith("- `DW=1`: `Skill` tool で `dev-workflow:ui-verify` を `verify --caller=lightweight-flow` で起動"),
            f"`DW=1` の呼び出しの前に条件が挟まっている: {dw1}")
        self.assertIn("ここに複製しない", s)

    def test_fail_is_left_to_the_user(self):
        """`fail` を報告に残すだけで素通りしない。直すか承知で進むかは利用者が決める."""
        fail = between(step("動作確認"), "- `fail`", "\n  - ")
        self.assertIn("利用者に決めてもらう", fail)
        self.assertIn("Step 2 から", fail, "直す回に検証からやり直していない")

    def test_ui_verify_still_declares_caller(self):
        """同名 command があるので `Skill` で呼ぶと command 本文が返る（#219）。SKILL.md と command の両方の `引数:` を見る.

        `lightweight-flow` の値は SKILL.md の `--caller` を説明する行のどれかにあること（値の綴りがずれると
        ui-verify が呼び出し元を見分けられない）.
        """
        for path in (UI_VERIFY, UI_VERIFY_COMMAND):
            m = re.search(r"引数: ([^\n\"]+)", path.read_text(encoding="utf-8"))
            self.assertIsNotNone(m, f"{path.name} に `引数:` が無い")
            self.assertIn("--caller", m.group(1), f"{path.name} の引数から --caller が消えた")
        caller_lines = [ln for ln in flow_text(UI_VERIFY).splitlines() if "--caller" in ln]
        self.assertTrue([ln for ln in caller_lines if "lightweight-flow" in ln],
                        "ui-verify の --caller の値に lightweight-flow が無い")

    def test_branches_on_every_result_value(self):
        values = ui_verify_result_values()
        self.assertEqual(set(values), {"pass", "fail", "blocked", "skipped"}, values)
        s = step("動作確認")
        for value in values:
            self.assertRegex(s, rf"(?m)^\s+- `{value}`", f"動作確認に {value} の分岐が無い")

    def test_keys_used_are_declared_by_ui_verify(self):
        """呼び出し元が読む `UI_VERIFY_*` のキーは、ui-verify が出すキーに限る（綴りのずれで黙って読み落とさない）."""
        declared = set(re.findall(r"(?m)^\s*(UI_VERIFY_[A-Z]+)=", flow_text(UI_VERIFY)))
        used = set(re.findall(r"(UI_VERIFY_[A-Z]+)=", FLOW.read_text(encoding="utf-8")))
        self.assertTrue(used, "軽量フローが `UI_VERIFY_*` の行を読んでいない")
        self.assertLessEqual(used, declared, f"ui-verify が出さないキーを読んでいる: {used - declared}")

    def test_blocked_without_browser_falls_back_to_manual(self):
        s = step("動作確認")
        blocked = between(s, "- `blocked`", "\n  - ")
        self.assertIn("`UI_VERIFY_BROWSER=none`", blocked)
        self.assertIn("`DW=0` の手動手順", blocked)
        self.assertIn("判定し直さない", blocked, "ui-verify が下した判定を呼び出し元が覆しうる")
        self.assertIn("`UI_VERIFY_RESULT=` の行が出ない", s, "旧版の dev-workflow の扱いが無い")

    def test_unselected_is_not_sent_to_manual_check(self):
        """基盤を選ぶ前に止まった blocked（dev server の起動を断られた等）で、手動確認を頼み直さない."""
        blocked = between(step("動作確認"), "- `blocked`", "\n  - ")
        key = "`UI_VERIFY_BROWSER=unselected`"
        self.assertIn(key, blocked, "基盤を選ぶ前に止まった回の分岐が無い")
        self.assertLess(blocked.index("`UI_VERIFY_BROWSER=none`"), blocked.index(key))
        rest = blocked[blocked.index(key):]
        self.assertIn("頼み直さない", rest)
        self.assertNotIn("手動手順", rest, f"unselected を手動手順に回している: {rest}")

    def test_browser_values_used_are_declared_by_ui_verify(self):
        """呼び出し元が分岐に使う `UI_VERIFY_BROWSER=` の値は、ui-verify が出す値に限る."""
        declared = set(ui_verify_browser_values())
        used = set(re.findall(r"UI_VERIFY_BROWSER=([a-z-]+)", FLOW.read_text(encoding="utf-8")))
        self.assertEqual(used, {"none", "unselected"}, used)
        self.assertLessEqual(used, declared, f"ui-verify が出さない値を読んでいる: {used - declared}")

    def test_ui_file_definition_matches_ui_paths(self):
        """ui-verify を通さずに判断する箇所の「画面のファイル」は ui-paths.sh の式に揃える.

        旧い散文（コンポーネント・スタイル・テンプレート）は hooks/ stores/ 配下の .ts を数えず、
        ui-verify が画面の変更と判定したものを呼び出し元が覆していた.
        """
        flow = FLOW.read_text(encoding="utf-8")
        para = between(step("動作確認"), "ui-verify を通さずに判断する箇所", "\n\n")
        dirs, exts = ui_script_dirs_and_exts()
        self.assertGreater(len(dirs), 5, dirs)
        for d in dirs:
            self.assertIn(f"`{d}/`", para, f"画面の層のディレクトリ {d}/ が定義に無い")
        for e in exts:
            self.assertIn(f"`.{e}`", para, f"拡張子 .{e} が定義に無い")
        self.assertNotIn("コンポーネント・スタイル・テンプレート", flow, "旧い散文の定義が残っている")
        self.assertIn("画面のファイルがあるか", step("動作確認")[step("動作確認").index("- `DW=0`"):])
        self.assertIn("画面のファイル（Step 3 の定義）", report().replace("\n", ""))

    def test_has_fallback_when_dev_workflow_is_disabled(self):
        s = step("動作確認")
        dw0 = s[s.index("- `DW=0`"):]
        self.assertIn("手動確認待ち", dw0)
        self.assertIn("UI_VERIFY_REASON", report(), "skip・blocked の理由を報告に残していない")

    def test_walkthrough_rerun_skips_ui_verify(self):
        branch = between(walkthrough_step(), "- `あり`", "\n- `なし`")
        self.assertIn("Step 3 の動作確認は通らない", branch)
        self.assertIn("Step 5 の読み合わせから戻った回は通らない", step("動作確認"))

    def test_report_flags_ui_changes_after_ui_verify(self):
        """Step 3 の後の修正は動作確認を通らないので、画面のファイルに触れたらその事実を残す.

        Step 4（1 回目の self-review）の修正も Step 3 の後に入る。読み合わせ以降だけに限ると落ちる.
        """
        r = report().replace("\n", "")
        self.assertIn("Step 3 の後の変更は動作確認を通していない", r)
        scope = between(r, "Step 3 の後に入れた変更（", "）")
        for fix in ("Step 4 の self-review・", "・読み合わせ・", "・2 回目の self-review・", "・push の前の見直しでの修正"):
            self.assertIn(fix, scope, f"{fix} が記録の対象に無い")


class MutationLineTest(unittest.TestCase):
    """締めの `変異テスト:` の行で、コミットの前に変異テストを提案するかを決める（GitHub issue #307）.

    値は review-guide-format.md の正本と突き合わせる。承認の取り方（通常のメッセージで聞き、
    `AskUserQuestion` にしない）は feature-dev 側と同じ理由で固定する.
    """

    def proposal(self) -> str:
        return between(walkthrough_step(), "- `提案する`", "\n- `不要`")

    def test_values_match_format(self):
        line = next((ln for ln in format_closing().splitlines() if ln.startswith(MUTATION_KEY)), None)
        self.assertIsNotNone(line, f"review-guide-format.md の締めに `{MUTATION_KEY}` の行が無い")
        for value in MUTATION_VALUES:
            self.assertIn(value, line, f"締めの `{MUTATION_KEY}` の値から {value} が消えた")
        s = walkthrough_step()
        self.assertIn(f"締めの `{MUTATION_KEY}` の行で分岐する", s)
        self.assertRegex(s, r"(?m)^- `提案する`")
        self.assertRegex(s, r"(?m)^- `不要` / `道具なし`")

    def test_runs_only_after_approval(self):
        p = self.proposal()
        self.assertIn("承認の返信が無ければ回さない", p)
        self.assertIn("run_in_background", p)
        self.assertIn("通常のメッセージで聞いて", p)
        mentions = sentences_mentioning(p, "AskUserQuestion")
        self.assertTrue(mentions, "AskUserQuestion にしないことが書かれていない")
        for s in mentions:
            self.assertIn("しない", s, f"変異テストの承認を AskUserQuestion で取っている: {s}")

    def test_comes_after_self_review_branches(self):
        s = walkthrough_step()
        branch = s.index(f"締めの `{MUTATION_KEY}` の行で分岐する")
        self.assertLess(s.index("- `不明"), branch)
        self.assertLess(s.index("締めの行が出ないまま"), branch)

    def test_added_tests_get_verification_not_self_review(self):
        p = self.proposal()
        self.assertIn("Step 2（検証）をもう一度", p)
        self.assertIn("self-review は回し直さない", p)

    def test_reports_four_outcomes(self):
        """結果は 4 区分で書く。exit 0 は、上限・タイムアウトで一部しか回していない回と未計測の回でも返る.

        3 区分（生存 / 未計測 / 判定不能）だと、25 個だけ回して全部殺した回が「生存 0」と報告される.
        """
        p = self.proposal()
        for label in MUTATION_OUTCOMES:
            self.assertRegex(p, rf"(?m)^\s+- `{re.escape(label)}`", f"変異テストの結果に {label} の区分が無い")
        partial = between(p, "- `一部未実行`", "\n    - ")
        self.assertIn("「生存 0」と書かず", partial)
        self.assertIn("実行した数と未実行の数", partial)
        aborted = between(p, "- `判定不能`", "\n  - ")
        self.assertIn("stderr に中断の FATAL", aborted, "途中で止まった exit 1 を判定不能に入れていない")
        self.assertIn("変異が当たったまま", aborted)
        self.assertIn("Step 6 へ進まない", aborted, "変異が残ったツリーのままコミットへ進みうる")
        r = report().replace("\n", "")
        for label in MUTATION_OUTCOMES:
            self.assertIn(f"`{label}`", r, f"報告に {label} の区分が無い")

    def test_quoted_output_exists_in_the_declared_tool(self):
        """区分の手がかりに引く出力の文言は、この repo の宣言が回す mutation-test.py の出力と突き合わせる."""
        p = self.proposal()
        tool = MUTATION_TOOL.read_text(encoding="utf-8")
        for phrase in ("上限で未実行", "タイムアウト", "変異が当たったまま"):
            self.assertIn(f"「{phrase}", p)
            self.assertIn(phrase, tool, f"mutation-test.py の出力から「{phrase}」が消えた")

    def test_tool_output_files_are_kept_out_of_the_commit(self):
        p = self.proposal()
        self.assertIn("`git status --porcelain` の出力を控えてから", p, "回す前の状態を控えていない")
        self.assertIn("回す前と後の `git status --porcelain` を突き合わせ", p)
        self.assertIn("コミットに混ぜない", p)

    def test_summary_is_pinned_to_the_canonical(self):
        """変異テストの分岐は review-guide-format.md「変異テストの提案」の要約。正本が変わったら pin の検査で気づく.

        pin は最初の見出しより前に置く（docs/ssot-pin.md）.
        """
        flow = FLOW.read_text(encoding="utf-8")
        m = MUTATION_PIN.search(flow)
        self.assertIsNotNone(m, "変異テストの提案への SSoT pin が無い")
        self.assertLess(m.start(), re.search(r"(?m)^#+ ", flow).start(), "pin が最初の見出しより後にある")

    def test_not_needed_does_not_ask(self):
        s = walkthrough_step()
        not_needed = between(s, "- `不要` / `道具なし`", "\n- ")
        self.assertIn("聞かずに", not_needed)
        absent = s[s.index("- 行が無い"):]
        self.assertIn("何もしない", absent)
        self.assertIn("変異テスト", report(), "変異テストを回さなかった理由を報告に残していない")


class PreImplementationStopSkipTest(unittest.TestCase):
    """Step 1 の停止点は、現行世代の Opus かつ effort medium の回は止まらない（GitHub issue #588）.

    lightweight-flow.md は Read で読むので、本文の effort の変数は展開されない。effort は Bash で取る。
    止まらない回も変更方針と従う規約の行は残す（利用者がずれに気づく手がかり / #340）。
    """

    def step1(self) -> str:
        # 折り返し位置に依存しないよう改行を潰して比べる（同じファイルの report() と同じ流儀）
        text = flow_text(FLOW)
        i = text.index("### Step 1")
        return text[i:text.index("### Step 2", i)].replace("\n", "")

    def test_skip_condition_is_current_opus_and_medium(self):
        skip = self.step1()[self.step1().index("**止まらない回**"):]
        self.assertIn("**現行世代の Opus（またはそれより上位）**", skip)
        self.assertIn("effort が `medium` なら、止まらずに進む", skip)
        self.assertIn("`printenv CLAUDE_EFFORT`", skip)
        # 変数展開に頼る書き方を戻さない（Read で読むファイルでは展開されず、常に止まらないか常に止まる）
        self.assertNotIn("${CLAUDE_EFFORT}", self.step1())
        self.assertIn("前の世代の Opus・Opus 以外のモデル・effort が `medium` 以外か空のときは、上のとおり止まる", skip)

    def test_skip_keeps_plan_and_conventions_lines(self):
        skip = self.step1()[self.step1().index("**止まらない回**"):]
        self.assertIn("変更方針と従う規約の 2 行は上のとおり出し", skip)
        self.assertIn("モデル切り替えの案内は添えずに、そのまま実装に入る", skip)
        # 返信の来ない回も、進め方の変更の記録と実装の入り方が読めること
        self.assertIn("返信で（止まらずに進んだ回は実装の途中か後に）進め方を変えるよう言われたら", self.step1())
        self.assertIn("返信を受けたら（止まらない回はそのまま）", self.step1())
        self.assertIn("止まらない回は実装の途中か後に受ける", self.step1())
        self.assertIn("（下の「止まらない回」と、「調査の回」の調べ始めを除く）", self.step1())


if __name__ == "__main__":
    unittest.main()

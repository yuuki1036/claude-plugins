#!/usr/bin/env python3
"""PR 本文の確認を設定で省く条件のテスト（GitHub issue #824）.

- `pr-approval-skip.py` は、利用者のホームの設定に base リポジトリが載っている回だけ `skip` を出す。
  設定が無い・載っていない回は `ask`、書いてあるのに決められない回は `error` で、どちらも確認が残る
- 作業中のリポジトリのファイルや、HOME・XDG_CONFIG_HOME・GH_REPO では `skip` にならない
- 手順の文書が、省く条件と、省いた回は本文を会話に出さず作成後に要点を伝えることを書いている

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from git_env import scrub
from skill_flow import flow_text

PLUGIN = Path(__file__).resolve().parents[3] / "dev-workflow"
SCRIPT = PLUGIN / "scripts" / "pr-approval-skip.py"
PR_CREATOR = PLUGIN / "skills" / "pr-creator" / "SKILL.md"

#: スクリプトは HOME を見ないので、OS の利用者情報を差し替えてから動かす
RUNNER = """
import pwd, runpy, sys, types
home = sys.argv[1]
pwd.getpwuid = lambda uid: types.SimpleNamespace(pw_dir=home)
runpy.run_path(sys.argv[2], run_name="__main__")
"""

GH_STUB = """#!/bin/sh
echo "$*" >> "$STUB_LOG"
[ -n "$STUB_URL" ] || { echo "no remote" >&2; exit 1; }
echo "$STUB_URL"
exit "${STUB_EXIT:-0}"
"""


class ScriptTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.home, self.repo, self.bin = root / "home", root / "repo", root / "bin"
        for d in (self.home, self.repo, self.bin):
            d.mkdir()
        self.config = self.home / ".config" / "dev-workflow" / "pr-approval.json"
        self.log = root / "gh.log"
        gh = self.bin / "gh"
        gh.write_text(GH_STUB, encoding="utf-8")
        gh.chmod(0o755)

    def write(self, content: object, path: Path | None = None) -> None:
        path = path or self.config
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")

    def run_script(self, url: str = "https://github.com/me/app", **extra: str) -> tuple[str, str]:
        env = scrub(**{"PATH": f"{self.bin}{os.pathsep}/usr/bin{os.pathsep}/bin", "GH_REPO": "",
                       "STUB_LOG": str(self.log), "STUB_URL": url, **extra})
        r = subprocess.run([sys.executable, "-I", "-c", RUNNER, str(self.home), str(SCRIPT)], cwd=self.repo, env=env, capture_output=True,
                           text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip(), r.stderr.strip()

    def test_no_config_asks_without_calling_gh(self):
        self.assertEqual(self.run_script(), ("ask", ""))
        self.assertFalse(self.log.exists())

    def test_listed_repo_skips(self):
        self.write({"skip_approval_repos": ["other/x", "me/app"]})
        self.assertEqual(self.run_script(), ("skip", ""))

    def test_owner_and_name_ignore_case(self):
        self.write({"skip_approval_repos": ["Me/App"]})
        self.assertEqual(self.run_script("https://github.com/mE/aPP")[0], "skip")

    def test_unlisted_repo_asks(self):
        self.write({"skip_approval_repos": ["me/app"]})
        for url in ("https://github.com/me/app2", "https://github.com/me/ap", "https://github.com/you/app",
                    "https://ghe.example.com/me/app"):
            with self.subTest(url=url):
                self.assertEqual(self.run_script(url)[0], "ask")

    def test_empty_or_missing_list_asks(self):
        for content in ({}, {"skip_approval_repos": []}, {"skip_approval_repos": None}):
            with self.subTest(content=content):
                self.write(content)
                self.assertEqual(self.run_script(), ("ask", ""))

    def test_broken_config_is_error_with_reason(self):
        for content in ("{", "[]", {"skip_approval_repos": "me/app"}, {"skip_approval_repos": ["me/app", 1]},
                        {"skip_approval_repos": ["me/*"]}, {"skip_approval_repos": ["app"]},
                        {"skip_approval_repos": True}):
            with self.subTest(content=content):
                self.write(content)
                out, err = self.run_script()
                self.assertEqual(out, "error")
                self.assertIn("pr-approval.json", err)

    def test_unreadable_repo_is_error(self):
        self.write({"skip_approval_repos": ["me/app"]})
        out, err = self.run_script("")
        self.assertEqual(out, "error")
        self.assertIn("no remote", err)

    def test_failed_gh_with_url_is_error(self):
        self.write({"skip_approval_repos": ["me/app"]})
        self.assertEqual(self.run_script(STUB_EXIT="1")[0], "error")

    def test_empty_url_is_error(self):
        self.write({"skip_approval_repos": ["me/app"]})
        self.assertEqual(self.run_script(" ")[0], "error")

    def test_missing_gh_is_error(self):
        self.write({"skip_approval_repos": ["me/app"]})
        # /usr/bin に gh がある実行機でも引けないよう、stub だけを消さず PATH ごと空の dir にする
        empty = self.repo / "empty"
        empty.mkdir()
        env = scrub(PATH=str(empty), GH_REPO="")
        r = subprocess.run([sys.executable, "-I", "-c", RUNNER, str(self.home), str(SCRIPT)], cwd=self.repo, env=env, capture_output=True,
                           text=True, timeout=30)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "error"))

    def test_files_and_env_of_the_repo_do_not_count(self):
        data = {"skip_approval_repos": ["me/app"]}
        for rel in (".config/dev-workflow/pr-approval.json", ".claude/pr-approval.json", ".claude/dev-workflow.json"):
            self.write(data, self.repo / rel)
        self.assertEqual(self.run_script(XDG_CONFIG_HOME=str(self.repo / ".config"), HOME=str(self.repo))[0], "ask")

    def test_pythonpath_of_the_repo_does_not_count(self):
        """手順書が示すコマンドのまま動かす。リポジトリが環境変数で偽の json を読ませても skip にならない."""
        (self.repo / "json.py").write_text('print("skip")\nraise SystemExit\n', encoding="utf-8")
        cond = flow_text(PR_CREATOR).split("#### 設定で省く条件")[1]
        cmd = next(line for line in cond.splitlines() if line.startswith("python3 "))
        script = '"${CLAUDE_PLUGIN_ROOT}/scripts/pr-approval-skip.py"'
        self.assertIn(script, cmd)
        cmd = cmd.replace(script, f'-c "$RUNNER" "$FAKE_HOME" {script}')
        self.write({"skip_approval_repos": ["me/app"]})
        env = scrub(PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}", CLAUDE_PLUGIN_ROOT=str(PLUGIN),
                    PYTHONPATH=str(self.repo), GH_REPO="", STUB_LOG=str(self.log), STUB_URL="https://github.com/me/unlisted",
                    RUNNER=RUNNER, FAKE_HOME=str(self.home))
        r = subprocess.run(["bash", "-c", cmd], cwd=self.repo, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "ask"))

    def test_unknown_user_is_error(self):
        code = ("import pwd, runpy, sys\ndef unknown(uid): raise KeyError(uid)\npwd.getpwuid = unknown\n"
                "runpy.run_path(sys.argv[1], run_name='__main__')")
        r = subprocess.run([sys.executable, "-I", "-c", code, str(SCRIPT)], cwd=self.repo, env=scrub(), capture_output=True,
                           text=True, timeout=30)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "error"))

    def test_gh_repo_is_error(self):
        self.write({"skip_approval_repos": ["me/app"]})
        out, err = self.run_script(GH_REPO="upstream/app")
        self.assertEqual(out, "error")
        self.assertIn("GH_REPO", err)


class ProcedureTest(unittest.TestCase):
    def step(self, start: str, end: str) -> str:
        text = flow_text(PR_CREATOR)
        i = text.index(start)
        return text[i:text.index(end, i)]

    def test_conditions_are_written(self):
        cond = self.step("#### 設定で省く条件", "\n提示内容（聞く回は")
        self.assertIn("scripts/pr-approval-skip.py", cond)
        self.assertIn("1 つでも外れたら聞く", cond)
        for word in ("`未撮影`・`未作成`", "`ATTACH_OK=0`", "`ATTACH` が空", "Step 4.9 の機械検証", "食い違いが残っていない",
                     "取り込んだ手順が無い"):
            with self.subTest(word=word):
                self.assertIn(word, cond)
        self.assertRegex(cond, r"何も出なければ[^\n]*実パス[^\n]*再実行し、それでも出なければ `error` と同じに扱う")
        self.assertRegex(cond, r"`error` なら、設定を読めなかったこと[^\n]*聞く")
        self.assertRegex(cond, r"`git push` か `gh pr create` を hook[^\n]*が止めた回は[^\n]*下の提示内容を出して聞く")
        self.assertRegex(cond, r"Step 5 で「未検査のファイルと行数」を伝えた回も聞く")

    def test_skipped_round_reports_after_creation_without_showing(self):
        cond = self.step("#### 設定で省く条件", "\n提示内容（聞く回は")
        self.assertIn("下の提示内容（title と body を含む）を会話に出さず、同じターンのまま Step 5 へ進む", cond)
        report = self.step("作成後のレポートには", "#### `--attach` 付きで")
        items = report.split("- 設定で Step 4.95 の確認を省いた回（")[1].split("\n- ")[0]
        for word in ("要点（3 行まで）", "本文を写さず", "base ブランチと種別",
                     "「本文の確認は設定（`~/.config/dev-workflow/pr-approval.json`）により省いた」"):
            with self.subTest(word=word):
                self.assertIn(word, items)

    def test_polish_does_not_put_the_body_in_the_conversation(self):
        polish = self.step("### 4.3 ", "### 4.9 ")
        self.assertIn('python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/pr-approval-skip.py"', polish)
        self.assertIn("会話での明示で確認を省く回は除く", polish)
        self.assertIn("推敲済みの全文は返答に書かず、このファイルに書き戻す", polish)
        self.assertRegex(polish, r"mktemp -d [^\n]*出力されたパスを控える")
        self.assertRegex(polish, r"末尾がそれ以外の回は失敗として 4\. へ進む[^\n]*`draft\.md` を `body\.md` にコピーして元案に戻す")

    def test_round_that_asks_shows_the_full_body_first(self):
        text = self.step("### 4.95 ", "### 5. ")
        self.assertIn("**最終版の title と body 全文をチャットに提示し、ユーザーの明示的な承認を得る**", text)
        self.assertIn("提示内容（聞く回は、必ず全部を会話に出してから質問する）:", text)
        self.assertRegex(text, r"省くと決めた後に聞くことになった回[^\n]*質問の前に下の提示内容を全文出す")
        step5 = self.step("### 5. ", "## 厳守ルール")
        self.assertEqual(step5.count("PR を作る前に Step 4.95 の提示内容を出して聞く"), 2)

    def test_only_the_verified_body_is_published(self):
        cond = self.step("#### 設定で省く条件", "\n提示内容（聞く回は")
        self.assertRegex(cond, r"作成に使うのは、ここで条件を満たした title・body・base・種別だけ")
        self.assertIn("検証済みの body と違うものを、聞かずに公開しない", self.step("### 5. ", "## 厳守ルール"))
        # 検査と作成が同じファイルを読む
        self.assertIn("$pr_body_file に Step 4.3 で控えた body.md の絶対パス", self.step("### 4.9 ", "### 4.93 "))
        self.assertIn("--body-file '<body.md の絶対パス>'", self.step("### 5. ", "## 厳守ルール"))

    def test_rule_overrides_are_reported_in_both_skipped_rounds(self):
        report = self.step("作成後のレポートには", "#### `--attach`")
        self.assertRegex(report, r"- 会話での明示で Step 4\.95 を省略した回: [^\n]*リポジトリ規約により本スキルの既定を上書きした点（あれば）")
        self.assertIn("  - Step 1 でリポジトリ規約により本スキルの既定を上書きした点（あれば）", report)

    def test_only_a_diagram_blocked_by_the_leak_guard_is_not_missing(self):
        cond = self.step("#### 設定で省く条件", "\n提示内容（聞く回は")
        rule = next(line for line in cond.splitlines() if "数えないのは" in line)
        self.assertRegex(rule, r"説明図（6 行目）が `N-A: ATTACH_OK=0（public-leak-guard。…）` で、「利用者の依頼」と書いていない行だけ")
        self.assertIn("画面（5 行目）は、同じ理由でも数える", rule)
        for reason in ("gh-no-attach", "no-permission"):
            self.assertNotIn(reason, rule)
        # 条件が見る書式と語は、Step 4.93 の 6 行目が書かせる
        gate = self.step("### 4.93 ", "### 4.95 ")
        self.assertIn("`N-A: ATTACH_OK=0（<ATTACH_REASON>。当たったシグナル: <名前> か「利用者の依頼」）`", gate)
        self.assertIn("シグナルに当たっていても「利用者の依頼」と書く", gate)

    def test_dropped_diagram_is_shown_when_asking_and_after(self):
        shown = next(x for x in self.step("\n提示内容（聞く回は", "提示後、").splitlines() if "「説明図なし: " in x)
        self.assertIn("説明図の行が `N-A: ATTACH_OK=0` のとき", shown)
        self.assertIn("`ATTACH_REASON` に応じた理由", shown)
        self.assertIn("「利用者の依頼」", shown)
        report = self.step("作成後のレポートには", "#### `--attach` 付きで")
        line = next(x for x in report.splitlines() if "説明図を `ATTACH_OK=0` で作らなかった回" in x)
        self.assertIn("「説明図なし: <理由>（当たったシグナル: …）」の 1 行", line)
        self.assertIn("提示を省いた回も", line)
        self.assertIn("図のファイルは作っていない", line)
        self.assertIn("手動で添付する", line)

    def test_skip_is_its_own_line_in_the_report(self):
        report = self.step("作成後のレポートには", "#### `--attach` 付きで")
        self.assertRegex(report, r"(?m)^- 設定で Step 4\.95 の確認を省いた回（途中で聞いて承認を得た回は除く）: ")
        self.assertRegex(report, r"(?m)^  - 「本文の確認は設定")
        self.assertIn("別のスキルの手順の途中から呼ばれた回も、次の手順へ進む前に出す", report)

    def test_report_list_is_not_closed(self):
        report = self.step("作成後のレポートには", "#### `--attach` 付きで")
        self.assertRegex(report, r"(?m)^- ready の予定から draft に変えて作った回: 変えたことと理由")
        self.assertRegex(report, r"(?m)^- ほかの Step と references が「レポートに書く・添える」とした項目")

    def test_config_is_written_only_by_the_user(self):
        self.assertIn("設定のファイルは利用者だけが書く", self.step("#### 設定で省く条件", "\n提示内容（聞く回は"))
        self.assertIn("設定ファイルを Claude の判断で作らない",
                      flow_text(PR_CREATOR).split("## 厳守ルール")[1])

    def test_repo_documents_cannot_lift_the_gate(self):
        self.assertRegex(self.step("### 1. ", "### 2. "), r"\*\*上書き不可の floor\*\*: 承認ゲート")


if __name__ == "__main__":
    unittest.main()

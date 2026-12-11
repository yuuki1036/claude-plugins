#!/usr/bin/env python3
"""code-review の detect-external-ids.sh を CLI 境界越しに叩く.

git 外の参照 ID（Linear ID / Linear URL）を diff の追加コメントから拾う検出器。
除去は comment-polish skill が人間承認で行うので、ここでは**検出の正確さ**を測る:

- 追加されたコメント行の Linear ID / URL を拾う（exit 1 + JSON Lines）
- コメントでないコード行の ID 様文字列は拾わない
- `Refs/Closes/Fixes` 行は除外する
- GitHub #N は既定で拾わず `--github` でのみ拾う（本 repo 実測で 100% 偽陽性だった型）
- 検出 0 件は exit 0

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from git_env import scrub

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "code-review" / "scripts" / "detect-external-ids.sh"


class DetectExternalIdsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self._git("init", "-q")
        self._git("config", "user.email", "t@example.com")
        self._git("config", "user.name", "t")

    def _git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], cwd=str(self.root),
                              capture_output=True, text=True, env=scrub())

    def _stage(self, filename: str, body: str) -> None:
        (self.root / filename).write_text(body)
        self._git("add", filename)

    def _run(self, *args: str) -> tuple[int, list[dict]]:
        res = subprocess.run(["bash", str(SCRIPT), "--staged", *args],
                             cwd=str(self.root), capture_output=True, text=True,
                             env=scrub(), timeout=30)
        rows = [json.loads(l) for l in res.stdout.splitlines() if l.strip()]
        return res.returncode, rows

    def test_detects_linear_id_in_comment(self):
        self._stage("f.ts", "// ABC-123 対応で追加\nconst x = 1;\n")
        rc, rows = self._run()
        self.assertEqual(rc, 1)
        self.assertTrue(any(r["match"] == "ABC-123" for r in rows))

    def test_detects_linear_url(self):
        self._stage("f.ts", "// https://linear.app/acme/issue/DEF-9 参照\n")
        rc, rows = self._run()
        self.assertEqual(rc, 1)
        self.assertTrue(any(r["match"].startswith("https://linear.app/") for r in rows))

    def test_ignores_id_in_non_comment_code(self):
        self._stage("f.ts", 'const u = "ABC-123";\n')
        rc, rows = self._run()
        self.assertEqual(rc, 0)
        self.assertEqual(rows, [])

    def test_excludes_refs_closes_fixes_lines(self):
        self._stage("f.ts", "// Refs ABC-999 正当な参照\n// Closes XYZ-1\n")
        rc, rows = self._run()
        self.assertEqual(rc, 0)

    def test_github_ref_off_by_default(self):
        self._stage("f.ts", "// 関連 #789 の残骸\n")
        rc, rows = self._run()
        self.assertEqual(rc, 0)  # 既定では拾わない

    def test_github_ref_opt_in(self):
        self._stage("f.ts", "// 関連 #789 の残骸\n")
        rc, rows = self._run("--github")
        self.assertEqual(rc, 1)
        self.assertTrue(any(r["match"] == "#789" for r in rows))

    def test_standard_tokens_are_not_false_positives(self):
        # UTF-8 / SHA-256 / ISO-8601 は LINEAR_ID の形に一致するが Linear ID ではない。
        # コメントに頻出するので拾わないこと（hook の誤発火を防ぐ）。
        self._stage("f.ts", "// UTF-8 の BOM を除去\n# SHA-256 で比較\n// ISO-8601 の日付\n")
        rc, rows = self._run()
        self.assertEqual(rc, 0, rows)
        self.assertEqual(rows, [])

    def test_real_linear_id_still_detected_among_standard_tokens(self):
        self._stage("f.ts", "// UTF-8 だが ABC-123 は拾う\n")
        rc, rows = self._run()
        self.assertEqual(rc, 1)
        self.assertEqual([r["match"] for r in rows], ["ABC-123"])

    def test_empty_diff_exit_zero(self):
        rc, rows = self._run()
        self.assertEqual(rc, 0)
        self.assertEqual(rows, [])

    def test_base_falls_back_to_main_when_no_origin_head(self):
        """base 未指定・origin/HEAD 不在のとき BASE を main に解決して diff を取る.

        `[ -z "$BASE" ] && { ... BASE=main || BASE=master; }` の `&&` が死ぬと BASE が空の
        まま `git diff ...HEAD` になり、main から分岐した追加コメントの ID を拾えなくなる。
        --staged を付けずに呼び、main より ahead のコメントが検出されることを測る。
        """
        # main 上に ID を含まない初期コミット
        (self.root / "f.ts").write_text("const x = 1;\n")
        self._git("add", "f.ts")
        self._git("commit", "-q", "-m", "init")
        self._git("branch", "-M", "main")
        # feat ブランチで Linear ID コメントを追加（main より ahead。origin/HEAD は張らない）
        self._git("checkout", "-q", "-b", "feat")
        (self.root / "f.ts").write_text("// ABC-123 対応\nconst x = 1;\n")
        self._git("add", "f.ts")
        self._git("commit", "-q", "-m", "feat")
        res = subprocess.run(["bash", str(SCRIPT)],  # --staged なし・base 引数なし
                             cwd=str(self.root), capture_output=True, text=True,
                             env=scrub(), timeout=30)
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("ABC-123", res.stdout)

    def test_markdown_bold_off_by_default(self):
        # commit 前 hook は --markdown を付けない。付けない限り太字は拾わない
        self._stage("f.ts", "// **重要**: 先に閉じる\n")
        rc, rows = self._run()
        self.assertEqual(rc, 0, rows)

    def test_markdown_bold_detected_with_flag(self):
        self._stage("f.ts", "// **重要**: 先に閉じる\n# を**必ず**通す\n")
        rc, rows = self._run("--markdown")
        self.assertEqual(rc, 1)
        self.assertEqual([(r["line"], r["match"], r["kind"]) for r in rows],
                         [(1, "**重要**", "markdown"), (2, "**必ず**", "markdown")])

    def test_markdown_match_is_readable_in_raw_stdout(self):
        # comment-polish は JSON を読み戻さず生の stdout を読む。json.loads では \\uXXXX も
        # 元に戻るので、ensure_ascii=True への退行は生の出力でしか見えない
        self._stage("f.ts", "// **重要**: 先に閉じる\n")
        res = subprocess.run(["bash", str(SCRIPT), "--staged", "--markdown"],
                             cwd=str(self.root), capture_output=True, text=True,
                             env=scrub(), timeout=30)
        self.assertIn("**重要**", res.stdout)

    def test_id_rows_carry_kind_id(self):
        self._stage("f.ts", "// ABC-123 と **強調**\n")
        rc, rows = self._run("--markdown")
        self.assertEqual(rc, 1)
        self.assertEqual(sorted((r["kind"], r["match"]) for r in rows),
                         [("id", "ABC-123"), ("markdown", "**強調**")])

    def test_markdown_bold_not_confused_with_code(self):
        # JSDoc の開閉 / 指数演算子 / **kwargs / 空白で囲まれた ** は装飾ではない
        body = (
            "/** JSDoc の説明 */\n"
            "/**\n"
            " * 本文\n"
            " */\n"
            "const p = a ** b; // 累乗\n"
            "const q = 2**3**4; // 累乗の連鎖\n"
            "# def f(**kwargs): 可変長\n"
            "// 片側だけ ** のコメント\n"
        )
        self._stage("f.ts", body)
        rc, rows = self._run("--markdown")
        self.assertEqual(rc, 0, rows)

    def test_markdown_bold_in_non_comment_code_ignored(self):
        self._stage("f.ts", 'const s = "**bold**";\n')
        rc, rows = self._run("--markdown")
        self.assertEqual(rc, 0, rows)

    def test_markdown_files_are_excluded(self):
        # md では太字は正当な記法。`# 見出し` がコメント判定に掛かっても拾わない
        self._stage("README.md", "# 見出し **太字**\n")
        rc, rows = self._run("--markdown")
        self.assertEqual(rc, 0, rows)

    def test_markdown_bold_detected_on_safe_ref_line(self):
        # Refs 行の除外は ID 用。装飾は同じ行でも拾う
        self._stage("f.ts", "// Refs ABC-1 **注意**\n")
        rc, rows = self._run("--markdown")
        self.assertEqual(rc, 1)
        self.assertEqual([(r["kind"], r["match"]) for r in rows], [("markdown", "**注意**")])

    def test_removed_comment_line_is_not_flagged(self):
        """削除行（先頭 -）の Linear ID は拾わない（追加行のみ対象）.

        `line.startswith("+") and not line.startswith("+++")` の `and` が `or` に倒れると
        削除行・コンテキスト行まで走査され、消したコメントの ID を誤検出する。
        一度コミットしてからコメント行を削除し、その削除 diff を拾わないことを測る。
        """
        self._stage("f.ts", "// ABC-123 対応\nconst x = 1;\n")
        self._git("commit", "-q", "-m", "init")
        (self.root / "f.ts").write_text("const x = 1;\n")  # コメント行を削除
        self._git("add", "f.ts")
        rc, rows = self._run()
        self.assertEqual(rc, 0, rows)  # 削除された `// ABC-123` は検出対象外
        self.assertEqual(rows, [])

    def _commit(self, filename: str, body: str) -> str:
        self._stage(filename, body)
        self._git("commit", "-q", "-m", filename)
        return self._git("rev-parse", "HEAD").stdout.strip()

    def _run_base(self, base: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(SCRIPT), base], cwd=str(self.root),
                              capture_output=True, text=True, env=scrub(), timeout=30)

    def test_stale_local_base_does_not_flag_others_comments(self):
        """ローカルの main が origin/main より遅れていても、他で取り込まれたコメントを拾わない（#253）.

        `main...HEAD` はローカルの main との分岐点から取るので、origin/main から切ったブランチでは
        他で取り込まれた変更のコメントの ID まで検出していた。
        """
        init = self._commit("f.ts", "const x = 1;\n")
        self._git("branch", "-M", "main")
        self._git("checkout", "-q", "-b", "tmp")
        others = self._commit("others.ts", "// OTH-1 他で取り込まれた変更\n")
        self._git("update-ref", "refs/remotes/origin/main", others)
        self._git("checkout", "-q", "-b", "feat")
        self._commit("mine.ts", "// ABC-123 自分の変更\n")
        self._git("branch", "-f", "main", init)
        res = self._run_base("main")
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertEqual([json.loads(l)["match"] for l in res.stdout.splitlines() if l.strip()],
                         ["ABC-123"])

    def _feature_branch_with_commit(self) -> None:
        """main に初期コミット、feat にコミット済みのコメントを 1 つ持つ状態を作る."""
        self._commit("f.ts", "const x = 1;\n")
        self._git("branch", "-M", "main")
        self._git("checkout", "-q", "-b", "feat")
        self._commit("committed.ts", "// ABC-1 コミット済み\n")

    def test_reads_uncommitted_changes_without_staged(self):
        """--staged が無ければ、コミット済みに加えてステージ済み・未ステージの変更のコメントも拾う（#670）.

        `<base>..HEAD` だけを読んでいた旧版は、コミットを Phase 7 の後に回す feature-dev の Phase 6.7 で
        その run のコメントを 1 件も拾えなかった。
        """
        self._feature_branch_with_commit()
        self._stage("staged.ts", "// ABC-2 ステージ済み\n")
        (self.root / "f.ts").write_text("// ABC-3 未ステージ\nconst x = 1;\n")
        res = self._run_base("main")
        self.assertEqual(res.returncode, 1, res.stderr)
        rows = [json.loads(l) for l in res.stdout.splitlines() if l.strip()]
        self.assertEqual(sorted(r["match"] for r in rows), ["ABC-1", "ABC-2", "ABC-3"])

    def test_unstaged_only_change_is_detected(self):
        """コミットが base と同じでも、未ステージの変更だけで検出する（exit 1）."""
        self._commit("f.ts", "const x = 1;\n")
        self._git("branch", "-M", "main")
        (self.root / "f.ts").write_text("const x = 1;\n// ABC-9 足したコメント\n")
        res = self._run_base("main")
        self.assertEqual(res.returncode, 1, res.stderr)
        rows = [json.loads(l) for l in res.stdout.splitlines() if l.strip()]
        # 行番号は作業ツリーのファイルの行（comment-polish が Edit で当てる先）
        self.assertEqual([(r["file"], r["line"], r["match"]) for r in rows], [("f.ts", 2, "ABC-9")])

    def test_untracked_file_is_not_read(self):
        """新しく作った未追跡のファイルは読まない（self-review と同じ範囲 / #670）."""
        self._feature_branch_with_commit()
        (self.root / "new.ts").write_text("// ABC-5 未追跡\n")
        res = self._run_base("main")
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertEqual([json.loads(l)["match"] for l in res.stdout.splitlines() if l.strip()], ["ABC-1"])

    def test_staged_flag_still_ignores_unstaged_changes(self):
        """--staged はステージ済みだけを読む（commit 前 hook の external-id-reminder.sh が頼る契約）."""
        self._feature_branch_with_commit()
        self._stage("staged.ts", "// ABC-2 ステージ済み\n")
        (self.root / "f.ts").write_text("// ABC-3 未ステージ\nconst x = 1;\n")
        rc, rows = self._run()
        self.assertEqual(rc, 1)
        self.assertEqual([r["match"] for r in rows], ["ABC-2"])

    def test_comment_polish_reads_the_same_range(self):
        """comment-polish の手順 1 も作業ツリーと比べる（`..HEAD` に戻すと未コミットのコメントが消える / #670）."""
        text = (REPO / "code-review" / "skills" / "comment-polish" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("`git diff <diff_base>` を取り", text)
        self.assertNotIn("`git diff <diff_base>..HEAD`", text)

    def test_unresolvable_base_is_undeterminable(self):
        """解決できない base は exit 2（判定不能）。旧版は git の 128 が pipefail でそのまま返っていた（契約の外）."""
        self._commit("f.ts", "// ABC-123 対応\n")
        res = self._run_base("no-such-ref")
        self.assertEqual(res.returncode, 2)
        self.assertIn("base ref を解決できない", res.stderr)


if __name__ == "__main__":
    unittest.main()

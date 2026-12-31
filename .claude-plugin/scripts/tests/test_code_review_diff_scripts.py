#!/usr/bin/env python3
"""`diff-slice.sh` / `triage-signals.sh` の回帰テスト（GitHub issue #138）.

**なぜこの 2 本を先にやるか**: どちらも壊れても**出力が出る**種類の欠陥を持つ。

- `diff-slice.sh` は「レビュー対象の切り出し」。取りこぼすと**レビューしていない差分が
  「レビュー済み」になる**。空出力 + exit 0 を避ける設計（exit 3）は入っているが、
  **`--list` と切り出し本体が別実装**なので両者が食い違うと誰も気づけない。
- `triage-signals.sh` は起動の判定・観点・規模の帯の入力。誤ると起動する係と計測の層別が狂う。
  `size_tier` の帯境界は triage-guide.md `### 6.2` の複製なので**両側から測る**
  （片側だけだと `>` / `>=` の取り違えが素通りする）。

方針: 実際の git リポジトリ + 実際の diff を通す（awk の分岐は入力の形に強く依存するため、
合成の断片だけでは「本物の git 出力」との乖離を検出できない）。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from git_env import scrub
from skill_flow import flow_text
from test_code_review_scripts import PLUGIN, ScriptTestBase

SLICE = PLUGIN / "scripts" / "diff-slice.sh"
TRIAGE = PLUGIN / "scripts" / "triage-signals.sh"
GUIDE = PLUGIN / "references" / "triage-guide.md"


class DiffScriptTestBase(ScriptTestBase):
    """git 操作と出力パースのヘルパ."""

    def write(self, rel: str, body: str) -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
        return p

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True,
                              env=self._env())

    def add(self) -> None:
        self.git("add", "-A")

    def run_in(self, script: Path, *args: str, cwd: Path | None = None,
               env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        """`cwd` を差し替えられる runner（起動 dir 依存の検出に使う）."""
        return subprocess.run(["bash", str(script), *args], cwd=str(cwd or self.root),
                              capture_output=True, text=True, env=env or self._env(), timeout=60)

    @staticmethod
    def section(out: str, name: str) -> list[str]:
        """`## <name>` セクションの中身（次の `## ` 見出しまで）を行のリストで返す."""
        lines = out.splitlines()
        try:
            start = lines.index(name)
        except ValueError:
            return []
        body = []
        for line in lines[start + 1:]:
            if line.startswith("## "):
                break
            body.append(line)
        return body

    @staticmethod
    def without_tree(text: str) -> str:
        """size ファイルから `reviewed_tree=` / `reviewed_scope=` / `since_tree=` の行を除く（tree の ID は repo ごとに違うので、別のテストで見る / #429・#574・#643）."""
        return "".join(l for l in text.splitlines(keepends=True)
                       if not l.startswith(("reviewed_tree=", "reviewed_scope=", "since_tree=")))

    def kv(self, out: str, name: str) -> dict[str, str]:
        pairs = {}
        for line in self.section(out, name):
            if "=" in line:
                k, _, v = line.partition("=")
                pairs[k] = v
        return pairs


DIFF_HEADER = "diff --git a/{p} b/{p}\nindex 1111111..2222222 100644\n--- a/{p}\n+++ b/{p}\n"


def block(path: str, *added: str) -> str:
    """1 ファイルぶんの diff ブロック（本物の git 出力と同じ並び）."""
    body = "".join("+%s\n" % a for a in added)
    return DIFF_HEADER.format(p=path) + "@@ -1,1 +1,%d @@\n keep\n%s" % (len(added) + 1, body)


class DiffSliceListTest(DiffScriptTestBase):
    """`--list` は「diff に含まれるファイル一覧」の正本として使われる.

    `triage-signals.sh` の `## files` は 80 件で打ち切り、全件が要るときは `--list` を使えと
    案内している（＝ここが欠けると **capped の先が誰にも見えない**）。
    """

    def list_paths(self, diff_text: str) -> list[str]:
        d = self.write("d.diff", diff_text)
        res = self.run_in(SLICE, str(d), "--list")
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.splitlines()

    def test_lists_every_changed_path(self):
        out = self.list_paths(block("src/a.ts", "x") + block("docs/b.md", "y"))
        self.assertEqual(out, ["src/a.ts", "docs/b.md"])

    def test_lists_new_and_deleted_files(self):
        diff = ("diff --git a/new.ts b/new.ts\nnew file mode 100644\n"
                "--- /dev/null\n+++ b/new.ts\n@@ -0,0 +1 @@\n+hello\n"
                "diff --git a/gone.ts b/gone.ts\ndeleted file mode 100644\n"
                "--- a/gone.ts\n+++ /dev/null\n@@ -1 +0,0 @@\n-bye\n")
        self.assertEqual(self.list_paths(diff), ["new.ts", "gone.ts"])

    def test_lists_path_containing_space_from_real_git_output(self):
        """**合成 diff では検出できない欠陥**: git は空白入りパスの `---` / `+++` 行の
        末尾にタブを 1 つ付ける（区切りのため）。手書き fixture にはそれが無かったので、
        「空白入りパスを扱える」というテストが実は何も検証していなかった。
        """
        self.write("sp ace.ts", "a\n")
        self.add()
        self.git("commit", "-qm", "init")
        self.write("sp ace.ts", "a\nb\n")
        self.add()
        diff = self.git("diff", "--cached").stdout
        self.assertRegex(diff, r"\+\+\+ b/sp ace\.ts\t", "前提: git が末尾にタブを付ける")
        self.assertEqual(self.list_paths(diff), ["sp ace.ts"])

    def test_lists_deleted_path_when_git_omits_the_a_b_prefix(self):
        """**`diff.noprefix=true` の環境で削除ファイルを引けるか**（#148 / nightly が検出）.

        削除は `+++ /dev/null` なので `plus` が立たず、`diff --git` 行も
        `diff --git gone.ts gone.ts`（prefix 無し）になって `sym_path` の対称形復元が
        効かない。**`---` 行を `minus` に取る経路が唯一の復元手段**になる。
        prefix がある通常の diff では `sym_path` のフォールバックが救ってしまうため、
        この経路は「削除 × prefix 無し」の組み合わせでしか観測できない
        （`--- ` 行の判定を反転させる変異が 2026-08-18 の nightly で生存した）。
        `diff.noprefix` はユーザーの git 設定なので、こちらから制御できない前提条件。
        """
        self.write("gone.ts", "a\n")
        self.add()
        self.git("commit", "-qm", "init")
        (self.root / "gone.ts").unlink()
        self.add()
        diff = self.git("-c", "diff.noprefix=true", "diff", "--cached").stdout
        self.assertIn("diff --git gone.ts gone.ts", diff, "前提: prefix が付いていない")
        self.assertEqual(self.list_paths(diff), ["gone.ts"])

    def test_body_lines_that_look_like_headers_are_not_paths(self):
        """**追加行の内容が `++ ...` だと diff 上は `+++ ...` になる。**

        ヘッダ判定を「行頭 `+++ `」だけで行うと、diff 本文が幻のパスとして一覧に載る。
        載ったパスは切り出し側では 0 件マッチ（exit 3）になるため、**一覧と切り出しが
        食い違う**（agent 側は「担当ファイルの diff が取れない」と報告して 1 体ぶん無駄になる）。
        """
        diff = block("docs/b.md", "+ nested marker", "++ looks like a header",
                     "-- looks like an old header")
        self.assertEqual(self.list_paths(diff), ["docs/b.md"])

    def test_lists_pure_rename(self):
        """内容変更を伴わない rename は `---` / `+++` を持たない（実測済み）."""
        self.write("old.txt", "a\nb\n")
        self.add()
        self.git("commit", "-qm", "init")
        self.git("mv", "old.txt", "new.txt")
        self.add()
        diff = self.git("diff", "--cached").stdout
        self.assertIn("rename to new.txt", diff, "前提: git が rename として出力する")
        self.assertEqual(self.list_paths(diff), ["new.txt"])

    def test_lists_mode_only_change(self):
        """mode 変更のみの diff も `---` / `+++` を持たない."""
        p = self.write("perm.sh", "x\n")
        self.add()
        self.git("commit", "-qm", "init")
        p.chmod(0o755)
        self.add()
        diff = self.git("diff", "--cached").stdout
        self.assertIn("new mode", diff, "前提: git が mode 変更として出力する")
        self.assertEqual(self.list_paths(diff), ["perm.sh"])

    def test_leading_commit_message_is_not_a_path(self):
        """`git show` 由来の diff は先頭にコミットメッセージが付く."""
        diff = "commit abc123\nAuthor: t <t@e>\n\n    subject line\n\n" + block("src/a.ts", "x")
        self.assertEqual(self.list_paths(diff), ["src/a.ts"])


class DiffSliceSelectionTest(DiffScriptTestBase):
    """切り出し本体（誰の担当ぶんを渡すか）."""

    def slice(self, diff_text: str, *paths: str) -> subprocess.CompletedProcess[str]:
        d = self.write("d.diff", diff_text)
        return self.run_in(SLICE, str(d), *paths)

    def test_emits_only_the_requested_file(self):
        res = self.slice(block("src/a.ts", "aaa") + block("src/b.ts", "bbb"), "src/a.ts")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("+aaa", res.stdout)
        self.assertNotIn("+bbb", res.stdout)
        self.assertNotIn("src/b.ts", res.stdout)

    def test_emits_the_last_block_in_the_diff(self):
        """末尾ブロックは「次の `diff --git` が来ない」境界。取りこぼしやすい."""
        res = self.slice(block("src/a.ts", "aaa") + block("src/b.ts", "bbb"), "src/b.ts")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("+bbb", res.stdout)
        self.assertNotIn("+aaa", res.stdout)

    def test_emits_multiple_requested_files(self):
        res = self.slice(block("a.ts", "aaa") + block("b.ts", "bbb") + block("c.ts", "ccc"),
                         "a.ts", "c.ts")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("+aaa", res.stdout)
        self.assertIn("+ccc", res.stdout)
        self.assertNotIn("+bbb", res.stdout)

    def test_emits_every_block_of_a_path_repeated_in_a_concatenated_diff(self):
        """self-review の diff は base..HEAD + staged + unstaged の **3 本連結**.

        同じファイルが複数ブロックに現れるので、1 つ目で止めると残りが未レビューになる。
        """
        res = self.slice(block("src/a.ts", "first") + block("src/a.ts", "second"), "src/a.ts")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("+first", res.stdout)
        self.assertIn("+second", res.stdout)

    def test_zero_match_exits_3_and_prints_nothing_to_stdout(self):
        res = self.slice(block("src/a.ts", "x"), "nope.ts")
        self.assertEqual(res.returncode, 3)
        self.assertEqual(res.stdout, "", "空出力 + exit 0 だと agent が「変更なし」と誤解する")
        self.assertIn("0 件", res.stderr)

    def test_partial_match_succeeds(self):
        """1 つでも当たれば exit 0（当たらなかったパスは黙って落とす）."""
        res = self.slice(block("src/a.ts", "x"), "src/a.ts", "nope.ts")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("+x", res.stdout)

    def test_path_with_space_can_be_sliced_from_real_git_output(self):
        self.write("sp ace.ts", "a\n")
        self.add()
        self.git("commit", "-qm", "init")
        self.write("sp ace.ts", "a\nadded\n")
        self.add()
        res = self.slice(self.git("diff", "--cached").stdout, "sp ace.ts")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("+added", res.stdout)

    def test_non_ascii_path_can_be_sliced_when_quoting_is_disabled(self):
        """git は非 ASCII パスを `"a/\\346..."` と C クォートする（`core.quotePath` 既定 true）.

        復元は awk の `%c` がロケール依存で移植できないため、**生成側で
        `-c core.quotePath=false`** を付けて生の UTF-8 で保存する規約にしてある
        （`triage-signals.sh`）。ここではその前提が成立することを確かめる。
        """
        self.write("日本語.ts", "a\n")
        self.add()
        self.git("commit", "-qm", "init")
        self.write("日本語.ts", "a\nadded\n")
        self.add()
        quoted = self.git("diff", "--cached").stdout
        self.assertIn('"b/\\346', quoted, "前提: 既定ではクォートされる")
        raw = self.git("-c", "core.quotePath=false", "diff", "--cached").stdout
        res = self.slice(raw, "日本語.ts")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("+added", res.stdout)

    def test_deleted_file_is_sliced_by_its_old_path(self):
        diff = ("diff --git a/gone.ts b/gone.ts\ndeleted file mode 100644\n"
                "--- a/gone.ts\n+++ /dev/null\n@@ -1 +0,0 @@\n-bye\n")
        res = self.slice(diff, "gone.ts")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("-bye", res.stdout)

    def test_missing_diff_file_exits_2(self):
        res = self.run_in(SLICE, str(self.root / "absent.diff"), "x.ts")
        self.assertEqual(res.returncode, 2)
        self.assertIn("usage", res.stderr)

    def test_no_argument_exits_2(self):
        res = self.run_in(SLICE)
        self.assertEqual(res.returncode, 2)

    def test_path_missing_exits_2(self):
        d = self.write("d.diff", block("a.ts", "x"))
        res = self.run_in(SLICE, str(d))
        self.assertEqual(res.returncode, 2)
        self.assertIn("usage", res.stderr)

    def test_every_listed_path_is_sliceable(self):
        """**`--list` と切り出しの整合**（別実装なので不変条件として表明する）.

        一覧に出たパスは必ず切り出せなければならない。ここが崩れると、agent は
        「担当と言われたファイルの diff が取れない」状態になる。
        """
        self.write("old.txt", "a\n")
        self.write("perm.sh", "x\n")
        self.write("src/a.ts", "keep\n")
        self.add()
        self.git("commit", "-qm", "init")
        self.git("mv", "old.txt", "new.txt")
        (self.root / "perm.sh").chmod(0o755)
        self.write("src/a.ts", "keep\n++ tricky body line\n")
        self.add()
        d = self.write("d.diff", self.git("diff", "--cached").stdout)
        listed = self.run_in(SLICE, str(d), "--list").stdout.splitlines()
        self.assertEqual(sorted(listed), ["new.txt", "perm.sh", "src/a.ts"])
        for path in listed:
            with self.subTest(path=path):
                res = self.run_in(SLICE, str(d), path)
                self.assertEqual(res.returncode, 0, f"{path}: {res.stderr}")


class TriageArgumentTest(DiffScriptTestBase):
    def test_unknown_argument_exits_2(self):
        res = self.run_in(TRIAGE, "--nope")
        self.assertEqual(res.returncode, 2)
        self.assertIn("未知の引数", res.stderr)

    def test_flag_without_value_exits_2(self):
        for flag in ("--pr", "--base", "--out", "--since-tree", "--prior-findings"):
            with self.subTest(flag=flag):
                res = self.run_in(TRIAGE, flag)
                self.assertEqual(res.returncode, 2)
                self.assertIn("値が必要", res.stderr)

    def test_non_numeric_pr_exits_2(self):
        # パス組み立てに使う値なので `../../` 混入は入口で止める
        res = self.run_in(TRIAGE, "--pr", "../../etc")
        self.assertEqual(res.returncode, 2)
        self.assertIn("数値のみ", res.stderr)

    def test_no_pr_and_no_base_exits_2(self):
        res = self.run_in(TRIAGE)
        self.assertEqual(res.returncode, 2)
        self.assertIn("どちらかが必須", res.stderr)

    def test_unresolvable_base_exits_2(self):
        res = self.run_in(TRIAGE, "--base", "no-such-ref")
        self.assertEqual(res.returncode, 2)
        self.assertIn("base ref を解決できない", res.stderr)

    def test_empty_diff_exits_1(self):
        res = self.run_in(TRIAGE, "--base", "HEAD")
        self.assertEqual(res.returncode, 1)
        self.assertIn("diff が空", res.stderr)


class TriageStaleFileTest(DiffScriptTestBase):
    """「配る前に必ず消す」規約（縮退先は誤値ではなく欠測）."""

    def out_path(self) -> Path:
        self.write("src/a.ts", "x\n")
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD")
        self.assertEqual(res.returncode, 0, res.stderr)
        return Path(self.kv(res.stdout, "## meta")["diff_file"])

    def test_stale_diff_is_removed_when_the_run_fails(self):
        diff = self.out_path()
        diff.write_text("STALE CONTENT\n", encoding="utf-8")
        res = self.run_in(TRIAGE, "--base", "no-such-ref")
        self.assertEqual(res.returncode, 2)
        self.assertFalse(diff.exists(), "失敗したのに前回の diff が残ると「古い diff で完走」する")

    def test_stale_agent_context_is_removed(self):
        self.write("src/a.ts", "x\n")
        self.add()
        first = self.run_in(TRIAGE, "--base", "HEAD")
        ctx = Path(self.kv(first.stdout, "## meta")["agent_ctx_file"])
        ctx.write_text("PREVIOUS RUN\n", encoding="utf-8")
        second = self.run_in(TRIAGE, "--base", "HEAD")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertFalse(ctx.exists(), "消さないと全 agent が「読めるが前回の値」を掴む")

    def test_out_override_is_honored(self):
        self.write("src/a.ts", "x\n")
        self.add()
        target = self.root / "custom.diff"
        res = self.run_in(TRIAGE, "--base", "HEAD", "--out", str(target))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.kv(res.stdout, "## meta")["diff_file"], str(target))
        self.assertIn("diff --git", target.read_text(encoding="utf-8"))

    def test_no_tmp_file_is_left_behind(self):
        self.write("src/a.ts", "x\n")
        self.add()
        target = self.root / "custom.diff"
        self.run_in(TRIAGE, "--base", "HEAD", "--out", str(target))
        self.assertFalse((self.root / "custom.diff.tmp").exists())


class TriageReviewedTreeTest(DiffScriptTestBase):
    """self-review が size ファイルに書く `reviewed_tree`（作業中の帯がレビューの後の変更を見るのに使う / GitHub issue #429）.

    diff と同じ範囲の tree であること: 通常は追跡しているファイルの作業ツリー（未追跡を含まない）、
    `--staged` は index。期待値は実装（一時 index の `add -u`）と別の手順（`read-tree` とパスを名指しの `add`）で作る。
    """

    def setUp(self) -> None:
        super().setUp()
        # TMPDIR がリポジトリの中にあるので、一時ファイルを未追跡のファイルとして入れない
        with open(self.root / ".git" / "info" / "exclude", "a", encoding="utf-8") as f:
            f.write("tmp/\n")
        self.write("src/a.ts", "a\n")
        self.write("src/b.ts", "b\n")
        self.add()
        self.git("commit", "-qm", "base")

    def size_kv(self) -> dict[str, str]:
        proc = subprocess.run(
            ["bash", "-c", '. "$1/scripts/lib/review-paths.sh"; review_paths_init ""; review_path size',
             "_", str(PLUGIN)], cwd=str(self.root), capture_output=True, text=True, env=self._env())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        text = Path(proc.stdout.strip()).read_text(encoding="utf-8")
        return dict(l.split("=", 1) for l in text.splitlines() if "=" in l)

    def expected_tree(self, *paths: str) -> str:
        """HEAD に paths の今の内容だけを重ねた tree."""
        idx = Path(self._cfg_tmp.name) / "expect-index"
        if idx.exists():
            idx.unlink()
        env = self._env(GIT_INDEX_FILE=str(idx))
        subprocess.run(["git", "read-tree", "HEAD"], cwd=self.root, env=env, check=True, capture_output=True)
        if paths:
            subprocess.run(["git", "add", "--", *paths], cwd=self.root, env=env, check=True, capture_output=True)
        return subprocess.run(["git", "write-tree"], cwd=self.root, env=env, check=True, capture_output=True,
                              text=True).stdout.strip()

    def test_tracked_working_content_without_untracked_files(self):
        self.write("src/a.ts", "a2\n")           # 未ステージ
        self.write("src/b.ts", "b2\n")
        self.git("add", "src/b.ts")               # ステージ済み
        self.write("src/new.ts", "n\n")          # 未追跡（self-review の diff に入らない）
        res = self.run_in(TRIAGE, "--base", "HEAD")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.size_kv()["reviewed_tree"], self.expected_tree("src/a.ts", "src/b.ts"))
        self.assertEqual(self.size_kv()["reviewed_scope"], "tracked", "帯の記録が作業ツリーと比べる（#574）")

    def test_staged_uses_the_index_only(self):
        self.write("src/b.ts", "b2\n")
        self.git("add", "src/b.ts")
        self.write("src/a.ts", "a2\n")           # 未ステージは --staged のレビューに入らない
        res = self.run_in(TRIAGE, "--base", "HEAD", "--staged")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.size_kv()["reviewed_tree"], self.git("write-tree").stdout.strip())
        self.assertNotEqual(self.size_kv()["reviewed_tree"], self.expected_tree("src/a.ts", "src/b.ts"))
        self.assertEqual(self.size_kv()["reviewed_scope"], "index", "帯の記録が index と比べる（#574）")

    def test_real_index_is_untouched_and_no_temp_index_is_left(self):
        self.write("src/a.ts", "a2\n")
        index = self.root / ".git" / "index"
        before = (index.read_bytes(), index.stat().st_mtime_ns)
        for args in ((), ("--staged",)):
            with self.subTest(args=args):
                if args:
                    self.git("add", "src/a.ts")
                    before = (index.read_bytes(), index.stat().st_mtime_ns)
                res = self.run_in(TRIAGE, "--base", "HEAD", *args)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual((index.read_bytes(), index.stat().st_mtime_ns), before)
                self.assertEqual(list((self.root / ".git").glob("cr-*index.*")), [])


class TriageSinceTreeTest(DiffScriptTestBase):
    """self-review の `--since` の delta（`--since-tree` / `## delta` / GitHub issue #313）.

    delta = 起点の tree と作業ツリーの差分を、diff 全体に入るファイルに限ったもの。使えない回は理由を
    残して diff 全体で続ける。publish は size ファイルの `scope_mode=` から `review_scope` を作る。
    """

    def setUp(self) -> None:
        super().setUp()
        # TMPDIR がリポジトリの中にあるので、起点の tree と diff に一時ファイルを入れない
        with open(self.root / ".git" / "info" / "exclude", "a", encoding="utf-8") as f:
            f.write("tmp/\n")

    def snapshot(self) -> str:
        """作業ツリー（未追跡を含む）の tree。feature-dev の review-snapshot.sh と同じ作り方."""
        idx = Path(self._cfg_tmp.name) / "snap-index"
        if idx.exists():
            idx.unlink()
        env = self._env(GIT_INDEX_FILE=str(idx))
        subprocess.run(["git", "add", "-A"], cwd=self.root, env=env, check=True, capture_output=True)
        return subprocess.run(["git", "write-tree"], cwd=self.root, env=env, check=True, capture_output=True,
                              text=True).stdout.strip()

    def triage(self, *args: str) -> subprocess.CompletedProcess[str]:
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD", *args)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res

    def delta(self, tree: str, *args: str) -> dict[str, str]:
        return self.kv(self.triage("--since-tree", tree, *args).stdout, "## delta")

    def commit(self, msg: str = "base") -> None:
        self.add()
        self.git("commit", "-qm", msg)

    def size_file(self) -> Path:
        proc = subprocess.run(
            ["bash", "-c", '. "$1/scripts/lib/review-paths.sh"; review_paths_init ""; review_path size',
             "_", str(PLUGIN)], cwd=str(self.root), capture_output=True, text=True, env=self._env())
        # 失敗すると空のパスが Path(".") になり、exists() が常に真で前提の確認が空振りする
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(proc.stdout.strip())
        return Path(proc.stdout.strip())

    @staticmethod
    def subsection(out: str, name: str) -> list[str]:
        """`## delta` の中の `### <name>` の中身."""
        lines = DiffScriptTestBase.section(out, "## delta")
        try:
            start = lines.index("### " + name)
        except ValueError:
            return []
        body = []
        for line in lines[start + 1:]:
            if line.startswith("### "):
                break
            body.append(line)
        return body

    def test_delta_lists_only_the_writes_added_after_the_start(self):
        """再レビューの起動判定は `### focus-signals` の `format-write` で見る（GitHub issue #709）."""
        self.write("src/old.py", "f.write(x)\n")
        tree = self.snapshot()
        self.write("src/new.py", "f.write(y)\n")
        out = self.triage("--since-tree", tree).stdout
        self.assertIn("format-write\t1\tsrc/old.py", self.section(out, "## focus-signals"))
        got = [l for l in self.subsection(out, "focus-signals") if l.startswith("format-write")]
        self.assertEqual(got, ["format-write\t1\tsrc/new.py"])

    def test_delta_survives_a_subdirectory_start(self):
        """self-review は cwd がセッション起動 dir のまま。delta の pathspec を cwd 相対で読ませると、
        サブディレクトリからの起動で何にも一致せず、空の delta が成功に見える（縮退も WARN もしない）."""
        self.write("src/a.ts", "a\n")
        tree = self.snapshot()
        self.write("src/a.ts", "a2\n")
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD", "--since-tree", tree, cwd=self.root / "src")
        self.assertEqual(res.returncode, 0, res.stderr)
        got = self.kv(res.stdout, "## delta")
        self.assertEqual((got["scope_mode"], got["delta_files"]), ("delta", "1"))
        self.assertIn("+++ b/src/a.ts", Path(got["delta_file"]).read_text(encoding="utf-8"))

    def test_a_file_reverted_to_base_after_the_tree_is_in_the_delta(self):
        """修正が base の状態へ戻したファイルは diff 全体から外れる。delta からも落とすと、戻したことで壊れた
        呼び出し側を誰も見ないまま 0 件で終わる."""
        self.write("src/f.ts", "a\n")
        self.commit()
        self.write("src/f.ts", "a\nfoo\n")
        self.write("src/g.ts", "use foo\n")
        tree = self.snapshot()
        self.git("checkout", "--", "src/f.ts")
        res = self.triage("--since-tree", tree)
        self.assertNotIn("src/f.ts", "\n".join(self.section(res.stdout, "## files")), "前提: diff 全体から外れている")
        got = self.kv(res.stdout, "## delta")
        self.assertEqual((got["scope_mode"], got["delta_files"]), ("delta", "1"))
        patch = Path(got["delta_file"]).read_text(encoding="utf-8")
        self.assertIn("--- a/src/f.ts", patch)
        self.assertIn("-foo", patch)

    def test_a_new_file_removed_after_the_tree_is_in_the_delta(self):
        """追加したファイルを消して base の状態へ戻した回。diff 全体から外れるので、削除の側で拾う."""
        self.write("src/keep.ts", "k\n")
        self.write("src/new.ts", "export const n = 1\n")
        self.add()
        tree = self.snapshot()
        self.git("rm", "-qf", "src/new.ts")
        res = self.triage("--since-tree", tree)
        self.assertNotIn("src/new.ts", "\n".join(self.section(res.stdout, "## files")), "前提: diff 全体から外れている")
        got = self.kv(res.stdout, "## delta")
        self.assertEqual((got["scope_mode"], got["delta_files"]), ("delta", "1"))
        self.assertIn("deleted file mode", Path(got["delta_file"]).read_text(encoding="utf-8"))
        tmp = Path(got["delta_file"])
        self.assertEqual([p.name for p in tmp.parent.glob(tmp.name + ".*")], [], "中間ファイルが残った")

    def test_paths_equal_under_the_locale_collation_are_both_kept(self):
        """重複除去をロケールの照合順で行うと、別のパスが等しいとみなされて 1 つ落ちる（ja_JP.UTF-8 の ① と ②）."""
        probe = subprocess.run(["sort", "-zu"], input="x①\0x②\0", capture_output=True, text=True,
                               env={**self._env(), "LC_ALL": "ja_JP.UTF-8"})
        if probe.stdout.count("\0") != 1:
            self.skipTest("この環境のロケールでは ① と ② が別に並ぶ（照合順で潰れる状態を作れない）")
        self.write("src/x①.ts", "a\n")
        self.write("src/x②.ts", "b\n")
        tree = self.snapshot()
        self.write("src/x①.ts", "a2\n")
        self.write("src/x②.ts", "b2\n")
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD", "--since-tree", tree,
                          env={**self._env(), "LC_ALL": "ja_JP.UTF-8"})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.kv(res.stdout, "## delta")["delta_files"], "2")

    def test_delta_holds_only_what_changed_after_the_tree(self):
        self.write("src/a.ts", "a\n")
        self.write("src/b.ts", "b\n")
        tree = self.snapshot()
        self.write("src/b.ts", "b2\nmore\n")
        res = self.triage("--since-tree", tree)
        got = self.kv(res.stdout, "## delta")
        self.assertEqual((got["scope_mode"], got["since_tree"], got["delta_files"], got["delta_lines"]),
                         ("delta", tree, "1", "3"))
        self.assertEqual(self.kv(res.stdout, "## size")["total_files"], "2", "diff 全体の規模は変えない")
        patch = Path(got["delta_file"]).read_text(encoding="utf-8")
        self.assertIn("+++ b/src/b.ts", patch)
        self.assertNotIn("src/a.ts", patch)
        self.assertEqual(self.without_tree(self.size_file().read_text(encoding="utf-8")),
                         "doc_only=0\nreview_kinds=implementation\nscope_mode=delta\ndelta_files=1\ndelta_lines=3\ndelta_size_tier=small\n")

    def test_delta_is_not_limited_to_the_80_listed_files(self):
        """`## files` は 80 件で打ち切る表示なので、絞り込みには使わない."""
        for i in range(85):
            self.write("src/f%02d.ts" % i, "x\n")
        tree = self.snapshot()
        self.write("src/f84.ts", "changed\n")
        out = self.triage("--since-tree", tree).stdout
        self.assertTrue(any("files 省略" in line for line in self.section(out, "## files")))
        self.assertEqual(self.kv(out, "## delta")["delta_files"], "1")

    def test_a_rename_after_the_tree_counts_both_paths(self):
        self.write("src/old.ts", "keep\n")
        self.commit()
        self.write("src/other.ts", "x\n")
        tree = self.snapshot()
        self.git("mv", "src/old.ts", "src/new.ts")
        got = self.delta(tree)
        self.assertEqual(got["delta_files"], "2")

    def test_a_file_untracked_now_is_not_counted_as_deleted(self):
        """tree に入っていても今は未追跡のファイルは diff 全体に入らないので、delta にも入れない."""
        self.write("src/b.ts", "tracked\n")
        self.commit()
        self.write("src/a.ts", "x\n")
        self.add()
        self.write("notes.txt", "untracked\n")
        tree = self.snapshot()
        self.write("src/a.ts", "y\n")
        res = self.run_in(TRIAGE, "--base", "HEAD", "--since-tree", tree)
        self.assertEqual(res.returncode, 0, res.stderr)
        got = self.kv(res.stdout, "## delta")
        self.assertEqual(got["delta_files"], "1")
        self.assertNotIn("notes.txt", Path(got["delta_file"]).read_text(encoding="utf-8"))
        # 対: 追跡済みのファイルを消したら削除として数える
        self.git("rm", "-q", "src/b.ts")
        got = self.kv(self.run_in(TRIAGE, "--base", "HEAD", "--since-tree", tree).stdout, "## delta")
        self.assertEqual(got["delta_files"], "2")
        self.assertIn("deleted file mode", Path(got["delta_file"]).read_text(encoding="utf-8"))

    def test_unusable_since_falls_back_to_the_whole_diff_with_a_reason(self):
        self.write("src/a.ts", "x\n")
        tree = self.snapshot()
        blob = subprocess.run(["git", "hash-object", "-w", str(self.root / "src" / "a.ts")], cwd=self.root,
                              capture_output=True, text=True, env=self._env()).stdout.strip()
        broken = Path(self._cfg_tmp.name) / "broken.json"
        broken.write_text("{broken", encoding="utf-8")
        cases = [(("zz" * 20,), "bad-tree-id"), (("a" * 39,), "bad-tree-id"), (("a" * 65,), "bad-tree-id"),
                 (("-" + "a" * 39,), "bad-tree-id"), (("0" * 40,), "tree-not-found"),
                 (("0" * 64,), "tree-not-found"), ((blob,), "tree-not-found"),
                 ((tree, "--staged"), "staged"), ((tree, "--prior-findings", str(broken)), "prior-findings-unreadable")]
        for args, reason in cases:
            with self.subTest(reason=reason, value=args[0][:6]):
                self.add()
                res = self.run_in(TRIAGE, "--base", "HEAD", "--since-tree", *args)
                self.assertEqual(res.returncode, 0, res.stderr)
                got = self.kv(res.stdout, "## delta")
                self.assertEqual((got.get("scope_mode"), got.get("fallback")), ("full", reason))
                self.assertNotIn("delta_file", got)
                self.assertIn("WARN", res.stderr)
                self.assertEqual(self.size_file().read_text(encoding="utf-8").splitlines()[-1], "scope_mode=full")

    def test_size_file_carries_since_tree_even_when_it_falls_back(self):
        """publish が回し直しの回数を before-fix と同じ式で数える起点（#643）。before-fix は `--since` の
        引数そのもので数えるので、delta に絞れず縮退した回にも書く。ID の形でない値と `--since` の無い回は書かない."""
        self.write("src/a.ts", "x\n")
        tree = self.snapshot()
        self.write("src/a.ts", "y\n")
        broken = Path(self._cfg_tmp.name) / "broken.json"
        broken.write_text("{broken", encoding="utf-8")
        for args, want in (((tree,), tree), (("0" * 40,), "0" * 40), ((tree, "--staged"), tree),
                           ((tree, "--prior-findings", str(broken)), tree), (("zz" * 20,), None), ((), None)):
            with self.subTest(args=args[:1], extra=args[1:2]):
                self.add()
                res = self.run_in(TRIAGE, "--base", "HEAD", *(("--since-tree",) + args if args else ()))
                self.assertEqual(res.returncode, 0, res.stderr)
                lines = self.size_file().read_text(encoding="utf-8").splitlines()
                got = [l.split("=", 1)[1] for l in lines if l.startswith("since_tree=")]
                self.assertEqual(got, [want] if want else [])
                self.assertTrue(lines[-1].startswith(("scope_mode=", "delta_")), lines)

    def test_usable_prior_findings_keep_the_delta(self):
        """対: 使える `--prior-findings` なら delta のまま."""
        self.write("src/a.ts", "x\n")
        tree = self.snapshot()
        prior = Path(self._cfg_tmp.name) / "prior.json"
        prior.write_text(json.dumps([{"file": "src/a.ts", "line": 1, "focus": "x", "title": "t"}]), encoding="utf-8")
        self.assertEqual(self.delta(tree, "--prior-findings", str(prior))["scope_mode"], "delta")

    def test_an_empty_delta_is_still_a_delta(self):
        """修正が何も変えなかった回は delta が空（unknown にしない）."""
        self.write("src/a.ts", "x\n")
        tree = self.snapshot()
        got = self.delta(tree)
        self.assertEqual((got["scope_mode"], got["delta_files"], got["delta_lines"], got["delta_size_tier"]),
                         ("delta", "0", "0", "small"))
        self.assertEqual(Path(got["delta_file"]).read_text(encoding="utf-8"), "")

    def test_without_since_tree_there_is_no_delta_and_the_old_patch_is_removed(self):
        self.write("src/a.ts", "x\n")
        tree = self.snapshot()
        self.write("src/a.ts", "y\n")
        patch = Path(self.delta(tree)["delta_file"])
        self.assertTrue(patch.exists())
        out = self.triage().stdout
        self.assertEqual(self.section(out, "## delta"), [])
        self.assertFalse(patch.exists(), "前の回の delta の patch が残っている")
        self.assertEqual(self.without_tree(self.size_file().read_text(encoding="utf-8")),
                         "doc_only=0\nreview_kinds=implementation\nscope_mode=full\n")

    def test_a_failed_run_leaves_no_size_file_or_patch_of_the_previous_run(self):
        self.write("src/a.ts", "x\n")
        tree = self.snapshot()
        self.write("src/a.ts", "y\n")
        patch = Path(self.delta(tree)["delta_file"])
        self.assertTrue(self.size_file().exists())
        res = self.run_in(TRIAGE, "--base", "no-such-ref", "--since-tree", tree)
        self.assertEqual(res.returncode, 2)
        self.assertFalse(self.size_file().exists(), "途中で止まった回に前の回の scope_mode が残る")
        self.assertFalse(patch.exists())

    def test_delta_size_tier_boundaries(self):
        """delta の帯も diff 全体と同じ境界（triage-guide `### 6.2`）で決める."""
        for files, lines, want in ((3, 1, "small"), (4, 1, "medium"), (1, 100, "small"), (1, 101, "medium"),
                                   (11, 1, "large")):
            with self.subTest(files=files, lines=lines):
                for i in range(12):
                    self.write("src/t%02d.ts" % i, "base\n")
                tree = self.snapshot()
                for i in range(files):
                    # 1 行を書き換えると追加と削除で 2 行。行数の境界は追加だけの新しいファイルで測る
                    if lines == 1:
                        self.write("src/t%02d.ts" % i, "base\nadded\n")
                    else:
                        self.write("src/n%02d.ts" % i, "".join("l%d\n" % n for n in range(lines)))
                self.assertEqual(self.delta(tree)["delta_size_tier"], want)
                for f in (self.root / "src").glob("n*.ts"):
                    f.unlink()

    def test_signals_in_the_delta_come_from_the_delta_only(self):
        self.write("src/a.ts", "try {\n  run()\n} catch (e) {}\n")
        tree = self.snapshot()
        self.write("src/b.ts", "const password = load()\ndb.query('INSERT INTO t')\n")
        out = self.triage("--since-tree", tree).stdout
        whole = {line.split("\t")[0] for line in self.section(out, "## focus-signals")}
        self.assertTrue({"error-handling", "security"} <= whole, whole)
        delta = {line.split("\t")[0] for line in self.subsection(out, "focus-signals")}
        self.assertIn("security", delta)
        self.assertNotIn("error-handling", delta)
        self.assertIn("db-write", {line.split("\t")[0] for line in self.subsection(out, "surface")})
        self.assertIn("### red-flags", self.section(out, "## delta"))
        self.assertIn("### explorer-signals", self.section(out, "## delta"))

    def test_path_signals_in_the_delta_come_from_the_delta_only(self):
        """パスの分類（CLASSIFIED）と新規ソースの判定（SRC_DIFF）に依るシグナルも delta で作り直す.

        内容シグナルだけを見ると、入れ替えを消しても緑のまま（delta のシグナルが diff 全体に戻り、
        起動の判定が delta の外の変更で決まる / #313）.
        """
        self.write("src/big.ts", "".join("const x%d = 1\n" % i for i in range(600)))
        self.write("lib/l.ts", "export const l = 1\n")
        self.write("src/new.ts", "export const a = 1\n")
        tree = self.snapshot()
        self.write("src/new.ts", "export const a = 2\n")
        out = self.triage("--since-tree", tree).stdout
        whole_explorer = "\n".join(self.section(out, "## explorer-signals"))
        delta_explorer = "\n".join(self.subsection(out, "explorer-signals"))
        self.assertIn("large-file\tsrc/big.ts", whole_explorer)
        self.assertIn("shared-module\tlib/l.ts", whole_explorer)
        self.assertNotIn("big.ts", delta_explorer)
        self.assertNotIn("lib/l.ts", delta_explorer)
        self.assertIn("test-quality", {line.split("\t")[0] for line in self.section(out, "## focus-signals")})
        self.assertNotIn("test-quality", {line.split("\t")[0] for line in self.subsection(out, "focus-signals")})

    def test_the_whole_diff_output_does_not_change_with_since_tree(self):
        """`## delta` を足しても、diff 全体の節は 1 バイトも変えない（関数化の回帰）."""
        self.write("src/utils/a.ts", "try {\n  x()\n} catch (e) {}\n// note\n")
        self.write("docs/g.md", "prose\n")
        tree = self.snapshot()
        self.write("src/b.ts", "const token = 1\n")
        plain = self.triage().stdout
        with_since = self.triage("--since-tree", tree).stdout
        self.assertEqual(with_since.split("\n## delta\n")[0], plain.rstrip("\n"))


class TriageSizeTierTest(DiffScriptTestBase):
    """`size_tier` の帯境界（正本: triage-guide.md `### 6.2` / ここは機械適用の複製）.

    large = core ファイル > 10 **または** core 行数 > 500、medium = >= 4 または >= 101。
    **両側から測る**: 片側だけだと `>` と `>=` の取り違えが素通りする。
    """

    def tier_for(self, files: int = 1, lines_per_file: int = 1) -> str:
        for i in range(files):
            self.write("src/f%d.ts" % i, "".join("line %d\n" % n for n in range(lines_per_file)))
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD")
        self.assertEqual(res.returncode, 0, res.stderr)
        return self.kv(res.stdout, "## size")["size_tier"]

    def test_three_core_files_is_small(self):
        self.assertEqual(self.tier_for(files=3), "small")

    def test_four_core_files_is_medium(self):
        self.assertEqual(self.tier_for(files=4), "medium")

    def test_ten_core_files_is_still_medium(self):
        self.assertEqual(self.tier_for(files=10), "medium")

    def test_eleven_core_files_is_large(self):
        self.assertEqual(self.tier_for(files=11), "large")

    def test_hundred_lines_is_small(self):
        self.assertEqual(self.tier_for(lines_per_file=100), "small")

    def test_hundred_and_one_lines_is_medium(self):
        self.assertEqual(self.tier_for(lines_per_file=101), "medium")

    def test_five_hundred_lines_is_still_medium(self):
        self.assertEqual(self.tier_for(lines_per_file=500), "medium")

    def test_five_hundred_and_one_lines_is_large(self):
        self.assertEqual(self.tier_for(lines_per_file=501), "large")

    def test_doc_only_change_does_not_reach_large_by_core_count(self):
        """帯は **core** で決まる（doc / gen は core に数えない）."""
        for i in range(12):
            self.write("docs/d%d.md" % i, "text\n")
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD")
        size = self.kv(res.stdout, "## size")
        self.assertEqual(size["core_files"], "0")
        self.assertEqual(size["total_files"], "12")
        self.assertEqual(size["size_tier"], "small")

    def test_generated_and_test_files_are_classified(self):
        self.write("src/dist/bundle.js", "x\n")
        self.write("pnpm-lock.yaml", "x\n")
        self.write("src/a.test.ts", "x\n")
        self.write("docs/g.md", "x\n")
        self.write("src/real.ts", "x\n")
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD")
        files = {line.split()[-1]: line.split()[0] for line in self.section(res.stdout, "## files")}
        self.assertEqual(files["src/dist/bundle.js"], "gen")
        self.assertEqual(files["pnpm-lock.yaml"], "gen")
        self.assertEqual(files["src/a.test.ts"], "test")
        self.assertEqual(files["docs/g.md"], "doc")
        self.assertEqual(files["src/real.ts"], "core")
        # **core は帯の判定に使う数**なので test / doc / gen を除く（triage-guide `### 6.1`）。
        # テスト・doc は観点のシグナルには数えるが、帯には数えない
        size = self.kv(res.stdout, "## size")
        self.assertEqual(size["core_files"], "1")
        self.assertEqual(size["total_files"], "5")

    def test_many_test_files_do_not_push_the_tier(self):
        """テストのみの PR は core=0 → small（triage-guide `### 6.1` 末尾）."""
        for i in range(12):
            self.write("src/f%d.test.ts" % i, "".join("expect(%d)\n" % n for n in range(60)))
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD")
        size = self.kv(res.stdout, "## size")
        self.assertEqual(size["core_files"], "0")
        self.assertEqual(size["size_tier"], "small")

    def test_added_and_deleted_lines_are_counted_apart_over_every_file(self):
        """review-guide の見出しが `git diff --stat` の +/− と突き合わせられる数（GitHub issue #309）."""
        self.write("src/a.ts", "".join("old %d\n" % n for n in range(5)))
        self.write("docs/b.md", "keep\n")
        self.add()
        self.git("commit", "-qm", "init")
        self.write("src/a.ts", "old 0\nnew 1\nnew 2\n")  # 4 行削除・2 行追加
        self.write("docs/b.md", "keep\nmore\n")          # doc でも全体には数える
        self.add()
        size = self.kv(self.run_in(TRIAGE, "--base", "HEAD").stdout, "## size")
        self.assertEqual((size["total_added"], size["total_deleted"]), ("3", "4"))
        self.assertEqual((size["total_lines"], size["core_lines"]), ("7", "6"))

    def test_same_file_staged_and_unstaged_is_counted_once(self):
        """3 系統連結の diff は同一パスを複数回含む。集約しないと帯が実態より大きく出る."""
        self.write("src/a.ts", "one\n")
        self.add()
        self.write("src/a.ts", "one\ntwo\n")
        res = self.run_in(TRIAGE, "--base", "HEAD")
        self.assertEqual(self.kv(res.stdout, "## size")["total_files"], "1")

    def test_binary_change_is_not_counted_in_the_size_bands(self):
        """numstat が `-\t-\tpath` を返す行（binary）は行数を持たないので集計に入れない.

        帯は行数と core ファイル数で決まるため、`-` を 0 として混ぜると
        `total_files` だけが増えて `md_ratio` / `generated_ratio` の分母がずれる。
        """
        (self.root / "img.png").write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(range(256)))
        self.write("src/a.ts", "x\n")
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD")
        self.assertEqual(res.returncode, 0, res.stderr)
        numstat = self.git("diff", "--cached", "--numstat").stdout
        self.assertIn("-\t-\timg.png", numstat, "前提: git が binary を `-` で出す")
        size = self.kv(res.stdout, "## size")
        self.assertEqual(size["total_files"], "1")
        self.assertNotIn("img.png", "\n".join(self.section(res.stdout, "## files")))

    def test_non_ascii_paths_are_saved_and_listed_raw(self):
        """**生成側で `core.quotePath=false` を効かせる**（クォートされると使えないパスになる）.

        `## files` の一覧と保存した diff の両方が生の UTF-8 でなければ、agent が
        `diff-slice.sh <path>` で自分の担当ぶんを切り出せない（0 件マッチ = exit 3）。
        """
        self.write("src/日本語.ts", "const x = 1\n")
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("src/日本語.ts", "\n".join(self.section(res.stdout, "## files")))
        diff_file = self.kv(res.stdout, "## meta")["diff_file"]
        self.assertNotIn("\\346", Path(diff_file).read_text(encoding="utf-8"))
        sliced = self.run_in(SLICE, diff_file, "src/日本語.ts")
        self.assertEqual(sliced.returncode, 0, sliced.stderr)
        self.assertIn("+const x = 1", sliced.stdout)

    def test_generated_ratio_is_the_share_of_generated_files(self):
        # **gen と非 gen の数を変える**（1:1 にすると「gen を数える」と「非 gen を数える」が
        # 同じ 50% になり、取り違えを検出できない）
        self.write("pnpm-lock.yaml", "x\n")
        self.write("src/a.ts", "y\n")
        self.write("src/b.ts", "y\n")
        self.write("docs/c.md", "y\n")
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD")
        size = self.kv(res.stdout, "## size")
        self.assertEqual(size["generated_ratio"], "25%")
        self.assertEqual(size["md_ratio"], "25%")

    def test_file_cap_reports_the_omitted_count(self):
        for i in range(85):
            self.write("src/f%d.ts" % i, "x\n")
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD")
        body = self.section(res.stdout, "## files")
        self.assertEqual(len(body), 81, "80 件 + 省略行")
        self.assertIn("(+5 files 省略", body[-1])


class TriageReviewKindsTest(DiffScriptTestBase):
    """review の種類の割り当て（triage-guide `## 2.6` / GitHub issue #676）.

    期待値はガイドの表からテスト側で書く（`with_kinds` の出力から作らない）。
    """

    FILE_LINE = re.compile(r"^(\S+) +(\S+) +\+\d+ +-\d+ +(.+)$")

    def setUp(self):
        super().setUp()
        # TMPDIR がリポジトリの中にあり、`add -A` が triage の一時ファイルを拾うと implementation が混ざる
        with open(self.root / ".git" / "info" / "exclude", "a", encoding="utf-8") as f:
            f.write("tmp/\n")

    def triage(self) -> str:
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD")
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def kinds_of(self, out: str) -> dict[str, str]:
        kinds = {}
        for line in self.section(out, "## files"):
            m = self.FILE_LINE.match(line)
            self.assertIsNotNone(m, line)
            kinds[m.group(3)] = m.group(2)
        return kinds

    def size_line(self) -> str | None:
        text = self._size_file().read_text(encoding="utf-8")
        found = [l for l in text.splitlines() if l.startswith("review_kinds=")]
        self.assertLessEqual(len(found), 1, text)
        return found[0] if found else None

    def _size_file(self) -> Path:
        proc = subprocess.run(
            ["bash", "-c", '. "$1/scripts/lib/review-paths.sh"; review_paths_init ""; review_path size',
             "_", str(PLUGIN)], cwd=str(self.root), capture_output=True, text=True, env=self._env())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return Path(proc.stdout.strip())

    def test_path_rules(self):
        table = {
            "src/a.ts": "implementation",
            "src/a.test.ts": "implementation",
            "tests/test_a.py": "implementation",
            "db/migrate/001.sql": "implementation",
            ".github/workflows/ci.yml": "implementation",
            "package.json": "implementation",
            "docs/conf.yaml": "implementation",
            "plug/commands/c.txt": "implementation",
            "foo/SKILL.md": "instruction",
            "plug/skills/x/SKILL.md": "instruction",
            "plug/commands/c.md": "instruction",
            "plug/agents/a.md": "instruction",
            "plug/references/guide.md": "instruction",
            "plug/references/prompts/p.md": "instruction",
            "prompts/top.md": "instruction",
            "plug/references/design-notes/why.md": "document",
            "plug/references/design-notes/SKILL.md": "document",
            "README.md": "document",
            "CLAUDE.md": "document",
            "docs/guide.md": "document",
            ".claude/adr/x.md": "document",
            "tests/fixtures/readme.md": "document",
            "mycommands/x.md": "document",
            "references.md": "document",
            "notSKILL.md": "document",
            "x/skill.md": "document",
            "docs/my notes.md": "document",
            "docs/日本語.md": "document",
            "dist/bundle.js": "-",
            "pnpm-lock.yaml": "-",
            "vendor/lib/README.md": "-",
            "build/commands/c.md": "-",
        }
        for path in table:
            self.write(path, "x\n")
        got = self.kinds_of(self.triage())
        for path, kind in table.items():
            with self.subTest(path=path):
                self.assertEqual(got.get(path), kind)
        self.assertEqual(self.size_line(), "review_kinds=implementation,instruction,document")

    def test_a_rename_is_judged_by_the_destination(self):
        """numstat の rename の表記（`dir/{a => b}` と `a => b`）は移動先のパスで判定する."""
        for path in ("p1/b.md", "p2/SKILL.md", "a.md", "references/c.md", "x/{t}/d.md", "x/{t}/references/e.md",
                     "{r}/f.md", "docs/{old}.md", "g/h.md", "src/i.md", "k/old/references}/l.md", "m.md"):
            self.write(path, "same body\nline\n")
        self.add()
        self.git("commit", "-qm", "base")
        cases = [
            ("p1/b.md", "p1/SKILL.md", "instruction"),
            ("p2/SKILL.md", "p2/notes.md", "document"),
            ("a.md", "skills/y/SKILL.md", "instruction"),
            # パスの括弧を git の brace と取り違えない。numstat の表記は順に
            # `references/c.md => docs/{x}.md`（brace でない形の移動先の `{`）/ `x/{t}/references/{e.md => f.md}`（接頭辞の `{`）/
            # `{{r} => references}/f.md`（移動前の差分の `{`）/ `docs/{{old}.md => SKILL.md}`（同）/ `g/{h.md => {y}.md}`（移動先の差分の `}`）
            ("references/c.md", "docs/{x}.md", "document"),
            ("x/{t}/references/e.md", "x/{t}/references/f.md", "instruction"),
            ("{r}/f.md", "references/f.md", "instruction"),
            ("docs/{old}.md", "docs/SKILL.md", "instruction"),
            ("g/h.md", "g/{y}.md", "document"),
            # 接尾辞の `}` は最初のものを brace と読む。`k/{old => new}/references}/l.md` の 2 つ目の `}` を brace と読むと
            # `k/new}/references/l.md` になり指示文に化ける
            ("k/old/references}/l.md", "k/new/references}/l.md", "document"),
            # brace の無い表記（`m.md => references}/n.md`）の移動先の `}/` は brace ではない。片側の括弧だけで組み直さない
            ("m.md", "references}/n.md", "document"),
            # 生成物・vendor も移動先で決める（`src/i.md => vendor/i.md` の表記は classify では doc になる）
            ("src/i.md", "vendor/i.md", "-"),
        ]
        for src, dst, kind in cases:
            with self.subTest(src=src, dst=dst):
                self.git("reset", "-q", "--hard")
                self.git("clean", "-fdq")
                (self.root / dst).parent.mkdir(parents=True, exist_ok=True)
                self.assertEqual(self.git("mv", src, dst).returncode, 0)
                self.assertIn("=>", self.git("diff", "--cached", "--numstat").stdout, "前提: rename として出る")
                renamed = [k for p, k in self.kinds_of(self.triage()).items() if "=>" in p]
                self.assertEqual(renamed, [kind])

    def test_kinds_of_a_run_are_a_fixed_order_set(self):
        cases = [
            (("src/a.ts",), "review_kinds=implementation"),
            (("docs/a.md",), "review_kinds=document"),
            (("docs/a.md", "skills/x/SKILL.md"), "review_kinds=instruction,document"),
            (("docs/a.md", "src/a.ts", "agents/r.md", "dist/b.js"), "review_kinds=implementation,instruction,document"),
            (("dist/b.js", "pnpm-lock.yaml"), "review_kinds="),
        ]
        for paths, line in cases:
            with self.subTest(paths=paths):
                self.git("reset", "-q", "--hard")
                self.git("clean", "-fdq")
                for path in paths:
                    self.write(path, "x\n")
                self.triage()
                self.assertEqual(self.size_line(), line)

    def test_a_kind_out_of_the_vocabulary_is_appended(self):
        """規則にだけ種類を足した回も、その種類を落とさず固定順の後ろに足す（publish の語彙ガードで止めるため）."""
        holder = tempfile.TemporaryDirectory()  # リポジトリの外に置く（中だと `add -A` が写しを拾う）
        self.addCleanup(holder.cleanup)
        copy = Path(holder.name) / "code-review"
        shutil.copytree(PLUGIN / "scripts", copy / "scripts")
        script = copy / "scripts" / "triage-signals.sh"
        text = script.read_text(encoding="utf-8")
        self.assertEqual(text.count('else k = "document"\n'), 1, "前提: 最後の既定の行")
        script.write_text(text.replace('else k = "document"\n', 'else k = "novel"\n'), encoding="utf-8")
        for paths, line in ((("src/a.ts", "docs/a.md"), "review_kinds=implementation,novel"),
                            (("docs/a.md",), "review_kinds=novel")):
            with self.subTest(paths=paths):
                self.git("reset", "-q", "--hard")
                self.git("clean", "-fdq")
                for path in paths:
                    self.write(path, "x\n")
                self.add()
                res = self.run_in(script, "--base", "HEAD")
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(self.size_line(), line)

    def test_no_line_when_numstat_is_empty(self):
        """バイナリだけの diff は numstat の行が無い。空の値（すべて gen）と区別して書かない."""
        (self.root / "img.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00binary")
        out = self.triage()
        self.assertEqual(self.kv(out, "## size").get("numstat"), "failed")
        self.assertIsNone(self.size_line())


class TriageSignalTest(DiffScriptTestBase):
    """観点判定シグナル（triage-guide `## 3`）と red-flags."""

    def digest(self, cwd: Path | None = None) -> str:
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD", cwd=cwd)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def sig(self, out: str, section: str) -> dict[str, int]:
        got = {}
        for line in self.section(out, section):
            parts = line.split("\t")
            if len(parts) >= 2 and parts[1].isdigit():
                got[parts[0]] = int(parts[1])
        return got

    def test_error_handling_is_detected_in_added_code(self):
        self.write("src/a.ts", "try {\n  run()\n} catch (e) {}\n")
        self.assertIn("error-handling", self.sig(self.digest(), "## focus-signals"))

    def test_signals_come_from_added_lines_not_from_removed_ones(self):
        self.write("src/a.ts", "try {\n  run()\n} catch (e) {}\n")
        self.add()
        self.git("commit", "-qm", "with try")
        self.write("src/a.ts", "plain()\n")
        self.assertNotIn("error-handling", self.sig(self.digest(), "## focus-signals"))

    def test_doc_prose_lines_count_text_bearing_md_lines_only(self):
        """語を持つ行だけを数える（空行・区切りのみの行は数えない）.

        **箇条書きは数える**（本文が箇条書きで書かれた doc が大半なので、除外すると
        件数がほとんど出なくなる）。
        """
        self.write("docs/g.md", "real prose line\n- list item\n\n---\n|---|---|\n> \n")
        self.write("src/a.ts", "const code = 1\n")
        got = self.sig(self.digest(), "## focus-signals")
        self.assertEqual(got.get("doc-prose-lines"), 2)

    def test_doc_prose_lines_ignore_code_files(self):
        self.write("src/a.ts", "const code = 1\nconst more = 2\n")
        self.assertNotIn("doc-prose-lines", self.sig(self.digest(), "## focus-signals"))

    def format_writes(self, out: str) -> list[str]:
        return [l for l in self.section(out, "## focus-signals") if l.startswith("format-write")]

    def test_format_write_fires_on_lines_that_write_values(self):
        """別の箇所で読まれる形式へ値を書く行（GitHub issue #709）。コメントと判定の変更が無くても出る."""
        for path, line in (
            ("a.py", "    f.write(text)"), ("a.py", 'with open(path, "w", encoding="utf-8") as f:'),
            ("a.py", "path.write_text(body)"), ("a.py", "body = json.dumps(row)"),
            ("a.py", "yaml.safe_dump(meta, f)"), ("a.py", "w = csv.writer(f)"), ("a.py", "q = urlencode(args)"),
            ("a.ts", "const body = JSON.stringify(row)"), ("a.ts", "await fs.writeFile(p, body)"),
            ("a.ts", "const doc = yaml.stringify(meta)"), ("a.ts", "go(`/list?q=${word}`)"),
            ("a.go", "b, err := json.Marshal(row)"), ("a.go", "os.WriteFile(name, b, 0o644)"),
            ("a.php", "file_put_contents($path, json_encode($row));"),
            ("a.py", 'cur.execute("INSERT INTO t (name) VALUES (?)", [name])'), ("a.ts", "await db.user.update({ data })"),
            ("a.sh", 'echo "title: $title" > "$out"'), ("a.sh", "cat > config.yml <<EOF"),
            ("a.sh", 'printf "%s" "$x" >> ~/.app/settings.json'), ("a.sh", "jq -n --arg t \"$t\" '{t: $t}'"),
            ("a.sh", 'echo "$x" | tee state'),
            ("a.py", "sys.stdout.write(json.dumps(row))"), ("a.ts", "process.stdout.write(JSON.stringify(row))"),
            ("a.go", "json.NewEncoder(w).Encode(row)"), ("a.go", "w := csv.NewWriter(f)"),
            ("a.go", 'fmt.Fprintf(f, "title: %s\\n", title)'), ("a.go", "f.WriteString(title)"),
            ("a.java", "Files.writeString(path, body);"), ("a.ts", 'localStorage.setItem("k", word)'),
            ("a.py", 'with path.open("w") as f:'), ("a.py", "print(title, file=f)"),
            ("a.ts", 'go("/list?q=" + word)'), ("a.py", 'cur.execute("insert into t values (?)", [name])'),
            ("a.sh", 'echo "title: $title" > $out'), ("a.sh", 'echo "title=$title" >> $GITHUB_OUTPUT'),
            ("a.sh", 'echo "title: $title" > $out || exit 1'), ("a.sh", 'echo "$x" > $dir/state'),
            ("a.sh", 'echo "$x" > ${out}.tmp'), ("a.sh", 'echo "$x" >> $1'), ("a.yml", 'run: echo "v=$v" >> $GITHUB_ENV'),
            ("hook", 'echo "$x" > $out'),
            ("a.sh", "body=$(jq --arg t \"$t\" -n '{t: $t}')"), ("a.sh", "jq --null-input '{t: 1}'"),
            ("a.sh", "jq -nc --arg t \"$t\" '{t: $t}'"), ("a.sh", 'echo "$x">"$out"'), ("a.sh", "cmd &> $out"),
            ("a.rb", 'File.open(path, "w:UTF-8") do |f|'), ("a.ts", "await fs.open(p, 'wx')"),
            ("Dockerfile.dev", 'RUN echo "port=$PORT" > /etc/app.conf'), ("rules.mk", "\tjq . in > out.json"),
            (".bashrc", 'echo "$x" > ~/.app.json'), (".bashrc", 'echo "$x" > $out'), ("a.py", 'rows.append(f"log: {path}")'),
            ("a.py", 'return f"---\\ntitle: {title}\\n---\\n"'), ("a.py", 'fm = "---\\ntitle: %s\\n" % title'),
            ("a.py", 'lines.append("title: " + title)'), ("a.py", 'out += f"{key}: {value}\\n"'),
            ("a.py", 'x = f"- title: {title}"'),
            ("a.py", "print(title, file=stdout_log)"), ("a.py", 'cur.execute("update t set name = ?", [name])'),
            ("a.py", 'lines.append(f"title: {title}")'), ("a.ts", "lines.push(`title: ${title}`)"),
            ("a.go", 'line := fmt.Sprintf("title: %s", title)'), ("a.ts", 'url.searchParams.set("q", word)'),
        ):
            with self.subTest(line=line):
                self.git("reset", "-q", "--hard")
                self.git("clean", "-fdq")
                self.write("src/" + path, line + "\n")
                out = self.digest()
                self.assertEqual(self.format_writes(out), ["format-write\t1\tsrc/" + path])
                self.assertFalse({"comment-accuracy", "behavior-change"} & set(self.sig(out, "## focus-signals")))

    def test_format_write_ignores_lines_that_do_not_write_a_format(self):
        for path, line in (
            ("src/a.py", "sys.stdout.write(text)"), ("src/a.ts", "process.stderr.write(text)"),
            ("src/a.py", 'print(f"title: {title}")'), ("src/a.py", 'with open(path, "r") as f:'),
            ("src/a.php", "$map = ['a' => $b, 'c' => \"$d\"];"), ("src/a.php", "$big = $a > $b;"),
            ("src/a.tsx", "const x = <p>${name}</p>"), ("src/a.sh", "run > /dev/null 2>&1"),
            ("src/a.sh", 'echo "failed: $x" >&2'), ("src/a.ts", "const a = b + 1"),
            ("src/a.py", "print(title, file=sys.stderr)"), ("src/a.go", 'fmt.Fprintln(os.Stderr, "failed", err)'),
            ("src/a.go", "os.Stdout.WriteString(title)"), ("src/a.php", "if ($a > $b) {"),
            ("src/a.php", "    && $a > $b"), ("src/a.php", "$c = $a >> $b;"), ("src/a.sh", "if [[ $a > $b ]]; then"),
            ("src/a.sh", "run 2> $err"), ("src/a.sh", "run >&2"), ("src/a.sh", 'if [[ "${a[0]}" > $b ]]; then'),
            ("src/a.sh", 'jq . "$f" && sed -n 1p x'), ("src/a.go", 'fmt.Fprintf(os.Stderr, "error: %v\\n", err)'),
            ("src/a.go", 'fmt.Printf("error: %v", err)'), ("src/a.py", 'sys.stderr.write(f"error: {e}")'),
            ("src/a.rs", 'eprintln!("error: {e}")'), ("src/a.py", 'print(f"missing file={path}")'),
            ("src/a.py", "print(title, file=self.stderr)"), ("src/a.go", "fmt.Fprintln(cmd.ErrOrStderr(), err)"),
            ("src/a.go", 'io.WriteString(os.Stderr, "failed")'), ("src/a.go", 'fmt.Fprintf(stderr, "failed")'),
            ("src/a.py", 'text = open(os.path.join(d, "abc.txt")).read()'), ("src/a.ts", "limit = n > process.env.MAX"),
            ("src/a.ts", "this.snackBar.open('Saved', 'action')"), ("src/a.sh", "jq -r .name in | sort -n"),
            ("src/a.py", 'logger.info(f"title: {title}")'), ("src/a.py", 'raise ValueError(f"title: {title}")'),
            ("tests/a.test.ts", "fs.writeFile(p, body)"), ("docs/a.md", "`json.dumps(row)` で書く"),
        ):
            with self.subTest(line=line):
                self.git("reset", "-q", "--hard")
                self.git("clean", "-fdq")
                self.write(path, line + "\n")
                self.assertEqual(self.format_writes(self.digest()), [])

    def test_format_write_ignores_removed_writes(self):
        self.assertEqual(self.format_writes(self._commit_then_rewrite("src/a.py", "f.write(text)\n", "pass\n")), [])

    def test_format_write_keeps_a_path_with_spaces_that_diff_slice_accepts(self):
        self.write("src/my util.py", "f.write(x)\n")
        out = self.digest()
        self.assertEqual(self.format_writes(out), ["format-write\t1\tsrc/my util.py"])
        self.assertIn("src/my util.py @@", "\n".join(self.section(out, "## hunks")))
        self.assertIn("test-quality\t1\tsrc/my util.py", self.section(out, "## focus-signals"))
        diff = re.search(r"(?m)^diff_file=(.*)$", out).group(1)
        res = subprocess.run(["bash", str(PLUGIN / "scripts/diff-slice.sh"), diff, "src/my util.py"],
                             capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("+f.write(x)", res.stdout)

    def test_format_write_lists_files_by_count_then_path(self):
        self.write("src/b.py", "f.write(x)\n")
        self.write("src/a.py", "f.write(x)\n")
        self.write("src/c.py", "f.write(x)\nf.write(y)\n")
        self.assertEqual(self.format_writes(self.digest()),
                         ["format-write\t2\tsrc/c.py", "format-write\t1\tsrc/a.py", "format-write\t1\tsrc/b.py"])

    def test_format_write_reports_how_many_files_it_left_out(self):
        for extra, tail in ((20, []), (22, ["format-write-omitted\t2\t-"])):
            with self.subTest(files=extra):
                self.git("reset", "-q", "--hard")
                self.git("clean", "-fdq")
                for i in range(extra):
                    self.write(f"src/f{i:02}.py", "f.write(x)\n")
                rows = self.format_writes(self.digest())
                self.assertEqual(rows[:20], [f"format-write\t1\tsrc/f{i:02}.py" for i in range(20)])
                self.assertEqual(rows[20:], tail)

    def _commit_then_rewrite(self, path: str, before: str, after: str) -> str:
        self.write(path, before)
        self.add()
        self.git("commit", "-qm", "base")
        self.write(path, after)
        return self.digest()

    def test_behavior_change_fires_when_an_existing_condition_is_rewritten(self):
        """既存の判定を書き換えた（消えた側に条件がある）ら出す（GitHub issue #269 の型 2）."""
        out = self._commit_then_rewrite("src/a.ts", "if (x > 0) {\n  run()\n}\n",
                                        "if (x >= 1 && y) {\n  run()\n}\n")
        self.assertEqual(self.sig(out, "## focus-signals").get("behavior-change"), 1)

    def test_behavior_change_counts_a_rewritten_return(self):
        out = self._commit_then_rewrite("src/a.ts", "  return a\n", "  return b\n")
        self.assertEqual(self.sig(out, "## focus-signals").get("behavior-change"), 1)

    def test_behavior_change_stays_silent_on_pure_additions(self):
        """黙る条件: 判定を足しただけ（古い前提を述べる記述が無い）."""
        self.write("src/a.ts", "if (x > 0) { run() }\nreturn y\n")
        self.assertNotIn("behavior-change", self.sig(self.digest(), "## focus-signals"))

    def test_behavior_change_stays_silent_on_rewritten_plain_lines(self):
        """黙る条件: 消えた行に判定が無い（`interface` / `iffy` の語中一致も拾わない）."""
        out = self._commit_then_rewrite("src/a.ts", "const iffy = returned\n", "const iffy = 2\n")
        self.assertNotIn("behavior-change", self.sig(out, "## focus-signals"))

    def test_behavior_change_ignores_tests_and_docs(self):
        """テスト・doc の書き換えはコードの判定ではない."""
        self.write("src/a.test.ts", "if (x) {}\n")
        self.write("docs/g.md", "if x == 1 then y\n")
        self.add()
        self.git("commit", "-qm", "base")
        self.write("src/a.test.ts", "plain()\n")
        self.write("docs/g.md", "plain\n")
        self.assertNotIn("behavior-change", self.sig(self.digest(), "## focus-signals"))

    def test_doc_only_is_1_when_every_file_is_a_doc(self):
        """doc だけの diff で実効の報告閾値を MINOR に下げる判定（GitHub issue #275）."""
        self.write("docs/spec.md", "rule\n")
        self.write("README.md", "intro\n")
        self.assertEqual(self.kv(self.digest(), "## size").get("doc_only"), "1")

    def test_doc_only_is_0_with_any_non_doc_file(self):
        for extra in ("src/a.ts", "tests/a.test.ts", "package-lock.json"):
            with self.subTest(extra=extra):
                self.write("docs/spec.md", "rule\n")
                f = self.write(extra, "x\n")
                self.assertEqual(self.kv(self.digest(), "## size").get("doc_only"), "0")
                f.unlink()

    def _size_file(self) -> Path:
        proc = subprocess.run(
            ["bash", "-c", '. "$1/scripts/lib/review-paths.sh"; review_paths_init ""; review_path size',
             "_", str(PLUGIN)], cwd=str(self.root), capture_output=True, text=True, env=self._env())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return Path(proc.stdout.strip())

    def test_doc_only_is_handed_to_publish(self):
        """publish が報告閾値の出どころを決めるのに使う（GitHub issue #277）。前回の値は残さない."""
        # TMPDIR がリポジトリの中にあり、2 回目の digest が 1 回目の一時ファイルを `add -A` で拾わないように
        with open(self.root / ".git" / "info" / "exclude", "a", encoding="utf-8") as f:
            f.write("tmp/\n")
        size = self._size_file()
        self.write("docs/spec.md", "rule\n")
        self.digest()
        self.assertEqual(self.without_tree(size.read_text(encoding="utf-8")),
                         "doc_only=1\nreview_kinds=document\nscope_mode=full\n")
        self.write("src/a.ts", "x\n")
        self.digest()
        self.assertEqual(self.without_tree(size.read_text(encoding="utf-8")),
                         "doc_only=0\nreview_kinds=implementation,document\nscope_mode=full\n")

    # ---- 実効報告閾値（`## threshold` / GitHub issue #657）----------------------------
    # 期待値は orchestration-guide `## 2` の規則からテスト側で書く（lib の関数で作らない）

    def _user_threshold(self, value: str) -> None:
        d = self.review_config / "cc-config"
        d.mkdir(exist_ok=True)
        (d / "settings.json").write_text(json.dumps(
            {"pluginConfigs": {"code-review@m": {"options": {"review_severity_threshold": value}}}}),
            encoding="utf-8")

    def _pr_digest(self) -> str:
        """`--pr` の経路（review）。gh は stub で、diff の規模は `main...HEAD` の numstat から数える."""
        self.git("branch", "-M", "main")
        self.git("switch", "-qc", "feat")
        self.add()
        self.git("commit", "-qm", "change")
        bin_dir = self.root / "tmp" / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        stub = bin_dir / "gh"
        stub.write_text('#!/bin/sh\ncase "$2" in view) echo main ;; diff) printf "diff --git a/x b/x\\n" ;; esac\n',
                        encoding="utf-8")
        stub.chmod(0o755)
        env = self._env()
        env["PATH"] = "%s:%s" % (bin_dir, env["PATH"])
        res = self.run_in(TRIAGE, "--pr", "1", env=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def test_threshold_of_a_default_self_review_is_minor(self):
        """self-review の既定は diff の種類を問わず MINOR（#297）。review の既定の MAJOR を当てない."""
        # TMPDIR がリポジトリの中にあり、`add -A` が一時ファイルを拾うと doc だけの diff にならない
        with open(self.root / ".git" / "info" / "exclude", "a", encoding="utf-8") as f:
            f.write("tmp/\n")
        for path in ("src/a.ts", "docs/spec.md"):
            with self.subTest(path=path):
                f = self.write(path, "x\n")
                out = self.digest()
                self.assertEqual(self.kv(out, "## size")["doc_only"], "1" if path.endswith(".md") else "0")
                self.assertEqual(self.kv(out, "## threshold"),
                                 {"severity_threshold": "MINOR", "severity_threshold_source": "default"})
                f.unlink()

    def test_threshold_of_a_self_review_follows_user_config(self):
        self._user_threshold("MAJOR")
        self.write("src/a.ts", "x\n")
        self.assertEqual(self.kv(self.digest(), "## threshold"),
                         {"severity_threshold": "MAJOR", "severity_threshold_source": "user_config"})

    def test_threshold_ignores_an_unreadable_user_config(self):
        """語彙外の値・JSON でない settings は未設定と同じ（publish と同じ読み方）."""
        d = self.review_config / "cc-config"
        d.mkdir(exist_ok=True)
        self.write("src/a.ts", "x\n")
        for body in ('{"pluginConfigs": {"code-review@m": {"options": {"review_severity_threshold": "major"}}}}',
                     "{not json"):
            with self.subTest(body=body):
                (d / "settings.json").write_text(body, encoding="utf-8")
                self.assertEqual(self.kv(self.digest(), "## threshold"),
                                 {"severity_threshold": "MINOR", "severity_threshold_source": "default"})

    def test_threshold_of_a_doc_only_review_is_lowered_to_minor(self):
        """review は doc だけの diff で既定の MAJOR を MINOR に下げる（#275）."""
        self.write("docs/spec.md", "rule\n")
        self.assertEqual(self.kv(self._pr_digest(), "## threshold"),
                         {"severity_threshold": "MINOR", "severity_threshold_source": "doc_only"})

    def test_threshold_of_a_review_lowers_an_explicit_major_on_docs(self):
        """明示した MAJOR も既定と同じに下げる（出どころは doc_only）."""
        self._user_threshold("MAJOR")
        self.write("docs/spec.md", "rule\n")
        self.assertEqual(self.kv(self._pr_digest(), "## threshold"),
                         {"severity_threshold": "MINOR", "severity_threshold_source": "doc_only"})

    def test_threshold_of_a_review_on_code_stays_major(self):
        self.write("docs/spec.md", "rule\n")
        self.write("src/a.ts", "x\n")
        self.assertEqual(self.kv(self._pr_digest(), "## threshold"),
                         {"severity_threshold": "MAJOR", "severity_threshold_source": "default"})

    def test_threshold_of_a_review_keeps_an_explicit_critical_on_docs(self):
        """明示した MAJOR 以外の値は doc だけの diff でも下げない."""
        self._user_threshold("CRITICAL")
        self.write("docs/spec.md", "rule\n")
        self.assertEqual(self.kv(self._pr_digest(), "## threshold"),
                         {"severity_threshold": "CRITICAL", "severity_threshold_source": "user_config"})

    def test_threshold_cli_rejects_malformed_arguments(self):
        """引数の数・サブコマンド・skill のどれかが違えば usage を出して exit 2（triage は節ごと出さない側に倒れる）."""
        lib = PLUGIN / "scripts" / "lib" / "severity_threshold.py"
        settings = str(self.root / "none.json")
        for args in (["effective", settings, "0"],
                     ["effective", settings, "0", "review", "extra"],
                     ["other", settings, "0", "review"],
                     ["effective", settings, "0", "pr"]):
            with self.subTest(args=args):
                res = subprocess.run(["python3", str(lib), *args], capture_output=True, text=True,
                                     env=self._env(), timeout=30)
                self.assertEqual(res.returncode, 2, res.stdout)
                self.assertEqual(res.stdout, "")
                self.assertIn("usage:", res.stderr)

    def test_ui_quality_fires_on_locale_files(self):
        """文言だけを変える diff でも ui-quality を起動する（GitHub issue #272）."""
        for path in ("locales/ja.json", "src/i18n/en.yml", "app-x/locale/ja.json", "public/messages/ja.json"):
            with self.subTest(path=path):
                f = self.write(path, '{"tip": "上位の設定を継承します"}\n')
                self.git("add", "-N", path)
                self.assertIn("ui-quality", self.sig(self.digest(), "## focus-signals"))
                self.git("rm", "-q", "--cached", path)
                f.unlink()  # 次の subTest に残さない（前のファイルで当たったと取り違えない）

    def test_ui_quality_stays_silent_on_lookalike_names(self):
        """黙る条件: ディレクトリでない `messages.ts` / 語中の `mylocales/` は文言ファイルとみなさない."""
        self.write("src/messages.ts", "export const a = 1\n")
        self.write("src/mylocales/x.json", "{}\n")
        self.assertNotIn("ui-quality", self.sig(self.digest(), "## focus-signals"))

    def test_doc_rewritten_lines_count_removed_prose_in_md(self):
        """既存の節を書き換えた行数（消えた側の語を持つ行。区切りだけの行は数えない / #269 の型 3）."""
        out = self._commit_then_rewrite("docs/spec.md", "rule one\nrule two\n---\nkeep\n",
                                        "rule ONE\nrule TWO\n\nkeep\n")
        self.assertEqual(self.sig(out, "## focus-signals").get("doc-rewritten-lines"), 2)

    def test_doc_rewritten_lines_stay_silent_on_appends(self):
        out = self._commit_then_rewrite("docs/spec.md", "rule one\n", "rule one\nrule two\n")
        self.assertNotIn("doc-rewritten-lines", self.sig(out, "## focus-signals"))

    def test_layer_signal_fires_when_agents_md_names_a_directory_role(self):
        """ディレクトリ名と役割語が同じ行にあれば、層の規約が文書化されているとみなす（#261）."""
        self.write("AGENTS.md", "- usecase/ は 1 ファイル = 1 行為に限る。判定ロジックは domain/ に置く\n")
        self.write("src/a.ts", "const x = 1\n")
        got = self.sig(self.digest(), "## focus-signals")
        self.assertEqual(got.get("layer-responsibility"), 1)

    def test_layer_signal_stays_silent_without_a_directory_role(self):
        """黙る条件: 役割語だけ・ディレクトリ名だけ・`階層` の行では出さない."""
        self.write("AGENTS.md", "責務を明確にする\nsrc/ を見よ\ndocs/ の情報階層を整える\n")
        self.write("src/a.ts", "const x = 1\n")
        self.assertNotIn("layer-responsibility", self.sig(self.digest(), "## focus-signals"))

    def test_layer_signal_reads_japanese_the_same_in_any_locale(self):
        """「共通層」の行は数え、「階層」だけの行は数えない。バイト単位で読むロケールでも同じ（GitHub issue #792）."""
        self.write("AGENTS.md", "- shared/ は共通層\n- docs/ の情報階層を整える\n- docs/ の階層は domain/ 層と別\n")
        self.write("src/a.ts", "const x = 1\n")
        self.add()
        for locale in ("en_US.UTF-8", "C.UTF-8", "C"):
            with self.subTest(locale=locale):
                res = self.run_in(TRIAGE, "--base", "HEAD", env={**self._env(), "LC_ALL": locale})
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(self.sig(res.stdout, "## focus-signals").get("layer-responsibility"), 2)

    def test_full_width_space_and_nbsp_are_read_as_blank_in_any_locale(self):
        """全角スペースと NBSP の字下げの後のコメントを数え、それだけの行は語を持つ行に数えない."""
        self.write("a.ts", "　// 上限\n\u00a0// 下限\n")
        self.write("rfc/g.md", "　\n\u00a0\n本文\n")
        self.add()
        for locale in ("en_US.UTF-8", "C.UTF-8", "C"):
            with self.subTest(locale=locale):
                res = self.run_in(TRIAGE, "--base", "HEAD", env={**self._env(), "LC_ALL": locale})
                self.assertEqual(res.returncode, 0, res.stderr)
                got = self.sig(res.stdout, "## focus-signals")
                self.assertEqual(got.get("comment-accuracy"), 2)
                self.assertEqual(got.get("doc-prose-lines"), 1)
                self.assertIn("1\trfc/g.md", self.section(res.stdout, "## decision-docs"))

    def test_layer_signal_stays_silent_without_core_changes(self):
        """doc だけの変更には照合するコードが無いので出さない."""
        self.write("AGENTS.md", "- usecase/ に判定ロジックを置かない\n")
        self.write("docs/g.md", "prose\n")
        self.assertNotIn("layer-responsibility", self.sig(self.digest(), "## focus-signals"))

    def test_layer_signal_counts_rules_across_nested_agents_md(self):
        """件数は変更ファイルの祖先にある AGENTS.md / CLAUDE.md の合算、根拠は `## agents-md` の並びで最初に当たった 1 件（下位ディレクトリが先）."""
        self.write("AGENTS.md", "- server/ の責務はドメイン判断\n")
        self.write("src/CLAUDE.md", "- features/ から server/ を import しない\n- shared/ の役割は型だけ\n")
        self.write("src/a.ts", "const x = 1\n")
        rows = {l.split("\t")[0]: l.split("\t")[1:] for l in
                self.section(self.digest(), "## focus-signals") if l.count("\t") == 2}
        self.assertEqual(rows.get("layer-responsibility"), ["3", "src/CLAUDE.md"])

    def test_layer_signal_evidence_skips_agents_md_without_rules(self):
        """根拠には当たりのあるファイルを出す。並びで先にある src/CLAUDE.md が 0 件なら AGENTS.md."""
        self.write("AGENTS.md", "- server/ の責務はドメイン判断\n")
        self.write("src/CLAUDE.md", "テストを書く\n")
        self.write("src/a.ts", "const x = 1\n")
        rows = {l.split("\t")[0]: l.split("\t")[1:] for l in
                self.section(self.digest(), "## focus-signals") if l.count("\t") == 2}
        self.assertEqual(rows.get("layer-responsibility"), ["1", "AGENTS.md"])

    @staticmethod
    def _pattern_min_files() -> int:
        """triage-guide `## 3` の表の pattern-consistency 行から閾値を読む（スクリプトの値から作らない）."""
        row = next(l for l in GUIDE.read_text(encoding="utf-8").splitlines()
                   if l.startswith("| pattern-consistency |"))
        m = re.search(r">= (\d+)", row)
        assert m, row
        return int(m.group(1))

    def test_pattern_min_files_matches_the_triage_guide_table(self):
        """閾値は表の複製。表だけ直すとシグナルが古い閾値で出続ける（GitHub issue #295）."""
        m = re.search(r"^PATTERN_MIN_FILES=(\d+)$", TRIAGE.read_text(encoding="utf-8"), re.M)
        self.assertIsNotNone(m)
        self.assertEqual(int(m.group(1)), self._pattern_min_files())

    def test_pattern_consistency_fires_at_the_threshold_counting_core_and_tests(self):
        """コードの変更ファイル（core と test）が閾値に達したら出す。件数は数えたファイル数（#295）."""
        n = self._pattern_min_files()
        for i in range(n - 2):
            self.write("src/f%d.ts" % i, "x\n")
        self.write("src/a.test.ts", "t\n")
        self.write("tests/b.py", "t\n")
        self.assertEqual(self.sig(self.digest(), "## focus-signals").get("pattern-consistency"), n)

    def test_pattern_consistency_stays_silent_below_the_threshold_regardless_of_docs(self):
        """黙る条件: コードが閾値の 1 つ手前なら、doc や生成物がいくつあっても出さない."""
        n = self._pattern_min_files()
        for i in range(n - 1):
            self.write("src/f%d.ts" % i, "x\n")
        for i in range(5):
            self.write("docs/d%d.md" % i, "prose\n")
        self.write("package-lock.json", "{}\n")
        self.assertNotIn("pattern-consistency", self.sig(self.digest(), "## focus-signals"))

    def _rows(self, out: str) -> dict[str, list[str]]:
        return {l.split("\t")[0]: l.split("\t")[1:] for l in
                self.section(out, "## focus-signals") if l.count("\t") == 2}

    def test_import_added_counts_imports_added_to_core_files(self):
        """core のファイルに足した import 文を数える。根拠は最初に当たった core のファイル（GitHub issue #606）.

        言語ごとの形を 1 本ずつ置く。`'` の import は単一引用符の組み立ての番人、`use \\` は角括弧の中の
        `\\` の番人。並びで先に来るテストファイルが根拠にならないこと（stream を core に絞っていること）も見る
        """
        self.write("app/__tests__/v.test.ts", "import x from 'y'\n")
        self.write("app/views.py", "from .impl import FooImpl\nimport os\n")
        self.write("src/main.ts", "import './polyfill'\n")
        self.write("src/controller/user.ts", "import { UserService } from '../service/user'\n")
        self.write("src/App.java", "import com.example.service.impl.FooServiceImpl;\n")
        self.write("src/a.php", "use App\\Service\\Foo;\nuse \\Vendor\\Pkg;\n")
        self.write("src/lib.rs", "use std::io;\n")
        self.write("src/a.c", "#include <stdio.h>\n")
        self.write("src/b.js", "const fs = require('fs')\n")
        self.write("src/c.rb", "require_relative 'helper'\n")
        self.write("src/d.js", "require('./setup')\n")
        self.write("src/e.rb", "require \"json\"\n")
        self.write("src/f.go", "import (\n")
        self.write("src/g.cs", "using System.Text;\n")
        self.write("src/h.ts", "export { a } from './a'\n")
        self.write("src/i.js", "module.exports = require('./x')\n")
        self.write("src/j.rs", "pub use crate::x::Y;\n")
        self.write("src/k.cs", "global using System;\n")
        self.write("src/l.js", "} = require('./z')\n")
        self.write("src/m.php", "require_once 'a.php';\n")
        self.assertEqual(self._rows(self.digest()).get("import-added"), ["21", "app/views.py"])

    def test_import_added_stays_silent_on_test_doc_and_generated_files(self):
        """黙る条件: テスト・doc・生成物の import は数えない（core の変更が import を持たない）."""
        self.write("src/a.test.ts", "import x from 'y'\n")
        self.write("tests/test_a.py", "import os\n")
        self.write("docs/g.md", "import x from 'y'\n")
        self.write("README.md", "from a import b\n")
        self.write("dist/bundle.js", "import a from 'b'\n")
        self.write("vendor/lib/x.go", "import \"fmt\"\n")
        self.write("src/a.ts", "const x = 1\n")
        self.assertNotIn("import-added", self.sig(self.digest(), "## focus-signals"))

    def test_import_added_stays_silent_on_lines_that_only_mention_import(self):
        """黙る条件: 文字列・コメントの中の import と、import / use / from / require を語の一部に持つ行."""
        self.write("src/a.ts", "\n".join([
            "const msg = \"import foo from 'bar'\"",
            "print(\"from a import b\")",
            "// import x from 'y'",
            "# from x import y",
            "/* import z */",
            " * import y",
            "important(x)",
            "imported = 1",
            "importlib.reload(m)",
            "importScripts('a')",
            "fromage = 1",
            "from_date = x",
            "\"use strict\"",
            "useEffect(() => {})",
            "user.reuse(y)",
            "requires(x)",
            "# 代入の右辺の require( だけを数える",
            "check(x) // falls back to require('y')",
            "// const x = require('y')",
            "if (a == require('b')) {}",
            "x === require('z')",
            "using (var r = open()) {}",
            "using var r = open();",
            "using var r = pool;",
            "export const q = \"select a from 'users'\"",
            "include Comparable",
            "export const a = 1",
        ]) + "\n")
        self.assertNotIn("import-added", self.sig(self.digest(), "## focus-signals"))

    def test_import_added_stays_silent_on_removed_imports(self):
        """黙る条件: import を消しただけ（足した依存の向きが無い）."""
        out = self._commit_then_rewrite("src/a.ts", "import a from 'a'\nrun()\n", "run()\n")
        self.assertNotIn("import-added", self.sig(out, "## focus-signals"))

    def test_import_added_is_named_in_the_pattern_consistency_row(self):
        """シグナルの名前は表の起動条件と揃える。片方だけ直すと観点が起動しなくなる（#606）."""
        row = next(l for l in GUIDE.read_text(encoding="utf-8").splitlines()
                   if l.startswith("| pattern-consistency |"))
        self.assertIn("`import-added`", row)
        self.assertRegex(TRIAGE.read_text(encoding="utf-8"), r"(?m)^\s*sig import-added\s")

    def test_test_quality_fires_on_a_new_source_file_without_test_changes(self):
        """表の 2 つ目の条件: 新規ソースがあってテストの変更が 0（#295 で見つかった欠け）."""
        self.write("src/feature.ts", "export function run() { return 1 }\n")
        rows = {l.split("\t")[0]: l.split("\t")[1:] for l in
                self.section(self.digest(), "## focus-signals") if l.count("\t") == 2}
        self.assertEqual(rows.get("test-quality"), ["1", "src/feature.ts"])

    def test_test_quality_stays_silent_on_new_config_and_type_files(self):
        """黙る条件: 設定・型定義だけの新規ファイルは振る舞いを持たない."""
        for path in ("config/app.json", "src/settings.yaml", "src/global.d.ts", "src/types.ts",
                     "src/types/user.ts", "vite.config.ts", ".env.example", "docs/new.md"):
            self.write(path, "x\n")
        self.assertNotIn("test-quality", self.sig(self.digest(), "## focus-signals"))

    def test_test_quality_stays_silent_on_modified_source_without_tests(self):
        """黙る条件: 既存のソースを変えただけでは新規ソースに当たらない."""
        self.write("src/feature.ts", "a\n")
        self.add()
        self.git("commit", "-qm", "base")
        self.write("src/feature.ts", "b\n")
        self.assertNotIn("test-quality", self.sig(self.digest(), "## focus-signals"))

    def test_test_quality_counts_new_source_only_once_with_test_changes(self):
        """テストの変更があれば paths のシグナルだけが出る（新規ソースの分を足さない）."""
        self.write("src/feature.ts", "export const a = 1\n")
        self.write("src/feature.test.ts", "test()\n")
        self.assertEqual(self.sig(self.digest(), "## focus-signals").get("test-quality"), 1)

    def test_performance_and_api_design_fire_on_their_directories(self):
        """表の「DB・キャッシュ・キュー・ワーカー」と「API・ルート・コントローラ・proto」のパス（#295）."""
        self.write("src/workers/sync.ts", "x\n")
        self.write("src/routes/user.ts", "x\n")
        got = self.sig(self.digest(), "## focus-signals")
        self.assertIn("performance", got)
        self.assertIn("api-design", got)

    def test_performance_and_api_design_ignore_doc_and_test_directories(self):
        """黙る条件: `docs/api/` のような doc・テストの置き場所の名前では起こさない."""
        self.write("docs/api/guide.md", "prose\n")
        self.write("tests/db/fixture.py", "x\n")
        got = self.sig(self.digest(), "## focus-signals")
        self.assertNotIn("performance", got)
        self.assertNotIn("api-design", got)

    # 表の観点のうち、diff からは決まらないもの（常時必須・仕様ソースの有無）。
    # ここに足すときは triage-guide.md `## 3` の観点判定表の該当行も直す
    NOT_FROM_DIFF = {"bug-detection", "claude-md-compliance", "spec-compliance"}

    def _table_focus_keys(self) -> set[str]:
        lines = GUIDE.read_text(encoding="utf-8").splitlines()
        start = lines.index("### reviewer の観点判定")
        keys = set()
        for line in lines[start + 1:]:
            if line.startswith("### "):
                break
            m = re.match(r"\| ([a-z][a-z-]+) \|", line)
            if m:
                keys.add(m.group(1))
        return keys

    def test_every_table_focus_has_a_signal(self):
        """観点判定表のどの行も、条件を満たす diff で `## focus-signals` に出る（GitHub issue #295）.

        出ない行があると「ヒット数 0 の観点は出力に現れない＝条件不成立」の読み方で黙って落ちる。
        表に行を足したら、シグナルを足すか `NOT_FROM_DIFF` に入れる（このテストがそれを迫る）。
        """
        keys = self._table_focus_keys()
        self.assertTrue(self.NOT_FROM_DIFF <= keys, self.NOT_FROM_DIFF - keys)
        self.write("AGENTS.md", "- usecase/ は 1 行為。判定は domain/ に置く\n")
        self.write("README.md", "intro\n")
        self.write("package.json", "{}\n")
        self.write("migrations/001.sql", "create table t (id int);\n")
        self.write(".env.example", "A=1\n")
        self.write("src/utils/u.ts", "// helper\nexport type U = { a: number }\n")
        self.write("src/a.ts", "try {\n  q('SELECT 1', password)\n} catch (e) {}\nrouter.get('/x')\n")
        self.write("src/components/B.tsx", "export const B = () => null\n")
        self.write("src/a.test.ts", "test()\n")
        for i in range(self._pattern_min_files()):
            self.write("src/p%d.ts" % i, "x\n")
        got = set(self.sig(self.digest(), "## focus-signals"))
        self.assertEqual(sorted(keys - self.NOT_FROM_DIFF - got), [])

    def test_guardrail_bypass_pattern_starting_with_dash_is_detected(self):
        """`--no-verify` は grep のオプションに見える。`-e` で渡していないと黙って 0 件になる."""
        self.write("src/a.ts", 'run("git commit --no-verify")\n')
        self.assertIn("specialist-guardrail-bypass", self.sig(self.digest(), "## red-flags"))

    def test_injection_and_destructive_patterns_are_detected(self):
        self.write("src/a.ts", "child_process.execSync(cmd)\nfs.rmSync(dir)\n")
        got = self.sig(self.digest(), "## red-flags")
        self.assertIn("specialist-injection", got)
        self.assertIn("specialist-destructive-op", got)

    def test_surface_signals_are_detected(self):
        self.write("src/a.ts", "await db.insert(row)\nconst amount = 1\nif (isAdmin) {}\n")
        got = self.sig(self.digest(), "## surface")
        self.assertEqual(sorted(got), ["authz", "db-write", "money-numeric"])

    def test_path_based_signal_reports_the_matching_file_as_evidence(self):
        self.write("src/components/Button.tsx", "export const B = () => null\n")
        rows = {l.split("\t")[0]: l.split("\t")[2] for l in
                self.section(self.digest(), "## focus-signals") if l.count("\t") == 2}
        self.assertEqual(rows.get("ui-quality"), "src/components/Button.tsx")

    def test_hunks_exclude_non_core_files(self):
        self.write("src/a.ts", "x\n")
        self.write("docs/g.md", "y\n")
        self.write("src/b.test.ts", "z\n")
        hunks = "\n".join(self.section(self.digest(), "## hunks"))
        self.assertIn("src/a.ts", hunks)
        self.assertNotIn("docs/g.md", hunks)
        self.assertNotIn("src/b.test.ts", hunks)

    def test_issue_ids_are_extracted_from_the_branch_name(self):
        self.git("checkout", "-q", "-b", "feat/ENG-123-thing")
        self.write("src/a.ts", "x\n")
        self.assertIn("ENG-123", self.section(self.digest(), "## issue-ids"))

    def test_lowercase_ids_are_not_extracted(self):
        # `utf-8` / `sha-1` を Issue ID として拾わない（GitHub issue #107）
        self.git("checkout", "-q", "-b", "fix/utf-8-and-sha-1")
        self.write("src/a.ts", "x\n")
        self.assertEqual(self.section(self.digest(), "## issue-ids"), [])

    def test_staged_mode_ignores_unstaged_changes(self):
        self.write("src/staged.ts", "x\n")
        self.add()
        self.write("src/unstaged.ts", "y\n")
        res = self.run_in(TRIAGE, "--base", "HEAD", "--staged")
        self.assertEqual(res.returncode, 0, res.stderr)
        files = "\n".join(self.section(res.stdout, "## files"))
        self.assertIn("src/staged.ts", files)
        self.assertNotIn("src/unstaged.ts", files)


class TriageDecisionDocsTest(DiffScriptTestBase):
    """`## decision-docs`: design-review に渡す決定系 doc の列挙と design-doc の有効判定（GitHub issue #334）."""

    def setUp(self) -> None:
        super().setUp()
        # 開発機の ~/.claude/settings.json（design-doc が有効）を読ませない
        self.home = self.root / "home"
        (self.home / ".claude").mkdir(parents=True)

    def digest(self) -> str:
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD", env=self._env(HOME=str(self.home)))
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def docs(self, out: str) -> list[tuple[int, str]]:
        rows = []
        for line in self.section(out, "## decision-docs"):
            n, sep, p = line.partition("\t")
            if sep:
                rows.append((int(n), p))
        return rows

    def test_lists_docs_under_decision_paths(self):
        for p in ("docs/rfcs/001.md", "docs/rfc/a.md", "adr/0001.md", "x/adrs/b.md",
                  "docs/decisions/c.md", "notes/decision/d.md", ".claude/designs/e.md"):
            self.write(p, "body\n")
        got = {p for _, p in self.docs(self.digest())}
        self.assertEqual(got, {"docs/rfcs/001.md", "docs/rfc/a.md", "adr/0001.md", "x/adrs/b.md",
                               "docs/decisions/c.md", "notes/decision/d.md", ".claude/designs/e.md"})

    def test_stays_silent_on_lookalike_paths_and_non_md(self):
        """黙る条件: 語中の一致（`myadr/` `rfcsx/`）・md でないファイル・ふつうの doc."""
        self.write("docs/myadr/a.md", "body\n")
        self.write("docs/rfcsx/b.md", "body\n")
        self.write("src/adr/c.ts", "export const a = 1\n")
        # doc に分類される md 以外（`.md` の絞り込みにだけ当たる入力）
        self.write("docs/adr/x.txt", "body\n")
        self.write("docs/guide.md", "body\n")
        self.assertEqual(self.docs(self.digest()), [])

    def test_lists_paths_with_spaces(self):
        """`diff --git` 行の空白区切りでは割れるパスも、`+++ b/` の行から取る."""
        self.write("docs/adr/with space.md", "one\ntwo\n")
        self.assertEqual(self.docs(self.digest()), [(2, "docs/adr/with space.md")])

    def test_reads_crlf_frontmatter(self):
        self.write("docs/x/crlf.md", "---\r\ntype: rfc\r\n---\r\nbody\r\n")
        self.assertEqual([p for _, p in self.docs(self.digest())], ["docs/x/crlf.md"])

    def test_reports_the_total_beyond_the_10_listed(self):
        """一覧は 10 件で切り、総数を別の行で出す（guide の「ほか N 件」に使う）."""
        for i in range(12):
            self.write("adr/%02d.md" % i, "body\n")
        out = self.digest()
        self.assertEqual(len(self.docs(out)), 10)
        self.assertEqual(self.kv(out, "## decision-docs").get("decision_docs_total"), "12")

    def test_lists_docs_whose_frontmatter_type_is_rfc_or_adr(self):
        self.write("docs/x/a.md", "---\ntitle: t\ntype: RFC\n---\nbody\n")
        self.write("docs/x/b.md", "---\ntype: \"adr\"\n---\nbody\n")
        got = {p for _, p in self.docs(self.digest())}
        self.assertEqual(got, {"docs/x/a.md", "docs/x/b.md"})

    def test_ignores_type_lines_outside_the_frontmatter(self):
        """黙る条件: frontmatter が無い・frontmatter の外の `type: rfc`・ほかの type."""
        self.write("docs/x/a.md", "type: rfc\nbody\n")
        self.write("docs/x/b.md", "---\ntitle: t\n---\ntype: adr\n")
        self.write("docs/x/c.md", "---\ntype: guide\n---\nbody\n")
        self.assertEqual(self.docs(self.digest()), [])

    def test_counts_added_word_lines_and_sorts_by_count(self):
        """語を持つ追加行だけを数え、多い順に並べる（design-review-guide の閾値と 2 件の上限に使う）."""
        self.write("adr/small.md", "one\n\n---\n")
        self.write("adr/large.md", "one\ntwo\nthree\n")
        self.assertEqual(self.docs(self.digest()), [(3, "adr/large.md"), (1, "adr/small.md")])

    def test_stays_silent_when_only_removing_lines(self):
        """黙る条件: 足した語が無い（削除だけの変更には決定の質を問う相手が無い）."""
        self.write("adr/a.md", "one\ntwo\n")
        self.add()
        self.git("commit", "-qm", "base")
        self.write("adr/a.md", "one\n")
        self.assertEqual(self.docs(self.digest()), [])

    def test_decision_paths_count_as_high_value_docs_for_doc_substance(self):
        """決定系 doc のパスは doc-substance の高価値 doc に入る（`.claude/adr/` 以外の RFC / ADR も）."""
        for p in ("docs/rfcs/a.md", "docs/adr/b.md", "decisions/c.md"):
            with self.subTest(path=p):
                f = self.write(p, "body\n")
                out = self.digest()
                self.assertIn("doc-substance", [l.split("\t")[0] for l in self.section(out, "## focus-signals")])
                self.git("rm", "-q", "--cached", p)
                f.unlink()

    def test_frontmatter_decision_docs_count_as_high_value_docs(self):
        """パスで判定できない決定系 doc（frontmatter の type だけ）も doc-substance の高価値 doc に入る."""
        self.write("docs/x/a.md", "---\ntype: adr\n---\nbody\n")
        out = self.digest()
        self.assertIn("doc-substance", [l.split("\t")[0] for l in self.section(out, "## focus-signals")])

    def test_code_under_decision_like_dirs_does_not_wake_doc_substance(self):
        """黙る条件: `decisions/` `rfc/` という名前のコードのディレクトリは doc ではない."""
        self.write("src/decisions/engine.ts", "export const a = 1\n")
        self.write("src/rfc/parser.py", "x = 1\n")
        out = self.digest()
        self.assertNotIn("doc-substance", [l.split("\t")[0] for l in self.section(out, "## focus-signals")])

    def _design_doc(self) -> str:
        self.write("src/a.ts", "x\n")  # diff を空にしない（空だと triage-signals は FATAL で止まる）
        return self.kv(self.digest(), "## decision-docs").get("design_doc", "")

    def test_design_doc_is_0_without_settings(self):
        self.assertEqual(self._design_doc(), "0")

    def test_design_doc_is_1_when_enabled_in_user_settings(self):
        (self.home / ".claude" / "settings.json").write_text(
            '{"enabledPlugins": {"design-doc@m": true}}', encoding="utf-8")
        self.assertEqual(self._design_doc(), "1")

    def test_project_local_setting_overrides_user_setting(self):
        """優先順位の高い設定から見て、最初に値を持つファイルで決める."""
        (self.home / ".claude" / "settings.json").write_text(
            '{"enabledPlugins": {"design-doc@m": true}}', encoding="utf-8")
        self.write(".claude/settings.local.json", '{"enabledPlugins": {"design-doc@m": false}}')
        self.assertEqual(self._design_doc(), "0")


class TriageExplorerSignalTest(DiffScriptTestBase):
    """`shared-module` の importers 概数（旧版の explorer の下限判定に使った / GitHub issue #122）.

    **誤差は両方向に出る**前提の粗い近似だが、「数えられなかった」を 0 に潰さないことが
    要求仕様（0 だと「呼び出し元が無い」と読めてしまう）。
    """

    def rows(self) -> dict[str, str]:
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD")
        self.assertEqual(res.returncode, 0, res.stderr)
        got = {}
        for line in self.section(res.stdout, "## explorer-signals"):
            if line.startswith("shared-module\t"):
                body = line.split("\t", 1)[1]
                path, _, rest = body.partition(" (importers: ")
                got[path] = rest.rstrip(")")
        return got

    def test_zero_importers_is_reported_as_zero_not_unknown(self):
        """`git grep` の rc=1（該当なし）は「0 件」。`?`（数えられない）と区別する."""
        self.write("lib/lonely.ts", "export const x = 1\n")
        self.assertEqual(self.rows().get("lib/lonely.ts"), "0")

    def test_importers_are_counted_excluding_the_file_itself(self):
        self.write("lib/shared.ts", "export const x = 1\n")
        self.write("app/one.ts", "import { x } from '../lib/shared'\n")
        self.write("app/two.ts", "import { x } from '../lib/shared'\n")
        self.add()
        self.git("commit", "-qm", "importers")
        self.write("lib/shared.ts", "export const x = 2\n")
        self.assertEqual(self.rows().get("lib/shared.ts"), "2")

    def test_short_basenames_are_not_counted_at_all(self):
        """3 文字未満（`db` 等）は word 一致でも誤ヒットが多すぎるので数えない（`?`）.

        境界を両側から測る: 3 文字は数え、2 文字は数えない。
        """
        self.write("lib/db.ts", "export const db = 1\n")
        self.write("lib/abc.ts", "export const abc = 1\n")
        got = self.rows()
        self.assertEqual(got.get("lib/db.ts"), "?", "2 文字は数えない")
        self.assertEqual(got.get("lib/abc.ts"), "0", "3 文字は数える")

    def test_basename_length_is_counted_in_characters(self):
        """日本語の名前も文字数で数える（バイト数だと 1 文字で下限を通る）."""
        self.write("lib/型.ts", "export const x = 1\n")
        self.write("lib/金額型.ts", "export const x = 1\n")
        got = self.rows()
        self.assertEqual(got.get("lib/型.ts"), "?")
        self.assertEqual(got.get("lib/金額型.ts"), "0")


class TriageHostDepsTest(DiffScriptTestBase):
    """`## host-deps`（子 agent に渡すメインリポジトリ側の依存 dir）."""

    def run_digest(self) -> str:
        self.write("src/a.ts", "x\n")
        self.add()
        res = self.run_in(TRIAGE, "--base", "HEAD")
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def test_main_root_is_reported(self):
        rows = self.section(self.run_digest(), "## host-deps")
        self.assertIn("main-root\t%s" % self.root, rows)

    def test_real_dependency_dir_is_reported(self):
        (self.root / "node_modules").mkdir()
        self.assertIn("dep-dir\t%s/node_modules" % self.root,
                      self.section(self.run_digest(), "## host-deps"))

    def test_symlinked_dependency_dir_is_not_reported(self):
        """CWE-59: `[ -d ]` は解決先を見るので、symlink はリポジトリ外を広告しうる."""
        outside = Path(self._tmp.name).parent / ("outside-%s" % self.root.name)
        outside.mkdir(exist_ok=True)
        self.addCleanup(outside.rmdir)
        (self.root / "node_modules").symlink_to(outside)
        rows = "\n".join(self.section(self.run_digest(), "## host-deps"))
        self.assertNotIn("dep-dir", rows)

    def test_changed_lockfile_is_reported(self):
        self.write("pnpm-lock.yaml", "lockfileVersion: 9\n")
        rows = self.section(self.run_digest(), "## host-deps")
        self.assertIn("lockfile-changed\tpnpm-lock.yaml", rows)


class SelfReviewStep1ArgsTest(unittest.TestCase):
    """self-review Step 1 が `--since` / `--prior-findings` を語に分けて渡す（GitHub issue #313）.

    Bash tool のシェルは利用者の既定（macOS では zsh）。zsh は引用していない展開を語に分けないので、
    `${X:+--flag "$X"}` は `--flag <値>` の 1 語になり、triage-signals.sh は未知の引数で止まり、
    prior-fixes.sh は `--extra` を黙って捨てていた。SKILL.md の行をそのまま stub に流して argv を見る.
    """

    SKILL = PLUGIN / "skills" / "self-review" / "SKILL.md"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        for name in ("triage-signals.sh", "prior-fixes.sh"):
            stub = self.root / "scripts" / name
            stub.parent.mkdir(parents=True, exist_ok=True)
            stub.write_text("printf '%s\\n' \"$@\"\n", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def command(self, marker: str) -> str:
        """Step 1 のブロックから `marker` を含むコマンドを、`\\` の継続行ごと取り出す."""
        # 分けた SKILL.md は Step の本文を差し込んで読む（skill_flow.py / #426）
        lines = flow_text(self.SKILL).splitlines()
        i = next(n for n, line in enumerate(lines) if marker in line)
        cmd = [lines[i]]
        while cmd[-1].rstrip().endswith("\\"):
            i += 1
            cmd.append(lines[i])
        return "\n".join(cmd)

    def argv(self, shell: tuple[str, ...], marker: str, since: str, prior: str) -> list[str]:
        env = {"PATH": "/usr/bin:/bin", "CLAUDE_PLUGIN_ROOT": str(self.root), "BASE": "main",
               "SINCE_ARG": since, "PRIOR_ARG": prior}
        res = subprocess.run([*shell, "-c", self.command(marker)], capture_output=True, text=True,
                             env=env, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.splitlines()

    def check(self, shell: tuple[str, ...]) -> None:
        tree, prior = "a" * 40, "/x/prior findings.json"
        self.assertEqual(self.argv(shell, "scripts/triage-signals.sh\"", tree, prior),
                         ["--base", "main", "--since-tree", tree, "--prior-findings", prior])
        self.assertEqual(self.argv(shell, "scripts/prior-fixes.sh\" match", tree, prior),
                         ["match", "--extra", prior])
        self.assertEqual(self.argv(shell, "scripts/triage-signals.sh\"", "", ""), ["--base", "main"])
        self.assertEqual(self.argv(shell, "scripts/prior-fixes.sh\" match", "", ""), ["match"])

    def test_args_split_under_bash(self):
        self.check(("bash",))

    def test_args_split_under_zsh(self):
        if shutil.which("zsh") is None:
            self.skipTest("zsh が無い")
        self.check(("zsh", "-f"))  # -f: 利用者の .zshenv を読ませない


class TriageStartDirTest(DiffScriptTestBase):
    """**起動 dir がリポジトリルートでない場合**（self-review の通常経路）.

    review skill は Step 0 で EnterWorktree するが、self-review は worktree に入らず
    cwd はセッション起動 dir のまま。スクリプト自身が `git grep` の箇所でこの前提を
    明記している（`-C "$WT"` + `--full-name`）ので、**同じ前提が他のセクションにも
    要求される**。ここが崩れると Phase 0 の入力が黙って減る。
    """

    def setUp(self) -> None:
        super().setUp()
        self.write("CLAUDE.md", "root rules\n")
        self.write("src/CLAUDE.md", "src rules\n")
        self.write("src/big.ts", "".join("const x%d = 1\n" % i for i in range(600)))
        self.write("src/a.ts", "x\n")
        self.add()
        (self.root / "sub").mkdir(exist_ok=True)

    def digest_from(self, cwd: Path) -> str:
        res = self.run_in(TRIAGE, "--base", "HEAD", cwd=cwd)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def test_large_file_signal_is_reported_from_repo_root(self):
        rows = "\n".join(self.section(self.digest_from(self.root), "## explorer-signals"))
        self.assertIn("large-file\tsrc/big.ts", rows)

    def test_large_file_boundary_is_measured_from_both_sides(self):
        """閾値は 500 行**超**。境界を両側から測らないと `-gt` / `-ge` の取り違えが素通りする."""
        self.write("src/exactly500.ts", "".join("x%d\n" % i for i in range(500)))
        self.write("src/over500.ts", "".join("x%d\n" % i for i in range(501)))
        self.add()
        rows = "\n".join(self.section(self.digest_from(self.root), "## explorer-signals"))
        self.assertIn("large-file\tsrc/over500.ts (501 lines)", rows)
        self.assertNotIn("exactly500", rows)

    def test_agents_md_is_listed_only_when_it_exists(self):
        """`[ -f ... ] && echo` の取り違えで**存在しない AGENTS.md を広告しない**こと."""
        rows = self.section(self.digest_from(self.root), "## agents-md")
        self.assertNotIn("AGENTS.md", rows, "この repo には AGENTS.md が無い")
        self.write("AGENTS.md", "root agents\n")
        self.write("src/AGENTS.md", "src agents\n")
        self.add()
        rows = self.section(self.digest_from(self.root), "## agents-md")
        self.assertIn("AGENTS.md", rows)
        self.assertIn("src/AGENTS.md", rows)

    def test_entry_in_the_claude_directory_is_listed_once(self):
        self.write(".claude/CLAUDE.md", "root\n")
        self.write("src/.claude/CLAUDE.md", "src\n")
        self.add()
        rows = self.section(self.digest_from(self.root), "## agents-md")
        self.assertEqual([rows.count(p) for p in (".claude/CLAUDE.md", "src/.claude/CLAUDE.md")], [1, 1])

    def test_large_file_signal_survives_a_subdirectory_start(self):
        rows = "\n".join(self.section(self.digest_from(self.root / "sub"), "## explorer-signals"))
        self.assertIn("large-file\tsrc/big.ts", rows)

    def test_agents_md_is_reported_from_repo_root(self):
        rows = self.section(self.digest_from(self.root), "## agents-md")
        self.assertIn("CLAUDE.md", rows)
        self.assertIn("src/CLAUDE.md", rows)

    def test_agents_md_survives_a_subdirectory_start(self):
        """`## agents-md` は reviewer の CLAUDE.md 準拠観点の入力。空だと観点が丸ごと死ぬ."""
        rows = self.section(self.digest_from(self.root / "sub"), "## agents-md")
        self.assertIn("CLAUDE.md", rows)
        self.assertIn("src/CLAUDE.md", rows)

    def test_rules_are_listed_only_when_their_paths_match_a_changed_file(self):
        """`.claude/rules/` は `paths:` が変更ファイルに当たるものと、`paths:` を持たないものだけを出す（GitHub issue #694）."""
        self.write(".claude/rules/ts.md", "---\npaths:\n  - \"src/**/*.ts\"\n---\n# ts\n")
        self.write(".claude/rules/sub/brace.md", "---\npaths: [\"{lib,src}/*.ts\"]\n---\n# brace\n")
        self.write(".claude/rules/py.md", "---\npaths:\n  - \"**/*.py\"\n---\n# py\n")
        self.write(".claude/rules/always.md", "# always\n")
        self.add()
        rows = self.section(self.digest_from(self.root / "sub"), "## agents-md")
        for rule in (".claude/rules/ts.md", ".claude/rules/sub/brace.md", ".claude/rules/always.md"):
            self.assertIn(rule, rows)
        self.assertNotIn(".claude/rules/py.md", rows, "当たる変更ファイルが無い規約は渡さない")

    def test_unreadable_rule_is_listed_and_its_reason_goes_to_another_section(self):
        """`## agents-md` は reviewer が Read するパスの一覧なので、読めなかった理由は別の節に出す（GitHub issue #756）."""
        self.write(".claude/rules/ok.md", "---\npaths:\n  # TS\n  - \"src/**/*.ts\"\n---\n")
        self.add()
        out = self.digest_from(self.root)
        self.assertIn(".claude/rules/ok.md", self.section(out, "## agents-md"))
        self.assertNotIn("## rules-unreadable", out, "読めた回は節ごと出さない")
        self.write(".claude/rules/broken.md", "---\npaths: [\"docs/*.md\"\n---\n")
        self.write(".claude/rules/tab\tname.md", "# タブを含む名前\n")
        self.add()
        out = self.digest_from(self.root)
        self.assertEqual(self.section(out, "## agents-md"),
                         ["src/CLAUDE.md", "CLAUDE.md", ".claude/rules/broken.md", ".claude/rules/ok.md",
                          ".claude/rules/tab\tname.md"])
        self.assertEqual(self.section(out, "## rules-unreadable"), [".claude/rules/broken.md\t配列の終わりを読めない"])

    def test_renamed_file_is_matched_by_its_new_path(self):
        """rename は numstat の `a/{b.sh => c.sh}` の表記のままでは glob に当たらない。移動先で当てる."""
        self.write(".claude/rules/sh.md", "---\npaths:\n  - \"**/*.sh\"\n---\n# sh\n")
        self.write("tools/old.sh", "".join("echo %d\n" % i for i in range(20)))
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        base = self.git("rev-parse", "HEAD").stdout.strip()
        self.git("mv", "tools/old.sh", "tools/new.sh")
        with (self.root / "tools/new.sh").open("a", encoding="utf-8") as f:
            f.write("echo end\n")
        self.add()
        res = self.run_in(TRIAGE, "--base", base, cwd=self.root)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(".claude/rules/sh.md", self.section(res.stdout, "## agents-md"))

    def test_rule_symlinked_outside_the_repo_is_not_listed(self):
        """reviewer が Read するパスなので、repo の外を指す symlink の規約は出さない."""
        outside = self.root.parent / (self.root.name + "-outside.md")
        outside.write_text("secret\n", encoding="utf-8")
        self.addCleanup(outside.unlink)
        (self.root / ".claude/rules").mkdir(parents=True, exist_ok=True)
        (self.root / ".claude/rules/leak.md").symlink_to(outside)
        self.write(".claude/rules/inside.md", "# inside\n")
        self.add()
        rows = self.section(self.digest_from(self.root), "## agents-md")
        self.assertIn(".claude/rules/inside.md", rows)
        self.assertNotIn(".claude/rules/leak.md", rows)

    def test_rules_do_not_feed_the_layer_signal(self):
        """`.claude/rules/` は `## agents-md` にだけ足し、層の規約シグナルの照合の相手には入れない."""
        self.write(".claude/rules/layer.md", "# layer\n- usecase/ に置く\n")
        self.add()
        out = self.digest_from(self.root)
        self.assertIn(".claude/rules/layer.md", self.section(out, "## agents-md"))
        self.assertFalse(any(r.startswith("layer-responsibility") for r in self.section(out, "## focus-signals")))


    def test_rule_docs_section_tells_none_from_failure(self):
        rows = self.section(self.digest_from(self.root), "## rule-docs")
        self.assertEqual(rows[:4], ["rule_docs=ok", "rule_total=0", "unknown_total=0", "dropped_total=0"])
        self.write("docs/rules/naming.md", "# naming\n")
        self.write("CLAUDE.md", "規約は [こちら](docs/rules/)\n")
        self.add()
        for start in (self.root, self.root / "sub"):
            with self.subTest(start=start.name):
                rows = self.section(self.digest_from(start), "## rule-docs")
                self.assertEqual(rows[:2], ["rule_docs=ok", "rule_total=1"])
                self.assertIn("rule\tdocs/rules/naming.md\tCLAUDE.md:1", rows)
                self.assertIn("changed\tCLAUDE.md", rows)
                self.assertIn("changed\tdocs/rules/naming.md", rows)

    def test_rule_docs_uses_only_the_rules_that_match_the_diff(self):
        self.write("CLAUDE.md", "規約は `.claude/rules/` に置く\n")
        self.write(".claude/rules/py.md", "---\npaths: [\"**/*.py\"]\n---\n")
        self.add()
        rows = self.section(self.digest_from(self.root), "## rule-docs")
        self.assertIn("rule_total=0", rows)
        self.assertIn("dropped\t.claude/rules\tCLAUDE.md:1\t変更ファイルに当たる規約が無い", rows)
        self.write(".claude/rules/ts.md", "---\npaths: [\"src/**/*.ts\"]\n---\n")
        self.add()
        rows = self.section(self.digest_from(self.root), "## rule-docs")
        self.assertEqual([r for r in rows if r.startswith("rule\t")], ["rule\t.claude/rules/ts.md\tCLAUDE.md:1"])

    def test_rule_docs_marks_a_rule_moved_out_of_its_directory(self):
        self.write("CLAUDE.md", "規約は `docs/rules/`\n")
        self.write("docs/rules/a.md", "".join("- 規約 %d\n" % i for i in range(20)))
        self.write("docs/rules/b.md", "# b\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        base = self.git("rev-parse", "HEAD").stdout.strip()
        (self.root / "docs/archive").mkdir()
        self.git("mv", "docs/rules/a.md", "docs/archive/a.md")
        res = self.run_in(TRIAGE, "--base", base, cwd=self.root)
        self.assertIn("changed\tdocs/rules/a.md\t削除", self.section(res.stdout, "## rule-docs"))

    def test_rule_docs_survives_bytes_that_are_not_utf8(self):
        self.write("CLAUDE.md", "`docs/rules/a.md`\n")
        self.write("docs/rules/a.md", "# x\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "rules")
        (self.root / "latin.txt").write_bytes(b"caf\xe9 \x83\x65\n")
        self.git("add", "-A")
        for locale in ("en_US.UTF-8", "C"):
            with self.subTest(locale=locale):
                res = subprocess.run(["bash", str(TRIAGE), "--base", "HEAD"], cwd=self.root, capture_output=True,
                                     env={**self._env(), "LC_ALL": locale}, timeout=60)
                rows = self.section(res.stdout.decode("utf-8", "replace"), "## rule-docs")
                self.assertEqual(rows[:2], ["rule_docs=ok", "rule_total=1"])

    def test_files_after_bytes_that_are_not_utf8_are_still_read(self):
        """UTF-8 でない行の後ろのファイルも、シグナル・hunk・切り出しのどれからも落ちない（GitHub issue #792）."""
        self.write("a.txt", "a\n")
        self.write("b.ts", "const a = 1\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        (self.root / "a.txt").write_bytes(b"caf\xe9 \x83\x65\n")
        self.write("b.ts", "// 上限は 10 件\nconst a = 1\n")
        diff = self.root.parent / (self.root.name + "-latin.diff")
        self.addCleanup(diff.unlink, missing_ok=True)

        def run(script: Path, *args: str) -> str:
            res = subprocess.run(["bash", str(script), *args], cwd=self.root, capture_output=True,
                                 env={**self._env(), "LC_ALL": locale}, timeout=60)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertNotIn(b"multibyte", res.stderr)
            return res.stdout.decode("utf-8", "replace")

        for locale in ("en_US.UTF-8", "C.UTF-8", "C"):
            with self.subTest(locale=locale):
                out = run(TRIAGE, "--base", "HEAD", "--out", str(diff))
                self.assertIn("comment-accuracy\t1\tb.ts", self.section(out, "## focus-signals"))
                self.assertEqual([r.split(" ")[0] for r in self.section(out, "## hunks")], ["a.txt", "b.ts"])
                self.assertEqual(run(SLICE, str(diff), "--list").splitlines(), ["a.txt", "b.ts"])
                sliced = run(SLICE, str(diff), "b.ts")
                self.assertIn("+// 上限は 10 件", sliced)
                self.assertNotIn("a.txt", sliced)

    def test_rule_docs_failure_reason_is_cut_between_characters(self):
        """長い理由を切っても、日本語の文字が途中で割れない."""
        with tempfile.TemporaryDirectory() as tmp:
            scripts = Path(tmp) / "scripts"
            shutil.copytree(PLUGIN / "scripts", scripts)
            (scripts / "lib/rule_links.py").write_text("import sys\nsys.exit('あ' * 300)\n", encoding="utf-8")
            res = subprocess.run(["bash", str(scripts / "triage-signals.sh"), "--base", "HEAD"], cwd=self.root,
                                 capture_output=True, env=self._env(), timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        row = self.section(res.stdout.decode("utf-8"), "## rule-docs")[0]
        self.assertRegex(row, r"^rule_docs=failed\tあ{50,200}$")

    def test_moved_file_uses_the_guides_of_its_new_directory(self):
        self.write("pkg/new/CLAUDE.md", "`docs/rules/a.md`\n")
        self.write("docs/rules/a.md", "# x\n")
        self.write("pkg/old/x.ts", "".join(f"const a{i} = {i}\n" for i in range(20)))
        self.git("add", "-A")
        self.git("commit", "-qm", "rules")
        self.git("mv", "pkg/old/x.ts", "pkg/new/x.ts")
        out = self.digest_from(self.root)
        self.assertIn("pkg/new/CLAUDE.md", self.section(out, "## agents-md"))
        self.assertIn("rule_total=1", self.section(out, "## rule-docs"))

    def test_rule_docs_failure_carries_the_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            scripts = Path(tmp) / "scripts"
            shutil.copytree(PLUGIN / "scripts", scripts)
            (scripts / "lib/rule_links.py").write_text(
                "import sys\nprint('先の行', file=sys.stderr)\nsys.exit('壊れた\\t理由')\n", encoding="utf-8")
            res = self.run_in(scripts / "triage-signals.sh", "--base", "HEAD", cwd=self.root)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.section(res.stdout, "## rule-docs"), ["rule_docs=failed\t壊れた理由"])
        self.assertIn("## host-deps", res.stdout, "後ろの節は出る")


class RuleLinksTest(unittest.TestCase):
    """`rule_links.py`（GitHub issue #774）。起点もリンク先も第三者の PR が置けるので、repo の外のファイルは読まず、候補にしない."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.outside = Path(tmp.name) / "outside"
        self.outside.mkdir()
        self.root = Path(tmp.name) / "repo"
        self.root.mkdir()
        self.env = scrub()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True, env=self.env)

    def write(self, rel: str, body: str = "# x\n") -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    def run_cli(self, *args: str, stdin: str = "") -> list[str]:
        res = subprocess.run([sys.executable, str(PLUGIN / "scripts/lib/rule_links.py"), *args], input=stdin,
                             capture_output=True, encoding="utf-8", timeout=30, env=self.env)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.splitlines()

    def links(self, body: str | None = None, sources=("CLAUDE.md",), active: str = "", changed=()) -> list[list[str]]:
        if body is not None:
            self.write("CLAUDE.md", body)
        stdin = "".join(s + "\n" for s in sources) + "".join("\t" + c + "\n" for c in changed)
        return [r.split("\t") for r in self.run_cli("links", str(self.root), "--active-rules", active, stdin=stdin)]

    def paths(self, kind: str, *args, **kwargs) -> list[str]:
        return [r[1] for r in self.links(*args, **kwargs) if r[0] == kind]

    def test_every_way_of_writing_a_reference_is_read(self):
        self.write("docs/rules/a.md")
        self.write("docs/rules/b c.md")
        for body in ("[x](docs/rules/a.md)", "[x](./docs/rules/a.md#sec \"題\")", "[x](</docs/rules/a.md>)",
                     "[x]: docs/rules/a.md", "規約は `docs/rules/a.md` に従う", "`docs/rules/a.md:12`", "`@docs/rules/a.md`",
                     "`docs/rules/a.md ## 節`", "@docs/rules/a.md", "- @docs/rules/a.mdを読む", "``docs/rules/a.md``",
                     "[`a`](docs/rules/a.md)", "[x](docs/guide/../rules/a.md)"):
            with self.subTest(body=body):
                self.assertEqual(self.paths("rule", body + "\n"), ["docs/rules/a.md"])
        self.assertEqual(self.paths("rule", "[x](docs/rules/b%20c.md)"), ["docs/rules/b c.md"])

    def test_links_that_are_not_rules_do_not_appear(self):
        for rel in ("README.md", "docs/rules/CHANGELOG.md", "CHANGELOG.md", "docs/rules/a.md", "AGENTS.md",
                    "pkg/CLAUDE.md", "docs/rules/a.png"):
            self.write(rel)
        for body in ("[x](README.md)", "`docs/rules/CHANGELOG.md`", "`CHANGELOG.md`", "[x](https://example.com/rules/a.md)",
                     "[x](//example.com/rules/a.md)", "a@docs/rules/a.md", "@AGENTS.md", "`pkg/CLAUDE.md`", "[x](#rules)",
                     "`docs/rules/a.png`", "`docs/rules/*.js`", "`docs/<name>.md`", "`pkg/*/CLAUDE.md`", "`docs/*/README.md`", "`<dir>/rules/x.md`", "`rules/`", "`rules`", "`docs/none.md`", "~/rules/a.md",
                     "```\n[x](docs/rules/a.md)\n```", "~~~~\n~~~\n[x](docs/rules/a.md)\n~~~~",
                     "<!-- [x](docs/rules/a.md) -->", "<!--\n[x](docs/rules/a.md)\n-->"):
            with self.subTest(body=body):
                self.assertEqual(self.links(body + "\n", sources=("CLAUDE.md", "AGENTS.md")),
                                 [["rule_total=0"], ["unknown_total=0"], ["dropped_total=0"]])

    def test_text_after_a_fence_or_comment_is_read(self):
        self.write("docs/rules/a.md")
        for body in ("```sh\nx\n```\n`docs/rules/a.md`", "`<!-- x`\n`docs/rules/a.md`", "<!-- x --> `docs/rules/a.md`",
                     "```a``` `docs/rules/a.md`", "<!--\n```\n-->\n`docs/rules/a.md`",
                     "<!--\nx\n--> `docs/rules/a.md`"):
            with self.subTest(body=body):
                self.assertEqual(self.paths("rule", body + "\n"), ["docs/rules/a.md"])

    def test_an_ellipsis_in_prose_does_not_stop_the_reading(self):
        self.write("docs/rules/a.md")
        self.assertEqual(self.paths("rule", "まず調べる ... 次に直す\n`docs/rules/a.md`\n"), ["docs/rules/a.md"])

    def test_names_decide_rule_or_unknown(self):
        for rel in ("CONTRIBUTING.md", "docs/coding-conventions.md", "docs/STYLE_GUIDE.md", "docs/命名規約.md",
                    "docs/standards/a.md", "docs/guideline.md"):
            with self.subTest(rel=rel):
                self.write(rel)
                self.assertEqual(self.paths("rule", f"`{rel}`"), [rel])
        for rel in ("docs/business-rules.md", "docs/unconventional.md", "docs/architecture.md"):
            with self.subTest(rel=rel):
                self.write(rel)
                rows = self.links(f"前\n構成は `{rel}` にある\n")
                self.assertEqual(rows[3:], [["unknown", rel, "CLAUDE.md:2", f"構成は `{rel}` にある"]])
                self.assertEqual(self.paths("unknown", f"@{rel}"), [rel], "`@` で取り込む文書も名前で分ける")

    def test_rule_directory_is_expanded_and_unknown_directory_is_not(self):
        for rel in ("docs/rules/b.md", "docs/rules/sub/a.md", "docs/rules/x.py", "docs/rules/CHANGELOG.md",
                    "docs/rules/ignored.md", "docs/other.md"):
            self.write(rel)
        self.write(".gitignore", "ignored.md\n")
        self.assertEqual(self.paths("rule", "[x](docs/rules)"), ["docs/rules/b.md", "docs/rules/sub/a.md"])
        self.assertEqual(self.paths("unknown", "`docs/`"), ["docs/"])
        self.assertEqual(self.run_cli("files", str(self.root), "docs/"),
                         ["files_total=3", "docs/other.md", "docs/rules/b.md", "docs/rules/sub/a.md"])
        self.assertEqual(self.run_cli("files", str(self.root), "docs/other.md", "docs/other.md", "../outside", "none.md"),
                         ["files_total=1", "docs/other.md", "dropped\t../outside\t-\trepo の外を指す",
                          "dropped\tnone.md\t-\t実在しない"])

    def test_index_of_a_rule_directory_stands_for_the_directory(self):
        for rel in ("docs/rules/README.md", "docs/rules/a.md", "docs/rules/sub/b.md", "docs/readme-style-guide.md",
                    "docs/style-guide/README.md", "docs/style-guide/b.md", "docs/dev/README.md"):
            self.write(rel)
        self.assertEqual(self.paths("rule", "[x](docs/rules/README.md)"),
                         ["docs/rules/README.md", "docs/rules/a.md", "docs/rules/sub/b.md"])
        self.assertEqual(self.paths("rule", "[x](docs/style-guide/README.md)"),
                         ["docs/style-guide/README.md", "docs/style-guide/b.md"])
        self.assertEqual(self.paths("rule", "`docs/readme-style-guide.md`"), ["docs/readme-style-guide.md"])
        self.assertEqual(self.paths("unknown", "`docs/dev/README.md`"), ["docs/dev/README.md"], "進行役が文を読んで決める")

    def test_paths_written_in_plain_prose_are_read(self):
        self.write("docs/rules/a.md")
        self.write("docs/rules/命名.md")
        self.write("docs/guide.md")
        for body in ("規約: docs/rules/a.md に従う", "規約はdocs/rules/a.mdに従う", "See docs/rules/a.md.", "**@docs/rules/a.md**",
                     "**docs/rules/a.md**", "規約:docs/rules/a.md:12"):
            with self.subTest(body=body):
                self.assertEqual(self.paths("rule", body), ["docs/rules/a.md"])
        self.assertEqual(self.paths("rule", "規約はdocs/rules/命名.mdを読む"), ["docs/rules/命名.md"])
        self.assertEqual(self.paths("rule", "規約: docs/rules/ を必ず読む"), ["docs/rules/a.md", "docs/rules/命名.md"])
        self.assertEqual(self.paths("unknown", "docs/guide.md と docs/ を見る"), ["docs/guide.md"], "地の文の dir は規約の名前だけ")
        self.assertEqual(self.links("docs/rules/none.md https://example.com/docs/rules/a.md")[:3],
                         [["rule_total=0"], ["unknown_total=0"], ["dropped_total=0"]])

    def test_text_after_a_fence_inside_a_list_is_read(self):
        self.write("docs/rules/a.md")
        for body in ("- ```sh\n  x\n  ```\n`docs/rules/a.md`", "  1. ```sh\n     make\n     ```\n`docs/rules/a.md`",
                     "> ```\n> x\n> ```\n`docs/rules/a.md`"):
            with self.subTest(body=body):
                self.assertEqual(self.paths("rule", body), ["docs/rules/a.md"])
        self.assertEqual(self.paths("rule", "```\n- ```\n`docs/rules/a.md`\n```"), [], "フェンスの中の箇条書きは閉じない")

    def test_quoted_fence_ends_with_the_quote(self):
        self.write("docs/rules/a.md")
        self.assertEqual(self.paths("rule", "> ```sh\n> x\n\n`docs/rules/a.md`"), ["docs/rules/a.md"])
        self.assertEqual(self.paths("rule", "> ```sh\n> `docs/rules/a.md`\n> ```"), [])
        self.assertEqual(self.links(">```\n> `docs/rules/a.md`\n>```")[0], ["rule_total=0"], "`>` の後ろの空白は無くてもよい")
        self.assertEqual(self.paths("rule", "```sh\nx\n\n`docs/rules/a.md`"), [], "引用の外のフェンスは閉じるまで続く")

    def test_globs_stand_for_the_rule_directory(self):
        self.write("docs/rules/a.md")
        for body in ("`docs/rules/*.md`", "`docs/rules/**`", "[x](docs/rules/{a,b}.md)", "`docs/rules/<lang>.md`",
                     "@docs/rules/*.md"):
            with self.subTest(body=body):
                self.assertEqual(self.paths("rule", body), ["docs/rules/a.md"])

    def test_globs_and_prose_paths_offer_unknown_directories(self):
        self.write("docs/dev/a.md")
        self.write("src/x.ts")
        for body in ("`docs/dev/*.md`", "@docs/dev/*.md", "`docs/dev/{a,b}.md`", "`docs/dev/**`", "規約は docs/dev/ にある"):
            with self.subTest(body=body):
                self.assertEqual(self.paths("unknown", body), ["docs/dev/"])
        for body in ("構成は docs/dev の説明を見る", "`src/**`", "`src/**/*.ts`"):
            with self.subTest(body=body):
                self.assertEqual(self.links(body)[:3], [["rule_total=0"], ["unknown_total=0"], ["dropped_total=0"]])

    def test_code_in_the_text_of_a_link_is_not_reported_as_missing(self):
        self.write("docs/conventions.md")
        self.write("docs/rules/a.md")
        for body, want in (("[`conventions.md`](docs/conventions.md)", ["docs/conventions.md"]),
                           ("[`guidelines.md`](https://example.com/guidelines.md)", []),
                           ("[`conventions.md`][c]\n\n[c]: docs/conventions.md", ["docs/conventions.md"]),
                           ("[`docs/rules/a.md`](https://example.com/a)", ["docs/rules/a.md"])):
            with self.subTest(body=body):
                rows = self.links(body)
                self.assertEqual([r[1] for r in rows if r[0] == "rule"], want)
                self.assertEqual(rows[2], ["dropped_total=0"])
        self.assertEqual(self.paths("dropped", "[x] `docs/standards/a.md`"), ["docs/standards/a.md"], "リンクの文字の外")

    def test_code_directories_and_endpoints_are_not_missing_rules(self):
        self.write("src/rules/x.ts")
        self.assertEqual(self.links("`src/rules/` `/api/rules/` `/api/guidelines/`"),
                         [["rule_total=0"], ["unknown_total=0"], ["dropped_total=0"]])
        rows = self.links("`src/rules/`", changed=("src/rules/a.md",))
        self.assertEqual(rows[3:], [["changed", "src/rules/a.md", "削除"]], "最後の規約を消した変更は出す")

    def test_removed_entry_is_marked(self):
        self.write("AGENTS.md")
        rows = self.links("# x\n", changed=("pkg/c/CLAUDE.md", "AGENTS.md", "pkg/c/g.ts"))
        self.assertEqual(rows[3:], [["changed", "pkg/c/CLAUDE.md", "削除"]])

    def test_arguments_of_a_command_are_read(self):
        for rel in ("docs/rules/a.md", "docs/guide.md", "src/lib/x.md"):
            self.write(rel)
        self.assertEqual(self.paths("rule", "`cat docs/rules/a.md` を読む"), ["docs/rules/a.md"])
        self.assertEqual(self.paths("unknown", "`cat ./docs/guide.md`"), ["docs/guide.md"])
        self.assertEqual(self.links("`eslint src/lib/ docs/rules/none.md`")[1:3], [["unknown_total=0"], ["dropped_total=0"]])

    def test_unclosed_fence_or_comment_is_reported(self):
        self.write("docs/rules/a.md")
        for body, want in (("1. x\n   ```sh\n   y\n2. `docs/rules/a.md`", ("2", "コードフェンス")),
                           ("a\n\n<!-- x\n`docs/rules/a.md`", ("3", "コメント"))):
            with self.subTest(body=body):
                self.assertEqual(self.links(body)[3:], [["dropped", "CLAUDE.md", f"CLAUDE.md:{want[0]}",
                                                         f"{want[1]}が閉じていないので、この行から後ろを読んでいない"]])
        self.assertEqual(self.links("> ```\n> x")[2], ["dropped_total=0"], "引用の中のフェンスは引用と一緒に終わる")

    def test_code_after_a_closed_comment_is_not_a_comment(self):
        self.write("docs/rules/a.md")
        for body in ("<!--\nnote --> 例: `<!--` を使う\n`docs/rules/a.md`", "<!-- ` --> `<!--` x\n`docs/rules/a.md`"):
            with self.subTest(body=body):
                self.assertEqual(self.paths("rule", body), ["docs/rules/a.md"])

    def test_config_files_are_not_candidates(self):
        for rel in ("requirements.txt", "requirements-dev.txt", "src/CMakeLists.txt", "docs/style.txt"):
            self.write(rel)
        self.assertEqual(self.paths("unknown", "`requirements.txt` `requirements-dev.txt` `src/CMakeLists.txt` `docs/style.txt`"),
                         ["docs/style.txt"])

    def test_names_with_parentheses_queries_and_mdc_are_read(self):
        self.write("docs/rules/a_(b).md")
        self.write("docs/style-guide.md")
        self.write(".cursor/rules/c.mdc")
        self.assertEqual(self.paths("rule", "[r](docs/rules/a_(b).md) [q](docs/style-guide.md?plain=1) `.cursor/rules/`"),
                         ["docs/rules/a_(b).md", "docs/style-guide.md", ".cursor/rules/c.mdc"])
        self.assertEqual(self.paths("rule", "`.cursor/rules/c.mdc`"), [".cursor/rules/c.mdc"])
        self.assertEqual(self.run_cli("files", str(self.root), ".cursor/rules"), ["files_total=1", ".cursor/rules/c.mdc"])
        (self.outside / "s.mdc").write_text("secret", encoding="utf-8")
        (self.root / ".cursor/rules/leak.mdc").symlink_to(self.outside / "s.mdc")
        self.assertEqual(self.paths("rule", "`.cursor/rules/leak.mdc` `.cursor/rules/`"), [".cursor/rules/c.mdc"])

    def test_name_that_reads_as_an_option_is_not_passed_on(self):
        self.write("-contributing.md")
        self.assertEqual(self.links("`-contributing.md`")[3:],
                         [["dropped", "-contributing.md", "CLAUDE.md:1", "コマンドに渡せない名前"]])

    def test_diff_finds_the_sources_and_the_active_rules_by_itself(self):
        self.write("CLAUDE.md", "`.claude/rules/`\n")
        self.write("pkg/CLAUDE.md", "`../docs/rules/`\n")
        self.write("pkg/other/CLAUDE.md", "`none/rules/`\n")
        self.write(".claude/CLAUDE.md", "[x](../docs/standards/s.md)\n")
        self.write("docs/standards/s.md")
        self.write("docs/rules/a.md")
        self.write(".claude/rules/ts.md", "---\npaths: [\"**/*.ts\"]\n---\n")
        self.write(".claude/rules/py.md", "---\npaths: [\"**/*.py\"]\n---\n")
        rows = self.run_cli("diff", str(self.root), stdin="pkg/src/x.ts\n")
        self.assertEqual([r for r in rows if "\t" in r],
                         ["rule\t.claude/rules/ts.md\tCLAUDE.md:1", "rule\tdocs/standards/s.md\t.claude/CLAUDE.md:1",
                          "rule\tdocs/rules/a.md\tpkg/CLAUDE.md:1"])

    def test_text_after_a_very_long_line_is_read(self):
        self.write("docs/rules/a.md")
        rule = "\n`docs/rules/a.md`"
        for pad in range(3990, 4004):
            with self.subTest(pad=pad):
                self.assertEqual(self.paths("rule", "<!--" + "x" * pad + "-->" + rule), ["docs/rules/a.md"])
                self.assertEqual(self.paths("rule", "x" * pad + "<!-- a" + rule), [], "閉じないコメントの中は読まない")
        self.assertEqual(self.links("<!--" + "x" * 5000 + "-->")[2], ["dropped_total=0"], "読み残しはコメントだけ")
        self.assertEqual(self.links("x" * 4000 + " `docs/rules/a.md`")[3:],
                         [["dropped", "CLAUDE.md", "CLAUDE.md:1", "行が長すぎて、後ろを読んでいない"]])

    def test_too_many_references_are_reported(self):
        self.write("docs/rules/a.md")
        rows = self.links("`docs/rules/a.md`\n" + "\n".join(f"`x/{i}.md`" for i in range(5001)))
        self.assertEqual(rows[0], ["rule_total=1"])
        self.assertEqual(rows[4], ["dropped", "CLAUDE.md", "CLAUDE.md:5001", "参照が多すぎて、この行から後ろを読んでいない"])

    def test_only_documents_are_reported_as_missing(self):
        body = "`@vercel/style-guide` `/api/rules` `dist/rules/index.js` `rules/` [^1]: docs/rules/x.js"
        self.assertEqual(self.links(body)[2], ["dropped_total=0"])
        self.assertEqual(self.paths("dropped", "`CONTRIBUTING.md` [x](docs/rules) `docs/standards/`"),
                         ["CONTRIBUTING.md", "docs/rules", "docs/standards/"])

    def test_names_that_break_shell_quoting_are_never_offered(self):
        bad = ["docs/rules/a';id;'.md", "docs/rules/b;c.md", "docs/rules/d&e.md", 'docs/rules/f"g.md', "docs/rules/`id`.md",
               "docs/rules/$(id).md"]
        for rel in [*bad, "docs/rules/ok.md", "docs/x'y.md", "p'q/CLAUDE.md"]:
            self.write(rel)
        rows = self.links("`docs/rules/` `docs/x'y.md`", sources=("CLAUDE.md", "p'q/CLAUDE.md"))
        self.assertEqual([r[1] for r in rows if r[0] == "rule"], ["docs/rules/ok.md"])
        self.assertEqual({r[1] for r in rows if r[0] == "dropped"}, {*bad, "docs/x'y.md", "p'q/CLAUDE.md"})
        out = self.run_cli("files", str(self.root), "docs/rules")
        self.assertEqual(out[:2], ["files_total=1", "docs/rules/ok.md"])
        self.assertEqual({r.split("\t")[1] for r in out[2:]}, set(bad))

    def test_undecodable_file_name_does_not_stop_the_listing(self):
        self.write("docs/rules/a.md")
        blob = subprocess.run(["git", "-C", str(self.root), "hash-object", "-w", "--stdin"], input=b"x", check=True,
                              capture_output=True, env=self.env).stdout.strip()
        subprocess.run(["git", "-C", str(self.root), "update-index", "-z", "--index-info"], check=True, env=self.env,
                       input=b"100644 " + blob + b"\tdocs/rules/\xff.md\0")
        self.assertEqual(self.paths("rule", "`docs/rules/`"), ["docs/rules/a.md"])

    def test_link_to_the_path_rules_keeps_their_conditions(self):
        self.write(".claude/rules/ts.md")
        self.write(".claude/rules/py.md")
        (self.root / "docs").mkdir()
        (self.root / "docs/rules").symlink_to("../.claude/rules")
        for body in ("`docs/rules/`", "`docs/rules/ts.md`"):
            with self.subTest(body=body):
                self.assertEqual(self.paths("rule", body, active=".claude/rules/ts.md"), [".claude/rules/ts.md"])
        self.assertEqual(self.links("`docs/rules/py.md`", active=".claude/rules/ts.md")[3:],
                         [["dropped", ".claude/rules/py.md", "CLAUDE.md:1", "変更ファイルに当たらない"]])

    def test_deleted_rules_are_marked(self):
        self.write("docs/rules/a.md")
        changed = ("docs/rules/gone.md", "docs/rules/a.md", "docs/rules/x.py", "other/rules/z.md", "docs/standards/s.md")
        rows = self.links("`docs/rules/` `docs/standards/`", changed=changed)
        self.assertEqual([r[1:] for r in rows if r[0] == "changed"],
                         [["docs/rules/gone.md", "削除"], ["docs/standards/s.md", "削除"], ["docs/rules/a.md"]])
        self.assertEqual([r[1:] for r in self.links("`docs/rules/gone.md`", changed=changed) if r[0] == "changed"],
                         [["docs/rules/gone.md", "削除"]])

    def test_rules_moved_out_of_reach_are_still_marked_as_changed(self):
        self.write(".claude/rules/py.md")
        changed = (".claude/rules/py.md", ".claude/rules/ts.md")
        for body in ("`.claude/rules/`", "`.claude/rules/py.md` `.claude/rules/ts.md`"):
            with self.subTest(body=body):
                rows = self.links(body, changed=changed)
                self.assertEqual([r[1:] for r in rows if r[0] == "changed"],
                                 [[".claude/rules/ts.md", "削除"], [".claude/rules/py.md"]])
        (self.root / "docs/standards").mkdir(parents=True)
        self.assertEqual([r[1:] for r in self.links("`docs/standards/`", changed=("docs/standards/s.md",)) if r[0] == "changed"],
                         [["docs/standards/s.md", "削除"]])

    def test_changed_rows_are_cut_with_deletions_first(self):
        for i in range(25):
            self.write(f"docs/rules/{i:02}.md")
        changed = [f"docs/rules/{i:02}.md" for i in range(25)] + ["docs/rules/zz.md"]
        rows = self.links("`docs/rules/`", changed=changed)
        self.assertIn(["changed_total=26"], rows)
        shown = [r[1:] for r in rows if r[0] == "changed"]
        self.assertEqual((len(shown), shown[0]), (20, ["docs/rules/zz.md", "削除"]))
        self.assertNotIn("changed_total", str(self.links("`docs/rules/`", changed=changed[:20])))

    def test_repeating_one_directory_does_not_multiply_the_work(self):
        for i in range(1500):
            self.write(f"docs/rules/{i}.md", "")
        rows = self.links("`docs/rules/`\n" * 30000)
        self.assertEqual(rows[0], ["rule_total=1500"])
        self.assertTrue(rows[3][2].endswith("10,…"), rows[3])

    def test_repeating_a_reference_does_not_look_up_the_files_again(self):
        # 所要時間は環境で大きく変わるので、ファイルシステムを引いた回数で比べる
        script = """
import os, sys
calls = [0]
def count(real):
    def wrapped(*args, **kwargs):
        calls[0] += 1
        return real(*args, **kwargs)
    return wrapped
os.stat, os.lstat = count(os.stat), count(os.lstat)
sys.path.insert(0, sys.argv[1])
import rule_links
calls[0] = 0
rule_links.main(["links", sys.argv[2]])
print("calls=%d" % calls[0])
"""
        self.write("docs/rules/a.md")
        self.write("docs/guide/a.md")

        def calls(body: str) -> int:
            self.write("CLAUDE.md", body)
            res = subprocess.run([sys.executable, "-c", script, str(PLUGIN / "scripts/lib"), str(self.root)],
                                 input="CLAUDE.md\n", capture_output=True, encoding="utf-8", timeout=30, env=self.env)
            self.assertEqual(res.returncode, 0, res.stderr)
            return int(res.stdout.splitlines()[-1].removeprefix("calls="))

        for ref in ("docs/rules/", "docs/rules/a.md", "docs/rules/none.md", "docs/guide/", "docs/guide/a.md"):
            with self.subTest(ref=ref):
                once = calls(f"`{ref}`\n")
                self.assertGreater(once, 0)
                self.assertEqual(calls(f"`{ref}`\n" * 50), once)

    def test_change_behind_a_symlink_is_marked(self):
        self.write("docs/new/a.md")
        (self.root / "docs/rules").mkdir()
        (self.root / "docs/rules/l.md").symlink_to("../new/a.md")
        self.assertEqual(self.paths("changed", "`docs/rules/`", changed=("docs/new/a.md",)), ["docs/rules/l.md"])

    def test_many_references_to_a_large_directory_finish(self):
        for i in range(300):
            self.write(f"docs/rules/r{i:03}.md")
        rows = self.links("`docs/rules/`\n" * 20000)
        self.assertEqual(rows[0], ["rule_total=300"])
        self.assertEqual(rows[3], ["rule", "docs/rules/r000.md", "CLAUDE.md:1,2,3,4,5,6,7,8,9,10,…"])

    def test_relative_links_start_at_the_linking_file(self):
        self.write("pkg/rules/a.md")
        self.write("docs/rules/a.md")
        self.write("pkg/CLAUDE.md", "[x](rules/a.md)\n`docs/rules/a.md`\n[y](docs/rules/a.md)\n")
        rows = self.links("", sources=("pkg/CLAUDE.md",))
        self.assertEqual(rows[3:], [["rule", "pkg/rules/a.md", "pkg/CLAUDE.md:1"], ["rule", "docs/rules/a.md", "pkg/CLAUDE.md:2"],
                                    ["dropped", "docs/rules/a.md", "pkg/CLAUDE.md:3", "実在しない"]])

    def test_same_target_is_one_row_with_every_line(self):
        self.write("docs/a.md")
        self.write("pkg/AGENTS.md", "`docs/a.md`\n")
        rows = self.links("`docs/a.md` `docs/a.md`\n\n`docs/a.md`\n", sources=("pkg/AGENTS.md", "CLAUDE.md"))
        self.assertEqual(rows[3][:3], ["unknown", "docs/a.md", "CLAUDE.md:1,3,pkg/AGENTS.md:1"])

    def test_path_rules_appear_only_when_active(self):
        self.write(".claude/rules/ts.md")
        self.write(".claude/rules/py.md")
        for body in ("`.claude/rules/`", "`.claude/rules/ts.md`"):
            with self.subTest(body=body):
                self.assertEqual(self.paths("rule", body, active=".claude/rules/ts.md"), [".claude/rules/ts.md"])
        self.assertEqual(self.links("`.claude/rules/py.md`", active=".claude/rules/ts.md")[3:],
                         [["dropped", ".claude/rules/py.md", "CLAUDE.md:1", "変更ファイルに当たらない"]])
        self.assertEqual(self.paths("rule", "規約は無い", active=".claude/rules/ts.md"), [], "指していなければ出さない")
        self.assertEqual(self.run_cli("files", str(self.root), ".claude/", ".claude/rules"),
                         ["files_total=0", "dropped\t.claude/\t-\t文書が無い",
                          "dropped\t.claude/rules\t-\t変更ファイルに当たる規約を選べない"])

    def test_missing_rules_are_reported_not_hidden(self):
        (self.root / "docs/rules").mkdir(parents=True)
        for body, want in (("[x](docs/standards/a.md)", ["docs/standards/a.md", "実在しない"]),
                           ("[x](../rules/a.md)", ["../rules/a.md", "repo の外を指す"]),
                           ("`docs/rules/`", ["docs/rules", "文書が無い"])):
            with self.subTest(body=body):
                rows = self.links(body)
                self.assertEqual(rows[2], ["dropped_total=1"])
                self.assertEqual(rows[3], ["dropped", want[0], "CLAUDE.md:1", want[1]])

    def test_symlinks_leaving_the_repo_are_not_read(self):
        (self.outside / "a.md").write_text("`docs/rules/ok.md` secret\n", encoding="utf-8")
        self.write(".env", "SECRET=1\n")
        self.write("docs/rules/ok.md")
        (self.root / "docs/rules/out.md").symlink_to(self.outside / "a.md")
        (self.root / "docs/rules/env.md").symlink_to(self.root / ".env")
        (self.root / "docs/rules/git.md").symlink_to(self.root / ".git/config")
        (self.root / "docs/standards").symlink_to(self.outside)
        (self.root / "docs/guidelines").symlink_to(self.root / ".git")
        (self.root / "docs/conventions").symlink_to(self.root / "docs/rules")
        rows = self.links("`docs/rules/` `docs/rules/out.md` `docs/rules/env.md` `docs/standards/` `docs/guidelines/`\n")
        self.assertEqual([r[1:] for r in rows[3:]],
                         [["docs/rules/ok.md", "CLAUDE.md:1"],
                          ["docs/rules/out.md", "CLAUDE.md:1", "読める文書でない"],
                          ["docs/rules/env.md", "CLAUDE.md:1", "読める文書でない"],
                          ["docs/standards", "CLAUDE.md:1", "repo の外を指す"],
                          ["docs/guidelines", "CLAUDE.md:1", "repo の外を指す"]])
        self.assertEqual(self.paths("rule", "`docs/conventions/`"), ["docs/rules/ok.md"], "repo の中を指す dir は実体で読む")
        (self.root / "AGENTS.md").symlink_to(self.outside / "a.md")
        rows = self.links(sources=("AGENTS.md",))
        self.assertEqual(rows[0], ["rule_total=0"])
        self.assertEqual(rows[3][:3], ["dropped", "AGENTS.md", "-"])

    def test_oversized_entry_is_reported(self):
        limit = 512 * 1024
        self.write("docs/rules/a.md")
        body = "`docs/rules/a.md`\n"
        self.assertEqual(self.paths("rule", body + "\n" * (limit - len(body))), ["docs/rules/a.md"])
        self.assertEqual(self.paths("dropped", body + "\n" * (limit - len(body) + 1)), ["CLAUDE.md"])

    def test_limits_keep_the_root_entry_and_the_true_total(self):
        body, sub = "", ""
        for i in range(41):
            self.write(f"docs/rules/r{i:02}.md")
            self.write(f"docs/u{i:02}.md")
            body += f"`docs/rules/r{i:02}.md` `docs/u{i:02}.md` `docs/rules/none{i:02}.md`\n"
        self.write("docs/zz.md")
        self.write("docs/rules/zz.md")
        self.write("a/CLAUDE.md", "`docs/zz.md` `docs/rules/zz.md`\n")
        rows = self.links(body, sources=("a/CLAUDE.md", "CLAUDE.md"))
        self.assertEqual(rows[:3], [["rule_total=42"], ["unknown_total=42"], ["dropped_total=41"]])
        kept = {k: [r[1] for r in rows if r[0] == k] for k in ("rule", "unknown", "dropped")}
        self.assertEqual({k: len(v) for k, v in kept.items()}, {"rule": 40, "unknown": 30, "dropped": 10})
        self.assertEqual((kept["rule"][0], kept["unknown"][0]), ("docs/rules/r00.md", "docs/u00.md"))
        self.assertEqual(len(self.run_cli("files", str(self.root), "docs/")), 41)

    def test_rules_out_of_scope_do_not_hide_broken_links(self):
        names = [f".claude/rules/r{i:02}.md" for i in range(12)]
        for rel in names:
            self.write(rel)
        rows = self.links(" ".join(f"`{n}`" for n in names) + " `docs/conventions/none.md`\n")
        dropped = [r[1:] for r in rows if r[0] == "dropped"]
        self.assertEqual((rows[2], len(dropped)), (["dropped_total=1"], 10))
        self.assertEqual(dropped[0], ["docs/conventions/none.md", "CLAUDE.md:1", "実在しない"])
        self.assertEqual([d[0] for d in dropped[1:]], names[:9])

    def test_code_span_with_spaces_in_the_file_name(self):
        self.write("docs/rules/my rules.md")
        for body in ("`docs/rules/my rules.md`", "`@docs/rules/my rules.md`", "`docs/rules/my rules.md # 節`", "`docs/rules/my rules.md:12`"):
            with self.subTest(body=body):
                self.assertEqual(self.paths("rule", body), ["docs/rules/my rules.md"])
        self.assertEqual(self.links("`docs/rules/no such.md`")[:3], [["rule_total=0"], ["unknown_total=0"], ["dropped_total=0"]])

    def test_removed_document_counts_only_in_a_rule_directory(self):
        self.write("src/components/x.ts")
        self.write("src/rules/x.ts")
        body = "`src/components/` `src/rules/`"
        self.assertEqual(self.paths("changed", body, changed=("src/components/README.md",)), [])
        self.assertEqual(self.links(body, changed=("src/rules/a.md",))[3:], [["changed", "src/rules/a.md", "削除"]])

    def test_changed_path_quoted_by_git_is_decoded(self):
        quoted = '"docs/rules/' + "".join(f"\\{b:03o}" for b in "規約".encode()) + '.md"'
        self.assertEqual(self.links("`docs/rules/規約.md`", changed=(quoted,))[-1], ["changed", "docs/rules/規約.md", "削除"])

    def test_changed_candidates_are_marked(self):
        self.write("docs/rules/a.md")
        self.write("docs/rules/b.md")
        self.write("docs/guide/c.md")
        rows = self.links("`docs/rules/` `docs/guide/`", changed=("CLAUDE.md", "docs/rules/b.md", "docs/guide/c.md", "src/x.py"))
        self.assertEqual([r[1] for r in rows if r[0] == "changed"], ["CLAUDE.md", "docs/rules/b.md", "docs/guide/"])
        self.assertEqual(self.paths("changed", changed=("docs/guide/x.py",)), [], "文書でない変更は数えない")

    def test_excerpt_is_short_and_has_no_control_characters(self):
        self.write("docs/a.md")
        row = self.links("あ" * 200 + "\t`docs/a.md`\x07" + "い" * 200)[3]
        self.assertEqual(row[3], "あ" * 79 + " `docs/a.md` " + "い" * 79)

    def test_hostile_input_finishes(self):
        self.write("docs/rules/a.md")
        for junk in ("<!--" * 100000, "](" * 200000, "`" * 400000, "` `` ``` " * 40000, "[" * 400000, "@" * 400000):
            with self.subTest(junk=junk[:8]):
                self.assertEqual(self.paths("rule", "`docs/rules/a.md`\n" + junk), ["docs/rules/a.md"])
                self.links("\n".join(junk[i:i + 4000] for i in range(0, len(junk), 4000)))


class RuleDocsFlowTest(unittest.TestCase):
    """規約整合の手順が、2 つの skill で同じ guide とプロンプトを引く（GitHub issue #774）."""

    GUIDE = PLUGIN / "references" / "rule-docs-guide.md"

    def test_both_skills_pass_the_same_prompt_and_guide(self):
        for name in ("review", "self-review"):
            with self.subTest(skill=name):
                text = flow_text(PLUGIN / "skills" / name / "SKILL.md")
                self.assertIn("`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/claude-md-compliance.md`", text)
                self.assertIn("`${CLAUDE_PLUGIN_ROOT}/references/rule-docs-guide.md`", text)
                self.assertIn("| 規約整合 | {claude-md-compliance 1 体", text)
                self.assertRegex(text, r"(?m)^\*\*規約整合\*\*: ")

    def test_guide_lists_the_reasons_publish_accepts(self):
        section = re.search(r"(?ms)^## 3\. .*?(?=^## 4\. )", self.GUIDE.read_text(encoding="utf-8")).group(0)
        listed = set(re.findall(r"(?m)^\| `([a-z-]+)` \|", section))
        self.assertEqual(listed, {"emergency", "no-delta", "scope", "no-rule-docs", "not-rules"})
        publish = (PLUGIN / "scripts" / "publish-review-event.sh").read_text(encoding="utf-8")
        entry = re.search(r'"claude_md_compliance": *[({\[]([^)}\]]*)[)}\]]', publish).group(1)
        self.assertEqual(set(re.findall(r'"([a-z-]+)"', entry)), listed)

    def test_comment_polish_keeps_the_shared_rule_and_adds_the_repo_rule_outside(self):
        text = (PLUGIN / "references" / "prompts" / "focus" / "comment-polish.md").read_text(encoding="utf-8")
        inside = re.search(r"(?s)<!-- COMMENT-RULE:START.*?COMMENT-RULE:END[^\n]*", text).group(0)
        self.assertNotIn("rule_docs", inside)
        self.assertIn("rule_docs:", text.replace(inside, ""))


class WriteReadbackFlowTest(unittest.TestCase):
    """書いた値の読み戻しを、2 つの skill のコメント整合の係が同じ条件・同じ担当で見る（GitHub issue #709）."""

    PROMPT = PLUGIN / "references" / "prompts" / "focus" / "comment-accuracy.md"

    def flow(self, name: str) -> str:
        return flow_text(PLUGIN / "skills" / name / "SKILL.md")

    def test_both_skills_start_the_reviewer_on_a_write(self):
        for name in ("review", "self-review"):
            with self.subTest(skill=name):
                row = re.search(r"(?m)^\| コメント整合（comment-accuracy） \|.*$", self.flow(name)).group(0)
                self.assertIn("`format-write`", row)
                self.assertIn("no-signal", row)

    def test_both_skills_ask_for_the_readback_and_report_it(self):
        for name in ("review", "self-review"):
            with self.subTest(skill=name):
                text = self.flow(name)
                self.assertNotIn("出すのはコードとコメントの食い違い（A 系統。severity 付き）だけ", text)
                self.assertIn("出すのはコードとコメントの食い違い（A 系統。severity 付き）と、書いた値の読み戻し", text)
                self.assertRegex(text, r"(?m)^- \*\*読み戻しの重複\*\*")
                line = re.search(r"(?m)^\*\*コメント整合\*\*: .*$", text).group(0)
                for want in ("読み戻せない値 M 件", "読み戻し: 未確認", "判定できず（⚠️ 欠損観点）", "見ていない"):
                    self.assertIn(want, line)

    def test_a_readback_finding_is_merged_only_after_scoring(self):
        """先にまとめると、一方のタグ・上限・降格がもう一方にも効き、単独なら本文に出た指摘が消える（#709）."""
        for name, early, late in (("review", "step-5.md", "step-6.md"), ("self-review", "step-4.md", "step-5.md")):
            with self.subTest(skill=name):
                refs = PLUGIN / "skills" / name / "references"
                rule = re.search(r"(?m)^- \*\*読み戻しの重複\*\*.*$", (refs / early).read_text(encoding="utf-8")).group(0)
                self.assertIn("ここではまとめない", rule)
                self.assertIn("手順 6.6", rule)
                steps = re.findall(r"(?m)^([0-9.]+)\. \*\*", (refs / late).read_text(encoding="utf-8"))
                self.assertEqual(steps[steps.index("6.6") + 1], "7")

    def test_the_prompt_lists_inputs_that_break_common_readers(self):
        """囲み文字・引用符・前後の空白・終端は、行単位の読む側で値が変わる。空文字と区切りは変わらない側の対照."""
        cells = set(re.findall(r'`("(?:[^"\\`]|\\.)*")`', self.PROMPT.read_text(encoding="utf-8")))
        inputs = {json.loads(c) for c in cells}
        self.assertLessEqual({"[x]", "{x}", '"x"', " x ", "", "a: b", "x\ny", "x\n---", "true", "01"}, inputs)

    def test_the_prompt_requires_both_sides_and_a_changing_input(self):
        text = self.PROMPT.read_text(encoding="utf-8")
        self.assertIn("[読み戻し]", text)
        self.assertIn("## write-readback", text)
        self.assertIn("書く側の `file:line`・読む側の `file:line`・値が変わる入力 1 つ", text)


class RulesForPathsTest(unittest.TestCase):
    """`rules_for_paths.py` は第三者の PR が置いた規約も読むので、入力の形で止まらず、外のファイルを出さない."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "repo"
        (self.root / ".claude/rules").mkdir(parents=True)
        self.addCleanup(self.tmp.cleanup)

    def rule(self, name: str, body: str) -> None:
        (self.root / ".claude/rules" / name).write_text(body, encoding="utf-8")

    def run_rules(self, *changed: str) -> list[str]:
        res = subprocess.run([sys.executable, str(PLUGIN / "scripts/lib/rules_for_paths.py"), str(self.root)],
                             input="\n".join(changed) + "\n", capture_output=True, encoding="utf-8", timeout=20)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.splitlines()

    def test_brace_bomb_and_repeated_globstars_finish(self):
        self.rule("bomb.md", "---\npaths: [\"" + "{a,b}" * 25 + "\"]\n---\n")
        self.rule("deep.md", "---\npaths:\n  - \"" + "**/" * 40 + "z\"\n---\n")
        self.assertEqual(self.run_rules("x/" * 60 + "y"), [], "当たらず、時間切れにもならない")

    def test_yaml_end_of_line_comments_are_ignored(self):
        self.rule("block.md", "---\npaths:\n  - \"src/api/**\"  # API 層\n  - lib/*.py # lib\n---\n")
        self.rule("inline.md", "---\npaths: [\"docs/*.md\"]  # 文書\n---\n")
        self.assertEqual(self.run_rules("src/api/a.ts"), [".claude/rules/block.md"])
        self.assertEqual(self.run_rules("lib/x.py"), [".claude/rules/block.md"])
        self.assertEqual(self.run_rules("docs/a.md"), [".claude/rules/inline.md"])

    def _lib(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("rules_for_paths", PLUGIN / "scripts/lib/rules_for_paths.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_an_unclosed_list_ending_in_a_comment_finishes(self):
        self.rule("open.md", "---\npaths: [a, #\n---\n")
        self.assertEqual(self.run_rules("a"),
                         [".claude/rules/open.md", "\t.claude/rules/open.md\t配列の終わりを読めない"])

    def test_brace_expansion_stops_at_the_limit_exactly(self):
        lib = self._lib()
        self.assertEqual(lib.expand_braces("{a,b,c,d}", 3), ["a", "b", "c"])
        self.assertEqual(len(lib.expand_braces("{a,b}" * 11)), lib.MAX_PATTERNS)

    def test_a_rule_without_frontmatter_is_always_listed(self):
        """本文に `paths:` と書いてあっても frontmatter ではない。空のファイルも止まらずに出す."""
        self.rule("body.md", "# 規約\npaths: src/*.ts\n---\n")
        self.rule("empty.md", "")
        self.assertEqual(self.run_rules("docs/a.md"), [".claude/rules/body.md", ".claude/rules/empty.md"])

    def test_a_rule_whose_frontmatter_has_no_paths_is_always_listed(self):
        self.rule("desc.md", "---\ndescription: 規約\n---\n# 規約\n")
        self.assertEqual(self.run_rules("docs/a.md"), [".claude/rules/desc.md"])

    def test_paths_are_read_as_yaml(self):
        """GitHub issue #756."""
        lib = self._lib()
        for paths, want in (
            # 1 行の配列・`- ` の列・文字列
            ('paths: ["a/*.ts", b.py]', ["a/*.ts", "b.py"]),
            ('paths: ["{a,b}/*.ts"]  # x', ["{a,b}/*.ts"]),
            ('paths:\n  - "a"\n\n  - b  # x\nother: 1\n  - c', ["a", "b"]),
            ('paths:\n- a\n- b', ["a", "b"]),
            ('paths: src/{a,b}.ts  # x', ["src/{a,b}.ts"]),
            # コメントだけの行
            ('paths:\n  # x\n  - a', ["a"]),
            ('paths:  # x\n# y\n  - a\n# z\n  # - w\n  - b', ["a", "b"]),
            ('paths:\n  - # x\n  - a', ["a"]),
            # 複数行の配列
            ('paths: [\n  "a",\n  b,\n]\nother: ["c"]', ["a", "b"]),
            ('paths: ["a",  # x, y]\n  # "z",\n  "{b,c}/#d"]  # w', ["a", "{b,c}/#d"]),
            ('paths:\n  # x\n  [a,\n   "b" ]', ["a", "b"]),
            ('paths: ["a,b", "c]d", it\'s, "[ab].ts", e#f]', ["a,b", "c]d", "it's", "[ab].ts", "e#f"]),
            ('paths: [#x\n  a,#y\n  b]', ["a", "b"]),
            ('paths: [docs/my\n    file.md, "x\n   y"]', ["docs/my file.md", "x y"]),
            ('paths: [~, a, null]', ["a"]),
            # YAML としては読めないが、glob として読む
            ('paths: ["a", {c,d}.py, x[1,2].ts]', ["a", "{c,d}.py", "x[1,2].ts"]),
            ('paths:\n  - **/*.ts\n  - {a,b}.py', ["**/*.ts", "{a,b}.py"]),
            # カンマ区切りの文字列
            ('paths: a/*.ts, "b"', ["a/*.ts", '"b"']),
            ('paths: "src/{a,b}.ts, c/**"', ["src/{a,b}.ts", "c/**"]),
            ('paths:\n  a, b', ["a", "b"]),
            ('paths: "src/{a,{b,c}}.ts, d[1,2].ts"', ["src/{a,{b,c}}.ts", "d[1,2].ts"]),
        ):
            with self.subTest(paths=paths):
                self.assertEqual(lib.rule_paths(f"---\n{paths}\n---\n# x\n"), want)

    def test_unreadable_paths_are_listed_with_a_reason(self):
        """読めない形と空の値は、当たる変更ファイルが無くても規約を外さない（GitHub issue #756）."""
        for paths in (
            'paths: ["a"', 'paths: ["a', 'paths: ["a" # ]', 'paths: ["a" b]', 'paths: ["a"\n  "b"]', 'paths: ["a"] b',
            "paths: ['it''s']", "paths: [{a, b]", "paths: [[a, b]]", 'paths:\n  - "a', 'paths:\n  - "a" b',
            'paths:\n  - "a"#b', "paths:\n  - a\n    b", "paths:\n  - [a, b]", "paths: |\n  a", "paths:\n  - |\n    a",
            "paths: >\n  a", "paths: |", "paths: >", "paths: a,\n  b", "paths:", "paths: []", 'paths: ""', "paths:\n  # x\nother: 1",
            "paths: null", "paths: ~  # x", "paths:\n  - null", "paths:\n  a: b", "paths: {a: b}", "paths:\n  - a:",
            'paths: &g ["a"]', 'paths:\n  - &g "a"', "paths: !!str a", 'paths: ["a\\", b"]', 'paths:\n  - "a\\" # b"',
            'paths:\n  - "docs/\\u8a2d/*.md"', "paths: {a, b", "paths: a}, b",
            'paths:\n  - - "a"', "paths: - a", "paths: *g", "paths: [*g]", """paths: {"a":1}""", "paths: true", "paths:\n  - 1",
        ):
            with self.subTest(paths=paths):
                self.rule("x.md", f"---\n{paths}\n---\n")
                rows = self.run_rules("zzz")
                self.assertEqual(len(rows), 2)
                self.assertEqual(rows[0], ".claude/rules/x.md")
                self.assertRegex(rows[1], r"^\t\.claude/rules/x\.md\t.+")

    def test_non_ascii_does_not_stop_the_listing_when_stdio_is_ascii(self):
        self.rule("a.md", "---\npaths: [\n---\n")
        self.rule("b.md", "---\npaths: 設計/*.md\n---\n")
        with mock.patch.dict(os.environ, {"PYTHONIOENCODING": "ascii"}):
            rows = self.run_rules("設計/x.md")
        self.assertEqual([r for r in rows if not r.startswith("\t")], [".claude/rules/a.md", ".claude/rules/b.md"])

    def test_long_unreadable_input_finishes(self):
        for i, paths in enumerate(("[" + "a," * 200000, "[" + " " * 200000, "[" + "{" * 200000, "{," * 100000, "a" + " " * 200000 + "b")):
            self.rule(f"{i}.md", f"---\npaths: {paths}\n---\n")
        self.assertEqual([r for r in self.run_rules("zzz") if not r.startswith("\t")],
                         [f".claude/rules/{i}.md" for i in range(4)])

    def test_a_rules_dir_that_links_to_itself_lists_nothing(self):
        """Python 3.12 までの `Path.resolve()` は symlink の輪で例外を投げるので、その前に抜ける."""
        (self.root / ".claude/rules").rmdir()
        (self.root / ".claude/rules").symlink_to("rules")
        self.assertEqual(self.run_rules("a.txt"), [])

    def test_symlink_to_a_file_inside_the_repo_but_outside_rules_is_not_listed(self):
        (self.root / ".env").write_text("SECRET=1\n", encoding="utf-8")
        (self.root / ".claude/rules/env.md").symlink_to(self.root / ".env")
        self.rule("ok.md", "# ok\n")
        self.assertEqual(self.run_rules("a.txt"), [".claude/rules/ok.md"])


class TriageModelGenerationTest(DiffScriptTestBase):
    """Phase 0 に実行世代を出す（GitHub issue #210）.

    踏み下げた世代で回した回は検出が落ちるが、それが分かるのは publish 後の集計まで
    待たないといけなかった。ここで見えれば回す前に人が決められる。
    **警告も中止もしない** — どう扱うかは #210 が利用者側へ残した判断。

    測るのは「誤値を出さないこと」に寄せてある。**引けないより誤って引く方が悪い**
    （`orchestration-measurement.md ## 13.1`「縮退先は欠測であって誤値ではない」）。
    """

    SID = "11111111-2222-3333-4444-555555555555"

    def setUp(self) -> None:
        super().setUp()
        # triage は diff が空だと exit 1 なので、判定対象を 1 つ置く
        self.write("src/a.ts", "export const a = 1\n")
        self.add()

    def _env_with(self, *models: str, sid: str | None = None, write: bool = True) -> dict:
        """偽 HOME に transcript を置き、そこを指す env を返す.

        **実 transcript を掴ませない** — `git_env.scrub()` は `GIT_*` しか落とさないので、
        `HOME` と `CLAUDE_CODE_SESSION_ID` を明示しないとテストが開発機の実セッションを
        読んでしまう（環境の不在に頼らない / docs/testing-pitfalls.md）。
        """
        home = self.root / "home"
        if write:
            d = home / ".claude" / "projects" / "proj"
            d.mkdir(parents=True, exist_ok=True)
            (d / ("%s.jsonl" % self.SID)).write_text("\n".join(
                json.dumps({"type": "assistant", "timestamp": "2026-09-03T00:0%d:00Z" % i,
                            "message": {"model": m, "usage": {"output_tokens": 1}}})
                for i, m in enumerate(models)) + "\n", encoding="utf-8")
        else:
            home.mkdir(parents=True, exist_ok=True)
        env = self._env(HOME=str(home))
        if sid is not None:
            env["CLAUDE_CODE_SESSION_ID"] = sid
        else:
            env.pop("CLAUDE_CODE_SESSION_ID", None)
        return env

    def _models(self, env: dict) -> str | None:
        res = self.run_in(TRIAGE, "--base", "HEAD", env=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        return self.kv(res.stdout, "## meta").get("models")

    def test_a_single_generation_is_reported(self):
        """引けたときは世代をそのまま出す."""
        self.assertEqual(
            self._models(self._env_with("claude-opus-5", sid=self.SID)), "claude-opus-5")

    def test_a_mixed_session_is_not_collapsed_to_one_generation(self):
        """途中で `/model` を切り替えた回を単一世代に倒さない（#169）."""
        got = self._models(self._env_with("claude-opus-4-8", "claude-opus-5", sid=self.SID))
        self.assertEqual(got, "混在（claude-opus-4-8/claude-opus-5）")

    def test_no_session_id_stays_silent(self):
        """縮退①: セッションを特定できない回は**行ごと出さない**."""
        self.assertIsNone(self._models(self._env_with("claude-opus-5", sid=None)))

    def test_an_unresolvable_session_stays_silent(self):
        """縮退②: id が transcript に解決しない回。

        **`ls -t` の最新へ倒さない** — 同一リポジトリで並行セッションがあると
        他セッションの世代を誤値として出す。
        """
        self.assertIsNone(self._models(
            self._env_with("claude-opus-5", sid="99999999-0000-0000-0000-000000000000")))

    def test_placeholder_models_stay_silent(self):
        """縮退③: 実モデル名が 1 つも無い回（`<synthetic>` 等のプレースホルダのみ）."""
        self.assertIsNone(self._models(self._env_with("<synthetic>", sid=self.SID)))

    def test_the_value_never_carries_the_sub_generation(self):
        """**Phase 0 の `sub` は「前回の fleet の世代」**なので値に混ぜない.

        混ぜると、これから起動する fleet の世代だと読まれる。
        """
        got = self._models(self._env_with("claude-opus-5", sid=self.SID))
        self.assertNotIn("sub", got or "")
        self.assertNotIn("/", got or "", "sub 側が値に漏れている")

    def _stderr(self, env: dict) -> str:
        res = self.run_in(TRIAGE, "--base", "HEAD", env=env)
        self.assertEqual(res.returncode, 0, "警告は rc を変えない（FATAL ではない）")
        return res.stderr

    def test_no_generation_warns(self):
        """世代では警告しない（#210 で 4 系の警告を外した）。`models=` の行は出し続ける."""
        for models in (("claude-opus-4-8",), ("claude-opus-5-5",), ("claude-opus-5",),
                       ("claude-opus-4-8", "claude-opus-5")):
            with self.subTest(models=models):
                env = self._env_with(*models, sid=self.SID)
                self.assertNotIn("世代", self._stderr(env))
                self.assertIsNotNone(self._models(env), "`models=` の行が消えている")

    def test_the_run_survives_a_missing_transcript_directory(self):
        """transcript ディレクトリごと無い環境でも Phase 0 は完走する."""
        env = self._env_with(sid=self.SID, write=False)
        res = self.run_in(TRIAGE, "--base", "HEAD", env=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("## size", res.stdout, "後続セクションが出ていない")


class DiffBaseFixture(DiffScriptTestBase):
    """origin を立てずに `refs/remotes/origin/*` を直接置いて、base の食い違いを作る."""

    def setUp(self) -> None:
        super().setUp()
        # 既定ブランチ名は git の設定で変わるので固定する
        self.git("branch", "-M", "main")
        self.init = self.head()

    def head(self) -> str:
        return self.git("rev-parse", "HEAD").stdout.strip()

    def commit_file(self, rel: str) -> str:
        # 中身をファイルごとに変える。同じだと git が削除 + 追加を rename にまとめ、
        # 逆向きに混ざった変更が b/ 側の 1 パスに隠れる
        self.write(rel, f"{rel}\n")
        self.add()
        self.git("commit", "-qm", rel)
        return self.head()

    def set_origin(self, branch: str, sha: str) -> None:
        self.git("update-ref", f"refs/remotes/origin/{branch}", sha)

    def advance_origin(self, *rels: str) -> str:
        """HEAD から一時ブランチでコミットを積み、その先端を origin/main にする（HEAD は動かさない）."""
        back = self.git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        self.git("checkout", "-qb", "tmp-origin")
        for rel in rels:
            tip = self.commit_file(rel)
        self.set_origin("main", tip)
        self.git("checkout", "-q", back)
        self.git("branch", "-D", "tmp-origin")
        return tip

    def stale_local_main(self) -> None:
        """origin/main から切ったブランチで作業し、ローカルの main だけが 2 commits 遅れている状態."""
        self.advance_origin("others1.txt", "others2.txt")
        self.git("checkout", "-qb", "feature", "refs/remotes/origin/main")
        self.commit_file("mine.txt")
        self.git("branch", "-f", "main", self.init)

    def diff_paths(self, out: str) -> set[str]:
        """diff に現れるパス（削除側の a/ も含める）. テストのパスは空白を含まない."""
        diff = Path(self.kv(out, "## meta")["diff_file"]).read_text(encoding="utf-8")
        paths: set[str] = set()
        for line in diff.splitlines():
            if line.startswith("diff --git "):
                _, _, a, b = line.split(" ")
                paths.update((a[2:], b[2:]))
        return paths

    def triage(self, base: str) -> subprocess.CompletedProcess[str]:
        res = self.run_in(TRIAGE, "--base", base)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res


class TriageDiffBaseTest(DiffBaseFixture):
    """diff の起点（GitHub issue #253）。**起点を誤っても diff は出る**ので、中身で見る."""

    def test_stale_local_base_takes_the_origin_merge_base(self):
        """issue の再現: ローカルの main が遅れていると、他で取り込まれた変更まで混ざっていた."""
        self.stale_local_main()
        origin = self.git("rev-parse", "refs/remotes/origin/main").stdout.strip()
        res = self.triage("main")
        self.assertEqual(self.diff_paths(res.stdout), {"mine.txt"})
        # 規模は diff 本体と別の `git diff --numstat` で数える。片方だけ起点がずれても落とす
        self.assertEqual(self.kv(res.stdout, "## size")["total_files"], "1")
        meta = self.kv(res.stdout, "## meta")
        self.assertEqual(meta["base"], "origin/main")
        self.assertEqual(meta["diff_base"], origin)
        self.assertIn("⚠️ base: ローカルの main が origin/main より 2 commits 遅れている", res.stderr)

    def test_unpushed_local_base_is_not_replaced_by_origin(self):
        """origin を無条件に優先すると、未 push のコミットが逆向きに混ざる."""
        self.set_origin("main", self.init)
        self.commit_file("unpushed.txt")
        self.git("checkout", "-qb", "feature")
        self.commit_file("mine.txt")
        res = self.triage("main")
        self.assertEqual(self.diff_paths(res.stdout), {"mine.txt"})
        self.assertEqual(self.kv(res.stdout, "## meta")["base"], "main")
        self.assertNotIn("⚠️ base", res.stderr)

    def test_base_advanced_after_branching_is_not_reverse_diffed(self):
        """直接比較（`main..HEAD`）だと、切った後に main へ入った変更が削除として混ざる."""
        self.git("checkout", "-qb", "feature")
        self.commit_file("mine.txt")
        self.git("checkout", "-q", "main")
        self.commit_file("later.txt")
        self.git("checkout", "-q", "feature")
        res = self.triage("main")
        self.assertEqual(self.diff_paths(res.stdout), {"mine.txt"})
        self.assertEqual(self.kv(res.stdout, "## size")["total_files"], "1")

    def test_diff_base_matches_the_pre_image_when_base_advanced(self):
        """`base=` の ref の先端は切った後に進むので、agent の `git show` には `diff_base=` を渡す."""
        self.write("f.txt", "a\nguard\n")
        self.add()
        self.git("commit", "-qm", "f")
        branch_point = self.head()
        self.git("checkout", "-qb", "feature")
        self.commit_file("mine.txt")
        self.git("checkout", "-q", "main")
        self.write("f.txt", "a\n")
        self.add()
        self.git("commit", "-qm", "main drops guard")
        self.git("checkout", "-q", "feature")
        meta = self.kv(self.triage("main").stdout, "## meta")
        self.assertEqual(meta["base"], "main")
        self.assertEqual(meta["diff_base"], branch_point)
        self.assertEqual(self.git("show", f"{meta['diff_base']}:f.txt").stdout, "a\nguard\n")

    def test_staged_run_has_no_diff_base(self):
        """`--staged` は起点を解決しないので `diff_base=` を出さない（前回値や空値を出さない）."""
        self.write("mine.txt", "x\n")
        self.add()
        res = self.run_in(TRIAGE, "--base", "main", "--staged")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn("diff_base", self.kv(res.stdout, "## meta"))
        self.assertEqual(self.kv(res.stdout, "## meta")["base"], "main", "meta 自体は出ている")

    def test_equal_merge_bases_keep_the_local_ref_without_warning(self):
        """base ブランチ上で未コミットの変更だけを見る回。origin が先にいても分岐点は同じ."""
        self.advance_origin("others.txt")
        self.write("mine.txt", "x\n")
        self.add()
        res = self.triage("main")
        self.assertEqual(self.diff_paths(res.stdout), {"mine.txt"})
        self.assertEqual(self.kv(res.stdout, "## meta")["base"], "main")
        self.assertNotIn("⚠️ base", res.stderr)

    def test_branch_only_on_origin_resolves_without_warning(self):
        """ローカルに無いブランチ名も origin 側で解決する（遅れを比べる相手が無いので鳴らさない）."""
        self.set_origin("develop", self.init)
        self.commit_file("mine.txt")
        res = self.triage("develop")
        self.assertEqual(self.diff_paths(res.stdout), {"mine.txt"})
        self.assertEqual(self.kv(res.stdout, "## meta")["base"], "origin/develop")
        self.assertNotIn("⚠️ base", res.stderr)

    def test_rev_expression_is_not_resolved_on_origin(self):
        """`HEAD~1` を `refs/remotes/origin/HEAD~1` として解決させない.

        origin/HEAD が HEAD より先にいると、そちらの分岐点が HEAD 自身になり diff が空になる。
        """
        self.commit_file("mine.txt")
        self.advance_origin("others1.txt", "others2.txt")
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        res = self.triage("HEAD~1")
        self.assertEqual(self.diff_paths(res.stdout), {"mine.txt"})

    def test_unrelated_history_falls_back_to_a_direct_comparison(self):
        """共通の履歴が無い base は従来どおり先端と直接比べる（解決できない扱いにしない）."""
        self.git("checkout", "-q", "--orphan", "other")
        self.git("rm", "-rqf", "--ignore-unmatch", ".")
        self.commit_file("theirs.txt")
        self.git("checkout", "-q", "main")
        self.commit_file("mine.txt")
        res = self.triage("other")
        self.assertIn("mine.txt", self.diff_paths(res.stdout))


DIFF_BASE = PLUGIN / "scripts" / "lib" / "diff-base.sh"


class DiffBaseCliTest(DiffBaseFixture):
    """`bash lib/diff-base.sh <base>` — SKILL 本文でモデルが読む diff を、スクリプトと同じ起点に揃える出口."""

    def test_stale_local_base_prints_the_origin_merge_base_and_warns(self):
        self.stale_local_main()
        origin = self.git("rev-parse", "refs/remotes/origin/main").stdout.strip()
        res = self.run_in(DIFF_BASE, "main")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.splitlines(), ["base=origin/main", f"diff_base={origin}"])
        self.assertIn("⚠️ base: ローカルの main が origin/main より 2 commits 遅れている", res.stderr)

    def test_up_to_date_base_is_silent(self):
        self.git("checkout", "-qb", "feature")
        self.commit_file("mine.txt")
        res = self.run_in(DIFF_BASE, "main")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.splitlines(), ["base=main", f"diff_base={self.init}"])
        self.assertEqual(res.stderr, "")

    def test_unresolvable_base_exits_2_without_output(self):
        res = self.run_in(DIFF_BASE, "no-such-ref")
        self.assertEqual(res.returncode, 2)
        self.assertIn("base ref を解決できない", res.stderr)
        self.assertEqual(res.stdout, "")

    def test_sourcing_prints_nothing(self):
        """source されたときは黙る（出すと triage-signals.sh の `## meta` に混ざる）. 直接実行の対は上の 3 本."""
        res = subprocess.run(["bash", "-c", '. "$1" main', "sh", str(DIFF_BASE)], cwd=self.root,
                             capture_output=True, text=True, env=self._env(), timeout=60)
        self.assertEqual((res.returncode, res.stdout, res.stderr), (0, "", ""))


BASE_BRANCH = PLUGIN / "scripts" / "lib" / "base-branch.sh"


class BaseBranchCliTest(DiffBaseFixture):
    """`bash lib/base-branch.sh [<base>]` — base branch の決め方（GitHub issue #274）.

    統合ブランチから切ったブランチで default branch（main）を掴むと、統合ブランチの他の変更まで
    diff に混ざり、editor でタスクの diff だけを見られない。**誤った候補を掴むより default に落ちる側を厚く見る**。
    """

    def resolve(self, *args: str) -> dict[str, str]:
        res = self.run_in(BASE_BRANCH, *args)
        self.assertEqual(res.returncode, 0, res.stderr)
        return dict(l.split("=", 1) for l in res.stdout.splitlines())

    def set_default(self, branch: str = "main") -> None:
        self.set_origin(branch, self.init)
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", f"refs/remotes/origin/{branch}")

    def test_explicit_argument_wins(self):
        self.git("branch", "project/x")
        self.git("checkout", "-qb", "feat", "project/x")
        self.assertEqual(self.resolve("release"), {"base_branch": "release", "base_source": "arg"})

    def test_branch_created_from_an_integration_branch(self):
        self.set_default()
        self.git("branch", "project/x")
        self.git("checkout", "-qb", "feat", "project/x")
        self.assertEqual(self.resolve(), {"base_branch": "project/x", "base_source": "reflog"})

    def test_branch_created_from_the_remote_integration_branch(self):
        """`origin/` を外したブランチ名にする（diff-base.sh がローカルと origin の両方を見る）."""
        self.set_default()
        self.set_origin("project/x", self.init)
        self.git("checkout", "-qb", "feat", "refs/remotes/origin/project/x")
        self.assertEqual(self.resolve()["base_branch"], "project/x")

    def test_branch_created_without_a_start_point_uses_the_branch_it_was_on(self):
        self.set_default()
        self.git("checkout", "-qb", "project/x")
        self.git("checkout", "-qb", "feat")
        self.assertEqual(self.resolve(), {"base_branch": "project/x", "base_source": "reflog"})

    def test_worktree_branch_records_its_start_point(self):
        self.set_default()
        self.git("branch", "project/x")
        wt = self.root.parent / (self.root.name + "-wt")
        self.git("worktree", "add", "-q", "-b", "feat", str(wt), "project/x")
        self.addCleanup(lambda: self.git("worktree", "remove", "--force", str(wt)))
        res = self.run_in(BASE_BRANCH, cwd=wt)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("base_branch=project/x", res.stdout.splitlines())

    # --- default に落ちる条件 ---
    def test_own_upstream_is_not_a_base(self):
        """`git checkout -b feat origin/feat`（fetch で入ってきたブランチ）は自分自身を base にしない."""
        self.set_default()
        self.set_origin("feat", self.init)
        self.git("checkout", "-qb", "feat", "refs/remotes/origin/feat")
        self.assertEqual(self.resolve(), {"base_branch": "main", "base_source": "default"})

    def test_deleted_start_branch_falls_back(self):
        self.set_default()
        self.git("branch", "gone")
        self.git("checkout", "-qb", "feat", "gone")
        self.git("branch", "-D", "gone")
        self.assertEqual(self.resolve()["base_source"], "default")

    def test_start_point_given_as_a_commit_falls_back(self):
        self.set_default()
        self.git("checkout", "-qb", "feat", self.init)
        self.assertEqual(self.resolve()["base_source"], "default")

    def test_branch_created_from_detached_head_falls_back(self):
        self.set_default()
        self.git("checkout", "-q", "--detach")
        self.git("checkout", "-qb", "feat")
        self.assertEqual(self.resolve()["base_source"], "default")

    def test_detached_head_falls_back(self):
        self.set_default()
        self.git("checkout", "-q", "--detach")
        self.assertEqual(self.resolve(), {"base_branch": "main", "base_source": "default"})

    def test_nothing_resolvable_exits_2(self):
        self.git("checkout", "-q", "--detach")
        res = self.run_in(BASE_BRANCH)
        self.assertEqual(res.returncode, 2)
        self.assertIn("FATAL", res.stderr)
        self.assertEqual(res.stdout, "")

    def test_sourcing_prints_nothing(self):
        res = subprocess.run(["bash", "-c", '. "$1"', "sh", str(BASE_BRANCH)], cwd=self.root,
                             capture_output=True, text=True, env=self._env(), timeout=60)
        self.assertEqual((res.returncode, res.stdout, res.stderr), (0, "", ""))


class BaseBranchRefreshTest(DiffBaseFixture):
    """`--refresh`: origin から取り直し、ローカルの base を早送りできるときだけ進める（GitHub issue #274）.

    **ローカルを書き換えるのは早送りだけ**。別の作業ツリーでチェックアウト中・未 push のコミットがある・
    ブランチでない指定は進めない。origin は使い捨ての bare リポジトリ。
    """

    def setUp(self) -> None:
        super().setUp()
        self.origin_dir = self.root.parent / (self.root.name + "-origin.git")
        subprocess.run(["git", "init", "-q", "--bare", str(self.origin_dir)], capture_output=True,
                       env=self._env(), check=True)
        self.addCleanup(lambda: __import__("shutil").rmtree(self.origin_dir, ignore_errors=True))
        self.git("remote", "add", "origin", str(self.origin_dir))
        self.git("branch", "project/x")
        self.git("push", "-q", "origin", "main", "project/x")

    def advance_remote(self, branch: str) -> str:
        """origin の branch にだけコミットを 2 つ積む（ローカルの branch は古いまま）."""
        self.git("checkout", "-qb", "tmp", branch)
        self.commit_file("o1.txt")
        tip = self.commit_file("o2.txt")
        self.git("push", "-q", "origin", f"tmp:{branch}")
        self.git("checkout", "-q", "main")
        self.git("branch", "-D", "tmp")
        return tip

    def refresh(self, *args: str) -> dict[str, str]:
        res = self.run_in(BASE_BRANCH, "--refresh", *args)
        self.assertEqual(res.returncode, 0, res.stderr)
        return dict(l.split("=", 1) for l in res.stdout.splitlines())

    def local(self, branch: str) -> str:
        return self.git("rev-parse", f"refs/heads/{branch}").stdout.strip()

    def test_behind_local_base_is_fast_forwarded(self):
        tip = self.advance_remote("project/x")
        self.git("checkout", "-qb", "feat", "project/x")
        self.assertEqual(self.refresh()["base_refresh"], "fast-forwarded:2")
        self.assertEqual(self.local("project/x"), tip)

    def test_base_checked_out_elsewhere_is_not_moved(self):
        """別の作業ツリーで使っているブランチを動かすと、その作業ツリーの index とずれる."""
        old = self.local("project/x")
        self.advance_remote("project/x")
        self.git("checkout", "-qb", "feat", "project/x")
        wt = self.root.parent / (self.root.name + "-wt2")
        self.git("worktree", "add", "-q", str(wt), "project/x")
        self.addCleanup(lambda: self.git("worktree", "remove", "--force", str(wt)))
        self.assertEqual(self.refresh()["base_refresh"], "behind-checked-out:2")
        self.assertEqual(self.local("project/x"), old)

    def test_up_to_date(self):
        self.git("checkout", "-qb", "feat", "project/x")
        self.assertEqual(self.refresh()["base_refresh"], "up-to-date")

    def test_diverged_local_base_is_not_moved(self):
        self.advance_remote("project/x")
        self.git("checkout", "-q", "project/x")
        mine = self.commit_file("unpushed.txt")
        self.git("checkout", "-qb", "feat")
        self.assertEqual(self.refresh()["base_refresh"], "diverged")
        self.assertEqual(self.local("project/x"), mine)

    def test_non_branch_base_is_not_fetched(self):
        self.git("checkout", "-qb", "feat")
        self.assertEqual(self.refresh("HEAD~0")["base_refresh"], "not-a-branch")

    def test_local_only_base_is_reported_as_not_on_origin(self):
        """origin に無いブランチは「取り直せなかった」ではなく、取り直す相手が無い."""
        self.git("branch", "local-only")
        self.git("checkout", "-qb", "feat", "local-only")
        self.assertEqual(self.refresh()["base_refresh"], "not-on-origin")

    def test_origin_only_base_is_fetched_without_a_local_branch(self):
        self.git("checkout", "-qb", "feat", "project/x")
        self.git("branch", "-D", "project/x")
        self.assertEqual(self.refresh("project/x")["base_refresh"], "no-local")

    def test_without_origin(self):
        self.git("remote", "remove", "origin")
        self.git("checkout", "-qb", "feat", "project/x")
        self.assertEqual(self.refresh()["base_refresh"], "no-origin")


GUIDE_ORDER = PLUGIN / "scripts" / "guide-order.sh"


class GuideOrderTest(DiffBaseFixture):
    """`guide-order.sh` — review-guide の読み順を guide-diff mod へ渡す記録.

    記録が誤っていても mod は何かを表示する（比較先を取り違えれば統合ブランチの変更が混ざった diff、
    群を取り違えれば違う読み順）ので、書かれた中身で見る。
    """

    def setUp(self) -> None:
        super().setUp()
        self.git("checkout", "-qb", "feat")
        self.tip = self.commit_file("mine.txt")
        self.git_dir = Path(self.git("rev-parse", "--absolute-git-dir").stdout.strip())

    def record(self, *args: str, cwd: Path | None = None) -> dict:
        res = self.run_in(GUIDE_ORDER, *args, cwd=cwd)
        self.assertEqual(res.returncode, 0, res.stderr)
        line = res.stdout.strip()
        self.assertTrue(line.startswith("guide_order="), res.stdout)
        return json.loads(Path(line.partition("=")[2]).read_text(encoding="utf-8"))

    def test_writes_the_order_and_the_resolved_merge_base_into_the_git_dir(self):
        res = self.run_in(GUIDE_ORDER, "--diff-base", "main", "--base", "main", "--source", "reflog",
                          "--read", "src/b.ts", "src/a.ts", "--skim", "test/a.test.ts",
                          "--skip", "pnpm-lock.yaml", "docs/x.md")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = self.git_dir / "claude-review-guide.json"
        self.assertEqual(res.stdout, f"guide_order={out}\n")
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(
            {k: data[k] for k in ("schema", "base_branch", "base_source", "diff_base", "head")},
            {"schema": 1, "base_branch": "main", "base_source": "reflog", "diff_base": self.init, "head": self.tip},
            "比較先は ref 名ではなく commit に解決して残す（後で main が進んでも分岐点はずれない）",
        )
        self.assertEqual(data["files"], [
            {"path": "src/b.ts", "group": "read"},
            {"path": "src/a.ts", "group": "read"},
            {"path": "test/a.test.ts", "group": "skim"},
            {"path": "pnpm-lock.yaml", "group": "skip"},
            {"path": "docs/x.md", "group": "skip"},
        ], "読み順（実装の流れ順）を並べ替えない")
        self.assertRegex(data["created_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(self.git("status", "--porcelain").stdout, "", "作業ツリーに何も足さない")

    def test_records_branch_and_the_tree_of_tracked_files(self):
        """帯（review-state）が「回した後に変更があるか」を見る tree（GitHub issue #574）.

        期待値は独立に作る: 変更の無いツリーなら HEAD の tree、追跡ファイルを変えた後は一時 index に `add -u` した tree。
        未追跡のファイルは入れない（帯の比較の `git diff <tree>` も未追跡を見ない）.
        """
        data = self.record("--diff-base", "main", "--base", "main", "--read", "mine.txt")
        self.assertEqual(data["branch"], "feat")
        self.assertEqual(data["tree"], self.git("rev-parse", "HEAD^{tree}").stdout.strip())
        (self.root / "mine.txt").write_text("changed\n")
        (self.root / "untracked.txt").write_text("x\n")
        data = self.record("--diff-base", "main", "--base", "main", "--read", "mine.txt")
        idx = self.root.parent / f"{self.root.name}-idx"
        self.addCleanup(lambda: idx.unlink(missing_ok=True))
        env = dict(scrub(), GIT_INDEX_FILE=str(idx))
        subprocess.run(["git", "read-tree", "HEAD"], cwd=self.root, env=env, check=True)
        subprocess.run(["git", "add", "-u"], cwd=self.root, env=env, check=True)
        expected = subprocess.run(["git", "write-tree"], cwd=self.root, env=env, capture_output=True,
                                  text=True, check=True).stdout.strip()
        self.assertEqual(data["tree"], expected)
        self.assertNotEqual(data["tree"], self.git("rev-parse", "HEAD^{tree}").stdout.strip())
        self.assertEqual(self.git("status", "--porcelain").stdout, " M mine.txt\n?? untracked.txt\n",
                         "本物の index を書き換えない")

    def close(self) -> dict:
        res = self.run_in(GUIDE_ORDER, "--close")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertRegex(res.stdout, r"^walkthrough=\{", "読み順を記録した回の出力と見分けがつく")
        return json.loads((self.git_dir / "claude-review-guide.json").read_text(encoding="utf-8"))

    def test_close_adds_what_the_walkthrough_changed(self):
        """読み合わせの締めで、読み順を記録してから入れた変更と、締めた時点の tree を足す（GitHub issue #685）."""
        (self.root / "mine.txt").write_text("ガイドの前の未コミットの変更\n")
        (self.root / "old draft.txt").write_text("ガイドの前からある未追跡のファイル\n")
        before = self.record("--diff-base", "main", "--base", "main", "--read", "mine.txt")
        closed = self.close()
        self.assertEqual({k: closed["walkthrough"][k] for k in ("files", "added", "deleted", "tree")},
                         {"files": 0, "added": 0, "deleted": 0, "tree": before["tree"]}, "ガイドの前の変更は数えない")
        (self.root / "mine.txt").write_text("a\nb\nc\n")
        (self.root / "draft.txt").write_text("1\n2\n")
        (self.root / "bin.dat").write_bytes(b"\0\1")
        self.git("add", "bin.dat", "old draft.txt")
        self.git("commit", "-qam", "読み合わせの修正をコミットしても数える")
        closed = self.close()
        self.assertEqual({k: closed["walkthrough"][k] for k in ("files", "added", "deleted", "tree")},
                         {"files": 3, "added": 5, "deleted": 1,
                          "tree": self.git("rev-parse", "HEAD^{tree}").stdout.strip()})
        self.assertRegex(closed["walkthrough"]["closed_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual({k: v for k, v in closed.items() if k != "walkthrough"}, before, "ほかの欄は変えない")
        self.assertEqual(self.git("status", "--porcelain").stdout, "?? draft.txt\n")
        self.assertNotIn("walkthrough", self.record("--diff-base", "main", "--base", "main", "--read", "mine.txt"),
                         "ガイドを作り直したら、前の読み合わせは残さない")

    def test_close_keeps_a_tree_that_matches_after_new_files_are_added(self):
        """読み合わせで作ったファイルを git add・commit しただけで、帯が「後で変更がある」にならない."""
        self.record("--diff-base", "main", "--base", "main", "--read", "mine.txt")
        (self.root / "new.test").write_text("1\n")
        w = self.close()["walkthrough"]
        self.assertEqual((w["files"], w["added"]), (1, 1))
        self.assertEqual(self.git("status", "--porcelain").stdout, "?? new.test\n", "本物の index を書き換えない")
        self.git("add", "new.test")
        self.assertEqual(w["tree_added"], self.git("write-tree").stdout.strip())

    def test_close_leaves_out_a_nested_repo_and_files_from_before_the_guide(self):
        """中に置いた別の repo があっても締めを記録でき、帯が比べる tree に足す未追跡のファイルは、読み合わせで作ったものだけ."""
        (self.root / "old draft.txt").write_text("ガイドの前からある未追跡のファイル\n")
        self.record("--diff-base", "main", "--base", "main", "--read", "mine.txt")
        nested = self.root / "nested"
        nested.mkdir()
        self.git("init", "-q", str(nested))
        (nested / "inner.txt").write_text("1\n")
        (self.root / "new.txt").write_text("1\n")
        self.assertIn("?? nested/\n", self.git("status", "--porcelain").stdout, "前提: git は中の repo を 1 項目で出す")
        w = self.close()["walkthrough"]
        self.assertEqual((w["files"], w["added"], w["deleted"]), (1, 1, 0))
        self.assertEqual(self.git("ls-tree", "-r", "--name-only", w["tree_added"]).stdout.splitlines(),
                         sorted([*self.git("ls-files").stdout.splitlines(), "new.txt"]))

    def test_close_does_not_count_plugin_state(self):
        self.record("--diff-base", "main", "--base", "main", "--read", "mine.txt")
        state = self.root / ".claude"
        (state / "verification").mkdir(parents=True)
        for name in (".ui-verify-pending", "events.jsonl", "verification/x.md"):
            (state / name).write_text("x\n")
        self.assertEqual(self.close()["walkthrough"]["files"], 0)
        (state / "settings.json").write_text("{}\n")
        self.assertEqual(self.close()["walkthrough"]["files"], 1)

    def test_close_counts_all_files_from_a_subdirectory_with_diff_relative(self):
        (self.root / "sub").mkdir()
        (self.root / "sub" / "b").write_text("1\n")
        self.git("add", ".")
        self.git("commit", "-qm", "sub")
        self.git("config", "diff.relative", "true")
        self.record("--diff-base", "main", "--base", "main", "--read", "mine.txt")
        (self.root / "mine.txt").write_text("2\n")
        (self.root / "sub" / "b").write_text("2\n")
        res = subprocess.run(["bash", str(GUIDE_ORDER), "--close"], cwd=self.root / "sub", env=scrub(),
                             capture_output=True, text=True)
        self.assertIn('"files":2', res.stdout, res.stderr)

    def test_records_with_more_untracked_files_than_an_argument_holds(self):
        many = self.root / ("d" * 100)
        many.mkdir()
        for i in range(12000):
            (many / f"{i:0100d}").touch()
        self.assertEqual(len(self.record("--diff-base", "main", "--base", "main", "--read", "mine.txt")["untracked"]), 12000)
        self.assertEqual(self.close()["walkthrough"]["files"], 0)

    def test_close_without_a_usable_record_writes_nothing(self):
        out = self.git_dir / "claude-review-guide.json"
        res = self.run_in(GUIDE_ORDER, "--close")
        self.assertEqual((res.returncode, res.stdout, out.exists()), (1, "", False), res.stderr)
        good = self.record("--diff-base", "main", "--base", "main", "--read", "mine.txt")
        for name, over in {"別のブランチ": {"branch": "other"}, "tree が無い": {"tree": ""}, "版違い": {"schema": 2},
                           "tree が消えた": {"tree": "0" * 39 + "1"}}.items():
            with self.subTest(name):
                text = json.dumps(dict(good, **over))
                out.write_text(text, encoding="utf-8")
                res = self.run_in(GUIDE_ORDER, "--close")
                self.assertEqual((res.returncode, res.stdout), (1, ""), res.stderr)
                self.assertIn("WARN:", res.stderr)
                self.assertEqual(out.read_text(encoding="utf-8"), text)
        self.assertEqual(self.run_in(GUIDE_ORDER, "--close", "--read").returncode, 2)

    def test_each_option_may_come_last(self):
        """値を取る 3 つのオプションは、引数の末尾に置いても値を読む."""
        tail = {"--diff-base": self.init, "--base": "main", "--source": "arg"}
        for last, value in tail.items():
            with self.subTest(last=last):
                rest = [x for k, v in tail.items() if k != last for x in (k, v)]
                data = self.record("--read", "a.txt", *rest, last, value)
                self.assertEqual(data["diff_base" if last == "--diff-base" else
                                      "base_branch" if last == "--base" else "base_source"], value)

    def test_paths_are_kept_verbatim(self):
        odd = ['dir with space/a "q".txt', "back\\slash.md", "日本語.md", "-dash.md"]
        data = self.record("--diff-base", "main", "--base", "main", "--read", *odd)
        self.assertEqual([f["path"] for f in data["files"]], odd)
        self.assertEqual(data["base_source"], "unknown", "--source を省いたときの既定")

    def test_a_second_run_replaces_the_record(self):
        self.record("--diff-base", "main", "--base", "main", "--read", "old.txt")
        data = self.record("--diff-base", "main", "--base", "main", "--skim", "new.txt")
        self.assertEqual(data["files"], [{"path": "new.txt", "group": "skim"}])

    def test_linked_worktree_keeps_its_own_record(self):
        """worktree ごとに別の作業なので、記録も分ける（共有の .git に置くと隣の worktree の読み順を開く）."""
        wt = self.root.parent / f"{self.root.name}-wt"
        self.git("worktree", "add", "-q", "-b", "other", str(wt), "main")
        self.addCleanup(lambda: self.git("worktree", "remove", "--force", str(wt)))
        self.record("--diff-base", "main", "--base", "main", "--read", "here.txt")
        data = self.record("--diff-base", "main", "--base", "main", "--read", "there.txt", cwd=wt)
        self.assertEqual(data["files"], [{"path": "there.txt", "group": "read"}])
        mine = json.loads((self.git_dir / "claude-review-guide.json").read_text(encoding="utf-8"))
        self.assertEqual(mine["files"], [{"path": "here.txt", "group": "read"}])

    def test_rejects_bad_arguments_without_writing(self):
        cases = {
            "比較先が無い": ["--base", "main", "--read", "a"],
            "base が無い": ["--diff-base", "main", "--read", "a"],
            "ファイルが無い": ["--diff-base", "main", "--base", "main"],
            "群の前のパス": ["--diff-base", "main", "--base", "main", "a", "--read", "b"],
            "未知のオプション": ["--diff-base", "main", "--base", "main", "--read", "a", "--later", "b"],
            "--diff-base に値が無い": ["--base", "main", "--read", "a", "--diff-base"],
            "--base に値が無い": ["--diff-base", "main", "--read", "a", "--base"],
            "--source に値が無い": ["--diff-base", "main", "--base", "main", "--read", "a", "--source"],
            "commit でない比較先": ["--diff-base", "no-such-ref", "--base", "main", "--read", "a"],
        }
        for name, args in cases.items():
            with self.subTest(name):
                res = self.run_in(GUIDE_ORDER, *args)
                self.assertEqual(res.returncode, 2, res.stderr)
                self.assertIn("FATAL:", res.stderr)
                self.assertEqual(res.stdout, "")
                self.assertFalse((self.git_dir / "claude-review-guide.json").exists())

    def test_outside_git_exits_2(self):
        with tempfile.TemporaryDirectory() as d:
            res = self.run_in(GUIDE_ORDER, "--diff-base", self.init, "--base", "main", "--read", "a",
                              cwd=Path(d))
        self.assertEqual(res.returncode, 2)
        self.assertIn("git の作業ツリーではない", res.stderr)


class ReviewerModelArgumentTest(unittest.TestCase):
    """`--reviewer-model` が reviewer の行だけを替え、他の層を opus のまま残す（GitHub issue #674）.

    口はモデルが読む本文だけにあるので、本文の約束を見る。reviewer の起動行が引数を参照しないと
    Sonnet の腕が Opus のまま記録され、skeptic などの行が引数を参照すると比較の条件が崩れる。
    self-review は組み込みの /code-review を中核にしてから、引数が効くのは spec-compliance の行だけで、
    組み込みを包む agent は替えない（GitHub issue #691）。review も同じ形になった（#712）。
    """

    SKILLS = ("self-review", "review")

    def flow(self, skill: str) -> list[str]:
        return flow_text(PLUGIN / "skills" / skill / "SKILL.md").splitlines()

    def only_line(self, skill: str, needle: str) -> str:
        lines = [ln for ln in self.flow(skill) if needle in ln]
        self.assertEqual(len(lines), 1, f"{skill}: {needle}")
        return lines[0]

    def test_reviewer_launch_switches_only_on_sonnet(self):
        for skill in self.SKILLS:
            with self.subTest(skill=skill):
                line = self.only_line(skill, "spec-compliance の reviewer を `model: opus` で起動する")
                self.assertIn("`--reviewer-model sonnet` があれば spec-compliance の行だけ `model: sonnet`", line)

    def test_other_layers_do_not_follow_the_argument(self):
        others = {
            "review": ["**組み込みを包む agent（必須）**"],
            "self-review": ["**組み込みを包む agent（必須）**", "**Markdown 推敲の相乗り**"],
        }
        for skill, needles in others.items():
            for needle in needles:
                with self.subTest(skill=skill, layer=needle):
                    line = self.only_line(skill, needle)
                    self.assertIn("`model: opus`", line)
                    self.assertNotIn("reviewer-model", line)

    def test_definition_accepts_only_opus_and_sonnet(self):
        for skill in self.SKILLS:
            with self.subTest(skill=skill):
                text = "\n".join(self.flow(skill))
                m = re.search(r"\*\*`--reviewer-model <([a-z|]+)>`", text)
                self.assertIsNotNone(m, skill)
                self.assertEqual(m.group(1), "opus|sonnet")
                self.assertIn("値は `opus` と `sonnet` だけ", text)
                self.assertIn("既定は `opus`", text)

    def test_commands_carry_the_argument_and_the_stop_rule(self):
        for name in self.SKILLS:
            with self.subTest(command=name):
                text = (PLUGIN / "commands" / f"{name}.md").read_text(encoding="utf-8")
                hint = next(ln for ln in text.splitlines() if ln.startswith("argument-hint:"))
                self.assertIn("[--reviewer-model <opus|sonnet>]", hint)
                self.assertIn("値が opus か sonnet でなければ、レビューを始めずに", text)

if __name__ == "__main__":
    unittest.main()

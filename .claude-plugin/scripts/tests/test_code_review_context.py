#!/usr/bin/env python3
"""`fetch-pr-context.sh` / `measure-tokens.sh` の回帰テスト（GitHub issue #138）.

- `fetch-pr-context.sh` … 取得失敗時に**空・古いコンテキストでレビューに倒れないか**。
  空ファイルは「読める」ため reviewer の「読めなかった場合」ガードをすり抜け、
  「過去指摘なし」と誤判定される。
- `measure-tokens.sh` … 計測値そのものの誤り。**窓（`--since`）と体数の意味が揃っているか**が
  実測で 1 度ずれている（`--since 2099-01-01` で `sub.n=0` なのに `sub_agents=8`）。

`gh` は PATH 先頭の stub に差し替える。**stub は本物の flag 体系に合わせる**
（`gh repo view` に `--repo` は無い、等）— ここを緩めると「stub でだけ通る」経路ができる。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
import os
import shutil
import subprocess
import time
import unittest
from pathlib import Path

from test_code_review_scripts import PLUGIN, ScriptTestBase

FETCH = PLUGIN / "scripts" / "fetch-pr-context.sh"
MEASURE = PLUGIN / "scripts" / "measure-tokens.sh"

# 本物の gh の flag 体系を模した stub。
#   - `gh pr view <N> [-R|--repo O/R] --json <fields>`   … --repo あり
#   - `gh repo view [<repository>] --json <fields> [--jq]`… **--repo は無い**（位置引数）
#   - `gh api <path> [--paginate]`
GH_STUB = r'''#!/usr/bin/env python3
import json, os, sys

args = sys.argv[1:]
fixtures = json.load(open(os.environ["GH_FIXTURES"]))


def die(msg, code=1):
    sys.stderr.write(msg + "\n")
    sys.exit(code)


def take_json_fields(rest):
    if "--json" not in rest:
        die("specify one or more comma-separated fields for --json")
    return rest[rest.index("--json") + 1].split(",")


if not args:
    die("usage: gh <command>", 2)

if fixtures.get("stderr_hint"):
    # 最近の gh は成功時にも stderr へ案内の行を出す（GitHub issue #626）
    sys.stderr.write("hint: if you need to wait for this pull request, use `gh event listen`\n")

if args[0] == "pr" and args[1] == "view":
    rest = args[2:]
    pr = rest.pop(0) if rest and not rest[0].startswith("-") else None
    repo = None
    if "--repo" in rest:
        repo = rest[rest.index("--repo") + 1]
    elif "-R" in rest:
        repo = rest[rest.index("-R") + 1]
    if fixtures.get("pr_view_fails"):
        die("could not resolve to a PullRequest")
    if pr != str(fixtures["pr"]):
        die("no pull request found for %r" % pr)
    if fixtures.get("meta_invalid_json") and "body" in " ".join(rest):
        # gh は成功するが中身が JSON でない回（後段の jq が落ちる = 出力途中で失敗する）
        print("{not json")
        sys.exit(0)
    fields = take_json_fields(rest)
    out = {k: v for k, v in fixtures["pr_json"].items() if k in fields}
    for missing in set(fields) - set(out):
        out[missing] = None
    if repo:
        out["_repo"] = repo
    print(json.dumps(out))
elif args[0] == "repo" and args[1] == "view":
    rest = args[2:]
    # 本物の `gh repo view` は --repo を受け付けない（位置引数で渡す）
    for bad in ("--repo", "-R"):
        if bad in rest:
            die("unknown flag: %s" % bad, 1)
    take_json_fields(rest)
    print(fixtures["name_with_owner"])
elif args[0] == "api":
    if fixtures.get("api_fails"):
        die("HTTP 404")
    print(json.dumps(fixtures["line_comments"]))
else:
    die("unknown command: %s" % " ".join(args), 2)
'''

BASE_FIXTURES = {
    "pr": 42,
    "name_with_owner": "acme/widget",
    "pr_json": {
        "number": 42,
        "title": "認証フローの修正",
        "url": "https://github.com/acme/widget/pull/42",
        "author": {"login": "alice"},
        "state": "OPEN",
        "headRefName": "fix/auth",
        "baseRefName": "main",
        "body": "スコープ: ログインのみ",
        "comments": [],
        "reviews": [],
    },
    "line_comments": [],
}


class FetchPrContextTest(ScriptTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.bin = self.root / "tmp" / "bin"
        self.bin.mkdir(parents=True, exist_ok=True)
        stub = self.bin / "gh"
        stub.write_text(GH_STUB, encoding="utf-8")
        stub.chmod(0o755)
        self.fixtures_path = self.root / "tmp" / "fixtures.json"
        self.set_fixtures()

    def set_fixtures(self, **overrides) -> None:
        data = json.loads(json.dumps(BASE_FIXTURES))
        for key, value in overrides.items():
            if key in ("comments", "reviews", "body"):
                data["pr_json"][key] = value
            else:
                data[key] = value
        self.fixtures_path.write_text(json.dumps(data), encoding="utf-8")

    def isolated_bin(self, *names: str) -> Path:
        """指定した名前だけが引ける bin dir を作る（`bash` は常に入れる）.

        **`/usr/bin` や `/bin` を混ぜて「そこには無いはず」に頼ってはいけない。**
        Linux では `/bin` が `/usr/bin` の symlink で、CI には `gh` も `jq` も入っている
        （実測: この前提で書いた 2 件が ubuntu でだけ落ちた）。依存欠落の経路は
        **引けるものを列挙する**側で作る。
        """
        d = self.root / "tmp" / ("bin-" + "-".join(names or ("none",)))
        d.mkdir(parents=True, exist_ok=True)
        for name in ("bash", *names):
            real = shutil.which(name)
            self.assertIsNotNone(real, "%s が見つからない" % name)
            link = d / name
            if not link.exists():
                link.symlink_to(real)
        return d

    def env(self, with_gh: bool = True, with_jq: bool = True) -> dict[str, str]:
        """PATH を組み替える。**依存欠落の経路は PATH を絞って作る**."""
        env = self._env()
        env["GH_FIXTURES"] = str(self.fixtures_path)
        if not with_gh:
            env["PATH"] = str(self.isolated_bin())            # gh も jq も引けない
        elif not with_jq:
            gh_only = self.isolated_bin()                      # bash だけの dir に
            (gh_only / "gh").symlink_to(self.bin / "gh")       # gh stub を足す（jq は無い）
            env["PATH"] = str(gh_only)
        else:
            env["PATH"] = "%s:%s" % (self.bin, env["PATH"])
        return env

    def fetch(self, *args: str, env: dict[str, str] | None = None
              ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(FETCH), *args], cwd=self.root, capture_output=True,
                              text=True, env=env or self.env(), timeout=60)

    # ---- 引数と依存 --------------------------------------------------------
    def test_missing_pr_number_exits_1(self):
        res = self.fetch()
        self.assertEqual(res.returncode, 1)
        self.assertIn("Usage", res.stderr)

    def test_unknown_argument_exits_1(self):
        res = self.fetch("42", "--verbose")
        self.assertEqual(res.returncode, 1)
        self.assertIn("未知の引数", res.stderr)

    def test_repo_flag_without_value_exits_1(self):
        res = self.fetch("42", "--repo")
        self.assertEqual(res.returncode, 1)
        self.assertIn("リポジトリ名", res.stderr)

    def test_missing_gh_exits_1(self):
        res = self.fetch("42", env=self.env(with_gh=False))
        self.assertEqual(res.returncode, 1)
        self.assertIn("gh コマンドが見つかりません", res.stderr)

    def test_missing_jq_exits_1(self):
        res = self.fetch("42", env=self.env(with_jq=False))
        self.assertEqual(res.returncode, 1)
        self.assertIn("jq コマンドが見つかりません", res.stderr)

    # ---- 出力 --------------------------------------------------------------
    def test_renders_every_section(self):
        res = self.fetch("42")
        self.assertEqual(res.returncode, 0, res.stderr)
        for heading in ("## PR コンテキスト", "### PR 情報", "### PR 説明",
                        "### Issue コメント", "### レビューサマリ",
                        "### 行単位レビューコメント"):
            self.assertIn(heading, res.stdout)
        self.assertIn("- #42 認証フローの修正", res.stdout)
        self.assertIn("- 著者: @alice", res.stdout)
        self.assertIn("- Base → Head: main → fix/auth", res.stdout)
        # **本文が出ていること**（reviewer が読む「著者が明示したスコープ」）。
        # 「（空）」に化ける経路があるので、空判定の反対側も同時に固定する
        self.assertIn("スコープ: ログインのみ", res.stdout)
        self.assertNotIn("（空）", res.stdout)

    def test_empty_sections_are_explicit(self):
        """取得できたが空、を「（なし）」で明示する（項目の有無を reviewer が判別できる）."""
        res = self.fetch("42")
        self.assertEqual(res.stdout.count("（なし）"), 3)

    def test_empty_body_is_explicit(self):
        self.set_fixtures(body="")
        res = self.fetch("42")
        self.assertIn("（空）", res.stdout)

    def test_comments_and_reviews_are_flattened_to_one_line_each(self):
        self.set_fixtures(
            comments=[{"author": {"login": "bob"}, "createdAt": "2026-08-01T10:00:00Z",
                       "body": "1 行目\n2 行目"}],
            reviews=[{"author": {"login": "carol"}, "state": "CHANGES_REQUESTED",
                      "submittedAt": "2026-08-02T10:00:00Z", "body": "直して\nほしい"}])
        res = self.fetch("42")
        self.assertIn("- [@bob, 2026-08-01] 1 行目 2 行目", res.stdout)
        self.assertIn("- [@carol, CHANGES_REQUESTED, 2026-08-02] 直して ほしい", res.stdout)

    def test_line_comments_render_replies_indented(self):
        self.set_fixtures(line_comments=[
            {"id": 1, "user": {"login": "bob"}, "path": "src/a.ts", "line": 12,
             "created_at": "2026-08-01T10:00:00Z", "body": "ここ危ない"},
            {"id": 2, "user": {"login": "alice"}, "in_reply_to_id": 1,
             "created_at": "2026-08-01T11:00:00Z", "body": "直した"},
        ])
        res = self.fetch("42")
        self.assertIn("- [#1] [@bob, src/a.ts:12] ここ危ない", res.stdout)
        self.assertIn("  - 返信 [#1 への返信] [@alice] 直した", res.stdout)

    def test_unknown_author_falls_back_instead_of_printing_null(self):
        self.set_fixtures(comments=[{"author": None, "createdAt": "2026-08-01T10:00:00Z",
                                     "body": "退会済みの人"}])
        res = self.fetch("42")
        self.assertIn("@unknown", res.stdout)
        self.assertNotIn("@null", res.stdout)

    def test_repo_flag_targets_another_repository(self):
        """`--repo` 経路は `gh repo view` に渡せない（本物に `--repo` flag が無い）."""
        res = self.fetch("42", "--repo", "acme/widget")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("- #42", res.stdout)

    def test_fetch_failure_exits_nonzero_with_a_labelled_error(self):
        self.set_fixtures(pr_view_fails=True)
        res = self.fetch("42")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("ERROR", res.stderr)

    def test_stderr_hint_on_success_does_not_break_the_json(self):
        """成功時に gh が stderr へ出す行を JSON に混ぜない（GitHub issue #626）."""
        self.set_fixtures(
            stderr_hint=True,
            comments=[{"author": {"login": "bob"}, "createdAt": "2026-08-01T10:00:00Z",
                       "body": "全体へのコメント"}],
            line_comments=[{"id": 1, "user": {"login": "bob"}, "path": "src/a.ts", "line": 12,
                            "created_at": "2026-08-01T10:00:00Z", "body": "ここ危ない"}])
        res = self.fetch("42")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("- #42 認証フローの修正", res.stdout)
        self.assertIn("- [@bob, 2026-08-01] 全体へのコメント", res.stdout)
        self.assertIn("- [#1] [@bob, src/a.ts:12] ここ危ない", res.stdout)
        self.assertNotIn("hint:", res.stdout)

    def test_fetch_failure_reports_the_label_and_the_gh_error(self):
        """stdout と分けても、失敗時のエラー文には gh の stderr が載る."""
        self.set_fixtures(pr_view_fails=True)
        res = self.fetch("42")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("PR メタ情報 の取得に失敗しました: could not resolve to a PullRequest",
                      res.stderr)

    def test_line_comment_api_failure_exits_nonzero(self):
        self.set_fixtures(api_fails=True)
        res = self.fetch("42")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("行単位 review コメント", res.stderr)

    # ---- --save（成功時のみ確定する）---------------------------------------
    def saved_path(self) -> Path:
        res = self.fetch("42", "--save")
        self.assertEqual(res.returncode, 0, res.stderr)
        return Path(res.stdout.strip())

    def test_save_writes_the_file_and_prints_its_path(self):
        path = self.saved_path()
        self.assertTrue(path.is_file())
        self.assertIn("## PR コンテキスト", path.read_text(encoding="utf-8"))

    def test_save_accepts_the_flag_before_the_pr_number(self):
        res = self.fetch("--save", "42")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(Path(res.stdout.strip()).is_file())

    def test_save_leaves_no_file_when_the_fetch_fails(self):
        """空ファイルは「読める」ので reviewer のガードをすり抜ける."""
        self.set_fixtures(pr_view_fails=True)
        res = self.fetch("42", "--save")
        self.assertEqual(res.returncode, 1)
        self.assertIn("ERROR", res.stderr)
        candidates = list((self.root / "tmp").rglob("review-prctx-*"))
        self.assertEqual(candidates, [], "空ファイルも .tmp も残してはいけない")

    def test_save_removes_a_stale_context_when_the_fetch_fails(self):
        """**成功時のみ mv するガードは空ファイル対策であって stale 対策ではない.**

        前回の PR コンテキストが残ると、reviewer は「読めた」と判断して**古い過去指摘**で
        レビューする。縮退先は誤値ではなく欠測（triage-signals.sh の diff と同じ規約）。
        """
        path = self.saved_path()
        path.write_text("## PR コンテキスト\n（前回の実行結果）\n", encoding="utf-8")
        self.set_fixtures(pr_view_fails=True)
        res = self.fetch("42", "--save")
        self.assertEqual(res.returncode, 1)
        self.assertFalse(path.exists(), "古いコンテキストが残ると「読めた」に化ける")

    def test_save_leaves_no_file_when_the_run_fails_after_output_started(self):
        """**部分出力を「完全なコンテキスト」として確定させない.**

        gh は成功するが後段の jq が落ちる回では、tmp に見出しだけが書かれた状態で
        本体が非 0 終了する。空ファイル判定（`-s`）だけを見ていると**中身のある
        部分出力**が通ってしまうので、成否そのものを見る必要がある。
        """
        self.set_fixtures(meta_invalid_json=True)
        res = self.fetch("42", "--save")
        self.assertEqual(res.returncode, 1)
        self.assertIn("ERROR", res.stderr)
        self.assertEqual(list((self.root / "tmp").rglob("review-prctx-*")), [])

    def test_save_path_is_keyed_by_pr_number(self):
        first = self.saved_path()
        self.set_fixtures(pr=7, pr_json=dict(BASE_FIXTURES["pr_json"], number=7))
        res = self.fetch("7", "--save")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotEqual(first, Path(res.stdout.strip()))


class MeasureTokensTest(ScriptTestBase):
    """transcript から集計する。**偽の `$HOME` に合成 transcript を置く**."""

    def setUp(self) -> None:
        super().setUp()
        self.home = self.root / "home"
        (self.home / ".claude" / "projects").mkdir(parents=True)

    def slug(self, path: Path) -> str:
        return "".join(c if c.isalnum() else "-" for c in str(path))

    def project_dir(self, path: Path | None = None) -> Path:
        d = self.home / ".claude" / "projects" / self.slug(path or self.root)
        d.mkdir(parents=True, exist_ok=True)
        return d

    @staticmethod
    def usage_row(ts: str, out: int = 0, cw: int = 0, cr: int = 0, inp: int = 0) -> str:
        return json.dumps({"type": "assistant", "timestamp": ts,
                           "message": {"usage": {"output_tokens": out,
                                                 "cache_creation_input_tokens": cw,
                                                 "cache_read_input_tokens": cr,
                                                 "input_tokens": inp}}})

    def write_session(self, session_id: str, rows: list[str],
                      root: Path | None = None) -> Path:
        path = self.project_dir(root) / ("%s.jsonl" % session_id)
        path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        return path

    def write_subagent(self, session_id: str, name: str, rows: list[str],
                       root: Path | None = None) -> Path:
        d = self.project_dir(root) / session_id / "subagents"
        d.mkdir(parents=True, exist_ok=True)
        path = d / ("%s.jsonl" % name)
        path.write_text("\n".join(rows) + "\n", encoding="utf-8")
        return path

    def env(self) -> dict[str, str]:
        return self._env(HOME=str(self.home))

    def measure(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(MEASURE), *args], cwd=str(cwd or self.root),
                              capture_output=True, text=True, env=self.env(), timeout=60)

    def as_json(self, *args: str, cwd: Path | None = None) -> dict:
        res = self.measure("--json", *args, cwd=cwd)
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def intake_row(self, out: str, name: str) -> int:
        """取り込み内訳の表から `<name>` 行の chars を返す（行が無ければ fail）.

        表は `<名前24桁><件数6桁><chars12桁><占有>` の固定幅。名前の部分一致ではなく
        **行の左端が名前で始まること**を要求する（解説文中の同名語に当たらないため）。
        """
        for line in out.splitlines():
            if line.startswith(name) and "%" in line:
                digits = line[24:].replace(",", "").split()
                self.assertGreaterEqual(len(digits), 2, "表の形が変わった: %r" % line)
                return int(digits[1])
        self.fail("取り込み内訳に %r の行が無い:\n%s" % (name, out))

    # ---- 引数 --------------------------------------------------------------
    def test_unknown_argument_exits_2(self):
        res = self.measure("--nope")
        self.assertEqual(res.returncode, 2)
        self.assertIn("unknown arg", res.stderr)

    def test_flag_without_value_reports_the_error(self):
        """`$2` を素で読むと `set -u` の生エラーだけ出て診断が残らない."""
        for flag in ("--session", "--since"):
            with self.subTest(flag=flag):
                res = self.measure(flag)
                self.assertEqual(res.returncode, 2)
                self.assertIn("値が必要", res.stderr)
                self.assertNotIn("unbound variable", res.stderr)

    def test_missing_transcript_exits_1_and_describes_the_candidates(self):
        # cwd に**最新の**無関係ファイルを置く。候補が空のときガードを外すと
        # `ls -t` が引数なしで cwd を列挙し、その先頭を transcript と誤認する
        decoy = self.root / "decoy.jsonl"
        decoy.write_text("{}\n", encoding="utf-8")
        os.utime(decoy, (time.time() + 60, time.time() + 60))
        res = self.measure()
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("transcript が見つからない", res.stderr)
        self.assertIn("探索した候補 1 件", res.stderr)
        self.assertIn("  - 今の dir の slug: dir が無い", res.stderr)
        self.assert_no_slug(res.stderr)

    def assert_no_slug(self, text: str) -> None:
        """診断にリポジトリのパス由来の slug を出さない（`~` に縮めてもリポジトリ名が読める）."""
        self.assertNotIn(self.slug(self.root), text)
        self.assertNotIn(self.root.name, text)
        self.assertNotIn(str(self.home), text)

    def test_the_candidates_are_described_by_role_and_state(self):
        """worktree からは今の dir とメインの worktree の 2 候補を、パスではなく役割と状態で出す."""
        wt = self.root / "wt"
        subprocess.run(["git", "worktree", "add", "-q", "--detach", str(wt)],
                       cwd=self.root, capture_output=True, env=self.env(), check=True)
        (self.project_dir() / "not-a-transcript.txt").write_text("", encoding="utf-8")
        res = self.measure(cwd=wt)
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("探索した候補 2 件", res.stderr)
        self.assertIn("  - 今の dir の slug: dir が無い\n  - メインの worktree の slug: .jsonl 0 本",
                      res.stderr)
        self.assert_no_slug(res.stderr)
        self.assertNotIn(self.slug(wt), res.stderr)

    def test_the_slug_is_not_printed_without_home_either(self):
        """`$HOME` が空（候補が `/.claude/projects/<slug>`）でも slug を出さない."""
        res = subprocess.run(["bash", str(MEASURE)], cwd=str(self.root), capture_output=True,
                             text=True, env=self._env(HOME=""), timeout=60)
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("  - 今の dir の slug: dir が無い", res.stderr)
        self.assert_no_slug(res.stderr)

    def test_explicitly_missing_session_exits_1(self):
        res = self.measure("--session", str(self.root / "nope.jsonl"))
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("transcript が見つからない", res.stderr)

    def test_list_without_any_session_exits_0(self):
        res = self.measure("--list")
        self.assertEqual(res.returncode, 0)
        self.assertIn("セッションが見つからない", res.stderr)
        self.assertIn("  - 今の dir の slug: dir が無い", res.stderr)
        self.assert_no_slug(res.stderr)

    def test_list_shows_the_candidates(self):
        self.write_session("s1", [self.usage_row("2026-08-17T10:00:00Z", out=1)])
        res = self.measure("--list")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("s1.jsonl", res.stdout)

    # ---- 集計 --------------------------------------------------------------
    def test_sums_main_usage(self):
        self.write_session("s1", [
            self.usage_row("2026-08-17T10:00:00Z", out=10, cw=100, cr=1000, inp=5),
            self.usage_row("2026-08-17T10:01:00Z", out=20, cw=200, cr=2000, inp=6),
        ])
        got = self.as_json()
        # id を持たない旧形式の行は 1 行 1 メッセージ。stop_reason も無いので 2 件とも確定行なし
        self.assertEqual(got["main"], {"n": 2, "output": 30, "cache_write": 300,
                                       "cache_read": 3000, "input": 11,
                                       "usage_rows": 2, "usage_msgs_no_stop": 2})
        self.assertEqual(got["sub"]["n"], 0)
        self.assertEqual(got["first_ts"], "2026-08-17T10:00:00Z")
        self.assertEqual(got["last_ts"], "2026-08-17T10:01:00Z")

    def test_rows_without_usage_are_ignored(self):
        self.write_session("s1", [
            json.dumps({"type": "user", "timestamp": "2026-08-17T10:00:00Z",
                        "message": {"content": "hi"}}),
            self.usage_row("2026-08-17T10:01:00Z", out=7),
        ])
        self.assertEqual(self.as_json()["main"]["n"], 1)

    def test_a_broken_line_does_not_abort_the_scan(self):
        self.write_session("s1", ["{not json", self.usage_row("2026-08-17T10:00:00Z", out=7)])
        self.assertEqual(self.as_json()["main"]["output"], 7)

    def test_subagent_transcripts_are_summed_separately(self):
        """`isSidechain` では分離できない（top-level は全行 false）ので所在で分ける."""
        self.write_session("s1", [self.usage_row("2026-08-17T10:00:00Z", out=10)])
        self.write_subagent("s1", "agent-1", [self.usage_row("2026-08-17T10:00:30Z", out=100)])
        self.write_subagent("s1", "agent-2", [self.usage_row("2026-08-17T10:00:40Z", out=200)])
        got = self.as_json()
        self.assertEqual(got["main"]["output"], 10)
        self.assertEqual(got["sub"]["output"], 300)
        self.assertEqual(got["sub_agents"], 2)
        self.assertEqual(got["sub_files"], 2)

    def test_since_filters_rows(self):
        self.write_session("s1", [
            self.usage_row("2026-08-17T09:00:00Z", out=10),
            self.usage_row("2026-08-17T11:00:00Z", out=20),
        ])
        got = self.as_json("--since", "2026-08-17T10:00:00Z")
        self.assertEqual(got["main"]["output"], 20)
        self.assertEqual(got["main"]["n"], 1)

    def test_sub_agents_counts_only_bodies_inside_the_window(self):
        """**窓と体数の意味を揃える**（`sub.n=0` なのに `sub_agents=8` を出さない）.

        `sub_files` は窓非適用の glob 総数なので、両者の差が「引き当て失敗」の検出になる。
        """
        self.write_session("s1", [self.usage_row("2026-08-17T11:00:00Z", out=1)])
        self.write_subagent("s1", "agent-old", [self.usage_row("2026-08-17T09:00:00Z", out=50)])
        self.write_subagent("s1", "agent-new", [self.usage_row("2026-08-17T11:00:30Z", out=60)])
        got = self.as_json("--since", "2026-08-17T10:00:00Z")
        self.assertEqual(got["sub"]["output"], 60)
        self.assertEqual(got["sub_agents"], 1, "窓内に usage を持つのは 1 体")
        self.assertEqual(got["sub_files"], 2, "glob した本数は窓非適用")

    def test_explicit_session_is_honored(self):
        """**明示指定を最新ファイルで上書きしない**こと.

        指定するのは**古い方**（新しい方を指定すると「上書きされても同じ結果」になり、
        上書きバグを検出できない）。
        """
        older = self.write_session("s1", [self.usage_row("2026-08-17T10:00:00Z", out=1)])
        newer = self.write_session("s2", [self.usage_row("2026-08-17T10:00:00Z", out=99)])
        os.utime(newer, (time.time() + 5, time.time() + 5))
        got = self.as_json("--session", str(older))
        self.assertEqual(got["session"], "s1.jsonl")
        self.assertEqual(got["main"]["output"], 1)

    def test_latest_session_is_picked_when_none_is_given(self):
        self.write_session("s1", [self.usage_row("2026-08-17T10:00:00Z", out=1)])
        newer = self.write_session("s2", [self.usage_row("2026-08-17T10:00:00Z", out=99)])
        os.utime(newer, (time.time() + 5, time.time() + 5))
        self.assertEqual(self.as_json()["session"], "s2.jsonl")

    def test_finds_the_transcript_of_the_main_repository_from_a_worktree(self):
        """review は Step 0 で EnterWorktree するので cwd 側の slug には無い（issue #112）."""
        wt = self.root / "wt"
        subprocess.run(["git", "worktree", "add", "-q", "--detach", str(wt)],
                       cwd=self.root, capture_output=True, env=self.env(), check=True)
        self.write_session("s1", [self.usage_row("2026-08-17T10:00:00Z", out=42)])
        got = self.as_json(cwd=wt)
        self.assertEqual(got["main"]["output"], 42)

    # ---- 表示モード --------------------------------------------------------
    def test_text_mode_warns_when_no_subagent_transcript_exists(self):
        """sub が常に 0 だと削減幅を過大評価する（黙って 0 を返さない）."""
        self.write_session("s1", [self.usage_row("2026-08-17T10:00:00Z", out=10)])
        res = self.measure()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("サブエージェントの transcript が見つからない", res.stdout)

    def test_text_mode_reports_the_subagent_count(self):
        self.write_session("s1", [self.usage_row("2026-08-17T10:00:00Z", out=10)])
        self.write_subagent("s1", "agent-1", [self.usage_row("2026-08-17T10:00:30Z", out=100)])
        res = self.measure()
        self.assertIn("サブエージェント: 1 体", res.stdout)
        self.assertNotIn("見つからない", res.stdout)

    def test_intake_breakdown_splits_tool_results_and_attachments(self):
        """cache_write 単独では分冊の効果を判定できない（GitHub issue #118）."""
        self.write_session("s1", [
            json.dumps({"type": "assistant", "timestamp": "2026-08-17T10:00:00Z",
                        "message": {"content": [{"type": "tool_use", "id": "tu1",
                                                 "name": "Agent"}]}}),
            json.dumps({"type": "user", "timestamp": "2026-08-17T10:00:10Z",
                        "message": {"content": [{"type": "tool_result", "tool_use_id": "tu1",
                                                 "content": "x" * 500}]}}),
            json.dumps({"type": "attachment", "timestamp": "2026-08-17T10:00:20Z",
                        "attachment": {"type": "hook", "stdout": "y" * 100}}),
            self.usage_row("2026-08-17T10:00:30Z", out=10),
        ])
        res = self.measure()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("main への取り込み内訳", res.stdout)
        # **表の行そのものを見る**。`assertIn("Agent", stdout)` は末尾の解説文
        # （「→ Agent 経由は…」）にも当たるので、ツール名が `?` に化けても通ってしまう
        self.assertEqual(self.intake_row(res.stdout, "Agent"), 500)
        self.assertEqual(self.intake_row(res.stdout, "attachment:hook"), 100)

    def test_attachment_without_a_known_body_field_is_not_counted_as_zero(self):
        # 非 ASCII を混ぜる（フォールバック側も `ensure_ascii=False` で数えないと
        # 日本語 1 文字が `\uXXXX` の 6 文字に膨らみ、比率が系統的に狂う）
        att = {"type": "mystery", "unexpected": "未知フィールド" * 4}
        self.write_session("s1", [
            json.dumps({"type": "attachment", "timestamp": "2026-08-17T10:00:00Z",
                        "attachment": att}),
            self.usage_row("2026-08-17T10:00:30Z", out=10),
        ])
        res = self.measure()
        # フォールバックは attachment 全体の JSON 長（**0 に潰さない**）。期待値はテスト側で
        # 独立に組む（スクリプトと同じ式を書き写すと、式ごと壊れても一致してしまう）
        expected = len(json.dumps(att, ensure_ascii=False, separators=(", ", ": ")))
        self.assertEqual(self.intake_row(res.stdout, "attachment:mystery"), expected)

    def test_known_field_attachments_do_not_fall_back_to_the_whole_json(self):
        """既知フィールドがあるときは**その長さ**（全体 JSON 長に化けない）."""
        self.write_session("s1", [
            json.dumps({"type": "attachment", "timestamp": "2026-08-17T10:00:00Z",
                        "attachment": {"type": "hook", "stdout": "y" * 40, "noise": "n" * 500}}),
            self.usage_row("2026-08-17T10:00:30Z", out=10),
        ])
        self.assertEqual(self.intake_row(self.measure().stdout, "attachment:hook"), 40)

    def test_non_ascii_bodies_are_counted_as_characters_not_escapes(self):
        """`ensure_ascii=True` だと日本語 1 文字が `\\uXXXX` の 6 文字に膨らむ.

        取り込み内訳は**経由別の比率**として読む指標なので、日本語の doc / agent 出力が
        系統的に過大計上されると比率そのものが壊れる。
        """
        body = ["日本語のテキスト"]          # 8 文字 → JSON 表現は `["日本語のテキスト"]` = 11 文字
        self.write_session("s1", [
            json.dumps({"type": "attachment", "timestamp": "2026-08-17T10:00:00Z",
                        "attachment": {"type": "ja", "addedLines": body}}),
            self.usage_row("2026-08-17T10:00:30Z", out=10),
        ])
        expected = len(json.dumps(body, ensure_ascii=False))
        self.assertEqual(self.intake_row(self.measure().stdout, "attachment:ja"), expected)

    def test_non_ascii_tool_results_are_counted_as_characters(self):
        text = "指摘は 3 件です" * 5
        self.write_session("s1", [
            json.dumps({"type": "assistant", "timestamp": "2026-08-17T10:00:00Z",
                        "message": {"content": [{"type": "tool_use", "id": "tu1",
                                                 "name": "Agent"}]}}),
            json.dumps({"type": "user", "timestamp": "2026-08-17T10:00:10Z",
                        "message": {"content": [{"type": "tool_result", "tool_use_id": "tu1",
                                                 "content": [{"type": "text", "text": text}]}]}}),
            self.usage_row("2026-08-17T10:00:30Z", out=10),
        ])
        expected = len(json.dumps([{"type": "text", "text": text}], ensure_ascii=False))
        self.assertEqual(self.intake_row(self.measure().stdout, "Agent"), expected)

    def test_tool_results_of_unknown_tool_use_are_labelled_unknown(self):
        """`--since` の境界で tool_use が窓外・tool_result が窓内になる回（欠測として出す）."""
        self.write_session("s1", [
            json.dumps({"type": "user", "timestamp": "2026-08-17T10:00:10Z",
                        "message": {"content": [{"type": "tool_result", "tool_use_id": "gone",
                                                 "content": "x" * 20}]}}),
            self.usage_row("2026-08-17T10:00:30Z", out=10),
        ])
        self.assertEqual(self.intake_row(self.measure().stdout, "?"), 20)


class PerAgentTest(MeasureTokensTest):
    """`--per-agent`: 体ごとの cache_read と往復数（GitHub issue #156）.

    **回内分散を取るための粒度**。層別（tier x effort x 世代）でサンプル 5 件を待つと
    世代キーが入った時点で下限に届かなくなったため、1 run 内で対照を取る方式に切り替えた。
    同一 run なら tier / effort / 世代が定義上そろうので交絡しない。
    """

    def write_meta(self, session_id: str, name: str, description: str,
                   depth: int = 1) -> None:
        d = self.project_dir() / session_id / "subagents"
        d.mkdir(parents=True, exist_ok=True)
        (d / ("%s.meta.json" % name)).write_text(
            json.dumps({"description": description, "spawnDepth": depth,
                        "agentType": "general-purpose"}), encoding="utf-8")

    def setup_run(self, session_id: str = "s1") -> None:
        self.write_session(session_id, [self.usage_row("2026-08-28T00:00:00Z", out=10)])
        # 往復数の違う 2 体（cache_read は往復数に比例する想定）
        self.write_subagent(session_id, "agent-aaa",
                            [self.usage_row("2026-08-28T00:01:00Z", cr=1000),
                             self.usage_row("2026-08-28T00:02:00Z", cr=1000),
                             self.usage_row("2026-08-28T00:03:00Z", cr=1000),
                             self.usage_row("2026-08-28T00:04:00Z", cr=1000)])
        self.write_meta(session_id, "agent-aaa", "reviewer bug-detection")
        self.write_subagent(session_id, "agent-bbb",
                            [self.usage_row("2026-08-28T00:01:00Z", cr=1000,
                                            cw=2000, out=3000)])
        self.write_meta(session_id, "agent-bbb", "reviewer security")

    def per_agent(self, *args: str) -> str:
        res = self.measure("--per-agent", *args)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def test_reports_each_agent_with_its_focus(self):
        self.setup_run()
        out = self.per_agent()
        self.assertIn("reviewer bug-detection", out)
        self.assertIn("reviewer security", out)

    def test_round_trips_are_counted_per_agent(self):
        """往復数を体ごとに数える（1 体あたりの cache_read を決めているのはこれ）."""
        self.setup_run()
        out = self.per_agent()
        rows = {l.split()[0] + " " + l.split()[1]: l for l in out.splitlines()
                if l.startswith("reviewer ")}
        # 4 往復 x 1000 = 4,000（往復数と cache_read の両方が体ごとに分かれていること）
        self.assertRegex(rows["reviewer bug-detection"], r"\b4\b.*4\.0k")
        self.assertRegex(rows["reviewer security"], r"\b1\b.*1\.0k")

    def test_cache_write_and_output_are_reported_per_agent(self):
        """`cache_read` だけでなく `cache_write` / `output` も体ごとに出す.

        重み付けは output x5 / cache_write x1.25 / cache_read x0.1 なので、
        read だけ見ると**単価の高い項を取りこぼす**。集計して表示しないなら
        その加算は死んだコードで、変異テストが生存として拾う。
        """
        self.setup_run()
        line = [l for l in self.per_agent().splitlines()
                if l.startswith("reviewer security")][0]
        self.assertIn("2.0k", line, "cache_write が出ていない")
        self.assertIn("3.0k", line, "output が出ていない")

    def test_within_run_spread_is_reported(self):
        """回内分散（最大最小・変動係数）を出す — これが判断材料そのもの."""
        self.setup_run()
        out = self.per_agent()
        self.assertIn("回内分散", out)
        self.assertIn("倍", out)

    def test_duplicate_focus_is_flagged(self):
        """同一 focus の重複起動を警告する.

        再試行で捨てられた試行も glob に載るため、`sub_agents` と総量が膨らむ
        （実測: 6 focus が 3 回ずつ起動し、総 cache_read の 48% が破棄ぶんだった）。
        黙って平均すると「1 体あたり」が実態より小さく出る。
        """
        self.setup_run()
        self.write_subagent("s1", "agent-ccc",
                            [self.usage_row("2026-08-28T00:01:00Z", cr=1000)])
        self.write_meta("s1", "agent-ccc", "reviewer security")     # bbb と同じ focus
        out = self.per_agent()
        self.assertIn("重複起動", out)

    def test_no_subagents_is_explicit(self):
        """体が無い回は無言で空表を出さない（欠測と 0 を潰さない）."""
        self.write_session("s2", [self.usage_row("2026-08-28T00:00:00Z", out=10)])
        self.assertIn("subagent が無い", self.per_agent())

    def test_the_window_applies(self):
        """`--since` は体ごとの内訳にも効く（窓外の agent を数えない）."""
        self.setup_run()
        out = self.per_agent("--since", "2099-01-01T00:00:00Z")
        self.assertIn("subagent が無い", out)

    def test_nested_agents_are_labelled_by_depth(self):
        """孫 agent（`spawnDepth: 2`）を体数に混ぜず、depth で見分けられるようにする."""
        self.setup_run()
        self.write_subagent("s1", "agent-ddd",
                            [self.usage_row("2026-08-28T00:05:00Z", cr=500)])
        self.write_meta("s1", "agent-ddd", "nested helper", depth=2)
        out = self.per_agent()
        line = [l for l in out.splitlines() if l.startswith("nested helper")][0]
        self.assertIn("2", line, "spawnDepth が出ていない")



class DispatchPatternTest(MeasureTokensTest):
    """agent を**どのメッセージから発行したか**で一括発行が守られたかを判定する.

    GitHub issue #142（計測の導入）/ #149（判定単位の是正）。`duration_fleet_min` は
    「9 体を逐次で回した 89 分」と「1 体が 89 分かかった」を区別できない。

    **単位は wave（同一メッセージから出た agent の束）**であってレビュー全体ではない。
    explorer → reviewer → 反証 は設計上逐次なので、層をまたぐ間隔を違反に数えると
    2 層以上のレビューは規約を守っていても `batched` に到達できない（#149）。
    """

    def with_waves(self, waves: list[list[int]], session: str = "s1",
                   meta: bool = True) -> dict:
        """wave ごとに `message.id` を分けた transcript を作る.

        `waves[i]` は同一メッセージから発行した agent の起動オフセット（秒）。
        """
        base = datetime(2026, 8, 18, 1, 0, 0)
        rows = [self.usage_row(base.isoformat() + "Z", out=10)]
        idx = 0
        for wave_no, offsets in enumerate(waves):
            for off in offsets:
                ts = (base + timedelta(seconds=off)).isoformat() + "Z"
                rows.append(self.agent_call_row(ts, "msg-%d" % wave_no, "tu-%d" % idx))
                self.write_agent(session, idx, ts, meta=meta)
                idx += 1
        self.write_session(session, rows)
        return self.as_json()["dispatch"]

    @staticmethod
    def agent_call_row(ts: str, msg_id: str, tool_use_id: str, uuid: str = "") -> str:
        """Agent の tool_use 1 ブロックぶんの行.

        **transcript は 1 メッセージを tool_use ブロックごとに別行へ分解して書く**
        （行の `uuid` は別・`message.id` は共通）。fixture もその形に揃える。
        """
        return json.dumps({
            "type": "assistant", "timestamp": ts, "uuid": uuid or ("u-" + tool_use_id),
            "message": {"id": msg_id,
                        "content": [{"type": "tool_use", "id": tool_use_id, "name": "Agent"}]},
        })

    def write_agent(self, session: str, idx: int, ts: str, meta: bool = True) -> None:
        path = self.write_subagent(session, "agent-%d" % idx, [self.usage_row(ts, out=5)])
        if meta:
            path.with_suffix(".meta.json").write_text(
                json.dumps({"agentType": "general-purpose", "toolUseId": "tu-%d" % idx}),
                encoding="utf-8")

    def test_one_message_is_batched(self):
        d = self.with_waves([[1, 3, 8]])
        self.assertEqual(d["verdict"], "batched", d)
        self.assertEqual((d["agents"], d["waves"], d["wave_sizes"]), (3, 1, [3]))

    def test_waves_are_grouped_by_message_id_not_by_row_uuid(self):
        """**同一メッセージの行は `uuid` が別**（実測）。`uuid` で束ねると一括発行の回まで
        「1 体ずつの wave」に見え、全件が `serial` に落ちる（#149 の実装で踏んだ）."""
        d = self.with_waves([[0, 10, 20, 30, 40]])
        self.assertEqual(d["waves"], 1, d)
        self.assertEqual(d["verdict"], "batched", d)

    def test_one_by_one_dispatch_is_serial(self):
        """1 体ずつ別メッセージで発行した回（実測の a272adb8 が 9 wave × 1 体）."""
        d = self.with_waves([[0], [400], [900]])
        self.assertEqual(d["verdict"], "serial", d)
        self.assertEqual((d["waves"], d["max_solo_run"]), (3, 3))
        self.assertEqual(d["max_inter_wave_sec"], 500)
        self.assertEqual(d["span_sec"], 900)

    def test_layered_waves_are_not_a_violation(self):
        """explorer → reviewer のような層ごとの wave は設計上正当（**`batched` に到達
        できないのが正常**）。ここを違反に数えたのが #149 の欠陥."""
        d = self.with_waves([[0, 5], [600, 605, 610, 620, 630, 640]])
        self.assertEqual(d["verdict"], "layered", d)
        self.assertEqual(d["wave_sizes"], [2, 6])

    def test_two_solo_waves_are_not_serial_but_three_are(self):
        """**閾値の境界**。単独 wave 2 連続は別ゲートの並び（skeptic → meta）で説明が
        つくが、3 連続はこのパイプラインの層構造では説明できない."""
        self.assertEqual(self.with_waves([[0], [300], [600, 605]])["verdict"], "layered")
        self.setUp()
        d = self.with_waves([[0], [300], [600], [900, 905]])
        self.assertEqual(d["verdict"], "serial", d)
        self.assertEqual(d["max_solo_run"], 3)

    def test_solo_run_counts_consecutive_waves_only(self):
        """連続でない単独 wave を積み上げない（[1,5,1] を violation にしない）."""
        d = self.with_waves([[0], [300, 305, 310, 315, 320], [900]])
        self.assertEqual(d["max_solo_run"], 1, d)
        self.assertEqual(d["verdict"], "layered", d)

    def test_a_single_agent_cannot_be_judged(self):
        """1 体では wave の概念が立たない。**batched に倒さない**."""
        self.assertEqual(self.with_waves([[0]])["verdict"], "single")

    def test_no_agent_is_unknown_not_batched(self):
        base = datetime(2026, 8, 18, 1, 0, 0).isoformat() + "Z"
        self.write_session("s1", [self.usage_row(base, out=10)])
        d = self.as_json()["dispatch"]
        self.assertEqual(d["verdict"], "unknown", d)
        self.assertEqual(d["agents"], 0)

    def test_unresolvable_agents_are_undecidable_not_serial(self):
        """meta.json を引けない回（旧 transcript）。**「逐次だった」にも倒さない**（#149）."""
        d = self.with_waves([[0], [400], [900]], meta=False)
        self.assertEqual(d["verdict"], "unknown", d)
        self.assertEqual(d["unresolved"], 3, d)
        self.assertIsNone(d["waves"])

    def test_partially_unresolvable_agents_do_not_shrink_the_wave_count(self):
        """一部だけで wave を組むと wave 数が実態より小さく出る＝`batched` 寄りの誤判定."""
        base = datetime(2026, 8, 18, 1, 0, 0)
        rows = [self.usage_row(base.isoformat() + "Z", out=10)]
        rows.append(self.agent_call_row(base.isoformat() + "Z", "msg-0", "tu-0"))
        self.write_agent("s1", 0, base.isoformat() + "Z")
        ts = (base + timedelta(seconds=600)).isoformat() + "Z"
        self.write_agent("s1", 1, ts, meta=False)      # 発行元を引けない 1 体
        self.write_session("s1", rows)
        d = self.as_json()["dispatch"]
        self.assertEqual(d["verdict"], "unknown", d)
        self.assertEqual(d["unresolved"], 1, d)

    def test_nested_dispatch_is_attributed_to_the_agent_that_issued_it(self):
        """入れ子起動（agent が agent を起動）を親メッセージに寄せない."""
        base = datetime(2026, 8, 18, 1, 0, 0)
        rows = [self.usage_row(base.isoformat() + "Z", out=10),
                self.agent_call_row(base.isoformat() + "Z", "msg-0", "tu-0")]
        self.write_agent("s1", 0, base.isoformat() + "Z")
        child_ts = (base + timedelta(seconds=300)).isoformat() + "Z"
        # 親 agent の transcript の中から発行された 1 体
        self.write_subagent("s1", "agent-0", [
            self.usage_row(base.isoformat() + "Z", out=5),
            self.agent_call_row(child_ts, "msg-child", "tu-1")])
        self.write_agent("s1", 1, child_ts)
        self.write_session("s1", rows)
        d = self.as_json()["dispatch"]
        self.assertEqual(d["waves"], 2, d)
        self.assertEqual(d["agents"], 2, d)

    def test_only_agent_tool_calls_define_a_wave(self):
        """sub 側で拾うのは **Agent の tool_use だけ**（他ツールの id を wave にしない）."""
        base = datetime(2026, 8, 18, 1, 0, 0)
        rows = [self.usage_row(base.isoformat() + "Z", out=10),
                self.agent_call_row(base.isoformat() + "Z", "msg-0", "tu-0")]
        self.write_agent("s1", 0, base.isoformat() + "Z")
        child_ts = (base + timedelta(seconds=300)).isoformat() + "Z"
        # 親 agent が **Read** を呼んだ行。id は agent-1 の toolUseId と同じにしてある
        self.write_subagent("s1", "agent-0", [
            self.usage_row(base.isoformat() + "Z", out=5),
            json.dumps({"type": "assistant", "timestamp": child_ts, "uuid": "u-read",
                        "message": {"id": "msg-read",
                                    "content": [{"type": "tool_use", "id": "tu-1",
                                                 "name": "Read"}]}})])
        self.write_agent("s1", 1, child_ts)
        self.write_session("s1", rows)
        d = self.as_json()["dispatch"]
        self.assertEqual(d["verdict"], "unknown", d)
        self.assertEqual(d["unresolved"], 1, "Agent 以外の tool_use を発行元に採っている")

    def test_text_mode_prints_the_pattern_and_hints_only_when_broken(self):
        """人間向け出力: 破られた回だけ是正先を出す（層ごとの wave では黙る）."""
        self.with_waves([[0], [400], [900]])
        broken = self.measure().stdout
        self.assertIn("逐次発行", broken)
        self.assertIn("1 メッセージで一括発行する", broken, "是正先を出していない")
        self.setUp()
        self.with_waves([[0, 5], [600, 605]])
        ok = self.measure().stdout
        self.assertIn("層ごとの発行", ok)
        self.assertNotIn("1 メッセージで一括発行する", ok, "正当な形にまで是正を出している")

    def test_text_mode_says_it_could_not_judge(self):
        """判定を諦めた回を黙って落とさない（守れた回と区別がつかなくなる）."""
        self.with_waves([[0], [400]], meta=False)
        self.assertIn("判定不能", self.measure().stdout)

    def test_agents_outside_the_window_are_not_counted(self):
        """窓（`--since`）と体数の意味を揃える（既存の `sub_agents` と同じ契約）."""
        base = datetime(2026, 8, 18, 1, 0, 0)
        old = (base - timedelta(hours=2)).isoformat() + "Z"
        rows = [self.usage_row(base.isoformat() + "Z", out=10),
                self.agent_call_row(old, "msg-old", "tu-0"),
                self.agent_call_row(base.isoformat() + "Z", "msg-new", "tu-1")]
        self.write_agent("s1", 0, old)
        self.write_agent("s1", 1, base.isoformat() + "Z")
        self.write_session("s1", rows)
        d = json.loads(self.measure("--json", "--since",
                                    base.isoformat()).stdout)["dispatch"]
        self.assertEqual(d["agents"], 1, "窓の外で起動した agent を数えている")
        self.assertEqual(d["verdict"], "single", d)


class AgentsDecompositionTest(DispatchPatternTest):
    """agents を「完了 / 捨てられた試行 / 入れ子起動」に分解する（GitHub issue #154）.

    `dispatch.agents` は窓内 transcript の総数で、**捨てられた試行と孫 agent を含む**。
    自己申告は「オーケストレーターが起動を決めた層」なので、決定でない再試行と、
    sub が自分で決めた孫を混ぜると恒常的にずれる。

    **`description` は判定に使わない** — 自由文で書式が安定しないうえ、Round 2 は仕様上
    同じ reviewer を再起動して出力を置換するので、字面では正当な再起動と区別できない
    （実測: 重複 38 件中 26 件が正当な別起動）。代わりに **結果が返ったか**
    （`tool_result` の到達）と `spawnDepth` で切る。
    """

    def build(self, waves: list[list[int]], results: dict[int, bool] | None = None,
              depths: dict[int, int] | None = None, session: str = "d1") -> dict:
        """wave 構成 + 体ごとの「結果が返ったか」「入れ子か」を指定して dispatch を返す.

        `results[i]` を省略した体は**結果が返っていない**（捨てられた試行）扱い。
        """
        results = results or {}
        depths = depths or {}
        base = datetime(2026, 8, 18, 1, 0, 0)
        rows = [self.usage_row(base.isoformat() + "Z", out=10)]
        idx = 0
        for wave_no, offsets in enumerate(waves):
            for off in offsets:
                ts = (base + timedelta(seconds=off)).isoformat() + "Z"
                rows.append(self.agent_call_row(ts, "msg-%d" % wave_no, "tu-%d" % idx))
                path = self.write_subagent(session, "agent-%d" % idx,
                                           [self.usage_row(ts, out=5)])
                path.with_suffix(".meta.json").write_text(
                    json.dumps({"agentType": "general-purpose",
                                "toolUseId": "tu-%d" % idx,
                                "spawnDepth": depths.get(idx, 1)}), encoding="utf-8")
                idx += 1
        # `tool_result` は **`user` メッセージ**に載る（`assistant` ではない）
        blocks = [{"type": "tool_result", "tool_use_id": "tu-%d" % i,
                   "content": "ok", "is_error": (not ok)}
                  for i, ok in sorted(results.items())]
        if blocks:
            rows.append(json.dumps({
                "type": "user",
                "timestamp": (base + timedelta(seconds=900)).isoformat() + "Z",
                "message": {"content": blocks}}))
        self.write_session(session, rows)
        return self.as_json()["dispatch"]

    def test_the_three_buckets_sum_to_the_total(self):
        """不変条件: completed + abandoned + nested == agents."""
        d = self.build([[1, 2, 3]], results={0: True, 2: True}, depths={2: 2})
        self.assertEqual(d["agents"], 3)
        self.assertEqual(
            d["agents_completed"] + d["agents_abandoned"] + d["agents_nested"],
            d["agents"], "分解の合計が総数と合わない: %s" % d)

    def test_an_agent_without_a_result_is_abandoned(self):
        """結果が返っていない体を「完了」に数えない（割り込みで捨てられた試行）."""
        d = self.build([[1, 2]], results={0: True})
        self.assertEqual((d["agents_completed"], d["agents_abandoned"]), (1, 1))

    def test_an_errored_result_is_abandoned(self):
        """`is_error` の体を完了に数えない（API エラーで落ちた回）."""
        d = self.build([[1, 2]], results={0: True, 1: False})
        self.assertEqual((d["agents_completed"], d["agents_abandoned"]), (1, 1),
                         "is_error を完了に数えている")

    def test_a_nested_agent_is_counted_separately(self):
        """孫 agent（`spawnDepth >= 2`）を完了から外す（申告しようがない）."""
        d = self.build([[1, 2]], results={0: True, 1: True}, depths={1: 2})
        self.assertEqual((d["agents_completed"], d["agents_nested"]), (1, 1))

    def test_abandoned_takes_precedence_over_nested(self):
        """結果が返っていない孫は `abandoned` 側に倒す（突合が通らない安全側）."""
        d = self.build([[1, 2]], results={0: True}, depths={1: 2})
        self.assertEqual((d["agents_abandoned"], d["agents_nested"]), (1, 0))

    def test_the_total_is_not_reduced(self):
        """**`agents` は減らさない** — sub トークンと同じファイル集合（コスト分母）.

        ユニーク数を 1 体あたり cache_read の分母にすると、実測で 4,941k が 11,364k ＝
        2.30 倍に化け、起きていない退行として読める。
        """
        d = self.build([[1, 2]], results={0: True})
        self.assertEqual(d["agents"], 2, "総数を減らしている")

    def test_a_nested_result_recorded_in_the_parent_transcript_is_found(self):
        """孫 agent の `tool_result` は**親の sub transcript** にある（実データの形）.

        main 側だけを見ると孫が全部「捨てられた」に落ちる。`tool_result` は
        `user` メッセージに載るので、sub 側でもそこを読む必要がある。
        """
        session = "nested1"
        base = datetime(2026, 8, 18, 1, 0, 0)
        rows = [self.usage_row(base.isoformat() + "Z", out=10),
                self.agent_call_row((base + timedelta(seconds=1)).isoformat() + "Z",
                                    "msg-0", "tu-0"),
                json.dumps({"type": "user",
                            "timestamp": (base + timedelta(seconds=600)).isoformat() + "Z",
                            "message": {"content": [
                                {"type": "tool_result", "tool_use_id": "tu-0",
                                 "content": "ok"}]}})]
        self.write_session(session, rows)
        d = self.project_dir() / session / "subagents"
        d.mkdir(parents=True, exist_ok=True)
        # 親 subagent: 自分の transcript に孫の tool_use と **tool_result** を書く
        (d / "agent-0.jsonl").write_text("\n".join([
            self.usage_row((base + timedelta(seconds=2)).isoformat() + "Z", out=5),
            json.dumps({"type": "assistant",
                        "timestamp": (base + timedelta(seconds=3)).isoformat() + "Z",
                        "message": {"id": "m-sub", "content": [
                            {"type": "tool_use", "id": "tu-1", "name": "Agent"}]}}),
            json.dumps({"type": "user",
                        "timestamp": (base + timedelta(seconds=300)).isoformat() + "Z",
                        "message": {"content": [
                            {"type": "tool_result", "tool_use_id": "tu-1",
                             "content": "ok"}]}}),
        ]) + "\n", encoding="utf-8")
        (d / "agent-0.meta.json").write_text(
            json.dumps({"toolUseId": "tu-0", "spawnDepth": 1}), encoding="utf-8")
        # 孫
        (d / "agent-1.jsonl").write_text(
            self.usage_row((base + timedelta(seconds=4)).isoformat() + "Z", out=5) + "\n",
            encoding="utf-8")
        (d / "agent-1.meta.json").write_text(
            json.dumps({"toolUseId": "tu-1", "spawnDepth": 2}), encoding="utf-8")

        dd = self.as_json()["dispatch"]
        self.assertEqual(dd["agents"], 2)
        self.assertEqual(dd["agents_nested"], 1,
                         "親の transcript にある孫の tool_result を拾えていない")
        self.assertEqual(dd["agents_abandoned"], 0)

    def test_a_non_tool_result_block_in_a_sub_user_message_is_ignored(self):
        """sub 側の `user` メッセージにある `tool_result` 以外のブロックを拾わない."""
        session = "nested2"
        base = datetime(2026, 8, 18, 1, 0, 0)
        rows = [self.usage_row(base.isoformat() + "Z", out=10),
                self.agent_call_row((base + timedelta(seconds=1)).isoformat() + "Z",
                                    "msg-0", "tu-0")]
        self.write_session(session, rows)
        d = self.project_dir() / session / "subagents"
        d.mkdir(parents=True, exist_ok=True)
        (d / "agent-0.jsonl").write_text("\n".join([
            self.usage_row((base + timedelta(seconds=2)).isoformat() + "Z", out=5),
            # `text` ブロックしか無い user メッセージ。ここから結果を捏造しない
            # **非 dict のブロックを混ぜる**（実 transcript は文字列要素を持つことがある）。
            # `isinstance` ガードを緩めると `.get` で AttributeError になり計測が消える
            json.dumps({"type": "user",
                        "timestamp": (base + timedelta(seconds=5)).isoformat() + "Z",
                        "message": {"content": ["plain string",
                                                {"type": "text", "text": "tu-0"}]}}),
        ]) + "\n", encoding="utf-8")
        (d / "agent-0.meta.json").write_text(
            json.dumps({"toolUseId": "tu-0", "spawnDepth": 1}), encoding="utf-8")
        dd = self.as_json()["dispatch"]
        self.assertIsNone(dd["agents_completed"],
                          "tool_result が無いのに分解を出している")

    def test_a_non_integer_spawn_depth_does_not_crash(self):
        """`spawnDepth` が非 int の meta でも落ちない（型ガードが要る）.

        ガードを外すと `str` と `int` の比較で TypeError になり、**dispatch ごと
        計測が消える**（変異テストが検出）。meta は外部が書く JSON なので型は保証されない。
        """
        d = self.build([[1, 2]], results={0: True, 1: True}, depths={1: "2"})
        self.assertEqual(d["agents"], 2)
        # 非 int は深さ不明として depth 1 扱い（＝完了側）に倒す
        self.assertEqual(d["agents_completed"], 2)
        self.assertEqual(d["agents_nested"], 0)

    def test_the_decomposition_is_absent_when_no_result_was_resolved(self):
        """`tool_result` を 1 件も引けない回は分解を出さない（判定不能）.

        「全部捨てられた」と読むと `agents_completed` が毎回 0 になり、
        **突合が常時ずれて信号として死ぬ**。0 と欠測を潰さない。
        """
        d = self.build([[1, 2]], results={})
        self.assertIsNone(d["agents_completed"], "判定不能なのに 0 を載せている")
        self.assertIsNone(d["agents_abandoned"])
        self.assertIsNone(d["agents_nested"])
        self.assertIsNone(d["waves_effective"])
        self.assertEqual(d["agents"], 2, "総数は載せ続ける（コストの分母）")

    def test_effective_waves_exclude_abandoned_launches(self):
        """捨てられた試行だけの wave を本数から除く（一括発行の判定に使う）.

        再試行は wave 本数・span も膨らませるので、`agents` だけ直すと判定が汚れた
        本数のまま走る。逆に「再試行があったから」で抑止すると本物の違反を隠す
        （実測: 唯一の発火例では清掃後も 5 本 > 期待 2 本で違反が残っていた）。
        """
        d = self.build([[1], [60]], results={0: True})
        self.assertEqual(d["waves"], 2, "実際に走った本数は据え置く")
        self.assertEqual(d["waves_effective"], 1, "捨てられた wave を除いていない")

    def test_effective_waves_equal_waves_when_nothing_was_abandoned(self):
        """捨てられた試行が無ければ両者は一致する（黙って減らさない）."""
        d = self.build([[1, 2], [60]], results={0: True, 1: True, 2: True})
        self.assertEqual(d["waves"], d["waves_effective"])


class AsyncAgentsDecompositionTest(DispatchPatternTest):
    """CC 2.1.302 以降の非同期起動の完了を、完了通知から判定する（GitHub issue #348）.

    tool_result は起動の受付しか返さないので、それで判定すると捨てられた試行まで
    完了に数え、`agents_abandoned` が常に 0 になる。fixture の通知の形は実 transcript
    のダンプに合わせてある（`user` 行の文字列 / `queued_command` の `prompt` /
    `queue-operation` の `content`）。
    """

    RECEIPT = ("Async agent launched successfully. (This tool result is internal metadata.)\n"
               "agentId: a0 (internal ID)")

    @staticmethod
    def note(tid: str, status: str | None) -> str:
        """`status` が None なら `<status>` の行を書かない."""
        line = "" if status is None else "<status>%s</status>\n" % status
        return ("<task-notification>\n<task-id>a-%s</task-id>\n<tool-use-id>%s</tool-use-id>\n"
                "%s<summary>Agent \"x\" finished</summary>\n"
                "</task-notification>" % (tid, tid, line))

    def build_async(self, notes: dict[int, list[str | None]], n: int = 2, form: str = "user",
                    session: str = "as1") -> dict:
        """1 wave で `n` 体を非同期起動し、`notes[i]` の status を完了通知として置く."""
        base = datetime(2026, 11, 1, 1, 0, 0)
        rows = [self.usage_row(base.isoformat() + "Z", out=10)]
        for i in range(n):
            ts = (base + timedelta(seconds=i + 1)).isoformat() + "Z"
            rows.append(self.agent_call_row(ts, "msg-0", "tu-%d" % i))
            path = self.write_subagent(session, "agent-%d" % i, [self.usage_row(ts, out=5)])
            path.with_suffix(".meta.json").write_text(
                json.dumps({"toolUseId": "tu-%d" % i, "spawnDepth": 1}), encoding="utf-8")
        rows.append(json.dumps({
            "type": "user", "timestamp": (base + timedelta(seconds=30)).isoformat() + "Z",
            "message": {"content": [{"type": "tool_result", "tool_use_id": "tu-%d" % i,
                                     "content": [{"type": "text", "text": self.RECEIPT}]}
                                    for i in range(n)]}}))
        at = base + timedelta(seconds=600)
        for i, statuses in sorted(notes.items()):
            for status in statuses:
                at += timedelta(seconds=1)
                text = self.note("tu-%d" % i, status)
                ts = at.isoformat() + "Z"
                if form == "user":
                    row = {"type": "user", "timestamp": ts, "message": {"content": text},
                           "origin": {"kind": "task-notification"}}
                elif form == "user-blocks":
                    # 最後の体の完了通知を text 以外のブロックにも置く（読むのは type が text のブロックだけ）
                    row = {"type": "user", "timestamp": ts, "message": {"content": [
                        {"type": "text", "text": text},
                        {"type": "image", "text": self.note("tu-%d" % (n - 1), "completed")}]}}
                elif form == "attachment":
                    row = {"type": "attachment", "timestamp": ts,
                           "attachment": {"type": "queued_command", "prompt": text,
                                          "commandMode": "task-notification"}}
                else:
                    row = {"type": "queue-operation", "operation": "enqueue",
                           "timestamp": ts, "content": text}
                rows.append(json.dumps(row))
        self.write_session(session, rows)
        return self.as_json()["dispatch"]

    def test_a_completed_notification_counts_as_completed(self):
        d = self.build_async({0: ["completed"], 1: ["completed"]})
        self.assertEqual((d["agents_completed"], d["agents_abandoned"]), (2, 0), d)
        self.assertEqual(d["schema"], 5)

    def test_an_agent_without_a_notification_is_abandoned(self):
        """受付が返っただけの体を完了に数えない（旧判定では 2 体とも completed になった）."""
        d = self.build_async({0: ["completed"]})
        self.assertEqual((d["agents_completed"], d["agents_abandoned"]), (1, 1),
                         "受付の tool_result を完了として数えている")

    def test_failed_and_killed_notifications_are_abandoned(self):
        d = self.build_async({0: ["completed"], 1: ["killed"], 2: ["failed"]}, n=3)
        self.assertEqual((d["agents_completed"], d["agents_abandoned"]), (1, 2), d)

    def test_a_resumed_agent_that_completed_once_stays_completed(self):
        """resume で同じ体が再通知する。`completed` の後の `killed` で結果は消えない."""
        d = self.build_async({0: ["completed", "killed"], 1: ["completed"]})
        self.assertEqual(d["agents_completed"], 2, d)

    def test_no_notification_at_all_is_undecidable(self):
        """通知を 1 件も引けない回は分解を出さない（受付の tool_result は材料にしない）."""
        d = self.build_async({})
        self.assertIsNone(d["agents_completed"], "判定不能なのに分解を出している")
        self.assertIsNone(d["agents_abandoned"])
        self.assertIsNone(d["waves_effective"])
        self.assertEqual(d["agents"], 2)

    def test_notifications_in_attachment_and_queue_rows_are_read(self):
        """通知は `user` 行以外にも載る。孫 agent の通知は `queue-operation` にしか無い."""
        for form in ("attachment", "queue"):
            with self.subTest(form=form):
                self.setUp()
                d = self.build_async({0: ["completed"]}, form=form)
                self.assertEqual((d["agents_completed"], d["agents_abandoned"]), (1, 1), d)

    def test_user_rows_with_blocks_read_only_text_blocks(self):
        """tu-2 の通知は image ブロックにしか無いので完了に数えない（text を読まなければ 1 体、type で絞らなければ 3 体になる）."""
        d = self.build_async({0: ["completed"], 1: ["completed"]}, n=3, form="user-blocks")
        self.assertEqual((d["agents_completed"], d["agents_abandoned"]), (2, 1), d)

    def test_a_notification_without_status_is_not_a_completion(self):
        """`<status>` の無い通知は読み飛ばす（その体は完了通知が無いのと同じに扱う）."""
        d = self.build_async({0: ["completed"], 1: [None]})
        self.assertEqual((d["agents_completed"], d["agents_abandoned"]), (1, 1), d)

    def test_effective_waves_exclude_launches_without_a_completion(self):
        d = self.build_async({}, n=1)
        self.assertIsNone(d["waves_effective"])
        self.setUp()
        d = self.build_async({0: ["killed"], 1: ["completed"]})
        self.assertEqual(d["waves_effective"], 1)

    def test_synchronous_results_are_still_judged_by_the_tool_result(self):
        """2.1.302 より前の同期起動（受付の文言が無い）は従来どおり tool_result で判定する."""
        d = AgentsDecompositionTest.build(self, [[1, 2]], results={0: True, 1: False})
        self.assertEqual((d["agents_completed"], d["agents_abandoned"]), (1, 1), d)


if __name__ == "__main__":
    unittest.main()

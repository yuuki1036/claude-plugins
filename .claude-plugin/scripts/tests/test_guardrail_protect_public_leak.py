#!/usr/bin/env python3
"""guardrail-protect の public-leak-guard（公開先への業務情報送信ガード）の回帰テスト.

**語はすべてダミー**（AcmeCorp / ProjectFalcon / zork / falcon-devbox）。実際の辞書は
リポジトリに入れない。

構成:
- 突破パターン（反証レビューで見つかった穴）ごとに「止まること」を 1 本以上
- private 宛・読み取り専用・無関係なコマンドが**素通しになること**（暴発の反対側）
- 出力に語そのものが出ないこと

gh / hostname / ssh は PATH の先頭に置いたスタブで置き換える（ネットワークに出ない）。
HOME も使い捨てにするので、開発機の辞書・設定・visibility キャッシュには触れない。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from git_env import scrub
from hook_harness import HookTestCase, ROOT

PLUGIN_ROOT = ROOT / "guardrail-protect"
DETECTOR = PLUGIN_ROOT / "hooks" / "scripts" / "detect-public-leak.py"
PREPUSH = PLUGIN_ROOT / "git-hooks" / "pre-push.sh"
PERL_DETECTOR = PLUGIN_ROOT / "hooks" / "scripts" / "detect-commit-bypass.pl"

#: ダミー辞書（4 行目 = AcmeCorp）
DICT = """# テスト用のダミー辞書
# 空行とコメントは数えない

AcmeCorp
ProjectFalcon
w:zork
ab
"""
DICT_LINE_ACME = 4
HOSTNAME = "falcon-devbox"
SECRET_WORDS = ("AcmeCorp", "acmecorp", "ProjectFalcon", "zork", HOSTNAME)

VIS = {
    "acme-user/public-repo": "public",
    "acme-user/private-repo": "private",
    "acme-user/upstream-pub": "public",
    "acme-work/secret-app": "private",
    "other-org/oss-lib": "public",
    "ghe.example.com/acme-user/private-repo": "private",
    "ghe.example.com/acme-user/public-repo": "public",
}

GH_STUB = r'''#!/usr/bin/env python3
import json, os, sys, time
fx = json.load(open(os.environ["PLG_FIXTURE"]))
with open(fx["log"], "a") as f:
    f.write(" ".join(sys.argv[1:]) + "\n")
args = sys.argv[1:]
if args[:2] == ["alias", "list"]:
    for k, v in fx.get("aliases", {}).items():
        print("%s: %s" % (k, v))
    sys.exit(0)
if args and args[0] == "api":
    time.sleep(fx.get("sleep", 0))
    rest = args[1:]
    host = os.environ.get("GH_HOST") or "github.com"
    if "--hostname" in rest:
        i = rest.index("--hostname")
        host = rest[i + 1]
        del rest[i:i + 2]
    ep = rest[0] if rest else ""
    if ep.startswith("repos/"):
        slug = ep[len("repos/"):]
        v = fx.get("repos", {}).get(slug if host == "github.com" else "%s/%s" % (host, slug))
        if v is None:
            sys.stderr.write("HTTP 404: Not Found\n")
            sys.exit(1)
        print(v)
        sys.exit(0)
sys.exit(1)
'''

SSH_STUB = r'''#!/bin/sh
if [ "$1" = "-G" ]; then
  case "$2" in
    github-work) echo "hostname github.com" ;;
    *) echo "hostname $2" ;;
  esac
  exit 0
fi
exit 255
'''


def _write_exec(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class PublicLeakBase(HookTestCase):
    PLUGIN = "guardrail-protect"
    SCRIPT = "hooks/scripts/public-leak-guard.sh"

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.home = self.tmp / "home"
        (self.home / ".config" / "guardrail-protect").mkdir(parents=True)
        (self.home / ".config" / "gh").mkdir(parents=True)
        (self.home / ".config" / "gh" / "hosts.yml").write_text(
            "github.com:\n    user: acme-user\n    git_protocol: https\n", encoding="utf-8")
        self.dict_path = self.home / ".config" / "guardrail-protect" / "sensitive-terms.txt"
        self.dict_path.write_text(DICT, encoding="utf-8")
        self.config_path = self.home / ".config" / "guardrail-protect" / "public-leak-guard.json"
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.gh_log = self.tmp / "gh.log"
        self.fixture = {"repos": dict(VIS), "aliases": {}, "sleep": 0, "log": str(self.gh_log)}
        self._save_fixture()
        _write_exec(self.bin / "gh", GH_STUB)
        _write_exec(self.bin / "hostname", "#!/bin/sh\necho %s\n" % HOSTNAME)
        _write_exec(self.bin / "ssh", SSH_STUB)
        self.repo = self.make_repo("public", "git@github.com:acme-user/public-repo.git")
        self.priv = self.make_repo("private", "https://github.com/acme-user/private-repo.git")
        self.plain = self.tmp / "plain"          # git 管理外
        self.plain.mkdir()

    # ---- 準備 -----------------------------------------------------------------
    def _save_fixture(self) -> None:
        self.fixture_path = self.tmp / "fixture.json"
        self.fixture_path.write_text(json.dumps(self.fixture), encoding="utf-8")

    def set_config(self, **cfg) -> None:
        self.config_path.write_text(json.dumps(cfg), encoding="utf-8")

    def git(self, *args: str, cwd: Path) -> str:
        return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True,
                              env=scrub(), check=True).stdout

    def make_repo(self, name: str, origin: str | None) -> Path:
        path = self.tmp / name
        path.mkdir()
        self.git("init", "-q", "-b", "main", cwd=path)
        self.git("config", "user.email", "t@example.com", cwd=path)
        self.git("config", "user.name", "t", cwd=path)
        (path / "README.md").write_text("clean\n", encoding="utf-8")
        self.git("add", "-A", cwd=path)
        self.git("commit", "-qm", "init", cwd=path)
        if origin:
            self.git("remote", "add", "origin", origin, cwd=path)
            self.git("update-ref", "refs/remotes/origin/main", "HEAD", cwd=path)
        return path

    def commit(self, repo: Path, message: str, filename: str = "f.txt", body: str = "x\n") -> None:
        (repo / filename).write_text(body, encoding="utf-8")
        self.git("add", "-A", cwd=repo)
        self.git("commit", "-qm", message, cwd=repo)

    def publish_then_branch(self, repo: Path, branch: str = "feature") -> None:
        """語を含む commit を公開済み（refs/remotes/origin/main）にし、きれいなブランチを切る."""
        self.commit(repo, "fix: AcmeCorp 向けの修正", "leak.txt")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD", cwd=repo)
        self.git("checkout", "-qb", branch, cwd=repo)
        self.commit(repo, "feat: きれい", "clean.txt")

    def env(self, **extra: str | None) -> dict:
        env = {
            "HOME": str(self.home),
            "PATH": "%s:%s" % (self.bin, os.environ.get("PATH", "")),
            "PLG_FIXTURE": str(self.fixture_path),
            "GH_CONFIG_DIR": str(self.home / ".config" / "gh"),
            "GH_REPO": "",
            "GH_HOST": "",
            "GUARDRAIL_SENSITIVE_DICT": "",
            "GUARDRAIL_PUBLIC_LEAK_CONFIG": "",
        }
        env.update(extra)
        return {k: v for k, v in env.items() if v is not None}

    # ---- 叩く -----------------------------------------------------------------
    def bash(self, command: str, cwd: Path | None = None, **payload_extra):
        payload = {"tool_name": "Bash", "tool_input": {"command": command},
                   "cwd": str(cwd or self.repo), "permission_mode": "default"}
        payload.update(payload_extra)
        env_extra = payload.pop("_env", {})
        return self.run_hook(payload, cwd=self.tmp, env_extra=self.env(**env_extra))

    def tool(self, name: str, tool_input: dict, cwd: Path | None = None, **payload_extra):
        payload = {"tool_name": name, "tool_input": tool_input, "cwd": str(cwd or self.repo),
                   "permission_mode": "default"}
        payload.update(payload_extra)
        return self.run_hook(payload, cwd=self.tmp, env_extra=self.env())

    def gh_calls(self) -> list[str]:
        if not self.gh_log.exists():
            return []
        return [x for x in self.gh_log.read_text(encoding="utf-8").splitlines() if x]

    # ---- 判定 -----------------------------------------------------------------
    def assertBlocked(self, res, contains: str = ""):
        self.assertEqual(res.returncode, 2, "止めるべき: %r" % res)
        self.assertNotIn("内部エラー", res.stderr, "例外で止まっている: %r" % res)
        for word in SECRET_WORDS:
            self.assertNotIn(word, res.stderr, "出力に語そのものが出ている")
            self.assertNotIn(word, res.stdout, "出力に語そのものが出ている")
        if contains:
            self.assertIn(contains, res.stderr)

    def assertPassed(self, res):
        self.assertEqual(res.returncode, 0, "通すべき: %r" % res)
        self.assertEqual(res.stdout.strip(), "", "確認・警告を出してはいけない: %r" % res)
        self.assertNotIn("Unexpected", res.stderr, "ERR trap を踏んでいる: %r" % res)


PUB = "-R acme-user/public-repo"
PRIV = "-R acme-user/private-repo"


class SilentTest(PublicLeakBase):
    """**黙る側**。暴発はすべての Bash 呼び出しに効くので最も厚く見る."""

    def test_unrelated_commands_pass_without_calling_gh(self):
        for cmd in ("ls -la", "npm test", "echo hello", "python3 -m unittest", "cat README.md"):
            with self.subTest(cmd=cmd):
                self.assertPassed(self.bash(cmd))
        self.assertEqual(self.gh_calls(), [], "無関係なコマンドで API を引いている")

    def test_read_only_gh_and_git_pass(self):
        for cmd in ("gh issue list", "gh pr view 1 --comments", "gh api repos/acme-user/public-repo",
                    "gh api graphql -f query='query { viewer { login } }'",
                    "git status", "git log -n 5", "git push --dry-run", "gh repo view"):
            with self.subTest(cmd=cmd):
                self.assertPassed(self.bash(cmd + " # AcmeCorp"))

    def test_private_destination_passes_even_with_a_dictionary_word(self):
        self.assertPassed(self.bash("gh issue create %s -t t --body 'AcmeCorp の件'" % PRIV))

    def test_implicit_destination_in_a_private_repository_passes(self):
        self.commit(self.priv, "AcmeCorp の修正")
        self.assertPassed(self.bash("gh pr create -t t -b 'AcmeCorp'", cwd=self.priv))
        self.assertPassed(self.bash("git push", cwd=self.priv))

    def test_clean_body_to_a_public_repository_passes(self):
        self.assertPassed(self.bash("gh issue create %s -t 'ok' --body 'ただの本文'" % PUB))

    def test_short_terms_and_comments_in_the_dictionary_are_ignored(self):
        self.assertPassed(self.bash("gh issue comment 1 %s --body 'ab と # と 空行'" % PUB))

    def test_word_boundary_terms(self):
        self.assertPassed(self.bash("gh issue comment 1 %s --body 'zorky'" % PUB))
        self.assertBlocked(self.bash("gh issue comment 1 %s --body 'zork-1'" % PUB))

    def test_integrity_hashes_do_not_trigger_short_terms(self):
        """短い語が `sha512-…` に偶然入って止まる誤検知を避ける（`-` と `/` は語境界になる）."""
        for body in ("sha512-zork/AbCdEf+012345==", "sha512-xAcmeCorpQ+AbCdEf=="):
            with self.subTest(body=body):
                self.assertPassed(self.bash("gh issue comment 1 %s --body '%s'" % (PUB, body)))

    def test_non_bash_tools_are_ignored(self):
        res = self.tool("Read", {"file_path": "/x", "command": "gh issue create --body AcmeCorp"})
        self.assertPassed(res)

    def test_reading_the_guard_files_is_allowed(self):
        self.assertPassed(self.bash("cat ~/.config/guardrail-protect/public-leak-guard.json"))


class BodyTest(PublicLeakBase):
    """本文の取り方ごとに、辞書語が入れば止まる."""

    def test_inline_body_and_title(self):
        for cmd in ("gh issue create %s -t 'AcmeCorp' -b x" % PUB,
                    "gh issue create %s --title x --body='ProjectFalcon'" % PUB,
                    "gh pr comment 3 %s -b\"AcmeCorp\"" % PUB,
                    "gh issue close 3 %s --comment 'AcmeCorp'" % PUB,
                    "gh issue reopen 3 %s -c 'AcmeCorp'" % PUB,
                    "gh pr review 3 %s -c -b 'AcmeCorp'" % PUB,
                    "gh pr merge 3 %s --squash --subject 'AcmeCorp'" % PUB,
                    "gh pr merge 3 %s -b 'AcmeCorp'" % PUB,
                    "gh pr edit 3 %s --title 'AcmeCorp'" % PUB,
                    "gh release create v1 %s --notes 'AcmeCorp'" % PUB,
                    "gh label create 'AcmeCorp' %s" % PUB):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_output_names_the_dictionary_line_and_body_line_only(self):
        res = self.bash("gh issue create %s -t t --body $'1 行目\\n2 行目 AcmeCorp'" % PUB)
        self.assertBlocked(res, "辞書 %d 行目" % DICT_LINE_ACME)
        self.assertIn("2 行目", res.stderr)
        self.assertIn("TEAM-123", res.stderr, "置き換え例を添える")
        self.assertIn("m2", res.stderr)

    def test_hostname_is_an_implicit_term(self):
        res = self.bash("gh issue comment 1 %s --body '集計 @ %s'" % (PUB, HOSTNAME))
        self.assertBlocked(res, "ホスト名")

    def test_body_file_is_resolved_against_the_hook_cwd(self):
        sub = self.plain / "sub"
        sub.mkdir()
        (sub / "b.md").write_text("本文\nAcmeCorp\n", encoding="utf-8")
        self.assertBlocked(self.bash("gh issue create %s -t t --body-file b.md" % PUB, cwd=sub))
        self.assertBlocked(self.bash("gh issue create %s -t t -F b.md" % PUB, cwd=sub))

    def test_cd_then_relative_body_file(self):
        sub = self.plain / "sub2"
        sub.mkdir()
        (sub / "b.md").write_text("AcmeCorp\n", encoding="utf-8")
        self.assertBlocked(self.bash("cd sub2 && gh issue comment 1 %s -F b.md" % PUB, cwd=self.plain))

    def test_heredoc_written_in_the_same_command_is_read_from_the_command(self):
        """TOCTOU: 同じコマンド内で書くファイルは、ディスクではなくコマンドの heredoc を読む."""
        cmd = ("cat > %s/new.md <<'EOF'\nAcmeCorp\nEOF\n"
               "gh issue create %s -t t --body-file %s/new.md") % (self.plain, PUB, self.plain)
        self.assertBlocked(self.bash(cmd))
        # ディスクの古い中身（語あり）ではなく、これから書く中身（語なし）で判定する
        (self.plain / "stale.md").write_text("AcmeCorp\n", encoding="utf-8")
        cmd = ("cat > %s/stale.md <<'EOF'\nきれいな本文\nEOF\n"
               "gh issue create %s -t t --body-file %s/stale.md") % (self.plain, PUB, self.plain)
        self.assertPassed(self.bash(cmd))

    def test_command_substitutions(self):
        (self.plain / "b.md").write_text("AcmeCorp\n", encoding="utf-8")
        for body in ('"$(cat %s/b.md)"', '"$(< %s/b.md)"'):
            with self.subTest(body=body):
                self.assertBlocked(self.bash("gh issue comment 1 %s --body %s" % (PUB, body % self.plain)))
        cmd = "gh pr create %s -t t --body \"$(cat <<'EOF'\n## 概要\n(括弧) AcmeCorp\nEOF\n)\"" % PUB
        self.assertBlocked(self.bash(cmd))

    def test_stdin_bodies(self):
        (self.plain / "b.md").write_text("AcmeCorp\n", encoding="utf-8")
        for cmd in ("cat %s/b.md | gh issue create %s -t t -F -" % (self.plain, PUB),
                    "gh issue create %s -t t --body-file - < %s/b.md" % (PUB, self.plain),
                    "gh issue create %s -t t -F - <<'EOF'\nAcmeCorp\nEOF" % PUB):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_unresolvable_bodies_are_blocked_on_public_destinations(self):
        for cmd in ('gh issue create %s -t t --body "$BODY"' % PUB,
                    'gh issue comment 1 %s --body "$(date)"' % PUB,
                    'gh issue comment 1 %s --body="$X"' % PUB,
                    "gh issue create %s -t t -F -" % PUB,
                    "gh issue create %s -t t -F <(python3 gen.py)" % PUB):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd), "静的に解決できない")

    def test_an_unquoted_heredoc_expands_but_a_quoted_one_is_literal(self):
        """引用なし区切りの heredoc は本文の `$(…)` を展開するので静的に決まらない。引用付きは字面のまま読む."""
        cmd = "gh issue create %s -t t -F - <<%s\n$(cat notes.md)\nEOF"
        self.assertBlocked(self.bash(cmd % (PUB, "EOF")), "静的に解決できない")
        self.assertPassed(self.bash(cmd % (PUB, "'EOF'")))

    def test_unresolvable_body_to_private_passes(self):
        self.assertPassed(self.bash('gh issue create %s -t t --body "$BODY"' % PRIV))

    def test_a_variable_set_in_the_same_command_is_resolved(self):
        self.assertPassed(self.bash("B='きれい'; gh issue comment 1 %s --body \"$B\"" % PUB))
        self.assertBlocked(self.bash("B='AcmeCorp'; gh issue comment 1 %s --body \"$B\"" % PUB))

    def test_an_opaque_preceding_command_makes_body_files_unresolvable(self):
        (self.plain / "b.md").write_text("きれい\n", encoding="utf-8")
        self.assertBlocked(self.bash(
            "python3 gen.py && gh issue create %s -t t --body-file %s/b.md" % (PUB, self.plain)))

    def test_cut_before_a_body_file_passes_unless_it_writes_the_file(self):
        """`cut` は標準出力にしか書かない（GitHub issue #419。m1 で 3 件）。リダイレクトで書けば今までどおり追う."""
        (self.plain / "b.md").write_text("きれい\n", encoding="utf-8")
        self.assertPassed(self.bash(
            "tail -1 %s/b.md | cut -c1-40; gh issue create %s -t t --body-file %s/b.md"
            % (self.plain, PUB, self.plain)))
        (self.plain / "src.md").write_text("AcmeCorp\n", encoding="utf-8")
        self.assertBlocked(self.bash(
            "cut -c1-40 %s/src.md > %s/b.md; gh issue create %s -t t --body-file %s/b.md"
            % (self.plain, self.plain, PUB, self.plain)))

    def test_missing_body_file_is_blocked(self):
        self.assertBlocked(self.bash("gh issue create %s -t t --body-file /no/such.md" % PUB))

    def test_gh_api_fields_and_input(self):
        (self.plain / "b.md").write_text("AcmeCorp\n", encoding="utf-8")
        (self.plain / "p.json").write_text('{"body": "ProjectFalcon"}', encoding="utf-8")
        ep = "repos/acme-user/public-repo/issues"
        for cmd in ("gh api %s -f title=x -f body='AcmeCorp'" % ep,
                    "gh api %s --raw-field body='AcmeCorp'" % ep,
                    "gh api %s -F body=@%s/b.md" % (ep, self.plain),
                    "gh api -X PATCH %s/1 --field body=AcmeCorp" % ep,
                    "gh api %s --input %s/p.json" % (ep, self.plain),
                    "gh api /%s -f body=\"$B\"" % ep):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_patch_with_an_input_file_written_beforehand(self):
        """本文の書き換え手順（JSON を別の呼び出しで書き出し、`--input <file>` で PATCH）が通る."""
        (self.plain / "clean.json").write_text('{"body": "書き換え後の本文"}', encoding="utf-8")
        (self.plain / "dirty.json").write_text('{"body": "AcmeCorp の件"}', encoding="utf-8")
        for ep in ("repos/acme-user/public-repo/issues/1", "repos/acme-user/public-repo/issues/comments/9"):
            with self.subTest(ep=ep):
                self.assertPassed(self.bash("gh api -X PATCH %s --input %s/clean.json" % (ep, self.plain)))
                self.assertBlocked(self.bash("gh api -X PATCH %s --input %s/dirty.json" % (ep, self.plain)))

    def test_gist_is_always_checked(self):
        (self.plain / "g.md").write_text("AcmeCorp\n", encoding="utf-8")
        (self.plain / "clean.md").write_text("きれい\n", encoding="utf-8")
        for cmd in ("gh gist create %s/g.md" % self.plain,
                    "gh gist create -d 'AcmeCorp' %s/clean.md" % self.plain,
                    "gh gist edit abc123 -a %s/g.md" % self.plain,
                    "gh api gists -f description=AcmeCorp"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))
        self.assertPassed(self.bash("gh gist create %s/clean.md" % self.plain))

    def test_attachments_need_confirmation(self):
        (self.plain / "shot.png").write_bytes(b"\x89PNG\r\n")
        self.assertBlocked(self.bash("gh pr comment 1 %s --attach %s/shot.png" % (PUB, self.plain)),
                           "画像・動画の添付")


class DestinationTest(PublicLeakBase):
    """宛先は owner ではなく visibility で決め、決められなければ公開先として扱う."""

    def test_third_party_public_repository_is_checked(self):
        self.assertBlocked(self.bash("gh issue create -R other-org/oss-lib -t t -b AcmeCorp"))

    def test_unknown_visibility_is_treated_as_public(self):
        self.assertBlocked(self.bash("gh issue create -R acme-user/nowhere -t t -b AcmeCorp"),
                           "visibility を取得できず")
        self.assertPassed(self.bash("gh issue create -R acme-user/nowhere -t t -b clean"))

    def test_issue_url_argument_names_the_destination(self):
        self.assertBlocked(self.bash(
            "gh issue comment https://github.com/acme-user/public-repo/issues/3 -b AcmeCorp", cwd=self.priv))
        self.assertPassed(self.bash(
            "gh issue comment https://github.com/acme-user/private-repo/issues/3 -b AcmeCorp"))

    def test_gh_repo_environment_variable(self):
        self.assertPassed(self.bash("GH_REPO=acme-user/private-repo gh issue create -t t -b AcmeCorp"))
        self.assertBlocked(self.bash("GH_REPO=acme-user/public-repo gh issue create -t t -b AcmeCorp",
                                     cwd=self.priv))
        self.assertBlocked(self.bash('GH_REPO="$R" gh issue create -t t -b AcmeCorp', cwd=self.priv))

    def test_an_upstream_remote_makes_the_implicit_destination_public(self):
        """gh は upstream を origin より優先する。origin が private でも upstream が公開なら検査する."""
        self.git("remote", "add", "upstream", "https://github.com/acme-user/upstream-pub.git", cwd=self.priv)
        self.assertBlocked(self.bash("gh issue create -t t -b AcmeCorp", cwd=self.priv))

    def test_set_default_resolution_is_a_candidate(self):
        self.git("config", "remote.origin.gh-resolved", "other-org/oss-lib", cwd=self.priv)
        self.assertBlocked(self.bash("gh issue create -t t -b AcmeCorp", cwd=self.priv))

    def test_outside_a_git_repository(self):
        self.assertBlocked(self.bash("gh issue create -t t -b AcmeCorp", cwd=self.plain))
        self.assertBlocked(self.bash("cd /tmp && gh issue create %s -t t -b AcmeCorp" % PUB, cwd=self.plain))

    def test_graphql_mutation_and_numeric_repository_ids(self):
        q = 'mutation { addComment(input: {subjectId: "X", body: "AcmeCorp"}) { clientMutationId } }'
        self.assertBlocked(self.bash("gh api graphql -f query='%s'" % q, cwd=self.priv))
        self.assertBlocked(self.bash("gh api repositories/123/issues -f body=AcmeCorp", cwd=self.priv))

    def test_placeholders_follow_the_cwd_remotes(self):
        cmd = "gh api 'repos/{owner}/{repo}/issues' -f body=AcmeCorp"
        self.assertPassed(self.bash(cmd, cwd=self.priv))
        self.assertBlocked(self.bash(cmd, cwd=self.repo))

    def test_ssh_host_alias_is_resolved(self):
        self.git("remote", "set-url", "origin", "git@github-work:acme-user/private-repo.git", cwd=self.priv)
        self.assertPassed(self.bash("gh issue create -t t -b AcmeCorp", cwd=self.priv))

    def test_visibility_is_cached_with_a_ttl(self):
        cmd = "gh issue create %s -t t -b clean" % PUB
        self.assertPassed(self.bash(cmd))
        self.assertPassed(self.bash(cmd))
        api = [c for c in self.gh_calls() if c.startswith("api repos/acme-user/public-repo")]
        self.assertEqual(len(api), 1, "キャッシュが効いていない: %s" % api)
        self.set_config(visibility_ttl_seconds=0)
        self.assertPassed(self.bash(cmd))
        api = [c for c in self.gh_calls() if c.startswith("api repos/acme-user/public-repo")]
        self.assertEqual(len(api), 2, "TTL 切れで引き直していない")


PRIV_SLUG = "acme-user/private-repo"
PUB_SLUG = "acme-user/public-repo"
SEND = "-t t -b AcmeCorp"


class CommandTableTest(PublicLeakBase):
    """コマンドの一覧をまとめて流す土台."""

    def blocked(self, *cmds: str, cwd: Path | None = None, **extra) -> None:
        for cmd in cmds:
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd, cwd=cwd, **extra))

    def passed(self, *cmds: str, cwd: Path | None = None, **extra) -> None:
        for cmd in cmds:
            with self.subTest(cmd=cmd):
                self.assertPassed(self.bash(cmd, cwd=cwd, **extra))


class ReassignedVariableTest(CommandTableTest):
    """値が入れ直された変数を、前の代入の値で判定しない（#825）."""

    def test_for_and_read_forget_the_previous_destination(self):
        use = "gh issue create -R $R " + SEND
        self.blocked(
            "R=%s; for R in %s; do %s; done" % (PRIV_SLUG, PUB_SLUG, use),
            "R=%s; for R in %s; do gh api repos/$R/issues/1/comments -f body=AcmeCorp; done" % (PRIV_SLUG, PUB_SLUG),
            "R=%s; select R in %s; do %s; done" % (PRIV_SLUG, PUB_SLUG, use),
            "R=%s; read R; %s" % (PRIV_SLUG, use),
            "R=%s; read -raR; %s" % (PRIV_SLUG, use),
            "R=%s; command read R; %s" % (PRIV_SLUG, use),
            "R=%s; noglob read R; %s" % (PRIV_SLUG, use),
            "command=%s; for command in %s; do gh issue create -R $command %s; done" % (PRIV_SLUG, PUB_SLUG, SEND),
            "V=R; R=%s; read \"$V\"; %s" % (PRIV_SLUG, use),
            "R=%s; read \"$V\"; %s" % (PRIV_SLUG, use),
            "R=%s; while IFS= read -r R; do %s; done < list" % (PRIV_SLUG, use),
            "REPLY=%s; read; gh issue create -R $REPLY %s" % (PRIV_SLUG, SEND))

    def test_for_and_read_forget_the_previous_body(self):
        use = 'gh issue create %s -t t -b "$B"' % PUB
        self.blocked("B=clean; for B in AcmeCorp; do %s; done" % use, "B=clean; read B; %s" % use)

    def test_other_builtins_that_write_a_variable(self):
        use = "gh issue create -R $R " + SEND
        self.blocked(
            "R=%s; mapfile -t R < list; %s" % (PRIV_SLUG, use),
            "R=%s; readarray R < list; %s" % (PRIV_SLUG, use),
            "MAPFILE=%s; mapfile < list; gh issue create -R $MAPFILE %s" % (PRIV_SLUG, SEND),
            "R=%s; printf -v R %%s %s; %s" % (PRIV_SLUG, PUB_SLUG, use),
            "R=%s; printf -vR %%s %s; %s" % (PRIV_SLUG, PUB_SLUG, use),
            "R=%s; printf -v \"$V\" %%s %s; %s" % (PRIV_SLUG, PUB_SLUG, use),
            "R=%s; while getopts r: R; do %s; done" % (PRIV_SLUG, use),
            "R=%s; export R=$(cat list); %s" % (PRIV_SLUG, use),
            "R=%s; declare R; %s" % (PRIV_SLUG, use),
            "R=%s; unset R; %s" % (PRIV_SLUG, use))
        self.passed("R=%s; printf '%%s' x; %s" % (PRIV_SLUG, use), "R=%s; export R; %s" % (PRIV_SLUG, use))

    def test_append_and_array_assignments(self):
        use = 'gh issue create %s -t t -b "$B"' % PUB
        self.blocked("B=AcmeCorp; B+=x; " + use, "B=(AcmeCorp); " + use, "B=x; B[0]=AcmeCorp; " + use,
                     "B+=AcmeCorp; " + use, "B=x; export B+=AcmeCorp; " + use)
        self.passed("B=a; B+=b; " + use)

    def test_an_assignment_that_may_not_run_leaves_the_value_unknown(self):
        use = "gh issue create -R $R " + SEND
        self.blocked(
            "R=%s; if test -f x; then R=%s; fi; %s" % (PRIV_SLUG, PUB_SLUG, use),
            "R=%s; test -f x && R=%s; %s" % (PUB_SLUG, PRIV_SLUG, use),
            "R=%s; test -f x || R=%s; %s" % (PUB_SLUG, PRIV_SLUG, use),
            "R=%s; (R=%s); %s" % (PUB_SLUG, PRIV_SLUG, use),
            "R=%s; f() { R=%s; }; %s" % (PUB_SLUG, PRIV_SLUG, use),
            "R=%s; case x in y) R=%s;; esac; %s" % (PUB_SLUG, PRIV_SLUG, use),
            "R=%s; test -f x && export R=%s; %s" % (PUB_SLUG, PRIV_SLUG, use))
        self.passed(
            "R=%s; R=%s; %s" % (PUB_SLUG, PRIV_SLUG, use),
            "R=%s; test -f x && true; R=%s; %s" % (PUB_SLUG, PRIV_SLUG, use),
            "R=%s; if test -f x; then true; fi; R=%s; %s" % (PUB_SLUG, PRIV_SLUG, use),
            "R=%s; (true); R=%s; %s" % (PUB_SLUG, PRIV_SLUG, use),
            "test -f x && R=%s && %s" % (PRIV_SLUG, use))

    def test_a_line_break_after_an_operator_continues_the_list(self):
        use = "gh issue create -R $R " + SEND
        self.blocked("R=%s; test -f x &&\n R=%s\n%s" % (PUB_SLUG, PRIV_SLUG, use),
                     "R=%s; test -f x || # c\n\n R=%s\n%s" % (PUB_SLUG, PRIV_SLUG, use))
        self.passed("echo clean |\n gh issue create %s -t t --body-file -" % PUB)
        self.passed("R=%s; test -f x &&\n true\nR=%s\n%s" % (PUB_SLUG, PRIV_SLUG, use))

    def test_a_destination_exported_in_a_block_is_unknown_after_the_block(self):
        self.blocked("if test -f x; then export GH_REPO=%s; fi; gh issue create %s" % (PRIV_SLUG, SEND),
                     "(export GH_REPO=%s); gh issue create %s" % (PRIV_SLUG, SEND),
                     "export GH_REPO=%s; if test -f x; then GH_REPO=%s; fi; gh issue create %s"
                     % (PUB_SLUG, PRIV_SLUG, SEND),
                     "R=%s; R=%s | cat; gh issue create -R $R %s" % (PUB_SLUG, PRIV_SLUG, SEND),
                     "R=%s; R=%s & gh issue create -R $R %s" % (PUB_SLUG, PRIV_SLUG, SEND),
                     "if test -f x; then R=%s; else R=%s; fi; gh issue create -R $R %s" % (PRIV_SLUG, PUB_SLUG, SEND))

    def test_a_variable_first_assigned_after_an_operator_keeps_its_value(self):
        self.passed('cd %s && B=clean; gh issue create %s -t t -b "$B"' % (self.tmp, PUB))
        self.blocked('cd %s && B=AcmeCorp; gh issue create %s -t t -b "$B"' % (self.tmp, PUB))
        use = 'gh issue create -R "acme-user/p$S" ' + SEND
        self.passed("true && S=rivate-repo; " + use)
        self.blocked(*(form % "S=rivate-repo" + use for form in (
            "if test -f x; then %s; fi; ", "if test -f x; then true && %s; true; fi; ", "while read l; do %s; done < f; ",
            "f() { %s; }; ", "(%s); ", "case $s in a) %s;; esac; ", "%s | cat; ", "true && (%s); ")))

    def test_an_assignment_is_known_where_it_must_have_run(self):
        use = "gh issue create -R $R " + SEND
        self.passed(
            "R=%s; if test -f x; then R=%s; %s; fi" % (PUB_SLUG, PRIV_SLUG, use),
            "R=%s; test -f x && R=%s && true && %s" % (PUB_SLUG, PRIV_SLUG, use),
            'B=a && gh issue comment 1 %s -b "$B" && B=b && gh issue comment 2 %s -b "$B"' % (PUB, PUB),
            "if test -f x; then export GH_REPO=%s; gh issue create %s; fi" % (PRIV_SLUG, SEND))
        self.blocked(
            "R=%s; test -f x || R=%s && %s" % (PUB_SLUG, PRIV_SLUG, use),
            "R=%s; test -f x && R=%s || %s" % (PUB_SLUG, PRIV_SLUG, use),
            "R=%s; if test -f x; then R=%s; else %s; fi" % (PUB_SLUG, PRIV_SLUG, use),
            "R=%s; case $s in a) R=%s;; b) %s;; esac" % (PUB_SLUG, PRIV_SLUG, use))

    def test_case_patterns_spelled_like_keywords(self):
        use = "gh issue create -R $R " + SEND
        self.blocked("R=%s; case $s in\n done) R=%s;;\nesac; %s" % (PUB_SLUG, PRIV_SLUG, use),
                     "R=%s; case $s in (a|fi) R=%s;; esac; %s" % (PUB_SLUG, PRIV_SLUG, use))
        self.passed("case $s in a) true;; esac; R=%s; %s" % (PRIV_SLUG, use),
                    "R=%s; (case $s in a) true;; esac); R=%s; %s" % (PUB_SLUG, PRIV_SLUG, use))

    def test_a_loop_variable_spelled_like_a_keyword(self):
        use = "gh issue create -R $R " + SEND
        self.passed("R=%s; for for in 1 2; do true; done; %s; R=%s" % (PRIV_SLUG, use, PUB_SLUG))
        self.blocked("R=%s; for for in 1 2; do %s; R=%s; done" % (PRIV_SLUG, use, PUB_SLUG))

    def test_function_keyword(self):
        self.blocked("function f { gh issue create %s %s; }; f" % (PUB, SEND),
                     "R=%s; function f() { R=%s; }; gh issue create -R $R %s" % (PUB_SLUG, PRIV_SLUG, SEND))

    def test_declarations_whose_name_or_value_is_expanded(self):
        use = "gh issue create -R $R " + SEND
        self.blocked('V=R; R=%s; export "$V=%s"; %s' % (PRIV_SLUG, PUB_SLUG, use),
                     'R=%s; export "$V=x"; %s' % (PRIV_SLUG, use),
                     'R=%s; unset "$V"; %s' % (PRIV_SLUG, use),
                     'V=GUARDRAIL_SENSITIVE_DICT; export "$V=/dev/null"',
                     'declare -a B=(AcmeCorp); gh issue create %s -t t -b "$B"' % PUB)

    def test_other_ways_to_change_a_variable(self):
        use = "gh issue create -R $R " + SEND
        self.blocked("R=%s; print -v R %s; %s" % (PRIV_SLUG, PUB_SLUG, use),
                     "R=%s; print -r -v R %s; %s" % (PRIV_SLUG, PUB_SLUG, use),
                     'B=; : ${B:=AcmeCorp}; gh issue create %s -t t -b "$B"' % PUB,
                     'R=%s; eval "$(cat vars)"; %s' % (PRIV_SLUG, use))
        self.blocked("R=%s; print -rv R %s; %s" % (PRIV_SLUG, PUB_SLUG, use))
        self.passed('eval "R=%s"; %s' % (PRIV_SLUG, use), "R=%s; unset -f R; %s" % (PRIV_SLUG, use))

    def test_a_substitution_that_assigns_is_not_read_with_the_outer_value(self):
        self.blocked('B=clean; gh issue create %s -t t -b "$(B=AcmeCorp; echo $B)"' % PUB,
                     'R=%s; gh issue create -R "$(R=%s; echo $R)" %s' % (PRIV_SLUG, PUB_SLUG, SEND))
        self.passed('B=clean; gh issue create %s -t t -b "$(echo $B)"' % PUB)

    def test_unset_leaves_the_variable_empty(self):
        for name in ("GH_REPO", "GH_HOST"):
            with self.subTest(name=name):
                self.passed("unset %s; gh issue create %s" % (name, SEND), cwd=self.priv, _env={name: None})
                self.passed("if test -f x; then unset %s; fi; gh issue create %s" % (name, SEND),
                            cwd=self.priv, _env={name: None})
        self.blocked("unset GH_REPO; gh issue create " + SEND, _env={"GH_REPO": PRIV_SLUG})
        self.blocked("if test -f x; then unset GH_REPO; fi; gh issue create " + SEND,
                     cwd=self.priv, _env={"GH_REPO": PUB_SLUG})

    def test_an_unexported_destination_does_not_reach_gh(self):
        self.blocked("export GH_REPO=%s; unset GH_REPO; GH_REPO=%s; gh issue create %s" % (PUB_SLUG, PRIV_SLUG, SEND),
                     "export GH_REPO=%s; export -n GH_REPO; gh issue create %s" % (PRIV_SLUG, SEND),
                     "export GH_REPO=%s; typeset +x GH_REPO; gh issue create %s" % (PRIV_SLUG, SEND))

    def test_child_shells_receive_the_assignment_before_the_command(self):
        use = "'gh issue create -R $R %s'" % SEND
        self.blocked("R=%s; R=%s bash -c %s" % (PRIV_SLUG, PUB_SLUG, use),
                     "GH_REPO=%s eval 'gh issue create %s'" % (PUB_SLUG, SEND),
                     "GH_REPO=%s eval 'true'; gh issue create %s" % (PRIV_SLUG, SEND),
                     "R=%s; bash -c 'R=%s'; gh issue create -R $R %s" % (PUB_SLUG, PRIV_SLUG, SEND),
                     "R=%s; bash -c %s" % (PRIV_SLUG, use),
                     "export R=%s; env -i bash -c %s" % (PRIV_SLUG, use))
        self.passed("export R=%s; bash -c %s" % (PRIV_SLUG, use),
                    "R=%s; R=%s bash -c %s" % (PUB_SLUG, PRIV_SLUG, use),
                    "GH_REPO=%s eval 'gh issue create %s'" % (PRIV_SLUG, SEND))

    def test_a_later_assignment_in_the_loop_reaches_the_next_round(self):
        use = "gh issue create -R $R " + SEND
        self.blocked(*("R=%s; for i in 1 2; do %s; %s; done" % (PRIV_SLUG, use, change) for change in (
            "export R=" + PUB_SLUG, "typeset R=" + PUB_SLUG, "unset R", 'export "$V=x"', 'eval "$X"')))
        self.blocked("for i in 1 2; do gh issue create %s; export GH_REPO=%s; done" % (SEND, PUB_SLUG),
                     "for i in 1 2; do gh issue create %s; eval 'export GH_REPO=%s'; done" % (SEND, PUB_SLUG),
                     cwd=self.priv)
        self.blocked("R=%s; for i in 1 2; do %s; R=%s; done" % (PRIV_SLUG, use, PUB_SLUG),
                     "R=%s; while true; do for i in 1; do true; done; %s; R=%s; done" % (PRIV_SLUG, use, PUB_SLUG))
        self.passed("R=%s; for i in 1 2; do gh issue comment $i -R $R -b AcmeCorp; done" % PRIV_SLUG,
                    "for i in 1 2; do R=%s; %s; done" % (PRIV_SLUG, use),
                    "for i in 1 2; do true; done; R=%s; %s" % (PRIV_SLUG, use))

    def test_an_assignment_in_a_pipe_does_not_stay(self):
        self.blocked('B=AcmeCorp; true | B=ok; gh issue comment 1 %s -b "$B"' % PUB)

    def test_an_assignment_before_the_command_does_not_change_its_own_arguments(self):
        use = "gh issue create -R $R " + SEND
        self.blocked("R=%s; R=%s %s" % (PUB_SLUG, PRIV_SLUG, use), "R=%s; env R=%s %s" % (PUB_SLUG, PRIV_SLUG, use),
                     "export GH_REPO=%s; GH_REPO=%s gh issue create -R $GH_REPO %s" % (PUB_SLUG, PRIV_SLUG, SEND))

    def test_an_assignment_after_a_keyword_is_an_assignment(self):
        self.blocked("if true; then GH_REPO=%s gh issue create %s; fi" % (PUB_SLUG, SEND),
                     "for i in 1; do GH_REPO=%s gh issue create %s; done" % (PUB_SLUG, SEND))
        self.passed('if true; then B=clean; gh issue create %s -t t -b "$B"; fi' % PUB)

    def test_loop_words_and_printed_words_are_not_variables(self):
        use = "; gh issue create -R $R " + SEND
        self.passed("R=%s; for i in R; do true; done%s" % (PRIV_SLUG, use),
                    *("R=%s; %s%s" % (PRIV_SLUG, c, use) for c in (
                        "print hello", "printf ok", 'printf "$X"', "printf '%s' -vR", "printf -v X hi")))
        self.blocked("R=%s; printf -vR %s%s" % (PRIV_SLUG, PUB_SLUG, use))

    def test_a_declared_name_that_continues_with_an_expansion_forgets_all(self):
        self.blocked('R1=%s; export "R$N=%s"; gh issue create -R $R1 %s' % (PRIV_SLUG, PUB_SLUG, SEND))

    def test_a_destination_or_an_unexported_value_in_a_child_shell(self):
        self.passed("GH_REPO=%s bash -c 'gh issue create %s'" % (PRIV_SLUG, SEND))
        self.blocked("export R=%s; export -n R; bash -c 'gh issue create -R $R %s'" % (PRIV_SLUG, SEND))

    def test_an_empty_value_at_the_end_of_the_command(self):
        self.passed("gh api repos/%s/issues/1 -f body=" % PUB_SLUG, "gh issue view 1; B=",
                    'B=; gh issue create %s -t t -b "$B"' % PUB)

    def test_an_argument_spelled_like_a_keyword_does_not_close_the_loop(self):
        self.blocked("R=%s; for i in 1; do echo done; R=%s; done; gh issue create -R $R %s"
                     % (PUB_SLUG, PRIV_SLUG, SEND))

    def test_an_outer_block_closes_over_a_loop_written_with_braces(self):
        """`for … { … }` には `done` が無い."""
        self.blocked("R=%s; if test -f x; then for i in 1; { true; }; R=%s; fi; gh issue create -R $R %s"
                     % (PUB_SLUG, PRIV_SLUG, SEND))

    def test_a_redirect_right_after_a_parenthesis(self):
        self.blocked("(2>/dev/null gh issue create %s %s)" % (PUB, SEND))

    def test_case_patterns_with_alternatives(self):
        use = "gh issue create -R $R " + SEND
        self.blocked("R=%s; if test -f x; then case $s in (fi|a) true;; esac; R=%s; fi; %s" % (PUB_SLUG, PRIV_SLUG, use))
        self.passed("case $s in a|b) R=%s; %s;; esac" % (PRIV_SLUG, use))

    def test_a_case_arm_is_read_as_commands(self):
        self.passed("case $s in a) true; echo clean | gh issue create %s -t t --body-file -;; esac" % PUB)
        self.blocked("R=%s; (case $s in a) true;; esac; R=%s); gh issue create -R $R %s" % (PUB_SLUG, PRIV_SLUG, SEND))


class ApiHostTest(CommandTableTest):
    """`gh api` の宛先は、送り先のホストまで決まったリポジトリで判定する（#825）."""

    COMMENTS = "repos/%s/issues/1/comments -f body=AcmeCorp"

    def test_another_host_is_not_judged_by_the_same_name_on_github(self):
        c = self.COMMENTS % PRIV_SLUG
        self.blocked(
            "gh api https://ghe.other.com/" + c, "gh api https://ghe.other.com/api/v3/" + c,
            "gh api --hostname ghe.other.com " + c, 'gh api --hostname "$H" ' + c, 'gh api --hostname="$H" ' + c,
            "GH_HOST=ghe.other.com gh api " + c, 'GH_HOST="$H" gh api ' + c,
            "env GH_HOST=ghe.other.com gh api " + c, "export GH_HOST=ghe.other.com; gh api " + c,
            "GH_HOST=ghe.other.com; gh api " + c,
            "GH_HOST=ghe.other.com bash -c 'gh api %s'" % c,
            "gh api https://github.com@ghe.other.com/" + c, "gh api --hostname localhost " + c)

    def test_the_url_wins_over_hostname_and_hostname_over_gh_host(self):
        self.blocked(
            "gh api --hostname ghe.example.com https://ghe.other.com/" + self.COMMENTS % PRIV_SLUG,
            "GH_HOST=ghe.example.com gh api --hostname ghe.other.com " + self.COMMENTS % PRIV_SLUG)
        self.passed(
            "gh api --hostname ghe.other.com https://api.github.com/" + self.COMMENTS % PRIV_SLUG,
            "GH_HOST=ghe.other.com gh api --hostname github.com " + self.COMMENTS % PRIV_SLUG)

    def test_env_removes_or_sets_the_variables_of_gh(self):
        c = "gh api " + self.COMMENTS % PRIV_SLUG
        with mock.patch.dict(os.environ):
            os.environ.pop("GH_HOST", None)
            self.passed(*("GH_HOST=ghe.other.com; env %s %s" % (o, c) for o in (
                "-u GH_HOST", "-uGH_HOST", "--unset=GH_HOST", "--unset GH_HOST", "-i")), _env={"GH_HOST": None})
        self.blocked(*("env %s gh issue create %s" % (o, SEND) for o in (
            "-u GH_REPO", "--unset=GH_REPO", "-i", "-", "--ignore-environment")),
                     _env={"GH_REPO": PRIV_SLUG})
        self.blocked('env GH_HOST="$H" ' + c, 'env X="$(cat t)" gh issue create %s %s' % (PUB, SEND))

    def test_env_with_several_arguments(self):
        self.blocked("env A=1 B=2 gh issue create %s %s" % (PUB, SEND))
        self.blocked("env -u X gh issue create " + SEND, cwd=self.priv, _env={"GH_REPO": PUB_SLUG})

    def test_the_login_settings_of_gh_from_the_environment(self):
        c = "gh api " + self.COMMENTS % PRIV_SLUG
        other = self.tmp / "gh-other"
        other.mkdir()
        (other / "hosts.yml").write_text("ghe.other.com:\n    user: a\n", encoding="utf-8")
        self.blocked(c, _env={"GH_CONFIG_DIR": str(other), "XDG_CONFIG_HOME": str(self.home / ".config")})
        self.blocked('GH_CONFIG_DIR= XDG_CONFIG_HOME="$X" ' + c)
        self.passed('XDG_CONFIG_HOME="$X" ' + c)

    def test_the_api_host_of_a_ghe_com_tenant(self):
        self.fixture["repos"]["acme.ghe.com/" + PRIV_SLUG] = "private"
        self._save_fixture()
        c = self.COMMENTS % PRIV_SLUG
        self.passed("gh api --hostname acme.ghe.com " + c, "gh api https://api.acme.ghe.com/" + c)
        self.blocked("gh api https://api.ghe.example.com/" + c)

    def test_the_only_logged_in_host_is_the_default(self):
        c = "gh api " + self.COMMENTS % PRIV_SLUG
        hosts = self.home / ".config" / "gh" / "hosts.yml"
        hosts.write_text("ghe.example.com:\n    user: acme-user\n", encoding="utf-8")
        self.passed(c, "gh issue create -R %s %s" % (PRIV_SLUG, SEND))
        hosts.write_text("ghe.other.com:\n    user: acme-user\n", encoding="utf-8")
        self.blocked(c)
        hosts.write_text("github.com:\n    user: a\nghe.other.com:\n    user: a\n", encoding="utf-8")
        self.passed(c)
        other = self.tmp / "gh-other"
        other.mkdir()
        (other / "hosts.yml").write_text("ghe.other.com:\n    user: a\n", encoding="utf-8")
        self.blocked("GH_CONFIG_DIR=%s %s" % (other, c), "export GH_CONFIG_DIR=%s; %s" % (other, c),
                     'GH_CONFIG_DIR="$X" ' + c)
        self.passed("GH_CONFIG_DIR=%s %s" % (hosts.parent, c), "XDG_CONFIG_HOME=%s %s" % (self.tmp, c))

    def test_a_known_host_is_judged_by_its_own_visibility(self):
        self.passed(
            "GH_HOST=ghe.example.com gh api " + self.COMMENTS % PRIV_SLUG,
            "gh api https://ghe.example.com/api/v3/" + self.COMMENTS % PRIV_SLUG,
            "GH_HOST=ghe.example.com gh issue create -R %s %s" % (PRIV_SLUG, SEND),
            "export GH_HOST=ghe.example.com; gh api " + self.COMMENTS % PRIV_SLUG)
        self.blocked("GH_HOST=ghe.example.com gh api " + self.COMMENTS % PUB_SLUG)

    def test_gh_host_from_the_environment(self):
        self.blocked("gh api " + self.COMMENTS % PRIV_SLUG, _env={"GH_HOST": "ghe.other.com"})
        self.passed("gh api " + self.COMMENTS % PRIV_SLUG, _env={"GH_HOST": "ghe.example.com"})
        self.passed("gh api --hostname github.com " + self.COMMENTS % PRIV_SLUG, _env={"GH_HOST": "ghe.other.com"})
        self.passed("unset GH_HOST; gh api " + self.COMMENTS % PRIV_SLUG, _env={"GH_HOST": "ghe.other.com"})

    def test_gh_host_applies_to_the_other_subcommands(self):
        self.blocked("GH_HOST=ghe.other.com gh issue create -R %s %s" % (PRIV_SLUG, SEND),
                     "GH_HOST=ghe.other.com GH_REPO=%s gh issue create %s" % (PRIV_SLUG, SEND))
        self.blocked("GH_HOST=ghe.other.com gh issue create " + SEND, cwd=self.priv)

    def test_gh_repo_that_never_reaches_gh(self):
        """export していない代入は gh に届かず、cwd のリポジトリへ送られる."""
        with mock.patch.dict(os.environ):
            os.environ.pop("GH_REPO", None)
            self.blocked("GH_REPO=%s; gh issue create %s" % (PRIV_SLUG, SEND), _env={"GH_REPO": None})
            self.blocked("GH_REPO=%s; if test -f x; then export GH_REPO; fi; gh issue create %s" % (PRIV_SLUG, SEND),
                         _env={"GH_REPO": None})
            self.passed("export GH_REPO=%s; gh issue create %s" % (PRIV_SLUG, SEND), _env={"GH_REPO": None})

    def test_only_the_pair_of_placeholders_means_the_current_repository(self):
        self.blocked(
            "gh api repos/{owner}/public-repo/issues/1 -f body=AcmeCorp",
            "gh api repos/acme-user/{repo}/issues/1 -f body=AcmeCorp",
            "gh api repos/:owner/public-repo/issues/1 -f body=AcmeCorp",
            "gh api --hostname ghe.other.com repos/{owner}/{repo}/issues/1 -f body=AcmeCorp",
            "gh api repos/acme-user/private-repo/../public-repo/issues/1 -f body=AcmeCorp", cwd=self.priv)
        self.passed("gh api repos/{owner}/{repo}/issues/1 -f body=AcmeCorp",
                    "gh api repos/:owner/:repo/issues/1 -f body=AcmeCorp", cwd=self.priv)
        self.blocked("gh api repos/{owner}/{repo}/issues/1 -f body=AcmeCorp")

    def test_one_placeholder_is_not_looked_up(self):
        """`{owner}` を gh に渡すと、hook が動いている場所のリポジトリの値に置き換わる."""
        self.blocked("gh api repos/{owner}/private-repo/issues/1 -f body=AcmeCorp", cwd=self.priv)
        self.assertEqual([c for c in self.gh_calls() if "{owner}" in c], [])

    def test_placeholders_when_a_remote_points_to_another_host(self):
        self.git("config", "remote.origin.gh-resolved", "ghe.example.com/" + PRIV_SLUG, cwd=self.priv)
        self.blocked("gh api repos/{owner}/{repo}/issues/1 -f body=AcmeCorp", cwd=self.priv)


class FalseStopTest(CommandTableTest):
    """本文を送らないコマンドと、非公開宛てと分かるコマンドを止めない（#419）."""

    def setUp(self) -> None:
        super().setUp()
        self.work = self.make_repo("work", "git@github.com:acme-work/secret-app.git")

    def test_version_and_help(self):
        self.passed("gh --version", "gh --version | head -1", "gh --help", "gh -h", "gh pr edit --help",
                    "gh pr edit 1 --help 2>&1 | head", cwd=self.work)
        self.passed("gh gist create --help", "gh pr edit AcmeCorp --help")
        self.passed("gh pr create --help", cwd=self.plain)

    def test_help_that_does_not_stop_the_command(self):
        self.blocked(
            "gh pr edit 1 %s -t AcmeCorp -b --help" % PUB,
            "gh pr edit 1 %s --help=false -t AcmeCorp --help" % PUB,
            "gh pr edit 1 --help --help=false %s -t AcmeCorp" % PUB,
            "gh pr comment 1 %s -b AcmeCorp -- --help" % PUB,
            "gh pr comment 1 $X --help %s -b AcmeCorp" % PUB,
            "gh unknown AcmeCorp --help",
            "echo x | xargs gh unknown AcmeCorp")

    def test_event_listen(self):
        self.passed("gh event listen https://github.com/acme-user/AcmeCorp/pull/1")
        self.blocked("gh event send AcmeCorp", "echo x | xargs gh event listen AcmeCorp")
        self.fixture["aliases"] = {"event": "issue create %s -t t -b" % PUB}
        self._save_fixture()
        self.blocked("gh event listen AcmeCorp -b AcmeCorp")

    def test_a_variable_after_the_repository_name(self):
        tail = "pulls/1/comments/$id/replies -f body=AcmeCorp"
        self.passed("gh api repos/%s/%s" % (PRIV_SLUG, tail),
                    "gh api https://api.github.com/repos/%s/%s" % (PRIV_SLUG, tail),
                    "gh api repos/{owner}/{repo}/" + tail, cwd=self.priv)
        self.blocked(
            "gh api repos/%s/%s" % (PUB_SLUG, tail),
            "gh api repos/%s/pulls/1/comments/$id/replies -f body=clean" % PUB_SLUG,
            "gh api repos/%s$X/issues -f body=AcmeCorp" % PRIV_SLUG,
            "R=%s; gh api repos/$R/%s" % (PRIV_SLUG, tail),
            "gh api repos/$O/private-repo/issues -f body=AcmeCorp",
            "gh api repos/%s/../$X/issues -f body=AcmeCorp" % PRIV_SLUG,
            "gh api repos/{owner}/public-repo/" + tail,
            "GH_HOST=ghe.other.com gh api repos/%s/%s" % (PRIV_SLUG, tail),
            "for R in %s; do gh api repos/$R/%s; done" % (PUB_SLUG, tail), cwd=self.priv)
        self.blocked(*("gh api -X PATCH repos/%s/$X %s" % (PRIV_SLUG, f) for f in (
            "-f visibility=public", "-F private=false", '-f visibility="$V"', '-f "$F"', "--input body.json")),
            cwd=self.priv)
        self.passed('gh api repos/%s/$X -f body="$B"' % PRIV_SLUG, cwd=self.priv)

    def test_graphql_queries_with_variables_only_read(self):
        self.passed('gh api graphql -f query="{ search(query: \\"$q\\") { x } }"',
                    'gh api graphql -f query="query { x(a: \\"$q\\") { y } }" -F n="$N"')
        self.blocked(
            'gh api graphql -f query="mutation { a(b: \\"$q\\") }"', 'gh api graphql -f query="$Q"',
            'gh api graphql -f query="query A { x } $Q mutation B { y }"',
            'gh api graphql -f query="query A { x } $Q" -f operationName=B',
            'gh api graphql -f query="{ x } $Q" -f "$F"', 'gh api graphql -f query="{ x } $Q" "${ARGS[@]}"',
            'gh api graphql -f query="{ x } $Q" $EXTRA',
            'gh api graphql -f query="{ x } $Q" --input body.json')


class ArrayArgumentTest(CommandTableTest):
    """`gh … "${ARGS[@]}"` のように、配列でまとめて渡した引数."""

    CREATE = 'gh issue create "${A[@]}"'
    #: 中身の分からない配列
    UNREAD = "mapfile -t A < list; "

    def test_elements_are_checked_like_written_arguments(self):
        body = "A=(--title t --body AcmeCorp); "
        self.blocked(
            body + self.CREATE, body + "U=$(%s)" % self.CREATE, body + "timeout 5 " + self.CREATE,
            "A=(issue create -t t -b AcmeCorp); gh \"${A[@]}\"",
            "A=(create -t t -b AcmeCorp); gh issue \"${A[@]}\"",
            "A=(-f body=AcmeCorp); gh api repos/%s/issues \"${A[@]}\"" % PUB_SLUG,
            "A=(--title t); A+=(--body AcmeCorp); " + self.CREATE,
            "B=(--body AcmeCorp); A=(-t t \"${B[@]}\"); " + self.CREATE,
            "declare -a A=(-t t -b AcmeCorp); " + self.CREATE,
            "f() { local A=(-t t); A+=(-b AcmeCorp); %s; }; f" % self.CREATE,
            "A=(\n  -t t  # c (\n  -b \"$(cat <<'EOF'\n(AcmeCorp)\nEOF\n)\"\n)\n" + self.CREATE)
        self.passed(
            "A=(--title t --body ok); " + self.CREATE,
            "A=(-t t); unset A; A+=(-t t -b ok); " + self.CREATE,
            "A=(\n  -t t  # c (\n  -b \"$(cat <<'EOF'\n(ok)\nEOF\n)\"\n)\n" + self.CREATE,
            "A=(--state open); gh issue list \"${A[@]}\"",
            "A=(--paginate); gh api \"${A[@]}\" repos/%s/issues" % PUB_SLUG,
            "A=(origin main); git push \"${A[@]}\"")
        self.passed(body + self.CREATE, cwd=self.priv)

    def test_spellings_of_the_expansion(self):
        for ref in ('${A[@]}', '${A[*]}', '${A[@]+"${A[@]}"}', '"${A[@]:0}"', '$A', '${A}', '"$A[@]"', '"${(@)A}"'):
            self.blocked("A=(-b AcmeCorp); gh pr comment 1 " + ref)
        self.passed('A=(-b ok); gh pr comment 1 ${A[@]+"${A[@]}"}', 'A=(x); gh pr comment "${#A[@]}" -b ok')

    def test_elements_keep_the_value_at_the_assignment(self):
        self.blocked('X=AcmeCorp; A=(-b "$X"); X=ok; gh pr comment 1 "${A[@]}"',
                     'A=(-b "$X"); X=ok; gh pr comment 1 "${A[@]}"')
        self.passed('X=ok; A=(-b "$X"); X=AcmeCorp; gh pr comment 1 "${A[@]}"')

    def test_the_destination_inside_the_array(self):
        self.blocked("A=(%s -t t -b AcmeCorp); %s" % (PUB, self.CREATE), cwd=self.priv)
        self.passed("A=(-R %s -t t -b AcmeCorp); %s" % (PRIV_SLUG, self.CREATE),
                    "cd . && A=(-R %s -t t -b AcmeCorp)\n%s" % (PRIV_SLUG, self.CREATE))

    def test_arguments_added_under_a_condition(self):
        add = "A=(-t t -b %s); if test -f x; then A+=(%s); fi; " + self.CREATE
        self.blocked(add % ("ok", "-b AcmeCorp"),
                     "if x; then A=(-b ok); else A=(-b AcmeCorp); fi; gh pr comment 1 \"${A[@]}\"")
        self.passed(add % ("ok", '--label "$L"'))
        self.passed(add % ("AcmeCorp", '--label "$L"'), cwd=self.priv)
        self.blocked(add % ("AcmeCorp", PUB), cwd=self.priv)
        self.blocked(add % ("AcmeCorp", "-R " + PRIV_SLUG))

    def test_conditional_flags_that_would_hide_the_write(self):
        self.commit(self.repo, "fix: AcmeCorp")
        self.blocked(
            "A=(origin main); test -f x && A+=(--dry-run)\ngit push \"${A[@]}\"",
            "A=(-f body=AcmeCorp); test -f x && A+=(-X GET)\ngh api repos/%s/issues \"${A[@]}\"" % PUB_SLUG,
            "A=(-d AcmeCorp); test -f x && A+=(--private)\ngh repo create foo \"${A[@]}\"",
            "if x; then A=(status); else A=(push); fi; git \"${A[@]}\"")
        self.passed("A=(-d AcmeCorp --private); gh repo create foo \"${A[@]}\"")

    def test_a_conditional_endpoint_or_host(self):
        send = 'gh api "${A[@]}" -f body=AcmeCorp'
        self.blocked(
            "if x; then A=(repos/%s/issues); else A=(repos/%s/issues); fi; %s" % (PRIV_SLUG, PUB_SLUG, send),
            "A=(repos/%s/issues); if x; then A+=(--hostname ghe.other.com); fi; %s" % (PRIV_SLUG, send), cwd=self.priv)
        self.passed("A=(repos/%s/issues); if x; then A+=(-X POST -f body=AcmeCorp); fi; gh api \"${A[@]}\"" % PRIV_SLUG,
                    cwd=self.priv)
        self.passed("if x; then A=(repos/a/b); else A=(repos/c/d); fi; gh api \"${A[@]}\"")

    def leaky_repo(self):
        """公開リポジトリの main に、辞書の語を含む未公開のコミットを置く."""
        self.commit(self.repo, "fix: AcmeCorp")

    def test_an_array_first_assigned_after_an_operator_may_be_empty(self):
        self.leaky_repo()
        self.blocked('[ -n "$DRY" ] && A=(--dry-run); git push origin main "${A[@]}"',
                     '[ -n "$DRY" ] && A=--dry-run; git push origin main "${A[@]}"',
                     'test -f x && A=(-R %s); gh issue create -t t -b AcmeCorp "${A[@]}"' % PRIV_SLUG)
        self.passed('cd . && A=(pr list)\ngh "${A[@]}"', 'cd . && A=(gh pr list)\n"${A[@]}"')

    def test_a_conditional_command_name(self):
        send = " issue create -t t -b AcmeCorp"
        cmds = ('if [ -n "$DRY" ]; then G=(echo gh); else G=(gh); fi; "${G[@]}"' + send,
                'if [ -z "$DRY" ]; then G=(gh); else G=(echo gh); fi; "${G[@]}"' + send,
                'RUN=(); [ -n "$DRY" ] && RUN=(echo); "${RUN[@]}" gh' + send)
        self.blocked(*cmds)
        self.passed(*cmds, cwd=self.priv)
        self.passed('RUN=(echo); "${RUN[@]}" gh' + send)

    def test_a_heredoc_opened_on_the_line_of_a_multiline_array(self):
        self.blocked("cat > n.md <<'EOF' && A=(-b\nx\nEOF\nok)\ngh pr comment 1 -b AcmeCorp",
                     "cat > n.md <<'EOF' && A=(-F\nAcmeCorp\nEOF\nn.md)\ngh pr comment 1 \"${A[@]}\"")
        self.passed("cat > n.md <<'EOF' && A=(-F\nit's ) ok\nEOF\nn.md)\ngh pr comment 1 \"${A[@]}\"")

    def test_conditional_flags_that_change_what_is_sent(self):
        self.leaky_repo()
        self.git("branch", "clean", "origin/main", cwd=self.repo)
        # タグがきれいなうちは、`--tags` が渡らないときの HEAD だけが止まる理由になる
        self.blocked('A=(origin); [ -n "$X" ] && A+=(--tags); git push "${A[@]}"')
        self.git("tag", "-a", "v1", "-m", "AcmeCorp", "origin/main", cwd=self.repo)
        self.blocked(
            'A=(-t t -b ok); [ -n "$X" ] && A+=(-H clean); gh pr create "${A[@]}"',
            'A=(origin clean); [ -n "$X" ] && A+=(--tags); git push "${A[@]}"',
            'A=(origin); [ -n "$X" ] && A+=(--delete clean); git push "${A[@]}"',
            'A=(); [ -n "$X" ] && A+=(-C %s); git "${A[@]}" push origin main' % self.priv,
            'A=(); [ -n "$X" ] && A+=(%s); cd "${A[@]}"; git push origin main' % self.repo,
            'E=(env); [ -n "$X" ] && E+=(GH_REPO=%s); "${E[@]}" gh issue create -t t -b AcmeCorp' % PRIV_SLUG)
        self.passed('A=(origin clean); [ -n "$X" ] && A+=(--force-with-lease); git push "${A[@]}"')

    def test_a_declaration_without_a_value_leaves_an_empty_array(self):
        fn = 'mk() { %s; args+=(--title t); args+=(--body %s); gh issue create "${args[@]}"; }; mk'
        for declare in ("local -a args", "declare -a args", "local args", "typeset -a args"):
            self.passed(fn % (declare, "ok"))
            self.passed(fn % (declare, "AcmeCorp"), cwd=self.priv)
            self.blocked(fn % (declare, "AcmeCorp"))
        self.passed('mk() { local -a args; args+=(--title t); args+=(--body ok); gh pr create "${args[@]}"; }; mk',
                    'for t in a b; do declare -a A; A+=(-t t -b ok); %s; done' % self.CREATE, cwd=self.priv)
        self.blocked("A=(-b AcmeCorp); declare -a A; gh pr comment 1 \"${A[@]}\"")

    def test_changes_to_single_elements(self):
        self.leaky_repo()
        push, comment = ' git push origin main "${A[@]}"', ' gh pr comment 1 "${A[@]}"'
        self.blocked(
            "A=(--dry-run); unset 'A[0]';" + push, 'A=(--dry-run); A[${#A[@]}-1]=--tags;' + push,
            "A=(-b); A[${#A[@]}]=AcmeCorp;" + comment, "A=(-b ok); declare 'A[1]=AcmeCorp';" + comment,
            "A=(1 -b AcmeCorp); A=2; gh pr comment \"${A[@]}\"", "A=(-b); A+=AcmeCorp;" + comment,
            'X="-b AcmeCorp"; A=($X);' + comment)
        self.passed('A=(1 -b ok); A=2; gh pr comment "${A[@]}"')

    def test_a_bare_name_may_be_only_the_first_element(self):
        self.leaky_repo()
        self.blocked("A=(--force --dry-run); git push origin main $A",
                     "A=(--label=x -R %s); gh issue create -t t -b AcmeCorp $A" % PRIV_SLUG)

    def test_spellings_that_expand_to_nothing(self):
        self.leaky_repo()
        self.blocked("A=(--dry-run); git push origin main ${A[@]+}")
        self.passed('A=(-b ok); gh pr comment 1 ${A+"${A[@]}"}')

    def test_a_command_in_an_array_is_checked_where_it_is_assigned(self):
        send = "gh issue create -t t -b AcmeCorp"
        self.blocked('E=(GH_TOKEN=x %s); run "${E[@]}"' % send, 'C=(retry 3\n%s\n)\n"${C[@]}"' % send,
                     "C=(retry 3\n%s\n)" % send.replace(" -b", "\n -b"))

    def test_a_called_function_changes_the_array(self):
        self.leaky_repo()
        self.blocked('f() { A=(origin main); }; A=(--dry-run); f; git push "${A[@]}"',
                     'function f { unset A; }; A=(--dry-run); f; git push origin main "${A[@]}"',
                     'A=(--dry-run); f()\n{ git push origin main "${A[@]}" | cat; }; A=(); f',
                     'add() { A+=(-b AcmeCorp); }; A=(-t t); add; ' + self.CREATE)
        self.blocked("R=%s; f() { gh issue create -R $R -t t -b AcmeCorp; }; R=%s; f" % (PRIV_SLUG, PUB_SLUG))
        self.passed('add() { A+=(-b ok); }; A=(-t t); add; ' + self.CREATE,
                    'f() { f; }; f; A=(-t t -b ok); ' + self.CREATE)

    def test_too_many_combinations_keep_the_destination(self):
        parse = ("A=(); while [ $# -gt 0 ]; do case $1 in " +
                 " ".join('-%s) A+=(--label "$2");;' % c for c in "abcdefgh") + " %s esac; shift; done; ")
        send = 'gh issue create -t t -b AcmeCorp "${A[@]}"'
        self.passed(parse % "" + send, cwd=self.priv)
        self.blocked(parse % "" + send)
        self.blocked(parse % '-R) A+=(-R "$2");;' + send, cwd=self.priv)
        self.passed('mapfile -t F < l; gh issue comment 1 -b "x ${F[@]} y"', cwd=self.priv)

    def test_an_array_too_large_to_follow_names_a_repository_only_if_an_element_may(self):
        grow = "".join('[ -n "$L" ] && A+=(--label "l%d"); ' % k for k in range(8))
        start = "A=(-t t -b AcmeCorp); " + grow
        self.passed(start + self.CREATE, start + 'B=("${A[@]}"); gh issue create "${B[@]}"', cwd=self.priv)
        self.blocked('mapfile -t B < list; A=(-t t -b AcmeCorp "${B[@]}"); ' + grow + self.CREATE, cwd=self.priv)

    def test_a_growing_array_is_bounded(self):
        # gh も git も無いコマンドは、配列を読む前に通る
        self.passed("A=(x x); " + 'A=("${A[@]}" "${A[@]}"); ' * 30 + "gh pr list")

    def test_many_conditional_arguments(self):
        add = '[ -n "$L" ] && A+=(--label "l%d"); '
        self.passed("A=(-t t -b ok); " + "".join(add % k for k in range(6)) + self.CREATE)
        self.blocked("A=(-t t -b AcmeCorp); " + "".join(add % k for k in range(12)) + self.CREATE)

    def test_arrays_grown_in_a_loop(self):
        self.blocked("for i in 1 2; do gh pr comment 1 \"${A[@]}\"; A+=(-b AcmeCorp); done",
                     "for i in 1 2; do A+=(-b AcmeCorp); done; gh pr comment 1 \"${A[@]}\"",
                     "A=(-b ok); for i in 1 2; do read -ra A; A+=(-l x); done; gh pr comment 1 \"${A[@]}\"")
        self.passed('A=(-t t -b ok); for l in a b; do A+=(--label "$l"); done; ' + self.CREATE)

    def test_unknown_contents_stop_writes(self):
        self.blocked(*(self.UNREAD + c for c in (
            self.CREATE, 'gh "${A[@]}"', 'gh pr "${A[@]}"', 'git "${A[@]}"', 'gh project item-create 1 "${A[@]}"',
            'gh api repos/%s/issues "${A[@]}"' % PUB_SLUG)),
            "declare -A A=([a]=-b [b]=AcmeCorp); gh pr comment 1 \"${A[@]}\"",
            "A=(-b ok); bash -c 'gh pr comment 1 \"${A[@]}\"'")
        # 配列の中の --repo で宛先が変わりうる
        self.blocked(self.UNREAD + self.CREATE, cwd=self.priv)
        self.passed(self.UNREAD + "gh issue create -R %s \"${A[@]}\"" % PRIV_SLUG,
                    self.UNREAD + "gh api repos/%s/issues \"${A[@]}\"" % PRIV_SLUG)

    def test_a_plain_value_written_like_an_array(self):
        self.blocked('B=--body=AcmeCorp; gh issue create -t t -b ok "${B[@]}"')
        self.passed('B=--body=ok; gh issue create -t t "${B[@]}"')

    def test_an_unreadable_value_assigned_to_an_array_name(self):
        self.passed('A=(x); A=$(cat list); gh pr list "${A[@]}"')
        self.blocked('A=(-b ok); A=$(cat list); gh pr comment 1 "${A[@]}"')

    def test_an_empty_declared_array_does_not_settle_other_expansions(self):
        self.blocked('declare -a X; gh issue create %s -t t "${ARGS[@]:1}"' % PUB)

    def test_unknown_contents_do_not_stop_reads(self):
        self.passed(*(self.UNREAD + c for c in (
            '"${A[@]}"', 'gh pr list "${A[@]}"', 'git add "${A[@]}"', 'git "${A[@]}" status',
            'gh api -X GET repos/a/b "${A[@]}"')))


class FunctionCallTest(CommandTableTest):
    """同じコマンドの中で定義した関数の呼び出し（#846）."""

    COMMENT = 'gh issue comment 1 -b "$B"'

    def test_a_local_variable_does_not_replace_the_outer_one(self):
        self.blocked('show() { local title="sample"; echo "$title"; }\ntitle="AcmeCorp taiou"\nshow\n'
                     'gh issue create --title "$title" --body ok',
                     "show() { local R=%s; }; R=%s; show; gh issue create -R $R %s" % (PRIV_SLUG, PUB_SLUG, SEND))
        self.passed('log() {\n  local msg="$1"\n  echo "$msg" >&2\n}\nmsg="予約を追加"\nlog "start"\n'
                    'gh issue comment 1 --body "$msg"',
                    'log() { declare B=$1; B+=x; }; B=ok; log; ' + self.COMMENT,
                    'in() { B=x; }; log() { local B; in; }; B=ok; log; ' + self.COMMENT)

    def test_an_assignment_that_may_be_skipped_leaves_the_value_unknown(self):
        self.blocked('B="AcmeCorp"; soft() { [ -z "$X" ] && return; B="ok"; }; soft; ' + self.COMMENT,
                     'soft() { [ -z "$X" ] && return; B="ok"; }; B="AcmeCorp"; soft; ' + self.COMMENT,
                     "w() { [ -z \"$X\" ] && return; echo ok > b.md; }; echo AcmeCorp > b.md; w; gh issue comment 1 -F b.md")

    def test_an_assignment_that_outlives_the_call(self):
        self.blocked(*(form + "; B=ok; f; " + self.COMMENT for form in (
            "f() { B=AcmeCorp; }", "f() { B=AcmeCorp; local B=ok; }", "f() { test -f x && local B=ok; B=AcmeCorp; }",
            "f() { g; }; g() { B=AcmeCorp; }", "f() { if test -f x; then true; fi; B=AcmeCorp; }",
            "f() { declare -g B=AcmeCorp; }", "f() { B=ok; }; f() { B=AcmeCorp; }")))
        self.blocked('add() { local l=AcmeCorp; A+=(-b "$l"); }; l=ok; A=(); add; gh issue comment 1 "${A[@]}"',
                     'add() { read -ra A; }; f() { add; gh issue comment 1 "${A[@]}"; }; f')
        self.blocked('f() { local t="${B:=AcmeCorp}"; }; B=; f; ' + self.COMMENT,
                     "f() { local B=x; declare -g B=AcmeCorp; }; B=ok; f; " + self.COMMENT)
        self.passed("f() (B=x); B=ok; f; " + self.COMMENT, "f() ( for x in a; do B=$x; done ); B=ok; f; " + self.COMMENT,
                    'B=ok; f() { local B=x; }; f; ' + self.COMMENT, 'B=ok; f() { local B="$1"; }; f a; ' + self.COMMENT)

    def test_a_second_declaration_keeps_the_value(self):
        self.blocked(*(form % self.COMMENT for form in (
            "f() { local B=AcmeCorp; local B; %s; }; f", "f() { local B=AcmeCorp; local -r B; %s; }; f",
            "f() { for i in 1 2; do local B; %s; B=AcmeCorp; done; }; f", "B=AcmeCorp; local B; %s")))
        self.passed("f() { for i in 1 2; do local B; B=a; B+=b; %s; done; }; f; f" % self.COMMENT)

    def test_the_body_is_checked_with_the_values_at_the_call(self):
        post = "post() { %s; }; " % self.COMMENT
        self.blocked("B=ok; " + post + "B=AcmeCorp; post", "B=ok; " + post + "main() { local B=AcmeCorp; post; }; main",
                     "B=ok; " + post + "for i in 1 2; do post; B=AcmeCorp; done")
        self.blocked('f() { %s; [ "$1" ] && return; B=AcmeCorp; f x; }; B=ok; f' % self.COMMENT,
                     "B=ok; log() { true; }; " + post + "log a; " * 120 + "B=AcmeCorp; post",
                     "B=ok; " + post + "".join("B=ok%d; post; " % k for k in range(110)) + "B=AcmeCorp; post")
        self.passed("B=ok; " + post + "post; B=fine; post",
                    "B=ok; " + post + "".join("B=ok%d; post; " % k for k in range(110)))

    def test_a_relative_cd_in_a_function_is_followed_once(self):
        for name in ("web", "api"):
            (self.priv / name).mkdir()
        create = "gh pr create -t t -b ok"
        self.passed("lint() { (cd web && ls); }\nlint && " + create,
                    "lint() { (cd web && ls); }; lint; lint; " + create,
                    "ship() { (cd web && %s); }; ship; ship" % create,
                    "ship() { %s; }; (cd web && ls); (cd api && ls); ship" % create, cwd=self.priv)

    def test_a_cd_in_a_called_function_moves_the_destination(self):
        post, to = "post() { gh issue comment 1 -b AcmeCorp; }; ", "enter() { cd %s; }; "
        for call in ("enter; post", "main() { enter; post; }; main", "cd . ; enter; post", "(enter; post)"):
            self.blocked(post + to % self.repo + call, to % self.repo + post + call, cwd=self.priv)
            self.passed(to % self.priv + "main() { enter; gh issue comment 1 -b AcmeCorp; }; " + call.replace("post", "main")
                        if "main" not in call else "true")
        self.blocked(to % self.repo + "cd %s; enter; gh issue comment 1 -b AcmeCorp" % self.priv,
                     post + "git clone https://github.com/a/b new; cd new; post",
                     post + 'cd "$X"; post', cwd=self.priv)
        self.passed(post + "(cd %s && git log); post" % self.repo, cwd=self.priv)

    def test_a_cd_that_may_be_skipped_leaves_the_destination_unknown(self):
        (self.priv / "web").mkdir()
        send, enter = "; gh issue comment 1 -b AcmeCorp", "f() { cd %s || return 1; }; cd %s; " % (self.priv, self.repo)
        self.blocked(*(enter + call + send for call in ('[ "$X" ] && f', "f | cat", "(f)", "x=$(f)", "(f%s)" % send)),
                     "f() { [ \"$X\" ] && return; cd %s; }; f%s" % (self.priv, send),
                     "f() { if x; then cd %s; fi; }; f%s" % (self.priv, send))
        self.passed(enter + "f" + send, enter + "f && true" + send, enter + "(f%s)" % send,
                    enter + "if f; then true" + send + "; fi", enter + "if ! f; then exit 1; fi" + send,
                    enter + '[ "$X" ] && { f%s; }' % send, enter + "for i in 1 2; do f%s; done" % send,
                    "f() { cd %s || return 1; (cd web && ls); cd web; }; f%s" % (self.priv, send),
                    enter + "{ f; }" + send,
                    "f() { usage() { return 1; }; (cd web || return 1); cd %s; }; f%s" % (self.priv, send),
                    "(f() { cd %s; }; main() { f%s; }; main)" % (self.priv, send))
        self.git("worktree", "add", "-q", str(self.tmp / "wt"), cwd=self.priv)
        self.passed("f() { [ -d web ] || return; cd %s; }; f%s" % (self.tmp / "wt", send), cwd=self.priv)
        self.passed("f() { [ -d web ] || return; cd web && ls; }; if x; then f; fi" + send, cwd=self.priv)

    def test_a_cd_in_a_subshell_or_a_definition_does_not_stay(self):
        (self.repo / "web").mkdir()
        write = "echo %s > b.md; "
        for before in ("(cd web && ls); log() { true; }; ", "log() { (cd web && ls); }; ", "go() { cd web; }; log() { true; }; "):
            self.passed(before + write % "ok" + "log; gh issue comment 1 -F b.md")
            self.blocked(before + write % "AcmeCorp" + "log; gh issue comment 1 -F b.md")
        self.blocked("(cd %s); gh issue comment 1 -b AcmeCorp" % self.priv,
                     "(cd %s; f() (ls)); gh issue comment 1 -b AcmeCorp" % self.priv,
                     "w() { (cd web; echo AcmeCorp > b.md); }; echo ok > web/b.md; w; gh issue comment 1 -F web/b.md")

    def test_parentheses_inside_a_substitution_do_not_close_the_outer_subshell(self):
        inner = ("T=$(echo a; (echo b))", 'T="$(echo a; (echo b))"', "T=$(if [[ $b =~ ^(feat|fix) ]]; then echo f; fi)",
                 "cat <( (ls) )", "T=$(case $b in a) echo a;; esac; (echo b))", "T=$(f() { (ls); }; f)",
                 "T=$(echo $(echo a; (echo b)); (echo c))", "T=$( (echo a) | (cat) )",
                 "T=$(for i in 1; do case $i in 1) echo a;; esac done)", "T=$({ case 1 in 1) echo a;; esac })",
                 "T=$(case 1 in esac)", "T=$([[ $b =~ [(] ]] && echo b)", "T=$([[ $b =~ ^[^)]+$ ]] && (ls))",
                 "[[ $b =~ ^feat[(]([a-z]+)[)] ]]", "[[ $b =~ ^(a|b)[(](a|b)[)]: && ( -n $b || $b == x ) ]]",
                 "T=$([[ $b =~ ([(][^)]*[)]) ]]; (ls))", "if [[ ! $b =~ [)] ]]; then (ls); fi",
                 "[[ ( $a == x\n|| $b == y ) && -n $c ]]", "[[ -n $a && (\n$b == x || $b == y\n) ]]", "[[ -n $a ]]\\\n && (ls)", "T=$(case 1 in esac; (ls))", "T=$(case $b in +([0-9])) echo a;; esac; (ls))",
                 "T=$(case $b in @(a|(b))) echo a;; *) ls;; esac; (ls))")
        for cmd in inner:
            form = "(cd %s && " + cmd + "; gh issue comment 1 -b AcmeCorp)"
            self.blocked(form % self.repo, cwd=self.priv)
            self.blocked((form % self.priv).replace("; gh", "); (gh"))
            self.passed(form % self.priv)
        send = "gh issue comment 1 -b AcmeCorp"
        self.blocked(*(form % send for form in (
            "case $b in @('('|a)) %s;; esac", 'case $b in @(a|"(")) %s;; *) ls;; esac', 'case $b in +([^"("])) %s;; esac',
            "[[ -n $b ]]\\\n| %s", "[[ -n $b ]] | %s", "[[ $b =~ (#[0-9]+) ]]\necho a | %s\n[[ -n $c ]]",
            "[[ $b =~ (fix|#[0-9]+) ]] && %s", "[[ $b =~ ^([a-z]+)/([a-z]+)#([0-9]+)$ ]]\necho a | %s\n[[ -n $c ]]",
            "[[ -n $a && # c (\n-n $b ]] && %s", "[[ -n $b\n%s", "[[ -n $b | %s",
            "T=$(case $b in @('('|a)) %s;; esac)", "case $b in @($(%s)|a)) ls;; esac", "case $b in @(a\\(|b)) %s;; esac")))
        self.passed("case $b in @(')'|a)) ls;; esac; gh issue comment 1 -b ok",
                    "[[ $b =~ (#[0-9]+) ]] && gh issue comment 1 -b ok",
                    "[[ $b =~ ^([a-z]+)/([a-z]+)#([0-9]+)$ ]] && gh issue comment 1 -b ok",
                    "T=$([[ $b =~ [(] ]] && echo b); gh issue comment 1 -b ok")
        self.passed("[[ $b =~ ^(ls|gh issue create -b AcmeCorp) ]]; ls")
        self.passed("\n".join(["T=$([[ $b =~ [(] ]] && echo b)"] * 40 + ["git status"]))

    def test_a_group_that_runs_in_its_own_shell_does_not_move_the_destination(self):
        enter, send = "enter() { cd %s; }; " % self.priv, "; gh issue comment 1 -b AcmeCorp"
        self.blocked(*(enter + form + send for form in (
            "{ enter; make; } 2>&1 | tail -5", "{ enter; } & true", "{ enter; } | cat", "{ { enter; }; make; } | cat",
            "if enter; then make; fi 2>&1 | tail -5", "while enter; do break; done | cat", "{ make; enter; } | cat",
            "make | { enter; }", "{ enter | cat; }", "if enter | cat; then make; fi", "{ if enter; then make; fi; } | cat",
            "make | if enter; then ls; fi", "{ enter; } |& cat", "{ make && enter; }",
            "{ enter; } && true & true", "enter && true & true", "enter || true & true", 'eval "enter" && true & true', "true && { enter; } && true & true",
            "if enter; then ls; fi && true & true", "main() { { enter; } && true & }; main")),
            enter + "main() { enter | tee log%s; }; main" % send, enter + "main() { { enter; } | cat%s; }; main" % send,
            enter + "main() { enter & gh issue comment 1 -b AcmeCorp; }; main",
            "main() { cd %s | cat%s; }; main" % (self.priv, send),
            enter + "{ { true && { enter; }%s; }; }" % send)
        self.passed(*(enter + form for form in (
            "{ echo a; enter; }" + send, "{ echo a; { echo b; enter; }; }" + send, "{ make | cat; enter; }" + send,
            "{ enter%s; } 2>&1 | tail -5" % send, "if echo a; enter; then make; fi" + send,
            "ls | { enter%s; }" % send, "ls | if enter%s; then ls; fi" % send, "ls | while enter; do true%s; done" % send,
            "enter && true%s & true" % send.replace(";", " &&"), "true & enter" + send,
            "{ enter; } 2>&1" + send, "{ enter; } && make | cat" + send)))

    def test_nested_calls_are_not_too_deep(self):
        self.passed('root() { echo "$(cd "$(dirname "$0")" && pwd)"; }\nconf() { echo "$(root)/conf"; }\n'
                    'load() { c=$(conf); cat "$c"; }\nload\ngit log --oneline -3',
                    "f0() { true; }; " + "".join("f%d() { x=$(f%d); }; " % (k + 1, k) for k in range(12)) + "f12",
                    "f0() { true; }; " + "".join("f%d() { f%d; f%d; }; " % (k + 1, k, k) for k in range(20)) + "f20",
                    "f0() { B=x; }; " + "".join("f%d() { f%d; f%d; }; " % (k + 1, k, k) for k in range(25)) + "f25")

    def test_appending_to_a_declared_variable(self):
        fn = 'post() {\n  %s\n  body="## 概要"\n  body+=" %s"\n  gh issue comment 1 --body "$body"\n}\npost'
        for declare in ("local body", "declare body", "typeset body", "local a body"):
            self.passed(fn % (declare, "item"))
            self.blocked(fn % (declare, "AcmeCorp"))
        self.passed('post() { local B; B+=ok; %s; }; post' % self.COMMENT)


class ExecutionFormTest(PublicLeakBase):
    """gh / git の呼び方を変えてもすり抜けない."""

    def test_wrappers_and_paths(self):
        for head in ("env gh", "command gh", "/opt/homebrew/bin/gh", "\\gh", '"g"h', "g''h",
                     "nohup gh", "timeout 5 gh", "FOO=1 gh", "exec gh", "time gh", "env -i gh",
                     "sudo -u me gh", "nice -n 5 gh"):
            cmd = "%s issue create %s -t t -b AcmeCorp" % (head, PUB)
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_gh_aliases(self):
        self.fixture["aliases"] = {"ic": "issue create", "co": "pr checkout",
                                   "post": "!gh issue create -R acme-user/public-repo -t t -b AcmeCorp"}
        self._save_fixture()
        self.assertBlocked(self.bash("gh ic %s -t t -b AcmeCorp" % PUB))
        self.assertBlocked(self.bash("gh post"))
        self.assertPassed(self.bash("gh co 12"))

    def test_shell_aliases_receive_the_assignment_before_the_command(self):
        self.fixture["aliases"] = {"notify": "!gh issue create -t t -b AcmeCorp"}
        self._save_fixture()
        self.git("config", "alias.notify", "!gh issue create -t t -b AcmeCorp", cwd=self.priv)
        for cmd in ("gh notify", "git notify"):
            with self.subTest(cmd=cmd):
                self.assertPassed(self.bash(cmd, cwd=self.priv))
                self.assertBlocked(self.bash("GH_REPO=%s %s" % (PUB_SLUG, cmd), cwd=self.priv))

    def test_xargs_and_find_exec(self):
        (self.plain / "b.md").write_text("AcmeCorp\n", encoding="utf-8")
        for cmd, why in (("echo 1 | xargs -I{} gh issue comment {} %s --body AcmeCorp" % PUB, "辞書"),
                         ("echo AcmeCorp | xargs gh issue comment 1 %s --body" % PUB, "xargs の入力"),
                         ("find %s -name b.md -exec gh issue comment 1 %s --body-file {} \\;"
                          % (self.plain, PUB), "find -exec")):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd), why)

    def test_nested_shells_and_eval(self):
        for cmd in ("bash -c 'gh issue create %s -t t -b AcmeCorp'" % PUB,
                    "sh -lc \"gh issue create %s -t t -b AcmeCorp\"" % PUB,
                    "eval \"gh issue create %s -t t -b AcmeCorp\"" % PUB,
                    "bash <<'EOF'\ngh issue create %s -t t -b AcmeCorp\nEOF" % PUB,
                    "echo \"$(gh issue create %s -t t -b AcmeCorp)\"" % PUB):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_inline_interpreter_scripts_are_unresolvable(self):
        cmd = "python3 -c \"import subprocess; subprocess.run(['gh', 'issue', 'create', '-b', x])\""
        self.assertBlocked(self.bash(cmd))
        # プロセスを起動しない解析スクリプトは止めない（字面に gh / git push があるだけ）
        self.assertPassed(self.bash("python3 - <<'EOF'\nprint('git push の回数を数える')\nEOF"))

    def test_backticks_spawn_only_in_languages_that_run_them(self):
        # #619: 素のバッククォートでコマンドを起動するのは ruby・perl・php だけ。js 系は `$` タグ付きの
        # テンプレートだけが起動になる。ほかの言語の Markdown のバッククォート・テンプレート文字列を起動と読まない
        quiet = (
            "python3 - <<'EOF'\nfrom pathlib import Path\np = Path('brief.md')\n"
            "p.write_text(p.read_text().replace('`gh pr create` を使う', '`gh pr create --fill` を使う'))\nEOF",
            # シェルのダブルクォートの中のバッククォートはシェルのコマンド置換になるので、シングルクォートで渡す
            "python3 -c 'print(\"`gh issue create` と `git push` の説明\")'",
            "node -e 'console.log(`gh pr create を ${n} 回`)'",
            "deno eval 'const s = `gh issue list`; console.log(s.length)'",
            "pwsh -c 'Write-Output \"gh pr create`n git push\"'",
            # 書式指定子の "%x" は ruby の %x( ) と違い起動ではない
            "ruby -e 'puts \"%x\" % 255 # gh issue の数'",
            "perl -e 'printf(\"%x\", 1); # git push の回数'",
            "php -r 'printf(\"%x\", 255); // gh pr create の説明'",
        )
        for cmd in quiet:
            with self.subTest(cmd=cmd):
                self.assertPassed(self.bash(cmd))
        loud = (
            "ruby -e '`gh issue create -t t -b x`'",
            "ruby -e 'puts %x(gh pr create --fill)'",
            "ruby -e 'puts %x{git push origin HEAD}'",
            "ruby -e 'puts %x[gh issue create -t t -b x]'",
            "bun -e 'await Bun.$`gh issue create -t t -b x`'",
            "node -e 'const {$} = require(\"zx\"); $`git push origin HEAD`'",
            "perl -e 'print `gh pr create --fill`'",
            "perl -e 'my $o = qx{gh issue create -t t -b x}'",
            "php -r 'echo `gh api repos/o/r/issues -f title=t`;'",
            "ruby - <<'EOF'\n`git push origin main`\nEOF",
        )
        for cmd in loud:
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_inline_scripts_that_spawn_gh_stay_blocked(self):
        for cmd in (
            "python3 - <<'EOF'\nimport subprocess\n# `gh` で起票する\n"
            "subprocess.run(['gh', 'issue', 'create', '-t', 't', '-b', 'x'])\nEOF",
            "python3 -c \"import os; os.system('git push origin HEAD')\"",
            "node -e 'require(\"child_process\").execSync(`gh pr create --fill`)'",
            "osascript -e 'do shell script \"gh issue create -t t -b x\"'",
        ):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_php_and_lua_spawn_functions(self):
        # #651: php の shell_exec / passthru / proc_open と lua の os.execute も起動とみなす
        for cmd in (
            "php -r 'shell_exec(\"gh issue create -t t -b x\");'",
            "php -r 'passthru(\"git push origin HEAD\");'",
            "php -r '$p = proc_open(\"gh pr create --fill\", [], $pipes);'",
            "lua -e 'os.execute(\"gh issue create -t t -b x\")'",
        ):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))
        for cmd in (
            "php -r 'echo \"gh pr create の説明\";'",
            "lua -e 'print(\"git push の回数\")'",
            "php -r 'echo \"shell_exec は使わない\";'",
            "lua -e 'os.execute(\"ls\")'",
        ):
            with self.subTest(cmd=cmd):
                self.assertPassed(self.bash(cmd))

    def test_pwsh_runs_its_argument_as_a_command(self):
        # #651: pwsh の -c の引数はそのままコマンド。文の先頭の gh / git push と Start-Process・iex を起動とみなす
        for cmd in (
            "pwsh -c \"gh issue create -t t -b x\"",
            "pwsh -NoProfile -Command 'Write-Output start; gh pr create --fill'",
            "pwsh -c 'git push origin HEAD'",
            "pwsh -c '& gh issue create -t t -b x'",
            "pwsh -c '& \"gh\" issue create -t t -b x'",
            "pwsh -c 'if ($true) { gh issue create -t t -b x }'",
            "pwsh -c 'Write-Output a && gh pr create --fill'",
            "pwsh -c 'Get-Date | gh issue create -t t -F -'",
            "pwsh -c - <<'EOF'\ngh issue create -t t -b x\nEOF",
            "pwsh -c '$r = gh issue create -t t -b x'",
            "pwsh -c '$out = git push origin HEAD 2>&1'",
            "pwsh -c 'try { $u = gh pr create --fill } catch { }'",
            "pwsh -c '/usr/bin/git push origin HEAD'",
            "pwsh -c 'Start-Process gh -ArgumentList \"pr create --fill\" -Wait'",
            "pwsh -c 'Invoke-Expression \"gh issue create -t t -b x\"'",
            "pwsh -c 'iex \"git push origin HEAD\"'",
            "pwsh -c '\"gh pr create --fill\" | iex'",
            "pwsh -c '[Diagnostics.Process]::Start(\"gh\", \"pr create --fill\")'",
            "pwsh -c 'saps gh -ArgumentList \"pr create --fill\"'",
            "pwsh -c '& \"C:/Program Files/GitHub CLI/gh.exe\" issue create -t t -b x'",
            "pwsh -c 'gh.exe issue create -t t -b x'",
            "pwsh -c 'Gh issue create -t t -b x'",
            "pwsh -c 'Git push origin HEAD'",
            "pwsh.exe -c 'gh issue create -t t -b x'",
            "powershell -Command 'gh issue create -t t -b x'",
            "powershell.exe -NoProfile -Command 'git push origin HEAD'",
        ):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))
        for cmd in (
            "pwsh -c 'Write-Output (\"gh pr create\")'",
            "pwsh -c 'Get-Content a.md | Select-String \"gh issue create\"'",
            "pwsh -c '$s = \"git push origin main\"; Write-Output $s.Length'",
            "pwsh -c 'Write-Output x; # git push は後で'",
            "pwsh -c 'git log -1; Write-Output \"git push\"'",
            "pwsh -c 'Write-Output \"github issue\"; ghost push'",
            "pwsh -c 'Write-Output \"cmd=gh issue list\"'",
            "pwsh -c 'Write-Output \"next = git push origin\"'",
            "pwsh -c 'Write-Output \"iex で gh issue create を呼ぶ説明\"'",
            "pwsh -c 'Write-Output \"Start-Process docs: gh pr create\"'",
        ):
            with self.subTest(cmd=cmd):
                self.assertPassed(self.bash(cmd))

    def test_ruby_and_perl_system_without_parentheses(self):
        # 括弧なしの system "…" / exec "…"（変数・qw・%w の引数も）と、python の os.exec*・R の system2・
        # php の pcntl_exec・JXA の doShellScript も起動とみなす
        for cmd in (
            "perl -e '$c = \"gh issue create -t t -b x\"; system $c'",
            "perl -e 'system qw(gh issue create -t t -b x)'",
            "perl -e 'exec { \"gh\" } \"gh\", \"issue\", \"create\"'",
            "ruby -e 'system %w[gh issue create -t t -b x]'",
            "Rscript -e 'system2(\"gh\", c(\"issue\", \"create\"))'",
            "php -r 'pcntl_exec(\"/usr/bin/gh\", [\"issue\", \"create\"]);'",
            "osascript -l JavaScript -e 'app.doShellScript(\"gh pr create --fill\")'",
            "ruby -e 'system \"gh issue create -t t -b x\"'",
            "perl -e 'system \"gh pr create --fill\"'",
            "ruby -e 'exec \"git push origin HEAD\"'",
            "python3 -c \"import os; os.execvp('gh', ['gh', 'issue', 'create'])\"",
        ):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))
        for cmd in (
            "ruby -e 'puts \"systemd と gh issue の話\"'",
            "perl -e 'print \"execute git push later\"'",
            "python3 -c 'msgs = [{\"role\": \"system\", \"content\": \"run gh pr create later\"}]; print(msgs)'",
            "python3 -c 'd = {}; print(d.get(\"type\") == \"system\" and \"gh pr create\" in str(d))'",
        ):
            with self.subTest(cmd=cmd):
                self.assertPassed(self.bash(cmd))

    def test_exe_suffix_of_gh_and_git(self):
        # Git Bash・WSL では gh.exe / git.exe の名前でも呼べる
        self.assertBlocked(self.bash("gh.exe issue create %s -t t -b AcmeCorp" % PUB))
        self.assertPassed(self.bash("gh.exe issue create %s -t t -b hello" % PUB))

    def test_versioned_interpreter_names(self):
        # #651: 末尾の版を外してから INTERPRETERS と言語ごとの起動の書き方を引く
        for cmd in (
            "ruby3.3 -e '`gh issue create -t t -b x`'",
            "perl5.34 -e 'print `gh pr create --fill`'",
            "php8.2 -r 'echo `gh api repos/o/r/issues -f title=t`;'",
            "python3.12 -c \"import os; os.system('git push origin HEAD')\"",
            "lua5.4 -e 'os.execute(\"git push origin HEAD\")'",
            "/usr/local/bin/ruby3.3 -e '`git push origin main`'",
        ):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))
        for cmd in (
            "ruby3.3 -e 'puts \"%x\" % 255 # gh issue の数'",
            "perl5.34 -e 'printf(\"%x\", 1); # git push の回数'",
            "node18 -e 'console.log(`gh pr create`)'",
            "python3.12 -c 'print(\"`gh issue create` の説明\")'",
            "md5 -s 'git push origin main'",
        ):
            with self.subTest(cmd=cmd):
                self.assertPassed(self.bash(cmd))

    def test_dynamic_command_names(self):
        self.assertBlocked(self.bash("G=gh; $G issue create %s -t t -b AcmeCorp" % PUB))
        self.assertBlocked(self.bash("\"$(command -v gh)\" issue create %s -t t -b clean" % PUB))

    def test_run_in_terminal_is_inspected_like_bash(self):
        res = self.tool("mcp__terminal__run_in_terminal",
                        {"command": "gh issue create %s -t t -b AcmeCorp" % PUB})
        self.assertBlocked(res)
        (self.plain / "b.md").write_text("AcmeCorp\n", encoding="utf-8")
        res = self.tool("mcp__terminal__run_in_terminal",
                        {"command": "gh issue create %s -t t -F b.md" % PUB, "cwd": str(self.plain)})
        self.assertBlocked(res)
        self.assertPassed(self.tool("mcp__terminal__run_in_terminal", {"command": "npm run dev"}))


class PushTest(PublicLeakBase):
    """git push は rev-list の範囲の追加行・メッセージ・ファイル名・ref 名・tag を見る."""

    def test_clean_push_passes(self):
        self.commit(self.repo, "feat: きれい")
        self.assertPassed(self.bash("git push"))

    def test_commit_message(self):
        self.commit(self.repo, "fix: AcmeCorp 向けの修正")
        self.assertBlocked(self.bash("git push origin main"), "メッセージ")

    def test_added_line_reports_the_file_line(self):
        self.commit(self.repo, "feat: x", "src.txt", "a\nb\nProjectFalcon\n")
        res = self.bash("git push")
        self.assertBlocked(res, "3 行目")

    def test_file_name_is_checked_and_masked(self):
        self.commit(self.repo, "feat: x", "acmecorp-notes.txt", "x\n")
        res = self.bash("git push")
        self.assertBlocked(res, "ファイルの名前")
        self.assertNotIn("notes.txt", res.stderr, "語を含むパスを伏せていない")

    def test_branch_name(self):
        self.git("checkout", "-qb", "feature/acmecorp-1", cwd=self.repo)
        self.commit(self.repo, "feat: x")
        self.assertBlocked(self.bash("git push -u origin feature/acmecorp-1"))

    def test_own_team_ids_in_the_branch_and_message_pass_when_allowed(self):
        self.git("checkout", "-qb", "fix/ZZT-83-timeout", cwd=self.repo)
        self.commit(self.repo, "fix: timeout を直す（ZZT-83・ZZT-78）")
        cmd = "git push -u origin fix/ZZT-83-timeout"
        self.assertBlocked(self.bash(cmd), "チーム形式")
        self.set_config(allowed_id_prefixes=["ZZT"])
        self.assertPassed(self.bash(cmd))

    def test_tags(self):
        self.git("tag", "-a", "v1", "-m", "release for AcmeCorp", cwd=self.repo)
        for cmd in ("git push --tags", "git push --follow-tags", "git push --mirror",
                    "git push origin tag v1", "git push origin refs/tags/v1"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_tags_already_on_the_remote_are_not_rescanned(self):
        """`--follow-tags` のたびに公開済みの古い tag を蒸し返さない（remote に同名 tag がある）."""
        bare = self.tmp / "bare.git"
        self.git("init", "-q", "--bare", str(bare), cwd=self.tmp)
        self.git("tag", "-a", "v0", "-m", "old release for AcmeCorp", cwd=self.repo)
        self.git("push", "-q", str(bare), "refs/tags/v0", cwd=self.repo)
        self.git("remote", "add", "mirror", str(bare), cwd=self.repo)
        self.git("remote", "set-url", "--push", "mirror", "git@github.com:acme-user/public-repo.git",
                 cwd=self.repo)
        self.git("fetch", "-q", "mirror", cwd=self.repo)
        self.assertPassed(self.bash("git push mirror main --follow-tags"))
        self.git("tag", "-a", "v1", "-m", "new release for AcmeCorp", cwd=self.repo)
        self.assertBlocked(self.bash("git push mirror main --follow-tags"))

    def test_author_email(self):
        self.git("config", "user.email", "dev@acmecorp.example", cwd=self.repo)
        self.commit(self.repo, "feat: x")
        self.assertBlocked(self.bash("git push"))

    def test_git_dash_c_and_aliases(self):
        self.commit(self.repo, "fix: AcmeCorp")
        self.assertBlocked(self.bash("git -C %s push" % self.repo, cwd=self.plain))
        self.git("config", "alias.p", "push", cwd=self.repo)
        self.assertBlocked(self.bash("git p"))
        self.git("config", "alias.sp", "!git push origin main", cwd=self.repo)
        self.assertBlocked(self.bash("git sp"))

    def test_push_to_a_gist_remote_is_checked(self):
        self.git("remote", "add", "g", "https://gist.github.com/0123abcd.git", cwd=self.priv)
        self.commit(self.priv, "AcmeCorp")
        self.assertBlocked(self.bash("git push g main", cwd=self.priv))

    def test_commit_and_push_in_one_command_is_blocked(self):
        res = self.bash("git add -A && git commit -m x && git push")
        self.assertBlocked(res, "前段")

    def test_loops_functions_and_coprocs_before_a_push_still_block(self):
        """予約語の前段は止めたままにする（GitHub issue #419。2026-11-29 決定）.

        予約語を剥がすと m1 の誤検出 3 件は消えるが、繰り返し実行される本体での読み書き・ループ変数の
        上書き・`function` や `coproc` の名前が SAFE_COMMANDS に当たる形を、それぞれ別に扱わないと素通りする。
        """
        self.commit(self.repo, "feat: きれい")
        (self.plain / "ok.md").write_text("きれい\n", encoding="utf-8")
        (self.plain / "leak.md").write_text("AcmeCorp\n", encoding="utf-8")
        (self.plain / "src.md").write_text("AcmeCorp\n", encoding="utf-8")
        (self.plain / "b.md").write_text("きれい\n", encoding="utf-8")
        p = self.plain
        for cmd in ("for f in a; do git commit --allow-empty -m x; done; git push origin main",
                    "if true; then git commit --allow-empty -m x; fi; git push origin main",
                    "function echo { git commit --allow-empty -m x; }; echo; git push origin main",
                    "coproc echo { git commit --allow-empty -m x; }; git push origin main",
                    "for i in 1 2; do git push origin main; git commit --allow-empty -m x; done",
                    "for i in 1 2; do gh issue create %s -t t --body-file %s/b.md; cat %s/src.md > %s/b.md; done"
                    % (PUB, p, p, p),
                    "b=%s/ok.md; for b in %s/leak.md; do gh issue create %s -t t --body-file \"$b\"; done"
                    % (p, p, PUB),
                    "b=%s/ok.md; time for b in %s/leak.md; do gh issue create %s -t t --body-file \"$b\"; done"
                    % (p, p, PUB)):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd))

    def test_git_merge_tree_before_a_push_passes(self):
        """`git merge-tree` は ref も作業ツリーも変えない（GitHub issue #419。m1 で 4 件）."""
        self.commit(self.repo, "feat: きれい")
        self.assertPassed(self.bash(
            "git merge-tree --write-tree origin/main HEAD >/dev/null && echo ok; git push origin main"))

    def test_scan_limit_blocks(self):
        self.set_config(max_push_commits=1)
        self.commit(self.repo, "a")
        self.commit(self.repo, "b", "g.txt")
        self.assertBlocked(self.bash("git push"), "上限")

    def test_binary_content_is_not_scanned_but_its_name_is(self):
        (self.repo / "img.bin").write_bytes(b"\x00\x01AcmeCorp\x00")
        self.git("add", "-A", cwd=self.repo)
        self.git("commit", "-qm", "bin", cwd=self.repo)
        self.assertPassed(self.bash("git push"))

    def test_gh_pr_create_pushes_the_head_branch(self):
        self.commit(self.repo, "fix: AcmeCorp")
        self.assertBlocked(self.bash("gh pr create -t t -b clean"))

    def test_gh_pr_create_after_an_opaque_command(self):
        """前段が commit を作りうるなら、hook の時点の履歴では push される範囲を決められない."""
        self.assertPassed(self.bash("gh pr create -t t -b clean"))
        self.assertBlocked(self.bash("make release && gh pr create -t t -b clean"), "前段")

    def test_repo_create_public_with_source_push(self):
        self.commit(self.priv, "fix: AcmeCorp")
        self.assertBlocked(self.bash(
            "gh repo create acme-user/new --public --source . --push", cwd=self.priv))
        self.assertPassed(self.bash(
            "gh repo create acme-user/new --private --source . --push", cwd=self.priv))

    def test_repo_visibility_change_to_public_is_always_blocked(self):
        self.assertBlocked(self.bash("gh repo edit acme-user/private-repo --visibility public "
                                     "--accept-visibility-change-consequences"), "公開に切り替える")
        self.assertBlocked(self.bash("gh api -X PATCH repos/acme-user/private-repo -F private=false"))

    def test_repo_sync_from_a_private_source(self):
        self.assertBlocked(self.bash(
            "gh repo sync acme-user/public-repo --source acme-user/private-repo"))

    def test_deadline_blocks_instead_of_timing_out(self):
        """hook の timeout は「止めずに通る」ので、その前に自分で打ち切って止める."""
        slow = self.tmp / "slowbin"
        slow.mkdir()
        real_git = shutil.which("git")
        _write_exec(slow / "git", '#!/bin/sh\nif [ "$1" = "log" ]; then exec sleep 5; fi\nexec %s "$@"\n' % real_git)
        self.set_config(deadline_seconds=1.0)
        self.commit(self.repo, "feat: x")
        res = self.bash("git push", _env={"PATH": "%s:%s:%s" % (slow, self.bin, os.environ["PATH"])})
        self.assertBlocked(res, "秒以内")

    def slow_toplevel(self, seconds: float) -> dict:
        """`git rev-parse --show-toplevel` だけを遅らせる PATH（負荷で git が遅れた状況の再現）."""
        slow = self.tmp / "slowbin"
        slow.mkdir()
        _write_exec(slow / "git", '#!/bin/sh\nif [ "$1 $2" = "rev-parse --show-toplevel" ]; then sleep %s; fi\n'
                                  'exec %s "$@"\n' % (seconds, shutil.which("git")))
        return {"PATH": "%s:%s:%s" % (slow, self.bin, os.environ["PATH"])}

    def test_a_git_call_cut_short_by_the_deadline_is_reported_as_the_deadline(self):
        # 締め切り 1 秒だと rev-parse に許すのは 0.5 秒。rc=None で返すと「git リポジトリの外」で止めていた
        self.set_config(deadline_seconds=1.0)
        self.commit(self.repo, "feat: x")
        res = self.bash("git push", _env=self.slow_toplevel(0.7))
        self.assertBlocked(res, "秒以内")
        self.assertNotIn("git リポジトリの外", res.stderr)

    def test_a_git_call_past_its_own_timeout_is_not_the_deadline(self):
        # 締め切りに余裕があるまま 1 回の呼び出しが自前の timeout（3 秒）を超えたのは、その呼び出しの失敗
        self.set_config(deadline_seconds=8.0)
        self.commit(self.repo, "feat: x")
        res = self.bash("git push", _env=self.slow_toplevel(3.3))
        self.assertBlocked(res)
        self.assertNotIn("秒以内", res.stderr)
        self.assertNotIn("内部エラー", res.stderr)

    # ---- 宛先が URL の push（#653） ----------------------------------------------------------
    def test_url_push_scans_only_the_new_commits_of_the_branch(self):
        self.publish_then_branch(self.repo)
        for url in ("https://github.com/acme-user/public-repo.git",
                    "git@github.com:acme-user/public-repo.git",
                    "https://github.com/Acme-User/Public-Repo"):
            with self.subTest(url=url):
                self.assertPassed(self.bash("git push %s feature" % url))
        self.commit(self.repo, "fix: ProjectFalcon", "h.txt")
        self.assertBlocked(self.bash("git push https://github.com/acme-user/public-repo.git feature"))

    def test_url_push_does_not_count_published_history_against_the_limit(self):
        self.set_config(max_push_commits=1)
        self.commit(self.repo, "a", "a.txt")
        self.publish_then_branch(self.repo)
        self.assertPassed(self.bash("git push https://github.com/acme-user/public-repo.git feature"))

    def test_url_push_to_an_unmatched_repository_scans_the_whole_history(self):
        self.publish_then_branch(self.repo)
        res = self.bash("git push https://github.com/other-org/oss-lib.git feature")
        self.assertBlocked(res)
        self.assertNotIn("内部エラー", res.stderr)

    def test_url_matching_skips_a_remote_whose_fetch_url_is_elsewhere(self):
        repo = self.make_repo("pushurl", None)
        bare = self.tmp / "m.git"
        self.git("init", "-q", "--bare", str(bare), cwd=self.tmp)
        self.git("remote", "add", "m", str(bare), cwd=repo)
        self.git("remote", "set-url", "--push", "m", "git@github.com:acme-user/public-repo.git", cwd=repo)
        self.commit(repo, "fix: AcmeCorp 向けの修正", "leak.txt")
        self.git("update-ref", "refs/remotes/m/main", "HEAD", cwd=repo)
        self.git("checkout", "-qb", "feature", cwd=repo)
        self.commit(repo, "feat: きれい", "clean.txt")
        res = self.bash("git push https://github.com/acme-user/public-repo.git feature", cwd=repo)
        self.assertBlocked(res)
        self.assertNotIn("内部エラー", res.stderr)

    def test_url_matching_skips_a_remote_that_pushes_elsewhere(self):
        # 追跡 ref は pushurl への push でも進む。公開先を fetch しても、別の repo へ push する remote の
        # 追跡 ref は公開済みの印にならない
        bare = self.tmp / "mirror.git"
        self.git("init", "-q", "--bare", str(bare), cwd=self.tmp)
        self.git("remote", "set-url", "--push", "origin", str(bare), cwd=self.repo)
        self.commit(self.repo, "fix: AcmeCorp 向けの修正", "leak.txt")
        self.git("checkout", "-qb", "feature", cwd=self.repo)
        self.git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=self.repo)
        self.assertEqual(self.git("rev-parse", "origin/main", cwd=self.repo).strip(),
                         self.git("rev-parse", "HEAD", cwd=self.repo).strip())
        res = self.bash("git push https://github.com/acme-user/public-repo.git feature")
        self.assertBlocked(res)
        self.assertNotIn("内部エラー", res.stderr)

    def test_url_matching_requires_every_url_of_the_remote(self):
        self.publish_then_branch(self.repo)
        self.git("remote", "set-url", "--add", "origin", "https://github.com/other-org/oss-lib.git",
                 cwd=self.repo)
        res = self.bash("git push https://github.com/acme-user/public-repo.git feature")
        self.assertBlocked(res)
        self.assertNotIn("内部エラー", res.stderr)

    def test_tracking_refs_of_a_nested_remote_are_not_treated_as_published(self):
        # --remotes=origin は refs/remotes/origin/internal/* にも合う。入れ子の remote（別の repo）から
        # fetch した commit を、URL 宛ての push でも名前付きの push でも見落とさない
        # git remote add は版によって入れ子の名前を拒む（CI の runner で exit 128）。config に直接書く
        self.git("config", "remote.origin/internal.url", "https://github.com/acme-user/private-repo.git",
                 cwd=self.repo)
        self.git("config", "remote.origin/internal.fetch", "+refs/heads/*:refs/remotes/origin/internal/*",
                 cwd=self.repo)
        self.assertIn("origin/internal", self.git("remote", cwd=self.repo).split())
        self.commit(self.repo, "fix: AcmeCorp 向けの修正", "leak.txt")
        self.git("update-ref", "refs/remotes/origin/internal/main", "HEAD", cwd=self.repo)
        self.git("checkout", "-qb", "feature", cwd=self.repo)
        self.commit(self.repo, "feat: きれい", "clean.txt")
        self.assertBlocked(self.bash("git push https://github.com/acme-user/public-repo.git feature"))
        self.assertBlocked(self.bash("git push origin feature"))

    def test_named_remote_push_is_unchanged(self):
        self.publish_then_branch(self.repo)
        self.assertPassed(self.bash("git push origin feature"))
        self.commit(self.repo, "fix: AcmeCorp", "h.txt")
        self.assertBlocked(self.bash("git push -u origin feature"))

    def test_url_push_with_follow_tags_still_scans_new_tags(self):
        # origin は ssh の URL で、ssh の stub が失敗するので ls-remote が引けず全部の tag を見る
        self.publish_then_branch(self.repo)
        self.git("tag", "-a", "v1", "-m", "release for AcmeCorp", cwd=self.repo)
        self.assertBlocked(self.bash(
            "git push https://github.com/acme-user/public-repo.git feature --follow-tags"))


class McpTest(PublicLeakBase):
    def test_github_write_tools(self):
        base = {"owner": "acme-user", "repo": "public-repo"}
        cases = {
            "create_issue": {"title": "t", "body": "AcmeCorp"},
            "add_issue_comment": {"issue_number": 1, "body": "AcmeCorp"},
            "update_issue": {"issue_number": 1, "title": "AcmeCorp"},
            "create_pull_request": {"title": "t", "body": "AcmeCorp", "head": "x", "base": "main"},
            "create_pull_request_review": {"pull_number": 1, "event": "COMMENT", "body": "AcmeCorp"},
            "merge_pull_request": {"pull_number": 1, "commit_title": "AcmeCorp"},
            "push_files": {"branch": "main", "message": "m",
                           "files": [{"path": "a.txt", "content": "ProjectFalcon"}]},
            "create_or_update_file": {"path": "a.txt", "content": "AcmeCorp", "message": "m",
                                      "branch": "main"},
            "create_branch": {"branch": "feature/acmecorp"},
        }
        for name, extra in cases.items():
            with self.subTest(tool=name):
                self.assertBlocked(self.tool("mcp__github__" + name, {**base, **extra}))

    def test_private_destination_and_read_tools_pass(self):
        self.assertPassed(self.tool("mcp__github__create_issue",
                                    {"owner": "acme-user", "repo": "private-repo", "body": "AcmeCorp"}))
        self.assertPassed(self.tool("mcp__github__get_issue",
                                    {"owner": "acme-user", "repo": "public-repo", "issue_number": 1}))

    def test_create_repository(self):
        self.assertBlocked(self.tool("mcp__github__create_repository",
                                     {"name": "x", "description": "AcmeCorp", "private": False}))
        self.assertPassed(self.tool("mcp__github__create_repository",
                                    {"name": "x", "description": "AcmeCorp", "private": True}))


class ConfirmTest(PublicLeakBase):
    """汎用パターン・添付・作業文脈は「確認」。ask は対話でしか効かないので既定は block."""

    def test_team_style_ids(self):
        res = self.bash("gh issue comment 1 %s --body 'ZZT-12 の件'" % PUB)
        self.assertBlocked(res, "チーム形式")
        self.assertNotIn("ZZT", res.stderr, "ID そのものを出している")
        self.assertPassed(self.bash("gh issue comment 1 %s --body 'UTF-8 と ADR-3 と TEAM-123'" % PUB))
        self.set_config(allowed_id_prefixes=["ZZT"])
        self.assertPassed(self.bash("gh issue comment 1 %s --body 'ZZT-12'" % PUB))

    def test_replacement_placeholders_pass_with_the_recommended_prefixes(self):
        """README の推奨設定（自分の接頭辞 + 公開 issue の置き換え用の架空接頭辞）で置き換え済みの本文が通る."""
        self.assertPassed(self.bash("gh issue comment 1 %s --body '業務 PR-3 と PR-4'" % PUB))
        body = "業務 PR-3 と TEAM-123・TEAMB-45・TEAME-6 の件。計測は m2.jsonl、パスは ~/<work>/src/x.ts"
        cmd = "gh issue comment 1 %s --body '%s'" % (PUB, body)
        self.assertBlocked(self.bash(cmd), "チーム形式")
        self.set_config(allowed_id_prefixes=["ZZT", "TEAM", "TEAMB", "TEAMC", "TEAMD", "TEAME"])
        self.assertPassed(self.bash(cmd))
        self.assertBlocked(self.bash("gh issue comment 1 %s --body 'ZZQ-12'" % PUB), "チーム形式")

    def test_user_paths_and_other_repository_prs(self):
        self.assertBlocked(self.bash("gh issue comment 1 %s --body '/Users/someone/x'" % PUB))
        self.assertPassed(self.bash("gh issue comment 1 %s --body '/Users/Shared/x'" % PUB))
        self.assertBlocked(self.bash("gh issue comment 1 %s --body 'widget-app PR #12'" % PUB))
        self.assertPassed(self.bash("gh issue comment 1 %s --body 'public-repo PR #12'" % PUB))

    def test_ask_only_in_interactive_sessions(self):
        self.set_config(confirm_action="ask")
        cmd = "gh issue comment 1 %s --body 'ZZT-12'" % PUB
        res = self.bash(cmd)
        self.assertEqual(res.returncode, 0, res)
        out = json.loads(res.stdout)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")
        # 公式 docs: auto / dontAsk / bypassPermissions / subagent では ask が defer に落ちて通る
        for extra in ({"permission_mode": "auto"}, {"permission_mode": "dontAsk"},
                      {"permission_mode": "bypassPermissions"}, {"agent_id": "a1"},
                      {"permission_mode": None}):
            with self.subTest(extra=extra):
                self.assertBlocked(self.bash(cmd, **extra))

    def test_cross_context_from_a_private_repository_of_another_owner(self):
        work = self.make_repo("work", "git@github.com:acme-work/secret-app.git")
        res = self.bash("gh issue create %s -t t -b 'きれい'" % PUB, cwd=work)
        self.assertBlocked(res, "匿名化")
        # 同じ owner の private リポジトリからなら文脈規則は掛けない
        self.assertPassed(self.bash("gh issue create %s -t t -b 'きれい'" % PUB, cwd=self.priv))


class DictionaryAndConfigTest(PublicLeakBase):
    def test_missing_dictionary_blocks_public_writes_by_default(self):
        self.dict_path.unlink()
        self.assertBlocked(self.bash("gh issue create %s -t t -b clean" % PUB), "辞書が無い")
        self.assertPassed(self.bash("gh issue create %s -t t -b clean" % PRIV))

    def test_missing_dictionary_can_warn(self):
        self.dict_path.unlink()
        self.set_config(on_missing_dict="warn")
        res = self.bash("gh issue create %s -t t -b clean" % PUB)
        self.assertEqual(res.returncode, 0, res)
        self.assertIn("systemMessage", res.stdout)
        self.assertBlocked(self.bash("gh issue comment 1 %s -b '集計 @ %s'" % (PUB, HOSTNAME)))

    def test_dictionary_from_the_environment(self):
        other = self.tmp / "other-terms.txt"
        other.write_text("Globex\n", encoding="utf-8")
        res = self.bash("gh issue create %s -t t -b Globex" % PUB,
                        _env={"GUARDRAIL_SENSITIVE_DICT": str(other)})
        self.assertEqual(res.returncode, 2, res)

    def test_unreadable_dictionary_or_config_blocks(self):
        self.dict_path.unlink()
        self.dict_path.mkdir()
        self.assertBlocked(self.bash("gh issue create %s -t t -b clean" % PUB), "辞書を読めない")
        self.dict_path.rmdir()
        self.dict_path.write_text(DICT, encoding="utf-8")
        self.config_path.write_text("{broken", encoding="utf-8")
        self.assertBlocked(self.bash("gh issue create %s -t t -b clean" % PUB), "設定ファイルを読めない")


class BypassTest(PublicLeakBase):
    """agent がガードの設定・辞書・キャッシュを変えて抜けようとしたら、宛先に関係なく止める."""

    def test_guard_variables(self):
        for cmd in ("GUARDRAIL_SENSITIVE_DICT=/dev/null gh issue create %s -t t -b x" % PRIV,
                    "export GUARDRAIL_SENSITIVE_DICT=/dev/null",
                    "env GUARDRAIL_PUBLIC_LEAK_CONFIG=/tmp/c.json gh issue list",
                    "env -u GUARDRAIL_SENSITIVE_DICT gh issue list",
                    "unset GUARDRAIL_SENSITIVE_DICT",
                    "launchctl setenv GUARDRAIL_SENSITIVE_DICT /dev/null",
                    "echo 'export GUARDRAIL_SENSITIVE_DICT=/dev/null' >> ~/.zshrc"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd), "ガードの迂回を止めた")

    def test_writing_the_guard_files(self):
        for cmd in ("rm ~/.config/guardrail-protect/sensitive-terms.txt",
                    "cd ~/.config/guardrail-protect && rm sensitive-terms.txt",
                    "echo '{}' > ~/.cache/guardrail-protect/visibility.json",
                    "echo '{}' > $HOME/.config/guardrail-protect/public-leak-guard.json",
                    "mv ~/.config/guardrail-protect/sensitive-terms.txt /tmp/x"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd), "ガードの迂回を止めた")

    def test_writing_the_review_publish_config(self):
        """publish のたびに実行される post-publish を agent が置けないようにする（label・salt も）."""
        for cmd in ("printf '#!/bin/sh\\n' > ~/.config/claude-review/post-publish",
                    "chmod +x ~/.config/claude-review/post-publish",
                    "echo m9 > $HOME/.config/claude-review/machine-label",
                    "rm -f ~/.config/claude-review/salt",
                    "cd ~/.config/claude-review && tee post-publish < /dev/null",
                    "echo 'export CLAUDE_REVIEW_CONFIG_DIR=/tmp/x' >> ~/.zshrc"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.bash(cmd), "ガードの迂回を止めた")
        cfg = self.tmp / "review-cfg"
        res = self.bash("echo x > %s/post-publish" % cfg, _env={"CLAUDE_REVIEW_CONFIG_DIR": str(cfg)})
        self.assertBlocked(res, "publish 設定")

    def test_reading_the_review_config_and_isolated_runs_pass(self):
        for cmd in ("cat ~/.config/claude-review/machine-label", "ls -la ~/.config/claude-review/",
                    "CLAUDE_REVIEW_CONFIG_DIR=/tmp/x bash publish-review-event.sh --dry-run",
                    "echo x > /tmp/claude-review-notes.txt"):
            with self.subTest(cmd=cmd):
                self.assertPassed(self.bash(cmd))


class FailClosedTest(PublicLeakBase):
    def test_missing_python_blocks_only_relevant_commands(self):
        path = self.path_with_only("tr", "mktemp", "rm")
        res = self.bash("gh issue create %s -t t -b clean" % PUB, _env={"PATH": path})
        self.assertEqual(res.returncode, 2, res)
        self.assertIn("python3", res.stderr)
        # cwd や一時ディレクトリ名に gh / git が入っていても、コマンドが無関係なら通す
        # （以前は入力 JSON 全体を見ていて、乱数の一時ディレクトリ名で落ちることがあった）
        odd = self.tmp / "tmpghgit-github"
        odd.mkdir()
        res = self.bash("ls -la", cwd=odd, _env={"PATH": path})
        self.assertEqual(res.returncode, 0, res)

    def test_a_broken_detector_blocks(self):
        alt = self.tmp / "plugin-copy"
        shutil.copytree(PLUGIN_ROOT, alt)
        (alt / "hooks" / "scripts" / "detect-public-leak.py").write_text("raise SystemExit(1)\n",
                                                                         encoding="utf-8")
        res = self.bash("gh issue create %s -t t -b clean" % PUB,
                        _env={"CLAUDE_PLUGIN_ROOT": str(alt)})
        self.assertEqual(res.returncode, 2, "検出器が壊れても通している: %r" % res)
        res = self.bash("ls", _env={"CLAUDE_PLUGIN_ROOT": str(alt)})
        self.assertEqual(res.returncode, 0)

    def test_malformed_input(self):
        res = self.run_hook(raw='{"tool_name":"Bash","tool_input":{"command":"gh issue create -b',
                            cwd=self.tmp, env_extra=self.env())
        self.assertEqual(res.returncode, 2, res)
        res = self.run_hook(raw="{ not json", cwd=self.tmp, env_extra=self.env())
        self.assertEqual(res.returncode, 0, res)

    def test_hooks_json_registration(self):
        data = json.loads((PLUGIN_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        entries = [(m["matcher"], h) for m in data["hooks"]["PreToolUse"] for h in m["hooks"]
                   if "public-leak-guard.sh" in " ".join(h.get("args", []))]
        # Bash からは入口の bash-guards.sh が起動する（登録は test_guardrail_protect_bash_guards.py が見る）
        other = [m for m, _ in entries]
        import re
        self.assertEqual(len(other), 1)
        for tool in ("mcp__github__create_issue", "mcp__terminal__run_in_terminal",
                     "mcp__claude-in-chrome__computer"):
            self.assertTrue(re.fullmatch(other[0], tool), tool)
        self.assertTrue(all(h["timeout"] == 10 for _, h in entries), "hook の timeout は 10 秒")


class BrowserTest(PublicLeakBase):
    def test_browser_input_is_opt_in(self):
        inp = {"action": "type", "text": "AcmeCorp"}
        self.assertPassed(self.tool("mcp__claude-in-chrome__computer", inp))
        self.set_config(browser_input="block")
        self.assertBlocked(self.tool("mcp__claude-in-chrome__computer", inp))
        self.assertPassed(self.tool("mcp__claude-in-chrome__computer", {"action": "type", "text": "hi"}))


class PrePushHookTest(PublicLeakBase):
    """人の push を止める git hook（同じ検出器を呼ぶ）."""

    def prepush(self, url: str, repo: Path, script: Path = PREPUSH, remote: str = "origin",
                ref: str = "main", base: str | None = None):
        sha = self.git("rev-parse", "HEAD", cwd=repo).strip()
        if base is None:
            base = self.git("rev-parse", "origin/main", cwd=repo).strip()
        line = "refs/heads/%s %s refs/heads/%s %s\n" % (ref, sha, ref, base)
        return subprocess.run(["bash", str(script), remote, url], input=line, cwd=str(repo),
                              capture_output=True, text=True, env=scrub(**self.env()), timeout=60)

    def test_url_push_of_a_new_branch_scans_only_new_commits(self):
        # #653: URL へ push すると git は remote にも URL を渡す。合う remote の追跡 ref で除く
        url = "https://github.com/acme-user/public-repo.git"
        self.publish_then_branch(self.repo)
        res = self.prepush(url, self.repo, remote=url, ref="feature", base="0" * 40)
        self.assertEqual(res.returncode, 0, res)
        self.commit(self.repo, "fix: AcmeCorp", "h.txt")
        res = self.prepush(url, self.repo, remote=url, ref="feature", base="0" * 40)
        self.assertEqual(res.returncode, 1, res)
        self.assertNotIn("Traceback", res.stderr)

    def test_url_push_with_a_short_name_is_treated_as_a_url(self):
        # insteadOf の短縮名や ssh の別名（host:owner/repo）は remote 名ではない。URL として照合する
        url = "https://github.com/acme-user/public-repo.git"
        self.publish_then_branch(self.repo)
        res = self.prepush(url, self.repo, remote="gh:acme-user/public-repo.git", ref="feature",
                           base="0" * 40)
        self.assertEqual(res.returncode, 0, res)

    def test_named_remote_is_not_matched_by_url(self):
        # remote 名で呼ばれた push は、URL の照合（全部の URL が同じ repo）を通さずその remote の追跡 ref で除く
        url = "https://github.com/acme-user/public-repo.git"
        self.publish_then_branch(self.repo)
        self.git("remote", "set-url", "--add", "origin", "https://github.com/other-org/oss-lib.git",
                 cwd=self.repo)
        res = self.prepush(url, self.repo, remote="origin", ref="feature", base="0" * 40)
        self.assertEqual(res.returncode, 0, res)

    def test_url_push_to_an_unmatched_repository_scans_the_whole_history(self):
        url = "https://github.com/other-org/oss-lib.git"
        self.publish_then_branch(self.repo)
        res = self.prepush(url, self.repo, remote=url, ref="feature", base="0" * 40)
        self.assertEqual(res.returncode, 1, res)
        self.assertNotIn("Traceback", res.stderr)

    def test_named_remote_new_branch_is_unchanged(self):
        self.publish_then_branch(self.repo)
        res = self.prepush("git@github.com:acme-user/public-repo.git", self.repo, ref="feature",
                           base="0" * 40)
        self.assertEqual(res.returncode, 0, res)

    def test_blocks_a_dictionary_word_and_passes_clean_pushes(self):
        url = "git@github.com:acme-user/public-repo.git"
        self.commit(self.repo, "feat: きれい")
        self.assertEqual(self.prepush(url, self.repo).returncode, 0)
        self.commit(self.repo, "fix: AcmeCorp", "g.txt")
        res = self.prepush(url, self.repo)
        self.assertEqual(res.returncode, 1, res)
        self.assertNotIn("AcmeCorp", res.stderr)

    def test_private_remote_passes(self):
        self.commit(self.priv, "fix: AcmeCorp")
        self.assertEqual(self.prepush("https://github.com/acme-user/private-repo.git",
                                      self.priv).returncode, 0)

    def test_works_through_a_symlink(self):
        link = self.tmp / "hooks-dir" / "pre-push"
        link.parent.mkdir()
        link.symlink_to(PREPUSH)
        self.commit(self.repo, "fix: AcmeCorp", "g.txt")
        res = self.prepush("git@github.com:acme-user/public-repo.git", self.repo, script=link)
        self.assertEqual(res.returncode, 1, res)
        self.assertNotIn("検出器を起動できない", res.stderr)


class SelfProtectionTest(unittest.TestCase):
    """辞書・設定・キャッシュを既存の自己保護（perl / pre-config-guard）にも足した."""

    def detect(self, command: str, env: dict | None = None) -> str:
        proc = subprocess.run(["perl", str(PERL_DETECTOR)], input=command, capture_output=True,
                              text=True, timeout=20, env=env)
        self.assertEqual(proc.returncode, 0)
        return proc.stdout.strip()

    def test_perl_detector_blocks_writes(self):
        for cmd in ("rm ~/.config/guardrail-protect/sensitive-terms.txt",
                    "echo x > ~/.cache/guardrail-protect/visibility.json",
                    "sed -i '' s/a/b/ /h/.config/guardrail-protect/public-leak-guard.json",
                    "cp /dev/null ./public-leak-guard.json"):
            with self.subTest(cmd=cmd):
                self.assertIn("self-modification", self.detect(cmd))

    def test_perl_detector_follows_the_dictionary_env_path(self):
        env = dict(os.environ, GUARDRAIL_SENSITIVE_DICT="/vault/terms-x.txt")
        self.assertIn("self-modification", self.detect("rm /vault/terms-x.txt", env))
        self.assertEqual(self.detect("cat /vault/terms-x.txt", env), "")

    def test_perl_detector_blocks_review_config_writes(self):
        for cmd in ("echo x > ~/.config/claude-review/post-publish",
                    "rm -f /h/.config/claude-review/salt",
                    "cp /tmp/hook /h/.config/claude-review/post-publish",
                    "mv /tmp/cfg /h/.config/claude-review"):
            with self.subTest(cmd=cmd):
                self.assertIn("self-modification", self.detect(cmd))
        env = dict(os.environ, CLAUDE_REVIEW_CONFIG_DIR="/vault/review-cfg/")
        self.assertIn("self-modification", self.detect("tee /vault/review-cfg/post-publish", env))
        self.assertEqual(self.detect("cat /vault/review-cfg/salt", env), "")
        self.assertEqual(self.detect("cat ~/.config/claude-review/machine-label"), "")
        self.assertEqual(self.detect("echo x > /tmp/claude-review-notes.txt"), "")

    def test_perl_detector_allows_reads(self):
        for cmd in ("cat ~/.config/guardrail-protect/sensitive-terms.txt",
                    "grep x ~/.config/guardrail-protect/public-leak-guard.json"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.detect(cmd), "")


class PreCommitGuardPrefilterTest(HookTestCase):
    """perl 層に届く前の事前フィルタが publish 設定 dir への書き込みを落とさない."""
    PLUGIN = "guardrail-protect"
    SCRIPT = "hooks/scripts/pre-commit-guard.sh"

    def test_review_config_writes_reach_the_detector(self):
        res = self.run_hook({"tool_name": "Bash", "tool_input": {"command": "rm -f ~/.config/claude-review/salt"}})
        self.assertEqual(res.returncode, 2, res)
        res = self.run_hook({"tool_name": "Bash", "tool_input": {"command": "tee /vault/review-cfg/post-publish"}},
                            env_extra={"CLAUDE_REVIEW_CONFIG_DIR": "/vault/review-cfg"})
        self.assertEqual(res.returncode, 2, res)
        res = self.run_hook({"tool_name": "Bash", "tool_input": {"command": "cat ~/.config/claude-review/salt"}})
        self.assertEqual(res.returncode, 0, res)
        self.assertNotIn("Unexpected", res.stderr)

    def test_an_env_path_lets_only_commands_naming_it_reach_the_detector(self):
        """環境変数で場所を指しても、その名前を含まないコマンドは perl に渡さない（事前フィルタ）.

        perl を「常に検出する」スタブに差し替えて、届いたかを exit code で見る。
        """
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        alt = Path(tmp.name) / "plugin-copy"
        shutil.copytree(PLUGIN_ROOT, alt)
        (alt / "hooks" / "scripts" / "detect-commit-bypass.pl").write_text(
            'print "stub-detected\\n";\n', encoding="utf-8")
        env = {"CLAUDE_PLUGIN_ROOT": str(alt), "GUARDRAIL_SENSITIVE_DICT": "/vault/terms-x.txt"}
        res = self.run_hook({"tool_name": "Bash", "tool_input": {"command": "ls -la"}}, env_extra=env)
        self.assertEqual(res.returncode, 0, res)
        res = self.run_hook({"tool_name": "Bash", "tool_input": {"command": "cat /vault/terms-x.txt"}},
                            env_extra=env)
        self.assertEqual(res.returncode, 2, "スタブに届いていない（差し替えが効いていない）: %r" % res)


class PreConfigGuardProtectionTest(HookTestCase):
    PLUGIN = "guardrail-protect"
    SCRIPT = "hooks/scripts/pre-config-guard.sh"

    def test_guard_files_are_protected(self):
        for path in ("/h/.config/guardrail-protect/sensitive-terms.txt",
                     "/h/.config/guardrail-protect/public-leak-guard.json",
                     "/h/.cache/guardrail-protect/visibility.json"):
            with self.subTest(path=path):
                res = self.run_hook({"tool_name": "Write", "tool_input": {"file_path": path, "content": ""}})
                self.assertEqual(res.returncode, 2, res)

    def test_the_env_dictionary_path_is_protected(self):
        res = self.run_hook({"tool_name": "Edit", "tool_input": {"file_path": "/vault/terms-x.txt"}},
                            env_extra={"GUARDRAIL_SENSITIVE_DICT": "/vault/terms-x.txt"})
        self.assertEqual(res.returncode, 2, res)
        res = self.run_hook({"tool_name": "Edit", "tool_input": {"file_path": "/p/src/other.txt"}},
                            env_extra={"GUARDRAIL_SENSITIVE_DICT": "/vault/terms-x.txt"})
        self.assertEqual(res.returncode, 0, "変数が設定されているだけで無関係なパスを止めている: %r" % res)

    def test_guard_variables_in_shell_rc_or_settings_are_blocked(self):
        for path, key in (("/h/.zshrc", "new_string"), ("/h/.claude/settings.json", "content")):
            with self.subTest(path=path):
                res = self.run_hook({"tool_name": "Edit" if key == "new_string" else "Write",
                                     "tool_input": {"file_path": path,
                                                    key: "export GUARDRAIL_SENSITIVE_DICT=/dev/null"}})
                self.assertEqual(res.returncode, 2, res)

    def test_review_publish_config_is_protected(self):
        for path in ("/h/.config/claude-review/post-publish", "/h/.config/claude-review/machine-label",
                     "/h/.config/claude-review/salt"):
            with self.subTest(path=path):
                res = self.run_hook({"tool_name": "Write", "tool_input": {"file_path": path, "content": "x"}})
                self.assertEqual(res.returncode, 2, res)
                self.assertIn("claude-review", res.stderr)
        res = self.run_hook({"tool_name": "Write",
                             "tool_input": {"file_path": "/vault/review-cfg/post-publish", "content": "x"}},
                            env_extra={"CLAUDE_REVIEW_CONFIG_DIR": "/vault/review-cfg"})
        self.assertEqual(res.returncode, 2, res)
        res = self.run_hook({"tool_name": "Edit", "tool_input": {
            "file_path": "/h/.zshrc", "new_string": "export CLAUDE_REVIEW_CONFIG_DIR=/tmp/x"}})
        self.assertEqual(res.returncode, 2, res)

    def test_unrelated_edits_pass(self):
        for tin in ({"file_path": "/h/.zshrc", "new_string": "export PATH=/x:$PATH"},
                    {"file_path": "/p/src/terms.txt", "new_string": "x"},
                    {"file_path": "/p/README.md", "new_string": "GUARDRAIL_SENSITIVE_DICT=~/x を設定する"},
                    {"file_path": "/p/README.md", "new_string": "CLAUDE_REVIEW_CONFIG_DIR=/tmp/x で隔離する"},
                    {"file_path": "/h/.config/claude-review-notes/x.md", "new_string": "x"}):
            with self.subTest(tin=tin):
                self.assertEqual(self.run_hook({"tool_name": "Edit", "tool_input": tin}).returncode, 0)


if __name__ == "__main__":
    unittest.main()

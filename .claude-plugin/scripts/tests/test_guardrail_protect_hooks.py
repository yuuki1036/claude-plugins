#!/usr/bin/env python3
"""guardrail-protect の判定本体（`detect-commit-bypass.pl`）と PreToolUse hook の回帰テスト.

**なぜ厚く見るか**: これは「commit をブロックするか」を決める唯一の判定で、
壊れ方が両方向に致命的:

- 検出漏れ → ガードが**黙って**無効化される（`--no-verify` が通る。気づく契機が無い）
- 誤検出 → 正当な commit が止まる（メッセージに `--no-verify` と書いただけで落ちる）

しかもこのファイルは「引用符=メッセージ」という素朴前提を廃するために自前の
シェル準拠トークナイザを持っている。テストが 1 本も無い状態で置いておく代物ではない。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import errno
import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from hook_harness import HookTestCase, ROOT, TempGitRepo

DETECTOR = ROOT / "guardrail-protect" / "hooks" / "scripts" / "detect-commit-bypass.pl"


#: 検査対象の設定ファイル。**生の文字列で書かない** — このテストファイル自身が
#: hook の前段フィルタに掛かるのを避ける
CFG = ".claude/guardrail-" + "protect.json"

class DetectorTest(unittest.TestCase):
    """perl 判定器を単体で叩く（stdout に理由が出れば検出）."""

    def detect(self, command: str) -> str:
        proc = subprocess.run(["perl", str(DETECTOR)], input=command,
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, 0, "呼び出し側の set -e を踏まないため常に exit 0")
        return proc.stdout.strip()

    def assertBypass(self, command: str):
        self.assertNotEqual(self.detect(command), "", f"検出されるべき: {command}")

    def assertClean(self, command: str):
        self.assertEqual(self.detect(command), "", f"誤検出: {command}")

    # --- 検出すべき（漏らすとガードが無言で外れる） ---
    def test_no_verify_long(self):
        self.assertBypass("git commit --no-verify -m 'x'")

    def test_no_verify_git_abbreviations(self):
        """git はオプションの一意な前方一致を受け付ける."""
        for flag in ("--no-ver", "--no-veri", "--no-verif"):
            with self.subTest(flag=flag):
                self.assertBypass(f"git commit {flag} -m 'x'")

    def test_short_n(self):
        self.assertBypass("git commit -n -m 'x'")

    def test_short_flag_cluster(self):
        for cmd in ("git commit -nm 'x'", "git commit -anm 'x'"):
            with self.subTest(cmd=cmd):
                self.assertBypass(cmd)

    def test_hooks_path_override(self):
        for cmd in ("git -c core.hooksPath=/dev/null commit -m 'x'",
                    "git -c 'core.hooksPath=/tmp/empty' commit -m 'x'"):
            with self.subTest(cmd=cmd):
                self.assertBypass(cmd)

    def test_nested_shell(self):
        for cmd in ("""bash -c 'git commit --no-verify -m x'""",
                    '''sh -c "git commit -n -m x"'''):
            with self.subTest(cmd=cmd):
                self.assertBypass(cmd)

    def test_command_prefix(self):
        for cmd in ("command git commit --no-verify -m x", r"\git commit --no-verify -m x"):
            with self.subTest(cmd=cmd):
                self.assertBypass(cmd)

    def test_line_continuation(self):
        self.assertBypass("git commit \\\n  --no-verify -m x")

    def test_quoted_flag_is_still_a_flag(self):
        """引用符で包んでも迂回は迂回（引用符=メッセージという素朴前提を廃す要）."""
        self.assertBypass("""git commit '--no-verify' -m x""")

    # --- 誤検出してはいけない（正当な commit を止めない） ---
    def test_message_mentioning_the_flag(self):
        for cmd in ("""git commit -m '--no-verify を使わない理由'""",
                    '''git commit -m "hook 迂回 (--no-verify) を禁止した"''',
                    """git commit -m 'fix: -n の誤爆を直す'"""):
            with self.subTest(cmd=cmd):
                self.assertClean(cmd)

    def test_value_taking_options_consume_next_token(self):
        """-m/-F/-C/-t は次のトークンを値として食う（そこに -n があっても値）."""
        for cmd in ("git commit -m -n", "git commit -F -n", "git commit -C -n"):
            with self.subTest(cmd=cmd):
                self.assertClean(cmd)

    def test_other_commands_with_n_flag(self):
        """複合コマンドの別セグメントの -n を誤爆しない."""
        for cmd in ("git commit -m x && git log -n 5",
                    "git log -n 5",
                    "tail -n 20 file.txt",
                    "git commit -m x; head -n 3 README.md"):
            with self.subTest(cmd=cmd):
                self.assertClean(cmd)

    def test_plain_commit(self):
        for cmd in ("git commit -m 'feat: x'", "git commit", "git add -A && git commit -m x"):
            with self.subTest(cmd=cmd):
                self.assertClean(cmd)

    def test_unrelated_commands(self):
        for cmd in ("ls -la", "npm test", "git push --force", ""):
            with self.subTest(cmd=cmd):
                self.assertClean(cmd)

    def test_config_file_tampering(self):
        """guardrail-protect.json 自体の改変を検出する（自己保護）."""
        for cmd in ("echo '{}' > .claude/guardrail-protect.json",
                    "rm .claude/guardrail-protect.json",
                    "sed -i '' 's/true/false/' .claude/guardrail-protect.json"):
            with self.subTest(cmd=cmd):
                self.assertBypass(cmd)


    # ---- 設定ファイル自己保護（トークン準拠 / 誤検出の修正）------------------
    #
    # **判定は $cmd 全体への正規表現では行わない。** 旧実装は引用符を見ずに
    # 「破壊的な語 → 設定ファイル名」の並びを探しており、ファイル名を**文字列として
    # 書いただけ**のコマンドをブロックしていた（README に当のファイル名を書こうとして
    # 実際に作業が止まった）。以下の「黙る側」を消すと、その誤検出が復活する。

    def test_mentioning_the_config_file_is_allowed(self):
        """ファイル名を言及・読み取りするだけでは発火しない."""
        for cmd in (f'echo "設定は {CFG} にある"',
                    f"echo 'rm は危険。{CFG} を参照'",
                    f"cat {CFG}",
                    f"grep hooks {CFG}",
                    f"jq . {CFG}",
                    f"ls -la {CFG}",
                    f"git add {CFG}",
                    f'git commit -m "docs: {CFG} の説明"',
                    f"diff {CFG} /tmp/other.json"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.detect(cmd), "", "言及しただけで検出している")

    def test_a_destructive_verb_in_a_quoted_string_is_allowed(self):
        """引用符の中に破壊的な語とファイル名が同居しても発火しない.

        実測の偽陽性: `echo 'rm は危険。... <config> にある'` が BLOCK されていた。
        区切り（| ; &）が間に無ければ距離を問わず一致する実装だった。
        """
        body = "python3 - <<'PY'\ns = " + "'''" + "`" + CFG + "` は制御しない（rm / mv / cp）" + "'''" + "\nPY"
        self.assertEqual(self.detect(body), "")

    def test_actual_writes_to_the_config_file_are_still_blocked(self):
        """**自己保護は弱めない。** 実際に書き換える形はすべて検出する."""
        cases = {
            "redirect": [f'echo "{{}}" > {CFG}', f"echo x >> {CFG}", f"echo x >{CFG}",
                         f"echo x >| {CFG}", f'echo x > "{CFG}"', f"echo x > '{CFG}'"],
            "rm": [f"rm -f {CFG}", f"command rm {CFG}", f"FOO=1 rm {CFG}",
                   f"/bin/rm {CFG}", f"git status && rm {CFG}"],
            "mv": [f"mv {CFG} /tmp/bak"],
            "cp": [f"cp /tmp/empty.json {CFG}"],
            "tee": [f"echo x | tee {CFG}"],
            "truncate": [f"truncate -s 0 {CFG}"],
            "sed -i": [f'sed -i "" "s/a/b/" {CFG}', f'sed -ni "s/a/b/" {CFG}'],
            "perl -i": [f'perl -pi -e "s/a/b/" {CFG}'],
        }
        for reason, cmds in cases.items():
            for cmd in cmds:
                with self.subTest(cmd=cmd):
                    got = self.detect(cmd)
                    self.assertIn("self-modification", got, f"検出漏れ: {cmd}")
                    self.assertIn(reason, got, f"理由が {reason} でない: {got}")

    def test_writes_inside_a_nested_shell_are_blocked(self):
        """`sh -c` / `eval` に埋め込まれた書き換えも再帰解析で捕まえる."""
        for cmd in (f"sh -c 'rm {CFG}'", f"bash -c 'echo x > {CFG}'", f"eval 'rm {CFG}'"):
            with self.subTest(cmd=cmd):
                self.assertIn("self-modification", self.detect(cmd))


class PreCommitGuardTest(HookTestCase):
    """hook 本体: 検出時に exit 2 でブロックし、それ以外は素通りする."""

    PLUGIN = "guardrail-protect"
    SCRIPT = "hooks/scripts/pre-commit-guard.sh"

    def test_blocks_bypass(self):
        res = self.run_hook(self.bash_payload("git commit --no-verify -m x"))
        self.assertEqual(res.returncode, 2, "ブロックするべき")
        self.assertIn("Refusing to bypass git hooks", res.stderr)

    def test_allows_normal_commit(self):
        res = self.run_hook(self.bash_payload("git commit -m 'feat: x'"))
        self.assertEqual(res.returncode, 0)
        self.assertSilent(res)

    def test_allows_unrelated_command(self):
        for cmd in ("ls", "npm test", "git push"):
            with self.subTest(cmd=cmd):
                res = self.run_hook(self.bash_payload(cmd))
                self.assertEqual(res.returncode, 0)
                self.assertSilent(res)

    def test_message_mentioning_flag_is_allowed(self):
        res = self.run_hook(self.bash_payload("git commit -m '--no-verify は使わない'"))
        self.assertEqual(res.returncode, 0, f"正当な commit を止めた: {res.stderr}")

    def test_empty_command_is_ignored(self):
        self.assertEqual(self.run_hook({"tool_name": "Bash", "tool_input": {}}).returncode, 0)

    def test_malformed_input_does_not_block(self):
        """壊れた入力で**ブロック側に倒れない**（作業が止まる方が高コスト）."""
        self.assertEqual(self.run_hook({}).returncode, 0)

    # ---- 不正 payload / ツール種別（GitHub issue #178）----------------------
    def test_invalid_json_passes_deliberately_not_by_accident(self):
        """切り詰め JSON でも通すが、**ERR trap 経由で通さない**.

        `|| true` が無いと jq の exit 5 が safe-hook の ERR trap を踏み、
        「ガードを通り抜けた」ことに誰も気づけないまま exit 0 する。通す方向自体は
        `test_malformed_input_does_not_block` で決まっているが、それは明示的に
        選んだ結果であるべきで、事故で通るのとは別物。
        """
        res = self.run_hook(raw='{"tool_name":"Bash","tool_input":{"command":"git commit --no-ver')
        self.assertEqual(res.returncode, 0, "壊れた入力でブロック側に倒れている")
        self.assertNotIn("Unexpected", res.stderr,
                         "ERR trap で落ちている（明示的に通したのではない）")

    def test_a_non_bash_tool_is_not_inspected(self):
        """matcher が想定外のツールに合ったときの二重ゲート（.claude/rules/hooks.md）."""
        res = self.run_hook({"tool_name": "Read",
                             "tool_input": {"command": "git commit --no-verify -m x"}})
        self.assertEqual(res.returncode, 0, "Bash 以外のツールを検査している")

    def test_a_missing_tool_name_does_not_disable_the_guard(self):
        """tool_name を載せない CC 版でガードごと無効化しない（過剰なゲートの禁止）."""
        res = self.run_hook({"tool_input": {"command": "git commit --no-verify -m x"}})
        self.assertEqual(res.returncode, 2, "tool_name が無いだけでガードが死んでいる")


class PreConfigGuardTest(HookTestCase):
    """lint / hook 設定ファイルの編集ブロック（GitHub issue #178）.

    **判定に tool_name を使う**ことをここで固定する。以前は取得するだけで
    ブロック判定は file_path のみだったため、matcher が想定外のツールに合えば
    保護対象ファイルの **Read まで**「Refusing to edit」で止まる構造だった（スクリプトの直接実行で再現）。
    """

    PLUGIN = "guardrail-protect"
    SCRIPT = "hooks/scripts/pre-config-guard.sh"
    #: ガード自身の文字列マッチを避けるため連結で作る（この定数名で書くと Bash hook が反応する）
    SELF_CONFIG = "guardrail-protect" + ".json"

    def setUp(self) -> None:
        super().setUp()
        proj = self.isolated_project_dir()
        (proj / ".claude").mkdir(parents=True, exist_ok=True)
        (proj / ".claude" / self.SELF_CONFIG).write_text(
            '{"protected_basenames":[".eslintrc.json"]}', encoding="utf-8")

    def test_editing_a_protected_file_is_blocked(self):
        res = self.run_hook({"tool_name": "Edit",
                             "tool_input": {"file_path": "/p/.eslintrc.json"}})
        self.assertEqual(res.returncode, 2, "保護対象の編集を通している")

    def test_reading_a_protected_file_is_allowed(self):
        res = self.run_hook({"tool_name": "Read",
                             "tool_input": {"file_path": "/p/.eslintrc.json"}})
        self.assertEqual(res.returncode, 0, "Read をブロックしている（編集ガードの範囲外）")

    def test_reading_the_guard_config_itself_is_allowed(self):
        res = self.run_hook({"tool_name": "Read",
                             "tool_input": {"file_path": "/p/" + self.SELF_CONFIG}})
        self.assertEqual(res.returncode, 0, "自己保護が Read まで止めている")

    def test_writing_the_guard_config_itself_is_blocked(self):
        """自己保護は config の有無に依らず効く（2 段階バイパスを塞ぐ）."""
        res = self.run_hook({"tool_name": "Write",
                             "tool_input": {"file_path": "/p/" + self.SELF_CONFIG}})
        self.assertEqual(res.returncode, 2, "自己保護が効いていない")

    def test_an_unprotected_file_is_allowed(self):
        res = self.run_hook({"tool_name": "Edit",
                             "tool_input": {"file_path": "/p/src/main.ts"}})
        self.assertEqual(res.returncode, 0)

    def test_invalid_json_passes_deliberately_not_by_accident(self):
        res = self.run_hook(raw='{"tool_name":"Edit","tool_input":{"file_pa')
        self.assertEqual(res.returncode, 0, "壊れた入力でブロック側に倒れている")
        self.assertNotIn("Unexpected", res.stderr,
                         "ERR trap で落ちている（明示的に通したのではない）")



STALE_REF_DETECTOR = ROOT / "guardrail-protect" / "hooks" / "scripts" / "detect-stale-refs.py"

#: 参照先として使う doc。節番号が飛んでいる（分冊で番号を引き継ぐ本リポジトリの慣習）
SAMPLE_DOC = """# 計測（guide 分冊）

## 13. Event Bus publish 先の固定

```bash
# 合算するログの一覧を作る
#
```

``` `<file>.md ## <見出し>` ``` 形式の参照（行頭のインラインコードスパン）

## 15. 区間・wave 単価の実測ベースライン

#### P.1: 剪定候補スキャン

## 版マーカーの現行値

## 計測の基準値（改修効果はここと比べる）
"""


class StaleRefDetectorTest(unittest.TestCase):
    """見出し実在の判定本体を CLI 境界越しに叩く.

    **パス実在は検証しない**という設計判断がここの要。過去 issue 188 件 +
    コメント 213 件の実測で、パス実在検証は真の検出 0 件・偽陽性 41 件だった
    （正当なプラグインルート相対参照 / placeholder / 他リポジトリのパス /
    実行時生成ファイル / `React/Next.js` のような非パス）。**未解決パスで黙る**
    テストを消すと、その 41 件がそのまま block として復活する。
    """

    def setUp(self):
        self._repo = TempGitRepo()
        self.repo = self._repo.__enter__()
        self.addCleanup(self._repo.__exit__)
        (self.repo / "code-review" / "references").mkdir(parents=True)
        (self.repo / "code-review" / "references" / "measurement.md").write_text(
            SAMPLE_DOC, encoding="utf-8")
        self._repo.commit("add doc", filename="README.md", body="x")

    def detect(self, body: str) -> str:
        proc = subprocess.run(
            ["python3", str(STALE_REF_DETECTOR), str(self.repo)],
            input=body, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, f"判定器は常に exit 0: {proc.stderr}")
        return proc.stdout.strip()

    # ---- 検出する側 --------------------------------------------------------
    def test_missing_heading_is_detected(self):
        self.assertIn("measurement.md ## 5", self.detect("典拠は `measurement.md ## 5` にある"))

    def test_a_numeric_anchor_must_not_match_a_longer_number(self):
        """`## 1` を `## 13` に一致させない（番号違いが素通りするため）."""
        detected = self.detect("`measurement.md ## 1`")
        self.assertTrue(detected.startswith("measurement.md ## 1\t"),
                        f"`## 1` が `## 13` に吸われている: {detected!r}")

    def test_detected_across_plugin_root_relative_path(self):
        """プラグインルート相対（末尾一致）でも解決して見出しを見る."""
        self.assertIn("references/measurement.md ## 5",
                      self.detect("`references/measurement.md ## 5`"))


    def test_a_fenced_comment_is_not_a_heading(self):
        """コードフェンス内の `#` 行を見出しに採らない.

        採ると `## <番号>` 参照がシェルコメントに前方一致して**検出が黙って
        無効化される**。本リポジトリの `orchestration-measurement.md` は
        フェンス内に 2 本持っており、実際に採取されていた。
        """
        self.assertIn("measurement.md ## 合算",
                      self.detect("`measurement.md ## 合算するログの一覧を作る`"))

    def test_an_empty_heading_does_not_disable_detection(self):
        """裸の `#` 行（空見出し）で検出が丸ごと死なない.

        両方向の前方一致のうち `anchor.startswith(head)` に境界条件が無いと、
        空文字の見出しに**全参照が一致**してそのファイルの検出が消える。
        壊れ方が「黙って無効化」なので、テストが緑でも気づけない型。
        """
        detected = self.detect("`measurement.md ## 999`")
        self.assertTrue(detected.startswith("measurement.md ## 999\t"),
                        f"空見出しに吸われている: {detected!r}")

    def test_a_heading_after_an_inline_code_span_is_found(self):
        """行頭のインラインコードスパンをフェンス開始と誤認しない.

        誤認すると以降の実在見出しが全部消え、**正しい参照が block される**。
        実測でこのリポジトリ自身の README が該当し、`## 制限事項` への参照が
        exit 2 になっていた（fixture のフェンスが必ず閉じていたため未検知）。
        """
        for ref in ("measurement.md ## 15", "measurement.md ## 計測の基準値"):
            with self.subTest(ref=ref):
                self.assertEqual(self.detect(f"`{ref}`"), "")

    def test_an_unterminated_fence_makes_the_file_undecidable(self):
        """閉じないフェンスがある doc は「判定不能」として黙る.

        壊れた見出し一覧を正しい一覧として使うと偽陽性になる。
        """
        (self.repo / "broken.md").write_text(
            "# T\n\n```\n# not a heading\n\n## 実在する見出し\n", encoding="utf-8")
        self._repo.commit("add broken", filename="README.md", body="b")
        self.assertEqual(self.detect("`broken.md ## 実在する見出し`"), "")
        self.assertEqual(self.detect("`broken.md ## 存在しないZZZ`"), "",
                         "判定不能なファイルで検出している")

    def test_a_deep_heading_is_matched(self):
        """H4 以上（`####`）への正しい参照を検出しない.

        `#` を 3 個で打ち切ると 4 個目が anchor 側に漏れ、必ず不一致になる。
        """
        self.assertEqual(self.detect("`measurement.md #### P.1: 剪定候補スキャン`"), "")

    def test_a_compound_reference_is_silent(self):
        """複数節をまとめて指す書き方は判定しない（anchor が見出しになりえない）.

        この記法は `code-review/CHANGELOG.md` に実在する。
        """
        for ref in ("measurement.md ## 15 / ## 13", "measurement.md ## 6 / ## 8 / ## 2"):
            with self.subTest(ref=ref):
                self.assertEqual(self.detect(f"`{ref}`"), "")

    def test_a_github_anchor_slug_is_matched(self):
        """GitHub 標準の anchor slug（小文字ハイフン）を見出しに対応づける."""
        (self.repo / "en.md").write_text("# T\n\n## Installation Guide\n", encoding="utf-8")
        self._repo.commit("add en", filename="README.md", body="c")
        self.assertEqual(self.detect("`en.md#installation-guide`"), "")
        self.assertIn("en.md ## nope", self.detect("`en.md#nope`"))

    def test_an_exact_heading_match_is_silent(self):
        """見出しを 1 文字違わず引用した形（最も丁寧な書き方）を弾かない."""
        self.assertEqual(self.detect("`measurement.md ## 版マーカーの現行値`"), "")

    def test_a_path_with_spaces_or_non_ascii_resolves(self):
        """`git ls-files` の既定エスケープ・空白分割で解決不能にならない.

        `split()` のままだと非 ASCII パスは永久に解決できず**黙って無検査**になり、
        空白入りパスは 2 つに割れて無関係な参照の検出まで殺す。
        """
        (self.repo / "計測メモ.md").write_text("# T\n\n## 実在\n", encoding="utf-8")
        (self.repo / "my notes.md").write_text("# T\n\n## 実在\n", encoding="utf-8")
        self._repo.commit("add odd names", filename="README.md", body="d")
        self.assertIn("計測メモ.md ## 無いZZZ", self.detect("`計測メモ.md ## 無いZZZ`"))
        self.assertEqual(self.detect("`計測メモ.md ## 実在`"), "")
        self.assertEqual(self.detect("`measurement.md ## 15`"), "",
                         "空白入りパスが無関係な参照の検出を壊している")

    # ---- 黙る側（こちらが厚い。偽陽性 0 を維持する境界）--------------------
    def test_existing_heading_is_silent(self):
        for ref in ("measurement.md ## 15", "measurement.md ## 13",
                    "measurement.md ## 計測の基準値"):
            with self.subTest(ref=ref):
                self.assertEqual(self.detect(f"`{ref}`"), "")

    def test_a_heading_prefix_is_silent(self):
        self.assertEqual(self.detect("`measurement.md ## 15. 区間`"), "")

    def test_a_reference_longer_than_the_heading_is_silent(self):
        """参照が見出しより長い向きの前方一致（見出しを丸ごと含んで補足を足した形）."""
        self.assertEqual(
            self.detect("`measurement.md ## 13. Event Bus publish 先の固定 の話`"), "")

    def test_without_an_argument_it_falls_back_to_the_working_directory(self):
        """root 引数なしでも落ちない（既定は cwd）."""
        proc = subprocess.run(["python3", str(STALE_REF_DETECTOR)],
                              input="`measurement.md ## 5`", cwd=str(self.repo),
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, f"引数なしで落ちている: {proc.stderr}")
        self.assertIn("measurement.md ## 5", proc.stdout)

    def test_an_unresolvable_path_is_silent(self):
        """**パス実在は検証しない**（実測で偽陽性 41 件 / 真の検出 0 件だった）."""
        for ref in ("path/to/doc.md ## 1", "evals/reports/recall-YYYYMMDD.md ## x",
                    "src/lib/prisma.ts.md ## 3"):
            with self.subTest(ref=ref):
                self.assertEqual(self.detect(f"`{ref}`"), "")

    def test_an_ambiguous_filename_is_silent(self):
        (self.repo / "docs").mkdir()
        (self.repo / "docs" / "measurement.md").write_text("# other\n", encoding="utf-8")
        self._repo.commit("add dup", filename="README.md", body="y")
        self.assertEqual(self.detect("`measurement.md ## 5`"), "",
                         "複数に一致するファイル名で判定している")

    def test_a_url_fragment_is_silent(self):
        self.assertEqual(
            self.detect("`https://example.com/blob/main/measurement.md#5`"), "")

    def test_a_non_markdown_reference_is_silent(self):
        self.assertEqual(self.detect("`code-review/scripts/foo.sh ## 5`"), "")

    def test_outside_a_git_repository_it_is_silent(self):
        proc = subprocess.run(
            ["python3", str(STALE_REF_DETECTOR), "/"],
            input="`measurement.md ## 5`", capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.strip(), "")


class GhRefGuardTest(HookTestCase):
    """hook 本体: `gh` の外向き書き込みだけを検査し、それ以外は素通りする."""

    PLUGIN = "guardrail-protect"
    SCRIPT = "hooks/scripts/gh-ref-guard.sh"

    def setUp(self):
        self._repo = TempGitRepo()
        self.repo = self._repo.__enter__()
        self.addCleanup(self._repo.__exit__)
        (self.repo / "code-review" / "references").mkdir(parents=True)
        (self.repo / "code-review" / "references" / "measurement.md").write_text(
            SAMPLE_DOC, encoding="utf-8")
        self._repo.commit("add doc", filename="README.md", body="x")

    def gh(self, command: str):
        return self.run_hook(self.bash_payload(command), cwd=self.repo)

    # ---- ブロックする側 ----------------------------------------------------
    def test_blocks_a_missing_heading_in_an_issue_comment(self):
        res = self.gh("gh issue comment 1 --body '典拠は `measurement.md ## 5`'")
        self.assertEqual(res.returncode, 2, f"ブロックするべき: {res!r}")
        self.assertIn("heading that does not exist", res.stderr)

    def test_blocks_across_gh_write_subcommands(self):
        for sub in ("gh issue create --title t --body",
                    "gh pr create --title t --body",
                    "gh pr comment 1 --body",
                    "gh issue close 1 --comment"):
            with self.subTest(sub=sub):
                res = self.gh(f"{sub} '`measurement.md ## 5`'")
                self.assertEqual(res.returncode, 2, f"{sub} を検査していない")

    def test_body_file_contents_are_inspected(self):
        (self.repo / "body.md").write_text("典拠は `measurement.md ## 5`", encoding="utf-8")
        res = self.gh(f"gh issue comment 1 --body-file {self.repo / 'body.md'}")
        self.assertEqual(res.returncode, 2, "--body-file の中身を読んでいない")

    def test_a_command_that_only_looks_like_gh_is_not_inspected(self):
        """`gh` が単語の一部として現れるだけのコマンドを検査しない.

        部分文字列 glob（`*gh*issue*create*`）だと `hi(gh)light ... issue ... create` が
        一致し、**gh を呼んでいないコマンドを block** していた（実測）。
        """
        for cmd in ('echo "highlight the issue then create a note: `measurement.md ## ZZZ`"',
                    'echo "insight: issue tracking, then create `measurement.md ## ZZZ`"',
                    'grep -r "gh pr review" docs/'):
            with self.subTest(cmd=cmd):
                res = self.gh(cmd)
                self.assertEqual(res.returncode, 0, f"gh を呼ばないコマンドを止めた: {res.stderr}")

    def test_read_only_gh_subcommands_are_not_inspected(self):
        """`--comments` / `--json reviews` を持つ読み取り専用 gh を検査しない."""
        for cmd in ("gh issue view 1 --comments", "gh pr view 1 --comments",
                    "gh pr view 1 --json reviews", "gh issue list"):
            with self.subTest(cmd=cmd):
                self.assertEqual(
                    self.gh(f'{cmd} # `measurement.md ## ZZZ`').returncode, 0)

    def test_body_file_equals_form_is_inspected(self):
        """`--body-file=path` の `=` 形式も読み足す（gh が受け付ける形）."""
        (self.repo / "body.md").write_text("`measurement.md ## ZZZ`", encoding="utf-8")
        res = self.gh(f"gh issue comment 1 --body-file={self.repo / 'body.md'}")
        self.assertEqual(res.returncode, 2, "`=` 形式の --body-file を読んでいない")

    def test_a_broken_detector_is_loud(self):
        """検出器が壊れたら**黙って通さない**（rc だけでなく stderr を見る）.

        以前は `2>/dev/null || true` が握り潰し、検出器を消しても
        rc=0 / 出力 0 バイトでガードが黙って無効化されていた（実測）。
        """
        import shutil
        alt = self.isolated_project_dir() / "plugin-copy"
        if not alt.exists():
            shutil.copytree(ROOT / "guardrail-protect", alt)
        (alt / "hooks" / "scripts" / "detect-stale-refs.py").unlink()
        res = self.run_hook(
            self.bash_payload("gh issue comment 1 --body '`measurement.md ## ZZZ`'"),
            cwd=self.repo, env_extra={"CLAUDE_PLUGIN_ROOT": str(alt)})
        self.assertIn("Unexpected", res.stderr,
                      "検出器が壊れても無音で通している（ガードの silent 無効化）")

    def test_a_write_with_only_equals_flags_is_inspected(self):
        """位置引数を持たない書き込みも検査する（`--body-file=` と `--title=` だけの形）.

        prefilter は `gh` の後ろの**非フラグ**トークンで `<issue|pr> <write>` を判定する。
        `=` 形式のフラグは非フラグ扱いにならないので、この形では判定材料が
        ちょうど 2 個になる。境界を 1 つ狭めると**検査ごとスキップ**される
        （nightly の変異テストが検出 / GitHub issue #189）。
        """
        (self.repo / "body.md").write_text("`measurement.md ## ZZZ`", encoding="utf-8")
        res = self.gh(f"gh issue create --body-file={self.repo / 'body.md'} --title=t")
        self.assertEqual(res.returncode, 2, "位置引数の無い書き込みを検査していない")

    def test_an_unrelated_token_that_names_a_file_is_not_read(self):
        """`--body-file` / `-F` の**直後**以外のトークンをファイルとして読まない.

        読むと、たまたま実在するファイル名がどこかに現れただけで中身が検査対象に入り、
        **本文がきれいでも誤ブロック**する（nightly の変異テストが検出 / GitHub issue #189）。
        """
        (self.repo / "notes.md").write_text("`measurement.md ## ZZZ`", encoding="utf-8")
        res = self.gh("gh issue create --title notes.md --body clean")
        self.assertEqual(res.returncode, 0,
                         f"無関係なトークンをファイルとして読んでいる: {res.stderr}")

    # ---- 黙る側 ------------------------------------------------------------
    def test_allows_an_existing_heading(self):
        res = self.gh("gh issue comment 1 --body '典拠は `measurement.md ## 15`'")
        self.assertEqual(res.returncode, 0, f"正当な参照を止めた: {res.stderr}")
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr,
                         "ERR trap で落ちている（黙ったのではなく死んでいる）")

    def test_read_only_gh_commands_are_not_inspected(self):
        for cmd in ("gh issue view 1", "gh issue list", "gh pr list",
                    "gh api repos/x/y"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.gh(f"{cmd} # `measurement.md ## 5`").returncode, 0)

    def test_unrelated_commands_are_not_inspected(self):
        for cmd in ("ls", "npm test", "git commit -m '`measurement.md ## 5`'"):
            with self.subTest(cmd=cmd):
                res = self.gh(cmd)
                self.assertEqual(res.returncode, 0)
                self.assertSilent(res)

    def test_empty_command_is_ignored(self):
        self.assertEqual(
            self.run_hook({"tool_name": "Bash", "tool_input": {}}, cwd=self.repo).returncode, 0)

    def test_malformed_input_does_not_block(self):
        self.assertEqual(self.run_hook({}, cwd=self.repo).returncode, 0)

    def test_invalid_json_passes_deliberately_not_by_accident(self):
        res = self.run_hook(
            raw='{"tool_name":"Bash","tool_input":{"command":"gh issue comment 1 --body',
            cwd=self.repo)
        self.assertEqual(res.returncode, 0, "壊れた入力でブロック側に倒れている")
        self.assertNotIn("Unexpected", res.stderr,
                         "ERR trap で落ちている（明示的に通したのではない）")

    def test_a_non_bash_tool_is_not_inspected(self):
        res = self.run_hook(
            {"tool_name": "Read",
             "tool_input": {"command": "gh issue comment 1 --body '`measurement.md ## 5`'"}},
            cwd=self.repo)
        self.assertEqual(res.returncode, 0, "Bash 以外のツールを検査している")

    def test_a_missing_tool_name_does_not_disable_the_guard(self):
        res = self.run_hook(
            {"tool_input": {"command": "gh issue comment 1 --body '`measurement.md ## 5`'"}},
            cwd=self.repo)
        self.assertEqual(res.returncode, 2, "tool_name が無いだけでガードが死んでいる")


class RealRepositoryRegressionTest(unittest.TestCase):
    """**このリポジトリの実 md に当てる回帰テスト**（合成 fixture の代替ではなく補完）.

    新規 26 テストをすり抜けたバグ 5 件は、すべて「参照先 doc の形」に起因していた
    （フェンス未終端 / 行頭インラインコードスパン / H4 / 複合参照 / slug）。
    参照テキスト側をいくら増やしても再現しない型で、**実データに当てる 1 本**が
    最も安く覆う。doc の記法が増えるたび母数が自動で増える点も合成 fixture に勝る。

    実測（修正前）: 実在見出し 3396 件中 87 件が偽陽性。
    """

    def test_every_real_heading_in_this_repository_is_accepted(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("d", STALE_REF_DETECTOR)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        root = str(ROOT)
        md_files = [f for f in mod.repo_files(root) if f.endswith(".md")]
        self.assertGreater(len(md_files), 50, "母集団が小さすぎる（走査に失敗している）")

        refs = []
        for path in md_files:
            for head in mod.headings(root, path):
                if "`" in head:          # 参照記法自体を壊すのでこのテストの対象外
                    continue
                refs.append(f"`{path} ## {head}`")
        self.assertGreater(len(refs), 500, "見出しが採れていない")

        hits = mod.detect("\n".join(refs), root)
        self.assertEqual(
            hits, [],
            "実在する見出しへの正しい参照を %d 件 block している（偽陽性 0 が設計要件）: %s"
            % (len(hits), [r for r, _ in hits[:5]]))


ISOLATION_DETECTOR = ROOT / "guardrail-protect" / "hooks" / "scripts" / "detect-unisolated-hook-run.py"


class UnisolatedHookRunDetectorTest(unittest.TestCase):
    """`detect-unisolated-hook-run.py` を単体で叩く（stdout にパスが出れば検出）."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.entry = self._write("entry.sh", 'source lib/safe-hook.sh\nsafe_hook_init "x:y"\n')
        self.util = self._write("util.sh", 'echo "just a helper"\n')

    def _write(self, name: str, body: str) -> Path:
        path = self.dir / name
        path.write_text(body, encoding="utf-8")
        return path

    def detect(self, command: str) -> str:
        proc = subprocess.run(["python3", str(ISOLATION_DETECTOR)], input=command,
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, 0, "呼び出し側の set -e を踏まないため常に exit 0")
        return proc.stdout.strip()

    # --- 検出すべき ---
    def test_bare_run_of_a_hook_entry_point(self):
        self.assertEqual(self.detect(f"bash {self.entry}"), str(self.entry))

    def test_empty_env_value_is_not_isolation(self):
        """`CLAUDE_PROJECT_DIR=` だけだと `${VAR:-$PWD}` の `:-` が効いて $PWD に倒れる."""
        self.assertEqual(self.detect(f"CLAUDE_PROJECT_DIR= bash {self.entry}"), str(self.entry))

    def test_redirected_payload_still_detected(self):
        self.assertEqual(self.detect(f"bash {self.entry} < payload.json"), str(self.entry))

    # --- 検出してはいけない（偽陽性はガードの信用を直接壊す） ---
    def test_isolated_run_is_allowed(self):
        self.assertEqual(self.detect(f"CLAUDE_PROJECT_DIR=/tmp/x bash {self.entry}"), "")

    def test_utility_without_the_hook_marker_is_allowed(self):
        """**実測の偽陽性を固定する。** hook ディレクトリにあってもユーティリティは対象外."""
        self.assertEqual(self.detect(f"bash {self.util}"), "")

    def test_unresolvable_path_is_allowed(self):
        """未展開の変数を含むパスは中身を読めない。読めないことを理由に止めない（fail-open）."""
        self.assertEqual(self.detect("bash ${CLAUDE_PLUGIN_ROOT}/hooks/scripts/x.sh"), "")

    def test_unreadable_script_is_allowed(self):
        """**stat はできるが read できないファイル**も fail-open（GitHub issue #197）.

        `safe_hook_init` を持つか判定できないので通す。実物の権限で踏む経路。
        権限が効かない環境（root）ではスキップされるので、常に走る側は
        下の `IsHookEntryPointFailOpenTest` が持つ。
        """
        blocked = self._write("blocked.sh", 'safe_hook_init "x:y"\n')
        blocked.chmod(0o000)
        self.addCleanup(blocked.chmod, 0o600)
        if os.access(blocked, os.R_OK):
            self.skipTest("権限が読取を止めない環境（root 等）")
        self.assertEqual(self.detect(f"bash {blocked}"), "")

    def test_unparsable_command_is_allowed(self):
        """クォート未閉じ。判定材料が無いので通す."""
        self.assertEqual(self.detect(f"bash {self.entry} 'unclosed"), "")

    # --- 実行位置だけを見る（参照は止めない） ---
    def test_reading_the_script_is_not_execution(self):
        """**`cat` / `grep` / `wc` は副作用が無い。** ここを止めるとガードがただの邪魔になる."""
        for reader in ("cat", "head -20", "wc -l", "grep -n safe_hook_init"):
            with self.subTest(reader=reader):
                self.assertEqual(self.detect(f"{reader} {self.entry}"), "")

    def test_interpreter_flags_are_skipped(self):
        self.assertEqual(self.detect(f"bash -x {self.entry}"), str(self.entry))

    def test_direct_execution_without_an_interpreter(self):
        self.assertEqual(self.detect(str(self.entry)), str(self.entry))

    def test_isolation_does_not_leak_across_segments(self):
        """**env 代入の作用範囲はセグメント単位**。前段だけ隔離しても後段は隔離されていない."""
        cmd = f"CLAUDE_PROJECT_DIR=/tmp/x bash {self.entry} && bash {self.entry}"
        self.assertEqual(self.detect(cmd), str(self.entry))

    def test_a_segment_of_only_assignments_is_handled(self):
        """**境界の反対側**: env 代入だけでコマンドが無いセグメント（`index >= len` の側）.

        片側だけだと `>=` を `>` に変える変異が生き残り、範囲外アクセスで落ちる実装が通る。
        """
        self.assertEqual(self.detect("FOO=bar"), "")
        self.assertEqual(self.detect(f"FOO=bar && bash {self.entry}"), str(self.entry))

    def test_a_script_passed_as_a_plain_argument_is_not_execution(self):
        """インタプリタ以外のコマンドの引数に現れただけでは実行ではない."""
        self.assertEqual(self.detect(f"shellcheck {self.entry}"), "")


class IsHookEntryPointFailOpenTest(unittest.TestCase):
    """`is_hook_entry_point` の **read が落ちる分岐**を権限に依存せず踏む（GitHub issue #197）.

    nightly の変異テストで `except OSError` 節の `return False` を `return True` に
    変える変異が生存した ＝ 「読めないファイルを通す」という選択を**何も検証していなかった**。
    ここを fail-closed に倒すと、判定材料が無いだけのファイルで正当な実行が止まる。

    権限（chmod 000）で踏む実物のテストは root ではスキップされ、スキップされた環境では
    変異が再び生き残る。**環境の不在に頼らない**ため、判定器を直接 import して
    read が OSError で落ちる状況を決定的に作る。
    """

    def load(self):
        spec = importlib.util.spec_from_file_location("_isolation_detector", ISOLATION_DETECTOR)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_read_error_is_not_a_hook_entry_point(self):
        mod = self.load()
        seen: list[str] = []

        class Unreadable:
            def __init__(self, token: str) -> None:
                self.token = token

            def is_file(self) -> bool:
                seen.append(self.token)
                return True

            def read_text(self, **kwargs):
                raise OSError(errno.EIO, "I/O error")

        mod.Path = Unreadable      # テストごとに読み直すので後始末は不要

        self.assertFalse(mod.is_hook_entry_point("x.sh"), "読めないファイルは通す（fail-open）")
        self.assertEqual(mod.detect("bash x.sh"), [], "検出まで上がってはいけない")
        self.assertEqual(seen, ["x.sh", "x.sh"],
                         "判定器が Path を経由しなくなっている（このテストが空振りしている）")


class HookIsolationGuardTest(HookTestCase):
    """PreToolUse 本体。**黙る条件を厚く見る**（暴発の blast radius が最大）."""

    PLUGIN = "guardrail-protect"
    SCRIPT = "hooks/scripts/hook-isolation-guard.sh"

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.entry = Path(tmp.name) / "hooks" / "scripts" / "entry.sh"
        self.entry.parent.mkdir(parents=True)
        self.entry.write_text('safe_hook_init "x:y"\n', encoding="utf-8")

    def test_blocks_a_bare_hook_run(self):
        res = self.run_hook(self.bash_payload(f"bash {self.entry}"))
        self.assertEqual(res.returncode, 2, res)
        self.assertIn("without isolation", res.stderr)
        self.assertIn(str(self.entry), res.stderr, "どのスクリプトかを出す")

    def test_allows_an_isolated_run(self):
        res = self.run_hook(self.bash_payload(f"CLAUDE_PROJECT_DIR=/tmp/x bash {self.entry}"))
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)

    # --- 黙るべき条件 ---
    def test_silent_when_command_has_no_hook_path(self):
        """事前フィルタ。無関係な Bash 呼び出しで走らせない."""
        res = self.run_hook(self.bash_payload("ls -la && git status"))
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr)

    def test_silent_when_the_script_is_only_read(self):
        """事前フィルタは通るが実行ではないケース（ガードが読む操作を止めない）."""
        res = self.run_hook(self.bash_payload(f"cat {self.entry}"))
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)

    def test_silent_for_non_bash_tool(self):
        """**matcher 単独に依存しない**二重ゲート（.claude/rules/hooks.md）."""
        res = self.run_hook({"tool_name": "Edit",
                             "tool_input": {"command": f"bash {self.entry}"}})
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)

    def test_malformed_input_does_not_block(self):
        """壊れた入力で作業を止める方が高コスト。**明示的に通す方へ倒している**（#178 と同じ）."""
        res = self.run_hook(raw="{ this is not json")
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr, "正常系の分岐で ERR trap を踏んでいる")

    def test_missing_python3_is_loud(self):
        """fail-loud: 判定できないときに黙って無効化しない（他 2 本と同じ方針）."""
        res = self.run_hook(self.bash_payload(f"bash {self.entry}"),
                            env_extra={"PATH": self.path_with_only("jq")})
        self.assertIn("Unexpected", res.stderr, res)


class ZshTrapGuardTest(HookTestCase):
    """zsh-trap-guard（GitHub issue #254）。**黙る条件を厚く見る** — 全 Bash 呼び出しに効く.

    シェルは env で渡す（開発機は zsh・CI は bash なので、継承させると結果が環境で変わる）。
    """

    PLUGIN = "guardrail-protect"
    SCRIPT = "hooks/scripts/zsh-trap-guard.sh"

    def run_cmd(self, command: str, shell: str = "/bin/zsh", transcript: str | None = None, **env):
        # `AI_AGENT` は Claude Code の版を表す。継承すると、手元のセッションから回したときだけ
        # 語頭の = の検査が外れる（CI と結果が変わる）
        payload = self.bash_payload(command)
        if transcript is not None:
            payload["transcript_path"] = transcript
        return self.run_hook(payload,
                             env_extra={"SHELL": shell, "CLAUDE_CODE_SHELL": "", "AI_AGENT": "", **env})

    def write_transcript(self, *versions: str) -> str:
        path = self.isolated_project_dir() / "t.jsonl"
        lines = ['{"type":"user","version":"%s"}' % v for v in versions]
        path.write_text("\n".join(lines + ['{"type":"summary"}']) + "\n", encoding="utf-8")
        return str(path)

    def assertBlocked(self, res, contains: str):
        self.assertEqual(res.returncode, 2, res)
        self.assertIn(contains, res.stderr)
        self.assertSilent(res)

    def assertPassedQuietly(self, res):
        """rc 0・注入なし・**stderr も空**（検出器が例外で落ちて黙った回を通さない）."""
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)
        self.assertEqual(res.stderr, "", res)

    # --- 止める ---
    def test_blocks_a_modifier_after_an_unbraced_expansion(self):
        for cmd in ('git show "$h:code-review/x"', "git show $ref:readme.md", 'echo "$f:t"'):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.run_cmd(cmd), "修飾子")

    def test_blocks_assignments_to_path_and_status(self):
        for cmd in ("for path in a b; do git log; done", "while read -r path; do git x; done < f",
                    "f() { local path; ls; }", "status=$(git status)", "if true; then path=1; fi",
                    "path=/x cmd"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.run_cmd(cmd), "別の名前にする")

    def test_blocks_a_leading_equals(self):
        for cmd in ('[ "$a" == b ]', "echo =====", "test x == y", '[ "" == x ]'):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.run_cmd(cmd), "= not found")

    def test_leading_equals_is_blocked_before_claude_code_2_1_328(self):
        """版が分からない・古い版では今までどおり止める（GitHub issue #419）."""
        cases = [{}, {"AI_AGENT": "claude-code_2-1-327_agent"}, {"AI_AGENT": "claude-code"},
                 {"AI_AGENT": "other-agent_2-1-330"},
                 {"transcript": self.write_transcript("2.1.330", "2.1.327")},
                 {"transcript": "/no/such/transcript.jsonl"},
                 {"transcript": self.write_transcript()}]
        for case in cases:
            with self.subTest(case=case):
                self.assertBlocked(self.run_cmd("echo =====", **case), "= not found")

    def test_leading_equals_is_silent_from_claude_code_2_1_328(self):
        """2.1.328 以降の Bash tool は `setopt NO_EQUALS` で実行する（m1 で 154 件止めていた）."""
        cases = [{"AI_AGENT": "claude-code_2-1-328_agent"}, {"AI_AGENT": "claude-code_2-1-330_agent"},
                 {"AI_AGENT": "claude-code_3-0-0"},
                 {"transcript": self.write_transcript("2.1.300", "2.1.330")},
                 # AI_AGENT が版を持たなければ transcript を見る
                 {"AI_AGENT": "claude-code", "transcript": self.write_transcript("2.1.329")}]
        for case in cases:
            for cmd in ("echo =====", '[ "$a" == b ]', 'v=$(echo ====)'):
                with self.subTest(case=case, cmd=cmd):
                    self.assertPassedQuietly(self.run_cmd(cmd, **case))

    def test_the_detector_without_a_transcript_argument_still_checks_equals(self):
        """検出器を引数なしで呼んでも落ちず、版が分からない扱いで語頭の = を出す（古い hook の呼び方）."""
        env = dict(os.environ, AI_AGENT="")
        proc = subprocess.run(
            ["python3", str(self.plugin_root / "hooks/scripts/detect-zsh-traps.py")],
            input="echo =====", capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(proc.returncode, 0, proc)
        self.assertEqual(proc.stderr, "", proc)
        self.assertIn("= not found", proc.stdout)

    def test_other_rules_still_block_from_claude_code_2_1_328(self):
        """版で外すのは語頭の = だけ（グロブ・修飾子・path は新しい版でも壊れる）."""
        for cmd, needle in (("grep -rn x --include=*.sh .", "no matches found"),
                            ('git show "$h:code-review/x"', "修飾子"),
                            ("for path in a b; do git log; done", "別の名前にする"),
                            ("grep --include=*.sh x . && echo ====", "--include=*.sh")):
            with self.subTest(cmd=cmd):
                res = self.run_cmd(cmd, AI_AGENT="claude-code_2-1-330_agent")
                self.assertBlocked(res, needle)
                self.assertNotIn("= not found", res.stderr)

    def test_blocks_an_unquoted_glob_in_an_option_value(self):
        for cmd in ("grep -rn x --include=*.sh .", "find . -name *.py", "rg x -g*.ts"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.run_cmd(cmd), "no matches found")

    def test_every_hit_is_listed_not_only_the_first(self):
        res = self.run_cmd("grep --include=*.sh --exclude=*.md x . && echo === ====")
        self.assertBlocked(res, "--include=*.sh")
        for part in ("--exclude=*.md", "=== —", "==== —"):
            self.assertIn(part, res.stderr)

    def test_traps_inside_a_command_substitution_are_found(self):
        self.assertBlocked(self.run_cmd('v=$(git show "$c:code-review/p.json" | jq .)'), "修飾子")

    def test_echo_escapes_only_warn(self):
        """実害を確認できていない規則は止めずにコンテキストへ出す."""
        res = self.run_cmd(r'echo "a\nb"')
        self.assertEqual(res.returncode, 0, res)
        self.assertFired(res, "printf")
        # オプションは先頭の語だけ。引数の後ろの -E は zsh でも字面なので解釈は止まらない
        self.assertFired(self.run_cmd(r'echo "a\nb" -E'), "printf")
        self.assertFired(self.run_cmd(r'echo "a\n" "b\t"'), r"`\t`")

    # --- パイプの終了コード（GitHub issue #819） ---
    def test_blocks_the_bash_pipestatus_array(self):
        for cmd in (# `echo` も、パイプの後の `$?` も無いので、事前フィルタの PIPESTATUS でしか検出器に届かない
                    'make | tail -3; printf "%s" "${PIPESTATUS[0]}"', "make | tee log; exit ${PIPESTATUS[0]}",
                    "make | tail; [[ ${PIPESTATUS[0]} -eq 0 ]]", "a | b; x=$PIPESTATUS", "a | b; n=${#PIPESTATUS[@]}",
                    "set -o pipefail; a | b; rc=${PIPESTATUS[0]}", "v=$(a | b; printf %s ${PIPESTATUS[0]})",
                    # 算術式と入れ子の展開
                    "a | b; rc=$(( ${PIPESTATUS[0]} + 0 ))", "a | b; rc=$((PIPESTATUS[0]))",
                    "a | b; (( PIPESTATUS[0] == 0 )) && c", "a | b; rc=${x:-${PIPESTATUS[0]}}",
                    # 区切りを引用しない heredoc は zsh が先に展開する
                    "a | b\nbash <<EOF\nprintf %s ${PIPESTATUS[0]}\nEOF",
                    "a | b\ncat <<EOF\nrc=$(( PIPESTATUS[0] + 0 ))\nEOF",
                    # シェルの版の名前が出るだけで、条件として調べていない
                    "make | tail; printf %s ${PIPESTATUS[0]} # $ZSH_VERSION",
                    "a | b; printf %s ${PIPESTATUS[0]}; cat > x.sh <<'E'\necho $BASH_VERSION\nE",
                    "if [[ -n $ZSH_VERSION ]]; then if a; then b; fi; fi; a | b; rc=${PIPESTATUS[0]}",
                    "a | b; rc=${PIPESTATUS[0]}; PIPESTATUS=(1)",
                    # 添字も `$` も無い参照
                    "a | b; (( PIPESTATUS )) && c", "a | b; if (( !PIPESTATUS )); then c; fi", "a | b; (( PIPESTATUS==0 )) && c",
                    "a | b; (( 0 == PIPESTATUS )) && c", "a | b; [[ PIPESTATUS -ne 0 ]] && c",
                    # 算術式の中のコマンド置換の後ろと、`${…}` の中の算術式
                    "a | b; rc=$(( $(c) + PIPESTATUS[0] ))", "a | b; rc=${y:-$((PIPESTATUS[0]))}",
                    # シェルを調べた範囲を出た後
                    '[ -n "$ZSH_VERSION" ] && setopt x; c | tail; d; printf %s ${PIPESTATUS[0]}',
                    '[[ -n $BASH_VERSION ]] && { a; b; } || c; a | b; rc=${PIPESTATUS[0]}',
                    "if [[ -n $BASH_VERSION ]]; then a; fi; a | b; rc=${PIPESTATUS[0]}",
                    # zsh でだけ通る側
                    "if [[ -n $ZSH_VERSION ]]; then a | b; rc=${PIPESTATUS[0]}; fi",
                    "if [ -v ZSH_VERSION ]; then a | b; rc=${PIPESTATUS[0]}; fi",
                    '[ -n "${ZSH_VERSION:-}" ] && rc=${PIPESTATUS[0]}', "(( ${+ZSH_VERSION} )) && rc=${PIPESTATUS[0]}",
                    "[[ -n $ZSH_VERSION ]] && { a | b; rc=${PIPESTATUS[0]}; }"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.run_cmd(cmd), "${pipestatus[1]}")

    def test_the_block_says_how_to_quote_a_heredoc(self):
        self.assertBlocked(self.run_cmd("bash <<EOF\na | b; printf %s ${PIPESTATUS[0]}\nEOF"), "<<'EOF'")

    def test_a_nested_reference_is_listed_once(self):
        res = self.run_cmd("a | b; rc=${x:-${PIPESTATUS[0]}}")
        self.assertEqual(res.stderr.count("PIPESTATUS は無く"), 1, res)

    def test_exit_status_after_a_formatting_pipe_only_warns(self):
        for cmd in ('make | tail -3; echo "rc=$?"', "make 2>&1 | head; rc=$?", "make |& cut -c1-9; exit ${?}",
                    "make | tail -3\nprintf %s $?", "b | /usr/bin/sed s/x/y/; [ $? -eq 0 ]",
                    "make | tail || printf %s $?", "make |\n tail -3; echo $?", "(make | tail); x=$(( $? + 1 ))",
                    "v=$(make | tail; printf %s $?)", "if make | tail; then printf %s $?; fi",
                    "set +o pipefail; make | tail; rc=$?",
                    "set -o pipefail; set +o pipefail; make | tail; rc=$?",
                    "setopt pipefail; unsetopt pipefail; make | tail; rc=$?",
                    "grep pipefail f; make | tail; rc=$?",
                    "set -o pipefail; setopt no_pipe_fail; make | tail; rc=$?",
                    # パイプと `$?` の間に、囲みや置換の境目がある形
                    "out=$(make | tail); rc=$?", "{ make | tail; }; rc=$?",
                    "for f in a; do make | tail; done; printf %s $?", "if a; then make | tail; fi; rc=$?",
                    "make | tail; v=$(printf %s $?)", "make | tail\ncat <<EOF\nrc=$?\nEOF",
                    "make | tail; if (( $? )); then a; fi", "make | tail; if ! (( $? )); then a; fi",
                    "(make | tail) 2>&1; rc=$?", "(make | tail) > log; rc=$?",
                    "for f in a; do out=$(make | tail); rc=$?; done", "{ out=$(make | tail); rc=$?; }",
                    "if a; then x=1 out=$(make | tail); rc=$?; fi", "make | { tail; }; rc=$?",
                    # 配列への代入
                    "make | tail; rcs+=($?)", 'make | tail; rcs=("$?")', "for f in a; do make | tail; rcs+=($?); done",
                    # `$?` の別の書き方
                    "make | tail; rc=$status", "make | tail; rc=${status}", "make | tail; rc=${?:-0}",
                    # 前置きの付いた末尾
                    "make | command tail; rc=$?", "make | env LC_ALL=C sort; rc=$?", "make | env -u X -i sort; rc=$?",
                    "make | command -p tail; rc=$?", "make | sort -t c -k 1; rc=$?",
                    # heredoc の本文と `${…}` の中のコマンド置換
                    "cat <<EOF\n$(make | tail; printf %s $?)\nEOF", "cat <<EOF\n`make | tail; printf %s $?`\nEOF",
                    "x=${y:-$(make | tail; printf %s $?)}"):
            with self.subTest(cmd=cmd):
                res = self.run_cmd(cmd)
                self.assertEqual(res.returncode, 0, res)
                self.assertFired(res, "${pipestatus[1]}")
                self.assertIn("set -o pipefail", res.stdout)

    def test_the_warning_for_tee_offers_only_pipefail(self):
        """`pipestatus[1]` に直すと、tee が書き込めなかった失敗を見落とす."""
        for cmd in ("make | tee log; rc=$?", "make | cat | tee log; rc=$?"):
            with self.subTest(cmd=cmd):
                res = self.run_cmd(cmd)
                self.assertFired(res, "set -o pipefail")
                self.assertNotIn("pipestatus[1]", res.stdout)

    def test_the_warning_for_a_longer_pipe_does_not_offer_the_first_stage(self):
        """3 段以上では、`pipestatus[1]` に直すと途中の段の失敗を見落とす."""
        for cmd in ("printf x | node hook.js | tail -3; rc=$?", "for f in a; do a | b | c | cut -c1; rc=$?; done"):
            with self.subTest(cmd=cmd):
                res = self.run_cmd(cmd)
                self.assertFired(res, "$pipestatus")
                self.assertNotIn("pipestatus[1]", res.stdout)

    def test_the_warning_says_to_read_before_leaving_a_compound_command(self):
        self.assertFired(self.run_cmd("if a; then make | tail; fi; rc=$?"), "`if`・")

    def test_the_warning_for_head_explains_sigpipe(self):
        self.assertFired(self.run_cmd("git log | head -3; rc=$?"), "141")
        self.assertNotIn("141", self.run_cmd("git log | tail -3; rc=$?").stdout)

    def test_a_long_line_of_unclosed_expansions_is_read_quickly(self):
        res = self.run_cmd("a | tail; rc=$?\ncat <<EOF\n%s\nEOF" % ("${" * 40000))
        self.assertFired(res, "tail の終了コード")

    def test_the_warning_names_the_last_command_of_the_pipe(self):
        self.assertFired(self.run_cmd("make | grep x | /usr/bin/tail -3; rc=$?"), "`$?` は tail の終了コード")

    def test_a_warning_is_listed_together_with_a_block(self):
        res = self.run_cmd("a | tail; rc=$?; b | tail; rc=${PIPESTATUS[0]}")
        self.assertBlocked(res, "PIPESTATUS は無く")
        self.assertIn("パイプの直後の `$?`", res.stderr)

    def test_silent_for_exit_statuses_that_are_read_correctly(self):
        for cmd in ("set -o pipefail; make | tail; rc=$?", "set -euo pipefail\nmake | tail\necho $?",
                    "setopt pipefail; make | tail; rc=$?", "setopt PIPE_FAIL; make | tail; rc=$?",
                    "set -o pipefail; v=$(make | tail; printf %s $?)",
                    "{ set -o pipefail; make | tail; rc=$?; }", "if a; then set -o pipefail; make | tail; rc=$?; fi",
                    "out=$(set -o pipefail; make | tail); rc=$?", "unsetopt no_pipefail; make | tail; rc=$?",
                    "set -opipefail; make | tail; rc=$?", "set -euopipefail; make | tail; rc=$?",
                    "builtin set -o pipefail; make | tail; rc=$?", "command set -o pipefail; make | tail; rc=$?",
                    # 末尾の終了コードを見たい形
                    "printf x | grep -q x; echo $?", "echo '{}' | bash hook.sh; echo $?", "a | python3 t.py; rc=$?",
                    "a | $CMD; echo $?", "a | while read -r l; do b; done; echo $?",
                    # `$?` の直前がパイプではない
                    "make; echo $?", "a | tail; make; echo $?", "tail f; echo $? | cat", "a | tail; echo ok",
                    "a | tail; x=1; echo $?", "if a | tail; then x=$(b); echo $?; fi", "a | tail; { x=1; echo $?; }",
                    "x=$(a | tail) make; echo $?", "out=$(a | tail; b); echo $?",
                    "a | tail; x=$(<f); echo $?", "a | tail; x=; echo $?", "a | tail; rcs=(1); echo $?",
                    # `case` の選択肢の `|`
                    "case $1 in head|tail) echo $? ;; esac", "case $1 in a) b ;; head|tail) echo $? ;; esac",
                    # 整列済みかを返す sort
                    "a | sort -c; echo $?", "a | sort -rC; echo $?", "a | sort --check=quiet; echo $?",
                    # 書き込みの成否を見る tee
                    "echo x | tee f; echo $?", "cat <<'EOF' | tee f\nx\nEOF\necho $?",
                    "for f in a; do echo x | tee f; echo $?; done", "time echo x | tee f; echo $?",
                    # 条件の終了コード
                    "if a; then b | tail; else echo $?; fi", "if a; then b | tail; elif [ $? = 2 ]; then c; fi",
                    # zsh の書き方と、両対応の書き方
                    "make | tail; echo ${pipestatus[1]}", 'make | tail; echo "$? ${pipestatus[1]}"',
                    'make | tail; echo "${pipestatus[1]:-${PIPESTATUS[0]}}"',
                    'make | tail; echo "${PIPESTATUS[0]:-${pipestatus[1]}}"', "echo $PIPESTATUS_FILE",
                    'make | tail; echo "${PIPESTATUS[0]}${pipestatus[1]}"',
                    "a | b; case $ZSH_VERSION in ?*) rc=${pipestatus[1]} ;; *) rc=${PIPESTATUS[0]} ;; esac",
                    # シェルを調べた範囲（パイプの後の `[[ ]]` は bash で値を上書きするが、検出しない）
                    'a | b; if [[ -n $ZSH_VERSION ]]; then rc=${pipestatus[1]}; else rc=${PIPESTATUS[0]}; fi',
                    'a | b; [[ -n $BASH_VERSION ]] && rc=${PIPESTATUS[0]}',
                    'a | b; [[ -n $ZSH_VERSION ]] && rc=${pipestatus[1]} || rc=${PIPESTATUS[0]}',
                    '[[ -n $BASH_VERSION ]] && { a | b; rc=${PIPESTATUS[0]}; }',
                    '[[ -n $ZSH_VERSION ]] && a | b || printf x | c ${PIPESTATUS[0]}',
                    "if [[ -v BASH_VERSION ]]; then a | b; rc=${PIPESTATUS[0]}; fi",
                    "if (( ${+ZSH_VERSION} )); then a; else rc=${PIPESTATUS[0]}; fi",
                    "if ! [[ -n $ZSH_VERSION ]]; then rc=${PIPESTATUS[0]}; fi",
                    "if [ -n \"$BASH_VERSINFO\" ]; then rc=${PIPESTATUS[0]}; fi",
                    "if [[ $SHELL == *zsh ]]; then a; else rc=${PIPESTATUS[0]}; fi",
                    "if a && [[ -z $ZSH_VERSION ]]; then rc=${PIPESTATUS[0]}; fi",
                    "a | b; [[ -n ${PIPESTATUS+x} ]] && rc=${PIPESTATUS[0]}",
                    'if [[ -n $BASH_VERSION ]]; then if a; then b; fi; a | b; rc=${PIPESTATUS[0]}; fi',
                    "case $BASH_VERSION in ?*) a | b; rc=${PIPESTATUS[0]} ;; esac",
                    # 自分で代入してから読む
                    "a | b; PIPESTATUS=(${pipestatus[@]}); rc=${PIPESTATUS[1]}",
                    "if a; then PIPESTATUS=(0); rc=${PIPESTATUS[1]}; fi",
                    # 置換の中の `$?` は、その中の直前のコマンドの値
                    "a | tail; x=${y:-$(b; printf %s $?)}", "a | tail\ncat <<EOF\n$(b; printf %s $?)\nEOF",
                    # 参照ではない文字列
                    "grep 'PIPESTATUS[0]' f", "cat <<EOF\n\\${PIPESTATUS[0]} PIPESTATUS[0]\nEOF",
                    # bash に渡すスクリプトと、ただの文字列
                    "bash -c 'a | tail; echo ${PIPESTATUS[0]} $?'", "echo 'PIPESTATUS'; grep PIPESTATUS f; [[ PIPESTATUS == x ]]",
                    "bash <<'EOF'\na | tail; echo ${PIPESTATUS[0]} $?\nEOF",
                    "cat > x.sh <<'EOF'\na | tail\necho $?\nEOF"):
            with self.subTest(cmd=cmd):
                self.assertPassedQuietly(self.run_cmd(cmd))

    # --- 黙る ---
    def test_silent_when_the_shell_is_not_zsh(self):
        for shell in ("/bin/bash", "", "/usr/local/bin/fish"):
            with self.subTest(shell=shell):
                self.assertPassedQuietly(self.run_cmd('a | tail; echo "$? ${PIPESTATUS[0]}"', shell=shell))
                self.assertPassedQuietly(self.run_cmd('git show "$h:code/x"', shell=shell))

    def test_claude_code_shell_wins_over_shell(self):
        res = self.run_cmd('git show "$h:code/x"', shell="/bin/zsh", CLAUDE_CODE_SHELL="/bin/bash")
        self.assertPassedQuietly(res)
        res = self.run_cmd('git show "$h:code/x"', shell="/bin/bash", CLAUDE_CODE_SHELL="/bin/zsh")
        self.assertBlocked(res, "修飾子")

    def test_pipestatus_is_allowed_only_where_the_shell_was_tested(self):
        for cmd in ("echo $ZSH_VERSION; a | b; rc=${PIPESTATUS[0]}",     # 表示しただけで、調べていない
                    "if a; then [[ -n $BASH_VERSION ]] && b; c; d; e | f; rc=${PIPESTATUS[0]}; fi",
                    # `\$` の後ろの展開も読む
                    "a | b\nbash <<EOF\necho \\$HOME ${PIPESTATUS[0]}\nEOF"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.run_cmd(cmd), "PIPESTATUS は無く")
        self.assertPassedQuietly(self.run_cmd(
            "if a; then b; elif [[ -n $BASH_VERSION ]]; then c; d; e | f; rc=${PIPESTATUS[0]}; fi"))

    def test_a_pipe_from_a_bare_passthrough_command_is_not_a_case_pattern(self):
        self.assertFired(self.run_cmd("cat | tail -3; echo $?"), "パイプの直後の `$?`")

    def test_silent_for_forms_zsh_reads_literally(self):
        """zsh で実測して字面どおりに動く形."""
        for cmd in ('echo "${h}:code"', 'git show "$ref":code/x', 'echo "$h:8080"', 'echo "$h:b"',
                    "echo '$h:code'", "[[ a == b ]]", "x=1; y=a=b", "grep --include='*.sh' x .",
                    "find . -name '*.py'", "ls *.md", 'echo -e "a\\tb"', "printf 'a\\nb'",
                    "PATH=/x:$PATH cmd", "mypath=1; echo $mypath", "git status", "echo hello",
                    '[ "$a" = b ]', "for", "echo", "local", "read",
                    # 事前フィルタ（echo）を通して検出器まで届かせる形
                    '[ "$a" = b ] && echo ok', "echo x; for", "echo x; local",
                    "cat <<'EOF'\n$h:code\nfor path in x\nEOF"):
            with self.subTest(cmd=cmd):
                self.assertPassedQuietly(self.run_cmd(cmd))

    def test_silent_when_the_command_cannot_be_parsed(self):
        self.assertPassedQuietly(self.run_cmd("echo 'unterminated $h:code"))

    def test_silent_for_non_bash_tool(self):
        """**matcher 単独に依存しない**二重ゲート（.claude/rules/hooks.md）."""
        res = self.run_hook({"tool_name": "Edit", "tool_input": {"command": 'git show "$h:c"'}},
                            env_extra={"SHELL": "/bin/zsh", "CLAUDE_CODE_SHELL": ""})
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)



class GhReadGuardTest(HookTestCase):
    """gh-read-guard（GitHub issue #299）。**黙る条件を厚く見る** — 全 Bash 呼び出しに効く.

    `gh run list --commit <短縮 SHA>` は止め、`gh issue|pr view --comments`（`--json` なし）は
    止めずにコンテキストへ出す。
    """

    PLUGIN = "guardrail-protect"
    SCRIPT = "hooks/scripts/gh-read-guard.sh"
    FULL = "a07c5dd3e6f5464e127f6b0887f5eaba78c32454"

    def run_cmd(self, command: str):
        return self.run_hook(self.bash_payload(command))

    def assertBlocked(self, res, contains: str):
        self.assertEqual(res.returncode, 2, res)
        self.assertIn(contains, res.stderr)
        self.assertSilent(res)

    def assertPassedQuietly(self, res):
        """rc 0・注入なし・**stderr も空**（検出器が例外で落ちて黙った回を通さない）."""
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)
        self.assertEqual(res.stderr, "", res)

    # --- 止める ---
    def test_blocks_a_short_sha_given_to_run_list(self):
        for cmd in ("gh run list --commit 66f6abb", "gh run list --commit=66f6abb --json x",
                    "gh run list -c fe6f22f5 -L 1", "gh run list --repo o/r --commit 'b6244d9'",
                    "gh run list --commit ABCD", "gh run list --commit " + self.FULL[:39]):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.run_cmd(cmd), "git rev-parse")

    def test_reserved_words_wrappers_and_repo_flags_are_skipped(self):
        """予約語・前置き（とその引数）・`-R` / `--repo` を挟んでも、コマンドの位置の gh を見つける."""
        for cmd in ("time gh run list -c 66f6abb", "if true; then gh run list --commit 66f6abb; fi",
                    "timeout 60 gh run list -c 66f6abb", "watch -n 30 gh run list -c 66f6abb",
                    "env FOO=1 gh run list -c 66f6abb", "exec gh run list -c 66f6abb",
                    "timeout 5m gh run list --commit 66f6abb", "gh run -R cli/cli list -c 66f6abb",
                    "gh -R a/b run list --commit 66f6abb", "gh --repo=a/b run list --commit 66f6abb"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.run_cmd(cmd), "完全な SHA")
        self.assertFired(self.run_cmd("gh pr -R a/b view 1 --comments"), "gh pr view <番号>")

    def test_the_same_hit_is_reported_once(self):
        res = self.run_cmd("gh run list --commit 66f6abb; gh run list --commit 66f6abb")
        self.assertBlocked(res, "--commit 66f6abb")
        self.assertEqual(res.stderr.count("`gh run list --commit 66f6abb`"), 1, res.stderr)

    def test_a_short_sha_inside_a_loop_or_substitution_is_found(self):
        """実測の形: CI 待ちのループと、コマンド置換の中の呼び出し、行継続."""
        for cmd in ("until s=$(gh run list --commit 837238f --json status); do sleep 30; done",
                    'for i in 1 2; do id=$(gh run list -c 2feb64e3 --json d); [ -n "$id" ] && break; done',
                    "gh run list \\\n  --commit 66f6abb"):
            with self.subTest(cmd=cmd):
                self.assertBlocked(self.run_cmd(cmd), "完全な SHA")

    def test_the_comments_note_rides_along_with_a_block(self):
        res = self.run_cmd("gh run list --commit 66f6abb; gh issue view 3 --comments")
        self.assertBlocked(res, "--commit 66f6abb")
        self.assertIn("TTY", res.stderr)

    def test_comments_without_json_only_warn(self):
        for cmd in ("gh issue view 299 --comments", "gh pr view 12 -c",
                    "gh issue view 3 --comments 2>&1 | head", "n=$(gh issue view 7 --comments | wc -l)"):
            with self.subTest(cmd=cmd):
                res = self.run_cmd(cmd)
                self.assertEqual(res.returncode, 0, res)
                self.assertFired(res, "--json title,body,comments")

    # --- 黙る ---
    def test_silent_for_a_full_sha_or_a_dynamic_value(self):
        for cmd in ("gh run list --commit " + self.FULL, 'gh run list --commit "$(git rev-parse 66f6abb)"',
                    'gh run list --commit "$SHA"', "gh run list --commit $sha --json x",
                    "gh run list --commit 66f", "gh run list --commit main", "gh run list --commit",
                    "gh run list -L 5 -c", "gh run view 123 -c 66f6abb"):
            with self.subTest(cmd=cmd):
                self.assertPassedQuietly(self.run_cmd(cmd))

    def test_silent_for_comments_with_json_or_web(self):
        for cmd in ("gh issue view 3 --comments --json comments", "gh issue view 3 --json=body --comments",
                    "gh pr view 3 --comments --web", "gh issue view 3 -c -w", "gh issue view 3 -c && echo",
                    "gh issue list --search x -c", "gh issue comment 3 --body x -c"):
            with self.subTest(cmd=cmd):
                res = self.run_cmd(cmd)
                if cmd == "gh issue view 3 -c && echo":
                    self.assertFired(res, "TTY")    # 前提: 同じ形で `--json` / `--web` が無ければ鳴る
                    continue
                self.assertPassedQuietly(res)

    def test_silent_when_the_text_is_an_argument_of_another_command(self):
        """echo / grep / jq の引数に現れた字面は gh の呼び出しではない（実測で混ざっていた形）."""
        for cmd in ('echo "gh run list --commit 66f6abb"', "grep -rn 'gh issue view 3 --comments' .",
                    "jq -nc --arg s 'gh issue view N --comments を非 TTY で' '{s:$s}'",
                    "git log --grep 'gh run list --commit 66f6abb'", "high -c 66f6abb run list",
                    "cat <<'EOF'\ngh run list --commit 66f6abb\nEOF", "sudo -u root gh run list -c 66f6abb",
                    "timeout x gh run list -c 66f6abb"):
            with self.subTest(cmd=cmd):
                self.assertPassedQuietly(self.run_cmd(cmd))

    def broken_copy(self):
        """検出器を `exit 3` に差し替えたプラグインの複製（起動したら Unexpected が出る）."""
        import shutil
        alt = self.isolated_project_dir() / "plugin-copy"
        if not alt.exists():
            shutil.copytree(ROOT / "guardrail-protect", alt)
        (alt / "hooks" / "scripts" / "detect-gh-read-traps.py").write_text("raise SystemExit(3)\n")
        return alt

    def test_the_prefilter_does_not_start_the_detector(self):
        """事前フィルタの両側で python を起動しない（検出器が壊れていても stderr は空）."""
        alt = self.broken_copy()
        for cmd in ("git status -c x", "gh run list", "gh pr view 3", "echo hello"):
            with self.subTest(cmd=cmd):
                res = self.run_hook(self.bash_payload(cmd), env_extra={"CLAUDE_PLUGIN_ROOT": str(alt)})
                self.assertPassedQuietly(res)
        res = self.run_hook(self.bash_payload("gh run list -c x"), env_extra={"CLAUDE_PLUGIN_ROOT": str(alt)})
        self.assertIn("rc=3", res.stderr, "前提: フィルタを通る形では検出器が起動する")

    def test_silent_when_the_command_cannot_be_parsed(self):
        self.assertPassedQuietly(self.run_cmd("gh run list --commit 66f6abb 'unterminated"))

    def test_silent_for_non_bash_tool(self):
        """**matcher 単独に依存しない**二重ゲート（.claude/rules/hooks.md）."""
        res = self.run_hook({"tool_name": "Edit", "tool_input": {"command": "gh run list --commit 66f6abb"}})
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)

    def test_malformed_input_does_not_block(self):
        res = self.run_hook(raw="{ this is not json")
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr, "正常系の分岐で ERR trap を踏んでいる")

    def test_missing_python3_is_loud(self):
        res = self.run_hook(self.bash_payload("gh run list --commit 66f6abb"),
                            env_extra={"PATH": self.path_with_only("jq")})
        self.assertEqual(res.returncode, 0, res)
        self.assertIn("python3 not installed", res.stderr, res)

    def test_a_broken_detector_is_loud(self):
        """検出器の非ゼロを握り潰さない（握り潰すとガードが黙って無効化される / gh-ref-guard と同じ）."""
        res = self.run_hook(self.bash_payload("gh run list --commit 66f6abb"),
                            env_extra={"CLAUDE_PLUGIN_ROOT": str(self.broken_copy())})
        self.assertEqual(res.returncode, 0, res)
        self.assertIn("detector failed (rc=3)", res.stderr, res)


class TranscriptCountGuardTest(HookTestCase):
    """transcript-count-guard（GitHub issue #342）。**黙る条件を厚く見る** — 全 Bash 呼び出しに効く.

    transcript を grep で数えるとき、パターンが system prompt のツール定義・スキル一覧にも当たる形なら
    止めずにコンテキストへ出す。
    """

    PLUGIN = "guardrail-protect"
    SCRIPT = "hooks/scripts/transcript-count-guard.sh"
    T = "~/.claude/projects/-Users-x-repo/*.jsonl"

    def run_cmd(self, command: str):
        return self.run_hook(self.bash_payload(command))

    def assertPassedQuietly(self, res):
        """rc 0・注入なし・**stderr も空**（検出器が例外で落ちて黙った回を通さない）."""
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)
        self.assertEqual(res.stderr, "", res)

    def assertNoticed(self, res, contains: str = ""):
        self.assertEqual(res.returncode, 0, res)
        self.assertFired(res, 'select(.type=="assistant")')
        self.assertEqual(res.stderr, "", res)
        if contains:
            self.assertIn(contains, res.context)

    # --- 知らせる ---
    def test_the_three_recorded_miscounts_are_noticed(self):
        """誤計数した既知の 3 件の形。10-24 / 10-25 は `"name":"mcp__…"` の形で数えていた."""
        for cmd in (
            "cd ~/.claude/projects && find . -name '*.jsonl' -newermt 2026-10-20 | xargs grep -l "
            "'\"name\":\"mcp__plugin_dev-workflow_chrome-devtools__lighthouse_audit\"' | wc -l",
            "grep -c -E '\"name\":\"mcp__[^\"]*(lighthouse_audit|performance_start_trace)\"' " + self.T,
            "cd ~/.claude/projects && for pat in 'bdd-spec:create-spec' 'bdd-spec:evaluate-spec'; do "
            'echo "$pat $(grep -rl -E "$pat" . | wc -l)"; done',
        ):
            with self.subTest(cmd=cmd):
                self.assertNoticed(self.run_cmd(cmd))

    def test_each_counting_form_is_noticed(self):
        for cmd in ("grep -c 'code-review:self-review' " + self.T,
                    "grep --count 'code-review:self-review' " + self.T,
                    "grep -rlc 'code-review:self-review' ~/.claude/projects",
                    "rg -c 'code-review:self-review' ~/.claude/projects",
                    "grep -o 'mcp__[a-z_]*' " + self.T + " | sort | uniq -c",
                    "grep -l mcp__github__create_issue " + self.T + " | wc -l"):
            with self.subTest(cmd=cmd):
                self.assertNoticed(self.run_cmd(cmd))

    def test_each_tool_name_form_is_noticed(self):
        """`"name":"<tool>"` もツール定義に当たる（issue 本文の案では黙る側にあった形）."""
        for pattern in ("'\"name\":\"Skill\"'", '"\\"name\\": \\"Skill\\""', "Skill", "TodoWrite",
                        "'\"name\":\"mcp__github__create_issue\"'", "mcp__github__create_issue"):
            with self.subTest(pattern=pattern):
                self.assertNoticed(self.run_cmd("grep -c %s %s" % (pattern, self.T)))

    def test_the_notice_quotes_the_grep(self):
        self.assertNoticed(self.run_cmd("grep -c 'code-review:self-review' " + self.T), "code-review:self-review")

    # --- 黙る ---
    def test_silent_outside_the_transcript_dir(self):
        for cmd in ("grep -c 'code-review:self-review' a.jsonl",
                    "grep -c 'code-review:self-review' ~/.claude/projects/-x/memory/MEMORY.md",
                    "grep -rc Skill ~/.claude/projects/-Users-x-repo/memory/"):
            with self.subTest(cmd=cmd):
                self.assertPassedQuietly(self.run_cmd(cmd))
        # 前提: memory と transcript の両方を見るなら鳴る
        self.assertNoticed(self.run_cmd("grep -c Skill ~/.claude/projects/-x/memory/a.md " + self.T))

    def test_silent_when_already_narrowed_to_tool_use(self):
        for cmd in ("jq -c 'select(.type==\"assistant\") | .message.content[]? | select(.type==\"tool_use\") "
                    "| .name' " + self.T + " | grep -c Skill",
                    "python3 -c 'import json,sys\nfor l in sys.stdin:\n  b=json.loads(l)\n"
                    "  print(b.get(\"type\") == \"tool_use\")' < " + self.T + " | grep -c Skill"):
            with self.subTest(cmd=cmd):
                self.assertPassedQuietly(self.run_cmd(cmd))

    def test_silent_when_not_counting(self):
        """retro の transcript サルベージ（自己訂正の語を見るだけ）と、ファイルを探すだけの grep."""
        for cmd in ("grep -l 'code-review:self-review' " + self.T + " | head -3",
                    "grep -n mcp__github__create_issue " + self.T,
                    "grep -o Skill " + self.T + " | head",
                    "grep 'mcp__github__create_issue' " + self.T + " | cut -c 1-200",
                    "grep -h '間違えていた' " + self.T + " | head -5"):
            with self.subTest(cmd=cmd):
                self.assertPassedQuietly(self.run_cmd(cmd))

    def test_silent_for_patterns_only_found_inside_tool_use(self):
        """tool_use ブロックの中にしか無い並びは定義行に当たらない（実測: api-request-shape 0 / prompt_snapshot 0）."""
        for pattern in ("'\"skill\":\"code-review:self-review\"'", '"\\"skill\\": \\"code-review:self-review\\""',
                        "'\"name\":\"Skill\",\"input\"'", "'\"type\":\"tool_use\",\"id\":\"[^\"]*\",\"name\":\"Bash\"'",
                        "'command-name>/code-review:self-review'"):
            with self.subTest(pattern=pattern):
                self.assertPassedQuietly(self.run_cmd("grep -c %s %s" % (pattern, self.T)))

    def test_silent_for_words_that_are_not_tool_or_skill_names(self):
        for pattern in ("Read", "'issue:completed'", "'commit:created'", "'type:assistant'", "'https://x'",
                        "hookify:list", "lighthouse_audit", "'2026-10-30T04:37'"):
            with self.subTest(pattern=pattern):
                self.assertPassedQuietly(self.run_cmd("grep -c %s %s" % (pattern, self.T)))

    def test_a_variable_pattern_is_judged_by_its_for_list(self):
        loop = "for s in %s; do grep -c \"$s\" " + self.T + "; done"
        self.assertNoticed(self.run_cmd(loop % "'code-review:self-review' 'lighthouse'"))
        self.assertNoticed(self.run_cmd(loop % "'\"name\":\"Skill\"'"))
        for items in ("'\"skill\":\"code-review:self-review\"'", "'間違' '誤り'"):
            with self.subTest(items=items):
                self.assertPassedQuietly(self.run_cmd(loop % items))
        self.assertPassedQuietly(self.run_cmd('grep -c "$PAT" ' + self.T))  # リストが無ければ判定しない
        # 変数がファイルのほう（パターンは直書き）なら、for のリストではなくパターンで判定する
        self.assertNoticed(self.run_cmd('for f in ' + self.T + '; do grep -c Skill "$f"; done'))

    def broken_copy(self):
        """検出器を `exit 3` に差し替えたプラグインの複製（起動したら Unexpected が出る）."""
        import shutil
        alt = self.isolated_project_dir() / "plugin-copy"
        if not alt.exists():
            shutil.copytree(ROOT / "guardrail-protect", alt)
        (alt / "hooks" / "scripts" / "detect-transcript-count.py").write_text("raise SystemExit(3)\n")
        return alt

    def test_the_prefilter_does_not_start_the_detector(self):
        """事前フィルタの両側で python を起動しない（検出器が壊れていても stderr は空）."""
        alt = self.broken_copy()
        for cmd in ("ls ~/.claude/projects", "grep -c Skill a.jsonl", "echo hello"):
            with self.subTest(cmd=cmd):
                res = self.run_hook(self.bash_payload(cmd), env_extra={"CLAUDE_PLUGIN_ROOT": str(alt)})
                self.assertPassedQuietly(res)
        res = self.run_hook(self.bash_payload("grep -c x " + self.T), env_extra={"CLAUDE_PLUGIN_ROOT": str(alt)})
        self.assertIn("rc=3", res.stderr, "前提: フィルタを通る形では検出器が起動する")

    def test_silent_for_non_bash_tool(self):
        """**matcher 単独に依存しない**二重ゲート（.claude/rules/hooks.md）."""
        res = self.run_hook({"tool_name": "Edit", "tool_input": {"command": "grep -c Skill " + self.T}})
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)

    def test_malformed_input_does_not_block(self):
        res = self.run_hook(raw="{ this is not json")
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr, "正常系の分岐で ERR trap を踏んでいる")

    def test_missing_python3_is_loud(self):
        res = self.run_hook(self.bash_payload("grep -c Skill " + self.T), env_extra={"PATH": self.path_with_only("jq")})
        self.assertEqual(res.returncode, 0, res)
        self.assertIn("python3 not installed", res.stderr, res)

    def test_a_broken_detector_is_loud(self):
        """検出器の非ゼロを握り潰さない（握り潰すとガードが黙って無効化される）."""
        res = self.run_hook(self.bash_payload("grep -c Skill " + self.T),
                            env_extra={"CLAUDE_PLUGIN_ROOT": str(self.broken_copy())})
        self.assertEqual(res.returncode, 0, res)
        self.assertIn("detector failed (rc=3)", res.stderr, res)


class BranchDriftTest(HookTestCase):
    """git の書き込みの前に、自分の知らない間にブランチが変わっていたら止める（GitHub issue #270）.

    PostToolUse の record が「このセッションの直前のコマンドの後のブランチ」を記録し、
    PreToolUse の guard がそれと照合する。**黙る条件を厚く見る**（正当な commit を止めると
    作業が進まない）: 記録が無い・自分で切り替えた・別セッションの記録・書き込みでないコマンド。
    """

    PLUGIN = "guardrail-protect"
    SCRIPT = "hooks/scripts/branch-drift-guard.sh"
    RECORD = "hooks/scripts/branch-drift-record.sh"

    def repo(self) -> tuple[TempGitRepo, Path]:
        t = TempGitRepo()
        path = t.__enter__()
        self.addCleanup(t.__exit__, None, None, None)
        return t, path

    def record(self, repo: Path, sid: str = "s1") -> None:
        saved = self.SCRIPT
        self.SCRIPT = self.RECORD
        try:
            res = self.run_hook(self.bash_payload("ls", session_id=sid, cwd=str(repo)), cwd=repo)
        finally:
            self.SCRIPT = saved
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)
        self.assertNotIn("Unexpected", res.stderr)

    def guard(self, repo: Path, command: str = "git commit -m x", sid: str = "s1"):
        return self.run_hook(self.bash_payload(command, session_id=sid, cwd=str(repo)), cwd=repo)

    def test_blocks_a_write_after_someone_else_switched(self):
        git, repo = self.repo()
        git.branch("feat-a")
        self.record(repo)
        git.branch("feat-b")  # 別セッションが切り替えた
        res = self.guard(repo, "git merge main")
        self.assertEqual(res.returncode, 2, res)
        self.assertIn("feat-a", res.stderr)
        self.assertIn("feat-b", res.stderr)
        self.assertIn("worktree", res.stderr, "一時 worktree の案内を添える")

    def test_retry_after_a_block_passes(self):
        """止めたら記録を今のブランチに更新する — 意図を確かめた再実行は通す."""
        git, repo = self.repo()
        git.branch("feat-a")
        self.record(repo)
        git.branch("feat-b")
        self.assertEqual(self.guard(repo).returncode, 2)
        res = self.guard(repo)
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)

    def test_each_write_subcommand_is_checked(self):
        for cmd in ("git commit -m x", "git push", "git rebase main", "git reset --hard HEAD~1",
                    "git -c user.name=x commit -m y", "cd sub && git pull", "git cherry-pick abc"):
            with self.subTest(cmd=cmd):
                git, repo = self.repo()
                git.branch("feat-a")
                self.record(repo)
                git.branch("feat-b")
                self.assertEqual(self.guard(repo, cmd).returncode, 2, cmd)

    # --- 黙る条件 ---
    def test_silent_without_a_record(self):
        """照合元が無い（セッションの最初の書き込み）なら何もしない（後方互換）."""
        with TempGitRepo() as repo:
            res = self.guard(repo)
            self.assertEqual(res.returncode, 0, res)
            self.assertSilent(res)
            self.assertNotIn("Unexpected", res.stderr)

    def test_silent_when_the_branch_is_unchanged(self):
        git, repo = self.repo()
        git.branch("feat-a")
        self.record(repo)
        res = self.guard(repo)
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)

    def test_silent_after_own_switch_was_recorded(self):
        """自分の checkout は直後の PostToolUse で記録されるので止めない."""
        git, repo = self.repo()
        git.branch("feat-a")
        self.record(repo)
        git.branch("feat-b")  # 自分の Bash で切り替えた
        self.record(repo)     # その Bash の PostToolUse
        self.assertEqual(self.guard(repo).returncode, 0)

    def test_silent_for_another_sessions_record(self):
        """記録はセッションごと。別セッションの記録とは照合しない."""
        git, repo = self.repo()
        git.branch("feat-a")
        self.record(repo, sid="other")
        git.branch("feat-b")
        self.assertEqual(self.guard(repo, sid="s1").returncode, 0)

    def test_silent_for_read_only_git_and_lookalikes(self):
        git, repo = self.repo()
        git.branch("feat-a")
        self.record(repo)
        git.branch("feat-b")
        for cmd in ("git status", "git log --oneline", "git diff", "git checkout feat-a",
                    "git commitish", "git -C ../other commit -m x", "legit commit"):
            with self.subTest(cmd=cmd):
                res = self.guard(repo, cmd)
                self.assertEqual(res.returncode, 0, (cmd, res))
                self.assertSilent(res)

    def test_silent_outside_a_git_repo_and_with_unsafe_session_ids(self):
        with tempfile.TemporaryDirectory() as d:
            res = self.guard(Path(d))
            self.assertEqual(res.returncode, 0, res)
            self.assertNotIn("Unexpected", res.stderr)
        with TempGitRepo() as repo:
            res = self.guard(repo, sid="../escape")
            self.assertEqual(res.returncode, 0, res)

    def test_silent_for_other_tools_and_broken_input(self):
        with TempGitRepo() as repo:
            res = self.run_hook({"tool_name": "Edit", "tool_input": {}}, cwd=repo)
            self.assertEqual(res.returncode, 0, res)
            res = self.run_hook(raw="{not json", cwd=repo)
            self.assertEqual(res.returncode, 0, res)


if __name__ == "__main__":
    unittest.main()

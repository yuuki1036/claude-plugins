#!/usr/bin/env python3
"""code-review 同梱スクリプトの回帰テスト（CLI 境界越し）.

**なぜ subprocess なのか**: 対象は bash の CLI サブコマンド（`review-timing.sh mark t2` /
`publish-review-event.sh --payload ...`）で、**実際の呼ばれ方をそのまま再現できる**のが
内部関数の直接テストより価値が高い。bats を入れれば bash 関数を直接叩けるが、
**新規の外部依存**になり CI（現状 python3 + bash のみ）にも入れる必要がある。
python の subprocess なら既存の `unittest discover` にそのまま載り、
回帰テストを回す経路（CI / `run-tests.py` の手動実行）に**設定変更なしで**乗る。

**なぜこの範囲なのか**: 全分岐の網羅は費用が見合わない（`review-retro.sh` だけで 720 行）。
**v2.66.0〜v2.67.1 のセルフレビューで「回帰テストがあれば捕まえられた」と分類された
6 件の経路**から始める — その 6 件は agent 8 体を回して見つけたもので、
ここが埋まればレビューは判断が要る層に集中できる（`findings_class` の `test` 比率で測る）。

実行:
  python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import select
import shutil
from datetime import datetime, timedelta, timezone
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from git_env import scrub

REPO = Path(__file__).resolve().parents[3]
PLUGIN = REPO / "code-review"
TIMING = PLUGIN / "scripts" / "review-timing.sh"
PUBLISH = PLUGIN / "scripts" / "publish-review-event.sh"
RETRO = PLUGIN / "scripts" / "review-retro.sh"
BACKFILL = PLUGIN / "scripts" / "review-backfill.sh"
MEASURE = PLUGIN / "scripts" / "measure-tokens.sh"

#: 計測の設定 dir（label / salt / post-publish）に置く既定の salt。テストは実機の
#: `~/.config/claude-review` に触れない（`CLAUDE_REVIEW_CONFIG_DIR` で使い捨ての dir へ向ける）
TEST_SALT = "5a" * 32


def hmac8(text: str, salt: str = TEST_SALT) -> str:
    """期待値の HMAC はスクリプトの実装を import せず、ここで独立に計算する."""
    return hmac.new(salt.encode("ascii"), text.encode("utf-8"), hashlib.sha256).hexdigest()[:8]

# 最小構成の payload（層のオブジェクトは必ず入れる契約 / orchestration-measurement.md `## 16`）
BASE_PAYLOAD = {
    "pr": "local",
    "effort": "high",
    "size_tier": "medium",
    "missing_coverage": [],
    "pre_adjust_counts": {"blocker": 0, "critical": 0, "major": 1, "minor": 0},
    "below_threshold_counts": {"blocker": 0, "critical": 0, "major": 0, "minor": 0},
    "adversarial_verify": {"fired": True, "skip_reason": None},
    "recall_skeptic": {"fired": False, "skip_reason": "no-surface"},
    "meta_reviewer": {"fired": False, "skip_reason": "effort"},
    "findings_class": {"lint": 0, "test": 0, "judgement": 1},
    # **報告件数 4 つは必須で 0 件でも省かない**（#215 / #238 で fail-fast）。無いと publish が
    # 止まるので、既定の fixture は契約どおりにしておく
    "blocker_count": 0, "critical_count": 0, "major_count": 1, "minor_count": 0,
    # 層別キー。欠けると `payload:severity_threshold` が立つ（#252）
    "severity_threshold": "MAJOR",
    "agents": {"explorer": 0, "reviewer": 2},
    # self-review だけの層（#243）。既定の publish は self-review なので、無いと `payload:md_polish` が立つ
    "md_polish": {"fired": False, "skip_reason": "no-md-prose", "suggested": 0},
    # 中核が組み込みの skill（self-review と review）の層（#691・#712）。既定は「見る差分が無く組み込みを起動しなかった回」にして、
    # 申告体数と `builtin-not-invoked` に効かせない（効かせるテストは `BuiltinLayerTest` が組む）
    "builtin_review": {"fired": False, "skip_reason": "no-delta", "launched": 0, "target": "none",
                       "pushed_skipped": 0,
                       "returned": {"important": 0, "pre_existing": 0, "nit": 0},
                       "excluded": 0, "demoted": 0},
    # 同じく両 skill の層（#701・#712）。既定はシグナルが無く comment-accuracy の reviewer を起動しなかった回
    "comment_accuracy": {"fired": False, "skip_reason": "no-signal"},
    # 両 skill の層（#774）。既定は CLAUDE.md が規約の文書を指していない回
    "claude_md_compliance": {"fired": False, "skip_reason": "no-rule-docs"},
    # self-review だけの層（#717）
    "comment_polish": {"fired": False, "skip_reason": "no-signal", "suggested": 0},
}


class ScriptTestBase(unittest.TestCase):
    """一時 git repo + 専用 TMPDIR で各テストを隔離する.

    計測ファイルは `TMPDIR` 配下に作られるので、**テストごとに `TMPDIR` を分ければ自動的に
    分かれる**（並行実行しても衝突しない）。識別子（session id / 無ければ `--show-toplevel` /
    #247）が同じでも、置き場所が別なので衝突しない。
    """

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)
        (self.root / "tmp").mkdir()
        # 計測の設定 dir（label / salt / post-publish）は**使い捨てリポジトリの外**に置く。中に置くと
        # untracked のファイルとして diff の規模の数え上げに混ざる。salt は既知の値を置いておく
        # （HMAC の期待値を独立に作るため）。salt の新規作成を見るテストは消してから走らせる
        self._cfg_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._cfg_tmp.cleanup)
        self.review_config = Path(self._cfg_tmp.name).resolve() / "review-config"
        self.review_config.mkdir()
        (self.review_config / "salt").write_text(TEST_SALT + "\n", encoding="ascii")
        # **ここも `_env()` を通す**。`_env()` にだけスクラブが入っていて `setUp` に
        # 入っていなかったため、linked worktree から commit すると `git init` 以降が
        # **実リポジトリ**に当たっていた（GitHub issue #158 / 詳細は `git_env` の docstring）
        env = self._env()
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True, env=env)
        # **リポジトリ内に author を設定する**。env の `GIT_AUTHOR_*` は init commit にしか
        # 効かず、テストが独自に `git commit` すると **CI（global config が無い環境）で
        # だけ失敗する**（実測: ubuntu で `git commit` が黙って失敗し、rename のはずの diff が
        # 「新規ファイル」になってテストが落ちた）
        for key, value in (("user.email", "t@example.com"), ("user.name", "t")):
            subprocess.run(["git", "config", key, value], cwd=self.root, check=True, env=env)
        subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "init"],
                       cwd=self.root, check=True, env=env)

    def _env(self, **extra: str) -> dict[str, str]:
        # **実機の `~/.config/claude-review`（label / salt / post-publish）に触れない**。
        # 触れると開発機に salt を作る・開発機の label がテストの期待値に混ざる・開発機の同期フックが走る
        env = scrub(TMPDIR=str(self.root / "tmp"), CLAUDE_PLUGIN_ROOT=str(PLUGIN),
                    CLAUDE_REVIEW_CONFIG_DIR=str(self.review_config))
        # **ctype は UTF-8 に固定する**（実利用の通常環境に揃える）。C ロケールでは
        # `"$VAR（"` のような日本語隣接の展開が**動いてしまう**ため、UTF-8 でのみ出る
        # `unbound variable`（実測: detect-recent-review.sh の WARN が exit 1 になっていた）を
        # 取りこぼす。LC_ALL があると LC_CTYPE を上書きするので落とす
        env.pop("LC_ALL", None)
        env["LC_CTYPE"] = "C.UTF-8"
        # **実行中の Claude Code セッションの id を継承させない**（GitHub issue #246）。publish は
        # この id から transcript を引くので、継承すると開発機の実 transcript を読んでしまう。
        # 引かせたいテストは `extra` で明示する（`TranscriptFixture.env_home`）
        env.pop("CLAUDE_CODE_SESSION_ID", None)
        # **開発機の `~/.claude/settings.json` を読ませない**（publish は userConfig の報告閾値を
        # そこから引く / GitHub issue #277）。読ませたいテストは `extra` で差し替える
        env["CLAUDE_CONFIG_DIR"] = str(self.review_config / "cc-config")
        env.update(extra)
        return env

    def run_script(self, script: Path, *args: str, env: dict[str, str] | None = None
                   ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(script), *args], cwd=self.root, capture_output=True,
                              text=True, env=env or self._env(), timeout=60)

    def timing(self, *args: str) -> subprocess.CompletedProcess[str]:
        return self.run_script(TIMING, *args)

    def publish(self, payload: dict | None = None, plugin: str = "code-review:self-review",
                *extra: str, env: dict[str, str] | None = None
                ) -> subprocess.CompletedProcess[str]:
        body = json.dumps(payload if payload is not None else BASE_PAYLOAD, ensure_ascii=False)
        return self.run_script(PUBLISH, "--plugin", plugin, *extra, "--payload", body, env=env)

    def events(self) -> list[dict]:
        log = self.root / ".claude" / "events.jsonl"
        if not log.is_file():
            return []
        return [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines() if l.strip()]

    def last_payload(self) -> dict:
        evs = self.events()
        self.assertTrue(evs, "events.jsonl が空")
        return evs[-1]["payload"]

    def ts_file(self) -> Path:
        """計測ファイルの実パス（`start` が stdout に返す）."""
        out = self.timing("start").stdout.strip()
        self.assertTrue(out, "start がパスを返していない")
        return Path(out)

    def signals(self, out: str) -> str:
        """⚠️ シグナル欄だけを返す（欄が無ければ空文字）.

        **`assertNotIn` だけの否定テストは liveness ガードが要る** — 条件式で「欄が無ければ空」に
        倒すと, retro が異常終了して stdout が空でも恒久 pass になる（実測: `fc_total` を壊すと
        肯定系 9 件が落ちるのに否定系 3 件は緑のままだった）。欄の有無自体をここで表明する。
        """
        self.assertIn("## レビュー振り返り", out, "retro が出力していない")
        return out.split("⚠️ シグナル")[-1] if "⚠️ シグナル" in out else ""

    def timeline(self, **markers: int) -> None:
        """計測ファイルを**任意の時間軸で**直接組み立てる.

        `mark` は `date +%s`（実行時刻）しか書けないので、fixture の transcript（固定の
        過去時刻）と別の軸になり、**整合ガードが常に偽になって補完経路を一度も通らない**。
        ここだけはファイルを直接書いて両者を同じ軸に乗せる。

        **`ScriptTestBase` に置く**（GitHub issue #161 のセルフレビュー指摘）: 同じ書式を
        組み立てる helper が 2 つあると、`review-timing.sh` のマーカー行書式が変わったとき
        直す箇所が 2 つになる。
        """
        path = Path(self.timing("start").stdout.strip())
        path.write_text("".join("%s %d\n" % (k, v) for k, v in markers.items()),
                        encoding="utf-8")

    def full_run(self) -> Path:
        """t0 → t1 → wave → t2 まで打った状態を作る."""
        path = self.ts_file()
        self.timing("mark", "t1")
        self.timing("mark", "wave")
        self.timing("mark", "t2")
        return path


class PublishPendingTest(ScriptTestBase):
    """`publish-pending` の状態機械（GitHub issue #133 / v2.66.0 のセルフレビュー指摘）.

    旧版は「計測ファイルが残っているか」だけで判定しており、**publish を試みて失敗した回**
    （＝イベントが書かれず打点も消える最悪の回）を取りこぼしていた。
    """

    def test_silent_before_any_review(self):
        self.assertEqual(self.timing("publish-pending").stderr.strip(), "")

    def test_silent_when_report_not_yet_written(self):
        self.ts_file()
        self.timing("mark", "t1")
        self.assertEqual(self.timing("publish-pending").stderr.strip(), "")

    def test_warns_after_t2_without_publish(self):
        self.full_run()
        self.assertIn("未実施", self.timing("publish-pending").stderr)

    def test_silent_after_successful_publish(self):
        self.full_run()
        self.assertEqual(self.publish().returncode, 0)
        self.assertEqual(self.timing("publish-pending").stderr.strip(), "")

    def test_warns_when_publish_failed(self):
        """**publish を試みて失敗した回でも鳴ること**（旧版はここで無言だった）."""
        self.full_run()
        self.publish(env=self._env(CLAUDE_PLUGIN_ROOT="/nonexistent"))
        self.assertEqual(self.events(), [], "失敗回なのにイベントが書かれている")
        self.assertIn("未実施", self.timing("publish-pending").stderr)

    def test_silent_with_keep_temp_after_success(self):
        """`--keep-temp` は計測ファイルを残すが `pub` マーカーがあるので鳴らない."""
        self.full_run()
        self.publish(None, "code-review:self-review", "--keep-temp")
        self.assertEqual(self.timing("publish-pending").stderr.strip(), "")


class CleanupTest(ScriptTestBase):
    """掃除は publish 成功時のみ（v2.67.1）.

    旧版は成否に関わらず掃除しており、**イベントが書かれなかった回ほど痕跡が残らない**
    という逆向きの縮退だった（打点ごと消えて再 publish もできない）。
    """

    def test_success_removes_timing_file(self):
        path = self.full_run()
        self.publish()
        self.assertFalse(path.exists())

    def test_success_removes_every_temp_file_of_the_review(self):
        """**掃除の対象は種別を増やすたびに漏れる**（残ると TMPDIR に溜まり続ける）.

        prctx / diff / delta / agentctx / oracles / size / corelist / pastrev / plan を実在させてから publish し、全部消えることを見る。
        """
        ts = self.full_run()
        # パスは `lib/review-paths.sh` に問い合わせる（命名規則をテスト側に複製しない）
        made = []
        for kind in ("prctx", "diff", "delta", "agentctx", "oracles", "size", "corelist", "pastrev", "plan"):
            proc = subprocess.run(
                ["bash", "-c", '. "$1/scripts/lib/review-paths.sh"; review_paths_init ""; '
                               'review_path "$2"', "_", str(PLUGIN), kind],
                cwd=self.root, capture_output=True, text=True, env=self._env())
            self.assertEqual(proc.returncode, 0, proc.stderr)
            path = Path(proc.stdout.strip())
            path.write_text("x\n", encoding="utf-8")
            made.append(path)
        self.publish()
        leftovers = [p for p in made if p.exists()]
        self.assertEqual(leftovers, [], "publish 後に一時ファイルが残っている: %s" % leftovers)
        self.assertFalse(ts.exists(), "計測ファイルも消える")

    def test_failure_keeps_timing_file_for_retry(self):
        path = self.full_run()
        self.publish(env=self._env(CLAUDE_PLUGIN_ROOT="/nonexistent"))
        self.assertTrue(path.exists(), "失敗回で計測ファイルが消えている（再 publish できない）")
        # 同じ引数で再実行すれば復旧できる
        self.assertEqual(self.publish().returncode, 0)
        self.assertEqual(len(self.events()), 1)



class DryRunTest(ScriptTestBase):
    """`--dry-run` は組み立てまで走らせて publish だけしない（GitHub issue #194）.

    動機は実測の汚染: 動作確認のため実リポジトリでこのスクリプトを素のまま叩き、計測の
    母集団に検証用の行が 1 件混入した。**`CLAUDE_PROJECT_DIR` を前置きしても効かない** —
    書込先は worktree 対策で `--git-common-dir` から導出した `MAIN_ROOT` に固定される。

    **肯定・否定の両側を置く**（片側だけだと `[ "$DRY_RUN" = "1" ]` の条件反転が生き残る）。
    """

    def dry(self, **kw) -> subprocess.CompletedProcess[str]:
        """`publish()` は第 1・2 引数が payload / plugin なので、追加フラグはその後ろに置く."""
        return self.publish(None, "code-review:self-review", "--dry-run", **kw)

    def test_dry_run_writes_no_event(self):
        self.full_run()
        r = self.dry()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.events(), [], "dry-run なのに events.jsonl に書かれている")

    def test_without_dry_run_still_publishes(self):
        """否定側。フラグを足したことで本番経路が壊れていないこと."""
        self.full_run()
        r = self.publish()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.events()), 1)

    def test_dry_run_prints_the_payload_as_one_json_line_on_stdout(self):
        """stdout は payload 1 行だけ（`| jq .` で読める契約）."""
        self.full_run()
        out = self.dry().stdout.strip()
        self.assertEqual(len(out.splitlines()), 1, "stdout が 1 行でない: %r" % out)
        json.loads(out)  # 壊れていれば例外で落ちる

    def test_dry_run_payload_matches_what_a_real_publish_would_store(self):
        """**dry-run の出力が本番と同じであること**が、この経路で検証する意味の前提.

        期待値を dry-run 自身から作らない（生成と検証が同じ経路を共有すると自己整合で
        通ってしまう / v2.63.1 の SSoT pin と同型）。実 publish の結果と突き合わせる。
        """
        self.full_run()
        dry = json.loads(self.dry().stdout.strip())
        self.full_run()
        self.publish()
        real = self.last_payload()
        # 実行ごとに変わる値は除いて比べる（所要時間・タイムスタンプ由来）
        volatile = {k for k in real if k.startswith("duration_")}
        for key in volatile:
            dry.pop(key, None)
            real.pop(key, None)
        self.assertEqual(dry, real, "dry-run の payload が本番と違う")

    def test_dry_run_does_not_consume_the_timing_file(self):
        """publish 済みマークも掃除もしない（dry-run が本番の状態を進めない）."""
        path = self.full_run()
        self.dry()
        self.assertTrue(path.exists(), "dry-run が計測ファイルを消している")
        # 続けて本番 publish が成立する = 状態が進んでいない
        self.assertEqual(self.publish().returncode, 0)
        self.assertEqual(len(self.events()), 1)
        self.assertFalse(path.exists(), "本番 publish 後は消える")

    def test_dry_run_reports_the_destination_it_skipped(self):
        """書込先を出す（どこを汚さずに済んだかが読めないと確認にならない）."""
        self.full_run()
        err = self.dry().stderr
        self.assertIn("dry-run", err)
        self.assertIn(str(self.root), err, "書込先が出ていない: %r" % err)


class MissingCoverageValidationTest(ScriptTestBase):
    """`missing_coverage` の語彙検証（GitHub issue #132）."""

    def _payload(self, mc) -> dict:
        p = dict(BASE_PAYLOAD)
        if mc is None:
            p.pop("missing_coverage")
        else:
            p["missing_coverage"] = mc
        return p

    def test_identifiers_pass(self):
        r = self.publish(self._payload(["error-handling", "explorer:value-flow-trace"]))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_free_text_is_rejected(self):
        r = self.publish(self._payload(["adversarial-verify: F2 未反証"]))
        self.assertEqual(r.returncode, 1)
        self.assertIn("識別子以外", r.stderr)
        self.assertEqual(self.events(), [], "FATAL なのに publish されている")

    def test_trailing_newline_is_rejected(self):
        """`re.match` + `$` は末尾改行を通す（`fullmatch` でないと綴り割れが復活する）."""
        r = self.publish(self._payload(["recall-skeptic\n"]))
        self.assertEqual(r.returncode, 1)
        self.assertIn("識別子以外", r.stderr)

    def test_non_list_is_rejected(self):
        r = self.publish(self._payload("none"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("配列でない", r.stderr)

    def test_missing_field_becomes_a_gap(self):
        """**フィールドごと落とす逃げ道**を塞ぐ（綴り割れが静かな全欠測に化けない）."""
        self.publish(self._payload(None))
        self.assertIn("payload:missing_coverage", self.last_payload()["measurement_gaps"])


class SkipReasonValidationTest(ScriptTestBase):
    """動的層の `skip_reason` の語彙検証（`missing_coverage` / #132 と同型）.

    **期待値はスクリプトの `SKIP_REASONS` を読まず、doc（`## 16`）から独立に書く** —
    検証機構の期待値をその機構自身で作ると、壊れていても全件 pass する（.claude/rules/tests.md）。
    """

    def _payload(self, field: str, value, *, fired=False) -> dict:
        p = {k: (dict(v) if isinstance(v, dict) else v) for k, v in BASE_PAYLOAD.items()}
        p[field] = {"fired": fired}
        if value is not ...:                      # `...` はキーごと落とす
            p[field]["skip_reason"] = value
        return p

    def test_canonical_vocabulary_passes(self):
        """doc `## 16` が列挙する値は各層とも通る."""
        for field, allowed in (
                ("adversarial_verify",
                 ("effort", "config", "scope", "emergency", "no-eligible-findings", "builtin")),
                ("recall_skeptic", ("effort", "config", "no-surface", "emergency", "scope", "builtin")),
                ("meta_reviewer", ("effort", "config", "no-high-severity", "size-tier",
                                   "emergency", "scope", "builtin")),
                ("md_polish", ("no-md-prose", "embed", "scope", "not-installed")),
                ("builtin_review", ("skill-error", "unparsed", "wrapper-failed", "no-delta")),
                # 既定の publish は self-review なので、review だけの `emergency` は
                # test_comment_accuracy_reasons_are_narrowed_per_skill が見る
                ("comment_accuracy", ("no-signal", "scope", "no-delta")),
                ("claude_md_compliance", ("no-rule-docs", "not-rules", "scope", "no-delta")),
                ("comment_polish", ("no-delta", "no-code-file", "no-signal", "scope"))):
            for reason in allowed:
                with self.subTest(field=field, reason=reason):
                    r = self.publish(self._payload(field, reason))
                    self.assertEqual(r.returncode, 0, r.stderr)

    def test_drifted_spelling_is_rejected(self):
        """実データに出た綴り割れ（`no-surface` → `surface-none` 等）を落とす."""
        for bad in ("surface-none", "surface-not-detected"):
            with self.subTest(bad=bad):
                r = self.publish(self._payload("recall_skeptic", bad))
                self.assertEqual(r.returncode, 1)
                self.assertIn("語彙外", r.stderr)
                self.assertEqual(self.events(), [], "FATAL なのに publish されている")

    def test_retired_reason_is_a_gap_and_a_warn_not_a_failure(self):
        """退役語彙（`effort` / meta の `size-tier`。#655）は語彙内なので通すが、gap と WARN で知らせる.

        publish は新しい回しか通さないので、出たなら SKILL 本文が旧手順のまま読まれている。
        fail-fast にすると計測の 1 回分を丸ごと失う。
        """
        for field, reason in (("adversarial_verify", "effort"), ("recall_skeptic", "effort"),
                              ("meta_reviewer", "effort"), ("meta_reviewer", "size-tier")):
            with self.subTest(field=field, reason=reason):
                r = self.publish(self._payload(field, reason))
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("payload:%s.skip_reason.retired" % field,
                              self.last_payload()["measurement_gaps"])
                self.assertIn("退役語彙", r.stderr)

    def test_current_reasons_and_fired_runs_are_not_retired(self):
        """起動条件の skip 理由と、起動した回（`fired=true`）には `.retired` を立てない."""
        for field, reason, fired in (("adversarial_verify", "no-eligible-findings", False),
                                     ("recall_skeptic", "no-surface", False),
                                     ("meta_reviewer", "no-high-severity", False),
                                     ("meta_reviewer", "effort", True),
                                     ("recall_skeptic", "effort", True)):
            with self.subTest(field=field, reason=reason, fired=fired):
                r = self.publish(self._payload(field, reason, fired=fired))
                self.assertEqual(r.returncode, 0, r.stderr)
                # BASE_PAYLOAD の meta は旧 payload の `effort` なので、対象の層の gap だけを見る
                self.assertNotIn("payload:%s.skip_reason.retired" % field,
                                 self.last_payload()["measurement_gaps"])
                self.assertNotIn("%s.skip_reason が退役語彙" % field, r.stderr)

    def test_vocabulary_is_per_layer(self):
        """**層をまたいだ流用も落とす** — 層ごとにゲートの意味が違う."""
        r = self.publish(self._payload("recall_skeptic", "no-high-severity"))
        self.assertEqual(r.returncode, 1, "meta の語彙が skeptic で通っている")
        r = self.publish(self._payload("meta_reviewer", "no-surface"))
        self.assertEqual(r.returncode, 1, "skeptic の語彙が meta で通っている")

    def test_builtin_review_has_its_own_vocabulary(self):
        """組み込みを包む agent の層（#691）。`builtin` は self-review に無い 3 層の理由で、この層には無い."""
        for bad in ("builtin", "effort", "no-md-prose"):
            with self.subTest(bad=bad):
                r = self.publish(self._payload("builtin_review", bad))
                self.assertEqual(r.returncode, 1, "語彙外の %s が通っている" % bad)
        r = self.publish(self._payload("md_polish", "no-delta"))
        self.assertEqual(r.returncode, 1, "builtin_review の語彙が md_polish で通っている")

    def test_md_polish_has_its_own_vocabulary(self):
        """Markdown 推敲は effort を起動条件に使わないので `effort` を持たない（#243）."""
        r = self.publish(self._payload("md_polish", "effort"))
        self.assertEqual(r.returncode, 1, "起動条件に無い effort が通っている")
        r = self.publish(self._payload("meta_reviewer", "no-md-prose"))
        self.assertEqual(r.returncode, 1, "md_polish の語彙が meta で通っている")

    def test_comment_polish_has_its_own_vocabulary(self):
        """コメント推敲の理由は起動の条件だけ（#717）。`rereview` は実データにあった契約外の値."""
        for bad in ("rereview", "emergency", "no-md-prose", "embed"):
            with self.subTest(bad=bad):
                r = self.publish(self._payload("comment_polish", bad))
                self.assertEqual(r.returncode, 1, "語彙外の %s が通っている" % bad)
                self.assertIn("comment_polish.skip_reason が語彙外", r.stderr)
        self.assertEqual(self.events(), [], "FATAL なのに publish されている")
        r = self.publish(self._payload("comment_accuracy", "no-code-file"))
        self.assertEqual(r.returncode, 1, "comment_polish の語彙が comment_accuracy で通っている")

    def test_comment_polish_without_fired_or_reason_becomes_a_gap(self):
        """旧版の手順の形（理由なし）は止めずに gap で残す（#717）."""
        p = self._payload("comment_polish", ...)
        r = self.publish(p)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("payload:comment_polish.skip_reason", self.last_payload()["measurement_gaps"])
        del p["comment_polish"]["fired"]
        self.publish(p)
        self.assertIn("payload:comment_polish.fired", self.last_payload()["measurement_gaps"])
        self.publish(self._payload("comment_polish", None, fired=True))
        self.assertFalse([g for g in self.last_payload()["measurement_gaps"] if "comment_polish" in g])

    def test_md_polish_without_fired_or_reason_becomes_a_gap(self):
        p = self._payload("md_polish", ...)
        del p["md_polish"]["fired"]
        self.publish(p)
        self.assertIn("payload:md_polish.fired", self.last_payload()["measurement_gaps"])
        self.publish(self._payload("md_polish", ...))
        self.assertIn("payload:md_polish.skip_reason", self.last_payload()["measurement_gaps"])

    def test_free_text_is_rejected(self):
        bad = "effort（high 以下のため）"
        r = self.publish(self._payload("meta_reviewer", bad))
        self.assertEqual(r.returncode, 1)
        self.assertIn("語彙外", r.stderr)
        # **値をそのまま見せる**（`ensure_ascii=True` だと `\uXXXX` になり、日本語の混入では
        # 何を直せばいいのか読めないメッセージになる）
        self.assertIn(bad, r.stderr)

    def test_fired_true_is_not_validated(self):
        """`fired=true` の回は見ない（skip 理由の集計に入らないので実害が無い）.

        ここを厳格にすると、計測に影響しない書き方の揺れで publish が丸ごと死ぬ。
        **語彙外の値で確かめる** — 語彙内の値だと「見ていない」と「見て通した」が同じ結果になる。
        """
        r = self.publish(self._payload("recall_skeptic", "起動したので理由なし", fired=True))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_missing_reason_becomes_a_gap_not_a_failure(self):
        """書き忘れは**寄せ先を推測できない**ので落とさず可視化する（実測 8/49 件）."""
        for value in (None, ...):
            with self.subTest(value=value):
                r = self.publish(self._payload("recall_skeptic", value))
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("payload:recall_skeptic.skip_reason",
                              self.last_payload()["measurement_gaps"])

    def test_recorded_reason_does_not_raise_a_gap(self):
        """**理由が書けている回に gap を立てない** — 立てると欠測率が常時 100% になり、
        「⚠️ が出たときだけ行動する」契約が壊れる（否定側の liveness ガード）."""
        r = self.publish(self._payload("recall_skeptic", "no-surface"))
        self.assertEqual(r.returncode, 0, r.stderr)
        gaps = self.last_payload()["measurement_gaps"]
        self.assertNotIn("payload:recall_skeptic.skip_reason", gaps)
        # gap 欄そのものが消えていたら上の assertNotIn は恒真になる
        self.assertIsInstance(gaps, list)

    # ---- `surface` からの導出（GitHub issue #222） ---------------------------
    def _skeptic(self, **fields) -> dict:
        p = {k: (dict(v) if isinstance(v, dict) else v) for k, v in BASE_PAYLOAD.items()}
        p["recall_skeptic"] = {"fired": False, **fields}
        return p

    def test_surface_false_derives_no_surface_and_keeps_the_gap(self):
        """`surface=false` の書き忘れは `no-surface` で埋める。**gap は残す**（書き忘れ率を測るため）."""
        r = self.publish(self._skeptic(surface=False, skip_reason=None))
        self.assertEqual(r.returncode, 0, r.stderr)
        p = self.last_payload()
        self.assertEqual(p["recall_skeptic"]["skip_reason"], "no-surface")
        self.assertIn("payload:recall_skeptic.skip_reason", p["measurement_gaps"],
                      "導出で gap を消している（導出由来と申告由来を区別できなくなる）")

    def test_surface_true_is_not_derived(self):
        """`surface=true` の回は effort / config / scope のどれか判別できないので埋めない."""
        self.publish(self._skeptic(surface=True, skip_reason=None))
        p = self.last_payload()
        self.assertIsNone(p["recall_skeptic"]["skip_reason"])
        self.assertIn("payload:recall_skeptic.skip_reason", p["measurement_gaps"])

    def test_missing_surface_is_not_derived(self):
        """`surface` の欠落を false と読まない（欠落は判定材料が無い回）."""
        self.publish(self._skeptic(skip_reason=None))
        self.assertIsNone(self.last_payload()["recall_skeptic"]["skip_reason"])

    def test_declared_reason_is_not_overwritten(self):
        """**申告済みの値は `surface=false` でも書き換えない**（#132「黙って正規化しない」）."""
        self.publish(self._skeptic(surface=False, skip_reason="effort"))
        p = self.last_payload()
        self.assertEqual(p["recall_skeptic"]["skip_reason"], "effort")
        self.assertNotIn("payload:recall_skeptic.skip_reason", p["measurement_gaps"])

    def test_other_layers_are_not_derived(self):
        """導出は `recall_skeptic` 限定（他の層には `surface` に相当する導出元が無い）."""
        p = self._skeptic(skip_reason="no-surface")
        p["meta_reviewer"] = {"fired": False, "surface": False}
        self.publish(p)
        self.assertNotIn("skip_reason", self.last_payload()["meta_reviewer"])

    def test_fired_missing_keeps_the_fired_gap(self):
        """`fired` ごと落ちた回は `.fired` 側の gap のまま（是正先が違う）."""
        p = {k: (dict(v) if isinstance(v, dict) else v) for k, v in BASE_PAYLOAD.items()}
        p["recall_skeptic"] = {"surface": False}
        self.publish(p)
        gaps = self.last_payload()["measurement_gaps"]
        self.assertIn("payload:recall_skeptic.fired", gaps)
        self.assertNotIn("payload:recall_skeptic.skip_reason", gaps,
                         "同じ欠落に 2 つの是正先が立っている")



def stub_hostname_env(base_env: dict[str, str], root: Path, body: str) -> dict[str, str]:
    """`hostname` を stub に差し替えた env（PATH の先頭に足すだけなので他のコマンドは引ける）."""
    bin_dir = root / "stub-bin"
    bin_dir.mkdir(exist_ok=True)
    stub = bin_dir / "hostname"
    stub.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    stub.chmod(0o755)
    env = dict(base_env)
    env["PATH"] = "%s:%s" % (bin_dir, env.get("PATH", ""))
    return env


SHORT_HOSTNAME_STUB = 'if [ "$1" = "-s" ]; then echo %s; else echo %s.example.com; fi\n'


def detached_plugin(root: Path, manifest: dict | None) -> Path:
    """`scripts/` だけを別の場所へ複製したプラグイン配置（`manifest` が None なら plugin.json を置かない）."""
    base = root / "detached"
    shutil.copytree(PLUGIN / "scripts", base / "scripts")
    if manifest is not None:
        (base / ".claude-plugin").mkdir()
        (base / ".claude-plugin" / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    return base / "scripts"


def plugin_version() -> str:
    """期待値はスクリプトの読み方を真似ず、plugin.json を直接読んで作る."""
    return json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]


class ProvenanceInjectionTest(ScriptTestBase):
    """計測の出所（`machine_id` / `plugin_version`）の注入.

    同じ issue への再集計が判定成立 51 件 / 42 件に割れ、どのマシン・どの版で測ったかを
    復元できなかった（#220）。マシンは `hostname` を stub にして固定する.
    """

    def test_plugin_version_comes_from_the_scripts_own_plugin_json(self):
        r = self.publish()
        self.assertEqual(r.returncode, 0, r.stderr)
        p = self.last_payload()
        self.assertEqual(p["plugin_version"], plugin_version())
        self.assertNotIn("plugin-version", p["measurement_gaps"])

    def test_machine_id_defaults_to_a_salted_hmac_of_the_short_hostname(self):
        """label が未設定なら `m-` + HMAC(salt, `hostname -s`) の先頭 8 hex.

        **生の hostname を載せない**（retro の出所行から公開 issue に出ていた）。**salt 無しの
        sha256 にもしない** — 公開済みの生の値から誰でも計算して突合できる。FQDN ではなく短い名前を
        使う（label 導入前の payload の生の値と同じ取り方にして、読み側で自分の行を合流させる）
        """
        env = stub_hostname_env(self._env(), self.root, SHORT_HOSTNAME_STUB % ("test-host", "test-host"))
        r = self.publish(env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        p = self.last_payload()
        self.assertEqual(p["machine_id"], "m-" + hmac8("test-host"))
        self.assertNotEqual(p["machine_id"],
                            "m-" + hashlib.sha256(b"test-host").hexdigest()[:8], "salt が効いていない")
        self.assertNotIn("test-host", (self.root / ".claude" / "events.jsonl").read_text(encoding="utf-8"))
        self.assertNotIn("machine-id", p["measurement_gaps"])

    def test_machine_id_is_the_configured_label(self):
        """明示 label（`m1` / `m2`）があればそれを使う。hostname が取れなくても決まる."""
        (self.review_config / "machine-label").write_text("m2\n", encoding="utf-8")
        env = stub_hostname_env(self._env(), self.root, "exit 1\n")
        r = self.publish(env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        p = self.last_payload()
        self.assertEqual(p["machine_id"], "m2")
        self.assertNotIn("machine-id", p["measurement_gaps"])

    def test_a_label_that_is_not_label_shaped_is_not_used_nor_echoed(self):
        """hostname を label に書いてしまった回に生の値へ戻さない。値そのものも WARN に出さない."""
        (self.review_config / "machine-label").write_text("AcmeCorp-host\n", encoding="utf-8")
        env = stub_hostname_env(self._env(), self.root, SHORT_HOSTNAME_STUB % ("test-host", "test-host"))
        r = self.publish(env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.last_payload()["machine_id"], "m-" + hmac8("test-host"))
        self.assertIn("machine-label", r.stderr)
        self.assertNotIn("AcmeCorp-host", r.stderr + r.stdout)

    def test_the_salt_is_created_once_and_reused(self):
        """salt が無ければ初回に乱数で作り（0600）、以後は同じ値を使う（label が回ごとに変わらない）."""
        (self.review_config / "salt").unlink()
        env = stub_hostname_env(self._env(), self.root, SHORT_HOSTNAME_STUB % ("test-host", "test-host"))
        self.publish(env=env)
        first = self.last_payload()["machine_id"]
        salt_file = self.review_config / "salt"
        salt = salt_file.read_text(encoding="ascii").strip()
        self.assertRegex(salt, r"^[0-9a-f]{64}$")
        self.assertNotEqual(salt, TEST_SALT)
        self.assertEqual(salt_file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(first, "m-" + hmac8("test-host", salt))
        self.publish(env=env)
        self.assertEqual(self.last_payload()["machine_id"], first)

    def test_an_empty_salt_is_recreated_not_a_silent_gap(self):
        """空の salt（作成直後の書き込み失敗・旧版の並行作成の残骸）を黙って使わない.

        以前は label が決まらないまま WARN も出ず、以後の publish が毎回 `null` + gap になっていた
        """
        (self.review_config / "salt").write_text("", encoding="ascii")
        env = stub_hostname_env(self._env(), self.root, SHORT_HOSTNAME_STUB % ("test-host", "test-host"))
        r = self.publish(env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        salt = (self.review_config / "salt").read_text(encoding="ascii").strip()
        self.assertRegex(salt, r"^[0-9a-f]{64}$")
        p = self.last_payload()
        self.assertEqual(p["machine_id"], "m-" + hmac8("test-host", salt))
        self.assertNotIn("machine-id", p["measurement_gaps"])
        self.assertIn("WARN", r.stderr)
        self.assertIn("作り直す", r.stderr)

    def test_an_unsavable_salt_is_a_gap_not_a_throwaway_label(self):
        """salt を保存できない回は null + gap。**その場限りの乱数で label を作らない**（回ごとに別マシンに見える）."""
        blocker = self.root / "not-a-dir"
        blocker.write_text("", encoding="utf-8")
        env = stub_hostname_env(self._env(CLAUDE_REVIEW_CONFIG_DIR=str(blocker / "cfg")), self.root,
                                SHORT_HOSTNAME_STUB % ("test-host", "test-host"))
        r = self.publish(env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        p = self.last_payload()
        self.assertIsNone(p["machine_id"])
        self.assertIn("machine-id", p["measurement_gaps"])

    def test_unavailable_hostname_is_a_gap_not_a_failure(self):
        """label も無く hostname も取れない回は null + gap。**止めると計測が丸ごと消える**."""
        env = stub_hostname_env(self._env(), self.root, "exit 1\n")
        r = self.publish(env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        p = self.last_payload()
        self.assertIsNone(p["machine_id"])
        self.assertIn("machine-id", p["measurement_gaps"])

    def test_caller_supplied_values_are_overwritten(self):
        """**自己申告させない**（版マーカーと同じ方式）。渡されてもスクリプト側が勝つ."""
        (self.review_config / "machine-label").write_text("m1\n", encoding="utf-8")
        self.publish(dict(BASE_PAYLOAD, machine_id="fake", plugin_version="0.0.0"))
        p = self.last_payload()
        self.assertEqual(p["machine_id"], "m1")
        self.assertEqual(p["plugin_version"], plugin_version())

    def _publish_detached(self, manifest: dict | None) -> dict:
        scripts = detached_plugin(self.root, manifest)
        r = self.run_script(scripts / "publish-review-event.sh", "--plugin", "code-review:self-review",
                            "--payload", json.dumps(BASE_PAYLOAD))
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.last_payload()

    def test_missing_plugin_json_is_a_gap_not_a_failure(self):
        """plugin.json の無い配置（壊れたインストール相当）は null + gap。推測で埋めない."""
        p = self._publish_detached(None)
        self.assertIsNone(p["plugin_version"])
        self.assertIn("plugin-version", p["measurement_gaps"])

    def test_plugin_json_without_a_usable_version_is_a_gap(self):
        """`version` が空文字の plugin.json も「版が取れた」と扱わない（空の版で層が 1 つ増える）."""
        p = self._publish_detached({"version": ""})
        self.assertIsNone(p["plugin_version"])
        self.assertIn("plugin-version", p["measurement_gaps"])


class PostPublishHookTest(ScriptTestBase):
    """publish 直後の同期フック（`<設定 dir>/post-publish`）.

    計測ストアへの送り出しを手で回していて反映が遅れていたので、publish を契機に同期を蹴る。
    **publish はフックを待たない・結果を見ない**（遅くても失敗しても publish は成功のまま）。
    """

    #: 起動されたら引数を書き、`release` が置かれるまで（最大 20 秒）居座るフック
    HOOK = """#!/bin/sh
printf '%s\\n' "$1" > "{marker}"
i=0
while [ ! -f "{release}" ] && [ $i -lt 200 ]; do sleep 0.1; i=$((i + 1)); done
echo done >> "{marker}"
"""

    def setUp(self) -> None:
        super().setUp()
        self.marker = self.root / "hook-ran"
        self.release = self.root / "hook-release"
        self.hook = self.review_config / "post-publish"
        # 居座ったフックを残さない（run-tests.py が残留プロセスとして数える）
        self.addCleanup(self.release.write_text, "", encoding="utf-8")

    def _install(self, body: str, executable: bool = True) -> None:
        self.hook.write_text(body, encoding="utf-8")
        self.hook.chmod(0o755 if executable else 0o644)

    def _wait_for(self, path: Path, seconds: float = 10.0) -> bool:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if path.is_file() and path.read_text(encoding="utf-8").strip():
                return True
            time.sleep(0.05)
        return False

    def test_the_hook_runs_detached_and_publish_does_not_wait(self):
        """フックが居座っている間に publish が返る（標準出力のパイプも握らない）."""
        self._install(self.HOOK.format(marker=self.marker, release=self.release))
        started = time.monotonic()
        r = self.publish()
        elapsed = time.monotonic() - started
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLess(elapsed, 15, "publish がフックの終了を待っている")
        self.assertTrue(self._wait_for(self.marker), "フックが起動していない")
        self.assertEqual(self.marker.read_text(encoding="utf-8").splitlines(),
                         [str(self.root / ".claude" / "events.jsonl")], "書込先を引数で渡していない")
        self.release.write_text("", encoding="utf-8")
        deadline = time.monotonic() + 10
        while "done" not in self.marker.read_text(encoding="utf-8") and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual(len(self.events()), 1)

    def test_a_failing_hook_does_not_fail_publish(self):
        self._install("#!/bin/sh\necho ran > \"%s\"\nexit 3\n" % self.marker)
        r = self.publish()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self._wait_for(self.marker), "フックが起動していない")
        self.assertEqual(len(self.events()), 1)

    def test_a_non_executable_hook_is_not_run(self):
        self._install("#!/bin/sh\necho ran > \"%s\"\n" % self.marker, executable=False)
        r = self.publish()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.events()), 1)
        self.assertFalse(self._wait_for(self.marker, seconds=1.5), "実行権の無いフックを起動した")

    def test_a_hook_without_a_shebang_runs_under_sh(self):
        """shebang の無いスクリプトはシェルと同じく /bin/sh で読む（execv の ENOEXEC で黙って何も起きない、にしない）."""
        self._install("printf '%%s\\n' \"$1\" > \"%s\"\n" % self.marker)
        r = self.publish()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self._wait_for(self.marker), "shebang の無いフックが起動していない")
        self.assertEqual(self.marker.read_text(encoding="utf-8").splitlines(),
                         [str(self.root / ".claude" / "events.jsonl")], "書込先を引数で渡していない")

    def test_the_hook_does_not_hold_the_callers_other_fds(self):
        """呼び出し側から継いだ 3 番以降の fd をフックに渡さない.

        0〜2 だけ /dev/null にしても、呼び出し側のパイプ（ここでは pass_fds で渡した書き込み端）を
        フックが握っていると、その EOF を待つ呼び出し側がフックの終了まで返らない。
        **フックが居座っている間に** EOF が届くことで確かめる
        """
        self._install(self.HOOK.format(marker=self.marker, release=self.release))
        read_end, write_end = os.pipe()
        self.addCleanup(os.close, read_end)
        try:
            r = subprocess.run(
                ["bash", str(PUBLISH), "--plugin", "code-review:self-review",
                 "--payload", json.dumps(BASE_PAYLOAD)],
                cwd=self.root, capture_output=True, text=True, env=self._env(), timeout=60,
                pass_fds=(write_end,))
        finally:
            os.close(write_end)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self._wait_for(self.marker), "フックが起動していない")
        self.assertFalse(self.release.exists(), "前提: フックが居座っている間に確かめる")
        ready, _, _ = select.select([read_end], [], [], 5)
        self.assertTrue(ready, "フックが呼び出し側のパイプを握っている（EOF が届かない）")
        self.assertEqual(os.read(read_end, 1), b"")

    def test_dry_run_does_not_run_the_hook(self):
        """publish していない回は同期を蹴らない（dry-run・publish 失敗）."""
        self._install("#!/bin/sh\necho ran > \"%s\"\n" % self.marker)
        r = self.publish(BASE_PAYLOAD, "code-review:self-review", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self._wait_for(self.marker, seconds=1.5), "dry-run でフックを起動した")


class SkepticLaunchValidationTest(ScriptTestBase):
    """`recall_skeptic.launch` の語彙検証と書き忘れの gap（GitHub issue #216）.

    **期待値は doc（`## 16`）から独立に書く**（`SkipReasonValidationTest` と同じ理由）。
    """

    def _payload(self, launch, *, fired=True) -> dict:
        p = {k: (dict(v) if isinstance(v, dict) else v) for k, v in BASE_PAYLOAD.items()}
        p["recall_skeptic"] = {"fired": fired, "skip_reason": None if fired else "no-surface"}
        if launch is not ...:                     # `...` はキーごと落とす
            p["recall_skeptic"]["launch"] = launch
        return p

    def test_canonical_vocabulary_passes_without_a_gap(self):
        for launch in ("rider", "fallback"):
            with self.subTest(launch=launch):
                r = self.publish(self._payload(launch))
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertNotIn("payload:recall_skeptic.launch",
                                 self.last_payload()["measurement_gaps"])

    def test_out_of_vocabulary_is_rejected(self):
        """綴り割れ・大文字違い・自由文を落とす（`skip_reason` と同型）."""
        for bad in ("serial", "Rider", "相乗り"):
            with self.subTest(bad=bad):
                r = self.publish(self._payload(bad))
                self.assertEqual(r.returncode, 1)
                self.assertIn("語彙外", r.stderr)
                self.assertIn(bad, r.stderr)
                self.assertEqual(self.events(), [], "FATAL なのに publish されている")

    def test_a_missing_report_on_a_fired_skeptic_becomes_a_gap(self):
        """書き忘れは落とさず可視化する — 集計は位置判定に落ちるので、暫定措置だと分かるように."""
        for value in (None, ...):
            with self.subTest(value=value):
                r = self.publish(self._payload(value))
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("payload:recall_skeptic.launch",
                              self.last_payload()["measurement_gaps"])

    def test_an_unfired_skeptic_needs_no_report(self):
        """`fired=false` はテンプレートどおり `null`（キー無しも可）で、gap にも語彙外にもならない."""
        for value in (None, ...):
            with self.subTest(value=value):
                r = self.publish(self._payload(value, fired=False))
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertNotIn("payload:recall_skeptic.launch",
                                 self.last_payload()["measurement_gaps"])

class TranscriptFixture(ScriptTestBase):
    """transcript fixture の組み立てだけを持つ土台（**テストは持たない**）.

    `TokenAndDispatchPayloadTest` に生えていた helper を切り出したもの。テスト同士が
    継承し合うと親のテストが子の名前で**もう一度**走る（実測: 14 件が二重実行された）。
    """

    def setUp(self) -> None:
        super().setUp()
        self.home = self.root / "home"
        (self.home / ".claude" / "projects").mkdir(parents=True)

    def _env(self, **extra: str) -> dict[str, str]:
        # `write_transcript` が書く transcript の id。publish は id で transcript を引き（#246）、
        # 打点ファイルの識別子も id から作る（#247）ので、打点と publish の全呼び出しで揃える
        return super()._env(**{"CLAUDE_CODE_SESSION_ID": "s1", **extra})

    def env_home(self) -> dict[str, str]:
        return self._env(HOME=str(self.home))

    def slug(self) -> str:
        """cwd に対応する transcript の project slug（Claude Code の正規化と同じ）."""
        return "".join(c if c.isalnum() else "-" for c in str(self.root))

    def write_empty_transcript(self) -> None:
        """id では引けるが中身が空の transcript（main のメッセージが 0 件の回）."""
        d = self.home / ".claude" / "projects" / self.slug()
        d.mkdir(parents=True, exist_ok=True)
        (d / "s1.jsonl").write_text("", encoding="utf-8")

    def write_transcript(self, waves: list[list[int]], scale: int = 1,
                         ends: dict[int, int] | None = None,
                         base: datetime | None = None,
                         main_models: tuple[str, ...] = ("claude-opus-5",),
                         sub_models: tuple[str, ...] | None = None,
                         prompts: list[str] | None = None,
                         agent_types: list[str | None] | None = None) -> None:
        """cwd に対応する slug へ session + subagent を置く.

        `waves[i]` は**同一メッセージから発行した** agent の起動オフセット（秒）。
        transcript は 1 メッセージを tool_use ブロックごとに別行へ分解して書くので、
        fixture も「行は別・`message.id` は共通」の形に揃える（GitHub issue #149）。
        """
        d = self.home / ".claude" / "projects" / self.slug()
        d.mkdir(parents=True, exist_ok=True)
        # `base` を差し替えられるのは**打点との整合を実際に通すため**（GitHub issue #161）。
        # 補完値は `t0 <= v <= t2` を満たさないと採られないので、計測ファイルの時刻と
        # transcript の時刻を同じ時間軸に乗せる必要がある
        base = base or datetime(2026, 8, 18, 1, 0, 0)

        # **実 transcript の assistant 行は必ず `message.model` を持つ**（GitHub issue #169）。
        # fixture から落とすと publish が毎回 `models` 欠測になり、**欠測が既定の形**として
        # テストに焼き付く。既定で載せ、旧版・混在の経路は引数で明示的に作る
        def row(ts: str, model: str | None = "claude-opus-5") -> str:
            msg: dict = {"usage": {"output_tokens": 10 * scale,
                                   "cache_creation_input_tokens": 20 * scale,
                                   "cache_read_input_tokens": 30 * scale}}
            if model:
                msg["model"] = model
            return json.dumps({"type": "assistant", "timestamp": ts, "message": msg})

        # `main_models` が空タプルなら `model` を持たない行（`models` を引けない旧版の再現）。
        # 2 つ以上なら main 側が混在した回（実測: opus-5 → opus-4-8 → opus-5 の切替）
        subs = sub_models if sub_models is not None else main_models
        rows = [row((base + timedelta(seconds=i)).isoformat() + "Z", m)
                for i, m in enumerate(main_models or (None,))]
        sub = d / "s1" / "subagents"
        sub.mkdir(parents=True, exist_ok=True)
        idx = 0
        for wave_no, offsets in enumerate(waves):
            for off in offsets:
                ts = (base + timedelta(seconds=off)).isoformat() + "Z"
                tool_use = {"type": "tool_use", "id": "tu-%d" % idx, "name": "Agent"}
                # `prompts` を渡したときだけ Agent の指示を持たせる（#637。既定の fixture は指示を持たない）
                if prompts is not None:
                    tool_use["input"] = {"prompt": prompts[idx]}
                    if agent_types is not None and agent_types[idx] is not None:
                        tool_use["input"]["subagent_type"] = agent_types[idx]
                rows.append(json.dumps({
                    "type": "assistant", "timestamp": ts, "uuid": "u-%d" % idx,
                    "message": {"id": "msg-%d" % wave_no, "content": [tool_use]}}))
                # agent transcript は「起動行 + 終了行」の 2 行。**末尾行の timestamp が
                # 終了時刻**（GitHub issue #153）。`ends` にその体の index が
                # 無ければ終了行を持たない（欠測経路の再現）
                end_off = None if ends is None else ends.get(idx)
                sub_model = subs[idx % len(subs)] if subs else None
                lines = [row(ts, sub_model)]
                if end_off is not None:
                    lines.append(row((base + timedelta(seconds=end_off)).isoformat() + "Z",
                                     sub_model))
                (sub / ("agent-%d.jsonl" % idx)).write_text("\n".join(lines) + "\n",
                                                            encoding="utf-8")
                (sub / ("agent-%d.meta.json" % idx)).write_text(
                    json.dumps({"agentType": "general-purpose", "toolUseId": "tu-%d" % idx}),
                    encoding="utf-8")
                idx += 1
        (d / "s1.jsonl").write_text("\n".join(rows) + "\n", encoding="utf-8")


class UsageDedupTest(TranscriptFixture):
    """usage を API メッセージ単位で 1 回だけ数える（tokens.schema 3）.

    実 transcript は 1 メッセージを content ブロックごとに別行へ分けて書き、main は全行が
    同じ usage、sub は streaming 途中の行が途中までの output を持つ（cache / input は全行同じ）。
    既存 fixture は usage 行に `message.id` が無い 1 行 1 メッセージの形で、行ごとに足しても
    正しく見えてしまう（重複計上を検出できなかった）。ここでは実データの形を再現し、
    期待値はテスト内の手計算で持つ（実装を通して作らない）。
    """

    def write_realistic_transcript(self) -> Path:
        d = self.home / ".claude" / "projects" / "realistic"
        sub = d / "s2" / "subagents"
        sub.mkdir(parents=True)

        def row(ts: int, out: int, cw: int, cr: int, inp: int = 0, msg_id: str | None = None,
                req: str | None = None, stop: str | None = None, block: str = "text") -> str:
            msg: dict = {"model": "claude-opus-5", "content": [{"type": block}],
                         "stop_reason": stop,
                         "usage": {"output_tokens": out, "cache_creation_input_tokens": cw,
                                   "cache_read_input_tokens": cr, "input_tokens": inp}}
            if msg_id:
                msg["id"] = msg_id
            e: dict = {"type": "assistant", "timestamp": "2026-09-20T01:00:%02dZ" % ts,
                       "message": msg}
            if req:
                e["requestId"] = req
            return json.dumps(e)

        main = [
            # M1: 3 行（thinking / text / tool_use）で全行同じ usage
            row(0, 100, 1000, 5000, 3, "msg_m1", stop="tool_use", block="thinking"),
            row(0, 100, 1000, 5000, 3, "msg_m1", stop="tool_use", block="text"),
            row(0, 100, 1000, 5000, 3, "msg_m1", stop="tool_use", block="tool_use"),
            # M2: 2 行
            row(1, 50, 200, 6000, 1, "msg_m2", stop="end_turn", block="thinking"),
            row(1, 50, 200, 6000, 1, "msg_m2", stop="end_turn"),
            # id も requestId も無い旧形式の行（1 行 1 メッセージ扱い）
            row(2, 7, 0, 0, 0, stop="end_turn"),
        ]
        path = d / "s2.jsonl"
        path.write_text("\n".join(main) + "\n", encoding="utf-8")
        (sub / "agent-a.jsonl").write_text("\n".join([
            # S1: streaming で output が 5→5→259 と増え、最終行が丸ごと重複している
            row(3, 5, 700, 0, 2, "msg_s1", "req_s1", block="thinking"),
            row(3, 5, 700, 0, 2, "msg_s1", "req_s1"),
            row(4, 259, 700, 0, 2, "msg_s1", "req_s1", stop="tool_use", block="tool_use"),
            row(4, 259, 700, 0, 2, "msg_s1", "req_s1", stop="tool_use", block="tool_use"),
            # S2: 確定行（stop_reason 付き）を 1 行も持たない
            row(5, 1, 10, 700, 1, "msg_s2", "req_s2", block="thinking"),
            row(5, 1, 10, 700, 1, "msg_s2", "req_s2"),
        ]) + "\n", encoding="utf-8")
        (sub / "agent-a.meta.json").write_text(
            json.dumps({"description": "focus-a", "spawnDepth": 1}), encoding="utf-8")
        # id を持たない 2 ファイル。どちらも 1 行目＝行番号が重なる（ファイルで区別できないと潰れる）
        (sub / "agent-b.jsonl").write_text(row(6, 11, 20, 30, stop="end_turn") + "\n",
                                           encoding="utf-8")
        (sub / "agent-c.jsonl").write_text(row(7, 13, 40, 50, stop="end_turn") + "\n",
                                           encoding="utf-8")
        return path

    def measure(self, *args: str) -> subprocess.CompletedProcess[str]:
        return self.run_script(MEASURE, "--session", str(self.write_realistic_transcript()),
                               *args, env=self.env_home())

    def test_main_counts_each_message_once(self):
        """main は全行が同じ usage。行ごとに足すと output 407 になる（手計算: 3×100 + 2×50 + 7）."""
        r = self.measure("--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        m = json.loads(r.stdout)["main"]
        self.assertEqual(m["n"], 3)
        self.assertEqual(m["output"], 157)            # 100 + 50 + 7
        self.assertEqual(m["cache_write"], 1200)
        self.assertEqual(m["cache_read"], 11000)
        self.assertEqual(m["input"], 4)
        self.assertEqual(m["usage_rows"], 6)
        self.assertEqual(m["usage_msgs_no_stop"], 0)

    def test_sub_takes_the_final_value_of_a_streamed_message(self):
        """sub は途中行の output を足さずに最終値を採り、重複した最終行も 1 回だけ数える."""
        s = json.loads(self.measure("--json").stdout)["sub"]
        self.assertEqual(s["n"], 4)                   # S1 / S2 / b / c
        self.assertEqual(s["output"], 284)            # 259 + 1 + 11 + 13
        self.assertEqual(s["cache_write"], 770)       # 700 + 10 + 20 + 40
        self.assertEqual(s["cache_read"], 780)        # 0 + 700 + 30 + 50
        self.assertEqual(s["input"], 3)               # 2 + 1 + 0 + 0
        self.assertEqual(s["usage_rows"], 8)
        self.assertEqual(s["usage_msgs_no_stop"], 1, "確定行を持たない S2 を数えていない")

    def test_rows_without_ids_in_different_files_stay_separate(self):
        """id を持たない行はファイルと行番号で区別する（行番号だけだと b と c が 1 件に潰れる）."""
        d = json.loads(self.measure("--json").stdout)
        self.assertEqual(d["sub_agents"], 3)
        self.assertEqual(d["sub"]["n"], 4)

    def test_per_agent_round_trips_are_messages(self):
        """`--per-agent` の往復はメッセージ数（agent-a は 6 行・2 メッセージ）."""
        out = self.measure("--per-agent").stdout
        self.assertRegex(out, r"(?m)^focus-a\s+1\s+2\s", "往復を行数で数えている")

    def test_cli_reports_the_no_stop_share(self):
        """人間向け出力に sub の確定行なしメッセージの割合を出す（output が下限寄りになる度合い）."""
        out = self.measure().stdout
        self.assertIn("sub の確定行なしメッセージ: 1 / 4（25%", out)


class UsageDedupKeyTest(TranscriptFixture):
    """重複排除キーのうち、`UsageDedupTest` の fixture では踏まない 2 経路（tokens.schema 3）."""

    @staticmethod
    def _row(out: int, cr: int, msg_id: str | None = None, req: str | None = None) -> str:
        msg: dict = {"model": "claude-opus-5", "stop_reason": "end_turn", "content": [],
                     "usage": {"output_tokens": out, "cache_read_input_tokens": cr}}
        if msg_id:
            msg["id"] = msg_id
        e: dict = {"type": "assistant", "timestamp": "2026-09-20T01:00:00Z", "message": msg}
        if req:
            e["requestId"] = req
        return json.dumps(e)

    def _measure(self, main_rows: list[str], sub_rows: list[str]) -> dict:
        d = self.home / ".claude" / "projects" / "keys"
        (d / "s3" / "subagents").mkdir(parents=True)
        (d / "s3.jsonl").write_text("\n".join(main_rows) + "\n", encoding="utf-8")
        (d / "s3" / "subagents" / "agent-x.jsonl").write_text("\n".join(sub_rows) + "\n",
                                                             encoding="utf-8")
        r = self.run_script(MEASURE, "--session", str(d / "s3.jsonl"), "--json",
                            env=self.env_home())
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_a_message_copied_across_files_counts_once_on_the_first_side(self):
        """fork / resume で親のメッセージが sub 側に複製されても二重に数えず、先に見た main に帰属する."""
        got = self._measure([self._row(100, 1000, "msg_dup")],
                            [self._row(100, 1000, "msg_dup"), self._row(7, 70, "msg_own")])
        self.assertEqual((got["main"]["n"], got["main"]["output"]), (1, 100))
        self.assertEqual((got["sub"]["n"], got["sub"]["output"], got["sub"]["cache_read"]),
                         (1, 7, 70), "複製を sub 側でもう一度数えている")

    def test_rows_without_message_id_fall_back_to_request_id(self):
        """`message.id` が無くても `requestId` が同じ行は 1 メッセージ（行番号に落とすと 2 件になる）."""
        got = self._measure([self._row(40, 400, req="req_1"), self._row(40, 400, req="req_1")],
                            [])
        self.assertEqual((got["main"]["n"], got["main"]["output"]), (1, 40))


class ApiRequestBlobTest(TranscriptFixture):
    """main の `api-request-blob` 行を会話として読まない（GitHub issue #346）.

    2.1.302 から transcript に入った行で、API リクエストの会話の写し（過去の tool_use /
    tool_result）を持つが、timestamp も message.id も持たない。読むと Agent の発行元が
    消えて dispatch が欠測し（実測: m2 で 30 回中 7 回）、取り込み内訳も二重に数える。
    """

    def _main(self) -> Path:
        return self.home / ".claude" / "projects" / self.slug() / "s1.jsonl"

    def _append(self, *rows: dict) -> None:
        with self._main().open("a", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r) + "\n")

    @staticmethod
    def _blob(role: str, *blocks: dict) -> dict:
        # 実データのキーはこの 4 つだけ（timestamp / uuid / requestId を持たない）
        return {"type": "api-request-blob", "hash": "h", "sessionId": "s1",
                "message": {"role": role, "content": list(blocks)}}

    def _measure(self, *args: str) -> subprocess.CompletedProcess[str]:
        r = self.run_script(MEASURE, "--session", str(self._main()), *args, env=self.env_home())
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def test_a_blob_copying_agent_calls_keeps_the_dispatch(self):
        """Agent 呼び出しの写しが後から来ても、発行元は元のメッセージのまま（3 体を 1 通で発行）."""
        self.write_transcript([[0, 3, 7]])
        self._append(self._blob("assistant", *[
            {"type": "tool_use", "id": "tu-%d" % i, "name": "Agent"} for i in range(3)]))
        d = json.loads(self._measure("--json").stdout)["dispatch"]
        self.assertEqual((d["verdict"], d["agents"], d["waves"]), ("batched", 3, 1), d)

    def test_tool_results_copied_into_a_blob_are_not_counted_twice(self):
        """取り込み内訳は会話の行の分だけ（blob の写しを足すと Read が 2 件・200 字になる）."""
        self.write_transcript([])
        read_use = {"type": "tool_use", "id": "r1", "name": "Read"}
        read_result = {"type": "tool_result", "tool_use_id": "r1", "content": "x" * 100}
        self._append(
            {"type": "assistant", "timestamp": "2026-08-18T01:00:10Z",
             "message": {"id": "msg-r", "content": [read_use]}},
            {"type": "user", "timestamp": "2026-08-18T01:00:11Z",
             "message": {"content": [read_result]}},
            self._blob("assistant", read_use),
            self._blob("user", read_result))
        self.assertRegex(self._measure().stdout, r"(?m)^Read\s+1\s+100\s")

    def test_a_later_copy_of_an_agent_call_keeps_the_first_dispatcher(self):
        """同じ Agent 呼び出しが発行元を持たない行でもう一度出ても、最初の発行元を使う."""
        self.write_transcript([[0, 3, 7]])
        self._append({"type": "assistant", "timestamp": "2026-08-18T01:01:00Z",
                      "message": {"content": [{"type": "tool_use", "id": "tu-1",
                                               "name": "Agent"}]}})
        d = json.loads(self._measure("--json").stdout)["dispatch"]
        self.assertEqual(d["verdict"], "batched", "後の写しで発行元を上書きしている")


class AgentPromptTemplateTest(TranscriptFixture):
    """agent の指示がテンプレートを Read させたかを計測に残す（GitHub issue #637）."""

    TEMPLATE = ("`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` と "
                "`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/bug-detection.md` を Read してから始める")
    COMMON_ONLY = "`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` を Read し、観点は次のとおり"
    SKEPTIC = "`${CLAUDE_PLUGIN_ROOT}/references/prompts/recall-skeptic.md` を Read せよ"

    def test_counts_handwritten_prompts_and_warns(self):
        self.write_transcript([[0, 0, 0]], prompts=[self.TEMPLATE, "手書きの指示", "これも手書き"])
        r = self.publish(env=self.env_home())
        self.assertEqual(self.last_payload()["agent_prompts"], {"schema": 2, "total": 3, "handwritten": 2})
        self.assertIn("agent の指示を手書きした（2 体 / テンプレートを Read させていない / #637）", r.stderr)

    def test_silent_when_every_prompt_names_a_template(self):
        self.write_transcript([[0, 0]], prompts=[self.TEMPLATE, self.SKEPTIC])
        r = self.publish(env=self.env_home())
        self.assertEqual(self.last_payload()["agent_prompts"]["handwritten"], 0)
        self.assertNotIn("手書き", r.stderr)

    def test_counts_a_reviewer_given_only_one_of_its_two_templates(self):
        # 共通指示だけ渡して観点の手順を書き下ろした reviewer も手書きに数える
        self.write_transcript([[0, 0]], prompts=[self.TEMPLATE, self.COMMON_ONLY])
        self.publish(env=self.env_home())
        self.assertEqual(self.last_payload()["agent_prompts"]["handwritten"], 1)

    def test_template_pairing_decides_handwritten(self):
        """観点のテンプレートだけでも片方なので手書き。別のテンプレートと共通指示を並べた指示は手書きでない."""
        focus_only = "`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/bug-detection.md` を Read せよ"
        skeptic_with_common = ("`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` と "
                               "`${CLAUDE_PLUGIN_ROOT}/references/prompts/recall-skeptic.md` を Read せよ")
        # コメント推敲の専任 agent は comment-polish.md だけを読ませる（reviewer-common.md と組にしない / #691）。
        # 組み込みを包む agent も単独のテンプレート
        comment_only = "`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md` を Read して従う"
        wrapper = "`${CLAUDE_PLUGIN_ROOT}/references/prompts/builtin-review.md` を Read して従う"
        # 単独でよいテンプレートに別の観点を並べた指示は、その観点の共通指示が欠けている
        comment_and_focus = comment_only + "。" + focus_only
        for prompt, want in ((focus_only, 1), (skeptic_with_common, 0), (comment_only, 0), (wrapper, 0),
                             (comment_and_focus, 1)):
            with self.subTest(want=want):
                self.write_transcript([[0]], prompts=[prompt])
                r = subprocess.run(["bash", str(PLUGIN / "scripts" / "measure-tokens.sh"), "--json"],
                                   cwd=self.root, capture_output=True, text=True, env=self.env_home(),
                                   timeout=60)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(json.loads(r.stdout)["agent_prompts"], {"total": 1, "handwritten": want})

    def test_agents_outside_the_review_are_not_counted(self):
        """レビューの途中で起動した web-fetch や Explore を、体数にも手書きにも数えない（#648）."""
        self.write_transcript([[0, 0], [5, 6]],
                              prompts=[self.TEMPLATE, self.SKEPTIC, "https://example.com を読んで答える", "定義元を探す"],
                              agent_types=["general-purpose", None, "web-fetch", "Explore"])
        r = self.publish(env=self.env_home())
        self.assertEqual(self.last_payload()["agent_prompts"], {"schema": 2, "total": 2, "handwritten": 0})
        self.assertNotIn("手書き", r.stderr)

    def test_outside_agents_do_not_break_the_agent_count_or_the_waves(self):
        """レビュー以外の体は申告にも期待 wave 本数にも入らないので、起動しても gap を立てない（#648）."""
        payload = dict(BASE_PAYLOAD, agents={"explorer": 0, "reviewer": 2})
        self.write_transcript([[0, 0], [5], [9], [12]],
                              prompts=[self.TEMPLATE, self.SKEPTIC] + ["https://example.com を読む"] * 3,
                              agent_types=[None, None, "web-fetch", "web-fetch", "web-fetch"])
        self.publish(payload, env=self.env_home())
        p = self.last_payload()
        d = p["dispatch"]
        self.assertEqual((d["agents"], d["agents_outside"], d["agents_builtin"], d["wave_sizes"], d["verdict"]),
                         (5, 3, 0, [2], "batched"))
        self.assertNotIn("agents-mismatch", p["measurement_gaps"])
        self.assertNotIn("wave-split", p["measurement_gaps"])

    def test_the_serial_warning_counts_only_agents_in_the_waves(self):
        self.write_transcript([[0], [100], [200], [300]],
                              prompts=[self.TEMPLATE] * 3 + ["https://example.com を読む"],
                              agent_types=[None, None, None, "web-fetch"])
        r = self.publish(dict(BASE_PAYLOAD, agents={"explorer": 0, "reviewer": 3}), env=self.env_home())
        self.assertIn("agent を逐次発行している（3 体 / 3 wave", r.stderr)

    def test_an_undeclared_general_agent_is_still_a_mismatch(self):
        """用途を決めていない種類は外さない（申告漏れのレビューの agent を見逃さない）."""
        self.write_transcript([[0, 0], [5]], prompts=[self.TEMPLATE, self.SKEPTIC, "バグを探して"])
        self.publish(dict(BASE_PAYLOAD, agents={"explorer": 0, "reviewer": 2}), env=self.env_home())
        self.assertIn("agents-mismatch", self.last_payload()["measurement_gaps"])

    def test_only_outside_agents_leave_the_field_absent(self):
        self.write_transcript([[0]], prompts=["https://example.com を読む"], agent_types=["web-fetch"])
        self.publish(env=self.env_home())
        self.assertNotIn("agent_prompts", self.last_payload())

    def test_handwritten_review_agents_are_still_counted(self):
        """共通ブロックかテンプレートを渡した体は種類を問わず数える。どちらも無い体は、用途を決めていない種類だけ数える."""
        ctx = "まず /tmp/x/review-agentctx-sid-1.md を Read せよ。観点は次のとおり"
        self.write_transcript([[0, 0, 0, 0]],
                              prompts=["バグを探して", "バグを探して", ctx, self.COMMON_ONLY],
                              agent_types=["general-purpose", None, "Explore", "Explore"])
        r = self.publish(env=self.env_home())
        self.assertEqual(self.last_payload()["agent_prompts"], {"schema": 2, "total": 4, "handwritten": 4})
        self.assertIn("agent の指示を手書きした（4 体", r.stderr)

    def test_general_types_count_and_a_quoted_template_does_not(self):
        """`claude` は用途を決めていない種類なので数える。調べる対象としてテンプレートを repo 相対で挙げただけの体は数えない."""
        quoted = "`code-review/references/prompts/reviewer-common.md` を引用している箇所を探す"
        # 和文に続けて書いた絶対パスも、渡したパスとして読む
        glued = "手順は/opt/p/references/prompts/recall-skeptic.mdを読む"
        self.write_transcript([[0, 0, 0, 0, 0]],
                              prompts=["バグを探して", "バグを探して", quoted, self.TEMPLATE, glued],
                              agent_types=["claude", "fork", "Explore", "Explore", "Explore"])
        self.publish(env=self.env_home())
        self.assertEqual(self.last_payload()["agent_prompts"], {"schema": 2, "total": 4, "handwritten": 2})

    def test_absent_without_prompts_and_drops_caller_value(self):
        """指示を数えられない回は載せない。呼び出し側が書いた値は機械計測のふりをさせない."""
        self.write_transcript([[0, 5]])
        self.publish(dict(BASE_PAYLOAD, agent_prompts={"total": 9, "handwritten": 0}), env=self.env_home())
        self.assertNotIn("agent_prompts", self.last_payload())

    def test_measure_tokens_skips_agents_after_agents_until(self):
        self.write_transcript([[0], [100]], prompts=[self.TEMPLATE, "後から起動した手書き"])
        # 2 体目の起動は 01:01:40。境界と同時刻の起動も「以降」として外す
        for until in ("2026-08-18T01:01:00Z", "2026-08-18T01:01:40Z"):
            with self.subTest(until=until):
                r = subprocess.run(["bash", str(PLUGIN / "scripts" / "measure-tokens.sh"), "--json",
                                    "--agents-until", until],
                                   cwd=self.root, capture_output=True, text=True, env=self.env_home(), timeout=60)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(json.loads(r.stdout)["agent_prompts"], {"total": 1, "handwritten": 0})


class BuiltinLayerTest(TranscriptFixture):
    """組み込みの `/code-review` を包む agent の層を計測に分ける（GitHub issue #691）.

    fixture の形は 2026-12-17 の実測に揃える: fork の meta.json は `toolUseId` を持たず、`parentAgentId`
    （包む agent のファイル名の id）と `spawnDepth: 2` を持つ。fork の各行は `version` を持つ。
    組み込みの指示文は写さない（fork の本文は合成した文）。期待値はテスト内で手で数える。
    """

    WRAPPER = "`${CLAUDE_PLUGIN_ROOT}/references/prompts/builtin-review.md` を Read して従う"
    SPEC = ("`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` と "
            "`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/spec-compliance.md` を Read してから始める")
    COMMENT = "`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md` を Read して従う"
    ACCURACY = ("`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` と "
                "`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-accuracy.md` を Read してから始める")
    RULES = ("`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` と "
             "`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/claude-md-compliance.md` を Read してから始める")
    PLAIN = ("`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` と "
             "`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/bug-detection.md` を Read してから始める")
    BASE = datetime(2026, 12, 17, 1, 0, 0)
    #: 戻り値の本文（合成）。important 1 / nit 2
    RESULT = ("レビューの結果:\n```json\n["
              '{"file": "a.py", "line": 3, "summary": "s1", "failure_scenario": "f1", "severity": "important"},'
              '{"file": "a.py", "line": 9, "summary": "s2", "failure_scenario": "f2", "severity": "nit"},'
              '{"file": "b.py", "line": 1, "summary": "s3", "failure_scenario": "f3", "severity": "nit"}'
              "]\n```")

    def _ts(self, sec: int) -> str:
        return (self.BASE + timedelta(seconds=sec)).isoformat() + "Z"

    def _usage(self, sec: int, msg_id: str, out: int, *, cw: int = 0, cr: int = 0,
               model: str = "claude-opus-5-5", version: str | None = None,
               content: list | None = None) -> dict:
        e: dict = {"type": "assistant", "timestamp": self._ts(sec),
                   "message": {"id": msg_id, "model": model, "stop_reason": "end_turn",
                               "content": content or [],
                               "usage": {"output_tokens": out, "cache_creation_input_tokens": cw,
                                         "cache_read_input_tokens": cr, "input_tokens": 1}}}
        if version:
            e.update(version=version, isSidechain=True, sessionId="s1")
        return e

    def _result(self, sec: int, tool_use_id: str, content, *, is_error: bool = False) -> dict:
        blk: dict = {"type": "tool_result", "tool_use_id": tool_use_id, "content": content}
        if is_error:
            blk["is_error"] = True
        return {"type": "user", "timestamp": self._ts(sec), "message": {"content": [blk]}}

    def write_builtin(self, waves: list[list[tuple[str, str]]], *,
                      forks: dict[str, list[str]] | None = None,
                      skill_result: str | None = RESULT, skill_error: bool = False,
                      grandchild: bool = True, copy_wrapper_message: bool = False,
                      results: bool = True, abandoned: frozenset[str] = frozenset()) -> Path:
        """main から `waves` を発行し、包む agent の fork（`forks`: 包む agent の key -> fork の版の並び）を置く.

        `waves[i]` は同じメッセージから発行した `(key, 指示)` の並び。key は transcript のファイル名の id。
        包む agent は Skill `code-review` を 1 回呼び、`skill_result` を受け取る。体の所要と usage:
        包む agent は +2 秒（output 100）と +45 秒（output 50）、fork は +5 秒（output 200 / cache_write 1000 /
        cache_read 3000）から 1 行ずつ 25 秒おき（output 300 ずつ）、孫は +20 秒（output 70）、
        その他の体は +3 秒（output 40）。時刻は発行した wave の秒（10 秒おき）からの相対。
        `results=False` なら main に Agent の結果を置かない。`abandoned` の key の体だけ結果を置かない（エラーで終わった体）。
        `skill_result=None` なら Skill の結果の行を置かない
        """
        forks = forks or {}
        d = self.home / ".claude" / "projects" / self.slug()
        sub = d / "s1" / "subagents"
        sub.mkdir(parents=True, exist_ok=True)
        main = [self._usage(0, "m-0", 5)]

        def put(key: str, rows: list[dict], meta: dict) -> None:
            (sub / ("agent-%s.jsonl" % key)).write_text(
                "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            (sub / ("agent-%s.meta.json" % key)).write_text(json.dumps(meta), encoding="utf-8")

        for n, wave in enumerate(waves):
            t = 1 + 10 * n
            main.append({"type": "assistant", "timestamp": self._ts(t), "message": {
                "id": "msg-%d" % n, "content": [
                    {"type": "tool_use", "id": "tu-%s" % key, "name": "Agent",
                     "input": {"prompt": prompt}} for key, prompt in wave]}})
            for key, prompt in wave:
                meta = {"agentType": "general-purpose", "toolUseId": "tu-%s" % key, "spawnDepth": 1}
                if results and key not in abandoned:
                    main.append(self._result(t + 100, "tu-%s" % key, "done"))
                if prompt != self.WRAPPER:
                    put(key, [self._usage(t + 3, "%s-1" % key, 40)], meta)
                    continue
                skill = {"type": "tool_use", "id": "sk-%s" % key, "name": "Skill",
                         "input": {"skill": "code-review", "args": "high --max-findings all"}}
                rows = [self._usage(t + 2, "%s-1" % key, 100, content=[skill])]
                if skill_result is not None:
                    rows.append(self._result(t + 40, "sk-%s" % key, skill_result, is_error=skill_error))
                put(key, rows + [self._usage(t + 45, "%s-2" % key, 50)], meta)
                for i, versions in enumerate(forks.get(key, [])):
                    fk = "f%s%d" % (key, i)
                    rows: list[dict] = [{"type": "user", "timestamp": self._ts(t + 4), "version": versions[0],
                                         "agentId": fk, "isSidechain": True, "sessionId": "s1",
                                         "message": {"content": "合成した依頼文"}}]
                    for j, ver in enumerate(versions):
                        rows.append(self._usage(t + 5 + 25 * j, "%s-%d" % (fk, j), 200 if j == 0 else 300,
                                                cw=1000 if j == 0 else 0, cr=3000 if j == 0 else 0,
                                                version=ver))
                    if copy_wrapper_message:
                        # 親のメッセージの複製（同じ message.id）。外（包む agent）に帰属させる
                        rows.append(self._usage(t + 6, "%s-1" % key, 100, version=versions[0]))
                    if grandchild:
                        rows.append(self._usage(t + 6, "%s-spawn" % fk, 0, version=versions[0], content=[
                            {"type": "tool_use", "id": "tu-g%s" % fk, "name": "Agent",
                             "input": {"prompt": "合成した孫への依頼"}}]))
                        rows.append(self._result(t + 21, "tu-g%s" % fk, "done"))
                        put("g%s" % fk, [self._usage(t + 20, "g%s-1" % fk, 70, version=versions[0])],
                            {"agentType": "general-purpose", "toolUseId": "tu-g%s" % fk, "spawnDepth": 3})
                    put(fk, rows, {"agentType": "general-purpose", "isBuiltIn": True,
                                   "parentAgentId": key, "spawnDepth": 2, "requestShape": "foreground"})
        path = d / "s1.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in main), encoding="utf-8")
        return path

    def measure(self, path: Path) -> dict:
        r = self.run_script(MEASURE, "--session", str(path), "--json", env=self.env_home())
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def standard(self, **kw) -> Path:
        """包む agent + spec-compliance を 1 通で発行し、fork 1 体（孫 1 体）が走った回."""
        return self.write_builtin([[("w", self.WRAPPER), ("s", self.SPEC)]],
                                  forks={"w": [("2.1.351", "2.1.351")]}, **kw)

    def builtin_payload(self, **builtin) -> dict:
        p = json.loads(json.dumps(BASE_PAYLOAD))
        p["agents"] = {"explorer": 0, "reviewer": 1}
        p["builtin_review"] = dict({"fired": True, "skip_reason": None, "launched": 1, "target": "range",
                                    "pushed_skipped": 0,
                                    "returned": {"important": 1, "pre_existing": 0, "nit": 2},
                                    "excluded": 0, "demoted": 0}, **builtin)
        return p

    def size_file(self) -> Path:
        proc = subprocess.run(
            ["bash", "-c", '. "$1/scripts/lib/review-paths.sh"; review_paths_init ""; '
                           'review_path size', "_", str(PLUGIN)],
            cwd=self.root, capture_output=True, text=True, env=self.env_home())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return Path(proc.stdout.strip())

    # ---- measure-tokens.sh --------------------------------------------------------

    def test_the_fork_and_its_grandchild_form_the_builtin_subtree(self):
        d = self.measure(self.standard())
        disp, b = d["dispatch"], d["layers"]["builtin"]
        # w / s / fork / 孫 の 4 体。fork と孫が部分木、w と s が結果の返った depth 1
        self.assertEqual((disp["agents"], disp["agents_builtin"], disp["agents_completed"],
                          disp["agents_nested"], disp["agents_abandoned"]), (4, 2, 2, 0, 0))
        self.assertNotIn("unresolved", disp, "toolUseId の無い fork を引き当て失敗に数えている")
        self.assertEqual((disp["verdict"], disp["waves"], disp["wave_sizes"]), ("batched", 1, [2]))
        self.assertEqual((b["invoked"], b["forks"], b["agents"], b["skill_calls"]), (True, 1, 2, 1))

    def test_layer_usage_and_duration(self):
        layers = self.measure(self.standard())["layers"]
        b, w, s = layers["builtin"], layers["wrapper"], layers["spec_compliance"]
        # fork: 200 + 300 / 孫: 70 / fork が孫を起動した行: 0。fork の行の時刻は BASE から +6〜+31 秒（wave の発行は +1 秒）
        self.assertEqual((b["turns"], b["output"], b["cache_write"], b["cache_read"]), (4, 570, 1000, 3000))
        self.assertEqual(b["duration_sec"], 25)
        self.assertEqual((b["cc_versions"], b["models"]), (["2.1.351"], ["claude-opus-5-5"]))
        self.assertEqual((w["agents"], w["turns"], w["output"], w["duration_sec"], w["models"]),
                         (1, 2, 150, 43, ["claude-opus-5-5"]))
        self.assertEqual((s["agents"], s["turns"], s["output"]), (1, 1, 40))

    def test_two_fork_versions_are_both_listed(self):
        path = self.write_builtin([[("w", self.WRAPPER)]], forks={"w": [("2.1.350", "2.1.351")]})
        self.assertEqual(self.measure(path)["layers"]["builtin"]["cc_versions"], ["2.1.350", "2.1.351"])

    def test_a_message_in_the_subtree_and_outside_goes_outside(self):
        """fork が親のメッセージを複製しても、部分木と sub の合計に二重に数えない."""
        d = self.measure(self.standard(copy_wrapper_message=True))
        self.assertEqual(d["layers"]["builtin"]["output"], 570, "複製を部分木に数えている")
        self.assertEqual(d["layers"]["wrapper"]["output"], 150)
        # sub: w 150 + s 40 + 部分木 570
        self.assertEqual(d["sub"]["output"], 760)

    def test_no_fork_means_not_invoked(self):
        path = self.write_builtin([[("w", self.WRAPPER), ("s", self.SPEC)]],
                                  skill_result="Skill が失敗した", skill_error=True)
        d = self.measure(path)
        b = d["layers"]["builtin"]
        self.assertEqual((b["invoked"], b["forks"], b["agents"], b["skill_calls"], b["returned"]),
                         (False, 0, 0, 1, None))
        self.assertEqual(d["dispatch"]["agents_builtin"], 0)

    def test_returned_counts_from_the_skill_result(self):
        self.assertEqual(self.measure(self.standard())["layers"]["builtin"]["returned"],
                         {"important": 1, "pre_existing": 0, "nit": 2})

    def test_returned_counts_need_a_readable_array(self):
        for label, body, want in (
                ("配列が無い", "指摘は見つからなかった", None),
                ("語彙外の severity は important", '[{"file": "a", "severity": "major"}]',
                 {"important": 1, "pre_existing": 0, "nit": 0}),
                ("severity の無い配列", '[{"file": "a"}]', None),
                ("空の配列", "結果: []", {"important": 0, "pre_existing": 0, "nit": 0}),
                ("前置きの [] より後の配列", 'メモ [] の後に [{"severity": "pre_existing"}]',
                 {"important": 0, "pre_existing": 1, "nit": 0}),
                ("ブロックの配列", [{"type": "text", "text": '[{"severity": "nit"}]'}],
                 {"important": 0, "pre_existing": 0, "nit": 1}),
                ("本文の無いブロックが混ざる配列",
                 [{"type": "image"}, "x", {"type": "text", "text": '[{"severity": "nit"}]'}],
                 {"important": 0, "pre_existing": 0, "nit": 1}),
                ("文字列でも配列でもない本文", {"text": '[{"severity": "nit"}]'}, None),
                ("公開 docs の表記", '[{"severity": "Important"}, {"severity": "Pre-existing"}, {"severity": "NIT"}]',
                 {"important": 1, "pre_existing": 1, "nit": 1})):
            with self.subTest(label):
                shutil.rmtree(self.home / ".claude" / "projects", ignore_errors=True)
                path = self.standard(skill_result=body)
                self.assertEqual(self.measure(path)["layers"]["builtin"]["returned"], want)

    def put_sub(self, path: Path, key: str, rows: list[dict], meta: dict) -> None:
        """`write_builtin` が作った回に、体を 1 つ足すか差し替える."""
        sub = path.parent / "s1" / "subagents"
        (sub / ("agent-%s.jsonl" % key)).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        (sub / ("agent-%s.meta.json" % key)).write_text(json.dumps(meta), encoding="utf-8")

    @staticmethod
    def tool(name: str, tool_id: str, **inp) -> dict:
        return {"type": "tool_use", "id": tool_id, "name": name, "input": inp}

    def test_a_nested_fork_without_a_tool_use_id_joins_through_its_parent(self):
        """部分木は親をたどって決める。子のファイル名が親より先に並んでも、親が部分木の外でも取り違えない."""
        path = self.standard()
        for key, parent in (("a0", "fw0"), ("a1", "s")):
            self.put_sub(path, key, [self._usage(30, "%s-1" % key, 7)], {"parentAgentId": parent, "spawnDepth": 3})
        b = self.measure(path)["layers"]["builtin"]
        # fork と孫（570）に、fork の子の a0（7）だけが加わる。a1 の親は spec-compliance の体
        self.assertEqual((b["agents"], b["forks"], b["output"]), (3, 1, 577))

    def test_a_tool_use_id_decides_the_subtree_over_the_parent_id(self):
        """`toolUseId` を引ける体は、`parentAgentId` の親のファイルが無くても部分木に入る."""
        path = self.standard()
        self.put_sub(path, "gfw0", [self._usage(21, "gfw0-1", 70)],
                     {"toolUseId": "tu-gfw0", "parentAgentId": "no-such-file", "spawnDepth": 3})
        b = self.measure(path)["layers"]["builtin"]
        self.assertEqual((b["agents"], b["output"]), (2, 570))

    def test_only_the_review_skill_makes_a_fork(self):
        """包む agent が呼んだ別の Skill は起動の回数に、別の tool から起動した体は fork に数えない."""
        path = self.standard()
        wrapper = path.parent / "s1" / "subagents" / "agent-w.jsonl"
        with open(wrapper, "a", encoding="utf-8") as f:
            f.write(json.dumps(self._usage(47, "w-3", 0, content=[
                self.tool("Skill", "sk-other", skill="simplify"), self.tool("Workflow", "wf-1")])) + "\n")
        self.put_sub(path, "x", [self._usage(48, "x-1", 9)], {"toolUseId": "wf-1", "spawnDepth": 2})
        b = self.measure(path)["layers"]["builtin"]
        self.assertEqual((b["skill_calls"], b["forks"], b["agents"], b["output"]), (1, 1, 2, 570))

    def test_calling_the_skill_makes_a_wrapper_only_of_an_unnamed_agent(self):
        """テンプレートのパスを含まない指示の体は、Skill を呼べば包む agent とみなす。役の決まった体は呼んでも役が変わらない."""
        path = self.write_builtin([[("h", "組み込みのレビューを呼ぶ"), ("s", self.SPEC)]])
        for key, out in (("h", 11), ("s", 13)):
            self.put_sub(path, key, [self._usage(4, "%s-1" % key, out, content=[
                self.tool("Skill", "sk-%s" % key, skill="code-review")])],
                {"toolUseId": "tu-%s" % key, "spawnDepth": 1})
        layers = self.measure(path)["layers"]
        self.assertEqual((layers["wrapper"]["agents"], layers["wrapper"]["output"]), (1, 11))
        self.assertEqual((layers["spec_compliance"]["agents"], layers["spec_compliance"]["output"]), (1, 13))

    def test_the_duration_needs_both_ends(self):
        path = self.standard()
        rows = [self._usage(3, "w-1", 100), dict(self._usage(46, "w-2", 50), timestamp="unknown")]
        self.put_sub(path, "w", rows, {"toolUseId": "tu-w", "spawnDepth": 1})
        w = self.measure(path)["layers"]["wrapper"]
        self.assertEqual((w["output"], w["duration_sec"]), (150, None))

    def test_the_returned_counts_come_from_the_latest_call(self):
        """起動し直した回は後から呼んだほうの戻り値を採る。Skill の id の並びは呼んだ順ではない."""
        path = self.write_builtin([[("w", self.WRAPPER)], [("v", self.WRAPPER)]])
        self.put_sub(path, "v", [
            self._usage(13, "v-1", 100, content=[self.tool("Skill", "sk-v", skill="code-review")]),
            self._result(51, "sk-v", "[]")], {"toolUseId": "tu-v", "spawnDepth": 1})
        self.assertEqual(self.measure(path)["layers"]["builtin"]["returned"],
                         {"important": 0, "pre_existing": 0, "nit": 0})

    # ---- publish-review-event.sh ---------------------------------------------------

    def test_publish_carries_builtin_run_and_spec_run(self):
        self.standard()
        r = self.publish(self.builtin_payload(), env=self.env_home())
        self.assertEqual(r.returncode, 0, r.stderr)
        p = self.last_payload()
        self.assertEqual(p["builtin_run"], {
            "schema": 1, "invoked": True, "cc_version": "2.1.351", "cc_versions": ["2.1.351"],
            "model": "claude-opus-5-5", "duration_sec": 25, "agents": 2, "turns": 4,
            "output_k": 0.6, "cache_write_k": 1.0, "cache_read_k": 3.0,
            "wrapper": {"agents": 1, "turns": 2, "output_k": 0.1, "cache_write_k": 0.0,
                        "cache_read_k": 0.0, "duration_sec": 43, "model": "claude-opus-5-5"},
            "relay_compared": True})
        self.assertEqual(p["spec_run"], {"schema": 1, "agents": 1, "turns": 1, "output_k": 0.0,
                                         "cache_write_k": 0.0, "cache_read_k": 0.0, "duration_sec": 0})
        self.assertEqual(p["builtin_review"]["gate_schema"], 1)
        for gap in ("builtin-not-invoked", "builtin-relay-mismatch", "agents-mismatch"):
            self.assertNotIn(gap, p["measurement_gaps"])

    def test_mixed_versions_do_not_pick_one(self):
        self.write_builtin([[("w", self.WRAPPER)]], forks={"w": [("2.1.350", "2.1.351")]})
        self.publish(dict(self.builtin_payload(), agents={"explorer": 0, "reviewer": 0}), env=self.env_home())
        run = self.last_payload()["builtin_run"]
        self.assertEqual((run["cc_version"], run["cc_versions"]), (None, ["2.1.350", "2.1.351"]))

    def test_caller_written_runs_are_dropped(self):
        self.standard()
        self.publish(dict(self.builtin_payload(), builtin_run={"invoked": False, "agents": 99},
                          spec_run={"agents": 99}), env=self.env_home())
        p = self.last_payload()
        self.assertEqual((p["builtin_run"]["invoked"], p["builtin_run"]["agents"], p["spec_run"]["agents"]),
                         (True, 2, 1))

    def test_caller_written_runs_are_dropped_without_a_transcript(self):
        self.publish(dict(BASE_PAYLOAD, builtin_run={"invoked": True}, spec_run={"agents": 1}),
                     env=self.env_home())
        p = self.last_payload()
        self.assertNotIn("builtin_run", p)
        self.assertNotIn("spec_run", p)

    def test_comment_accuracy_reviewer_is_its_own_layer(self):
        """comment-accuracy の reviewer は spec-compliance とも包む agent とも別の層に数える（#701）."""
        path = self.write_builtin([[("w", self.WRAPPER), ("s", self.SPEC), ("c", self.ACCURACY)]],
                                  forks={"w": [("2.1.351", "2.1.351")]})
        d = self.measure(path)
        layers = d["layers"]
        self.assertEqual((layers["comment_accuracy"]["agents"], layers["comment_accuracy"]["turns"],
                          layers["comment_accuracy"]["output"]), (1, 1, 40))
        self.assertEqual((layers["spec_compliance"]["agents"], layers["wrapper"]["agents"]), (1, 1))
        # reviewer-common.md と組で読ませた指示は書き下ろしに数えない
        self.assertEqual(d["agent_prompts"]["handwritten"], 0)

    def test_no_comment_accuracy_reviewer_means_zero_agents(self):
        layers = self.measure(self.standard())["layers"]
        self.assertEqual((layers["comment_accuracy"]["agents"], layers["comment_accuracy"]["turns"]), (0, 0))

    def test_publish_carries_comment_accuracy_run(self):
        self.write_builtin([[("w", self.WRAPPER), ("s", self.SPEC), ("c", self.ACCURACY)]],
                           forks={"w": [("2.1.351", "2.1.351")]})
        p = self.builtin_payload()
        p["agents"] = {"explorer": 0, "reviewer": 2}
        p["comment_accuracy"] = {"fired": True, "skip_reason": None}
        r = self.publish(dict(p, comment_accuracy_run={"agents": 99}), env=self.env_home())
        self.assertEqual(r.returncode, 0, r.stderr)
        p = self.last_payload()
        self.assertEqual(p["comment_accuracy_run"], {"schema": 1, "agents": 1, "turns": 1, "output_k": 0.0,
                                                     "cache_write_k": 0.0, "cache_read_k": 0.0,
                                                     "duration_sec": 0})
        self.assertEqual(p["comment_accuracy"]["gate_schema"], 1)
        # reviewer 2 体（spec-compliance + comment-accuracy）を申告どおりに数えている
        self.assertNotIn("agents-mismatch", p["measurement_gaps"])
        self.assertNotIn("comment-accuracy-mismatch", p["measurement_gaps"])

    def test_comment_accuracy_fired_against_transcript(self):
        """`comment_accuracy.fired` と transcript の起動体数が食い違う回は gap と WARN（#701）.

        比べるのは窓が `since-t0` の回だけ。t0 の無い回（窓 `session`）は前の self-review の reviewer も
        数に入るので比べない
        """
        cases = (([("w", self.WRAPPER), ("s", self.SPEC)], True, 1),   # 起動していないのに真
                 ([("w", self.WRAPPER), ("s", self.SPEC), ("c", self.ACCURACY)], False, 2))  # 起動したのに偽
        t0 = int(self.BASE.replace(tzinfo=timezone.utc).timestamp()) - 60
        for with_t0 in (True, False):
            for agents, fired, reviewers in cases:
                with self.subTest(fired=fired, with_t0=with_t0):
                    self.write_builtin([agents], forks={"w": [("2.1.351", "2.1.351")]})
                    ts = self.ts_file()
                    if with_t0:
                        ts.write_text("t0 %d\n" % t0, encoding="utf-8")
                    else:
                        ts.unlink()
                    p = self.builtin_payload()
                    p["agents"] = {"explorer": 0, "reviewer": reviewers}
                    p["comment_accuracy"] = {"fired": fired, "skip_reason": None if fired else "no-signal"}
                    r = self.publish(p, env=self.env_home())
                    self.assertEqual(r.returncode, 0, r.stderr)
                    got = self.last_payload()
                    self.assertEqual(got["tokens"]["window"], "since-t0" if with_t0 else "session", "前提: 窓")
                    if with_t0:
                        self.assertIn("comment-accuracy-mismatch", got["measurement_gaps"])
                        self.assertIn("コメント整合の起動の申告が transcript と合わない", r.stderr)
                    else:
                        self.assertNotIn("comment-accuracy-mismatch", got["measurement_gaps"])

    def test_comment_accuracy_object_missing_is_a_gap_on_both_builtin_core_skills(self):
        """self-review（#701）と review（#712）の層。どちらの publish でも欠落は gap."""
        p = json.loads(json.dumps(BASE_PAYLOAD))
        del p["comment_accuracy"]
        self.assertEqual(self.publish(p).returncode, 0)
        self.assertIn("payload:comment_accuracy", self.last_payload()["measurement_gaps"])
        r = self.publish(dict(p, pr="12", review_mode="default"), "code-review:review", "--pr", "12")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("payload:comment_accuracy", self.last_payload()["measurement_gaps"])

    def test_comment_accuracy_reasons_are_narrowed_per_skill(self):
        """`scope` / `no-delta` は self-review だけ、`emergency` は review だけの理由（#712）."""
        rv = dict(BASE_PAYLOAD, pr="12", review_mode="default")
        for reason in ("scope", "no-delta"):
            with self.subTest(skill="review", reason=reason):
                r = self.publish(dict(rv, comment_accuracy={"fired": False, "skip_reason": reason}),
                                 "code-review:review", "--pr", "12")
                self.assertEqual(r.returncode, 1)
                self.assertIn("comment_accuracy.skip_reason が語彙外", r.stderr)
        r = self.publish(dict(BASE_PAYLOAD, comment_accuracy={"fired": False, "skip_reason": "emergency"}))
        self.assertEqual(r.returncode, 1)
        self.assertIn("comment_accuracy.skip_reason が語彙外", r.stderr)
        r = self.publish(dict(rv, review_mode="emergency", comment_accuracy={"fired": False, "skip_reason": "emergency"}),
                         "code-review:review", "--pr", "12")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.publish(dict(BASE_PAYLOAD, comment_accuracy={"fired": False, "skip_reason": "no-delta"}))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_comment_accuracy_without_reason_is_a_gap(self):
        self.publish(dict(BASE_PAYLOAD, comment_accuracy={"fired": False}))
        self.assertIn("payload:comment_accuracy.skip_reason", self.last_payload()["measurement_gaps"])

    def test_rule_docs_reviewer_is_its_own_layer(self):
        """claude-md-compliance の reviewer を別の層に数え、publish が起動の実績を載せる（GitHub issue #774）."""
        path = self.write_builtin([[("w", self.WRAPPER), ("c", self.ACCURACY), ("r", self.RULES)]],
                                  forks={"w": [("2.1.351", "2.1.351")]})
        d = self.measure(path)
        layers = d["layers"]
        self.assertEqual((layers["claude_md_compliance"]["agents"], layers["claude_md_compliance"]["output"]), (1, 40))
        self.assertEqual((layers["comment_accuracy"]["agents"], layers["spec_compliance"]["agents"]), (1, 0))
        self.assertEqual(d["agent_prompts"]["handwritten"], 0)
        p = self.builtin_payload()
        p["agents"] = {"explorer": 0, "reviewer": 2}
        p["comment_accuracy"] = p["claude_md_compliance"] = {"fired": True, "skip_reason": None}
        r = self.publish(dict(p, claude_md_compliance_run={"agents": 99}), env=self.env_home())
        self.assertEqual(r.returncode, 0, r.stderr)
        got = self.last_payload()
        self.assertEqual(got["claude_md_compliance_run"], {"schema": 1, "agents": 1, "turns": 1, "output_k": 0.0,
                                                           "cache_write_k": 0.0, "cache_read_k": 0.0, "duration_sec": 0})
        self.assertEqual(got["claude_md_compliance"]["gate_schema"], 1)
        for gap in ("agents-mismatch", "claude-md-compliance-mismatch"):
            self.assertNotIn(gap, got["measurement_gaps"])

    def test_no_rule_docs_reviewer_means_zero_agents(self):
        self.write_builtin([[("w", self.WRAPPER), ("s", self.SPEC)]], forks={"w": [("2.1.351", "2.1.351")]})
        r = self.publish(self.builtin_payload(), env=self.env_home())
        self.assertEqual(r.returncode, 0, r.stderr)
        got = self.last_payload()
        self.assertEqual((got["claude_md_compliance_run"]["agents"], got["claude_md_compliance"]["fired"]), (0, False))
        self.assertNotIn("claude-md-compliance-mismatch", got["measurement_gaps"])

    def test_rule_docs_fired_against_transcript(self):
        """食い違いは両方向で拾い、窓が `session` の回は比べない."""
        t0 = int(self.BASE.replace(tzinfo=timezone.utc).timestamp()) - 60
        for with_t0 in (True, False):
            for agents, fired in (([("w", self.WRAPPER), ("s", self.SPEC)], True),
                                  ([("w", self.WRAPPER), ("s", self.SPEC), ("r", self.RULES)], False)):
                with self.subTest(fired=fired, with_t0=with_t0):
                    self.write_builtin([agents], forks={"w": [("2.1.351", "2.1.351")]})
                    ts = self.ts_file()
                    if with_t0:
                        ts.write_text("t0 %d\n" % t0, encoding="utf-8")
                    else:
                        ts.unlink()
                    p = self.builtin_payload()
                    p["agents"] = {"explorer": 0, "reviewer": len(agents) - 1}
                    p["claude_md_compliance"] = {"fired": fired, "skip_reason": None if fired else "not-rules"}
                    r = self.publish(p, env=self.env_home())
                    self.assertEqual(r.returncode, 0, r.stderr)
                    check = self.assertIn if with_t0 else self.assertNotIn
                    check("claude-md-compliance-mismatch", self.last_payload()["measurement_gaps"])
                    check("規約整合の起動の申告が transcript と合わない（#774）", r.stderr)
                    self.assertNotIn("comment-accuracy-mismatch", self.last_payload()["measurement_gaps"])

    def test_rule_docs_reasons_and_missing_fields(self):
        """理由の語彙は skill で違う。オブジェクト・理由の欠落は両 skill で gap."""
        review = ("code-review:review", "--pr", "12")
        for skill, base, ok, ng in (
                ((), BASE_PAYLOAD, ("no-rule-docs", "not-rules", "scope", "no-delta"), ("emergency", "no-signal")),
                (review, dict(BASE_PAYLOAD, pr="12", review_mode="default"),
                 ("no-rule-docs", "not-rules", "emergency"), ("scope", "no-delta"))):
            for reason in ok + ng:
                with self.subTest(skill=skill, reason=reason):
                    r = self.publish(dict(base, claude_md_compliance={"fired": False, "skip_reason": reason}), *skill)
                    self.assertEqual(r.returncode, 0 if reason in ok else 1, r.stderr)
                    if reason in ng:
                        self.assertIn("claude_md_compliance.skip_reason が語彙外", r.stderr)
            for value, gap in ((None, ""), ({"fired": False}, ".skip_reason"), ({}, ".fired")):
                with self.subTest(skill=skill, value=value):
                    p = {k: v for k, v in base.items() if k != "claude_md_compliance"}
                    if value is not None:
                        p["claude_md_compliance"] = value
                    self.assertEqual(self.publish(p, *skill).returncode, 0)
                    self.assertIn("payload:claude_md_compliance" + gap, self.last_payload()["measurement_gaps"])

    def test_a_run_without_a_fork_is_flagged(self):
        """組み込みを動かしたと申告したのに fork が無い回は手順外."""
        self.write_builtin([[("w", self.WRAPPER), ("s", self.SPEC)]], skill_error=True)
        r = self.publish(self.builtin_payload(returned=None), env=self.env_home())
        self.assertEqual(r.returncode, 0, r.stderr)
        p = self.last_payload()
        self.assertFalse(p["builtin_run"]["invoked"])
        self.assertIn("builtin-not-invoked", p["measurement_gaps"])
        self.assertIn("WARN: 組み込みのレビュー（/code-review）を起動していない（fork の transcript が窓に無い）", r.stderr)
        self.assertIn("`⚠️ 計測: 組み込みのレビューを起動していない（手順外 / #691）`", r.stderr)

    def test_no_delta_is_not_flagged(self):
        """見る差分が無い回は起動しないのが正当（skip_reason か size ファイルの delta_files=0）."""
        self.write_builtin([[("s", self.SPEC)]])
        self.publish(self.builtin_payload(launched=0, returned=None), env=self.env_home())
        self.assertIn("builtin-not-invoked", self.last_payload()["measurement_gaps"],
                      "前提: 同じ transcript で差分がある回は立つ")
        no_delta = self.builtin_payload(fired=False, skip_reason="no-delta", launched=0, returned=None)
        self.size_file().write_text("scope_mode=full\n", encoding="utf-8")
        self.publish(no_delta, env=self.env_home())
        self.assertIn("builtin-not-invoked", self.last_payload()["measurement_gaps"],
                      "delta の無い回の no-delta の申告は認めない")
        self.size_file().write_text("scope_mode=delta\ndelta_files=2\n", encoding="utf-8")
        self.publish(no_delta, env=self.env_home())
        self.assertIn("builtin-not-invoked", self.last_payload()["measurement_gaps"],
                      "delta がある回の no-delta の申告は認めない")
        self.size_file().write_text("scope_mode=delta\ndelta_files=0\n", encoding="utf-8")
        self.publish(no_delta, env=self.env_home())
        p = self.last_payload()
        self.assertFalse(p["builtin_run"]["invoked"], "前提: fork が無い")
        self.assertNotIn("builtin-not-invoked", p["measurement_gaps"])
        self.publish(self.builtin_payload(launched=0, returned=None), env=self.env_home())
        self.assertIn("builtin-not-invoked", self.last_payload()["measurement_gaps"],
                      "delta が空でも前回の対象があれば組み込みを呼ぶ回なので、申告の無い回は立つ")

    def test_declared_failure_without_the_wrapper_is_flagged(self):
        """包む agent を起動せずに失敗と申告した回は、#691 のとおり手順外に数える."""
        self.write_builtin([[("s", self.SPEC)]])
        for reason in ("skill-error", "wrapper-failed", "unparsed"):
            with self.subTest(reason=reason):
                self.publish(self.builtin_payload(fired=False, skip_reason=reason, launched=0, returned=None),
                             env=self.env_home())
                self.assertIn("builtin-not-invoked", self.last_payload()["measurement_gaps"])

    def test_review_is_judged_like_self_review(self):
        """review の中核も組み込みになったので（#712）、同じ transcript の判定で gap を立てる."""
        self.write_builtin([[("s", self.SPEC)]])
        r = self.publish(dict(self.builtin_payload(launched=0, returned=None), review_mode="default"),
                         plugin="code-review:review", env=self.env_home())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("builtin-not-invoked", self.last_payload()["measurement_gaps"])
        self.standard()
        self.publish(dict(self.builtin_payload(), review_mode="default"), plugin="code-review:review",
                     env=self.env_home())
        p = self.last_payload()
        self.assertTrue(p["builtin_run"]["invoked"])
        self.assertNotIn("builtin-not-invoked", p["measurement_gaps"])

    def test_relay_is_not_compared_when_the_failure_is_declared(self):
        """失敗を申告した回は payload の件数が ok の戻りの写しではないので、突合しない."""
        self.standard()
        self.publish(self.builtin_payload(fired=False, skip_reason="wrapper-failed",
                                          returned={"important": 0, "pre_existing": 0, "nit": 0}),
                     env=self.env_home())
        self.assertNotIn("builtin-relay-mismatch", self.last_payload()["measurement_gaps"])

    def test_builtin_skip_reason_is_only_for_the_builtin_core_skills(self):
        """`builtin` は中核が組み込みの skill（self-review と review / #712）の 3 層だけの理由."""
        p = json.loads(json.dumps(BASE_PAYLOAD))
        p.pop("md_polish", None)
        p["adversarial_verify"] = dict(p["adversarial_verify"], fired=False, skip_reason="builtin")
        r = self.publish(dict(p, review_mode="default"), plugin="code-review:review", env=self.env_home())
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.publish(p, plugin="code-review:other", env=self.env_home())
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("adversarial_verify.skip_reason が語彙外", r.stderr)

    def test_declared_failure_is_not_flagged(self):
        """Step 4 の 4.3 どおり失敗を申告した回は、fork が無くても手順外に数えない."""
        self.write_builtin([[("w", self.WRAPPER), ("s", self.SPEC)]], skill_error=True)
        for reason in ("skill-error", "wrapper-failed", "unparsed"):
            with self.subTest(reason=reason):
                r = self.publish(self.builtin_payload(fired=False, skip_reason=reason, returned=None),
                                 env=self.env_home())
                self.assertEqual(r.returncode, 0, r.stderr)
                p = self.last_payload()
                self.assertFalse(p["builtin_run"]["invoked"], "前提: fork が無い")
                self.assertNotIn("builtin-not-invoked", p["measurement_gaps"])
                self.assertNotIn("組み込みのレビューを起動していない", r.stderr)

    def test_relay_mismatch(self):
        self.standard()
        r = self.publish(self.builtin_payload(returned={"important": 1, "pre_existing": 0, "nit": 1}),
                         env=self.env_home())
        self.assertIn("builtin-relay-mismatch", self.last_payload()["measurement_gaps"])
        self.assertIs(self.last_payload()["builtin_run"]["relay_compared"], True)
        self.assertIn("`⚠️ 計測: 組み込みの戻り値の件数が受け渡しで変わった（#691）`", r.stderr)

    def test_relay_is_not_compared_when_either_side_is_unreadable(self):
        self.standard(skill_result="読めない本文")
        self.publish(self.builtin_payload(), env=self.env_home())
        self.assertNotIn("builtin-relay-mismatch", self.last_payload()["measurement_gaps"])
        self.assertIs(self.last_payload()["builtin_run"]["relay_compared"], False)

    def test_launched_and_comment_polish_are_declared(self):
        """申告は reviewer（spec-compliance）+ 包む agent + コメント推敲の専任 agent。fork と孫は数えない."""
        self.write_builtin([[("w", self.WRAPPER), ("s", self.SPEC), ("c", self.COMMENT)]],
                           forks={"w": [("2.1.351",)]})
        for fired, want in ((True, False), (False, True)):
            with self.subTest(comment_polish_fired=fired):
                self.publish(dict(self.builtin_payload(), comment_polish={"fired": fired, "suggested": 0}),
                             env=self.env_home())
                p = self.last_payload()
                self.assertEqual(p["dispatch"]["agents_completed"], 3, "前提: w / s / c が完了")
                self.assertEqual("agents-mismatch" in p["measurement_gaps"], want)

    def test_undecomposed_runs_compare_without_the_subtree(self):
        """結果を引けず分解できない回も、総数から組み込みの部分木を引いて申告と比べる."""
        # 結果の行が 1 つも無い回（Skill と孫の結果も置かない）
        self.write_builtin([[("w", self.WRAPPER), ("s", self.SPEC)]], forks={"w": [("2.1.351",)]},
                           results=False, skill_result=None, grandchild=False)
        self.publish(self.builtin_payload(), env=self.env_home())
        p = self.last_payload()
        self.assertEqual((p["dispatch"]["agents"], p["dispatch"]["agents_completed"],
                          p["dispatch"]["agents_builtin"]), (3, None, 1), "前提: 分解できない回")
        self.assertNotIn("agents-mismatch", p["measurement_gaps"])
        self.publish(self.builtin_payload(launched=2), env=self.env_home())
        self.assertIn("agents-mismatch", self.last_payload()["measurement_gaps"])

    def test_a_relaunch_after_an_abandoned_wrapper_is_not_a_mismatch(self):
        """1 体目の包む agent がエラーで終わり（abandoned）、起動し直した回は、申告 launched=2 と completed がずれても一致とみなす."""
        self.write_builtin([[("w", self.WRAPPER), ("s", self.SPEC)], [("v", self.WRAPPER)]],
                           forks={"v": [("2.1.351",)]}, abandoned=frozenset({"w"}))
        self.publish(self.builtin_payload(launched=2), env=self.env_home())
        p = self.last_payload()
        self.assertEqual((p["dispatch"]["agents_completed"], p["dispatch"]["agents_abandoned"]), (2, 1),
                         "前提: 1 体目は abandoned")
        self.assertNotIn("agents-mismatch", p["measurement_gaps"])
        # 不足が abandoned（1 体）を超える申告（launched=3）は許さない
        self.publish(self.builtin_payload(launched=3), env=self.env_home())
        self.assertIn("agents-mismatch", self.last_payload()["measurement_gaps"])

    def test_old_payload_does_not_add_comment_polish(self):
        """`builtin_review` の無い旧形では `comment_polish.fired` は reviewer への連結で、体を増やさない."""
        self.write_builtin([[("a", self.PLAIN), ("b", self.PLAIN)]])
        for with_builtin, want in ((False, False), (True, True)):
            with self.subTest(with_builtin=with_builtin):
                p = dict(BASE_PAYLOAD, agents={"explorer": 0, "reviewer": 2},
                         comment_polish={"fired": True, "suggested": 1})
                if not with_builtin:
                    del p["builtin_review"]
                self.publish(p, env=self.env_home())
                self.assertEqual("agents-mismatch" in self.last_payload()["measurement_gaps"], want)

    def test_a_relaunch_is_not_a_wave_split(self):
        """包む agent の起動し直しは前の体が返ってからしか出せないので、2 本目の wave を期待に入れる."""
        self.write_builtin([[("w", self.WRAPPER), ("s", self.SPEC)], [("v", self.WRAPPER)]],
                           forks={"v": [("2.1.351",)]})
        self.publish(self.builtin_payload(launched=2), env=self.env_home())
        p = self.last_payload()
        self.assertNotIn("agents-mismatch", p["measurement_gaps"], "前提: 申告が揃っている")
        self.assertEqual((p["dispatch"]["waves_effective"], p["dispatch"]["waves_expected"]), (2, 2))
        self.assertNotIn("wave-split", p["measurement_gaps"])

    def test_missing_fired_and_skip_reason_are_gaps(self):
        for builtin, gap in (({"launched": 1}, "payload:builtin_review.fired"),
                             ({"fired": False, "launched": 0}, "payload:builtin_review.skip_reason")):
            with self.subTest(gap=gap):
                self.publish(dict(BASE_PAYLOAD, builtin_review=builtin), env=self.env_home())
                self.assertIn(gap, self.last_payload()["measurement_gaps"])
        self.publish(env=self.env_home())
        gaps = self.last_payload()["measurement_gaps"]
        self.assertNotIn("payload:builtin_review.fired", gaps)
        self.assertNotIn("payload:builtin_review.skip_reason", gaps)


class TokenAndDispatchPayloadTest(TranscriptFixture):
    """publish が `tokens` / `dispatch` を payload に載せる（GitHub issue #142 / #143）.

    - **#143**: self-review は `tokens` を構造的に載せていなかった（実測: このマシンの
      review:completed 37 件すべてで欠測）。体数削減・分冊の効果は全部そこに出るのに、
      主要レバーの効果が自動集計の外にあった
    - **#142**: `duration_fleet_min` は「9 体を逐次で回した 89 分」と「1 体が 89 分かかった」を
      区別できない。実測 16 回のうち 13 回が逐次発行で、累計 431 分を失っていた
    """

    def test_self_review_carries_tokens(self):
        """**除外の撤回**（#143）。載らない回は「載せない」ではなく欠測として残す."""
        self.write_transcript([[0, 5]])
        self.publish(env=self.env_home())
        p = self.last_payload()
        self.assertIn("tokens", p, "self-review で tokens が載っていない")
        self.assertEqual(p["tokens"]["window"], "session", "t0 が無い回は session 窓")
        self.assertEqual(p["tokens"]["sub_agents"], 2)

    def test_wave_gap_is_split_into_agent_and_idle(self):
        """**wave 間ギャップの内訳を分ける**（GitHub issue #153）.

        `max_inter_wave_sec` は「wave N 起動 → wave N+1 起動」なので、agent が回って
        いた時間とオーケストレーターの統合作業時間が合算されている。どちらが支配的かで
        打ち手が正反対（wave を減らす / 往復を減らす）なので、分けないまま是正すると
        「wave を消したのに fleet が縮まない」を踏む。
        """
        # wave 1 = agent 0,1（0 秒起動 / 終了は 500 と 600 = 最後は 600）→ wave 2 = agent 2（1000 秒起動）
        # ギャップ 1000 秒 = agent 実行 600 + オーケストレーター 400
        self.write_transcript([[0, 0], [1000]], ends={0: 500, 1: 600, 2: 1200})
        self.publish(env=self.env_home())
        d = self.last_payload()["dispatch"]
        self.assertEqual(d["schema"], 5, "schema を上げずにフィールドだけ足している")
        self.assertEqual(d["max_inter_wave_sec"], 1000)
        self.assertEqual(d["inter_wave_agent_sec"], 600, "wave 内の**最後**の終了で測る")
        self.assertEqual(d["inter_wave_idle_sec"], 400)
        self.assertEqual(d["inter_wave_agent_sec"] + d["inter_wave_idle_sec"],
                         d["max_inter_wave_sec"], "内訳の和が総和と一致していない")

    def test_wave_gap_picks_the_largest_gap_not_the_first(self):
        """**argmax を守る**（セルフレビューで検出 / 変異 `i = 0` が生存していた）.

        既存の gap fixture は全部 2 wave（ギャップ 1 本）で、`max(range(...), key=...)` が
        恒等になるため「最大を選ぶ」振る舞いを一度も観測していなかった。explorer →
        reviewer → 反証 は設計上 3 wave 以上なので、破れるのは例外系ではなく主経路。
        壊れると内訳の和 == 総和が破れ、retro の agent 側比率がそのまま歪む。
        """
        # ギャップは 200（wave1→2）と 1000（wave2→3）。内訳は**後者**について出す
        self.write_transcript([[0], [200], [1200]], ends={0: 100, 1: 300, 2: 1300})
        self.publish(env=self.env_home())
        d = self.last_payload()["dispatch"]
        self.assertEqual(d["max_inter_wave_sec"], 1000)
        self.assertEqual((d["inter_wave_agent_sec"], d["inter_wave_idle_sec"]), (100, 900))
        self.assertEqual(d["inter_wave_agent_sec"] + d["inter_wave_idle_sec"],
                         d["max_inter_wave_sec"], "内訳の和が総和と一致していない")

    def test_wave_gap_is_zero_for_a_batched_run(self):
        """1 wave の回は `(0, 0)`（**欠測ではなく実値**）. retro 側の除外根拠になる契約."""
        self.write_transcript([[0, 5]], ends={0: 300, 1: 400})
        self.publish(env=self.env_home())
        d = self.last_payload()["dispatch"]
        self.assertEqual(d["verdict"], "batched")
        self.assertEqual((d["inter_wave_agent_sec"], d["inter_wave_idle_sec"]), (0, 0))

    def test_wave_gap_is_missing_when_an_end_is_unavailable(self):
        """終了時刻が 1 体でも取れなければ**両方 -1**（欠測）.

        取れた体だけで max を採ると「まだ回っていた時間」が短く出て **idle が過大**に
        なり、「オーケストレーターが遅い」という誤った打ち手を選ばせる。
        """
        self.write_transcript([[0, 0], [1000]], ends={0: 500, 2: 1200})   # agent 1 に終了行が無い
        self.publish(env=self.env_home())
        d = self.last_payload()["dispatch"]
        self.assertEqual(d["inter_wave_agent_sec"], -1)
        self.assertEqual(d["inter_wave_idle_sec"], -1)
        # wave 構成そのものは起動時刻だけで決まるので判定は生きている
        self.assertEqual(d["wave_sizes"], [2, 1])
        self.assertEqual(d["max_inter_wave_sec"], 1000)

    def test_wave_gap_absorbs_an_overrunning_agent(self):
        """次の wave 起動時点でまだ回っている agent がいたら、ギャップは**全部 agent 側**.

        `min(last_end, 次の起動)` でクランプしないと `idle` が負になり、`max(0, ...)` で
        0 に潰れて内訳の和が総和と合わなくなる。
        """
        self.write_transcript([[0], [600]], ends={0: 900, 1: 1000})
        self.publish(env=self.env_home())
        d = self.last_payload()["dispatch"]
        self.assertEqual(d["inter_wave_agent_sec"], 600)
        self.assertEqual(d["inter_wave_idle_sec"], 0)

    def test_tokens_carry_cache_read(self):
        """**重み付け最大の項を落とさない**（GitHub issue #156）.

        schema 1 は `output` と main の `cache_write` しか載せておらず、コスト比で
        45% を占める `cache_read` が payload の外にあった（`pending-optimizations.md
        ## 計測の基準値`）。`measure-tokens.sh --json` は元から返しているので、
        **落としていたのは publish 側**。
        """
        # 1k tokens 単位で丸めるので、fixture も k オーダーまで持ち上げる
        # （10/20/30 のままだと全部 0.0 に潰れ、「載っている」と「0」を区別できない）
        self.write_transcript([[0, 5]], scale=1000)
        self.publish(env=self.env_home())
        t = self.last_payload()["tokens"]
        # 3 = usage を message.id 単位で重複排除（スケール変更。フィールドは 2 から同じ）
        self.assertEqual(t["schema"], 3, "算法を変えたのに schema を上げていない")
        # main は 1 メッセージ / sub は 2 体 × 1 メッセージ
        self.assertEqual(t["main_cache_read_k"], 30.0)
        self.assertEqual(t["sub_cache_read_k"], 60.0)
        self.assertEqual(t["sub_cache_write_k"], 40.0)
        # 既存フィールドを壊していない
        self.assertEqual(t["sub_output_k"], 20.0)
        self.assertEqual(t["sub_agents"], 2)

    def test_missing_transcript_is_a_gap_not_a_zero(self):
        """main のメッセージを 1 件も数えられない回に 0 を載せない（retro の中央値と相関を壊すため）.

        transcript そのものを引けない回は別の gap になる（`PublishSessionResolutionTest`）。
        """
        self.write_empty_transcript()
        self.publish(env=self.env_home())
        p = self.last_payload()
        self.assertNotIn("tokens", p)
        self.assertIn("tokens", p["measurement_gaps"])

    def test_a_bad_pre_adjust_vocabulary_raises_a_gap_without_blocking(self):
        """**契約外の `pre_adjust_counts` を可視化する**（GitHub issue #203）.

        `below_threshold_counts` は 4 severity 必須で `exit 1` するのに、対になる
        `pre_adjust_counts` は無検証だった。**fail-fast にはしない**（止めるとその回の計測が
        丸ごと消える / `agents-mismatch` と同じ判断）ので、gap を立てて集計側が外せる形にする。
        """
        p = {k: (dict(v) if isinstance(v, dict) else v) for k, v in BASE_PAYLOAD.items()}
        # 実データにあった形（2026-08-28T05:09:04Z）
        p["pre_adjust_counts"] = {"threshold": "MAJOR", "pre_major": 11, "pre_minor": 10}
        r = self.publish(p, env=self.env_home())
        self.assertEqual(r.returncode, 0, "fail-fast にしている（計測が丸ごと消える）")
        pub = self.last_payload()
        self.assertIn("payload:pre_adjust_counts.vocab", pub["measurement_gaps"])
        self.assertIn("pre_adjust_counts の語彙が契約外", r.stderr)
        self.assertIn("pre_major", r.stderr, "実際のキーを出していない（直す先が分からない）")

    def test_a_contract_shaped_pre_adjust_raises_no_vocab_gap(self):
        """契約どおりの回では立てない（**偽陽性を出さない**）."""
        self.publish(env=self.env_home())
        self.assertNotIn("payload:pre_adjust_counts.vocab",
                         self.last_payload()["measurement_gaps"])

    def test_a_sub_blank_run_falls_the_sub_side_to_null(self):
        """**sub 側の空振りを欠測に倒す**（GitHub issue #199）.

        `main.n > 0` を通っても、申告体数が 1 以上あるのに `sub_agents == 0` なら**窓が
        sub の transcript を覆っていない**。main 側は `main.n == 0` で守られているのに、
        sub 側は `main.n > 0` でありさえすれば `sub_output_k: 0.0` が素通りしていた（非対称）。
        `main_*` は生かし `sub_*` だけ None に倒し、`tokens-sub` で理由を残す。
        """
        # main セッションに usage 行はあるが sub agent は 1 体も窓に無い（`waves=[]`）。
        # `BASE_PAYLOAD` の `agents` は explorer 0 + reviewer 2 = 申告 2 体
        self.write_transcript([], scale=1000)
        self.publish(env=self.env_home())
        p = self.last_payload()
        self.assertIn("tokens", p, "main 側が生きているので tokens ごと落とさない")
        self.assertEqual(p["tokens"]["sub_agents"], 0, "前提: sub が空振りしている")
        self.assertIsNone(p["tokens"]["sub_output_k"], "sub 側の 0 を実値として載せている")
        self.assertIsNone(p["tokens"]["sub_cache_read_k"])
        self.assertIsNone(p["tokens"]["sub_cache_write_k"])
        self.assertIsNotNone(p["tokens"]["main_output_k"], "main 側まで落としている")
        self.assertIn("tokens-sub", p["measurement_gaps"])
        self.assertNotIn("tokens", p["measurement_gaps"], "main が生きているので tokens gap は立てない")

    def test_a_single_agent_review_still_flags_a_sub_blank(self):
        """**申告体数ちょうど 1 でも sub 空振りを倒す**（`>= 1` の境界 / GitHub issue #199）.

        reviewer 1 体だけの回（explorer なし）。ガードが `> 1` に狭まると、最小構成の
        レビューで sub 空振りが素通りする。
        """
        self.write_transcript([], scale=1000)
        p = {k: (dict(v) if isinstance(v, dict) else v) for k, v in BASE_PAYLOAD.items()}
        p["agents"] = {"explorer": 0, "reviewer": 1}     # 申告 1 体ちょうど
        self.publish(p, env=self.env_home())
        pub = self.last_payload()
        self.assertEqual(pub["tokens"]["sub_agents"], 0, "前提: sub が空振りしている")
        self.assertIn("tokens-sub", pub["measurement_gaps"])

    def test_a_zero_agent_review_does_not_flag_a_sub_blank(self):
        """申告 0 体の回では倒さない（sub を測る意味が無い ＝ ガードの下側）.

        `agents` が空 / 全ゼロの退化した回。sub が 0 なのは当然で、欠測ではない。
        """
        self.write_transcript([], scale=1000)
        p = {k: (dict(v) if isinstance(v, dict) else v) for k, v in BASE_PAYLOAD.items()}
        p["agents"] = {"explorer": 0, "reviewer": 0}
        self.publish(p, env=self.env_home())
        pub = self.last_payload()
        self.assertNotIn("tokens-sub", pub["measurement_gaps"],
                         "申告 0 体の回で sub 空振りを立てている")

    def test_a_healthy_sub_run_keeps_its_values(self):
        """sub が窓内にいる回では倒さない（**空振り判定が正常系を巻き込まない**）."""
        self.write_transcript([[0, 5]], scale=1000)
        self.publish(env=self.env_home())
        p = self.last_payload()
        self.assertEqual(p["tokens"]["sub_agents"], 2)
        self.assertEqual(p["tokens"]["sub_output_k"], 20.0)
        self.assertNotIn("tokens-sub", p["measurement_gaps"])

    def test_serial_dispatch_lands_and_warns(self):
        """1 体ずつ別メッセージで発行した回（単独 wave が 3 連続）."""
        self.write_transcript([[0], [600], [1300]])
        res = self.publish(env=self.env_home())
        p = self.last_payload()
        self.assertEqual(p["dispatch"]["verdict"], "serial", p.get("dispatch"))
        self.assertEqual((p["dispatch"]["agents"], p["dispatch"]["waves"]), (3, 3))
        # **現行値をリテラルで固定する**（`>= 2` に緩めない）。集計側は `>=` で前方互換に
        # 読むが、publisher 側は版を上げたときにここが落ちて「集計の層別と契約 doc も
        # 直したか」を問う trip wire になる（実測: #153 で schema 3 に上げた回に発火した）
        self.assertEqual(p["dispatch"]["schema"], 5, "schema を上げたら retro の層別と契約 doc も直したか")
        self.assertIn("逐次発行", res.stderr)
        self.assertIn("#142", res.stderr)

    def test_batched_dispatch_does_not_warn(self):
        """**守れた回は黙る**（⚠️ が出たときだけ行動する契約）."""
        self.write_transcript([[0, 3, 7]])
        res = self.publish(env=self.env_home())
        self.assertEqual(self.last_payload()["dispatch"]["verdict"], "batched")
        self.assertNotIn("逐次発行", res.stderr)

    def test_layered_dispatch_does_not_warn(self):
        """層ごとの wave は設計上正当（explorer → reviewer）。**ここで警告すると
        2 層以上のレビューが毎回警告になる**（GitHub issue #149）."""
        self.write_transcript([[0, 5], [600, 605, 610]])
        res = self.publish(env=self.env_home())
        self.assertEqual(self.last_payload()["dispatch"]["verdict"], "layered")
        self.assertNotIn("逐次発行", res.stderr)

    def test_undecidable_dispatch_is_a_gap_not_batched(self):
        """agent が居ない回を「一括だった」に倒さない（規約遵守の証拠が無い回）."""
        self.write_transcript([])
        self.publish(env=self.env_home())
        p = self.last_payload()
        self.assertNotIn("dispatch", p)
        self.assertIn("dispatch", p["measurement_gaps"])

    def test_late_publish_marks_the_window(self):
        """遅れて publish した回は窓に修正作業が混ざる。**別の名前で出す**（#143）."""
        self.write_transcript([[0, 5]])
        path = self.ts_file()
        now = int(time.time())
        path.write_text("t0 %d\nt1 %d\nw %d\nt2 %d\n"
                        % (now - 3600, now - 3500, now - 2000, now - 1800), encoding="utf-8")
        self.publish(env=self.env_home())
        p = self.last_payload()
        self.assertIn("late-publish", p["measurement_gaps"], "前提: 遅延 publish と判定されている")
        if "tokens" in p:
            self.assertEqual(p["tokens"]["window"], "since-t0-late")

    # ---- `agents`（自己申告）と `dispatch.agents`（機械計測）の突合 / issue #154 ----

    def _with_agents(self, agents: dict, **layers) -> dict:
        p = {k: (dict(v) if isinstance(v, dict) else v) for k, v in BASE_PAYLOAD.items()}
        p["agents"] = agents
        for field, fired in layers.items():
            p[field] = {"fired": fired, "skip_reason": None if fired else "effort"}
        return p

    def test_matching_agent_counts_raise_no_gap(self):
        """一致する回に gap を立てない（立つと発生率が常時 100% になり信号が死ぬ）."""
        self.write_transcript([[0, 5]])                     # 実測 2 体
        self.publish(self._with_agents({"explorer": 0, "reviewer": 2}), env=self.env_home())
        p = self.last_payload()
        self.assertEqual(p["dispatch"]["agents"], 2, "前提: 機械計測が 2 体")
        self.assertNotIn("agents-mismatch", p["measurement_gaps"])

    def test_mismatch_is_recorded_without_failing_publish(self):
        """**fail-fast にしない** — 止めるとその回の計測が丸ごと消える（#154）."""
        self.write_transcript([[0, 5, 9]])                  # 実測 3 体 / 申告 2 体
        r = self.publish(self._with_agents({"explorer": 0, "reviewer": 2}), env=self.env_home())
        self.assertEqual(r.returncode, 0, r.stderr)
        p = self.last_payload()
        self.assertIn("agents-mismatch", p["measurement_gaps"])
        # **両フィールドが残っていること**が「差の大きさを gap に載せない」判断の前提
        self.assertEqual(p["dispatch"]["agents"], 3)
        self.assertEqual(p["agents"]["reviewer"], 2)

    def test_fired_layers_are_added_before_comparing(self):
        """`agents` は meta / skeptic を含まない契約なので `fired` ぶんを足してから比べる.

        補正しないと self-review まで恒常的にずれ、**review 固有という信号が埋もれる**。
        """
        self.write_transcript([[0, 5, 9, 12]])              # 実測 4 体 = reviewer 2 + 動的層 2
        self.publish(self._with_agents({"explorer": 0, "reviewer": 2},
                                       recall_skeptic=True, meta_reviewer=True),
                     env=self.env_home())
        p = self.last_payload()
        self.assertEqual(p["dispatch"]["agents"], 4, "前提: 機械計測が 4 体")
        self.assertNotIn("agents-mismatch", p["measurement_gaps"],
                         "動的層を足さずに比べている")

    def _with_md_polish(self, reviewer: int, fired: bool) -> dict:
        p = self._with_agents({"explorer": 0, "reviewer": reviewer})
        p["md_polish"] = ({"fired": True, "skip_reason": None, "suggested": 2} if fired
                          else {"fired": False, "skip_reason": "no-md-prose", "suggested": 0})
        return p

    def test_md_polish_agent_is_added_before_comparing(self):
        """Markdown 推敲 agent は `agents` に数えない契約なので `md_polish.fired` ぶんを足す（#243）."""
        self.write_transcript([[0, 5, 9]])                  # reviewer 2 + 推敲 1
        self.publish(self._with_md_polish(2, True), env=self.env_home())
        p = self.last_payload()
        self.assertEqual(p["dispatch"]["agents"], 3, "前提: 機械計測が 3 体")
        self.assertNotIn("agents-mismatch", p["measurement_gaps"], "推敲 agent を足さずに比べている")

    def test_md_polish_counted_as_a_reviewer_is_a_mismatch(self):
        """推敲 agent を `reviewer` に含めて申告すると `fired` と二重に数える（doc が禁じている形）."""
        self.write_transcript([[0, 5, 9]])
        self.publish(self._with_md_polish(3, True), env=self.env_home())
        self.assertIn("agents-mismatch", self.last_payload()["measurement_gaps"])

    def test_unfired_md_polish_is_not_added(self):
        self.write_transcript([[0, 5]])
        self.publish(self._with_md_polish(2, False), env=self.env_home())
        self.assertNotIn("agents-mismatch", self.last_payload()["measurement_gaps"])

    def test_non_headcount_keys_are_not_summed(self):
        """`verify_findings` / `explorer_waves` は**体数ではない**ので足さない.

        どちらも `agents` の中に整数で同居しているため、キー名で絞らずに整数を拾うと
        黙って加算され、**一致しているのに `agents-mismatch` が立ち続ける**（＝欠測率が
        飽和して #154 の観測目的そのものが消える）。
        """
        self.write_transcript([[0, 5]])                     # 実測 2 体
        self.publish(self._with_agents(
            {"explorer": 0, "reviewer": 2, "verify_findings": 10}), env=self.env_home())
        p = self.last_payload()
        self.assertEqual(p["agents"]["explorer_waves"], 0, "前提: 打点由来の値も同居している")
        self.assertNotIn("agents-mismatch", p["measurement_gaps"])

    def test_unfired_layers_are_not_added(self):
        """`fired=false` の層は起動していないので足さない（逆方向の取り違え）."""
        self.write_transcript([[0, 5]])                     # 実測 2 体
        self.publish(self._with_agents({"explorer": 0, "reviewer": 2},
                                       recall_skeptic=False, meta_reviewer=False),
                     env=self.env_home())
        self.assertNotIn("agents-mismatch", self.last_payload()["measurement_gaps"])

    def test_undeterminable_dispatch_does_not_raise_the_mismatch_gap(self):
        """発行パターンを引けない回は `dispatch` gap のまま（是正先が違う）."""
        self.write_empty_transcript()
        self.publish(self._with_agents({"explorer": 0, "reviewer": 2}), env=self.env_home())
        gaps = self.last_payload()["measurement_gaps"]
        self.assertIn("dispatch", gaps, "前提: 判定不能な回")
        self.assertNotIn("agents-mismatch", gaps)


class InvocationPublishTest(TranscriptFixture):
    """体ごとの往復数と呼び出し経路を payload に載せる（GitHub issue #265）.

    transcript は計測ストアに同期しないので、payload に無い値はレビューを回したマシンでしか取れない。
    どちらも transcript から機械的に取り、呼び出し側（SKILL）が書いた値は捨てる。
    """

    def _main(self) -> Path:
        return self.home / ".claude" / "projects" / self.slug() / "s1.jsonl"

    def _append(self, *entries: dict) -> None:
        with self._main().open("a", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")

    @staticmethod
    def _tool(name: str, inp: dict) -> dict:
        return {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": name, "input": inp}]}}

    def _start(self) -> dict:
        return self._tool("Bash", {"command": 'bash "$R/scripts/review-timing.sh" start'})

    @staticmethod
    def _slash(name: str) -> dict:
        return {"type": "user", "message": {"role": "user", "content":
                "<command-message>%s</command-message>\n<command-name>/%s</command-name>"
                % (name, name)}}

    def test_turns_per_agent_are_the_per_agent_numbers(self):
        self.write_transcript([[0, 5]], scale=1000, ends={0: 20})    # agent-0 は 2 往復・agent-1 は 1 往復
        meta = self._main().parent / "s1" / "subagents" / "agent-0.meta.json"
        meta.write_text(json.dumps({"toolUseId": "tu-0", "description": "TEAM-123 の関数 A を見る"},
                                   ensure_ascii=False), encoding="utf-8")
        self.publish(env=self.env_home())
        p = self.last_payload()
        tok = p["tokens"]
        self.assertEqual(tok["sub_turns"], [2, 1])
        self.assertEqual(tok["sub_turns_max"], 2)
        self.assertEqual(tok["sub_turns_median"], 1.5)
        self.assertEqual(tok["sub_cache_read_per_turn_k_median"], 30.0)
        self.assertNotIn("TEAM-123", json.dumps(p, ensure_ascii=False), "agent の description が載っている")

        out = self.run_script(MEASURE, "--per-agent", "--session", str(self._main()),
                              env=self.env_home()).stdout
        turns = sorted((int(line.split()[-5]) for line in out.splitlines()
                        if line.startswith(("TEAM-123", "agent-"))), reverse=True)
        self.assertEqual(turns, tok["sub_turns"], "`--per-agent` と数が違う")

    def test_no_turns_without_subagents(self):
        self.write_transcript([])
        self.publish(env=self.env_home())
        self.assertNotIn("sub_turns", self.last_payload()["tokens"])

    def test_the_route_is_judged_from_the_transcript(self):
        self.write_transcript([[0, 5]])
        self._append(self._slash("issue-workflow:start"),
                     self._tool("Skill", {"skill": "feature-dev:feature-dev"}),
                     self._tool("Skill", {"skill": "code-review:self-review"}),
                     self._start())
        self.publish(env=self.env_home())
        self.assertEqual(self.last_payload()["invocation"],
                         {"via": "skill-tool", "parent": "feature-dev:feature-dev", "rereview": False,
                          "schema": 2})

    def test_a_rereview_declaration_is_read_from_the_skill_args(self):
        """G-V ループが渡す `--rereview` を transcript から読んで載せる（GitHub issue #296）."""
        self.write_transcript([[0, 5]])
        self._append(self._tool("Skill", {"skill": "feature-dev:feature-dev"}),
                     self._tool("Skill", {"skill": "code-review:self-review",
                                          "args": "--focus error-handling --embed --rereview"}),
                     self._start())
        self.publish(env=self.env_home())
        self.assertIs(self.last_payload()["invocation"]["rereview"], True)

    def test_a_rereview_run_does_not_derive_no_surface(self):
        """再レビューの回は skeptic の skip_reason を `surface=false` から導出しない（#638）.

        対照の通常の回は導出する。片方だけだと、`rereview` の判定を反転させた変異か、申告の読み出しを
        空にした変異のどちらかが生き残る（GitHub issue #687）。
        """
        payload = {k: (dict(v) if isinstance(v, dict) else v) for k, v in BASE_PAYLOAD.items()}
        payload["recall_skeptic"] = {"fired": False, "surface": False, "skip_reason": None}
        for args, want in (("--rereview", None), ("--focus error-handling", "no-surface")):
            with self.subTest(args=args):
                self.write_transcript([[0, 5]])
                self._append(self._tool("Skill", {"skill": "code-review:self-review", "args": args}),
                             self._start())
                r = self.publish(payload, env=self.env_home())
                self.assertEqual(r.returncode, 0, r.stderr)
                got = self.last_payload()
                self.assertIs(got["invocation"]["rereview"], args == "--rereview", "前提の申告が読めていない")
                self.assertEqual(got["recall_skeptic"]["skip_reason"], want)
                self.assertIn("payload:recall_skeptic.skip_reason", got["measurement_gaps"])

    def test_a_route_written_by_the_caller_is_discarded(self):
        self.write_transcript([[0, 5]])
        self.publish(dict(BASE_PAYLOAD, invocation={"via": "slash", "parent": "x", "rereview": True}),
                     env=self.env_home())
        self.assertEqual(self.last_payload()["invocation"],
                         {"via": "unknown", "parent": None, "rereview": None, "schema": 2},
                         "start が無い transcript なのに呼び出し側の値が残っている")

    def test_an_unresolved_session_is_unknown(self):
        self.write_transcript([[0, 5]])
        env = self.env_home()
        del env["CLAUDE_CODE_SESSION_ID"]
        self.publish(env=env)
        self.assertEqual(self.last_payload()["invocation"],
                         {"via": "unknown", "parent": None, "rereview": None})

    def _publish_with_judge(self, judged: dict) -> dict:
        """判定器（`lib/invocation.py`）の出力を差し替えて publish する.

        publish は判定器の出力を検証してから載せる。判定器は正しい値しか出さないので、検証の分岐は
        判定器を stub にしないと通らない（#267: 検証の `and` を `or` にした変異が生き残っていた）。
        """
        scripts = detached_plugin(self.root, {"name": "code-review", "version": plugin_version()})
        (scripts / "lib" / "invocation.py").write_text(
            "print(%r)\n" % json.dumps(judged), encoding="utf-8")
        self.write_transcript([[0, 5]])
        body = json.dumps(BASE_PAYLOAD, ensure_ascii=False)
        r = self.run_script(scripts / "publish-review-event.sh", "--plugin", "code-review:self-review",
                            "--payload", body, env=self.env_home())
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.last_payload()["invocation"]

    def test_a_valid_judgement_passes_through(self):
        """前提: stub の値がそのまま載る経路が生きている（下 2 本が fallback を見ていることの裏付け）."""
        self.assertEqual(self._publish_with_judge({"via": "slash", "parent": "other", "rereview": True}),
                         {"via": "slash", "parent": "other", "rereview": True})

    def test_a_judge_without_rereview_is_undecided(self):
        """鍵を持たない判定器（#296 より前の形）は通し、`rereview` は None（判定できない）にする."""
        self.assertEqual(self._publish_with_judge({"via": "slash", "parent": "other"}),
                         {"via": "slash", "parent": "other", "rereview": None})

    def test_an_unknown_via_falls_back(self):
        self.assertEqual(self._publish_with_judge({"via": "bogus", "parent": None}),
                         {"via": "unknown", "parent": None, "rereview": None}, "語彙外の via が載っている")

    def test_a_non_string_parent_falls_back(self):
        self.assertEqual(self._publish_with_judge({"via": "slash", "parent": 5}),
                         {"via": "unknown", "parent": None, "rereview": None},
                         "文字列でない parent が載っている")

    def test_an_integer_rereview_falls_back(self):
        """`1 in (True, False)` は真になるので、型で弾いていることを確かめる."""
        self.assertEqual(self._publish_with_judge({"via": "slash", "parent": None, "rereview": 1}),
                         {"via": "unknown", "parent": None, "rereview": None})

    def test_a_string_rereview_falls_back(self):
        self.assertEqual(self._publish_with_judge({"via": "slash", "parent": None, "rereview": "true"}),
                         {"via": "unknown", "parent": None, "rereview": None})

    def test_the_rule_version_passes_through(self):
        """判定規則の版（GitHub issue #300 / #301）。retro が旧判定器の回を層別する."""
        self.assertEqual(self._publish_with_judge({"via": "slash", "parent": None, "rereview": False,
                                                   "schema": 2}),
                         {"via": "slash", "parent": None, "rereview": False, "schema": 2})

    def test_a_boolean_rule_version_is_dropped(self):
        """`True` も int なので型で弾く。版を落としても経路の判定は残す."""
        self.assertEqual(self._publish_with_judge({"via": "slash", "parent": None, "rereview": False,
                                                   "schema": True}),
                         {"via": "slash", "parent": None, "rereview": False})

    def test_a_string_rule_version_is_dropped(self):
        self.assertEqual(self._publish_with_judge({"via": "slash", "parent": None, "rereview": False,
                                                   "schema": "2"}),
                         {"via": "slash", "parent": None, "rereview": False})


class PublishSessionResolutionTest(TranscriptFixture):
    """publish は transcript を `CLAUDE_CODE_SESSION_ID` から引く（GitHub issue #246）.

    旧版は「候補 dir の最新 `.jsonl`」で推定しており、並行セッションがあると別セッションの
    `tokens` / `models` / `dispatch` をもっともらしい値として載せていた（照合できた 105 件中 6 件）。
    **引けないときは推定に倒さず欠測にする** — 混入は gap にも出ないので欠測より害が大きい。
    """

    def _newer_parallel_session(self) -> None:
        """同じ slug に**より新しい**別セッションを置く（09-01 の型: cwd が合っていても外れる）."""
        path = self.home / ".claude" / "projects" / self.slug() / "s9.jsonl"
        path.write_text("\n".join(
            json.dumps({"type": "assistant", "timestamp": "2026-08-18T01:00:0%dZ" % i,
                        "message": {"model": "claude-opus-4-8",
                                    "usage": {"output_tokens": 999}}})
            for i in range(3)) + "\n", encoding="utf-8")
        later = time.time() + 60
        os.utime(path, (later, later))

    def _unmeasured(self, p: dict) -> None:
        for field in ("tokens", "models", "dispatch"):
            self.assertNotIn(field, p, "引けなかった回に `%s` が載っている" % field)
        self.assertIn("session-unresolved", p["measurement_gaps"])
        # 原因は 1 つなので識別子も 1 つ（`tokens` / `models` / `dispatch` を重ねて立てない）
        for gap in ("tokens", "models", "dispatch"):
            self.assertNotIn(gap, p["measurement_gaps"])

    def test_a_newer_parallel_session_is_not_picked(self):
        self.write_transcript([[0, 5]])
        self._newer_parallel_session()
        self.publish(env=self.env_home())
        p = self.last_payload()
        self.assertEqual(p["tokens"]["session"], "s1.jsonl", "並行セッションの値を載せている")
        self.assertEqual(p["tokens"]["session_source"], "env")
        self.assertEqual(p["models"]["main"], "claude-opus-5")
        self.assertEqual(p["dispatch"]["agents"], 2)

    def test_a_transcript_outside_the_candidate_dirs_is_found(self):
        """publish 前に `cd` した回（09-18 / 09-20 / 09-25 の型）。候補 slug に自分が居ない."""
        self.write_transcript([[0, 5]])
        projects = self.home / ".claude" / "projects"
        (projects / self.slug()).rename(projects / "-started-elsewhere")
        self.publish(env=self.env_home())
        p = self.last_payload()
        self.assertEqual(p["tokens"]["session"], "s1.jsonl")
        self.assertEqual(p["tokens"]["sub_agents"], 2, "sub transcript を id で辿れていない")

    def _stale_copy(self, mtime_offset: float) -> Path:
        """同じ id の transcript を、辞書順で先に来る別 dir に置く（worktree ⇄ 本体を移ったセッション / #263）."""
        stale = self.home / ".claude" / "projects" / "-aaa-worktree" / "s1.jsonl"
        stale.parent.mkdir(parents=True)
        stale.write_text(json.dumps({"type": "assistant", "timestamp": "2026-08-17T00:00:00Z",
                                     "message": {"model": "claude-opus-4-8"}}) + "\n",
                         encoding="utf-8")
        # 両方に**整数秒**を設定する。bash の `-nt` は Linux ではナノ秒・macOS の bash 3.2 では秒で比べるので、
        # 本物の st_mtime（float）から作ると Linux では端数がずれて同着にならない（CI でだけ落ちた）
        real = self.home / ".claude" / "projects" / self.slug() / "s1.jsonl"
        base = int(real.stat().st_mtime)
        os.utime(real, (base, base))
        t = base + int(mtime_offset)
        os.utime(stale, (t, t))
        return stale

    def test_the_newest_copy_of_the_same_id_is_picked(self):
        """glob の先頭（辞書順）ではなく最終更新が新しい方を採る."""
        self.write_transcript([[0, 5]])
        self._stale_copy(-3600)
        self.publish(env=self.env_home())
        p = self.last_payload()
        self.assertEqual(p["models"]["main"], "claude-opus-5", "古いコピーを引いている")
        self.assertEqual(p["dispatch"]["agents"], 2)
        self.assertNotIn("session-unresolved", p["measurement_gaps"])

    def test_copies_that_cannot_be_ordered_are_not_estimated(self):
        """最終更新が同じで選べないなら、どちらかに倒さず欠測にする."""
        self.write_transcript([[0, 5]])
        self._stale_copy(0)
        self.publish(env=self.env_home())
        self._unmeasured(self.last_payload())

    def test_no_session_id_is_not_estimated(self):
        """id が無ければ、候補 dir に transcript があっても推定しない."""
        self.write_transcript([[0, 5]])
        env = self.env_home()
        del env["CLAUDE_CODE_SESSION_ID"]
        self.publish(env=env)
        self._unmeasured(self.last_payload())

    def test_an_id_without_a_transcript_is_not_estimated(self):
        self.write_transcript([[0, 5]])
        self.publish(env=self._env(HOME=str(self.home), CLAUDE_CODE_SESSION_ID="s0"))
        self._unmeasured(self.last_payload())

    def test_an_id_that_is_not_a_single_path_component_is_rejected(self):
        """id は glob に入るので、`/` を含む値でプロジェクト dir の外を指させない."""
        self.write_transcript([[0, 5]])
        self.publish(env=self._env(HOME=str(self.home),
                                   CLAUDE_CODE_SESSION_ID="../%s/s1" % self.slug()))
        self._unmeasured(self.last_payload())

    def test_caller_supplied_measurements_are_dropped_when_unresolved(self):
        """呼び出し側が書いた値を機械計測のふりで残さない（`models` の fail-closed と同じ）."""
        self.write_transcript([[0, 5]])
        payload = dict(BASE_PAYLOAD, tokens={"schema": 3}, models={"main": "claude-opus-5"},
                       dispatch={"agents": 2})
        env = self.env_home()
        del env["CLAUDE_CODE_SESSION_ID"]
        self.publish(payload, env=env)
        self._unmeasured(self.last_payload())


class ClosingActionsPublishTest(ScriptTestBase):
    """publish が self-review Step 7 で直すものを件数から出す（GitHub issue #279 / #589）.

    指摘だけを直し、Markdown 推敲を落とした実例がある（#279 の頃は聞く質問の取りこぼし）。
    直すものは payload の件数だけで決まるので、記憶ではなくこの行に従わせる。
    """

    HEAD = "Step 7 で直すもの"

    def _line(self, plugin: str = "code-review:self-review", *extra: str, **over) -> str:
        p = json.loads(json.dumps(BASE_PAYLOAD))
        p.update({"blocker_count": 0, "critical_count": 0, "major_count": 0, "minor_count": 0})
        p.update(over)
        # 分類の合計は報告件数と一致させる（publish が検証する）
        p["findings_class"] = {"lint": 0, "test": 0, "judgement": sum(
            p[k] for k in ("blocker_count", "critical_count", "major_count", "minor_count"))}
        r = self.publish(p, plugin, *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = [l for l in r.stdout.splitlines() if l.startswith(self.HEAD)]
        self.assertLessEqual(len(lines), 1, r.stdout)
        return lines[0] if lines else ""

    def test_all_zero_says_none(self):
        self.assertIn("なし（指摘・コメント推敲・Markdown 推敲がすべて 0 件", self._line())

    def test_one_finding_is_fixed_without_asking(self):
        line = self._line(minor_count=1)
        self.assertIn("指摘 1 件（すべて直す。直し方が 1 つに決まらないものだけ、ほかを直した後に聞く）", line)
        self.assertNotIn("Markdown 推敲", line)
        self.assertNotIn("AskUserQuestion", line)

    def test_findings_are_summed_over_severities(self):
        self.assertIn("指摘 4 件（",
                      self._line(blocker_count=1, critical_count=1, major_count=1, minor_count=1))

    def test_md_polish_alone_is_not_dropped(self):
        """指摘 0 件でも Markdown 推敲があれば直すものに入れる（#279 の実例はこの形）."""
        line = self._line(md_polish={"fired": True, "skip_reason": None, "suggested": 1})
        self.assertIn("Markdown 推敲 1 件（md-polish-guide.md の 6 節の規則で適用）", line)
        self.assertNotIn("指摘", line)
        self.assertNotIn("なし", line.split("（--embed")[0])

    def test_findings_and_md_polish_are_both_listed(self):
        line = self._line(major_count=2, md_polish={"fired": True, "skip_reason": None,
                                                    "suggested": 4})
        self.assertRegex(line, r"指摘 2 件（[^）]*） / Markdown 推敲 4 件（")

    def test_comment_polish_is_applied_in_full(self):
        self.assertIn("コメント推敲 3 件（全件適用）",
                      self._line(comment_polish={"fired": True, "suggested": 3}))
        self.assertIn("なし", self._line(comment_polish={"fired": True, "suggested": 0}))

    def test_unmeasured_suggestions_are_flagged(self):
        line = self._line(md_polish={"fired": True, "skip_reason": None, "suggested": -1})
        self.assertIn("Markdown 推敲（件数が測れていない", line)

    def test_embed_says_nothing_to_fix(self):
        line = self._line(major_count=1, md_polish={"fired": False, "skip_reason": "embed",
                                                    "suggested": 0})
        self.assertIn("なし（--embed の回", line)
        self.assertNotIn("指摘 1 件", line)

    def test_review_and_dry_run_print_nothing(self):
        self.assertEqual(self._line("code-review:review", "--pr", "1", major_count=1), "")
        self.assertEqual(self._line("code-review:self-review", "--dry-run", major_count=1), "")

    def test_step_files_follow_this_line(self):
        """手順側が publish の行の見出し語で引く（見出し語を変えて手順だけ古いままにしない）."""
        cr = REPO / "code-review"
        for rel in ("skills/self-review/references/step-7.md", "references/md-polish-guide.md"):
            text = (cr / rel).read_text(encoding="utf-8")
            self.assertIn(f"`{self.HEAD}:`", text, rel)
            self.assertNotIn("AskUserQuestion に入れる質問", text, rel)


class SeverityThresholdPublishTest(ScriptTestBase):
    """publish が `severity_threshold` を検証する（GitHub issue #252）.

    retro の歩留まり・検出内訳の層別キーなのに、publish は検証も gap も持っていなかった。
    `below_threshold_counts` の直後に 1 段深く書いた回が理由なしに `threshold=?` 層へ落ち、
    #210 が追う opus-4-8 層では版絞り窓 9 件中 3 件がそうだった。
    """

    def _without(self, **nested) -> dict:
        p = json.loads(json.dumps(BASE_PAYLOAD))
        del p["severity_threshold"]
        for parent, value in nested.items():
            p[parent]["severity_threshold"] = value
        return p

    def test_a_value_nested_in_below_threshold_counts_is_lifted(self):
        """5 件中 4 件がこの形だった（`below_threshold_counts` の直後に書く）."""
        r = self.publish(self._without(below_threshold_counts="MAJOR"))
        self.assertEqual(r.returncode, 0, r.stderr)
        p = self.last_payload()
        self.assertEqual(p["severity_threshold"], "MAJOR")
        self.assertIn("payload:severity_threshold.nested", p["measurement_gaps"])
        self.assertNotIn("payload:severity_threshold", p["measurement_gaps"])
        self.assertIn("below_threshold_counts", r.stderr, "WARN が置き場所を言っていない")

    def test_a_value_nested_in_pre_adjust_counts_is_lifted(self):
        r = self.publish(self._without(pre_adjust_counts="MINOR"))
        self.assertEqual(r.returncode, 0, r.stderr)
        p = self.last_payload()
        self.assertEqual(p["severity_threshold"], "MINOR")
        self.assertIn("payload:severity_threshold.nested", p["measurement_gaps"])
        self.assertIn("`pre_adjust_counts` の中にあった", r.stderr, "WARN が置き場所を言っていない")

    def test_a_missing_value_raises_a_gap_but_is_published(self):
        """報告件数と違って他の分子は生きているので止めない（#203 / #208 と同じ判断）."""
        r = self.publish(self._without())
        self.assertEqual(r.returncode, 0, r.stderr)
        p = self.last_payload()
        self.assertNotIn("severity_threshold", p)
        self.assertIn("payload:severity_threshold", p["measurement_gaps"])
        # 末尾の gap 要約行にも識別子が出るので、専用 WARN の文言で測る
        self.assertIn("WARN: severity_threshold が無い", r.stderr)

    def test_an_out_of_vocabulary_value_is_fatal(self):
        """正しい値は呼び出し側（userConfig の実効値）が知っているので黙って正規化しない."""
        for bad in ("major", "HIGH", "", 3, "重大"):
            with self.subTest(bad=bad):
                p = json.loads(json.dumps(BASE_PAYLOAD))
                p["severity_threshold"] = bad
                r = self.publish(p)
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertIn("severity_threshold", r.stderr)
                # 受け取った値をそのまま見せる（`\u` エスケープにすると何を書いたか読めない）
                self.assertIn(json.dumps(bad, ensure_ascii=False), r.stderr)
                self.assertEqual(self.events(), [], "FATAL なのに publish されている")

    def test_every_contract_value_passes(self):
        for ok in ("BLOCKER", "CRITICAL", "MAJOR", "MINOR"):
            with self.subTest(ok=ok):
                r = self.publish(dict(BASE_PAYLOAD, severity_threshold=ok))
                self.assertEqual(r.returncode, 0, r.stderr)
                gaps = self.last_payload()["measurement_gaps"]
                self.assertFalse([g for g in gaps if g.startswith("payload:severity_threshold")])

    def test_nested_values_are_not_guessed(self):
        """語彙外や、2 つの親で食い違う値は昇格しない（どれが正しいか決められない）."""
        cases = {"out-of-vocabulary": {"below_threshold_counts": "major"},
                 "conflicting": {"below_threshold_counts": "MAJOR", "pre_adjust_counts": "MINOR"},
                 # 語彙外の方を捨ててから比べると 1 値に見えて昇格してしまう形
                 "conflicting-with-out-of-vocabulary": {"below_threshold_counts": "MAJOR",
                                                        "pre_adjust_counts": "minor"}}
        for name, nested in cases.items():
            with self.subTest(name):
                r = self.publish(self._without(**nested))
                self.assertEqual(r.returncode, 0, r.stderr)
                p = self.last_payload()
                self.assertNotIn("severity_threshold", p)
                self.assertIn("payload:severity_threshold", p["measurement_gaps"])

    def test_the_same_value_in_both_parents_is_lifted(self):
        r = self.publish(self._without(below_threshold_counts="MAJOR", pre_adjust_counts="MAJOR"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.last_payload()["severity_threshold"], "MAJOR")


class ThresholdSourcePublishTest(ScriptTestBase):
    """publish が報告閾値の出どころ（`severity_threshold_source`）を機械判定する（GitHub issue #277）.

    v2.140.0（#275）から doc だけの diff は既定の MAJOR が MINOR に下がるが、payload は実効値しか
    持たず、利用者が選んだ MINOR と自動の MINOR を区別できなかった。入力は triage-signals.sh が書く
    `doc_only=` の一時ファイルと、user settings の `pluginConfigs`。
    """

    def _size_file(self) -> Path:
        proc = subprocess.run(
            ["bash", "-c", '. "$1/scripts/lib/review-paths.sh"; review_paths_init ""; '
                           'review_path size', "_", str(PLUGIN)],
            cwd=self.root, capture_output=True, text=True, env=self._env())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return Path(proc.stdout.strip())

    def _settings(self, configs: dict) -> None:
        d = self.review_config / "cc-config"
        d.mkdir(exist_ok=True)
        (d / "settings.json").write_text(json.dumps({"pluginConfigs": configs}), encoding="utf-8")

    def _source(self, threshold: str, doc_only: int | None = None, plugin: str = "code-review:review",
                **payload_extra) -> str | None:
        # 既定の規則は review と self-review で違う（#297）。下の既存ケースは review の規則
        if doc_only is not None:
            self._size_file().write_text("doc_only=%d\n" % doc_only, encoding="utf-8")
        r = self.publish(dict(BASE_PAYLOAD, severity_threshold=threshold, **payload_extra), plugin)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.last_payload().get("severity_threshold_source")

    def test_a_default_run_is_default(self):
        self.assertEqual(self._source("MAJOR", doc_only=0), "default")

    def test_a_doc_only_run_lowered_to_minor_is_doc_only(self):
        self.assertEqual(self._source("MINOR", doc_only=1), "doc_only")

    def test_an_explicit_major_is_still_lowered_by_doc_only(self):
        """明示の MAJOR も「既定の MAJOR」として下げる規則（orchestration-guide `## 2`）."""
        self._settings({"code-review@m": {"options": {"review_severity_threshold": "MAJOR"}}})
        self.assertEqual(self._source("MINOR", doc_only=1), "doc_only")

    def test_an_explicit_major_on_code_is_user_config(self):
        self._settings({"code-review@m": {"options": {"review_severity_threshold": "MAJOR"}}})
        self.assertEqual(self._source("MAJOR", doc_only=0), "user_config")

    def test_a_user_minor_is_user_config_even_on_docs(self):
        """利用者が MINOR を選んだ回は doc_only でも利用者の選択（下げる規則は効いていない）."""
        self._settings({"code-review@m": {"options": {"review_severity_threshold": "MINOR"}}})
        self.assertEqual(self._source("MINOR", doc_only=1), "user_config")

    def test_a_user_critical_is_not_lowered(self):
        self._settings({"code-review@m": {"options": {"review_severity_threshold": "CRITICAL"}}})
        self.assertEqual(self._source("CRITICAL", doc_only=1), "user_config")

    def test_a_threshold_that_breaks_the_rule_is_unknown(self):
        """規則と実効値が食い違う回はどちらにも寄せない."""
        cases = {"doc_only-not-applied": ("MAJOR", 1, None),
                 "lowered-on-code": ("MINOR", 0, None),
                 "user-critical-ignored": ("MAJOR", 0, "CRITICAL")}
        for name, (threshold, doc_only, user) in cases.items():
            with self.subTest(name):
                self._settings({} if user is None else
                               {"code-review@m": {"options": {"review_severity_threshold": user}}})
                self.assertEqual(self._source(threshold, doc_only=doc_only), "unknown")

    def test_without_the_size_file_only_a_lowered_minor_is_unknown(self):
        """triage を経ていない回: MAJOR は下げていないと言えるが、MINOR は下げたかどうか分からない."""
        self.assertEqual(self._source("MAJOR"), "default")
        self.assertEqual(self._source("MINOR"), "unknown")

    def test_conflicting_marketplaces_are_not_guessed(self):
        self._settings({"code-review@a": {"options": {"review_severity_threshold": "MINOR"}},
                        "code-review@b": {"options": {"review_severity_threshold": "CRITICAL"}},
                        # 名前の前方一致で拾わない
                        "code-review-x@a": {"options": {"review_severity_threshold": "MINOR"}}})
        self.assertEqual(self._source("MAJOR", doc_only=0), "default")

    def test_other_plugins_and_entries_without_the_key_are_skipped(self):
        """別プラグインの値を拾わない / キーを持たないエントリを「値が食い違う」に数えない."""
        self._settings({"other@m": {"options": {"review_severity_threshold": "MINOR"}}})
        self.assertEqual(self._source("MINOR", doc_only=1), "doc_only")
        self._settings({"code-review@a": {"options": {}},
                        "code-review@b": {"options": {"review_severity_threshold": "MINOR"}}})
        self.assertEqual(self._source("MINOR", doc_only=1), "user_config")

    def test_an_out_of_vocabulary_user_value_is_ignored(self):
        """CC は userConfig の文字列を検証しない。`minor` を利用者の選択として採ると doc_only の回が unknown に化ける."""
        self._settings({"code-review@m": {"options": {"review_severity_threshold": "minor"}}})
        self.assertEqual(self._source("MINOR", doc_only=1), "doc_only")

    def test_a_broken_settings_file_is_ignored(self):
        d = self.review_config / "cc-config"
        d.mkdir(exist_ok=True)
        (d / "settings.json").write_text("{", encoding="utf-8")
        self.assertEqual(self._source("MINOR", doc_only=1), "doc_only")

    def test_a_caller_written_source_is_discarded(self):
        self.assertEqual(self._source("MAJOR", doc_only=0, severity_threshold_source="user_config"),
                         "default")

    def test_self_review_defaults_to_minor_on_code_diffs(self):
        """self-review は userConfig が未設定なら diff の種類を問わず MINOR が既定（#297）."""
        sr = "code-review:self-review"
        self.assertEqual(self._source("MINOR", doc_only=0, plugin=sr), "default")
        self.assertEqual(self._source("MINOR", doc_only=1, plugin=sr), "default")
        self.assertEqual(self._source("MINOR", plugin=sr), "default")
        self.assertEqual(self._source("MAJOR", doc_only=0, plugin=sr), "unknown", "既定を適用し損ねた回")

    def test_self_review_respects_an_explicit_user_value(self):
        """self-review でも userConfig を明示すればその値（MAJOR の明示も下げない）."""
        sr = "code-review:self-review"
        self._settings({"code-review@m": {"options": {"review_severity_threshold": "MAJOR"}}})
        self.assertEqual(self._source("MAJOR", doc_only=0, plugin=sr), "user_config")
        self.assertEqual(self._source("MINOR", doc_only=0, plugin=sr), "unknown")

    def test_no_source_without_a_threshold(self):
        p = json.loads(json.dumps(BASE_PAYLOAD))
        del p["severity_threshold"]
        p["severity_threshold_source"] = "default"
        self.assertEqual(self.publish(p).returncode, 0)
        self.assertNotIn("severity_threshold_source", self.last_payload())


class BodyBoundPublishTest(ScriptTestBase):
    """付録と報告件数が「本文を書いた指摘の数」を超えた回に gap を立てる（GitHub issue #248）.

    `BASE_PAYLOAD` は pre MAJOR 1・below 0・報告 MAJOR 1 なので、本文を書いたのは 1 件で
    付録の上限は 0。**WARN も fail-fast もしない**（既存データで 86 回中 39 回が該当する）。
    """

    def _payload(self, listed: int, **extra) -> dict:
        p = json.loads(json.dumps(BASE_PAYLOAD))
        p["appendix"] = {"listed": listed, "recommended": 0}
        p.update(extra)
        return p

    def _gaps(self, payload: dict) -> list[str]:
        r = self.publish(payload)
        self.assertEqual(r.returncode, 0, r.stderr)
        # 汎用の「計測マーカーの欠測」WARN にも載せない（欠測ではなく契約違反 / 鳴りっぱなしになる）
        self.assertNotIn("exceeds-body", r.stderr, "WARN を出さない契約")
        return self.last_payload()["measurement_gaps"]

    def test_exactly_at_the_bound_is_not_flagged(self):
        self.assertNotIn("payload:appendix.exceeds-body", self._gaps(self._payload(0)))

    def test_one_past_the_bound_is_flagged(self):
        self.assertIn("payload:appendix.exceeds-body", self._gaps(self._payload(1)))

    def test_findings_added_do_not_raise_the_bound(self):
        """skeptic / meta の指摘は手順 1 より前に統合され `pre_adjust_counts` に入っている.

        上限に足すと二重計上で緩み、違反を見逃す（既存データで 4 回）。
        """
        for layer in ("recall_skeptic", "meta_reviewer"):
            with self.subTest(layer=layer):
                p = self._payload(1)
                p[layer] = dict(p[layer], fired=True, findings_added=1)
                if layer == "recall_skeptic":
                    p[layer].update(skip_reason=None, launch="rider", findings_overlap=0)
                else:
                    p[layer].update(skip_reason=None)
                self.assertIn("payload:appendix.exceeds-body", self._gaps(p))

    def test_rows_missing_an_input_are_not_judged(self):
        """`below_threshold_counts` が無い回は本文を書いた数が決まらない."""
        p = self._payload(5)
        del p["below_threshold_counts"]
        self.assertNotIn("payload:appendix.exceeds-body", self._gaps(p))

    def test_reported_counts_over_the_bound_raise_their_own_gap(self):
        """兄弟ケース（09-24T01:31 の型）: 報告件数が本文を書いた数を超える."""
        p = self._payload(0, major_count=2)
        p["findings_class"] = {"lint": 0, "test": 0, "judgement": 2}
        gaps = self._gaps(p)
        self.assertIn("payload:report_counts.exceeds-body", gaps)
        p = self._payload(0)
        self.assertNotIn("payload:report_counts.exceeds-body", self._gaps(p))


class ReportTemplatePublishTest(TranscriptFixture):
    """publish が Step 6 の定型レポートを出したかを transcript で見る（GitHub issue #250）.

    定型の省略は payload に載らないので、publish は通るのに正常な回と区別がつかなかった
    （v2.125.0 以降の self-review 26 件中 6 件）。**判定は publish 本体で行う** — PreToolUse の
    時点では実行中のメッセージ（直前の本文と publish の呼び出し）がまだ transcript に書き出されて
    いない（実測: tool の開始から約 0.06 秒後）。publish は session id で transcript を確定できる（#246）。
    """

    TEMPLATE = ("**総合判定**: Approve\n**指摘件数**: BLOCKER 0 件 / CRITICAL 0 件 / "
                "MAJOR 1 件 / MINOR 0 件\n")
    START = 'bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" start'
    PUBLISH = ('bash "${CLAUDE_PLUGIN_ROOT}/scripts/publish-review-event.sh" '
               '--plugin code-review:self-review --payload \'{}\'')

    def setUp(self) -> None:
        super().setUp()
        self._n = 0
        self._lines: list[str] = []

    def _assistant(self, *blocks: dict, msg: str | None = None, age: int = 0) -> None:
        """1 メッセージを content ブロックごとに別行へ分けて書く（実 transcript の形）.

        時刻は今に寄せる（publish は 5 分より古い呼び出しを今回の publish と見なさない）。
        `age` 秒だけ過去にずらせる。compact JSON で書く（実 transcript の形）
        """
        self._n += 1
        mid = msg or "msg-%d" % self._n
        ts = (datetime.now(timezone.utc) - timedelta(seconds=age)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        for b in blocks:
            self._lines.append(json.dumps({
                "type": "assistant", "timestamp": ts,
                "message": {"id": mid, "model": "claude-opus-5",
                            "usage": {"output_tokens": 1}, "content": [b]}},
                ensure_ascii=False, separators=(",", ":")))

    def text(self, body: str, msg: str | None = None, age: int = 0) -> None:
        self._assistant({"type": "text", "text": body}, msg=msg, age=age)

    def bash(self, command: str, msg: str | None = None, age: int = 0) -> None:
        self._assistant({"type": "tool_use", "id": "tu-%d" % len(self._lines), "name": "Bash",
                         "input": {"command": command}}, msg=msg, age=age)

    def tool_result(self, body: str) -> None:
        self._lines.append(json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "x", "content": body}]}}))

    def _publish(self, env: dict | None = None):
        d = self.home / ".claude" / "projects" / self.slug()
        d.mkdir(parents=True, exist_ok=True)
        (d / "s1.jsonl").write_text("\n".join(self._lines) + "\n", encoding="utf-8")
        env = env or self.env_home()
        env["REVIEW_TEMPLATE_WAIT_SEC"] = "0.3"
        r = self.publish(env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r, self.last_payload()["measurement_gaps"]

    def test_a_template_before_publish_is_silent(self):
        self.bash(self.START)
        self.text("レビューします")
        self.text(self.TEMPLATE)
        self.bash(self.PUBLISH)
        r, gaps = self._publish()
        self.assertNotIn("report-template", gaps)
        self.assertNotIn("レポート出力の定型", r.stderr)
        self.assertEqual(self.last_payload()["report_template"], "present")

    def test_a_missing_template_raises_the_gap_and_warns(self):
        """軽量フローの型: 「指摘 0 件で完了」の 1 文だけで publish した."""
        self.bash(self.START)
        self.text("Step 3 セルフレビュー: 済。指摘 0 件で Approve")
        self.bash(self.PUBLISH)
        r, gaps = self._publish()
        self.assertIn("report-template", gaps)
        self.assertIn("レポート出力の定型", r.stderr)
        self.assertIn("#250", r.stderr)
        self.assertEqual(self.last_payload()["report_template"], "absent")

    def test_the_template_in_the_same_message_as_publish_counts(self):
        """本文と publish の呼び出しが同じメッセージ（mark t2 と連結した 29 件中 9 件の型）."""
        self.bash(self.START)
        self.text(self.TEMPLATE, msg="m-last")
        self.bash("bash review-timing.sh mark t2 && " + self.PUBLISH, msg="m-last")
        _, gaps = self._publish()
        self.assertNotIn("report-template", gaps)

    def test_a_template_after_publish_does_not_count(self):
        """順序違い（publish の後に定型）も「レポート → t2 → publish」の契約に反する."""
        self.bash(self.START)
        self.bash(self.PUBLISH)
        self.text(self.TEMPLATE)
        _, gaps = self._publish()
        self.assertIn("report-template", gaps)

    def test_the_template_read_from_skill_md_does_not_count(self):
        """SKILL.md を Read した tool_result の中のテンプレートは、出したことにならない."""
        self.bash(self.START)
        self.tool_result("**指摘件数**: BLOCKER N 件 / CRITICAL N 件 / MAJOR N 件 / MINOR N 件")
        self.bash(self.PUBLISH)
        _, gaps = self._publish()
        self.assertIn("report-template", gaps)

    def test_only_the_last_review_is_judged(self):
        """前のレビューで出した定型を、次のレビューの分として数えない."""
        self.bash(self.START)
        self.text(self.TEMPLATE)
        self.bash(self.PUBLISH)
        self.bash(self.START)
        self.text("済")
        self.bash(self.PUBLISH)
        _, gaps = self._publish()
        self.assertIn("report-template", gaps)

    #: publish から起動される python に読ませ、`report_template.py` が `time.sleep` に入ったら記録して
    #: その場で終わらせる（待つ実装でも実時間を使わずに終わる）。他のスクリプトの sleep は素通しする:
    #: `subprocess.run(timeout=)` も子の終了が遅いと内部で `time.sleep` を呼ぶ（machine_label.py の
    #: `hostname`。CPU を混ませると 150 回中 18 回入った）
    SLEEP_RECORDER = """import os, sys, time


_sleep = time.sleep


def _record(seconds):
    if os.path.basename(sys.argv[0]) != "report_template.py":
        return _sleep(seconds)
    with open(os.environ["SLEEP_LOG"], "a", encoding="utf-8") as f:
        f.write("wait\\n")
    sys.exit(1)


time.sleep = _record
"""

    def _publish_recording_sleeps(self) -> list[str]:
        """publish を 1 回通し、定型の判定が待ちに入った記録を返す（待たなければ空）."""
        d = self.home / ".claude" / "projects" / self.slug()
        d.mkdir(parents=True, exist_ok=True)
        (d / "s1.jsonl").write_text("\n".join(self._lines) + "\n", encoding="utf-8")
        hook = self.home / "sleep-recorder"
        hook.mkdir(exist_ok=True)
        (hook / "sitecustomize.py").write_text(self.SLEEP_RECORDER, encoding="utf-8")
        log = self.home / "sleep.log"
        log.write_text("", encoding="utf-8")
        env = self.env_home()
        # 待ちの上限は `run_script` の timeout（60 秒）より長くする。機械が遅くて待つ前に上限を過ぎる
        # ことが無く、`time.sleep` を使わない待ち方に変わっても timeout で落ちる
        env.update(PYTHONPATH=str(hook), SLEEP_LOG=str(log), REVIEW_TEMPLATE_WAIT_SEC="300")
        r = self.publish(env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return log.read_text(encoding="utf-8").splitlines()

    def test_no_start_in_the_transcript_is_not_judged_and_does_not_wait(self):
        """計測の起点が無い回は判定しない。**待たない**（start は前の呼び出しなので書き出されてこない）.

        経過時間では見分けない。機械が遅い回に、待っていないのに上限を超えて落ちた（macOS の CI で 6.5 秒）。
        """
        self.bash(self.START)
        self.text("済")
        self.assertEqual(self._publish_recording_sleeps(), ["wait"],
                         "前提: 起点があって publish がまだ無い回は待ちに入り、それを記録できる")
        self._lines.clear()
        self.text("済")
        self.bash(self.PUBLISH)
        self.assertEqual(self._publish_recording_sleeps(), [], "起点が無いのに待っている")
        self.assertEqual(len(self.events()), 2)
        self.assertNotIn("report-template", self.last_payload()["measurement_gaps"])
        self.assertIsNone(self.last_payload()["report_template"])

    def test_a_publish_not_yet_in_the_transcript_is_not_judged(self):
        """publish の呼び出しが書き出されないまま待ちが切れた回は判定しない（誤って鳴らさない）."""
        self.bash(self.START)
        self.text("済")
        r, gaps = self._publish()
        self.assertNotIn("report-template", gaps)
        self.assertNotIn("レポート出力の定型", r.stderr)

    def test_an_old_pair_in_the_parent_transcript_is_not_reused(self):
        """subagent から publish すると親の main transcript が引かれる。古い組の判定を流用しない."""
        self.bash(self.START, age=3600)
        self.text("済", age=3600)
        self.bash(self.PUBLISH, age=3600)
        _, gaps = self._publish()
        self.assertNotIn("report-template", gaps)
        self.assertIsNone(self.last_payload()["report_template"])

    def test_an_unresolved_session_is_not_judged(self):
        self.bash(self.START)
        self.text("済")
        self.bash(self.PUBLISH)
        env = self.env_home()
        del env["CLAUDE_CODE_SESSION_ID"]
        _, gaps = self._publish(env=env)
        self.assertNotIn("report-template", gaps)
        self.assertIn("session-unresolved", gaps)


class AppendixCountTest(ScriptTestBase):
    """🔁 付録の件数を payload に載せる（GitHub issue #168）.

    **付録に列挙しただけでは「報告 0 件の回」と「価値 0 の回」が payload 上で同じ形になる。**
    実測（PR 398 / 21 体 / 62 分）は severity 4 バケツすべて 0 だが付録に 18 件が並び、
    うち 4 件は人間に推され 1 件はテストの穴が実証済みだった。集計側がこれを「報告 0 件」と
    読むと、体数キャップ・effort profile・閾値のどの打ち手も分子が欠けたまま過小評価に倒れる。
    """

    def test_the_counts_are_carried_with_a_schema_marker(self):
        self.publish(dict(BASE_PAYLOAD, appendix={"listed": 18, "recommended": 4}))
        a = self.last_payload()["appendix"]
        self.assertEqual((a["listed"], a["recommended"]), (18, 4))
        self.assertEqual(a["schema"], 1, "版マーカーが注入されていない")

    def test_a_recommendation_cannot_exceed_the_listing(self):
        """**構造の不変条件**（`※ 推奨:` は付録に並べた行に付けるマーカー）.

        この値は LLM の自己申告で機械計測へ寄せる経路が無い。検証できるのはここだけ。
        """
        r = self.publish(dict(BASE_PAYLOAD, appendix={"listed": 2, "recommended": 3}))
        self.assertNotEqual(r.returncode, 0, "listed を超える recommended が通っている")
        self.assertIn("recommended", r.stderr)

    def test_zero_counts_are_not_omittable(self):
        """0 件でもキーを省かせない（「推した指摘が無かった」と「数えなかった」を潰さない）."""
        r = self.publish(dict(BASE_PAYLOAD, appendix={"listed": 0}))
        self.assertNotEqual(r.returncode, 0, "recommended の欠落が通っている")

    def test_zero_counts_are_accepted(self):
        """**通る側の境界**（`< 0` → `<= 0` の変異を殺す）.

        `{0,0}` は「付録に 1 件も出なかった回」＝最も頻度の高い入力。ここで fail-fast
        すると `review:completed` が丸ごと欠測し、#168 で足した計測が消える。
        """
        r = self.publish(dict(BASE_PAYLOAD, appendix={"listed": 0, "recommended": 0}))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.last_payload()["appendix"],
                         {"listed": 0, "recommended": 0, "schema": 1})

    def test_all_listed_items_may_be_recommended(self):
        """**等号は通る**（`> listed` → `>= listed` の変異を殺す）.

        全件を推す回は正当（`AppendixRetroTest` の推奨率 100% ケースがその形）。
        """
        r = self.publish(dict(BASE_PAYLOAD, appendix={"listed": 5, "recommended": 5}))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_non_object_appendix_is_rejected(self):
        """非 dict は fail-fast（既存 3 フィールドと同じ形 / セルフレビュー指摘）.

        素通しすると値が payload に残ったまま `payload:appendix` gap ＝「フィールドごと
        落ちた回」に化け、#168 が消そうとした潰れを型の穴から再生産する。
        """
        for bad in (18, "18", [18, 4]):
            with self.subTest(bad=bad):
                r = self.publish(dict(BASE_PAYLOAD, appendix=bad))
                self.assertNotEqual(r.returncode, 0, "非 dict の appendix が通っている")
                self.assertIn("appendix", r.stderr)

    def test_a_boolean_is_not_accepted_as_a_count(self):
        """`True` は `int` の派生なので素の isinstance を素通りする.

        件数フィールド全般で明示的に弾いている（`check_demote_types` と同じ理由）。
        通すと `recommended: True` が 1 件として集計に混ざる。
        """
        r = self.publish(dict(BASE_PAYLOAD, appendix={"listed": True, "recommended": 0}))
        self.assertNotEqual(r.returncode, 0, "bool が件数として通っている")
        self.assertIn("listed", r.stderr)

    def test_a_non_integer_is_rejected_without_crashing(self):
        """非整数は比較の前に弾く（**比較まで進むと TypeError で落ちる**）."""
        r = self.publish(dict(BASE_PAYLOAD, appendix={"listed": "18", "recommended": 4}))
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("Traceback", r.stderr, "型エラーで落ちている（弾いていない）")

    def test_a_negative_count_is_rejected(self):
        r = self.publish(dict(BASE_PAYLOAD, appendix={"listed": 3, "recommended": -1}))
        self.assertNotEqual(r.returncode, 0)

    def test_a_missing_appendix_is_visible(self):
        """フィールドごと落ちた回を可視化する（層のオブジェクトと同じ扱い）."""
        self.publish(BASE_PAYLOAD)
        p = self.last_payload()
        self.assertNotIn("appendix", p, "空のオブジェクトを捏造している")
        self.assertIn("payload:appendix", p["measurement_gaps"])


class ReviewedTreePublishTest(ScriptTestBase):
    """publish が `reviewed_tree` を triage-signals.sh の size ファイルから載せる（GitHub issue #429）.

    self-review の回だけ・40 か 64 桁の小文字の 16 進だけ。呼び出し側が書いた値は捨て、無い回に gap を立てない。
    """

    TREE = "0123456789abcdef0123456789abcdef01234567"

    def _tree(self, size_text: str | None, plugin: str = "code-review:self-review", **payload_extra):
        size = subprocess.run(
            ["bash", "-c", '. "$1/scripts/lib/review-paths.sh"; review_paths_init ""; '
                           'review_path size', "_", str(PLUGIN)],
            cwd=self.root, capture_output=True, text=True, env=self._env())
        self.assertEqual(size.returncode, 0, size.stderr)
        if size_text is not None:
            Path(size.stdout.strip()).write_text(size_text, encoding="utf-8")
        r = self.publish(dict(BASE_PAYLOAD, **payload_extra), plugin)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.last_payload()

    def test_self_review_carries_the_tree(self):
        for tree in (self.TREE, "a" * 64):
            with self.subTest(tree=tree):
                got = self._tree("doc_only=0\nreviewed_tree=%s\nscope_mode=full\n" % tree)
                self.assertEqual(got.get("reviewed_tree"), tree)

    def test_pr_review_does_not_carry_the_tree(self):
        got = self._tree("reviewed_tree=%s\nscope_mode=full\n" % self.TREE, plugin="code-review:review")
        self.assertNotIn("reviewed_tree", got)

    def test_values_outside_the_vocabulary_are_dropped(self):
        for tree in (self.TREE.upper(), self.TREE[:39], self.TREE + "0", "a" * 65, "-" + self.TREE[1:]):
            with self.subTest(tree=tree):
                self.assertNotIn("reviewed_tree", self._tree("reviewed_tree=%s\n" % tree))

    def test_caller_value_is_discarded_and_no_gap_is_raised(self):
        for text in (None, "doc_only=0\n"):
            with self.subTest(text=text):
                got = self._tree(text, reviewed_tree=self.TREE)
                self.assertNotIn("reviewed_tree", got)
                self.assertFalse([g for g in got.get("measurement_gaps") or [] if "reviewed_tree" in g])


class SelfReviewRecordTest(ScriptTestBase):
    """publish が self-review の回だけ、作業ツリーの git dir に帯の記録を書く（GitHub issue #574）.

    code-review の mod（review-state）はこの記録の tree と今の作業ツリーを比べて「今の変更まで見ている / 後で変更がある」を出す。
    記録を誤ると帯が嘘をつく（別ブランチ・PR レビュー・dry-run の回を「済み」と出す）ので、書かない側を厚く見る。
    """

    TREE = ReviewedTreePublishTest.TREE
    _tree = ReviewedTreePublishTest._tree

    def record_path(self) -> Path:
        gd = subprocess.run(["git", "rev-parse", "--absolute-git-dir"], cwd=self.root, capture_output=True,
                            text=True, env=self._env()).stdout.strip()
        return Path(gd) / "claude-self-review.json"

    def git_out(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True,
                              env=self._env(), check=True).stdout.strip()

    def test_self_review_writes_branch_head_tree_and_scope(self):
        subprocess.run(["git", "checkout", "-qb", "feat/x"], cwd=self.root, check=True, env=self._env())
        for size, scope in (("reviewed_tree=%s\nreviewed_scope=index\n", "index"),
                            ("reviewed_tree=%s\n", "tracked")):
            with self.subTest(scope=scope):
                self._tree(size % self.TREE)
                data = json.loads(self.record_path().read_text(encoding="utf-8"))
                self.assertEqual(
                    {k: data[k] for k in ("schema", "branch", "head", "reviewed_tree", "scope")},
                    {"schema": 1, "branch": "feat/x", "head": self.git_out("rev-parse", "HEAD"),
                     "reviewed_tree": self.TREE, "scope": scope})
                self.assertRegex(data["reviewed_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_counts_runs_per_branch(self):
        """帯に出す回数（GitHub issue #685）。ブランチを行き来しても数え直さず、20 本を超えたら古いものから捨てる."""
        size = "reviewed_tree=%s\n" % self.TREE

        def run_on(branch: str) -> dict:
            subprocess.run(["git", "checkout", "-qB", branch], cwd=self.root, check=True, env=self._env())
            self._tree(size)
            return json.loads(self.record_path().read_text(encoding="utf-8"))["runs"]

        self.assertEqual(run_on("feat/x"), {"feat/x": 1})
        self.assertEqual(run_on("feat/y"), {"feat/x": 1, "feat/y": 1})
        self.assertEqual(run_on("feat/x"), {"feat/x": 2, "feat/y": 1})
        many = {f"b{i}": 1 for i in range(20)}
        for name, old, want in (
                ("回数を持たない古い記録は 1 回と数える", {"schema": 1, "branch": "feat/x"}, {"feat/x": 2}),
                ("別のブランチの古い記録", {"schema": 1, "branch": "feat/y"}, {"feat/y": 1, "feat/x": 1}),
                ("上限", {"runs": many}, {**{f"b{i}": 1 for i in range(1, 20)}, "feat/x": 1}),
                ("読めない値", {"runs": {"feat/x": "3", "a": True, "b": 0}}, {"feat/x": 1}),
                ("形が違う", {"runs": [1]}, {"feat/x": 1}),
                ("壊れた記録", None, {"feat/x": 1})):
            with self.subTest(name):
                self.record_path().write_text("{x" if old is None else json.dumps(old), encoding="utf-8")
                self.assertEqual(run_on("feat/x"), want)

    def test_failed_publish_is_not_counted(self):
        """publish に失敗した回は同じ引数で publish し直すので、数えると 1 回の self-review が ×2 になる."""
        subprocess.run(["git", "checkout", "-qB", "feat/x"], cwd=self.root, check=True, env=self._env())
        size = "reviewed_tree=%s\n" % self.TREE
        self._tree(size)
        log = self.root / ".claude" / "events.jsonl"
        log.unlink()
        log.mkdir()
        record = self.record_path()
        record.write_text(json.dumps(dict(json.loads(record.read_text(encoding="utf-8")), reviewed_tree="b" * 40)))
        with self.assertRaises(AssertionError):  # _tree は最後に events.jsonl を読む。書けていないので落ちる
            self._tree(size)
        data = json.loads(record.read_text(encoding="utf-8"))
        self.assertEqual((data["runs"], data["reviewed_tree"]), ({"feat/x": 1}, self.TREE), "記録は書くが、回数は足さない")
        log.rmdir()
        self._tree(size)
        self.assertEqual(json.loads(record.read_text(encoding="utf-8"))["runs"], {"feat/x": 2})

    def test_no_record_for_pr_review_or_without_a_tree(self):
        for text, plugin in (("reviewed_tree=%s\n" % self.TREE, "code-review:review"),
                             ("doc_only=0\n", "code-review:self-review"),
                             ("reviewed_tree=%s\n" % self.TREE.upper(), "code-review:self-review")):
            with self.subTest(plugin=plugin, text=text):
                self._tree(text, plugin=plugin)
                self.assertFalse(self.record_path().exists())

    def test_dry_run_writes_no_record(self):
        size = subprocess.run(
            ["bash", "-c", '. "$1/scripts/lib/review-paths.sh"; review_paths_init ""; review_path size', "_",
             str(PLUGIN)], cwd=self.root, capture_output=True, text=True, env=self._env())
        Path(size.stdout.strip()).write_text("reviewed_tree=%s\n" % self.TREE, encoding="utf-8")
        r = self.publish(BASE_PAYLOAD, "code-review:self-review", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.record_path().exists())


class ReviewScopePublishTest(ScriptTestBase):
    """publish が範囲（`review_scope`）を triage-signals.sh の size ファイルから作る（GitHub issue #313）.

    mode はファイルの有無ではなく `scope_mode=` の行で持つ。書くのは triage-signals.sh だけで、呼び出し側が
    書いた値は捨てる。
    """

    def _size_file(self) -> Path:
        proc = subprocess.run(
            ["bash", "-c", '. "$1/scripts/lib/review-paths.sh"; review_paths_init ""; '
                           'review_path size', "_", str(PLUGIN)],
            cwd=self.root, capture_output=True, text=True, env=self._env())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return Path(proc.stdout.strip())

    def _scope(self, size_text: str | None, **payload_extra):
        if size_text is not None:
            self._size_file().write_text(size_text, encoding="utf-8")
        r = self.publish(dict(BASE_PAYLOAD, **payload_extra))
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.last_payload().get("review_scope")

    def test_a_delta_run_does_not_derive_no_surface(self):
        # delta の回は surface を問わず skeptic を起動するので、起動しなかった理由は no-surface ではない（#638）
        p = {k: (dict(v) if isinstance(v, dict) else v) for k, v in BASE_PAYLOAD.items()}
        p["recall_skeptic"] = {"fired": False, "surface": False, "skip_reason": None}
        self._size_file().write_text("doc_only=0\nscope_mode=delta\ndelta_lines=3\ndelta_size_tier=small\n",
                                     encoding="utf-8")
        self.assertEqual(self.publish(p).returncode, 0)
        got = self.last_payload()
        self.assertIsNone(got["recall_skeptic"]["skip_reason"])
        self.assertIn("payload:recall_skeptic.skip_reason", got["measurement_gaps"])

    def test_a_delta_run_carries_its_size(self):
        got = self._scope("doc_only=0\nscope_mode=delta\ndelta_lines=12\ndelta_size_tier=small\n")
        self.assertEqual(got, {"schema": 1, "mode": "delta", "delta_lines": 12, "delta_size_tier": "small"})

    def test_a_full_run_carries_only_the_mode(self):
        """full の回に delta の行が混ざっていても載せない（delta の値は delta の回だけ）."""
        got = self._scope("doc_only=0\nscope_mode=full\ndelta_lines=12\ndelta_size_tier=small\n")
        self.assertEqual(got, {"schema": 1, "mode": "full"})

    def test_no_scope_line_means_no_review_scope(self):
        """行が無い回（旧版の triage・triage を経ていない回）は載せない。gap も立てない."""
        for text in ("doc_only=0\n", None, "doc_only=0\nscope_mode=partial\n"):
            with self.subTest(text=text):
                self.assertIsNone(self._scope(text))
                self.assertNotIn("payload:review_scope", self.last_payload().get("measurement_gaps") or [])

    def test_values_outside_the_vocabulary_are_dropped(self):
        for lines, tier in (("abc", "small"), ("１２", "small"), ("-1", "small"), ("12", "huge")):
            with self.subTest(lines=lines, tier=tier):
                got = self._scope("scope_mode=delta\ndelta_lines=%s\ndelta_size_tier=%s\n" % (lines, tier))
                self.assertEqual(got.get("mode"), "delta")
                self.assertEqual("delta_lines" in got, lines == "12")
                self.assertEqual("delta_size_tier" in got, tier == "small")

    def test_a_review_scope_written_by_the_caller_is_discarded(self):
        claimed = {"schema": 1, "mode": "delta", "delta_lines": 3}
        self.assertIsNone(self._scope(None, review_scope=claimed))
        self.assertEqual(self._scope("scope_mode=full\n", review_scope=claimed), {"schema": 1, "mode": "full"})

    def test_triage_then_publish_end_to_end(self):
        """triage-signals.sh の `--since-tree` の回は delta、続けて付けない回は full（前の回の値を引きずらない）."""
        with open(self.root / ".git" / "info" / "exclude", "a", encoding="utf-8") as f:
            f.write("tmp/\n")
        (self.root / "a.ts").write_text("x\n", encoding="utf-8")
        env = self._env()
        idx_env = self._env(GIT_INDEX_FILE=str(self.review_config / "snap-index"))
        subprocess.run(["git", "add", "-A"], cwd=self.root, env=idx_env, check=True, capture_output=True)
        tree = subprocess.run(["git", "write-tree"], cwd=self.root, env=idx_env, check=True, capture_output=True,
                              text=True).stdout.strip()
        (self.root / "a.ts").write_text("y\nz\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=self.root, env=env, check=True, capture_output=True)
        triage = PLUGIN / "scripts" / "triage-signals.sh"
        for args, want in ((("--since-tree", tree), "delta"), ((), "full")):
            with self.subTest(want=want):
                r = subprocess.run(["bash", str(triage), "--base", "HEAD", *args], cwd=self.root, env=env,
                                   capture_output=True, text=True, timeout=60)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self._scope(None)["mode"], want)


class ReviewKindsPublishTest(ScriptTestBase):
    """publish が review の種類（`review_kinds`）を triage-signals.sh の size ファイルから載せる（GitHub issue #676）.

    書くのは triage-signals.sh だけで、呼び出し側が書いた値は捨てる。review と self-review の両方に載る。
    """

    _size_file = ReviewScopePublishTest._size_file
    REVIEW = dict(BASE_PAYLOAD, review_mode="default")

    def _kinds(self, size_text: str | None, plugin: str = "code-review:self-review", **payload_extra):
        if size_text is not None:
            self._size_file().write_text(size_text, encoding="utf-8")
        base = self.REVIEW if plugin.endswith(":review") else BASE_PAYLOAD
        r = self.publish(dict(base, **payload_extra), plugin)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.last_payload()

    def test_both_skills_carry_the_kinds(self):
        for plugin in ("code-review:self-review", "code-review:review"):
            with self.subTest(plugin=plugin):
                got = self._kinds("doc_only=0\nreview_kinds=implementation,document\nscope_mode=full\n", plugin)
                self.assertEqual(got["review_kinds"], ["implementation", "document"])

    def test_an_empty_value_is_an_empty_list(self):
        """diff のファイルがすべて生成物・vendor の回."""
        self.assertEqual(self._kinds("doc_only=0\nreview_kinds=\nscope_mode=full\n")["review_kinds"], [])

    def test_order_and_duplicates_are_normalized(self):
        for value, want in (("document,implementation,document", ["implementation", "document"]),
                            ("document,instruction,implementation", ["implementation", "instruction", "document"]),
                            ("instruction", ["instruction"])):
            with self.subTest(value=value):
                self.assertEqual(self._kinds("review_kinds=%s\n" % value)["review_kinds"], want)

    def test_no_line_means_no_kinds_and_no_gap(self):
        """行が無い回（旧版の triage・triage を経ていない回・numstat を取れなかった回）."""
        for text in (None, "doc_only=0\nscope_mode=full\n"):
            with self.subTest(text=text):
                got = self._kinds(text)
                self.assertNotIn("review_kinds", got)
                self.assertFalse([g for g in got.get("measurement_gaps") or [] if "review_kinds" in g])

    def test_kinds_written_by_the_caller_are_discarded(self):
        self.assertNotIn("review_kinds", self._kinds(None, review_kinds=["document"]))
        self.assertEqual(self._kinds("review_kinds=implementation\n", review_kinds=["document"])["review_kinds"],
                         ["implementation"])

    def test_a_value_outside_the_vocabulary_stops_the_publish(self):
        for plugin in ("code-review:self-review", "code-review:review"):
            for value in ("code", "Implementation", "implementation,", ",document", "implementation, document",
                          "implementation;document", "実装"):
                with self.subTest(plugin=plugin, value=value):
                    self._size_file().write_text("doc_only=0\nreview_kinds=%s\n" % value, encoding="utf-8")
                    base = self.REVIEW if plugin.endswith(":review") else BASE_PAYLOAD
                    r = self.publish(base, plugin)
                    self.assertNotEqual(r.returncode, 0)
                    self.assertIn("review_kinds が語彙の外: %s" % json.dumps(value, ensure_ascii=False), r.stderr)
                    self.assertNotIn("Traceback", r.stderr)
                    self.assertEqual(self.events(), [])

    def test_the_vocabulary_matches_the_triage_guide_and_the_triage_script(self):
        """publish の `REVIEW_KINDS`・triage-signals.sh の `with_kinds`・triage-guide.md `## 2.6` の表の語彙は同じ.

        期待値は triage-guide の表から独立に組む（publish の定数から作ると壊れていても通る）。
        """
        guide = (PLUGIN / "references" / "triage-guide.md").read_text(encoding="utf-8")
        table = guide.split("## 2.6.", 1)[1].split("\n## ", 1)[0]
        kinds = set(re.findall(r"^\|[^|]*\|[^|]*\| `([a-z]+)` \|$", table, re.M))
        self.assertEqual(len(kinds), 3, "表を読めていない")
        src = (PLUGIN / "scripts" / "publish-review-event.sh").read_text(encoding="utf-8")
        m = re.search(r"^REVIEW_KINDS = \(([^)]*)\)$", src, re.M)
        self.assertIsNotNone(m, "REVIEW_KINDS の定義が見つからない")
        self.assertEqual(re.findall(r'"([^"]+)"', m.group(1)), ["implementation", "instruction", "document"])
        self.assertEqual(set(re.findall(r'"([^"]+)"', m.group(1))), kinds)
        triage = (PLUGIN / "scripts" / "triage-signals.sh").read_text(encoding="utf-8")
        body = triage.split("with_kinds() {", 1)[1].split("\n}\n", 1)[0]
        self.assertEqual(set(re.findall(r'k = "([a-z]+)"', body)), kinds)

    def test_triage_then_publish_end_to_end(self):
        with open(self.root / ".git" / "info" / "exclude", "a", encoding="utf-8") as f:
            f.write("tmp/\n")
        for rel in ("src/a.ts", "plug/skills/x/SKILL.md", "docs/d.md", "dist/b.js"):
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x\n", encoding="utf-8")
        env = self._env()
        subprocess.run(["git", "add", "-A"], cwd=self.root, env=env, check=True, capture_output=True)
        r = subprocess.run(["bash", str(PLUGIN / "scripts" / "triage-signals.sh"), "--base", "HEAD"],
                           cwd=self.root, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self._kinds(None)["review_kinds"], ["implementation", "instruction", "document"])


class PlanGapPublishTest(ScriptTestBase):
    """plan を呼ぶはずの回に plan ファイルが無ければ `plan` gap を立てる（GitHub issue #387）.

    呼ぶはずの回は self-review が「delta が空でない回」、review が default-mode の回（payload の
    `review_mode`）。判定できない回（size ファイルに `scope_mode=` が無い / delta の回に `delta_files=` が
    無い / review で `review_mode` が無い）は立てない。publish は止めない。
    """

    def _path(self, kind: str) -> Path:
        proc = subprocess.run(
            ["bash", "-c", '. "$1/scripts/lib/review-paths.sh"; review_paths_init ""; '
                           'review_path "$2"', "_", str(PLUGIN), kind],
            cwd=self.root, capture_output=True, text=True, env=self._env())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return Path(proc.stdout.strip())

    def _gaps(self, size_text: str | None, plan: bool, plugin: str = "code-review:self-review",
              **payload_extra) -> list:
        if size_text is not None:
            self._path("size").write_text(size_text, encoding="utf-8")
        if plan:
            self._path("plan").write_text("{}", encoding="utf-8")
        r = self.publish(dict(BASE_PAYLOAD, **payload_extra), plugin)
        self.assertEqual(r.returncode, 0, r.stderr)
        return self.last_payload()["measurement_gaps"]

    def test_self_review_without_a_plan_is_a_gap(self):
        for size in ("doc_only=0\nscope_mode=full\n",
                     "doc_only=0\nscope_mode=delta\ndelta_files=1\ndelta_lines=0\ndelta_size_tier=small\n"):
            with self.subTest(size=size):
                self.assertIn("plan", self._gaps(size, plan=False))

    def test_self_review_with_a_plan_is_not_a_gap(self):
        self.assertNotIn("plan", self._gaps("doc_only=0\nscope_mode=full\n", plan=True))

    def test_self_review_runs_that_skip_the_plan_or_cannot_be_judged_stay_silent(self):
        """delta が空の回は構成を plan で決めないので、呼ぶはずの回に数えない（#535）。旧版の size ファイル（行が無い）は判定しない."""
        for size in ("doc_only=0\nscope_mode=delta\ndelta_files=0\ndelta_lines=0\ndelta_size_tier=small\n",
                     "doc_only=0\nscope_mode=delta\ndelta_lines=3\ndelta_size_tier=small\n",
                     "doc_only=0\nscope_mode=delta\ndelta_files=x\n",
                     "doc_only=0\n", None):
            with self.subTest(size=size):
                self.assertNotIn("plan", self._gaps(size, plan=False))

    def test_review_without_a_plan_is_a_gap_only_in_default_mode(self):
        size = "doc_only=0\nscope_mode=full\n"
        self.assertIn("plan", self._gaps(size, False, "code-review:review", review_mode="default"))
        self.assertNotIn("plan", self._gaps(size, True, "code-review:review", review_mode="default"))
        for mode in ("emergency", "doc-review", "dba", "supply-chain", "skip"):
            with self.subTest(mode=mode):
                self.assertNotIn("plan", self._gaps(size, False, "code-review:review", review_mode=mode))

    def test_review_without_a_mode_is_a_payload_gap_not_a_plan_gap(self):
        """`review_mode` を書き忘れた回は plan を判定せず、`payload:review_mode` を立てる."""
        gaps = self._gaps("doc_only=0\nscope_mode=full\n", False, "code-review:review")
        self.assertNotIn("plan", gaps)
        self.assertIn("payload:review_mode", gaps)
        self.assertIsNone(self.last_payload()["plan_expected"])
        self.assertNotIn("payload:review_mode",
                         self._gaps(None, False, "code-review:review", review_mode="dba"))
        self.assertNotIn("payload:review_mode", self._gaps(None, False), "self-review に立てている")

    def test_plan_expected_carries_the_judgement(self):
        """retro の分母になる。true / false / 判定できない回は null。呼び出し側の値は捨てる."""
        for size, plugin, extra, want in (
                ("doc_only=0\nscope_mode=full\n", "code-review:self-review", {}, True),
                ("scope_mode=delta\ndelta_files=0\n", "code-review:self-review", {}, False),
                ("scope_mode=delta\ndelta_lines=3\n", "code-review:self-review", {}, None),
                (None, "code-review:self-review", {"plan_expected": True}, None),
                (None, "code-review:review", {"review_mode": "default"}, True),
                (None, "code-review:review", {"review_mode": "skip", "plan_expected": True}, False)):
            with self.subTest(size=size, plugin=plugin, extra=extra):
                self._path("size").unlink(missing_ok=True)
                self._gaps(size, True, plugin, **extra)
                self.assertIs(self.last_payload()["plan_expected"], want)

    def test_a_retired_review_mode_is_a_gap(self):
        """`doc-review` などの旧モードは語彙内で通るが、新しい回が出したら gap と WARN（#712）."""
        for mode in ("doc-review", "dba", "supply-chain", "skip"):
            with self.subTest(mode=mode):
                self.assertIn("payload:review_mode.retired",
                              self._gaps(None, False, "code-review:review", review_mode=mode))
        for mode in ("default", "emergency"):
            with self.subTest(mode=mode):
                self.assertNotIn("payload:review_mode.retired",
                                 self._gaps(None, False, "code-review:review", review_mode=mode))

    def test_review_mode_is_kept_for_review_and_dropped_for_self_review(self):
        self._gaps(None, False, "code-review:review", review_mode="dba")
        self.assertEqual(self.last_payload().get("review_mode"), "dba")
        self._gaps("doc_only=0\nscope_mode=full\n", False, review_mode="default")
        p = self.last_payload()
        self.assertNotIn("review_mode", p, "self-review にモードを載せている")
        self.assertIn("plan", p["measurement_gaps"], "self-review の判定が review_mode に引きずられている")

    def test_a_review_mode_outside_the_vocabulary_is_rejected(self):
        for mode in ("default-mode", "Default", "", None, 1, "default\n"):
            with self.subTest(mode=mode):
                r = self.publish(dict(BASE_PAYLOAD, review_mode=mode), "code-review:review")
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("review_mode", r.stderr)
                self.assertNotIn("Traceback", r.stderr)

    def test_a_review_mode_outside_the_vocabulary_is_quoted_as_written(self):
        """語彙外の値は書かれたままの文字で引く（\\u エスケープにすると綴りを照らし合わせられない）."""
        r = self.publish(dict(BASE_PAYLOAD, review_mode="既定"), "code-review:review")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('review_mode が語彙の外: "既定"', r.stderr)

    def test_review_modes_match_the_triage_guide(self):
        """publish の `REVIEW_MODES` は triage-guide.md `## 2.5` のモード名の写し。モードを足したら両方を直す.

        期待値は triage-guide の表から独立に組む（publish の定数から作ると壊れていても通る）。
        """
        guide = (PLUGIN / "references" / "triage-guide.md").read_text(encoding="utf-8")
        table = guide.split("### PR 種別分岐ルール表", 1)[1].split("\n### ", 1)[0]
        modes = set(re.findall(r"^\|[^|]*\| `([a-z-]+)-mode` \|", table, re.M))
        self.assertIn("default", modes, "表を読めていない")
        self.assertIn("### 緊急レビューモード（`--emergency`", guide)
        modes.add("emergency")
        src = (PLUGIN / "scripts" / "publish-review-event.sh").read_text(encoding="utf-8")
        m = re.search(r"^REVIEW_MODES = \(([^)]*)\)$", src, re.M)
        self.assertIsNotNone(m, "REVIEW_MODES の定義が見つからない")
        self.assertEqual(set(re.findall(r'"([^"]+)"', m.group(1))), modes)

    def test_the_plan_gap_is_warned_about(self):
        self._path("size").write_text("doc_only=0\nscope_mode=full\n", encoding="utf-8")
        r = self.publish(BASE_PAYLOAD)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stderr, r"計測マーカーの欠測: [^\n]*\bplan\b")

    def test_triage_then_publish_end_to_end(self):
        """triage-signals.sh が plan ファイルを消すので、plan を呼ばずに publish した回は gap になる."""
        (self.root / "a.ts").write_text("x\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=self.root, env=self._env(), check=True, capture_output=True)
        self._path("plan").write_text("{}", encoding="utf-8")
        r = subprocess.run(["bash", str(PLUGIN / "scripts" / "triage-signals.sh"), "--base", "HEAD"],
                           cwd=self.root, env=self._env(), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self._path("plan").exists(), "triage が前の回の plan を消していない")
        self.assertIn("plan", self._gaps(None, plan=False))


class AppendixRetroTest(ScriptTestBase):
    """retro が「報告 0 件のうち推奨ありの回」を出す（GitHub issue #168）."""

    def _events(self, rows: list[dict]) -> None:
        log = self.root / ".claude" / "events.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("\n".join(
            json.dumps({"ts": "2026-08-1%d T00:%02d:00Z".replace(" ", "") % (i // 60, i % 60),
                        "plugin": "code-review:self-review",
                        "event": "review:completed", "payload": r}, ensure_ascii=False)
            for i, r in enumerate(rows)) + "\n", encoding="utf-8")

    def _row(self, listed: int, rec: int, reported: int) -> dict:
        return {"effort": "high", "measurement_gaps": [],
                "appendix": {"listed": listed, "recommended": rec, "schema": 1},
                "blocker_count": 0, "critical_count": 0,
                "major_count": reported, "minor_count": 0}

    def test_a_silent_run_with_recommendations_is_called_out(self):
        """**報告 0 件でも推奨ありなら空振りではない**（費用対効果の分子）."""
        self._events([self._row(18, 4, 0), self._row(3, 0, 0), self._row(5, 1, 2)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("報告 0 件の回 2 件のうち 1 件は推奨あり", out)

    def test_the_recommendation_rate_is_reported(self):
        """**推奨率そのものを見る**（全件が推奨に膨らむ失敗モードの検出）."""
        self._events([self._row(10, 10, 0)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("推奨率 100%", out)

    def test_a_malformed_appendix_is_excluded_from_the_population(self):
        """壊れた `appendix` は母数に入れない（**retro は他マシンが書いた JSON も読む**）.

        publish の fail-fast は自マシンの publish 経路にしか掛からない。`--logs` で
        別リポジトリのログを合算する経路（#160）では検証を通っていない値が来うるので、
        読む側でも落とす。潰すと欠けた値が 0 件として推奨率の分母に混ざる。
        """
        self._events([self._row(18, 4, 0),
                      {"effort": "high", "measurement_gaps": [], "blocker_count": 0,
                       "critical_count": 0, "major_count": 0, "minor_count": 0,
                       "appendix": {"recommended": 2, "schema": 1}}])   # listed 欠落
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("n=1", out, "壊れた行を母数に入れている")
        self.assertIn("列挙 18 件 / うち人間に推した 4 件", out)

    def test_each_new_gap_identifier_names_its_own_fix(self):
        """新識別子は**それぞれ別の是正先**を出す（既定の「打点箇所の見直し」に落とさない）.

        `gap_hint` の docstring どおり gap の種類で是正先が違う。既定に落ちると
        `models`（transcript の引き当て）にも語彙の寄せ漏れにも「打点を見直せ」と言う。
        #167 が上流と下流で識別子を分けた目的が、読む側で消える。
        """
        cases = [("models", "実モデル名が無かった"),
                 ("axis-unknown", "axis 語彙"),
                 ("demoted-unknown", "降格型名"),
                 # #208。**`startswith("payload:")` の既定に落ちてはならない** — 置き場所と
                 # 語彙の話なので「テンプレートの記述漏れ」は誤った是正先になる
                 ("payload:demoted_types.misplaced", "ネストの誤り"),
                 ("payload:agents.vocab", "語彙違反"),
                 ("payload:agents.empty", "体数のキーが 1 つも無い"),
                 # #252。昇格済みなので「記述漏れ」は誤った是正先
                 ("payload:severity_threshold.nested", "層別には使われている")]
        for ident, expected in cases:
            with self.subTest(ident=ident):
                # GAP_MIN_N=5 / GAP_RATIO=20 を超える母集団を作る
                self._events([dict(self._row(1, 0, 1), measurement_gaps=[ident])
                              for _ in range(6)])
                out = self.run_script(RETRO, env=self._env()).stdout
                self.assertIn(ident, out, "gap がシグナルに出ていない")
                self.assertIn(expected, out, "是正先が既定文言に落ちている")
                self.assertNotIn("打点箇所の見直し", out)

    def test_an_empty_appendix_does_not_break_the_rate_line(self):
        """`listed` 合計 0 でゼロ割しない（`if tot_listed:` → `if True:` の変異を殺す）.

        付録 0 件は毎回起きる形。ガードが外れると `ZeroDivisionError` で **retro が
        途中で死ぬ**（付録節より後ろの出力が全部消える）。
        """
        self._events([self._row(0, 0, 0)])
        r = self.run_script(RETRO, env=self._env())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("列挙 0 件", r.stdout)
        self.assertNotIn("推奨率", r.stdout, "分母 0 で推奨率を出している")
        self.assertIn("計測の健全性", r.stdout, "付録節より後ろが出力されていない")

    def test_an_absent_field_is_not_read_as_no_recommendations(self):
        """旧版（`appendix` 無し）を「推奨なし」に潰さない."""
        self._events([{"effort": "high", "measurement_gaps": [], "blocker_count": 0,
                       "critical_count": 0, "major_count": 0, "minor_count": 0}])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("フィールドが載っていない", out)
        self.assertNotIn("報告 0 件の回", out, "旧版を母数に入れている")


class AxisUnknownGapTest(ScriptTestBase):
    """軸を寄せ損ねた回を可視化する（GitHub issue #167）.

    `inflated_axes` / `demoted_types` は反証 agent・reviewer が返す語彙を 4 型へ寄せて
    数える契約だが、**寄せ漏れは静かに通る** — 合計の突合は `unknown` に落としても
    一致するので検出できない。実測では `intended` 2 件が `base_derived` に寄らず
    `unknown` に落ち、review 側の唯一の型付きサンプルで `base_derived` を 8% と読むか
    23% と読むかが変わっていた（#150 の判断材料そのもの）。
    """

    def _axes(self, unknown: int, base: int = 0) -> dict:
        return {"base_derived": base, "misread": 0, "overstated_impact": 0,
                "miscategorized": 0, "unknown": unknown}

    def test_an_unmapped_axis_raises_the_gap(self):
        self.publish(dict(BASE_PAYLOAD,
                          adversarial_verify={"fired": True, "skip_reason": None,
                                              "severity_inflated": 3,
                                              "inflated_axes": self._axes(2, base=1)}))
        self.assertIn("axis-unknown", self.last_payload()["measurement_gaps"])

    def test_a_fully_mapped_run_is_not_flagged(self):
        """**偽陽性を出さない**（鳴ると「⚠️ が出たときだけ行動する」契約が壊れる）."""
        self.publish(dict(BASE_PAYLOAD,
                          adversarial_verify={"fired": True, "skip_reason": None,
                                              "severity_inflated": 3,
                                              "inflated_axes": self._axes(0, base=3)}))
        self.assertNotIn("axis-unknown", self.last_payload()["measurement_gaps"])

    def test_the_upstream_side_has_its_own_gap(self):
        """`demoted_types`（上流降格）は別の識別子で立てる.

        是正先が違う（反証プロンプトの axis 語彙 / reviewer の型名）ので、
        1 つの識別子に混ぜると集計側が是正先を指せなくなる。
        """
        p = dict(BASE_PAYLOAD,
                 below_threshold_counts={"blocker": 0, "critical": 0, "major": 0, "minor": 2,
                                         "demoted_types": self._axes(2)})
        p["pre_adjust_counts"] = {"blocker": 0, "critical": 0, "major": 1, "minor": 2}
        self.publish(p)
        gaps = self.last_payload()["measurement_gaps"]
        self.assertIn("demoted-unknown", gaps)
        self.assertNotIn("axis-unknown", gaps, "上流と下流の是正先が同じ識別子に潰れている")

    def test_the_gap_does_not_block_the_publish(self):
        """**fail-fast にしない**（`unknown` は正当な回にも立つ。止めると計測が丸ごと消える）."""
        r = self.publish(dict(BASE_PAYLOAD,
                              adversarial_verify={"fired": True, "skip_reason": None,
                                                  "severity_inflated": 2,
                                                  "inflated_axes": self._axes(2)}))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.last_payload()["adversarial_verify"]["inflated_axes"]["unknown"], 2,
                         "内訳そのものが落ちている")


class ExplorerWaveWarnTest(ScriptTestBase):
    """explorer wave の打点と WARN（セルフレビューで変数の上書きを実測 / v2.88.2）.

    `waves` という変数名が dispatch ブロックの `waves = disp.get("waves")`（**総** wave 数）に
    上書きされ、末尾の WARN が総 wave 数を読んでいた。explorer + reviewer の 2 wave は
    設計上正当なので、**layered な全レビューで「一括発行が破られた」の偽陽性**が出続け、
    かつ `elif "explorer-wave" in gaps:` の本物の打点漏れ警告が到達不能になっていた。
    """

    def _marks(self, we: int) -> None:
        """`we` を指定本数だけ書く（`timeline` は kwargs なので同名キーを 2 本書けない）."""
        path = Path(self.timing("start").stdout.strip())
        rows = ["t0 1000\n", "t1 1100\n"] + ["we %d\n" % (1200 + i) for i in range(we)]
        path.write_text("".join(rows + ["w 1400\n", "t2 1500\n"]), encoding="utf-8")

    def _publish(self, explorer: int, we: int):
        self._marks(we)
        p = dict(BASE_PAYLOAD, agents={"explorer": explorer, "reviewer": 2})
        return self.publish(p)

    def test_one_wave_is_not_flagged(self):
        """**一括発行できている回で鳴らさない**（偽陽性を出さないことが契約）."""
        r = self._publish(explorer=2, we=1)
        self.assertEqual(self.last_payload()["agents"]["explorer_waves"], 1)
        self.assertNotIn("一括発行が破られた", r.stderr)
        self.assertNotIn("explorer-wave", self.last_payload()["measurement_gaps"])

    def test_two_waves_are_flagged(self):
        """explorer を 2 wave に分けた回だけ鳴る（境界は 2）."""
        r = self._publish(explorer=2, we=2)
        self.assertEqual(self.last_payload()["agents"]["explorer_waves"], 2)
        self.assertIn("explorer wave が 2 本ある", r.stderr)

    def test_a_missing_mark_raises_the_gap_when_explorers_ran(self):
        """explorer を起動したのに打点 0 なら gap（打点漏れは違反の証拠も消す / #135）."""
        r = self._publish(explorer=1, we=0)
        self.assertIn("explorer-wave", self.last_payload()["measurement_gaps"])
        self.assertIn("打点が見つからない", r.stderr)

    def test_no_explorer_means_no_gap(self):
        """explorer 未起動なら打点 0 は**該当なし**（欠測ではない）."""
        r = self._publish(explorer=0, we=0)
        self.assertNotIn("explorer-wave", self.last_payload()["measurement_gaps"])
        self.assertNotIn("打点が見つからない", r.stderr)

    def test_the_count_defaults_to_zero_when_unset(self):
        """環境変数が空でも 0 に倒れる（`or 0` の既定）."""
        r = self._publish(explorer=0, we=0)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.last_payload()["agents"]["explorer_waves"], 0)


class ModelGenerationTest(TranscriptFixture):
    """`review:completed` にモデル世代を機械計測で載せる（GitHub issue #169）.

    `effort` / `size_tier` の層別は、Opus 5 と 4.8 が混ざった
    瞬間に成立しなくなる（実測: 2026-08-24 の 1 日で 3 サンプル中 2 件が 4.8 で、1 体あたり
    cache_read の 7,853k と 3,7xx k の差が tier と世代で完全に交絡していた）。世代は
    ユーザーが実行時に選ぶもの（エイリアスは親世代を継ぐ / #170）なので**層別キー**として扱う。
    自己申告は無く、transcript の `message.model` からの機械計測。
    """

    def test_payload_carries_main_and_sub_generations(self):
        self.write_transcript([[0, 5]], main_models=("claude-opus-5",),
                              sub_models=("claude-opus-5", "claude-sonnet-5"))
        self.publish(env=self.env_home())
        m = self.last_payload()["models"]
        self.assertEqual(m["schema"], 1, "schema を上げずにフィールドだけ足している")
        self.assertEqual(m["main"], "claude-opus-5")
        self.assertEqual(m["main_distinct"], ["claude-opus-5"])
        self.assertEqual(m["sub_distinct"], ["claude-opus-5", "claude-sonnet-5"],
                         "ロール別ルーティングの世代が集合で残っていない")

    def test_sub_generation_follows_the_parent(self):
        """#170 の踏み下げ。親が 4.8 なら `opus` の sub も 4.8 で、両方 payload に残る.

        この経路が壊れると `CLAUDE_CODE_SUBAGENT_MODEL` + `_FORCE` などで前提が崩れた回を
        事後に検出できなくなる（`sub_distinct` はそのための証拠）。
        """
        self.write_transcript([[0, 5]], main_models=("claude-opus-4-8",),
                              sub_models=("claude-opus-4-8", "claude-sonnet-5"))
        self.publish(env=self.env_home())
        m = self.last_payload()["models"]
        self.assertEqual(m["main"], "claude-opus-4-8")
        self.assertEqual(m["sub_distinct"], ["claude-opus-4-8", "claude-sonnet-5"])

    def test_mixed_main_is_null_not_a_representative_value(self):
        """**片方を代表値に選ばない**（実測: opus-5 → opus-4-8 → opus-5 の切替）.

        選ぶと交絡したサンプルが単一世代の分布に混ざり、「深さのコストが下がった」と
        「世代が違うから軽い」が永久に分離できなくなる（#156 / #150）。
        """
        self.write_transcript([[0, 5]], main_models=("claude-opus-5", "claude-opus-4-8"))
        self.publish(env=self.env_home())
        m = self.last_payload()["models"]
        self.assertIsNone(m["main"], "混在した回に代表値を選んでいる")
        self.assertEqual(m["main_distinct"], ["claude-opus-4-8", "claude-opus-5"],
                         "混在の事実そのものが落ちている")

    def test_synthetic_placeholder_is_not_a_generation(self):
        """`<synthetic>` を素通しすると**単一世代の回まで mixed に落ちる**.

        実測: 160 transcript の走査で 11 件。除外しないと `main_distinct` が 2 件になり、
        上のテストが要求する「混在の検出」が偽陽性で埋まる。
        """
        self.write_transcript([[0, 5]], main_models=("claude-opus-5", "<synthetic>"))
        self.publish(env=self.env_home())
        m = self.last_payload()["models"]
        self.assertEqual(m["main"], "claude-opus-5")
        self.assertEqual(m["main_distinct"], ["claude-opus-5"])

    def test_missing_model_is_a_gap_not_a_guess(self):
        """世代を引けない回は欠測。**「単一世代だった」に倒さない**（`tokens` の 0 と同じ）."""
        self.write_transcript([[0, 5]], main_models=(), sub_models=())
        self.publish(env=self.env_home())
        p = self.last_payload()
        self.assertNotIn("models", p, "引けない回に models を捏造している")
        self.assertIn("models", p["measurement_gaps"])

    def test_a_run_without_subagents_still_records_the_main_generation(self):
        """**sub が 0 体でも main の世代は載る**（`main_distinct` か `sub_distinct` の**片方**で足りる）.

        Phase 0 で打ち切った回・skip-mode の回は sub が 1 体も出ない。両方を要求すると
        この経路が丸ごと `models` 欠測に落ち、**fleet を起動しなかった回の世代が残らない**。
        """
        self.write_transcript([])
        self.publish(env=self.env_home())
        p = self.last_payload()
        self.assertIn("models", p, "sub 0 体の回で世代を捨てている")
        self.assertEqual(p["models"]["main"], "claude-opus-5")
        self.assertEqual(p["models"]["sub_distinct"], [])

    def test_cli_prints_both_sides_of_the_generation(self):
        """人間向け出力にも世代を出す（`measure-tokens.sh` を直接叩く経路）.

        publish 経由でしか検証しないと、CLI として使ったときの表示（sub の世代が
        `-` に潰れる等）が無検証のまま残る。
        """
        self.write_transcript([[0, 5]], main_models=("claude-opus-4-8",),
                              sub_models=("claude-opus-4-8", "claude-sonnet-5"))
        out = self.run_script(MEASURE, env=self.env_home()).stdout
        self.assertIn("モデル世代", out)
        self.assertIn("main=claude-opus-4-8", out)
        self.assertIn("sub=claude-opus-4-8+claude-sonnet-5", out,
                      "sub 側の世代が潰れている")

    def test_cli_prints_the_generation_without_subagents(self):
        """sub が 0 体でも行を出す（main だけ分かっている回を黙らせない）."""
        self.write_transcript([])
        out = self.run_script(MEASURE, env=self.env_home()).stdout
        self.assertIn("main=claude-opus-5 / sub=-", out)

    def test_a_caller_supplied_generation_is_discarded(self):
        """呼び出し側が渡した `models` は捨てる（**自己申告を機械計測に化けさせない**）.

        `models` は「自己申告が無い」ことが値の意味そのもの。残すと transcript を
        引けなかった回に **LLM が書いた世代が機械計測のふりをして残る**（#154 の型）。
        """
        self.write_transcript([], main_models=())          # 世代を引けない transcript
        self.publish(dict(BASE_PAYLOAD,
                          models={"schema": 1, "main": "claude-opus-5",
                                  "main_distinct": ["claude-opus-5"], "sub_distinct": []}),
                     env=self.env_home())
        p = self.last_payload()
        self.assertNotIn("models", p, "呼び出し側の自己申告が payload に残っている")
        self.assertIn("models", p["measurement_gaps"])

    def test_models_is_independent_of_the_tokens_window(self):
        """`tokens` が欠測でも世代は載る（`dispatch` と同じ流儀）.

        世代を `tokens` にぶら下げると、窓が空振りした回で層別キーごと消える。
        """
        self.write_transcript([[0, 5]])
        self.publish(env=self.env_home())
        p = self.last_payload()
        self.assertIn("models", p)
        self.assertEqual(p["models"]["main"], "claude-opus-5")


class DerivedMarkerTest(TranscriptFixture):
    """打点が落ちた区間を agent の実測時刻で埋める（GitHub issue #161）.

    区間打点はオーケストレーターの記憶に依存しており、実測で **v2.62.0 以降の 10 件中
    5 件が 1 つ以上落としていた**（`t1` 1 / `wave` 2 / `explorer-wave` 2 / `t2` 1）。
    #156 が基準値の裏付けに使った回と #153 が初の schema 3 サンプルにした回が、**どちらも
    打点漏れで区間内訳を欠いていた**＝打ち手を決めるためのサンプルが打点漏れで削られていた。

    守る契約は 4 つ:

    1. **打点が有る側が常に勝つ**（補完は穴埋めであって上書きではない）
    2. **矛盾する値は採らない**（`t0 <= v <= t2` / 縮退先は欠測であって誤値ではない）
    3. **explorer wave は突合であって推定ではない**（体数が一致しなければ埋めない）
    4. **`measurement_gaps` は消さない**（打点漏れ率そのものが観測対象 / #123 B）
    """

    BASE = datetime(2026, 8, 18, 1, 0, 0)

    def epoch(self, off: int = 0) -> int:
        return int(self.BASE.replace(tzinfo=timezone.utc).timestamp()) + off

    def run_publish(self, payload: dict | None = None) -> dict:
        self.publish(payload, env=self.env_home())
        return self.last_payload()

    def two_waves(self, ends: dict[int, int] | None = None) -> None:
        """wave 1 = agent 0,1（終了 200 / 300）→ wave 2 = agent 2（600 起動 / 900 終了）."""
        self.write_transcript([[0, 5], [600]],
                              ends={0: 200, 1: 300, 2: 900} if ends is None else ends,
                              base=self.BASE)

    def test_a_value_taking_flag_needs_a_value(self):
        """値落ちを黙殺しない（`--pr` と `--derived-*` / `--since` と同じ規約）.

        黙って無視すると補完が効かないまま「打点も無い」回と区別がつかず、
        **計測が silent に壊れる**。境界（`$# >= 2`）を 1 つ狭める変異が生存していたので、
        **値ありの経路も同時に表明する**（publish は 3 つ並べて渡すため、単独で渡す形は
        結合テストからは一度も通らない）。
        """
        self.ts_file()
        # **3 フラグすべてを単独で通す**。publish は 3 つ並べて渡すので、1 つだけ渡す形は
        # 結合テストからは一度も通らない。`--derived-t1` だけ表明していたため
        # `--derived-explore` の境界変異が nightly まで生存した（GitHub issue #164）
        for flag in ("--pr", "--derived-t1", "--derived-explore", "--derived-wave"):
            self.assertEqual(self.timing("durations", flag).returncode, 2,
                             "値なしの `%s` を受理している" % flag)
            self.assertEqual(self.timing("durations", flag, "1").returncode, 0,
                             "値ありの `%s` を拒否している" % flag)

    def test_wave_marker_is_derived_from_the_last_wave_end(self):
        """`wave` 打点漏れ ＝ `duration_synthesis_min` 欠測、を実測時刻で埋める."""
        self.two_waves()
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(1200))
        p = self.run_publish()
        # t2(1200) − 最終 wave の終了(900) = 300 秒
        self.assertEqual(p["duration_synthesis_min"], 5)
        self.assertIn("wave", p["derived_markers"])
        self.assertIn("wave", p["measurement_gaps"],
                      "補完で打点漏れの事実まで消している（打点漏れ率が観測できなくなる）")

    def test_t1_marker_is_derived_from_the_first_agent_start(self):
        """`t1` 打点漏れは triage と fleet の**両方**を欠測にする（実測 1 件）."""
        self.two_waves()
        self.timeline(t0=self.epoch(-300), t2=self.epoch(1200))
        p = self.run_publish()
        self.assertEqual(p["duration_triage_min"], 5, "t0 → 最初の agent 起動 = 300 秒")
        self.assertEqual(p["duration_fleet_min"], 20, "最初の agent 起動 → t2 = 1200 秒")
        self.assertIn("t1", p["derived_markers"])

    def test_t1_is_derived_when_the_first_agent_starts_in_the_t0_second(self):
        """`start` は秒に丸めるので、`t0` 打点と同じ秒に起動した agent は `t0` と一致する.

        `ok()` の下限は「`t0` より前なら採らない」で、一致は採る。比較に等号を足す変異
        （一致も弾く）を殺すために、一致の回を表明する（#579）。
        """
        self.two_waves()
        self.timeline(t0=self.epoch(0), t2=self.epoch(1200))
        p = self.run_publish()
        self.assertIn("t1", p["derived_markers"], "t0 と同じ秒に起動した agent を下限で弾いている")
        self.assertEqual(p["duration_triage_min"], 0)

    def test_marker_wins_over_the_derived_value(self):
        """**補完は上書きではない**。打点が有る区間には触らない."""
        self.two_waves()
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10),
                      w=self.epoch(1140), t2=self.epoch(1200))
        p = self.run_publish()
        self.assertEqual(p["duration_synthesis_min"], 1, "打点(1140) ではなく実測(900) を使った")
        self.assertEqual(p["derived_markers"], [])

    def test_explorer_wave_is_matched_by_headcount_not_assumed(self):
        """先頭 wave 群の体数累計が `agents.explorer` と**一致したときだけ**埋める."""
        self.two_waves()
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(1200))
        payload = dict(BASE_PAYLOAD, agents={"explorer": 2, "reviewer": 1})
        p = self.run_publish(payload)
        # wave 1 の体数 2 == explorer 2 → その wave の終了(300) が explorer wave の終わり
        self.assertEqual(p["duration_explore_min"], 5, "t1(-10) → 300 = 310 秒")
        self.assertIn("explorer-wave", p["derived_markers"])

    def test_explorer_wave_is_not_derived_when_the_headcount_disagrees(self):
        """**「先頭 wave = explorer」と決め打たない**（一致しない回は欠測のまま）.

        これを推定に落とすと、Round 2 の追加 explorer が混ざった回や explorer を
        複数 wave に割った回で `duration_explore_min` が別物の区間に化ける。
        """
        self.write_transcript([[0, 5, 7], [600]], ends={0: 200, 1: 300, 2: 250, 3: 900},
                              base=self.BASE)
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(1200))
        payload = dict(BASE_PAYLOAD, agents={"explorer": 2, "reviewer": 2})
        p = self.run_publish(payload)
        self.assertEqual(p["duration_explore_min"], -1, "先頭 wave は 3 体で explorer 2 と不一致")
        self.assertNotIn("explorer-wave", p["derived_markers"])
        self.assertIn("wave", p["derived_markers"], "他のマーカーの補完まで巻き添えにしている")

    def test_wave_is_not_derived_when_an_end_is_missing(self):
        """最終 wave の体が 1 つでも終了時刻を持たなければ埋めない（#153 の縮退方向）."""
        self.two_waves(ends={0: 200, 1: 300})     # agent 2（最終 wave）に終了行が無い
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(1200))
        p = self.run_publish()
        self.assertEqual(p["duration_synthesis_min"], -1)
        self.assertNotIn("wave", p["derived_markers"])

    def test_a_value_after_t2_is_rejected_instead_of_going_negative(self):
        """**矛盾する補完はしない**。採ると `duration_synthesis_min` が負になる."""
        self.two_waves()
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(100))
        p = self.run_publish()
        self.assertEqual(p["duration_synthesis_min"], -1, "t2(100) より後(900)の値を採った")
        self.assertEqual(p["derived_markers"], [])

    def test_t2_is_never_derived(self):
        """`t2`（初回レポート出力）はメイン文脈のイベントで agent transcript に現れない.

        publish 時刻から逆算すれば欠測は消えるが、それが `## 14` の禁じている当のもの。
        """
        self.two_waves()
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10))
        p = self.run_publish()
        self.assertEqual(p["duration_fleet_min"], -1, "t2 を逆算で埋めている")
        self.assertEqual(p["duration_synthesis_min"], -1)
        self.assertIn("t2", p["measurement_gaps"])
        self.assertNotIn("t2", p["derived_markers"])

    def test_unresolvable_dispatch_does_not_derive(self):
        """wave 構成が確定しない回は埋めない（#142 の「どちらにも倒さない」を継承）."""
        self.two_waves()
        slug = "".join(c if c.isalnum() else "-" for c in str(self.root))
        (self.home / ".claude" / "projects" / slug / "s1" / "subagents"
         / "agent-2.meta.json").unlink()
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(1200))
        p = self.run_publish()
        self.assertIn("dispatch", p["measurement_gaps"], "前提（unresolved）が再現できていない")
        self.assertEqual(p["derived_markers"], [])
        self.assertEqual(p["duration_synthesis_min"], -1)

    # ---- ここから下は v2.82.0 のセルフレビューで「変異が生存した」経路（#161） --------
    # 肯定系（補完が効く経路）は守られていたのに、**`## 14` の「縮退先は欠測であって誤値では
    # ない」を実際に守っている行だけ**が全部テストの射程外だった（変異 8 件中 8 件が生存）。

    def test_a_session_window_run_is_not_derived(self):
        """**`t0` にアンカーされない窓の回は補完しない**（最も重い実欠陥だった）.

        `t0` 打点が欠けると `measure-tokens.sh` は `--since` なし＝セッション全体を窓に
        するので、`wave_clock` に同一セッションの無関係な agent が混ざる。しかも `ok()` は
        `t0` 欠測だと下限を飛ばすため、**何時間も前の別作業の起動時刻**が `t1` の補完値に
        なり `duration_fleet_min` が過大値として publish されていた（実測 10 分 → 120 分）。
        """
        self.two_waves()
        self.timeline(t1=self.epoch(-10), t2=self.epoch(1200))   # t0 を打たない
        p = self.run_publish()
        self.assertEqual(p["tokens"]["window"], "session", "前提（t0 欠測）が再現できていない")
        self.assertEqual(p["derived_markers"], [], "窓を絞れていない回で補完している")

    def test_a_non_dict_agents_does_not_break_derivation(self):
        """`payload.agents` が truthy な非 dict でも補完機構は死なない.

        `or {}` は falsy しか吸収しないため、旧版は `.get()` が try の**外**にあり未捕捉
        `AttributeError` で `--derived-*` が丸ごと渡らなくなっていた（publish 自体は
        `|| DERIVED=""` で成功するので**壊れても緑**）。
        """
        self.two_waves()
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(1200))
        r = self.publish(dict(BASE_PAYLOAD, agents="oops"), env=self.env_home())
        self.assertNotIn("Traceback", r.stderr, "補完 python が例外で落ちている")
        p = self.last_payload()
        self.assertIn("wave", p["derived_markers"], "型不正で補完全体が無効化されている")

    def test_durations_ignores_a_derived_value_when_the_marker_exists(self):
        """`durations` 側の **marker-wins**（publish 側とは独立した二段目）.

        publish は打点が有る区間に `--derived-*` を渡さないので、この二段目は結合テスト
        からは到達しない。`--derived-*` は usage に載った公開 CLI なので直接叩いて表明する。
        """
        self.timeline(t0=self.epoch(-300), t1=self.epoch(0),
                      we=self.epoch(600), w=self.epoch(900), t2=self.epoch(1200))
        out = self.timing("durations", "--derived-t1", str(self.epoch(60)),
                          "--derived-explore", str(self.epoch(60)),
                          "--derived-wave", str(self.epoch(60))).stdout.split()
        # **3 マーカーぶんすべてを表明する**。`t1` だけ抜けていたため、`t1` 行の
        # `&&` を `||` に緩める変異（＝実打点を補完値で上書きする）が生存していた
        # （GitHub issue #164）。上書きが起きると triage が 5 分から 6 分にずれる
        self.assertEqual(out[1], "5", "triage が打点(0) ではなく補完値(60) を採っている")
        self.assertEqual(out[4], "10", "explore が打点(600) ではなく補完値(60) を採っている")
        self.assertEqual(out[5], "5", "synthesis が打点(900) ではなく補完値(60) を採っている")

    def test_a_derived_value_after_t2_degrades_to_missing_not_negative(self):
        """`durations` の**負クランプ**（`review-timing.sh` 側の二段目）.

        publish 側の `ok()` が先に落とすため結合テストからは到達しない。`--derived-*` は
        usage に載った CLI なので、直接叩いて縮退を表明する。
        """
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(100))
        out = self.timing("durations", "--derived-wave", str(self.epoch(900))).stdout.split()
        self.assertEqual(out[5], "-1", "負の synthesis をそのまま返している")

    def test_a_non_numeric_derived_value_is_dropped_not_coerced(self):
        """**非数値スクラブ**。awk は文字列を 0 に coerce するので「1970 年に回収した」になる."""
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(1200))
        for bad in ("-", "abc"):
            out = self.timing("durations", "--derived-wave", bad).stdout.split()
            self.assertEqual(out[5], "-1", "非数値 %r を採用している" % bad)

    def test_a_value_before_the_t1_marker_is_rejected(self):
        """`ok()` の**下限**（`v < lo`）。上限だけがテストで守られていた.

        最終 wave の終了が `t1` 打点より前なら、その `wave_clock` は別の作業のもの。
        採ると `duration_synthesis_min` が過大になる（負にならないので `span()` の
        クランプでは捕まらない）。
        """
        self.two_waves()
        self.timeline(t0=self.epoch(-300), t1=self.epoch(1000), t2=self.epoch(1200))
        p = self.run_publish()
        self.assertEqual(p["duration_synthesis_min"], -1, "t1 より前の終了時刻を採っている")
        self.assertEqual(p["derived_markers"], [])

    def test_explorer_wave_marker_wins_over_the_derived_value(self):
        """explorer-wave の **marker-wins**。`t1` / `w` では守られていたのに `we` だけ無検証だった."""
        self.two_waves()
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10),
                      we=self.epoch(600), w=self.epoch(1000), t2=self.epoch(1200))
        payload = dict(BASE_PAYLOAD, agents={"explorer": 2, "reviewer": 1})
        p = self.run_publish(payload)
        self.assertEqual(p["duration_explore_min"], 10, "打点(600) ではなく実測(300) を使った")
        self.assertEqual(p["derived_markers"], [])

    def test_explorer_wave_is_not_derived_when_one_of_its_waves_lacks_an_end(self):
        """explorer 群の **`end` 完全性**。`wave` 行では守られていたが explorer 側は無検証だった.

        **explorer が 2 wave に割れた形で組む**。単一 wave だと `wave_clock` 側が既に
        `end=None` に倒しているので `all(...)` を外しても結果が変わらず（等価変異）、
        ガードを守れているかを観測できない。割れていれば `[300, None]` になり、
        ガードを外すと `max()` が int と None を比較して落ちる。
        """
        # wave 1 = explorer 1 体（終了 300）/ wave 2 = explorer 2 体（1 体に終了行が無い）
        # / wave 3 = reviewer 1 体。累計 1 → 3 で explorer 3 に一致する
        self.write_transcript([[0], [100, 105], [600]],
                              ends={0: 300, 1: 400, 3: 900}, base=self.BASE)
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(1200))
        payload = dict(BASE_PAYLOAD, agents={"explorer": 3, "reviewer": 1})
        p = self.run_publish(payload)
        self.assertEqual(p["duration_explore_min"], -1)
        self.assertNotIn("explorer-wave", p["derived_markers"])
        self.assertNotIn("derived", p["measurement_gaps"],
                         "補完が例外で落ちている（`all(...)` ガードが効いていない）")
        self.assertIn("wave", p["derived_markers"], "最終 wave の補完まで巻き添えにしている")

    def test_a_boolean_explorer_count_is_not_a_headcount(self):
        """`True` は `int` のサブクラス。体数として扱うと `explorer=1` に化ける.

        同モジュールの `DemoteTypesValidationTest` が確立している規約（bool を int と
        取り違えない）が `agents.explorer` にだけ適用されていなかった。
        """
        # **先頭 wave を 1 体にする**。`True == 1` なので、体数 1 の wave が先頭に無いと
        # 累計が一致せずガードの有無で結果が変わらない（等価変異になって観測できない）
        self.write_transcript([[0], [600]], ends={0: 300, 1: 900}, base=self.BASE)
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(1200))
        payload = dict(BASE_PAYLOAD, agents={"explorer": True, "reviewer": 1})
        p = self.run_publish(payload)
        self.assertNotIn("explorer-wave", p["derived_markers"], "bool を体数として扱っている")
        self.assertEqual(p["duration_explore_min"], -1)

    def test_an_explorer_wave_ending_after_the_last_wave_is_dropped(self):
        """`we > w` を通すと explore と synthesis が**重なる**（区間の二重計上）.

        `wave_clock` は **start でソート**されているので `clock[-1]` は「最後に起動した
        wave」であって「最後に終わった wave」とは限らない。
        """
        # wave 1（explorer 2 体）が 5000 まで走り、wave 2（1 体）は 900 で終わる
        self.write_transcript([[0, 5], [600]], ends={0: 4000, 1: 5000, 2: 900},
                              base=self.BASE)
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(6000))
        payload = dict(BASE_PAYLOAD, agents={"explorer": 2, "reviewer": 1})
        p = self.run_publish(payload)
        self.assertNotIn("explorer-wave", p["derived_markers"], "we > w を通している")
        self.assertEqual(p["duration_explore_min"], -1)

    def test_a_broken_derivation_is_recorded_as_a_gap(self):
        """補完 python の**異常終了**を「補完対象が無かった」と区別する.

        両方を `derived_markers == []` に潰すと、機構が落ちた回が retro の
        「補完条件を満たさなかった回」に紛れ、効果測定の当のフィールドが失敗を成功と
        同じ形で記録する。**payload を壊せない**ので `PATH` から python3 を外して再現する。
        """
        self.two_waves()
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(1200))
        stub = self.root / "stub"
        stub.mkdir()
        # **補完の呼び出しだけを落とす**。publish は payload のマージにも python3 を使うので、
        # 素朴に潰すとイベントごと消えて「gap が立ったか」を観測できない（実際に踏んだ）。
        # 補完側だけが `REVIEW_EPOCHS` を渡すので、それを見分けに使う。**本物は絶対パスで
        # exec する**（PATH 経由だと stub 自身に戻って無限再帰する）
        (stub / "python3").write_text(
            '#!/bin/bash\nif [ -n "${REVIEW_EPOCHS:-}" ]; then exit 9; fi\n'
            'exec %s "$@"\n' % sys.executable, encoding="utf-8")
        (stub / "python3").chmod(0o755)
        env = self.env_home()
        env["PATH"] = "%s:%s" % (stub, env.get("PATH", ""))
        self.publish(env=env)
        p = self.last_payload()
        self.assertIn("derived", p["measurement_gaps"], "補完の異常終了が記録されていない")

    def test_derived_markers_is_always_present(self):
        """フィールドの存在自体が補完機構の版マーカーになる（日付では切らない流儀）."""
        self.two_waves()
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10),
                      w=self.epoch(1000), t2=self.epoch(1200))
        p = self.run_publish()
        self.assertIn("derived_markers", p)
        self.assertEqual(p["derived_markers"], [])


class LatePublishTest(ScriptTestBase):
    """遅れて publish した self-review は `duration_min` を欠測に倒す（issue #133）."""

    def _stale_timing(self, closing_min: int) -> None:
        """`timeline()` の薄いラッパ（マーカー行書式の正本を 1 箇所に保つ / #161）."""
        now = int(time.time())
        self.timeline(t0=now - 3600, t1=now - 3500, w=now - 2000,
                      t2=now - closing_min * 60)

    def test_late_self_review_drops_duration_min(self):
        self._stale_timing(30)
        self.publish()
        p = self.last_payload()
        self.assertEqual(p["duration_min"], -1)
        self.assertIn("late-publish", p["measurement_gaps"])
        self.assertGreater(p["duration_fleet_min"], 0, "fleet は t2 で閉じているので影響を受けない")

    def test_prompt_self_review_keeps_duration_min(self):
        self._stale_timing(0)
        self.publish()
        p = self.last_payload()
        self.assertNotEqual(p["duration_min"], -1)
        self.assertNotIn("late-publish", p["measurement_gaps"])

    def test_the_ten_minute_boundary_is_late(self):
        """**閾値ちょうどは遅延側**（`## 16` の「10 分以上あけて publish した回」）.

        境界を 1 つ狭める変異が nightly まで生存していた（GitHub issue #164）。
        `duration_min` を落とすかどうかの判定なので、片側にずれると**契約が壊れた回を
        正常として集計に入れる**。
        """
        self._stale_timing(10)
        self.publish()
        self.assertIn("late-publish", self.last_payload()["measurement_gaps"])

    def test_just_under_the_boundary_is_not_late(self):
        """境界の反対側も同時に表明する（`assertIn` だけだと恒真に倒れても気づけない）."""
        self._stale_timing(9)
        self.publish()
        self.assertNotIn("late-publish", self.last_payload()["measurement_gaps"])

    def test_review_is_not_affected(self):
        """review は締めフロー（人間待ち）込みが契約なので、長くても正常."""
        self._stale_timing(30)
        payload = dict(BASE_PAYLOAD, pr="1")
        self.publish(payload, "code-review:review")
        p = self.last_payload()
        self.assertNotEqual(p["duration_min"], -1)
        self.assertNotIn("late-publish", p["measurement_gaps"])


class SchemaMarkerInjectionTest(ScriptTestBase):
    """版マーカーはスクリプトが注入する（issue #125）— LLM の手書きに戻っていないこと."""

    def test_markers_are_injected(self):
        self.publish()
        p = self.last_payload()
        self.assertEqual(p["adversarial_verify"]["gate_schema"], 3)
        self.assertEqual(p["adversarial_verify"]["calibration_schema"], 3)
        self.assertEqual(p["meta_reviewer"]["gate_schema"], 4)
        self.assertEqual(p["recall_skeptic"]["gate_schema"], 5)
        self.assertEqual(p["findings_class"]["schema"], 1)

    def test_missing_layer_object_becomes_a_gap(self):
        """層のオブジェクトごと落ちた回は空 dict を捏造せず gap にする."""
        payload = {k: v for k, v in BASE_PAYLOAD.items() if k != "meta_reviewer"}
        self.publish(payload)
        self.assertIn("payload:meta_reviewer", self.last_payload()["measurement_gaps"])

    def test_md_polish_marker_is_injected(self):
        self.publish()
        self.assertEqual(self.last_payload()["md_polish"]["gate_schema"], 1)

    def test_builtin_review_marker_is_injected_and_missing_is_a_builtin_core_gap(self):
        """中核が組み込みの skill（self-review は #691、review は #712）だけの層。他の publisher では不在が正常."""
        self.publish(dict(BASE_PAYLOAD, builtin_review=dict(BASE_PAYLOAD["builtin_review"], gate_schema=9)))
        self.assertEqual(self.last_payload()["builtin_review"]["gate_schema"], 1)
        payload = {k: v for k, v in BASE_PAYLOAD.items() if k != "builtin_review"}
        self.publish(payload)
        self.assertIn("payload:builtin_review", self.last_payload()["measurement_gaps"])
        self.publish(dict(payload, review_mode="default"), "code-review:review")
        self.assertIn("payload:builtin_review", self.last_payload()["measurement_gaps"])
        self.publish(payload, "code-review:other")
        p = self.last_payload()
        self.assertNotIn("payload:builtin_review", p["measurement_gaps"])
        self.assertNotIn("builtin_review", p, "無い層を捏造している")

    def test_comment_polish_marker_is_injected_and_missing_is_a_self_review_gap(self):
        """self-review だけの層（#717）。review の publish では不在が正常."""
        self.publish(dict(BASE_PAYLOAD, comment_polish={"fired": True, "skip_reason": None, "gate_schema": 9}))
        self.assertEqual(self.last_payload()["comment_polish"]["gate_schema"], 2)
        payload = {k: v for k, v in BASE_PAYLOAD.items() if k != "comment_polish"}
        self.publish(payload)
        self.assertIn("payload:comment_polish", self.last_payload()["measurement_gaps"])
        self.publish(payload, "code-review:review")
        p = self.last_payload()
        self.assertNotIn("payload:comment_polish", p["measurement_gaps"])
        self.assertNotIn("comment_polish", p, "無い層を捏造している")

    def test_missing_md_polish_is_a_gap_only_for_self_review(self):
        """self-review だけの層。review の publish で毎回 gap と WARN を出さない（#243）."""
        payload = {k: v for k, v in BASE_PAYLOAD.items() if k != "md_polish"}
        self.publish(payload)
        self.assertIn("payload:md_polish", self.last_payload()["measurement_gaps"])
        self.publish(payload, "code-review:review")
        p = self.last_payload()
        self.assertNotIn("payload:md_polish", p["measurement_gaps"])
        self.assertNotIn("md_polish", p, "無い層を捏造している")


class RetroFixture(ScriptTestBase):
    """`review-retro.sh` 用の fixture だけを持つ土台（**テストは持たない**）.

    `RetroTest` は自前のテストを 52 本持つので、**そこを継承すると 52 本が子の名前で
    もう一度走る**（`TranscriptFixture` の docstring が記録している失敗と同型）。
    新しいテストクラスはこちらを継承する。
    """

    #: 真の空振りの ⚠️ を判定する版（retro の `REMEDIED_SINCE` / #324）。版を書かない行はこの版で
    #: publish した回にする。打ち手より前の回を作るときは行に `plugin_version` を書く（`None` で版なし）
    PLUGIN_VERSION = "2.158.0"

    def _events(self, rows: list[dict]) -> None:
        (self.root / ".claude").mkdir(exist_ok=True)
        for r in rows:
            r.setdefault("plugin_version", self.PLUGIN_VERSION)
            if r["plugin_version"] is None:
                del r["plugin_version"]
        (self.root / ".claude" / "events.jsonl").write_text(
            "\n".join(json.dumps({"ts": "2026-08-1%d T00:%02d:00Z".replace(" ", "") % (i // 60, i % 60),
                                  "plugin": r.pop("_plugin", "code-review:self-review"),
                                  "event": "review:completed", "payload": r},
                                 ensure_ascii=False)
                      for i, r in enumerate(rows)) + "\n",
            encoding="utf-8",
        )

    def _verdict(self, calib: int, inflated: int) -> dict:
        return {"effort": "high", "measurement_gaps": [],
                "adversarial_verify": {"fired": True, "skip_reason": None, "gate_schema": 2,
                                       "calibration_schema": calib, "confirmed": 1,
                                       "refuted": 0, "uncertain": 0,
                                       "severity_inflated": inflated, "contested": 0}}

    def _dispatch(self, verdict: str, waves: int = 3, agents: int = 3,
                  schema: int | None = 2, solo_run: int = 3,
                  gap: tuple[int, int] | None = None) -> dict:
        d = {"agents": agents, "waves": waves, "wave_sizes": [1] * waves,
             "max_solo_run": solo_run, "max_inter_wave_sec": 600, "span_sec": 900,
             "verdict": verdict}
        if gap is not None:
            d["inter_wave_agent_sec"], d["inter_wave_idle_sec"] = gap
        if schema is not None:
            d["schema"] = schema
        return {"effort": "high", "measurement_gaps": [], "dispatch": d}

    def _tokens(self, tier: str, cache_read_k, agents, effort: str = "high",
                schema: int = 3) -> dict:
        return {"effort": effort, "size_tier": tier, "measurement_gaps": [],
                "tokens": {"schema": schema, "window": "since-t0",
                           "main_output_k": 100.0, "sub_output_k": 200.0,
                           "sub_cache_read_k": cache_read_k, "sub_agents": agents}}

    def _tokens_full(self, sub_output_k, sub_agents, main_output_k=100.0,
                     window: str = "since-t0", schema: int = 3,
                     sub_cache_read_k=100.0) -> dict:
        """sub 側の値と体数を明示できる tokens 行（GitHub issue #199）.

        publish が sub 空振りを倒した回は `sub_*` 系がすべて None になるので、その形を
        再現したいときは `sub_output_k` と `sub_cache_read_k` の両方に None を渡す。

        **transcript は id で引いた回にする**（`session_source`）。推定で引いた旧版の回だと、
        sub 空振りの行は #246 の取り違え疑い（規則②）で `tokens` ごと外れ、#199 の除外経路を
        通らないまま緑になる。
        """
        return {"effort": "high", "size_tier": "medium", "measurement_gaps": [],
                "agents": {"explorer": 0, "reviewer": 2},
                "tokens": {"schema": schema, "window": window, "session_source": "env",
                           "main_output_k": main_output_k, "sub_output_k": sub_output_k,
                           "sub_cache_read_k": sub_cache_read_k, "sub_agents": sub_agents}}

    def test_a_sub_blank_run_is_excluded_from_the_sub_median(self):
        """**sub 空振りの回を sub 中央値の分母から外す**（GitHub issue #199）.

        publish は #199 以降 `sub_output_k` を None に倒すが、それ以前に焼かれた回は
        `sub_output_k: 0.0` が残っているので、集計側は `sub_agents == 0` を見て弾く。
        0 を混ぜると中央値が下振れする。
        """
        rows = [self._tokens_full(200.0, 2), self._tokens_full(220.0, 2),
                self._tokens_full(0.0, 0)]            # 旧データの 0（sub 空振り）
        self._events(rows)
        out = self.run_script(RETRO, "--json", env=self._env()).stdout
        tok = json.loads(out)["tokens"]
        self.assertEqual(tok["sub_output_k_median"], 210.0,
                         "sub 空振りの 0 を中央値の分母に入れている")

    def test_a_null_sub_output_is_also_excluded(self):
        """publish が None に倒した回も分母に入れない（`sub_*` が 3 つとも None の実形）."""
        rows = [self._tokens_full(200.0, 2), self._tokens_full(220.0, 2),
                self._tokens_full(None, 0, sub_cache_read_k=None)]
        self._events(rows)
        tok = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)["tokens"]
        self.assertEqual(tok["sub_output_k_median"], 210.0)

    def test_a_sub_blank_run_is_excluded_from_the_agent_correlation(self):
        """体数 vs sub.output の相関の分母からも外す（#199）.

        `sub_agents == 0` の回を残すと (体数, 0) の点が相関に混ざる。
        """
        rows = [self._tokens_full(200.0, 2), self._tokens_full(400.0, 4),
                self._tokens_full(0.0, 0)]
        self._events(rows)
        tok = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)["tokens"]
        self.assertEqual(tok["agents_sub_output_n"], 2, "sub 空振りを相関の分母に入れている")

    def test_a_healthy_sub_run_still_counts(self):
        """**空振り判定が正常系を落とさない**（sub_agents > 0 は分母に残る）."""
        self._events([self._tokens_full(200.0, 2), self._tokens_full(220.0, 3)])
        tok = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)["tokens"]
        self.assertEqual(tok["sub_output_k_median"], 210.0)
        self.assertEqual(tok["agents_sub_output_n"], 2)

    # ---- モデル世代による層別（GitHub issue #169） --------------------------

    def _models(self, main):
        """`models` フィールド。`main=None` は混在・引き当て失敗の回."""
        return {"schema": 1, "main": main,
                "main_distinct": [main] if main else ["claude-opus-4-8", "claude-opus-5"],
                "sub_distinct": [main] if main else []}


class RetroTest(RetroFixture):
    """`review-retro.sh` の層別と分母（issue #131 / v2.66.0 のセルフレビュー指摘）."""

    def test_generation_is_not_a_key_while_the_population_is_uniform(self):
        """**1 種しか無い期間は層別しない**（既存バケツを n=1 に砕かない）.

        分割の目的は交絡を切ることであって、キーを増やすことではない。ここが壊れると
        `effort × size_tier` の中央値が全部 n=1 になり、読めるものが何も残らない。
        """
        self._events([dict(self._tokens("medium", 1000.0, 2),
                           models=self._models("claude-opus-5")) for _ in range(3)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("| high/medium | 3 |", out, "1 種なのに世代でキーが割れている")
        self.assertIn("1 種のみなので層別しない", out)

    def test_generation_becomes_a_key_once_two_are_present(self):
        """**2 種以上あれば層別キーに入る**（世代跨ぎで中央値を累計しない / #156）."""
        self._events([dict(self._tokens("medium", 1000.0, 2),
                           models=self._models("claude-opus-5")),
                      dict(self._tokens("medium", 8000.0, 2),
                           models=self._models("claude-opus-4-8"))])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("high/medium/opus-5", out)
        self.assertIn("high/medium/opus-4-8", out)
        self.assertIn("層別キーに含めている", out)
        self.assertNotIn("| high/medium | 2 |", out,
                         "世代跨ぎのバケツが残っている（累計すると較正効果と世代差が混ざる）")

    def test_unrecorded_generation_is_not_folded_into_a_known_one(self):
        """旧版（`models` 無し）を既知の世代と同じバケツに入れない.

        「たぶん opus-5 だった」は観測ではない。畳むと**新フィールドを入れた意味が消える**。
        """
        self._events([dict(self._tokens("medium", 1000.0, 2),
                           models=self._models("claude-opus-5")),
                      self._tokens("medium", 8000.0, 2)])           # 旧版 = models 無し
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("high/medium/unrecorded", out)
        self.assertIn("high/medium/opus-5", out)

    def test_an_empty_generation_string_is_treated_as_mixed(self):
        """`main: ""` も mixed（**外部の payload を読む側なので値の形を仮定しない**）.

        `models` は他マシン・旧版・後付けスクリプトが書いた JSON としても入ってくる。
        空文字を素通しすると `""` という名前のバケツができ、**世代不明の回が
        独立した「世代」として中央値を持つ**。
        """
        self._events([dict(self._tokens("medium", 1000.0, 2),
                           models=self._models("claude-opus-5")),
                      dict(self._tokens("medium", 8000.0, 2),
                           models={"schema": 1, "main": "", "main_distinct": [],
                                   "sub_distinct": []})])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("high/medium/mixed", out)
        self.assertNotIn("high/medium//", out, "空文字がそのままバケツ名になっている")

    def test_mixed_generation_gets_its_own_bucket(self):
        """`main` が null の回は `mixed`。単一世代の分布に混ぜない."""
        self._events([dict(self._tokens("medium", 1000.0, 2),
                           models=self._models("claude-opus-5")),
                      dict(self._tokens("medium", 8000.0, 2), models=self._models(None))])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("high/medium/mixed", out)
        self.assertIn("`mixed` 1 件", out, "混在の件数が母集団の内訳に出ていない")

    def test_derived_markers_are_counted_separately_from_gaps(self):
        """補完済みの内訳を出す（GitHub issue #161）.

        `measurement_gaps` と**排他ではない**（補完できた回は両方に載る）。混ぜると
        「打点規約が守られているか」と「区間データが使えるか」のどちらの話か読めなくなる。
        """
        # **2 つの行を非対称にする**（セルフレビューで検出 / #161）。旧版は `measurement_gaps`
        # と `derived_markers` に同じ識別子を入れていたため、`assertIn(..., out)` が既存の
        # 「欠測内訳」行だけで満たされ、**打点補完の内訳を丸ごと殺しても緑**だった
        # （`for m in dm:` → `for m in []:` の変異が RetroTest 42 件を素通りした）
        self._events([
            {"effort": "high", "measurement_gaps": ["wave", "explorer-wave", "t2"],
             "derived_markers": ["wave"]},
            {"effort": "high", "measurement_gaps": ["t1"], "derived_markers": ["t1"]},
        ])
        out = self.run_script(RETRO).stdout
        line = self.derived_line(out)
        self.assertIn("wave=1", line)
        self.assertIn("t1=1", line)
        self.assertNotIn("explorer-wave", line,
                         "補完していない識別子を補完済みとして数えている")
        self.assertNotIn("t2", line, "補完対象外のマーカーが補完済みに混ざっている")
        self.assertIn("欠測内訳", out, "補完で打点漏れの内訳まで消している")
        self.assertIn("explorer-wave=1", out, "欠測内訳の側が消えている")

    def test_no_derived_field_is_told_apart_from_nothing_derived(self):
        """**待ち行の 3 状態を潰さない**（#153 / #156 で同じ縮退を踏んでいる）.

        「フィールドを持つ回が 0（旧版のみ）」と「持っているが 1 件も補完していない」は
        別の状態で、後者を「判定対象なし」と言うと**補完機構が入っているのに一度も
        効いていない**を見逃す。
        """
        self._events([{"effort": "high", "measurement_gaps": ["wave"]}])
        self.assertIn("判定対象なし", self.derived_line(self.run_script(RETRO).stdout))
        self._events([{"effort": "high", "measurement_gaps": [], "derived_markers": []}])
        out = self.run_script(RETRO).stdout
        self.assertIn("1 件中 0 件", out)
        self.assertNotIn("打点補完: 判定対象なし", out)

    def derived_line(self, out: str) -> str:
        """`打点補完` 行だけを取り出す（他セクションの「判定対象なし」と混同しないため）."""
        self.assertIn("## レビュー振り返り", out, "retro が出力していない")
        return "\n".join(l for l in out.splitlines() if "打点補完" in l)

    def test_per_agent_cache_read_is_layered_by_effort_and_tier(self):
        """**1 体あたり**で出す（GitHub issue #156）.

        総量だけでは「体数が多い」と「1 体が読みすぎ」を切り分けられない。tier は担当
        ファイル数を、effort は 1 体あたりの探索量を決めるので、層別しない中央値は
        両方の交絡を負う（`## 3` の r を tier 内で取るのと同じ理由 / issue #151）。
        """
        self._events([self._tokens("medium", 50000.0, 10),   # 5,000k/体
                      self._tokens("medium", 42000.0, 6),    # 7,000k/体 → 中央値 6,000k
                      self._tokens("small", 9000.0, 3, effort="xhigh")])  # 3,000k/体
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("**1 体あたり cache_read**", out)
        self.assertIn("| high/medium | 2 | 6000 k |", out)
        self.assertIn("| xhigh/small | 1 | 3000 k |", out)

    def test_turns_per_agent_are_layered_with_the_cap_candidate(self):
        """1 体あたりの往復の分布と、cap の候補値を超えた体の数（GitHub issue #265 / #190）."""
        a = self._tokens("large", 9000.0, 3)
        a["tokens"]["sub_turns"] = [31, 22, 9]
        b = self._tokens("large", 6000.0, 2)
        b["tokens"]["sub_turns"] = [20, 10]
        c = self._tokens("small", 3000.0, 1)                   # sub_turns の無い旧版の回
        self._events([a, b, c])
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        self.assertEqual(j["tokens"]["sub_turns"]["layers"],
                         [{"layer": "high/large", "runs": 2, "agents": 5, "median": 20,
                           "max": 31, "over_cap": 2}])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("**1 体あたりの往復**", out)
        self.assertIn("| high/large | 2 | 5 | 20 | 31 | 2（40%） |", out, "ちょうど 20 往復は超えに数えない")

    def test_no_turns_table_without_sub_turns(self):
        self._events([self._tokens("medium", 50000.0, 10)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("**1 体あたり cache_read**", out)
        self.assertNotIn("**1 体あたりの往復**", out)

    def test_per_agent_cache_read_never_divides_by_zero(self):
        """`sub_agents` が 0 / 欠測の回は**除算せず落とす**.

        0 で割ると集計全体が例外で死ぬ（その回だけ静かに欠測、にはならない）。
        欠測を 1 体に倒すのも不可 — 1 体あたりが総量に化けて基準値比較を壊す。
        """
        self._events([self._tokens("medium", 50000.0, 0),
                      self._tokens("medium", 50000.0, None),
                      self._tokens("medium", 20000.0, 4)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.signals(out)
        self.assertIn("| high/medium | 1 | 5000 k |", out,
                      "除算できない回を分母に入れているか、落としすぎている")

    def test_waiting_line_names_the_actual_reason(self):
        """待ち行は**落とした理由を件数で出し分ける**（セルフレビューで検出）.

        旧実装は「`sub_cache_read_k` を持つサンプル待ち（schema 2）」と原因を版マーカーに
        断定していた。tokens.schema 3 以降、版が古い回は `tok_rows` の時点で落ちてトークン行の
        除外件数に出るので、この else に来るのは除算不可の回だけになった。版の件数を待ち行で
        報告すると publisher を直しにいく誤診になる。
        """
        self._events([self._tokens("medium", None, 5, schema=2),        # 旧算法
                      self._tokens("medium", 50000.0, 0)])              # 除算不可
        out = self.run_script(RETRO, env=self._env()).stdout
        self.signals(out)
        # 版で落とした件数はトークン行に出る（tok_rows の時点で切るので待ち行には来ない）
        self.assertIn("旧算法の `tokens.schema` で除外 1", out)
        self.assertIn("除算不可 1", out)
        self.assertNotIn("**1 体あたり cache_read**（effort", out, "表が出てしまっている")

    def test_only_old_schema_rows_report_why_nothing_was_judged(self):
        """既存の events が全部 schema 2 の状態（リリース直後は全員ここを通る）で落ちずに理由を出す.

        書式の引数がずれると TypeError で出力が途中で切れ、rc 0 のまま後続の集計が消える。
        """
        self._events([self._tokens("medium", 5000.0, 2, schema=2),
                      self._tokens("medium", 6000.0, 3, schema=2)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.signals(out)
        self.assertIn("**トークン**: 判定対象なし", out)
        self.assertIn("`tokens.schema` 3 未満", out)
        self.assertIn("除外 2 件", out)

    def test_per_agent_cache_read_survives_a_half_missing_payload(self):
        """`sub_cache_read_k` だけ `null` の回で**落ちない**（nightly 変異 #157）.

        `cr < 0` を `cr is None` より先に評価すると `TypeError`。retro は
        `set -uo pipefail`（`-e` なし）+ 末尾 `exit 0` なので **rc 0 のまま出力が途中で
        切れる**。dispatch 側（`test_wave_gap_survives_a_half_missing_payload`）と同じ型で、
        そちらだけ塞いで**こちらを塞いでいなかった**。版ゲートを通る schema 3 で作る
        （2 以下だと `tok_rows` の時点で落ちてこの行に到達しない）。
        """
        self._events([self._tokens("medium", None, 5),
                      self._tokens("medium", 20000.0, 4)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.signals(out)                     # 途中で死んでいないこと
        self.assertIn("| high/medium | 1 | 5000 k |", out, "落ちない回まで捨てている")

    def test_per_agent_cache_read_gates_on_schema(self):
        """版マーカーで先に切る（フィールド在否で代用しない / 冒頭の層別の原則）."""
        self._events([self._tokens("medium", 99999.0, 1, schema=2),   # 旧算法は混ぜない
                      self._tokens("medium", 20000.0, 4)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("| high/medium | 1 | 5000 k |", out, "旧 schema を分母に入れている")

    def test_token_medians_exclude_the_double_counted_schema(self):
        """schema 2 以下（行ごとの重複計上込み）を中央値と体数相関に混ぜない（tokens.schema 3）.

        スケールが約半分に変わったので、混ぜると「消費が半分になった」を改善と誤読する。
        1 体あたり cache_read だけでなく、main / sub の中央値と相関にも同じ門を効かせる。
        """
        self._events([self._tokens_full(999.0, 9, main_output_k=999.0, schema=2),
                      self._tokens_full(200.0, 4, main_output_k=100.0),
                      self._tokens_full(300.0, 6, main_output_k=120.0)])
        tok = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)["tokens"]
        self.assertEqual(tok["n"], 2)
        self.assertEqual(tok["dropped_schema"], 1)
        self.assertEqual(tok["main_output_k_median"], 110.0, "旧算法の値が中央値に混ざっている")
        self.assertEqual(tok["sub_output_k_median"], 250.0)
        self.assertEqual(tok["agents_sub_output_n"], 2, "旧算法の回が体数相関の分母に入っている")

    def test_wave_gap_breakdown_is_reported(self):
        """最大ギャップの内訳を出す（GitHub issue #153）— 支配側で打ち手が正反対になる."""
        self._events([self._dispatch("layered", schema=3, waves=2, agents=7, solo_run=1,
                                     gap=(900, 100)),
                      self._dispatch("layered", schema=3, waves=2, agents=5, solo_run=1,
                                     gap=(700, 300))])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("**最大ギャップの内訳**（n=2）", out)
        self.assertIn("agent 実行 中央値 800 秒", out)
        self.assertIn("オーケストレーター 中央値 200 秒", out)
        self.assertIn("**agent 側 80%**（回ごとの比の中央値）", out)

    def test_wave_gap_share_is_a_median_of_per_run_ratios_not_a_pool(self):
        """**比率は回ごとの比の中央値**（総和プールではない / セルフレビューで検出）.

        プールド比 `sum(a)/sum(a+i)` は巨大ギャップ 1 件に支配され、同じ行に並ぶ中央値と
        逆の結論を出す。この fixture は 5 件中 4 件が idle 支配（10:90）で、外れ値 1 件だけが
        agent 支配。プールドなら 85% 前後（= agent 支配）に反転する。
        """
        rows = [self._dispatch("layered", schema=3, waves=2, agents=5, solo_run=1, gap=g)
                for g in [(10, 90), (11, 89), (12, 88), (13, 87), (3000, 200)]]
        self._events(rows)
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("**agent 側 12%**（回ごとの比の中央値）", out,
                      "プールド比に戻っている（外れ値 1 件が結論を握る）")
        self.assertIn("**idle 支配**", out, "n=5 は下限を満たすので打ち手を出す")

    def test_wave_gap_withholds_the_verdict_below_the_sample_floor(self):
        """n < 5 では**数値だけ出して打ち手を出さない**（このファイルの他の打ち手行と同じ流儀）."""
        self._events([self._dispatch("layered", schema=3, waves=2, agents=5, solo_run=1,
                                     gap=(900, 100))])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("**agent 側 90%**", out, "数値は n=1 でも出す（観測の可視化）")
        self.assertIn("**打ち手は出さない**（n < 5", out)
        self.assertNotIn("agent 支配", out, "下限未満で打ち手を出している")

    def test_wave_gap_breakdown_drops_missing_not_zeroes_it(self):
        """欠測（-1）は**分母から外す**. 0 に倒すと idle 支配の誤読になる."""
        self._events([self._dispatch("layered", schema=3, waves=2, agents=7, solo_run=1,
                                     gap=(-1, -1)),
                      self._dispatch("layered", schema=3, waves=2, agents=5, solo_run=1,
                                     gap=(600, 400))])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("**最大ギャップの内訳**（n=1）", out, "欠測を分母に入れている")
        self.assertIn("**agent 側 60%**", out)

    def test_wave_gap_breakdown_keeps_zero_agent_time(self):
        """`agent 実行 0 秒` は**実測値**であって欠測ではない（変異テストで生存した経路）.

        agent が既に終わっていてギャップ全部がオーケストレーター作業、という回こそ
        idle 支配の証拠。0 を欠測扱いで落とすと**分母が agent 支配側に偏る**。
        """
        self._events([self._dispatch("layered", schema=3, waves=2, agents=5, solo_run=1,
                                     gap=(0, 900))])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("**最大ギャップの内訳**（n=1）", out, "agent 0 秒の回を落としている")
        self.assertIn("**agent 側 0%**", out)

    def test_wave_gap_excludes_batched_zero_gap_without_dying(self):
        """`batched` の回は `(0, 0)` で載る（1 wave = ギャップ無し）. 分母に入れない.

        入れると `sum(a+i) == 0` で ZeroDivisionError。しかも retro は `set -uo pipefail`
        （`-e` なし）+ 末尾 `exit 0` なので、**rc 0 のまま stdout が途中で切れる** —
        `signals()` の docstring が警告している型そのもの。liveness ガードを付ける。
        """
        self._events([self._dispatch("batched", schema=3, waves=1, agents=3, solo_run=1,
                                     gap=(0, 0))])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.signals(out)                     # 途中で死んでいないこと
        self.assertIn("`batched` でギャップ無し 1", out, "除外理由を潰している")
        self.assertNotIn("agent 側", out)

    def test_wave_gap_counts_missing_separately_from_no_gap(self):
        """除外理由の**2 つのカウンタが独立に効く**（変異テストで 3 件生存した経路）.

        全件が欠測（-1）の回は「終了時刻の欠測」であって「`batched` でギャップ無し」ではない。
        両者を取り違えると、是正先が transcript 側か wave 構成側かで正反対になる。
        """
        self._events([self._dispatch("layered", schema=3, waves=2, agents=6, solo_run=1,
                                     gap=(-1, -1)),
                      self._dispatch("layered", schema=3, waves=2, agents=6, solo_run=1,
                                     gap=(-1, -1))])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.signals(out)
        self.assertIn("終了時刻の欠測 2", out)
        self.assertIn("`batched` でギャップ無し 0", out, "欠測をギャップ無しに数えている")

    def test_wave_gap_survives_a_half_missing_payload(self):
        """片側だけ `null` の payload で**落ちない**（`or` の短絡が None 比較を守っている）.

        `a < 0` を `a is None` より先に評価すると `TypeError`。retro は `set -uo pipefail`
        （`-e` なし）+ 末尾 `exit 0` なので、**rc 0 のまま出力が途中で切れる**。
        """
        self._events([self._dispatch("layered", schema=3, waves=2, agents=6, solo_run=1,
                                     gap=(None, 5))])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.signals(out)                     # 途中で死んでいないこと
        self.assertIn("終了時刻の欠測 1", out)

    def test_wave_gap_verdict_boundaries_are_inclusive(self):
        """支配側の判定は **60% / 40% ちょうどを含む**（境界を狭めると「支配側なし」に落ちる）."""
        for gap, expected in [((600, 400), "**agent 支配**"), ((400, 600), "**idle 支配**")]:
            with self.subTest(gap=gap):
                self._events([self._dispatch("layered", schema=3, waves=2, agents=5,
                                             solo_run=1, gap=gap)] * 5)
                out = self.run_script(RETRO, env=self._env()).stdout
                self.assertIn(expected, out)
                self.assertNotIn("支配側なし", out)

    def test_wave_gap_waiting_line_separates_absence_from_exclusion(self):
        """「まだ載っていない」と「載ったが全件除外」を区別する（原因の断定をやめる）."""
        self._events([self._dispatch("layered", waves=2, agents=6, solo_run=1)])  # schema 2
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("`dispatch.schema >= 3` が 0 件", out)
        self.assertIn("終了時刻の欠測 0", out)


    def test_dispatch_rate_is_reported(self):
        """発行パターンの内訳を毎回の振り返りに出す（GitHub issue #142 / #149）."""
        self._events([self._dispatch("serial", solo_run=5),
                      self._dispatch("batched", waves=1, agents=4),
                      self._dispatch("serial", solo_run=3),
                      self._dispatch("layered", waves=2, agents=6, solo_run=1)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("**発行パターン**", out)
        self.assertIn("batched 1・layered 1・serial 2", out, "内訳が出ていない")
        # 1 wave あたりの体数（4/1, 6/2, 3/3, 3/3）の中央値 = 2.0
        self.assertIn("中央値 2.0 体", out)
        # **是正先の「何連続から」は serial の回だけで採る**（3 と 5 の小さい方）。
        # layered の solo_run=1 を混ぜると「1 連続以上」という無意味な閾値になる
        self.assertIn("単独 wave が 3 連続以上", out)

    def test_agents_per_wave_ignores_agents_outside_the_waves(self):
        """レビュー以外の体は wave に入らないので、1 wave あたりの体数にも数えない（#648）."""
        row = self._dispatch("batched", waves=1, agents=5)
        row["dispatch"].update(wave_sizes=[2], agents_outside=3)
        self._events([row])
        self.assertIn("中央値 2.0 体", self.run_script(RETRO, env=self._env()).stdout)

    def test_schema_1_samples_are_excluded_from_the_denominator(self):
        """**判定単位が誤っていた schema 1 を混ぜない**（GitHub issue #149）.

        schema 1 は wave 間ギャップを違反として数えており、実測 4 件すべてが `serial`。
        混ぜると「守られた割合」が構造的に 0% に張り付く。
        """
        self._events([self._dispatch("serial", schema=None),
                      self._dispatch("serial", schema=None),
                      self._dispatch("batched", waves=1, agents=4)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("batched 1・layered 0・serial 0", out, "旧 schema を分母に入れている")
        self.assertIn("schema 1 を 2 件除外", out, "除外したことを黙っている")

    def test_undecidable_dispatch_is_out_of_the_denominator(self):
        """`single` / `unknown` は分母に入れない（判定できないものを守れた側に数えない）."""
        self._events([self._dispatch("batched", waves=1, agents=4),
                      self._dispatch("single", waves=1, agents=1),
                      self._dispatch("unknown", waves=0, agents=0)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("n=1", out, "判定不能を分母に入れている")
        self.assertIn("batched 1・layered 0・serial 0", out)

    def test_no_dispatch_sample_says_so(self):
        """サンプル 0 件を「守られた」と読めない形で出す."""
        self._events([{"effort": "high", "measurement_gaps": []}])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("**発行パターン**: 判定対象なし", out)

    def test_signal_withheld_while_only_pre_measure_layer_exists(self):
        """層 1 しか無いうちは `severity_inflated` シグナルを出さない（doc が「使うな」と書く値）."""
        self._events([self._verdict(1, 5) for _ in range(6)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertNotIn("severity_inflated が", out)
        self.assertNotIn("決定済み", out, "対策前の層を外した件数に数えている")
        self.assertIn("対策前", out, "黙るだけでは「効果あり」と読まれる")

    def test_accumulating_layer_is_announced(self):
        """層 2 が現れても件数が足りない間は「蓄積中」を出す（無言区間を作らない）."""
        self._events([self._verdict(1, 5), self._verdict(2, 1)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("蓄積中", out)
        self.assertNotIn("severity_inflated が", out)
        self.assertNotIn("決定済み", out, "下限未満の層を外した件数に数えている")

    def test_post_measure_layer_is_counted_as_decided(self):
        """severity_inflated は ⚠️ に出さず、外した件数に数える（#221 で決定済み / GitHub issue #302）."""
        self._events([self._verdict(2, 5) for _ in range(6)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertNotIn("severity_inflated が", self.signals(out))
        self.assertIn("⚠️ から外した: 過去の層 0 件 / 決定済み 1 件", out)
        self.assertIn("severity_inflated は ⚠️ に出さない（#221", out)

    def test_gap_signal_does_not_fire_on_a_single_sample(self):
        """`late-publish` は self-review 母集団で判定する（**単発で 100% 点灯しない**）."""
        rows = [{"effort": "high", "measurement_gaps": ["late-publish"]}]
        rows += [{"_plugin": "code-review:review", "effort": "high", "measurement_gaps": []}
                 for _ in range(4)]
        self._events(rows)
        self.assertNotIn("late-publish", self.signals(self.run_script(RETRO, env=self._env()).stdout))

    def test_gap_signal_fires_when_its_own_denominator_is_met(self):
        """**母集団が揃えば点灯する**（分母を分けた目的側。分母 0 で永久に沈黙しないこと）."""
        rows = [{"effort": "high", "measurement_gaps": ["late-publish"]} for _ in range(5)]
        rows += [{"_plugin": "code-review:review", "effort": "high", "measurement_gaps": []}
                 for _ in range(6)]
        self._events(rows)
        self.assertIn("late-publish", self.signals(self.run_script(RETRO, env=self._env()).stdout))

    def test_json_mode_always_returns_json(self):
        self._events([self._verdict(2, 1)])
        out = self.run_script(RETRO, "--json", env=self._env()).stdout
        self.assertIn("findings_class", json.loads(out))


    # ---- 検出 → 報告の内訳（GitHub issue #146） -----------------------------
    SEVS = ("blocker", "critical", "major", "minor")

    def _yield_row(self, pre, post, below=None) -> dict:
        r = {"effort": "high", "measurement_gaps": [], "severity_threshold": "MAJOR",
             "pre_adjust_counts": {**dict(zip(self.SEVS, pre)), "schema": 2}}
        r.update(dict(zip(("%s_count" % s for s in self.SEVS), post)))
        if below is not None:
            r["below_threshold_counts"] = dict(zip(self.SEVS, below))
        return r

    def test_written_findings_are_separated_from_count_only(self):
        """合算では (a) 本文を書いてから捨てた と (b) 件数だけ返した を分けられない."""
        self._events([self._yield_row((0, 0, 10, 20), (0, 0, 4, 0), below=(0, 0, 0, 20))])
        out = self.run_script(RETRO, env=self._env()).stdout
        # **層別キーごと見る**（閾値が違う回を同じ列で比べると運用差が改善に見える）
        self.assertIn("schema>=2/threshold=MAJOR: n=1 / 本文を書いた 10", out)
        self.assertIn("本文を書いた 10（検出 30 − 件数のみ 20）→ 報告 4", out)
        self.assertIn("本文を書いてから捨てた: 6 件（60.0%）", out)

    def test_unknown_threshold_is_not_folded_into_the_default(self):
        """`severity_threshold` が無い回を `MAJOR` の列に混ぜない（`?` で別層にする）.

        どの severity が `## below-threshold` に回ったかは閾値で決まるので、
        閾値不明を既定と同じ列に入れると**運用差が施策の効果に見える**。
        """
        row = self._yield_row((0, 0, 10, 20), (0, 0, 4, 0), below=(0, 0, 0, 20))
        row.pop("severity_threshold")
        self._events([row])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("threshold=?: n=1", out)
        self.assertNotIn("threshold=MAJOR", out)

    def test_rows_without_the_field_are_out_of_the_denominator(self):
        """**持たない回を混ぜない** — 混ぜると pre だけ増えて (a) が過大に出る."""
        self._events([self._yield_row((0, 0, 10, 20), (0, 0, 4, 0), below=(0, 0, 0, 20)),
                      self._yield_row((0, 0, 99, 99), (0, 0, 1, 0))])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("n=1 / 本文を書いた 10", out)
        self.assertIn("検出 30 − 件数のみ 20", out)

    def test_negative_drop_is_not_rounded(self):
        """0 に丸めると「捨てていない」と読める（報告件数が本文を書いた数を超えた回で負が出る）.

        旧版はこれを「手順 1 の後で足す層（skeptic / meta）のぶん」と説明していたが、両 SKILL は
        その層を手順 1 より前に統合するので pre に入っている（#248）。
        """
        self._events([self._yield_row((0, 0, 5, 0), (0, 0, 8, 0), below=(0, 0, 0, 0))])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("本文を書いてから捨てた: -3 件", out)
        self.assertIn("負は報告件数が本文を書いた数を超えた回のぶん", out, "負の理由を言わずに出さない")

    def test_zero_drop_is_not_labelled_as_negative(self):
        """捨てた 0 件は「負」ではない（注記が付くと後段の層が足したと誤読される）."""
        self._events([self._yield_row((0, 0, 4, 6), (0, 0, 4, 0), below=(0, 0, 0, 6))])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("本文を書いてから捨てた: 0 件（0.0%）", out)
        self.assertNotIn("負は報告件数が", out)

    def test_no_sample_says_it_cannot_be_judged_yet(self):
        """歩留まりだけ出して黙ると「分離できている」と読める（#131 と同じ型）."""
        self._events([self._yield_row((0, 0, 10, 20), (0, 0, 4, 0))])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("`below_threshold_counts` を持つサンプル待ち", out)
        # 待ちメッセージ自身が説明として同じ語を含むので、**集計行だけ**を指して見る
        self.assertNotIn("本文を書いた ", out)

    # ---- 降格の型別内訳（issue #150）----------------------------------------
    def _axes_row(self, plugin: str, calib: int = 2, **types) -> dict:
        d = {k: 0 for k in ("base_derived", "misread", "overstated_impact",
                            "miscategorized", "unknown")}
        d.update(types)
        return {"_plugin": plugin, "effort": "high", "measurement_gaps": [],
                "adversarial_verify": {"fired": True, "skip_reason": None, "gate_schema": 2,
                                       "calibration_schema": calib, "confirmed": 0, "refuted": 0,
                                       "uncertain": 0, "contested": 0,
                                       "severity_inflated": sum(d.values()),
                                       "inflated_axes": d}}

    def test_demote_types_are_broken_down_by_skill(self):
        """**非対称そのものが観測対象**なので skill を潰して合算しない（#150）."""
        self._events([self._axes_row("code-review:review", base_derived=8, misread=2),
                      self._axes_row("code-review:self-review", overstated_impact=1,
                                     miscategorized=1)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("反証 `severity_inflated` の型別内訳", out)
        self.assertIn("| review | 1 | 10 | 80% | 20% | 0% | 0% | 0% |", out)
        self.assertIn("| self-review | 1 | 2 | 0% | 0% | 50% | 50% | 0% |", out)

    def test_upstream_demotions_use_the_same_vocabulary(self):
        """上流（reviewer の閾値跨ぎ降格）と下流（反証）を同じ軸で並べて読む."""
        row = self._axes_row("code-review:review", base_derived=1)
        row["below_threshold_counts"] = {
            "blocker": 0, "critical": 0, "major": 0, "minor": 9,
            "demoted_types": {"base_derived": 0, "misread": 3, "overstated_impact": 0,
                              "miscategorized": 0, "unknown": 0}}
        self._events([row])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("上流降格（`## below-threshold` 跨ぎ）の型別内訳", out)
        self.assertIn("| review | 1 | 3 | 0% | 100% | 0% | 0% | 0% |", out)

    def test_demote_types_split_across_calibration_layers(self):
        """`miscategorized` の判別条件は版で変わるので層 2 と層 3 を合算しない（#150 / v2.90.0）.

        版を上げた目的が層別なのに、効果測定の主指標である型別内訳テーブルが層を混ぜると
        バンプが無意味になる。単一層のとき（他テスト）はキーを砕かず、2 層あるときだけ分割する.
        """
        self._events([self._axes_row("code-review:review", calib=2, miscategorized=7, base_derived=3),
                      self._axes_row("code-review:review", calib=3, miscategorized=1, base_derived=1)])
        out = self.run_script(RETRO, env=self._env()).stdout
        # 層 2（PR 398 世代・旧判別条件）と層 3（新判別条件）が別行に分かれる
        self.assertIn("| review/calib2 | 1 | 10 |", out)
        self.assertIn("| review/calib3 | 1 | 2 |", out)
        # 合算した「| review | 1 | 12 |」は出てはならない（同じキーの意味の違う値の混合）
        self.assertNotIn("| review | 1 | 12 |", out)

    def test_missing_breakdown_says_it_is_waiting(self):
        """黙ると「型は取れている」と読まれる（#131 と同じ型の誤読）."""
        self._events([self._verdict(2, 5) for _ in range(3)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("`inflated_axes` / `demoted_types` を持つサンプル待ち", out)
        self.assertNotIn("反証 `severity_inflated` の型別内訳", out)

    def test_no_verdict_sample_does_not_announce_waiting(self):
        """反証が 1 度も走っていない回まで待ち行を出さない（待ち行がノイズになる）."""
        self._events([{"effort": "high", "measurement_gaps": []} for _ in range(3)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertNotIn("`inflated_axes` / `demoted_types` を持つサンプル待ち", out)

    # ---- 体数 vs fleet 時間の相関（issue #151）------------------------------
    # `size_tier` は体数と fleet の**両方**を決めるので、層別しない相関は tier の効果を
    # 体数の効果として計上する。下の fixture は tier 内 r=0.000 / 層別なし r=0.944 で、
    # まさにその交絡だけを取り出したもの
    def _corr_rows(self, tier: str, base_agents: int, base_fleet: int, n: int = 12) -> list[dict]:
        return [{"effort": "high", "measurement_gaps": [], "size_tier": tier,
                 "duration_fleet_min": base_fleet + (i * 3) % 10,
                 "agents": {"reviewer": base_agents + i % 6}} for i in range(n)]

    def test_correlation_is_stratified_by_size_tier(self):
        """tier 内で無相関なら、層別なしの r が高くてもシグナルを出さない."""
        self._events(self._corr_rows("small", 2, 10) + self._corr_rows("large", 12, 100))
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("| small | 12 | 0.000 | 体数はレバーではない |", out)
        self.assertIn("| large | 12 | 0.000 | 体数はレバーではない |", out)
        self.assertIn("層別なしの r = 0.944", out, "参考値としての層別なしが消えている")
        self.assertIn("発火条件には使わない", out)
        self.assertNotIn("体数と fleet 時間の相関が tier 内で高い", self.signals(out))

    def test_finding_ledger_rows_do_not_overwrite_the_unstratified_r(self):
        """finding_ledger を持つ回があっても、層別なしの r が数値のまま出る（GitHub issue #702）.

        retro の最上位のループの変数が `r` だと、ループの後に `r` が最後の ledger の行（dict）になり、
        テキストは「層別なしの r」の行で TypeError で止まり、`--json` は `agents_fleet_r` に dict を黙って出す。
        finding_ledger のテストは相関の表に届くログを持たず、相関のテストは finding_ledger を持たないので、
        両方を持つログで見る。
        """
        rows = self._corr_rows("small", 2, 10) + self._corr_rows("large", 12, 100)
        ledger_row = {"report": "body", "kind": "implementation", "element": "code", "focus": "bug-detection",
                      "surface": "normal", "severity_declared": "MAJOR", "severity": "MAJOR",
                      "confidence_declared": 85, "confidence": 85, "verification": "unverified", "agreement": 1,
                      "evidence_declared": "traced", "evidence": "traced",
                      "trigger_declared": "path-shown", "trigger": "path-shown"}
        for row in rows[-2:]:
            row["finding_ledger"] = [dict(ledger_row)]
        self._events(rows)
        proc = self.run_script(RETRO, env=self._env())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("層別なしの r = 0.944", proc.stdout)
        # テキストは、修正前に TypeError で止まっていた行より後の節も出す
        self.assertIn("**区間の中央値**", proc.stdout)
        # --json は終了コードでは落ちないので、値の型まで見る
        self._events(rows)
        proc = self.run_script(RETRO, "--json", env=self._env())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        got = json.loads(proc.stdout)
        self.assertEqual(round(got["agents_fleet_r"], 3), 0.944)
        self.assertEqual(got["finding_ledger"]["runs"], 2)

    def test_strong_correlation_inside_a_tier_is_reported_but_never_warned(self):
        """層別で黙らせすぎない liveness — tier 内で高ければ**表と注記には出る**.

        **⚠️ には出さない**（GitHub issue #217 で再監視を終了）。この liveness は
        「層別しすぎて何も見えなくなっていないか」を守るためのもので、警告の有無ではない。
        """
        rows = [{"effort": "high", "measurement_gaps": [], "size_tier": "medium",
                 "duration_fleet_min": 10 + 3 * i, "agents": {"reviewer": 2 + i}}
                for i in range(12)]
        self._events(rows)
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("| medium | 12 | 1.000 | 高い（既知 / #217） |", out)
        self.assertIn("が 0.6 以上の層がある（medium r=1.00 n=12）", out)
        self.assertNotIn("体数と fleet 時間の相関が tier 内で高い", self.signals(out))

    def test_tier_at_exactly_the_minimum_is_judged(self):
        """`n == R_MIN_N` は判定する側（境界を 1 つ狭めると 10 件貯めても黙る）."""
        self._events(self._corr_rows("small", 2, 10, n=10))
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("| small | 10 | 0.232 | 体数はレバーではない |", out)
        self.assertNotIn("体数と壁時計の関係は判定しない", out)

    def test_correlation_exactly_at_the_strong_threshold_is_marked_strong(self):
        """`|r|` がちょうど `R_STRONG` なら「高い」側（`>` に狭めると閾値ちょうどが漏れる）.

        fixture は **r がちょうど 0.6 になる**ように作ってある（偏差平方和 100 / 100・
        積和 60 で `60/(10*10)`）。乱数で近い値を取ると境界を跨いだか分からない
        """
        agents = [13, 3, 13, 3, 8, 8, 8, 8, 8, 8]
        fleet = [27, 13, 19, 21, 20, 20, 20, 20, 20, 20]
        self._events([{"effort": "high", "measurement_gaps": [], "size_tier": "medium",
                       "duration_fleet_min": f, "agents": {"reviewer": a}}
                      for a, f in zip(agents, fleet)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("| medium | 10 | 0.600 | 高い（既知 / #217） |", out)
        self.assertIn("が 0.6 以上の層がある（medium r=0.60 n=10）", out)
        self.assertNotIn("体数と fleet 時間の相関が tier 内で高い", self.signals(out))

    def test_thin_tier_is_undecidable_rather_than_a_signal(self):
        """n < 10 の tier は r が 1.0 でも判定不能に倒す（単発点灯の防止）."""
        rows = [{"effort": "high", "measurement_gaps": [], "size_tier": "large",
                 "duration_fleet_min": 10 + 3 * i, "agents": {"reviewer": 2 + i}}
                for i in range(9)]
        self._events(rows)
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("| large | 9 | 1.000 | 判定不能（n < 10） |", out)
        self.assertIn("体数と壁時計の関係は判定しない", out)
        self.assertNotIn("体数と fleet 時間の相関が tier 内で高い", self.signals(out))


class FindingsClassValidationTest(ScriptTestBase):
    """`findings_class` の publish 側検証（v2.68.0）.

    **変異テストが炙り出したギャップ**: 検証を追加したのに回帰テストが 1 件も無く、
    `if fc is not None:` を `is None` に反転しても `total != sum` を `==` にしても
    テストスイートが緑のままだった。
    """

    def _payload(self, fc, counts=(0, 0, 3, 1)) -> dict:
        p = dict(BASE_PAYLOAD)
        for k, v in zip(("blocker_count", "critical_count", "major_count", "minor_count"), counts):
            p[k] = v
        if fc is None:
            p.pop("findings_class", None)
        else:
            p["findings_class"] = fc
        return p

    def test_matching_total_passes(self):
        r = self.publish(self._payload({"lint": 1, "test": 2, "judgement": 1}))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_total_mismatch_is_rejected(self):
        """合計が報告件数と合わなければ publish を止める（契約に強制力を与える）."""
        r = self.publish(self._payload({"lint": 1, "test": 1, "judgement": 0}))
        self.assertEqual(r.returncode, 1)
        self.assertIn("一致しない", r.stderr)
        self.assertEqual(self.events(), [])

    def test_non_integer_is_rejected(self):
        r = self.publish(self._payload({"lint": "1", "test": 2, "judgement": 1}))
        self.assertEqual(r.returncode, 1)
        self.assertIn("非負整数でない", r.stderr)

    def test_bool_is_rejected(self):
        """`isinstance(True, int)` は真なので bool を弾かないと合計計算が静かに狂う."""
        r = self.publish(self._payload({"lint": True, "test": 2, "judgement": 1}))
        self.assertEqual(r.returncode, 1)
        self.assertIn("非負整数でない", r.stderr)

    def test_missing_key_is_rejected(self):
        r = self.publish(self._payload({"lint": 1, "test": 3}))
        self.assertEqual(r.returncode, 1)
        self.assertIn("非負整数でない", r.stderr)

    def test_absent_field_is_allowed(self):
        """**フィールド自体が無い回は落とさない**（契約の範囲外まで publish を止めない）."""
        r = self.publish(self._payload(None))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_counts_missing_stops_before_the_sum_check(self):
        """件数フィールドが揃っていない回は突合に到達しない（#238 の欠測 fail-fast が先に止める）.

        `BASE_PAYLOAD` は #215 以降 4 つとも持つ（契約準拠）ので、**この経路は明示的に
        落として作る**。止まる理由が「合計の不一致」ではなく「欠測」と言われることを見る。
        """
        p = dict(BASE_PAYLOAD)
        for k in ("blocker_count", "critical_count", "major_count", "minor_count"):
            p.pop(k, None)
        p["findings_class"] = {"lint": 9, "test": 9, "judgement": 9}
        r = self.publish(p)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("報告件数が揃っていない", r.stderr)
        self.assertNotIn("findings_class の合計", r.stderr, "欠測なのに合計の不一致として止めている")

    def test_schema_marker_is_injected(self):
        self.publish(self._payload({"lint": 1, "test": 2, "judgement": 1}))
        self.assertEqual(self.last_payload()["findings_class"]["schema"], 1)


class BelowThresholdCountsValidationTest(ScriptTestBase):
    """`below_threshold_counts` の publish 側検証（GitHub issue #146）.

    **このフィールドの唯一の用途は分離**（本文を書いてから捨てた / 件数だけ返した）なので、
    `pre_adjust_counts` を超える値が 1 件でも混ざると分離そのものが意味を失う。
    `findings_class` と同じ位置・同じ流儀で fail-fast する契約をここで固定する。
    """

    def _payload(self, bt, pre=(0, 0, 3, 5)) -> dict:
        p = dict(BASE_PAYLOAD)
        p["pre_adjust_counts"] = dict(zip(("blocker", "critical", "major", "minor"), pre))
        if bt is None:
            p.pop("below_threshold_counts", None)
        else:
            p["below_threshold_counts"] = bt
        return p

    def test_within_pre_adjust_passes(self):
        r = self.publish(self._payload({"blocker": 0, "critical": 0, "major": 1, "minor": 5}))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_exceeding_pre_adjust_is_rejected(self):
        """再掲が元を超えるのは足し忘れか二重計上（定義上ありえない）."""
        r = self.publish(self._payload({"blocker": 0, "critical": 0, "major": 4, "minor": 5}))
        self.assertEqual(r.returncode, 1)
        self.assertIn("超えている", r.stderr)
        self.assertEqual(self.events(), [], "矛盾したサンプルを残さない")

    def test_equal_to_pre_adjust_passes(self):
        """**全部が閾値未満だった回**は等しくなる（境界を弾かない）."""
        r = self.publish(self._payload({"blocker": 0, "critical": 0, "major": 3, "minor": 5}))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_non_integer_is_rejected(self):
        r = self.publish(self._payload({"blocker": 0, "critical": 0, "major": "1", "minor": 5}))
        self.assertEqual(r.returncode, 1)
        self.assertIn("非負整数でない", r.stderr)

    def test_bool_is_rejected(self):
        """`isinstance(True, int)` は真なので、弾かないと比較が静かに通る."""
        r = self.publish(self._payload({"blocker": True, "critical": 0, "major": 1, "minor": 5}))
        self.assertEqual(r.returncode, 1)
        self.assertIn("非負整数でない", r.stderr)

    def test_missing_key_is_rejected(self):
        """0 件でもキーを省かせない（「無かった」と「数えなかった」を潰さない）."""
        r = self.publish(self._payload({"blocker": 0, "critical": 0, "major": 1}))
        self.assertEqual(r.returncode, 1)
        self.assertIn("非負整数でない", r.stderr)

    def test_absent_field_is_allowed_but_recorded_as_a_gap(self):
        """フィールドごと落ちた回は publish を止めないが、**欠測として可視化する**."""
        r = self.publish(self._payload(None))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("payload:below_threshold_counts",
                      self.last_payload().get("measurement_gaps", []))

    def test_pre_adjust_missing_skips_the_comparison(self):
        """`pre_adjust_counts` が揃っていない回は突合しない（型検証だけ効く）."""
        p = dict(BASE_PAYLOAD)
        p["pre_adjust_counts"] = {"blocker": 0, "critical": 0, "major": 1}
        p["below_threshold_counts"] = {"blocker": 0, "critical": 0, "major": 9, "minor": 9}
        r = self.publish(p)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_schema_marker_is_injected(self):
        self.publish(self._payload({"blocker": 0, "critical": 0, "major": 1, "minor": 5}))
        self.assertEqual(self.last_payload()["below_threshold_counts"]["schema"], 1)


class DemoteTypesValidationTest(ScriptTestBase):
    """降格の型別内訳の publish 側検証（GitHub issue #150）.

    **用途は打ち手の選択**（`base_derived` が支配的なら直すのは prompt の表現ではなく
    reviewer に渡る base 側の情報）。内訳が本体とずれると「型が取れなかった件」と
    「数え漏らした件」が混ざり、その切り分けが消える。
    """

    TYPES = ("base_derived", "misread", "overstated_impact", "miscategorized", "unknown")

    def _axes(self, **over) -> dict:
        d = {k: 0 for k in self.TYPES}
        d.update(over)
        return d

    def _payload(self, axes=None, inflated=2, demoted=None, below=(0, 0, 0, 4)) -> dict:
        p = dict(BASE_PAYLOAD)
        p["pre_adjust_counts"] = {"blocker": 0, "critical": 0, "major": 1, "minor": 9}
        p["below_threshold_counts"] = dict(zip(("blocker", "critical", "major", "minor"), below))
        if demoted is not None:
            p["below_threshold_counts"]["demoted_types"] = demoted
        av = dict(BASE_PAYLOAD["adversarial_verify"])
        av.update({"confirmed": 0, "refuted": 0, "uncertain": 0,
                   "severity_inflated": inflated, "contested": 0})
        if axes is not None:
            av["inflated_axes"] = axes
        p["adversarial_verify"] = av
        return p

    def test_matching_axes_total_passes(self):
        r = self.publish(self._payload(self._axes(base_derived=2), demoted=self._axes()))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.last_payload()["adversarial_verify"]["inflated_axes"]["base_derived"], 2)
        # **記録されている回に gap を立てない**（立てると retro が母集団から外し、
        # 内訳を書いた回ほど集計から消える）
        self.assertNotIn("payload:adversarial_verify.inflated_axes",
                         self.last_payload()["measurement_gaps"])

    def test_axes_total_mismatch_is_rejected(self):
        """合計が `severity_inflated` と合わなければ止める（型不明は `unknown` へ）."""
        r = self.publish(self._payload(self._axes(misread=1)))
        self.assertEqual(r.returncode, 1)
        self.assertIn("severity_inflated", r.stderr)
        self.assertEqual(self.events(), [])

    def test_unknown_bucket_absorbs_a_missing_axis(self):
        """軸が返らなかった件を捨てずに数える経路（合計は維持される）."""
        r = self.publish(self._payload(self._axes(base_derived=1, unknown=1)))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_missing_type_key_is_rejected(self):
        axes = self._axes(base_derived=2)
        axes.pop("unknown")
        r = self.publish(self._payload(axes))
        self.assertEqual(r.returncode, 1)
        self.assertIn("非負整数でない", r.stderr)

    def test_bool_is_rejected(self):
        """`isinstance(True, int)` は真なので、弾かないと合計が静かに狂う."""
        r = self.publish(self._payload(self._axes(base_derived=True, unknown=1)))
        self.assertEqual(r.returncode, 1)
        self.assertIn("非負整数でない", r.stderr)

    def test_absent_axes_is_allowed_but_recorded_as_a_gap(self):
        """内訳が要る回（降格が起きた回）の記録漏れは gap にする."""
        r = self.publish(self._payload(None))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("payload:adversarial_verify.inflated_axes",
                      self.last_payload()["measurement_gaps"])

    def test_no_inflated_verdict_does_not_raise_a_gap(self):
        """降格が 0 件の回まで gap にすると、記録漏れの信号がノイズに埋もれる."""
        self.publish(self._payload(None, inflated=0, below=(0, 0, 0, 0)))
        self.assertNotIn("payload:adversarial_verify.inflated_axes",
                         self.last_payload()["measurement_gaps"])

    def test_demoted_types_exceeding_below_threshold_is_rejected(self):
        """跨ぐ降格で落ちた分は `## below-threshold` に計上済み — 超えるのは二重計上."""
        r = self.publish(self._payload(self._axes(base_derived=2),
                                       demoted=self._axes(misread=5), below=(0, 0, 0, 4)))
        self.assertEqual(r.returncode, 1)
        self.assertIn("below_threshold_counts の合計", r.stderr)

    def test_absent_demoted_types_is_recorded_as_a_gap(self):
        self.publish(self._payload(self._axes(base_derived=2)))
        self.assertIn("payload:below_threshold_counts.demoted_types",
                      self.last_payload()["measurement_gaps"])

    def test_empty_below_threshold_does_not_raise_a_gap(self):
        self.publish(self._payload(self._axes(base_derived=2), below=(0, 0, 0, 0)))
        self.assertNotIn("payload:below_threshold_counts.demoted_types",
                         self.last_payload()["measurement_gaps"])


class FindingsClassSignalTest(ScriptTestBase):
    """`findings_class` シグナルの下限（v2.68.0 / 「1 回で点灯しない」が核）."""

    def _rows(self, n: int, per: dict) -> list[dict]:
        return [{"effort": "high", "measurement_gaps": [], "findings_class": dict(per, schema=1)}
                for _ in range(n)]

    def _write(self, rows: list[dict]) -> None:
        (self.root / ".claude").mkdir(exist_ok=True)
        (self.root / ".claude" / "events.jsonl").write_text(
            "\n".join(json.dumps({"ts": "2026-08-1%d T%02d:00:00Z".replace(" ", "") % (i // 24, i % 24),
                                   "plugin": "code-review:self-review",
                                   "event": "review:completed", "payload": r}, ensure_ascii=False)
                       for i, r in enumerate(rows)) + "\n", encoding="utf-8")

    def test_single_review_does_not_fire(self):
        """**指摘が何件あってもレビュー 1 回では点灯しない**（下限の単位が回数であること）."""
        self._write(self._rows(1, {"lint": 30, "test": 0, "judgement": 0}))
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertNotIn("lint で捕まる層", self.signals(out))

    def test_enough_reviews_and_findings_fire(self):
        self._write(self._rows(9, {"lint": 8, "test": 1, "judgement": 1}))
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("lint で捕まる層", out)

    def test_exactly_at_the_row_minimum_fires(self):
        """**下限ちょうどで点灯する**（`>=` を `>` に狭める変異を殺す境界テスト）."""
        self._write(self._rows(8, {"lint": 8, "test": 1, "judgement": 1}))
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("lint で捕まる層", out)

    def test_test_side_signal_at_the_row_minimum_fires(self):
        self._write(self._rows(8, {"lint": 1, "test": 8, "judgement": 1}))
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("回帰テストで捕まる層", out)

    def test_test_side_signal_does_not_fire_on_a_single_review(self):
        """test 側も**回数**の下限が効くこと（`and` を `or` に緩める変異を殺す）."""
        self._write(self._rows(1, {"lint": 0, "test": 30, "judgement": 0}))
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertNotIn("回帰テストで捕まる層", self.signals(out))

    def test_exactly_at_the_ratio_threshold_fires(self):
        """**しきい値ちょうど（55%）で点灯する**（`>=` を `>` に狭める変異を殺す）."""
        self._write(self._rows(11, {"lint": 11, "test": 5, "judgement": 4}))   # 11/20 = 55%
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("lint で捕まる層", self.signals(out))

    def test_just_below_the_ratio_does_not_fire(self):
        """**50% では点灯しない**（しきい値を実測ベースライン 43% 域まで下げる変異を殺す）."""
        self._write(self._rows(11, {"lint": 10, "test": 5, "judgement": 5}))   # 10/20 = 50%
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertNotIn("lint で捕まる層", self.signals(out))

    def test_below_the_ratio_does_not_fire(self):
        """ベースライン域（40%）でも点灯しないこと."""
        self._write(self._rows(9, {"lint": 4, "test": 3, "judgement": 3}))
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertNotIn("lint で捕まる層", self.signals(out))

    def test_schema_filter_is_currently_inert(self):
        """**版マーカー層別は現時点で何も除外しない**ことを表明する.

        `schema_of` は欠落・`0` を `1` に丸めるので `>= 1` は恒真。前方互換のフックとして
        正しいが、`dropped_schema: 0` を「層別が効いている」と読める形なので、
        **恒真であること自体をテストで固定**しておく（分類の定義を変えて 2 に上げたら
        このテストが落ちる＝そのとき初めて除外の挙動を書く）。
        """
        rows = [{"effort": "high", "measurement_gaps": [],
                 "findings_class": {"lint": 8, "test": 1, "judgement": 1, "schema": 0}}
                for _ in range(9)]
        self._write(rows)
        out = self.run_script(RETRO, "--json", env=self._env()).stdout
        fc = json.loads(out)["findings_class"]
        self.assertEqual(fc["dropped_schema"], 0, "schema 0 が除外されている（丸めの前提が変わった）")
        self.assertEqual(fc["n"], 9)

    def test_zero_findings_is_not_reported_as_missing(self):
        """**「指摘 0 件」と「未収録」を同一視しない**（`--json` だけ正しい状態を作らない）."""
        self._write(self._rows(3, {"lint": 0, "test": 0, "judgement": 0}))
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("n=3 回", out)
        self.assertNotIn("持つサンプルが 0 件", out)


class RetroGenerationRecallTest(RetroFixture):
    """検出・報告側の世代層別（GitHub issue #191）.

    #169 は世代キーを**コスト側だけ**に入れたため、報告 0 件率・歩留まり・反証 verdict は
    世代をまたいで累計されていた。実測で踏み下げの前後に大きな落差が出ており
    （`pre_adjust` の MAJOR 中央値 7 → 0 / 報告 0 件率 42% → 91%）、累計すると平均に
    埋もれる。**「安くなった」だけが見えて「効かなくなった」が見えない**非対称になる。
    """

    def _row(self, gen: str | None, pre_major: int | None, reported: int | None,
             calib: int = 2, inflated: int = 1) -> dict:
        """`reported=None` で**報告件数フィールドを 1 つも持たない回**（旧版 payload）を作る。
        `pre_major=None` で `pre_adjust_counts.major` の欠測を作る。"""
        r = {"effort": "high", "size_tier": "medium", "measurement_gaps": [],
             "severity_threshold": "MAJOR",
             "pre_adjust_counts": {"schema": 2, "blocker": 0, "critical": 0,
                                   "minor": 0},
             "adversarial_verify": {"fired": True, "skip_reason": None, "gate_schema": 2,
                                    "calibration_schema": calib, "confirmed": 1,
                                    "refuted": 0, "uncertain": 0,
                                    "severity_inflated": inflated, "contested": 0}}
        if pre_major is not None:
            r["pre_adjust_counts"]["major"] = pre_major
        if reported is not None:
            r["major_count"] = reported
        if gen is not None:
            r["models"] = self._models("claude-%s" % gen)
        return r

    def _layer_row(self, gen: str, fired: bool, reason: str | None = None) -> dict:
        """反証層の発火 / skip を持つ 1 回（世代つき）."""
        av = {"gate_schema": 2, "calibration_schema": 3, "fired": fired,
              "skip_reason": reason}
        if fired:
            av.update({"confirmed": 2, "refuted": 0, "uncertain": 0,
                       "severity_inflated": 1, "contested": 0})
        return {"effort": "high", "size_tier": "medium", "measurement_gaps": [],
                "models": self._models("claude-%s" % gen),
                "adversarial_verify": av}

    def test_dynamic_layer_firing_is_split_by_generation(self):
        """**動的層の発火率と skip 理由も世代で層別する**（#191 期待動作 1 の 3 項目目）.

        踏み下げの崩壊はここに最も鋭く出る — 上流の MAJOR がほぼゼロになると反証は
        `no-eligible-findings` で不発になる（実測: calib=3 の 7 件中 6 件）。累計だけだと
        「反証 7/13 = 54%」に見え、**ゲート幅が広すぎる**という別の是正先を指してしまう。
        """
        rows = [self._layer_row("opus-4-8", i == 4,
                                None if i == 4 else "no-eligible-findings")
                for i in range(7)]
        rows += [self._layer_row("opus-5", True) for _ in range(6)]
        self._events(rows)
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("反証 7/13", out, "前提: 累計では落差が見えない")
        self.assertIn("反証 / opus-4-8: 発火 1/7（14%） / skip: no-eligible-findings=6", out,
                      "踏み下げ側の不発が世代別に出ていない")
        self.assertIn("反証 / opus-5: 発火 6/6（100%）", out)

    def test_no_generation_breakdown_when_a_single_generation(self):
        """世代が 1 種なら内訳を出さない（本体の 1 行と同じ内容になる / no-op 行を足さない）."""
        self._events([self._layer_row("opus-5", True) for _ in range(4)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("反証 4/4", out, "前提: 本体の集計は出ている")
        self.assertNotIn("反証 / opus-5:", out, "世代 1 種なのに内訳行を出している")

    def test_no_breakdown_when_only_one_generation_reaches_the_layer(self):
        """**母集団は 2 世代でも、その層に 1 世代しか届かなければ内訳を出さない**.

        層のフィールド自体を持たない回（旧版 payload）は `layer_stats` の母集団に入らないので、
        `GEN_SPLIT` が真でも `by_gen` が 1 世代になりうる。そこで内訳を出すと本体の 1 行と
        同じ内容が 2 度並ぶ（`GEN_SPLIT` だけを条件にすると起きる）。
        """
        # 旧世代側は `adversarial_verify` を持たない = 層の母集団に入らないが、世代の
        # 種類数（`GEN_SPLIT`）には数えられる
        rows = [{"effort": "high", "size_tier": "medium", "measurement_gaps": [],
                 "models": self._models("claude-opus-4-8")} for _ in range(3)]
        rows += [self._layer_row("opus-5", True) for _ in range(4)]
        self._events(rows)
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("層別キーに含めている", out, "前提: 母集団は 2 世代（GEN_SPLIT が真）")
        self.assertIn("反証 4/4", out, "前提: 層の集計は出ている")
        self.assertNotIn("反証 / opus-5:", out,
                         "その層に 1 世代しか届いていないのに内訳行を出している")

    def test_the_generation_breakdown_sums_to_the_aggregate(self):
        """世代別の分母の合計が本体の `n` と一致する（母集団をずらさない）.

        ずれると読み手が原因を探すことになる。スコープ外スキップは本体でも内訳でも
        分母から外れる。
        """
        rows = [self._layer_row("opus-4-8", False, "no-eligible-findings") for _ in range(3)]
        rows += [self._layer_row("opus-5", True) for _ in range(2)]
        self._events(rows)
        d = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        adv = d["adversarial_verify"]
        self.assertEqual(sum(g["n"] for g in adv["by_gen"].values()), adv["n"])
        self.assertEqual(sum(g["fired"] for g in adv["by_gen"].values()), adv["fired"])

    def test_zero_report_rate_is_split_by_generation(self):
        """報告 0 件率を世代別に出す（recall の粗い代理）."""
        self._events([self._row("opus-5", 8, 3), self._row("opus-5", 7, 2),
                      self._row("opus-4-8", 0, 0), self._row("opus-4-8", 0, 0)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("報告 0 件率", out)
        rows = {l.split("|")[1].strip(): l for l in out.splitlines()
                if l.startswith("| opus-")}
        self.assertIn("0（0%）", rows["opus-5"], "Opus 5 側が 0 件率 0% になっていない")
        self.assertIn("2（100%）", rows["opus-4-8"], "4.8 側が 0 件率 100% になっていない")

    def test_yield_is_split_by_generation(self):
        """歩留まり（pre_adjust → 報告）の層別キーに世代が入る."""
        self._events([self._row("opus-5", 8, 3), self._row("opus-4-8", 0, 0)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("threshold=MAJOR/opus-5", out)
        self.assertIn("threshold=MAJOR/opus-4-8", out)

    def test_verdict_layers_are_split_by_generation(self):
        """反証 verdict の層キーに世代が入る（calib と世代の交絡を切る）."""
        self._events([self._row("opus-5", 8, 3, calib=2),
                      self._row("opus-4-8", 0, 0, calib=3)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("2/opus-5", out)
        self.assertIn("3/opus-4-8", out)

    def test_the_newest_layer_is_chosen_by_calibration_not_by_string_order(self):
        """層キーが複合文字列でも `calib` 最大の層を代表に取る.

        単純な `max()` だと辞書順で `unrecorded` が勝ち、**対策前の層を「最新」として
        扱ってしまう**。閾値比較（`>= CALIB_MIN`）も文字列では TypeError になる。
        """
        self._events([self._row(None, 8, 3, calib=1),          # unrecorded / 対策前
                      self._row("opus-5", 8, 3, calib=3)])     # 最新の層
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertNotIn("Traceback", out)
        self.assertIn("層 3/opus-5 を蓄積中", out,
                      "calib 最大の層が代表に選ばれていない")

    def test_a_single_generation_does_not_split_the_keys(self):
        """世代が 1 種しか無い母集団ではキーを割らない（既存の流儀を踏襲）."""
        self._events([self._row("opus-5", 8, 3), self._row("opus-5", 7, 2)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("threshold=MAJOR", out)
        self.assertNotIn("threshold=MAJOR/opus-5", out,
                         "1 世代しか無いのにキーを割っている")

    # ---- レビューで見つかった欠陥を pin する（#191 のセルフレビュー）----------

    def test_missing_report_counts_are_excluded_not_counted_as_zero(self):
        """報告件数フィールドを 1 つも持たない回を「報告 0 件」として数えない.

        **実データで陽性セルの 3/3 が偽陽性だった。** 0 件率は構造的に上振れし、
        しかも古い版ほど欠測が多いので「新しい世代ほど recall が落ちた」を機構が
        自分で作り出す（review-retro.sh の「0 件と欠測を潰さない」）。
        """
        self._events([self._row("opus-5", 8, 3), self._row("opus-5", 7, 2),
                      self._row("opus-5", 9, None)])          # 旧版 = 報告件数なし
        out = self.run_script(RETRO, env=self._env()).stdout
        line = [l for l in out.splitlines() if l.startswith("| opus-5")][0]
        self.assertIn("| 2 |", line, "欠測の回を母数に入れている")
        self.assertIn("0（0%）", line, "欠測を報告 0 件として数えている")
        self.assertIn("1 件は母数から外した", out, "除外件数を黙って落としている")

    def test_a_generation_with_only_missing_counts_gets_no_row(self):
        """全件が欠測の世代に n=0 の行を作らない（比率が 0/0 になる）."""
        self._events([self._row("opus-5", 8, 3), self._row("opus-4-8", 9, None)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertNotIn("| opus-4-8 |", out, "n=0 の行が出ている")

    def test_the_table_is_shown_for_a_single_generation(self):
        """世代が 1 種でも表を出す（平常状態で指標が消えると劣化を見る手段が無い）."""
        self._events([self._row("opus-5", 8, 0), self._row("opus-5", 7, 0)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("報告 0 件率", out, "世代 1 種で表が消えている")
        self.assertIn("2（100%）", out)

    def test_the_median_column_shows_its_own_denominator(self):
        """中央値の分母は行の n と違う（`pre_adjust_counts.major` の欠測がある）."""
        self._events([self._row("opus-5", 8, 3), self._row("opus-5", None, 2)])
        out = self.run_script(RETRO, env=self._env()).stdout
        line = [l for l in out.splitlines() if l.startswith("| opus-5")][0]
        self.assertIn("| 2 |", line)
        self.assertIn("n=1", line, "中央値の分母が併記されていない")

    def test_a_generation_without_any_pre_major_shows_a_dash(self):
        """`pre_adjust_counts.major` が全件欠測なら中央値欄はハイフン."""
        self._events([self._row("opus-5", None, 3), self._row("opus-5", None, 2)])
        out = self.run_script(RETRO, env=self._env()).stdout
        line = [l for l in out.splitlines() if l.startswith("| opus-5")][0]
        self.assertTrue(line.rstrip().endswith("| - |"), "欠測が数値に化けている: %s" % line)

    def test_every_qualifying_layer_is_counted(self):
        """条件を満たした層は**すべて**数える（代表 1 層だけ見ない）.

        層キーに世代が入って同じ calib に複数層が並ぶので、代表だけを見ると
        条件を満たした別世代が黙って落ちる。severity_inflated は ⚠️ から外した（#221 / #302）ので、
        外した件数（`signals_excluded.decided`）で見る。
        """
        rows = []
        for gen in ("opus-5", "opus-4-8"):
            for _ in range(10):
                rows.append(self._row(gen, 8, 3, calib=2, inflated=1))
        self._events(rows)
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        self.assertEqual(j["signals_excluded"]["decided"],
                         [{"signal": "severity_inflated", "layer": "2/opus-4-8"},
                          {"signal": "severity_inflated", "layer": "2/opus-5"}],
                         "片方の世代が落ちている")
        self.assertFalse([s for s in j["signals"] if "severity_inflated" in s])

    def test_the_split_table_matches_the_yield_table_granularity(self):
        """内訳（splits）の粒度を歩留まり（yields）に揃える.

        片方だけ割ると、隣り合う 2 表のどの行を分解した数字なのか対応付かない。
        """
        rows = []
        for gen in ("opus-5", "opus-4-8"):
            r = self._row(gen, 8, 3)
            r["below_threshold_counts"] = {"blocker": 0, "critical": 0,
                                           "major": 0, "minor": 5}
            rows.append(r)
        self._events(rows)
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("threshold=MAJOR/opus-5: n=1 / 本文を書いた", out)
        self.assertIn("threshold=MAJOR/opus-4-8: n=1 / 本文を書いた", out)

    def test_the_heading_does_not_claim_a_generation_split_when_there_is_none(self):
        """世代が 1 種のときは見出しで「× 世代で層別」と言わない（中身と矛盾する）."""
        self._events([self._row("opus-5", 8, 3), self._row("opus-5", 7, 2)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("（版マーカー × 閾値で層別", out)
        self.assertNotIn("版マーカー × 閾値 × 世代で層別", out)


class PreAdjustVocabTest(RetroFixture):
    """`pre_adjust_counts` の語彙違反（GitHub issue #203）.

    契約は `{blocker, critical, major, minor}`。`below_threshold_counts` には厳密な検証が
    あるのに **対になる `pre_adjust_counts` には無く**、契約外のキー（実データに
    `{threshold, pre_major, pre_minor}` の例がある）が素通りしていた。しかも `schema` は
    publish が無条件に注入するので、下流からは「旧版の回」と区別が付かない。
    結果、`pre_major: 11` ＝ MAJOR 11 件の検出が `pre.get("major")` → **0 として計上**される。
    """

    #: 実データにあった契約外のキー体系（2026-08-28T05:09:04Z）
    BAD_PRE = {"threshold": "MAJOR", "pre_major": 11, "pre_minor": 10}

    def _ok(self, major: int, reported: int, below: int = 0) -> dict:
        return {"effort": "high", "size_tier": "medium", "measurement_gaps": [],
                "severity_threshold": "MAJOR",
                "pre_adjust_counts": {"schema": 2, "blocker": 0, "critical": 0,
                                      "major": major, "minor": 0},
                "below_threshold_counts": {"blocker": 0, "critical": 0,
                                           "major": below, "minor": 0},
                "major_count": reported}

    def _bad(self) -> dict:
        r = self._ok(0, 0)
        r["pre_adjust_counts"] = dict(self.BAD_PRE, schema=2)
        r["below_threshold_counts"] = {"blocker": 0, "critical": 0, "major": 0, "minor": 10}
        return r

    def test_a_bad_vocab_run_is_excluded_from_the_yield(self):
        """**語彙違反を歩留まりの分母・分子に入れない**（実数が 0 として計上される）."""
        self._events([self._ok(10, 4), self._ok(10, 4), self._bad()])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("n=2 / 検出 20 → 報告 8", out, "語彙違反を歩留まりに混ぜている")
        self.assertIn("1 件は `pre_adjust_counts` の語彙が契約外で母集団から外した", out,
                      "除外を silent に落としている")

    def test_a_bad_vocab_run_is_excluded_from_the_split(self):
        """検出内訳からも外す。**混ぜると `本文を書いた` が負に振れる**（実測 -10）."""
        self._events([self._ok(10, 4, below=2), self._bad()])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertNotIn("本文を書いた -", out, "語彙違反由来の負値が残っている")
        self.assertIn("1 件は `pre_adjust_counts` の語彙が契約外で母集団から外した", out)

    def test_a_negative_written_shows_no_percentage(self):
        """**負の分母に百分率を出さない**（`pct(-10, -10)` は 100.0% を返す）.

        負値そのものは残す（0 に丸めると「捨てていない」と読める）。正当な負値は
        「手順 1 の後に走る層が足したぶん」で、語彙違反は上で母集団から外してある。
        """
        # `below` が `pre` を超える形は publish が落とすので、集計側だけを直接叩く
        r = self._ok(0, 0)
        r["below_threshold_counts"] = {"blocker": 0, "critical": 0, "major": 0, "minor": 5}
        self._events([r])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("本文を書いた -5", out, "前提: 負の written が出ている")
        self.assertIn("本文を書いてから捨てた: -5 件（-）", out,
                      "負の分母に百分率を出している")
        self.assertNotIn("-5 件（100.0%）", out)

    def test_a_zero_written_shows_no_percentage_either(self):
        """**分母 0 でも百分率を出さない**（`pct` のゼロガードが `0.0%` に化ける）.

        `written == 0` は「本文を書いた指摘が 1 件も無い」= 比率が定義できない状態。
        `0.0%` と出すと「書いたうち 0% を捨てた」と読め、`-`（判定不能）と区別が付かない。
        """
        r = self._ok(0, 0)
        r["pre_adjust_counts"] = {"schema": 2, "blocker": 0, "critical": 0,
                                  "major": 0, "minor": 5}
        r["below_threshold_counts"] = {"blocker": 0, "critical": 0, "major": 0, "minor": 5}
        self._events([r])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("本文を書いた 0（検出 5 − 件数のみ 5）", out, "前提: written が 0")
        self.assertIn("本文を書いてから捨てた: 0 件（-）", out, "分母 0 に百分率を出している")

    def test_the_remediation_hint_is_vocabulary_not_omission(self):
        """是正先が `payload:` の既定（記述漏れ）に落ちない（語彙違反は直し方が違う）."""
        rows = [dict(self._ok(1, 0),
                     measurement_gaps=["payload:pre_adjust_counts.vocab"]) for _ in range(6)]
        self._events(rows)
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("記述漏れではなく語彙違反", out, "既定の是正先に落ちている")


class RetroLayerTableCapTest(RetroFixture):
    """層別表の表示上限と省略の可視化（GitHub issue #198）.

    `effort × size_tier` と `1 体あたり cache_read` の 2 表は上位 8 層で切られていたが、
    **落とした層数も件数もどこにも出ていなかった**。切ると落ちるのは必ず n の小さい層 ＝
    **新しい世代**なので、世代交絡を消すための層別（#191）が新世代の観測を消していた
    （実測 n=108 で opus-5 が 2 表とも 0 行）。
    """

    def _row(self, effort: str, tier: str, gen: str, fleet: int) -> dict:
        return {"effort": effort, "size_tier": tier, "measurement_gaps": [],
                "duration_fleet_min": fleet,
                "agents": {"explorer": 2, "reviewer": 5},
                "models": {"schema": 1, "main": "claude-" + gen,
                           "main_distinct": ["claude-" + gen], "sub_distinct": []},
                "tokens": {"schema": 3, "window": "since-t0", "main_output_k": 100.0,
                           "sub_output_k": 200.0, "sub_cache_read_k": 7550.0,
                           "sub_agents": 2}}

    #: 上限（8 層）を超えるだけの層を作る effort × tier の組
    TIERS = [("high", "medium"), ("high", "small"), ("high", "large"),
             ("xhigh", "medium"), ("xhigh", "small"), ("xhigh", "large"),
             ("medium", "medium"), ("medium", "small"), ("low", "small")]

    def _population(self, old_gen: str = "opus-4-8", new_gen: str | None = "opus-5"):
        """旧世代を各層 n=5 で 9 層 + 新世代を n=1 で 1 層（新世代は必ず上限外に落ちる形）."""
        rows = []
        for i, (e, t) in enumerate(self.TIERS):
            rows += [self._row(e, t, old_gen, 20 + i) for _ in range(5)]
        if new_gen:
            rows.append(self._row("xhigh", "large", new_gen, 42))
        return rows

    def test_the_dropped_layers_are_reported(self):
        """**切ったら省略行を出す**（層数と件数の両方）.

        「どのログから何件採ったかは必ず出力する」という本スクリプトの流儀に、この 2 表だけが
        従っていなかった。母集団が言えないと「⚠️ が出たときだけ行動する」契約が成立しない。
        """
        self._events(self._population())
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("他 1 層（計 5 件）を省略", out, "省略を silent に落としている")

    def test_a_new_generation_survives_the_cap(self):
        """**世代ごとに最低 1 行は残す**（#198 の本題）.

        新世代は必ず n が小さいので、裸の上限では旧世代 9 層（各 n=5）に押し出されて
        表から丸ごと消える。世代比較のための層別が世代の観測を消しては本末転倒。
        """
        self._events(self._population())
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("| xhigh/large/opus-5 | 1 |", out,
                      "新世代の層が上限で落ちている（fleet 表）")
        self.assertIn("| xhigh/large/opus-5 | 1 | 3775 k |", out,
                      "新世代の層が上限で落ちている（1 体あたり cache_read 表）")

    def test_no_omission_note_when_nothing_is_dropped(self):
        """上限に収まる母集団では省略行を出さない（常時出ると読み飛ばされる）."""
        self._events([self._row("high", "medium", "opus-5", 20) for _ in range(3)])
        self.assertNotIn("を省略", self.run_script(RETRO, env=self._env()).stdout)

    def test_the_cap_still_applies_without_a_generation_split(self):
        """世代が 1 種のときも上限は効き、省略行は出る（救済だけが無効になる）.

        `GEN_SPLIT` が偽なら層別キーに世代が入らないので救済対象が無い。上限そのものは
        可読性のために残す。
        """
        self._events(self._population(old_gen="opus-4-8", new_gen=None))
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("1 種のみなので層別しない", out, "前提: 世代が 1 種")
        self.assertIn("他 1 層（計 5 件）を省略", out)
        self.assertNotIn("世代ごとの最低 1 行", out,
                         "世代を層別していないのに救済を名乗っている")


class RetroWaveSplitDenominatorTest(RetroFixture):
    """wave-split の分母と是正先（GitHub issue #192）.

    wave-split は measurement_gaps に積まれるが、**他の gap と母集団の意味が違う**。
    他は「フィールドが載っていたか」なので gap 保持者全体でよいが、wave-split は
    「wave 判定が成立した回」が母集団。全体を分母にすると比率が薄まり、実測 50% が
    18% に見えて閾値を下回っていた。

    **fixture は `agents` まで整合させること**（#200）。集計側は payload の
    `waves_expected` ではなく `agents` から**現行式で再計算**して判定するので、
    `waves_expected` だけ立てた fixture は再計算値（reviewer 層の 1 本のみ）で
    判定され、**テストが意図と違う形で通る / 落ちる**。
    """

    @staticmethod
    def _agents_for(expected: int) -> dict:
        """再計算後の期待本数が `expected` になる `agents` を作る（#200）.

        reviewer 層の 1 本は常に見込まれるので、そこからの差分を層で埋める。
        """
        assert 1 <= expected <= 3, "この構成で作れるのは 1〜3 本"
        a = {"reviewer": 3}
        if expected >= 2:
            a["explorer"] = 2
        if expected >= 3:
            a["verify"] = 1
        return a

    def _run(self, waves: int, expected: int, gaps: list[str],
             agents: int = 3) -> dict:
        return {"effort": "high", "size_tier": "medium", "measurement_gaps": gaps,
                "agents": self._agents_for(expected),
                "dispatch": {"schema": 3, "agents": agents, "waves": waves,
                             "wave_sizes": [1] * waves, "max_solo_run": 1,
                             "max_inter_wave_sec": 60, "span_sec": 120,
                             "verdict": "layered", "waves_expected": expected}}

    def test_a_non_dict_agents_does_not_crash_retro(self):
        """**異形ログの非 dict `agents` で retro が沈黙死しない**（GitHub issue #200 のセルフレビュー）.

        retro は `--logs` で他マシン・他リポジトリのログも読むので `agents` が dict である
        保証は無い。`(agents or {}).get(...)` は truthy な非 dict で AttributeError になり、
        末尾の無条件 `exit 0` が例外を握って**出力 0 行・終了コード 0**（＝「該当なし」と
        区別がつかない沈黙死）に倒れる。`agents_dict` で正規化して防ぐ。
        """
        broken = self._run(3, 2, ["wave-split"])
        broken["agents"] = ["explorer"]          # dict でない agents（違反も立っている回）
        self._events([broken] + [self._run(3, 2, ["wave-split"]) for _ in range(4)])
        r = self.run_script(RETRO, env=self._env())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("一括発行", r.stdout, "retro が途中で沈黙死している（出力が欠けている）")

    def test_the_signal_stays_silent_below_the_sample_floor(self):
        """`GAP_MIN_N = 5` の直下（n=4）では点灯しない（`>= 5` → `>= 4` 変異を殺す）."""
        self._events([self._run(3, 2, ["wave-split"]) for _ in range(4)])
        self.assertNotIn("一括発行の規約違反が",
                         self.run_script(RETRO, env=self._env()).stdout,
                         "下限直下の 4 件で点灯している")

    def test_the_denominator_is_the_number_of_judged_runs(self):
        """分母は wave 判定が成立した回（gap 保持者全体ではない）."""
        rows = [self._run(3, 2, ["wave-split"]), self._run(2, 2, [])]
        # 判定が成立しない回（dispatch を持たない）を混ぜても分母は増えない
        rows += [{"effort": "high", "measurement_gaps": ["t1"]} for _ in range(8)]
        self._events(rows)
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("判定できた 2 件中 1 件が規約違反", out)

    def test_a_run_missing_waves_expected_is_not_judged(self):
        """`waves` と `waves_expected` の**両方**が揃った回だけを判定対象にする.

        片方だけで判定成立とみなすと、期待本数が無いのに分母へ入る。
        """
        rows = [self._run(3, 2, ["wave-split"]) for _ in range(2)]
        half = self._run(3, 2, [])
        del half["dispatch"]["waves_expected"]          # 期待本数が載っていない回
        rows.append(half)
        self._events(rows)
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("判定できた 2 件中 2 件が規約違反", out,
                      "waves_expected の無い回を分母に入れている")

    def test_suppressed_runs_are_reported_not_silently_dropped(self):
        """agents-mismatch で判定を抑止された回を明示する.

        分母にも分子にも入らないので、黙って落とすと「守られている」と読まれる
        （#154 のコメントが求めた処理が実装されていなかった）。
        """
        # 抑止側の回は上限（7 本）以下にしておく（上限超過は #220 で違反へ移る）
        self._events([self._run(3, 2, ["wave-split"]),
                      self._run(3, 2, ["agents-mismatch"])])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("判定できた 1 件中 1 件が規約違反", out)
        self.assertIn("1 件は `agents-mismatch` で判定を抑止", out)
        self.assertIn("測れていない", out, "抑止を「守られた」と読ませない注記が無い")

    # ---- 上限超過は申告が壊れていても違反と確定する（GitHub issue #220） ------
    def test_a_mismatched_run_over_the_maximum_is_a_confirmed_violation(self):
        """全層起動の上限（8 本）を超えた回は `agents-mismatch` でも抑止しない（実測 `[1×14]`）."""
        self._events([self._run(9, 2, ["agents-mismatch"])]
                     + [self._run(2, 2, []) for _ in range(4)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("判定できた 5 件中 1 件が規約違反", out)
        self.assertIn("`agents-mismatch` の回で全層起動の上限を超過 1 件", out)
        self.assertNotIn("`agents-mismatch` で判定を抑止", out, "上限超過の回を抑止に残している")
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)["wave_split"]
        self.assertEqual((j["judged"], j["n"], j["suppressed"]), (5, 1, 0))
        self.assertEqual(j["kinds"].get("over-max"), 1)

    def test_a_mismatched_run_at_the_maximum_stays_suppressed(self):
        """ちょうど 8 本は正当な構成でも起こりうるので確定しない（境界を広げる変異を殺す）."""
        self._events([self._run(8, 2, ["agents-mismatch"])])
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)["wave_split"]
        self.assertEqual((j["judged"], j["n"], j["suppressed"]), (0, 0, 1))

    def test_the_maximum_is_compared_with_effective_waves(self):
        """捨てられた試行を除いた `waves_effective` で比べる（生の `waves` は再試行で膨らむ）."""
        row = self._run(10, 2, ["agents-mismatch"])
        row["dispatch"]["waves_effective"] = 3
        self._events([row])
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)["wave_split"]
        self.assertEqual((j["n"], j["suppressed"]), (0, 1), "再試行で膨らんだ本数で違反にしている")

    def test_the_verdict_is_recomputed_not_read_from_the_payload(self):
        """**判定は payload の `waves_expected` ではなく現行式の再計算**（GitHub issue #200）.

        `waves_expected` は publish 時点の式で焼き付くが**式の版マーカーが無い**ので、
        式を直しても過去のイベントは旧値のまま数え続けられ、**一度出た偽陽性が固定化する**
        （実測: `[6,10,4,1]` の回が #166 で解決済みの偽陽性なのに違反として残っていた）。
        """
        # 現行式なら 2 本（explorer + reviewer）＝ 実 2 本で違反にならない回に、
        # 旧式の値 1 が焼かれている形
        stale = self._run(2, 2, [])
        stale["dispatch"]["waves_expected"] = 1
        self._events([stale] + [self._run(3, 2, ["wave-split"]) for _ in range(4)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("判定できた 5 件中 4 件が規約違反", out,
                      "payload の旧い `waves_expected` で判定している")
        self.assertIn("1 件は payload の `waves_expected` と判定が食い違う", out,
                      "食い違いを黙って飲み込んでいる")

    def test_the_stale_note_is_absent_when_nothing_disagrees(self):
        """食い違いが無ければ注記も出さない（常時出ると注記が読み飛ばされる）."""
        self._events([self._run(3, 2, ["wave-split"]) for _ in range(5)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertNotIn("判定が食い違う", out)

    def test_a_single_explorer_leading_solo_is_a_layer_split_not_explorer(self):
        """explorer 1 体の先頭単独 wave は「explorer を 1 体ずつ」ではない（`>= 2` の境界）.

        explorer の 1 体ずつ発行は**2 体以上を別 wave に割った**形。explorer 1 体で先頭が
        単独 wave なのは通常の explorer wave であって、分割は別の層で起きている ＝「同一層の
        wave 分割」。閾値が `>= 1` に緩むとこれを explorer 型に誤分類する。
        """
        row = self._run(3, 2, ["wave-split"])
        row["agents"] = {"explorer": 1, "reviewer": 3}   # explorer ちょうど 1 体
        row["dispatch"]["wave_sizes"] = [1, 2, 4]         # 先頭が単独 wave・違反（3 > 2）
        self._events([row] + [self._run(2, 2, []) for _ in range(4)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("判定できた 5 件中 1 件が規約違反", out, "前提: この回だけが違反")
        self.assertIn("同一層の wave 分割 1 件", out)
        self.assertNotIn("explorer を 1 体ずつ発行", out,
                         "explorer 1 体を「1 体ずつ発行」に誤分類している")

    def test_the_violation_kinds_are_broken_out(self):
        """**違反の型ごとに件数を出す**（GitHub issue #200 の期待動作 3）.

        検知は #172 / #192 で整ったが、打ち手は型で違う（explorer を 1 体ずつ出したのか、
        同一層の wave が割れたのか）。層の割り当ては payload に無いので**推定**と名乗る。
        """
        # 先頭が単独 wave かつ explorer 2 体 → explorer 型 / 先頭が 2 体 → 層の分割型
        explorer_split = self._run(3, 2, ["wave-split"])
        explorer_split["dispatch"]["wave_sizes"] = [1, 1, 4]
        layer_split = self._run(3, 2, ["wave-split"])
        layer_split["dispatch"]["wave_sizes"] = [2, 2, 4]
        self._events([explorer_split] + [layer_split for _ in range(4)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("内訳（**推定**）: 同一層の wave 分割 4 件 / "
                      "explorer を 1 体ずつ発行 1 件", out)

    def test_a_non_list_wave_sizes_degrades_to_unknown(self):
        """`wave_sizes` がリストでない回で**型判定を諦める**（retro ごと落とさない）.

        retro は `--logs` で他マシン・他リポジトリのログも読むので、形の保証は無い。
        ガードが外れると添字アクセスで `TypeError` になり、**retro が出力 0 行 / 終了コード 0**
        で死ぬ（例外は python 側で起きるがシェルは `exit 0` する）。
        """
        broken = self._run(3, 2, ["wave-split"])
        broken["dispatch"]["wave_sizes"] = 3           # 数値（壊れた / 別実装のログ）
        empty = self._run(3, 2, ["wave-split"])
        empty["dispatch"]["wave_sizes"] = []
        self._events([broken, empty] + [self._run(3, 2, ["wave-split"]) for _ in range(3)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("判定できた 5 件中 5 件が規約違反", out, "retro が途中で死んでいる")
        self.assertIn("型不明", out, "型を判定できない回を既定の型に混ぜている")

    def test_the_signal_needs_the_sample_floor(self):
        """シグナル欄は `GAP_MIN_N = 5` ちょうどで点く（単発点灯の防止と両立させる）."""
        self._events([self._run(3, 2, ["wave-split"]) for _ in range(5)])
        self.assertIn("一括発行の規約違反が 100%",
                      self.run_script(RETRO, env=self._env()).stdout,
                      "下限ちょうどの回で点灯しない")

    def test_the_signal_needs_both_the_floor_and_the_ratio(self):
        """**件数と比率の両方**を要求する（片方だけで点くと 0 件でもシグナルが出る）."""
        self._events([self._run(2, 2, []) for _ in range(5)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("判定できた 5 件中 0 件が規約違反", out, "前提: 違反 0 件で判定は成立している")
        self.assertNotIn("一括発行の規約違反が", out, "違反 0 件でシグナルが点いている")

    def test_the_remediation_hint_is_not_the_default(self):
        """是正先が既定の「打点箇所の見直し」に落ちない（打点とは無関係）.

        シグナル欄は `GAP_MIN_N = 5`（単発点灯の防止）を要求するので、判定が成立する回を
        下限以上そろえる。
        """
        self._events([self._run(3, 2, ["wave-split"]) for _ in range(6)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("1 メッセージで一括発行", out)
        self.assertNotIn("打点箇所の見直しが要る", out, "既定の是正先に落ちている")
        # **「欠測」と呼ばない**（規約違反であって計測は取れている / #192）
        self.assertIn("一括発行の規約違反が 100%", out)
        self.assertNotIn("計測マーカー `wave-split` の欠測", out)


class RetroAgentFieldDenominatorTest(RetroFixture):
    """`agents` を版プロキシに使う分母と、その境界（GitHub issue #204）.

    ここは **`--json` にしか出ない数**で、本文には比率としてしか現れない。変異が 5 件
    生存していた区間で、どれも「分母が静かに入れ替わる」型の壊れ方をする — 母集団が
    反転しても出力の体裁は変わらず数字だけ動くので、目視では気づけない。
    """

    @staticmethod
    def _row(agents: dict | None = None, gaps: list[str] | None = None) -> dict:
        p = {"effort": "high", "size_tier": "medium",
             "measurement_gaps": [] if gaps is None else gaps}
        if agents is not None:
            p["agents"] = agents
        return p

    def _json(self) -> dict:
        r = self.run_script(RETRO, "--json", env=self._env())
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    # ---- round2（`agents.round2` のキー存在が版プロキシ / #127 と同型）---------

    def test_round2_scope_holds_only_runs_that_record_the_field(self):
        """分母は `agents.round2` を**記録している回**だけ.

        キーごと無い旧版を混ぜると「起動しなかった」と同じ扱いになり、発火率が構造的に
        薄まる。母集団が反転しても件数の体裁は変わらないので、**両側の件数を非対称に**
        して向きまで固定する。
        """
        self._events([self._row({"reviewer": 2}), self._row({"reviewer": 2}),
                      self._row({"reviewer": 2, "round2": 1})])
        out = self._json()
        self.assertEqual(out["round2_scope"], 1, "記録の無い旧版を分母に入れている")
        self.assertEqual(out["round2_fired"], 1)

    def test_round2_scope_drops_rereview_and_delta_runs(self):
        """他の動的層と同じく、再レビューと delta の回は round2 の分母に入れない（#313）."""
        re_run = dict(self._row({"round2": 1}), invocation={"via": "skill-tool", "parent": None, "rereview": True})
        delta = dict(self._row({"round2": 1}), review_scope={"schema": 1, "mode": "delta"})
        self._events([self._row({"round2": 0}), re_run, delta])
        out = self._json()
        self.assertEqual((out["round2_scope"], out["round2_fired"], out["round2_dropped_rereview"]), (1, 0, 2))
        self.assertIn("round2 0/1（再レビュー・delta で除外 2）", self.run_script(RETRO, env=self._env()).stdout)

    def test_round2_fired_counts_positive_values_only(self):
        """発火は「1 本以上起動した回」。0 本の回は分母に残して分子から外す."""
        self._events([self._row({"round2": 2}), self._row({"round2": 0})])
        out = self._json()
        self.assertEqual(out["round2_scope"], 2)
        self.assertEqual(out["round2_fired"], 1, "起動本数が正の回を数えていない")
        line = next(l for l in self.run_script(RETRO, env=self._env()).stdout.splitlines() if "**動的層の発火**" in l)
        self.assertTrue(line.endswith("round2 1/2"), "除外 0 件の回に除外の注記を付けている: " + line)

    # ---- explorer_waves（欠測率の生カウント）----------------------------------

    def test_have_explorer_waves_counts_runs_that_record_the_field(self):
        """`have_explorer_waves` は**フィールドを持つ回**。0 も「記録あり」に数える.

        打点が無くても 0 が必ず入るフィールドなので、値ではなく存在で数える。ここが
        反転すると欠測率の分母が旧版だけになる。
        """
        self._events([self._row({"reviewer": 2}), self._row({"reviewer": 2}),
                      self._row({"reviewer": 2, "explorer_waves": 0})])
        self.assertEqual(self._json()["measurement"]["have_explorer_waves"], 1,
                         "記録の無い旧版を「記録あり」と数えている")

    def test_two_waves_already_counts_as_split(self):
        """境界は「2 波以上」。3 波以上に狭めない（2 波が最頻の分割形）."""
        self._events([self._row({"explorer_waves": 1}), self._row({"explorer_waves": 2})])
        m = self._json()["measurement"]
        self.assertEqual(m["have_explorer_waves"], 2, "前提: どちらも記録はある")
        self.assertEqual(m["split_explorer_waves"], 1, "2 波を分割として数えていない")

    # ---- modern 側の explorer 起動回（健全性表示の分母）------------------------

    def test_a_single_explorer_run_is_in_the_health_denominator(self):
        """explorer を **1 体でも**起動した回は分母に入る（未起動だけを外す）.

        「該当なし」として外すのは 0 体の回だけ。1 体の回まで落とすと、explorer を絞った
        セッションの打点漏れが健全性表示から丸ごと消える。
        """
        self._events([self._row({"explorer": 0}), self._row({"explorer": 1})])
        m = self._json()["measurement"]
        self.assertEqual(m["modern_explorer_waves_scope"], 1,
                         "explorer 1 体の回を分母から落としている")
        self.assertEqual(m["modern_explorer_waves"], 1)


class RetroUnreachableWaitTest(RetroFixture):
    """達成不能な待ち行を明示する（GitHub issue #191 期待動作 2）."""

    def _v(self, gen: str, calib: int, total: int = 1) -> dict:
        r = {"effort": "high", "measurement_gaps": [],
             "models": self._models("claude-%s" % gen),
             "adversarial_verify": {"fired": True, "skip_reason": None, "gate_schema": 2,
                                    "calibration_schema": calib, "confirmed": total,
                                    "refuted": 0, "uncertain": 0,
                                    "severity_inflated": 0, "contested": 0}}
        return r

    def test_a_layer_present_in_only_one_generation_is_flagged(self):
        """対策後の層が 1 世代にしか無いとき、待つだけでは分離できないと出す."""
        self._events([self._v("opus-5", 2), self._v("opus-4-8", 3)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("にしか無い", out)
        self.assertIn("達成不能", out)

    def test_the_flag_counts_layers_of_the_same_calibration(self):
        """同じ calib の層を数える（別 calib を数えると判定が逆転する）.

        calib=2 が 1 世代・calib=3 が 2 世代にあるとき、最新層 calib=3 は
        両世代に存在するので**警告は出ない**。別 calib を数えると 1 件になり誤って出る。
        """
        self._events([self._v("opus-5", 2), self._v("opus-5", 3), self._v("opus-4-8", 3)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertNotIn("達成不能", out, "別 calib の層を数えている")

    def test_a_layer_present_in_both_generations_is_not_flagged(self):
        """両世代にサンプルがあるなら分離できるので警告を出さない."""
        self._events([self._v("opus-5", 3), self._v("opus-4-8", 3)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertNotIn("達成不能", out)


class RetroRerunTest(RetroFixture):
    """self-review の回し直しの節（GitHub issue #643）.

    #446 で入れた回し直しの上限が効いているかを、回数ごとの件数・上限に達した回・前の Step 7 で直した行が
    次の回の見直しに数えられなかった回の割合で読む。値の意味は orchestration-measurement.md `## 16` の `rerun`。
    """

    @staticmethod
    def _r(reruns, at_cap=False, prev=None) -> dict:
        r = {"effort": "high", "measurement_gaps": [],
             "rerun": {"schema": 1, "reruns": reruns, "max_reruns": 2, "at_cap": at_cap}}
        if prev is not None:
            r["rerun"]["prev_fix"] = prev
        return r

    def retro_json(self) -> dict:
        r = self.run_script(RETRO, "--json", env=self._env())
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)["rerun"]

    def test_no_rerun_rows_prints_no_target(self):
        self._events([{"effort": "high", "measurement_gaps": []}])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("**self-review の回し直し**: 判定対象なし（`rerun` を持つ回が 0 件）", out)

    def test_rerun_buckets_and_at_cap(self):
        self._events([self._r(0), self._r(0), self._r(1), self._r(2, True), self._r(3, True)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("（`rerun` を持つ回 n=5 / #643）: 回し直し 0 回 2・1 回 1・2 回以上 2 / 上限に達した回 2（40%）",
                      out)
        self.assertIn("前の Step 7 の結果: 判定対象なし", out)
        got = self.retro_json()
        self.assertEqual((got["n"], got["zero"], got["one"], got["two_plus"], got["at_cap"]), (5, 2, 1, 2, 2))

    def test_prev_fix_next_breakdown_and_unreviewed_ratio(self):
        left = {"next": "stop", "changed_lines": 12, "rereviewed": False}
        checked = {"next": "rerun", "changed_lines": 5, "rereviewed": True}
        skipped = {"next": "rerun", "changed_lines": 3, "rereviewed": False}
        nothing = {"next": "none", "changed_lines": 0, "rereviewed": False}
        old = {"next": "stop"}
        self._events([self._r(0, prev=left), self._r(1, prev=checked), self._r(0, prev=skipped),
                      self._r(0, prev=nothing), self._r(0, prev=old)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("前の Step 7 の結果（`prev_fix` n=5）: none 1・rerun 2・stop 2 / "
                      "直した行が次の回の見直しに数えられなかった回 2/4（50%）・判定できない 1 件", out)
        got = self.retro_json()
        self.assertEqual((got["left_unreviewed"], got["left_denom"], got["left_unknown"]), (2, 4, 1))

    def test_either_value_unusable_is_unknown(self):
        """`changed_lines` と `rereviewed` の片方だけが欠けた・型が違う回も「判定できない」に数える（GitHub issue #687）.

        両方欠けた回（上の `old`）だけでは、2 つの判定の `or` を `and` にした変異が生き残る。
        """
        rows = [{"next": "stop", "changed_lines": 0},
                {"next": "stop", "changed_lines": 0, "rereviewed": "no"},
                {"next": "rerun", "rereviewed": False},
                {"next": "rerun", "changed_lines": "3", "rereviewed": False}]
        self._events([self._r(0, prev=p) for p in rows])
        got = self.retro_json()
        self.assertEqual((got["left_unreviewed"], got["left_denom"], got["left_unknown"]), (0, 0, 4))

    def test_the_correlation_table_does_not_clobber_the_rerun_counts(self):
        """相関の表と `rerun` の両方を持つ入力で、retro が最後まで出る（GitHub issue #660）.

        相関の表のループ変数が回し直しの集計と同じ名前だと、モジュールの階層で上書きされ、
        回し直しの節が層の相関係数を dict として読んで TypeError で止まる（rc 2）。
        """
        rows = []
        for i in range(12):
            r = self._r(i % 3, at_cap=(i % 3 == 2))
            r.update({"size_tier": "small", "models": self._models("claude-opus-5"),
                      "agents": {"explorer": 0, "reviewer": 3 + i % 6, "specialist": 0,
                                 "round2": 0, "verify": 0},
                      "duration_fleet_min": 10 + (i % 6) * 8})
            rows.append(r)
        self._events(rows)
        res = self.run_script(RETRO, env=self._env())
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("**体数 vs fleet 時間の相関**", res.stdout, "前提の相関の表が出ていない")
        self.assertIn("（`rerun` を持つ回 n=12 / #643）: 回し直し 0 回 4・1 回 4・2 回以上 4 / "
                      "上限に達した回 4（33%）", res.stdout)
        got = self.retro_json()
        self.assertEqual((got["n"], got["zero"], got["one"], got["two_plus"], got["at_cap"]), (12, 4, 4, 4, 4))

    def test_malformed_rerun_is_not_counted(self):
        bad = [{"rerun": "x"}, {"rerun": {"reruns": True}}, {"rerun": {"reruns": "1"}},
               {"rerun": {"reruns": 1.5}}]
        rows = [dict({"effort": "high", "measurement_gaps": []}, **b) for b in bad]
        rows.append(self._r(0, prev={"next": "bogus", "changed_lines": 1, "rereviewed": False}))
        # list / dict の `next` は `in` に渡すと unhashable で集計全体が止まる（他のマシンのログ・壊れた行）
        rows.append(self._r(0, prev={"next": [], "changed_lines": 1, "rereviewed": False}))
        rows.append(self._r(0, prev={"next": {}, "changed_lines": 1, "rereviewed": False}))
        rows.append(self._r(1, at_cap="yes"))
        self._events(rows)
        got = self.retro_json()
        self.assertEqual((got["n"], got["zero"], got["one"], got["at_cap"], got["prev_fix"]["n"]),
                         (4, 3, 1, 0, 0))

    def test_the_section_raises_no_signal(self):
        self._events([self._r(2, True, prev={"next": "stop", "changed_lines": 9, "rereviewed": False})] * 10)
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("**self-review の回し直し**（", out)
        self.assertNotIn("回し直し", self.signals(out))


class RetroCalibrationRepresentativeTest(RetroFixture):
    """上流較正の代表層と世代の数え上げから `unrecorded` / `mixed` を外す（GitHub issue #251）.

    表の行は残す（v2.88.2 の判断は変えない）。問題は「代表を選ぶとき」と「世代を数えるとき」に
    世代欠測のバケツを 1 世代として扱っていたことで、版窓では欠測した 1 回が代表になり、
    「達成不能」の誤った ⚠️ が出ていた。
    """

    def _v(self, gen: str | None, calib: int = 3, total: int = 1, inflated: int = 0,
           fired: bool = True, skip: str | None = None) -> dict:
        av = {"fired": fired, "skip_reason": skip, "gate_schema": 2,
              "calibration_schema": calib}
        if fired:
            av.update({"confirmed": total - inflated, "refuted": 0, "uncertain": 0,
                       "severity_inflated": inflated, "contested": 0})
        r = {"effort": "high", "measurement_gaps": [], "adversarial_verify": av}
        if gen is not None:
            r["models"] = self._models("claude-%s" % gen)
        return r

    def _out(self) -> str:
        return self.run_script(RETRO, env=self._env()).stdout

    def test_unrecorded_with_more_verdicts_is_not_the_representative(self):
        """(a) 版窓 2.123.0 の型: 欠測側の verdict が多くても代表は既知世代."""
        self._events([self._v("opus-4-8", total=1), self._v(None, total=2)])
        out = self._out()
        self.assertIn("層 3/opus-4-8 を蓄積中", out)
        self.assertNotIn("3/unrecorded を蓄積中", out)
        self.assertIn("| 3/unrecorded |", out, "表の行は残す")
        # 世代不明の verdict だけを数える（既知世代の 1 件を混ぜない）
        self.assertIn("世代を記録できなかった回（unrecorded / mixed）: 1 回・2 verdict", out)

    def test_a_zero_verdict_generation_is_shown_instead_of_unrecorded_only(self):
        """(b) 版窓 2.128.0 の型: verdict を持つのが unrecorded だけで、既知世代は走ったが 0 件."""
        self._events([self._v(None, total=2)]
                     + [self._v("opus-5-5", fired=False, skip="no-eligible-findings")
                        for _ in range(3)]
                     + [self._v("opus-5-5", fired=False, skip="effort")])
        out = self._out()
        self.assertIn("層 3 で世代を記録できた verdict が 0 件", out)
        self.assertIn("opus-5-5 4 回（反証発火 0 回: no-eligible-findings 3 / effort 1）", out)
        self.assertIn("世代を記録できなかった回（unrecorded / mixed）: 1 回・2 verdict", out)
        self.assertNotIn("にしか無い", out)
        self.assertNotIn("3/unrecorded を蓄積中", out)

    def test_unrecorded_is_not_counted_as_another_generation(self):
        """(c) 両方に verdict があっても unrecorded は他世代に数えない（中身は同じ世代でありうる）."""
        self._events([self._v("opus-5", total=1), self._v(None, total=2)])
        out = self._out()
        self.assertIn("層 3 の verdict は世代 opus-5 にしか無い", out)
        self.assertIn("達成不能", out)

    def test_mixed_is_excluded_like_unrecorded(self):
        row = self._v("opus-5", total=5)
        row["models"] = self._models(None)          # main が混在（`mixed`）
        self._events([self._v("opus-4-8", total=1), row])
        self.assertIn("層 3/opus-4-8 を蓄積中", self._out())

    def test_a_tie_is_broken_deterministically(self):
        """同点を dict の挿入順で決めない（ログの並びで代表が入れ替わらない）."""
        outs = []
        for rows in ([self._v("opus-4-8"), self._v("opus-5")],
                     [self._v("opus-5"), self._v("opus-4-8")]):
            self._events(rows)
            outs.append([l for l in self._out().splitlines() if "を蓄積中" in l])
        self.assertEqual(outs[0], outs[1])
        self.assertTrue(outs[0], "前提: 蓄積中の行が出ている")

    def test_the_zero_verdict_line_also_appears_next_to_a_known_representative(self):
        """代表がいても、同じ層を走って verdict 0 件の世代は黙らせない（#131 の無言区間）."""
        self._events([self._v("opus-5", total=1),
                      self._v("opus-5-5", fired=False, skip="no-eligible-findings")])
        self.assertIn("層 3 を走ったが verdict 0 件の世代: opus-5-5 1 回", self._out())

    def test_the_latest_calibration_comes_from_runs_not_from_verdicts(self):
        """層 3 を走ったのが verdict 0 件の回だけでも、最新は層 3（層 2 を代表にしない）."""
        self._events([self._v("opus-5", calib=2, total=10, inflated=6) for _ in range(2)]
                     + [self._v("opus-5-5", fired=False, skip="effort")])
        out = self._out()
        self.assertIn("層 3 で世代を記録できた verdict が 0 件", out)
        self.assertIn("opus-5-5 1 回（反証発火 0 回: effort 1）", out)
        self.assertNotIn("層=2", self.signals(out))
        self.assertNotIn("決定済み", out, "最新でない層 2 を外した件数に数えている")

    def test_a_single_generation_population_lists_its_zero_verdict_runs(self):
        """世代が 1 種の母集団でも「verdict 0 件の世代」を数える（層キーは割られていない）."""
        self._events([self._v("opus-5", calib=2), self._v("opus-5", fired=False, skip="effort")])
        self.assertIn("層 3 を走ったが verdict 0 件の世代: opus-5 1 回（反証発火 0 回: effort 1）",
                      self._out())

    def test_a_generation_with_verdicts_is_not_listed_as_zero(self):
        self._events([self._v("opus-5"), self._v("opus-5")])
        self.assertNotIn("verdict 0 件の世代", self._out())

    def test_a_fired_run_without_verdicts_is_counted_as_fired(self):
        """発火したのに verdict が 0 件の回を「発火していない」と区別する."""
        fired_empty = self._v("opus-5-5", total=0)
        self._events([self._v("opus-5"), fired_empty])
        self.assertIn("opus-5-5 1 回（反証発火 1 回）", self._out())

    def test_unknown_verdicts_are_counted_only_in_the_latest_layer(self):
        """旧較正の層の unrecorded の verdict を足し込まない."""
        self._events([self._v(None, calib=2, total=50), self._v(None, total=2),
                      self._v("opus-5", total=1)])
        self.assertIn("世代を記録できなかった回（unrecorded / mixed）: 1 回・2 verdict", self._out())

    def test_no_known_run_in_the_latest_layer_is_said_as_such(self):
        """最新の層を既知世代が 1 回も走っていないときは、発火の有無ではなくそう言う."""
        self._events([self._v("opus-5", calib=2), self._v(None, total=2)])
        out = self._out()
        self.assertIn("層 3 を走った回のうち世代を記録できたものは 0 件", out)
        self.assertNotIn("発火していない", out)

    def test_an_unknown_generation_layer_does_not_ring(self):
        """節が「効果判定に使わない」と言う世代不明の層で ⚠️ を鳴らさない."""
        self._events([self._v(None, total=10, inflated=6) for _ in range(3)]
                     + [self._v("opus-5", total=1)])
        out = self._out()
        self.assertIn("効果判定に使わない", out)
        self.assertNotIn("severity_inflated が", self.signals(out))
        self.assertNotIn("決定済み", out, "世代不明の層を外した件数に数えている")

    def test_a_known_low_calibration_layer_with_more_verdicts_loses_to_the_latest(self):
        """代表は calib 優先（対抗馬が既知世代でも、verdict の多い古い層を選ばない）."""
        self._events([self._v("opus-4-8", calib=1, total=8), self._v("opus-5", total=1)])
        self.assertIn("層 3/opus-5 を蓄積中", self._out())

    def test_severity_inflated_does_not_count_an_older_calibration(self):
        """提案 3: 最新より古い calib の層は数えない（⚠️ から外した後も、外した件数の数え方は同じ / #302）."""
        old = [self._v("opus-5", calib=2, total=10, inflated=6) for _ in range(2)]
        new = [self._v("opus-5", calib=3, total=10, inflated=6) for _ in range(2)]
        self._events(old + new)
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        self.assertEqual(j["signals_excluded"]["decided"], [{"signal": "severity_inflated", "layer": "3"}])
        self.assertIn("旧較正", self._out())

    def test_severity_inflated_is_counted_when_the_older_one_is_the_latest(self):
        """最新の層が calib 2 なら数える（古いかどうかは母集団の最新と比べる）."""
        self._events([self._v("opus-5", calib=2, total=10, inflated=6) for _ in range(2)])
        out = self._out()
        self.assertNotIn("severity_inflated が", self.signals(out))
        self.assertIn("決定済み 1 件", out)
        self.assertNotIn("旧較正", out, "古い層が無いのに注記を出している")

    def test_the_older_calibration_note_names_layers_below_the_latest(self):
        """境界: 最新が層 2（`CALIB_MIN` ちょうど）でも、層 1 を旧較正と言う."""
        self._events([self._v("opus-5", calib=1), self._v("opus-5", calib=2)])
        self.assertIn("層 1 は旧較正（この母集団の最新は層 2", self._out())

    def test_runs_without_a_skip_reason_are_counted_without_one(self):
        """`skip_reason` が無い / 空の不発回も走行には数え、理由の内訳には入れない."""
        bare = self._v("opus-5-5", fired=False)
        del bare["adversarial_verify"]["skip_reason"]
        self._events([self._v("opus-5", total=1), bare,
                      self._v("opus-5-5", fired=False, skip="")])
        self.assertIn("verdict 0 件の世代: opus-5-5 2 回（反証発火 0 回）", self._out())

    def test_a_pre_calibration_window_without_known_verdicts_names_the_layer(self):
        """層 1 しか無く、verdict を持つのが unrecorded だけでも「層 1 のみ」と層を言う."""
        self._events([self._v(None, calib=1, total=2),
                      self._v("opus-5", calib=1, fired=False, skip="effort")])
        self.assertIn("（現在は層 1 のみ = 対策前）", self._out())


class RetroExplicitLogsTest(ScriptTestBase):
    """`--logs` による複数ログの合算（GitHub issue #160）.

    **判断に足りるサンプル数は合算しないと出ない**（実測: 判定に `fired >= 15` を要求する
    シグナルがあるのに、1 リポジトリ単独では構造的に届かない）。合算そのものは 30 行の
    jq で書けるが、それを毎回手で組むと**母集団が記録に残らない**（#150 の「83 件」と
    #160 の「91 件」はどのファイルを拾ったか再現できない）。ここで測るのは
    ①複数ログを足せるか ②重複を落とすか ③**母集団を言えるか**の 3 点。
    """

    def write_log(self, rel: str, rows: list[dict], start: int = 0) -> Path:
        """`self.root` 配下の任意の位置にログを置く（別リポジトリの events.jsonl 相当）."""
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(
            json.dumps({"ts": "2026-08-%02dT00:00:00Z" % (start + i + 1),
                        "plugin": "code-review:self-review",
                        "event": "review:completed", "payload": r}, ensure_ascii=False)
            for i, r in enumerate(rows)) + "\n", encoding="utf-8")
        return path

    def base_rows(self, n: int) -> list[dict]:
        return [{"effort": "high", "size_tier": "medium", "measurement_gaps": []}
                for _ in range(n)]

    def retro(self, *args: str) -> str:
        res = self.run_script(RETRO, *args, env=self._env())
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    @staticmethod
    def shown(log: Path) -> str:
        """`<repo>/.claude/events.jsonl` の表示（リポジトリのパスを HMAC に伏せる）."""
        return "<repo sha=%s>/.claude/events.jsonl" % hmac8(os.path.realpath(log.parent.parent))

    def test_sums_events_across_logs(self):
        a = self.write_log("repo-a/.claude/events.jsonl", self.base_rows(2))
        b = self.write_log("repo-b/.claude/events.jsonl", self.base_rows(3), start=10)
        out = self.retro("--logs", str(a), str(b))
        self.assertIn("n=5", out)

    def test_reports_which_log_contributed_how_many(self):
        """**母集団を言えないと「⚠️ が出たときだけ行動する」契約が成立しない**."""
        a = self.write_log("repo-a/.claude/events.jsonl", self.base_rows(2))
        b = self.write_log("repo-b/.claude/events.jsonl", self.base_rows(3), start=10)
        out = self.retro("--logs", str(a), str(b))
        self.assertIn("ログ 2 本", out)
        self.assertIn("`%s` … 2 件" % self.shown(a), out)
        self.assertIn("`%s` … 3 件" % self.shown(b), out)
        self.assertNotEqual(self.shown(a), self.shown(b), "リポジトリが別なのに同じ表示になっている")

    def test_a_log_with_no_samples_is_still_listed(self):
        """0 件のログを黙って消さない（「見ていない」と「見たが 0 件」は別）."""
        a = self.write_log("repo-a/.claude/events.jsonl", self.base_rows(2))
        empty = self.write_log("repo-b/.claude/events.jsonl", [])
        out = self.retro("--logs", str(a), str(empty))
        self.assertIn("`%s` … 0 件" % self.shown(empty), out)

    def test_the_same_event_in_two_files_is_counted_once(self):
        """worktree へコピーされた events.jsonl は同一イベントを持つ（実測: 3 本が同じ 70 件）."""
        a = self.write_log("repo-a/.claude/events.jsonl", self.base_rows(3))
        copy = self.root / "wt" / ".claude" / "events.jsonl"
        copy.parent.mkdir(parents=True)
        copy.write_text(a.read_text(encoding="utf-8"), encoding="utf-8")
        out = self.retro("--logs", str(a), str(copy))
        self.assertIn("n=3", out)
        self.assertIn("重複イベント除外 3 件", out)
        self.assertIn("`%s` … 0 件" % self.shown(copy), out)

    def test_the_same_path_twice_is_read_once(self):
        """**合計が n を超える表示を作らない**。glob が重なるだけで起きる."""
        a = self.write_log("repo-a/.claude/events.jsonl", self.base_rows(3))
        out = self.retro("--logs", str(a), "./" + str(a.relative_to(self.root)))
        self.assertIn("n=3", out)
        self.assertIn("ログ 1 本（同一ファイルの重複指定 1 本を除外）", out)

    # ---- 計測ストア（サニタイズ済み）とローカルの生のログの合算 ----------------------
    def write_events(self, rel: str, events: list[dict]) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(dict({"event": "review:completed"}, **e), ensure_ascii=False)
                                + "\n" for e in events), encoding="utf-8")
        return path

    @staticmethod
    def raw_and_sanitized(i: int) -> tuple[dict, dict]:
        """同じイベントの生の行と、計測ストアのサニタイザが落とした行（`pr` を落とし、`machine_id` を
        label にし、語彙外の文字列を `other` に、`missing_coverage` は語ごとに `other` に置き換える）."""
        ts, plugin = "2026-08-%02dT00:00:00Z" % (i + 1), "code-review:self-review"
        raw = {"pr": "4%02d" % i, "machine_id": "AcmeCorp-host", "effort": "high", "size_tier": "medium",
               "measurement_gaps": [], "missing_coverage": ["reviewer:acme-internal-doc"],
               "meta_reviewer": {"fired": False, "skip_reason": "free text %d" % i}}
        san = {"machine_id": "m1", "effort": "high", "size_tier": "medium", "measurement_gaps": [],
               "missing_coverage": ["reviewer:other"],
               "meta_reviewer": {"fired": False, "skip_reason": "other"}}
        return ({"ts": ts, "plugin": plugin, "payload": raw},
                {"ts": ts, "plugin": plugin, "payload": san})

    def test_a_store_line_and_its_raw_line_are_one_event(self):
        """**計測ストアとローカルを合算しても二重に数えない**（キーは計測ストアの union と同じ `(ts, plugin)`）.

        以前はキーに payload 全体を含めていたので、`pr` を落とした行と生の行が別物として 2 回数えられた
        （実測: 生のデータで n=282 の組み合わせが 335 になった）。**生の側を採る**（`other` を層に入れない）
        """
        pairs = [self.raw_and_sanitized(i) for i in range(3)]
        store = self.write_events("review-metrics/events/m1.jsonl", [s for _, s in pairs])
        local = self.write_events("repo-a/.claude/events.jsonl", [r for r, _ in pairs])
        for order in ((store, local), (local, store)):
            with self.subTest(first=order[0].name):
                res = self.run_script(RETRO, "--logs", *map(str, order), "--json", env=self._env())
                self.assertEqual(res.returncode, 0, res.stderr)
                got = json.loads(res.stdout)
                self.assertEqual(got["n"], 3)
                self.assertEqual(got["sources_dropped_duplicates"], 3)
                self.assertEqual(got["sources_conflicting_duplicates"], 0)
                self.assertNotIn("食い違", res.stderr)
                by_path = {row["path"]: row["n"] for row in got["sources"]}
                self.assertEqual(by_path[self.shown(local)], 3, "生の側を採っていない")
                self.assertEqual(sum(by_path.values()), 3)

    def test_lines_that_disagree_are_counted_once_with_a_warning(self):
        """同じ `(ts, plugin)` で中身が食い違う行は**片方だけ**を数え、WARN と母集団行に件数を出す.

        採るのは計測ストアの union と同じ規則（正規形の JSON が長い方）で、`--logs` の並びに依存しない
        """
        ts, plugin = "2026-08-01T00:00:00Z", "code-review:self-review"
        short = {"effort": "high", "size_tier": "medium", "measurement_gaps": []}
        longer = {"effort": "low", "size_tier": "medium", "measurement_gaps": [], "agents": {"reviewer": 2}}
        a = self.write_events("repo-a/.claude/events.jsonl", [{"ts": ts, "plugin": plugin, "payload": short}])
        b = self.write_events("repo-b/.claude/events.jsonl", [{"ts": ts, "plugin": plugin, "payload": longer}])
        for order in ((a, b), (b, a)):
            with self.subTest(first=order[0].parent.parent.name):
                res = self.run_script(RETRO, "--logs", *map(str, order), "--json", env=self._env())
                self.assertEqual(res.returncode, 0, res.stderr)
                got = json.loads(res.stdout)
                self.assertEqual(got["n"], 1)
                self.assertEqual(got["sources_dropped_duplicates"], 1)
                self.assertEqual(got["sources_conflicting_duplicates"], 1)
                self.assertEqual({row["path"]: row["n"] for row in got["sources"]},
                                 {self.shown(a): 0, self.shown(b): 1}, "長い方を採っていない")
                self.assertIn("WARN: 同じ (ts, plugin) で中身の食い違う行が 1 件", res.stderr)
                self.assertIn("ts=%s plugin=%s 採用: %s / 不採用: %s"
                              % (ts, plugin, self.shown(b), self.shown(a)), res.stderr)
                self.assertNotIn(str(self.root), res.stderr, "WARN に生のパスを出している")
        out = self.retro("--logs", str(a), str(b))
        self.assertIn("重複イベント除外 1 件（うち中身の食い違い 1 件は片方を採用）", out)

    def test_only_the_machine_id_differs_is_not_a_disagreement(self):
        """`machine_id` はサニタイザが label に付け替えるので突合で見ない（WARN を出さない）."""
        ts, plugin = "2026-08-01T00:00:00Z", "code-review:self-review"
        rows = [{"ts": ts, "plugin": plugin, "payload": dict(self.base_rows(1)[0], machine_id=m)}
                for m in ("m1", "AcmeCorp-host")]
        a = self.write_events("repo-a/.claude/events.jsonl", rows[:1])
        b = self.write_events("repo-b/.claude/events.jsonl", rows[1:])
        res = self.run_script(RETRO, "--logs", str(a), str(b), "--json", env=self._env())
        got = json.loads(res.stdout)
        self.assertEqual((got["n"], got["sources_conflicting_duplicates"]), (1, 0))
        self.assertNotIn("食い違", res.stderr)

    def test_lines_without_a_timestamp_are_not_merged_by_plugin_alone(self):
        """`ts` の無い行は時刻でイベントを識別できないので、payload 全体で見る（別のイベントを 1 件に畳まない）."""
        plugin = "code-review:self-review"
        a = self.write_events("repo-a/.claude/events.jsonl", [
            {"plugin": plugin, "payload": {"effort": "high"}},
            {"plugin": plugin, "payload": {"effort": "low"}}])
        copy = self.write_events("repo-b/.claude/events.jsonl", [{"plugin": plugin, "payload": {"effort": "high"}}])
        got = json.loads(self.retro("--logs", str(a), str(copy), "--json"))
        self.assertEqual(got["n"], 2)
        self.assertEqual((got["sources_dropped_duplicates"], got["sources_conflicting_duplicates"]), (1, 0))

    def test_json_carries_the_population(self):
        a = self.write_log("repo-a/.claude/events.jsonl", self.base_rows(2))
        b = self.write_log("repo-b/.claude/events.jsonl", self.base_rows(3), start=10)
        got = json.loads(self.retro("--logs", str(a), str(b), "--json"))
        self.assertEqual(got["n"], 5)
        self.assertEqual(got["sources"], [{"path": self.shown(a), "n": 2}, {"path": self.shown(b), "n": 3}])
        self.assertNotIn("warning", got)
        self.assertEqual(got["sources_dropped_duplicates"], 0)

    def test_flags_after_logs_are_still_parsed(self):
        """`--logs` は後続の非フラグ引数だけを取る（`--last` を食べない）."""
        a = self.write_log("repo-a/.claude/events.jsonl", self.base_rows(5))
        got = json.loads(self.retro("--logs", str(a), "--last", "2", "--json"))
        self.assertEqual(got["n"], 2)

    def test_an_unreadable_path_is_fatal(self):
        """**明示指定の誤りを「サンプルが少ない」に化けさせない**（exit 2 = 判定不能）."""
        res = self.run_script(RETRO, "--logs", str(self.root / "nope.jsonl"), env=self._env())
        self.assertEqual(res.returncode, 2)
        self.assertIn("読めない", res.stderr)

    # ---- 母集団の範囲を明示する（issue #173）--------------------------------
    def test_explicit_logs_do_not_get_the_scope_note(self):
        """`--logs` は利用者が範囲を決めているので注記を出さない（ノイズにしない）."""
        a = self.write_log("repo-a/.claude/events.jsonl", self.base_rows(2))
        out = self.retro("--logs", str(a))
        self.assertNotIn("母集団はこのリポジトリのログに限られている", out)
        self.assertNotIn("このリポジトリのログのみ", out)

    def test_explicit_logs_report_scope_in_json(self):
        a = self.write_log("repo-a/.claude/events.jsonl", self.base_rows(2))
        got = json.loads(self.retro("--logs", str(a), "--json"))
        self.assertEqual(got["sources_scope"], "explicit")


    def test_logs_without_a_value_is_fatal(self):
        res = self.run_script(RETRO, "--logs", env=self._env())
        self.assertEqual(res.returncode, 2)
        self.assertIn("パスが必要", res.stderr)

    def test_explicit_logs_replace_discovery(self):
        """**探索結果と混ぜない**（再現性のために「渡したものだけ」を見る）."""
        self.write_log(".claude/events.jsonl", self.base_rows(4))   # 探索で拾われる側
        a = self.write_log("repo-a/.claude/events.jsonl", self.base_rows(2))
        got = json.loads(self.retro("--logs", str(a), "--json"))
        self.assertEqual(got["n"], 2)
        self.assertEqual([r["path"] for r in got["sources"]], [self.shown(a)])

    def test_discovery_still_reports_its_source(self):
        """`--logs` を使わない既定の経路でも母集団は出す."""
        self.write_log(".claude/events.jsonl", self.base_rows(3))
        out = self.retro()
        self.assertIn("ログ 1 本", out)
        self.assertIn("`%s` … 3 件" % self.shown(self.root / ".claude" / "events.jsonl"), out)

    # ---- 母集団行のパスを伏せる（生のパスは `--show-paths` のときだけ）----------------
    def test_raw_paths_are_not_printed(self):
        """**母集団行は issue に貼られる**。リポジトリのパス（ホーム・リポジトリ名）を出さない."""
        a = self.write_log("AcmeCorp-app/.claude/events.jsonl", self.base_rows(2))
        for out in (self.retro("--logs", str(a)), self.retro("--logs", str(a), "--json")):
            self.assertIn(self.shown(a), out)
            self.assertNotIn("AcmeCorp-app", out)
            self.assertNotIn(str(self.root), out)
            self.assertNotIn("生のパスを出している", out)

    def test_show_paths_prints_raw_paths_behind_a_warning(self):
        """調査用の `--show-paths` は生のパスを出し、**出力の先頭**で公開先に貼らないと言う."""
        a = self.write_log("AcmeCorp-app/.claude/events.jsonl", self.base_rows(2))
        out = self.retro("--logs", str(a), "--show-paths")
        self.assertTrue(out.startswith("> ⚠️ **生のパスを出している（--show-paths）"), out[:200])
        self.assertIn("公開先に貼らない", out.splitlines()[0])
        self.assertIn("`%s` … 2 件" % a, out)
        got = json.loads(self.retro("--logs", str(a), "--show-paths", "--json"))
        self.assertEqual(next(iter(got)), "warning", "JSON の先頭に注記が無い")
        self.assertIn("公開先に貼らない", got["warning"])
        self.assertEqual(got["sources"], [{"path": str(a), "n": 2}])

    def test_show_paths_warns_on_an_empty_population_too(self):
        a = self.write_log("repo-a/.claude/events.jsonl", self.base_rows(1))
        out = self.retro("--logs", str(a), "--show-paths", "--since", "2099-01-01")
        self.assertTrue(out.startswith("> ⚠️ **生のパスを出している"), out[:200])
        self.assertIn("対象サンプルが 0 件", out)
        self.assertIn("`%s` … 0 件" % a, out)
        got = json.loads(self.retro("--logs", str(a), "--show-paths", "--since", "2099-01-01", "--json"))
        self.assertEqual(next(iter(got)), "warning")

    def test_store_files_are_shown_by_label_under_tilde(self):
        """計測ストアのファイル（旧 gist の `<hostname>.jsonl` を含む）は label のファイル名と `~` で出す."""
        home = self.root / "home"
        store = home / ".claude" / "review-metrics"
        own_raw = self.write_log(str((store / "retro-host.jsonl").relative_to(self.root)), self.base_rows(1))
        other_raw = self.write_log(str((store / "AcmeHost01.jsonl").relative_to(self.root)),
                                   self.base_rows(1), start=5)
        labeled = self.write_log(str((store / "events" / "m2.jsonl").relative_to(self.root)),
                                 self.base_rows(1), start=10)
        (self.review_config / "machine-label").write_text("m1\n", encoding="utf-8")
        env = stub_hostname_env(self._env(HOME=str(home)), self.root,
                                SHORT_HOSTNAME_STUB % ("retro-host", "retro-host"))
        res = self.run_script(RETRO, "--logs", str(own_raw), str(other_raw), str(labeled), env=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout
        self.assertIn("`~/.claude/review-metrics/m1.jsonl` … 1 件", out)
        self.assertIn("`~/.claude/review-metrics/m-%s.jsonl` … 1 件" % hmac8("AcmeHost01"), out)
        self.assertIn("`~/.claude/review-metrics/events/m2.jsonl` … 1 件", out)
        for raw in ("retro-host", "AcmeHost01", str(home)):
            self.assertNotIn(raw, out)

    def test_store_outside_home_keeps_its_absolute_dir(self):
        """`$HOME` の外にある計測ストアは dir をそのまま出す（`~` に置き換えるのは HOME 配下だけ）."""
        store = self.root / "elsewhere" / "review-metrics"
        log = self.write_log(str((store / "m3.jsonl").relative_to(self.root)), self.base_rows(1))
        res = self.run_script(RETRO, "--logs", str(log), env=self._env(HOME=str(self.root / "home")))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("`%s/m3.jsonl` … 1 件" % store, res.stdout)

    def test_look_alike_paths_are_not_taken_for_repos_or_stores(self):
        """`events.jsonl` でも `.claude/` 直下でなければリポジトリ扱いしない。`events/` でも計測ストアの下でなければ
        ストア扱いしない（どちらもファイル名ごと伏せる）."""
        for rel in ("logs/events.jsonl", "AcmeCorp/events/AcmeHost01.jsonl", "review-metrics/sub/m1.jsonl"):
            with self.subTest(rel=rel):
                log = self.write_log(rel, self.base_rows(1))
                out = self.retro("--logs", str(log))
                self.assertIn("`<log sha=%s>` … 1 件" % hmac8(str(log)), out)
                self.assertNotIn("AcmeCorp", out)

    def test_other_files_are_hidden_entirely(self):
        """`.claude/events.jsonl` でも計測ストアでもないファイルは名前ごと伏せる（名前に何が入るか分からない）."""
        log = self.write_log("AcmeCorp-merged.jsonl", self.base_rows(2))
        out = self.retro("--logs", str(log))
        self.assertIn("`<log sha=%s>` … 2 件" % hmac8(str(log)), out)
        self.assertNotIn("AcmeCorp", out)


class RetroProvenanceTest(ScriptTestBase):
    """retro の出力に計測の出所（集計した版・マシン / 母集団のマシン × 版）を必ず出す.

    **引用すれば出所が付いてくる形**にする — 要約されても先頭の 2 行が残れば、食い違った
    数字をどのマシン・どの版で測ったかが言える（#220 の 51 件 / 42 件）.
    """

    ROWS = [
        {"machine_id": "m1", "plugin_version": "2.10.0"},
        {"machine_id": "m1", "plugin_version": "2.9.0"},
        {"machine_id": "m1", "plugin_version": "2.10.0"},
        # 件数が同じマシンは名前順。**挿入順を名前の逆にしておく**（挿入順のままでも通る並べ方を殺す）
        {"machine_id": "m3", "plugin_version": "2.10.0"},
        {"machine_id": "m2", "plugin_version": "2.10.0"},
        {},                                   # 出所フィールドを持たない旧イベント
        {"machine_id": "", "plugin_version": 7},   # 空文字・非文字列も「未記録」に倒す
    ]

    def setUp(self) -> None:
        super().setUp()
        (self.review_config / "machine-label").write_text("m7\n", encoding="utf-8")
        self.env = stub_hostname_env(self._env(), self.root,
                                     SHORT_HOSTNAME_STUB % ("retro-host", "retro-host"))

    def _log(self, rows: list[dict]) -> Path:
        path = self.root / "logs" / "events.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(
            json.dumps({"ts": "2026-08-%02dT00:00:00Z" % (i + 1), "plugin": "code-review:self-review",
                        "event": "review:completed",
                        "payload": {"effort": "high", "size_tier": "medium",
                                    "measurement_gaps": [], **r}}, ensure_ascii=False)
            for i, r in enumerate(rows)) + "\n", encoding="utf-8")
        return path

    def _retro(self, *args: str) -> str:
        res = self.run_script(RETRO, *args, env=self.env)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def test_header_names_the_retro_version_and_machine(self):
        out = self._retro("--logs", str(self._log(self.ROWS)))
        self.assertIn("- **集計**: review-retro v%s @ `m7`" % plugin_version(), out)
        self.assertNotIn("retro-host", out)

    def test_population_is_broken_down_by_machine_and_version(self):
        """版は数値順で新しい方から（文字列順だと 2.9.0 が 2.10.0 の上に来る）。未記録は末尾."""
        out = self._retro("--logs", str(self._log(self.ROWS)))
        self.assertIn("- **マシン / 版**: `m1` 3 件（v2.10.0 2 / v2.9.0 1） / `m2` 1 件（v2.10.0 1）"
                      " / `m3` 1 件（v2.10.0 1） / `未記録` 2 件（版未記録 2）", out)

    def test_json_carries_the_provenance(self):
        got = json.loads(self._retro("--logs", str(self._log(self.ROWS)), "--json"))
        prov = got["provenance"]
        self.assertEqual(prov["retro_version"], plugin_version())
        self.assertEqual(prov["retro_machine_id"], "m7")
        self.assertEqual(prov["machines"][0],
                         {"machine_id": "m1", "n": 3,
                          "plugin_versions": [{"version": "2.10.0", "n": 2},
                                              {"version": "2.9.0", "n": 1}]})
        self.assertEqual([m["machine_id"] for m in prov["machines"]], ["m1", "m2", "m3", None])
        self.assertEqual(prov["machines"][-1],
                         {"machine_id": None, "n": 2, "plugin_versions": [{"version": None, "n": 2}]})

    def test_missing_provenance_gaps_point_to_their_own_fix(self):
        """出所の欠測は既定の「打点箇所の見直し」ではなく出所注入を指す（打点とは無関係）."""
        rows = [{"measurement_gaps": ["machine-id", "plugin-version"]} for _ in range(5)]
        sig = self.signals(self._retro("--logs", str(self._log(rows))))
        self.assertIn("計測マーカー `machine-id` の欠測が 100%（5/5）。publish 時にマシンの label を"
                      "決められなかった", sig)
        self.assertIn("計測マーカー `plugin-version` の欠測が 100%（5/5）。publish スクリプト自身の "
                      "`plugin.json` を読めなかった", sig)

    def test_a_missing_plan_points_to_the_skipped_step(self):
        """`plan` の欠測は打点ではなく plan を飛ばした手順を指す（GitHub issue #387）."""
        rows = [{"measurement_gaps": ["plan"], "plan_expected": True} for _ in range(5)]
        sig = self.signals(self._retro("--logs", str(self._log(rows))))
        self.assertIn("計測マーカー `plan` の欠測が 100%（5/5）。仕様ソースを "
                      "`plan-reviewers.sh plan` に探させずに進めた", sig)

    def test_the_plan_gap_rate_is_over_the_runs_judged_to_need_a_plan(self):
        """分母は `plan_expected` が true の回だけ。呼ばない回・判定できない回・旧版の回で薄めない."""
        rows = ([{"measurement_gaps": ["plan"], "plan_expected": True} for _ in range(5)]
                + [{"measurement_gaps": [], "plan_expected": v} for v in (False, None) for _ in range(20)]
                + [{"measurement_gaps": []} for _ in range(20)])
        sig = self.signals(self._retro("--logs", str(self._log(rows))))
        self.assertIn("計測マーカー `plan` の欠測が 100%（5/5）", sig)

    @staticmethod
    def _builtin_row(gaps: list[str], fired: bool | None = True, run: bool = True) -> dict:
        row = {"measurement_gaps": gaps}
        if fired is not None:
            row["builtin_review"] = {"fired": fired, "returned": {"important": 1, "pre_existing": 0, "nit": 0}}
        if run:
            row["builtin_run"] = {"schema": 1, "invoked": "builtin-not-invoked" not in gaps}
        return row

    def test_a_skipped_builtin_review_points_to_the_wrapper_not_the_markers(self):
        """`builtin-not-invoked` は打点ではなく中核の飛ばしを指す（GitHub issue #691）."""
        rows = [self._builtin_row(["builtin-not-invoked"]) for _ in range(5)]
        sig = self.signals(self._retro("--logs", str(self._log(rows))))
        self.assertIn("組み込みの層の手順外 `builtin-not-invoked` が 100%（5/5）。組み込みの "
                      "`/code-review` を起動せずに進めた", sig)
        self.assertNotIn("計測マーカー `builtin-not-invoked`", sig)

    def test_the_builtin_gaps_need_five_runs_since_the_builtin_core(self):
        """分母は `builtin_run` を持つ self-review の回だけ。4 回では点かず、#691 より前の回で薄めない."""
        rows = [self._builtin_row(["builtin-not-invoked"]) for _ in range(4)]
        sig = self.signals(self._retro("--logs", str(self._log(rows))))
        self.assertNotIn("`builtin-not-invoked`", sig)
        rows = ([self._builtin_row(["builtin-not-invoked"]) for _ in range(5)]
                + [{"measurement_gaps": []} for _ in range(30)])
        sig = self.signals(self._retro("--logs", str(self._log(rows))))
        self.assertIn("組み込みの層の手順外 `builtin-not-invoked` が 100%（5/5）", sig)

    def test_the_builtin_deviation_fires_at_twenty_percent(self):
        """手順外のシグナルは 20% ちょうどで点く（1/5）."""
        rows = [self._builtin_row(["builtin-not-invoked"])] + [self._builtin_row([]) for _ in range(4)]
        sig = self.signals(self._retro("--logs", str(self._log(rows))))
        self.assertIn("組み込みの層の手順外 `builtin-not-invoked` が 20%（1/5）", sig)

    def test_the_builtin_deviation_count_is_shown_below_the_threshold(self):
        """分母が 5 回未満で ⚠️ に届かない回も、件数は「計測の健全性」に残る."""
        rows = [self._builtin_row(["builtin-not-invoked"]) for _ in range(3)] + [self._builtin_row([])]
        out = self._retro("--logs", str(self._log(rows)))
        self.assertIn("組み込みの層の手順外: 未起動 3 件（判定できた 4 件中）", out)

    def test_each_kind_of_run_since_the_builtin_core_counts_in_the_era(self):
        """`builtin_review` だけ・`builtin_run` だけ・gap だけの回を、それぞれ `payload:builtin_review` の分母に数える."""
        gap_only = [{"measurement_gaps": ["payload:builtin_review"]} for _ in range(2)]
        review_only = [self._builtin_row([], run=False) for _ in range(4)]
        run_only = [self._builtin_row([], fired=None) for _ in range(4)]
        sig = self.signals(self._retro("--logs", str(self._log(gap_only + review_only + run_only))))
        self.assertIn("計測マーカー `payload:builtin_review` の欠測が 20%（2/10）", sig)

    def test_the_relay_mismatch_rate_leaves_out_runs_that_reported_a_failure(self):
        """`builtin-relay-mismatch` は包む agent が ok を返した回（fired が真）だけを分母にする."""
        rows = ([self._builtin_row(["builtin-relay-mismatch"]) for _ in range(5)]
                + [self._builtin_row([], fired=False) for _ in range(30)])
        sig = self.signals(self._retro("--logs", str(self._log(rows))))
        self.assertIn("組み込みの層の手順外 `builtin-relay-mismatch` が 100%（5/5）。包む agent の戻り値の件数と", sig)

    def test_the_relay_mismatch_rate_leaves_out_runs_without_the_returned_counts(self):
        """payload の `returned` が無い回は publish が突合しないので、分母に入れない."""
        no_returned = [self._builtin_row([]) for _ in range(30)]
        for row in no_returned:
            del row["builtin_review"]["returned"]
        rows = [self._builtin_row(["builtin-relay-mismatch"]) for _ in range(5)] + no_returned
        sig = self.signals(self._retro("--logs", str(self._log(rows))))
        self.assertIn("組み込みの層の手順外 `builtin-relay-mismatch` が 100%（5/5）", sig)

    def test_the_relay_mismatch_rate_uses_the_compared_flag_from_publish(self):
        """publish が突合しなかった回（`relay_compared` が偽）と `builtin_run` の無い回は分母に入れない."""
        not_compared = [self._builtin_row([]) for _ in range(30)]
        for row in not_compared:
            row["builtin_run"]["relay_compared"] = False
        rows = ([self._builtin_row(["builtin-relay-mismatch"]) for _ in range(5)] + not_compared
                + [self._builtin_row([], run=False) for _ in range(30)])
        sig = self.signals(self._retro("--logs", str(self._log(rows))))
        self.assertIn("組み込みの層の手順外 `builtin-relay-mismatch` が 100%（5/5）", sig)

    def test_the_builtin_deviations_do_not_take_the_gap_slots(self):
        """手順外は欠測の上位 2 件枠に入らず、本物の欠測を締め出さない."""
        rows = [self._builtin_row(["builtin-not-invoked", "builtin-relay-mismatch", "tokens-sub", "diff-digest"])
                for _ in range(5)]
        sig = self.signals(self._retro("--logs", str(self._log(rows))))
        self.assertIn("計測マーカー `tokens-sub` の欠測", sig)
        self.assertIn("計測マーカー `diff-digest` の欠測", sig)
        self.assertIn("組み込みの層の手順外 `builtin-not-invoked`", sig)

    def test_review_runs_are_in_the_builtin_denominators(self):
        """review の中核も組み込みになったので（#712）、`builtin_run` を持つ review の回も分母に入れる."""
        rows = ([self._builtin_row(["builtin-not-invoked"]) for _ in range(5)]
                + [self._builtin_row([]) for _ in range(20)])
        log = self._log(rows)
        lines = log.read_text(encoding="utf-8").splitlines()
        lines[5:] = [l.replace("code-review:self-review", "code-review:review") for l in lines[5:]]
        log.write_text("\n".join(lines) + "\n", encoding="utf-8")
        sig = self.signals(self._retro("--logs", str(log)))
        self.assertIn("組み込みの層の手順外 `builtin-not-invoked` が 20%（5/25）", sig)

    def test_a_missing_builtin_review_points_to_both_publish_steps(self):
        """`payload:builtin_review` は控える Step が skill で違うので、両方の場所を示す（#712）."""
        rows = [self._builtin_row(["payload:builtin_review"], fired=None) for _ in range(5)]
        sig = self.signals(self._retro("--logs", str(self._log(rows))))
        self.assertIn("publish 節（self-review は Step 6.4、review は Step 7 の締めフロー 4）の `builtin_review` の記述漏れ", sig)
        self.assertNotIn("両 SKILL の publish 節", sig)

    def test_a_missing_builtin_review_is_rated_over_runs_since_the_builtin_core(self):
        """`payload:builtin_review` の分母も `builtin_run` を持つ回だけ（旧版の self-review の回で薄めない）."""
        rows = ([self._builtin_row(["payload:builtin_review"], fired=None) for _ in range(5)]
                + [{"measurement_gaps": []} for _ in range(30)])
        sig = self.signals(self._retro("--logs", str(self._log(rows))))
        self.assertIn("計測マーカー `payload:builtin_review` の欠測が 100%（5/5）", sig)

    def test_a_missing_builtin_review_counts_runs_without_builtin_run_on_both_sides(self):
        """transcript を引けず `builtin_run` が無い回も、分子と同じく分母に入れる（率が 100% を超えない）."""
        rows = ([self._builtin_row(["payload:builtin_review"], fired=None, run=False) for _ in range(5)]
                + [self._builtin_row([]) for _ in range(5)])
        sig = self.signals(self._retro("--logs", str(self._log(rows))))
        self.assertIn("計測マーカー `payload:builtin_review` の欠測が 50%（5/10）", sig)

    def test_a_missing_review_mode_is_rated_over_review_runs_only(self):
        """`payload:review_mode` は #387 以降の review だけに立つので、self-review・旧版の review の回で薄めない."""
        rows = ([{"measurement_gaps": ["payload:review_mode"], "plan_expected": None} for _ in range(5)]
                + [{"measurement_gaps": []} for _ in range(20)])
        log = self._log(rows)
        text = log.read_text(encoding="utf-8").replace("code-review:self-review", "code-review:review")
        log.write_text(text + "".join(
            json.dumps({"ts": "2026-09-01T00:00:%02dZ" % i, "plugin": "code-review:self-review",
                        "event": "review:completed", "payload": {"measurement_gaps": []}}) + "\n"
            for i in range(20)), encoding="utf-8")
        sig = self.signals(self._retro("--logs", str(log)))
        self.assertIn("計測マーカー `payload:review_mode` の欠測が 100%（5/5）", sig)

    # ---- 版で絞る（GitHub issue #210） ------------------------------------------
    def test_min_plugin_version_keeps_that_version_and_newer(self):
        """数値で比べ、ちょうどの版は残す。版なしの回は推測で入れない."""
        out = self._retro("--logs", str(self._log(self.ROWS)), "--min-plugin-version", "2.10.0")
        self.assertIn("review:completed n=4）", out)
        self.assertIn(" / 絞り込み: plugin_version 2.10.0 以上（版なし 2 件・それより古い 1 件を除外）", out)
        self.assertIn("- **マシン / 版**: `m1` 2 件（v2.10.0 2） / `m2` 1 件（v2.10.0 1） / `m3` 1 件（v2.10.0 1）",
                      out)

    def test_a_short_version_is_padded(self):
        """`2.10` は `2.10.0` と同じ（桁の違いで境界の回を落とさない）."""
        got = json.loads(self._retro("--logs", str(self._log(self.ROWS)),
                                     "--min-plugin-version", "2.10", "--json"))
        self.assertEqual(got["n"], 4)

    def test_last_applies_after_the_version_filter(self):
        """`--last N` は版で絞った後の直近 N 件（先に掛けると N 件に満たない）."""
        got = json.loads(self._retro("--logs", str(self._log(self.ROWS)),
                                     "--min-plugin-version", "2.10.0", "--last", "3", "--json"))
        self.assertEqual(got["n"], 3)
        self.assertEqual(got["provenance"]["filters"],
                         {"since": None, "last": 3, "min_plugin_version": "2.10.0",
                          "dropped_unversioned": 2, "dropped_older": 1})

    def test_a_malformed_version_is_fatal(self):
        """数字とドット以外を 0 に丸めると全件が残るので、判定不能（exit 2）で止める."""
        for bad in ("v2.10.0", "2.10.", "latest", ""):
            with self.subTest(bad=bad):
                res = self.run_script(RETRO, "--logs", str(self._log(self.ROWS)),
                                      "--min-plugin-version", bad, env=self.env)
                self.assertEqual(res.returncode, 2)
                self.assertIn("--min-plugin-version", res.stderr)

    def test_unusable_retro_version_is_reported_not_guessed(self):
        """retro 自身の plugin.json に使える版が無ければ「版不明」と出す（推測で埋めない）."""
        scripts = detached_plugin(self.root, {"version": ""})
        res = self.run_script(scripts / "review-retro.sh", "--logs", str(self._log(self.ROWS)),
                              env=self.env)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("- **集計**: review-retro 版不明 @ `m7`", res.stdout)
        # テキストでは空文字も「版不明」に見えるので、機械可読側で null に倒れていることまで見る
        res = self.run_script(scripts / "review-retro.sh", "--logs", str(self._log(self.ROWS)),
                              "--json", env=self.env)
        self.assertIsNone(json.loads(res.stdout)["provenance"]["retro_version"])

    def test_empty_population_still_reports_provenance(self):
        """0 件の回も出所は出す（「このマシン・この版で見たら 0 件だった」も引用される）."""
        log = self._log(self.ROWS)
        out = self._retro("--logs", str(log), "--since", "2099-01-01")
        self.assertIn("対象サンプルが 0 件", out)
        self.assertIn("- **集計**: review-retro v%s @ `m7`" % plugin_version(), out)
        got = json.loads(self._retro("--logs", str(log), "--since", "2099-01-01", "--json"))
        self.assertEqual(got["provenance"]["machines"], [])


class RetroMachineAliasTest(ScriptTestBase):
    """計測ストアに残る生の `machine_id`（label 導入前の `hostname -s`）を**表示の時点で**置き換える.

    ストアは append-only で過去行を書き換えないので、読み側が置き換えないと retro の出所行から
    生の hostname が公開 issue に出続ける（実測で公開 issue の該当の大半がこの経路だった）.
    """

    def setUp(self) -> None:
        super().setUp()
        self.env = stub_hostname_env(self._env(), self.root,
                                     SHORT_HOSTNAME_STUB % ("retro-host", "retro-host"))

    def _log(self, rows: list[dict]) -> Path:
        path = self.root / "logs" / "events.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(
            json.dumps({"ts": "2026-08-%02dT00:00:00Z" % (i + 1), "plugin": "code-review:self-review",
                        "event": "review:completed",
                        "payload": {"effort": "high", "size_tier": "medium",
                                    "measurement_gaps": [], **r}}, ensure_ascii=False)
            for i, r in enumerate(rows)) + "\n", encoding="utf-8")
        return path

    def _retro(self, rows: list[dict], *args: str) -> str:
        res = self.run_script(RETRO, "--logs", str(self._log(rows)), *args, env=self.env)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def test_this_machines_raw_hostname_joins_its_label(self):
        """自分の生の値は自分の label に合流する（同じマシンが 2 行に割れない）."""
        (self.review_config / "machine-label").write_text("m1\n", encoding="utf-8")
        rows = [{"machine_id": "retro-host", "plugin_version": "2.10.0"}] * 2 + \
               [{"machine_id": "m1", "plugin_version": "2.10.0"}]
        out = self._retro(rows)
        self.assertIn("- **マシン / 版**: `m1` 3 件（v2.10.0 3）", out)
        self.assertNotIn("retro-host", out)

    def test_other_raw_hostnames_become_salted_hmacs(self):
        """label の形でない他の生の値は `m-` + HMAC(自分の salt) に。テキストにも JSON にも生の値を出さない."""
        rows = [{"machine_id": "AcmeHost01", "plugin_version": "2.10.0"}] * 2
        alias = "m-" + hmac8("AcmeHost01")
        out = self._retro(rows)
        self.assertIn("`%s` 2 件" % alias, out)
        self.assertNotEqual(alias, "m-" + hashlib.sha256(b"AcmeHost01").hexdigest()[:8])
        got = self._retro(rows, "--json")
        self.assertEqual([m["machine_id"] for m in json.loads(got)["provenance"]["machines"]], [alias])
        for text in (out, got):
            self.assertNotIn("AcmeHost01", text)

    def test_the_default_label_and_the_raw_hostname_of_this_machine_merge(self):
        """label 未設定のマシンでは、既定 label と label 導入前の生の値が同じ 1 行になる."""
        own = "m-" + hmac8("retro-host")
        rows = [{"machine_id": "retro-host", "plugin_version": "2.10.0"},
                {"machine_id": own, "plugin_version": "2.10.0"}]
        out = self._retro(rows)
        self.assertIn("- **集計**: review-retro v%s @ `%s`" % (plugin_version(), own), out)
        self.assertIn("- **マシン / 版**: `%s` 2 件（v2.10.0 2）" % own, out)

    def test_a_label_set_later_absorbs_the_default_label_rows(self):
        """既定 label で publish した後に明示 label を置いても、同じマシンの行は明示 label にまとまる."""
        (self.review_config / "machine-label").write_text("m1\n", encoding="utf-8")
        rows = [{"machine_id": "m-" + hmac8("retro-host"), "plugin_version": "2.10.0"},
                {"machine_id": "m1", "plugin_version": "2.10.0"}]
        self.assertIn("- **マシン / 版**: `m1` 2 件（v2.10.0 2）", self._retro(rows))

    def test_retro_creates_the_salt_when_missing_and_keeps_aliases_stable(self):
        (self.review_config / "salt").unlink()
        rows = [{"machine_id": "AcmeHost01", "plugin_version": "2.10.0"}]
        first = self._retro(rows)
        salt = (self.review_config / "salt").read_text(encoding="ascii").strip()
        self.assertIn("`m-%s` 1 件" % hmac8("AcmeHost01", salt), first)
        self.assertEqual(self._retro(rows), first)

    def test_an_unsavable_salt_still_hides_raw_values(self):
        """salt を保存できない環境でも生の値は出さない（その実行の間だけの乱数で HMAC を取る）."""
        blocker = self.root / "not-a-dir"
        blocker.write_text("", encoding="utf-8")
        env = stub_hostname_env(self._env(CLAUDE_REVIEW_CONFIG_DIR=str(blocker / "cfg")), self.root,
                                SHORT_HOSTNAME_STUB % ("retro-host", "retro-host"))
        rows = [{"machine_id": "retro-host"}, {"machine_id": "AcmeHost01"}, {"machine_id": "AcmeHost01"}]
        res = self.run_script(RETRO, "--logs", str(self._log(rows)), env=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertRegex(res.stdout, r"\*\*マシン / 版\*\*: `m-[0-9a-f]{8}` 2 件（版未記録 2） / "
                                     r"`m-[0-9a-f]{8}` 1 件（版未記録 1）")
        for raw in ("retro-host", "AcmeHost01"):
            self.assertNotIn(raw, res.stdout)


class RetroScopeNoteTest(ScriptTestBase):
    """自動探索の回に**母集団の範囲**を明示する（GitHub issue #173）.

    読んだものだけを書くと「これが全部」と読まれる。実測では、プラグインを開発している
    リポジトリが最も母数を持たず（素の実行で n=2 / `--logs` 合算で n=99）、出力が
    「サンプル待ち」で埋まったため**判定可能なデータがあるのに 2 セッション判断が
    先送りされた**。探索は既定にしない（#160 の判断を維持）ので、消すのは誤読だけ。
    """

    def _write(self, rows: list[dict]) -> None:
        log = self.root / ".claude" / "events.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("\n".join(
            json.dumps({"ts": "2026-08-%02dT00:00:00Z" % (i + 1),
                        "plugin": "code-review:self-review",
                        "event": "review:completed", "payload": r}, ensure_ascii=False)
            for i, r in enumerate(rows)) + "\n", encoding="utf-8")

    def _retro(self, *args: str):
        # `run_script` は `cwd=self.root` 固定なので、自動探索は使い捨てリポジトリ側を見る
        res = self.run_script(RETRO, *args, env=self._env())
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def test_auto_discovery_says_the_population_is_this_repo_only(self):
        self._write([{"effort": "high", "size_tier": "medium", "measurement_gaps": []}
                     for _ in range(3)])
        out = self._retro()
        self.assertIn("このリポジトリのログのみ", out, "母集団の行に範囲が出ていない")
        self.assertIn("母集団はこのリポジトリのログに限られている", out)
        self.assertIn("--logs", out, "合算する手段を案内していない")
        self.assertIn("events.jsonl", out, "パス一覧の作り方を出していない")
        self.assertIn("公開先（issue・PR・gist・チャット）に貼らない", out)
        self.assertIn("リポジトリ名・PR 番号・ブランチ名・Linear ID を置き換える", out)

    def test_the_note_also_appears_when_there_are_no_samples(self):
        """**0 件の回が最も誤読されやすい**（「まだ回っていない」と読まれる）."""
        self._write([])
        out = self._retro()
        self.assertIn("母集団はこのリポジトリのログに限られている", out)

    def test_auto_discovery_reports_scope_in_json(self):
        self._write([{"effort": "high", "size_tier": "medium", "measurement_gaps": []}])
        got = json.loads(self._retro("--json"))
        self.assertEqual(got["sources_scope"], "this-repo")

    def test_the_note_is_not_gated_on_sample_count(self):
        """**閾値を置かない** — 下で黙る区間がまさに誤読の起きる帯になる.

        件数が多い回でも他リポジトリを含まないことは変わらないので、常に出す。
        """
        self._write([{"effort": "high", "size_tier": "medium", "measurement_gaps": []}
                     for _ in range(30)])
        out = self._retro()
        self.assertIn("n=30", out, "前提: 件数の多い母集団になっている")
        self.assertIn("母集団はこのリポジトリのログに限られている", out)


class WaveSplitTest(TranscriptFixture):
    """wave 本数の期待値との突合（一括発行違反の全層検出）.

    既存の 2 経路はどちらも一部しか見ていなかった:

    - `dispatch.verdict == "serial"` は**単独 wave 3 連続**を要求する → 「reviewer 5 体の
      うち 1 体だけ先に出した」型を取り逃す（実測: fleet span の 20% ＝ 9 分を失った回が
      `layered`（正常）判定だった）
    - `agents.explorer_waves` は explorer 層しか数えない

    規約（`orchestration-guide.md ## 0`）は全 agent に掛かるので、**層を同定せず
    既存フィールドの算術**で見る。`meta.json` の `description` による層分類は採らない —
    LLM の自由文で書式が安定せず（実測 25 セッションで大半が分類不能）、分類器は
    **静かに何も検出しない**方向に倒れる。
    """

    BASE = datetime(2026, 8, 18, 1, 0, 0)

    def epoch(self, off: int = 0) -> int:
        return int(self.BASE.replace(tzinfo=timezone.utc).timestamp()) + off

    def run_publish(self, payload: dict | None = None) -> dict:
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(1200))
        self.publish(payload, env=self.env_home())
        return self.last_payload()

    def agents(self, **over) -> dict:
        a = {"explorer": 1, "reviewer": 3, "verify": 1}
        a.update(over)
        return dict(BASE_PAYLOAD, agents=a)

    def test_a_split_layer_raises_the_gap(self):
        """reviewer が 2 wave に割れた形（実測 08-22 の型）を検出する."""
        self.write_transcript([[0], [100], [200, 210], [300]], base=self.BASE)
        p = self.run_publish(self.agents())
        self.assertEqual(p["dispatch"]["waves"], 4)
        self.assertEqual(p["dispatch"]["waves_expected"], 3)
        self.assertIn("wave-split", p["measurement_gaps"])

    def test_the_canonical_shape_is_not_flagged(self):
        """explorer → reviewer → 反証 は設計上正当（**偽陽性を出さない**）.

        ここが鳴ると「⚠️ が出たときだけ行動する」契約が壊れる。
        """
        self.write_transcript([[0], [100, 110, 120], [200]], base=self.BASE)
        p = self.run_publish(self.agents())
        self.assertEqual(p["dispatch"]["waves"], 3)
        self.assertNotIn("wave-split", p["measurement_gaps"])

    def test_round_two_is_allowed_extra_waves(self):
        """Round 2 の再起動は `## 8` で正当に wave を増やす（見込みに入れる）."""
        self.write_transcript([[0], [100], [200, 210], [300]], base=self.BASE)
        p = self.run_publish(self.agents(reviewer=2, round2=1))
        self.assertEqual(p["dispatch"]["waves_expected"], 5)
        self.assertNotIn("wave-split", p["measurement_gaps"])

    def test_meta_added_findings_expect_one_more_wave(self):
        """**meta 由来指摘の反証バッチは構造的な直列**（GitHub issue #166）.

        実運用で初めて `wave-split` が立った回（`[6,10,4,1]` / PR 398）が偽陽性だった。
        wave 4 は meta が足した指摘を反証にかけるバッチで、**meta の出力が存在しない
        時点では発行できない**。`meta_reviewer` は `agents` に計上しない契約なので、
        この 1 本は既存の式のどの項にも現れていなかった。
        """
        # meta 発火は `declared` に +1 されるので transcript も 6 体にする
        # （`agents-mismatch` が立つと wave 判定そのものが抑止される）
        self.write_transcript([[0], [100, 105], [200, 210], [300]], base=self.BASE)
        p = dict(self.agents(),
                 meta_reviewer={"fired": True, "skip_reason": None, "findings_added": 2})
        published = self.run_publish(p)
        self.assertNotIn("agents-mismatch", published["measurement_gaps"], "前提: 申告が揃っている")
        self.assertEqual(published["dispatch"]["waves"], 4)
        self.assertEqual(published["dispatch"]["waves_expected"], 4,
                         "meta が足した指摘の反証 wave を見込んでいない")
        self.assertNotIn("wave-split", published["measurement_gaps"])

    def test_meta_without_added_findings_does_not_raise_the_expectation(self):
        """`findings_added` 0 の回では増やさない（**見込み過多は検出漏れになる**）."""
        self.write_transcript([[0], [100, 105], [200, 210], [300]], base=self.BASE)
        p = dict(self.agents(),
                 meta_reviewer={"fired": True, "skip_reason": None, "findings_added": 0})
        published = self.run_publish(p)
        self.assertEqual(published["dispatch"]["waves_expected"], 3)
        self.assertIn("wave-split", published["measurement_gaps"],
                      "既知の違反を取り逃している")

    def test_an_unfired_meta_does_not_raise_the_expectation(self):
        """meta 未発火なら増やさない（`findings_added` が残っていても発火が優先）."""
        self.write_transcript([[0], [100], [200, 210], [300]], base=self.BASE)
        p = dict(self.agents(),
                 meta_reviewer={"fired": False, "skip_reason": "effort", "findings_added": 3})
        published = self.run_publish(p)
        self.assertEqual(published["dispatch"]["waves_expected"], 3)
        self.assertIn("wave-split", published["measurement_gaps"])

    def test_the_known_reviewer_split_is_still_caught_with_meta(self):
        """**判定そのものを緩めない**（#166 の補足）.

        v2.84.0 が拾った既知の違反（reviewer が単独 wave に割れる `[1,1,...]` 型）は
        meta と無関係なので、meta の項を足しても取り逃さない。
        """
        # 6 体 / 5 wave（[1,1,1,2,1]）に対し meta 込みの見込みは 4
        self.write_transcript([[0], [100], [200], [300, 310], [400]], base=self.BASE)
        p = dict(self.agents(),
                 meta_reviewer={"fired": True, "skip_reason": None, "findings_added": 2})
        published = self.run_publish(p)
        self.assertEqual(published["dispatch"]["waves_expected"], 4)
        self.assertIn("wave-split", published["measurement_gaps"],
                      "meta の項を足したせいで既知の違反を取り逃している")

    # ---- skeptic fallback の末尾単独 wave 控除（issue #172）--------------------
    def _skeptic(self, fired: bool = True) -> dict:
        return {"fired": fired, "skip_reason": None if fired else "no-surface",
                "attribution_schema": 2, "findings_added": 0}

    def test_a_self_reported_fallback_is_deducted_wherever_it_sits(self):
        """**実測 09-06T05:04 の `[3,1,3]`**（GitHub issue #216 / review / opus-5）.

        reviewer 3 → skeptic fallback 1 → 反証 3。位置判定は末尾が 3 体なので `tail=0` で
        控除できず違反にしていた。自己申告 `launch="fallback"` があれば位置を見ずに 1 本引く。
        """
        # reviewer 3 / skeptic 1 / 反証 3 = 7 体。申告は skeptic 込みで 7
        self.write_transcript([[0, 10, 20], [100], [200, 210, 220]], base=self.BASE)
        p = dict(self.agents(explorer=0, reviewer=3, verify=3),
                 recall_skeptic=dict(self._skeptic(), launch="fallback"))
        published = self.run_publish(p)
        self.assertNotIn("agents-mismatch", published["measurement_gaps"], "前提: 申告が揃っている")
        self.assertEqual(published["dispatch"]["wave_sizes"], [3, 1, 3])
        self.assertEqual(published["dispatch"]["waves_expected"], 3,
                         "自己申告の fallback を控除していない（位置で判定している）")
        self.assertNotIn("wave-split", published["measurement_gaps"])
        self.assertNotIn("payload:recall_skeptic.launch", published["measurement_gaps"])

    def test_a_self_reported_rider_is_not_deducted_even_at_the_tail(self):
        """相乗りは wave を増やさない — 末尾がたまたま単独でも控除しない（位置判定の残存限界①）.

        `[2,5,1]` は位置判定なら控除される形（下の `test_skeptic_fallback_tail_solo_wave_is_deducted`
        と同じ transcript）。申告が `rider` なら末尾の 1 体は skeptic ではないので、その wave は
        説明が付かず違反として残る。
        """
        self.write_transcript([[0, 10], [100, 110, 120, 130, 140], [200]], base=self.BASE)
        p = dict(self.agents(explorer=2, reviewer=5, verify=0),
                 recall_skeptic=dict(self._skeptic(), launch="rider"))
        published = self.run_publish(p)
        self.assertNotIn("agents-mismatch", published["measurement_gaps"], "前提: 申告が揃っている")
        self.assertEqual(published["dispatch"]["wave_sizes"], [2, 5, 1])
        self.assertEqual(published["dispatch"]["waves_expected"], 2,
                         "相乗りの申告があるのに末尾の単独 wave を控除している")
        self.assertIn("wave-split", published["measurement_gaps"])

    def test_skeptic_fallback_tail_solo_wave_is_deducted(self):
        """skeptic の fallback は**末尾の単独 wave**なので偽陽性（実測 08-24T05:40 / `[2,5,1]`）.

        `design-notes/triage-dynamic-gates.md ## 8.5` で reviewer 完了後の単独 1 体と規約で決まっている。
        """
        self.write_transcript([[0, 10], [100, 110, 120, 130, 140], [200]], base=self.BASE)
        p = dict(self.agents(explorer=2, reviewer=5, verify=0),
                 recall_skeptic=self._skeptic())
        published = self.run_publish(p)
        # **`agents-mismatch` が立つと wave 判定が抑止される** = 下の assertNotIn が
        # 理由の違うまま通る（空虚な pass）。前提を明示的に縛る
        self.assertNotIn("agents-mismatch", published["measurement_gaps"], "前提: 申告が揃っている")
        self.assertEqual(published["dispatch"]["wave_sizes"], [2, 5, 1])
        self.assertEqual(published["dispatch"]["waves_expected"], 3,
                         "末尾の単独 wave 1 本を控除していない")
        self.assertNotIn("wave-split", published["measurement_gaps"])

    def test_deduction_does_not_hide_a_leading_split(self):
        """**末尾が「唯一の」単独 wave のときだけ控除する**（実測 08-25T08:32 / `[1,1,6,1]`）.

        explorer 2 体が先頭で 2 wave に割れた**本物の違反**。控除で消してはならない。

        **fixture は実サンプルの記録 expected 3 を再現する**（`verify=1` を含む構成）。
        v2.91.0 の初版はこのテストを `verify=0`（= 基礎 expected 2）で組んでいたため、
        `sizes[-1] == 1` だけで控除する実装でも通ってしまい、**docstring が名指しした
        当のサンプルが実装で消えている**ことを検出できなかった（セルフレビューで発覚）。
        名指しした実測回を守るテストは、その回の**層構成まで**再現すること。
        """
        # explorer 1+1（分割）/ reviewer 6 / verify 1 = 9 体。skeptic 発火の +1 込みで
        # 申告も 9 に揃える（`agents-mismatch` が立つと wave 判定そのものが抑止される）
        self.write_transcript([[0], [100], [200, 210, 220, 230, 240, 250], [300]],
                              base=self.BASE)
        p = dict(self.agents(explorer=2, reviewer=5, verify=1),
                 recall_skeptic=self._skeptic())
        published = self.run_publish(p)
        self.assertNotIn("agents-mismatch", published["measurement_gaps"], "前提: 申告が揃っている")
        self.assertEqual(published["dispatch"]["wave_sizes"], [1, 1, 6, 1])
        self.assertEqual(published["dispatch"]["waves_expected"], 3,
                         "先頭に単独 wave が残っているのに控除している")
        self.assertIn("wave-split", published["measurement_gaps"],
                      "先頭の explorer 分割を末尾控除で消している")

    def test_a_verify_wave_after_the_skeptic_still_deducts(self):
        """**skeptic の後ろに反証 wave が付いても控除する**（実測 08-28T00:28 / `[2,5,1,1]`）.

        初版（v2.91.0）の条件は「末尾が**唯一の**単独 wave」だったので、後ろに反証 wave が
        1 本付いた瞬間に効かなくなり偽陽性を出していた（GitHub issue #200 / #172 が
        「既知の残存限界②」として予告していた形）。末尾から連続する単独 wave は
        **入力が揃うまで発行できない層**が並ぶ場所なので、そこは控除の対象にする。
        """
        # explorer 2 / reviewer 5 / 反証 1 / skeptic 1 = 9 体。申告も skeptic 込みで 9 に揃える
        # （`agents-mismatch` が立つと wave 判定そのものが抑止される）
        self.write_transcript([[0, 10], [100, 110, 120, 130, 140], [200], [300]],
                              base=self.BASE)
        p = dict(self.agents(explorer=2, reviewer=5, verify=1),
                 recall_skeptic=self._skeptic())
        published = self.run_publish(p)
        self.assertNotIn("agents-mismatch", published["measurement_gaps"], "前提: 申告が揃っている")
        self.assertEqual(published["dispatch"]["wave_sizes"], [2, 5, 1, 1])
        self.assertEqual(published["dispatch"]["waves_expected"], 4,
                         "末尾に連なる単独 wave のうち 1 本を控除していない")
        self.assertNotIn("wave-split", published["measurement_gaps"])

    def test_no_deduction_when_the_tail_is_not_solo(self):
        """末尾が単独でなければ控除しない（実測 08-25T13:42 `[2,2,4]` / 08-26T06:07 `[2,3]`）.

        skeptic fallback は単独 1 体なので、末尾が 2 体以上ならその形では説明できない。
        """
        # 申告は transcript の 8 体と合わせる（skeptic 発火の +1 込み。
        # `agents-mismatch` が立つと wave 判定そのものが抑止される）
        self.write_transcript([[0, 10], [100, 110], [200, 210, 220, 230]], base=self.BASE)
        p = dict(self.agents(explorer=2, reviewer=5, verify=0),
                 recall_skeptic=self._skeptic())
        published = self.run_publish(p)
        self.assertNotIn("agents-mismatch", published["measurement_gaps"], "前提: 申告が揃っている")
        self.assertEqual(published["dispatch"]["wave_sizes"], [2, 2, 4])
        self.assertEqual(published["dispatch"]["waves_expected"], 2)
        self.assertIn("wave-split", published["measurement_gaps"])

    def test_no_deduction_when_skeptic_did_not_fire(self):
        """未発火なら末尾が単独でも控除しない（形だけで引くと本物を取り逃す）."""
        self.write_transcript([[0, 10], [100, 110, 120, 130, 140], [200]], base=self.BASE)
        p = dict(self.agents(explorer=2, reviewer=6, verify=0),
                 recall_skeptic=self._skeptic(fired=False))
        published = self.run_publish(p)
        self.assertNotIn("agents-mismatch", published["measurement_gaps"], "前提: 申告が揃っている")
        self.assertEqual(published["dispatch"]["waves_expected"], 2)
        self.assertIn("wave-split", published["measurement_gaps"])

    def test_wave_split_now_warns(self):
        """**WARN 化した**（#172）— 偽陽性 2 型が同定できたので測定段階を抜けた."""
        self.write_transcript([[0], [100], [200, 210], [300]], base=self.BASE)
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(1200))
        r = self.publish(self.agents(), env=self.env_home())
        self.assertIn("wave-split", self.last_payload()["measurement_gaps"])
        self.assertIn("一括発行の規約違反", r.stderr)
        self.assertIn("#172", r.stderr)

    def test_the_canonical_shape_stays_silent(self):
        """正当な形では WARN も出さない（「⚠️ が出たときだけ行動する」契約）.

        **否定 2 本だけだと liveness ガードが無い** — 頭数が崩れて `agents-mismatch` に
        落ちれば WARN 経路が丸ごと死んだまま緑になる（このファイル冒頭の `signals()` が
        同じ教訓を持つ）。前提と実測値を先に表明してから否定を置く。
        """
        self.write_transcript([[0], [100, 110, 120], [200]], base=self.BASE)
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(1200))
        r = self.publish(self.agents(), env=self.env_home())
        published = self.last_payload()
        self.assertNotIn("agents-mismatch", published["measurement_gaps"], "前提: 申告が揃っている")
        self.assertEqual(published["dispatch"]["waves"], 3)
        self.assertEqual(published["dispatch"]["waves_expected"], 3)
        self.assertNotIn("wave-split", published["measurement_gaps"])
        self.assertNotIn("#172", r.stderr)

    def test_a_broken_headcount_suppresses_the_verdict(self):
        """`agents-mismatch` の回では判定しない.

        期待本数は `agents` の**自己申告**から作るので、申告が壊れている回に重ねると
        原因の違う 2 つの信号が混ざり、是正先を指せなくなる。
        """
        self.write_transcript([[0], [100], [200, 210], [300]], base=self.BASE)
        p = self.run_publish(self.agents(reviewer=1))
        self.assertIn("agents-mismatch", p["measurement_gaps"], "前提: 申告が壊れている")
        self.assertNotIn("wave-split", p["measurement_gaps"])

    def test_a_run_without_explorers_expects_one_wave_fewer(self):
        """explorer 0 体の回で見込みを 1 つ減らす（**見込み過多は検出漏れになる**）.

        既存テストが全部 explorer 1 体だったため、`explorer > 0` を `>= 0` に広げる変異
        （＝常に 1 wave 多く見込む）が CI の変異スモークまで生存した。広げると
        `[5,1]` 型（explorer 無し）の分割が丸ごと見えなくなる。
        """
        self.write_transcript([[0], [100, 110], [200]], base=self.BASE)
        p = self.run_publish(self.agents(explorer=0, reviewer=3))
        self.assertEqual(p["dispatch"]["waves_expected"], 2)
        self.assertIn("wave-split", p["measurement_gaps"])

    def test_a_run_without_verification_expects_one_wave_fewer(self):
        """反証 0 体の回も同じ（`verify` 側の境界を独立に表明する）."""
        self.write_transcript([[0], [100], [200, 210]], base=self.BASE)
        p = self.run_publish(self.agents(reviewer=3, verify=0))
        self.assertEqual(p["dispatch"]["waves_expected"], 2)
        self.assertIn("wave-split", p["measurement_gaps"])

    def test_waves_expected_is_always_present(self):
        """**常に載る**ので、フィールドの存在自体が版マーカーになる（`derived_markers` と同じ流儀）."""
        self.write_transcript([[0], [100, 110, 120], [200]], base=self.BASE)
        p = self.run_publish(self.agents())
        self.assertIn("waves_expected", p["dispatch"])

    def test_the_gap_does_not_fail_the_publish(self):
        """**fail-fast にしない** — 止めると計測が丸ごと消える（`agents-mismatch` と同じ）."""
        self.write_transcript([[0], [100], [200, 210], [300]], base=self.BASE)
        self.timeline(t0=self.epoch(-300), t1=self.epoch(-10), t2=self.epoch(1200))
        r = self.publish(self.agents(), env=self.env_home())
        self.assertEqual(r.returncode, 0, r.stderr)


class ReviewBackfillTest(TranscriptFixture):
    """後付け計測 CLI（`review-backfill.sh` / GitHub issue #153・#156）.

    **守りたいのは「誤値を出すより欠測に倒す」**。窓は payload の `duration_*` からの
    逆算なので、窓が汚れた回を通すと**もっともらしい過大値**が判断に混ざる。除外の
    3 経路（区間欠測 / 窓外の agent / 窓が別レビューを内包）と、突合式が publish と
    同一であることを固定する。
    """

    BASE = datetime(2026, 8, 18, 1, 0, 0)
    TS = "2026-08-18T02:00:00Z"

    def payload(self, **over) -> dict:
        """`t0` が `BASE` に一致する窓を作る payload（60 分 = triage 1 + fleet 50 + closing）."""
        p = {"pr": "local", "effort": "high", "size_tier": "medium",
             "duration_min": 60, "duration_triage_min": 1, "duration_fleet_min": 50,
             "agents": {"explorer": 1, "reviewer": 1},
             "recall_skeptic": {"fired": False}, "meta_reviewer": {"fired": False}}
        p.update(over)
        return p

    def write_events(self, *payloads: dict, ts: str | None = None) -> Path:
        log = self.root / "events.jsonl"
        log.write_text("".join(
            json.dumps({"ts": ts or self.TS, "plugin": "code-review:self-review",
                        "event": "review:completed", "payload": p}) + "\n"
            for p in payloads), encoding="utf-8")
        return log

    def backfill(self, log: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return self.run_script(BACKFILL, "--logs", str(log), *args, env=self.env_home())

    def test_rows_carry_the_model_generation(self):
        """後付け行に世代を持たせる（GitHub issue #169）.

        `cache_read_k_per_agent` は **tier と世代が交絡する**（実測: 7,853k と 3,7xx k）。
        世代キーが無いと「深さのコストが下がった」と「4.8 だから軽い」を永久に分離できない。
        """
        self.write_transcript([[120], [200], [280, 290]], base=self.BASE,
                              main_models=("claude-opus-4-8",),
                              sub_models=("claude-opus-4-8", "claude-sonnet-5"))
        rows = json.loads(self.backfill(self.write_events(self.payload()), "--json").stdout)["backfilled"]
        self.assertEqual(len(rows), 1, "前提: 後付けが成立していない")
        self.assertEqual(rows[0]["model_main"], "claude-opus-4-8")

    def test_a_mixed_generation_row_is_not_given_a_representative_value(self):
        """混在した回は `None`。**単一世代の中央値に混ぜない**（表示は `mixed` バケツ）."""
        self.write_transcript([[120], [200], [280, 290]], base=self.BASE,
                              main_models=("claude-opus-5", "claude-opus-4-8"))
        log = self.write_events(self.payload())
        rows = json.loads(self.backfill(log, "--json").stdout)["backfilled"]
        self.assertIsNone(rows[0]["model_main"], "混在した回に代表値を選んでいる")
        self.assertIn("mixed", self.backfill(log).stdout)

    def test_the_mixed_bucket_is_the_one_marked_unusable(self):
        """注記は **mixed 行にだけ**付き、中央値は実数で出る.

        注記が単一世代の行へ回ると「比較に使うな」が逆向きに掛かり、**mixed の
        バケツが比較可能に見える**。中央値が `-` に潰れる変異も同時に殺す。
        """
        self.write_transcript([[120], [200], [280, 290]], base=self.BASE,
                              main_models=("claude-opus-5", "claude-opus-4-8"))
        mixed = self.backfill(self.write_events(self.payload())).stdout
        self.assertRegex(mixed, r"mixed\s+n=1\s+中央値 [0-9.]+k\s+←",
                         "mixed 行に実数の中央値と注記が並んでいない")

    def test_a_single_generation_row_is_not_marked_unusable(self):
        """単一世代の行には注記を付けない（`## 世代別` の対になるケース）."""
        self.write_transcript([[120], [200], [280, 290]], base=self.BASE,
                              main_models=("claude-opus-4-8",))
        out = self.backfill(self.write_events(self.payload())).stdout
        # **否定系の前に行の存在を表明する**（liveness ガード）。後付けが 1 行も成立しない
        # 状態でも `assertNotIn` は真になるので、それだけだと恒久 pass になる
        self.assertRegex(out, r"後付け成立 1 件",
                         "前提: 後付けが 1 行も成立していない（注記の有無を見る意味が無い）")
        self.assertIn("世代は opus-4-8 の 1 種のみ", out,
                      "前提: 世代が解決できていない")
        self.assertNotIn("←", out, "単一世代の行に「比較に使わない」の注記が付いている")

    def test_a_missing_wave_end_does_not_abort_the_row(self):
        """終了時刻が取れない wave があっても行ごと落とさない.

        `wave_clock` の `end` は **wave 内に終了時刻を取れない体が 1 体でもいれば `None`**
        （`measure-tokens.sh` の縮退 / #153）。素で引き算すると `TypeError` で**途中まで
        出力して落ちる**。実データが全部埋まっていたため表に出ていなかった経路。
        """
        self.write_transcript([[120], [200], [280, 290]], base=self.BASE, ends={0: 150})
        r = self.backfill(self.write_events(self.payload()), "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = json.loads(r.stdout)["backfilled"]
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["tail_wave_share"], "欠測を実数に倒している")
        self.assertIsNotNone(rows[0]["waves_expected"], "他の値まで巻き添えにしている")

    def test_projects_needs_a_value(self):
        """`--projects` も値落ちを黙殺しない（`--logs` と同じ規約）.

        **テストを書かずに足したため、CI の変異スモークで引数パースの境界 3 件が
        生存した**（`--logs` 側だけ表明していた）。値を取るフラグは全部同じ形で縛る。
        """
        r = self.run_script(BACKFILL, "--logs", str(self.write_events(self.payload())),
                            "--projects", env=self.env_home())
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_a_missing_projects_dir_is_fatal(self):
        """存在しない探索先で黙って 0 件に倒さない（タイプミスを「サンプルが少ない」にしない）."""
        r = self.run_script(BACKFILL, "--logs", str(self.write_events(self.payload())),
                            "--projects", str(self.root / "nope"), env=self.env_home())
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_projects_overrides_the_search_path(self):
        """`--projects` が実際に探索先を差し替える（空の dir を渡せば 0 件になる）."""
        empty = self.root / "empty-projects"
        empty.mkdir()
        self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
        r = self.run_script(BACKFILL, "--logs", str(self.write_events(self.payload())),
                            "--projects", str(empty), "--json", env=self.env_home())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["backfilled"], [],
                         "`--projects` が既定の探索先を上書きしていない")

    def test_the_human_summary_reports_the_aggregates(self):
        """**既定（人間向け）出力の集計行を表明する**.

        テストが全部 `--json` 経由だったため、集計行（突合の一致数 / 中央値 / ギャップ
        内訳の抽出条件）が**丸ごと未検証**で、nightly が 13 件の生存を出した。
        既定出力こそこのツールの主インターフェース。
        """
        self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
        r = self.backfill(self.write_events(self.payload()))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("後付け成立 1 件", r.stdout)
        self.assertIn("一致 1 / 不一致 0", r.stdout, "突合の集計が壊れている")
        self.assertIn("0 / 1 件", r.stdout, "違反判定の分母が壊れている")
        # **値まで見る**。行の存在だけだと `tok.get("sub") and {}` のような既定値の
        # 潰し方の変異が生き残る（合計 0 でも行は出る）
        med = re.search(r"1 体あたり cache_read の中央値\*\*: ([0-9.]+)k", r.stdout)
        self.assertIsNotNone(med, "cache_read の中央値行が出ていない")
        self.assertGreater(float(med.group(1)), 0, "cache_read を 0 に潰している")
        self.assertIn("最大 wave 間ギャップに占める agent 実行の中央値", r.stdout,
                      "ギャップ内訳の抽出条件が壊れている")
        # 表の行に cr/体 の実数が出る（`is not None` の三項が反転すると `-` になる）
        self.assertNotRegex(r.stdout, r"\+0\s+-\s", "cr/体 を欠測扱いにしている")

    def test_a_mismatched_run_is_excluded_from_the_split_denominator(self):
        """`agents` の申告が壊れた回は違反判定の分母から外す（集計行の対称性）."""
        self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
        p = self.payload(agents={"explorer": 1, "reviewer": 9})
        r = self.backfill(self.write_events(p))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("一致 0 / 不一致 1", r.stdout)
        self.assertIn("0 / 0 件", r.stdout, "判定対象外の回を分母に入れている")

    def test_logs_needs_a_value(self):
        """`--logs` も値落ちを黙殺しない（`--projects` と対称に表明する）."""
        r = self.run_script(BACKFILL, "--logs", env=self.env_home())
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_the_default_discovery_finds_the_repo_log(self):
        """**`--logs` 省略時の既定経路**（`review_event_logs`）が効く.

        テストが全部 `--logs` を渡していたため、既定経路の分岐が丸ごと未検証だった。
        利用者が最初に打つのは引数なしの形。
        """
        self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
        log = self.root / ".claude" / "events.jsonl"
        log.parent.mkdir(exist_ok=True)
        log.write_text(json.dumps({"ts": self.TS, "plugin": "code-review:self-review",
                                   "event": "review:completed", "payload": self.payload()}) + "\n",
                       encoding="utf-8")
        r = self.run_script(BACKFILL, "--json", env=self.env_home())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(json.loads(r.stdout)["backfilled"]), 1,
                         "既定の探索でリポジトリのログを見つけられていない")

    def test_no_log_at_all_exits_zero_with_a_message(self):
        """ログが 1 つも無い環境では **exit 0 + 説明**（異常終了にしない）."""
        r = self.run_script(BACKFILL, env=self.env_home())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("イベントログが無い", r.stderr)

    def test_agent_start_uses_the_first_timestamp(self):
        """agent の**起動時刻は先頭行**（末尾行ではない）.

        末尾を採ると窓の判定が「終了時刻」で行われ、**窓内で起動した回が丸ごと
        transcript 無しに化ける**。
        """
        # 終了行だけを窓（t2）の外へ置く。先頭行を見ていれば窓内に入る
        self.write_transcript([[60]], ends={0: 4000}, base=self.BASE)
        r = self.backfill(self.write_events(self.payload(agents={"explorer": 1})), "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(json.loads(r.stdout)["backfilled"]), 1,
                         "終了時刻で窓を判定している")

    def test_rows_are_ordered_by_timestamp(self):
        """出力は ts 昇順（ログの並び順に依存しない）."""
        self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
        log = self.root / "events.jsonl"
        # **2 件とも同じ窓を張る**（`duration_min` を伸ばして t0 を揃える）。片方が窓外だと
        # 行が 1 本しか出ず、並び順の表明が**空振りする**（実際に一度そう書いて生存させた）
        later = ({"ts": "2026-08-18T02:30:00Z"}, self.payload(duration_min=90))
        first = ({"ts": self.TS}, self.payload())
        log.write_text("".join(
            json.dumps({"ts": h["ts"], "plugin": "code-review:self-review",
                        "event": "review:completed", "payload": pl}) + "\n"
            for h, pl in (later, first)), encoding="utf-8")
        rows = json.loads(self.backfill(log, "--json").stdout)["backfilled"]
        self.assertEqual(len(rows), 2, "前提: 2 件とも窓を作れている")
        self.assertEqual([r["ts"] for r in rows], sorted(r["ts"] for r in rows),
                         "ログの並び順をそのまま出している")

    def test_dedup_is_independent_of_key_order(self):
        """同一イベントの重複排除は **payload のキー順に依存しない**.

        複数ログを合算すると同じイベントが別の書き出し順で入りうる。キー順で
        別物と見なすと**母数が水増しされる**（実測で ad-hoc 集計が n を倍にした）。
        """
        self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
        a = {"pr": "local", "effort": "high", "size_tier": "medium",
             "duration_min": 60, "duration_triage_min": 1, "duration_fleet_min": 50,
             "agents": {"explorer": 1, "reviewer": 1},
             "recall_skeptic": {"fired": False}, "meta_reviewer": {"fired": False}}
        b = {k: a[k] for k in reversed(list(a))}
        log = self.root / "events.jsonl"
        log.write_text("".join(
            json.dumps({"ts": self.TS, "plugin": "code-review:self-review",
                        "event": "review:completed", "payload": p}) + "\n" for p in (a, b)),
            encoding="utf-8")
        out = json.loads(self.backfill(log, "--json").stdout)
        self.assertEqual(out["candidates"], 1, "キー順違いを別イベントとして数えている")

    def test_the_window_includes_its_boundaries(self):
        """窓は**閉区間**（`t0` / `t2` ちょうどに起動した agent を落とさない）.

        **両端を別々に表明する** — 片側だけだともう片方の境界変異が生き残る。
        """
        # payload の 60 分 = triage 1 + fleet 50 → t0 は BASE / t2 は t0 + 3060 秒
        for off in (0, 3060):
            with self.subTest(offset=off):
                self.setUp()
                self.write_transcript([[off]], ends={0: off + 40}, base=self.BASE)
                r = self.backfill(self.write_events(self.payload(agents={"explorer": 1})), "--json")
                self.assertEqual(len(json.loads(r.stdout)["backfilled"]), 1,
                                 "境界の agent を落としている")

    def test_the_near_window_guard_includes_its_boundary(self):
        """別レビュー混入の判定帯も**閉区間**（境界ちょうどの agent を「遠い」に倒さない）."""
        # 窓内 1 体 + 窓の 6 時間ちょうど手前に 1 体
        self.write_transcript([[-6 * 3600], [60]], ends={0: -6 * 3600 + 40, 1: 180},
                              base=self.BASE)
        r = self.backfill(self.write_events(self.payload()), "--json")
        out = json.loads(r.stdout)
        self.assertEqual(out["backfilled"], [], "境界の agent を混入と見なしていない")

    def test_a_window_swallowing_another_review_is_excluded(self):
        """wave 間ギャップが時間単位の回は窓が別レビューを内包している（除外）.

        レビュー中の wave 間隔ではありえない値。この経路が死ぬと、**別レビューの
        agent を含んだ行がそのまま集計に入る**（実測で 27 時間の回を踏んだ）。
        """
        self.write_transcript([[60], [9000]], ends={0: 180, 1: 9100}, base=self.BASE)
        # 窓が両方の agent を含むように張る（t0 = BASE / t2 = t0 + 191 分）
        log = self.write_events(self.payload(duration_min=200, duration_fleet_min=190),
                                ts="2026-08-18T04:20:00Z")
        r = self.backfill(log, "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(out["backfilled"], [])
        self.assertTrue(any("内包" in k for k in out["skipped"]), out["skipped"])

    def test_expected_waves_drop_when_no_explorer_ran(self):
        """explorer 0 体なら見込みを 1 つ減らす（publish 側と同じ境界）."""
        self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
        r = self.backfill(self.write_events(self.payload(agents={"reviewer": 2})), "--json")
        rows = json.loads(r.stdout)["backfilled"]
        self.assertEqual(rows[0]["waves_expected"], 1, "explorer 0 体で 1 wave 多く見込んでいる")

    def test_expected_waves_include_the_meta_batch(self):
        """meta が指摘を足した回は後付け側も 1 本多く見込む（publish と同じ境界 / #166）.

        式は publish が正本でここは複製。**片方だけ直すと静かにずれる**ので、
        境界そのものを両側で表明する。
        """
        self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
        p = self.payload(agents={"explorer": 1, "reviewer": 1},
                         meta_reviewer={"fired": True, "skip_reason": None,
                                        "findings_added": 2})
        rows = json.loads(self.backfill(self.write_events(p), "--json").stdout)["backfilled"]
        self.assertEqual(rows[0]["waves_expected"], 3, "meta の追加反証 wave を見込んでいない")

    def test_expected_waves_ignore_a_meta_that_added_nothing(self):
        """`findings_added` 0 なら増やさない（**見込み過多は検出漏れになる**）."""
        self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
        p = self.payload(agents={"explorer": 1, "reviewer": 1},
                         meta_reviewer={"fired": True, "skip_reason": None,
                                        "findings_added": 0})
        rows = json.loads(self.backfill(self.write_events(p), "--json").stdout)["backfilled"]
        self.assertEqual(rows[0]["waves_expected"], 2)

    def test_the_tail_share_is_reported_when_ends_exist(self):
        """終了時刻が揃った回は末尾 wave の占有率を**実数で**出す.

        `wave_clock` の既定値の潰し方（`or []`）が壊れると、行は出るのに
        中身だけ欠測に化ける。
        """
        self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
        rows = json.loads(self.backfill(self.write_events(self.payload()), "--json").stdout)["backfilled"]
        self.assertIsNotNone(rows[0]["tail_wave_share"], "wave_clock を空に潰している")
        self.assertEqual(rows[0]["tail_wave_n"], 1)

    def test_the_summary_reports_the_tail_and_gap_lines(self):
        """末尾 1 体 wave とギャップ内訳の行が**値つきで**出る（抽出条件の表明）."""
        self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
        out = self.backfill(self.write_events(self.payload())).stdout
        self.assertRegex(out, r"末尾 1 体 wave が fleet span に占める割合の中央値\*\*: [0-9.]+%",
                         "末尾 1 体の抽出条件が壊れている")
        self.assertRegex(out, r"agent 実行の中央値\*\*: [0-9.]+%（n=[1-9]",
                         "ギャップ内訳の抽出条件が壊れている")

    def test_waves_expected_agrees_with_publish(self):
        """**期待 wave 本数の式が publish と後付けで一致する**（複製の乖離を縛る）.

        式の正本は `lib/wave_expect.py`（publish / backfill / retro が共有）。後付け側も同じ関数を呼ぶので、
        **意味から再構成すると静かにずれる**（実装中に `declared` を deny-list で書き直して
        偽の食い違いを出した）。publish が書いたイベントをそのまま後付けに読ませ、
        両者が同じ値を出すことを表明する。

        **1 形状だけでは乖離を捕まえられない**（実測）: skeptic 項（#172）を publish にだけ
        入れて後付けを直し忘れたとき、`recall_skeptic.fired=False` の単一 fixture では
        両者が同じ値を出して**素通りした**。式に項が増えるたび、**その項が効く形状と
        効かない形状の両方**を足すこと（片側だけだと項の有無が値に出ない）。

        **形状ごとに `agents-mismatch` が立たないことを確かめる**（セルフレビューで検出）:
        申告と transcript 体数がずれると publish 側も後付け側も判定を抑止するので、
        `wave_split` の比較が**両側 False で空虚に一致**し、ゲートの乖離が素通りする。
        申告合計は `agents` の内訳 + `recall_skeptic` / `meta_reviewer` の `fired` ぶん。
        """
        # (label, agents, extra payload, wave の起動オフセット)
        SK = {"recall_skeptic": {"fired": True, "skip_reason": None,
                                 "attribution_schema": 2, "findings_added": 0}}
        shapes = [
            ("explorer+reviewer", {"explorer": 1, "reviewer": 3, "verify": 0}, {},
             [[120], [200], [280, 290]]),
            # skeptic fallback の末尾単独 wave（#172 の控除項が効く形 / 申告 3+1=4 体）
            ("skeptic-tail-solo", {"explorer": 0, "reviewer": 3, "verify": 0}, SK,
             [[120, 130, 140], [280]]),
            # 末尾が単独でない = 控除しない形（同じ項の裏側 / 申告 3+1=4 体）
            ("skeptic-tail-batch", {"explorer": 0, "reviewer": 3, "verify": 0}, SK,
             [[120, 130], [280, 290]]),
            # **末尾は単独だが他にも単独 wave がある** = 控除しない形（#172 のセルフレビュー修正）
            ("skeptic-tail-solo-but-not-unique", {"explorer": 0, "reviewer": 3, "verify": 0}, SK,
             [[120], [200, 210], [280]]),
            # meta が指摘を足した回（#166 の項が効く形）
            ("meta-added", {"explorer": 0, "reviewer": 3, "verify": 0},
             {"meta_reviewer": {"fired": True, "skip_reason": None, "findings_added": 2}},
             [[120, 130, 140], [280]]),
            # **verify 項が効く形**（この形状が無かったため、backfill から verify 項を
            # 削っても本テストが緑のままだった / セルフレビューで実測）
            ("verify", {"explorer": 0, "reviewer": 3, "verify": 2}, {},
             [[120, 130, 140], [280, 290]]),
            # **round2 項（+2）が効く形**（同上）
            ("round2", {"explorer": 0, "reviewer": 3, "verify": 0, "round2": 2}, {},
             [[120, 130, 140], [280, 290]]),
        ]
        for label, agents, extra, waves in shapes:
            with self.subTest(shape=label):
                self.setUp()  # 形状ごとにリポジトリと計測ファイルを作り直す
                base = (datetime.now(timezone.utc).replace(tzinfo=None)
                        - timedelta(minutes=20))
                # 先頭 agent を t0 から離す（窓は分オーダーで丸まるので、境界に置くと外れる）
                self.write_transcript(waves, base=base)
                t0 = int(base.replace(tzinfo=timezone.utc).timestamp())
                self.timeline(t0=t0, t1=t0 + 60, t2=t0 + 900)
                payload = dict(BASE_PAYLOAD, agents=agents, **extra)
                self.publish(payload, env=self.env_home())
                published = self.last_payload()
                # 立つと publish 側も後付け側も判定を抑止するので、両側 False で
                # 空虚に一致する（ゲートの乖離が素通りする）
                self.assertNotIn("agents-mismatch", published["measurement_gaps"],
                                 "前提: 申告と transcript 体数が揃っている")

                log = self.root / ".claude" / "events.jsonl"
                self.assertTrue(log.is_file(), "前提: publish がイベントを書いている")
                r = self.backfill(log, "--json")
                self.assertEqual(r.returncode, 0, r.stderr)
                rows = json.loads(r.stdout)["backfilled"]
                self.assertEqual(len(rows), 1,
                                 "後付けが窓を作れていない（fixture の時刻がずれた）")
                self.assertEqual(rows[0]["waves_expected"],
                                 published["dispatch"]["waves_expected"],
                                 "期待 wave 本数の式が publish と後付けでずれている")
                self.assertEqual(rows[0]["wave_split"],
                                 "wave-split" in published["measurement_gaps"])

    def test_unreadable_log_is_fatal(self):
        """**明示指定したログが読めなければ止める。** 黙って 0 件に倒すと、タイプミスが
        「サンプルが少ない」に化けて判断そのものを誤らせる（`review-retro.sh` と同じ流儀）."""
        r = self.run_script(BACKFILL, "--logs", str(self.root / "nope.jsonl"),
                            env=self.env_home())
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_backfills_dispatch_from_a_surviving_transcript(self):
        """窓が清潔な回は `dispatch` を後付けする（本スクリプトの存在理由）."""
        self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
        r = self.backfill(self.write_events(self.payload()), "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        rows = json.loads(r.stdout)["backfilled"]
        self.assertEqual(len(rows), 1, r.stdout)
        self.assertEqual(rows[0]["dispatch"]["agents"], 2)
        self.assertEqual(rows[0]["dispatch"]["wave_sizes"], [1, 1])

    def test_declared_counts_only_the_publish_allow_list(self):
        """**突合式は `publish-review-event.sh` の `declared` と同一**（allow-list 5 キー）.

        `agents` は SKILL テンプレートを LLM が埋めるので、契約に無いキー（実データに
        `skeptic` の例がある）が混ざる。**deny-list で書くとそれを足してしまい**、
        #154 が検知したい「review 側だけ内訳が足りない」信号と同じ形のノイズを作る。
        実装時に実際に踏んで `-1` の偽の食い違いを出した。
        """
        self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
        p = self.payload(agents={"explorer": 1, "reviewer": 1, "skeptic": 5,
                                 "verify_findings": 9, "explorer_waves": 1})
        rows = json.loads(self.backfill(self.write_events(p), "--json").stdout)["backfilled"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["declared"], 2, "allow-list 外のキーを足している")
        self.assertEqual(rows[0]["agents_diff"], 0)

    def test_declared_counts_a_fired_md_polish(self):
        """Markdown 推敲 agent も publish と同じく `md_polish.fired` から足す（#243）."""
        self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
        p = self.payload(agents={"explorer": 1}, md_polish={"fired": True})
        rows = json.loads(self.backfill(self.write_events(p), "--json").stdout)["backfilled"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["declared"], 2, "推敲 agent を足していない")
        self.assertEqual(rows[0]["agents_diff"], 0)

    def test_declared_counts_the_builtin_wrapper_and_comment_polish(self):
        """組み込みを包む agent（起動し直しを含む）とコメント推敲の専任 agent を publish と同じく足す（#691）."""
        self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
        p = self.payload(agents={"explorer": 0, "reviewer": 1},
                         builtin_review={"fired": True, "launched": 2}, comment_polish={"fired": True})
        rows = json.loads(self.backfill(self.write_events(p), "--json").stdout)["backfilled"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["declared"], 4, "包む agent かコメント推敲の agent を足していない")

    def test_declared_ignores_a_launched_that_is_not_a_positive_count(self):
        for launched in (None, True, -1, "2", 0):
            with self.subTest(launched=launched):
                self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
                p = self.payload(builtin_review={"fired": True, "launched": launched})
                r = self.backfill(self.write_events(p), "--json")
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(json.loads(r.stdout)["backfilled"][0]["declared"], 2)

    def test_declared_ignores_comment_polish_without_builtin_review(self):
        """旧形の payload の `comment_polish.fired` は reviewer に連結した B 系統で、体を増やさない."""
        self.write_transcript([[60], [300]], ends={0: 180, 1: 420}, base=self.BASE)
        p = self.payload(agents={"explorer": 1, "reviewer": 1}, comment_polish={"fired": True})
        rows = json.loads(self.backfill(self.write_events(p), "--json").stdout)["backfilled"]
        self.assertEqual(rows[0]["declared"], 2, "旧形のコメント推敲を体に足している")

    def test_agents_outside_the_window_exclude_the_run(self):
        """**窓の外にも同セッションの agent がいる回は使わない。** `measure-tokens.sh` の
        `--since` に上限が無いので、別レビューの agent が `wave_clock` の末尾に入る
        （実測: 1 セッションに 3 レビューが入った回で末尾が翌日の agent になった）."""
        self.write_transcript([[60], [300], [10800]], ends={0: 180, 1: 420, 2: 11000},
                              base=self.BASE)
        r = self.backfill(self.write_events(self.payload()), "--json")
        out = json.loads(r.stdout)
        self.assertEqual(out["backfilled"], [])
        self.assertTrue(any("別レビュー混入" in k for k in out["skipped"]), out["skipped"])

    def test_missing_durations_are_excluded_with_a_reason(self):
        """区間が欠測した回は窓を作れない。**除外は理由つきで数える**（母数を言えないと
        「⚠️ が出たときだけ行動する」契約が成立しない）."""
        r = self.backfill(self.write_events(self.payload(duration_fleet_min=-1)))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("区間欠測で窓を作れない", r.stdout)
        self.assertIn("後付け成立 0 件", r.stdout)

    def test_zero_rows_still_returns_valid_json(self):
        """0 件でも JSON を返す（`review-retro.sh --json` と同じ契約）."""
        r = self.backfill(self.write_events(self.payload(duration_min=-1)), "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(out["backfilled"], [])
        self.assertEqual(out["candidates"], 1)

    def test_zero_rows_does_not_read_as_broken_measurement(self):
        """後付けできないことを「計測が壊れている」と読ませない（原理的に不可能な回がある）."""
        r = self.backfill(self.write_events(self.payload(duration_min=-1)))
        self.assertIn("原理的に後付けできない", r.stdout)


class RetroSilentDeathTest(ScriptTestBase):
    """`review-retro.sh` が **rc 0 のまま黙って死ぬ**経路（GitHub issue #211）.

    **rc を見るテストは構造上いつも緑になる** — retro は `set -uo pipefail` に `-e` が無く
    末尾が無条件 `exit 0` なので、python ブロックが例外で落ちても 0 を返していた。しかも
    top-level の最初の `print` は集計を全部済ませたあとなので、**途中で落ちると stdout が
    丸ごと空**になり「⚠️ が出なかった」が「該当なし」と読まれる。
    ここで見るのは **印字そのもの**（liveness）と、**落ちたときに鳴ること**（FATAL / rc 2）。
    """

    BASE = {"effort": "high", "size_tier": "medium", "measurement_gaps": []}

    def _log(self, rows: list[dict]) -> Path:
        path = self.root / "events.jsonl"
        path.write_text("\n".join(json.dumps(
            {"ts": "2026-08-%02dT00:00:00Z" % (i + 1), "plugin": "code-review:self-review",
             "event": "review:completed", "payload": r}, ensure_ascii=False)
            for i, r in enumerate(rows)) + "\n", encoding="utf-8")
        return path

    def _retro(self, rows: list[dict], *args: str) -> subprocess.CompletedProcess[str]:
        """**rc を assert しない**（上の docstring）。生存の証拠は印字と traceback の不在."""
        r = self.run_script(RETRO, "--logs", str(self._log(rows)), *args)
        self.assertNotIn("Traceback", r.stderr, "python ブロックが例外で死んでいる")
        self.assertTrue(r.stdout.strip(), "stdout が空（rc 0 のまま黙って死んでいる）")
        return r

    def _rows(self, n: int, **extra) -> list[dict]:
        return [dict(self.BASE, **extra) for _ in range(n)]

    def test_an_abandoned_agent_marker_does_not_kill_the_run(self):
        """`agents-abandoned` の marker で落ちない（`gap_denom` が str を返していた）."""
        out = self._retro(self._rows(6, measurement_gaps=["agents-abandoned"])).stdout
        self.assertIn("捨てられた試行がある回 6 件", out)

    def test_a_nested_agent_marker_does_not_kill_the_run(self):
        """`agents-nested` も同じ経路（識別子が違うだけ）."""
        out = self._retro(self._rows(6, measurement_gaps=["agents-nested"])).stdout
        self.assertIn("孫 agent がある回 6 件", out)

    def test_the_decomposition_is_never_called_a_missing_measurement(self):
        """**分解は欠測ではない**ので、欠測の分母にも ⚠️ の枠にも入れない（#211 / #154）.

        入れると ①シグナル文言が「計測マーカー … の**欠測**が」で固定なので呼称が誤りになり
        ②上位 2 件枠を両方占有して**本物の欠測を締め出す**（実測: `pre_adjust_counts.vocab`
        の 30% がシグナル欄から消えた）。ここでは②を直接表明する。
        """
        rows = (self._rows(6, measurement_gaps=["agents-abandoned", "agents-nested"])
                + self._rows(3, measurement_gaps=["payload:pre_adjust_counts.vocab"])
                + self._rows(1))
        r = self._retro(rows, "--json")
        payload = json.loads(r.stdout)
        self.assertEqual(payload["agents_decomposition"],
                         {"abandoned_marker": 6, "nested_marker": 6})
        self.assertNotIn("agents-abandoned", payload["measurement"]["gaps"],
                         "欠測の分母に混ぜている")
        signals = " ".join(payload["signals"])
        self.assertIn("pre_adjust_counts.vocab", signals, "本物の欠測が枠から締め出されている")
        self.assertNotIn("agents-abandoned", signals)

    def test_demoted_types_without_the_verify_layer_does_not_kill_the_run(self):
        """`below_threshold_counts` はあるが `adversarial_verify` が無い payload（#211 経路 B）.

        publish は層オブジェクトの欠落を `payload:<field>` の gap にして**通す**設計なので、
        この形は正規に作られる。`schema_of(None)` の `AttributeError` は
        except（`TypeError` / `ValueError`）をすり抜けていた。
        **行を落として黙って分母を減らさない**ことも併せて表明する。
        """
        rows = self._rows(3, below_threshold_counts={
            "blocker": 0, "critical": 0, "major": 0, "minor": 2,
            "demoted_types": {"base_derived": 1, "misread": 0, "overstated_impact": 0,
                              "miscategorized": 1, "unknown": 0}})
        payload = json.loads(self._retro(rows, "--json").stdout)
        row = payload["demoted_types"]["code-review:self-review"]
        self.assertEqual((row["n"], row["total"]), (3, 6), "層が落ちた回を母数から外している")

    def test_a_crash_inside_the_python_block_is_loud(self):
        """**未捕捉例外を rc 0 に潰さない**（#211 期待動作 4 / クラスごと塞ぐ側）.

        fixture は `dispatch.agents` が str の回（他マシン・旧版のログで起こりうる形）で、
        retro はここで割り算に入り `TypeError` になる。**この経路が将来ガードされたら、
        別の落ちる payload に差し替える** — assertion を消すとガード自体が無検証に戻る。
        """
        rows = self._rows(3, dispatch={"agents": "9", "waves": 3, "wave_sizes": [3, 3, 3],
                                       "schema": 3, "verdict": "batched", "span_sec": 900,
                                       "max_solo_run": 1, "max_inter_wave_sec": 60})
        r = self.run_script(RETRO, "--logs", str(self._log(rows)))
        self.assertEqual(r.returncode, 2, "異常終了を rc 0 に潰している")
        self.assertIn("FATAL", r.stderr)
        self.assertTrue(r.stdout.strip(), "部分出力まで捨てている")

    def test_the_fatal_guard_stays_on_the_heredoc_line(self):
        """`||` を改行して `{ }` に展開すると**中身がヒアドキュメント本体に食われる**.

        実際にそれで構文エラーになった（`bash -n` が捕捉）。同じ物理行に置く制約を固定する。
        """
        lines = RETRO.read_text(encoding="utf-8").splitlines()
        heredoc = [l for l in lines if "<<'PY'" in l]
        self.assertEqual(len(heredoc), 1, "ヒアドキュメントの開始行が 1 本でない")
        self.assertIn("|| retro_fatal", heredoc[0], "ガードが同じ行から外れている")
        self.assertTrue(any(l.startswith("retro_fatal()") for l in lines),
                        "retro_fatal が定義されていない")


class MisplacedAndVocabGapTest(ScriptTestBase):
    """payload の**置き場所**と**語彙**の検証（GitHub issue #208）.

    どちらも「記述漏れ」とは是正先が違うので別識別子で立てる。**fail-fast にしない**
    （止めるとその回の計測が丸ごと消える / `pre_adjust_counts` と同じ判断）。
    """

    def _payload(self, **extra) -> dict:
        p = {k: (dict(v) if isinstance(v, dict) else v) for k, v in BASE_PAYLOAD.items()}
        p.update(extra)
        return p

    TYPES = {"base_derived": 1, "misread": 0, "overstated_impact": 0,
             "miscategorized": 0, "unknown": 0}

    def test_a_misplaced_demoted_types_is_not_called_a_missing_record(self):
        """トップレベル誤置は `.misplaced`。**不在 gap は立てない**（排他）.

        排他にしないと、欠測内訳の最多項目が是正先の違う 2 系統に割れて読めなくなる
        （#208 が観測した当の症状）。
        """
        self.publish(self._payload(
            demoted_types=dict(self.TYPES),
            below_threshold_counts={"blocker": 0, "critical": 0, "major": 1, "minor": 0}))
        gaps = self.last_payload()["measurement_gaps"]
        self.assertIn("payload:demoted_types.misplaced", gaps)
        self.assertNotIn("payload:below_threshold_counts.demoted_types", gaps,
                         "誤置と不在の両方を立てている（是正先が 2 系統に割れる）")

    def test_a_misplaced_inflated_axes_is_detected_too(self):
        """同型の穴を一巡する（#208 の期待動作 3）— `inflated_axes` 側も塞ぐ."""
        self.publish(self._payload(
            inflated_axes=dict(self.TYPES),
            adversarial_verify={"fired": True, "skip_reason": None, "severity_inflated": 1}))
        gaps = self.last_payload()["measurement_gaps"]
        self.assertIn("payload:inflated_axes.misplaced", gaps)
        self.assertNotIn("payload:adversarial_verify.inflated_axes", gaps)

    def test_a_genuinely_missing_breakdown_is_still_recorded(self):
        """誤置の排他を足しても、**本当に不在の回の gap は残る**（#150 の記録漏れ検知）.

        排他条件の付け方を誤ると「内訳が要る回なのに記録が無い」が丸ごと鳴らなくなる。
        """
        self.publish(self._payload(
            adversarial_verify={"fired": True, "skip_reason": None, "severity_inflated": 1}))
        self.assertIn("payload:adversarial_verify.inflated_axes",
                      self.last_payload()["measurement_gaps"])

    def test_the_warning_names_the_parent_the_value_belongs_in(self):
        """**是正先を名指しする**（#208 の目的そのもの）— 親を取り違えると誘導が逆になる."""
        res = self.publish(self._payload(inflated_axes=dict(self.TYPES)))
        self.assertIn("adversarial_verify", res.stderr)
        self.assertNotIn("below_threshold_counts の中", res.stderr, "親を取り違えている")

    def test_the_misplaced_value_is_not_moved_into_place(self):
        """**値は救わない**。publish が直すと埋める側は誤りに気づかず誤置を続ける.

        `missing_coverage` の「黙って正規化はしない」に揃えた判断。
        """
        self.publish(self._payload(demoted_types=dict(self.TYPES)))
        p = self.last_payload()
        self.assertIn("demoted_types", p, "トップレベルの値を消している")
        self.assertNotIn("demoted_types", p["below_threshold_counts"], "黙って移送している")

    def test_a_correctly_nested_payload_raises_neither_gap(self):
        """正しくネストした回では両方とも立たない（偽陽性の契約表明）."""
        self.publish(self._payload(
            below_threshold_counts={"blocker": 0, "critical": 0, "major": 1, "minor": 0,
                                    "demoted_types": dict(self.TYPES)}))
        gaps = self.last_payload()["measurement_gaps"]
        self.assertNotIn("payload:demoted_types.misplaced", gaps)
        self.assertNotIn("payload:below_threshold_counts.demoted_types", gaps)

    def test_the_contract_vocabulary_has_seven_keys_not_five(self):
        """**体数 5 キーを語彙 allow-list に流用しない**（#208 の最大の落とし穴）.

        `explorer_waves` は publish 自身が注入し、`verify_findings` は件数として契約内。
        5 キーで判定すると**将来のすべての publish が偽陽性**になる（実測: ローカルの
        判定対象 15 件すべてが 5 キー外を持ち 100%。7 キー契約なら 2 件）。
        """
        self.publish(self._payload(
            agents={"explorer": 2, "reviewer": 5, "verify": 1, "verify_findings": 7}))
        gaps = self.last_payload()["measurement_gaps"]
        self.assertNotIn("payload:agents.vocab", gaps,
                         "契約内のキー（verify_findings / explorer_waves）で発火している")

    def test_an_out_of_contract_agent_key_is_named_a_vocabulary_violation(self):
        """契約外のキーは黙って 0 として集計される（`agents` は全分母の分母）."""
        res = self.publish(self._payload(
            agents={"explorer": 2, "reviewer": 5, "skeptic": 1, "meta": 1}))
        self.assertIn("payload:agents.vocab", self.last_payload()["measurement_gaps"])
        self.assertIn("skeptic", res.stderr, "どのキーが契約外かを言っていない")

    def test_no_count_key_at_all_is_recorded_rather_than_silently_dropped(self):
        """体数キーが 1 つも無い回。集計側は落とすが、**落ちた事実**を残す（#208）."""
        self.publish(self._payload(agents={}))
        self.assertIn("payload:agents.empty", self.last_payload()["measurement_gaps"])

    def test_a_normal_payload_raises_no_agents_gap(self):
        """既定の payload では `agents` 系の gap が 1 つも立たない（偽陽性の契約表明）."""
        self.publish()
        gaps = self.last_payload()["measurement_gaps"]
        self.assertNotIn("payload:agents.vocab", gaps)
        self.assertNotIn("payload:agents.empty", gaps)


class FleetSpanGuardTest(TranscriptFixture):
    """fleet 区間が agent の起動スパンを覆えていない回（GitHub issue #207）.

    `dispatch.span_sec` は transcript 由来の実測なので自己申告ではない。覆えていない回は
    t1 か t2 の打点が区間の外にあり、**汚染は欠測ではなく「もっともらしい小さい値」**
    として入る（`## 13.1`）ので、0 のまま中央値と相関の分母に混ざる。
    """

    def _marks(self, t0: int, t1: int, t2: int) -> None:
        self.ts_file().write_text("t0 %d\nt1 %d\nw %d\nt2 %d\n" % (t0, t1, t1 + 1, t2),
                                  encoding="utf-8")

    def _run(self, fleet_sec: int, span_sec: int, t2_ago: int = 60) -> dict:
        now = int(time.time())
        t2 = now - t2_ago
        t1 = t2 - fleet_sec
        t0 = t1 - 600
        base = datetime.fromtimestamp(t0 + 10, tz=timezone.utc).replace(tzinfo=None)
        self.write_transcript([[0], [span_sec]], base=base)
        self._marks(t0, t1, t2)
        self.publish(env=self.env_home())
        return self.last_payload()

    def test_a_contradicting_fleet_is_dropped_to_missing(self):
        """0 を実値として載せない。**警告だけでは分母から外れない**."""
        p = self._run(fleet_sec=10, span_sec=2457)
        self.assertEqual(p["tokens"]["window"], "since-t0", "前提: 判定対象の窓")
        self.assertEqual(p["duration_fleet_min"], -1, "0 が実値として残っている")
        self.assertIn("fleet-span-mismatch", p["measurement_gaps"])

    def test_a_consistent_fleet_keeps_its_value(self):
        """正常な回は倒さない（偽陽性は「⚠️ が出たときだけ行動する」契約を壊す）."""
        p = self._run(fleet_sec=3600, span_sec=2457)
        self.assertEqual(p["duration_fleet_min"], 60)
        self.assertNotIn("fleet-span-mismatch", p["measurement_gaps"])

    def test_the_rounding_margin_is_one_minute(self):
        """区間の分は秒を 60 で割って切り捨てるので、真に等しい回でも最大 59 秒はみ出す.

        丸めぶんの余裕を取らないと、**打点が正しい回を欠測に倒す**。
        """
        p = self._run(fleet_sec=2400, span_sec=2459)          # 40 分ちょうど + 59 秒
        self.assertEqual(p["duration_fleet_min"], 40, "余裕の内側で倒している")
        self.assertNotIn("fleet-span-mismatch", p["measurement_gaps"])

    def test_one_second_past_the_margin_fires(self):
        """境界の外側は倒す（`+ 1` を削る変異・比較の向きを反転する変異を殺す）."""
        p = self._run(fleet_sec=2400, span_sec=2460)
        self.assertEqual(p["duration_fleet_min"], -1)
        self.assertIn("fleet-span-mismatch", p["measurement_gaps"])

    def test_a_late_publish_window_is_not_judged(self):
        """`since-t0-late` は締めのあとに起動した agent が窓へ入るので判定しない."""
        p = self._run(fleet_sec=10, span_sec=2457, t2_ago=1800)
        self.assertIn("late-publish", p["measurement_gaps"], "前提: 遅延 publish")
        self.assertNotIn("fleet-span-mismatch", p["measurement_gaps"],
                         "窓のゲートが効いていない")


class OutsideAgentFenceTest(TranscriptFixture):
    """`mark ext` の後に起動した agent をレビューの計測に数えない（GitHub issue #607）.

    review は決定系 doc の design-review を締めフロー 1 の前（t2 の後・publish の前）に呼ぶ。
    design-reviewer の agent が publish の窓（t0 から publish まで）に入ると、体数の申告と
    `dispatch.agents` が食い違い、wave 本数も期待を超える。上限を t2 にしない理由は
    `FleetSpanGuardTest`（t2 の後に起動した agent で早すぎる t2 を検出している）.
    """

    def _run(self, with_ext: bool) -> dict:
        t0 = int(time.time()) - 1200
        base = datetime.fromtimestamp(t0, tz=timezone.utc).replace(tzinfo=None)
        # fleet の 2 体（t0+20 / +25）と、ext（t0+470）の後に起動した 1 体（t0+500）
        self.write_transcript([[20, 25], [500]], ends={0: 200, 1: 210, 2: 600}, base=base)
        marks = {"t0": t0, "t1": t0 + 10, "w": t0 + 310, "t2": t0 + 410}
        if with_ext:
            marks["ext"] = self.ext_epoch = t0 + 470
        self.timeline(**marks)
        self.publish(env=self.env_home())
        return self.last_payload()

    def test_agents_after_ext_are_not_counted(self):
        p = self._run(with_ext=True)
        self.assertEqual(p["dispatch"]["agents"], 2, "ext の後の agent を数えている")
        self.assertEqual(p["tokens"]["sub_agents"], 2)
        self.assertEqual(p["dispatch"]["wave_sizes"], [2])
        # main と closing には design-review の分が入るので、集計側が層を分ける印を残す
        until = datetime.fromtimestamp(self.ext_epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
        self.assertEqual(p["tokens"]["agents_until"], until)

    def test_without_ext_nothing_changes(self):
        """打点が無い回（委譲しない回・self-review）は上限を付けない."""
        p = self._run(with_ext=False)
        self.assertEqual(p["dispatch"]["agents"], 3)
        self.assertEqual(p["tokens"]["sub_agents"], 3)
        self.assertNotIn("agents_until", p["tokens"])

    def test_main_side_is_not_fenced(self):
        """main の消費は締めフローを含めて窓に入れる契約なので、上限を掛けない."""
        base = datetime(2026, 8, 18, 1, 0, 0)
        self.write_transcript([[20], [500]], ends={0: 200, 1: 600}, base=base,
                              main_models=("claude-opus-5",) * 700)
        session = str(self.home / ".claude" / "projects" / self.slug() / "s1.jsonl")
        full = json.loads(self.run_script(MEASURE, "--json", "--session", session,
                                          env=self.env_home()).stdout)
        cut = json.loads(self.run_script(MEASURE, "--json", "--session", session,
                                         "--agents-until", "2026-08-18T01:05:00",
                                         env=self.env_home()).stdout)
        self.assertEqual((full["sub_agents"], cut["sub_agents"]), (2, 1))
        self.assertEqual(cut["main"], full["main"], "main 側まで絞っている")

    def test_sub_line_exactly_at_the_limit_is_excluded(self):
        """上限は「その時刻より前」: 上限と同じ timestamp の sub の行も外す."""
        base = datetime(2026, 8, 18, 1, 0, 0)
        self.write_transcript([[20], [500]], ends={0: 200, 1: 600}, base=base)
        session = str(self.home / ".claude" / "projects" / self.slug() / "s1.jsonl")
        # 2 体目の起動行の timestamp そのもの（終了行は上限より後なので、起動行だけが境界に乗る）
        at = (base + timedelta(seconds=500)).isoformat() + "Z"
        cut = json.loads(self.run_script(MEASURE, "--json", "--session", session,
                                         "--agents-until", at, env=self.env_home()).stdout)
        self.assertEqual(cut["sub_agents"], 1)

    def test_ext_keeps_the_first_mark(self):
        """2 件目の doc の前に打ち直しても最初の値を残す（後ろへずらすと 1 件目の agent が窓に入る）."""
        path = self.ts_file()
        self.timing("mark", "ext")
        first = self.timing("ext").stdout.strip()
        self.assertRegex(first, r"^[0-9]+$")
        path.write_text(path.read_text(encoding="utf-8").replace(
            "ext %s" % first, "ext %d" % (int(first) - 100)), encoding="utf-8")
        self.timing("mark", "ext")
        self.assertEqual(self.timing("ext").stdout.strip(), str(int(first) - 100))
        self.assertEqual(path.read_text(encoding="utf-8").count("ext "), 1)

    def test_ext_is_empty_when_absent(self):
        self.ts_file()
        self.assertEqual(self.timing("ext").stdout, "\n")


class RetroFleetSpanTest(RetroFixture):
    """矛盾した回を中央値・相関の分母から外す（GitHub issue #207 の期待動作 4）.

    **既に publish 済みの回にも効かせる** — publish 側のガードはこれから publish する回に
    しか掛からないが、汚染された値はもう集計に入っている（#199 と同じ理由）。
    """

    def _row(self, fleet: int, span: int, agents: int = 8, window: str = "since-t0",
             gaps: list | None = None) -> dict:
        return {"effort": "high", "size_tier": "medium",
                "measurement_gaps": [] if gaps is None else gaps,
                "duration_fleet_min": fleet,
                "agents": {"explorer": 2, "reviewer": agents - 2},
                "tokens": {"schema": 3, "window": window, "main_output_k": 10.0,
                           "sub_output_k": 20.0, "sub_cache_read_k": 30.0, "sub_agents": agents},
                "dispatch": {"agents": agents, "waves": 2, "wave_sizes": [2, agents - 2],
                             "schema": 4, "verdict": "batched", "span_sec": span,
                             "max_solo_run": 1, "max_inter_wave_sec": 60}}

    def _json(self) -> dict:
        r = self.run_script(RETRO, env=self._env())
        self.assertNotIn("Traceback", r.stderr, "retro が例外で死んでいる")
        return json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)

    def test_a_contradicting_row_is_kept_in_the_denominator_of_the_gap(self):
        """**倒したあとの回も判定母数に残す** — 外すと分子だけ消えて欠測率が常に 0 になる."""
        self._events([self._row(-1, 2457, gaps=["fleet-span-mismatch"]),
                      self._row(46, 1902)])
        self.assertEqual(self._json()["fleet_span"]["judged"], 2,
                         "倒した回が分母から抜けている（自己参照で欠測率が 0 になる）")

    def test_an_already_published_contradiction_is_excluded_from_the_medians(self):
        """publish 前に焼かれた 0 も集計から外す（ガードだけでは既存データが直らない）."""
        self._events([self._row(0, 2457), self._row(40, 2400), self._row(42, 2400)])
        j = self._json()
        self.assertEqual(j["fleet_span"]["conflict"], 1, "矛盾を検出できていない")
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("判定できた 3 件中 1 件", out, "分母と矛盾件数を出していない")

    def test_a_session_window_is_never_judged(self):
        """窓が `session` の回は起点に下限が無いので突合できない（判定対象にしない）."""
        self._events([self._row(0, 2457, window="session") for _ in range(3)])
        self.assertEqual(self._json()["fleet_span"], {"judged": 0, "conflict": 0})

    def test_a_dropped_row_without_the_marker_is_not_judgeable(self):
        """欠測（-1）でマーカーも無い回は**判定できていない**（判定して問題無しではない）.

        ここを緩めると、別の理由で欠測に倒れた回（late-publish 等）が分母に入り、
        欠測率が実際より低く出る。`and` を `or` に緩める変異 2 つを殺す。
        """
        self._events([self._row(-1, 2457, gaps=[]),
                      self._row(-1, 2457, gaps=["late-publish"])])
        self.assertEqual(self._json()["fleet_span"], {"judged": 0, "conflict": 0})

    def test_a_row_without_dispatch_is_not_judgeable(self):
        """突合の材料（`dispatch`）が無い回は判定対象にしない."""
        rows = []
        for _ in range(3):
            r = self._row(0, 2457)
            del r["dispatch"]
            rows.append(r)
        self._events(rows)
        self.assertEqual(self._json()["fleet_span"]["judged"], 0)

    def test_a_zero_span_is_not_judgeable(self):
        """`span_sec` が 0 の回（agent 1 体 = `verdict: single`）は突合できない.

        幅が 0 なら「区間が覆えていない」は原理的に成立しない。境界を 1 つ狭める変異を殺す。
        """
        self._events([self._row(0, 0) for _ in range(3)])
        self.assertEqual(self._json()["fleet_span"], {"judged": 0, "conflict": 0})

    def test_a_non_integer_span_does_not_kill_the_run(self):
        """`--logs` は他マシン・他版のログも読むので型の保証が無い（#211 と同型）.

        ガードが緩むと `span_sec` の比較で `TypeError` になり、**retro が rc 0 のまま
        出力ごと消える**。判定を諦めて集計は続ける。
        """
        self._events([self._row(0, 0) | {"dispatch": dict(self._row(0, 0)["dispatch"],
                                                          span_sec="2457")}
                      for _ in range(3)])
        r = self.run_script(RETRO, env=self._env())
        self.assertNotIn("Traceback", r.stderr, "型判定が緩んで retro が死んでいる")
        self.assertTrue(r.stdout.strip(), "stdout が空（沈黙死）")
        self.assertEqual(self._json()["fleet_span"]["judged"], 0)

    def test_an_already_dropped_row_is_not_counted_as_a_conflict(self):
        """倒し済みの回を矛盾として二重に数えない（`measured` が既に外している）.

        数えると「publish 後も矛盾が残っている」と読まれ、ガードが効いていないように見える。
        """
        self._events([self._row(-1, 2457, gaps=["fleet-span-mismatch"]),
                      self._row(46, 1902)])
        self.assertEqual(self._json()["fleet_span"]["conflict"], 0,
                         "倒し済みの回を矛盾として再計上している")

    def test_the_conflict_boundary_is_inclusive(self):
        """スパンが余裕ちょうどに等しい回は矛盾（`>=` を `>` に狭める変異を殺す）.

        publish 側の境界（`FleetSpanGuardTest`）と同じ式を集計側でも持つので、
        片方だけ緩むと publish 済みデータと再計算がずれる。
        """
        self._events([self._row(40, 2460), self._row(40, 2459), self._row(40, 2400)])
        self.assertEqual(self._json()["fleet_span"]["conflict"], 1,
                         "境界ちょうどの回を矛盾として数えていない")

    def test_a_zero_minute_fleet_is_still_a_measurement(self):
        """fleet が 0 分の回は**実測**であって欠測ではない（相関の分母に入れる）.

        `fleet >= 0` を `fleet > 0` に狭める変異を殺す。0 を落とすと「速い回」だけが
        構造的に相関から消える。
        """
        self._events([self._row(0, 30), self._row(10, 300), self._row(20, 600)])
        self.assertEqual(self._json()["agents_fleet_n"], 3, "fleet 0 分の回を落としている")

    def test_the_denominator_is_an_integer(self):
        """`gap_denom` は int を返す契約（#211 — str を返すと retro が沈黙死する）."""
        self._events([self._row(-1, 2457, gaps=["fleet-span-mismatch"]) for _ in range(6)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("fleet-span-mismatch", out, "シグナルに出ていない（分母が壊れている）")
        self.assertIn("t2 を全 agent の回収後に", out, "是正先が既定文言に落ちている")


class RetroStaleLayerTest(RetroFixture):
    """層別の ⚠️ は窓の中に回が入った層だけで判定する（GitHub issue #302）.

    もう使っていない世代の層は増えないので率が下がらず、閾値を超えたまま毎回鳴っていた（実測: 素の集計の
    ⚠️ 5 件中 4 件）。窓は母集団の最新の回から 30 日。題材は真の空振り率（閾値 20%・下限 10）。
    """

    SIG = "真の空振り率（報告 0 件かつ付録推奨 0）が "

    def _run(self, gen: str, silent: bool) -> dict:
        r = {"effort": "high", "size_tier": "medium", "measurement_gaps": [],
             "models": self._models("claude-%s" % gen),
             "pre_adjust_counts": {"schema": 2, "blocker": 0, "critical": 0, "major": 1, "minor": 0},
             "blocker_count": 0, "critical_count": 0, "major_count": 0 if silent else 1,
             "minor_count": 0, "appendix": {"schema": 1, "listed": 0, "recommended": 0},
             "plugin_version": self.PLUGIN_VERSION}
        return r

    def _dated(self, spec: list[tuple[str, str, int, int]]) -> None:
        """`(日付, 世代, 総数, 真の空振り数)` の並びからイベントを作る（時刻は日付の中で連番）."""
        rows = []
        for day, gen, total, silent in spec:
            for i in range(total):
                rows.append(("%sT00:%02d:00Z" % (day, i), self._run(gen, i < silent)))
        self._write_rows(rows)

    def _write_rows(self, rows: list[tuple[str, dict]]) -> None:
        (self.root / ".claude").mkdir(exist_ok=True)
        (self.root / ".claude" / "events.jsonl").write_text(
            "\n".join(json.dumps({"ts": ts, "plugin": "code-review:self-review",
                                  "event": "review:completed", "payload": r}, ensure_ascii=False)
                      for ts, r in rows) + "\n", encoding="utf-8")

    def _out(self, *args: str) -> str:
        r = self.run_script(RETRO, *args, env=self._env())
        self.assertNotIn("Traceback", r.stderr, "retro が例外で死んでいる")
        self.assertIn("## レビュー振り返り", r.stdout)
        return r.stdout

    def test_a_layer_without_runs_in_the_window_moves_to_health(self):
        self._dated([("2026-08-20", "opus-4-8", 10, 5), ("2026-10-10", "opus-5-5", 10, 0)])
        out = self._out()
        self.assertNotIn(self.SIG, self.signals(out), "過去の層で ⚠️ が鳴っている")
        self.assertIn("過去の層（母集団の最新の回から 30 日、回の入っていない層 / #302）: 真の空振り率の "
                      "`opus-4-8` 層（最後の回 08-20・5/10）は ⚠️ の条件に当たったまま", out)
        self.assertIn("⚠️ から外した: 過去の層 1 件 / 決定済み 0 件", out)

    def test_a_layer_with_a_run_in_the_window_still_rings(self):
        """境界: 最後の回が窓の起点ちょうど（最新の回 10-10T00:09 の 30 日前）なら、層ごと判定する."""
        rows = [("2026-08-20T00:%02d:00Z" % i, self._run("opus-4-8", i < 5)) for i in range(9)]
        rows.append(("2026-09-10T00:09:00Z", self._run("opus-4-8", False)))
        rows += [("2026-10-10T00:%02d:00Z" % i, self._run("opus-5-5", False)) for i in range(10)]
        self._write_rows(rows)
        out = self._out()
        self.assertIn(self.SIG + "50%（`opus-4-8` 層", self.signals(out))
        self.assertNotIn("過去の層", out)
        self.assertNotIn("⚠️ から外した", out, "外していないのに件数の行を出している")

    def test_the_window_counts_from_the_newest_run_not_the_clock(self):
        """古いログだけを読む集計で全層を過去にしない（最新の回が窓の起点）."""
        self._dated([("2026-08-20", "opus-4-8", 10, 5)])
        self.assertIn(self.SIG + "50%（`opus-4-8` 層", self.signals(self._out()))

    def test_the_total_is_rebuilt_from_live_layers(self):
        """下限未満の過去の層が累計に残ると、累計で鳴り続ける（9/18 = 50%）. 窓の中の層だけなら 1/10."""
        self._dated([("2026-08-20", "opus-4-8", 8, 8), ("2026-10-10", "opus-5-5", 10, 1)])
        out = self._out()
        self.assertNotIn(self.SIG, self.signals(out), "過去の層の値で累計が鳴っている")
        self.assertNotIn("判定を保留", out, "増えない層をあと N 件で判定可能と出している")

    def test_the_total_says_it_left_out_past_layers(self):
        """累計で鳴るときは、過去の層を外したことを添える。境界: 窓の中の層の合計がちょうど下限 10."""
        self._dated([("2026-08-20", "opus-4-8", 3, 0), ("2026-10-10", "opus-5-5", 5, 3),
                     ("2026-10-11", "opus-5", 5, 2)])
        sig = self.signals(self._out())
        self.assertIn(self.SIG + "50%（累計 / 5/10）", sig)
        self.assertIn("過去の層（母集団の最新の回から 30 日、回の入っていない層）は累計から外した", sig)

    def test_the_total_does_not_mention_past_layers_without_any(self):
        self._dated([("2026-10-10", "opus-5-5", 5, 3), ("2026-10-11", "opus-5", 5, 2)])
        sig = self.signals(self._out())
        self.assertIn(self.SIG + "50%（累計 / 5/10）", sig)
        self.assertNotIn("累計から外した", sig)

    def test_a_past_layer_under_the_threshold_is_not_listed(self):
        """過去の層でも、条件に当たっていなければ控えに出さない（外した件数にも数えない）."""
        self._dated([("2026-08-20", "opus-4-8", 10, 1), ("2026-10-10", "opus-5-5", 10, 0)])
        out = self._out()
        self.assertNotIn("過去の層", out)
        self.assertNotIn("⚠️ から外した", out)

    def test_runs_with_an_unreadable_timestamp_stay_in_the_window(self):
        """ts を読めない回だけの層は窓の中に置く（最後の回が分からない層を黙って外さない）."""
        rows = [("bogus-%d" % i, self._run("opus-5", i < 5)) for i in range(10)]
        rows += [("2026-10-10T00:%02d:00Z" % i, self._run("opus-5-5", False)) for i in range(10)]
        self._write_rows(rows)
        self.assertIn(self.SIG + "50%（`opus-5` 層", self.signals(self._out()))

    def test_no_readable_timestamp_at_all_keeps_every_layer(self):
        self._write_rows([("bogus-%d" % i, self._run("opus-4-8", i < 5)) for i in range(10)])
        self.assertIn(self.SIG + "50%（`opus-4-8` 層", self.signals(self._out()))

    def test_past_layers_are_listed_in_json(self):
        self._dated([("2026-08-20", "opus-4-8", 10, 5), ("2026-10-10", "opus-5-5", 10, 0)])
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        self.assertEqual(j["signals_excluded"]["live_since"], "2026-09-10T00:09:00Z")
        self.assertEqual(j["signals_excluded"]["past"],
                         [{"signal": "真の空振り率", "layer": "opus-4-8", "last": "2026-08-20T00:09:00Z",
                           "numer": 5, "denom": 10}])
        self.assertEqual(j["signals_excluded"]["decided"], [])

    def test_a_past_verdict_layer_does_not_ring(self):
        """反証 verdict の uncertain / refuted も同じ窓で扱う."""
        def verdict(gen, uncertain):
            return {"effort": "high", "measurement_gaps": [], "models": self._models("claude-%s" % gen),
                    "adversarial_verify": {"fired": True, "skip_reason": None, "gate_schema": 2,
                                           "calibration_schema": 3, "confirmed": 5 - uncertain,
                                           "refuted": 0, "uncertain": uncertain,
                                           "severity_inflated": 0, "contested": 0}}
        rows = [("2026-08-20T00:%02d:00Z" % i, verdict("opus-4-8", 2)) for i in range(5)]
        rows += [("2026-10-10T00:%02d:00Z" % i, verdict("opus-5-5", 0)) for i in range(5)]
        self._write_rows(rows)
        out = self._out()
        self.assertNotIn("uncertain が", self.signals(out))
        self.assertIn("反証の uncertain 率の `3/opus-4-8` 層（最後の回 08-20・10/25）", out)

    def test_a_live_verdict_layer_still_rings(self):
        """境界: refuted がちょうど閾値の 20%（5/25）で鳴る."""
        rows = [("2026-10-10T00:%02d:00Z" % i, {
            "effort": "high", "measurement_gaps": [], "models": self._models("claude-opus-5-5"),
            "adversarial_verify": {"fired": True, "skip_reason": None, "gate_schema": 2,
                                   "calibration_schema": 3, "confirmed": 4, "refuted": 1,
                                   "uncertain": 0, "severity_inflated": 0, "contested": 0}})
            for i in range(5)]
        self._write_rows(rows)
        self.assertIn("refuted が 20%。反証バッチサイズ", self.signals(self._out()))

    def test_a_live_verdict_layer_rings_at_the_minimum_count(self):
        """境界: verdict がちょうど下限の 20 件で、uncertain がちょうど閾値の 15%（3/20）."""
        rows = [("2026-10-10T00:%02d:00Z" % i, {
            "effort": "high", "measurement_gaps": [], "models": self._models("claude-opus-5-5"),
            "adversarial_verify": {"fired": True, "skip_reason": None, "gate_schema": 2,
                                   "calibration_schema": 3, "confirmed": 4 - (i < 3), "refuted": 0,
                                   "uncertain": int(i < 3), "severity_inflated": 0, "contested": 0}})
            for i in range(5)]
        self._write_rows(rows)
        self.assertIn("uncertain が 15%。反証 effort を max に戻す条件", self.signals(self._out()))


class RetroLayeredSignalTest(RetroFixture):
    """⚠️ の発火判定を世代で層別する（GitHub issue #209）.

    表は #191 で世代別になったが**判定だけ累計のまま**で、母集団の違う層を平均する形が
    残っていた（実測: 反証不発が opus-4-8 で 78% あったのに累計 43% で閾値 50 に届かず、
    9 日 18 レビューの検出崩壊が一度もシグナルに載らなかった）。

    **累計フォールバックを消さない**のがこの実装の核心。既定母集団ではどの層も下限に
    届かないので、層別だけにすると**いま鳴っている行が消えて「該当なし」と読まれる**。
    """

    # **題材は真の空振りの ⚠️**（#249 以前は反証の不発だったが、反証の不発は ⚠️ から外した）。
    # 検証しているのは層別判定の共通の仕組み（`layered_signal`）で、題材の意味ではない。
    # 閾値は 20%・判定の下限は 10 件（`## 9` ではなく #210 の回復サイン）
    SIG = "真の空振り率（報告 0 件かつ付録推奨 0）が "

    def _silent(self, gen: str | None, silent: bool) -> dict:
        """1 回。`silent` が真なら報告 0 件かつ付録推奨 0（真の空振り）."""
        r = {"effort": "high", "size_tier": "medium", "measurement_gaps": [],
             "pre_adjust_counts": {"schema": 2, "blocker": 0, "critical": 0, "major": 1,
                                   "minor": 0},
             "blocker_count": 0, "critical_count": 0, "major_count": 0 if silent else 1,
             "minor_count": 0, "appendix": {"schema": 1, "listed": 0, "recommended": 0}}
        if gen is not None:
            r["models"] = self._models("claude-%s" % gen)
        return r

    def _rows(self, spec: list[tuple[str, int, int]]) -> None:
        """`(世代, 総数, 真の空振り数)` の並びからイベントを作る."""
        rows = []
        for gen, total, silent in spec:
            rows += [self._silent(gen, True) for _ in range(silent)]
            rows += [self._silent(gen, False) for _ in range(total - silent)]
        self._events(rows)

    def _out(self, *args: str) -> str:
        r = self.run_script(RETRO, *args, env=self._env())
        self.assertNotIn("Traceback", r.stderr, "retro が例外で死んでいる")
        self.assertTrue(r.stdout.strip(), "stdout が空（沈黙死）")
        return r.stdout

    def test_a_broken_layer_fires_even_when_the_total_is_diluted(self):
        """**層別判定の本体**。崩れた層が健全な層に薄められて消えない.

        累計 3/30 = 10% は閾値 20 に届かないが、`opus-4-8` 層は 30% で超えている。
        """
        self._rows([("opus-4-8", 10, 3), ("opus-5", 20, 0)])
        out = self._out()
        self.assertIn(self.SIG + "30%（`opus-4-8` 層", out, "崩れた層が鳴っていない")
        self.assertNotIn("累計で判定", out, "層で鳴ったのに累計へ落ちている")

    def test_every_layer_over_the_threshold_is_reported(self):
        """閾値を超えた層は全部出す（1 層だけ出すと残りが黙って落ちる）."""
        self._rows([("opus-4-8", 10, 5), ("fable-5", 12, 6), ("opus-5", 20, 0)])
        out = self._out()
        self.assertIn("`opus-4-8` 層", out)
        self.assertIn("`fable-5` 層", out)

    def test_the_total_still_fires_when_no_layer_is_judgeable(self):
        """**利用者が決めた方針の核心**。層別で判定できない間は累計で鳴らす.

        ここを落とすと、既定母集団では全層が下限未満なのでシグナルが丸ごと消える。
        """
        self._rows([("opus-4-8", 8, 6), ("opus-5", 4, 3)])
        out = self._out()
        self.assertIn("累計 / 9/12", out, "累計フォールバックが消えている")
        self.assertIn("層別では判定不能", out, "なぜ累計で判定したかを言っていない")
        self.assertIn("最大層 `opus-4-8` の分母 8・下限 10", out)

    def test_the_note_says_below_threshold_when_a_layer_was_judgeable(self):
        """判定できた層があったが閾値に届かなかった回は、注記の理由が変わる.

        「判定不能」と「判定したが閾値未満」は別の状態で、潰すと次に何を待てばよいかが
        読めなくなる。
        """
        self._rows([("opus-5", 10, 1), ("opus-4-8", 2, 2)])
        out = self._out()
        self.assertIn("累計 / 3/12", out)
        self.assertIn("`opus-5` が下限に達したが閾値に届かない", out)

    def test_a_hot_but_small_layer_is_held_rather_than_dropped(self):
        """**判定できる層が健全だと、崩れた少数層が累計にも埋もれる**（反証で検出）.

        `opus-5` は n=40 で健全、`unrecorded` は n=8 で全件が真の空振り。累計 8/48 = 17% は
        閾値に届かないので ⚠️ は出ない。**⚠️ に出さないのは正しい**（下限未満は
        「まだ行動しない」という判断）が、黙ると「該当なし」と読まれるので保留として残す。
        """
        rows = [self._silent("opus-5", False) for _ in range(40)]
        rows += [self._silent(None, True) for _ in range(8)]
        self._events(rows)
        out = self._out()
        self.assertNotIn(self.SIG, self.signals(out), "下限未満の層で ⚠️ を出している")
        self.assertIn("判定を保留", out, "崩れた層が黙って落ちている")
        self.assertIn("`unrecorded` 層が閾値を超えている（8/8）", out)

    def test_the_hold_floor_is_inclusive(self):
        """保留の下限は「その値を含む」（境界を 1 つ狭める変異を殺す）.

        下限ちょうどの層を落とすと、単発点灯を防ぐつもりで**拾うべき層まで捨てる**。
        """
        self._rows([("opus-5", 30, 0), ("opus-4-8", 5, 5)])
        out = self._out()
        self.assertNotIn(self.SIG, self.signals(out), "前提: ⚠️ は出ない（累計 14%）")
        self.assertIn("`opus-4-8` 層が閾値を超えている（5/5）", out, "下限ちょうどの層を捨てている")

    def test_the_hold_says_how_many_more_samples_are_needed(self):
        """保留行に「あと N 件で判定可能」を出す（GitHub issue #230）.

        版で絞った窓では保留が主要な出力になるので、件数が無いと読み直す時期が決まらない。
        N は下限 − 層の分母（10 − 6 = 4）。分子ではなく分母から引くことを縛る。
        """
        self._rows([("opus-5", 30, 0), ("opus-4-8", 6, 5)])
        out = self._out()
        self.assertIn("`opus-4-8` 層が閾値を超えている（5/6）が、下限 10 に届かないので"
                      "**判定を保留**（**あと 4 件で判定可能** / 累計では", out)

    def test_the_hold_is_exported_to_json_with_the_remaining_count(self):
        """`--json` の `pending` に全層と残り件数を出す（テキストの 2 層切りに依存しない）."""
        self._rows([("opus-5", 30, 0), ("opus-4-8", 6, 5)])
        r = self.run_script(RETRO, "--json", env=self._env())
        self.assertEqual(r.returncode, 0, r.stderr)
        pending = json.loads(r.stdout)["pending"]
        self.assertIn({"signal": "真の空振り率", "layer": "opus-4-8", "numer": 5,
                       "denom": 6, "min_n": 10, "remaining": 4}, pending)

    def test_the_hold_does_not_call_a_narrowed_population_cumulative(self):
        """母集団を絞った実行では「累計では」と言わない（絞った後の全体であって累計ではない）."""
        self._rows([("opus-5", 30, 0), ("opus-4-8", 6, 5)])
        out = self._out("--last", "36")
        self.assertIn("あと 4 件で判定可能** / 絞り込んだ集計全体でも閾値に届かず", out)
        self.assertNotIn("/ 累計では閾値に届かず", out)

    def _meta(self, gen: str, fired: bool, gate: int = 4) -> dict:
        return {"effort": "high", "size_tier": "medium", "measurement_gaps": [],
                "models": self._models("claude-%s" % gen),
                "meta_reviewer": {"gate_schema": gate, "fired": fired,
                                  "skip_reason": None if fired else "effort-band",
                                  "findings_added": 1 if fired else 0}}

    def test_a_layer_that_never_fired_meta_is_reported(self):
        """meta の起動ゼロも層別で判定する（`== 0` を反転する変異を殺す）."""
        self._events([self._meta("opus-4-8", False) for _ in range(8)]
                     + [self._meta("opus-5", True) for _ in range(8)])
        out = self._out()
        self.assertIn("起動対象 8 件（`opus-4-8` 層", out, "起動ゼロの層が鳴っていない")

    def test_meta_samples_before_the_new_gate_are_not_judged(self):
        """`gate_schema` 3 の回（effort と MAJOR 3 件で起動した時期）は判定に入れない（#655）."""
        self._events([self._meta("opus-4-8", False, gate=3) for _ in range(8)])
        self.assertNotIn("1 度も起動していない", self._out())

    def test_a_layer_that_did_fire_meta_is_not_reported_as_dead(self):
        """起動している層を「1 度も起動していない」と言わない（判定の反転を殺す）."""
        self._events([self._meta("opus-5", True) for _ in range(12)])
        self.assertNotIn("1 度も起動していない", self._out())

    def test_a_single_sample_layer_is_not_held(self):
        """保留にも下限を置く（**単発点灯の防止** / `GAP_MIN_N` と同じ流儀）.

        置かないと n=1 の層が毎回並び、「⚠️ が出たときだけ行動する」契約の可読性が落ちる
        （実測: 既定母集団で n=1 の層が 3 本並んだ）。
        """
        self._rows([("opus-5", 10, 0), ("opus-4-8", 2, 2)])
        self.assertNotIn("判定を保留", self._out(), "単発の層を保留に出している")


class RetroMissingReportCountTest(RetroFixture):
    """報告件数の欠測を「報告 0」と読まない（GitHub issue #212）.

    #203 が `pre_adjust_counts` の語彙違反について同じ理由で母集団から外したのと同型。
    そちらのコメントが失敗の形をそのまま書いている（実数が 0 として分子に入り歩留まりを
    下振れさせる）。**縮退先は欠測であって誤値ではない**（`## 13.1`）。

    実害の実例: このリポジトリの唯一の opus-4-8 サンプルが、報告件数フィールドを
    持たないだけで**歩留まり 0.0%** として表に出ていた（#210 の「4.8 で検出が死んでいる」
    という読みを裏付ける形で）。
    """

    def _row(self, pre_major: int, reported: int | None, appendix: bool = False) -> dict:
        r = {"effort": "high", "size_tier": "medium", "measurement_gaps": [],
             "severity_threshold": "MAJOR",
             "pre_adjust_counts": {"schema": 2, "blocker": 0, "critical": 0,
                                   "major": pre_major, "minor": 0}}
        if reported is not None:
            r.update({"blocker_count": 0, "critical_count": 0,
                      "major_count": reported, "minor_count": 0})
        if appendix:
            r["appendix"] = {"schema": 1, "listed": 3, "recommended": 1}
        return r

    def _out(self) -> str:
        r = self.run_script(RETRO, env=self._env())
        self.assertNotIn("Traceback", r.stderr, "retro が例外で死んでいる")
        self.assertTrue(r.stdout.strip(), "stdout が空（沈黙死）")
        return r.stdout

    def test_a_run_without_report_counts_is_not_a_zero_yield(self):
        """**欠測の回を歩留まりの母集団に入れない**（検出したのに全部捨てた回に化ける）."""
        self._events([self._row(9, None), self._row(10, 5)])
        out = self._out()
        self.assertNotIn("検出 9 → 報告 0", out, "欠測の回が 0% の行を作っている")
        self.assertIn("1 件は報告件数を 1 つも申告しておらず母集団から外した", out,
                      "除外した事実を残していない")
        # **判定できた行があるなら「判定対象なし」を出さない**。両方出ると、
        # 除外の通知が「歩留まりを測れていない」という別の意味に読まれる
        self.assertNotIn("歩留まり**: 判定対象なし", out,
                         "行があるのに判定対象なしを併記している")

    def test_a_genuinely_zero_report_is_still_counted(self):
        """**本当に 0 件の回は従来どおり数える**（非退行の表明）.

        ここを一緒に落とすと、recall が落ちた回まで母集団から消えて
        「歩留まりは健全」に見える — 直そうとしている誤読の裏返しになる。
        """
        self._events([self._row(9, 0), self._row(10, 5)])
        out = self._out()
        self.assertIn("検出 19 → 報告 5", out, "本当に 0 件の回まで外している")
        self.assertNotIn("報告件数を 1 つも申告しておらず", out)

    def _row_bt(self, pre_major: int, below_major: int, reported: int | None) -> dict:
        r = self._row(pre_major, reported)
        r["below_threshold_counts"] = {"blocker": 0, "critical": 0, "major": below_major,
                                       "minor": 0}
        return r

    def test_a_missing_count_is_not_a_written_then_dropped_finding(self):
        """内訳（#146）でも欠測を「本文を書いてから捨てた」に数えない（#213 / 3 箇所目）.

        `or 0` で `post` が 0 に化けると `written − post` が全部 `dropped` になり、
        申告していないだけの回が 100% の行を作る（実測: mixed 世代の 1 行）。
        """
        self._events([self._row_bt(7, 6, None), self._row_bt(10, 4, 5)])
        out = self._out()
        self.assertNotIn("本文を書いてから捨てた: 1 件（100.0%）", out, "欠測が dropped に入っている")
        self.assertIn("本文を書いてから捨てた: 1 件（16.7%）", out, "本当の値が出ていない")
        self.assertIn("1 件は報告件数を 1 つも申告しておらず母集団から外した", out)

    def test_yield_and_breakdown_share_the_same_n_per_layer(self):
        """**隣り合う 2 表の同一層の n を揃える**（#191 のセルフレビュー指摘 / #213 の発見経緯）.

        欠測ゲートが片方にしか無いと、同一層で n=21 と n=23 のように割れる。
        """
        self._events([self._row_bt(7, 6, None), self._row_bt(10, 4, 5), self._row_bt(3, 1, 2)])
        out = self._out()
        y = re.search(r"schema>=2/threshold=MAJOR: n=(\d+) / 検出", out)
        b = re.search(r"schema>=2/threshold=MAJOR: n=(\d+) / 本文を書いた", out)
        self.assertTrue(y and b, "両表の行が出ていない")
        self.assertEqual(y.group(1), b.group(1), "歩留まりと内訳で同一層の n が割れている")

    def test_the_breakdown_notice_survives_total_exclusion(self):
        """全件除外で 0 行になっても通知は出す（#212 が踏んだ穴を繰り返さない）."""
        self._events([self._row_bt(7, 6, None), self._row_bt(5, 5, None)])
        out = self._out()
        self.assertIn("検出 → 報告の内訳**: 判定対象なし（**2 件は報告件数を", out)

    def test_a_missing_count_is_not_counted_as_a_silent_run(self):
        """付録側も同じ（`apx_silent` は #210 の看板の数字の分子）."""
        self._events([self._row(9, None, appendix=True) for _ in range(2)])
        out = self._out()
        self.assertIn("報告件数を 1 つも申告しておらず母集団から外した", out)
        self.assertNotIn("報告 0 件の回 2 件", out, "欠測を空振りに数えている")

    def test_a_genuinely_silent_run_with_an_appendix_is_still_counted(self):
        """付録側でも本当に 0 件の回は数える（#168 の「付録に救われた回」の判定）."""
        self._events([self._row(9, 0, appendix=True) for _ in range(2)])
        out = self._out()
        self.assertIn("報告 0 件の回 2 件のうち 2 件は推奨あり", out)


class ReportCountContractTest(ScriptTestBase):
    """報告件数 4 フィールドの契約（GitHub issue #215 → #238 で fail-fast に格上げ）.

    #215 は gap `payload:report_counts.missing` を立てるだけだった（#203 と同じ「止めると
    計測が丸ごと消える」判断）が、検知だけでは欠測が止まらず現行版でも count キーそのものを
    持たない回が出続けた。**publish は書き込まずに止め、埋め直して再実行させる**（打点ファイルは
    残るので同じ値が取れる）。`missing` の gap は旧版のイベントにだけ残る。
    """

    def _payload(self, **counts) -> dict:
        p = {k: (dict(v) if isinstance(v, dict) else v) for k, v in BASE_PAYLOAD.items()}
        for k in ("blocker_count", "critical_count", "major_count", "minor_count"):
            p.pop(k, None)
        p.update(counts)
        # `findings_class` の合計は報告件数と一致させる契約（不一致は fail-fast）。
        # ここで測りたいのは欠測の検出なので、突合の方は常に整合させておく
        total = sum(v for v in counts.values() if isinstance(v, int) and not isinstance(v, bool))
        p["findings_class"] = {"lint": 0, "test": 0, "judgement": total}
        return p

    def test_a_missing_count_is_fatal_and_writes_nothing(self):
        """部分欠測でも止める。**イベントは書かない**（欠測回を母集団に入れない）."""
        res = self.publish(self._payload(blocker_count=0, critical_count=0, major_count=1))
        self.assertNotEqual(res.returncode, 0, "欠測で publish を通している")
        self.assertEqual(self.events(), [], "止めたのにイベントを書いている")
        self.assertIn("minor_count", res.stderr, "どのフィールドが欠けたかを言っていない")
        self.assertIn("publish をやり直す", res.stderr, "再実行を促していない")

    def test_a_fully_absent_payload_is_fatal(self):
        """実データの型（2026-09-09 / 09-16T11:33）: count キーそのものが無い."""
        res = self.publish(self._payload())
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(self.events(), [])
        for k in ("blocker_count", "critical_count", "major_count", "minor_count"):
            self.assertIn(k, res.stderr)

    def test_zero_is_not_missing(self):
        """**0 件は欠測ではない**（4 つとも 0 の回は正当）."""
        res = self.publish(self._payload(blocker_count=0, critical_count=0, major_count=0,
                                         minor_count=0))
        self.assertEqual(res.returncode, 0, "0 件を欠測として止めている")
        self.assertNotIn("payload:report_counts.missing", self.last_payload()["measurement_gaps"])

    def test_a_complete_payload_raises_no_gap(self):
        res = self.publish(self._payload(blocker_count=0, critical_count=1, major_count=2,
                                         minor_count=3))
        self.assertEqual(res.returncode, 0)
        self.assertNotIn("payload:report_counts.missing", self.last_payload()["measurement_gaps"])

    def test_a_boolean_is_not_a_count(self):
        """`true` は件数ではない（JSON の bool を int と読まない）."""
        res = self.publish(self._payload(blocker_count=0, critical_count=0, major_count=True,
                                         minor_count=0))
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(self.events(), [])

    def test_the_missing_gap_is_never_written_by_the_current_publish(self):
        """`missing` は旧版のイベントにだけ残る識別子 — 現行 publish が焼くことはない."""
        self.publish(self._payload(blocker_count=0, critical_count=0, major_count=1,
                                   minor_count=0))
        self.assertNotIn("report_counts.missing", json.dumps(self.events()))


class ReportCountNestedTest(ScriptTestBase):
    """報告件数の入れ子を publish が昇格して受理する（GitHub issue #238）.

    #215 の検知は防止になっておらず、現行版でも `counts: {…}` / `report_counts: {…}` の形が
    `missing` で弾かれていた（同日 4 件中 2 件）。**昇格した回は `nested` を立てる**（`missing`
    とは排他）— 値は救うが、フラット規約が破られた事実は残す。
    """

    def _payload(self, **extra) -> dict:
        p = {k: (dict(v) if isinstance(v, dict) else v) for k, v in BASE_PAYLOAD.items()}
        for k in ("blocker_count", "critical_count", "major_count", "minor_count"):
            p.pop(k, None)
        p.update(extra)
        # `findings_class` の合計は報告件数と一致させる契約。ここで見たいのは形なので常に整合させる
        p["findings_class"] = {"lint": 0, "test": 0, "judgement": 1}
        return p

    def _gaps(self) -> list:
        return [g for g in self.last_payload()["measurement_gaps"] if "report_counts" in g]

    def _top(self) -> list:
        p = self.last_payload()
        return [p.get(k) for k in ("blocker_count", "critical_count", "major_count", "minor_count")]

    def test_counts_nest_is_lifted_and_flagged_nested(self):
        res = self.publish(self._payload(counts={"blocker": 0, "critical": 0, "major": 1,
                                                 "minor": 0}))
        self.assertEqual(res.returncode, 0)
        self.assertEqual(self._top(), [0, 0, 1, 0], "入れ子をトップレベルへ昇格していない")
        self.assertEqual(self._gaps(), ["payload:report_counts.nested"],
                         "`nested` だけを立てる（`missing` と排他）")
        self.assertIn("`counts` の入れ子", res.stderr, "どの親キーだったかを言っていない")

    def test_uppercase_counts_nest_is_lifted(self):
        """実データの形（2026-09-12）."""
        self.publish(self._payload(counts={"BLOCKER": 0, "CRITICAL": 0, "MAJOR": 1, "MINOR": 0}))
        self.assertEqual(self._top(), [0, 0, 1, 0])
        self.assertEqual(self._gaps(), ["payload:report_counts.nested"])

    def test_report_counts_nest_with_suffix_is_lifted(self):
        """gap 識別子の名前を構造化した形（2026-09-16T07:19）."""
        res = self.publish(self._payload(report_counts={"blocker_count": 0, "critical_count": 0,
                                                        "major_count": 1, "minor_count": 0}))
        self.assertEqual(self._top(), [0, 0, 1, 0])
        self.assertEqual(self._gaps(), ["payload:report_counts.nested"])
        self.assertIn("`report_counts` の入れ子", res.stderr)

    def test_a_partial_nest_is_not_lifted_and_is_fatal(self):
        """3 つしか無い入れ子は救わない — 欠測として止まる（書き込みなし）."""
        res = self.publish(self._payload(counts={"blocker": 0, "critical": 0, "major": 1}))
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(self.events(), [])
        self.assertIn("blocker_count", res.stderr, "昇格せずに欠測として報告していない")

    def test_a_flat_payload_raises_neither_gap(self):
        self.publish(self._payload(blocker_count=0, critical_count=0, major_count=1,
                                   minor_count=0))
        self.assertEqual(self._gaps(), [])

    def test_the_lifted_counts_feed_the_findings_class_check(self):
        """昇格は `findings_class` 突合より前に効く（不一致なら fail-fast する）."""
        p = self._payload(counts={"blocker": 0, "critical": 0, "major": 2, "minor": 0})
        res = self.publish(p)
        self.assertNotEqual(res.returncode, 0, "昇格後の件数と findings_class の不一致を通している")
        self.assertIn("findings_class の合計", res.stderr)


class RetroNestedRecoveryTest(RetroFixture):
    """旧版の publish が弾いた入れ子を retro が読み側で回収する（#238）.

    gist は append-only の生イベント保管庫で過去行を直せない。publish 側で昇格済みの回は
    トップレベルに 4 キーがあるので、ここで数えるのは旧版で焼かれた行だけ。
    """

    def _row(self, **extra) -> dict:
        r = {"effort": "high", "size_tier": "medium", "measurement_gaps": [],
             "severity_threshold": "MAJOR",
             "pre_adjust_counts": {"schema": 2, "blocker": 0, "critical": 0,
                                   "major": 3, "minor": 0}}
        r.update(extra)
        return r

    def _out(self, *args) -> str:
        r = self.run_script(RETRO, *args, env=self._env())
        self.assertNotIn("Traceback", r.stderr)
        self.assertTrue(r.stdout.strip())
        return r.stdout

    def test_a_nested_row_rejoins_the_zero_rate_population(self):
        nested = self._row(counts={"blocker": 0, "critical": 0, "major": 0, "minor": 0})
        flat = self._row(blocker_count=0, critical_count=0, major_count=1, minor_count=0)
        self._events([nested, flat])
        out = self._out()
        self.assertNotIn("母数から外した", out, "入れ子の回を欠測として外している")
        self.assertIn("報告件数: 1 件は入れ子", out, "回収した件数を出していない")
        j = json.loads(self._out("--json"))
        self.assertEqual(j["measurement"]["nested_report_counts_recovered"], 1)
        # 回収した回は報告 0 件（4 つとも 0）として分子に入る＝ 2 件中 1 件が 0 件
        self.assertIn("| unrecorded | 2 | 1（50%） |", out, "回収した回が報告 0 件率の表に入っていない")

    def test_flat_rows_are_not_counted_as_recovered(self):
        self._events([self._row(blocker_count=0, critical_count=0, major_count=1, minor_count=0)
                      for _ in range(2)])
        out = self._out()
        self.assertNotIn("件は入れ子", out, "回収 0 件なのに行を出している")
        self.assertEqual(json.loads(self._out("--json"))["measurement"]
                         ["nested_report_counts_recovered"], 0)

    def test_a_row_already_lifted_by_publish_is_not_double_counted(self):
        """publish が昇格済み（トップレベル 4 キー + 親も残る + `nested` gap）の行は数えない."""
        lifted = self._row(blocker_count=0, critical_count=0, major_count=1, minor_count=0,
                           counts={"blocker": 0, "critical": 0, "major": 1, "minor": 0},
                           measurement_gaps=["payload:report_counts.nested"])
        self._events([lifted])
        self.assertEqual(json.loads(self._out("--json"))["measurement"]
                         ["nested_report_counts_recovered"], 0)

    def test_the_nested_gap_names_its_own_fix(self):
        self._events([self._row(blocker_count=0, critical_count=0, major_count=1, minor_count=0,
                                measurement_gaps=["payload:report_counts.nested"])
                      for _ in range(6)])
        out = self._out()
        self.assertIn("payload:report_counts.nested", out)
        self.assertIn("集計には載っている", out, "是正先が既定文言に落ちている")


class RetroMissingCountAttributionTest(RetroFixture):
    """除外した欠測を「旧版」と「現行版の埋め落とし」に分けて出す（#215）.

    除外は正しいが説明が誤っていた（全部「旧版の payload」）。現行版の埋め落としは
    **サンプルの損失**で、増えるなら SKILL 側を直す根拠になる。
    """

    def _row(self, gaps: list) -> dict:
        return {"effort": "high", "size_tier": "medium", "measurement_gaps": gaps,
                "severity_threshold": "MAJOR",
                "pre_adjust_counts": {"schema": 2, "blocker": 0, "critical": 0,
                                      "major": 3, "minor": 0}}

    def _out(self) -> str:
        r = self.run_script(RETRO, env=self._env())
        self.assertNotIn("Traceback", r.stderr)
        self.assertTrue(r.stdout.strip())
        return r.stdout

    def test_current_version_omissions_are_named_separately(self):
        self._events([self._row([]), self._row(["payload:report_counts.missing"]),
                      self._row(["payload:report_counts.missing"])])
        out = self._out()
        self.assertIn("3 件は母数から外した", out)
        self.assertIn("うち 2 件は現行版の埋め落とし", out, "旧版と現行版を分けていない")

    def test_the_table_and_the_empty_notice_are_exclusive(self):
        """判定できた行があるなら「判定対象なし」を併記しない（`and` を `or` に緩める変異を殺す）.

        両方出ると、除外の注記が「報告 0 件率を測れていない」という別の意味に読まれる。
        """
        with_counts = dict(self._row([]), blocker_count=0, critical_count=0,
                           major_count=1, minor_count=0)
        self._events([with_counts, self._row(["payload:report_counts.missing"])])
        out = self._out()
        self.assertIn("| 世代 | n | 報告 0 件 |", out, "前提: 表が出ている")
        self.assertIn("1 件は母数から外した", out)
        self.assertNotIn("報告 0 件率**: 判定対象なし", out, "行があるのに判定対象なしを併記している")

    def test_legacy_only_exclusions_do_not_claim_a_loss(self):
        """gap を持たない旧版だけなら「埋め落とし」とは言わない."""
        self._events([self._row([]), self._row([])])
        out = self._out()
        self.assertIn("2 件は母数から外した", out)
        self.assertNotIn("現行版の埋め落とし", out)

    def test_the_gap_names_its_own_fix(self):
        """`gap_hint` が既定の「テンプレートの記述漏れ」ではなく 4 つ必須の是正先を返す."""
        self._events([self._row(["payload:report_counts.missing"]) for _ in range(6)])
        out = self._out()
        self.assertIn("payload:report_counts.missing", out)
        self.assertIn("4 つとも必須で 0 件でも省かない", out, "是正先が既定文言に落ちている")


class RetroSkepticRemovalSignalTest(RetroFixture):
    """skeptic の価値率の ⚠️ は surface 起点の層（`gate_schema` 5 / #655）だけで判定する.

    xhigh/max 起点の時期（`gate_schema` 3〜4 / #264）は起動条件が違う別の母集団で、high 起点の時期
    （`gate_schema` 2）はロールバックで判断を終えている。混ぜて鳴らし続けると
    「⚠️ が出たときだけ行動する」契約が壊れる。
    """

    SIGNAL = "冷や読み skeptic の価値率が"

    def _row(self, gate: int, added: int) -> dict:
        return {"effort": "xhigh", "size_tier": "medium", "measurement_gaps": [],
                "severity_threshold": "MAJOR",
                "recall_skeptic": {"surface": True, "fired": True, "skip_reason": None,
                                   "launch": "rider", "gate_schema": gate,
                                   "attribution_schema": 2, "findings_added": added}}

    def _out(self) -> str:
        r = self.run_script(RETRO, env=self._env())
        self.assertNotIn("Traceback", r.stderr)
        self.assertTrue(r.stdout.strip())
        return r.stdout

    def test_rings_on_the_gated_layer(self):
        """15 件中 3 件（20%）は閾値 25% を割るので鳴る."""
        self._events([self._row(5, 1 if i < 3 else 0) for i in range(15)])
        out = self._out()
        self.assertIn(self.SIGNAL, out)
        self.assertIn("層の撤去を検討する", out)

    def test_silent_on_earlier_gate_samples(self):
        """同じ価値率でも `gate_schema` 4（xhigh/max 起点）や 2（high 起点）のサンプルだけなら鳴らさない."""
        for gate in (4, 2):
            with self.subTest(gate=gate):
                self._events([self._row(gate, 1 if i < 3 else 0) for i in range(15)])
                self.assertNotIn(self.SIGNAL, self._out())

    def test_silent_below_the_floor(self):
        """下限 15 件に届かなければ鳴らさない（14 件・価値 0）."""
        self._events([self._row(5, 0) for _ in range(14)])
        self.assertNotIn(self.SIGNAL, self._out())

    def test_silent_at_the_threshold(self):
        """価値率がちょうど 25%（16 件中 4 件）は鳴らさない."""
        self._events([self._row(5, 1 if i < 4 else 0) for i in range(16)])
        self.assertNotIn(self.SIGNAL, self._out())


class RetroSkepticLaunchGapTest(RetroFixture):
    """`payload:recall_skeptic.launch` の是正ヒント（GitHub issue #216）.

    既定の「テンプレートの記述漏れ」だと、埋める側は `## 16` を見て値を足すだけで済むと読む。
    この gap は集計が位置判定に落ちる暫定措置の合図なので、ヒントにそれを書く。
    """

    def _row(self, gaps: list) -> dict:
        return {"effort": "high", "size_tier": "medium", "measurement_gaps": gaps,
                "severity_threshold": "MAJOR",
                "recall_skeptic": {"fired": True, "skip_reason": None, "gate_schema": 2,
                                   "attribution_schema": 2, "findings_added": 1}}

    def _out(self) -> str:
        r = self.run_script(RETRO, env=self._env())
        self.assertNotIn("Traceback", r.stderr)
        self.assertTrue(r.stdout.strip())
        return r.stdout

    def test_the_gap_names_the_position_fallback(self):
        self._events([self._row(["payload:recall_skeptic.launch"]) for _ in range(6)])
        out = self._out()
        self.assertIn("payload:recall_skeptic.launch", out)
        self.assertIn("集計は位置ヒューリスティックに落ちる", out, "是正先が既定文言に落ちている")

    def test_the_hint_is_specific_to_this_gap(self):
        """別の gap にこのヒントを付けない（`==` を `!=` に反転する変異を殺す）."""
        self._events([self._row(["payload:report_counts.missing"]) for _ in range(6)])
        out = self._out()
        self.assertIn("payload:report_counts.missing", out, "前提: 別の gap が出ている")
        self.assertNotIn("集計は位置ヒューリスティックに落ちる", out)


class RetroTrueSilentSplitTest(RetroFixture):
    """真の空振りを「検出 0」と「検出はあったが全部閾値未満」に割る（GitHub issue #210）.

    打ち手が違う: 前者は recall（reviewer が何も見つけていない）、後者は閾値・付録の方針
    （`## below-threshold` に件数だけ返った分は付録の対象外という契約 / scoring-guide）。
    混ぜたままだと #210 の回復サイン「20% 未満」がどちらの改善を求めているのか決まらない。
    """

    def _row(self, gen: str, reported: int, recommended: int, *, minor: int = 0,
             pre: bool = True) -> dict:
        r = {"effort": "high", "size_tier": "medium", "measurement_gaps": [],
             "models": self._models("claude-%s" % gen), "severity_threshold": "MAJOR",
             "blocker_count": 0, "critical_count": 0, "major_count": reported,
             "minor_count": 0,
             # 付録は推奨した行だけにする（#248 の契約 (a) どおりの形。閾値未満のみの回に付録の
             # 行を持たせると「付録には出た」側に分かれ、この #210 の内訳とは別の軸になる）
             "appendix": {"schema": 1, "listed": recommended, "recommended": recommended}}
        if pre:
            r["pre_adjust_counts"] = {"schema": 2, "blocker": 0, "critical": 0,
                                      "major": 0, "minor": minor}
        return r

    def _out(self, *args) -> str:
        r = self.run_script(RETRO, *args, env=self._env())
        self.assertNotIn("Traceback", r.stderr, "retro が例外で死んでいる")
        self.assertTrue(r.stdout.strip(), "stdout が空（沈黙死）")
        return r.stdout

    def _population(self) -> list:
        """真の空振り 5 件（検出 0 が 2・閾値未満のみが 3）＋ 報告ありが 5 件.

        **世代を 2 つ入れる** — 表は世代が 1 種の母集団では割らない（`with_gen` と同じ方針）
        ので、1 世代だけの fixture では表そのものが出ない。
        """
        return ([self._row("opus-4-8", 0, 0) for _ in range(2)]
                + [self._row("opus-4-8", 0, 0, minor=4) for _ in range(3)]
                + [self._row("opus-4-8", 1, 0) for _ in range(5)]
                + [self._row("opus-5", 2, 0, minor=4) for _ in range(12)])

    def test_the_table_carries_the_split(self):
        self._events(self._population())
        out = self._out()
        self.assertIn("| 世代 | n | 報告 0 件 | うち推奨あり | 真の空振り | うち検出 0 | うち閾値未満のみ |", out)
        self.assertIn("| opus-4-8 | 10 | 5 | 0 | 5（50%） | 2 | 3 |", out)

    def test_the_breakdown_line_names_both_remedies(self):
        self._events(self._population())
        out = self._out()
        self.assertIn("**真の空振りの内訳**: 検出 0 が 2 件 / 検出はあったが全部閾値未満が 3 件", out)
        self.assertIn("recall", out)

    def test_the_warning_carries_the_split(self):
        """**行動する人が見るのは ⚠️ の 1 行**なので、表にだけ内訳があっても届かない."""
        self._events(self._population())
        sig = self.signals(self._out())
        self.assertIn("真の空振り率（報告 0 件かつ付録推奨 0）が 50%（`opus-4-8` 層 / 5/10）"
                      "（検出 0 が 2 件 / 検出はあったが全部閾値未満が 3 件）", sig)

    def test_the_remedy_follows_the_split_not_the_generation(self):
        """**率は絞らず処方だけ内訳で分岐する**（GitHub issue #210）.

        分母を「検出 0」に絞れば基準を満たすが、それは #217 で却下したのと同じ形
        （データに合わせて定義を動かして基準を通す）。動かすのは処方の側。
        """
        self._events(self._population())            # 閾値未満のみ 3 > 検出 0 が 2
        sig = self.signals(self._out())
        self.assertIn("**閾値未満のみが主**なので打ち手は閾値と付録の方針", sig)
        self.assertIn("世代を上げても同じ結果になりうる", sig)
        self.assertNotIn("**検出 0 が主**", sig)
        self.assertIn("50%（`opus-4-8` 層 / 5/10）", sig, "率まで絞っている")

    def test_an_empty_dominated_layer_points_at_the_generation(self):
        rows = ([self._row("opus-4-8", 0, 0) for _ in range(4)]
                + [self._row("opus-4-8", 0, 0, minor=4)]
                + [self._row("opus-4-8", 1, 0) for _ in range(5)]
                + [self._row("opus-5", 2, 0, minor=4) for _ in range(12)])
        self._events(rows)
        sig = self.signals(self._out())
        self.assertIn("**検出 0 が主**なので打ち手は recall 側 — 実行世代を見直す", sig)
        self.assertNotIn("**閾値未満のみが主**", sig)

    def test_a_tie_names_both_remedies(self):
        """**推測で片方に倒さない**（同数のときに世代へ寄せると誤った是正先を指す）."""
        rows = ([self._row("opus-4-8", 0, 0) for _ in range(3)]
                + [self._row("opus-4-8", 0, 0, minor=4) for _ in range(3)]
                + [self._row("opus-4-8", 1, 0) for _ in range(4)]
                + [self._row("opus-5", 2, 0, minor=4) for _ in range(12)])
        self._events(rows)
        sig = self.signals(self._out())
        self.assertIn("同数なので**打ち手を 1 つに絞れない**", sig)

    def test_an_all_unknown_layer_refuses_to_prescribe(self):
        """内訳が判定不能なら打ち手を絞らず、先に欠測を潰せと言う."""
        rows = ([self._row("opus-4-8", 0, 0, pre=False) for _ in range(4)]
                + [self._row("opus-4-8", 1, 0) for _ in range(6)]
                + [self._row("opus-5", 2, 0, minor=4) for _ in range(12)])
        self._events(rows)
        sig = self.signals(self._out())
        self.assertIn("内訳が判定不能", sig)
        self.assertIn("まず payload の欠測を潰す", sig)
        self.assertNotIn("実行世代を見直す", sig)

    def test_a_run_without_pre_adjust_counts_is_unknown_not_empty(self):
        """**0 に丸めない** — 判定材料が無い回を「検出が無かった」に化けさせない."""
        rows = ([self._row("opus-4-8", 0, 0, pre=False) for _ in range(3)]
                + [self._row("opus-4-8", 0, 0) for _ in range(2)]
                + [self._row("opus-4-8", 1, 0) for _ in range(5)]
                + [self._row("opus-5", 2, 0, minor=4) for _ in range(12)])
        self._events(rows)
        out = self._out()
        self.assertIn("判定不能が 3 件", out)
        self.assertIn("| opus-4-8 | 10 | 5 | 0 | 5（50%） | 2 | 0（判定不能 3） |", out)
        j = json.loads(self._out("--json"))
        self.assertEqual(j["true_silent_split"], {"empty": 2, "below": 0, "below_listed": 0, "below_over": 0, "unknown": 3})

    def test_a_vocabulary_violating_pre_adjust_is_unknown_not_empty(self):
        """語彙違反（実データにある `{threshold, pre_major, pre_minor}`）を「検出 0」に化けさせない.

        契約外のキーだと `pre.get("major")` が `None` になり、合計が 0 として計上される。
        **`schema` は publish が無条件に注入する**ので版では弾けない（#203 と同型）。
        """
        bad = {"schema": 2, "threshold": "MAJOR", "pre_major": 3, "pre_minor": 5}
        rows = [self._row("opus-4-8", 0, 0) for _ in range(10)]
        for r in rows[:4]:
            r["pre_adjust_counts"] = bad
        self._events(rows + [self._row("opus-5", 2, 0, minor=4) for _ in range(12)])
        j = json.loads(self._out("--json"))
        self.assertEqual(j["true_silent_split"], {"empty": 6, "below": 0, "below_listed": 0, "below_over": 0, "unknown": 4},
                         "語彙違反を『検出 0』として数えている")

    def test_a_rescued_run_is_not_split_at_all(self):
        """推奨があれば空振りではない（#168）— 内訳の分母にも入れない."""
        self._events([self._row("opus-4-8", 0, 2, minor=4) for _ in range(10)])
        j = json.loads(self._out("--json"))
        self.assertEqual(j["true_silent_split"], {"empty": 0, "below": 0, "below_listed": 0, "below_over": 0, "unknown": 0})
        self.assertNotIn("**真の空振りの内訳**", self._out())

    def test_the_json_split_matches_the_layers(self):
        self._events(self._population())
        j = json.loads(self._out("--json"))
        self.assertEqual(j["true_silent_split"], {"empty": 2, "below": 3, "below_listed": 0, "below_over": 0, "unknown": 0})
        self.assertEqual(j["appendix_by_gen"]["opus-4-8"]["true_silent_empty"], 2)
        self.assertEqual(j["appendix_by_gen"]["opus-4-8"]["true_silent_below"], 3)


class RetroCorrelationLayerTest(RetroFixture):
    """体数 vs fleet の相関を tier × 世代で層別し、⚠️ には出さない（GitHub issue #217）.

    相関だけ `size_tier` 単独で層別されており、tier 中央値表（`with_gen`）と粒度が食い違っていた。
    ⚠️ は 3 回鳴って 3 回とも調べ切った（tier 交絡 / 世代・effort・wave 数 / synthesis）ので、
    表と注記に降格した — 鳴らし続ける方が「⚠️ が出たときだけ行動する」契約を壊す。
    """

    def _row(self, gen: str, agents: int, fleet: int, tier: str = "small") -> dict:
        return {"effort": "xhigh", "size_tier": tier, "measurement_gaps": [],
                "models": self._models("claude-%s" % gen),
                "agents": {"explorer": 0, "reviewer": agents, "specialist": 0,
                           "round2": 0, "verify": 0},
                "duration_fleet_min": fleet}

    def _correlated(self, gen: str, n: int = 12, tier: str = "small") -> list:
        """体数と fleet が完全に連動する層（r=1.0 になる）."""
        return [self._row(gen, 3 + i % 6, 10 + (i % 6) * 8, tier) for i in range(n)]

    def _flat(self, gen: str, n: int = 12, tier: str = "medium") -> list:
        """体数が動いても fleet が動かない層（r=0 付近）."""
        return [self._row(gen, 3 + i % 6, 40 if i % 2 else 38, tier) for i in range(n)]

    def _out(self, *args) -> str:
        r = self.run_script(RETRO, *args, env=self._env())
        self.assertNotIn("Traceback", r.stderr, "retro が例外で死んでいる")
        self.assertTrue(r.stdout.strip(), "stdout が空（沈黙死）")
        return r.stdout

    def test_the_table_is_layered_by_tier_and_generation(self):
        self._events(self._correlated("opus-4-8") + self._flat("opus-5"))
        out = self._out()
        self.assertIn("| 層 | n | r | 判定 |", out)
        self.assertIn("| small/opus-4-8 | 12 |", out, "世代で層別していない")
        self.assertIn("| medium/opus-5 | 12 |", out)

    def test_a_strong_layer_is_marked_known_and_never_warned(self):
        """高い層は表に出るが ⚠️ には出さない（撤去した ⚠️ 文言が復活したら落ちる）."""
        self._events(self._correlated("opus-4-8") + self._flat("opus-5"))
        out = self._out()
        self.assertIn("高い（既知 / #217）", out)
        tail = out.split("⚠️ シグナル")[-1]
        self.assertNotIn("体数と fleet 時間の相関が tier 内で高い", tail, "撤去した ⚠️ が復活している")
        self.assertNotIn("再監視条件に該当", tail)

    def test_the_note_names_the_settlement_when_a_layer_is_strong(self):
        """**鳴らさないが黙りもしない** — 消すと「測っていない」と読まれる."""
        self._events(self._correlated("opus-4-8") + self._flat("opus-5"))
        out = self._out()
        self.assertIn("が 0.6 以上の層がある", out)
        self.assertIn("small/opus-4-8 r=1.00 n=12", out, "どの層が高いかを名指ししていない")
        self.assertIn("再監視は終了している", out)

    def test_no_note_when_every_judged_layer_is_flat(self):
        """高い層が無ければ注記も出さない（常時表示にしない）."""
        self._events(self._flat("opus-4-8") + self._flat("opus-5"))
        out = self._out()
        self.assertNotIn("再監視は終了している", out)
        self.assertIn("**体数は壁時計のレバーではない**", out)

    def test_the_json_keeps_the_layered_rows(self):
        self._events(self._correlated("opus-4-8") + self._flat("opus-5"))
        j = json.loads(self._out("--json"))
        keys = {row["tier"]: row for row in j["agents_fleet_by_tier"]}
        self.assertIn("small/opus-4-8", keys, "--json が層別キーを持っていない")
        self.assertEqual(keys["small/opus-4-8"]["n"], 12)
        self.assertNotIn("体数と fleet 時間の相関", " ".join(j["signals"]))


class RetroSynthesisDominanceTest(RetroFixture):
    """synthesis の支配率（syn ÷ fleet）を分布・世代別・⚠️ で出す（GitHub issue #218）.

    `## 14` の判断基準「支配的ならメイン側 / そうでなければ wave 側」は回ごとの比率で決まるのに、
    retro は区間の中央値しか出していなかった。閾値は実測から: 支配的 = 30% 以上、⚠️ = その割合が
    10% 以上（分母の下限 10）。
    """

    def _row(self, gen: str, syn, fleet) -> dict:
        return {"effort": "high", "size_tier": "medium", "measurement_gaps": [],
                "models": self._models("claude-%s" % gen),
                "duration_synthesis_min": syn, "duration_fleet_min": fleet}

    def _out(self, *args) -> str:
        r = self.run_script(RETRO, *args, env=self._env())
        self.assertNotIn("Traceback", r.stderr, "retro が例外で死んでいる")
        self.assertTrue(r.stdout.strip(), "stdout が空（沈黙死）")
        return r.stdout

    def test_the_distribution_and_the_dominant_runs_are_listed(self):
        rows = [self._row("opus-5", 2, 40) for _ in range(8)] \
             + [self._row("opus-5", 20, 40), self._row("opus-5", 24, 40)]
        self._events(rows)
        out = self._out()
        self.assertIn("**synthesis の支配率**（syn ÷ fleet / 両区間を実測で持つ回 n=10）: "
                      "中央値 5% / 75% 点 5% / 最大 60% / 30% 以上 **2 件（20%）**", out)
        self.assertIn("支配的だった回（上位 2）: 60% ", out, "支配的な回が列挙されていない")
        self.assertIn("self-review/medium/opus-5（syn 24 / fleet 40 分）", out, "列挙の tier / 世代が落ちている")
        self.assertIn("打ち手は**メイン側**", out)

    def test_a_hot_layer_fires_with_its_name(self):
        """opus-4-8 10 件中 2 件が支配的（20%）で、opus-5 は健全（0/12）→ 層名つきで 1 本だけ鳴る."""
        rows = [self._row("opus-4-8", 20, 40) for _ in range(2)] \
             + [self._row("opus-4-8", 2, 40) for _ in range(8)] \
             + [self._row("opus-5", 2, 40) for _ in range(12)]
        self._events(rows)
        out = self._out()
        self.assertIn("synthesis が fleet の 30% 以上を占めた回が 20%（`opus-4-8` 層 / 2/10）", out)
        self.assertNotIn("`opus-5` 層 / 0/12", out)
        self.assertIn("| opus-4-8 | 10 | 2（20%） |", out, "世代別の表が出ていない")

    def test_both_thresholds_are_inclusive(self):
        """ちょうど 30%（12/40）は支配的、ちょうど 10%（1/10）は鳴る（境界を狭める変異を殺す）."""
        rows = [self._row("opus-4-8", 12, 40)] + [self._row("opus-4-8", 2, 40) for _ in range(9)] \
             + [self._row("opus-5", 2, 40) for _ in range(12)]
        self._events(rows)
        out = self._out()
        self.assertIn("synthesis が fleet の 30% 以上を占めた回が 10%（`opus-4-8` 層 / 1/10）",
                      out, "境界ちょうどで鳴っていない")
        self.assertIn("支配的だった回（上位 1）: 30% ", out, "境界ちょうどの回が列挙から落ちている")

    def test_a_healthy_population_does_not_fire(self):
        rows = [self._row("opus-4-8", 2, 40) for _ in range(10)] \
             + [self._row("opus-5", 11, 40) for _ in range(12)]     # 27.5% は支配的ではない
        self._events(rows)
        out = self._out()
        self.assertIn("30% 以上 **0 件（0%）**", out)
        self.assertNotIn("synthesis が fleet の", out.split("⚠️ シグナル")[-1])
        self.assertNotIn("支配的だった回", out)

    def test_runs_without_both_intervals_are_excluded_and_inconsistent_ones_are_counted(self):
        """欠測（-1）・fleet 0・syn が fleet を超えた回は母数に入れない."""
        # **キー不在（旧版）と -1（欠測）の両方を置く** — 片方だけだと `or` を `and` に狭めた
        # 変異（None の回が素通りして `None < 0` で死ぬ）を検知できない
        only_fleet = {k: v for k, v in self._row("opus-4-8", 0, 40).items()
                      if k != "duration_synthesis_min"}
        only_syn = {k: v for k, v in self._row("opus-4-8", 20, 0).items()
                    if k != "duration_fleet_min"}
        rows = [self._row("opus-4-8", 20, 40) for _ in range(2)] \
             + [self._row("opus-4-8", -1, 40), self._row("opus-4-8", 20, -1),
                self._row("opus-4-8", 20, 0), self._row("opus-4-8", 50, 40),
                only_fleet, only_syn]
        self._events(rows)
        out = self._out()
        self.assertIn("両区間を実測で持つ回 n=2）", out, "欠測・矛盾の回を母数に入れている")
        self.assertIn("1 件は synthesis が fleet を超えており母数から外した", out)
        j = json.loads(self._out("--json"))
        self.assertEqual(j["synthesis_dominance"]["n"], 2)
        self.assertEqual(j["synthesis_dominance"]["inconsistent"], 1)
        self.assertEqual(j["synthesis_dominance"]["dominant"], 2)
        self.assertEqual(j["synthesis_dominance"]["threshold_pct"], 30)

    def test_no_section_when_nothing_is_measured(self):
        self._events([self._row("opus-4-8", -1, -1) for _ in range(3)])
        out = self._out()
        self.assertNotIn("synthesis の支配率", out)
        j = json.loads(self._out("--json"))
        self.assertEqual(j["synthesis_dominance"]["n"], 0)
        self.assertIsNone(j["synthesis_dominance"]["median_pct"])


class RetroDeltaScopeTest(RetroFixture):
    """delta に絞った回（`review_scope.mode == "delta"`）を主層・帯の表・価値率から外す（GitHub issue #313）."""

    _NOTE = "`（delta）` の行は self-review を `--since` で delta に絞った回"

    def _row(self, gen: str, reported: int, recommended: int) -> dict:
        return {"effort": "high", "size_tier": "medium", "measurement_gaps": [],
                "models": self._models("claude-%s" % gen),
                "blocker_count": 0, "critical_count": 0, "major_count": reported, "minor_count": 0,
                "appendix": {"schema": 1, "listed": 3, "recommended": recommended}}

    @staticmethod
    def _delta(row: dict, mode="delta") -> dict:
        return dict(row, review_scope={"schema": 1, "mode": mode, "delta_lines": 10, "delta_size_tier": "small"})

    @staticmethod
    def _rereview(row: dict) -> dict:
        return dict(row, invocation={"via": "skill-tool", "parent": "feature-dev:feature-dev", "rereview": True})

    def _out(self) -> str:
        r = self.run_script(RETRO, env=self._env())
        self.assertNotIn("Traceback", r.stderr, "retro が例外で死んでいる")
        self.assertTrue(r.stdout.strip(), "stdout が空（沈黙死）")
        return r.stdout

    def _json(self) -> dict:
        return json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)

    def test_delta_runs_do_not_flip_the_main_layer(self):
        """#296 と同じ形: 初回だけなら 4/24 = 17% で鳴らないが、0 件の delta の回を混ぜると鳴る."""
        rows = [self._row("opus-5-5", 0, 0) for _ in range(4)] \
             + [self._row("opus-5-5", 1, 0) for _ in range(20)] \
             + [self._delta(self._row("opus-5-5", 0, 0))]
        self._events(rows)
        out = self._out()
        self.assertNotIn("真の空振り率", self.signals(out))
        self.assertIn("| opus-5-5 | 24 | 4 | 0 | 4（17%） |", out)
        self.assertIn("| opus-5-5（delta） | 1 | 1 | 0 | 1（100%） |", out)
        self.assertIn(self._NOTE, out)
        self.assertEqual(self._json()["appendix_by_gen"]["opus-5-5（delta）"]["n"], 1)

    def test_the_signal_names_the_delta_exclusion(self):
        rows = [self._row("opus-4-8", 0, 0) for _ in range(5)] \
             + [self._row("opus-4-8", 1, 0) for _ in range(5)] \
             + [self._delta(self._row("opus-4-8", 0, 0)) for _ in range(2)]
        self._events(rows)
        sig = self.signals(self._out())
        self.assertIn("真の空振り率（報告 0 件かつ付録推奨 0）が 50%（`opus-4-8` 層 / 5/10）", sig)
        self.assertIn("delta に絞った 2 件は判定から外した（#313）", sig)

    def test_full_missing_or_unknown_scope_stays_in_the_main_layer(self):
        """`mode` が full・語彙外・鍵なし・dict でない回は diff 全体を見た回として主層に置く."""
        base = self._row("opus-4-8", 0, 0)
        rows = [self._delta(base, "full"), self._delta(base, "partial"), dict(base, review_scope="delta"),
                dict(base, review_scope={"schema": 1}), dict(base)] \
             + [self._row("opus-4-8", 1, 0) for _ in range(5)]
        self._events(rows)
        out = self._out()
        self.assertIn("真の空振り率（報告 0 件かつ付録推奨 0）が 50%（`opus-4-8` 層 / 5/10）", out)
        self.assertNotIn("（delta）", out)
        self.assertNotIn(self._NOTE, out)

    def test_a_delta_rereview_is_a_rereview_row(self):
        """G-V ループの delta の回は再レビューの行に入る（再レビューの印が優先）."""
        self._events([self._rereview(self._delta(self._row("opus-5-5", 0, 0))), self._row("opus-5-5", 1, 0)])
        out = self._out()
        self.assertIn("| opus-5-5（再レビュー） | 1 |", out)
        self.assertNotIn("（delta）", out)

    def test_delta_runs_are_kept_out_of_the_size_tier_tables(self):
        """体数を delta の帯で決めた回は、payload の size_tier（diff 全体の帯）で層別する表に入れない."""
        def fleet_row(agents, fleet, scope=None):
            row = {"effort": "xhigh", "size_tier": "large", "measurement_gaps": [],
                   "agents": {"explorer": 0, "reviewer": agents, "specialist": 0, "round2": 0, "verify": 0},
                   "duration_fleet_min": fleet}
            return self._delta(row) if scope else row
        self._events([fleet_row(8, 40), fleet_row(8, 44), fleet_row(3, 5, scope=True)])
        j = self._json()
        self.assertEqual([(t["key"], t["n"], t["agents_median"]) for t in j["tiers"]], [("xhigh/large", 2, 8)])
        self.assertEqual(j["agents_fleet_n"], 2)
        self.assertIn("_delta に絞った 1 件は size_tier で層別する集計から外した", self._out())

    def test_delta_runs_are_kept_out_of_the_per_agent_table(self):
        rows = [self._tokens("large", 900.0, 3), self._tokens("large", 1100.0, 3),
                self._delta(self._tokens("large", 90.0, 3))]
        self._events(rows)
        out = self._out()
        self.assertIn("| high/large | 2 | 333 k |", out)
        self.assertIn("_delta に絞った 1 件は 1 体あたり・往復の集計から外した", out)

    def test_a_delta_only_window_still_names_the_exclusion(self):
        """delta の回だけの窓では 1 体あたりの表が空になる。除外を書かないと、原因を計測の故障と読ませる."""
        self._events([self._delta(self._tokens("large", 90.0, 3))])
        out = self._out()
        self.assertIn("**1 体あたり cache_read**: 実測 0 件", out)
        self.assertIn("_delta に絞った 1 件は 1 体あたり・往復の集計から外した", out)

    def test_rereview_and_delta_runs_are_kept_out_of_the_value_rates(self):
        """再レビューと delta の回は対象の選び方が違うので、反証などの発火率・価値率の分母に入れない."""
        fired = {"fired": True, "skip_reason": None, "gate_schema": 3, "calibration_schema": 3,
                 "confirmed": 1, "refuted": 0, "uncertain": 0, "severity_inflated": 0, "contested": 0}
        skipped = {"fired": False, "skip_reason": "scope", "gate_schema": 3, "calibration_schema": 3}
        base = dict(self._row("opus-5-5", 1, 0), adversarial_verify=dict(fired))
        self._events([base, base, self._delta(base), self._rereview(base),
                      self._rereview(dict(base, adversarial_verify=dict(skipped)))])
        adv = self._json()["adversarial_verify"]
        self.assertEqual((adv["n"], adv["fired"], adv["dropped_rereview"]), (2, 2, 2))
        self.assertEqual(adv["skips"].get("scope-rereview"), 1, "再レビューの scope スキップは従来どおり数える")
        self.assertIn("再レビュー・delta で除外 2", self._out())

    def test_a_schema_only_drop_still_prints_the_population_line(self):
        """母集団の行は除外のどれか 1 つでもあれば出す（版マーカーだけで落とした回も）."""
        fired = {"fired": True, "skip_reason": None, "gate_schema": 3, "calibration_schema": 3,
                 "confirmed": 1, "refuted": 0, "uncertain": 0, "severity_inflated": 0, "contested": 0}
        base = self._row("opus-5-5", 1, 0)
        self._events([dict(base, adversarial_verify=dict(fired)),
                      dict(base, adversarial_verify=dict(fired, gate_schema=1))])
        self.assertIn("反証 母集団: 全 2 件 → 判定対象 1 件（版マーカー gate_schema>=2 で除外 1 / "
                      "設計上非該当で除外 0 / 発火記録の欠落で除外 0 / 再レビュー・delta で除外 0）", self._out())

    def test_rereview_cost_is_split_by_kind(self):
        def tok(sub_out, scope=False, rereview=False):
            row = self._tokens_full(sub_out, 3)
            row = self._delta(row) if scope else row
            return self._rereview(row) if rereview else row
        self._events([tok(500.0), tok(700.0), tok(600.0, rereview=True), tok(200.0, scope=True, rereview=True),
                      tok(100.0, scope=True)])
        cost = {r["kind"]: r for r in self._json()["tokens"]["rereview_cost"]}
        self.assertEqual({k: (v["n"], v["sub_output_k_median"]) for k, v in cost.items()},
                         {"初回": (2, 600.0), "再レビュー・全体": (1, 600.0), "再レビュー・delta": (1, 200.0),
                          "delta": (1, 100.0)})
        out = self._out()
        self.assertIn("**再レビューの費用**", out)
        self.assertIn("| high/medium | 再レビュー・delta | 1 | 200 k | 100 k |", out)

    def test_runs_without_sub_values_do_not_open_the_cost_table(self):
        """値の無い回でバケツを作ると、n=0 の行だけで表が出る（再レビューの回が 1 件あるだけで）."""
        blank = self._rereview(self._tokens_full(None, None, sub_cache_read_k=None))
        self._events([self._tokens_full(500.0, 3), self._tokens_full(700.0, 3), blank])
        self.assertEqual(self._json()["tokens"]["rereview_cost"], [])
        self.assertNotIn("**再レビューの費用**", self._out())

    def test_no_rereview_cost_table_without_rereview_or_delta_runs(self):
        """黙る条件: 初回だけの母集団では表を出さない（対: 上のテストは出る）."""
        self._events([self._tokens_full(500.0, 3), self._tokens_full(700.0, 3)])
        self.assertEqual(self._json()["tokens"]["rereview_cost"], [])
        self.assertNotIn("**再レビューの費用**", self._out())

    def test_delta_rows_are_split_in_the_yield_tables(self):
        sevs = ("blocker", "critical", "major", "minor")
        def counted(row):
            return dict(row, severity_threshold="MAJOR",
                        pre_adjust_counts=dict({k: 0 for k in sevs}, schema=2, major=1),
                        below_threshold_counts=dict({k: 0 for k in sevs}, schema=1))
        self._events([counted(self._row("opus-4-8", 1, 0)) for _ in range(2)]
                     + [self._delta(counted(self._row("opus-4-8", 0, 0)))])
        out = self._out()
        self.assertIn("- schema>=2/threshold=MAJOR: n=2 / 検出", out)
        self.assertIn("- schema>=2/threshold=MAJOR/delta: n=1 / 検出", out)
        self.assertIn("delta", "\n".join(l for l in out.splitlines() if "本文を書いた" in l), "検出の内訳も delta を分ける")

    def test_delta_runs_are_kept_out_of_the_turn_distribution(self):
        a = self._tokens("large", 900.0, 3)
        a["tokens"]["sub_turns"] = [5, 5, 5]
        d = self._delta(self._tokens("large", 90.0, 3))
        d["tokens"]["sub_turns"] = [1, 1, 1]
        self._events([a, d])
        out = self._out()
        rows = [l for l in out.splitlines() if l.startswith("| high/large |") and l.count("|") == 7]
        self.assertEqual(len(rows), 1, out)
        self.assertTrue(rows[0].startswith("| high/large | 1 | 3 | 5 |"), rows[0])


class RetroAppendixLayerTest(RetroFixture):
    """付録（真の空振り）を世代で層別し ⚠️ に載せる（GitHub issue #214）.

    #210 の判定基準「preMAJ 中央値 1 以上 かつ 真の空振り率 20% 未満」のうち、後者だけが
    機械化されていなかった（表にも出ず、読み手が引き算していた）。#209 の趣旨どおり、
    表に出ていても鳴らなければ行動につながらない。
    """

    def _row(self, gen: str, reported: int, recommended: int) -> dict:
        return {"effort": "high", "size_tier": "medium", "measurement_gaps": [],
                "models": self._models("claude-%s" % gen),
                "blocker_count": 0, "critical_count": 0, "major_count": reported, "minor_count": 0,
                "appendix": {"schema": 1, "listed": 3, "recommended": recommended}}

    def _out(self) -> str:
        r = self.run_script(RETRO, env=self._env())
        self.assertNotIn("Traceback", r.stderr, "retro が例外で死んでいる")
        self.assertTrue(r.stdout.strip(), "stdout が空（沈黙死）")
        return r.stdout

    def test_a_hot_layer_fires_with_its_name(self):
        """閾値超えの層が層名つきで鳴る（opus-4-8 10 件中 5 件が真の空振り = 50%）."""
        rows = [self._row("opus-4-8", 0, 0) for _ in range(5)] \
             + [self._row("opus-4-8", 1, 0) for _ in range(5)] \
             + [self._row("opus-5", 1, 0) for _ in range(12)]
        self._events(rows)
        out = self._out()
        self.assertIn("真の空振り率（報告 0 件かつ付録推奨 0）が 50%（`opus-4-8` 層 / 5/10）", out)

    def test_the_threshold_is_inclusive_at_twenty_percent(self):
        """#210 の回復サインは「20% **未満**」なので、ちょうど 20% はまだ鳴る（境界を狭める変異を殺す）."""
        rows = [self._row("opus-4-8", 0, 0) for _ in range(2)] \
             + [self._row("opus-4-8", 1, 0) for _ in range(8)] \
             + [self._row("opus-5", 1, 0) for _ in range(12)]
        self._events(rows)
        self.assertIn("真の空振り率（報告 0 件かつ付録推奨 0）が 20%（`opus-4-8` 層 / 2/10）",
                      self._out(), "境界ちょうどで鳴っていない")

    def test_the_signal_names_the_remedy_window(self):
        """⚠️ は打ち手（#297）を入れた版以上の回で判定したと名乗る（#324）."""
        rows = [self._row("opus-4-8", 0, 0) for _ in range(5)] \
             + [self._row("opus-4-8", 1, 0) for _ in range(5)] \
             + [dict(self._row("opus-4-8", 1, 0), plugin_version=v) for v in ("2.157.9", None)]
        self._events(rows)
        sig = self.signals(self._out())
        self.assertIn("真の空振り率（報告 0 件かつ付録推奨 0）が 50%（`opus-4-8` 層 / 5/10）", sig)
        self.assertIn("**打ち手（#297）を入れた 2.158.0 以上の回で判定**"
                      "（それより前・版なしの 2 件は判定から外した）（表は累計 / #324）", sig)

    def test_runs_before_the_remedy_do_not_ring(self):
        """累計 11/20 = 55% でも、打ち手以後が 0/10 なら鳴らさず「打ち手済み」に数える（#324）."""
        rows = [dict(self._row("opus-4-8", 0, 0), plugin_version="2.157.0") for _ in range(10)] \
             + [dict(self._row("opus-4-8", 0, 0), plugin_version=None)] \
             + [self._row("opus-4-8", 1, 0) for _ in range(10)]
        self._events(rows)
        out = self._out()
        self.assertNotIn("真の空振り率", self.signals(out))
        self.assertIn("⚠️ から外した: 過去の層 0 件 / 決定済み 0 件 / 打ち手済み 1 件", out)
        self.assertIn("打ち手済みは累計なら鳴るが、打ち手を入れた版以上の回では鳴らない信号: "
                      "真の空振り率（2.158.0 以上・#297） / #324", out)
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        self.assertEqual((j["appendix_by_gen"]["opus-4-8"]["n"], j["appendix_by_gen"]["opus-4-8"]["true_silent"]),
                         (21, 11), "表を累計で出していない")
        self.assertEqual(j["signals_excluded"]["remedied"],
                         [{"signal": "真の空振り率", "since": "2.158.0", "issue": "#297"}])

    def test_the_remedy_version_itself_is_judged(self):
        """境界: 2.158.0 ちょうどの回は判定に入る（版を数値で比べる。2.158.10 も入る）."""
        rows = [dict(self._row("opus-4-8", 0, 0), plugin_version=v)
                for v in ("2.158.0", "2.158.10", "2.159.0", "3.0.0", "2.158.0")] \
             + [self._row("opus-4-8", 1, 0) for _ in range(5)]
        self._events(rows)
        out = self._out()
        self.assertIn("真の空振り率（報告 0 件かつ付録推奨 0）が 50%（`opus-4-8` 層 / 5/10）", self.signals(out))
        self.assertNotIn("打ち手済み", out)

    def test_too_few_runs_after_the_remedy_are_held(self):
        """打ち手以後が下限 10 に届かない間は ⚠️ ではなく判定の保留に出す（#230 / #324）."""
        rows = [dict(self._row("opus-4-8", 0, 0), plugin_version="2.150.0") for _ in range(10)] \
             + [self._row("opus-4-8", 0, 0) for _ in range(3)] \
             + [self._row("opus-4-8", 1, 0) for _ in range(3)]
        self._events(rows)
        out = self._out()
        self.assertNotIn("真の空振り率", self.signals(out))
        self.assertIn("真の空振り率: `opus-4-8` 層が閾値を超えている（3/6）が、下限 10 に届かないので"
                      "**判定を保留**（**あと 4 件で判定可能**", out)
        self.assertIn("/ 打ち手済み 1 件", out)

    def test_nothing_is_counted_as_remedied_when_the_total_is_quiet(self):
        """累計でも鳴らないなら「打ち手済み」に数えない（外していないのに件数の行を出さない）."""
        rows = [dict(self._row("opus-4-8", 1, 0), plugin_version="2.150.0") for _ in range(10)] \
             + [self._row("opus-4-8", 1, 0) for _ in range(10)]
        self._events(rows)
        self.assertNotIn("⚠️ から外した", self._out())

    def test_a_rescued_run_is_not_a_true_silent_one(self):
        """報告 0 でも推奨があれば空振りではない（#168）— 分子に入れない."""
        rows = [self._row("opus-4-8", 0, 1) for _ in range(10)]
        self._events(rows)
        out = self._out()
        self.assertNotIn("真の空振り率", out.split("⚠️ シグナル")[-1], "救われた回を空振りに数えている")
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        # **内訳キー（#210）は 0 で並ぶ** — 救われた回は内訳の分母にも入れない
        self.assertEqual(j["appendix_by_gen"]["opus-4-8"],
                         {"n": 10, "silent": 10, "rescued": 10, "true_silent": 0,
                          "true_silent_empty": 0, "true_silent_below": 0,
                          "true_silent_below_listed": 0, "true_silent_below_over": 0,
                          "true_silent_unknown": 0,
                          # #248。この fixture は上限の判定に要る値を持たないので 0
                          "rescued_judged": 0, "rescued_uncontracted": 0})

    def test_minor_threshold_runs_do_not_dilute_the_main_layer(self):
        """MINOR 閾値の回を世代の行に混ぜない（GitHub issue #277）.

        混ぜると 3/20 = 15% で鳴らないが、MAJOR の回だけなら 3/10 = 30% で鳴る。v2.140.0 から
        doc だけの diff は自動で MINOR になるので、docs の回が増えるだけで #210 の回復サインを満たしてしまう.
        """
        rows = [self._row("opus-4-8", 0, 0) for _ in range(3)] \
             + [self._row("opus-4-8", 1, 0) for _ in range(7)] \
             + [dict(self._row("opus-4-8", 1, 0), severity_threshold="MINOR") for _ in range(10)]
        self._events(rows)
        out = self._out()
        self.assertIn("真の空振り率（報告 0 件かつ付録推奨 0）が 30%（`opus-4-8` 層 / 3/10）", out)
        self.assertIn("閾値が既定でない 10 件は判定から外した（#277）", out)
        self.assertIn("| opus-4-8（閾値 MINOR） | 10 |", out)
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        self.assertEqual(j["appendix_by_gen"]["opus-4-8"]["n"], 10)
        self.assertEqual(j["appendix_by_gen"]["opus-4-8（閾値 MINOR）"]["n"], 10)

    def test_self_review_default_minor_runs_stay_in_the_main_layer(self):
        """self-review の既定 MINOR（`severity_threshold_source: default`）で走った回は主層に置く（#297）.

        外すと既定を変えた日から self-review の主層が空になり、#210 の回復サインが読めなくなる.
        """
        rows = [dict(self._row("opus-4-8", 1, 0), severity_threshold="MINOR",
                     severity_threshold_source="default") for _ in range(10)]
        self._events(rows)
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        self.assertEqual(j["appendix_by_gen"]["opus-4-8"]["n"], 10)
        self.assertNotIn("opus-4-8（閾値 MINOR）", j["appendix_by_gen"])

    def test_a_minor_threshold_layer_never_fires(self):
        """主層でない閾値の層は ⚠️ の判定に入れない（累計にも入れない）."""
        rows = [dict(self._row("opus-4-8", 0, 0), severity_threshold="MINOR") for _ in range(10)] \
             + [self._row("opus-5", 1, 0) for _ in range(10)]
        self._events(rows)
        self.assertNotIn("真の空振り率", self.signals(self._out()))

    def test_an_explicit_major_and_a_missing_threshold_share_the_main_layer(self):
        """値が無い回（#117 より前）は既定の MAJOR で走っていたので主層に置く."""
        rows = [self._row("opus-4-8", 0, 0) for _ in range(5)] \
             + [dict(self._row("opus-4-8", 1, 0), severity_threshold="MAJOR") for _ in range(5)]
        self._events(rows)
        out = self._out()
        self.assertIn("真の空振り率（報告 0 件かつ付録推奨 0）が 50%（`opus-4-8` 層 / 5/10）", out)
        self.assertNotIn("判定から外した（#277）", out)
        self.assertNotIn("（閾値 ", out)

    def test_effort_mix_does_not_move_the_main_layer(self):
        """effort が high 未満の回を世代の行に混ぜない（GitHub issue #284）.

        #210 の窓（opus-5-5・閾値 MAJOR）の形: high 1/11・medium 5/12。混ぜると 6/23 = 26% で鳴り、
        medium の割合が増えただけで回復サインを外れたように見える。high 以上だけなら 1/11 = 9% で鳴らない.
        """
        rows = [self._row("opus-5-5", 0, 0)] \
             + [self._row("opus-5-5", 1, 0) for _ in range(10)] \
             + [dict(self._row("opus-5-5", 0, 0), effort="medium") for _ in range(5)] \
             + [dict(self._row("opus-5-5", 1, 0), effort="medium") for _ in range(7)]
        self._events(rows)
        out = self._out()
        self.assertNotIn("真の空振り率", self.signals(out))
        self.assertIn("| opus-5-5 | 11 | 1 | 0 | 1（9%） |", out)
        self.assertIn("| opus-5-5（effort low/medium） | 12 | 5 | 0 | 5（42%） |", out)
        self.assertIn("`（effort X）` の行は effort が high 未満で", out)
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        self.assertEqual(j["appendix_by_gen"]["opus-5-5"]["true_silent"], 1)
        self.assertEqual(j["appendix_by_gen"]["opus-5-5（effort low/medium）"]["true_silent"], 5)

    def test_a_medium_layer_never_fires(self):
        """medium は主層に入らない（帯の境界。medium を主層に含める変異を殺す）."""
        for effort in ("medium", "low"):
            with self.subTest(effort):
                self._events([dict(self._row("opus-4-8", 0, 0), effort=effort) for _ in range(10)]
                             + [self._row("opus-5", 1, 0) for _ in range(10)])
                out = self._out()
                self.assertNotIn("真の空振り率", self.signals(out))
                self.assertIn("| opus-4-8（effort low/medium） | 10 |", out)

    def test_a_fixed_config_run_joins_the_main_layer_whatever_its_effort(self):
        """#655 以降の回（反証の `gate_schema` 3 以上）は effort が構成を変えないので主層に入る.

        `gate_schema` 2 の medium の回は従来どおり別の行（帯の境界。下限を 2 に下げる変異を殺す）。
        """
        def fixed(row, gate):
            return dict(row, effort="medium", adversarial_verify={"gate_schema": gate, "fired": False,
                                                                  "skip_reason": "no-eligible-findings"})
        rows = [fixed(self._row("opus-4-8", 0, 0), 3) for _ in range(5)] \
             + [self._row("opus-4-8", 1, 0) for _ in range(5)]
        self._events(rows)
        out = self._out()
        self.assertIn("真の空振り率（報告 0 件かつ付録推奨 0）が 50%（`opus-4-8` 層 / 5/10）", out)
        self.assertNotIn("（effort ", out)
        self._events([fixed(self._row("opus-4-8", 0, 0), 2) for _ in range(5)]
                     + [self._row("opus-4-8", 1, 0) for _ in range(5)])
        self.assertIn("| opus-4-8（effort low/medium） | 5 |", self._out())

    def test_xhigh_max_and_a_missing_effort_share_the_main_layer(self):
        """high 以上と、effort の値が無い回（既定の high で走っていた）は同じ主層で判定する."""
        rows = [dict(self._row("opus-4-8", 0, 0), effort="xhigh") for _ in range(2)] \
             + [dict(self._row("opus-4-8", 0, 0), effort="max") for _ in range(2)] \
             + [{k: v for k, v in self._row("opus-4-8", 0, 0).items() if k != "effort"}] \
             + [self._row("opus-4-8", 1, 0) for _ in range(5)]
        self._events(rows)
        out = self._out()
        self.assertIn("真の空振り率（報告 0 件かつ付録推奨 0）が 50%（`opus-4-8` 層 / 5/10）", out)
        self.assertNotIn("（effort ", out)
        self.assertNotIn("判定から外した", out)

    def test_the_signal_names_both_exclusions(self):
        """閾値と effort で外した件数を、理由ごとに ⚠️ へ添える（#277 / #284）."""
        rows = [self._row("opus-4-8", 0, 0) for _ in range(5)] \
             + [self._row("opus-4-8", 1, 0) for _ in range(5)] \
             + [dict(self._row("opus-4-8", 1, 0), effort="medium") for _ in range(3)] \
             + [dict(self._row("opus-4-8", 1, 0), severity_threshold="MINOR") for _ in range(2)]
        self._events(rows)
        sig = self.signals(self._out())
        self.assertIn("真の空振り率（報告 0 件かつ付録推奨 0）が 50%（`opus-4-8` 層 / 5/10）", sig)
        self.assertIn("閾値が既定でない 2 件は判定から外した（#277）", sig)
        self.assertIn("effort が high 未満の 3 件は判定から外した（#284）", sig)

    def test_a_minor_threshold_run_is_not_split_again_by_effort(self):
        """主層でない閾値の回はもともと判定外なので、effort ではそれ以上割らない."""
        self._events([dict(self._row("opus-4-8", 1, 0), severity_threshold="MINOR", effort="medium")
                      for _ in range(3)] + [self._row("opus-4-8", 1, 0) for _ in range(3)])
        out = self._out()
        self.assertIn("| opus-4-8（閾値 MINOR） | 3 |", out)
        self.assertNotIn("（effort ", out)

    @staticmethod
    def _rereview(row: dict, flag=True) -> dict:
        return dict(row, invocation={"via": "skill-tool", "parent": "feature-dev:feature-dev",
                                     "rereview": flag})

    def test_rereview_runs_do_not_flip_the_main_layer(self):
        """修正を確かめる再レビューを主層に混ぜない（GitHub issue #296）.

        #296 の形: 初回だけなら 4/24 = 17% で鳴らないが、0 件の再レビュー 1 回を混ぜると 5/25 = 20% で鳴る.
        """
        rows = [self._row("opus-5-5", 0, 0) for _ in range(4)] \
             + [self._row("opus-5-5", 1, 0) for _ in range(20)] \
             + [self._rereview(self._row("opus-5-5", 0, 0))]
        self._events(rows)
        out = self._out()
        self.assertNotIn("真の空振り率", self.signals(out))
        self.assertIn("| opus-5-5 | 24 | 4 | 0 | 4（17%） |", out)
        self.assertIn("| opus-5-5（再レビュー） | 1 | 1 | 0 | 1（100%） |", out)
        self.assertIn("`（再レビュー）` の行は修正を確かめる再レビュー", out)
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        self.assertEqual(j["appendix_by_gen"]["opus-5-5（再レビュー）"]["n"], 1)

    def test_the_signal_names_the_rereview_exclusion(self):
        """鳴ったときは、外した再レビューの件数も ⚠️ に添える（#296）."""
        rows = [self._row("opus-4-8", 0, 0) for _ in range(5)] \
             + [self._row("opus-4-8", 1, 0) for _ in range(5)] \
             + [self._rereview(self._row("opus-4-8", 0, 0)) for _ in range(2)]
        self._events(rows)
        sig = self.signals(self._out())
        self.assertIn("真の空振り率（報告 0 件かつ付録推奨 0）が 50%（`opus-4-8` 層 / 5/10）", sig)
        self.assertIn("修正を確かめる再レビューの 2 件は判定から外した（#296）", sig)

    def test_an_undeclared_run_stays_in_the_main_layer(self):
        """`rereview` が false・null・鍵なし・invocation なしの回は初回として主層に置く（推定で振り分けない）."""
        base = self._row("opus-4-8", 0, 0)
        rows = [self._rereview(base, False), self._rereview(base, None), self._rereview(base, 1),
                dict(base, invocation={"via": "inline", "parent": None}), dict(base)] \
             + [self._row("opus-4-8", 1, 0) for _ in range(5)]
        self._events(rows)
        out = self._out()
        self.assertIn("真の空振り率（報告 0 件かつ付録推奨 0）が 50%（`opus-4-8` 層 / 5/10）", out)
        self.assertNotIn("（再レビュー）", out)

    def test_a_rereview_only_population_still_shows_the_table(self):
        """判定から外した行だけの母集団でも表を出す（⚠️ が黙っている理由が見えるように）."""
        self._events([self._rereview(self._row("opus-5-5", 0, 0)) for _ in range(3)])
        self.assertIn("| opus-5-5（再レビュー） | 3 |", self._out())

    def test_a_rereview_is_one_row_whatever_its_threshold_or_effort(self):
        """再レビューは閾値・effort で割り直さない（どれでも主層から外れる）."""
        self._events([self._rereview(dict(self._row("opus-4-8", 1, 0), severity_threshold="MINOR")),
                      self._rereview(dict(self._row("opus-4-8", 1, 0), effort="medium")),
                      self._row("opus-4-8", 1, 0)])
        out = self._out()
        self.assertIn("| opus-4-8（再レビュー） | 2 |", out)
        self.assertNotIn("（閾値 ", out)
        self.assertNotIn("（effort ", out)

    _NOTE = "`（再レビュー）` の行は修正を確かめる再レビュー"

    def _counted(self, row: dict) -> dict:
        """報告 0 件率・歩留まり・検出内訳の母集団に入る形（`pre_adjust_counts` と `below_threshold_counts`）."""
        sevs = ("blocker", "critical", "major", "minor")
        return dict(row, severity_threshold="MAJOR",
                    pre_adjust_counts=dict({k: 0 for k in sevs}, schema=2, major=1),
                    below_threshold_counts=dict({k: 0 for k in sevs}, schema=1))

    def test_rereview_rows_are_split_in_the_zero_rate_yield_and_split_tables(self):
        """報告 0 件率・歩留まり・検出内訳も同じ母集団の切り方にする（#296）.

        件数を初回 2・再レビュー 1 と非対称にする（同数だと、印を付ける側を取り違えても行の文字列が揃う）.
        """
        self._events([self._counted(self._row("opus-4-8", 1, 0)) for _ in range(2)]
                     + [self._rereview(self._counted(self._row("opus-4-8", 0, 0)))])
        out = self._out()
        self.assertIn("| opus-4-8 | 2 | 0（0%） |", out)
        self.assertIn("| opus-4-8（再レビュー） | 1 | 1（100%） |", out)
        for tail in ("検出", "本文を書いた"):
            with self.subTest(table=tail):
                self.assertIn("- schema>=2/threshold=MAJOR: n=2 / %s" % tail, out)
                self.assertIn("- schema>=2/threshold=MAJOR/再レビュー: n=1 / %s" % tail, out)
        self.assertEqual(out.count(self._NOTE), 2, "報告 0 件率と付録の両方の表に注記が要る")

    def test_no_rereview_note_without_rereview_rows(self):
        """黙る条件: 再レビューの回が無ければ、どちらの表にも注記を出さない."""
        self._events([self._counted(self._row("opus-4-8", 1, 0)),
                      dict(self._counted(self._row("opus-4-8", 1, 0)), effort="medium")])
        self.assertNotIn(self._NOTE, self._out())

    def test_a_rereview_scope_skip_is_counted_apart(self):
        """反証の `scope` スキップを、再レビューと初回で分けて数える（#296）."""
        av = {"fired": False, "skip_reason": "scope", "gate_schema": 2, "calibration_schema": 3}
        self._events([dict(self._row("opus-5-5", 1, 0), adversarial_verify=dict(av)),
                      self._rereview(dict(self._row("opus-5-5", 1, 0), adversarial_verify=dict(av)))])
        line = next(l for l in self._out().splitlines() if l.startswith("  - 反証 skip 理由:"))
        self.assertIn("scope=1", line)
        self.assertIn("scope-rereview=1", line)

    def test_a_single_main_layer_keeps_the_table_folded(self):
        """世代が 1 種で判定から外した行も無いなら、表を割らない（`with_gen` と同じ方針）."""
        self._events([self._row("opus-5-5", 1, 0) for _ in range(10)])
        out = self._out()
        self.assertIn("**🔁 付録**", out)
        self.assertNotIn("| 世代 | n | 報告 0 件 | うち推奨あり |", out)

    def test_the_table_shows_when_only_excluded_rows_exist(self):
        """世代が 1 種でも、判定から外した行だけなら表を出す（⚠️ が黙る理由を見せる）."""
        self._events([dict(self._row("opus-5-5", 0, 0), effort="medium") for _ in range(10)])
        out = self._out()
        self.assertIn("| opus-5-5（effort low/medium） | 10 |", out)
        self.assertNotIn("真の空振り率", self.signals(out))

    def test_a_layer_below_the_floor_does_not_fire_alone(self):
        """下限未満の層だけでは鳴らない（n=4 で 100% でも判定しない）."""
        self._events([self._row("opus-4-8", 0, 0) for _ in range(4)])
        self.assertNotIn("真の空振り率", self._out().split("⚠️ シグナル")[-1])

    def test_the_generation_table_is_shown_when_layers_differ(self):
        """世代が 2 種以上あれば表を割って出す（読み手に引き算させない）."""
        rows = [self._row("opus-4-8", 0, 0), self._row("opus-4-8", 0, 1), self._row("opus-5", 1, 0)]
        self._events(rows)
        out = self._out()
        self.assertIn("| 世代 | n | 報告 0 件 | うち推奨あり | 真の空振り |", out)
        self.assertIn("| opus-4-8 | 2 | 2 | 1 | 1（50%） |", out)

    def test_the_json_carries_per_generation_values(self):
        rows = [self._row("opus-4-8", 0, 0), self._row("opus-5", 1, 0)]
        self._events(rows)
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        self.assertEqual(j["appendix_by_gen"]["opus-4-8"]["true_silent"], 1)
        self.assertEqual(j["appendix_by_gen"]["opus-5"]["true_silent"], 0)


class RetroSessionSuspectTest(RetroFixture):
    """旧版の publish が別セッションの値を載せた回を読み側で外す（GitHub issue #246）.

    `_events` は i 行目の publish 時刻を `2026-08-10T00:<i>:00Z` にする。窓は `first_ts` から
    publish 時刻まで。
    """

    def _row(self, session: str = "sX.jsonl", first_ts: str = "2026-08-09T23:58:00Z",
             sub_agents: int | None = 2, sub_distinct: list | None = None, reviewer: int = 2,
             source: str | None = None, gen: str = "claude-opus-5") -> dict:
        """`sub_agents=None` で `sub_agents` を持たない回を作る."""
        tokens = {"schema": 3, "window": "since-t0", "session": session, "first_ts": first_ts,
                  "main_output_k": 100.0, "sub_output_k": 200.0, "sub_cache_read_k": 100.0}
        if sub_agents is not None:
            tokens["sub_agents"] = sub_agents
        if source is not None:
            tokens["session_source"] = source
        return {"effort": "high", "size_tier": "medium", "measurement_gaps": [],
                "agents": {"explorer": 0, "reviewer": reviewer},
                "tokens": tokens,
                "models": {"schema": 1, "main": gen, "main_distinct": [gen],
                           "sub_distinct": [gen] if sub_distinct is None else sub_distinct}}

    def _json(self) -> dict:
        return json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)

    def test_two_runs_on_one_transcript_with_overlapping_windows_are_both_dropped(self):
        """① 09-24T01:26 と 01:31 の型。どちらが正しい側かは payload だけでは決まらない."""
        self._events([self._row(), self._row(first_ts="2026-08-09T23:59:30Z"),
                      self._row(session="sY.jsonl")])
        j = self._json()
        self.assertEqual(j["measurement"]["session_suspect"], {"overlap": 2})
        self.assertEqual(j["tokens"]["n_raw"], 1, "疑いの回の tokens を集計に残している")

    def test_windows_that_only_touch_still_overlap(self):
        """境界: 後の回の窓が前の回の publish 時刻ちょうどに始まる（同じ瞬間を 2 回が数えている）."""
        self._events([self._row(), self._row(first_ts="2026-08-10T00:00:00Z")])
        self.assertEqual(self._json()["measurement"]["session_suspect"], {"overlap": 2})

    def test_consecutive_runs_on_one_transcript_are_kept(self):
        """同じセッションで 2 回回すのは正常。窓が重ならなければ疑わない."""
        self._events([self._row(), self._row(first_ts="2026-08-10T00:00:30Z")])
        j = self._json()
        self.assertEqual(j["measurement"]["session_suspect"], {})
        self.assertEqual(j["tokens"]["n_raw"], 2)

    def test_runs_resolved_by_session_id_are_not_suspected(self):
        """`session_source` を持つ回は id で引いているので、窓が重なっても推定の取り違えではない."""
        self._events([self._row(source="env"), self._row(first_ts="2026-08-09T23:59:30Z",
                                                        source="env")])
        self.assertEqual(self._json()["measurement"]["session_suspect"], {})

    def test_a_fleet_without_sub_transcripts_is_dropped(self):
        """② 08-21 / 09-01 の型（どちらも `sub_agents` 0）。`sub_agents` を持たない回は `sub_distinct` で見る."""
        self._events([self._row(session="a.jsonl", sub_agents=0),
                      self._row(session="b.jsonl", sub_agents=None, sub_distinct=[]),
                      self._row(session="c.jsonl")])
        j = self._json()
        self.assertEqual(j["measurement"]["session_suspect"], {"sub-blank": 2})
        self.assertEqual(j["tokens"]["n_raw"], 1)

    def test_a_fleet_whose_sub_ran_without_model_names_is_kept(self):
        """sub が走った回（`sub_agents` 1 以上）で世代だけ空なのは model 名を引けなかっただけ."""
        self._events([self._row(sub_distinct=[])])
        self.assertEqual(self._json()["measurement"]["session_suspect"], {})

    def test_sub_distinct_is_read_only_when_it_is_empty(self):
        """`sub_agents` を持たない回でも、sub の世代が引けていれば疑わない."""
        self._events([self._row(sub_agents=None)])
        self.assertEqual(self._json()["measurement"]["session_suspect"], {})

    def test_a_single_launched_agent_is_enough(self):
        """境界: 起動 1 体でも sub が空なら疑う."""
        self._events([self._row(sub_agents=0, reviewer=1)])
        self.assertEqual(self._json()["measurement"]["session_suspect"], {"sub-blank": 1})

    def test_non_integer_agent_counts_are_not_launches(self):
        """`agents` は LLM が埋めるので bool / 文字列が来うる。体数として数えない（落ちもしない）."""
        for bad in (True, "2"):
            with self.subTest(bad=bad):
                row = self._row(sub_agents=0, reviewer=0)
                row["agents"]["specialist"] = bad
                self._events([row])
                self.assertEqual(self._json()["measurement"]["session_suspect"], {})

    def test_a_run_without_a_window_start_is_not_paired(self):
        """`first_ts` を読めない回は窓が決まらないので ① の突合に入れない（落ちもしない）."""
        self._events([self._row(), self._row(first_ts="broken")])
        self.assertEqual(self._json()["measurement"]["session_suspect"], {})

    def test_an_unresolved_session_signal_points_at_the_id(self):
        """`session-unresolved` の ⚠️ は打点ではなく id の解決を是正先に挙げる."""
        self._events([{"effort": "high", "size_tier": "medium",
                       "measurement_gaps": ["session-unresolved"]} for _ in range(5)])
        out = self.signals(self.run_script(RETRO, env=self._env()).stdout)
        self.assertIn("`session-unresolved`", out)
        self.assertIn("`CLAUDE_CODE_SESSION_ID` から transcript を引けなかった", out)

    def test_a_run_without_agents_is_not_a_blank_fleet(self):
        """agent を起動していない回の sub が空なのは正常."""
        self._events([self._row(sub_agents=0, sub_distinct=[], reviewer=0)])
        self.assertEqual(self._json()["measurement"]["session_suspect"], {})

    def test_the_dropped_run_leaves_every_generation_layer(self):
        """`models` も外す — 09-01 は実際は 4.8 なのに opus-5 と記録されていた."""
        self._events([self._row(session="a.jsonl", sub_agents=0, gen="claude-opus-4-8"),
                      self._row(session="b.jsonl")])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("**モデル世代**: `opus-5` 1 件 / `unrecorded` 1 件", out)
        self.assertIn("transcript の取り違え疑い: 1 件", out)

    def test_the_dropped_run_leaves_the_dispatch_judgement(self):
        """`dispatch` も外す — 09-24T01:26 の `agents-mismatch` は別セッションの 3 体から出ていた."""
        row = self._row(sub_agents=0)
        row["dispatch"] = {"schema": 4, "agents": 3, "waves": 1, "wave_sizes": [3],
                           "waves_expected": 1, "verdict": "batched"}
        self._events([row])
        self.assertEqual(self._json()["wave_split"]["judged"], 0)

    def test_gaps_derived_from_the_dropped_measurement_leave_too(self):
        """外した値から publish が立てた gap を欠測内訳に残さない（打点の gap は残す）.

        残すと、同じレポートで `agents-mismatch` が欠測内訳には数えられ、一括発行の抑止件数には
        入らない（外した `dispatch` が無いので）という食い違いになる。
        """
        row = self._row(sub_agents=0)
        row["measurement_gaps"] = ["agents-mismatch", "agents-abandoned", "tokens-sub",
                                   "fleet-span-mismatch", "wave"]
        self._events([row])
        j = self._json()
        self.assertEqual(j["measurement"]["gaps"], {"wave": 1})
        self.assertEqual(j["agents_decomposition"]["abandoned_marker"], 0)

    def test_intervals_filled_from_the_dropped_transcript_are_dropped(self):
        """打点を transcript の時刻で補完した回は、補完値が境界になりうる区間も外す."""
        row = self._row(sub_agents=0)
        row.update({"derived_markers": ["wave"], "duration_min": 30, "duration_triage_min": 5,
                    "duration_explore_min": 5, "duration_fleet_min": 15,
                    "duration_synthesis_min": 5, "duration_closing_min": 2})
        clean = dict(row, derived_markers=[])
        self._events([row, dict(clean, tokens=dict(clean["tokens"], session="other.jsonl",
                                                    sub_agents=2))])
        j = self._json()
        self.assertEqual(j["spans"]["fleet"]["n"], 1, "補完した区間を中央値に残している")
        self.assertEqual(j["spans"]["closing"]["n"], 2, "補完と無関係な区間まで外している")

    def test_session_windows_are_not_paired(self):
        """`session` 窓の `first_ts` はセッションの先頭なので、同じセッションの正常な 2 回でも重なる."""
        rows = [self._row(), self._row(first_ts="2026-08-09T23:59:30Z")]
        for r in rows:
            r["tokens"]["window"] = "session"
        self._events(rows)
        self.assertEqual(self._json()["measurement"]["session_suspect"], {})

    def test_a_run_resolved_by_id_still_exposes_its_estimated_partner(self):
        """id で引いた回は疑わないが、窓が重なる推定側の相手としては数える."""
        self._events([self._row(source="env"), self._row(first_ts="2026-08-09T23:59:30Z")])
        j = self._json()
        self.assertEqual(j["measurement"]["session_suspect"], {"overlap": 1})
        self.assertEqual(j["tokens"]["n_raw"], 1, "id で引いた回まで外している")

    def test_suspicion_is_judged_before_the_version_window(self):
        """① の相手が版の窓の外にあっても疑いは変わらない（絞り込みより前に全件で判定する）."""
        old, new = self._row(), self._row(first_ts="2026-08-09T23:59:30Z")
        new["plugin_version"] = "9.0.0"
        self._events([old, new])
        out = self.run_script(RETRO, "--min-plugin-version", "9.0.0", "--json", env=self._env())
        self.assertEqual(json.loads(out.stdout)["measurement"]["session_suspect"], {"overlap": 1})


class SeverityThresholdRetroTest(RetroFixture):
    """retro は旧版で焼かれた入れ子の `severity_threshold` も読み側で回収する（GitHub issue #252）."""

    def _row(self, where: str | None = "top") -> dict:
        r = {"effort": "high", "measurement_gaps": [],
             "pre_adjust_counts": {"blocker": 0, "critical": 0, "major": 10, "minor": 20,
                                   "schema": 2},
             "below_threshold_counts": {"blocker": 0, "critical": 0, "major": 0, "minor": 20},
             "blocker_count": 0, "critical_count": 0, "major_count": 4, "minor_count": 0}
        if where == "top":
            r["severity_threshold"] = "MAJOR"
        elif where is not None:
            r[where]["severity_threshold"] = "MAJOR"
        return r

    def test_a_nested_value_joins_the_main_layer(self):
        self._events([self._row(), self._row("below_threshold_counts"),
                      self._row("pre_adjust_counts")])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("schema>=2/threshold=MAJOR: n=3", out)
        self.assertNotIn("schema>=2/threshold=?", out)

    def test_the_health_section_says_what_was_recovered_and_what_is_missing(self):
        self._events([self._row(), self._row("below_threshold_counts"), self._row(None)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("1 件は入れ子からトップレベルへ回収 / 1 件は欠落で `threshold=?` に置いた", out)
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        self.assertEqual(j["measurement"]["severity_threshold"],
                         {"nested_recovered": 1, "missing": 1})

    def test_either_count_alone_is_reported(self):
        """回収だけ・欠落だけの窓でも行を出す（片方が 0 でも黙らない）."""
        for rows, recovered, missing in (([self._row("below_threshold_counts")], 1, 0),
                                         ([self._row(None)], 0, 1)):
            with self.subTest(recovered=recovered, missing=missing):
                self._events(rows)
                out = self.run_script(RETRO, env=self._env()).stdout
                self.assertIn("%d 件は入れ子からトップレベルへ回収 / %d 件は欠落"
                              % (recovered, missing), out)

    def test_nothing_is_said_when_every_row_has_it(self):
        self._events([self._row(), self._row()])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("## レビュー振り返り", out)
        self.assertNotIn("severity_threshold:", out)

    def test_recovery_is_counted_inside_the_version_window(self):
        """回収件数は `--min-plugin-version` で絞った後の窓で数える（欠落の件数と母集団を揃える）."""
        old = self._row("below_threshold_counts")
        new = dict(self._row(), plugin_version="9.0.0")
        self._events([old, new])
        out = self.run_script(RETRO, "--min-plugin-version", "9.0.0", "--json", env=self._env())
        self.assertEqual(json.loads(out.stdout)["measurement"]["severity_threshold"],
                         {"nested_recovered": 0, "missing": 0})

    def test_recovery_is_counted_in_the_same_population_as_the_missing(self):
        """報告件数が無く歩留まりから外れる回は、回収しても「回収」に数えない（表が動かないので）."""
        row = self._row("below_threshold_counts")
        for k in ("blocker_count", "critical_count", "major_count", "minor_count"):
            del row[k]
        self._events([row])
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        self.assertEqual(j["measurement"]["severity_threshold"],
                         {"nested_recovered": 0, "missing": 0})

    def test_a_row_lifted_by_publish_is_not_counted_as_recovered(self):
        """publish が昇格済み（トップレベル + 親にも残る + `.nested` gap）の行は数えない."""
        row = self._row("below_threshold_counts")
        row["severity_threshold"] = "MAJOR"
        row["measurement_gaps"] = ["payload:severity_threshold.nested"]
        self._events([row])
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        self.assertEqual(j["measurement"]["severity_threshold"],
                         {"nested_recovered": 0, "missing": 0})


class BodyBoundRetroTest(RetroFixture):
    """retro が付録・報告件数の上限超えを契約 (a) どおりに読む（GitHub issue #248）.

    契約 (a): 閾値未満は本文を書かず件数だけ返し、付録に載せるのは閾値以上で列挙された指摘だけ。
    だから `本文を書いた`（pre − below）は下限で、付録と報告件数から見た下限と並べて読む。
    """

    def _row(self, major: int = 1, minor_below: int = 5, reported: int = 0, listed: int = 0,
             rec: int = 0, added: int = 0) -> dict:
        # `added` は skeptic の `findings_added`。上限には足さない（pre に入っている / body_bound.py）
        """pre は MAJOR `major` 件 + MINOR `minor_below` 件、below は MINOR `minor_below` 件."""
        return {"effort": "high", "size_tier": "medium", "measurement_gaps": [],
                "severity_threshold": "MAJOR",
                "pre_adjust_counts": {"blocker": 0, "critical": 0, "major": major,
                                      "minor": minor_below, "schema": 2},
                "below_threshold_counts": {"blocker": 0, "critical": 0, "major": 0,
                                           "minor": minor_below},
                "blocker_count": 0, "critical_count": 0, "major_count": reported,
                "minor_count": 0,
                "recall_skeptic": {"fired": added > 0, "findings_added": added},
                "appendix": {"schema": 1, "listed": listed, "recommended": rec}}

    def _out(self) -> str:
        return self.run_script(RETRO, env=self._env()).stdout

    def _json(self) -> dict:
        return json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)

    def test_the_lower_bound_is_shown_next_to_the_written_count(self):
        """本文を書いた 1（pre 6 − below 5）なのに付録が 3 行 → 下限は 3."""
        self._events([self._row(listed=3)])
        out = self._out()
        self.assertIn("本文を書いた 1（検出 6 − 件数のみ 5）", out, "`本文を書いた` の値は変えない")
        self.assertIn("上限超え 1/1 回**（付録 1 回 / 報告件数 0 回", out)
        self.assertIn("本文を書いたのは **3 件以上**で、書いた後の破棄率は **100.0% 以上**", out)

    def test_rows_without_an_appendix_still_add_their_written_count(self):
        """付録を持たない回（判定できない回）の下限は `pre − below` のまま足す."""
        no_apx = self._row(major=2)
        del no_apx["appendix"]
        self._events([self._row(listed=3), no_apx])
        self.assertIn("上限超え 1/1 回", self._out())
        self.assertIn("本文を書いたのは **5 件以上**", self._out())

    def test_a_non_positive_lower_bound_has_no_rate(self):
        """below が pre を超えた旧データ（本文を書いた数が負）では分母が無いので率を出さない."""
        row = self._row(major=0, minor_below=5)
        row["below_threshold_counts"]["minor"] = 6
        self._events([row])
        out = self._out()
        self.assertIn("本文を書いたのは **0 件以上**。", out)
        self.assertNotIn("破棄率は **0.0%", out)

    def test_exactly_at_the_bound_says_nothing(self):
        """境界: 付録が上限ちょうど（本文を書いた 1 − 報告 0 = 1 行）なら上限超えではない."""
        self._events([self._row(listed=1)])
        self.assertNotIn("上限超え", self._out())
        self._events([self._row(listed=2)])
        self.assertIn("上限超え 1/1 回", self._out())

    def test_reported_counts_over_the_bound_also_count(self):
        """兄弟ケース: 報告件数が本文を書いた数を超える（付録 0 行でも上限超え）."""
        self._events([self._row(reported=2)])
        out = self._out()
        self.assertIn("上限超え 1/1 回**（付録 0 回 / 報告件数 1 回", out)
        # 下限は付録 + 報告（本文を書いた 1 より報告 2 の方が大きい）
        self.assertIn("本文を書いたのは **2 件以上**", out)

    def test_findings_added_do_not_raise_the_bound(self):
        """skeptic の指摘は pre に入っているので上限にも下限にも足さない（二重計上しない）."""
        self._events([self._row(listed=2, added=1)])
        out = self._out()
        self.assertIn("上限超え 1/1 回", out)
        self.assertIn("本文を書いたのは **2 件以上**", out)

    def test_below_only_true_silence_is_split_by_the_appendix(self):
        """「閾値未満のみ」の真の空振りのうち、付録には出た回（推奨なし）を分ける."""
        self._events([self._row(major=0, listed=2), self._row(major=0, listed=0)])
        j = self._json()
        self.assertEqual(j["true_silent_split"]["below"], 2)
        self.assertEqual(j["true_silent_split"]["below_listed"], 1)
        self.assertEqual(j["true_silent_split"]["below_over"], 1)
        self.assertIn("うち 1 件は付録には出た", self._out())

    def test_appendix_rows_within_the_bound_are_not_called_uncontracted(self):
        """上限内の付録行（閾値以上で書かれて報告マトリクスで落ちた指摘）は契約 (a) どおり.

        本文を書いた 2 件（MAJOR 2・below 0）が付録 2 行に出た回は、付録には出たが契約外ではない。
        """
        self._events([self._row(major=2, minor_below=0, listed=2) for _ in range(10)])
        j = self._json()
        self.assertEqual((j["true_silent_split"]["below_listed"],
                          j["true_silent_split"]["below_over"]), (10, 0))
        sig = self.signals(self._out())
        self.assertIn("残る 10 件は付録に出たが推奨なし", sig)
        self.assertNotIn("契約外", sig)

    def test_the_prescription_does_not_say_absent_from_the_appendix_when_it_was_listed(self):
        """⚠️ の処方文は「付録にも出ていない」と言い切るのを、付録に無い回だけにする."""
        self._events([self._row(major=0, listed=1) for _ in range(4)]
                     + [self._row(major=0) for _ in range(6)])
        out = self.signals(self._out())
        self.assertIn("付録にも出ていないのは 6 件", out)
        self.assertIn("残る 4 件は付録に出たが推奨なし。うち 4 件は付録が上限を超えた", out)
        self._events([self._row(major=0) for _ in range(10)])
        self.assertIn("報告にも付録にも出ていない", self.signals(self._out()))

    def test_rescues_by_uncontracted_rows_are_counted(self):
        """上限 0 の回の推奨は、閾値未満に数えた指摘の本文から来ている（契約外の行に救われた）."""
        # 上限 0 を 2 回・上限 2 を 1 回にする（1 対 1 だと判定を反転しても件数が同じになる）
        self._events([self._row(major=0, listed=1, rec=1), self._row(major=0, listed=1, rec=1),
                      self._row(major=2, listed=1, rec=1)])
        j = self._json()
        self.assertEqual(j["appendix_bound"], {"rescued_judged": 3, "rescued_uncontracted": 2})
        self.assertIn("上限を判定できた 3 件中 2 件は付録の上限が 0", self._out())

    def test_the_markers_are_not_counted_as_missing_measurements(self):
        """上限超えは欠測ではなく契約違反。欠測内訳にも ⚠️ にも入れない."""
        rows = [self._row(listed=1) for _ in range(6)]
        for r in rows:
            r["measurement_gaps"] = ["payload:appendix.exceeds-body",
                                     "payload:report_counts.exceeds-body"]
        self._events(rows)
        j = self._json()
        self.assertNotIn("payload:appendix.exceeds-body", j["measurement"]["gaps"])
        self.assertEqual(j["body_bound_marker"], {"appendix": 6, "report": 6})
        self.assertNotIn("exceeds-body", self.signals(self._out()))


class ReportTemplateRetroTest(RetroFixture):
    """retro が定型レポートの率を skill 別に、判定できた回を分母にして出す（GitHub issue #250）."""

    def _row(self, state, plugin: str = "code-review:self-review") -> dict:
        gaps = ["report-template"] if state == "absent" else []
        return {"_plugin": plugin, "effort": "high", "measurement_gaps": gaps,
                "report_template": state}

    def test_rates_are_per_skill_over_judged_runs(self):
        self._events([self._row("absent"), self._row("present"), self._row(None),
                      self._row("present", "code-review:review")])
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        self.assertEqual(j["measurement"]["report_template"],
                         {"self-review": {"judged": 2, "absent": 1},
                          "review": {"judged": 1, "absent": 0}})
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("定型レポート（publish の前に出したか / #250）: review 判定 1 件中 0 件で定型なし / "
                      "self-review 判定 2 件中 1 件で定型なし", out)

    def test_nothing_is_said_without_judged_runs(self):
        self._events([self._row(None), {"effort": "high", "measurement_gaps": []}])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("## レビュー振り返り", out)
        self.assertNotIn("定型レポート（", out)

    def test_rates_are_split_by_route(self):
        """経路（`invocation`）を持つ回だけを via/parent で割る（GitHub issue #265）."""
        def routed(state, via, parent=None):
            return dict(self._row(state), invocation={"via": via, "parent": parent, "schema": 2})
        self._events([routed("present", "slash"), routed("absent", "skill-tool", "feature-dev:feature-dev"),
                      routed("present", "skill-tool", "feature-dev:feature-dev"),
                      routed(None, "inline"), self._row("absent")])
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        self.assertEqual(j["measurement"]["report_template_by_route"],
                         {"slash/-": {"judged": 1, "absent": 0},
                          "skill-tool/feature-dev:feature-dev": {"judged": 2, "absent": 1}})
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("定型レポートの経路別（via/parent / #265）: skill-tool/feature-dev:feature-dev "
                      "判定 2 件中 1 件で定型なし / slash/- 判定 1 件中 0 件で定型なし", out)

    def test_a_parent_from_the_unbounded_judge_is_split_off(self):
        """parent の遡りに境界が無かった判定器（`schema` 無し・1）の回は印を付けて分ける（GitHub issue #301）.

        parent が null の回は分けない（新しい規則は旧規則が遡った範囲の一部しか見ないので、旧規則で
        null の回は新しい規則でも null）。
        """
        def routed(state, parent, **extra):
            return dict(self._row(state), invocation=dict({"via": "skill-tool", "parent": parent}, **extra))
        self._events([routed("absent", "feature-dev:feature-dev"),
                      routed("present", "feature-dev:feature-dev", schema=1),
                      routed("present", "feature-dev:feature-dev", schema=True),
                      routed("present", "feature-dev:feature-dev", schema=2),
                      routed("present", None), routed("absent", None, schema=2)])
        j = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)
        self.assertEqual(j["measurement"]["report_template_by_route"],
                         {"skill-tool/feature-dev:feature-dev（旧判定）": {"judged": 3, "absent": 1},
                          "skill-tool/feature-dev:feature-dev": {"judged": 1, "absent": 0},
                          "skill-tool/-": {"judged": 2, "absent": 1}})
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("`（旧判定）` は parent の遡りに境界が無かった判定器の回", out)

    def test_no_old_judge_note_without_old_parents(self):
        self._events([dict(self._row("present"), invocation={"via": "slash", "parent": None})])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("定型レポートの経路別", out)
        self.assertNotIn("旧判定", out)

    def test_no_route_line_without_invocation(self):
        self._events([self._row("absent"), self._row("present")])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("定型レポート（", out)
        self.assertNotIn("経路別", out)


class RetroAdversarialEffortTest(RetroFixture):
    """反証の不発を effort 帯で割り、⚠️ にしない（GitHub issue #249）.

    high のゲートは BLOCKER 60-94 / CRITICAL 80-94 だけで、不発率は「上流に MAJOR も無かった」回と
    「MAJOR はあったが帯の外」の回の和になる（率からは行動が決まらない）。xhigh 以上の不発は報告見込みの
    指摘 0 件に近く、報告 0 件率と同じものを測る。どちらも「既定 high のゲート幅を再検討」の ⚠️ として
    出すと是正先を誤る。
    """

    VERDICTS = {"confirmed": 1, "refuted": 0, "uncertain": 0, "severity_inflated": 0, "contested": 0}

    def _adv(self, effort, gen: str | None, dry: bool, reported: int = 0,
             pre: dict | None = None, threshold: str | None = None,
             verdicts: dict | None = None, gate: int = 2) -> dict:
        av = {"gate_schema": gate, "calibration_schema": 3, "fired": not dry,
              "skip_reason": "no-eligible-findings" if dry else None}
        if not dry:
            av.update(verdicts or self.VERDICTS)
        r = {"size_tier": "medium", "measurement_gaps": [], "adversarial_verify": av,
             "blocker_count": 0, "critical_count": 0, "major_count": reported, "minor_count": 0,
             "pre_adjust_counts": dict({"schema": 2, "blocker": 0, "critical": 0, "major": 1,
                                        "minor": 0}, **(pre or {})),
             "appendix": {"schema": 1, "listed": 0, "recommended": 0}}
        if effort is not None:
            r["effort"] = effort
        if gen is not None:
            r["models"] = self._models("claude-%s" % gen)
        if threshold is not None:
            r["severity_threshold"] = threshold
        return r

    def _out(self) -> str:
        return self.run_script(RETRO, env=self._env()).stdout

    def _adv_json(self) -> dict:
        return json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)[
            "adversarial_verify"]

    def test_a_high_only_population_does_not_ring(self):
        """high だけの母集団では、全件不発でも ⚠️ を 1 本も出さない（帯の定義で決まる不発）."""
        self._events([self._adv("high", "opus-5-5", True, reported=1) for _ in range(12)])
        out = self._out()
        self.assertEqual(self.signals(out), "")
        self.assertIn("- high: 不発 12/12（100%）。ゲートが BLOCKER 60-94 / CRITICAL 80-94 だけ", out)

    def test_xhigh_non_firing_is_left_to_the_true_silent_signal(self):
        """xhigh 以上の不発は報告 0 件と同じ現象。⚠️ は真の空振りの 1 本だけ（2 本鳴らさない）."""
        self._events([self._adv("xhigh", "opus-4-8", True) for _ in range(12)])
        out = self._out()
        sig = self.signals(out)
        bullets = [ln for ln in sig.splitlines() if ln.startswith("- ")]
        self.assertEqual(len(bullets), 1, sig)
        self.assertIn("真の空振り率", bullets[0])
        # high の帯が無くても、後ろの帯を出す
        self.assertIn("- xhigh+: 不発 12/12（100%）", out)

    def test_bands_and_generations_are_listed(self):
        """帯ごとに不発率を出し、帯の中に世代が 2 種以上あるときだけ世代別を添える."""
        self._events([self._adv("high", "opus-4-8", True) for _ in range(3)]
                     + [self._adv("xhigh", "opus-4-8", True), self._adv("xhigh", "opus-4-8", False),
                        self._adv("max", "opus-5", False)]
                     + [self._adv(None, "opus-5", True)])
        out = self._out()
        self.assertIn("- high: 不発 3/3（100%）", out)
        self.assertNotIn("opus-4-8 3/3", out, "世代が 1 つの帯に同じ数字を繰り返している")
        self.assertIn("- xhigh+: 不発 1/3（33%）", out, "max を xhigh 以上に入れていない")
        self.assertIn("opus-4-8 1/2 / opus-5 0/1", out)
        self.assertIn("- other: 不発 1/1（100%）。effort 未記録など", out)

    def test_no_band_lines_without_an_in_scope_run(self):
        """判定対象の回が無ければ、帯の見出しも出さない."""
        r = self._adv("low", "opus-5", True)
        r["adversarial_verify"]["skip_reason"] = "effort"
        self._events([r, self._adv("high", "opus-5", True)])
        self.assertIn("effort 帯別", self._out())
        self._events([r])
        self.assertNotIn("effort 帯別", self._out())

    def test_fixed_config_runs_get_their_own_band(self):
        """#655 以降の回（`gate_schema` 3）は effort を問わず `fixed` 帯に入れ、high / xhigh+ と混ぜない."""
        self._events([self._adv("medium", "opus-5-5", True, gate=3),
                      self._adv("high", "opus-5-5", True, gate=3),
                      self._adv("xhigh", "opus-5-5", False, gate=3),
                      self._adv("high", "opus-5-5", True)])
        out = self._out()
        self.assertIn("- fixed: 不発 2/3（67%）。#655 以降の回", out)
        self.assertIn("- high: 不発 1/1（100%）", out)
        self.assertNotIn("- xhigh+:", out)
        self.assertNotIn("- other:", out, "gate 3 の medium を other 帯に入れている")
        adv = self._adv_json()
        self.assertEqual((adv["by_effort"]["fixed"]["n"], adv["by_effort"]["fixed"]["fired"]), (3, 1))
        self.assertEqual(adv["n"], 4, "medium の gate 3 の回を設計上非該当として落としている")

    def test_the_band_breakdown_sums_to_the_aggregate(self):
        self._events([self._adv("high", "opus-5", True), self._adv("xhigh", "opus-5", False),
                      self._adv("medium", "opus-5", True)])
        adv = self._adv_json()
        self.assertEqual(sum(b["n"] for b in adv["by_effort"].values()), adv["n"])
        self.assertEqual(sum(b["fired"] for b in adv["by_effort"].values()), adv["fired"])
        self.assertEqual(adv["by_effort"]["xhigh+"]["by_gen"]["opus-5"],
                         {"n": 1, "fired": 1, "skips": {}})
        self.assertEqual(adv["valuable"], 1, "verdict が返った回を価値ありと数えていない")

    # ---- 報告見込みの MAJOR への verdict（再検討条件の後半の代理） ----

    MAJOR_VERDICTS = {"confirmed": 1, "refuted": 1, "uncertain": 0, "severity_inflated": 2,
                      "contested": 0}

    def test_major_only_verdicts_are_summed_under_the_xhigh_band(self):
        """上流の BLOCKER + CRITICAL が 0 件・閾値 MAJOR の発火回だけを合算する."""
        mo = dict(verdicts=self.MAJOR_VERDICTS, threshold="MAJOR")
        self._events([self._adv("xhigh", "opus-5", False, **mo),
                      self._adv("max", "opus-5", False, **mo),
                      # 以下は MAJOR 以外が反証にかかりうる / そう言えないので入れない
                      self._adv("xhigh", "opus-5", False, pre={"critical": 1}, **mo),
                      self._adv("xhigh", "opus-5", False, pre={"blocker": 1}, **mo),
                      # 閾値の欠けた回・MINOR の回は verdict の内訳を変えておく（取り違えても合計が
                      # 一致して通ってしまわないように）
                      self._adv("xhigh", "opus-5", False),
                      self._adv("xhigh", "opus-5", False, threshold="MINOR"),
                      self._adv("xhigh", "opus-5", False, pre={"minor": None}, **mo),
                      self._adv("xhigh", "opus-5", True, threshold="MAJOR")])
        out = self._out()
        self.assertIn("報告見込みの MAJOR への verdict", out)
        self.assertIn("2 回・8 件のうち refuted 2（25%）/ severity_inflated 4（50%）/ "
                      "confirmed 2（25%）", out)
        self.assertEqual(self._adv_json()["by_effort"]["xhigh+"]["major_only"],
                         {"n": 2, "confirmed": 2, "refuted": 2, "uncertain": 0,
                          "severity_inflated": 4, "contested": 0})

    def test_major_only_line_is_not_printed_for_the_high_band(self):
        """high の MAJOR だけの発火は high-risk surface の 85-94 帯で、報告された MAJOR の代理ではない."""
        self._events([self._adv("high", "opus-5", False, verdicts=self.MAJOR_VERDICTS,
                                threshold="MAJOR")])
        out = self._out()
        self.assertIn("- high: 不発 0/1", out)
        self.assertNotIn("報告見込みの MAJOR への verdict", out)


class RetroCommentAccuracyTest(RetroFixture):
    """comment-accuracy の reviewer（`comment_accuracy` / self-review のみ）の集計（GitHub issue #701）."""

    def _row(self, fired: bool, reason=None, ledger=None) -> dict:
        r = {"effort": "high", "comment_accuracy": {"fired": fired, "skip_reason": reason, "gate_schema": 1}}
        if ledger is not None:
            r["finding_ledger"] = ledger
        return r

    @staticmethod
    def _f(focus: str, report: str = "body") -> dict:
        return {"report": report, "focus": focus, "severity": "MINOR"}

    def test_valuable_runs_are_counted_from_the_ledger(self):
        """価値は本文に載った focus `comment-accuracy` の指摘。付録・別の focus は数えない."""
        self._events([self._row(True, ledger=[self._f("comment-accuracy")]),
                      self._row(True, ledger=[self._f("comment-accuracy")]),
                      self._row(True, ledger=[self._f("comment-accuracy", "appendix"),
                                              self._f("builtin-review")]),
                      self._row(True),
                      self._row(False, "no-signal")])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("コメント整合（#701・#712）: 起動 4/4 回（指摘を報告 2 回）", out)
        self.assertIn("no-signal=1", out)

    def test_no_signal_and_scope_are_out_of_scope(self):
        """`no-signal` は設計上の非該当で分母から外す。`scope` も既存の規則どおり分母の外."""
        self._events([self._row(True), self._row(False, "no-signal"), self._row(False, "scope")])
        ca = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)["comment_accuracy"]
        self.assertEqual((ca["n"], ca["fired"], ca["dropped_scope"]), (1, 1, 2))

    def test_gap_rate_counts_only_runs_after_701(self):
        """`payload:comment_accuracy` の欠測率は #701 以降の回を分母にする（前の回を入れると薄まる）."""
        old = [{"effort": "high", "measurement_gaps": []} for _ in range(60)]
        new = ([dict(self._row(True), measurement_gaps=[]) for _ in range(5)]
               + [{"effort": "high", "measurement_gaps": ["payload:comment_accuracy"]} for _ in range(5)])
        self._events(old + new)
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("計測マーカー `payload:comment_accuracy` の欠測が 50%（5/10）", out)

    def test_mismatch_is_a_deviation_over_compared_runs(self):
        """`comment-accuracy-mismatch` は欠測の枠に入れず、突き合わせられた回で割る（#701）.

        突き合わせられたのは `comment_accuracy` の申告と `comment_accuracy_run` があって窓が `since-t0` の 5 回で、そのうち 2 回が食い違い。
        transcript を引けなかった 15 回を分母に入れると 2/20 = 10% で ⚠️ に届かない
        """
        run = {"comment_accuracy_run": {"schema": 1, "agents": 0}, "tokens": {"window": "since-t0"}}
        compared = ([dict(self._row(False, "no-signal"), measurement_gaps=["comment-accuracy-mismatch"], **run)
                     for _ in range(2)]
                    + [dict(self._row(False, "no-signal"), measurement_gaps=[], **run) for _ in range(3)])
        unread = [dict(self._row(False, "no-signal"), measurement_gaps=[]) for _ in range(15)]
        # 条件が 1 つだけ欠けた回（申告が無い・起動体数が無い・窓が `session`）も分母に入れない
        partial = [{"effort": "high", "measurement_gaps": [], **run},
                   dict(self._row(False, "no-signal"), measurement_gaps=[], tokens={"window": "since-t0"}),
                   dict(self._row(False, "no-signal"), measurement_gaps=[], **dict(run, tokens={"window": "session"}))]
        self._events(compared + unread + partial)
        r = self.run_script(RETRO, env=self._env())
        self.assertIn("コメント整合の起動の申告の食い違い `comment-accuracy-mismatch` が 40%（2/5）", r.stdout)
        self.assertNotIn("計測マーカー `comment-accuracy-mismatch`", r.stdout)
        dev = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)["comment_accuracy_deviation"]
        self.assertEqual(dev, {"mismatch": 2, "judged": 5})

    def test_a_rare_mismatch_is_silent(self):
        """10 回中 1 回（10%）では知らせず、2 回（20%）で知らせる."""
        run = {"comment_accuracy_run": {"schema": 1, "agents": 0}, "tokens": {"window": "since-t0"}}
        for bad, want in ((1, False), (2, True)):
            with self.subTest(mismatch=bad):
                self._events([dict(self._row(False, "no-signal"), **run,
                                   measurement_gaps=["comment-accuracy-mismatch"] if i < bad else [])
                              for i in range(10)])
                out = self.run_script(RETRO, env=self._env()).stdout
                self.assertEqual("コメント整合の起動の申告の食い違い `comment-accuracy-mismatch` が %d%%" % (bad * 10) in out, want)


class RetroRuleDocsTest(RetroFixture):
    """claude-md-compliance の reviewer（`claude_md_compliance`）の集計（GitHub issue #774）."""

    @staticmethod
    def _row(fired: bool, reason=None, **extra) -> dict:
        return dict({"effort": "high", "measurement_gaps": [],
                     "claude_md_compliance": {"fired": fired, "skip_reason": reason, "gate_schema": 1}}, **extra)

    def _json(self) -> dict:
        return json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)

    def test_runs_without_rule_docs_leave_the_denominator(self):
        def f(focus, report="body"):
            return [{"report": report, "focus": focus, "severity": "MINOR"}]
        self._events([self._row(True, finding_ledger=f("claude-md-compliance")),
                      self._row(True, finding_ledger=f("claude-md-compliance")),
                      self._row(True, finding_ledger=f("claude-md-compliance", "appendix")),
                      self._row(True, finding_ledger=f("comment-accuracy")),
                      self._row(False, "no-rule-docs"), self._row(False, "not-rules"), self._row(False, "scope")])
        st = self._json()["claude_md_compliance"]
        self.assertEqual((st["n"], st["fired"], st["valuable"], st["dropped_scope"]), (4, 4, 2, 3))
        self.assertIn("規約整合（#774）: 起動 4/4 回（指摘を報告 2 回）", self.run_script(RETRO, env=self._env()).stdout)

    def test_runs_before_the_layer_are_not_in_the_gap_rate(self):
        old = [{"effort": "high", "measurement_gaps": []} for _ in range(60)]
        self._events(old + [self._row(True) for _ in range(5)]
                     + [{"effort": "high", "measurement_gaps": ["payload:claude_md_compliance"]} for _ in range(5)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("計測マーカー `payload:claude_md_compliance` の欠測が 50%（5/10）", out)
        self._events(old)
        self.assertNotIn("規約整合", self.run_script(RETRO, env=self._env()).stdout)

    def test_mismatch_is_a_deviation_over_compared_runs(self):
        run = {"claude_md_compliance_run": {"schema": 1, "agents": 0}, "tokens": {"window": "since-t0"}}
        gap = {"measurement_gaps": ["claude-md-compliance-mismatch"]}
        self._events([self._row(True, **run, **gap) for _ in range(2)] + [self._row(True, **run) for _ in range(3)]
                     + [self._row(True) for _ in range(15)])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("規約整合の起動の申告の食い違い `claude-md-compliance-mismatch` が 40%（2/5）", out)
        self.assertNotIn("計測マーカー `claude-md-compliance-mismatch`", out)
        dev = self._json()
        self.assertEqual(dev["claude_md_compliance_deviation"], {"mismatch": 2, "judged": 5})
        self.assertEqual(dev["comment_accuracy_deviation"], {"mismatch": 0, "judged": 0})


class RetroMdPolishTest(RetroFixture):
    """Markdown 推敲（`md_polish` / self-review のみ）の集計（GitHub issue #243）."""

    def _row(self, fired: bool, reason=None, suggested=0, gaps=(), plugin=None) -> dict:
        r = {"effort": "high", "measurement_gaps": list(gaps),
             "md_polish": {"fired": fired, "skip_reason": reason, "suggested": suggested,
                           "gate_schema": 1}}
        if plugin:
            r["_plugin"] = plugin
        return r

    def _out(self) -> str:
        return self.run_script(RETRO, env=self._env()).stdout

    def test_fired_and_valuable_runs_are_counted(self):
        """提案が 1 件以上の回だけを価値ありと数える。`-1`（測定不能）は数えない."""
        self._events([self._row(True, suggested=2), self._row(True, suggested=0),
                      self._row(True, suggested=-1), self._row(False, "no-md-prose"),
                      self._row(False, "not-installed")])
        out = self._out()
        self.assertIn("Markdown 推敲（self-review のみ / #243）: 起動 3 回（提案あり 1 回）", out)
        self.assertIn("no-md-prose=1", out)
        self.assertIn("not-installed=1", out)

    def test_skip_reasons_are_out_of_scope_for_the_denominator(self):
        """起動しなかった理由はどれも設計上の非該当。判定対象（分母）に入れない."""
        self._events([self._row(True, suggested=1)] + [self._row(False, r)
                      for r in ("no-md-prose", "embed", "scope", "not-installed")])
        md = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)["md_polish"]
        self.assertEqual((md["n"], md["fired"], md["dropped_scope"]), (1, 1, 4))

    def test_no_line_for_a_population_without_the_field(self):
        self._events([{"_plugin": "code-review:review", "effort": "high", "measurement_gaps": []}
                      for _ in range(3)])
        self.assertNotIn("Markdown 推敲", self._out())

    def test_total_agents_counts_a_fired_md_polish(self):
        """体数の中央値（fleet・トークンとの相関の x 軸）に推敲 agent を入れる."""
        rows = []
        for fired in (True, False):
            r = self._row(fired, None if fired else "no-md-prose", 1 if fired else 0)
            r.update({"size_tier": "small" if fired else "large", "duration_fleet_min": 10,
                      "agents": {"explorer": 0, "reviewer": 2}})
            rows.append(r)
        self._events(rows)
        tiers = {t["key"]: t["agents_median"]
                 for t in json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)["tiers"]}
        self.assertEqual(tiers["high/small"], 3, "起動した推敲 agent を体数に足していない")
        self.assertEqual(tiers["high/large"], 2, "起動していない推敲 agent を足している")

    def test_total_agents_counts_the_builtin_wrapper_and_comment_polish(self):
        """組み込みを包む agent とコメント推敲の専任 agent を体数に足す。旧形の comment_polish は足さない（#691）."""
        new = {"effort": "high", "measurement_gaps": [], "size_tier": "small", "duration_fleet_min": 10,
               "agents": {"explorer": 0, "reviewer": 1},
               "builtin_review": {"fired": True, "launched": 2}, "comment_polish": {"fired": True}}
        old = {"effort": "high", "measurement_gaps": [], "size_tier": "large", "duration_fleet_min": 10,
               "agents": {"explorer": 0, "reviewer": 2}, "comment_polish": {"fired": True}}
        self._events([new, old])
        tiers = {t["key"]: t["agents_median"]
                 for t in json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)["tiers"]}
        self.assertEqual(tiers["high/small"], 4, "包む agent かコメント推敲の agent を体数に足していない")
        self.assertEqual(tiers["high/large"], 2, "旧形のコメント推敲を体数に足している")

    def test_total_agents_ignores_a_launched_that_is_not_a_positive_count(self):
        for launched in (None, True, -1, "2", 0):
            with self.subTest(launched=launched):
                self._events([{"effort": "high", "measurement_gaps": [], "size_tier": "small", "duration_fleet_min": 10,
                               "agents": {"explorer": 0, "reviewer": 2},
                               "builtin_review": {"fired": True, "launched": launched}}])
                r = self.run_script(RETRO, "--json", env=self._env())
                self.assertEqual(r.returncode, 0, r.stderr)
                tiers = {t["key"]: t["agents_median"] for t in json.loads(r.stdout)["tiers"]}
                self.assertEqual(tiers["high/small"], 2)

    def test_builtin_skip_is_out_of_scope_for_the_layer_denominators(self):
        """組み込みに置き換えた self-review の `builtin`（層が無い）は設計上の非該当。分母に入れない（#691）."""
        fired = {"fired": True, "skip_reason": None, "gate_schema": 3, "calibration_schema": 3,
                 "confirmed": 1, "refuted": 0, "uncertain": 0, "severity_inflated": 0, "contested": 0}
        none = {"fired": False, "skip_reason": "builtin", "gate_schema": 3, "calibration_schema": 3}
        base = {"effort": "high", "measurement_gaps": []}
        self._events([dict(base, adversarial_verify=dict(fired)),
                      dict(base, adversarial_verify=dict(none)), dict(base, adversarial_verify=dict(none))])
        adv = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)["adversarial_verify"]
        self.assertEqual((adv["n"], adv["dropped_scope"], adv["skips"].get("builtin")), (1, 2, 2))

    def test_md_polish_gaps_use_the_self_review_denominator(self):
        """self-review でしか立たない gap。review の回で薄めない（`late-publish` と同じ扱い）."""
        rows = [self._row(False, "no-md-prose", gaps=["payload:md_polish.skip_reason"])
                for _ in range(6)]
        rows += [{"_plugin": "code-review:review", "effort": "high", "measurement_gaps": []}
                 for _ in range(30)]
        self._events(rows)
        sig = self.signals(self._out())
        self.assertIn("payload:md_polish.skip_reason", sig, "review の回で薄めている")
        self.assertIn("self-review の publish 節", sig, "是正先が両 SKILL の既定に落ちている")



class RetroCommentPolishTest(RetroFixture):
    """コメント推敲の専任 agent（`comment_polish` / self-review のみ）の集計（GitHub issue #717）."""

    def _row(self, fired: bool, reason=None, suggested=0, gaps=()) -> dict:
        return {"effort": "medium", "measurement_gaps": list(gaps),
                "comment_polish": {"fired": fired, "skip_reason": reason, "suggested": suggested,
                                   "gate_schema": 2}}

    OLD = {"effort": "medium", "measurement_gaps": [], "comment_polish": {"fired": True, "suggested": 3}}

    def test_reasons_are_counted_and_out_of_scope(self):
        self._events([self._row(True, suggested=2), self._row(True, suggested=-1), dict(self.OLD)]
                     + [self._row(False, r) for r in ("no-signal", "no-code-file", "scope")])
        out = self.run_script(RETRO, env=self._env()).stdout
        self.assertIn("コメント推敲（self-review のみ / #717）: 起動 2 回（提案あり 1 回）", out)
        self.assertIn("no-code-file=1", out)
        cp = json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)["comment_polish"]
        self.assertEqual((cp["n"], cp["fired"], cp["dropped_scope"], cp["dropped_schema"]), (2, 2, 3, 1))

    def test_old_rows_alone_add_no_count_line(self):
        self._events([dict(self.OLD) for _ in range(3)])
        self.assertNotIn("コメント推敲（self-review のみ", self.run_script(RETRO, env=self._env()).stdout)

    def test_gaps_are_divided_by_the_runs_that_can_have_them(self):
        """理由を持たない旧版の回で薄めない."""
        self._events([self._row(False, gaps=["payload:comment_polish.skip_reason"]) for _ in range(6)]
                     + [dict(self.OLD) for _ in range(60)])
        sig = self.signals(self.run_script(RETRO, env=self._env()).stdout)
        self.assertIn("payload:comment_polish.skip_reason", sig)
        self.assertIn("`comment_polish` の記述漏れ", sig)

    def test_runs_that_lost_the_version_marker_stay_in_the_denominator(self):
        """同期で `gate_schema` を落とした回も分母に数える。gap のある回だけで割って 100% にしない."""
        rows = [self._row(False, "no-signal") for _ in range(60)]
        rows += [self._row(False, gaps=["payload:comment_polish.skip_reason"]) for _ in range(2)]
        for row in rows:
            del row["comment_polish"]["gate_schema"]
        self._events(rows)
        self.assertNotIn("payload:comment_polish.skip_reason",
                         self.signals(self.run_script(RETRO, env=self._env()).stdout))

    def test_runs_with_the_version_marker_but_no_reason_stay_in_the_denominator(self):
        """`gate_schema` のある回は、`skip_reason` のキーが無くても分母に数える."""
        rows = [self._row(True) for _ in range(200)]
        for row in rows:
            del row["comment_polish"]["skip_reason"]
        rows += [self._row(False, gaps=["payload:comment_polish.skip_reason"]) for _ in range(6)]
        self._events(rows)
        self.assertNotIn("payload:comment_polish.skip_reason",
                         self.signals(self.run_script(RETRO, env=self._env()).stdout))

    def test_old_runs_with_a_reason_outside_the_contract_do_not_dilute_the_rate(self):
        """契約外の理由を書いた旧版の回（#717）は、この gap が立ちようがないので分母に入れない."""
        old = [self._row(False, "rereview") for _ in range(60)]
        for row in old:
            del row["comment_polish"]["gate_schema"]
        new = [self._row(False, "no-signal") for _ in range(8)]
        new += [self._row(False, gaps=["payload:comment_polish.skip_reason"]) for _ in range(4)]
        self._events(old + new)
        self.assertIn("payload:comment_polish.skip_reason",
                      self.signals(self.run_script(RETRO, env=self._env()).stdout))


class RetroStoreDropsTest(RetroFixture):
    """計測ストアの同期で語彙に無い値を落とした回を ⚠️ に出す（`sanitize_drops`）.

    計測ストアの sanitizer は allowlist で、publish が足したキー・観点名に語彙が追随しないと同期のたびに
    黙って落ちる（実測: #296 の `invocation.rereview` と #261 の `layer-responsibility` が 10 日前後）。
    件数は同期のログにしか出ず、launchd の同期では誰も見ていなかった。直近 30 日の回だけを見る。
    """

    def _write(self, rows: list[tuple[int, dict]]) -> None:
        now = datetime.now(timezone.utc)
        (self.root / ".claude").mkdir(exist_ok=True)
        (self.root / ".claude" / "events.jsonl").write_text("\n".join(
            json.dumps({"ts": (now - timedelta(days=d, minutes=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "plugin": "code-review:self-review", "event": "review:completed",
                        "payload": {"effort": "high", "measurement_gaps": [], **p}})
            for i, (d, p) in enumerate(rows)) + "\n", encoding="utf-8")

    def _run(self) -> tuple[str, dict]:
        r = self.run_script(RETRO, env=self._env())
        self.assertNotIn("Traceback", r.stderr, "retro が例外で死んでいる")
        return r.stdout, json.loads(self.run_script(RETRO, "--json", env=self._env()).stdout)

    def test_recent_drops_fire_with_counts(self):
        self._write([(1, {"sanitize_drops": {"keys": 1, "coverage": 2}}),
                     (2, {"sanitize_drops": {"values": 3}}),
                     (3, {})])
        out, j = self._run()
        self.assertIn("計測ストアの同期で語彙に無い値を落とした回が直近 30 日に 2 件（キー 1・欠けた観点 2・値 3）",
                      self.signals(out))
        self.assertEqual(j["store_drops"], {"runs": 2, "keys": 1, "coverage": 2, "values": 3})

    def test_old_zero_and_broken_marks_stay_silent(self):
        """30 日より前の回・件数 0・壊れた印は数えない（わざと other のままにした語で鳴り続けない）."""
        self._write([(45, {"sanitize_drops": {"keys": 1}}),
                     (1, {"sanitize_drops": {"keys": 0, "values": True}}),
                     (1, {"sanitize_drops": "keys"}),
                     (2, {})])
        out, j = self._run()
        self.assertNotIn("語彙に無い値を落とした", self.signals(out))
        self.assertEqual(j["store_drops"], {"runs": 0, "keys": 0, "coverage": 0, "values": 0})


if __name__ == "__main__":
    unittest.main()

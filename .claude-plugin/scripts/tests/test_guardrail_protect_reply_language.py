#!/usr/bin/env python3
"""guardrail-protect の reply-language-check（Stop hook / GitHub issue #420）の回帰テスト.

Stop の additionalContext は会話を継続させるので、暴発するとターンが終わらなくなる。
**黙る条件を厚く見る**（日本語の応答・コードやパスだけの英字・再開したターン・設定が無い／日本語でない）。

実行: python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from hook_harness import HookTestCase

EN = ("I opened the pull request as ready and turned on auto-merge, so it will merge once the "
      "checks pass on both operating systems. Nothing else is pending on your side right now.")
JA = "PR を ready で出し、auto-merge を有効にした。CI が両方の OS で緑になればマージされる。"


class ReplyLanguageCheckTest(HookTestCase):
    PLUGIN = "guardrail-protect"
    SCRIPT = "hooks/scripts/reply-language-check.sh"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        (self.home / ".claude").mkdir()

    def user_settings(self, data):
        (self.home / ".claude" / "settings.json").write_text(json.dumps(data), encoding="utf-8")

    def project_settings(self, name, data):
        d = self.isolated_project_dir() / ".claude"
        d.mkdir(exist_ok=True)
        (d / name).write_text(json.dumps(data), encoding="utf-8")

    def stop(self, message, **extra):
        payload = {"hook_event_name": "Stop", "stop_hook_active": False,
                   "last_assistant_message": message, **extra}
        return self.run_hook(payload, env_extra={"HOME": str(self.home), "CLAUDE_CONFIG_DIR": ""})

    def assertQuiet(self, res):
        """rc 0・注入なし・**stderr も空**（検出器が例外で落ちて黙った回を通さない）."""
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)
        self.assertEqual(res.stderr, "", res)

    # --- 知らせる ---
    def test_english_reply_with_japanese_setting_is_noticed(self):
        self.user_settings({"language": "japanese"})
        res = self.stop(EN)
        self.assertEqual(res.returncode, 0, res)
        self.assertFired(res, "reply-language-check")
        self.assertIn("japanese", res.context)
        self.assertEqual(json.loads(res.stdout)["hookSpecificOutput"]["hookEventName"], "Stop")

    def test_language_value_variants_are_recognized(self):
        for value in ("Japanese", "ja", "ja-JP", "日本語", " japanese "):
            with self.subTest(value=value):
                self.user_settings({"language": value})
                self.assertFired(self.stop(EN))

    def test_project_local_setting_wins_over_user_setting(self):
        self.user_settings({"language": "english"})
        self.project_settings("settings.local.json", {"language": "japanese"})
        self.assertFired(self.stop(EN))

    def test_project_local_setting_wins_over_project_setting(self):
        self.project_settings("settings.json", {"language": "english"})
        self.project_settings("settings.local.json", {"language": "japanese"})
        self.assertFired(self.stop(EN))
        self.project_settings("settings.json", {"language": "japanese"})
        self.project_settings("settings.local.json", {"language": "english"})
        self.assertQuiet(self.stop(EN))

    def test_user_setting_is_read_from_claude_config_dir(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        (Path(tmp.name) / "settings.json").write_text(json.dumps({"language": "japanese"}), encoding="utf-8")
        res = self.run_hook({"hook_event_name": "Stop", "stop_hook_active": False, "last_assistant_message": EN},
                            env_extra={"HOME": str(self.home), "CLAUDE_CONFIG_DIR": tmp.name})
        self.assertFired(res)

    def test_project_setting_is_read_when_user_has_none(self):
        self.project_settings("settings.json", {"language": "japanese"})
        self.assertFired(self.stop(EN))

    def test_english_with_code_blocks_is_still_noticed(self):
        self.user_settings({"language": "japanese"})
        self.assertFired(self.stop(EN + "\n\n```bash\ngit push -u origin feat/x\n```\n"))

    def test_english_with_japanese_quotes_and_links_is_noticed(self):
        """引用・リンクの文字に日本語が入っていても、地の文が英語なら知らせる."""
        self.user_settings({"language": "japanese"})
        cases = {
            "quote": "The layer rate now appears under 「層ごとの発火の割合をまとめた表」 in the report. " + EN,
            "double_corner": "I renamed 『通知の文面を見直す会話』 a moment ago. " + EN,
            "blockquote": "You wrote:\n\n> 通知の文面を直した。次はテストを足す。\n\n" + EN,
            "nested": "I renamed 「通知の「文面」を見直したときの会話」 a moment ago. " + EN,
            "ascii_quote": 'I renamed "通知の文面を見直す会話" a moment ago. ' + EN,
            "curly_quote": "You wrote “通知の文面を直した。” a moment ago. " + EN,
            "bracket_link": "See [[WIP] 通知の文面を見直した記録](https://example.com/docs/a) for the background. " + EN,
            "link": "I started [通知の文面を見直す会話](#local_0000) a moment ago. " + EN,
            "link_url": "See [通知の文面を見直した記録](https://example.com/docs/a) for the background. " + EN,
        }
        for rule, msg in cases.items():
            with self.subTest(rule=rule):
                self.assertFired(self.stop(msg))

    def test_english_with_a_little_bare_japanese_is_noticed(self):
        """引用符の無い日本語の語が少し混じっただけの英語の応答も知らせる."""
        self.user_settings({"language": "japanese"})
        self.assertFired(self.stop("The heading まとめ stays as it is. " + " ".join([EN] * 3)))

    def test_english_ending_a_line_with_colon_after_japanese_is_noticed(self):
        """英単語の多い行は、日本語の語とコロンで終わっていても日本語の行と数えない."""
        self.user_settings({"language": "japanese"})
        for line in ("The まとめ section now says:", "I renamed the heading to まとめ:"):
            with self.subTest(line=line):
                self.assertFired(self.stop(line + "\n" + " ".join([EN] * 3)))

    def test_english_under_japanese_heading_is_noticed(self):
        """見出しの名前だけが日本語の英語の応答も知らせる."""
        self.user_settings({"language": "japanese"})
        self.assertFired(self.stop("## まとめ\n\n" + " ".join([EN] * 4)))

    def test_japanese_line_weight_boundary(self):
        """日本語の字数が英単語の数の 2 倍なら日本語の行と数えず、1 字多ければ数える."""
        self.user_settings({"language": "japanese"})
        rest = "\n" + " ".join(["word"] * 200)
        self.assertFired(self.stop("直す PR" + rest))
        self.assertQuiet(self.stop("直した PR" + rest))

    def test_english_table_is_noticed(self):
        """引用のほかにかなが 1 字も無ければ、表の中の英単語も数える."""
        self.user_settings({"language": "japanese"})
        rows = "\n".join("| The parser works again | It was fixed today |" for _ in range(8))
        for intro in ("Here is the result.", "Here is the result for 「通知の文面」."):
            with self.subTest(intro=intro):
                self.assertFired(self.stop(intro + "\n\n| item | note |\n|---|---|\n" + rows))

    def test_kana_weight_boundary(self):
        """かなの字数の 20 倍が英単語の数と同じなら黙り、1 語多ければ知らせる."""
        self.user_settings({"language": "japanese"})
        self.assertQuiet(self.stop("の " + " ".join(["word"] * 20)))
        self.assertFired(self.stop("の " + " ".join(["word"] * 21)))

    # --- 黙る ---
    def test_japanese_reply_is_quiet(self):
        self.user_settings({"language": "japanese"})
        self.assertQuiet(self.stop(JA))

    def test_japanese_reply_with_many_identifiers_is_quiet(self):
        """識別子・英語のツール名がどれだけ多くても、日本語の文が 1 つあれば日本語の応答として扱う."""
        self.user_settings({"language": "japanese"})
        msg = ("validate_plugin_quality machine layer run tests mutation nightly report state "
               "receipt log publish guard branch drift record zsh trap gh read guard を回した。")
        self.assertQuiet(self.stop(msg))
        self.assertQuiet(self.stop(" ".join(["word"] * 200) + " を回した。"))

    def test_japanese_reply_with_table_and_quotes_is_quiet(self):
        """表・識別子・引用・リンクが多く、英単語がかなより多い日本語の応答では鳴らさない."""
        self.user_settings({"language": "japanese"})
        rows = "\n".join(f"| plugin alpha beta {n} | updated | latest version |" for n in range(8))
        cases = {
            "table": "更新した\n\n| name | status | note |\n|---|---|---|\n" + rows,
            "quotes": "「更新の結果」と「次にやること」を直した。" + " ".join(["skill name"] * 15),
            "links": "[通知の文面](#local_0000) と [設計の記録](#local_0001) を見た。" + " ".join(["skill name"] * 15),
        }
        for form, msg in cases.items():
            with self.subTest(form=form):
                self.assertQuiet(self.stop(msg))

    def test_short_japanese_sentence_with_long_english_is_quiet(self):
        """短い日本語の行に、英文の引用・一覧・除けない形のコードが続く応答では鳴らさない."""
        self.user_settings({"language": "japanese"})
        words = " ".join(["word"] * 200)
        items = "\n".join("- fix the broken parser in the module" for _ in range(24))
        links = "\n".join(f"- [設定の読み込みを直す](https://example.com/{n}) merged after review" for n in range(8))
        cases = {
            "blockquote": "英語の返信の案です。\n\n> " + words,
            "blockquote_after_noun": "返信の案\n\n> " + words,
            "list": "マージした。\n" + items,
            "links": "2 件です。\n" + links,
            "colon": "マージしたもの:\n" + items,
            "wide_colon": "**マージしたもの：**\n" + items,
            "question": "the draft reply text for you でよいですか？\n" + items,
            "exclamation": "the draft reply text for you を直した！\n" + items,
            "half_width": "直した!\n" + items,
            "no_period": "PR を出した\n" + items,
            "reference": "直した（#420）\n" + items,
            "label": "残りの PR:\n" + items,
            "kanji_only": "修正完了。\n" + links,
            "two_quotes": '"foo" を直した。残りは "bar"\n' + items,
            "tilde_fence": "直した。\n~~~\n" + words + "\n~~~",
            "open_fence": "直した。\n```\n" + words,
            "indented": "直した。\n\n    " + words,
            "compact_table": "更新した。\n" + "\n".join(["|src/a updated to the latest version|"] * 20),
        }
        for form, msg in cases.items():
            with self.subTest(form=form):
                self.assertQuiet(self.stop(msg))

    def test_japanese_inside_table_still_counts(self):
        """表の中のかなも、日本語の応答の根拠として数える."""
        self.user_settings({"language": "japanese"})
        self.assertQuiet(self.stop("| 名前 | 更新しました |\n|---|---|\n\n" + " ".join(["word"] * 20)))

    def test_reply_in_katakana_only_is_quiet(self):
        self.user_settings({"language": "japanese"})
        msg = "プルリクエスト " + " ".join(["merge"] * 20)
        self.assertQuiet(self.stop(msg))

    def test_reentered_turn_is_quiet(self):
        """Stop hook の注入で再開したターンでは、英語のままでも 2 回目を注入しない（ループ防止）."""
        self.user_settings({"language": "japanese"})
        self.assertQuiet(self.stop(EN, stop_hook_active=True))

    def test_short_english_is_quiet(self):
        """英単語が閾値（15 語）に届かない短い応答（`Done.` など）は判定しない."""
        self.user_settings({"language": "japanese"})
        self.assertQuiet(self.stop("Done. All checks passed on the branch."))

    def test_fourteen_words_is_quiet_and_fifteen_fires(self):
        """閾値の境目（14 語は黙る・15 語は知らせる）."""
        self.user_settings({"language": "japanese"})
        self.assertQuiet(self.stop(" ".join(["word"] * 14)))
        self.assertFired(self.stop(" ".join(["word"] * 15)))

    def test_short_english_around_japanese_quote_is_quiet(self):
        """日本語の語が混じっていても、英単語が閾値に届かない短い応答は判定しない."""
        self.user_settings({"language": "japanese"})
        self.assertQuiet(self.stop("Renamed 「通知の文面」 as planned."))

    def test_one_letter_words_are_not_counted(self):
        self.user_settings({"language": "japanese"})
        self.assertQuiet(self.stop(" ".join(["a"] * 30)))

    def test_code_paths_and_urls_only_are_quiet(self):
        """英字がコード・URL・パス・ファイル名にしか無ければ判定しない."""
        self.user_settings({"language": "japanese"})
        msg = ("```python\nfor item in items:\n    print(item.name, item.value, item.kind)\n"
               "    return result if result else None\n```\n"
               "`git log --oneline origin/main..HEAD --format=%h` "
               "https://github.com/example/repo/pull/1 guardrail-protect/hooks/scripts/a.sh "
               "README.md CHANGELOG.md hooks.json")
        self.assertQuiet(self.stop(msg))

    def test_each_exclusion_rule_alone_keeps_quiet(self):
        """除外規則ごとに、その規則でしか外れない英単語を閾値より多く置く（1 つ外すと鳴る）."""
        self.user_settings({"language": "japanese"})
        words = " ".join(["word"] * 20)
        cases = {
            "fence": "```\n" + words + "\n```",
            "inline": "`" + words + "`",
            "path": " ".join(["alpha/beta"] * 20),
            "filename": " ".join(["name.py"] * 20),
        }
        for rule, msg in cases.items():
            with self.subTest(rule=rule):
                self.assertQuiet(self.stop(msg))

    def test_japanese_glued_to_paths_and_urls_is_quiet(self):
        """日本語は空白で区切らないので、パスや URL に続くかなを除外で消さない."""
        self.user_settings({"language": "japanese"})
        for head in ("修正はsrc/a.tsに入れた。", "詳細はhttps://github.com/example/repo/pull/1を参照。",
                     "結果: 3/3通過。PR/CIともに緑。", "README.mdに追記した。"):
            with self.subTest(head=head):
                self.assertQuiet(self.stop(head + "\n\n" + EN))

    def test_api_error_message_is_quiet(self):
        """CC が出したエラー文は応答の言語ではない（m1 の測定で唯一の偽陽性だった形）."""
        self.user_settings({"language": "japanese"})
        self.assertQuiet(self.stop("API Error: Your computer went to sleep mid-response. "
                                   "The response above may be incomplete and you can retry the "
                                   "request at any time from here."))

    def test_no_language_setting_is_quiet(self):
        self.assertQuiet(self.stop(EN))

    def test_other_language_setting_is_quiet(self):
        for value in ("english", "French", "", 1):
            with self.subTest(value=value):
                self.user_settings({"language": value})
                self.assertQuiet(self.stop(EN))

    def test_project_setting_wins_even_if_not_japanese(self):
        """プロジェクトの設定が日本語以外なら、ユーザーの設定が日本語でもそちらを使う（優先順）."""
        self.user_settings({"language": "japanese"})
        self.project_settings("settings.json", {"language": "english"})
        self.assertQuiet(self.stop(EN))

    def test_broken_settings_file_is_skipped(self):
        self.project_settings("settings.json", {"language": "english"})
        (self.isolated_project_dir() / ".claude" / "settings.json").write_text("{broken", encoding="utf-8")
        self.user_settings({"language": "japanese"})
        self.assertFired(self.stop(EN))

    def test_missing_or_non_string_message_is_quiet(self):
        self.user_settings({"language": "japanese"})
        for extra in ({}, {"last_assistant_message": None}, {"last_assistant_message": 42}):
            with self.subTest(extra=extra):
                payload = {"hook_event_name": "Stop", "stop_hook_active": False}
                payload.update(extra)
                res = self.run_hook(payload, env_extra={"HOME": str(self.home), "CLAUDE_CONFIG_DIR": ""})
                self.assertQuiet(res)

    def test_broken_json_input_is_quiet(self):
        self.user_settings({"language": "japanese"})
        res = self.run_hook(raw="{not json", env_extra={"HOME": str(self.home), "CLAUDE_CONFIG_DIR": ""})
        self.assertQuiet(res)

    def test_without_python3_passes_with_notice(self):
        """python3 が無ければ通す（fail-open）。黙って通さず Unexpected を stderr に出す."""
        self.user_settings({"language": "japanese"})
        res = self.run_hook({"stop_hook_active": False, "last_assistant_message": EN},
                            env_extra={"HOME": str(self.home), "PATH": self.path_with_only()})
        self.assertEqual(res.returncode, 0, res)
        self.assertSilent(res)
        self.assertIn("Unexpected", res.stderr)
        self.assertIn("python3 not installed", res.stderr)


if __name__ == "__main__":
    unittest.main()

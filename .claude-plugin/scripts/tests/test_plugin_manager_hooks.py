#!/usr/bin/env python3
"""plugin-manager の stale-skill hook（GitHub issue #416）.

読んだ skill の版を記録し、新しい版が入ったら読み直すよう知らせる。UserPromptSubmit で毎回走り、
PostToolUse(Read) はプラグインのファイルを読むたびに走るので、**黙る条件**を厚く見る。
"""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from hook_harness import HookTestCase

MP = "mp"
SID = "sess-1"
# stale_skill.py が stderr へ出す行の頭（例外を握りつぶしたとき・stdin が JSON でないとき）
PY_ERROR = "[plugin-manager:stale-skill] "
# subagent・in-process teammate の hook の stdin に付く（session_id は main と同じ）
SUB = {"agent_id": "a1b2", "agent_type": "Explore"}


class StaleSkillTest(HookTestCase):
    PLUGIN = "plugin-manager"
    SCRIPT = "hooks/scripts/stale-skill.sh"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        # CLAUDE_CONFIG_DIR は harness が継承を消さないので、必ず明示する（開発機の実 dir に書かない）
        self.cfg = self.home / ".claude"
        self.cache = self.cfg / "plugins" / "cache" / MP

    # --- fixture ---

    def env(self) -> dict:
        return {"HOME": str(self.home), "CLAUDE_CONFIG_DIR": str(self.cfg)}

    def version_dir(self, plugin: str, ver: str, skills=("s",), changelog=None) -> Path:
        d = self.cache / plugin / ver
        for s in skills:
            (d / "skills" / s).mkdir(parents=True, exist_ok=True)
            (d / "skills" / s / "SKILL.md").write_text(f"# {s} {ver}\n")
        d.mkdir(parents=True, exist_ok=True)
        if changelog is not None:
            (d / "CHANGELOG.md").write_text(changelog)
        return d

    def install(self, plugins: dict):
        """plugins: {"<p>": "<ver>" | [entry, ...]}."""
        out = {}
        for p, v in plugins.items():
            if isinstance(v, list):
                out[f"{p}@{MP}"] = v
            else:
                out[f"{p}@{MP}"] = [{"scope": "user", "installPath": str(self.cache / p / v), "version": v}]
        path = self.cfg / "plugins" / "installed_plugins.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"version": 2, "plugins": out}))

    def state_file(self, sid: str = SID) -> Path:
        return self.cfg / "plugin-manager" / "sessions" / f"{sid}.json"

    def read(self, path, sid=SID, response="x", extra=None):
        return self.run_hook({"session_id": sid, "hook_event_name": "PostToolUse", "tool_name": "Read",
                              "tool_input": {"file_path": str(path)}, "tool_response": response, **(extra or {})},
                             env_extra=self.env(), args=("record",))

    def skill(self, name, sid=SID):
        return self.run_hook({"session_id": sid, "hook_event_name": "PostToolUse", "tool_name": "Skill",
                              "tool_input": {"skill": name}, "tool_response": "ok"},
                             env_extra=self.env(), args=("record",))

    def prompt(self, sid=SID, text="hi"):
        return self.run_hook({"session_id": sid, "hook_event_name": "UserPromptSubmit", "prompt": text},
                             env_extra=self.env(), args=("prompt",))

    def compact(self, sid=SID):
        """compaction の後の SessionStart(compact)。PostCompact には登録しない（GitHub issue #543）."""
        return self.session_start("compact", sid=sid)

    def session_start(self, source, sid=SID):
        return self.run_hook({"session_id": sid, "hook_event_name": "SessionStart", "source": source},
                             env_extra=self.env(), args=("session-start",))

    def stale_setup(self, changelog=None):
        """旧版 1.0.0 の SKILL.md を読んだあと、1.1.0 に更新された状態."""
        old = self.version_dir("p", "1.0.0")
        self.version_dir("p", "1.1.0", changelog=changelog)
        self.install({"p": "1.0.0"})
        self.assertSilent(self.read(old / "skills" / "s" / "SKILL.md"))
        self.install({"p": "1.1.0"})

    def stub_path(self, name: str, *real: str) -> tuple[str, Path]:
        """呼ばれたら印のファイルを作るだけの name を先頭に置き、real を本物で引ける PATH.

        stub は path_with_only の dir（本物への symlink が並ぶ）に書かない。同名の symlink があると
        write_text がたどって本物を上書きする
        """
        stub_dir = tempfile.TemporaryDirectory()
        self.addCleanup(stub_dir.cleanup)
        marker = self.home / f"{name}-called"
        stub = Path(stub_dir.name) / name
        stub.write_text(f"#!/bin/bash\n: > '{marker}'\n")
        stub.chmod(0o755)
        return f"{stub_dir.name}:{self.path_with_only(*real)}", marker

    def python_stub_path(self) -> tuple[str, Path]:
        return self.stub_path("python3", "find")

    def assertQuiet(self, res, msg=""):
        """黙ったうえで、ERR trap にも python の例外にも落ちていない.

        rc は正常系も trap も 0 なので stderr で見分ける。python の except は `[plugin-manager:stale-skill] `
        で始まる行を出す（bash の safe_hook_error は `[plugin-manager:stale-skill:<分類>]`。Unexpected だけは
        同じ頭の行も出すが、先の `Unexpected` の assert が捕まえる）。
        早期 return を外しても、後段で例外になって結局黙るので、stdout だけでは区別がつかない
        """
        self.assertSilent(res, msg)
        self.assertEqual(res.returncode, 0)
        self.assertNotIn("Unexpected", res.stderr)
        self.assertNotIn(PY_ERROR, res.stderr)

    # --- 発火する ---

    def test_notifies_after_update(self):
        self.stale_setup(changelog="# Changelog\n\n## [1.1.0] - 2026-11-08\n\n## [1.0.0] - 2026-11-01\n")
        out = self.prompt().stdout
        self.assertIn("p: 1.0.0 → 1.1.0", out)
        self.assertIn(str(self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md"), out)
        self.assertIn("p:s", out)
        self.assertIn("## [1.1.0] - 2026-11-08", out)
        self.assertNotIn("## [1.0.0]", out)
        # 常設のセッションが自分で追従するための案内
        self.assertIn("利用者に確かめずに先に済ませて", out)

    def test_skill_tool_records_installed_version(self):
        self.version_dir("p", "1.0.0")
        self.version_dir("p", "1.1.0")
        self.install({"p": "1.0.0"})
        self.assertSilent(self.skill("p:s"))
        self.install({"p": "1.1.0"})
        out = self.prompt().stdout
        self.assertIn("p: 1.0.0 → 1.1.0", out)
        # skill 単位で記録していれば skill を名指しで知らせる（プラグイン単位の案内に落ちない）
        self.assertIn("p:s →", out)

    def test_skill_does_not_overwrite_read_record(self):
        """Skill の時点の installed は新版でも、Read で記録した旧版を残す（通知漏れを防ぐ）."""
        self.stale_setup()
        self.assertSilent(self.skill("p:s"))
        out = self.prompt().stdout
        self.assertIn("p: 1.0.0 → 1.1.0", out)
        # skill 単位の旧版も残る（新版で上書きすると skill の名指しが消え、プラグイン単位の案内に落ちる）
        self.assertIn("p:s →", out)

    def test_notifies_only_once_per_version(self):
        self.stale_setup()
        self.assertTrue(self.prompt().stdout.strip())
        self.assertQuiet(self.prompt())

    def test_notifies_again_for_next_version(self):
        self.stale_setup()
        self.prompt()
        self.version_dir("p", "1.2.0")
        self.install({"p": "1.2.0"})
        self.assertIn("1.0.0 → 1.2.0", self.prompt().stdout)

    def test_compact_rearms(self):
        """compaction の後はもう一度出し、次の発言では重ねない."""
        self.stale_setup()
        self.prompt()
        self.assertIn("1.0.0 → 1.1.0", self.compact().stdout)
        self.assertQuiet(self.prompt())

    def test_every_compaction_rearms(self):
        """続けて compaction しても毎回出す（compaction のたびに前の通知は context から消える）."""
        self.stale_setup()
        self.prompt()
        self.assertIn("1.0.0 → 1.1.0", self.compact().stdout)
        self.assertIn("1.0.0 → 1.1.0", self.compact().stdout)

    def test_compact_mode_is_gone(self):
        """PostCompact 用の compact モードは外した。古い引数では何もしない（GitHub issue #543）."""
        self.stale_setup()
        self.prompt()
        before = self.state_file().read_text()
        self.assertQuiet(self.run_hook({"session_id": SID, "hook_event_name": "PostCompact"},
                                       env_extra=self.env(), args=("compact",)))
        self.assertEqual(self.state_file().read_text(), before)

    def sub_compaction(self, sid=SID):
        return self.run_hook({"session_id": sid, "hook_event_name": "SessionStart", "source": "compact",
                              "agent_id": "a1b2", "agent_type": "Explore"},
                             env_extra=self.env(), args=("session-start",))

    def test_subagent_compaction_is_silent_and_keeps_main_notice(self):
        """sub の compaction（session_id は main と同じ）では黙り、main の状態にも触らない（GitHub issue #486）."""
        self.stale_setup()
        self.prompt()
        before = self.state_file().read_text()
        self.assertQuiet(self.sub_compaction())
        self.assertEqual(self.state_file().read_text(), before)
        self.assertIn("1.0.0 → 1.1.0", self.compact().stdout, "main の compaction では今までどおり出す")

    def test_subagent_session_start_does_not_sweep(self):
        """sub の SessionStart で古い状態ファイルの掃除を走らせない."""
        self.stale_setup()
        old = self.state_file("old-sess")
        old.write_text("{}")
        os.utime(old, (0, 0))
        self.assertQuiet(self.sub_compaction())
        self.assertTrue(old.exists())
        self.session_start("startup")
        self.assertFalse(old.exists(), "main の SessionStart では消す（前提の確認）")

    def test_session_start_resume_notifies_pending(self):
        self.stale_setup()
        self.assertIn("1.0.0 → 1.1.0", self.session_start("resume").stdout)

    def test_session_start_resume_does_not_rearm(self):
        self.stale_setup()
        self.prompt()
        self.assertQuiet(self.session_start("resume"))

    def test_reading_new_version_stops_notice(self):
        self.stale_setup()
        self.read(self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md")
        self.assertQuiet(self.prompt())
        self.assertQuiet(self.compact())

    def test_changelog_limited_to_five(self):
        heads = "".join(f"## [1.{i}.0]\n" for i in range(9, 0, -1)) + "## [Unreleased]\n## [1.0.0]\n"
        old = self.version_dir("p", "1.0.0")
        self.version_dir("p", "1.9.0", changelog="## [Unreleased]\n" + heads)
        self.install({"p": "1.0.0"})
        self.read(old / "skills" / "s" / "SKILL.md")
        self.install({"p": "1.9.0"})
        out = self.prompt().stdout
        self.assertIn("## [1.9.0]", out)
        self.assertIn("## [1.5.0]", out)
        self.assertNotIn("## [1.4.0]", out)
        self.assertNotIn("Unreleased", out)

    def test_record_writes_state_shape(self):
        old = self.version_dir("p", "1.0.0")
        self.install({"p": "1.0.0"})
        res = self.read(old / "skills" / "s" / "SKILL.md")
        self.assertQuiet(res)
        st = json.loads(self.state_file().read_text())
        self.assertEqual(st["schema_version"], 1)
        self.assertEqual(st["session_id"], SID)
        self.assertEqual(st["plugins"][f"p@{MP}"], {"version": "1.0.0", "skills": {"s": "1.0.0"}})

    def test_large_read_response_is_recorded(self):
        """tool_response が大きくても前段で取りこぼさない（pipefail × SIGPIPE の回帰）."""
        old = self.version_dir("p", "1.0.0")
        self.install({"p": "1.0.0"})
        self.read(old / "skills" / "s" / "SKILL.md", response="y" * 1_000_000)
        self.assertTrue(self.state_file().exists())

    def test_session_id_in_prompt_text_does_not_hide_notice(self):
        """発言の本文の session_id の字面は、payload の JSON で `\\"` にエスケープされて候補にならない.

        候補が複数になる経路は test_nested_session_id_before_own_does_not_hide_notice が通す
        """
        self.stale_setup()
        res = self.prompt(text='{"session_id":"other"} \\"session_id\\":"other" を見て')
        self.assertIn("1.0.0 → 1.1.0", res.stdout)

    def test_nested_session_id_before_own_does_not_hide_notice(self):
        """payload の入れ子に session_id のキーが自分より先にあっても、出現をすべて候補にして通知する（GitHub issue #465）.

        "other" の状態ファイルは置かない。置くと、最初の 1 件だけを候補にする作りでも前段を通ってしまう
        """
        self.stale_setup()
        res = self.run_hook({"extra": {"session_id": "other"}, "session_id": SID,
                             "hook_event_name": "UserPromptSubmit", "prompt": "hi"},
                            env_extra=self.env(), args=("prompt",))
        self.assertIn("1.0.0 → 1.1.0", res.stdout)

    def test_nested_session_id_without_own_record_is_silent(self):
        """入れ子の session_id にだけ状態ファイルがあっても、自分の記録が無ければ黙る（python が payload の session_id で決める）."""
        self.stale_setup()
        moved = self.state_file("other")
        self.state_file().rename(moved)
        res = self.run_hook({"extra": {"session_id": "other"}, "session_id": "sess-2",
                             "hook_event_name": "UserPromptSubmit", "prompt": "hi"},
                            env_extra=self.env(), args=("prompt",))
        self.assertQuiet(res)

    def test_multiple_skills_listed(self):
        old = self.version_dir("p", "1.0.0", skills=("a", "b"))
        self.version_dir("p", "1.1.0", skills=("a", "b"))
        self.install({"p": "1.0.0"})
        self.read(old / "skills" / "a" / "SKILL.md")
        self.read(old / "skills" / "b" / "SKILL.md")
        self.install({"p": "1.1.0"})
        out = self.prompt().stdout
        self.assertIn("p:a", out)
        self.assertIn("p:b", out)

    def test_non_skill_file_read_compares_plugin_version(self):
        old = self.version_dir("p", "1.0.0")
        (old / "references").mkdir()
        (old / "references" / "x.md").write_text("x")
        self.version_dir("p", "1.1.0")
        self.install({"p": "1.0.0"})
        self.read(old / "references" / "x.md")
        self.install({"p": "1.1.0"})
        self.assertIn("p: 1.0.0 → 1.1.0", self.prompt().stdout)

    def test_resume_after_two_weeks_keeps_own_record(self):
        """14 日ぶりの resume でも、掃除より先に自分の記録を外して通知する."""
        self.stale_setup()
        past = time.time() - 20 * 86400
        os.utime(self.state_file(), (past, past))
        self.assertIn("1.0.0 → 1.1.0", self.session_start("resume").stdout)
        self.assertTrue(self.state_file().exists())

    def test_changelog_reaches_oldest_of_several_old_versions(self):
        """skill ごとに読んだ版が違うときは、一番古い旧版からの見出しを出す."""
        a = self.version_dir("p", "1.0.0", skills=("a",))
        b = self.version_dir("p", "1.1.0", skills=("b",))
        self.version_dir("p", "1.2.0", skills=("a", "b"),
                         changelog="## [1.2.0]\n## [1.1.0]\n## [1.0.0]\n## [0.9.0]\n")
        self.install({"p": "1.0.0"})
        self.read(a / "skills" / "a" / "SKILL.md")
        self.install({"p": "1.1.0"})
        self.read(b / "skills" / "b" / "SKILL.md")
        self.install({"p": "1.2.0"})
        out = self.prompt().stdout
        self.assertIn("1.0.0, 1.1.0 → 1.2.0", out)
        self.assertIn("## [1.2.0]", out)
        self.assertIn("## [1.1.0]", out)
        self.assertNotIn("## [1.0.0]", out)
        self.assertNotIn("## [0.9.0]", out)

    def test_broken_plugin_record_is_rebuilt(self):
        """記録の値の型が崩れていても、捨てて記録し直す（以後ずっと止まらない）."""
        old = self.version_dir("p", "1.0.0")
        self.version_dir("p", "1.1.0")
        self.install({"p": "1.0.0"})
        self.state_file().parent.mkdir(parents=True)
        self.state_file().write_text(json.dumps({"schema_version": 1, "session_id": SID,
                                                 "plugins": {f"p@{MP}": "x", f"q@{MP}": {"skills": []}},
                                                 "notified": {}}))
        res = self.read(old / "skills" / "s" / "SKILL.md")
        self.assertQuiet(res)
        self.assertEqual(res.stderr.strip(), "")
        self.install({"p": "1.1.0"})
        self.assertIn("p: 1.0.0 → 1.1.0", self.prompt().stdout)

    def test_broken_skill_values_do_not_stop_notices(self):
        """skills の値の型が崩れた記録は捨て、他のプラグインの通知は止めない."""
        self.stale_setup()
        st = json.loads(self.state_file().read_text())
        st["plugins"][f"p@{MP}"]["skills"].update({"a": ["x"], "b": 1})
        self.state_file().write_text(json.dumps(st))
        res = self.prompt()
        self.assertIn("p: 1.0.0 → 1.1.0", res.stdout)
        self.assertEqual(res.stderr.strip(), "")

    def test_broken_candidates_are_dropped(self):
        """決めきれない候補（version_candidates / skill_candidates）の型が崩れていれば、崩れた値だけ捨てて読む."""
        self.version_dir("p", "1.0.0")
        self.version_dir("p", "1.1.0")
        self.version_dir("r", "1.1.0")
        self.install({"p": "1.1.0", "r": "1.1.0"})
        self.state_file().parent.mkdir(parents=True)
        self.state_file().write_text(json.dumps({"schema_version": 1, "session_id": SID, "notified": {}, "plugins": {
            f"p@{MP}": {"skill_candidates": {"s": [1, "1.0.0"], "t": "x"}},
            f"q@{MP}": {"skill_candidates": ["1.0.0"]},
            f"r@{MP}": {"version_candidates": "1.0.0"}}}))
        res = self.prompt()
        self.assertIn("p: 1.0.0 → 1.1.0", res.stdout)
        self.assertIn("p:s →", res.stdout)
        self.assertNotIn("r:", res.stdout)
        self.assertEqual(res.stderr.strip(), "")

    def test_other_schema_version_is_not_read(self):
        self.stale_setup()
        st = json.loads(self.state_file().read_text())
        st["schema_version"] = 2
        self.state_file().write_text(json.dumps(st))
        self.assertQuiet(self.prompt())

    def test_parallel_reads_are_all_recorded(self):
        """同じターンの並列の Read で、状態ファイルの更新が片方消えない."""
        from concurrent.futures import ThreadPoolExecutor
        names = [f"p{i}" for i in range(8)]
        paths = [self.version_dir(n, "1.0.0") / "skills" / "s" / "SKILL.md" for n in names]
        self.install({n: "1.0.0" for n in names})
        with ThreadPoolExecutor(max_workers=8) as ex:
            list(ex.map(self.read, paths))
        st = json.loads(self.state_file().read_text())
        self.assertEqual(sorted(st["plugins"]), sorted(f"{n}@{MP}" for n in names))

    def test_command_only_skill_does_not_block_plugin_notice(self):
        """SKILL.md の無い名前（command だけ）を Skill で呼んでも、Read した旧版の通知は止めない."""
        old = self.version_dir("p", "1.0.0")
        (old / "references").mkdir()
        (old / "references" / "x.md").write_text("x")
        self.version_dir("p", "1.1.0")
        self.install({"p": "1.0.0"})
        self.read(old / "references" / "x.md")
        self.skill("p:cmd-only")
        st = json.loads(self.state_file().read_text())
        self.assertNotIn("skills", st["plugins"][f"p@{MP}"])
        self.install({"p": "1.1.0"})
        self.assertIn("p: 1.0.0 → 1.1.0", self.prompt().stdout)

    def test_read_version_survives_later_skill_record(self):
        """旧版の references を Read した後、更新後に Skill を呼んでも、旧版の記録で知らせる."""
        old = self.version_dir("p", "1.0.0")
        (old / "references").mkdir()
        (old / "references" / "x.md").write_text("x")
        self.version_dir("p", "1.1.0")
        self.install({"p": "1.0.0"})
        self.read(old / "references" / "x.md")
        self.install({"p": "1.1.0"})
        self.skill("p:s")
        self.assertIn("p: 1.0.0 → 1.1.0", self.prompt().stdout)

    def test_changelog_omits_older_heading_when_old_version_missing(self):
        old = self.version_dir("p", "1.0.0")
        self.version_dir("p", "1.3.0", changelog="## [1.3.0]\n## [1.2.0]\n## [0.9.0]\n## [0.8.0]\n")
        self.install({"p": "1.0.0"})
        self.read(old / "skills" / "s" / "SKILL.md")
        self.install({"p": "1.3.0"})
        out = self.prompt().stdout
        self.assertIn("## [1.2.0]", out)
        self.assertNotIn("## [0.9.0]", out)

    # backport（1.9.6）を時系列の位置に挟み、見出しが semver の降順に並ばない CHANGELOG（GitHub issue #464）
    BACKPORT_CHANGELOG = "## [2.1.0]\n## [1.9.6]\n## [2.0.1]\n## [2.0.0]\n"

    def backport_prompt(self, old_ver: str) -> str:
        old = self.version_dir("p", old_ver)
        self.version_dir("p", "2.1.0", changelog=self.BACKPORT_CHANGELOG)
        self.install({"p": old_ver})
        self.read(old / "skills" / "s" / "SKILL.md")
        self.install({"p": "2.1.0"})
        return self.prompt().stdout

    def test_changelog_reaches_new_heading_below_older_backport(self):
        """旧版より古い見出し（backport）の下にある、旧版より新しい見出しも拾う."""
        out = self.backport_prompt("2.0.0")
        self.assertIn("## [2.1.0]", out)
        self.assertIn("## [2.0.1]", out)
        self.assertNotIn("## [1.9.6]", out)
        self.assertNotIn("## [2.0.0]", out)

    def test_changelog_reaches_new_heading_below_old_version_heading(self):
        """読んだ旧版（backport）の見出しの下にある、旧版より新しい見出しも拾う."""
        out = self.backport_prompt("1.9.6")
        self.assertIn("## [2.1.0]", out)
        self.assertIn("## [2.0.1]", out)
        self.assertIn("## [2.0.0]", out)
        self.assertNotIn("## [1.9.6]", out)

    # --- 黙る ---

    def test_silent_without_session_id(self):
        old = self.version_dir("p", "1.0.0")
        self.install({"p": "1.0.0"})
        res = self.run_hook({"tool_name": "Read", "tool_input": {"file_path": str(old / "skills/s/SKILL.md")}},
                            env_extra=self.env(), args=("record",))
        self.assertQuiet(res)
        self.assertFalse((self.cfg / "plugin-manager" / "sessions").exists())
        self.assertQuiet(self.run_hook({"prompt": "hi"}, env_extra=self.env(), args=("prompt",)))

    def test_traversal_session_id_writes_nothing(self):
        old = self.version_dir("p", "1.0.0")
        self.install({"p": "1.0.0"})
        self.assertQuiet(self.read(old / "skills" / "s" / "SKILL.md", sid="../x"))
        self.assertFalse((self.cfg / "plugin-manager").exists())

    def test_silent_without_installed_file(self):
        self.stale_setup()
        (self.cfg / "plugins" / "installed_plugins.json").unlink()
        self.assertQuiet(self.prompt())

    def test_silent_with_broken_installed_file(self):
        self.stale_setup()
        (self.cfg / "plugins" / "installed_plugins.json").write_text("{broken")
        self.assertQuiet(self.prompt())

    def test_silent_with_old_installed_format(self):
        """plugins の値が dict の形（version 1）は読まない."""
        self.stale_setup()
        (self.cfg / "plugins" / "installed_plugins.json").write_text(json.dumps({"plugins": {f"p@{MP}": {}}}))
        self.assertQuiet(self.prompt())

    def test_silent_without_state_file(self):
        self.version_dir("p", "1.1.0")
        self.install({"p": "1.1.0"})
        (self.cfg / "plugin-manager" / "sessions").mkdir(parents=True)
        self.assertQuiet(self.prompt())
        self.assertQuiet(self.compact())
        self.assertQuiet(self.session_start("resume"))

    def test_silent_without_sessions_dir(self):
        self.assertQuiet(self.prompt())

    def test_silent_for_other_session(self):
        self.stale_setup()
        self.assertQuiet(self.prompt(sid="sess-2"))

    def test_silent_when_version_unchanged(self):
        old = self.version_dir("p", "1.0.0")
        self.install({"p": "1.0.0"})
        self.read(old / "skills" / "s" / "SKILL.md")
        self.assertQuiet(self.prompt())
        self.assertQuiet(self.compact())

    def test_silent_after_uninstall(self):
        self.stale_setup()
        self.install({})
        self.assertQuiet(self.prompt())

    def test_silent_when_any_scope_matches(self):
        """複数 scope の entry のどれかが読んだ版なら、更新とみなさない."""
        old = self.version_dir("p", "1.0.0")
        self.version_dir("p", "1.1.0")
        self.install({"p": "1.0.0"})
        self.read(old / "skills" / "s" / "SKILL.md")
        self.install({"p": [
            {"scope": "user", "installPath": str(self.cache / "p" / "1.1.0"), "version": "1.1.0"},
            {"scope": "project", "installPath": str(old), "version": "1.0.0", "projectPath": "/x"},
        ]})
        self.assertQuiet(self.prompt())

    def test_read_outside_cache_is_not_recorded(self):
        self.install({})
        self.assertQuiet(self.read(self.home / "repo" / "p" / "skills" / "s" / "SKILL.md"))
        self.assertFalse(self.state_file().exists())

    def test_read_shallow_cache_path_is_not_recorded(self):
        self.assertQuiet(self.read(self.cfg / "plugins" / "cache" / MP / "x.json"))
        self.assertFalse(self.state_file().exists())

    def test_cache_path_only_in_response_is_not_recorded(self):
        res = self.read(self.home / "notes.md", response=f"see {self.cache}/p/1.0.0/skills/s/SKILL.md")
        self.assertQuiet(res)
        self.assertFalse(self.state_file().exists())

    def test_bash_with_cache_path_is_not_recorded(self):
        res = self.run_hook(self.bash_payload(f"cat {self.cache}/p/1.0.0/skills/s/SKILL.md", session_id=SID),
                            env_extra=self.env(), args=("record",))
        self.assertQuiet(res)
        self.assertFalse(self.state_file().exists())

    def test_skill_without_plugin_prefix_is_not_recorded(self):
        self.install({"p": "1.0.0"})
        self.assertQuiet(self.skill("simplify"))
        self.assertFalse(self.state_file().exists())

    def test_skill_of_unknown_plugin_is_not_recorded(self):
        self.install({"p": "1.0.0"})
        self.assertQuiet(self.skill("q:s"))
        self.assertFalse(self.state_file().exists())

    def test_skill_in_two_marketplaces_is_not_recorded(self):
        self.install({"p": "1.0.0"})
        path = self.cfg / "plugins" / "installed_plugins.json"
        data = json.loads(path.read_text())
        data["plugins"]["p@other"] = [{"scope": "user", "installPath": "/x", "version": "2.0.0"}]
        path.write_text(json.dumps(data))
        self.assertQuiet(self.skill("p:s"))
        self.assertFalse(self.state_file().exists())

    def test_silent_without_python3(self):
        old = self.version_dir("p", "1.0.0")
        res = self.run_hook({"session_id": SID, "tool_name": "Read",
                             "tool_input": {"file_path": str(old / "skills/s/SKILL.md")}},
                            env_extra={**self.env(), "PATH": self.path_with_only()}, args=("record",))
        self.assertQuiet(res)
        self.assertFalse(self.state_file().exists())

    def test_session_start_startup_and_clear_are_silent(self):
        self.stale_setup()
        self.assertQuiet(self.session_start("startup"))
        self.assertQuiet(self.session_start("clear"))
        # 黙った回は通知済みにしない（次の発言で出る）
        self.assertIn("1.0.0 → 1.1.0", self.prompt().stdout)

    def test_broken_stdin(self):
        for mode in ("record", "prompt", "session-start"):
            res = self.run_hook(raw="{not json", env_extra=self.env(), args=(mode,))
            self.assertQuiet(res, mode)

    def test_record_keeps_unpaired_surrogate(self):
        """payload の `\\ud800` は json.loads で対のないサロゲートになる。保存して同じ文字列に読み戻せる（#455）."""
        skill = "s\ud800"
        path = f"{self.cache}/p/1.0.0/skills/{skill}/SKILL.md"
        payload = {"session_id": SID, "hook_event_name": "PostToolUse", "tool_name": "Read",
                   "tool_input": {"file_path": path}, "tool_response": "x"}
        res = self.run_hook(raw=json.dumps(payload), env_extra=self.env(), args=("record",))
        self.assertQuiet(res)
        st = json.loads(self.state_file().read_text(encoding="utf-8"))
        self.assertEqual(st["plugins"][f"p@{MP}"], {"version": "1.0.0", "skills": {skill: "1.0.0"}})

    def test_broken_state_file(self):
        self.stale_setup()
        self.state_file().write_text("{broken")
        self.assertQuiet(self.prompt())

    def test_skill_removed_in_new_version(self):
        """新しい版で消えた skill の読み直し先は出さず、プラグイン単位で更新を知らせる."""
        old = self.version_dir("p", "1.0.0")
        self.version_dir("p", "1.1.0", skills=("other",))
        self.install({"p": "1.0.0"})
        self.read(old / "skills" / "s" / "SKILL.md")
        self.install({"p": "1.1.0"})
        out = self.prompt().stdout
        self.assertIn("p: 1.0.0 → 1.1.0", out)
        self.assertNotIn("skills/s/SKILL.md", out)

    def test_unknown_mode(self):
        self.assertQuiet(self.run_hook({"session_id": SID}, env_extra=self.env(), args=("bogus",)))
        self.assertQuiet(self.run_hook({"session_id": SID}, env_extra=self.env()))

    def test_prune_old_state_files_on_session_start(self):
        sessions = self.cfg / "plugin-manager" / "sessions"
        sessions.mkdir(parents=True)
        old, new = sessions / "old.json", sessions / "new.json"
        tmp = sessions / ".old.json.123.tmp"
        for f in (old, new, tmp):
            f.write_text("{}")
        past = time.time() - 20 * 86400
        os.utime(old, (past, past))
        os.utime(tmp, (past, past))
        self.prompt(sid="other")
        self.assertTrue(old.exists(), "prompt では消さない")
        self.session_start("startup", sid="other")
        self.assertFalse(old.exists())
        self.assertFalse(tmp.exists(), "書きかけの tmp も消す")
        self.assertTrue(new.exists())

    def test_prompt_refreshes_state_mtime(self):
        """Read の無い日が続く常設のセッションの記録を掃除で消さない."""
        self.stale_setup()
        past = time.time() - 20 * 86400
        os.utime(self.state_file(), (past, past))
        self.prompt()
        self.assertGreater(self.state_file().stat().st_mtime, past + 86400)

    # --- fork（GitHub issue #487） ---

    def transcript(self, *paths, extra_lines=()) -> Path:
        """親の会話で paths を Read した transcript（fork 先に写った形）."""
        tp = self.home / "fork.jsonl"
        lines = list(extra_lines)
        for p in paths:
            lines.append(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "text", "text": "読む"},
                {"type": "tool_use", "id": "t", "name": "Read", "input": {"file_path": str(p)}}]}}))
        tp.write_text("\n".join(lines) + "\n")
        return tp

    def fork_start(self, tp=None, sid="fork-1", source="fork"):
        payload = {"session_id": sid, "hook_event_name": "SessionStart", "source": source}
        if tp is not None:
            payload["transcript_path"] = str(tp)
        return self.run_hook(payload, env_extra=self.env(), args=("session-start",))

    def fork_prompt(self, tp, sid="fork-1"):
        return self.run_hook({"session_id": sid, "hook_event_name": "UserPromptSubmit", "prompt": "hi",
                              "transcript_path": str(tp)}, env_extra=self.env(), args=("prompt",))

    def fork_setup(self):
        old = self.version_dir("p", "1.0.0")
        self.version_dir("p", "1.1.0")
        self.install({"p": "1.1.0"})
        return old / "skills" / "s" / "SKILL.md"

    def test_fork_notifies_from_parent_transcript(self):
        """fork 先には状態ファイルが無い。transcript に写った親の Read の版で知らせる."""
        tp = self.transcript(self.fork_setup())
        out = self.fork_start(tp).stdout
        self.assertIn("p: 1.0.0 → 1.1.0", out)
        self.assertIn("p:s", out)
        self.assertNotIn("fork_pending", self.state_file("fork-1").read_text())

    def test_fork_waits_for_transcript(self):
        """SessionStart の時点で transcript が無ければ黙り、書かれた後の発言で知らせる."""
        old = self.fork_setup()
        tp = self.home / "fork.jsonl"
        self.assertQuiet(self.fork_start(tp))
        self.assertQuiet(self.fork_prompt(tp))
        self.transcript(old)
        self.assertIn("p: 1.0.0 → 1.1.0", self.fork_prompt(tp).stdout)
        self.assertQuiet(self.fork_prompt(tp))

    def test_fork_waits_without_transcript_path(self):
        old = self.fork_setup()
        self.assertQuiet(self.fork_start())
        self.assertIn("p: 1.0.0 → 1.1.0", self.fork_prompt(self.transcript(old)).stdout)

    def test_fork_last_read_wins(self):
        """親が旧版の後で新しい版を読み直していれば知らせない."""
        old = self.fork_setup()
        tp = self.transcript(old, self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md")
        self.assertQuiet(self.fork_start(tp))
        self.assertQuiet(self.fork_prompt(tp))

    def test_fork_own_read_beats_transcript(self):
        """fork した後に自分で新しい版を読んだ記録は、transcript の旧版より優先する."""
        old = self.fork_setup()
        tp = self.home / "fork.jsonl"
        self.assertQuiet(self.fork_start(tp))
        self.assertSilent(self.read(self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md", sid="fork-1"))
        self.transcript(old)
        self.assertQuiet(self.fork_prompt(tp))

    def test_fork_adopts_transcript_once(self):
        """取り込んだ後に transcript が旧版の Read に変わっても、もう一度は読まない."""
        new = self.fork_setup().parents[3] / "1.1.0" / "skills" / "s" / "SKILL.md"
        tp = self.transcript(new)
        self.assertQuiet(self.fork_start(tp))
        self.transcript(self.cache / "p" / "1.0.0" / "skills" / "s" / "SKILL.md")
        self.assertQuiet(self.fork_prompt(tp))

    def test_fork_ignores_lines_that_are_not_parent_reads(self):
        """Read 以外・assistant 以外・キャッシュ外・壊れた行は拾わず、例外にもしない."""
        old = self.fork_setup()
        tool_use = {"type": "tool_use", "id": "t", "name": "Read", "input": {"file_path": str(old)}}
        noise = [
            "{broken /plugins/cache/ \"tool_use\"",
            json.dumps(["/plugins/cache/", "tool_use"]),
            json.dumps({"type": "user", "message": {"content": [tool_use]}}),
            json.dumps({"type": "assistant", "message": "/plugins/cache/ tool_use"}),
            json.dumps({"type": "assistant", "message": {"content": "/plugins/cache/ \"tool_use\""}}),
            json.dumps({"type": "assistant", "message": {"content": [
                "/plugins/cache/", {"type": "tool_use", "name": "Skill", "input": {"skill": "p:s"},
                                    "note": "/plugins/cache/"},
                {"type": "tool_use", "name": "Edit", "input": {"file_path": str(old)}},
                {"type": "tool_use", "name": "Read", "input": {"file_path": "/tmp/plugins/cache/x"}},
                {"type": "tool_use", "name": "Read", "input": "/plugins/cache/mp/p/1.0.0/skills/s/SKILL.md"}]}}),
        ]
        tp = self.transcript(extra_lines=noise)
        self.assertQuiet(self.fork_start(tp))
        self.assertQuiet(self.fork_prompt(tp))
        self.assertFalse(self.state_file("fork-1").exists())

    def test_fork_without_parent_reads_removes_state(self):
        """CLI の fork では記録の無い状態ファイルを残さない（前段は状態ファイルがあれば python を起動する）."""
        self.fork_setup()
        tp = self.transcript(extra_lines=[json.dumps({"type": "user", "message": {"content": "hi"}})])
        self.assertQuiet(self.fork_start(tp))
        self.assertFalse(self.state_file("fork-1").exists())
        self.assertQuiet(self.fork_prompt(tp))

    # --- デスクトップアプリの fork（GitHub issue #517） ---
    # アプリが親の transcript を丸ごと写し（写した行の sessionId は親のまま）、CLI を --resume で起動する。
    # SessionStart の source は resume で、fork 先には状態ファイルが無い

    def copied(self, *paths, sid="fork-1", head_sid="parent-1", head_lines=None) -> Path:
        """親から写された fork 先の transcript（ファイル名は fork 先の id）."""
        if head_lines is None:
            head_lines = [json.dumps({"type": "queue-operation", "operation": "enqueue", "sessionId": head_sid})]
        src = self.transcript(*paths, extra_lines=head_lines)
        tp = self.home / f"{sid}.jsonl"
        src.rename(tp)
        return tp

    def test_desktop_fork_notifies_on_resume(self):
        tp = self.copied(self.fork_setup())
        out = self.fork_start(tp, source="resume").stdout
        self.assertIn("p: 1.0.0 → 1.1.0", out)
        self.assertIn("p:s", out)
        self.assertNotIn("fork_pending", self.state_file("fork-1").read_text())

    def test_desktop_fork_notifies_on_first_prompt(self):
        """SessionStart が届かなくても、最初の発言で取り込む（sessions dir がまだ無くてもよい）."""
        tp = self.copied(self.fork_setup())
        self.assertIn("p: 1.0.0 → 1.1.0", self.fork_prompt(tp).stdout)
        self.assertQuiet(self.fork_prompt(tp))

    def test_desktop_fork_skips_lines_without_session_id(self):
        head = [json.dumps({"type": "file-history-snapshot"}), "{broken",
                json.dumps({"type": "queue-operation", "sessionId": "parent-1"})]
        tp = self.copied(self.fork_setup(), head_lines=head)
        self.assertIn("p: 1.0.0 → 1.1.0", self.fork_prompt(tp).stdout)

    def test_desktop_fork_own_record_is_not_replaced(self):
        """状態ファイルが既にあれば（自分で読んだ）transcript を読み直さない.

        fork 先では別のプラグイン q だけを読む。読み直せば transcript の p の旧版で通知が出る
        """
        old = self.fork_setup()
        q = self.version_dir("q", "1.0.0")
        self.install({"p": "1.1.0", "q": "1.0.0"})
        tp = self.copied(old)
        self.assertSilent(self.read(q / "skills" / "s" / "SKILL.md", sid="fork-1"))
        self.assertQuiet(self.fork_prompt(tp))
        self.assertQuiet(self.fork_start(tp, source="resume"))

    def test_desktop_fork_session_id_on_fifth_line(self):
        """sessionId を見るのは先頭の 5 行まで（5 行目は含む。6 行目のテストと対）."""
        head = [json.dumps({"type": "summary"})] * 4 + [json.dumps({"type": "x", "sessionId": "parent-1"})]
        tp = self.copied(self.fork_setup(), head_lines=head)
        self.assertIn("p: 1.0.0 → 1.1.0", self.fork_prompt(tp).stdout)

    def test_own_transcript_with_other_record_is_silent(self):
        """前段を別のセッションの記録で通っても、python が transcript を自分のものと見分けて何もしない."""
        sessions = self.cfg / "plugin-manager" / "sessions"
        sessions.mkdir(parents=True)
        (sessions / "other.json").write_text("{}")
        tp = self.copied(self.fork_setup(), head_sid="fork-1")
        res = self.run_hook({"session_id": "fork-1", "hook_event_name": "UserPromptSubmit", "prompt": "hi",
                             "transcript_path": str(tp), "x": {"session_id": "other"}},
                            env_extra=self.env(), args=("prompt",))
        self.assertQuiet(res)
        self.assertEqual(sorted(p.name for p in sessions.iterdir()), ["other.json"])

    def test_copied_transcript_with_other_record_notifies(self):
        """入れ子の別の id で KEEP が埋まり前段が transcript を開かなくても、python が写された transcript を見分ける.

        上の test_own_transcript_with_other_record_is_silent の対（GitHub issue #542 で前段の見分けを KEEP が空の回に絞った）
        """
        sessions = self.cfg / "plugin-manager" / "sessions"
        sessions.mkdir(parents=True)
        (sessions / "other.json").write_text("{}")
        tp = self.copied(self.fork_setup())
        res = self.run_hook({"session_id": "fork-1", "hook_event_name": "UserPromptSubmit", "prompt": "hi",
                             "transcript_path": str(tp), "x": {"session_id": "other"}},
                            env_extra=self.env(), args=("prompt",))
        self.assertIn("p: 1.0.0 → 1.1.0", res.stdout)
        self.assertTrue(self.state_file("fork-1").exists())

    def test_own_transcript_is_silent(self):
        """先頭の行の sessionId が自分のもの（写されていない）なら、旧版の Read が残っていても取り込まない."""
        tp = self.copied(self.fork_setup(), head_sid="fork-1")
        self.assertQuiet(self.fork_prompt(tp))
        self.assertQuiet(self.fork_start(tp, source="resume"))
        self.assertFalse(self.state_file("fork-1").exists())

    def test_own_transcript_does_not_start_python(self):
        """前段で見分け、写されていない transcript では毎回の発言で python を起動しない."""
        path, marker = self.python_stub_path()
        env = {**self.env(), "PATH": path}
        old = self.fork_setup()
        payload = {"session_id": "fork-1", "hook_event_name": "UserPromptSubmit", "prompt": "hi"}
        own = self.copied(old, head_sid="fork-1")
        self.assertQuiet(self.run_hook({**payload, "transcript_path": str(own)}, env_extra=env, args=("prompt",)))
        self.assertFalse(marker.exists())
        # 写された transcript なら起動する（上の不在が stub の不発でないこと）
        tp = self.copied(old)
        self.run_hook({**payload, "transcript_path": str(tp)}, env_extra=env, args=("prompt",))
        self.assertTrue(marker.exists())

    def test_own_record_does_not_start_head(self):
        """状態ファイルがあれば transcript の先頭を読まない（どのみち python を起動する / GitHub issue #542）."""
        self.stale_setup()
        path, marker = self.stub_path("head", "find", "python3")
        tp = self.copied(sid=SID)
        env = {**self.env(), "PATH": path}
        payload = {"hook_event_name": "UserPromptSubmit", "prompt": "hi", "transcript_path": str(tp)}
        res = self.run_hook({**payload, "session_id": SID}, env_extra=env, args=("prompt",))
        self.assertIn("p: 1.0.0 → 1.1.0", res.stdout)
        self.assertFalse(marker.exists())
        # 状態ファイルの無いセッションでは開く（上の不在が stub の不発でないこと）
        self.assertQuiet(self.run_hook({**payload, "session_id": "sess-2"}, env_extra=env, args=("prompt",)))
        self.assertTrue(marker.exists())

    def test_own_record_session_start_does_not_start_head(self):
        self.stale_setup()
        self.prompt()
        path, marker = self.stub_path("head", "find", "python3")
        tp = self.copied(sid=SID)
        res = self.run_hook({"session_id": SID, "hook_event_name": "SessionStart", "source": "resume",
                             "transcript_path": str(tp)}, env_extra={**self.env(), "PATH": path}, args=("session-start",))
        self.assertQuiet(res)
        self.assertFalse(marker.exists())

    def test_subagent_session_start_does_not_start_head(self):
        """sub の SessionStart では transcript を開く前に黙る."""
        (self.cfg / "plugin-manager" / "sessions").mkdir(parents=True)
        path, marker = self.stub_path("head", "find", "python3")
        tp = self.copied(sid=SID)
        env = {**self.env(), "PATH": path}
        payload = {"session_id": SID, "hook_event_name": "SessionStart", "source": "compact",
                   "transcript_path": str(tp)}
        self.assertQuiet(self.run_hook({**payload, **SUB}, env_extra=env, args=("session-start",)))
        self.assertFalse(marker.exists())
        self.run_hook(payload, env_extra=env, args=("session-start",))
        self.assertTrue(marker.exists())

    def test_copied_check_does_not_start_basename(self):
        """写された transcript の見分けに basename を起動しない（ファイル名はパラメータ展開で取る）."""
        path, marker = self.stub_path("basename", "find", "python3")
        env = {**self.env(), "PATH": path}
        old = self.fork_setup()
        payload = {"session_id": "fork-1", "hook_event_name": "UserPromptSubmit", "prompt": "hi"}
        own = self.copied(old, head_sid="fork-1")
        self.assertQuiet(self.run_hook({**payload, "transcript_path": str(own)}, env_extra=env, args=("prompt",)))
        self.assertFalse(self.state_file("fork-1").exists())
        tp = self.copied(old)
        res = self.run_hook({**payload, "transcript_path": str(tp)}, env_extra=env, args=("prompt",))
        self.assertIn("p: 1.0.0 → 1.1.0", res.stdout)
        self.assertFalse(marker.exists())

    def test_copied_transcript_without_session_id_is_silent(self):
        tp = self.copied(self.fork_setup(), head_lines=[json.dumps({"type": "summary"})])
        self.assertQuiet(self.fork_prompt(tp))
        self.assertFalse(self.state_file("fork-1").exists())

    def test_copied_transcript_session_id_beyond_head_is_silent(self):
        """sessionId を見るのは先頭の 5 行まで."""
        head = [json.dumps({"type": "summary"})] * 5 + [json.dumps({"type": "x", "sessionId": "parent-1"})]
        tp = self.copied(self.fork_setup(), head_lines=head)
        self.assertQuiet(self.fork_prompt(tp))
        self.assertFalse(self.state_file("fork-1").exists())

    def sixth_line_copied(self) -> Path:
        head = [json.dumps({"type": "summary"})] * 5 + [json.dumps({"type": "x", "sessionId": "parent-1"})]
        return self.copied(self.fork_setup(), head_lines=head)

    def test_sixth_line_does_not_start_python(self):
        """前段は先頭の 5 行しか見ない（python 側の上限とは別に、前段の上限を確かめる）."""
        path, marker = self.python_stub_path()
        tp = self.sixth_line_copied()
        self.run_hook({"session_id": "fork-1", "hook_event_name": "UserPromptSubmit", "prompt": "hi",
                       "transcript_path": str(tp)}, env_extra={**self.env(), "PATH": path}, args=("prompt",))
        self.assertFalse(marker.exists())

    def test_sixth_line_is_not_copied_in_python(self):
        """前段を別のセッションの記録で通っても、python も先頭の 5 行しか見ない."""
        sessions = self.cfg / "plugin-manager" / "sessions"
        sessions.mkdir(parents=True)
        (sessions / "other.json").write_text("{}")
        tp = self.sixth_line_copied()
        self.assertQuiet(self.run_hook({"session_id": "fork-1", "hook_event_name": "UserPromptSubmit", "prompt": "hi",
                                        "transcript_path": str(tp), "x": {"session_id": "other"}},
                                       env_extra=self.env(), args=("prompt",)))
        self.assertEqual(sorted(p.name for p in sessions.iterdir()), ["other.json"])

    def test_copied_transcript_missing_is_silent(self):
        self.fork_setup()
        self.assertQuiet(self.fork_prompt(self.home / "fork-1.jsonl"))
        self.assertFalse(self.state_file("fork-1").exists())

    def test_copied_transcript_on_other_sources_is_silent(self):
        """startup / clear / compact の SessionStart では取り込まない."""
        tp = self.copied(self.fork_setup())
        for source in ("startup", "clear", "compact"):
            self.assertQuiet(self.fork_start(tp, source=source), source)
        self.assertFalse(self.state_file("fork-1").exists())

    def test_copied_transcript_without_parent_reads_is_read_once(self):
        """親の Read が無くても記録の無い状態ファイルを残し、次の発言で transcript を読み直さない."""
        old = self.fork_setup()
        tp = self.copied()
        self.assertQuiet(self.fork_prompt(tp))
        state = json.loads(self.state_file("fork-1").read_text())
        self.assertEqual(state["plugins"], {})
        self.assertNotIn("fork_pending", state)
        # 読み直せば旧版の Read で通知が出る
        self.copied(old)
        self.assertQuiet(self.fork_prompt(tp))
        self.assertQuiet(self.fork_start(tp, source="resume"))

    def skill_line(self, path, meta=True) -> str:
        entry = {"type": "user", "message": {"role": "user", "content": [
            {"type": "text", "text": f"Base directory for this skill: {path}\n\n# 手順"}]}}
        if meta:
            entry["isMeta"] = True
        return json.dumps(entry)

    def test_fork_notifies_from_parent_skill_injection(self):
        """親が Skill tool で使った skill は、注入された行のパスの版で知らせる."""
        old = self.fork_setup()
        tp = self.transcript(extra_lines=[self.skill_line(old.parent)])
        out = self.fork_start(tp).stdout
        self.assertIn("p: 1.0.0 → 1.1.0", out)
        self.assertIn("p:s", out)

    def test_fork_ignores_quoted_skill_line(self):
        """利用者の発言に同じ字面が引用されていても（isMeta でない行）拾わない."""
        old = self.fork_setup()
        tp = self.transcript(extra_lines=[self.skill_line(old.parent, meta=False),
                                          json.dumps({"type": "user", "isMeta": True, "message": {"content": [
                                              {"type": "text", "text": f"前置き Base directory for this skill: {old.parent}"}]}})])
        self.assertQuiet(self.fork_start(tp))
        self.assertFalse(self.state_file("fork-1").exists())

    def test_fork_skill_after_fork_does_not_hide_parent_read(self):
        """fork の後の Skill の記録（呼んだ時点の installed の版）は、transcript の旧版の Read より優先しない."""
        old = self.version_dir("p", "1.0.0")
        (old / "references").mkdir()
        (old / "references" / "r.md").write_text("r")
        self.version_dir("p", "1.1.0")
        self.install({"p": "1.1.0"})
        tp = self.home / "fork.jsonl"
        self.assertQuiet(self.fork_start(tp))
        self.assertSilent(self.skill("p:s", sid="fork-1"))
        self.transcript(old / "references" / "r.md")
        self.assertIn("p: 1.0.0 → 1.1.0", self.fork_prompt(tp).stdout)

    def test_fork_subagent_read_does_not_hide_parent_read(self):
        """fork の後の sub の Read（初めての記録）は、transcript の旧版の Read より優先しない（plugin 単位）."""
        old = self.version_dir("p", "1.0.0")
        (old / "references").mkdir()
        (old / "references" / "r.md").write_text("r")
        new = self.version_dir("p", "1.1.0")
        (new / "references").mkdir()
        (new / "references" / "r.md").write_text("r")
        self.install({"p": "1.1.0"})
        tp = self.home / "fork.jsonl"
        self.assertQuiet(self.fork_start(tp))
        self.assertQuiet(self.read(new / "references" / "r.md", sid="fork-1", extra=SUB))
        self.transcript(old / "references" / "r.md")
        self.assertIn("p: 1.0.0 → 1.1.0", self.fork_prompt(tp).stdout)

    def test_fork_subagent_read_keeps_parent_skill_version(self):
        """fork の後の sub の Read は、transcript にある同じ skill の旧版を上書きしない（skill を名指しで知らせる）."""
        old = self.fork_setup()
        tp = self.home / "fork.jsonl"
        self.assertQuiet(self.fork_start(tp))
        self.assertQuiet(self.read(self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md", sid="fork-1", extra=SUB))
        self.transcript(old)
        out = self.fork_prompt(tp).stdout
        self.assertIn("p: 1.0.0 → 1.1.0", out)
        self.assertIn("p:s", out)

    def test_fork_read_after_skill_beats_transcript(self):
        """fork の後に Skill で呼んでから新しい版を Read し直したなら、transcript の旧版より Read を勝たせる."""
        old = self.fork_setup()
        tp = self.home / "fork.jsonl"
        self.assertQuiet(self.fork_start(tp))
        self.assertSilent(self.skill("p:s", sid="fork-1"))
        self.assertSilent(self.read(self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md", sid="fork-1"))
        self.transcript(old)
        self.assertQuiet(self.fork_prompt(tp))

    def test_fork_skill_after_fork_keeps_parent_skill_version(self):
        """fork の後の Skill の記録は、transcript にある同じ skill の旧版を上書きしない（skill を名指しで知らせる）."""
        old = self.version_dir("p", "1.0.0", skills=("s", "t"))
        self.version_dir("p", "1.1.0", skills=("s", "t"))
        self.install({"p": "1.1.0"})
        tp = self.home / "fork.jsonl"
        self.assertQuiet(self.fork_start(tp))
        self.assertSilent(self.skill("p:s", sid="fork-1"))
        self.transcript(extra_lines=[self.skill_line(old / "skills" / "s"), self.skill_line(old / "skills" / "t")])
        out = self.fork_prompt(tp).stdout
        self.assertIn("p:s →", out)
        self.assertIn("p:t →", out)

    def test_skill_outside_fork_has_no_fork_marks(self):
        """fork の取り込みを待っていないセッションの記録には、取り込み用の印を書かない."""
        self.version_dir("p", "1.0.0")
        self.install({"p": "1.0.0"})
        self.assertSilent(self.skill("p:s"))
        rec = json.loads(self.state_file().read_text())["plugins"][f"p@{MP}"]
        self.assertNotIn("version_from", rec)
        self.assertNotIn("skills_from_skill", rec)

    def test_fork_skill_line_with_spaces_in_path(self):
        """CLAUDE_CONFIG_DIR に空白があっても、行末の空白があっても、注入行のパスを取る."""
        self.fork_setup()
        spaced = f"/home/a b/.claude/plugins/cache/{MP}/p/1.0.0/skills/s"
        line = json.dumps({"type": "user", "isMeta": True, "message": {"content": [
            {"type": "text", "text": f"Base directory for this skill: {spaced}  \n\n# 手順"}]}})
        out = self.fork_start(self.transcript(extra_lines=[line])).stdout
        self.assertIn("p: 1.0.0 → 1.1.0", out)
        self.assertIn("p:s →", out)

    def test_fork_last_read_wins_even_if_older(self):
        """版の大小ではなく、最後に読んだ版で判定する（新版の後で旧版を読み直せば知らせる）."""
        old = self.fork_setup()
        tp = self.transcript(self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md", old)
        self.assertIn("p: 1.0.0 → 1.1.0", self.fork_start(tp).stdout)

    # 壊れた行・想定外の形の行があっても、例外にせず後ろの行を拾う（GitHub issue #522）。
    # 壊れた行を最初に置くのは、読み飛ばしを外すと未定義の entry を使って例外になる形を作るため

    def test_desktop_fork_broken_first_line_is_skipped(self):
        """写された transcript の 1 行目が JSON でなくても、次の行の sessionId で見分ける."""
        head = ["{broken", json.dumps({"type": "queue-operation", "sessionId": "parent-1"})]
        tp = self.copied(self.fork_setup(), head_lines=head)
        res = self.fork_prompt(tp)
        self.assertIn("p: 1.0.0 → 1.1.0", res.stdout)
        self.assertNotIn(PY_ERROR, res.stderr)

    def test_fork_null_content_is_skipped(self):
        """message.content が null の行（前段の字面は通る）は拾わず、例外にもしない."""
        old = self.fork_setup()
        null = json.dumps({"type": "assistant", "tool_use": "/plugins/cache/", "message": {"content": None}})
        self.assertQuiet(self.fork_start(self.transcript(extra_lines=[null])))
        res = self.fork_start(self.transcript(old, extra_lines=[null]), sid="fork-2")
        self.assertIn("p: 1.0.0 → 1.1.0", res.stdout)
        self.assertNotIn(PY_ERROR, res.stderr)

    def test_fork_skill_line_with_odd_blocks(self):
        """注入行の content に text を持たない dict・dict でない要素が混ざっても、例外にせず text の行を拾う."""
        old = self.fork_setup()
        odd = ["/plugins/cache/", {"type": "image", "source": "/plugins/cache/"}, {"type": "text", "text": 1}]
        line = json.dumps({"type": "user", "isMeta": True, "message": {"content": odd + [
            {"type": "text", "text": f"Base directory for this skill: {old.parent}\n\n# 手順"}]}})
        res = self.fork_start(self.transcript(extra_lines=[line]))
        self.assertIn("p:s →", res.stdout)
        self.assertNotIn(PY_ERROR, res.stderr)

    # --- compaction の後の CLI の fork（GitHub issue #541） ---
    # `claude --resume <id> --fork-session` の fork 先は compact_boundary から始まり、compaction の前の Read と
    # Skill は attachment（compact_file_reference / invoked_skills）にしか残らない

    def attachment(self, att: dict, kind="attachment") -> str:
        return json.dumps({"type": kind, "attachment": att, "sessionId": "fork-1"})

    def invoked(self, content, name="p:s") -> str:
        return self.attachment({"type": "invoked_skills", "skills": [
            {"name": name, "path": f"plugin:{name}", "content": content}]})

    def test_fork_after_compact_notifies_from_file_reference(self):
        old = self.fork_setup()
        tp = self.transcript(extra_lines=[self.attachment(
            {"type": "compact_file_reference", "filename": str(old), "pathOnly": True})])
        out = self.fork_start(tp).stdout
        self.assertIn("p: 1.0.0 → 1.1.0", out)
        self.assertIn("p:s", out)

    def test_fork_after_compact_notifies_from_invoked_skill_base(self):
        """invoked_skills の content の行頭の Base directory を拾う（1 行目でなくても）."""
        old = self.fork_setup()
        tp = self.transcript(extra_lines=[self.invoked(f"# 見出し\nBase directory for this skill: {old.parent}\n\n手順")])
        self.assertIn("p:s →", self.fork_start(tp).stdout)

    def test_fork_after_compact_notifies_from_invoked_skill_cache_path(self):
        """Base directory が無ければ、content に出る自分のプラグインのキャッシュのパスの版を使う."""
        old = self.fork_setup()
        tp = self.transcript(extra_lines=[self.invoked(f"`{old.parents[2]}/scripts/x.sh` を走らせる")])
        out = self.fork_start(tp).stdout
        self.assertIn("p: 1.0.0 → 1.1.0", out)
        self.assertIn("p:s", out)

    def test_fork_after_compact_read_after_attachment_wins(self):
        """compaction の後に新しい版を読み直していれば知らせない."""
        old = self.fork_setup()
        tp = self.transcript(self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md", extra_lines=[self.attachment(
            {"type": "compact_file_reference", "filename": str(old)})])
        self.assertQuiet(self.fork_start(tp))

    def test_branch_after_compact_read_beats_later_invoked_skill(self):
        """compaction の前に読み直した新しい版は、後ろの行の invoked_skills（呼んだ時点の旧版）に消されない.

        compaction の後の `/branch` は、compaction の前の行と attachment が同じ transcript に写る
        """
        old = self.fork_setup()
        new = self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md"
        tp = self.transcript(new)
        with tp.open("a") as fh:
            fh.write(self.invoked(f"Base directory for this skill: {old.parent}\n\n手順") + "\n")
        self.assertQuiet(self.fork_start(tp))

    def test_branch_after_compact_attachment_does_not_hide_old_read(self):
        """compaction の前に旧版を読んでいれば、後ろの attachment の新しい版で黙らない（transcript の Read を優先する）."""
        old = self.fork_setup()
        new = self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md"
        tp = self.transcript(old)
        with tp.open("a") as fh:
            fh.write(self.attachment({"type": "compact_file_reference", "filename": str(new)}) + "\n")
        self.assertIn("p: 1.0.0 → 1.1.0", self.fork_start(tp).stdout)

    def test_fork_after_compact_file_references_in_newest_first_order_are_silent(self):
        """compact_file_reference は読んだ順に並ばない。同じ skill の版が割れたら最大の版を採るので、新しい順でも黙る."""
        old = self.fork_setup()
        new = self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md"
        refs = [self.attachment({"type": "compact_file_reference", "filename": str(p)}) for p in (new, old)]
        self.assertQuiet(self.fork_start(self.transcript(extra_lines=refs)))

    def test_fork_after_compact_split_versions_all_older_notify(self):
        """割れた版がどれも installed より古ければ、最大の版で知らせる（1.0.0 → 1.1.0 と読み直した後に 1.2.0 が入った）."""
        old = self.fork_setup()
        mid = self.version_dir("p", "1.1.0") / "skills" / "s" / "SKILL.md"
        self.version_dir("p", "1.2.0")
        self.install({"p": "1.2.0"})
        refs = [self.attachment({"type": "compact_file_reference", "filename": str(p)}) for p in (old, mid)]
        out = self.fork_start(self.transcript(extra_lines=refs)).stdout
        self.assertIn("p: 1.1.0 → 1.2.0", out)

    def refs(self, *paths) -> list[str]:
        return [self.attachment({"type": "compact_file_reference", "filename": str(p)}) for p in paths]

    def fork_state(self) -> dict:
        return json.loads(self.state_file("fork-1").read_text())["plugins"]

    def test_fork_after_compact_split_with_prerelease_installed_is_silent(self):
        """1.1.0-rc1 と 1.1.0 はどちらが新しいか決められない。installed の 1.1.0 を最後に読んだかもしれないので黙る."""
        self.fork_setup()
        rc = self.version_dir("p", "1.1.0-rc1") / "skills" / "s" / "SKILL.md"
        new = self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md"
        tp = self.transcript(extra_lines=self.refs(rc, new))
        self.assertQuiet(self.fork_start(tp))
        self.assertQuiet(self.fork_prompt(tp))
        rec = self.fork_state()[f"p@{MP}"]
        self.assertEqual(rec["skill_candidates"], {"s": ["1.1.0", "1.1.0-rc1"]})
        self.assertNotIn("version", rec)
        self.assertNotIn("skills", rec)

    def test_fork_after_compact_split_with_prerelease_all_older_notify(self):
        """決められない候補（1.1.0-rc1 と 1.1.0）がどれも installed（1.2.0）に無ければ、古い版を読んだとして知らせる."""
        self.fork_setup()
        rc = self.version_dir("p", "1.1.0-rc1") / "skills" / "s" / "SKILL.md"
        new = self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md"
        self.version_dir("p", "1.2.0")
        self.install({"p": "1.2.0"})
        out = self.fork_start(self.transcript(extra_lines=self.refs(rc, new))).stdout
        self.assertIn("p: 1.1.0 → 1.2.0", out)
        self.assertIn("p:s", out)

    def test_fork_after_compact_split_with_non_semver_all_older_notify(self):
        """semver として読めない版が混じっても、候補がどれも installed に無ければ知らせる."""
        old = self.fork_setup()
        odd = self.version_dir("p", "abc123") / "skills" / "s" / "SKILL.md"
        out = self.fork_start(self.transcript(extra_lines=self.refs(old, odd))).stdout
        self.assertIn("p: 1.0.0 → 1.1.0", out)
        self.assertIn("p:s", out)

    def test_fork_after_compact_split_with_non_semver_reports_newest_semver(self):
        """semver でない版が混じっても、知らせる旧版は semver として読める版の最大（1.0.0 でも SHA でもなく 1.1.0）."""
        old = self.fork_setup()
        mid = self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md"
        sha = self.version_dir("p", "0f3e9a1") / "skills" / "s" / "SKILL.md"
        self.version_dir("p", "1.2.0")
        self.install({"p": "1.2.0"})
        out = self.fork_start(self.transcript(extra_lines=self.refs(old, mid, sha))).stdout
        self.assertIn("p: 1.1.0 → 1.2.0", out)

    def test_fork_after_compact_split_with_non_semver_installed_is_silent(self):
        """semver でない版が混じり、候補の 1 つが installed なら、それを最後に読んだかもしれないので拾わない."""
        self.fork_setup()
        odd = self.version_dir("p", "abc123") / "skills" / "s" / "SKILL.md"
        new = self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md"
        self.assertQuiet(self.fork_start(self.transcript(extra_lines=self.refs(odd, new))))
        self.assertEqual(self.fork_state()[f"p@{MP}"]["version_candidates"], ["1.1.0", "abc123"])

    def test_fork_after_compact_undecided_installed_in_other_scope_is_silent(self):
        """installed の entry が複数あれば、どれかの版が候補にあるだけで拾わない（user scope の版だけで比べない）."""
        old = self.fork_setup()
        odd = self.version_dir("p", "abc123") / "skills" / "s" / "SKILL.md"
        self.install({"p": [
            {"scope": "user", "installPath": str(self.cache / "p" / "1.1.0"), "version": "1.1.0"},
            {"scope": "project", "installPath": str(self.cache / "p" / "abc123"), "version": "abc123"}]})
        self.assertQuiet(self.fork_start(self.transcript(extra_lines=self.refs(old, odd))))

    def test_fork_after_compact_decided_split_records_version_not_candidates(self):
        """semver だけで最大が 1 つに決まる組は、候補ではなく版として記録する."""
        old = self.fork_setup()
        new = self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md"
        self.assertQuiet(self.fork_start(self.transcript(extra_lines=self.refs(old, new))))
        rec = self.fork_state()[f"p@{MP}"]
        self.assertEqual(rec["version"], "1.1.0")
        self.assertEqual(rec["skills"], {"s": "1.1.0"})
        self.assertNotIn("version_candidates", rec)
        self.assertNotIn("skill_candidates", rec)

    def test_fork_after_compact_undecided_ignores_older_semver_installed_in_other_scope(self):
        """最大の組より古い semver の版は候補にしない。別 scope に入っている古い版と重なっても黙らない."""
        old = self.fork_setup()
        rc = self.version_dir("p", "1.1.0-rc1") / "skills" / "s" / "SKILL.md"
        new = self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md"
        self.version_dir("p", "1.2.0")
        self.install({"p": [
            {"scope": "user", "installPath": str(self.cache / "p" / "1.2.0"), "version": "1.2.0"},
            {"scope": "project", "installPath": str(self.cache / "p" / "1.0.0"), "version": "1.0.0",
             "projectPath": "/x"}]})
        out = self.fork_start(self.transcript(extra_lines=self.refs(old, rc, new))).stdout
        self.assertIn("p: 1.1.0 → 1.2.0", out)
        self.assertIn("p:s", out)

    def test_fork_after_compact_undecided_not_installed_is_silent(self):
        """決められない候補のプラグインが入っていなければ、古いかを決められないので拾わない."""
        self.fork_setup()
        a = self.version_dir("q", "1.0.0") / "skills" / "s" / "SKILL.md"
        b = self.version_dir("q", "abc123") / "skills" / "s" / "SKILL.md"
        self.assertQuiet(self.fork_start(self.transcript(extra_lines=self.refs(a, b))))

    def test_fork_after_compact_undecided_without_installed_file_is_silent(self):
        """installed_plugins.json を読めなければ黙り、候補は記録しておく（読めるようになった後の発言で比べる）."""
        old = self.fork_setup()
        odd = self.version_dir("p", "abc123") / "skills" / "s" / "SKILL.md"
        (self.cfg / "plugins" / "installed_plugins.json").unlink()
        tp = self.transcript(extra_lines=self.refs(old, odd))
        self.assertQuiet(self.fork_start(tp))
        self.assertQuiet(self.fork_prompt(tp))
        self.assertEqual(self.fork_state()[f"p@{MP}"]["skill_candidates"], {"s": ["1.0.0", "abc123"]})

    def test_fork_after_compact_undecided_notifies_after_later_update(self):
        """取り込みの時点で候補の 1 つが installed でも、その後に更新が入れば次の発言で知らせる（判定は発言ごと）."""
        self.fork_setup()
        rc = self.version_dir("p", "1.1.0-rc1") / "skills" / "s" / "SKILL.md"
        new = self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md"
        tp = self.transcript(extra_lines=self.refs(rc, new))
        self.assertQuiet(self.fork_start(tp))
        self.version_dir("p", "1.2.0")
        self.install({"p": "1.2.0"})
        out = self.fork_prompt(tp).stdout
        self.assertIn("p: 1.1.0 → 1.2.0", out)
        self.assertIn("p:s", out)
        self.assertQuiet(self.fork_prompt(tp))

    def test_fork_after_compact_undecided_plugin_level_notifies_after_later_update(self):
        """プラグイン単位の候補（SKILL.md 以外のファイル）も、更新が入った後の発言で知らせる."""
        self.fork_setup()
        odd = self.version_dir("p", "abc123") / "references" / "x.md"
        new = self.cache / "p" / "1.1.0" / "references" / "x.md"
        tp = self.transcript(extra_lines=self.refs(odd, new))
        self.assertQuiet(self.fork_start(tp))
        self.version_dir("p", "1.2.0")
        self.install({"p": "1.2.0"})
        out = self.fork_prompt(tp).stdout
        self.assertIn("p: 1.1.0 → 1.2.0", out)
        self.assertNotIn("p:s", out)

    def test_fork_after_compact_undecided_installed_again_is_silent(self):
        """更新の後に候補の版へ戻した（installed が候補のどれかになった）なら黙る."""
        self.fork_setup()
        rc = self.version_dir("p", "1.1.0-rc1") / "skills" / "s" / "SKILL.md"
        new = self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md"
        tp = self.transcript(extra_lines=self.refs(rc, new))
        self.assertQuiet(self.fork_start(tp))
        self.install({"p": "1.1.0-rc1"})
        self.assertQuiet(self.fork_prompt(tp))

    def test_read_after_fork_beats_undecided_candidates(self):
        """fork の後に Read した版は候補に勝つ。読み直した版が installed なら、更新前の候補で知らせない."""
        self.fork_setup()
        rc = self.version_dir("p", "1.1.0-rc1") / "skills" / "s" / "SKILL.md"
        new = self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md"
        tp = self.transcript(extra_lines=self.refs(rc, new))
        self.assertQuiet(self.fork_start(tp))
        newest = self.version_dir("p", "1.2.0") / "skills" / "s" / "SKILL.md"
        self.install({"p": "1.2.0"})
        self.read(newest, sid="fork-1")
        self.assertQuiet(self.fork_prompt(tp))
        rec = self.fork_state()[f"p@{MP}"]
        self.assertNotIn("s", rec.get("skill_candidates", {}))
        self.assertNotIn("version_candidates", rec)

    def undecided_refs(self, rel: str) -> list[str]:
        """1.1.0-rc1 と 1.1.0 の同じファイルを指す attachment（どちらを最後に読んだか決められない）."""
        rc = self.version_dir("p", "1.1.0-rc1") / rel
        return self.refs(rc, self.cache / "p" / "1.1.0" / rel)

    def test_skill_after_fork_does_not_hide_undecided_candidates(self):
        """fork の後の Skill の呼び出しは読んだ証拠ではないので、候補を installed の版で上書きしない.

        skill 単位の候補（p:s の行）とプラグイン単位の候補（references だけを読んだ回）の両方を見る
        """
        for rel, line in (("skills/s/SKILL.md", "p:s →"), ("references/x.md", "skills/ の、使う skill")):
            with self.subTest(rel=rel):
                self.fork_setup()
                tp = self.transcript(extra_lines=self.undecided_refs(rel))
                self.assertQuiet(self.fork_start(tp))
                self.version_dir("p", "1.2.0")
                self.install({"p": "1.2.0"})
                self.skill("p:s", sid="fork-1")
                out = self.fork_prompt(tp).stdout
                self.assertIn("p: 1.1.0 → 1.2.0", out)
                self.assertIn(line, out)
                self.state_file("fork-1").unlink()

    def test_skill_before_adopt_does_not_beat_undecided_candidates(self):
        """取り込みの前の Skill の記録（installed の版）は、決めきれない候補に勝たない（skill 単位もプラグイン単位も）."""
        for rel, line in (("skills/s/SKILL.md", "p:s →"), ("references/x.md", "skills/ の、使う skill")):
            with self.subTest(rel=rel):
                self.fork_setup()
                tp = self.home / "fork.jsonl"
                tp.unlink(missing_ok=True)
                self.assertQuiet(self.fork_start(tp))
                self.version_dir("p", "1.2.0")
                self.install({"p": "1.2.0"})
                self.skill("p:s", sid="fork-1")
                self.transcript(extra_lines=self.undecided_refs(rel))
                out = self.fork_prompt(tp).stdout
                self.assertIn("p: 1.1.0 → 1.2.0", out)
                self.assertIn(line, out)
                self.state_file("fork-1").unlink()

    def test_fork_after_compact_read_beats_undecided_attachment(self):
        """transcript で新しい版を Read していれば、決められない候補がどれも古くても黙る（Read を優先する）."""
        old = self.fork_setup()
        odd = self.version_dir("p", "abc123") / "skills" / "s" / "SKILL.md"
        new = self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md"
        self.assertQuiet(self.fork_start(self.transcript(new, extra_lines=self.refs(old, odd))))

    def test_fork_after_compact_invoked_skill_with_two_versions_is_silent(self):
        """自分のプラグインのキャッシュのパスが 2 つの版にまたがれば、どちらを読んだか決められないので拾わない."""
        old = self.fork_setup()
        new = self.cache / "p" / "1.1.0"
        tp = self.transcript(extra_lines=[self.invoked(f"{old.parents[2]}/a と {new}/b")])
        self.assertQuiet(self.fork_start(tp))
        self.assertFalse(self.state_file("fork-1").exists())

    def test_fork_after_compact_ignores_other_plugin_paths(self):
        """content に出るのが別のプラグインのキャッシュのパスだけなら拾わない."""
        self.fork_setup()
        other = self.version_dir("q", "0.1.0")
        tp = self.transcript(extra_lines=[self.invoked(f"{other}/skills/s/SKILL.md を読む")])
        self.assertQuiet(self.fork_start(tp))
        self.assertFalse(self.state_file("fork-1").exists())

    def test_fork_after_compact_ignores_quoted_base_directory(self):
        """行頭でない Base directory は拾わない（自分のプラグインのパスも無い content）."""
        old = self.fork_setup()
        line = self.invoked(f"前置き Base directory for this skill: {old.parent}", name="x:s")
        self.assertQuiet(self.fork_start(self.transcript(extra_lines=[line])))
        self.assertFalse(self.state_file("fork-1").exists())

    def test_fork_after_compact_ignores_odd_attachments(self):
        """形の違う attachment・attachment でない行は拾わず、例外にもしない."""
        old = self.fork_setup()
        path = str(old)
        odd = [
            # type が attachment でない行（attachment のキーだけある）
            self.attachment({"type": "compact_file_reference", "filename": path}, kind="user"),
            # 前段の印を含むが、版を持たない種類の attachment
            # （content に書くと json.dumps が引用符をエスケープして印に当たらないので、値として持たせる）
            self.attachment({"type": "hook_success", "hookName": "invoked_skills", "content": path}),
            self.attachment({"type": "compact_file_reference", "filename": ["/plugins/cache/"]}),
            self.attachment({"type": "compact_file_reference", "filename": "/tmp/x.md"}),
            self.attachment({"type": "invoked_skills", "skills": f"/plugins/cache/ {path}"}),
            self.attachment({"type": "invoked_skills", "skills": [
                f"/plugins/cache/ {path}",
                {"name": "p:s", "content": None},
                {"name": "p:s", "content": ["/plugins/cache/"]},
                {"name": None, "content": f"{old.parents[2]}/a"},
                {"name": "ps", "content": f"{old.parents[2]}/a"},
                {"name": ":s", "content": f"{old.parents[2]}/a"},
                {"name": "p:", "content": f"{old.parents[2]}/a"}]}),
            # attachment が dict でない行。印は値として別のキーに持たせる（attachment の文字列に書くと
            # json.dumps が引用符をエスケープして前段で読み飛ばされ、dict でない attachment の判定まで届かない）
            json.dumps({"type": "attachment", "attachment": path, "note": "compact_file_reference"}),
            # dict でない行（前段で読み飛ばされず、dict かの判定まで届く）
            json.dumps(["compact_file_reference", path]),
        ]
        res = self.fork_start(self.transcript(extra_lines=odd))
        self.assertQuiet(res)
        self.assertNotIn(PY_ERROR, res.stderr)
        self.assertFalse(self.state_file("fork-1").exists())

    def test_fork_after_compact_invoked_skills_without_skill_list_is_silent(self):
        """skills の無い invoked_skills と、skills を持つ別の種類の attachment は拾わず、例外にもしない."""
        old = self.fork_setup()
        skills = [{"name": "p:s", "content": f"Base directory for this skill: {old.parent}"}]
        odd = [self.attachment({"type": "invoked_skills"}),
               self.attachment({"type": "invoked_skills", "skills": None}),
               self.attachment({"type": "skill_listing", "skills": skills})]
        self.assertQuiet(self.fork_start(self.transcript(extra_lines=odd)))
        self.assertFalse(self.state_file("fork-1").exists())

    def test_fork_after_compact_base_directory_outside_cache_ignores_cache_paths_in_content(self):
        """Base directory がキャッシュの外（--plugin-dir で読んだ skill）なら、content に出るキャッシュのパスの版を使わない."""
        old = self.fork_setup()
        line = self.invoked(f"Base directory for this skill: {self.home}/dev/p/skills/s\n\n`{old.parents[2]}/scripts/x.sh`")
        self.assertQuiet(self.fork_start(self.transcript(extra_lines=[line])))
        self.assertFalse(self.state_file("fork-1").exists())

    def test_fork_after_compact_only_non_semver_versions_notify(self):
        """semver として読めない版しか無くても、installed に無ければ知らせる（2 つ以上なら辞書順で先頭の版で知らせる）."""
        for vers, want in ((("abc123",), "abc123"), (("abc123", "def456"), "abc123")):
            with self.subTest(vers=vers):
                self.fork_setup()
                paths = [self.version_dir("p", v) / "skills" / "s" / "SKILL.md" for v in vers]
                res = self.fork_start(self.transcript(extra_lines=self.refs(*paths)))
                self.assertIn(f"p: {want} → 1.1.0", res.stdout)
                self.assertNotIn(PY_ERROR, res.stderr)
                self.state_file("fork-1").unlink()

    def test_fork_after_compact_notifies_from_non_skill_file_reference(self):
        """SKILL.md 以外を指す compact_file_reference でも、プラグイン単位の版で知らせる."""
        old = self.fork_setup()
        ref = old.parents[2] / "references" / "x.md"
        tp = self.transcript(extra_lines=[self.attachment({"type": "compact_file_reference", "filename": str(ref)})])
        out = self.fork_start(tp).stdout
        self.assertIn("p: 1.0.0 → 1.1.0", out)
        self.assertNotIn("p:s", out)

    def test_branch_after_compact_non_skill_attachment_does_not_hide_old_read(self):
        """プラグイン単位でも、compaction の前に読んだ旧版は後ろの attachment の新しい版に上書きされない."""
        old = self.fork_setup()
        tp = self.transcript(old.parents[2] / "references" / "x.md")
        new_ref = self.cache / "p" / "1.1.0" / "references" / "y.md"
        with tp.open("a") as fh:
            fh.write(self.attachment({"type": "compact_file_reference", "filename": str(new_ref)}) + "\n")
        self.assertIn("p: 1.0.0 → 1.1.0", self.fork_start(tp).stdout)

    def test_fork_after_compact_skips_non_cache_file_reference(self):
        """版の階層を持たないキャッシュのパスの compact_file_reference は読み飛ばし、他の attachment の版は拾う."""
        old = self.fork_setup()
        # 前段の印（/plugins/cache/）は含むが、CACHE_RE の <marketplace>/<plugin>/<版>/ に当たらないパス
        top = "/home/u/.claude/plugins/cache/README.md"
        refs = [self.attachment({"type": "compact_file_reference", "filename": f}) for f in (top, str(old))]
        res = self.fork_start(self.transcript(extra_lines=refs))
        self.assertIn("p: 1.0.0 → 1.1.0", res.stdout)
        self.assertNotIn(PY_ERROR, res.stderr)

    def test_non_fork_start_does_not_create_state(self):
        """startup の payload の入れ子に `"source": "fork"` があっても、状態ファイルを作らない."""
        tp = self.transcript(self.fork_setup())
        res = self.run_hook({"session_id": "fork-1", "hook_event_name": "SessionStart", "source": "startup",
                             "transcript_path": str(tp), "extra": {"source": "fork"}},
                            env_extra=self.env(), args=("session-start",))
        self.assertQuiet(res)
        self.assertFalse(self.state_file("fork-1").exists())
        self.assertQuiet(self.fork_start(tp, source="resume"))
        self.assertFalse(self.state_file("fork-1").exists())

    # --- 置き場所・前段 ---

    def test_config_dir_follows_claude_config_dir(self):
        """CLAUDE_CONFIG_DIR が HOME/.claude と違っても、bash の前段と同じ場所に記録する."""
        self.cfg = self.home / "cfg"
        self.cache = self.cfg / "plugins" / "cache" / MP
        self.stale_setup()
        self.assertTrue(self.state_file().exists())
        self.assertFalse((self.home / ".claude").exists())
        self.assertIn("p: 1.0.0 → 1.1.0", self.prompt().stdout)

    # --- subagent の Read（GitHub issue #542） ---
    # sub の Read も main と同じ session_id で届く。記録は続けるが、記録済みの版は上書きしない

    def plugin_rec(self, sid=SID) -> dict:
        return json.loads(self.state_file(sid).read_text())["plugins"][f"p@{MP}"]

    def test_subagent_read_keeps_recorded_versions(self):
        """main が旧版を読んだ後に sub が新しい版を読んでも、main の記録は旧版のまま（通知が消えない）."""
        self.stale_setup()
        self.assertQuiet(self.read(self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md", extra=SUB))
        self.assertEqual(self.plugin_rec(), {"version": "1.0.0", "skills": {"s": "1.0.0"}})
        out = self.prompt().stdout
        self.assertIn("p: 1.0.0 → 1.1.0", out)
        self.assertIn("p:s", out)

    def test_subagent_read_adds_missing_skill(self):
        """記録の無い skill だけは sub の Read でも書く（plugin の版は main の記録のまま）."""
        old = self.version_dir("p", "1.0.0", skills=("s", "t"))
        self.version_dir("p", "1.1.0", skills=("s", "t"))
        self.install({"p": "1.0.0"})
        self.assertSilent(self.read(old / "skills" / "s" / "SKILL.md"))
        self.install({"p": "1.1.0"})
        self.assertQuiet(self.read(self.cache / "p" / "1.1.0" / "skills" / "t" / "SKILL.md", extra=SUB))
        self.assertEqual(self.plugin_rec(), {"version": "1.0.0", "skills": {"s": "1.0.0", "t": "1.1.0"}})

    def test_subagent_read_records_when_nothing_recorded(self):
        """記録が無ければ sub の Read も記録する（agent_id で黙らせない）."""
        old = self.version_dir("p", "1.0.0")
        self.version_dir("p", "1.1.0")
        self.install({"p": "1.0.0"})
        self.assertQuiet(self.read(old / "skills" / "s" / "SKILL.md", extra=SUB))
        self.assertEqual(self.plugin_rec(), {"version": "1.0.0", "skills": {"s": "1.0.0"}})
        self.install({"p": "1.1.0"})
        self.assertIn("p: 1.0.0 → 1.1.0", self.prompt().stdout)

    def test_empty_or_non_string_agent_id_is_main_read(self):
        """agent_id が空・文字列でない・入れ子・本文の字面だけなら main の Read として上書きする."""
        new = self.cache / "p" / "1.1.0" / "skills" / "s" / "SKILL.md"
        cases = {
            "empty": {"agent_id": ""},
            "none": {"agent_id": None},
            "number": {"agent_id": 1},
            "nested": {"x": {"agent_id": "a1b2"}},
        }
        self.stale_setup()
        old = self.cache / "p" / "1.0.0" / "skills" / "s" / "SKILL.md"
        for name, extra in [*cases.items(), ("response", {})]:
            with self.subTest(case=name):
                self.assertSilent(self.read(old))
                response = '{"agent_id": "a1b2"}' if name == "response" else "x"
                self.assertQuiet(self.read(new, extra=extra, response=response))
                self.assertEqual(self.plugin_rec(), {"version": "1.1.0", "skills": {"s": "1.1.0"}})
        self.assertQuiet(self.prompt())

    def test_prompt_does_not_start_python_without_own_state(self):
        """発言のたびに走るので、自分の状態ファイルが無ければ python を起動しない."""
        path, marker = self.python_stub_path()
        sessions = self.cfg / "plugin-manager" / "sessions"
        sessions.mkdir(parents=True)
        env = {**self.env(), "PATH": path}
        payload = {"session_id": SID, "hook_event_name": "UserPromptSubmit", "prompt": "hi"}
        self.assertQuiet(self.run_hook(payload, env_extra=env, args=("prompt",)))
        self.assertFalse(marker.exists())
        # stub が呼ばれれば印が残ることの確認（上の不在が stub の不発でないこと）
        (sessions / f"{SID}.json").write_text("{}")
        self.run_hook(payload, env_extra=env, args=("prompt",))
        self.assertTrue(marker.exists())

    def test_prompt_for_missing_own_state_touches_nothing(self):
        """payload の中の別の session_id で前段を通っても、自分の状態が無ければ何も作らない."""
        sessions = self.cfg / "plugin-manager" / "sessions"
        sessions.mkdir(parents=True)
        (sessions / "other.json").write_text("{}")
        # prompt の本文は JSON の中で引用符がエスケープされ前段の grep に掛からないので、入れ子の object に置く
        res = self.run_hook({"session_id": SID, "hook_event_name": "UserPromptSubmit", "prompt": "hi",
                             "x": {"session_id": "other"}}, env_extra=self.env(), args=("prompt",))
        self.assertQuiet(res)
        self.assertEqual(sorted(p.name for p in sessions.iterdir()), ["other.json"])

    def test_non_object_payload_is_ignored(self):
        """JSON として正しくても object でない stdin は捨てる（例外にしない）."""
        sessions = self.cfg / "plugin-manager" / "sessions"
        sessions.mkdir(parents=True)
        (sessions / f"{SID}.json").write_text("{}")
        for mode, payload in (("prompt", [{"session_id": SID}]),
                              ("record", [{"session_id": SID, "tool_name": "Skill"}])):
            self.assertQuiet(self.run_hook(raw=json.dumps(payload), env_extra=self.env(), args=(mode,)), mode)

    # --- record の入力の形 ---

    def test_skill_with_non_object_tool_input_is_not_recorded(self):
        self.install({"p": "1.0.0"})
        res = self.run_hook({"session_id": SID, "tool_name": "Skill", "tool_input": "p:s"},
                            env_extra=self.env(), args=("record",))
        self.assertQuiet(res)
        self.assertFalse(self.state_file().exists())

    def test_read_with_non_string_file_path_is_not_recorded(self):
        res = self.run_hook({"session_id": SID, "tool_name": "Read", "tool_input": {"file_path": 1},
                             "tool_response": f"{self.cache}/p/1.0.0/skills/s/SKILL.md"},
                            env_extra=self.env(), args=("record",))
        self.assertQuiet(res)
        self.assertFalse(self.state_file().exists())

    # --- installed_plugins.json の形 ---

    def test_silent_when_any_installed_value_is_not_list(self):
        """list でない値が 1 つでもあれば形の違うファイルとして全体を読まない（version 1 との混在）."""
        self.stale_setup()
        path = self.cfg / "plugins" / "installed_plugins.json"
        data = json.loads(path.read_text())
        data["plugins"][f"q@{MP}"] = {}
        path.write_text(json.dumps(data))
        self.assertQuiet(self.prompt())

    def test_broken_installed_entry_is_skipped(self):
        """entry の list に object でないものが混ざっていても、残りの entry で知らせる."""
        self.stale_setup()
        self.install({"p": ["x", {"scope": "user", "installPath": str(self.cache / "p" / "1.1.0"),
                                  "version": "1.1.0"}]})
        res = self.prompt()
        self.assertIn("p: 1.0.0 → 1.1.0", res.stdout)
        self.assertNotIn(PY_ERROR, res.stderr)

    def test_user_scope_entry_is_preferred(self):
        """project scope の entry が先に並んでいても、user scope の版を新しい版とする."""
        self.stale_setup()
        self.version_dir("p", "1.2.0")
        self.install({"p": [
            {"scope": "project", "installPath": str(self.cache / "p" / "1.2.0"), "version": "1.2.0",
             "projectPath": "/x"},
            {"scope": "user", "installPath": str(self.cache / "p" / "1.1.0"), "version": "1.1.0"},
        ]})
        out = self.prompt().stdout
        self.assertIn("p: 1.0.0 → 1.1.0", out)
        self.assertNotIn("1.2.0", out)

    def test_silent_without_install_path(self):
        self.stale_setup()
        self.install({"p": [{"scope": "user", "version": "1.1.0"}]})
        self.assertQuiet(self.prompt())

    # --- 通知の判定 ---

    def test_empty_recorded_version_is_not_notified(self):
        self.version_dir("p", "1.1.0")
        self.install({"p": "1.1.0"})
        self.state_file().parent.mkdir(parents=True)
        self.state_file().write_text(json.dumps({"schema_version": 1, "session_id": SID,
                                                 "plugins": {f"p@{MP}": {"version": ""}}, "notified": {}}))
        self.assertQuiet(self.prompt())

    def test_changelog_with_non_semver_old_version(self):
        """旧版の片方が semver でなくても、通知と見出しを出す（古さの比較はしない）."""
        a = self.version_dir("p", "dev", skills=("a",))
        b = self.version_dir("p", "1.0.0", skills=("b",))
        self.version_dir("p", "1.1.0", skills=("a", "b"), changelog="## [1.1.0]\n## [1.0.0]\n")
        self.install({"p": "1.0.0"})
        self.read(a / "skills" / "a" / "SKILL.md")
        self.read(b / "skills" / "b" / "SKILL.md")
        self.install({"p": "1.1.0"})
        res = self.prompt()
        self.assertIn("p: 1.0.0, dev → 1.1.0", res.stdout)
        self.assertIn("## [1.1.0]", res.stdout)
        self.assertNotIn(PY_ERROR, res.stderr)

    def test_changelog_stops_at_non_semver_old_version_heading(self):
        """semver でない旧版でも、その見出しに着いたら止める（それより下は読んだ版に入っていた変更）."""
        old = self.version_dir("p", "dev")
        self.version_dir("p", "1.1.0", changelog="## [1.1.0]\n## [dev]\n## [0.9.0]\n")
        self.install({"p": "dev"})
        self.read(old / "skills" / "s" / "SKILL.md")
        self.install({"p": "1.1.0"})
        out = self.prompt().stdout
        self.assertIn("## [1.1.0]", out)
        self.assertNotIn("## [0.9.0]", out)

    def test_changelog_omits_heading_of_same_release_as_old_version(self):
        """build metadata だけ違う旧版（semver では同じ版）の見出しは、新しい変更として出さない."""
        old = self.version_dir("p", "1.0.0+b5")
        self.version_dir("p", "1.1.0", changelog="## [1.1.0]\n## [1.0.0]\n## [0.9.0]\n")
        self.install({"p": "1.0.0+b5"})
        self.read(old / "skills" / "s" / "SKILL.md")
        self.install({"p": "1.1.0"})
        out = self.prompt().stdout
        self.assertIn("## [1.1.0]", out)
        self.assertNotIn("## [1.0.0]", out)

    # --- 状態の保存 ---

    def test_prompt_without_change_does_not_rewrite_state(self):
        """知らせることが無い発言では状態ファイルを書き直さない（毎回の発言で走る）."""
        self.stale_setup()
        self.prompt()
        ino = self.state_file().stat().st_ino
        self.assertQuiet(self.prompt())
        self.assertEqual(self.state_file().stat().st_ino, ino)

    def test_compact_rearm_is_saved_without_installed_file(self):
        """installed_plugins.json が読めない回の compaction でも、通知済みを消したことは残す."""
        self.stale_setup()
        self.prompt()
        installed = self.cfg / "plugins" / "installed_plugins.json"
        saved = installed.read_text()
        installed.unlink()
        self.assertQuiet(self.compact())
        installed.write_text(saved)
        self.assertIn("1.0.0 → 1.1.0", self.prompt().stdout)


if __name__ == "__main__":
    unittest.main()

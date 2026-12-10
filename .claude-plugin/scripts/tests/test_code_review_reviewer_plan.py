#!/usr/bin/env python3
"""reviewer の構成の決定と起動前の検算（`code-review/scripts/plan-reviewers.sh` / `lib/reviewer_plan.py`）の回帰テスト（GitHub issue #351）.

self-review が triage-guide の構成の規則を LLM の数え上げで適用し、当時の effort high の上限 6 を 5 と数え、
仕様ソースがあるのに spec-compliance より security を先に取った。起動前の検算も同じ LLM が回すので止まらなかった。
構成は script が決め、確定したテーブルは check が突き合わせる。

- 定数は triage-guide の表の複製なので、期待値は表を読んで作る（lib の値から作らない / testing-pitfalls）
- 上限は実行時 effort によらない固定値（2026-12-10 決定 / GitHub issue #655）。`--effort` は受け付けない
- 割り当てと検算は純関数を直接呼ぶ。仕様ソースの検出と終了コードは CLI 越しに見る（CLI の出力に出ない `_frontmatter` / `_pr_body` / `_body_after_frontmatter` の戻り値だけは直接呼ぶ）

実行:
  python3 .claude-plugin/scripts/run-tests.py
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_code_review_scripts import PLUGIN, ScriptTestBase

sys.path.insert(0, str(PLUGIN / "scripts" / "lib"))

import reviewer_plan as rp  # noqa: E402

GUIDE = PLUGIN / "references" / "triage-guide.md"
PLAN = PLUGIN / "scripts" / "plan-reviewers.sh"
TRIAGE = PLUGIN / "scripts" / "triage-signals.sh"


def _guide_lines() -> list[str]:
    return GUIDE.read_text(encoding="utf-8").splitlines()


def _section(title: str) -> list[str]:
    lines = _guide_lines()
    start = lines.index(title)
    level = title.split(" ")[0]
    out = []
    for line in lines[start + 1:]:
        if line.startswith("#") and len(line.split(" ")[0]) <= len(level):
            break
        out.append(line)
    return out


def _keys_in_order(text: str) -> list[str]:
    """text に現れる観点キーを出現順に（長いキーを先に当てて部分一致を避ける）."""
    keys = sorted(rp.FOCUS_KEYS, key=len, reverse=True)
    pat = re.compile("|".join(re.escape(k) for k in keys))
    seen = []
    for m in pat.finditer(text):
        if m.group(0) not in seen:
            seen.append(m.group(0))
    return seen


SECTION_7 = "## 7. 最小保証とフェーズ上限（固定上限の正本。実効上限は `### 6.2` との min）"
DESIGN_BUNDLE_LINE = "- **設計バンドル（常時）**"


class GuideTableTest(unittest.TestCase):
    """lib の定数は triage-guide の表の複製。表だけ直すと plan が古い値で構成し続ける."""

    def test_fixed_caps_match_section_7_table(self):
        rows = {}
        for line in _section(SECTION_7):
            cols = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cols) == 2 and cols[0] in ("explorer", "reviewer", "specialist"):
                rows[cols[0]] = int(re.match(r"\d+", cols[1]).group(0))
        self.assertEqual(rows, rp.CAP)

    def test_size_caps_match_section_6_2_table(self):
        got = {}
        for line in _section("### 6.2 規模キャップ"):
            cols = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cols) == 5 and cols[0] in ("small", "medium", "large"):
                got[cols[0]] = [None if c == "キャップなし" else int(c) for c in cols[2:]]
        self.assertEqual(set(got), {"small", "medium", "large"})
        for tier, (explorer, reviewer, specialist) in got.items():
            self.assertEqual(rp.SIZE_CAP["explorer"][tier], explorer, tier)
            self.assertEqual(rp.SIZE_CAP["reviewer"][tier], reviewer, tier)
            self.assertEqual(rp.SIZE_CAP["specialist"][tier], specialist, tier)

    def test_solo_order_matches_section_4(self):
        line = next(l for l in _guide_lines() if l.startswith("- **単独維持の観点が上限に収まらないときの順**"))
        head = line.split("→ 残りは束ねる")[0]
        self.assertEqual(tuple(_keys_in_order(head)), rp.SOLO_ORDER)

    def test_solo_set_matches_section_7(self):
        line = next(l for l in _guide_lines() if "は束ねず単独を維持" in l)
        m = re.search(r"\*\*([^*]+) は束ねず単独を維持\*\*", line)
        self.assertIsNotNone(m, line)
        self.assertEqual(set(_keys_in_order(m.group(1))), set(rp.SOLO))
        self.assertIn("1 体あたり %d 観点まで" % rp.BUNDLE_MAX, line)

    def test_design_bundle_matches_section_7(self):
        line = next(l for l in _guide_lines() if l.lstrip().startswith(DESIGN_BUNDLE_LINE))
        head = line.split("のうち起動条件")[0]
        self.assertEqual(set(_keys_in_order(head)), set(rp.DESIGN))
        self.assertIn("この束ねだけは %d 観点まで" % rp.DESIGN_BUNDLE_MAX, line)

    def test_focus_vocabulary_matches_section_3_table(self):
        keys = set()
        for line in _section("### reviewer の観点判定"):
            m = re.match(r"\| ([a-z][a-z-]+) \|", line)
            if m:
                keys.add(m.group(1))
        self.assertEqual(keys, set(rp.FOCUS_KEYS))
        # 束ねる順と単独維持で語彙を過不足なく覆う（どちらにも無い観点は割り当てられずに消える）
        self.assertEqual(sorted(rp.ADJACENCY + rp.SOLO_ORDER), sorted(rp.FOCUS_KEYS))


def plan(tier="large", activated=(), spec=False, **kw):
    return rp.compute_plan(tier, activated=list(activated),
                           spec_sources=[("issue-file", "/x")] if spec else [], **kw)


def rows(p):
    return [tuple(r["keys"]) for r in p["rows"]]


def dropped(p):
    return {d["key"]: d["reason"] for d in p["dropped"]}


def as_table(p):
    out = ["reviewer\t%s\t%s\t%s" % (r["id"], r["kind"], ",".join(r["keys"])) for r in p["rows"]]
    out += ["piggyback\t%s\t%s" % (x["id"], x["key"]) for x in p["piggyback"]]
    out += ["dropped\t%s\t%s" % (d["key"], d["reason"]) for d in p["dropped"]]
    return out


# 設計バンドルに入らない束ねの観点（ADJACENCY の順のまま）
ND = tuple(k for k in rp.ADJACENCY if k not in rp.DESIGN)


def check(p, lines):
    return [rule for rule, _ in rp.check_table(p, *rp.parse_table(lines))]


class ComputePlanTest(unittest.TestCase):
    def test_issue_351_large_with_spec_source_uses_four_and_keeps_spec(self):
        p = plan(activated=["security", "error-handling", "comment-accuracy", "test-quality"], spec=True)
        self.assertEqual(p["reviewer_cap"], 4)
        self.assertEqual(p["cap_source"], "fixed")
        self.assertEqual(rows(p), [("bug-detection",), ("claude-md-compliance",),
                                   ("spec-compliance",), ("security",)])
        self.assertEqual(set(dropped(p).values()), {"overflow"})

    def test_no_spec_source_means_no_spec_row_and_adding_one_brings_it(self):
        without = plan(activated=["security"])
        self.assertNotIn(("spec-compliance",), rows(without))
        self.assertIn(("spec-compliance",), rows(plan(activated=["security"], spec=True)))

    def test_small_tier_takes_spec_before_security(self):
        p = plan("small", activated=["security"], spec=True)
        self.assertEqual(rows(p), [("bug-detection",), ("claude-md-compliance",), ("spec-compliance",)])
        self.assertEqual(dropped(p), {"security": "size-cap"})
        self.assertEqual(p["cap_source"], "size")
        self.assertEqual(rows(plan("small", activated=["security"]))[2], ("security",))

    def test_large_never_reports_size_cap(self):
        many = [k for k in rp.FOCUS_KEYS if k != "spec-compliance"]
        self.assertNotIn("size-cap", dropped(plan("large", activated=many, spec=True)).values())

    def test_unknown_tier_applies_no_size_cap(self):
        p = plan("unknown", activated=["security", "error-handling"])
        self.assertIsNone(p["size_cap"])
        self.assertEqual(p["reviewer_cap"], 4)

    def test_cap_source_is_size_only_where_the_tier_cap_is_below_the_fixed_cap(self):
        """規模キャップ（small 3 / medium 5）が固定上限 4 を下回るのは small だけ."""
        got = {tier: (plan(tier)["cap_source"], plan(tier)["reviewer_cap"]) for tier in rp.SIZE_TIERS}
        self.assertEqual(got, {"small": ("size", 3), "medium": ("fixed", 4),
                               "large": ("fixed", 4), "unknown": ("fixed", 4)})

    def test_design_bundle_is_always_used(self):
        act = ["layer-responsibility", "cross-cutting", "type-design", "pattern-consistency"]
        p = plan("large", activated=act)
        self.assertIn(("layer-responsibility", "cross-cutting", "type-design", "pattern-consistency"), rows(p))
        self.assertEqual([r["kind"] for r in p["rows"] if len(r["keys"]) == 4], ["design"])
        # layer-responsibility は設計バンドルに入り、単独の行にならない
        p = plan("large", activated=["layer-responsibility", "cross-cutting"])
        self.assertEqual(rows(p)[2:], [("layer-responsibility", "cross-cutting")])
        self.assertNotIn(("layer-responsibility",), rows(p))

    def test_single_design_focus_is_its_own_reviewer(self):
        self.assertIn(("cross-cutting",), rows(plan("large", activated=["cross-cutting"])))
        self.assertIn(("layer-responsibility",), rows(plan("large", activated=["layer-responsibility"])))

    def test_bundle_absorbs_up_to_s_plus_remaining_times_three(self):
        # 単独 2 観点（最小保証）: 2 + (4 - 2) × 3 = 8 観点まで
        p = plan(activated=ND[:6])
        self.assertEqual(dropped(p), {})
        p = plan(activated=ND[:7])
        self.assertEqual(list(dropped(p).values()), ["overflow"])
        # 単独 3 観点（security も起動）なら 3 + 1 × 3 = 6 観点まで
        p = plan(activated=["security"] + list(ND[:3]))
        self.assertEqual(dropped(p), {})
        p = plan(activated=["security"] + list(ND[:4]))
        self.assertEqual(list(dropped(p).values()), ["overflow"])

    def test_bundles_split_evenly_in_adjacency_order(self):
        p = plan(activated=ND[:4])
        self.assertEqual(rows(p)[2:], [tuple(ND[:2]), tuple(ND[2:4])])

    def test_reason_splits_size_cap_from_fixed_cap_and_overflow(self):
        # medium の帯（5）は固定上限 4 を下回らないので、規模で落ちたものは無い。設計バンドルの観点は fixed-cap
        p = plan("medium", activated=["security", "cross-cutting", "error-handling"], spec=True)
        self.assertEqual(dropped(p), {"cross-cutting": "fixed-cap", "error-handling": "overflow"})
        # small の帯（3 は 4 未満）: 規模キャップを外せば入る観点は size-cap。外しても入らない単独維持は fixed-cap
        p = plan("small", activated=["security", "layer-responsibility", "error-handling"], spec=True)
        self.assertEqual(dropped(p), {"security": "size-cap", "layer-responsibility": "fixed-cap",
                                      "error-handling": "overflow"})

    def test_total_cap_follows_size_cap_outside_delta(self):
        # delta でない回は全体の体数も規模キャップに従う（固定上限 4 まで広げない）
        p = plan("small")
        self.assertEqual(p["reviewer_cap"], 3)
        self.assertEqual(p["reviewer_cap_total"], 3)

    def test_delta_prior_is_outside_size_cap_and_never_dropped(self):
        p = plan("small", activated=["security"], prior=["performance"], delta=True)
        self.assertIn(("performance",), rows(p))
        # 再レビューの回は規模キャップを掛けない（GitHub issue #638）
        self.assertEqual(p["reviewer_cap"], 4)
        self.assertEqual(p["reviewer_cap_total"], 4)
        self.assertIn(("security",), rows(p))
        # 固定上限を超える前回の対象は相乗りになる
        many = list(rp.ADJACENCY[:6])
        p = plan("small", spec=True, prior=many, delta=True)
        self.assertEqual(len(p["rows"]), 4)
        self.assertEqual({x["key"] for x in p["piggyback"]}, set(many) - {k for r in rows(p) for k in r})
        self.assertFalse(set(many) & set(dropped(p)))

    def test_delta_solo_prior_gets_its_own_row_instead_of_piggyback(self):
        """単独維持の観点が前回の対象のとき、規模キャップで入らなくても固定上限の内側なら専任にする（triage-guide `### 6.5`）."""
        p = plan("small", spec=True, prior=["security"], delta=True)
        self.assertIn({"id": "R4", "kind": "prior", "keys": ["security"]}, p["rows"])
        self.assertEqual(p["piggyback"], [])
        # 固定上限も埋まっていれば相乗りになる
        p = plan("small", spec=True, prior=["security"] + list(rp.ADJACENCY[:3]), delta=True)
        self.assertEqual(len(p["rows"]), 4)
        self.assertNotIn("security", dropped(p))
        # small で layer-responsibility が前回の対象なら、設計バンドルごと落とさず専任にする
        p = plan("small", spec=True, activated=["cross-cutting"], prior=["layer-responsibility"], delta=True)
        self.assertIn(("layer-responsibility",), rows(p))
        # 4 体（最小保証 2・spec・前回の対象の専任）で固定上限が埋まるので、規模ではなく固定上限で落ちる
        self.assertEqual(dropped(p), {"cross-cutting": "fixed-cap"})

    def test_delta_solo_prior_does_not_use_size_cap_slots(self):
        """単独維持の前回の対象が規模キャップの枠を使うと、delta で立った観点が押し出される（### 6.5 の「キャップの外」）."""
        p = plan("small", activated=["error-handling"], prior=["security"], delta=True)
        self.assertIn({"id": "R3", "kind": "prior", "keys": ["security"]}, p["rows"])
        self.assertIn(("error-handling",), rows(p))
        self.assertEqual(dropped(p), {})

    def test_delta_layer_prior_is_not_bundled_into_design(self):
        p = plan("medium", activated=["layer-responsibility", "cross-cutting", "type-design"],
                 prior=["layer-responsibility"], delta=True)
        self.assertIn({"id": "R3", "kind": "prior", "keys": ["layer-responsibility"]}, p["rows"])
        self.assertIn(("cross-cutting", "type-design"), rows(p))

    def test_non_delta_design_prior_stays_in_the_design_bundle(self):
        """通常の回の前回の対象は専任にしない。設計バンドルの観点はバンドルに入ったまま."""
        p = plan("large", activated=["cross-cutting", "type-design"], prior=["type-design"])
        self.assertEqual(rows(p)[2:], [("cross-cutting", "type-design")])
        self.assertEqual(p["piggyback"], [])

    def test_spare_counts_only_rows_outside_prior(self):
        # 上限 4 を最小保証 2・security・前回の対象の専任で使い切る。専任でない行は 3 なので、
        # reviewer_cap だけで数えると spare=1 になる
        p = plan("small", activated=["security"], prior=["performance"], delta=True)
        self.assertEqual(rp.render_plan(p).count("\nspare=0\n"), 1)

    def test_prior_on_full_scope_piggybacks_instead_of_dropping(self):
        p = plan("small", activated=["security"], spec=True, prior=["security"])
        self.assertNotIn("security", dropped(p))
        self.assertEqual([x["key"] for x in p["piggyback"]], ["security"])

    def test_rereview_and_delta_skip_size_cap(self):
        """修正を確かめる再レビューの回は帯で体数を下げない。固定上限だけを掛ける（GitHub issue #638）."""
        many = ["security", "error-handling", "test-quality", "performance"]
        for kw in ({"delta": True}, {"rereview": True}):
            for tier in ("small", "medium"):
                p = plan(tier, activated=many, spec=True, **kw)
                self.assertIsNone(p["size_cap"], (kw, tier))
                self.assertEqual(p["reviewer_cap"], 4, (kw, tier))
                self.assertEqual(p["cap_source"], "fixed", (kw, tier))
                self.assertNotIn("size-cap", dropped(p).values(), (kw, tier))
                self.assertEqual(p["explorer_cap"], rp.CAP["explorer"], (kw, tier))
        # 対: 初回（再レビューでない）の small は規模キャップが掛かる
        p = plan("small", activated=many, spec=True)
        self.assertEqual(p["size_cap"], 3)
        self.assertEqual(p["cap_source"], "size")
        self.assertIn("size-cap", dropped(p).values())

    def test_rereview_renders_and_keeps_focus_scope(self):
        p = plan("small", activated=["security"], rereview=True)
        self.assertIn("\nrereview=1\n", rp.render_plan(p))
        self.assertIn("\nrereview=0\n", rp.render_plan(plan("small")))
        p = plan("small", focus=["security"], rereview=True)
        self.assertEqual(p["scope"], "focus")
        self.assertEqual(p["cap_source"], "scope")

    def test_focus_scope_skips_size_cap_and_min_guarantee(self):
        p = plan("small", focus=["security", "performance", "error-handling", "config"])
        self.assertIsNone(p["size_cap"])
        self.assertFalse(p["min_guarantee"])
        self.assertEqual(p["cap_source"], "scope")
        self.assertNotIn(("bug-detection",), rows(p))

    def test_focus_and_exclude_scope_skip_size_cap_for_explorer_and_specialist(self):
        """--focus / --exclude の回は explorer / specialist にも規模キャップを掛けない（GitHub issue #509）."""
        for scope in ({"focus": ["security"]}, {"exclude": ["config"]}):
            p = plan("small", **scope)
            self.assertEqual((p["explorer_cap"], p["specialist_cap"]),
                             (rp.CAP["explorer"], rp.CAP["specialist"]), scope)

    def test_full_scope_keeps_size_cap_for_explorer_and_specialist(self):
        got = {tier: (plan(tier)["explorer_cap"], plan(tier)["specialist_cap"]) for tier in ("small", "medium", "large")}
        self.assertEqual(got, {"small": (0, 1), "medium": (2, 2), "large": (2, 3)})

    def test_exclude_scope_keeps_prior(self):
        p = plan("large", activated=["security"], exclude=["security", "error-handling"], prior=["error-handling"])
        self.assertEqual(p["excluded"], ["security"])
        self.assertIn(("error-handling",), rows(p))

    def test_out_of_vocab_focus_is_reported_not_fatal(self):
        p = plan(focus=["security", "migration-safety", "md-polish"])
        self.assertEqual(p["out_of_vocab"], ["migration-safety"])

    def test_out_of_vocab_only_focus_does_not_fall_back_to_full(self):
        """語彙外の値だけの --focus は、規模で絞った全体レビューにしない（reviewer 0 体 / GitHub issue #388）."""
        p = plan("small", focus=["migration-safety"])
        self.assertEqual((p["scope"], p["cap_source"], rows(p)), ("focus", "scope", []))
        self.assertEqual(p["out_of_vocab"], ["migration-safety"])
        self.assertFalse(p["min_guarantee"])
        # 前回の対象は絞り込みの外なので残る
        p = plan("small", focus=["migration-safety"], prior=["security"], delta=True)
        self.assertEqual(rows(p), [("security",)])

    def test_out_of_vocab_only_exclude_stays_full(self):
        """語彙外の値だけの --exclude は外す観点が無いので、引数なしと同じ全体の回（規模キャップあり / GitHub issue #535）.

        --focus（#388）と逆の扱い。self-review step-1.md の絞り込みの定義がこの値を前提にしている。
        """
        p = plan("small", exclude=["migration-safety"])
        base = plan("small")
        self.assertEqual((p["scope"], p["cap_source"], p["reviewer_cap"], p["explorer_cap"]),
                         ("full", "size", 3, 0))
        self.assertEqual(rows(p), rows(base))
        self.assertEqual((p["out_of_vocab"], p["excluded"]), (["migration-safety"], []))
        # 語彙内の観点が 1 つでも残れば絞り込み（規模キャップの外）
        p = plan("small", exclude=["migration-safety", "security"])
        self.assertEqual((p["scope"], p["cap_source"], p["reviewer_cap"]), ("exclude", "scope", 4))

    def test_non_focus_values_alone_are_not_a_narrowing(self):
        """md-polish / design-review だけの --focus は観点の指定ではないので、引数なしと同じ全体レビュー."""
        p = plan("small", focus=["md-polish", "design-review"])
        self.assertEqual((p["scope"], p["out_of_vocab"]), ("full", []))
        self.assertIn(("bug-detection",), rows(p))

    def test_plan_carries_no_effort_keys(self):
        """実行時 effort は構成に効かないので、plan の出力にも載せない（GitHub issue #655）."""
        p = plan()
        for key in ("effort", "effort_source", "effort_cap", "redundant_pairs"):
            self.assertNotIn(key, p)
        self.assertNotIn("effort", rp.render_plan(p))

    def test_single_key_chunk_of_a_bundle_split_is_solo(self):
        """束ねを均等に割って 1 観点だけの塊ができたら、その行は solo（束ねと書かない）."""
        p = plan(activated=ND[:3])
        self.assertEqual([(r["kind"], tuple(r["keys"])) for r in p["rows"][2:]],
                         [("bundle", tuple(ND[:2])), ("solo", (ND[2],))])

    def test_piggyback_goes_to_the_row_with_the_nearest_key(self):
        a = rp.ADJACENCY
        rows_ = [["solo", ["bug-detection"]], ["solo", [a[0]]], ["solo", [a[3]]]]
        self.assertEqual(rp._piggyback_target(rows_, a[4]), 2)
        # 距離が同じ（a[1] から a[0] と a[2] へ 1 ずつ）なら先の行
        self.assertEqual(rp._piggyback_target([["solo", [a[0]]], ["solo", [a[2]]]], a[1]), 0)
        self.assertEqual(rp._piggyback_target([["solo", ["bug-detection"]]], a[1]), 0)

    def test_min_guarantee_needs_both_keys_in_focus_and_none_excluded(self):
        # triage-guide `## 7` の最小保証の 2 観点
        both = ["bug-detection", "claude-md-compliance"]
        self.assertTrue(plan(focus=both)["min_guarantee"])
        for k in both:
            self.assertFalse(plan(focus=[k, "security"])["min_guarantee"], k)
            self.assertFalse(plan(exclude=[k])["min_guarantee"], k)
        self.assertTrue(plan(exclude=["security"])["min_guarantee"])

    def test_render_writes_none_and_booleans_as_digits(self):
        text = rp.render_plan(plan("large"))
        for line in ("size_cap=none", "delta=0", "min_guarantee=1"):
            self.assertIn("\n%s\n" % line, text)
        self.assertIn("\ndelta=1\n", rp.render_plan(plan("large", delta=True)))


class CheckTableTest(unittest.TestCase):
    CASES = [
        ("large", dict(activated=["security", "error-handling", "comment-accuracy"], spec=True)),
        ("small", dict(activated=["security", "cross-cutting", "type-design"], spec=True)),
        ("large", dict(activated=["layer-responsibility", "cross-cutting"] + list(rp.ADJACENCY))),
        ("medium", dict(activated=list(rp.ADJACENCY), spec=True)),
        ("small", dict(activated=["security"], spec=True, prior=["performance"], delta=True)),
        ("small", dict(focus=["security", "performance"])),
    ]

    def test_plan_output_always_passes(self):
        for tier, kw in self.CASES:
            p = plan(tier, **kw)
            self.assertEqual(check(p, as_table(p)), [], (tier, kw))

    def test_plan_output_passes_across_the_grid(self):
        """新しい check の規則が plan 自身の出力を NG にしないこと。帯 × delta × 範囲 × 前回の対象を総当たりする."""
        act = ["security", "layer-responsibility", "cross-cutting", "error-handling", "config", "ui-quality"]
        priors = ([], ["security"], ["layer-responsibility"], ["cross-cutting", "performance"], ["bug-detection"])
        scopes = ({}, {"focus": ["security", "type-design"]}, {"exclude": ["error-handling"]})
        for tier in rp.SIZE_TIERS:
            for delta in (False, True):
                for prior in priors:
                    for scope in scopes:
                        for spec in (False, True):
                            p = plan(tier, activated=act, spec=spec, prior=prior, delta=delta, **scope)
                            if not p["rows"]:
                                continue
                            key = (tier, delta, prior, scope, spec)
                            self.assertEqual(check(p, as_table(p)), [], key)

    def test_issue_351_table_is_stopped(self):
        p = plan(activated=["security", "error-handling", "comment-accuracy"], spec=True)
        table = ["reviewer\tR1\tsolo\tbug-detection", "reviewer\tR2\tsolo\tclaude-md-compliance",
                 "reviewer\tR3\tsolo\tsecurity", "reviewer\tR4\tbundle\terror-handling,comment-accuracy",
                 "dropped\tspec-compliance\tsize-cap"]
        got = check(p, table)
        self.assertIn("spec-missing", got)
        self.assertIn("unaccounted", got)

    def test_over_cap(self):
        p = plan("small", activated=["security"])
        extra = as_table(p) + ["reviewer\tR4\tsolo\tsecurity"]
        self.assertIn("over-cap", check(p, [l for l in extra if not l.startswith("dropped")]))

    def test_min_guarantee(self):
        p = plan(activated=["security"])
        table = [l for l in as_table(p) if not l.endswith("\tbug-detection")]
        self.assertIn("min-guarantee", check(p, table))

    def test_solo_bundled_and_design_exception(self):
        p = plan(activated=["security", "error-handling"])
        table = ["reviewer\tR1\tsolo\tbug-detection", "reviewer\tR2\tsolo\tclaude-md-compliance",
                 "reviewer\tR3\tbundle\tsecurity,error-handling"]
        self.assertIn("solo-bundled", check(p, table))
        # 設計バンドルの中の layer-responsibility は束ねてよい
        design = plan("large", activated=["layer-responsibility", "cross-cutting"])
        self.assertEqual(check(design, as_table(design)), [])
        # 設計バンドルの外の観点と束ねた layer-responsibility は止める
        p = plan("large", activated=["layer-responsibility", "error-handling"])
        bundled = ["reviewer\tR1\tsolo\tbug-detection", "reviewer\tR2\tsolo\tclaude-md-compliance",
                   "reviewer\tR3\tdesign\tlayer-responsibility,error-handling"]
        self.assertIn("solo-bundled", check(p, bundled))

    def test_over_bundled(self):
        p = plan(activated=list(ND[:4]))
        table = ["reviewer\tR1\tsolo\tbug-detection", "reviewer\tR2\tsolo\tclaude-md-compliance",
                 "reviewer\tR3\tbundle\t" + ",".join(ND[:4])]
        self.assertIn("over-bundled", check(p, table))

    def test_redundant_pair_is_never_allowed(self):
        """冗長ペアは起動しない（GitHub issue #655）。plan の行を重ねた行は 2 つの規則で止まる."""
        p = plan("large", activated=["security"])
        table = as_table(p) + ["reviewer\tR9\tsolo\tbug-detection"]
        self.assertEqual(check(p, table), ["redundant-not-allowed", "not-plan-row"])

    def test_not_in_plan_and_unknown_focus(self):
        p = plan(activated=["security"])
        self.assertIn("not-in-plan", check(p, as_table(p) + ["reviewer\tR9\tsolo\tperformance"]))
        self.assertIn("unknown-focus", check(p, as_table(p) + ["reviewer\tR9\tsolo\tperf"]))

    def test_wrong_reason(self):
        p = plan("small", activated=["security"], spec=True)
        table = [l.replace("size-cap", "fixed-cap") for l in as_table(p)]
        self.assertIn("wrong-reason", check(p, table))

    def test_rebundled_table_with_fewer_rows_is_stopped(self):
        """#351 の「上限を少なく数えた」形: 単独維持は落とさず、束ね直して体数を減らした構成."""
        p = plan(activated=ND[:2])
        self.assertEqual(len(p["rows"]), 4)
        table = [l for l in as_table(p) if not l.endswith("\t" + ND[0]) and not l.endswith("\t" + ND[1])]
        table.append("reviewer\tR3\tbundle\t%s,%s" % ND[:2])
        self.assertIn("not-plan-row", check(p, table))
        table[-1] = "reviewer\tR3\tsolo\t%s,%s" % ND[:2]
        self.assertIn("not-plan-row", check(p, table))

    def test_dropped_focus_cannot_be_revived_as_prior_or_piggyback(self):
        """落とした観点を prior の行や相乗りで書き足すと規模キャップと単独維持を越えられる（#351 の書き換え）."""
        p = plan("small", activated=["security", "error-handling"], spec=True, prior=["performance"], delta=True)
        self.assertEqual(dropped(p), {"error-handling": "overflow"})
        fake_prior = [l for l in as_table(p) if not l.startswith("dropped\terror")] + ["reviewer\tR9\tprior\terror-handling"]
        got = check(p, fake_prior)
        self.assertIn("bad-prior", got)
        self.assertIn("dropped-revived", got)
        fake_pig = [l for l in as_table(p) if not l.startswith("dropped\terror")] + ["piggyback\tR1\terror-handling"]
        got = check(p, fake_pig)
        self.assertIn("bad-piggyback", got)
        self.assertIn("dropped-revived", got)

    def test_prior_row_must_stay_solo(self):
        p = plan("large", activated=["security"], prior=["performance", "config"], delta=True)
        table = [l for l in as_table(p) if "\tprior\t" not in l] + ["reviewer\tR9\tbundle\tperformance,config"]
        self.assertIn("bad-prior", check(p, table))

    def test_table_without_reviewer_rows_is_a_usage_error(self):
        with self.assertRaises(rp.UsageError):
            rp.parse_table(["dropped\tsecurity\tsize-cap"])


class CallerResidueTest(unittest.TestCase):
    """`--effort` は plan-reviewers.sh / prior-fixes.sh から消した（GitHub issue #655）。allow_abbrev=False なので
    呼び出し側の md に残った `--effort` は実行時に exit 2 で落ちるが、md は実行されるまで誰も気づかない.

    見るのはスクリプト名から同じコード（行内コードの 1 区間・フェンスの中）に続く `--effort` だけ。
    「`prior-fixes.sh` は `--effort` を受けない」のような散文はバッククォートで区間が切れるので拾わない。
    """

    PAT = re.compile(r"(?:plan-reviewers|prior-fixes)\.sh\b[^`\n]*?--effort\b")

    def test_pattern_catches_invocations_but_not_prose(self):
        hit = ['bash "${CLAUDE_PLUGIN_ROOT}/scripts/plan-reviewers.sh" plan --effort "${CLAUDE_EFFORT}" --size-tier x',
               "`prior-fixes.sh rerun-state [--since <tree>] [--effort <effort>]`"]
        miss = ["`prior-fixes.sh` の上限は固定。`--effort` は受けない",
                'bash "${CLAUDE_PLUGIN_ROOT}/scripts/plan-reviewers.sh" plan --size-tier x']
        self.assertEqual([bool(self.PAT.search(l)) for l in hit + miss], [True, True, False, False])

    def test_no_caller_passes_effort_to_plan_or_prior_fixes(self):
        hits = []
        for top in ("skills", "references"):
            for md in sorted((PLUGIN / top).rglob("*.md")):
                # 行末の `\` で続けたコマンドは 1 行として読む（行番号は続けた先頭の行）
                start, buf = 0, ""
                for n, line in enumerate(md.read_text(encoding="utf-8").splitlines(), 1):
                    if not buf:
                        start = n
                    if line.endswith("\\"):
                        buf += line[:-1] + " "
                        continue
                    if self.PAT.search(buf + line):
                        hits.append("%s:%d" % (md.relative_to(PLUGIN), start))
                    buf = ""
        self.assertEqual(hits, [])


class PlanCliTest(ScriptTestBase):
    def _env(self, **extra: str) -> dict[str, str]:
        return super()._env(**{"CLAUDE_CODE_SESSION_ID": "s1", **extra})

    def git(self, *args: str, cwd=None) -> None:
        subprocess.run(["git", *args], cwd=cwd or self.root, check=True, capture_output=True, env=self._env())

    def write(self, rel: str, body: str, root=None) -> None:
        p = (root or self.root) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")

    def cli(self, *args: str, stdin: str = "", cwd=None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["bash", str(PLAN), *args], cwd=cwd or self.root, input=stdin,
                              capture_output=True, text=True, env=self._env(), timeout=60)

    def sources(self, out: str) -> list[str]:
        return [l.split("\t")[1] for l in out.splitlines() if l.startswith("spec_source\t")]

    def test_rereview_flag_lifts_size_cap(self):
        """`--rereview` を CLI から渡せる。渡すと small の帯でも規模キャップが外れる（GitHub issue #638）."""
        r = self.cli("plan", "--size-tier", "small", "--rereview")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("\nrereview=1\n", r.stdout)
        self.assertIn("\ncap_source=fixed\n", r.stdout)
        r = self.cli("plan", "--size-tier", "small")
        self.assertIn("\nrereview=0\n", r.stdout)
        self.assertIn("\ncap_source=size\n", r.stdout)

    def test_session_context_counts_only_when_branch_matches(self):
        self.git("checkout", "-q", "-b", "feat/x")
        self.write(".claude/session-context.md", "---\nbranch: feat/x\nissue_id: CP-1\n---\n")
        r = self.cli("plan", "--size-tier", "large")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.sources(r.stdout), ["session-context"])
        self.assertIn("reviewer\tR3\tsolo\tspec-compliance", r.stdout)
        self.write(".claude/session-context.md", "---\nbranch: feat/other\n---\n")
        r = self.cli("plan", "--size-tier", "large")
        self.assertEqual(self.sources(r.stdout), ["none"])
        self.assertNotIn("spec-compliance", r.stdout)

    def test_feature_dev_minimal_session_context_is_not_a_spec_source(self):
        """`/feature-dev` の直接起動で feature-dev が書く最小形（branch と work_mode だけ）は数えない（GitHub issue #574）.

        数えると、仕様の無い回にも spec-compliance が起動する。issue_id か本文があれば今までどおり数える.
        """
        self.git("checkout", "-q", "-b", "feat/x")
        minimal = "---\nshared_state_type: session\nproducer: feature-dev\nbranch: feat/x\nwork_mode: feature-dev\n---\n"
        for text, expected in ((minimal, ["none"]), (minimal + "\n  \n", ["none"]),
                               (minimal + "# 設計判断\n- x\n", ["session-context"]),
                               # 閉じの `---` が無い frontmatter は本文を持たない
                               (minimal[:-len("---\n")], ["none"]),
                               (minimal.replace("work_mode", "issue_id: CP-1\nwork_mode"), ["session-context"])):
            with self.subTest(text=text):
                self.write(".claude/session-context.md", text)
                r = self.cli("plan", "--size-tier", "large")
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.sources(r.stdout), expected)
                self.assertEqual("spec-compliance" in r.stdout, expected != ["none"])

    def test_issue_file_found_from_session_context_issue_id(self):
        """ブランチ名に Issue ID が無くても（GitHub の番号で切ったブランチ）、一致した session-context の issue_id で探す."""
        self.git("checkout", "-q", "-b", "fix/351-x")
        self.write(".claude/session-context.md", "---\nbranch: fix/351-x\nissue_id: CP-9\n---\n")
        self.write(".claude/indie/cp/issues/CP-9.md", "# CP-9\n")
        r = self.cli("plan", "--size-tier", "large")
        self.assertEqual(self.sources(r.stdout), ["session-context", "issue-file"])

    def test_issue_file_found_from_worktree_in_main_checkout(self):
        self.write(".gitignore", ".claude/\nwt/\n")
        self.git("add", ".gitignore")
        self.git("commit", "-q", "-m", "ignore")
        self.write(".claude/indie/cp/issues/CP-1.md", "# CP-1\n")
        self.write(".claude/indie/cp/issues/CP-2.md", "# CP-2\n")
        self.git("worktree", "add", "-q", "-b", "feat/CP-1-x", str(self.root / "wt"))
        r = self.cli("plan", "--size-tier", "large", cwd=self.root / "wt")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = [l for l in r.stdout.splitlines() if l.startswith("spec_source\t")]
        self.assertEqual(len(lines), 1, r.stdout)
        self.assertTrue(lines[0].endswith("/.claude/indie/cp/issues/CP-1.md"), lines)

    def test_missing_spec_path_is_reported(self):
        r = self.cli("plan", "--size-tier", "large", "--spec", "nope/spec.md")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("spec_missing\tnope/spec.md", r.stdout)
        self.assertNotIn("spec-compliance", r.stdout)
        self.write("features/a/spec.md", "Feature: a\n")
        r = self.cli("plan", "--size-tier", "large", "--spec", "features/a/spec.md")
        self.assertEqual(self.sources(r.stdout), ["spec"])

    def test_spec_source_argument(self):
        r = self.cli("plan", "--size-tier", "large", "--spec-source", "pr-issue:#12")
        self.assertIn("spec_source\tpr-issue\t#12", r.stdout)
        self.assertEqual(self.cli("plan", "--size-tier", "large",
                                  "--spec-source", "wiki:x").returncode, 2)

    def test_usage_errors_exit_2(self):
        for args in (["--effort", "${CLAUDE_EFFORT}", "--size-tier", "large"],
                     ["--size-tier", "huge"],
                     ["--size-tier", "large", "--activated", "perf"],
                     ["--size-tier", "large", "--activated", "spec-compliance"],
                     ["--size-tier", "large", "--focus", "security", "--exclude", "config"],
                     ["--size-tier", "large", "--plan-file", "/tmp/x.json"],
                     ["--size-tier", "large", "--branch=feat/CP-1"],
                     ["--size-tier", "large", "--diff-file", "/tmp/x.diff"],
                     ["--size-tier", "large", "--pr-context=/tmp/x.md"],
                     ["--size-tier", "large", "--spec-source", "repo-spec-touched:docs/a.md"],
                     ["--size-tier", "large", "--plan-f", "/tmp/x.json"]):
            r = self.cli("plan", *args)
            self.assertEqual(r.returncode, 2, (args, r.stdout))
            self.assertIn("FATAL", r.stderr)

    def test_effort_argument_is_rejected(self):
        """`--effort` は消した引数。残った呼び出しは黙って通さず exit 2 で落とす（GitHub issue #655）."""
        for args in (["--effort", "medium"], ["--effort=high"], ["--eff", "high"]):
            r = self.cli("plan", "--size-tier", "large", *args)
            self.assertEqual(r.returncode, 2, (args, r.stdout))
            self.assertIn("FATAL", r.stderr, args)
            self.assertNotIn("reviewer\t", r.stdout, args)
        self.assertEqual(self.cli("plan", "--size-tier", "large").returncode, 0)

    # ---- repo の仕様書（GitHub issue #352） ----

    def triage(self) -> None:
        t = subprocess.run(["bash", str(TRIAGE), "--base", "HEAD"], cwd=self.root, capture_output=True,
                           text=True, env=self._env(), timeout=60)
        self.assertEqual(t.returncode, 0, t.stderr)

    def plan(self, *extra: str) -> subprocess.CompletedProcess[str]:
        r = self.cli("plan", "--size-tier", "large", *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def source_lines(self, out: str) -> list[tuple[str, str]]:
        return [tuple(l.split("\t")[1:3]) for l in out.splitlines() if l.startswith("spec_source\t")]

    def test_touched_spec_doc_alone_launches_spec_compliance(self):
        """diff が仕様書を触っただけで（他の仕様ソースが無くても）spec-compliance を単独で起動する（利用者決定）."""
        self.write("docs/a.md", "# a\n")
        self.git("add", "docs/a.md")
        self.triage()
        r = self.plan()
        self.assertEqual(self.source_lines(r.stdout), [("repo-spec-touched", str(self.root / "docs/a.md"))])
        self.assertIn("\tsolo\tspec-compliance", r.stdout)
        ok = self.cli("check", stdin=r.stdout)
        self.assertEqual(ok.returncode, 0, ok.stdout)
        ng = self.cli("check", stdin="\n".join(l for l in r.stdout.splitlines() if "spec-compliance" not in l))
        self.assertEqual(ng.returncode, 1)
        self.assertIn("spec-missing", ng.stdout)

    def test_non_spec_changes_stay_silent(self):
        """README・CLAUDE.md・CHANGELOG・コードだけの diff では仕様ソースが増えない."""
        for rel in ("README.md", "CLAUDE.md", "CHANGELOG.md", "src/docs/a.ts", "design-notes/x.md"):
            self.write(rel, "x\n")
        self.git("add", "-A")
        self.triage()
        r = self.plan()
        self.assertEqual(self.sources(r.stdout), ["none"])
        self.assertNotIn("spec-compliance", r.stdout)

    def test_no_diff_file_stays_silent(self):
        """triage-signals.sh を通らずに plan だけ呼んだ回（diff ファイルが無い）も、これまでどおり none."""
        self.write("docs/a.md", "# a\n")
        r = self.plan()
        self.assertEqual(self.sources(r.stdout), ["none"])

    def test_spec_doc_mentioned_by_issue_file(self):
        self.git("checkout", "-q", "-b", "feat/CP-3-x")
        self.write("docs/spec.md", "# spec\n")
        self.write("docs/other.md", "# other\n")
        self.write(".claude/indie/cp/issues/CP-3.md", "# CP-3\n仕様: `docs/spec.md` と README.md\n")
        r = self.plan()
        self.assertEqual(self.source_lines(r.stdout), [
            ("issue-file", str(self.root / ".claude/indie/cp/issues/CP-3.md")),
            ("repo-spec-ref", str(self.root / "docs/spec.md"))])

    def test_unmatched_session_context_mentions_are_ignored(self):
        """branch が一致しない session-context は仕様ソースではないので、その言及も拾わない."""
        self.git("checkout", "-q", "-b", "feat/x")
        self.write("docs/a.md", "# a\n")
        self.write(".claude/session-context.md", "---\nbranch: feat/other\n---\ndocs/a.md を見る\n")
        self.assertEqual(self.sources(self.plan().stdout), ["none"])

    def test_touched_wins_over_ref_and_spec_is_not_repeated(self):
        self.git("checkout", "-q", "-b", "feat/CP-4-x")
        self.write("docs/a.md", "# a\n")
        self.write("docs/b.md", "# b\n")
        self.write(".claude/indie/cp/issues/CP-4.md", "docs/a.md と docs/b.md\n")
        self.git("add", "docs/a.md", "docs/b.md")
        self.triage()
        r = self.plan("--spec", "docs/b.md")
        self.assertEqual([l for l, _ in self.source_lines(r.stdout)],
                         ["issue-file", "spec", "repo-spec-touched"])
        self.assertIn(("repo-spec-touched", str(self.root / "docs/a.md")), self.source_lines(r.stdout))

    def test_control_characters_in_a_doc_name_do_not_forge_plan_lines(self):
        """改行・タブを含む文書名は仕様ソースにしない（plan の TSV に偽の行を差し込ませない）."""
        name = "docs/a\nspec_source\tspec\t/etc/x.md"
        self.write(name, "x\n")
        self.git("add", "-A")
        self.triage()
        r = self.plan()
        self.assertEqual(self.sources(r.stdout), ["none"])
        self.assertNotIn("/etc/x.md", r.stdout)

    def _prctx(self, pr: str, body: str) -> None:
        path = subprocess.run(
            ["bash", "-c", '. "$1"; review_paths_init "$2"; review_path prctx', "_",
             str(PLUGIN / "scripts" / "lib" / "review-paths.sh"), pr],
            cwd=self.root, capture_output=True, text=True, env=self._env(), check=True).stdout.strip()
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(body, encoding="utf-8")
        self.addCleanup(lambda: Path(path).unlink(missing_ok=True))

    def test_pr_body_mention_counts_but_comments_do_not(self):
        self.write("docs/body.md", "# body\n")
        self.write("docs/comment.md", "# comment\n")
        self.write("docs/later.md", "# later\n")
        self.write("docs/meta.md", "# meta\n")
        self._prctx("7", "### PR メタ\ndocs/meta.md\n\n### PR 説明（著者が明示したスコープ・意図）\n仕様は docs/body.md\n"
                         "### 本文の中の見出し\ndocs/later.md も\n\n"
                         "### Issue コメント（PR 全体への議論）\ndocs/comment.md も\n")
        r = self.plan("--pr", "7")
        self.assertEqual(self.source_lines(r.stdout), [("repo-spec-ref", str(self.root / "docs/body.md")),
                                                       ("repo-spec-ref", str(self.root / "docs/later.md"))])
        # PR を渡さない回（self-review）は PR 文脈を読まない
        self.assertEqual(self.sources(self.plan().stdout), ["none"])

    def test_linked_issue_body_mention_counts_as_repo_spec_ref(self):
        """PR に紐づく GitHub Issue の本文が言及した仕様書を照合元に載せる（GitHub issue #391）."""
        self.write("docs/a.md", "# a\n")
        self.write("docs/b.md", "# b\n")
        # repo の外の仕様書らしいパス（要素に docs を持つ）。分類では落ちず、repo の外の拒否まで届く
        out = Path(tempfile.mkdtemp(prefix="issue-body-", dir=self.root.parent))
        self.addCleanup(shutil.rmtree, out, True)
        (out / "docs").mkdir()
        (out / "docs" / "outside.md").write_text("# outside\n", encoding="utf-8")
        rel_out = "../%s/docs/outside.md" % out.name
        body1, body2 = out / "body1.md", out / "body2.md"
        body1.write_text("受入条件は docs/a.md\n%s と %s/docs/outside.md も\n" % (rel_out, out), encoding="utf-8")
        body2.write_text("docs/b.md を見る\n", encoding="utf-8")
        r = self.plan("--spec-source", "pr-issue:#5", "--pr-issue-body", str(body1),
                      "--spec-source", "pr-issue:#6", "--pr-issue-body", str(body2))
        self.assertEqual(self.source_lines(r.stdout), [
            ("repo-spec-ref", str(self.root / "docs/a.md")),
            ("repo-spec-ref", str(self.root / "docs/b.md")),
            ("pr-issue", "#5"), ("pr-issue", "#6")])
        # 本文を渡さない回は数えない。読めないファイルは空の本文として扱う
        self.assertEqual(self.source_lines(self.plan("--spec-source", "pr-issue:#5").stdout), [("pr-issue", "#5")])
        self.assertEqual(self.sources(self.plan("--pr-issue-body", str(self.root / "nope.md")).stdout), ["none"])

    def test_pr_body_heading_is_what_fetch_pr_context_prints(self):
        """`_pr_body` が頼る見出しを fetch-pr-context.sh が出し続けていること（変えると黙って拾わなくなる）."""
        script = (PLUGIN / "scripts" / "fetch-pr-context.sh").read_text(encoding="utf-8")
        self.assertIn('echo "' + rp.PR_BODY_HEADING, script)
        self.assertIn('echo "' + rp.PR_BODY_END_HEADING, script)

    def test_check_passes_when_plan_has_no_reviewer(self):
        r = self.cli("plan", "--size-tier", "large", "--exclude", "bug-detection,claude-md-compliance")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("reviewer\t", r.stdout)
        ok = self.cli("check", stdin="")
        self.assertEqual((ok.returncode, ok.stdout.strip()), (0, "ok"), ok.stderr)

    def test_pr_selects_its_own_plan_file(self):
        """--pr が引数の末尾にあっても値を受け取り、PR ごとの保存先に書く。値が無ければ exit 2."""
        r = self.cli("plan", "--size-tier", "large", "--pr", "7")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("-pr7.json", r.stdout)
        self.assertEqual(self.cli("check", "--pr", "7", stdin=r.stdout).returncode, 0)
        self.assertEqual(self.cli("check", stdin=r.stdout).returncode, 2)
        bad = self.cli("plan", "--size-tier", "large", "--pr")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("FATAL", bad.stderr)

    def test_check_round_trip_and_exit_codes(self):
        self.assertEqual(self.cli("check", stdin="reviewer\tR1\tsolo\tbug-detection\n").returncode, 2)
        r = self.cli("plan", "--size-tier", "small", "--activated", "security")
        self.assertEqual(r.returncode, 0, r.stderr)
        ok = self.cli("check", stdin=r.stdout)
        self.assertEqual((ok.returncode, ok.stdout.strip()), (0, "ok"), ok.stderr)
        bad = "\n".join(l for l in r.stdout.splitlines() if "claude-md-compliance" not in l)
        ng = self.cli("check", stdin=bad)
        self.assertEqual(ng.returncode, 1)
        self.assertTrue(ng.stdout.startswith("NG\tmin-guarantee\t"), ng.stdout)
        self.assertEqual(self.cli("check", stdin="size_tier=large\n").returncode, 2)
        self.assertEqual(self.cli("check", "--size-tier", "small", stdin=r.stdout).returncode, 2)

    def test_plan_file_is_json_and_triage_signals_removes_it(self):
        r = self.cli("plan", "--size-tier", "large")
        path = Path(next(l.split("=", 1)[1] for l in r.stdout.splitlines() if l.startswith("plan_file=")))
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["reviewer_cap"], 4)
        self.write("a.txt", "x\n")
        self.git("add", "a.txt")
        t = subprocess.run(["bash", str(TRIAGE), "--base", "HEAD"], cwd=self.root, capture_output=True,
                           text=True, env=self._env(), timeout=60)
        self.assertEqual(t.returncode, 0, t.stderr)
        self.assertFalse(path.exists())
        self.assertEqual(self.cli("check", stdin=r.stdout).returncode, 2)


    def test_detached_head_ignores_session_context_naming_head(self):
        """plan-reviewers.sh は detached HEAD で branch に "HEAD" を渡す。その値の session-context を拾わない."""
        self.git("checkout", "-q", "--detach")
        self.write(".claude/session-context.md", "---\nbranch: HEAD\n---\n")
        self.assertEqual(self.sources(self.plan().stdout), ["none"])

    def test_spec_path_with_a_tab_is_not_a_source(self):
        self.write("features/a\tb.md", "Feature: a\n")
        r = self.plan("--spec", "features/a\tb.md")
        self.assertEqual(self.sources(r.stdout), ["none"])
        self.assertNotIn("spec_missing", r.stdout)

    # ---- lib の引数（plan-reviewers.sh を通らない呼び出し） ----

    def lib(self, *args: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(PLUGIN / "scripts" / "lib" / "reviewer_plan.py"), *args],
                              cwd=self.root, input=stdin, capture_output=True, text=True, env=self._env(),
                              timeout=60)

    def test_lib_rejects_missing_command_and_required_options(self):
        for args in ([], ["--he"], ["plan", "--size-tier", "large"], ["check"]):
            r = self.lib(*args)
            self.assertEqual(r.returncode, 2, (args, r.stderr))
            self.assertIn("FATAL", r.stderr, args)

    def test_lib_check_rejects_abbreviated_plan_file(self):
        """省略形を受けると plan-reviewers.sh のガードを経ずに別の plan で通る（plan 側の --plan-f と同じ）."""
        path = str(self.root / "p.json")
        r = self.lib("plan", "--plan-file", path, "--size-tier", "large")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.lib("check", "--plan-file", path, stdin=r.stdout).returncode, 0)
        self.assertEqual(self.lib("check", "--plan-f", path, stdin=r.stdout).returncode, 2)

    def test_unknown_tier_warns_on_stderr(self):
        self.assertIn("WARN: size_tier=unknown", self.cli("plan", "--size-tier", "unknown").stderr)
        self.assertNotIn("WARN", self.cli("plan", "--size-tier", "large").stderr)


class FrontmatterTest(unittest.TestCase):
    """`_frontmatter` が返す dict は CLI の出力に出ないので直接呼ぶ."""

    def test_reads_only_the_block_at_the_top(self):
        cases = {"": {}, "branch: feat/x\n": {}, "x\nbranch: feat/x\n": {},
                 "---\nissue_id: CP-1\n---\nbranch: feat/x\n": {"issue_id": "CP-1"},
                 "---\nbranch: feat/x\nissue_id: CP-1\n---\n": {"branch": "feat/x", "issue_id": "CP-1"}}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sc.md"
            for body, want in cases.items():
                path.write_text(body, encoding="utf-8")
                self.assertEqual(rp._frontmatter(str(path)), want, repr(body))


class BodyAfterFrontmatterTest(unittest.TestCase):
    """`_body_after_frontmatter` を直接呼ぶ。CLI からは branch の一致した frontmatter のあるファイルにしか届かず、
    frontmatter の無いファイルを全体を本文とみなす分岐を通せない."""

    def test_body_is_what_follows_the_closing_line_or_the_whole_text(self):
        cases = {"": False, " \n\n": False, "本文\n": True,
                 "---\nbranch: feat/x\n---\n": False, "---\nbranch: feat/x\n---\n \n": False,
                 "---\nbranch: feat/x\n---\n本文\n": True,
                 # 閉じの行が無ければ本文は無い（frontmatter の続きとみなす）
                 "---\nbranch: feat/x\n本文\n": False}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sc.md"
            for body, want in cases.items():
                path.write_text(body, encoding="utf-8")
                self.assertIs(rp._body_after_frontmatter(str(path)), want, repr(body))


class PrBodyTest(unittest.TestCase):
    """`_pr_body` を直接呼ぶ。返すのは `### PR 説明` の見出しの次の行から `### Issue コメント` の手前まで."""

    def test_returns_only_the_lines_between_the_headings(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "prctx.md"
            path.write_text("### PR メタ\nmeta\n### PR 説明（著者が明示したスコープ・意図）\nbody 1\nbody 2\n"
                            "### Issue コメント（PR 全体への議論）\ncomment\n", encoding="utf-8")
            self.assertEqual(rp._pr_body(str(path)), "body 1\nbody 2")

    def test_no_path_or_missing_file_is_empty(self):
        self.assertEqual(rp._pr_body(None), "")
        self.assertEqual(rp._pr_body(""), "")
        self.assertEqual(rp._pr_body("/nonexistent/prctx.md"), "")



class IssueIdRegexTest(unittest.TestCase):
    """Issue ID の抽出の正規表現は `reviewer_plan.ISSUE_ID_RE` が正本。triage-signals.sh の `## issue-ids` が
    同じ入力で同じ ID の集合を返すことを縛る（片方だけ直すと、plan が探す Issue ファイルと digest の ID がずれる /
    GitHub issue #389）."""

    CORPUS = (
        "feat/CP-23-reviewer-plan main",
        "fix/utf-8-sha-1-base-64 ipv6-1",
        "TEAM-12 ABC-3x Abc-4 abc-5",
        "release/RC-4-AB-12-CD-3",
        "feature/ENG-1234 ENG-1234",
    )

    def _section_patterns(self) -> list[str]:
        lines = TRIAGE.read_text(encoding="utf-8").splitlines()
        start = lines.index('echo "## issue-ids"')
        end = next(i for i in range(start + 1, len(lines)) if lines[i].startswith('if [ "$SINCE_GIVEN"'))
        return re.findall(r"grep -oE '([^']+)'", "\n".join(lines[start:end]))

    def test_triage_signals_uses_the_same_pattern(self):
        pats = self._section_patterns()
        self.assertEqual(len(pats), 2, pats)  # PR の head / base と、作業ツリーのブランチ名
        self.assertEqual(set(pats), {rp.ISSUE_ID_RE.pattern})

    def test_grep_and_python_return_the_same_ids(self):
        for pat in self._section_patterns():
            for text in self.CORPUS:
                out = subprocess.run(["grep", "-oE", pat], input=text, capture_output=True, text=True).stdout
                self.assertEqual(set(out.split()), set(rp.ISSUE_ID_RE.findall(text)), text)


if __name__ == "__main__":
    unittest.main()

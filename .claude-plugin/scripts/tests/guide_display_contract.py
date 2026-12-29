"""読み合わせの前の「ガイドを表示するか」の分岐の文言契約（feature-dev の Phase 7 と軽量フローの Step 5 で共通 / GitHub issue #820）."""

from __future__ import annotations

import unittest


def assert_display_branches(case: unittest.TestCase, section: str) -> None:
    """`section` は、表示するかを決める所から review-guide を呼ぶ所までの本文."""
    script = section.index('python3 "${CLAUDE_PLUGIN_ROOT}/scripts/guide-display.py"')
    case.assertLess(section.index("指示していれば、聞かずにそれに従う"), script, "会話での指示より先に設定を見ている")
    question = section.index("質問（`AskUserQuestion`）:")
    case.assertLess(script, question, "設定を見る前に聞いている")

    rows = {}
    for line in section[script:question].splitlines():
        key, arrow, action = line.strip().partition(" → ")
        if arrow:
            rows[key] = action
    case.assertEqual(set(rows), {"- `show`", "- `hide`", "- `unset`", "- `error`", "- 何も出ない"})
    for key, choice in (("- `show`", "表示する"), ("- `hide`", "表示しない")):
        case.assertIn(f"聞かずに「{choice}」で進み", rows[key])
        case.assertIn(f"「ガイド表示: {choice}（`.claude/review-guide.json` の設定）」と 1 行出す", rows[key])
    for key in ("- `unset`", "- `error`"):
        case.assertIn("下の質問で聞く", rows[key])
    case.assertIn("設定を読めなかったことと理由", rows["- `error`"])
    # Read で読む文書では変数が展開されず、設定が正しくても起動に失敗して質問が出る
    case.assertIn("実パス", rows["- 何も出ない"])
    case.assertIn("再実行する。それでも出なければ `error` と同じに扱う", rows["- 何も出ない"])

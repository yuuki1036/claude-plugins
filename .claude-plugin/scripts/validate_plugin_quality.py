#!/usr/bin/env python3
"""プラグイン品質の決定的チェック.

/quality-check skill の検査項目のうち、機械的に検証可能なものを実行する.
validate_ssot.py がカバーする項目（SSoT 同期、schema、_requirements、hooks.json）
は対象外. 純粋に LLM 判定が必要な項目（CLAUDE.md 品質 等）はスキップ.

検査項目（errors = 違反, exit 1）:
  - allowed-tools 存在: 全 SKILL.md に allowed-tools が定義されているか
  - allowed-tools 一致: command <-> skill ペアの allowed-tools が完全一致か
  - hooks 安全性: hook スクリプトが safe_hook_init を呼んでいるか
  - hook 参照の実在: hooks.json が参照する `.sh` が実在するか. 実在しない参照は解決側が
    黙って落とすので, パスのタイポやスクリプト移動で hooks 安全性 / hook 自己判定の検査が
    **無言で対象ゼロ**になる（hook は配布されたまま検査だけ消える / issue #176）.
  - safe-hook.sh 同期: 各プラグインの replica が canonical と byte-identical か
  - byte-replica 同期: プラグイン間で丸ごと複製しているファイル（grill-protocol.md /
    plugin-enabled.sh / doc_locate.py / guide-display.py / status-signal.tsx）が正本と byte-identical か. grill-protocol.md の複製は「byte-identical 複製」と宣言していたのに検査が無く, 正本にだけ
    #233 の節（14 行）が入ったまま複製が古くなっていた. 言い換えの消費サイトは SSoT pin が担う
  - routing-axes 同期: spec ルーティング 3 軸コアの delimiter 区間が正本と一致するか（dedent 比較）
  - backend-detect 同期: issue-workflow の Phase 0（backend 検出）区間が正本と一致するか（dedent 比較・区間を持つ SKILL.md を走査）
  - comment-rule 同期: コードコメント規約 2 観点の delimiter 区間が正本と一致するか（dedent 比較）.
    内容の良し悪しは決定的に判定できない（候補 4 案とも真陽性 0）ので, 機械層は「規約が届く経路」
    だけを止める. 区間は .claude/rules/code-comments.md（書く側）と reviewer プロンプト（見る側）の両方にあり,
    片側だけ直すと「書く側と見る側で軸が違う」状態が静かに成立する.
  - doc-sync-rule 同期: 文書整合の検出規則（決定の未反映・同じ節の古い説明など）の DOC-SYNC 区間が正本と
    一致するか（dedent 比較）. 区間は code-review の spec-compliance と issue-workflow の doc-sync の両方にあり,
    片側だけ直すとレビューと単独のチェックで検出する範囲が食い違う（GitHub issue #352 / #365）.
  - comment-polish 連結: コメント推敲（B 系統）の連結可否が self-review=attach / review=detach で
    宣言され, attach 側が実際にプロンプトのパスを渡しているか. 可否は散文 1 行だけで表現されており,
    消せば silent な不発, 混入すれば他人の PR への越権になる（どちらもレポートを見ても気づけない）.
  - schema-markers 同期: code-review の版マーカー定数（publish-review-event.sh の SCHEMA_MARKERS）が
    orchestration-measurement.md `## 16`「版マーカーの現行値」表と同値か. 注入方式（v2.65.0）で
    「2 箇所を人手で揃える」関係が script <-> doc へ移ったが, SSoT pin は md 限定でこの関係を
    宣言できない（issue #134）. doc がずれても実データは壊れないぶん気づけないので機械検証に寄せる.
  - SSoT pin: `<!-- SSOT: <path>#<anchor> @<hash8> -->` の pin が正本の実ハッシュと一致するか.
    routing-axes は「区間が byte-identical」を検証するが, doc → doc の伝播関係の多くは
    言い換え / 要約なので一致比較にできない. pin は内容の一致ではなく『正本が変わったら
    消費サイトを確認して打ち直す』手順を強制する（v2.63.0 のセルフレビューで検出した
    欠陥 11 件中 6 件が「正本を直したが複製先に伝播していない」型だった）.
    打ち直し: `python3 validate_plugin_quality.py --update-ssot-pins`（明示操作。
    pre-commit では走らせない — 自動更新すると確認の強制力が消える）.
    新規 pin は hash を手計算せず `@00000000` で宣言して上記で確定させる.
    記法不正 / anchor の曖昧一致 / pin した節が pin を含む（打ち直しが収束しない）も
    ここで error にする — 「宣言はあるが一度も検証されない」状態を作らないため.
  - event-bus 同期: 実 publish される event（grep 実測=正本）と、それを記載する doc が一致するか
    （docs/event-bus.md 表 / INDEX.md 表の event 集合 + INDEX.md publishes 行の plugin×event ペア）
  - references 参照整合性: SKILL.md / commands/*.md / agents/*.md / references/**/*.md 内の
    ${CLAUDE_PLUGIN_ROOT}/... が実在するか. `<focus>` 等のテンプレート表記を含むパスは,
    表記より手前のディレクトリの実在を見る
  - prompt-path: sub agent に Read させるプロンプトのパスを短い形（`prompts/...` と,
    `focus/<name>.md` のように `prompts/` のサブディレクトリから始まる形）で書いていないか.
    行内コードかどうかは問わない. オーケストレーターが短い形に `${CLAUDE_PLUGIN_ROOT}/` だけを
    足して `references/` を落とし, agent が最初の Read に失敗してプロンプト探しに 2〜4 往復を
    使っていた（reviewer 665 体中 39 体 / issue #282）. 対象は `references/prompts/` を持つ
    プラグインの SKILL.md / commands / agents / references（プロンプト本体の `references/prompts/`
    と実行時に読まない `references/design-notes/` は除く）
  - doc-anchor: `<file>.md ## <番号>` の相互参照が実在の見出しを指すか. 分冊すると節番号を
    保ったまま本文だけが別ファイルへ移るので, ファイル名の張り替え漏れは
    「ファイルは実在する」ぶん references 検査を素通りする（v2.47.0 の分割で 11 箇所発生）.
    参照は**同一行**で拾い, 節番号の直後に節タイトルが続く形も対象にする（issue #177）.
  - トリガーフレーズ: SKILL.md description に 'トリガー:' が含まれているか. 同名の command と,
    skill を一覧から外した別名のペアの command にも要る（issue #206 / #800）
  - skill-hop-cmd: 同名ペアと別名ペア（COMMAND_SKILL_ALIASES）の command 本文が `skills/<name>/SKILL.md`
    への Read 誘導を持つか（command を呼ぶと command 本文だけが返り SKILL.md に到達しない. 誘導が無いと
    model が cache を `ls | head -1` で辞書順に掴み旧版で走る / GitHub issue #219）. 別名ペアのうち
    独自の手順を持つ command は ALIAS_COMMANDS_WITH_OWN_PROCEDURE で外す
  - doc 構造: 番号見出しの重複（他 doc からの番号参照が曖昧になる）と, blockquote を
    分断した孤立 `>` 行. どちらもセルフレビューが見逃した / agent 8 体を要した型で,
    判定は行走査だけで決まる（「lint が見つけるべきものを agent に探させない」）.
  - テスト収集: `if __name__` より後ろの TestCase（直接実行で静かに件数が減り `OK` が出る）.
  - テスト重複: 同一クラス内で本体が同一のテストメソッド（名前が主張する内容を検証していない）.
  - 版プレースホルダ: bump 済みのプラグインに `vNEXT` が残っていないか. `vNEXT` は
    「この変更が入る版」を書くためのもので bump 時に解決される（版ラベルを手書きすると
    書いた時点で値が未確定＝構造的に古くなる。3 回再発し検出側の機械化も 2 度失敗した）.
    **開発中の残存は正常**なので bump が起きた作業ツリーでだけ判定する.
  - シェル構文: 同梱スクリプト（*/scripts/**.sh, */hooks/**.sh, */skills/*/scripts/**.sh）と
    repo 直下の共通スクリプト（.claude-plugin/scripts, .claude-plugin/lib, .claude, .githooks）が
    `bash -n` を通るか. 後者はプラグイン版に属さないが**壊れるとゲートが丸ごと死ぬ**（#177）.
    CI は manifest と doc しか見ておらず, LLM が書いたスクリプトは構文検証を一度も
    経ずに配布されていた（issue #123 の meta-review）.
  - シェル多バイト展開: `"$VAR（..."` のような**波括弧なしの展開 + 直後の非 ASCII**.
    UTF-8 ロケールの bash が非 ASCII の 1 バイト目まで変数名に取り込むため, `set -u`
    下では診断を出さず exit 1 する. **C ロケールでは再現しない**ので開発機のシェル設定
    次第で見えなくなる（実測: detect-recent-review.sh の WARN が丸ごと死んでいた / #138）.
  - split-skill: phase（self-review・review・review-guide・pr-creator は Step）ごとに本文を `skills/<skill>/references/`
    （SPLIT_SKILL_PHASE_DIRS に載せた skill はその下のディレクトリ）へ分けた SKILL.md（SPLIT_SKILLS）の上限と phase の鎖. SKILL.md と phase ファイルが SPLIT_SKILL_MAX_BYTES 以下か /
    phase 見出しごとに Read の行がちょうど 1 本か / Read 先がその skill の phase の置き場に実在し,
    2 つの phase で同じファイルを読んでいないか / ファイルの最初の見出しが SKILL.md の見出しと同じか /
    末尾の「**次は <phase>**」が SKILL.md の並びの次を指すか（最後は「**ここで終わり**」。節を順に踏まない
    UNCHAINED_SPLIT_SKILLS（hub と living-spec のサブコマンド・start のモード）はこの鎖を見ない）/
    その skill の phase の置き場の md がどれかの phase の見出しから Read されているか（孤立ファイルは error）.
    Read 1 回で読み切れない SKILL.md は続きを読まずに phase を飛ばした（#350 / #250）. 鎖が表すのは
    既定の並びだけで, skip は次の見出しの入口の条件, 後戻りは本文の分岐で表す（#426）.
    references 参照整合性・doc-anchor・prompt-path・allowed-tools 最小性・Event Bus の publisher・
    comment-polish 連結（COMMENT-POLISH マーカーの数）は, Read 先の phase ファイル（`split_skill_files`）も
    SKILL.md の一部として見る

  - review-misses: レビューの見逃しの台帳（.claude-plugin/review-misses.json）の行が指す決まりとテストが
    残っているか. 見逃しを受けて足した手順が, レビューの中核を替えたときに係のファイルごと消え, 同じ型の
    見逃しがまた起きた（#292 → #774）. 行の書き方は `check_review_misses` にある（GitHub issue #872）.

  - hype-words: 文書（md）の地の文に煽りの語（HYPE_WORDS）が無いか. 語を例として挙げる書き方
    （「」『』・行内コード・フェンスの中）は数えない. 対象は `_hype_word_docs` にある. README や docs だけの
    変更では Stop hook の検査が走らないので, 止めるのは pre-commit と CI（GitHub issue #730.
    入れた時点の検出は 0 件）.

検査項目（warnings = 助言, exit code に影響しない）:
  - allowed-tools 最小性 (#14b): frontmatter 宣言ツールが本文で未言及（未使用候補）.
    Read/Write/Edit/Glob/Grep/Bash や MCP ツールは日本語表現・記述的言及の偽陽性が
    あるため『要確認』に留め, LLM/人手の最終判断を残す (#14b の偽陽性除外規約に準拠).
  - hook 自己判定: PreToolUse/PostToolUse の hook スクリプトが stdin（safe_hook_input）
    を参照しているか. hooks.json の if: は best-effort のフィルタで `$()`・`$VAR` を含む
    コマンドなどでは関係なくても合う（CC の仕様。2026-07 push-reminder 暴発）ので,
    フィルタ単独依存の注入 hook は関係ないツール呼び出しへの暴発リスクになる.
  - plugin-enabled key-only: 他プラグインの有効判定を `"<name>@` の直後で引用を閉じる grep
    （キーの有無だけを見る判定）で書いていないか. `false` で無効化したものを有効と誤り, project /
    local の settings だけで有効化したものを取りこぼす（GitHub issue #423）. 同梱の
    scripts/plugin-enabled.sh に寄せる. md は行内コードを除いて照合し, sh はコメント行を飛ばす.
    CHANGELOG.md・scripts/plugin-enabled.sh・evals/results/ は対象外.
  - repo-local-ref: 実行時に読む文書（skills/・commands/・agents/・references/・rules/ の md）が, この repo に
    しか無い文書を名前で引いていないか. 対象は repo の CLAUDE.md の節（「ルート CLAUDE.md」や
    CLAUDE.md の「<節の名前>」. 8 字以上の節名は括弧なしでも数える）, `.claude/rules/<名前>.md`,
    `docs/<名前>.md`（下のディレクトリを含む）で, 名前は実行時に repo の CLAUDE.md の `##` 見出しと `.claude/rules/`・`docs/` の中身から作る. 利用者の repo には引いた先が無く,
    model が無い節を探しに行くか, 利用者の CLAUDE.md の別の中身を規約として読む（GitHub issue #726）.
    SSoT pin のコメント・references/design-notes/（skill の下を含む）・`_superseded_by` を持つプラグインは対象外
    （入れた時点の検出は 0 件）.
  - agent-effort: agents/*.md の frontmatter が `model`（`inherit` 以外）を持ち `effort` を持たないもの.
    `effort: ''` / `null` / `~` / コメントだけの値も持たない扱い（GitHub issue #510. 入れた時点の検出は 0 件）.
    `model` の側も同じ値は持たない扱い（`model: null` は model を書いていないのと同じで, 既定のモデルで動く.
    GitHub issue #516. 入れた時点の検出は 0 件）.
    main と別のモデルで動く sub は session の effort を継がず, そのモデルに保存された effort か
    既定値で動く（CC 2.1.317）. 指定が無いと sub の effort が, そのモデルに保存された値か既定値という
    プラグイン側で決められない値になる（GitHub issue #483. 入れた時点の検出は 3 件で, 同じ変更で全件直した）.
    実行時の effort に連動させたい agent も frontmatter に既定値を書き, 呼び出し側が spawn ごとに渡す
  - plugin description サイズ: `plugin.json` の description 上限（400 字）. 「これは何の
    プラグインか」を伝える 1〜2 文にバージョンアップごとの機能詳細が積層してリリースノート化
    する（実測: code-review が 915 → 2177 字）. 閾値は実測の分布から導く
    （設計: `.claude/designs/20260610-plugin-description-diet.md`）.
  - コンテキスト予算: **常駐する** description の単体上限（600 chars）と全プラグイン
    合計上限（15,000 chars）. description は毎セッションのシステムプロンプトに常駐する
    ため, 肥大化は合計で判断品質を劣化させる. 数える対象は commands 全部と, 同名 command
    を持たない skill（同名なら一覧に載るのは commands 側 / issue #206）.
    `disable-model-invocation: true` を付けた側は数えない（issue #800）. 旧実装は
    SKILL.md だけを数えており, 常駐しないテキストを削る作業を 2 度誘発していた.
  - disabled-pair: 同名の command と skill の片方だけに `disable-model-invocation: true` が付いた状態
    （片方だけでは一覧から消えない / GitHub issue #800）. warning.
  - router-drift: 同名ペアで SKILL.md のトリガーフレーズ**だけ**を直した変更
    （commands 側が据え置き）. skill を一覧から外した別名のペアも見る（issue #800）. トリガーフレーズの編集はルーティング意図そのものだが,
    同名ペアではその description が router に届かないので選択挙動が変わらない（#205 の
    6/6 恒常 fail がこれ）. 比較基準は `QUALITY_VERSION_BASE`.
  - skill 本文サイズ: SKILL.md 本文の行数上限（500 行）. 超過は references への
    progressive disclosure を促す（規模目安の正本は component-addition-advisor,
    執筆指針は docs/skill-writing.md）.
  - split-skill-pin: 分けた skill（SPLIT_SKILLS）の SKILL.md と phase ファイルのうち, 同じ skill の
    別のファイルが pin している正本の節を本文で引く（正本のファイル名と `## <anchor>` が同じ行にある）のに,
    その節の pin を持たないもの. 分けたときに pin を 1 本にだけ移すと, 同じ節を言い換えている
    ほかのファイルが確認から外れる（#473 で 20 ファイル / #493）. 節を指しているだけの参照
    （docs/ssot-pin.md の判定で pin を置かない）と字面で区別できないので warning. 出典を書かずに
    言い換えている箇所と, 別の doc を出典に挙げている箇所は拾えない
  - metrics-vocab: publish が送りうる名前（code-review 以外の skill / command 名・観点名）と
    payload のキー（`orchestration-measurement.md` の `## 16` の表. 計測ストアの `DENY_KEYS` は除く）が
    計測ストアの語彙に無いか. 語彙の外の値は同期で `other` に置き換わり, 追随漏れは 5 回中 4 回が
    落ちた後に足していた（#345）. 計測ストアの clone（`REVIEW_METRICS_DIR`, 既定
    `~/.claude/review-metrics`）が無ければ飛ばすので, CI では走らない.

実行: python3 validate_plugin_quality.py [plugin_dir ...]
  引数無し: 全プラグイン
  引数あり: 指定プラグインディレクトリのみ

Exit code: 0 (pass / warning のみ) / 1 (errors あり)
  warnings (allowed-tools 最小性) は exit code に影響しない（助言のみ）.
"""

from __future__ import annotations

import ast
import functools
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CANONICAL_SAFE_HOOK = ROOT / ".claude-plugin" / "lib" / "safe-hook.sh"

# プラグイン間依存禁止のため丸ごと複製しているファイル（正本 → 複製）. safe-hook.sh と同じく
# byte 比較する. 言い換え・要約の消費サイトは一致比較にできないので SSoT pin の担当
# （2 機構の使い分け: ADR-20260813223000）.
BYTE_REPLICAS = {
    ROOT / "feature-dev" / "references" / "grill-protocol.md": [
        ROOT / "design-doc" / "skills" / "design-doc" / "references" / "grill-protocol.md",
    ],
    ROOT / ".claude-plugin" / "lib" / "plugin-enabled.sh": [
        ROOT / "code-review" / "scripts" / "plugin-enabled.sh",
        ROOT / "design-doc" / "scripts" / "plugin-enabled.sh",
        ROOT / "dev-workflow" / "scripts" / "plugin-enabled.sh",
        ROOT / "feature-dev" / "scripts" / "plugin-enabled.sh",
        ROOT / "issue-workflow" / "scripts" / "plugin-enabled.sh",
    ],
    ROOT / ".claude-plugin" / "lib" / "guide-display.py": [
        ROOT / "dev-workflow" / "scripts" / "guide-display.py",
        ROOT / "feature-dev" / "scripts" / "guide-display.py",
        ROOT / "issue-workflow" / "scripts" / "guide-display.py",
    ],
    # repo 内の文書の所在検出（GitHub issue #352 / #365）. code-review は仕様ソースに, issue-workflow は doc-sync に使う
    ROOT / ".claude-plugin" / "lib" / "doc_locate.py": [
        ROOT / "code-review" / "scripts" / "lib" / "doc_locate.py",
        ROOT / "issue-workflow" / "scripts" / "lib" / "doc_locate.py",
    ],
    # 工程ごとの信号の描き方（GitHub issue #831）. status-row が 1 本につなぐときと, code-review が記録の無い行を取り除くときに, 互いの行の key を読む
    ROOT / ".claude-plugin" / "lib" / "status-signal.tsx": [
        ROOT / "code-review" / "hooks" / "status-signal.tsx",
        ROOT / "dev-workflow" / "hooks" / "status-signal.tsx",
    ],
}

# spec ルーティング 3 軸コア（WHAT/HOW/WHY → プラグイン対応）の正本と消費サイト.
# 各ファイルの ROUTING-AXES:START / END マーカー区間を dedent 後に比較する
# （消費サイトはリスト内などで一様なインデントを付けてよい）.
# 設計判断: .claude/designs/20260708-spec-routing-ssot.md
CANONICAL_ROUTING_AXES = ROOT / ".claude-plugin" / "lib" / "routing-axes.md"
ROUTING_AXES_CONSUMERS = [
    ROOT / "spec-advisor" / "skills" / "spec-advise" / "references" / "routing-rubric.md",
    ROOT / "issue-workflow" / "skills" / "issue-create" / "SKILL.md",
]
ROUTING_AXES_START = "<!-- ROUTING-AXES:START -->"
ROUTING_AXES_END = "<!-- ROUTING-AXES:END -->"

# コードコメント規約 2 観点の正本と消費サイト. routing-axes と同型（区間を dedent 比較）.
# 内容判定は機械化できない（候補 4 案とも真陽性 0。測定は正本ファイルに記録）ので, 機械層が
# 強制するのは「規約が届く経路」= 正本と複製の一致 だけ. 消費サイトは .claude/rules/code-comments.md
# （書く側）と reviewer プロンプト（見る側）で, 片側だけ直すと軸が食い違ったまま静かに運用される.
CANONICAL_COMMENT_RULE = ROOT / ".claude-plugin" / "lib" / "comment-rule.md"
COMMENT_RULE_CONSUMERS = [
    ROOT / ".claude" / "rules" / "code-comments.md",
    ROOT / "code-review" / "references" / "prompts" / "focus" / "comment-polish.md",
]
COMMENT_RULE_START = "<!-- COMMENT-RULE:START -->"
COMMENT_RULE_END = "<!-- COMMENT-RULE:END -->"

# 文書整合の検出規則の正本と消費サイト. comment-rule と同型（区間を dedent 比較）.
# レビュー（code-review の spec-compliance）と単独のチェック（issue-workflow の doc-sync）が同じ規則で見る.
CANONICAL_DOC_SYNC_RULE = ROOT / ".claude-plugin" / "lib" / "doc-sync-rule.md"
DOC_SYNC_RULE_CONSUMERS = [
    ROOT / "code-review" / "references" / "prompts" / "focus" / "spec-compliance.md",
    ROOT / "issue-workflow" / "skills" / "doc-sync" / "SKILL.md",
]
DOC_SYNC_RULE_START = "<!-- DOC-SYNC:START -->"
DOC_SYNC_RULE_END = "<!-- DOC-SYNC:END -->"

# issue-workflow の Phase 0（backend 検出）の正本と消費サイト. routing-axes と同型（区間を dedent 比較）.
# 同じ手順が 10 スキルに複製されており, 片方だけ直すと backend の判定がスキルごとに食い違う.
# 消費サイトは「区間を持つ SKILL.md」を走査して集める — 一覧を手で持つと, 新しいスキルが
# 区間を複製したまま検査の外に出る. 最低件数を下回ったら（マーカーが消えた）error にする.
CANONICAL_BACKEND_DETECT = ROOT / ".claude-plugin" / "lib" / "backend-detect.md"
BACKEND_DETECT_GLOB = "issue-workflow/skills/*/SKILL.md"
BACKEND_DETECT_MIN_CONSUMERS = 10
BACKEND_DETECT_START = "<!-- BACKEND-DETECT:START -->"
BACKEND_DETECT_END = "<!-- BACKEND-DETECT:END -->"

# コメント推敲（B 系統）の連結可否. self-review にだけ連結し review には連結しない, という設計が
# 散文 1 行ずつでしか表現されておらず, SKILL.md 自身が「追加漏れは機能の silent な不発」と書いている.
# 文面に依存しないマーカーで宣言させ, 消失（不発）と混入（他人の PR への越権）の両方を error にする.
# 短い形（`prompts/...`）では agent の Read が失敗するので, フルパスで渡していることを見る（issue #282）
COMMENT_POLISH_PROMPT = "${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md"
COMMENT_POLISH_WIRING = {
    ROOT / "code-review" / "skills" / "self-review" / "SKILL.md": "attach",
    ROOT / "code-review" / "skills" / "review" / "SKILL.md": "detach",
}
COMMENT_POLISH_MARKER_RE = re.compile(r"<!--\s*COMMENT-POLISH:\s*(?P<mode>attach|detach)\s*-->")

# 版マーカー定数（`SCHEMA_MARKERS`）の script <-> doc 同期.
# SSoT pin は md 限定なのでこの関係を宣言できない（Gotchas / ADR-20260813223000）.
# 注入方式（v2.65.0 / issue #125）で「2 箇所を人手で揃える」関係が SKILL<->doc から
# script<->doc へ移っただけで, 強制力がコード内コメント 1 行しか無かった（issue #134）.
SCHEMA_MARKERS_SCRIPT = ROOT / "code-review" / "scripts" / "publish-review-event.sh"
SCHEMA_MARKERS_DOC = ROOT / "code-review" / "references" / "orchestration-measurement.md"
SCHEMA_MARKERS_DOC_ANCHOR = "版マーカーの現行値"
# skip の判定は「関係の両端が揃っているか」ではなく「**検証対象のプラグインが在るか**」で行う.
# 両端で見ると, 片方をリネーム / 移動しただけで保護が無言で外れる（`check_safe_hook_sync` が
# hooks ディレクトリの存在でゲートし, 正本・複製の欠落は error にしているのと同じ流儀）.
SCHEMA_MARKERS_PLUGIN = ROOT / "code-review" / ".claude-plugin" / "plugin.json"

# 正本 → 消費サイトの伝播関係を宣言する pin.
#   <!-- SSOT: <repo ルート相対の md パス>#<見出しの前方一致 anchor> @<hash8> -->
# anchor 省略でファイル全体. 検証対象は「pin を置いた場所」で決まる（scanner は repo 全体を舐める）.
SSOT_PIN_RE = re.compile(
    r"<!--\s*SSOT:\s*(?P<path>[^\s#>]+?)(?:#(?P<anchor>[^\s@>]+))?\s+@(?P<hash>[0-9a-f]+)\s*-->"
)
# 厳密パターンに落ちた宣言を「pin ではない」と黙って捨てないための緩い検出.
# hash が hex でない / `@` 前の空白欠落 などの記法ミスは pin を無警告で無効化するため,
# 「SSOT: と書いたのに検証されない」状態を error にする（新規 pin は手書きなので現実的に踏む）.
SSOT_PIN_LOOSE_RE = re.compile(r"<!--\s*SSOT:")
# doc が書式を説明する `<!-- SSOT: ... -->` を pin と誤認しないため, 行内コード片は除去して走査する
# （フェンス付きコードブロックは `_iter_unfenced_lines` 側で除外済み）.
INLINE_CODE_RE = re.compile(r"`[^`]*`")
SSOT_PIN_LEN = 8

# 意味を足さずに強調だけする語. 普通の文でも使う語（「一気通貫」「シームレス」など）は偽陽性になるので入れない.
HYPE_WORDS = ("本気で", "フル活用", "圧倒的", "徹底的")
QUOTED_RE = re.compile(r"「[^「」]*」|『[^『』]*』")
# 箇条書き・表の行・見出し・中身の無い引用ブロックの行. 閉じ忘れた引用が次の項目まで隠さないように区切る
PROSE_BREAK_RE = re.compile(r"[-*+] |\d+[.)] |\||#{1,6} |>\s*$")
HYPE_WORD_DOC_DIRS = (
    "docs", ".claude-plugin", ".claude/adr", ".claude/designs", ".claude/rules", ".claude/skills", ".claude/commands",
)

FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)
# `{{PLUGIN_ROOT}}` は agent が読むプロンプト側の書き方（読み替え先はオーケストレーターが渡す）
REF_RE = re.compile(r"(\$\{CLAUDE_PLUGIN_ROOT\}|\{\{PLUGIN_ROOT\}\})(/[^\s)`'\"]+)")

# Event Bus: 実際に publish される event 名 ⇔ event を記載する doc の同期検証.
# publisher は skill(SKILL.md) / command(commands/*.md) / hook スクリプト(hooks/scripts/*.sh)
# の 4 種に分散するため、宣言 frontmatter は置かず `event_bus_publish "<event>"` の
# リテラル呼び出しを grep 実測（=正本）し、event を記載する 3 系統の doc と照合する
# （宣言⇔実装の二重管理を作らない）:
#   1. docs/event-bus.md イベント表（event 集合）
#   2. INDEX.md イベント表（event 集合）
#   3. INDEX.md 各プラグイン詳細の `**publishes**:` 行（plugin×event ペア）
EVENT_BUS_DOC = ROOT / "docs" / "event-bus.md"
EVENT_BUS_TABLE_SECTION = "イベント命名規約とイベント表"
INDEX_MD = ROOT / "INDEX.md"
EVENT_PUBLISH_RE = re.compile(r'event_bus_publish\s+"([a-z][a-z_]*:[a-z][a-z_]*)"')
EVENT_TABLE_ROW_RE = re.compile(r"^\|\s*`([a-z][a-z_]*:[a-z][a-z_]*)`\s*\|")
EVENT_INLINE_RE = re.compile(r"`([a-z][a-z_]*:[a-z][a-z_]*)`")
INDEX_SECTION_RE = re.compile(r"^### ([a-z][a-z-]+)\s*$")
# publish は skill 本文 / hook / **プラグイン同梱スクリプト** のいずれからも行われる.
# scripts/ を外すと, publish 処理をスクリプトへ切り出したプラグインの publisher を
# 見失い「表に載っているが publish されていない」の偽陽性になる（code-review v2.48.0 で実際に発生）.
EVENT_PUBLISHER_GLOBS = [
    "*/skills/**/SKILL.md",
    "*/commands/*.md",
    "*/hooks/scripts/*.sh",
    "*/scripts/*.sh",
]


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def parse_frontmatter(path: Path) -> str | None:
    m = FRONTMATTER_RE.match(read_text(path))
    return m.group(1) if m else None


def parse_tools(fm: str) -> list[str] | None:
    """allowed-tools: または tools: の値をソート済みリストで返す. キーが無ければ None.

    frontmatter 末尾は `\n---\n` で切り出されるため末尾改行が無い場合がある.
    YAML リストの終端は (\n|$) 両方を許容する.
    """
    m = re.search(
        r"^(allowed-tools|tools):\s*\n((?:[ \t]+-[ \t].+(?:\n|$))+)",
        fm,
        re.MULTILINE,
    )
    if m:
        items = []
        for ln in m.group(2).splitlines():
            s = ln.strip()
            if s.startswith("- "):
                items.append(s[2:].strip())
        return sorted(items)
    m = re.search(r"^(allowed-tools|tools):\s*\[(.*?)\]", fm, re.MULTILINE)
    if m:
        return sorted(t.strip().strip("\"'") for t in m.group(2).split(",") if t.strip())
    m = re.search(r"^(allowed-tools|tools):\s*(.+)$", fm, re.MULTILINE)
    if m:
        value = m.group(2).strip()
        if value and not value.startswith("[") and value != "|":
            return sorted(t.strip() for t in value.split(",") if t.strip())
    return None


def check_allowed_tools_exists(plugin_dir: Path, errors: list[str]) -> None:
    name = plugin_dir.name
    for skill_md in sorted((plugin_dir / "skills").glob("*/SKILL.md")):
        fm = parse_frontmatter(skill_md)
        if fm is None or parse_tools(fm) is None:
            errors.append(f"[tools:{name}] SKILL.md missing allowed-tools: {skill_md.relative_to(ROOT)}")


# command 名と skill 名が同名でないペアの対応表（(plugin, command stem) -> skill dir 名）.
# 同名ペアのみ検証すると、これらの別名ペアが allowed-tools 一致チェックの盲点になるため明示する.
# command 専用プラグイン（feature-dev / plugin-manager）はペアが存在しないので載せない.
COMMAND_SKILL_ALIASES: dict[tuple[str, str], str] = {
    ("bdd-spec", "bdd-spec-create"): "create-spec",
    ("bdd-spec", "bdd-spec-evaluate"): "evaluate-spec",
    ("bdd-spec", "bdd-spec-to-test"): "spec-to-test",
    ("harness-keeper", "catch-up"): "cc-catch-up",
    ("harness-keeper", "revise-claude-md"): "claude-md-improver",
    ("dev-workflow", "commit"): "git-commit-helper",
    ("dev-workflow", "pr"): "pr-creator",
    ("doc-freshness", "doc-freshness-check"): "doc-freshness",
    ("notebooklm-workflow", "notebook-add-source"): "notebook-source-adder",
    ("notebooklm-workflow", "notebook-query"): "notebook-query-assistant",
    ("plugin-feedback", "feedback"): "feedback-issue",
}

# 別名ペアのうち、command が skill のラッパではなく独自の手順を持つもの（skill-hop-cmd の対象外）.
# 上の対応表は allowed-tools をそろえる対で、手順まで同じとは限らない. 対応表に載せた command は
# skill-hop-cmd で対の SKILL.md への Read 誘導を求められるので、別の手順を持つ command はここに理由と載せる
# （Read 誘導を足すと別の手順へ飛ばすことになる）.
ALIAS_COMMANDS_WITH_OWN_PROCEDURE: dict[tuple[str, str], str] = {
    ("harness-keeper", "revise-claude-md"): (
        "このセッションの学びを CLAUDE.md へ反映する手順。対の claude-md-improver は全 CLAUDE.md の監査で、別の手順"
    ),
}


def check_allowed_tools_pair(plugin_dir: Path, errors: list[str]) -> None:
    """command と同名（または COMMAND_SKILL_ALIASES で対応づけた）skill の allowed-tools が一致するか."""
    name = plugin_dir.name
    cmd_dir = plugin_dir / "commands"
    skill_dir = plugin_dir / "skills"
    if not cmd_dir.is_dir():
        return
    for cmd_md in sorted(cmd_dir.glob("*.md")):
        stem = cmd_md.stem
        skill_md = skill_dir / stem / "SKILL.md"
        if not skill_md.is_file():
            alias = COMMAND_SKILL_ALIASES.get((name, stem))
            if alias is None:
                continue
            skill_md = skill_dir / alias / "SKILL.md"
            if not skill_md.is_file():
                errors.append(
                    f"[tools:{name}] COMMAND_SKILL_ALIASES の参照先 skill が存在しない: "
                    f"'{stem}' -> skills/{alias}/SKILL.md"
                )
                continue
        cmd_fm = parse_frontmatter(cmd_md) or ""
        skill_fm = parse_frontmatter(skill_md) or ""
        cmd_tools = parse_tools(cmd_fm)
        skill_tools = parse_tools(skill_fm)
        if cmd_tools != skill_tools:
            errors.append(
                f"[tools:{name}] allowed-tools mismatch for '{stem}' "
                f"(command={cmd_tools} skill={skill_tools})"
            )


def check_hooks_safety(plugin_dir: Path, errors: list[str]) -> None:
    """hooks.json で参照されているスクリプトが safe_hook_init を呼んでいるか検証する.

    hooks/scripts/ 直下の helper スクリプト（hooks.json に登場しないもの）は検査対象外.
    パス解決は _hook_script_paths（args[] exec 形式 / legacy command 文字列の両対応）に
    委譲する. 旧実装は command フィールドのみを正規表現で走査していたため, 全プラグインが
    exec 形式（CC 2.1.139+）へ移行した後は参照が常に空＝検証が空振りしていた.
    """
    name = plugin_dir.name
    for script in _hook_script_paths(plugin_dir, None):
        if "safe_hook_init" not in read_text(script):
            errors.append(f"[hooks:{name}] hook script missing safe_hook_init: {script.relative_to(ROOT)}")


def check_safe_hook_sync(plugin_dir: Path, errors: list[str]) -> None:
    name = plugin_dir.name
    hooks_dir = plugin_dir / "hooks"
    if not hooks_dir.is_dir():
        return
    if not CANONICAL_SAFE_HOOK.is_file():
        errors.append(f"[safe-hook-sync] canonical missing: {CANONICAL_SAFE_HOOK.relative_to(ROOT)}")
        return
    replica = hooks_dir / "lib" / "safe-hook.sh"
    if not replica.is_file():
        errors.append(f"[safe-hook-sync:{name}] replica missing: {replica.relative_to(ROOT)}")
        return
    if replica.read_bytes() != CANONICAL_SAFE_HOOK.read_bytes():
        errors.append(f"[safe-hook-sync:{name}] diverged from canonical: {replica.relative_to(ROOT)}")


def check_byte_replicas(errors: list[str]) -> None:
    """ファイルごと複製したファイル（md / sh）が正本と byte-identical かを検証する（plugin 跨ぎ）."""
    tag = "byte-replica"
    for canonical, replicas in BYTE_REPLICAS.items():
        if not canonical.is_file():
            errors.append(f"[{tag}] canonical missing: {canonical.relative_to(ROOT)}")
            continue
        body = canonical.read_bytes()
        for replica in replicas:
            if not replica.is_file():
                errors.append(f"[{tag}] replica missing: {replica.relative_to(ROOT)}")
            elif replica.read_bytes() != body:
                errors.append(
                    f"[{tag}] diverged from canonical ({canonical.relative_to(ROOT)}): "
                    f"{replica.relative_to(ROOT)}"
                )


def _normalize_section(text: str) -> str:
    """節本文を hash 可能な正規形にする（行末空白の除去 + 前後の空行の除去）.

    末尾空白やファイル末尾の改行だけで pin が壊れると, 実質無変更の編集で
    消費サイト確認を強要することになるため, そこだけは吸収する.
    """
    lines = [line.rstrip() for line in text.splitlines()]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def _iter_unfenced_lines(lines: list[str]) -> list[tuple[int, str]]:
    """フェンス付きコードブロックの外にある行だけを (行 index, 本文) で返す.

    見出し検出と pin 収集の両方がこれを通る. 片方だけフェンスを追跡していると,
    「解説のコードブロックに書いた記法例が生きた pin になる」ような非対称が生まれる.

    バッククォートの始まりの行は, 後ろにバッククォートがあれば行頭の行内コード
    （例: ```` ```x``` ````）なので外側の行として返す（CommonMark の info string の制約. `~~~` には無い）.
    """
    out: list[tuple[int, str]] = []
    fence: str | None = None
    for i, line in enumerate(lines):
        fm = re.match(r"^\s*(`{3,}|~{3,})", line)
        if fm and fence is None and fm.group(1)[0] == "`" and "`" in line[fm.end():]:
            fm = None
        if fm:
            tok = fm.group(1)
            if fence is None:
                fence = tok
            elif tok[0] == fence[0] and len(tok) >= len(fence):
                fence = None
            continue
        if fence is None:
            out.append((i, line))
    return out


def _markdown_headings(lines: list[str]) -> list[tuple[int, int, str]]:
    """フェンス付きコードブロックの外にある見出しだけを (行 index, レベル, テキスト) で返す.

    フェンスを追跡しないと, bash コードブロック内のコメント行（`# ...`）が
    level 1 の見出しとして拾われ, 節がそこで打ち切られる. このリポジトリの
    references は実行手順として bash 片を多用するため, 構造的に踏みやすい.
    """
    heads: list[tuple[int, int, str]] = []
    for i, line in _iter_unfenced_lines(lines):
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            heads.append((i, len(m.group(1)), m.group(2).strip()))
    return heads


def _anchor_matches(anchor: str, htext: str) -> bool:
    """見出しテキストが anchor に一致するか（番号 anchor の前方一致の暴発を両側から塞ぐ）.

    anchor の直後に区切り（`.` / 半角空白 / 全角括弧 `（`）を要求し, **さらにその次が数字でないこと**を求める:

    - `1` は `13. …` に当たらない（区切り要求。従来から）
    - `8` は `8.5. …` に当たらない（数字の除外。`8. …` にだけ当たる）
    - `精読の解説` は `精読の解説（Step 6 / 読み合わせ）` に当たる（全角括弧. GitHub issue #538）

    数字の除外が無いと, 正本から `## 8.` が消えた・節を並べ替えたといった通常の編集で
    `#8` の pin が黙って `## 8.5` へ吸着し, 「pin は ok なのに本体は無保護」になる.

    全角括弧が無いと, `（Step 6 / …）` や行内コードを括弧書きに含む見出しはどの anchor でも引けない
    （anchor に空白を書けず, 行内コードは pin の走査で取り除かれ, 空白の次の数字は除外される）.
    """
    if htext == anchor:
        return True
    if not htext.startswith(anchor):
        return False
    rest = htext[len(anchor) :]
    if rest[0] not in ". （":
        return False
    return not (len(rest) > 1 and rest[1].isdigit())


def _anchor_hit_count(path: Path, anchor: str) -> int:
    heads = _markdown_headings(read_text(path).splitlines())
    return sum(1 for _, _, htext in heads if _anchor_matches(anchor, htext))


def _slice_section(path: Path, anchor: str | None) -> str | None:
    """正本 md から `anchor` の節を切り出す（anchor が None ならファイル全体）.

    anchor は見出しテキストの前方一致で当てる（`## 3.5. 可変部の…` に対し `3.5`）.
    一致規則は `_anchor_matches`（`1` は `13.` に, `8` は `8.5.` に当たらない）.
    節の範囲は見出し行から, 同レベル以上の次の見出しの直前まで.
    見出しの判定は `_markdown_headings` に委ね, フェンス内の `#` 行は見出しにしない.
    **一致が 0 件でも 2 件以上でも None**（呼び出し側が理由を分けて error にする）.

    **`## 8` は同レベルの `## 8.5` を含まない**（節の区切りは見出しレベルで決まり,
    anchor 番号の階層では決まらない）. `8.5` を保護したいなら別 pin を打つ.
    """
    return _slice_section_text(read_text(path), anchor)


def _slice_section_text(text: str, anchor: str | None) -> str | None:
    """`_slice_section` の本体. 書き込む前の本文にも使うので分けてある."""
    if anchor is None:
        return _normalize_section(text)
    lines = text.splitlines()
    heads = _markdown_headings(lines)
    hits = [pos for pos, (_, _, htext) in enumerate(heads) if _anchor_matches(anchor, htext)]
    if len(hits) != 1:
        return None
    start, level, _ = heads[hits[0]]
    end = next((i for i, lv, _ in heads[hits[0] + 1 :] if lv <= level), len(lines))
    return _normalize_section("\n".join(lines[start:end]))


def _has_live_pin(text: str) -> bool:
    """本文に「生きた」pin 宣言が含まれるか（フェンス内・行内コード片の記法例は数えない）."""
    return any(
        SSOT_PIN_RE.search(INLINE_CODE_RE.sub("", raw))
        for _, raw in _iter_unfenced_lines(text.splitlines())
    )


def _digest_section(section: str) -> str:
    return hashlib.sha256(section.encode("utf-8")).hexdigest()[:SSOT_PIN_LEN]


def _canonical_digest(path: Path, anchor: str | None) -> str | None:
    section = _slice_section(path, anchor)
    return None if section is None else _digest_section(section)


def _outside_nested_checkouts(paths: list[Path]) -> list[Path]:
    """`.git` 配下と, 入れ子の checkout（`.git` を持つ ROOT 配下のディレクトリ）の中を除く.

    `.claude/worktrees/` には別セッションの作業ツリーが置かれ, 同じファイルの別版を持つ.
    走査に入れると本体の正本と突き合わせて無関係な不一致を出し（pre-commit が止まる）,
    `--update-ssot-pins` は別セッションのファイルを書き換えてしまう.
    """
    nested: dict[Path, bool] = {}

    def inside(path: Path) -> bool:
        parts = path.relative_to(ROOT).parts
        for depth in range(1, len(parts)):
            d = ROOT.joinpath(*parts[:depth])
            if d not in nested:
                nested[d] = (d / ".git").exists()
            if nested[d]:
                return True
        return False

    return [p for p in paths if ".git" not in p.relative_to(ROOT).parts and not inside(p)]


def _iter_ssot_pins() -> tuple[list[tuple[Path, int, re.Match[str]]], list[str]]:
    """リポジトリ内の全 md から SSOT pin 宣言を収集する（配置場所で運用範囲を決める）.

    戻り値は (収集できた pin, 記法不正の位置). **フェンス内と行内コード片は走査しない** —
    doc に書いた記法例が「生きた pin」になると, 正本の編集で無関係な作業まで止まり,
    `--update-ssot-pins` が解説文中のハッシュを黙って書き換えてしまう.
    """
    hits: list[tuple[Path, int, re.Match[str]]] = []
    malformed: list[str] = []
    for path in _outside_nested_checkouts(sorted(ROOT.rglob("*.md"))):
        for i, raw in _iter_unfenced_lines(read_text(path).splitlines()):
            line = INLINE_CODE_RE.sub("", raw)
            found = list(SSOT_PIN_RE.finditer(line))
            for m in found:
                hits.append((path, i + 1, m))
            if len(SSOT_PIN_LOOSE_RE.findall(line)) > len(found):
                malformed.append(f"{path.relative_to(ROOT)}:{i + 1}")
    return hits, malformed


def pins_to_restamp(changes: dict[str, tuple[str, str]]) -> tuple[list[str], list[str]]:
    """変更（repo 相対パス → (前, 後)）を入れた状態で, 打ち直しが要る pin を返す.

    戻り値は (今回の変更で正本の節が動いた pin, 今回は動いていないが前からずれている pin).
    後者も返すのは, `--update-ssot-pins` が repo 全体に効き, 確認していない pin まで打ち直すため.
    前者のうち変更の前から hash と合わないものには, 版ラベル以外も変わっている旨を添える
    （hash がダミーの新規 pin は除く）.
    pin の記法・anchor の誤りと自己参照は `check_ssot_pins` が出すので, ここでは飛ばす.
    """
    moved: list[str] = []
    stale: list[str] = []
    pins, _ = _iter_ssot_pins()
    for path, lineno, m in pins:
        raw_path, anchor = m.group("path"), m.group("anchor")
        canonical = ROOT / raw_path
        if not canonical.is_file() or canonical.suffix != ".md" or canonical.resolve() == path.resolve():
            continue
        change = changes.get(Path(raw_path).as_posix())
        before, after = change if change else (read_text(canonical),) * 2
        section = _slice_section_text(after, anchor)
        if section is None or _has_live_pin(section) or _digest_section(section) == m.group("hash"):
            continue
        entry = f"{raw_path}" + (f" `{anchor}`" if anchor else "") + f" <- {path.relative_to(ROOT)}:{lineno}"
        old = _slice_section_text(before, anchor)
        if old == section:
            stale.append(entry)
        elif old is not None and m.group("hash") not in ("0" * SSOT_PIN_LEN, _digest_section(old)):
            moved.append(f"{entry}（版ラベル以外も変わっている）")
        else:
            moved.append(entry)
    return moved, stale


def _hype_word_docs() -> list[Path]:
    """煽りの語を調べる md. eval の入力（`<plugin>/evals/` と fixture の中身）は文が試料なので外す."""
    docs = [*ROOT.glob("*.md"), *(ROOT / "evals").glob("*.md"), *(ROOT / "evals/fixtures").glob("*/README.md")]
    for d in HYPE_WORD_DOC_DIRS:
        docs += (ROOT / d).rglob("*.md")
    for manifest in ROOT.glob("*/.claude-plugin/plugin.json"):
        plugin = manifest.parent.parent
        docs += (p for p in plugin.rglob("*.md") if p.relative_to(plugin).parts[0] != "evals")
    return _outside_nested_checkouts(sorted(set(docs)))


def _prose_lines(text: str) -> list[tuple[int, str]]:
    """フェンス・行内コード・引用を除いた (行 index, 本文). 行内コードと引用は, 同じ段落・項目の中なら改行をまたいでも除く."""
    blocks: list[list[tuple[int, str]]] = []
    for i, raw in _iter_unfenced_lines(text.splitlines()):
        line = raw.strip()
        if not blocks or not line or PROSE_BREAK_RE.match(line) or blocks[-1][-1][0] != i - 1:
            blocks.append([])
        blocks[-1].append((i, line))
    out: list[tuple[int, str]] = []
    for block in blocks:
        body = _drop_keeping_lines(INLINE_CODE_RE, "\n".join(line for _, line in block))
        # 入れ子の引用は内側から外す
        while (unquoted := _drop_keeping_lines(QUOTED_RE, body)) != body:
            body = unquoted
        out += zip((i for i, _ in block), body.split("\n"))
    return out


def _drop_keeping_lines(pattern: re.Pattern[str], text: str) -> str:
    return pattern.sub(lambda m: "\n" * m.group().count("\n"), text)


def check_hype_words(errors: list[str]) -> None:
    for path in _hype_word_docs():
        for i, line in _prose_lines(read_text(path)):
            for word in HYPE_WORDS:
                if word in line:
                    errors.append(
                        f"[hype-words] 煽りの語「{word}」が地の文にある（消すか、何がどれだけかを書く。"
                        f"語を例に挙げるなら「」か行内コードに入れる）: {path.relative_to(ROOT)}:{i + 1}"
                    )


REVIEW_MISSES = Path(".claude-plugin/review-misses.json")
REVIEW_MISS_KEYS = {"issue", "miss", "category", "rule", "test"}
REVIEW_MISS_TESTS = Path(".claude-plugin/scripts/tests")
#: 区分の正本（CATEGORIES）.
REVIEW_MISS_VOCAB = Path("code-review/scripts/lib/review_miss.py")


def _top_level_nodes(path: Path) -> list[ast.stmt]:
    """python ファイルの最上位の文. ファイルが無いか構文が壊れていれば空."""
    try:
        return ast.parse(read_text(path)).body
    except (OSError, SyntaxError):
        return []


def _review_miss_categories() -> set[str]:
    """`review_miss.py` の CATEGORIES のキー. 読めなければ空."""
    for node in _top_level_nodes(ROOT / REVIEW_MISS_VOCAB):
        if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict)
                and any(isinstance(t, ast.Name) and t.id == "CATEGORIES" for t in node.targets)):
            return {k.value for k in node.value.keys if isinstance(k, ast.Constant)}
    return set()


def _never_confirms(node: ast.AST) -> bool:
    """テストのクラスかメソッドが, 無条件に飛ばされるか, 失敗しても通る（expectedFailure）か.

    skipIf / skipUnless は, 条件が定数のときだけ True. ほかの条件なら走る環境がある.
    """
    for d in node.decorator_list:
        name = ast.unparse(d.func if isinstance(d, ast.Call) else d).removeprefix("unittest.")
        cond = d.args[0] if isinstance(d, ast.Call) and d.args else None
        if (name in ("skip", "expectedFailure")
                or isinstance(cond, ast.Constant) and (name, bool(cond.value)) in (("skipIf", True), ("skipUnless", False))):
            return True
    first = node.body[1:] if ast.get_docstring(node) is not None else node.body
    return bool(first) and ast.unparse(first[0]).startswith(("self.skipTest(", "raise unittest.SkipTest", "raise SkipTest"))


def _last_binding(body: list[ast.stmt], name: str) -> ast.AST | None:
    """`body` の直下で `name` を最後に定義・代入した文. 先の定義は上書きされて, unittest に拾われない."""
    found = None
    for node in body:
        targets = node.targets if isinstance(node, ast.Assign) else []
        if getattr(node, "name", None) == name or any(isinstance(t, ast.Name) and t.id == name for t in targets):
            found = node
    return found


def _review_miss_test_exists(ref: str) -> bool:
    """`<ファイル名>::<クラス>.<メソッド>` のテストが, 基底クラスのあるクラスの本体に定義されていて, 失敗を知らせられるか."""
    m = re.fullmatch(r"(test_\w+\.py)::(\w+)\.(test_\w+)", ref)
    if m is None:
        return False
    cls = _last_binding(_top_level_nodes(ROOT / REVIEW_MISS_TESTS / m.group(1)), m.group(2))
    if not isinstance(cls, ast.ClassDef) or not cls.bases or _never_confirms(cls):
        return False
    fn = _last_binding(cls.body, m.group(3))
    return isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and not _never_confirms(fn)


def check_review_misses(errors: list[str]) -> None:
    """見逃しの台帳の行が指す決まりとテストが残っているか（GitHub issue #872）.

    行を足すのは, レビューの見逃しを受けて, レビューの手順・係・検査を直したとき. 見つかった不具合だけを
    直した回と, 決まりはあってもその種類の見逃しを探す係に届かない回は, 受け持つものが無いので足さない.
    1 つの issue に見逃しが 2 つあれば 2 行にする.

      issue     直した GitHub issue の番号
      miss      何を見逃したか. 公開の repo に載るので, 業務の名前・コード・指摘の写しを書かない
      category  原因の区分（`review_miss.py` の CATEGORIES のキー）
      rule      受け持つ決まり. `file` は repo のルートからのパス, `text` はその中にちょうど 1 回出る文
                （2 回出ると, 片方を消しても気づけない）で, 見出しではなく役割を述べた所を選ぶ
                （見出しだけだと, 手順の本文を消しても気づけない）
      test      再発を確かめるテスト（`<ファイル名>::<クラス>.<メソッド>`）. 無ければ null（決まりの文だけを見る）

    決まりを言い換えた・移したときは, 役割が残っていることを確かめて行を書き直す. 決まりをやめるときは,
    やめる理由を PR に書いて行を消す.
    """
    try:
        rows = json.loads(read_text(ROOT / REVIEW_MISSES))["misses"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        errors.append(f"[review-misses] 台帳を読めない（{type(e).__name__}）: {REVIEW_MISSES}")
        return
    if not isinstance(rows, list) or not rows:
        errors.append(f"[review-misses] 台帳に行が無い: {REVIEW_MISSES}")
        return
    categories = _review_miss_categories()
    if not categories:
        errors.append(f"[review-misses] 区分の一覧 CATEGORIES を読めない: {REVIEW_MISS_VOCAB}")
    for n, row in enumerate(rows, 1):
        where = f"{REVIEW_MISSES} の {n} 件目"
        rule = row.get("rule") if isinstance(row, dict) else None
        if (not isinstance(rule, dict) or set(row) != REVIEW_MISS_KEYS or set(rule) != {"file", "text"}
                or type(row["issue"]) is not int
                or not all(isinstance(s, str) and s.strip() for s in (row["miss"], row["category"], *rule.values()))
                or not (row["test"] is None or isinstance(row["test"], str))
                or Path(rule["file"]).is_absolute() or ".." in Path(rule["file"]).parts):
            errors.append(f"[review-misses] 行の形が違う（書き方は check_review_misses の docstring）: {where}")
            continue
        where += f"（#{row['issue']} {row['miss']}）"
        if categories and row["category"] not in categories:
            errors.append(f"[review-misses] 区分 `{row['category']}` が CATEGORIES に無い: {where}")
        path = ROOT / rule["file"]
        # HTML コメントで囲んだ決まりは, 係への指示として働かない
        count = re.sub(r"<!--.*?-->", "", read_text(path), flags=re.S).count(rule["text"]) if path.is_file() else 0
        if count != 1:
            found = "ファイルが無い" if not path.is_file() else f"HTML コメントの外に {count} 回出る"
            errors.append(
                f"[review-misses] 見逃しを受け持つ決まりの文が 1 つに決まらない（{found}）: {rule['file']} の"
                f"「{rule['text']}」. 消したのなら決まりを戻す. 言い換え・移動なら役割が残っているかを確かめて"
                f"台帳の行を直す: {where}"
            )
        if row["test"] is not None and not _review_miss_test_exists(row["test"]):
            errors.append(
                f"[review-misses] 再発を確かめるテストが無いか, 失敗を知らせない形になっている（常に飛ばす・expectedFailure・後ろで上書き）: {row['test']}. 消した・飛ばしたのなら戻す. "
                f"改名・移動なら台帳の行を直す: {where}"
            )


def check_ssot_pins(errors: list[str], update: bool = False) -> int:
    """`<!-- SSOT: <path>#<anchor> @<hash> -->` を正本の実ハッシュと突合する.

    routing-axes 同期は「区間が byte-identical であること」を検証するが,
    doc → doc の伝播関係の多くは **言い換え / 要約** なので一致比較にはできない.
    pin は「正本のこの節を見て書いた」という状態を持たせ, 正本が変わったら
    消費サイトを確認して pin を打ち直す, という手順を機械強制するためのもの
    （内容の一致は要求しない。git 履歴に依存しないので後追い・CI でも検出できる）.

    update=True のとき pin を実ハッシュへ書き換える（明示操作。pre-commit では行わない）.
    戻り値は書き換えた pin の数.
    """
    updated = 0
    per_file: dict[Path, list[tuple[re.Match[str], str]]] = {}
    pins, malformed = _iter_ssot_pins()
    for bad in malformed:
        errors.append(
            "[ssot-pin] pin 記法が不正で検証されない（hash は 8 桁の小文字 hex。"
            f"新規 pin は @00000000 で置いて `--update-ssot-pins` で確定させる）: {bad}"
        )
    for path, lineno, m in pins:
        rel = path.relative_to(ROOT)
        raw_path, anchor, pinned = m.group("path"), m.group("anchor"), m.group("hash")
        canonical = ROOT / raw_path
        loc = f"{rel}:{lineno}"
        if not canonical.is_file():
            errors.append(f"[ssot-pin] canonical missing (repo ルート相対で書く): {raw_path} <- {loc}")
            continue
        if canonical.suffix != ".md":
            errors.append(f"[ssot-pin] canonical は md のみ対応: {raw_path} <- {loc}")
            continue
        if canonical.resolve() == path.resolve():
            errors.append(f"[ssot-pin] 自己参照の pin は無意味: {loc}")
            continue
        section = _slice_section(canonical, anchor)
        if section is None:
            hit = _anchor_hit_count(canonical, anchor) if anchor else 0
            if hit > 1:
                errors.append(
                    f"[ssot-pin] anchor '{anchor}' が {raw_path} の見出し {hit} 件に一致（曖昧）。"
                    f"どの節を指すか一意になる anchor にする <- {loc}"
                )
            else:
                errors.append(f"[ssot-pin] anchor '{anchor}' が {raw_path} に見つからない <- {loc}")
            continue
        if _has_live_pin(section):
            # pin した節が自身も pin を含むと, 相手の pin を打ち直すたびに正本の内容が変わり,
            # こちらの pin も stale になる（相互 pin では打ち直しが収束しない）.
            # anchor の有無に依らず掛ける: 「pin は節の直上に置く」という自然な整理をした瞬間に
            # 3 経路が恒久的に赤になり, --update-ssot-pins を何度打っても解けなくなるため.
            errors.append(
                f"[ssot-pin] pin した節が自身も pin を含む（打ち直しが収束しない）。"
                f"pin 宣言を含まない節を指すか, 宣言をファイル冒頭（最初の見出しより前）へ寄せる:"
                f" {raw_path} <- {loc}"
            )
            continue
        actual = _digest_section(section)
        if actual == pinned:
            continue
        if update:
            per_file.setdefault(path, []).append((m, actual))
            continue
        errors.append(
            f"[ssot-pin] 正本 {raw_path}"
            + (f" `{anchor}`" if anchor else "")
            + f" が pin @{pinned} から変わっている（実 @{actual}）。"
            f"消費サイトへ伝播したか確認し pin を打ち直す: {loc}"
        )

    for path, pins in per_file.items():
        text = read_text(path)
        for m, actual in pins:
            text = text.replace(m.group(0), m.group(0).replace(f"@{m.group('hash')}", f"@{actual}"))
            updated += 1
        path.write_text(text, encoding="utf-8")
        print(f"  updated {len(pins)} pin(s): {path.relative_to(ROOT)}", file=sys.stderr)
    return updated


def _extract_marked_region(path: Path, start: str, end: str, tag: str,
                           errors: list[str]) -> str | None:
    """マーカー行に挟まれた区間を dedent して返す（マーカー行は含めない）.

    消費サイトはリスト内などで一様なインデントを付けてよいため、
    textwrap.dedent で共通インデントを外してから比較する（それ以外の差分は fail）.

    マーカーは**行の完全一致**で拾う. フェンス内でも拾うのが仕様 —
    comment-polish.md の区間は reviewer に渡すプロンプト本文, すなわちフェンスの中にある.
    ここに `_iter_unfenced_lines` を挟むと検査対象が静かにゼロになる（テストで固定済み）.
    """
    rel = path.relative_to(ROOT)
    lines = read_text(path).splitlines()
    starts = [i for i, l in enumerate(lines) if l.strip() == start]
    ends = [i for i, l in enumerate(lines) if l.strip() == end]
    if len(starts) != 1 or len(ends) != 1:
        errors.append(
            f"[{tag}] marker count invalid (START={len(starts)}, END={len(ends)}, 期待は各1): {rel}"
        )
        return None
    if ends[0] <= starts[0]:
        errors.append(f"[{tag}] END marker precedes START: {rel}")
        return None
    region = lines[starts[0] + 1 : ends[0]]
    return textwrap.dedent("\n".join(region))


def _extract_routing_axes(path: Path, errors: list[str]) -> str | None:
    return _extract_marked_region(path, ROUTING_AXES_START, ROUTING_AXES_END,
                                  "routing-axes-sync", errors)


def check_routing_axes_sync(errors: list[str]) -> None:
    """spec ルーティング 3 軸コアの delimiter 区間が正本と一致するかを検証する（plugin 跨ぎ）."""
    if not CANONICAL_ROUTING_AXES.is_file():
        errors.append(f"[routing-axes-sync] canonical missing: {CANONICAL_ROUTING_AXES.relative_to(ROOT)}")
        return
    canonical = _extract_routing_axes(CANONICAL_ROUTING_AXES, errors)
    if canonical is None:
        return
    for consumer in ROUTING_AXES_CONSUMERS:
        if not consumer.is_file():
            errors.append(f"[routing-axes-sync] consumer missing: {consumer.relative_to(ROOT)}")
            continue
        region = _extract_routing_axes(consumer, errors)
        if region is None:
            continue
        if region != canonical:
            errors.append(
                f"[routing-axes-sync] diverged from canonical "
                f"({CANONICAL_ROUTING_AXES.relative_to(ROOT)}): {consumer.relative_to(ROOT)}"
            )


def _check_region_sync(errors: list[str], tag: str, canonical_path: Path, consumers: list[Path],
                       start: str, end: str) -> None:
    """正本の区間と各消費サイトの区間が一致するかを検証する（comment-rule / doc-sync-rule 共通）."""
    if not canonical_path.is_file():
        errors.append(f"[{tag}] canonical missing: {canonical_path.relative_to(ROOT)}")
        return
    canonical = _extract_marked_region(canonical_path, start, end, tag, errors)
    if canonical is None:
        return
    for consumer in consumers:
        if not consumer.is_file():
            errors.append(f"[{tag}] consumer missing: {consumer.relative_to(ROOT)}")
            continue
        region = _extract_marked_region(consumer, start, end, tag, errors)
        if region is None:
            continue
        if region != canonical:
            errors.append(
                f"[{tag}] diverged from canonical "
                f"({canonical_path.relative_to(ROOT)}): {consumer.relative_to(ROOT)}"
            )


def check_comment_rule_sync(errors: list[str]) -> None:
    """コードコメント規約 2 観点の区間が正本と一致するかを検証する（.claude/rules/code-comments.md / plugin 跨ぎ）."""
    _check_region_sync(errors, "comment-rule-sync", CANONICAL_COMMENT_RULE, COMMENT_RULE_CONSUMERS,
                       COMMENT_RULE_START, COMMENT_RULE_END)


def check_doc_sync_rule_sync(errors: list[str]) -> None:
    """文書整合の検出規則の区間が正本と一致するかを検証する（code-review / issue-workflow 跨ぎ）."""
    _check_region_sync(errors, "doc-sync-rule-sync", CANONICAL_DOC_SYNC_RULE, DOC_SYNC_RULE_CONSUMERS,
                       DOC_SYNC_RULE_START, DOC_SYNC_RULE_END)


def check_backend_detect_sync(errors: list[str]) -> None:
    """issue-workflow の Phase 0（backend 検出）区間が正本と一致するかを検証する."""
    tag = "backend-detect-sync"
    if not CANONICAL_BACKEND_DETECT.is_file():
        errors.append(f"[{tag}] canonical missing: {CANONICAL_BACKEND_DETECT.relative_to(ROOT)}")
        return
    canonical = _extract_marked_region(CANONICAL_BACKEND_DETECT, BACKEND_DETECT_START,
                                       BACKEND_DETECT_END, tag, errors)
    if canonical is None:
        return
    consumers = [p for p in sorted(ROOT.glob(BACKEND_DETECT_GLOB))
                 if BACKEND_DETECT_START in read_text(p) or BACKEND_DETECT_END in read_text(p)]
    if len(consumers) < BACKEND_DETECT_MIN_CONSUMERS:
        errors.append(
            f"[{tag}] 区間を持つ SKILL.md が {len(consumers)} 件（期待は {BACKEND_DETECT_MIN_CONSUMERS} 件以上）。"
            f"マーカーを消していないか確認する: {BACKEND_DETECT_GLOB}"
        )
    for consumer in consumers:
        region = _extract_marked_region(consumer, BACKEND_DETECT_START, BACKEND_DETECT_END, tag, errors)
        if region is None:
            continue
        if region != canonical:
            errors.append(
                f"[{tag}] diverged from canonical "
                f"({CANONICAL_BACKEND_DETECT.relative_to(ROOT)}): {consumer.relative_to(ROOT)}"
            )


def _marker_item(text: str) -> str:
    """COMMENT-POLISH マーカーを含む箇条（マーカーの行から, 字下げされた後続行まで）.

    ファイル全体で探すと, 別の行（説明文など）にフルパスがあるだけで attach 行のパスが
    短い形に戻っても通る（issue #282）. 継続行まで含めるのは, 長い箇条を折り返したときに
    パスが次の行へ移っても誤って止めないため.
    """
    m = COMMENT_POLISH_MARKER_RE.search(text)
    if not m:
        return ""
    lines = text.splitlines()
    first = text.count("\n", 0, m.start())
    last = text.count("\n", 0, m.end())
    while last + 1 < len(lines) and lines[last + 1][:1] in (" ", "\t"):
        last += 1
    return "\n".join(lines[first:last + 1])


def check_comment_polish_wiring(errors: list[str]) -> None:
    """B 系統の連結可否が self-review=attach / review=detach で宣言されているか."""
    tag = "comment-polish-wiring"
    for path, expected in COMMENT_POLISH_WIRING.items():
        if not path.is_file():
            errors.append(f"[{tag}] SKILL.md missing: {path.relative_to(ROOT)}")
            continue
        text = skill_text_with_split(path)
        modes = COMMENT_POLISH_MARKER_RE.findall(text)
        if len(modes) != 1:
            errors.append(
                f"[{tag}] COMMENT-POLISH マーカーは各 SKILL.md にちょうど 1 個（分けた skill は phase ファイルを含めて）"
                f"（実際 {len(modes)} 個）: {path.relative_to(ROOT)}"
            )
            continue
        if modes[0] != expected:
            errors.append(
                f"[{tag}] 宣言が期待と違う（期待 {expected} / 実際 {modes[0]}）: "
                f"{path.relative_to(ROOT)}"
            )
            continue
        if expected == "attach" and COMMENT_POLISH_PROMPT not in _marker_item(text):
            errors.append(
                f"[{tag}] attach を宣言しているのに, マーカーの箇条でプロンプトをフルパス "
                f"`{COMMENT_POLISH_PROMPT}` で Read 対象に渡していない（無ければ B 系統が silent に"
                f"不発し, 短い形では agent の Read が失敗する）: {path.relative_to(ROOT)}"
            )


def _parse_schema_markers_script(text: str) -> tuple[dict[tuple[str, str], int] | None, str]:
    """`SCHEMA_MARKERS = {...}` を python リテラルとして読む（実装側 = 実データの正）.

    失敗時は `(None, 理由)` を返す. **理由を分けるのは誤診断を避けるため** — 一律
    「記法変更か構文エラー」と言うと, 値の型が違うだけの回に対して誤った是正先を指す.

    `bool` を弾くのは Python の `isinstance(True, int)` が真になるため.
    `{"schema": True}` は doc の `1` と `True == 1` で**一致扱いのまま素通り**し,
    publish される JSON には `true` が入る（値の誤りを黙って通す唯一の経路だった）.
    """
    m = re.search(r"^SCHEMA_MARKERS\s*=\s*(\{.*?^\})", text, re.S | re.M)
    if not m:
        return None, "`SCHEMA_MARKERS = {` から行頭 `}` までを見つけられない（記法変更か閉じ括弧のインデント）"
    try:
        raw = ast.literal_eval(m.group(1))
    except (ValueError, SyntaxError) as e:
        return None, f"python リテラルとして評価できない（{e}）"
    if not isinstance(raw, dict):
        return None, f"dict ではない（{type(raw).__name__}）"
    out: dict[tuple[str, str], int] = {}
    for field, marks in raw.items():
        if not isinstance(marks, dict):
            return None, f"`{field}` の値が dict ではない（{type(marks).__name__}）"
        for key, value in marks.items():
            if isinstance(value, bool) or not isinstance(value, int):
                return None, f"`{field}.{key}` の値が整数ではない（{value!r}）"
            out[(str(field), str(key))] = value
    return out, ""


SCHEMA_MARKERS_ROW_RE = re.compile(
    r"^\|\s*`([A-Za-z0-9_]+)`\s*\|\s*`([A-Za-z0-9_]+)`\s*\|\s*(\d+)\s*\|\s*$"
)


def _parse_schema_markers_doc(section: str) -> tuple[dict[tuple[str, str], int], list[str]]:
    """doc の「版マーカーの現行値」表を読む（| `field` | `marker` | N |）.

    **節全体ではなく「最初のテーブルブロック」だけを見る**. anchor の節は次の同レベル以上の
    見出しまで（実測 193 行）に及び, `## 16` は payload 契約の本体なので同型の表が今後
    増えうる. 節全体に findall を掛けると **後方の同型行が dict の後勝ちで正本を上書きする**
    （実測: 節末尾に 1 行足すと `gate_schema` が 3 → 2 に化けた）.

    重複キーは呼び出し側で error にする（黙って後勝ちにしない）.
    """
    lines = section.splitlines()
    start = next((i for i, l in enumerate(lines) if l.lstrip().startswith("|")), None)
    if start is None:
        return {}, []
    out: dict[tuple[str, str], int] = {}
    dups: list[str] = []
    for line in lines[start:]:
        if not line.lstrip().startswith("|"):
            break                      # テーブルブロックの終わり
        m = SCHEMA_MARKERS_ROW_RE.match(line)
        if not m:
            continue                   # 区切り行（|---|）とヘッダ行
        key = (m.group(1), m.group(2))
        if key in out:
            dups.append(f"{key[0]}.{key[1]}")
        out[key] = int(m.group(3))
    return out, dups


def check_schema_markers_sync(errors: list[str]) -> None:
    """版マーカー定数が script と doc で同値かを検証する（GitHub issue #134）.

    **doc がずれても実データは壊れない**（注入するのはスクリプト）が, `## 16` は
    「どの版バケツが何を意味するか」の正本なので, ずれた時点で下流の層別解釈が誤る.
    実行時に即壊れないぶん気づけないので機械検証に寄せる（CLAUDE.md「決定的 hook > LLM 判定」）.

    **黙るのは「プラグインごと無い」ときだけ**（code-review 固有のチェックなので, プラグインを
    削除した repo で誤爆させない）. **片方だけ欠けているのは error** — script か doc の一方を
    リネーム / 移動しただけで保護が無言で外れると, #134 が塞いだ「強制力がコメント 1 行しかない」
    状態にリネーム 1 回で戻る（縮退の向きは `check_safe_hook_sync` / `check_routing_axes_sync`
    と揃える: 対象の存在でゲートし, 欠落は落とす）.
    """
    if not SCHEMA_MARKERS_PLUGIN.is_file():
        return
    missing = [p for p in (SCHEMA_MARKERS_SCRIPT, SCHEMA_MARKERS_DOC) if not p.is_file()]
    if missing:
        for p in missing:
            errors.append(
                f"[schema-markers] 突合対象が見つからない（移動・改名ならパス定数も直す）: "
                f"{p.relative_to(ROOT)}"
            )
        return
    script, why = _parse_schema_markers_script(read_text(SCHEMA_MARKERS_SCRIPT))
    if script is None:
        errors.append(
            f"[schema-markers] SCHEMA_MARKERS を読めない — {why}: "
            f"{SCHEMA_MARKERS_SCRIPT.relative_to(ROOT)}"
        )
        return
    section = _slice_section(SCHEMA_MARKERS_DOC, SCHEMA_MARKERS_DOC_ANCHOR)
    if section is None:
        errors.append(
            f"[schema-markers] doc に「{SCHEMA_MARKERS_DOC_ANCHOR}」節が無い（または複数ある）: "
            f"{SCHEMA_MARKERS_DOC.relative_to(ROOT)}"
        )
        return
    doc, dups = _parse_schema_markers_doc(section)
    rel_s, rel_d = SCHEMA_MARKERS_SCRIPT.relative_to(ROOT), SCHEMA_MARKERS_DOC.relative_to(ROOT)
    if not doc:
        errors.append(
            f"[schema-markers] doc の表を 1 行も読めない（`| \\`field\\` | \\`marker\\` | N |` 形式）: "
            f"{rel_d} `{SCHEMA_MARKERS_DOC_ANCHOR}`"
        )
        return
    for dup in dups:
        errors.append(f"[schema-markers] doc の表に `{dup}` が重複している（後勝ちで黙らせない）: {rel_d}")
    for key in sorted(script.keys() | doc.keys()):
        label = f"{key[0]}.{key[1]}"
        if key not in doc:
            errors.append(f"[schema-markers] `{label}` = {script[key]} が doc の表に無い: {rel_d}")
        elif key not in script:
            errors.append(f"[schema-markers] `{label}` が doc にあるが SCHEMA_MARKERS に無い: {rel_s}")
        elif script[key] != doc[key]:
            errors.append(
                f"[schema-markers] `{label}` の値がずれている（script={script[key]} / doc={doc[key]}）: "
                f"{rel_s} <-> {rel_d}"
            )


HEADING_NUM_RE = re.compile(r"^#{2,6}\s+(\d+(?:\.\d+)*)\.?\s")
ORPHAN_QUOTE_RE = re.compile(r"^>\s*$")
# 「この doc は番号見出しで参照される」規約が効く範囲. SKILL / references は
# `## 16` のような番号で相互参照するので, 重複は SSoT pin の anchor 曖昧一致と同型の実害になる.
#: doc lint の対象。**`skills/*/references/` を落とさない**（GitHub issue #177）:
#: 実測 76 ファイルが番号見出しの重複・孤立 `>` の検査外にあった
DOC_LINT_GLOBS = ["*/references/**/*.md", "*/skills/*/SKILL.md",
                  "*/skills/*/references/**/*.md"]


def check_doc_structure(plugin_dir: Path, errors: list[str]) -> None:
    """番号見出しの重複と blockquote の分断を検出する（doc lint）.

    どちらも**セルフレビューが実際に見逃した / 検出に agent 8 体を要した**型で,
    判定は行の走査だけで決まる（CLAUDE.md「決定的 hook > LLM 判定」）:

    - **番号見出しの重複**: 同一ファイルに `## 5` が 2 つあると, 他 doc からの
      `## 5` 参照がどちらを指すか決まらない（SSoT pin の anchor 曖昧一致と同型）.
    - **孤立した `>` 行**: blockquote の途中に見出しや段落を挿入すると, 継続行の
      `>` だけが残り, 後続の規範段落が別の節へ再親子化する.

    フェンス内は見ない（`_iter_unfenced_lines`）— コード例の `#` や `>` は見出し
    でも引用でもない.
    """
    name = plugin_dir.name
    seen: set[Path] = set()
    for pattern in DOC_LINT_GLOBS:
        for md in sorted(plugin_dir.glob(pattern.split("/", 1)[1])):
            if md in seen:
                continue
            seen.add(md)
            lines = read_text(md).splitlines()
            unfenced = _iter_unfenced_lines(lines)
            nums: dict[str, list[int]] = {}
            for i, line in unfenced:
                m = HEADING_NUM_RE.match(line)
                if m:
                    nums.setdefault(m.group(1), []).append(i + 1)
            for num, at in sorted(nums.items()):
                if len(at) > 1:
                    errors.append(
                        f"[doc-structure:{name}] 番号見出し `{num}` が重複している"
                        f"（他 doc からの番号参照が曖昧になる。行 {at}）: {md.relative_to(ROOT)}"
                    )
            for pos, (i, line) in enumerate(unfenced):
                if not ORPHAN_QUOTE_RE.match(line):
                    continue
                # **探索は次の見出しまで**. 節境界を越えて探すと,「引用が節末尾で終わり
                # 次が見出し」という正常な形まで孤立扱いになる（誤検知の主因）
                nxt = ""
                for _, l in unfenced[pos + 1:]:
                    if not l.strip():
                        continue
                    nxt = "" if l.lstrip().startswith("#") else l
                    break
                if nxt and not nxt.startswith(">"):
                    errors.append(
                        f"[doc-structure:{name}] 孤立した `>` 行（blockquote が分断されている）: "
                        f"{md.relative_to(ROOT)}:{i + 1}"
                    )


def _test_files() -> list[Path]:
    return _outside_nested_checkouts(sorted(ROOT.glob("**/tests/test_*.py")))


def check_test_collection(errors: list[str]) -> None:
    """`if __name__ == "__main__"` より後ろの TestCase を検出する.

    `unittest.main()` は `sys.exit()` するので, **後ろに置いたクラスは定義自体が
    評価されない**. discover 経路（CI / `run-tests.py`）は無事なので
    **直接実行だけ静かに件数が減り, しかも `OK` が出る**（実測: discover 41 /
    直接実行 33）. 「壊れているのに緑」の典型なのでファイル走査で潰す.
    """
    for path in _test_files():
        lines = read_text(path).splitlines()
        main_at = next((i for i, l in enumerate(lines) if l.startswith("if __name__")), None)
        if main_at is None:
            continue
        late = [i + 1 for i, l in enumerate(lines) if l.startswith("class ") and i > main_at]
        if late:
            errors.append(
                f"[test-collection] `if __name__` より後ろに TestCase がある"
                f"（直接実行で収集されない。行 {late}）: {path.relative_to(ROOT)}"
            )


def check_duplicate_test_bodies(errors: list[str]) -> None:
    """同一クラス内で本体が同一のテストメソッドを検出する.

    名前が別の主張をしているのに中身が同じ＝**独立に失敗しうる条件を持たない**.
    実測 2 回とも「別のことを検証しているつもり」の空振りテストだった.
    docstring は比較から外す（説明だけ違うのは同一とみなす）.

    **decorator と引数はキーに含める**: `@patch("mod.a")` / `@patch("mod.b")` や
    `@unittest.skipIf(...)` の有無は**本体が同じでも独立に失敗しうる**正当なテストで,
    これを重複と呼ぶと errors（= pre-commit ブロック）で正しいテストを止める.

    **本体が `pass` だけのものは対象外**: プレースホルダは「名前が主張する内容を
    検証していない」の対象ではないうえ, 3 つあると 2 件目以降が全部 1 件目の重複として
    報告される（実測）.
    """
    for path in _test_files():
        try:
            tree = ast.parse(read_text(path))
        except SyntaxError as e:
            errors.append(f"[test-duplicate] パースできない: {path.relative_to(ROOT)} ({e})")
            continue
        for cls in [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
            seen: dict[str, str] = {}
            for fn in [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test")]:
                body = [
                    n for n in fn.body
                    if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
                            and isinstance(n.value.value, str))
                ]
                if all(isinstance(n, ast.Pass) for n in body):
                    continue          # プレースホルダ（`pass` のみ）は比較対象にしない
                key = "|".join([
                    ast.dump(ast.Module(body=body, type_ignores=[])),
                    ast.dump(fn.args),
                    *(ast.dump(d) for d in fn.decorator_list),
                ])
                if key in seen:
                    errors.append(
                        f"[test-duplicate] `{cls.name}.{fn.name}` の本体が "
                        f"`{seen[key]}` と同一（名前が主張する内容を検証していない）: "
                        f"{path.relative_to(ROOT)}"
                    )
                else:
                    seen[key] = fn.name


VERSION_PLACEHOLDER = "vNEXT"


def read_plugin_version(plugin_dir: Path) -> str | None:
    try:
        return json.loads(read_text(plugin_dir / ".claude-plugin" / "plugin.json")).get("version")
    except (OSError, ValueError):
        return None


# 比較基準。既定は HEAD（＝作業ツリーとの差 ＝ pre-commit 用途）。
# **CI では作業ツリー == HEAD なので既定のままだと構造的に必ず no-op になる**
# （「検査を足したのに一度も発火しない」型）。CI は push / PR の範囲の起点を渡す。
VERSION_BASE = os.environ.get("QUALITY_VERSION_BASE") or "HEAD"


def text_at_base(path: Path) -> str | None:
    """比較基準時点のファイル内容（基準に無い / git が引けなければ None）.

    基準は `VERSION_BASE`（版バンプ検知と共用。CI は push / PR 範囲の起点を渡す）.
    """
    rel = path.relative_to(ROOT).as_posix()
    try:
        proc = subprocess.run(["git", "show", f"{VERSION_BASE}:{rel}"], cwd=ROOT,
                              capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout if proc.returncode == 0 else None


def _version_at_head(plugin_dir: Path) -> str | None:
    """比較基準時点の plugin.json の version（取れなければ None）."""
    raw = text_at_base(plugin_dir / ".claude-plugin" / "plugin.json")
    if raw is None:
        return None
    try:
        return json.loads(raw).get("version")
    except ValueError:
        return None


def check_pending_version_placeholder(plugin_dir: Path, errors: list[str]) -> None:
    """bump 済みのプラグインに `vNEXT` が残っていないかを見る.

    `vNEXT` は「この変更が入る版」を書くためのプレースホルダで, `bump-version.sh` が
    bump 時に**そのプラグイン配下だけ**を実版へ置換する（版ラベルは書く時点では確定して
    いない, という構造的な race を消すため / 経緯は code-review の
    `design-notes/pending-optimizations.md ## 9`）.

    **開発中は `vNEXT` が残っていて正常**なので, 無条件に鳴らすと毎ターン鳴る warning に
    なる（このリポジトリが繰り返し避けてきた形）. **bump が起きたときだけ**判定する
    — version が HEAD と違う ＝ この変更で bump 済み ＝ プレースホルダは解決済みのはず.
    取りこぼす典型は「別のプラグインを bump したので自分の `vNEXT` が残った」ケース.

    比較基準は `QUALITY_VERSION_BASE`（既定 HEAD）. **CI では作業ツリー == HEAD なので
    既定のままでは永久に発火しない** — CI 側が push / PR 範囲の起点を渡す.
    """
    head = _version_at_head(plugin_dir)
    if head is None or head == read_plugin_version(plugin_dir):
        return
    for f in sorted(plugin_dir.rglob("*")):
        if f.suffix not in (".md", ".sh", ".py") or not f.is_file():
            continue
        # **行内コード / フェンス内は対象外**（規約そのものを説明する文章が引っかかる /
        # SSoT pin と同じ扱い）。生きたプレースホルダは裸で書く
        lines = read_text(f).splitlines()
        live = "\n".join(
            INLINE_CODE_RE.sub("", line) for _, line in _iter_unfenced_lines(lines)
        )
        if VERSION_PLACEHOLDER in live:
            errors.append(
                f"[version-placeholder] bump 済みなのに `{VERSION_PLACEHOLDER}` が残っている"
                f"（`bump-version.sh {plugin_dir.name}` は自分のプラグイン配下しか解決しない）: "
                f"{f.relative_to(ROOT).as_posix()}"
            )


def _collect_published_pairs() -> set[tuple[str, str]]:
    """コードベースの実 publish 箇所から (plugin, event) ペアを収集する（=正本）.

    plugin 名は発行元ファイルの相対パス先頭ディレクトリから導出する.
    """
    pairs: set[tuple[str, str]] = set()
    for pattern in EVENT_PUBLISHER_GLOBS:
        for path in ROOT.glob(pattern):
            plugin = path.relative_to(ROOT).parts[0]
            # pathlib の glob は先頭ドットのディレクトリを除外しないため
            # `.claude-plugin/scripts/*.sh` 等が混ざる. plugin 名を導出できない
            # ものは publisher として扱わない（INDEX.md の見出し規約 `^### [a-z]`
            # にも載せられず, 恒久エラーになる）
            if not (ROOT / plugin / ".claude-plugin" / "plugin.json").is_file():
                continue
            for event in EVENT_PUBLISH_RE.findall(read_text(path)):
                pairs.add((plugin, event))
    # 分けた SKILL.md の本文は skills/<skill>/references/ にある. glob を skills/*/references 全体に
    # 広げず, 分けた skill の phase ファイルだけを足す（SKILL.md の一部として扱う）
    for plugin_dir in {split_skill_plugin_dir(rel) for rel, _h, _l in SPLIT_SKILLS}:
        for path in split_skill_files(plugin_dir):
            for event in EVENT_PUBLISH_RE.findall(read_text(path)):
                pairs.add((plugin_dir.name, event))
    return pairs


def _events_in_table(path: Path, section: str | None = None) -> set[str] | None:
    """`| \\`event\\` | ...` 形式の表行から event 名集合を収集する（読めなければ None）.

    section を渡すと、その文字列で始まる `## ` 見出しの節（次の `## ` 見出しまで）だけを読む.
    docs/event-bus.md は表の例を別の節にも置きうる長い文書なので、正本の表の節に限る.
    """
    if not path.is_file():
        return None
    lines = read_text(path).splitlines()
    if section is not None:
        start = next((i for i, l in enumerate(lines) if l.startswith("## " + section)), None)
        if start is None:
            return set()
        end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        lines = lines[start + 1:end]
    return {m.group(1) for line in lines if (m := EVENT_TABLE_ROW_RE.match(line))}


def _collect_index_publishes() -> set[tuple[str, str]] | None:
    """INDEX.md 各プラグイン詳細の `**publishes**:` 行から (plugin, event) ペアを収集する."""
    if not INDEX_MD.is_file():
        return None
    pairs: set[tuple[str, str]] = set()
    current: str | None = None
    for line in read_text(INDEX_MD).splitlines():
        m = INDEX_SECTION_RE.match(line)
        if m:
            current = m.group(1)
            continue
        if current and "**publishes**" in line:
            for event in EVENT_INLINE_RE.findall(line):
                pairs.add((current, event))
    return pairs


def check_event_bus_sync(errors: list[str]) -> None:
    """実 publish される event と、それを記載する 3 系統の doc の同期を検証する（plugin 跨ぎ）.

    正本 = 実 `event_bus_publish` の (plugin, event) ペア. 以下と双方向照合する:
      1. docs/event-bus.md イベント表（event 集合）
      2. INDEX.md イベント表（event 集合）
      3. INDEX.md の `**publishes**:` 行（plugin×event ペア）
    """
    tag = "event-bus-sync"
    published_pairs = _collect_published_pairs()
    published_events = {event for _, event in published_pairs}

    # doc 1 & 2: event 集合の双方向照合
    for label, table in (
        ("docs/event-bus.md イベント表", _events_in_table(EVENT_BUS_DOC, EVENT_BUS_TABLE_SECTION)),
        ("INDEX.md イベント表", _events_in_table(INDEX_MD)),
    ):
        if table is None:
            errors.append(f"[{tag}] {label} が読めない（ファイル欠落）")
            continue
        for event in sorted(published_events - table):
            errors.append(
                f"[{tag}] event '{event}' が実 publish されているが {label} に未記載 "
                f"（表に追記するか publish を削除）"
            )
        for event in sorted(table - published_events):
            errors.append(
                f"[{tag}] event '{event}' が {label} に記載されているが publish 箇所がない "
                f"（表から削除するか publisher を実装）"
            )

    # doc 3: plugin×event ペアの双方向照合
    index_pairs = _collect_index_publishes()
    if index_pairs is None:
        errors.append(f"[{tag}] INDEX.md が読めない（ファイル欠落）")
        return
    for plugin, event in sorted(published_pairs - index_pairs):
        errors.append(
            f"[{tag}] {plugin} が '{event}' を publish するが INDEX.md の '### {plugin}' 詳細に "
            f"`**publishes**: \\`{event}\\``（Event Bus）行がない（追記する）"
        )
    for plugin, event in sorted(index_pairs - published_pairs):
        errors.append(
            f"[{tag}] INDEX.md が '{plugin} publishes {event}' と記載するが実際には publish しない "
            f"（publishes 行を削除するか publisher を実装）"
        )


# `<focus>` / `{{X}}` / `*` をテンプレート表記とみなす. 表記より後ろは実在を問えないので,
# check_references は表記の手前のディレクトリだけを見る
PLACEHOLDER_RE = re.compile(r"[<>*]|\{\{")


def check_doc_anchors(plugin_dir: Path, errors: list[str]) -> None:
    """`<file>.md ## <番号>` 形式の相互参照が実在の見出しを指すか検証する.

    参照ドキュメントを利用タイミング別に分冊すると, 節番号を維持したまま本文だけが
    別ファイルへ移る. このとき参照側のファイル名を張り替え忘れても
    「ファイルは実在する」ので check_references は素通りし, 遅延読み込みの導線だけが
    静かに切れる（code-review v2.47.0 の分割で実際に 11 箇所発生）.
    """
    tag = "doc-anchor"
    ref_dir = plugin_dir / "references"
    if not ref_dir.is_dir():
        return
    # 見出しの節番号を収集（`## 8.5. xxx` / `### 6.2 xxx` / `### 8a. xxx` を許容）
    heading_re = re.compile(r"^#{2,4}\s+(\d+(?:\.\d+)?|\d+[ab])[.\s]", re.M)
    anchors: dict[str, set[str]] = {}
    for md in ref_dir.rglob("*.md"):
        anchors[md.name] = set(heading_re.findall(read_text(md)))
    # 参照側。**節番号を読み終えた時点で打ち切る**（GitHub issue #177）: 以前は末尾の
    # バッククォートを必須にしていたため、`foo.md ## 9 反証レイヤー` のように
    # **節番号の後ろに節タイトルが続く**形を 1 件も拾えていなかった（実測 14 箇所が
    # 無検証のまま）。裸形式（`foo.md ## 8.5`）も同じ理由で取りこぼしていた。
    # 番号の直後は「区切り（空白 / 記号 / 行末）」であることだけ要求して誤検出を抑える
    # **改行をまたがせない**（`[ \t]` であって `\s` ではない）: またぐと「ファイル名で終わる
    # 行」の次に来る**自ファイルの見出し**を参照と誤認する（実測でこれが唯一の偽陽性だった）
    ref_re = re.compile(
        r"([a-z][a-z0-9-]*\.md)[ \t`]*##[ \t]+(\d+(?:\.\d+)?|\d+[ab])(?=[\s.、。）)`]|$)")
    targets = sorted(ref_dir.rglob("*.md"))
    targets += sorted((plugin_dir / "skills").glob("*/SKILL.md"))
    targets += split_skill_files(plugin_dir)
    targets += sorted((plugin_dir / "scripts").glob("*.sh"))
    for path in targets:
        for fname, sec in ref_re.findall(read_text(path)):
            if fname not in anchors:
                continue  # references/ 外のファイル名は対象外
            if sec not in anchors[fname]:
                errors.append(
                    f"[{tag}] {path.relative_to(ROOT)}: `{fname} ## {sec}` は実在しない節を指す "
                    f"（分割で移動した可能性. ファイル名を張り替えるか節を復元する）"
                )


def _strip_ref_decoration(ref: str) -> str:
    """REF_RE が拾ったパスから, パスの後ろに続く文字と Markdown の装飾を落とす.

    落とさないと装飾をテンプレート表記（`*` `<` `>`）と取り違え, 実在しないファイルでも手前の
    ディレクトリだけを見て通してしまう. 太字の `**` は落とすが, グロブの末尾 `*`（`run-*`）は残す.
    """
    ref = re.match(r"[!-~]*", ref).group(0)  # 日本語・全角記号から後ろはパスではない
    ref = re.split(r"<br\s*/?>", ref)[0].rstrip(".,;:)")  # `<br>` は表のセル内の改行
    if ref.endswith("**"):
        ref = ref[:-2]
    if ref.endswith(">") and "<" not in ref:  # autolink `<...>` の閉じ. `<focus>` の閉じは残す
        ref = ref[:-1]
    return ref.rstrip(".,;:)")


def check_references(plugin_dir: Path, errors: list[str]) -> None:
    """`${CLAUDE_PLUGIN_ROOT}/...` / `{{PLUGIN_ROOT}}/...` の参照切れを検査する.

    対象: skills/*/SKILL.md, commands/*.md, agents/*.md, references/**/*.md と,
    分けた SKILL.md の phase ファイル（`split_skill_files`）.
    どのファイル種別でも同一規則（参照パスがプラグイン配下に実在するか）を適用する.
    skills/*/references 全体には広げない（例示のパスを書いた doc が偽陽性で鳴る）.
    """
    name = plugin_dir.name
    targets: list[Path] = []
    targets += sorted((plugin_dir / "skills").glob("*/SKILL.md"))
    targets += sorted((plugin_dir / "commands").glob("*.md"))
    targets += sorted((plugin_dir / "agents").glob("*.md"))
    # references/ 配下も対象にする. 参照の重心がここへ移った以上,
    # SKILL.md だけを見ていては参照切れを検出できない
    targets += sorted((plugin_dir / "references").rglob("*.md"))
    targets += split_skill_files(plugin_dir)
    for md in targets:
        text = read_text(md)
        seen: set[str] = set()
        for m in REF_RE.finditer(text):
            root, ref = m.group(1), _strip_ref_decoration(m.group(2))
            if root + ref in seen:
                continue
            seen.add(root + ref)
            # テンプレート表記（`<focus>` 等）はファイルの実在を問えないので, 表記より手前の
            # ディレクトリだけを見る. 途中の `references/` が落ちた
            # `${CLAUDE_PLUGIN_ROOT}/prompts/focus/<focus>.md` はここでしか捕まらない（issue #282）
            ph = PLACEHOLDER_RE.search(ref)
            checked = ref[: ph.start()].rsplit("/", 1)[0] if ph else ref
            target = plugin_dir / checked.lstrip("/")
            if not (target.is_dir() if ph else target.exists()):
                where = f"（テンプレート表記の手前 {checked}/ が無い）" if ph else ""
                errors.append(
                    f"[refs:{name}] missing reference {root}{ref}{where} "
                    f"(in {md.relative_to(ROOT)})"
                )


# 短い形の 1 文字. ASCII の印字可能文字のうち, 散文や Markdown でパスを区切るものを除く.
# 日本語・全角記号もパスの外とみなす（`prompts/a.mdの` の「の」をパスに含めない）
_PROMPT_PATH_CHAR = r"(?![`'\"()|*,;:\[\]<>])[!-~]"


def _short_prompt_path_re(prompts_dir: Path) -> re.Pattern[str]:
    """`prompts/...` と, `prompts/` のサブディレクトリ（`focus/` 等）から始まる `*.md` の短い形.

    - 先頭の `./` `../` は短い形に含める（どちらも agent の cwd から解決されて外れる）
    - 直前が英数・`_`・`-`・`.`（`reviewer-prompts/` のような名前の一部）と `/`（`references/prompts/`
      のような長いパスの途中）のものは除く. 日本語の直後は拾う（`\\w` は日本語にも当たるので ASCII で書く）
    - `<focus キー>` のようなテンプレート表記は中に空白があっても 1 つのパスとして読む
    - `prompts/` はディレクトリへの言及（`prompts/` 配下）も止める. 散文の語と紛れず, そこから
      `${CLAUDE_PLUGIN_ROOT}/prompts/` を組み立てうるため. サブディレクトリ側は `explorer/reviewer`
      のような散文の並記と紛れるので `*.md` で終わるものだけを拾う
    """
    subdirs = sorted(p.name for p in prompts_dir.iterdir() if p.is_dir())
    body = rf"(?:<[^<>\n]*>|{_PROMPT_PATH_CHAR})*"
    alts = [f"prompts/{body}"]
    if subdirs:
        alts.append(f"(?:{'|'.join(map(re.escape, subdirs))})/{body}\\.md")
    return re.compile(rf"(?<![A-Za-z0-9_./-])(?:\.{{1,2}}/)*(?:{'|'.join(alts)})")


def check_prompt_path_form(plugin_dir: Path, errors: list[str]) -> None:
    """プロンプトのパスを短い形（`prompts/...` / `focus/<name>.md` 等）で書いていないか.

    短い形を見たオーケストレーターは `${CLAUDE_PLUGIN_ROOT}/` だけを足して `references/` を落とし,
    agent は最初の Read に失敗してプロンプト探しに 2〜4 往復を使う（reviewer 665 体中 39 体 /
    issue #282）. 正しい形がフルパスの正本（当時の reviewer-prompts.md）にしか無く,
    オーケストレーターはその正本を読まない規約だった. 正しい形の実在は check_references が見る.

    `references/prompts/` を持たないプラグインでは `prompts/` が何を指すか決まらないので見ない.
    除外: `references/prompts/`（プロンプト本体. パスを組み立てて渡す側ではない）と
    `references/design-notes/`（実行時に読まない）.
    """
    prompts_dir = plugin_dir / "references" / "prompts"
    if not prompts_dir.is_dir():
        return
    name = plugin_dir.name
    short_re = _short_prompt_path_re(prompts_dir)
    excluded = (prompts_dir, plugin_dir / "references" / "design-notes")
    targets: list[Path] = []
    targets += sorted((plugin_dir / "skills").glob("*/SKILL.md"))
    targets += sorted((plugin_dir / "commands").glob("*.md"))
    targets += sorted((plugin_dir / "agents").glob("*.md"))
    targets += [p for p in sorted((plugin_dir / "references").rglob("*.md"))
                if not any(d in p.parents for d in excluded)]
    targets += split_skill_files(plugin_dir)
    for md in targets:
        for lineno, line in enumerate(read_text(md).splitlines(), 1):
            for m in short_re.finditer(line):
                short = m.group(0)
                rel = re.sub(r"^(?:\.{1,2}/)+", "", short)
                if not rel.startswith("prompts/"):
                    rel = f"prompts/{rel}"
                errors.append(
                    f"[prompt-path:{name}] {md.relative_to(ROOT)}:{lineno}: `{short}` は "
                    f"`${{CLAUDE_PLUGIN_ROOT}}/references/{rel}` と書く"
                    f"（短い形からは agent が references/ の落ちたパスを Read する / issue #282）"
                )


def check_trigger_phrases(plugin_dir: Path, errors: list[str]) -> None:
    name = plugin_dir.name
    for skill_md in sorted((plugin_dir / "skills").glob("*/SKILL.md")):
        fm = parse_frontmatter(skill_md)
        if fm is None:
            continue
        dm = re.search(r"^description:(.*?)(?=^\S|\Z)", fm, re.MULTILINE | re.DOTALL)
        if dm and "トリガー:" not in dm.group(1):
            errors.append(
                f"[trigger:{name}] description missing 'トリガー:' — {skill_md.relative_to(ROOT)}"
            )
        # **同名の command があるとき、router に載るのは commands 側だけ**（GitHub issue #206 /
        # `router_visible_descriptions`）。SKILL.md にだけ `トリガー:` があっても選択挙動は
        # 変わらないので、同名ペアでは commands 側にも必須にする。**SKILL 側の必須は残す** —
        # `check_router_trigger_drift` が SKILL.md の `トリガー:` を入力にしており、
        # 移動すると案 B で入れた唯一の機械ガードが沈黙する（複製であって移動ではない）
        cmd_md = plugin_dir / "commands" / f"{skill_md.parent.name}.md"
        if cmd_md.is_file():
            cdesc = description_of(cmd_md)
            if cdesc is not None and "トリガー:" not in cdesc:
                errors.append(
                    f"[trigger-cmd:{name}] 同名 command の description に 'トリガー:' が無い"
                    f"（router に載るのはこちら側 / issue #206） — {cmd_md.relative_to(ROOT)}"
                )
            continue  # mutation-ok: 同名の command がある skill は COMMAND_SKILL_ALIASES に載らず, 下へ落ちても alias_md は None
        # 別名の skill を一覧から外したら, 自然文のトリガーを受けるのは残した command だけになる（GitHub issue #800）
        alias_md = disabled_skill_alias_command(plugin_dir, skill_md)
        if alias_md is not None and "トリガー:" not in (description_of(alias_md) or ""):
            errors.append(
                f"[trigger-cmd:{name}] 一覧から外した skill の対の command の description に 'トリガー:' が無い"
                f"（自然文で起動できない / issue #800） — {alias_md.relative_to(ROOT)}"
            )


# 未使用検出で『要確認』に留めるツール（日本語のファイル操作表現で間接言及されうる）.
SOFT_FILE_TOOLS = {"Read", "Write", "Edit", "MultiEdit", "Glob", "Grep", "NotebookEdit", "NotebookRead", "LS"}

# Bash を『使用』とみなすシェルコマンドの痕跡（fence 言語 / コマンド置換 / 代表的コマンド先頭）.
SHELL_FENCE_RE = re.compile(r"```(?:bash|sh|shell|zsh|console)\b", re.IGNORECASE)
SHELL_HINT_RE = re.compile(
    r"\$\(|(?<![\w/])(?:git|python3?|npm|npx|bash|cd|grep|find|cat|echo|jq|yq|sed|awk|diff|md5|sha256sum)\s"
)


def _tool_mentioned(body: str, tool: str) -> bool:
    """本文に tool 名が単語境界でリテラル出現するか."""
    return re.search(r"(?<![A-Za-z0-9_])" + re.escape(tool) + r"(?![A-Za-z0-9_])", body) is not None


def check_allowed_tools_minimality(plugin_dir: Path, warnings: list[str]) -> None:
    """#14b 未使用ツール検出. frontmatter 宣言ツールが本文で未言及なら候補として warning.

    対象は SKILL.md と agents/*.md のみ. commands/*.md は除外する:
    本リポジトリは「command と skill の allowed-tools を一致させる」ルールを課しており
    （check_allowed_tools_pair で検証）, コマンドのツールは本文の必要性ではなくペア一致で
    決まる. コマンド本文は skill へ委譲するスタブが多く, 本文ベースの未使用判定は
    構造的に偽陽性になるため対象外とする.

    偽陽性除外（#14b 規約）:
      - Bash: 本文にシェルコマンドの痕跡があれば使用とみなす.
      - Read/Write/Edit/Glob/Grep 等のファイル操作系: 日本語表現の可能性があるため『要確認』.
      - MCP ツール (mcp__... / __ を含む): 記述的言及の可能性があるため『要確認』.
      - その他（Agent / Task / WebFetch / WebSearch / TodoWrite / AskUserQuestion 等）: 『未使用候補』.
    いずれも errors ではなく warnings（exit code 非影響）.
    """
    name = plugin_dir.name
    targets: list[Path] = []
    targets += sorted((plugin_dir / "skills").glob("*/SKILL.md"))
    targets += sorted((plugin_dir / "agents").glob("*.md"))
    for md in targets:
        fm = parse_frontmatter(md)
        if fm is None:
            continue
        tools = parse_tools(fm)
        if not tools:
            continue
        body = FRONTMATTER_RE.sub("", read_text(md), count=1)
        entry = split_skill_entry(md) if md.name == "SKILL.md" else None
        if entry is not None:
            # 分けた SKILL.md は本文の大半が phase ファイルにある
            body += "".join(read_text(f) for f in split_skill_files(plugin_dir, only=entry[0]))
        rel = md.relative_to(ROOT)
        for tool in tools:
            if " " in tool:
                # 散文的な tools 宣言（"All tools except ..." 等）のトークンは対象外.
                continue
            if _tool_mentioned(body, tool):
                continue
            if tool == "Bash":
                if SHELL_FENCE_RE.search(body) or SHELL_HINT_RE.search(body):
                    continue
                # シェル痕跡が無くても rm/mv 等の操作が日本語（「削除」等）で記述される
                # ことがあるため断定せず『要確認』に留める.
                warnings.append(
                    f"[minimality:{name}] 要確認 'Bash'（本文にシェルコマンドの痕跡なし。"
                    f"ファイル削除/移動が日本語で記述されている可能性—人手確認）: {rel}"
                )
            elif tool in SOFT_FILE_TOOLS:
                warnings.append(
                    f"[minimality:{name}] 要確認 '{tool}'（本文に直接言及なし。日本語のファイル操作表現の可能性—人手確認）: {rel}"
                )
            elif "__" in tool or tool.startswith("mcp"):
                warnings.append(
                    f"[minimality:{name}] 要確認 '{tool}'（MCP ツール—記述的言及の可能性、人手確認）: {rel}"
                )
            else:
                warnings.append(f"[minimality:{name}] 未使用候補 '{tool}'（frontmatter 宣言だが本文に言及なし）: {rel}")


def _hook_script_decls(plugin_dir: Path, events: tuple[str, ...] | None):
    """hooks.json の宣言から `.sh` 参照を (宣言文字列, 解決先) で順に返す（**実在は見ない**）."""
    hooks_json = plugin_dir / "hooks" / "hooks.json"
    if not hooks_json.is_file():
        return
    try:
        data = json.loads(read_text(hooks_json))
    except json.JSONDecodeError:
        return  # JSON 破損は schema 検証（validate_ssot）の領分
    hooks = data.get("hooks", {})
    if not isinstance(hooks, dict):
        return
    for event in (events if events is not None else tuple(hooks.keys())):
        entries = hooks.get(event, [])
        if not isinstance(entries, list):
            continue
        for entry in entries:
            for h in entry.get("hooks", []):
                candidates = list(h.get("args", []))
                if not candidates and isinstance(h.get("command"), str):
                    candidates = h["command"].split()
                for c in candidates:
                    if not c.endswith(".sh"):
                        continue
                    yield c, plugin_dir / c.replace("${CLAUDE_PLUGIN_ROOT}/", "")


def _hook_script_paths(plugin_dir: Path, events: tuple[str, ...] | None) -> list[Path]:
    """hooks.json から指定イベントの hook スクリプトパスを解決する（args[] / legacy command 両対応）.

    events=None で全イベントを対象にする. 同一スクリプトの重複参照は 1 回に dedup する.
    **実在しない参照はここで落ちる** — 宣言と実体のずれは `check_hook_script_refs` が error にする.
    """
    scripts: list[Path] = []
    seen: set[Path] = set()
    for _raw, script in _hook_script_decls(plugin_dir, events):
        if script.is_file() and script not in seen:
            seen.add(script)
            scripts.append(script)
    return scripts


def check_hook_script_refs(plugin_dir: Path, errors: list[str]) -> None:
    """hooks.json が参照する `.sh` が実在すること（GitHub issue #176）.

    実在しない参照は `_hook_script_paths` が**黙って落とす**ので、パスのタイポや
    スクリプトの移動で `check_hooks_safety`（safe_hook_init 必須）と
    `check_hook_self_judgement`（自己判定）が無言で対象ゼロになる。
    hook は配布されたまま、検査だけが消える型なのでここで止める.
    """
    name = plugin_dir.name
    for raw, script in _hook_script_decls(plugin_dir, None):
        if script.is_file():
            continue
        try:
            shown = script.relative_to(ROOT)
        except ValueError:
            shown = script
        errors.append(
            f"[hook-ref:{name}] hooks.json が参照するスクリプトが無い: {raw} → {shown}")


# `"<name>@` の直後で引用を閉じる grep = キーの有無だけを見る判定（GitHub issue #423）.
# 値まで見る grep は `@` の後に `[^"]*"...true` が続くので掛からない. md は '"x@', sh は "\"${name}@" と引用の形が違う
PLUGIN_KEY_ONLY_GREP_RE = re.compile(r"""grep\s+(?:-[A-Za-z]+\s+)+(?:'"|"\\")[A-Za-z0-9_${}-]+@['"]""")


def check_plugin_enabled_key_only(plugin_dir: Path, warnings: list[str]) -> None:
    """他プラグインの有効判定がキーの有無だけで書かれていないかを見る（非ブロッキング warning）."""
    name = plugin_dir.name
    exempt = plugin_dir / "scripts" / "plugin-enabled.sh"
    paths = sorted(list(plugin_dir.glob("**/*.md")) + list(plugin_dir.glob("**/*.sh")))
    for path in paths:
        rel = path.relative_to(plugin_dir).as_posix()
        if path.name == "CHANGELOG.md" or path == exempt or rel.startswith("evals/results/"):
            continue
        is_md = path.suffix == ".md"
        for lineno, line in enumerate(read_text(path).splitlines(), start=1):
            if is_md:
                line = INLINE_CODE_RE.sub("", line)
            elif line.lstrip().startswith("#"):
                continue
            match = PLUGIN_KEY_ONLY_GREP_RE.search(line)
            if match is None:
                continue
            warnings.append(
                f"[plugin-enabled-key-only:{name}] {path.relative_to(ROOT)}:{lineno} キーの有無だけで有効判定している"
                "（false の無効化を有効と誤り、project / local の有効化を取りこぼす）。"
                'bash "${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh" <name> に寄せる'
            )


# 実行時に読む文書のうち, repo-local-ref の対象にするもの（plugin ルート相対の glob）.
# rules/ は hook が実行時に context へ注入する
REPO_LOCAL_REF_GLOBS = ("skills/**/*.md", "commands/**/*.md", "agents/**/*.md", "references/**/*.md", "rules/**/*.md")
# 開発の経緯を残す設計ノートは repo の文書を引いてよい（実行時には読まない）. skill の下の置き場所も同じ
REPO_LOCAL_REF_EXEMPT_SEGMENT = "references/design-notes/"
# 括弧で囲まなくても repo の節と読める長さ. 「セットアップ」のような短い一般的な節名はこれに満たない
REPO_LOCAL_REF_BARE_STEM_MIN = 8


@functools.lru_cache(maxsize=None)
def _repo_local_ref_re(root: Path) -> re.Pattern[str]:
    """repo にしか無い文書を名前で引く書き方の正規表現を, repo の今の中身から作る.

    名前を定数で持つと, 節や文書を足したときに検査だけが古くなる.
    `\\w` は日本語の文字にも当たるので, 境界は英数字だけで見る（「のルート CLAUDE.md」を落とさない）.
    「プロジェクト(の)ルートの CLAUDE.md」と「リポジトリの CLAUDE.md」は利用者の repo を指す書き方として数えない.
    英語の `root CLAUDE.md` と `../` で辿る CLAUDE.md へのリンクも数え, `project root CLAUDE.md` は数えない.
    「利用者のリポジトリのルートの CLAUDE.md」「git ルートの CLAUDE.md」のように, プロジェクト以外の持ち主を
    前に置く書き方は数える. 英語の `repository CLAUDE.md` と, 8 字以上の一般的な節名（括弧なし）の扱いも既知の限界.
    `.claude/rules/tests.md` のようによくある名前は, 利用者の repo の例として書いたパスでも数える
    （この repo を引いた実例が `.claude/rules/skills.md` だったので, 名前では分けない）.
    """
    claude = r"`?CLAUDE\.md`?"
    alts = [rf"(?<![A-Za-z0-9_])(?<!プロジェクト)(?<!プロジェクトの)ルートの? ?{claude}", rf"リポジトリ(?:ルートの?)? ?{claude}",
            rf"(?<![A-Za-z0-9_])(?<![Pp]roject )(?<![Pp]roject's )[Rr]oot ?{claude}",
            rf"(?<![A-Za-z0-9_.-])(?:\.\./)+{claude}"]
    claude_md = root / "CLAUDE.md"
    if claude_md.is_file():
        # フェンスの中の `## ` は見出しではない（コード例の行を節名にしない）
        stems = [re.split(r"[（(]", line[3:])[0].strip()
                 for _, line in _iter_unfenced_lines(read_text(claude_md).splitlines()) if line.startswith("## ")]
        stems = [s for s in stems if s]
        if stems:
            # 一般的な節名は利用者の CLAUDE.md にもありうるので, CLAUDE.md の直後で節名だけを括弧で
            # 囲んだときに数える（閉じ括弧まで見る. 「セットアップ手順」は節名ではない）
            quoted = "|".join(map(re.escape, stems))
            # 開きと閉じは対で見る（「Gotchas" のような食い違いは数えない）
            pairs = "|".join(rf"{o}(?:{quoted})(?:[（(][^{c}]*)?{c}" for o, c in (("「", "」"), ("『", "』"), ("“", "”"), ('\"', '\"')))
            alts.append(rf"{claude}[^\n「\"『“]{{0,6}}(?:{pairs})")
        bare = [s for s in stems if len(s) >= REPO_LOCAL_REF_BARE_STEM_MIN]
        if bare:
            alts.append(rf"{claude}[^\n]{{0,6}}?(?:{'|'.join(map(re.escape, bare))})")
    for sub, prefix in ((root / ".claude" / "rules", r"\.claude/rules/"), (root / "docs", "docs/")):
        # docs/session-reports/ のような下のディレクトリも, docs/（.claude/rules/）からの相対パスで名前に入れる
        names = sorted(p.relative_to(sub).with_suffix("").as_posix() for p in sub.rglob("*.md")) if sub.is_dir() else []
        if names:
            alts.append(rf"(?:(?<![A-Za-z0-9_./-])(?:\./)?|(?<![A-Za-z0-9_.-])(?:\.\./)+){prefix}(?:{'|'.join(map(re.escape, names))})\.md")
    return re.compile("|".join(alts))


def check_repo_local_refs(plugin_dir: Path, warnings: list[str]) -> None:
    """実行時に読む文書が repo にしか無い文書を名前で引いていないかを見る（非ブロッキング warning / issue #726）."""
    name = plugin_dir.name
    manifest = plugin_dir / ".claude-plugin" / "plugin.json"
    try:
        if "_superseded_by" in json.loads(read_text(manifest)):
            return  # 後継へ移る途中のプラグインは直さずに消す
    except (OSError, ValueError):
        pass
    pattern = _repo_local_ref_re(ROOT)  # ROOT ごとに 1 回だけ作る（テストは ROOT を差し替える）
    paths = sorted({p for g in REPO_LOCAL_REF_GLOBS for p in plugin_dir.glob(g)})
    for path in paths:
        if REPO_LOCAL_REF_EXEMPT_SEGMENT in path.relative_to(plugin_dir).as_posix():
            continue
        for lineno, line in enumerate(read_text(path).splitlines(), start=1):
            # SSoT pin は検査の仕組みで, 出典として model に読ませる参照ではない
            match = pattern.search(SSOT_PIN_RE.sub("", line))
            if match is None:
                continue
            try:
                shown = path.relative_to(ROOT)
            except ValueError:  # ROOT の外のプラグインを絶対パスで渡された
                shown = path
            warnings.append(
                f"[repo-local-ref:{name}] {shown}:{lineno} 「{match.group(0)}」は"
                "この repo にしか無い文書を引いている（利用者の repo では引いた先が無い）。"
                "要る中身を本文に書き, 出典の名前を消す"
            )


AGENT_MODEL_RE = re.compile(r"^model:(.*)$", re.MULTILINE)
AGENT_EFFORT_RE = re.compile(r"^effort:(.*)$", re.MULTILINE)
#: YAML で値が無いことを表す書き方. キーの後がこれだけなら書いていないのと同じ
YAML_EMPTY_VALUES = {"", "null", "Null", "NULL", "~", "''", '""'}


def _frontmatter_value(frontmatter: str, key_re: re.Pattern[str]) -> str | None:
    """行頭のキーの値を返す. 行末コメント（空白 + #）を外し, 値が無い書き方は None にする."""
    match = key_re.search(frontmatter)
    if match is None:
        return None
    value = re.sub(r"(^|[ \t])#.*$", "", match.group(1)).strip()
    if value in YAML_EMPTY_VALUES:
        return None
    return value.strip("'\"")


def _has_effort_value(frontmatter: str) -> bool:
    """frontmatter の `effort:` が値を持つか. 行末コメントとコメントだけの値は値に数えない."""
    return _frontmatter_value(frontmatter, AGENT_EFFORT_RE) is not None


def check_agent_effort(plugin_dir: Path, warnings: list[str]) -> None:
    """model を指定して effort を指定していない agent を拾う（非ブロッキング warning / GitHub issue #483）.

    `model: inherit` は main と同じモデルで動き session の effort を継ぐので外す.
    """
    name = plugin_dir.name
    for path in sorted((plugin_dir / "agents").glob("*.md")):
        fm = parse_frontmatter(path)
        if fm is None:
            continue
        model = _frontmatter_value(fm, AGENT_MODEL_RE)
        if model is None or model == "inherit" or _has_effort_value(fm):
            continue
        warnings.append(
            f"[agent-effort:{name}] {path.relative_to(ROOT)} が model: {model} を指定して effort を指定していない"
            "（main と別のモデルで動くと session の effort を継がない / CC 2.1.317）。"
            "frontmatter に effort を書き、実行時の effort に連動させるなら呼び出し側が spawn ごとに渡す"
        )


def check_hook_self_judgement(plugin_dir: Path, warnings: list[str]) -> None:
    """PreToolUse/PostToolUse hook スクリプトの stdin 自己判定を検証する（非ブロッキング warning）.

    hooks.json の `if:`（CC 2.1.85+）は best-effort のフィルタで, `$()`・バッククォート・
    `$VAR` を含むコマンドや分解できないコマンドでは関係なくても合う（CC の仕様。
    2026-07: `if: "Bash(git push *)"` の push-reminder が push 以外の複合コマンドで発火）.
    matcher が想定外のツールに合ったときにも備える（多層防御）. tool イベントの hook は
    `safe_hook_input` で tool_input を取得し発火条件を自己判定しなければ,
    フィルタが関係ない呼び出しに合ったときに注入・誤 block になる.
    SessionStart / FileChanged 等は対象外（tool_input が無い・低頻度）.
    スキーマ検証は `if` を正当なフィールドとして通すため, この暴発モードは
    本チェックでしか拾えない.
    """
    name = plugin_dir.name
    for script in _hook_script_paths(plugin_dir, ("PreToolUse", "PostToolUse")):
        if "safe_hook_input" not in read_text(script):
            warnings.append(
                f"[hook-self-judge:{name}] {script.relative_to(ROOT)} が safe_hook_input を参照していない"
                "（if:/matcher 単独依存は暴発リスク。tool_input を自己判定すること）"
            )


# skill description は毎セッションのシステムプロンプトに常駐する（本文は遅延ロード）.
# 単体上限はルーティング（いつ起動するか）に必要な情報量の目安, 合計上限は
# マーケットプレイス全体としての常駐コンテキスト予算（超過は skill 選択品質を劣化させる）.
SKILL_DESC_CHAR_LIMIT = 600
SKILL_DESC_TOTAL_LIMIT = 15000
DESC_RE = re.compile(r"^description:(.*?)(?=^\S|\Z)", re.MULTILINE | re.DOTALL)

#: `description: >` / `|` のブロックスカラー指示子。値ではないので字数に数えない
BLOCK_SCALAR_RE = re.compile(r"^[>|][+-]?\s*")


def description_in(text: str) -> str | None:
    """frontmatter を持つ md の description を 1 行に畳んで返す. 無ければ None."""
    m = FRONTMATTER_RE.match(text)
    if m is None:
        return None
    dm = DESC_RE.search(m.group(1))
    if not dm:
        return None
    return BLOCK_SCALAR_RE.sub("", re.sub(r"\s+", " ", dm.group(1)).strip())


def description_of(path: Path) -> str | None:
    return description_in(read_text(path)) if path.is_file() else None


#: 一覧から外す宣言. CC は true のほかに yes / on / 1 も大文字小文字を問わず受け付ける（CC 2.1.218 の CHANGELOG）
DISABLED_RE = re.compile(r"^disable-model-invocation:[ \t]*(?:true|yes|on|1)[ \t]*(?:#.*)?$", re.MULTILINE | re.IGNORECASE)


def is_model_invocation_disabled(path: Path) -> bool:
    """frontmatter に `disable-model-invocation: true` があるか（ファイルが無ければ False）."""
    fm = parse_frontmatter(path) if path.is_file() else None
    return fm is not None and DISABLED_RE.search(fm) is not None


def disabled_skill_alias_command(plugin_dir: Path, skill_md: Path) -> Path | None:
    """一覧から外した skill に, 一覧に残る別名の command（COMMAND_SKILL_ALIASES）があれば返す."""
    if not is_model_invocation_disabled(skill_md):
        return None
    for (plugin, cmd), skill in COMMAND_SKILL_ALIASES.items():
        cmd_md = plugin_dir / "commands" / f"{cmd}.md"
        if (plugin, skill) == (plugin_dir.name, skill_md.parent.name) and cmd_md.is_file():
            return None if is_model_invocation_disabled(cmd_md) else cmd_md
    return None


def router_visible_descriptions() -> list[tuple[str, Path, str]]:
    """スキル選択の一覧に**実際に載る** description を (label, path, text) で列挙する.

    **command 名と skill 名が同名のとき、一覧に載るのは `commands/*.md` 側だけで
    `SKILL.md` の description は載らない**（GitHub issue #206。headless の router 自身に
    「見えている description を一字一句引用しろ」と聞いて確認した一次ソース。名前が
    衝突しないペアだけが両方の entry を持つ、という非対称からも裏が取れる）.

    常駐コンテキストの予算はこの集合で数えないと実態と合わない. 旧実装は `SKILL.md`
    だけを数えており, **同名 26 スキルぶんを過大計上する一方 commands 側 38 本には
    上限が一つも掛かっていなかった**（実測 9,738 chars 対 実際 5,382 chars）. その
    ずれは既に空振りを 2 回生んでいる — 「description 上位 10 件を圧縮し常駐コンテキストを
    削減」（6138179）は削減 1,564 chars の 88%, 「250 文字上限超過を修正」（fa16377）は
    722 chars の 80% が, そもそも常駐しないテキストに費やされていた.

    `disable-model-invocation: true` を付けた側は一覧に載らないので数えない（GitHub issue #800）.
    同名ペアで command にだけ付けると, SKILL.md の description が代わりに載る
    （CC 2.1.355 の実測. issue #752 の表）.
    """
    out: list[tuple[str, Path, str]] = []
    for plugin_dir in sorted(ROOT.iterdir()):
        if not (plugin_dir / ".claude-plugin" / "plugin.json").is_file():
            continue
        commands = [
            c for c in sorted((plugin_dir / "commands").glob("*.md")) if not is_model_invocation_disabled(c)
        ]
        shadowed = {c.stem for c in commands}
        for cmd_md in commands:
            desc = description_of(cmd_md)
            if desc is not None:
                out.append((f"{plugin_dir.name}:{cmd_md.stem}", cmd_md, desc))
        for skill_md in sorted((plugin_dir / "skills").glob("*/SKILL.md")):
            if skill_md.parent.name in shadowed or is_model_invocation_disabled(skill_md):
                continue
            desc = description_of(skill_md)
            if desc is not None:
                out.append((f"{plugin_dir.name}:{skill_md.parent.name}", skill_md, desc))
    return out


def check_context_budget(warnings: list[str]) -> None:
    """常駐 description のコンテキスト予算を検証する（非ブロッキング warning）."""
    total = 0
    for _label, path, desc in router_visible_descriptions():
        total += len(desc)
        if len(desc) > SKILL_DESC_CHAR_LIMIT:
            warnings.append(
                f"[context-budget] description {len(desc)} chars"
                f"（上限 {SKILL_DESC_CHAR_LIMIT} を超過。ルーティングに不要な設計背景は本文へ）"
                f": {path.relative_to(ROOT)}"
            )
    if total > SKILL_DESC_TOTAL_LIMIT:
        warnings.append(
            f"[context-budget] 常駐 description 合計 {total} chars"
            f"（上限 {SKILL_DESC_TOTAL_LIMIT} を超過。上位の description をダイエットすること）"
        )


def check_disabled_pair(plugin_dir: Path, warnings: list[str]) -> None:
    """同名の command と skill の片方だけに `disable-model-invocation: true` が付いていないか（warning）.

    skill だけなら command の, command だけなら SKILL.md の description が一覧に残る
    （CC 2.1.355 の実測. issue #752 の表）. 別名のペアは command を残して skill だけ外す形が
    正しいので見ない（GitHub issue #800）.
    """
    for cmd_md in sorted((plugin_dir / "commands").glob("*.md")):
        skill_md = plugin_dir / "skills" / cmd_md.stem / "SKILL.md"
        if not skill_md.is_file():
            continue
        cmd_off, skill_off = is_model_invocation_disabled(cmd_md), is_model_invocation_disabled(skill_md)
        if cmd_off == skill_off:
            continue
        missing = skill_md if cmd_off else cmd_md
        warnings.append(
            f"[disabled-pair:{plugin_dir.name}] 同名の command と skill の片方だけに"
            f" disable-model-invocation: true がある（一覧に説明が残る）。"
            f"{missing.relative_to(ROOT)} にも付けること"
        )


#: description の `トリガー:` 以降に現れる逐語フレーズ（鉤括弧で囲われたもの）
TRIGGER_PHRASE_RE = re.compile(r"[「『]([^」』]+)[」』]")


def trigger_phrases(desc: str | None) -> frozenset[str] | None:
    """description のトリガーフレーズ集合. `トリガー:` 節が無ければ None."""
    if not desc or "トリガー:" not in desc:
        return None
    tail = desc.split("トリガー:", 1)[1]
    return frozenset(p.strip() for p in TRIGGER_PHRASE_RE.findall(tail) if p.strip())


def check_router_trigger_drift(warnings: list[str]) -> None:
    """同名ペアで `SKILL.md` のトリガーフレーズ**だけ**を直した変更を検出する（warning）.

    同名ペアでは router が読むのは `commands/*.md` 側なので（`router_visible_descriptions`）,
    `SKILL.md` のトリガーフレーズをいくら足しても**スキル選択は 1 ミリも変わらない**.
    トリガーフレーズの編集は定義からしてルーティング意図なので, この組み合わせは
    「意図はあったが届かなかった」変更を名指しできる. 別名のペアも, skill を一覧から外すと
    同じ状態になるので見る（GitHub issue #800）.

    実害の実例が #205: `a3c6ad3` が「Linear の Issue をローカルに取り込む」を `SKILL.md`
    にだけ足し, その eval が 6/6 で別スキルへ流れ続けた. 効いた修正は `commands` 側の 1 行.

    **水準は履歴で測って決めた**（issue #206 / 案 B）. 素朴な案（skill のトリガー代表語が
    command description にあるか）は同名 26 件中 12 件で鳴る一方, 名前が衝突せず実害の
    無い対照群でも 10 件中 6 件で鳴り, 判別していなかった. eval を突き合わせる案は精度
    18%（7 件の fail のうち 5 件を捕捉する代わりに 23 件の pass にも鳴る）. 本検査は
    498 コミット中 9 コミット・15 ペアで鳴り, **15 件すべてがルーティングに届かない編集**
    だった（うち 4 コミットはメッセージ自体が「トリガーフレーズを改善」と宣言している）.

    `SKILL.md` を読む人向けに対比を書き足す変更（f045e15 がやったこと）は正当なので
    **error にしない**. command 側も同じ変更で直っていれば「対で直した」とみなして黙る.
    """
    for plugin_dir in sorted(ROOT.iterdir()):
        if not (plugin_dir / ".claude-plugin" / "plugin.json").is_file():
            continue
        for skill_md in sorted((plugin_dir / "skills").glob("*/SKILL.md")):
            cmd_md = plugin_dir / "commands" / f"{skill_md.parent.name}.md"
            if not cmd_md.is_file():
                # 別名のペアも, skill を一覧から外すと届くのは command の description だけになる（GitHub issue #800）
                alias_md = disabled_skill_alias_command(plugin_dir, skill_md)
                if alias_md is None:
                    continue
                cmd_md = alias_md
            if is_model_invocation_disabled(cmd_md):
                continue
            base_text = text_at_base(skill_md)
            if base_text is None:
                continue
            now = trigger_phrases(description_of(skill_md))
            before = trigger_phrases(description_in(base_text))
            if now is None or before is None or now == before:
                continue
            cmd_base = text_at_base(cmd_md)
            if cmd_base is None or description_in(cmd_base) != description_of(cmd_md):
                continue
            moved = sorted(now ^ before)
            warnings.append(
                f"[router-drift] トリガーフレーズを直したが router には届かない"
                f"（一覧に載るのは commands 側 / issue #206・#800）: "
                f"{skill_md.relative_to(ROOT)} — 差分 {moved}。"
                f"同じ意図を {cmd_md.relative_to(ROOT)} の description にも反映すること"
            )


# SKILL.md 本文は起動時に全文ロードされる. 500 行以上は references への
# progressive disclosure を検討するサイン（規模目安は component-addition-advisor
# の「500 行以上 → references に分割」, 執筆指針は docs/skill-writing.md）.
# frontmatter は context-budget 側で別途計上するため本文行数から除外する.
SKILL_BODY_LINE_LIMIT = 500


def check_skill_body_size(warnings: list[str]) -> None:
    """SKILL.md 本文（frontmatter を除く）の行数を検証する（非ブロッキング warning）."""
    for skill_md in sorted(ROOT.glob("*/skills/*/SKILL.md")):
        lines = read_text(skill_md).splitlines()
        if lines and lines[0].strip() == "---":
            for i, line in enumerate(lines[1:], start=1):
                if line.strip() == "---":
                    lines = lines[i + 1 :]
                    break
        n = len(lines)
        if n >= SKILL_BODY_LINE_LIMIT:
            warnings.append(
                f"[skill-size] SKILL.md 本文 {n} 行 >= {SKILL_BODY_LINE_LIMIT}"
                f"（一部 branch しか使わない定義・表は references へ — docs/skill-writing.md）: "
                f"{skill_md.relative_to(ROOT)}"
            )


#: phase（self-review・review・review-guide・pr-creator は Step）ごとに本文を `skills/<skill>/references/` へ分けた SKILL.md（GitHub issue #426 / #447）.
#: 一覧に載せることが「分けた skill である」宣言で, 上限と phase の鎖の検査はここから決まる.
#: (SKILL.md, phase 見出しの正規表現（番号を group "num" に取る）, 末尾の「次は」に書く名前の書式)
SPLIT_SKILLS: tuple[tuple[str, str, str], ...] = (
    ("feature-dev/skills/feature-dev/SKILL.md", r"^## Phase (?P<num>\d+(?:\.\d+)?): ", "Phase {num}"),
    ("code-review/skills/self-review/SKILL.md", r"^### (?P<num>\d+(?:\.\d+)?)\.?\s", "Step {num}"),
    ("code-review/skills/review/SKILL.md", r"^### (?P<num>\d+(?:\.\d+)?)\.?\s", "Step {num}"),
    ("code-review/skills/review-guide/SKILL.md", r"^### (?P<num>\d+(?:\.\d+)?)\.?\s", "Step {num}"),
    ("dev-workflow/skills/pr-creator/SKILL.md", r"^### (?P<num>\d+(?:\.\d+)?)\.?\s", "Step {num}"),
    # 番号の無いサブコマンド・手順の節. SKILL.md に残す 3 節を除く `## ` 見出しがすべて分けた節になる
    # （残す節を足すなら除外に足す. 足さずに見出しだけ置くと Read の行が無い error になる）
    (
        "project-hub/skills/hub/SKILL.md",
        r"^## (?!hub の役割$|共通$|自動の連絡（)(?P<num>[^（`]+?)\s*(?:[（`]|$)",
        "{num}",
    ),
    # 番号の無いモードの節. SKILL.md に残す `## ワークフロー` を除く `## ` 見出しがすべて分けた節になる
    # （残す節を足すなら除外に足す. 足さずに見出しだけ置くと Read の行が無い error になる）
    ("issue-workflow/skills/start/SKILL.md", r"^## (?!ワークフロー$)(?P<num>[^（`]+?)\s*(?:[（`]|$)", "{num}"),
    # サブコマンドの Phase の節. SKILL.md に残す Phase 0（保存先確認 + サブコマンド判定）を番号で外す.
    # init の Phase 2・3 は init のファイルの中に置く（SKILL.md に見出しを残すと Read の行が無い error になる）
    ("project-hub/skills/living-spec/SKILL.md", r"^## Phase (?P<num>[1-9]\d*): ", "Phase {num}"),
    # Step 3 のモードの節（`#### verify モード` など）. どのモードでも通る Step 0〜2・4 は SKILL.md に残す
    ("dev-workflow/skills/ui-verify/SKILL.md", r"^#### (?P<num>\S+) モード", "{num} モード"),
)
#: SPLIT_SKILLS のうち, 節を順に踏まない skill（呼ばれたサブコマンド・入ったモードの節だけを読む）. 節のファイルの末尾の
#: 「次は」を求めない（鎖の検査を外す）. 上限・Read の行・最初の見出し・孤立ファイルの検査は同じに掛ける
UNCHAINED_SPLIT_SKILLS: frozenset[str] = frozenset(
    {
        "project-hub/skills/hub/SKILL.md",
        "issue-workflow/skills/start/SKILL.md",
        "project-hub/skills/living-spec/SKILL.md",
        "dev-workflow/skills/ui-verify/SKILL.md",
    }
)
#: SPLIT_SKILLS のうち, phase ファイルを `references/` の直下でなく下のディレクトリに置く skill（SKILL.md のディレクトリ起点）.
#: references/ に phase でない参照文書を分ける前から持つ skill 向け. Read 先の内外と孤立ファイルの検査はこの置き場で見るので,
#: 置き場の外の参照文書は孤立に数えない（置き場を references/ のままにすると pr-creator の 3 本・start の 3 本
#: （context-agents / existing-work / lightweight-flow）・living-spec の 2 本（format-spec / template）・ui-verify の 1 本（chrome-devtools-cheatsheet）が error になる / GitHub issue #447）
SPLIT_SKILL_PHASE_DIRS: dict[str, str] = {
    "dev-workflow/skills/pr-creator/SKILL.md": "references/steps",
    "issue-workflow/skills/start/SKILL.md": "references/modes",
    "project-hub/skills/living-spec/SKILL.md": "references/subcommands",
    "dev-workflow/skills/ui-verify/SKILL.md": "references/modes",
}
#: SKILL.md と phase ファイルの上限. Read 1 回で返る範囲の切れ目は実測 42,129 byte（#350 の旧版）と
#: 42,448 byte（2026-11-05 の版）. token と byte の比は字種で揺れるので切れ目の手前に余白を取り,
#: 分ける前の 3 分の 1（feature-dev 31 KB / self-review 34 KB）より少し下に置く
SPLIT_SKILL_MAX_BYTES = 30_000
#: phase 見出しの下に置く Read の行. 見出しごとにちょうど 1 本
SPLIT_READ_RE = re.compile(r"^入ったら最初に `\$\{CLAUDE_PLUGIN_ROOT\}/(?P<path>[^`]+\.md)` を Read する")
#: phase ファイルの最後の空でない行. 最後の phase だけ「ここで終わり」
SPLIT_NEXT_RE = re.compile(r"^\*\*(?:次は (?P<next>[^*]+)|(?P<end>ここで終わり))\*\*")
_HEADING_RE = re.compile(r"^(#{1,6})\s")


def split_skill_phases(skill_md: Path, heading_re: str, label: str) -> list[tuple[str, str, list[tuple[int, str]]]]:
    """分けた SKILL.md の phase を並び順に (名前, 見出し行, 節の中の Read の行の (行 index, Read 先パス)) で返す.

    節は phase 見出しから, 次の phase 見出しか同じかそれより上のレベルの見出しの直前まで.
    フェンスの中の見出し・Read の行は数えない. heading_re が見出しでない行に当たっても節にしない.
    """
    pat = re.compile(heading_re)
    lines = read_text(skill_md).splitlines()
    phases: list[tuple[str, str, list[tuple[int, str]]]] = []
    level: int | None = None
    for i, line in _iter_unfenced_lines(lines):
        h = _HEADING_RE.match(line)
        m = pat.match(line) if h else None
        if m:
            phases.append((label.format(num=m.group("num")), line.rstrip(), []))
            level = len(h.group(1))
            continue
        if h and level is not None and len(h.group(1)) <= level:
            level = None
            continue  # mutation-ok: 見出しの行は SPLIT_READ_RE に当たらず level も None なので, 下へ落ちても何もしない
        r = SPLIT_READ_RE.match(line)
        if r and level is not None:
            phases[-1][2].append((i, r.group("path")))
    return phases


def split_skill_plugin_dir(rel: str) -> Path:
    """SPLIT_SKILLS の `<plugin>/skills/<skill>/SKILL.md` からプラグインのディレクトリを求める."""
    return (ROOT / rel).parent.parent.parent


def split_skill_entry(skill_md: Path) -> tuple[str, str, str] | None:
    """SKILL.md が SPLIT_SKILLS に載っていればその行を返す（分けた skill かの判定はこれだけ）."""
    for entry in SPLIT_SKILLS:
        if (ROOT / entry[0]).resolve() == skill_md.resolve():
            return entry
    return None


def split_skill_ref_dir(rel: str) -> Path:
    """分けた skill の phase ファイルの置き場（既定は references/. SPLIT_SKILL_PHASE_DIRS に載せた skill はそこ）の実パス."""
    return ((ROOT / rel).parent / SPLIT_SKILL_PHASE_DIRS.get(rel, "references")).resolve()


def split_read_target(rel: str, path: str) -> tuple[Path, str | None]:
    """Read の行の Read 先を解決し, (実パス, 不合格の理由) を返す. 理由は "outside" / "missing" / None.

    有効な Read 先 = その skill の phase の置き場（split_skill_ref_dir）の内側にあり, 実在する md. check_split_skills と
    split_skill_files がこの 1 か所を使う（判定基準の持ち主を 1 つにする / docs/rule-placement.md）.
    """
    target = (split_skill_plugin_dir(rel) / path).resolve()
    if split_skill_ref_dir(rel) not in target.parents:
        return target, "outside"
    if not target.is_file():
        return target, "missing"
    return target, None


def split_skill_files(plugin_dir: Path, only: str | None = None) -> list[Path]:
    """そのプラグインの分けた SKILL.md が Read する phase ファイル（実在するものだけ）.

    references/ にあっても Read されないファイルは含めない（孤立ファイルは check_split_skills が error にする）.
    """
    out: list[Path] = []
    seen: set[Path] = set()
    for rel, heading_re, label in SPLIT_SKILLS:
        if split_skill_plugin_dir(rel).resolve() != plugin_dir.resolve() or not (ROOT / rel).is_file():
            continue
        if only is not None and rel != only:
            continue
        for _name, _heading, reads in split_skill_phases(ROOT / rel, heading_re, label):
            for _i, path in reads:
                target, reason = split_read_target(rel, path)
                # 不合格の Read 先は check_split_skills が error にする. ここでは数えない.
                # 返すのは ROOT 起点の形（他の検査が relative_to(ROOT) で表示する）
                if reason is None and target not in seen:
                    seen.add(target)
                    out.append(plugin_dir / path)
    return out


def skill_text_with_split(skill_md: Path) -> str:
    """SKILL.md の本文. 分けた skill なら Read する phase ファイルの本文を後ろに足す（本文を見る検査用）."""
    text = read_text(skill_md)
    entry = split_skill_entry(skill_md)
    if entry is None:
        return text
    files = split_skill_files(split_skill_plugin_dir(entry[0]), only=entry[0])
    return "\n".join([text, *(read_text(p) for p in files)])


def first_heading_index(path: Path) -> int | None:
    """フェンスの外の最初の見出しの行 index（無ければ None）."""
    for i, line in _iter_unfenced_lines(read_text(path).splitlines()):
        if _HEADING_RE.match(line):
            return i
    return None


def _first_heading(path: Path) -> str | None:
    i = first_heading_index(path)
    return None if i is None else read_text(path).splitlines()[i].rstrip()


def _last_line(path: Path) -> str:
    lines = [l.strip() for l in read_text(path).splitlines() if l.strip()]
    return lines[-1] if lines else ""


def check_split_skills(errors: list[str]) -> None:
    """分けた SKILL.md の上限と, phase の鎖（見出し ↔ Read の行 ↔ ファイル ↔ 末尾の「次は」）と, 孤立ファイルを見る.

    鎖が表すのは SKILL.md の既定の並びだけ. skip は次の見出しの入口の条件で, 後戻り（Fix Mode など）は
    本文の分岐で表すので, 末尾の「次は」は常に並びの次を指す（#350 / #426）.
    """
    tag = "split-skill"
    limit = SPLIT_SKILL_MAX_BYTES
    for rel, heading_re, label in SPLIT_SKILLS:
        skill_md = ROOT / rel
        if not skill_md.is_file():
            errors.append(f"[{tag}] 分けた SKILL.md が無い（SPLIT_SKILLS を直す）: {rel}")
            continue
        size = len(skill_md.read_bytes())
        if size > limit:
            errors.append(
                f"[{tag}] SKILL.md が {size:,} byte（上限 {limit:,}）. 本文は phase のファイルへ移す（#426）: {rel}"
            )
        phases = split_skill_phases(skill_md, heading_re, label)
        if not phases:
            errors.append(
                f"[{tag}] phase の見出しが 1 つも無い. 見出しの形を変えたなら SPLIT_SKILLS の正規表現も直す: {rel}"
            )
            continue
        ref_dir = split_skill_ref_dir(rel)
        seen: dict[Path, str] = {}
        for i, (name, heading, reads) in enumerate(phases):
            if len(reads) != 1:
                errors.append(
                    f"[{tag}] 「{heading}」の下に Read の行が {len(reads)} 本（1 本だけ置く。形: "
                    f"入ったら最初に `${{CLAUDE_PLUGIN_ROOT}}/skills/<skill>/references/<file>.md` を Read する）: {rel}"
                )
                continue
            target, reason = split_read_target(rel, reads[0][1])
            shown = f"${{CLAUDE_PLUGIN_ROOT}}/{reads[0][1]}"
            if reason == "outside":
                errors.append(
                    f"[{tag}] 「{heading}」の Read 先 {shown} が {ref_dir.relative_to(ROOT.resolve())}/ の外にある: {rel}"
                )
                continue
            if reason == "missing":
                errors.append(f"[{tag}] 「{heading}」の Read 先 {shown} が無い: {rel}")
                continue
            if target in seen:
                errors.append(
                    f"[{tag}] 「{heading}」と「{seen[target]}」が同じ {shown} を Read している"
                    f"（1 phase 1 ファイル）: {rel}"
                )
                continue
            seen[target] = heading
            frel = target.relative_to(ROOT.resolve())
            fsize = len(target.read_bytes())
            if fsize > limit:
                errors.append(f"[{tag}] phase のファイルが {fsize:,} byte（上限 {limit:,}）: {frel}")
            first = _first_heading(target)
            if first != heading:
                errors.append(
                    f"[{tag}] {frel} の最初の見出し「{first}」が SKILL.md の「{heading}」と違う"
                    f"（Read の行の張り替え漏れか, 見出しの直し漏れ）"
                )
            if rel in UNCHAINED_SPLIT_SKILLS:
                continue
            want = phases[i + 1][0] if i + 1 < len(phases) else None
            m = SPLIT_NEXT_RE.match(_last_line(target))
            if m is None:
                errors.append(
                    f"[{tag}] {frel} の末尾に「**次は <phase>**」（最後の phase は「**ここで終わり**」）が無い"
                )
                continue
            got = m.group("next").strip() if m.group("next") else None
            if got != want:
                errors.append(
                    f"[{tag}] {frel} の末尾は「{f'次は {got}' if got else 'ここで終わり'}」だが, "
                    f"SKILL.md の並びで「{heading}」の次は{f' {want}' if want else '無い（ここで終わり）'}"
                    f"（鎖が切れている。phase を足した・並べ替えたら前の phase の末尾も直す）"
                )
        named = {split_read_target(rel, path)[0] for _n, _h, reads in phases for _i, path in reads}
        for orphan in sorted(p.resolve() for p in ref_dir.rglob("*.md")):
            if orphan not in named:
                errors.append(
                    f"[{tag}] {orphan.relative_to(ROOT.resolve())} はどの phase の見出しからも Read されない"
                    f"（phase の見出しと Read の行を足すか, phase の置き場の外へ移す）"
                )


def _live_pins(path: Path) -> set[tuple[str, str | None]]:
    """ファイルが持つ生きた pin の (正本のパス, anchor)."""
    return {
        (m.group("path"), m.group("anchor"))
        for _, raw in _iter_unfenced_lines(read_text(path).splitlines())
        for m in SSOT_PIN_RE.finditer(INLINE_CODE_RE.sub("", raw))
    }


def _cites_section(line: str, path: str, anchor: str, plugin: str) -> bool:
    """正本のファイル名と `## <anchor>` が同じ行にあるか. `## 8` は `## 8.5` / `## 80` に当たらない.

    ファイル名の直前にディレクトリが書かれていれば, それが正本のパスの末尾と一致するときだけ数える
    （`triage-guide.md` は code-review と feature-dev の両方にあり, `feature-dev/references/triage-guide.md` は
    `code-review/references/triage-guide.md` の参照ではない）. `mycanon.md` は `canon.md` に当たらない.
    `${CLAUDE_PLUGIN_ROOT}` は参照を書いたファイルのプラグイン（`plugin`）のディレクトリとして読む.
    """
    if not re.search(r"## " + re.escape(anchor.rstrip(".")) + r"(?![\d.]*\d)", line):
        return False
    line = line.replace("${CLAUDE_PLUGIN_ROOT}", plugin).replace("{{PLUGIN_ROOT}}", plugin)
    # \w は非 ASCII も含むので, 「正本はcanon.md」のように和文が隣接すると token が繋がって外れる
    for token in re.findall(r"[A-Za-z0-9_./-]+", line):
        token = re.sub(r"^(?:\.\.?/)+", "", token.rstrip("."))
        if token == path or (path.endswith(token) and path[-len(token) - 1] == "/"):
            return True
    return False


def _section_contains(path: Path, outer: str, inner: str) -> bool:
    """正本の `outer` の節（_slice_section と同じ範囲）が `inner` の見出しを含むか. どちらかが一意に決まらなければ偽."""
    heads = _markdown_headings(read_text(path).splitlines())
    o = [k for k, (_, _, h) in enumerate(heads) if _anchor_matches(outer, h)]
    n = [k for k, (_, _, h) in enumerate(heads) if _anchor_matches(inner, h)]
    if len(o) != 1 or len(n) != 1:
        return False
    level = heads[o[0]][1]
    end = next((k for k in range(o[0] + 1, len(heads)) if heads[k][1] <= level), len(heads))
    return o[0] < n[0] < end  # mutation-ok: o と n が同じ見出しになるのは同じ anchor だけで, 呼び出し側は持っていない pin しか渡さない


def check_split_skill_pin_gaps(warnings: list[str]) -> None:
    """分けた skill で, 別のファイルが pin している正本の節を本文で引くのに, その pin を持たないファイル.

    分けたときに pin を 1 本のファイルにだけ移すと, 同じ節を言い換えているほかのファイルが
    正本の変更時の確認から外れる（GitHub #473 で 20 ファイル）. check_ssot_pins は置かれた pin しか
    見ないので置き忘れは上がらない（#493）. 節を指しているだけの参照とは字面で区別できないので
    warning に留める. 導入時の実測: #489 のマージ前の版で 9 ファイルを検出し, 9 件とも #489 で
    pin を足したもの（偽陽性 0）. マージ後の版は 0 件.
    """
    for rel, _heading_re, _label in SPLIT_SKILLS:
        skill_md = ROOT / rel
        if not skill_md.is_file():
            continue  # 一覧の誤りは check_split_skills が error にする
        plugin = split_skill_plugin_dir(rel).name
        files = [skill_md, *split_skill_files(split_skill_plugin_dir(rel), only=rel)]
        # anchor は見出しの前方一致なので `#8` と `#8.` は同じ節. 末尾の `.` を落として比べる
        held = {f: {(p, a.rstrip(".") if a else a) for p, a in _live_pins(f)} for f in files}
        pinned = {pin for pins in held.values() for pin in pins if pin[1] is not None}
        for f in files:
            whole = {p for p, a in held[f] if a is None}
            for path, anchor in sorted(pinned - held[f]):
                if path in whole:
                    continue  # ファイル全体の pin は節の変更も拾う
                if (ROOT / path).resolve() == f.resolve():
                    continue  # 正本そのものには pin を置けない（自己参照は check_ssot_pins の error）
                if (ROOT / path).is_file() and any(
                    p == path and a is not None and _section_contains(ROOT / path, a, anchor) for p, a in held[f]
                ):
                    continue  # 親の節の pin は子の節の変更も拾う
                hit = next(
                    (i for i, raw in _iter_unfenced_lines(read_text(f).splitlines())
                     if _cites_section(raw, path, anchor, plugin)),
                    None,
                )
                if hit is not None:
                    warnings.append(
                        f"[split-skill-pin] {f.relative_to(ROOT)}:{hit + 1} が {path} `## {anchor}` を引くが, "
                        f"その節の pin が無い（同じ skill の別のファイルは持つ）. 節の中身を言い換えているなら "
                        f"<!-- SSOT: {path}#{anchor} @00000000 --> を置き, 版上げの後に --update-ssot-pins で確定する. "
                        f"指しているだけなら置かず, 正本のファイル名と節を別の行に書き分ける（docs/ssot-pin.md の判定と落とし穴）"
                    )


#: 計測ストア（private リポジトリ review-metrics）の clone。CI と他人の機には無いので、無ければ黙って飛ばす
METRICS_STORE_ENV = "REVIEW_METRICS_DIR"
METRICS_STORE_DEFAULT = Path.home() / ".claude" / "review-metrics"
#: missing_coverage に載る観点名の出どころ（ファイル名が観点名。specialist は `specialist-<ファイル名>` でも書かれる）
METRICS_FOCUS_DIRS = ("focus", "explorer", "specialist")


def _metrics_vocab(path: Path, key: str | None = None) -> set[str]:
    """語彙ファイルの値. `key` を渡すと `パス 値` の行からそのパスの値だけを取る."""
    values: set[str] = set()
    for line in read_text(path).splitlines():
        # 計測ストアの sanitize.py（`_vocab_lines`）と同じく行内の `#` 以降も落とす
        line = line.split("#", 1)[0].strip()
        parts = line.split(None, 1)
        if not line:
            pass
        elif key is None:
            values.add(line)
        elif len(parts) == 2 and parts[0] == key:
            values.add(parts[1].strip())
    return values


#: payload のキーの正本（`## 16` の表の 1 列目）
METRICS_CONTRACT_DOC = Path("code-review") / "references" / "orchestration-measurement.md"
METRICS_CONTRACT_SECTION = "## 16."
#: 表の 1 列目の行内コードのうち, キー名の形のもの（`duration_*` のような wildcard と `1` のような値は外れる）
METRICS_KEY_RE = re.compile(r"`([a-z_][a-z0-9_]*)`")


def _metrics_deny_keys(sanitize: Path) -> frozenset[str] | None:
    """計測ストアの `bin/sanitize.py` の `DENY_KEYS`. 読めなければ None（複製を持たず, 正本から読む）."""
    try:
        tree = ast.parse(read_text(sanitize))
    except (OSError, SyntaxError, ValueError):
        return None
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "DENY_KEYS"):
            value = node.value
            # `frozenset({...})` の形なら中の集合を読む
            if isinstance(value, ast.Call) and len(value.args) == 1:
                value = value.args[0]
            try:
                keys = ast.literal_eval(value)
            # 集合の要素が hash できない（`{[1]}`）と TypeError になる
            except (ValueError, TypeError):
                return None
            if isinstance(keys, (set, frozenset, list, tuple)) and all(isinstance(k, str) for k in keys):
                return frozenset(keys)
            return None
    return None


def metrics_contract_keys(text: str) -> set[str]:
    """`## 16` の表のうち, 1 列目の見出しが「フィールド」を含む表の 1 列目にあるキー名.

    表の名前は入れ子を親なしで書く（`agents_abandoned` は `dispatch.agents_abandoned`）ので, 照合は末尾一致で行う.
    1 列目が値の表（`schema` の値の一覧など）は見出しで外す.
    """
    keys: set[str] = set()
    in_section = False
    in_table = False  # mutation-ok: 見出しの行より前に表の本文の行は来ない
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("## "):
            in_section = line.startswith(METRICS_CONTRACT_SECTION)
        elif in_section and line.startswith("|"):
            # 区切りの行（`|---|`）の 1 列目は行内コードを持たないので, 本文の行と同じに読んでも何も拾わない
            first = line.split("|")[1]
            if i + 1 < len(lines) and lines[i + 1].startswith("|---"):
                in_table = "フィールド" in first
            elif in_table:
                keys |= set(METRICS_KEY_RE.findall(first))
    return keys


def check_metrics_payload_keys(warnings: list[str], store: Path) -> None:
    """`## 16` の表のキー名が計測ストアの `vocab/payload_keys.txt` に無いか（GitHub issue #417）.

    語彙に無いキーは同期で落ち, 追随漏れは 4 回起きた（`invocation.rereview` / `review_scope` /
    `plan_expected` / `review_mode`）. 計測ストアが意図して落とす `DENY_KEYS` は除く. 列挙型の値は見ない.
    表に無いキーを publish が足した回は拾えない（表に載せるのは `## 16` の既存の手順）.
    """
    keys_file = store / "vocab" / "payload_keys.txt"
    doc = ROOT / METRICS_CONTRACT_DOC
    if not (keys_file.is_file() and doc.is_file()):
        return
    sanitize = store / "bin" / "sanitize.py"
    deny = _metrics_deny_keys(sanitize)
    if deny is None:
        warnings.append(
            f"[metrics-vocab] {tilde_path(sanitize)} から DENY_KEYS を読めないので, payload のキーの照合を飛ばした"
        )
        return
    # 末尾一致 = 最後の段がキー名と一致. 途中の段の `[]`（`x[].y`）は外す. 末尾が `[]` の行（`x[]`）は配列の要素のパスで,
    # sanitize.py はキー `x` そのものを `x` の行でしか残さないので数えない
    tails = {
        path.replace("[]", "").rsplit(".", 1)[-1]
        for path in _metrics_vocab(keys_file)
        if not path.endswith("[]")
    }
    missing = sorted(metrics_contract_keys(read_text(doc)) - tails - deny)
    if missing:
        warnings.append(
            f"[metrics-vocab] 計測ストアの payload_keys に無いキー {len(missing)} 件（{METRICS_CONTRACT_DOC} の"
            f" ## 16 の表にある。同期で落ちる。{tilde_path(keys_file)} に足して"
            f" bin/sync --refresh）: {', '.join(missing)}"
        )


def check_metrics_vocab_drift(warnings: list[str], store: Path | None = None) -> None:
    """publish が送りうる名前が計測ストアの語彙に無いか（非ブロッキング warning / GitHub issue #345）.

    語彙に無い値は計測ストアの同期が `other` に置き換え, 気づくのは落ちた後になる（追随漏れ 5 回中 4 回）.
    見るのは列挙できる 3 つ: `invocation.parent`（code-review 以外の skill / command 名）と
    missing_coverage の観点名（`references/prompts/{focus,explorer,specialist}/` のファイル名. specialist は
    `specialist-<ファイル名>` の綴りも）と, payload のキー（`check_metrics_payload_keys`）.
    語彙にだけある値（改名前の旧名など）は意図して残すので数えない.
    """
    if store is None:
        env = os.environ.get(METRICS_STORE_ENV)
        store = Path(env) if env else METRICS_STORE_DEFAULT
    vocab = store / "vocab"
    check_metrics_payload_keys(warnings, store)
    strings, coverage = vocab / "string_values.txt", vocab / "missing_coverage.txt"
    if not (strings.is_file() and coverage.is_file()):
        return
    names = set()
    for plugin_json in ROOT.glob("*/.claude-plugin/plugin.json"):
        plugin = plugin_json.parent.parent
        # code-review 自身は parent にならない（lib/invocation.py の `_is_code_review`）
        if plugin.name == "code-review":
            continue
        names |= {f"{plugin.name}:{p.parent.name}" for p in plugin.glob("skills/*/SKILL.md")}
        names |= {f"{plugin.name}:{p.stem}" for p in plugin.glob("commands/*.md")}
    missing = sorted(names - _metrics_vocab(strings, "invocation.parent"))
    if missing:
        warnings.append(
            f"[metrics-vocab] 計測ストアの invocation.parent に無い名前 {len(missing)} 件（publish 後に other へ"
            f"置き換わる。{tilde_path(strings)} に足して bin/sync --refresh）: {', '.join(missing)}"
        )
    prompts = ROOT / "code-review" / "references" / "prompts"
    focuses = {p.stem for d in METRICS_FOCUS_DIRS for p in (prompts / d).glob("*.md")}
    focuses |= {f"specialist-{p.stem}" for p in (prompts / "specialist").glob("*.md")}
    missing = sorted(focuses - _metrics_vocab(coverage))
    if missing:
        warnings.append(
            f"[metrics-vocab] 計測ストアの missing_coverage に無い観点 {len(missing)} 件（{tilde_path(coverage)}"
            f" に足して bin/sync --refresh）: {', '.join(missing)}"
        )


def tilde_path(path: Path, home: Path | None = None) -> str:
    """`$HOME` 配下を `~` 始まりにする（warning にユーザー名入りの絶対パスを出さない）."""
    try:
        return "~/" + str(path.relative_to(Path.home() if home is None else home))
    except ValueError:
        return str(path)


#: 同梱シェルスクリプトの走査対象。**`skills/*/scripts/` を落とさない**（GitHub issue #177）:
#: skill 同梱の配布物でありながら `scripts/**` にも `hooks/**` にも掛からない位置にある
PLUGIN_SHELL_GLOBS = ("scripts/**/*.sh", "hooks/**/*.sh", "skills/*/scripts/**/*.sh")

#: repo 直下の共通スクリプト。**どのプラグイン版にも属さない**が、壊れるとゲートが丸ごと
#: 死ぬので同じ検査を通す（プラグイン配下だけを見ていた / GitHub issue #177）
REPO_LOCAL_SHELL_GLOBS = (".claude-plugin/scripts/*.sh", ".claude-plugin/lib/*.sh",
                          ".claude/*.sh", ".githooks/pre-commit")


def _dedup(paths) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for p in paths:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def _plugin_shell_scripts(plugin_dir: Path) -> list[Path]:
    return _dedup(sh for g in PLUGIN_SHELL_GLOBS for sh in sorted(plugin_dir.glob(g)))


def _repo_local_shell_scripts() -> list[Path]:
    return _dedup(p for g in REPO_LOCAL_SHELL_GLOBS for p in sorted(ROOT.glob(g)) if p.is_file())


def _check_shell_syntax_in(scripts: list[Path], errors: list[str]) -> None:
    if not shutil.which("bash"):
        return
    for sh in scripts:
        proc = subprocess.run(
            ["bash", "-n", str(sh)], capture_output=True, text=True, check=False
        )
        if proc.returncode != 0:
            detail = (proc.stderr or "").strip().splitlines()
            errors.append(
                "[shell-syntax] bash -n が失敗: %s%s"
                % (sh.relative_to(ROOT), (" — " + detail[0]) if detail else "")
            )


def check_same_name_command_reads_skill(plugin_dir: Path, errors: list[str]) -> None:
    """同名ペアの command 本文は SKILL.md への Read 誘導を持つ（GitHub issue #219）.

    command 名と skill 名が同名だと、`/plugin:name` でも `Skill plugin:name` でも**注入されるのは
    `commands/*.md` の本文**で、SKILL.md には到達しない（#206 の本文版）。本文が「X スキルを
    使って」だけの薄いラッパだと、model は手順を記憶から再現するか cache を `ls | head -1`
    で掴む — 実測（2026-09-06 / yatima）では辞書順で旧版 2.105.1 を掴み、publish まで丸ごと
    落ちた。**`skills/<name>/SKILL.md` のパスが本文にあること**だけを見る（書き方は縛らない。
    パスの前に何があるか — 別プラグインの skill を指していないか — までは見ない）。

    別名ペア（COMMAND_SKILL_ALIASES）も見る。対応づけた skill の名前のパスを求め、独自の手順を持つ
    command（ALIAS_COMMANDS_WITH_OWN_PROCEDURE）は外す。
    """
    name = plugin_dir.name
    for skill_md in sorted((plugin_dir / "skills").glob("*/SKILL.md")):
        sname = skill_md.parent.name
        cmd_md = plugin_dir / "commands" / f"{sname}.md"
        if cmd_md.is_file() and not _command_body_reads_skill(cmd_md, sname):
            errors.append(
                f"[skill-hop-cmd:{name}] 同名 command の本文が SKILL.md への Read 誘導を持たない"
                f"（`${{CLAUDE_PLUGIN_ROOT}}/skills/{sname}/SKILL.md` を Read する 1 行を本文に置く / "
                f"GitHub issue #219）— {cmd_md.relative_to(ROOT)}"
            )
    # 別名ペアも同じ: `/commit` も `Skill dev-workflow:commit` も command 本文だけが返り、名前の違う
    # skill の SKILL.md には届かない。参照先の欠落は check_allowed_tools_pair が error にするので、ここでは見ない
    for (plugin, cmd), sname in COMMAND_SKILL_ALIASES.items():
        if plugin != name or (plugin, cmd) in ALIAS_COMMANDS_WITH_OWN_PROCEDURE:
            continue
        cmd_md = plugin_dir / "commands" / f"{cmd}.md"
        if (plugin_dir / "skills" / cmd / "SKILL.md").is_file():
            continue  # 同名 skill があれば同名ペアとして上で見ている（check_allowed_tools_pair と同じ同名優先）
        if not (cmd_md.is_file() and (plugin_dir / "skills" / sname / "SKILL.md").is_file()):
            continue
        if not _command_body_reads_skill(cmd_md, sname):
            errors.append(
                f"[skill-hop-cmd:{name}] 別名の command（{cmd} → {sname}）の本文が SKILL.md への Read 誘導を持たない"
                f"（`${{CLAUDE_PLUGIN_ROOT}}/skills/{sname}/SKILL.md` を Read する 1 行を本文に置く。"
                f"skill と別の手順を持つ command なら ALIAS_COMMANDS_WITH_OWN_PROCEDURE に理由と載せる）"
                f"— {cmd_md.relative_to(ROOT)}"
            )


def _command_body_reads_skill(cmd_md: Path, sname: str) -> bool:
    """command 本文（frontmatter の外）に `skills/<sname>/SKILL.md` のパスがあるか."""
    text = read_text(cmd_md)
    # maxsplit=1: 本文に水平線（`---`）があっても、その前の誘導を捨てない
    body = text.split("\n---\n", 1)[-1] if text.startswith("---\n") else text
    return f"skills/{sname}/SKILL.md" in body


def check_shell_syntax(plugin_dir: Path, errors: list[str]) -> None:
    """同梱シェルスクリプトの構文を `bash -n` で検証する.

    LLM が書いたスクリプトは「構文は通るが動かない」より前に「そもそも構文エラー」で
    配布されうるのに、CI は manifest と doc しか見ていなかった（issue #123 の meta-review）.
    `bash -n` は決定的・高速なので errors 扱いにする（CLAUDE.md「決定的 hook > LLM 判定」）.
    shellcheck のような深い解析は未導入環境があるため対象外.
    """
    _check_shell_syntax_in(_plugin_shell_scripts(plugin_dir), errors)


# `"$VAR（..."` のように**裸の変数展開の直後が非 ASCII**だと、UTF-8 ロケールの bash が
# その 1 バイト目まで変数名に取り込む（実測: `LC_CTYPE=C.UTF-8` / `ja_JP.UTF-8` /
# `en_US.UTF-8` で `DIFF<0xef>: unbound variable`。C / POSIX では**再現しない**）。
# `set -u` と組み合わさると、そのメッセージを出さずに exit 1 する。
#
# 昇格根拠: detect-recent-review.sh の WARN が丸ごと死んでいた（`--diff` 明示指定の
# 不在を「黙らない」ための経路が、まさに黙っていた）。**開発者のシェルが C ロケールだと
# 再現しない**ので人手レビューで見つかりにくい一方、判定は正規表現で決まる。
# 既存 repo での実測は 1 件（この欠陥そのもの）＋ コメント行 1 件で、後者は除外規則で落ちる。
BARE_EXPANSION_BEFORE_MULTIBYTE_RE = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*(?=[^\x00-\x7f])")


def check_shell_multibyte_expansion(plugin_dir: Path, errors: list[str]) -> None:
    """`${VAR}` の波括弧が無い展開の直後に非 ASCII 文字が来る箇所を検出する."""
    _check_shell_multibyte_in(_plugin_shell_scripts(plugin_dir), errors)


def check_shell_repo_local(errors: list[str]) -> None:
    """repo 直下の共通スクリプトにも構文・多バイト展開の検査を当てる（GitHub issue #177）.

    プラグイン配下ではないので per-plugin の CHECKS には乗らないが、**壊れると
    ゲートが丸ごと死ぬ**のはこちらの方。旧 CLAUDE.md（今は .claude/rules/shell.md）は多バイト展開の罠を
    repo 全体の規約として書いていたのに、強制はプラグイン配下だけに掛かっていた.
    """
    scripts = _repo_local_shell_scripts()
    _check_shell_syntax_in(scripts, errors)
    _check_shell_multibyte_in(scripts, errors)


def _check_shell_multibyte_in(scripts: list[Path], errors: list[str]) -> None:
    for sh in scripts:
        for lineno, line in enumerate(read_text(sh).splitlines(), start=1):
            stripped = line.lstrip()
            if stripped.startswith("#"):
                continue  # コメント行は展開されない
            # 行内コメント以降も展開されないので落とす（`code # 説明の $VAR（...）`）
            code = line.split(" #", 1)[0]
            match = BARE_EXPANSION_BEFORE_MULTIBYTE_RE.search(code)
            if match is None:
                continue
            errors.append(
                "[shell-multibyte] %s:%d 展開 `%s` の直後が非 ASCII。UTF-8 ロケールの bash が"
                "変数名に取り込み `set -u` で落ちる（`${%s}` と波括弧で囲む）"
                % (sh.relative_to(ROOT), lineno, match.group(0), match.group(0)[1:])
            )


CHECKS = [
    check_allowed_tools_exists,
    check_allowed_tools_pair,
    check_hooks_safety,
    check_hook_script_refs,
    check_safe_hook_sync,
    check_references,
    check_prompt_path_form,
    check_doc_anchors,
    check_trigger_phrases,
    check_same_name_command_reads_skill,
    check_shell_syntax,
    check_shell_multibyte_expansion,
    check_doc_structure,
    check_pending_version_placeholder,
]


#: `plugin.json` の description 上限（超過は warning）.
#:
#: **設計 `.claude/designs/20260610-plugin-description-diet.md` の Phase 3**。description は
#: 「これは何のプラグインか」を伝える 1〜2 文だが、バージョンアップごとに機能詳細を積層して
#: リリースノート化する（実測: code-review が 915 → 2177 字）。規約に「短く書け」と書いても
#: 再発したので機械強制に昇格させる（CLAUDE.md「ルール配置の意思決定」の昇格基準）。
#:
#: **値は実測から導く**（`docs/rule-placement.md`「昇格を決める前に発火数を測る」）。
#: 設計時（2026-06）の 160 字は当時の分布に合わせた値で、2026-08 に測り直すと 17 中 14 件が
#: 超過して警告の壁になる。現在の分布は 358 字と 502 字の間に自然な切れ目があり、
#: **400 なら太った 5 件だけが対象**になる（設計の「太ったものだけを対象にする」意図と同じ）。
#: 全プラグインが健全域へ寄ったら段階的に下げてよい。
PLUGIN_DESC_CHAR_LIMIT = 400


def check_plugin_description_size(plugin_dir: Path, warnings: list[str]) -> None:
    """`plugin.json` の description が上限を超えていないか（非ブロッキング）."""
    pj = plugin_dir / ".claude-plugin" / "plugin.json"
    try:
        data = json.loads(read_text(pj))
    except (OSError, json.JSONDecodeError):
        return  # 読めない plugin.json は SSoT 検査（validate_ssot）の領分
    desc = data.get("description") or ""
    if len(desc) > PLUGIN_DESC_CHAR_LIMIT:
        warnings.append(
            f"[desc-size:{plugin_dir.name}] plugin.json の description が {len(desc)} 字"
            f"（上限 {PLUGIN_DESC_CHAR_LIMIT}）。機能詳細は CHANGELOG / README / SKILL.md へ"
            f" — .claude/designs/20260610-plugin-description-diet.md"
        )


#: 「人手で 1 度確認すれば済むが、確認したことを記録する口が無い」助言のタグ.
#: 既定では**件数だけ**を出す（GitHub issue #182）。2026-06-01 の導入以来 42〜73 件が
#: 毎回そのまま出続け、**行動につながる警告（skill-size 等）を埋めていた**。
#: `docs/rule-placement.md`「真陽性ゼロの警告は既存の全警告の信頼度を下げる」の運用側の答え。
ADVISORY_WARNING_TAGS = ("minimality:",)


def _is_advisory(warning: str) -> bool:
    return any(warning.startswith(f"[{tag}") for tag in ADVISORY_WARNING_TAGS)


def _print_warnings(warnings: list[str], *, verbose: bool) -> None:
    """warnings を「行動できるもの」と「助言」に分けて出す.

    行動できるものは**常に全件**出す。助言は既定で件数のみ（`--verbose` で全件）—
    毎回同じ数十行が出ると「⚠️ が出たときだけ行動する」契約が成り立たなくなる。
    """
    advisory = [w for w in warnings if _is_advisory(w)]
    actionable = [w for w in warnings if not _is_advisory(w)]

    if actionable:
        print("Plugin quality warnings (非ブロッキング / 要対応):", file=sys.stderr)
        print("", file=sys.stderr)
        for w in actionable:
            print(f"  - {w}", file=sys.stderr)
        print("", file=sys.stderr)

    if advisory:
        if verbose:
            print("Plugin quality advisories (人手確認 / 非ブロッキング):", file=sys.stderr)
            print("", file=sys.stderr)
            for w in advisory:
                print(f"  - {w}", file=sys.stderr)
            print("", file=sys.stderr)
        else:
            print(f"  （人手確認の助言 {len(advisory)} 件は省略。全件は --verbose）",
                  file=sys.stderr)
            print("", file=sys.stderr)


def resolve_plugins(args: list[str]) -> list[Path]:
    """引数のプラグイン名 / パスを解決する（引数なしなら全プラグイン）.

    **相対パスは CWD ではなく ROOT 基準で解く**（GitHub issue #176）: CWD 相対だと
    リポジトリ外から `validate_plugin_quality.py code-review` を起動したときに
    存在しないディレクトリへ解決され、**プラグイン別検査を 1 つも走らせずに passed** になる.
    """
    if args:
        return [Path(a).resolve() if Path(a).is_absolute() else (ROOT / a).resolve()
                for a in args]
    return sorted(p.parent.parent for p in ROOT.glob("*/.claude-plugin/plugin.json"))


def main() -> int:
    args = sys.argv[1:]
    update_pins = "--update-ssot-pins" in args
    verbose = "--verbose" in args
    args = [a for a in args if a not in ("--update-ssot-pins", "--verbose")]
    if update_pins:
        print("Updating SSoT pins (正本を確認済みとして打ち直す):", file=sys.stderr)
        # errors を捨てない: 打ち直しは pin 記法のミスが最も起きる操作なので,
        # canonical 欠落 / anchor 不明などをその場で出さないと次の pre-commit まで露見しない
        pin_errors: list[str] = []
        n = check_ssot_pins(pin_errors, update=True)
        print(f"  total: {n} pin(s) updated", file=sys.stderr)
        for e in pin_errors:
            print(f"  - {e}", file=sys.stderr)
        return 1 if pin_errors else 0
    plugins = resolve_plugins(args)
    errors: list[str] = []
    warnings: list[str] = []
    for plugin_dir in plugins:
        if not (plugin_dir / ".claude-plugin" / "plugin.json").is_file():
            # **黙って飛ばさない**（GitHub issue #176）: 綴り間違いや別 cwd からの起動で
            # 「検査を 1 つも走らせずに passed」になる。指定したのに見つからないのは違反
            errors.append(f"[args] 指定されたプラグインが無い（plugin.json を見つけられない）: {plugin_dir}")
            continue
        for check in CHECKS:
            check(plugin_dir, errors)
        check_allowed_tools_minimality(plugin_dir, warnings)
        check_hook_self_judgement(plugin_dir, warnings)
        check_agent_effort(plugin_dir, warnings)
        check_plugin_enabled_key_only(plugin_dir, warnings)
        check_repo_local_refs(plugin_dir, warnings)
        check_plugin_description_size(plugin_dir, warnings)
        check_disabled_pair(plugin_dir, warnings)

    check_byte_replicas(errors)
    check_routing_axes_sync(errors)
    check_comment_rule_sync(errors)
    check_doc_sync_rule_sync(errors)
    check_backend_detect_sync(errors)
    check_comment_polish_wiring(errors)
    check_schema_markers_sync(errors)
    check_test_collection(errors)
    check_duplicate_test_bodies(errors)
    check_ssot_pins(errors)
    check_hype_words(errors)
    check_review_misses(errors)
    check_event_bus_sync(errors)
    check_shell_repo_local(errors)
    check_context_budget(warnings)
    check_router_trigger_drift(warnings)
    check_skill_body_size(warnings)
    check_split_skills(errors)
    check_split_skill_pin_gaps(warnings)
    check_metrics_vocab_drift(warnings)

    if warnings:
        _print_warnings(warnings, verbose=verbose)

    if errors:
        print("Plugin quality validation failed:", file=sys.stderr)
        print("", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        print("", file=sys.stderr)
        print(f"  total: {len(errors)} issue(s)", file=sys.stderr)
        return 1

    print(f"Plugin quality validation passed ({len(plugins)} plugins, {len(warnings)} warning(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())

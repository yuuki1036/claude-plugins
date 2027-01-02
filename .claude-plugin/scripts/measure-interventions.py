#!/usr/bin/env python3
"""measure-interventions.py — transcript から人の介入点を数える（AI-DLC v2 原則 1 の物差し）.

人がどこで判断・修正・差し戻しをしているかを数え、機械の検査へ移す候補を選ぶための計測。
入力は `~/.claude/projects/<slug>/*.jsonl` の main transcript（`subagents/` 配下と isSidechain の行は除く）。
transcript はマシンローカルなので、マシンごとに走らせる。

人の発話は `origin.kind == "human"` の user 行だけを数える。この欄が無い行は claude -p の eval・grader・
別セッションからの起動で、人の発話ではない（m1 の実測で、origin が無く promptSource=sdk の 1,281 行中
882 行が eval のプロンプトだった）。

出力（--out の下。既定は毎回新しく作る一時ディレクトリ。固定名にすると、共有の /tmp で他のユーザーが先に
置いた dir や symlink に書きうる）。集計（--merge 以外）の --out が git の作業ツリーの中なら exit 2 で止める
（本文を含む events.jsonl がコミットされうる。~/.claude も git で管理していることがある）:
- summary.md / summary.json — 件数だけ。共有してよい。既定でプロジェクト名・質問の見出し・
  このマーケットプレイス外のスキル名と hook のプラグイン名・MCP サーバー名を伏せる（--names で出す）
- events.jsonl — 1 介入 1 行。人の発話の本文と直前の assistant 発話の末尾を含むので**持ち出さない**

`--merge m1/summary.json m2/summary.json` はマシンごとの summary.json を足し合わせる（合算を LLM にさせない）。
期間の指定（since / until）が揃っていない・伏せ字なしの summary が混ざるときは stderr に警告する。
`--labels labels.jsonl` は、LLM が events.jsonl の発話に付けた分類（1 行 1 件の
`{"session", "ts", "qi", "label", "target"}`）を (session, ts, qi) で突き合わせて summary に件数として足す。
qi は AskUserQuestion の何問目か（prompt の行には無い）。1 回の呼び出しの質問はどれも同じ ts を持つため。
語彙は LABELS / TARGETS に固定し、外れた値は `(語彙外)`、修正・差し戻し・方針の指定で target が無いものは
`(未記入)`、突き合わない行は `unmatched_labels`、同じキーの 2 行目以降は `duplicate_labels` に数える
（綴りの揺れ・書き漏れ・重複で件数が黙って消えないように）。`check` などそれ以外の欄は summary に出さない。
分類の対象は本文を持つ prompt（start / free / reply / button-primary / button-alt）と question:free-text の行だけ。

介入の種別（kind:sub）:
- prompt:start — セッション最初の発話（作業の起動。介入ではなく分母）
- prompt:slash / prompt:bash — slash command / `!` で人が打ったシェル
- prompt:button-primary / prompt:button-alt — wrap_up のボタン。primary は actions[0]（Claude の推奨）
- prompt:reply — 直前に問いがあった応答（wrap_up の ask か、assistant の末尾 3 行に問いの記号か、
  問い・依頼の文末（ください・ますか 等））
- prompt:free — 問われずに出した発話。修正・差し戻し・方針の指定の候補で、中身は LLM が分類する
- prompt:card — 提案カードの「ここで実行」（アプリが送る定型文）
- prompt:resume — 利用上限の解除・要約後の続き（分母にも数えない）
- question:recommended / question:alternative / question:multi / question:free-text / question:unanswered —
  AskUserQuestion の 1 問。推奨は label に Recommended / 推奨 を含む選択肢、無ければ先頭
- interrupt:turn / interrupt:tool-use — 人が中断した
- reject:<tool> — 人が tool の呼び出しを拒否した（AskUserQuestion を閉じたものは reject:AskUserQuestion）
- hook-block:<plugin> — PreToolUse hook が止めた。人ではなく機械の介入で、比較のために数える

prompt には文の形（form）も付ける。sub（問われたか）とは独立:
continue（「次」「y」「進めて」等の続行だけ）/ poll（「まだ？」等の催促）/ routine（commit・push・merged 等の
定型操作の語だけ）/ choice（「1」「A」「1,2」等の番号か英字 1 文字の選び。「n」「no」「ng」は text）/ pasted（貼り付け）/
text（それ以外）。
continue・routine が多い所は、人が止まった工程を押し進めているだけで、機械に移す第一候補になる。

同じ uuid の行が別のファイルにもう一度出たら（fork・続きのセッションに複製された履歴）、2 回目以降は数えない。

スキルへの帰属: 同じセッションで直前に起動したスキル（Skill tool / 組み込みでない slash command）に、起動の後の人の
発話 5 回目まで帰属させる（slash は起動の発話自身も帰属する）。それより後と、起動の無いものは (no-skill)。

実利用の集計（#695）。skill・plugin・feature-dev の phase が実際に使われているかを数える:
- skill_routes — skill の起動を経路で分ける。slash command の本文が人の発話を挟まずに同じ名前（短い名前で
  比べる）の Skill tool を呼んだときは、その最初の 1 回を slash の起動に含める。判定は slash → none → skill → hook → prompt の順:
  slash（人が打った slash command）/ none（そのセッションで人の発話も resume もまだ無い。eval・別セッションからの
  起動）/
  skill（前の起動の後、人の発話を挟まずに Skill tool。skill の本文が次の skill を起こした連鎖）/
  hook（直近の人の発話のターンに届いた hook の注入の本文が、その skill の名前（`plugin:skill`）か `/skill` を
  語の境界つきで含む。SessionStart の注入は見ない）/
  prompt（それ以外。人の発話を受けた Skill tool）。none を skill より先に見るのは、人が起点でない連鎖を人の
  利用に混ぜないため。skill を hook より先に見るのは、PreToolUse・PostToolUse などの注入も skill 名を含みうるので、
  逆の順では連鎖まで hook に吸われるため。UserPromptSubmit の注入は人の発話の行より前に記録される（m1 の実測で 199 件中 191 件）
  ので、直前の assistant 行より後に届いた UserPromptSubmit の注入だけを次のターンへ持ち越す（Stop の注入も
  同じ位置に記録されるが、前のターンのもの）。合計は skill_activations と一致する
- phase_reads — Read の file_path が `skills/feature-dev/references/phase-<x>.md` のものを phase ごとに数える
  （版の dir の有無は問わない）。0 件の phase も出し、md ではフォークの後に足した phase（FORKED_PHASES）に印を付ける
- hook_injections — hook の注入を plugin × hookEvent で数える。対象は attachment 行のうち、content が空でない
  hook_success（stdout。Claude の文脈に入る CONTEXT_STDOUT_EVENTS のものだけ。ほかの event の stdout は transcript
  にしか出ない）と hook_additional_context。content が list なら要素ごとに 1 件と数える
  （1 つの attachment に複数のプラグインの注入が並ぶ）。帰属は (a) 本文の先頭の `[<plugin>]`・`## <plugin>:`・
  見出しの括弧書きの名前・名前で始まる文（`<plugin> の…`）がマーケットプレイスのプラグインに一致すれば、その名前
  (b) attachment.command を repo の `<plugin>/hooks/hooks.json` の command と args をつないだ文字列で引く
  （git の履歴で消えたプラグインを含め、複数のプラグインが同じ command を持てば引かない。今のツリーにも、消えたプラグインの
  最後の版にも無い command は、過去の版で引く。浅い clone では履歴を
  読めず今のツリーだけで引くので、stderr に WARN を出す）
  (c) どちらでもなければ (unattributed)。帰属不明は推測で割り振らず、件数を出す
- hook_failures — hook の失敗を種類 × plugin × hookEvent で数える（#798）。失敗しても作業は止まらず、ほかのどこにも
  件数が残らない。種類は attachment の型を先に見て、1 行を 1 種類にだけ数える:
  hook_non_blocking_error は not_found（stderr に `run /plugin to reinstall`。プラグインの置き場所が無く起動できない）→
  python_error（stderr に `Traceback`）→ other（どちらでもない）の順 /
  hook_cancelled は timedOut が true なら cancelled_timeout、false なら cancelled（多くは人の中断で、interrupt:turn にも
  数えられている）、欄が無ければ cancelled_unknown。guardrail-protect の入口が検査を自分で打ち切った回
  （stderr に `秒で終わらないので打ち切った` の行）も、型によらず cancelled_timeout。入口は 1 回で 1 件なので、検査を 1 本ずつ
  登録していた頃（1 回の Bash で最大 8 件）の件数とは比べられない（前後で
  比べるなら、時間切れが 1 件以上あった Bash の回数を使う）。操作を止めた回は hook の記録が残らず、ここでは数えない
  （理由は tool_result に残り、hook-block に入る）/
  hook_success は、stderr に予期しない失敗の行（safe-hook.sh の `[<plugin>:<hook>:Unexpected]` か、hook が自分で出す
  `[<plugin>:<hook>] Unexpected:`）があれば unexpected
  （ERR trap で途中で落ちた回と、検出器の失敗などを hook が自分で報告した回の両方。行の本文では分けない）。
  command から分かる持ち主（プラグイン名。リポジトリの設定の hook ならスクリプト名）とその行の名前が違えば、hook が
  検出として出した文字列と見て数えない。command が通し番号の記録では照らせないので、検出の文字列が混ざりうる。
  `Traceback` だけの hook_success は数えない（m1 の実測で 26 件すべてが、auto-quality-check.sh が検出として出した
  テストの出力だった）/
  型の名前が `hook_` で始まり error を含むほかの記録（hook_blocking_error は hook が意図して止めたものなので除く）は other。
  帰属は (a) stderr の中の plugin 名（起動できない hook の `(<plugin>@<marketplace>`、予期しない失敗の行。
  ほかのマーケットプレイスのプラグインは `<plugin>@<marketplace>` のまま扱い、同名のプラグインに足さない。
  --plugin-dir で読んだプラグインの `@inline` は、置き場所がこのマーケットプレイスかこの repo のときだけ自分のものとする）
  (b) command の持ち主（hook_injections の (b) と同じ引き方）
  (c) command が `$CLAUDE_PROJECT_DIR`（`${CLAUDE_PROJECT_DIR}` などの書き方も）を含めば (project)（リポジトリの設定の hook。利用者の設定の
  hook も同じ書き方なら入る。`CLAUDE_PLUGIN_ROOT` を含むものは入れない）
  (d) どれでもなければ (unattributed)。command が `command hook 14` のような通し番号の記録があり、(b) と (c) では引けない。
  stderr の本文と command は出力に載せない。subagent の会話の失敗は、ほかの欄と同じく数えない
- hook-block の帰属は、本文の `This hook comes from the <plugin>@<marketplace> plugin.` を先に見る
- procedures — claude-plugins の CLAUDE.md の手順の達成率（met / total）。slug が PROCEDURE_PROJECT に当たる
  この repo の checkout と worktree のセッションだけを見る（ほかのリポジトリには同じ手順が無い）。2026-12-20 決定で m1 の使い捨ての
  集計から移し、m2 でも同じ数え方で回す:
  commit_via_helper（期間に入る `git commit` のうち、同じセッションでそれより前に dev-workflow の
  git-commit-helper か commit（名前空間なしか dev-workflow:）を Skill tool か slash command で起動していたもの。セッション単位の近似で、起動の
  後に helper を通さずに打ったコミットも守った側に入る）/ issue_view_json（本文を読む `gh issue view` の
  うち、`--json` に body を含めて読んだもの。`--json` で body を引かない view は対象外、`--comments`・
  素の view は守っていない側。`--json` は gh issue view の引数（次の区切りまで）から読む）/ pr_auto_merge（期間内に
  `gh pr create` か、名前が create_pull_request で終わる MCP の tool で作った PR のうち、同じセッションか、その行を
  resume で写したセッションで、その PR に set_auto_merge を通したもの。PR 1 本で 1 件）。
  失敗した呼び出しと `--help`・`--dry-run` の付いたコマンドは数えず、1 つの Bash に対象のコマンドが複数あれば
  1 つずつ数える（結果の見方は PROCEDURES の上のコメント）。
  issue_view_json は comments を、pr_auto_merge は merge_method を見ない（手順の一部だけを見る近似）。
  コマンドは、heredoc の本文とシェルコメントを除き、引用符の中身から空白と区切り記号を抜いてから、コマンドの位置（行頭か `;` `&` `|` `(` の後。前に置いた
  `VAR=値`・`do` などの語と、`/opt/homebrew/bin/gh` のような絶対パスは許す）にあるものだけを見る。本文に
  書いた例やテストの文字列を数えないため。使い捨てのリポジトリ（同じコマンドに `git init` か仮の author）と、
  commit 自身の `git -C` か、無ければその前の最後の `cd` がこの repo の外を指すコミットは対象外（行き先が絶対パス・`~`・`..`・変数で、
  `claude-plugins` を含まないとき。相対パスは repo の中と見なす）
- `--events EVENTS_JSONL...` — Event Bus のログ（`<project>/.claude/events.jsonl`）を読み、期間に入る行をイベント
  名ごとに数える（payload は読まない）。md では完了の印のイベントの件数を、対応する skill の起動の数で割った割合も出す
  （EVENT_SKILLS）。worktree の events.jsonl は worktree ごとに別のファイルなので、要るものを全部渡す。worktree の
  ファイルはメインのファイルの写しから始まるので、前に読んだファイルにあった行は数えない（同じファイルの中の同じ
  行は数える）。--merge とは
  併用できない（exit 2）。--project はイベントを絞らないので、併用すると警告する
--names なしでは、マーケットプレイス外の skill 名を (other-skill) に伏せる。プラグイン名（hook の注入・hook の失敗・hook-block）
は、マーケットプレイスのプラグイン・この repo の消えたプラグイン・(unattributed)・(project) 以外を (other) に伏せる。イベント名は、
行ごとに、その行の plugin がマーケットプレイスのプラグインでもこの repo の消えたプラグインでもなければ (other) にまとめる。

exit: 0 = 集計した / 2 = transcript の dir が無い・1 件も無い・期間に入るセッションが無い・--out が git の
作業ツリーの中・--merge / --labels / --events の入力を読めない（0 件の集計を正常に見せない）。
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL_WINDOW = 5
CONTEXT_CHARS = 400
NO_SKILL = "(no-skill)"
OTHER_SKILL = "(other-skill)"

REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
COMMAND_NAME = re.compile(r"<command-name>/?([^<\s]+)</command-name>")
RECOMMENDED = re.compile(r"Recommended|推奨")
REJECTED = "The user doesn't want to proceed with this tool use"
INTERRUPTED = "[Request interrupted by user"
# hook error の 1 行目: `[bash <path>/cache/<marketplace>/<plugin>/<ver>/hooks/scripts/<x>]: [<label>] ...`
# と `[command hook 14]: [<label>] ...` の 2 形がある
HOOK_PATH = re.compile(r"/cache/[^/]+/([^/]+)/[^/]+/hooks/scripts/")
HOOK_LABEL = re.compile(r"hook error: \[[^\]]*\]:\s*\[([^\]]+)\]")
RESUME_PREFIXES = ("I hit my usage limit", "This session is being continued", "作業中に利用制限に達しましたが")
CARD_PREFIX = "このタスクをここで実行してください"
ASK_TAIL = re.compile(r"(ください|しますか|ますか|でしょうか)[。.]?$")
CONTINUE_WORDS = frozenset(
    "y yes ok okay はい うん next 次 つぎ tugi 次へ continue 続けて 続き 進めて すすめて 進めてください やって "
    "お願い お願いします go どうぞ 次は".split()
)
POLL_WORDS = frozenset("まだ 状況 状況確認 どう 終わった できた 進捗".split())
ROUTINE_WORDS = frozenset(
    "commit push pr merge merged maintain done コミット プッシュ マージ マージした 完了 commitして pushして".split()
)
LABELS = ("修正", "差し戻し", "方針の指定", "追加の依頼", "新しい依頼", "質問", "情報の提供", "続行・承認")
TARGETS = ("決定的な検査", "LLM の判定", "人の判断")
NEEDS_TARGET = ("修正", "差し戻し", "方針の指定")
OUT_OF_VOCAB = "(語彙外)"
NO_TARGET = "(未記入)"
# 英字は 1 文字に限る（2 文字にすると「no」「ng」まで番号選びに入る）
CHOICE = re.compile(r"^([0-9]{1,2}|[a-z])(\s*[,、と]\s*([0-9]{1,2}|[a-z]))*$")
# y/n の問いへの「n」は選びではなく拒否（差し戻しの候補）なので text に残す
NEGATIVE_LETTERS = frozenset(("n",))
LABELABLE_SUBS = frozenset(("start", "free", "reply", "button-primary", "button-alt"))
# スキルではない組み込みの slash command（スキルの帰属を上書きさせない）
BUILTIN_COMMANDS = frozenset(
    "add-dir agents btw bug clear compact config context cost doctor effort exit export fast help hooks ide "
    "init login logout mcp memory model output-style permissions plugin plugins privacy-settings "
    "release-notes resume rewind status statusline terminal-setup theme todos upgrade usage vim".split()
)
ROUTES = ("slash", "prompt", "skill", "hook", "none")
FEATURE_DEV_PHASES = ("1", "1.3", "1.4", "1.5", "1.6", "1.7", "1.8", "2", "3", "4", "4.5", "4.8",
                      "5", "5.3", "5.5", "6", "6.7", "6.9", "7")
# 公式の feature-dev（Phase 1〜7）に無く、フォークの後に足した phase
FORKED_PHASES = frozenset("1.3 1.4 1.5 1.6 1.7 1.8 4.5 4.8 5.3 5.5 6.7 6.9".split())
PHASE_READ = re.compile(r"(?:^|/)skills/feature-dev/references/phase-([0-9]+(?:\.[0-9]+)?)\.md$")
HOOK_SOURCE = re.compile(r"This hook comes from the ([A-Za-z0-9_.-]+)@\S+ plugin\.")
# 注入の本文の先頭: `[plugin]` / `[plugin:x]` / `## plugin: ...` / `## 見出し（plugin）` / `## 見出し (plugin)` /
# `plugin backend: ...`・`plugin の計測が ...`（名前で始まる文）。名前がマーケットプレイスのプラグインのときだけ採る
HOOK_TEXT_LABEL = re.compile(
    r"\A\s*(?:\[([a-z0-9-]+)(?::[^\]]*)?\]|##\s+([a-z0-9-]+):|##[^\n]*?[（(]([a-z0-9-]+)[）)]|([a-z0-9-]+)[\s:])"
)
UNATTRIBUTED = "(unattributed)"
# リポジトリの設定（.claude/settings.json）の hook。プラグインの hook で帰属を引けないものと混ぜない
PROJECT_HOOK = "(project)"
HOOK_FAILURES = {
    "not_found": "プラグインの置き場所が無く起動できない",
    "python_error": "Python の例外",
    "unexpected": "予期しない失敗を記録して終了コード 0",
    "cancelled_timeout": "取り消し（時間切れ）",
    "cancelled": "取り消し（時間切れ以外。人の中断など）",
    "cancelled_unknown": "取り消し（時間切れかの記録が無い）",
    "other": "その他",
}
PLUGIN_NOT_FOUND = "run /plugin to reinstall"
PLUGIN_NOT_FOUND_NAME = re.compile(r"\(([A-Za-z0-9_.-]+)@([A-Za-z0-9_.-]+)[^()]*" + PLUGIN_NOT_FOUND)
OWN_MARKET = "yuuki1036-claude-plugins"
# --plugin-dir で読んだプラグインに付く名前。ほかの作者のものにも付くので、置き場所で見分ける
INLINE_MARKET = "inline"
OWN_PLUGIN_PATH = re.compile(r"/(?:yuuki1036-)?claude-plugins/")
# 名前は `<plugin>:<hook>`。1 語だけのものは、プラグインでない hook（auto-quality-check）か、プラグイン名
# （guardrail-protect の public-leak-guard.sh が自分で出す行）
HOOK_UNEXPECTED = re.compile(r"^\[([A-Za-z0-9_.-]+)(:[A-Za-z0-9_.-]+)?(?::Unexpected\]|\] Unexpected:)", re.M)
# guardrail-protect の入口（bash-guards.sh）が、期限までに終わらない検査を打ち切ったときに出す行（#884）
GUARDS_PLUGIN = "guardrail-protect"
GUARD_CUT_OFF = re.compile(r"^\[guardrail-protect\] [a-z-]+: \d+ 秒で終わらないので打ち切った", re.M)
# safe-hook.sh の、名前を付けていない hook の名前
UNNAMED_HOOK = "unknown"
PROJECT_COMMAND = re.compile(r"\$\{?CLAUDE_PROJECT_DIR\b")
REPO_ROOT = Path(__file__).resolve().parents[2]
# 手順の達成率。claude-plugins の CLAUDE.md の手順のうち、tool の呼び出しと結果だけで守ったかが決まる 3 本。
# 数えるのは、結果の行（tool_result）が成功（is_error でない）の呼び出しだけ（途中で止めて結果の行が無い回も除く）:
# - Bash の成否は呼び出しごとに 1 つなので、失敗ならその中のコマンドはどれも数えない。`| tail` などで
#   終了コードが隠れた失敗と、バックグラウンドで起動した後の失敗は見分けられず、成功に入る
# - `||` の後のコマンドは、実行されたものとして数える（実行されたかは結果に残らない）。同じ種類のコマンドが続く
#   `A || A` は、やり直しと見て 1 件にする
# - PR は、結果の中の URL で 1 本ずつ数える。URL を取れない回と、作成のコマンドより URL が多くてどれを作ったか
#   決められない回は数えない（ループの中の作成は 1 つのコマンドで何本も作るので、URL をすべて採る）
# - auto-merge は url の指す PR だけに効き、最後に成功した設定（enabled）で決める。断られた有効化（すでにマージ
#   できる状態の PR など）も、失敗した呼び出しなので守った側に入れない
# git-commit-helper の起動だけは成否を見ない。
# 数え方を変えたら PROCEDURES_VERSION を上げる（版の違う集計を --merge で足すと警告する）。1 は、結果を見ずに
# 呼び出しだけを数えていた版で、summary.json に欄が無い
PROCEDURES_VERSION = 2
PROCEDURES = ("commit_via_helper", "issue_view_json", "pr_auto_merge")
# この repo の checkout と worktree の slug（`-claude-plugins` で終わるか、その worktree）
PROCEDURE_DIR = "claude-plugins"
PROCEDURE_PROJECT = re.compile(r"-claude-plugins(?:$|--claude-worktrees-)")
# dev-workflow の commit 系の skill の短い名前（Skill tool・slash のどちらも、名前空間なしで呼ばれうる）
COMMIT_SKILLS = frozenset(("git-commit-helper", "commit", "dev-workflow:git-commit-helper", "dev-workflow:commit"))
# コマンドの位置: 行頭か区切りの後。前に置いた `VAR=値`・`do` や `if` などの語・オプション付きの xargs と、絶対パスでの起動を許す
_AT_COMMAND = (r"(?:^|[;&|(]|\n)\s*(?:(?:do|then|else|elif|if|while|until|!|\{|time|exec|command|env|"
               r"xargs(?:\s+-(?:[EILPadns]\s+\S+|\S+))*)\s+|\w+=\S*\s+)*(?:\S*/)?")
_GH_REPO = r"(?:(?:-R|--repo)[=\s]?\s*\S+\s+)?"  # gh のリポジトリの指定は、サブコマンドの前にも書ける
GIT_COMMIT = re.compile(_AT_COMMAND + r"git\s+(?:-[cC]\s+\S+\s+)*commit(?![\w-])")  # commit-tree・commit-graph を除く
ISSUE_VIEW = re.compile(_AT_COMMAND + rf"gh\s+{_GH_REPO}issue\s+{_GH_REPO}view\b")
PR_CREATE = re.compile(_AT_COMMAND + rf"gh\s+{_GH_REPO}pr\s+{_GH_REPO}create\b")
NOT_EXECUTED = re.compile(r"(?:^|\s)(?:--help|-h|--dry-run)(?=\s|$)")
PR_URL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")
# 使い捨てのリポジトリの印（作って author を仮に与える）と、この repo の外を指す cd / -C。どちらのコミットも
# この repo の手順の対象外（m1 の非遵守 23 件のうち 21 件がこれだった）
THROWAWAY_REPO = re.compile(r"\bgit\s+init\b|-c\s+user\.(?:name|email)=|\bgit\s+config\s+user\.")
OWN_DIR = re.compile(r"\s-C\s+(\S+)")
# here-string の `<<<` は heredoc ではない。開始行の残り（`> msg && git commit -F msg`）はコマンドとして残す
HEREDOC = re.compile(r"(?<!<)<<(?!<)-?\s*(['\"]?)(\w+)\1([^\n]*)\n.*?(?:\n[ \t]*\2[ \t]*(?=\n|$)|\Z)", re.S)
# 引用の始まり・シェルコメントの始まり・引用符の外のエスケープ
QUOTE_OR_COMMENT = re.compile(r"\\.|['\"]|(?<!\S)#", re.S)
LOOP_START = re.compile(r"[;&|})\n]\s*do\s")
LOOP_END = re.compile(r"[;&|})\n]\s*done\b")
# 終了コード 0 の素の stdout が Claude の文脈に入る hookEvent（code.claude.com/docs/en/hooks「Exit code 0」）
CONTEXT_STDOUT_EVENTS = frozenset(("SessionStart", "UserPromptSubmit", "UserPromptExpansion", "PostModelSwitch"))


def quote_end(text: str, i: int) -> int | None:
    """text[i] の引用符が閉じる位置の次。二重引用符の中の `$(...)` は、その中の引用符ごとひとまとまりに読む。閉じなければ None."""
    if text[i] == "'":
        return text.find("'", i + 1) + 1 or None
    i += 1
    while i < len(text):
        if text[i] == '"':
            return i + 1
        end = substitution_end(text, i + 2) if text.startswith("$(", i) else None
        i = end or i + (2 if text[i] == "\\" else 1)
    return None


def substitution_end(text: str, i: int) -> int | None:
    """`$(` の中身が始まる i から見て、対応する `)` の次。無ければ None."""
    depth = 1
    while i < len(text):
        ch = text[i]
        end = quote_end(text, i) if ch in "'\"" else None
        depth += (ch == "(") - (ch == ")")
        i = end or i + (2 if ch == "\\" else 1)
        if not depth:
            return i
    return None


def command_text(cmd: str) -> str:
    """heredoc の本文とシェルコメントを除き、引用符の中身から空白と区切り記号を抜いた Bash のコマンド.

    中身の文字列がコマンドやオプションの位置に来ないようにしつつ、`cd "/path"` の行き先は残す（moves_out が読む）。
    """
    text = HEREDOC.sub(lambda m: "<<_" + m.group(3), cmd)
    out = []
    i = 0
    while m := QUOTE_OR_COMMENT.search(text, i):
        k = m.start()
        out.append(text[i:k])
        end = quote_end(text, k) if text[k] in "'\"" else None
        if end:
            out.append(re.sub(r"^-", "_", re.sub(r"[\s;&|()]", "", text[k + 1:end - 1])))
        elif text[k] == "#":
            end = text.find("\n", k)
            if end < 0:  # mutation-ok: text[k] は `#` なので、見つかった改行の位置は k より後ろで 0 にならない
                end = len(text)
        else:
            end = m.end()
            out.append("" if m.group(0) == "\\\n" else m.group(0))
        i = end
    out.append(text[i:])
    # `2>&1`・`&>` の & は区切りではない
    return re.sub(r"[<>]&|&>", ">", "".join(out))


def arguments(text: str) -> str:
    """コマンドの直後から始まる text のうち、そのコマンドの引数（次の区切りまで）。`$(...)` の中の区切りでは切らない."""
    depth = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")" and depth:
            depth -= 1
        elif not depth and ch in ";&|)\n":
            return text[:i]
    return text


def commands(pattern: re.Pattern, cmd: str) -> list[tuple[re.Match, str]]:
    """cmd にある pattern のコマンドすべてと、その引数。--help・--dry-run の付いたものと、`A || A` のやり直しは除く.

    cmd は command_text を通したもの。
    """
    found = []
    end = None
    for m in pattern.finditer(cmd):
        args = arguments(cmd[m.end():])
        # やり直しは、前の一致の引数のすぐ後が `||` のもの（m は `||` の 2 文字目から始まる）
        retry = end is not None and cmd[end:m.start() + 1] == "||"
        executed = not NOT_EXECUTED.search(args)
        end = m.end() + len(args) if executed else None
        if executed and not retry:
            found.append((m, args))
    return found


def in_loop(cmd: str, m: re.Match) -> bool:
    """m のコマンドが for / while / until か xargs で繰り返されるか。cmd は command_text を通したもの."""
    before = cmd[:m.end()]
    return "xargs" in m.group(0) or len(LOOP_START.findall(before)) > len(LOOP_END.findall(before))


def pr_urls(text: str) -> list[str]:
    """text にある PR の URL（重複なし・出た順）。URL だけの行があれば、それだけを採る.

    `gh pr create` は作った PR の URL を 1 行で出す。同じ Bash のほかの出力に混ざった別の PR の URL を拾わないため。
    MCP の tool の結果（JSON の object）は、本文などに別の PR の URL を含みうるので、html_url か url だけを採る。
    """
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if isinstance(data, dict):
        for key in ("html_url", "url"):
            if PR_URL.fullmatch(str(data.get(key))):
                return [data[key]]
    alone = [x.strip() for x in text.splitlines() if PR_URL.fullmatch(x.strip())]
    return list(dict.fromkeys(alone or PR_URL.findall(text)))


def moves_out(cmd: str, commit: re.Match) -> bool:
    """commit 自身の `git -C`、無ければその前の最後の cd が、この repo の外を指すか.

    ほかの git の -C と、閉じた `(...)` の中の cd は、commit に効かないので見ない。外の候補は、行き先が変数・~・
    絶対パス・.. のものだけ（相対パスは repo の中と見なす）。cmd は command_text を通したもの。
    """
    before, n = cmd[:commit.start()], 1
    while n:
        before, n = re.subn(r"\([^()]*\)", "", before)
    dirs = re.findall(r"\bcd\s+(\S+)", before) + OWN_DIR.findall(commit.group(0))
    return bool(dirs) and dirs[-1].startswith(("/", "~", "$", "..")) and PROCEDURE_DIR not in dirs[-1]


def short_skill(name: str) -> str:
    return name.rpartition(":")[2]


# 完了の印のイベント → 起動を分母にする skill（docs/event-bus.md のイベント表）
EVENT_SKILLS = {
    "review:completed": ("code-review:review", "code-review:self-review"),
    "feature:implemented": ("feature-dev:feature-dev",),
    "commit:created": ("dev-workflow:git-commit-helper", "dev-workflow:commit"),
    "failure:logged": ("failure-journal:log-failure",),
    "issue:completed": (),
}


def load_marketplace_plugins(path: Path | None = None) -> frozenset[str]:
    path = path or Path(__file__).resolve().parents[1] / "marketplace.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return frozenset(p["name"] for p in data.get("plugins", []) if isinstance(p, dict) and "name" in p)
    except (OSError, ValueError, KeyError, TypeError):
        return frozenset()


def normalize_command(s: str) -> str:
    """引用符と空白の違いを寄せる（古い transcript はシェル形式 `bash "${CLAUDE_PLUGIN_ROOT}/..."` で残っている）."""
    return " ".join(s.replace('"', "").replace("'", "").split())


def hook_commands_of(data: object) -> list[str]:
    """hooks.json の command（+ args）を正規化して並べる。形の違う要素は読み飛ばす."""
    out = []
    events = data.get("hooks") if isinstance(data, dict) else None
    for groups in (events.values() if isinstance(events, dict) else []):
        for group in groups if isinstance(groups, list) else []:
            for h in (group.get("hooks") or []) if isinstance(group, dict) else []:
                if not isinstance(h, dict) or not isinstance(h.get("command"), str):
                    continue
                args = h.get("args")
                cmd = h["command"]
                if isinstance(args, list) and all(isinstance(a, str) for a in args):
                    cmd = " ".join([cmd, *args])
                out.append(normalize_command(cmd))
    return out


def removed_hooks_files(root: Path) -> list[tuple[str, str]]:
    """git の履歴で消えた `<plugin>/hooks/hooks.json` の (plugin, 消える前の中身)。git で読めなければ空."""
    try:
        log = subprocess.run(
            ["git", "-C", str(root), "log", "--diff-filter=D", "--format=%x00%H", "--name-only", "--",
             ":(glob)*/hooks/hooks.json"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []
    out = []
    for chunk in log.stdout.split("\0")[1:] if log.returncode == 0 else []:
        sha, _, names = chunk.partition("\n")
        for name in filter(None, (n.strip() for n in names.splitlines())):
            try:
                body = subprocess.run(["git", "-C", str(root), "show", f"{sha}^:{name}"],
                                      capture_output=True, text=True, timeout=30)
            except (OSError, subprocess.SubprocessError):
                continue  # mutation-ok: git show の例外は mock しないと起こせない。外しても下の body が未定義で落ちるだけ
            if body.returncode == 0:
                out.append((name.split("/")[0], body.stdout))
    return out


def past_hooks_files(root: Path) -> list[tuple[str, str]]:
    """git の履歴にある `<plugin>/hooks/hooks.json` の全部の版の (plugin, 中身)。git で読めなければ空."""
    try:
        log = subprocess.run(
            ["git", "-C", str(root), "log", "--diff-filter=AM", "--format=%x00%H", "--name-only", "--",
             ":(glob)*/hooks/hooks.json"], capture_output=True, text=True, timeout=30)
        refs = [(name.split("/")[0], f"{sha}:{name}")
                for sha, _, names in (c.partition("\n") for c in log.stdout.split("\0")[1:])
                for name in filter(None, (n.strip() for n in names.splitlines()))]
        if log.returncode != 0 or not refs:
            return []
        cat = subprocess.run(["git", "-C", str(root), "cat-file", "--batch"], capture_output=True, timeout=30,
                             input="".join(f"{ref}\n" for _, ref in refs).encode())
    except (OSError, subprocess.SubprocessError):
        return []
    out, rest = [], cat.stdout
    for plugin, _ in refs:
        head, _, rest = rest.partition(b"\n")
        fields = head.split()
        if len(fields) != 3 or fields[1] != b"blob":
            continue
        size = int(fields[2])
        out.append((plugin, rest[:size].decode("utf-8", "replace")))
        rest = rest[size + 1:]
    return out


def shallow_warning(root: Path) -> str | None:
    """浅い clone なら WARN の文を返す."""
    try:
        res = subprocess.run(["git", "-C", str(root), "rev-parse", "--is-shallow-repository"],
                             capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if res.stdout.strip() != "true":
        return None
    return ("WARN: 浅い clone のため、消えたプラグインと、今あるプラグインの過去の版の hooks.json を git の履歴から読めません。"
            "hook の注入と失敗の持ち主は今のツリーだけで決まります（`git fetch --unshallow` の後に数え直す）")


def load_hook_commands(root: Path | None = None, removed: list[tuple[str, str]] | None = None,
                       past: list[tuple[str, str]] | None = None) -> dict[str, str]:
    """hooks.json の command（+ args）→ プラグイン名。複数のプラグインが同じ command を持つものは除く.

    hooks.json は exec 形式（command が "bash"、スクリプトは args）なので、つないでから引く。
    transcript の attachment.command はつないだ形で残る。読めないファイル・形の違う要素は読み飛ばす。
    git の履歴で消えたプラグインの hooks.json も持ち主に数える（indie-workflow / linear-workflow は issue-workflow と
    同じ inject-rules.sh などの command を持っていた。今のツリーだけで引くと、その出力が issue-workflow に入る。
    そのため issue-workflow の注入は、本文の名前でしか帰属しない）。
    今のツリーにも、消えたプラグインの最後の版にも無い command は、過去の版から引く（guardrail-protect の
    Bash の hook は 8 本から 1 本になった / #884。引かないと、変わる前の記録の持ち主が分からず前後を比べられない）。
    """
    root = root or REPO_ROOT
    owners: dict[str, set[str]] = collections.defaultdict(set)
    for path in sorted(root.glob("*/hooks/hooks.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for cmd in hook_commands_of(data):
            owners[cmd].add(path.parent.parent.name)
    for plugin, body in removed_hooks_files(root) if removed is None else removed:
        try:
            data = json.loads(body)
        except ValueError:
            continue
        for cmd in hook_commands_of(data):
            owners[cmd].add(plugin)
    former: dict[str, set[str]] = collections.defaultdict(set)
    for plugin, body in past_hooks_files(root) if past is None else past:
        try:
            data = json.loads(body)
        except ValueError:
            continue
        for cmd in hook_commands_of(data):
            if cmd not in owners:
                former[cmd].add(plugin)
    owners.update(former)
    return {cmd: next(iter(ps)) for cmd, ps in owners.items() if len(ps) == 1}


def attachment_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(x if isinstance(x, str) else str(x.get("text") or "") for x in content
                         if isinstance(x, (str, dict)))
    return ""


def injection_plugin(att: dict, text: str, commands: dict[str, str], market: frozenset[str]) -> str:
    """本文の名前（マーケットプレイスのプラグイン）を先に見て、無ければ command の持ち主を引く."""
    m = HOOK_TEXT_LABEL.search(text)
    name = next((g for g in m.groups() if g), None) if m else None
    if name in market:
        return name
    cmd = att.get("command")
    if isinstance(cmd, str) and normalize_command(cmd) in commands:
        return commands[normalize_command(cmd)]
    return UNATTRIBUTED


def command_owner(att: dict, commands: dict[str, str]) -> str:
    cmd = att.get("command")
    if not isinstance(cmd, str):
        return UNATTRIBUTED
    # ほかのプラグインの command も、引数などで CLAUDE_PROJECT_DIR を含みうる
    project = PROJECT_COMMAND.search(cmd) and "CLAUDE_PLUGIN_ROOT" not in cmd
    return commands.get(normalize_command(cmd)) or (PROJECT_HOOK if project else UNATTRIBUTED)


def unexpected_plugin(att: dict, commands: dict[str, str], market: frozenset[str]) -> str | None:
    """予期しない失敗の行を出した hook の持ち主。その行が無いか、command の hook に合う行が無ければ None.

    プラグインの hook はプラグイン名で、リポジトリの設定の hook と名前にプラグイン名の無い行は hook の名前
    （command のスクリプト名）で照らす。command から持ち主を引けなければ照らせないので、最初の行の名前を採る。
    """
    owner = command_owner(att, commands)
    scripts = {Path(w).stem for w in normalize_command(str(att.get("command"))).split()} | {UNNAMED_HOOK}
    for m in HOOK_UNEXPECTED.finditer(attachment_text(att.get("stderr"))):
        first, hook = m.group(1), (m.group(2) or "").lstrip(":")
        plugin = first if hook or first in market else None
        if owner == UNATTRIBUTED:
            return plugin or UNATTRIBUTED
        if plugin == owner or ((owner == PROJECT_HOOK or not hook) and (hook or first) in scripts):
            return owner
    return None


def not_found_plugin(stderr: str) -> str | None:
    """起動できなかった hook の stderr にあるプラグイン名。ほかのマーケットプレイスのものは `<plugin>@<marketplace>`."""
    m = PLUGIN_NOT_FOUND_NAME.search(stderr)
    if not m:
        return None
    ours = m.group(2) == OWN_MARKET or (m.group(2) == INLINE_MARKET and OWN_PLUGIN_PATH.search(stderr))
    return m.group(1) if ours else f"{m.group(1)}@{m.group(2)}"


def hook_failure(att: dict, commands: dict[str, str], market: frozenset[str]) -> tuple[str, str] | None:
    """hook の記録 1 行の失敗の（種類（HOOK_FAILURES のキー）, 持ち主）。失敗でなければ None."""
    if att.get("type") in ("hook_success", "hook_non_blocking_error"):
        owner = command_owner(att, commands)
        if owner in (GUARDS_PLUGIN, UNATTRIBUTED) and GUARD_CUT_OFF.search(attachment_text(att.get("stderr"))):
            return "cancelled_timeout", GUARDS_PLUGIN
    if att.get("type") == "hook_success":
        plugin = unexpected_plugin(att, commands, market)
        return ("unexpected", plugin) if plugin else None
    kind = failure_kind(att)
    if not kind:
        return None
    named = (not_found_plugin(attachment_text(att.get("stderr"))) if kind == "not_found"
             else unexpected_plugin(att, commands, market))
    return kind, named or command_owner(att, commands)


def failure_kind(att: dict) -> str | None:
    """hook_success 以外の記録の失敗の種類."""
    atype = str(att.get("type"))
    stderr = attachment_text(att.get("stderr"))
    if atype == "hook_cancelled":
        timed_out = att.get("timedOut")
        if not isinstance(timed_out, bool):
            return "cancelled_unknown"
        return "cancelled_timeout" if timed_out else "cancelled"
    if atype == "hook_non_blocking_error":
        if PLUGIN_NOT_FOUND in stderr:
            return "not_found"
        return "python_error" if "Traceback" in stderr else "other"
    return "other" if atype.startswith("hook_") and "error" in atype and atype != "hook_blocking_error" else None


def mentions_skill(texts: list[str], skill: str) -> bool:
    """`plugin:skill` の名前そのものか、slash 付きの `/skill`・`/plugin:skill` を語の境界つきで探す.

    短い名前だけで探すと、`start されたまま`・`git commit を直接打たない` のような地の文に当たる。
    境界が無いと `review` が `self-review` に当たる。plugin の無い名前（repo ローカルの skill）は名前で探す。
    """
    plugin, _, short = skill.rpartition(":")
    names = [re.escape(skill)] if plugin else [re.escape(short)]
    names.append("/" + re.escape(short))
    pat = re.compile(rf"(?<![A-Za-z0-9_:-])(?:{'|'.join(names)})(?![A-Za-z0-9_-])")
    return any(pat.search(t) for t in texts)


def text_of(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            b.get("text") or "" for b in content if isinstance(b, dict) and b.get("type") == "text"
        )
    return ""


def tool_result_text(block: dict) -> str:
    c = block.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(x.get("text") or "" for x in c if isinstance(x, dict))
    return ""


def asked(assistant_text: str) -> bool:
    """assistant の発話の末尾が問いで終わっているか（境界は LLM の分類で見直す前提の近似）."""
    lines = [ln.strip() for ln in assistant_text.splitlines() if ln.strip()]
    return any("？" in ln or ln.endswith("?") or ASK_TAIL.search(ln) for ln in lines[-3:])


def form_of(text: str) -> str:
    if text.startswith("<pasted_content"):
        return "pasted"
    norm = text.strip().lower().replace("ｙ", "y").rstrip("。.!！?？ ")
    # 語の一覧を番号選びより先に見る（CONTINUE_WORDS の「y」は CHOICE の英字 1 文字にも合う）
    if norm in CONTINUE_WORDS:
        return "continue"
    if norm in POLL_WORDS:
        return "poll"
    words = [w for w in re.split(r"[\s、,→]+", norm) if w]
    if words and all(w in ROUTINE_WORDS for w in words):
        return "routine"
    if norm not in NEGATIVE_LETTERS and CHOICE.match(norm):
        return "choice"
    return "text"


def button_index(text: str, wrap: dict | None) -> int | None:
    if not wrap:
        return None
    for i, a in enumerate(wrap.get("actions") or []):
        if not isinstance(a, dict):
            continue
        for key in ("label", "message"):
            v = a.get(key)
            if isinstance(v, str) and v.strip() and text == v.strip():
                return i
    return None


def classify_answer(question: dict, answer: object) -> tuple[str, bool]:
    """(sub, 推奨が明示されていたか) を返す."""
    labels = [o.get("label") or "" for o in question.get("options") or [] if isinstance(o, dict)]
    marked = [i for i, label in enumerate(labels) if RECOMMENDED.search(label)]
    rec = marked[0] if marked else 0
    if answer is None or answer == "" or answer == []:
        return "unanswered", bool(marked)
    if isinstance(answer, list):
        if answer and all(a in labels for a in answer):
            return "multi", bool(marked)
        return "free-text", bool(marked)
    if answer in labels:
        return ("recommended" if labels.index(answer) == rec else "alternative"), bool(marked)
    parts = [p.strip() for p in str(answer).split(",")]
    if question.get("multiSelect") and parts and all(p in labels for p in parts):
        return "multi", bool(marked)
    return "free-text", bool(marked)


def labelable(e: dict) -> bool:
    """分類の対象は本文を持つ人の発話と、AskUserQuestion の自由記述（同じ ts の他の介入に分類を波及させない）."""
    return (e["kind"] == "prompt" and e["sub"] in LABELABLE_SUBS) or (e["kind"] == "question" and e["sub"] == "free-text")


def label_key(e: dict) -> tuple:
    return (e["session"], e["ts"], e.get("qi"))


def hook_plugin(text: str) -> str:
    m = HOOK_SOURCE.search(text) or HOOK_PATH.search(text) or HOOK_LABEL.search(text)
    return m.group(1) if m else "(non-plugin)"


class Scanner:
    def __init__(self, since: str | None, until: str | None, hook_commands: dict[str, str] | None = None,
                 market: frozenset[str] = frozenset()):
        self.since = since
        self.until = until
        self.hook_commands = hook_commands or {}
        self.market = market
        self.removed_plugins: frozenset[str] = frozenset()
        self.skill_routes: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        self.phase_reads: collections.Counter = collections.Counter()
        self.hook_injections: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        # (種類, plugin, hookEvent) → 件数
        self.hook_failures: collections.Counter = collections.Counter()
        self.event_counts: collections.Counter | None = None
        self.unreadable_event_lines = 0
        self.seen_event_lines: set[str] = set()
        self.procedures: dict[str, collections.Counter] = {k: collections.Counter() for k in PROCEDURES}
        # 数えた呼び出しの（行の uuid, tool_use の id）。resume で写された行を二重に数えない
        self.settled: set[tuple] = set()
        # 期間内に作った PR の URL → 最後に成功した auto-merge の設定（時刻, 有効か）
        self.pr_merge: dict[str, tuple[str, bool]] = {}
        self.events: list[dict] = []
        self.sessions: dict[str, dict] = {}
        self.activations: collections.Counter = collections.Counter()
        self.tool_calls = 0
        self.bad_lines = 0
        self.first_ts: str | None = None
        self.last_ts: str | None = None
        self.labels: dict[tuple, dict] | None = None
        self.unmatched_labels = 0
        self.duplicate_labels = 0
        self.seen_uuids: set[str] = set()

    def load_labels(self, path: Path) -> None:
        """events に無いキーを指す行は unmatched に数える（events を作り直した後の古い分類など）.

        行が object でないときは ValueError（main が exit 2 にする）。
        """
        keys = {label_key(e) for e in self.events if labelable(e)}
        self.labels = {}
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"{n} 行目が object ではない")
            qi = row.get("qi")
            if not (isinstance(row.get("session"), str) and isinstance(row.get("ts"), str)
                    and (qi is None or (isinstance(qi, int) and not isinstance(qi, bool)))):
                self.unmatched_labels += 1
                continue
            key = (row["session"], row["ts"], qi)
            if key not in keys:
                self.unmatched_labels += 1
            elif key in self.labels:
                self.duplicate_labels += 1
            else:
                self.labels[key] = row

    def load_events(self, path: Path) -> None:
        """期間に入る行をイベント名ごとに数える。payload は読まない。ファイルが無ければ OSError（main が exit 2 にする）.

        JSON でない・object でない・event が文字列でない行は読めない行に数える。ts の無い行は期間の外として除く。
        worktree の events.jsonl はメインのファイルの写しから始まるので、前に読んだファイルにあった行は数えない。
        同じファイルの中の同じ行は数える（ts は秒単位なので、同じ秒の同じイベントが本当に 2 回出ることがある）。
        """
        if self.event_counts is None:
            self.event_counts = collections.Counter()
        lines: set[str] = set()
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line or line in self.seen_event_lines:
                    continue
                lines.add(line)
                try:
                    row = json.loads(line)
                except ValueError:
                    self.unreadable_event_lines += 1
                    continue
                if not isinstance(row, dict) or not isinstance(row.get("event"), str):
                    self.unreadable_event_lines += 1
                    continue
                ts = row.get("ts")
                if isinstance(ts, str) and self.in_window(ts):
                    plugin = row.get("plugin")
                    self.event_counts[(row["event"], plugin.partition(":")[0] if isinstance(plugin, str) else "")] += 1
        self.seen_event_lines |= lines

    def in_window(self, ts: str) -> bool:
        if not ts:
            return False
        if self.since and ts < self.since:
            return False
        if self.until and ts >= self.until:
            return False
        return True

    def judge_procedures(self, st: dict, name: str, inp: dict, tid: object, ts: str, uid: object) -> None:
        """CLAUDE.md の手順 3 本（PROCEDURES）を tool 呼び出しから判定して控える。数えるのは結果を見る settle_procedures.

        結果を待たないのは、守ったかが呼び出しの時点の状態（helper を起動済みか）で決まるため。
        """
        found: list[tuple[str, bool]] = []
        prs, merge = 0, None
        if name == "Bash":
            cmd = command_text(inp["command"]) if isinstance(inp.get("command"), str) else ""
            for commit, _ in commands(GIT_COMMIT, cmd):
                if not THROWAWAY_REPO.search(cmd) and not moves_out(cmd, commit):
                    found.append(("commit_via_helper", st["helper"]))
            for _, args in commands(ISSUE_VIEW, cmd):
                js = re.search(r"--json[=\s]+(\S+)", args)
                # state・title だけを引く view は、本文を読む手順の対象外
                if not js or "body" in js.group(1):
                    found.append(("issue_view_json", bool(js)))
            creates = commands(PR_CREATE, cmd)
            prs = math.inf if any(in_loop(cmd, m) for m, _ in creates) else len(creates)
        elif name.endswith("create_pull_request"):
            prs = 1
        elif name.endswith("set_auto_merge"):
            merge = (pr_urls(str(inp.get("url"))), (ts, inp.get("enabled") is True))
        if found or prs or merge:
            # 写された行かは uuid で見ない（実行中に写すと、元には結果の行が無く、写した先では呼び出しの行が既出になる）
            key = (uid, tid) if isinstance(uid, str) else None
            st["pending"][tid] = (self.in_window(ts), key, found, prs, merge)

    def settle_procedures(self, st: dict, block: dict) -> None:
        """控えた呼び出しを、成功した結果が来たときに数える（数え方は PROCEDURES の上のコメント）."""
        win, uid_tid, found, prs, merge = st["pending"].pop(block.get("tool_use_id"), (False, None, [], 0, None))
        if block.get("is_error"):
            return
        if win and uid_tid not in self.settled:
            if uid_tid:
                self.settled.add(uid_tid)
            for key, met in found:
                self.procedures[key]["total"] += 1
                self.procedures[key]["met"] += met
        if prs:
            urls = pr_urls(tool_result_text(block))
            for url in urls if len(urls) <= prs else []:
                st["prs"].add(url)
                if win:
                    self.pr_merge.setdefault(url, ("", False))
        if merge:
            urls, setting = merge
            for url in urls:
                # ファイルは時刻の順に読まないので、resume で写した古い設定で新しい設定を上書きしない
                if url in st["prs"] and url in self.pr_merge and setting[0] >= self.pr_merge[url][0]:
                    self.pr_merge[url] = setting

    def scan(self, path: Path) -> None:
        sid = path.stem
        project = path.parent.name
        procedure_scope = bool(PROCEDURE_PROJECT.search(project))
        # chain: 前の起動の後に人の発話を挟んでいない / slash: このターンを始めた slash command の名前（本文が同じ
        # 名前の Skill tool を 1 回呼んだら消す）/ resumed: resume の発話があった（none の判定で人の起点に数える）/
        # hook_text: このターンに届いた注入の本文（SessionStart を除く）/ hook_since_asst: 直前の assistant 行より後に
        # 届いた UserPromptSubmit の注入（次のターンへ持ち越す）
        # helper / prs: 手順の達成率（PROCEDURES）の判定に使う、このセッションの状態（prs は作った PR の URL、
        # pending は結果を待っている呼び出し）
        st = {"human": 0, "skill": None, "skill_turn": 0, "last_asst": "", "wrap": None, "tools": {}, "slash": None, "resumed": False,
              "helper": False, "prs": set(), "pending": {},
              "chain": False, "hook_text": [], "hook_since_asst": []}
        session = {"project": project, "in_window": False, "human": 0}

        def emit(ts: str, kind: str, sub: str, **extra: object) -> None:
            skill = st["skill"]
            if not skill or st["human"] - st["skill_turn"] >= SKILL_WINDOW:
                skill = NO_SKILL
            self.events.append(
                {"session": sid, "project": project, "ts": ts, "kind": kind, "sub": sub, "skill": skill, **extra}
            )

        try:
            fh = open(path, encoding="utf-8", errors="replace")
        except OSError:
            return
        with fh:
            for line in fh:
                try:
                    o = json.loads(line)
                except ValueError:
                    self.bad_lines += 1
                    continue
                if not isinstance(o, dict) or o.get("isSidechain"):
                    continue
                ts = o.get("timestamp") or ""
                win = self.in_window(ts)
                uid = o.get("uuid")
                if isinstance(uid, str):
                    # 複製された履歴は状態（発話の順番・直前の問い）だけ進め、数えない
                    if uid in self.seen_uuids:
                        win = False
                    self.seen_uuids.add(uid)
                if win:
                    session["in_window"] = True
                    self.first_ts = min(self.first_ts or ts, ts)
                    self.last_ts = max(self.last_ts or ts, ts)
                msg = o.get("message") if isinstance(o.get("message"), dict) else {}
                content = msg.get("content")
                kind = o.get("type")

                if kind == "attachment":
                    att = o.get("attachment")
                    if isinstance(att, dict):
                        atype = att.get("type")
                        body = attachment_text(att.get("content"))
                        event = att.get("hookEvent") or "(unknown)"
                        failure = hook_failure(att, self.hook_commands, self.market) if win else None
                        if failure:
                            self.hook_failures[(*failure, event)] += 1
                        if body.strip() and (atype == "hook_additional_context"
                                             or (atype == "hook_success" and event in CONTEXT_STDOUT_EVENTS)):
                            # SessionStart の注入はいつも多くの skill 名を含むので、経路の判定に使わない。
                            # 次のターンへ持ち越すのは、人の発話の行より前に記録される UserPromptSubmit だけ
                            # （Stop の注入は直前の assistant 行の後に記録されるが、前のターンのもの）
                            if event != "SessionStart":
                                st["hook_text"].append(body)
                            if event == "UserPromptSubmit":
                                st["hook_since_asst"].append(body)
                            if win:
                                # 1 つの attachment に複数のプラグインの注入が並ぶことがあるので、要素ごとに引く
                                content = att.get("content")
                                parts = [t for t in (attachment_text([x]) for x in content) if t.strip()] \
                                    if isinstance(content, list) else []
                                parts = parts or [body]
                                for part in parts:
                                    plugin = injection_plugin(att, part, self.hook_commands, self.market)
                                    self.hook_injections[plugin][event] += 1
                    continue
                if kind == "assistant":
                    st["hook_since_asst"] = []
                    for b in content if isinstance(content, list) else []:
                        if not isinstance(b, dict):
                            continue
                        if b.get("type") == "text" and (b.get("text") or "").strip():
                            st["last_asst"] = b["text"]
                        elif b.get("type") == "tool_use":
                            name = b.get("name") or ""
                            inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                            st["tools"][b.get("id")] = name
                            if win:
                                self.tool_calls += 1
                            if name == "Skill" and inp.get("skill"):
                                s = inp["skill"]
                                if str(s) in COMMIT_SKILLS:
                                    st["helper"] = True
                                if st["chain"] and st["slash"] and short_skill(st["slash"]) == short_skill(str(s)):
                                    # slash command の本文が同じ名前の Skill tool を呼んだもの。1 回の起動を 2 回数えない
                                    st["slash"] = None
                                    continue
                                if st["human"] == 0 and not st["resumed"]:
                                    route = "none"
                                elif st["chain"]:
                                    route = "skill"
                                elif mentions_skill(st["hook_text"], str(s)):
                                    route = "hook"
                                else:
                                    route = "prompt"
                                st["skill"], st["skill_turn"], st["chain"] = s, st["human"], True
                                if win:
                                    self.activations[s] += 1
                                    self.skill_routes[s][route] += 1
                            elif name == "Read":
                                fp = inp.get("file_path")
                                m = PHASE_READ.search(fp) if isinstance(fp, str) else None
                                if m and win:
                                    self.phase_reads[m.group(1)] += 1
                            elif name.endswith("wrap_up"):
                                st["wrap"] = inp if inp.get("ask") else None
                            if procedure_scope:
                                self.judge_procedures(st, name, inp, b.get("id"), ts, uid)
                    continue  # mutation-ok: 外しても直後の kind != "user" の continue で同じく読み飛ばす
                if kind != "user":
                    continue

                if isinstance(content, list):
                    for b in content:
                        if not isinstance(b, dict) or b.get("type") != "tool_result":
                            continue
                        self.settle_procedures(st, b)
                        txt = tool_result_text(b)
                        if txt.startswith(REJECTED) and win:
                            emit(ts, "reject", st["tools"].get(b.get("tool_use_id"), "(unknown)"))
                        elif txt.startswith("PreToolUse:") and "hook error" in txt[:200] and win:
                            emit(ts, "hook-block", hook_plugin(txt))
                result = o.get("toolUseResult")
                if isinstance(result, dict) and "questions" in result and "answers" in result and win:
                    answers = result.get("answers") if isinstance(result.get("answers"), dict) else {}
                    for qi, q in enumerate(result.get("questions") or []):
                        if not isinstance(q, dict):
                            continue
                        answer = answers.get(q.get("question"))
                        sub, marked = classify_answer(q, answer)
                        emit(ts, "question", sub, qi=qi, header=q.get("header") or "", question=q.get("question") or "",
                             answer=answer, options=len(q.get("options") or []), recommended_marked=marked)

                raw = text_of(content).lstrip()
                if raw.startswith(INTERRUPTED):
                    if win:
                        emit(ts, "interrupt", "tool-use" if "for tool use" in raw[:60] else "turn")
                    continue
                origin = o.get("origin")
                if o.get("isMeta") or not (isinstance(origin, dict) and origin.get("kind") == "human"):
                    continue
                text = REMINDER.sub("", text_of(content)).strip()
                if not text:
                    continue

                cmd = COMMAND_NAME.search(text) if text.startswith("<command-") else None
                launched = False
                if cmd:
                    sub = "slash"
                    name = cmd.group(1)
                    if name not in BUILTIN_COMMANDS:
                        # Skill tool は起動を促した発話を数えた後に立つので、slash も起動の発話の次から 5 回を数える
                        st["skill"], st["skill_turn"] = name, st["human"] + 1
                        launched = True
                        st["slash"] = name
                        if name in COMMIT_SKILLS:
                            st["helper"] = True
                        if win:
                            self.activations[name] += 1
                            self.skill_routes[name]["slash"] += 1
                elif text.startswith("<bash-input>"):
                    sub = "bash"
                elif text.startswith(RESUME_PREFIXES):
                    sub = "resume"
                elif text.startswith(CARD_PREFIX):
                    sub = "card"
                else:
                    idx = button_index(text, st["wrap"])
                    if idx is not None:
                        sub = "button-primary" if idx == 0 else "button-alt"
                    elif st["wrap"] or asked(st["last_asst"]):
                        sub = "reply"
                    elif st["human"] == 0:
                        sub = "start"
                    else:
                        sub = "free"
                if win:
                    extra: dict = {}
                    if sub in ("free", "reply", "button-primary", "button-alt", "start"):
                        extra = {"form": form_of(text), "text": text, "context": st["last_asst"][-CONTEXT_CHARS:]}
                    emit(ts, "prompt", sub, **extra)
                    if sub != "resume":
                        session["human"] += 1
                if sub == "resume":
                    st["resumed"] = True
                else:
                    st["human"] += 1
                    # slash の起動の後に人の発話を挟まない Skill tool は、slash の本文が起こした連鎖
                    st["chain"] = launched
                    if not launched:
                        st["slash"] = None
                    st["hook_text"] = list(st["hook_since_asst"])
                    # assistant 行を挟まず発話が続いても、注入を 2 ターン先へ持ち越さない
                    st["hook_since_asst"] = []
                st["wrap"] = None
                st["last_asst"] = ""
        if session["in_window"]:
            self.sessions[f"{project}/{sid}"] = session  # 同じ sid のファイルが別 project dir にもあることがある


def public_skill(name: str, market: frozenset[str], names: bool) -> str:
    if names or name in (NO_SKILL, OTHER_SKILL):
        return name
    plugin, sep, _ = name.partition(":")
    return name if sep and plugin in market else OTHER_SKILL


def public_plugin(name: str, market: frozenset[str], names: bool, removed: frozenset[str] = frozenset()) -> str:
    """(unattributed)（帰属できなかった件数を見えるようにする）と (project)（リポジトリの設定の hook）は伏せない。(non-plugin) は市場外として伏せる.

    git の履歴で消えたこの repo のプラグインは公開の名前なので伏せない（市場外の (other) と混ぜない）。
    """
    return name if names or name in market or name in removed or name in (UNATTRIBUTED, PROJECT_HOOK) else "(other)"


def public_tool(name: str, names: bool) -> str:
    if names or not name.startswith("mcp__"):
        return name
    return "mcp__(server)__" + name.rsplit("__", 1)[-1]


def summarize(sc: Scanner, market: frozenset[str], names: bool, args: argparse.Namespace) -> dict:
    by_kind: collections.Counter = collections.Counter()
    by_skill: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    headers: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    projects_raw: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    forms: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    skill_forms: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for e in sc.events:
        sub = e["sub"]
        if e["kind"] == "reject":
            sub = public_tool(sub, names)
        elif e["kind"] == "hook-block":
            sub = public_plugin(sub, market, names, sc.removed_plugins)
        key = f'{e["kind"]}:{sub}'
        by_kind[key] += 1
        by_skill[public_skill(e["skill"], market, names)][key] += 1
        projects_raw[e["project"]][key] += 1
        if e["kind"] == "question":
            headers[e["header"] or "(no-header)"][sub] += 1
        if "form" in e:
            forms[sub][e["form"]] += 1
            skill_forms[public_skill(e["skill"], market, names)][e["form"]] += 1
    order = sorted(projects_raw, key=lambda p: -sum(projects_raw[p].values()))
    projects = {
        (p if names else f"P{i + 1}"): dict(projects_raw[p]) for i, p in enumerate(order)
    }
    activations: collections.Counter = collections.Counter()
    for k, v in sc.activations.items():
        activations[public_skill(k, market, names)] += v
    routes: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for k, c in sc.skill_routes.items():
        routes[public_skill(k, market, names)].update(c)
    injections: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for k, c in sc.hook_injections.items():
        injections[public_plugin(k, market, names, sc.removed_plugins)].update(c)
    # 0 件の種類も空で残す（数えていない古い summary.json にはキーごと無い）
    failures: dict[str, dict[str, collections.Counter]] = {k: {} for k in HOOK_FAILURES}
    for (k, p, event), n in sc.hook_failures.items():
        failures[k].setdefault(public_plugin(p, market, names, sc.removed_plugins), collections.Counter())[event] += n
    phases = {p: sc.phase_reads.get(p, 0) for p in FEATURE_DEV_PHASES}
    phases.update({p: n for p, n in sc.phase_reads.items() if p not in phases})
    with_human = sum(1 for s in sc.sessions.values() if s["human"])
    out = {
        "schema": 1,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "window": {"since": args.since, "until": args.until, "first_ts": sc.first_ts, "last_ts": sc.last_ts},
        "anonymized": not names,
        "sessions": {"total": len(sc.sessions), "with_human": with_human,
                     "without_human": len(sc.sessions) - with_human},
        "human_prompts": sum(v for k, v in by_kind.items() if k.startswith("prompt:") and k != "prompt:resume"),
        "tool_calls": sc.tool_calls,
        "unreadable_lines": sc.bad_lines,
        "by_kind": dict(by_kind.most_common()),
        "skill_activations": dict(activations.most_common()),
        "by_skill": {s: dict(c.most_common()) for s, c in sorted(by_skill.items(), key=lambda x: -sum(x[1].values()))},
        "prompt_forms": {k: dict(c.most_common()) for k, c in forms.items()},
        "skill_prompt_forms": {k: dict(c.most_common()) for k, c in skill_forms.items()},
        "projects": projects,
        "skill_routes": {s: dict(c.most_common()) for s, c in sorted(routes.items(), key=lambda x: -sum(x[1].values()))},
        "phase_reads": phases,
        "hook_injections": {p: dict(c.most_common())
                            for p, c in sorted(injections.items(), key=lambda x: -sum(x[1].values()))},
        "hook_failures": {k: by_total(c) for k, c in failures.items()},
        "procedures": {**{k: {"met": sc.procedures[k]["met"], "total": sc.procedures[k]["total"]} for k in PROCEDURES},
                       "pr_auto_merge": {"met": sum(on for _, on in sc.pr_merge.values()), "total": len(sc.pr_merge)}},
        "procedures_version": PROCEDURES_VERSION,
    }
    if sc.event_counts is not None:
        events: collections.Counter = collections.Counter()
        for (e, p), n in sc.event_counts.items():
            events[e if names or p in market or p in sc.removed_plugins else "(other)"] += n
        out["events"] = dict(events.most_common())
        out["unreadable_event_lines"] = sc.unreadable_event_lines
    if sc.labels is not None:
        labels: collections.Counter = collections.Counter()
        by_skill_label: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        targets: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        for e in sc.events:
            lab = sc.labels.get(label_key(e)) if labelable(e) else None
            if not lab:
                continue
            label = lab.get("label") if lab.get("label") in LABELS else OUT_OF_VOCAB
            labels[label] += 1
            by_skill_label[public_skill(e["skill"], market, names)][label] += 1
            target = lab.get("target")
            if target:
                targets[label][target if target in TARGETS else OUT_OF_VOCAB] += 1
            elif label in NEEDS_TARGET:
                targets[label][NO_TARGET] += 1
        out["labels"] = dict(labels.most_common())
        out["labels_by_skill"] = {k: dict(c.most_common()) for k, c in by_skill_label.items()}
        out["label_targets"] = {k: dict(c.most_common()) for k, c in targets.items()}
        out["unmatched_labels"] = sc.unmatched_labels
        out["duplicate_labels"] = sc.duplicate_labels
    if names:
        out["question_headers"] = {
            h: dict(c.most_common()) for h, c in sorted(headers.items(), key=lambda x: -sum(x[1].values()))
        }
    return out


def table(rows: list[list[object]], head: list[str]) -> list[str]:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return lines


INTERVENTION_KEYS = [
    "prompt:free", "prompt:reply", "prompt:button-primary", "prompt:button-alt",
    "question:recommended", "question:alternative", "question:multi", "question:free-text",
    "interrupt:turn", "interrupt:tool-use",
]


def render_md(s: dict) -> str:
    w = s["window"]
    lines = [
        "# 人の介入点の計測",
        "",
        f'- 期間: {w["first_ts"]} 〜 {w["last_ts"]}（指定 since={w["since"]} until={w["until"]}）',
        f'- セッション {s["sessions"]["total"]}（人の発話あり {s["sessions"]["with_human"]}）'
        f' / 人の発話 {s["human_prompts"]} / tool 呼び出し {s["tool_calls"]}',
        f'- 伏せ字: {"あり（--names で解除）" if s["anonymized"] else "なし（共有しない）"}',
        "",
        "## 種別ごとの件数",
        "",
    ]
    lines += table([[k, v] for k, v in s["by_kind"].items()], ["kind:sub", "件数"])
    form_keys = ["continue", "routine", "choice", "poll", "pasted", "text"]
    lines += ["", "## 人の発話の形（sub × form）", "",
              "continue・routine は、人が止まった工程を押し進めているだけの発話。", ""]
    lines += table([[k] + [c.get(f, 0) for f in form_keys] for k, c in s["prompt_forms"].items()], ["sub"] + form_keys)
    lines += ["", "## スキルごとの介入", "",
              "列は主な介入の種別。起動はスキルの起動回数（Skill tool と slash command）。"
              "continue / routine は free・reply・ボタンを合わせた発話の形の件数。", ""]
    head = (["スキル", "起動"] + [k.split(":", 1)[1] for k in INTERVENTION_KEYS]
            + ["continue", "routine", "reject", "hook-block"])
    rows = []
    for skill, c in s["by_skill"].items():
        rej = sum(v for k, v in c.items() if k.startswith("reject:"))
        hook = sum(v for k, v in c.items() if k.startswith("hook-block:"))
        fm = s["skill_prompt_forms"].get(skill, {})
        rows.append([skill, s["skill_activations"].get(skill, "-")] + [c.get(k, 0) for k in INTERVENTION_KEYS]
                    + [fm.get("continue", 0), fm.get("routine", 0), rej, hook])
    lines += table(rows, head)
    lines += render_usage(s)
    if "question_headers" in s:
        lines += ["", "## AskUserQuestion の見出しごと（推奨を選んだ割合が高いものは自動化の候補）", ""]
        hrows = []
        for h, c in s["question_headers"].items():
            total = sum(c.values())
            rec = c.get("recommended", 0)
            hrows.append([h, total, rec, f"{rec / total:.0%}" if total else "-",
                          c.get("alternative", 0), c.get("free-text", 0), c.get("multi", 0)])
        lines += table(hrows, ["見出し", "回数", "推奨", "推奨率", "別の選択肢", "自由記述", "複数選択"])
    if "labels" in s:
        lines += ["", "## 発話の分類（LLM が付けたラベル）", "",
                  f'突き合わなかった分類の行: {s.get("unmatched_labels", 0)}'
                  f' / 同じキーの 2 行目以降: {s.get("duplicate_labels", 0)}', ""]
        lines += table([[k, v] for k, v in s["labels"].items()], ["ラベル", "件数"])
        tkeys = list(TARGETS) + [NO_TARGET, OUT_OF_VOCAB]
        lines += ["", "移し先（修正・差し戻し・方針の指定に付ける）", ""]
        lines += table([[k] + [c.get(t, 0) for t in tkeys] for k, c in s.get("label_targets", {}).items()],
                       ["ラベル"] + tkeys)
        lkeys = list(LABELS) + [OUT_OF_VOCAB]
        lines += ["", "スキルごと", ""]
        lines += table([[k] + [c.get(x, 0) for x in lkeys] for k, c in s.get("labels_by_skill", {}).items()],
                       ["スキル"] + lkeys)
    lines += ["", "## プロジェクトごと", ""]
    prow = [[p, sum(c.values()), c.get("prompt:free", 0), sum(v for k, v in c.items() if k.startswith("question:"))]
            for p, c in s["projects"].items()]
    lines += table(prow, ["プロジェクト", "全件", "free", "question"])
    return "\n".join(lines) + "\n"


def render_usage(s: dict) -> list[str]:
    """実利用の節。キーの無い古い版の summary.json だけを merge したときは、その節を出さない."""
    lines: list[str] = []
    if "skill_routes" in s:
        lines += ["", "## スキルの起動経路", "",
                  "slash: slash command / prompt: 人の発話を受けた Skill tool / skill: 前の起動から人の発話を挟まない Skill tool /"
                  " hook: そのターンの注入（SessionStart を除く）が `plugin:skill` か `/skill` を含む / none: 人の発話も resume もまだ無いセッション（eval・別セッションからの起動）", ""]
        lines += table([[k] + [c.get(r, 0) for r in ROUTES] + [sum(c.values())] for k, c in s["skill_routes"].items()],
                       ["スキル", *ROUTES, "合計"])
    if "phase_reads" in s:
        reads = s["phase_reads"]
        order = list(FEATURE_DEV_PHASES) + [p for p in reads if p not in FEATURE_DEV_PHASES]
        lines += ["", "## feature-dev の phase の Read", "",
                  "phase に入るときに読む `references/phase-<番号>.md` の Read の回数。", ""]
        lines += table([[p, "追加" if p in FORKED_PHASES else "", reads.get(p, 0)] for p in order],
                       ["phase", "フォーク後に追加", "Read"])
    if "hook_injections" in s:
        inj = s["hook_injections"]
        events = sorted({e for c in inj.values() for e in c})
        lines += ["", "## hook の注入（プラグイン × hookEvent）", "",
                  f'帰属不明: {sum(inj.get(UNATTRIBUTED, {}).values())} 件', ""]
        lines += table([[p] + [c.get(e, 0) for e in events] + [sum(c.values())] for p, c in inj.items()],
                       ["プラグイン", *events, "合計"])
    if "hook_failures" in s:
        fails = s["hook_failures"]
        # --merge で新しい版の集計から来た、この版が知らない種類も出す
        labels = {**HOOK_FAILURES, **{k: k for k in fails if k not in HOOK_FAILURES}}
        events = sorted({e for ps in fails.values() for c in ps.values() for e in c})
        lines += ["", "## hook の失敗（種類 × プラグイン × hookEvent）", "",
                  "作業を止めなかった失敗。(project) はリポジトリの設定の hook、(unattributed) は持ち主を引けなかったもの。"
                  "subagent の会話は数えない。", ""]
        lines += table([[label, sum(sum(c.values()) for c in fails.get(k, {}).values())]
                        for k, label in labels.items()], ["種類", "件数"])
        rows = [[label, p] + [c.get(e, 0) for e in events] + [sum(c.values())]
                for k, label in labels.items() for p, c in fails.get(k, {}).items()]
        if rows:
            lines += ["", *table(rows, ["種類", "プラグイン", *events, "合計"])]
    if "events" in s:
        acts = s.get("skill_activations", {})
        lines += ["", "## Event Bus のイベントと完了率", "",
                  f'読めない行: {s.get("unreadable_event_lines", 0)}。割合は件数 ÷ 対応する skill の起動の合計。'
                  "commit:created は git-commit-helper を通らないコミットでも出るので、100% を超えうる。", ""]
        rows = []
        for e, n in s["events"].items():
            skills = EVENT_SKILLS.get(e, ())
            base = sum(acts.get(k, 0) for k in skills)
            rows.append([e, n, base if skills else "-", f"{n / base:.0%}" if base else "-"])
        lines += table(rows, ["イベント", "件数", "起動", "割合"])
    if "procedures" in s:
        lines += ["", "## CLAUDE.md の手順の達成率", "",
                  "この repo（claude-plugins）の checkout と worktree のセッションだけ。判定は冒頭 docstring の procedures。",
                  ""]
        lines += table([[k, c.get("met", 0), c.get("total", 0),
                         f'{c.get("met", 0) / c["total"]:.0%}' if c.get("total") else "-"]
                        for k, c in s["procedures"].items()], ["手順", "守った", "対象", "割合"])
    return lines


COUNTER_KEYS = ("by_kind", "skill_activations", "by_skill", "prompt_forms", "skill_prompt_forms", "question_headers",
                "labels", "labels_by_skill", "label_targets", "skill_routes", "phase_reads", "hook_injections", "hook_failures",
                "events", "procedures")
OPTIONAL_KEYS = ("question_headers", "labels", "labels_by_skill", "label_targets",
                 "skill_routes", "phase_reads", "hook_injections", "hook_failures", "events", "procedures")
# 版の古い summary.json には無いキー（merge で一部のマシンの値だけになる）
USAGE_KEYS = ("skill_routes", "phase_reads", "hook_injections", "procedures")
SCALAR_KEYS = ("human_prompts", "tool_calls", "unreadable_lines", "unmatched_labels", "duplicate_labels",
               "unreadable_event_lines")


def add_counts(dst: dict, src: dict) -> None:
    for k, v in src.items():
        if isinstance(v, dict):
            add_counts(dst.setdefault(k, {}), v)
        else:
            dst[k] = dst.get(k, 0) + v


def by_total(d: dict) -> dict:
    def total(v: object) -> int:
        return sum(total(x) for x in v.values()) if isinstance(v, dict) else int(v)
    return {k: (by_total(v) if isinstance(v, dict) else v) for k, v in sorted(d.items(), key=lambda x: -total(x[1]))}


def procedures_version(summary: dict) -> int | None:
    return summary.get("procedures_version", 1)


def merge_warnings(parts: list[dict]) -> list[str]:
    warn = []
    for key in ("since", "until"):
        vals = {(p.get("window") or {}).get(key) for p in parts}
        if len(vals) > 1:
            warn.append(f"{key} が揃っていない: {sorted(map(str, vals))}（期間の違う集計を足している）")
    plain = [str(i) for i, p in enumerate(parts, 1) if not p.get("anonymized")]
    if plain:
        warn.append(f"伏せ字なしの summary が混ざっている（{', '.join(plain)} 番目）。合算の結果も共有しない")
    # どの summary にも無い欄は合算にも出ないので、一部のマシンだけの値にならない
    counted = [k for k in USAGE_KEYS if any(k in p for p in parts)]
    lacking = [(i, [k for k in counted if k not in p]) for i, p in enumerate(parts, 1)]
    named = [f"{i} 番目の summary に {' / '.join(keys)}" for i, keys in lacking if keys]
    if named:
        warn.append(f"{'、'.join(named)} が無い（古い版の集計。これらの合算は一部のマシンだけの値）")
    # ほかの実利用の欄より後に足したので、これだけが無い summary がある
    no_failures = [str(i) for i, p in enumerate(parts, 1) if "hook_failures" not in p]
    if no_failures and len(no_failures) < len(parts):
        warn.append(f"{', '.join(no_failures)} 番目の summary に hook_failures が無い（hook の失敗を数えていない古い版の集計。"
                    "0 件ではない。合算した失敗の件数は一部のマシンだけの値）")
    versions = {procedures_version(p) for p in parts if "procedures" in p}
    if len(versions) > 1 or None in versions:
        warn.append(f"手順の達成率の数え方の版が揃っていない: {sorted(map(str, versions))}（合算した達成率は使えない。"
                    "同じ版のスクリプトで数え直す）")
    no_events = [str(i) for i, p in enumerate(parts, 1) if "events" not in p]
    if no_events and len(no_events) < len(parts):
        warn.append(f"{', '.join(no_events)} 番目の summary に events が無い（--events なしの集計）。"
                    "完了率の分子は一部のマシンだけ、分母は全マシンの起動なので、割合が低く出る")
    return warn


def common_window_value(parts: list[dict], key: str) -> str | None:
    vals = {(p.get("window") or {}).get(key) for p in parts}
    return vals.pop() if len(vals) == 1 else None


def merge_summaries(parts: list[dict]) -> dict:
    """マシンごとの summary.json を足し合わせる。プロジェクトは M<n>- を前に付けて分けたまま残す.

    since / until は全 part で同じときだけ残す（違えば None。merge_warnings が警告する）。
    """
    out: dict = {"schema": 1, "merged_from": len(parts),
                 "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "window": {"since": common_window_value(parts, "since"), "until": common_window_value(parts, "until"),
                            "first_ts": None, "last_ts": None},
                 "anonymized": all(p.get("anonymized") for p in parts),
                 "sessions": {}, "projects": {}}
    versions = {procedures_version(p) for p in parts if "procedures" in p}
    if versions:
        out["procedures_version"] = versions.pop() if len(versions) == 1 else None
    for k in COUNTER_KEYS:
        if k not in OPTIONAL_KEYS or any(k in p for p in parts):
            out[k] = {}
    for k in SCALAR_KEYS:
        out[k] = 0
    for i, p in enumerate(parts, 1):
        w = p.get("window") or {}
        for key, pick in (("first_ts", min), ("last_ts", max)):
            vals = [v for v in (out["window"][key], w.get(key)) if v]
            out["window"][key] = pick(vals) if vals else None
        add_counts(out["sessions"], p.get("sessions") or {})
        for k in COUNTER_KEYS:
            if k in p:
                add_counts(out[k], p[k])
        for k in SCALAR_KEYS:
            out[k] += p.get(k) or 0
        for name, c in (p.get("projects") or {}).items():
            out["projects"][f"M{i}-{name}"] = c
    for k in COUNTER_KEYS:
        if k in out:
            out[k] = by_total(out[k])
    return out


def inside_git_worktree(path: Path) -> bool:
    p = path.expanduser().resolve()
    return any((d / ".git").exists() for d in (p, *p.parents))


def write_summary(out: Path, summary: dict) -> str:
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md = render_md(summary)
    (out / "summary.md").write_text(md, encoding="utf-8")
    return md


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="transcript から人の介入点を数える")
    ap.add_argument("--merge", nargs="+", metavar="SUMMARY_JSON",
                    help="transcript を読まず、マシンごとの summary.json を足し合わせて --out に書く")
    ap.add_argument("--root", default=os.path.expanduser("~/.claude/projects"))
    ap.add_argument("--since", help="この日時以降（YYYY-MM-DD か ISO 8601。UTC）")
    ap.add_argument("--until", help="この日時より前（YYYY-MM-DD か ISO 8601。UTC）")
    ap.add_argument("--days", type=int, help="直近 N 日（--since より優先）")
    ap.add_argument("--project", help="slug にこの文字列を含むプロジェクトだけ")
    ap.add_argument("--names", action="store_true", help="プロジェクト名・見出し・スキル名を伏せない")
    ap.add_argument("--labels", help="LLM が付けた分類の JSONL（events.jsonl の session・ts と突き合わせる）")
    ap.add_argument("--events", nargs="+", metavar="EVENTS_JSONL",
                    help="Event Bus のログ（<project>/.claude/events.jsonl）。期間に入る行をイベント名ごとに数える")
    ap.add_argument("--out", help="出力 dir（既定は毎回新しく作る一時 dir）")
    args = ap.parse_args(argv)
    # 検査と書き込みで同じパスを使う（`--out=~/x` はシェルが展開しない）
    if args.out:
        args.out = os.path.expanduser(args.out)
    if args.days is not None:
        args.since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=args.days)).strftime("%Y-%m-%d")

    if args.merge and args.events:
        print("--merge と --events は併用できません（--merge は summary.json だけを足し合わせ、events.jsonl を読まない）",
              file=sys.stderr)
        return 2
    if args.project and args.events:
        print(f"WARN: --project は events.jsonl を絞らない。--events には {args.project} のログだけを渡す"
              "（ほかのプロジェクトのログが入ると完了率が過大に出る）", file=sys.stderr)
    if args.merge:
        parts = []
        for f in args.merge:
            try:
                p = json.loads(Path(f).read_text(encoding="utf-8"))
                if not isinstance(p, dict):
                    raise ValueError("object ではない")
            except (OSError, ValueError) as e:
                print(f"summary.json を読めません: {f}（{e}）", file=sys.stderr)
                return 2
            parts.append(p)
        try:
            merged = merge_summaries(parts)
            render_md(merged)  # 書き出す前に描画できるかを見る（中身の形が違うと半端な出力が残る）
        except (TypeError, ValueError, AttributeError, KeyError) as e:
            print(f"summary.json の形が違います（{e}）", file=sys.stderr)
            return 2
        for w in merge_warnings(parts):
            print(f"WARN: {w}", file=sys.stderr)
        out = Path(args.out) if args.out else Path(tempfile.mkdtemp(prefix="intervention-merge-"))
        sys.stdout.write(write_summary(out, merged))
        print(f"\nsummary: {out / 'summary.md'}")
        return 0

    if args.out and inside_git_worktree(Path(args.out)):
        print(f"--out が git の作業ツリーの中です: {args.out}（本文を含む events.jsonl がコミットされうる。"
              "リポジトリの外を指す）", file=sys.stderr)
        return 2

    root = Path(args.root)
    if not root.is_dir():
        print(f"transcript の dir がありません: {root}", file=sys.stderr)
        return 2
    files = sorted(
        p for p in root.glob("*/*.jsonl")
        if not args.project or args.project in p.parent.name
    )
    if not files:
        print(f"transcript が 1 件もありません: {root}（--project={args.project}）", file=sys.stderr)
        return 2

    market = load_marketplace_plugins()
    removed = removed_hooks_files(REPO_ROOT)
    warning = shallow_warning(REPO_ROOT)
    if warning:
        print(warning, file=sys.stderr)
    sc = Scanner(args.since, args.until, load_hook_commands(removed=removed), market)
    sc.removed_plugins = frozenset(p for p, _ in removed) - market
    for p in files:
        sc.scan(p)
    if not sc.sessions:
        print(f"期間に入るセッションがありません（since={args.since} until={args.until}）", file=sys.stderr)
        return 2
    if args.labels:
        try:
            sc.load_labels(Path(args.labels))
        except (OSError, ValueError) as e:
            print(f"分類の JSONL を読めません: {args.labels}（{e}）", file=sys.stderr)
            return 2
    if args.events:
        # 同じファイルを 2 回渡しても 2 回数えない
        for f in dict.fromkeys(Path(x).expanduser().resolve() for x in args.events):
            try:
                sc.load_events(f)
            except OSError as e:
                print(f"Event Bus のログを読めません: {f}（{e}）", file=sys.stderr)
                return 2
    summary = summarize(sc, market, args.names, args)

    out = Path(args.out) if args.out else Path(tempfile.mkdtemp(prefix="intervention-measure-"))
    md = write_summary(out, summary)
    events_path = out / "events.jsonl"
    fd = os.open(events_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        for e in sc.events:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    sys.stdout.write(md)
    print(f"\nsummary: {out / 'summary.md'}（共有してよい）\nevents:  {events_path}（本文を含む。持ち出さない）")
    return 0


if __name__ == "__main__":
    sys.exit(main())

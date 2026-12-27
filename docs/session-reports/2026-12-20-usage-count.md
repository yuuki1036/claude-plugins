# skill・plugin の実利用の計測（GitHub #695）

skill の一覧は、使われなくても毎ターン文脈を使う（https://code.claude.com/docs/en/skills の「Find unused skills」）。
Claude Code はプラグインの利用状況を作者に返さない（https://code.claude.com/docs/en/plugins/measure ）ので、
利用は入れた人のマシンでしか数えられない。そこで m1・m2 の 2 台で直近 30 日を別々に数えて足し、2 台とも
起動 0 回の skill・plugin・feature-dev の phase を廃止候補に、経路が想定と違うものを直す候補に挙げる。
本書はその手順と、m1 の結果。m2 の結果と合算は後で足す。

## 何を数えるか

正本は `.claude-plugin/scripts/measure-interventions.py` の冒頭 docstring。実利用に使う欄:

| 欄 | 数えるもの |
|---|---|
| `skill_activations` | skill の起動（Skill tool と、組み込みでない slash command）。slash command の本文が同じ名前の Skill tool を呼んだときは、その最初の 1 回を slash の起動に含める |
| `skill_routes` | 起動の経路。slash / prompt（人の発話を受けた Skill tool）/ skill（前の起動から人の発話を挟まない Skill tool）/ hook（そのターンの hook の注入が `plugin:skill` か `/skill` を含む。SessionStart の注入は見ない。前のターンから持ち越すのは UserPromptSubmit の注入だけ）/ none（人の発話も resume もまだ無いセッション。eval・別セッションからの起動） |
| `phase_reads` | feature-dev の `references/phase-<番号>.md` の Read。フォークの後に足した phase に印を付ける |
| `hook_injections` | hook の注入（Claude の文脈に入る stdout と additionalContext）を、プラグイン × hookEvent で数える。additionalContext が list なら要素ごとに 1 件。帰属は本文の先頭のプラグイン名を先に見て、無ければ hook の command の持ち主で引く（git の履歴で消えたプラグインと共有する command は引かない）。帰属できないものは `(unattributed)` として件数を出す |
| `hook_failures` | hook の失敗を、種類 × プラグイン × hookEvent で数える（#798）。種類は、置き場所が無く起動できない / Python の例外 / 予期しない失敗を記録して終了コード 0（途中で落ちた回と、hook が自分で報告した回）/ 取り消し（時間切れ・それ以外（多くは人の中断）・時間切れかの記録が無い）/ その他。リポジトリの設定の hook は `(project)`、持ち主を引けないものは `(unattributed)` に出す |
| `by_kind` の `hook-block:<plugin>` | PreToolUse hook が止めた回数 |
| `events`（`--events` のとき） | Event Bus のログのイベント名ごとの件数。前に読んだファイルにあった行は数えない。マーケットプレイス外のプラグインのイベント名は `(other)` に伏せる。完了の印のイベントは、対応する skill の起動に対する割合も出す |
| `procedures` | claude-plugins の CLAUDE.md の手順 3 本の達成数と対象数（下の「CLAUDE.md の手順の達成率」）。プロジェクトの dir の名前に claude-plugins を含むセッションだけを数える |

あわせて `/skill-doctor` を `claude -p` で回し、テキストで残す。`/skill-doctor` の uses はそのマシンでの
累計で、subagent の中の起動も数える。`skill_activations` は期間で絞った main transcript だけを数える。
`/skill-doctor` が使えない機では省く（m2 では使えなかった。2026-12-20）。

数えていないもの: subagent の中（skill の起動も hook の失敗も）/ `cleanupPeriodDays` で消えた transcript / 自分以外の利用者の利用。
`phase_reads` には、この repo で feature-dev を直すときに読んだ phase も入る。

## 手順

### 1. マシンごとに集計する

```bash
OUT=$(mktemp -d) && echo "$OUT"
python3 .claude-plugin/scripts/measure-interventions.py --since <since> --until <until> --out "$OUT" \
  --events $(find ~/Projects -maxdepth 6 -path '*/.claude/events.jsonl' -not -path '*/node_modules/*')
claude -p "/skill-doctor" > "$OUT/skill-doctor.txt"
```

- `<since>` と `<until>` は 2 台で同じ日付にする（UTC。`--days` は実行した日から数えるので、2 台で揃わない）。
  m1 と m2 は `--since 2026-11-20 --until 2026-12-21` で回した
- `--events` には、Event Bus を使うプロジェクトの `.claude/events.jsonl` を渡す。worktree の中のものも別の
  ファイルなので、上の `find` で全部拾う（worktree のファイルはメインのファイルの写しから始まるが、同じ行は
  数えない）。`find` の起点は checkout を置いている dir に合わせる。`--project` を付けると transcript
  だけが絞られ、イベントは絞られない
- `--names` は付けない（プロジェクト名と、このマーケットプレイス外の skill 名・プラグイン名を伏せる）
- `events.jsonl`（`$OUT` の下。発話の本文を含む）と、Event Bus のログの中身はマシンから出さない

### 2. 2 台を合算する

```bash
python3 .claude-plugin/scripts/measure-interventions.py --merge m1/summary.json m2/summary.json --out <出力 dir>
```

期間の指定が揃っていない・伏せ字なしの summary を含む・片方が古い版の集計（`skill_routes` や `hook_failures` などが無い）・
片方にだけ `events` がある・手順の達成率の数え方の版（`procedures_version`）が違う、のどれかなら WARN が出る。
版が違うときは、両方のマシンを同じ版のスクリプトで数え直してから足す。`--merge` と `--events` は一緒に使えない。
浅い clone で数えると、消えたプラグインの hooks.json を履歴から読めず、stderr に WARN が出る。そのときは
`git fetch --unshallow` の後に数え直す。

## m2 での手順（m2 のセッションでこの節を上から実行する）

m2 から持ち出すのは `summary.json` と、`skill-doctor.txt` のうちこのマーケットプレイスの行だけ。
`~/.claude` はマシン間で同期していないので、運ぶのは人の手（チャットへの貼り付け）にする。

1. claude-plugins の checkout で main を最新にする（`git pull --ff-only`）
2. 「1. マシンごとに集計する」のコマンドを、`<since>` を `2026-11-20`、`<until>` を `2026-12-21` にして回す。`find` の起点は m2 で
   checkout を置いている dir にする
3. `$OUT/summary.json` を目で確かめる。伏せ字を通らずに名前がそのまま出る欄は次のとおりで、どれも業務の語を
   含まないかを見る:
   - スキル名のキー（`skill_activations`・`skill_routes`・`by_skill` など。このマーケットプレイスのスキル名だけ
     が出る。他は `(other-skill)`）
   - プラグイン名（`hook_injections` のキー・`hook_failures` の種類の下のキー・`hook-block:<plugin>`。このマーケットプレイスのものと、
     この repo の消えたプラグインだけが出る。他は `(other)`、帰属できないものは `(unattributed)`、リポジトリの設定の hook は `(project)`）
   - `events` のキー（イベント名）と `procedures` のキー（手順の名前）
   - `reject:<tool>`（社内 MCP の tool 名に業務の語が入りうる）と `window` の日時

   業務の語があれば、件数はそのままにキーだけ汎用名へ書き換える
4. `skill-doctor.txt` から、source がこのマーケットプレイスのプラグイン名の行だけを抜き出す（`/skill-doctor` が
   使えなかったときは省く）
5. 3 の `summary.json` と 4 の行を m1 のセッションに貼り付ける（m1 の Claude が m1 の出力 dir に
   `m2/summary.json` として保存する。repo の中には置かない）
6. 後始末: `rm -r "$OUT"`

## 結果（2 台の合算、2026-11-20 から 2026-12-20）

m1 と m2 の summary を `--merge` で合算した（2026-12-20）。セッション 426（人の発話あり 281）。
#695 のコメントと同じ値。

### 起動 0 回の skill

SKILL.md 55 件のうち 26 件。m1 だけの 28 件から、m2 で使われていた `code-review:review-triage`（61 回）と
`dev-workflow:worktree-setup`（1 回）が外れた。

| プラグイン | 起動 0 回の skill |
|---|---|
| bdd-spec | spec-to-test |
| dev-workflow | diagnose・worktree-teardown |
| failure-journal | log-failure |
| harness-keeper | cc-catch-up（slash command の `/harness-keeper:catch-up` では 1 回）・claude-code-setup・claude-md-improver・eval-runner |
| issue-workflow | dashboard・discover・follow-up・init・issue-design・knowledge-lint・linear-maintain・maintain・retrospective |
| living-spec-workflow | living-spec・living-spec-maintain（deprecated） |
| notebooklm-workflow | notebook-query-assistant・notebook-source-adder |
| plugin-feedback | feedback-issue |
| project-hub | hub-living-spec・living-spec-maintain |
| spec-advisor | spec-advise |
| writing-polish | structure-review |

### プラグインごと

| プラグイン | skill の起動 | hook の注入 | hook の停止 |
|---|---|---|---|
| code-review | 649 | 16 | 0 |
| writing-polish | 531 | 243 | 0 |
| dev-workflow | 329 | 31 | 0 |
| issue-workflow | 324 | 717 | 0 |
| project-hub | 219 | 1422 | 0 |
| design-doc | 44 | 0 | 0 |
| feature-dev | 43 | 378 | 0 |
| plugin-manager | 27 | 480 | 0 |
| plugin-feedback | 15 | 0 | 0 |
| harness-keeper | 6 | 0 | 0 |
| failure-journal | 3 | 971 | 0 |
| doc-freshness | 3 | 241 | 0 |
| adr-keeper | 3 | 0 | 0 |
| bdd-spec | 2 | 0 | 0 |
| spec-advisor | 0 | 897 | 0 |
| guardrail-protect | 0 | 14 | 608 |
| notebooklm-workflow | 0 | 0 | 0 |
| living-spec-workflow | 0 | 0 | 0 |

帰属できなかった注入は 1091 件、マーケットプレイス外の hook の停止は 71 件。plugin-manager の起動 27 回は、
どれも m2 の slash command から。

### feature-dev の phase の Read

起動 43 回に対し、phase 1 の Read は 10 回、phase 5 は 12 回、phase 6 は 15 回、phase 7 は 6 回。

### Event Bus のイベントと完了率

割合は、イベントの件数を対応する skill の起動回数で割ったもの。

| イベント | 件数 | 起動 | 割合 |
|---|---|---|---|
| review:completed | 371 | 351 | 106% |
| commit:created | 127 | 180 | 71% |
| feature:implemented | 38 | 43 | 88% |
| commit:receipt_checked | 108 | - | - |

review:completed が起動の回数を超える理由は、まだ確かめていない。m2 では `/skill-doctor` が使えなかったので、
`/skill-doctor` との突き合わせは m1 だけで行った（下の「`/skill-doctor` との食い違い」）。

## 結果（m1、2026-11-20 から 2026-12-20）

セッション 281（人の発話あり 138）。件数は `--names` なしの summary から取った（2026-12-20 に回した）。

### 起動 0 回の skill（m1 だけ。m2 を足すまで候補ではない）

SKILL.md 55 件のうち 28 件。

| プラグイン | 起動 0 回の skill |
|---|---|
| bdd-spec | spec-to-test |
| code-review | review-triage |
| dev-workflow | diagnose・worktree-setup・worktree-teardown |
| failure-journal | log-failure |
| harness-keeper | cc-catch-up（slash command の `/harness-keeper:catch-up` では 1 回）・claude-code-setup・claude-md-improver・eval-runner |
| issue-workflow | dashboard・discover・follow-up・init・issue-design・knowledge-lint・linear-maintain・maintain・retrospective |
| living-spec-workflow | living-spec・living-spec-maintain（deprecated） |
| notebooklm-workflow | notebook-query-assistant・notebook-source-adder |
| plugin-feedback | feedback-issue |
| project-hub | hub-living-spec・living-spec-maintain |
| spec-advisor | spec-advise |
| writing-polish | structure-review |

SKILL.md を持たない command で起動 0 回: `plugin-manager:update-all`・`plugin-feedback:feedback`・
`notebooklm-workflow` の 2 つ・`dev-workflow:commit`・`dev-workflow:pr`・`doc-freshness:doc-freshness-check`・
`harness-keeper:revise-claude-md`・`bdd-spec` の 3 つ。

### プラグインごと

| プラグイン | skill の起動 | hook の注入 | hook の停止 |
|---|---|---|---|
| code-review | 381 | 4 | 0 |
| issue-workflow | 235 | 403 | 0 |
| writing-polish | 223 | 96 | 0 |
| dev-workflow | 217 | 0 | 0 |
| project-hub | 134 | 781 | 0 |
| feature-dev | 40 | 0 | 0 |
| design-doc | 16 | 0 | 0 |
| harness-keeper | 6 | 0 | 0 |
| adr-keeper | 3 | 0 | 0 |
| doc-freshness | 3 | 220 | 0 |
| bdd-spec | 2 | 0 | 0 |
| failure-journal | 1 | 524 | 0 |
| guardrail-protect | 0 | 13 | 314 |
| spec-advisor | 0 | 511 | 0 |
| plugin-manager | 0 | 272 | 0 |
| notebooklm-workflow | 0 | 0 | 0 |
| plugin-feedback | 0 | 0 | 0 |
| living-spec-workflow | 0 | 0 | 0 |

帰属できなかった注入は 442 件。目で見た範囲では、ユーザー設定の hook・Claude Code とアプリ自身の注入・
この repo の `.claude/settings.json` の hook が多い。issue-workflow の hook の出力のうち、本文がプラグイン名で
始まらないものもここに入る。その command は消えた indie-workflow / linear-workflow と共有していて、command
では引けない。

### 起動の経路（起動の多い skill）

| skill | slash | prompt | skill | hook | none |
|---|---|---|---|---|---|
| writing-polish:writing-polish | 0 | 65 | 72 | 0 | 86 |
| code-review:self-review | 1 | 47 | 55 | 1 | 102 |
| project-hub:report | 1 | 1 | 3 | 0 | 125 |
| dev-workflow:git-commit-helper | 0 | 9 | 80 | 0 | 38 |
| issue-workflow:start | 0 | 0 | 0 | 0 | 112 |
| issue-workflow:doc-sync | 0 | 41 | 41 | 0 | 30 |
| code-review:review-guide | 0 | 3 | 50 | 0 | 56 |
| dev-workflow:pr-creator | 0 | 3 | 38 | 0 | 16 |
| feature-dev:feature-dev | 0 | 1 | 1 | 0 | 38 |

none が多いのは、別のセッションから起動したセッション（brief を受けて始まる作業）が多いため。hook の経路は
2 回だけで、hook の注入が skill の起動を促した回はほとんど無かった。

### feature-dev の phase の Read

| phase | フォーク後に追加 | Read |
|---|---|---|
| 1 | | 9 |
| 1.3 | 追加 | 6 |
| 1.4 | 追加 | 1 |
| 1.5 | 追加 | 3 |
| 1.6 | 追加 | 2 |
| 1.7 | 追加 | 4 |
| 1.8 | 追加 | 3 |
| 2 | | 1 |
| 3 | | 3 |
| 4 | | 3 |
| 4.5 | 追加 | 0 |
| 4.8 | 追加 | 0 |
| 5 | | 9 |
| 5.3 | 追加 | 7 |
| 5.5 | 追加 | 7 |
| 6 | | 12 |
| 6.7 | 追加 | 3 |
| 6.9 | 追加 | 2 |
| 7 | | 3 |

`feature-dev:feature-dev` の起動 40 回に対し、Phase 1 の Read は 9 回だった。起動の多くは、phase のファイルを
読む前の版か、phase を読まずに進めた回とみられる（未確認）。

### `/skill-doctor` との食い違い

`/skill-doctor` が直近 30 日以内に使ったと出し、`skill_activations` が 0 の skill は `harness-keeper:cc-catch-up`
だけだった。slash command の名前（`catch-up`）が skill の名前と違い、`skill_activations` は command の名前で
数えるため。ほかの skill の最終利用日は、`skill_activations` の 0 回・1 回以上と食い違わなかった。

### CLAUDE.md の手順の達成率（m1。m2 は同じスクリプトで数えて足す）

`docs/rule-placement.md` の遵守率（CLAUDE.md で約 80%）は前提の値で、まだ測っていない。そこで、origin/main の
`CLAUDE.md` から、transcript の tool の呼び出しと結果だけで守ったかが決まる手順を 3 本選び、claude-plugins の main
transcript で数えた。判定は `procedures` としてスクリプトに入れてあり、m2 でも同じ数え方で回る（2026-12-20
決定。普段の作業の多くは m2 なので、m1 だけでは判断の材料として弱い）。

| 手順（CLAUDE.md の節） | 判定 | 達成 |
|---|---|---|
| コミットは `dev-workflow:git-commit-helper` を通す（ブランチ運用）`commit_via_helper` | Bash の `git commit` の前に、同じセッションで git-commit-helper か commit の skill を起動していた（Skill tool でも slash command でも。名前空間なしか dev-workflow: のもの）。使い捨てのリポジトリと、この repo の外でのコミットは対象外 | 285/287（99%） |
| issue について述べる前に `gh issue view <N> --json title,body,comments` で本文を読む（Gotchas）`issue_view_json` | 本文を読む `gh issue view` が `--json` で body を引いていた。`--comments` だけ・素の view は非遵守。body を引かない `--json`（state だけなど）は対象外 | 250/250（100%） |
| PR を出したら auto-merge を有効にする（ブランチ運用）`pr_auto_merge` | `gh pr create` か、名前が create_pull_request で終わる MCP の tool で PR を作った呼び出しごとに、同じセッションか、その行を resume で写したセッションで、その後に set_auto_merge を呼んだ | 121/122（99%） |

**数え方を直した後の値（2026-12-22 に m1 で数え直し。期間は同じ 2026-11-20〜12-20 / #758）**: 上の表は、失敗した
呼び出しと `--help`・`--dry-run` も数え、1 つの Bash に並んだコマンドは最初の 1 つだけを見ていた。auto-merge は、1 回の設定で
同じセッションの PR をすべて達成にしていた。成功した呼び出しのコマンドを 1 つずつ数え、auto-merge を PR の URL で
結び付けると、次のとおり。「直す前」は、直す前のスクリプトで同じ日に数えた値。
結果の行が無い呼び出しと、作った PR の URL を決められない回は数えない。auto-merge は、最後に成功した設定で決める。

| 手順 | 直す前 | 直した後 |
|---|---|---|
| `commit_via_helper` | 298/300（99%） | 403/412（98%） |
| `issue_view_json` | 255/255（100%） | 264/264（100%） |
| `pr_auto_merge` | 126/127（99%） | 117/119（98%） |

3 本とも 80% を上回ることは変わらない。コミットの非遵守 9 件は、1 回の Bash に並べた 9 コミットだった。m2 の値を
足すときは、直した後のスクリプトで数える（数え方の版が違う集計を足すと、`--merge` が警告する）。

どの判定も、heredoc の本文・シェルコメント・引用符の中を除き、コマンドの位置にあるものだけを数える。除く前は、本文に書いた
コマンドの例（report の出典欄・テストの文字列）まで非遵守に入り、`gh issue view` の非遵守 11 件はすべてこれ
だった。コミットの非遵守は、除いた後も 23 件中 21 件が使い捨てのリポジトリか別のリポジトリでのコミットだった
ので、それも対象から外した。

選んだ理由: どれも tool の呼び出しと結果だけで決まり、LLM の判定が要らない。3 本とも 80% を上回った。
ただし CLAUDE.md だけの効き目ではない。コミットは dev-workflow の `commit-route-check.sh` が、`gh issue view` は
guardrail-protect の `gh-read-guard.sh` が同じことを促している。auto-merge は、別のセッションから起動するときの
指示にも毎回書いている。

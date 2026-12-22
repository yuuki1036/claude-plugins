---
id: 20261218-cc-version-watch
title: CC の版の見張り（cc-catch-up の無人モードと組み込み /code-review の版ごとの集計）
status: approved
phase: current
last-validated: 2026-12-22
supersedes: []
superseded-by: null
issue: "#706"
spec: null
adrs: []
tags: [harness-keeper, code-review, cc-catch-up, metrics-update]
---

# CC の版の見張り（cc-catch-up の無人モードと組み込み /code-review の版ごとの集計）

## TL;DR

cc-catch-up に `--unattended` を足し、CC の版が前回の報告から上がった日だけ差分キャッチアップを回して、レポートをファイルに残す。レポートには、組み込みの `/code-review` に関わる CHANGELOG の項目と、self-review で確かめる点を並べる節を足す。metrics-update は self-review の `builtin_run` を CC の版ごとに集計し、前回の記録以降に初めて現れた版について、確かめる点を並べる。

## 背景 / 課題

GitHub #706。#691 で self-review の中核を組み込みの `/code-review` に置き換えた（`.claude/designs/20261217-self-review-builtin-core.md`）。組み込みの中身は非公開で、CC の版が上がると挙動が変わりうる。今は CC の版を `builtin_run.cc_version` に記録するだけで、版の変化に気づく仕組みが無い。cc-catch-up は手動でしか動かず、途中で AskUserQuestion を 2 回出す（モードの選択と適用の範囲）。

## ゴール / 非ゴール

- **ゴール**: 予定タスクから cc-catch-up を無人で回せるようにする。差分キャッチアップは版が上がった日だけ回し、組み込みの `/code-review` への影響をレポートに出す（デスクトップアプリのツールの比較は毎回 / GitHub #740）。metrics-update で、版ごとの組み込みの動きを前の版と比べられるようにする
- **非ゴール**:
  - 予定タスクそのものは作らない。持続する設定なので、利用者が承認してから置く
  - recall fixture の回し直し（#706 の 5.）。有料なので、回すかはそのときに決める
  - PR の `/code-review:review` を組み込みに置き換えるか（#693）
  - cc-catch-up のほかの Phase（剪定モードなど）を無人で回すこと

## 確定した前提

- 引数は `--unattended`。command（`harness-keeper/commands/catch-up.md`）と skill（`harness-keeper/skills/cc-catch-up/SKILL.md`）の両方に書く。無人モードは、デスクトップアプリのツールの比較（毎回）と差分キャッチアップ（版が上がった回）だけを回し、レポートで終える。Phase 6 の適用・Phase P・Phase 7 の本体 state の更新はしない
- `builtin_run.cc_version` は、版が混在した回は None になる（`code-review/scripts/publish-review-event.sh:1608`）
- 版は fork の transcript からしか集めていない（`code-review/scripts/measure-tokens.sh:456`・`:883`）。そのため、組み込みを起動しなかった回は版を持たない
- 報告件数の分布には `builtin_review.returned` を使う（契約は `code-review/skills/self-review/references/step-4.md:60-62`）。`builtin_run` は件数を持たない
- metrics-update の状態ファイルには `last_ts_by_machine` があり、`is_new()` で前回以降の行を切り分けられる（`code-review/scripts/lib/metrics_update.py:264`）

## 採用案

### harness-keeper（minor）

- 新規 `skills/cc-catch-up/scripts/cc-version-watch.py`（標準ライブラリのみ）。state dir の既定は `${CLAUDE_PROJECT_DIR:-$HOME}/.claude/harness-keeper`
  - `check [--state-dir] [--current]`: 今の版（既定は `claude --version`）を、無人の記録と本体の `lastCatchUpVersion` の新しい方と比べる（大小は数で比べる）。出力は `current=` `baseline=` `baseline_source=unattended|catch-up|none` `status=unchanged|changed|first|downgraded`、changed と first の回は `report_path=`。exit 0 は判定できた回（どの status でも）、2 は判定できない回。壊れた記録（無人の記録の `schema_version` が違う回を含む）は、もう一方へ落とさずに exit 2 にする
  - `record --version --report [--state-dir]`: レポートのファイルがあるときだけ、無人の記録を書く（一時ファイルから `os.replace`。失敗した回は一時ファイルを消す）。記録済みの版より古い版は書かずに exit 2（記録を戻さない）。同じ日に回し直した回は `report_path` が同じになる。範囲が同じなら上書きし、違えば末尾へ書き足す（`covered_to` まで基準が進むと、同じ日でも範囲が変わる。先の範囲のレポートは消すと二度と作られない）。本体の state file は触らない
  - `builtin-callers [--repo]`: 組み込みの `/code-review` に固有のフラグ（`--max-findings`・`--include-pre-existing`・`--include-nits`）を、作業 repo で探す。見るのはパスに `skills`・`commands`・`agents`・`references` の dir を含む md と、`scripts` の dir を含む sh・py（`tests` の下は除く。フラグが md の説明文から消えても、引数を組み立てるスクリプトで拾う）だけで、`design-notes` の下と harness-keeper 自身のファイルは除く（CHANGELOG・README・設計書はフラグを書いていても呼び出しではない）。git の作業ツリーでは未追跡の md も見る（`.gitignore` した物は除く。git の作業ツリーで `ls-files` が失敗した回は、walk に落とさず exit 2）。判定できた回は最後に `callers=N` を必ず出し、判定できない回は exit 2
- 無人の記録 `cc-catch-up-unattended.json`: `{schema_version: 1, lastReportedVersion, lastReportedAt, lastReportPath}`。schema ファイルは設けず、スクリプトの中で検査する。dir の `.gitignore`（`*`）が、この記録と `reports/` を git の追跡から外す
- 新規 `references/builtin-code-review-checks.md`: CHANGELOG の項目を拾う 4 つの話題（`/code-review` そのもの・skill の起動と fork・subagent のモデルと effort の決まり方・差分の取り方。語の一致ではなく意味で拾う。言い換えた項目を落とさないため、当初の語のリストから変えた）と、確かめる 5 点の表。5 点は、fork が包む agent のモデル・effort を継ぐか／差分の範囲／level と `--max-findings` の記憶／受け付ける引数／拾える指摘の割合（有料の回帰を回すかは人が決める）
- SKILL.md に無人モードの節を足す。流れは `init-state-dir` → `app-tools`（毎回。変化があれば `reports/` に別のレポートを書く）→ `check`
  - unchanged: 1 行で終える
  - downgraded: 1 行で終える（記録しない）
  - first: 基準を記録して終える
  - changed: baseline から current までの差分キャッチアップで Phase 1〜5 を回し、`reports/` に Write して `record` する。CHANGELOG を取れなかった回と、範囲の版が 1 つも載っていない回（`covered_to` が `null`）は、記録せずに終える
- Phase 3 で `builtin-callers` を回す。Phase 5 の書式に「組み込みの /code-review」の節を足す（`callers=0` の回は出さない。exit 2 の回は判定できなかったと 1 行書く）。節には、前に見落としの回帰を実測したモデルと今のモデルを比べる「モデルの世代」の行も出す（2026-12-22 決定 / GitHub #749）
- 予定タスクのプロンプトは `/harness-keeper:catch-up --unattended` にし、README に書く。プロンプトの中では `${CLAUDE_PLUGIN_ROOT}` が展開されないので、版の比較は skill の入口でスクリプトが行う

#### 名前で頼る機能への拡張（2026-12-22 決定 / GitHub #740）

- `feature-refs`: CHANGELOG の項目から語を形で取り出し、作業 repo のプラグインの記述と突き合わせる。ツール名の表は持たない（表は CC の更新で古くなり、載っていない名前を黙って見落とす）
  - 拾う形: 2 語以上の CamelCase、`<名前> tool`、`claude <サブコマンド>`、`CLAUDE_*`。前の 2 つは、CHANGELOG 全体のどこかで、その語だけの行内コードで書かれたものか、作業 repo の記述がツール名として宣言したもの（frontmatter の tools 系の欄と一覧、hook の matcher）に限る。製品名と普通の語を落とすため。CHANGELOG だけで決めると、行内コードで書かれたことの無い `Skill`・`TodoWrite` が落ちる。記述の行内コードは `<名前> tool` にだけ認める（CamelCase に認めると、`GitHub` と書いただけの repo で GitHub の項目が 37 件並んだ）
  - 拾わない形と、直近 24 版（2.1.328〜2.1.355。見出しの無い版がある）の 2867 項目での一致数: 組み込みの `/` コマンド 185、`claude -p` 59、フラグ 20。大半が、頼っている箇所と関係の無い項目だった。hook のイベントとプラグインの変数は Phase 2 の分類が受け持つ
  - 採った形の一致は、同じ範囲で 65 項目（1 版あたり 2〜3 件）
  - `premises` は、版を書いて挙動を前提にした文。字面では項目と一致しないので、スクリプトは拾うだけにし、照合は skill が意味で行う
- `app-tools`: デスクトップアプリのツール（`mcp__ccd_*`）の必須の引数と引数の一覧を、前回の記録と比べる
  - CHANGELOG の全項目に `mcp__ccd_` は 1 度も出ず、変化は CC の版と関係なく起きる。無人の回では、版を比べる前に毎回回す
  - 記録は `cc-catch-up-app-tools.json` に、repo（worktree どうしは同じ、repo の中の別の dir は別）と、回の種類（`unattended` / `interactive`）ごとに持つ。無人の回の記録には、対話の回にある `mcp__ccd_session__start_session` が無かった（2026-12-22 の予定タスクの transcript）。1 つの記録で比べると、無いだけのツールが消えたように見える
  - 見えない回は、2 日以上見えたことのあるツールだけを数え、日付の違う 3 回で 1 度だけ知らせる。1 つも見えない回はツールごとには数えず、同じ条件で「比べられない回が続いている」と 1 度だけ知らせる（参照が 1 つだけの repo では、消滅がこの形でしか現れない）。文面でも消えたと断定しない
- 無人の記録に書く版は `covered_to`（範囲の中で CHANGELOG に見出しのある最も新しい版。今の版より新しい見出しがあれば、今の版の見出しは作られないとみなして今の版）にする。`current` で記録すると、後から載った項目を読まない。手動の回の `lastCatchUpVersion` も同じにする（`check` は 2 つの新しい方を基準にするため）。CHANGELOG を取らない初回だけは `current` で記録する

### code-review（minor）

- `metrics_update.py` に次の 4 関数を足す: `builtin_cc_group`・`builtin_stats`・`builtin_versions`・`render_builtin_versions`
  - 版ごとの表: n・起動・fork と包む agent のモデルの不一致・`builtin_review.returned` の中央値・0 件の回
  - `is_new` で、前回以降に初めて現れた版（混在の回の中の版も含む）を見つけ、前の版との差を並べる。前回以前に見えていた最新の版（混在の回の中の版も含む）以下の版は除く（遅れて同期したマシンの古い版を、版が上がったと読ませない）
  - `--generation` を渡せば、表と統計を上の比較表と同じく 1 世代に絞り、見出しに世代を出す。「初めて現れた版」と前の版は全世代の回から決める（CC の版は世代によらないので、`--json` と人が読む表で食い違わせない）。その世代に単一の版の回が無い版は、統計を出さずにその旨を出す
  - invoked の割合は、前回の記録の前と後の期間で並べる。新しい版が無い回も出す（版が上がって組み込みが起動しなくなった回は版を持たず、新しい版に現れないため）
  - 状態ファイルの形は変えない
- metrics-update の SKILL.md と README の本文を直す。description は変えない

## 検討した代替案

| 観点 | 案 A（採用） | 案 B | 案 C |
|------|------------|------|------|
| 無人で何を書くか | 別ファイルに無人でレポートした版を書く | `lastCatchUpVersion` を進める | 何も書かない |
| 手動の差分 | 前回の手動以降をまとめて当てられる | レポートだけで当てていない範囲が消える | 保たれる |
| 毎日の実行 | 版が上がった日だけ | 版が上がった日だけ | 手動で回すまで毎日同じ範囲 |

| 観点 | metrics-update（採用） | retro |
|------|------|------|
| 「初めて現れた版」 | 前回の記録（`last_ts_by_machine`）と、それ以前の最新の版で決まる | 状態を持たないので、次の版が出るまで鳴り続ける |
| 複数マシン | 計測ストアを読む | `--logs` で渡せば読む |

- 呼び出し元を判定せず、組み込みに関わる項目が CHANGELOG にあれば常に節を出す案は採らなかった。組み込みを使わない repo のレポートに、確かめようのない点が毎回並ぶ
- builtin-callers がインストール済みのプラグインまで走査する案は採らなかった。cc-catch-up の前提が「作業ディレクトリがプラグインの repo」であるうえ、別のプラグインの設定の読み方を複製することになる

## 設計判断ログ

- [local] 無人モードは本体の state file を進めない（2026-12-18 決定）
- [local] レポートは state dir の `reports/` に保存し、通知は足さない（2026-12-18 決定）
- [local] 版ごとの集計は metrics-update に置く（2026-12-18 決定）
- [local] builtin-callers は作業 repo だけを走査する（2026-12-18 決定）
- [local] 初回は基準を記録するだけで、全範囲を無人で回さない
- [local] 「変わった」を非ゼロの exit で返さない（`set -e` の下で、呼び出し側が受け取り損ねるのを避ける）
- [local] 今の版が基準より古い回（版を戻した回）は回さず、記録も戻さない（2026-12-18 決定）
- [local] 基準は無人の記録と `lastCatchUpVersion` の新しい方にする。手動の catch-up で当てた範囲を無人でまた報告しない（2026-12-18 決定）
- [local] 名前で頼る機能は、名前の表ではなく CHANGELOG の語から逆向きに拾う（2026-12-22 決定 / GitHub #740）
- [local] アプリのツールの記録は、版の記録と別のファイルに持つ。版の記録はレポートを書いた回だけ進め、アプリのツールは版が同じ回も進めるため（2026-12-22 決定 / GitHub #740）
- [local] 予定タスクは m1 に置く。予定タスクそのものはこの変更では作らない（2026-12-18 決定）

## 未解決事項 (open)

- 組み込みを起動しなかった回の版が分からない
  - 選択肢: (a) main の transcript の version も payload に載せる（publish と measure-tokens を変える）／(b) 今のまま、期間で比べる
  - 方向: (b) で始め、版ごとに起動の割合を見たくなったら (a)
  - 確定のタイミング: 前回の記録以降の起動の割合が下がったのを最初に見たとき（新しい版が無い回も metrics-update が出す）
- デスクトップアプリの予定タスクがスラッシュコマンドを受けるか、権限の確認で止まるかは確かめていない。README に自然言語のプロンプトも併記し、最初に置いたときに確かめる
- 無人の回で `ToolSearch` を実際に引いた実績は、まだ無い（ツールの一覧にあることだけを transcript で確かめた）。使えなければ `none-visible` になり、比べられなかったと 1 行出る。この版を入れた後の最初の予定タスクで確かめる（GitHub #740）
- 予定タスクの環境で、PATH の `claude` の版がセッションを動かす CC の版と一致するかは確かめていない。デスクトップアプリだけのマシンでは CLI が PATH に無く、`check` が毎日 exit 2 で終わりうる。最初に置いたときに `check` の `current=` をセッションの版と比べ、違えば版の取り方を見直す

## 実装ブリッジ (Implementation Bridge)

1. 実装着手の単位: feature-dev の中で実装に続ける。commit の順は次のとおり
   1. code-review の metrics-update（テスト・版上げ）
   2. harness-keeper（スクリプト・references・SKILL.md・command・README・テスト・版上げ）
   3. plugin eval の扱いを決める。harness-keeper のケース（advisor-extend-existing）は cc-catch-up を測らないが、pre-commit の鮮度ゲートに従って回した（2026-12-18。with 0.89 / without 0.78 / Δ +0.11）
   4. 設計書 `20261217-self-review-builtin-core.md` の :83 に、見直しの経路を 1 行足す
2. 検証方法:
   - `run-tests.py` の回帰テスト
   - `cc-version-watch.py check` と `builtin-callers` の実機での実行
   - `metrics-update.sh --json` の出力に `builtin_versions` が出ること
3. 実装完了時の doc 更新手順: frontmatter の `phase: target` を `current` に、`last-validated` を更新する。実装と食い違った箇所は追記し、方式ごと変わったなら supersede する

## 関連

- 関連 Issue: #706、#691、#693
- 関連 spec: なし
- 関連 ADR: なし
- 関連 design doc: 20261217-self-review-builtin-core

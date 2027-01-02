---
id: 20261021-project-hub-plugin
title: project-hub — 複数セッションを束ねて PJ を進める hub のプラグイン
status: draft
phase: current
last-validated: 2026-10-27
supersedes: []
superseded-by: null
issue: "GitHub issue #308"
spec: null
adrs: ["20261021140738", "20261021154740", "20261025152955", "20261027002221", "20261027014506", "20261029191558", "20261106152610", "20261226080029", "20270102085523"]
tags: [project-hub, multi-session, hooks, send-message, new-plugin]
---

# project-hub — 複数セッションを束ねて PJ を進める hub のプラグイン

## TL;DR

1 つのセッションを hub にする。PJ の状態（作業セッション・PR・Issue・判断）は `~/.claude/project-hub/<project>/` の追記ログとスナップショットから作る表で持つ。作業側は決まった形の report をファイルで置き、SendMessage では「置いた」とだけ知らせる。hub から作業側へは本文を SendMessage で送り、全文を hub 側の journal に残す。宛先は名前で引き、送る直前に毎回引き直し、1 件に決まらなければ送らない。

段階 ②a（「自律運用」の節）で、作業セッションを sub と呼び、lead の確認が要る事柄が無い連絡は承認なしに送るようにし（`approval.mode: auto`）、hub から sub を起動できるようにする。hub は指示出しと相談役に徹し、実装しない。

## 背景 / 課題

業務リポジトリ A の PJ（Issue 十数件・作業セッション 3〜5 本が同時に動く）で、1 セッションを hub にして living spec と会話の文脈だけで回した。起きたことは次のとおり（#308 本文）。

- 進捗を living spec の決定ログに足し続けて膨らみ、living-spec-maintain が Critical を出した（数十行をタイムラインへ移した）
- 作業セッションが名前を変える・開き直すと、名前宛ての SendMessage が `No agent named ... is reachable` で届かない（2 回）
- hub の思い込み（デプロイの経路・監査ログの項目）が裏取りなしに作業側へ伝わり、後で訂正した
- 外部（デザイナー）へ渡した一覧への訂正が判断のたびに溜まり、まとめて 4 点になった
- 状態がコンテキストにしか無く、コンパクションのたびに要約頼みになる

既存のプラグインはどれもこの層を持たない。issue-workflow の dashboard / start は 1 リポジトリ・1 セッションの範囲で、データはその repo の `.claude/` 配下にある。PJ が複数の repo をまたぐ場合や、hub がどの repo にもいない場合を扱えない。living-spec-workflow は設計の収束を扱い、進捗は書かない。

## ゴール / 非ゴール

- **ゴール**:
  - hub の状態をコンテキストの外に置き、コンパクションと開き直しを越えて続けられる
  - 作業セッションの改名・開き直しで連絡が途切れない（途切れたら気づける）。別のセッションへ誤って送らない
  - 作業側へ渡す事実を、出典つきで確かめたものに限る
  - 作業側の報告を決まった形で受け、取りこぼさない
- **非ゴール**:
  - 判断の正本を持つこと — 正本は Issue トラッカーの本文とリポジトリの仕様 docs に置く（hub が持つと二重管理になる）
  - Issue トラッカーへの書き込み — 起票・更新は issue-workflow / 人間の領分
  - 作業セッションの停止の自動化。起動は段階 ① では非ゴールにしていた（起動手段がアプリ（Desktop の start_session）と CLI で違う）が、段階 ②a で Desktop の start_session を使い、使えないときは今どおり貼る形で入れる（「自律運用」の節）
  - マシンをまたいで 1 つの hub を共有すること — データはマシンごとに置き、git 同期の対象から外す（config の repos のパスもマシンごとに違う）
  - living spec との統合 — 進捗を living spec に書かない。連携は段階 ② の `decide` の受け渡しだけ
  - 段階 ② ③ の詳細設計 — 段階 ① を 1 PJ で使ってから、この doc の改訂で詰める

## 確定した前提

### ユーザーが確定したこと（2026-10-21）

- **新プラグインにする**（component-addition-advisor の判定）。blocker: PJ が複数の repo をまたぎ、hub がどの repo にもいないことがあるので、状態を repo の外に置き、セッションをまたいで持つ必要がある。issue-workflow のデータ置き場（repo の `.claude/` 配下・slug 単位）とは粒度が合わない。fallback: issue-workflow:dashboard と living spec を手で回す今のやり方
- **Issue トラッカーは hub が直接読む**。hub が要るのは状態・担当・紐づく PR の数列だけなので、`gh issue view --json` / Linear MCP を自前の短い呼び出しで読む。issue-workflow には依存せず、スクリプトの複製も作らない（CLAUDE.md「各プラグインは独立して動作すること」「複製は分割単位の誤りのシグナル」）
- **作業側 → hub の report はファイルで置き、SendMessage は通知にだけ使う**。理由は「検討した代替案」の SendMessage の項
- **置き場所は `~/.claude/project-hub/<project>/`**（design review の F1）。`~/.claude` は git リポジトリで、origin は private の GitHub リポジトリ。複数マシンで同期している。この場所は `.gitignore` のどのパターンにも当たらなかった（`~/.claude/hub/` で `git check-ignore` rc=1）。そこで init が `<root>/.gitignore`（中身 `*`）を置く。ディレクトリ名は plugin-manager の `~/.claude/plugin-manager/` にならってプラグイン名にした
  - `${CLAUDE_PLUGIN_DATA}` を採らない理由: 実体は `~/.claude/plugins/data/<plugin>-<marketplace>` と `<plugin>-inline` で、入れ方ごとに別の dir になる（`ls ~/.claude/plugins/data` で確認）。marketplace 版と inline 版のセッションが混ざると、hub と作業側で別の場所を見る。harness-keeper はこの場所から離れたことがある（再インストールで履歴が消えるため。`harness-keeper/CHANGELOG.md:248`）
- **段階 ① の範囲**（design review の F11）: 状態ファイル・hub の skill・report・注入 hook。report を段階 ① に入れるのは、inbox の方式では report が無いと status が取り込むものが無いため（#308 は段階 ② に置いていた）。作業側の登録は report が兼ね、登録用の hook は作らない。claim-verifier は段階 ③（送信前の検査と同じ段）へ送る
- **skill は 2 本**（design review の F10）: hub 側の `hub`（サブコマンド）と、作業側の `report`。`docs/skill-writing.md:12` の「独立した起動語が要るか、他の skill から呼ぶときだけ分ける」に従う。report は別のセッションで別の起動語を持つので分ける
- **hub → 作業側（brief / relay）は本文を SendMessage で送る**（design review の F2）。全文は hub 側の journal に残す。作業側にとっては今読む指示なので、ファイルに置いても、通知が保留されれば読まれない点は同じ。これに合わせ、ADR-20261021140738 の決定 1 の範囲を report の向きに絞って supersede した（ADR-20261021154740）

### 実測と一次ソースで確かめたこと

- **SendMessage の宛先は名前で、セッション ID は使えない**（要検証 (a)。2026-10-21。測ったのは CLI のセッション ID。Desktop の `local_…` は 2026-10-25 に届くと分かった — 「自律運用」の節の「実機で確かめたこと」の (d)）
  - ツール説明（SendMessage・CC 2.1.302）: 「the name IS the address; there is no separate address syntax」。` [ref]` は同名が 2 つあるときだけ付け、「A ref you did not just read from a listing or an error will not resolve」。raw の agentId（`a...-...`）は in-process の subagent 用
  - 実測: `--session-id 11111111-2222-4333-8444-555555555555 -n hubtest-worker` で起動したセッションは、ListAgents に `hubtest-worker [227051]` と出た。ref はセッション ID の先頭と一致しない。セッション ID 宛ての送信は `No agent named '11111111-…' is reachable` で失敗した（#308 で出たのと同じ文言）。この回は受信側が認証エラーで先に終了していた可能性があったので、受信側が ListAgents に `busy` と出ている間に測り直した（`22222222-…`）。結果は同じ文言での失敗だった。名前宛て（`hubtest-busy`）は同じ相手に届いた
  - `-n` で付けた表示名がそのまま ListAgents の名前になった。Desktop のセッションも会話の題に当たる名前で出ていた（題と同一であることは下の sessionTitle の項で確認済み）。名前を付けていないセッションは `claude-plugins-96` のような既定名で出る。どちらにせよ利用者が改名すると宛先が変わる
- **ListAgents の出力は人間向けの自然文で、書式の契約は見つかっていない**。例: `claude-plugins-96 [f3183e]  ·  interactive  ·  waiting  ·  started 1m ago`。名前は空白を含みうる
- **ListAgents / SendMessage / Linear MCP は Claude のツールで、hook やシェルスクリプトからは呼べない**
- **他セッションから届いたメッセージで、受信側の UserPromptSubmit は発火する**（要検証 (b)。2026-10-21 に実測）。受信側はヘッドレスの `claude`（haiku）で、UserPromptSubmit の stdin をファイルに追記するだけの hook を `--settings` で入れた。送信側はこのリポジトリの Desktop のセッション
  | 受信側の状態 | 届き方 | UserPromptSubmit |
  |---|---|---|
  | 入力待ち（`-p --input-format stream-json` で stdin を開いたまま、1 ターン目の後） | 新しいターンとして始まる | 発火（送信の直後） |
  | API 呼び出しの合間（`-p` の 1 ターン目の途中） | ターンの途中に入る | 発火（送信の直後） |
  | ツールの実行中（`python3 -c 'import time; time.sleep(60)'`） | transcript に `queue-operation: enqueue` と `queued_command` が残り、ツールが終わるまで保留された | 発火（ツールの終了時。送信から約 53 秒後） |
  - hook の `prompt` には、包みごとの全文が入る: `<cross-session-message from="uds:/tmp/cc-socks/<pid>.sock" from-session="local_<uuid>" from-name="<送信側の名前>" from-mode="prompting">` + 本文 + `</cross-session-message>`
  - `from` は送信側のプロセスごとのソケットで、ツール説明は返信の宛先にこれを使うよう指示している。プロセスが変われば変わるので、保存する宛先には使えない
  - `from-session` は送信側の `CLAUDE_CODE_HOST_SESSION_ID`（Desktop の `local_<uuid>`）と同じ値で、CLI のセッション ID とは別の値
  - 測っていないもの: 対話の TUI と Desktop のセッションが受信側のとき。受信側の permission mode が送信側と違うとき（ツール説明では、メッセージは受信側の利用者の承認待ちになり、期限切れもありうる）
- **skill が自分の session_id を得る手段**: Desktop のセッションの Bash 環境には `CLAUDE_CODE_SESSION_ID`（CLI のセッション ID）と `CLAUDE_CODE_HOST_SESSION_ID` がある（2026-10-21 に確認）。SKILL.md の本文では `${CLAUDE_SESSION_ID}` が展開される（`harness-keeper/skills/cc-catch-up/references/plugin-features.md:150`）。hook の stdin の `session_id` と `CLAUDE_CODE_SESSION_ID` を同じ ID として扱う前例は `code-review/hooks/scripts/publish-guard.sh`。この前例は「env に載ることは保証されていない」として stdin を優先している。CLI での値は下の「CLI でも session_id の 3 つの取り方は同じ値になる」で確認済み（同名の command と skill では `${CLAUDE_SESSION_ID}` が展開されるのは command の本文だけ）
- **hook の stdin に `session_id` がある**（上の実測で UserPromptSubmit の stdin に `session_id` / `transcript_path` / `cwd` が入っていた）
- **hook のイベントに SessionStart / PostCompact / UserPromptSubmit / SessionEnd がある**（`.claude-plugin/schema/hooks.schema.json` の enum）。SessionStart と PostCompact の stdout で注入する前例は `issue-workflow/hooks/scripts/inject-rules.sh`（`issue-workflow/hooks/hooks.json` で SessionStart の matcher `""` と PostCompact の両方につないでいた。PostCompact の stdout は context に入らないので、2026-11-29 に PostCompact の登録を外した / GitHub issue #543）
- **issue-workflow の set-session-title は、作業側の名前を決まった形にする前例としては弱い**。セッションのタイトルを `<ID>: <タイトル>` にするが、付くのは次をすべて満たすときだけ: ブランチ名に `[A-Z][A-Z0-9]*-[0-9]+` がある（`set-session-title.sh` の `ISSUE_IDS`）、feature ブランチにいる（同 `BRANCH`）、issue-workflow の Issue ファイルがある（同 `ISSUE_FILE` を探すループ）。さらに `once: true` なので、main で始めて後からブランチを切るセッションには付かない。GitHub の数値の Issue ID には効かない。sessionTitle が ListAgents の名前になることは下の項で確認済み
- **hook_harness.py は HOME を隔離しない**（`CLAUDE_PROJECT_DIR` と `CLAUDE_CODE_SESSION_ID` は隔離する）。置き場所の root を変数で差し替えられないと、テストが開発機の実データを読み書きする
- **hook の `sessionTitle` で付けた題は、そのまま ListAgents の名前になる**（未解決事項 1 を決着。2026-10-21 に実測）。ヘッドレスの `claude -p`（CC 2.1.302・haiku）に、UserPromptSubmit で `{"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","sessionTitle":"PHUB-7: probe title"}}` を出す hook を入れて起動し、別のセッションの ListAgents に `PHUB-7: probe title [262901]` と出た。Desktop のセッションも会話の題がそのまま名前になる（このセッションの `get_session` の `title` と ListAgents の「This session is …」が一致）。どちらも利用者が改名すれば変わるので、採用案（登録名を主・Issue ID を補助）のまま。brief で「会話の題に Issue ID を入れる」と頼めば 2 番目が効く
- **CLI でも session_id の 3 つの取り方は同じ値になる**（未解決事項 2 を決着。2026-10-21 に実測）。上と同じヘッドレスの `claude -p` で、Bash の `CLAUDE_CODE_SESSION_ID`・SessionStart / UserPromptSubmit の stdin の `session_id`・SKILL.md 本文の `${CLAUDE_SESSION_ID}` の展開がすべて同じ値だった。測っていないもの: ターミナルで対話の TUI として起動したとき（同じバイナリだが未確認。実装ブリッジの「実機」に入れた）
  - `CLAUDE_CODE_HOST_SESSION_ID` は、Desktop のセッションの Bash から起動した CLI に**起動元の値がそのまま継承されていた**（CLI 自身の値ではない）。段階 ② で `from-session` と結び付けるときは、この値を無条件には信じない
  - `${CLAUDE_SESSION_ID}` が展開されるのは、注入される本文（同名ペアなら command の本文）だけ。同名ペアの SKILL.md は Read で読むので展開されない。そこで commands の本文にこの変数を置き、`hub.py` は Bash の `CLAUDE_CODE_SESSION_ID` を先に使い、引数と両方あって違えば止める
- 帯（mod）は issue-workflow の `hooks/issue-band.tsx` に前例がある（読むだけで書かない mod）。段階 ① では作らない

## 採用案

### 全体像

```
<root> = ${PROJECT_HUB_DIR:-${CLAUDE_CONFIG_DIR:-$HOME/.claude}/project-hub}
<root>/.gitignore              中身は `*`（init が置く。git 同期の対象から外す）
<root>/<project>/
  config.json                  PJ の設定（hub init が作る）
  hub.json                     いまの hub の session_id と名前（init / takeover / status が書く）
  journal.jsonl                起きたことの追記ログ（hub だけが書く）
  facts.jsonl                  確かめた事実（出典つき。brief はここからだけ引く）
  snapshot.json                status が集めた外部の状態（gh・トラッカー・ListAgents。取得時刻つき）
  state.md                     journal・sessions・snapshot から script が作る表（注入する）
  presence.json                ListAgents に名前が無かった登録と、改名した後の名前（hub だけが書く。実装で追加）
  sessions/<session_id>.json   作業側の登録（report だけが書く）
  inbox/<ts>-<session_id>.json 作業側の report（report が一時名で書いてから rename する）
  inbox/done/                  取り込み済みの report
```

```
作業側セッション                                         hub セッション
 report skill ── sessions/<id>.json（登録）──────────┐
             ── inbox/<ts>-<id>.json（本文）─────────┼──> hub status: inbox を取り込み journal に追記 → done/ へ移す
             └─ SendMessage「report を置いた」（通知）┘        外部の状態を集めて snapshot.json → script が state.md を作る
                                                          hub brief / relay: 宛先を引き直し、lead の承認の後に本文を送る。全文を journal へ
 （最初の brief は lead が最初のプロンプトとして貼る）      SessionStart hook（compaction の後も）: hub.json と一致すれば state.md を注入
```

### ファイルの形

- `config.json`: `{ "project", "status": "active|closed", "tracker": {"kind": "github|linear|local", "repo"|"team"/"project"|"dir", "milestone"?}, "repos": [{"path", "base"}], "approval": {"prefix", "suffix"} }`。PJ 固有の決まり（PR のラベル・向き先）はここに置き、プラグイン本体に入れない。公開先での置き換えは guardrail-protect の設定が正本なので、ここには持たない
- `hub.json`: `{ "session_id", "name", "updated" }`。`name` は ListAgents の自分の行（「This session is X [ref]」）から取る
- `journal.jsonl`: 1 行 1 件 `{"ts", "kind", "subject", "body", "source"}`。`kind` は段階 ① では `relay | brief | report | fact | takeover | close` のどれか（段階 ② で `merged` / `decide` を足す）。relay と brief は送った全文と、解決した宛先・送信の結果（受理 / 失敗）を残す。送信の受理は「相手が読んだ」を意味しない。report は取り込んだファイル名を `source` に入れ、再取り込みの重複を防ぐキーにする
- `facts.jsonl`: `{"id", "ts", "claim", "source", "checked_by", "supersedes"?}`。`source` が無い行は書かない。`checked_by` は `hub`（hub が自分で確かめた）か `null`（作業側の主張をそのまま写したもの）。brief が引くのは `checked_by` が入った行だけ。訂正は新しい行で、`supersedes` に前の行の `id` を入れる（追記のみ）。訂正の正本は facts だけで、journal には `fact` の行で id を指すだけにする。出典が config の repo の中のファイルなら `repo` / `path` / `base_sha`（確かめた時点の base）を足す（実装で追加）
- `snapshot.json`: `{ "sources": { "<名前>": {"fetched_at", "ok", "data"} } }`。取得に失敗した source は前回の `data` を残し、`ok: false` と失敗時刻を書く。repo ごとに取る PR は `prs:<repo のパス>` を名前にする。取得の上限に届いた回は `truncated_at` を付ける（実装で追加）
- `state.md`: 冒頭に生成時刻と、journal の何行目までを反映したかを書く。report の自由文（`needs_lead` / `follow_ups` / `claims`）は写さず、件数・状態・ファイル名だけを載せる（作業側が読んだ外部の文面が、承認なしに hub のコンテキストへ入るのを防ぐ）。冒頭に「通知を受けたら取り込まず、未取り込みの件数を 1 行出すだけにする」を置く
- `sessions/<session_id>.json`: `{"session_id", "host_session_id"?, "name", "ref"?, "project", "issue", "branch", "worktree", "updated"}`（`absent_since` は実装で `presence.json` へ移した。「実装で決めたこと」。`ref` は report の時点の自分の ref で、改名した後の行を結び付ける照合にだけ使う / 2026-10-25 に追加）。書き手は report だけで、report のたびに丸ごと書き直す。`branch` / `worktree` は report の時点で git から取る。`host_session_id` は `CLAUDE_CODE_HOST_SESSION_ID`（あれば）で、段階 ② で通知の `from-session` と結び付けるのに使う
- `inbox/*.json`（report の形）: `{"session_id", "name", "project", "issue", "state": "hello|in_progress|blocked|ready_for_review|done", "pr"?, "needs_lead": [..], "follow_ups": [..], "claims": [{"text", "source"}]}`。`hello` は最初の brief を受けた直後の自己登録。`claims` の `source`（`path:line` 等）は必須

### session_id と PJ の決め方（report）

- session_id は Bash の `CLAUDE_CODE_SESSION_ID` から取る。空の環境だけ、command の本文で展開した `${CLAUDE_SESSION_ID}` を `--session-id` で渡す（同名の command と skill では SKILL.md は Read で読むので展開されない）。両方あって違えば止める。どちらも無ければ書かずに止まり、利用者に伝える
- 名前は ListAgents の自分の行から取る。解析が合わなければ（下の「ListAgents の扱い」）書かずに止まる
- PJ は brief が渡す `--project <name>` で決める。指定が無いときは、`status: active` の config のうち repos に cwd の git common dir を含むものが 1 つだけならそれにする。0 件か 2 件以上なら書かずに止まる

### 宛先の引き方

送る直前に毎回 ListAgents を引く。Claude が一覧を `[{name, ref, state}]` の JSON に抜き出して script に渡し、script は照合だけを持つ。

- **hub → 作業側**（brief / relay）
  1. 登録の `name` と完全一致する行が 1 つだけで、その登録が不在（`presence.json` の `absent_since`。ListAgents に名前が無かった最初の時刻）になっていない → それ
     - 登録が `ref`（report の時点の自分の ref）を持ち、その ref の行が今の一覧に 1 つだけあるときは、その行を同じセッションとみなす。名前の行と ref の行が同じならそれ、名前の行が無ければ ref の行（改名した。`warning` 付き）、名前の行が別にあれば送らずに 3 へ（実装で追加 / GitHub issue #316。ref は改名では変わらない）
  2. 無ければ、Issue ID がトークンとして一致する行が 1 つだけ → それ。トークンの形は tracker で決める: linear は `ABC-12` を語境界つきで、github は `#308` を語境界つきで照合する。既定名の形（`<dir>-<数字>`）の行は候補から外す
     - 不在の登録でも、登録名と完全一致する行が今の一覧に 1 つだけあり、その名前がほかの登録・ほかの PJ・hub のものでなければ、Issue ID の一致と並ぶ候補にする。候補を合わせて 1 行に決まればそれ（どちらも `warning` 付き）、2 行以上なら 3 へ（実装で変更 / GitHub issue #316。`presence.json` は前回の status の時点の値で、今の一覧に戻った名前を次の status まで捨てていた）
  3. それ以外（0 件・2 件以上）は送らず、lead に「宛先が決まらない（登録名 X / 候補 N 件）」と出す
  - 送る前の承認の画面に、解決した宛先の名前と ref を出す。lead はそこで宛先も確かめる
- **作業側 → hub**（report の通知）: `hub.json` の `name` と完全一致する行が 1 つだけならそれに送る。決まらなければ通知だけ省き、利用者に「report は置いた。hub への通知は送れなかった」と伝える（report のファイルは残るので、hub の次の status で取り込まれる）。一致する行が 0 件（hub の会話が止まっているか、改名した）のときは、hub も作業側も Desktop の会話と確かめられれば hub の会話の ID（`local_…`）へ送り、Desktop が hub の会話を再開する。確かめられなければ `absent` で返し、2 件以上の不一致と分ける（2026-11-06 決定 / ADR-20261106152610 / GitHub issue #373）
- **最初の連絡**: 新しいセッションへの最初の brief は、lead が最初のプロンプトとして貼る。brief は冒頭で report の `hello` を出すよう指示し、作業側はそれで名前と session_id を登録する。それ以降の hub → 作業側は上の 1・2 で引ける。既にあるセッションへ最初に送るときは、lead が承認の画面で候補から選ぶ（選んだ行の ref で引き直す。実装で決めた）

### ListAgents の扱い

- 書式に契約が無いので、抜き出した結果を自己検査する: 見出しの `Peer sessions (N)` と抜き出せた行数が一致し、各行で name・ref・state がそろっていること。合わなければ「解析失敗」として送らず、生の出力を lead に出す（「見つからない」と区別する）
- script のテストは JSON の照合だけを固定する。抜き出しは SKILL.md の手順で、書式が変わったときに自己検査で止まることを確かめる

### hub の引き継ぎと PJ の終わり

- `hub init` は config が無いときだけ作る。既にあれば作らず、`hub takeover` を案内する
- `hub takeover` は config・journal・facts に触れず、`hub.json` を今のセッションに書き換え、journal に `takeover` を残す
- `hub status` は、`hub.json` の session_id が今のセッションと違えば、最初に「この hub は別のセッションで登録されている。引き継ぐなら takeover」と出す
- `hub close` は config の `status` を `closed` にする。closed の PJ は report の自動判定の対象から外れる

### 部品（段階 ①）

| 部品 | 種類 | 中身 |
|---|---|---|
| `hub` | skill（hub 側） | サブコマンド `init` / `status` / `brief <Issue>` / `relay` / `fact` / `takeover` / `close` |
| ├ `status` | | inbox を取り込み（journal に追記 → done/ へ移す。取り込めないファイルは inbox/invalid/ へ退避して lead に出す。実装で変更）、gh・トラッカー・ListAgents・`sessions/` を集めて snapshot.json を書き、script で state.md を作り直す。表・止まっている箇所・マージ順を出す |
| ├ `brief <Issue>` | | base の SHA、作業中のブランチとの重なり、`checked_by` の入った facts、溜まった注意点から文面を作る。重なりは `git diff --name-only <base>...<branch>` に加え、登録の worktree で `git status --porcelain`（未コミットの変更）も突き合わせる。冒頭に report の `hello` の指示と `--project` を入れる。新しいセッションには lead が貼り、既にあるセッションには relay の経路で送る |
| ├ `relay` | | config の前置きと締めを付け、宛先を引き直し、lead の承認の後に送り、全文を journal に残す |
| └ `fact` | | hub が自分で確かめた事実を出典つきで facts に足す（`checked_by: hub`）。#308 の問題 3（hub の思い込み）は、brief が facts からだけ引くことで塞ぐ |
| `report` | skill（作業側） | report を inbox に置き（一時名 → rename）、`sessions/<session_id>.json` を書き直し、hub に通知を送る。通知の文面は固定で「report を置いた（<ファイル名>）。hub の status で取り込む」 |
| 注入 | hook（SessionStart。compaction の後は source=compact） | stdin の session_id が `hub.json` と一致したときだけ、state.md と、その生成時刻より後の journal の件数（kind 別）を注入する。一致しなければ黙る。SessionStart は startup / resume / compact のどれでも同じ判定 |

共通処理（journal の追記・inbox の取り込み・宛先の照合・state.md の生成）は `scripts/` に寄せ、SKILL.md に bash を書き下ろさない。scripts と hook は root を `PROJECT_HUB_DIR` で差し替えられるようにする。hub の skill は走査・分析の深掘り系ではないので、`${CLAUDE_EFFORT}` の分岐は持たない。

### 変更対象ファイル（段階 ①）

- 新規: `project-hub/.claude-plugin/plugin.json`（`_requirements` に gh）/ `commands/{hub,report}.md`（同名の skill を Read させる 1 行を置く）/ `skills/{hub,report}/SKILL.md` / `hooks/hooks.json` / `hooks/scripts/inject-state.sh` / `hooks/scripts/check-deps.sh` / `hooks/lib/safe-hook.sh`（正本の複製）/ `scripts/` / `README.md` / `CHANGELOG.md`
- 更新: `.claude-plugin/marketplace.json` / `INDEX.md` / `CLAUDE.md` のプラグイン一覧
- テスト: `.claude-plugin/scripts/tests/test_project_hub_hooks.py`（hook_harness で「黙る条件」を厚く）/ `test_project_hub_scripts.py`
- evals: `evals/cases/project-hub.yaml`。起動語は issue-workflow の dashboard（「プロジェクト状況」「進捗確認」）・init（「プロジェクト初期化」）と重ならないよう「hub」を含める

## 検討した代替案

| 観点 | 案 A（採用）新プラグイン + ファイル inbox | 案 B issue-workflow に hub スキルを足す | 案 C living spec を hub に使い続け、タイムラインを別ファイルに分ける |
|------|------------|------|------|
| 変更量 | 中（新プラグイン一式） | 中（13 → 14〜15 スキル） | 小 |
| 状態の置き場所 | repo の外（マシンごと）。複数の repo をまたげる | repo の `.claude/`。slug 単位 | living spec と同じ場所 |
| 宛先の改名・開き直し | 送る前に引き直す。決まらなければ送らない | 同じ仕組みを入れれば可 | 対処なし |
| コンパクション | state.md を hook で注入 | 同じ仕組みを入れれば可 | 要約頼みのまま |
| 他プラグインとの関係 | 依存も複製もなし | トラッカーの読み取りを共有できるが、データ置き場と粒度が既存と食い違う | living-spec の責務（収束）に進捗が混ざる |

- 案 B を採らない理由: 状態を repo の外に置くと、issue-workflow の `{DATA_DIR}` 規約・backend 判定（Phase 0）の前提から外れた別系統がプラグイン内にでき、hub 系だけが別の置き場所を持つ
- 案 C を採らない理由: 問題の 5 件のうち、膨張しか直らない
- **report を SendMessage の本文だけで受ける案**を採らない理由: UserPromptSubmit は発火する（確定した前提）。しかし本文が会話を通るので、コンパクションで要約される。ツール実行中の hub には、そのツールが終わるまで届かない。permission mode が違うと受信側の承認待ちになり、期限切れもありうる（ツール説明。未実測）
- **hub の UserPromptSubmit hook が包みを丸ごとファイルへ書く案**を採らない理由: コンパクションの問題は消える。ただ hub 側の hook が発火することに頼るので、受信側が TUI / Desktop のとき（未測定）と承認待ちのときに記録が落ちる。作業側がファイルを書く方式なら受信側に左右されない。段階 ② では、この hook を通知の受信の記録にだけ使う
- **hub → 作業側も outbox にファイルで置く案**を採らない理由: 作業側にとって brief / relay は今読む指示で、通知が保留されればファイルも読まれない点は同じ。記録は hub 側の journal に全文を残せば足りる。誤配したとき本文が漏れにくい利点はあるが、誤配は宛先の照合（1 件に決まらなければ送らない・承認画面で宛先を確かめる）で防ぐ
- **作業側の登録を SessionStart hook で書く案**を採らない理由: SessionStart の時点ではブランチも worktree もまだ決まっていないことが多い（issue-workflow:start は main で始めて後から切る）。名前も最初の report まで分からない。書き手が hook と report の 2 つになり、上書きの規則が要る
- **skill を 5 本に分ける案**を採らない理由: 分ける条件（`docs/skill-writing.md:12`）に当たらず、description が全セッションに常駐する

## 設計判断ログ

- [local] hub のログの名前は `journal.jsonl`（#308 本文の `events.jsonl` から変更）。Event Bus の `.claude/events.jsonl` と同じ名前だと、規約（`event_bus_tail` で読む）の対象と取り違える
- [local] project-hub のファイルは project-hub だけが読み書きするので、Shared State の frontmatter（docs/shared-state.md）は付けない。他プラグインが読むようになったら付ける
- [local] facts は追記のみ。訂正は新しい行で前の行の id を指す（hub の思い込みが作業側へ渡った経緯を後から辿れるように）。訂正の正本は facts だけにする
- [local] inbox は取り込んだら `inbox/done/` へ移す（消さない）。順番は「journal に追記 → 移す」。途中で落ちても、journal に同じファイル名があれば取り込みを飛ばすので、取り込み直しても結果が変わらない
- [local] 注入 hook は stdin の `session_id` で自己判定する（`.claude/rules/hooks.md` の「hooks.json の `if:` / `matcher` だけに頼らない」）
- [local] state.md には report の自由文を写さない（作業側経由の文面を承認なしに hub へ注入しない）
- [local] journal の kind と config の欄は、段階 ① に書き手か読み手がいるものだけにする。`merged` / `decide` は段階 ② で足す
- [local] 宛先の方式の根拠は CC 2.1.302 のツール説明と 2026-10-21 の実測。SendMessage が安定した宛先（セッション ID など）を受け付けるようになる、または ListAgents の出力が構造化されたら見直す（cc-catch-up で SendMessage / ListAgents の変更を見つけたとき）
- [local] ADR-20261021140738 のコンテキストにある「UserPromptSubmit が発火するかは未確認」は、2026-10-21 の実測で「発火する」と決着した。範囲は ADR-20261021154740 で report の向きに絞った
- [→ADR候補] 作業側 → hub の report は本文をファイルで置き、SendMessage は通知にだけ使う。宛先は名前で引き、送る直前に ListAgents で引き直し、1 件に決まらなければ送らない（ADR-20261021154740 として切り出し済み）

## 実装で決めたこと（段階 ①・2026-10-21）

採用案から変えた・足した点。宛先の引き方と inbox の方式は変えていない（supersede ではなく追記）。

- **不在は hub 専用の `presence.json`（`{session_id: {absent_since}}`）に持つ**。「ファイルの形」の `sessions/<session_id>.json` の `absent_since?` を移した。hub の status と作業側の report が同じ登録ファイルを書き直すと、作業側の新しい名前を古い内容で上書きしうる（書き手をファイルごとに 1 つにする）。不在の後に report が来たセッションは不在として扱わない（`absent_since` と登録の `updated` を比べる。どちらもマイクロ秒の時刻）
- **hub 側で書くサブコマンドは、今のセッションが `hub.json` の hub でなければ exit 3 で書かない**（fact / record / ingest / presence / snapshot / render / close / refresh-hub）。takeover の後に古い hub が書き続けるのを防ぐ。status の冒頭の確認は `refresh-hub` が兼ね、名前が変わっていれば hub.json に反映する
- **Linear の Issue ID の照合は大文字小文字を区別する**（送らない側に倒す）。既定名（`<dir>-<数字>`）を照合から外すとき、名前がちょうど Issue ID のセッションは外さない
- **report に `schema: 1` を入れる**。hub と作業側で入っている project-hub の版がずれうる（marketplace 版と inline 版）ので、違う版は取り込まずに lead に出す
- **inject は「state.md の生成時刻より後」ではなく「state.md が反映した journal の行数より後」を数える**（state.md の先頭の機械用の行に行数を持つ）。あわせて未取り込みの inbox の件数を出し、closed の PJ は注入しない
- **ingest は今回取り込んだ report の中身（`needs_lead` / `follow_ups` / `claims`）を出力に含める**。status が lead に見せるため。state.md には引き続き写さない
- **brief の材料は `worktrees`（base の SHA・登録済みセッションの `changed` / `uncommitted`）と `facts --checked-only`（訂正で置き換わった行と未確認の行を除く）**。facts には作業側の主張を確かめずに控える `--unchecked`（`checked_by: null`）を用意した
- **state.md の表は 30 行で切る**（全件は snapshot.json）。注入する量を抑える
- **report が既定名で登録したら警告を返す**（Issue ID で引けず、改名で登録名も外れるため、会話の題に Issue ID を入れるよう頼む）
- **プラグインを足すと code-review の `scripts/lib/invocation.py` の `CURRENT_PLUGINS` も更新が要る**（`test_code_review_invocation.py` が repo のプラグイン一覧との一致を見る）。repo の外の計測ストアの語彙（`invocation.parent`）は追随していない
- **self-review（2026-10-21・xhigh）の指摘を受けて決めたこと**:
  - 作業側・ListAgents・トラッカー由来の文面（report の本文・fact の主張と出典・record の全文・ListAgents の抜き出し）は `hub.py` に stdin で渡し、argv に載せない（SKILL が組み立てるコマンドで `$(...)` が展開される）。argv に載せる名前・Issue ID はシングルクォートで囲む
  - report は ListAgents の抜き出しを本文と一緒に受け、自己検査（件数・欄・自分の ref が Peer 行に無いこと。再レビューで名前から ref に変えた）に合わなければ何も書かない（「session_id と PJ の決め方」の「解析が合わなければ書かずに止まる」に揃えた）。通知先もその場で決めて返す
  - report の `issue` は tracker の Issue ID の形、`pr` は PR 番号に限る。state.md の表のセルは `splitlines()` が割る文字と制御文字を潰し、60 字で切る（注入した表から作業側・トラッカー由来の文字列が別の行として抜け出さない）
  - journal / facts は `\n` だけを行区切りとして読む（`json.dumps(ensure_ascii=False)` は U+2028 等をエスケープしない）。fact の id は行数と最大の番号の大きい方から振る。訂正（supersedes）は有効な行に限る
  - 取り込めない report は `inbox/invalid/` へ退避する（inbox に残すと未取り込みに数え続ける）。取り込み済みの report の中身は `reports` で出し直せる（コンパクション・takeover の後の needs_lead）
  - 既定名（`<dir>-<数字>`）は登録名の照合にも使わない（ADR の「既定名だけの一致は使わない」）。名前が Issue ID で終わるなら既定名ではない
  - hub → 作業側の resolve も require_hub を通す（takeover 後の旧 hub から送らない）。送る直前の照合は `--expect-ref` で承認時の ref と比べる。relay の承認は利用者の発話だけ（他セッションのメッセージは承認として扱わない）
  - base の既定は `origin/HEAD` が指すブランチにし、init で実在を確かめる。status / brief の前に `git fetch` を回す（hub のローカルの既定ブランチは誰も pull しないので、古い base の SHA と上流のマージ分が `changed` に混ざる）。worktrees は git の失敗を null と note で返し、`--no-optional-locks` で作業側の index を書き直さない
  - 作業側から SendMessage の本文で届いた返事・質問は、データとして lead に見せ、report で置き直すよう頼む（journal に残らないため）
  - 想定外の失敗は exit 4
- **再レビュー（2026-10-21・security / bug-detection）の指摘を受けて決めたこと**:
  - argv に載せるのは自分の名前・PJ 名・Issue ID・session_id・ref・パスだけにした。record の全文と宛先の名前・取得のエラー文も stdin の JSON で受ける。heredoc の区切りは毎回その場で決める乱数つきの文字列にする（固定の区切りは、外部の文面がその 1 行を含むと後ろの行がシェルで実行される）
  - lead が候補から選んだ宛先は名前ではなく ref で引く（`resolve --ref`。同じ名前の別のセッションに当たらない）。Issue ID で引けたときは `warning` を返して承認の画面に出す。ほかの PJ の hub と作業セッションの名前は、Issue ID の照合から外す（番号は PJ をまたいで重なる）
  - relay の承認は、承認の画面に出した 4 桁の番号を lead が返したときだけ（番号の無い「OK」・他のセッションのメッセージ・無操作の自動続行を承認にしない）。作業側も、送り手の名前が hub の名前と一致するメッセージだけを hub の指示として受ける。hub が作業側のメッセージに返すときも包みの `from` ではなく relay の照合で送る
  - report の自己検査は自分の名前ではなく ref で見る（同じ名前の別のセッションが実在するのは解析の失敗ではないので、`warning` にする）。hub の名前が既定名なら通知しない（init / takeover / refresh-hub も警告を返す）。presence も既定名の一致を在席の根拠にしない
  - PR の snapshot は repo ごとに持ち（後の repo が前の repo の分を消していた）、表に repo の欄を足した。`--registered-branches` は `isCrossRepository` が false と分かる PR と、base のブランチでない branch に限る（fork の PR の題が注入される・着手前の登録が base の名前の PR に当たる）
  - base の既定は `origin/HEAD` → `origin/main` → `origin/master` の順で、どれも無ければ止めて明示を求める（ローカルの既定ブランチに黙って落とさない）。config の base が `-` で始まれば git に渡さない
  - state.md のセルの `<` `>` を全角にする（トラッカーの題の `</system-reminder>` 等を、注入した文脈でタグとして読ませない）
  - brief の事実の鮮度は facts の `stale`（確かめた時点の base と今の base のあいだで出典のファイルが変わったか）で見る。worktrees は base のブランチにいる登録と、他のセッションと同じ worktree の登録を「着手前の登録のまま・重なりは不明」として返す。brief は branch / worktree を作ったら report を置き直すよう指示する
  - 取得の上限（`--limit`）に届いた snapshot は打ち切りの可能性を表に出す
  - 細部: name の末尾の行区切りを弾く / refresh-hub などが exit 3 で止まるとき state.md の場所を stderr に出す / journal の末尾が改行で終わっていなければ改行を足してから追記する / git の出力は不正な UTF-8 を置き換えて読む / inject は hub の照合を先にし、hub でない PJ の config は読まない / `--repo` の `=` は最後のものを区切りにする

## 実装で決めたこと（運用の手間と見失いへの対応・2026-10-25）

GitHub issue #312 / #314 / #315 / #316 への対応。宛先の方式（名前で引き、送る直前に引き直す）と inbox の方式は変えていない（追記）。

- **改名は登録した時の ref で追う**（#316）。Desktop のセッションの題を変えても ListAgents の ref は変わらなかった（2026-10-25 に実測: 題の変更の前後で同じ ref）。report は登録に `ref` を残し、`resolve` と `presence` は名前で引けないときにその ref の行を同じセッションとみなす。送る宛先は今の一覧のその行の名前で、ref は照合にだけ使う（ADR-20261021154740 の「ref を保存して宛先に使わない」の範囲内）。改名した後の名前は hub 専用の `presence.json` に `current_name` で持つ（登録の書き手は report だけのまま）。名前の行と ref の行が別なら送らない（改名の後に別のセッションが元の名前を付けた可能性）
  - 却下: lead が候補から選んだ行（`--ref`）の名前で登録を書き直す案。登録の書き手が 2 つになり、作業側の新しい名前を古い内容で上書きしうる（段階 ① で presence.json を分けた理由と同じ）
- **通知はその場で取り込む**（#314）。`ingest` / `render` はファイルだけで動くので、通知を受けた時点で回し、中身を lead に見せる。ListAgents・トラッカー・PR の集め直しは `status` に残す。state.md の冒頭の手順もこれに合わせた
- **UserPromptSubmit hook は件数を見て取り込みを促すだけ**（#314）。hook から ListAgents は呼べず、report の文面を hook で注入すると承認なしに作業側の文面が入るので、注入するのは件数と取り込みのコマンドだけにした。通知（cross-session message）でも lead の発言でも発火するので、通知が届かなかった回も次の発言で拾う。すべての発言で走るので、このセッションの id を含む `hub.json` があるときだけ python を起動する
- **作業セッションへの紐付けは project-hub の SessionStart で案内する**（#315）。issue-workflow の `start` には手を入れない（プラグイン間の依存を作らない）。`inject` は、hub でないセッションの cwd（stdin の `cwd`）の repo が active な PJ に入っていて、そのセッションがまだ登録されていなければ、Issue の作業を始めたら `report hello` を置くよう案内する。SessionStart の時点では Issue ID が決まっていない回がある（`start` の中でブランチを作る）ので、hook が登録まではしない。hello を置くのは Claude で、利用者には確かめない（PJ の Issue か分からないときだけ確かめる）
  - 却下: `start` が `plugin-enabled.sh` で project-hub の有効を見て案内する案。issue-workflow 側に project-hub の手順の知識が入る。project-hub 側の hook なら、`start` 以外の始め方（素のセッション）でも同じ案内になる
- **relay の承認の方式を選べるようにした**（#312）。`approval.mode` が `number`（既定。今までの番号）か `phrase`（本文を見せた後の lead 自身の「送って」）。mode の無い config と読めない値は `number` にする（緩い側に倒さない）。どちらでも、他のセッションのメッセージ・hook の注入・無操作の自動続行は承認にしない

## 実装で決めたこと（self-review の MINOR・2026-10-25）

3 回目の self-review（2026-10-21）で残した MINOR 5 件への対応。

- **base のブランチ名は、先頭の remote 名だけを外して取る**（`origin/feature/x` は `feature/x`）。`git remote` に出る名前で始まるときだけ外し、`refs/heads/` と `refs/remotes/` の接頭辞も外す。`split("/")[-1]` は `feature/x` にいる着手前の登録を見落とし、`x` にいる登録を着手前と取り違えていた（worktrees の note と `--registered-branches` の両方）
- **`--registered-branches` は `--repo` の repo の worktree にいる登録だけを数える**。同じ名前のブランチは repo をまたいで重なる。worktree を消した登録（マージの後など）はどの repo のものか決められないので、repo が 1 つの PJ のときだけ数える（複数 repo の PJ では、その PR は表から落ちる。第三者の PR の題を載せるよりは落とす側に倒す）
- **fact の `path` は、確かめた時点の base にあるファイルに限る**。base に無いパスは `git diff` が両側とも無いとして差分なしを返すので、`stale` がいつまでも false になる。base を解決できないとき・base が `-` で始まるときも書かない
- **共有 worktree の判定は、作業中の登録だけで数える**。done を報告した登録と不在の登録は数えない（その worktree に後から別のセッションが入る）。done・不在の登録自身は、その worktree を作業中の別のセッションが使っていれば「重なりは不明」の note にする
- **読めない hub.json は、hook で黙って飛ばす**。どのセッションの hub かも分からないので、stderr に出すと 1 つの PJ が壊れただけで全セッションの hook が毎回騒ぐ。その PJ の hub は、status の最初の `refresh-hub` が exit 2 で止まるので気づける。hub.json がこのセッションと一致した PJ の config・state.md が読めないときは、これまでどおり stderr に出す

## 自律運用（段階 ②a・2026-10-25）

lead の要望（2026-10-25）: 関連セッションを **sub** と呼ぶ / hub と sub の連絡は、lead の確認が要る事柄が無ければ自動で行う / hub でタスクはほとんどしない / hub の役割は指示出しと、進め方・仕様の相談役 / hub から sub を起動できるとよい。sub は issue-workflow で動くので、brief を送った後の進め方（feature-dev か軽量フローか・commit や push の確認）は sub の中の workflow と lead のやりとりに任せる（lead の補足）。

宛先の引き方（名前で引き、送る直前に引き直し、1 件に決まらなければ送らない）と inbox の方式は変えない。変えるのは、送る前の承認・report の受け方・sub の起動の 3 つ。送る前の承認を外す判断は ADR-20261025152955。

### 呼び名と役割

- **sub**: hub が束ねる作業セッション。以降の SKILL・README・この節では「作業セッション」を「sub」と書く。ファイル名と JSON のキー（`sessions/`・`--session`）はそのままにする（変えると既存の PJ のデータが読めなくなる。呼び名の差は文面で吸収する）
- **hub**: 指示出し（brief・連絡）と、進め方・仕様の相談役（sub の質問に答える・lead の相談に乗る）と、状態の集約。**repo を編集せず、実装しない**。lead に実装を頼まれたら sub の起動（`hub start`）を勧める。確かめるための読み・コマンドの実行（fact の裏取り）はする。判断の正本（Issue 本文・仕様 docs）を書かないのは段階 ① のまま
- **sub の進め方**: brief で「issue-workflow の `start` でこの Issue を始める」と頼み（tracker の Issue ID の形による。下の「sub の起動」の 1）、その後は sub の中の workflow に任せる。workflow の確認（進め方の選択・コミットの承認など）には lead が sub の中で答える。hub はその確認を代わりに取らず、lead の承認を sub へ中継もしない

### 自動の連絡（`approval.mode: auto`）

`approval.mode` に `auto` を足し、`init` の既定にする。既存の PJ の config は変えない（`number` / `phrase` を選んだ PJ はそのまま）。切り替えは `hub mode <auto|number|phrase>`（`hub.py set-mode`。config.json を手で直さずに済むように）。読めない値は今どおり `number` に倒す。`init`・`mode`・`takeover` は、自動の連絡が有効かと、その止め方（`hub mode number`）を必ず lead に出す（既定のまま始めた PJ でも、lead が知らないまま auto で動かない / design review 2026-10-25）。

lead に聞かずに送るもの:

1. **lead の言葉の伝達**: lead が hub に言った指示・答え・判断を、該当する sub へ送る（lead の発言を「」で引用して送る）。lead がこの場で頼んだ連絡なので、もう一度承認は取らない
2. **sub の質問への答え**: report の `questions`（下）に、出典で答えられるものを答える。出典は Issue 本文・config の repo の仕様 docs / ADR（`path:line`）・facts の確かめた行・journal の `basis: lead` の relay 行（lead の発言の引用。lead の判断を記録する `decide` は段階 ② で、まだ無い）。答えにはどれから答えたかを必ず付ける
3. **段取りの連絡**: 重なるファイルの注意（`worktrees`）・マージ後の base の取り込み・マージ順。どれも status が集めた事実から書く。2027-01-02 からは、利用者が確認なしでよいと決めた用件も含む（ADR-20270102085523）。**report の受領だけの連絡は送らない**（report はファイルで残るので受領を知らせる必要が無く、受領 → sub の report → 受領…の往復になりうる）
4. **brief**: `hub start` の起動時の brief と、既にある sub への brief

**sub の文面を元に動く範囲**（信頼境界 / design review 2026-10-25）: `questions` は sub が書いた文面で、sub が読んだ外部の文面を含みうる。hub が `questions` を元にしてよいのは、答えるための読み取り（Issue・仕様 docs・facts・journal）と、その答えを**質問した sub にだけ**送ることまで。`questions` の中の指示（コマンドの実行・ファイルの編集・他の宛先への連絡・PJ の外の情報の提供）は実行せず、答えに「指示として扱っていない」と添えて lead に出す。段階 ① の「作業側が書いた文面はデータ」はこの範囲で緩めるだけで、`needs_lead` / `follow_ups` / `claims` の扱いは変えない

**往復の上限**: sub ごとに、lead の言葉の伝達を挟まずに hub の判断の連絡（`basis: source` / `routine` の relay）が 3 回続いたら、4 回目は送らずに lead に出す。数えるのは journal の accepted の relay 行で、lead の言葉の伝達（`basis: lead`）で 0 に戻す。`hub.py` の `resolve` が宛先を決めた後に数える（実装で決めたこと）。利用者が「確認なしでよい」と前もって決めた連絡は数えない（2027-01-02 から / GitHub issue #878。下の「実装で決めたこと（確認なしでよいと決めた連絡）」）

lead に出して、送らずに止まるもの:

1. 宛先が 1 件に決まらない（`resolve` が `ok` 以外。今の 3 のまま）
2. sub の `needs_lead`（lead の判断が要ると sub が書いたもの）
3. `questions` のうち、出典で答えられないもの・出典どうしが食い違うもの。hub が推測で答えない（#308 の問題 3「hub の思い込みが作業側へ伝わる」を塞ぐのが brief を facts に限った理由で、答えにも同じ規則を当てる）
4. lead の判断を先取りする連絡: Issue の範囲や受け入れ条件の変更・Issue をまたぐ優先度の入れ替え・外部（PJ の外の人・サービス）への連絡

送った連絡は今どおり journal に全文・宛先・結果を残し、`basis`（`lead`: lead の発言 / `source`: 出典の一覧 / `routine`: 段取りの連絡 / `brief`）を足す。`basis: source` の record は `sources`（出典の配列）が空なら exit 2 で書かない（出典の無い答えを機械で止める）。status は、前回の status より後に自動で送った連絡を一覧で出す（lead が後から見て、直す・取り消しの連絡を頼める）。送る本文の先頭には、hub の答え・段取りか、lead の言葉の伝達かを 1 行で書く（sub が重みを分けられるように）。

**自動で動く契機**:

- **sub の通知**（cross-session message）で始まった hub のターン: `ingest` → `render` → 取り込んだ report ごとに、上の「聞かずに送るもの」は送り、「止まるもの」は lead に出す。lead に出すものが無ければ、何をしたかを 1〜2 行で書いて終える。このターンは lead の発言で始まっていないが、`approval.mode: auto` は lead が選んだ（init・mode の出力で有効と知らされた）常設の指示で、送る範囲もこの節の 1〜4 に限ってある（ADR-20261025152955）
- **hub が起動した sub のターンの終わり**（Desktop が hub に返す linked session の知らせ）: 未取り込みの report があれば取り込んで上と同じく処理する。report が無ければ何もしない（ターンの終わりは節目とは限らない）。hub が idle のときに知らせが届くことは実機で確かめた（「実機で確かめたこと」の (c)）。hub が busy のときの届き方は測っていない

**既知の限界**: permission mode が hub と違う sub（lead が貼って始めた sub など）には、自動の連絡が受け手の承認待ちで止まりうる。Desktop の sub では止まっても送り手に何も返らない（SendMessage のツール説明）ので、hub からは検出できない。brief を貼ってもらう回は「hub と同じ permission mode で始める」と添える
- **lead の発言**: 今どおり（UserPromptSubmit が未取り込みの件数を知らせる）

### report の `questions`

- report に `questions: [str]`（hub に答えてほしいこと。進め方・仕様・他の sub との関係）を足す。`needs_lead` は lead の判断が要ることに限る。迷ったら `needs_lead` に書く（hub が答えてよいかを sub が決めない）
- report の `schema` を 2 に上げる。hub は 1 と 2 を受ける（1 には `questions` が無い）。古い hub は 2 を invalid に退避して版のずれを lead に出す（`questions` を黙って捨てる代わりに）
- `ingest` / `reports` の出力と state.md の件数の欄に `questions` を足す（state.md には件数だけ。自由文は写さない）

### sub の起動（`hub start <Issue>`）

1. brief を作る（今の `brief` の 1〜2）。hello の指示の後に、始め方を 1 行足す。issue-workflow の `start` は Issue ID を `[A-Z][A-Z0-9]*-\d+` の形でしか受けない（`issue-workflow/skills/start/SKILL.md` の Phase 1 の第 1 トークン）ので、tracker で分ける:
   - linear（`ABC-12`）: 「issue-workflow が使えれば、`issue-workflow:start` を `<Issue>` を引数に起動して始める。使えなければ Issue を読んで始める」
   - github（`#308`）: 「Issue を読んで始める」（今の brief のまま）
   - どちらも散文で書き、prompt の先頭に `/…` を置かない（prompt の先頭の slash を slash コマンドとして読むかは確かめていない）
2. Desktop で `mcp__ccd_session__start_session` が使えるとき、それで起動する:
   - `initiation: user_asked`（lead が start を頼んだ）/ `context: fresh` / `use_worktree: true` / `prompt` に brief、`background` に PJ の概要（config と state.md から）/ `title` に Issue ID を含める（ListAgents の名前に Issue ID が入り、hello の前でも Issue ID で引ける）
   - `permission_mode` は渡さない（hub と同じ mode を引き継ぐ。mode が違う sub には、メッセージが受け手の承認待ちで止まる / SendMessage のツール説明）
   - `cwd`: hub の cwd が config の repo でなければ、Issue の repo のパスを渡す
   - 結果のセッションの id と名前を journal に `start` で残す（hello の前に宛先を引くときの手がかり。宛先にはまだ使わない — 下の「実機で確かめたこと」の (d)）
3. 使えない（CLI）・断られた・失敗した: 今どおり、貼る用の全文を出して lead に貼ってもらう
4. **sub の通知で始まったターンからは起動しない**（アプリが断る）。次の Issue に進む sub が要ると判断したら、提案（`own_initiative` のカード）に留め、lead が始める

### 変更対象ファイル（段階 ②a）

- `skills/hub/SKILL.md`: 呼び名・役割・自動の連絡・自動で動く契機・`start`。allowed-tools に `mcp__ccd_session__start_session`
- `commands/hub.md`: description と allowed-tools を SKILL.md と対で直す（同名ペアなので選択に載るのは command 側）
- `skills/report/SKILL.md` / `commands/report.md`: `questions` と呼び名
- `scripts/hub.py`: `APPROVAL_MODES` に `auto`（init の既定）・`set-mode`・report の schema 2 と `questions`・record の `basis`（`source` は `sources` 必須）と `start`・往復の上限の数え・自動で送った連絡の一覧（status 用）・state.md の件数の欄
- hook の文面（inject / pending-hint）: auto の PJ では「取り込んで処理する」
- README / CHANGELOG（minor）/ テスト（`test_project_hub_scripts.py`・`test_project_hub_hooks.py`）/ evals の起動語（「hub start」「sub を起動」）

### 実機で確かめたこと（2026-10-25・project-hub 0.3.0）

hub 役の Desktop のセッションから、`start_session`（`title: "ABC-1: hub probe"`・`name: "hub-probe"`・haiku・`use_worktree: false`）で使い捨ての sub を起動し、メッセージの送受信だけをさせた。

- (a) **ListAgents の名前は `title`**: sub の ListAgents の 1 行目は `This session is ABC-1: hub probe [bf8a06]`、hub の一覧にも `ABC-1: hub probe [bf8a06] · interactive · busy · Claude Desktop session` と出た。`name`（hub-probe）は出ない。title に Issue ID を入れれば、hello の前でも Issue ID の照合に乗る
- (b) **sub の通知で始まった hub のターンから送れる**: sub が名前宛てに送ったメッセージで始まった hub のターンで、名前宛て（`ABC-1: hub probe`）の SendMessage が受理され（同じマシンの inbox 経由）、sub から ack が返った
- (c) **hub が起動した sub のターンが終わると、hub に知らせが届く**: hub が idle のとき、sub のターンの終わりに「finished a turn」と sub の報告の先頭 400 字が system-reminder で届いた（あわせて linked session の状態の行）。hub が busy のとき・sub が lead の確認待ちで止まったときは測っていない
- (d) **`to` に `local_…` を使える**: `start_session` が返した `local_e44593dc-…` 宛ての SendMessage は「Forwarded to Claude Desktop's session messaging: Message delivered … its turn has started on it」で受理され、sub から ack が返った（この経路は既読も保留も返さない）。ADR-20261021154740 の「セッション ID 宛ては届かない」は CLI のセッション ID（uuid）で測った結果で、Desktop の `local_…` は届く。宛先に使うかは、改名・開き直しの後も同じ id で届くかを測ってから ADR を見直して決める（この段では使わない）
- 包みの形は経路で違った: 名前宛て（inbox 経由）で届いたメッセージは `from="uds:…" from-session="local_…" from-name="…"`、`local_…` 宛ての返事（Desktop 経由）は `from="local_…" name="…"`。hub の手順は本文の「report を置いた（…）」だけを見るので、どちらでも動く

## 実装で決めたこと（段階 ②a・self-review・2026-10-25）

self-review（medium・reviewer 4 体）で MAJOR 4 件が出た。どれも、承認を外す代わりに置いた網（事後の一覧・往復の上限・宛先の安全・start の承認）が、呼び出し側の引数や承認の画面に頼っていて fail-open だった。設計の向きは変えず、網を script に寄せた。

- **一覧の印は journal の行数で持ち、status の最後（`sent --unseen --mark`）だけが進める**。初版は `refresh-hub` が status の時刻を書いていたが、SKILL は方式を読むためだけにも refresh-hub を回すので、その間に送った分が一覧から落ちた（逆に status の 9 で送った分は次の status に重なって出た。takeover は時刻ごと消した）。時刻は秒精度で同じ秒の送信の前後が決まらないので、行数にした。印は hub.json に置き、takeover が引き継ぐ。通知を受けたターンが方式を知るのは `ingest` の出力の `approval_mode` から（refresh-hub を回させない）
- **auto の PJ では record が `--basis` と宛先を必須にする**。basis の無い送信は一覧にも上限にも載らず、session の無い行は上限で数えられなかった。`source` / `routine` は `session` か `to.ref` のどちらかが要る（2027-01-02 から `standing` でもよい）。kind と basis の組も固定した（relay は lead / source / routine、brief・start は brief）
- **auto の PJ の resolve は、宛先を決めた後に 2 つの歯止めを掛ける**（`--session` でも `--ref` でも）。warning の付く照合（名前の中の Issue ID・不在から戻った登録名・ref で引いた改名）は、承認の画面で lead が見直す前提の規則なので `needs_lead` で返す（lead が候補から選んだ `--ref` は通す）。往復の上限は既定で数え、このターンの lead の言葉を伝えるときだけ `--lead` で外す。初版は `--auto` を付けたときだけ数え、`--ref` の経路は数える前に返していた
- **一覧は lead の言葉の伝達も含める**（basis の付いた accepted の送信すべて）。auto の PJ では最終の文面を lead が見ていない。過去の lead の発言を答えの出典に引くときは `sent --basis lead` で探し、その送信は `source` で記録する
- **start は方式を見る**。`number` / `phrase` の PJ では brief の全文を見せて承認を取ってから起動する（brief は Issue 本文の引用を含み、起動したセッションの最初のタスク本文になる）。`auto` の PJ でも、送った brief の全文を起動したターンで lead に見せる
- `set-mode` は state.md を作り直す（注入が古い方式の手順を出さない）。takeover の出力にも `mode_notice` を出す。pending-hint は、lead の発言が送るのを止める指示や mode の切り替えなら先にそれを行うよう書く
- `ingest` の `reports` に `session_id` を足し、答えの宛先を Issue から逆引きしない。status は `questions` が残っている sub も並べ直す（質問ごとに答えたか回したかは journal に残らない。残す仕組みは次の段で決める）

## 実装で決めたこと（tracker local・2026-10-25 / GitHub issue #321）

- `--tracker local --tracker-dir <{DATA_DIR}/<slug>>`。issue-workflow の local backend の Issue ファイル（`issues/ABC-12.md`）を tracker にする。dir は resolve した絶対パスで持つ（worktree の sub にも同じファイルを指させる。Issue ファイルは gitignore された `.claude/` の下にあり、worktree には無い）
- 一覧は `snapshot --source tracker --from-local` で `hub.py` が frontmatter を読んで作る（LLM に写させない）。`status` が `completed` / `canceled`（issue-workflow の 5 値のうち閉じたもの。start の existing-work.md の判定と揃える）の行は外す。frontmatter の行末コメントは外し、BOM は読み捨てる。`title` が無いファイルは本文の最初の見出しから `ID: ` を外して取る。`pr` は PR の URL か番号だけを `#<番号>` にし、自由文は表に載せない（state.md は hub に注入される）。frontmatter は 1 行 1 つの `key: value` だけを読み、字下げした行は読まない
- sub が Issue ファイルの `status` を書き換えれば、次の `status` の snapshot で表に出る（hub は Issue ファイルを書かない）
- brief の材料は `issue --issue <ID>`（本文と絶対パス）。brief には絶対パスと「Issue は起票しない。候補は follow_ups に」を入れる。issue-workflow の `start` は worktree の中でもメインのチェックアウト側のデータ dir を見る（backend-detect の 2）ので、始め方は linear と同じにした
- **sub は Issue 本文を書き換えない**: Issue ファイルは sub も書けるので、brief で書き換えてよいのを frontmatter の `status` と `pr` に限り、hub は自動の連絡で local の Issue 本文を出典にしない（sub の文面が正本として別の sub へ渡るのを防ぐ。強制はしない）
- **起票の持ち主**: 採番が `counter.txt` なので、起票は hub のセッションで lead が issue-workflow を呼んだときだけにする（hub 自身も起票しない）。sub の起票の候補は report の `follow_ups` で受ける。強制はしない（sub の issue-workflow を止める仕組みは無い）。brief と report の skill の文面で頼む

## 実装で決めたこと（hub の開き直しと start の事前判定・2026-10-26 / GitHub issue #325）

- **開き直した hub の会話は、Desktop の記録で同じ会話と確かめられたときだけ自動で付け替える**。Desktop は開き直すと同じ会話に新しい CLI の session_id を振り、`refresh-hub` が exit 3 で止まっていた（#325 の実測）。hub.json に会話の ID（`CLAUDE_CODE_HOST_SESSION_ID` の `local_<uuid>`）を `host_session_id` として持つ。session_id が違っても、env の会話の ID が同じで、かつ Desktop の記録（`claude-code-sessions/<account>/<org>/<local_…>.json` の `cliSessionId`）がこのセッションを指すときは、hub.json をこのセッションへ付け替えて journal に `takeover`（`reason: resume`）を残す。hub.py のどのコマンドでも、注入 hook（SessionStart。source は見ない）でも、UserPromptSubmit の hook でも起きる。UserPromptSubmit の hook は、session_id が hub.json に無くても会話の ID が一致すれば hub.py を起動する（SessionStart の時点で Desktop の記録が古かった回を拾う）
  - 付け替えたことは、hook の経路では注入（「このセッションへ付け替えた」）で、コマンドの経路では `refresh-hub` の `resumed_from` で lead に知らせる。hook が先に付け替えると `refresh-hub` には判断が残らないので、知らせは付け替えた層が出す（self-review の指摘）
  - journal を先に書き、書けなければ付け替えない（hub.json だけが替わって記録が無い状態を作らない）。Desktop の記録を読んでいる間に takeover が入っていたら上書きしない
  - env だけでは信じない: `CLAUDE_CODE_HOST_SESSION_ID` は Desktop の Bash から起動した子の CLI にも継承される（上の「確定した前提」）。会話の ID を書くとき（init / takeover / refresh-hub）も、Desktop の記録と合わなければ書かない
  - Desktop の記録は内部のファイルで契約が無い（2026-10-26 に Desktop 3.6556.2 で、ファイル名が会話の ID で、`sessionId` と `cliSessionId` を持つことを確認）。替わらない・形が変わった場合は付け替えが効かず、今までどおり exit 3 → `takeover` になる（別のセッションへは付け替えない側に倒れる）
  - **実機（2026-10-26・個人機 m1）: archive → unarchive の開き直しでは session_id は替わらない**。hub の会話を開き直して次のメッセージで再開させると、`CLAUDE_CODE_SESSION_ID`・hub.json・記録の `cliSessionId` はどれも init の時と同じ値のままで、SessionStart（source=resume）の注入で state.md が出て、`refresh-hub` は exit 0（付け替えは起きず、`resumed_from` も出ない）。ListAgents の ref は替わった（`28c6f0` → `2958e9`）。この機の記録 160 件で、`cliSessionId` が替わった例は rewind の 1 件だけで、記録には `priorCliSessionIds`（古い id）と `rewindEdges`（parent → child）が残っていた。#325 の「開き直したら session_id が替わった」は rewind か、別のマシン（m2）の開き直しの経路と見ているが、どちらかは確かめていない。そのため**付け替えの経路（id が替わった回）はまだ実機で通していない**
  - **実機（2026-10-27・m1）: rewind で session_id が替わり、UserPromptSubmit の hook が付け替えた**。Desktop で hub の会話を rewind すると、記録の `cliSessionId` が新しい値（`16bfd0f2…`）になり、`priorCliSessionIds` に前の値、`rewindEdges` に parent → child が残った。rewind の後は SessionStart が発火せず、rewind した直後のターンの transcript には UserPromptSubmit の記録も無かった。次の発言の UserPromptSubmit で、hook が hub.json を付け替えて journal に `takeover`（`reason: resume`）を残し、「このセッションへ付け替えた」を注入した。続く `refresh-hub` は exit 0（hook が先に付け替えたので `resumed_from` は出ない）。SessionStart だけに頼らず UserPromptSubmit でも判定する作りが効いた
  - 名前で同じ会話とみなす案（#325 の補足）は採らなかった。名前は利用者が付けた題で、別のセッションが同じ名前を名乗れる
  - 0.6.2 までの hub.json は会話の ID を持たないので、最初の開き直しは自動で引き継げない。次の `refresh-hub`（status）で書き足す
- **exit 3 の文面に「開き直した直後なら takeover で引き継げる」を入れた**（上の判定が効かない回・CLI の回のため）
- **`start` は文面を作る前に `start_session` の有無を見る**。deferred tool なら ToolSearch で読み込み、無ければ brief の「貼る用」へ最初から進む。ツールの有無は Claude 側のことで hub.py からは見えないので、SKILL.md の手順に置く。Desktop で出ない条件は未確認

## 実装で決めたこと（運用で出た 6 件・2026-10-27 / GitHub issue #326〜#331）

- **外に出る文の語（#326）**: hub・lead・sub は hub と sub の間の語として残し、外に出る文（repo の docs・トラッカー・PR・コミットメッセージ）には書かない決まりを、hub の共通・brief の雛形・report の skill の 3 か所に置いた。relay の `[lead の言葉]` は引用だけの段にし、hub の説明は `[hub の補足]` の段に分ける。文面の判断なので hook には上げない
- **sub の会話で決まったこと（#327）**: report に `decisions`（`text` / `date` / `by`）を足し、report の形の版を 3 にした（1・2 も受ける。古い hub は版のずれとして invalid に退避し、更新を促す既存の経路に乗る）。hub は `hub.py decisions` で一覧を見て relay の前に食い違いを確かめる。同じ sub が書き直した同じ決定は 1 件にまとめ、別の sub の同じ決定は別に数える。state.md には件数だけを載せる（sub の文面を注入しない既存の方針）
- **relay の手間（#328）**: ListAgents の抜き出しを hub.py にも持たせた（`--raw` / report の `list_agents`）。規則の正本は `references/list-agents.md` のままで、合わない行があれば推測で埋めずに `parse_failed` にし、Claude の抜き出しへ戻す（書式に契約が無いので、機械の抜き出しは「合うときだけ使う」）。record の `--from-resolve` は、resolve の冒頭で前の宛先を消し、`ok` のときだけ `last_resolve.json` に残す（送らない結果の後に前の宛先を引き継がない）。使った後に消し、30 分を超えたものは使わない。2026-12-20 からは、resolve の ok の出力と `last_resolve.json` に `resolve_id` を載せる。record は `--resolve-id` と合うときだけ引き継ぐ（間に別の resolve を挟んだ回に、後の宛先で記録しない / #732）。引き継げない exit 2 は送った後に出るので、送り直さずに宛先を渡して記録するよう案内する。版に左右されない呼び口は、hub のセッションの hook が `<root>/bin/hub.py` を毎回動いている版へ向け直す。版が上がった直後、hook がまだ新しい版で動いていない間は前の版を呼ぶ
- **待っている PR と hub の残作業（#329）**: report に `waiting_prs` を足し、`hub.py waiting` が「待っている sub・PR・知らせ済みか」を返す。知らせ済みは、record の `waiting_pr` を持つ accepted の relay で数える（送れなかった回は数えない）。PR のマージの確かめは gh で、Claude が status の手順で行う（hub.py は gh を呼ばない既存の分担）。hub の残作業は `todos.jsonl`（add / done の追記）に持ち、state.md に本文を載せる。sub の文面をそのまま写さず hub の言葉で書く決まりを SKILL.md に置いた
- **sub を閉じる・題の形（#330）**: `hub.py close-sub` は最新の report が done かと、会話の ID（Desktop の hub から、確かめた登録だけ）を返し、閉じた結果を `close_sub` の kind で journal に残す。archive は Claude が `archive_session` で行い、アプリの承認に任せる。題は start で `<Issue ID> <英語の短い要約>`、init で `hub <英語の短い名前>` を提案する（hub の改名は lead が良いと言ったときだけ）
- **トラッカーへの書き込み（#331）**: ADR-20261027014506。config の `tracker_write`（既定 `never`）で選び、`with_approval` でも毎回 lead の承認を取り、読み直した本文で反映を確かめる


## 実装で決めたこと（init の既定と follow-up の起票の候補・2026-10-29）

- **トラッカーへの書き込みの既定**: ADR-20261029191558（ADR-20261027014506 を置き換え）。上の #331 の「既定 `never`」について、init で `--tracker-write` を指定しなかったときの既定が `with_approval` に変わった（tracker `local` は `never`。`local` に `with_approval` は init が exit 3）。config に値が無い・読めない PJ は `never` のままで、既にある PJ の挙動は変えない。書くたびの承認・読み直し・`local` で書かない、は据え置き
- **サイドバーのグループの既定**: init で `--sidebar-group` を指定しなかったとき、Desktop の hub（会話の ID を確かめられる）なら `on`、それ以外は `off`。on のときは init の出力の `sidebar_notice` を lead にそのまま伝える。config に値が無い・読めない PJ は `off` のまま
- **follow-up を起票の候補として出す**: `tracker_write` が `with_approval` で tracker が github / linear の PJ では、report を受けたときと status で lead に出す一覧の `follow_ups` に番号を振り、lead が番号で指定したものだけ、書き込みの手順（全文を見せて承認）で起票する。sub が Issue ID を添えたもの（起票済み）と、hub 宛ての残作業として todo の案にしたものは候補にしない

## 実装で決めたこと（sub 自身の PR のマージ・2026-11-18 / GitHub issue #443）

- **sub が出した PR も待っている PR に数える**: sub は auto-merge でマージされても気づけず、利用者が声をかけるまで done が置かれなかった。`hub.py waiting` は、最新の report の `pr` を `waiting_prs` に無くても足し、その行に `own: true` を付ける（state が done になるまで）。state.md の件数も同じ関数で数える。hub の status は `own: true` の PR のマージを見つけたら、`[hub の段取り]` で done の report までの締めを頼む。上の #329 の知らせ（別の PR を待つ sub）は変えていない
- **重ね書きの扱い**（2026-11-18 決定）: `pr` と同じ番号を `waiting_prs` に書いた report は、sub が置くとき（`hub.py report`）だけ exit 2 で弾く。hub の取り込み（ingest）では弾かない — 版の古い sub の report を state や decisions ごと invalid に落とさないため。取り込んだ重ね書きは `waiting` が番号で 1 行にまとめる（`owner/name#40` と `#040` も同じ PR に読む。repo を突き合わせないので、別の repo の同じ番号も同じ扱いになる）
- **持ち越し**: done を置かずに放置された sub の PR は、待っている PR に残り続ける（不在の sub と、送れなかった連絡の扱いは別に決める）

## 実装で決めたこと（done を置かずに終わった sub・2026-11-18 / GitHub issue #461）

上の「持ち越し」を解消した。

- **閉じた sub を外す**: `close-sub --result accepted` を記録し、その後にこの PJ で report を置いていない sub は、`waiting`・`worktrees` の作業中の判定（cross の重なりも）・サイドバーのグループ・state.md の sub 表（状態を「閉じた（最後は <state>）」と出す）から外す。その後に report を置いた sub（会話を開き直した）は戻す。「その後」は移った sub（`moved`）と同じく inbox に置いた時刻と記録の `at` で比べる（`closed_sub_since` が両方を扱う）
- **done が来ない sub は lead が閉じる**（2026-11-18 決定）: 自分の PR のマージを知らせたのに done が来ない sub（`waiting` で `own: true` かつ知らせ済み。知らせた時刻は `notified_at`）を status の止まっている箇所に出し、lead が閉じると決めたら `close-sub --force` で閉じる。`--force` が通すのはこの条件の sub だけで、それ以外は exit 3。一定期間で黙って外す案と、知らせた時点で外す案は採らなかった（前者は done が来ないことに気づきにくく、後者は #443 の締めの依頼が 1 回きりになる）
- **送れなかった連絡**: relay が失敗した回は知らせ済みに数えず、次の status で送り直す（#329 からの挙動のまま）

## 実装で決めたこと（init の sidebar_group の既定・2026-11-27 / GitHub issue #545）

上の 2026-10-29 の「サイドバーのグループの既定」のうち、Desktop の hub の既定を置き換えた。

- **既定は Desktop の hub でも `off`**（2026-11-27 決定）: Desktop の hub の既定が `on` だと、init の最後に hub 自身を PJ 名のグループへ移し、サイドバーの表示がグループを見せる表示に切り替わる。サイドバーをプロジェクトごとの表示にしている利用者は、init のたびに表示を手で戻していた。`--sidebar-group on` を渡したとき（lead がまとめたいと言ったとき）だけ `on` にする。repo hub（`hub repo`）も同じ init の経路なので同じく `off`
- **採らなかった案**: init で聞く案（init の確認を 1 問増やす）と、利用者ごとの既定値を持つ案（project-hub の外に永続ファイルが 1 つ増える）
- **変えないもの**: `on` の PJ の動き（#339）と、既に init した PJ の config（まとめたくない PJ は `hub sidebar-group off`）

## 実装で決めたこと（常駐の注入を減らす・2026-12-20 / GitHub issue #694）

hub の SessionStart の注入は会話のたびに読み込まれるので、増えない行を載せない。

- **state.md の sub 表に閉じた sub の行を出さない**: 上の #461 では「閉じた（最後は <state>）」の行を残していた。今は行を出さず「閉じた sub N 件は表に出さない」と件数だけ載せる。登録は `sessions/` に残る
- **「state.md の生成後」の節は、journal が増えたか、未取り込みの件数が state.md の値から変わった回だけ出す**: 生成後に journal が増えず、未取り込みの report の件数も state.md に書いた値のままの回は、節ごと省く。件数は 0 件かで判定せず、state.md に書いた値と比べる。ingest は invalid や重複の report を journal に書かずに inbox から移すので、0 件かで判定すると state.md の古い件数が残る

## 実装で決めたこと（役割の表・2026-12-21 / GitHub issue #734）

hub と sub の書いてよい先と使ってよいサブコマンドを、`project-hub/references/roles.json` の表にまとめた。

- **hub は issue-workflow のデータ dir の Issue ファイルも書く**: 上の tracker local の節は「hub は Issue ファイルを書かない」としていた。表では、hub の書いてよい先にデータ dir 全体を入れた（2026-12-21 決定）。手元の hub の会話 9 本では、hub の Edit・Write 599 件のうち 96 件が Issue ファイルへの書き込みだった
- **sub が書いてよい Issue ファイルの欄に、start の書く欄を足した**: 上の節は frontmatter の `status` と `pr` に限っていた。一方 brief は sub に issue-workflow の start で始めさせ、start は進め方の欄（`work_mode`・`work_mode_by`）と更新履歴の 1 行を書く。brief と表の両方で、この 2 つを書いてよい欄に入れた
- **hook は入れない**: Edit・Write を止める PreToolUse hook は入れず、表・回帰テスト・SKILL.md の文面に留める（2026-12-21 決定）。入れる条件は表の notes にある

## 実装で決めたこと（伝える前の引き直し・2026-12-22 / GitHub issue #729）

記録に書かれた時点の値を、hub が今の状態として伝える誤りが続いた。#729 の実例 3 つは、下の手順の別々の段で止まる: 1 つ目（PR の状態）は 1、2 つ目（sub の挙げた原因）は 2、3 つ目（Issue に書いてある版の状態）は 3。3 つ目を止めるのは、Issue の読み直しではなく、base のファイルで確かめる段。

- **手順は `references/recheck.md` の 1 本に置く**: SKILL.md の「共通」と「自動の連絡」・relay の 1 と 5・status の 9.5 と 10・brief から指す。relay と status に分けて書くと同じ決まりが 2 か所になり、SKILL.md に書くとサイズの上限に近づく
- **`hub.py` には入れない**: `resolve` に PR の番号を添えて気づかせる案を調べて見送った。PR やブランチの操作を頼む連絡のうち、sub が report に PR を書いているものは半分に満たず、逆に PR に関わらない連絡にも表示が出る。sub の挙げた原因や Issue の記述の確かめは、文面の意味の判断なので機械では決まらない
- **承認なしに送る連絡は、PR に関わらないものも、報告された決定との照合（`hub.py decisions`）を通す**（2026-12-22 決定）。lead が後で決め直したものと合う連絡では、それより古い決定との食い違いを数えない。PR の状態の引き直しは、PR やブランチの操作を頼む連絡だけ
- **Issue のコメントが範囲や受け入れ条件を変えていれば、brief に入れる前に lead に出す**: コメントは誰でも書けることがあり、`auto` の PJ の brief は承認なしに届く。sub の質問への自動の答えも、コメントが本文と食い違えば答えずに lead に回す

## 実装で決めたこと（PR の CI の失敗・2026-12-26 / GitHub issue #797）

auto-merge を有効にした PR は、CI が失敗すると open のまま止まる。status は PR の `state` と `mergedAt` しか見ていなかったので、CI の完了を待っている PR と見分けられなかった。承認なしに送る範囲は ADR-20261226080029（上の「自動の連絡」の段取りの連絡に、CI の失敗を足した）。

- **判定は `hub.py waiting --checks` に置く**: status の 9.5 が、作業セッション自身の PR の `gh pr view` の出力を stdin で渡す。サブコマンド・記録の種類・状態ファイルは増やしていない。`OPEN` 以外の PR はチェックを読まずに返すので、チェックの形が読めなくてもマージは分かる
- **失敗と数える値**: check run の conclusion は `FAILURE`・`TIMED_OUT`・`STARTUP_FAILURE`・`ACTION_REQUIRED`、commit status の state は `FAILURE`・`ERROR`。取り消し（`CANCELLED`）は数えない（2026-12-26 決定）。ただし実行機の不足などでも `CANCELLED` になり、PR は同じように止まるので、`ci.cancelled` に分けて返し、利用者にだけ見せる。必須のチェックかどうかは渡されるデータから分からないので、必須でないチェックの失敗も数える
- **後から別の実行が走った失敗は `ci.replaced` に分け、利用者にだけ見せる**: `gh pr view` は、同じ commit で同じ workflow が別に起動されると両方の行を返す（2026-12-26 に pypa/pip の PR 14551 で、失敗 2 行と成功 1 行が並ぶことを確かめた）。直った失敗を知らせ続けないために分ける。消さないのは、`push` と `pull_request` の両方で走る workflow でも同じ形になり、出力にイベントの欄が無く、前の失敗が残っているかが分からないため。同じ実行の回し直し（Re-run）では最後の行だけが返るので、ここには当たらない。同じ実行の中の同名のジョブ・後の実行が取り消されたか飛ばされた失敗・workflow の実行の番号が URL に無いチェックは、`failed` のままにする
- **同じ commit では、まだ知らせていない失敗だけを送る**: 知らせ済みかは、同じ作業セッション・PR・commit で届けた失敗の名前・workflow・開始時刻の組で見る（時刻が無ければ URL）。workflow を含めるのは、同じ push で起動した別の workflow の同名のジョブが、同じ秒に始まりうるため。commit status は、外部の CI が同じ失敗を付け直すと時刻だけが変わるので、時刻を使わず URL で見る。回し直してまた落ちたジョブは開始時刻が変わるので、もう一度知らせる。URL で見ないのは、1 つだけ回し直しても、走らせていないジョブの URL まで変わるため（2026-12-26 にこの repo の実行 51801615335 で、成功したジョブの開始時刻が同じまま URL だけ変わることを確かめた）。送った記録は、マージの知らせの `waiting_pr` と別の欄（`ci_failure`）に残す。同じ欄に入れると、マージ前の PR を知らせ済みに数えてしまう
- **採らなかった案**: 知らせた失敗が残っている間は、後から落ちたジョブを送らない案。分担をまとめる集約のジョブが遅れて落ちても 1 通で済むが、後から落ちたジョブを回し直してまた落ちたときも届かない。今の形では、分担と集約の失敗の間に status を回すと 2 通になる
- **送る前に PR の `state` を引き直す**: 「伝える前の引き直し」は操作を頼む連絡だけを対象にしているが、CI の知らせも例外として引き直す。失敗を引いた後にマージされることがあるため
- **既知の限界**: 外部の CI が URL を変えずに回し直してまた落ちた commit status は、知らせ済みに数えて送らない。同じ workflow の同じ名前で同じ秒に始まった 2 つのジョブが時間をおいて落ちると、後の失敗は知らせ済みに数えて送らない（利用者には出る）。CI の知らせも承認なしの連続 3 回の上限に数えるので、上限に達すると後のマージの知らせも利用者の確認に回る
- **未確認**: チェックが非常に多い PR で全件が返るか、1 つだけ回し直したときに、走らせていない失敗したジョブの開始時刻も変わらないか（確かめたのは成功したジョブ）

## 実装で決めたこと（sub の状態と、質問が開いている sub への連絡・2026-12-28 / GitHub issue #815）

「伝える前の引き直し」（2026-12-22）が扱うのは PR・sub の挙げた原因・Issue の 3 つで、sub の状態は対象外だった。その後の振り返りで、対象外の誤りが 3 件あった: 返事待ちかを前に見た状態のまま伝えた（1 件）、質問が開いている sub に連絡がいつ届くかを誤って案内した（2 件）。`references/recheck.md` に 4 と 5 を足した。

- **今の 1〜3 の番号は変えず、後ろに足す**: SKILL.md・relay・status・brief が番号で引いている
- **sub の状態は、同じターンで引いた結果も使わない**: 状態を引いた 2 秒後に利用者が sub で答えていて、同じ質問を聞き直した。PR や Issue と違って数秒で変わるので、聞く直前・一覧を書く直前に引く
- **状態は `get_session` の `state` で見る**: ListAgents の `busy` / `idle` では、質問が画面に開いているかが分からない。hub の allowed-tools に既にあるので、ツールは増えない。登録の `host_verified` が `true` のときだけ使う（0.6.4 までの登録は環境変数の値で、親の会話を指しうる）。使えない環境では ListAgents を引き、返事待ちかは分からないと書く。一覧に出る `waiting` が何を待つ状態かは未確認
- **質問が開いている sub への答えは、sub の会話で直接してもらう**: 選択肢の質問が開いている sub に送った連絡は、利用者が答えた直後にも読まれず、ターンの区切りまで届かなかった（2026-12-24 の 1 回の観測）。hub に書いてもらって伝えると、答えが間に合わない。質問と関わらない連絡は送り、いつ読まれるかを添える。開いているかを確かめられない回も、そう添えて送る。`state` では何が開いているかまでは分からないので、同じ質問かを見分けられない答えは送らず、案を利用者に見せる
- **引用だけの回でも 4 と 5 は省かない**: sub の質問は「」で引用して出す決まりなので、「引用だけなら要らない」の除外を残すと、いちばん多い場面で 4 が読まれない。status の 10・report を受けたときの手順・relay の 6 からも指す
- **`working` でも report の質問は出す**: sub は report を置いた後も作業を続けるので、`working` は答えが済んだ印にならない
- **status では全員の状態を引く**: 許可のプロンプトで止まった sub は、知らせも来ず report に質問も無いので、質問のある sub だけを見ても見つからない。登録がまだ無い sub は、起動の記録の id で引く。引けなかった sub を黙って省くと「止まっていない」と読めるので、未確認として並べる
- **`hub.py` には入れない**: 会話の状態は Desktop のツールでしか取れず、いつ聞くかは文面の判断になる

## 実装で決めたこと（GitHub の issue が無い作業・2026-12-31 / GitHub issue #835）

tracker が github の PJ では、report の `issue` を `#<番号>` に限っていた。GitHub の issue を立てない作業（調べものなど）を任せた担当は、report を置けなかった。

- **`ABC-12` の形を無条件には通さない**: 通すと別の PJ の担当が紛れ込む。`issue-dir`（`hub.py set-issue-dir`）で issue-workflow の local の dir を結んだ PJ で、そこに Issue ファイルのある ID だけを通す。結んでいない PJ の動きは変わらない
- **init では聞かず、設定するコマンドを 1 つだけ置く**: 新しい PJ にも既にある PJ にも同じ手順で足せる
- **Issue ファイルを確かめるのは、その ID で最初に置く report のときだけ**: issue-workflow は完了した Issue ファイルを片付けるので、毎回確かめると done を取り込めなくなる。一度通った ID は登録の `issue_ids` に残し、以後は ID の形だけで受ける。置けた report の取り込みでも見直さない
- **宛先の PJ を決める判定には使わない**: 判定は ID の形が tracker と合わないことを「その PJ の Issue ではない」根拠にしている。同じ repo に repo hub があるときは、最初の report に `--project` を付ける
- **PJ の repo で git に載る dir と、その worktree の中の dir は結ばせない**: repo hub の tracker local と同じ検査（`local_dir_problem`）を通す

## 実装で決めたこと（利用者が決めたことの記録と照らし合わせ・2027-01-01 / GitHub issue #858）

`hub.py decisions` に出るのは sub が報告した決定だけで、lead が hub の会話で決めたことはどこにも残らなかった。決めた基準を当てずに案へ同意する、基準を brief に入れ忘れる、といった誤りが、直近 30 日の振り返りで 4 件あった（2027-01-01 集計）。hub の会話での決定を記録し、`references/recheck.md` の 6 で、brief を作る・質問に答える・案を勧める前に照らす。

- **journal の種類に `decision` を足し、`fact` は使わない**: `fact` は出典つきで確かめた事実で、決定とは意味が違う。新しいファイルも作らないので、relay と brief が見ている `hub.py decisions` にそのまま並ぶ
- **どこで決めたかは `origin` で分ける**: sub の報告は `report`、hub の会話は `hub`。記録した時刻の `ts` も足し、sub の質問に答えるときの出典を 1 件に絞れるようにした。元からある欄の名前と意味は変えていない
- **別の PJ の新しい決定の集計には混ぜない**: `cross` が数えるのは、別の PJ の sub の決定だけ
- **確認を取らずに記録し、記録した文面を 1 行で見せる**: 毎回聞くと確認が増える。見せるのは、誤った記録に lead が気づけるようにするため。記録するのは lead の発言だけで、sub の言葉やプラグインの知らせは記録しない
- **同じ日の決定が食い違えば、一覧で最後の行で決める**: 最後が `hub` ならそれを採る。`report` なら両方を並べて lead に聞く。report は取り込んだ順に並び、書き直しは 1 件にまとまるので、一覧の順が決めた順とは限らない。lead の答えを記録すれば最後の行になり、同じことを聞き直さない
- **日付の検査は `--add` と、sub が report を置くときで共通にする**: 未来や実在しない日付の行は、後から決め直しても新しい決定として残り続ける。hub の取り込みでは落とさない（版の古い sub の report を失わないため）
- **既知の限界**: 記録するかどうかは手順書に従う判断なので、記録漏れを機械では止められない。記録を取り消すコマンドは無く、誤りは新しい決定を足して上書きする。lead が主に使うマシンの取り違えのような、決定ではない情報の見落としは防げない

## 実装で決めたこと（確認なしでよいと決めた連絡・2027-01-02 / GitHub issue #878）

利用者が「確認なしでよい」と決めた用件でも、往復の上限で毎回止まっていた。決定は ADR-20270102085523。

- **宛先は会話の ID で持ち、`resolve --standing <id>` で引く**: 更新用の会話のように登録の無い宛先では、ref も名前も見分ける根拠にならない。記録した ID へそのまま送るので、同じ名前の別の会話には届かない。一覧に見えるかは、登録のある宛先なら登録した時の ref で、無い宛先なら Desktop の記録にある今の題で見る（別の会話の登録の ref を持つ行は、ほかの PJ の登録も含めて除く）。題の欄も Desktop の内部の形で契約が無く、読めなければ記録した時の名前で見る。題で見る宛先の会話が閉じていて、同じ名前の別の会話だけが動いているときは見分けられず、聞かずに再開させる。前に送った時の ref と合うかまで求めないのは、更新用の会話の ref が 2026-12-24 から 2027-01-01 の間に 6 回変わっていて、そのたびに聞くことになるため。登録のある宛先は、次の report で ref が新しくなるので、それまでは聞く側に倒す。done を報告した宛先はもう ref が新しくならないので、登録の無い宛先と同じく題で見る。題で見つけた行は、同じ題の会話がほかにもあれば別の会話かもしれないので、ref を記録に残さない（残すと 2 つの会話の回数が混ざる）
- **用件は呼ぶ側が `--standing` で示す**: `resolve` は本文も `basis` も受け取らないので、どの用件の連絡かを判定できない。`--session` / `--ref` で引いて上限に達したときは、出力の `standing` に記録した用件を添え、合えば引き直せるようにした
- **数えるかは記録の行で決める**: `--standing` で引いた段取りの連絡の行に `standing` を残し、往復の上限はその行を飛ばす。数え直しにもしない。段取りでない連絡と CI の失敗の知らせを `--standing` で送った回は、送った後なので記録を断らず、`standing` を外してふだんの連絡として残し、警告を出す。この使い方をした連絡がある宛先では、`--standing` でもふだんの往復の上限（`AUTO_STREAK_MAX`）を掛ける
- **ふだんの上限も、記録に残る会話の ID で同じ宛先とみなす**: `--standing` で伝えた利用者の言葉で、ふだんの上限も数え直しにするため。記録の無い宛先でも、会話の ID へ送る連絡は、巻き戻したり開き直したりした前後を通して数えるようになった（前は登録と ref がどちらも変わると 0 に戻っていた）。`--ref` で引いた連絡は会話の ID が分からないので、ref が変わると 0 から数える
- **知らせ済みは会話の単位で見る**: 巻き戻した会話には登録が 2 つ残る。マージと CI の失敗は、同じ会話の登録のどれかへ知らせていれば、その時点で report していたほかの登録でも知らせ済みにする。知らせた後に初めて report した登録は、知らせる前まで巻き戻した会話かもしれないので、もう一度知らせる。同じ会話の登録が同じ PR を待っていれば、後に report した方の 1 行だけを出す
- **歯止めは時間あたりの回数にした**: 往復は短い間に続く。プラグインの更新を頼む会話への連絡は 1 時間に多くて 2 件だった（2026-12-11 からの 42 件。1 台の記録）ので、1 時間に 5 回で止める。遅い往復は止まらない。利用者の言葉は `--standing <id> --lead` で引いて伝える（会話の ID が記録に残り、名前が重なっていても数え直せる）。`--ref` で送った連絡は、その ref がこの会話のものと分からなければ数え漏れる
- **journal の種類に `standing` を足した**: 決定の一覧（`decision`）に混ぜないのは、取り消しと番号が要るため

## 未解決事項 (open)

- **3 回目の self-review（2026-10-21・security / bug-detection）で残した指摘**（G-V ループの上限に達し、BLOCKER だけ直す方針にしたため未修正）。確定タイミング: 段階 ① を 1 PJ で使う前
  - MAJOR 3 件（同名の宛先の `to`・同じ PJ の別の登録のトークン照合・report の `--name`）は同じ日に直した（CHANGELOG の次の版）
  - MINOR 5 件は 2026-10-25 に直した（下の「実装で決めたこと（self-review の MINOR・2026-10-25）」）
  - 付録（閾値未満）: 注入する表の前に「外部の文面」の断りが無い / 作業側が送り手の名前だけで hub を認める / relay の承認番号を包みの無い send_message で返されうる ほか 10 件

- **質問ごとの処理の記録**（段階 ②a の残り）: hub が質問に答えたか lead に回したかを、report の file と質問の添字で journal に残すか。今は status が `questions` の残る sub を並べ直し、分からないものを「処理は未確認」と書く。確定タイミング: 段階 ②a を 1 PJ で使ったとき
- **受信の journal への記録と `from-session` の結び付け**（段階 ②）: UserPromptSubmit hook は入れた（下の「実装で決めたこと（2026-10-25）」）が、受信を journal に 1 行残すことと、包みの `from-session` を `sessions/` の `host_session_id` と結び付けることはしていない。Desktop の SendMessage は `local_…` を宛先に取れ、改名・開き直しの後も同じ id で届く（2026-10-26 の実機。下の「開き直して名前も変えたセッション」）。確定タイミング: 段階 ② の詳細設計
- **開き直して名前も変えたセッション**: 開き直したうえで改名し、題に Issue ID も無いセッションは、作業側が report を置き直すまでどの照合でも引けない。2026-10-26 の実機（m1）で確かめた:
  - 改名だけ: ref は替わらず（`51e007`）、presence は `renamed`、resolve は `ok` / `registered_ref` で今の名前を引いた
  - 改名したうえで archive → unarchive: session_id と `CLAUDE_CODE_HOST_SESSION_ID` は替わらないが、ref は替わった（`51e007` → `20cb13`）。presence は登録名で absent、resolve は unresolved（exit 1）で、送らない側に倒れた
  - archive 中（プロセスが無い間）は ListAgents に出ない。unarchive しただけでも出ず、次のメッセージで再開して初めて出る
  - **`local_…` 宛ての SendMessage は、改名・開き直しの後も同じ id で届いた**（上の (d) の残り）
  - **2026-10-27 に決着（ADR-20261027002221 / project-hub 0.7.0）**: hub と sub がどちらも Desktop で、sub の登録の会話の ID を Desktop の記録で確かめられたときは、`resolve` が `rule: host_session` でその `local_…` を宛先に返す。素の CLI からの `local_…` 宛ては届かず（`No agent named ... is reachable`）、archive 中の会話には `is archived; unarchive it first` で届かない（同日の実測）。CLI の hub・確かめられない登録は今までどおり名前で引く。登録した時の ref の行が一覧に無いときは、送ると Desktop が会話を再開するので warning を付け、auto の PJ では lead に出す
- **ListAgents の行に、改名の直後だけ `says it was <前の名前> until <N>s ago` の欄が入る**（2026-10-26 の実機）。`references/list-agents.md` の state の規則（2 番目の区切りの後）だと `interactive` を取ってしまう。今回の hub は kind の次の欄を state として読んで通したが、規則を「kind の次」と書き直すか、この欄を前の名前として使うかを決める

## 実装ブリッジ (Implementation Bridge)

1. **実装着手の単位**（段階 ①）。CLI テストで閉じる部分と、実機でしか確かめられない部分を分けて、次の順に進める:
   1. scripts（journal の追記・inbox の取り込み・宛先の照合・state.md の生成）と注入 hook、テスト。root は `PROJECT_HUB_DIR` で使い捨ての dir に向ける
   2. `hub` の `init` / `status` / `takeover` / `close` / `fact` と `report`、プラグインの外枠（plugin.json・commands・README・CHANGELOG・marketplace・INDEX・CLAUDE.md・evals）
   3. `hub` の `brief` / `relay`、ListAgents の抜き出しと自己検査、実機の確認
   - 起動: `/feature-dev project-hub の段階 ①（上の 1〜3） design=.claude/designs/20261021-project-hub-plugin.md`。1 回で重ければ 1〜3 を別の Issue に分ける
   - 段階 ②（`merged`・`decide` の波及と living-spec への受け渡し・hub 側で通知を受ける UserPromptSubmit hook）と段階 ③（意見の台帳・送信前の検査・claim-verifier）は、段階 ① を 1 PJ で使った後にこの doc を改訂して詰める（確定タイミング: 段階 ① の運用 1 PJ 目の後）
2. **検証方法**:
   - hook: `hook_harness.py` で「hub 以外のセッションでは注入しない」「hub.json が無い・壊れているときは黙る」「壊れた JSON の stdin で黙る」を厚く書く。root は必ず `PROJECT_HUB_DIR` で使い捨ての dir に向ける
   - scripts: 宛先の照合（登録名の一致が 1 件 / absent の登録は使わない / Issue ID のトークン一致が 1 件 / 0 件・2 件以上・既定名だけの一致で送らない / `ABC-1` が `ABC-12` に当たらない / `#30` が `#308` に当たらない）と、inbox の取り込み（書きかけ・壊れた JSON・取り込み直し）を CLI テストで固定する
   - 置き場所: `git -C ~/.claude check-ignore` で `<root>` 配下が ignore されることを確かめる
   - 実機: 作業セッション 2 本と hub 1 本で、改名・開き直しの後に relay が届くか（決まらないときは送らないか）、コンパクションの後と hub の開き直し + takeover の後に state.md が注入されるかを確かめる。あわせて、コンパクションの後に SessionStart（source=compact）と PostCompact の両方で二重に注入されないか（PostCompact の登録は 2026-11-29 に外したので、今は二重にならない / GitHub issue #543）、ターミナルの対話 TUI で `CLAUDE_CODE_SESSION_ID`・hook の stdin・command 本文の `${CLAUDE_SESSION_ID}` が一致するかを確かめる
3. **実装完了時の doc 更新手順**:
   - frontmatter の `phase: target` → `current`、`last-validated` を更新
   - 実装と食い違った箇所（ファイルの形・部品の分け方）を追記する。宛先の引き方や inbox の方式ごと変わったら supersede

## 関連

- 関連 Issue: GitHub issue #308
- 関連 spec: なし
- 関連 ADR: ADR-20261021154740（作業側 → hub の連絡の形。ADR-20261021140738 を範囲を絞って supersede）/ ADR-20261021140738（superseded）/ ADR-20260722164106（issue-workflow の backend 分岐。案 B を採らない理由のデータ置き場の規約）
- 関連 design doc: `.claude/designs/20260715-living-spec-workflow.md`（living spec。進捗を書かない方針）
- 規約: `docs/event-bus.md`（journal を Event Bus と分ける理由）/ `docs/shared-state.md` / `docs/skill-writing.md`（skill を分ける条件）
- design review（2026-10-21・4 視点 + 反証）: BLOCKER 1 / MAJOR 13 / MINOR 9 をすべて反映した
- design review（2026-10-25・段階 ②a・minimal + risk・反証なし）: MAJOR 3（issue-workflow の Issue ID の形・sub の文面を元に動く範囲・受領の往復と上限）/ MINOR 5 をすべて反映した

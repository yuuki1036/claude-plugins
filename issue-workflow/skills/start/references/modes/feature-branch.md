<!-- 正本依存（SSoT pin）。このモードの本文が要約している正本。正本が変わったら本ファイルへの伝播を確認して pin を書き換える。`--update-ssot-pins` は repo 全体の pin を一括で打ち直すので、全消費サイトを確認したときだけ使う -->
<!-- SSOT: issue-workflow/skills/start/references/existing-work.md#1 @78ac144e -->
<!-- SSOT: issue-workflow/skills/start/references/existing-work.md#2 @de800e2d -->
<!-- SSOT: issue-workflow/skills/start/references/existing-work.md#3 @9d4a088e -->
<!-- SSOT: issue-workflow/skills/start/references/existing-work.md#4 @3ddb48fe -->
<!-- SSOT: issue-workflow/skills/start/references/existing-work.md#5 @39d5a687 -->
<!-- SSOT: issue-workflow/skills/start/references/work-mode.md#issue-create @2c43e593 -->
<!-- SSOT: issue-workflow/skills/start/references/work-mode.md#既存の作業がある回の指定 @1159a025 -->

## Feature ブランチモード

### Phase F1: ブランチ名から Issue ID 抽出

1. ブランチ名から Issue ID を抽出する
   - パターン例: `feat/TEAM-12` → `TEAM-12`、`build/PROJ-345-update-node` → `PROJ-345`
   - 正規表現: `[A-Z]+-\d+` にマッチする部分を抽出
2. Issue ID が抽出できない場合:
   - 「Issue なしの通常作業」としてユーザーに通知する
   - 「ブランチ名に Issue ID が見つかりませんでした。通常の作業として開始します。」と報告して終了

### Phase F2: プロジェクトスラッグ特定

1. Issue ID のプレフィックスを小文字化してスラッグとする
   - 例: `TEAM-12` → `team`、`PROJ-345` → `proj`

### Phase F2.5: 新規か続きかの判定（既存の作業の検知）

今のチェックアウトの HEAD だけでなく、別の worktree・ローカル / origin のブランチまで見て、この Issue の作業が既にあるかを決める（GitHub issue #305）。表・選ぶ順・判定行の書式は `${CLAUDE_PLUGIN_ROOT}/skills/start/references/existing-work.md` を Read して従う。

1. 候補を出す。候補ごとに `worktree=` / `branch=` / `ahead=` / `dirty=` / `matched=` / `current=` / `prunable=` / `locked=` / `head=` の 9 行が並び、最後に `found=` が出る（exit 2 なら `found=0` として進め、stderr を判定行に添える）:
   ```bash
   bash "${CLAUDE_PLUGIN_ROOT}/scripts/branch-setup.sh" existing {ISSUE-ID}
   ```
2. `WORK_STATE`（`none` / `fresh` / `here` / `moved` / `branch` / `detached` / `closed` / `prunable`）を同 doc の 2 で決める。要点: Issue の status が `completed` / `canceled` なら `closed`（移動もブランチ作成もしない）/ `current=1` の候補があれば今のチェックアウトに残る / 確認なしで移るのは `matched` に `branch` か `path` を含む候補だけ / session-context だけの候補には移らず、作業がそこにしか無ければ `detached`（ブランチも作らず案内だけする）/ 選んだ候補の `prunable=` にパスがあれば `prunable`（そのブランチへは移れないので、登録の消し方を案内して止まる。`locked=1` なら unlock も、detached HEAD ならコミットを残す `git branch` も添える）/ `ahead=-` と、worktree のある候補の `dirty=-` は作業ありに倒す（worktree の無い候補の `dirty=-` は 0）
3. 別の worktree の候補を選んだら、同 doc の 3 の手順でそこへ移る（新しいブランチも worktree も作らない）。`{WORK_DIR}` は、移った回は移り先、それ以外は今のチェックアウトの root を指す
4. 判定行（`WORK_LINE`）を同 doc の 4 の書式で作る。F6 の先頭に置く

### Phase F3: 関連ファイル読み込み

1. **プロジェクト doc の読み込み**
   - BACKEND=local: `{DATA_DIR}/{slug}/project.md` の存在を確認（Read）し、存在する場合は内容を読み込む
   - BACKEND=linear: Glob で `{DATA_DIR}/{slug}/projects/*.md` を検索し、存在するファイルを Read で全て読み込む

2. **Issue ファイルの確認**
   - `{DATA_DIR}/{slug}/issues/{ISSUE-ID}.md` の存在を確認（Read）
   - 存在する場合:
     - 内容を読み込む
     - 「前回の作業状態」としてユーザーにサマリーを報告する（Phase F6 へ）
   - 存在しない場合:
     - Phase F4 へ進む

### Phase F3.2: 着手の記録（backlog → in-progress）

Issue ファイルを読み込めた回に、frontmatter の `status` で分岐する（GitHub issue #364）。discover の起票と issue-create の `--create-only` は Issue を `status: backlog` で書き、着手を start に任せている。ここで移さないと、着手した後も D2 の in-progress の一覧と放置検知（in-progress × `last_active` 7 日以上）から漏れ、D4 が「古い backlog から着手しますか？」と勧め続ける。

1. `status: backlog` で、F2.5 の `WORK_STATE` が `closed` / `detached` / `prunable` のどれでもない → Edit で frontmatter の `status` を `in-progress` に、`last_active` を今日の日付（`YYYY-MM-DD`）に書き換える。本文と他のキーは書き換えない。書き換える時点は `WORK_STATE` で分ける:
   - `none` / `here` / `moved` / `fresh` / `branch`（下の後回しの回を除く）→ ここで書き換える。F7 は feature-dev・軽量フローに処理を渡して start に戻らないので、F7 より前に済ませる
   - 後回しの回 = `{DATA_DIR}` を git で追跡している repo（メインのチェックアウト `$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")` で `git -C <そのパス> check-ignore -q "{DATA_DIR}"` が偽）の `branch` と、選んだ候補がブランチだけの `fresh`（F7 で既存のブランチへ移る回）→ ここでは書き換えない。ここで先に書き換えると、そのブランチの Issue ファイル（進捗入り）を古い版で上書きするか、未コミットの変更が `git switch` を止める。書き換えは F7 の「Phase F3.2 の後回しの回」で 1 回だけ行う
2. `WORK_STATE` が `closed` / `detached` / `prunable` → 書き換えない（F7 でも着手しない回）。`detached` の回に、ここで新しく始めると言われて F7 で決め直したら、決め直した後に F7 が 1 を行う（F7 の冒頭）
3. `status` が `backlog` 以外（`in-progress` / `frozen` / `completed` / `canceled`）→ 書き換えない（`frozen` の再開は maintain の手順で利用者が決める）

- 書き換えた回は F6 の Issue 情報に「status: backlog → in-progress（着手を記録）」と出す
- 書き換えを Claude Code に止められた回（Phase 0 の 2。隔離された worktree のセッションが、メインのチェックアウトの Issue ファイルを書く回）は、回り込まずに F6 の Issue 情報へ「status: backlog のまま（in-progress への書き換えを止められた。worktree の外のセッションで反映する）」と出し（最終報告の「DATA_DIR に未反映」にも並べる）、F7 へ進む。後回しの回はこの扱いに当たらない（`{DATA_DIR}` を git で追跡している repo に限られ、worktree に自分のデータ dir があるので Phase 0 は fallback しない）
- BACKEND=linear でも書くのはローカルの Issue ファイルだけで、Linear 側のステータスは変えない（Linear API は読み取りのみ）
- `{DATA_DIR}` を git で追跡している repo で、`none` から F7 で worktree へ移る回は、書き換えた Issue ファイルを `branch-setup.md` の 5 の「この skill がメイン側で書き換えたファイル」として扱う（既定ブランチから新しく切るので、写しても上書きにならない）。F2.5 で既存の worktree へ移った回（`moved` と、worktree へ移った `fresh`）は、移り先の Issue ファイルを書き換える

### Phase F3.5: Context Recovery Agent Team（並列起動）

Issue ファイルが存在し、内容を読み込めた場合に実行する。
Issue ファイルが存在しない場合（Phase F4 へ進む場合）はスキップする。

エージェントプロンプトの詳細は `${CLAUDE_PLUGIN_ROOT}/skills/start/references/context-agents.md` を参照すること。

**以下のエージェントを並列起動する（#3 は BACKEND=linear のみ）:**

| Agent | 役割 | 入力 |
|-------|------|------|
| #1 Doc Resolver | 親 Issue・関連 Issue・Knowledge 直接参照を辿る | Issue ファイル内容、スラッグ |
| #2 Code Context | Issue 内のソースファイル参照を辿る + Git 状態取得 | Issue ファイル内容、`{WORK_DIR}`（F2.5） |
| #3 Linear Sync（BACKEND=linear のみ） | Linear API の最新状態との差分検出 | Issue ID、frontmatter 情報 |

**起動手順:**

1. `${CLAUDE_PLUGIN_ROOT}/skills/start/references/context-agents.md` を Read する
2. **必須**: 対象の Agent（local: 2 つ / linear: 3 つ）を**同一メッセージ内で並列起動する**（Agent tool call を 1 つのレスポンスに含める）。逐次起動しない（main の往復が増える）。起動は常に非同期（CC 2.1.302+）で、結果は体ごとの完了通知で届くので、**全 agent の結果が届くまで次のステップへ進まない**
   - Agent #1 Doc Resolver（subagent_type `issue-workflow:doc-resolver`）: Issue ファイル内容 + スラッグを渡す
   - Agent #2 Code Context（subagent_type `issue-workflow:code-context`）: Issue ファイル内容と `{WORK_DIR}` を渡す（git は `git -C {WORK_DIR}`、ソースファイルは `{WORK_DIR}` を前に付けた絶対パスで見させる）
   - Agent #3 Linear Sync（subagent_type `issue-workflow:linear-sync`。BACKEND=linear のみ、Phase 0.7 で MCP 利用可の場合のみ）: Issue ID + frontmatter を渡す
3. 全エージェントの完了を待つ（並列起動していれば最長エージェントの時間で揃う）
4. 各エージェントの結果を Phase F6 の報告に統合する

**注意:** Agent #1 が Knowledge を解決するため、Phase F3.7 の keyword ベース検索と結果が重複する場合がある。重複は Phase F6 でマージする。

### Phase F3.7: 関連 Knowledge の検索

Issue ファイルが存在し、内容を読み込めた場合に実行する。

1. `{DATA_DIR}/{slug}/knowledge/index.md` の存在を確認（Read）
2. **index.md が存在する場合:**
   - index.md を Read で読み込む
   - Issue のタイトル・概要・タスク内容からキーワードを抽出する
   - index.md の tags 列とキーワードを照合し、関連する knowledge を特定する
   - 関連する knowledge ファイルがあれば Read で内容を読み込む
3. **index.md が存在しない場合:**
   - `{DATA_DIR}/{slug}/knowledge/*.md` を Glob で列挙する
   - Grep でファイル本文からキーワードと一致する箇所を検索し、各ファイルのフロントマター（tags）と Issue のキーワードを照合する
4. **鮮度判定（stale チェック）:**
   - 関連する各 knowledge ファイルの frontmatter から `updated` フィールドを読み取る
   - 当日との差分を計算し、**60 日以上経過** している場合は `⚠️ stale?` マーカーを付与する
   - `updated` フィールドが存在しないファイルは、stale 判定をスキップ（マーカーなしで通常表示）
5. **報告:**
   - 関連する knowledge が見つかった場合、Phase F6 の報告に含める:
     ```
     **関連 Knowledge:**
     - `knowledge/{topic}.md` — {概要}（tags: {tags}, updated: 2026-04-30）
     - `knowledge/{stale-topic}.md` — {概要}（tags: {tags}, updated: 2026-01-15）⚠️ stale?
     - `knowledge/{legacy-topic}.md` — {概要}（tags: {tags}）
     ```
     - `updated` あり & 60 日以内: `updated: YYYY-MM-DD` を併記
     - `updated` あり & 60 日超過: `updated: YYYY-MM-DD` + `⚠️ stale?` マーカー
     - `updated` なし: 従来通り tags のみ表示
   - knowledge が0件の場合は何も表示しない

**stale 判定の意図:** 古い knowledge に引きずられて誤った設計を採るリスクを減らす。ユーザーに「これは古い情報の可能性がある」シグナルを出すのみで、自動的に除外はしない（最終判断はユーザー）。

### Phase F4: Issue ファイル新規作成

Issue ファイルが存在しない場合:

1. 「Issue ファイルが見つかりません。`/issue-create` で新規作成しますか？」と確認する（SKILL.md の Phase 1.7 が承認とみなす回は聞かない）
2. 承認されたら **Skill ツール**で `issue-create` を実行する（引数は F2 のスラッグ。linear の Phase 3 の ID は `{ISSUE-ID}`）。issue-create が起票できずに終えた回（Phase 0 の 2。メイン側への書き込みを止められた）は F5 以降へ進まず、その報告を伝えて終える
3. ユーザーが不要と判断した場合はスキップして Phase F6 へ
4. issue-create が Issue ファイルを作って戻った回は、work-mode.md の「issue-create から戻った回」を Read して従う

### Phase F5: 放置 Issue 検知 + Follow-up 通知

1. Glob で `{DATA_DIR}/*/issues/*.md` を検索し、全 Issue ファイルを列挙する
2. 各 Issue ファイルを Read し、以下の条件に合致するものを抽出する:
   - `status: in-progress` である
   - `last_active` フィールドが7日以上前である
3. 該当する Issue があれば警告を表示する:
   - 「以下の Issue が7日以上放置されています:」
   - Issue ID、タイトル、最終アクティブ日を一覧表示
4. `{DATA_DIR}/{slug}/follow-ups/*.md` を Glob で列挙し、`status: open` の件数をカウントする
5. open な follow-up があれば通知:
   - 「open な follow-up が {N}件あります。`/follow-up list` で確認できます」

### Phase F6: 作業準備完了報告

Phase F3〜F5 で収集した全情報を統合し、ユーザーに報告する。**Phase F7 の連携案内があれば Issue 情報の直後に差し込む**（末尾に置くと読まれない）:

- **判定**: F2.5 の `WORK_LINE`（常に先頭の 1 行。Issue 情報より前）
- **Issue 情報**: タイトル・ステータス（Phase F3.2 で書き換えた回は「status: backlog → in-progress（着手を記録）」。書き換えを止められた回は「status: backlog のまま（…）」。後回しの回は「status: backlog（F7 の締めで in-progress にする。作業のあるブランチへ移らずに終える回は、移った後の /start で）」）
- **今回のセッションでやること**: 引数（一覧から選んだ回は返信も）に書かれたやることを、そのまま再掲する（あれば）
- **未完了タスク一覧**: Issue ファイルのチェックリストから未完了項目を抽出（あれば）
- **前回セッションからの継続ポイント**: 更新履歴の最新エントリや進行中の作業内容
- **親 Issue コンテキスト**: Agent #1 の結果（親 Issue の背景・計画・スコープ外）（あれば）
- **関連 Issue**: Agent #1 の結果（関連 Issue の概要一覧）（あれば）
- **関連 Knowledge**: Agent #1 の直接参照結果 + Phase F3.7 の keyword 検索結果をマージ（あれば）
- **参照ソースファイル**: Agent #2 の結果（読み込んだファイルの役割サマリー）（あれば）
- **Git 状態**: Agent #2 の結果（コミット数・最新コミット・未コミット変更・変更規模）。F2.5 の候補が 2 件以上なら全候補の worktree・ブランチ・コミット数・未コミットの変更も並べる。Agent #2 の数と判定行の数が違うときは、`WORK_STATE` に関わらず判定行を正とし、差の理由を 1 句添える（判定行は `origin/<既定>` にあるコミットも除き、`.claude/` 配下の未追跡と写した `.env*` を数えない。existing-work.md の 5）。`branch` / `detached` / `prunable` の回は、Agent #2 が見たのが作業の無いチェックアウト（移る前 / 今の）であることも添える
- **Linear 同期**: Agent #3 の結果（ステータス差分・新規コメント）（BACKEND=linear のみ・あれば）
- **読み込んだプロジェクト doc**: 読み込んだファイル名
- **放置 Issue 警告**: 該当があれば表示（Phase F5）
- **debt サマリー**: `type: debt` の Issue 件数

### Phase F7: 進め方の確認（feature-dev / 軽量フロー）

Phase 1 で分類した `TASK_INTENT` と F2.5 の `WORK_STATE` で分岐する。`WORK_STATE = closed` と `detached` と `prunable` なら、`TASK_INTENT` に関わらず進め方の確認もテキスト案内も出さず、ブランチも作らない（判定行で報告・案内だけし、Phase CTX も書かない。`detached` でここで新しく始めると言われたら、existing-work.md の 2 のとおり決め直し（決め直した結果が worktree を持つ `fresh` なら、先に同 doc の 3 でそこへ移る）、Issue が `status: backlog` なら Phase F3.2 の 1 を決め直した `WORK_STATE` で行ってから（書き換えたら進め方の確認の前に 1 行で伝える）この Phase を通す。`prunable` は利用者が `git worktree prune` を打った後の /start で決め直す）。

**`TASK_INTENT = new` のとき（`start {ISSUE-ID} 新規タスク` 等）: F2.5 で既存の作業が見つからなければ（`none` / `fresh`）、`${CLAUDE_PLUGIN_ROOT}/skills/start/references/work-mode.md` を Read し、その「判断基準」で進め方を決める。決めきれない回だけ、同 doc の「決めた後」に従って聞く。**
`feature_dev_plan:` は見ない（省く判定を足した結果この導線が実質死んでいたのが元の設計）。決めた回も決めきれない回も、同 doc の「決めた後」と「記録」に従う（書く時機も「記録」にある）。上の `closed` / `detached` / `prunable` のほかに黙るのは、この Issue の作業（既定ブランチに無いコミットか未コミットの変更）が F2.5 で見つかった回（`here` / `moved` / `branch`）だけで、そのときは選択 UI を出さずブランチも作らず、続きとして扱う（進め方の指定がある回は下の `continue` の項）。下の `auto` の 2・3 と同じく、進捗が未記入なら `/issue-maintain` をテキストで案内するだけにする（GitHub issue #305 の完了条件「既存のコミットがあるのに、新規として着手の選択 UI とブランチ作成に進まない」。食い違いは判定行に「続き（引数は新規）」と書いてある）。利用者が既存は捨てて新しく始めたいと言ったら、existing-work.md の 2 のとおりこちらでは消さずに手順を案内し、その後の /start で決め直す。進め方を選んでもらう回の選択:

```
AskUserQuestion(
  question: "{ISSUE-ID} に着手します。進め方を選んでください",
  header: "進め方",
  multiSelect: false,
  options: [
    { label: "feature-dev", description: "8 phase で設計から実装まで通す（explorer/architect + spec ゲート + self-review）" },
    { label: "軽量フロー",   description: "8 phase なしで 実装 → 検証 → 動作確認 → self-review → 読み合わせ・文書整合 → commit → push + CI → Issue 更新 をガイドする（方針が決まっている変更向け）" },
    { label: "自分で進める", description: "ガイドなしで通常の作業に入る" },
  ]
)
```

- 「feature-dev」→ `Skill` tool で `feature-dev:feature-dev` を起動する。引数には `{ISSUE-ID}` を渡す（feature-dev の Phase 1.5 が Issue ファイルを読んで要件の出発点にする）。ブランチ未作成なら**起動する前に**下の「ブランチ未作成のとき」に従ってブランチを作る。今のチェックアウトや移り先がもうこの Issue のブランチだった回も、作った・移った回も、起動の直前に下の「Phase CTX の書き出し」を行う（後回しの回は F3.2 の書き換えの後。ブランチ作成を「スキップ」した回は書かない）。**feature-dev が有効でない**（`bash "${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh" feature-dev` が `0`。無効化した・未導入のどちらも）**なら、この選択肢を option から外す**（dormant。使えないプラグインを提案肢に出さない）
- 「軽量フロー」→ ブランチ未作成なら先に下の「ブランチ未作成のとき」に従ってブランチを作る（`type: investigation` の回は作らずに調べ始め、Phase CTX も書かない。実装へ進むと決まったか、コミットするものができた時点で、ブランチを作って Phase CTX を書く。調査だけで終わると、使わないブランチが残るため / GitHub issue #816）。今のチェックアウトや移り先がもうこの Issue のブランチだった回も、作った・移った回も、次に下の「Phase CTX の書き出し」を行う（後回しの回は F3.2 の書き換えの後。ブランチ作成を「スキップ」した回は書かない）。そのうえで `${CLAUDE_PLUGIN_ROOT}/skills/start/references/lightweight-flow.md` を Read し、その 8 Step（実装 → 検証 → 動作確認 → self-review → 読み合わせ・文書整合 → commit → push + CI → Issue 更新）に従って最後まで通す。feature-dev 非依存で、動作確認 / self-review / 読み合わせ / commit の委譲先（dev-workflow / code-review）は有効なら委譲し（文書整合は同じ issue-workflow の doc-sync）、無効か未導入なら手動手順にフォールバックする（読み合わせは手動の代わりが無いので skip。この選択肢自体は委譲先の有無に関わらず提示する）
- 「自分で進める」（自動では選ばない）→ 何も起動せず通常の作業に入る。同一セッションで再提案しない
- feature-dev 起動後は、`feature_dev_plan:` frontmatter への記載をユーザーに案内する（手動更新、または `/issue-maintain` で反映）

**ブランチ未作成のとき**（`WORK_STATE` が `none`、または `fresh` で選んだ候補がブランチだけ）: `${CLAUDE_PLUGIN_ROOT}/references/branch-setup.md` を Read し、その手順でブランチを作る。`fresh` なら `{BRANCH}` は候補の `branch`（`origin/` は外す）で、新しい名前を作らない。今のチェックアウトで切るか、worktree に分けてセッションごと移るか（移動は CLI なら `EnterWorktree`。未コミットの変更があれば worktree を推奨）を AskUserQuestion で 1 回聞く。worktree に移した回は、feature-dev の引数に worktree のパスを添え、Phase CTX の書き出し先を worktree 側にする（同 doc の 5）。F4 の issue-create で答えを受けた回は聞かない（例外は work-mode.md）

**`WORK_STATE = branch` のとき**（作業のあるブランチを checkout している worktree が無い）: `TASK_INTENT` に関わらず、F6 の後に同じ手順でそのブランチへ移る（`{BRANCH}` は候補の `branch`。`origin/` は外す）。`new` でも進め方の選択は出さない（上の `new` の項）。`here` / `moved` と、今のチェックアウトか移り先に残った `fresh` では何もしない（もうそこにいる）

**Phase F3.2 の後回しの回**（F3.2 の 1 で書き換えを後回しにした回だけ）: F7 の締めで 1 回だけ F3.2 の 1 を行う（work-mode.md の「記録」も同じ時点・同じファイルで行う）。締めは、feature-dev・軽量フローを起動する回はその直前、どちらも起動しない回（「自分で進める」・指定の無い `continue`・`feature_dev_plan:` で選択を省いた回）は F7 を終える時点。どれも start に戻らないので、起動した後には置かない。書き換える Issue ファイルは次で決める:
- ブランチへ移った回 → 移った先の Issue ファイル（まだ `status: backlog` なら書き換え、そのことを 1 行で伝える）。移った先に Issue ファイルが無い（メイン側にしか無い）ときは、今のチェックアウトの Issue ファイルを書き換え、`branch-setup.md` の 5 の DATA_DIR の項どおり移った先へ写す
- 選んだ候補がブランチだけの `fresh` で、移らなかった回（「自分で進める」・ブランチ作成の「スキップ」・`continue`・選択を省いた回）→ 今のチェックアウトの Issue ファイル（作業の無いブランチなので、後で移るときも衝突しにくい）
- `branch` で移らなかった回（ブランチ作成の「スキップ」）→ 書き換えず、「そのブランチへ移った後に `/start {ISSUE-ID}` し直すと in-progress に移る」と 1 行で案内する（Phase CTX も書かない。下の「Phase CTX の書き出し」）。今のチェックアウトを書き換えると、利用者がそのブランチへ移るときに未コミットの変更が `git switch` を止める

**Phase CTX の書き出し**（F7 の冒頭で黙る `closed` / `detached` / `prunable` の回と、`branch` で移らなかった回（上の「`WORK_STATE = branch` のとき」でブランチ作成を「スキップ」した回）と、`none` か、選んだ候補がブランチだけの `fresh` で、feature-dev・軽量フローの前の「ブランチ未作成のとき」でブランチ作成を「スキップ」した回と、ブランチを作らずに調べ始めた調査の回（作った時点で書く）を除く。`detached` を決め直した回は、決め直した後の `WORK_STATE` で判断する）: 上の F3.2 の後回しの回と同じ F7 の締めで 1 回だけ、「セッションコンテキスト書き出し」の Phase CTX を行う（`session-context-write.md`。時機と理由もそこにある）。feature-dev・軽量フローを起動する回はその直前、どちらも起動しない回は F7 を終える時点。後回しの回の書き換えと重なるときは、その後に書く。F6 の後、ブランチを作る・移る前には書かない（`branch:` が移る前のブランチになり、読む側が session-context を使わない）

**`TASK_INTENT = continue` のとき**: feature-dev の案内は出さない（やることが決まっているので選択 UI で止めるのは邪魔）。Phase F6 で「今回のセッションでやること」として意図を再掲するに留める。ただし利用者が引数か会話で進め方を指定した回は、`new` と `auto` も含め、既存の作業があっても work-mode.md を Read してその指定で進む（GitHub issue #816）。

**`TASK_INTENT = auto` のとき**: F2.5 の `WORK_STATE` で判定する（今のチェックアウトの HEAD ではなく、別の worktree とブランチまで見た結果）。判定に使うのは **既定ブランチに無いコミットと未コミットの変更**であり、Issue ファイルに計画が書かれているかではない。`issue-create` は起票時に計画・タスクを埋めるので、「計画が書いてあるか」で切ると未着手の Issue でも案内が出なくなる。

1. **新規**（`none` / `fresh`）:
   - 上の `new` と同じく work-mode.md で決め、決めきれない回だけ同 doc の「決めた後」に従って聞く
   - ただし `feature_dev_plan:` frontmatter が既に埋まっている場合は、実行済みとみなしてスキップする（利用者が会話で進め方を指定した回は除く。指定に従う）
2. **続き**（`here` / `moved` / `branch`）**+ 進捗がプレースホルダのまま**（作業が進んでいるのに Issue が未更新）:
   - 「作業がありますが Issue の進捗が未記入です。`/issue-maintain` で更新しますか？」とテキストで案内する（選択 UI は使わない）
3. **続き + 進捗も更新済み**:
   - この案内をスキップする

**戻せない操作**（本番データの削除・移行など）を実行する回は、`TASK_INTENT`・`WORK_STATE`・進め方によらず、work-mode.md の「決めた後」の「戻せない操作」に従う（work-mode.md を読んでいない回も、その項を Read する / GitHub issue #816）。

**表示位置**: テキスト案内（`auto` の 2 と、既存の作業がある `new`）は Phase F6 の報告の**末尾ではなく冒頭**（Issue 情報の直後）に置く。F6 の報告は knowledge / git / Linear 同期まで含めて長く、末尾の 1 行は読まれない。work-mode.md の「決めた後」の 1 行も同じ位置に置く。AskUserQuestion と、work-mode.md の U5 で中身を聞くメッセージは、F6 の報告を出し切った**後**に出す（選択 UI が出ると報告が読めなくなるため）。

> ブランチ作成直後（コミット0件）で実装前に仕様を固めたい場合は、仕様系プラグインの利用も案内できる（導入済みのもののみ・案内のみ）: bdd-spec=振る舞い仕様 (WHAT) / design-doc=技術設計 (HOW) / adr-keeper=設計判断 (WHY)。詳細なルーティングは `issue-create` の spec 選択フェーズに従う。

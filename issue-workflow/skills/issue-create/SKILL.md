---
name: issue-create
description: >
  Issue ファイルを 1 件、新規に作る。テンプレート選択・ブランチ自動作成・feature-dev への
  接続まで通す。Linear 連携時は、指定した既存 Issue 1 件を Linear MCP から取得してファイル化
  する（Linear からの取り込み＝1 件ぶんの新規起票）。`--create-only` なら Issue ファイルの書き込みで
  終え、ブランチ作成以降に進まない。
  トリガー: 「タスク作成」「Issue起票」「新しいタスク」「Issueファイル作成」「Linear の Issue をローカルに取り込む」「/issue-create」
  引数: [PROJECT-SLUG] [--create-only]（省略可）
allowed-tools:
  - mcp__linear__get_issue
  - mcp__linear__list_comments
  - Read
  - Write
  - Edit
  - Glob
  - Grep
  - Bash
  - Skill
  - AskUserQuestion
  - EnterWorktree
---

<!-- 正本依存（SSoT pin）。Phase 7 の 3 と末尾の、start から呼ばれた回の答えの引き継ぎは work-mode.md「issue-create から戻った回」を要約したもの。単独で起動した回の「はい」は、同 doc の「記録」のキーと行の書式を写している。正本が変わったら確認して pin を打ち直す -->
<!-- SSOT: issue-workflow/skills/start/references/work-mode.md#既存の作業がある回の指定 @1159a025 -->
<!-- SSOT: issue-workflow/skills/start/references/work-mode.md#issue-create @19e6ea20 -->
<!-- SSOT: issue-workflow/skills/start/references/work-mode.md#記録 @02c32c57 -->

# Issue Create

ユーザーからタスク情報をヒアリングし、テンプレートに基づいて Issue ファイルを新規作成する。

## 引数

- `--` で始まらない引数: プロジェクトスラッグ（Phase 1）
- `--create-only`: **起票だけで終える**。Phase 6 で Issue ファイルを書き込み、Phase 7 の 1（パスの報告）を済ませたら、最後に次の 1 行目を出して終える。Issue ファイルを書き込まずに終えた回は、どの Phase でやめても代わりに 2 行目を出す（Phase 0 の停止・Phase 0.7 の中断・Phase 2 の中止・入力の確認でやめた回・Phase 6 の返答でやめた回のどれも）:

  ```
  起票だけで終えた: {ISSUE-ID} {Issue ファイルの絶対パス}
  起票せずに終えた: {理由}
  ```

  - ブランチ作成・feature-dev 連携・次のアクションの案内・spec の選択（Phase 7 の 2〜4・Phase 8）には進まない。別のセッションが段取りを持っていて、起票だけを頼む回のための引数。ブランチを切る・repo を書くのは頼んだ側が決める
  - Issue は `status: backlog` で書く（Phase 6 の 2）。着手するのは頼んだ側で、着手までの間に放置検知（in-progress × `last_active` 7 日以上）に掛からないようにする。着手は start で行う（discover の起票と同じ扱い）
  - 承認は Phase 6 の 1 回だけにする。Phase 6 より前の、内容を決める確認は出さない: Phase 4 のテンプレートは迷っても聞かずに決め、Phase 5 の 4 で後発のコメントを採ったことと、Phase 5.4 で見つかった既存実装は、聞かずに Phase 6 の提示に並べる（直す・やめるは Phase 6 の返答で受ける）。入力が足りないときの確認はすべて残す: Phase 0.7（Linear MCP が使えない）・Phase 1（スラッグが決まらない）・Phase 3（Linear の Issue ID の受け取りと手動入力）・Phase 5 の 1〜2（タイトル・概要が依頼に無い）。これらの確認でやめた回も書き込まずに終えた回なので、`起票せずに終えた: {理由}` を出す
  - 終わりの 2 行は、頼んだ側が、引数が効いたかを見分けるためのもの。引数を知らない版はどちらも出さない（Phase 7 の 2 へ進むか、`--create-only` をスラッグと取り違えて Phase 2 で止まる）ので、どちらも無ければ版が古い
  - BACKEND=local で Phase 3 の採番の後にやめた回は、2 行目の理由の末尾に `（{ISSUE-ID} は欠番）` を添える（採番は書き込みより前に確定するので、その番号はもう使われない。頼んだ側が欠番の理由を辿れるように）
  - 付けない回の挙動は変えない

## ワークフロー

### Phase 0: backend 検出（全スキル共通）

<!-- BACKEND-DETECT:START -->
1. Glob で `.claude/indie/*/` と `.claude/linear/*/` を確認する。「dir が存在し、かつプロジェクト slug サブディレクトリを 1 つ以上持つ」場合のみ有効な backend とみなす（空 dir・残骸は無効）
2. 1 で両方とも無効なら、linked worktree の中かを確かめる（`git rev-parse --absolute-git-dir` と `git rev-parse --path-format=absolute --git-common-dir` が違えば worktree）。worktree なら、メインのチェックアウト（後者の親 dir）の下の 2 つを同じ述語で確かめ直し、以降の判定はその結果で行う。その場合の DATA_DIR はメインのチェックアウト側の絶対パス（例: `/path/to/repo/.claude/linear`）にする — Issue ファイルを gitignore している repo では worktree の中にデータ dir が無いため
   - worktree のセッションがメインのチェックアウトの `.claude/` の下（この fallback した DATA_DIR を含む）へ書く Edit / Write は、隔離された worktree のセッションだと Claude Code に止められる（`is in the base repo's shared .claude/ directory` と返る）。読むことは止められない。止められたら、メインのチェックアウトへ Bash で書く・コピーするといった回り込みをせず、その回のメイン側への書き込みはそれ以上試さない。書けなかった項目（ファイル・キー・書くはずだった値）を最終報告の「DATA_DIR に未反映」に並べ、残りの手順は進める（反映は worktree の外のセッションで行う）。ただし採番（`counter.txt`）か、Issue・follow-up ファイルの新規作成が止められた回は、止められた時点で後続の手順（ブランチ作成・他スキルへの引き継ぎ・完了の報告）へ進まずに終え、「<書けなかったファイル> を書けなかった（worktree の外のセッションで起動し直す）」と決めた内容を報告する — 採番が確定しないまま進むと、外のセッションが同じ番号を採る
3. `.claude/indie` のみ有効 → `BACKEND=local` / `DATA_DIR=.claude/indie`。`.claude/linear` のみ有効 → `BACKEND=linear` / `DATA_DIR=.claude/linear`。無効な残骸 dir がもう一方にある場合は警告を一言添えて継続する
4. **両方有効** → エラーとして停止する。両 dir の slug 一覧・issues 件数・最終更新日を並べて提示し、どちらを正とするか決めて他方を退避（rename）または削除する片寄せを案内する
5. **どちらも無効** → `/issue-workflow:init` の実行を案内して終了する

以後の `{DATA_DIR}` は検出したデータディレクトリ、`BACKEND` は判定結果を指す。
<!-- BACKEND-DETECT:END -->

`--create-only` のときは、4・5 で止まる回も `起票せずに終えた: {理由}` を出して終える（上の区間は全スキル共通の複製なので、ここに書く）。

### Phase 0.7: Linear MCP 利用可能性チェック（BACKEND=linear のみ）

1. Phase 3 の `get_issue` 呼び出しを試みる（Phase 3 と兼用）
2. ツールが見つからない・接続エラーの場合:
   - **AskUserQuestion** で続行/中断を確認する:
     - question: "Linear MCP が利用できません。MCP なしで続行する場合、Issue 情報は手動入力になります。"
     - header: "Linear MCP 未検出"
     - options:
       1. label: "続行" / description: "Issue 情報を手動入力して作成する"
       2. label: "中断" / description: "スキルを中断する"
   - 「中断」選択時: スキルを終了する（`--create-only` のときは `起票せずに終えた: {理由}` を出して終える）
   - 「続行」選択時: 以後は**手動入力経路**として進む（Phase 3 の Linear 取得をスキップ）
3. 正常に応答が返った場合: そのまま通常フローに進む

### Phase 1: プロジェクトスラッグの特定

1. コマンド引数で指定されていればそれを使う
2. 未指定なら現在のブランチ名から推定を試みる（`git branch --show-current`）
3. 推定できなければユーザーに確認する

### Phase 2: プロジェクトの存在確認

`{DATA_DIR}/{slug}/` が存在しない場合、`/issue-workflow:init {slug}` の実行を案内して処理を中止する（`--create-only` のときは `起票せずに終えた: {理由}` を出して終える）。

### Phase 3: Issue ID の確定

#### BACKEND=local: ローカル採番

1. `{slug}` にハイフンが入っていれば、作る Issue の ID を start などが読めないことと、直し方（`${CLAUDE_PLUGIN_ROOT}/references/issue-id.md`）を先に伝える（採番は続ける）。 `{DATA_DIR}/{slug}/counter.txt` を Read で読み取る
2. `{SLUG大文字}-{番号}` 形式で Issue ID を生成する（例: `MYAPP-3`）
3. **先に `counter.txt` を +1 して Write（採番を確定）**。issue ファイル Write より前に確定することで、途中中断時に同じ番号が再採番されてファイルを上書きするのを防ぐ（discover / follow-up と同一方式）

#### BACKEND=linear: Linear から取得

1. Issue ID をユーザーから受け取る（start から渡される場合もある。採番は Linear 側が持つため counter.txt は使わない）
2. Linear MCP `get_issue` でタイトル・説明・プロジェクト情報を取得し、続けて `list_comments(issueId={issueId}, limit=50)` でコメントも取得する（Phase 0.7 で取得済みの場合は再利用する）
   - **本文だけで判断しない**。Linear の description は起票時のスナップショットで、その後の仕様変更・スコープ削減・保留理由はコメント側に書かれる。本文だけを見て状態を断定すると、誤った前提のまま Issue ファイルに固定される
   - コメント件数が `limit` に達した回は「上限に当たったので古いコメントは読んでいない」と明示する。黙って最新 50 件だけで Issue を組み立てない
3. 取得できない場合（手動入力経路）はユーザーに手動入力を依頼する

### Phase 4: テンプレート選択

タスクの性質に応じてテンプレートを自動判定する:

| type | 用途 | 判断基準 |
|------|------|----------|
| bugfix | 小規模な修正 | バグ修正、typo、設定変更など影響範囲が限定的 |
| feature | 機能開発・リファクタ | 新機能追加、既存機能の改修、リファクタリング |
| investigation | 調査・分析 | 原因調査、パフォーマンス分析、技術選定 |
| debt | 技術的負債の解消 | コード品質改善、依存関係更新、非推奨 API の移行 |

- 確信度が高い場合（obvious な bugfix / debt）は判断根拠を1文で示してそのまま進む
- 判断に迷う場合は **AskUserQuestion** でテンプレートを確認する:
  - question: 「{type} テンプレートを推奨します（{根拠1行}）。使用するテンプレートを選択してください」
  - header: "テンプレート"
  - options:
    1. label: "bugfix" / description: "バグ修正・typo・設定変更など影響範囲が限定的"
    2. label: "feature" / description: "新機能追加・既存機能の改修・リファクタリング"
    3. label: "investigation" / description: "原因調査・パフォーマンス分析・技術選定"
    4. label: "debt" / description: "コード品質改善・依存関係更新・非推奨 API の移行"
  - `--create-only` のときは迷っても聞かず、推奨の type と根拠 1 行で進む（Phase 6 の承認で直せる）
- スコープサイズは**全 type で必須**（`check-scope-size` hook のリアルタイム警告とスコープ超過チェックの前提）。**どの type も自分で決め、質問はしない**:
  - 基準は `## 進捗` に並ぶ見込みのタスク数が収まる最小のサイズ。上限は `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/scope-size.py" limits` で引く（値を書き写さない）。目安: `small` は 1-2 日 / `medium` は数日〜1 週間 / `large` は 1 週間以上
  - feature / investigation は依頼の内容から見積もる。Phase 5〜5.4 で分かった内容で見積もりが変わったら、Phase 6 の生成時に直す
  - bugfix / debt はテンプレ既定値 `small` を使う（明らかに大きい場合だけ上げる）
  - 決めた値と根拠を 1 行で示す（例: 「scope_size: medium（API・UI・テストの 3 層で 5〜6 タスクの見込み）」）。利用者は Phase 6 の承認で直せる
  - 以前は feature だけ AskUserQuestion で聞いていたが、回答がほぼ毎回「任せる」で、frontmatter を書き換えれば後から直せる値なので聞かない
- テンプレートは以下を Read で読み込む:
  - `${CLAUDE_SKILL_DIR}/references/{type}.md`

### Phase 5: Issue 情報のヒアリング

1. ユーザーにタイトルを確認する
2. ユーザーに概要（説明）を確認する
3. 既にユーザーが説明している場合はそれを使い、重複して聞かない
4. BACKEND=linear で `get_issue` からタイトル・説明を取得できている場合はそれを使い、ヒアリングをスキップする。**このとき Phase 3 で取得したコメントも材料に含める** — 本文と食い違う記述（仕様変更・スコープ削減・保留）がコメントにあれば後発のコメント側を採り、どのコメントを採ったかを 1 行で示してユーザーに確認する
   - `--create-only` のときは聞かずに後発のコメント側を採り、どのコメントを採ったかを Phase 6 の提示の冒頭に並べる（本文の側に戻すかは Phase 6 の返答で受ける）

### Phase 5.4: コードベース現状確認

Issue の内容が確定した段階で、対象コードの現状を軽く確認し「すでに実装済みの機能に対する Issue 起票」を防ぐ。

> BACKEND=linear で Linear MCP から Issue を取得できた通常経路では、この Phase をスキップしてよい（重複は Linear 側で管理される）。手動入力経路では実施し、あわせて `{DATA_DIR}/{slug}/issues/*.md` を Glob/Grep で走査して同一トピックの既存 Issue が無いかも確認する。

1. **キーワード抽出**: Issue のタイトル・概要から具体的な対象を示すキーワードを抽出する
   - 例: 「Home ページ実装」→ `Home`, `HeroSection`, `page.tsx`
   - 例: 「ユーザー認証の追加」→ `auth`, `login`, `signIn`
2. **コードベースの確認**:
   - Glob でファイルパスの存在確認（例: `src/app/**/page.tsx`, `**/*Auth*.{ts,tsx}`）
   - Grep でキーワードの実装有無を確認（例: `HeroSection`, `signIn(`）
   - 依頼の言葉だけでなく、同じ概念の別名でも探す（「認証」なら `auth` / `session` / `login` / `credential`）
3. **判定と提示**:
   - 確認結果が空 or 関連薄: 探した場所と語（Glob のパターン・Grep の語）を 1 行で報告して Phase 5.5 へ進む（「無かった」を検証できる形で残す）
   - **既存実装が見つかった場合**: ヒット箇所（ファイルパス + 1行サマリー）をユーザーに提示し、**AskUserQuestion** で確認する:
     - question: 「該当機能がすでに実装されている可能性があります。Issue 起票を続けますか？」
     - header: "起票判断"
     - options:
       1. label: "続行" / description: "別の観点での Issue として起票する"
       2. label: "スコープ変更" / description: "タイトル・概要を調整してから起票する"
       3. label: "中止" / description: "Issue 起票を取りやめる"
     - `--create-only` のときは聞かずに Phase 5.5 へ進み、ヒット箇所を Phase 6 の提示の冒頭に並べる（続行・スコープ変更・中止は Phase 6 の返答で受ける）
4. **軽量運用**:
   - 確認は 3〜5 回以内の Glob/Grep に留める（全網羅ではない）
   - bugfix / investigation / debt は対象コードが明確なことが多いので、この Phase はスキップしてよい（feature 時に特に有効）

### Phase 5.5: 関連ナレッジの検索（knowledge / ADR / 完了 Issue）

Issue の内容が確定した段階で、過去の蓄積から「この問題を過去に解いた・判断したことがないか」を検索し、関連するものを起票フローで提示する（蓄積→活用の導線を閉じる）。検索は grep ベースの安価な絞り込みのみとし、embedding 等の高コスト処理・環境依存は持ち込まない（ファネル先頭の絞り込み）。

まず Issue のタイトル・概要から検索キーワードを 2〜4 個抽出する（固有名詞・機能名・エラー語・ドメイン語を優先）。以降の grep は Bash で実行する（例: `grep -rliE "<kw1>|<kw2>" <dir> 2>/dev/null`）。

**1. knowledge**
1. `{DATA_DIR}/{slug}/knowledge/index.md` があれば Read し、tags 列とキーワードを照合する
2. index.md が無ければ `{DATA_DIR}/{slug}/knowledge/*.md` を Glob し、各フロントマター（tags）と照合する
3. 併せてキーワードで `{DATA_DIR}/{slug}/knowledge/` を grep し、tags に載らない本文一致も拾う

**2. 完了 Issue**
- `{DATA_DIR}/{slug}/issues/` をキーワードで grep し、ヒットしたファイルのうち frontmatter が `status: completed`（または `canceled`）のものを「過去に解いた/判断した類似 Issue」として抽出する（未完了 Issue との重複起票チェックとは目的が別なので、ここでは過去に解決・判断済み＝completed / canceled に絞る）

**3. ADR（dormant・adr-keeper 導入時のみ）**
- `.claude/adr/` が存在する場合のみ `.claude/adr/*.md` をキーワードで grep し、関連する設計判断を抽出する。ディレクトリが無ければ skip（未導入時は完全にスキップ・後方互換）

**関連が 1 件以上見つかった場合:**
- **見つかったものは全部採用する。どれを使うかを利用者に選ばせない**（以前は選ばせていたが、ほぼ毎回全部が選ばれていた）。種別ラベル付きで一覧を示して次へ進む:
  ```
  過去の関連ナレッジ（N 件。すべて備考に載せる。不要なものは Phase 6 の承認で外せる）:
  - [knowledge] `knowledge/{topic}.md` — {概要}（tags: {tags}）
  - [却下] `knowledge/{topic}.md` — {却下した概念}
  - [完了Issue] `issues/{ID}.md` — {タイトル}
  - [ADR] `adr/{file}.md` — {タイトル}
  ```
- 全件を Issue ファイルの「備考」セクションに種別ラベル付きの関連リンクとして書く。不要なものは利用者が Phase 6 の承認で外せる
- ヒットした ADR は Read し、Issue の内容とぶつかるなら「備考」に ADR の id・ぶつかる点・見直す理由を 1 行で書く（黙って上書きしない。見直すなら ADR の supersede が別途要る）
- ヒットした knowledge のうち frontmatter が `kind: rejected`（却下記録）のものも Read し、一覧のラベルを `[却下]` にする。Issue の内容が却下した概念と一致するなら、「備考」に却下記録のファイル名と一致する点を 1 行で書く（選ばせていた頃は選んだものを Read して見せており、却下理由が目に入るのはその経路だけだった）
- 1 件も見つからなければ何も追記せず次 Phase へ進む（ノイズを出さない）

### Phase 6: Issue ファイル生成

1. **配置先**
   - `{DATA_DIR}/{slug}/issues/{ISSUE-ID}.md`

2. **frontmatter の記入**
   - `status: in-progress`（`--create-only` のときは `backlog`。着手は頼んだ側が決める）
   - BACKEND=local: `id: {ISSUE-ID}` / BACKEND=linear: `linear: {ISSUE-ID}`（Linear のプロジェクト情報があれば `project:` も記入）
   - `type: {選択したtype}`
   - `scope_size: {small|medium|large}`（全 type 必須。Phase 4 で決めた値。Phase 5〜5.4 で見積もりが変わっていれば直した値）
   - `created: {今日の日付}`
   - `last_active: {今日の日付}`
   - `pr: ""` (空欄)

3. **本文の生成**
   - テンプレートの構造に従う
   - ユーザーから得た情報（BACKEND=linear では Linear の description）を「概要」セクションに反映する
   - プレースホルダはそのまま残し、ユーザーが後から埋められるようにする

4. **writing-polish 推敲 → ユーザー承認**
   - 提示前に Phase 6.5（writing-polish 連携）を実行し、本文を推敲済みにする
   - 推敲済みの Issue ファイル内容をユーザーに提示する
   - 承認を得てからファイルを書き込む
   - `--create-only` のときは、これが唯一の承認になる。提示の冒頭に、聞かずに決めたもの（Phase 4 の type と scope_size の根拠・Phase 5 の 4 で採ったコメント・Phase 5.4 のヒット箇所）を並べる。返答で直されたら、type が変わったときは Phase 4 のテンプレートを読み直し、frontmatter の `type` と `scope_size` を直して 3 から、タイトル・概要が変わったときは Phase 5.4 から生成し直し、もう一度提示する。type とタイトル・概要の両方が変わったときは、テンプレートを読み直してから Phase 5.4 から生成し直す。それ以外の直し（scope_size・備考の関連リンク・本文の文言）はその箇所だけを直して、もう一度提示する。生成し直すときも、返答で外したもの・直した文言は残す。やめると返されたら書き込まずに `起票せずに終えた: {理由}` を出して終える

### Phase 6.5: writing-polish 連携（本文添削・必須）

Phase 6 ステップ3 で本文を生成した後、ステップ4（ユーザー提示・書き込み）の前に writing-polish へ渡して推敲する。`writing-polish` が有効なら**必ず**実行する。無効か未導入のときだけ skip（プラグイン独立性のため。後方互換）。

1. 有効かの判定（有効なものだけを見る判定。`${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh` が user → project → local の settings の明示値で `1` / `0` を出す）:
   ```bash
   echo "WRITING_POLISH=$(bash "${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh" writing-polish)"
   ```
   `WRITING_POLISH=0` → 本 Phase を skip。
2. `WRITING_POLISH=1` のとき、`Skill` tool で `writing-polish:writing-polish` を `--embed --tone issue` で呼び、本文の散文部分を渡す。
3. 返ってきた推敲済みテキスト（`POLISH_RESULT_START`〜`POLISH_RESULT_END` マーカー間のみ抽出。サマリ・変更点リストは本文に含めない）を本文の代わりに使う。ただし **テンプレート構造（type 別テンプレートの見出し階層）・frontmatter・プレースホルダ・相対パスリンク・Linear collapsible（`+++`。BACKEND=linear のみ）は変更しない（構造を壊す結果は破棄し元案を使う）**。変更があれば何を変えたか一言添える。
4. fallback: 呼び出し失敗時は warning を出し、添削前の本文で完了する。

### Phase 7: 後処理

1. 作成したファイルの絶対パスを報告する（採番は Phase 3 で確定済みのため、ここでは `counter.txt` を触らない）
   - **`--create-only` のときはここで終える**: 2〜4 と Phase 8 に進まず、`## 引数` の終わりの 1 行目（`起票だけで終えた: …`）を最後に出す
2. **ブランチ作成（両 backend）**: 今のブランチ名に Issue ID が含まれていなければ、`${CLAUDE_PLUGIN_ROOT}/references/branch-setup.md` を Read し、その手順でブランチを作る。どこに作るかは同 doc の 2 で 1 回聞く（worktree への移動は CLI なら `EnterWorktree`）。ブランチ名の規則・worktree の作成・作業ディレクトリの移動・移動後の DATA_DIR の扱い・「スキップ」を選んだ回の案内は同 doc が正本
   - start の Phase F4 から呼ばれ、作った Issue の ID が start に渡された ID と違う回は、同 doc の 0 の前に F2.5 の `WORK_STATE` で分ける。`none` / `fresh` は、作った ID で新しいブランチ名を作る（`fresh` の候補は渡された ID のブランチなので使わない）。`here` / `moved` は、もう作業のあるブランチにいるので聞かずに 3 へ進む
   - start の Phase F4 から呼ばれ、`WORK_STATE` が `detached` / `prunable` の回は、ID が違う回も含めて、聞かずにブランチも作らず 3 へ進む（作業がほかの worktree に見つかっていて、start の F7 もブランチを作らない）。`{DATA_DIR}` を git で追跡している repo では、同 doc の「スキップした回の案内」のうち、ファイルの置き場所だけを伝える
3. **feature-dev 連携確認**: 次のどれかに当たれば聞かずに 4 へ進む。どれにも当たらなければ **AskUserQuestion** で確認する
   - feature-dev が有効でない（`bash "${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh" feature-dev` が `0`）
   - start の Phase F4 から呼ばれ、利用者が引数か会話で進め方を指定している（start の F7 がその指定で進む）
   - start の Phase F4 から呼ばれ、`WORK_STATE` が `detached` / `prunable`（扱いは start の F7）
   - start の Phase F4 から呼ばれ、`WORK_STATE` が `branch` で、2 で「スキップ」と答えた（作業のあるブランチへ移っていないので、「はい」でも始められない）

   質問:
   - question: "feature-dev で実装計画を立てますか？（ブランチを切った直後が最もコンテキストがそろっています）"
   - header: "feature-dev"
   - options:
     1. label: "はい" / description: "feature-dev で実装計画を立てる"
     2. label: "いいえ" / description: "後で自分でやる"

   **start の Phase F4 から呼ばれた回の「はい」**: ここでは feature-dev を起動しない。4 と Phase 8 を飛ばし、同じターンのまま start の Phase F5 へ進む。start の F7 が、進め方の記録（`work_mode`）と session-context を書いてから、下の prompt で起動する（ここで起動すると start に戻らず、どちらも残らない）。

   **単独で起動した回の「はい」**: feature-dev を起動する前に、`${CLAUDE_PLUGIN_ROOT}/skills/start/references/work-mode.md` の「記録」を Read し、start と同じ形で Issue ファイルに残す（feature-dev は進め方を Issue ファイルに書かないので、ここで残さないと振り返りで「記録なし」に数えられる）。値は `work_mode: feature-dev`・`work_mode_by: asked`、更新履歴の行は `進め方を決めた: feature-dev（asked）— issue-create で feature-dev を選んだ`。2 で worktree へ移り、Issue ファイルを写した回は worktree 側に書く。

   **「はい」選択時の upfront 引き継ぎ**（Phase 5.4-5.5 の調査結果を feature-dev 側で再走査させないため、以下を必ず prompt に含めて呼び出す）:

   ```
   /feature-dev {ISSUE-ID}: {タイトル}

   ## Issue コンテキスト
   - Issue ファイル: `{DATA_DIR}/{slug}/issues/{ISSUE-ID}.md`
   - type: {type}, scope_size: {scope_size}
   - Linear URL: {get_issue から取得した URL（BACKEND=linear のみ）}
   - 概要: {Phase 5 で収集した概要}

   ## Phase 5.4 コードベース調査結果
   - 確認済みファイル: {パス一覧}
   - 既存実装の有無: {あれば該当箇所のサマリー}

   ## Phase 5.5 関連ナレッジ（knowledge / ADR / 完了 Issue）
   - {Issue ファイルの「備考」に残った knowledge / ADR / 完了 Issue（Phase 6 の承認で外したものを除く。ファイル名と種別ラベル）}

   ## 親 Issue（frontmatter の parent: に値がある場合）
   - [{PARENT-ID}] {タイトル} — 背景・計画のサマリー

   ## 作業場所（ステップ 2 で worktree に分けた場合のみ）
   - worktree: `{WORKTREE}`（作成・移動済み。新しく作らない）

   上記の context を前提に、実装計画を策定してください。
   ```

   feature-dev 実行後、`feature_dev_plan:` frontmatter に生成された計画ファイルのパスを記載することをユーザーに案内する（手動更新、または `/issue-maintain` で反映）。
4. 次のアクションを案内する:
   - 計画の記入（feature の場合）
   - 調査の開始（investigation の場合）
   - 修正の着手（bugfix の場合）
   - 対応方針の検討（debt の場合）

### Phase 8: spec 選択（着手前の仕様化ルーティング）

実装に入る前に「どの仕様 (spec) を先に書くか」を判定する。`--create-only` の回はこの Phase に入らない（Phase 7 の 1 で終えている）。仕様系プラグイン（bdd-spec / design-doc / adr-keeper）が 1 つも有効でなければ skip（dormant・後方互換 100%）。feature-dev に引き継ぐ場合（Phase 7 で「はい」、または start の Phase F4 から呼ばれて利用者が feature-dev を指定し、feature-dev が有効な回）は、WHAT/HOW を feature-dev が内部 Phase で生成するため、この Phase を飛ばす（feature-dev を使わない経路でのみ働く）。

1. **dormant 判定**（有効なものだけを見る判定。`${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh` が user → project → local の settings の明示値で `1` / `0` を出す）:
   ```bash
   P="${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh"
   echo "SPEC_BDD=$(bash "$P" bdd-spec) SPEC_DD=$(bash "$P" design-doc) SPEC_ADR=$(bash "$P" adr-keeper)"
   ```
   - 3 つとも 0（いずれの spec プラグインも有効でない。無効か未導入）→ 本 Phase を skip

2. **自動推奨（判定表）**: type と Issue の性質から推奨を 1 つ決める。WHAT / HOW / WHY は排他ではない（大きめの feature は bdd-spec で WHAT を固めてから design-doc で HOW、のように併用してよい）。推奨が有効でない spec を指す場合（例: design-doc 推奨だが `SPEC_DD=0`）は有効な次点か「不要」にフォールバックする。

   共有 3 軸コア（正本: `.claude-plugin/lib/routing-axes.md`。spec-advisor と同期・quality-check が検証。**編集時は正本と全消費サイトを同時更新**）:

   <!-- ROUTING-AXES:START -->
   | 軸 | シグナル | 委譲先 | 出力先 |
   |---|---|---|---|
   | **WHAT** | ユーザー可視な振る舞い・受け入れ条件が中心（新機能・仕様変更） | `bdd-spec:create-spec` | Scenario/Examples を `features/` に |
   | **HOW** | 技術方式の選定・代替案比較・複数 Issue/コンポーネントに波及 | `design-doc:design-doc` | トレードオフ比較を `.claude/designs/` に |
   | **WHY** | 単一の重要な設計判断（ライブラリ・方針）を理由ごと残す | `adr-keeper:adr` | 決定を `.claude/adr/` に append-only |
   <!-- ROUTING-AXES:END -->

   type 別の追加判定（このワークフロー固有・同期対象外）:

   | type / シグナル | 推奨 |
   |---|---|
   | 影響範囲が限定的な修正・typo・設定変更（bugfix） | **不要** — 仕様化コストが見合わない → 直接実装 |
   | 原因調査・分析（investigation） | **不要**（結論で方針が決まれば adr）— 調査は Issue 本文で十分 |
   | 技術的負債の解消（debt） | **不要**（移行方式が大きいなら design-doc）— 小さな改善は直接着手、大きな移行は HOW を design-doc に |

3. **提示（自動推奨 → 低確信時のみ質問）**:
   - **確信度が高い**（bugfix / debt → 不要、明確な新機能 → bdd-spec 等）: 推奨と根拠を 1 文で示してそのまま進む（「不要」なら何も起動しない）
   - **迷う**: **AskUserQuestion** で確認する（**導入済みの spec のみ** option 化、推奨を先頭に `(推奨)`、「不要」を必ず含める）:
     - question: 「着手前に仕様を書きますか？{推奨} を推奨します（{根拠1行}）」
     - header: "spec 選択"
     - options（導入済みのもののみ提示。例）:
       1. label: "bdd-spec (推奨)" / description: "振る舞い仕様 (WHAT) を Scenario で先に固める"
       2. label: "design-doc" / description: "技術設計 (HOW)・代替案比較を永続化"
       3. label: "adr-keeper" / description: "単一の設計判断 (WHY) を記録"
       4. label: "不要" / description: "仕様化せず直接実装に入る"

4. **委譲（dormant・失敗時 fallback）**: 選択された spec skill を `Skill` tool で起動する:
   - bdd-spec → `bdd-spec:create-spec`（Issue から role/want/why を渡せれば非対話 API、不足なら通常起動）
   - design-doc → `design-doc:design-doc`（new モードで代替案比較を grill）
   - adr-keeper → `adr-keeper:adr`（new モード。export 非対話 API は無いので通常起動。生成された ADR パスを Issue の「参考資料」に記録）
   - 「不要」→ 起動せず完了
   - fallback: 起動失敗時は warning を出し、Issue ファイルのまま完了する（spec 化は任意機能・フローを止めない）

**start の Phase F4 から呼ばれた回は、この Phase を終えた後（skip した回も）、同じターンのまま start の Phase F5 へ進む**。Skill tool で呼ばれたスキルは呼び出し元と同じ会話の中で動くので、ここで止まると作業準備の報告（F6）と進め方の決定（F7）が実行されない（GitHub issue #715）。Phase 7 の 2 と 3 の答えは start の F7 へ引き継ぎ、F7 は聞き直さない。Phase 7 の 3 で「いいえ」と答えた回と聞かなかった回は F7 が進め方を決め（「いいえ」の回は feature-dev を選ばない）、「はい」の回は F7 が feature-dev を起動する。Issue ファイルを書かずに終えた回（Phase 0.7 の「中断」・Phase 2 の中止・入力の確認や Phase 6 の承認でやめた回など。Phase 2 の中止では init の案内も残す）は、起票しなかったことを 1 行で伝え、同じターンのまま start の Phase F6 へ進む。書き込みを止められて起票できなかった回は、start の F4 の 2 のとおり、先へ進まない。単独で起動した回は、ここで終える（Phase 7 の 3 で feature-dev に引き継いだ回は、feature-dev の手順をそのまま続ける）。

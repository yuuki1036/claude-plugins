---
name: follow-up
description: >
  開発中に発生した follow-up タスクの記録・一覧・Issue昇格を管理する。
  トリガー: 「follow-up」「後でやる」「別タスク」「切り出し」「todo メモ」
  「フォローアップ記録」「/follow-up」「/follow-up list」「/follow-up promote」
allowed-tools:
  - mcp__linear__save_issue
  - mcp__linear__get_issue
  - Read
  - Write
  - Edit
  - Glob
  - Bash
  - Skill
  - AskUserQuestion
  - EnterWorktree
---

# Follow-up タスク管理

## 概要

開発中に発生した follow-up タスクを低摩擦で記録し、後から Issue に昇格できる仕組み。
follow-up ファイルは `{DATA_DIR}/{slug}/follow-ups/` に配置する。

## Phase 0: backend 検出（全スキル共通）

<!-- BACKEND-DETECT:START -->
1. Glob で `.claude/indie/*/` と `.claude/linear/*/` を確認する。「dir が存在し、かつプロジェクト slug サブディレクトリを 1 つ以上持つ」場合のみ有効な backend とみなす（空 dir・残骸は無効）
2. 1 で両方とも無効なら、linked worktree の中かを確かめる（`git rev-parse --absolute-git-dir` と `git rev-parse --path-format=absolute --git-common-dir` が違えば worktree）。worktree なら、メインのチェックアウト（後者の親 dir）の下の 2 つを同じ述語で確かめ直し、以降の判定はその結果で行う。その場合の DATA_DIR はメインのチェックアウト側の絶対パス（例: `/path/to/repo/.claude/linear`）にする — Issue ファイルを gitignore している repo では worktree の中にデータ dir が無いため
   - worktree のセッションがメインのチェックアウトの `.claude/` の下（この fallback した DATA_DIR を含む）へ書く Edit / Write は、隔離された worktree のセッションだと Claude Code に止められる（`is in the base repo's shared .claude/ directory` と返る）。読むことは止められない。止められたら、メインのチェックアウトへ Bash で書く・コピーするといった回り込みをせず、その回のメイン側への書き込みはそれ以上試さない。書けなかった項目（ファイル・キー・書くはずだった値）を最終報告の「DATA_DIR に未反映」に並べ、残りの手順は進める（反映は worktree の外のセッションで行う）。ただし採番（`counter.txt`）か、Issue・follow-up ファイルの新規作成が止められた回は、止められた時点で後続の手順（ブランチ作成・他スキルへの引き継ぎ・完了の報告）へ進まずに終え、「<書けなかったファイル> を書けなかった（worktree の外のセッションで起動し直す）」と決めた内容を報告する — 採番が確定しないまま進むと、外のセッションが同じ番号を採る
3. `.claude/indie` のみ有効 → `BACKEND=local` / `DATA_DIR=.claude/indie`。`.claude/linear` のみ有効 → `BACKEND=linear` / `DATA_DIR=.claude/linear`。無効な残骸 dir がもう一方にある場合は警告を一言添えて継続する
4. **両方有効** → エラーとして停止する。両 dir の slug 一覧・issues 件数・最終更新日を並べて提示し、どちらを正とするか決めて他方を退避（rename）または削除する片寄せを案内する
5. **どちらも無効** → `/issue-workflow:init` の実行を案内して終了する

以後の `{DATA_DIR}` は検出したデータディレクトリ、`BACKEND` は判定結果を指す。
<!-- BACKEND-DETECT:END -->

## コマンド

| コマンド | 動作 |
|----------|------|
| `/follow-up` | 新規 follow-up を作成 |
| `/follow-up new` | 新規 follow-up を作成 |
| `/follow-up list` | open な follow-up 一覧を表示 |
| `/follow-up promote [FILE]` | 指定した follow-up を Issue に昇格 |

---

## ファイルフォーマット

### 配置先

`{DATA_DIR}/{slug}/follow-ups/{YYYYMMDD}-{kebab-slug}.md`

ファイル名の `{kebab-slug}` はタイトルの kebab-case 短縮（例: `20260403-fix-null-pointer.md`）。
同日に同名ファイルが存在する場合は `-2`, `-3` のサフィックスを付加する。

### フロントマター

```yaml
---
shared_state_type: follow-up
producer: issue-workflow
consumers: [issue-workflow]
schema_version: 1
last_updated: {ISO 8601}
title: "タイトル"
status: open              # open / promoted / backlog / dismissed
type: bug                 # bug / feature / debt / investigation / idea
priority: medium          # high / medium / low
source_issue: MYAPP-3     # 元 Issue（必須）
linear_issue: ""          # 既存 Linear Issue への紐づけ（任意。BACKEND=linear のみ）
created: YYYY-MM-DD
---
```

> shared_state_type / producer / consumers / schema_version / last_updated を付与する。consumers は dashboard / issue-maintain など同 plugin 内の skill から参照される想定（plugin 名で記述）。既存ファイルは frontmatter 不在のままでも読める後方互換を保つ。

### 本文構造

```markdown
## 内容

{問題・アイデア・やることの説明}

## 発生コンテキスト

{どんな作業中に気づいたか。コード箇所への参照があれば記載}

## 対応メモ

{対応方針の検討メモ。空欄でもよい}
```

---

## Phase 0.5: サブコマンド判定

1. 引数を確認する
2. `new` または引数なし → **Phase N** へ
3. `list` → **Phase L** へ
4. `promote [ファイル名]` → **Phase P** へ
5. 引数が不明な場合 → AskUserQuestion でサブコマンドを選択:
   - question: "どの操作を実行しますか？"
   - header: "Follow-up 操作"
   - options:
     1. label: "new" / description: "新規 follow-up を作成"
     2. label: "list" / description: "未処理の follow-up 一覧を表示"
     3. label: "promote" / description: "follow-up を Issue に昇格"

---

## Phase N: New（follow-up 作成）

### N1: コンテキスト特定

1. `git branch --show-current` でブランチ名を取得する（Bash）
2. ブランチ名から Issue ID を抽出する（正規表現: `[A-Z][A-Z0-9]*-\d+`。2 つ以上当たるか、接頭辞の dir が無ければ `${CLAUDE_PLUGIN_ROOT}/references/issue-id.md` のとおり選ぶ）
3. Issue ID が取れない場合はユーザーに `source_issue` を入力させる
4. Issue ID プレフィックスを小文字化して slug を特定する
5. `{DATA_DIR}/{slug}/` の存在を確認。存在しない場合は `/issue-workflow:init` への誘導で中断

### N2: 内容ヒアリング

1. ユーザーが既に説明している場合はそれを使う（重複して聞かない）
2. タイトルを確認する
3. type を自動判定し、確信が低い場合のみ AskUserQuestion:
   - question: "このタスクのタイプは？"
   - header: "タイプ"
   - options: bug / feature / debt / investigation / idea

### N3: priority 確認

- 会話から明らかな場合はスキップ
- 不明な場合は AskUserQuestion:
  - question: "優先度は？"
  - header: "優先度"
  - options: high / medium / low

### N3.5: Linear Issue 紐づけ確認（BACKEND=linear のみ）

1. AskUserQuestion:
   - question: "既存の Linear Issue に紐づけますか？"
   - header: "Linear Issue 紐づけ"
   - options:
     1. label: "紐づけない" / description: "ローカルメモとして記録"
     2. label: "紐づける" / description: "Linear Issue ID を入力"
2. 「紐づける」選択時: Issue ID を入力させて `linear_issue` に設定

### N4: ファイル生成

1. ファイル名を生成: `{YYYYMMDD}-{kebab-slug}.md`
2. 同名ファイルの衝突チェック: Glob で `{DATA_DIR}/{slug}/follow-ups/{YYYYMMDD}-{kebab-slug}*.md` を確認
3. 衝突がある場合はサフィックスを付加
4. frontmatter + 本文を生成
5. **writing-polish 連携（本文添削・必須）**: 本文を確定する前に writing-polish へ渡して推敲する。`writing-polish` が有効なら**必ず**実行する。無効か未導入のときだけ skip（プラグイン独立性のため。後方互換）。
   - 有効かの判定（有効なものだけを見る判定。`${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh` が user → project → local の settings の明示値で `1` / `0` を出す）:
     ```bash
     echo "WRITING_POLISH=$(bash "${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh" writing-polish)"
     ```
     `WRITING_POLISH=0` → 本ステップを skip。
   - `WRITING_POLISH=1` のとき、`Skill` tool で `writing-polish:writing-polish` を `--embed --tone issue` で呼び、本文の散文部分を渡す。
   - 返ってきた推敲済みテキスト（`POLISH_RESULT_START`〜`POLISH_RESULT_END` マーカー間のみ抽出。サマリ・変更点リストは本文に含めない）を本文の代わりに使う。ただし **frontmatter・見出し構造（内容 / 発生コンテキスト / 対応メモ）・コード箇所への参照リンクは変更しない（構造を壊す結果は破棄し元案を使う）**。変更があれば何を変えたか一言添える。
   - fallback: 呼び出し失敗時は warning を出し、添削前の本文で完了する。
6. ユーザーに内容を提示して承認を得る
7. Write でファイルを書き込む

### N5: 完了報告

- ファイルパスを報告
- 「`/follow-up list` で一覧確認、`/follow-up promote {filename}` で Issue 昇格できます」と案内

---

## Phase L: List（一覧表示）

1. `git branch --show-current` でブランチ名を取得する（Bash）
2. ブランチ名から slug を特定する。特定できない場合は全プロジェクトをスキャン
3. `{DATA_DIR}/{slug}/follow-ups/*.md` を Glob で列挙
   - slug 不明時は `{DATA_DIR}/*/follow-ups/*.md`
4. 各ファイルを Read し frontmatter を取得
5. `status: open` の follow-up を priority 降順、created 降順でソート
6. 表示形式:
   ```
   **Follow-up 一覧（{N}件）**

   | ファイル | タイトル | type | priority | source | 作成日 |
   |--------|---------|------|----------|--------|--------|
   | 20260402-fix-null.md | null チェック漏れ | bug | high | MYAPP-3 | 2026-04-02 |
   ```
7. `status: promoted` / `status: backlog` / `status: dismissed` の件数をフッターに表示
8. 件数が0の場合は「open な follow-up はありません」と表示

---

## Phase P: Promote（Issue 昇格）

### P1: 対象ファイルの特定

1. 引数でファイル名が指定されていればそれを使う
2. 未指定の場合は Phase L の一覧を表示して AskUserQuestion で選択させる

### P2: 対象ファイルの読み込み

1. Read で内容を確認し、ユーザーに表示する

### P2.5: 昇格先の確認（BACKEND=linear のみ）

- AskUserQuestion:
  - question: "Issue の作成先は？"
  - header: "Issue 昇格先"
  - options:
    1. label: "ローカルのみ" / description: "ローカル Issue ファイルのみ作成（Linear には起票しない）"
    2. label: "Linear にも作成" / description: "save_issue で Linear にも起票する"
- 「Linear にも作成」選択時: Linear MCP の利用可能性を確認する
  - `mcp__linear__get_issue` を軽量に呼び出してテスト
  - 失敗した場合は AskUserQuestion:
    - question: "Linear MCP が利用できません。"
    - header: "Linear MCP 未検出"
    - options:
      1. label: "ローカルのみに変更" / description: "ローカル Issue ファイルのみ作成する"
      2. label: "中断" / description: "promote を中断する"

### P3: テンプレート選択

1. follow-up の `type` から Issue テンプレートを推定する:
   - bug → bugfix
   - feature → feature
   - debt → debt
   - investigation → investigation
   - idea → feature
2. 確信が低い場合のみ AskUserQuestion

### P4: Issue 情報の確認

1. follow-up の「内容」と「対応メモ」を元に Issue の概要を生成
2. ユーザーに提示して承認を得る

### P4.5: 関連 Knowledge の検索

1. `{DATA_DIR}/{slug}/knowledge/index.md` の存在を確認（Read）
2. 存在する場合: follow-up のタイトル・内容からキーワードを抽出し、index.md の tags と照合
3. 関連する knowledge があれば Issue ファイル生成時に「関連 Knowledge」として参照を含める

### P5: Issue 作成の実行

#### BACKEND=local

1. `{slug}` にハイフンが入っていれば、作る Issue の ID を start などが読めないことと、直し方（`${CLAUDE_PLUGIN_ROOT}/references/issue-id.md`）を先に伝える（採番は続ける）。 `{DATA_DIR}/{slug}/counter.txt` を Read し、現在の番号を取得する
2. Issue ID を生成: `{SLUG大文字}-{番号}`
3. **先に `counter.txt` を +1 して Write（採番を確定）**。issue ファイル Write より前に確定することで、途中中断時に同じ番号が再採番されてファイルを上書きするのを防ぐ（issue-create / discover と同一方式）
4. P3 で選択したテンプレート（`${CLAUDE_SKILL_DIR}/../issue-create/references/{type}.md`）を Read する
5. follow-up の「内容」を概要セクション、「対応メモ」を計画セクションに反映して Issue ファイルを生成
6. 配置先: `{DATA_DIR}/{slug}/issues/{ISSUE-ID}.md`
7. ユーザーに Issue ファイル内容を提示し、承認を得てから Write（counter は step 3 で確定済みのため、ここでは触らない）
8. ブランチは P6 で follow-up ファイルを書き換えた後に、P6.5 で作る（書いたファイルが出そろってから、worktree へ写すものを決めるため）

#### BACKEND=linear

- **「ローカルのみ」の場合**（P2.5 の選択）:
  1. P3 で選択したテンプレート（`${CLAUDE_SKILL_DIR}/../issue-create/references/{type}.md`）を Read する
  2. follow-up の「内容」を概要セクション、「対応メモ」を計画セクションに反映して Issue ファイルを生成
  3. 配置先: `{DATA_DIR}/{slug}/issues/{ISSUE-ID}.md`（採番は Linear 側が持つため counter.txt は使わない）
  4. `linear_issue` フィールドがあれば、その ID を Issue ファイルの `linear` frontmatter に設定
  5. ユーザーに Issue ファイル内容を提示し、承認を得てから Write
- **「Linear にも作成」の場合**:
  1. `mcp__linear__save_issue` で Linear Issue を作成する
     - title: follow-up の title
     - description: 「内容」+「対応メモ」セクションの内容
  2. 返却された Issue ID を使って上記「ローカルのみ」と同じ手順でローカル Issue ファイルも生成する
- ブランチ作成（local の P6.5）は行わない

### P6: follow-up ファイルの更新

1. `status: promoted` に更新
2. frontmatter に昇格先を追記:
   ```yaml
   promoted_to: MYAPP-5
   promoted_date: YYYY-MM-DD
   ```

### P6.5: ブランチ作成（BACKEND=local のみ）

今のブランチ名に Issue ID が含まれていなければ、`${CLAUDE_PLUGIN_ROOT}/references/branch-setup.md` を Read し、その手順でブランチを作る（GitHub #398）。どこに作るかは同 doc の 2 で 1 回聞く（worktree への移動は CLI なら `EnterWorktree`）。ブランチ名の規則（type の対応）・worktree の作成・作業ディレクトリの移動・移動後の DATA_DIR の扱い・「スキップ」を選んだ回の案内は同 doc が正本。この skill が `{DATA_DIR}` に作った・書き換えたファイルは、P5 の Issue ファイルと `counter.txt`、P6 の follow-up ファイル。

### P7: 完了報告

- 作成した Issue ファイルのパスと Issue ID を報告
- P6.5 でブランチを作った回は、ブランチ名（worktree に移った回は branch-setup.md の 5 の報告の項目）を添える

---

## backlog.md との棲み分け

| | follow-up ファイル | backlog.md |
|--|--|--|
| 粒度 | ファイル1つ = メモ1つ（構造化） | 行1つ = アイデア1つ（非構造化） |
| 記録タイミング | 開発中に気づいた具体的なタスク | 思いついたアイデア・将来やりたいこと |
| Issue との関係 | 元 Issue への参照が必須 | Issue との関係は任意 |
| promote フロー | `/follow-up promote` | `/maintain` の backlog.md 整理 |

## 注意事項

- follow-up は軽量なメモ。Issue のような厳密な構造は求めない
- follow-up は `counter.txt` を使わない。Issue 昇格時（BACKEND=local）に初めて採番する
- Linear API の書き込み（`save_issue`）はユーザーが P2.5 で「Linear にも作成」を明示選択した場合のみ（BACKEND=linear）
- follow-ups/ ディレクトリは初回 Write 時に自動作成される

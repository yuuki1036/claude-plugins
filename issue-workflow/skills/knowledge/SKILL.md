---
name: knowledge
description: >
  プロジェクトの蓄積された知見を検索・参照する（一覧 / キーワード検索 / 関連表示。読み取り専用）。
  実装方針の検討時や過去に似た問題を解決した可能性がある時に自動的に使用する。
  リンク切れ・孤立・重複の点検や修復は knowledge-lint に任せる（このスキルは閲覧のみ）。
  トリガー: 「知見」「過去に似た」「前にもやった」「ナレッジを検索」「/knowledge」
effort: low
allowed-tools:
  - Read
  - Glob
  - Grep
  - Bash
  - AskUserQuestion
---

# Knowledge

プロジェクトに蓄積された知見（knowledge）を検索・参照するスキル。
ユーザーの明示的な呼び出しだけでなく、実装方針の検討時や問題解決時に Claude が自律的に使用する。

**モード分岐:**
- 引数なし → 現プロジェクトの全 knowledge 一覧
- `search <keyword>` → tags/内容でキーワード検索
- `related` → 現在の Issue に関連する knowledge を表示

> 健全性チェック（broken link / orphan / 表記ゆれ / 重複概念の検出と修正）は別スキル `/knowledge-lint` で実行する。

**別のスキルの手順や実装の途中で使った回は、どのモードでも、結果を出した後に同じターンのまま元の手順の続きへ進む**（issue-design の Phase 2 なら、open が決着済みかの判断へ戻る）。ヒットなし・0 件の回も同じ。下の Phase 0 で止まった回は、knowledge を引けなかったことを 1 行で伝えて進む。Skill tool で呼ばれたスキルは呼び出し元と同じ会話の中で動くので、結果だけ書いて止まると残りの手順が実行されない（GitHub issue #715）。利用者が一覧や検索を頼んだだけの回は、結果を出して終える。

---

## knowledge の種類（source / concept）

knowledge は 2 種類ある。frontmatter の `kind` で区別する。

| kind | 配置 | 役割 |
|------|------|------|
| `source`（省略時のデフォルト） | `knowledge/*.md` | 個別知見。1 つの Issue / 調査から切り出した単一トピックの知見 |
| `concept` | `knowledge/concepts/*.md` | 概念ページ。複数の source を横断して統合した知見（共通パターン・矛盾・全体構造） |
| `rejected` | `knowledge/*.md` | 却下記録。人間が「対応しない」と明示判断した提案・課題を概念単位で理由付き永続化したもの。discover の重複除外と maintain の破棄フローが読み書きする（書式の正本: discover の `references/rejected-record.md`。frontmatter は `status: rejected` 固定 + `rejected: 日付`、鮮度フィールドは持たない） |

`kind` が無いファイルは `source` として扱う（後方互換）。概念ページの本質は「複数ソースを繋いで初めて見える構造」を蓄積することにある。却下記録の本質は「やらないという決定」を institutional memory として残し、同じ提案の再検討を機械的に防ぐことにある。

`concept` には任意のサブ分類 `subkind: glossary` を付けられる。用語の SSoT（単一定義ページ）として扱われ、複数 glossary 間で同一用語が重複定義されていないかを `/knowledge-lint`（項目 9）が検出する。

鮮度フィールド `last-validated`（検証日 `YYYY-MM-DD`）と `phase`（`current` / `target` / `superseded`）も任意で付けられる。記入すると `/knowledge-lint`（項目 8）の stale 判定に使われる（未記入なら `updated` → `verified` の順で fallback する。doc-freshness プラグインと共通スキーマ）。

## wikilink 記法

knowledge 同士は `[[name]]` 記法でリンクする（`name` は拡張子なしの basename）。

- 解決対象: `{DATA_DIR}/{slug}/knowledge/` 配下（`concepts/` を含む）の `.md` ファイルの basename
- 例: `[[api-patterns]]` は `knowledge/api-patterns.md` を、`[[data-fetching]]` は `knowledge/concepts/data-fetching.md` を指す
- concept ページの「関連ソース」セクションで、統合元の source を `[[name]] — 観点` の形で列挙する
- リンク切れ・孤立は `/knowledge-lint` が検出する

---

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

## Phase 0.5: プロジェクト特定

1. 現在のブランチ名から Issue ID プレフィックスを抽出する
   - `git branch --show-current` を実行
   - `{type}/{PROJECT-N}-{desc}` パターンからプロジェクト部分を小文字化
2. `{DATA_DIR}/{slug}/knowledge/` の存在を確認する
3. ブランチから特定できない場合:
   - `{DATA_DIR}/*/knowledge/` を Glob で全プロジェクト検索
   - 単一プロジェクトならそのスラッグを使用
   - 複数プロジェクトなら **AskUserQuestion** で選択:
     - question: "どのプロジェクトの knowledge を表示しますか？"
     - options: 各プロジェクト名

---

## モード A: 一覧表示（引数なし）

1. `knowledge/index.md` の存在を確認（Read）
2. **index.md が存在する場合:**
   - テーブル全体を表示する（concept 行と source 行を分けて見せる）
3. **index.md が存在しない場合:**
   - `{DATA_DIR}/{slug}/knowledge/**/*.md` を Glob で列挙（`concepts/` 配下も含む。`index.md` は除外）
   - 各ファイルのフロントマター（kind, tags, status, source）を Read して一覧化
4. **概念ページ（concept）→ 個別知見（source）→ 却下記録（rejected）の順に**表示する。concept は横断的に俯瞰するエントリポイントになるため上位に、rejected は「やらないことの記録」なので末尾に置く
5. knowledge が0件の場合:
   - 「このプロジェクトにはまだ knowledge がありません。`/issue-maintain` で知見を切り出せます。」と表示

---

## モード B: キーワード検索（search <keyword>）

1. `knowledge/index.md` を Read する
2. **index.md がある場合:**
   - tags 列とキーワードを照合する
   - 概要列でもキーワードを照合する
   - ヒットした knowledge ファイルを Read して内容を表示する
3. **index.md がない場合:**
   - `{DATA_DIR}/{slug}/knowledge/**/*.md` を Glob で列挙（`concepts/` 配下も含む）
   - 各ファイルを Grep でキーワード検索する
   - ヒットしたファイルを Read して内容を表示する
4. **概念ページへの誘導**: ヒットした source を `[[name]]` で参照している concept があれば、「関連する概念ページ」として併記する（個別知見から横断知見へ辿れるようにする）
5. **ヒットなしの場合:**
   - 「'{keyword}' に関連する knowledge は見つかりませんでした」と表示
   - 全 tags を一覧表示して「これらのタグで再検索できます」と案内

---

## モード C: 関連 knowledge（related）

1. 現在の Issue ファイルを特定する:
   - ブランチ名から Issue ID を抽出
   - `{DATA_DIR}/{slug}/issues/{ISSUE-ID}.md` を Read する
2. Issue のタイトル・概要・タスク内容からキーワードを抽出する
3. モード B と同じロジックでキーワード検索を実行する
4. さらに、Issue の「変更ファイル」セクションに記載されたファイルパスからもキーワードを抽出:
   - ディレクトリ名・ファイル名をキーワードとして追加
5. **wikilink を 1 ホップ辿る**: ヒットした knowledge 本文の `[[name]]` 参照先を解決し、関連 knowledge として併せて提示する（concept ↔ source の繋がりを 1 段階展開する）
6. ヒットした knowledge を表示する（concept を優先的に上位に置く）

---

## 出力フォーマット

### 一覧表示

```
## Knowledge 一覧（{slug}）

### 概念ページ（横断統合）
| ファイル | tags | status | 概要 |
|---------|------|--------|------|
| concepts/data-fetching.md | data-fetching, cache, pagination | verified | データ取得戦略の横断知見 |

### 個別知見
| ファイル | tags | status | 概要 |
|---------|------|--------|------|
| api-patterns.md | api, rest, pagination | verified | REST API のページネーションパターン |

### 却下記録（対応しないと決めたもの）
| ファイル | tags | status | 概要 |
|---------|------|--------|------|
| dark-mode.md | theme, ui | rejected | ダークモード対応はしない（レンダリング前提が単一パレット） |

concept {M}件 / source {N}件 / rejected {R}件。
`/knowledge search <keyword>` で検索、`/knowledge-lint` で健全性チェックができます。
```

> 却下記録が 0 件のときは「却下記録」セクションごと省略する。

### 検索結果

```
## Knowledge 検索結果: "{keyword}"

### api-patterns.md
- tags: api, rest, pagination
- status: verified
- source: MYAPP-42

{knowledge の内容}

---
{N}件ヒット
```

### 関連表示

```
## 関連 Knowledge（{ISSUE-ID}）

### api-patterns.md — REST API のページネーションパターン
マッチ理由: Issue タイトルの "API" + tags [api, rest]

{knowledge の内容サマリー}

---
{N}件の関連 knowledge
```

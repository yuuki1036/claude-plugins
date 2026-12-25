---
name: issue-maintain
description: >
  Issue ファイルのセッション内容反映・品質整理・knowledge 切り出しを行う。
  スコープ超過警告も実施。
  トリガー: 「Issue整理」「Issue更新」「セッション終了前にIssue更新」「/issue-maintain」
effort: medium
allowed-tools:
  - Read
  - Write
  - Edit
  - Grep
  - Glob
  - Bash
  - Skill
  - AskUserQuestion
---

# Issue メンテナンス

## 概要

`{DATA_DIR}/*/issues/` 内の issue ファイルを整理する。
目的は **次のセッションが素早くコンテキストを把握できる状態** にすること。

## コマンド

| コマンド | 動作 |
|----------|------|
| `/issue-maintain` | 現在のブランチに紐づく issue ファイルを整理 |
| `/issue-maintain ISSUE-123` | 指定した issue ファイルを整理 |
| `/issue-maintain --all` | 全 issue ファイルを整理（in-progress + completed の削除判定） |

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

---

## セッションシグナルの取り込み（event bus subscribe）

`.claude/events.jsonl`（Event Bus ログ）から、対象 Issue に関連する `commit:created`（dev-workflow が publish）・`review:completed`（code-review が publish）を読み取り、Issue 本文に未反映の作業がないかを突き合わせる。Hook ではなく本スキル実行時の軽量読み出しとして行う（重い処理はしない）。

1. ログの存在確認: `.claude/events.jsonl` が無ければ本節をスキップ
2. 直近イベントの読み出し（Bash）:
   ```bash
   [ -f .claude/events.jsonl ] && tail -n 100 .claude/events.jsonl \
     | grep -E '"event":"(commit:created|review:completed)"' || true
   ```
3. 各イベントの payload を現在の Issue（ブランチ/セッションから特定済み）と突き合わせる。**payload に `issue_id` は含まれない**ため、payload の識別子から関連性を導出する:
   - `commit:created`（payload: `sha` / `type` / `files`〔件数〕）… `sha` が現在の Issue ブランチに含まれるか git で確認（例: `git branch --contains <sha>`、または現ブランチの `git log` に該当）。含まれ、かつ「変更ファイル」「更新履歴」へ未記載なら反映候補として提示
   - `review:completed`（payload: `pr` / 件数）… `pr`（PR 番号文字列、ローカルは `"local"`）が現在の Issue のブランチ/PR と一致するか照合。一致し、かつレビュー完了が更新履歴に未記録なら「レビュー済み」記録候補として提示（本文キーワード検出を補完する第二のシグナル源）
4. dedup: 更新履歴に既に該当 PR / commit / レビューが記録済みのイベントは再提示しない（Event Bus 規約の subscriber 責務）。payload に冪等性キーが無い場合は `ts` + event 名で重複排除する
5. 取り込んだシグナルは整理計画（処理フロー Step 10）に統合して提示する

> publisher（dev-workflow / code-review）が既に publish しているイベントを subscribe する疎結合設計で、subscriber は publisher を意識しない。

---

## 整理対象

各セクションを走査し、以下の 4 分類で整理する:

- **削除してよいもの**: 完了済みサブタスクの詳細 / 不採用になったアプローチ / 解決済みの問題・疑問 / 重複した記載 / 一時的なデバッグメモ
- **残すもの**: 未完了タスク `[ ]` の詳細 / 採用した設計判断と理由 / スコープ外の記載 / 変更ファイル一覧 / 備考（副次的な発見）
- **圧縮するもの**: 完了済みサブタスクは詳細を削って1行サマリーにする
- **更新履歴の統合**: 同日に複数エントリがある場合、セッション単位にまとめる

判断基準の詳細と Before/After 例は以下を参照:
→ Read `${CLAUDE_SKILL_DIR}/references/cleanup-criteria.md`

---

## last_active の更新

整理実行時にフロントマターの `last_active` を今日の日付に更新する。

```yaml
---
last_active: 2026-03-20
---
```

---

## スコープ超過チェック

Issue ファイルを `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/scope-size.py" check --basis all <Issue ファイル>` に渡し、`verdict=over` なら警告する（タスクを数えるのも上限と比べるのもスクリプト。自分で数えない）。**このチェックは整理計画の冒頭で最優先に表示する**（見落とし防止）。

- 出力の読み方・警告フォーマット・推奨サイズの詳細:
  → Read `${CLAUDE_SKILL_DIR}/references/detection-guards.md`
- スコープ超過は**最終レポートに警告として列挙**する（scope_size 更新 / タスク分割 / 現状維持の判断はユーザーがチャットで指示。AskUserQuestion で止めない）
- `verdict=skip` の場合はチェックをスキップする。`reason=no_scope_size`（未設定）なら設定を促す注意書きのみ表示する

---

## テンプレート準拠チェック

Issue ファイルがフロントマターの `type` に対応するテンプレートに準拠しているか確認する：

| type | 必須セクション |
|------|---------------|
| bugfix | 概要, 進捗, 変更ファイル, 更新履歴 |
| feature | 概要, 計画, 進捗, 変更ファイル, 更新履歴 |
| investigation | 概要, 調査結果, 根本原因, 提案, 関連ファイル, 更新履歴 |
| debt | 概要, 影響範囲, 放置リスク, 対応方針, 進捗, 変更ファイル, 更新履歴 |

**feature の推奨セクション**（省略可、必要に応じて追加）:
- 調査結果、スコープ外、備考

- 不足セクションがあれば追加を提案
- 空のままのセクションは「（なし）」と記載して残す（テンプレート構造を維持）

品質チェックの詳細は以下を参照:
→ Read `${CLAUDE_SKILL_DIR}/references/quality-checklist.md`

---

## knowledge/ への切り出し

整理中に汎用性のある知見を発見した場合、knowledge/ への切り出しまで実行する：

1. **破壊的変更パターンの検出（最優先）**: Issue 本文・進捗・更新履歴から以下キーワードを Grep ベースで走査する：
   - 「破壊的変更 / breaking change」「rename された / renamed to」「deprecated / 非推奨」
   - バージョン跨ぎ表記（例: `v\d+ ?→ ?v\d+`）「dead element / 空振り / lint は通るが」
   - 「衝突する / conflict with / 配列順序」「実機テストで判明 / ランタイムで発覚」
   - 検出時は通常の判断基準より優先して切り出しまで実行する（起動＝実行確定のため止めて確認しない）
   - 付与 tags は quality-checklist.md §7.1 の対応表から選ぶ
2. **候補の特定**: 特定の Issue に閉じない、再利用可能な知見を特定
   - アーキテクチャの分析結果
   - パフォーマンス調査の発見
   - ライブラリ・フレームワーク固有のノウハウ
   - ドメインロジックの仕様整理
3. **正確性の確認**: コードベースや関連 Issue と照合して内容が正しいか検証
4. **tags の付与**: 既存 knowledge の tags を確認（`knowledge/index.md` または Grep）し、語彙を揃えた上で 3〜7個の tags を決定
5. **切り出し実行**: `knowledge/{topic}.md` に格納し、元の Issue からはリンクで参照。フロントマターに `status`, `updated`（当日日付）, `tags` を付与
6. **切り出しの報告**: 切り出した内容と格納先は最終レポートに列挙する（破壊的変更検出は 🔴 マーカー付きで先頭表示、tags を併記。承認待ちで止めない）
7. **index.md の更新**: 切り出し後、`knowledge/index.md` を更新する（後述）

knowledge の status フロントマターや切り出し時の照合ルール、tags 付与ルール、破壊的変更パターン検出キーワード一覧、概念ページ（concept）と wikilink の仕様の詳細は quality-checklist.md を参照。

**既存 knowledge 編集時の注意:** frontmatter の `updated` を当日の日付に書き換える（鮮度判定に使用される）。

---

## knowledge/index.md の管理

knowledge ファイルの切り出し・更新・削除を行った際は、`knowledge/index.md` を必ず同期する。

フォーマットと更新ルール（新規/更新/削除時の行操作、概要の要約規則、concept のパス付き記載）の詳細:
→ Read `${CLAUDE_SKILL_DIR}/references/knowledge-guide.md`

---

## 概念ページへの波及（concept 統合）

source（個別知見）を切り出した後、複数の source を横断する知見が見えてきたら **概念ページ（concept）** に統合する。これが knowledge の価値の本体になる（個別知見の寄せ集めではなく、繋いで初めて見える構造を残す）。kind / wikilink の定義は `knowledge` スキルの SKILL.md を参照。

波及の判断（既存 concept への `[[ ]]` 追加 / 新規 concept 作成 / source のまま）と concept ページのテンプレート・frontmatter 仕様の詳細:
→ Read `${CLAUDE_SKILL_DIR}/references/knowledge-guide.md`

### 報告

concept の作成・更新も他の整理と同様、承認待ちで止めず実行し、内容と格納先は最終レポートに列挙する。波及で既存 concept を編集した場合は `updated` を当日日付に更新する。

---

## 未import knowledge の検知（vault 反映促し）

knowledge の切り出し（source→concept 統合）はこのスキルの責務だが、それを横断 vault に反映する `/import-knowledge` は手動トリガーで忘れがち。切り出し完了直後のこのタイミングで未import件数を検知して促すのが責務的に最も自然（切り出さない＝新規 import も無い、という論理も噛み合う）。

検知は vault 側の軽量 CLI（`unimported_scan.py`）に委譲する。**feature-dev Phase 1.6 の detect→skip パターンを踏襲**し、vault を持たないマシンでは後方互換で skip する（プラグイン独立性のため）。

```bash
# KNOWLEDGE_VAULT_ROOT 未設定 or scan スクリプト不在なら skip（vault を持たないマシンで壊れない）。
SCAN="$KNOWLEDGE_VAULT_ROOT/_shared/scripts/unimported_scan.py"
if [ -n "$KNOWLEDGE_VAULT_ROOT" ] && [ -f "$SCAN" ]; then
  # --project で cwd プロジェクトに絞り、--count で fresh 件数だけ返す（ベクトル検索を使わず軽量）
  python3 "$SCAN" --project "$(basename "$PWD")" --count 2>/dev/null
fi
```

- scan スクリプトが返す件数 `N > 0` なら「未import knowledge {N}件。`/import-knowledge {slug}` で vault 反映を推奨」と**最終レポートに列挙**する（`{slug}` は整理対象 Issue の slug）
- `N == 0` / skip / エラー時は何も出さない（fail-silent。促しは非ブロッキングの推奨に留め、AskUserQuestion で止めない）

---

## 即クローズパターンの検出

Issue 起票後、実装せずに即クローズされた Issue（`status: completed` かつ `created == last_active` かつ進捗の `[x]` タスク 0 件）を検出し、経緯が残せているか確認する。

検出条件と検出時の処理（経緯セクションの確認・補完提案・キャンセル理由の記録確認）の詳細:
→ Read `${CLAUDE_SKILL_DIR}/references/detection-guards.md`

即クローズは `canceled` ではなく `completed` のまま残す運用（なぜクローズしたかの経緯を残すため）。

---

## タスク完了時のフロー

Issue のタスクが全て完了した場合、以下を実行する：

1. **レビュー実施状況の確認（レビューガード）** — 詳細は次節「レビューガード」参照。未実施が疑われる場合は `/self-review` 起動を提案する。続けて「文書整合ガード」を通す
2. フロントマターの `status` を `completed` に更新
3. 別 Issue に引き継ぐ残タスクがあれば、フロントマターに `follow_up` を追加
   ```yaml
   follow_up:
     - ISSUE-500           # Issue 起票済み
     - "xxx のバグ（未起票）"  # まだ Issue になっていない
   ```
4. 更新履歴に完了を記録
5. 汎用知見があれば `{DATA_DIR}/{slug}/knowledge/` に切り出し
6. follow-up ファイルの棚卸し:
   - `{DATA_DIR}/{slug}/follow-ups/*.md` を Glob で確認
   - `status: open` のファイルがあれば件数を通知:
     「open な follow-up が {N}件あります。`/follow-up list` で確認できます」
   - frontmatter の `follow_up` リストに未起票の文字列がある場合:
     「未起票の follow-up が {N}件あります。`/follow-up new` で記録できます」とレポートに列挙（自動記録はしない）
7. worktree 内なら `.claude/` の未追跡ファイルをメインのチェックアウトへ写す（次節「worktree の .claude をメインへ写す」。処理フロー 14.5）
8. worktree teardown 連携の発動判定（「worktree teardown 連携」節を参照。起動は最終レポート後）

---

## worktree の .claude をメインへ写す（完了 Issue）

本スキルの実行で対象 Issue の status が `completed` / `canceled` に**遷移した**とき、セッションが linked worktree の中で動いていれば、本スキルの編集をすべて書き終えた後（処理フロー 14 の後）に実行する。dev-workflow の有無・teardown を選ぶかに関わらず実行する（worktree を残しても、メイン側のセッションからは worktree の `.claude/` が見えない）:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/sync-claude-to-main.py"
```

- 対象は worktree の `.claude/` にある **git 未追跡**のファイル（ignored を含む）だけ。追跡済みのファイルはブランチのマージで届く
- メインに無ければ写す / 同じなら何もしない / `.jsonl` はメインに無い行だけを末尾に足す / 内容が違えば mtime の新しい側を残す（worktree が新しければ上書きし、前の版を git dir の下の `issue-workflow/wt-sync-backup/<日時>/` に残す）
- `session-context.md`・`settings.local.json`（チェックアウトごとの状態）・`worktrees/` 配下・symlink は写さない。メインで追跡しているパスも触らない
- `in_worktree=0` なら何もしない（メインのチェックアウト）
- この実行でメインのチェックアウトの `.claude/` への Edit / Write を Claude Code に止められた回（Phase 0 の 2。隔離された worktree のセッション。Issue ファイルへの書き込みを止められて status の遷移を書けなかった回も含む）は、このスクリプトを実行しない。Bash でメイン側へ写すと隔離の回り込みになる。最終レポートの「メインへ写した .claude」に「写していない（メイン側への書き込みを止められた）」と書き、写すはずだったファイルは worktree の外のセッションで写す
- 出力の各行（`copied=` / `appended=` / `overwritten=` / `kept_main=` / `tracked_in_main=` / `uncommitted=` / `backup=`）を最終レポートの「メインへ写した .claude」に載せる。0 件の種類は省く。`kept_main=` はメインの方が新しかったので worktree の版を写していない。`uncommitted=` は追跡済みで未コミットの変更なので、teardown の前にコミットするよう添える
- exit 2 は stderr を最終レポートに載せて進める（teardown の確認の前に、写せていないことが分かるようにする）

---

## レビューガード（完了マーク前の品質確認）

`/issue-maintain` で Issue を `completed` に遷移させる前、または完了サブタスクが 3 件以上ある時に、コードレビューが実施されたかを確認する。feature-dev 経由を通らず `/issue-maintain` だけで完了マークするケースで、レビュー素通りを防ぐ品質ガード。

- 検出ロジック（遷移条件・未実施シグナルのキーワード・investigation 例外）・警告フォーマット・注意事項の詳細:
  → Read `${CLAUDE_SKILL_DIR}/references/detection-guards.md`
- 起動＝実行確定のためガードで**止めない**。検出時も完了マークは実行し、最終レポートの冒頭で警告する（非ブロッキング）。ユーザーはレポートを見てからチャットで `/self-review` を起動できる

---

## 文書整合ガード（完了マーク前の文書確認）

Issue を `completed` に遷移させる前に、実装の途中で決め直した挙動が repo の仕様書・規約・コードコメントに古いまま残っていないかを `issue-workflow:doc-sync` で確かめる（GitHub issue #365）。

- 発火条件・省く条件・呼び出し方の詳細:
  → Read `${CLAUDE_SKILL_DIR}/references/detection-guards.md`
- 起動＝実行確定のため**止めない**。doc-sync は承認を取らずに文書とコメントの側を直し（直した分は未コミットの変更として残す）、直した箇所と残った指摘を最終レポートに列挙する

---

## スコープ外差分検出（follow-up 自動提示）

Issue ファイルの「スコープ外」「後続 Issue 候補」「やらないこと」セクションへの**前回コミット以降の追加行**を git diff で検出し、`/follow-up new` 候補として一括提示する。

- 検出ロジック（git log/diff の手順・抽出条件・スキップ条件）・報告フォーマット・注意事項の詳細:
  → Read `${CLAUDE_SKILL_DIR}/references/detection-guards.md`
- 検出が 1 件以上の場合のみ**最終レポートに列挙**する（AskUserQuestion で止めない。新規 follow-up ファイルの生成は副作用が大きいので自動化せず、ユーザーがチャットで判断する）

---

## completed ファイルのライフサイクル

completed / canceled の Issue ファイルは、メンテナンス完了後に承認を待たずに片付ける（HEAD に版があれば削除し、無ければ archive/ へ退避する。下の削除フロー）。

### 削除の前提条件

1. テンプレート準拠チェックが完了していること
2. 圧縮（サブタスク詳細の1行化、デバッグメモ削除等）が完了していること
3. 汎用知見が knowledge/ に切り出し済みであること
4. projects doc の「関連 Issue」テーブルに以下が記録されていること:
   - Issue ID、担当者、ステータス（Done / Canceled）、PR リンク
5. canceled の場合、キャンセル理由が projects doc の備考に記録されていること

### 削除フロー

```
1. 上記前提条件を全て確認
2. 前提条件を満たすファイルは承認待ちせず、次のスクリプトで片付ける（`rm` を直接打たない）
3. 出力のとおり最終レポートに列挙する
```

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/issue-files.py" retire <Issue ファイル>...
```

- `deleted=` は HEAD に版があったので、削除した。この実行の書き換え（圧縮・status 更新）は消えるが、この実行より前の内容は HEAD（1.8 の時点で HEAD と一致していた）か 1.8 の控え（未コミットの変更があった）に残る（2026-11-08 決定）。レポートには「削除したもの（git から復元できる）」として並べる
- `archived=` / `archived_to=` は HEAD に版が無い（DATA_DIR を gitignore や `.git/info/exclude` で外している repo・add しただけでコミットしていない）ので、git から戻せない。削除せずに `{DATA_DIR}/{slug}/archive/` へ移した。レポートには「git から戻せないため削除せず退避したもの（移した先）」として並べる
- `missing=` は見つからなかったファイル（exit 2）。レポートにそのまま並べる
- 「git 管理下のため復元可能」は、スクリプトが `deleted=` を返したファイルにだけ書く。確かめずに書かない（GitHub issue #422）
- Phase 0 の 2 でメイン側への Edit / Write を止められた回（隔離された worktree のセッション）は、retire も backup も呼ばない（Bash でメイン側の `.claude/` に書くのは回り込みになる）。片付けるはずだったファイルを最終レポートの「DATA_DIR に未反映」に並べる。止められていない回は先回りして飛ばさない

### linear-maintain からの自動呼び出し（BACKEND=linear のみ）

`/linear-maintain` 実行時に completed が検知された場合、本スキルの処理フローが自動実行される。
手動で `/issue-maintain` を実行した場合も同じルールが適用される。

---

## worktree teardown 連携（完了 Issue の worktree 破棄）

Issue 完了後に作業用 worktree（dev-workflow:worktree-setup で作成。識別マーカー: worktree 内の `envs/.backend.env.worktree`）が放置されるのを防ぐ後片付け連携。worktree 削除のトリガー点は 2 つあり（①通常のレビュー完了後 = code-review 側が担当 / ②Issue 完了後 = 本節が担当）、互いに独立している（通常の review 実施後に本スキルは走らない）。

### 関連 worktree の検出

ブランチ名に Issue ID を含む worktree を**境界付き**で検出する（`MYAPP-3` が `MYAPP-30` のブランチに部分一致しないよう、ID 直後に区切り文字を要求する）:

```bash
git worktree list --porcelain | grep -B2 -E "branch refs/heads/.*{ISSUE_ID}(-|$)" || true
```

### レポート列挙（非破壊・status 遷移は不問）

対象 Issue が completed / canceled で、関連 worktree が存在すれば、実行文脈（worktree 内 / main clone / `--all`）を問わず最終レポートに **teardown 候補**として worktree パスと「該当 worktree 内で `/worktree-teardown` を実行」の案内を列挙する。破壊的操作を伴わないため status 遷移の有無は問わない（`--all` で元から completed の残骸 worktree を拾う受け皿はこちら）。dev-workflow 未インストール環境では「main 側から `git worktree remove <path>` で削除」の手動案内を添える。

### 自動起動（すべて満たす場合のみ）

1. 本スキルの実行で対象 Issue の status が `completed` / `canceled` に**遷移した**（元から completed だった Issue の再整理では発動しない）
2. 現在のセッションが該当 worktree 内で動いている: `git rev-parse --git-dir` ≠ `git rev-parse --git-common-dir` かつ現ブランチが該当 Issue のブランチ（main clone 上では自動起動しない。worktree-teardown は worktree 内からしか実行できない）
3. dev-workflow が**有効**である:
   ```bash
   echo "DEV_WORKFLOW=$(bash "${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh" dev-workflow)"
   ```
   キー存在だけを見る grep は使わない（`": false"` の無効化済みプラグインを導入済みと誤判定し、project-scoped 有効化を取りこぼすため。enabled-only 判定）。user で `true` でも project / local の `false` が勝つ（Claude Code の settings の優先順位と同じ向き）

発動時、**最終レポート出力後**に **AskUserQuestion** で削除の意思を確認する（worktree・DB・env は git で復元できない不可逆操作のため「起動＝実行確定」原則の例外として確認する。teardown 自身は clean tree の `git worktree remove` を確認なしで実行するため、削除の同意は必ずここで取る）:

- question: "Issue 完了に伴い、この worktree を削除（teardown）しますか？"
- header: "worktree"
- multiSelect: false
- options:
  1. label: "削除する" / description: "dev-workflow:worktree-teardown を起動して DB / port / worktree を片付ける"
  2. label: "残す" / description: "worktree を維持する（続けて作業する場合はこちら）"

「削除する」が選ばれたら `Skill` tool で `dev-workflow:worktree-teardown` を起動する。プロセス kill / DB drop / `--force` remove の個別確認は teardown 側のチェックリストに従う。

### 注意

- teardown を起動する前に、本スキルが行った Issue ファイル・knowledge の編集のコミット状況を確認する。worktree 側 `{DATA_DIR}` への未コミット編集は worktree remove で失われるため、残したい変更は先にコミットする（teardown の uncommitted チェックでも警告されるが、このスキル自身の編集が失われる事故を防ぐため先に確認する）
- teardown は cwd（worktree）自体を削除するため、必ず**このスキルの全処理と最終レポートを終えた後**に起動する
- `.claude/` の未追跡ファイルは処理フロー 14.5 でメインへ写し終えている。ただしメイン側への書き込みを止められて 14.5 を飛ばした回は写していないので、削除の確認の前にそう書き、残す側を勧める。`kept_main=` の行があれば、worktree の版は写っていないので、削除の確認で選ぶ前に見るよう最終レポートに書く

---

## writing-polish 連携（本文添削・必須）

整理後の **Issue 本文** と **切り出した knowledge ページ** の両方を、ファイル確定（処理フロー Step 13）の直前に `Skill` tool で `writing-polish:writing-polish` を呼んで推敲する。`writing-polish` が有効なら**必ず**実行する。無効か未導入のときだけ skip（プラグイン独立性のため。後方互換）。

`Skill` 呼び出しの有効かの判定（bash）・引数（`--embed --tone issue`）・結果反映時の構造保護（frontmatter / wikilink / 見出し階層は変更しない）・fallback の詳細手順:
→ Read `${CLAUDE_SKILL_DIR}/references/writing-polish-integration.md`

---

## 処理フロー

```
1. 対象 issue ファイルを読み込み
1.5 セッションシグナルの取り込み（events.jsonl から commit:created / review:completed を読み、対象 Issue と照合。未反映の commit / レビューを反映候補に）
1.8 最初の書き換え（2 の last_active 更新・status 更新・圧縮・統合・テンプレート補完）の前に、対象の Issue ファイルを `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/issue-files.py" backup <Issue ファイル>...` に通す。git の追跡下で HEAD と一致するファイル（`tracked=`）は git から戻せるので何もしない。それ以外（`backed_up=` / `backed_up_to=`）は書き換え前の内容を `{DATA_DIR}/{slug}/archive/` に複製する。メイン側への Edit / Write を止められた回は呼ばない（削除フローの最後の項）
2. last_active を今日の日付に更新
3. スコープ超過チェック（scope_size vs 実タスク数）
4. テンプレート準拠チェック（セクション構成の確認）
5. 即クローズパターン検出（completed && created == last_active && [x]タスク 0 件）
6. 各セクションを走査し、整理対象を特定
7. 更新履歴のセッション単位統合を確認
7.5 破壊的変更パターン検出（quality-checklist.md §7.1 のキーワードを Grep）
8. knowledge/ 切り出し候補を特定（7.5 の検出結果 + 通常基準。tags の語彙を既存 index.md と照合）
9. 概念ページ波及の判定（切り出し候補・更新 source の tags を既存 concept / source と照合し、新規 concept 作成 or 既存 concept への `[[ ]]` 追加を判断）
10. スコープ外差分検出（git diff で「スコープ外」「後続 Issue 候補」セクションの追加行を抽出）
11. タスク完了時フローの適用判定:
    - レビュー実施状況を確認（レビューガード節を参照）
    - completed に遷移するなら文書整合を確認（文書整合ガード節を参照。doc-sync が文書とコメントの側を直す）
    - 全タスク完了 → status 更新、follow_up 確認
12. 整理を承認待ちせず実行する
12.5 writing-polish 連携（整理後の Issue 本文 + 切り出した knowledge ページの散文を確定直前に推敲。writing-polish 必須節を参照）
13. knowledge/ 切り出し・concept 波及があった場合、knowledge/index.md を更新（concept はパス付きで登録）
13.5 未import knowledge の検知（vault CLI に委譲。KNOWLEDGE_VAULT_ROOT + scan スクリプトが揃う時のみ。N>0 なら `/import-knowledge` 促しをレポートに）
14. 更新履歴にメンテナンス内容を記録
14.5 worktree の .claude をメインへ写す（completed / canceled 遷移 && worktree 内のとき。「worktree の .claude をメインへ写す」節）
15. 実行内容を最終レポートにまとめて報告:
    - スコープ超過警告（該当する場合）
    - 即クローズパターン時の経緯セクション補完（該当する場合）
    - 削除したもの（`issue-files.py retire` が `deleted=` を返したもの。git から復元できる）
    - git から戻せないため削除せず退避したもの（`archived=` と移した先）
    - 書き換え前の内容を退避したもの（1.8 の `backed_up=` と複製した先）
    - 圧縮したもの
    - 統合した更新履歴
    - knowledge/ 切り出し（破壊的変更検出は 🔴 マーカー付きで先頭表示、tags を併記。照合結果を含む）
    - 概念ページ（concept）への波及（新規作成 / 既存 concept への `[[ ]]` 追加）
    - 未import knowledge の件数（vault 反映促し。N>0 時のみ、`/import-knowledge` 推奨）
    - スコープ外差分から検出した follow-up 候補（記録は未実行。ユーザーが判断）
    - レビュー未実施の警告（該当する場合。非ブロッキング）
    - 文書整合ガードの検出（doc-sync の一覧。該当する場合。非ブロッキング）
    - 追加したテンプレート不足セクション
    - メインへ写した .claude（14.5 を実行した場合）
    - worktree teardown 候補（main 上で検出した場合 / dev-workflow 未インストールの場合の手動案内）
16. worktree teardown 連携の自動起動（発動条件・分岐の正本は「worktree teardown 連携」節。
    completed / canceled 遷移 && worktree 内 && dev-workflow 有効のとき、AskUserQuestion で
    削除の意思を確認してから dev-workflow:worktree-teardown を起動。cwd が消えるため必ず最終ステップ）
```

**軽量フローの Step 8 から呼ばれた回は、手順 15 のレポートに続けて（手順 16 を行った回は、確認への答えと worktree の削除まで済ませてから）、同じターンのまま軽量フローの「報告」へ進む**。Skill tool で呼ばれたスキルは呼び出し元と同じ会話の中で動くので、レポートで止まると、飛ばした Step と未検査の項目が利用者に届かない（GitHub issue #715）。単独で起動した回は、レポートで終える。

## 更新履歴への記録形式

```md
| YYYY-MM-DD | メンテナンス: 完了済み詳細を圧縮、xxx を knowledge/ に切り出し |
```

---

## 注意事項

- **情報を減らすのではなく、ノイズを減らす**
- 判断に迷う場合は残す（過剰な削除よりは冗長な方がマシ）
- knowledge/ 切り出し時は必ずコードベースとの照合を行う
- 起動＝実行確定。承認待ちで止まらず最後まで実行し、**実行後にレポートで報告**する（AskUserQuestion で問い直さない）。**唯一の例外**は worktree teardown 連携の削除確認（git で復元できない不可逆操作のため。最終レポート後に置くことで実行の流れも止めない）
- 書き換え前の内容を git から戻せるのは、`issue-files.py` が `tracked=`（追跡下で HEAD と一致）を返したファイルだけ。それ以外は書き換える前に控えを残す（処理フローの 1.8）。HEAD に版の無いファイルは削除せずに退避する（削除フロー）

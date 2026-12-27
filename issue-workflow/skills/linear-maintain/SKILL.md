---
name: linear-maintain
description: >
  Linear MCP と全件同期して、ローカルに既にある Issue/プロジェクト管理ファイルを最新化する
  （更新のみ）。Issue を新規に 1 件起こす操作は扱わない（issue-create の担当）。
  トリガー: 「/linear-maintain」「Linear同期」「Linearステータス同期」「プロジェクトdoc最新化」「プロジェクト整理」
  引数: [プロジェクトスラッグ（省略時は .claude/linear/ 配下の全スラッグ対象）]
allowed-tools:
  - mcp__linear__list_issues
  - mcp__linear__list_projects
  - mcp__linear__get_issue
  - mcp__linear__get_project
  - mcp__linear__list_issue_statuses
  - Read
  - Write
  - Edit
  - Glob
  - Grep
  - Bash
---

# Linear メンテナンス

## 概要

Linear MCP と連携し、`.claude/linear/` 内のプロジェクト管理ファイル群を最新状態に同期する。

## コマンド

| コマンド | 動作 |
|----------|------|
| `/linear-maintain` | 全チームをメンテナンス |
| `/linear-maintain {slug}` | 指定チームのみメンテナンス |

---

## 実行ポリシー（起動＝実行確定）

このスキルは**起動した時点で実行確定**とみなす。実行可否やスキャンモードを起動時に問い直さない（AskUserQuestion で止まらない／ストレスフリー設計）。スキャン範囲は常に全対象（処理 1〜6。slug 指定時はそのチームのみ）とし、**走査深度のみ**実行時の effort で調整する（下表）。結果は最終レポートにまとめて報告する。

### effort 適応（走査深度）

実行時の effort は、Bash の `printenv CLAUDE_EFFORT` で取る（この SKILL.md は Read で読むので、本文に変数を書いても展開されない）。空なら `medium` として扱う。

| effort | 走査深度 |
|--------|---------|
| low / medium | 同期・検出系（処理 1〜5 と 6a の status 更新）のみ実施。6a のメンテナンス処理（圧縮・knowledge 切り出し）と 6b の品質整理は省略し、対象件数だけレポートに残す（速度優先） |
| high | 全処理（1〜6。6a/6b で全 Issue に issue-maintain の全処理フローを適用）を実施 |
| xhigh / max | 全処理に加え、knowledge 切り出し候補の重複排除を全チーム横断で網羅し、6b の整理対象走査（削除/圧縮/統合）を全セクション精読で行う |

effort によらず「止まらず実行し切り、実行後レポートで報告する」方針は不変。省略した処理はレポートに `省略（effort: {値}）` と明記する。

## Phase 0: backend ガード（linear 専用スキル）

このスキルは Linear 連携 backend 専用。Glob で `.claude/linear/*/` を確認し、「dir が存在し、かつプロジェクト slug サブディレクトリを 1 つ以上持つ」場合のみ続行する。
無効な場合は「このスキルは Linear 連携プロジェクト専用です（backend=linear）。ローカル backend の棚卸しは `/issue-workflow:maintain` を使ってください。」と案内して終了する（dormant 検出と同型のガード）。

## Phase 0.5: Linear MCP 利用可能性チェック

1. 軽量な Linear MCP 呼び出し（`mcp__linear__list_projects` など）を試みる
2. ツールが見つからない・接続エラーの場合: **Linear 同期がこのスキルの主機能であり MCP 抜きでは意味がないため、フォールバックせず中断する**。`「Linear MCP が利用できないため中断しました。MCP 接続を確認してから再実行してください」`と一言出して終了する（AskUserQuestion で続行可否を問い直さない＝起動時に止めない方針と整合）
3. 正常に応答が返った場合: そのまま通常フローに進む

---

## 処理内容

### 1. プロジェクト doc の更新

`linear/{slug}/projects/` 内の各プロジェクト doc を Linear MCP `get_project` で再取得・更新する。

- `last_updated` を今日の日付に更新
- 概要・ステータスを最新化
- **関連 Issue テーブルの更新**（後述）

> **プロジェクト doc テンプレート**: `${CLAUDE_SKILL_DIR}/references/project-doc-template.md` を Read で参照すること。

### 2. 関連 Issue テーブルの更新

Linear MCP `list_issues` でプロジェクト内の Issue 一覧を取得し、各プロジェクト doc の「関連 Issue」テーブルを更新する。

- 各 Issue の担当者・ステータスを最新化
- PR がある場合はリンクを追加
- Done の Issue はテーブルから削除（対応する issues/ ファイルがある場合はそちらで追跡）

### 3. Issue ステータス同期

`issues/` 内の `in-progress` ファイルを走査し、Linear MCP `get_issue` と `list_issue_statuses` を用いて、各 Issue の Linear 上ステータスとの整合性を確認する：

| ローカル状態 | 判定 | アクション |
|-------------|------|-----------|
| 進捗チェックリストが全完了 | completed 候補 | `status: completed` への変更を提案 |
| `follow_up` に記載された Issue が Linear 上で Done | 解消済み | follow_up から削除を提案 |

### 4. 完了プロジェクトのクリーンアップ

Linear 上でプロジェクトが Done の場合：

| 対象 | アクション |
|------|-----------|
| `projects/{project-name}.md` | 削除（下の `issue-files.py retire`） |
| 関連する `issues/` 内ファイル | 削除（下の `issue-files.py retire`） |
| `knowledge/` | **保持**（リポジトリの知見として永続的に有効） |

削除は Bash `rm` を直接打たず、`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/issue-files.py" retire <ファイル>...` で行う。HEAD に版があるファイルは削除し（`deleted=`。git から戻せる）、それ以外（追跡外・add しただけ）は削除せず `{DATA_DIR}/{slug}/archive/` へ移す（`archived=` / `archived_to=`。git から戻せないため）。レポートには出力のとおり分けて並べる（GitHub issue #422）

### 5. Follow-up 棚卸し

各プロジェクトの `.claude/linear/{slug}/follow-ups/*.md` を走査する:

- `status: open` のものを列挙する
- `created` から14日以上経過しているものを警告付きでハイライトする
- 結果をレポートに含める（個別の対処確認はせず、実行後レポートで一括報告する）

### 6. Issue メンテナンス

#### 6a. completed Issue の自動メンテナンス

issues/ 内のファイルを走査し、Linear MCP `get_issue` で取得したステータスを確認し、Done / Canceled になった Issue を検知したら、
**issue-maintain 相当の処理を自動実行**する。

##### 検知条件

| ローカル status | Linear ステータス | アクション |
|----------------|------------------|-----------|
| `in-progress` | Done | 控え（下の処理フロー 4b）→ completed に更新 → メンテナンス実行 |
| `in-progress` | Canceled | 控え（下の処理フロー 4b）→ canceled に更新 → メンテナンス実行 |
| `completed` | Done | 更新履歴に「メンテナンス:」記録がなければ実行 |

**メンテナンス済みの判定**: 更新履歴に `メンテナンス:` で始まるエントリがあればスキップ。

#### 6b. 全 Issue 品質整理

`status: in-progress` の全 Issue ファイルに対して、**issue-maintain の全処理フロー**を適用する。

##### 対象
- `status: in-progress` の全 Issue（6a で処理済みのものは除く）

##### 処理内容（issue-maintain SKILL.md の全ステップを適用）
0. 最初の書き換えの前に、issue-maintain の処理フロー 1.8 のとおり `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/issue-files.py" backup <Issue ファイル>...` を通す（git から戻せないファイルの控えを archive/ に残す）
1. テンプレート準拠チェック
2. 各セクション走査・整理対象の特定（削除/圧縮/統合）
3. 更新履歴のセッション単位統合
4. knowledge/ 切り出し候補の特定

##### knowledge 重複排除
複数 Issue から同一トピックの knowledge が候補に上がった場合、マージして1つの knowledge ファイルにする。全 Issue の候補を収集してから index.md と照合する。

#### メンテナンス処理（6a・6b 共通）

検知した各 Issue ファイルに対して、**issue-maintain の処理フロー**（整理対象の判定、圧縮、knowledge 切り出し、completed ファイルの削除）に従って処理する。詳細は issue-maintain SKILL.md を参照。

**実行フロー**: 起動＝実行確定のため、Issue メンテナンスは承認待ちせず実行し切る。実施内容（status 更新・圧縮・knowledge 切り出し・削除）は最終レポートにまとめて報告する。Issue ファイルの削除・書き換えの前に `issue-files.py` を通す（書き換え前の控えは issue-maintain の処理フロー 1.8、削除・退避は同じく削除フロー。status の更新は控えの後 = 下の処理フロー 4b）。プロジェクト doc（`projects/*.md`）の書き換え（処理 1・2）は Linear から取り直せるので控えを取らない。

---

## 処理フロー

```
1. .claude/linear/ 内の全チームを列挙（常時フルスキャン）
2. 各チームの projects/ 内のプロジェクト doc を列挙
3. 各プロジェクトについて:
   a. Linear MCP でプロジェクト情報を取得
   b. プロジェクトが Done → クリーンアップ候補としてマーク
   c. プロジェクトが Active → プロジェクト doc を更新
   d. 関連 Issue テーブルを更新
4. issues/ 内の全ファイルを走査
   a. Linear MCP でステータスを確認
   b. Done / Canceled を検知 → status を書き換える前に `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/issue-files.py" backup <Issue ファイル>...` を通し、status を更新
   c. completed / canceled ファイルに issue-maintain の処理フローを実行
   d. in-progress ファイルの follow_up 解消チェック
   e. in-progress ファイルに issue-maintain の全処理フローを実行
5. follow-ups/ 内の全ファイルを走査
   a. status: open の follow-up を列挙
   b. 14日以上経過のものを警告付きでマーク
6. knowledge 切り出し候補の重複排除
7. すべて実行し切り、結果レポートをユーザーに報告
```

## 出力レポート形式

```md
## Linear Maintain レポート

### プロジェクト doc 更新
| プロジェクト | 前回更新 | ステータス |
|-------------|---------|-----------|
| project-alpha | 2026-03-12 → 2026-03-15 | In Progress |
| project-beta | 2026-03-10 → 2026-03-15 | In Progress |

### 関連 Issue テーブル更新
- project-alpha: 3件更新（TEAM-500: In Progress, TEAM-501: Done → 削除, TEAM-502: 新規追加）

### completed Issue メンテナンス
| Issue | 処理 | knowledge 切り出し | 片付け |
|-------|------|-------------------|-------|
| TEAM-404 | 圧縮（358行→45行） | 仕様ドキュメント → knowledge/ | 削除（git から復元できる） |
| TEAM-578 | 重複削除（追跡外のため書き換え前を `archive/TEAM-578.md` に控えた） | 切り出し済み | 退避（`archive/TEAM-578.20261108T101500.md`。追跡外で git から戻せない） |

### Issue 品質整理
| Issue | テンプレート | 圧縮 | knowledge | 警告 |
|-------|------------|------|----------|------|
| TEAM-501 | 不足: 調査結果 | 3箇所 | - | - |
| TEAM-502 | OK | 1箇所 | API パターン | - |

### Issue ステータス同期
| Issue | ローカル | Linear | 提案 |
|-------|---------|--------|------|
| TEAM-449 | in-progress | Done | → completed + メンテナンス |

### follow_up 解消
| Issue | follow_up | Linear ステータス | 提案 |
|-------|-----------|------------------|------|
| TEAM-449 | TEAM-500 | Done | follow_up から削除 |

### Follow-up 棚卸し
| ファイル | タイトル | type | priority | source | 作成日 | 経過日数 |
|--------|---------|------|----------|--------|--------|---------|
| 20260320-fix-null.md | null チェック漏れ | bug | high | TEAM-123 | 2026-03-20 | 14日 ⚠️ |

### クリーンアップ
（対象なし）
```

---

## 注意事項

- 起動＝実行確定。承認待ちで止まらず実行し切り、**実行後にレポートで報告**する（AskUserQuestion で問い直さない）
- 不要な変更を git で取り消せるのは、`issue-files.py` が `tracked=` を返したファイルだけ。それ以外は書き換え前の控えと退避先をレポートに並べる
- Linear API のレート制限に注意（大量の Issue がある場合はバッチ処理）
- knowledge/ は**いかなる場合も自動削除しない**
- **writing-polish 連携は対象外**（設計判断）: このスキルの出力は機械的な status 遷移と実行後レポートのみで、Issue 本文のような散文成果物を新規生成しないため推敲を通さない（散文を生成する issue-maintain / issue-create 側は必須連携済み）

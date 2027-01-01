---
name: retrospective
description: >
  個人開発の振り返り。完了 Issue の分析、見積もり精度の確認、
  学びの抽出を行う。週次や月次の振り返りに使う。
  トリガー: 「振り返り」「ふりかえり」「retrospective」「レトロ」「/retrospective」
allowed-tools:
  - Read
  - Write
  - Glob
  - Bash
  - Skill
  - AskUserQuestion
---

<!-- 正本依存（SSoT pin）。Phase 2 の 9（進め方）は start の work-mode.md の「記録」の書式（キーと値・更新履歴の行）を読む。正本が変わったら 9 を確認して pin を打ち直す -->
<!-- SSOT: issue-workflow/skills/start/references/work-mode.md#記録 @02c32c57 -->

# 振り返り（Retrospective）

## 概要

`{DATA_DIR}/` 内のプロジェクトデータを分析し、指定期間の振り返りレポートを生成する。
完了実績・作業期間・スコープ精度・knowledge 切り出し・技術的負債の増減を定量的に把握し、
反復テーマからは概念ページ（concept）への統合を提案する。
Good / Problem / Try の振り返りフレームで対話的に学びを抽出する。

## コマンド

| コマンド | 動作 |
|----------|------|
| `/retrospective` | 過去2週間の振り返り |
| `/retrospective 1w` | 過去1週間の振り返り |
| `/retrospective 1m` | 過去1ヶ月の振り返り |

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

## effort 適応（分析深度）

実行時の effort は、Bash の `printenv CLAUDE_EFFORT` で取る（この SKILL.md は Read で読むので、本文に変数を書いても展開されない）。空なら `medium` として扱う。この値に応じて分析の深さを調整する。データ収集（Phase 1 の Source 1・2）・レポート保存（Phase 4）・writing-polish 連携（Phase 3.5）は effort によらず実施する。

| effort | 分析深度 |
|--------|---------|
| low / medium | 定量指標（Phase 2 の 1〜5 と 9: 完了実績・作業期間・スコープ精度・knowledge 件数・debt 増減・進め方）と前回 retro 比較（6）のみ集計する。反復テーマ検出（7）・再発失敗突合（8。Phase 1 の Source 3 取得ごと省略してよい）・概念ページ化提案（Phase 2.5）は省略し、Good / Problem / Try（Phase 3）は 3 項目を 1 回の問いかけにまとめる（速度優先） |
| high | Phase 1〜4 を全実施（指標 1〜9 の算出・概念ページ化提案・1 項目ずつの対話的な学び抽出） |
| xhigh / max | 全実施に加え、反復テーマ検出（7）は tags 集計に留めず該当 source 本文の共通パターンまで精読して統合候補を具体化し、再発失敗（8）は閾値未満（3 回未満）の tag も参考として列挙し、進め方（9）は覆した・変えた回の根拠の行を並べて、外れた判断基準（F / L / U の記号）を挙げる |

省略した指標はレポートに `省略（effort: {値}）` と明記する。

---

## Phase 1: データ収集

### Source 1: Event Bus（優先、軽量）

`.claude/events.jsonl` が存在する場合、まず Event Bus から完了 Issue を収集する。`on-issue-change.sh` hook が status: completed への遷移を即時記録しているため、ファイル更新日のヒューリスティックより信頼度が高い。

```bash
# 直近 200 件の issue:completed イベントを取得
source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh" 2>/dev/null
event_bus_tail "issue:completed" 200
```

各行は JSON Lines 形式: `{"ts":"<ISO8601>","plugin":"...","event":"issue:completed","payload":{"issue_id":"...","slug":"...","file":"..."}}`

- 期間フィルタ: `ts` を指定期間と比較
- dedup: 同じ `issue_id` + `slug` の組合せが複数イベントある場合、最新の ts を採用（同 Issue で status が toggle した想定）
- payload の `file` を直接 Read することで、Issue ファイルの詳細（type / scope_size / work_mode / work_mode_by）を取得（完了タスク数は自分で数えず、Phase 2 の 3. で `scope-size.py` に渡す）

### Source 2: Issue ファイル走査（fallback / 補完）

events.jsonl が存在しない、または直近のイベントが期間より古い場合（hook 導入前の Issue を含めたい場合）は以下にフォールバックする。

1. `{DATA_DIR}/` 内の全プロジェクトディレクトリを走査
2. 指定期間（デフォルト: 過去2週間）の **completed** Issue を収集
   - `更新履歴` の最新日付、または フロントマターの `last_active` で期間判定
   - フロントマターの `status: completed` で完了判定
3. 同期間の **canceled** Issue も収集
   - フロントマターの `status: canceled` で判定

### Source 3: failure:logged（再発失敗、任意）

failure-journal プラグインが publish する `failure:logged` イベントを振り返りの素材として取り込む。failure-journal 未導入でも壊れないよう graceful に扱う。

```bash
# 直近 200 件の failure:logged イベントを取得（events.jsonl / イベントが無ければ空を返す）
source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh" 2>/dev/null
event_bus_tail "failure:logged" 200
```

各行は JSON Lines 形式: `{"ts":"<ISO8601>","plugin":"failure-journal","event":"failure:logged","payload":{"tag":"...","...":"..."}}`

- 期間フィルタ: `ts` を指定期間と比較
- `.claude/events.jsonl` が無い / `failure:logged` イベントが 0 件の場合は何も取得できないので、この Source 全体を **graceful に skip** する（failure-journal 未導入の前提で動く）
- payload の `tag`（kebab-case の現象タグ）を Phase 2 の「再発失敗パターン」集計に渡す

### Source 統合

両 Source から取得した Issue を `slug + issue_id` で dedup する。Event Bus 側で取得できた Issue は file 経由で詳細を Read し、ファイル走査側のヒューリスティック判定をスキップしてよい（より高速）。canceled は Event Bus には現状流れないため、Source 2 のロジックで補う。

### 期間の解釈

| 引数 | 期間 |
|------|------|
| `1w` | 過去1週間 |
| `2w`（デフォルト） | 過去2週間 |
| `1m` | 過去1ヶ月 |
| `3m` | 過去3ヶ月 |

---

## Phase 2: 分析

収集したデータから以下の指標を算出する。

### 1. 完了実績

完了 Issue 数と type 別の内訳を集計する:

| type | 説明 |
|------|------|
| feature | 新機能追加 |
| bugfix | バグ修正 |
| investigation | 調査・検証 |
| debt | 技術的負債の解消 |

### 2. 作業期間

各 Issue の `created`（フロントマター）から完了日までの日数を算出:
- 平均日数
- 最短（Issue ID 付き）
- 最長（Issue ID 付き）

### 3. スコープ精度

対象期間の完了 Issue のファイルをまとめて `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/scope-size.py" check --basis done <Issue ファイル>...` に渡し、`verdict=` を次のとおり集計する（完了タスク数 `[x]` を数えるのも、上限と比べるのもスクリプト。自分で数えない / GitHub issue #425）:

- `over` → **スコープ膨張**
- `under` → **過大見積もり**
- `ok` → **適正**
- `skip`（`scope_size` が未設定・不明な値、またはチェックリストが 1 件も無い）→ 集計から除外する
- `missing=`（ファイルが既に消えている。exit 2）→ その Issue は集計から除外し、件数を「ファイルなし: X件」と添える

### 4. knowledge 切り出し

期間中に作成された knowledge ファイル数をカウント:
- `{DATA_DIR}/*/knowledge/` 配下のファイルを対象
- ファイルの作成日（`git log` またはフロントマターの日付）で期間判定

### 5. 技術的負債（debt）の増減

- 期間中に新規作成された debt Issue 数
- 期間中に完了した debt Issue 数
- 現在残っている debt Issue 数（全期間）

### 6. 前回 retro との比較

`{DATA_DIR}/retrospectives/*.md` を Glob で列挙し、最新 1 件（今回生成前の最終ファイル）を Read する。存在しない場合はスキップ。

前回の `Try` セクションの各項目について、今回の期間内の Issue / knowledge / Good / Problem を参照して以下を判定する:

| 前回 Try の状態 | 判定 |
|----------------|------|
| 今回 Good に同系のテーマが出現 | ✅ 改善が効いた |
| 今回 Problem に同系のテーマが再出 | ⚠️ 未解決 |
| どちらにも現れない | ❓ 忘れられた可能性 |

キーワード照合は単純な部分一致でよい（完全な NLP は不要）。

### 7. 反復テーマの検出と概念ページ化

期間中に作成された source（`{DATA_DIR}/*/knowledge/*.md`、`concepts/` 配下は除く）のフロントマター `tags:` を集計する。

- 同じタグが 2 件以上の source に現れた場合、反復テーマとして警告
- `tags` がない knowledge は集計対象外
- **既存 concept の照合**: その反復タグを扱う概念ページ（`knowledge/concepts/*.md`）が既にあるか確認する
- 警告フォーマット:
  ```
  🔁 反復警告
    - タグ「{tag}」が {N} 件の source に現れています:
      - {knowledge-file-1.md}
      - {knowledge-file-2.md}
    - 横断する共通パターン・根本原因がある可能性があります。
    - {既存 concept があれば「→ 概念ページ concepts/{xxx}.md が関連します」を併記}
  ```

反復テーマは「複数 source を横断する共通テーマ」であり、概念ページ（concept）に統合する最有力候補。Phase 2.5 で concept 化を提案する。

閾値（デフォルト 2 件）は SKILL.md のこの定義に従う。

### 8. 再発失敗パターン（任意・failure:logged）

Phase 1 の Source 3 で取得した `failure:logged` イベントを集計する（取得できなかった場合はこの指標全体を skip）。

- 期間内の `failure:logged` を payload の `tag` 別に件数集計する
- 同一 `tag` が **3 回以上**再発しているものを「再発失敗パターン」として振り返りで取り上げる
- 報告フォーマット例:
  ```
  ⚠️ 再発失敗パターン
    - タグ「{tag}」が期間内に {N} 回記録されています
  ```

**責務の境界**: retrospective は再発失敗を**振り返りの素材として提示するだけ**にとどめる。「この失敗を CLAUDE.md / hook / skill のどこに反映すべきか」という規約還流の提案は `failure-journal:retro` の責務であり、ここでは行わない（重複を避ける）。3 回以上のパターンを見つけたら `failure-journal:retro` の実行を案内するに留める。

### 9. 進め方（work_mode）

start の Phase F7 か単独の issue-create が決めた進め方の判断が当たっていたかを見る（GitHub issue #587）。書式は start の `references/work-mode.md` の「記録」。完了 Issue のファイルを Read して数える:

- frontmatter の `work_mode`（`feature-dev` / `lightweight` / `self`）× `work_mode_by`（`auto` / `asked` / `user`）の件数を表にする
- 更新履歴の `進め方を覆した:` と `進め方を変えた:` の行を数え、Issue ID と「前 → 後」を並べる。`覆した` が多い判断基準は、外れた基準の候補として取り上げる
- `work_mode` の無い Issue は「記録なし」、3 値に無い値は「不明」に数え、表には入れずに件数だけ添える

---

## Phase 2.5: 概念ページ化の提案

反復テーマ（Phase 2 の指標 7）で検出した「横断する共通タグ」は、複数 source を繋いで初めて見える知見＝概念ページ（concept）の素材になる。要約の寄せ集めではなく「繋げる」ことが knowledge の価値の本体であり、retrospective はその俯瞰的な発見の場として機能する。

### 提案ロジック

反復タグごとに次を判定して提案する:

1. **既存 concept がある**: その concept に未統合の source があれば、`/issue-maintain` の波及フロー（「関連ソース」への `[[ ]]` 追加・「横断的知見」更新）を案内する
2. **既存 concept が無い & 該当 source が 2 件以上**: 新規概念ページの作成を **AskUserQuestion** で提案する
   - question: "反復テーマ「{tag}」を概念ページ（concept）に統合しますか？"
   - header: "概念ページ化"
   - options:
     1. label: "ドラフト作成" / description: "concepts/{tag}.md のドラフトを作り、関連 source を [[ ]] で繋ぐ"
     2. label: "あとで" / description: "提案だけ残してレポートに記録"
     3. label: "不要" / description: "概念ページ化しない"

### ドラフト作成

「ドラフト作成」が選ばれた場合、`{DATA_DIR}/{slug}/knowledge/concepts/{concept-slug}.md` を作成する:

- セクション構成・frontmatter（`kind: concept`）は issue-maintain スキルの「概念ページへの波及」節のテンプレートに従う
- 「関連ソース」に反復タグを持つ source を `[[name]] — 観点` で列挙する
- 「横断的知見」は反復 source を読んで共通パターン・矛盾を埋める。埋められない部分は「未解決の問い」に回す
- 作成後 `knowledge/index.md` を更新する（ファイル列は `concepts/{slug}.md`）
- 作成前に内容をユーザーに提示し承認を得る

---

## Phase 3: 振り返りフレーム

分析結果を提示した後、ユーザーに以下を問いかけて対話的に振り返りを促す:

1. **Good**: うまくいったこと、効率的だったアプローチ
2. **Problem**: 困ったこと、時間がかかったこと
3. **Try**: 次にやってみたいこと、改善したいこと

- 各項目について1つずつ質問する（一度に全部聞かない）
- ユーザーの回答を受けて、分析データと照らし合わせた気づきがあればコメントする
- ユーザーが「特になし」「スキップ」と言った場合は次に進む

---

## Phase 3.5: writing-polish 連携（本文添削・必須）

生成した振り返りレポートの散文を、ファイル保存（Phase 4）の直前に writing-polish へ渡して推敲する。`writing-polish` が有効なら**必ず**実行する。無効か未導入のときだけ skip（プラグイン独立性のため。後方互換）。

1. 有効かの判定（有効なものだけを見る判定。`${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh` が user → project → local の settings の明示値で `1` / `0` を出す）:
   ```bash
   echo "WRITING_POLISH=$(bash "${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh" writing-polish)"
   ```
   `WRITING_POLISH=0` → 本 Phase を skip。
2. `WRITING_POLISH=1` のとき、`Skill` tool で `writing-polish:writing-polish` を `--embed` で呼び（振り返りレポートは確立した tone 種別がないため tone は省略し、writing-polish の文書種別自動判定に委ねる）、レポートの散文部分を渡す。
3. 返ってきた推敲済みテキスト（`POLISH_RESULT_START`〜`POLISH_RESULT_END` マーカー間のみ抽出。サマリ・変更点リストは本文に含めない）を本文の代わりに使う。ただし **Good / Problem / Try 等の見出し構造・統計表（指標テーブル）・反復警告フォーマットは変更しない（構造を壊す結果は破棄し元案を使う）**。変更があれば何を変えたか一言添える。
4. fallback: 呼び出し失敗時は warning を出し、添削前の本文で完了する。

---

## Phase 4: レポート保存

振り返り結果を `{DATA_DIR}/retrospectives/YYYY-MM-DD.md` に保存する。

- テンプレートは以下を参照:
  → Read `${CLAUDE_SKILL_DIR}/references/retrospective-template.md`
- ディレクトリが存在しない場合は作成する
- 保存前にレポート内容をユーザーに提示し、承認を得る

---

## 処理フロー

```
1. 引数から期間を解釈（デフォルト: 2w）
2. .claude/events.jsonl の issue:completed を期間フィルタで収集（Source 1）
3. {DATA_DIR}/ 内の全プロジェクトを走査して期間内の completed/canceled Issue を収集（Source 2、Event Bus に無い分の補完 + canceled 対応）
4. .claude/events.jsonl の failure:logged を期間フィルタで収集（Source 3、任意。events.jsonl / イベントが無ければ skip）
5. Source 1 と Source 2 を slug+issue_id で dedup・統合
6. Phase 2 の各指標（1〜9）を算出
   - 前回 retro との比較（6）: retrospectives/ を Glob で列挙し最新 1 件と照合
   - 反復テーマ検出（7）: 期間中の source の tags を集計（`concepts/` は除外）
   - 再発失敗パターン（8）: Source 3 の failure:logged を tag 別集計（3 回以上のみ取り上げ。取得不可なら skip）
   - 進め方（9）: 完了 Issue の work_mode × work_mode_by と、更新履歴の `進め方を覆した:` / `進め方を変えた:` の行を数える
7. 分析結果をユーザーに提示（反復警告・再発失敗・前回比較を冒頭で目立たせる）
8. Phase 2.5 概念ページ化の提案（反復テーマを concept に統合するか。承認時はドラフト作成 + index.md 更新）
9. Phase 3 の振り返りフレーム（Good → Problem → Try の順に対話）
10. テンプレートに沿ってレポートを生成
10.5 Phase 3.5 writing-polish 連携（保存直前にレポート散文を推敲。tone は省略し自動判定。見出し構造・統計表は保全）
11. レポート内容をユーザーに提示し、承認を得る
12. {DATA_DIR}/retrospectives/YYYY-MM-DD.md に保存
```

---

## 注意事項

- データが少ない場合（完了 Issue が0件など）でも振り返りフレームは実施する
- canceled Issue は完了実績には含めず、別途「キャンセル: X件」として報告する
- スコープ精度は `scope-size.py` が `verdict=skip` を返した Issue（`scope_size` が無い・不明な値、チェックリストが無い）をスキップする
- 前回 retro との比較は最新 1 件のみ対象とする（複雑化を避けるため、それ以上の履歴比較は別機能）
- 初回実行（過去ファイルなし）の場合は前回比較セクションをスキップする
- 進め方の集計は `work_mode` の無い Issue を外し、「記録なし」の件数だけ添える

# CLAUDE.md - claude-plugins

Claude Code プラグインのマーケットプレイス repo。プラグイン全体で減らしたいのは、作業中に人が判断・修正・差し戻しをする回数で、`.claude-plugin/scripts/measure-interventions.py`（transcript から人の介入を数える）で測る。code-review はこれに加えて、レビューが見落とす指摘を減らす（recall fixture `evals/fixtures/recall/` で測る）。使われていない skill・プラグインは実利用の計測（#695）で畳む。

特定のファイルを触るときだけ要る規約は `.claude/rules/` に `paths:` 付きで置いてある（hook・シェル・skill / command / agent・検証スクリプトとテスト・evals・コードコメント）。該当するファイルを Read / Write / Edit したとき（Bash では `cat`・`head` のような読み取りのとき）に読み込まれる。読み込まれるのはファイルを操作した時点なので、新しい hook・シェル・skill を作るときは書く前に該当する規則を Read する。

## 置き場所の規約

コードを読めば分かる構成は書かない。どこに何を置くかの決まりだけを書く。

- 各プラグインは `{plugin-name}/` で独立したディレクトリ。マニフェストは `.claude-plugin/plugin.json`、中は `commands/` `skills/` `agents/` `hooks/` `references/` `scripts/` `rules/` `evals/`（あるものだけ）と `CHANGELOG.md` / `README.md`。LICENSE ファイルは置かない
- `.claude-plugin/marketplace.json` は plugin.json から派生する。`.claude-plugin/lib/` は複数の消費サイトへ複製する正本（`safe-hook.sh`・`routing-axes.md`・`comment-rule.md`・`backend-detect.md`・`plugin-enabled.sh`・`guide-display.py`・`doc_locate.py`・`doc-sync-rule.md`・`status-signal.tsx`）。複製は正本を直して全消費サイトへ反映し、`validate_plugin_quality.py` が一致を検証する。消費サイトの一覧は `validate_plugin_quality.py` の冒頭の定数（`BYTE_REPLICAS`・`*_CONSUMERS`）にある。safe-hook.sh は hook を持つ全プラグイン、backend-detect.md は区間を持つ SKILL.md を走査して決まる
- repo 直下の検証・計測スクリプトは `.claude-plugin/scripts/`（各スクリプトの冒頭 docstring が説明の正本）、回帰テストは `.claude-plugin/scripts/tests/`
- 機械層の検査の並びの正本は `machine-layer.sh`（exit 0 緑 / 1 検出 / 2 判定不能）。Stop hook（`auto-quality-check.sh`）と self-review の前段の両方がこれを呼ぶ
- `.claude/` はリポジトリローカルの設定で、プラグインではない（git 追跡下）。`settings.json`（Stop hook と PR の即時マージの deny）、`rules/`、`review-oracles.sh` / `doc-checks.sh` / `mutation-test.sh`（どれも存在自体が opt-in の宣言）、`review-guide.json`（読み合わせのガイドを表示するかの設定）、`commands/` `skills/`（配布しない自前の /quality-check）、`adr/` `designs/`（この repo 自身の設計判断と設計書）
- `docs/` は横断の設計指針（pipeline-design / rule-placement / skill-writing / event-bus / shared-state / testing-pitfalls / ssot-pin / plugin-eval / issue-workflow-migration と session-reports/）
- `INDEX.md` はプラグイン詳細の一覧で、plugin.json との一致を検証される。下の表は `validate_ssot.py` が記載漏れを、`/quality-check` が数を確かめる

## プラグイン一覧

各プラグインの説明は 1 行要約のみ（このファイルは毎セッション常駐するため）。機能内訳・設計判断の詳細は INDEX.md・各プラグインの README / SKILL.md・`.claude/designs/` を参照。

| プラグイン | コマンド | スキル | agents | hooks | 説明 |
|-----------|---------|-------|--------|-------|------|
| code-review | 6 | 6 | - | SessionStart, Stop, PreToolUse | 組み込みの /code-review を中核にした PR レビュー・セルフレビュー / コメント精査 / 受けたレビューコメントの仕分け / PR の読み順ガイド / 計測結果の更新 |
| dev-workflow | 4 | 7 | - | SessionStart, PreToolUse, PostToolUse | Git コミット・PR 作成・UI 動作確認・バグ診断・worktree 並列開発 + 一括棚卸し（chrome-devtools MCP 同梱） |
| harness-keeper | 2 | 4 | - | - | Claude Code 設定管理・CLAUDE.md 監査・CC アップデート追従・eval 回帰テスト・コンポーネント追加前判断 |
| issue-workflow | 14 | 14 | 4 | SessionStart, UserPromptSubmit, FileChanged, PostToolUse | Issue 管理（旧 linear/indie の統合後継。backend 自動判定） |
| plugin-manager | 1 | - | - | SessionStart, PostToolUse, UserPromptSubmit | インストール済みプラグインの一括更新 + deprecated の自動移行（_superseded_by）+ 後発追加通知 + 動いているセッションへの更新通知 |
| plugin-feedback | 1 | 1 | - | SessionStart | プラグインへの改善要望・バグ報告を GitHub Issue 化 |
| feature-dev | 1 | 1 | 2 | SessionStart | 8 phase 機能開発ワークフロー（spec 品質ゲート・G-V fix ループ・self-review 委譲） |
| notebooklm-workflow | 2 | 2 | - | SessionStart | NotebookLM 連携ワークフロー（notebooklm-mcp-cli を .mcp.json で同梱） |
| guardrail-protect | - | - | - | PreToolUse, PostToolUse, Stop | git commit の hook 迂回・lint/hook 設定ファイルの骨抜き編集・隔離なしの hook スクリプト実行・公開先への業務情報送信・zsh で壊れる書き方・gh run list --commit への短縮 SHA・知らない間のブランチ切り替え後の git 書き込みをブロック + gh の読み取りで本文が欠ける書き方・transcript の grep 集計・設定と違う言語の応答を知らせる |
| doc-freshness | 1 | 1 | - | PostToolUse, SessionStart | frontmatter による project doc の鮮度機械強制（走査 + hook 検知 + stale 通知） |
| bdd-spec | 3 | 3 | - | - | BDD spec の scaffold（create）・5 観点静的レビュー（evaluate）・Vitest のテストへの変換（to-test） |
| adr-keeper | 1 | 1 | - | PreToolUse, SessionStart | 設計判断 (ADR) の append-only 蓄積と supersede 機械化 |
| failure-journal | 2 | 2 | - | SessionStart, SubagentStart | 再発失敗の fingerprint 集計と閾値超えの規約還流提案（自己訂正の candidates 自己申告つき） |
| writing-polish | 2 | 2 | 1 | SessionStart | 文章の語句レベル推敲（最小差分 diff → 採否、過剰修正抑制、日英対応）+ 計画書・報告書の組み立てレビュー（前例との突き合わせ・読み手役 agent） |
| design-doc | 2 | 2 | 1 | - | 技術設計書の作成・永続化・supersede・多視点レビュー（実装ブリッジ必須） |
| spec-advisor | 1 | 1 | - | - | タスク内容から設計系成果物（WHAT/HOW/WHY）を判断して実装前に提案 |
| living-spec-workflow | 2 | 2 | - | - | **deprecated → project-hub**（living spec は project-hub に統合。全マシンの移行後に削除） |
| project-hub | 4 | 5 | - | SessionStart, UserPromptSubmit | PJ の決定（living spec）と段取り（複数の sub を 1 つの hub で束ねる。確認の要らない連絡は自動・hub から sub を起動） |


## セットアップ

```bash
# pre-commit hook を有効化（初回のみ）
git config core.hooksPath .githooks

# SSoT 検査の前提（必須）。jsonschema が無いと validate-ssot.sh が exit 2（判定不能）を返し、pre-commit が止まる。
# pyyaml は recall fixture の判定（evals/fixtures/recall/judge.py）とその回帰テストが使う
pip install jsonschema pyyaml
```

## コミット規約と版

- Conventional Commits: `<type>(<scope>): <日本語description>`。scope はプラグイン名で、複数プラグインにまたがるなら省く
- プラグインの内容を変えたら plugin.json の version を上げ、CHANGELOG.md（Keep a Changelog 形式。`feat` → Added / `fix` → Fixed / `refactor` → Changed / `chore` は原則省く）も同時に書く。上げないと使う側で更新が検知されない。pre-commit が止める
- 主な経路は、CHANGELOG のエントリを `## [vNEXT]` の見出しで書いてから `bash .claude-plugin/scripts/bump-version.sh {plugin-name} --sync`（plugin.json / marketplace.json / INDEX.md / CHANGELOG.md を同時に更新し、vNEXT を patch の次版へ解決する。minor / major は level を指定）
- 版の上げ幅は変更したファイルの種類で決める。commit type が `docs` で、変更が `*.md` と version / CHANGELOG だけなら PATCH。MINOR を当てると `plugin-manager:update-all` の利用者に「機能追加が入った」と誤った合図を送る（pre-commit は上げ幅を見ない）
- main を取り込むコミットでは、pre-commit は版を HEAD でなく取り込み元の main と比べる（main 以外の取り込みは、いつもどおり HEAD と比べる）。ブランチの変更が残るプラグインは、版が main より上なら上げ直さなくてよく、同じか低ければコミットが止まる。main と同じ内容になったプラグインは見ない。衝突しない `git merge` は pre-commit を通らず、CI の `check-version-bump`（版が main と違うかだけを見る）が拾う
- プラグイン配下の md / sh / py に書く版ラベルは `vNEXT` と書き、具体的な版番号を手書きしない（書く時点では値が確定しておらず、実測で 3 回再発した）。`bump-version.sh` がそのプラグイン配下だけを実版へ置き換え、`validate_plugin_quality.py` が bump 済みなのに残っている `vNEXT` を止める。行内コード・フェンスの中は置き換えも検出もされないので、`references/prompts/focus/*.md` のようにフェンスで丸ごと囲った doc では版ラベルを使わず issue 番号で参照する。repo 直下の共通スクリプトと docs はプラグインの版に属さないので、版ラベルを持たせず issue 番号か設計ノートへのパスで参照する（経緯: `code-review/references/design-notes/pending-optimizations.md ## 9`）
- plugin.json の version / description を変えたら marketplace.json も同期し、依存先が変わったら `_requirements` と `check-deps.sh` の両方を直す。どちらも `validate-ssot.sh` が止める

## プラグイン開発ルール

- 各プラグインは独立して動く（プラグイン間の依存は禁止）。依存を避けて複製が生まれたら、分割の単位が誤っているシグナルとして扱う
- プロジェクト固有の情報（社名・チーム名・実際の Issue ID 等）を含めない
- パスは `${CLAUDE_PLUGIN_ROOT}` で参照してポータブルにする
- 新しい skill / agent / hook / command を足す前に、`harness-keeper:component-addition-advisor` で既存の拡張で解けないかを判定する
- issue-workflow の backend 分岐: 共通機能は `BACKEND=local|linear` と `{DATA_DIR}` の変数化と、「BACKEND=linear のときのみ」の条件付き Phase で表す（ADR-20260722164106）。backend の判定述語は「データ dir が存在し、かつ slug サブディレクトリを 1 つ以上持つ」で、SKILL の Phase 0 と hook（`hooks/lib/detect-backend.sh`）でそろえる。Phase 0 の手順は `.claude-plugin/lib/backend-detect.md` が正本（片方だけ直すとスキルごとに判定が食い違う）

## ルール配置の意思決定（決定的 hook > LLM 判定）

新しいルール・制約は Hook（決定的に検証できる）> Skill / Agent（文脈で判断する）> CLAUDE.md（恒常的に参照する規約）の順で置き場所を決める。遵守率は Hook 100% / Skill 約 90% / CLAUDE.md 約 80%。CLAUDE.md の規則が 2 回以上破られた・修復のコストが高い・if / grep / diff で判定できる、のどれかに当たれば Hook への昇格を検討する。判定フロー・判定表・昇格基準は `docs/rule-placement.md`。

## コスト×精度パイプライン設計指針（多段 agent スキル/コマンド）

新しい深掘り系のスキル・コマンド・agent team を設計するときは、着手前に `docs/pipeline-design.md` を読み、10 原則のどれを採りどれを捨てたかを SKILL.md に一言残す。常に効く要点:

- モデルルーティング: 探索・収集は `sonnet`、判断・検証・統合は `opus` を、agent の frontmatter か skill の本文で明示する（継承に任せない）。effort も agent の frontmatter に書く（main と別のモデルで動く sub は session の effort を継がない / CC 2.1.317）。別名は親（実行時に選んだメインモデル）の世代に解決されるので、モデルに具体 ID をピン留めしない（ピン留めは実行時の選択を無視する。世代の同定が目的の値は除く）。世代と単価の関係・`CLAUDE_CODE_SUBAGENT_MODEL(_FORCE)` の扱いは `docs/pipeline-design.md`
- `fable` は使わない（プロジェクト方針）。独立性は別コンテキストでの起動と、発見者の推論を渡さないことで担保する
- subagent が報告した外部仕様・既定値・バージョン・数値は、実装・起票・レポートに書く前に一次ソースで確かめる。反証の層は findings に効くが、指摘が前提として持ち出す事実には効かない（実測 3 回）
- 現行世代のモデルで逆効果になる足場を書かない: ①「積極的に委譲せよ」（委譲過剰を招くので、体数の上限を書く）②「自分でダブルチェックせよ」（検証は独立した agent の層に置く）③「重要な指摘だけ報告せよ」（recall が落ちるので、全件を報告させて下流で絞る）。根拠を強制する手順とスコープの定義は残してよい。適用除外の詳細は `docs/pipeline-design.md`

## Event Bus と Shared State

- hook を Pub/Sub の Message Bus として使う。イベント名は `<domain>:<verb-past>` の snake_case で、プラグインのプレフィックスを付けない。subscriber はプラグイン名の完全一致で絞らず、前方一致か event 名で絞る（hook 系の `plugin` 欄は `<plugin>:<hook>` の複合値になる）。イベント表・永続化・API・責務は `docs/event-bus.md`（イベント表は検査が publish の実装と照合する）
- 複数プラグインが読み書きする永続ファイル（session-context / follow-up / knowledge）には producer / consumer を明示する frontmatter が要る。新設・変更するときは `docs/shared-state.md` を読む

## Gotchas

この repo で実際に起きた失敗から来た規範。ファイルの種類に結び付くものは `.claude/rules/` にある。

- 記録から現在の状態を断定しない。issue の title・コミットメッセージの参照番号・過去のコメントは書かれた時点のスナップショット。issue について述べる前に `gh issue view <N> --json title,body,comments` で本文とコメントを読み（`--comments` は非 TTY で本文を出さない）、集計値を引く前に集計を自分で回す。実例はどれも 1 コマンドで否定できた（実装済みの issue を未着手と推薦した・コメントの「サンプル待ち」を信じて判定不能と結論した・参照番号だけで状態を断定した）。`gh-ref-guard` が塞ぐのは本文中の参照の実在だけで、この型は掛からない
- 機構・守備範囲・原因を書く前に、その行のコードとコメント・正本の契約を 1 回読む（実測 6 回 / #257）。挙動を誤りと断じる前に直上のコメントを読み（意図が書いてあることが多い）、ハーネスや集計の結果を根拠にするときはそれが何を読んでいるかを確かめる。実例: 読んでいないファイルを「読む」と issue に書いた / evals の PASS を作業ツリーの回帰なしの根拠にした（evals はインストール済みの版を読む）
- 未知のデータを集計・変換する前に 1 件ダンプして構造を確かめる（実測 5 回 / #163）。壊れ方が「全件 None」のように一様なので、出力を見ても異常に見えない。構造の正本があれば先に読む（transcript / payload は `code-review/references/orchestration-measurement.md`）
- agent に「再現せよ」「動かして確かめよ」と委譲する回は、dispatch の前に `.claude/events.jsonl` の行数と `git status --porcelain` を控え、完了後に突き合わせる（#194）。prompt に隔離を書いても守られなかった実測があり、Edit / Write でツリーを書き換える経路は機械では判定できない
- 回帰テストと移植性は CI でしか見えない。回帰テストは pre-commit でも Stop hook でも回さず、PR の CI の validate が ubuntu と macOS で回す（2026-11-08 決定 / #436。並列の作業がコミットのたびにフルスイートを回して待ちと時間切れを出していた）。macOS は Intel の実行機 2 台で分担し、結果を `validate (macos-latest)` にまとめる。main への push では ubuntu だけで回す（2026-12-22 決定）。テストが落ちる変更でもコミットは通るので、push して両 OS の job を見るまで完了と見なさない。手元で先に確かめるなら `python3 .claude-plugin/scripts/run-tests.py`
- SSoT pin: 言い換え・要約で複製した消費サイトは冒頭に `<!-- SSOT: <path>#<anchor> @<hash8> -->` を宣言し、`check_ssot_pins` が正本の節とのずれを止める。打ち直しは `--update-ssot-pins`（明示操作・repo 全体を一括）。記法と落とし穴は `docs/ssot-pin.md`

## 品質チェック

- プラグインを作る・変えたら `/quality-check` で全プラグインの品質を検証する（LLM の判定が要る項目はここにだけある）
- 機械の検査は、プラグイン関連のファイルを変えたターンの終わりに Stop hook（`auto-quality-check.sh`。`machine-layer.sh --no-tests` を呼ぶ）が回し、検出を通知する（ブロックはしない）。中身は `validate-ssot.sh`・`validate_plugin_quality.py`（検査項目の正本は冒頭 docstring）・`claude plugin validate`。Claude に注入するのは、まだ伝えていない検出を最初に出すときだけ（直らない検出を毎回注入するとターンが終わらなくなる。2026-10-08 に 15 回以上ループした）
- レビューの見逃しを受けて code-review の手順・係・検査を直したら、`.claude-plugin/review-misses.json`（台帳）に行を足す。受け持つ決まりの文かテストが消えると `validate_plugin_quality.py` が止める。行の書き方は `check_review_misses` の docstring
- スキルの description・トリガーフレーズを変えたら `evals/runner.py` で回帰を確かめる。evals の回し方は `.claude/rules/evals.md`

## ブランチ運用

- PR 必須。main へ直接コミット・push しない（GitHub のルールセット「main: PR 必須」が直接の push・force push・削除を拒否する）
- コミットは `dev-workflow:git-commit-helper` を通し、`--no-protect` を渡さない
- PR を出したら auto-merge を有効にし、即時のマージはしない（2026-11-08 決定）。有効にする経路は `mcp__ccd_pr__set_auto_merge` だけで、`merge_method: "merge"` を渡す（これまでのマージは merge commit）。CI が緑になるまでマージされないことは、ルールセットの必須のチェック `validate (ubuntu-latest)` / `validate (macos-latest)` が担保する。`.claude/settings.json` の deny が `gh pr merge`（`--auto` を含む）・`gh api` の merge エンドポイントと GraphQL の mergePullRequest / enablePullRequestAutoMerge・GitHub MCP のマージを拒否している
- draft の PR は、auto-merge を有効にしても、ready にするまでマージされない
- `validate.yml` の job の名前（`validate` の matrix の `ubuntu-latest` の組の `name` と、`validate-macos` の `name`）を変えると、チェックの名前が必須のチェックと合わなくなり、auto-merge がいつまでもマージしない。変えたらルールセットの必須のチェックも合わせる

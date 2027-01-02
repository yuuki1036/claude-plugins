# dev-workflow

Git 操作・PR 作成・UI 動作確認・バグ診断・git worktree 並列環境セットアップを束ねた開発ワークフロープラグイン。原子性重視のコミット、Linear Issue 連携 PR、chrome-devtools MCP による UI 自動化、feedback loop 駆動のバグ診断、worktree 単位の DB / port 分離をサポートする。

## コマンド一覧

| コマンド | 対応スキル | 役割 |
|----------|-----------|------|
| `/commit` | git-commit-helper | 変更を分析して原子性重視の高品質コミットを作成 |
| `/pr` | pr-creator | 差分とコミット履歴から PR を自動作成 |
| `/ui-verify` | ui-verify | Web UI の動作確認・バックエンドと DB の確認・スタイル調整・スクリーンショット取得 |
| `/diagnose` | diagnose | 厄介なバグ・性能劣化を feedback loop 駆動の 6 Phase 規律で診断 |

worktree-setup / worktree-teardown はコマンドを持たず、トリガーフレーズまたはスキル直接呼び出しで起動する。

## 含まれるスキル

### git-commit-helper

原子性を重視した高品質な Git コミットを作成するスキル。変更を分析して論理的な作業単位に分割し、Conventional Commits 準拠の日本語メッセージでコミットする。

- Protected branch の安全性チェック
- 変更の自動分割判定（1 コミット = 1 作業単位）
- ファイル単位での `git add <file>` によるステージング
- Conventional Commits 準拠の日本語コミットメッセージ生成（subject 行の品質規約つき）
- writing-polish soft 連携（opt-in）でコミットメッセージを推敲
- このセッションで self-review を回していない変更なら、コミットの前に self-review と読み合わせ（review-guide）を回すかを聞く（code-review が有効なときだけ。このセッションで self-review を回した後（その後の変更が、self-review が直した分・説明の文書・コメント・弱めていないテストの変更・等価な書き換えだけの回を含む。手順書や規約の動きを変えた回は聞く）と、フローの中で利用者が回さないと決めた回は聞かない。軽量フロー・feature-dev から起動されたことだけでは飛ばさない）
- 提案から読み合わせを始める回は、リポジトリの `.claude/review-guide.json` かマシンの設定（`~/.config/yuuki1036-claude-plugins/defaults.json`）が `{ "show_guide": false }` なら、読み順ガイドを表示せずに同じ工程を通す。設定が無い回と読めない回は表示する。利用者がその会話で指示した回は、設定より指示を優先する。両方にあればリポジトリを優先する（[リポジトリ直下の README](../README.md#マシンごとの既定値)。GitHub issue #820・#853）
- コミットの前に doc-sync（issue-workflow）で文書とコメントの整合を確かめる（issue-workflow が有効なときだけ。呼び出し元の base を `--base` で渡し、渡せない回は doc-sync が使った base を 1 行出す。このセッションで回した後にコードを変えておらず、base も同じなら飛ばし、飛ばした理由を 1 行出す）

**トリガー例**: 「コミットして」「変更をコミット」「/commit」

**引数**: `--no-protect`（Protected branch への直接コミット許可） / `--with-push`（コミット後に自動プッシュ）

### pr-creator

差分とコミット履歴から description を自動生成して PR を作成するスキル。Linear Issue 連携にも対応。

- リポジトリの PR テンプレート自動検出・準拠
- ブランチ名から Linear Issue ID を抽出して情報を取得
- 概要を What / Why / Outcome の三要素で記述（字数制約と両立）
- gitignored パス・ローカル限定ドキュメント参照の検出
- UI PR の Screenshots は、このチェックアウトが今のブランチに切り替わった後に撮った ui-verify の撮影を使い（`scripts/pick-screenshot-dir.sh` が選ぶ）、無ければ snap で撮る。前に別のブランチで撮った画面は添付しない
- 変更の要点を 1〜2 枚の図にして添付するかを聞く（UI 変更の有無は問わない。`--no-diagrams` で止める）。聞くのは、処理の流れ・順序や集計の範囲が変わる PR、変更の境界をレビューで判断してもらう PR、複数の層にまたがる PR。「図も付けて」と頼んだ回は聞かずに作る。PR 本文の承認を省くと明示した回も、これらの条件に当たれば聞かずに作る。図の型は主題ごとに選ぶ: 状態の移り変わりは状態遷移図、層をまたぐ呼び出しの順と分岐はシーケンス図、流れ・範囲は箱と矢印。JSON の定義から `scripts/diagram-svg.py` が SVG を組み、`scripts/svg-to-png.sh` で PNG にする
- 添付できるかは `scripts/attach-check.sh` が決める（gh の `--attach` 対応・書き込み権限）。guardrail-protect が有効で、base リポジトリが private と確定しないときも添付を外す（public-leak-guard が `gh pr create` ごと止めるため）。外した回は、理由と PR 作成後の手動での添付をレポートで案内する（説明図は作らないので、図のファイルが無いことも伝える）
- 既定は draft の PR として作成（ready を頼まれたか、リポジトリ規約・設定の `pr_draft_default`・利用者の `~/.claude/CLAUDE.md` のどれかが ready を指定すれば ready。この順に見て、最初に指定のあったものに従う）

**トリガー例**: 「PR 作って」「プルリクエスト作成」「/pr」

### ui-verify

chrome-devtools MCP を使って Web UI の動作確認・スタイル調整・スクリーンショット取得を自動化するスキル。dev server の起動確認から console / network エラー監視、複数 viewport 撮影まで一貫サポートする。

- `verify`: 動作確認（console / network エラー検知、主要シナリオ smoke test）
- `backend`: 画面を使わず、バックエンドと DB を起動して、応答と DB の中身を確かめる。画面に関わらない変更のときに使う。自動テストの実行は数えない
- `tune`: スタイル調整ループ（撮影 → 編集 → リロード → 再撮影）
- `snap`: スクリーンショット収集（デフォルト desktop 1 枚、`--viewports=...` で複数 viewport 撮影）
- dev server はセッション中保持し、タスク完了ごとの再起動を避ける
- 複数ステップの E2E が必要な場合は公式 skill `webapp-testing` へ委譲
- `--caller=<feature-dev|lightweight-flow>`: feature-dev の Phase 5.5 / issue-workflow の軽量フローから呼ぶ口。UI に影響する変更か（`scripts/ui-impact.sh`。未コミットの変更と未追跡のファイルを見る）を先に判定し、該当しなければブラウザを開かず skipped を返す。結果は応答の最後の `UI_VERIFY_*` の 5 行で返す。出した後もターンを終えず呼び出し元の手順へ戻る（直接呼んだ回は 5 行で終えてよい）。確認（dev server の起動許可・ケース表など）は省かない。無操作の自動続行（askUserQuestionTimeout）の回答は許可・確認とみなさない（起動しない・実行しない）
- verify・tune・snap のブラウザ基盤は chrome-devtools。`browser_connect` は userConfig の値を使い、未設定ならリポジトリの `.claude/dev-workflow.json` の `browser_connect` に従う（読むには `jq` が要る）。このため、`autoConnect` をコミットしたリポジトリでは、自分で選んでいない人の ui-verify も、ログイン済みの実 Chrome につながる。避けたい人は userConfig に `default` と書く。どちらにも無いか `default` なら、起動ラッパがいつも `--isolated` を付け、起動のたびに一時プロファイルを作るので、別のセッションと取り合わない。認証が要る画面は毎回ログインを頼む（パスワードは入力しない）。Claude in Chrome は利用者が名指ししたときだけ使う。chrome-devtools を起動できなければ blocked にして理由を残す
- `browser_connect` を `userDataDir=<path>` にした回は、そのプロファイルを別のブラウザ（別セッションの MCP が開いたもの等）が掴んでいれば、`scripts/chrome-profile-lock.sh` で検知し、利用者が「止めて続行」を選んだときだけ止める。起動前の検知には、ui-verify の command の本文に置き換わった userConfig の値を渡す（SKILL.md だけを読んだ回は `.claude/dev-workflow.json` の `browser_connect` だけを読む）。`userDataDir=<path>` の path は絶対パスで書く（相対・`~` は MCP の cwd を起点に解決されるので照合できず、`LOCK=unknown` として chrome-devtools を基盤から外す）

**トリガー例**: 「動作確認」「UI チェック」「スクリーンショット」「スタイル調整」「レスポンシブ確認」「/ui-verify」

**引数**: `[verify|backend|tune|snap] [target-url-or-path] [--screenshot=need|none] [--caller=<feature-dev|lightweight-flow>]`

### diagnose

厄介なバグ・性能劣化を feedback loop 駆動の 6 Phase 規律で診断するスキル。「red-capable な検証コマンドが実行済みになるまで仮説フェーズに進まない」を進入条件として強制する。

- Phase 1: feedback loop 構築（手段 10 種・非決定バグは再現率引き上げ）
- Phase 2: 再現 + 最小化（全要素が load-bearing になるまで削る）
- Phase 3: ランク付き反証可能仮説 3〜5 個（単一仮説アンカリング防止）
- Phase 4: `[DEBUG-xxxx]` タグ付き計装（全仮説反証時は Phase 3 へループバック）
- Phase 5: 正しい seam でのみ回帰テスト → 修正
- Phase 6: 後始末 + post-mortem（failure-journal / issue-workflow へ dormant 還流）
- 原因が明白な自明バグには使わない（Phase 0 で判定）

**トリガー例**: 「バグ診断」「原因を調べて」「再現しない」「遅くなった原因」「/diagnose」

**引数**: `[症状・再現手順・対象箇所]`

### worktree-setup

git worktree ベースの並列開発環境をセットアップするスキル。worktree 名から DB 名と port を動的に導出し、メイン clone および他 worktree との衝突を防ぐ。Claude Code を複数並列で走らせる際の DB レコード競合・port 衝突の回避に使う。

- 3 状態判定（main / worktree-ready / worktree-unconfigured）で分岐
- worktree 名から DB 名・backend / frontend / db port を動的割当
- worktree 用 env ファイル（`envs/*.worktree`）を実 env と分離して書き出し
- DB 作成・マイグレーションは必ずユーザー確認を取ってから実行

**トリガー例**: 「worktree 作成」「並列開発環境セットアップ」「worktree セットアップ」「/worktree-setup」

### worktree-teardown

`worktree-setup` で作った worktree 環境を安全に破棄するスキル。DB drop / port 解放 / env クリーンアップを cleanup チェックリストで順次確認し、teardown 漏れ（DB drop 失敗・port leak）を WARNING で検知する。

- プロセス停止 / DB drop / port 解放 / env マーカー削除 / uncommitted 確認 / git worktree remove の 6 項目チェックリスト
- DB drop・プロセス kill・`--force` 削除は必ずユーザー確認を取ってから実行
- 兄弟 worktree の port は kill 対象にしない

**トリガー例**: 「worktree 破棄」「worktree 削除」「並列開発環境クリーンアップ」「/worktree-teardown」

### worktree-gc

散らばった git worktree を横断検出・分類・安全確認して一括削除する棚卸し (GC) スキル。`worktree-teardown` が 1 worktree の丁寧な破棄なのに対し、こちらは複数 worktree の GC を main clone / 任意の場所から扱う。

- `scan.sh`（副作用なし・1 行 1 JSON）→ 承認 → `reap.sh`（承認済み行のみ削除）の 2 段構成。表に出したものだけが消える（ADR-20260912142858）
- 安全ゲート（self / primary / dirty / 生存プロセス / PR open / 未マージ / ahead）を 1 つでも満たせば keep。PR が merged/closed なら ahead が正でも reap
- DB drop は marker のある行のみ（名前一致は所有権を証明しないため marker 無し行の DB には触れない）
- `--all [root]` で PC 横断（find は main repo の発見だけに使い、worktree 列挙は各 repo の git に委ねる）。root を省いた回は、userConfig の `worktree_gc_root` → 環境変数 `DEV_WORKFLOW_WORKTREE_GC_ROOT` → リポジトリの `.claude/dev-workflow.json` の `worktree_gc_root` → `$HOME` の順で決める。場所は `~/` で始めても、シンボリックリンクでもよい
- review 残骸（`.claude/worktrees/` 配下・detached）は HEAD に紐づく PR を引き、merged / closed なら reap 候補。ネストした agent dir は親の dirty に数えない
- PR 無しブランチは Issue ID を Linear で引き（`--issue-status`）、Done / Canceled なら reap 候補。Linear 未接続なら従来どおり keep

**トリガー例**: 「worktree 棚卸し」「worktree 一括削除」「worktree GC」「残骸 worktree を掃除」「/worktree-gc」

**ペインで行う（mod `/worktree-gc-pane`）**: mods が有効な端末・Desktop（Claude Code 2.1.287 以降）では、`/worktree-gc-pane [--all [root]] [--no-lsof]` でモデルを呼ばずに棚卸しできる。fetch → `scan.sh` の結果をペインに並べ、削除候補の行を選んで「dry-run で確認」→「削除する」と押す（押すことが承認）。`reap.sh` には scan の行をそのまま渡す。Linear の Issue 状態で分類を補う段（`--issue-status`）は行わないので、それが要るときはスキルを使う。ペインを描けない場所では表をテキストで返すだけで、削除はしない。実装: `hooks/worktree-gc.tsx`

**動作確認と PR の状態を信号で出す（mod）**: mods が有効な端末・Desktop では、今のブランチの動作確認と PR を、プロンプトの上に色の付いた信号で出す。code-review が有効なら、レビュー・ガイドの信号と 1 本につながる（Claude Code が帯の並べ替えに対応している版。実装: `hooks/status-row.tsx`）

| 信号 | 動作確認 | PR |
|------|---------|-----|
| 白 `○` | まだ | 無い |
| 緑 `✓` | 変更に見合う範囲を起動して確かめた | レビューできる状態で出してある・マージ済み |
| 黄 `⚠` | 確かめた範囲が足りない・後で動作に関わる変更がある・実行できなかった（blocked）・合否の記録が無い（撮っただけ、目で見たという申告だけ） | draft・push していないコミットやコミットしていない変更がある・手元のコミットと照合できない・取り消された CI がある |
| 赤 `✗` | 失敗 | CI が失敗 |

- 説明（環境・port・PR の番号など）は、Desktop では信号にカーソルを乗せたときにすぐ横に出る。ターミナルなどでは「説明」ボタンで下に並べる
- 自動テストの結果は出さない（PR の CI で分かり、起動して確かめたことにはならない）
- 要る範囲は、既定ブランチから分かれた後の変更（未コミットと未追跡を含む）で決まる（`scripts/verify-scope.sh`）。画面に関わる変更があれば、画面から DB まで通して緑、バックエンドと DB だけなら黄。画面に関わらない変更なら、どちらでも緑。Next.js の共通のコードのように、画面とサーバーのどちらで動くか決められない変更は、バックエンドと DB だけなら黄。文書・テスト・開発の設定だけの変更では、信号を出さない。起動するものが見つからない repo（compose のファイル・起動の script を持つ `package.json` などが無い）でも、記録も今のブランチの印も無ければ出さない。remote の無い repo の既定ブランチのように比較先を引けない回は、要る範囲を判定できないので、バックエンドと DB だけの確認は黄になる
- どこまで起動したかを書いていない古い記録は、黄で「どこまで起動したかの記録が無い」と出す
- 記録は ui-verify の verify と backend が書く `.claude/verification/<branch>.md`（合否・範囲・確かめた内容・head・環境）と、UI ファイルの変更で立つ `.claude/.ui-verify-pending`。書き手と同じ cwd の `.claude/` を先に見て、今のブランチのものが無ければ git の toplevel を見る
- 後の変更は、確かめたときの内容（記録の `tree`）と今の内容を比べて見る。画面以外の変更も拾い、コミットしただけ・元に戻した・文書だけの変更では黄にしない（10 MB を超える未追跡のファイルは比べない）。`tree` の無い記録と、比べられない回は、印と head から見る（画面の変更だけを拾い、コミットが進んだだけなら色を変えずに「後でコミットがある」と添える）。失敗の記録は、後で変更があっても赤のままにする
- 記録も印も無いだけでは帯を出さない。PR やレビューの信号があるときに「まだ」で並ぶ
- PR は `gh pr list` で読む。既定ブランチ、remote の無い repo、`gh pr checkout` で取り出したほかの人の PR のブランチでは、PR の信号を出さない。push した跡の無いブランチでは GitHub に聞かずに「まだ無い」と出す（gh の無い環境でも出る）。gh の答えを読めない回は、前に読めた PR があればその信号を残し、無ければ出さない
- PR の信号は未追跡のファイルを変更に数えない（プラグインが `.claude/` に状態のファイルを書くため）
- 印は作業ツリーに 1 つなので、どのブランチのものかを持つ。別のブランチの印と、ブランチの無い古い形の印は「未」と扱い、UI の変更をコミットする前の通知も止めない。今のブランチの記録がある回の帯は記録を出す。別のブランチの印は、記録の内容と比べられない回だけ見て、未コミットの UI の変更があれば「後で画面の変更がある」とする
- 読み直すのはセッションの開始と、main のターンの終わり。描くときに git や gh は呼ばない。「隠す」で消え、ブランチ・記録・印・後で変更があるか・範囲が足りているかのどれかが変わるか、PR の番号・状態（開いている・マージ済み）・CI が失敗しているかが変わるとまた出る。実装: `hooks/verify-band.tsx`

## chrome-devtools MCP の同梱

ui-verify が使う chrome-devtools MCP は `.mcp.json` で同梱配布される。プラグインインストールで自動的に MCP サーバーが有効化され、起動時のツールロード往復を抑えるため `alwaysLoad: true` を設定している。

## Event Bus 連携

git commit が成功すると、PostToolUse hook（`on-commit.sh`）が `commit:created` イベントを Event Bus（`.claude/events.jsonl`）に publish する。payload は `{"sha":"<short>","type":"<conventional commit type>","files":<count>}`。`--amend` / `--dry-run` 系は除外する。commit は hook の入力の `cwd`（Claude が commit した作業ツリー。worktree のセッションでは worktree）で確かめ、`CLAUDE_PROJECT_DIR` と別の repo の commit は発行しない。`git -C <dir> commit` では、`<dir>` の作業ツリーを見る（変数などで `<dir>` を読み取れない回と、相対の `<dir>` を渡したコマンドに `cd` もある回は `cwd` を見る）。commit が複数あれば、新しい commit ができている最初の作業ツリーのものを 1 件だけ発行する。

## コミットの経路の確認

git-commit-helper（または `/commit`）を通らずに `git commit` しようとすると、PreToolUse hook（`commit-route-check.sh`）が skill を通すよう知らせる（止めない）。利用者の直近 2 つの発言より後に skill を起動していれば知らせない。判定は transcript で行い、判定できない回は知らせない。

## PR 作成の経路と draft / ready の確認

PreToolUse hook（`pr-create-check.sh`）が `gh pr create` と `gh pr ready` を見る。

- pr-creator（または `/pr`）を通らずに `gh pr create` を実行しようとすると、skill を通すよう知らせる（止めない）。起動の後にまだ PR を作っていなければ、間に何度発言があっても通ったとみなす（pr-creator を途中でやめた後も同じ）。起動が見つからないまま会話の要約（compaction）に当たった回は、起動が要約に含まれているかもしれないので知らせない。それ以外の判定はコミットの経路と同じ
- `pr_draft_default` が `false` の所を除き、`--draft` の無い `gh pr create` と、`gh pr ready`（`--undo` を除く）を 1 回止める。利用者が ready を指示したかを Claude に確かめさせる。止めたのがマシンの設定か既定（設定なし）なら、PR の作成では、リポジトリの規約が ready を指定しているときも、そのまま作れる。設定が無い回は、規約に指定が無く、利用者の `~/.claude/CLAUDE.md` が ready を指定しているときも同じ。確かめた後に同じコマンドを実行すれば通る。別のセッション・作業ツリー・ブランチ・PR（`gh pr ready` の引数、`gh pr create` の `--head`）では改めて止める。対象を見分けられない形（`gh pr ready` の引数や `--head` の値をクォートや変数で書いた形と、`-R`・`xargs`・`cd`・`env -C`・`git switch` などを含むコマンド）は、コマンドを書き換えるたびに止める。止めるのは 1 回なので、利用者が ready を断った後に同じ対象をもう一度実行すると通る

設定は、リポジトリの `.claude/dev-workflow.json` か、そのマシンのすべてのリポジトリに効く `~/.config/yuuki1036-claude-plugins/defaults.json` に書く。両方にあればリポジトリの値に従う（[リポジトリ直下の README](../README.md#マシンごとの既定値)）。pr-creator もこの設定に従う。設定が無ければ、利用者の `~/.claude/CLAUDE.md` の指定に従い、それも無ければ draft で作る。いつも ready で作るなら `false` を書く（hook も止めなくなる）。draft の PR を作れないリポジトリにも `false` を書く。設定を読むのに `jq` が要る。無ければ、読めない設定として扱う。worktree のファイルに `pr_draft_default` が無ければ、メインのチェックアウト、マシンの設定の順に読む。

```json
{ "pr_draft_default": false }
```

`pr_draft_default` を書いてあるのに読めない回（JSON の誤り・真偽値でない値・読み取り権限が無い）は、設定なしとみなさない。pr-creator は種別を利用者に聞き、hook は 1 回止める。止めた理由には、従ったか読めなかったファイルのパスが出る。

hook の判定には `jq` が要る（無ければ止めない）。`cd` で別のリポジトリへ移ってから作る形や `-R` で別のリポジトリを指す形でも、Claude の作業ディレクトリのリポジトリの設定で判断する。止めた理由には、対象のリポジトリの設定を見ていないことを書く。そこの規約が draft を指定しておらず、設定が `false` か、設定が無く利用者の `~/.claude/CLAUDE.md` が ready を指定しているなら、もう一度実行してよいことも書く。GitHub MCP で作る PR は見ない。

## PR 本文の確認を省く設定

pr-creator は、PR を作る前に title と本文を示して承認を取る。リポジトリごとに、条件を満たす回だけこの確認を省ける（GitHub issue #824）。`~/.config/dev-workflow/pr-approval.json` に、GitHub.com のリポジトリを `owner/name` で並べる:

```json
{ "skip_approval_repos": ["your-name/your-repo"] }
```

**auto-merge を使うリポジトリで有効にすると、ready で作る回は、CI が通れば、人が PR を見ないまま main に入る。** 確認を省いてもそうなってよいリポジトリだけを書く。draft で作る回は、ready にするまで入らない。

次をすべて満たす回だけ省き、1 つでも外れたらこれまでどおり聞く。

- 撮るはずだった画面や、作るはずだった図が欠けておらず（`gh` が古い・権限が無い・guardrail-protect が添付を止める・機密の画面なので外した、などで添付できない回も、欠けたものに数える）、適用できなかった必須の手順も無い。ただし、説明図を付けられない理由が、private と確定しないリポジトリ（公開・internal など）への添付を guardrail-protect が止めることなら、その図は欠けたものに数えない（画面と、付けるよう頼んだ図は数える）
- 添付する画像と図が無い
- title と本文の機械検証（ローカルパスと、title に付いた Issue ID の接頭辞の検出）を通っている。title に Issue ID かパスらしい語、本文にパスらしい語が残り、機械で決められない回は聞く。添付か PR 作成の失敗から本文を作り直した回は、通っていても聞く
- 決まりどうしの食い違いが残っていない。Claude Code のセッションに AI 署名の行を付ける指示が入っていると、pr-creator の「付けない」と食い違うので毎回聞く。聞かれたくなければ、付けるかどうかを自分の CLAUDE.md（`~/.claude/CLAUDE.md`）に書いておく
- リポジトリの skill から取り込んだ手順（ラベル付与・通知など）が無い

省いた回は、作成の前に title と本文を会話に出さない。作成後に、URL と title・何を変えた PR かの要点（3 行まで）・base と種別・設定により確認を省いたことを伝える。本文は PR のページで読める。説明図を付けられなかった回は、そのことと理由も作成後に 1 行で伝える。hook が push か PR の作成を止めた回（guardrail-protect の public-leak-guard など）は、title と本文の全文を出して聞く。code-review の hook が push を止めた回は、見直しが失敗して未検査の修正が残ったときだけ聞く。`pr_draft_default` の hook が止めた回は聞かず、会話で ready の指示が無ければ draft で作って、そのことを伝える。ただし、止めたのがマシンの設定か既定（設定なし）で、リポジトリの規約が ready を指定していれば、ready のまま作る。設定も規約の指定も無く、利用者の `~/.claude/CLAUDE.md` が ready を指定しているときも同じ。hook が見ていない別のリポジトリに作る回で、そこの規約が draft を指定しておらず、設定が `false` か、設定が無く利用者の `~/.claude/CLAUDE.md` が ready を指定しているときも同じ。

省くのは本文の確認だけで、説明図を付けるかの質問は残る（出さないなら `--no-diagrams`）。会話で本文を見たいと頼んだ回は、設定より優先して聞く。

- 設定が無い・載っていないリポジトリでは、これまでどおり聞く。書いてあるのに読めない回（JSON の誤り、`owner/name` の配列でない、`gh` でリポジトリを決められない）は、そのことを伝えて聞く
- 作業中のリポジトリの中に置いたファイルは読まない。設定の場所は環境変数（`HOME` を含む）でも変わらない（どちらも、リポジトリの側から確認を外せてしまうため）。`GH_REPO` を設定した回は、作成先を決められないので聞く
- fork から upstream へ出す PR では、`gh repo view` が示すリポジトリ（ふつうは upstream）の名前で判断する

## commit・push・PR 作成の hook が起動する書き方

`git commit` のほか、`git -C <dir> commit`・`git -c <設定> commit`・`/usr/bin/git commit` でも起動する。push も同じで、`gh pr create` / `gh pr ready` は `/opt/homebrew/bin/gh` のようなフルパスでも起動する（Claude Code 2.1.355 で確認）。

既知の限界（GitHub issue #791）:

- `bash -c "git commit"`・`eval "git push"`・`bash <<EOF` のように、文字列や heredoc でシェルに渡した形では知らせない。一覧に無いコマンドを前に置いた形（`op run -- git commit`）と、変数や alias に入れた git（`$G commit`）でも知らせない
- `git -C "/a b" commit` のように、空白や括弧を含むパスは読み取れない。`on-commit.sh` は `cwd` の作業ツリーを見るので、`<dir>` の commit は発行しない
- 動作確認を促す hook（`ui-verify-gate.sh`）は、commit する作業ツリーによらず、hook が動いたディレクトリの印を見る（印もここに付く）。`git -C` で別の repo に commit する回（hook が動いたディレクトリの配下にある repo を除く）と、`git -C "$DIR" commit` や `--git-dir` 付きのように commit 先を決められない回は、別の repo の印をもとに知らせないよう、何も出さない。`cd <別の repo> && git commit` は `cd` を追わないので、元の repo の印で知らせることがある

## 使い方

- コミット作成: 「コミットして」「変更をコミット」と伝える
- PR 作成: 「PR 作って」「プルリクエスト作成」と伝える
- UI 動作確認: 「動作確認」「スクリーンショット」と伝える
- 並列開発環境: 「worktree 作成」「worktree 破棄」と伝える

## Linear MCP 連携（オプション）

pr-creator スキルは Linear MCP と連携して、ブランチ名から Linear Issue の情報を自動取得できる。この連携は**オプション**であり、未設定でもブランチ名とコミット履歴から PR 情報を生成する。

## PostToolUse 自動 lint チェーン（opt-in）

`.claude/dev-workflow.json` の `lint.enabled=true` 時のみ、Edit / Write / MultiEdit で `fmt-fix → lint-fix → check` の 3 段を実行する。fix 段は黙って直し、check 段で残った違反だけを Claude に返す。未設定時は完全に dormant。設定スキーマは `references/lint-config.md` を参照。

## TDD Phase Gate（opt-in）

実装ファイル編集時に対応テストが存在するかチェックし、Red phase 逸脱を PreToolUse hook で警告する（ブロックはしない）。

**有効化:**
```bash
mkdir -p .claude && touch .claude/.tdd-phase-gate-enabled
```

**無効化:**
```bash
rm .claude/.tdd-phase-gate-enabled
```

**検知ロジック:**
- 実装ファイル（`*.ts/tsx/js/jsx/py/go/rb/vue/svelte` 等）の Edit / Write / MultiEdit 時に発動
- 同階層または `__tests__/` / `tests/` 配下に対応するテストファイル（`*.test.*` / `*.spec.*` / `test_*` / `*_test.*`）が無ければ警告
- テストファイル自身・設定ファイル（`*.config.*`）・型定義（`*.d.ts`）・Storybook（`*.stories.*`）・新規 Write は対象外
- false positive は許容（ブロックせず reminder のみ）

## 環境変数

| 変数 | 説明 |
|------|------|
| `CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS` | Claude 組み込みの git commit/PR 指示を無効化。dev-workflow の独自指示との競合を防止する |

## Linear MCP 連携の設定

Linear MCP を有効にするには、`.mcp.json` または Claude Code の設定に以下を追加する：

```json
{
  "mcpServers": {
    "linear": {
      "command": "npx",
      "args": ["-y", "@anthropic/linear-mcp-server"],
      "env": {
        "LINEAR_API_KEY": "<your-linear-api-key>"
      }
    }
  }
}
```

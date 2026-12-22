# harness-keeper

Claude Code 自体の設定管理・改善を支援するプラグイン。コードベース分析によるセットアップ推奨、CLAUDE.md の品質監査・改善、CC アップデート追従、新コンポーネント追加前の判断、eval 回帰テスト、セッション学習の反映を行う。

## コマンド

### catch-up

Claude Code の最新アップデートからプラグイン開発に関連する新機能を抽出し、開発中の全プラグインへの改善を提案・適用する。`cc-catch-up` スキルとペアで、引数でバージョン範囲を指定できる（例: `/catch-up 2.1.80-2.1.86`。省略時は前回キャッチアップ以降の差分が対象）。`--unattended` を付けると、AskUserQuestion を出さずにレポートを出して終える（下の「CC の版の見張り」）。

**トリガー例**: `/catch-up`、「キャッチアップ」「CC更新確認」「新機能を取り込む」

### revise-claude-md

セッション中の学習内容を CLAUDE.md に反映するスラッシュコマンド。セッションで発見したコマンド、コードスタイル、テスト手法、設定の注意点などを簡潔にまとめ、ユーザーの承認を得て CLAUDE.md を更新する。

**トリガー例**: `/revise-claude-md`

## スキル

### cc-catch-up

Claude Code の最新アップデートをキャッチアップし、既存プラグインへの改善を提案・適用する。`references/plugin-features.md`（プラグイン関連機能カタログ）と `references/improvement-patterns.md`（機能 → 改善のデシジョンツリー）を参照し、`${CLAUDE_PROJECT_DIR:-$HOME}/.claude/harness-keeper/cc-catch-up-state.json` で前回キャッチアップ状態を追跡する（プラグイン本体には置かず、marketplace 更新で消えない場所に保存。置き場所の dir には中身が `*` の `.gitignore` を置き、作業 repo の追跡から外す）。`catch-up` コマンドとペア。

**トリガー例**: 「キャッチアップ」「CC更新確認」「プラグイン改善」「新機能適用」「リリースノート確認」

#### CC の版の見張り（無人モードと予定タスク）

`/catch-up --unattended` は、CC の版が前回の報告から上がった日だけ差分キャッチアップを回し、レポートをファイルに残して終える。プラグインがデスクトップアプリのツールを呼んでいれば、その比較は毎日回す。

- 版の比較: `skills/cc-catch-up/scripts/cc-version-watch.py check` が、`claude --version` を、無人で最後にレポートした版（`cc-catch-up-unattended.json`）と `lastCatchUpVersion` の新しい方と比べる（手動で当てた範囲は無人でまた報告しない）。上がっていなければ（同じ版か、版を戻した回）版の比較は 1 行で終わる。初回は基準を記録するだけ
- レポート: state file と同じ dir の `reports/<日付>-<版>.md` に保存し、セッションにも出す
- 本体の state file は進めない。改善を当てるかは、レポートを読んで決める（手動の `/catch-up` は `lastCatchUpVersion` からの差分を見る）
- 作業 repo のスキル・コマンド・agent・references の md か、引数を組み立てるスクリプトが組み込みの `/code-review` を呼んでいれば、レポートに「組み込みの /code-review」の節が付く（CHANGELOG の該当項目・モデルの世代が変わったか・確かめる点）
- プラグインが Claude Code の機能を名前で呼んでいれば（`SendMessage`・`claude plugin list`・`CLAUDE_CONFIG_DIR` など）、レポートに「名前で頼る機能」の節が付く。CHANGELOG の項目ごとに、頼っているプラグインと確かめる点を並べる。「CC 2.1.10+」のように版を書いて挙動を前提にした記述も、同じ節で照らす
- プラグインがデスクトップアプリのツール（`mcp__ccd_*`）を呼んでいれば、CC の版が同じ日も、引数の定義を前回の記録（`cc-catch-up-app-tools.json`）と比べる。必須の引数の増減・引数の消滅・2 日以上見えたことのあるツールが日付の違う 3 回続けて見えないことを、`reports/<日付>-app-tools.md` に書く。無人の回と手動の回では見えるツールが違うので、記録は別に持つ（repo ごとにも分ける）。無人の回で一度も見えないツールは、手動の `/catch-up` でだけ比べる。`mcp__ccd_` で始まらないアプリのツールは見ない

Claude Code デスクトップアプリの予定タスクに置くときの設定:

- プロンプト: `/harness-keeper:catch-up --unattended`（スラッシュコマンドを受けない環境なら「harness-keeper の catch-up を --unattended で回して」）
- 頻度: 1 日 1 回
- フォルダ: プラグインの repo（Phase 3 が走査する）
- モデル: ふだん self-review を回すセッションと同じもの（「モデルの世代」の行は、このタスクのモデルから今の世代を決める。違うモデルにすると、世代の変化を知らせられない）
- 最初に置いた日に、レポートか 1 行の出力の `CC <版>` がセッションの CC の版と同じかを確かめる（版は PATH の `claude --version` から取る。デスクトップアプリだけのマシンでは CLI が PATH に無く、毎日「判定できない」の 1 行で終わる）
- 権限: WebSearch・WebFetch・Bash（CHANGELOG を取る `gh api` を含む）・ToolSearch・Write が確認なしで通るようにする（確認を求めると、応答する人がいないので止まる）。レポートは `.claude/harness-keeper/reports/` に書くので、`.claude/` の下への Write が確認を求めない設定かも確かめる

予定タスクは持続する設定なので、置くかどうかと置くマシンは利用者が決める。CHANGELOG はどのマシンでも同じなので、1 台に置けば足りる。アプリのツールの比較だけは、置いたマシンのアプリしか見ない。ふだんのモデルを替えたら、このタスクのモデルも替える。

### claude-code-setup

コードベースを分析し、ユーザーレイヤー（`~/.claude/`）の既存設定を考慮した上で Claude Code オートメーション（Hooks, Skills, MCP Servers, Subagents, Plugins）を推奨する。読み取り専用で、分析と推奨のみ行う。新規スキル提案より公式同等品の利用を優先する判定フローを含む。

**トリガー例**: 「セットアップ推奨」「オートメーション推奨」「どんなhookを使うべき?」「recommend automations」

### claude-md-improver

リポジトリ内の CLAUDE.md ファイルを検出し、品質基準に基づいて評価・改善する。品質レポートを出力した後、ユーザーの承認を得て改善を適用する。運用パターン 6 セクション診断（ガードレール骨抜き禁止 / 三段防御 / 階層 AGENTS.md / `@AGENTS.md` 1 行参照運用 / 優先度規約 / 静的検査優先）や Diátaxis 補助観点を含む。

**トリガー例**: 「CLAUDE.md監査」「CLAUDE.md改善」「CLAUDE.mdの品質確認」「audit CLAUDE.md」

### component-addition-advisor

プラグインに新 skill / agent / hook / command を追加する前の「退路確保」判断をガイドする。既存拡張で解けないかを最初に検証し、ブロッカーが出た場合のみ新規追加する。`_requirements` にフォールバック手順を書く規約を案内する。

**トリガー例**: 「新しいskill追加」「skill追加判断」「退路確保」「追加前チェック」「skill 分割すべき?」

### eval-runner

`evals/` 配下の YAML ケースを実行し、トリガーフレーズ → 期待スキル起動の回帰テストを pass^k 基準で検証する。トリガーフレーズや description を変更した後のスキル選択デグレ検出に使う。

**トリガー例**: 「eval実行」「スキル回帰テスト」「トリガーフレーズ検証」（引数: `[--plugin NAME] [--case ID] [--k N] [--dry-run]`）

## 使い方

1. プラグインをインストールする
2. スキルは会話中に自動的にトリガーされるか、スラッシュコマンドで呼び出せる
3. `/catch-up` で CC アップデートを追従し、`/revise-claude-md` でセッションの学習内容を CLAUDE.md に反映できる

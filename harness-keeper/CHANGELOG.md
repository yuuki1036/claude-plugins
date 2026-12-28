# Changelog

形式は [Keep a Changelog](https://keepachangelog.com/ja/1.0.0/) に基づく。

## [3.0.0] - 2026-12-28

### Removed

- `claude-code-setup` を削除した（破壊的変更）。使われていなかったため。代わりの skill は用意していない（GitHub issue #800）

### Changed

- `eval-runner` を、`/harness-keeper:eval-runner` と入力したときだけ起動するようにした。`disable-model-invocation: true` を付け、スキルの一覧から外した。`cc-catch-up` と `component-addition-advisor` は、自分で起動する代わりに利用者へこのコマンドを案内する（GitHub issue #800）
- `cc-catch-up` をスキルの一覧から外し、トリガーを `/catch-up` の command の説明に移した。自然文での起動はこれまでどおり効く（GitHub issue #800）

## [2.2.3] - 2026-12-25

### Changed

- `/catch-up` の effort を `high` に固定した。command の frontmatter に `effort: high` を書いたので、`/catch-up` で呼んだ回にも効く。既定モードと提案の範囲を実行時の effort で分けるのをやめ、差分キャッチアップと Medium 優先度までの提案にそろえた。モデルの世代が変わった回と、前回の剪定から 90 日以上たった回は、剪定も含むモードを既定にする（GitHub issue #631）
- `claude-md-improver` から、監査の深さを effort で変える分岐を削除した。effort は frontmatter の `high` に固定されていて、ほかの段の分岐には入らなかった（GitHub issue #631）

### Fixed

- `component-addition-advisor` と `eval-runner` を呼んだ後、呼び出し元の手順まで effort が `medium` に変わる問題を修正した。frontmatter の `effort` を外した（GitHub issue #631）
- `cc-catch-up` が、`effort` を書いていない skill すべてに追加を勧めていた。未設定を正常とし、別の手順の途中から呼ばれる skill に `effort` があれば外すことを検討する判定に直した。`effort` と `${CLAUDE_EFFORT}` の説明も実際の動きに合わせた（GitHub issue #631）

## [2.2.2] - 2026-12-24

### Changed

- 夜間の変異テストで残っていた、壊しても結果が変わらない箇所に理由つきの印を置いた（GitHub issue #687）。挙動は変わらない

## [2.2.1] - 2026-12-24

### Changed

- eval-runner が、回す前に `evals/runner.py --estimate` で回数・USD 相当・所要時間の概算を出し、プラン枠の消費か実際の請求かを伝えるようにした。API の請求になりうる回と、概算の上限が 35 USD 相当を超える回は、回すかを確かめる（GitHub issue #730）
- eval-runner の所要時間の目安を、手書きの値から `--estimate` の出力に替えた

## [2.2.0] - 2026-12-22

### Added

- cc-catch-up のレポートに「名前で頼る機能」の節を足した。プラグインが名前で呼ぶ Claude Code の機能（`ListAgents`・`claude plugin list`・`CLAUDE_CONFIG_DIR` など）に CHANGELOG の項目が触れていれば、頼っているプラグインと確かめる点を並べる。版を書いて挙動を前提にした記述も照らす（GitHub issue #740）
- cc-catch-up が、プラグインの呼ぶデスクトップアプリのツール（`mcp__ccd_*`）の引数を前回の記録と比べるようにした。無人モードでは CC の版が同じ日も比べる。必須の引数の増減と引数の消滅は、見つけた回に知らせる。2 日以上見えたことのあるツールが見えなくなったら、日付の違う 3 回続いたときに 1 度だけ知らせる（GitHub issue #740）

### Changed

- cc-catch-up が CHANGELOG を取る順を変えた。先に `gh api` で生の本文を取り、取れなければ従来どおり WebSearch と WebFetch を使う
- 無人モードと手動の回が記録する版を、今の版から、CHANGELOG を読み終えたとみなせる版に変えた（無人モードの初回を除く）。今の版の項目が CHANGELOG に後から載っても、次の回で読める

## [2.1.4] - 2026-12-22

### Changed

- cc-catch-up のレポートの「組み込みの /code-review」の節に「モデルの世代」の行を足した。CHANGELOG に該当する項目が無くても、モデルの世代が変わった回は、見落としの回帰を「確かめる点」に挙げる（GitHub issue #749）
- cc-catch-up が今のモデルを、環境変数や `claude config` ではなく、セッションのシステムプロンプトのモデル ID から取るようにした。`lastCatchUpModel` には小数点の後ろに当たる番号まで書く（例: `claude-opus-5-6`）

## [2.1.3] - 2026-12-22

### Changed

- cc-catch-up の effort の案内で、`medium` から比べる対象を Opus 5.6 だけから 5.5 以降に広げた。5.5 も既定が `medium` のため。`pruning-heuristics.md` の `effort: max` の 2 行にも同じ注記を付けた（GitHub issue #749）

### Fixed

- `three-tier-defense.md` の guardrail-protect の例に、ガード自身の設定は `protected_basenames` に書かなくても止まることを足した。`official-skills.md` の code-review の行は、context7 での裏付けが reviewer 共通の任意の手順だと分かる書き方に直した（GitHub issue #719）

## [2.1.2] - 2026-12-22

### Changed

- cc-catch-up の references を Claude Opus 5.6 に合わせた（GitHub issue #749）。`pruning-heuristics.md` の「簡潔にさせる指示が有効に戻った」に、Opus 5.6 は 5.5 より簡潔に書くことを足した。`improvement-patterns.md` の effort の判定基準に、同じ段でも思考の量は世代で変わることと、5.6 で新しく段を決めるときは `medium` から比べることを足した

### Fixed

- claude-md-improver と claude-code-setup の references が、code-review から消えた specialist と focus のテンプレートを例に挙げていた（GitHub issue #719）。`meta-rules.md` と `three-tier-defense.md` の例は、guardrail-protect の hook と code-review の self-review に差し替えた。`official-skills.md` の code-review の行は、今も使っている context7（MCP）だけにした。同じ表の feature-dev の code-architect の行は、agent が context7 を呼べないので消した。`meta-rules.md` の「BLOCKER として検出できる」も、今の code-review に合わせて「規約違反として指摘できる」に改めた

## [2.1.1] - 2026-12-20

### Fixed

- cc-catch-up・component-addition-advisor の SKILL.md と claude-md-improver の references が、このプラグインの開発 repo にしか無い CLAUDE.md の節と `docs/` の文書を出典として名前で引いていた。別の repo では引いた先が無いので、出典の名前を消し、cc-catch-up と component-addition-advisor には要る中身を短く書き足した（claude-md-improver は出典の行を消しただけ）。同じ repo にしか無い `/quality-check` と `validate_plugin_quality.py` を案内していた箇所（cc-catch-up・component-addition-advisor・eval-runner）も、`claude plugin validate` などの配布先にある手段に改めた（GitHub issue #726）。

## [2.1.0] - 2026-12-18

### Added

- **cc-catch-up に無人モード（`--unattended`）を足した**（GitHub issue #706）。予定タスクから 1 日 1 回呼ぶ想定で、AskUserQuestion を出さずにレポートを出して終える。CC の版が前回の報告から上がった日だけ差分キャッチアップを回し、レポートを state file と同じ dir の `reports/` に保存する。比べる基準は、無人で報告した版と `lastCatchUpVersion` の新しい方にした（手動で当てた範囲を無人でまた報告しない）。版を戻した日は回さない。本体の state file（`lastCatchUpVersion`）は進めず、無人で報告した版を別ファイル `cc-catch-up-unattended.json` に書く（記録済みより古い版では書かない）。版の比較・記録は新しいスクリプト `cc-version-watch.py`（`check` / `record`）が受け持つ。予定タスクのプロンプトと設定は README に書いた
- **cc-catch-up のレポートに「組み込みの /code-review」の節を足した**（#706）。作業 repo のスキル・コマンド・agent・references の md か、引数を組み立てるスクリプトが、組み込みの `/code-review` に固有のフラグを書いていれば（`cc-version-watch.py builtin-callers`。未追跡のファイルも見る）、対象の範囲の CHANGELOG から該当する項目を拾い、確かめる点（`references/builtin-code-review-checks.md`）と並べる。呼び出し元が無ければ節を出さない

## [2.0.5] - 2026-11-29

### Fixed

- **cc-catch-up の hook の推奨を公式 docs に合わせた**（GitHub issue #543）。「PostCompact で再注入」を、SessionStart を compaction の後にも走らせる（matcher を空にするか、matcher `compact` の entry を足す）推奨に直した。PostCompact の plain な stdout は context に入らない。`once: true` は docs ではスキルの frontmatter の hook でだけ効く。そこで、依存チェックを 1 回に絞る推奨（P-2）を matcher `startup` に変え、[適用推奨] から [検討] に下げた。優先度表の High の例からも外して Medium に移し、pruning-heuristics の置き換え先からも `once` を外した

## [2.0.4] - 2026-11-28

### Fixed

- **cc-catch-up の state file が作業 repo で未追跡のファイルとして残っていた**（GitHub issue #540）。SKILL.md は state file を
  commit しないと書くが、置き場所の `.claude/harness-keeper/` を ignore する手順が無く、`.claude/` を追跡する repo ではキャッチアップの
  たびに未追跡として残っていた。Phase 0 で dir を用意する `scripts/init-state-dir.sh` を足し、中身が `*` の `.gitignore` を dir に
  置くようにした。repo の `.gitignore` は書き換えない。`$HOME/.claude` を git で同期している環境でも効く。既に commit した state
  file は `.gitignore` では追跡から外れないので、スクリプトが新旧のパスの追跡を確かめて `tracked=` で報告し、`git rm --cached` で
  外すよう案内する
- **SKILL.md の Reference Files で、`plugin-features.md` と `improvement-patterns.md` の 2 項目が 1 行につながっていた**のを分けた

### Changed

- **機能カタログ（`references/plugin-features.md`）の更新は harness-keeper の版上げで行う、と注記を書き直した**。注記は
  「Phase 7 でこのカタログにも追記する」としていたが、Phase 7 にその手順は無かった。インストール先のカタログに書いても
  プラグインの更新で消えるので、キャッチアップの実行中には追記しない。Phase 2 にも、新規の機能はレポートに出すだけだと書いた

## [2.0.3] - 2026-11-21

### Changed

- **cc-catch-up の機能カタログ（`references/plugin-features.md`）を CC 2.1.328 まで更新した**（GitHub issue #488）。
  カバー範囲が 2.1.163 のままだった。足したのは issue で挙げた項目で、どれも CC の CHANGELOG の版の節で照合した: hook の
  `onFailure: "block"`・`PreModelSwitch` / `PostModelSwitch`・`DirectoryAdded`・SessionStart の `source: "fork"`、agent の
  `omitClaudeMd`・`autoCompactWindow`・`experimental.cacheTtl`・spawn ごとの `effort`・別モデルの sub が session の effort を
  継がない変更、環境変数 `CLAUDE_CODE_SUBAGENT_EFFORT`・`CLAUDE_CODE_SUBAGENT_MODEL_FORCE` と、
  `CLAUDE_CODE_SUBAGENT_MODEL` が既定値の扱いになった変更、manifest の `engines["claude-code"]`、CLI の
  `plugin validate --json`・`plugin eval`・複数プラグインのフォルダを指す `--plugin-dir`・`/doctor prompt-audit`
- **Gap 分析（Phase 4）が、作業 repo で前に見送った機能を照合するようにした**。state file の `skippedFeatures` か作業 repo の
  ADR などに見送りの記録があれば、見直す条件が満たされたかだけを判定する。Phase 7 には、見送りの理由と条件を作業 repo の記録に
  残し、プラグイン同梱の `references/` には書かないことを足した（配布物に書くと、他の repo の提案まで抑えてしまう）
- **剪定（Phase P）の判定フローに、`/doctor prompt-audit` を下調べの入力に使う案を書いた**。headless で動くかは未確認

## [2.0.2] - 2026-10-31

### Changed

- **cc-catch-up の agent 起動から `run_in_background: false` の指示を外し、全 agent の結果が届くまで次の Phase へ進まないと
  書いた**（GitHub issue #347）。CC 2.1.302 から Agent は常に background で走り、指定は効かない

## [2.0.1] - 2026-10-19

### Fixed

- **`/catch-up` の本文に、対の SKILL.md（cc-catch-up）を Read する 1 行を置いた**。command 名と skill 名が違うので、
  command を呼ぶと command 本文だけが返り、SKILL.md には届かない（GitHub issue #219 と同じ型）。「省略時は前回以降の差分」と
  SKILL.md の Phase 0（モードを選ばせ、既定は effort で変わる）と食い違っていた説明を、引数で範囲を渡したときだけモードを
  「特定バージョン範囲」で確定する形に直した。`/revise-claude-md` は対の claude-md-improver と別の手順（セッションの学びの
  反映 / 全 CLAUDE.md の監査）なので変えていない

## [2.0.0] - 2026-10-08

### Changed

- **プラグイン名を `claude-meta` から `harness-keeper` に改名した**（破壊的変更）。Claude Code 2.1.292 の
  `claude plugin validate` が、`claude-` で始まるプラグイン名を Anthropic のものに見える予約名として error にする
  ようになった（インストールと読み込みは 2.1.292 時点では通る）。スキルの呼び名は `harness-keeper:<skill>` になる
  （例: `harness-keeper:component-addition-advisor` / `harness-keeper:eval-runner`）。インストール済みの環境は
  `claude plugin uninstall claude-meta@yuuki1036-claude-plugins` のあと
  `claude plugin install harness-keeper@yuuki1036-claude-plugins` で入れ替える（マーケットプレイスから旧名は消した）
- cc-catch-up の state file の置き場所を `.claude/claude-meta/` から `.claude/harness-keeper/` に移した。新しい
  置き場所に無く旧い置き場所にあれば、Phase 0 で新しい置き場所へ移してから読む
- 以下の履歴は claude-meta 時代のもの

## [1.13.8] - 2026-09-25

### Changed

- **claude-md-improver に「挙動を変えない行」と「キャッシュを崩す書き方」の判定を足した**（Common Issues 9・10 と
  チェックリスト）。三段防御の CLAUDE.md 層（hook / skill が強制する規約の Why 行）、事故由来の Gotchas、実例・理由の行は
  削除対象にしない（三段防御を保つ方針。ユーザー判断）
- **component-addition-advisor の Red Flags に、description の常駐コストを足した**。分けてよいのは独立したトリガー語で
  発火させるときか、他の skill から Skill tool で呼ぶときだけ
- **claude-code-setup の Phase 1 で guardrail の有無と配線されていない検査を見るようにした**。guardrail が無いこと自体を
  所見として最初に挙げ、lint / test のスクリプトが pre-commit にも CI にも呼ばれていなければ新しい検査より先に配線を勧める
- **revise-claude-md に置き場所の振り分けを足した**（Step 3）: 機械的に判定できるものは lint / hook へ、特定の作業だけの
  知識は skill / docs へ置いてポインタだけ残し、毎回効く規約だけを CLAUDE.md に書く
  （翻案元: mattpocock/skills の writing-for-agents / retro）

## [1.13.7] - 2026-09-20

### Added

- **`claude plugin eval` のケース `evals/advisor-extend-existing/` を追加**。commit skill を 1 つ持つ
  fixture プラグインに対する「blame-check を新 skill で足したい」相談を component-addition-advisor に
  判断させ、既存拡張を第一推奨にするか・fixture の実物（allowed-tools / phase 名）を根拠にするか・
  ブロッカー条件を具体的に言うか・存在しないコンポーネントを捏造しないかを grader 4 本で見る。
  実行は `bash .claude-plugin/scripts/plugin-eval.sh claude-meta`

## [1.13.6] - 2026-09-12

### Fixed

- **component-addition-advisor の `_requirements` 記述例を実スキーマに合わせた**（GitHub issue #225）。
  従来はフォールバック/ブロッカーを `_requirements` へ object map 形式（`preferred`/`fallback`/`blocker`/`added_at`）で
  書くよう指示していたが、`plugin.schema.json` の `_requirements` は array 形式（`{name, type, required, description}`・
  `type` は `mcp_server|cli_tool|plugin`・`additionalProperties: false`）の外部依存宣言専用で、object map を書くと
  `validate-ssot.sh` / `claude plugin validate` に落ちる。blocker/fallback の記録先を CHANGELOG / ADR に改め、
  `_requirements` は外部依存宣言専用である旨を明記した

## [1.13.5] - 2026-08-28

### Fixed

- **doc と実装の乖離を掃引した**（GitHub issue #185）。旧 linear-workflow / indie-workflow の
  死んだ参照の張り替え、README が実装と食い違っていた記述（欠落していた表の行・設定キー・
  引数・エラー文言）の訂正が主な内容。挙動の変更は無い

## [1.13.4] - 2026-08-17

### Changed
- 削除された `linear-workflow` / `indie-workflow` への参照を `issue-workflow` に張り替えた（旧 2 プラグインは統合後継への移行完了に伴いリポジトリから削除）

## [1.13.3] - 2026-08-07

### Fixed
- code-review の参照先を新構成に更新（`reviewer-prompts.md` の節番号 → `references/prompts/` 配下の実ファイル）。AGENTS.md 階層選択の記述も、Glob から `scripts/triage-signals.sh` の `## agents-md` セクションによる探索に実態を合わせた

## [1.13.2] - 2026-07-29

### Fixed
- **実在しない plugin-dev プラグインへの委譲参照を実在する受け皿に差し替え**。component-addition-advisor の「他スキルとの連携」（plugin-validator / skill-reviewer への委譲 2 箇所 + 末尾の委譲宣言）を `/quality-check` + `validate_plugin_quality.py`（構造・同期）と `docs/skill-writing.md` + eval-runner（執筆品質・トリガー回帰）に変更。cc-catch-up P.4 の「新規 hook 作成は別途 plugin-dev で」を `docs/rule-placement.md` の判定フロー参照に変更。plugin-dev はリポジトリに一度も実在せず「skill 作成後の品質レビュー」の受け皿が宙に浮いていた（ルート CLAUDE.md の同種参照 2 箇所も同時に解消）。claude-code-setup references 内の plugin-dev 言及は公式マーケットプレイスのプラグインを指す正当な記述のため対象外

## [1.13.1] - 2026-07-29

### Changed
- **未使用ツール宣言の削除（14b 精査 + self-review 追認分）**: claude-code-setup（`Glob` / `Grep`）・claude-md-improver（`Glob`）・component-addition-advisor（`Glob` / `Grep`）の allowed-tools から本文ワークフローに割当のないツールを削除。本文の探索・抽出手順は全て Bash（ls / find / grep パイプ）に割当済みで挙動は不変
- component-addition-advisor の Step 1 に「候補 skill の SKILL.md / plugin.json を Read で確認する」を明記し、`Read` 宣言と本文の対応の曖昧さを解消
- `revise-claude-md` コマンドの allowed-tools からも `Glob` を削除（探索は Bash find に割当済み。エイリアスペア claude-md-improver との allowed-tools 一致規約に同期）

## [1.13.0] - 2026-07-28

### Added
- **Phase P に復活判定（prunedConstraints の再走査）を追加**。剪定済み制約を現世代の C-1 表で再判定し、方向が反転した制約（例: 簡潔指示は Opus 5 で有効に戻る）を「復活候補」としてレポート・対話フロー（復活する / 保留 / 破棄の 3 択）に流す。剪定済み制約は現存ファイル走査にヒットしないため、この経路が無いと剪定は一方通行だった
- pruning-heuristics の C-1 表に Opus 5 で不要化した剪定候補 2 件（自己検証促進・subagent 委譲促進）を追加

### Changed
- **cc-catch-up を Claude 5 世代（Opus 5 / Sonnet 5）に対応**。P-11 の effort 判定を Opus 5 世代（low/medium が旧世代 high 級）に更新。例示モデル ID を `claude-opus-5` / `claude-sonnet-5` に更新

### Fixed
- plugin-features の `xhigh` 適用世代表記を修正（「Opus 4.7 専用」→「Opus 4.7 以降で使用可」。Opus 4.8 / Opus 5 / Sonnet 5 でも使用可能なため）

## [1.12.1] - 2026-07-16

### Fixed
- **cc-catch-up で並列起動した agent の走査結果取りこぼしを修正**。CC 2.1.198 で Agent tool の既定が background 実行に変わったため、Phase P.1 の剪定候補スキャン（並列 Agent）と Phase 3 の条件付き Agent 起動に `run_in_background: false` の明示を追加（省略すると P.2 / Phase 4 が結果を待たずに進み取りこぼす）

## [1.12.0] - 2026-07-07

### Added
- `claude-md-improver` に **`${CLAUDE_EFFORT}` 実行時分岐（Effort Adaptation）を追加**。low/medium=root CLAUDE.md のみ + Quick Assessment 中心（Diátaxis / 三段防御 / 静的検査化候補は skip）、high=全 CLAUDE.md 全 Phase、xhigh/max=skill 全数照合 + 三段防御の規約別個別検証

### Fixed
- `commands/revise-claude-md.md` の allowed-tools に `AskUserQuestion` を追加（ペアの skill 側には宣言済みだった不一致。validate_plugin_quality.py の別名ペアチェック新設で検出）

## [1.11.2] - 2026-07-02

### Fixed
- `cc-catch-up` の state.json をプラグイン本体ディレクトリ（`skills/cc-catch-up/state.json`）から `${CLAUDE_PROJECT_DIR:-$HOME}/.claude/claude-meta/cc-catch-up-state.json` に移設。marketplace 更新でキャッシュごと消える問題と、個人の実行状態が git commit される問題を解消。リポジトリにコミット済みの `state.json` を削除（schema は `references/state-schema.json` に残置）。SKILL.md / README / `pruning-heuristics.md` のパス参照を新パスに更新し、`validate-state.py` の既定 state パスも環境変数ベースに変更
- `cc-catch-up/SKILL.md` のパス変数を `${CLAUDE_PLUGIN_ROOT}` 基準に統一（`${CLAUDE_SKILL_DIR}` → `${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/`）
- `claude-md-improver/SKILL.md` の Phase 4 から孤立していた `references/update-guidelines.md` への参照を追加
- `commands/revise-claude-md.md` を日本語化（fork 由来の英語を他 command / skill と統一）

### Changed
- plugin.json の description に `eval-runner`（eval 回帰テスト）と `component-addition-advisor`（新コンポーネント追加前判断）を反映（5 skill を網羅）

## [1.11.1] - 2026-06-15

### Changed
- README を全 command（catch-up / revise-claude-md）/ skill（cc-catch-up / claude-code-setup / claude-md-improver / component-addition-advisor / eval-runner）構成に同期し、Version 行を撤去（plugin.json を SSoT 化）
- cc-catch-up カタログ（`plugin-features.md`）を CC v2.1.163 までの新 hook 機能に追随。args[] exec 形式（v2.1.139）/ terminalSequence helpers（v2.1.141）/ `${CLAUDE_EFFORT}` skill 適応分岐（v2.1.120）/ additionalContext での Stop hook 注入（v2.1.163）を追記し、カバー範囲を v2.1.163 に更新

## [1.11.0] - 2026-06-02

### Added
- `cc-catch-up` に **state.json の JSON Schema 化 + 決定的バリデータ** を追加（Workflow 監査 2026-06-01 の rollout Step3-A）。`references/state-schema.json`（draft-07、run 間差分照合に使う状態構造の single source）と `scripts/validate-state.py`（標準ライブラリのみ・外部 jsonschema 非依存。type / required / enum / pattern / additionalProperties / anyOf のサブセットを照合）を新規追加。Phase 7 の state.json 書き込み後に実行して structure drift を機械的に弾く
- `cc-catch-up` Phase 3 の frontmatter 生抽出を **決定的 pre-pass 化**。`scripts/scan-frontmatter.sh`（grep / jq）が全プラグインの manifest / hooks / skills / agents / commands の使用フィールドを機械抽出し、Agent fan-out を判断・要約層に限定（全プラグイン一律の 5 並列 fan-out を廃止し「決定的 hook > LLM 判定」に整合）
- SKILL.md の Phase 3 / Phase 7 / Reference Files を上記スクリプト前提に更新

### Notes
- Workflow ランタイム導入は見送り。state.json は既に構造化され差分照合が成立済みで、実行モデル変更（本リポジトリは Workflow 前提プラグインゼロ）の不可逆コストに見合う増分便益なしと判断。schema lint + grep/jq pre-pass の決定的強化のみ採用

## [1.10.0] - 2026-05-28

### Added
- `claude-md-improver` に **運用パターン 6 セクション診断** を追加（GitHub issue #55）。ガードレール骨抜き禁止 / 三段防御 / AGENTS.md 階層 / `@AGENTS.md` 1 行参照 / ドキュメント優先度規約 / 静的検査優先の充足度を診断して suggest
- `claude-md-improver` Phase 1.5 に **階層化判定 AskUserQuestion** を追加。小規模プロジェクトに過剰設計を suggest しないための分岐
- `claude-md-improver` Phase 2 のチェックリストに 4 項目追加（Guardrail anti-bypass / Three-tier defense / Priority resolution / Static check preference）
- `claude-md-improver` Phase 3 に **三段防御チェックリスト**（CLAUDE.md / Skill / Hook の 3 層充足度表）と **静的検査化候補抽出**（CLAUDE.md の「禁止」行から linter 化候補を抽出する自己問い）を追加
- references 新規 4 ファイル: `meta-rules.md`（骨抜き禁止 + 静的検査優先）、`three-tier-defense.md`（規範→推奨手順→機械強制の 3 層パターン）、`hierarchical-agents-md.md`（階層化のしきい値と AskUserQuestion テンプレート）、`priority-template.md`（ドキュメント優先度 3 要素テンプレ）
- `claude-md-improver` allowed-tools に `AskUserQuestion` を追加（Phase 1.5 で利用）

## [1.9.1] - 2026-05-25

### Changed
- `eval-runner/SKILL.md` の command↔skill 曖昧性パターン例から `instinct-memory` 関連を削除（instinct-memory プラグイン廃止に伴う参照除去）

## [1.9.0] - 2026-05-22

### Added
- `claude-md-improver/references/diataxis-framework.md` を新規作成。Diátaxis（Tutorial / How-to / Reference / Explanation）を CLAUDE.md セクションにマップする補助診断レンズを提供。スコアには加算せず、Phase 3 の Quality Report に "Structural Observations" として併記する位置づけ
- `claude-md-improver/SKILL.md` Phase 2 に Diátaxis 補助観点の適用ガイドを追加（100 行超の CLAUDE.md のみ対象、混在・Why 欠落・順序喪失を検出）
- `claude-md-improver/references/quality-criteria.md` Red Flags に Diátaxis 観点（Gotchas の Why 欠落 / Setup の順序喪失 / 1 セクション内 3 タイプ以上混在）を追加
- `claude-md-improver/references/templates.md` の各セクション見出しに Diátaxis タイプ注記を追加（Commands=Reference, Architecture=Reference+Explanation, Gotchas=Explanation+Reference, Skill Coordination=How-to）。Gotchas テンプレに "Why:" 列を追加し再発防止を強化

## [1.8.1] - 2026-05-18

### Changed
- `commands/catch-up.md` の `allowed-tools` から `Glob` / `Grep` を削除（10 → 8 ツール）。これらは Phase 3 / P.1 の subagent (Agent ツール経由) 内部で使用されるため、親 command レベルでは不要。`skills/cc-catch-up/SKILL.md` の 8 ツールと一致させ、CLAUDE.md ルール「command/skill の allowed-tools 一致」に整合。Permission Pruning 原則に従い宣言ツールを必要最小限に絞ることで Claude の判定精度を上げる

## [1.8.0] - 2026-05-15

### Added
- `claude-code-setup/references/official-skills.md` を新規作成。Anthropic / Vercel 公式 skill 22 件 + Claude Code ハーネス組み込み 8 件のインベントリと、コードベース検出シグナル ↔ skill マッピング、レコメンド意思決定フローを提供
- `claude-code-setup` SKILL.md Phase 2 / 3 に「公式 skill レコメンド」セクションを追加。新規スキル提案より公式同等品の利用を優先する判定フローを導入（保守責任を Anthropic / Vercel に委譲）

### Changed
- `claude-code-setup/references/skills-reference.md` の古い「公式プラグイン経由で利用可能なスキル」表を削除し、`official-skills.md` への誘導に置換。本ファイルはカスタムスキル作成パターンに絞った
- `claude-code-setup/references/plugins-reference.md` を最新化。古い公式プラグイン情報（pr-review-toolkit / code-simplifier / security-guidance 等の参照）を anthropic-agent-skills marketplace 中心の構成に更新

## [1.7.0] - 2026-05-15

### Added
- `cc-catch-up` Phase 0 に `${CLAUDE_EFFORT}` 適応分岐を追加（CC 2.1.120+）。実行時 effort に応じて既定モードと提案優先度の絞り込みを自動調整（low/medium: High のみ、high: Medium まで、xhigh/max: Low まで深掘り）

### Removed
- `cc-catch-up` の allowed-tools から未使用ツールを削除（Permission Pruning 原則）: `Glob`, `Grep`（本文で直接参照なし、Agent 経由のスキャンで利用するため不要）

## [1.6.2] - 2026-04-25

### Changed
- `cc-catch-up` Phase 3: プラグインスキャンの 5 エージェント起動を imperative 化（Opus 4.7 対応）。「同一メッセージ内で並列起動、逐次起動は禁止」を明示
- `cc-catch-up` Phase 4: Gap 分析に段階的思考誘導を追加（「この Phase は設計判断を含むため段階的に検討」＋各改善提案の根拠を 1 文で書けるか確認ステップ）

## [1.6.1] - 2026-04-23

### Changed
- `cc-catch-up/state.json` を v2.1.117 に更新。v2.1.115-117 の新機能は本 marketplace に即時適用可能な差分なしと判断し、skipped に記録（agent main-thread `mcpServers`/`hooks:`、Pro/Max default effort `high`、plugin install deps 自動補完ほか）

## [1.6.0] - 2026-04-22

### Added
- `component-addition-advisor` skill 追加（#24）: 新 skill / agent / hook / command 追加前の「退路確保」判断をガイド
  - 既存拡張で解けないかを最初に検証、ブロッカー発生時のみ新規追加する判断フロー
  - `_requirements` にフォールバック手順 / blocker 理由を記録する規約
  - AskUserQuestion で既存拡張 vs 新規追加を対話的に選択
- `claude-md-improver`: Skill Coordination 監査項目追加（#23）
  - スコアリングルーブリック再配分（Commands/Architecture 20→15、Actionability 15→10、新規 Skill Coordination 15 点）
  - Phase 3 レポートに「Skill Invocation Guidance Audit」セクション追加（診断のみ、自動挿入禁止）
  - `references/templates.md` に「Skill Coordination」セクションのテンプレート追加
  - Vercel eval 知見（Skill 56% 未呼出、人間作成 +4% / 自動生成 -3%）を反映

### Changed
- CLAUDE.md: プラグイン開発ルールに `component-addition-advisor` 参照を追加

## [1.5.0] - 2026-04-22

### Added
- `cc-catch-up`: モデル世代ごとの hook/skill 剪定レビュー機能（#22）
  - Phase 0 にモデル世代変更検知を追加し、検知時に「剪定モード」を推奨
  - 新 Phase P（剪定モード）: C-1〜C-5 カテゴリで候補抽出 → レポート → AskUserQuestion で対話的に削除/hook化/保留/保持を選択
  - `references/pruning-heuristics.md` 追加: 剪定カテゴリ定義、判定フロー、レポート形式、対話仕様
  - `state.json` に `lastCatchUpModel` / `lastPruningDate` / `prunedConstraints` / `preservedConstraints` フィールド追加

## [1.4.2] - 2026-04-19

### Changed
- eval-runner スキルに「同名の command + skill ペア」の gotcha と inline list による両名義許容パターンを追記（knowledge 切り出し）

## [1.4.1] - 2026-04-19

### Changed
- `eval-runner`: `expected_skill` が inline list `[a, b]` を受け付けるように拡張。command と skill のどちらに解決されても PASS と判定可能に
- eval-runner の allowed-tools から未使用の `Glob` を除去（Bash / Read / AskUserQuestion の 3 件に）

## [1.4.0] - 2026-04-19

### Added
- `eval-runner` スキル追加。`evals/` 配下の YAML ケースを実行し、トリガーフレーズ → 期待スキル起動の回帰テストを pass^k 基準で検証する（#18）

## [1.3.7] - 2026-04-19

### Changed
- cc-catch-up の state ファイルを `${CLAUDE_PLUGIN_DATA}/catch-up-state.json` から `${CLAUDE_PLUGIN_ROOT}/skills/cc-catch-up/state.json` へ移動。git 管理下に置くことでマシン間/再インストール時の履歴消失を防ぐ
- SKILL.md の Phase 0 / Phase 7 のパス参照を更新

## [1.3.6] - 2026-04-19

### Changed
- plugin-features.md カタログ更新: v2.1.106-v2.1.114 の新機能を反映
  - `xhigh` effort レベル（v2.1.111、Opus 4.7 専用）を Agent/Skill/Command フロントマター説明に追記
  - Runtime & CLI セクションに `plugin_errors` in stream-json (v2.1.111)、Built-in slash via Skill tool (v2.1.108)、subagent stall fail (v2.1.113)、plugin install range-conflict (v2.1.113) を追加
  - 環境変数セクションに `ENABLE_PROMPT_CACHING_1H` / `FORCE_PROMPT_CACHING_5M` (v2.1.108)、`OTEL_LOG_RAW_API_BODIES` (v2.1.111)、`CLAUDE_CODE_USE_POWERSHELL_TOOL` (v2.1.111) を追加
  - カバー範囲を v2.1.114 に更新

## [1.3.5] - 2026-04-17

### Added
- improvement-patterns: P-11 「Opus 4.7 向け effort 調整 (`max` → `xhigh`)」パターンを追加

## [1.3.4] - 2026-04-15

### Changed
- plugin-features.md カタログ更新: PreCompact hook（v2.1.105）、monitors manifest key（v2.1.105）、description cap 250→1536（v2.1.105）、/reload-plugins スキル反映ノート追加
- catch-up-state.json 初期作成（v2.1.109 時点）

## [1.3.3] - 2026-04-08

### Changed
- plugin-features.md カタログ更新: UserPromptSubmit イベント、sessionTitle、hook model パラメータ、スキル name フロントマター、コマンド effort/keep-coding-instructions を追記

## [1.3.2] - 2026-04-04

### Fixed
- claude-md-improver スキルの description を 250 文字以内に短縮（v2.1.86 の上限対応）

### Changed
- plugin-features.md カタログ更新: SessionEnd, SubagentStart/Stop, PermissionRequest, bin/, git-subdir, description 上限, disableSkillShellExecution, defer, MCP tool result persistence 等を追記

## [1.3.1] - 2026-03-31

### Changed
- plugin-features.md カタログ更新: PermissionDenied hook、last_assistant_message、initialPrompt バージョン修正

## [1.3.0] - 2026-03-29

### Added
- cc-catch-up スキル: Claude Code アップデートの自動追従ワークフロー
- /catch-up コマンド: スキルとペアリング（引数でバージョン範囲指定可）
- references/plugin-features.md: CC プラグイン関連機能カタログ
- references/improvement-patterns.md: 機能→改善のデシジョンツリーと before/after パターン集
- `${CLAUDE_PLUGIN_DATA}` による前回キャッチアップ状態の永続追跡

## [1.2.0] - 2026-03-29

### Added
- 全スキルに effort frontmatter を追加（claude-code-setup/claude-md-improver: high）

## [1.1.1] - 2026-03-23

### Fixed
- スキル description のトリガーフレーズを「トリガー:」形式に統一

## [1.1.0] - 2026-03-21

### Fixed
- プラグイン品質改善
- 全プラグインの品質問題を一括修正

## [1.0.0] - 2026-03-20

### Added
- claude-meta プラグインを新規作成
- Claude Code 設定管理・CLAUDE.md 監査改善機能

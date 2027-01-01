# Changelog

形式は [Keep a Changelog](https://keepachangelog.com/ja/1.0.0/) に基づく。

## [1.5.0] - 2027-01-02

### Added

- 「レビューの見逃し」の起票案を受け取れるようにした。渡された全文をテンプレートにそのまま入れ、会話にある指摘やコードを足さない。ラベルは `bug` で、種別は聞かない。同じ内容の issue の確認・匿名化・全文を見せての承認はこれまでと同じ（GitHub issue #872）
- 別のスキルの手順から呼ばれた回は、報告や中止の後もターンを終えず、呼び出し元の次の手順へ進むようにした

## [1.4.2] - 2026-12-28

### Changed

- `feedback-issue` をスキルの一覧から外し、トリガーを `/feedback` の command の説明に移した。自然文での起動と、会話中の要望を検知したときの提案はこれまでどおり効く（GitHub issue #800）

## [1.4.1] - 2026-12-25

### Fixed

- `feedback-issue` を skill の名前で呼んだ後、呼び出し元の手順まで effort が `low` に変わる問題を修正した。frontmatter の `effort: low` は、呼んだ skill の手順が終わってもターンの終わりまで残る。外したので、呼んでも effort は変わらず、呼んだ時点の値のまま動く（GitHub issue #631）

## [1.4.0] - 2026-10-27

### Changed

- cwd が公開でないときの匿名化の確認を、利用者に本文を読み直させる形から、Claude が置き換えた後の本文・タイトル・添付ファイル名を走査する形にした（GitHub issue #332）。走査には会話に出た固有名・cwd のリポジトリ名と org・パス・ホスト名・ID や絶対パスの形を使い、結果（走査した種類と「残っていない」）をプレビューに 1〜2 行で書く。利用者に聞くのは、汎用語か業務の語か決められない語が残ったときだけ（1 語ずつ）。投稿の承認はこれまでどおり取る
- 送信前のガードが投稿を止めたときに、本文ファイルのパスと投稿コマンドを利用者に渡して流してもらう経路を Step 5 に書いた

## [1.3.3] - 2026-10-19

### Fixed

- **`/feedback` が skill と別に手順を持っていて、既存 Issue の確認（skill の Step 3.5）が抜けていた**。command 本文に同じ
  手順を複製していたため食い違っていた。command は対の SKILL.md（feedback-issue）を Read して従う形にし、command だけの違い
  （利用者が `/feedback` を入力した回は Step 1 の提案を飛ばす・`$ARGUMENTS` を材料にする）だけを本文に残した。SKILL.md を
  読めなければ起票せずに中止し、匿名化（Step 3.7）と承認（Step 4）を通さずに投稿しないことも command に書いた
- 既存 Issue へのコメントで、プレビューでは添付を確かめるのにコメント用のコマンドに `--attach` が無かった。添付を選んだら
  付ける（判定はコメント用のサブコマンドの `--help` を見る）。二重投稿の確認と添付できなかったときの案内もコメントに合わせた

### Changed

- **command にしか無かった手順を skill に移した**（skill から起票する回も同じになる）: 認証チェックを聞き取りの前へ移した
  （旧 skill の Step 3 → Step 1.5。未認証なら `gh auth login` を案内）/ 対象プラグインが決まらなければ一覧を動的に取る /
  タイトルは聞き取りの後に 50 文字以内目安で決める / Issue プレビューの書式（Step 4。コメントのときは `**コメント先**` の行）/
  報告の定型文（Step 6。やめた回は「起票を取りやめました」）
- Step 1（提案）を飛ばす条件を、利用者が起票を明示的に求めた回とすでに承諾した回にした。会話の流れでモデルが `/feedback` の
  command を選んだ回は Step 1 を通るようになった
- 既存 Issue の検索語（Step 3.5）は匿名化の前に GitHub へ送られるので、プラグインの機能名と症状の語に限り、置き換え対象の語を使わない

## [1.3.2] - 2026-09-27

### Changed

- **起票・コメントの前に匿名化の手順を必須にした**（`skills/feedback-issue/references/anonymize.md` を新設し、
  `commands/feedback.md` Phase 4.5 / `skills/feedback-issue/SKILL.md` Step 3.7 から読む。allowed-tools に `Read`
  を足した）。業務のリポジトリ名・PR・Issue ID・端末名・コードの識別子・ローカルパスを汎用名へ置き換える表と
  完了基準を持つ。公開 Issue は編集しても旧版が履歴とアーカイブに残るため、投稿前に止める。会話中の実例を本文に
  写した起票から、業務の固有名が公開 Issue に出ていた
- **cwd が公開リポジトリでないセッションからの起票は、本文の全文を見せて AskUserQuestion で匿名化の確認を取る**
  （`gh repo view --json visibility`。`PUBLIC` 以外と取得失敗は「公開でない」側に倒す）
- **添付は、業務の画面が写っていないとユーザーが答えたときだけ付ける**。既定は「添付しない」。画像は置き換えも
  送信前の検査もできない

### Fixed

- **本文を `--body "{body}"` ではなく一時ファイル経由の `--body-file` で渡すようにした**（既存 Issue への
  `gh issue comment` も同じ）。二重引用符の中の本文はバッククォートや `$(...)` がシェルに展開され、送信前に本文を
  検査する hook からも読めなかった。ファイルは投稿と別の Bash 呼び出しで書く（同じコマンドで書くと、hook の検査時には
  まだ中身が無い）

## [1.3.1] - 2026-09-25

### Added

- **起票の前に既存 Issue を open / closed の両方で探すようにした**（Step 3.5）。同じものがあれば、既存 Issue への
  コメント（既定）・新規起票・中止を選ばせる（翻案元: mattpocock/skills triage の redundancy チェック）

## [1.3.0] - 2026-09-10

### Added

- **Issue にスクリーンショット・録画を添付できるようにした**（`gh issue create --attach`、gh 2.99.0 以降）。
  ユーザーが示したファイルだけを添付候補にし、プレビューに並べて承認を取る。アップロードには
  マーケットプレイスリポジトリへの WRITE 以上が要り、コラボレーター以外は READ しか持たないので、
  gh の対応と権限を確認してから `--attach` を付ける。満たさなければ添付なしで起票し、
  ブラウザでの手動添付を案内する（`commands/feedback.md` / `skills/feedback-issue/SKILL.md`）

## [1.2.9] - 2026-07-22

### Fixed
- **safe-hook.sh: `event_bus_publish` の payload 省略時デフォルトが壊れた JSON になるバグを修正**（`${2:-{\}}` が `{}` でなく文字列 `{\}` に展開され invalid JSON 行が書かれていた。正本 `.claude-plugin/lib/safe-hook.sh` の修正を全プラグインへ同期）

## [1.2.8] - 2026-07-02

### Changed

- `commands/feedback.md` Phase 2 の対象プラグイン一覧ハードコード（7 件で化石化）を廃止し、`claude plugin list` / `marketplace.json` からの動的取得に変更（一覧更新忘れの構造的解消）
- Issue 本文テンプレを `references/issue-template.md`（正本）に一本化。`commands/feedback.md` Phase 5 の重複本文定義を参照指示に置き換え（プレビューの「## 種別」セクションと references の乖離を解消）

### Fixed

- `skills/feedback-issue/SKILL.md` Step 5 にラベル不存在時の `--label` 省略フォールバックを追記（command のみに存在していた挙動を skill にも反映）
- `commands/feedback.md` / `skills/feedback-issue/SKILL.md` に `--repo yuuki1036/claude-plugins` 固定値の意図（CWD 非依存で常にマーケットプレイス本体を指す）を明記

## [1.2.7] - 2026-06-15

### Changed

- `hooks/lib/safe-hook.sh` を正本に同期（additionalContext 注入 helper `safe_hook_emit_context` 追加に伴う byte-identical 複製の更新）

## [1.2.6] - 2026-06-01

### Changed

- `skills/feedback-issue/SKILL.md` Step 2 に **AskUserQuestion の inline 呼び出し仕様**を追記（allowed-tools 最小性 #14b の規約準拠）。Issue 種別（enhancement / bug / question）判定を素のプロンプトから選択 UI に変更し、宣言済みツールと実装を一致させる

## [1.2.5] - 2026-05-25

### Changed
- 対象プラグイン一覧（`commands/feedback.md`）と README の使用例から instinct-memory を除去（instinct-memory プラグイン廃止に伴う参照除去）

## [1.2.4] - 2026-05-18

### Changed
- `hooks/lib/safe-hook.sh` を v2026-05-18+ に同期。`event_bus_publish` / `event_bus_tail` / `event_bus_clear` API を取得（正本由来、内部ライブラリ拡張）

## [1.2.3] - 2026-05-15

### Changed
- `hooks/hooks.json` を `args[]` exec 形式へ移行（CC 2.1.139+）
- `safe-hook.sh` に `safe_hook_emit_bell` / `safe_hook_emit_window_title` を追加（CC 2.1.141+ terminalSequence 対応）

## [1.2.2] - 2026-04-19

### Changed
- `check-deps.sh` を `safe-hook.sh` 共通ラッパー経由に移行（stdin 消費・エラー分類・名前付きログの統一） (#21)

## [1.2.1] - 2026-03-31

### Changed
- SessionStart check-deps.sh に `once: true` 追加（セッション中1回のみ実行）

## [1.2.0] - 2026-03-29

### Added
- 全スキルに effort frontmatter を追加（feedback-issue: low）

## [1.1.0] - 2026-03-23

### Added
- SessionStart hook で外部依存チェック（gh CLI）を実行
- plugin.json に `_requirements` フィールドを追加（依存メタデータ宣言）

## [1.0.0] - 2026-03-21

### Added
- plugin-feedback プラグインを新規作成
- 改善要望・バグ報告を GitHub Issue として作成する機能

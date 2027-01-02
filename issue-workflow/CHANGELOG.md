# Changelog

形式は [Keep a Changelog](https://keepachangelog.com/ja/1.0.0/) に基づく。

## [1.26.3] - 2027-01-02

### Changed

- 軽量フローが参照する code-review の説明が変わったので、中身を確かめて参照を更新した。手順は変わらない（GitHub issue #895）

## [1.26.2] - 2027-01-02

### Changed

- 軽量フローが参照する code-review の説明が変わったので、中身を確かめて参照を更新した。見直していない修正の確認で push が止まった後に見直す回は、未追跡のファイルを先に `git add` する（GitHub issue #868）

## [1.26.1] - 2027-01-01

### Changed

- 軽量フローの読み合わせの選択肢の説明を、code-review の新しい進み方（精読をすべて確かめ、3 件を目安に解説する）に合わせた（GitHub issue #855）

## [1.26.0] - 2027-01-01

### Added

- 軽量フローの読み合わせで読み順ガイドを表示するか（`show_guide`）を、マシンごとの設定ファイル `~/.config/yuuki1036-claude-plugins/defaults.json` でも決められるようにした。リポジトリの設定があれば、そちらを優先する。どちらにも無ければ、これまでどおり聞く（GitHub issue #853）

### Changed

- 表示するかを設定で決めた回に、従った設定ファイルのパスを示すようにした（GitHub issue #853）

### Fixed

- BOM 付きの UTF-8 で保存した設定ファイルの `show_guide` を読めるようにした（GitHub issue #853）
- 環境変数 `GIT_DIR` がある環境で、worktree からメインのチェックアウトの `show_guide` を読めなかったのを直した（GitHub issue #853）
- 環境変数 `GIT_DIR` がある環境で、サブディレクトリから読むと、作業ツリーの `show_guide` を読めなかったのを直した（GitHub issue #853）

## [1.25.6] - 2027-01-01

### Fixed

- 起点を変えてブランチを切るとき（`branch-setup.sh cut`）に、手元のファイルが消えることがあったのを直した
  - 今のブランチでは gitignore 済みで、起点では追跡しているファイルは、`--carry` で渡したものなら持っていき、ほかは上書きせずに止まる。`status` の `overlap` でも数える
  - 持っていくファイルを起点に置けないと分かれば、切る前に止まる。切った後に置けなければ、控えを残して場所を出す
  - 数字だけでない `counter.txt` を、起点の値で上書きしない
  - 名前に `[` `]` `*` `?` のあるファイルを渡しても、別のファイルの未コミットの変更を戻さない
- post-checkout フックが失敗する repo で、ブランチや worktree が作られているのに「失敗した」と出て止まっていたのを、警告を出して続けるようにした
- ステージした後に編集した新しいファイルを `--carry` で渡すと、切れずに止まっていたのを直した

## [1.25.5] - 2027-01-01

### Fixed

- 別の作業のコミットがあるブランチで新しい作業を始めると、そのコミットが新しいブランチに入っていたのを直した。既定ブランチに無いコミットがあれば worktree を推奨し、今のチェックアウトで切るときも既定ブランチを起点にする。前の作業の上に積むのは、利用者がそう言ったときだけ
- 既定ブランチを起点に切ると失うものを残すようにした。detached HEAD で進めてきた同じ Issue のコミットはそのまま引き継ぎ、今のブランチにしか無い Issue ファイルは新しいブランチへ持っていく（`branch-setup.sh` の `cut` と `--carry`）。採番の `counter.txt` は大きい方を使い、番号が重なることを防ぐ。未コミットの変更が起点とぶつかりうる回は、`branch-setup.sh status` の `overlap` で先に見分ける
- `/dashboard` の一覧から選んだ回と `/discover` の案内を `/start {ID}` にそろえた。単独の issue-create から feature-dev へ進む回も `work_mode` を記録するようにした。`/start` を通らずに始めた作業が、振り返りで「記録なし」に数えられることを防ぐ
- `TEAM2-3` のように接頭辞に数字の入った Issue ID を読めるようにした。`fix/S3-403-error` の `S3-403` のような語は、プロジェクトの dir が無ければ ID とみなさない
- init が、ハイフン入りのスラッグと、数字で始まるスラッグを受け付けないようにした。ハイフンが入ると、`MY-TEAM-3` を別のプロジェクトの `TEAM-3` と読み違える。既に使っている場合の直し方は `references/issue-id.md` にある（データは自動では書き換えない）
- start から issue-create を通る回に、作業がブランチ名のない worktree か登録だけが残った worktree に見つかっていれば、ブランチを作るかを聞かないようにした

## [1.25.4] - 2027-01-01

### Fixed

- start の一覧（Quick Pick）から Issue を選んだ回にも、`work_mode` と session-context を残すようにした。issue-create へ移ったまま start に戻らなかったのを、ID を渡した start と同じ流れに合流させた。start が出す親 Issue のサマリーとダッシュボードから選んだ回も同じ
- Linear の一覧から選んだ Issue のファイルが無い回は、作るかを聞かずに issue-create へ進むようにした。書き込む内容の承認は、これまでどおり issue-create が取る
- start から issue-create へ進む回に、プロジェクト（Linear では Issue ID も）を渡すようにした。選んだ直後に聞き直すことを防ぐ
- 親 Issue のサマリーとダッシュボードの放置 Issue の案内を、ブランチ名の提示から `/start {ID}` に変えた。作業のあるブランチが既にあるのに、別のブランチを新しく作ることを防ぐ

## [1.25.3] - 2026-12-31

### Fixed

- start の途中で issue-create を通った回に、ブランチの作り方と feature-dev を使うかを聞き直さないようにした。ブランチ作成の「スキップ」は、その /start の終わりまで有効とする（2026-12-31 決定）。軽量フローで調査の後に実装へ進むときと、既定ブランチのままコミットするときは改めて聞く
- start に渡した ID の Issue ファイルが無く、issue-create を経て feature-dev へ引き継ぐ回にも、`work_mode` と session-context を残すようにした。issue-create が直接起動していたのを、start の F7 が記録を書いてから起動する順に変えた
- issue-create は、feature-dev が有効でない回と、start で進め方を指定済みの回に、feature-dev を使うかを聞かないようにした
- 軽量フローから feature-dev を勧めるのは、feature-dev が有効な回だけにした
- issue-create で feature-dev に「いいえ」と答えた回は、その後の start と軽量フローが feature-dev を選ばず、勧め直さないようにした
- start に渡した ID と issue-create が採番した ID が違う回は、作った Issue の ID で進めるようにした。既存の作業が見つかっていれば、その続きとして扱う
- start の引数か会話で進め方を指定した回は、既存の作業がある Issue でも指定した進め方で進め、記録に残すようにした
- 軽量フローのコミット前のブランチの確認を、「スキップ」した時のブランチと detached HEAD のままの回にも広げた。未コミットの実装が元のチェックアウトに残らないよう、ここでは worktree に分ける選択肢を出さない。もう一度「スキップ」ならコミットせずに終える
- ブランチ作成を「スキップ」したまま feature-dev を起動する回は、コミットの前にブランチを作るかを聞くよう引数に添えるようにした
- start に渡した ID と issue-create が採番した ID が違う回は、作った ID でブランチ名を作り、既存の作業のブランチがあれば名前の変更を案内するようにした

## [1.25.2] - 2026-12-31

### Fixed

- `start` が参照する共有ファイルの一覧の変更に、SSoT pin を合わせた（GitHub issue #831）

## [1.25.1] - 2026-12-30

### Changed

- 読み合わせの説明を、review-guide の新しい進み方（聞くことが無い精読では止まらずに解説を続ける）に合わせた（GitHub issue #826）

### Fixed

- 軽量フローが参照する読み合わせの書式の変更に、SSoT pin を合わせた（GitHub issue #826）

## [1.25.0] - 2026-12-29

### Changed

- 軽量フローの push を code-review の hook が止めた回に、見直すかを利用者に聞かずに決める手順を足した。コードの分岐・入出力か、Claude が従う手順書の動きを変えた修正は見直し、テスト・コメント・説明の文書・言い回しだけなら見直さずに push する。規約（CLAUDE.md など）の規則を変えた修正と、テストを弱めた修正も見直す。決めた結果と理由を 1 行で伝え、レビューを通していない行は PR を作る前の報告に残す（GitHub issue #824）

## [1.24.0] - 2026-12-29

### Added

- 軽量フローの読み合わせの前に出る「読み順ガイドを表示するか」の質問を、リポジトリの `.claude/review-guide.json` の `show_guide` で省けるようにした。`false` なら表示せず、`true` なら表示して進み、設定に従ったことを 1 行で示す。設定が無い回と読めない回は、これまでどおり聞く。会話での指示は設定より優先し、読み合わせの工程は変わらない（GitHub issue #820）

## [1.23.9] - 2026-12-28

### Changed

- `discover` と `dashboard` を、`/discover`・`/dashboard` と入力したときだけ起動するようにした。command と skill の両方に `disable-model-invocation: true` を付け、スキルの一覧から外した。「課題を見つけて」「ダッシュボード」のような自然文では起動しない。`start` は、自分で起動する代わりに利用者へ `/dashboard` の入力を案内する（GitHub issue #800）

## [1.23.8] - 2026-12-28

### Fixed

- 軽量フローの調査の回は、調べ始める前に止まらず、ブランチも作らないようにした。ブランチは、実装へ進むと決まったか、コミットするものができた時点で作る（GitHub issue #816）
- 起動の引数に作業の中身と進め方の指定を両方書いた回も、指定した進め方で始めるようにした（GitHub issue #816）
- 前回の `work_mode` がある Issue でも、作業の中身が読めなければ聞いてから進むようにした（GitHub issue #816）
- 戻せない操作の承認を、進め方を自動で決めた回と feature-dev の回にも届くようにした（GitHub issue #816）
- 読み合わせの起動に失敗した回は、方針を新しく立てていれば、コミットの前に止まるようにした（GitHub issue #816）

## [1.23.7] - 2026-12-28

### Fixed

- `start` が進め方（feature-dev / 軽量フロー）を聞く条件を絞った（2026-12-20 決定 / GitHub issue #816）。聞くのは、判断の材料が無い回・作業の中で戻せない操作を実行する回・feature-dev に決まったが有効でない回だけにした。これまでは、基準の答えが割れた回・方針が無い回・調査の Issue も必ず聞いていた。これからは次の既定で決め、根拠を 1 行出して進む
  - 答えが割れた回（方針と変更箇所は決まっていて複数レイヤーにまたがるだけの回など）と `type: investigation` は軽量フロー
  - 方針が無い回は、feature-dev の条件のどれかに当たれば feature-dev、当たらなければ軽量フロー
- 進め方の判断に、Issue ファイルに加えてセッションの会話も使うようにした。会話で利用者が進め方を指定していれば、それに従う。判断に使った会話の内容は、Issue の計画（対応方針）にも 1〜3 行で書き足す。コードを読まない点と記録の書式は変えていない（GitHub issue #816）
- 軽量フローから feature-dev へ勧め直すのは、進めてみて設計が要ると分かったときだけにした。進め方を決めたときに分かっていたことだけを理由には勧め直さない（GitHub issue #816）
- 軽量フローに、調査だけで終わる回の進め方を足した。実装を求められていなければ結果と提案を書いて終える（GitHub issue #816）
- 戻せない操作（本番データの削除・移行など）は、進め方の決まり方やモデル・effort によらず、実行の直前に承認を取るようにした（GitHub issue #816）
- 軽量フローで方針を新しく立てた回は、code-review が使えず読み合わせが無ければ、実装の前に止まるようにした（GitHub issue #816）

## [1.23.6] - 2026-12-27

### Fixed

- `discover`・`issue-design`・`knowledge-lint`・`linear-maintain`・`maintain`・`retrospective` の深さを決める実行時の effort を、Bash の `printenv CLAUDE_EFFORT` で取るようにした。これまでの本文の変数は、SKILL.md を Read で読む回には展開されず、値が渡っていなかった。空のときは `medium` として扱う。frontmatter の `effort` は、同名の command が先に使われて効いていなかったので外した（GitHub issue #631）

## [1.23.5] - 2026-12-25

### Changed

- `doc-sync` の範囲を effort によらず固定した。diff から挙げる挙動は 10 件まで、探す先は変更か Issue が触れた文書と、検索に当たった文書とする（以前の `medium` と同じ）。10 件は、既定値や条件など文書に書かれやすい変更から選ぶ。セッションと Issue で決めたことは、件数によらず全件を見る。見なかった件数は `DOC_SYNC_UNCHECKED=` に出し、軽量フローと `issue-maintain` が報告と更新履歴に添える。`xhigh` 以上での探索 agent の起動は廃止した（GitHub issue #631）
- `init` と `dashboard` の SKILL.md から、効いていなかった `effort: low` を外した。動作は変わらない（GitHub issue #631）

## [1.23.4] - 2026-12-25

### Changed

- `follow-up`・`issue-create`・`issue-maintain`・`knowledge`・`start` の frontmatter から `effort` を外した。同名の command が先に使われるので、この値は効いていなかった。動作は変わらない（GitHub issue #631）

## [1.23.3] - 2026-12-24

### Fixed

- knowledge・issue-create・issue-maintain が別のスキルの手順の途中から呼ばれた回に、結果を出した後も同じターンのまま呼び出し元の次の手順へ進むことを書いた（GitHub issue #715）。knowledge は issue-design の Phase 2、issue-create は start の Phase F5、issue-maintain は軽量フローの「報告」へ進む。issue-create で起票をやめた回は start の Phase F6 へ進む。単独で起動した回の終わり方は変えていない

## [1.23.2] - 2026-12-22

### Fixed

- discover の独立検証の回数が、同じ SKILL.md の中で食い違っていた（GitHub issue #760）。effort が xhigh / max の行だけ「曖昧判定は再検証」とあった。暴走ガードは候補 1 件につき 1 体・1 ラウンドまでで、曖昧な候補は `backlog.md` へ降ろすと決めている。再検証の記述を消して 1 ラウンドに揃え、中身が同じになった high と xhigh / max の行をまとめた

## [1.23.1] - 2026-12-20

### Fixed

- 実行時に読む文書（SKILL.md・references）が、CLAUDE.md の節・`.claude/rules/` の規約・`docs/` の文書を出典として名前で引いていた。どれもこのプラグインの開発 repo にしか無く、別の repo で使うと引いた先が無いので、出典の名前を消した（GitHub issue #726）。中身が本文に無かった行は、要る中身を短く本文に書いた。discover の「Clearwing 原則」という呼び名も、同じ repo の文書でしか定義していないので「コスト×精度の原則」に改めた。

## [1.23.0] - 2026-12-20

### Added

- `scripts/lib/doc_locate.py` の複製で、`.claude/rules/` の下の md を規約（`rule`）に分けるようにした（GitHub issue #694）。`.claude/rules/` は Claude Code が `paths:` で読み込む規約の置き場だが、doc-sync が見る文書に入っていなかった。doc-sync の SKILL.md の種別の説明も合わせて直した。仕様の置き場の下にある規約（`docs/.claude/rules/x.md` など）は spec から rule に変わる。discover と issue-maintain が指していた、CLAUDE.md から消えた節（起動した時点で実行が確定するメンテナンス系・モデルルーティング・Event Bus）への参照は移り先へ直した。follow-up と start の Shared State 規約の参照は `docs/shared-state.md` を指すようにした

### Changed

- **SessionStart で注入する規約（`rules/project-rules.md`）から、skill の手順の説明を外した**（GitHub issue #694）。規約は毎回のセッションと compaction の後に注入される。外したのは「作業フロー」の節（skill の一覧）・「セッション開始時」の手順・knowledge のコマンド一覧・follow-up の提案の雛形・日程のコマンド例。どれも skill の description かスクリプトの docstring にある。規約には、どの会話でも効く決まり（ブランチ名・Issue ファイル・スコープ・委譲の体数・follow-up の検知・日程を暗算しない・推敲）だけを残した。105 行から 75 行になった

## [1.22.3] - 2026-12-19

### Fixed

- 軽量フローの Step 3 に、ui-verify の `UI_VERIFY_*` の 5 行を受けたらターンを終えず、同じターンで分岐へ進むことを書いた（GitHub issue #697）。feature-dev の Phase 5.5 で、ui-verify の早期終了の 5 行を最後にターンが終わり、self-review へ進まなかった回があった（2026-12-17・観測 1 回）。dev-workflow の ui-verify 側と feature-dev の Phase 5.5 にも同じことを書いた

## [1.22.2] - 2026-12-18

### Changed

- 軽量フローの self-review の手順を、組み込みの `/code-review` を中核にした今の構成に合わせた（GitHub issue #691）。self-review から消えた重複レビューの質問への言及を外した。self-review のレポートの「⚠️ 欠損観点」に `builtin-review` がある回（組み込みのレビューが失敗）は、指摘 0 件でもレビューを通ったと扱わず、報告に「self-review: 組み込みのレビューが失敗（未検査）」と残すようにした

## [1.22.1] - 2026-12-11

### Changed

- 軽量フローの、ui-verify の verify モード (f)（呼び出し元への結果）を指す SSoT pin を打ち直した。ui-verify の基盤が chrome-devtools になり `UI_VERIFY_BROWSER=` の値に `chrome-devtools(isolated)` が増えたが、分岐に使う `none` / `unselected` の意味は変わらないので本文は変えていない（GitHub issue #684）

## [1.22.0] - 2026-12-07

### Added

- **作業中の帯の先頭に作業モード（feature-dev / 軽量フロー）を出すようにした**（GitHub issue #574）。帯は `.claude/session-context.md` の `work_mode` を読む。自分で進める回と、`work_mode` を書いていない回は出さない。`issue_id` が無く `work_mode` だけがある session-context（`/feature-dev` を直接起動した回に feature-dev が作る形）では、「作業モード · ブランチ」だけを出す。`issue_id` が不正な形なら、これまでどおり何も出さない
- feature-dev の `session-context.sh` を Bash で実行した後にも、帯を読み直すようにした。作業モードが変わったら、隠した帯をまた出す

## [1.21.2] - 2026-11-29

### Changed

- **PostCompact の hook の登録を外した**（GitHub issue #543）。公式 docs では、PostCompact の hook の plain な stdout は Claude の context に入らない。`inject-rules.sh` は、compaction の後にも SessionStart（matcher が空）から `source: compact` で呼ばれる。入れ直しはそれで足りている。挙動は変えていない

## [1.21.1] - 2026-11-29

### Changed

- 軽量フローの self-review の扱いの記述を、Step 7 が修正方針を聞かずに直すようになったことに合わせた（GitHub issue #589）。Step 4 の「self-review 側の修正方針フローに従う」を「Step 7 が聞かずに直す（直し方が 1 つに決まらない指摘だけ聞く）」に、Step 5 とコミットの Step の「修正方針」「「このまま」」を Step 7 の修正の後と書き直した。挙動は変えていない

## [1.21.0] - 2026-11-29

### Changed

- 軽量フローの Step 1 は、メインモデルが現行世代の Opus（またはそれより上位）で effort が `medium` の回、書き始める前に止まらずに進むようにした（2026-11-28 決定、2026-11-29 に現行世代の Opus に絞った / GitHub issue #588）。変更方針と従う規約の 2 行は今どおり出し、モデル切り替えの案内だけを出さない。effort は Bash の `printenv CLAUDE_EFFORT` で取る（lightweight-flow.md は Read で読むので、本文の effort の変数は展開されない）。前の世代の Opus・Opus 以外のモデル・effort が `medium` 以外か空の回は今どおり止まる。止まらない回は、F7 の「変えるなら返信で」と進め方の変更を実装の途中か後に受ける（実装の後なら残りの Step を止めて移る）

## [1.20.0] - 2026-11-28

### Changed

- start の Phase F7 で、進め方（feature-dev / 軽量フロー）を Issue ファイルから決め、決めきれない回だけ AskUserQuestion を出すようにした（2026-11-28 決定 / GitHub issue #587）。これまでは `TASK_INTENT` が `new` か `auto` で既存の作業が無い回に、必ず聞いていた。判断基準は新しい `skills/start/references/work-mode.md` に置いた。feature-dev は F1〜F5（未決の判断・複数レイヤー・`scope_size: large`・新しい部品・既存パターンの調査）のどれか 1 つに当たる回に選ぶ。軽量フローは L1〜L3（方針が決まっている・影響範囲が読めている・bugfix / debt か small / medium の feature）の全部に当たる回に選ぶ。見る順は U2・U3 → F と L の順で、F と L の両方に当たる回とどちらにも当たらない回は U1 として聞く。方針が無い・investigation・feature-dev が無効の回（U2〜U4）も聞く。Issue の frontmatter に前に決めた `work_mode` があれば判断し直さずにそれを使う（無効になった feature-dev は U4 として聞く）。決めた回は根拠を 1 行出して止まらずに進む。「自分で進める」は自動では選ばない。`continue`・`feature_dev_plan:`・`WORK_STATE` ごとの扱いは変えていない。F は feature-dev の「適用範囲」、L は軽量フローの「対象」の要約で、どちらにも SSoT pin を置いた（軽量フローの「対象」は pin を当てるため見出しの節にした）

### Added

- 決めた進め方と根拠を Issue ファイルに残すようにした（GitHub issue #587）。frontmatter には `work_mode`（feature-dev / lightweight / self）と `work_mode_by`（auto / asked / user）を書く。更新履歴には `進め方を決めた:` / `進め方を覆した:` / `進め方を変えた:` の行を足す。軽量フローから feature-dev へ勧め直した回と、利用者が判断を覆した回・途中で変えた回も同じ形で残す（feature-dev を起動した後に変えた回も start の記録の手順で残す）。`work_mode_by: user` は利用者の指示で決まった・変わった回を指す。Event Bus は使わない（`.claude/events.jsonl` は worktree ごとに別のファイルで、worktree で publish したイベントは main で回す retrospective から見えないため）。session-context の frontmatter にも `work_mode` を足した（`schema_version` は 1 のまま）
- retrospective に指標 9「進め方」を足した。完了 Issue の `work_mode` × `work_mode_by` の件数と、覆した回・途中で変えた回を数える。issue-maintain の更新履歴の統合は `進め方を` で始まる行をまとめないようにした（まとめると集計が警告なしで 0 件になる）

## [1.19.20] - 2026-11-28

### Fixed

- start の F7 で feature-dev・軽量フローを選び、ブランチ作成を「スキップ」した回（`none` と、選んだ候補がブランチだけの `fresh`）は、Phase CTX を書かないようにした（2026-11-28 決定 / GitHub issue #580）。今のチェックアウトに書くと、 `branch:` が後で作るブランチと合わない。今のチェックアウトが detached HEAD の worktree なら、次の /start でここが `current=1` の候補になって `fresh` に決まる。Phase CTX の書かない条件・F7 の 2 つの選択肢の行・F7 の締めの節・existing-work.md の表をそろえた。「自分で進める」・`continue`・`feature_dev_plan:` で選択を省いた回はこれまでどおり書く（Claude アプリが作る detached HEAD の worktree を Issue に結び付ける手がかりを消さないため）

### Changed

- 正本を言い換えているのに SSoT pin の無かった箇所に pin を置いた（GitHub issue #565）。start の Phase CTX（`session-context-write.md`）に `docs/shared-state.md` の frontmatter フォーマットの pin を、軽量フロー（`lightweight-flow.md`）に dev-workflow の ui-verify の verify.md にある `(f)` を指す pin を足した。Phase CTX には `docs/shared-state.md` の type 一覧の pin も足した（session の producer と consumers の値はこの節から来る）。start の F3.5・discover・doc-sync は code-review の orchestration-guide.md の `## 0` を言い換えているが、pin は置かない（理由は `docs/ssot-pin.md`）

## [1.19.19] - 2026-11-28

### Fixed

- start の Phase CTX（session-context.md の書き出し）を行う時機を本文で決めた（GitHub issue #566）。書く条件と書かない条件はあったが、いつ書くかが無かった。F7 は feature-dev・軽量フローに処理を渡して start に戻らない。時機は Phase F3.2 の後回しの回と同じ F7 の締めにした。feature-dev・軽量フローを起動する回はその直前に、起動しない回は F7 を終える時点に書く。F6 の後・F7 の前には書かない（F7 で `WORK_STATE` を決め直さなかった回も同じ）。`none` / `fresh` / `branch` は F7 でブランチを作るかブランチへ移ることがあるので、先に書くと `branch:` が移る前の値になり、ブランチの一致を見る読む側（code-review・issue-band）が session-context を使わないため。時機は Phase CTX の本文・SKILL.md の Feature ブランチモードの見出し・F7 の節（起動する 2 つの選択肢の行を含む）のどれからも引ける
- start の `WORK_STATE = branch` で、F7 のブランチ作成を「スキップ」して作業のあるブランチへ移らなかった回は、Phase CTX を書かないようにした（GitHub issue #566 の読み合わせで見つけた）。作業の無い今のチェックアウトが detached HEAD の worktree なら、そこに `issue_id` を書くと、`detached` の回に書かない理由と同じく、次の /start でここが `current=1` の候補になって `fresh` に決まる。Phase CTX の本文・F7 の締めの節・existing-work.md の表に書いた

## [1.19.18] - 2026-11-27

### Changed

- 軽量フローの SSoT pin（code-review の review-guide-format.md「変異テストの提案」）を打ち直した（GitHub issue #537）。正本の変更は Step 0 の置き場所の書き方だけで、Step 5 の手順は変えていない

## [1.19.17] - 2026-11-26

### Changed

- **start の SKILL.md をモードごとのファイルに分けた**（GitHub issue #447）。42,760 byte あり、Read 1 回で返る範囲の切れ目（実測 42,448 byte）を超えて、後ろのモードを読まないまま進めうるため。SKILL.md にはどのモードでも通る「ワークフロー」（Phase 0〜1.5）と、各モードの見出しと Read の行だけを残し、Quick Pick・親 Issue 軽量サマリー・ダッシュボード・Feature ブランチ・セッションコンテキスト書き出しの 5 つの本文を `skills/start/references/modes/` に移した。手順と分岐は変えていない。Feature ブランチモードの見出しには、F7 に入る前に Phase CTX のファイルも読むよう 1 文を添えた（F7 は feature-dev・軽量フローに処理を渡して start に戻らない）。existing-work.md を言い換えている 2 本には SSoT pin を置き、`/start` の command の「SKILL.md の F2.5・F7」は Feature ブランチモードのファイルを指すように直した

## [1.19.16] - 2026-11-24

### Fixed

- **subagent の compaction では inject-rules.sh が黙るようにした**（GitHub issue #486）。subagent が compaction したときも SessionStart（source: compact）と PostCompact の hook は `agent_id` 付きで走る（CC 2.1.323 で `agent_id` / `agent_type` が渡るようになった）。stdin に空でない `agent_id` の値があれば、main 向けの規約・knowledge・放置 Issue を出さずに終える

## [1.19.15] - 2026-11-22

### Changed

- start の軽量フロー（`references/lightweight-flow.md`）の、code-review の review-guide-format.md「変異テストの提案」への SSoT pin を打ち直した（GitHub issue #505・#444）。正本が、文字列の中にだけある分岐を「要るか」に数えないことと、回すかの決め方を呼び出し元ごとに書き分けたこと（feature-dev は聞かずに回す）を足した。この skill の手順（回すかを聞く）は変えていない

## [1.19.14] - 2026-11-21

### Changed

- **start の Context Recovery の 3 agent（doc-resolver / code-context / linear-sync）を、spawn で `model: "opus"` に上書きせず、frontmatter どおり `sonnet` / `effort: medium` で起動するようにした**（GitHub issue #516）。`context-agents.md` が「`model: "opus"` を明示指定して起動」と書き、3 つの frontmatter（どれも `sonnet`）と食い違っていた。3 つとも参照を辿って状態を集めるだけの探索・収集の層で、repo のルーティング表でも `sonnet` に当たる（2026-11-21 決定）

## [1.19.13] - 2026-11-20

### Fixed

- **discover の並列スキャンと doc-sync の xhigh / max の探索 agent を、`model: sonnet` に加えて `effort: medium` で起動するようにした**（GitHub issue #483）。どちらも agent frontmatter を持たず skill 本文から起動するので、spawn で指定しないと effort の書き場所が無い。Claude Code 2.1.317 から、main と別のモデルで動く sub は session の effort を継がず、そのモデルに保存された effort か既定値で動く。収集の層なので実行時 effort には連動させない

## [1.19.12] - 2026-11-20

### Changed

- **code-context / doc-resolver / linear-sync の 3 agent を、ユーザー・プロジェクト・ローカルの CLAUDE.md を読まずに起動するようにした**（GitHub issue #484）。frontmatter に `omitClaudeMd: true`（Claude Code 2.1.271 以降）を付けた。3 つとも Issue ファイル・git の状態・リンク先の文書・Linear の Issue を読んで返すだけで、規約を読まなくても仕事ができる。起動のたびに CLAUDE.md（大きい repo では 60 KB 近い）を sub の context に入れていた分が減る。ユーザーの CLAUDE.md の出力言語の指定も届かなくなるので、3 agent の本文と start の `context-agents.md` に「出力は日本語で書く」を足した。start の Context Recovery の手順にも、3 つを agent 定義（subagent_type `issue-workflow:<名前>`）で起動すると書いた（`omitClaudeMd` は定義で起動したときにだけ効く。これまで定義での起動を明記していたのは linear-sync だけだった）。コードを検証する discover-verifier には付けない（プロジェクトの規約を読む必要がある）

## [1.19.11] - 2026-11-19

### Fixed

- **doc-sync が、比べた base を応答の `DOC_SYNC_BASE=` の行に出すようにした**（GitHub issue #463）。`--base` を省いて呼ばれると、main 以外から切ったブランチでは見る範囲が親ブランチの変更まで広がりうるので、呼び出し元が気づけるようにする。文書が無い・差分が無いで早く終わる回も出す
- **軽量フローの Step 8 は、Step 6 の git-commit-helper が回した doc-sync の `DOC_SYNC_BASE=` が Step 4 の `base_branch=` と違えば、その結果を使わずに回し直すようにした**（GitHub issue #463）。Step 5.5 で `--base` を付けられなかった回は、使った base を報告に残す
- **issue-maintain の文書整合ガードも、このセッションの self-review の `base_branch=` を doc-sync に `--base` で渡すようにした**（GitHub issue #463）。渡せなかった回は、doc-sync が使った base を最終レポートに 1 行載せる

## [1.19.10] - 2026-11-18

### Fixed

- **空の knowledge index を持つ slug があると、SessionStart の注入が上限を超えていたのを直した**（GitHub issue #454）。`inject-budget.py` の `partial_section` は、index が空だと予算を見ないまま見出しを返していた。空の index は空を返すようにし、入りきらない空の index の slug は省略の案内に件数 0 で載せる（注入から外すと、knowledge のファイルがあっても黙って消える）。直すと、案内も入らない予算の早期 return は通常の経路と同じ出力になるので消した

## [1.19.9] - 2026-11-18

### Fixed

- **軽量フローで CI が赤くなり修正を入れた回に、doc-sync が Step 6 と Step 8 で二重に回らないようにした**（GitHub issue #450）。dev-workflow の git-commit-helper が、回した証拠の後にコードを変えた回は doc-sync を回すようになったので、Step 6 で `DOC_SYNC_RESULT=` の行が出た回はその結果を Step 8 で記録するだけにし、出なかった回（dev-workflow が無効・古い版など）だけ Step 8 で回す

## [1.19.8] - 2026-11-13

### Changed

- `hooks/scripts/inject-budget.py` の 1 行に、変異テストで等価と確かめた理由を `# mutation-ok:` で添えた（GitHub #441）。挙動は変わらない

## [1.19.7] - 2026-11-09

### Changed

- **scope_size の上限と判定を `scripts/scope-size.py` 1 本に寄せた**（GitHub #425）。これまでは hook（`check-scope-size.sh`。上限 3/7/15 を超えたら警告）・issue-maintain（`detection-guards.md`。5/8/16 以上で警告）・retrospective（small 5 以上・medium 8 以上で膨張、medium 3 以下・large 5 以下で過大見積もり）と散文 3 か所が別々の値で書いていた。そのため同じ Issue（small・タスク 4 個）が、hook では警告され、issue-maintain では警告されず、retrospective では「適正」になっていた。判定は上限 small 3 / medium 7 / large 15 に揃える（2026-11-09 決定）。超過は件数が上限を超えたとき、過大見積もりは 1 つ小さいサイズの上限を超えないとき（medium は 3 件まで、large は 7 件まで。large は従来の 5 件までから変わる）、推奨サイズは件数が収まる最小のサイズで、large も超えたら分割。`check --basis all|done` が `verdict=over|under|ok|skip` と `recommended=` を出し、hook と issue-maintain は all（全件）で over だけを、retrospective は done（完了した `[x]`）で over / under を使う。数え方は hook と同じ規則（`## 進捗` に項目があればその節、無ければ `## 完了条件`。足し合わせない。項目の括弧の中は半角スペースか x / X で、帯の mod と同じ）。チェックリストが 1 件も無い Issue は `verdict=skip`（`reason=no_tasks`）にし、retrospective の過大見積もりに数えない。issue-maintain と retrospective は LLM が数えず、スクリプトの出力を読む。project-rules・issue-create・README・retrospective のレポート雛形は値を書き写さず、スクリプトを指す（上限は `scope-size.py limits`）。帯の mod（`hooks/issue-band-lib.ts`）は python を呼べないので上限の値・数え方・超過判定を複製したままにし、上限の値はテストがスクリプトの出力と突き合わせ、数え方と超過判定は手で期待値を書いた共有 fixture（`.claude-plugin/scripts/tests/mods/issue-workflow/tests/scope-size-cases.ts`）を両方の実装に通して突き合わせる

### Fixed

- **テンプレートから作った Issue で、scope_size の超過警告が出ていなかった**（GitHub #425）。テンプレートの frontmatter は `scope_size: small            # 必須。…` と行末に注釈を持つが、hook の awk は注釈を外さずに読み、不明な値として黙っていた。`scope-size.py` は値の行末の ` # 注釈` と囲みの引用符を外し、先頭の BOM も外して読む（帯の mod と同じ読み方）
- **CRLF 改行の Issue ファイルで、帯の mod が frontmatter とタイトルを読めず、scope_size の超過を出していなかった**（GitHub #425）。mod は行を `\n` だけで分けていたため、行末に `\r` が残っていた。そのせいで frontmatter のキーの正規表現が一致しなかった。`\r\n` でも分けるようにした。python の判定も行を `\n` と `\r\n` だけで分ける（以前の `splitlines()` は単独の `\r`・U+2028 などでも分けていた）。共有 fixture に CRLF と U+2028 のケースを足した

## [1.19.6] - 2026-11-08

### Fixed

- **SessionStart / PostCompact の注入が knowledge の index を上限なしに出し、10,000 字を超えると規約ごと切り詰められていた**（GitHub #424）。Claude Code は hook の stdout を 10,000 字で打ち切り、Claude には先頭 2,000 字のプレビューしか渡さない。そのため超えた回は、規約の後半（Knowledge の活用・日程計算・作業フロー・writing-polish 必須）も knowledge も届かなかった。規約の本文（3,601 字）と合わせると、index が 6,000 字ほどになると超える（手元の実例では 9,871 字の index がある）。`inject-rules.sh` は出力全体を 9,500 字に収める（新しい `hooks/scripts/inject-budget.py`）。500 字は JS の UTF-16 長と `len` の差に取った余裕。入れる順は、規約の全文（必ず入れる）→ 放置 Issue → knowledge の index で、index は slug ごと・行ごとに残りへ入る分だけ出す。入りきらなかった分は「index の残り N 件は注入の上限で省いた。`/knowledge` で一覧を見る」に置き換え、丸ごと入らない slug は名前と件数を並べる（`bbb（3 件）`）。規約が上限に近く案内も入らない回は、上限を超えてもこの案内だけは出す（knowledge が黙って消える型に戻さない）。字数は `len`（コードポイント数）で数え、バイト数では数えない。`python3` が無い・起動に失敗する環境（CLT の無い macOS のスタブ・pyenv の shim・3.6 以前）と、index を読めなかった回は、index を出さずに `/knowledge` への案内だけを出す（規約と放置 Issue は出す。起動の失敗を `set -e` の ERR trap に任せると、規約ごと 0 バイトになる）。出す順（規約 → knowledge → 放置 Issue）は変えていない

## [1.19.5] - 2026-11-08

### Fixed

- **check-deps.sh の他プラグインの有効判定を、同梱の `scripts/plugin-enabled.sh` に寄せた**（GitHub issue #423）。`false` で無効化したものを導入済みと誤らず、project / local の settings だけで有効化したものを未導入と鳴らさない。WARN は「未導入か無効です」になる

## [1.19.4] - 2026-11-08

### Fixed

- **maintain 系が、git から戻せるかを確かめずに完了 Issue を削除していた**（GitHub #422）。issue-maintain・maintain・linear-maintain は「Issue ファイルは git 管理下のため復元できる」を前提に、承認なしで完了 Issue を削除・圧縮していた。しかし DATA_DIR を gitignore や `.git/info/exclude` で外している repo では、消したファイルを git から戻せない。判定と削除を `scripts/issue-files.py` に寄せ、3 スキルが同じものを呼ぶ。`check` はファイルの親 dir で git を叩き、`tracked`（追跡下で HEAD と一致）/ `dirty`（追跡下だが未コミットの変更がある）/ `untracked` を返す。`dirty` を分けるのは、書き換えるとコミットしていない内容がどこにも残らないため。`backup` は最初の書き換え（last_active・status の更新、圧縮・統合など）の前に呼び、`tracked` でないファイルの書き換え前の内容を `{DATA_DIR}/{slug}/archive/` に複製する。issue-maintain の処理フローの、最初の書き換えの前に 1.8 として足し、maintain 5b・linear-maintain 6b の手順と linear-maintain の status 同期にも入れた。`retire` は HEAD に版があるファイルを削除し（dirty でも削除する。この実行より前の内容は HEAD か控えに残る / 2026-11-08 決定）、HEAD に版の無いファイル（追跡外・add しただけ）は削除せず archive/ へ移す。退避先は省くとファイルの親の親の `archive/` になる。archive/ に同じ名前があれば名前に日時を付け、上書きしない。ファイル名は literal の pathspec として渡す（glob 文字を含む名前が別のファイルに一致しないように）。レポートの「git 管理下のため復元可能」は `deleted=` を返したファイルにだけ書き、maintain と linear-maintain のレポート雛形は「削除提案」の列を「片付け」（削除 / 退避先）に替えた。メインのチェックアウトへの Edit / Write を止められた回（隔離された worktree のセッション）は、retire も backup も呼ばず「DATA_DIR に未反映」に並べる（Bash で書くと回り込みになる）。セッションの題を付ける hook（`set-session-title.sh`）は Issue ファイルを `issues/` の下だけで探す（archive/ の同じ名前の控えを掴まないように）

## [1.19.3] - 2026-11-08

### Fixed

- **隔離された worktree のセッションがメインのチェックアウトの Issue ファイルを書けないときの進め方が無かった**（GitHub #410）。Phase 0 が worktree からメインのチェックアウトのデータ dir へ fallback した回、その下への Edit / Write は Claude Code に止められることがある（2026-11-07〜08 に並列の作業 4 件で起きた）。手順が無いため、Bash の `sed` で書こうとして auto mode に隔離の回り込みとみなされた回もあった。backend-detect の 2 に「止められたら回り込まず、その回のメイン側への書き込みはそれ以上試さず、書けなかった項目を最終報告の『DATA_DIR に未反映』に並べて残りの手順を進める（反映は worktree の外のセッションで行う）」を足し、正本と 10 スキルの複製を揃えた。採番（`counter.txt`）か Issue・follow-up ファイルの新規作成が止められた回だけは、止められた時点で後続へ進まずに終える（進むと外のセッションが同じ番号を採る。start の F4 も issue-create が起票できずに終えたら先へ進まない）。先に検出して書き換えを飛ばす案は採らない（隔離なしの worktree では書ける実例があり、先に飛ばすと書けるセッションでも書かなくなる / 2026-11-08 決定）。start の F3.2・F6（status を backlog のまま報告）、branch-setup.md の 5、軽量フローの Step 8（Issue ファイルへの書き込みだけを飛ばし、doc-sync の回し直しとコミットは通す）、常時注入の project-rules.md、README の worktree の節にも同じ扱いを書いた。issue-maintain は、メイン側への書き込みを止められた回に `sync-claude-to-main.py`（worktree の `.claude/` をメインへ写す）を走らせない（Bash で写すと回り込みになる）。軽量フローの Step 8 は、止められた回に `/issue-maintain` へ委譲しない（`doc-sync:` の行が書けず、文書整合ガードがもう一度回るため）

## [1.19.2] - 2026-11-07

### Fixed

- **follow-up の promote でブランチ作成を「スキップ」すると、書いた Issue ファイルの置き場所を伝えていなかった**（GitHub #398）。promote は自前の「作成する / スキップ」を出し、worktree に分ける選択肢も、「スキップ」を選んだ回の案内（#392 で issue-create に入れたもの）も無かった。P5 の step 8 を外し、P6 で follow-up ファイルを書き換えた後の P6.5 で branch-setup.md の手順に従う（今のチェックアウトで切る / worktree に作って移る / スキップ）。worktree へ写す・案内するファイルは Issue ファイル・`counter.txt`・follow-up ファイル。branch-setup.md は冒頭と 0 の type の対応（`idea → feat`）に follow-up を足した。follow-up の allowed-tools に `EnterWorktree` を足した

## [1.19.1] - 2026-11-07

### Fixed

- **ブランチ作成で「スキップ」を選んだ回に、書いた Issue ファイルがそのチェックアウトにしか無いことを伝えていなかった**（GitHub #392）。`{DATA_DIR}` を git で追跡している repo で、後から既定ブランチから切った worktree へ移ると、issue-create が作った Issue ファイルがそこに無く、`counter.txt` は古い版のままになる。branch-setup.md の 2 で「スキップ」を選んだ回は、この skill が作った・書き換えたファイルを絶対パスで挙げ、worktree の同じパスへ写してそのブランチでコミットするよう伝える（今のチェックアウトで切るなら写さなくてよい）。gitignore している repo では案内しない（移った先の skill はメインのチェックアウトのデータ dir を読む）。start から「スキップ」した回も、Phase F3.2 で先に書き換えた Issue ファイルがあれば同じ案内を出す（既存の作業が無い `none` の回。書き換えを F7 の締めまで後回しにする回は対象外）

## [1.19.0] - 2026-11-07

### Changed

- **doc-sync は、コードの変更で更新が要る文書とコメントを承認を取らずに直すようにした**（2026-11-07 決定）。直した箇所と残った指摘を一覧で報告し、直した分は作業ツリーの変更として残す（git で戻せる）。直さずに残すのは「実装を直す」指摘・doc-checks の検出・`--report-only` の回。結果に `DOC_SYNC_FIXED=<直した件数>` を足した。承認を取らずに進むので、`.claude/doc-checks.sh` 自体が変更に入っている回は確認を出さずに回さない
- 軽量フローの Step 5.5 と Step 8 は `DOC_SYNC_FIXED=` で分岐し、直した文書を Step 2 の検証に通してコミットに含める
- issue-maintain の文書整合ガードは `--report-only` を外して呼ぶ。completed にするときに直した文書は未コミットのまま残るので、最終レポートの冒頭で直したファイルを列挙する

## [1.18.0] - 2026-11-06

### Added

- **doc-sync を追加した**（GitHub issue #365）。diff・Issue ファイル・セッションで決めたことを入力に、repo の文書（仕様書・規約・ADR）とコードコメントの食い違い（文書↔実装・コメント↔実装・文書↔コメント）と、決めたことが文書に入っていない箇所を、文書の行を引いて一覧にする。旧の振る舞いを出典付きで書いた節は書き換えず、新しく決めたことの節に足す案にする。repo が `.claude/doc-checks.sh` を置いていれば文書の機械チェックとして回す。出すのは一覧と直し方の案までで、書き換えは承認した分だけ。文書を持たない repo では何もしない。文書の所在は `scripts/lib/doc_locate.py`（正本 `.claude-plugin/lib/doc_locate.py` の byte 一致の複製）、照合の規則は code-review の spec-compliance と同じ DOC-SYNC 区間（正本 `.claude-plugin/lib/doc-sync-rule.md`）
  - blocker: 独立した起動語（「仕様書とコードコメントの整合性を確認」）で単独に回し、軽量フローと issue-maintain の 2 か所から Skill tool で呼ぶ必要がある。code-review の spec-compliance はプラグイン間依存の禁止で呼べず、多体レビューの 1 観点なので承認付きで文書を直す形にならない
  - fallback: doc-sync が無い環境では、code-review の self-review が spec-compliance で同じ規則（決定の未反映・同じ節の古い説明）を見る
- **軽量フローに Step 5.5（文書整合）を足した**。読み合わせの後・コミットの前に doc-sync を回し、Step 8 で更新履歴に `doc-sync: <結果>` を残す。Step 7 で CI を直した回だけ、completed に移す前にもう一度回す
- **issue-maintain に文書整合ガードを足した**。completed に遷移する前に doc-sync を `--report-only` で回し、指摘を最終レポートに列挙する（止めない）。更新履歴に `doc-sync:` があれば省く。この経路では `.claude/doc-checks.sh` を回さない（承認を取らずに repo のスクリプトを走らせないため。回すなら `/doc-sync` を単独で回す）

## [1.17.3] - 2026-11-05

### Fixed

- **start が backlog の Issue に着手しても `status` を in-progress に変えていなかった**。discover の起票と issue-create の `--create-only` は Issue を `status: backlog` で書き、着手を start に任せているが、start はどこでも status を書き換えていなかった。着手した後もダッシュボード（Phase D2）の in-progress の一覧と放置検知から漏れ、D4 が「古い backlog から着手しますか？」と勧め続けた。Feature ブランチモードに Phase F3.2（着手の記録）を足し、Issue ファイルが `status: backlog` で、着手しない回（`WORK_STATE` が `closed` / `detached` / `prunable`）でなければ、`status` を `in-progress` に、`last_active` を今日に書き換える。F7 は feature-dev・軽量フローに処理を渡して start に戻らないので、F7 より前に置いた。`{DATA_DIR}` を git で追跡している repo で F7 で既存のブランチへ移る回（`WORK_STATE` が `branch`、ブランチだけの候補を選んだ `fresh`）だけは後回しにし、F7 の締め（feature-dev・軽量フローを起動する直前、どちらも起動しない回は F7 を終える時点）で 1 回だけ書き換える（先に書き換えると、ブランチ側の Issue ファイルを古い版で上書きするか、未コミットの変更が `git switch` を止めるため）。書き換えるのは、ブランチへ移った回は移った先、ブランチだけの候補へ移らなかった回は今のチェックアウトの Issue ファイル。作業のあるブランチへ移らなかった回は書き換えず、移った後に /start し直すよう案内する。`detached` を F7 で決め直した回も、決め直した後に書き換える。backlog 以外の status は書き換えない。linear backend でも書くのはローカルの Issue ファイルだけ。書き換えに使う Edit を start の allowed-tools（SKILL.md と command）に足した（GitHub #364）

## [1.17.2] - 2026-11-03

### Fixed

- **issue-create の `--create-only` で、入力の確認（スラッグ・Linear の Issue ID・タイトルと概要）でやめた回に `起票せずに終えた: {理由}` が出なかった**。SKILL.md の引数の節が 2 行目を出す回を Phase 0・0.7・2・6 に限っていたので、それ以外の Phase でやめた回は終わりの行が無く、頼んだ側が版が古いと取り違えた。Issue ファイルを書き込まずに終えた回は、どの Phase でやめても 2 行目を出すと書き直した（command 側の「書き込まずに終えたとき」と揃えた）。中止の手順を持つ Phase 0（backend が決まらない）・Phase 0.7（中断）・Phase 2（プロジェクトが無い）にも、その場で 2 行目を出すと書いた。BACKEND=local で採番の後にやめた回は、理由に `（{ISSUE-ID} は欠番）` を添える
- **`--create-only` で Phase 6 の返答を受けて生成し直す手順の抜けを直した**。type が変わったときに frontmatter の `type` と `scope_size` を直さず、タイトル・概要が変わったときに Phase 5.4 の既存実装の確認をやり直していなかった。type とタイトル・概要の両方が変わった回と、それ以外の直し（scope_size・関連リンク・文言）の扱いも書いた

## [1.17.1] - 2026-11-03

### Changed

- **軽量フローの「self-review の 1.4 で重複レビューを聞かれたら」の注記の理由を直した**（挙動の変更なし）。code-review が重複検出に `--skill` を足し、読み合わせで直した後の回し直しでは確認が出なくなったので、「変更ファイルの集合が前回と同じなので出る」は成り立たない。出るのは別の skill の記録と一致したときなどだと書き直した

## [1.17.0] - 2026-11-02

### Added

- **issue-create に `--create-only` を足した**。Issue ファイルを書き込んだら、作ったファイルのパスを報告して終える。
  ブランチ作成・feature-dev 連携・次のアクションの案内・spec の選択には進まない。最後に `起票だけで終えた: {ISSUE-ID} {パス}`
  の 1 行を出し、書き込まずに終えた回は `起票せずに終えた: {理由}` を出す。どちらも出なければ、頼んだ側は引数が効かなかった
  （issue-workflow が古い）と分かる。別のセッションが段取りを持っていて、起票だけを頼む回のための引数（project-hub の
  repo hub が、lead に hub のセッションで起票してもらうときに使う。`.claude/designs/20261102-project-hub-repo-hub.md`）。
  Issue は `status: backlog` で書く（着手までの間に放置検知に掛からない。着手は start で行う）。承認は Phase 6 の 1 回だけにし、
  テンプレートの選択・Linear のコメントの採否・既存実装が見つかったときの続行は聞かずに Phase 6 の提示に並べる。
  入力が足りないときの確認（Linear MCP が使えない・スラッグやタイトルが決まらない など）は残す。付けない回の挙動は変えない

## [1.16.1] - 2026-10-31

### Changed

- **discover / start の agent 起動から `run_in_background: false` の指示を外し、全 agent の結果が届くまで次へ進まないと
  書いた**（GitHub issue #347）。CC 2.1.302 から Agent は常に background で走り、指定は効かない。start の「逐次起動は
  待ち時間が倍になる」も、非同期起動では成り立たないので「main の往復が増える」に直した

## [1.16.0] - 2026-10-30

### Added

- **軽量フローの Step 1 で、変更方針と一緒に「従う規約」を出すようにした**（GitHub issue #340）。方針を書く前に、
  作業リポジトリの規約のうち変更に関わるものを読み、方針がどれに従うかを 1〜2 行で書く。探す先は、触るファイルの
  階層から repo のルートまでの CLAUDE.md / AGENTS.md とそれらが挙げる文書・CONTRIBUTING・各階層の `docs/` の規約の
  文書・`.claude/rules/`（サブディレクトリの CLAUDE.md は配下のファイルを読むまで読み込まれないので、自分で開く）。
  見つからなければ「規約なし（探した先: …）」と書く。軽量フローには既存パターンを探す phase が無く、規約を読まずに
  方針を立てた結果、読み合わせまで規約違反に気づかなかった回があった

## [1.15.0] - 2026-10-27

### Changed

- **軽量フローの Step 5（読み合わせ）で、ガイドを表示するかを聞くようにした**。読み合わせ自体は `CR=1` なら必須のまま。
  「表示しない」を選んだ回は `code-review:review-guide` に `--hide-guide` を付け、同じ工程を表示せずに通して締めだけを受け取る

## [1.14.0] - 2026-10-27

### Added

- **issue-maintain: worktree の中で Issue を completed / canceled にしたら、`.claude/` の git 未追跡のファイルをメインのチェックアウトへ写す**（`scripts/sync-claude-to-main.py`）。
  `.claude/` を gitignore している repo では、worktree で書いた knowledge・follow-up・journal などがブランチに乗らず、worktree を消すと失われていた。
  メインに無ければ写し、`.jsonl` はメインに無い行だけを足す。内容が違えば mtime の新しい側を残し、上書きしたメインの版は git dir の下に残す。
  `session-context.md`・`settings.local.json`・`worktrees/` 配下・symlink・メインで追跡しているパスは写さない。結果は最終レポートに載せる。teardown を選ぶかに関わらず実行する

## [1.13.1] - 2026-10-21

### Changed

- **start: 引数で「新規タスク」と書いても、その Issue の既存の作業が見つかれば、進め方の選択 UI を出さずブランチも作らずに続きとして扱う**（GitHub issue #305 の完了条件「既存のコミットがあるのに、新規として着手の選択 UI とブランチ作成に進まない」）。
  判定行には「続き（引数は新規）」と書き、進捗が未記入なら `/issue-maintain` を案内する。
  既存の作業が無ければ従来どおり必ず選択 UI を出す。
  既存を捨てて新しく始めたいと言われたら、候補を結び付ける手がかり（`matched=`）ごとに外し方を案内する（ブランチ・worktree・session-context はこちらで消さない）。
  description（command と SKILL.md）も対で直した

### Fixed

- start: F2.5 が `detached` / `closed` / `prunable` と判定した回は、Phase CTX が `.claude/session-context.md` を書かない。
  書くと、同じ detached HEAD の worktree で次に `/start` した回にそこが `current=1` の候補になり、`detached` の歯止めが 1 回目の `/start` でしか効かなかった（GitHub issue #305）

## [1.13.0] - 2026-10-21

### Added

- **start が、新規か続きかを別の worktree とブランチまで見て判定する**（GitHub issue #305）。
  新設の Phase F2.5 が `scripts/branch-setup.sh existing <ISSUE-ID>` で候補を探す（Issue ID を含むローカル / origin のブランチ、それを checkout している worktree、`.claude/worktrees/<ID>`、detached HEAD の worktree の session-context）。
  今いるチェックアウトが候補ならそこに残り、ブランチ名か path で結び付いた別の worktree に作業があればそこへ移る（新しいブランチも worktree も作らない）。
  判定の結果と根拠は報告の先頭に 1 行で出る。
  Issue が completed / canceled の回（closed）、作業が session-context だけで結び付いた detached HEAD の worktree にある回（detached）、ディレクトリを消した worktree の登録が残っている回（prunable）は、移動もブランチ作成もせずに報告・案内する。
  表・選ぶ順・判定行の書式は `skills/start/references/existing-work.md`
- `branch-setup.sh worktrees` を足した。
  ダッシュボード（D2）の「worktree で作業中」は、この出力（Issue ID を含むブランチを checkout している linked worktree）を表示する
- **軽量フローに「動作確認」の Step を足し、8 Step にした**（GitHub issue #306）。
  dev-workflow が有効なら `dev-workflow:ui-verify` を `verify --caller=lightweight-flow` で毎回呼び、結果の `UI_VERIFY_*` の行で分岐する（画面に影響するかは ui-verify が判定する）。
  使える基盤が無かった回（`UI_VERIFY_BROWSER=none`）と dev-workflow が無効な回は手動の手順に回し、基盤を選ぶ前に止まった回（`unselected`）は理由を残して進む。
  Step 3 の後に入った画面の変更は「動作確認を通していない」と報告に残す
- **軽量フローの読み合わせの締めにある `変異テスト:` の行を読むようにした**（GitHub issue #307）。
  `提案する` の回だけ回すかを通常のメッセージで聞き（`AskUserQuestion` にしない）、承認されたときだけ回す。
  結果は 生存 N 件 / 一部未実行 / 未計測 / 判定不能 の 4 区分で報告し、途中で止まった回は元に戻るまでコミットへ進まない。
  道具が残した出力ファイルはコミットに混ぜない。
  この手順には正本（code-review の review-guide-format.md「変異テストの提案」）への SSoT pin を張った

### Changed

- start の F7 は、新規か続きかを今の HEAD のコミット数ではなく F2.5 の判定で分ける。
  引数が「新規」でも既存の作業があれば、進め方の確認は出すがブランチは作らない
- `branch-setup.sh existing` が報告する数（既定ブランチに無いコミット・未コミットの変更）は、origin/<既定> のコミットも除き、`.claude/` 配下の未追跡と worktree の作成時に写した `.env*` を数えない。
  git が失敗した値は `-` を出し、作業ありとして扱う。
  F6 で Git 状態と数が違うときは、どの判定でも判定行を正とする
- Code Context agent は、git とソースファイルを作業しているチェックアウト（`{WORK_DIR}`）で読む
- session-context.md の consumers に issue-workflow を足した（branch-setup.sh existing と issue-band が読む）
- `_requirements` と check-deps の dev-workflow の説明に、軽量フローの動作確認（ui-verify）を足した

### Fixed

- **`branch-setup.sh worktree` が、別の path の worktree（メインのチェックアウトを含む）で checkout 済みのブランチを指定されると `git worktree add` の失敗で止まっていた**。
  その worktree を返す（`created=0`。
  `.env*` の複製と依存のインストールの行は出さない）。
  origin にだけあるブランチは、既定ブランチから同名で切り直さずに追跡して取り出す
- `branch-setup.sh worktree` が、`.claude/worktrees/<名前>` にある別のブランチ（または detached HEAD）の worktree を、頼まれたブランチ名で `created=0` として返していた。
  exit 1 で止める。
  ディレクトリを消した worktree の登録が残っているブランチ・パスも、何も書き換えずに exit 1 で止め、`git worktree prune` を案内する（locked な登録は unlock、detached HEAD の登録はコミットの退避を先に案内する）

## [1.12.1] - 2026-10-19

### Fixed

- **軽量フローの Step 5 が command の `dev-workflow:commit` を起動していた**。command 名と skill 名が違うので返るのは
  command 本文で、git-commit-helper の SKILL.md には届かない。`dev-workflow:git-commit-helper` を skill として直接起動し、
  self-review の「このまま」や review-guide の `次の一手: コミットへ` に従う回も `git commit` を直接打たずにこの skill を通す

## [1.12.0] - 2026-10-19

### Changed

- **軽量フローの Step 4 で、締めの `次の一手:` が `決定的な検証` なら self-review を回し直さず Step 2（検証）だけを通す**
  （GitHub issue #304）。review-guide が、読み合わせの変更は挙動を変えず解説で確かめ済みと判断した回にあたる。
  self-review を外した理由は報告に 1 行残す。それ以外は従来どおり Step 2 と Step 3 をもう一度通す

## [1.11.2] - 2026-10-18

### Fixed

- **`plugin-enabled.sh` が、submodule・`--separate-git-dir`・git 2.31 未満で project の settings を読み落としていた**。
  `CLAUDE_PROJECT_DIR` が無いときに git の共通 dir の親を project にしていたが、submodule では `.git/modules` を指し、
  古い git は `--path-format` を知らずにフラグをそのまま出力して exit 0 するので project が空になっていた。共通 dir が
  `<dir>/.git` のときだけその `<dir>` を使い、それ以外は作業ツリーの直下（git の外なら cwd）を使う
- 判定を「有効か」に変えた箇所の説明に残っていた「未導入」の言い回し（issue-create の spec の dormant 判定・
  issue-design の bdd-spec・start の委譲先・軽量フローの見出し）を「有効でない（無効か未導入）」に揃えた

## [1.11.1] - 2026-10-18

### Fixed

- **他プラグインの導入判定が、無効化したプラグインを有効と誤り、project / local だけで有効化したものを取りこぼしていた**。
  start の F7・軽量フロー・issue-create・issue-design・discover・follow-up・retrospective・issue-maintain の
  writing-polish 連携の 14 か所が、`~/.claude/settings.json` にキーがあるかだけを見ていた。`scripts/plugin-enabled.sh`
  （正本 `.claude-plugin/lib/plugin-enabled.sh` の byte 一致の複製）に寄せ、user → project → local の settings の
  明示値で判定する（後に読んだファイルが勝つ。Claude Code の settings の優先順位と同じ向き）。判定値は echo して
  出力から読む形にした — 以前の書き方は値を出力しておらず、Bash の状態は呼び出しをまたいで残らないので、
  判定の結果をモデルが読み取れなかった。issue-maintain の dev-workflow の判定（3 ファイルの OR で `false` を
  無視していた）も同じスクリプトにした。SessionStart の未インストール警告（`hooks/scripts/check-deps.sh`）は、
  警告の意味が「未インストール」なのでキーの有無のまま。project の場所は、`CLAUDE_PROJECT_DIR` が無ければ git の
  共通 dir の親（メインのチェックアウト）にする — 軽量フローで worktree に移った後も local の settings を読むため。
  writing-polish 連携などの前置きの「インストールされていれば必ず実行する」も「有効なら必ず実行する。無効か未導入のときだけ skip」に揃えた

## [1.11.0] - 2026-10-18

### Added

- **start の軽量フローに「Step 4: 読み合わせ」を入れた**（7 Step になった）。self-review の修正方針まで済んでから
  `code-review:review-guide` を `--base <self-review の base> --walkthrough` で呼び、精読を 1 件ずつ利用者と読み合わせる
  （進め方は review-guide 側の手順。ここには複製しない）。締めの `self-review 以降の変更:` が `あり` なら検証と
  self-review をもう一度通してからコミットへ進む（引数は base だけで `--focus` / `--rereview` / `--embed` を付けない。
  読み合わせの修正は前回の指摘への対応ではないため）。読み合わせはフロー中 1 回だけで、CI が赤くて戻った回は通らない。
  code-review が無い・review-guide が `--walkthrough` を知らない版では skip するか、修正を入れたかで同じ分岐にする。
  これまでは self-review の直後にコミットへ進み、読み合わせを挟むには毎回手で指示していた

## [1.10.1] - 2026-10-15

### Changed

- **issue-create が feature の実装規模（`scope_size`）を聞かずに決めるようにした**。以前は feature のときだけ
  AskUserQuestion で small / medium / large を聞いていたが、回答はほぼ毎回「任せる」だった。いまは他の type と同じく、
  `## 進捗` に並ぶ見込みのタスク数から自分で決め、値と根拠を 1 行で示す。Phase 5〜5.4 で見積もりが変われば生成時に直す。
  利用者は Phase 6 の承認で直せる
- **issue-create の Phase 5.5（関連ナレッジの検索）で見つかったものを、選ばせずに全部採用するようにした**。以前は
  一覧を出して参照するものを選ばせていたが、ほぼ毎回全部が選ばれていた。いまは全件を「備考」に載せる。
  不要なものは Phase 6 の承認で外せて、feature-dev への引き継ぎには外した後に備考に残ったものを渡す。
  ヒットした ADR は Read して、ぶつかる点があれば従来どおり「備考」に書く。却下記録（`kind: rejected`）も Read し、
  `[却下]` のラベルで並べて、却下した概念と一致すれば「備考」に書く（選ばせていた頃は選んだものを Read して
  見せており、却下理由が目に入るのはその経路だけだった）

### Fixed

- **start の「軽量フロー」に、モデルの切り替え点が無かった**。feature-dev を回せば Phase 5 の承認（設計 → 実装）と
  Phase 6 の前（前の世代の Opus なら止まる）で切り替えを案内するが、軽量フローは feature-dev を通らないので、
  実装もセルフレビューも止まらずに始まっていた。Step 1 は書き始める前に変更方針と切り替えの案内を出して返信を待ち、
  Step 3 は feature-dev の Phase 6 と同じ条件（前の世代かを判定する手がかりの例を含む）で止まるようにした。
  Step 3 の停止はフロー中 1 回だけで、Step 5 で CI が赤くなって Step 2 から戻った回は止まらない

## [1.10.0] - 2026-10-06

### Added

- **start / issue-create がブランチを切るとき、worktree に分けてセッションの作業ディレクトリごと移せるようにした**
  （GitHub issue #280）。今のチェックアウトに未コミットの変更があると、`git checkout -b` で新しいブランチに
  持ち越されるので worktree を推奨する。手順の正本は `references/branch-setup.md`。
  `.claude/worktrees/<Issue ID>` に既定ブランチから作り（今いるブランチの上には積まない）、未追跡の `.env*` を写し、
  lockfile に合わせて依存を入れ、作った直後に `EnterWorktree`（`path` 指定）で移る。worktree を手で作って
  元のチェックアウトに残ったままだと、diff ペインが別の作業の差分を見せ、Bash の cwd・hook・CLAUDE.md も元の
  チェックアウトの値で動いていた
- **worktree の作成を `scripts/branch-setup.sh` に寄せた**。`status`（未コミットの変更の数・worktree の中か・
  メインのチェックアウト）と `worktree`（作成・`.env*` の複製・依存を入れるコマンドの検出）の 2 つ。
  `.claude/worktrees/` が gitignore されていなければ `.git/info/exclude` に足す（`.gitignore` は触らない）

### Changed

- **issue-create のブランチ作成を backend=linear でも行うようにした**。今のブランチ名に Issue ID が含まれない
  ときだけ聞く。start → issue-create → feature-dev と進む linear の流れでは、どこもブランチを作っていなかった
- **backend 検出（スキルの Phase 0 と hook）が、worktree にデータ dir が無いときメインのチェックアウトを見る**ようにした。
  Issue ファイルを gitignore している repo では worktree の中に `.claude/linear` が無く、移った途端に backend が
  「なし」になっていた。worktree にデータ dir があれば（追跡している repo）従来どおりそちらを使う
- **作業中の Issue の帯（mod）も、worktree に無い Issue ファイルをメインのチェックアウトから読む**

## [1.9.0] - 2026-10-05

### Added

- **mod: 作業中の Issue（ID・タイトル・状態・タスクの進み・ブランチ）をプロンプトの上の帯に出す**（`hooks/issue-band.tsx`）。どの Issue の作業中かは `/start` が書く `.claude/session-context.md` で決まるが、今まではテキストの注入でしか見えなかった。session-context のブランチが今のブランチと違えば出さない。scope_size の上限（`check-scope-size.sh` と同じ値）を超えたら帯でも警告する。読むだけで何も書かない

## [1.8.0] - 2026-09-30

### Added

- **日本の祝日込みで営業日を数える `scripts/business-days.py` を足した**。サブコマンドは `count`（営業日数。
  `--exclude-start` / `--exclude-end` で両端の扱いを選ぶ）/ `add`（N 営業日後）/ `holidays`（休日の列挙）/
  `weeks`（週ごとの営業日数）の 4 つ。祝日は祝日法の規則（固定日・ハッピーマンデー・春分と秋分の近似式・
  振替休日・国民の休日）で計算し、五輪による移動のような臨時の祝日だけ例外表で持つ。年次の更新は要らない。
  対応範囲は 2020〜2099 年で、範囲外は推測せず exit 2 で止める。2020〜2027 年は内閣府の公表値と全件一致する
  ことをテストで確かめている
- **注入ルールに「日程・ペースの計算」節を足した**。期日・残り営業日・週ごとのベロシティは暗算せず、このスクリプトで
  数える。暦日で割る・基準日を据え置く・連休の週を通常週として扱う・国民の休日を営業日に数える、の 4 件が
  30 日で起きていた（GitHub issue #255）。ルール中の `{PLUGIN_ROOT}` は `inject-rules.sh` が実パスに置き換える

## [1.7.8] - 2026-09-27

### Changed

- **issue-maintain の references にある Before/After 例を汎用の名前に替えた**（`cleanup-criteria.md` の圧縮例、
  `quality-checklist.md` の完了サブタスク例）。実務の Issue から写したコンポーネント名・変数名・ドメイン語が
  公開リポジトリに残っていた。判定基準の中身は変えていない

## [1.7.7] - 2026-09-26

### Changed

- **start の軽量フロー Step 3 に、self-review の Step 6 レポートを定型のまま出すことを足した**。Step ごとの 1 行報告は
  その後に足すもので、定型の代わりにしない。軽量フロー経由の self-review は 3/3 で定型を 1 行に畳み、指摘件数も
  閾値未満の候補もユーザーに届いていなかった（code-review 側の #250）。self-review の手順は複製しない

## [1.7.6] - 2026-09-25

### Changed

- **Phase 0（backend 検出）の共通手順を正本と同期検査に載せた**。10 スキルに同じ手順が複製されており、片方だけ直すと
  backend の判定がスキルごとに食い違う。正本は repo の `.claude-plugin/lib/backend-detect.md` で、各スキルの
  `BACKEND-DETECT` 区間を `validate_plugin_quality.py` が byte 比較する。手順の中身は変えていない
- **discover の観点 D（テスト欠落）の優先順位付けにだけ git log のホットスポットを使うようにした**。走査範囲は絞らない
  （翻案元: mattpocock/skills の improve-codebase-architecture）

## [1.7.5] - 2026-09-25

### Changed

- **完了条件が何も判定しない 3 つの形を避けるようにした**（discover の起票・template-9sections）: 着手前から真 / 他の
  Issue でしか満たせない / 依頼の言い換え。各条件に「偽だと示す観測」を挙げさせる
- **issue-design の規範に足した**: 出典の無い決定は open に回す。分割した Issue ごとに「何をデモできるか」を問う。
  下準備のリファクタ（prefactor）は先行 Issue にする
- **issue-create の実装済み確認で、同じ概念の別名でも探し、探した場所と語を 1 行で報告するようにした**
  （翻案元: mattpocock/skills の to-tickets / to-spec / triage）

## [1.7.4] - 2026-09-24

### Changed

- **issue-create Phase 5.5 で、Issue の内容が提示した ADR とぶつかるなら備考に明記するようにした**（ADR の id・ぶつかる点・
  見直す理由を 1 行）。issue-design の design-rules にも、既存 ADR とぶつかる決定は id を挙げて明示すると足した

## [1.7.3] - 2026-09-24

### Fixed

- **template-9sections.md に廃止済みの指示が残っていた**。「編集したら両プラグインに同じ内容を反映すること」は
  ミラー規約の廃止（ADR-20260722164106）と linear-workflow の削除で対象が無くなっている。design-rules.md と同じ
  書き方に揃え、「記法固有の要素はここに書かない」だけを残した

## [1.7.2] - 2026-09-24

### Fixed

- **issue-design が、backend の無い repo では新規本文の設計でも init を案内して終了していた**（Phase 0 の共通手順 4）。
  新規本文の設計は `{DATA_DIR}` が無くても成り立つ（knowledge と他 Issue の照合を省くだけ）のに、spec-advisor が backend の無い
  repo でも issue-design を提案するので、案内された先で止まっていた。どちらも無効なら `BACKEND=none` として続け、終了するのは
  Issue ファイルを指定したリライトだけにした（本文を貼り付けたリライトは続ける）。`BACKEND=none` の記法（他 Issue は件名、
  spec.md などは repo ルートからのパス）、bilayer の AI 層を提示前に生成する順序、ファイル化の手順（init → issue-create →
  issue-design を再実行）を足した。全スキル共通の Phase 0 の本文は変えず、例外は見出しの直下に置いた
- design-rules.md の grill 原則 1 で、knowledge を「あれば」調べる形にした（adr と同じ書き方）

## [1.7.1] - 2026-09-24

### Fixed

- **start のダッシュボードが backlog を表示していなかった**（discover は「start ダッシュボードもこの status を集計する」と書いていたが、
  D2 は in-progress しか挙げていなかった）。discover の自動起票はすべて `status: backlog` に入るので、maintain の件数表を除けば表に出る
  経路が無く、自動起票の Issue が 3 か月近く backlog のまま残っていた実例がある。D2 に backlog のあるプロジェクトだけ件数と起票の
  古い順 3 件を出し、D4 に「古い backlog から着手するか、見送るなら maintain で canceled に」を足した。discover の記述を表示内容に合わせた
- start D2 の放置 Issue を「in-progress のうち」と明記した（maintain・SessionStart hook と同じ定義。backlog を放置扱いにしない）

## [1.7.0] - 2026-09-24

### Changed

- **issue-design の grill（design-rules.md ルール5 / Phase 2）の自己解決を、明示的な決定記録が答えている場合に限った**。
  mattpocock/skills の grilling の一般則（`e5932a7`: 事実と決定の分離）の翻案。これまでは「コードで答えられる問いは聞かない」で、コードに前例があるだけの決定まで自分で決めていた。コードの前例は「現時点の方向性」の根拠にして聞く。自動継続した回答と「分からない / 他の人が決める」は確定せず、
  open のままルール4 の確定タイミングを書く。ユーザーの説明とコードの食い違いは該当箇所を示して聞く。正本（feature-dev の
  grill-protocol.md）への SSoT pin を置いた

## [1.6.2] - 2026-09-24

### Changed

- 翻案した箇所に翻案元と MIT の表示を足した（issue-design の design-rules.md ルール 5・6、discover の
  rejected-record.md。いずれも mattpocock/skills 由来。許諾文は repo 直下の NOTICE）。挙動は変わらない

## [1.6.1] - 2026-09-16

### Fixed

- **軽量フローの説明文が正本と矛盾していたのを直した**（v1.6.0 の self-review 指摘）。start SKILL.md の F7
  で「self-review / commit の委譲先も導入済みのときだけ使う」と書いていたが、正本の
  `lightweight-flow.md` は未導入時の手動フォールバックを持ち（CHANGELOG も「未導入なら手動」と明記）、
  「導入済みでないと軽量フローを使えない」と誤読させる齟齬だった。「導入済みなら委譲・未導入なら手動、
  選択肢自体は委譲先の有無に関わらず提示」に修正。

## [1.6.0] - 2026-09-16

### Added

- **start Phase F7 に「軽量フロー」を追加**。feature-dev を実行しなくても、実装 → 検証 → self-review →
  commit → push + CI 確認 → Issue 更新の一連を最後まで通せる第 3 の進め方。手順の正本は
  `skills/start/references/lightweight-flow.md`（選択時のみ Read する progressive disclosure）。
  - 委譲先（code-review:self-review / dev-workflow:commit）は settings.json の導入判定で dormant 分岐し、
    未導入なら手動手順にフォールバック（プラグイン間依存なし）
  - feature-dev 未導入時は AskUserQuestion の選択肢から feature-dev を外す（未導入プラグインを提案肢に出さない）
  - 旧「はい / いいえ」の 2 択を「feature-dev / 軽量フロー / 自分で進める」の 3 択に変更

## [1.5.0] - 2026-09-12

### Added

- **`/start` が `{Issue ID} [今回の意図]` の 2 引数を受け取るようになった**。従来は `$ARGUMENTS` を
  一切参照せず**ブランチ名からしか** Issue ID を取らなかったため、`/start TEAM-123` と打っても
  渡した ID は仕様上どこにも入らず、ブランチが main のままだと Quick Pick モードに落ちていた。
  引数があればブランチ名より優先し、ブランチ未作成でも Feature ブランチモードで読み込む
- **第 2 引数以降を `TASK_INTENT` として分類する**（`new` / `continue` / `auto`）。やることの中身が
  書かれていなければ新規着手（`TEAM-123 新規タスク`）、書かれていれば継続作業
  （`TEAM-123 ログイン画面のバリデーション直す`）。`continue` の文言は Phase F6 の報告で
  「今回のセッションでやること」として再掲し、F3.7 の knowledge 検索キーワードにも加える
- **新規着手なら Phase F7 で feature-dev 起動の確認（AskUserQuestion）を必ず出す**。
  コミット数・`feature_dev_plan:` を理由にスキップしない。「はい」で `Skill` tool から
  `feature-dev:feature-dev` を直接起動する（従来は案内のみで直接実行しない設計だった）。
  これに伴い `allowed-tools` に `AskUserQuestion` を追加した

### Fixed

- **Phase F7 の feature-dev 連携案内がほぼ必ず黙っていたのを直した**。判定が「Issue の進捗が
  プレースホルダのままか」だったが、`issue-create` は起票時に計画・タスクを埋めるので、
  典型的な経路では常に「具体タスク定義済み → スキップ」に落ちていた。`TASK_INTENT = auto`
  （意図の記述なし）の判定を**ブランチ上のコミット数**に変え、未着手（0 件）なら計画の記入有無に
  関わらず確認を出す。実行済み判定は `feature_dev_plan:` frontmatter で行う
- **連携案内の表示位置を整理した**。テキスト案内は Phase F6 報告の冒頭（末尾では knowledge / git /
  Linear 同期を含む長い報告に埋もれる）、AskUserQuestion は報告を出し切った後（選択 UI が出ると
  報告が読めなくなる）

## [1.4.9] - 2026-09-06

### Fixed

- **同名 command の本文に SKILL.md への Read 誘導を置いた**（GitHub issue #219）。command 名と skill 名が
  同名だと `Skill plugin:name` で呼んでも**注入されるのは command 本文**で、SKILL.md には到達しない
  （#206 の本文版）。本文が「X スキルを使って」だけだと model は記憶で手順を再現するか cache を
  `ls | head -1` で掴む — 実測（2026-09-06）では辞書順で旧版を掴み、publish まで丸ごと落ちた。
  `${CLAUDE_PLUGIN_ROOT}` が展開されていない場合の解決先（`installed_plugins.json` の `installPath`）も
  本文に書いた。`validate_plugin_quality.py` の `skill-hop-cmd` が error で強制する。対象: `dashboard` / `follow-up` / `init` / `issue-create` / `issue-design` / `issue-maintain` / `knowledge` / `knowledge-lint` / `linear-maintain` / `maintain` / `retrospective` / `start`

## [1.4.8] - 2026-09-05

### Fixed

- **同名 command の description に `トリガー:` を複製した**（GitHub issue #206）。command 名と skill 名が
  同名だと、スキル選択の一覧に載るのは `commands/*.md` の description だけで **`SKILL.md` 側は
  router に届かない**。`トリガー:` 必須の規約は SKILL.md にだけ掛かっていたので、字面は通るが
  ルーティングには効いていなかった。対象: `dashboard` / `discover` / `follow-up` / `init` / `issue-create` / `issue-design` / `issue-maintain` / `knowledge` / `knowledge-lint` / `linear-maintain` / `maintain` / `retrospective` / `start`。
  - **移動ではなく複製**（SKILL.md 側は残す） — `check_router_trigger_drift` が SKILL.md の
    `トリガー:` を入力にしており、移動するとその機械ガードが沈黙する
  - 引用符なしの description に `トリガー:` を足すと YAML の `key: value` と解釈されて frontmatter が
    壊れるので、二重引用符で囲んだ（既存の書式に揃えた）
  - `validate_plugin_quality.py` が同名ペアの commands 側にも `トリガー:` 必須を error で強制する
    （`[trigger-cmd]`）

## [1.4.7] - 2026-09-02

### Fixed

- **「Linear の Issue をローカルに取り込んで」が `linear-maintain` に流れていたのを直した**
  （GitHub issue #205）。eval `issue-create-linear-import` が 6/6 で fail していた。
  原因は description の僅差ではなく**情報の非対称**だった — **command 名と skill 名が同じとき、
  スキル選択の一覧に載るのは `commands/*.md` の description で、`SKILL.md` の description は
  載らない**（headless の `claude -p` に自分の見えている description を引用させて確認）。
  issue-workflow は 13 スキルすべてが同名なので、`SKILL.md` に書いてあった逐語トリガー
  「Linear の Issue をローカルに取り込む」は**そもそもモデルの視界に無く**、
  `Issue 作成 + ブランチ自動作成`（Linear 要素ゼロ）と
  `Linear MCP と同期してローカルの Issue/プロジェクト管理ファイルを最新化する`
  が比較されていた。勝負になっていなかったので 6/6 という完全な決定性も説明がつく。
  `commands/issue-create.md` / `commands/linear-maintain.md` の description に
  **1 件の新規作成 ↔ 全件の更新**という対比を入れて解いた。`SKILL.md` 側も同じ対比に揃えている
  （router には出ないが、次に読む人が同じ誤診をしないため）

### Added

- eval ケース 2 件（`evals/cases/issue-workflow.yaml`。プラグイン外だが本修正の回帰用）:
  `issue-create-linear-import-natural`（逐語トリガーに依らない汎化の確認）と
  `linear-maintain-bulk`（過剰補正で一括同期まで `issue-create` に流れないことの確認）

## [1.4.6] - 2026-09-02

### Fixed

- **Linear Issue の内容を判断材料にする経路でコメントも取るようにした**（GitHub issue #201）。
  `issue-create` の BACKEND=linear 経路は `get_issue` だけを呼び、description を材料に
  Issue ファイルを生成したうえヒアリングまでスキップしていた。Linear の description は
  起票時のスナップショットで、その後の仕様変更・スコープ削減・保留理由はコメント側に
  積まれるため、本文だけを見ると誤った前提のまま Issue が固定される（本リポジトリの
  CLAUDE.md 「記録から現在の状態を断定しない」と同型）。`list_comments` をセットで呼び、
  本文と食い違う記述は後発のコメント側を採って採用理由を 1 行提示する
- **同期チェックのコメント取得上限を 5 件から 50 件に上げた**（同 issue の 3 点目）。
  `linear-sync` agent は「最終更新日以降の新着コメント」を出すのに最新 5 件しか読んでおらず、
  最終更新から間が空いた Issue で新着を取りこぼしていた（決定がコメント欄の上流に沈む）。
  あわせて、返却が上限に達した回は「読めていない範囲がある」と明示する規約を足した

## [1.4.5] - 2026-08-28

### Fixed

- **doc と実装の乖離を掃引した**（GitHub issue #185）。旧 linear-workflow / indie-workflow の
  死んだ参照の張り替え、README が実装と食い違っていた記述（欠落していた表の行・設定キー・
  引数・エラー文言）の訂正が主な内容。挙動の変更は無い

## [1.4.4] - 2026-08-27

### Fixed

- `check-scope-size.sh` の `jq` 不在 fallback にも `|| true` を付けた（GitHub issue #180）。
  jq 分岐は付与済みだったが grep fallback 側に無く、対象キーを欠く payload で
  ERR trap を踏んで自己判定に到達しなかった（dev-workflow の 5 本と同型）

## [1.4.3] - 2026-08-27

### Fixed

- **hook の自己判定ガードが unreachable だった 3 箇所を直した**（GitHub issue #179）。
  `$(... | grep ...)` に `|| true` が無く、対象キーを欠く payload では grep の exit 1 が
  safe-hook の ERR trap を踏み、**以降を実行せず exit 0** していた。正常系が silent exit 0
  なので、外からは「ガードで黙った」と「途中で死んだ」を区別できない:
  - `on-issue-change.sh` — `file_path` キーが無い payload で自己判定に到達しない。
    FileChanged の payload 形が変われば `issue:completed` の publish ごと黙って止まる
  - `on-knowledge-change.sh` — 同型
  - `set-session-title.sh` — `title:` 行を欠く issue ファイルで Validation に到達しない
    （同ファイルの他 3 箇所は `|| true` 済みで、この 1 行だけ漏れていた）
- **`check-scope-size` が 9 セクションテンプレを数えられなかった**（同 issue）。
  チェックリストを `## 進捗` 節だけで数えていたため、`/issue-design` でリライトした Issue
  （チェックリストは `## 完了条件`）では COUNT=0 になり、**スコープ超過の警告が無言で
  無効化**されていた。`issue-create/SKILL.md` は「スコープサイズは全 type で必須
  （check-scope-size hook のリアルタイム警告の前提）」と宣言しており食い違っていた。
  両節を対象にし、両方あるときは `## 進捗` を優先する（移行途中のファイルで二重に
  数えて誤警告しないため）
- `set-session-title.sh` のヘッダが実在しないイベント名 `SessionTitle` を名乗っていたのを
  実際の配線（`UserPromptSubmit` / `once`）に合わせた

## [1.4.2] - 2026-08-17

### Changed
- 削除された `linear-workflow` / `indie-workflow` への参照を `issue-workflow` に張り替えた（旧 2 プラグインは統合後継への移行完了に伴いリポジトリから削除）

## [1.4.1] - 2026-07-29

### Changed
- doc-resolver agent の tools から未使用の `Grep` を削除（全ステップが Read / Glob に割当済み。宣言の除去のみで挙動は不変）
- knowledge-lint Phase 1 の Issue ファイル `[[name]]` 収集を「Grep（pattern 明示）でマッチ行のみ使う」と明記し、`Grep` 宣言と本文の対応の曖昧さを解消

## [1.4.0] - 2026-07-29

### Added
- **却下記録（`kind: rejected`）機構を追加**（mattpocock/skills の triage `.out-of-scope/` KB を翻案）。人間が「対応しない」と明示判断した提案・課題を knowledge に概念単位・理由付きで永続化し、discover の重複除外（Phase 4 に照合ステップ追加。キーワードでなく概念類似で判定）が参照して再提案を機械的に抑止する。書式・照合基準（概念類似の正例・負例・迷ったら backlog に倒す fail-open）の正本は `discover/references/rejected-record.md`（frontmatter は `status: rejected` 固定 + `rejected: 日付`、鮮度フィールドなし）。書き込み導線は discover Phase 7.5（レポート後のユーザー見送り指示）と maintain の破棄フロー（canceled / dismissed / backlog 破棄、処理 2・3・6・7 共通ルール）。「実装済みだった候補は記録しない」「一時的理由（優先度低下）は却下でなく延期」の汚染防止規定つき。knowledge SKILL の kind 表・一覧表示（concept → source → rejected の 3 段）に登録し、knowledge-lint の適用範囲を明文化（項目 7 は却下記録同士のみ・項目 8 鮮度は対象外 = ADR の append_only 免除と同扱い）。discover の allowed-tools に Edit を追加（却下履歴・index.md への追記用、command 側も同期）
- **design-rules にルール6「分割は縦に切る」を追加**（同リポジトリ to-tickets の vertical slice / expand–contract を翻案）。Issue 分割は層で横に切らず単独検証可能な縦のスライスで切る規範と、wide refactor の expand → migrate → contract 3 段分解（各段をルール3 の先行/後続で接続）。issue-maintain の detection-guards スコープ超過警告 (B) からも参照

### Changed
- design-rules.md の冒頭注記を実態に合わせ更新（linear-workflow への byte-identical 複製規約は ADR-20260722164106 のミラー規約廃止に伴い終了。既に diverge していた）

### Fixed
- issue-create Phase 6.5 の writing-polish 保護対象の記述を「9 セクション構造」から「テンプレート構造（type 別テンプレートの見出し階層）」に修正（issue-create が使う type 別テンプレは 9 セクションではなく、9 セクションは issue-design 経由のリライトでのみ適用されるため用語がずれていた）

## [1.3.0] - 2026-07-28

### Added
- **issue-maintain に worktree teardown 連携を追加**。Issue の status が completed / canceled に遷移し、Issue ブランチに紐づく worktree（境界付き grep で検出。`MYAPP-3` が `MYAPP-30` に部分一致しない）が存在する場合、**AskUserQuestion（削除する / 残す）で確認してから** `dev-workflow:worktree-teardown` を起動する（teardown は clean tree の `git worktree remove` を無確認実行するため、削除の同意は呼び出し元で取る。「起動＝実行確定」原則の唯一の例外 = git 復元不能な不可逆操作。allowed-tools に AskUserQuestion を追加、command 側も同期）。worktree 削除のトリガー点は code-review レビュー後と本スキル後の独立した 2 点で、こちらは Issue 完了側を担う。自動起動は「本実行での遷移 && worktree 内 && dev-workflow 有効（enabled-only 判定: `": true"` 明示マッチ × settings 3 ファイル走査）」のときのみ。teardown 候補のレポート列挙（非破壊）は遷移不問で行い、`--all` / main clone での残骸 worktree の受け皿はこちらが担う。cwd 消失事故を防ぐため起動は必ず全処理・最終レポート後、かつ起動前に Issue ファイル編集のコミット状況を確認する
- `_requirements` / check-deps.sh に dev-workflow（optional plugin）を追加

## [1.2.2] - 2026-07-28

### Changed
- **project-rules の「Agent Team の活用」を Opus 5 世代向けに書き換え**。無制限の委譲促進（「積極的に使う」「必要なだけ立ち上げてよい」）は Opus 5 の委譲過剰傾向でコスト増を招くため、体数上限（同時 4 体まで）と小作業の直接実行を明示する形に変更（ルート CLAUDE.md「Opus 5 世代で逆効果になる足場を書かない」①に準拠）

## [1.2.1] - 2026-07-23

### Fixed
- **set-session-title.sh が通常構成（片方 backend のみ）で毎回 silent fail する regression を修正**（self-review CRITICAL・独立反証で confirmed）。`find .claude/indie .claude/linear` は片方の dir が無いとファイルを見つけても exit 1 を返し、pipefail + ERR trap で hook 全体が exit していた。detect-backend.sh で backend を判定し有効側 dir のみを find する方式に変更（both は Validation で明示 silent exit = 他 hook と整合）
- README のスキル一覧に dashboard / linear-maintain（1.1.0 移植分）を追記
- linear-syntax.md の自己言及を統合後の実態に更新（「indie-workflow には適用しない」→ BACKEND=local、「linear-workflow にのみ存在する」→ BACKEND=linear のときのみ Read）
- follow-up N1 の `/init` 誘導と init のトリガーフレーズを `/issue-workflow:init` に統一（組み込み /init との衝突回避。他 11 箇所と同形式に）
- start Phase F4 に「Skill ツールで issue-create を実行」の明示を復元（統合時に旧 linear 版の文面から脱落し、allowed-tools の Skill 宣言が本文未言及になっていた）

## [1.2.0] - 2026-07-23

### Added
- **hooks 統合（backend 両対応）**
  - `hooks/lib/detect-backend.sh` を新設（SKILL の Phase 0 と同一述語「dir が存在し、かつ slug サブディレクトリを 1 つ以上持つ」で判定）
  - inject-rules: backend 判定に基づきルール + knowledge index + 放置 Issue 検知を注入（放置 Issue 検知は linear にも開放）。両 backend 有効時は衝突警告のみ注入、残骸 dir は注意書き + 継続
  - on-issue-change / on-knowledge-change / check-scope-size / set-session-title: パスパターンを `.claude/{indie,linear}` 両対応化（`linear:` frontmatter の ID 抽出 fallback 含む）
  - hooks.json の FileChanged matcher に `.claude/linear/` 系 3 パターンを追加
- **意図的逸脱②: check-deps の backend ゲートを新規実装**。linear-workflow から `check_mcp` を移植し、「backend=linear が有効なときのみ Linear MCP 未設定を警告」する条件分岐を追加（plugin.json の linear MCP は `required: false`。旧 linear-workflow の `required: true` から変更）

## [1.1.0] - 2026-07-23

### Added
- **linear 固有機能を移植（linear-workflow 1.37.4 から挙動等価で移送）**
  - `dashboard` / `linear-maintain` スキル・コマンド（BACKEND=local 時は案内して終了する backend ガード付き。linear-maintain の名前は「Linear と同期する」機能として正確なため現名維持で確定）
  - `linear-sync` agent と start の Context Recovery Agent #3（BACKEND=linear のみ 3 並列）
  - `issue-design` の Linear 記法 Phase + `references/linear-syntax.md`
  - start に Quick Pick / 親 Issue 軽量サマリーモード（BACKEND=linear の分岐）
  - init に Linear MCP チェック・プロジェクト情報取得・プロジェクト doc 生成 Phase
  - issue-create に Linear MCP チェック・`get_issue` 取込・`linear:`/`project:` frontmatter 分岐
  - follow-up に Linear Issue 紐づけ（N3.5）・昇格先選択（P2.5）・`save_issue` 起票分岐
  - issue-maintain に「linear-maintain からの自動呼び出し」節、quality-checklist / テンプレートに `linear:` / `linear_status:` / `project:` の backend 別注記
  - rules/project-rules.md に「Linear MCP 連携（読み取り専用ポリシー）」節

## [1.0.0] - 2026-07-23

### Added
- **初版リリース（linear-workflow / indie-workflow の単一プラグイン統合）**。設計の正本は `.claude/designs/20260722-issue-workflow-unification.md`、決定の経緯は ADR-20260722164106（ミラー規約廃止）
- indie-workflow 1.40.5 を母体に、prefix なし統一命名でスキルを再構成: init / start / issue-create / issue-design / issue-maintain / follow-up / knowledge / knowledge-lint / maintain / discover / retrospective
- **backend 自動判定（全スキル共通 Phase 0）**: `.claude/indie/`（local）/ `.claude/linear/`（linear）の「dir が存在し、かつ slug サブディレクトリを 1 つ以上持つ」を有効条件として判定。両方有効はエラー停止（slug 一覧・issues 件数・最終更新日を提示して片寄せを案内）、残骸 dir は警告 + 継続、どちらも無効は init へ誘導
- init に backend 選択（AskUserQuestion: local / linear）と backend 別ディレクトリ構造の作成を実装
- **意図的逸脱（挙動等価移送の例外）①**: indie 専用だった discover / retrospective / scope_size 管理を両 backend に開放（いずれもローカルファイル読取のみで Linear API 非依存）

### 未移送（次バージョンで移植）
- linear 固有機能: dashboard / linear-maintain / linear-sync agent / Linear 同期 Phase / linear-syntax.md（→ 1.1.0 で移植済み）
- hooks のパスパターン両 dir 対応と check-deps の backend ゲート

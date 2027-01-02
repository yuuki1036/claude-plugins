# Changelog

形式は [Keep a Changelog](https://keepachangelog.com/ja/1.0.0/) に基づく。

## [1.61.2] - 2027-01-02

### Fixed

- pr-creator: PR の title か本文に `$(...)` やバッククォートがあると、シェルがその中身を実行しうる問題を修正した。title はシングルクォートで囲み、本文はどの回もファイルに書いて `--body-file` で渡す（GitHub issue #897）
- pr-creator: 作成前の機械検証が、本文に書いたルート直下の gitignore されたファイルと、日本語を含むパスを見逃す問題を修正した。git で追跡している `.claude/` などのファイルに触れただけで PR を作れない問題も直した。本文のパスは title と同じ基準で判定し、URL の中は見ない（日本語の直後に `/` 以外が続く URL は、途中からパスとして調べる）。このリポジトリで無視していない `.claude/` や `dist/` などのパスは、止めずに知らせる。知らせがあれば、本文の確認を設定で省く回でも聞く（GitHub issue #897）
- pr-creator: 会話で「確認不要で作って」と頼んだ回に、リポジトリの規約に合わせて既定を変えた点を、作成後のレポートで伝えるようにした（GitHub issue #897）
- pr-creator: 利用者の `~/.claude/CLAUDE.md` に draft か ready かの指定があるときの順番を決めた。会話での指示・リポジトリの規約・設定（`pr_draft_default`）のどれにも指定が無い回は、その指定に従う。ready の作成を 1 回止める hook の案内も合わせた（GitHub issue #897）
- worktree-gc: `--all` に `~/` で始まる場所を渡すと（`/worktree-gc-pane --all ~/src` など）エラーで終わる問題を修正した。シンボリックリンクを渡すと 0 件になるか、同じ worktree が 2 回ずつ出る問題も直した（GitHub issue #897）

## [1.61.1] - 2027-01-02

### Changed

- pr-creator の Step 5 が参照する code-review の説明が変わったので、中身を確かめて参照を更新した。手順は変わらない（GitHub issue #895）

## [1.61.0] - 2027-01-02

### Changed

- PR を作るときの既定を、ready から draft に変えた。会話での指示・リポジトリの規約・設定（`pr_draft_default`）のどれにも指定が無い回は、draft で作る。これまでどおり ready で作るなら、`~/.config/yuuki1036-claude-plugins/defaults.json`（そのマシンのすべてのリポジトリ）か、リポジトリの `.claude/dev-workflow.json` に `{ "pr_draft_default": false }` と書く（読むのに `jq` が要る）。書かないと、auto-merge を使うリポジトリでも、ready にするまでマージされない。既定を変えたのは、ready にすると CI とレビュー依頼が走り、draft に戻しても取り消せないため
- draft に対応しないリポジトリで PR の作成が失敗したら、ready で作るかを聞くようにした
- 設定が無い回も、`--draft` の無い `gh pr create` と `gh pr ready` を hook が 1 回止め、ready にする指示があったかを Claude に確かめさせるようにした。確かめた後に同じコマンドを実行すれば通る。`pr_draft_default` が `false` なら、これまでどおり止めない

## [1.60.5] - 2027-01-02

### Fixed

- pr-creator: コードと文書（仕様書・規約・README など）の両方を変えた PR で、文書の変更が本文に出ないことがある問題を修正した。「変更点」に、どの文書の何を変えたかを 1 項目で書く。誤字の直しや、版・CHANGELOG だけの変更は書かなくてよい（GitHub issue #883）
- pr-creator: 作成前の機械検証が本文しか見ておらず、title に付いた Issue ID の接頭辞や、gitignore されたパスがそのまま通る問題を修正した。どちらかがあれば PR を作らず、title を直してから検証し直す。Issue ID やパスかどうか決められない語は、止めずに知らせ、本文の確認を設定で省く回でも聞く。リポジトリの規約か利用者が title に Issue ID を求めた回は、接頭辞を見ない。パスそのものが変更の主題の回は、パスを知らせるだけにして止めない（GitHub issue #883）
- pr-creator: zsh で作成前の機械検証を動かすと、本文の gitignore されたパスを見逃す問題を修正した。サブディレクトリから動かした回も、リポジトリのルートからのパスとして判定する（GitHub issue #883）
- worktree-gc: userConfig の `worktree_gc_root` が `/worktree-gc-pane` にしか効かず、スキルで `--all` を使う回は無視される問題を修正した。未設定の回と、場所を引数で渡した回の動きは変わらない。設定の値は `~/` で始めてもよい（GitHub issue #883）
- 日本語のファイル名やパスが、macOS の UTF-8 ロケールで同じ名前とみなされて数え落とされる問題を修正した。動作確認の要否と範囲の判定（`ui-impact.sh`・`verify-scope.sh`）と、worktree-gc の対象の列挙・後片付けに影響していた（GitHub issue #883）

## [1.60.4] - 2027-01-02

### Changed

- 設定で PR 本文の確認を省く回は、PR を作る前に title と本文を会話に出さず、作った後に title・要点（3 行まで）・base・種別を伝えるようにした。この回は本文を一時ファイルで扱い、推敲・機械検証・作成が同じファイルを読む。全文を出す決まりは守られないことが多く、同じ本文は PR のページで読めるため。省く条件と、聞く回に全文を出してから聞くことは変わらない（GitHub issue #879）

## [1.60.3] - 2027-01-02

### Fixed

- リポジトリの `.claude/dev-workflow.json` に書いた `browser_connect` が無視される問題を修正した。userConfig の既定が `default` だったため、未設定でも値があるものとして扱われていた。既定を空にしたので、userConfig が未設定ならリポジトリの設定に従う。どちらにも無ければ、これまでどおり一時プロファイルで起動する。userConfig に `default` と書いた場合は、リポジトリの設定より優先する。リポジトリの設定が `autoConnect` なら、自分で選んでいない人も実 Chrome につながる（GitHub issue #870）
- サブディレクトリか worktree から `chrome-profile-lock.sh` を呼ぶと、リポジトリの `browser_connect` を読めず、実 Chrome につないだ回も `isolated` と報告する問題を修正した。cwd から作業ツリーのルートまで上り、無ければメインのチェックアウトの設定を読むようにした（GitHub issue #870）
- `jq` が無いか JSON が壊れていて、リポジトリの `browser_connect` を読めない回に、理由を stderr に出すようにした。`jq` は PATH に無ければ Homebrew の場所からも探す（GitHub issue #870）

## [1.60.2] - 2027-01-02

### Changed

- pr-creator の Step 5 が参照する code-review の説明が変わったので、中身を確かめて参照を更新した。手順は変わらない（GitHub issue #868）

## [1.60.1] - 2027-01-01

### Changed

- コミット前の提案で、読み合わせの選択肢の説明を、code-review の新しい進み方（精読をすべて確かめ、3 件を目安に解説する）に合わせた（GitHub issue #855）

## [1.60.0] - 2027-01-01

### Added

- PR 本文の確認を省く設定をしたリポジトリでは、説明図だけを付けられない回も、聞かずに PR を作るようにした。対象は、private と確定しないリポジトリ（公開・internal など）への添付を guardrail-protect が止める回。図を付けるよう頼んだ回と、画面のスクリーンショットが欠けた回は、これまでどおり聞く。図が無いことは、作成の前と後に 1 行で伝える（GitHub issue #824）

### Changed

- PR を作った後のレポートを、1 項目 1 行の一覧にした。設定により確認を省いたことが、作成後のレポートから抜けることがあったため（GitHub issue #824）
- 説明図を添付できない回のレポートで、図のファイルは作っていないことも伝えるようにした（GitHub issue #824）

## [1.59.0] - 2027-01-01

### Added

- 読み順ガイドを表示するか（`show_guide`）と PR を draft で作るか（`pr_draft_default`）の既定値を、マシンごとの設定ファイル `~/.config/yuuki1036-claude-plugins/defaults.json` で変えられるようにした。リポジトリの設定があれば、そちらを優先する。このファイルが無ければ、どの設定に従うかはこれまでと同じ（GitHub issue #853）

### Changed

- `--draft` の無い PR の作成を hook が止めたときに、従った、または読めなかった設定ファイルのパスを示すようにした。読み順ガイドの表示と PR の種別も、従ったファイルのパスを示す（GitHub issue #853）
- PR 本文の確認を会話での指示で省いた回も、`[pr-ready]` の hook が止めたら、設定で省いた回と同じ扱いにした。会話で ready を指示していなければ draft で作る。その回のレポートには、PR の種別と、どれで決まったかを書く（GitHub issue #853）
- `[pr-ready]` の hook が止めたのがマシンの設定で、リポジトリの規約が ready を指定していれば、ready のまま作るようにした（GitHub issue #853）

### Fixed

- submodule の worktree で、submodule のチェックアウトにある `pr_draft_default` を読めなかったのを直した（GitHub issue #853）
- `pr_draft_default` の設定ファイルが UTF-16 で保存されている回と、途中のディレクトリに入る権限が無い回を、設定なしとみなしていたのを直した。読めないこととして伝える（GitHub issue #853）
- BOM 付きの UTF-8 で保存した設定ファイルの `show_guide` を読めるようにした（GitHub issue #853）
- 環境変数 `GIT_DIR` がある環境で、worktree からメインのチェックアウトの `show_guide` を読めなかったのを直した（GitHub issue #853）
- 環境変数 `GIT_DIR` がある環境で、サブディレクトリから読むと、作業ツリーの `show_guide` と `pr_draft_default` を読めなかったのを直した（GitHub issue #853）
- `pr_draft_default` の設定ファイルに JSON が 2 つ続けて書かれている回を、読めないこととして伝えるようにした（GitHub issue #853）

## [1.58.0] - 2026-12-31

### Added

- 動作確認の記録に、どこまで起動して確かめたか（画面から DB まで・バックエンドと DB・画面のみ）と、確かめたときの内容を足した。pr-creator は、範囲を PR 本文の動作確認に書く（GitHub issue #831）
- `ui-verify` に `backend` モードを足した。画面を使わず、バックエンドと DB を起動して、応答と DB の中身を確かめて記録する。自動テストの実行は数えない（GitHub issue #831）

### Changed

- 動作確認の信号の色を、変更の中身に見合う範囲を確かめたかで決めるようにした。画面に関わる変更は、画面から DB まで通して緑、それより狭ければ黄。画面に関わらない変更は、バックエンドと DB の確認で緑。文書・テスト・開発の設定だけの変更と、起動するものが見つからず、記録も今のブランチの印も無い repo では出さない。範囲を書いていない前の版の記録は黄になる（GitHub issue #831）
- 確かめた後の変更を、画面以外のファイルでも見分けるようにした。コミットしただけ・元に戻した・文書だけの変更では黄にしない（GitHub issue #831）

## [1.57.0] - 2026-12-31

### Added

- プロンプトの上の帯に、PR の信号を足した。無い・レビューできる・draft か手元に続きがある・CI の失敗を色で分ける。既定ブランチと remote の無い repo では出さない。`gh` の答えを読めない回は、前に読めた PR があればその信号を残し、無ければ出さない。push していないブランチは「まだ無い」と出す（GitHub issue #831）

### Changed

- 動作確認の帯を、色の付いた信号と短い名前だけにした。code-review のレビュー・ガイドの信号と、線で 1 本につなぐ。環境や port などの説明は、カーソルを乗せたときか「説明」ボタンで出る。「隠す」は 1 本に 1 つになった（GitHub issue #831）

### Removed

- 自動テストの合否を帯に出すのをやめ、検出と記録（`scripts/test-run-record.sh`）を消した。合否は PR の CI で分かり、並べて出すと、起動して確かめたように見えるため（GitHub issue #831）

## [1.56.1] - 2026-12-30

### Changed

- `git-commit-helper` のコミット前の質問で、読み合わせの説明を新しい進み方（精読を続けて解説し、止まるのは判断を聞くときと最後だけ）に合わせた（GitHub issue #826）

### Fixed

- `git-commit-helper` が参照する読み合わせの書式の変更に、SSoT pin を合わせた（GitHub issue #826）

## [1.56.0] - 2026-12-29

### Added

- `pr-creator` の PR 本文の確認を、リポジトリごとに省ける設定を足した。対象は、`~/.config/dev-workflow/pr-approval.json` の `skip_approval_repos` に `owner/name` で並べたリポジトリ。画面や図の欠け・添付・決まりどうしの食い違いなどが無い回だけ、質問を省く（条件の一覧は README の「PR 本文の確認を省く設定」）。省いた回も title と本文は会話に出し、作成後に省いたことを伝える。設定が無ければこれまでどおり聞く。作業中のリポジトリのファイルからは読まない（GitHub issue #824）
- `pr-creator` の push を hook が止めた回の扱いを足した。案内に従って直した行はコミットしてから push し、コミットが変わったら本文の生成からやり直す（GitHub issue #824）

### Changed

- `git-commit-helper` がコミットの前にレビューを提案する条件で、手順書や規約の動きを変えた修正と、テストを弱めた修正を「レビュー済み」に数えないようにした。self-review が直した分だけの回は、これまでどおり聞かない。弱めていないテストの変更と等価な書き換えだけの回も聞かない（GitHub issue #824）

## [1.55.0] - 2026-12-29

### Added

- `git-commit-helper` の提案から始める読み合わせで、リポジトリの `.claude/review-guide.json` の `show_guide` を読むようにした。`false` なら読み順ガイドを表示せずに同じ工程を通し、設定に従ったことを 1 行で示す。設定が無い回と読めない回は、これまでどおり表示する。会話での指示は設定より優先する（GitHub issue #820）

## [1.54.9] - 2026-12-27

### Changed

- `worktree-gc` の frontmatter から `effort: medium` を外した。low / medium の回の動作は変わらない。high 以上の回は、low / medium 向けの省略（`--no-lsof`）の対象から外れ、xhigh / max の回は走査の深さも広がる（これまではどの回も `medium` に上書きされていた）（GitHub issue #631）

### Fixed

- `diagnose` と、`ui-verify` の verify モードの深さを決める実行時の effort を、Bash の `printenv CLAUDE_EFFORT` で取るようにした。これまでの本文の変数は、SKILL.md を Read で読む回には展開されず、値が渡っていなかった。空のときは `medium` として扱う。frontmatter の `effort` は、同名の command が先に使われて効いていなかったので外した（GitHub issue #631）

## [1.54.8] - 2026-12-27

### Changed

- `command-match.sh` の、行を読み終えて抜ける 3 か所の `break` に、変異テストの対象から外す印と理由を足した。動作は変わらない（GitHub issue #803）

## [1.54.7] - 2026-12-26

### Changed

- `git-commit-helper` は、文書整合（`doc-sync`）が見なかった挙動の件数を報告に添える。`doc-sync` が照合する挙動を 10 件までに固定したので、全件を確かめた結果と読まれないようにした（GitHub issue #631）

## [1.54.6] - 2026-12-26

### Fixed

- `git-commit-helper`・`pr-creator`・`worktree-setup`・`worktree-teardown` を skill の名前で呼んだ後、呼び出し元の手順まで effort が `medium` に変わる問題を修正した。frontmatter の `effort: medium` は、呼んだ skill の手順が終わってもターンの終わりまで残る。外したので、呼んでも effort は変わらず、呼んだ時点の値のまま動く（GitHub issue #631）

## [1.54.5] - 2026-12-26

### Fixed

- `git -C <dir> commit`・`git -c <設定> commit`・`/usr/bin/git commit` で、commit に付けた 3 つの hook（`on-commit.sh`・`ui-verify-gate.sh`・`commit-route-check.sh`）が起動しなかったのを直した。`push-reminder.sh` と、フルパスの `gh` での `pr-create-check.sh` も同じく直した（GitHub issue #791）。`hooks.json` の `if` を `Bash(*git*commit*)`・`Bash(*git*push*)`・`Bash(*gh*pr*)` に変えた。`git log --grep=commit` のような無関係なコマンドでも起動するが、スクリプトが判定して何も出さずに終わる
- `git -C <dir> commit` では、`on-commit.sh` が `<dir>` の作業ツリーの commit を発行するようにした。`ui-verify-gate.sh` は、`git -C` で別の repo に commit する回（hook が動いたディレクトリの配下にある repo を除く）と、`git -C "$DIR" commit` のように commit 先を決められない回には何も知らせない（GitHub issue #791）

## [1.54.3] - 2026-12-25

### Changed

- `ui-verify-flag.sh` の、rebase 中のブランチ名を探す行に、変異テストの対象から外す印と理由を足した。動作は変わらない（GitHub issue #785）

## [1.54.2] - 2026-12-25

### Fixed

- worktree-setup・worktree-teardown・git-commit-helper・pr-creator と ui-verify の snap が別のスキルの手順の途中から呼ばれた回に、報告の後も同じターンのまま呼び出し元の次の手順へ進むことを書いた（GitHub issue #715）。止まると、feature-dev の実装から後ろや、軽量フローの push と CI の確認、PR の作成が実行されない。git-commit-helper がコミットせずに止まった回（protected branch・利用者が断った・hook に止められた・変異テストを先に回す）は、push へ進まずに中断を報告する。利用者に聞いて答えを待つ回と、単独で起動した回の終わり方は変えていない

## [1.54.1] - 2026-12-24

### Fixed

- PR 作成で、説明図を作るかを聞くはずの変更でも、理由を 1 行書けば聞かずに飛ばせた（GitHub issue #692）
  - 作成前のチェックリストで説明図を「対象外」にできる理由を、利用者が不要と答えた・`--no-diagrams`・添付できない・図を作るかを聞く条件に当たらない、の 4 つに限った。最後の理由は、3 つの条件それぞれについて、差分のどこを見て当たらないと判断したかを書く
  - 「1 つの関数の中で閉じる」「本文の箇条で追える」は、聞かない理由にならない。文書だけ・typo・設定の値だけ・早期 return を足しただけの PR などでは、これまでどおり聞かない
  - Screenshots を「対象外」にできる理由も、撮影を飛ばす条件に合わせた 8 つに限った。これまでは `--no-screenshots` や gh が未認証の回に当てはまる理由が無かった
  - 撮影や作図に失敗した回は、欠けたものと理由を PR の承認の提示に出す。これまでは提示に項目が無かった
  - 「図も付けて」と頼まれた回は、聞かずに図を作る。PR 本文の承認を省くと明示された回も、図を作るかを聞く条件に当たれば聞かずに作り、図を付けたことを作成後のレポートに書く

## [1.54.0] - 2026-12-24

### Added

- 動作確認の帯で、画面の確認と自動テストを別の項目に分けた（GitHub issue #685）。例: `動作確認: ○ 画面 未 · ✓ 自動テスト pass（vitest）`
  - 自動テストは、main の Bash で実行したテストを検出して記録する。その後に作業ツリーを変えると「変更後は未実施」と添える。終了コードがテストのものでない回（`npm test | tail` など）は「合否は不明」と出す
  - 済み・失敗・変更後は未確認・未実施・合否の記録なしを、印（`✓` / `✗` / `⚠` / `○` / `•`）と色で分けた
- code-review の「self-review と review-guide を済ませたか」の帯と、動作確認の帯を 1 行に並べる（GitHub issue #685）。幅が足りなければ折り返す。帯の並べ替えに対応していない版の Claude Code では、これまでどおり 2 行で出る

## [1.53.2] - 2026-12-23

### Fixed

- 別のブランチで書いた動作確認の印が残っていると、画面を確認していないブランチでも帯に「済み」と出て、コミット前の通知も止まっていた（GitHub issue #685）
  - 印（`.claude/.ui-verify-pending`）に、どのブランチのどの HEAD のものかを持たせた。別のブランチの印と、これまでの版が書いたブランチの無い印は「未」と扱う（これらの印でのコミット前の通知は、未コミットの UI の変更があるときだけ出す）
  - 記録が無く印だけのときは、「済み」ではなく「snap を実施（記録なし）」「目視したと申告（記録なし）」と出す
  - 確認の後に UI を変えた・コミットしたときは、帯にそう添える

## [1.53.1] - 2026-12-22

### Fixed

- git / gh のコマンドの読み取り（`hooks/lib/command-match.sh`）で、次の形の見落としと取り違えを直した（GitHub issue #650）
  - `$( )` の中の heredoc を `EOF)` のように閉じ括弧と同じ行で終えると、後ろのコマンドと引数が見えなくなっていた
  - クオートしていない heredoc の本文に書いた `$( )` のコマンドを見落としていた
  - クオートや変数で書いたリダイレクト先を、コマンドの引数と読んでいた
- PR 作成と ready の確認（GitHub issue #744）
  - `env -C`・`sudo -D`・`direnv exec` で別の作業ツリーを指した `gh pr ready` を、確認済みとして通していた
  - PR の URL を返すコマンドを何百回も実行したセッションでは、hook の時間切れで確認が動かないことがあった
  - `--draft=false --draft`・`--title="x" $DRAFT`・配列に組み立てたコマンドで、止める理由が事実と違っていた
  - 既に PR があって失敗した作成を、作成済みに数えていた

## [1.53.0] - 2026-12-22

### Added

- pr-creator を通らずに `gh pr create` を実行しようとすると、skill を通すよう知らせる hook（GitHub issue #744）。止めはしない。起動してから PR を作るまでは、間に何度発言があっても通ったとみなす
- PR を既定で draft にする設定 `pr_draft_default`（`.claude/dev-workflow.json`）。`true` にすると pr-creator が draft で作り、`--draft` の無い `gh pr create` と `gh pr ready` を hook が 1 回止めて、利用者が ready を指示したかを Claude に確かめさせる。書いてあるのに読めない回も 1 回止める。設定が無ければ、これまでどおり ready で作り、止めない。確認には `jq` が要る（任意の依存に足した）

### Changed

- pr-creator が、作成前の確認で draft か ready かとその根拠を示す。承認を取る問いにはデスクトップアプリの `create_pr` ボタンを使わない（ボタンが `--draft` を付けない指示を送り、draft と案内した PR が ready になっていた）

## [1.52.4] - 2026-12-22

### Changed

- git のコマンドを見分ける処理を `hooks/lib/command-match.sh` にまとめ、push の前の知らせ・コミットの経路の確認・動作確認の促し・`commit:created` の発行の 4 つの hook から使うようにした（GitHub issue #650）。hook ごとに書かれていて、同じコマンドでも結果が割れていた

### Fixed

- 上の 4 つの hook で、次の形の取りこぼしと誤った発火を直した
  - `/usr/bin/git`・`timeout 60 git`・`! git`・`xargs git`・`mise exec -- git` で始まる形と、`git commit;ls`・`(cd a && git commit)` を、4 つのスクリプトが同じように拾う（Claude Code がこれらの形で hook を起動するかは確かめていない）
  - `echo git commit` や、heredoc の本文に書いた `git commit` では発火しない
  - コメントやクオートの中のアポストロフィが、後ろのコマンドを隠さない
- `commit:created` の発行で、同じコマンド列のほかのコマンドやコミットメッセージにある `--amend`・`--help`・`--dry-run` を、コミットの引数と読んで発行を飛ばしていた

動作確認の促しと `commit:created` の発行は、位置を見ない判定からの置き換えなので、拾わなくなった形がある: 一覧に無いコマンドを前に置いた形（`flock <file> git commit` など）と、複数行のクオートの中に書いた形、heredoc でシェルに渡した形（`bash <<'EOF'`）

## [1.52.3] - 2026-12-22

### Fixed

- diagnose を worktree で使うと、failure-journal への候補が worktree の側に書かれ、worktree と一緒に消えていた（GitHub issue #751）。追記先を、メインのチェックアウトの台帳から順に探すようにした。メイン側に書けない環境（sandbox など）では、今までどおり worktree の側に書く。追記の処理は手順書から `scripts/append-journal-candidate.sh` に移し、failure-journal が未導入かどうかもその中で見分ける

## [1.52.2] - 2026-12-20

### Fixed

- diagnose の SKILL.md が、設計原則の採否を、このプラグインの開発 repo にしか無い文書の名前（pipeline-design）で書いていた。別の repo では引いた先が無いので、「コスト×精度の原則の採否」と書き改めた（GitHub issue #726）。

## [1.52.1] - 2026-12-19

### Fixed

- ui-verify を `verify --caller=…` で呼ぶと、(f) の 5 行を出したところで呼び出し元のターンまで終わることがあった（GitHub issue #697）。2026-12-17 に、feature-dev の Phase 5.5 で早期終了（UI に影響しない変更）の 5 行が最後の応答になり、Phase 6（self-review）へ進まなかった（観測 1 回）。5 行の後もターンを終えず呼び出し元の手順（`UI_VERIFY_RESULT=` の分岐）へ戻ることを、command 本文の早期終了の段・SKILL.md（`--caller` の行・事前判定の表・(f) を先に読む回の案内・Step 1 の `skipped` と Step 2 の `blocked` の返し方）・verify.md の「5 行の後」の節・README に書いた。早期終了の段の「応答の最後に出して終える」は、呼び出し元への結果として出して ui-verify の手順を終える、と書き直した。Step 3 まで通した回は、ui-verify の Step 4（撮影結果の後処理）を先に済ませ、5 行を最後に出してから戻る。利用者が直接呼んだ回（呼び出し元の手順の途中ではない回）は 5 行で終えてよい。issue-workflow の doc-sync と同じ決め方にした。呼び出し側（feature-dev の Phase 5.5・issue-workflow の軽量フローの Step 3）にも、5 行を受けたら同じターンで続けることを書いた

## [1.52.0] - 2026-12-11

### Changed

- **ui-verify の verify の基盤を chrome-devtools にした**（GitHub issue #684 / ADR-20261211182534）。スクショの要否で基盤を選ぶのをやめ、Claude Browser（デスクトップアプリのブラウザ pane）を基盤と allowed-tools から外した。Claude in Chrome は利用者が名指ししたときだけ使う。chrome-devtools を起動できないときは、ほかの基盤へ落とさず全ケースを `blocked`（理由）で残す
- **`browser_connect` が default のときは、chrome-devtools をいつも `--isolated`（一時プロファイル）で起動する**（`launch-chrome-devtools.sh`）。起動のたびに空のプロファイルを作り、ブラウザを閉じると消すので、別のセッションと既定のプロファイルを取り合わない。開始時に使用中かを見て付ける形にしなかったのは、起動ラッパが引数を決めるのはセッション開始時の 1 回だけで、後から別のセッションに掴まれると最初の操作が失敗するため（2026-12-11 決定）。`autoConnect` の版落ちも `--isolated` に落とす。`autoConnect`（`--isolated` と conflicts）と `userDataDir=<path>`（利用者の明示指定）には付けない
  - 認証が要る画面は、開いたブラウザで利用者に毎回ログインしてもらう（パスワードは入力しない）。ログイン状態を残したいなら `userDataDir=<絶対パス>` を指定する
  - `chrome-profile-lock.sh` は default をプロファイルを見ない側に読む（`DIR_SOURCE=isolated` / `LOCK=none`）。既存のブラウザを止める確認が出るのは、`userDataDir=<path>` の回と、呼び出しが `already running` で失敗した後の回だけになる
  - 記録の `browser` 欄（verification.md）と `UI_VERIFY_BROWSER=` に `chrome-devtools(isolated)` を足し、`browser-pane` は書かなくなった。値は起動前の status の `DIR_SOURCE` から写す
  - ui-verify の command の本文で userConfig の `browser_connect` を置き換え、`chrome-profile-lock.sh` の status / stop に `DEV_WORKFLOW_BROWSER_CONNECT` で渡す。userConfig の値は MCP プロセスにだけ渡るので、渡さないと userConfig だけで `autoConnect` にした回を status が default と読み、記録が `chrome-devtools(isolated)` になって実 Chrome 向けの歯止めが外れていた。userConfig で `userDataDir=<path>` に相対パスや `~` を書いている環境は、値が status に届くようになったので照合できずに `LOCK=unknown` になり、ui-verify が chrome-devtools を使わなくなる（path は絶対パスで書く）

## [1.51.1] - 2026-12-10

### Fixed

- `commit:created`（`on-commit.sh`）が、デスクトップアプリの worktree のセッションで発行されていなかった不具合を直した（GitHub issue #429）。この種のセッションでは、hook はメインのチェックアウトの root で走る（Claude Code の docs の worktrees の頁）。hook はそこで HEAD の reflog を読んでいたので、worktree での commit を毎回「HEAD がこのコマンドで更新されていない」と判定して抜けていた。m1 のメインのチェックアウトの events.jsonl では、2026-11-08 を最後に出ていなかった。今は入力の `cwd`（Claude が commit した作業ツリー）へ移ってから判定する
  - `cwd` は Claude の `cd` に付いて動くので、`cd <別の repo> && git commit` の後は別の repo を見る。発行先は `CLAUDE_PROJECT_DIR` の events.jsonl なので、git の common dir が `CLAUDE_PROJECT_DIR` と違う repo の commit は発行しない。同じ repo の worktree は common dir が同じなので発行する

## [1.51.0] - 2026-12-09

### Added

- **git-commit-helper を通らない `git commit` を、PreToolUse の hook で知らせる**（`commit-route-check.sh` / GitHub issue #633）。デスクトップアプリのコミットボタンの依頼文を受けたモデルが、skill を起動せずに直接 `git commit` へ進んでいた。そのため、AI 署名を付けない決まりや作業単位への分割が抜けていた
  - skill を通ったかは transcript で判定する（`detect_commit_route.py`）。利用者の直近 2 つの発言より後に、Skill tool で git-commit-helper / commit を起動した回と、利用者が `/commit` などを打った回は知らせない。`!` のシェル入出力やローカルのコマンドの出力だけの行は発言に数えない。2 つまで遡るのは、skill が確認を出してターンを終え、利用者の「y」の後にコミットする回があるため
  - 止めずに `additionalContext` で知らせるだけにした（2026-12-09 決定）。組み込みの `/ship` のように skill を使わない正当なコミットがあり、判定を外した回まで止めてしまうため
  - 判定できない回は知らせない: transcript が無い・読めない、利用者の発言より手前で compaction の境界に当たる、利用者の発言が 1 つも無い（別のセッションから始まった会話など）、python3 が無い。判定器が異常終了した回は stderr に Unexpected を出す
  - m1 の直近 30 日の transcript で、実際の `git commit` 1,551 回の時点に当てると、知らせる 610 回・知らせない 941 回（うち判定できない 218 回）だった。知らせる回の多くは「コミットして」の後に直接 `git commit` した回
  - blocker: 既存の `ui-verify-gate.sh`（同じ `git commit` の PreToolUse）は UI 確認の flag を見る hook で目的が違う。guardrail-protect の `pre-commit-guard.sh` は hook の迂回を止めるもので、dev-workflow の skill を知らない（プラグイン間の依存は禁止）
  - fallback: hook が無い環境でも、下の description の言い換えで skill が起動する

### Changed

- **git-commit-helper のトリガーを、コミットの依頼全般に広げた**（GitHub issue #633）。言い回しを問わず、`git commit` を直接打つ前に skill を通すと description に書いた。別名の `/commit` の description も合わせた。evals に、コミットボタンの依頼文のケース `commit-app-button-ja` を足した

## [1.50.0] - 2026-12-08

### Changed

- **pr-creator: PR の既定を draft から ready に変える**（GitHub issue #420）。pr-creator を使う人すべての既定が変わる。
  draft で出したいときは「draft で」と頼むか、リポジトリの PR 作成ルールに draft を書く（どちらの回も `--draft` を付ける）。
  m1 では draft で出した PR を人が ready に直す手戻りがあった。ready を既定とする取り決めは repo ごとの記録にしか無く、
  ほかの repo では 2026-11-04 以降も draft で 2 件出ていた。

## [1.49.1] - 2026-12-07

### Fixed

- セッションの開始の handler を worktree-gc から verify-band に移した。1.49.0 は worktree-gc の handler から `$` を渡して動作確認の帯を読み直していたが、`$` を import 越しに渡すことを拒む版の Claude Code では hooks の読み込みに失敗し、dev-workflow の mod が全部動かなくなっていた（GitHub issue #574）。worktree-gc のコマンドの登録は変わらない

## [1.49.0] - 2026-12-07

### Added

- **動作確認を済ませたかを、プロンプトの上の帯に出す mod を足した**（GitHub issue #574）。例: `動作確認: 済み pass · browser-pane · port 3000 · worktree`。実装は `hooks/verify-band.tsx`。読むのは、ui-verify の verify が書く `.claude/verification/<branch>.md` と、UI ファイルの変更で立つ `.claude/.ui-verify-pending` だけで、何も書かない
- 記録の head の後にコミットが進んでいれば「（その後にコミットあり）」を、pending flag が unverified なら「UI の変更が未確認」を添える。head は 7 桁以上の前方一致で比べる（短い sha が書かれることがある）。記録が無ければ flag だけを出す（未 / snap で済み / 目視で済み）。別のブランチの記録は使わず、記録も flag も無ければ出さない。pending flag はブランチを区別しない
- 記録と flag は、書き手と同じ cwd の `.claude/` を先に見て、無ければ git の toplevel の `.claude/` を見る。monorepo のサブディレクトリから起動した回でも読めるようにする。帯に出す値は repo のファイル由来（コミットされた記録を読むこともある）なので、制御文字を落とし、80 文字で切る
- 読み直すのはセッションの開始と main のターンの終わり。セッションの開始の handler は worktree-gc から verify-band に移した（worktree-gc のコマンドの登録は変わらない）。「隠す」で消え、記録か flag が変わるとまた出る
- verify モードの記録（verify.md の (e)）に `result: pass | fail | blocked` を足した。帯が合否を出すのに使う。書いていない古い記録では合否を出さない

## [1.48.5] - 2026-12-05

### Fixed

- pr-creator が公開リポジトリに PR を出すと、guardrail-protect の public-leak-guard が Screenshots（Step 4.5）と説明図（Step 4.6）の `--attach` を止め、`gh pr create` ごと失敗していた（GitHub issue #573）。添付できるかの判定を `scripts/attach-check.sh` に移した。guardrail-protect が有効で、base リポジトリが private と確定しない（PUBLIC / INTERNAL / 取れない）ときも `ATTACH_OK=0` にして添付を外す。外した理由は `ATTACH_REASON=`（`gh-no-attach` / `no-permission` / `public-leak-guard`）で返す。Step 5 のレポートには、その理由と、PR を作った後に手動で添付する案内を出す。guardrail-protect の設定は読まずに外す側に倒す（`confirm_action: ask` なら対話のセッションで確認を通せるが、プラグイン間の依存を持たないため。2026-12-05 決定）
- 古い判定の `gh pr create --help | grep -q -- '--attach'` は、pipefail の下で取り違えうる。grep が先に抜けて gh が SIGPIPE で終わると、`--attach` を持つ gh を持たないと判定する。新しいスクリプトは help を変数に受けてから探す

## [1.48.4] - 2026-11-29

### Fixed

- `scripts/diagram-svg.py` の flow で、範囲の枠の見出しが長いと、枠が右の列の箱まで囲っていた（GitHub issue #572）。枠の右端は見出しの幅まで伸びるが、列の間隔は箱の幅と線のラベルからしか決めていなかった。見出しで伸びた枠が右の列の箱に掛かるときだけ、その箱が枠の右端から 16 離れるまで列の間隔を広げる。`pos` を付けた図も同じ。ただし、メンバーの最も右の列から 1 列未満しか離れていない箱（`pos` の小数）は広げずに warn= に任せる（1 列未満の差のために広げると間隔が差に反比例して膨らみ、重なりの warn= が横幅の warn= にすり替わる）。掛からない図の配置は変わらない（テストの定義と diagram-guide の例のうち描ける 150 図で、変更の前後の SVG が同じ）。diagram-guide の groups の項と「描き方の決まり」の節に書き足した

### Changed

- 2 つの枠に入れた箱が先に書いた枠の帯に置かれ、後の枠が他の箱まで囲う型は、配置では避けず、これまでどおり warn= と `pos` に任せる（2026-11-29 決定）。避けるには、層の範囲が重なる枠どうしで帯の行を重ねる必要があり、枠ごとに帯を分けて他の枠の箱を囲わないようにした #499 の前提が崩れる。描ける 150 図に、2 つの枠に入る箱は無かった。diagram-guide の groups の項に、この型を配置では避けないことを書いた

## [1.48.3] - 2026-11-29

### Changed

- git-commit-helper の、self-review を起動してからコミットへ進む節の記述を、self-review の Step 7 が修正方針を聞かずに直すようになったことに合わせた（GitHub issue #589）。「修正方針（「このまま」・修正の後）」「修正方針フローに従う」を Step 7 の修正の後と書き直した。挙動は変えていない

## [1.48.2] - 2026-11-29

### Changed

- `scripts/diagram-svg.py` の変異テストで生存した 2 件を片づけた（GitHub issue #595）。既存のテストは範囲の枠の見出しが全角だけで、全角は太字でも幅が変わらない。そのため、枠を見出しの太字の幅まで広げる処理（`text_w(label, FS_SMALL, bold=True)`）の `bold` を反転しても落ちなかった。半角の見出しで枠が見出しの白地の右端まで届くことを確かめるテストを足した。`char_em` の引数 `bold` の既定値は、唯一の呼び出し元の `text_w` が必ず渡すので使われない。等価な変異として `# mutation-ok:` の印を置いた。挙動は変えていない

## [1.48.1] - 2026-11-29

### Changed

- `scripts/worktree-gc/scan.sh` の dirty を見る条件を 2 行に分けた（GitHub issue #579）。1 行のときは `# mutation-ok:` の印が `&&` → `||` の等価な変異と一緒に `!=` → `==` の変異も外していた。`!=` を反転すると prunable でない worktree の dirty を一度も見なくなり、未コミットの変更がある worktree を reap に回す。行を分けて印が外すのを `&&` の行だけにし、`!=` の反転は既存の dirty のテスト 5 件が落とすことを確かめた。挙動は変えていない

## [1.48.0] - 2026-11-28

### Added

- `scripts/diagram-svg.py` に `--texts` を足した（GitHub issue #568）。.svg を書かずに、図に描く文字列を定義の中の場所（`nodes[0].label` など）つきで 1 件 1 行出す。一覧は描く処理が描いたときに記録する。`id` は属性に残るので `label` があっても出し、`legend_labels` は凡例に描いたものだけを出す。オプションを付けない実行の SVG は変えていない。出力も、値に復帰（`\r`）を含む `failed=` の行が `\r` と書かれて 1 行に収まるようになったほかは同じ。テストと diagram-guide の例の 149 図を前の版と描き比べ、バイト列が一致した

### Changed

- pr-creator Step 4.6 の 5（図の機密チェック）は、見直す文字を `--texts` の一覧から取るようにした。これまでは文字を描くキーを手順の文で並べていたので、スクリプトに文字を描くキーを足しても見直しの対象が増えなかった。Step 4.95 の承認の提示も、図の文字をこの一覧のまま並べるようにした

## [1.47.0] - 2026-11-28

### Added

- `scripts/diagram-svg.py` は、`title` の無い sequence に warn= を出すようになった（GitHub issue #567）。diagram-guide は sequence に title を付けるよう書いていたが、スクリプトは確かめていなかった。空白だけの title は無いものとして扱い、描かない

### Changed

- `scripts/diagram-svg.py` は、`flow` / `state` の `legend_labels` に `reply` / `error` を書くと failed= にするようになった（これまで通っていた定義が通らなくなる）。この 2 つのキーの項目を描くのは sequence の凡例だけで、これまでは flow / state に書いたラベルが黙って捨てられていた
- `scripts/diagram-svg.py` は、太字で描く文字の幅を、半角の文字だけ 1.15 倍で見積もるようになった。対象は 2 行目のある参加者の 1 行目・区間の枠の札・範囲の枠の見出し・図の title。Hiragino Sans を Chrome で測ると、和文は太字でも幅が変わらず、英字は 1.06〜1.14 倍に広がった。テストと diagram-guide の例の 133 図では、はみ出した図は無かった。ただし前の見積もりでは、英字が 40 字ほどの名前ではみ出す計算だった。alt / opt / loop の札は 3.3〜4.5px 広がる

## [1.46.2] - 2026-11-28

### Changed

- `scripts/chrome-profile-lock.sh` の挙動は変えていない。祖先を辿るループの条件行の印を `# mutation-ok(3):` にして、外す変異の数を書いた（GitHub issue #569）。この行は 3 個の変異を外し、3 個とも等価と確かめてある。変異テストは、数を書かずに 2 個以上外す印と、書いた数が外した数と違う印に WARN を出すようになった

## [1.46.1] - 2026-11-28

### Changed

- git-commit-helper の SSoT pin（code-review の review-guide-format.md「変異テストの提案」）を打ち直した（GitHub issue #537）。正本の変更は Step 0 の置き場所の書き方だけで、1.5 の手順は変えていない

## [1.46.0] - 2026-11-27

### Changed

- **`scripts/diagram-svg.py` の自動配置で、groups の枠ごとに行（TB なら列）の帯を取るようにした**（GitHub issue #499）。これまでは枠のメンバーを各列の先頭に寄せるだけだった。枠が 2 つ以上あると、列ごとに別の枠の箱が先頭に来て、枠が他の枠の箱を囲った。枠の列の間に枠の外の箱だけの列があると、その箱も枠が囲った。帯は枠が広がる列の範囲にだけ取り、範囲が重ならない枠どうしは同じ行を使う。枠の外の箱は帯の行を避けて置く。テストの定義と diagram-guide の例のうち描ける 63 図に当てて、配置が変わる図が無いことを確かめた（どれも枠が 1 つで、枠の列の間に枠の外の箱が挟まらない）
- **余白の偏り（片方の段だけが伸びて隅に大きな余白が残る図）の warn= は足さず、diagram-guide の 2 段の対比の節に確かめ方を書き足した**（GitHub issue #498）。箱の外接矩形の隅にできる空きの割合を 63 図に当てると、40% 以上では 5 図に出て、主な流れと脇道を 2 行に置く `state` の例（41%）にも出る。50% 以上なら 1 図だが、同じ形でも箱が増えると超える。意図した 2 段の図と形で見分けられないので、偽陽性を避けられない

## [1.45.3] - 2026-11-27

### Changed

- `scripts/diagram-svg.py` の挙動は変えていない。sequence 型で枠が次の生存線を越えたら列の間隔を広げて測り直すループの、変異テストで等価と判った 2 か所に、その理由を `# mutation-ok:` で添えた（GitHub issue #555）。越えの比較を境界を含む形に変えても、違いが出るのは越えが閾値と浮動小数で厳密に一致する回だけで、文字幅から作る座標ではその一致は起きない。印は行ごとに効くので、この比較は条件の 2 行目に分け、同じ行の範囲の判定（テストで殺せる変異）を外さないようにした。越えが無い回の打ち切りを外しても、残りの回は同じ座標を計算し直すだけで出力は変わらない

## [1.45.2] - 2026-11-27

### Changed

- **ui-verify の SKILL.md を Step 3 のモードごとに分けた**（GitHub issue #447）。42,673 B あり、Read 1 回で読み切れず後ろの節を読まないまま進めうるため。Step 3 の verify / tune / snap の本文を `skills/ui-verify/references/modes/` の 3 本に移し、SKILL.md には、どのモードでも通る節（3 つのモード・事前判定・Step 0〜2・Step 4・MCP Tool の使い方・絶対厳守ルール）と、各モードの見出しと Read の行を残した（26,216 B）。手順の文言は、移した先に合わせた参照の書き換えのほかは変えていない。SKILL.md の冒頭には、Step 3 より前に verify の (a)〜(f) を使う回（`--caller` で dev server の起動を断られて (f) を返す回など）も verify のファイルを読むと書いた。snap の「PR タイプ別ガイドライン」「手順」「テーマ撮影」は太字の行から見出しにした
- **pr-creator の Step 4・4.5 に、言い換えている ui-verify の節の SSoT pin を置いた**（GitHub issue #539）。Step 4 は verify モードの (e)（verification.md の形）、Step 4.5 は snap モードの「PR タイプ別ガイドライン」の表を言い換えているのに pin が無く、ui-verify 側が変わっても確認の対象に上がらなかった。Step 4.5 が表の置き場を `ui-verify/SKILL.md` と書いていた行も、移った先に直した

## [1.45.1] - 2026-11-26

### Fixed

- **sequence の凡例の「呼び出し」の段に、図に無い実線の見本が出ていた**（GitHub issue #533 の続き）。返り値の線の `status` も実線の見本として数えていたため、既存の返り値があると灰色の実線が、`status` 付きの返り値はその色の実線が、「返り値」の破線の見本と並んで出ていた。返り値の見本は図の返り値と同じ破線で描き、既存でない `status` の返り値は「返り値（この PR で変えた）」のように `status` ごとの破線の見本にした（返り値にしか使っていない `status` の色も凡例で説明される）

## [1.45.0] - 2026-11-26

### Added

- **説明図の sequence 型に、注記・区間の枠・エラーで戻る線・参加者の 2 行目を足した**（GitHub issue #533）。呼び出しの矢印とラベルだけでは、呼び出しの中で何を確かめ・何を書き換えるかが図に出なかったため。`diagram-svg.py` の定義で次の 4 つが書ける
  - 注記 `{"note": "<説明>", "at": "<参加者の id>"}`（steps に並べる）: その位置で生存線の右に角丸の箱を出す。幅は最も長い行から決め、改行は `\n` で入れる（自動では折り返さない）。右隣の生存線に届かないよう列の間隔を広げる。`status` も付けられ、複雑さの予算には数えない
  - 区間の枠 `{"frame": "section", "label": "<名前>", "cond": "<説明>", "steps": [...]}`: 処理の段階を囲む。札に `label`、その右に `cond` を括弧なしで出す。どちらも 1 行で書く（改行は failed=）。分岐ではないので枠の予算に数えない。`cond` は section 以外の枠には書けない
  - エラーで戻る線 `"error": true`: 赤の細かい破線（`3 3`）で描く。消した返り値（赤の `6 4`）と見分けるため刻みを変えた。`status` と一緒には書けない（failed=）
  - 参加者の `sublabel`: 見出しの箱の 2 行目に、小さい灰色の文字で出す。2 行目があるときは 1 行目を太字にする
- pr-creator の `diagram-guide.md` の sequence の節に、呼び出しごとに何が起きるかを注記に書くことを推奨として足し、例を新しいキーを使う形にした。参加者は `label` に役割、`sublabel` に実体の名前を書く形にし、`sequence` では `title` を付けることを推奨にした。凡例の行は出る見本を図の種類ごとに書き分け、§4（スクリプトが固定していること）に注記と枠の列の間隔の決まりを足した。Step 4.6 の機密チェックの「図に描かれる文字」に `note`・`sublabel`・`cond` を足した

### Changed

- **sequence の凡例を枠で囲み、部品（参加者・注記）と呼び出し（線）の 2 段に分けた**。線の見本は図の中の線と同じ色・破線・矢印の先で描く。全部の sequence 図の凡例の見た目が変わる（凡例を出さない sequence 図の凡例まわりと、flow / state の図は前と同じ。枠の幅は下の Fixed で変わりうる）。`legend_labels` のキーに `error` を足した

### Fixed

- **sequence の枠が、枠に入っていない次の参加者の生存線を越えないようにした**。枠の右辺は自己呼び出し・注記・札と条件の文字・入れ子の枠の分だけ張り出すが、列の間隔はその一部しか見ていなかった。枠を測った後に、越えた分だけ列の間隔を広げて測り直す。長い条件の枠や、入れ子の枠の中の自己呼び出しを持つ既存の図は、列の間隔が広がる

## [1.44.4] - 2026-11-25

### Changed

- **pr-creator の SKILL.md（45 KB）を Step ごとに `skills/pr-creator/references/steps/step-<番号>.md` の 12 本へ分けた**（GitHub issue #447）。Read 1 回で返る範囲（約 42 KB）を超えていて、Step 5 と厳守ルールが範囲の外にあったため。SKILL.md には厳守ルールと、各 Step の見出しと Read の 1 行を残した。Step の番号は変えていない。4.3（writing-polish）は本文が「4.7 の後・4.9 の前に行う」と書いていたので、見出しを実行の順（4.7 → 4.3 → 4.9）に並べ、4.7 の下にそう並べたことを 1 行添えた。本文はそのまま移し、直したのは次の 6 か所だけ: 4.93・4.95 のやり直しの順を 4.3 → 4.7 → 4.9 から 4.7 → 4.3 → 4.9 にした（4.3 の本文が求める順と逆を指していた）、4.3 の位置の説明の 1 文、Step 1 の「後述『上書き不可の floor』」を「前述」にした、4.93・Step 5 が Step 1 の手順 4 を「Step 1.4」と呼んでいたのを「Step 1 の 4.」にした（分けた後は「Step X」が見出しの名前になり、`### 1.4` を探させるため）、4.9 の違反を直した後の行き先を「Step 5」から次（4.93）にした、Step 5 の添付失敗で作り直す経路に 4.93 のゲート再出力を足した（どちらも 4.93・4.95 を飛ばす向きの古い文言だった）。`diagram-guide.md` の、判定の置き場を指す文も Step 4.6 のファイルに合わせた。各 Step ファイルの末尾は次の Step を指し、Step 5 で終わる。既存の参照文書（`description-guide.md`・`diagram-guide.md`・`linear-integration.md`）は `references/` に残し、Step のファイルから `${CLAUDE_PLUGIN_ROOT}` のパスで引くようにした。別名の command（`commands/pr.md`）の本文にも、各 Step の手順は Step ごとのファイルにあり Step に入るたびに読む旨を足した

## [1.44.3] - 2026-11-22

### Changed

- git-commit-helper の、code-review の review-guide-format.md「変異テストの提案」への SSoT pin を打ち直した（GitHub issue #505・#444）。正本が、文字列の中にだけある分岐を「要るか」に数えないことと、回すかの決め方を呼び出し元ごとに書き分けたこと（feature-dev は聞かずに回す）を足した。この skill の手順（回すかを聞く）は変えていない

## [1.44.2] - 2026-11-21

### Changed

- `push-reminder.sh` と `ui-verify-gate.sh` のコメントの、hooks.json の `if:` が「実行環境によって評価されない」という記述を直した（GitHub issue #485）。当時の transcript を見ると `if:` は評価されていて、`$()`・バッククォート・`$VAR` を含むコマンドと、分解できないコマンドで合うという Claude Code の仕様で発火していた。スクリプト内の自己判定（二重ゲート）は残す。挙動は変えていない

## [1.44.1] - 2026-11-20

### Changed

- `scripts/diagram-svg.py` の挙動は変えていない。変異テストで等価と判った 1 行（折れ線が矩形を通るかの判定で、頂点が内側にあるかを見る条件）に、等価の理由を `# mutation-ok:` で添えた。warn の判定で生き残っていた残りの変異（線分の交差、折れ線が矩形を通るか、箱を共有する線の除外、縦長・横長のちょうど境界の値）は、テストを足して解消した（GitHub issue #502）

## [1.44.0] - 2026-11-20

### Added

- **pr-creator の説明図（`diagram-svg.py`）が、縦長・横長の図、線どうしの交差、枠の見出しの下を通る線に warn= を出すようにした**（GitHub issue #452）。これまでは幅の超過しか出ず、縦横比の悪い図や線が交差する図でも、並べ直しの手がかりが無かった。縦長は高さが幅と 400px の両方を超えたとき、横長は幅が 880px（GitHub の本文の幅の目安）と高さの 3.5 倍の両方を超えたときに出す。どちらも flow と state だけが対象で、並べ方で比率を直せない sequence には出さない。閾値はテストと diagram-guide の例で描ける 73 図で測った。新しく出るのは縦長 1 件・横長 6 件（うち 5 件はもともと幅か予算の warn が出ていた図）・見出し 1 件・交差 0 件。縦長・横長の直し方は、pos の無い flow では今と逆の direction を挙げ、pos のある図と state では pos だけを挙げる
- **diagram-guide に、変更前と変更後を 2 段で対比する flow の例と、groups を使うときの pos の付け方を足した**。§5 の表に新しい warn の直し方を足した。自動配置は変えていない（枠ごとに列をまとめる並べ方は、既存の図の配置が全部動くため、pos の指針で代えた）
- **Step 4.95 で図の型を示すとき、選ばなかった型のうち次に近いものと理由も同じ行に添えるようにした**

### Fixed

- **diagram-svg.py が同じ文言の warn= を 2 回出していたのを、1 行にまとめた**。同じ向きの線が 2 本あると、ラベルの重なりなどが同じ行で重複していた

## [1.43.4] - 2026-11-19

### Fixed

- **git-commit-helper の 1.7（コミット前の文書整合）が、呼び出し元の base を doc-sync に渡すようにした**（GitHub issue #463）。これまでは doc-sync を `--base` なしで呼んでいたので、main 以外から切ったブランチでは見る範囲が親ブランチの変更まで広がりえた。このセッションに 1.5 か self-review の `base_branch=`、呼び出し元が doc-sync に渡した `--base` があればその値を渡し、無い回は doc-sync が使った base（`DOC_SYNC_BASE=`）を 1 行出す。渡す base と前回の doc-sync が見た base が違えば、前回の結果があっても回し直す（`main` と `origin/main` のように `origin/` の有無だけの違いは同じとみなす）。dev-workflow の README の 1.7 の要約も合わせた

## [1.43.3] - 2026-11-18

### Fixed

- **git-commit-helper の 1.7（コミット前の文書整合）を、呼び出し元のフローから起動されたことを理由に飛ばさないようにした**（GitHub issue #450）。feature-dev の締めの手順を通らずにコミットへ進むと、doc-sync はどちらでも回らないまま PR まで進んでいた。飛ばすのはこのセッションに `DOC_SYNC_RESULT=` の行があり、その後にコードの変更を足していないときだけにし、飛ばした回は理由を 1 行出す。1.5（レビューの提案）も同じ形の穴を塞ぎ、フローの中で利用者が self-review を回さないと決めた回と、レビューの後に入った変更が文書・コメントの修正とテストの追加だけの回を飛ばす

## [1.43.2] - 2026-11-08

### Fixed

- **git-commit-helper / pr-creator の writing-polish の有効判定と、check-deps.sh の判定を、同梱した `scripts/plugin-enabled.sh`（正本の複製）に寄せた**（GitHub issue #423）。以前は user の settings でキーの有無だけを見ており、`false` で無効化したものを有効と誤っていた。pr-creator の pre-flight ゲートは、無効のときの skip を `N-A` と認める

## [1.43.1] - 2026-11-07

### Changed

- `scripts/svg-to-png.sh` の挙動は変えていない。変異を 1 つも外していなかった `# mutation-ok:` の印を 1 行から外した（GitHub issue #393）

## [1.43.0] - 2026-11-07

### Added

- **git-commit-helper に 1.7（コミット前の文書整合）を足した**（2026-11-07 決定）。issue-workflow の doc-sync が使えるとき、コミットの前に回し、更新が要る文書とコメントを直してからコミットする。軽量フロー・feature-dev から呼ばれた回は、そちらが回しているので回さない

## [1.42.1] - 2026-11-03

### Changed

- `scripts/diagram-svg.py` の挙動は変えていない。変異テストで等価と判った 6 行に、等価の理由を `# mutation-ok:` で添えた。TB の向きの判定は、pos を全部に付けたかを先頭の 1 つで見る形に書き換えた（全部か無しかは前段が保証している）。残りの生存はテストを足して解消した（GitHub issue #354）

## [1.42.0] - 2026-11-02

### Added

- **pr-creator の説明図に複雑さの予算を入れた**。`scripts/diagram-svg.py` は、箱・状態が 9、線・遷移・呼び出しが 12、sequence の参加者が 5、alt の分岐が 2 を超えたとき、state の遷移が状態の数の 2 倍を超えたとき、sequence の枠が 1 つ（分岐の無い枠だけなら 2 つ）を超えたときに `warn=` を出し、概要と詳細の 2 枚に分けるよう促す（上限ちょうどは出さない）。数は [cathrynlavery/diagram-design](https://github.com/cathrynlavery/diagram-design)（MIT）の complexity budget に合わせた。1 枚に詰め込んだ図は、ラベルを重ならないように置けても読み手が追えない
- diagram-guide.md §1 に、部品のつながりが変わらず属性（値・設定・名前）だけが変わる変更前後は、図にせず表にする目安を足した

### Removed

- **sequence の枠 `par` / `break` / `critical`**（`failed=` になる。枠は `alt` / `opt` / `loop` の 3 つ。`branches` も `alt` だけに書ける）。枠が 1〜2 つまでの図では使い分けが読み手に伝わりにくく、並行や途中で抜ける経路は図を分けて描くほうが伝わる

## [1.41.0] - 2026-11-02

### Added

- **pr-creator の説明図（Step 4.6）で、状態遷移図とシーケンス図も描けるようにした**（GitHub issue #349）。これまで図の書き方は「箱と矢印」の 1 種類だけで、層をまたぐ呼び出しの順と分岐（NotFound で抜ける経路など）や状態の移り変わりは、箱と矢印では伝わりにくかった。主題ごとに型を選ぶ: 状態の enum・送信中のフラグ・開閉の操作が差分にあれば状態遷移図（`state`）、複数の層を順に呼び途中の分岐やエラーで抜けるならシーケンス図（`sequence`）、集計・導出の起点や範囲・レビューの範囲なら箱と矢印（`flow`）。1 つの PR で型が混ざってよく、選んだ型と理由を Step 4.95 の承認の提示に 1 行で出す。作るかどうかの判定は変えていない
  - 新しい `scripts/diagram-svg.py` が、型ごとの JSON 定義から SVG を組む（座標は書かない）。手で座標を組んだときにつまずいた 3 点をスクリプトの中で固定した: 全角と曖昧幅の文字を 1em で見積もる（英字の幅で見積もると日本語が枠からはみ出す）、矢印の先を `markerUnits="userSpaceOnUse"` で固定する（線の太さに比例して膨らまない）、ライフラインの見出しの間隔を見出しの幅から決める（隣と重ならない）
  - 部品ごとに status（この PR で足した / 変えた / 消した / 既存 / 後続の PR）を付けると色分けし、使った status（箱・線・範囲の枠）だけの凡例を付ける。後続の PR の部品は破線の箱・点線の線（返り値は一点鎖線）。変更前後の対比は型を変えず、消した部品を `removed`（赤・取り消し線）で描いて 1 枚にする
  - シーケンス図は alt / opt / loop / par / break / critical の枠（入れ子可）と返り値の破線、状態遷移図は始まりの黒丸・終わりの二重枠・自己遷移（箱の右上の角に掛ける）、箱と矢印は範囲の破線の枠（`groups`）を持つ。他の箱を横切る線は曲げて避け、同じ 2 つの箱をつなぐ線はずらしてラベルを線の外側（縦の線なら横）に出す。複数行のラベルは行の送りに入れ、矢印や前の分岐を隠さない
  - 線のラベルは箱・範囲の枠の見出し・他のラベルと重ならない位置を座標で探し、置き場が無ければ `warn=` を出す。ほかに幅が 1200 を超えた・線が箱を避けられない・箱どうしが重なる・始まりの黒丸が線か箱に掛かる・範囲の枠に範囲外の箱が入ったときも `warn=` を出す。線と枠と箱の警告は `pos: [列, 行]` で並びを指定して直す
  - 壊れた定義は 1 定義につき 1 行の `failed=` を出し、残りの定義は処理する（値の型の違い・UTF-8 でない定義・SVG に書けない制御文字・想定外の例外も含む）。SVG は一時ファイルに書いてから差し替える
  - 図の機密チェック（Step 4.6 の 5）の対象を、図に描かれる文字すべて（`label`・`title`・`legend_labels` の値、`label` を省いた部品の `id`）にした。Step 4.95 の列挙も箱・線・枠・凡例の文字にした
  - 定義は区切りを引用したヒアドキュメント（`<<'EOF'`）で書く。PNG は `ATTACH` に足す前に開いて、文字の欠け・重なりを見る。description-guide の「変更点に図を 1 つ置く」は、説明図を添付しない回に限った（同じ主題を 2 か所で描かない）
  - 型の選び方・定義の書き方・型ごとの描き方は `skills/pr-creator/references/diagram-guide.md` にまとめた

## [1.40.0] - 2026-10-29

### Added

- **git-commit-helper がコミットの前に self-review と読み合わせを提案する**（Step 1.5）。提案は issue-workflow の軽量フローと feature-dev にしか無く、start を通さずに始めたセッション・hub から起動した sub・GitHub の Issue の作業では、どちらも提案されないままコミットまで進んでいた。code-review が使え、このセッションで今回の変更に self-review を回していなければ、`AskUserQuestion` で「self-review → 読み合わせ / self-review だけ / このままコミット」を聞く。軽量フロー・feature-dev から起動された回、版番号・CHANGELOG だけの更新、利用者がレビュー不要と言った回は聞かない。無操作の自動続行の回答は選択とみなさず、通常のメッセージで聞き直す
  - 読み合わせは self-review と同じ base で `code-review:review-guide --walkthrough` を回す。起動した self-review / review-guide がコミットへ進むよう示しても git-commit-helper を起動し直さず、1.5 の続きへ戻る（起動し直すと読み合わせの前にコミットが入る）。締めの `決定的な検証` が赤ならコミットへ進まない。`変異テスト: 提案する` はこの skill からは回さず、回すと返されたらコミットせずに終える（変異体が作業ツリーに残ったままコミットしない）。利用者がコミットしないと答えた回も終える。先へ進むときは `git status` / `git diff` を取り直してから分割判定に入る
  - このセッションで読み合わせ（review-guide の締め）を回した回も聞かない。締めの 2 行を要約して持つので、review-guide-format.md の「回し直すかの判断」「変異テストの提案」への SSoT pin を置いた
  - allowed-tools に `AskUserQuestion` を足した（`/commit` の command も同じ）。`_requirements` と check-deps.sh に code-review（任意）を足した

## [1.39.1] - 2026-10-21

### Fixed

- **pr-creator の Step 4.5 が `.claude/screenshots/` の最新の撮影を鮮度を見ずに添付していた**。
  同じチェックアウトで前に別のブランチで撮った画面が PR に載ることがあった。
  新しい `scripts/pick-screenshot-dir.sh` が、このチェックアウトが今のブランチに切り替わった後に撮ったもの（HEAD の reflog の時刻より後の mtime を持つ snap / verify / tune のディレクトリ）だけから選び、条件に合うものが無いときと HEAD の reflog が読めないときは ui-verify の snap で撮り直す。
  見るのは ui-verify の保存先と同じ cwd の `.claude/screenshots/`
- **ui-verify が、確認の UI で無操作の自動続行（askUserQuestionTimeout）の回答を許可と読みうる書き方になっていた**。
  dev server の起動許可・ケース表の確認・期待ユーザーの確認・backend の隔離の確認でも、既存ブラウザの停止確認と同じく許可・確認とみなさない（起動しない・占有側を止めない・実行しない。
  ケース表は全ケースを `blocked: ケース表の確認なし`、期待ユーザーは null、backend の隔離は `unconfirmed`）。
  `--caller` で呼ばれた回もこれらの確認は省かない。
  絶対厳守ルールに 5 つの確認を並べた
- ui-verify の verify で pass も fail も 0 件の回（全ケースが blocked）は、pending flag を `verified-snap` で上書きしない。
  何も確かめていないのに commit 前の gate hook の reminder が黙っていた

## [1.39.0] - 2026-10-21

### Added

- **ui-verify に `verify --caller=<feature-dev|lightweight-flow>` を足した**（GitHub issue #306）。
  別のスキルから呼ぶための口で、先に `scripts/ui-impact.sh` が未コミットの変更と未追跡のファイルが画面に影響するかを判定し、影響しなければブラウザも dev server も起こさず skipped を返す。
  結果は応答の最後の `UI_VERIFY_*` の 5 行で返す。
  `--targets` があれば事前判定が no でも続け、`--require=<理由>` があれば Web フロントエンドを検出できなくても dev server のトップを smoke のケースにする。
  基盤を選ぶ前に止まった blocked は `UI_VERIFY_BROWSER=unselected`、使える基盤が無かった回だけ `none` を返す。
  確認（dev server の起動許可・ケース表など）は省かない。
  判定式を読めない・照合に失敗した回は `unknown`（確かめる側）に倒す
- **`--screenshot=need|none` を足し、verify のブラウザ基盤をスクショの要否で選ぶようにした**。
  要る回は chrome-devtools、要らない回は Claude Browser → Claude in Chrome → chrome-devtools の順。
  tune / snap は従来どおり chrome-devtools（ADR-20261020221214 が ADR-20260912195236 を supersede）
- **`scripts/chrome-profile-lock.sh` を足した**。
  chrome-devtools-mcp のプロファイルを掴んでいる既存のブラウザを `status` で検知し、誰のブラウザか（このセッション / 別セッション / 起動元の MCP が見当たらない / 判定できない）を出す。
  chrome-devtools を使う回は最初のツール呼び出しの前にこれを見て、別セッションか起動元の見当たらないブラウザなら「止めない」「止めて続行」の順で聞く（Recommended は付けず、無操作の自動続行は止めない扱い）。
  `stop` は利用者が選んだときだけ使い、止める直前に lock を読み直して SIGTERM だけを送る。
  userDataDir は末尾の `/` の有無を問わず照合し、相対パスや `~` の dir は照合できないので `LOCK=unknown`（止めない）を返す。
  SIGTERM を送れなかったときは待たずに `REFUSED=signal-failed` を返す

### Changed

- 画面のファイルの判定式を `scripts/lib/ui-paths.sh` にまとめ、ui-change-reminder.sh（hook）と ui-impact.sh で共有した。
  画面の層のディレクトリ（components / pages / app / routes / views / layouts / hooks / composables / store(s)）配下の .ts / .js / .mts / .mjs は ui-impact.sh でだけ数える。
  hook が鳴る範囲は変えていない
- browser_connect の読み取りを `scripts/lib/browser-connect.sh` にまとめ、起動ラッパ（launch-chrome-devtools.sh）と chrome-profile-lock.sh で共有した
- Claude in Chrome（利用者の実 Chrome プロファイルにつながる）を、`--autoConnect` と同じ書き込み系の歯止め（破壊的操作は既定で blocked）の対象に入れた

### Fixed

- `browser_connect` が `userDataDir=`（path が空）のとき、起動ラッパが空の `--userDataDir=` を MCP に渡していた。
  既定のプロファイルとして扱う

## [1.38.1] - 2026-10-19

### Fixed

- **`/commit` と `/pr` が SKILL.md を読ませておらず、手順を記憶で再現しうる作りだった**。command 名と skill 名が違う
  （`commit` → `git-commit-helper` / `pr` → `pr-creator`）ので、`/commit` でも `Skill` tool の `dev-workflow:commit` でも
  返るのは command 本文で、SKILL.md には届かない（GitHub issue #219 と同じ型）。本文の先頭に
  `${CLAUDE_PLUGIN_ROOT}/skills/<skill>/SKILL.md` を Read する 1 行を置いた
- **worktree-teardown の未コミット変更の選択肢が `git commit` を直接案内していた**。commit を選んだら `Skill` tool で
  `dev-workflow:git-commit-helper` を起動する

## [1.38.0] - 2026-10-09

### Added

- **pr-creator: 変更の要点を図にして PR に添付する Step 4.6 を足した**（GitHub issue #287）。Screenshots の添付（Step 4.5）は UI 変更を含む PR が対象で、添付するのも ui-verify で撮った画面だけだった。バックエンド中心で導出ロジックや集計の範囲を変える PR では、PR を作った後に手で図を作って `gh pr edit --attach` で足していた。差分の性質（処理の流れ・順序が変わる / レビューで判断が分かれる範囲がある / 層をまたぐ）から図が役立つと判定したら、根拠を添えて作るかを聞く（UI 変更の有無は問わない。`--no-diagrams` で止める）。作るなら 1〜2 枚の SVG を作業ツリーの外に書いて PNG にし、Step 4.5 と同じ `--attach` の経路で添付する。本文には「図で見る要点」の節を置き、各図の前に何についての図かを 1 行だけ書く。図に書いたテキストは Screenshots と同じ基準で機密を確認し（public repo なら業務の識別子も汎用の名前にする）、承認の提示（Step 4.95）に図の題とテキストを含める。pre-flight のチェックリストに説明図の行を足した
- **`scripts/svg-to-png.sh`: SVG を PNG に書き出す**。rsvg-convert が無い環境が多いので headless Chrome を代わりに使う（`CHROME_BIN` → PATH の google-chrome 系 → macOS のアプリの順に探す）。headless Chrome は撮影後もプロセスが残ることがあるため、PNG の大きさが 2 回続けて同じになった時点で止め、起動ごとの専用プロファイルを指すプロセスをまとめて止める（既定 30 秒で打ち切り。`SVG_TO_PNG_TIMEOUT`）。撮影範囲はルートの `width` / `height`、無ければ `viewBox`。変換できなかった図は `failed=` で返し、呼び出し側が SVG のまま添付する

## [1.37.0] - 2026-10-06

### Added

- **diagnose の Phase 3（仮説）で、knowledge vault の過去の知見を引く手順を足す**（任意・後方互換）。MCP ツール `search_knowledge` か `kvault` CLI があれば、症状のキーワード列で `purpose=diagnose` の recall を行い、関連ありの結果だけを仮説の候補として並べる。どちらも無ければ飛ばす。過去の原因は検証を省く理由にしない

## [1.36.0] - 2026-10-04

### Added

- **mod: `/worktree-gc-pane` — worktree の棚卸しをモデルを呼ばずにペインで行う**（`hooks/worktree-gc.tsx`）。worktree-gc の scan と reap は同梱スクリプトが決定的に行い、モデルがしていたのは表に整えることと承認を取ることだけだった。fetch → `scan.sh` の結果をペインに並べ、削除候補の行を選んで「dry-run で確認」→「削除する」と押す（押すことが承認）。`reap.sh` には scan の行をそのまま渡す（入力契約）。dry-run の後に選び直したら、もう一度 dry-run するまで削除ボタンは出ない。`--all [root]` ではリポごとに fetch してから scan し直し、userConfig の `worktree_gc_root` を渡す。Linear の Issue 状態で補う段は行わない（MCP が要る。スキルの Step 1.5）。ペインを描けない場所では表をテキストで返すだけで削除しない

## [1.35.0] - 2026-10-01

### Added

- worktree-gc の scan が、PR が無く未マージの worktree でも **clean で全コミットが push 済みなら reap 候補**にする（reason `pushed-clean` / #268）。`worktree remove` はブランチを消さず、コミットは remote にも残るので損失リスクが無い。review 残骸と通常の worktree で同じ基準を使う。これまでは PR 状態か Issue 状態でしか reap に倒れず、手で精査して `git worktree remove` を打っていた（同じ実行で 9 件）
  - push されていない行は keep のまま、損失リスクの中身を添える: `unpushed:<件数>` / `detached-no-remote`。dirty は従来どおり優先して keep
  - 出力に `unpushed` / `remote_branches` / `local_branches`（detached のみ）/ `last_commit` を足し、SKILL の表に最終コミット日と HEAD を含むブランチを並べる
  - 判定は remote 追跡ブランチに対してなので、SKILL の Step 1 で scan の直前に `git fetch --prune` する

## [1.34.10] - 2026-09-27

### Changed

- **worktree-gc の Issue ID の例を架空の接頭辞（`TEAM-1` / `TEAMB-123`）に替えた**（`scan.sh` のコメント・SKILL の
  Step 1.5 の例・この CHANGELOG の既存エントリ）。実運用のブランチ名から取った接頭辞が、公開リポジトリに業務の
  Issue トラッカーのチーム名として残っていた。抽出の正規表現と挙動は変えていない

## [1.34.9] - 2026-09-25

### Changed

- **diagnose が探索前に読む文脈に、bdd-spec の用語集 `features/all_spec.md` を足した**（無ければ黙る）

## [1.34.8] - 2026-09-25

### Changed

- **pr-creator の証跡を足した**（考え方は mattpocock/skills の in-progress `pr` から。文面は転載していない）:
  - 添付する撮影に ui-verify の tune モード（`tune-*`）を含め、`before.png` / `after.png` は対で並べる
  - バグ修正で diagnose の feedback loop を使ったなら、その 1 コマンドと修正前に赤・修正後に緑を「動作確認」に引用する
  - 備考に、列・公開 API・データの削除など取り返しのつかない変更だけ `不可逆: <何が>（<理由>）` を書く。意図的に
    やらないことは `このPRではやらない: <X>（<理由>）` の形にする（code-review がスコープ外として扱う）
  - 構造の変化が箇条書きで伝わらないときだけ、最小の図を 1 つ置く

## [1.34.7] - 2026-09-24

### Changed

- **diagnose で、仮説や修正方針が読んだ ADR とぶつかるなら id を挙げて明示するようにした**（黙って上書きしない）

## [1.34.6] - 2026-09-24

### Changed

- **diagnose で翻案時に落ちていた部分を補った**（翻案元 mattpocock/skills diagnosing-bugs の `ee8bae4`）。loop が作れない
  ときにユーザーへ頼むキャプチャに core dump を、計装の許可に本番（または再現する環境）への計装を足した。正解だった
  仮説は PR 本文にも残す（伏せ字の対象にも PR 本文を足した）。Phase 0 の「使う」の性能劣化を「以前より遅くなったという
  症状がある」ものと肯定形で書いた
- **Phase 4 の完了時に、確証した仮説・原因の `file:line`・修正方針を提示してから修正に入るようにした**。Phase 3 と同じく
  返答を待って止まらない（止めて承認を待つのは起動時に頼まれた場合だけ）。翻案元にも無い確認の機会で、止めない形にした

## [1.34.5] - 2026-09-24

### Fixed

- **push-reminder がクオートの外の「git push」という並びで誤って鳴っていた**。除外していたのはクオートの中だけで、
  正規表現が行頭（コマンドの位置）を求めていなかったので、`echo git push`・`grep -rn git push docs/` や、
  heredoc の本文（コミットメッセージに書いた行頭の `git push` など）でも注入していた。heredoc の本文を除き、
  複数行にまたがるクオートも除いたうえで、行頭か区切り（`;` `&` `|` `(` `$(` と then/do/else）の直後に来る
  `git ... push` だけを拾うようにした（環境変数の代入・`env` / `command` を挟む形は拾う）
- **64KB を超えるコマンドで push を見落としていた**。pipefail の下でコマンド文字列を `grep -q` にパイプで流していたので、
  grep が一致で抜けると printf が SIGPIPE で死に「一致なし」になっていた。here-string で渡すようにした

## [1.34.4] - 2026-09-24

### Fixed

- **diagnose の Phase 6 が、過去に入った原因を「診断した時刻」で failure-journal の candidates に書いていた**。
  retro は候補の `ts` をそのまま失敗の発生時刻として 30 日窓と「最後の還流より後の発生」を数えるので、
  還流前に入った失敗が還流後の再発に数えられ、窓の外の古い失敗が窓内に戻っていた。手順を
  `skills/diagnose/references/journal-candidate.md` に移して次のようにした:
  - 書くのは、このセッションより前の commit で入った原因で、その commit に `Co-Authored-By: Claude` があるものだけ
    （failure-journal が集めるのは Claude 自身の失敗）。このセッションで入れた原因は自己申告ルールの対象
  - `ts` は原因 commit の author date。`git show` の差分に欠陥が入っていることを確かめ、整形・移動だけの commit・
    merge commit・blame の `^` 付き（root か shallow clone の境界）は特定できていない扱いで書かない
  - append は `&&` で連結し、commit を解決できない・trailer が無い・日時が取れないときは何も書かない
    （旧手順は空の `ts` を書き込めた）。日時は `%at` を jq の `todate` で UTC・`Z` 終端に直し、
    `--no-show-signature` を付ける（`log.showSignature=true` の環境では署名の検証結果が日付の前に出る）
  - summary の末尾に `（由来 <短縮 sha>）` を付け、retro が diagnose の行を見分けて同じ原因の重複をまとめられるようにした
  - 候補の形式は failure-journal の journal-schema.md に SSoT pin で結んだ

## [1.34.3] - 2026-09-24

### Fixed

- **ui-verify を chrome-devtools-mcp 1.8.0〜1.10.0 の変更に追従させた**。同梱ラッパは `@latest` で起動するので本体は
  最新（1.10.1）で動いていたが、スキル側が古いままだった
  - 1.8.0 でページを操作するツールの `pageId` が既定で必須になったのに、SKILL.md / cheatsheet の呼び出し例が
    `pageId` なしだった。例に `pageId` を足し、ID の取り方（`new_page` / `navigate_page` の応答、`list_pages`）を明記。
    既存タブの ID を引く `list_pages` を allowed-tools に戻した（#28 で未使用として外していた）
  - tune モードで直す場所を `get_css_styles`（1.10.0 で追加）で特定するようにした。効いているルールと定義位置
    （ファイル:行）・上書きされたルールが返るので、grep で当たりを付けて効いていないルールを直す手戻りを防ぐ。
    これまで cheatsheet が案内していた `evaluate_script` + `getComputedStyle` は allowed-tools 外で許可確認が出ていた

## [1.34.2] - 2026-09-24

### Fixed

- **on-commit hook が、別リポジトリでの commit や失敗した commit でも `commit:created` を発行していた**。
  コマンド文字列に `git commit` があるだけで、この repo の古い HEAD を発行していた（`cd <別 repo> && git commit` /
  `git -C <別 repo> commit` / nothing to commit。実測で重複 6 件）。HEAD の reflog の最新エントリが直近 600 秒以内の
  commit（amend を除く）であるときだけ発行し、同じ sha を発行済みなら出さない。commit の時刻（`%ct`）は pre-commit
  hook の前に刻まれる（hook が長い repo では古く見える）ので使わず、hook の後に刻まれる reflog の時刻を使う

## [1.34.1] - 2026-09-24

### Fixed

- worktree-teardown: DB の drop 確認が取れないうちは Step 8 の `git worktree remove` にも進まない、を足した
  （1.34.0 の「マーカーを消さない」だけでは、gitignore された `envs/` ごと worktree が消えてマーカーも失われた）

## [1.34.0] - 2026-09-24

### Added

- **diagnose に「秘密情報を伏せる」節を追加**。mattpocock/skills の diagnosing-bugs が翻案後に足した Redact 節の翻案で、
  対象を広げた: トークン・認証ヘッダ・cookie などに加えて個人情報も伏せる。提示する出力だけでなく、残すもの
  （loop スクリプト・回帰テスト・コミットメッセージ・Phase 6 の journal / Issue）にも効かせる。loop は資格情報を
  環境変数で参照し、人間参加ループでは観測結果だけを貼ってもらう（サインインはユーザー側の手順に残す）
- diagnose の冒頭に翻案元と MIT の表示を 1 行置いた（許諾文は repo 直下の NOTICE）

### Fixed

- **git-commit-helper の staging-patterns が未ステージの変更を消す手順を指示していた**。パッチ適用に失敗したら
  `git checkout -- <file>` で「ステージをリセット」とあったが、これは index の内容で作業ツリーを上書きする。
  `git apply --cached` は失敗しても index を変えないので、戻す操作は要らないと書き直した。`--3way` の衝突だけは
  `git restore --staged <file>` で index を戻す。`git checkout -- <file>` と `--staged` なしの `git restore` は禁止と明記した
- worktree-setup / worktree-teardown が、DB クライアント（`psql` など）を permissions の deny で止めている環境で
  DB の作成・drop に進めなかった。拒否されたら回避せず、コマンドを提示してユーザーに手動で実行してもらう。
  teardown では drop の確認が取れるまでマーカーを消さない

## [1.33.1] - 2026-09-18

### Fixed

- mutation-nightly（GitHub issue #241）で生存した変異 7 件を潰した。worktree-gc scan の
  detached ahead / Issue 注記の空値 / PR 辞書の利用 / `--all` root の優先順位 / submodule 除外の 5 件は
  テストを追加し、等価変異 2 件（detached の merged 判定・detect-checkout の package.json 経路）は
  理由つき `mutation-ok` で外した（後者は 1 行に置けるよう port 読み取りを関数に切り出した。挙動は同じ）

## [1.33.0] - 2026-09-17

### Added

- **worktree-gc の `--all [root]` 横断走査**（GitHub issue #224）。find は main repo の発見にだけ使い、
  worktree の列挙は各 repo の `git worktree list` に委ねる（submodule の gitlink は common-dir が
  `.git/modules/` 配下なので main repo に採用されない）。root の既定は `DEV_WORKFLOW_WORKTREE_GC_ROOT` →
  `.claude/dev-workflow.json` の `worktree_gc_root` → `$HOME`。`--depth` で走査の深さを変える（effort xhigh / max は 6）。
  reap は行の `repo` を見て remove / prune するので、`--all` の出力をそのまま渡せる
- **review 残骸（detached）の掃除**（同 #224 / #223 の主目的）。ブランチを持たない worktree は HEAD の sha から
  `gh api commits/<sha>/pulls` で PR を引き、merged / closed なら reap 候補に載せる。親 review worktree が
  ネストした agent dir（`.claude/worktrees/`）を untracked として抱えて dirty keep になっていた点も直した
  （ネスト側は自分の行で dirty を持つ）。gh が無い / PR に紐づかない detached は従来どおり keep
- **PR 無しブランチの Issue 状態による判定補助**（GitHub issue #240）。ブランチ名の Issue ID（`TEAM-1` 型）を
  `issue.id` に載せ、`--issue-status <file>` で渡された状態（Linear の workflow state type が
  `completed` / `canceled`）なら「PR 無し・未マージ」ゲートを外して reap 候補に載せる。reasons に
  `issue-closed:<ID>:<状態>` / `issue-open:<ID>:<状態>` を添えるので Issue を開かずに判断できる。
  状態の取得は SKILL の Step 1.5 が Linear MCP で行い、未接続なら飛ばす（scan 自身は外部サービスを叩かない）

### Changed

- worktree-gc の scan はリポごとに `gh pr list --state all --limit 200` を 1 回引いて辞書化し、worktree ごとの
  `--head` 呼び出しは辞書に無いときだけにした

## [1.32.0] - 2026-09-17

### Added

- **ui-verify に Step 0「実行対象の checkout 判定」を追加**。main の clone か git worktree かを最初に判定し、
  dev server の port と「その port で LISTEN している process がこの checkout のものか」を確定してから進む。
  worktree で起動すると main（や別 worktree）が立てた dev server が同じ port に見え、port の占有だけで
  「起動中 → そのまま使う」と判定すると**別のコードを検証して pass を書く**。LISTEN process の cwd を
  checkout の toplevel と突き合わせて `ours` / `foreign` / `none` / `unknown` に分け、`foreign` は流用も kill もしない
  - 判定は同梱の `scripts/detect-checkout.sh` が行う（`KEY=VALUE` 出力。回帰テスト 18 件）
  - port は 引数 → worktree-setup の `envs/.frontend.env.worktree`（`FRONTEND_PORT`）→ `package.json` → 3000 の順
  - `worktree-unconfigured` では worktree-setup を 1 回提案する
  - verification.md の frontmatter に `checkout` / `toplevel` / `dev_port` / `server_match` を追加（`schema_version: 2`。
    pr-creator は追加フィールドを読まないので後方互換）

## [1.31.2] - 2026-09-15

### Fixed

- **pr-creator が repo の PR 分類・リスクラベル手順を実行しないまま PR を作ることがあった**（GitHub issue #234）。
  Step 1.4 は repo skill の手順を「desc 生成 / review / その他」に分けるが、分類がどれに入るか書いておらず、
  「review」側に落ちるとラベルも判定根拠も付かなかった。
  - PR の分類 → リスクラベル → 判定根拠の記入を 1 組の「その他」手順と明記した。分類はラベルを決める前段で review ではない
  - 実行時期を決めた: 分類と根拠は PR 番号が要らなければ Step 4 の body に含めて承認を通す。作成済み PR が前提なら作成後に実行し、根拠を追記した body は再承認してから更新する
  - Step 4.93 のチェックリスト 1 行目に、取り込んだ手順と実行時期を書かせる
  - Step 5 の作成後レポートに、取り込んだ手順ごとの `実行済み` / `未実行: <理由>` を出す

## [1.31.1] - 2026-09-13

### Changed

- **worktree-gc（scan.sh / reap.sh）と launch-chrome-devtools.sh の変異テスト耐性を強化**（GitHub issue #229）。
  mutation-nightly が拾った生存変異を潰すため CLI 回帰テストを追加した（挙動は不変）:
  - scan.sh: verdict 境界（origin/main 基準の merged / ahead / dirty）・primary 判定・live_unknown・
    JSON フィールド（branch / nested_parent / marker / db_guess / live_pids）の契約テスト
  - reap.sh: clean は dirty WARN を出さない / became-live（lsof 再確認で SKIP）のテスト
  - launch-chrome-devtools.sh: mise known-path 解決・project config からの browser_connect 読み取り・
    env が file に勝つことのテスト
  - 決定的に検証できない presence プローブ（lsof / psql）と等価変異には `# mutation-ok` を理由つきで付与
- **check-deps.sh の gh 版下限（2.99.0）判定にテストを追加**（#229）。gh スタブで古い版→WARN / 新しい版→無警告を検証

## [1.31.0] - 2026-09-13

### Added

- **ui-verify の verify モードで全ケースの verdict を必須化**（GitHub issue #228）。正常系だけ通して完了しても
  検知されなかったため、次の 3 点を構造化した:
  - **coverage 宣言**: ケース列挙の時点で種別（正常 / 準正常 / 異常）ごとの件数と固定 5 項目の該当・非該当を
    表で出す。準正常 / 異常が 0 件なら件数ではなく**落とした理由**を書く（「該当なし」では通さない）
  - **verdict の空欄禁止**: 列挙した全ケースに pass / fail / blocked を付けるまで完了にしない。実行しなかった
    ケースは空欄ではなく `blocked` + 理由で残す（正常系だけで打ち切った事実が表に出る）
  - **未カバーの明記**: 準正常 / 異常が 1 件も pass していなければ `未カバー` をサマリと verification.md の
    両方に書く。verification.md に `## カバレッジ` セクション（種別 × pass/fail/blocked の集計 + 固定 5 項目 +
    未カバー行）を追加し、pr-creator がこの行を PR 本文へ転記する
- **pr-creator に必須サブステップの pre-flight ゲート（Step 4.93）を追加**（GitHub issue #226）。必須と明記した
  手順が実行側の判断で黙って任意に格下げされる穴を塞ぐ。Step 4.95 の提示前に 7 行のチェックリストを出力し、
  各行を `done` / `N-A: 理由` で埋めるまで提示へ進めない fail-closed ゲート:
  - 対象は Step 1.4（repo 固有 PR skill の取り込み）/ 4.3（writing-polish）/ 動作確認の大セクション生成 /
    未カバー行の転記 / 4.5（Screenshots）/ 4.7（三要素セルフチェック）/ 4.9（body の機械検証）
  - 4.7・4.9 は `N-A` 不可。writing-polish は「インストール済みかつ未適用」を `N-A` にできない
  - body に及ぶ修正で 4.3 → 4.7 → 4.9 をやり直した場合はゲートも再出力する
  - 動作確認は `## 動作確認` の大セクションとして生成する（チェックリスト 1 行へ潰さない）ことを本文と厳守ルールに明記

## [1.30.0] - 2026-09-12

### Changed

- **ui-verify の verify モードを実機 E2E に置き換え**。console/network の smoke test から、正常・準正常・異常系を
  実機ブラウザで通して合否（pass/fail/blocked）と証跡を `.claude/verification/<branch>.md` に残す形にした。
  設計: `.claude/designs/20260912-e2e-verify-comment-polish-pr-flow.md` (A)。
  - **ブラウザ基盤の優先順位**: 認証不要=chrome-devtools / 認証必要=chrome-devtools `--autoConnect`（実 Chrome の
    ログイン状態を再利用）→ Claude Browser → Claude in Chrome → ログインだけ人間。allowed-tools に 3 系統を追加。
  - **ケース列挙**: spec.md → Issue 本文 → diff 推定 → 固定 5 項目（入力エラー/空状態/権限なし/通信失敗/二重送信）を
    重ねる。`${CLAUDE_EFFORT}` で diff 推定の有無を段階化。提示して確認してから実行。
  - **書き込み系の歯止めを 2 段に**: 本番 URL 不可に加え、autoConnect/実 Chrome 基盤では破壊的操作を既定 blocked とし、
    dev backend が隔離環境であることをユーザー確認したときだけ解禁する。
  - **証跡**: E2E の合否は実機のみ。スクショは chrome-devtools / Storybook、動画は Playwright recordVideo で撮る
    （撮影係であって E2E 代替にしない）。autoConnect 証跡は実ユーザー情報を含みやすいので既定で PR 添付対象外。
  - **アカウント切替対策**: 起動時に `expected_user` を確定・記録し、表示ユーザー名と照合して違えば停止。
- **pr-creator が動作確認セクションを `.claude/verification/<branch>.md` から生成**。差分からの推測をやめ、実機 E2E の
  ケース・合否・証跡を転記する。`head` の鮮度を 3 値判定（新鮮 / 祖先（(sha 時点) 注記）/ 乖離（再実行推奨））し、
  rebase・amend・force-push で記録 sha が orphan になった場合に黙ってフレッシュ扱いしない。
- **pr-creator の概要を What/Why/Outcome の bullet 3 本に変更**（散文 1〜2 文から）。テンプレが散文を要求する repo は
  テンプレ優先。Step 4.7 のセルフチェックを「3 bullet が空でないか」に単純化。
- **pr-creator が repo 固有の PR オーケストレーション skill/command を取り込む**。`.claude/skills` / `.claude/commands` の
  description から PR 関連を拾い、desc 生成と review 以外の手順（push・ラベル・reviewer 割当・通知）を取り込む。
  floor（承認ゲート・機密チェック・ローカルパス非出力・AI 署名禁止）は repo 規約でも上書きしない。

### Fixed

- **chrome-devtools MCP の起動ラッパ `scripts/launch-chrome-devtools.sh` を追加**。GUI app の痩せた PATH で `npx` が
  ENOENT になる問題に対し、mise / nvm / volta 経路から npx を解決する。`.mcp.json` を `command: "bash"` +
  `${CLAUDE_PLUGIN_ROOT}/scripts/...` 経由に変更し、`userConfig.browser_connect` を `env` 展開で渡す。
- **check-deps に gh の版下限（2.99.0）チェックを追加**。未満だと pr-creator の `--attach` が使えず添付が手動になる旨を WARN。
  launcher 検査を `--check`（npx 解決可否）方式に変更（`command: "bash"` では素通りするため）。

## [1.29.0] - 2026-09-12

### Added

- **worktree-gc スキルを追加**（GitHub issue #223）。散らばった git worktree を横断検出・分類・安全確認して一括削除する棚卸し。
  `scan.sh`（副作用なしの列挙・1 行 1 JSON）→ 承認 → `reap.sh`（承認済み行のみ削除）の 2 段構成で、
  承認の表に出したものだけが消えることを入力契約で担保する（列挙と実行の分離: ADR-20260912142858）。
  - 安全ゲート（self / primary-worktree / dirty / 生存プロセス / PR open / 未マージ / ahead）を 1 つでも満たせば keep。
    PR が merged/closed なら ahead が正でも reap（統合ブランチ経由 merge の落とし穴）
  - DB drop は marker（`envs/.backend.env.worktree` の `DB_NAME`）のある行のみ。名前一致は所有権を証明しないため
    marker 無し行の DB には触れない
  - reap は削除直前に生存プロセスを再取得（became-live race）し、scan 後に消えた path は SKIP する。
    branch / path 等の外部入力はシェルで再評価しない（`detect-dev-worktree.sh` と同じ脅威モデル）
  - MVP は現リポのみ。PC 全体を横断する `--all` は未実装（設計は `.claude/designs/20260912-worktree-gc-skill.md` の open に記載）

## [1.28.0] - 2026-09-10

### Changed

- **pr-creator の Screenshots 添付を `gh pr create --attach` に切り替えた**（gh 2.99.0 で追加）。
  従来は `upload-screenshots.sh` が専用ブランチ `cc-screenshots` に Contents API で画像を push し、
  raw URL を本文に埋めていた。この方式は private repo で描画されず、承認前にアップロードするので
  「中止」後もリモートに画像が残っていた。新方式は本文にローカルパスで画像参照を書き、PR 作成時に gh が
  アップロード先 URL へ書き換える。承認後に 1 コマンドで送るのでリモートに残骸が出ず、
  動画（mp4 / mov / webm）も添付できる
  - 前提条件に「gh が `--attach` に対応」「base リポジトリへの WRITE 以上」を追加。満たさなければ添付を skip し、手動添付を案内する
  - Step 4.9 の gitignored パス検出は、`--attach` に渡したパスへの参照だけを検査対象から外す（渡し忘れた参照は引き続き検出する）
  - `--attach` 付きで exit 非ゼロになった場合に二重作成を避ける確認手順と、github MCP フォールバック時（アップロード不可）の再承認を追加

### Removed

- `hooks/scripts/upload-screenshots.sh` と `cc-screenshots` ブランチ運用。既存リポジトリの `cc-screenshots` ブランチは自動削除しないので、不要なら手動で消す

## [1.27.3] - 2026-09-06

### Fixed

- **同名 command の本文に SKILL.md への Read 誘導を置いた**（GitHub issue #219）。command 名と skill 名が
  同名だと `Skill plugin:name` で呼んでも**注入されるのは command 本文**で、SKILL.md には到達しない
  （#206 の本文版）。本文が「X スキルを使って」だけだと model は記憶で手順を再現するか cache を
  `ls | head -1` で掴む — 実測（2026-09-06）では辞書順で旧版を掴み、publish まで丸ごと落ちた。
  `${CLAUDE_PLUGIN_ROOT}` が展開されていない場合の解決先（`installed_plugins.json` の `installPath`）も
  本文に書いた。`validate_plugin_quality.py` の `skill-hop-cmd` が error で強制する。対象: `diagnose` / `ui-verify`

## [1.27.2] - 2026-09-05

### Fixed

- **同名 command の description に `トリガー:` を複製した**（GitHub issue #206）。command 名と skill 名が
  同名だと、スキル選択の一覧に載るのは `commands/*.md` の description だけで **`SKILL.md` 側は
  router に届かない**。`トリガー:` 必須の規約は SKILL.md にだけ掛かっていたので、字面は通るが
  ルーティングには効いていなかった。対象: `diagnose` / `ui-verify`。
  - **移動ではなく複製**（SKILL.md 側は残す） — `check_router_trigger_drift` が SKILL.md の
    `トリガー:` を入力にしており、移動するとその機械ガードが沈黙する
  - 引用符なしの description に `トリガー:` を足すと YAML の `key: value` と解釈されて frontmatter が
    壊れるので、二重引用符で囲んだ（既存の書式に揃えた）
  - `validate_plugin_quality.py` が同名ペアの commands 側にも `トリガー:` 必須を error で強制する
    （`[trigger-cmd]`）

## [1.27.1] - 2026-09-02

### Fixed

- **`pr-creator` の Linear 連携でコメントも取得するようにした**（GitHub issue #202）。
  `get_issue` だけで description を生成していたため、実装中に決まった仕様変更・スコープ削減
  （Linear では本文に反映されずコメントに残る）が PR の説明に載らず、**実際の差分とずれた
  説明**が出ていた。`list_comments` をセットで呼んで description 生成の材料に含める。
  返却が上限に達した回は古いコメントを読めていないとレポートに添える。
  Linear MCP 未接続時のフォールバック（コミット履歴から生成）はそのまま

## [1.27.0] - 2026-08-31

### Fixed

- **`check-deps.sh` の chrome-devtools 検査が構造的に嘘をついていたのを直した**。
  `check_mcp` の探索対象に同梱 `${CLAUDE_PLUGIN_ROOT}/.mcp.json` が入っている（v1.23.1 で
  「同梱を検知できず常時 WARN」を直した際に追加）ため `found` が**恒真**で、`check_cli` は
  `required=false` の else が無く**完全に無言**だった。結果、npx を持たない機体で
  chrome-devtools が ENOENT で起動に失敗しているのに、SessionStart の依存チェックは
  **ERROR も WARN も 0 件**になっていた。設定の有無（`check_mcp`）と起動可能性を分離し、
  同梱 MCP の launcher が PATH から引けなければ警告する `check_bundled_mcp_launcher` を追加。
  あわせて `check_cli` に else を足してオプション依存の不在も報告する。
  検査は `.claude/.ui-verify-enabled` があるときだけ走らせる（node の無い機体で毎セッション
  鳴らすと「WARN が出たときだけ行動する」契約が壊れるため — `docs/rule-placement.md`）
- **`ui-verify` SKILL.md Step 2 の `wait_for` 誤用を修正**。「`wait_for` で HTTP が応答するまで
  待機」と書いていたが、実体は `waitForTextOnPage`（**ページ上のテキスト出現待ち**）で疎通待ちには
  使えない。dev server の起動待ちを Bash の curl ループに置き換えた
- **cheatsheet の `wait_for` 呼び出し例が schema 違反だったのを修正**。`text` は
  `array(string).min(1)` が必須で、初出時から誤って文字列単体を渡す例を載せていた
- **cheatsheet の「既定で headless Chrome を起動」を訂正**。`--headless` は既定 false で
  実際には画面に Chrome ウィンドウが開く。プロファイルも `--isolated` 既定 false のため
  `$HOME/.cache/chrome-devtools-mcp/chrome-profile` に永続し、「毎回まっさらで安全」ではない

### Added

- **`emulate` を `ui-verify` の allowed-tools に復帰**（skill / command 同時。12 → 13）。
  v1.10.0 の Permission Pruning（28 → 15）で落としていたが、`--viewports=light,dark` の
  テーマ撮影は `emulate(colorScheme:)` が唯一のプロジェクト非依存な経路で、
  撮影機能が「UI トグルを操作できる場合のみ動く」degraded 状態になっていた。
  SKILL.md のテーマ撮影手順と cheatsheet の `emulate` 節（`colorScheme` / `viewport`）も具体化
- `check-deps.sh` の ui-verify 依存検査に回帰テストを追加
  （`test_dev_workflow_hooks.py::CheckDepsUiVerifyTest`。黙る条件 2 本 + 鳴る条件 3 本）

## [1.26.2] - 2026-08-28

### Changed

- **`plugin.json` の description を 624 → 173 字に圧縮した**（GitHub issue #183 /
  設計 `.claude/designs/20260610-plugin-description-diet.md`）。description は「これは何の
  プラグインか」を伝える 1〜2 文だが、バージョンアップごとに機能詳細を積層してリリースノート化
  していた。落とした詳細は CHANGELOG / README / SKILL.md に既出で情報は失われない。
  あわせて `validate_plugin_quality.py` に 400 字の上限検査（非ブロッキング warning）を追加し、
  再発を機械強制に寄せた

## [1.26.1] - 2026-08-27

### Fixed

- **`tdd-phase-gate` の恒常的な誤警告を消した**（GitHub issue #180）。テストファイルの
  探索候補が手書きの 9 通りで「場所 × 命名」の直積になっておらず、`tests/` 配下は
  `.test.` と `test_` しか探していなかった。そのため **`tests/foo.spec.ts` 構成の
  プロジェクトはテストが実在しても常に警告**が出ていた（README は直積を宣言しており、
  実装だけが狭かった）。恒常的な偽警告は「⚠️ が出たときだけ行動する」契約を壊す
  （`docs/rule-placement.md`）
- **`jq` 不在時の fallback で自己判定が死んでいたのを直した**（同 issue）。jq 分岐は
  `|| true` 済みだったが grep fallback 側に無く、対象キーを欠く payload
  （**まさに自己判定二重ゲートが受け持つべきケース**）で grep の exit 1 が safe-hook の
  ERR trap を踏み、以降を実行せず exit 0 していた。対象は `on-commit.sh` /
  `push-reminder.sh` / `ui-verify-gate.sh` / `tdd-phase-gate.sh` / `ui-change-reminder.sh`
  の 5 本。`doc-freshness` の同型 fallback は `|| true` 済みで、書き方が割れていた

## [1.26.0] - 2026-08-20

### Removed
- **`git-commit-helper` の Step 4.5「UI 変更時の自動確認」を削除**。UI 差分を検知して AskUserQuestion（desktop 1 枚 / 複数 viewport / ローカル目視済み / スキップ）で撮影を確認していたが、コミットのたびに選択 UI が通常のチャット入力を奪うコストに撮影の価値が見合わない。commit 直前の通知は PreToolUse の `ui-verify-gate.sh`（非ブロッキング・additionalContext）だけに一本化する。撮影自体は `/ui-verify snap` と `pr-creator` Step 4.5（PR body への添付）に残る
- 上記に伴い `git-commit-helper` skill / `commit` command の allowed-tools から `AskUserQuestion` を削除（本スキルでの唯一の用途だったため）

### Changed
- **pending flag（`.claude/.ui-verify-pending`）3 値仕様の正本を `ui-verify/SKILL.md` に移設**（旧正本は削除した git-commit-helper Step 4.5）。`verified-local` の書き込み主体を「git-commit-helper のユーザー選択」から「手動（撮影せず黙らせたいとき）」に変更し、コマンド例を明記
- `ui-verify-gate.sh` の reminder 文言から git-commit-helper Step 4.5 への案内を削除し、`verified-local` の手動書き込み / flag 削除の 2 経路に変更

## [1.25.1] - 2026-08-17

### Fixed
- **`on-commit.sh` が Conventional Commits 形式でないメッセージで `commit:created` を publish していなかった**。type 抽出の `grep` が非マッチで exit 1 を返し、safe-hook の ERR trap が発火して publish 前に exit 0 していた（`[ -z "$TYPE" ] && TYPE="other"` のフォールバックに到達しない）。`|| true` を追加
- **同 hook が最初のコミット（親なし）で invalid JSON を event log に書いていた**。`grep -c` は 0 件でも `0` を出力したうえで exit 1 するため `|| echo 0` が二重に効き `"files":00` になっていた。event log の 1 行が壊れると読み手が丸ごとパースできなくなる。`|| true` + 数値検証に変更
- 同 hook が最初のコミットの変更ファイル数を 0 と数えていた（`diff-tree` に `--root` が無く親なしコミットで空になる）

## [1.25.0] - 2026-07-29

### Added
- **diagnose スキル / コマンドを新規追加**（mattpocock/skills の diagnosing-bugs を翻案）。厄介なバグ・性能劣化を feedback loop 駆動の 6 Phase 規律（loop 構築 → 再現+最小化 → ランク付き反証可能仮説 3〜5 → `[DEBUG-xxxx]` タグ付き計装 → 正しい seam での回帰テスト+修正 → 後始末+post-mortem）で診断する。「red-capable な 1 コマンドが存在するまで仮説フェーズに進まない」を進入条件として強制。`${CLAUDE_EFFORT}` で loop 投資・仮説数を段階化。post-mortem は failure-journal（candidates.jsonl 追記）と issue-workflow（follow-up / issue 起票提案）へ dormant 還流。多段 agent は不採用（状態を引き継ぐ逐次規律のため — pipeline-design 採否注記を SKILL.md に明記）。新規追加の根拠（component-addition-advisor 判定）: 既存 5 skill のいずれともトリガーが意味的に重ならず、リポジトリ全体にも診断系 skill が存在しない（隣接は ui-verify の console/network 監視のみ）

## [1.24.0] - 2026-07-28

### Added
- **pr-creator に PR 作成前のユーザー承認ゲートを追加（Step 4.95・必須）**: `gh pr create` の直前に最終版の title / body 全文・draft 種別を提示し、AskUserQuestion（作成する / 修正したい / 中止）で明示承認を得る。承認なしの PR 作成は禁止（厳守ルールにも明記）。省略できる唯一の例外は、ユーザーが同一セッション内で承認プロセスの省略を明示した場合のみ（曖昧・包括的な指示は例外にしない）。修正時は修正内容に応じて再入点を分岐（本文修正 → 推敲 4.3 → 三要素 4.7 → 機械検証 4.9 → 再確認 / Screenshots 変更 → 4.5 / title・draft のみ → 4.9）し再確認を通す。中止時はアップロード済み screenshots の残存を開示し削除を確認する。gh 失敗かつ github MCP 未設定のフォールバックは最小 body 作成をやめ、承認済み body の手動作成案内（または再承認）に変更
- **pr-creator に作業リポジトリの PR 作成ルール遵守を追加（Step 1 拡張）**: PR テンプレートに加えて CONTRIBUTING.md / リポジトリの CLAUDE.md / docs 配下の PR 関連 doc（grep で最大 3 件に決定的に絞り込み）から PR 規約を収集し、本スキル既定と矛盾する場合はリポジトリ側を優先する。優先できるのはタイトル形式・本文言語 / 構成・base・draft 可否・ラベル / レビュアー・マージ方式の限定列挙のみで、承認ゲート・ローカルパス非出力・機密チェック・AI 署名禁止は上書き不可の floor。上書きした点は承認時に明示（黙って上書きしない）

### Changed
- **pr-creator の writing-polish 推敲タイミングを「body 最終形の確定後（Step 4.7 の後・4.9 の前）」に明確化**: 承認ゲート導入に伴い、Screenshots 追記（4.5）や三要素書き直し（4.7）の後の本文にも推敲が効くよう実行位置を規定（未推敲の本文を承認提示しない）
- **pr-creator の draft 種別を提示連動に変更**: `gh pr create --draft` / MCP `draft: true` の固定をやめ、Step 4.95 で提示した種別どおりに作成する（リポジトリ規約が非 draft を指定するケースに対応）

## [1.23.4] - 2026-07-23

### Changed
- **git-commit-helper の allowed-tools から未使用の Glob / Grep を削除**（skill / command の両方。対象特定は全て git コマンド（Bash 経由）で行い、ツールとしてのファイル探索・内容検索フローがない。/quality-check の最小性チェックで検出）

## [1.23.3] - 2026-07-22

### Fixed
- **ui-verify の chrome-devtools MCP ツール名を実行時の実名に修正**（プラグイン同梱 MCP は `mcp__chrome-devtools__*` でなく `mcp__plugin_dev-workflow_chrome-devtools__*` として公開される。旧表記だと allowed-tools の allowlist が空振りして permission プロンプトが増え、本文のツール名も実在名と不一致だった。SKILL.md / commands / cheatsheet の 34 箇所を更新）
- **ui-verify-gate.sh / tdd-phase-gate.sh の注入方式を additionalContext に統一**（push-reminder.sh が実測済みの「PreToolUse の plain stdout は到達保証が弱い」問題に対し、同一プラグイン内で plain stdout のまま残っていた 2 本を `safe_hook_emit_context` へ移行）
- **safe-hook.sh: `event_bus_publish` の payload 省略時デフォルトが壊れた JSON になるバグを修正**（`${2:-{\}}` が `{}` でなく文字列 `{\}` に展開され invalid JSON 行が書かれていた。正本 `.claude-plugin/lib/safe-hook.sh` の修正を全プラグインへ同期）

## [1.23.2] - 2026-07-16

### Fixed
- `push-reminder.sh` が全 Bash 呼び出しで reminder を注入する暴発を修正。hooks.json の `if: "Bash(git push *)"` が実行環境によって評価されないことが実測されたため、スクリプト内で `tool_input.command` から `git push` を自己判定する二重ゲートを追加（`on-commit.sh` と同方式）
- `ui-verify-gate.sh` にも同様の `git commit` 自己判定を追加（`if:` 不発時に UI 検証有効プロジェクトで全 Bash に reminder を撒く潜在暴発の予防）
- push reminder の文言を `/self-review` から `/code-review:self-review` に修正（名前空間なしだと旧グローバル skill に解決される衝突の回避）
- command 自己判定の精度を強化（push-reminder / ui-verify-gate / on-commit の 3 スクリプト共通）: クオート内文字列を除去してから判定（コミットメッセージ中の "git push" / "--amend" 言及での誤発火・誤除外を防止）し、`git -C <dir> push` 等グローバルオプション経由の形式も判定対象に追加

## [1.23.1] - 2026-07-02

### Fixed
- git push reminder hook を インライン `echo` から safe-hook 経由スクリプト（`hooks/scripts/push-reminder.sh`）に置き換え。stdin を消費し `additionalContext`（`safe_hook_emit_context`）で reminder を注入する形に統一（PreToolUse の plain stdout は Claude への到達保証が弱いため）
- `hooks/scripts/check-deps.sh` の chrome-devtools MCP チェックが同梱 `.mcp.json`（`${CLAUDE_PLUGIN_ROOT}/.mcp.json`、alwaysLoad 配布）を検知できず常時 WARN していた問題を修正。`check_mcp` の探索対象に同梱 `.mcp.json` を追加
- `git-commit-helper` の description から「Git専門エージェント」の含意を除去（実装はメインコンテキストで完結し Agent を起動しない）

### Changed
- writing-polish 連携を `_requirements`（`type: plugin, required: false`）と `check-deps.sh`（`check_plugin "writing-polish"`）に宣言。未インストール時は SessionStart で WARN、pr-creator / git-commit-helper の推敲連携は skip（従来通り）
- `worktree-setup` / `worktree-teardown` の allowed-tools を実使用（Bash / Read のみ）に最小化。本文で未使用の Write / Edit / Glob / Grep を削除（処理はすべて Bash コマンド経由）

## [1.23.0] - 2026-06-26

### Changed
- pr-creator Step 4.3 の writing-polish 連携を opt-in → 必須に強化（インストール時は PR 本文をユーザー提示前に必ず推敲。未インストール時のみ skip）

## [1.22.0] - 2026-06-26

### Changed
- **スクリーンショットのホスト先を GitHub Release から専用ブランチに変更**（`hooks/scripts/upload-screenshots.sh`）。従来は `gh release create cc-screenshots --prerelease` で画像をホストしていたが、**GitHub Release は必ず git tag を伴う**ため `cc-screenshots` タグが生成され、リリース運用の tag 一覧・`claude plugin tag` と混ざる問題があった
  - tag を一切作らず、Contents API（`gh api -X PUT repos/{repo}/contents/...`）で専用ブランチ `cc-screenshots`（orphan・リポジトリソースを含まない）に画像を push し、`raw.githubusercontent.com` の URL を返す方式に変更
  - branch が無ければ orphan branch を初回自動作成（idempotent）。同名ファイルは既存 sha を引いて上書き
  - 出力契約（`<filename><TAB><url>`）は据え置きのため `pr-creator` 側の利用は非破壊。第2引数を `[release-tag]` から `[branch]` にリネーム（デフォルト `cc-screenshots`）
  - `pr-creator` SKILL の Screenshots 添付セクション・機密チェックリストの文言を release → ブランチに更新。raw URL は **public repo でのみ** PR 上に描画される旨を明記（private repo では release download URL と同様に認証が要りインライン描画されない＝従来同等）
  - 既存のアップロード失敗フォールバック（手動ドラッグ&ドロップ案内）は据え置き

## [1.21.2] - 2026-06-25

### Fixed
- `hooks/scripts/on-commit.sh` の変更ファイル数カウントがマージコミットで 0 になっていたのを、`git diff-tree -m --first-parent` で第一親との差分を数えるよう修正（`commit:created` payload の `files` 精度向上）

## [1.21.1] - 2026-06-15

### Changed
- README を全 command / skill（ui-verify / worktree-setup / worktree-teardown 含む）構成に同期、Version 行を撤去

## [1.21.0] - 2026-06-08

### Added
- `pr-creator` に **Step 4.7「概要の三要素セルフチェック」** を追加。`gh pr create` の前に概要が What / Why / Outcome を各々明示しているか自己点検し、欠けていれば `git diff` / コミット履歴 / Linear Issue から補って書き直す（埋まらなければ `AskUserQuestion`）。brevity 優先で 3 要素が暗黙化される事故を生成後に機械的に拾う

### Changed
- `pr-creator` の Step 4 と厳守ルールに **字数制約（1〜2 文）と三要素の両立** を明記。「概要は 1〜2 文」という上限が「概要は What/Why/Outcome の 3 要素を満たす」要件と運用上ぶつかり、エージェントが brevity を優先して Why / Outcome を暗黙化・省略し What 中心の 1 文に畳む事象（複数回再発）への対応。1〜2 文に収めつつ 3 要素を各々明示する両立を必須化し、3 要素が収まらない場合は概要が長いのではなく PR が大きすぎるサインとして分割を促す
- `description-guide.md`「概要」セクションに **brevity と三要素の両立** の小節を追加。3 要素を 1〜2 文に畳むテンプレ（`〜で〜できなかった(Why)ので、〜を〜して修正し(What)、〜になる(Outcome)`）と、字数を優先して Why / Outcome を省略した避けたい例 / 3 要素を明示した良い例を併記

## [1.20.0] - 2026-06-05

### Added
- `pr-creator` の Step 4.9 PR body 検証に **ローカル限定ドキュメント参照の advisory 検出**（非 fail-fast）を追加。既存の gitignored パス検出（regex + `git check-ignore`）はパス文字列前提のため、「knowledge に詳細」「設計メモ参照」のようなパスを伴わない自然言語の誘導をすり抜けていた。レビュアーが開けないローカルドキュメント（`.claude/` 配下の knowledge / plans / issues 等）への言及語を拾い、要点のインライン要約を促す warning を出す。一般語としての `knowledge` / `plan` での誤検知を避けるため PR 作成は止めない advisory に留めた

### Changed
- `pr-creator` の厳守ルールと `description-guide.md`（「情報の集め方」「ありがちな書き方の失敗」）に、**パス文字列の有無に関わらずローカル限定ドキュメントを本文参照しない**原則を明記。参照させるのではなく必要な情報を本文へインライン要約する方針を追記

## [1.19.1] - 2026-06-05

### Fixed
- `check-deps.sh` の `check_mcp` が user スコープ（`claude mcp add -s user` で `~/.claude.json` の `.mcpServers` に書かれる MCP）を検知できず、設定・接続済みでも「未設定」と誤検知していた問題を修正。既存の `~/.claude/mcp.json` / `.mcp.json` の grep 近似チェックの前に、`jq` で `~/.claude.json` の `.mcpServers` を厳密に確認する処理を前置（grep ではなく `has($n)` を使うのは、`~/.claude.json` に会話ログ等が含まれ単純 grep だと無関係箇所に誤マッチするため）。`~/.claude/mcp.json` 不在環境で chrome-devtools が WARN になる誤検知を解消

## [1.19.0] - 2026-06-03

### Added
- `git-commit-helper` の `staging-patterns.md` に **subject 行（description）の品質規約** を追加（Google eng-practices "Writing good CL descriptions"）。subject はそれ単体で変更内容が分かる完結文にする原則と、`fix: バグ修正` / `fix: build` / `chore: 対応` / `refactor: いろいろ整理` / `docs: 修正` などの曖昧 subject 禁止例カタログ（改善例つき）を明文化。git log / version history に単独で残る subject の検索性を高める

## [1.18.1] - 2026-06-03

### Changed
- `git-commit-helper` の分割判定（Step 2）に **コミット粒度と PR 粒度の 2 層モデル** を明記。コミットは原子分割（実装コミットとテストコミットを分ける）しつつ、レビュー単位（PR）の中では実装とテストを揃え、テストだけを別 PR に切り出さない self-contained 原則を追記（Google eng-practices "Small CLs: include related test code"）。`git-commit-helper`（「実装とテストを必ず分割」）と `pr-creator`（「テストだけ別 PR に切り出さない」）の見かけ上の不整合を解消

## [1.18.0] - 2026-06-03

### Added
- `pr-creator` / `git-commit-helper` に **writing-polish soft 連携**（opt-in）を追加。`pr-creator` Step 4.3 で PR 本文(description)を、`git-commit-helper` Step 4.2 でコミットメッセージ description を、ユーザー提示/コミット実行の直前に `writing-polish:writing-polish` へ `--embed` 委譲して推敲する（`--tone pr` / `--tone commit`）。`$HOME/.claude/settings.json` の `"writing-polish@` 有無で判定し、未導入時は本ステップを完全に skip して従来動作を維持（dormant・後方互換 100%）。推敲結果が各スキルの厳守ルール（PR テンプレート構造 / `<type>(<scope>):` prefix / AI 署名禁止 等）に違反する場合は破棄し元案を使う
- `pr-creator` / `git-commit-helper` の SKILL.md および対応 command（`commands/pr.md` / `commands/commit.md`）の `allowed-tools` に `Skill` を追加（上記委譲呼び出し用）

## [1.17.0] - 2026-05-29

### Added
- **PostToolUse 自動 lint チェーン**（#53）。`hooks/scripts/post-format-lint.sh` が Edit|Write|MultiEdit で発火し、`fmt-fix → lint-fix → check` の 3 段を実行。fix 段は黙って直し、check 段で残った違反だけを `decision:"block"` で Claude に返す。**opt-in**（`.claude/dev-workflow.json` の `lint.enabled=true` 時のみ動作、未設定は完全 dormant）
- `hooks/lib/json-block.sh`: `emit_block_json` 共通フォーマッタ。block 出力 JSON を一元化し、check 出力は `head -20` + 総行数注記で context 浪費を防止
- `hooks/lib/path-guard.sh`: `path_guard_is_excluded`（node_modules / dist / build / vendor / lock 等を早期除外）と `path_guard_ext`（拡張子抽出）
- `references/lint-config.md`: `.claude/dev-workflow.json` の lint 設定スキーマ・3 段チェーン・既知の制約を明記

### Changed
- `skills/pr-creator/SKILL.md` の厳守ルールに **本文量の bullet 上限を数値化**（概要 1〜2 文 / 変更点 1〜5 bullet / レビューポイント 1〜3 件）を追加。質的記述だけだと冗長化するため数値で制限（#53）

### Notes
- #53 の「agent-neutral hook 化」は既に exec 形式 + bash 外出し済みのため対応不要（破壊的移行なし）。「worktree-setup / teardown skill」は v1.16.0 で実装済み。Codex 互換テンプレ配布は実需要が出るまで見送り

## [1.16.0] - 2026-05-28

### Added
- `worktree-setup` skill: git worktree ベースの並列開発環境セットアップ。3 状態マトリクス（main / worktree-ready / worktree-unconfigured）で分岐し、`GIT_DIR != GIT_COMMON_DIR` + env マーカー（`envs/.backend.env.worktree`）で冪等判定。DB 名 / port を worktree 名から動的割当。references に state-matrix / env-templates / port-allocation / db-naming を同梱（#50）
- `worktree-teardown` skill: worktree 破棄時の cleanup チェックリスト（プロセス停止 / DB drop / port 解放 / env 削除 / uncommitted 確認 / git worktree remove）を順次確認し、teardown 漏れ（DB drop 失敗・port leak）を WARNING で検知（#50）

### Changed
- `ui-verify` SKILL.md の「dev server ライフサイクル」セクションを issue #38 の構造に揃えて補強。セッション中の dev server 保持を明文化、検出ロジックを `lsof -i :$DEV_PORT -t` ベースで提示、検証ごとの再起動による HMR 断絶・認証再ハンドシェイク・port 競合ループ（1 セッションで 4 回再起動の実例）を防止（#38）

## [1.15.0] - 2026-05-26

### Added
- `skills/pr-creator/references/description-guide.md` に「変更の粒度を小さく保つ（Small CL）」セクションを追加（Google Engineering Practices の small-cls 由来）。単一目的・行数目安（~100 快適 / ~400 要注意 / 1000 超は過大）・リファクタと機能変更の分離・revert 可能性・許容される例外を明文化
- `skills/pr-creator/SKILL.md` Step 2 に diff の規模把握（`--shortstat`）と、目安超過時（400 行超 または 10 ファイル超）にレポート末尾へ分割検討の advisory を添える手順を追加。PR 作成自体は止めない non-blocking な扱い

## [1.14.0] - 2026-05-25

### Added
- `skills/pr-creator/SKILL.md` に Step 4.9「PR body の最終検証（gitignored パス検出）」を追加。`gh pr create` 直前に regex + `git check-ignore` で `.claude/` 等の gitignored パスを検出し、含まれていれば PR を作成せず除去を促す fail-fast 機構（GitHub issue #39）
- `skills/pr-creator/SKILL.md` Step 5 に「gh pr create / edit が失敗した場合のフォールバック」を追加。Projects (classic) 廃止に起因する `projectCards` GraphQL エラーで gh CLI が exit 1 する場合に github MCP（`create_pull_request` / `update_pull_request`）へフォールバックする手順を明記（GitHub issue #41）
- `skills/pr-creator/SKILL.md` / `commands/pr.md` の `allowed-tools` に `mcp__github__create_pull_request` / `mcp__github__update_pull_request` を追加（上記フォールバック用）
- `skills/ui-verify/SKILL.md` Step 2 に「dev server ライフサイクル（セッション中は保持する）」セクションを追加。タスク完了ごとの停止・再起動を禁止し、HMR 断・認証再ハンドシェイク・port 競合ループを防ぐ。絶対厳守ルールにも保持方針を明記（GitHub issue #38）

## [1.13.1] - 2026-05-22

### Changed
- `.mcp.json` の chrome-devtools サーバに `alwaysLoad: true` を追加 (CC v2.1.121+)。ToolSearch deferral をスキップしてプラグイン有効時に chrome-devtools ツール群を常時利用可能にする。ui-verify 起動時のツールロード往復を削減

## [1.13.0] - 2026-05-21

### Changed
- `skills/pr-creator/SKILL.md` 厳守ルールを刷新。「PR title に Issue ID prefix を含めない」「PR 本文にローカルパスを出力しない」「概要は `What / Why / Outcome` の三要素を満たす（実装手段 How は変更点セクションに書く）」を追加。箇条書きルールを「乱発を避ける、並列性のある情報には使ってよい」に緩和
- `skills/pr-creator/SKILL.md` Step 4 で description 生成方針に三要素（What / Why / Outcome）の定義を明記。title は Linear Issue のタイトル本文のみ使用（Issue ID prefix を含めない）に変更
- `skills/pr-creator/SKILL.md` Step 4.5 Screenshots アップロード失敗時のフォールバックを修正。`## Screenshots` セクションごと PR 本文から省略し、ユーザーには口頭で手動添付を案内する（従来は本文にローカルパスを記載していたが、GitHub からクリックできないため削除）
- `skills/pr-creator/references/description-guide.md` を全面改訂。「大事にしたいこと」「概要」セクションに三要素（What / Why / Outcome）を明示し良い例も更新。実装手段（How）は概要に書かず変更点セクションに任せる方針を明記。文体ガイドの箇条書き縛りを「2 項目でも並列なら箇条書き可」「並列変更・確認手順・レビュー観点には箇条書きが自然」と柔軟化。末尾折りたたみのテンプレ例からローカルパス参照を除去し、Linear URL や PR リンクなど GitHub から辿れるものに置換。失敗例にローカルパス出力のケースを追加
- `skills/pr-creator/references/linear-integration.md` を改訂。「タイトル生成」で Issue ID prefix（`TEAM-123:` 等）を含めない方針を明示。「タスク詳細ファイル」セクションで `.claude/plans/...` は Claude の参考用であり PR 本文に出力しないことを明示

## [1.12.0] - 2026-05-19

### Added
- `skills/pr-creator/references/description-guide.md` を全面リライト。PR description の本文を人間向けに保ち、末尾の `<details>` 折りたたみを AI やレビュー bot 向けの補足情報置き場として使う構成に変更
- 人間向け本文の書き方を散文中心で記述。各セクション（概要 / 変更点 / レビューしてほしいところ / 動作確認 / 備考）について良い例と避けたい例を添えた
- 折りたたみに入れてよいもの・本文に残すものの判断指針、PR 規模ごとの省略目安、ありがちな書き方の失敗、`<details>` タグ利用時の Markdown の注意点を追加

### Changed
- `skills/pr-creator/SKILL.md` step 4 を更新。本文の読みやすさを最優先にする方針と、AI 特有の文体（箇条書きの乱発、太字の乱用、装飾絵文字）を避けることを明記
- 厳守ルールに「文体は体言止め・常体に統一」「AI 特有の文体を避ける」「行動を変える情報を折りたたみに隠さない」を追加
- `skills/pr-creator/SKILL.md` と `commands/pr.md` の `allowed-tools` から実利用のない `Glob` と `Grep` を削除。Permission Pruning（過剰な権限宣言は判断精度を下げる）の観点で整理

## [1.11.0] - 2026-05-18

### Added
- `skills/ui-verify/references/chrome-devtools-cheatsheet.md` に「認証突破ガイド」セクションを追加。プロジェクト固有の認証（SSO / OAuth / form login / Cookie session / Bearer）に対する 4 パターン（`--browserUrl` + 専用プロファイル / `--userDataDir` / `--autoConnect` (Chrome 146+) / `--wsHeaders`）の `.mcp.json` 設定例と採用フローを明示
- Chrome 136+ で remote-debugging-port にデフォルトプロファイル attach 不可になった挙動変化を Gotchas に追記
- 「`.env` 等への平文 credentials 保存はせず、ログイン済みプロファイルを使い回す or macOS Keychain (`security find-generic-password`) で間接化する」原則を明文化

## [1.10.0] - 2026-05-18

### Added
- `hooks/scripts/on-commit.sh`（PostToolUse Bash matcher）を追加 (#33)。`git commit *` が成功した直後に `commit:created` イベントを Event Bus へ発行する。payload は `{"sha":"<short>","type":"<conventional commit type>","files":<count>}`。`--amend` / `--dry-run` / `--help` 系は除外、git リポジトリ外は no-op
- `hooks/hooks.json` の `PostToolUse` に `Bash` matcher + `if: "Bash(git commit *)"` 条件を追加し、上記スクリプトを駆動

## [1.9.3] - 2026-05-18

### Changed
- `hooks/lib/safe-hook.sh` を v2026-05-18+ に同期。`event_bus_publish` / `event_bus_tail` / `event_bus_clear` API を取得（正本由来、内部ライブラリ拡張）。将来 `commit:created` / `pr:created` イベント発行用の土台として整備

## [1.9.2] - 2026-05-15

### Changed
- `ui-verify` SKILL.md に「E2E への昇格（webapp-testing 委譲）」セクションを追加。複数ページ跨ぎシナリオ / 認証フロー / データ永続化テスト / 既存 Playwright プロジェクトでは公式 skill `webapp-testing`（`~/.claude/plugins/marketplaces/anthropic-agent-skills/skills/webapp-testing/`）を採用する判定基準を明示。`ui-verify` は単一ページ smoke test に責務を絞る

## [1.9.1] - 2026-05-15

### Changed
- `hooks/hooks.json` を `args[]` exec 形式へ移行（CC 2.1.139+）。シェル解釈なしでスクリプトを直接 spawn し、起動オーバーヘッドとパース起因のエッジケースを削減
- `safe-hook.sh` に `safe_hook_emit_bell` / `safe_hook_emit_window_title` を追加（CC 2.1.141+ terminalSequence 対応、opt-in 利用）

## [1.9.0] - 2026-05-12

### Changed
- **`ui-verify` snap モードのデフォルトを desktop 1 枚に変更** (#32 最優先 1)。従来は mobile/tablet/desktop の 3 viewport 一括撮影だったが、検証 PR で過剰だったため。複数 viewport が必要な場合は `--viewports=mobile,desktop` 等の opt-in 引数で指定する
- **PR タイプ別ガイドラインを `ui-verify` SKILL.md に追加** (#32 最優先 2)。検証 PR / リファクタ / UI 新機能 / レイアウト変更 / Theme 変更 / バグ修正の 6 タイプについて推奨枚数・viewport を明示
- **`git-commit-helper` Step 4.5 AskUserQuestion を 4 択化** (#32 次優先 3)。「撮る / スキップ」二択を「desktop 1 枚 / 複数 viewport / ローカル目視済み / スキップ」の 4 択に拡張
- **`.claude/.ui-verify-pending` を 3 値仕様に拡張** (#32 次優先 3)。`unverified` / `verified-local` / `verified-snap` の 3 値で verify 状態を表現する。`ui-change-reminder.sh` は `unverified` を書き込み、`ui-verify-gate.sh` は `verified-*` の場合 reminder をスキップ、ui-verify スキルは `verified-snap` で上書き
- **`pr-creator` に PR タイプ判定ロジックを追加** (#32 最優先 2)。ブランチ名・コミット message・差分シグナル（`@media`, breakpoint utility, `theme` トークン等）から PR タイプを推定し、`ui-verify` の `--viewports=...` 引数を組み立てて撮影枚数を最適化
- **`pr-creator` Screenshots の 1 枚レイアウトを追加**。1 枚のみの場合は table 形式ではなく単独画像で添付する

### Added
- **`git-commit-helper` probe / spike fast path** (#32 次優先 4)。ブランチ名に `probe|spike|stage1|compat|verify|poc|experiment` を含む場合、AskUserQuestion の default 選択肢を「ローカル目視済み」に倒す（撮影せずに verified-local としてマーク）
- **`pr-creator` 機密 UI チェックリスト** (#32 🟢 6)。`cc-screenshots` release は public のため、ログイン画面 / 顧客データ / 社内 URL / 機密 UI / 環境変数値が撮影に含まれていないかを撮影前にチェック。判定不能時は AskUserQuestion で「アップロード / ローカルパスのみ / Screenshots 省略」の 3 択
- `pr-creator` SKILL.md / `commands/pr.md` の allowed-tools に `AskUserQuestion` を追加（機密チェック・撮影方針確認のため）

## [1.8.1] - 2026-04-25

### Changed
- `git-commit-helper` コミット分割判定に段階的思考誘導を追加（Opus 4.7 対応）。分割単位決定前に `git diff` 全体の俯瞰・依存関係把握・論理的作業単位の identify を経由するステップを明記

## [1.8.0] - 2026-04-23

### Added
- opt-in の TDD Phase Gate hook を追加（`hooks/scripts/tdd-phase-gate.sh`）。`.claude/.tdd-phase-gate-enabled` 有効化時に PreToolUse (Edit|Write|MultiEdit) で実装ファイルに対応するテストファイルの存在をチェックし、Red phase 逸脱を警告（ブロックなし）(#26)
- README に「TDD Phase Gate（opt-in）」セクションを追加し有効化/無効化方法と検知ロジックを記載

## [1.7.4] - 2026-04-22

### Changed
- git-commit-helper スキルに「Generator として動作する」設計原則セクションを追加。品質判定は code-review:self-review を別コンテキストで実行する推奨フローを明示 (#27)

## [1.7.3] - 2026-04-20

### Changed
- ui-verify: allowed-tools を 28 → 15 に削減（Permission Pruning）。本文で使用されていない chrome-devtools MCP ツール（select_page / list_pages / close_page / get_console_message / get_network_request / emulate / fill_form / type_text / evaluate_script / handle_dialog）と未使用 Write / Glob / Grep を除去 (#28)

## [1.7.2] - 2026-04-19

### Changed
- hook スクリプト全般を `safe-hook.sh` 共通ラッパー経由に移行（check-deps / detect-web-project / ui-change-reminder / ui-verify-gate） (#21)

## [1.7.1] - 2026-04-19

### Fixed
- `git-commit-helper` スキルおよび `/commit` コマンドの `allowed-tools` に `AskUserQuestion` を追加（本文で使用しているが未宣言だったため実行時拒否の可能性があった）
- `check-deps.sh` に `chrome-devtools` MCP と `node` CLI のチェックを追加（`_requirements` との不整合を解消）

## [1.7.0] - 2026-04-19

### Added
- `hooks/scripts/upload-screenshots.sh` を追加。`.claude/screenshots/` 内の画像を GitHub Release（`cc-screenshots` タグ）に一括アップロードし public URL を返す
- `git-commit-helper` スキルに UI 統合セクション追加。UI 差分時に ui-verify snap を対話的に実行し `.claude/.ui-verify-pending` をクリア
- `pr-creator` スキルに Screenshots 添付セクション追加。UI PR で最新 snap を upload-screenshots.sh で GitHub Release にアップロード後、PR body に `## Screenshots` テーブルを自動埋め込み
- PR Screenshots のフォールバック対応（gh 未認証・アップロード失敗時はローカルパス記載）

## [1.6.0] - 2026-04-19

### Added
- SessionStart hook に `detect-web-project.sh` を追加。Web フレームワーク依存を検出してプロジェクト単位で ui-verify 連携を有効化（`.claude/.ui-verify-enabled` フラグ）
- PostToolUse hook（Edit/Write/MultiEdit）に `ui-change-reminder.sh` を追加。UI 関連ファイル（tsx/jsx/vue/svelte/css/scss/html/astro/mdx）の変更時に ui-verify 利用を促すリマインダーを注入
- PreToolUse hook の `git commit` 前 gate を追加。UI 変更後に動作確認が記録されていない場合に reminder を表示
- ui-verify スキル実行後の後処理に `.claude/.ui-verify-pending` フラグクリアを追加

### Changed
- Web プロジェクト以外では UI 自動化 hook が一切発火しない設計（非 Web プロジェクトでのノイズゼロ）

## [1.5.0] - 2026-04-18

### Added
- `ui-verify` スキルを追加。chrome-devtools MCP を使った Web UI の動作確認・スタイル調整・スクリーンショット取得を自動化（verify / tune / snap の3モード）
- `/ui-verify` スラッシュコマンドを追加
- `.mcp.json` で chrome-devtools-mcp を同梱配布（プラグインインストールで自動的に MCP サーバーが有効化）
- plugin.json の `_requirements` に chrome-devtools MCP と node を追加

## [1.4.0] - 2026-04-08

### Added
- `userConfig` でコミットメッセージ言語を設定可能に（`commit_language`: ja/en、デフォルト: ja）
- README に `CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS` 環境変数の案内を追加

## [1.3.1] - 2026-03-31

### Changed
- SessionStart check-deps.sh に `once: true` 追加（セッション中1回のみ実行）

## [1.3.0] - 2026-03-29

### Added
- 全スキルに effort frontmatter を追加（git-commit-helper/pr-creator: medium）
- PreToolUse conditional hook: git push 前にセルフレビューを推奨

## [1.2.1] - 2026-03-25

### Added
- 同一ファイル内の hunk 分割ステージング手法を追加（git diff + パッチ編集 + git apply --cached）

## [1.2.0] - 2026-03-23

### Added
- SessionStart hook で外部依存チェック（gh CLI、Linear MCP）を実行
- plugin.json に `_requirements` フィールドを追加（依存メタデータ宣言）

## [1.1.1] - 2026-03-23

### Fixed
- スキル description のトリガーフレーズを「トリガー:」形式に統一

## [1.1.0] - 2026-03-21

### Fixed
- プラグイン品質改善
- プロジェクト固有の情報を汎用的な例に置換
- 全プラグインの品質問題を一括修正

## [1.0.0] - 2026-03-20

### Added
- dev-workflow プラグインを新規作成
- Git コミット・PR 作成の開発ワークフロー

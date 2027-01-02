# Changelog

形式は [Keep a Changelog](https://keepachangelog.com/ja/1.0.0/) に基づく。

## [2.202.1] - 2027-01-02

### Fixed

- self-review の見直しが、上限（1 回）を超えて回ることがあった。見直しの回の `prior-fixes.sh before-fix` に `--since` を付け忘れると、回数が 0 に戻っていた（GitHub issue #895）
  - 回数は、見直しを始めたときに残した記録で数える。手順書では、記録を残せなかった回（`since_recorded=unavailable` が出る）だけ `--since` を付ける（渡せば、今までどおり渡した値で数える）
  - 修正の途中で `before-fix` をもう一度呼んでも、回数は変わらない
  - `--since` を付けずに始めた全体の self-review で、回数が 0 に戻るのは変わらない
- review の返答の下書きの手順が、初めて伝える指摘にも再返信の文例（「修正は確認しました」など）を当てていた。初めて伝える指摘の文例を足し、PR でまだ伝えていない指摘と、伝えたが著者の対応がまだ無い指摘にはそちらを使う（GitHub issue #895）
  - 文面を選ぶ表は上から順に見る。こちらの指摘の行を先に置き、著者として返す文面が当たらないようにした

## [2.202.0] - 2027-01-02

### Changed

- review の報告閾値の既定を `MAJOR` から `MINOR` に変えた。ほかの人の PR でも、軽い指摘が本文に出る（self-review は前から `MINOR`）。緊急レビュー（`--emergency`）も同じ（GitHub issue #882）
  - 軽い指摘を本文から外すには、userConfig の `review_severity_threshold` に `MAJOR` を設定する。設定した値はどれもそのまま使い、`MAJOR` は文書だけの PR でも保つ（前は `MINOR` に下げていた）。設定は self-review にも効くので、self-review の軽い指摘も本文から外れる（組み込みのレビューの軽い指摘は、review では付録に並ぶが、self-review では付録にも出ない）
  - 軽い指摘だけの PR は、総合判定が Approve から Approve with nits に変わる。指摘の精査の確認も出て、返答の下書きで「全件」を選ぶと軽い指摘も入る
  - 計測の記録の `severity_threshold_source` に、`doc_only` は新しく出ない。過去の記録は今までどおり読める。既定のまま走った review は、self-review と同じく集計の主層に入る。真の空振り率の ⚠️ は、review の既定が変わったこの版以上の回だけで判定する
  - 報告マトリクスの表の MINOR の行を、既定の動き（confidence 80 以上で報告）に合わせた

### Removed

- `triage-signals.sh` の `## size` から `doc_only=` の行を消した。閾値の判定に使わなくなり、ほかに読む所が無かった（GitHub issue #882）

## [2.201.0] - 2027-01-02

### Added

- review-triage に、レビューが見逃した指摘の原因調べを足した（GitHub issue #872）
  - 自分の PR に妥当な指摘が付いていれば、仕分けの後に、残った会話の記録からセルフレビューで見逃した原因を調べる。`--missed <PR番号>` は自分のレビューの後にその PR に付いた指摘（ほかの人の PR でも自分の PR でもよい）、`--missed <場所> <説明>` は渡した 1 件だけを調べる
  - 原因は 7 つの区分のどれかで答え、根拠の行を付ける。会話の記録が残っていない回は「記録からは決まらない」とし、推測しない。後回しにすると決めていた分と、レポートに載せていた分は見逃しに数えない
  - 仕組みの抜けは起票案にする。該当の行を開いたのに問題なしとした件は、費用の目安を伝えて承認を得てからもう一度レビューし、また見逃したときだけ起票案にする。起票は plugin-feedback に任せ、無い環境では表示して終える
  - 起票案は決まった値と汎用の言葉だけで組み立てる。リポジトリ名・パス・識別子・指摘の写しは `scripts/review-miss.sh draft` が照合して止める。短い語や一般の言葉と同じ名前は照合で分からないので、投稿前の匿名化の確認と全文の承認は今までどおり行う

## [2.200.3] - 2027-01-02

### Removed

- userConfig の `review_confidence_threshold` を消した。値を読む所が無く、変えても報告の基準は変わらなかった。基準は重大度ごとの表（`references/scoring-guide.md`）で決まる。`settings.json` に値が残っていてもエラーにならない（GitHub issue #870）

## [2.200.2] - 2027-01-02

### Fixed

- self-review の「見直し済み」の記録と見直しの範囲が、実際の修正とずれる回を直した（GitHub issue #868）
  - main を取り込んだ後に `--since` で回し直すと、main だけが変えたファイルまで見直しの範囲に入っていた
  - 修正をマージした後に同じ名前で作り直したブランチや、別の detached HEAD で、関係の無い変更の push が 1 回止まっていた
  - 修正の無い別のブランチや、元のブランチを base にした新しいブランチで self-review を始めると、元の修正まで見直し済みになっていた
  - 差分が空の回と、修正が未追跡のファイルにある回も、見直し済みになっていた。未追跡のファイルは、`git add` してから見直す
  - 同じ名前のディレクトリに置き換わったファイルの削除が、`--since` の範囲から落ちていた（main を取り込んでいない回も同じ）
  - `prior-fixes.sh after-fix` が出す未追跡のファイルの件数が、UTF-8 のロケールで少なくなることがあった

## [2.200.1] - 2027-01-02

### Fixed

- 規約整合の修正案が、規約が判断を任せた別の文書に反することがあった。「置き場は X に従う」のように任せた先は、指摘か修正案がその判断に関わるとき、該当箇所だけを読むようにした（GitHub issue #869）
  - 読めなかった文書は、修正案とレポートの指摘の両方に「未確認」と書く。self-review は、直す前にその文書を読んで案を確かめる。`--embed` の回は、呼び出し元に渡す修正方針に「未確認」を残す
  - 読まなかった文書が、レポートの「読まなかった」に載らないことがあった。担当への指示が、レポートに写さない欄に書かせていた
- review-guide の読み合わせが、検査や副作用のある処理を移した変更で、順序だけを確かめて終わることがあった。1 つの入力に何回走るかと、渡す付加情報が合っているかを、2 件以上に展開される入力を流して確かめる（GitHub issue #869）

## [2.200.0] - 2027-01-01

### Changed

- review-guide の読み合わせが、精読をすべて確かめてから、3 件を目安に解説するようにした。これまでは 5 件の上限を超えた精読を、確かめずに流し読みへ落としていた（GitHub issue #855）
  - 聞く問いがある精読は、3 件を超えても必ず表示する。表示しない精読は「ほかに難しい所」に番号つきで並び、番号で頼むと解説が出る。入れた修正は、変更前後を最後の問いより前に出す
  - `--hide-guide` の回も、精読をすべて確かめる
  - `--top N` は、表示する件数の目安になった（既定 3）。確かめる件数は変わらない
  - 手元の実行と公開の文書で分かることは、確かめてから答える。実行しない理由は、費用がかかる・元に戻せない・権限が無い、の 3 つだけにした
  - 確かめるために作業ツリーのファイルを書き換えない。壊して確かめるときは、外の一時ディレクトリの写しで行う。fork の PR のコードは実行しない
  - 答えが分かっても直し方が変わらない未確認の点は、一覧をやめて件数だけを締めに書く
  - 図にすると説明が短くなる所に、Mermaid の図を付ける。読める形にならないときは画像にする
  - 締めの `変異テスト:`・`self-review 以降の変更:`・`次の一手:` の 3 行は変わらない

## [2.199.0] - 2027-01-01

### Added

- self-review が、回し直しの上限に達しているかを始める前に確かめるようにした。上限に達した記録と同じ `--since=<tree>` で始まった回は、レビュー役を起動する前に止まり、レビューを通していない行を示して締める。会話の圧縮の後に上限を忘れ、もう 1 回レビュー役を起動した実例がある。上限の回数（1 回）は変わらない（GitHub issue #860）
  - 利用者が回し直しを指示した回・`--embed` の回・記録が無いか読めない回・`--since` が別の tree の回・別のブランチに残した記録で修正を持ち越していない回は止めない
  - `--since` を付けない回（全体の見直し）と `--staged` の回も止めない。同じブランチの前回が上限に達していて、その後に見直していなければ、1 行で知らせる
  - `prior-fixes.sh review-started` に、止まる回の出力 `review_started=limit` と、確かめるだけで印を付けない `--check`、止めずに進める `--over-limit` を足した。止まる回は「見直し済み」の印も計測も残さない

### Fixed

- `prior-fixes.sh after-fix` が出す変わったファイルの一覧で、日本語などのファイル名が 8 進の文字列になっていた（GitHub issue #860）

## [2.198.1] - 2026-12-31

### Fixed

- `review-guide` に渡した PR を取れなかった回に、理由を伝えずに今のブランチを解説し、読み合わせでは修正まで入れることがあった。`gh` が出した理由を示して止まるようにした（GitHub issue #834）
- `review-guide` に別のリポジトリの PR の URL を渡すと、今のリポジトリの同じ番号の PR の差分を解説していた。解説を始めずに止まり、そのリポジトリで開き直すよう案内するようにした（GitHub issue #834）
- `review-guide` を引数なしで起動して `gh` が認証切れなどで失敗した回に、今のブランチに PR があるかを確かめられなかったことをレポートの冒頭に書くようにした。base branch との差分を解説する動きは変わらない（GitHub issue #834）

## [2.198.0] - 2026-12-31

### Added

- self-review と review-guide の帯を、「レビュー」「ガイド」の信号に変えた。色と印で、まだ・今の変更まで見ている・後で変更がある、を分ける。回数や読み合わせの変更は、カーソルを乗せたときか「説明」ボタンで出る。dev-workflow が有効なら、動作確認・PR の信号と 1 本につながる。レビューの実行中は進み具合の行だけを出す（GitHub issue #831）

## [2.197.0] - 2026-12-30

### Changed

- `review-guide` の読み合わせ（`--walkthrough`）は、聞くことが無い精読では止まらず、読み順ガイドに続けて解説を番号順に出すようにした。止まるのは、判断を聞く精読と最後の問いだけになる。「1 件ずつ」と頼んだ回は、これまでどおり概要の後と 1 件ごとに止まる。`--hide-guide` の回は変わらない（GitHub issue #826）
- 読み合わせの解説への質問・修正の指示を、「2 の副作用を教えて」のように精読の番号で受けるようにした。答えた後は、止まっていた問いか最後の問いに戻る（GitHub issue #826）

### Fixed

- `review-guide` の読み合わせで、途中の問いへの返信に質問や指示も書かれていた回に、その答えと直した結果を、続きの解説と同じ 1 通の先頭に出すようにした（GitHub issue #826）
- `--hide-guide` の回の締めの進み方（返信ごとに次の 1 問へ進む）を、手順と書式でそろえた（GitHub issue #826）
- 「直すべき（未修正）」が出た精読では、止まって対応を聞くことと選択肢を、手順と書式でそろえた。読み合わせを始めるときは、直せるものをその場で直すことを 1 行で先に伝える（GitHub issue #826）

## [2.196.0] - 2026-12-29

### Changed

- self-review で直した修正を見直さないまま push しようとして hook が止めた回に、見直すかを利用者に聞かず、直した中身で決めるようにした。コードの分岐・入出力か、Claude が従う手順書の動きを変えた修正は見直し、テスト・コメント・説明の文書・言い回しだけなら見直さずに push する。規約の規則を変えた修正と、テストを弱めた修正（アサーションの削除・緩和、テストの削除・skip）は見直す。決めた結果と理由を 1 行で伝え、レビューを通していない行は PR を作る前の報告に残す。最初の push を止める動作と、回し直しの上限（1 回）は変わらない（GitHub issue #824）
- 読み合わせの締めの「回し直すかの判断」も同じ基準にそろえた。手順書は言い回しの直しだけなら挙動を変えないものとして数え、テストは改名や追加に限らず変更も数える（アサーションの削除・緩和と、テストの削除・skip は除く）（GitHub issue #824）

## [2.195.13] - 2026-12-27

### Changed

- `review` と `self-review` の frontmatter から、同名の command があるため効いていなかった `effort: high` を外し、「既定値」とする説明も消した。レビューの動作は変わらない（GitHub issue #631）

### Fixed

- 決定系の文書を design-review に見させるとき、`--effort` に展開されない変数を渡していたのを直した。Bash の `printenv CLAUDE_EFFORT` で取った値を渡し、空なら `medium` を渡す。Markdown 推敲の agent には、writing-polish の `printenv` の手順を行わず `high` のまま進めるよう書いた（GitHub issue #631）

## [2.195.12] - 2026-12-27

### Changed

- 旧レビュー構成（explorer・観点別 reviewer・specialist・meta-reviewer・冷や読み skeptic・反証）の説明を、triage-guide・orchestration-guide・scoring-guide から外した（GitHub issue #718）。判断の根拠と失敗の履歴は design-notes に移した。起動する係の条件と採点の結果は変わらない
- orchestration-guide の「`HEAD 検証:` の行が無い reviewer は 1 回だけ起動し直してよい」を外し、review の Step 4（起動し直さずに記録する）に合わせた（GitHub issue #718）
- self-review の Step 3 に、起動する agent が 0 体の回の締め方（打点・直し残しの確認・payload の値）を書いた（GitHub issue #718）
- `review:completed` のうち、旧版の回でだけ値が変わるキーの説明を、orchestration-measurement の「#712 より前の版だけに出るキー」にまとめた（GitHub issue #718）。キーと語彙は変わらない

## [2.195.11] - 2026-12-27

### Changed

- `rule_links.py` と `rules_for_paths.py` の、境界の値になりえない比較の 2 行に、変異テストの対象から外す印と理由を足した。動作は変わらない（GitHub issue #803）

## [2.195.10] - 2026-12-27

### Fixed

- 見直していない修正の push を止める hook（`unreviewed-fix-guard.sh`）が、レビューの後に取り込んだ main の変更まで数えていたのを直した（GitHub issue #804）。衝突を直した行は数える。main の分を見分けられない回は、今までどおり全部を数えて判定する
- 同じ hook が、1 回止めた修正を、main を衝突なしで取り込んだだけの次の push でまた止めていたのを直した（GitHub issue #804）
- 同じ hook が、同じ作業ツリーの別のブランチに残した記録と比べて止めていたのを直した。修正を持ち越した回（修正を持ったままブランチを切った・cherry-pick した など）は止める（GitHub issue #804）

## [2.195.8] - 2026-12-27

### Changed

- `plan-reviewers.sh` は仕様ソースを探すだけになった（GitHub issue #718）。見つける仕様ソースは変わらない。reviewer の構成は GitHub issue #691 と #712 で使わなくなっていた
- `reviewed_tree` の説明を、今の用途（作業中の帯が、レビューの後の変更を見る）に直した（GitHub issue #718）

### Fixed

- plan ファイルの書き込みが途中で失敗すると（UTF-8 にできないパスを含む）、書きかけのファイルが残り、publish が `plan` の欠測を記録しなかったのを直した（GitHub issue #718）
- plan が exit 1 で終わったときの扱い（仕様ソースの行が出ていればそのまま使い、出ていなければ検出の失敗として扱い、仕様整合を起動せず欠損観点に書く）を、review と self-review の手順に書いた。retro が挙げる `plan` の欠測の理由には、plan の失敗も足した（GitHub issue #718）

### Removed

- `plan-reviewers.sh` の `check` と、構成を決めるための引数（`--size-tier` / `--activated` / `--prior` / `--delta` / `--rereview` / `--focus` / `--exclude`）（GitHub issue #718）。渡すと exit 2 で止まる
- commit した内容を直近の self-review と照合して `commit:receipt_checked` に記録する実験と、その集計の `receipt-report.sh`（GitHub issue #429・#718）。commit の後の hook が 1 つ減る。記録済みの行は events.jsonl に残る
- 起動しなくなった reviewer の構成を検算する手順（`orchestration-guide.md` の `## 8`）と、`triage-guide.md` の plan の出力の読み方（GitHub issue #718）

## [2.195.6] - 2026-12-26

### Changed

- `comment-polish`・`metrics-update`・`review-guide`・`review-triage` の frontmatter から `effort` を外した。同名の command が先に使われるので、この値は効いていなかった。動作は変わらない（GitHub issue #631）

## [2.195.5] - 2026-12-26

### Fixed

- コメントに残った外部の ID を commit の前に知らせる hook（`external-id-reminder.sh`）が、`git -C <dir> commit`・`git -c <設定> commit`・`/usr/bin/git commit` で起動しなかったのを直した（GitHub issue #791）。`hooks.json` の `if` を `Bash(*git*commit*)` に変えた
- 同じ hook が、commit する作業ツリーの staged な変更を見るようにした。以前は `cd <dir> && git commit` でも、hook が動いたディレクトリの変更を見ていた。commit が複数あれば、それぞれの作業ツリーを見る。`if cd <dir>; then git commit; fi` のような cd も読む。`git -C "$DIR" commit` や `cd "$(git rev-parse --show-toplevel)" && git commit` のように作業ツリーを決められない形と、`bash <<EOF` やバッククォートで実行する commit では、何も知らせない。heredoc の本文や `echo git commit` は commit と読まなくなった（GitHub issue #791）
- 見直していない修正の push を止める hook（`unreviewed-fix-guard.sh`）が、同じコマンドの中に `$'it\'s'` や、`$( )` の中の heredoc を `EOF)"` で閉じた形があると push を見落としていたのを直した。引用・コメント・`$(( ))` の中の `<<` と、`"$(printf "%s" "it's")"` のような入れ子の引用でも見落とさない。`cd -P <dir> && git push` と、`pushd <dir>; popd; git push` でも作業ツリーを正しく読む（GitHub issue #791）

## [2.195.4] - 2026-12-26

### Fixed

- metrics-update の手順書に、別のマシンが publish した回の語彙落ちを特定する方法を書いた（GitHub issue #649）

## [2.195.3] - 2026-12-26

### Fixed

- macOS の UTF-8 ロケールで差分に UTF-8 でない行があると、その行より後ろの変更が `triage-signals.sh` と `diff-slice.sh` に読まれなかったのを直した（GitHub issue #792）。どちらもバイト列のまま読む。`## files` などの並びは、どのロケールでもバイト順になる
- 同じ原因で、差分に UTF-8 でない行があると、別のファイルを変えた差分が直近のレビューと同じファイルの集合と判定されうるのを直した（GitHub issue #792）
- ロケールが C のとき、AGENTS.md / CLAUDE.md の「共通層」のような行を層の規約と数えないことがあったのを直した（GitHub issue #792）
- `## decision-docs` の行数に、全角スペースか NBSP だけの行を数えないようにした（GitHub issue #792）

## [2.195.2] - 2026-12-26

### Fixed

- self-review を `--since` で回したとき、session の cwd がサブディレクトリだと、組み込みの `/code-review` に渡すパスが別の場所を指しえたのを直した（GitHub issue #699）。target を絶対パスで渡す。repo の置き場所に空白がある回は、cwd が最上位なら相対パスを渡し、サブディレクトリなら target を省く（空白を含むパスと同じ扱い）。組み込みが絶対パスで返した指摘は、相対パスに直して報告する

## [2.195.1] - 2026-12-25

### Fixed

- 見直していない修正の push を 1 回止める hook が、`/usr/bin/git push` のような絶対パスの push で起動しなかったのを直した（GitHub issue #647）。起動の条件を `Bash(git *)` から `Bash(*git*push*)` に変えた。`git status` のような単純な git では起動しなくなり、`$()` を含むコマンドでは push と無関係でも起動する。そのため、入力に push の語が無ければすぐ抜けるようにした（中央値 46 ms が 6 ms になった）。`timeout`・`cd`・`env` を前に付けた push は、変更前の条件でも起動することを実測した。`bash -c "git push"` のように文字列や heredoc でシェルに渡した push は止めない（README に既知の限界として書いた）
- 起動の条件を広げると `echo git push`・`rg git push` でも起動するので、引数として書いた push は本物の push と読まないようにした（GitHub issue #647）

## [2.195.0] - 2026-12-25

### Added

- **self-review と review が、書いた値を読む側が同じ値に読み戻せるかを確かめるようになった**（GitHub issue #709）。`title: {title}` のように値をそのまま書き、読む側が `[` で始まる値をリストと解釈するような食い違いは、書く側と読む側を並べて見ないと分からず、見落としていた。コメント整合（comment-accuracy）の reviewer が、書く行・値の入口・読む行をたどり、値が変わる入力を 1 つ示せたものを `[読み戻し]` を付けて指摘する
  - 起動の条件: これまでの条件（コメントか挙動の変更）に、別の箇所で読まれる形式（ファイル・DB・URL など）へ値を書いた回を足した。`triage-signals.sh` の新しい行 `format-write` が候補を出し、ほかの条件に当たらない回だけオーケストレーターが候補を見て決める
  - レポートの **コメント整合** の行に、読み戻せない値の件数・確かめた組の数・確かめられなかった箇所を出す
  - reviewer を増やさなかった理由: 足りなかったのは係ではなく指示だった。コメント整合の reviewer は「変えた行から語を拾い、diff の外を引いて照らす」手順を既に持つ
  - 外し方: `--exclude comment-accuracy`（self-review。コードとコメントの食い違いとコメント推敲も止まる）

### Changed

- `[読み戻し]` の指摘がほかの指摘と重なったときは、別々に採点してから 1 件にまとめ、severity の高い方（同じなら `[読み戻し]` の方）を残す。Issue の範囲と決定に照らして外す・下げる判定も、`[読み戻し]` の指摘に当てる（GitHub issue #709）
- 計測の `comment_accuracy` の `no-signal` は「値を書く候補も無いか、候補がどれも値を書く行でない」を含むようになった（GitHub issue #709）。指摘の件数には読み戻しの指摘も入るので、この版の前後では比べられない

### Fixed

- `triage-signals.sh` が、空白を含むパスのファイルを途中で切れたパスで出していたのを直した（GitHub issue #709）

## [2.194.1] - 2026-12-25

### Added

- review の締めの解説とドラフトで、決定系 doc の design-review の指摘（「決定の品質」の節）を選べるようにした（GitHub issue #682）。これまでは本体の指摘だけが並び、設計の重い指摘が選択肢に出なかった
  - 番号は本体と別の系列（D1 から）で、`all` と「全件」に含める。質問・解説・ドラフトでは本体の指摘より先に挙げる
  - 本体の指摘が 0 件で設計の指摘だけがある回も、解説とドラフトを選べる。設計の指摘に BLOCKER がある回は、「承認コメント」の代わりに「重要指摘のみ」を出す
  - design-review の検証で反証された指摘は、番号で選んだときだけドラフトにする（BLOCKER は除く）。設計の指摘が残る回の承認文は、「問題なさそう」と書かない文面にする
  - 総合判定・件数・計測の値には、これまでどおり足さない
- review-triage の修正の影響の確認に、比べ方・キー・正規化・集約を変える修正で「直す前と後で結果が変わる入力」を当てる手順を足した（GitHub issue #668）。改名・移動・範囲の数の違いを必ず当て、入口から最終の出力までを通すテストを先に書くよう対応方針に残す。正しい結果が決まらないか、テストで書けなければ「要確認」にする

### Fixed

- 返信の文例「意図を確認したい」（reply-tone-guide の 2.4）に謝辞を足し、謝辞を付ける文面の決まり（0.6）に合わせた（GitHub issue #652）
- CLAUDE.md が同じ dir や文書を何度も指すとき、参照のたびにファイルシステムを引き直して遅くなるのを直した（GitHub issue #774）。1500 件の規約を置いた dir を 3 万回指す入力で、CI のテストが 30 秒の制限を超えていた。実パスと dir かどうかを、パスごとに 1 回だけ調べる

## [2.193.3] - 2026-12-25

### Added

- **review と self-review に、CLAUDE.md が指す規約の文書と diff を照合する reviewer（規約整合 / claude-md-compliance）を足した**（GitHub issue #774）。組み込みの `/code-review` は CLAUDE.md の本文にある規約を見るが、リンク先の文書を読むとは限らず、規約を `docs/rules/` などに分けた repo では違反が素通りしていた。`triage-signals.sh` の新しい節 `## rule-docs` が、変更ファイルに効く CLAUDE.md / AGENTS.md のリンク先から規約の文書の候補を出す（`scripts/lib/rule_links.py`）。置き場所と名前で決められない候補は、オーケストレーターが前後の文を読んで決める。規約の文書を指していない repo では起動せず、起動しなかった理由と採らなかった候補をレポートに 1 行出す。条件と渡し方の正本は `references/rule-docs-guide.md`
  - 既存の係を広げなかった理由: 組み込みの `/code-review` には回ごとの指示を渡せない。コメント整合の reviewer は起動条件（コメントか挙動の変更）が合わず、読む文書も違う
  - 外し方: `--exclude claude-md-compliance` で起動しない（self-review）。やめるときは `## rule-docs` を読む起動条件の行を消せば、ほかの層はそのまま動く
- コメント推敲が、CLAUDE.md が指すコメントの規約を読み、規約に反する文面を提案しなくなった（GitHub issue #774）。単独で起動した `/comment-polish` も同じ。推敲の 2 観点は変えていない
- 計測に `claude_md_compliance`（起動したか・しなかった理由）と `claude_md_compliance_run`（体数・トークン・所要時間）を足した（GitHub issue #774）。申告と transcript が食い違う回は `measurement_gaps` に `claude-md-compliance-mismatch` を立てる。`review-retro.sh` は起動した回数と理由の内訳を出す

### Changed

- self-review のスコープの判定（Issue に記録された範囲と決定に照らして外す・下げる）を、規約整合の指摘にも当てる（GitHub issue #774）。レポートの節の名前は「スコープで外した・下げた指摘」に変えた。review も同じ
- `triage-signals.sh` の `## agents-md` が、各階層の `.claude/CLAUDE.md` も拾うようになった（GitHub issue #774）。ファイルを別の dir へ移した変更では、移動先の AGENTS.md / CLAUDE.md を拾う

## [2.192.2] - 2026-12-24

### Fixed

- review-guide の締めと self-review の終わり（`--embed` の無い回）に、呼び出し元のフローの途中なら同じターンのまま次の手順へ進むことを書いた（GitHub issue #715）。どちらも「ここで終わり」とだけあり、止まると 2 回目の self-review・読み合わせ・文書整合が実行されない。差分が無いか base が決まらないために早く終わる回も同じ（未追跡のファイルだけの回は、diff に入れてレビューし直す）。self-review は、呼び出し元の手順が残る回に worktree の削除を提案しない。精読ごとにターンを終える回・利用者の答えを待つ回・単独で起動した回の終わり方は変えていない

## [2.192.1] - 2026-12-24

### Changed

- 夜間の変異テストで残っていた、壊しても結果が変わらない箇所に理由つきの印を置いた（GitHub issue #687）。挙動は変わらない。印が同じ行のほかの変異まで外さないように、一部の条件式を複数の行に分けた

## [2.192.0] - 2026-12-24

### Added

- self-review と review-guide の帯に、そのブランチで self-review を回した回数と、読み合わせで入れた変更（ファイル数・行数）を出す（GitHub issue #685）。例: `✓ self-review ×2 · ✓ review-guide（読み合わせで 3 ファイル +12 −4）`
  - 済み・変更後は未実施・未実施を、印（`✓` / `⚠` / `○`）と色で分けた
  - 読み合わせを締めた後は、締めた時点の内容と比べる。これまでは、読み合わせで直しただけで「後に変更あり」と出ていた
  - dev-workflow が有効なら、動作確認の帯と 1 行に並ぶ

## [2.191.4] - 2026-12-23

### Fixed

- **self-review の計測で、コメント推敲を起動しなかった理由に契約外の値を書いても publish が通していた**（GitHub issue #717）。`comment_polish` に理由の契約が無く、値は計測ストアの同期で落ちていた。`comment_polish` にほかの層と同じ `skip_reason` と `gate_schema` を持たせた。理由は起動の条件に合わせて `no-delta`（`--since` の回で delta が空）/ `no-code-file`（変更が md だけ）/ `no-signal`（コメントの変更が無い）/ `scope`（`--focus` / `--exclude` で対象外）の 4 つに決めた。語彙の外の値は publish が止め、理由の書き忘れとフィールドごとの欠落は `measurement_gaps` に残す。`review-retro.sh` は起動した回数と理由の内訳を出す。旧版の回と、`--since` で範囲を絞った回（`no-delta` を含む）は、この内訳に入れない
- **「テンプレートを読ませずに指示を手書きした agent」の数に、レビュー以外の agent が入っていた**（GitHub issue #648）。レビューの途中で web-fetch を 1 回起動しただけで、手書きの警告が出ていた。数える対象を、指示でテンプレートか共通ブロックのパスを渡した体と、`subagent_type` が `general-purpose`・`claude`・`fork` のどれかか、省略された体に絞った。調べる対象としてテンプレートを repo 相対のパスで挙げただけの Explore などは数えない。別の用事で起動した general-purpose は、手書きのレビューの指示と見分けられないので数える。体数の `total` の意味も変わるので、`agent_prompts.schema` を 2 に上げた
- **レビュー中に web-fetch などを起動した回で、体数の申告が正しくても `agents-mismatch` が立っていた**（GitHub issue #648）。上と同じ基準でレビュー以外とした体を `dispatch.agents_outside` に分け、申告との突合と wave の判定から外した。逐次発行の警告と「1 wave あたり」の体数も、wave に入る体だけで数える。`dispatch.agents` は総数のまま変えない

## [2.191.3] - 2026-12-22

### Fixed

- **self-review の指摘を一部だけ直しても「直した」と記録・報告され、残りが利用者に伝わらなかった**（GitHub issue #755）。Step 7 で直した後に、元の指摘が挙げた問題ごとに「直した / 見送り + 理由」を決めるようにした。実行して確かめられる問題は、挙げられた入力を流してから「直した」とする。回し直しの上限に達した回でも行う。残りは報告の「一部だけ直した指摘」に理由と並べる
- `prior-fixes.sh record` に任意の欄 `remaining`（残った問題と理由）を足した（GitHub issue #755）。次の self-review は、ファイルが diff に入っていなくても `## prior-fixes` の 4 列目に出す。メインが今のコードと照らし、まだ残っていればレポートに書き、見送った理由が成り立たなくなっていれば通常の指摘として直す。直し残しは publish では消えず、次に修正を記録するときに置き換わる。欄の無い記録と `--prior-findings` のファイルは、これまでどおり読める

## [2.191.2] - 2026-12-22

### Fixed

- **`.claude/rules/` の規約の `paths:` に、コメントだけの行・複数行に分けた配列・カンマ区切りの文字列があると、変更ファイルに当たる規約が reviewer に渡らなかった**（GitHub issue #756）。3 つとも読むようにした。`paths:` が空か、読めない形の規約は、外さずに `## agents-md` へ出す（Claude Code も、frontmatter を YAML として読めない規約を `paths:` の無い規約として読み込む）。読めなかった規約と理由は、`triage-signals.sh` の新しい節 `## rules-unreadable` に出し、構成表の下に載せる

## [2.191.1] - 2026-12-20

### Fixed

- 実行時に読む文書（SKILL.md・references）が、CLAUDE.md の節・`.claude/rules/` の規約・`docs/` の文書を出典として名前で引いていた。どれもこのプラグインの開発 repo にしか無く、別の repo で使うと引いた先が無いので、出典の名前を消した（GitHub issue #726）。中身が本文に無かった行は、要る中身を短く本文に書いた。

## [2.191.0] - 2026-12-20

### Added

- **`triage-signals.sh` の `## agents-md` に、変更ファイルに効く `.claude/rules/` の規約を足した**（GitHub issue #694）。Claude Code は `.claude/rules/` の md を、frontmatter の `paths:` が当たるファイルを読んだときに読み込む（`paths:` が無ければ常に）。reviewer には AGENTS.md / CLAUDE.md だけを渡していたので、CLAUDE.md から `.claude/rules/` へ移った規約を reviewer が見ていなかった。`paths:` の glob が変更ファイルに当たる規約と、`paths:` を持たない規約のパスを足す（`scripts/lib/rules_for_paths.py`）。名前を変えたファイルは移動先のパスで当てる。`.claude/rules/` の外を指す symlink の規約は出さない（reviewer が Read するパスなので、repo の中の `.env` を指すものも含む）。規約は第三者の PR も持ち込むので、`{a,b}` の展開は 1 つの規約で 1,000 パターンまでにし、続く `**/` は 1 つに畳む。`paths:` の項目の YAML の行末コメントは glob に含めない。層の規約シグナル（layer-responsibility）の照合の相手には入れず、これまでどおり AGENTS.md / CLAUDE.md だけで数える。`scripts/lib/doc_locate.py` の複製も、`.claude/rules/` の下の md を規約（`rule`）に分ける正本に合わせた。`docs/.claude/rules/x.md` のように仕様の置き場の下にある規約も `rule` になり、仕様整合の照合元（spec）からは外れる

### Changed

- リポジトリの CLAUDE.md を短くした（GitHub issue #694）。ファイルの種類ごとの規約は `.claude/rules/` へ、Event Bus の表は `docs/event-bus.md` へ移った。消えた節を指していた参照を移り先へ直した（Gotchas の `set -e` の項目・推敲の足場・水準を先に測る規約・初回で偽陽性が出る warning を入れない規約）

## [2.190.2] - 2026-12-19

### Fixed

- 仕様整合の「仕様の読み方」（Issue・session-context の仕様は全文を読み、節で絞るときもその節が使う語を定義した節を読む）を、self-review だけでなく PR の review の回にも当てた（GitHub issue #665。2026-12-19 決定）。PR の review では、紐づく GitHub Issue の本文も仕様として全文を読む。バグ・設計・品質を組み込みのレビューに任せ、仕様との食い違いに集中する分担の説明も、両方の回で通じる形に直した
- PR の review の Step 4 に、紐づく GitHub Issue（`pr-issue` の行）はパスを渡さず、本文を prompt に同梱すると書いた。値が `#N` でパスではないのに、ほかの仕様ファイルと同じ「仕様ファイル: `<path>`」の形で渡すように読めていた。同梱した本文のファイルを消す手順も Step 4 に書いた

## [2.190.1] - 2026-12-19

### Fixed

- PR のレビューで見つかった、片付けの直し漏れを直した。high-risk surface の判定は今も surface-aware 閾値が使うので、scoring-guide の「high-risk surface の判定」へ戻した（triage-signals.sh と reviewer-common もそこを指す）。仕様整合のプロンプトは、節をまたぐ文書の矛盾も自分で拾う（doc-substance は起動しない）。ほかに、消した索引を指していた orchestration-guide `## 3.5`、self-review の Step 1 の観点の語彙の説明、comment-polish の例示、reviewer-common の見出しを今の構成に直した。design-notes に移した 2 件は README の索引に足し、「実行時に読む」とした記述を旧版の扱いに直した

## [2.190.0] - 2026-12-19

### Removed

- **review と self-review が起動しなくなった agent のプロンプトを削除した**（GitHub issue #712 の片付け）。explorer（6 件）・specialist（5 件）・使わなくなった観点の focus（16 件）・反証・meta-reviewer・冷や読み skeptic・angles・bundle-rules と、その索引の `reviewer-prompts.md`・`explorer-prompts.md`、ui-quality が読んでいた `modern-web-checklist.md`。残した focus は、今も起動する仕様整合・コメント整合・コメント推敲の 3 件
- **userConfig の `enable_meta_reviewer`・`enable_adversarial_verify`・`enable_recall_skeptic` を削除した**。どれも #691・#712 で層を外した後は効いていなかった

### Changed

- `orchestration-dynamic-rounds.md` と `triage-dynamic-gates.md` を `references/design-notes/` へ移した。実行時には読まず、review-retro.sh・publish-review-event.sh が旧版の記録を判定するときの根拠として指す。SSoT pin は外した
- 消したプロンプトを指していた記述（triage-guide・scoring-guide・orchestration-guide・reviewer-common の適用範囲・publish と retro の案内文）を、旧版のものと分かる書き方に直した。reviewer-common から specialist だけに効く「実験予算」の節を外した
- triage-guide の旧構成の節（Stage 0〜2・`### 6.5` など）は残した。仕様ソースを探す `plan-reviewers.sh plan` の reviewer_plan.py と、その回帰テストが今も読むため

## [2.189.0] - 2026-12-18

### Changed

- **PR の review（`/code-review:review`）の中核を、Claude Code 組み込みの `/code-review high` に置き換えた**（GitHub issue #712。2026-12-18 決定）。形は self-review（#691）に揃えた。subagent が組み込みを target の PR 番号で 1 回呼び、指摘を self-review と同じ表で写す（important → CRITICAL / 90、nit → MINOR / 80、pre-existing は「既存の問題」の節）。実効の報告閾値が MINOR より上の回（review の既定の `MAJOR`）は、組み込みの nit を本文ではなく 🔁 付録に並べ、PR の会話のタグで閾値を割った組み込みの指摘も付録に残す。新しい回が旧モード（`doc-review` / `dba` / `supply-chain` / `skip`）を書いたら、publish が `payload:review_mode.retired` の gap と WARN を出す。Phase 0 のトリアージ・explorer・観点別 reviewer・specialist・反証・meta-reviewer・冷や読み skeptic は起動しない。Issue などの仕様に照らす spec-compliance の reviewer と、コードとコメントの食い違いを見る comment-accuracy の reviewer は、条件を満たした回に 1 体ずつ起動する
- 組み込みに届かない PR の会話は、オーケストレーターが組み込みの指摘と照らして `[re-flag]` / `[resolved]` / `[intent-conflict]` / `[scope:out]` を付ける（diff で修正済みの既指摘は抜く）。過去の merged PR のレビューコメントは、仕様整合・コメント整合の reviewer に渡し、総括に 1 行添える。組み込みの `--comment` は使わず、投稿は今までどおり利用者が返答のドラフトから行う
- モードは `default` と `emergency` だけにした。`--emergency` は包む agent 1 体だけで、仕様整合・コメント整合と締めの精査・解説を飛ばす（バナーは残す）。Vault 照合（旧 Step 2.6）は外し、使わなくなった kvault を任意の依存と SessionStart の確認から外した。`--reviewer-model` が替えるのは仕様整合の reviewer だけになった
- 計測: review の payload も `builtin_review`（`target` は `pr`）と `comment_accuracy`（`skip_reason` に `emergency` を足し、publish は理由を skill ごとに絞る）を持ち、動的 3 層は `skip_reason: "builtin"` を書く。publish は review でも組み込みの起動（`builtin-not-invoked`）と件数の受け渡しを見て、`builtin_run` / `spec_run` / `comment_accuracy_run` を注入する。`review-retro.sh` と metrics-update は組み込みの層を self-review と review の両方で数える
- README・`## 16`・包む agent のプロンプト・共有 references の冒頭の注記を、review の中核が組み込みになった形に合わせた。userConfig の `enable_meta_reviewer` / `enable_adversarial_verify` / `enable_recall_skeptic` は効かないと説明に書いた。使われなくなった共有のファイルと userConfig のキーの片付けは次の変更で行う

## [2.188.0] - 2026-12-18

### Added

- **metrics-update が組み込みの /code-review の回を CC の版ごとに集計するようにした**（GitHub issue #706）。self-review の `builtin_run` を CC の版で分け、回数・起動した回・fork と包む agent のモデルが食い違った回・返した指摘件数の中央値・0 件の回を表に出す。前回の記録以降に初めて現れた版（混在の回の中にだけ現れた版を含む）は、前の版との差と並べて別に出す。前回以前に見えていた最新の版以下の版は、初めて届いても出さない（遅れて同期したマシンの古い版を、版が上がったと読ませない）。`--generation` を渡せば表と統計を 1 世代に絞る（初めて現れた版と前の版は全世代から決める）。起動しなかった回は版を持たないので、起動した回の割合を前回の記録の前後の期間で並べる（新しい版が無い回も出す）。計測の状態ファイルの形は変えていない

## [2.187.0] - 2026-12-18

### Added

- **self-review に、コードとコメントの食い違いを見る comment-accuracy の reviewer を戻した**（GitHub issue #701。2026-12-18 決定）。#691 で中核を組み込みの `/code-review` に置き換えた後、この食い違い（A 系統）を見る係がいなかった。起動の条件は置き換えの前と同じで、diff にコメントの追加・変更があるか、`## focus-signals` に `behavior-change` が出た回に 1 体起動する（`--focus` / `--exclude`・`--since`・`## prior-fixes` の扱いは仕様整合と同じ）。プロンプトは PR の review と同じ `focus/comment-accuracy.md` を `reviewer-common.md` と組で Read させる。出すのは食い違いだけで、文面の推敲は今の専任の agent のまま。指摘は仕様整合と同じく報告と FINDINGS_JSON（focus `comment-accuracy`）に載り、レポートに **コメント整合** の行が増える
- 計測: payload に `comment_accuracy`（`fired` と、起動しなかった回の `skip_reason`: `no-signal` / `scope` / `no-delta`）を足した。体は `agents.reviewer` に数える。`measure-tokens.sh` が comment-accuracy の reviewer を層として分け、publish が `comment_accuracy_run` に載せる。`review-retro.sh` は発火の回数と、本文に指摘を載せた回数を出す（`no-signal` は発火率の分母から外す）。`comment_accuracy.fired` と transcript の起動体数が食い違う回は `comment-accuracy-mismatch` の gap を立てる（窓が `since-t0` の回だけ比べる）。retro はこの gap を欠測と分けて、突き合わせられた回で割った率を出す。`payload:comment_accuracy*` の欠測率は #701 以降の self-review の回で割る
- 組み込みとコメント整合が同じ箇所を指摘したときは、組み込みの指摘を残す（仕様整合との重複は今までどおり仕様整合を残す）。組み込みの severity とスコープの判定がそのまま効き、feature-dev の G-V ループが同じ指摘を `file:line:focus` で見分けられる

## [2.186.2] - 2026-12-18

### Fixed

- **2.186.0 の「組み込みの level は同じセッションの次の呼び出しに残る」を、確かめた範囲に直した**（README・設計書。GitHub issue #691）。組み込みの docs によれば、level と `--max-findings` は利用者が打った値を覚え、`claude -p` で渡した値は覚えない。Skill として呼んだときに渡した値を覚えるかは docs に無い。2026-12-17 に m1 で確かめたのは `--max-findings all` が残らないことだけで、level が残るかは確かめていない
- **`review-retro.sh` が組み込みの層の 3 つの gap を正しい分母で読み、是正先を示すようにした**（#691）。`builtin-not-invoked` は `builtin_run` を持つ self-review の回で、`payload:builtin_review` は #691 以降の self-review の回すべてで、`builtin-relay-mismatch` は publish が件数を突き合わせた回（publish が新しく残す `builtin_run.relay_compared` が真の回）で割る。`builtin-not-invoked` と `builtin-relay-mismatch` は欠測ではなく手順外なので、欠測の上位 2 件の枠から外し、包む agent の手順と写し替えを指す別枠のシグナルで出す。`payload:builtin_review` は、review 側ではなく self-review の publish 節を指す
- recall fixture（`evals/fixtures/recall/`）を今の self-review で回せるようにした。auto mode で回し、レポート本文を transcript から取る（`judge.py --transcript`）。plan mode ではレビューを始めずに止まり、auto mode の `.result` は Step 7 の報告だけになるため。`judge.py` は「組み込みのレビュー」の行を表に写し、起動していない回を判定不能にする。「指摘件数」の行は書き方が揺れても読む

### Changed

- 共有 references と README の self-review の記述のうち、Issue とセルフレビューが挙げた行（triage-guide・orchestration-rationale・design-review-guide・scoring-guide など）を、#691 の後の self-review に合わせた。self-review の節の多いファイル（orchestration-guide・orchestration-dynamic-rounds・triage-dynamic-gates）は、冒頭に「self-review の記述は #691 より前のもの」と注記した。meta-reviewer・反証・冷や読み skeptic の userConfig は review だけの層と書いた
- `--reviewer-model` の説明を直した。替わるのは仕様整合の reviewer だけで、recall fixture は仕様ソースを持たないので、fixture でモデルを比べるのには使えない
- 組み込みを包む agent は opus のまま据え置く（2026-12-18 決定）。sonnet で包んだ計測で、組み込みの fork は包む側のモデルと effort を継いだ（`claude-sonnet-5-5`・effort high / m1・CC 2.1.347）

## [2.186.1] - 2026-12-18

### Fixed

- **`review-retro.sh` が、`finding_ledger` を持つ回を含むログで集計の途中で止まらないようにした**（GitHub issue #702）。最上位のループの変数 `r` が層別なしの相関係数 `r` を上書きし、ループの後もその値が残っていた。テキストの出力は「層別なしの r」の行で TypeError になって exit 2 で止まり、それより後の節（区間の中央値など）が出ていなかった。`--json` は `agents_fleet_r` に指摘の記録の 1 行（dict）を出していた。相関係数の変数を `fleet_r` に、ループの変数を `fl_row` に改めた

## [2.186.0] - 2026-12-17

### Changed

- **self-review の中核を、subagent で包んだ組み込みの `/code-review high` に置き換えた**（GitHub issue #691。2026-12-15 決定）。main に入った後でバグが見つかった 3 つのコミットで比べると、組み込みは期待した指摘を同じだけ見つけ、費用は約 1/11・時間は約 1/7 だった
  - triage・explorer・観点別 reviewer・反証・meta-reviewer・冷や読み skeptic・直近レビューとの重複検出・Vault 照合・過去 PR のレビューコメントの取得（GitHub issue #286）・AGENTS.md の階層選択をやめた。Step は 1 → 1.7 → 2（構成の判定）→ 3（一括発行）→ 4（写し替えとスコープの判定）→ 5 → 6 → 6.4 → 6.5 → 7 → 8
  - 組み込みを包む agent（`references/prompts/builtin-review.md`）は、組み込みを `high --include-nits --include-pre-existing --max-findings all` で 1 回呼び、戻り値の JSON をそのまま返す。対象は新しい `scripts/builtin-target.sh` が git の状態から決める（未コミットの変更が無ければ `<base>...HEAD`、あれば省く。省いた回に組み込みが見ない push 済みの commit の数（Opus 5 の medium / high だけ）、base が origin の既定ブランチと違って起点がずれたこと、`--staged` で staged より広く見たことを **範囲** 行に書く。delta の回は削除したファイルを除いたパスを渡す）
  - 組み込みの level は同じセッションの次の呼び出しに残る。self-review を回した後に level を付けずに `/code-review` を打つと high で動く（2026-12-17 に m1 で実測。`--max-findings all` は残らず、件数は既定の上限に戻った）。level を付けて打てば、その値で動く
  - 戻り値は important を CRITICAL / 90、nit を MINOR / 80 に写す。pre_existing は新しい節「既存の問題」に分け、件数・FINDINGS_JSON・修正の対象に入れない
  - 仕様整合（spec-compliance）の reviewer は包む側で 1 体残し、Issue の仕様はこの reviewer にだけ渡す（2026-12-17 決定）。仕様ソースがある回は、Issue がスコープ外・別の作業と明記した事柄を求める指摘を、典拠の行を添えて外すか下げる
  - コメント推敲は、コードコメントを変えた回だけ起動する専任の agent にした。`--focus` / `--exclude` は仕様整合とコメント推敲に、`--reviewer-model` は仕様整合だけに効き、組み込みにはどれも効かない
  - spec-compliance は仕様を全文読む。節を絞って読むときも、その節で使う語を定義している節を読み、定義のために足したと示す（GitHub issue #665）
- Step 6 の定型を直した。**レビュー構成** 行を組み込みの書式にし、**組み込みのレビュー** 行を足した。**動的ラウンド**・**反証**・**実効上限** の行は消した。`## セルフレビュー結果`・**総合判定**・**指摘件数** の行と指摘の 2 行形・FINDINGS_JSON の形は変えていない

### Added

- `measure-tokens.sh` の `--json` に `layers`（組み込み・包む agent・仕様整合の usage・所要・CC の版・モデル）と `dispatch.agents_builtin` を足した。組み込みの fork は meta.json の `parentAgentId` で包む agent の部分木として数え、unresolved・wave・入れ子に入れない
- `review:completed` に `builtin_review`（呼び出し側が書く）と `builtin_run` / `spec_run`（publish が transcript から書く）を載せる。組み込みを起動しなかった回は gap `builtin-not-invoked` を立て、レポートの末尾に 1 行足させる（見る差分が無い回と、包む agent を起動したうえで失敗を申告した回は除く）。包む agent が戻り値の件数を変えた回は `builtin-relay-mismatch` を立てる
- 包む agent の指示はテンプレートで渡すので、手書きの指示に数えない。コメント推敲の専任 agent の `focus/comment-polish.md` も同じ

## [2.185.0] - 2026-12-13

### Added

- **`review:completed` の payload に、指摘ごとの記録（`finding_ledger`）を載せるようにした**（GitHub issue #677）。確信度の校正の段 1 で、報告と severity の付け方は変えない
  - reviewer（meta-reviewer・recall-skeptic を含む）の出力に、根拠の種類（`traced` / `spec-text` / `measured` / `external` / `preference`）・根拠の行・発現の条件（`unconditional` / `path-shown` / `speculative`）の 3 欄を足した
  - オーケストレーターは publish の直前に、本文・🔁 付録・取り下げた指摘の申告を入力ファイル（triage の `## meta` の `ledger_file=`）へ書く。publish が語彙と件数を検査して payload に載せる。入力が契約に合わなければ publish を止め、入力ファイルが無い回は `payload:finding_ledger` の gap を立てる
  - publish は申告を作業ツリーで確かめる。実在する行の無い `traced`・引用が見つからない（diff で消した行も探す。空白を畳んで 8 文字未満も含む）`spec-text` は `unsupported`、実在する行が 2 つ未満の `path-shown` は `speculative` に下げて記録する。申告の値も残す
  - 種類は triage がファイルごとに割り当てた値を継ぐ（triage が表を一時ファイルに書く）。payload に載せるのは 15 キーの値だけで、パス・本文・根拠の行は載せない
  - 根拠の行は、reviewer が書きがちな形（バッククォート・行番号の後ろの注記・`、` `,` の並べ書き・`:N` や `N` の省略形・列番号・範囲の `–` `〜`・repo の中の絶対パス）を読み替えてから確かめる。diff の旧側の行は、hunk の中の `-- ` で始まる削除行を見出しと読まない。triage は diff の見出しと色を利用者の設定（`diff.noprefix` / `diff.mnemonicPrefix` / `diff.srcPrefix` / `diff.dstPrefix` / `color.diff`）によらず固定し、`dir/{sub => }/x.py` の rename を `dir/x.py` として表に書く
  - publish-guard（PreToolUse）は、self-review の Step 6.4 で `ledger_file=` へ書く Write・Edit では鳴らない（macOS で `T//` の `/` を畳んで写したパスでも同じ）（手順どおりの Write で偽の警告を出し、その回の残りのガードを使い切っていた）
  - `review-retro.sh` に「指摘ごとの記録」の集計（報告の内訳・種類 × severity・申告を下げた割合・検証・合意の数）を足した
  - **この版から reviewer の prompt が変わる**。前後で列挙される指摘と確信度が動きうるので、`pre_adjust_counts` と報告件数の分布は、この版の前と後を分けて比べる

## [2.183.1] - 2026-12-12

### Fixed

- `push-target.py` が、`echo "C:\\" && git push` のように偶数個の `\` の直後で閉じる `"…"` を閉じていないと読み、後ろの push を見逃していた（#669 の作業で見つかった）。閉じ引用符の直前の `\` を 1 個だけ見てエスケープと判定していたのを、`"…"` の中では `\` が次の 1 文字を外すものとして左から走査する形に直した

### Changed

- 2026-12-11 の nightly の変異テストで生存した変異のうち 13 件（GitHub issue #687。`push-target.py`・`metrics_update.py`・`measure-tokens.sh` と、dev-workflow の `detect_commit_route.py`）を、殺すテストを足して消した。等価な変異は理由つきの `# mutation-ok:` で外し、等価でない変異が同じ行に載らないよう行を分けた。`push-target.py` のコメントの終わりを探す行は、印を置くと同じ行の等価でない変異まで外れるので、`-1` と比べる形にして等価な変異が出ないようにした。挙動は引用の修正のほかは変わらない

## [2.183.0] - 2026-12-11

### Added

- **`review:completed` の payload に、その回の review の種類（`review_kinds`）を載せるようにした**（GitHub issue #676）。種類は実装（`implementation`）・LLM 向けの指示文（`instruction`）・文書（`document`）の 3 つ。確信度の校正で、報告した指摘の精度を種類ごとに数えるための記録で、起動する agent の構成と報告は変えない
  - `triage-signals.sh` が diff の各ファイルにパスの規則で種類を割り当て、`## files` の 2 列目に出す。生成物・vendor は対象外で `-`。回の種類の集まりは size ファイルに書く
  - publish が size ファイルから読み、review と self-review の両方の payload に配列で載せる。並びは implementation・instruction・document の順に固定する。呼び出し側が書いた値は捨てる。語彙の外の値なら publish を止める。行が無い回（旧版・triage を経ていない回・numstat を取れなかった回）は載せず、gap も立てない
  - 割り当ての規則を triage-guide.md の `## 2.6` に、種類の定義と種類ごとの severity の目安を scoring-guide.md に書いた。目安はまだ使わない（reviewer に渡すのは校正の段 4）
  - orchestration-measurement.md `## 16` の表と、SKILL が渡さない値のリスト（review の step-7.md、self-review の step-6.4.md）に `review_kinds` を足した

## [2.181.3] - 2026-12-11

### Changed

- `push-target.py` の閉じ引用符を探すループの条件を行に分け、`j > 0` の行に `# mutation-ok:` の印を置いた（GitHub issue #669）。`j` は `find` の戻り値で -1 か 1 以上になるので、`j >= 0` への変異は挙動を変えない。印は行の変異をすべて外すので、同じ行にあった殺せる変異（`c == '"'` の反転）まで一緒に外さないよう分けた。挙動は変わらない
- 2026-12-10 の nightly の変異テストで生存した、`receipt-log.sh`・`push-target.py`・`measure-tokens.sh` の変異を殺すテストを足した（GitHub issue #669）。足したテストは次の 3 つを見る: 入力の `cwd` が無いディレクトリのときの記録 / heredoc の 2 行目以降・`\` のエスケープ・引用の中の `\` の扱い / テンプレートの組み合わせによる書き下ろしの判定

## [2.181.2] - 2026-12-11

### Fixed

- comment-polish と `detect-external-ids.sh` が、未コミットの変更（ステージ済みと未ステージ）を読むようにした（GitHub issue #670）。`--staged` が無いときは、base との分岐点と作業ツリーを比べる（`git diff <diff_base>`）。以前は `<diff_base>..HEAD` だけを読んでいたので、コミット前のコメントは `--staged` でステージしないと見えなかった。feature-dev の Phase 6.7 はコミットの前に呼ぶので、その run で足したコメントを読めていなかった。新しく作った未追跡のファイルは、self-review と同じく読まない。作業ツリーと比べるので、`detect-external-ids.sh` が出す行番号は今のファイルの行になる。`--staged` の挙動は変えていない（commit 前の hook が使う）
- self-review の Step 7 がコメント推敲の提案を comment-polish に渡す一時ファイルを、使い終わったら消すようにした（GitHub issue #671）。パスを決める `path` と消す `clear` は新しい `scripts/polish-findings-file.sh` が持つ。以前は消す手順が無く、利用者の作業ツリーに未追跡のファイルとして残り、コミットに入りうる状態だった

## [2.181.1] - 2026-12-11

### Fixed

- **報告閾値の実効値を、triage-signals.sh（self-review は Step 1、review は Step 2）が計算して出すようにした。オーケストレーターはその値を書き写す**（GitHub issue #657）。規則を読んで決めていた頃は、self-review の 419 回のうち 49 回（12%）が review の既定の MAJOR で回った。その 49 回では、閾値未満として外れた MINOR が 284 件あった（2026-11-01〜2026-12-10）
  - `triage-signals.sh` が `## size` の後に `## threshold`（`severity_threshold=` / `severity_threshold_source=`）を出す。スキルは経路で決める（`--pr` は review、`--base` は self-review）。userConfig は publish と同じ user settings から読む（パスは `lib/review-paths.sh` の `review_user_settings` の 1 か所）
  - 規則は `lib/severity_threshold.py` の `effective_threshold` だけが持つ。publish の `threshold_source` も同じ関数で比べ、食い違う回は今までどおり `unknown` にする
  - orchestration-guide.md `## 2`・self-review の step-5.md・review の step-6.md・orchestration-measurement.md の説明を「Step 1（review は Step 2）の値を使う」に直した。README の userConfig の表の既定値を「review は MAJOR・self-review は MINOR」に直した

## [2.181.0] - 2026-12-11

### Added

- **self-review と review に `--reviewer-model <opus|sonnet>` を足した**（GitHub issue #674）。reviewer の行だけをそのモデルで起動する。既定は `opus` で、指定しない回の挙動は変わらない
  - explorer・skeptic・反証 verifier・meta-reviewer・specialist・Markdown 推敲は今のモデルのまま起動する。reviewer の effort は今と同じく spawn ごとに `high` を渡す
  - 値が `opus` と `sonnet` 以外なら、レビューを始めずに止まる（`opus` で続けると、比べるつもりの腕が Opus のまま記録される）
  - recall fixture で Opus と Sonnet の見逃しと費用を比べるための口で、既定は替えない。payload は reviewer のモデルを持たないので、`sonnet` で回して publish した回は retro で Opus の回と分けられない

## [2.180.0] - 2026-12-10

### Changed

- **review 系のスキルから、実行時 effort（`${CLAUDE_EFFORT}`）による分岐をやめ、medium の構成 1 本にした。止まっていた動的層は変更の内容で起動する**（GitHub issue #655）。self-review は medium で直接起動するのが標準になり、xhigh/max でしか動かない meta・skeptic・Round 2 と、high 以上でしか動かない反証は、ほとんど起動していなかった。
  - 体数の上限は explorer 2 / reviewer 4 / specialist 3（束ねる）に固定した。冗長ペアは組まず、設計バンドルは常に使う。`plan-reviewers.sh` と `prior-fixes.sh` は `--effort` を受けなくなった（渡すと exit 2）。plan の `cap_source` は `scope` / `size` / `fixed`、上限で落とした理由は `fixed-cap` にした
  - 回し直しの上限は 1 回に固定した（`prior-fixes.sh` の `MAX_RERUNS`）
  - cold-read skeptic は high-risk surface を含む回に起動する（`--since` / `--rereview` は surface を問わない）。meta-reviewer は BLOCKER/CRITICAL が 1 件以上の回に起動する。反証は、対象が 1 件以上の回に起動する。対象は高 band（BLOCKER 60-94 / CRITICAL 80-94）と、high-risk surface の緩和帯（CRITICAL 70-79 / MAJOR 85-94）。判定は review Step 5.6 / self-review Step 4.6 の冒頭で 1 回だけ行う
  - Round 2（adaptive deepening）は起動しない。手順は消して経緯を `design-notes/orchestration-rationale.md` に残し、`prompts/explorer/re-explore.md` と userConfig の `enable_adaptive_rounds` を削除した
  - review-guide・review-triage・metrics-update の分岐も外した。どれも agent を起動しなくなったので、allowed-tools から Agent を外した。metrics-update は検証 agent を使わない。候補は絞らず、時期が来たら `## 15` を書き換える（`references/hypothesis-check.md` を削除）
- **起動条件が変わったので、計測の版マーカーを上げた**。`gate_schema` は反証 3 / skeptic 5 / meta 4 にした。review-retro.sh は skeptic を 5 以上、meta を 4 以上の回だけで判定する。反証の gate 3 以上の回は effort を問わず `fixed` 帯と付録の主層に入れる。#264 で xhigh/max 起点に戻した skeptic のロールバック条件と監視は、gate 5 の母集団に掛け直した
- publish は、新しい回が退役した skip_reason（`effort`・meta の `size-tier`）を出すと、gap `payload:<field>.skip_reason.retired` と WARN を出す（値は書き換えず、止めない）

## [2.179.1] - 2026-12-10

### Fixed

- `review-retro.sh` が「self-review の回し直し」の節で TypeError を出し、rc 2 で止まっていた不具合を直した（GitHub issue #660）。止まるのは「体数 vs fleet 時間の相関」の表を出した回。回し直しの集計と相関の表のループ変数が同じ名前 `rr` だったため、ループが集計を相関係数で上書きしていた。集計の名前を `rerun_counts` に変えた
  - 2.179.0 は、相関の表を出し、かつ `rerun` を持つ回が 1 件以上ある入力で止まる。2.179.0 から `rerun` を記録するので、ほぼ毎回止まっていた。`metrics-update.sh retro` も同じスクリプトを呼ぶので、集計が途中で止まっていた

## [2.179.0] - 2026-12-10

### Added

- **self-review の回し直しの回数を review:completed に載せ、#446 の上限で回し直しが止まっているかを計測で読めるようにした**（GitHub issue #643）。これまで回し直しの回数は payload に入っておらず、上限で止まったかを確かめられなかった。
  - publish が self-review の回に payload の `rerun` を注入する（呼び出し側の値は捨てる）。`--embed` の回は Step 7 を通らないので載せない（transcript の申告で判定する。`lib/invocation.py` の `embed`）。publish はその回の Step 7 より前に走るので、載せる値は 2 つの回を指す。`reruns` / `max_reruns` / `at_cap` はこの回の値。順に、この回が何回目の回し直しか（Step 7 の before-fix と同じ式）、effort で決まる上限、上限に達したかを表す。`prev_fix` は同じ作業ツリーの前の Step 7 の結果で、after-fix の判定・直した行数・その後に見直しが始まったかを持つ。1 回の Step 7 につき 1 回だけ載り、系列の最後の Step 7 は同じ作業ツリーで次の self-review が無いと載らない（イベントを増やさないための割り切り。2026-12-10 決定）
  - `prior-fixes.sh` に `rerun-state` を足した。after-fix は `changed_files` / `changed_lines` / `max_reruns` も記録に残す。publish が成功した回だけ `rerun-state --mark` で載せた印を付ける（dry-run と失敗の回は付けない）
  - `triage-signals.sh` は `--since` の tree を size ファイルにも書く（`since_tree=`。縮退して diff 全体を見た回も含む）
  - `review-retro.sh` に「self-review の回し直し」の節を足した。回し直し 0 回 / 1 回 / 2 回以上 / 上限に達した回の件数と、前の Step 7 の判定の内訳、直した行が次の回の見直しに数えられなかった回の割合を出す（`--json` では `rerun`）。⚠️ は出さない。後者は、次の self-review が `--staged` か別の tree を `--since` に渡した回だけを数える。見直さずに push した系列は `prev_fix` ごと載らないので数えない（2026-12-10 決定）
  - `orchestration-measurement.md` の `## 16` に `rerun` の行と読み方を書いた。この版以降の回で、上限に達した回の割合と、直した行が次の回の見直しに数えられなかった回の割合を追う

## [2.177.1] - 2026-12-10

### Fixed

- commit の照合の記録（`receipt-log.sh` / GitHub issue #429）が、デスクトップアプリの worktree のセッションで 1 件も残っていなかった不具合を直した。この種のセッションでは、hook はメインのチェックアウトの root で走る（Claude Code の docs の worktrees の頁）。hook はそこで HEAD の reflog を読んでいたので、worktree での commit を毎回「HEAD がこのコマンドで更新されていない」と判定して抜けていた。今は入力の `cwd`（Claude が commit した作業ツリー）へ移ってから判定する。`cwd` が無い入力では今までどおり hook の作業ディレクトリで判定する
  - m1 の transcript を見ると、2026-12-05 以降の worktree のセッションの commit は、ほぼ全件、hook が起動したうえで同じ理由で抜けていた。`if:` の条件に合わずに起動しなかったのではない
  - 記録は直した版を入れた後の commit から残る。1 週間の集計は、入れ直した日から測り直しになる

## [2.177.0] - 2026-12-09

### Added

- metrics-update が、比較表から review の改善の仮説を拾えるようにした（GitHub issue #644）。Step 6 は改善案の候補に「比較表で前回から崩れた層」を挙げていたが、前回の比較表を残しておらず判定できなかった。
  - `metrics-update.sh` に 2 つの出力を足した。1 つ目は前回の記録以降の層（`since_previous_comparison`）で、前回の記録以降の回がある層ごとに、前回以前の回と以降の回の中央値を並べる。2 つ目は層どうしの食い違い（`inversions`）で、同じ世代・規模・範囲で effort を上げた層の中央値が下がる指標を挙げる（報告件数と sub out k）。どちらも、母数が 5 件に満たない層は比べる材料にしない（母数は指標ごとに、値のある回だけで数える。fleet 分の測定不能や、sub の体数を数えられなかった回は入れない）
  - 前回以前と以降の切り分けには、状態ファイルの `last_ts_by_machine` をそのまま使う。状態ファイルの形（schema_version 1）は変えていないので、今ある状態ファイルで次の回から差分が出る
  - Step 6 に仮説の工程を足した。⚠️ 行・前回比・食い違い・語彙落ちから仮説を並べ、既存の issue（open と close）と突き合わせる。⚠️ 行と語彙落ちから立てた仮説は、これまでどおり既存に無ければ起票を検討する（語彙落ちは `## 16` の表に無いキーだけを仮説にする）。それ以外の既存に無い仮説は、effort に応じて別の agent が確かめてから起票する。low / medium の回は確かめずに「未検証」として報告に並べるだけにする。high では 1 体、xhigh / max では最大 3 体の agent が個々の回の payload を読んで判定する（transcript は第三者の書いた文を含むので読ませない）。確かめ方は `references/hypothesis-check.md` に書いた
  - 実行後レポートに、比較表から出た仮説（前回比・食い違い）の件数と、確かめて残った件数を出すようにした

## [2.176.0] - 2026-12-09

### Added

- **self-review の Step 7 で直した修正を見直さないまま push しようとしたら、最初の push を 1 回止める**（GitHub issue #637）。直した行に入った退行が、push の後に外のレビューで見つかった実例がある。Step 7 の `prior-fixes.sh after-fix` が回し直すべきか（`next=`）を記録に残し、次の self-review の Step 1 が新しい `prior-fixes.sh review-started` で見直しの開始を記録する。`git push` の前の PreToolUse hook（新しい `hooks/scripts/unreviewed-fix-guard.sh`）が新しい `prior-fixes.sh push-check` を呼び、回し直すべきなのに見直しが始まっていなければ push を止めて、`--since=<tree>` を付けた回し直しを案内する。同じ作業ツリーのまま push をもう一度実行すれば通す。上限に達した回（`next=stop`）・記録が無い回・判定できない回・`--dry-run`・ブランチを消すだけの push は止めない
  - blocker: 回し直すかを決めるのは呼び出し元のフローで、Step 7 の報告で示すだけでは、回し直さずに push した回を止められない。push の時点で記録を読めるのは code-review だけで、dev-workflow の push-reminder.sh から読むとプラグイン間の依存になる
  - fallback: hook が無い環境では、Step 7 の報告の「レビューを通していない修正」の節（`--since=<fix_base>` での回し直しの案内）が従来どおり残る
  - push かどうかと push する作業ツリーは `hooks/scripts/push-target.py` が字句の近似で決める。heredoc の本文・引用・コメントの中の push は push と見なさず、パイプの後ろの `-n` も `--dry-run` と見なさない。`-nv` のようにまとめた短いオプションと `:<branch>` の削除は dry-run・削除として通す。`timeout` や `if` の後ろの push と、`cd` と `git -C`（引用したパスを含む）で別の作業ツリーへ push する回は拾い、`$` を含むパスのように push 先を決められない回は止めない
- **agent の指示がテンプレートを Read させたかを計測に残す**（GitHub issue #637）。`measure-tokens.sh --json` が main の Agent 呼び出しの指示を数え、テンプレートのパスを渡さず指示を書き下ろした体を `agent_prompts.handwritten` に出す（`/references/prompts/` を含まない体と、reviewer・specialist で共通指示と観点のテンプレートの片方しか読ませていない体）。publish が payload の `agent_prompts` に載せ、書き下ろした体が 1 体以上なら WARN を出してレポート末尾に `⚠️ 計測:` の 1 行を足させる

### Changed

- **指摘への修正を確かめる self-review（`--since` と `--rereview` の回）で、体数を規模で下げず、冷や読み skeptic を effort と surface を問わず起動するようにした**（GitHub issue #638）。指摘に応じた直後の差分は小さいので、規模と effort で強度を落とすと見落としが残る（実測: レビュー指摘への対応 80 行を medium・small 帯で回し、オプションを消したことでテストが外のリポジトリへ書くようになった退行を誰も拾わなかった）。plan に `--rereview` を足し、`--delta` と `--rereview` の回は規模キャップを reviewer・explorer・specialist のどれにも掛けない。skeptic を止めるのは userConfig と `--focus` / `--exclude` だけ。`recall_skeptic.gate_schema` を 4 に上げた（初回の diff 全体の回のゲートは 3 と同じ。retro の価値率と監視クエリは再レビュー・delta の回を外す）
- review-triage は、fix now が 1 件以上の回の最後に、その指摘を `--prior-findings` の JSON で出し、直す前の tree を控えて `/code-review:self-review --rereview --since=<tree> --prior-findings=<path>` で確かめるよう勧める（外部の指摘を reviewer に前回の対象として届け、直した差分を主に見させる）
- reviewer の指示に 2 つ足した（GitHub issue #637 / #638）。delta が消した・変えたもの（オプション・引数・設定・分岐など）が果たしていた役割を、呼び出し側とテストを grep して確かめる。前回の指摘が示した種類の問題を、修正した行の外まで探す。冷や読み skeptic にも、消した・変えたものの役割を確かめる手順を足した（修正を確かめる回はこの手順を必ず回す）

## [2.175.5] - 2026-12-09

### Fixed

- review-triage の修正の影響の確認で、代わりが決まった指摘を fix now に直行させていたのを、決定規則 4 の規模の判定へ戻すようにした。代わりの手当てを含めると規模を超えて follow-up に回した指摘と、要確認にした指摘には、失われる役割と代わりを起票文面と行に残す（GitHub issue #636）

## [2.175.4] - 2026-12-09

### Fixed

- review-triage が、指摘の事実だけを確かめて、提案どおりに直したときの影響を見ないまま fix now にしていたのを直した。指摘の事実が正しいことと、提案どおりに直してよいことは別の問いなので、Step 2 で fix now に決める前に「修正の影響の確認」を通す。提案の修正が触る範囲（呼び出し元・テストが頼っている性質・副作用・既定の挙動）を書き出し、失われる役割ごとに代わりを決める。代わりの決まらない役割が残れば要確認に回し、2.4 の下書きでは、その役割の代わりに何を置けば直せるかを尋ねる。fix now の行には修正の影響と失われる役割の欄を足し、修正後に返す 2.1 の返信に、影響をどう見たかを 1 行足すようにした（GitHub issue #636）

## [2.175.3] - 2026-12-09

### Changed

- review の締めフロー 3 で作るレビュアー発信の行単位の指摘（2.6 と `[re-flag]` の 2.5）に謝辞を付けないようにした。reply-tone-guide.md の 0.6 の謝辞の項目を、PR 全体のコメント（2.7 承認メッセージ）と著者発信の返答（2.1〜2.5）に限った。行単位のコメントが並ぶと同じ謝辞が繰り返され、要点が後ろへずれるため。レビュアーの謝意は 2.7 の承認メッセージに 1 文でまとめる（テンプレに謝辞を足し、0.6 では謝辞と署名の 2 項目を点検する）。2.6 のテンプレと 1.2 の言い回し表、closing-flow-guide.md の 0.6 の適用範囲の記述も合わせた（GitHub issue #624）

## [2.175.2] - 2026-12-09

### Fixed

- `fetch-pr-context.sh` が gh の stderr を JSON と混ぜて受けていたのを、stdout だけを受けるよう直した。最近の gh は成功しても stderr へ `hint:` の行を出す。その行が JSON の前に入って jq が `parse error` で止まり、review-triage の Step 1 がコメントを 1 件も集められなかった（GitHub issue #626）。同じスクリプトを `--save` 付きで呼ぶ review と review-guide も、PR コンテキストを取得できずにいた。stderr は取得に失敗したときのエラー文にだけ使い、どの取得が失敗したかと gh のエラー文を出す挙動は変わらない

## [2.175.1] - 2026-12-07

### Fixed

- 帯（review-state）の読み直しの handler を review-state に移した。2.175.0 は guide-diff と review-progress の handler から `$` を渡して呼んでいたが、`$` を import 越しに渡すことを拒む版の Claude Code では hooks の読み込みに失敗し、code-review の mod が全部動かなくなっていた（GitHub issue #574）。セッションの開始で行うコマンドの登録と、レビューの帯の agent の数え方は変わらない

## [2.175.0] - 2026-12-07

### Added

- **self-review と review-guide を今の変更に対して済ませたかを、プロンプトの上の帯に出す mod を足した**（GitHub issue #574）。例: `レビュー: self-review 済み（後に変更あり） · review-guide 未`。review-progress の帯はレビューの実行中しか出ず、publish で消えるので、済ませたことが残らなかった。実装は `hooks/review-state.tsx`
- 記録は作業ツリーごとの git dir に置く。self-review は publish（`publish-review-event.sh`）が、`claude-self-review.json` にブランチ・head・レビューした内容の tree・scope を書く（dry-run の回は書かない）。events.jsonl にはブランチを載せない（集計先に業務の語が入りうる）。review-guide は、`guide-order.sh` の記録 `claude-review-guide.json` に tree（tracked の snapshot）と branch を足した（schema は 1 のまま）。`triage-signals.sh` は `reviewed_scope=index|tracked` も出す
- 帯は、記録した tree と今の作業ツリーを `git --no-optional-locks diff --quiet` で比べる。scope が index なら `--cached` を付ける。exit 0 なら「済み」、1 なら「済み（後に変更あり）」、それ以外（tree が gc で消えたなど）は「照合できない」と出す。tree を作れなかった review-guide の記録は head を比べ、違えば「済み（後にコミットあり）」と出す。別のブランチの記録と、branch を持たない古い版の記録は使わない。どちらも無ければ出さず、片方だけなら他方を「未」と出す。未追跡のファイルは比べない（self-review の diff も含まない）
- 読み直すのはセッションの開始と main のターンの終わりだけ（プロンプトを送るたびに git を叩かない）。どちらのイベントも 1 プラグインで 1 度しか登録できないので、guide-diff（セッションの開始）と review-progress（ターンの終わり）にあった handler を review-state に移した。コマンドの登録と、レビューの帯の agent の数え方は変わらない

### Changed

- `reviewer_plan.py` が session-context を spec-compliance の仕様ソースに数える条件へ、「`issue_id` か本文がある」を足した。feature-dev が書く作業モードだけの最小形で、spec-compliance が毎回起動しないようにする。triage-guide の `## 2`・`## 3`・`### 6.5` と plan-reviewers.sh の冒頭コメントも合わせた

## [2.174.1] - 2026-12-07

### Changed

- **nightly の変異テストで生存した 17 個を片づけた**（GitHub issue #615）。12 個は殺すテストを足した。`receipt-log.sh` は、消えた tree と一致しなかった tree が並ぶ回と、親との比較で git が失敗する回（失敗する git を PATH の前に置いて再現する）。`receipt-report.sh` は、event 名を文字列として含むだけの行、ts・payload・sha を欠いた行、同じ sha の 2 行目、`--json` の `since`。`measure-tokens.sh` は、`--agents-until` と同じ timestamp の sub の行も外れること。残る 5 個は等価変異として `# mutation-ok:` で外した。`receipt-log.sh` のループの打ち切りと読み飛ばし、`receipt-report.sh` の前段の絞り込みと `ensure_ascii`、`lib/live_ledger.py` の引数の長さの境界の 5 つ。この印は行の変異をすべて外すので、殺せる変異と同じ行にあった `receipt-log.sh` の打ち切りと `live_ledger.py` の長さの判定は、等価な変異だけが乗る行に分けた。挙動は変えていない

### Fixed

- **`receipt-report.sh` が、改行を含む `--since` を受け付けていた**（GitHub issue #615 のセルフレビューで見つけた）。日付の検査を grep の行ごとの照合から文字列全体の照合に替え、引数の誤りとして exit 2 で止める。これまではどれか 1 行が日付なら通り、どの行も期間の外になって 0 件を返していた
- **`receipt-report.sh` が、深い入れ子の JSON の行で集計ごと異常終了していた**。`json.loads` の RecursionError も壊れた行として読み飛ばす

## [2.174.0] - 2026-12-05

### Added

- **core のファイルに import を足した diff では、変更ファイルが少なくても pattern-consistency を起動するようにした**（GitHub issue #606）。業務 PR で、controller 層のクラスが service の実装パッケージの具象クラスを直接 import していた。他の controller はすべて interface 経由で呼んでいたが、self-review を 2 回通しても残った。pattern-consistency の起動条件がコードの変更ファイル数 10 以上だけで、小さい diff では起動していなかったと推測している（その回の構成は確かめていない）。`triage-signals.sh` の focus-signals に `import-added` を足した。core の追加行のうち、行頭の import / from-import / export-from / use（Rust の `pub use` を含む）/ C# の using / #include / require・include（PHP の `_once` を含む）と、行頭から続く代入の右辺の require の呼び出しを数える（テスト・doc・生成物は数えない。行内のどこでも見ると、コメントの中の require に当たる）。Go のグループ import は `import (` の行だけを数え、既存のグループの中に行を足しただけの diff は拾わない。pattern-consistency の観点には「新しく足した import・依存の向き」の手順を足した。同じディレクトリの既存ファイル（少なければ同じ名前の別ディレクトリ）を母集団にし、同じ相手を別の形で参照していれば指摘する。この repo の直近 80 PR のうち、新しいシグナルが出るのは 5 PR で、当たった行はすべて実際の import 文だった
- **comment-accuracy の観点に「参照先の実在」の手順を足した**（GitHub issue #606）。同じ業務 PR で、足したコメントが実在しないエンドポイントを指していた（コントローラーのメソッド名を URL パスの形で書いていた）。追加・変更したコメントが名前で指す URL パス・関数名・ファイルパス・マッパーの id などを `git grep` で引き、定義が無いものや別の種類のものを `[参照先]` として指摘する。comment-polish には足していない。comment-polish が担当するのは 2 観点の推敲と git 外の参照 ID の除去で、コメントの評価の軸は 2 観点から増やさない決まりがある（comment-rule.md）
- どちらの指摘も実行時の挙動を変えないので、reviewer-common.md の規則どおり MINOR が既定になる。経路を file:line まで書けたときだけ MAJOR にする

## [2.173.0] - 2026-12-05

### Added

- **レビューの外の agent を計測の窓から外す打点 `review-timing.sh mark ext` と、それを読む `review-timing.sh ext` を足した**（GitHub issue #607）。publish はこの時刻を `measure-tokens.sh` の新しい `--agents-until` と `lib/live_ledger.py` の新しい `--until` に渡し、それより後に起動した sub の agent を `dispatch`・`tokens.sub_*`・`tokens_live` に数えない。上限を掛けた回は `tokens.agents_until` にその時刻が載る（main と closing の区間を、掛けていない回と分けて読むため）。打点が無い回の値は変わらない

### Changed

- **review の決定系 doc の design-review を、締めフロー 1（指摘の精査）の前に呼ぶようにした**（GitHub issue #607）。これまでは締めフロー 4 の publish と retro の後に呼んでいた。そのため利用者は、決定の質の指摘を見ないまま精査と投稿ドラフトを決めていた（業務 PR の RFC で、ドラフトを決めた後に MAJOR 3 件が出た）。今は Step 7 の締めフロー 0（head と会話の取り直し）の後に呼び、「🧭 決定の品質」の節を出してから 1 へ進む。publish は締めフロー 4 のまま。publish の後に置いていたのは、design-reviewer の agent を計測の窓（t0 から publish まで）に入れないためだった。そこで、design-review を呼ぶ直前に `review-timing.sh mark ext` を打ち、それより後に起動した agent を計測から外す（Added の項）。上限を t2 にしなかったのは、t2 を早く打った回を `fleet-span-mismatch` が t2 の後に起動した agent で検出しているため。main 側（`tokens.main_*`）と区間の `duration_closing_min` には上限を掛けないので、委譲した回は design-review の main の消費と所要も入る（design-review-guide.md の 5 節に書いた）。self-review は publish の後に呼んでも、指摘を直す Step 7 より前に結果が出るので、位置を変えていない
- **`## decision-docs` に doc の行がある回は、構成テーブルの `design-review` の行を必須にした**（GitHub issue #607）。起動しない回も理由を書く。review の Step 7 はレポートを出す前に行の有無を点検し、無ければ止まって design-review-guide.md の 1 節で起動を決め直す。行が無いと、design-review を呼ぶ予定があるかをレポートから読めなかった

## [2.172.0] - 2026-12-05

### Added

- **commit の内容が self-review を通ったかを照合し、止めずに記録だけする hook を入れた**（GitHub issue #429）。commit の時点で照合する警告を入れたら、どれだけ誤って鳴るかを 1 週間の記録で測るための実験で、止めない・警告しない・会話に何も注入しない。指紋はレビューした内容の tree にした。self-review の Step 1（triage-signals.sh）が diff と同じ範囲で tree を作り（追跡しているファイルの作業ツリー。`--staged` なら index）、publish が `review:completed` の `reviewed_tree` に載せる。新しい PostToolUse hook `hooks/scripts/receipt-log.sh` は `git commit` の後に、commit が変えたファイルごとに直近の self-review の tree と比べる。比べた結果は `commit:receipt_checked` として `review:completed` と同じ events.jsonl に書く。payload は `sha` と `checked` / `matched` / `would_fire` だけ。中身が同じなら、間に `git add` や commit があっても一致する。PreToolUse で index を見る案は採らなかった。m1 の transcript では、`git commit` を含む呼び出しの 83.6% が同じコマンドで `git add` か `-a` もしていて、ほとんどの commit で誤って鳴る。merge の commit・空の commit・メインのチェックアウトに `.claude/` が無い repo には書かない。tree が消えて決められない回は鳴る側に数えない。集計は新しい `scripts/receipt-report.sh`（`--since` / `--logs` / `--json`）で、区分ごとの件数と「鳴るはずだった」割合を出す。一致しないファイルをどのレビューでも見ていない commit（レビューの tree でそのファイルが commit の親と同じ）は「レビューの記録が無い」に数え、レビューを飛ばした commit の候補にする。self-review の Step 7 の修正は publish の後に入るので「レビューの後に変わった」に数えられ、誤って鳴る側の候補はこの区分から読む。作業ツリーの tree を作る処理は `lib/review-paths.sh` の `review_snapshot_tree` にまとめ、prior-fixes.sh もそれを呼ぶ。payload 契約（orchestration-measurement.md の 16 節）・README・CLAUDE.md と INDEX.md のイベント表も合わせた

## [2.171.1] - 2026-12-05

### Fixed

- **review の締めフローの前と投稿ドラフトを書く前に、PR の head と会話を取り直すようにした**（GitHub issue #608）。締めフローは人の応答を待つので、Step 1 から数時間たつことがある。その間に著者が直しを push しても、Step 1 の head の結果のまま、直った指摘を「まだ直っていない（re-flag）」と報告していた。新しい `scripts/refresh-pr-head.sh` が head を取り直し、Step 1 の値と違えば増えたコミットと変わったファイルを出す。あわせて PR コンテキストを取り直し、Step 1 の後に増えた会話の行と resolve 済みの行単位スレッドも出す（PR の本文は著者が返信の行と同じ字面を書けるので比べない。スレッドが 100 件を超える PR では先頭 100 件しか見ていないことも出す）。re-flag の指摘は、元のスレッドが resolve されているか解消の返信が付いていれば「解消済みの可能性」と添える。精査では取り下げの候補に、ドラフトでは対象から外す候補にする（外すかは利用者が決める）。Step 1 の `headRefOid` は書き換えない。レポートは Step 1 の head を読んだ結果で、子 agent の HEAD 検証と `head_verified` も Step 1 の値で照合したものだから。手順は closing-flow-guide.md の新しい 0 節にあり、step-7.md の締めフローに 0 を足した
- **nightly の変異テストで生き残った `prior-fixes.sh` の変異を等価として外した**（GitHub issue #605）。回し直しを数える条件 `[ -n "$SINCE" ] && [ -n "$PREV_TREE" ] && [ "$SINCE" = "$PREV_TREE" ]` の 1 個目の `&&` を `||` にしても、bash では `(A || B) && C` と結合する。値が一致した両辺は片方が空でなければ両方とも空でないので、`SINCE` と `PREV_TREE` が空か空でないかの 4 通りすべてで結果は変わらない。同じ行に理由つきの `# mutation-ok:` を置いた。変異は 1 規則につき行の最初の 1 箇所だけ作られるので、印が外すのはこの 1 個だけ

## [2.171.0] - 2026-11-29

### Added

- **self-review の Step 7 が、直した行をレビューを通していない修正として示し、回し直しの回数に上限を付けるようにした**（GitHub issue #446 / 2026-11-29 決定）。Step 7 の修正は再レビューを通らない。指摘を直すたびに回し直すと、回すたびに新しい指摘を直して差分が出るので収まらない（11 回続いた実例がある）。収まる基準は「上限回数 + delta」にした。直す前に `prior-fixes.sh before-fix` で作業ツリーの tree を記録し、直した後に `prior-fixes.sh after-fix` が変わったファイルと行数・回し直しの回数・上限を出す。報告の末尾に「レビューを通していない修正」の節を足し、回し直すなら `--since=<fix_base>` を付けるよう示す（`--since` は直した行を主に見る / #313）。その `--since` で回し直した回だけ回数を 1 足し、effort で決めた上限（feature-dev の G-V ループと同じ表。`medium` は 1 回）に達したら回し直しを勧めない。回し直すかは呼び出し元のフローが決め、単独で起動した回は利用者が指示したときだけ回す。記録は作業ツリーごと（`review_path fixbase`）で、`before-fix` は最初に前回の記録を消す（失敗した回に前回の起点からの変更を出さない）。`--since` を付けない回し直しは数えない。Step 7 で作った未追跡のファイルは回し直しても見ないので、`untracked_files=` で数えて報告に印を付ける。Step 1 の `--since` の節・prior-fixes-guide.md の 5 節も合わせた

## [2.170.0] - 2026-11-29

### Changed

- **self-review の Step 7 で修正方針を聞かず、指摘を全部直すようにした**（GitHub issue #589 / 2026-11-28 決定。文書への指摘の扱いと残す確認は 2026-11-29 決定）。見出しは「7. 指摘の修正と報告」。これまでは AskUserQuestion で「すべて修正 / BLOCKER/CRITICAL のみ / このまま」とコメント推敲・Markdown 推敲の採否を聞いていたが、選ばれるのはほぼ推奨の選択肢で、聞くたびに作業が止まっていた。指摘は severity によらず全部直し、md ファイルへの指摘もコードと同じに直す。コメント推敲は全件、Markdown 推敲は `[確実]` の分だけ当てる（0 件なら当てない）。聞くのは、直し方の候補が 2 つ以上あり、選び方で挙動か契約が変わり、diff・spec・Issue・ADR から選べない指摘だけで、ほかを直した後に 1 問ずつ聞く。Recommended は付けず、回答が無ければ直さずに見送る。訂正の伝播前ガード（#71）は直す前に通し、一次ソースで覆った指摘は典拠と並べて見送る。BLOCKER を残したときの再確認は無くし、直した後に出す定型の報告（`### 🔧 Step 7: 修正の結果`）の先頭に残した BLOCKER を出す。publish が出す行は `Step 7 で直すもの:` に変えた（件数から決める判定は同じ）。md-polish-guide.md の 4・6 節・prior-fixes-guide.md・comment-polish・design-review-guide.md・scoring-guide.md・step-6.4.md・step-8.md・worktree-teardown-flow.md・orchestration-measurement.md・review-guide-format.md・self-review の step-1.md と step-6.md（レポートの別枠の見出しと、fleet 区間・publish の段落の Step 7 の呼び方）・orchestration-optional-flows.md の 15 節・README・commands/self-review.md の記述と、prior-fixes まわりのスクリプトのコメント、recall fixture の README（対話モードでは 1 回ごとに fixture を作り直す）も合わせた

## [2.169.9] - 2026-11-28

### Changed

- **語彙外の値だけを渡した `--exclude` を、引数なしと同じ全体の回として扱うことを文書に書いた**（GitHub issue #535 / 2026-11-28 決定）。plan はもともと `scope=full` にして規模キャップを掛けていたが、self-review の `step-1.md` の絞り込みの定義は字面ではこの回も含み、skeptic と反証を `scope` で飛ばす読み方ができた。外す観点が 1 つも残らないので構成は全体レビューと同じにし、skeptic と反証も動かす。`--focus`（#388）は語彙外の値だけでも絞り込みのまま。triage-guide の `## 3`・`## 4`・`### 6.2`・`### 6.5`（`--since` と一緒の回）・`## 7`、triage-dynamic-gates.md、self-review の `step-1.md`（`--since` の節）・`step-2.md`・`step-6.md`、reviewer_plan.py のコメントにも同じ但し書きを入れ、plan がこの回に `scope=full`・`cap_source=size` を出すことをテストで固定した
- **Round 2 の圧縮を、どの回も plan の `cap_source=size` だけで決めるようにした**（GitHub issue #535 / 2026-11-28 決定）。構成を plan で決めない回（review の default-mode 以外のモード、self-review の `--since` で delta が空の回）は、これまで帯に条件を手で当てていた。この回も `cap_source` を得るために plan を `--effort` と帯（self-review は `delta_size_tier`）つきで呼び、`cap_source` の行だけを使う（構成の行は読まず、check も呼ばない）。`orchestration-dynamic-rounds.md`・triage-guide の `### 6.3`・`### 6.5`・review の `step-3.md`・`step-5.5.md`・self-review の `step-2.md`・`step-4.5.md` と、triage-dynamic-gates.md `## 8` の表をこの書き方にそろえた。仕様ソースを得るために plan を呼ぶ 2 か所（review の `step-3.md` と `orchestration-optional-flows.md`）にも `--effort` を足した（省くと plan は high として数える）。default-mode 以外で plan を呼ぶ例外の説明（review の `step-3.md`・`orchestration-guide.md` の `### 8a`）と、publish の `plan_expected` のコメント・そのテストの docstring にも `cap_source` の用途を足した。消費サイトの SSoT pin を打ち直した

## [2.169.8] - 2026-11-28

### Changed

- **変異テストの印 `# mutation-ok:` で 2 個以上の変異を数なしで外していた 18 行を直した**（GitHub issue #579）。外した変異がすべて等価な行は `# mutation-ok(N):` と数を書き、等価でない変異が混ざる行は式を折り返すか if を分けて、等価な変異だけを印の行に残した。挙動は変えていない。publish-review-event.sh の `ok()` では、下限の比較に等号を足す変異は等価ではなかった（`start` は秒に丸めるので `t0` と一致しうる）。そこで、`t0` と同じ秒に起動した agent を採ることを表明するテストを足した。triage-signals.sh の AGENTS.md を探すループは終わりの判定を `until` の条件に移し、無限ループになって時間切れでしか落とせない変異を無くした。変えた行に変異テストを回し、印の外に出た変異 25 個がすべてテストで落ちることを確かめた

## [2.169.7] - 2026-11-28

### Changed

- **review-retro.sh と lib/metrics_update.py が別々に持っていた payload の判定を、`scripts/lib/payload_judge.py` に移して両方から import するようにした**（GitHub issue #536）。移したのは、世代の `gen_of`・再レビューの `is_rereview`・delta の `scope_mode_of` と、数値を読む `num`・版マーカーを読む `schema_of`・tokens のスケールの下限 `TOK_SCALE_MIN_SCHEMA` の 6 つ。後の 3 つは parity テストの対象外だったので、retro と式がずれても気づけなかった。判定の理由を書いた retro の docstring とコメントは移した先に残した。metrics_update.py にあった複製と、retro の本文から関数を切り出して突き合わせる parity テスト（`RetroParityTest`）は消し、移した関数を lib の単体テスト（`test_code_review_payload_judge.py`）で見るようにした。手元の計測ストアで、移す前と後の retro と metrics-update の出力（テキスト・`--json`）が同じことを確かめた

## [2.169.6] - 2026-11-27

### Changed

- **review-guide-format.md の「読み合わせの締め」と README の変異テストの節で、呼び出し元が回すかの決め方を役割の語で書くようにした**（GitHub issue #537）。`変異テスト:` の行を読む呼び出し元（issue-workflow の軽量フロー・feature-dev の Phase 7・dev-workflow の git-commit-helper）の名前は残し、回すかと、回す前に聞くかは呼び出し元が決める、とだけ書き、聞かずに回す・承認を得てから回す・聞くだけで自分では回さない、の 3 つの役割を並べる。`回し方:` の欄は正本が出すコマンドなので、呼び出し元が決めるものに含めない。SSoT pin は正本から消費サイトへの向きしか見ないので、呼び出し元が回すかの決め方を変えても名指しの行は確認の対象に上がらなかった。README で抜けていた git-commit-helper も足した（2026-11-27 決定）
- **分けた skill の手順の置き場所を「SKILL.md Step N」と呼んでいた 13 行と、番号の無い 2 行を、Step ごとのファイルを指すように直した**（GitHub issue #537）。review-guide-format.md・commands/review-guide.md・triage-guide.md・prompts/pr-context-rules.md・reply-tone-guide.md・triage-dynamic-gates.md・orchestration-measurement.md の `## 16`。形は「<skill> の Step N（`skills/<skill>/references/step-<番号>.md`）」（2026-11-27 決定）。消費サイトの SSoT pin を打ち直した

## [2.169.5] - 2026-11-27

### Changed

- **review-guide の Step 5・6・7 の SSoT pin を、review-guide-format.md の節の pin に置き換えた**（GitHub issue #538）。SSoT pin の anchor が全角括弧「（」の手前でも見出しに当たるようになり、これまで引けなかった節を引けるようになったため。Step 5 はファイル全体の pin を `## レポートテンプレート` と `## ガイド非表示の開始行（…）` の 2 本に、Step 7 はファイル全体の pin を `## 読み合わせの締め（Step 7）` に、Step 6 は子の見出し 5 本（「レビュー観点（確かめた結果）」「修正」「置き場所」「関連ファイル」「コード」）の pin を親の `## 精読の解説（Step 6 / 読み合わせ）` 1 本にした（親の節の冒頭にある解説のテンプレートも確認の対象に入る）。正本のファイル全体の pin が無くなったので、関係のない節を直しても Step 5・7 は打ち直しの対象に上がらない
- **scoring-guide.md の「報告閾値を割った指摘の記録」の冒頭の注記を、新しい anchor の区切りに合わせて直した**（GitHub issue #538）。「区切りは `.` と空白だけなので括弧付きの見出しは引けない」と書いていたが、全角括弧の補足を後ろに足しても引けるようになった。守るのは見出しの先頭の文言を変えないことだと書き直した。この節を pin している self-review の Step 5・6 と review の Step 6・7 の pin を打ち直した

## [2.169.4] - 2026-11-24

### Changed

- **review-guide の SKILL.md（47 KB）を Step ごとに `skills/review-guide/references/step-<番号>.md` の 9 本へ分けた**（GitHub issue #447）。Read 1 回で返る範囲（約 42 KB）をもう超えていて、Step 7 の後半が範囲の外にあったため。SKILL.md には違い・絶対厳守ルール・パイプライン設計・Additional Resources と、各 Step の見出しと Read の 1 行を残し、Step 6 の入口の条件（`WALKTHROUGH=1` の回か、利用者が精読の解説を頼んだ回）を見出しの下に上げた。各 Step ファイルの末尾は次の Step を指し、Step 7 で終わる。Step の本文と番号は変えていない。正本の節を言い換えている Step 0・2〜7 には SSoT pin を置いた（orchestration-guide.md の `## 0`・`## 3.5`・`## 5`、review-guide-format.md の `## 4 項目の書き方`・「レビュー観点（確かめた結果）」「修正」「置き場所」「関連ファイル」「コード」「回し直すかの判断」「変異テストの提案」、見出しで引けない節を言い換えている Step 5・7 には review-guide-format.md の全体、explorer-common.md の「diff の取得」、explorer-prompts.md の「プロンプトの組み立て方」）。Step 5 の末尾には、Step 6 へ同じターンで進む回（`--hide-guide`）と利用者の返信の後に進む回を書き分けた。同名の command（`commands/review-guide.md`）の本文にも、review と同じく、各 Step の手順は Step ごとのファイルにあり Step に入るたびに読む旨を足した

## [2.169.3] - 2026-11-23

### Changed

- **orchestration-measurement.md の `## 18` に、metrics-vocab の warning が Stop hook と pre-commit にも出るようになったことを書いた**（GitHub issue #478）。repo 直下の `machine-layer.sh` が errors の無い回も `[metrics-vocab]` の行を拾って検出に載せ、pre-commit は表示だけして commit を止めない。これまでは「Stop hook と pre-commit は errors が無い回の warning を表示しない」と書いていた

## [2.169.2] - 2026-11-23

### Changed

- **`metrics-update.sh` と `lib/metrics_update.py` の生存した変異を解消した**（GitHub issue #522）。挙動は変えていない。検証していなかった挙動にテストを足した: 値の無い `--logs` と末尾の `--store`、ログもストアも無い retro、`num` と `median`、`read_events` の読み飛ばし（壊れた JSON・dict でない行・別の event・payload が dict でない行）、状態ファイルの形の誤り・ts の無い回・版別の件数・同じログを 2 回渡した回、`git_info` と `git_log_since` の失敗の理由、比較表の並び順と中央値（0 は残し、負の値は捨てる）と報告件数、`## 15` の印の読み方、`DENY_KEYS` の読み方と `sanitize_diff` の再帰。等価変異の 3 行には理由つきで `# mutation-ok:` を付けた。等価でない変異と同じ行にあった 3 か所は、行を分けるか条件を外して印を要らなくした（`read_events` の空行の判定・`parse_baseline_marker` の節の終わり・`metrics-update.sh` の `LOG_ARGS`。`LOG_ARGS` は空でも `--logs` を付けるようにしたが、python 側は空の `--logs` を `[]` と読むので結果は変わらない）

## [2.169.1] - 2026-11-22

### Fixed

- **review-guide の変異テストの「要るか」で、道具が変異できない文字列の中の分岐を数えないようにした**（GitHub issue #505）。条件 1（壊すと結果が変わる行を足した・変えた）に数えるのは、分岐がソースの言語の式・文として書かれている行だけにした。SQL（クエリビルダのタグ付きテンプレートを含む）・設定値などの文字列の中身にだけ分岐がある変更は、言語から選んだ道具（Stryker 等）がその分岐を 1 つも壊さないのに `提案する` になり、理由（対象外）と結論が食い違っていた。`不要` の例に「1 に当たる分岐が文字列の中にだけある」回を足した。例外は 2 つ: 正規表現のリテラルは Stryker が変異させるので JS / TS では数え、`.claude/mutation-test.sh` の宣言がある回は文字列の中も数えて判定を宣言に任せる（`.sh` に埋め込んだ python を変異させる宣言もある）

### Changed

- 締めの `変異テスト:` の行の契約で、回すかの決め方を呼び出し元ごとに書き分けた（GitHub issue #444）。feature-dev の Phase 7 は `提案する` の回を聞かずに回し（推測した道具の回し方も同じ）、issue-workflow の軽量フローは承認を得てから回し、dev-workflow の git-commit-helper は回すかを聞くだけで自分では回さない。`<ref>` の段落・推測した道具の回し方・パスの引用の段落の「承認を得てから回す」前提の文も、聞かずに回す呼び出し元があることに合わせた。聞かずに回す呼び出し元は、回す前にコマンドを示し、結果の報告にも添える。README の「読み合わせの後の変異テスト」と `detect-mutation-tool.sh` の冒頭コメントも同じく直した

## [2.169.0] - 2026-11-21

### Added

- **`/code-review:metrics-update` を追加した**（GitHub issue #480）。計測結果を更新し、関連する issue にコメントし、改善案があれば起票する作業を、固定の手順で回す skill（command と対）。この作業はこれまで 2026-10-16〜11-08 に 6 回手で回していて、集計スクリプトを毎回その場で書き直していた。そのため、フィルタ（世代・再レビューの除外・transcript の取り違えが直った版）・前回からの差分・コメント先の選び方が回ごとにぶれた
  - **集計は新しいスクリプト `scripts/metrics-update.sh`（本体は `scripts/lib/metrics_update.py`）が出す**。出すもの:
    - 見た範囲（計測ストアと手元のログの件数・main の commit・版）
    - 前回の記録からの差分（マシン別・plugin 別・版別の新しい回と、`code-review/` を触った commit）
    - 世代 × effort × size_tier × delta / full で割った比較表（区間・トークン・報告件数・dispatch の欠測率の中央値。再レビューは除き、その件数を出す。dispatch とトークンは 2.130.6 以上に絞る。`--split-version` で版の前後に割り、`--generation` で 1 世代に絞る）
    - `orchestration-measurement.md ## 15` の更新条件の判定
    - 計測ストアの同期で落とした語彙（手元に同じ `(ts, plugin)` の生の行があれば、落ちたキーと置き換わる前の値まで出す。手元表示のみ）

    既定は読むだけで、`--record` を付けたときだけ前回の実行時点を `~/.claude/code-review/metrics-update-state.json` に書く。計測ストア（`REVIEW_METRICS_DIR`、既定 `~/.claude/review-metrics`）は任意で、無ければ手元の `events.jsonl` だけで回る。`metrics-update.sh retro` は同じ母集団を `review-retro.sh --logs` に渡す。`metrics-update.sh workdir` は本文ファイルと `--json` の出力を置く作業用 dir を毎回新しい名前の 0700 で作る（固定の名前だと、共有の `/tmp` で先に置かれた symlink の先へ書きうる）。状態ファイルの形が違えば書き換えずに exit 2 で止まり、`--state` で渡したパスは出力に出さない
  - **skill が決めるのは 3 つ**（コメントする issue・起票するか・ベースラインを取り直すか）。コメント先の候補は固定の 2 本で出す（open の `[code-review]` の issue と、前回の記録以降に close したもの）。候補は全件、本文とコメントを読んでから判定する。コメントと起票は、本文ファイルを書く呼び出しと投稿する呼び出しを分け、その間に承認を取る。本文には retro の「集計」行と「マシン / 版」行を付け、業務情報を置き換える（`skills/metrics-update/references/comment-template.md`）。effort が xhigh / max のときは、投稿の前に独立した opus agent 1 体が本文の数値と重複を照合する
  - 世代・再レビュー・delta の判定は `review-retro.sh` と同じ式で、retro の本文から関数を切り出して突き合わせるテストで縛る。retro の出力は変えていない
  - blocker: 既存の 5 skill はどれも「1 回のレビュー / 1 PR」を単位にしていて、この作業と重ならない。`review-retro.sh` は publish 直後に毎回出す 40 行・⚠️ のときだけ行動する、という出力の契約を持つので、比較表と状態の記録は別のスクリプトに分けた。fallback: skill が読み込まれない環境でも、`scripts/metrics-update.sh` を直接回せば集計は出る
- `orchestration-measurement.md ## 15` の先頭に、機械可読の印 `METRICS-BASELINE`（世代・取り直した日・xhigh の review の件数の条件）を置いた。`metrics-update.sh` がこれを読んで更新条件を判定する。世代の変化は、`taken`（表に入れた最後の回の翌日）以降で世代の分かる直近 4 回に印の世代が 1 回も無いかで見る（比べるために別のモデルで 1 回回しただけでは変わらず、マシンごとに世代が違う時期に判定が行き来しない）。xhigh の条件は 2026-10-25 の取り直しで消化済みなので、件数の条件は 0（無効）にし、次の取り直しは世代が変わったときにした。`## 18` の対応表と、語彙落ちの項にも metrics-update を書き足した

## [2.168.14] - 2026-11-21

### Fixed

- **`--focus` / `--exclude` の回は、explorer と specialist の上限にも規模キャップを掛けないようにした**（GitHub issue #509）。これまで `reviewer_plan.py` が規模キャップを外していたのは reviewer だけで、explorer と specialist の上限は規模キャップとの min を取っていた。triage-guide は「この回は規模キャップを掛けない」と reviewer に限らず書いていたので、small 帯の `--focus` の回は、文書では effort 上限まで起動できる explorer を plan が 0 体で返していた。2026-11-21 決定で文書に合わせ、effort 上限だけを掛ける
- **Round 2 を 1 段に圧縮する条件を 1 つにそろえた**（GitHub issue #515）。条件は「規模キャップを掛ける回（`--focus` / `--exclude` でなく、帯が `unknown` でない回）で、帯の reviewer の規模キャップが effort 上限を下回るとき」で、正本は triage-guide の `### 6.3`（2026-11-21 決定）。plan を呼ぶ回はこれが `cap_source=size` と同じになる。これまで orchestration-dynamic-rounds.md の `## 6` は `cap_source` の無い回を effort で分け、triage-guide の `### 6.3` と triage-dynamic-gates.md の `## 8` は帯で決めていたので、plan を呼ばないモード（review の default-mode 以外）の扱いが文書ごとに違った。`--since` で delta が空の回の決め方も、根拠として挙げていた triage-guide の `### 6.5` に書いた。review の Step 3・Step 5.5 と self-review の Step 2・Step 4.5 の要約も同じ条件に合わせた
- **triage-guide の `### 5.1` を `## 5.1` と書いていた参照 10 か所を、見出しどおりの `### 5.1` にそろえた**（GitHub issue #515）。同じ行の `## 5.2` の参照は、引いている実測値（報告 0 件率 42% → 91%）の出典である GitHub issue #191 に差し替えた
- triage-guide の explorer・specialist・reviewer の上限と Phase 0 の出力フォーマット、`### 6.5` の体数、self-review の Step 2 に、`--focus` / `--exclude` の回は規模キャップを掛けず effort 上限だけになることを書き足した（GitHub issue #509）。`### 5.1` の直列 wave の例は、Round 2 が 2 段になる large 帯に直した（medium 帯は 1 段圧縮になるので、上限 6 の例と合わなかった）。規模キャップと実効上限を定義する `## 6` 冒頭・`### 6.2`・`## 7` にも同じ例外を書いた。orchestration-dynamic-rounds.md と triage-dynamic-gates.md は `### 6.3` の条件を言い換えているので、`triage-guide.md#6.3` の SSoT pin を足した

## [2.168.13] - 2026-11-21

### Fixed

- **review / self-review の Round 2 の手順の正本（orchestration-dynamic-rounds.md `## 6` の手順 3）に、plan が `cap_source=size`（規模キャップが effort 上限を下回った）を出した回は effort に関わらず 1 段圧縮にする条件を書いた**（GitHub issue #508）。これまで手順 3 は effort だけで経路を分けていて、この条件は review の Step 3 と self-review の Step 2・Step 4.5 の側にしか無かった。self-review の `--since` で delta が空の回の決め方（step-4.5.md にしか無かった）も正本に移した。review の Step 5.5 にある `## 6` の要約にも、self-review の Step 4.5 と同じ例外を足した。この 2 つの要約に正本 `## 6` の SSoT pin を足し、正本が変わったら見直す経路を作った。あわせて、`## 6` の「共通ブロック（`agent_ctx_file`）のパスを渡す」の項に残っていた前の版の文（PR 番号や HEAD SHA を prompt 冒頭に明記して置換する指示）を消した。その文は同じ項の「プロンプトに再掲しない」と逆を向いていた。`## 7`・`## 9`・`## 10` の同じ項に残っていた「に従う」の断片も消した
- **triage-guide の節の参照を、見出しどおりの `### 6.1`〜`### 6.5` にそろえた**（GitHub issue #508）。見出しは `###` なのに、参照の側は `## 6.x` と `### 6.x` が混ざっていた

## [2.168.12] - 2026-11-21

### Changed

- `external-id-reminder.sh` と `publish-guard.sh` のコメントの、hooks.json の `if:` / matcher が「実行環境によって評価されない」という記述を直した（GitHub issue #485）。`if:` は `$()`・`$VAR` を含むコマンドなどで仕様として合う。matcher が評価されないことの実測は無かった。publish-guard の自己判定は、Stop と PreToolUse の両方から呼ばれるので経路を見分ける理由として書き直した。自己判定（二重ゲート）は残す。挙動は変えていない

## [2.168.11] - 2026-11-20

### Fixed

- **review / self-review の explorer（初回と Round 2 の追加分）と review-guide の explorer を `model: sonnet` に加えて `effort: medium` で、review-triage の反証 agent を `opus` に加えて `effort: high` で起動するようにした**（GitHub issue #483）。explorer の値は orchestration-guide.md `## 5` の層ごとの effort の表に行を足して正本にした。どれも agent frontmatter を持たず skill 本文から起動するので、spawn で指定しないと effort の書き場所が無い。Claude Code 2.1.317 から、main と別のモデルで動く sub は session の effort を継がず、そのモデルに保存された effort か既定値で動くため、main が Opus の日は explorer が `${CLAUDE_EFFORT}` と無関係の effort で走っていた。収集の層なので実行時 effort には連動させない

## [2.168.10] - 2026-11-20

### Fixed

- **triage-guide.md `## 3` の共通モジュールの規模下限が、ほかの explorer 起動条件の 1 つを「層跨ぎ値フロー」と書いていた**（GitHub issue #500）。同じ節の起動条件は「複数ファイル間でデータが流れる変更パターン」で、層をまたぐ値の流れは focus の割り当ての注記にすぎない。規模下限の側を「複数ファイル間の値の流れ」に揃えた
- **self-review の Step 4.5（Round 2）と Step 4.6（meta-reviewer）が、`--since` の回は帯を `delta_size_tier` で判定することを書いていなかった**（GitHub issue #500）。正本は triage-guide.md `### 6.5`。Step 4.5 は、規模キャップが effort 上限を下回る帯では effort に関わらず 1 段圧縮にすること（`### 6.3`）も書いていなかった。この判断は Step 2.2 の plan の `cap_source=size` が持つので、Step 4.5 では帯を判定し直さずにそれを参照する形で足した（`--since` の回は plan に `delta_size_tier` を渡すので、`cap_source` が delta の帯で決まる）
- **review の SKILL.md が、「規模キャップが先に効くと体数が変わらない」の正本を orchestration-guide.md `## 5` だけにしていた**（GitHub issue #500）。effort の役割の正本は `## 5` のままで、実効上限が effort 上限と規模キャップの小さい方になることの正本は triage-guide.md `## 7`。指し先を分け、`## 7` の pin を足した

## [2.168.9] - 2026-11-20

### Fixed

- **review と self-review を分けた Step ファイル 19 本と 2 つの SKILL.md のうち、pin の無かった正本の節を言い換えている箇所に SSoT pin を 52 本足した**（GitHub issue #492）。対象は orchestration-guide.md の `## 1`・`## 2`・`## 5`・`### 8a`・`### 8b` と、triage-guide.md の `## 2.5`・`## 3`・`## 4`・`## 5`・`### 6.1`・`### 6.2`・`### 6.3`・`### 6.5`。分ける前から pin が無かったので、正本を直しても言い換えた Step のファイルが確認の範囲に入っていなかった。節を指しているだけの箇所（`### 6.4` のフォールバック構成など）には置いていない
- **review の Step 3 と self-review の Step 2 に並べた explorer の起動条件を triage-guide.md `## 3` に合わせた**（GitHub issue #492）。4 つしか並べておらず、複数ファイル間の値の流れの条件と、共通モジュール変更の規模下限が抜けていた

## [2.168.8] - 2026-11-20

### Fixed

- **`measure-tokens.sh` のコメントと `orchestration-measurement.md` の `models` の説明が、`sub_distinct` で検出する回の例に CC 2.1.251 より前の `CLAUDE_CODE_SUBAGENT_MODEL` の挙動を挙げていた**（GitHub issue #481）。2.1.251 からこの環境変数は model を明示していない sub の既定を決めるだけで、code-review の起動はすべて model を明示しているので効かない。全 sub に一律にかかるのは 2.1.257 で入った `CLAUDE_CODE_SUBAGENT_MODEL_FORCE` を立てたときで、`_FORCE` だけなら sub はメインのモデルに揃い世代は崩れない。例を「`CLAUDE_CODE_SUBAGENT_MODEL` に別世代を指定して `_FORCE` と併せて立てた回」に直した。挙動は変わらない

## [2.168.7] - 2026-11-20

### Fixed

- **review と self-review を分けた Step ファイルのうち、正本の節を言い換えているのに pin を持たない 19 本に SSoT pin を足した**（GitHub issue #473）。分けたときに、pin を最もよく要約している Step のファイルにだけ移していたので、正本の `orchestration-guide.md` の `## 3.5`（大きい共有コンテキストはファイルで渡す）か `orchestration-measurement.md` の `## 16`（`review:completed` の payload 契約）が変わっても、この 19 本は打ち直しの対象に上がらなかった。足したのは review の `step-2`・`step-2.5`・`step-4`・`step-4.9`（`#3.5`）と `step-3`・`step-5.5`・`step-5.6`・`step-5.8`・`step-5.9`・`step-6`（`#16`）、self-review の `step-1`・`step-3.9`（`#3.5`）と `step-2`・`step-4.5`・`step-4.6`・`step-4.8`・`step-4.9`・`step-5`・`step-6`（`#16`）。動的ラウンドと Phase 0 の 10 本は出典に triage-dynamic-gates を挙げているが、`skip_reason` の語彙と扱い・`gate_schema`・`recall_skeptic.launch`・`explorer_waves` の意味という `## 16` の値を書いている。あわせて、review の `step-4.9` と self-review の `step-3.9` に `orchestration-guide.md#4`（AGENTS.md の階層選択）の pin を足した。分ける前から pin の無い節だが、本文がその節を要約している。節を指しているだけのファイルには置いていない。動的ラウンドを同じメッセージで発行する手順は、`orchestration-dynamic-rounds.md` と `triage-dynamic-gates.md` を正本とする別の規則なので、`## 0` の pin は置いていない

## [2.168.6] - 2026-11-19

### Fixed

- **review の Step 4 で explorer を置かない回の飛び先を Step 4.9 に直した**（GitHub issue #472）。分ける前の SKILL.md の「Step 5 へ」が残っており、そのとおりに進むと AGENTS.md の階層選択（Step 4.9）を飛ばし、ダイジェストの `## agents-md` のパス一覧が reviewer に渡らなかった
- **self-review の Step 1 が指す `triage-signals.sh` の出力セクションの正本の場所を `skills/review/references/step-2.md` に直した**（GitHub issue #472）。review の SKILL.md の `### 2` は分けた後に見出しと Read の案内だけになっている

## [2.168.5] - 2026-11-19

### Changed

- **orchestration-measurement.md の `## 18`（計測ストアは語彙に無い値を落とす）に、metrics-vocab 検査のことを書き足した**（GitHub issue #474）。`validate_plugin_quality.py` の検査が `## 16` の表のキー・観点名・`invocation.parent` の名前を計測ストアの語彙と照らして warning を出すこと、フェーズ名・列挙値と表に載せていないキーは照らさないこと、計測ストアの clone が無い環境（CI）では走らないことを書いた

## [2.168.4] - 2026-11-19

### Changed

- **review の SKILL.md の本文を Step ごとに `skills/review/references/step-<番号>.md` へ分けた**（GitHub issue #447）。SKILL.md（84 KB → 約 9 KB）は Read 1 回で読み切れる大きさになり、全 Step に効く節（前提・パイプライン設計・実行手順の冒頭）と、Step の見出し・「入ったら最初に Read する」の 1 行だけを残した。各 Step ファイルは末尾の「次は」で次の Step を指し、上限と鎖は `validate_plugin_quality.py` の検査（split-skill）が守る。Step 5.5 の後は実行の順（5.8 → 5.6 + 5.9 → 5.7）に見出しを並べた。手順の中身は変えていない
- **command の Read の案内を新しい構成に合わせた**（`offset` / `limit` で分けて読む指示をやめ、Step ごとにファイルを読む形にした）
- **review の Step 7 のテンプレートの所在を書いた箇所を Step ファイルへ向け直した**（scoring-guide.md・`publish-review-event.sh` の WARN・`review-retro.sh` の `report-template` のヒント・`scripts/lib/report_template.py` と同梱スクリプトのコメント）。`review-retro.sh` のヒントは、SKILL.md を Bash で読んで切り詰める失敗の案内をやめ、Step 7 の見出しで step-7.md を Read したかを見る形にした
- **review の本文が SKILL.md にある前提で書いていた共通の references・hook のコメントを Step ファイルの構成に合わせた**（orchestration-guide.md・orchestration-dynamic-rounds.md・orchestration-measurement.md・closing-flow-guide.md・`hooks/scripts/publish-guard.sh`）。meta-reviewer（5.6）は起動を決めたら 5.9 へ進み、反証と同じメッセージで発行すると明記した（5.6 を読んだ時点では 5.9 の本文をまだ読んでいないため。self-review の 4.6 と同じ）

## [2.168.3] - 2026-11-09

### Changed

- **self-review の SKILL.md の本文を Step ごとに `skills/self-review/references/step-<番号>.md` へ分けた**（GitHub issue #426）。SKILL.md（103 KB → 約 12 KB）は Read 1 回で読み切れる大きさになり、全 Step に効く節（review との違い・前提など）と、Step の見出し・「入ったら最初に Read する」の 1 行だけを残した。各 Step ファイルは末尾の「次は」で次の Step を指し、上限と鎖は `validate_plugin_quality.py` の検査（split-skill）が守る。Step 4.5 の後は実行の順（4.8 → 4.6 + 4.9 → 4.7）に見出しを並べた。手順の中身は変えていない
- **Step をまたぐ参照を分けた後の構成に合わせた**: 「self-review SKILL.md の節」と書いていた参照（orchestration-optional-flows.md・triage-guide.md・`scripts/lib/reviewer_plan.py`）を Step ファイルへ向け直し、「本ファイル」「上の」と書いていた相対参照を Step 名で書いた。meta-reviewer（4.6）は起動を決めたら 4.9 へ進み、反証と同じメッセージで発行すると明記した（4.6 を読んだ時点では 4.9 の本文をまだ読んでいないため）。`review-retro.sh` の `report-template` のヒントと `publish-review-event.sh` の同じ WARN は review と self-review で書き分けた。共通の references（md-polish-guide・prior-fixes-guide・orchestration-dynamic-rounds・scoring-guide・orchestration-measurement・triage-dynamic-gates・orchestration-guide）が self-review の本文の所在や meta の発行位置を書いた箇所も、Step ファイルの構成に合わせた
- **command の Read の案内を新しい構成に合わせた**（`offset` / `limit` で分けて読む指示をやめ、Step ごとにファイルを読む形にした）

## [2.168.2] - 2026-11-08

### Fixed

- **check-deps.sh の他プラグインの有効判定を、同梱の `scripts/plugin-enabled.sh` に寄せた**（GitHub issue #423）。以前は user の settings でキーの有無だけを見ており、`false` で無効化したものを導入済みと誤り、project / local の settings だけで有効化したものを未導入と鳴らしていた。WARN は「未導入か無効です」になる
- **closing-flow-guide.md の writing-polish の判定も同じスクリプトに寄せた**。出力が空（スクリプトを起動できなかった）なら実パスに直して再実行し、無効と同じに扱わない

## [2.168.1] - 2026-11-08

### Fixed

- **review-ledger の打ち切りのテストが、高負荷時に 60 秒の上限を超えて pre-commit を止めていた**（GitHub issue #409）。上限（`MAX_STEPS = 20000`）を超える step を 1 件ずつ流していたため、時間がかかった。
  - 環境変数 `CLAUDE_REVIEW_LEDGER_MAX_STEPS` で上限を下げられるようにし、テストは上限 5 で打ち切りを確かめる。値が正の整数でないとき・`MAX_STEPS` 以上のときは効かない。
  - 「`MAX_STEPS` 件の記録が `fs.write` の上限（4 MiB）に収まる」は、engine を通さずに記録の JSON の長さを測る別のテストで確かめる。
  - 上限ちょうどで `truncated` を立てないこと・不正な値では上限が変わらないこと・上げる向きには効かないことのテストを足した。上げる向きは、値から上限を決める関数（`limitFrom`）を engine を通さずに見る。


## [2.168.0] - 2026-11-08

### Added

- **plan を呼ぶはずの回に plan ファイルが無ければ、`measurement_gaps` に `plan` を立てる**（GitHub issue #387）。今までは plan（`plan-reviewers.sh plan`）を呼ばずに reviewer の構成を自分で数えた回が、計測から見えなかった。publish は止めない。
  - plan ファイルは triage-signals.sh が毎回の冒頭で消すので、publish の時点で無ければその回は plan を呼んでいない。
  - 呼ぶはずの回: self-review は delta が空でない回（`scope_mode=full`、または delta で `delta_files` が 1 以上）。review は `review_mode` が `default` の回。
  - 判定できない回は立てない: size ファイルに `scope_mode=` が無い回と、delta の回に `delta_files=` が無い回。review で `review_mode` が無い回は、代わりに `payload:review_mode` を立てる（SKILL と publish は同じ版から読まれるので、欠けるのは書き忘れの回）。
  - 判定の結果を payload の `plan_expected`（true / false / 判定できない回は null）に載せる。publish が注入し、SKILL から渡さない。
  - review-retro.sh は `plan` の欠測率を `plan_expected` が true の回だけを分母に出し、打点ではなく plan を飛ばした手順を是正先に出す。
  - `payload:review_mode` の欠測率は、review の回のうち `plan_expected` を持つ回（#387 以降の版）だけを分母に出す（self-review の回・#387 より前の回で薄めない）。
- **review の payload に `review_mode` を足した**（Stage 0 で確定したモード。`default` / `emergency` / `doc-review` / `dba` / `supply-chain` / `skip`）。モードは LLM が決めるので SKILL が書く。語彙外の値は publish が `FATAL` で止める。self-review の payload に書いても捨てる。
- **triage-signals.sh が size ファイルに `delta_files=` を書く**（delta の回だけ）。self-review が plan を省く条件は `delta_files=0` だが、この値は stdout にしか出ておらず publish が読めなかった。`delta_lines` では代わりにならない（mode の変更のように行数 0 のファイルだけの delta も空ではない）。stdout の `## delta` 節も同じ値を出す（2 つの式で数えていたのを 1 つにした）。


## [2.167.1] - 2026-11-08

### Changed

- **非 default-mode の回の「plan も check も呼ばない」に、仕様ソースのための呼び出しは別だと書き足した**（GitHub issue #389）。2.166.2 で orchestration-guide `### 8a` と review SKILL.md に入った「非 default-mode の回」の節が、2.167.0 の「spec-compliance を起動するモードは仕様ソースを得るために plan を呼び、`spec_source` の行だけを使う」と食い違って読めた。構成を決めるための呼び出しだけを止める書き方にした

## [2.167.0] - 2026-11-07

### Added

- **PR に紐づく GitHub Issue の本文が言及する仕様書を、spec-compliance の照合元に載せるようにした**（GitHub issue #391）。`plan-reviewers.sh plan` に `--pr-issue-body <file>`（何度でも）を足した。plan は本文が言及する repo の仕様書を `spec_source	repo-spec-ref` として出す。パスの解決は PR 本文と同じ `doc_locate` の検査を通るので、repo の外や実在しないパスは載らない。review は `closingIssuesReferences` の先頭 3 件の title と本文を `mktemp` のファイルに保存し、`--spec-source pr-issue:#N` と一緒に渡す（spec-compliance に同梱し終えたら消す）。これまでは spec-compliance の reviewer が Issue の本文から自分で仕様書を拾っていたので、拾い損ねても照合元の欠けが計測に残らなかった

### Changed

- **Issue ファイルの探索を plan に一本化した**（GitHub issue #389）。review の Issue ファイル必読フロー（`orchestration-optional-flows.md` の `## 2`）は bash で探すのをやめ、plan の `spec_source	issue-file` の行を使う。探し方はファイル名の完全一致（`.claude/{indie,linear}/<slug>/issues/<ID>.md`）にそろえた。これまでの「本文に ID を含む md を grep で拾う」探し方は、knowledge・follow-up まで当たっていた。PR の base ブランチ名の ID は、`## issue-ids` から `--issue-id` で渡す形のまま拾い続ける。default-mode 以外のモードも、spec-compliance を起動するなら仕様ソースの引数で plan を呼んで `spec_source` の行だけを使う（構成の行は読まず、check も呼ばない）
- **Issue ID の正規表現を `reviewer_plan.py` の `ISSUE_ID_RE` に寄せた**（GitHub issue #389）。`triage-signals.sh` の `## issue-ids` は同じパターンを書いたまま、回帰テストで縛った（パターンの文字列が同じこと、同じ入力で `grep -oE` と python が同じ ID の集合を返すこと）

### Fixed

- **`--focus` に語彙外の値だけを渡すと、規模で絞った全体レビューになっていた**（GitHub issue #388）。例えば `--focus migration-safety` は `scope=full` / `cap_source=size` になり、bug-detection と claude-md-compliance が起動していた。語彙内の観点が 1 つも残らないときも `scope=focus` のまま reviewer の行を出さないようにした（前回の対象の行は残る）。レポートには「⚠️ 欠損観点」の `語彙外の focus` だけが出る。`md-polish` / `design-review` だけを渡した回は、これまでどおり引数なしと同じに扱う

## [2.166.2] - 2026-11-07

### Changed

- **orchestration-guide の `### 8a`（起動前検算）を「対象」「手順」「非 default-mode の回」の 3 区分に並べ直した**（GitHub issue #390）。見出しの「常時実行」と、最後の項に置いていた default-mode 以外の条件が食い違っていた。spec-compliance を `--activated` に足さない・mode の回は対象外・self-review の `--focus` / `--exclude` の範囲、の 3 つを同じ「除外」の語で書いていたのを、意味ごとに別の語にした。default-mode 以外では plan も check も呼ばないことを 8a にも書いた（これまでは review SKILL の Step 3.2 にしか無かった）。review SKILL の Step 3.3・self-review SKILL の Step 2.3・triage-guide の emergency の行も同じ語に揃えた。挙動は変えていない

## [2.166.1] - 2026-11-07

### Changed

- **`plan-reviewers.sh` と `lib/reviewer_plan.py` の生存した変異を解消した**（GitHub issue #380）。挙動は変えていない。テストが検証していなかった挙動にテストを足した: 束ねを割ったときの 1 観点の行の kind、相乗り先の選び方（距離が同じなら先の行）、focus / exclude と最小保証、`redundant_pairs`、plan の値の書き方、確定テーブルの束ね直し（xhigh / max でも止める）、frontmatter の読み方、detached HEAD とタブを含むパス、lib を直接呼んだときの引数の誤り、unknown の帯の WARN。等価変異の 8 行には理由つきで `# mutation-ok:` を付けた（印は行の変異をすべて外すので、理由文の頭でどの変異が等価かを名指しした）

## [2.166.0] - 2026-11-06

### Added

- **spec-compliance の照合元に repo 内の仕様書を足した**（GitHub issue #352）。これまでの照合元は session-context・Issue ファイル・knowledge・`--spec` だけで、`docs/` などに置いた仕様書は、diff がその仕様書自体を書き換えていても入らなかった。`plan-reviewers.sh plan` が、triage-signals.sh の書いた diff と PR コンテキスト（`--pr` の回だけ。PR 本文の節）から仕様書を探し、`spec_source` に `repo-spec-touched`（diff が触った）/ `repo-spec-ref`（session-context・Issue ファイル・PR 本文が言及した）として出す。仕様書の判定は `scripts/lib/doc_locate.py`（正本 `.claude-plugin/lib/doc_locate.py` の byte 一致の複製）で、パスの要素に `docs` / `spec` / `adr` / `designs` / `features` などを持つ md 類と `*.feature` を仕様書とみなす（CHANGELOG・README・規約は含めない）。**diff が仕様書を触っただけで、他の仕様ソースが無くても spec-compliance を単独で起動する**（2026-11-06 決定）。仕様書を持たない repo では何も変わらない
- **spec-compliance の検出対象に文書整合を足した**（GitHub issue #352）。決定（Issue・PR 本文・session-context）が仕様書に反映されていない、変更した行と同じ節に古い説明が残っている、文書と実装が食い違う、の 3 つ。仕様書の行の引用を必須にし、旧の振る舞いを出典付きで書いた節は書き換えず新しい節に足す提案にする。規則は `.claude-plugin/lib/doc-sync-rule.md` の DOC-SYNC 区間が正本で、issue-workflow の doc-sync と同じ文を使う。同じ節の中の矛盾はこの観点、節をまたぐ矛盾は doc-substance、と境界を書いた
- 既知の限界: review の doc-review-mode など default-mode 以外は plan を呼ばないので、仕様書との照合は起きない。PR に紐づく GitHub Issue の本文が言及した仕様書は plan が数えない（spec-compliance が Issue を読んだときに自分で足す）。repo の外を指す symlink と、repo の中の非文書（`.git` など）を指す symlink は仕様書として渡さない。effort high 以下の small（reviewer 3 体）では、仕様書に触れた回に spec-compliance が単独の枠を取り、security が束ねる側に回る

## [2.165.4] - 2026-11-06

### Added

- **reviewer の claim grounding に「否定形の主張は不在を確かめた行を引く」を足した**（GitHub issue #368）。「できない」「ない」「選べない」「到達しない」の根拠には、選択肢・分岐を組み立てる関数や呼び出し元を列挙した行の `file:line` を必須にする。示せなければ confidence を下げ、読んだ範囲に限って書く。レビューで「必須の欄に選べる列がない」と選択肢を組み立てる関数を読まずに指摘し（実際は選べた）、著者がその表現どおりにテストケースを作った実例があった

## [2.165.3] - 2026-11-05

### Fixed

- **reviewer の構成を `scripts/plan-reviewers.sh` で決め、起動前の検算で機械的に止めるようにした**（GitHub issue #351）。
  これまでは triage-guide の表をオーケストレーターが読んで数えており、effort high の上限 6 を 5 と数えた回・仕様ソースが
  あるのに spec-compliance より security を先に取った回があった。large の帯なのにレポートに「規模の上限で未起動」と書き、
  起動前の検算（orchestration-guide `### 8a`）も同じ LLM が回すので止まらなかった
  - `plan`: effort・帯・Stage 1 で起動条件を満たした観点から、実効上限・単独 / 束ねの reviewer の行・落とした観点とその理由
    （`size-cap` / `effort-cap` / `overflow`）を出す。理由は、規模キャップを外して割り当て直すと入るかで分けるので、large で
    `size-cap` は出ない。仕様ソース（session-context の branch 一致・ブランチ名か session-context の `issue_id` の Issue ID に対応する Issue ファイル（worktree なら
    メインのチェックアウト側も）・`--spec` の実在）は plan が自分で探す。spec-compliance は `--activated` で受けない（仕様ソース
    だけで決める）。PR に紐づく Issue と knowledge は `--spec-source` で渡す
  - `check`: 確定したテーブルを保存した plan と突き合わせ、上限超過・最小保証の欠落・仕様ソースがあるのに spec-compliance の
    単独の行が無い・単独維持の観点の束ね・束ねすぎ・high 以下の冗長ペア・plan に無い観点・落とした理由の食い違いを exit 1 で止める。
    plan が落とした観点を prior の行や相乗りで起こした回と、行の観点の組が plan と違う回（束ね直して体数を変えた）も止める
  - `--since` の回は前回の対象を規模キャップの外の専任にする（単独維持の観点も、low / medium の layer-responsibility も含む。
    相乗りにするのは effort 上限を超える分だけ）。plan の候補がすべて外れて reviewer の行が 0 の回は、空のテーブルで check が ok を返す。
    delta が空の回は plan / check を使わず、triage-guide `### 6.5` のとおり前回の対象の reviewer だけで確かめる
  - self-review Step 2.2 / review Step 3.2（default-mode のみ）は数値の複製をやめて plan を呼び、8a の後に check を通す。
    レポートの「実効上限」「仕様整合」「⚠️ 欠損観点」の未起動の理由は plan の行から写す
  - 定数（`## 7` の effort 表・`## 6.2` の規模キャップ・単独維持の順と観点・設計バンドル）は `lib/reviewer_plan.py` に複製し、
    テストが triage-guide の表と突き合わせる。一時ファイル `review_path plan` は triage-signals.sh が配る前に消し、publish が掃除する

## [2.165.2] - 2026-11-05

### Fixed

- **bug-detection の点検項目に「例外・早い return の後ろの後片付け」を足した**（GitHub issue #353）。catch で投げ直す経路・
  早い return・`await` の reject がある関数で、その後ろに置いた後片付け（閉じる・解放・状態を戻す）が `finally` に入って
  いるかを見る。フレームワークの制御フローを投げ直す helper（Next の `unstable_rethrow` / `redirect` / `notFound` など）を
  呼ぶ catch の後ろは特に疑い、同じ形が既存コードにあっても既存の作法として免除しない（既存側は「同じ形の既存箇所」として
  1 行で添える。「pre-existing」の語は diff 側の指摘を 1 段下げる申告と取り違えるので使わない）。後片付けする状態を作る前の
  脱出口と、後片付けを飛ばすのが意図と読める経路（判定は脱出口ごと。画面が移る投げ直しには及ばない）、`defer` / `with` /
  `using` など `finally` と同等の仕組みで保証された後片付けは対象外にする。severity は、データの不整合・サービス全体の停止を
  BLOCKER、一部の後続の処理を止める漏れ（ロックの保持・接続プールの枯渇）を CRITICAL に置く。脱出口だけを足した diff では、
  指摘を足した脱出口の行に置く。これまでは redirect で reject された経路で `finally` の外の `closeDialog()` が呼ばれず、遷移先に
  ダイアログが残る形を self-review（effort high・bug-detection 起動済み）が指摘しなかった

## [2.165.1] - 2026-11-03

### Changed

- `scripts/measure-tokens.sh` の挙動は変えていない。変異テストで等価と判った 1 行に、等価の理由を `# mutation-ok:` で添えた（GitHub issue #354。残りの生存はテストを足して解消した）

## [2.165.0] - 2026-11-02

### Changed

- **重複レビューの確認を、直近かどうかではなく中身が変わったかで出すようにした**。`detect-recent-review.sh` に
  `--skill <呼び出し元の plugin>` を足し、同じ skill の記録が「ファイル集合のみ」で一致した行を出さない。同じ skill は
  diff を同じ作り方で作るので、digest が違えば中身が変わっている。self-review は `--skill code-review:self-review`、
  review は `--skill code-review:review` で呼ぶ。これまでは読み合わせ・修正の後に self-review を回し直すたびに
  「同じファイルを触った変更が直近にレビュー済み」の確認が出ていた。同じ diff の回し直し（完全一致）と、別の skill
  の記録（self-review の後の PR レビュー）は今までどおり聞く。review-guide は self-review 後の変更の有無を「ファイル集合のみ」の行で
  読むので `--skill` を渡さない。commit や `git add` で連結の並びだけが変わった回も聞かずに進む（もう 1 回レビュー
  するだけで、見落としにはならない）

## [2.164.4] - 2026-11-01

### Fixed

- **`measure-tokens.sh` が CC 2.1.302 以降の回で、捨てられた agent も完了に数えていたのを直した**（GitHub issue #348）。
  2.1.302 から Agent の tool_result は起動の受付しか返さないので、`agents_abandoned` が常に 0 になり、`waves_effective`
  も再試行の wave を除けず、`agents-mismatch` の突合も再試行で立たなかった。受付を返した体は完了通知
  （`<task-notification>` の `<status>`）に `completed` があるかで判定し、通知が無い体と `failed` / `killed` /
  `stopped` だけの体を `agents_abandoned` に数える。通知は main の `user` 行・`attachment`（`queued_command`）・
  `queue-operation` 行から拾う（孫 agent の通知は `queue-operation` にしか無い）。同期起動の旧い回は従来どおり
  tool_result で判定する。通知を 1 件も引けない回は分解ごと出さない。`dispatch.schema` を 5 に上げた（判定方法を
  別キーで残すと、計測ストアの語彙に無いキーとして同期で落ちるため）。m1 の実 transcript で、利用者が 14 体を
  止めた回が `completed 56 / abandoned 0` から `42 / 14` になり、`waves_effective` が 11 から 10 になった。孫のいる
  回と同期起動の回は修正前と同じ値

## [2.164.3] - 2026-10-31

### Fixed

- **`measure-tokens.sh` が transcript の `api-request-blob` 行を会話として読んでいたのを直した**（GitHub issue #346）。
  2.1.302 から入ったこの行は API リクエストの会話の写しで、過去の tool_use / tool_result を含むのに timestamp も
  message.id も持たない。読むと Agent の発行元が後から上書きされて消え、`dispatch` が欠測していた（m2 で 30 回中 7 回）。
  main は assistant / user / attachment の行だけを読み、Agent の発行元は最初に見た値を残す。あわせて、人間向けの
  取り込み内訳が blob の写しの分だけ二重に数えられていたのも直る（実測の 1 回で Read が 27 → 19 件、Agent 経由の
  占有が 2.3% → 1.4%。ただしこの「Agent 経由」は起動の受付だけの値で、非同期起動で届く agent の結果は数えていない —
  orchestration-measurement.md `## 16` の「分母の使い分け」）。m1 で欠測していた 6 回は、修正後にすべて
  `layered` / `batched` と判定できた
- **publish-guard の Stop 経路が agent の結果待ちのたびに鳴り、publish 漏れの検知を使い切っていたのを直した**
  （GitHub issue #347）。2.1.302 から結果を待つ間にターンが終わるので、Stop 経路が最初の待ちで鳴って PreToolUse 経路
  と共有の `nag` を書き、t2 の後に publish を飛ばす脱落（#232）を拾えなくなっていた。fleet の最中（`t1` あり・
  `t2` なし）は鳴らさず `nag` も書かない。fleet の途中で放棄された回は Stop では拾えなくなる

### Changed

- **「Agent call に `run_in_background: false` を明示する」規約を「wave の全 agent の結果が届くまで次のフェーズへ進まない」に
  置き換えた**（GitHub issue #347）。CC 2.1.302 から、メイン会話の Agent は terminal・デスクトップアプリ・VS Code のどれでも
  常に background で走り、`false` を指定しても変わらない（m1 で 2.1.304〜2.1.309 の 151 回すべてが非同期起動）。
  m1 の 10-21 以降のレビュー 37 回で、publish の前に結果が届いていない体がいた回は無かった。正本は
  orchestration-guide.md `## 0`、根拠は design-notes/orchestration-rationale.md。あわせて、一括発行の WARN と
  retro の文言から「一括発行すれば fleet は wave 内最長の 1 体で済む」を外した（非同期起動では別メッセージでも
  並行して走るので、`## 0` の根拠を main の往復と計測に置き換えた）。計測契約に、`agents_completed` /
  `agents_abandoned` が 2.1.302 以降は捨てられた試行を判定できないことを書いた
- **review-progress mod の「run_in_background で起動した」警告（トーストと帯）を外した**（GitHub issue #347）。
  2.1.302 からはほぼ毎回鳴っていた（10-21 以降 m1 34 / 34 回・m2 29 / 31 回）。`tokens_live.background_spawns` は残す

## [2.164.2] - 2026-10-29

### Changed

- **review-guide の読み合わせの締め（Step 7）で、精読の外の点を直してから並べ、残りは対応可否を選択肢で聞く**。これまでは精読の外で気になる点を一覧にして 1 問ずつ文章で聞いていたため、直し方が 1 つに決まる点まで利用者が「直して」と返す手間があった。Step 6 の「直してから解説する」と同じ線（直し方が 1 つに決まり、この diff の範囲で閉じる）に当たる点は聞く前に直し、一覧の行に「直した」と変更前後の要旨を添える（入れた修正には `（締め）` として数える）。残りは「対応を聞く」の行にし、`AskUserQuestion` で 1 問ずつ `直す` / `別チケット候補にする` / `このまま` から選んでもらう。直す条件は Step 6 の「直してから解説する」と同じで、`--walkthrough` / `--hide-guide` か利用者が直すよう言った回に限る。`FIX_OK=0`（PR モードで手元が PR head と違う回）の点には `直す` を出さない。選択肢はツールの上限の 4 個までにし、収まらない直し方の案は description に並べる。無操作の自動続行の回答では直さない。聞かずに終えたか答えが返らなかった点は、締めの「残った確認」に `精読の外` の行で残す。締めの行を読む呼び出し元の一覧に dev-workflow の git-commit-helper（1.5）を足し、回し直すかの判断の条件 2 に締めで入れた修正を含めた。allowed-tools に `AskUserQuestion` を足した（command と skill の両方）

## [2.164.1] - 2026-10-28

### Fixed

- **triage-dynamic-gates.md `## 9` の動作 3 を実装に合わせた**。「`pre-existing` / `intended` の鮮度は LLM 前に `git show` / `git blame` で機械判定」と書いていたが、そのような前段の判定は無く、反証エージェント自身が git を実行して確かめている（orchestration-dynamic-rounds.md が実行を許可し、`prompts/adversarial-verify.md` が手順を持つ）。反証レイヤーの設計書（`.claude/designs/20260623-review-adversarial-verify-layer.md`）の読み直しで見つけた。挙動は変わらない

## [2.164.0] - 2026-10-28

### Added

- **review / self-review: diff に含まれる決定系 doc（RFC / ADR / design doc）の決定の質を、design-doc の design-review（`--path <file> --embed`）に見させ、「🧭 決定の品質」の節としてレポートの後ろに出す**（GitHub issue #334）。
  doc-substance は文書の整合性と成立性を見るが、「この決定は最善か」（代替案との比較・目的と手段の対応・既存コードとの整合・範囲の線引き）を問わず、RFC の PR で指摘が整合性の MINOR に寄っていた。
  視点別の reviewer と反証は design-review のものをそのまま使い、code-review には写さない。呼ぶのは publish の後（design-review が起動する agent を計測の窓に入れないため）で、スコアリング・反証・Step 7 の修正方針の確認には入れない。
  起動するのは、追加した語を持つ行が 10 以上の決定系 doc があり、design-doc が有効なとき（上位 2 件まで）。`--embed`・`--focus`・`--exclude design-review`・`--emergency`・effort `low` では起動しない。起動条件・呼び出し・節の書式の正本は `references/design-review-guide.md`
- **triage-signals.sh: `## decision-docs` を出す**。決定系 doc（パスが `adr(s)/` `rfc(s)/` `decision(s)/`（単数・複数とも）・`.claude/designs/` か、frontmatter が `type: rfc | adr`）ごとの追加した語を持つ行の数（10 件まで）と、`decision_docs_total=`（総数）・`design_doc=`（design-doc が有効か）。パスは `+++ b/` の行から取り（空白を含むパスも割れない）、CRLF の frontmatter も読む
- **`_requirements` と check-deps.sh に design-doc（任意・dormant）を足した**
- **doc-substance: B 軸に「決定の質」を足した**。design-doc が無効で design-review に渡せない回に、決定系 doc の決定の質をここで見る（design-review に渡す doc では見ない）

### Changed

- **doc-substance の高価値 doc に、`.claude/adr/` の外の決定系 doc を足した**（`## decision-docs` と同じ判定。frontmatter の type だけで決まる doc も含み、`src/decisions/` のようなコードのディレクトリは含まない）
- **プラグインが有効かの判定を、正本の `plugin-enabled.sh` の複製（`scripts/plugin-enabled.sh`）に寄せた**。md-prose-lines.sh の writing-polish の判定も同じ複製を使う（判定の結果は変わらない。設定の優先順位はどちらも local > project > user）
- **triage-guide の「design-review への soft 委譲」を書き直した**。design-review の minimal / risk チェックリストを doc-substance に内挿すると書いていたが、どこにも実装されていなかった。上の委譲に置き換えた

## [2.163.0] - 2026-10-27

### Added

- **review-guide: `--hide-guide` を足した。ガイドと精読の解説を表示せずに、読み合わせ（`--walkthrough`）と同じ工程を踏み、締めだけを出す**。
  精読の選抜・4 項目の執筆・読み順の記録・精読ごとの読解とレビュー観点への答え・その場での修正・締めの判定は 1 つも省かず、省くのは表示とターンの区切りだけ。
  全精読を 1 ターンで通し、途中で聞くはずだった問いは持ち越した確認に積んで締めで 1 問ずつ聞く。解説で渡すはずだった精読ごとの確かめ方・入れた修正の詳細（テスト・確かめ方・副作用）は、締めの前置き（「精読ごとの結果（ガイド非表示）」）にまとめて出す。
  締めの `次の一手:` を決める「回し直すかの判断」の条件 2（解説で確かめた）は、前置きに変更前後を出した変更を同じに扱う（表示するかで 2 回目の self-review の有無を変えない）。精読の上限を寄せた・`FIX_OK=0` の理由・`/guide-diff` の案内と、PR モードの「人間の判断が効く箇所」は開始行に添えて出す。
  feature-dev の Phase 7 と issue-workflow の軽量フローが読み合わせを必須にし、ガイドを表示しない回に使う

## [2.162.2] - 2026-10-26

### Changed

- **retro の真の空振りの ⚠️ を、打ち手（#297 の MINOR 既定）を入れた 2.158.0 以上の回だけで判定するようにした**（GitHub issue #324）。
  累計には打ち手より前の回が残り続け、直った後も率が 20% を切るまで鳴り続けていた（計測ストア 2 本の実測: 2.158.0 以降の主層 1/18 = 6%
  に対し、累計 22/99 = 22%）。信号と版の対応は `review-retro.sh` の `REMEDIED_SINCE` に置き、版の無い回は打ち手より前に置く
  （`--min-plugin-version` と同じ）。表は累計のまま残し、その版以降で下限に届かない間は判定の保留に出す。累計なら鳴るが打ち手以後では
  鳴らない信号は「⚠️ から外した」の行に「打ち手済み N 件」として数え、`--json` の `signals_excluded.remedied` に出す

## [2.162.1] - 2026-10-25

### Changed

- **区間・wave 単価のベースラインの xhigh 列を取り直した**（`orchestration-measurement.md ## 15`）。xhigh の review が 5 件たまり、
  表の更新の条件を満たした。2.158.0 以降の xhigh 15 件（self-review 10・review 5）は、explorer 8 分・最大の wave 間隔
  中央値 20.6 分（5.1〜53.4）・fleet 中央値 25 分（90% 点 117）で、旧値（6 分・10.5 分・21 分）から倍前後に伸びていた。
  Phase 0 の目安（`triage-guide.md`）と、反証の wave の費用を引く `triage-dynamic-gates.md` の 1 か所を合わせた。
  medium・high は動いていないので据え置いた。伸びの原因は未確定で、表の注記とトークンの基準値に前後の値を残した

## [2.162.0] - 2026-10-24

### Added

- **self-review に `--since=<tree>` / `--prior-findings=<path>` を足した**（GitHub issue #313）。
  起点の tree の後に変えた分（delta）を主な対象にし、前回の対象を範囲を絞っても確認対象に戻す。
  feature-dev の G-V ループの再レビューと Phase 6.9 が渡す。delta は `triage-signals.sh --since-tree` が作り、対象は diff 全体に入るファイルと、
  起点の tree から変わったファイル（base の状態へ戻したファイルを含む。いま未追跡のものは除く）。rename は両側に分けて照合し、
  git はすべて repo のルートで回す（サブディレクトリから起動しても delta が空にならない）。Step 1 は条件付きの引数を 1 語ずつ書く
  （Bash tool の zsh は展開を語に分けない）。値はシングルクォートで埋める（値の検査より先にシェルが展開しない）。ダイジェストの末尾に `## delta`
  （`scope_mode=` / `delta_file=` / delta の規模と、delta だけで数えた `###` の 4 節）を出す。
  起点が tree の ID でない・引けない・`--staged` / `--pr` と一緒・`--prior-findings` を読めない回は、理由（`fallback=`）を残して diff 全体で続ける
- **`--since` の回の観点・体数**（triage-guide.md `### 6.5`）。観点は前回の対象の観点・delta に立つ観点・最小保証の 2 体で、
  前回の対象の観点は規模キャップの外で専任の reviewer を起動する（effort 上限の内側。キーが specialist ならその specialist を、
  `recall-skeptic` / `meta` / 語彙外なら reviewer-bugs を充てる）。残りの観点と explorer は delta の帯の規模キャップを掛ける。
  反証は `scope` でスキップせず、通常のゲートを範囲で絞らず全指摘に当てる。skeptic は delta が high-risk surface に当たる回だけ delta を冷や読みする。
  レポート冒頭に `**範囲**:` の行を出す
- **`prior-fixes.sh match --extra <path>`**（`--prior-findings` の分を記録分と合わせて出す。記録分と同じ `file:line:focus` の分は捨てる。
  diff では絞らない（base の状態へ戻したファイルの対象も出す）。上限 50 件を超えたら古い側から捨てて WARN を出す。detached HEAD でも出す）と、
  使えるファイルかだけを見る `prior_fixes.py check`。`match` の想定外の引数（`--extra=<path>` など）は黙って捨てずに exit 2 で止める
- **payload に `review_scope` を足した**。publish が size ファイルの `scope_mode=` から作る（mode はファイルの有無ではなく中身で持つ。呼び出し側が書いた値は捨てる）
- **retro**: delta に絞った回（再レビューでない回）を `（delta）` の層で主層から外し、`size_tier` で層別する表（fleet・体数・相関・1 体あたり cache_read・往復）からも外す。
  再レビューと delta の回は反証などの発火率・価値率の分母に入れない。トークンの節に「再レビューの費用」の表（初回 / 再レビュー・全体 / 再レビュー・delta / delta）を足した

### Changed

- **`prior_fixes:` を共通ブロックに入れず、reviewer と specialist のプロンプトにだけインラインで渡すようにした**（#298 の経路も同じ）。Round 2 で再起動する reviewer にも同じく渡す

### Fixed

- `prior_fixes:` が共通ブロック経由で skeptic にも届き、「findings を渡さない」独立性が崩れていた（上の Changed で塞いだ）
- `prior-fixes.sh` は `git rev-parse` に失敗した回（コミットの無いブランチなど）を detached HEAD と同じに扱う（空のブランチ名で記録すると、照合で読まれない記録が残っていた）
- triage-signals.sh は size ファイルと delta の patch を diff の取得より前に消すようにした（途中で止まった回に前の回の `doc_only=` などが残っていた）
- `prior_fixes.py` は制御文字を含むパスと repo の外を指す相対パスを捨てる（`## prior-fixes` は 1 件 1 行で出すので、改行で偽の節を作れた）
- `detect-recent-review.sh` は delta に絞った回に `範囲=delta` を添える（digest は diff 全体の値なので、少ない件数を diff 全体の結果と読ませていた）

## [2.161.3] - 2026-10-23

### Changed

- **review-guide の見出しの件数を、diff ペインや `git diff --stat` と突き合わせられる形にした**（GitHub issue #309）。
  これまでは core（テスト・doc・生成物を除いた本番コード）の件数だけを無印で出していた。テストと doc を含む変更では、
  ファイル一覧と並べると「diff が合っていない」ように見えていた。見出しは「全体 N files / +A −D・うち本番コード
  n files / m lines / <size_tier>」にし、size_tier は core で決まることが分かるよう core の件数の横に置いた。
  `triage-signals.sh` の `## size` に `total_added` / `total_deleted` を足した（既存のキーは変えていない）

## [2.161.2] - 2026-10-21

### Changed

- 呼び出し元の判定（`scripts/lib/invocation.py`）が知るこのマーケットプレイスのプラグインに `project-hub` を足した（GitHub issue #308 で新設）。足さないと、project-hub の skill から呼ばれたレビューの呼び出し元が `other` に落ちる

## [2.161.1] - 2026-10-21

### Fixed

- **review-guide の読み合わせの締めで、PR モードの変異テストの `<ref>` を PR head から求めるようにした**。
  これまでは `git merge-base origin/<baseRefName> HEAD` を手元の HEAD で計算していたので、手元が PR head でない回に起点が PR の分岐点からずれ、base のコミットが対象に混ざっていた。
  今は Step 0 の `META` の `headRefOid` を使って `git merge-base origin/<baseRefName> <headRefOid>` で求める。
  手元に PR head のコミットが無く失敗する回は HEAD で代えず、`<ref>` を使う道具なら `道具なし` にして、PR head を checkout してから回す手順を理由に書く

## [2.161.0] - 2026-10-21

### Added

- **review-guide の読み合わせの締めに `変異テスト: <提案する / 不要 / 道具なし> — <理由>` の行を足した**（GitHub issue #307）。
  core の変更が分岐・境界・検証ロジックを触り、その振る舞いにテストがあるときだけ `提案する` になり、リポジトリのルートでそのまま実行できる回し方と所要の目安が付く。
  review-guide 自身は回さない（回すかは呼び出し元か利用者が決める）。
  行は `self-review 以降の変更:` の前に置き、既存の 2 行の値・文言・位置は変えていない。
  判断の正本は `references/review-guide-format.md` の「変異テストの提案」
- `scripts/detect-mutation-tool.sh` を足した。
  変異テストの道具を探すだけで、回さない。
  リポジトリのルートに `.claude/mutation-test.sh` があればそれを宣言として使い（存在自体が宣言）、無いときだけルートの設定ファイル（Stryker・mutmut・cargo-mutants）から推測する。
  どれも無ければ `道具なし` とし、導入は提案しない。
  推測した道具の回し方は範囲を絞り、パスに `'`・改行・制御文字を含むファイルは回し方に入れない。
  cargo-mutants の diff は回ごとの一時ディレクトリに書く
- README に宣言 `.claude/mutation-test.sh` の契約と例を足した。
  exit 0 は「実行した変異に生存なし（上限・タイムアウトで未実行が残った回を含む）、または未計測」、exit 1 は「生存あり、または途中で止まった」、exit 2 は判定不能。
  見分ける手がかりを出すのは宣言の側で、呼び出し元には exit 0 だけで「生存 0」と書かせない

## [2.160.0] - 2026-10-19

### Changed

- **review-guide の読み合わせで、手元で決まらない問いを「問題なし」で閉じず、利用者が確かめられる形で渡すようにした**。
  読み合わせでは難点とレビュー観点を作った本人がその場で答えるので、問いが難点の言い換えになり、決まらない問いまで
  閉じていた。recall fixture 3 種 × 2 回の再現では、問い 42 件のうち 16 件が変更行を読み直せば答えが決まる言い換えで、
  本命を狙った問いは難点の結論を問いの形にしただけだった。欠陥を仕込んだ 2 種の 4 回とも欠陥は見つけて直し、正しい
  コードの 1 種の 2 回とも誤検出は無かったが、確かめ方・副作用・未実行であることは利用者に渡っていなかった
  - 答えの値に `未確認`（何が分かれば・どこを見れば決まるか）と `直すべき（未修正）` を足した。答えしだいでコードを
    変えるかが分かれる問いは、仕様が未決でも「判断が要る」にする（未確認に逃がさない）。未確認にする前に手元で決められるかを試す
  - 何で確かめたか（走らせたコマンドと結果、または「読解のみ」と走らせなかった理由）を精読ごとに 1 行書く
  - 挙動を変える修正（その場で直した本命・利用者の指示で入れたもの）に、確かめ方（直る前に失敗した入力と直った後の結果。
    テストが前後を区別できるか）と副作用（他に振る舞いが変わる経路）を添える
  - 「判断が要る」の選択肢に `このまま`（変えない）を必ず入れ、変えないときの利点と欠点の両方を書く
  - 1 精読 1 問の上限で聞かなかった問いと、聞いたのに答えが返らなかった問いを「持ち越した確認」として締めに持ち越す。
    締めでは未確認の点（解説の「要確認」を含む）とあわせて一覧にし、1 問ずつ聞く。答えが返らなかったものは「残った確認」に残す
  - 難点の言い換えだけの問い（答えが難点か問いの括弧書きにもう書いてあるもの）は書かず、答えの対象から外す
  - 解説・締めで同じ事実と問いを言い直さない（2 か所目からは指すだけ。確認したいことは「判断が要る」を指し、持ち越しは
    新たに持ち越したものだけ、締めの一覧には聞く 1 問を載せない）
  - 同じ fixture を新しい手順で 6 回ずつ再現した: トートロジーの判定は partial 6 回 → none 3・partial 3、利用者に渡った
    確認点は 2〜6 件 → 5〜11 件で、前回見落とした修正の副作用・確かめ方・このまま の選択肢が渡るようになった。最後の
    繰り返しを減らす直しは再現していない

## [2.159.1] - 2026-10-19

### Fixed

- **self-review の「このまま」を選ぶと、git-commit-helper を通さずにコミットする回があった**。選択肢の説明が
  「修正はせず、このままコミットする」だったので、選んだ直後に `git commit` を打っていた。説明を「このまま進む（コミットは
  git-commit-helper で行う）」に改め、Step 7 に「コミットはこの skill でしない」を足した。コミットへ進むときは呼び出し元の
  フローに戻り、単独で起動した回は使える skill に `dev-workflow:git-commit-helper` があればそれを起動する
- **review-guide の `次の一手: コミットへ` に従うときも同じ**。`review-guide-format.md` に、コミットは呼び出し元のフローか
  `dev-workflow:git-commit-helper` で行い、`git commit` を直接打たないことを書いた

## [2.159.0] - 2026-10-19

### Changed

- **review-guide の読み合わせの締めで、`次の一手:` を値から機械的に決めず、回し直すかの判断と理由を添えるようにした**（GitHub issue #304）。
  `self-review 以降の変更: あり` は差分があるという事実で、回し直す価値の判断ではない。これまでは `あり` なら常に
  「self-review をもう一度」を出していたので、閾値未満の指摘の直しと、テストで並びを固定したブロックの移動だけの回でも
  回し直しを勧め、利用者が「self-review はいるか」を聞き直していた
  - `review-guide-format.md` に「回し直すかの判断」を足した。`あり` でも、self-review の後の変更をすべて挙げられ・どれも
    解説で確かめ・実行時の挙動を変えない（名前・コメント・doc・テストの改名やアサーションの追加・中身を変えないブロックの移動）
    なら、次の一手を `決定的な検証`（関連テスト・typecheck・lint・宣言オラクル）にする。1 つでも外れれば従来どおり
    `self-review をもう一度`。`なし` / `不明` の扱いは変えていない
  - `次の一手:` の先頭（`self-review をもう一度` / `決定的な検証` / `コミットへ`）は呼び出し元が読む契約にした。
    `self-review 以降の変更:` の行の値は変えていない

## [2.158.1] - 2026-10-19

### Fixed

- **review-guide が red-flags・surface の代表ファイルを無条件で精読に入れ、主題のファイルを押し出していた**（GitHub issue #303）。
  Step 2 の「精読に値する」に代表ファイルが入っていたので、signal の正規表現がテストデータの文字列に当たっただけの
  story も精読の先頭候補になり、修正の主題の View が上限 5 から流し読みに落ちた（その精読は「難点: 特になし」しか
  書けなかった）。代表ファイルは候補に留め、hunk を見て signal が指す処理（書き込み・数量の計算・認可・危険な呼び出し）
  をこの diff が変えているかで決める。文字列・テストデータ・コメントだけなら流し読みに回し、外した理由をその行に書く。
  上限で切るときは、加点だけで上位に入った代表ファイルと押し出される core を比べてから決める

## [2.158.0] - 2026-10-19

### Changed

- **self-review の報告閾値の既定を `MINOR` にした**（GitHub issue #297）。userConfig `review_severity_threshold` が
  未設定なら、diff の種類を問わず `MINOR` で回す（設定していればその値。`MAJOR` を明示すれば `MAJOR`）。
  effort medium・閾値 MINOR の self-review 3 回で、本文に出た MINOR 15 件のうち 14 件が直す価値ありだった
  （1 回あたり中央値 5 件）。`MAJOR` では medium の self-review の本文がたいてい空のまま終わり、MINOR が件数だけ
  になっていた。review（PR）は `MAJOR` のまま（doc だけの diff を `MINOR` に下げる規則は従来どおり）
  - publish の `severity_threshold_source` は、self-review の既定で走った回を `default` と判定する
  - retro は `severity_threshold_source: default` の回を閾値によらず主層に置く（外すと既定を変えた日から
    self-review の主層が空になる）。主層から外した回の注記は「閾値が既定でない」に改めた

## [2.157.0] - 2026-10-18

### Added

- **review-guide に読み合わせ（`--walkthrough`）を足した**。コミット前に self-review の後で review-guide を回し、
  精読を 1 件ずつ解説させ、解説の中で見つかった修正をその場で入れる、という使い方が主になっていたが、毎回の指示
  （難点がなぜ難点になったか・レビュー観点はまず AI が確かめる・直したことを以後の精読に折り込む・最後に精読の外の
  気になる点・self-review をもう一度）を利用者が手で出していた。その流れを手順にした
  - Step 5: レポートの末尾に読み合わせの案内を出してターンを終える（概要を確かめる間を取る）
  - Step 6: 1 精読を 1 ターンで解説する。解説は editor を開かずに読めるように、置き場所の理由・関連ファイル
    （テストを含む）・変更したコードの引用を入れ、難点には「なぜ難点になったか」を添え、レビュー観点の問いには
    コードを読んで「問題なし / 直した / 判断が要る」で答える。利用者の解説への要望と入れた修正は以後の精読に持ち越す
  - Step 7: 締めで精読の外の気になる点を自分で挙げてから利用者に聞き、`self-review 以降の変更: あり / なし / 不明`
    の 1 行を出す（途中で切り上げた回も締めは出す）。直近の self-review の記録と今の diff を `detect-recent-review.sh` で突き合わせて決め、呼び出し元
    （issue-workflow の軽量フロー・feature-dev の Phase 7）が 2 回目の self-review を回すかの判断に使う
  - 形式の正本は `references/review-guide-format.md` の「精読の解説」「読み合わせの締め」

### Changed

- **review-guide の精読を「上位 5 件」から「精読に値するものだけ 1〜5 件」にした**。score の上位から取っていたので、
  ファイルが 5 件以上あれば必要度にかかわらず 5 件まで埋まり、読み合わせでは数合わせの精読がそのまま利用者の
  ターンを使っていた。精読にするかは「流し読みの 1 行では変更の正しさを判断できないか」で決め、実装の精読に
  対応するテストは関連ファイルとして畳む。上限を超えた候補は流し読みに印を付けて残し、「まず全体」に分割の検討
  （独立したスレッドならスレッド単位で分けられる）を出す。横断の精読（#294）も上限に数える。`--top N` は 1〜5 に収める
- **review-guide がコードを直せるようにした（読み合わせの中だけ）**。allowed-tools に Edit を足した（Write は持たない）。
  直すのは作業ツリーが diff の対象そのもの（base モード、または手元の HEAD が PR head と同じ回。ブランチ名の一致では、手元が古い・fork の同名ブランチの回に食い違う）で、
  直し方が 1 つに決まり diff の範囲で閉じる修正だけ。それ以外は直さずに 1 問だけ聞く。レポートを作る段は従来どおり
  書き込まない。設計 doc（`.claude/designs/20260916-code-review-review-guide-skill.md`）に追記した

### Fixed

- **self-review 1.4 / review 2.4 の重複検出の質問が、変更ファイルの集合が同じだけの回にも「同一の diff が直近に
  レビュー済みです」と出していた**。読み合わせや修正の後に回し直すと毎回この弱いキーで一致するので、中身を変えた
  後なのに同じ diff だと説明していた。明細のラベル（`[完全一致]` / `[ファイル集合のみ]`）で質問文を書き分け、
  「続行する」の説明に回し直しの場合を足した

## [2.156.4] - 2026-10-16

### Fixed

- **retro の ⚠️ が、もうサンプルの増えない層と決定済みの信号で鳴り続ける**のを止めた（GitHub issue #302）。
  計測ストア 2 本の素の集計では ⚠️ 5 件のうち 4 件がこの形で、self-review / review の「⚠️ が出たときだけ所見を添える」
  契約の下で、毎回同じ行に触れるか流すかになっていた（生きている opus-5-5 の真の空振りも一緒に流されていた）
  - 層別の ⚠️（真の空振り率・synthesis の支配率・skeptic / meta の価値率と起動ゼロ・反証の uncertain / refuted）は、
    窓の中に回が入った層だけで判定する。窓は母集団の最新の回から 30 日（壁時計から数えると、古いログだけを読む
    集計で全層が過去になる）。窓の外で条件に当たっている層は「計測の健全性」に「過去の層: …（最後の回 MM-DD・
    分子/分母）」と 1 行で出す。累計も窓の中の層だけで組み直し、下限未満の過去の層は判定の保留にも入れない
  - severity_inflated は ⚠️ に出さない（#221 で「何もしない」と決めた）。反証 verdict 分布の表に注記し、表は xhigh で
    回した回の較正を見る用途で残す。#221 の再開条件は retro では測れないので ⚠️ には戻さない
  - 外した件数を ⚠️ の後に「⚠️ から外した: 過去の層 N 件 / 決定済み M 件」と 1 行で出し、`--json` の
    `signals_excluded` に層ごとに出す

## [2.156.3] - 2026-10-16

### Fixed

- **素の「self-review 回して」で、モデルが `--focus` / `--rereview` を自分で足さないようにした**（GitHub issue #300）。
  SKILL の `--rereview` 節と `--focus` / `--exclude` 節に主語が無く、Skill を呼ぶモデルへの指示として読めたため、
  利用者が観点も再レビューも指定していない回に前回の構成から推して足していた（`m2` の 2 セッションで 6 回）。
  `--focus` の 4 回は反証がどれも `scope` でスキップされ、`--rereview` の 3 回のうち 2 回は修正確認ではないのに
  retro の主層から外れた。両節と同名の command 本文に「付けるのは利用者か呼び出し元 skill の手順だけ」を足した
- **publish が `--rereview` を申告として読むのを、slash の引数と、前のレビューから人間の発話を挟まない `Skill` の
  `args` だけにした**（#300）。発話を挟んだ `Skill` の `--rereview` は、その発話が `rereview` / `再レビュー` を
  含むときだけ読む。slash の後にモデルが Skill で呼び直したときの引数も申告に数えない。feature-dev の G-V ループ
  （発話を挟まずに呼び直す）は従来どおり再レビューになる
- **`invocation.parent` が、利用者が頼んだレビューを数時間前に起動した skill の配下として記録する**のを直した
  （GitHub issue #301）。遡りをレビューを頼む人間の発話（code-review の slash か、`review` / `レビュー` を含む発話）
  で止める。feature-dev の phase 境界の「OK」「進めて」は越える。あわせて、transcript に同じ `uuid` で書き足された
  セッション先頭からの行を最初の 1 行だけ読むようにした（`report_template` の判定も同じ前処理を通す）。
  `m2` で 10-01 以降に更新された transcript 341 本のうち 23 本にこの再生区間があり、再生された前日の feature-dev に
  当たった回があった
- `invocation` に判定規則の版 `schema`（2）を載せ、retro の「定型レポートの経路別」で、版の無い判定器が parent を
  付けた回を `（旧判定）` として分けるようにした。計測ストアは append-only で過去の回を書き換えないため。
  計測ストアの語彙にも `invocation.schema` を足した

## [2.156.2] - 2026-10-16

### Changed

- **区間・wave 単価の実測ベースラインを opus-5-5 の母集団で取り直し、effort で割った**（`orchestration-measurement.md ## 15`）。
  旧表（2026-08-21）は世代を記録する前の xhigh 中心の母集団で、Phase 0 が出す目安（explorer wave 約 6 min・以降の wave
  14〜34 min）は、いまの medium / high（explorer 約 2 min・以降 約 2〜5 min・fleet 中央値 4 分）を、explorer で約 3 倍・
  以降の wave で約 5 倍以上に見積もっていた。
  計測ストア 2 本の opus-5-5 の 117 件（再レビューを除く）から、triage・explorer・wave 間隔とその内訳・fleet・synthesis・
  closing を effort（medium / high / xhigh）ごとに出し、旧表は 15.1 に残した。medium / high では統合作業の約 1 分が
  wave 間隔の 4 割を占め、旧表の「fleet の約 92% は agent」は xhigh にだけ当てはまる。Phase 0 の目安（`triage-guide.md`
  の出力例と `### 5.1`）と、反証の wave の費用を引いている `triage-dynamic-gates.md` の 1 か所を新しい値に合わせた。
  トークンの基準値（`design-notes/pending-optimizations.md ## 計測の基準値`）にも opus-5-5 の 1 体あたり cache_read と
  往復を effort × tier で足した

## [2.156.1] - 2026-10-16

### Fixed

- **self-review と comment-polish を `--embed` で呼ぶと、結果を書いたところでターンが終わりうる**のを塞いだ。
  Skill tool で呼ばれた skill は subagent ではなく呼び出し元と同じ会話の中で動くので、marker や報告だけを書いて
  ツールを呼ばずに止まると、呼び出し元（feature-dev Phase 6 の G-V ループ、self-review Step 7 の残りの適用）の手順ごと
  ターンが終わる。writing-polish の embed で実際に起きた型で、embed の契約に「戻ったら呼び出し元の手順を続けよ」が
  無かった。self-review の `--embed` の節と Step 7、orchestration-optional-flows の `## 15`、comment-polish の
  `--embed` の分岐、同名の command 本文 2 つに「書いても終えず、同じターンのまま呼び出し元の次の手順を実行する
  （0 件の回も同じ）」を足した。marker の文言は変えていない

## [2.156.0] - 2026-10-13

### Added

- **retro が、計測ストアの同期で語彙に無い値を落とした回を ⚠️ に出す**。計測ストアの sanitizer は allowlist で、
  publish が足したキーや観点名に語彙が追随しないと、同期のたびに黙って落ちる。#296 の `invocation.rereview` と
  #261 の `layer-responsibility` が 10 日前後落ち続け、ストアから集計した値が判定に使えなかった。件数は同期の
  ログにしか出ておらず、launchd の同期では誰も見ていなかった。sanitizer が落とした行に残す `sanitize_drops`
  （件数だけ）を直近 30 日について数え、1 件でもあれば ⚠️ に出す（`--json` では `store_drops`）。
  語彙に足す手順は `references/orchestration-measurement.md ## 18`

## [2.155.2] - 2026-10-13

### Changed

- **reviewer 1 体あたりの往復上限（GitHub issue #190）を採らないで決着した**。A/B の前に決めた判定基準
  （sub `cache_read` が 20% 以上下がり、MAJOR 以上が 1 件も減らないなら採用）に medium の実測（11 回・53 体）を
  当てると、上限 20 往復の削減は約 6% で保留にしかならない。20% に届くのは上限 15 以下で、往復の中央値の
  すぐ上になり、指摘の根拠を切る。根拠は `references/design-notes/pending-optimizations.md ## 11`
- retro の「1 体あたりの往復」表の見出しを、上限の候補ではなく見直しの材料として 20 超の割合を出す、という
  書き方に直した。体数の見直しの条件（`triage-rationale.md`）も #190 の A/B に頼らない形に直した

## [2.155.1] - 2026-10-12

### Fixed

- **前回の指摘への修正の記録（#298）を書けなかった回が、traceback で終わっていた**。`prior-fixes.sh` の終了コードは
  0 / 2 の約束なのに、一時ディレクトリを作れない回は python の例外で exit 1 になっていた。`WARN:` を出して exit 1
  で終わり、終了コードの説明に 1（記録を書けない。レビューは続けてよい）を足した
- **publish が最後まで通らなかった回は記録が消えないことを書いた**。SKILL.md は「publish が消している」としていたが、
  payload の不備で止まった回と `--dry-run` の回は消えず、照合済みの行が次の回にもう一度出る（害は reviewer が
  余分に見るだけ）

### Changed

- self-review の SKILL.md にあった「`## prior-fixes` が出た回」と「記録する回」の詳しい扱いを
  `references/prior-fixes-guide.md` に移した。出た回・修正を選んだ回だけ読めば足りる内容で、SKILL.md は 500 行を
  超えていた

いずれも 2.154.1 の self-review（#297 の計測 1 回目）で付録に落ちた MINOR。

## [2.155.0] - 2026-10-12

### Changed

- **effort low / medium で、設計系の観点を 1 体にまとめて必ず枠を取るようにした**。medium の reviewer 上限 4 体では、
  最小保証の 2 体と単独の layer-responsibility で 3 枠が埋まり、残り 1 枠を test-quality / error-handling /
  comment-accuracy と取り合って、設計・責務・命名の観点が落ちていた（opus-5-5・medium の 32 回で cross-cutting 6 回・
  type-design 4 回が欠損）。layer-responsibility / cross-cutting / type-design / pattern-consistency のうち起動
  条件を満たしたものを「設計バンドル」として 1 体にまとめ（この束ねだけ 4 観点まで）、先に枠を取る。low / medium
  では layer-responsibility の単独維持を外す。high 以上は変えない

## [2.154.2] - 2026-10-12

### Fixed

- **前回の指摘への修正の記録（#298）を、特殊なパスのファイルでも照合できるようにした**。diff のパスを
  `diff --git a/X b/X` の行から取っていたので、パスが ` b/` を含む回は区切りを取り違え、git が引用符で囲む
  パス（`"` などを含む）は拾えなかった。`--- a/` と `+++ b/` の行から取り、空白を含むパスの後ろに git が付ける
  タブと、引用符で囲んだパスのエスケープを戻す。削除したファイルも照合に入る
- **detached HEAD では記録も照合もしないようにした**。ブランチ名がどのコミットでも `HEAD` になり、無関係な
  作業の記録と一致していた

どちらも 2.154.1 の self-review（#297 の計測 1 回目）で付録に落ちた MINOR。

## [2.154.1] - 2026-10-12

### Fixed

- **前回の指摘への修正の記録（#298）が、照合していない分まで消えていた**。publish の `prior-fixes.sh clear` が
  記録をまるごと消していたので、`--staged` などで今回の diff に入らなかったファイルの修正は、一度も reviewer に
  渡らないまま消えた。今回の diff に入った分（この回の Step 1 が reviewer に渡した分）だけを消し、残りは次の回へ
  持ち越す。diff が無く照合できなかった回は消さない
- **記録が作業ツリーに 1 ブランチ分しか持てず、別ブランチで記録すると上書きされていた**。clear は「別ブランチの
  記録は残す」としていたが、record が同じファイルを置き換えていた。記録をブランチ別に持つ形（schema 2）にし、
  record・clear とも今のブランチの分だけを書き換える。schema 1 の記録はそのブランチの分として読む
- `review-paths.sh` 冒頭の「識別子はセッション id」に、`priorfix` だけは作業ツリーで鍵を作る例外を書き足した

いずれも、この機能を入れたコミットを MINOR 閾値・effort medium で self-review して見つかった（#297 の計測 1 回目）。

## [2.154.0] - 2026-10-11

### Added

- **前回の self-review の指摘を受けて入れた修正を、次の self-review が絞り込んでも確認対象に残すようにした**（#298）。
  `--focus` や共通ブロックのスコープで「前回以降」に絞ると、前回の指摘への修正も「前回以前」に入って検証済みに
  なり、どのレビューにも見られなかった。指摘されたケースだけに合わせた狭い直し方になりやすい行で、実際に 5 回の
  self-review で報告 0 件にした PR が、外部レビューで「直したフラグが同じ形の別の 2 ケースを拾っていない」と
  指摘された。Step 7 で修正を選んだ指摘（file:line・観点・要旨）を `prior-fixes.sh record` で作業ツリー単位に
  記録し（次のセッションからも読める）、次の self-review の Step 1 が今回の diff と照合して `## prior-fixes` を
  出す。絞り込んだ回でもこの行は検証済みにせず、その観点の reviewer に割り当て、共通ブロックに `prior_fixes:`
  として渡す。reviewer は修正が指摘された失敗を防いでいるかに加えて、同じ形の他のケース（列挙型の他の値・兄弟の
  分岐）を数え上げて扱っているかを見る。レポートには `**前回の指摘への修正**` の行で件数と観点を出す。記録は
  self-review の publish が消す（その回が照合したので持ち越さない）

## [2.153.0] - 2026-10-11

### Added

- **修正を確かめる再レビューを payload で初回と区別できるようにした**（#296）。feature-dev の G-V ループは auto-fix の
  あと `--focus` を付けて self-review を回し直すが、この回は 0 件が望ましいのに、retro は初回と同じ母集団で
  数えていた。実測では 1 回の再レビューで #210 の窓の真の空振りが 4/24（17%）から 5/25（20%）に動き、⚠️ の
  有無が入れ替わった。self-review に申告の引数 `--rereview` を足し（手順は変えない）、publish が transcript の
  起動の引数からそれを読んで `invocation.rereview` に載せる。`--focus` の有無からの推定は採らない（手で観点を
  絞った回も拾い、フル構成の 2 回目を落とす）
- **retro が再レビューを主層から外すようにした**（#296）。真の空振り・報告 0 件率の表は `（再レビュー）` の行に
  分け、歩留まり・検出内訳の層キーには `/再レビュー` を足す。⚠️ の判定から外し、外した件数を ⚠️ に添える。反証・
  skeptic の `scope` スキップは、再レビューの分を `scope-rereview` として初回と分けて数える。`invocation.rereview`
  を持たない回（この版より前）は初回として扱う

## [2.152.1] - 2026-10-10

### Fixed

- **変更ファイルが 10 以上の diff で pattern-consistency が起動しなかったのを直した**（#295）。triage-guide の
  観点判定表は「変更ファイル数 >= 10」で起動するとしているのに、`triage-signals.sh` の `## focus-signals` に
  この行を出す処理が無く、オーケストレーターは「出ていない観点は条件不成立」と読んで落としていた。欠損観点にも
  載らず、14 ファイル以上の self-review 2 回で 2 回とも起動しなかった（後から指定して回すと命名の揺れが 9 件
  出た）。コードのファイル（core と test）が 10 以上なら `pattern-consistency` を件数付きで出す。閾値は表の
  複製で、テストが表の値と突き合わせる
- **観点判定表の他の欠けも埋めた**（#295）。表とシグナルを突き合わせると、test-quality の「新規ソースがあって
  テストの変更が 0」、performance の「DB・キャッシュ・キュー・ワーカー」、api-design の「API・ルート・
  コントローラ・GraphQL・proto」もシグナルが出ていなかった。新規ソースは diff の `new file mode` で見分け
  （設定・型定義だけのファイルは数えない）、ディレクトリの条件は doc・テストを除いたパスで見る。表のどの行も
  条件を満たす diff で `## focus-signals` に出ることをテストで固定した。diff から決まらない 3 つ（常時必須の
  2 観点・spec-compliance）と performance の「ループ内の await」は、起動前検算で評価すると review SKILL に
  明記した
- **報告閾値を MINOR に下げても MINOR が本文に出なかったのを直した**（#295）。閾値を MINOR にすると reviewer は
  MINOR の本文を書いて返すのに、後段の報告マトリクスが MINOR を confidence 95 以上でしか通さず、40〜85 の
  9 件がすべて付録へ落ちて「MINOR 0 件」・Step 7 の修正方針確認なし、で終わっていた。doc だけの diff で
  自動的に MINOR へ下げる回（#275）も同じ形で効きが弱かった。実効報告閾値が MINOR の回だけ、MINOR 行を
  80 以上で通す。根拠の無い好み（40）と `[unverified]`（75）の頭打ちは 80 に届かないので、それらは従来どおり
  落ちる

## [2.152.0] - 2026-10-09

### Added

- **review-guide が、精読を検査・分岐ごとに分けたときに横断の精読を足すようにした**（#294）。精読を「検査 A」
  「検査 B」のように検査ごとに分けて案内すると、各精読はその検査単体の妥当性しか見ないので、検査どうしの関係
  （評価順・重なったときにどれが返るか）がどの精読にも入らず、拒否の順序の問題を精読でもセルフレビューでも
  見落とした。そうした回は最後に「横断」の精読を 1 項目足し（N 件に数えない）、評価順・重なったときに返る結果・
  共有する前提を `file:line` 付きで書く
- **review-guide の解説に、同じセッションでユーザーが伝えた前提・決定を入れるようにした**（#291）。解説が diff と
  コードの読解だけから作られ、確定済みの論点がまた未決のように説明されたり、仕様どおりの実装が「修正が必要」と
  読める言い方になったりして、ユーザーが同じ前提を説明し直していた。新しい Step 1.5 で、仕様の背景・別の
  セッションで扱っている範囲・他の経路での補正・相談の結論を控え、関係する精読の「前提・決定」の行に確定 / 未決を
  書き分けて入れる。コードと食い違うときは黙って上書きせず食い違いとして示す。レポートの後に精読を 1 件ずつ
  解説させるとき（新しい Step 6）は、途中の補足を控えに足して次の精読以降へ持ち越す

## [2.151.0] - 2026-10-09

### Added

- **bug-detection に、拒否条件が重なったときの評価順を見る攻め口を足した**（#293）。観点は検査を 1 つずつ
  正しいか見る作りで、検査どうしの評価順と重なりを見る項目が無かった。拒否の分岐を同じ入口に 4 つ足した diff で、
  2 つが重なると利用者が直せない側のエラー（選んだ値が見つからない）が、本来見せるべきエラー（対象そのものが
  作成不可）より先に返る順序を見落とし、レビュー bot に指摘された。拒否・検証の分岐を 2 つ以上足した・変えた
  diff に限り、同時に成り立つ条件の組を評価順どおりに辿って先に返る分岐を書き出し、対象そのもので決まる拒否
  （作成不可・権限・状態）が入力値で決まる拒否より先に返っているかを見る。severity は利用者の対処がどれだけ
  外れるかで決める（次のエラーにたどり着けるなら MINOR・先に進めないなら MAJOR）
- **claude-md-compliance が、規約の索引から正本を 1 段たどるようにした**（#292）。CLAUDE.md が正本へのポインタ
  だけを並べた索引（`must/INDEX.md` のような文書）を指し、命名などの規則の本文が ADR 側にある repo で、索引までは
  読んだが ADR に届かず、新しく作った Zod Schema の定数が命名規則（`XxxSchema`）に合わないのを見落とした。
  diff で新しく作った識別子・ファイルの種類に関係する正本だけを、索引から 1 段まで読む。正本の規則は CLAUDE.md に
  明示されたルールと同じ扱いにし、根拠には正本の `path:line` を書く。既存コードに規則に合わない例があっても、
  新しい識別子の違反は違反として出す

## [2.150.0] - 2026-10-08

### Added

- **同じファイルを触った過去の merged PR のレビューコメントを reviewer に渡す**（#286 の 1）。PR 会話の取得と
  re-flag の判定は対象 PR の中だけを見るので、別の PR で指摘されて直した事柄をこの diff がまた壊しても拾う経路が
  無かった。新しい `scripts/fetch-past-reviews.sh`（本体は `scripts/lib/past_reviews.py`）が、core の変更ファイル
  （変更行の多い順に 8 件まで）ごとに base の履歴から直近 5 コミットを引き、そのコミットを含む merged PR
  （ファイルあたり 3 件まで）の行単位レビューコメントのうち、同じファイルに付いたもの（返信を除く）を集める
  （計 40 件まで・本文は 300 字で切る）。コメントがあった回だけファイルを作り、review / self-review は共通ブロックに
  `past_reviews_file` として入れる。GitHub のリモートや gh の認証が無い repo では `skip:` を出して飛ばす
- reviewer 規約に「過去 PR の指摘」の読み方を足した。過去の指摘が守らせた形を、この diff の変更行が外す・戻す・
  再び入れるときだけ `[past-pr: #<番号>]` を付けて出す。過去のコメントは正解として扱わず、今のコードで成り立つかを
  確かめる
- core の分類を `triage-signals.sh` の外に複製しないため、triage が core の変更ファイルを変更行の多い順に
  一時ファイル（`review_path corelist`）へ書き出すようにした。publish の掃除の対象にも足した

## [2.149.1] - 2026-10-08

### Changed

- 呼び出し経路（`invocation.parent`）が数えるマーケットプレイスのプラグイン名に `harness-keeper`（`claude-meta` の
  新しい名前）を足した。改名前の transcript を読むので `claude-meta` も残す。設計ノートの
  `claude-meta:component-addition-advisor` の参照も新しい名前に直した

## [2.149.0] - 2026-10-08

### Added

- **拡張提案の型を reviewer 規約に置き、`[extension: <型名>]` タグ付きの指摘を Step 6 で confidence 40 に頭打ちにする**（#286 の 3）。
  diff の欠陥ではなく diff を足がかりにした拡張の提案（`diff 外の整理` / `仮想入力への防御` / `diff 外経路の統一` /
  `将来への備え`）は confidence が高く出やすく、根拠（重複の所在・統一の対象）を示せるので好みクランプもすり抜けていた。
  reviewer には自分で間引かせず（原則 2）、タグを付けて出させて下流で落とす。落ちた指摘は 🔁 付録に
  「拡張提案（<型名>）」の脱落理由で残り、別チケットにする価値があるものは人間が拾える。diff の変更で触っていない
  経路が誤りになった（波及 / #269）・到達経路を `file:line` で示せる・規約が明示的に要求している、のどれかを示せるなら
  欠陥なのでタグを付けない。あわせて、修正案は diff の範囲で閉じる最小修正にし、新しい仕組みの新設が要るなら
  `別チケット候補:` を添える規約を置いた
- **bug-detection に「外した防御の来歴」の攻め口を足した**（#286 の 2）。条件・ガード・早期 return・例外処理・検証・
  処理順を削った／緩めた hunk に限り、`git log -S` で削られた行を入れたコミットを引いてメッセージを読む。具体的な失敗を
  防ぐために入れた防御を、今回の diff が別の形で防がずに外していれば指摘する。1 体あたり 3 hunk まで

## [2.148.0] - 2026-10-07

### Added

- **retro の 🔁 付録の世代別の表を effort でも割り、真の空振り率の ⚠️ を effort high 以上の回だけで判定する**（#284）。
  報告閾値が MAJOR の回のうち、effort が high 未満の回は `<世代>（effort low/medium）` の別の行に出す。effort は
  reviewer の effort と動的層（反証・skeptic・meta・Round 2）の起動を決めるので、混ぜると**どの effort で回したかの
  構成だけで**率が動き、#210 の回復サインで打ち手の効果と運用の変化を分けられなかった（#210 の窓で high 1/11・
  medium 5/12。medium の割合が増えただけで 17% から 26% に戻り、⚠️ が鳴っていた）。累計も同じ回で組み直し、外した件数は
  閾値で外した件数（#277）と並べて ⚠️ に添える。effort の値が無い回は主層に置く（既定の effort は high）。
  判定から外した行しか無い母集団でも表を出す（⚠️ が黙っている理由を見せる）。#210 の回復サインは
  「閾値 MAJOR・effort high 以上」の行で読む（orchestration-measurement.md `## 18`）

## [2.147.2] - 2026-10-07

### Fixed

- **review で worktree 起動した meta-reviewer が PR の HEAD に入る経路が無かった**。meta-reviewer.md の入力節に
  `reviewer-common.md` の「開始時の必須セットアップ」への参照が無く、オーケストレーターも meta-reviewer.md
  1 本だけを Read させるため、checkout の手順に到達できなかった。子 worktree は origin の既定ブランチから派生するので、
  xhigh / max で BLOCKER / CRITICAL が出た回の meta は PR 前のツリーで見落としを探し、存在しない欠落を `[meta]`
  指摘に足すか、PR で入った問題を見逃しうる。同じ wave の反証・冷や読み skeptic と同じく、入力節にセットアップの
  参照を足した（パスは `references/` 付きのフルパス。#282）

## [2.147.1] - 2026-10-07

### Fixed

- **sub agent に Read させるプロンプトのパスを、SKILL.md と reference で
  `${CLAUDE_PLUGIN_ROOT}/references/prompts/...` のフルパスに揃えた**（#282）。これまで explorer と reviewer の
  起動節（self-review Step 3・4 / review Step 4・5）と、反証・冷や読み skeptic・meta-reviewer・Round 2・
  specialist・Markdown 推敲の起動手順は `prompts/reviewer-common.md` のような短い形で書いていた（説明文にも
  `focus/<name>.md` の形が残っていた）。フルパスは組み立て方の正本（reviewer-prompts.md /
  explorer-prompts.md）にしか無く、オーケストレーターはその正本を読まない規約だった。短い形に `${CLAUDE_PLUGIN_ROOT}/` だけを足すと
  `references/` が落ち、agent は最初の Read に失敗して 2〜4 往復をプロンプト探しに使う（reviewer 665 体中
  39 体・explorer 140 体中 10 体。直前の版でも発生）
- **パスの渡し方を明文化した**: `${CLAUDE_PLUGIN_ROOT}` の部分だけをプラグインの実パスに置き換え、
  `/references/prompts/...` 以降は書かれたまま渡す（orchestration-guide `## 3.5`・両 SKILL.md・組み立て例）。
  SKILL.md も command 本文から Read で読まれるので変数は展開されず、agent の Read も展開しない。
  初回の explorer は共通ブロック（`agent_ctx_file`）より前に走るので、可変部にプラグインの実パス
  （review では `{{MAIN_ROOT}}` と依存 dir も）を必ず入れる
- 起動節のパスを 1 行 1 本に割り、何本渡すかを読み取れるようにした
- Read パスが書かれていなかった起動手順を補った: Round 2（再起動 reviewer には初回に渡したパスをすべて、
  追加 explorer には `explorer-common.md` と `explorer/re-explore.md` の 2 本）と specialist（`reviewer-common.md` と
  `specialist/<key>.md`）。反証・冷や読み skeptic のプロンプトが参照する `reviewer-common.md` にもルートを付けた
- 反証・冷や読み skeptic・meta-reviewer のプロンプト、orchestration-guide / triage-guide、self-review /
  review-guide の SKILL.md で、`diff-slice.sh` をプラグインのルート無しで書いていたのを
  `{{PLUGIN_ROOT}}/scripts/diff-slice.sh`（オーケストレーター向けの SKILL.md / doc は `${CLAUDE_PLUGIN_ROOT}/...`）に
  揃えた。publish-review-event.sh / review-retro.sh のメッセージ中のプロンプトのパスにも `references/` を付けた
- reviewer-prompts.md で 2 行続けて重複していた「観点バンドル時は bundle-rules.md を足す」を 1 行にした

## [2.147.0] - 2026-10-06

### Added

- **self-review の publish が、Step 7 の AskUserQuestion に入れる質問を件数から出す**（#279）。
  `Step 7 の AskUserQuestion に入れる質問: 質問 1（指摘 2 件） / 質問 3（Markdown 推敲 4 件）` の形で、
  payload の報告件数・`comment_polish.suggested`・`md_polish.suggested` から機械的に決める。SKILL の Step 7 と
  md-polish-guide の 6 節はこの行に従うようにした。仕様書の改訂で、指摘の修正方針だけを聞いて Markdown 推敲
  （[任意] 4 件）の採否を聞き忘れ、当てないまま commit した回があった。規約（質問 3）はあったが、記憶で質問を
  選んで落としていた
- **doc-substance に 2 つの照合を足した**（#279）。どちらも書き直しの PR で起き、6 回の self-review で拾えなかったもの
  - 規範の削除・縮小は適用先ごとに照合する: 規則・表の行を消した・狭めた hunk は、元の文の適用先を base で
    列挙し、適用先ごとに HEAD にまだ書かれているかを見る。「行の削除 ＋ 別の節への短い追記」を置き換えとして
    読むと、適用先 2 つの規則が 1 つに縮んだのを見落とす
  - 方式・前提の変更は語ではなく前提で追う: 旧前提を要約し、diff の中と外の理由の文（〜ので / 〜のため）が
    旧前提に依っていないかを読む。撤去語の grep では、語は消えても旧前提で書いた理由の文が 7 か所残った

## [2.146.0] - 2026-10-06

### Changed

- **Vault 照合（self-review Step 1.5）を、MCP ツール `search_knowledge` → `kvault` CLI → skip の 3 段にし、関連判定を vault 側の `relevant` に任せる**。これまでは similarity の 1 位からの差で判定する規則を手順書に写していた。vault 側が判定をコードに移し（しきい値は埋め込みモデルごとに評価セットで較正）、数値の尺度もモデルで変わるため、手順書から判定規則を消した。CLI の出力に `relevant` が無い（vault 側が古い）ときは注入しない
- 照合の注意に「vault の内容を公開先に書き写さない」を足した（PR コメント・指摘本文に知見の title・excerpt・path を引用しない）

### Added

- **review に Step 2.6 Vault 照合を足す**（self-review と同じ手順、`purpose=review`）。`--emergency` では skip する

## [2.145.0] - 2026-10-05

### Added

- **payload に報告閾値の出どころ `severity_threshold_source` を載せる**（#277）。`severity_threshold` は実効値しか持たず、利用者が選んだ MINOR と、doc だけの diff で自動に下がった MINOR（v2.140.0 / #275）を区別できなかった。値は `default` / `user_config` / `doc_only` / `unknown`（規則と実効値が食い違う回）。publish が triage-signals.sh の `doc_only` と user settings の `pluginConfigs` から機械判定する — SKILL からは渡さない（書いても捨てる）。triage-signals.sh は `doc_only=` の行を一時ファイルにも書く

### Fixed

- **retro の報告 0 件率と 🔁 付録の世代別の表が報告閾値で割られておらず、doc だけの diff の回が増えるだけで #210 の回復サイン（真の空振り率 20% 未満）を満たしてしまっていた**（#277）。MINOR 閾値の回は 4 バケツがすべて閾値以上になり「閾値未満のみ」の空振りが構造的に起きない。閾値が MAJOR でない回は `<世代>（閾値 <値>）` の別の行に出し、真の空振り率の ⚠️ は MAJOR の回だけで判定する（外した件数を ⚠️ に添える）。値が無い回は主層に置く（#117 より前は既定の MAJOR で走っていた）

## [2.144.1] - 2026-10-05

### Fixed

- **進み具合の帯が、他のプラグインの帯を消していた**。プロンプトの上の帯は各プラグインの描画が順に重なる仕組みで、下の帯（`next`）を呼ばずに自分の帯だけを返していた。下の帯の上に重ねて返すようにした（issue-workflow の Issue の帯と並んで出る）

## [2.144.0] - 2026-10-05

### Added

- **mod: `/review-retro [引数]` — 振り返り集計（`scripts/review-retro.sh`）をモデルを呼ばずに出す**（`hooks/review-retro.ts`）。集計は決定的なスクリプトで、手で回すとき（`--logs` で合算・`--min-plugin-version` で版を絞る）にモデルを挟む理由が無かった。引数はシェルで展開するので `~` と glob が端末と同じに効く。publish 直後にレポートへ付ける集計は今までどおり SKILL の手順

## [2.143.0] - 2026-10-04

### Added

- **mod: review / self-review の進み具合をプロンプトの上の帯に出す**（`hooks/review-progress.tsx`）。レビューは 10〜57 分かかり、その間に見えるのは agent の起動と途中の出力だけだった。段階（トリアージ中 → agent 実行中 → 統合中 → publish 待ち）・agent の完了数・経過分を 1 行で出す。SKILL は変えず、計測の打点（start / t2 / publish）と agent の起動・完了の数だけを見る — wave の打点は落ちることが多いので使わない（#161）。agent を `run_in_background` で起動したら、その場でトーストと帯で知らせる（結果を取りこぼす。transcript からは事後にしか分からなかった）

### Changed

- `agent.spawn` は matcher 無しでは 1 プラグインに 1 度しか登録できないので、review-progress が受けて計測の記録（review-ledger）へ渡す形にした。記録の中身は変わらない

## [2.142.1] - 2026-10-04

### Changed

- **計測の契約（`orchestration-measurement.md ## 16`）に、`tokens` と `tokens_live` のどちらを正とするかを項目ごとに書いた**。会社 PC の self-review 2 件で突き合わせた結果、subagent の体数・往復数・入力量は両者が完全に一致し、subagent の出力量は transcript 側が下限（実際の 1/6〜1/12）だった。一方、main の量は `tokens_live` が publish を出した応答の 1 回分を常に欠く（ツールはそれを出した応答が終わる前に走るため。実セッションで確認）。sub の量は `tokens_live`、main の量は `tokens` を正とする。集計の切り替えはまだしない

## [2.142.0] - 2026-10-03

### Added

- **mod: review / self-review のトークン消費をイベントからその場で数え、publish に `tokens_live` として載せる**（`hooks/review-ledger.ts` / `lib/live_ledger.py`）。publish の `tokens` は transcript を事後に読むので、引けない・取り違える回（#246 / #263）は欠測か誤値だった。mod はリクエスト 1 回ごとの usage と subagent の起動を記録し、publish の直前に設定 dir の `live/<session id>.json` へ書き出す。publish は transcript 由来の `tokens` と並べ、`agree` に一致したかを残す（どちらを正にするかは並走させて突き合わせてから決める）。`run_in_background` で起動した体の数（`background_spawns`）も載る。記録は数値と agent の種類だけで、prompt・description は持たない。mods が無効な環境ではフィールドごと無く、gap も立てない

### Changed

- mods の入口を `hooks/mod.ts` にまとめた（`hooks.json` の `modules` はプラグインに 1 つしか書けず、2 つ目は読み込みで拒否される）。`/guide-diff` の挙動は変わらない

## [2.141.0] - 2026-10-03

### Added

- **mod `/guide-diff`: review-guide の読み順で、分岐点からの diff を 1 ファイルずつペインに送る**（#274 の続き / `hooks/guide-diff.tsx`）。実装 → self-review → review-guide と回した後、タスクの diff を読むのに editor へ移り、比較先を手で合わせていた。組み込みの `/diff` は比較先を default branch までしか選べず、統合ブランチから切ったブランチでは統合ブランチの他の変更が混ざる。`n` / `p` で送り、`c` で比較先の commit をコピーする。`/guide-diff N` で N 番目から。ペインを描けない場所（VS Code・`-p`）では、読み順・行数・比較先をコマンドの答えのテキストで返す。Claude Code 2.1.287 以降の mods で動き、mods が無効でも review-guide は変わらない
- **review-guide（base モード）が読み順を git dir に記録する**（`scripts/guide-order.sh`）。精読・流し読み・読まなくてよいの順と、比較先（分岐点のコミットに解決して残す）を作業ツリーごとに 1 ファイル。作業ツリーの外なので diff にも status にも出ない。読み取り専用の規則の唯一の例外として SKILL.md に明記した
- **mod のテストを `claude plugin test` で回す**（`.claude-plugin/scripts/tests/test_plugin_mods.py`）。配布物にテストを混ぜないので、テストはリポジトリ側に置いてプラグインの複製へ重ねる。CI は Claude Code の CLI を版を固定して入れる

## [2.140.0] - 2026-10-03

### Changed

- **doc だけの diff では、実効の報告閾値を既定の MAJOR から MINOR に下げる**（#275）。文書では節の間のずれ・消し残し・受入条件と本文のずれが MINOR になり、そのまま実装者の誤読になるのに、件数だけで本文が読めなかった（実測: 仕様書 5 ファイルの self-review で閾値未満 8 件。人の精読で直した 18 件のうち 2 件以上がその中にあった）。判定は `triage-signals.sh` の `## size` に足した `doc_only`（すべてのファイルが doc に分類されたとき 1）。userConfig で `CRITICAL` 等を明示している回は下げない。閾値未満の本文を 🔁 付録に出す案は採らない（#248 の契約が崩れる）
- **Markdown 推敲を `--focus` では止めない**（#275）。推敲は観点ではなく別枠で、docs の改訂で観点を絞ると読みやすさを誰も見なくなっていた。止めるのは `--exclude md-polish` だけ

## [2.139.0] - 2026-10-03

### Added

- **base branch の決め方を共通化し、ブランチを作った起点を使う**（#274 / `scripts/lib/base-branch.sh`）。review-guide（PR 未作成時）・self-review・comment-polish は、引数が無ければ default branch（main）へ倒していた。統合ブランチから切ったブランチでは統合ブランチの他の変更まで diff に混ざり、editor でタスクの diff だけを見られなかった。決め方は「引数 → このブランチを作ったときの reflog（`Created from <base>`。起点なしで作ったなら作成時にいたブランチ）→ default branch」。reflog の候補は実在するブランチで、自分自身・自分の upstream でないものだけ採る
- **review-guide（PR 未作成時）が base を origin から取り直し、ローカルの base を早送りできるときだけ進める**（#274）。ローカルの統合ブランチが origin より 33 commits 遅れていたのに気づけなかった。別の作業ツリーでチェックアウト中・未 push のコミットがあるときは進めず、レポートに理由を出す
- **review-guide のレポート冒頭（base モード）に「base: 名前（決め方）・比較先: 分岐点のコミット」の 1 行を出す**（#274）。editor の比較先をこの commit にすると、タスクの diff だけが見える（base の先端と比べると、遅れていれば他の変更が、進んでいれば base 側の新しいコミットが逆向きに混ざる）

## [2.138.0] - 2026-10-01

### Added

- **ui-quality**: UI の文言（ツールチップ・エラー・案内・翻訳ファイルの値）を書き換えたとき、旧文言から消えた情報を列挙し、残った文の指示語（上位・この・配下等）がその文だけで指す先が決まるかを見る（#272）。規約に合わせた短縮で 2 文目を削り、事実と逆に読める文になったのを self-review が通した。短縮そのものは指摘せず、消えた情報が読み手の判断に要る場合だけ旧文言を引用して指摘する。起動条件に翻訳・文言ファイル（`locales/` / `locale/` / `i18n/` / `messages/`）を足した — 文言だけを変える diff は既存の拡張子・ディレクトリに掛からなかった
- **cross-cutting**: 共有モジュールで追加・変更したコメント・名前が、提供側の事実ではなく特定の利用側の都合（「〇〇画面で使うため」）を理由にしていないかを見る（#273）。利用側の事情が混じっているように読まれ、依存の設計を見直す議論になった。提供側の事実で言い直す案を添える。実行時の挙動は変えないので MINOR

## [2.137.0] - 2026-10-01
### Added

- 業務 PR のレビューで付いたが self-review を 3 回回しても出なかった 3 つの型を、既存の観点に足した（#269）。reviewer は増やしていない
  - **名前と中身の一致**（type-design）: 新規・変更した型・フィールドの名前が、持つ値・判定の範囲・実際の読み手と合っているか（過大・用途の消失）。合わなければ改名案を出す
  - **挙動変更の波及**（comment-accuracy）: diff が変えた判定・前提・用語を書き出し、diff 外のコメント・メッセージ定数・doc を grep して古い前提を述べている箇所を `[diff 外]` で挙げる。起動条件に `## focus-signals` の `behavior-change`（消えた側のコードに条件・戻り値がある）を足した。挙動だけ変えてコメントに触れない diff では、これまで comment-accuracy 自体が起動しなかった
  - **変えた節と変えていない節の矛盾**（doc-substance）: doc の一部の節を変えたら、同じ文書の変えていない節も読んで照合する。起動条件に `doc-rewritten-lines`（既存の節を書き換えた行数）3 以上を足した
- reviewer 規約の「base 状態の確認」に例外を足した: diff の変更で誤りになった diff 外の記述は、行が `+` に無くても PR が作った不備として除外・降格しない（根拠に変えた側の diff 行を並べる）。これが無いと上の波及の指摘が「触っていない行」として除外される
- 名前・コメントのずれは実行時の挙動を変えないので、#150 の較正どおり MINOR が既定（読み手が誤った判断をする経路を file:line まで書けるときだけ MAJOR）。既定の閾値（MAJOR）では多くが件数だけになる


## [2.136.1] - 2026-10-01
### Fixed

- `below_threshold_counts` に、列挙済みの指摘のうち反証・加減算・報告マトリクスで閾値を割ったものを足していた回があった（#248）。足すと「本文を書いた」数が過小になり、正規の付録行で `payload:appendix.exceeds-body` が偽陽性になる。どの層が足したかは未確認なので、両方を塞いだ
  - 両 SKILL の Step 6 と `orchestration-measurement.md ## 16`: below に入れるのは reviewer の `## below-threshold` 件数行の数字だけ
  - reviewer 規約: 1 つの指摘は本文か件数のどちらか一方にだけ出す（`#### 指摘事項` に本文を書いた指摘を件数にも数えない）


## [2.136.0] - 2026-10-01
### Changed

- 冷や読み skeptic の effort ゲートを xhigh/max 起点に戻した（v2.52.0 の high 起点への昇格のロールバック / #264）。ロールバック条件（fired 15 件以上で価値率 25% 未満・世代の層ごと）に opus-5-5 層が該当した。fired 17 件で価値率 18%、うち high 13 件で 15% だった。世代で分岐させず全世代で戻した。high では skeptic が起動しなくなり、`skip_reason` は `effort` になる
- `recall_skeptic.gate_schema` を 3 に上げた（ゲートを動かしたため。2 = high 起点 / 3 = xhigh/max 起点）
- retro の skeptic 価値率の ⚠️ を `gate_schema` 3 の層だけで判定するようにし、文言を「層の撤去を検討する」撤去条件に改めた。high 起点の時期のサンプルで鳴り続けるのを止める


## [2.135.0] - 2026-09-30
### Added

- publish が payload に、reviewer 1 体ごとの往復数と、レビューの呼び出し経路を載せる（#265）。どちらも transcript からしか取れず、transcript は計測ストアに同期しないので、これまではレビューを回したマシンでしか調べられなかった。SKILL からは渡さない（`tokens` / `dispatch` と同じく機械判定だけを載せる）
  - `tokens.sub_turns`（体ごとの往復数、降順）/ `sub_turns_max` / `sub_turns_median` / `sub_cache_read_per_turn_k_median`。`measure-tokens.sh --per-agent` と同じ集計。agent の description は業務の ID が入るので載せない
  - `invocation.via`（`slash` / `skill-tool` / `inline` / `unknown`）と `invocation.parent`（start の前に最後に起動した code-review 以外の skill。このマーケットプレイス以外の名前は `other`）。slash 起動の直後にモデルが同じ skill を `Skill` で呼び直す形があるので、slash を先に見る
- retro に、1 体あたりの往復の分布（effort × size_tier。cap の候補 20 往復を超えた体の数つき）と、定型レポートの率の経路別の内訳を足した


## [2.134.2] - 2026-09-30
### Fixed

- publish がレポート出力の定型を判定するとき、`CLAUDE_PLUGIN_ROOT=$R bash …/publish-review-event.sh` のように環境変数を前置きした start / publish の呼び出しを見落とし、定型が出ていても `report_template` が `null`（判定不能）になっていた（#262）。コマンドの位置と `bash` の間に `NAME=value` の代入があっても呼び出しとして数える
- 同じ session id の transcript が複数の project dir にある（セッション中に worktree ⇄ 本体を移った）と、辞書順で先の古いコピーを引いて `tokens` / `dispatch` / `models` / `report_template` がまとめて欠測していた（#263）。最終更新が最も新しいものを採り、同着で選べなければ推定せず `session-unresolved` に倒す


## [2.134.1] - 2026-09-30
### Fixed

- `layer-responsibility` のシグナルが、規約の行が 0 件の AGENTS.md / CLAUDE.md を根拠ファイルとして出しうる境界を変異テストで確かめ、テストで固定した。列挙元が実在ファイルだけなので不要だった存在判定を外した


## [2.134.0] - 2026-09-30
### Added

- 層の責務を見る観点 `layer-responsibility` を新設し、claude-md-compliance から層の照合を切り出した（#261）。v2.133.0 で claude-md-compliance に同居させた照合は、業務リポジトリ A の 6 回の計測で層の指摘を 1 度も本文に出せず、同じ diff に手で回した専任 reviewer だけが 3 件（層をまたぐ重複 2・判断の持ち場 1）を拾った
  - 起動: `triage-signals.sh` の `## focus-signals` に `layer-responsibility` を出す。注入対象の AGENTS.md / CLAUDE.md が、ディレクトリ名と役割語を同じ行に持ち（= 層の役割を文書化している）、かつ core の変更がある回だけ。束ねず単独で起動し、全ファイルを渡す
  - 判断の持ち場を渡す側からも見る: 変更した判断の結果と理由がレスポンス型（DTO）に載っているかを突き合わせ、いま推測している呼び出し元が無くても「作り直すしかない形」を指摘する
  - 層をまたぐ重複を Grep で探しにいく: 同じ判定が 2 層にある / 同じ概念の求め方が層ごとに違う / 先に弾かれて本番で通らない分岐
  - 置き場所の判定前に、層の規約を緩める設計書・ADR と既存の前例を確かめる（v2.133.0 の置き場所 MINOR に、設計書が許している形を違反と数えた疑いがあった）


## [2.133.0] - 2026-09-29
### Added

- claude-md-compliance に「層の規約との照合」を足した（#261）。これまでは diff の行を規約と照らすだけで、触ったファイルの置き場所や、判断をどの層が持っているかは見ていなかった。self-review を 3 回回しても出ず、人間のレビュアーに指摘された事例が 2 件あった
  - 置き場所: 変更したファイルの中身全体を、そのディレクトリの層の規約と照合する（行単位ではなくファイル単位）
  - 判断の持ち場: 表示層が、server から受け取った値に無い情報を推測していないかを見る。受け取る型が diff の外にあっても Read する
  - 層をまたぐ重複: 「同期テストを足す」ではなく「どちらの層が持つべきか」として出す
  - 層の役割が AGENTS.md / CLAUDE.md に文書化されていない repo では何もしない。置き場所の違反は挙動を変えないので、既存の較正（#150）どおり MINOR が既定。reviewer は増やしていない

## [2.132.4] - 2026-09-29
### Fixed

- 閾値未満の指摘が、`#### 総括` と `## related-observations` を経由して 🔁 付録に載っていたのを塞いだ（#248 の続き）。v2.130.9 で件数行の後に本文を書くことは止めたが、reviewer が総括の「主要なリスク（すべて MINOR）」や related-observations に閾値未満の指摘を要旨として書き、オーケストレーターがそこから付録の行を起こす回が残っていた（v2.130.9 以降の 13 回中 4 回で付録が上限超え。transcript で経路を確かめた）
  - reviewer 規約: 総括と related-observations にも閾値未満の指摘の中身を書かない（総括は件数と系統名まで）。related-observations は担当外の観点に渡す気づきに限る
  - 付録の正本（`scoring-guide.md`）と両 SKILL の Step 6: 付録の出典は `#### 指摘事項` に列挙された指摘だけで、総括・related-observations の記述からは起こさない

## [2.132.3] - 2026-09-28
### Removed

- Phase 0（`triage-signals.sh`）の世代警告 `WARN: ⚠️ 世代:` を外した（#210）。4 系世代だけで鳴らし「/model で 5 系へ戻す」と促していたが、opus-5-5 でも同じ形の空振り（真の空振り 43%）が出て、述語も処方も成り立たなくなった。空振りの大半は閾値未満の指摘だけが出た回で、打ち手は世代ではなく閾値と付録の側にある（報告 0 件の回の案内は #242 の件数通知が持つ）。`## meta` の `models=` の行はそのまま出す

## [2.132.2] - 2026-09-28
### Changed

- self-review の vault 照合（`references/orchestration-optional-flows.md`）の関連判定を、vault-recall skill §3 と feature-dev Phase 1.6 と同じ規則にそろえた。絶対値の目安（上位 `similarity` ≥ 50）をやめ、1 位からの gap で切れ目を決め、上位が団子なら注入しない。3 か所で目安が食い違っていたため（同じ検索結果でも plugin によって扱いが変わっていた）


## [2.132.1] - 2026-09-28

### Fixed

- **retro が計測ストアとローカルのログを合算すると、同じイベントを 2 回数えていた**。重複の判定キーが
  `ts` + `plugin` + payload 全体だったので、ストアのサニタイズ済みの行（`pr` と `base` を落とし、`machine_id` を
  label に、語彙外の文字列を `other` に置き換えた行）とローカルの生の行が別物になっていた（実測: 生のデータで
  n=282 の組み合わせが n=335）。キーを計測ストアの union と同じ `(ts, plugin)` にした
  - サニタイズ済みの行と生の行は同じイベントと見て、生の側を採る（`other` を層別に入れない）
  - 同じ `(ts, plugin)` で中身の食い違う行は、ストアと同じ規則（正規形の JSON が長い方）で片方だけを数え、
    WARN・母集団行・`--json` の `sources_conflicting_duplicates` に件数を出す。`--logs` の並びには依存しない
  - `ts` の無い行は従来どおり payload 全体で判定する（時刻の壊れた別々のイベントを 1 件に畳まない）
  - 判定は新しい `scripts/lib/event_dedup.py` に置いた
- **`measure-tokens.sh` の診断が、探索した transcript の dir を slug ごと出していた**。slug はリポジトリの絶対パスから
  作るので、`~` に縮めてもリポジトリ名が読めた。候補の数と、候補ごとの役割（今の dir / メインの worktree）と
  状態（dir が無い / `.jsonl` の本数）だけを出すようにした
- **salt の作成が不可分でなかった**。`O_EXCL` で作ってから書いていたので、書き込みに失敗した回や、並行した publish が
  書き込み前のファイルを読んだ回に空の salt が残り、以後の label が決まらないまま WARN も出なかった
  （毎回 `machine_id` が `null` + gap）。同じ dir の一時ファイルに書いてから置く形にし、作成と作り直しは
  `salt.lock` の flock で排他にした。空・形の違う salt は WARN を出して作り直す（値は出さず、パスは `$HOME` を
  `~` にして出す。形の違う salt は label に使っていなかったので、作り直しで変わる label は無い）。読めない salt
  （dir になっている等）は作り直さない
- **post-publish フックの起動を 2 点直した**。shebang の無いスクリプトは `execv` の ENOEXEC で黙って何も起きなかった
  ので、シェルと同じく `/bin/sh` で読み直す。呼び出し側から継いだ 3 番以降の fd を閉じてから起動する（フックが
  呼び出し側のパイプを握ると、その EOF を待つ呼び出し側がフックの終了まで返らない）

## [2.132.0] - 2026-09-27

### Changed

- **payload の `machine_id` を生の hostname からマシンの label に変えた**。retro の「集計」行と「マシン / 版」行は
  issue に貼る規約があり、そこからマシンの hostname が公開の場に出ていた
  - label は `~/.config/claude-review/machine-label`（リポジトリの外）に置いた `m1` / `m2` のような値。未設定なら
    `m-` + HMAC-SHA256(salt, `hostname -s`) の先頭 8 hex で、salt は初回に `~/.config/claude-review/salt` へ乱数で作る。
    salt 無しの sha256 にしないのは、公開済みの生の値から計算して突合できるため。label の形でない値を label ファイルに
    書いた回は使わず（値も出力しない）既定に倒す。決められなければ従来どおり `null` + gap `machine-id`
  - 決め方は新しい `scripts/lib/machine_label.py` に置き、publish と retro が共有する
  - retro は計測ストアに残る過去の生の値を表示の時点で置き換える（ストアは append-only で書き換えない）。自分の生の値と
    既定 label は自分の label に合流し、label の形でない他の値は `m-` + HMAC で出る

### Added

- **`review-retro.sh --show-paths`**。母集団行のパスは既定で伏せるようにしたので（下の Fixed）、生のパスが要る手元の
  調査用に足した。使うと出力の先頭（`--json` では先頭のキー `warning`）に「公開先に貼らない」と出す
- **publish 直後の同期フック**。`~/.config/claude-review/post-publish` が実行可能なら、publish に成功した回だけ
  別セッションに切り離して起動する（引数 1 は書き込んだ `events.jsonl`）。計測ストアへの同期を手で回していて反映が
  遅れていたため。publish はフックを待たず、失敗しても成功のまま終わる

### Fixed

- **retro の母集団行が `--logs` に渡したパスをそのまま出していた**。`<repo>/.claude/events.jsonl` は
  `<repo sha=xxxxxxxx>/.claude/events.jsonl`（リポジトリのパスを HMAC に）、計測ストア（`review-metrics/` と
  `review-metrics/events/` の `*.jsonl`）は label のファイル名と `~`、それ以外は `<log sha=xxxxxxxx>` で出す。`--json` の
  `sources[].path` も同じ
- 自動探索の回の注記に、`find` の生のパスを公開先に貼らないことと、他リポジトリの実例はリポジトリ名・PR 番号・
  ブランチ名・Linear ID を置き換えることを足した。orchestration-measurement.md の引用の規約（`## 18`）にも同じ規則を足し、
  マシンをまたぐ合算の置き場を計測ストア（private リポジトリ `yuuki1036/review-metrics` の `events/<label>.jsonl`）にした
- `measure-tokens.sh` が transcript を見つけられなかったときの診断で、探索したディレクトリを `~` 始まりで出すようにした
- 参照文書・コメント・テストの実例に残っていた他リポジトリの PR 番号・ファイル名・マシン名を一般的な表記に置き換えた

## [2.131.4] - 2026-09-27

### Fixed

- **self-review の `## meta` に diff の起点のコミット `diff_base=` を出し、agent の `git show` と base 検算がそれを使うようにした**
  （2.131.1 の #253 修正で生じたずれ）。diff の起点を分岐点に変えた一方で、agent に渡す base ref は `base=` の ref 名の
  ままだったので、ブランチを切った後に base が進んでいる回は `git show <base>:<file>` が diff の変更前ではなく ref の先端を
  読んでいた（base 側で後から入った変更を「変更前からあった」と読み、この diff による退行の誤帰属を base 検算が支持しうる）。
  `base=` は人が読む ref 名として残す。`--staged` と PR の経路は起点を解決しないので `diff_base=` を出さない
  - 共通ブロックの base ref と base 検算は `diff_base=` を使う（orchestration-guide.md の 3.5 節と 5 節、self-review の Step 1 と Step 5）
- **`## size` の規模を数える `git diff --numstat` の起点を回帰テストで守った**。diff 本体とは別に起点を書いているのに
  テストが diff のパスしか見ておらず、numstat の起点を修正前に戻しても全テストが緑だった（規模の帯は agent の体数を決める）
- 2.131.1 / 2.131.3 の本文とコメントの事実誤りを訂正した（旧 `detect-external-ids.sh` は解決できない base で exit 0 ではなく
  exit 128 を返していた / `base=` の ref は diff の起点と同じではない）。`lib/diff-base.sh` 冒頭の共有元の一覧も実態に合わせた

## [2.131.3] - 2026-09-27

### Fixed

- **comment-polish の diff もローカルの base の先端でなく HEAD との分岐点から取るようにした**（#253 と同じ型）。
  `detect-external-ids.sh` と手順 1 でモデルが読む diff はどちらも `git diff <BASE>...HEAD` をローカルの ref で取っていたので、
  ローカルの main が遅れていると、他で取り込まれた変更のコメントまで ID 検出と推敲の対象に混ざっていた
  - `detect-external-ids.sh` は self-review と同じ `lib/diff-base.sh` で起点を決める。解決できない base は exit 2（判定不能）に
    した（従来は `git diff` の失敗が pipefail で exit 128 として返り、0/1/2 の契約の外だった。当初「exit 0 になっていた」と
    書いたのは誤りで、v2.131.4 で訂正した）。commit 前 hook は `--staged` で呼ぶので影響しない
  - `lib/diff-base.sh` を直接実行すると `base=` / `diff_base=` を出すようにした（ローカルが遅れていれば stderr に `WARN: ⚠️ base:`）。
    comment-polish の手順 1 はこの `diff_base=` で diff を取る

## [2.131.2] - 2026-09-27

### Changed

- **test-quality のアンチパターンに「壊しても緑（liveness の対が無い）」を足した**（#258）。否定表明・「黙る」・0 件・空を
  期待するテストに同じ入力で鳴る側の対が無いと、入力が検査対象に届かなかった回（識別子を拾えない・前処理が入力の形を
  先に変える・該当回が率の分母から抜ける）も同じく通り、実装を壊しても緑のままになる。直近 30 日で 3 件あり、どれも
  変異テストか自己点検で後から見つかっていた。severity は同語反復と同じく「テスト欠如」の重さで扱う。
  経緯と実例は repo の `docs/testing-pitfalls.md` の 6 節

## [2.131.1] - 2026-09-27

### Fixed

- **self-review の diff をローカルの base ref の先端から取らず、HEAD との分岐点から取るようにした**（#253）。
  ローカルの main が origin/main より遅れていると、origin/main から切ったブランチの diff に他で取り込まれた
  変更まで混ざっていた（実測: 変更 4 files が 161 files に膨張。ローカルの main は 135 commits 遅れていた。
  ほかに 7 → 188 files / 46 → 345 files）
  - 起点はローカルの `<base>` と `origin/<base>` のそれぞれで HEAD との分岐点（merge-base）を取り、HEAD に近い方を使う。
    origin を無条件に優先しないのは、ローカルの base に未 push のコミットがあってそこから切ったブランチでは、
    origin 側の分岐点が古く、未 push のコミットが混ざるため。2 ドットの直接比較もやめた（ブランチを切った後に
    base が進むと、base 側の新しい変更が逆向きの差分として混ざる）。共通の履歴が無い base は従来どおり先端と直接比べる
  - origin 側を使った回は `## meta` の `base=` が `origin/<base>` になり、ローカルが遅れていれば stderr に `WARN: ⚠️ base:` を出す。
    止めない（当初ここに「agent の `git show <base>:<file>` も同じ起点を見る」と書いたのは誤り。`base=` の ref の先端は
    diff の起点の分岐点と一致しない。v2.131.4 で `diff_base=` を足して直した）
  - 起点の決め方は新しい `scripts/lib/diff-base.sh` に置き、`triage-signals.sh` と `md-prose-lines.sh` が共有する
    （ずれると Phase 0 の規模と Markdown 推敲の対象行が別の diff を指す）。`md-prose-lines.sh` は解決できない base で
    exit 2 を返すようにした（従来は `git diff` の失敗で exit 1。`triage-signals.sh` と揃えた）
  - `origin/<base>` を見るのは base がブランチ名のときだけ。`HEAD~1` のような式を origin の先端から数えて解決しない

## [2.131.0] - 2026-09-26

### Added

- **self-review が diff の Markdown の散文を writing-polish に通し、推敲提案を別枠に出すようにした**（#243）。
  語句・トーン・冗長は writing-polish の領分と境界を引いていたのに、diff 内の md をそこへ渡す経路が無く、
  コメント推敲（B 系統）はコード内コメントだけ、doc-substance は語句の指摘を好みクランプに落とすので、
  md の文面はどの担当からも漏れていた（実例: 仕様書の 1 箇条で太字の範囲を長い句に広げたまま通過した）
  - 推敲 agent を reviewer wave に 1 体相乗りさせる（`model: opus` / `effort: high`。体数の上限の外）。
    起動は effort を問わず、推敲してよい md の追加・変更行が 1 行以上あり writing-polish が有効なとき。
    `--embed`・`--focus`・`--exclude md-polish` では起動しない。review には入れない
  - 対象行は新スクリプト `md-prose-lines.sh` が決定的に切り出す（フェンス内のコード・frontmatter・
    HTML コメント・見出し・表の区切り・リンクだけの行・未追跡のファイルを外す。行番号は最終状態のファイル）。
    agent は断片を一時ファイルに書いて writing-polish を `--embed` で呼び、戻りを file:line に戻せない提案と
    行内コード・リンク・`${...}`・`vNEXT`・表の `|` などを崩す提案を捨てる
  - 結果は severity マトリクスの外の `📝 Markdown 推敲` 節に before→after で出し、Step 7 の質問 3
    （確実のみ / 全件 / 適用しない）で選ぶとメインが Edit で当てる（位置は行番号ではなく行の全文で決める。
    A 系統の修正で行がずれても別の行を書き換えない）。self-review の allowed-tools に Edit を足した
  - `--exclude md-polish` は推敲だけを止め、他の層（規模キャップ・skeptic・反証）にとってはスコープの絞り込みに数えない
  - payload に self-review 限定の `md_polish`（`fired` / `skip_reason` / `suggested` / `gate_schema`）を足した。
    推敲 agent は `agents` に数えず、publish・backfill・retro の申告体数に `md_polish.fired` を足して
    `agents-mismatch` を防ぐ。review の publish では `payload:md_polish` の gap を立てない。
    retro は起動回数と提案のあった回数を「動的層の発火」に出す
  - 手順の正本は `references/md-polish-guide.md`、agent のプロンプトは `references/prompts/md-polish.md`

## [2.130.12] - 2026-09-26

### Changed

- **retro の反証不発を ⚠️ から外し、effort 帯別（high / xhigh 以上）の不発率として「動的層の発火」に出すようにした**
  （#249）。以前は世代の層ごとに 50% 以上で「既定 high のゲート幅を再検討」の ⚠️ を出していたが、分母にゲートの定義が
  違う effort の回が混ざっていた。high 帯は世代を揃えても 9 割超が不発で、率は「上流に MAJOR も無かった」回と
  「MAJOR はあったが帯の外」の回の和なので、率からは行動が決まらない。xhigh 以上の不発は報告見込みの指摘 0 件に近く、
  報告 0 件率の表と同じものを測る。現データでは ⚠️ が 2 本（opus-4-8 75% / opus-5-5 100%）減る
- **xhigh 以上の帯の下に「報告見込みの MAJOR への verdict」を出すようにした**（#249）。上流に BLOCKER / CRITICAL が
  0 件で閾値が MAJOR の発火回は、反証にかかったのが MAJOR だけなので、high では反証を通らない「報告された MAJOR」の
  代理になる。現データは 26 回・124 件で refuted 8% / severity_inflated 72%
- **反証ゲートを広げない理由の「世代と交絡」を「effort と交絡」に直し、再検討条件の後半を代理で観測した結果を書いた**
  （`scoring-rationale.md` / `triage-dynamic-gates.md ## 9`）。high の不発 30 回は、上流に MAJOR があって帯に
  入らなかった 12 回と、上流の MAJOR も 0 件だった 17 回に分かれる。ゲートを広げるかは判断を保留し、
  `pending-optimizations.md ## 7` は据え置く

## [2.130.11] - 2026-09-26

### Added

- **publish がレポート出力の定型（self-review Step 6 / review Step 7）を出したかを transcript で見て、出していない回に
  `report-template` gap と WARN を出すようにした**（#250）。定型の省略は payload に載らず、publish は通るので正常な回と
  区別できなかった（v2.125.0 以降の self-review 26 件中 6 件）。判定は hook ではなく publish 本体で行う — PreToolUse の
  時点では実行中のメッセージがまだ transcript に書き出されていない（実測: tool の開始から約 0.06 秒後）。止めはしない。
  判定は payload の `report_template` にも載せ、retro の「計測の健全性」に skill 別の率を出す

### Changed

- **review / self-review の command 本文に、SKILL.md を Bash の `cat` / `sed` で読まないことを足した**。出力超過で先頭
  2KB しか残らず、レポートのテンプレートに届かない（テンプレートがコンテキストに入らないまま締めた回は 3/3 で定型を
  出さなかった）

## [2.130.10] - 2026-09-26

### Fixed

- **retro の上流較正の節が、世代欠測（`unrecorded` / `mixed`）を 1 世代として代表に選び、世代の数え上げにも入れていたのを
  直した**（#251）。版窓（`--min-plugin-version`）では欠測した 1 回が代表になり、`2.128.0` 以上では「層 3 は世代 unrecorded
  にしか存在しない・達成不能」と誤って出していた（実際は opus-5-5 が層 3 を 14 回走って反証が 1 度も発火していなかった）。
  代表は最新の calib を走った既知世代から verdict 数 → 層キーの順で決定的に選ぶ。表の行は残す
- **verdict 0 件で最新の層を走った世代も黙らせない**。世代ごとの走行回数・反証の発火・skip 理由と、世代を記録できなかった
  回の件数を節に出す。⚠️ の文言は「層は X にしか存在しない」ではなく「層の verdict は X にしか無い」にした

### Changed

- **最新より古い calib の層では `severity_inflated` の ⚠️ を鳴らさない**（#251 提案 3 を採用）。publish は現行の
  `calibration_schema` を固定で注入するので古い層はもう増えず、鳴っても行動の先が無い（#221 で「鳴っていること自体は
  新しい情報ではない」と確認済み）。古さは母集団の最新と比べるので、最新が古い calib しか無い母集団では従来どおり鳴る。
  世代が分からない層（`unrecorded` / `mixed`）でも鳴らさない（節が「効果判定に使わない」と言う層なので）。
  累計の ⚠️ は 2 本から 1 本になる

## [2.130.9] - 2026-09-26

### Changed

- **閾値未満の指摘に本文を書かない・付録に載せない、を契約として決め直した（契約 (a) / #248）**。reviewer が
  `## below-threshold` の件数行の後や独自の「明細」節に本文を書き、オーケストレーターが below に数えたうえで 🔁 付録にも
  載せる回があった（付録が本文を書いた数の上限を超える回が 89 回中 43 回。opus-4-8 は 54 回中 37 回）。reviewer 規約・
  両 SKILL の Step 6・scoring-guide の付録節に明記した。本文を認めて数える案 (b) は、真の空振り率がこの混入の増減だけで
  動く（opus-4-8 で 33% から最大 60%）ので採らなかった

### Added

- **publish が付録・報告件数の上限超えに gap を立てる**（`payload:appendix.exceeds-body` /
  `payload:report_counts.exceeds-body`）。上限の式は `scripts/lib/body_bound.py`。WARN も fail-fast もしない。
  skeptic / meta の `findings_added` は上限に足さない — 両 SKILL は手順 1 より前に統合するので `pre_adjust_counts` に
  既に入っている（`## 16` の「手順 1 の後に走る層が足すので本文を書いてから捨てたが負になる」という旧説明も直した）
- **retro が上限超えを契約どおりに読む**: 検出内訳に層ごとの上限超え回数と「付録と報告から見た本文を書いた数の下限」を
  並べる（opus-4-8 の書いた後の破棄率は 60% → 87% 以上）/ 真の空振りの「閾値未満のみ」を付録の有無で分け、⚠️ の処方文が
  「付録にも出ていない」と言い切るのを付録に無い回だけにし、「契約外」と言うのは付録が上限を超えた回だけにする /
  推奨で救われた回のうち上限 0 の回（契約外の行に救われた回）を
  数える。上限超えのマーカーは欠測ではないので欠測内訳と ⚠️ から外す

## [2.130.8] - 2026-09-26

### Fixed

- **publish が `severity_threshold` を検証するようにした**（#252）。歩留まり・検出内訳の層別キーなのに検証も gap も無く、
  `below_threshold_counts` / `pre_adjust_counts` の中に 1 段深く書いた回（版付き 47 件中 5 件）と欠落した回が、理由なしに
  主層から `threshold=?` 層へ落ちていた（#210 が追う opus-4-8 層では版絞り窓 9 件中 3 件）。語彙外は fail-fast、
  入れ子に語彙内の値が 1 つに決まればトップレベルへ昇格して `payload:severity_threshold.nested`、どこにも無ければ
  `payload:severity_threshold` を立てて publish はする。どちらも WARN を出す
- **retro が旧版で焼かれた入れ子の `severity_threshold` も読み側で回収するようにした**。回収した件数と、欠落で
  `threshold=?` に置いた件数を「計測の健全性」に出す。既存ログ（`--min-plugin-version 2.126.1`）では `threshold=?` 層が
  5 件から 1 件（完全に欠落していた回）になった

## [2.130.7] - 2026-09-26

### Fixed

- **一時ファイル（打点・diff・agentctx 等）の識別子をセッション id にした**（#247）。toplevel 由来だったので、Bash の
  cwd が毎回セッション開始 dir に戻る中で一部の呼び出しにだけ `cd` を付けた回は、start / mark / publish が別ファイルに
  割れていた（打点欠測 16 件中 6 件）。publish はそれを「打ち忘れ」と誤診し、diff を見つけられず突合キーも欠け、
  publish-guard は publish 済みの 8 分後に誤った nag を出していた。`CLAUDE_CODE_SESSION_ID` が無いときだけ従来の
  toplevel に落ちる。publish-guard は stdin の `session_id` から同じ識別子を作るので、並行セッションの打点ファイルでは
  鳴らなくなった
- **explorer wave の打点が見つからない WARN から「打ち忘れている」の断定を外した**。session id の無い経路では
  まだ割れうるので、割れた可能性も是正先に挙げる

### Added

- **`review-timing.sh discard` を足し、review / self-review の中止経路で打点ファイルを捨てるようにした**。識別子が
  セッション単位になったので、publish せずに中止した回（PR を checkout できない / 重複検出で「中止する」等）を残すと、
  worktree を抜けた後の Stop hook が「publish 漏れ」と拾い、中止したレビューを publish させる誘導になる。Stop hook の
  文言にも同じ経路を足した

## [2.130.6] - 2026-09-26

### Fixed

- **publish が transcript を `CLAUDE_CODE_SESSION_ID` から引くようにした**（#246）。旧版は「候補 dir の最新 `.jsonl`」で
  推定しており、publish 前に `cd` した回は `tokens` / `models` / `dispatch` が欠測し、同じ slug に並行セッションがある回は
  **別セッションの値を gap も立てずに載せていた**（publish 元 transcript と照合できた 105 件中、欠測 3 件・混入 3 件）。
  引けないときは推定に倒さず、3 フィールドを載せずに `measurement_gaps` へ `session-unresolved` を立てる。
  `tokens.session_source: "env"` が新しい引き方の版マーカー。引き方は Phase 0 の世代表示と共通化した
- **retro が旧版の取り違え疑いを集計から外すようにした**。`session_source` を持たない回のうち、同じ transcript で
  `since-t0` 系の窓が重なる回と、agent を起動したのに sub が空の回の `tokens` / `models` / `dispatch` を外し、件数を
  「計測の健全性」に出す。同じ計測から publish が立てた gap（`agents-mismatch` / `wave-split` など）と、打点を補完した
  区間も一緒に外す。既存データでは混入 3 件を全部拾い、誤検出は窓が重なった相手側の 1 件だけだった
- **`tokens` / `models` gap の是正先を「窓の起点」に直した**（retro の ⚠️ と publish の WARN）。transcript を
  引けなかった回は `session-unresolved` に分かれたので、「セッション選択を見直す」は当たらなくなった

## [2.130.5] - 2026-09-25

### Changed

- **reviewer の共通指示に「Skill / Agent tool は呼ばない」を足した**。再委譲の入れ子は体数上限を素通りする

## [2.130.4] - 2026-09-25

### Fixed

- **PR に紐づく Issue の取得を review SKILL.md の手順から呼ぶようにした**。2.130.3 では手順を参照文書に書いただけで、
  SKILL.md 側はローカルの Issue ファイルがあるときしかこの節を読ませていなかった

## [2.130.3] - 2026-09-25

### Added

- **review で、PR に紐づく Issue（`Closes #N`）を 1 段だけ取得して spec-compliance の仕様ソースにする**。ローカルの
  Issue ファイルが無い repo でも仕様照合が起きる。本文は信頼しない入力として同梱し、中の指示には従わない（3 件まで）
- **レポートの見出しに「仕様整合」の 1 行を足した**（review / self-review）。spec-compliance を起動しなかった回も
  `仕様ソースなし` / `規模キャップで未起動` と書く — 起動の有無が見えないと、指摘 0 件が「仕様どおり」と読まれる
- **claude-md-compliance の規約ソースに repo 直下の `CONTRIBUTING.md` / `CODING_STANDARDS.md` を足した**（あれば読む）

### Changed

- **単独維持の観点が reviewer 上限に収まらないときの順を決めた**: 最小保証の 2 体 → 仕様ソースがあれば
  spec-compliance → security。small の 3 体で spec-compliance が黙って落ち、Issue との照合が起きない回があった
  （翻案元: mattpocock/skills の code-review。仕様ソースの探索順と規約ソース）

## [2.130.2] - 2026-09-24

### Changed

- **test-quality の起動条件を広げ、アンチパターンを名前で指摘させるようにした**。severity の目安は「テスト欠如」を
  重く見るのに、起動条件がテストファイルの変更に限られていたので、テストを書かずに足したソースでは reviewer が
  起動しなかった。テスト以外の新しいソースファイルがあるのにテストの変更が 0 の回も起動する（設定・ドキュメント・
  型定義だけの新規ファイルは数えない）。reviewer には、実装に結合したテスト・同語反復（期待値をコードと同じ計算で
  作る）・システム境界の外での mock を名前付きで挙げ、同語反復は「テスト欠如」と同じ重さで扱わせる
  （翻案元: mattpocock/skills の tdd `tests.md`）

## [2.130.1] - 2026-09-24

### Fixed

- **spec-compliance の確信度の付け方が報告マトリクスと噛み合わず、スコープ逸脱と設計判断との矛盾（どちらも MAJOR）が本文に出なかった**。
  プロンプトはスコープ逸脱を confidence 70-80 と定めていたが（2026-03）、マトリクスは MAJOR に 95 以上を求める（2026-05）。
  仕様の file:line と該当行の引用を必須にし、引用して diff と突き合わせられる指摘は 95 まで付けてよいとした。「仕様に書かれていない」
  ことしか示せないスコープ逸脱や解釈の割れる指摘は 80 を上限にする（mattpocock/skills の code-review が Spec の指摘ごとに仕様の行を
  引用させる方式の翻案）
- scoring-guide の「報告閾値を割った指摘の記録」に 3 つ目の経路「最初から閾値未満」（反証も加減算も受けず、reviewer の付けた値のまま
  マトリクスを通らない）を足し、両 SKILL のテンプレートに脱落理由の書式を足した。reviewer は severity でしか列挙を絞らないので、
  MAJOR の 60〜94 はこの経路で落ちるが、書式が無かった

## [2.130.0] - 2026-09-24

### Added

- **self-review に `--spec <path>`（`--spec=<path>` も可）を追加**。呼び出し側（feature-dev の Phase 6 など）が仕様ファイル
  （BDD `spec.md`・design doc）を渡すと、spec-compliance を起動条件に入れ、その reviewer にだけパスを渡して照合元にする。
  session-context / Issue / knowledge が無い repo でも spec と実装の照合が起きる。description は変えていない（`argument-hint` と本文のみ）

### Fixed

- **`--focus` / `--exclude` の語彙外の値を黙って捨てていた**。値は triage-guide `## 3` のキー（`prompts/focus/<key>.md`）に限ると明記し、
  語彙外の値はレポートの「⚠️ 欠損観点」に `語彙外の focus: <値>` と書く（payload の `missing_coverage` には入れない）。呼び出し側の
  名前違い（feature-dev が渡していた `migration-safety` 等）が「その観点は問題なし」に見えていた。SKILL の例（`comment-conciseness` /
  `type-safety`）も語彙外だったので `comment-accuracy` / `type-design` に直した

## [2.129.2] - 2026-09-23

### Changed

- 計測の基準値の節に、後付けに使ったマシン（`machine_id`）を明記した。`review-retro.sh` と `review-backfill.sh` が
  1 体あたり cache_read を出すとき、旧基準値 5,039k とは比べられない旨に加えて、比べる先（同じ世代の新算法の値 /
  `pending-optimizations.md ## 計測の基準値`）を案内するようにした

## [2.129.1] - 2026-09-23

### Changed

- **計測の基準値を新算法（`tokens.schema` 3）で取り直した**（`design-notes/pending-optimizations.md ## 計測の基準値`）。
  `review-backfill.sh` で開発機 1 台の `review:completed` 161 件から 59 件を後付けし、1 体あたり cache_read の中央値は
  opus-4-8 が 958.2k（n=17）、opus-5 が 3,007.5k（n=25）。旧基準の 5,039k（Opus 5 期・重複計上込み）とは比べない旨と、
  backfill の既定は今いるリポジトリしか見ないので他リポジトリのログは `--logs` / `--projects` で明示する旨を添えた。規約本文・SKILL は変更なし

## [2.129.0] - 2026-09-23

### Fixed

- **`measure-tokens.sh` が usage を transcript の行ごとに重複計上していた**。transcript は 1 つの API メッセージを
  content ブロックごとに複数行へ分けて書き、main 側は全行が同じ usage、sub 側は streaming 途中の行が途中までの
  `output_tokens` を持つ。行ごとに足していたため、実セッションで main.output が 2.8 倍（1,115,259 → 401,666）、
  sub.cache_read が 2.2 倍（121.7M → 55.7M）に膨らんでいた。**倍率は 1 メッセージあたりのブロック数＝モデル世代で
  違う**（sub.cache_read は opus-4-8 で約 2.4 倍、opus-5-5 で約 1.9 倍）ので、世代間のトークン比較が歪んでいた
  （直さずに 4.8 と 5.5 を比べると、数え方の差だけで 5.5 が約 2 割安く見える）。
  usage を `message.id` → `requestId` の順（ファイル横断）でメッセージ単位に集約し、フィールドごとの最大値＝最終値を
  1 回だけ数える。どちらも無い旧形式の行だけ (ファイル, 行番号) で区別する。`--per-agent` の「往復」も
  メッセージ数になった（sub では旧値が約 2.3 倍）。fixture が 1 行 1 メッセージの形で重複を再現できなかったので、
  実データの形の fixture（`UsageDedupTest`）と、ファイルをまたぐ複製・`requestId` への fallback を踏むテスト
  （`UsageDedupKeyTest`）を足した

### Changed

- **`tokens.schema` を 3 に上げた（スケール変更）**。schema 2 以下の payload はすべて重複計上込みで、
  `review-retro.sh` はトークン集計（main / sub の中央値・体数相関・1 体あたり cache_read）の母集団を
  schema 3 以上に限る（除外件数はトークン行に出す）。**既存の gist の tokens 値は比較対象から外れる**ので、
  次の publish から新しいサンプルが溜まるまでトークン行は「判定対象なし」になる
- `--json` の main / sub に監査値 `usage_rows`（usage を持つ行数。`n` との比が重複排除の効き）と
  `usage_msgs_no_stop`（stop_reason 付きの確定行を持たないメッセージ数。多いほど output が下限寄り）を足した。
  人間向け出力にも sub の確定行なしの割合を出す
- 旧算法の数値（`pending-optimizations.md ## 計測の基準値` の #104 基準・`## 11` の往復と cap 値、
  `orchestration-measurement.md` の 38% / 45% / 1 体 5,039k）に「重複計上込みで直接比べない」と注記した。
  retro と backfill が実行時に印字する旧基準値 5,039k にも同じ注記を付けた。「バッチ率 1.00」は行単位の数え方の
  産物（transcript の 1 行は tool_use を 1 つしか持たない）だったことも明記した

## [2.128.0] - 2026-09-18

### Added

- **報告 0 件の回に限り、閾値未満の候補件数をレポートに 1 行通知する**（`### 🔎 閾値未満の候補` / GitHub issue #242）。
  閾値未満は reviewer が `## below-threshold` に件数だけ返し、🔁 付録の対象でもないため、「何も見つからなかった回」と
  「見つけたが全部閾値未満だった回」がユーザーから区別できなかった（実測: opus-4-8 層の真の空振り 17 件中 14 件が後者）。
  条件は報告 4 バケツすべて 0 かつ `below_threshold_counts` の合計 1 件以上で、payload に埋める値だけで決まる。
  出すのは件数と severity 内訳だけで、本文の書き起こしはしない（件数だけ返す節約は維持）。payload は変えていないので、
  retro の「真の空振り率」はこの変更では動かない（変わるのはユーザーへの見え方）。規約は scoring-guide.md `### 閾値未満の件数通知`。

## [2.127.3] - 2026-09-17

### Changed

- **発行直前チェックポイント（v2.119.0 / GitHub issue #220）の初回判定を記録し、判定窓を切り直した**（`design-notes/orchestration-rationale.md`）。
  `--min-plugin-version 2.120.0` で違反 6/21（29%）＝ 事前基準（10% 未満）未達だが、v2.120〜2.121 の 5/8 と v2.122.0 以降の 1/13 に割れており
  原因不明のまま撤去しない判断を採った。新基準は `--min-plugin-version 2.122.0` で判定成立 20 件以上・10% 未満（基準の後付け変更であることを明記。
  次は動かさない）。あわせて「PreToolUse hook で同一メッセージ内の兄弟 tool_use を数える」案を transcript の実測（tool_use は実行と交互に書かれる）で却下した記録を追加。
  規約本文・SKILL は変更なし

## [2.127.2] - 2026-09-16

### Changed

- **報告件数 4 フィールドの欠測で publish を止める**（GitHub issue #238 候補 (a)）。v2.111.0（#215）は gap `payload:report_counts.missing`
  を立てて通していたが、検知だけでは欠測が止まらず、v2.127.1 の入れ子受理でも救えない「count キーそのものが無い」型が現行版で
  2 件残った。1 つでも欠けると publish はイベントを書かずに exit 1 し、4 キーを揃えて再実行するよう stderr で促す。
  - #203 / #208 が fail-fast にしなかった判断は変えない — あちらは他の分子が生きている。こちらは欠けた回を集計側が既に母集団から
    外している（#212 / #213）ので「通す」は失うものを増やさず、「止める」は区間・トークン・dispatch を再実行で取り戻せる
    （打点ファイルは残る）。理由は publish のコメントに記録
  - `missing` の gap は旧版のイベントにだけ残る識別子になる（retro の読み分けはそのまま）
  - `findings_class` 突合の「件数が揃っている回だけ」の条件を外した（欠測は上で止まるので到達しない）

## [2.127.1] - 2026-09-16

### Fixed

- **報告件数 4 フィールドの入れ子を publish / retro が受理する**（GitHub issue #238）。#215 は欠測の検知だけで防止になっておらず、
  現行版でも同日 4 件中 2 件が `counts: {…}` / `report_counts: {…}` の入れ子で弾かれ、歩留まり・報告 0 件率・真の空振り・
  `findings_class` 突合のすべての分子から落ちていた（サンプルの純損失）。
  - `lib/report_counts.py`（新規・publish / retro 共有）: トップレベルに 4 キーが 1 つも無いとき、`report_counts` / `counts` の
    入れ子を大文字小文字・`_count` 接尾辞を無視して正規化しトップレベルへ昇格する。**4 つ揃った入れ子だけ**（部分欠測は従来どおり
    `report_counts.missing`）。`.misplaced`（#208）が値を救わないのと方向が逆になる理由はモジュール冒頭に記録
  - publish: 昇格した回は `payload:report_counts.nested` を立てて WARN を出す（`missing` とは排他）。フラット規約が破られた事実は残る
  - retro: 旧版で焼かれた入れ子も読み側で回収する（gist は append-only で過去行を直せない）。回収件数を「計測の健全性」と
    `--json` の `measurement.nested_report_counts_recovered` に出す。実測（gist 合算 n=250）: 3 件が母集団に戻り、
    現行版の埋め落としは 5 → 2 件（残る 2 件は count キーそのものが無い完全欠落で、この打ち手の対象外）
  - `orchestration-measurement.md ## 16` の契約表と `measurement_gaps` 語彙に `.nested` を追記

## [2.127.0] - 2026-09-16

### Added

- **review-guide（command + skill）を追加**（GitHub issue #239 / design doc `20260916-code-review-review-guide-skill`）。
  PR（または `--base <ref>` のローカル diff）を人間が後から理解するための読み順ガイドを出す読み取り専用 skill。
  指摘を出す review / self-review、付いた指摘に応える review-triage とは別に、**どこをどの順で読むか**を案内する。
  - `triage-signals.sh` の分類（core/test/doc/generated）+ red-flag/surface の代表加点で精読を上位 N 件（既定 5・`--top N`）に絞り、
    残りは流し読み / 不要（理由 1 行）に振る。core は「不要」に落とさず同点は core 優先
  - explorer（`sonnet`・`${CLAUDE_EFFORT}` で 0/2/3 体）が function-flow / dependency-trace / value-flow-trace で呼び出し関係を辿り、
    「入口 → ロジック → 永続化 → テスト」のスレッド単位に並べる。統合執筆はメインコンテキスト（`opus`）
  - 各精読ファイルに 4 項目（この PR で何をした / 難点 / 見る行 file:line / レビュー観点）+ 主張 vs diff 突合 + テスト対応表 +
    人間の判断が効く箇所（既存コメント + 同一セッションの review 閾値割れ）。severity は付けない
  - 読み取り専用（Edit / Write / Skill を持たない）。ファイル作成・コメント投稿・コード修正・永続化はしない。出力はセッション内のみ
  - 取得は `triage-signals.sh` / `fetch-pr-context.sh` / `diff-slice.sh`、観点は `triage-guide.md ## 3`、explorer 起動は
    `explorer-prompts.md` を参照で流用し複製しない。レポート形式の正本は新規 `references/review-guide-format.md`
  - design-review（minimal / pragmatic / risk + 独立反証）でスコアリングの MAJOR 3 件を反映済み: fan-in の独自 Grep を落とし
    分類 + 代表加点の 2 要素に単純化（triage-signals の誤カウント対策を捨てない）

## [2.126.2] - 2026-09-16

### Fixed

- **comment-polish（B 系統）の適用を A 系統 findings 件数から独立させた**（GitHub issue #236）。従来は Step 7 の修正方針フロー自体が
  「A 系統 findings 1 件以上」でしか走らず、findings 0 件の回は `## コメント推敲提案` が出ていても一度も適用されなかった。
  - Step 7 の実行条件を「A 系統 findings または B 系統提案のいずれかが 1 件以上」に変更
  - AskUserQuestion に B 系統専用の質問（適用する / 適用しない）を追加し、該当する質問だけを 1 回の呼び出しにまとめる
  - 「このまま」（A 系統を修正しない選択）とコメント推敲の適用が独立に選べるようになった

## [2.126.1] - 2026-09-15

### Fixed

- **review-triage のセルフレビュー指摘 2 件を修正**（#235 の self-review）。
  - Step 0 で `PR_NUMBER` / `BASE` / `PR_HEAD` / `HEAD_SHA` を明示代入する（Step 1 の `$PR_NUMBER`・Step 2 の `$BASE` が未定義参照だった）
  - eval に逆方向の回帰ケースを追加（review-triage 追加で comment-polish の「コメント精査」が奪われないかを固定）

## [2.126.0] - 2026-09-15

### Added

- **review-triage（command + skill）を追加**（GitHub issue #235）。PR に既に付いたレビューコメント（bot / 人間）を集め、指摘ごとに
  HEAD のコードで妥当性を確かめて、帰属（this-diff / pre-existing / cross-cutting）と対応（fix now / follow-up / 返信のみ / 要確認）に
  仕分け、`reply-tone-guide.md` に沿った返信の下書きと follow-up の起票文面を出す。投稿・push・修正・起票はしない。
  - 取得は `fetch-pr-context.sh`、文面は `reply-tone-guide.md`、推敲は `closing-flow-guide.md` `## 3` を参照で流用し、複製しない
  - effort 分岐: low / medium はメインで精査、high は「直さない」判定の根拠を開き直す、xhigh / max は独立 opus agent（上限 3 体・判定と推論を渡さない）が反証する
  - blocker: review skill は新規レビュー用の骨組み（worktree 移動・計測 start / t2 / publish・多体 reviewer）で、`--triage` として足すと手順の大半を分岐で飛ばすうえ、計測ファイルが publish-guard に拾われる
  - fallback: review-triage が無い環境では、review の締めフロー 3（投稿コメントのドラフト生成）で受けた指摘への返信を下書きし、仕分けは手で行う

## [2.125.0] - 2026-09-15

### Added

- **self-review の publish 脱落をその場で鳴らす PreToolUse 経路を publish-guard に追加**（GitHub issue #232）。
  他 skill（feature-dev 等）が self-review を回して同じターンのまま次のフェーズへ進むと、Stop 経路はターン終端でしか
  鳴らず、気づいたときには duration が欠測（10 分超）に倒れていた。
  - self-review の打点ファイルに `t2` があり `pub` が無い状態で Edit / Write / MultiEdit / NotebookEdit / Skill / Agent / Task を
    呼ぶと、1 回だけ additionalContext で publish と定型レポートを促す。Stop 経路と `nag` を共有し、重ねて鳴らさない
  - Bash は対象外（publish 自体が Bash）。review（`-prN` 付きの打点）は t2 と publish の間に締めフロー（Skill で writing-polish）があるので対象外
  - matcher が評価されない環境に備え、`tool_name` を自己判定する。取れなければ従来の Stop 経路
  - 回帰テスト 7 本（黙る条件: Bash / t2 前 / publish 後 / 打点ファイルなし / review の打点）

### Changed

- **`mark t2` の出力に、レポートを Step 6 の定型で出したかの確認を追加**（#232）。オーケストレーター側の独自要約に置き換わった実例があった
- **self-review Step 6 冒頭に「他 skill からオーケストレーションされても定型と publish は省かない」を明記**（#232）。`--embed` の有無を問わない

## [2.124.0] - 2026-09-15

### Added

- **comment-polish がコメント内の Markdown 太字（`**...**`）を除去する**（GitHub issue #231）。コードコメントは
  レンダリングされず記号がそのまま残るが、校正の対象に入っていなかった。
  - `detect-external-ids.sh` に `--markdown` を追加し、追加コメント行の太字を `kind: "markdown"` で拾う。
    comment-polish は常に付ける。出力の各行に `kind`（`id` / `markdown`）を足した
  - JSDoc の `/**` `*/`・指数演算子（`a ** b` / `2**3`）・`**kwargs`・md 系ファイルは検出しない
  - 一覧のラベルに `[装飾]` を追加。2 観点とは別の表記の扱いで、記号だけを落とし語句は残す
  - commit 前 hook（external-id-reminder）には載せていない。本 repo の追加コメントに太字が多く（直近 80 コミットで 299 件）、鳴りっぱなしになるため
  - 回帰テスト 8 本

## [2.123.0] - 2026-09-14

### Added

- **retro の判定保留行に「あと N 件で判定可能」を出す**（GitHub issue #230）。`--min-plugin-version` で
  版を絞ると、⚠️ のサンプル下限（反証・真の空振り 10 / meta 8 / skeptic 15）に届かず保留が主要な
  出力になるが、件数が無く読み直す時期が決まらなかった。
  - N は「下限 − 層の分母」。届いた時点で閾値を超えているとは限らない（判定が「できる」であって「鳴る」ではない）
  - `--json` に `pending`（signal / layer / numer / denom / min_n / remaining）を追加。テキストの 1 シグナル 2 層切りに依存せず全層を出す
  - `--since` / `--last` / `--min-plugin-version` で絞った実行では、保留行の「累計では」を「絞り込んだ集計全体でも」に変える
  - 下限の値そのものは変えていない（決めること 1 は保留。実測で供給レートが 2 マシン分あり、窓でも数日で下限に届いた）
  - 回帰テスト 3 本

## [2.122.1] - 2026-09-13

### Changed

- **detect-external-ids.sh / detect_external_ids.py の変異テスト耐性を強化**（GitHub issue #229）。
  mutation-nightly の生存変異を潰す CLI 回帰テストを追加した（挙動は不変）:
  - 削除行（先頭 -）の Linear ID を拾わない（追加行のみ対象）テスト
  - base 未指定・origin/HEAD 不在時に BASE を main へフォールバックして diff を取るテスト
  - `ensure_ascii=False`（検出対象は ASCII のみで出力不変）と external-id-reminder.sh の
    防御的二重確認（RC=1 ⟺ 出力非空で相関）の等価変異に `# mutation-ok` を付与

## [2.122.0] - 2026-09-12

### Added

- **comment-polish スキルを新設**（コメント精査の「適用」担当）。diff で追加・変更したコード内コメントを
  2 観点（読み手に必要な情報か / 冗長表現の排除。正本 `.claude-plugin/lib/comment-rule.md`）で推敲し、
  git 外の参照 ID（Linear Issue ID / Linear URL）を除去する。self-review の B 系統が提案で止まっていたのに対し、
  承認を得て Edit で適用するところまでを担う。単独起動（AskUserQuestion）と self-review からの `--embed` 全件適用の両経路。
  設計: `.claude/designs/20260912-e2e-verify-comment-polish-pr-flow.md` (B)。
- **`scripts/detect-external-ids.sh`（+ `lib/detect_external_ids.py`）を追加**。diff の追加コメント行から
  git 外参照 ID を決定的に検出する（JSON Lines / exit 1=検出あり）。既定は Linear ID + Linear URL。
  GitHub `#N` は本 repo 実測で 759/759 が正当な why 参照（100% 偽陽性）だったため既定から外し、`--github` で opt-in。
- **commit 前 hook `external-id-reminder.sh`（PreToolUse: git commit）を追加**。staged なコメントに git 外 ID が
  残っていたら非ブロッキングで通知する（ブロックしない。除去は comment-polish が人間承認で行う）。`safe_hook_input` で
  git commit を自己判定する二重ゲート。

### Changed

- **self-review Step 7 にコメント推敲（B 系統）の適用を組み込み**。「すべて修正」「BLOCKER/CRITICAL のみ」を選んだ回は、
  指摘修正後に `code-review:comment-polish --embed --from-findings <path>` を呼んで B 系統提案を全件適用する
  （「このまま」は適用しない）。Step 6 の見出しを「Step 7 で修正を選ぶと comment-polish が適用する」に更新。

## [2.121.0] - 2026-09-11

### Added

- **retro に `--min-plugin-version <版>` を足した — 打ち手の効果を版で絞って読む**（GitHub issue #210）。
  回復の判定基準（真の空振り率 20% 未満）が累計で評価されるため、打ち手より前の崩壊期の回が
  分母に残り続け、率が構造的に下がらなかった（opus-4-8 は 9/30。20% 未満には 46 件以上要る）。
  - 指定した版以上で publish された回だけを集計する（数値比較。`2.10` は `2.10.0` と同じ）。
    `plugin_version` を持たない回は推測で入れず除外し、除外件数を「集計」行と `provenance.filters` に出す
  - `--last` は版で絞った後に掛かるようにした（先に掛けると N 件に満たない）
  - 数字とドット以外の版指定は exit 2（`v2.10.0` / `latest` を 0 に丸めると全件が残る）
  - 真の空振り率の ⚠️ は、絞っていない集計では「回復は打ち手を入れた版以降に絞って読む」を添え、
    絞った集計では絞り込み条件を名乗る
  - **直近 N 件の窓は採らなかった** — retro 冒頭の層別の原則「版で切り、日付では切らない」と、
    #210 で「データに合わせて定義を動かして基準を通す」を却下した判断に反する
  - 回帰テスト 6 本

## [2.120.1] - 2026-09-11

### Fixed

- **`agents-mismatch` の回に隠れていた一括発行違反を数える**（GitHub issue #220）。retro は自己申告の
  体数が機械計測と食い違った回を「期待 wave 数を作れない」として分母からも分子からも外していたが、
  実測で `[1×14]`（14 体を全部別メッセージで発行）と `[1,1,1,1,6,6,1,6]` という最悪の逐次発行 2 件が
  そこに隠れていた。
  - 全層が起動した場合の期待本数（`MAX_EXPECTED_WAVES` = 7）を `lib/wave_expect.py` に置き、
    `agents-mismatch` の回でもこれを超えたら違反と確定する。上限以下の回は従来どおり抑止
  - 当初案の「`verdict: serial` を数える」は採らなかった — 単独 wave の連続だけで決まり期待本数を
    見ないので、体数の少ない正当な構成を拾う余地がある
  - 実データ（gist 集約 + ローカル n=226 / retro を `yukis-MacBook-Pro-2023` で実行）では 2 件が抑止から
    違反へ移る（判定成立 42 → 44 / 違反 9 → 11 / 抑止 5 → 3）
  - 回帰テスト 4 本（上限超過で確定 / ちょうど上限は抑止 / `waves_effective` で比べる / 上限値と式の一致）

## [2.120.0] - 2026-09-11

### Added

- **計測結果にマシン ID と plugin 版を必須化した**。issue コメントに貼られた再集計の数字が食い違っても
  （実測: #220 の判定成立が 51 件 / 42 件）、どのマシン・どの版で測ったかを payload からもコメントからも
  復元できなかった。
  - publish が `machine_id`（`hostname -s`。gist 集約のファイル名と同じ値）と `plugin_version`
    （スクリプト自身の `plugin.json`）を注入する。呼び出し側の値は上書き。取れなければ `null` + gap
    `machine-id` / `plugin-version`（fail-fast にしない）
  - `plugin_version` で**配布ラグの交絡を外せる**（#220 が「版マーカーを持たない打ち手なので交絡が残る」と
    留保していた点）
  - retro は出力の先頭に「集計」行（retro の版 @ マシン）と「マシン / 版」行（母集団のマシン × plugin 版の
    件数）を常に出す。`--json` は `provenance`。0 件の回も出す
  - `orchestration-measurement.md ## 18` に「計測結果を引用するときはこの 2 行を必ず含める」を追記
  - 古いイベントは `未記録` に置く（日付やファイル名から推測して埋めない）
  - 回帰テスト 12 本（publish 6 / retro 6）。変更行の変異 15 個はテスト追加後に全件殺した

## [2.119.2] - 2026-09-11

### Fixed

- **`recall_skeptic.skip_reason` の書き忘れを publish が `surface` から導出する**（GitHub issue #222）。
  `measurement_gaps` の欠測 3 位（`payload:recall_skeptic.skip_reason` 9 件・すべて self-review）で、
  **9 件とも `surface=false`**。2.119.1 は SKILL の書き方を直す経路だけで、その後も同型が出うる
  （9 回破られて if で判定できる ＝ `docs/rule-placement.md` の昇格基準に該当）。
  - `fired=false` かつ `skip_reason` が無く、`surface` が厳密に `false` の回だけ `no-surface` を入れる
    （`## 16` の対応表は `surface=false` を最初に評価するので、申告されるべき値と一致する）
  - **gap は消さない**（案 A）。「gap あり かつ 値あり」が導出由来の印になり、書き忘れ率は引き続き測れる
  - `surface=true` / `surface` 欠落の回、他の層、申告済みの値は触らない（#132「黙って正規化しない」）
  - 回帰テスト 5 本（導出 + gap 維持 / surface=true / surface 欠落 / 申告値を上書きしない / 他の層）

## [2.119.1] - 2026-09-10

### Fixed

- **`recall_skeptic.skip_reason` の surface=false 時の値を明示した**。payload 契約（orchestration-measurement.md
  `## 16`）は `no-surface` を語彙に持ち publish スクリプトも受け付けるのに、条件→値の対応が書かれておらず、
  両 SKILL の report テンプレートが「非該当（surface なし）」とだけ表記していた。オーケストレーターが
  「非該当＝skip ではない」と読んで `skip_reason` を `null` にし、`payload:recall_skeptic.skip_reason` gap に
  落ちる実測が 1 件（surface=false でも `fired=false` なら理由フィールドは埋める必要がある）。正本に
  条件→値のマッピング（surface=false → `no-surface`）を明記し、両 SKILL の report テンプレートに payload 値を橋渡しした。
  publish スクリプトの語彙・検証は変更なし（元から `no-surface` を受け付ける）

## [2.119.0] - 2026-09-07

### Added

- **一括発行の「発行直前チェックポイント」を規約に入れた**（GitHub issue #220 候補 1）。
  一括発行の直前には既に「1 回だけやるステップ」がある（reviewer 層は `agent_ctx_file` の
  書き出し / 他の層は `review-timing.sh mark` の打点）ので、そこへ **この wave に出す
  Agent call を列挙してから発行に移る**を紐づけた。新しいステップも新しい bash も増やしていない。
  - **列挙するのは Phase 0 で確定済みの構成**（reviewer 全行 + 相乗りする skeptic + specialist）で、
    **wave 本数の自己申告ではない**（#135 で外した案。破った自覚を前提にするので「1」へ潰れる）
  - **列挙より後に足したくなった観点は同じ層へ後追い発行しない** — 次の wave へ回すか、
    列挙をやり直して 1 メッセージで出し直す。実測の違反 7 件中 6 件がこの「後から足す」型
  - 実測（gist 集約 n=215 / 判定成立 33 件）: 本物の違反 **7 件（21%）**。検知は #172 / #192 /
    #200 / #216 の 4 回直したが、**違反そのものを減らす打ち手は一度も入っていなかった**。
    publish 時の `wave-split` WARN（v2.91.0）より後にも 3 件出ており、事後の警告は次の回に効いていない
  - **判定基準（先に決めた / 撤去条件つき）**: 判定成立 10 件以上で違反率が 10% を下回ること。
    下回らなければ撤去する。根拠・却下した代替（PreToolUse hook / 自己申告 / `serial` 判定）は
    `design-notes/orchestration-rationale.md`
  - 正本は `orchestration-guide.md ## 0`。両 SKILL は explorer 発行と reviewer 発行の
    既存 bullet に紐づけた（**行を増やしていない** — review/SKILL.md は skill-size 上限超過中）

## [2.118.0] - 2026-09-07

### Changed

- **真の空振り ⚠️ の処方を内訳で分岐させた**（GitHub issue #210）。率（報告 0 かつ推奨 0 /
  回復サイン 20% 未満）は**据え置き**で、動かしたのは打ち手の指し先だけ。
  - 検出 0 が主 → 「実行世代を見直す」（recall の問題）
  - 閾値未満のみが主 → 「閾値と付録の方針」を指し、**世代を上げても同じ結果になりうる**と明示。
    従来はこの層にも「実行世代を見直す」と出ており、実測 9 件中 7 件で是正先が誤っていた
  - 同数・判定不能 → 打ち手を 1 つに絞らない（推測で片方へ倒さない）
  - **率の分母を「検出 0」だけに絞る案は採らなかった**: 基準（20% 未満）は満たせるが、
    データに合わせて定義を動かして基準を通す形になり、#217 で閾値の層別調整を却下したのと同型

## [2.117.0] - 2026-09-07

### Added

- **真の空振りの内訳を「検出 0」と「検出はあったが全部閾値未満」に割った**（GitHub issue #210）。
  表・⚠️ シグナル・`--json`（`true_silent_split`）の 3 箇所に出す。**打ち手が違う**ため —
  前者は reviewer が何も見つけていない（recall の問題）、後者は見つけたものが
  `## below-threshold` に件数だけ返り、報告にも付録にも出ない（閾値と付録の方針の問題。
  付録の対象は「reviewer が列挙した指摘」だけという契約 / `scoring-guide.md`）。
  - 実測（opus-4-8 / n=21）: **真の空振り 9 件のうち検出 0 は 2 件だけ**で、残り 7 件は MINOR を
    2〜6 件見つけていた。4.8 は検出が空なのではなく検出の 88%（111/127）を MINOR に置いており、
    閾値 MAJOR の下では設計どおり報告 0 になる（opus-5 は 67%）
  - `pre_adjust_counts` を持たない回・語彙違反の回は `unknown` に置く（0 に丸めると
    「検出が無かった」に化ける）
  - **#210 の回復サイン「20% 未満」がどちらの改善を求めているのかは、この内訳を見てから決める**。
    `triage-guide.md ### 5.2` に「世代を上げる」以外の打ち手があることを記録した

## [2.116.0] - 2026-09-07

### Changed

- **体数 vs fleet の相関を ⚠️ から外し、表と注記に降格した**（GitHub issue #217）。この ⚠️ は
  「`## 7` の『体数と fleet は無相関』を再監視せよ」というトリガーで、3 回鳴って 3 回とも
  調べ切った（tier 交絡 = #151 / 世代・effort・wave 数の統制 = #217 / synthesis の減算 = #217）。
  **どれでも消えない＝この指標から次に調べる先が無い**ので、鳴らし続ける方が「⚠️ が出たときだけ
  行動する」契約を壊す。計測と表示は続ける（高い層は「高い（既知 / #217）」と表示し、注記で
  どの層が高いかを名指しする）。再開の条件は指標ではなく #190 の A/B
- **相関の層別キーを `size_tier` から `size_tier × 世代` に変えた**（同 issue）。tier 中央値表は
  `with_gen` なのに相関だけ tier 単独で、同じ ⚠️ の中で粒度が混ざっていた。`--json` の
  `agents_fleet_by_tier` も層別キーになる
- **`triage-guide.md ## 7` の事実主張を差し替えた**: 「体数と `duration_fleet_min` は無相関」
  （review 13 件・medium 帯のみ）は n=213 では成り立たない（medium/unrecorded 0.16 /
  large/unrecorded 0.67 / small/opus-4-8 0.69）。**規範は残すが根拠を組み替えた** — 相関は因果では
  なく、体数削減は recall を削る（`## 5.2` の実測: 報告 0 件率 42% → 91%）。採らなかった案
  （層ごとの水準 / 偏相関での判定）は `design-notes/triage-rationale.md` に記録した

## [2.115.0] - 2026-09-06

### Added

- **`publish-guard.sh`（Stop hook）**: `review-timing.sh start` の打点ファイルが「t0 あり・pub なし」の
  ままターンが終わったら 1 回だけ鳴らす（GitHub issue #219）。SKILL.md 側の `publish-pending` ガードは
  SKILL.md が読まれた回にしか効かず、記憶で手順を再現した回は `mark t2` も publish も落ちて計測に
  「起きたこと」すら残らない。判定はファイルの行を見るだけなので hook に置く（決定的 hook > LLM 判定）。
  打点ファイルごとに `nag` 行で 1 回に抑え、`pub` があれば黙る。テスト 7 本（`test_code_review_hooks.py`）

### Fixed

- **同名 command の本文に SKILL.md への Read 誘導を置いた**（GitHub issue #219）。command 名と skill 名が
  同名だと `Skill plugin:name` で呼んでも**注入されるのは command 本文**で、SKILL.md には到達しない
  （#206 の本文版）。本文が「X スキルを使って」だけだと model は記憶で手順を再現するか cache を
  `ls | head -1` で掴む — 実測（2026-09-06）では辞書順で旧版を掴み、publish まで丸ごと落ちた。
  `${CLAUDE_PLUGIN_ROOT}` が展開されていない場合の解決先（`installed_plugins.json` の `installPath`）も
  本文に書いた。`validate_plugin_quality.py` の `skill-hop-cmd` が error で強制する。対象: `review` / `self-review`

## [2.114.0] - 2026-09-06

### Added

- **`review-retro.sh` が synthesis の支配率（`duration_synthesis_min` ÷ `duration_fleet_min`）を出す**
  （GitHub issue #218）。`## 14` は「支配的ならメイン側、そうでなければ wave 側」を判断基準として
  書いていたのに、retro は区間の中央値 1 行しか出しておらず、fleet 92 分中 40 分が synthesis だった
  回（他リポジトリの 1 回）が見えなかった。#209 / #214 と同型の「判断基準が doc にあって機械層に無い」形。
  - 分布（中央値 / 75% 点 / 最大 / 30% 以上の件数）・世代別の表・支配的だった回の上位 5 件・
    打ち手の出し分け 1 行を本文に出す。`--json` は `synthesis_dominance`
  - ⚠️: 30% 以上の回が 10% 以上の層で鳴る（`layered_signal` / 下限 10）。**閾値は実データから決めた**
    （n=71: 中央値 5% / 75% 点 15% / 90% 点 35% → 30 は 90% 点付近で 9 件が該当）。初回から
    `unrecorded` 層で鳴るが、#218 が「外れ値の領域」と呼んだ回そのものなので偽陽性ではない
  - synthesis が fleet を超えた回（内数の契約に反する打点の矛盾）は母数から外して件数だけ出す

## [2.113.0] - 2026-09-06

### Added

- **`recall_skeptic.launch` — skeptic の起動経路（`rider` = reviewer wave に相乗り / `fallback` = reviewer
  完了後の単独 1 体）を payload に自己申告する**（GitHub issue #216）。期待 wave 本数の skeptic 控除は
  この値だけで決め、`wave_sizes` の位置ヒューリスティック（`skeptic_tail_solo`）は申告の無い旧イベント
  専用に降格した。
  - 契機: 同じ層構成（reviewer → skeptic fallback → 反証）でも**反証 wave の体数で判定が反転していた** —
    実測 09-06 の `[3,1,3]` は末尾が 3 体なので控除されず違反、対照の `[4,11,4,1]` は反証が単独で
    終わったので控除。#200 が救った `[2,5,1,1]` も反証がたまたま 1 体だったから通った形
  - 語彙は `publish-review-event.sh` が検証し語彙外は落とす（`skip_reason` と同型。`null` は語彙外ではない）。
    `fired=true` で申告が無い回は `payload:recall_skeptic.launch` gap で可視化し、集計は位置判定に落ちる
    （retro の是正ヒントもこの gap 専用に持つ）
  - 自己申告を採る根拠: 起動経路は**違反の自覚と無関係な事実**なので、wave 本数の自己申告を退けた理由
    （`design-notes/orchestration-rationale.md`）がここには当たらない
  - 値の決め方は両 SKILL の相乗り / fallback 段落・`triage-dynamic-gates.md ## 8.5`・`## 16` のテンプレートに書いた

## [2.112.1] - 2026-09-05

### Fixed

- **同名 command の description に `トリガー:` を複製した**（GitHub issue #206）。command 名と skill 名が
  同名だと、スキル選択の一覧に載るのは `commands/*.md` の description だけで **`SKILL.md` 側は
  router に届かない**。`トリガー:` 必須の規約は SKILL.md にだけ掛かっていたので、字面は通るが
  ルーティングには効いていなかった。対象: `review` / `self-review`。
  - **移動ではなく複製**（SKILL.md 側は残す） — `check_router_trigger_drift` が SKILL.md の
    `トリガー:` を入力にしており、移動するとその機械ガードが沈黙する
  - 引用符なしの description に `トリガー:` を足すと YAML の `key: value` と解釈されて frontmatter が
    壊れるので、二重引用符で囲んだ（既存の書式に揃えた）
  - `validate_plugin_quality.py` が同名ペアの commands 側にも `トリガー:` 必須を error で強制する
    （`[trigger-cmd]`）

## [2.112.0] - 2026-09-05

### Added

- **付録（真の空振り）を世代で層別し、真の空振り率を ⚠️ に載せた**（GitHub issue #214）。#210 の
  判定基準「preMAJ 中央値 1 以上 かつ 真の空振り率 20% 未満」のうち、後者だけが機械化されて
  いなかった（表にも出ず、読み手が引き算していた）。#209 の趣旨どおり、**表に出ていても鳴らな
  ければ行動につながらない**。
  - **真の空振り = 報告 0 件かつ付録推奨 0**（#168 の「付録に救われた回は空振りではない」を
    差し引いた値）。`報告 0 件率` は救われた回を含む粗い代理で、こちらが本命
  - 世代が 2 種以上あるときだけ表を割る（`with_gen` と同じ方針）。`--json` に `appendix_by_gen`
  - ⚠️ は #209 の `layered_signal` に乗せた。閾値 20 は #210 本文が「回復のサイン」として先に
    固定した値、下限 10 は反証の不発と同じ。**実測（gist 集約 n=183）で新たに鳴るのは
    opus-4-8 の 1 層だけ**（43% = 9/21。他は下限未満）— 初回から鳴りっぱなしにはならない
  - `orchestration-measurement.md ## 18` に真の空振り率の定義を追記（`## 16` は触っていない）
  - これで #210 の判定基準 2 つが両方 ⚠️ で機械化され、「回復した」を表を読まずに検出できる

## [2.111.0] - 2026-09-05

### Added

- **報告件数 4 フィールドの欠測を publish が検出する**（GitHub issue #215）。`below_threshold_counts` /
  `appendix` / `findings_class` は fail-fast で検証しているのに、**歩留まり・報告 0 件率・真の空振り・
  `findings_class` 突合のすべての分子であるこの 4 つだけ検証が無かった**。1 つでも欠けると
  `payload:report_counts.missing` を立てて stderr に WARN を出す。**fail-fast にしない**（#203 と
  同じ判断 — 止めるとその回の計測が丸ごと消える）。**0 件は欠測ではない**。
  - 実測（gist 集約 n=183）: 欠測 7 件のうち **4 件は現行版**で、LLM がテンプレートを埋め落としている。
    retro の注記が全部「旧版の payload」と説明していたのは誤帰属
  - 欠測で `findings_class` の突合をスキップした事実も同じ識別子で残る（従来は無音）
  - `## 16` の表に「4 つとも必須で 0 件でも省かない」を明記（`below_threshold_counts` と同じ文言）

### Changed

- **報告 0 件率の注記を「旧版」と「現行版の埋め落とし」に分けた**（#215）。除外は正しいが説明が
  誤っていた。現行版の埋め落とし（publish が gap を立てた回）は**サンプルの損失**で、増えるなら
  SKILL 側のテンプレートを直す根拠になる
- **報告 0 件率テーブルも、全件除外で 0 行になったとき注記を出す**（#212 / #213 と同じ穴の
  4 箇所目）。ガードの内側に注記を置くと、除外した結果 0 行になった回は注記ごと消える
- テストの既定 payload（`BASE_PAYLOAD`）に報告件数 4 つを足して契約準拠にした

## [2.110.1] - 2026-09-05

### Fixed

- **検出 → 報告の内訳（#146）にも報告件数欠測のゲートを足した**（GitHub issue #213）。#212 が
  歩留まりと真の空振りの 2 箇所に入れたのと**同型の穴の 3 箇所目**で、同じ 4 フィールドを
  `or 0` で読む箇所はこれが最後。`post` が 0 に化けると `written − post` が全部 `dropped` に
  計上され、**申告していないだけの回が「本文を書いてから捨てた 100%」になる**。
  - 実測（別マシンの gist 集約 n=183）: `mixed` 世代の行がこのアーティファクト**だけ**で
    構成されていた（`本文を書いてから捨てた: 1 件（100.0%）`）。修正後は行ごと消える
  - **隣り合う 2 表の同一層の n が揃った**。#191 のセルフレビューが「同じ粒度にする」と決めた
    歩留まりと内訳が、opus-4-8 で n=21 と n=23 に割れていた（差の 2 件がちょうど欠測の回）。
    回帰テストで一致を表明した
  - 除外件数は出力に残し、**全件除外で 0 行になった回も通知を出す**（#212 のコメントが踏んだ
    「ガードの内側に置くと通知ごと消える」を繰り返さない）

## [2.110.0] - 2026-09-05

### Added

- **Phase 0 で踏み下げ世代を検出したら警告する**（GitHub issue #210 候補 1a）。`triage-signals.sh`
  が `models=` を出すのと同じ場所で、実行世代が **4 系**（`claude-opus-4-8` 等）なら stderr に
  `WARN: ⚠️ 世代:` を 1 行出す。**中止も確認も入れていない** — 回すかどうかは依然として
  利用者の判断で、警告は「81% が報告 0 件になる世代で回す」というコストを選択の瞬間に
  見えるようにするだけ。オーケストレーターはその 1 行を Phase 0 のレポート冒頭に転記する
  （publish の `⚠️ 計測:` と同じ慣例）。
  - **述語は「ベースラインと違う」ではなく 4 系世代。** 「5 系でない」にすると、より新しい
    世代（`fable-5-1` 等）で回した回まで鳴る。混在（`混在（A/B）`）は現在どちらで走っているか
    決められないので鳴らさない。5 系が踏み下げになる日が来たら**黙る側に倒れる**（誤爆しない・
    保守は `case` の 1 パターン）
  - **根拠は #212 の欠測ゲート後の数字**（別マシンの gist 集約 n=183 / 2026-09-05）:
    opus-4-8 で報告 0 件率 **81%**（17/21）・真の空振り **43%**（9/21）・`pre_adjust` MAJOR
    中央値 **0**。計測アーティファクトの寄与は 1 件で、看板の数字は生き残った
  - **不発率は世代の指標にしない**（`unrecorded` は preMAJ 9 でも不発、opus-5 は preMAJ 0 でも
    発火）。警告文に載せるのは preMAJ 中央値と真の空振り率だけ
  - SKILL 本文は触っていない（review/SKILL.md は本文 505 行で skill-size の上限超過）。
    規則の正本は `triage-guide.md` `### 5.2`（SSoT pin の source ではないので打ち直し不要）

## [2.109.1] - 2026-09-04

### Fixed

- **報告件数フィールドの欠測が「報告 0」として集計に入っていた**（GitHub issue #212）。
  `blocker_count` / `critical_count` / `major_count` / `minor_count` を 1 つも持たない回が、
  歩留まりと真の空振りの分子に 0 として計上されていた。**#203 が `pre_adjust_counts` の
  語彙違反について同じ理由で母集団から外したのと同型の穴**で、そちらのコメントが失敗の形を
  そのまま書いている（実数が 0 として分子に入り歩留まりを下振れさせる）。
  - **歩留まり**（`if v:` が `None` を飛ばす）は**ローカルで 3/43 件発火していた**。
    実害の実例: このリポジトリで唯一の opus-4-8 サンプルが、報告件数フィールドを持たない
    だけで **`検出 9 → 報告 0（0.0%）`** として表に出ていた。#210 が「踏み下げた世代で検出が
    死んでいる」と読む材料に、計測アーティファクトが混ざっていたことになる
  - **真の空振り**（`or 0` で欠測が 0 に化ける）は `apx_silent` の分子で、**#210 の看板の
    数字（真の空振り 44%）がこの上に乗っている**。ローカルでは `appendix` を持つ回が 2 件
    しかなくどちらも報告件数を持つため未発火だが、#210 の母集団は別マシンにある
  - 報告 0 件率のテーブル（`all(v is None)` でゲート済み）だけが正しく、**3 箇所のうち
    2 箇所が素通り**という非対称だった
  - **除外した事実は出力に残す**（`zero_missing` と同じ流儀）。黙って外すと母数が減った
    理由が読めなくなる。**全件除外で 0 行になった回も通知を出す** — ガードの内側に置くと
    通知ごと消えて「該当なし」と読まれ、直そうとしている誤読の同型になる
  - **本当に 0 件の回は従来どおり数える**（非退行をテストで表明した）。一緒に落とすと
    recall が落ちた回まで母集団から消えて「歩留まりは健全」に見える

## [2.109.0] - 2026-09-03

### Changed

- **⚠️ シグナルの発火判定を世代の層ごとに行う**（GitHub issue #209）。表は #191 で世代別に
  なったが**判定だけ累計のまま**で、母集団の違う層を平均する形が残っていた。実測では
  反証レイヤーの不発が opus-4-8 で 78% あったのに、累計 43% では閾値の 50 に届かず、
  **9 日 18 レビューの検出崩壊が一度もシグナルに載らなかった**。対象は 3 つ
  （反証レイヤーの不発 / meta の起動ゼロと価値率 / skeptic の価値率）。
  - **閾値を超えた層が 1 つも無ければ累計で評価する。** どの層も下限に届かない期間は
    珍しくなく（既定母集団はまさにその状態）、層別だけにすると**いま鳴っている行が消えて
    「該当なし」と読まれる** — #209 が直そうとした失敗を裏返しで再生産することになる
  - **分岐を「判定できた層の有無」で切らない。** 判定できた層が健全なだけのとき、
    下限に届かない層が崩れていても行が 1 本も出なくなる。このリポジトリでは実際に到達する
    経路で、`unrecorded` 層は現行版が必ず世代を記録するため増えず、伸びるのは最新世代だけ
  - **累計で判定した回は理由を行に添える**（「層別では判定不能 — 最大層 X の分母 N・下限 M」
    または「層別では X が下限に達したが閾値に届かない」）。黙ると層別が効いていると読まれる。
    **分母はシグナルごとに違う**ので注記も同じ関数から取り直す（skeptic の分母は起動回数で
    あって母集団ではない）
  - **下限に届かないが閾値を超えている層は「計測の健全性」に判定の保留として出す。**
    ⚠️ には出さない（下限未満は「まだ行動しない」という判断そのもの）が、黙ると
    「該当なし」と読まれる。**保留にも下限を置く**（単発点灯の防止 / `GAP_MIN_N` と同じ流儀。
    置かないと n=1 の層が毎回 3 本並んだ）
  - `by_gen` に `valuable` を足した（価値率を層別するのに要る）

- **#150 の撤去条件を厳密化した**（#209 と同じ「累計で読むと誤る」の是正）。旧記述は
  「**次の** review サンプルで構成比が下がらなければ戻す」で、**n=1 で規約を撤去できる文面**
  だった。同じ doc が「1 件でも点灯する条件を混ぜると ⚠️ が常時点灯して契約が壊れる」と
  書いているのと食い違う。撤去は ①同一層（`calib` × 世代）内の review サンプルが 5 件
  ②その層で下流の `miscategorized` 構成比が下がっていない ③同じ層で上流も下がっている、の
  3 つを**すべて**満たしたときに限る。
  - **判定は構成比で行い、件数の増減を根拠にしない。** 件数は層の n に依存する
    （実測: 上流の降格は 23 件 → 8 件と**減った**が、`miscategorized` 構成比は 58〜64% →
    88% と**上がっている**。件数で読むと結論が逆になる）
  - **判定不能のときは撤去しない**（「効いていない」ではなく「まだ測れていない」）。
    このリポジトリ単独では review 側のサンプルが構造的に増えないので、`--logs` での
    合算が唯一の解決経路であることも併記した

### Fixed

- **新規テストクラスが基底の 52 本を再実行していた**。`RetroTest` は自前のテストを持つので、
  そこを継承すると子の名前でもう一度走る（同ファイルの `TranscriptFixture` が記録している
  失敗と同型）。fixture だけを持つ `RetroFixture` を切り出し、新規 2 クラスをそちらへ寄せた。
  **既存 6 クラスは同じ形のまま**なので別途対応が要る

## [2.108.0] - 2026-09-03

### Added

- **Phase 0 に実行世代を出す**（GitHub issue #210 の一部）。`triage-signals.sh` の `## meta` に
  `models=` を 1 行足す。踏み下げた世代で回した回は検出が落ちるが（実測: opus-4-8 の
  18 レビューで真の空振り 44% / `pre_adjust` MAJOR 中央値 0）、**それが分かるのは publish 後の
  集計まで待たないといけなかった**。回す前に見えれば、そのレビューにコストを払うかを人が決められる。
  - **警告も中止もしない。** 出すのは事実だけで、どう扱うか（踏み下げた世代で回さない /
    規約を世代で分岐する / 観測を続ける）は **#210 が明示的に利用者側へ残した判断**。
    したがって **#210 は open のまま残す**
  - **`models=` は agent へ渡さない。** 世代を伝えるとレビュー挙動が変わりうるので、
    `## meta` の他のキーとは扱いが違う（SKILL の表に明記した）
  - **`sub` 側は出さない。** Phase 0 では fleet がまだ起動していないので、値が入るのは
    **前回の fleet の世代**であって、これから起動する世代ではない
  - 混在セッションは単一世代に倒さず `混在（A/B）` と出す（#169）
  - **誤値を出さないための縮退が 3 段**（`## 13.1`「縮退先は欠測であって誤値ではない」）。
    ①セッション id が無い ②その id の transcript を引けない ③main 側の実モデル名が
    1 つも引けない — どれも**行ごと出さない**。特に②は **`--session` を省いて `ls -t` の
    最新に倒さない**（同一リポジトリで並行セッションがあると他セッションの世代を出す）
  - 実行コストは transcript 1 本の走査で 0.06 秒（Phase 0 全体で 0.31 秒）
  - 規則の正本は `triage-guide.md` `### 5.2`。**`orchestration-measurement.md ## 16` は
    触っていない** — Phase 0 の表示は payload 契約ではなく、触ると SSoT pin 2 本の
    打ち直しになるため

### Fixed

- `triage-signals.sh` で `CLAUDE_CODE_SESSION_ID` を素で展開していた箇所を既定値つきに直した。
  `set -u` 下では未設定時に unbound variable になり、手前のガードが唯一の防壁になっていた

## [2.107.0] - 2026-09-03

### Added

- **fleet 区間が agent の起動スパンを覆えていない回を欠測に倒す**（GitHub issue #207）。
  `dispatch.span_sec` は transcript 由来の実測（**agent の起動時刻の幅**。issue 本文の
  「最後の終了まで」は実装と食い違うので doc 側は実装に合わせた）なので自己申告ではなく、
  覆えていない回は t1 か t2 の打点が区間の外にある。**汚染は欠測ではなく「もっともらしい
  小さい値」として入る**ので、0 のまま中央値と相関の分母に混ざっていた。
  - 判定は**窓が `since-t0` の回だけ**（`session` は起点に下限が無く、`since-t0-late` は
    締めのあとに起動した agent が窓へ入るので、スパンが区間を超えるのが正常）
  - **丸め 1 分ぶんの余裕を見る**（区間の分は秒を 60 で割って切り捨てるので、真に等しい
    回でも最大 59 秒はみ出す）
  - **倒すのは `duration_fleet_min` だけ**。矛盾が示すのは「区間が起動スパンを覆っていない」
    ことだけで、t1 と t2 のどちらが誤っているかは特定できない。t2 を早く打った回では
    triage と explore は正しいので、そこまで倒すと正しい実測を捨てる
  - **集計側にも同じ判定を持たせた** — publish 側のガードはこれから publish する回にしか
    掛からないが、汚染された値はもう集計に入っている（#199 と同じ理由）
  - **副作用**: `review-backfill.sh` は 3 区間から計測窓を再構成するので、倒した回は後付けの
    対象から外れる（もともと窓が壊れている回なので許容する）
- **`agents` の語彙検証**（GitHub issue #208）。`pre_adjust_counts` と対称で、綴り違いは
  黙って 0 として集計される。`agents` は体数中央値・fleet 相関・1 体あたり cache_read の
  **すべての分母**なので、汚染がそのまま全指標を歪める。
  - **契約は 7 キー**で、体数はうち 5 つ。**突合用の体数 allow-list を語彙検証に流用しない**
    — `explorer_waves` は publish 自身が注入するので、5 キーで判定すると**将来のすべての
    publish が偽陽性**になる（実測: ローカルの判定対象 15 件すべてが該当し 100%。7 キー
    契約なら 2 件 ＝ 13%）
  - 体数のキーが 1 つも無い回は `payload:agents.empty`。集計側の `total_agents` が `None` を
    返して黙って母集団から落とすので、**落ちた事実**を残す
- `--json` に `fleet_span`（`judged` / `conflict`）。判定できた回が少ないうちは比率が閾値に
  届かず ⚠️ が出ないので、**出ないことを「該当なし」と読ませない**ために母数を出す

### Fixed

- **`demoted_types` / `inflated_axes` のトップレベル誤置を「欠測」と呼ばなくなった**
  （GitHub issue #208）。埋める側が `## 16` のテンプレートを見て親の外へ書いた回が実測 5 件
  あり、不在判定は親の中しか見ないため**同じ回が「記録漏れ」として集計され、是正先
  （ネストを戻す）が読めなくなっていた**。別識別子で立てて `gap_hint` を分け、不在 gap とは
  排他にする。**値は救わない**（正しい位置へ移さない） — publish が書き換えると埋める側は
  誤りに気づかないまま同じ誤置を続ける（`missing_coverage` の「黙って正規化はしない」に揃えた）
- **誤置の導線を塞いだ**: 両 SKILL の同じ 1 文で `adversarial_verify.inflated_axes` は親付き
  なのに `demoted_types` だけ親無しだった。`below_threshold_counts.demoted_types` に揃え、
  「親オブジェクトの中に置く」を明記した
- **`fleet` が 0 分の回が体数相関の分母から落ちうる境界**（変異テストで検出）。0 分は実測で
  あって欠測ではない。落とすと「速い回」だけが構造的に相関から消える

### Changed

- `orchestration-measurement.md` `## 16` の `measurement_gaps` 語彙一覧に新識別子 5 つを追記し、
  **#211 が残した宿題も同じ行で回収した**（`agents-abandoned` / `agents-nested` が語彙一覧に
  無かった）。payload テンプレートの注意書きと `agents` の契約キーも更新。両 SKILL の
  SSoT pin を打ち直した（差分は pin 2 行のみで巻き込みなし）

## [2.106.0] - 2026-09-03

### Fixed

- **`review-retro.sh` が rc 0 のまま黙って死ぬ経路を 2 本塞いだ**（GitHub issue #211）。
  本体は 1 つの python ヒアドキュメントで、`set -uo pipefail` に `-e` が無く末尾が
  無条件 `exit 0`、しかも top-level の最初の `print` は集計を全部済ませたあとなので、
  **途中で落ちると rc 0 のまま stdout が丸ごと空**になる。「⚠️ が出なかった」が
  「該当なし」と読まれる最悪の壊れ方で、後続の判断がすべてこの出力に乗っている。
  - `gap_denom` が `agents-abandoned` / `agents-nested` に**分母ではなく説明文の str** を
    返しており、`d` と `GAP_MIN_N` の比較で `TypeError`。識別子は publish が
    `dispatch.agents_abandoned` / `agents_nested` が正のときに実際に立てる
  - `demote_rows` が `schema_of(None)` を呼びうり、`AttributeError` が
    except（`TypeError` / `ValueError`）をすり抜けていた。publish は層オブジェクトの
    欠落を `payload:<field>` の gap にして**通す**設計なので、`below_threshold_counts` は
    あるが `adversarial_verify` が無い payload は正規に作られる。`verdict_layers` 側は
    同じ値を isinstance で濾しており、**ここだけが非対称**だった
  - どちらも**このリポジトリの実ログ 43 件では未発火**（地雷であって出血ではない）。
    ただし `agents-abandoned` はセッション再開で試行が捨てられた回を publish した時点で踏む
- **`agents-abandoned` / `agents-nested` を「欠測」として数えるのをやめた**（#211 / #154）。
  publish は `agents` の分解で説明が付いた分を別識別子で載せているだけで、打点漏れでも
  申告の誤りでもない。`wave-split` と同じ理由（#192）で欠測内訳と ⚠️ 判定から外す:
  ①シグナルの文言が「計測マーカー … の**欠測**が」で固定なので呼称が誤りになる
  ②判定に載せると上位 2 件枠を両方占有して**本物の欠測を締め出す**（実測: 両識別子が
  100% で並び `payload:pre_adjust_counts.vocab` の 30% がシグナル欄から消えた）

### Added

- **python ブロックの異常終了を `exit 2` にする**（#211 の期待動作 4 = 個別の型ミスではなく
  「黙って死ぬ」クラスごと塞ぐ）。`exit 2` は既存の「python3 が無い」と同じ
  **実行できなかった＝判定不能**の意味で、新しい契約ではない。**部分出力は保持する**
  （実測: `dispatch.agents` が str の回は 63 行出したあと ⚠️ 欄だけが消えていた）。
  **`||` はヒアドキュメントと同じ物理行に置く** — 改行して `{ }` に展開すると中身が
  本体として食われて構文エラーになる（実際に踏んで `bash -n` が捕捉）。構造テストで固定した
- `--json` に `agents_decomposition`（`abandoned_marker` / `nested_marker`）。欠測内訳から
  外した分を**黙って捨てない**（#192 の `wave_split.marker` と同じ流儀）。人間向けには
  立った回があるときだけ「計測の健全性」に 1 行出す
- 回帰テスト 6 本（`RetroSilentDeathTest`）。**rc を assert しない** — 正常系も例外も
  `exit 0` だったので rc を見るテストは構造上いつも緑になる。印字と traceback の不在で
  生存を見る。修正前の HEAD で 6/6 が落ちることを確認済み。変異 1/1 killed

## [2.105.1] - 2026-09-01

### Fixed

- **`agents_dict` の docstring が変異テストで必ず生存し、CI（`--strict`）を落としていた**。
  `.sh` 内の python ヒアドキュメントは `#` で始まらないため変異ツールの除外に掛からず、
  説明文中に書いた演算子の字面がそのまま書き換えられる。CLAUDE.md Gotchas が比較演算子
  （`>=` / `<=` / `<` / `>`）について警告している当の落とし穴の、**論理演算子版**
  （`or` → `and`）。挙動が変わらないので必ず生存する
  - 演算子の字面を使わない書き方に直し、**同じ穴を次に踏まないための警告を docstring
    自身に書いた**（行内コードに入れても効かない点も明記）

## [2.105.0] - 2026-09-01

### Added

- **反証レイヤーの対象帯の外だった指摘に、指摘単位のマーカーを付けるようにした**
  （GitHub issue #196）。既定 high のゲートは BLOCKER 60-94 / CRITICAL 80-94 限定なので、
  **MAJOR は層が動いた回でも一度も検証されていない**のに、レポート冒頭の
  `反証: 対象 N 件 …` の 1 行だと帯の外にいた指摘まで検証済みに読まれていた。
  指摘を 1 件ずつ採用する経路では冒頭の 1 行は参照されない
  - 記法は `⚠️ 反証未実施（対象帯外）` の本文形式。**`[...]` タグ語彙は増やさない**
    （`[...]` は reviewer 自己申告の系統で、これはオーケストレーターが付ける）
  - **`fired=false` の回には付けない** — 全指摘が対象になり 100% に付くので
    「⚠️ が出たときだけ行動する」契約が壊れる。その回は既存の
    `反証: 未実施（対象帯に該当なし…）` の 1 行が担う（#136）
  - スコアは動かさない（帯の外にいたこと自体は指摘の質の情報ではない）

### Changed

- **反証レイヤーが覆っていない指摘では、採用時の一次ソース確認を load-bearing 判定より
  前に置くようにした**（#196 期待動作 3）。訂正の伝播前ガード（#71）は「load-bearing な
  事実主張」に絞って確認を求めるが、**独立検証を一度も通っていない指摘では
  *どれが load-bearing か* の判定自体が指摘を書いた同じ 1 体の推論に乗っている**。
  実測でこの契約がある状態のまま失敗している（2026-08-25）
- `scoring-guide.md` の「verdict が付いていない指摘は no-op」に、**no-op なのは
  confidence 計算だけで「検証済み」を意味しない**ことを明記した
- **反証ゲートの帯は今は広げない**と判断し、根拠を `design-notes/scoring-rationale.md`
  に記録した（#196 期待動作 2）。不発率のシグナルは既に鳴っており、かつ世代と交絡して
  いる（#191）ため、原因の切り分け前に打ち手を当てない。再検討の条件も併記

## [2.104.0] - 2026-09-01

### Fixed

- **`pre_adjust_counts` の語彙検証が無く、契約外のキーが 0 として集計されていた**
  （GitHub issue #203）。`below_threshold_counts` は 4 severity 必須で `exit 1` するのに、
  **対になる `pre_adjust_counts` は無検証**という非対称。実データに
  `{threshold, pre_major, pre_minor}` と埋めた回があり、`pre_major: 11` ＝ MAJOR 11 件の検出が
  `pre.get("major")` → **0 として計上**されていた。`schema` は publish が無条件に注入するため、
  下流からは「旧版で publish された回」と区別が付かない（層別の原則「フィールドの有無が
  版マーカー」が契約外 payload に対して成立しなくなる）
  - **publish**: 語彙違反に `measurement_gaps` の `payload:pre_adjust_counts.vocab` を立てて
    WARN を出す。**fail-fast にしない** — 止めるとその回の計測が丸ごと消える
    （`agents-mismatch` と同じ判断。`below_threshold_counts` とは意図的に非対称）
  - **retro**: 歩留まり・検出内訳の母集団から外し、除外件数を表に出す（**構造で判定**するので
    publish が gap を立てる前に焼かれた回にも効く）。`gap_hint` は `payload:` の既定
    （記述漏れ）ではなく語彙違反の是正先を返す
  - **負の `本文を書いた` に百分率を出さないようにした**。`pct(-10, -10)` は 100.0% を返すが
    負の分母に対する百分率は意味を持たない。負値そのものは残す（0 に丸めると「捨てていない」と
    読める）。語彙違反を母集団から外したので、残る負値は正当な経路（手順 1 の後に走る層が
    足したぶん）だけになる

## [2.103.1] - 2026-09-01

### Changed

- **往復上限（#156 Phase 2 / GitHub issue #190）の判定基準を A/B の前に確定させ、
  設計ノートに記録した**（`design-notes/pending-optimizations.md ## 11`）。**上限そのものは
  まだ入れていない** — issue の明示条件（recall への影響測定とセットでしか入れない）に従う
  - `cache_read` 対 往復回数の相関 r = 0.978 を**独立な run で再現**（reviewer 5 + explorer 2 /
    再試行なし）。ロール別の往復単価差も再現した（reviewer 106〜138k / explorer 65〜82k）
  - 採用条件を「`cache_read` が 20% 以上下がり、かつ MAJOR 以上が 1 件も減らない」に固定。
    20% は cap 50 での実測削減 18% の上に置いた（これを下回ると cap が噛まない設定でも通る）
  - 前提条件として「2 群を同一世代で揃える」「両群 MAJOR 0 件なら判定不能」を明記（#191 の
    コメントが指摘した、指標が死んでいると採用判定が自動で通る穴を塞ぐ）

## [2.103.0] - 2026-09-01

### Fixed

- **動的層の発火率と skip 理由を世代で層別するようにした**（GitHub issue #191 期待動作 1 の
  積み残し）。コスト側（fleet / 体数 / cache_read）と検出側（歩留まり / 報告 0 件率 /
  反証 verdict）は v2.95.0 で世代キーが入ったが、**`layer_stats` だけが全世代の累計**のまま
  残っていた。踏み下げの崩壊はここに最も鋭く出る — 上流の MAJOR がほぼゼロになると反証は
  `no-eligible-findings` で不発になり（実測: calib=3 の 7 件中 6 件）、累計すると
  「反証 7/13 ＝ 54%」に見えて**ゲート幅が広すぎる**という別の是正先を指す。世代別に割ると
  4.8 が 14%（`no-eligible-findings` 6 件）/ opus-5 が 100% と分離される
  - 内訳は `GEN_SPLIT` かつ**その層に 2 世代以上届いているとき**だけ出す（層のフィールドを
    持たない旧版 payload は層の母集団に入らないので、`GEN_SPLIT` だけを条件にすると本体の
    1 行と同じ内容が 2 度並ぶ）
  - `--json` の各層オブジェクトに `by_gen` を追加（分母は本体の `n` と一致する）

## [2.102.0] - 2026-09-01

### Fixed

- **層別表 2 つ（`effort × size_tier` / `1 体あたり cache_read`）の表示上限が silent に切って
  いたのをやめた**（GitHub issue #198）。上位 8 層で切りながら**落とした層数も件数もどこにも
  出しておらず**、「どのログから何件採ったかは必ず出力する」という本スクリプトの流儀（冒頭）に
  この 2 表だけが従っていなかった（同ファイルの `gap_hits[:2]` は上限の理由と補償を明記済み）
  - **省略行を出す**: `他 N 層（計 M 件）を省略（表示は n の多い順 上限 8 層…）`。0 件のときは
    出さない（常時出ると読み飛ばされる）
  - **世代ごとに最低 1 行残す**: 切ると落ちるのは必ず n の小さい層 ＝ **新しい世代**なので、
    #191 で世代キーを足した結果、世代交絡を消すための層別が新世代の観測を消していた
    （実測 n=108 で opus-5 が 2 表とも 0 行 / #190 の A/B の前提も壊れる）。上限を超えても
    各世代の最大の層 1 つは救う
  - 層別キーから世代を割り戻さず `with_gen` が逆引きを記録する（`effort` / `size_tier` は
    payload 由来の自由文で `/` を含みうるため）

## [2.101.0] - 2026-09-01

### Fixed

- **トークン計測の sub 側が「窓が空振りした 0」を実値として載せていた**（GitHub issue #199）。
  main 側は `main.n == 0` を欠測として `tokens` gap に倒すガードがあるのに、sub 側は
  `main.n > 0` でありさえすれば `sub_output_k: 0.0` が素通りしていた（**非対称**）。セッション
  再開・窓の開始遅れで sub agent の transcript が `since-t0` の窓の外にある回で混入する
  - **publish 側**: 申告体数が 1 以上あるのに `sub_agents == 0` なら `sub_*` 系を `null` に倒し、
    `measurement_gaps` に `tokens-sub` を立てる。`main_*` は生かす（main は測れているため）
  - **retro 側**: sub 中央値・体数 vs sub.output 相関の分母から `sub_agents == 0` の回を外す。
    publish が `null` に倒す前に焼かれた既存データの `0.0` にも `sub_agents` を見て効く
  - `gap_hint` に `tokens-sub` の是正先（打点ではなく窓の被覆 = measure-tokens.sh の窓の起点）
    を追加

## [2.100.0] - 2026-09-01

### Fixed

- **一括発行違反（`wave-split`）の偽陽性 2 型を潰した**（GitHub issue #200）。母集団 108 件で
  違反 8 件を 1 件ずつ検算したところ 2 件が偽陽性で、本物は 6/16 ＝ 38%（報告値は 50%）。
  ⚠️ シグナルの閾値 20% は依然超えるので**結論は変わらない**が、この数字が打ち手の見積もりに
  使われる位置にある
  - **集計側が期待 wave 本数を現行式で再計算するようにした**。`waves_expected` は publish
    時点の式で payload に焼き付くが**式の版マーカーが無い**ため、式を直しても過去のイベントは
    旧値のまま数え続けられ、**一度出た偽陽性が固定化していた**（実測: `[6,10,4,1]` の回が
    #166 で解決済みなのに違反として残っていた）。payload の値は残し、再計算と判定が食い違った
    件数を「payload の `waves_expected` と判定が食い違う N 件」として出す
  - **skeptic fallback の控除条件を「末尾が*唯一の*単独 wave」から「末尾から連続する単独 wave の
    並びがあり、その手前に単独 wave が無い」へ緩めた**。skeptic wave の後ろに反証 wave が 1 本
    付く回（`[2,5,1,1]`）で控除が効かず偽陽性になっていた — #172 が「既知の残存限界②」として
    予告していた形の初実サンプル。控除は**常に 1 本だけ**なので、`[1,1,6,1]`（explorer の
    先頭分割 ＝ 本物）は従来どおり違反として残る

- **異形ログの非 dict `agents` で retro が沈黙死しないようにした**（#200 のセルフレビュー）。
  retro は `--logs` で他マシン・他リポジトリのログも読むが、`agents` が truthy な非 dict の回で
  `.get()` が `AttributeError` になり、末尾の無条件 `exit 0` が例外を握って**出力 0 行・
  終了コード 0**（＝「該当なし」と区別がつかない沈黙死）に倒れていた。`agents_dict()` ヘルパで
  正規化し、`wave_split_kind` と既存 4 箇所（`round2_scope` ほか）を一斉に通した

### Added

- **違反の型ごとの内訳を出すようにした**（#200 期待動作 3）。検知は #172 / #192 で整ったが
  打ち手は型で違う（explorer を 1 体ずつ発行 / 同一層の wave 分割）。層の割り当ては payload に
  無いので `wave_sizes` の形と申告体数からの**推定**と名乗る。`--json` は `wave_split`
  （`n` / `judged` / `suppressed` / `stale` / `marker` / `kinds`）で返す

### Changed

- **期待 wave 本数の式の正本を `scripts/lib/wave_expect.py` に寄せた**。`publish-review-event.sh`
  と `review-backfill.sh` に複製があり一致を回帰テストで縛っていたが、`review-retro.sh` が
  3 つ目の消費者になったので複製をやめた
- **`wave-split` を「計測の健全性」の欠測内訳から外した**（#192 期待動作 1 の残り）。規約違反は
  計測の穴ではないので同じ表に並べず、⚠️ シグナルでも欠測の上位 2 件枠と競合させない
  （枠から溢れると是正先ごと消える）

## [2.99.0] - 2026-09-01

### Changed

- **返答・承認メッセージの締めから「認識に誤りがあればご指摘ください。」を廃止した**。
  結論が出ている報告（2.1 完全対応 / 2.2 部分対応 / 2.3 据置）は締めの一文を置かず、
  対応内容・理由で終える。誤りがあればレビュアーは再度コメントできるので、それを促す一文は
  文面を伸ばすだけになる。「いかがでしょうか」系（応答を求める形）は従来どおり
  **相手の応答がないと次に進めない** 2.4 / 2.5 / 残存指摘のある 2.6 に限る
- **投稿する文面で良い点に触れないようにした**（reply-tone-guide `0.4` を「褒める」から
  「触れない」へ反転）。承認メッセージの良い点 1 文・著者配慮チェックリストの該当項目・
  closing-flow-guide の「良かった点」圧縮を削除した。文面が伸びて著者の読む量が増えるため。
  **著者への配慮（0.2 敬意 / 0.6 チェックリスト）は据え置き** — 称賛を落としても配慮は落とさない
- レビューレポート本体の「良かった点」セクション（`skills/review/SKILL.md`）は
  **チャット出力なので存置**。投稿文面への転記だけを禁じた

## [2.98.0] - 2026-08-31

### Changed

- **コードコメント規約の 2 観点を正本化した**（`.claude-plugin/lib/comment-rule.md` の
  COMMENT-RULE 区間）。`focus/comment-polish.md` はその複製になり、リポジトリ側の CLAUDE.md にも
  同じ区間が入る。**書く側と見る側で軸が食い違わない**ことを quality-check が byte 一致で検証する
- **`focus/comment-accuracy.md`（A 系統）から文体系の項目を外した**（what/why・冗長コメント・
  自明コメント）。A 系統は「コメントが実装について嘘をついている」ケースだけを担当し、文体は
  B 系統（severity を持たない別枠経路）が唯一の担当になる。
  **他人の PR のレビューでは冗長コメントが severity 付きで指摘されなくなる**（意図した縮小。
  文面の推敲を他人の PR に投稿するのは越権になりやすい、という既存の設計判断と揃えた）
- B 系統の連結可否を `<!-- COMMENT-POLISH: attach|detach -->` マーカーで宣言するようにした。
  可否が散文 1 行でしか表現されておらず、消せば silent な不発・混入すれば越権になるため
  （どちらもレポートを見て気づけない）

## [2.97.0] - 2026-08-30

### Added

- **`publish-review-event.sh` に `--dry-run` を足した**（GitHub issue #194）。payload の
  組み立てまでを本番と同じ経路で走らせ、publish だけを行わない。stdout は payload 1 行だけに
  して `| jq .` で読めるようにし、書込先・event 名・plugin は stderr へ出す。

  **動作確認のたびに計測の母集団が汚れていた**（実測 1 件）。書込先は worktree 対策で
  `--git-common-dir` から導出した `MAIN_ROOT` に固定されるため、**`CLAUDE_PROJECT_DIR` を
  前置きしても隔離できない** — `:947` が publish 時に自分で上書きする。この上書き自体は
  正しい（review は `EnterWorktree` 後に呼ばれ、cwd 相対だと直後の `ExitWorktree` で計測ごと
  消える）ので、env を尊重する方向には直さず**専用の口**を足した。

  dry-run は publish 済みマークを打たず一時ファイルも消さない（本番の状態を進めない）。

  回帰テスト 6 本追加。肯定・否定の両側を置いてある（片側だけだと `[ "$DRY_RUN" = "1" ]` の
  条件反転が生き残る）。実装を 2 通りに壊して両方でテストが落ちることを確認済み。

## [2.96.0] - 2026-08-29

### Added

- **`agents` を「完了 / 捨てられた試行 / 入れ子起動」に分解した**（GitHub issue #154 期待動作 2・3）。
  `dispatch` に `agents_completed` / `agents_abandoned` / `agents_nested` / `waves_effective` を
  追加し、`dispatch.schema` を 4 に上げた。不変条件は
  「completed + abandoned + nested == agents」。

  **差の正体は「層の計上漏れ」ではなく体数の重複計上だった。** 実測（申告 10 体の回）で
  `agents` 23 = completed 10 + abandoned 12 + nested 1 に割れ、completed 10 が申告と
  層ごとに一致した（explorer 2 / reviewer 5 / specialist 2 / skeptic 1）。起票時の候補
  （Round 2 の申告漏れ / review 固有の層 / verify の定義）はこの回では原因ではない。

  **判定に `description` を使わない。** 自由文で書式が安定しないうえ、Round 2 は仕様上
  同じ reviewer を再起動して出力を置換するので、字面では正当な再起動と再試行を区別できない
  （実測: 重複 38 件中 26 件が正当な別起動）。代わりに **`tool_result` の到達**（`is_error`
  でないこと）と **`spawnDepth`** で切る。既存の「層の同定はしない」方針と衝突しない

### Changed

- **突合の相手を `agents_completed` に差し替えた。** 申告は「オーケストレーターが起動を
  決めた層」なので、決定でない再試行と、sub が自分で決めた孫を混ぜると恒常的にずれる。
  旧 schema のログは従来どおり `agents` と比べる（フィールドの有無が版マーカー）
- **`agents` は減らさない。** sub 側トークン集計と同じファイル集合で、「1 体あたり
  cache_read」の分母として正しい唯一の値（捨てられた試行も孫も実コストを食っている）。
  実測でユニーク数を分母にすると 4,941k が 11,364k ＝ **2.30 倍**に化け、起きていない
  退行として読める
- **一括発行の判定を `waves_effective` で行う。** 再試行は wave 本数・`span_sec` も
  膨らませるので、`agents` だけ直すと汚れた本数のまま判定が走る。実測の回では
  `waves` 8 に対し `waves_effective` 5 で、**清掃後も期待 2 本を超える本物の違反が
  残っていた**（`agents-mismatch` による抑止が違反を隠していた / #192）
- 分解で説明が付いた分は別識別子（`agents-abandoned` / `agents-nested`）で載せ、
  それぞれに是正先を用意した。`agents-mismatch` と同じ語で呼ぶと「申告が壊れている」と
  読まれ、是正先を誤らせる

## [2.95.1] - 2026-08-29

### Fixed

- **`wave-split` の分母・呼称・是正先を直した**（GitHub issue #192）。3 点とも誤っていた:
  - **分母**: 他の gap は「フィールドが載っていたか」なので `measurement_gaps` 保持者
    全体でよいが、`wave-split` は**wave 判定が成立した回**が母集団。全体を分母にすると
    比率が薄まり、実測 50% が 18% に見えて ⚠️ の閾値を下回っていた
  - **呼称**: 「計測マーカーの欠測」と呼んでいたが、これは**規約違反であって欠測ではない**
    （計測は取れている）。同じ語で呼ぶと是正先を誤読させる
  - **是正先**: `gap_hint()` に分岐が無く既定の「打点箇所の見直し」に落ちていた。
    正しくは「同一フェーズの agent を 1 メッセージで一括発行する」で、打点とは無関係
- **`agents-mismatch` で wave 判定を抑止された回を出力に明示した**（#154 のコメントが
  求めていた処理。分母にも分子にも入らないため、黙って落とすと「守られている」と読まれる）

### Added

- 上流較正の待ち行に**達成不能の警告**を足した（#191 期待動作 2）。対策後の層が 1 世代に
  しか存在しないとき、比率が動いても打ち手の効果と世代の副作用を分離できない。
  そのまま「蓄積中」と出すと達成不能な条件を待ち続けることになる

## [2.95.0] - 2026-08-29

### Added

- **retro の検出・報告側に世代キーを足した**（GitHub issue #191 期待動作 1）。#169 は世代を
  **コスト側だけ**（fleet / 体数 / 1 体あたり `cache_read`）に入れたため、検出・報告側は
  世代をまたいで累計されていた。**「安くなった」だけが見えて「効かなくなった」が見えない**
  非対称になっていた。層別を入れたのは 3 箇所:
  - `pre_adjust` → 報告の**歩留まり**（版マーカー × 閾値 × 世代）
  - **反証 verdict 分布**（`calibration_schema` × 世代）。calib と世代が完全交絡している
    母集団があり、層別しないと打ち手の効果と世代の副作用を分離できない
  - **報告 0 件率**（世代別・新設）。recall の最も粗い代理指標。**母数は報告件数フィールド
    （`*_count`）を実際に持つ回に限る** — 版マーカーだけで濾すと、フィールドを 1 つも持たない
    旧版の回が 0 と評価され**欠測が「報告 0 件」に化ける**（自己レビューで実測: このリポジトリの
    実データでは陽性セルの 3/3 が欠測由来だった）。0 件率は構造的に上振れし、しかも古い版ほど
    欠測が多いので「新しい世代ほど recall が落ちた」を機構が自分で作り出す。除外した件数は
    表に併記する。世代が 1 種でも表は出す（平常状態で指標が消えると劣化を見る手段が無い）

### Fixed

- 反証 verdict の層キーが複合文字列になったことで壊れる下流を直した。閾値比較は層が持つ
  `calib` の数値で行う（文字列との比較は Python 3 では TypeError）
- **シグナル判定を該当する全層で行うようにした。** 層キーに世代が入って同じ calib に複数層が
  並ぶようになったため、代表 1 層だけを見る従来の構造では**条件を満たした別世代が黙って落ちる**
  （「⚠️ が出たときだけ行動する」契約では「該当なし」と読まれる）
- 内訳テーブル（`## 5.1`）も歩留まりと同じ粒度で層別するようにした。片方だけ割ると、
  隣り合う 2 表のどの行を分解した数字なのかが対応付かない
- 見出しの「× 世代で層別」は**実際にキーを割ったときだけ**出す（世代が 1 種の母集団では
  `with_gen` がキーを割らないため、注記と中身が矛盾していた）
- `pre_adjust` MAJOR 中央値の列に**その列自身の分母**を併記した（`major` が欠測の回があり、
  行の n とは異なる）

## [2.94.1] - 2026-08-29

### Fixed

- **`--per-agent` が `cache_write` / `output` を集計だけして表示していなかった**（加算が死んでいた）。
  重み付けは output x5 / cache_write x1.25 / cache_read x0.1 なので、`cache_read` だけ見ると
  単価の高い項を取りこぼす。表に追加した。CI の変異テスト（`--strict`）が生存として検出した
- meta パス導出の冗長な分岐を削除（`agent-*.jsonl` の glob 由来で常に真だった）

## [2.94.0] - 2026-08-29

### Added

- **`measure-tokens.sh --per-agent`**（GitHub issue #156 Phase 2）。体ごとの
  `cache_read` と往復数を出す。層別（`size_tier` x `effort` x 世代）でサンプル 5 件を
  待つ方式は #169 で世代キーが入った時点で下限に届かなくなったため、**1 run 内で対照を
  取る**方式に切り替えた。同一 run なら tier / effort / 世代が定義上そろうので交絡しない
- 同機能の回帰テスト 7 本（`PerAgentTest`）。往復数と `cache_read` が体ごとに分かれること /
  回内分散の表示 / 重複起動の警告 / 窓の適用 / `spawnDepth` の区別 / 体ゼロの明示

### Changed

- **Phase 2 の判断材料が揃った。実測（n=22 / 1 run 内）で `cache_read` を決めているのは
  往復回数だった**（相関 r = 0.978。1 往復あたり 63k〜124k とほぼ一定で、focus や
  担当ファイル量では変わらない）。したがって:
  - **担当ファイルの絞り込みは効かない** — 往復数を減らさない限り総量は変わらず、
    recall だけを削る。`pending-optimizations.md` の `## 10` を採らなかった判断と整合する
  - **効くのは探索予算**（reviewer 1 体あたりの Read / Grep 回数上限）。線形に効く
  - **体数は 1 体あたりには効かない**（総量には効く。規模キャップで既に入っている）
- **`sub_agents` は再試行で膨らむ**ことが分かった。同一 focus が別 `toolUseId` で複数回
  起動された回は捨てられた試行ぶんも glob に載る（実測: 6 focus が 3 回ずつ起動し、
  総 `cache_read` の 48% が破棄された試行だった）。`--per-agent` は focus 名を出すので
  重複が目視でき、検出時は警告を出す

## [2.93.2] - 2026-08-28

### Fixed

- **doc と実装の乖離を掃引した**（GitHub issue #185）。旧 linear-workflow / indie-workflow の
  死んだ参照の張り替え、README が実装と食い違っていた記述（欠落していた表の行・設定キー・
  引数・エラー文言）の訂正が主な内容。挙動の変更は無い

## [2.93.1] - 2026-08-28

### Changed

- **`plugin.json` の description を 2177 → 196 字に圧縮した**（GitHub issue #183 /
  設計 `.claude/designs/20260610-plugin-description-diet.md`）。description は「これは何の
  プラグインか」を伝える 1〜2 文だが、バージョンアップごとに機能詳細を積層してリリースノート化
  していた。落とした詳細は CHANGELOG / README / SKILL.md に既出で情報は失われない。
  あわせて `validate_plugin_quality.py` に 400 字の上限検査（非ブロッキング warning）を追加し、
  再発を機械強制に寄せた

## [2.93.0] - 2026-08-28

### Changed

- **self-review の worktree teardown 連携（Step 8）を references へ移した**（GitHub issue #182）。
  `--embed` では実行しない branch 限定の手順で、`docs/skill-writing.md` が references へ
  出すべきとする対象そのもの。SKILL 本文は 508 → 484 行になり、`skill-size` 警告
  （閾値 500 行）を解消した。発動条件の判断は SKILL 側に残し、**発動が確定してから**
  `references/worktree-teardown-flow.md` を Read する（起動タイミングの判断に
  遅延読み込みを挟まない）。
  なお `review` 側（505 行）は据え置き。抽出候補として最大なのはレポートテンプレートだが、
  これは**毎回使う**ので「一部 branch しか使わない定義・表」という基準に合わず、
  移すとレポート生成という最重要フェーズに Read 依存が増える

## [2.92.1] - 2026-08-27

### Fixed

- `_requirements` に `python3` の宣言を追加（GitHub issue #177）。`check-deps.sh` は以前から
  `check_cli "python3" "true"` と**必須依存として検査**していたのに、`plugin.json` の宣言に
  無かった。SSoT 検査が `_requirements` → `check-deps.sh` の片方向しか見ておらず素通りしていた
  （逆方向の検査を追加したことで検出された）。宣言はインストール前の判断材料なので、
  実行時にだけ現れる依存は利用者から見えない

## [2.92.0] - 2026-08-27

**`review-retro.sh` の素の実行が「母集団はこのリポジトリのログのみ」と明示するようにした**（GitHub issue #173）。

読んだものだけを書くと**「これが全部」と読まれる**。実測ではプラグインを開発しているリポジトリが最も母数を持たず（素の実行で n=2 / `--logs` 合算で n=99）、出力が「サンプル待ち」で埋まったため**判定可能なデータがあるのに 2 セッション判断が先送りされた**。同じ誤読を本セッションでも踏んでいる（issue コメントの「別マシン待ち」を現在値として信じ、集計を回さずに「判定不能」と結論した）。

### Added

- **自動探索の回に母集団の範囲を出す**。`**母集団**: ログ N 本 …（**このリポジトリのログのみ**）` に加えて、**合算コマンドとパス一覧の作り方**を注記で添える（毎セッション `find` を組み直していた / #150 本文・#160 本文・#173 本文で 3 回）
- **0 件の回にも出す**。ここが最も誤読されやすい（「まだ回っていない」と読まれる）
- **JSON に `sources_scope`**（`this-repo` / `explicit`）

### 補足

- **探索は既定にしない**（#160 で「探索範囲が暗黙になる」として `--all-repos` を見送った判断を維持）。消すのは誤読だけで、範囲は利用者が決める
- **閾値は置かない** — 「n が小さいときだけ出す」にすると閾値の下で黙る区間ができ、**そこがまさに誤読の起きる帯**になる。件数が多くても他リポジトリを含まないことは変わらないので常に出す。`--logs` 指定時は利用者が範囲を決めているので出さない（ノイズにしない）
- 期待動作 2（`--logs` のパス集合の永続化）は**未実施**。摩擦の解消は任意要件で、状態ファイルを増やす前に注記だけで足りるかを見る

## [2.91.1] - 2026-08-26

**v2.91.0 の控除条件が本物の違反を隠していた欠陥を修正した**（GitHub issue #172 / セルフレビューで検出）。

`wave_sizes[-1] == 1` だけで控除すると `[1,1,6,1]`（記録 expected 3 / waves 4 = 超過 1）で期待が 4 になり、**explorer が先頭で 2 wave に割れた本物の違反**が検出されなくなっていた（6/6 ではなく 5/6）。

原因は**根拠文と実装の演算の不一致**。「控除は 1 本まで＝他の位置に単独 wave が残る回を落とさない」と*単独 wave の残数*で説明したが、判定は `waves > expected` という*総本数の比較*で、控除は総数の期待値を 1 増やすだけ。超過が 1 の回はそれで消える。起票時の #172 の検証表がこの理屈で「検出」としており、それをそのまま実装していた。

### Fixed

- **控除条件を「末尾が唯一の単独 wave」に変更**（`wave_sizes[-1] == 1` かつ `wave_sizes[:-1]` に 1 が無い）。実装ソースを切り出して 6 サンプルに当て直し **6/6・偽陽性 0・取り逃し 0** を確認。`review-backfill.sh` の複製も同時修正
- **名指しした実測回を再現していない fixture を修正**。`test_deduction_does_not_hide_a_leading_split` は docstring で `08-25T08:32` を名指ししながら `verify=0`（基礎 expected 2）で組まれており、実サンプルの記録 expected 3 と 1 層ぶんずれていた。**この差が結論を反転させ、欠陥が素通りしていた**
- **式の同期テストが `verify` / `round2` 項を通っていなかった** — backfill からその項を削っても**緑のまま**だった（実測）。7 形状に拡張し、片側だけ戻すと落ちることを確認
- **`agents-mismatch` による空虚な pass を 3 箇所で潰した**。`skeptic-tail-batch` 形状が実際に該当していた（申告 5 / transcript 4）
- **`test_the_canonical_shape_stays_silent` に liveness ガードを追加**（否定 2 本だけだと WARN 経路が死んでも緑）
- **`orchestration-measurement.md ## 16` の式に skeptic 項が伝播していなかった**（payload 契約の正本が 5 項のまま）。式が 3 箇所（doc / publish / backfill）に複製されており **doc への伝播は回帰テストで縛れない**旨も明記

### 補足

- **残存限界を doc に明記した**: skeptic の既定経路は fallback ではなく reviewer wave への**相乗り**なので `fired` は追加 wave を含意せず、fallback が走っても後ろに meta / 反証 wave が付く回では末尾に来ない。位置ヒューリスティックでは分離できず、**構造的な解は起動経路の自己申告**（未実装）
- 変異テストで生存した 2 件は `wave_sizes` が `None` のときの防御分岐で、**上流の `verdict not in (None, "unknown")` ゲートにより到達不能**（`measure-tokens.sh` が `wave_sizes` を `None` にするのは `unresolved` の回だけで、そのとき `verdict` は `"unknown"`）。`# mutation-ok:` で根拠つきで外した。`review-backfill.sh` 側は verdict ゲートが無いので到達し、同条件は回帰テストが殺している

## [2.91.0] - 2026-08-26

**一括発行違反（`wave-split`）を WARN 化し、期待式に skeptic fallback の末尾単独 wave 控除を入れた**（GitHub issue #172）。

9 本のログを合算した母集団（`review:completed` n=99 / `dispatch.schema >= 2` が 17 件）で発火 6 件を人手判定したところ、**偽陽性 2 件の型が両方同定できた**ので「まず発生率を測る」段階を抜けた。**判定可能な直近 5 レビューのうち 4 件が本物の違反**で、既存 2 経路（`verdict: serial` は単独 wave 3 連続を要求 / `agents.explorer_waves` は explorer 層のみ）は **4 件とも取り逃していた**（`explorer_waves` は全件 `1`・`verdict` は 6 件すべて `layered`）。

### Changed

- **`wave-split` が WARN を出す**（stderr + レポート末尾への `⚠️ 計測:` 追記指示）。`agents.explorer_waves >= 2` の既存 WARN と同じ流儀（#135）
- **期待 wave 本数の式に「skeptic fallback の末尾単独 wave 1 本の控除」を追加**（`recall_skeptic.fired` かつ `wave_sizes[-1] == 1`）。**無条件に +1 する案は実データで否定された** — 偽陽性 1 件を消す代わりに本物の違反 3 件が消える
  - **層の同定はしない**（#166 の判断を維持）。`wave_sizes` の算術だけで済む
  - **この条件は不十分だった**（本物の違反 1 件を隠す）。**v2.91.1 で「末尾が唯一の単独 wave」に修正**
- `review-backfill.sh` の複製側の式も同時更新（正本は `publish-review-event.sh`）

### Fixed

- **式の同期テストが 1 形状しか通しておらず、乖離を検出できなかった**（本変更の実装中に検出）。`test_waves_expected_agrees_with_publish` は `recall_skeptic.fired=False` の単一 fixture だったため、publish にだけ項を足して後付けを直し忘れても**素通りした**。4 形状に強化し、片側だけ戻すと落ちることを確認した（**なお強化後も `verify` / `round2` 項を通っておらず、それは v2.91.1 で塞いだ**）
- **`assertNotIn("wave-split")` 系のテストが `agents-mismatch` で空虚に pass しうる**（`agents-mismatch` の回は wave 判定そのものが抑止される契約のため）。新規テストに `assertNotIn("agents-mismatch")` の前提ガードを追加

### 補足

- 支えているのは分布のフィットではなく**構造の規約**（fallback は `triage-dynamic-gates.md ## 8.5` で単独 1 体と決まっている）。ただし 6 サンプルへの後付けなので**過学習の留保は残る**
- **実損は idle だけでは測れない** — 4 件の `inter_wave_idle_sec` は 269 / 36 / 31 / 73 秒（`span_sec` の 3〜20%）だが、wave が増えた分の agent 実行時間（`inter_wave_agent_sec` 中央値 279 秒）の方が大きい
- 根拠の詳細は `design-notes/orchestration-rationale.md`「`wave-split` を WARN 化した根拠」

## [2.90.0] - 2026-08-25

**「実行時挙動が変わらない指摘」を MAJOR に留める条件を立証責任つきで規定した**（GitHub issue #150 / **n=1 の暫定措置**）。

`calibration_schema: 2` の review サンプル 1 件（2026-08-24 / PR 398）で、#150 の期待動作 3（仮説「base 由来が支配的なら打ち手は review 側に base 情報を渡すこと」）が**棄却**された。`severity_inflated` 13 件の内訳は `miscategorized` 7 件（54%）が支配で、base 由来は補正後 3 件（23%）。降格根拠の共通項は「実行時挙動への影響がいずれも現時点でゼロ」だった。

### Changed

- **`prompts/reviewer-common.md`「降格される典型パターン」の `カテゴリの取り違え` 行**: 旧記述の「実行時影響なし = **MINOR〜MAJOR**」が抜け道だった（既定 `{{SEVERITY_THRESHOLD}}` が `MAJOR` なので、MAJOR に置いた瞬間に本文へ出る。旧記述は CRITICAL → MAJOR の降格しか要求しておらず**閾値を跨ぐ側を規定していなかった**）。**実行時挙動が変わらない指摘は MINOR を既定**とし、MAJOR を主張するなら「どの変更が入ったときに、どの経路で、何が壊れるか」を `file:line` まで書くことを求める
  - 兆候欄に実測 2 型を追加: **命名・コメント・型表現の不備**（重複した述語 / コメントの陳腐化 / スキーマで排他が未表現）と、**担保を破る呼び出し元が実在しないのに「型で担保されていない」を MAJOR にする**型
  - **発見段階の自己間引きは引き続き禁止**。変えたのは MAJOR を主張するときの立証責任だけで、判定された降格は `## below-threshold` の件数に残る。ただし立証責任で reviewer が**そもそも MAJOR 主張を形成しなくなった**分は #117 と同じ計数の盲点に入る（形成段階の recall 低下は測れない / `scoring-rationale.md`）
- **`prompts/adversarial-verify.md` の `miscategorized` 定義**を同じ判別条件に揃えた。MAJOR で「実行時挙動は現時点で変わらない」ものは、**発現経路の記載が無ければこの型**（記載があれば経路の成否で `confirmed` / `misread` / `overstated-impact` に振る）
- **降格典型の語彙は 4 型のまま**据え置いた。`inflated_axes` の合計 == `severity_inflated` は publish 側で fail-fast なので、キーを増やすと publish が壊れる
- **`adversarial_verify.calibration_schema` を 2 → 3 に上げた**（`publish-review-event.sh` の注入定数 / `orchestration-measurement.md ## 16` の版マーカー表）。**語彙が同じでも版を上げる** — `miscategorized` の判別条件そのものを変えたので、キーが同一でも意味が違う。据え置くと v2.90.0 以降のサンプルが PR 398 の回と同じ層 2 に入り、下記「効果の測り方」が原理的に実行できなくなる（#123 A で「プロンプト変更はゲート変更ではない」と読んで版を足し忘れ、差分を切り出せなくなったのと同一の失敗）
  - **`review-retro.sh` の `demote_rows()` を層別対応させた**（セルフレビューで検出）。`severity_inflated` 比率シグナル（`verdict_layers` / `newest_layer`）は元から `calibration_schema` で層別していたが、**効果測定の主指標である型別内訳テーブル（`inflated_axes` / `demoted_types`）は層別しておらず**、層 2（PR 398 世代）と層 3 の `miscategorized` を skill ごとに合算していた。版を上げた目的が層別なのにテーブルが混ぜるとバンプが無意味になるので、`with_gen` と同じ「2 層以上あるときだけキーへ足す」パターンで `/calib<N>` を付ける。`CALIB_MIN = 2` は据え置き — あれは `verdict_layers` 側の「4 型の語彙が存在する層か」の下限で、本テーブルとは無関係

### 補足

- **n=1 の暫定措置**である。#150 のコメント自身が「n=1 なので即当てはせず、次の review サンプルで同じ構成なら根拠にする」と書いており、それを承知で先に当てている
- **効果の測り方**: `inflated_axes` の `miscategorized` が下がり、かつ `demoted_types`（上流降格）の `miscategorized` が増えるのが「効いた」形。**両方下がったら recall を削っただけ**なので戻す
- **効果測定は層別が前提**: `calibration_schema` を 3 に上げ、`review-retro.sh` の型別内訳テーブルも `/calib<N>` で層別するようにしたので、層 2（PR 398）と層 3（本変更以降）の `miscategorized` は別行で比較できる。累計で合算した比率を効果測定に使わない（`orchestration-measurement.md ## 16`「ゲートを動かす変更には必ず版マーカーを足す」）
- 根拠の詳細は `design-notes/scoring-rationale.md`「仮説 3 は棄却され、打ち手は『挙動ゼロの MAJOR』に移った」

## [2.89.0] - 2026-08-25

**reviewer effort profile の A/B を実測して不採用で決着し、実験スカフォールドを撤去した**（GitHub issue #171）。

v2.51.0（2026-08-07）で仕込んでから 38 版・18 日・24 レビューで arm B の実行が 0 回だった。本セッション末に 1 回実行した結果:

| 群 | 体数 | subagent tokens 中央値 | 実行時間 中央値 |
|---|---:|---:|---:|
| `high`（bug-detection / claude-md-compliance） | 2 | 201,532 | 9.7 分 |
| `medium`（test-quality / doc-substance / comment-accuracy） | 3 | 197,907 | 10.4 分 |

**差が出なかった。** 事前見積もり（effort が削るのは output/thinking で、コスト内訳は cache_read 45% + cache_write 38% + output 17%）と整合する。

### Removed

- **userConfig `reviewer_effort_profile`**（`plugin.json`）
- **`triage-guide.md ## 7.1`**（高密度 / 低密度観点のマップ）と、それを指す `orchestration-guide.md ## 5` の注記・SSoT pin
- **両 SKILL の reviewer 起動時の effort 分岐**
- **payload テンプレート 2 箇所の `reviewer_effort_profile`**

### Changed

- **`orchestration-measurement.md ## 16` の `reviewer_effort_profile` 行を「廃止」に書き換えて残した**。v2.51.0〜v2.88.2 のサンプルにのみ載るので、**旧サンプルの層別のために語彙が要る**。フィールドの不在が v2.89.0 以降の版マーカーになる
- **`design-notes/pending-optimizations.md ## 5` を決着の記録に書き換えた**（`## 4` と同じ流儀）。実測値・recall を測っていない理由・**再検討の条件は「無い」**ことを残す

### 補足

- **recall は測っていない**（この回は BLOCKER / CRITICAL が 0 件で指標が存在せず、反証レイヤーも `no-eligible-findings` で未実施）。それでも不採用にできるのは、**コスト差が無い以上 recall がどちらでも結論が変わらない**ため — recall が同じなら採用する意味が無く、落ちるなら当然不採用
- **「走らせていないから畳む」で畳んだのではない**（それは循環だと 2026-08-23 のレポートが棄却済み）。34 版寝ていた実験を 1 回走らせた結果として畳んだ
- **副産物の方が大きかった**: この 1 回で `models`（#169）/ `appendix`（#168）の初の実サンプルが取れ、`waves` の変数上書きによる恒常的な偽陽性（v2.84.0 混入 / v2.88.2 修正）を検出した

## [2.88.2] - 2026-08-25

セルフレビュー（v2.88.1 の差分を `reviewer_effort_profile=differentiated` で実行）で検出した欠陥の修正。

### Fixed

- **`waves` の変数上書きで「一括発行が破られた」が恒常的な偽陽性になっていた**（v2.84.0 で混入）。explorer wave 数を入れた `waves` が、下の dispatch ブロックの `waves = disp.get("waves")`（**総** wave 数）に上書きされ、末尾の WARN が総 wave 数を読んでいた。explorer + reviewer の 2 wave は設計上正当なので、**layered な全レビューで鳴っていた**。しかも `elif "explorer-wave" in gaps:` の本物の打点漏れ警告が到達不能だった。`explorer_waves` に隔離した
  - **記録データ（`agents.explorer_waves`）は正しかった** — 代入がブロックより前だったため。壊れていたのは WARN だけ
  - リネームで露出した既存の未検証分岐 4 つ（`launched >= 1` / `explorer_waves == 0` / `>= 2` / `or 0`）にテストを足した。**変数の衝突がその分岐の未検証を隠していた**
- **payload テンプレートの `appendix` が review 側に 2 行重複し、self-review 側に 0 行だった**（v2.88.0 の編集ミス）。self-review は `SCHEMA_MARKERS` により**恒常的に `payload:appendix` gap** が立つ状態で、#168 の計測が主経路で機能しなかった。重複を削って self-review 側へ移した
- **`appendix` の非 dict を fail-fast にした**。`isinstance(apx, dict)` の通過条件で書いていたため `"appendix": 18` が素通りし、値が payload に残ったまま「フィールドごと落ちた回」の gap に化けていた。既存 3 フィールド（`missing_coverage` / `findings_class` / `below_threshold_counts`）と同じ形に揃えた
- **`axis-unknown` / `demoted-unknown` の判定を `REVIEW_TOKENS_WANTED` ブロックの外へ出した**。この 2 つは `payload` しか見ておらず `tok` に触れないのに、トークン計測のゲートの内側にあった。publish するプラグイン名が増えた瞬間に**この検出だけが静かに消える**配置で、#167 が潰そうとした性質を機構自身が持っていた
- **`gap_hint` に新識別子 3 つの分岐を追加**。既定の「打点箇所の見直しが要る」に落ちており、`models`（transcript の引き当て）にも語彙の寄せ漏れにも誤った是正先を提示していた。#167 が識別子を分けた目的が読む側で消えていた
- **retro の出力文「費用対効果の分母に入れない」を「分子から落とさない」に訂正**（他 4 箇所は「分子」で書いている）
- **テストの穴 4 件**: `appendix` の通る側の境界（`{0,0}` と `listed == recommended`）／retro のゼロ割ガード／`test_a_single_generation_row_is_not_marked_unusable` の liveness ガード（否定系だけで恒久 pass だった）／非 dict の表明

### 補足

- **`GEN_SPLIT` から `unrecorded` / `mixed` を除く修正は入れて差し戻した**。reviewer は confidence 95 + 実データ再現つきで「`models` 付きの 1 件目でバケツが砕ける」と指摘したが、除くと**世代不明の回が既知世代と同じバケツに入る** — #169 が防ごうとした当のプーリングで、回帰テスト 3 件がその不変条件を表明していた。「バケツが砕ける」は意図した対価であり、その旨をコメントに残した
- この回の反証レイヤーは `no-eligible-findings` で未実施（`high` 帯の対象は BLOCKER / CRITICAL のみ・全指摘が MAJOR）。**独立検証を通っていない指摘をそのまま適用して回帰テストに止められた**
- 回帰テスト **10 件追加**（`test_code_review_scripts.py` の `def test_` 行数で 234 → 244）。変異 10/10 killed / 生存 0%

## [2.88.1] - 2026-08-25

### Fixed

- **v2.86.0 の「回帰テスト 16 件」を実測値 19 件に訂正**。セッションレポート作成時に git 差分で数え直して発覚。**記録された数字の正確さがこの一連の変更（#167 / #168 / #169）の主題そのもの**なので直す

## [2.88.0] - 2026-08-25

**「報告 0 件」と「価値 0」が payload で区別できなかった**（GitHub issue #168）。

実測（`2026-08-24T02:34:04Z` / PR 398 / xhigh / large / 21 体 / 62 分 / sub cache_read 164.9M）は severity 4 バケツすべて 0 だが、レポート本体は 🔁 付録に 18 件を列挙し、**うち 4 件を「この diff 自身のファイルに 1 行で閉じるので見送るのは惜しい」と名指しで人間に推している**。1 件は反証エージェントが `length === 16` を実際に削って `vitest` を走らせ 3314 tests 全緑を確認しており、**テストの穴が実証済み**だった。集計側はこれを「報告 0 件」と読むため、この回は空振りと同じ形になる。実際には空振りではない。

**費用対効果の分子が構造的に欠けている**ので、体数キャップ・effort profile・閾値のどの打ち手も過小評価に倒れる。

### Added

- **🔁 付録の項目単位マーカー `※ 推奨: <理由>`**（正本: `scoring-guide.md ## 報告閾値を割った指摘の記録`）。閾値の外に落ちたが人間には見てほしい指摘に付ける
  - **判断軸は「修正コストが小さいか」**。閾値を割った理由（confidence / severity）は既に脱落理由の欄にあるので繰り返さない
  - **総括に再掲しない**。同じ事実を 2 箇所に書くと drift する（この repo が SSoT pin で繰り返し収束させてきた型）
- **payload に `appendix`**（`{listed, recommended}` + `schema`）。`listed` は付録に並べた行数、`recommended` は `※ 推奨:` を付けた行数。0 件でもキーを省かない
  - **この値は LLM の自己申告**（レポート本文の判断そのもの）で、機械計測へ寄せる経路が無い。検証できるのは構造の不変条件だけで、`recommended` が `listed` を超えると publish が fail-fast する。契約表に自己申告であることを明記した（#169 の `models`「自己申告は無い」と対になる）
- **`review-retro.sh` に「報告 0 件のうち推奨ありの回」と推奨率**。**上限は設けない** — 全件が推奨に膨らむ失敗モードは推奨率が先に表に出る。閾値は実測で決める流儀に従った（上限を先に置くと「惜しい指摘が上限を超えたとき silent に落ちる」ことになり、`削ったら痕跡を必ず残す` の系列にも反する）

### Fixed

- **retro が壊れた `appendix` を母数に入れないようにした**。publish の fail-fast は**自マシンの publish 経路にしか掛からない**が、retro は `--logs` で他マシンのログも合算する（#160）ので、検証を通っていない値が来うる。潰すと欠けた値が 0 件として推奨率の分母に混ざる（変異テストで検出）

### 補足

- 回帰テスト 11 件追加（変異 5/5 killed）。bool が `int` の派生として素通りする経路・非整数で `TypeError` に落ちる経路も含む
- 既存の review は `appendix` を持たないので `measurement_gaps` に `payload:appendix` が立つ。**「推した指摘が無かった」ではなく「フィールドが載っていない」**として retro が区別する

## [2.87.1] - 2026-08-24

`wave-split`（v2.84.0）の初サンプルが**偽陽性**だった（GitHub issue #166）。

対象は `2026-08-24T02:34:04Z` / PR 398 / xhigh / large / 21 体 / `wave_sizes: [6,10,4,1]`。wave 4 は **meta-reviewer が追加した指摘（`findings_added: 2`）を反証にかけるバッチ**で、**meta の出力が存在しない時点では発行できない**構造的な直列。一括発行違反ではない。

`meta_reviewer` は `agents` に計上しない契約（`orchestration-measurement.md ## 16`）なので、この追加 wave は期待式のどの項にも現れていなかった。v2.84.0 の検証（実サンプル 6 件で 6/6 正解）と v2.85.0 の backfill 判定（判定可能 6 件 / 検出 2 件 / 偽陽性 0）には、この型のサンプルが入っていなかった。

### Fixed

- **期待式に meta 項を追加**: `(explorer が 1 体以上 ? 1 : 0) + 1 + (verify が 1 体以上 ? 1 : 0) + (round2 が 1 体以上 ? 2 : 0) + (meta_reviewer.fired かつ findings_added が 1 以上 ? 1 : 0)`
  - 条件を `findings_added` が 1 以上にしたのは**見込みの上側（保守側）に倒す**ため。実際の追加バッチは足した指摘のうち反証ゲート該当分があるときだけ起動するので、これは超集合。本判定の既存方針（取り逃しを許して偽陽性を出さない）と揃えた
  - **式は `publish-review-event.sh`（正本）と `review-backfill.sh`（複製）の 2 箇所を同時に直した**。境界は両側でテストする（片方だけ直すと静かにずれる）
- **判定そのものは緩めていない**。v2.84.0 が拾った既知の違反（reviewer が単独 wave に割れる `[1,1,5,3]` 型）は meta と無関係なので取り逃さない。回帰テストで明示的に表明した

### 補足

- WARN 化を保留している理由（skeptic の fallback 起動の偽陽性がどれだけ混ざるか未知）は変わらない。**本件は fallback とは別経路の偽陽性**で、こちらは式で消せる
- 回帰テスト 6 件追加（publish 4 / backfill 2）。境界は `findings_added` 0 / meta 未発火 / 既知の違反を取り逃さないこと。**meta 発火は `declared` に +1 されるので fixture の体数を揃えないと `agents-mismatch` が立って wave 判定が抑止される** — 実装中にこれで 2 件落ちた

## [2.87.0] - 2026-08-24

`inflated_axes` の語彙寄せが payload 生成時に適用されず、**`intended` が `unknown` に落ちていた**（GitHub issue #167）。

実測（`2026-08-24T02:34:04Z` / PR 398）ではレポート本文の自己申告が `intended` 2 + `pre-existing` 1 なのに、payload は `base_derived: 1` / `unknown: 2`。正しくは `base_derived: 3` / `unknown: 0`。**review 側の型付きサンプルは現時点で 1 件しかなくそれがこの回**なので、`base_derived` を 8% と読むか 23% と読むかで #150 の評価が変わる。

原因は**対応表の置き場所**。`orchestration-measurement.md ## 16` の深い位置にはあったが、payload を組み立てるのは両 SKILL の Step 6 で、そこには無かった。反証 agent が返す `axis` の語彙は 5 バケツより広い（8 値）ため、寄せる手順が実行者側に無いと落ちる。

### Added

- **`measurement_gaps` に `axis-unknown` / `demoted-unknown`**。`inflated_axes` / `demoted_types` の `unknown` が 1 件以上ある回に立てる。**合計の突合では寄せ漏れを検出できない** — 語彙内の値を `unknown` に落としても `severity_inflated` との一致は保たれるため、これが無いと寄せ漏れは静かに通る
  - **fail-fast にしない**。`unknown` は「軸が返らなかった」正当な回にも立つ値で、止めるとその回の計測が丸ごと消える（`agents-mismatch` と同じ判断。合計不一致を落とすのとは非対称で、あちらは内訳が本体とずれた時点で切り分けという用途自体が消える）
  - **上流（`demoted_types`）と下流（`inflated_axes`）で識別子を分ける**。是正先が違う（reviewer の型名 / 反証プロンプトの axis 語彙）ので、1 つに潰すと集計側が是正先を指せない
- **両 SKILL の Step 6 に対応表**（`pre-existing` / `intended` → `base_derived` ほか）。payload を組み立てる場所に置く

### Fixed

- **軸の語彙に寄せ先の無い 3 値があることを明記**。反証 agent の `axis` は 8 値（`unreachable | pre-validated | misread | pre-existing | intended | overstated-impact | miscategorized | none`）だが doc の対応表は 4 値ぶんしか書いておらず、`unreachable` / `pre-validated` / `none` の扱いが未定義だった。**これらは `severity-inflated` の軸ではない**ので寄せ先が無く `unknown` に落ちる、と定義した

### 補足

- 上流の `demoted_types` 側は実測で壊れていない（同じ回で `unknown 0`）。語彙が日本語の型名で対応表が同じ節にあるため。ただし同型の寄せ漏れは起きうるので検出は両方に入れた
- 影響を受けた実データ（PR 398 の回）は本リポジトリの `events.jsonl` には無い。正しい読み方は issue 本文に残してある

## [2.86.0] - 2026-08-24

`review:completed` にモデル世代を機械計測で載せる（GitHub issue #169）。**集計の最大の交絡因子が層別できていなかった。**

集計は `effort` / `size_tier` / `reviewer_effort_profile` で層別する設計だが、Opus 5 と 4.8 が混在した瞬間にこの層別が成立しない。実測では **2026-08-24 の 1 日で 3 サンプル中 2 件が 4.8** で、1 体あたり cache_read の 7,853k と 3,7xx k の差が **tier と世代で完全に交絡**していた（#156 の「深さのコストが下がった」と「4.8 だから軽い」が分離できない）。世代は事故ではなく**ユーザーが実行時に選ぶもの**（エイリアスは親世代を継ぐ / #170）なので、層別キーとして扱う。

### Added

- **payload に `models`**（`{schema, main, main_distinct, sub_distinct}`）。transcript の `message.model` からの機械計測で**自己申告は無い**（#154 の教訓）。`tokens` とは独立に載せる（窓が空振りしても世代は拾えることがある / `dispatch` と同じ流儀）。引けなかった回は `measurement_gaps` に `models`
  - **`main` は単一世代の回にだけ入る**。実行中に切り替えた回（実測: opus-5 → opus-4-8 → opus-5）と引き当て失敗はどちらも `null` で、集計側が mixed の別バケツへ落とす。**片方を代表値に選ばない** — 選ぶと交絡サンプルが単一世代の分布に混ざり、分離が永久に不可能になる
  - **`<synthetic>` は数えない**。実データ 160 transcript の走査で 11 件あり、素通しすると**単一世代の回まで `main_distinct` が 2 件になり mixed に落ちる**
  - **`sub_distinct` の複数値は混在の証拠ではない**。同一レビューで opus と sonnet が並ぶのはロール別ルーティングの設計どおりで、このフィールドは「エイリアスが親世代を継ぐ」前提が崩れた回（`CLAUDE_CODE_SUBAGENT_MODEL` が立っていた等）を事後に検出するための証拠
- **`review-retro.sh` の層別キーに世代を追加**（fleet 時間・体数 / severity_inflated の型別内訳 / 1 体あたり cache_read の 3 箇所）。**母集団に 2 種以上あるときだけキーへ足す** — 1 種しか無い期間まで割ると既存の `effort/size_tier` バケツが n=1 に砕けて中央値が読めなくなる。分割の目的は交絡を切ることであってキーを増やすことではない。旧版（`models` 無し）は `unrecorded` で、**既知の世代と同じバケツに入れない**（「たぶん opus-5 だった」は観測ではない）
- **`review-backfill.sh` に世代列**と、1 体あたり cache_read の世代別中央値。**全行が mixed の回でも内訳を出す** — 1 種だからと畳むと、上に出ている中央値が丸ごと比較に使えない行から出来ていることが表に出ない
- **呼び出し側が渡した `models` は捨てる**（fail-closed）。`models` は「自己申告が無い」ことが値の意味そのものなので、残すと transcript を引けなかった回に **LLM が書いた世代が機械計測のふりをして残る**（#154 の型）。両 SKILL の「スクリプトが注入するので渡さない」列挙にも追加
- **回帰テスト 19 件**（変異テスト 17/17 killed / 生存 0%）。transcript fixture が `message.model` を持っていなかったので既定で載せるよう直した — 落としたままだと publish が毎回 `models` 欠測になり、**欠測が既定の形としてテストに焼き付く**。混在・`<synthetic>`・sub 0 体・空文字・旧版の 5 経路を明示的に作る

## [2.85.3] - 2026-08-24

`review-backfill.sh`（v2.83.0 / v2.85.0）の検証不足の解消。CI の変異スモークと nightly（#165）が**生存 13 件をすべてこのスクリプトで**検出していた。

### Added

- **回帰テスト 9 件 → 26 件**。原因は systemic で、**テストが全部 `--json` 経由**だったこと。既定の人間向け出力（集計行・表）が主インターフェースなのに一度も assert しておらず、突合の一致数・中央値・ギャップ内訳の抽出条件が丸ごと未検証だった。加えて `--projects` はテストを書かずに足していた
  - 既定の探索経路（`--logs` 省略時）/ ログ不在時の `exit 0` / 値を取るフラグ 2 つの引数ガード
  - agent の**起動時刻は先頭行**（末尾を採ると窓の判定が終了時刻になり、窓内で起動した回が「transcript 無し」に化ける）
  - dedup が **payload のキー順に依存しない**（複数ログ合算で母数が水増しされる。実測で ad-hoc 集計が n を倍にした）
  - 窓の**両端**と混入判定帯の境界（片側だけ書くともう片方の境界変異が生き残る。`subTest` で両端を回す形にした）
  - 出力の値まで見る（行の存在だけだと既定値の潰し方の変異が「行は出るが 0」で生き残る）

### Fixed

- **並び順のテストが空振りしていた**。2 件目のイベントの窓が transcript を外れて **1 行しか出ておらず**、「ts 昇順である」の表明が `[x] == sorted([x])` に退化していた。前提（2 件とも窓を作れている）を先に assert する形に直した

### Changed

- 到達不能な 2 行に `# mutation-ok:` を付けた（`inter_wave_agent_sec` / `inter_wave_idle_sec` は `measure-tokens.sh` が必ず同時に入れるので、片方だけ在る dispatch は生成経路が無い）

## [2.85.2] - 2026-08-23

### Changed

- **`design-notes/pending-optimizations.md ## 5` に「次の 1 回で取ること」を追記**。effort profile の A/B は **34 版・24 レビューで arm B の実行が 0 回**（`reviewer_effort_profile` は uniform 24 / differentiated 0）で、上の手順が「同一 PR で 2 回流す」を要求していて重いのが理由と思われる。**arm B は 1 run の中で高密度観点＝`high` / 低密度観点＝`medium` に割れるので、ペア実行なしで同一 diff の対照比較ができる**（ペアが要るのは recall の判定だけ）。次の self-review で userConfig を指定するだけで取れる形に手順を落とし、比較用のベースライン（uniform / high / medium の fleet 分布）も併記した

## [2.85.1] - 2026-08-23

### Changed

- **`orchestration-guide.md ## 0`（一括発行規約の正本）が検出手段を `dispatch.verdict == "serial"` だけと書いたままだった**。v2.84.0 でその不足（3 連続を要求するため「reviewer 5 体のうち 1 体だけ先に出した」型を取り逃す）を見つけて `wave-split` を足したのに、**規約の本体側が古い保証を約束し続けていた**。3 経路（`serial` / `explorer_waves` / `wave-split`）の射程と、どれも事後計測で実行中には止まらないことを明記した

## [2.85.0] - 2026-08-23

`wave-split`（v2.84.0）の発生率を**サンプル待ちせずに**判定できるようにした。後付けツールを作った当のセッションで、新しい信号だけまた待ちにしていたのを回収した。

### Added

- **`review-backfill.sh` が `waves_expected` / `wave_split` を出す**。式の正本は `publish-review-event.sh` で、こちらは後付け用の複製。**両実装の一致は回帰テストで縛る**（同セッション中に `declared` を意味から再構成して偽の食い違いを出した実例があるため、publish が書いたイベントをそのまま後付けに読ませて突合する）
  - このマシンでの初回判定: **判定可能 6 件 / 検出 2 件 / 偽陽性 0**。うち 1 件（`[1,1,5,3]` の reviewer 分割）は既存の 2 経路（`verdict: serial` / `explorer_waves`）が両方とも取り逃していた回
  - ただし skeptic の fallback 起動は payload から識別できないので、**「偽陽性 0」は fallback 経路が試されたことを意味しない**。WARN 化はまだ保留
- **`--projects`**（transcript の探索先を明示）。`--logs` で他リポジトリのイベントを混ぜても transcript は別 slug にあるため既定では解決できない。**暗黙に全 slug へ広げない** — 同時刻に別リポジトリでレビューが走っていると窓が重なった別セッションを掴みうる。なお本マシンでは n は増えなかった（他リポジトリの 33 件は transcript ではなく**区間欠測**で落ちている）
- **回帰テスト 3 件**（式の一致 / `end` 欠測 / 上記の付随）

### Fixed

- **末尾 wave の `end` が欠測した回に `TypeError` で途中まで出力して落ちていた**（v2.83.0 で混入）。`end` は wave 内に終了時刻を取れない体が 1 体でもいれば `None` になる（`measure-tokens.sh` の縮退 / #153）。実データが全部埋まっていたため表に出ておらず、**式の一致を見る結合テストを書いて初めて踏んだ**

## [2.84.1] - 2026-08-23

v2.84.0 の CI（変異スモーク `--strict`）が拾った生存 1 件の解消。**ローカルの回帰テストは全件緑だった** — 変異テストでしか見えない穴だった。

### Added

- **`waves_expected` の境界テスト 2 件**（explorer 0 体 / verify 0 体）。既存テストが全部 explorer 1 体・verify 1 体だったため、`_agents_n("explorer") > 0` を `>= 0` に広げる変異（＝**常に 1 wave 多く見込む**）が生存していた。広げると `[5,1]` 型（explorer 無し）の分割が**丸ごと見えなくなる** — 見込み過多は偽陽性ではなく**検出漏れ**として出るので、鳴らないこと自体が正常と区別できない
- `verify` 側の境界も独立に表明した（CI は `--max 5` のサンプリングなので今回の抽選には入っていないが、nightly の深い方で拾われる位置にある）

## [2.84.0] - 2026-08-23

一括発行違反（`orchestration-guide.md ## 0`）の**全層検出**。既存の 2 経路がどちらも一部しか見ておらず、**実測で fleet span の 20%（9 分）を失った回が「正常」と判定されていた**。

### Added

- **`dispatch.waves_expected`（publish が注入）と `measurement_gaps` の `wave-split`**
  - 既存の検出は ①`dispatch.verdict == "serial"`（**単独 wave 3 連続**を要求）②`agents.explorer_waves`（**explorer 層しか数えない**）の 2 つで、**「reviewer 5 体のうち 1 体だけ先に出した」型を両方とも取り逃す**。実測 `2026-08-22T04:09` の回は `bug-detection` だけが 9 分早く単独発行され、`wave_sizes` が `[1,1,5,3]`・`max_solo_run` 2 で `layered`（正常）判定だった。一括なら `max(505s, 822s)` で済むところを `505 + 36 + 822` 払っている
  - 期待本数は `(explorer が 1 体以上 ? 1 : 0) + 1 + (verify が 1 体以上 ? 1 : 0) + (round2 が 1 体以上 ? 2 : 0)`。**窓を切った実サンプル 6 件で 6/6 正解・偽陽性 0**（既知の違反 2 件を両方検出）
  - **層の同定はしない。** `subagents/*.meta.json` の `description` で層を分類する案を実データで検証して**棄却した** — 書式が LLM の自由文で安定せず（実測 25 セッションで大半が分類不能。`reviewer bug-detection` / `Review CLAUDE.md compliance` / `R1 bug-detection` / `doc 整合性レビュー（R1）` が混在）、分類器は**静かに何も検出しない**方向に倒れる。さらに窓を切らないと別レビューの agent を数え、Round 2 の正当な分割も違反にする（実測で両方の偽陽性を確認）
  - **`agents-mismatch` の回では立てない**（期待は `agents` の自己申告から作るので、申告が壊れた回に重ねると原因の違う 2 つの信号が混ざる）
  - **まだ WARN は出さない。** skeptic の fallback 起動（`triage-dynamic-gates.md ## 8.5` / 真に単独 wave になる唯一の正規経路）を見込むと実測済みの違反を両方取り逃すため見込んでおらず、**その偽陽性がどれだけ混ざるかを測るのが本 gap の目的**（`agents-mismatch` と同じ「まず発生率を測る」段階）
- **回帰テスト 6 件**（`WaveSplitTest`）。検出 / 正準形で鳴らない（偽陽性ガード）/ Round 2 の見込み / `agents-mismatch` での抑止 / `waves_expected` が常に載る / fail-fast しない

## [2.83.1] - 2026-08-23

nightly の変異テストが検出した生存 8 件（GitHub issue #164 / #161 の打点補完コード）を解消した。**生存 = その挙動を検証していない**。

### Added

- **`durations` の marker-wins を `t1` にも表明した**。`we` / `w` しか見ていなかったため、`t1` 行の `&&` を `||` に緩める変異（＝**実打点を補完値で上書きする**）が生存していた。補完は欠測の穴埋めであって上書きではない、という契約の当のところ
- **値を取るフラグの引数ガードを 4 つすべてに広げた**（`--pr` / `--derived-t1` / `--derived-explore` / `--derived-wave`）。publish は `--derived-*` を 3 つ並べて渡すので、**単独で渡す形が結合テストから一度も通らない**。`--derived-t1` だけ表明していたため他 2 つの境界変異が生存していた
- **`late-publish` の境界（ちょうど 10 分）を両側で表明した**。既存テストは 30 分と 0 分だけで、境界を 1 つ狭める変異が生存していた。片側にずれると**契約が壊れた回を正常として集計に入れる**

### Changed

- **等価変異 5 件に `# mutation-ok:` を理由つきで置いた**（`publish-review-event.sh`）。いずれも上流の不変条件から到達しない経路: `wave_clock` は `None` か非空リストしか来ない（`measure-tokens.sh` は `waves_by_msg` が空なら `None` を出す）/ `ok()` の `v is None` は呼び出し側が同じ式を代入するので出力が変わらない / `ok()` の `t0` 下限は窓を `since-t0` に限定したので到達しない（既存マーカーが `if` 行にしか無く `return` 行が素通りしていた）/ explorer wave 突合の `break` 2 つは `n` が 1 以上で acc が狭義単調増加するため

## [2.83.0] - 2026-08-23

publish 済みイベントに transcript から計測を後付けする CLI を追加した。**サンプル待ちで止まっていた計測 issue の母数を、新しくレビューを回さずに増やす**ための道具（#153 は n=1 から 6、#156 は n=2 から 7 になった）。

### Added

- **`scripts/review-backfill.sh`** — `review:completed` の窓（`[t0, t2]`）を payload の `duration_*` から逆算し、生き残っている `subagents/agent-*.jsonl` に対して `measure-tokens.sh` を回して `dispatch` / `tokens` を後付けする。読むだけで **publish はしない**
  - **窓が汚れる回は捨てる**（誤値より欠測）: ①区間欠測で窓を作れない ②窓の外にも同セッションの agent がある（`--since` に上限が無いので別レビューが `wave_clock` の末尾に入る。実測で 1 セッションに 3 レビューが入った回を踏んだ）③`max_inter_wave_sec` が 2 時間超（窓が別レビューを内包。実測 27 時間）。**除外は理由ごとに件数を出す**
  - **`agents` の突合式は `publish-review-event.sh` の `declared` と同一**（allow-list の 5 キー + `recall_skeptic` / `meta_reviewer` の `fired`）。実装時に deny-list で書いて、契約外の `skeptic` キーを足し `-1` の偽の食い違いを出した。#154 が検知したい信号と同じ形のノイズなので回帰テストで固定した
  - `orchestration-measurement.md ## 18.1` に「後付け値を publish しない / retro に混ぜない」を含む運用を書いた
- **回帰テスト 7 件**（`ReviewBackfillTest`）。除外の 3 経路・突合式・ログ不在の fail-fast・0 件時の JSON 契約・0 件を「計測が壊れている」と読ませない文言

### Changed

- **transcript の project ディレクトリ導出を `lib/review-paths.sh` の `review_project_dirs` に集約**した。`measure-tokens.sh` にインラインで書かれていた式を切り出し、`review-backfill.sh` と共有する（複製を作らない / CLAUDE.md）。挙動は従来と同じ（cwd 側 + `--git-common-dir` の親の 2 候補）

## [2.82.3] - 2026-08-22

#153 Phase 2 の判定。**末尾 1 体 wave は現状維持**とし、実測ベースライン（`orchestration-measurement.md ## 15`）に fleet の内訳を追記した。

### Changed

- **`max_inter_wave_sec` を「次の wave の費用」と読む誤りを doc で名指しで禁じた**。この値は **wave N 起動 → wave N+1 起動**なので、**wave N+1 がまだ起動していない区間**を含む。#153 起票時はここから「反証 1 体を起動するために fleet の 56-70% を払っている」と読んでいたが、`wave_clock` で末尾 wave の `end - start` を直接測ると **中央値 14.8%（11.6〜25.5% / n=3）**。実測 `[5,1]` の回で `max_inter_wave_sec` は span の 74.5% を占める一方、末尾 1 体そのものは 25.5% で、残りは wave 1 の reviewer 5 体が回っていた時間だった。**指標の読み違えで打ち手の期待値を 4 倍に見積もる**経路なので、正本側に禁止として置いた
- **`## 15` の「explorer 以降の wave 間隔」を内訳 2 行に割った**（更新の条件として本節自身が予告していたもの）。前 wave の agent 実行が **中央値 89.0%（78.1〜93.5% / n=6）**、orchestrator の統合作業が **中央値 11.0%**
- **fleet 全体の分解を追記**。orchestrator の待ちは **中央値 8.4%・最大 14.3%（n=6）**で、**fleet の約 92% は agent が回っている時間**。往復削減で縮む上限がここだと明示した。壁時計の打ち手は wave の本数ではなく 1 体あたりの実行時間（#156）にあることを行き先として書いた
- `triage-guide.md ## 7` の「内訳の分離は GitHub issue #153」を、分離済みの参照に更新した
- **`design-notes/pending-optimizations.md ## 11` に「末尾 1 体 wave の廃止 — 採らないで決着」を追加**。末尾 1 体は既定 high では**反証レイヤー本体**（`## 9` の meta 由来追加バッチではない — 既定 high では meta が走らない）で、#150 の実測では報告 10 件中 3 件を降格している。14.8% と引き換えに落とすものが大きい。`## 4`（explorer wave 廃止）の「wave を削るなら見るのは reviewer → 反証 の間」も、決着済みの参照に更新した

### Notes

- 上記の実測のうち **fleet 分解と末尾 wave 占有率の 2 行は後付け値**。`wave_clock` は payload に載せない契約（`## 16`）なので、生存している `subagents/agent-*.jsonl` に `[t0, t2]` の窓をかけて事後に算出した。`review-retro.sh` には出ない点を表に明記してある
- 母集団は **self-review / high / medium に偏っている**（6/6）。review 側の wave 構成では内訳が変わりうるので、次の更新条件を「review 側 5 件」に置いた

## [2.82.2] - 2026-08-22

### Fixed

- **`ok()` の docstring が散文に比較演算子を書いており、変異テストが等価変異として拾って CI（`--strict`）を落としていた**。変異ツールはコメント行（`#` 始まり）を除外するが、**`.sh` 内の python ヒアドキュメントの docstring** は `#` で始まらないので除外の対象外。説明文中の `v >= max(t0, lo)` がそのまま演算子として書き換えられ、挙動は変わらないので**必ず生存する**。「以上」「以下」と日本語に置き換えた（`<` / `>` 単体は変異対象外なので影響を受けるのは 2 演算子だけ）。同じ罠を次に踏まないよう root CLAUDE.md の Gotchas にも追記した

## [2.82.1] - 2026-08-22

v2.82.0（#161）のセルフレビューで検出した欠陥の修正。反証レイヤーで 15 件を検証し **confirmed 7 / severity-inflated 6 / refuted 2**。

### Fixed

- **`t0` 打点が欠測した回に、無関係な agent の時刻で `t1` を補完して誤値を publish していた**。`t0` が無いと `measure-tokens.sh` は `--since` なし＝**セッション全体**を窓にするため `wave_clock` に同一セッションの別作業の agent が混ざる。しかも `ok()` は `t0` 欠測だと下限チェックを飛ばすので、**何時間も前の起動時刻**がそのまま `t1` になっていた（実測: 本来 10 分の回が `duration_fleet_min` 120 分）。**#161 が守ろうとした「縮退先は欠測であって誤値ではない」を #161 自身が破っていた** — しかも `derived_markers` に載るので retro では最も信頼度が高いラベル付きの過大値として集計に入る。補完の実行条件を `window == "since-t0"` に限定した（`wave_clock` が「この回の agent だけ」であることの担保は窓しか無い）
- **`payload.agents` が truthy な非 dict のとき未捕捉 `AttributeError` で補完機構が丸ごと no-op になっていた**。`or {}` は falsy しか吸収せず、`.get()` が `try` の**外**にあった。同ファイルの payload 構築側は元から `isinstance` で正規化しており、新規ブロックだけが不変条件を落としていた。`agents` は SKILL テンプレートを LLM が埋めるフィールドなので、**payload が荒れている回＝打点も落ちやすい回**で優先的に落ちる経路だった
- **explorer wave が最終 wave より後に終わる回で `duration_explore_min` と `duration_synthesis_min` が重なっていた**。`wave_clock` は **start でソート**されているので `clock[-1]` は「最後に起動した wave」であって「最後に終わった wave」とは限らない。`we > w` なら explorer 側を欠測に倒す
- **補完の異常終了が「補完対象が無かった」と区別できなかった**。両方が `derived_markers: []` に潰れ、retro が機構の失敗を「補完条件を満たさなかった回」として数えていた。`measurement_gaps` に `derived` を立てる（同型の状況で `dispatch` / `diff-digest` / `tokens` が既に取っている扱いに揃えた）

### Added

- **回帰テスト 13 件**。v2.82.0 のセルフレビューは**新設したガードの変異 8 件が 8 件とも生存**することを実測で示していた（`span()` の負クランプ / 非数値スクラブ / `ok()` の下限 2 本 / explorer-wave の marker-wins・`end` 完全性・bool ガード / retro の補完内訳）。**肯定系（補完が効く経路）は守られていたのに、`## 14` の原則を実際に守っている行だけが全部テストの射程外**という非対称だった
  - `--derived-*` は usage に載った公開 CLI なので、`durations` の **stdout を直接見る**テストを足した（従来は returncode しか見ていなかった）
  - retro のテストは `measurement_gaps` と `derived_markers` に**同じ識別子**を入れていたため、`assertIn(..., out)` が既存の「欠測内訳」行だけで満たされ、補完内訳を丸ごと殺しても緑だった。fixture を非対称にし `derived_line()` で行を絞る
  - `ok()` の `t0` 下限は窓の限定で publish 経路から到達しなくなったので `# mutation-ok:` で明示的に外した（防御としては残す）
  - **等価変異を 2 件踏んで fixture を組み直した**: ①explorer 群の `end` 完全性は explorer が **2 wave に割れた形**でないと `wave_clock` 側が既に `end=None` に倒しており、ガードを外しても結果が変わらない ②bool ガードは `True == 1` なので**先頭 wave が 1 体**でないと累計が一致しない。どちらも「テストは書いたが検証していない」状態だった
  - `durations` 側の marker-wins（publish とは独立した二段目）は結合テストから到達しないので、**CLI を直接叩く**テストで表明した
  - **修正した 12 経路すべてで「実装を壊すとテストが落ちる」ことを実測で確認**した

### Changed

- **`timeline()` を `ScriptTestBase` へ移した**。計測ファイルの書式を組み立てる helper が 2 つ（`DerivedMarkerTest.timeline()` / `LatePublishTest._stale_timing()`）になっており、マーカー行書式が変わると直す箇所が 2 つになる。後者を前者の薄いラッパにした
- **doc の陳腐化 4 件**（v2.82.0 が既存記述を偽にしたもの）: `## 13.1` のサブコマンド列挙に `epochs`（8 → 9）/ `## 14` の `duration_synthesis_min` 行と publish 算出行に補完の但し書き / `## 14` の表の `explorer-wave` に埋めない条件 2 つ / **`## 16` の `measurement_gaps` 定義**（「`duration_*` が `-1` になった理由」→「打点規約が守られたか」。直下の `derived_markers` 行と正面から矛盾していた。**SSoT pin を打ち直した＝節を再確認したはずなのに残した**）
- **コメントが実装より強い保証を謳っていた 3 件**を実装に合わせた: `ok()` の docstring（`t0 <= lo` は未検査 / 欠測側は制約なし）/ `epochs` の存在理由（`we <= w` は検算していない）/ 実測値と射程解釈の二重記載を `publish-review-event.sh` 側を正本に一本化（数字を 2 箇所に書くと更新漏れで食い違う）

## [2.82.0] - 2026-08-22

### Added

- **打点が落ちた区間を agent transcript の実測時刻で埋める**（GitHub issue #161）。区間打点（`review-timing.sh mark`）はオーケストレーターの記憶に依存しており、実測で **v2.62.0 以降の 10 件中 5 件が 1 つ以上落としていた**（`t1` 1 / `wave` 2 / `explorer-wave` 2 / `t2` 1）。結果として `duration_explore_min` が 4/10・`duration_synthesis_min` が 3/10 で欠測し、**#156 が基準値の裏付けに使った回と #153 が初の `schema 3` サンプルにした回が、どちらも打点漏れで区間内訳を欠いていた** ——打ち手を決めるための 2 サンプルが、計測基盤の穴で削られていた
  - **#135 / `pending-optimizations ## 8` が残していた側**。あの項の動機は「①一括発行違反が検知できない ②打点漏れで区間が欠測する」の 2 つで、①は #142 が `dispatch` を transcript から機械計測して解決済み。**②は手つかずで、Agent hook 案の「発火するか確認できていない」というブロッカーの後ろに残っていた**。しかし #142 / #153 が読んでいる `subagents/agent-*.jsonl` には、hook で取ろうとしていた時刻が既に入っている——**新規 hook を足さずに既存の事後計測経路で埋まる**
  - `measure-tokens.sh --json` が `wave_clock`（wave ごとの `{n, start, end}`）を返し、`publish-review-event.sh` が `review-timing.sh durations --derived-t1 / --derived-explore / --derived-wave` へ渡す。**payload には絶対時刻を載せない**
  - 補完するのは `t1`（最初の agent 起動）/ `wave`（**最終 wave** の終了）/ `explorer-wave`（先頭から累積して `agents.explorer` に**ちょうど一致**する wave 群の終了）の 3 つ。**`t2` / `t0` は補完しない** — メイン文脈のイベントで agent transcript に現れず、publish 時刻からの逆算は `orchestration-measurement.md ## 14` が禁じている当のもの
  - **`## 14` の「逆算による補完はしない」は撤回していない**。あの禁止の射程は *publish 時刻からの推定*（＝誤値）で、ここで使うのは実測時刻。両者を分ける線は「**その時刻が実際に観測されたか**」であって「補完したかどうか」ではない、と doc 側で明示した
  - **explorer wave の同定は突合であって推定ではない**。体数の累計が一致しない回（explorer を複数 wave に割った回・Round 2 の追加 explorer が混ざった回）は埋めない。「先頭 wave = explorer」と決め打つと、区間が別物に化ける
  - **縮退の向き**: `dispatch` が判定できなかった回（`unresolved` あり）は一切埋めない / 最終 wave の体が 1 つでも終了時刻を持たなければ埋めない（#153 と同じ）/ `t0 <= 補完値 <= t2` を満たさない値は採らない。`durations` 側にも**負の区間を `-1` に倒す**二段目を入れた（打点だけなら時刻は単調増加なので起こりえず、負が出るのは補完値の矛盾か時計のずれ）
- **`derived_markers` を payload に追加**（識別子の配列 / 常に載る）。**`measurement_gaps` は消さない** — 打点漏れ率そのものが観測対象（#123 B）で、補完で消すと「打点規約が守られているか」が見えなくなる。2 つを分けることで**「区間の欠測率」と「打点漏れ率」が分離して読める**
- **回帰テスト 11 件を追加**（補完の 4 契約 + retro の待ち行 3 状態 + 引数ガード）。変異テストのスモーク（`--max 6`）で生存 1 件を検出して潰した — publish は `--derived-t1 / --derived-explore / --derived-wave` を並べて渡すため、**単独で渡す形が結合テストから一度も通らず**、境界を 1 つ狭める変異（`$# -ge 2` → `-gt 2`）が生き残っていた
- **`review-retro.sh` の計測の健全性に補完済みの内訳を追加**。待ち行は 3 状態を出し分ける（①フィールドを持つ回が 0 = 旧版のみ ②持っているが 1 件も補完していない ③補完あり）。②を「判定対象なし」に潰すと**補完機構が入っているのに一度も効いていない**を見逃す（#153 / #156 で同型の縮退を踏んでいる）

### Changed

- **`publish-review-event.sh` の計測フィールド収集の順序**を「トークン計測 → 補完値の算出 → `durations` → late-publish 判定 → 窓の命名」に入れ替えた。`durations` が `measure-tokens.sh` の結果に依存するようになったため。`TOKENS_WINDOW` の `since-t0-late` への書き換えだけが late-publish 判定に依存するので、そこを最後に回して循環を解いた
- **`measurement_gaps` の WARN 文言**を「打点由来は対応する `duration_*` が -1」から「実測時刻で埋まらなければ -1」に修正し、補完できた識別子を同じ行に出すようにした（補完後は前者が成り立たない）

## [2.81.0] - 2026-08-21

### Added

- **`review-retro.sh` に複数ログを合算する `--logs` を追加**（GitHub issue #160）。**判断に足りるサンプル数はリポジトリを合算しないと出ない**のに、ログ探索は自リポジトリ（`--git-common-dir` の親 + main root）に固定されていた。実測でマシン全体 91 件のうち 70 件が単一リポジトリに偏っており、**シグナルのサンプル数下限**（skeptic `fired >= 15` / meta `fired >= 10`）に他のリポジトリが単独で届くことは構造的に無い。結果、直近の計測 issue（#150 / #153 / #154 / #156）は**すべて手で `events.jsonl` を連結してから**書かれていた ——「LLM に毎回 jq を組ませない」ためにスクリプト化したのに、合算するときだけ手で組み直していた
  - **探索はしない**（`--all-repos` は探索範囲の規約を決める別の判断）。渡したファイルだけを見るので、どの母集団で判断したかが履歴に残る。`--logs a b c` は後続の非フラグ引数をすべて取るので `--logs ~/Projects/*/.claude/events.jsonl` とシェルの glob を直接渡せる
  - **読めないパスは exit 2**（判定不能）。明示指定の誤りを「サンプルが少ない」に化けさせない
  - **重複は 2 段で落とす**: 同一ファイルの重複指定（glob の重なり）はパスの実体で畳み、同一イベントが別ファイルにある場合（worktree へコピーされた `events.jsonl`。実測で 3 本が同じ 70 件を持っていた）は `ts` + `plugin` + payload 全体で落とす。前者を畳まないと**ログ別件数の合計が n を超える**表示になる
- **どのログから何件採ったかを必ず出力する**（`--logs` の有無を問わず。text と `--json` の両方）。「⚠️ が出たときだけ行動する」契約は母集団が言えて初めて成立するが、件数だけでは母集団が再現できなかった（#150 の「83 件」と #160 の「91 件」がどのファイル由来か不明）。0 件のログも列挙する（「見ていない」と「見たが 0 件」は別）

## [2.80.0] - 2026-08-21

### Added

- **自己申告の `agents` と機械計測の `dispatch.agents` の食い違いを publish が検知する**（GitHub issue #154）。実測で **review 側だけ内訳合計が 3 割足りない**（dispatch 28 対 内訳 19 / 27 対 20。self-review は 6/6 件で完全一致）。`agents` は**体数中央値・体数 vs fleet の相関・`sub_output_k` との相関すべての分母**なので、片方の skill で取りこぼすと skill 間の比較が成立せず、#150 の非対称（`severity_inflated` が review 84-90% / self-review 50%）を「体数の差」で説明できるかどうかも検証できない
  - 突合は `explorer + reviewer + specialist + round2 + verify` に**動的層の `fired` ぶんを足して**から行う（`agents` は meta / skeptic を含まない契約のため。補正しないと self-review まで恒常的にずれ、review 固有という信号が埋もれる）。`verify_findings` / `explorer_waves` は体数ではないので足さない
  - 食い違ったら `measurement_gaps` に **`agents-mismatch`** を積む。**fail-fast にしない** — 差の存在自体が観測対象で、publish を止めると計測が丸ごと消える（`inflated_axes` の合計不一致を落とすのとは非対称）。**まず発生率を測る**段で、原因の特定と `agents` の機械計測化は次段（#154 の 2 / 3）

## [2.79.0] - 2026-08-21

### Added

- **動的層の `skip_reason` を publish 時に語彙検証する**（`missing_coverage` / issue #132 と同型）。正本（`orchestration-measurement.md ## 16`）は層ごとに語彙を決めているのに検証が無く、実測で `no-surface` が `surface-none` / `surface-not-detected` に割れていた（全リポジトリ 91 件中 3 件。**うち 1 件は #132 の対策より後**）。retro の skip 理由集計は `group_by` なので、綴りが割れると「どのゲートで落ちているか」がその件数ぶん消え、しかも**別バケツとして出るため集計上は欠測に見えない**。語彙外は publish せず `FATAL` で落とす（黙って正規化しない — 寄せ先を推測すると別の綴り割れを作る）。層をまたいだ流用（skeptic に `no-high-severity` 等）も弾く
- **`measurement_gaps` に `payload:<field>.skip_reason` を追加**。`fired=false` なのに理由が無い回（実測 8/49 件）は retro で `unknown` に化けるだけで、「書き忘れ」と「語彙に無い」を区別できなかった。**語彙外と違い寄せ先を推測できない**ので、落とさず可視化する側に置く（`payload:<field>.fired` と同じ流儀）

## [2.78.2] - 2026-08-21

### Changed

- **wave 単価の目安を実測に合わせ、数値の正本を `orchestration-measurement.md ## 15`（新設）に一本化した**（GitHub issue #155）。Phase 0 が提示していた「wave あたり 6〜16 min」は実測（`dispatch.max_inter_wave_sec` n=5 で 14〜34 分）と 2 倍以上ずれていた。**単一の数字では表せない** — explorer wave だけが 6 分（`duration_explore_min` n=29）で安く、外しているのは reviewer → 反証 の間なので、`explorer 約 6 min / 以降 14〜34 min` と層で分けて出す。`triage-guide.md ## 5 / ## 5.1` と `triage-dynamic-gates.md ## 9` / `pending-optimizations ## 7` は提示・参照に留め、数値を二重に持たない
- **`pending-optimizations ## 4`（explorer wave の廃止）を「採らない」で決着させた**（同 #155）。保留条件「`duration_explore_min` が貯まって wave 単価が分かってから判断する」は n=29 で満たされ、**explorer wave は直列 wave の中で最も安い**（6 分 vs 14〜34 分）ことが分かった。廃止で減るのは 6 分だけで reviewer の探索量は増えるため、トレードオフの向きが「採らない」に確定した。再検討の条件を明記してある

## [2.78.1] - 2026-08-21

### Fixed

- **`per_agent_buckets` のガードが片側だけ `null` の payload で落ちうる経路を回帰テストで塞いだ**（nightly 変異テストが検出 / GitHub issue #157）。`sub_cache_read_k` だけ `null`（＝ `measure-tokens.sh` が cache_read を返せなかった回）で `cr is None` より先に `cr < 0` を評価すると `TypeError` になり、retro は `set -uo pipefail`（`-e` なし）+ 末尾 `exit 0` なので **rc 0 のまま出力が途中で切れる**。
- **v2.78.0 が dispatch 側の同型（`test_wave_gap_survives_a_half_missing_payload`）だけを塞いでいた**。同じ失敗モードが同じ版の中に 2 箇所あり、片方しか見ていなかった。ローカルの変異テストは直前コミットの変更行しか対象にしないため出ず、nightly（`--base` が 2 日前・39 変異）で初めて生存した。**「同型を 1 つ直したら、同じ形が他にないか grep する」** を手順に足すべきシグナル

## [2.78.0] - 2026-08-20

**セルフレビュー（`b4cbaac..HEAD`）で v2.76.0 / v2.77.0 の集計出力に欠陥 7 件**。反証レイヤーが 10 件中 7 confirmed / 3 降格。**足した計測自身が誤った打ち手を指す**型が 4 件で、うち 2 件は回帰テストが構造的に検出できない位置にあった。

### Fixed

- **`agent 側 N%` を回ごとの比の中央値にした**。旧実装は総和プール `sum(a)/sum(a+i)` で、**同じ行に並ぶ中央値と逆の結論を出す**（実測: `(10,90)(11,89)(12,88)(13,87)(3000,200)` で中央値は idle 支配なのにプールドは agent 85%）。外れ値 1 件で打ち手が反転する状態で、#153 が防ごうとした誤判断を集計側で再生産していた。隣の `per_wave`（体数/wave）と同じ流儀に揃えた
- **打ち手の提示に下限 `WAVE_GAP_MIN_N = 5` を掛けた**。旧実装は n=1 から `>= 60% なら末尾 wave の去就` を印字し、**その挙動を自分の回帰テストが固定していた**。同ファイルの他の打ち手行はすべて下限を持つ（`R_MIN_N` / `VERDICT_MIN` / `GAP_MIN_N` / skeptic `>= 15` / meta `>= 10`）。数値そのものは n=1 から出す（観測の可視化）が、支配側の判定は下限から。40-60% は「支配側なし」と明示する
- **「サンプル待ち」の原因断定をやめ、除外理由を件数で出し分けた**。else に落ちる経路は ①該当 schema 0 件 ②終了時刻の欠測 ③`batched` でギャップ無し の 3 つで、**③は一括発行が守られた回の常態**（1 wave ⇒ `inter` 空 ⇒ 必ず `(0,0)`）。目標状態に近づくほど「schema 3 待ち」の誤メッセージが恒久化していた。トークン側も同様（版が古い / `sub_agents` が 0・欠測で除算不可）
- **`per_agent_buckets` に版マーカーゲート（`TOK_CACHE_READ_MIN_SCHEMA = 2`）を足した**。フィールド在否での代用は今は等価だが、冒頭の層別の原則（版マーカーで切る）から外れており、待ち行が名乗る `schema 2` をコードが強制していなかった
- **`## 17` の `cache_read` 行が「前後比較の指標には使わない」のまま残っていた**。v2.76.0 が `## 16` に足した記述（重み付けコスト最大 / 基準値 5,039k と比べる）と正面衝突し、`## 18` の戻り先マップが読者をその行へ送る導線になっていた。#156 の目的そのものを打ち消す位置
- **欠測条件の記述が実装より広かった**。「取れない体が 1 つでも」→ 実装は**最大ギャップ直前の wave の体だけ**を見る（最終 wave の終了時刻は一度も参照されない）。`## 16` は SSoT pin された正本なので、doc に合わせて実装を狭める逆修正の温床だった
- **`## 18` の対応表に 3 行追加**（1 体あたり cache_read / 発行パターン / 最大ギャップの内訳）。「発行パターン」は v2.70.0 からの既存の穴
- **v2.76.0 / v2.77.0 が直した doc drift を版に記録していなかった**（`tokens` は review 限定、という v2.70.0 で撤回済みの記述の残存 / #143）

### Added

- 回帰テスト 9 本。**2 件は「変異させても全テストが通る」ことを実測してから書いた**:
  - `test_wave_gap_picks_the_largest_gap_not_the_first` — 既存 fixture が全部 2 wave（ギャップ 1 本）で `argmax` が恒等になっており、`i = 0` に変異させても全件 green だった。explorer → reviewer → 反証 は設計上 3 wave 以上なので主経路
  - `test_wave_gap_excludes_batched_zero_gap_without_dying` — `(a + i) > 0` を守るテストが無く、`>` → `>=` の変異が生存。回帰すると `ZeroDivisionError` だが `set -uo pipefail`（`-e` なし）+ 末尾 `exit 0` で **rc 0 のまま stdout が途中で切れる**。`signals()` の liveness ガード付き
  - 他 7 本: プールド比への逆戻り検出 / 下限未満で打ち手を出さない / 待ち行の理由出し分け（dispatch・tokens 両側）/ 版ゲート / 欠測とギャップ無しのカウンタが独立に効くこと / 片側だけ `null` の payload で落ちないこと / 支配側の判定が 60%・40% ちょうどを含むこと
- **除外理由のカウンタ 3 本と境界 2 つは、初回の変異テストで 5 件生存した**箇所。とくに「片側だけ `null`」は `a is None` を `a < 0` より先に評価する短絡が守っており、壊れると `TypeError` → **rc 0 のまま出力が途中で切れる**（本版が直した #3 と同じ縮退）。修正した欠陥と同じ失敗モードが修正コード自身に潜んでいた
- コメント推敲 5 件（`inf` は起きない・「末尾を読めば」が `max` 実装と食い違う・trip wire の失敗メッセージが版マーカー欠落を指したまま 等）

## [2.77.0] - 2026-08-20

**wave 間ギャップの内訳が分離されていなかった**（GitHub issue #153）。`dispatch.max_inter_wave_sec` は「wave N 起動 → wave N+1 起動」なので、**agent が回っていた時間**と**オーケストレーターの統合・dedup・scoring 時間**が合算されている。実測（n=5）では `wave_sizes=[6,1]` / `[4,1]` の回で**反証 1 体を起動するために fleet の 56-70%**（17.5 分 / 14.2 分）を払っており、支配側が分からないまま末尾 1 体 wave を消すと「wave を消したのに fleet が縮まない」を踏む。

### Added

- **`dispatch.inter_wave_agent_sec` / `inter_wave_idle_sec`**（`schema` を 3 へ）。**`max_inter_wave_sec` が報告している当のギャップ**の内訳で、**和は `max_inter_wave_sec` に一致する**（idle は引き算で出す — 独立に丸めると 1 秒ずれて「3 つ目のバケツがある」と誤読される）。取得元は #142 と同じ `subagents/agent-*.jsonl` で、**先頭を読めば起動時刻・末尾を読めば終了時刻**という対称性を使う（事後計測なので暴発しない）
- **終了時刻は timestamp 付き行が 2 行以上あるときだけ採る**。1 行しか無い回は `sub_last == sub_first` になり「起動と同時に終わった」と区別がつかない。そのまま使うと agent 実行 0 秒 → idle が総取りになり、**「オーケストレーターが遅い」という誤った打ち手**を選ばせる（#153 が縮退の向きとして禁じているのがこれ）。**最大ギャップ直前の wave に属する体**で 1 つでも終了時刻が取れなければ両方 -1（欠測）。他 wave の欠測は内訳を潰さない（wave 構成は起動時刻だけで決まるため）
- **`review-retro.sh` に最大ギャップの内訳を出す**。agent 側 `>= 60%` なら打ち手は末尾 wave の去就、`<= 40%` なら往復削減、という読み方を添える。欠測は分母から外す（0 に倒すと idle 支配の誤読）。schema 2 しか無い間は待ち行
- 回帰テスト 7 本（publish の内訳・欠測・はみ出し 3 / retro の集計・欠測除外・`agent 実行 0 秒`・待ち行 4）。変異テストは 10/10 killed だが**初回は 1 件生存**し、それが `agent 実行 0 秒` の回を分母から落としても誰も気づかない穴だった （＝ idle 支配の証拠を捨てて分母が agent 支配側に偏る。本 issue が避けようとしている誤読を集計側で作ることになる）

### 意図的にやらなかったこと

**末尾 1 体 wave（反証 / meta 由来の追加反証）に手を付けていない。** #153 が Phase 2 として切っているとおり、支配側が (a) agent 実行なら wave を減らす・(b) 作業時間なら往復を削る、と打ち手が正反対になる。分離した実測が貯まる前に当てると、直ったかどうかを事後に切り分けられない。

## [2.76.0] - 2026-08-20

**トークン計測が重み付け最大の項を落としていた**（GitHub issue #156）。`tokens` payload は `output` と main の `cache_write` しか載せておらず、コスト比で 45% を占める `cache_read` が観測の外にあった（`pending-optimizations.md ## 計測の基準値`）。実測（`2026-08-18T03:17Z` の self-review・9 体・レビュー区間のみ）では **sub の `cache_read` 単独で総コストの 38%**、1 体あたり 5,749k で基準値 5,039k から下がっていない。**規模キャップ（#96）は「広さ」を切っただけで、1 体あたりの読む量には一度も手が入っていない。**

### Added

- **`tokens.main_cache_read_k` / `sub_cache_read_k` / `sub_cache_write_k`**（`schema` を 2 へ）。`measure-tokens.sh --json` は元から返しているので取得経路の追加は無く、**落としていたのは publish 側**
- **`review-retro.sh` に「1 体あたり cache_read」を effort × size_tier で層別して出す**。総量だけでは「体数が多い」と「1 体が読みすぎ」を切り分けられず、tier は担当ファイル数を・effort は 1 体あたりの探索量を決めるので層別しない中央値は両方の交絡を負う（体数 vs fleet の r を tier 内で取るのと同じ理由 / #151）。`sub_agents` が 0・欠測の回は**除算せず落とす**（0 に倒すと集計が例外で死に、1 に倒すと 1 体あたりが総量に化ける）
- schema 1 のサンプルしか無い間の待ち行（黙ると「1 体あたりは問題なかった」と読まれる / #131 と同じ型の誤読）
- 回帰テスト 4 本（publish の値 1 / retro の層別・除算ガード・待ち行 3）

### なぜ観測だけなのか

削る候補（担当ファイルの絞り込み / 探索予算 / 体数）はどれも recall とのトレードオフを持つ。`pending-optimizations.md ## 10`（`class` で機械的に絞る）は既に「採らない」で決着しており、残る材料は `## focus-signals` の根拠ファイル側だが、**シグナルが出ていないファイルを構造的に落とす**ので recall への影響測定が前提になる。層別の実測が無いまま当てると、どれが効いたのか事後に切り分けられない。

## [2.75.0] - 2026-08-20

**上流較正の効果が review 側で出ていない**（GitHub issue #150）。tier・effort・ゲートを揃えても `severity_inflated` が review 84-90%（confirmed 6-12%）/ self-review 50-51%（confirmed 25-46%）と非対称で、PR レビューが `pre_major 50 → 報告 7 件`・4 本中 3 本が報告 0 件になっていた。**本版は打ち手ではなく観測**を足す（現状 n=14 で「型が的外れ」の証拠はまだ無いので、プロンプト修正を先に当てない）。

### Added

- **`adversarial_verify.inflated_axes`** — `severity_inflated` の**型別内訳**。反証エージェントは既に `axis` を返しているので、語彙に `overstated-impact` / `miscategorized` を足して `prompts/reviewer-common.md`「降格される典型パターン」の 4 型に対応させ、型ごとに数える（`pre-existing` / `intended` → `base_derived`）。**軸が返らなかった件は `unknown`** に落とし、publish が **合計 == `severity_inflated`** を fail-fast で確かめる（型が取れなくても件数は落とさない）
- **`below_threshold_counts.demoted_types`** — reviewer が `{{SEVERITY_THRESHOLD}}` を跨いで自分で降格した分の型別内訳。**`inflated_axes` と同じ語彙**にしてあり、上流降格と下流降格を同じ軸で並べて読める。合計が `below_threshold_counts` の合計を超えると fail-fast
- **`review-retro.sh` の型別内訳を skill 別に出す**。非対称そのものが観測対象なので skill を潰して合算しない。内訳が 1 件も無い間は待ち状態を 1 行出す（黙ると「型は取れている」と読まれる / #131 と同じ型の誤読）
- 回帰テスト 13 本（publish の検証 10 / retro の出力 3）

### なぜ観測だけなのか

`design-notes/scoring-rationale.md` が用意している切り分け（「型が的外れ」か「そもそも上流で直せない」か）は、**どの降格典型で落ちたかが payload に残っていない**ため進められなかった。仮説は「review 側の reviewer に base 文脈が構造的に届いていない」（self-review は変更意図をメインコンテキストが知っているが、review は PR diff から復元するしかなく、4 型のうち `pre-existing` / `intended` の判定材料が不足する）。**`base_derived` が支配的だと出れば、打ち手はプロンプトの表現ではなく「review 側に base 側の情報を渡す」になる** — その分岐をデータで決めるための計測。

## [2.74.0] - 2026-08-20

`review-retro.sh` の ⚠️ シグナル「体数と fleet 時間の相関が高い」が **tier 交絡で常時点灯**していた（GitHub issue #151）。全 9 リポジトリ n=83 の実測。

### Changed

- **体数 vs fleet 時間の相関を `size_tier` 内で計算し、発火条件を層別後の `r` だけで判定するようにした**。`size_tier` は体数（`triage-guide.md ## 7` の体数表）と fleet 時間の**両方**を決めるので、層別しない相関は tier の効果を体数の効果として計上する。実測で層別なし **r=0.592** に対し最大サンプルの medium（n=30）は **r=0.315** まで落ちる（`7 体 → 126 分` と `12 体 → 61 分` が同じ tier に共存する）
  - 層別なしの `r` は「tier 交絡を含む参考値」として表示だけ残し、**発火条件からは外した**。CLAUDE.md の「初回実行で偽陽性が出る warning は入れない方がまし」に該当する状態だった
  - tier ごとの下限は層別なしと同じ `R_MIN_N`（10）。**緩めると単発の tier が点灯する側に倒れる**ので、割れて判定不能になる tier が増える方を選んだ
  - 相関の式（Pearson）は変えていない。**層別の単位だけ**の変更で `review-retro.sh` 内に閉じる
  - `--json` に `agents_fleet_by_tier` を追加（`agents_fleet_r` / `agents_fleet_n` は後方互換で残置）
  - **`triage-guide.md ## 7` の再監視条件（`|r| >= 0.6`）の水準は変えていない** — 層別後の値が各 tier で貯まってから判断する（内訳: `design-notes/triage-rationale.md`）

### Added

- **回帰テスト 5 本**（`test_code_review_scripts.py`）。中核は **tier 内 r=0.000 / 層別なし r=0.944** という交絡だけを取り出した fixture で、シグナルが鳴らないことを見る。黙らせすぎ防止の liveness（tier 内 r=1.0 なら鳴る）と、**境界ちょうど**の 2 本（`n == 10` は判定する側 / `|r| == 0.6` は発火する側）を含む。境界は変異テストで `>=` → `>` が生存したため追加した（`r` がちょうど 0.6 になる整数 fixture を構成してある）

## [2.73.1] - 2026-08-20

### Fixed

- **`measure-tokens.sh` の `mutation-ok` 印を変異行と同じ行へ移した**（GitHub issue #152）。印は等価変異の理由つきで書かれていたが**直前の行**に置かれており、`SKIP_MARK` は行内しか見ないため無効だった（nightly で 40 件中 1 件だけ生存 = この行）。等価性の根拠自体は変わらない — `and` を `or` にしても、存在しない `meta_path` は `open` が `OSError` を投げて同じ「引き当て失敗」経路に落ちる

## [2.73.0] - 2026-08-19

**情報収集フェーズの往復を畳んだ**（GitHub issue #147）。16 回の実測で main は 1 レビューあたり **42 往復・cache_read 15M** を使う。`cache_read` は「往復回数 × その時点の文脈量」で決まるため、体数削減も分冊も往復数には効かない。`pending-optimizations.md ## 2`（main 側のバッチ化）は v2.49.0 以前の基準値で却下していたので、実測を材料に**部分的に撤回**した。

### Changed

- **self-review の Step 1 と 1.4 を 1 つの Bash 呼び出しにまとめた**（`review-timing.sh start` / base 検出 / `triage-signals.sh` / `detect-recent-review.sh` = **3 往復 → 1**）。review も Step 2 と 2.4 を畳んだ（**2 往復 → 1**）
  - **判断基準は「間に LLM の判断が挟まるか」**であって、コマンド同士が独立かどうかではない。後段が前段の**出力を読んで決める**なら分ける、同じシェルの変数とファイルを使うだけなら畳む。`detect-recent-review.sh` は `triage-signals.sh` が書いた diff ファイルを読むので**順序の依存はある**が、間に判断は無い
  - **`set -e` を張らない**規約を明記した。base 検出の `grep` は非マッチで exit 1 を返すので、`set -e` 下では `BASE=$(... | grep ...)` を含む `||` リストがそこでシェルごと落ち、**以降の 2 本を実行せずに終わる**（CLAUDE.md Gotchas の ERR trap family）。素で書けば BASE が空のまま次行のガードが偽になり、何が起きたかが出力に残る

### 含めなかったもの

- **機械層の先行実行（self-review 1.7）**。直前の 1.4 に「中止する」＝ agent を 1 体も起動せず終える経路があり、lint / 型 / テストを前倒しすると**中止しても払い戻せない実行時間**を先に払うことになる
- **review の Step 1**。`gh pr checkout` の失敗が中止経路で、失敗したまま `triage-signals.sh` を走らせると base branch の diff を掴む
- **main のバッチ化を一般則としては今も採らない**。畳める箇所はこの 2 つで打ち止めで、残りは「前の出力を読んで次を決める」形をしている

### 効果の見積もり（過大評価に注意）

issue #147 は「main は 1 往復あたり平均 350k」から 2 往復ぶんを見積もっていたが、**`cache_read` の往復単価はセッション後半ほど高い**（文脈量に比例するため）。今回畳んだのは**セッション中で文脈が最も小さい冒頭**なので、平均単価を当てると数倍過大になる。往復数でも main 42 往復のうち 2 本（≒5%）。**「往復を減らせば効く」は正しいが、減らす場所で単価が桁で違う** — 次に測るときの前提として `pending-optimizations.md ## 2` に残した。

SKILL 本文の増分は self-review +9 行 / review +5 行（常時読み込みのコストを払う側）。


## [2.72.0] - 2026-08-19

**空振りしやすい層の実験予算を絞った**（GitHub issue #144）。16 回の実測で **sub agent が重み付きコストの 71%**（103,015k / 145,411k）を占めるが、**一律の往復上限は打てない** — agent 別に見ると高コストな体ほど高価値で（冷や読み skeptic 1,956k で CRITICAL 1 件 / test-quality 1,646k で変異実証つき 3 件）、そこを削ると recall を直接失う。削るのは**空振りしやすい層**に限る。

### Added

- **`reviewer-common.md` に「実験予算」を追加**（適用範囲: **specialist のみ**）。ここでいう実験は**対象を実際に動かして挙動を確かめる行為**（実行 / exit code の観測 / 入力を変えた再実行 / 変異注入）で、既存の「探索予算」が縛る**読む量**とは別の軸
  - **実験は 1 経路につき 1 回**。網羅的な全数実測は求めず、**代表 1 ケース + 境界 1 ケース**で足りる。2 ケースで結論が出なければ打ち切って confidence を下げる
  - 根拠: `specialist-guardrail-bypass` が exit code を **16 通り全数実測**して「骨抜き無し」と結論した回が、重み付き **1,043k で指摘 0 件**だった。断定自体には価値があるが全数実測は要らない。specialist は「断定できなくても低 confidence で報告する」層なので、**確度を買うために払うコストの見返りが最も小さい**
  - **focus reviewer は対象外**。実プロセス・変異による実証は最も価値の高い指摘を出す層で、上限を課すと recall を直接失う（独立検証レイヤーは探索予算と同じく元から対象外）
  - 打ち切ったら `## unmet_information` に `実験打ち切り: <対象>` を 1 行残す（探索予算と同じ扱い。痕跡が無いと予算経由の recall 低下を事後に検出できない）

### Changed

- **全ファイルを渡してよい観点を 3 つに閉じた**（`cross-cutting` / `pattern-consistency` / `spec-compliance`）。いずれも**ファイル間の関係そのものが観点**で、部分集合では判定が成立しない。旧版はこれを「等」で開いていたため、`## focus-signals` に根拠ファイルを持つ観点まで**既定で全件に落ちていた**（実測: `claude-md-compliance` に全変更ファイルを渡した回が重み付き 857k で指摘 1 件）
  - 絞る材料が本当に無ければ全件でよいが、その reviewer の構成テーブル `指示` 欄に `担当: 全件` と書く。**判断して全件にしたのか既定で落ちたのかを区別できないと、この規約が守られたかを観測できない**（#142 と同じ「規約はあるが観測されていない」型を作らない）

### 採らなかった案

- **`class`（core/test/doc/gen）による機械的な絞り込み**。判断が要らず決定的だが、分類が `\.md$|(^|/)docs/` を doc とするため**プラグインリポジトリでは成果物が丸ごと doc に落ち**、`claude-md-compliance` の担当が空集合になる。`class` は `size_tier` を決めるための分類であって「誰が読むべきか」の分類ではない — 転用すると md が本体のリポジトリで後者だけが壊れる。→ `design-notes/pending-optimizations.md` `## 10`

プロンプト・ガイドのみの変更（スクリプト変更なし）。


## [2.71.0] - 2026-08-19

**検出 → 報告の歩留まりを「本文を書いてから捨てた」と「件数だけ返した」に分離した**（GitHub issue #146）。実測で検出 342 → 報告 91（26.6%）だったが、消えた 251 件が **(a) reviewer が本文を書いてから捨てられた**（＝出力トークンの純損失）のか **(b) `## below-threshold` で件数だけ返した**（＝#117 で既に節約できている）のか、集計から切り分けられなかった。`pre_adjust_counts` が両方を合算しているためで、この状態では**閾値注入が効いているかどうかを判定できない**。

### Added

- **payload に `below_threshold_counts` を追加**（`{blocker, critical, major, minor}` + `schema`）。`pre_adjust_counts` に足し込んだ `## below-threshold` ぶん**だけ**を同じ severity バケツで再掲する。`pre_adjust - below_threshold` が「reviewer が本文を書いて列挙した指摘」になる
  - **`pre_adjust_counts` は合算のまま据え置く**（schema 3 にしない）。列挙分だけに変えると既存 12 サンプルとの比較可能性が切れ、下流の jq も全部書き換えになる。合算 + 再掲なら**過去データはそのまま読める**
  - 版マーカー `schema: 1` は `SCHEMA_MARKERS` で**スクリプトが注入**する（手書きさせない / issue #125）。層のオブジェクトが落ちた回は `measurement_gaps` に `payload:below_threshold_counts` が立つ
- **`review-retro.sh` に「検出 → 報告の内訳」**を追加。`below_threshold_counts` を**持つ回だけ**で集計する（持たない回を混ぜると `pre` の母数だけ増えて (a) が過大に出る）。サンプルが 0 件の間は**歩留まりだけ出して黙らず**「分離にはサンプル待ち」と明示する（黙ると分離できていると読める / #131 と同じ型）

### Fixed

- **`below_threshold_counts` が `pre_adjust_counts` を超えたら publish を fail-fast する**。再掲が元を超えるのは定義上ありえず、pre 側への足し忘れか below 側の二重計上のどちらか。**分離がこのフィールドの唯一の用途**なので、汚染を通すと足した意味がそのまま消える（`missing_coverage` / `findings_class` と同じ位置・流儀）
  - 0 件でもキーを省かせない（「閾値未満が無かった」と「数えなかった」を 0 に潰さないため）
  - `pre_adjust_counts` が揃っていない回は突合をスキップする（契約の範囲外まで publish を止めない）

### Changed

- 両 SKILL のスコアリング手順 6 / `scoring-guide.md` / `orchestration-guide.md` に再掲の規約を追記し、`orchestration-measurement.md ## 16`（正本）に切り分けの式と 3 つの落とし穴を記録した — ①`pre_adjust_counts` を列挙分だけに変えない ②`below_threshold` は非 dedup の生合計なので差し引いた値と粒度が違う ③「本文を書いてから捨てた」は**負になりうる**（手順 1 の後に走る `recall_skeptic` / `meta_reviewer` が足すため）ので丸めない

テスト +13 件（publish 側の検証 9 / retro 側の集計 4）。


## [2.70.1] - 2026-08-19

**発行パターンの判定単位を wave に是正した**（GitHub issue #149）。v2.70.0 で入れた `dispatch` は、**規約を完全に守っていても 2 層以上のレビューが `serial` に落ちる**欠陥を持っていた。

### Fixed
- **`dispatch` の判定を wave 単位にした**（#149）。旧版は agent の起動時刻をフラットに並べて 120 秒閾値を当てていたため、**wave 間ギャップ（explorer → reviewer → 反証 という設計上正当な逐次実行。実測ベースライン 6〜9 分）を違反として数えていた**。実測でも v2.70.0 以降の 4 件すべてが `serial` になっていた
  - **wave は推定しない**。`subagents/agent-*.meta.json` の `toolUseId` を transcript の `tool_use` ブロックへ引き当てると、どのアシスタントメッセージから発行されたかが確定する。時間閾値も LLM の自己申告も要らない（`agents.explorer_waves` は打点の自己申告なので、打ち忘れた瞬間に違反の証拠も消えていた）
  - **束ねるキーは行の `uuid` ではなく `message.id`**。transcript は 1 メッセージを tool_use ブロックごとに別行へ分解して書くため、`uuid` で束ねると**一括発行した回まで「1 体ずつの wave」に見え、全件が `serial` に落ちる**（実装中に踏んで実データで気づいた）
  - `verdict` を `batched`（全体が 1 メッセージ）/ `layered`（層ごとの wave。**設計上正当**）/ `serial`（単独 wave が 3 連続以上）/ `single` / `unknown` に整理し、**警告は `serial` だけ**にした。`mixed` の廃止と併せて「⚠️ が出たときだけ行動する」契約を回復する
  - 閾値の根拠: 1 体だけの wave 自体は正当（設計上 1 体しか起動しないフェーズがある）。2 連続も skeptic → meta のような別ゲートの並びで説明がつく。**3 連続以上はこのパイプラインの層構造では説明できない**。上げ下げの判断材料として `waves` / `wave_sizes` / `max_solo_run` を payload に残す
  - **引き当てられない agent が 1 体でもあれば判定しない**（`verdict: "unknown"` + `unresolved`）。一部だけで wave を組むと wave 数が実態より小さく出て `batched` 寄りに誤判定する。#142 が持っていた原則（「一括だった」に倒さない）を**両側**に効かせた
  - 実データでの検証（直近 8 セッション）: 旧判定は 8/8 が `serial`。新判定は `batched` 1 / `layered` 5 / `serial` 2（`[1,1,1,...]` の 9 wave と、末尾に単独 wave が 5 連続する 30 体の回）
- **`review-retro.sh` は `dispatch.schema >= 2` だけを集計する**。schema 1 は誤った単位の判定なので、混ぜると「守られた割合」が構造的に 0% に張り付く。除外件数は出力に明示する
- `publish-review-event.sh` の WARN 文言が「fleet は**最長 1 体ぶん**」（レビュー全体）と `review-retro.sh` の「**wave 内最長の 1 体**」（wave 単位）で食い違っていた。wave 単位に統一した

### Changed
- `references/orchestration-measurement.md` `## 16` の `dispatch` 契約・`measurement_gaps` の `dispatch` 語彙を追従（SSoT pin 再打刻）

## [2.70.0] - 2026-08-18

**計測できていなかった 2 つを payload に載せた。** このマシンの `review:completed` 37 件を transcript と突き合わせた実測が契機（GitHub issue #142 / #143）。

### Added
- **`dispatch`: agent の発行パターン**（#142）。`measure-tokens.sh` が agent transcript の**起動時刻の間隔**から `batched` / `serial` / `mixed` / `single` を判定し、publish が payload に載せる。`verdict` が `batched` 以外なら stderr で警告する
  - **なぜ要るか**: `duration_fleet_min` は「9 体を逐次で回した 89 分」と「1 体が 89 分かかった」を区別できない。実測では **16 回中 13 回が逐次発行**で、累計 **431 分（7.2 時間）** を失っていた。守られた 3 回はいずれも 3〜5 体の小規模で、**体数が多い＝一括発行が最も効く回ほど破られている**
  - 一括発行の規約（#95 / `orchestration-guide.md ## 0`）は 2026-07 から存在する。**規約はあるのに守られない**原因は、守られたかどうかを誰も観測していないこと。事後計測なので暴発しない（発行そのものを hook で止める案より安い）
  - 判定できない回（agent 0〜1 体 / transcript を引けない）は `measurement_gaps` に `dispatch` を立てる。**「一括だった」に倒さない**
  - `review-retro.sh` に「一括発行が守られた割合」を追加
- **self-review でも `tokens` を載せる**（#143）。実測: 37 件すべてで欠測しており、**体数削減・分冊・遅延読み込みの効果を一度も測れていなかった**
  - 旧版は「self-review は publish の後に Step 7 の修正作業が続く」として除外していたが、`measure-tokens.sh` は **publish 時点の transcript を読む**ので `t0 → publish` は閉じている（後続の修正はまだ transcript に無い）
  - 窓に修正作業が混ざるのは**遅れて publish した回だけ**なので、そこは `window: "since-t0-late"` として区別する（集計側は `since-t0` だけを使う契約なので自動的に外れる）

### Changed
- `references/orchestration-measurement.md` `## 16` / `## 17` を追従（`tokens` の適用範囲・`dispatch` の契約・`measurement_gaps` の語彙）

## [2.69.1] - 2026-08-18

**セルフレビューが自分の機械層変更に見つけた欠陥の修正。** 機械層の exit code 契約（0 緑 / 1 検出 / 2 判定不能）が、消費側の `run-oracles.sh` で失われていた。

### Fixed
- **`run-oracles.sh` が機械層の exit 2 を `red` に落としていた**（`status=green|red|timeout|error` の `*)` に吸われていた）。`red` は「検査が問題を検出した」の意味で、AskUserQuestion も「問題を検出しました。直しますか？」と提示するため、**実体が「jsonschema 未導入で検査を実行できなかった」でも直せない指摘として突きつけられる**。`2` を `126|127` と同じ `error`（前提が無く判定できなかった）へ倒す。`references/machine-layer.md` の status 表も exit 2 を明記する形に更新した
  - 契機: リポジトリ側の機械層が exit 2 を返す条件を広げたこと（jsonschema 不在での SSoT 検査）。宣言側（`.claude/review-oracles.sh`）は当初から「exit 2 = 判定不能」を契約していたが、消費側がその status を持っていなかった
  - `test_code_review_oracles.py` に exit 2 → `status=error` を固定するテストを追加

## [2.69.0] - 2026-08-17

**機械層を agent の手前に出し（#137）、残っていた同梱スクリプト 7 本にテストを付けた（#138）。** テストを書いた過程で**実バグ 9 件**を検出している（1 本あたり 1.3 件）。うち 1 件は **UTF-8 ロケールでしか再現しない**型で、開発機のシェル設定次第で人手レビューからは永久に見えない。

### Added
- **self-review Step 1.7: 機械層の先行実行**（`scripts/run-oracles.sh` / 原則 8 の除外を部分撤回。設計判断は `.claude/adr/20260817170000-machine-layer-before-self-review-agents.md`）。**プロジェクトが `.claude/review-oracles.sh` を置いたときだけ**動き、無ければ完全 no-op:
  - **コマンドはプラグイン側で推測しない**。self-review は任意のプロジェクトで動くので、`package.json` から lint を当てにいくと誤検出時に任意のコマンドを走らせることになる。**何を安いオラクルとみなすかはプロジェクトの判断**なので、宣言ファイルの存在自体を opt-in として扱う
  - **`red` で自動停止はしない**。AskUserQuestion で続行可否を委ねる（「lint は赤いが設計レビューを先に受けたい」を潰すと recall が落ちる）。隣の Step 1.4（重複検出）と同じ形
  - **`timeout` / `error` を green に倒さない**。緑と欠測を混ぜると、reviewer は空の「既知」リストを見て「機械層は何も検出しなかった」と読む
  - **「既知」の抑制は `同一 file:line × 同一ルール` に限る**（過剰抑制は同じ箇所の別欠陥を消す）。機械層の結果を agent に再検証させない（Opus 5 規約）
  - 効果は `findings_class.lint` の減少で測り、`judgement` が減ったら注入をやめる（ADR に撤回条件）
  - macOS に `timeout` が無いので**プロセスグループごと打ち切る**（`set -m` + `kill -TERM -$pid`）。孫プロセスのテストランナーが生き残らないことをテストで固定した
- **同梱スクリプト 7 本に CLI テストを追加**（`test_code_review_diff_scripts.py` / `test_code_review_detection.py` / `test_code_review_context.py` / `test_code_review_oracles.py` = 175 件。全体 333 → 512 件）:
  - `cleanup-agent-worktrees.sh` は**不可逆**（worktree を消す）なので「**消さない**条件」を肯定側より厚く書いた（メインリポジトリ上では走らない / 配下でない worktree に触れない / 未コミット変更があれば残す / 生きた worktree の使用中ブランチを消さない）
  - `gh` は PATH 先頭の stub に差し替え、**stub を本物の flag 体系に合わせた**（`gh repo view` に `--repo` は無い等）。ここを緩めると「stub でだけ通る」経路ができる
  - `detect-recent-review.sh` は `publish-review-event.sh` と**2 本通しで**測る（書き手と読み手が同じ digest を見ているかは片方の単体テストでは分からない）
  - **テストの env で `LC_CTYPE=C.UTF-8` を固定**した。C ロケールでは下の多バイト展開バグが**再現しない**ため、開発機のロケール次第でテストが空振りする
- **`validate_plugin_quality.py` に `shell-multibyte` 検査を追加**（errors）— `"$VAR（..."` のような**波括弧なしの展開 + 直後の非 ASCII**を検出する。既存 repo での実測は該当 1 件（下の実バグそのもの）＋コメント行 1 件（除外規則で落ちる）で、**偽陽性 0 件**を確認してから errors にした
- **`.claude-plugin/scripts/machine-layer.sh`（repo 側）**: 検査の並びの正本を 1 本に集約した。同じ並びが Stop hook / pre-commit / CI / self-review 前段の 4 経路で要り、`auto-quality-check.sh` のヘッダは既に一覧の複製を抱えていた

### Fixed
- **`diff-slice.sh --list` が幻のパスを出し、rename / mode 変更・binary を落としていた**（レビュー対象の切り出しなので、取りこぼすと**レビューしていない差分が「レビュー済み」になる**）:
  - 追加行の内容が `++ foo` だと diff 上は `+++ foo` になり、行全体に `^\+\+\+ ` を当てていたため**本文が一覧のパスとして載っていた**
  - **内容変更を伴わない rename・mode 変更のみ・binary は `---` / `+++` を持たない**（実測）ため一覧から丸ごと落ちていた。`rename to` と `diff --git a/P b/P` の対称形からの復元を足した
  - **空白入りパスが必ず 0 件マッチ（exit 3）になっていた**。git は `--- a/sp ace.txt` の末尾にタブを 1 つ付ける。**合成 fixture にはそれが無く、「空白入りパスを扱える」というテストが何も検証していなかった** — 実 git 出力に切り替えて発覚した型
  - `--list` と切り出しが**別実装**だったのを 1 つに統合した（食い違うと「一覧に出たのに切り出せない」が起き、agent は「担当ファイルの diff が取れない」と報告して 1 体ぶん空振りする）。「一覧に出たパスは必ず切り出せる」を不変条件としてテストに固定
- **`triage-signals.sh` の `large-file` シグナルと `## agents-md` が、リポジトリルート以外から起動すると黙って消えていた**。スクリプト自身が「self-review は worktree に入らず cwd はセッション起動 dir のまま」と明記して `git grep` だけ `-C "$WT"` で直しており、**同じ前提が他の 2 箇所に適用されていなかった**。`## agents-md` は reviewer の CLAUDE.md 準拠観点の入力なので、空になると観点が入力なしで走る
- **`detect-recent-review.sh` の WARN が UTF-8 ロケールで出ないまま exit 1 していた**。`"$DIFF（"` は `（` の先頭バイトまで変数名に取り込まれ、`set -u` で `DIFF<0xef>: unbound variable` になる（`C.UTF-8` / `ja_JP.UTF-8` / `en_US.UTF-8` で再現、C / POSIX では再現しない）。**「明示指定の不在は caller のバグなので黙らない」ための経路が、まさに黙っていた**
- **`fetch-pr-context.sh --repo` 経路が丸ごと機能していなかった**。`gh repo view` に `--repo` flag は無い（位置引数）ため `unknown flag` で落ちる。`--repo` が指定されているならその値が答えなので API 呼び出し自体を省いた。あわせて**取得失敗時に前回の PR コンテキストが残る**問題を塞いだ（成功時のみ mv するガードは空ファイル対策で stale 対策ではない — `triage-signals.sh` の diff と同じ規約に揃えた）
- **`cleanup-agent-worktrees.sh` がブランチ削除の失敗を件数から落としていた**（worktree 側は `失敗 N 件` を報告するのに非対称で、「必ず件数を報告する」という自身の契約に反していた）
- **`measure-tokens.sh` の `--session` / `--since` が値欠落時に `set -u` の生エラーだけ出していた**（他の同梱スクリプトと同じ形で弾く）
- `triage-signals.sh` の `doc-prose-lines` のコメントが実挙動と食い違っていた（**箇条書きの本文は数える**。数えないのはマーカーだけの行）。本文が箇条書きの doc が大半なので、除外すると doc-substance の閾値にほぼ届かない — コメント側を実装に合わせた

### Changed
- **変異テスト実行中のコミットを pre-commit で止めた**（repo 側）。実行中はディスク上のファイルが変異体に差し替わっており、その状態で `git add` すると**変異が index に入る**（実測: `and` を `or` に反転した行がステージされていた）。ツール側のガードは「対象ファイルの外部編集」だけを見ていて staging は素通りするので、ジャーナルの実在で決定的に判定する
- `self-review` の embed mode return 仕様と Vault 照合を SKILL 本文からポインタに置き換えた（正本は `orchestration-optional-flows.md ## 15` / `## 11`。本文の複製を減らし、Step 1.7 追加後も本文サイズ上限に収めた）

## [2.68.1] - 2026-08-17

### Fixed
- **`FC_MIN_SCHEMA` の層別が現時点で恒真であることを明記**（`review-retro.sh`）— `schema_of` は欠落・`0` を `1` に丸めるので `>= 1` は何も除外しない。前方互換のフックとして正しいが、`dropped_schema: 0` を「層別が効いている」と読める形だった（このリポジトリが繰り返し踏んでいる「死んだ指標」の型）。**恒真であること自体を回帰テストで固定**し、分類の定義を変えて 2 に上げたらテストが落ちるようにした
- 版ラベルの追随漏れ（3 回再発）に**決着をつけた**。**規約の説明文は行内コード／フェンスに入れる**（SSoT pin と同じ扱い。入れないと置換・検出が説明文ごと壊す — 実測で 7 箇所を書き換えた）。検出側の機械化は 2 度失敗している（履歴参照と区別できない / Claude Code の版と表記が衝突する）ため、**検出をやめて発生を消す**方に倒した — プラグイン配下の md / sh / py には `vNEXT` と書き、`bump-version.sh` が bump 時に実版へ置換する。経緯と残る穴は `design-notes/pending-optimizations.md ## 9`

## [2.68.0] - 2026-08-17

**「self-review が改善のたびに指摘を出し続ける」問題への構造対応**（運用課題 / issue 由来ではない）。直近 2 回のセルフレビューで報告した MAJOR 14 件を「何が捕まえるべきだったか」で分類すると **lint 6 / 回帰テスト 6 / 判断が要る 2 ＝ 86% が機械で捕まる層**だった。agent 8 体を回して linter の仕事をさせていたことになる。

### Added
- **doc / 構造 lint を `validate_plugin_quality.py` に追加**（errors）— いずれも**セルフレビューが実際に見逃した / agent 8 体を要した**型で、判定は行走査だけで決まる:
  - **番号見出しの重複**: 同一ファイルの `## 5` が 2 つあると他 doc からの番号参照が曖昧になる（SSoT pin の anchor 曖昧一致と同型）。v2.67.1 で実際に踏んだ
  - **孤立した `>` 行**: blockquote の途中に見出しを挿入すると継続行の `>` だけが残り、後続の規範段落が別の節へ再親子化する。**導入直後に v2.67.1 の消し残りを 1 件検出した**（8 体のセルフレビューが見逃した箇所）
  - **テスト収集漏れ**: `if __name__` より後ろの `TestCase`。`unittest.main()` が `sys.exit()` するので**直接実行だけ静かに件数が減り、しかも `OK` が出る**
  - **本体同一のテストメソッド**: 名前が別の主張をしているのに中身が同じ＝独立に失敗しうる条件を持たない。**導入直後に再発を 1 件検出した**（v2.67.1 で直したはずが、fixture のノイズを既定化した副作用で元に戻っていた）
  - 4 種すべてに回帰テストを添え、**実装に欠陥を注入すると該当テストが落ちること**を確認（フェンス除外を外す変異も含む）
  - **版ラベルの追随漏れ検出は試して外した**（同版内）。初回実行で **6/6 が偽陽性**（CHANGELOG が履歴を語る行・doc が過去版を参照する行）で、markdown だけでは「この変更を指すラベル」と「履歴への参照」を区別できない。**偽陽性の warning は「⚠️ が出たときだけ行動する」契約を壊すほうが損**。表記の規約が先に要る → `design-notes/pending-optimizations.md ## 9`
- **`findings_class` を payload に追加**（`lint` / `test` / `judgement` + `schema`）— 「機械が見つけるべきものを agent に探させている割合」を追跡する。`review-retro.sh` が構成比を出し、`lint` か `test` が 30% を超えたら（n>=20）シグナルを出す:
  - **0 件を目標にしない**（300 行の diff で指摘 0 件のレビューの方が疑わしい）。見るのは構成比で、`lint` が高い＝ linter を足す余地、`test` が高い＝回帰テストが足りない
  - **`lint` は「今ある linter が検出できた」ではなく「静的検査で検出しうる」**。そうしないと「lint が無いから lint 可能な指摘は 0 件」という恒真の指標になる

- **同梱スクリプトの回帰テストを新設**（`.claude-plugin/scripts/tests/test_code_review_scripts.py` / 23 件）— `review-timing.sh` / `publish-review-event.sh` / `review-retro.sh` は全履歴で 7 / 9 / 4 回変更されているのに**テストが 0 件**で、挙動は手で fixture を叩いて確認していた:
  - **ハーネスは python の subprocess**（bats を入れない）。既存の `unittest discover` にそのまま載るので pre-commit / CI / Stop hook の 3 経路に**設定変更ゼロ**で乗り、CLI サブコマンドという実際の呼ばれ方をそのまま再現できる
  - **範囲は「v2.66.0〜v2.67.1 で実際に壊れた経路」**（`publish-pending` の 4 状態 / 掃除の成否追随 / `late-publish` の閾値と review 非適用 / `missing_coverage` の fail-fast / 版マーカー注入 / retro の層別と gap 分母）。全分岐の網羅は費用が見合わない
  - 変異テスト 5 種（`pub` マーカー判定を外す / 掃除を成否から切り離す / `fullmatch` を `match` に戻す / late 閾値を無効化 / 較正の層ガードを外す）で**すべて該当テストが落ちること**を確認
  - 代償: テスト全体が 0.03 秒 → **5.1 秒**（subprocess 1 回 24ms）。pre-commit の体感に出るので、増えたら分離を検討する

### Fixed
- **セルフレビュー（MAJOR 19 件）のうち、この版に残す 10 件を修正**。19 件中 9 件は公開記録の典拠ガード hook（#130）由来で、**hook ごとこの版から外して issue に差し戻した**（測定は済んでいるが、実装が fail-loud 宣言に反する無言経路を 3 つ抱えており、doc の実測値も検算を通らなかった）:
  - **`findings_class` に publish 側の検証を足した**（合計一致 + 型 / `missing_coverage` と同じ位置で fail-fast）。正本は「合計は報告件数と一致させる」と契約していたのに強制力が無く、**`missing_coverage` で「規約だけでは守られない」と学んだ直後の新フィールドが同じ穴を持っていた**。しかもこれは「次に何を機械化すべきか」を決めるメーターで、汚染時の損失が他より大きい
  - **`findings_class` のシグナル下限を「レビュー回数 × 指摘件数」の二重にした**。件数だけで切っていたため**指摘 23 件のレビュー 1 回で点灯**し、実際に導入直後の retro が点灯して見せた（既存シグナルはすべて回数で切っている）。あわせて**しきい値を 30% → 55%** に上げた — 実測ベースラインが lint 43% / test 43% なので 30% では定常状態で常時点灯する
  - **`findings_class` を版マーカーで層別**（同ファイル冒頭の「版マーカーを持つ指標は必ず層別する」に従っていなかった唯一のレイヤーだった）
  - **`if fc_total:` が「指摘 0 件」と「未収録」を同一視**していたのを `fc_rows` 基準に直した（`--json` は正しく出るので**人間向けだけが嘘をつく**状態だった）
  - **retro の出力から repo 固有ファイル名を外した**（`validate_plugin_quality.py` は配布物に入らないのに、他プロジェクトの利用者に提示されていた。プラグイン独立性）
  - **`check_duplicate_test_bodies` の誤検知を 2 つ塞いだ**: decorator / 引数を比較キーに含める（`@patch` 違いは本体が同じでも独立に失敗しうる正当なテストなのに **errors で pre-commit をブロックしていた**）/ `pass` のみのプレースホルダを対象外に（3 つあると 2 件目以降が全部誤検知）
  - **孤立 `>` の探索を節境界内に限定**（引用が節末尾で終わり次が見出し、という正常形を誤検知しうる）
  - **テストの空振りと片側検証を修正**: doc lint の `*/skills/*/SKILL.md` 経路が未カバー（glob から落としても全件 pass）/ `late-publish` シグナルの**点灯する側**が無く分母を 0 に潰す変異が生存していた
  - doc の数値と参照を訂正: 「直近 20 コミットで 7〜9 回」→ 実測は 7 / 9 / **4** 回（全履歴）/ `pending-optimizations.md` の裸の `## 9` 参照 3 箇所を `triage-dynamic-gates.md ## 9` と明示（**新設 `## 9` と衝突していた — error 級 lint を新設した理由と同型の曖昧さを同じコミットで作っていた**）
- v2.67.1 の消し残りだった孤立 `>` 行（`## 16`）を除去。**新設した lint 自身が検出した**
- `test_matching_values_produce_no_error` と `test_noise_tables_in_the_same_section_are_not_read` の本体が再び同一になっていたのを分離（前者を noise 無しの baseline に）。**これも新設 lint が検出した**

## [2.67.1] - 2026-08-16

v2.67.0 のセルフレビュー（MAJOR 8 / MINOR 3）の修正。**8 件中 4 件が「検証機構自身が静かに効かなくなる」型**で、#134 が塞ごうとした穴と同じ構造を新しい検証コードが持っていた。

### Fixed
- **`schema-markers` チェックの縮退を fail-closed に直した** — 「script と doc の両方が在るとき以外は無音 skip」だったため、**片方をリネーム / 移動しただけで保護が無言で外れた**（実測: script のパスを外すと `errors == []`）。skip の判定を「プラグインが在るか」に変え、片側欠落は error にする。兄弟チェック（`check_safe_hook_sync` / `check_routing_axes_sync` / `check_ssot_pins`）と縮退の向きを揃えた
- **doc 側を「最初のテーブルブロック」限定にした** — anchor の節は次の同レベル見出しまで（実測 **193 行**）に及び、`## 16` は payload 契約の本体なので同型の表が同居する。節全体に `findall` を掛けていたため、**節の後方の同型行が dict の後勝ちで正本を上書きした**（実測: 1 行足すと `gate_schema` が 3 → 2 に化けた）。表の中の重複キーも後勝ちで黙らせず error にする
- **`bool` を整数として受理していた** — `isinstance(True, int)` は真なので `{"schema": True}` が doc の `1` と `True == 1` で一致扱いのまま素通りし、publish される JSON に `true` が入る経路だった。あわせて「読めない」理由を 5 種に分けた（一律「記法変更か構文エラー」は値の型が違うだけの回に誤った是正先を指す）
- **回帰テストが直接実行で 8 件走っていなかった** — 新クラスを `if __name__ == "__main__": unittest.main()` の**後ろ**に足したため、`unittest.main()` の `sys.exit()` で後続のクラス定義が評価されず、**直接実行だけ静かに 33 件になっていた**（`discover` は 41 件。どちらも `OK`）。`__main__` を末尾へ移し、**収集漏れ自体を検知するテスト**を足した
- **「節外を読まない」テストが別テストと本体同一で空振りしていた** — fixture が非対象表を節の**外**に置いており、実データ（同一節内に非対象表が 2 種）を再現していなかった。節内ノイズ・表内ノイズ・後方の同型行・重複行を実データ相当に置き直し、**変異テスト 5 種すべてが該当テストを落とすこと**を確認（fail-open に戻す / ブロック限定を外す / bool ガードを外す / 重複検知を外す / 行書式を緩める）
- **今回の注記 5 箇所の版ラベルが `v2.66.0` だった**（実際は v2.67.0）。この repo は版ラベルで効果測定の母集団を切るので、CHANGELOG と doc が 1 版ずれる（#131 で直した「サンプルが逆の版バケツに入る」と同型を doc 側に持ち込んでいた）
- **`## 16` の新見出しを blockquote の途中に挿入していた** — payload テンプレートの規範（「層のオブジェクトそのものは必ず入れる」）が新節の配下に再親子化し、孤立した `>` 行が残っていた。新節を blockquote の後ろへ移した
- **保留判断の根拠サンプルが実データと合っていなかった** — #136 の前提訂正が名指しした「MAJOR 7 件の回」は存在せず、`skip_reason` を持つのは 3 件（MAJOR 8 / 6 / 8）。**結論（3 件とも effort=high の設計どおりの不発）は独立に成立する**が、証拠の同定が誤っていたので実値に置き換えた。閾値の数値を `## 9` から書き写していた 2 箇所も参照に変えた（片方だけ古くなる複製を作らない）
- **`design-notes/pending-optimizations.md` の `## 5` が重複していた**（v2.66.0 で追加した節が既存節と衝突）。CHANGELOG が同じ anchor で別々の節を指していたので、v2.66.0 以降に足した 3 節を `## 6` / `## 7` / `## 8` へずらし、参照 5 箇所を追随させた
- **`## 8`（Agent hook）の保留理由に `SubagentStop` の検討を足した**（セルフレビューの 🔁 指摘）— 本 repo の `hooks.schema.json` が正式イベントとして許可しており、**体数を数えるだけならこちらで足りる**ので「`Agent` で発火するか不明」は打ち手全体のブロッカーにならない。打点漏れの検知は `SubagentStop` / 一括発行違反の検知は `Agent` の PreToolUse、と役割を分けるのが第一候補
- **WARN 仕様の doc が「破られた可能性」のままだった**（script は v2.67.0 で断定に変えた）

## [2.67.0] - 2026-08-15

計測基盤の残り 3 件（#134 / #136 / #135）。いずれも**検知経路の不在**で、値そのものは現時点で壊れていない。

### Added
- **版マーカー定数の script ↔ doc 同期を機械検証する**（GitHub issue #134 / `validate_plugin_quality.py` の `schema-markers` チェック）— v2.65.0 の注入方式（#125）で「2 箇所を人手で揃える」関係が SKILL↔doc から **script↔doc へ移動しただけ**で、強制力はコード内コメント 1 行しかなかった。**SSoT pin は md 限定なのでこの関係を宣言できない**（Gotchas / ADR-20260813223000）ため、pre-commit も CI も無言で通していた:
  - `orchestration-measurement.md ## 16` に機械可読な「版マーカーの現行値」表を新設し、`SCHEMA_MARKERS` を `ast.literal_eval` で読んで突合する。ずれは Critical
  - **`tokens.schema` を対象外にする例外を明文化した**（#134 の併発指摘）。`SCHEMA_MARKERS` は「層のオブジェクトが無ければ `payload:<field>` gap を立てる」経路と対なので、**review 限定フィールドを入れると self-review で毎回 gap が立つ**。規約文だけ読んだ将来の追加者が区別に気づけるようにする
  - 回帰テスト 8 件を追加（33 → 41）。**期待値はテスト側の 1 つのリテラルから script / doc の両 fixture を生成して独立に構築する**（CLAUDE.md「検証機構の期待値をその機構自身で生成すると、壊れていても全件 pass する」）

### Changed
- **反証スキップ時のレポート文言を「未実施」に変えた**（GitHub issue #136）— `反証: 対象 0 件` は**「検証したが問題なし」と読める**が、実際は「検証していない」で、確信度の表示が実態より高く出ていた。`no-eligible-findings` のときだけ `反証: 未実施（対象帯に該当なし。MAJOR 以下の severity は較正されていない）` と書く（他の 4 つの skip 理由は「この構成では走らせない」なので従来どおり）
  - **ゲート幅の拡張（#136 の本命案）は保留**。「加減算で報告閾値を超えた MAJOR を対象に足す」は指摘として妥当だが、**既定 high では meta が走らず反証 wave 自体が無い回が多いため、足すと直列 wave が 1 本生える**（xhigh / max は既に MAJOR 全件が対象なので効くのは high 限定）。`## 9` の再監視条件（`gate_schema >= 2` が 10 件 / `no-eligible-findings` 50% 以上）が点灯してから判断する → `design-notes/pending-optimizations.md ## 7`
  - **issue の前提を実データで訂正した**: #136 は実例を xhigh としているが、`skip_reason` を持つサンプルは 2 件とも **effort=high** で、どちらも設計どおりの不発だった（xhigh で MAJOR が対象外になっていた事実は無い）
- **explorer の一括発行違反・wave 打点漏れをレポートに出すようにした**（GitHub issue #135 / 案 B）— 規約違反は実行中に何も起きず、**打点漏れは違反の証拠自体を消す**（`explorer_waves` は打点の行数で直列発行を暴く指標なので、打ち忘れると検知不能になる）。publish の WARN に「レポート末尾に `⚠️ 計測: ...` を 1 行追記せよ」の具体指示を足し、両 SKILL に追記規約を書いた
  - **本命は `Agent` hook（独立した観測者）だが未採用**。subagent のツール名が `Agent` であることは transcript で実測したが、**PostToolUse が `Agent` で発火するかを確認できていない**（hook の発火は transcript に残らず、セッション内で settings を足す実験は偽陰性を返しうる）。検証手順・自己判定の要件・`component-addition-advisor` ゲートを → `design-notes/pending-optimizations.md ## 8`

## [2.66.0] - 2026-08-14

計測基盤の 3 件（#133 / #132 / #131）。v2.65.0 と同じ「レビュー基盤の効果を判定する側」の欠陥で、型は **記録が黙って落ちる / 落ちても実行中に誰も気づかない**。

### Added
- **`review-timing.sh publish-pending` と `mark t2` の締め通知**（GitHub issue #133）— self-review Step 6.4 の publish が、レポート出力後そのまま Step 7 の修正フローへ進むと踏まれずに終わっていた。**publish は副作用のみで標準出力に何も足さないため、脱落しても実行中は誰も気づかない**（実測: MAJOR 4 件を報告して全件修正した回が丸ごと欠測。`meta_reviewer.gate_schema=3` かつ `fired` のサンプルを 1 件失い、`## 8` のロールバック判定に要る 10 件の蓄積が 1 件のまま）。ユーザーが事前に「指摘は全部修正して」と伝えている回ほど落ちる:
  - **`mark t2` が「締めは publish で終わる」を stdout に出す**（打点の直後 ＝ 落ちる直前に言う）。**「次は publish」とは書かない** — review の締めフロー 1〜3（精査・解説・ドラフト）を飛ばす誘導になるため、終点として言う
  - **`publish-pending` が「`t2` があって `pub` が無い」で未 publish を検出する**（`mark published` は publish 成功時のみ打つ）。呼ぶ位置は self-review Step 7 冒頭（**`--embed` / 指摘 0 件でもここだけは実行する** — embed は publish の後に呼び出し元の作業が続く＝最も落ちやすい経路）/ review 締めフロー 5（必須ステップ）。**ファイル不在は無言** — publish 済みで掃除された回と「そもそも計測していない」を区別できないので、鳴らす側に倒すと毎回鳴って「⚠️ が出たときだけ行動する」契約が壊れる
  - **一時ファイルの掃除を publish 成功時のみに変えた**（セルフレビュー指摘）。旧来は成否に関わらず掃除しており、**イベントが書かれなかった回ほど痕跡が残らない**という逆向きの縮退だった（打点ごと消えて再 publish もできず、ガードもファイル不在で無言 = 最も損失の大きい回だけ見逃す）。失敗回は一時ファイルを残すので同じ引数で再実行すれば復旧できる。`pub` マーカーは `--keep-temp` でファイルが残る回の誤検知も同時に潰す
  - **SKILL 側は「レポート出力 → `mark t2` → 6.4 publish」を不可分の締めとして書き直した**（番号が分かれているだけで 6.4 は任意ステップではない）
  - **Stop hook への昇格は見送った**（判定は決定的だが、glob が他セッション・他リポジトリの計測ファイルにも当たる誤検知設計が未確定）。理由と再判断の材料は `design-notes/pending-optimizations.md ## 6`
  - **遅れて publish した self-review は `duration_min` を `-1` に倒し `late-publish` gap を立てる**（t2→publish が 10 分超）。self-review の `duration_min` は「t0 → Step 6.4」が契約なので、修正作業の後に踏むと契約と違う区間を**もっともらしい大きい値**として載せてしまう（`## 13.1` の「縮退先は欠測であって誤値ではない」）。**review には掛けない** — あちらは締めフロー（人間待ち）込みが契約。`duration_fleet_min` 以下は t2 で閉じているので影響を受けない

### Fixed
- **`missing_coverage` の語彙を publish 時に機械検証する**（GitHub issue #132 / `^[a-z0-9-]+(:[a-z0-9-]+)?$`）— 「識別子のみ」の規約（`## 16`）は v2.44.0 からあったが検証が無く、実データに理由つき自由文が **12 種**混入していた。同一概念が `adversarial-verify` / `adversarial-verify: F2 未反証` / `adversarial-verify: 対象が実証済み` / `adversarial-verify:finding-A` の **4 項目に分裂**し、欠損観点の偏り集計（本フィールドの唯一の用途）が過小に出ていた:
  - **JSON 妥当性検証と同じ位置で fail-fast する**（`FATAL` で publish 中止）。**黙って正規化はしない** — どの識別子に寄せるかを推測すると別の綴り割れを作る
  - 理由・件数・finding id はレポート本文の「⚠️ 欠損観点」に書く規約なので、落として直させても情報は失われない
  - **フィールドごと落として通す逃げ道を塞いだ**（欠落は `measurement_gaps` の `payload:missing_coverage` として記録する）。塞がないと綴り割れが**静かな全欠測**に置き換わるだけになる
  - **`re.fullmatch` を使う**（セルフレビュー指摘）。`re.match` + `$` は末尾改行 1 個を通し、`json.dumps` がエスケープするので**下流のどの検証にも引っかからずに**綴り割れが復活する。publish 全体を落とす代償を払う検証を緩い一致で妥協しない
  - **自由文を指示していた上流 14 箇所を識別子に統一した**（セルフレビュー指摘 / 両 SKILL・`orchestration-guide` `## 5` `## 8a/8b`・`orchestration-dynamic-rounds` `## 6` `## 7` `## 9`・`triage-guide` `## 6.2`・`triage-dynamic-gates` `## 8` `## 8.5`）。**規約は v2.44.0 からあったのに、同じ doc 群が「観点未起動: `<focus>`（規模キャップ: `<帯>`）」等を記録せよと指示し続けていた** — 検証を入れた結果、指示どおり書くと publish が必ず落ちる状態になっていた（規模キャップが効いた回・Round 2 スキップ回・agent 失敗回が該当）。語彙に `round2` / `meta-reviewer` / `head-mismatch:<focus>` を追加
- **`severity_inflated` シグナルが上流較正の対策前サンプルで発火し続けていた**（GitHub issue #131）— `calibration_schema` が LLM の手書きだった v2.64.x 以前は全サンプルが層 1（v2.62.0 の較正対策**前**）に落ちるため、**`triage-dynamic-gates.md ## 9` が「上流対策の効果測定に使うな」と書いている累計値を、`review-retro.sh` のシグナル判定が使っていた**（実測: 51 サンプル中 `calibration_schema` を持つものが 0 件）:
  - 注入への移行は v2.65.0（#125）で済んでいるので、本版は**判定側のガード**。`severity_inflated` シグナルは `calibration_schema >= 2` の層でしか発火しない
  - **黙るだけにはしない** — 判定できない間は verdict 表の下に状態を 1 行出す（層 1 のみ = 「対策前」/ 層 2 が `VERDICT_MIN` 未満 = 「蓄積中 N/20」）。**層で切るだけでは足りない**（セルフレビュー指摘）: 現行版は `calibration_schema: 2` を常に注入するので層 2 は 1 件目で現れる一方、シグナルは 20 verdict を要求するため、**蓄積中が無言区間になって避けたかった誤読（無言＝効果あり）を作っていた**
  - **`uncertain` / `refuted` のシグナルには掛けない**。あちらは反証レイヤー自身の effort / バッチサイズの再監視条件であって、上流較正の効果測定ではない（較正版で層別する理由が無い）
- **`measurement_gaps` のシグナルを種類ごとに評価するようにした**（セルフレビュー指摘 / `review-retro.sh`）— 旧来は `max(gap_counts)` で最頻 1 種だけを閾値にかけていたが、**分母は種類ごとに違う**（`tokens` は review のみ / `late-publish` は self-review のみ / 他は全件）ため、生カウントで勝者を決めると母集団の違う指標を比べることになっていた。実害は 2 方向で、①分母の小さい種類が 1 件 100% で単発点灯しうる（同ファイルが「1 件でも点灯する条件を混ぜない」と宣言しているのに違反）②逆に 100% の種類が件数で負けて一度も評価されない。種類ごとに自分の分母で判定し、下限（5 件）も自分の分母に掛け、欠測率の高い順に上位 2 件までを出す

## [2.65.0] - 2026-08-14

計測 3 件（#125 / #129 / #126）。いずれも「レビューの中身」ではなく「レビュー基盤の効果を判定する側」の欠陥で、共通の型は **payload の一部を LLM に手書きさせている / そもそも記録していない → 下流の層別が壊れる**。

### Added
- **反証レイヤーに `fired` / `skip_reason` / `gate_schema` を追加**（GitHub issue #129 / 正本: `orchestration-measurement.md ## 16` + `triage-dynamic-gates.md ## 9`）— 3 つある動的層のうち**この層だけが発火記録を持たず**、`review-retro.sh` は `agents.verify > 0` から起動有無を推定するしかなかった。そのため **「走らなかった」と「走れる対象が無かった」を区別できない**:
  - 効いてくるのは既定 effort のゲートが狭いため。high の反証対象は非対称ゾーン（BLOCKER 60-94 / CRITICAL 80-94）だけなので、**BLOCKER / CRITICAL が 1 件も出なければ MAJOR が何件あっても対象は構造的に 0 件**になる。実測（issue #129 / `pre_adjust_counts` を持つ 6 件）では未起動 3 件がすべて「effort=high かつ BLOCKER+CRITICAL=0」で、実装バグでもスキップでもなく**設計どおりの不発**だった
  - `skip_reason` の語彙は `effort` / `config` / `scope` / `emergency` / **`no-eligible-findings`**。**5 つ目だけは設計上の非該当ではない**ので下流の分母から外さない（`review-retro.sh` の `OUT_OF_SCOPE_SKIPS` がこの区別を持つ）。これが「ゲート幅が実効的に狭いか」の観測点になる
  - **ゲート設計を否定する変更ではない**。「詰めると取り下がるのは不確実だが報告される非対称ゾーン」という設計意図は妥当で、**測れないことが問題**だった。ゲート幅の再監視条件（`gate_schema >= 2` が 10 件かつ `no-eligible-findings` が 50% 以上）を `## 9` に明記し、`review-retro.sh` が ⚠️ シグナルとして自動判定する
  - 層ごとスキップした回もレポートに 1 行出す（`反証: スキップ（<skip_reason>）`。skeptic の silent skip 防止と同じ扱い）
- **トークン消費を `review:completed` payload に載せた**（GitHub issue #126 / `tokens` フィールド・**review のみ**）— `triage-guide.md ## 7` の核心テーゼは「**体数削減が確実に効くのは壁時計ではなくトークン**」なのに、payload は時間しか持たず `## 18` の自動集計も時間だけを見ていた。つまり**主要レバーが効かない指標を自動集計し、効く指標を集計していなかった**:
  - `## 17` の「skill 実行中に自分の消費量を観測できない」制約は **publish 時点（レポート出力後 ＝ transcript 確定後）には当たらない**。`publish-review-event.sh` が `measure-tokens.sh --json --since <t0>` を呼んで `main_output_k` / `main_cache_write_k` / `sub_output_k` / `sub_agents` を注入する（`measure-tokens.sh` に `--json`、`review-timing.sh` に `t0` サブコマンドを追加）
  - **窓は `t0` 以降**（`window: "since-t0"`）。`t0` を撮れなかった回は `"session"` になり、**集計側は `since-t0` だけを使う**（レビュー外の作業が混ざった窓を体数と対応づけない）
  - **self-review には載せない**。メインセッション共有でレビュー単独に切り出せず、窓の汚染度が読めない。review は Step 0 で必ず `EnterWorktree` する隔離セッション ≒ 1 レビューなので窓が近似として成立する。**この非対称は仕様**
  - `review-retro.sh` に main.output / sub.output の中央値と**体数 vs sub.output の相関**を追加した（「体数はトークンに素直に効く」という前提の検算。壁時計側の r とは別物として読む）
  - **`main.n == 0` は欠測に倒す**（セルフレビュー指摘）。review は必ずメインループのメッセージを出してから publish するので 0 は「引けなかった / 窓が空振りした」を意味する。ゼロを実測値として載せると retro の中央値と相関が壊れる（実測: 相関 **1.00 → 0.18**・中央値が 4 割過小）。人間向けモードにあった「黙って 0 を返さない」ガード（#104）が `--json` の早期 return で迂回されていた
  - **`sub_agents` は窓内に usage を持つ本数**に直した（同上）。glob 総数は `--since` が効かず、`window: since-t0` を名乗るオブジェクトに窓外の体数が混ざっていた（実測: `sub.n=0` なのに `sub_agents=8`）。glob 総数は `--json` の `sub_files` として別名で残し、payload には載せない
  - **`session` / `first_ts` を payload に残す**（同上）。transcript の選択は「候補 dir の最新 `.jsonl`」という推定で worktree 並列運用では取り違えうるが、値はもっともらしいので**この 2 つが無いと事後に検出できない**

### Fixed
- **版マーカーの整数を LLM の手書きからスクリプト注入に移した**（GitHub issue #125 / `publish-review-event.sh` の `SCHEMA_MARKERS`）— `pre_adjust_counts.schema` / `adversarial_verify.calibration_schema` / `recall_skeptic.{attribution,gate}_schema` / `meta_reviewer.gate_schema` は「常に N を入れる」定数なのに、**15 フィールドある手書き payload の一部**だった:
  - 落ちると欠測ではなく**サンプルが逆の版バケツに入って集計を汚す**ので、単なる欠測より悪い。実測でも `recall_skeptic.gate_schema` に導入後の miss があり、`calibration_schema` は 1 セッション中に 2 版跨いだためテンプレ追従が漏れた。**marketplace が worktree 並列運用前提なので version drift は常態**
  - スクリプトは版付きディレクトリ（`.../code-review/<version>/scripts/`）配下にあり**自分の版の定数を知っている**ので、注入なら構造的に漏れない（`duration_*` / `explorer_waves` / `measurement_gaps` / `diff_digest` が既に採っている方式の踏襲）
  - **層のオブジェクトごと落ちた回・`fired` が落ちた回は `measurement_gaps` に `payload:<field>` / `payload:<field>.fired` を立てる**（空オブジェクトを捏造すると「起動記録なし」として母集団に混ざるため注入はしない）。transcript を引けなかった回の `tokens` も同様
  - **「ゲートを動かす変更には必ず版マーカーを足す」規約の追加先を `SCHEMA_MARKERS` に変更**し、あわせて「動的層を足すときは `fired` / `skip_reason` / `gate_schema` の 3 点セットを持たせる」を #129 の一般化として `## 16` に足した
  - **区間マーカー（wave 打点）のパス脆弱性は本版では変更しない**（issue #125 のもう 1 つの提案）。`${CLAUDE_PLUGIN_ROOT}` の版付き絶対パスが更新で壊れる懸念は正しいが、**壊れるときは publish 自身も同時に壊れる**（同じ plugin root 配下）ため、打点だけを退避しても publish ごと失われて事象は「部分欠測」ではなく「イベント不在」になる。打点側の独立した対策では救えないので、`TS_FILE` のパスが版に依存しない（`--show-toplevel` + `TMPDIR` 由来）ことを確認したうえで据え置く
- **版マーカーの注入方式だけでは「発火記録の欠落」を層別できない**（セルフレビュー指摘 / #125 と #129 の相互作用）— 版マーカーはスクリプトが入れるので、**`fired` を落とした現行版 payload にも最新版が入る**。「フィールドの有無が版マーカー」という層別は旧版にしか効かず、記録漏れが `skip_reason=unknown` として分母に混ざっていた。合成イベントで再現したところ **`meta-reviewer が起動対象 8 件で 1 度も起動していない` という存在しない実装バグのロールバック提案が点灯**し、逆に #129 の反証シグナルは分母が膨らんで発火しにくくなっていた（100% → 50% の境界へ低下）。publish は `payload:<field>.fired` gap を既に立てていたのに retro が読んでいなかったので、`layer_stats` に `dropped_unrecorded` を足して外す
- **retro の欠測シグナルが gap の種類を問わず「打点箇所の見直し」を提示していた**（同上）— v2.65.0 で語彙が 3 種増えたのに文言が据え置きで、payload の記述漏れに対して誤った是正先を指していた（再現済み）。識別子のプレフィックスで是正先を出し分け、**`tokens` gap は review でしか立たない**ので分母も review に絞った（#127 と同型が新語彙側で再発していた）
- **retro のトークン節だけが「分母の明示」「版マーカーで層別」の作法から外れていた**（同上）— `window != "since-t0"` の回を件数も残さず捨てていたため、`t0` 打点が構造的に壊れて全回 `session` になったときに「サンプルが無い」と「計測が壊れている」を区別できなかった。`n_raw` / `dropped_window` / `dropped_schema` を出力に足した
- **doc の伝播漏れ・事実誤認 3 件**（同上）— ①両 SKILL のスコアリング手順 6 に「`schema: 2` を記録する」が残っていた（正本からは削除済みで、次に版を上げたとき SKILL だけが旧値を書かせ続ける）②`## 16` の「実測: 3 回連続で不発」が引用元の 6 件表から再現しない（間に起動回が 2 件挟まる。「3 回連続」は issue #129 の複数リポジトリを含む実運用報告）③「review は隔離 worktree セッション」が事実に反する（`EnterWorktree` は cwd と subagent slug を変えるだけでセッションはメインのまま。self-review を外す本当の理由は**publish の後に修正作業が続く**こと）
- **`review-retro.sh` の「動的層の発火」行で反証と round2 の母集団が絞られていなかった**（issue #129 / #127 と同型）— 括弧書きが自ら「skeptic / meta は絞った」と述べており、**残り 2 つは全サンプルが分母**だった。反証は `adversarial_verify.gate_schema >= 2`、round2 は `agents.round2` のキー存在を版プロキシにして絞る。あわせて `layer_stats()` の「価値」判定を層ごとに差し替え可能にした（**反証は指摘を足す層ではないので `findings_added` を持たず、既定のままだと価値率が恒常 0% に潰れる**）

## [2.64.0] - 2026-08-14

### Added
- **🔁 付録の対象を「報告閾値を割った全経路」へ拡張**（GitHub issue #128 / 正本: `scoring-guide.md ## 報告閾値を割った指摘の記録`）— 従来 🔁 付録は**反証由来の脱落専用**（`refuted` の −40 と `severity-inflated` の降格 / #109）で、**スコアリングの加減算（手順 3〜5 の減算・クランプ）で報告マトリクスを割った指摘は本文にも付録にも出なかった**。`docs/pipeline-design.md` の「no silent caps」に反する:
  - **反証レイヤーの対象は既定 high では非対称ゾーン（BLOCKER 60-94 / CRITICAL 80-94）限定**（xhigh / max では 95+ と MAJOR まで拡大）なので、既定 high で MAJOR しか出ない回では反証由来の脱落が 0 件になり、**記録経路が丸ごと存在しなかった**
  - **加減算由来は severity を問わず記録する** — ①には「高 severity を反証で消さない」不変条件があるが、②にその保護は無い（`[unverified]` の 75 クランプで CRITICAL が、好みクランプの 40 で任意の severity が落ちうる）
  - 実測（2026-08-13 / self-review・effort=high・v2.63.1 の diff）: 「テストコードでの指摘 −10」で MAJOR 2 件（confidence 100→90 / 95→85）が閾値 95 を割った。どちらも内容は正しく実際に修正されたが、規則どおりの機械適用ではレポートのどこにも出なかった
  - 両 SKILL の Step 5 に手順 4.5 を追加し、Step 6 のレポート見出しを `### 🔁 反証で取り下げた指摘` → `### 🔁 報告閾値を割った指摘` に変更（脱落理由に経路①②が分かる情報を必須化）
  - **新設した正本 → 消費サイト関係に SSoT pin を打った**（両 SKILL → `scoring-guide.md#報告閾値を割った指摘の記録`。計 15 → 17 pin）。あわせて正本の見出しから括弧を外した — anchor は空白を含められず前方一致の区切りに `.` / 空白しか許さないため、`## 見出し（補足）` の形は pin で引けない

### Fixed
- **`review-retro.sh` の「計測の健全性」が版未導入サンプルを分母に含んでいた**（GitHub issue #127）— `synthesis %d/%d` / `explorer_waves %d/%d` の分母が全サンプル（`n_all`）だったため、**版を重ねるほど記録率が構造的に下がって見え**、「マーカーが記録できていない」と誤読させていた:
  - `orchestration-measurement.md ## 16` は「**フィールドの有無が版マーカー**」「層別は必ずフィールドの有無で行い、日付では切らない」と規定している。フィールド不在は「そのサンプルは古い版で publish された」の identification であって欠測ではない
  - 母集団を `measurement_gaps` を持つ回（= v2.62.0 以降）に絞った。**フィールド自身の有無を分母にすると循環する**ので、後発フィールドを版プロキシに使う
  - **2 フィールドで欠測の現れ方が違うので判定を分けた**: `duration_synthesis_min` は打点が無ければ `-1` が入るので存在判定（`measured()`）で検出できるが、**`agents.explorer_waves` は打点が無くても `0` が必ず入る**（`publish-review-event.sh` が無条件代入）。後者を存在判定で数えると母集団と恒真に一致し、**打点漏れがあっても常に 100% を表示する死んだ指標**になる。漏れは `measurement_gaps` の `explorer-wave` として現れるのでそちらで数え、分母も explorer を起動した回に絞る（未起動は該当なし）
  - 実測（このリポジトリ n=22）: `explorer_waves 4/22` → **`2/2`**（`n_modern` = 2）。**判定標本は 2 件**しかない。なお 6 マーカーを横断した instance ベースでは導入後分母 21/22 が記録済みで、「記録率が低い」という読みは分母の作り方に由来していた
  - `--json` は `measurement.n_modern` / `modern_synthesis` / `modern_explorer_waves` / `modern_explorer_waves_scope` を追加（既存 `have_*` は後方互換のため据え置き。**waves だけ分母が `scope` 側**）
- `scoring-guide.md` の不変条件節が旧見出し名「🔁 反証で取り下げた指摘」を参照していた（正本内の伝播漏れ）

## [2.63.1] - 2026-08-13

### Added
- **SSoT pin による正本 → 消費サイトの伝播検証**（15 pin / ADR-20260813223000）— v2.63.0 のセルフレビューで検出した欠陥 11 件中 **6 件が「正本を書き換えたが複製先に伝播していない」型**だったが、対応関係が doc の散文（「正本は X」）にしか無く機械検証できていなかった。消費サイトの冒頭に `<!-- SSOT: <path>#<anchor> @<hash8> -->` を宣言し、`validate_plugin_quality.py` が正本の該当節のハッシュと突合する:
  - 検証の意味論は**内容の一致ではなく「正本が変わったら消費サイトを確認して pin を打ち直す」手順の強制**。今回の 6 件はどれも言い換え・要約なので、既存の routing-axes 型（byte-identical 区間比較）では 1 件もカバーできなかった
  - **節単位**なので正本の無関係な節を編集しても発火しない。行末空白のみの変更も正規化で吸収する（実測で確認）
  - 打点先: `orchestration-guide.md ## 3.5` の 4 消費サイト（reviewer-prompts / orchestration-dynamic-rounds / review・self-review SKILL）ほか、`## 0` / `## 5` / `triage-dynamic-gates ## 8` `## 8.5` `## 9` / `orchestration-dynamic-rounds ## 6` `## 10` / `orchestration-measurement ## 16` / `triage-guide ## 7.1` / `reply-tone-guide ## 0.1`
  - 打ち直しは `--update-ssot-pins`（明示操作。pre-commit では自動更新しない。repo 全体を一括で打ち直す）

**同版内のセルフレビュー（explorer 1 + reviewer 5 + 反証 2）で初稿の欠陥を検出し対処した。** 最大のものは**機構そのものが silent に不発だった 1 件**:

- **節の切り出しがフェンス付きコードブロックを認識していなかった** — bash 片のコメント行（`# ...`）を見出しと誤検出して節を途中で打ち切っていた。実測で 14 pin 中 3 pin が該当し、`orchestration-measurement.md ## 16` は **156 行中 85 行しかハッシュ対象になっていなかった（46% が無保護）**。無保護側には `pre_adjust_counts` / `missing_coverage` / `adversarial_verify` の全フィールド定義が入っており、**両 SKILL の payload 契約が消費する中核部分がまるごと検証外**だった。pin の初期ハッシュを同じ壊れた関数で生成していたため 14 pin すべてが `ok` に見えていた（生成と検証が同一関数を共有する自己整合の盲点）。`_markdown_headings` でフェンス状態を追跡する形に修正し、対照実験で偽陰性の解消を確認
- **`--update-ssot-pins` が errors を捨てて exit 0 を返していた** — canonical 欠落 / anchor 不明などが「打ち直しで最も起きやすいミス」なのに沈黙し、`total: 0 pin(s) updated` と表示されていた。エラーを出力して非ゼロで返す
- **ファイル全体 pin の循環ガードを追加** — anchor 省略の相互 pin は打ち直しが収束しない（合成ケースで実測）。正本自身が pin を持つ場合は error にする
- **`#8` が同レベルの `## 8.5` を含まない**ことを docstring / CLAUDE.md に明記し、`triage-dynamic-gates.md ## 8.5` の pin を追加（散文では依存を明示していたのに pin が無かった）
- pin コメントの「打ち直し」文言が repo 全体一括であることを伝えていなかった点、消費サイトも md 限定である制約が未記載だった点、ADR の規模数値（280）が「正本」の言及行数であって宣言数（51）ではなかった点を訂正

上記 2 件を回帰テスト（`.claude-plugin/scripts/tests/` / stdlib unittest 24 件）で固定した。**期待ハッシュをテスト側で独立に構築する**ことで、生成と検証が同一関数を共有する自己整合の盲点を塞ぐ。変異テストで、フェンス修正を戻すと 5 件・update errors 修正を戻すと 1 件 fail することを確認済み。pre-commit / CI / Stop hook の 3 経路に接続した。

## [2.63.0] - 2026-08-13

実 PR 1 件（medium 帯 core 7 files / 208 lines・effort `xhigh`・全体 81 分・直列 wave **5 本**・agent 12 体）の区間計測と `measure-tokens.sh` を突き合わせて特定した 4 点（GitHub issue #124）。`duration_synthesis_min` が 2 分しかなく、`orchestration-measurement.md ## 14` の切り分けに従えば打ち手は scoring 側ではなく **wave 側**という診断に基づく。

### Changed
- **unmet 分類表の「他リポジトリ」を実体の有無で 2 分割**（`triage-dynamic-gates.md ## 8` / issue #124 (a)）— 旧表は他リポジトリを一律 到達不能 に置いていたが、**兄弟ディレクトリに clone があれば `Read` / `Grep` で普通に届く**。実測では該当する unmet 2 件を Round 2 起動と誤判定し、**直列 wave 1 本（3.6 分 + プロンプト構築）を消費したうえ、同じファイルをオーケストレーターが後から読み直して二重作業になった**:
  - 判定は「target が指すパスを `Glob` / `Read` で 1 度試す」に還元する。**LLM の「たぶん別リポジトリだから無理」を挟まない**ので冪等になる
  - 実体あり = セッション到達可能（v2.60.0 が用意した「メインで直接照会して解決。Round 2 の代替であって追加ではない」経路に載る）
- **追加反証バッチに `confidence + 15 >= 報告閾値` の上乗せゲート**（同 `## 9` / issue #124 (b)）— 上表のゲートは severity で選ぶので confidence を見ない。**本体バッチ（並列）はそれで正しい**が、**追加バッチはこの層で唯一の直列 wave** なので、verdict がレポートに一切影響しない指摘に wave 1 本（実測 6.6 分）を使う経路になっていた:
  - `+15` は最良ケース（`confirmed` が「複数エージェント同一指摘 +15」の発火源）で、**それでも閾値に届かないなら 4 verdict すべてが no-op**
  - **本体バッチには適用しない**（閾値未満でも `🔁` 付録の取り下げ理由を埋めるので説明価値があり、並列なので wave コストがゼロ）
  - 対象 0 件なら起動しない。除外件数はレポートの反証行に出す（silent に落とさない）
  - **v2.62.0 の meta ゲート緩和（#123 C）で発火頻度が上がる側だった**ため、その後始末でもある
- **可変部の共通ブロックをファイル経由に変更**（`orchestration-guide.md ## 3.5` / issue #124 (c)）— §3.5 の対象表に「オーケストレーターが組む可変部の共通ブロック」が無く、体数ぶん手書きになっていた。実測では reviewer 5 + skeptic 1 + meta 1 + 反証 3 の**計 10 本に同一ブロックを繰り返し記述**しており、wave 間のメイン時間 ≈16.1 分（fleet の 26%）がここに効いていた。§3.5 自身の判断基準（複製係数 = 体数）に照らせば明確にパス渡し側なのに表から漏れていた:
  - `triage-signals.sh` の `## meta` が `agent_ctx_file=` を出し、オーケストレーターがそこへ 1 回書く（パス導出は `lib/review-paths.sh` の `agentctx`。式を複製しない）
  - **explorer の「確定事実」をこの共通ブロックに畳んだ** — 従来は「唯一の意図的なインライン例外」だったが、共有ファイルができたので例外でなくなった。10 行上限は**reviewer が読む量**を抑えるために維持
  - 掃除は `publish-review-event.sh` が `$DIFF_FILE` / `$PR_CTX_FILE` と同じ扱いで行う

### Added
- **origin 主張の base 検算をオーケストレーター側に追加**（`orchestration-guide.md ## 5` / issue #124 (d)）— reviewer は `prompts/reviewer-common.md`「severity を付ける前に: base 状態の確認」で縛られているのに、**レポート掲載前に origin を検算する規約がオーケストレーター側に無かった**:
  - 実測では冷や読み skeptic が「本 diff 由来の退行」と主張し、オーケストレーターがそれを支持してユーザーに伝えたあと、反証レイヤーが `refuted`(axis: pre-existing) で覆した。**`git show <base>:<file>` 1 コマンドで決まる事実**だった
  - **冷や読み skeptic は reviewer 側の base 確認規約を継承していない**（`prompts/recall-skeptic.md` が `reviewer-common.md` を参照するのは worktree セットアップと出力フォーマットの 2 点だけ）。v2.62.0 の上流ガードでは塞がらない層
  - **影響の非対称**: 反証レイヤーは effort ≥ high でしか走らないため、low / medium では誰も検算せず誤帰属がそのまま報告される。本検算は effort 非依存

### Fixed

**同版内のセルフレビュー（explorer 1 + reviewer 5）で初稿の欠陥 11 件を検出し、全件対処した。** 11 件中 6 件が「**正本を書き換えたが複製先に伝播していない**」型で、doc がそのまま実行手順になる本プラグインでは doc の consumer が他の doc であるため、コード変更より伝播先が見えにくいことの現れ:

- **`references/reviewer-prompts.md` が旧設計のまま**だった — 両 SKILL が「組み立て方の**正本**」と名指ししているファイルで、可変部テンプレは実値の直書きを指示し、確定事実を「**複製係数が体数ぶん立つ唯一の枠**」と断言していた（新 `## 3.5` と字義的に真逆）。共通ブロック方式へ同期
- **`orchestration-dynamic-rounds.md` の 4 箇所**が「PR 番号・期待 HEAD SHA・`{{MAIN_ROOT}}` 注入（必須）」のままだった。Round 2 / meta / skeptic / 反証の**実行手順の正本**なので、(c) が「reviewer wave では効くが動的ラウンドでは効かない」半端な状態になっていた
- **同ファイルの unmet 分類定義**が (a) の旧定義のままで、手順どおり動くと (a) が runtime で不発になった
- **`skills/review/SKILL.md` に旧「注入（必須）」ブレットが残り**、同じ箇条書き内で新ブレットと矛盾していた（self-review 側は削除済みで非対称）
- **`## meta` の説明と「パスを控えておく」指示に `agent_ctx_file=` が無かった** — 印字（Step 2）から Write（Step 5）まで数ステップ空くのに控える指示が無く、slug は不透明な cksum 値なので取り違えると復元できない
- **`Write` が `allowed-tools` に無かった**（skill / command 4 ファイルすべて）。(c) は Write を必須手順にしたのに宣言が無く、**施策が毎回 no-op になる**経路だった。`validate_plugin_quality.py` は「宣言したが本文で未使用」しか見ないため、逆方向は機械検出されない

**設計の核を壊していた 1 件**:

- **確定事実の「specialist・skeptic を除く」が消えていた**。共通ブロックに畳んだ結果、リポジトリ全体から除外記述が消え、skeptic にも届く形になっていた。`triage-dynamic-gates.md ## 8.5` の「findings 非注入がこのレイヤーの設計の核」と正面から矛盾する。**確定事実を共通ブロックから外し、reviewer 限定のインライン注入（10 行以内）に戻した** — 10 行上限で複製コストは既に抑えられており、false-negative hunter の独立性と引き換えにする価値がない

**条件式・参照先の穴 4 件**:

- **(b) が `{{SEVERITY_THRESHOLD}}` を見ていなかった**。報告マトリクスと `review_severity_threshold` は直列 2 段なので、`CRITICAL` 運用では MAJOR が conf 80 でゲートを通るのに全 verdict が no-op になり、塞ごうとした経路が残っていた。surface-aware 適用時の算術例（MAJOR conf 70 / CRITICAL conf 55）も併記
- **(d) の降格が no-op になる先を指していた** — 参照先の pre-existing 項は「reviewer が既に下げているので追加調整しない」で、申告の無い skeptic 指摘には何も起きない。`scoring-guide.md` に「**オーケストレーターの base 検算で pre-existing と判定した場合**」の項を新設して繋いだ
- **(a) の候補パス導出が未規定で「冪等」が未達**だった。`unmet_information` の target は散文でよい規約（実測 2 件も散文）なので、パスへの変換手順が無いとそこに推測が戻る。`main-root` の親を 1 回 `Glob` して当て、該当が無ければ 到達不能（掘り進めない）と規定
- **(d) の `git show` に base ref 解決のフォールバックが無かった**（`origin/<base>` → `<base>` の 2 段に。どちらも解決できなければ `base 検算: 未実行` を残す）

**その他**:

- `agentctx` に **stale 除去が無かった** — 他の一時ファイルは全て「配る前に消す」or「成功時のみ mv」を持つのに、agentctx だけ run 開始時に消す主体がおらず、publish に到達しない回（payload 検証失敗 / 途中中止 / python3 なし）の残骸を次回が「読めるが前回の値」として掴む経路があった。`triage-signals.sh` が配る直前に `rm -f` する
- **base 検算を `pre_adjust_counts` 記録の前に置いていた** — 降格が「調整で消えた分」の会計から抜け、(d) の効果を事後に測れなくなる。記録の後へ移動
- `## 3.5` の項目列挙に **`base ref` が欠落**し、**書き出しタイミングが未定義**だった（explorer 完了後にしか書けないのに「Step 2 の `## meta` が出すパスに書く」と読めた）。「explorer wave 回収後・reviewer 一括発行の直前に 1 回」「explorer プロンプトは対象外」を明記し、インライン許容の閾値（20 行）を確定事実の 10 行と別の数字にした

**取り下げた指摘 1 件**: 「SKILL が 500 行 warning を超えたまま（509 / 506）」は**全体行数と本文行数の取り違え**。`validate_plugin_quality.py` が見るのは frontmatter を除いた本文で、実測 492 / 491・skill-size warning は 0 件。

### 効果見込みと、変更しなかったもの

**(a) で直列 wave 5 → 4 本**（Round 2 の 3.6 分 + プロンプト構築分）。**(b) は実測ケースでは 0 本削減** — 対象 2 件はどちらも新ゲートを通る（`## 9` が「通る範囲は変えていない」と明記）ので、あれは**判定を式にして運任せを消した**ものであって、no-op バッチが将来発生したときの予防。(c) は wave 数ではなく wave 間のメイン時間に効く。

> issue #124 は「(a)(b) で 5 → 3 本」と見込んでいたが、**(b) のぶんは実測ケースからは導けない**（初稿でそのまま転記していたのを同版内のセルフレビューで訂正した）。次回の振り返りで「5→3 を期待したのに 4 だった＝施策が効いていない」と誤判定しないための記録。

**実測で妥当性が確認できたため変更していない設計**（over-correction 防止の記録）: 規模キャップ（effort `xhigh` の上限 6/10/6 に対し実際 2/5/0）/ explorer の費用対効果（7 分で確定事実 10 項目 → 後段 10 体の裏取りが効いた）/ `triage-guide.md ## 7`「体数を壁時計のレバーとして扱わない」（壁時計は wave 数が決め、体数は token 側を決めていた）/ 最小保証 2 体の固定費（`claude-md-compliance` は 40 tool_uses・12.8 分で MAJOR 0 件だったが、負の結果として価値がある）。

## [2.62.0] - 2026-08-13

`review:completed` の蓄積イベント **49 件（うち区間計測あり 22 件・反証 verdict 計 102 件）** を集計した振り返りに基づく改善（GitHub issue #123）。**計測して分かったことを計測基盤側に還す**版で、レビュー本体のアルゴリズムは変えていない。

### Added
- **降格される典型パターン 4 型**（`prompts/reviewer-common.md` / issue #123 A） — 反証 verdict の**過半が `severity_inflated`**（累計 102 件中 53 件 = 52%）で `refuted`（9%）を大きく上回る。下流で 52% を降格し続けるより **severity の定義を上流で精密にする**方が安い。base 由来 / 読み違え / 影響の過大見積もり / カテゴリの取り違え を判別基準の表にした:
  - **追加の検証手順ではない**（探索予算は据え置き）。手元の情報で**ラベルを選び直す**ための定義で、該当したら 1 段下げて理由欄に型名を書く。CLAUDE.md「Opus 5 で逆効果になる足場」の②（自分でダブルチェックさせる）を踏まないための線引き
  - 「迷ったら下げる」ではない旨を明記。4 型に当てはまらない指摘を予防的に下げると較正が逆方向に壊れる
  - **効果測定用に `adversarial_verify.calibration_schema` を新設**（1 = base 確認のみ / 2 = 4 型明示）。累計比率で読むと施策前サンプルに薄まるため層別が要る
- **`scripts/review-retro.sh`（振り返り集計 / issue #123 E）** — `triage-guide.md` / `triage-dynamic-gates.md` には各層の**ロールバック条件・再監視の条件**が随所に書いてあるのに、**判定するための集計手段が無かった**（本 issue 自体も jq を手で組んで書いた）。条件は比率と件数で決まる決定的な計算なので、LLM に毎回 jq を組ませずスクリプトへ閉じた:
  - 出力は effort × size_tier の fleet 時間・体数、体数 vs 壁時計の相関、検出 → 報告の歩留まり（schema 2 / 閾値別）、反証 verdict 分布（`calibration_schema` 層別）、動的層の発火率と skip 理由、計測マーカーの欠測率
  - **ロールバック条件・再監視条件に該当したときだけ ⚠️ シグナル行**を立てる（閾値とサンプル数下限はスクリプト側）。「サンプルが無いうちは判断しない」（`triage-guide.md ## 7`）を集計側でも守る
  - **publish の直後に毎回実行する**（`## 18`）。集計が「気が向いたときにやる作業」に落ちると条件判定が永久に走らないため
- **`scripts/detect-recent-review.sh`（skill 跨ぎの重複レビュー検出 / issue #123 D）** — `--focus` / `--exclude` は**同一 skill 内**の重複しか防げない。実測では self-review と PR レビューが同一 diff を 2 回舐め、互いを知らないまま同じ 3 件に独立到達していた:
  - 突合キーは **diff の内容ダイジェスト**（`diff_digest`）。HEAD SHA ではなく diff にしたのは self-review が未コミット変更を含むため。内容ベースなので publisher に依らず一致する
  - 検出時のみ **AskUserQuestion** で続行可否を確認する（review Step 2.4 / self-review Step 1.4。`--embed` ではスキップ）。**出力が空なら何も報告しない**（no-op を報告しない）
  - **前回の指摘本文は参照しない** — 判定材料を payload だけに限り、前回の結論に引きずられないようにする
- **`measurement_gaps` / `diff_digest` payload フィールド** — いずれも `publish-review-event.sh` が算出して注入する（SKILL からは渡さない）。前者は `duration_*` が `-1` になった理由を「打ち忘れ」と「該当なし」に分け、**欠測率そのものを計測対象**にする

### Changed
- **区間マーカーの打点規約を `mark wave` の 1 本に統一した**（issue #123 B） — `duration_synthesis_min` の保有率 **3/49**・`agents.explorer_waves` **2/49** と計測が機能していなかった。原因は打点のたびに `t1b`（explorer）と `t1c`（その他）を**判断させて**いたこと。「wave を回収したら `mark wave`、explorer wave なら `--explorer`」に一本化した:
  - **逆算による補完はしない。** publish 時刻から推定すれば欠測は消えるが、それは誤値であって計測ではない（`## 13.1` の「縮退先は欠測であって誤値ではない」と同じ原則）。欠測は `measurement_gaps` として可視化する側で扱う
  - **explorer 打点を synthesis 側に混ぜない**（スクリプトで分離）。混ぜると reviewer wave の打点を落としたときに「もっともらしい過大値」が出る
  - 旧キー（`mark t1b` / `mark t1c`）はエイリアスとして受理し続ける
- **meta-reviewer の起動ゲートを緩めた**（`gate_schema: 3` / issue #123 C） — 旧ゲートは高 severity の存在だけを条件にしており、**実測 xhigh 14 件中 `fired=1`**（skip 理由は全件 `no-high-severity`）とほぼ常時不発だった。「報告見込みの MAJOR が 3 件以上」を起動条件に追加した:
  - **緩めてよくなったのは v2.61.0 で wave コストが消えたから**（meta は反証と同一 wave）。増えるのは meta 1 体ぶんの token だけで、xhigh / max は明示 escalation なのでこの帯に限れば見合う
  - **effort ゲート（xhigh/max 起点）は据え置く。** 昇格の判断軸は価値率だが、`fired=1` では出せない。**まず起動サンプルを貯めるのが先**
  - **ロールバック条件つき**: `gate_schema >= 3` かつ `fired=true` が 10 件以上で `findings_added > 0` が 20% 未満なら層を畳む。判定は `review-retro.sh` が自動で出す
- **`review-timing.sh mark` が失敗しなくなった** — `start` 未実行・一時ファイル消失でもファイルを作り直し、stderr に警告を出して exit 0 で返す（issue 報告時に `mark t1b` が exit 1 で落ちていた）。マーカー 1 個の失敗でレビュー本体を止めない。`mark t2` 時に wave の打点が 1 つも無ければその場で警告する
- **payload テンプレートを両 SKILL から `orchestration-measurement.md ## 16` へ移した** — 「payload 契約の正本は `## 16`」と書きながら**テンプレート本体だけが SKILL 側に 2 つ**あり、フィールドを足すたびに 3 箇所を同時に直す形になっていた。移設で両 skill の差分（`pr` 固定値 / `head_verified` / `comment_polish` の 3 点）も 1 画面で見えるようになる。publish 直前に `## 16` を Read する既存手順のままで足りる

### Fixed

**同版内のセルフレビュー（reviewer 8 + 反証 3 + meta 1）で初稿の欠陥 12 件を検出し、全件対処した。** 「計測基盤を直す版で、その計測基盤の集計側に判断を誤らせる欠陥を入れていた」という構図だったので、以下は再発防止の記録でもある:

- **集計の母集団定義が節ごとにアドホックだった**（4 件が同根） — `review-retro.sh` に共通の層別を入れて解消:
  - **`layer_stats()` が版マーカーで層別していなかった**。`triage-dynamic-gates.md` は skeptic に `attribution_schema >= 2`、meta に `gate_schema >= 3` の絞り込みを**必須**と定め、「壊れた計測を根拠に不可逆な撤去をしない」とまで書いてあるのに、**そのロールバック判定を実装する側が絞り込みを落としていた**（同ファイル内で反証 verdict 側だけが `calibration_schema` で層別できていた非対称）
  - **meta シグナルの分母に「設計上 meta が起動しない帯」が入っていた**。既定 effort=high を 8 回回すだけで「1 度も起動していない」が必ず点灯する（反証層が 8 件投入して再現）。`skip_reason` が `effort` / `config` / `scope` / `emergency` の回は分母から外す
  - **相関の結論文が `r` の値に依らず固定だった**。「体数は壁時計のレバーではない」を無条件に印字しており、**このリポジトリの実データで `r = 0.877` の直後に出ていた**。`n < 10` は解釈しない / `|r| >= 0.6` は ⚠️ シグナルとして再監視条件に載せる、へ分岐化
  - **歩留まりの `schema != 2` が前方非互換だった**。次の版 bump でセクションが無音で消える。`>= 2` にして版ごとに層別表示する
- **「検出できなかった」と「該当なし」を同一出力に潰していた**（3 件が同根）。**この版の中核成果は `measurement_gaps` でまさにその区別をフィールド化したこと**なのに、同版で入れた consumer 2 本がその区別を捨てていた:
  - `--json` が「0 件」「ログ未存在」で **Markdown を返していた**（機械可読契約の破れ）。両経路とも JSON を返す
  - 明示指定した `--diff` の不在が silent だった（caller のバグと「重複なし」が区別できない）。**SKILL から `--diff` を落とし**（自力導出と等価で失敗モードごと消える）、明示指定時のみ WARN する
  - 突合キーを算出できなかった回に痕跡が無かった → `measurement_gaps` に `diff-digest` を追加。あわせて「欠測は gaps で見える」という**存在しない機構を指していたコメント**を実装に追随させた
- **`diff_digest` が review / self-review 間で一致しないのに doc が「publisher に依らず一致」と保証していた**。review は `gh pr diff`、self-review は `git diff BASE..HEAD` + `--cached` + unstaged の**3 本連結**で diff を作るため原理的に一致しない（反証層が実 PR で実測: `1462260100-1256` vs `2713407599-105966`）。**issue #123 D の動機シナリオがまさにこの経路**だったので、doc を実態に合わせるだけでなく**弱いキー `diff_files`（変更ファイルパス集合）を併設**して skill 跨ぎを拾えるようにした（弱いキーの一致は「重複の疑い」どまりと明示）
- **`except OSError` が `UnicodeDecodeError` を捕捉していなかった**（`ValueError` のサブクラス）。`readlines()` は全体を先にデコードするので、共有ログである `.claude/events.jsonl` に非 UTF-8 バイトが 1 つ混入すると新規 2 スクリプトが恒久クラッシュする。`errors="replace"` で、壊れた行だけが既存の `except ValueError` に落ちる設計どおりの縮退に戻した
- **空白を含むリポジトリパスで新規 2 スクリプトが機能停止していた**。パス集合を空白区切り文字列に畳んで未クォート展開しており、`review-retro.sh` は「計測データがまだ無い」と**事実に反する断定**を返していた（3 reviewer + 反証層が bash で end-to-end 再現）。配列 + `${ARR[@]+"${ARR[@]}"}` へ
- **`lib/review-paths.sh` の「この式を他所へ複製しないこと」に反する複製があった**。events.jsonl の場所導出 12 行が新規 2 本に逐語複製（`diff -u` で文字単位一致）。`review_event_logs()` / `review_diff_keys()` を lib に追加して 3 スクリプトから呼ぶ形に集約
- **`explorer_waves` の規約と計測意味論が矛盾していた**（meta-reviewer の指摘）。「explorer wave を回収したら `--explorer`」を普遍則としながら `>= 2` を「一括発行違反」と断定していたため、**xhigh/max で Round 2 の追加 explorer を起動すると規約どおりの動作が誤検知される**。`--explorer` は**初回 explorer wave 専用**と定義し、Round 2 の追加 explorer は `mark wave` で打つことを両 SKILL に明記
- **上流降格に透明性の記録が無かった**（反証層が refuted の副産物として発見）。下流（反証）降格には `🔁` 付録があるのに、今回追加した降格典型 4 型で `{{SEVERITY_THRESHOLD}}` を跨いだ降格は痕跡が残らない。`## below-threshold` に `demoted-across-threshold: <型名> N` を添える規約を追加
- **同梱シェルスクリプトに機械的検証ゲートが 1 つも無かった**（meta-reviewer の指摘。上記の複数件の共通原因）。`shellcheck` / `bash -n` / `py_compile` はリポジトリ全体でゼロヒットで、**420 行の bash + 埋め込み Python が構文検証を一度も経ずに配布される**状態だった。`validate_plugin_quality.py` に `check_shell_syntax`（`bash -n` / errors 扱い）を追加し、pre-commit と CI の両方で掛かるようにした
- **`orchestration-measurement.md` の目次に `## 19` が無かった**（`orchestration-guide.md` の索引は `## 18` / `## 19` の両方が漏れ）。冒頭の「レビュー本体の実行には不要」も `## 19` だけ例外である旨を明記

- **反証レイヤーの実測分布の記述を累計 n=102 に更新**（`triage-dynamic-gates.md ## 9` / `design-notes/scoring-rationale.md`）。あわせて **「この 52% を上流対策の効果測定に使わない」**旨と、v2.55.0 の上流ガードに版マーカーを付け忘れていた経緯（プロンプト変更はゲート変更ではないと読んだが、**計測値の意味は同じように変わる**）を根拠側に記録した
- `orchestration-measurement.md` の「`wave` は毎回追記して**よい**」を「追記**する**」に直した（v2.60.2 で `review-timing.sh` 側だけ直していた許可の含意が、正本側に残っていた）
- `review-timing.sh` のサブコマンド数の記述が 4 のままだった（実体は `waves` / `gaps` を含めて 6）

## [2.61.0] - 2026-08-13

`self-review` 1 件（`effort: xhigh` / `size_tier: large` / core 25 files・1694 lines / 全体 57 分・agent 18 体・約 335 万 tokens）の `review:completed` 実測に基づき、**breadth（体数）ではなく wave 数と重複探索**を削った版（GitHub issue #122）。検証層（反証 2 体が 5 件を severity 降格・1 件を refute / skeptic 単独由来 1 件 / meta 単独由来 1 件）は費用対効果が確認できたため削っていない。

### Added
- **`agents.explorer_waves`（`t1b` マーカーの行数）** — 「explorer は同一メッセージで一括発行する」規約（`orchestration-guide.md ## 0`）は v2.35.0 から正しく書かれていたが、**破ったときに計測へ現れない**ため事後に検知できなかった。実測では 1 体を単独発行してから残り 3 体を次のメッセージで出したため `duration_explore_min` が 18 分（7.7 + 9.2）— 一括なら wave 内最長の約 9 分で済んでいる:
  - **マーカー種別を増やさずに検知する**。`t1b` は「explorer 結果の回収直後」に打つ規約なので、wave ごとに打てば行数がそのまま wave 本数になる（`review-timing.sh waves`）。`durations` は最後の `t1b` を採るので `duration_explore_min` の意味は変わらない
  - 値の注入と WARN は `publish-review-event.sh` が行い、**SKILL 側は渡さない**（自己申告にすると系統的に「1」へ潰れる）。`>= 2` で「一括発行が破られた可能性」、`agents.explorer >= 1` かつ `0` で「マーカーの打ち忘れ」を stderr に出す
- **explorer の「確定事実」枠（`## 確定事実（explorer 共通・裏取り済み）`）** — 実測で**同じ事実に 5 体が独立到達**し（`next.config.ts` に `serverActions` が無く Next 既定の 1MB が効く）、5 体それぞれが同じ 2 ファイルを読み直していた。explorer 出力に `#### 確定事実`（最大 5 項目・`ファイル:行` 必須）を設け、統合したものを**全 reviewer に共通注入**する:
  - 複製係数が体数ぶん立つ**唯一の意図的な例外**なので、**合計 10 行以内**で殺す（超えるなら選択的注入に落とす）。消しているのは複製コストではなく reviewer 側の重複探索
  - reviewer 側は**裏取り済みとして扱い再確認の Read をしない**（「参考情報」だと結局各自が読み直し、複製コストだけ増える）。矛盾を観察したときだけ自分で Read して明記する
- **共通モジュール explorer 必須ルールの規模下限** — 実測では**型引数を 1 つ足しただけ（`+5 -2` 行）**の共通モジュール変更に explorer 1 体が 13.6 万 tokens・35 tool_uses を費やして「問題なし・後方互換」と結論していた。`importers ≤ 5` かつ後方互換な変更かつ他の explorer 条件に非該当なら reviewer の Read に委ねる（`triage-signals.sh` の `shared-module` 行に呼び出し元の概数を追加）。v2.12.0 の緩和意図は撤回せず、**波及先が数えられて少ない場合に限る**

### Fixed
- 上記 3 点をセルフレビューで検証し、初稿の不備を修正した（同版内で対応済み。以下は「入れた変更が意図どおり効かない」型で、実行時に落ちるものは無い）:
  - **`importers` の計数失敗が explorer 下限ゲートを fail-open させていた** — `wc -l` は上流が失敗しても数値を出すため `?` フォールバックが到達不能で、失敗が `0`（下限 `≤5` を最も緩く通す値）に潰れていた。`git grep` の終了ステータス（0/1 は正常・2 以上はエラー）で分岐するよう修正
  - **`git grep` の既定 pathspec が cwd だった** — `self-review` は worktree に入らず cwd がセッション起動ディレクトリのままなので、リポジトリルート以外から起動すると探索範囲が縮み、`$f`（repo ルート相対）との自己除外も効かなかった（実測: repo root 85 件 → サブディレクトリから 5 件）。`git -C "$WT" --full-name` で repo ルート基準に固定
  - **「過大見積もりだから安全側」は片側だけの断定だった** — 追跡済みファイルの literal 一致しか見ないので、未追跡ファイル・barrel / path alias 経由の import を取り逃して**過小にも振れる**。両方向を明記
  - **同一 wave 化の伝播漏れ 3 件** — 毎回読む正本 `orchestration-guide.md ## 0` が meta を「単体起動＝一括発行の対象外」と宣言したまま／meta を high 起点へ昇格させない根拠「直列 wave を 1 本足す」が 2 サイトに残存（`triage-dynamic-gates.md ## 8.5` / `triage-rationale.md`。**昇格の判断軸は wave コストではなく価値率に移った**旨を明記）／反証の体数上限「3 体・15 件」が 4 箇所で未更新（実効 4 体・20 件）
  - **参照・記述の誤り 4 件** — `triage-guide.md` の典拠が `## 7` を指していた（実体は self-review SKILL の規則）／両 SKILL の 5.8・4.8 冒頭と各フェーズのスキップ先ポインタが旧実行順のまま／`review-timing.sh` のヘッダが t1b にも「全 agent wave で打つ」と読める書き方だった／`README.md` の Phase 5.6 説明が単独ラウンド前提のまま

### Changed
- **meta-reviewer（5.6 / 4.6）と反証レイヤー（5.9 / 4.9）を同一 wave で一括発行**（実測で約 8 分の短縮 / `design-notes/pending-optimizations.md` に未実装案として置いていたものを実装）。両者は入力が同じ「reviewer の全指摘」で**互いの出力に依存しない**（meta は足す係・反証は較正する係）。冷や読み skeptic を reviewer wave に相乗りさせたのと同じ理屈:
  - **唯一の依存**（meta が足した指摘も反証対象）は **追加バッチ 1 体・上限 5 件**に閉じた。`[meta]` タグ付き指摘が反証ゲートに該当したときだけ直列で走り、0 件なら wave は増えない（期待値で削減）
  - 前提として**冷や読み skeptic の統合（5.8 / 4.8）をこの wave より前に済ませる**（skeptic の指摘を反証対象に含めるため。統合は agent を要さないメイン作業）
  - 見送っていた理由「xhigh/max でしか meta が走らないので既定 high では効果ゼロ」は据え置かない — **meta が走る帯は 1 wave の単価が最も高い帯**でもあるため
- `triage-guide.md ## 5.1` の wave 表・レポートの「直列 wave」行を `[meta+反証]` / `[追加反証]` に更新

## [2.60.2] - 2026-08-12

### Fixed
- **`review-timing.sh` の `t1c` 説明が「追記して**よい**」と許可を含意していた**。正本（`orchestration-dynamic-rounds.md`「回収したら毎回書くのが正しい運用」）は義務なので「追記**する**」に統一する。「1 回だけ書けば足りる」と読めると v2.60.1 で塞いだ打点漏れを再び誘発する
- `mark` 分岐のインラインコメントがヘッダ（15-16 行）と同内容を再掲していたので 1 行に圧縮（`durations` の後勝ちという非自明な事実は残す）

## [2.60.1] - 2026-08-12

v2.60.0 のセルフレビューで検出した **「正本を直したが消費サイトの片方が旧版のまま」型の同期漏れ**を全件閉じた版。挙動の追加・変更はなく、v2.60.0 が意図した挙動を実行経路に届かせる修正のみ（変更はすべて `*.md`）。

### Fixed
- **Round 2 の 3 分類が実行手順の正本に届いていなかった**（`orchestration-dynamic-rounds.md ## 6`）。手順 1.5 / 2 が「repo 内 / repo 外」の二分のままで、SKILL が「`## 6` の手順に従う」と指示する経路では**旧規範が勝ち、v2.60.0 の変更が構造的に不発**になっていた。3 分類とセッション到達可能 target のメイン照会経路を手順側に反映した
- **同じ 3 分類化が `self-review` に未適用だった**（Phase 4.5）。review 側だけ更新され、self-review はスキップ条件が旧語彙のまま・レポート雛形だけが `スキップ（unmet をメインで直接照会して解決）` を持つ自己矛盾状態だった
- **`mark t1c` の打点が一部の agent wave 回収点で欠けていた** — auto-retry（`orchestration-guide.md ## 5`）/ Round 2 / 反証レイヤー / 冷や読み skeptic の fallback 単独起動。打ち漏らすと欠測（`-1`）ではなく**そのフェーズの agent 稼働時間を丸ごと含んだ過大値**が出るため、誤りが誤りとして見えない。包括指示の射程を「すべての agent wave の回収点」へ広げ、各フェーズにも明示を足して 5.6 / 4.6 だけが特別扱いだった非対称を解消した
- **`t1c` がマーカー一覧から漏れていた**（両 SKILL Step 1 のコメント / `orchestration-measurement.md ## 13.1` / `## 14` の見出し）。レビュー開始時に最初に読む全体像なので、ここが 3 つのままだと後続の打点漏れを誘発する
- **「Phase 5.6 だけが規模帯に連動する」が過剰一般化だった**（`triage-dynamic-gates.md ## 8`）。Phase 5.5 は起動可否こそ帯非連動だが**段数は従来から帯連動**（`triage-guide.md ## 6.3` / `## 5.1`）で、断定のままだと `small` 帯 + xhigh で 2 段経路が選ばれ規模キャップ（explorer 0 体）を上書きしうる。射程を「起動可否が帯連動するのは 5.6 だけ」に限定し、effort 適応表にも 1 段圧縮の注記を足した
- **plugin.json / marketplace.json / INDEX.md の description が v2.60.0 の挙動変更と矛盾していた** — 「深さを担う層（… meta …）は規模で削らない」と「triage / explore / fleet / closing に分割」の 2 点。`validate-ssot.sh` は plugin.json ↔ marketplace.json の文字列一致しか見ないため、**両方が同じまま古くなるこのケースは機械検証を素通りする**
- **`triage-guide.md ## 8.5` / `## 9` への参照が壊れていた**（両 SKILL の計 4 箇所）。分冊時に `triage-dynamic-gates.md` へ移った節を旧パスのまま参照していた
- **記述精度**: v2.60.0 の Added に `prompts/focus/doc-substance.md` の変更を追記／`orchestration-measurement.md ## 16` の「skeptic は n=15」を正本（昇格 n=8・ロールバック判定 n=15）に訂正／`triage-rationale.md` の「全体 47 分」を「レポートまでの 47 分」と明示し、単位が復元できなかった `+ 529` を「リトライを含む」に置き換え

## [2.60.0] - 2026-08-12

`review` 実行 1 件（`size_tier: small` / `effort: xhigh` / 全体 58 分・レポートまで 47 分）の実測から、**壁時計の内訳が構造的に見えていなかった**問題に対処した版。`duration_fleet_min` 44 分のうち agent wave の実時間は約 24 分で、**残り約 20 分（46%）がオーケストレーター側**だったが、どの payload フィールドにも現れていなかった。支配的な区間が不可視だと「時間が長いから体数を減らす」という `## 7` が禁じている誤った打ち手に誘導される。

### Added
- **`duration_synthesis_min` と `t1c` マーカー** — 最後の agent wave を回収してからレポート出力までの区間。「回収済み ＝ 全 agent 終了済み」なので **agent 非稼働が構造的に保証される唯一の区間**で、オーケストレーター時間の**下限値**として読む:
  - `## 14` の「**マーカーを増やして測ろうとしないこと**」（v2.43.0）は **プロンプト組み立て時間の分離**についての結論であり、そこは正しい（書く行為＝ Agent call の発行なので分離不能）。**射程を「Agent call の前後に置くマーカー」に明確化**し、wave 回収後の区間は対象外であることを追記した。既存の結論は削っていない
  - `t1c` は **wave ごとに毎回追記する**（`durations` の awk が後勝ちで最後の値を採る）。動的ラウンドは起動可否が実行時に決まるため、「最後の wave の後だけ書く」規約にするとスキップ時に書き忘れて欠測になる
  - wave 間のプロンプト構築・分冊 Read は依然 wave 区間側に残るため**全量ではない**。`duration_fleet_min - duration_synthesis_min` が「agent wave + wave 間のメイン時間」
- **claim grounding に分類 ②' ツール検証可**（`prompts/reviewer-common.md`）— 「repo の外」と「確かめられない」は別のことなのに、旧 ③ が両方を飲み込んでいた。実測では **reviewer 3 体全員が外部 API のレスポンス形状を「未認証のため検証不能」として ③ に落としたが、オーケストレーターは同じ情報を数コールで取得できた**（結果は MAJOR → CRITICAL 昇格 1 件と偽陽性 1 件の除去）。**read-only・3 コール上限・書込禁止**の枠付きなので「探索を延長しない」原則は維持している。あわせて `prompts/focus/doc-substance.md` の A 軸 grounding にも ②' を反映した（doc が外部ツール / API の挙動を規定している場合は実照会する / 兄弟 doc 同士の整合だけで正誤を決めない / 二重定義は別途 MAJOR 相当）
- **`meta_reviewer.gate_schema`** — 下記のゲート変更に対する版マーカー。v2.59.0 で `## 16` に足した「**ゲートを動かす変更には必ず版マーカーを足す**」規約の初適用（`1` = 帯非連動 / `2` = 帯連動）
- **reviewer プロンプト可変部の予算**（`reviewer-prompts.md`）— 1 体 40 行以内・スロットを埋めるだけ。本文をパス渡しにしても、**可変部に散文で観点解説を書けば同じコストが `main.output`（単価最大）に戻る**。同じ読み替えを 2 回書いたらテンプレート側へ移す規約を明記

### Changed
- **meta-reviewer を `size_tier: small` かつ BLOCKER 不在でスキップ**（`skip_reason: "size-tier"`）。`## 6.3`「規模キャップが削るのは breadth だけ」に対する**唯一の例外**。実測 1 件で meta は **8.9 分（全体の約 2 割）を使って `findings_added: 0`**、同じレビューの反証レイヤーは 6.2 分で 6 件中 4 件を較正しており、同じ 1 wave の使い方として非対称だった。仮説は「`small` 帯は reviewer が 3 体まで絞られるので**探す相手そのものが小さい**」:
  - **⚠️ 根拠は n=1 で、このリポジトリの通常の基準を下回る**（skeptic 昇格は n=8 / 反証縮小は n=19）。v2.59.0 自身が「段階 2（帯連動ゲートの採否）はデータが貯まってから」と書いた箇所を**一部踏み越えている**
  - **ロールバック条件つきの暫定措置**。`small` 帯で meta を意図的に起動した対照実行 5 件のうち `findings_added > 0` が **1 件でもあれば即差し戻す**（recall を削る方向の変更なので疑わしければ戻す側に倒す）。差し戻し時も `gate_schema` は `1` に戻さず **`3` を新設**する（版は単調増加）。経緯と条件の正本は `design-notes/triage-rationale.md`
  - **BLOCKER があれば帯に関わらず起動する**（meta の役目は高リスク変更の盲点検出なので、最もリスクが高い経路は残す）。**他の depth 層（skeptic / 反証）へ横展開しないこと**
- **Round 2 のスキップ判定を「repo 外」から「到達不能」へ**（`triage-dynamic-gates.md ## 8`）。二分を 3 分類に分け、**セッションから MCP / CLI で届く外部状態は Round 2 を起動する前にメインコンテキストで直接照会して解決してよい**とした（wave を 1 本使わず受け渡しロスも無い）。旧分類では「外部サービスの実挙動」が全件 repo 外に落ち、**取れる情報を「構造的に空振り」と誤判定して wave ごと捨てていた**
- **Phase 0 の surface 判定で `triage-dynamic-gates.md` を Read しない**（`SKILL.md ## 3.4`）。ダイジェストの `## surface` を直接読む。オーケストレーターの分冊 Read は **diff サイズと無関係な固定費**なので、小さい PR ではこれが支配的になる

### Fixed
- **`SKILL.md ## 3.4` と分冊の矛盾**: SKILL 本文は surface 判定のために `triage-dynamic-gates.md ## 8.5` の Read を指示していたが、**分冊側の冒頭は「`triage-signals.sh` が機械適用済みなので Phase 0 の時点で本ファイルを読む必要はない」と明記**しており、SKILL 側だけが不要な Read を強制していた

## [2.59.0] - 2026-08-12

残っていた計測基盤の 4 件（#121 / #115 / #120 / #110）をまとめて閉じた版。いずれも**削減は生まないが、削減の可否を判断できるようにする**もの。

### Added
- **`meta_reviewer` payload フィールド**（`fired` / `skip_reason` / `findings_added`。GitHub issue #121 段階 1）。`recall_skeptic` には `fired` / `findings_added` があるのに **meta は人間向けレポート行だけで `.claude/events.jsonl` から集計する手段が無く**、価値率が出せないため `triage-guide.md ## 6.3` の「meta-reviewer は帯に関わらず削らない」判断を再評価できなかった（`## 7` の「サンプルが無いうちは判断しない」に従うと永久に判断不能）:
  - 由来タグ **`[meta]` / `[meta:dup]`** をレポート契約に追加（`[recall-skeptic]` と同型）。タグを落とすと publish 時点で由来を再構成できず `findings_added` が記憶依存で 0 へ潰れる
  - **`findings_added` は meta の価値を捉えきらない**ことをフィールド定義に明記した。meta は「単独起動されなかった観点を自分で当たって『指摘なし』と閉じる」価値も出すが、それはこの数値に現れない。**価値率が低くても機械値だけで撤去判断をしない**
  - 段階 2（帯連動ゲートの採否）はデータが貯まってから。本版では**判断していない**
- **`recall_skeptic.gate_schema`**（GitHub issue #115）。`## 8.5` の監視クエリ①（「昇格後は `skip_reason="effort"` が消えるはず」）は、**昇格前のサンプルが永久に残るため常に「信号あり」を返し、本物の実装バグを検知できない**状態だった。`attribution_schema`（由来タグの版）は gate の版を識別しないため、publisher 自己申告の版マーカーを別に持たせた。監視クエリ①に `gate_schema >= 2` の絞り込みを入れた
  - **一般化して `## 16` の共通ルールに 1 行足した**: 「**ゲートを動かす変更には必ず版マーカーを足す**」。effort ゲート・起動条件・算出方法を変えると**フィールドの有無は変わらないのに意味が変わる**ため、「フィールドの有無で層別する」規約だけでは新旧を区別できない。今後 meta-reviewer や反証のゲートを動かすときも同じ穴に落ちる
- **反証 verdict 分布の偏り検知**（GitHub issue #110）。`X >= 5` かつ単一 verdict が実施件数の **80% 以上**なら、反証行の次行に注記を 1 行出す（`※ severity-inflated が 7/8（88%）と偏っています。降格の妥当性を検算する価値があります`）:
  - `## 10` 手順 2 のバッチ切り分けは**バッチ内汚染**を防ぐが、**プロンプト自体が特定 verdict へバイアスした場合は検知できない**（実測: 2 バッチが独立に `severity-inflated` 7/8）
  - **偏り = 誤りではない**。実測ケースは Playwright の実幅計測や mutation test を伴い質は高かった。注記は「検算する価値がある」までで、**自動で verdict を覆さない**
  - `X < 5` では注記しない（少数では偏りが偶然で起きやすく常時ノイズになる）。判定はメインコンテキストで数えるだけで agent の追加起動は不要

### Changed
- **`recall_skeptic` の価値率が既知の過少計上を含むことを `design-notes/triage-rationale.md` に記録**（GitHub issue #120）。dup を分子に入れない判断自体は妥当なので変えないが、**二値でしか見ていないため「独立到達かつ根拠・修正案が上位互換だった」ケースが 0 に計上される**（実測: dup 判定の skeptic 版だけが修正案の核を持ち、最終レポートに採用されたのにその回の `findings_added` は 0）:
  - **第 3 のタグは増やさない判断**。上位互換かどうかの判定に主観が入り、`findings_added` の機械的な明快さを損なう副作用の方が大きい
  - 歪みは**実態より低く出る方向にのみ**効くので、`## 8.5` のロールバック判断では **閾値を下回ったときだけ**レポート本文の確認を要する（上回ったなら追加確認は不要）と非対称に規定した
- `agents` の除外規定を「meta / skeptic は専用フィールドで観測する」に更新（`agents` は体数上限の効果測定用で、1 体固定の検証層を混ぜると上限との対応が崩れる）
- 両 SKILL の payload テンプレートに `pre_adjust_counts.schema` / `severity_threshold` / `gate_schema` / `meta_reviewer` を反映（v2.58.0 で `## 16` に定義した 2 つがテンプレート未反映だった）

## [2.58.1] - 2026-08-12

### Changed
- `triage-signals.sh` の lockfile コメントを self-review の `--base` 経路にも合う表現に直し、言い換えの重複を削った（quality-check セルフレビューのコメント推敲提案）

## [2.58.0] - 2026-08-12

`/quality-check` のセルフレビューが v2.53.0〜2.57.0 に対して出した指摘（BLOCKER 1 / MAJOR 7 + マトリクス外 8）を全件修正した版。**自分で入れた計測・注入の 3 つが、いずれも「欠測ではなく誤値」に倒れていた。**

### Fixed
- **取り込み内訳が `attachment` 経由を分母から落としており、Agent 占有が系統的に過大だった**（#118 の修正が別の誤配分を作っていた）。`type: "attachment"` のエントリ（hook stdout の注入・skill/agent listing・編集ファイルのスニペット）も同じくコンテキストに入るのに `tool_result` しか数えていなかった。実測で attachment は tool_result 合計の 0.6〜2.0 倍あり、**同一セッションで Agent 占有が 33.9% → 21.9% に是正**された。注入本文のフィールドは type ごとに異なるため allowlist（`content` / `stdout` / `stderr` / `snippet` / `addedLines` / `addedBlocks`）で拾い、どれも無いときだけ全体長にフォールバックする（黙って 0 にしない）
  - あわせて「`main.cache_write` はこれと参照 doc の合算」という断定を撤回した。**表の合計は cache_write の 1 割前後**にすぎず（大半はターンごとに再キャッシュされるプロンプト前半）、`Read` は既に表の中にあるので名指しも誤っていた。「取り込み全体に占める比率」に言い直し、**表は cache_write の分解ではない**（桁が合わないのが正常）と明記
  - **`cache_read` は「前後比較には使わない」から「単価は低いが総量は最大になりやすい。往復削減の効果はここに出る」に訂正**。`prompts/reviewer-common.md` 自身が「サブエージェント側のコストの 45% が `cache_read`」を根拠にツール使用規約を定めており、往復削減という主要な改善軸の効果が計測の読み方から丸ごと落ちていた
- **`main-root` の導出が誤値に倒れうる 2 経路を塞いだ**（#113 の対策が無シグナルで無効化される穴）。`--git-common-dir` の親は「メイン作業ツリー」ではなく、**submodule では `<super>/.git/modules`**（`.git` 内部）を、`--separate-git-dir` では gitdir 置き場の親を指す。さらに GCD が空のとき無警告で `pwd`（= review では worktree 側）に縮退していた:
  - 導出を `lib/review-paths.sh` の **`review_main_root()`（`git worktree list --porcelain` の 1 行目）に一本化**した。linked worktree からもメイン側を返すことを実測で確認済み。3 箇所に散っていた式の複製もこれで解消
  - **導出失敗時の縮退は「空」であって `pwd` ではない**。`main-root` 行ごと出力せず stderr に WARN を出す。orchestration-guide `## 1.1` にも「行が無ければ `{{MAIN_ROOT}}` を注入しない」を規定し、`prompts/reviewer-common.md` 側にも「未置換なら本節を適用しない」ガードを置いた（誤値を注入するより注入しない方が安全側）
- **`dep-dir` が symlink を辿ってリポジトリ外を「読んでよい依存 dir」として広告していた**（CWE-59）。対象名は全て gitignore 慣例名で実体が無いのが普通なため、同名 symlink がコミットされていても気づかれにくい。`[ -L ]` で除外し、実体が `main-root` 配下に収まることも `pwd -P` の prefix 一致で確認する。**反証レイヤーは「PR 由来の symlink は main clone に着地しない」（review は worktree 側に checkout する）を実測で示して BLOCKER → MINOR 相当と判定したが、欠陥自体は本物**なので塞いだ
- **`pre_adjust_counts` の算出方法が v2.54.0 で非可換に変わったのに層別できなかった**。フィールドの有無は変わらないため「フィールドの有無で層別する」という自リポジトリの規約下では新旧を区別する手段が存在しなかった:
  - **`pre_adjust_counts.schema`（欠落 = 1 / v2.54.0 以降 = 2）と `severity_threshold` を payload に追加**。schema 2 は `## below-threshold` 由来ぶんが **dedup されない**（reviewer 横断の生合計）ので、schema 1 と同じ列で比較すると重複計上で効果が過大に出る。監視 jq と版マーカー一覧も同時に更新した
  - `## below-threshold` の書式を **severity ごとの複数行に一般化**（`review_severity_threshold = "CRITICAL"` 運用では MAJOR も抑制対象になるのに `MINOR:` 1 行しか例示が無く、入れ先が未定義だった）。両 SKILL の集計手順も「**同名 severity のバケツへ**足す」と具体化
- **`{{SEVERITY_THRESHOLD}}`（両 skill 共通）が「review のみ」の `## 1` 配下にあり self-review 経路から辿れなかった**。独立節 `## 2` に格上げし、`## 0` の skill 差分表に `{{MAIN_ROOT}}` と `{{SEVERITY_THRESHOLD}}` の行を追加した。`## 1` 用の rationale ポインタが `## 1.2` 配下に取り残されていたのも戻した
- **`orchestration-dynamic-rounds.md` の 4 起動点（Round 2 / meta / skeptic fallback / 反証）に注入指示が反映されていなかった**。**Round 2 は #113 が塞ごうとした「依存が読めず検証不能」が最も起きる場所そのもの**で、ここで `{{MAIN_ROOT}}` が未置換だと再起動 reviewer が `ls {{MAIN_ROOT}}/...` をリテラル実行して失敗する
- **doc の版ラベルが実バージョンと不一致**（`v2.56.0` → `v2.57.0`。`triage-dynamic-gates.md` / `triage-rationale.md`）。**CHANGELOG の「両 SKILL に注入指示を置いた」も誤り**で、実際は review のみ（同エントリ末尾の「self-review は注入不要」と矛盾していた）。`triage-rationale.md` の母数矛盾（「有効な 13 件」と「13 件中 1 件欠測」の併存）も「取得を試みた 14 件のうち有効 13 件」に明確化した
- **実測値（`severity_inflated` 60% / `refuted` 6%）の 6 サイトへの複製をやめた**。実行時プロンプト（`reviewer-common.md` / `adversarial-verify.md`）と `scoring-guide.md` は**規範の記述**（「較正が主機能」）だけを持ち、比率は `design-notes/scoring-rationale.md` 1 箇所 + ポインタに集約する。n が増えるたび 6 箇所を同期する運用は機械検証もできず、既に版ラベルで同期漏れが 1 件出ていた
- `HEAD 検証:` 行の必須指示が新設節の配下に押し出されていたため、`### HEAD 検証結果の申告（worktree 起動時は必須）` の見出しを与えて所属を明示した

### Changed
- **`## below-threshold` が CLAUDE.md「Opus 5 足場③」に反する方向であることを `design-notes/scoring-rationale.md` に明記**した。**効果測定の盲点**（閾値を知った reviewer が *そもそも形成しなくなった* MINOR は `pre_adjust_counts` に現れない = この施策で最も起きやすい劣化が計測の死角に入る）と、切り分け方法（`review_severity_threshold = "MINOR"` の対照サンプル）、撤去条件を併せて記録した
- ルート CLAUDE.md のバージョニング規約に **bump 種別の判定基準**を追記（`docs` commit で変更が `*.md` + version/CHANGELOG のみなら PATCH。MINOR は `plugin-manager:update-all` の利用者に誤ったシグナルを送る）

## [2.57.0] - 2026-08-12

蓄積した `review:completed` で**保留していた 2 つの監視項目を判定して閉じた**版。どちらも実装は変えず、結論と根拠を doc に確定させる。

### Changed
- **v2.41.0 の反証レイヤー縮小（バッチ化 + effort 引き下げ）を「維持」で確定した**（GitHub issue #119。`triage-dynamic-gates.md ## 9`）。ロールバック条件が要求していた 2 指標が n=19 / 計 67 verdict で出そろい、どちらの戻し条件にも該当しなかった:
  - **`uncertain` 0 件（0%）** → effort を `max` に戻す根拠なし。判定を避けているのではなく**判定できている**と読む（プロンプトは根拠を出せない場合に `uncertain` を選ぶよう指示しており、実測 1 件では 9 件すべてに `file:line` 付き根拠が返っていた）
  - **`refuted` 4 件（6%）** → バッチサイズを 5 → 3 に下げる根拠なし
  - **再監視の条件を残した**: 反証プロンプト・ゲート・バッチサイズを変えたときは `uncertain` が 0 のままかを再確認する（この判定は現行の 3 つの組み合わせに対するもの）
  - **`orchestration-guide.md ## 5` の注記は閉じていない**（issue の指示どおり）。「不変条件（高 severity 非削除）を緩めるときは反証 effort を `max` に戻すか同時に判断する」は verdict 分布とは**独立の条件**なので、本判定に巻き込まない
- **`## 7`「体数削減が壁時計に効いた証拠は現時点で存在しない」を実測に置き換えた**（GitHub issue #116）。証拠が貯まり、**体数と `duration_fleet_min` は無相関で effort（= 直列 wave 数）が支配的**と示された。`size_tier` を medium に揃えて層別すると high 平均 32 分（n=4）/ xhigh 平均 61 分（n=6）と **1.9 倍**なのに体数レンジは 6〜10 と 6〜11 でほぼ重なり、`73 分 / 6 体` と `19 分 / 7 体` が併存する。**この記録の用途は「体数を削って時間を稼ごうとする誤った最適化を防ぐ」こと**:
  - 未確定として残した点も併記した（`design-notes/triage-rationale.md`）: ①13 件中 1 件が `duration_fleet_min: -1` で、並行セッション汚染（#99）かマーカー欠落か判別できない（**「体数が多いと測定不能」と読まないこと**）②上表は medium 帯のみで、wave 構成が変わる small / large に外挿できない
  - **本記録をもって帯連動ゲート（medium 以下では meta-reviewer をスキップ）を入れないこと**を明記した。meta-reviewer の収量が payload に無く価値率を出せないため判断材料が足りない（計測を足す議論は GitHub issue #121 に分離済み）

## [2.56.0] - 2026-08-12

### Fixed
- **`## 17` の `main.cache_write` が「参照 doc の読み込み」を測れていなかった**（GitHub issue #118）。doc はこの値で分冊・遅延読み込みの効果を判定するよう案内していたが、**参照 doc の読み込みと agent 出力の取り込みが同じバケツに入る**ため、fleet が大きい review では後者が支配的になりうる。**分冊を進めても値が下がらない / 体数が増えると値が上がる**という交絡した数字で判断してしまう状態だった（実測: agent 13 体で `main.cache_write` 1,501.9k、内訳は分離不能）:
  - **`measure-tokens.sh` に「取り込み内訳」を追加**して交絡を実際に分解できるようにした。main transcript の `tool_result` を **経由ツール別に集計**するので、`Agent` 経由の占有と `Read`（参照 doc）の占有が並んで出る。doc に注記を足すだけでは「どちらが支配的か」を毎回判断できないため、道具側で答えを出す
  - **文字数で出し、トークン換算をしない**。換算係数が内容種別（コード / 散文 / 日本語）で変わるため、係数を掛けた値は「もっともらしい誤差」を持ち込む。**経由別の比率**として読むよう出力とガイドの両方に明記した
  - `--since` を取り込み内訳にも効かせた（usage 表だけ絞られて内訳が全期間のままだと、区間比較で桁が合わない）
  - `## 17` の表で `main.cache_write` の定義を「参照 doc の読み込み **+ agent 出力の取り込み**」に訂正し、分冊の効果を見る確実な方法を 2 つ提示した（**`main.output` を一次指標にする** / **agent を起動しない経路で測る**）
  - **「同じ PR / 同じ diff で比較する」だけでは交絡は消えない**点を明記。体数は effort と規模キャップで変わるため、**effort を変える A/B ではこの交絡が直接効く**（v2.51.0 の `reviewer_effort_profile` A/B がまさにこの用途）
  - 検討して**採らなかった案**: 各サブエージェントの最終メッセージの `output_tokens` を「main への戻り値」として推定する方法。実データで検証したところ最終 usage メッセージが 1 token のサンプルがあり（全 output 4,295 に対して）、**推定が大きく外れる**ため破棄した。壊れた計測を直す変更で別の壊れた計測を入れない

## [2.55.0] - 2026-08-12

### Changed
- **severity 付与の前に base 状態（pre-existing / intended）を確認する手順を置いた**（GitHub issue #114）。反証レイヤーの verdict を全期間集計すると `severity_inflated` が **60%**（40/67）で `refuted` は 6% しかなく、過大評価が主要な失敗モードだった。`prompts/reviewer-common.md` には「退行指摘の invariant 検算」があるが **severity 付与の前段に置かれていない**ため、影響を先に見積もってから base を見る順序になっていた:
  - **追加コストゼロの判定を先に置いた**。issue の提案は指摘ごとに `git show <base>:<file>` / `git blame` を回す形だったが、それでは探索予算を圧迫する。**①指摘対象の行が diff の追加行にあるか**（`$DIFF_FILE` は手元にあるので探索ゼロ）→ 無ければ既存の除外対象ルールに合流、**②PR 説明・コミットメッセージが意図と説明しているか**（`$PR_CTX_FILE` は既読）→ intended として 1 段階降格、の順で判定し、**`git blame` の 1 往復は「行は触っているが不備は PR 前から同じ」と主張する場合だけ**に絞った
  - **pre-existing は「降格」ではなく「除外」になる場合がある**点を明示した。PR が触れていない不備は既存の除外対象ルール（「今回の変更で導入されたものではない既存の問題」）どおり報告しない。降格するのは PR がその行を触っている場合だけ
  - **二重降格を塞いだ**（`scoring-guide.md`「severity 調整ルール」）。reviewer が pre-existing / intended で 1 段下げた指摘に対し、反証レイヤーが同じ軸で `severity-inflated` を返しても追加調整しない。判別は理由欄の記載で行う（退行 invariant 検算の既存ガードと同じ方式）。同じ軸を 2 回引くと過小評価になる
- **反証レイヤーの位置づけを実測に合わせて書き換えた**（`triage-dynamic-gates.md ## 9` / `prompts/adversarial-verify.md` / 両 SKILL）。「偽陽性（false positive）を独立に潰す鏡像」→「独立読み直しで **severity を較正し、偽陽性を摘出する**」。`refuted` が 6% しかない以上、旧記述は期待と実挙動がずれており、反証エージェント側も「潰す」方に引っ張られる。**層の価値を否定するデータではない**（実測 1 件では 9 件中 6 件を降格して報告を 1 件に絞れている）
  - **上流ガードの根拠が n=1 である点を `design-notes/scoring-rationale.md` に明記した**。軸別の内訳（pre-existing 1 / intended 2 / misread 1 / 影響過大 2）は payload に無くレポート本文から手で数えた値で、集計値（n=19）とは信頼度が別。そのため**入れたのは prompt の手順追加という可逆な変更だけ**にし、`severity-inflated` の降格規則そのもの（不可逆側）は触っていない。効果の確認方法（反証の `severity_inflated` 比率が下がるはず / 下がらなければ主因は base 以外）も併記した

## [2.54.0] - 2026-08-12

### Changed
- **reviewer に実効報告閾値を伝え、閾値未満の列挙をやめさせた**（GitHub issue #117）。報告マトリクスと userConfig `review_severity_threshold`（既定 `MAJOR`）は**直列に掛かる 2 段のフィルタ**だが、reviewer は後段を知らされていなかったため、構造的にほぼ報告されない severity に出力予算を使い続けていた。実測（`pre_adjust_counts` を持つ 6 サンプル）では MINOR が調整前 60 件 → 報告 9 件の **85% 破棄**で、うち confidence 95+ が 7 件 — **報告マトリクスは通過したのに閾値で全滅**しており、reviewer の calibration ではなく構造の問題だった:
  - `{{SEVERITY_THRESHOLD}}` を reviewer プロンプトに注入する（`{{PR_NUMBER}}` / `{{MAIN_ROOT}}` と同じプレースホルダ方式）。規約の正本は `prompts/reviewer-common.md`「実効報告閾値」、注入規約は `orchestration-guide.md ## 1.2`
  - 閾値未満と判定した指摘は**本文を書かず `## below-threshold` に件数だけ**返す。**0 件でもブロックを省かない**（「観点が死んだ」と「該当なし」を 0 に潰さない）
  - **採ったのは issue の案 A**（reviewer に抑制させる）。案 B（MINOR を折りたたみ付録として出す）は main 出力が増えて削減目的に逆行するため見送った。ただし A の素朴な適用（MINOR を完全に禁止）は **severity 判定が MAJOR 側へ歪む**ため、**「判定はする・列挙だけしない」**形に限定した:
    - 「閾値未満だから」を理由にした severity の繰り上げを**明示的に禁止**（繰り上げれば報告に載るが、それは発見ではなく較正の破壊）。迷ったら本来の severity で数に入れる
    - `{{SEVERITY_THRESHOLD}}` が `MINOR` のとき、および**未注入のとき**は列挙を抑制しない（未注入を「抑制してよい」と読み替えると silent に指摘が消える）
  - **`pre_adjust_counts` は `## below-threshold` の件数を足して求める** よう規約を更新（`orchestration-measurement.md ## 16` / 両 SKILL のスコアリング手順 6）。足さないと「reviewer が検出しなかった」と「閾値未満なので列挙しなかった」が 0 に潰れ、**本施策の効果測定と再評価の根拠（この issue を起票できた計測そのもの）が同時に失われる**
  - **閾値の対象外**を明示: `## unmet_information` / `## related-observations`（`FYI:` 含む）/ `[surface:high-risk]` フラグ / self-review の B 系統 `## コメント推敲提案`（severity を持たない別枠経路。`review_severity_threshold` が効かないのは従来どおり）

## [2.53.0] - 2026-08-12

### Added
- **agent worktree に依存パッケージが無く、ディスク上の事実が「検証不能」に落ちていた問題を塞いだ**（GitHub issue #113）。`isolation: "worktree"` の子 worktree は gitignore 対象の `node_modules` / `vendor` / `.venv` を持たないため、依存の実装を読めば確定できる事実を agent が `unmet_information` として申告していた。実測では初回 wave で 3 件が「検証不能」になり、**Round 2 で全件解決して MAJOR 1 件がそこで初めて出た** — wave 1 本（約 10 分）を、最初からディスク上にあった事実の回収に費やしていた。Round 2 は effort / userConfig でスキップされうるため既定パスの保険にならない:
  - `triage-signals.sh` に **`## host-deps` セクション**を追加。`main-root`（`--git-common-dir` 由来のメインリポジトリ絶対パス）/ `dep-dir`（メイン側に実在する依存 dir）/ `lockfile-changed`（PR が lockfile を変更しているか）を機械的に出す。**LLM にパス組み立ても lockfile 判定もさせない**
  - `prompts/reviewer-common.md` / `prompts/explorer-common.md` に `{{MAIN_ROOT}}` プレースホルダと「**『依存を読めないので検証不能』と申告する前に必ずここを試す**」の指示を追加（`{{PR_NUMBER}}` / `{{HEAD_SHA}}` と同じ方式）
  - `orchestration-guide.md ## 1.1` を新設し、注入を **`## 1` の PR 番号・HEAD SHA と同格の必須項目**として規定。`review` SKILL の explorer 起動（Step 4）・reviewer 起動（Step 5）の両方に注入指示を置いた（self-review は下記のとおり注入不要）
  - **`{{MAIN_ROOT}}` は「依存を読むための逃げ道」であって、レビュー対象を読む場所ではない**点を prompt / guide の両方に明記した。メイン側はユーザーの作業ツリーで PR と無関係な未コミット変更を含みうるため、そこからレビュー対象コードを読むと偽陽性になる（#56 で checkout 指示を入れた理由と同型の罠を、逆向きに作らないため）
  - **lockfile を変更する PR ではメイン側の依存が PR 後の状態と一致しない**。`lockfile-changed` が出ている場合は根拠にする際に「メイン側の依存で確認（PR 後の状態とは異なる可能性）」と明記し confidence を下げるよう規定した（「読めた」と「PR 後の状態を読めた」を同一視しない）
  - self-review は `isolation: "worktree"` を使わない（依存はそのまま読める）ため**注入不要**。prompt 側にもスキップ可と明記

## [2.52.1] - 2026-08-12

### Fixed
- **`measure-tokens.sh` が worktree 内から main transcript を解決できず、review 経路では引数なし実行が必ず FATAL で落ちていた**（GitHub issue #112）。transcript の slug は**セッションを開始した**ディレクトリ由来だが、探索側は `ROOT=$(pwd)` で cwd 由来の slug しか見ていなかった。review skill は Step 0 で必ず `EnterWorktree` するため、実行時の cwd（worktree 側）の slug 配下にメインループの transcript は存在しない:
  - issue #104 の対応は**サブエージェント側の glob 化のみ**で、main transcript の入口は cwd 由来のまま残っていた。結果として sub は解決できるのに main で先に落ちる状態だった
  - **cwd 側とメインリポジトリ側（`--git-common-dir` 由来）の両方を候補**にし、横断で最も新しい `.jsonl` を採る。実行中のセッションの transcript が最新であることを使う。**どちらかに決め打ちすると片方で必ず欠測する** — dev-workflow の作業用 worktree 内で開始したセッションは逆に cwd 側にあるため
  - `ls -t` には候補ディレクトリ横断で全件を渡す（ディレクトリごとに `head -1` すると候補間の順序が失われる）
  - 導出は `publish-review-event.sh` / `lib/review-paths.sh` と同じ `--git-common-dir` 手法。**`GCD` が空のとき `cd "$GCD/.."` を実行しない**分岐も踏襲した（`/` に降りる）
  - 見つからないときの FATAL と `--list` は**探索したディレクトリを全件表示**する（ユーザーが `--session` に渡すパスを自力で探さずに済む）
  - `orchestration-measurement.md ## 17` に worktree 経路の注記を追加。「引数なし実行」を第一の用途として書いている doc とスクリプトの前提の食い違いを解消した

## [2.52.0] - 2026-08-07

冷や読み skeptic を **high 起点に昇格**した版。`triage-dynamic-gates.md ## 8.5` が自ら定めていた昇格基準を、蓄積した `review:completed` が両方とも満たしたため。

### Changed
- **冷や読み skeptic（Phase 5.8 / 4.8）の effort ゲートを `xhigh / max 起点` → `high 起点` に昇格**（`triage-dynamic-gates.md ## 8.5` + `orchestration-guide.md ## 5` の層別テーブル + 両 SKILL のスキップ条件）。5 リポジトリ横断の `review:completed` **50 件**（`attribution_schema >= 2` は 33 件）を集計した結果:
  - **需要**: surface=true 24 件のうち **15 件（63%）が `skip_reason="effort"` で未起動**。基準の「継続的に発生」を満たす
  - **価値**: `fired=true` 8 件のうち **4 件（50%）が `findings_added > 0`**。基準の「明確に非ゼロ」を満たす
  - **待機のコスト**: 価値率 50% が正しいなら、effort skip した 15 件で**約 7〜8 件の fleet 共通盲点を取り逃していた**計算になる
  - **昇格コストが小さい**: skeptic は v2.41.0 で reviewer wave への相乗りになっており、**直列 wave を増やさない**（壁時計への影響は wave 内最長を更新したときだけ）。増えるのは opus 1 体ぶんのトークンで、しかも surface=true のときだけ
  - **meta-reviewer は xhigh/max 起点のまま据え置いた**。meta は reviewer 全結果に依存するため相乗りできず**直列 wave を 1 本足す**。壁時計が wave 数に支配される以上、skeptic と同じ扱いにはできない
  - 以前 design-notes に記録していた「`fired=true` 4 件すべてが `findings_added=0` だが、価値ゼロと帰属の喪失を区別できない」は、**schema 2 のサンプルで決着した** — 帰属が壊れていただけで実際には半分が盲点を破っていた。**壊れた計測を根拠に撤去しなくて正解だった事例**として design-notes に残した
- **`## 8.5` の「high 昇格の判断基準（計測後）」を「昇格後の監視とロールバック条件」に差し替えた**。昇格判断が n=8 の価値率 50% だったことを踏まえ、**戻す条件を先に決めてある**: `fired=true` かつ `attribution_schema >= 2` が **15 件貯まった時点で価値率が 25% を下回ったら** high をスキップに戻す（n を倍にしても半分を切るなら昇格根拠が崩れたとみなす）。あわせて「実装が効いているか」の確認 jq（昇格後は `skip_reason="effort"` が消えるはず。消えなければ SKILL 側の更新漏れの信号）も置いた

## [2.51.0] - 2026-08-07

### Added
- **reviewer effort profile の A/B スイッチ**（userConfig `reviewer_effort_profile`、既定 `uniform`）。「Opus 5 の素性能なら低密度観点は `medium` でも recall が落ちないのでは」という仮説を計測で検証するための実験フラグ:
  - `differentiated` を指定すると **high 帯に限り**低密度観点（comment-accuracy / pattern-consistency / config / dependency / type-design / ui-quality / cross-cutting / doc-substance / test-quality / api-design）の reviewer を `medium` で起動する。高密度観点（bug-detection / security / spec-compliance / claude-md-compliance / error-handling / migration / performance）・specialist・最小保証 2 体は `high` 維持。**xhigh/max は明示 escalation なので profile を無視**して全 reviewer を `xhigh` のまま。検証層（meta / skeptic / 反証）と explorer は対象外
  - effort が cache（コスト全体の 83%）ではなく output/thinking（~17%）側に効くため**節約は modest** と分かったうえで、recall を落とさず取れる分だけ取る位置づけ。マップの正本は `triage-guide.md` `## 7.1`
  - `review:completed` payload に `reviewer_effort_profile` を追加（A/B の arm を層別する暫定フィールド。存在が v2.51.0 マーカー）。**同一 PR で uniform / differentiated を流し、blocker+critical recall が落ちないことを必要条件に採否を判定する** A/B 手順・判定基準・結論後の撤去条件を `design-notes/pending-optimizations.md` `## 5` に記載
  - 既定 `uniform` は現行挙動と完全一致（下流に影響なし）

## [2.50.2] - 2026-08-07

### Changed
- **`scripts/triage-signals.sh` の issue-ids 抽出が大文字限定である意図をコメントで明示**（GitHub issue #107）。`grep -oE '[A-Z]+-[0-9]+'` は Linear の慣例（大文字 Issue ID）に合わせた意図的な絞り込みで、ignore-case にすると `utf-8` / `sha-1` / `base-64` 等がブランチ名から誤マッチする。小文字 ID の backend を追加するときの見直しポイントも併記した（コードの挙動は不変）。

## [2.50.1] - 2026-08-07

### Fixed
- **反証 `severity-inflated` による MAJOR/MINOR 降格が silent に脱落していた**（GitHub issue #109）。`refuted` で取り下げた MAJOR/MINOR は取り下げ理由を「🔁 反証で取り下げた指摘」付録に記録していたのに対し、`severity-inflated` で 1 段階降格した結果 `review_severity_threshold`（既定 MAJOR）を割って脱落する指摘は**どこにも記録されず**、レビュアーが「なぜ消えたか」を追えなかった。反証由来の脱落 2 経路で透明性が食い違っていた:
  - `scoring-guide.md`「反証レイヤーの verdict 反映」の `severity-inflated` MAJOR/MINOR 行に、降格で報告閾値を割って脱落する場合は `refuted` と同じく 🔁 付録へ記録する規約を追加（verdict 種別・軸名・反証 file:line を含める）
  - 両 SKILL のスコアリング手順 4 と「🔁 反証で取り下げた指摘」セクションの条件を「`refuted` 専用」から「反証で報告閾値を割った MAJOR/MINOR 全般（`refuted` の −40 と `severity-inflated` の降格の両方）」へ拡張。付録の取り下げ理由行に verdict 種別を明示させ、2 経路を区別可能にした
  - 高 severity（BLOCKER/CRITICAL）は従来どおり降格で消さず係争注記付きで本文に残す不変条件は不変（付録にも出さない）。本修正はレポート出力のみの変更で wave / 体数を増やさない

## [2.50.0] - 2026-08-07

### Added
- **`scripts/cleanup-agent-worktrees.sh`**（GitHub issue #105）。agent は `isolation: "worktree"` で起動するため体数ぶんの worktree がレビュー用 worktree の配下に残り、**その状態では締めフローの `ExitWorktree(remove)` が state 検証に失敗して worktree を畳めない**（実測で 13〜23 個が残留、`agent-*` ブランチは 45 本まで蓄積していた）:
  - **原因はプラグイン自身にある**。Agent tool の worktree は「変更が無ければ自動削除」される仕様だが、`prompts/reviewer-common.md` の必須セットアップ（`git fetch origin refs/pull/N/head` + `git checkout --detach FETCH_HEAD`）が作業ツリーを丸ごと入れ替えるため対象外になる。detach をやめれば自動削除に任せられるが、それは issue #98 で「子 agent が base branch を読む」偽陽性を潰すために入れた機構なので戻せない。残留を作っているのがプラグインである以上プラグインが片付ける（判断の詳細と却下した代替案: `design-notes/orchestration-rationale.md`）
  - **削除は 3 条件をすべて満たすものだけ**: ①現在の worktree の配下 ②未コミット変更なし ③自分自身ではない。並行する別レビューや開発用 worktree には触れない
  - **メインリポジトリ上では実行を拒否する**（`--git-dir` と `--git-common-dir` の一致で検出）。そこで「配下の worktree」を対象にするとレビュー用 worktree 自体と開発用 worktree を巻き込むため
  - `agent-*` ブランチは「どの worktree にも checkout されていない」ものだけ削除する（生きた worktree のブランチは保護される）。agent はコミットしないのでブランチが指すのは PR head そのもので、削除で失われるコミットは無い
  - `--dry-run` で対象の列挙のみも可能。**件数は必ず報告する**（silent skip で「片付いたつもり」を作らない）
  - review SKILL の締めフローに 5 として挿入し、以降を 1 つ繰り下げた（ExitWorktree は 6、teardown 案内は 7）

### Changed
- **未実装の最適化案を `design-notes/pending-optimizations.md` に記録**。meta-reviewer と反証の並列化（直列 wave −1）/ main 側のツール呼び出しバッチ化 / `reviewer-common.md` の圧縮 / explorer wave の廃止 の 4 件について、見積もり・トレードオフ・「今は採らない理由」・判断に必要な計測を残した。あわせて v2.49.0 の agent ツール規約を入れる**前**の実測値（23 体・バッチ率 1.00・Read 範囲指定率 16%・`cd` 始まり 61%）を基準値として記録し、次の実 review と比較できるようにした

## [2.49.0] - 2026-08-07

実 PR に review を走らせたフィードバック（GitHub issue #104 / #106）への対応と、そのセッションの
transcript を分解して分かった**サブエージェント側のコスト構造**への打ち手。

### Fixed
- **`measure-tokens.sh` が review skill では常に `sub: 0` になっていた**（GitHub issue #104）。`review` は Step 0 で `EnterWorktree` するため、セッションが **2 つの project slug に割れる** — メインループは元リポジトリ側の slug に、サブエージェントは worktree パス由来の slug に格納される。スクリプトは前者しか走査していなかった。**v2.48.1 の修正は self-review（`EnterWorktree` を使わない）でしか検証しておらず、review 経路が未検証だった**:
  - **session-id は全 slug を通じて一意**なので、`~/.claude/projects/*/<session-id>/subagents/` と slug をまたいで引き当てる形に変更した。`--claude-worktrees-*` という命名規則に依存しないので、`EnterWorktree` の実装が変わっても効く
  - 実機の 42 slug で確認: 同一 session-id がメイン側（`tool-results` のみ）と worktree 側（`subagents/`）に分かれている。修正前は 0 体だった実セッションで 23 体を正しく集計できるようになった
  - 警告文の「CC 側の格納場所が変わった可能性がある」は本経路を想定しておらず誤った切り分けに誘導するため、実在確認のコマンドを示す文言に変えた
- **skill frontmatter の `effort` と実行時 `${CLAUDE_EFFORT}` の二層構造が読み取りにくい**（GitHub issue #106）。frontmatter は skill を開けば真っ先に目に入るが、それが**オーケストレーター専用**で reviewer にも動的ラウンドにも効かないことは orchestration-guide まで辿らないと分からず、「high 運用のつもりが xhigh で meta-reviewer・skeptic・反証拡大が全部走った」という取り違えが起きていた。**規模キャップが先に効くケースでは体数が変わらないぶん気づきにくい**:
  - 両 SKILL の「前提」節に二層構造を明記（self-review には「前提」節が無かったので新設）
  - Step 7 / Step 6 レポートの「実効上限」行に「実行時 effort が reviewer と動的ラウンドを支配する」注記を追加

### Changed
- **agent 側にツール使用の規約を追加**（`prompts/reviewer-common.md` / `prompts/explorer-common.md`）。issue #104 のセッション（23 体）の transcript を分解したところ、**サブエージェント側コストの 45% が `cache_read`**（= 往復回数 × その時点のコンテキスト量）で、往復が減ればトークンと壁時計の両方に効くことが分かった。実測に基づく 4 項目:
  - **独立したツール呼び出しは 1 メッセージにまとめる**。実測では **558 回のツール呼び出しが 100% 単発**（1 メッセージ 1 件）で、往復ごとに文脈全体が読み直されていた。オーケストレーター側には「同一メッセージ内で一括発行」を課していたのに、agent 側には何も書いていなかった
  - **`Read` は範囲を指定する**。実測では **84% が範囲指定なしの全文 Read**。500 行超は `Grep` で当たりを付けて `offset` / `limit` で読む
  - **探索は `Grep` / `Glob` ツールを優先し `Bash` の `grep` / `find` を使わない**
  - **`Bash` は絶対パスを使い先頭に `cd` を付けない**。実測では **Bash 297 回のうち 181 回（61%）が `cd` 始まり**で、複合コマンド中の `cd` はパーミッション確認を誘発しうる
- **探索予算に「読む量」の上限を追加**（同）。従来は「diff 外の追加 Read は 10 ファイルまで」とファイル数しか縛っておらず、大きいファイルを 10 個読めば数十万トークンになる。実測では **1 体あたり 334k tokens を新規に読み込んでいた**

## [2.48.2] - 2026-08-07

### Fixed
- **PR ブランチ名がシェル行に補間される経路を塞いだ**（`scripts/detect-dev-worktree.sh` + review SKILL 締めフロー 6）。ブランチ名は PR 作者が完全に制御する外部入力で、git の ref 名規則は `$` / バッククォート / `;` / `|` を禁じていない（`feat/$(...)` は有効な ref 名）。SKILL 本文が `detect-dev-worktree.sh "<PR ブランチ名>"` と書いて LLM に実値を埋めさせる形だったため、その文字列がレビュアーのシェルで評価されうる状態だった。**この構造は v2.46.0 より前から存在し（self-review の反証レイヤーが pre-existing と判定）本改修が導入したものではない**が、スクリプト化で公開契約として再固定するタイミングなので塞いだ:
  - スクリプトを `--pr <N>` 受けに変更し、ブランチ名の取得を内部の `gh pr view` に閉じた。**LLM が触るのは数値だけ**になる（`--pr` は数値のみ受理）
  - `--branch <name>` も残すが、SKILL からは使わない。比較は `awk -v` + 文字列等価でシェル再評価を経ない
  - 検証: `--pr 'x$(touch /tmp/PWNED)'` は exit 2 で弾かれ、`--branch 'feat/$(touch ...)'` でもファイルは作られないことを確認
- **担当ファイル名のクォート規約を agent 側に明記**（`prompts/reviewer-common.md` / `prompts/explorer-common.md`）。`diff-slice.sh` に渡すパスはレビュー対象由来＝信頼できない入力なので、シングルクォートで囲むよう指示した（ダブルクォートだと `$(...)` が評価される）
- **`detect-dev-worktree.sh` のマーカー判定に frontend を追加**。`envs/.backend.env.worktree` のみを見ており、frontend だけの worktree で検出漏れになっていた（`dev-workflow` の cleanup-checklist は両方を条件にしている）

### Added
- **削減効果の実トークン実測を `design-notes/orchestration-rationale.md` に記録**。同一指示の subagent 2 体に旧セット / 新セットを Read させ、transcript の `usage` から比較した（fleet を回さず、変えた変数だけを分離できる）。**doc がコンテキストに積む実トークンは 135,433 → 75,342（−44.4%）**、Read 呼び出しは 9 → 5 回。あわせて **`bytes/3` の概算が絶対値を約 25% 過小評価する**ことが判明したので、実測係数 ≒ 0.44 tokens/byte を記録した（従来 CHANGELOG に書いてきた「103.5k → 54.9k」は削減率としては妥当だが絶対値は低め）

## [2.48.1] - 2026-08-07

v2.46.0〜v2.48.0 の再編を `/self-review`（explorer 2 + reviewer 6 + specialist 2 + 反証 1）にかけて見つかった**自分で入れた退行**を潰した版。反証レイヤーが BLOCKER 2 件を pre-existing / 環境依存として却下したので、確定した分だけを直している。

### Fixed
- **publish の payload が複数行で `events.jsonl` の JSON Lines を壊していた**（`scripts/publish-review-event.sh`）。両 SKILL のテンプレートは整形済みの複数行 JSON で、`event_bus_publish` は `printf '...%s\n'` で 1 行 1 イベントとして追記するため、**1 イベントが 4〜6 物理行に割れ、どの行も単独ではパース不能**になっていた。`json.load` は改行を空白として受理するので、直前に足した妥当性検証がこの破壊だけをすり抜けていた（再現確認: 4 行 / 4 行ともパース失敗）。subscriber は `issue-workflow:issue-maintain`:
  - sed によるテキスト合成（`duration_*` 除去 → `{` 直後へ注入 → カンマ正規化）を**廃止し、python3 で parse → update → 再シリアライズ**に置き換えた。`separators=(",",":")` で改行が構造的に混入しない
  - これで同時に消えた 2 つの欠陥: ①除去 sed が値を整数リテラル前提で見ており、`"duration_min": 42`（コロン後に空白）や `null` が漏れると重複キーの**後勝ちで注入値が負ける** ②カンマ正規化 sed が JSON の**文字列値の中身まで書き換える**（`"x,,y"` → `"x,y"`）
  - `python3` を**必須依存に格上げ**（`command -v` での条件付きスキップをやめた）。「壊れた 1 行が集計を壊す」ための検証が、python3 不在で黙って無効化されていた
- **`size_tier` の帯判定が triage-guide `## 6.2` の定義と逆だった**（`scripts/triage-signals.sh`）。`else if (cf<=10 || cl<=500) medium` は「ファイル > 10 **または** 行数 > 500 なら large」を満たさず、**`15 files/50 lines` や `12 files/100 lines` が medium に落ちて規模キャップで fleet が無言で半減**していた（ガイドが large の worked example に挙げる `2 files/600 lines` も medium）。large → medium → small の順判定に修正。あわせて `CLASSIFIED` が空のときは `size_tier=unknown` + `numstat=failed` を出す（取得失敗を「変更 0 件」と同じ small に潰さない）
- **`diff-slice.sh` が空出力 + exit 0 でレビュー対象を無言で落としていた**。パス抽出が `diff --git` の `$4` だったため、**スペース入りパスと rename（`{old => new}`）で必ず取りこぼす**うえ、0 件マッチを成功として返すので reviewer は「担当ファイルに変更なし」と解釈していた（`reviewer-common.md` の「切り出しに失敗したら明記する」ガードが空出力を失敗と判別できない）:
  - パス抽出を `+++ b/<path>` 行（行末までが 1 パス）ベースに変更し、`/dev/null` 側は `--- a/<path>` で補う
  - **マッチ 0 件は `exit 3` + stderr の WARN** にした。スペース入り・rename・0 件の 3 ケースで再現確認済み
- **`measure-tokens.sh` がサブエージェントを 1 つも数えていなかった**。`isSidechain` は top-level transcript では常に `false` で、サブエージェントは `<slug>/<session-id>/subagents/agent-*.jsonl` という別階層にある。**`sub` 行が常に 0 になるため、プロンプト複製の削減で main → sub へ移動しただけのコストまで「削減」に見える**（削減幅の系統的な過大評価）:
  - 集計対象を `subagents/*.jsonl` に拡張し、main / sub の判定を**ファイルの所在**に変更（実測でこのセッションの sub = 11 体 / output 516k / cache_write 4,682k を計上できるようになった）
  - slug 導出を `sed 's#/#-#g'` → `s#[^a-zA-Z0-9]#-#g` に修正（`.claude/worktrees/` 配下＝ **review が実際に走る場所**で必ず不一致になっていた）
  - sub が 0 件のときに自己診断メッセージを出す（前提が壊れたときに黙って 0 を返さない）
- **diff 取得に失敗すると前回実行の古い diff を再利用していた**（`scripts/triage-signals.sh`）。「成功時のみ `mv`」は空ファイル対策であって stale 対策ではなく、`$OUT` に前回の中身が残っていると `[ ! -s ]` を通過して `exit 0` していた。取得前に `rm -f "$OUT"` し、`gh pr diff` / `git diff` の終了ステータスを直接ゲートにした
- **`base..HEAD` の失敗が握り潰されていた**（同上）。`{ A; B; C; } > out && mv` はブレースグループの終了ステータスが**最後のコマンド**のものになるため、base ref が解決できず 1 本目が fatal でも未コミット分だけで成功扱いになり、**コミット済みの変更が丸ごと欠落したまま完走**していた。`git rev-parse --verify` で先に解決を確認し、3 系統を個別に検査する
- **`prompts/session-context.md` の規約が誰にも届かなくなっていた**。中身がオーケストレーター向けの「プロンプト末尾に本文を展開せよ」テンプレートのままで、パス渡しに切り替えた後は orchestrator も agent も読まない孤立 doc になり、**「意図的な設計判断は confidence −30」が消えていた**。reviewer 向けの指示に書き換え、両 SKILL の「必ず Read させる」リストに条件付きで追加した
- **`${CLAUDE_PLUGIN_ROOT}` が子 agent の環境に存在しない**ため、プロンプトテンプレート内の `${CLAUDE_PLUGIN_ROOT}/scripts/diff-slice.sh` が解決できず、diff の切り出しが失敗して**全文 Read にフォールバック**していた（対策 2 の効果が消える）。テンプレートを `{{PLUGIN_ROOT}}` プレースホルダに変え、両 SKILL の「可変部」に実パスの明記を必須項目として追加
- **`angles.md` が high 既定では誰にも渡らなかった**。Read 条件が「冗長ペア時」で、冗長ペアの実起動は xhigh/max 専用のため、「ペアを削った代償を angle 内挿で補う」という縮小の前提が空振りしていた。条件を「ペア条件が成立したとき（high 以下の内挿を含む）」に変更
- **分割による参照の張り替え漏れ 21 箇所**。`reviewer-prompts.md ## 6 / ## 8 / ## 2` など旧構造を指す参照が残っていた。**v2.47.0 の「全参照を張り替えた」は誤り**で、検証スクリプトが書き換えスクリプトと**同じ正規表現の盲点**（`` `file.md ## N` `` のようにバックティックが filename の前に来る形）を持っていたため 0 件と報告していた
- **`xargs -n1 dirname` が `it's.ts` のようなパスで `unterminated quote` を起こし、`## agents-md` セクションが途中で落ちていた**（`triage-signals.sh`）。while ループに置換
- **`wc -l < "$f"` を `-f` チェックより前に実行していた**（同上）。レビュー対象が `evil.js -> /dev/zero` のような symlink を含むとハングする。順序を入れ替えた
- **`review-timing.sh` が未知引数を黙殺していた**。`--PR` のような綴り違いで `start` と `mark` が別ファイルを掴み、計測が全欠測になる経路があった。`exit 2` に変更し、`--pr` の値も数値のみ受理する
- **`python3` が未宣言の必須依存だった**（`_requirements` / `check-deps.sh`）。jq で直したのと同じ穴を同じ改修で作っていた
- **`fetch-pr-context.sh --save` の PR 番号が位置依存**で、`--save 123` の順で呼ぶと保存先が `-pr--save` になり削除側と食い違っていた。`--save` 除去後の第 1 引数から取るよう修正。あわせて `bash "$0"` の自己再実行を `${BASH_SOURCE[0]}` 基準に変え、空配列展開を bash 3.2 でも落ちない形にした

### Changed
- **一時ファイルのパス導出を `scripts/lib/review-paths.sh` に集約**。同じ式が 4 スクリプト + ガイドのスニペットに散っており、`fetch-pr-context.sh` だけ空値ハンドリングが違う（`-pr${1:-0}` vs `${PR:+-pr$PR}`）という乖離が既に発生していた。あわせて**一時ファイルを `$TMPDIR/claude-code-review-<uid>/`（0700 / umask 077）に閉じ込めた** — `$TMPDIR` 直下に 0644 の固定名で置くと、`TMPDIR` 未設定の環境（Linux / CI の多く）で world-writable な `/tmp` に落ち、symlink 先置きによる上書きと未コミットコードの読み取りが成立する
- **`## files` セクションに 80 件の上限**（`triage-signals.sh`）。ファイル数に比例して伸びる唯一のセクションで、800 ファイルの PR ではここだけで約 19k tokens に達し「ダイジェストを compact に保つ」目的を打ち消していた。超過分は件数のみ表示し、全件は `diff-slice.sh --list` で取る
- **`## hunks` から funcname コンテキストを落とした**（同上）。`@@ -a,b +c,d @@ <直前の行の実内容>` の形式なので、`API_KEY=...` のような代入行が stdout に載りうる（再現確認済み）。範囲情報だけを出す
- `prompts/focus/*.md` 15 ファイルの冒頭から移行残骸（「現行 #N から移行。」）を削除。分割で「reviewer が最初に読む行」に昇格したが、`#N` を解決できる doc は現存しない

## [2.48.0] - 2026-08-06

SKILL 本文の bash をスクリプトへ切り出し（**LLM に手続きを書かせるのをやめる**）、これまで一度も測っていなかった**トークン消費を実測できる**ようにした版。

### Added
- **`scripts/measure-tokens.sh`**: セッションの transcript からトークン消費を集計する。`review:completed` payload は所要時間しか持たず、トークンは skill 実行中に自己観測できないため、**事後に transcript から取る**のが唯一の手段。Claude Code の transcript（`~/.claude/projects/<slug>/*.jsonl`）は各アシスタントメッセージに `usage` を持ち、`isSidechain` でメインループとサブエージェントを分離できる:
  - `main.output`（オーケストレーターが**書いた**量。プロンプト複製の効果はここ・単価最大）/ `main.cache_write`（**新規に読んだ**量。参照 doc 分冊の効果はここ）/ `sub.*`（サブエージェント側）を分けて出す
  - `cache_read` は再利用ぶんで単価が低いため**前後比較の指標には使わない**旨を出力に明記
  - `--list` / `--since` でセッションと時間窓を選べる（1 セッションで複数レビューを回した場合の切り出し用）
  - 仕様は orchestration-measurement.md `## 17`。**v2.46.0 / v2.47.0 の削減効果はバイト数からの概算のままで、実測はこれから**
- **`scripts/review-timing.sh`**: 区間マーカー（`start` / `mark t1|t1b|t2` / `durations` / `cleanup`）。`TS_FILE` のパス導出（worktree ルート + PR 番号での並行セッション分離）を 1 箇所に閉じた
- **`scripts/publish-review-event.sh`**: `review:completed` の publish。書込先のメインリポジトリ固定・所要時間の算出と注入・一時ファイルの掃除をまとめて担当する
- **`scripts/detect-dev-worktree.sh`**: PR ブランチを保持する開発用 worktree の検出（パス除外 + worktree-setup マーカーの 2 条件）
- **`fetch-pr-context.sh --save`**: 出力をファイルへ原子的に保存してパスを stdout に出すモード

### Changed
- **SKILL 本文の bash をスクリプト呼び出しに置換**（両 SKILL）。残る bash はほぼ 1 行呼び出しだけになった。**トークン削減は SKILL.md で約 1.3k と見込みより小さかった**（本文の大半は bash ではなく手順の散文だったため）が、副次的な効果の方が大きい:
  - **LLM が毎回 30 行の bash を書き下ろす**必要がなくなった（転記ミスの余地が消える）
  - **所要時間の算出を LLM にさせない**。`duration_*` は payload で渡さず、スクリプトが計測ファイルから注入する
  - **publish 前に payload の JSON 妥当性を検証**するようになった。不正なら publish せず `FATAL:` で落ちる（**壊れた 1 行は events.jsonl 全体の集計を壊す**ため、これは実質的なバグ修正）
- orchestration-measurement.md `## 13` / `## 13.1` / `## 14` の bash を**仕様の記述に置き換え**、実装はスクリプトが正本であることを明記した（二重管理の解消）

### Fixed
- **`jq` が未宣言の必須依存だった**。`fetch-pr-context.sh` は `require_cmd jq` で必須としているのに `_requirements` にも `check-deps.sh` にも無く、**未導入環境では review Step 1 が理由不明で落ちる**状態だった。両方に追加した（SSoT 検証で対応が担保される）
- **品質検証器が publisher を見失う穴を塞いだ**（`.claude-plugin/scripts/validate_plugin_quality.py`）。`EVENT_PUBLISHER_GLOBS` が `*/skills/**` `*/commands/*` `*/hooks/scripts/*` だけを見ていたため、**publish 処理をプラグイン同梱スクリプトへ切り出すと publisher が検出できなくなり**「表に載っているが publish されていない」の偽陽性が 3 件出た（本改修で実際に踏んだ）。`*/scripts/*.sh` を走査対象に追加した

## [2.47.0] - 2026-08-06

v2.46.0 の続き。残っていたオーケストレーター側の読み込みコストを、**規範と根拠の分離**（実行時に読むのは「何をせよ」だけ）と**遅延読み込み**（条件付きフェーズのガイドはそのフェーズが走ると決まってから読む）で削った版。仕様・閾値・判定ロジックは変えていない。

### Changed
- **ガイドを利用タイミング別に分冊**（`orchestration-guide.md` 554 行 → 170 行 / `triage-guide.md` 566 行 → 348 行）。従来はどちらも実行手順の冒頭で全文を読んでいたが、内容の大半は条件付きフェーズ用で、既定 effort ではスキップされるフェーズの手順まで毎回読み込んでいた:
  - `orchestration-dynamic-rounds.md`（`## 6` Round 2 / `## 7` meta-reviewer / `## 9` skeptic / `## 10` 反証）— いずれかを**実行すると決まってから** Read
  - `orchestration-measurement.md`（`## 13` publish 先固定 / `## 13.1` `TS_FILE` パス / `## 14` 区間計測 / `## 16` payload 契約）— **publish の直前**に Read
  - `orchestration-optional-flows.md`（`## 2` Issue 必読 / `## 11` Vault / `## 12` 訂正の伝播前ガード / `## 15` embed JSON）— 各フローの**適用条件を満たしたとき**だけ
  - `triage-dynamic-gates.md`（`## 8` 動的ラウンド / `## 8.5` skeptic / `## 9` 反証の起動ゲート）— **起動可否を判断する段**で Read。Phase 0 の構成決定には不要（surface 判定は `triage-signals.sh` の `## surface` が機械適用済み）
  - **節番号は分割前のものを維持**（外部からの参照を切らないため）。他ファイルの節を指すときはファイル名を前置する規約にし、全参照を張り替えた
  - 各分冊と両ガイド冒頭に「いつ Read するか」の表を置き、両 SKILL.md の実行手順冒頭にも同じ表を追加した（**Read 指示を書き換えないと分割の効果が出ない**ため）
- **規範と根拠を分離し、根拠を `references/design-notes/` へ退避**。実測値・失敗の履歴・却下した代替案・判断待ちの観測ログは、**Opus 5 が規範に従うためには不要**（規則があれば従える）だが**将来の編集者が規範を壊さないためには必要**。読者が違うのでファイルと読み込みタイミングを分けた:
  - `orchestration-rationale.md`: 並列発行の 3.5 倍実測（#95）/ ブランチ名 checkout が構造的に必ず失敗する経緯（#98 / #69）/ HEAD 検証行を必須にした理由 / ファイル経由渡しの実測（#100 A）/ reviewer effort を `xhigh`→`high` に下げた根拠と層別の切り分け / 観点カバレッジ検算の前倒し（v2.39.0）
  - `triage-rationale.md`: 規模キャップの実測（17 体 / 130 分・#96）/ wave 可視化の理由（#100 B）/ 縮小のロールバック条件と監視 jq / 「体数を壁時計のレバーとして扱わない」の全文 / **未解決の観測（review 経路の MAJOR がゼロに張り付いている）**
  - `scoring-rationale.md`: 2 軸が必要な理由 / `severity-inflated` の穴（v2.41.0 で塞いだ）/ パネル運用の将来拡張
  - `pr-context-format.md`: `fetch-pr-context.sh` の出力フォーマット（オーケストレーターは知る必要がない）
  - **根拠を消したのではなく移した。** ガイド本体には「→ 根拠: `design-notes/...`」のリンクを残し、**将来の編集を縛る制約だけは本体に残した**（例: 反証 effort の引き下げが scoring-guide の不変条件に依存している点 / 「時間が長いから体数を減らす」をロールバック判断に混ぜない点 / `pre_adjust_counts` が貯まるまで scoring 規約を変えない点）
  - `design-notes/README.md` に読者と読むタイミングを明記し、**規範を変更する PR では対応する design-note も同時更新する**ことを規約化した

### 効果

オーケストレーターが常時読み込む参照ドキュメントは **103.5k → 55.6k tokens**（v2.46.0 のプロンプト分割ぶんを含む）。条件付きの分冊（動的ラウンド 4.2k / 起動ゲート 7.8k / 任意フロー 3.4k）はスキップされれば読まない。

**残る最大項は SKILL.md 本体（18.7k / 536 行）** で、常時読み込みの中で最大になった。bash ブロックのスクリプト化が次の打ち手（`skill-size` warning も 500 行超で出ている）。

## [2.46.0] - 2026-08-06

トークン消費の残る 2 大要因（**プロンプトテンプレートの体数ぶん複製**と **diff の (1+N) 重複**）を、v2.43.0 で PR コンテキストにだけ適用していた「ファイル経由渡し」（issue #100 A）の横展開で塞いだ版。メインコンテキストは **diff 全文もプロンプト本文も一度も載せない**。

### Changed
- **プロンプトテンプレートをパス渡しに変更**（`references/prompts/` 新設 + 両 SKILL の explorer / reviewer 起動手順）。オーケストレーターがテンプレート本文をプロンプトへ転記していたため、**同一テキストを起動体数ぶん出力していた**。共通指示だけで約 7.3k tokens あり、6 体構成では約 44k tokens の出力複製になっていた（出力トークンは単価が最も高い）:
  - `reviewer-prompts.md`（1,142 行）と `explorer-prompts.md`（240 行）を **1 観点 1 ファイル**に分割し `references/prompts/` へ移設。`reviewer-common.md` / `focus/<focus>.md` / `specialist/<key>.md` / `explorer-common.md` / `explorer/<focus>.md` / `meta-reviewer.md` / `adversarial-verify.md` / `recall-skeptic.md` / `angles.md` / `bundle-rules.md` / `session-context.md` / `pr-context-rules.md`
  - 旧 2 ファイルは**索引**として残す（`## 1`〜`## 8` の旧節番号 → 新パスの対応表 + プロンプトの組み立て方）。他プラグインからの参照（`guardrail-protect` §5 等）を切らないため
  - **オーケストレーターはテンプレートを Read しない**。agent プロンプトは「Read させるパスの列挙 + 可変部（PR 番号 / 期待 HEAD SHA / diff パス / 担当ファイル / 各種パス / explorer 結果）」だけで構成する。1 体あたり約 9k tokens → 約 0.4k tokens
  - agent が Read を怠った場合は既存の出力形式検証（orchestration-guide `## 5`）が `### レビュー結果` 見出し・`[confidence:]` タグ・`HEAD 検証:` 行の欠落として検出し 1 回だけ auto-retry する（新しい検知機構を足していない）
  - **分割は機械的に行い本文は改変していない**（85,559 → 84,754 bytes。差分は節区切りの `---` と索引へ移した intro のみ）。内部の節番号相互参照（`## 3` の Focus テンプレート等）だけをファイルパス参照に書き換えた
- **diff をパス渡しに変更**（両 SKILL + orchestration-guide `## 3.5` / `## 5`）。従来は main が `gh pr diff` を 1 回読み、さらに各 reviewer プロンプトへ**転記**していた（`diff サイズ × (1 + N)`）:
  - `triage-signals.sh` が diff を `$DIFF_FILE` に保存する。**リダイレクトで書くので main は中身を見ない**
  - agent には `$DIFF_FILE` のパスと担当ファイル名を渡し、`diff-slice.sh` で自分の担当ハンクだけを切り出させる（実測: 199KB の diff → 1 ファイル 4.5KB）
  - 担当を絞れない観点（cross-cutting / pattern-consistency / spec-compliance 等）には `--list` で全ファイル名を渡す
  - `## 3.5` に**判断基準「複製係数」**を明記した（係数 1 に近いものはインラインが安い / 体数ぶん立つものはパス渡し）。explorer 結果は従来どおりインライン
- **Phase 0 の入力を signal digest に変更**（両 SKILL Step 2 / Step 1 + triage-guide `## 2`）。生 diff ではなく決定的なシグナル表で構成判断する:
  - `## meta`（diff パス）/ `## size`（core 規模・`size_tier`・モード判定用の比率）/ `## files`（class × 増減）/ `## hunks`（core の `@@` 関数コンテキスト）/ `## focus-signals`（観点判定表のヒット数と根拠ファイル）/ `## red-flags` / `## surface` / `## explorer-signals` / `## agents-md` / `## issue-ids`
  - **スクリプトは policy を持たない**。モード決定・観点採否・体数は従来どおり triage-guide が決める（スクリプトが出すのは事実のみ）。語彙は triage-guide `## 3` / `## 8.5` に一致させる
  - 従来 SKILL 本文に散っていた bash（core 規模カウント / AGENTS.md 階層探索 / Issue ID 抽出）を本スクリプトに集約した。`## agents-md` は orchestration-guide `## 4` の探索結果を兼ねる

### Added
- **`scripts/triage-signals.sh`**: diff の保存とシグナルダイジェスト出力。`--pr <N>`（review） / `--base <ref>`（self-review: base..HEAD + staged + unstaged） / `--staged`（staged のみ）
- **`scripts/diff-slice.sh`**: 保存済み diff から指定パスぶんのハンクを切り出す。`--list` で含まれるファイル一覧

### Fixed
- **self-review の diff 収集から staged 分が落ちる経路を塞いだ**。ダイジェスト化にあたり 3 系統（`base..HEAD` / `--cached` / unstaged）を集約する実装にし、**同一パスが複数系統に現れたときはパス単位で合算**する（集約しないとファイル数が重複計上され `size_tier` が実態より大きく出る）。従来 SKILL の awk も `f[$3]=1` でファイル数だけは dedup していたが、スクリプト側で行数も含めて一貫させた

## [2.45.0] - 2026-08-06

self-review に**コメント推敲**を組み込んだ版。毎回手で頼んでいた作業をスキル側に載せる。

### Added
- **コメント推敲（B 系統）を self-review に追加**（reviewer-prompts.md `### コメント推敲（B 系統）` + self-review SKILL.md Step 4 / Step 5 手順 1・7 / Step 6 / Step 6.4 + triage-guide 観点判定表）。diff で追加・変更されたコメントを **①読み手にとって必要な情報のみか ②冗長表現が排除されているか** の 2 観点で推敲し、`before` → `after` の最小差分でレポートの「✏️ コメント推敲」セクションに出す:
  - **severity マトリクスを通さない別経路にした**。`comment-accuracy` はチェック項目に「冗長コメント」「what ではなく why」を持つが、推敲提案は**構造上 2 段のフィルタを通過できない**: ①報告マトリクスは MINOR を confidence 95+ でしか通さない ②scoring-guide の好みクランプが「CLAUDE.md / style guide / 計測データ / file:line の具体的不具合」の 4 つのいずれの根拠も持たない指摘を confidence 40 に落とす（文体規約を持たないプロジェクトの推敲提案がこれに該当）。**どちらもバグ指摘の precision を守るための正しい機構**なので、推敲側をパイプラインから外す。severity / confidence を付けず、手順 1〜6 と反証レイヤーをすべてバイパスする
    - **根拠は構造であって計測ではない**: payload は focus 別の属性を持たないため「報告ゼロだった」を実測で示すことはできない（v2.44.0 の 43 件集計でも focus 別の内訳は取り出せない）。doc 側にも実測断定を書かない旨を明記した
  - **体数は増やさない**。既存の `comment-accuracy` reviewer に相乗りさせる（起動条件も共用）。バンドルで束ねられた場合も出力契約は削らず、`comment_polish.fired` は `true` を記録する（専任 reviewer の有無で切ると high 既定で常に false になる）
  - **過剰修正の抑制**: 対象は diff で追加・変更されたコメントのみ / 意味が変わらない同義変換は出さない（短くなる・曖昧さが減る、のどちらかが無い提案は却下）/ 非自明な why・TODO の背景・regex や境界条件の意図・外部制約への言及・ハマりどころの警告は残す（迷ったら残す側に倒す）
    - **件数上限は reviewer にかけない**（発見段階の重要度による自己間引きは CLAUDE.md「Opus 5 世代で逆効果になる足場」③に該当する）。掲載上限 10 件はオーケストレーター側（Step 6）で切り、`suggested` には切る前の総数を入れる
  - **二重掲載の除去は「報告マトリクスを通過して残った指摘」とだけ突合する**。「A 系統が指摘として挙げた」を条件にすると、A で MINOR 95+ に阻まれ B でも dedup される二重落ちが起き、B 系統を作った理由そのものを打ち消す
  - **review 側には入れない**。他人の PR に文面の推敲を投稿するのは越権になりやすく、review の返答ドラフトは PR コメントとして投稿される前提のため。B ブロックは Focus テンプレートと同格の見出しに置きつつ「Focus テンプレートではない」と明示し、**両 skill の Step 4 に連結可否を 1 行ずつ書いて**混入と不発の両方を塞いだ（散文 1 行のガードだけでは、両 skill の起動指示が同一文言のため review 側に混入する経路が残る）
  - **embed mode の findings JSON には含めない**（severity を持たず、auto-fix の対象にしない。採否は人間が決める）
- **`comment_polish` を `review:completed` payload に追加**（self-review のみ。`{fired, suggested}`）。「起動したが提案 0 件」（打ち手＝観点の効き・プロンプトの具体性）と「そもそも起動していない」（打ち手＝ triage の起動条件・Step 4 の連結漏れ）は対処が正反対なので 2 フィールド持つ。本機能は *チェック項目に書いてあるのに報告まで到達しない* という失敗の再発防止が目的であり、**出力ゼロが観測できないと同じ穴に落ちる**:
  - `fired` は**観点として起動されたか**で判定する（単独／バンドル相乗りを問わない）。`suggested` は reviewer が挙げた**総件数**（掲載上限・dedup の前）で、レポート掲載数とは一致しない。reviewer が `## コメント推敲提案` ブロックごと落とした場合は `-1`（測定不能）とし `missing_coverage` に記録する — 「該当なし」と「ブロック欠落」を 0 に潰さないため
  - 版マーカー: `comment_polish` の存在が v2.45.0 以降（self-review のみ）

## [2.44.0] - 2026-08-06

蓄積済み 43 件（`review` 12 / `self-review` 31）を実際に集計して、**計測が答えられない問い**と**規約と実データの乖離**を 3 つ見つけて塞いだ版。仕様（scoring / 報告マトリクス）には手を入れていない — 切り分けデータが無い段階で precision に関わる不可逆な変更をしないため。

### Added
- **`pre_adjust_counts` を `review:completed` payload に追加**（orchestration-guide `## 16` + 両 SKILL のスコアリング手順 1）。スコアリング手順 1 完了時点（統合・dedup 後、verdict 反映・加減算・降格・フィルタの**前**）の severity 別件数。既存の `*_count` は報告マトリクス通過**後**の値しか持たないため、**「reviewer が検出しなかった」と「検出したが調整で消えた」を事後に区別できなかった**:
  - 動機は下記の観測（triage-guide `## 7` の「未解決の観測」に記録）。**review 経路 12 件すべてで `major_count`=0** の一方 self-review は 31 件で MAJOR 78 件。MAJOR と MINOR は報告マトリクス上どちらも confidence 95+ の同一閾値なのに review では MINOR だけ 27 件通っており、しかも review は `recall_skeptic.surface` が 10/10 で true（= surface-aware 閾値で MAJOR が 85+ に**緩和されている**状態）でゼロ。両 SKILL の scoring 規約は同一であることを確認済みで、仕様差では説明がつかない
  - **一段目（検出由来 / 調整由来）だけを切るフィールド**。降格（`severity-inflated` / `[scope:out]`）と confidence 落ちは同じ差分に合流するので内訳は分離できない。二段目が必要と分かってから内訳フィールドを足す（LLM が手で組む JSON なのでフィールド数自体がコスト）
  - 版マーカー: `pre_adjust_counts` の存在が v2.44.0 以降

### Fixed
- **`missing_coverage` の語彙を固定**（orchestration-guide `## 16` + 両 SKILL のレポート出力）。要素を **識別子のみ**（`<focus 名>` / `<phase 名>` / `<phase 名>:<focus 名>`）に限定し、理由・件数・finding id・自由文の混入を禁止した。理由はレポート本文の「⚠️ 欠損観点」セクションに書く。実データでは同一概念が `adversarial-verify:finding-A` / `adversarial-verify-finding3` / `adversarial-verify: F2 未反証` / `adversarial-verify: 対象が実証済み` の **4 通りに分裂**しており、`group_by` 集計が成立していなかった（欠損観点の偏りを見るのが本フィールドの唯一の用途なので、綴りが割れると計測目的そのものが消える）
- **`result_grid.error` = `len(missing_coverage)` の一致要件を撤回**（orchestration-guide `## 16`）。`missing_coverage` は agent 失敗だけでなく「観点未起動（reviewer 上限超過・条件不成立）」「フェーズスキップ」も含むため、正しい関係は `error ≤ len(missing_coverage)` の包含。**実データ 43 件中 11 件で不一致**（うち 10 件は `error=0` で `missing_coverage` が非空）。一致を仮定した検算をしない旨を明記した

## [2.43.0] - 2026-08-04

`review` 経路で 2 つの構造的な壊れ（子 agent が base branch を読む / 計測が並行セッションに汚染される）を塞ぎ、壁時計の残る主因である「メインコンテキストのプロンプト複製」と「直列 wave 数」に手を入れた版。

### Fixed
- **子 worktree の `gh pr checkout` が構造的に必ず失敗し、agent が base branch のファイルを読んでいた**（GitHub issue #98。explorer-prompts / reviewer-prompts の共通指示 + orchestration-guide `## 1`）。review skill は Step 0 で `EnterWorktree`、Step 1 で `gh pr checkout` するため**親 review worktree が PR ブランチを保持している**。子 worktree は親 branch を継承せず origin/default から派生するので `HEAD != {{HEAD_REF}}` が常に成立し、else 分岐の `gh pr checkout` が git の二重チェックアウト禁止で失敗する。テンプレートは失敗時に続行するため、**テンプレート自身が「深刻な偽陽性の原因」と警告している状態のままレビューが走っていた**。issue #69 の `{{HEAD_REF}}` ガードは「親が checkout 済みなら子でスキップ」の意図だったが、子の HEAD が PR ブランチになることはないため review 経路では一度も発火しない:
  - ブランチ名での checkout を廃止し、`git fetch origin refs/pull/<N>/head` + `git checkout --detach FETCH_HEAD` に変更（detach なら親と競合しない）
  - 検証を **期待 HEAD SHA（`{{HEAD_SHA}}`）との突合**に変更。`{{HEAD_REF}}` はブランチ名なので detach 後の検証には使えず、プロンプト冒頭の文脈情報としてのみ残す。オーケストレーターは Step 1 の `gh pr view --json headRefOid` で取得して全 agent に注入する
  - 不一致時は「レビュー結果の冒頭に warning を明記し confidence を下げる」を明示（silent に続行させない）
- **`TS_FILE` が worktree 間で衝突し `duration_*` が「もっともらしい誤値」で publish されていた**（GitHub issue #99。orchestration-guide `## 13.1` + 両 SKILL）。`--git-common-dir` は linked worktree からもメインリポジトリの `.git` を返すため、publish 先をメインルートに固定する目的（#96）には正しい一方、**同一リポジトリの全 worktree で `MAIN_ROOT` が同一**になり `TS_FILE` が 1 本に collapse していた。Step 1 は `>` の truncate で書くので後発セッションが先行のマーカーを消し、締めフローの `rm -f` は走行中の他セッションのマーカーを削除していた。**汚染が欠測（`-1`）ではなく過小値として入る**ため、ロールバック判断の一次指標 `duration_fleet_min` が静かに壊れる（実測: 52 分のレビューが約 8 分）:
  - **パスの識別子を `git rev-parse --show-toplevel`（その worktree 自身のパス）から作る**。`--git-common-dir` が全 worktree で同じ値を返すのに対しこれは worktree ごとに異なるので、1 つで並行セッションを分離できる。review はさらに PR 番号を混ぜる。識別に失敗したときの縮退先は「別ファイル ＝ 欠測」であって誤値ではない
  - **ブランチ名は識別子に使わない**。`git rev-parse --abbrev-ref HEAD` は **detached HEAD でも `HEAD` を返す**ため `${VAR:-fallback}` が発火せず、detached な worktree がすべて同じ slug に collapse する（`git bisect` 中に発生）。切り詰めによる長いブランチ名の接頭辞衝突も同様。初版はブランチ slug を使っていたが、セルフレビューで両方の反例が実測されたため差し替えた
  - `rm -f` を `t2` マーカーの存在確認つきに変更。ただし**これは所有権チェックではなく近似**（ファイル内容に書き手の識別子が無い）。衝突自体は上記のパス識別子で塞ぎ、このガードは万一の衝突時に掃除より他セッションの計測を優先する二段目、という位置づけを doc に明記した
  - v2.43.0 未満の `duration_*` は汚染を受けうるため、ロールバック判断の基準側に使わない旨を doc に明記

### Added
- **大きい共有コンテキストのファイル経由渡し**（GitHub issue #100 A。orchestration-guide `## 3.5`）。Step 2.5 の「LLM による再構築・要約・編集は禁止」は正しいが、素直に実装するとオーケストレーターが同一ブロックを N 体ぶん**書き出す**設計になっていた（実測: PR コンテキスト約 15,000 字 × 6 体。52 分のレビューのうち agent 実時間 29 分を除いた約 20 分がメインコンテキスト）:
  - `fetch-pr-context.sh` の出力を `$PR_CTX_FILE`（`$TMPDIR` 配下・PR 番号入り）に保存し、reviewer には**パスのみ**渡して自分で Read させる。**忠実性はむしろ上がる**（バイト同一で転記リスクがゼロ＝「再構築禁止」を機械的に保証）。子 worktree でも `$TMPDIR` は同一ホストなので読める
  - AGENTS.md / CLAUDE.md の階層注入も**元ファイルのパス渡し**に変更（既にディスク上にあるのでコピーも不要）
  - explorer 結果は**従来どおりインライン**（選択的注入で複製係数がほぼ 1。ファイル化すると explorer 体数ぶんの Write が増えて逆効果）
  - ファイル書込に失敗した場合はインライン注入にフォールバックする（レビュー本体をブロックしない）
  - パス導出の `WT` は**それを使う bash ブロック内で導出する**。別ブロックの変数は消えており、空のまま `printf %s "" | cksum` を通すと**エラーにならず定数 `4294967295` が返って**パスが「ホスト上の全リポジトリで共有される固定値」に潰れる（＝別リポジトリの PR コンテキストを掴む誤値縮退）。初版はこれを踏んでおり、セルフレビューで 4 体が独立に検出した
  - 保存は**一時ファイルに書いて成功時のみ `mv`** する。`>` はスクリプト失敗時も空ファイルを残し、空ファイルは「読める」ため reviewer の「読めなかった場合」ガードをすり抜けて「過去指摘なし」と誤判定される
- **Phase 0 の構成テーブルに「直列 wave」行を追加**（GitHub issue #100 B。triage-guide `## 5` / `## 5.1`）。ユーザーに見えていたのは体数だけで、壁時計を決める直列 wave 数は最後まで見えなかった。**体数はトークンコストのレバー、wave 数は壁時計のレバー**という `## 7` の切り分けをそのまま表示する（下限＝ Phase 0 で確定している wave / 上限＝条件付き wave が全部発火した場合、wave あたりの目安時間つき）
- **`duration_explore_min` の計測**（GitHub issue #100 D。orchestration-guide `## 14`）。`t1` を explorer 発行直前に置いた v2.41.0 の修正の副作用で、fleet 区間に「explorer wave + reviewer wave + プロンプト構築 + scoring」が全部入り、どの wave が何分かかったか分からなくなっていた。explorer 回収直後に `t1b` を置き、`t1`→`t1b` を explorer wave の実時間として切り出す（`duration_fleet_min` の内数。explorer 未起動時は `-1`）。triage-guide `## 5.1` が Phase 0 で提示する「wave あたり目安 6〜16 min」を実測で裏付けるフィールド（実測: explorer 2 体で 5.9 分）
  - **「メインコンテキストのプロンプト構築時間」はマーカーでは測れないと確定した**（同節）。プロンプトのテキストを書く行為がそのまま Agent call の発行であり、「書き終わったが未発行」の瞬間が存在しないため、マーカーを発行より前に置けば書く前に発火し、後ろに置けば agent が既に走っている。初版では `t1c` / `duration_prep_min` でこれを測ろうとしたが、セルフレビュー実測で**発行直前マーカーが 7 秒**（同じ fleet 区間は 22 分）を記録して構造的に不可能と判明したため撤回した。`## 3.5` の外出し効果は `duration_fleet_min` を `size_tier` × `agents.reviewer` × `effort` で層別して見る
- **HEAD 検証の機械的回収**（GitHub issue #98 の未達分。orchestration-guide `## 5` + 両プロンプトテンプレート）。SHA を注入しても、検証結果を報告する必須欄が無ければ「検証を怠った / 一致した / 不一致だが warning を書き忘れた」がオーケストレーターから区別できず、issue #98 が名指しした「自己申告に委ねている」構造が残る。出力フォーマットに **`HEAD 検証: <実測 SHA> / 期待 <SHA> / 一致|不一致|未実行` の必須 1 行**を置き、不在・不一致なら `missing_coverage` へ記録し当該 agent の指摘全件に `[unverified: HEAD 不一致]` を付ける。`review:completed` payload に `head_verified: {ok, mismatch, unknown}` を追加し、「何体が正しい HEAD を見ていたか」を事後集計できるようにした。**行の不在自体が信号**になるので agent の善意に依存しない
- **xhigh / max の反証ゲートと非対称ゾーン論の緊張を明文化**（GitHub issue #100 補足。triage-guide `## 9`）。xhigh / max のゲートは「報告ゾーン全体 + MAJOR」なので confidence 95+ の最も取り下がりにくい層が全件対象になり、直列 wave 1 本（6〜16 min）を要する。据え置く理由（明示 escalation での偽陽性コストの非対称性）と、壁時計を縮める必要が出たときの最初の候補（MAJOR 95+ をゲートから外す）を記録した

### Changed
- **Round 2 のスキップ条件に「unmet が全件 repo 外」を追加**（GitHub issue #100 C。triage-guide `## 8` + orchestration-guide `## 6` + 両 SKILL）。実測では unmet 8 件のうち 7 件が構造的に到達不能だった（DB / 本番の実データ、外部サービスの実挙動、repo に存在しない旧実装、意図的にスキップした lint 実走）。target の分類は文字列を読めば決まるのでメインコンテキストで判定でき、agent を要さない。**ただし無条件スキップは有害**なので「全 target が repo 外のときだけ」に限定する — 実測で到達可能だった 1 件（DB 制約）を Round 2 が repo 内 doc で解決した結果、指摘 1 件の severity が MAJOR → MINOR に変わっている。判定に迷う target は repo 内側に倒す。スキップ時は `missing_coverage` とレポートの「動的ラウンド」行に理由を出す
- **`duration_triage_min` を「メイン思考量の代理指標」として使うのをやめた**（issue #100 D）。`duration_fleet_min` の説明に「プロンプト構築を含む（分離できない）」を明記し、triage-guide `## 7` の打ち手③（壁時計を縮めるときにまず触る箇所）も「メインコンテキストの思考量（`duration_triage_min` で観測）」から「プロンプト複製量（`## 3.5` のファイル経由渡し。効果は `duration_fleet_min` の層別で見る）」に差し替えた — 定義変更が消費サイトに伝播していなかった
- **agent の checkout ブロックに dirty tree ゲートを追加**（両プロンプトテンプレート）。`git checkout --detach` は**未コミット変更があっても exit 0 で成功し変更を持ち越したまま detach する**（実測）。隔離 worktree はレビュー開始時点で必ず clean なので、dirty なら「ユーザーの作業ツリー」と自己判定して checkout をスキップする。散文の「self-review からは PR 番号が渡らないためスキップ可」という許可形だけでは、PR 番号が紛れる経路が 1 つでもあればユーザーの作業ツリーを silent に detach しうる
- **`git fetch` と `git checkout` の失敗を切り分け**（両プロンプトテンプレート）。`A && B || C` の結合では fetch 失敗でも checkout 失敗でも同じメッセージが出て、agent が誤った原因を報告していた
- **`gh pr checkout`（親 worktree・review Step 1）の失敗時に中止**するよう明記。子 agent は detach で正しい HEAD に入るため、続行するとメインコンテキストだけが base branch を読む非対称が生じる（規模判定・Phase 0・締めフローが全部 base 基準になる）
- **`HEAD_SHA` が空のまま agent を起動しない**よう明記（orchestration-guide `## 1`）。空を注入すると detach が成功していても全 agent が恒常的に「不一致」warning を出して confidence を下げ、`git rev-parse` 自体が失敗する環境では空同士が一致して checkout をスキップしたうえ「一致」と判定する
- `grep ... && ...` 形のマーカー記録・掃除を `{ ...; } || true` で包み、正常系（explorer 未起動・`t2` 欠測）でブロックが exit 1 を返して「失敗」と誤読されるのを防いだ
- triage-guide `## 5.1` の worked example を `2〜5` → `2〜6` に修正し、上限の算式（表の各行の最大値の総和）を明記。括弧内に 6 本を列挙しながら上限を 5 と書いていた
- `orchestration-guide` `## 14` の見出し・導入文と INDEX.md の説明を「3 分割」から実体に合わせて更新

## [2.42.0] - 2026-08-03

### Changed
- **投稿コメントの署名を `— Created by Claude` に変更**（reply-tone-guide `## 0.1`。GitHub issue #97 提案 1）。旧署名「— Claude Code によるレビュー」は、このガイドが扱う文面の主対象が**レビューではなくレビューへの返答**（著者として対応・釈明・据置を返す文面）であるため実態と食い違っていた（実例: 著者としてレビューコメント 11 件に返答した際、全件で「対応しました」の末尾に「レビュー」が付いた）:
  - **voice を問わず 1 本**（レビュアー発信の 2.6 / 2.7 も含む）。voice で分ける案も検討したが、レビュアー発信でも「レビューによる」と名乗る必要はなく、voice の情報はメタ行（0.5）が既に運んでいるため、分岐を増やさず中立な 1 本に寄せた
  - **リポジトリ規約が署名文言を定めている場合はそちらを優先**する旨を明記（`CONTRIBUTING.md` が特定の文言を要求するケースとの衝突を解消）。根拠にできるのは Step 2 のコンテキスト収集で**実際に読んだ**規約ファイルに限る（PR テンプレートは収集対象外である点も明記）
  - 2.1〜2.7 のテンプレート全件と 5 章の例外に署名を明示（一部にしか無いと生成時に落ちるため。簡潔さが正の 5 章ほど落ちやすい）
- **署名 literal の複製点を 1 つ減らした**（closing-flow-guide `## 3`）。SKILL.md が締めフローの正本として指す `closing-flow-guide.md` にも署名文言が literal で書かれており、**reply-tone-guide だけ更新して旧署名 4 箇所・旧締め文言 1 箇所・旧チェックリスト文言 2 箇所が取り残された**（セルフレビューで 3 体が独立に検出）。few-shot 例が旧文言で揃っていると規則文より強く効くため、この状態では変更が実運用でほぼ効かない:
  - closing-flow-guide の出力例 3 件の署名と 2.1 例の締め（**新ルールで「避ける」に指定した文言そのものだった**）を更新
  - 規則本文からは literal を除去し「reply-tone-guide `0.1` の正本に従う」の参照に変更。0.6 チェックリストの項目複写も「0.6 を読む」に置換（複写がある限り片方だけ更新される事故が再発する）
- **「いかがでしょうか」系の許可範囲を番号列挙から原理に変更**（reply-tone-guide `## 1.1` / `## 1.2`）。旧文は 2.4 / 2.5 に限定していたが、**2.6 の部分対応**（残存指摘があり対応要否の判断が要る＝メタ行に「マージブロッカー: はい」が入りうる）を取りこぼしており、規則とテンプレート（2.6）が矛盾していた。判定基準を「**相手の応答がなければ次に進めない場合**」に置き換え、番号は例示に降格
- 2.2（部分対応）の締めを明示し、`## 3` の必須要素に 0.6 と同じ適用除外（2.7 承認・5 章は締めの一文を持たない構成が正）を追記
- **締めの既定形を「応答不要な形」に変えた**（reply-tone-guide `## 1.1` / `## 1.2` / `## 2.1` / `## 2.3`。issue #97 提案 2）。従来は判断委譲として「ご確認いただけると助かります」「いかがでしょうか」を既定にしていたが、**対応が完了している報告にこれを付けるとレビューの往復が 1 回増える**（レビュアーは必要なら再度コメントする）:
  - 既定形を **「認識に誤りがあればご指摘ください。」** に統一（誤りがなければ相手は何もしなくてよく、誤りがあれば指摘できる＝判断委譲の意図を保ったままラウンドトリップを増やさない）
  - **「いかがでしょうか」系は相手の判断が実際に必要な場面（2.4 意図確認 / 2.5 反証・両論提示）に限定**。2.3 で判断を委ねたくなったらそれは据置報告ではなく両論提示なので 2.5 を使う、という切り分けも明記
  - 0.6 チェックリストと `## 3` の生成手順（必須要素）にも反映

## [2.41.0] - 2026-08-03

壁時計時間の主因が「体数（breadth）」ではなく「**1 体あたりの探索量・直列 wave 数・メインコンテキストの思考量**」にあると特定し、そちらを削る版。v2.39.0 / v2.40.0 の体数縮小はトークンコストには効いたが、並列発行が効いている限り fleet 区間の実時間は wave 内最長の 1 体で決まるため壁時計には構造的に効かなかった（実測: 3 体・210 分のサンプル）。

### Changed
- **reviewer 共通指示の契約を圧縮し、1 体あたりの探索予算を明示**（reviewer-prompts.md `## 1`）。指示に忠実な世代のモデルでは、指摘 1 件あたりに課した 10 個超の契約をすべて律儀に実行するため、思考時間とツールループが「契約数 × 指摘数」で膨らんでいた:
  - **評価原則 1 を「PASS が証明されるまで FAIL」→「未確認は SKIP と書く」に改訂**。旧文は「問題なし」に証拠を要求することで探索を無限定に延長させていた。求めているのは「未確認を PASS と偽らないこと」であって「PASS を証明しきること」ではない
  - **探索予算を新設**: diff 外の追加 Read は 10 ファイルまで / 1 つの主張の裏取りは 1 往復まで（届かなければ confidence を下げるか `unmet_information` へ）/ 予算を使い切ったらその時点で確定する。**予算は探索にかけ、報告にはかけない**（指摘の件数・severity に上限は設けない。発見段階の自己間引きは recall を落とすため従来どおり禁止）
  - invariant 検算・claim grounding を**手順（やり方の記述）から出力要件（根拠欄が埋まらなければ confidence を下げる）へ格下げ**。`[unverified:]` タグ等の機構は据え置き
  - 「静的検査優先の自己問い」を指摘ごとの自問プロセスから、該当時のみ 1 行併記する出力規約へ縮小
- **冷や読み skeptic を reviewer wave に相乗り発火**（triage-guide `## 8.5` / orchestration-guide `## 9`）。skeptic は findings 非注入が設計の核で reviewer 出力に一切依存しないにもかかわらず、Phase 5.8/4.8 に直列配置されていたため、依存関係が無いのに opus 1 体分の実時間を積み増していた。surface 判定（正規表現 + PR 自己申告）を Phase 0 に前倒しし（review Step 3.4 / self-review Step 2.4）、ゲート通過時は reviewer 一括発行に含める。結果の統合・dedup は従来位置のまま。**fallback**: reviewer の `[surface:high-risk]` フラグ由来で事後に surface=true になった場合のみ従来どおり直列で単独起動する
- **反証レイヤーをバッチ化し effort を `max` → `high` に引き下げ**（triage-guide `## 9` / orchestration-guide `## 5`・`## 10`）。反証は既定パスで走り体数が指摘数に比例する**唯一の変動費**で、既定パスのコストの主要項だった:
  - **1 体あたり最大 5 件**のバッチ（上限 3 体 = 15 件）。反証が要求する独立性は「指摘を出した reviewer と別コンテキスト」であって「指摘同士が別コンテキスト」ではない。同一 diff の読み直しを N 体で重複させる意味がないため束ねる
  - effort 引き下げの根拠は、誤判定コストの非対称性を **verdict の扱い側**で既に吸収していること（BLOCKER / CRITICAL は refuted でも消さず係争注記＝ scoring-guide の不変条件）。扱い側で保険が効いている層に effort でも保険をかけるのは二重。**体数が 1 体固定の meta-reviewer / 冷や読み skeptic は `max` 据え置き**
  - バッチ内の相互汚染（1 件の verdict を別件の根拠にする）を reviewer-prompts.md `## 7` の鉄則で禁止。全 finding_id に verdict を返させ、欠落は verdict なし扱いで突合する
  - 対象が 15 件を超えた場合は severity → confidence 順で上位 15 件のみ反証し、溢れた件数をレポートに明示する（silent に落とさない）

### Added
- **所要時間を 3 分割して計測**（orchestration-guide `## 14`。payload に `duration_triage_min` / `duration_fleet_min` / `duration_closing_min` を追加）。`duration_min` 単独では agent 実行時間・メインコンテキストの思考時間・人間の応答待ちが 1 個の数字に潰れ、どの改善が効いたか判定できなかった（210 分のサンプルが 1 件あるだけで内訳不明だった）:
  - `TS_FILE` に区間マーカー（`t0` 開始 / `t1` reviewer 一括発行の直前 / `t2` 初回レポート出力の直後）を追記し、publish 時に awk で 4 値を算出する。欠測はすべて `-1`（0 と区別する）
  - `duration_triage_min` = メインコンテキストの思考時間の代理指標 / `duration_fleet_min` = agent wave の実時間 / `duration_closing_min` = 大半が人間の応答待ち（**効果測定に使わない**）
  - `duration_min`（全体）は後方互換のため意味を変えない。3 区間の和は全体と一致しないことがある（マーカー欠測時）ため一致を仮定しない
  - **`duration_triage_min` の存在が v2.41.0 以降の publish マーカー**（日付では切らない＝配布ラグに耐える。`agents` フィールドと同じ流儀）
- `agents.verify_findings`（反証の**対象指摘数**）を payload に追加。バッチ化で `agents.verify`（体数）と件数が分離したため別フィールドにする

### Fixed
- **`severity-inflated` verdict で高 severity 指摘が silent に消える穴を塞いだ**（scoring-guide）。旧規約は「全 severity で 1 段階下げる」だったため、**BLOCKER 60-79 → CRITICAL（要 80）/ CRITICAL 80-94 → MAJOR（要 95）** が報告マトリクスを割って消え、係争注記も残らなかった。`refuted` 経路しか塞いでいない不変条件を「反証 effort を下げてよい唯一の根拠」に昇格させていたため、この修正なしでは effort 引き下げの前提が成立しない。高 severity は**降格後にマトリクスを割る場合は severity 据え置き + 反証メモ**に変更
- **`duration_triage_min` に explorer wave が混入していた**。`t1` を reviewer 発行直前に固定していたため、explorer（最大 4〜6 体）の実時間が「メインコンテキストの思考時間の代理指標」に計上され、explorer を配置したレビューで「思考量が主因」という誤診に誘導していた。`t1` を**最初の agent 一括発行の直前**（explorer があればその直前）へ移し、`grep` ガードで二重記録を防ぐ。**agent wave はすべて fleet 側**に入る
- **self-review の `duration_closing_min` が構造上 ≒0 になる問題**。self-review は publish（Step 6.4）が Step 7 の修正方針確認より前にあるため t2→t3 に人間待ちが入らない。0 を publish すると「人間待ちが無かった」と誤読されるため **`-1`（測定不能）** を入れるよう変更し、`duration_min`（全体）の意味が publisher 間で非対称であることを両 SKILL と orchestration-guide に明記
- **review Step 3.4 の skeptic 相乗りゲートが `--emergency` / `skip-mode` を取りこぼしていた**。相乗りで起動が前倒しされる以上、Phase 5.8 に到達してからスキップ判定しても手遅れ（緊急モードで `effort: max` の skeptic が余計に走る）。条件の個別列挙をやめ Phase 5.8 の定義への単一参照に変更
- 反証バッチの切り方を「同一ファイルを寄せる」から**「同一ファイル・同一 reviewer 由来は散らす」に反転**。バッチ化で失うのは reviewer からの独立性ではなく**反証者側の誤読の独立性**で、1 体の誤読が同一ファイルの指摘を束で `refuted` にしうる（MAJOR は −40 で実質消える）
- 探索予算の**適用範囲を reviewer / specialist に限定**（独立検証レイヤーは対象外）。打ち切り時の痕跡を選択式から **AND**（confidence を下げる場合も `unmet_information` に `予算切れ:` を必ず記録）に変更し、探索予算経由の recall 低下が事後に検出できるようにした。low / medium では Round 2 が走らず回収経路が無いことも明記
- triage-guide `## 7` のロールバック条件が `duration_min`（全体）で所要時間を見ていたため、締めフローの人間待ちに支配されて体数調整の効果を検出できなかった。**jq スニペット本体を `duration_fleet_min` に修正**（散文での置換指示をやめた）。あわせて「体数は壁時計に効かない（実測）」という断定を、**「効いた証拠が現時点で無い（旧サンプルは内訳不明で判定不能）」**に緩めた（同じサンプルを一方で使用不能・他方で結論の根拠にしていた循環の解消）。「時間が長いから体数を減らす」判断を混ぜない規範は維持
- 反証の 2 縮小（バッチ化 + effort 引き下げ）に**ロールバック条件を追加**（`adversarial_verify` の `uncertain` 比率と MAJOR/MINOR の `refuted` 比率を版マーカーで層別して監視）
- `adversarial_verify` に **`severity_inflated`** を追加（4 つ目の verdict が集計から漏れていた）。`agents.verify_findings` の定義を「ゲート対象数」から**「実際に verdict が返った件数」**に明確化し、レポートの反証行の書式を orchestration-guide `## 10` に一本化。`agents.verify` は v2.41.0 前後で意味が変わるため層別が必要な旨を明記
- orchestration-guide `## 9` 手順 2 に**「相乗りで発火済みなら実行しない」ガード**を追加（skeptic の二重起動と `recall_skeptic.fired` の計測汚染を防ぐ）
- 反証 effort 引き下げ後も「補償層はいずれも `max` 据え置き」という旧前提が同一セクションに残り、新表と矛盾していたのを解消。triage-guide から orchestration-guide への effort 方針の参照（存在しない `## 7` 引用）も修正

## [2.40.0] - 2026-07-31

### Fixed
- **`review:completed` が worktree ごと消えて review 経路の計測が 1 件も残っていなかった問題を修正**（GitHub issue #96 B）。`event_bus_publish` は `CLAUDE_PROJECT_DIR` 未設定時に cwd 相対で書くため、review では Step 0 の `EnterWorktree` 後に publish → 締めフロー 5 の `ExitWorktree(remove)` で worktree ごと消えていた（self-review も作業用 worktree 内から実行された場合は Step 8 teardown で同型の消失）。publish 先をメインリポジトリのルートに固定する:
  - 導出は `git rev-parse --path-format=absolute --git-common-dir` の親。**worktree 内の `--show-toplevel` は worktree 自身を返すため使えない**（`--git-common-dir` は linked worktree 内でも main の `.git` を返す）
  - publish 呼び出しに `CLAUDE_PROJECT_DIR="$MAIN_ROOT"` を前置して環境値より導出値を優先する
  - `duration_min` の開始時刻ファイル（`TS_FILE`）のパス導出も `pwd` 基準から同じ `MAIN_ROOT` 基準へ変更（worktree 進入前後で `pwd` が変わり欠測になるのを防ぐ）。publish 後に `rm -f` で掃除し、中断したレビューの残骸が次回を汚さないようにする
  - `GCD` が空（git 2.31 未満 / 非 git）のときだけ `pwd` へフォールバックする。無条件に `cd "$GCD/.."` と書くと `/` に cd して `/.claude/events.jsonl` へ書きに行くため、この分岐は必須。導出式と落とし穴の正本は orchestration-guide `## 13`
  - **影響**: v2.39.0 で追加した計測フィールドは review 経路では 1 件も蓄積されていなかった。v2.39.0 の high 既定縮小の効果測定は本修正以降のサンプルで行う（triage-guide `## 7` のロールバック条件に注記）

### Changed
- **体数上限を「effort 上限 × 規模キャップ」の 2 系統 min に変更**（GitHub issue #96 A）。従来は effort 上限しか効かず、9 ファイル `+116 -22`（うち本番コード 3 ファイル `+22 -13`、残りはテスト 5 + doc 1）の PR に xhigh で 17 体が起動しレポートまで 95 分・締めまで 130 分かかっていた。旧 `## 6` の規模別構成は「Phase 0 が明確な判断を下せない場合」限定のフォールバックだったため、diff シグナルが読めると規模が上限に一切効かなかった:
  - **規模キャップ**（triage-guide `## 6.2`）: small = explorer 0 / reviewer 3 / specialist 1、medium = 2 / 5 / 2、large = キャップなし。最小保証の 2 体はキャップより優先。収まらない観点は `missing_coverage` に「規模キャップ: <帯>」として記録（脱落を silent にしない）
  - **帯は core で判定する**（`## 6.1`）: lock / 生成物 / vendor を除外し、さらにテスト・doc を除いた本番コードで数える。テスト・doc は観点の起動根拠にはなるが体数を押し上げる根拠にはしない。判定用の `git diff --numstat` + フィルタを両 SKILL に同梱
  - **削るのは breadth だけ**（`## 6.3`）: reviewer 個々の effort・meta-reviewer（5.6）・冷や読み skeptic（5.8）・反証レイヤー（5.9）は帯に関わらず effort 指定どおり動かす。規模キャップが effort 上限を下回った帯では Round 2 を effort に関わらず 1 段圧縮経路にする。「effort は 1 体あたりの深さの指定であって並べる体数の指定ではない」を設計原則として明記
  - 旧 `## 6` のフォールバック構成は `## 6.4` に温存（キャップではなく初期値としての役割は変わらない）

### Added
- **`review:completed` payload に `size_tier` を追加**（`small` / `medium` / `large`）。規模キャップの効果測定と `duration_min` の層別に使う。所要時間は規模と体数の両方に効かれるため、帯を混ぜた中央値ではキャップの効果と PR 規模の分布変化を分離できない（triage-guide `## 7` のロールバック jq に層別の注記を追加）
- レポート冒頭に **`size:` と `実効上限` 行**を追加（review / self-review 共通）。effort 上限と規模キャップのどちらが効いたかを人間が事後に検証できるようにする

## [2.39.0] - 2026-07-30

### Changed
- **high 既定のレビュー構成を縮小し、直列 wave を圧縮**（レビュー時間・トークン削減。品質側の補償層＝反証 / skeptic / 最小保証 / specialist トリガー感度は据え置き、xhigh/max のフル構成は現行維持で深さは明示 escalation に残す）
  - **effort 適応上限の正本を triage-guide `## 7` に集約**: high は explorer 4 / reviewer 6 / specialist 3、xhigh・max は従来どおり 6 / 10 / 6。上限超過の観点は近接観点バンドル（1 体 3 観点まで。bug-detection / security / spec-compliance / claude-md-compliance は単独維持）で可能な限り吸収し、容量（単独 4 + バンドル枠 = high 最大 10 観点）を超えた分は missing_coverage として欠損観点セクションに明示する。バンドル時の出力規約（focus キーは原観点・観点ごと独立列挙・自己フィルタ禁止）を reviewer-prompts `## 3` 冒頭に規定
  - **冗長ペアを xhigh/max 専用化**: high 以下はペア条件成立時も 1 体とし Angle A/B を両方内挿（reviewer 1 体あたりの固定注入コンテキスト＝diff + PR コンテキスト + AGENTS.md の複製数が減る）。反証 confirmed による補償は報告マトリクス通過見込み帯に限られ、**閾値直下の指摘をペアの +15 が押し上げていた効果は補償されない**（この帯の recall 低下は縮小のコストとして許容し severity 別件数で監視。「ペア合意 +10」「片方のみ -5」は angle 内挿 1 体に適用しないことを scoring-guide に注記）
  - **specialist の束ね起動**: high 以下は複数 red-flag ヒット時に 1〜2 体へテンプレート連結注入（guardrail-bypass のみ単独維持）。トリガー感度（検出正規表現）は不変
  - **Phase 5.5/4.5 を high で 1 段圧縮**: 追加 explorer を廃し、再起動 reviewer（最大 3 体）が unmet ターゲットを自力探索してから confidence を再評価（sonnet 経由の要約受け渡しロスも解消）。xhigh/max は現行 2 段を維持
  - **観点カバレッジ検算を Phase 0 直後へ前倒し**（orchestration-guide `## 8` を 8a 起動前検算 / 8b 事後突合に分割）: 漏れ focus は本隊 wave に合流し、旧 5.7/4.7 の事後補完起動（直列 wave 1 本）を廃止。事後は logging のみの突合に（issue #69 の常時検査の意図は 8a で維持）。`default-mode` 以外（emergency / doc-review / dba / supply-chain / skip）では検算による構成追加を行わず missing_coverage 記録のみ（モード構成の優先を維持）。旧 5.7 の「失敗 reviewer の補完起動」は wave 削減とのトレードオフで廃止（8b に明記。失敗 focus は欠損観点として必ず可視化）

### Added
- **`review:completed` payload に計測フィールドを追加**: `effort`（実行時 effort での層別用）/ `duration_min`（Step 1 で開始時刻を TMPDIR 配下のファイルに記録し publish 時に算出。シェル変数受け渡しは Bash 呼び出し間で消えて epoch/60 のゴミ値になるため禁止と明記。欠測は -1）/ `agents`（explorer / reviewer / specialist / round2 / verify の実起動体数）。縮小のロールバック判断は `agents` フィールド存在を版マーカーに、xhigh/max 明示実行を対照群として縮小後サンプル内で比較する（旧 payload は effort 層別不能のため基準に使わない。判定 jq を triage-guide `## 7` に同梱）

## [2.38.2] - 2026-07-29

### Changed
- **review SKILL.md の締めフロー 1〜3 を `references/closing-flow-guide.md` に分割**（skill-size warning 対応: 本文 506 行 → 377 行）。精査（1）は指摘ありのときのみ実行、1・2 は `--emergency` でスキップ、ドラフト生成（3）は Approve 系でも到達するが AskUserQuestion で opt-out できる末端フローであり、progressive disclosure の押し出し対象（docs/skill-writing.md の branch 判定）。SKILL.md 側には実行条件・実行順・「残存」確定集合の定義を残し、AskUserQuestion 文言・3 分類基準・パターン×voice 表・writing-polish 推敲手順を reference 側へ移した。挙動の変更なし。reply-tone-guide の writing-polish 正本参照も追随

## [2.38.1] - 2026-07-29

### Fixed
- **並列起動の実現手段を明文化**（GitHub issue #95）。「並列起動する」という指示に対し実現手段（**同一アシスタントメッセージ内に対象フェーズの全 Agent call を並べて一括発行する**）が未記述で、orchestration-guide `## 0` の同期起動ルール（`run_in_background: false`）を素直に読むと 1 体ずつの逐次実行が仕様準拠に見えていた（実測: 12 体レビューが相内最長 20.9 min で済むところ逐次合計 72.9 min、約 3.5 倍）。`## 0` に「並列発行の明示」段落を追加し、取りこぼし防止（`run_in_background: false`）と並列性（同一メッセージ一括発行）が直交する独立の要件であることを明記。review / self-review 両 SKILL の explorer / reviewer 起動 bullet と guide `## 6`（追加 explorer）/ `## 10`（反証）の起動手順にも一括発行の 1 行を追加。単体起動フェーズ（meta-reviewer / 冷や読み skeptic = issue 記載の `## 9`）は適用対象がないため対象外と明記

## [2.38.0] - 2026-07-28

### Added
- **worktree teardown 連携を追加**（worktree 削除の独立した 2 トリガー点のうち「レビュー完了後」側。Issue 完了後側は issue-workflow:issue-maintain 1.3.0 が担う）
  - self-review Step 8: 非 embed・worktree 内・worktree-setup マーカー（`envs/.backend.env.worktree`）あり・clean tree・dev-workflow 有効（enabled-only 判定）の全条件成立時、修正方針フロー完了後に AskUserQuestion（残す / 削除する）で確認し、削除選択時は `dev-workflow:worktree-teardown` を Skill 起動する。allowed-tools に Skill を追加（command 側も同期）。embed 契約（Step 1）にも Step 8 skip を明記
  - review 締めフロー 6: ExitWorktree 後に PR ブランチへ紐づく開発用 worktree を「ブランチ一致 + `.claude/worktrees/` 除外 + worktree-setup マーカー」の 3 条件で検出し、`/worktree-teardown` の実行を案内する（ブランチ一致だけではレビュー用一時 worktree を誤検出するため。teardown は worktree 内からしか実行できないため自動起動せず案内のみ・非ブロッキング）
  - `_requirements` / check-deps.sh に dev-workflow（optional plugin）を追加

## [2.37.5] - 2026-07-28

### Changed
- **reviewer fan-out の effort を実行時 `${CLAUDE_EFFORT}` 連動に変更**（review / self-review 共通）。従来の固定 `xhigh` から、既定パス（low/medium/high）は `high`、明示 escalation（xhigh/max）時のみ `xhigh` に。reviewer は全レビューで必ず走る最大コスト項のため最大のコストレバー（max→xhigh に続く 2 段目）。根拠は Opus 5 のレビュー系低 effort 耐性 + 反証/skeptic/meta の補償層（これらの `max` は据え置き）。Round 2 再起動・カバレッジ補完起動は「初回 reviewer と同 effort」に統一。効果は review:completed メトリクスで監視し悪化時は差し戻す

## [2.37.4] - 2026-07-28

### Changed
- orchestration-guide のオーケストレーター effort 説明を Opus 5 基準に更新（既定 `high` は Opus 4.8 と同値のため運用は不変。ドキュメント上の世代表記のみ）

## [2.37.3] - 2026-07-23

### Changed
- Issue ファイル必読フローの併用プラグイン参照を linear-workflow / indie-workflow から issue-workflow に更新（統合プラグインへの移行。dir スキャン（.claude/indie・.claude/linear）はデータ dir 温存により無改修）

## [2.37.2] - 2026-07-22

### Fixed
- **triage-guide.md の Phase 参照 typo を修正**（skeptic の effort ゲート説明が「既存 5.6/5.8 と対称」となっていたが 5.8 は skeptic 自身。SKILL.md と同じ「5.6/5.9」に統一）
- **緊急モードのスキップ対象列挙を 5.7〜5.9 追加後の実態に更新**（triage-guide と SKILL.md 本文が「Phase 5.5 / 5.6」のみ列挙していたが、5.7 カバレッジ self-check / 5.8 冷や読み skeptic / 5.9 反証レイヤーも各スキップ条件で --emergency を含む）
- **最小保証の reviewer 名に focus 語彙の対応を併記**（reviewer-bugs = bug-detection / reviewer-claude-md = claude-md-compliance。findings JSON の focus 語彙との二重語彙による混乱を防止）
- **self-review レポート例の MAJOR 指摘の連番重複を修正**（CRITICAL 例と同じ「3.」だったのを「4.」に。連番は findings JSON の id と 1:1 契約のため例の誤りが伝播しやすい）
- **safe-hook.sh: `event_bus_publish` の payload 省略時デフォルトが壊れた JSON になるバグを修正**（`${2:-{\}}` が `{}` でなく文字列 `{\}` に展開され invalid JSON 行が書かれていた。正本 `.claude-plugin/lib/safe-hook.sh` の修正を全プラグインへ同期）

## [2.37.1] - 2026-07-22

### Fixed
- **`scoring-guide.md` の surface-aware 閾値の根拠 ADR 参照が廃版を指していたのを修正**。`ADR-20260703155637` は同日に `ADR-20260703204045`（Enforcement 訂正版）へ supersede されており `status: superseded` だが、現行仕様書が旧 ID を引用したままだった。参照先を accepted 側の `20260703204045` に更新した（CHANGELOG 内の過去エントリは当時の記録として旧 ID のまま残す）
  - supersede 時に**被参照側の更新が漏れる**構造的な穴の実例。adr-keeper の supersede 機械化は「新規作成 + 旧 ADR の 4 フィールド更新」までで、外部からの被参照を追跡していない

## [2.37.0] - 2026-07-17

### Added
- **投稿コメントドラフトに重大度・確信度・マージブロッカー可否のメタ行を必須化**（GitHub issue #88）。レポート本体には `[confidence][severity]` が載るが投稿コメントには引き継がれず、著者が対応の優先度を判断する材料が届いていなかった。reply-tone-guide `0.5` を新設し、締めフロー 3 の生成手順と出力例にも反映:
  - 書式は本文冒頭に 1 行（`**重大度: CRITICAL / 確信度: 90 / マージブロッカー: はい**`）。値はレポートの確定値（精査で降格していれば降格後）を引き継ぐ
  - マージブロッカー可否は severity から**決定的に導く**（BLOCKER / CRITICAL → はい、MAJOR / MINOR → いいえ）。scoring-guide「レビュー結論（総合判定）」と同じ導出で、文面ごとに判断しない
  - **適用範囲は「レビュアーとして自分の指摘を著者に伝える文面」に限る**。判定はパターン番号ではなく **voice（文面の声）** で行い、voice は指摘の出所で決める（こちらのレポート由来＝レビュアー発信 / 他者の review comment への返答＝著者発信）。同じ 2.5 でも `[re-flag]` 経由はレビュアー発信・本来の用法は著者発信に分かれるため、パターン番号だけでは決まらない。締めフロー 3 のパターン選択表に voice 列を追加して対で決めさせる
  - 対象外は著者発信の文面（相手の指摘を自分がスコアリングして返す形になり `0.2` の敬意と衝突する）/ 承認コメント（Approve 確定でブロッカーが存在しない）/ 5 章の例外 / 2.6 の全面解決の確認文（残存指摘がなく埋める確定値が存在しない）
  - confidence 80 未満・反証メモ付きの指摘は未確定である旨を 1 文添える（数値だけ出して断定で押し切らない）
- **著者への配慮をドラフト提示前のチェックリストとして明示**（issue #88）。方針は `0.2` / `1.1` / `1.3` に既出だったが生成時に一貫適用されていなかったため、reply-tone-guide `0.6` に自己点検項目（謝辞 / 敬称 / 判断委譲の余地 / 既存対応への言及 / 人でなくコードへの指摘 / 良い点 1 文 / 署名）として列挙し、1 つでも欠けたら直してから提示することを締めフロー 3 に規定した
  - **適用範囲は 0.5 と同じ**（承認コメント・5 章の例外は署名のみ必須）。0 章は「1〜5 章より優先する」ため範囲を書かないと、5 章の「緊急性の高い指摘への返信は感謝表現を最小化」「typo 返信は 1 文で十分」という特則を 0.6 の謝辞・判断委譲の必須化が無効化してしまう

### Changed
- **ドラフト提示前に `writing-polish` を通すことを必須化**（issue #88）。締めフロー 3 に推敲規定がなく冗長な初稿がそのまま提示され、ユーザーが都度短縮を指示していた。pr-creator と同方式の dormant 連携（`--embed --tone review`）で soft 委譲し、未インストール時のみ skip して従来どおり提示する（プラグイン独立性・後方互換 100%）。推敲結果がメタ行・署名・謝辞・敬称・判断委譲を落としていたら破棄して元案を使う
  - `_requirements` に `writing-polish`（`required: false`）を追加、review skill / command の allowed-tools に `Skill` を追加

## [2.36.1] - 2026-07-16

### Fixed
- **fanout した agent の結果取りこぼしを修正**。CC 2.1.198 で Agent tool の既定が background 実行に変わり、`run_in_background` 未指定の explorer / reviewer / meta-reviewer / skeptic / 反証エージェントがすべて background で飛んでいた。オーケストレーターは「完了を待つ」つもりでも同期的には待てず、完了前に次フェーズへ進んで agent の出力を取りこぼしていた（「反応が返ってこない agent」問題。結果自体は tool result として後から返るが、消費するフェーズが先に走ってしまう順序の問題）。orchestration-guide `## 0` に「全 agent 起動で `run_in_background: false` を必ず明示する」横断ルールを追加し、review / self-review の explorer・reviewer 起動手順にも明記した

## [2.36.0] - 2026-07-15

### Changed
- **reviewer 本体の effort を `max` → `xhigh` に変更**（review / self-review）。**reviewer は全レビューで必ず走り体数も最大（典型 2〜10 体）＝総コストの最大項**なのに対し、v2.34.0 が既定 opt-in 化した meta-reviewer / 冷や読み skeptic は内容条件を満たしたときだけ 1 体走る層で、その内容条件（BLOCKER/CRITICAL 検出）の充足率も 20 件中 6 件＝30% にとどまる `[unverified: gist 集約のうち adversarial_verify 規約追加(2026-06-24)以降の 20 件。events.jsonl は gitignored のため repo からは検証不能]`。つまり v2.34.0 の変更は**削減量が小さいまま、high-risk 変更での見落とし側の保険だけを落としていた**。`max` からの 1 段引き下げは全レビューに効く**最大の**コストレバーになる:
  - adaptive deepening の reviewer 再起動（orchestration-guide `## 6`）と観点カバレッジ・セルフチェックの追加 reviewer（`## 8`）も初回 reviewer と同 effort に揃えて `xhigh` に変更（非対称な深さの指摘が同じ confidence 軸で合流するのを避けるため）
  - **独立検証レイヤー（meta-reviewer / 冷や読み skeptic / 反証エージェント）は `max` 据え置き**。据え置きの根拠は体数ではなく**誤判定コストの非対称性**（反証の誤却下は指摘を落とし＝消えるのは MAJOR/MINOR のみ、BLOCKER/CRITICAL は係争注記が機械保証される／skeptic の見落としは recall 補強そのものを無効化する）。**下げるのは全レビューで必ず走る常時レイヤー、据え置くのは誤判定コストが非対称な検証レイヤー**という切り分け
  - CLAUDE.md モデルルーティング規約「判断・検証は `opus` + effort 引き上げ」は維持（`xhigh` は既定 `high` からの引き上げであり、規約は `max` を要求していない）。偽陽性は従来どおり confidence ≥80 フィルタと反証レイヤーで刈り取る
  - **次点の変動費は反証（既定 high でも起動し、体数は指摘ごと 1 体＝指摘数に比例）と specialist（reviewer 枠とは別枠で上限 6 体）**。コストが再び問題化したらこの 2 つが次の検討対象（reviewer の effort が「唯一の」レバーではない）
  - **既知の制約**: `review:completed` payload に `effort` フィールドが無いため、この変更が指摘の質に与えた影響は**事後に相関できない**。効果測定を要する場合は payload への `effort` / `agent_count` 追加が前提になる

## [2.35.1] - 2026-07-15

### Fixed
- **`recall_skeptic.findings_added` の帰属が失われ、skeptic の価値率が系統的に 0 へ潰れていた問題を修正**。実測（gist 集約 69 件）で `fired=true` 4 件すべてが `findings_added=0` だったが、これは「skeptic に価値がない」ことの証拠になっていなかった。由来の帰属チェーンが 3 箇所で切れており、**「価値ゼロ」と「帰属の喪失」を区別できない**状態だった:
  - **レポート書式に由来タグの居場所が無かった**。`reviewer-prompts.md` は skeptic に「各指摘の冒頭に `[recall-skeptic]` タグを付ける（由来を追跡するため）」と指示していたのに、Step 7 / Step 6 のレポート書式のタグ枠は `[confidence][severity][カテゴリ]` の 3 つだけで、由来タグはレポートを書いた時点で消えていた。書式に由来タグを明記し、実例も追加してレポート契約の一部と位置づけた
  - **dedup でタグごと消えうる**。`orchestration-guide` の「重複は dedup（同一ファイル ±5 行 + 類似内容）」はどちらが生き残るか未規定で、reviewer 指摘と重なると skeptic の寄与が不可視になった。**残す側へタグを引き継ぐ**ことを規定
  - **publish が計測点から遠すぎた**。Phase 5.8 → Step 6 scoring（計測点）→ 締めフロー 4 publish と 200 行以上離れ、間に精査・解説・ドラフト生成という指摘リストを書き換える対話ステップが 3 つ挟まる。かつ payload は LLM が手で JSON を組む。両フィールドを「**Step 7 で最初に出力したレポート本文のタグ付き指摘を数えて求める**」と再定義し、記憶からの再構成をやめた。計測点（報告マトリクス通過時点＝精査の前＝ Step 7 の初回レポート。精査が再出力する調整後レポートではない）を明示し、精査で取り下げた分を減算しないことを規定。「動的ラウンド」行の `実行（N 件追加）` の N と `findings_added` は同値であり、本文確定後に数えてヘッダへ反映する（二重管理にしない）ことも明記
- **由来タグを 2 種に分離し、価値率の分子から重複を排除**。上記の「dedup 時にタグを残す」規定だけでは、**過少計上（0 潰れ）を過大計上へ反転させるだけ**だった。dedup 規定は重複を残す理由を「fleet 共通盲点でなかったことの記録」と自ら述べており、**重複＝ skeptic が recall を足していない事例**である。それを `findings_added`（＝ triage-guide が読む「価値率」の分子）に混ぜると、skeptic は generalist 一頭で reviewer 最大 10 体と同じ diff を読むため**重複が常態**となり、価値率が 100% に張り付いて「`findings_added=0` が続くなら縮小」の分岐が原理的に発火しなくなる:
  - `[recall-skeptic]` = **skeptic 単独由来**（dedup で重複しなかった＝実際に破った盲点）→ `findings_added` に計上。**価値率の分子はこれのみ**
  - `[recall-skeptic:dup]` = **重複 survivor**（reviewer も到達していた）→ 新設の `findings_overlap` に計上。独立到達の記録として残すが**価値率には算入しない**
- **`attribution_schema` 版マーカーを `recall_skeptic` payload に追加**（常に `2`）。当初は「修正日より前のデータは使えない」と日付で切る注記にしていたが、**日付では原理的に切れない**。マーケットプレイス配布のため未更新マシンは修正日以降も schema 1 の payload を publish し続けるからで、`plugin-manager` による一括更新が前提＝**ラグは常態**（本リポジトリ自身、修正当日まで pre-commit hook が未設定のマシンが存在した）。publish 側が自己申告する版マーカーだけが配布ラグに耐えるため、この方式に変更。`triage-guide` の価値率 jq に `attribution_schema >= 2` フィルタを**式として埋め込み**（散文の警告だけでは、コピペ実行時に汚染データで判断してしまうため）
- review / self-review 対称に反映。self-review 側の publish は Step 6.4（Step 6.5 は構造化 JSON / Step 7 は修正方針確認）

## [2.35.0] - 2026-07-14

### Added
- **返答ドラフト生成の前に「PR・指摘の解説」ステップを追加**（review SKILL.md の締めフロー）。従来は精査の直後にいきなり返答ドラフトの要否を訊いていたため、指摘の背景を理解しないまま返答方針を決める必要があった。締めフローを `1. 指摘の精査 → 2. 解説 → 3. 返答ドラフト → 4. Event Bus publish → 5. ExitWorktree` に組み替え、解説を判断材料の供給ステップとして挟む（既存の 2〜4 を 1 つずつ繰り下げ。全ステップ番号を記すのは、次回の挿入時に繰り下げ漏れを CHANGELOG 側から検知できるようにするため）:
  - **解説対象は AskUserQuestion の複数選択（`解説不要` / `PR について` / `指摘について`）**。`指摘について` は残存・降格した指摘が 1 件以上あるときのみ提示するため、指摘 0 件でも 2 択が成立し PR 単体の解説は可能。`解説不要`（既定）が選ばれたら他と同時選択でも優先して 3 へ抜ける
  - **選択肢は指摘件数に比例させない（最大 3 択）**。AskUserQuestion の選択肢上限（4 個）と衝突するため「指摘ごとに選択肢を並べる」形は採らず、`指摘について` 選択時に指摘番号を free-text 入力（例: `1,3,5` / `all`）させる 2 段構えにした。既存の返答ドラフト「個別選択」と同じ入力パターンで揃えている。`all` = 残存・降格した指摘の全件（取り下げ済みは含まない）、範囲外番号・空入力は対象なしとして扱う
  - **指摘の解説は `なぜ問題か` / `直し方` / `取り下げ材料` の 3 点**。取り下げ材料は「取り下げを推す」のではなく、著者が指摘を覆すための材料を対称に置く目的（Step 1 の必要性ゲートと同じく人間が覆せる形を保つ）。PR の解説は `変更の全体像` / `設計意図` / `変更の流れ` / `影響範囲`
  - **解説はチャット出力のみで投稿コメントではない**ため `reply-tone-guide.md` は適用しない（Claude 署名・敬語テンプレは不要）。Step 1 と同じ断定抑止ルール（`file:line` 典拠 / 外部状態は「要確認」/ `[unverified:]` の引き継ぎ）は継承する
  - 解説の結果ユーザーが取り下げ・降格を望んだ場合は Step 1 の 3 分類に差し戻して調整後レポートを再出力し、以降の返答ドラフト・publish は再確定値を使う
  - `--emergency` 時はスキップ（Step 1 と同じ扱い）。self-review は締めが「修正方針確認」で返答ドラフトを持たないため対象外（review / self-review の意図的な非対称）

### Fixed
- **返答ドラフトの AskUserQuestion が `Approve with nits` の全ケースで選択肢 5 個になり仕様上限（4 個）を超えていた問題を修正**。`scoring-guide.md` の総合判定表は `Approve with nits` を「BLOCKER/CRITICAL なし・MAJOR が 1 件以上」または「MINOR のみ残存」と定義しており、**`Approve with nits` ≡ 残存指摘 ≥ 1** が成り立つ。このため `承認コメント`（Approve 系のみ提示）と `重要指摘のみ` / `全件` / `個別選択`（残存指摘ありのみ提示）の条件が常に同時成立し、`不要` と合わせて 5 個が提示条件を満たしていた。エッジケースではなく最頻の承認経路の全ケースで発生し、LLM は仕様エラーを避けるためどれか 1 つを独断で落とすしかなく、どれが消えるかは非決定的だった（silent degradation）:
  - 修正は `重要指摘のみ` の提示条件を「残存指摘があるとき」→「**BLOCKER / CRITICAL が 1 件以上あるとき**」に締める 1 行。`Approve with nits` は定義上 BLOCKER/CRITICAL を持たないため、この選択肢はそもそも空振りする死に選択肢だった。上限超過と死に選択肢が同時に解消し、`承認コメント` を Approve with nits に残せる（`承認コメント` 側を落とす案より選択肢の意味が保たれる）
  - 再発防止として options 直下に**選択肢数の不変条件テーブル**（Approve=2 / Approve with nits=4 / Needs work=4）を明記。提示条件を変更する際の再検算を強制する
  - self-review 側の AskUserQuestion は 3 択固定・無条件のため同種の超過なし（確認済み）
- **Step 1 で「そのまま」（精査なし）を選んだ場合の「残存」の定義を明示**。後続ステップ（解説の `指摘について` 提示条件・返答ドラフトの実行条件）が「残存・降格した指摘」を参照するが、精査を行わなかった経路ではこの語が未定義で、指摘が N 件あっても条件を満たさない読みが成立しえた。「精査を行わなかった場合は報告マトリクス通過後の全指摘を残存とみなす」と定義を追記した

## [2.34.0] - 2026-07-14

### Changed
- **既定 effort を `xhigh` → `high` に変更**（review / self-review 両 SKILL.md）。frontmatter の `effort: xhigh` は Opus 4.7 向け orchestrator 調整（`097e4f7`）の名残で、その後に追加された effort ゲート付きレイヤー（meta-reviewer / 冷や読み skeptic）の設計上の既定「`high`」と矛盾し、本来 opt-in のはずの高コスト独立レイヤーが常時起動していた。triage-guide が一貫して呼ぶ「high（既定）」に実装を揃える:
  - **meta-reviewer（Phase 4.6/5.6）と冷や読み skeptic（Phase 4.8/5.8）が既定で不発**になる（従来通り xhigh/max を明示すれば escalation として起動）。反証レイヤー・adaptive deepening（high で起動）と reviewer 本体（`effort:max`）は不変のため、偽陽性フィルタ・レビュー品質のコアは落ちない。落ちるのは high-risk 変更での見落とし側の保険のみ
  - 副次効果として issue #77 の計測前提（skeptic の `skip_reason="effort"` 蓄積による high 昇格判断）が復活する。実効既定が xhigh だと skeptic は毎回起動し `skip_reason="effort"` が永久に貯まらなかった
- **モデルルーティングから `fable` を全廃し `opus` に統一**（プロジェクト方針）。meta-reviewer を `model: fable` → `model: opus` に変更（review / self-review / orchestration-guide）。design doc `20260703` が「独立検証は強モデル＝opus」と結論済みの方針とも整合。plugin description の `meta-reviewer(fable)` 表記も更新

## [2.33.2] - 2026-07-08

### Fixed
- **冷や読み skeptic の silent skip を修正**（issue #85）。high-risk surface HIT なのに Phase 4.8/5.8 が effort/config/scope スキップで畳まれた際、その事実が Step 6/7 の human レポートにも `missing_coverage` にも出ず観測不能だった問題を修正:
  - Step 6/7 レポートの「動的ラウンド」行に **冷や読み skeptic の起動有無を明示**（実行＝追加件数 / 未起動＝skip 理由 / 非該当＝surface なし）。従来は Meta-reviewer と反証のみで skeptic 項目が欠落していた
  - Phase 4.8/5.8 のスキップ条件に該当しても、surface 判定（正規表現・grep で安価）は Phase 0 の構成判断（縮退構成・小 diff）と **独立に必ず実施** し、surface=true なら未起動事実と skip_reason を human レポートに必ず出す契約を追加（`--embed` / event 発火の有無に依存しない observability）
  - orchestration-guide `## 9` / triage-guide `## 8.5` の「失敗時のみレポート」文言を「失敗・スキップのいずれでも」に拡張
  - これにより #77（high 昇格判断）の `recall_skeptic.skip_reason` 計測が headless 通常実行でも成立する

## [2.33.1] - 2026-07-07

### Changed
- **review / self-review SKILL.md を references/ に分割**（review 531→418 行 / self-review 477→397 行）。実行フェーズの共通詳細（PR 番号注入・Issue ファイル必読フロー・AGENTS.md 階層動的選択・部分失敗耐性・auto-retry・動的ラウンド 5.5〜5.9 / 4.5〜4.9 の実行手順・Vault 照合・訂正の伝播前ガード）を新設の `references/orchestration-guide.md` に正本として集約し、SKILL.md 本文は高レベルワークフロー（Phase 一覧・スキップ条件・スコアリング規則・レポート契約・AskUserQuestion 仕様）に絞った。挙動の変更なし

## [2.33.0] - 2026-07-05

### Added
- **`review:completed` payload に `recall_skeptic` 実行記録を追加**（`surface` / `fired` / `skip_reason` / `findings_added`）。冷や読み skeptic（Phase 5.8/4.8）を effort=high へ昇格するかの計測基盤:
  - skeptic が effort / userConfig でスキップされた場合も**正規表現部分の surface 判定だけは必ず実施して記録**する（「surface=true なのに effort ゲートで走らなかった頻度」が昇格判断の核心メトリクスのため）
  - `triage-guide.md` §8.5 に「high 昇格の判断基準」を追記（events.jsonl の jq 集計 2 本 + 判断の目安）
  - review / self-review 両 publisher で同一フィールド名（subscriber が publisher を区別せず集計可能）。新規フィールド追加のみで旧 subscriber への影響なし

## [2.32.0] - 2026-07-03

### Added
- **high-risk コードでの recall 補強 Tier1（冷や読み skeptic + surface-aware 閾値・GitHub issue #75）**。段階投入（Tier3→2→1）の最終段。トリアージが絞り込んだ結果 fleet 全員が同じ盲点（層跨ぎ値フロー）を共有して high-risk バグを見落とす false negative を、recall 側の独立レイヤーで救済する:
  - **冷や読み skeptic ラウンドを新設**（review=Phase 5.8 / self-review=Phase 4.8）。high-risk surface を含む変更に限り、findings も reviewer 推論も渡さない独立 skeptic を `model: opus` で 1 体起動し、fleet 共通盲点を冷や読みで破る。反証レイヤー（false-positive 潰し）の鏡像＝ false-negative hunter。テンプレートに敵対的入力逆算の核を内挿し独立性に「破り方」を持たせる（`reviewer-prompts.md` `## 8`、`triage-guide.md` `## 8.5`）
  - **surface-aware 報告閾値を追加**（`scoring-guide.md`、ADR-20260703155637）。high-risk surface（DB 書込 / 金銭・数量 / 認可、または PR 自己申告 D1-High）に限り CRITICAL 80→70 / MAJOR 95→85 に緩め、recall を非対称補正。precision の本丸（≤40 好みクランプ・高 severity 非削除・specialist 反証除外）は不変で、緩和は適用順序 手順 7 の一点のみ
  - **surface 判定ロジック**: performance 観点の INSERT/UPDATE 正規表現を surface 判定に転用 + ORM 書込 API + D1-High 検出（`reviewer-prompts.md` `## 2.5`）。ORM 抽象越えの偽陰性は reviewer の `[surface:high-risk]` フラグを保険に OR 判定
  - **F4 吸収整合**: surface-aware で新規報告化する CRITICAL 70-79 / MAJOR 85-94 帯を high でも反証レイヤーの対象に含める例外ゲートを追加（`triage-guide.md` `## 9`）
  - **反証レイヤーを Phase 5.9 / 4.9 にリナンバリング**（skeptic を 5.8/4.8 に挿入したため）。userConfig に `enable_recall_skeptic`（既定 true、effort xhigh/max で動作）を追加。skeptic 失敗時は `missing_coverage` に記録し起動条件を満たしたのに未実行だった事実をレポートに必ず出す
- 設計は design doc `.claude/designs/20260703-code-review-recall-high-risk-surface.md`（Tier1 完了で phase: current）

## [2.31.0] - 2026-07-03

### Added
- **high-risk コードでの recall 補強 Tier2（explorer/reviewer プロンプト・GitHub issue #75）**。段階投入の 2 段目として層跨ぎバグの捕捉手段を追加:
  - **value-flow-trace explorer focus を新設**（`explorer-prompts.md`）。1 つの値が schema→domain→DB / FE→BE をどう通るかを入口から末端まで辿り、前提がズレる境界を判定せず可視化して bug reviewer に集約注入する。`triage-guide.md` の explorer 判定（層跨ぎの値フロー）に dispatch 導線を追加
  - **explorer 出力に「要注意シグナル」欄を追加**（`explorer-prompts.md`）。判定禁止のまま suspicion を落とさず reviewer に運ぶ
  - **bug-detection に「敵対的入力逆算」を追加**（`reviewer-prompts.md`）。受理入力の端点（`''` / 0 / null / 最大長 / 部分入力）を末端の DB 制約まで前進させて素通り経路を探す（#1 直撃）
  - **claude-md-compliance に「帰結接続の義務化」を追加**（`reviewer-prompts.md`）。パターンの有無でなく共有機構が実際に呼ばれ帰結を生むかまで見る（#7 直撃）
- Tier1（冷や読み skeptic + surface-aware 閾値）は未実装。設計は `.claude/designs/20260703-code-review-recall-high-risk-surface.md`

## [2.30.0] - 2026-07-03

### Added
- **high-risk コードでの recall 補強 Tier3（プロンプトのみ・GitHub issue #75）**。実レビューで xhigh フルパイプラインが high-risk な DB 書込 PR の実バグ（空文字が numeric 列へ INSERT → 500）を見落とした事例を受け、段階投入（Tier3→2→1）の先行分として reviewer プロンプトを補強:
  - **CRITICAL 以上に「発現シナリオ / テスト未検知理由」を必須化**（`reviewer-prompts.md` 出力フォーマット）。端点の具体値と既存テストが捕まえられない理由を書けなければ severity 過大評価を疑う自己較正欄
  - **spec-compliance に「契約の前提を呼び出し側で実地検証せよ」を昇格**（既存の「整合性の罠」注記を focus プロンプトへ）。宣言と整合の確認を正しさの確認の代用にしない
  - **comment-accuracy に「メッセージ時制 × 制御フロー照合」を追加**。ログ/エラーメッセージの主張する事後状態とコードが実際に到達する状態のズレを検出
- 設計は design doc `.claude/designs/20260703-code-review-recall-high-risk-surface.md`（Tier1/2 は未実装。ADR-20260703155637 で surface-aware 報告閾値の判断を記録）

## [2.29.1] - 2026-07-02

### Fixed
- **allowed-tools に `Agent` 未宣言を修正**。review / self-review の各 SKILL.md とペアの command（`commands/review.md` / `commands/self-review.md`）は explorer / reviewer / meta-reviewer / 反証エージェントを並列起動するのが核心なのに `Agent` を allowed-tools に宣言していなかった。4 ファイルすべてに追加
- **`/review` command の argument-hint に `--emergency` を追記**。skill 側では受け付けているが command のヒントに載っていなかった
- **AGENTS.md 階層選択の実装不一致を修正**。review Step 4.9 / self-review Step 3.9 の「Glob で発見」記述を、直後のコード例（`git diff | dirname` の bash ループ）に合わせて「Bash で探索」に修正

### Changed
- **plugin.json の description を圧縮**。変更履歴が約 3000 字堆積していたのを、機能を端的に説明する数行に圧縮（履歴は CHANGELOG が正本）

### Added
- **コスト×精度 10 原則の採用/不採用を SKILL.md に明記**。review / self-review に採用原則（1 ファネル / 2 二軸スコア / 3 段階予算 / 4 モデルルーティング / 7 敵対的独立検証）と捨てた判断（5/6/8）の宣言行を追加（ルート CLAUDE.md 指針に準拠）
- **kvault を `_requirements` に宣言**。self-review Step 1.5 の Vault 照合で使う任意の外部 CLI を `cli_tool` / `required: false` として宣言し、`hooks/scripts/check-deps.sh` に `check_cli "kvault"` を追加（未導入時は skip、後方互換）

## [2.29.0] - 2026-06-26

### Added
- **指摘の精査ゲート（必要性の第3軸 / review skill Step 7）**。返答ドラフト生成の選択肢を出す前に、報告された指摘を「**本当に著者の対応に値するか（必要性 = signal/noise）**」の観点で精査するか AskUserQuestion で確認するステップを追加。Step 6（severity×confidence の機械フィルタ）・Phase 5.8 反証レイヤー（正しさ＝偽陽性の独立検証）と直交する第3軸を人間に委ねる
  - **既存機構との非重複**: 反証は「正しいか」、精査は「正しいとして対応に値するか」。settled な設計判断の蒸し返しや既存コード由来の nit は反証では refuted にならない（事実は正しい）が必要性軸では取り下がる。≤40 好みクランプを擦り抜けた残滓を人間ゲートが補う
  - **再評価ロジック**: 取り下げ（純粋な好み / settled な蒸し返し / 実害極小 MINOR nit / 既存コード由来）/ 降格（severity 過大 → 1 段階下げ + Optional:・Nit:）/ 残存（実害・規約違反の根拠あり）の 3 分類。**BLOCKER / CRITICAL は降格はあっても取り下げない**（反証レイヤーの「高 severity 非削除」不変条件を継承）。取り下げは理由明示で人間が覆せる reversible 設計
  - **下流反映**: 精査後（post）の確定件数を返答ドラフト対象・総合判定再導出・`review:completed` publish に反映。指摘 0 件・`--emergency` 時はスキップ
- **投稿コメントのトーン徹底（reply-tone-guide.md `## 0 必須ルール`）**。返答コメント・承認メッセージの両方に適用する最上位ルールを新設
  - **Claude の署名**: Claude 作成のコメント（ドラフト含む）末尾に署名 1 行 `— Claude Code によるレビュー` を付す（**絵文字なし** — 既存の emoji 禁止規約に準拠。標準の `🤖 Generated with Claude Code` は使わない）。人間が大幅に書き換えた場合は不要
  - **PR 作成者・他レビュアーへの敬意**: 敬称を添える / 他レビュアーの指摘を否定せず議論を立てる方向で書く
  - **簡潔さ**: 要点を先頭に・1 コメント 1 論点・専門用語を噛み砕く
  - **良い点を 1 文で称賛**: 中身のない称賛は禁止、file:line に紐づけ、SKILL.md「良かった点」と同基準
- **承認メッセージパターン（reply-tone-guide.md `### 2.7`）**。総合判定が Approve / Approve with nits のとき投稿する承認コメント（簡潔な承認 + 良い点 1 文 + nits は任意と添える + 署名）のテンプレを新設。Needs work では出さない。返答ドラフト step を「投稿コメントドラフト」に拡張し、Approve 系では指摘 0 件でも承認コメントを生成可能に

## [2.28.0] - 2026-06-26

### Added
- **doc-substance を 2 軸に拡張（文書としての成立性 = B 軸を追加）**。従来の doc-substance は `comment-accuracy` の「主張⇔コード一致」を doc 本文へ一般化したもので、**「書かれた主張が正しいか」（A 軸）だけ**を見ており、「**書かれるべきことが書かれ、読み手が目的を達成できる構造か**」という文書としての構造的妥当性が素通りしていた（完全性・doc 種別適合・読み手前提・WHY 根拠・ナビゲーションがどのツールにも担当されない gap だった）。Diátaxis / Write the Docs の functional quality 観点を取り込み、prose polish（語句・トーン）では捕まらない構造欠陥を検出可能にした
  - **B 軸の検出対象（reviewer-prompts.md `doc-substance`）**: 完全性（missing content: 手順の前提・成功条件・失敗時挙動の欠落、パラメータ網羅、**コードに追加された新 API / フラグに対応する doc の不在**、ユースケース例の不在）/ doc 種別適合（how-to に理論混入・reference に手順混入・design doc に代替案比較なし・ADR に context/帰結なし）/ 読み手前提・順序（prerequisite 後出し・対象読者/前提環境の不明示）/ 判断根拠 WHY（規約・閾値・制約に「なぜ」がない）/ ナビゲーション（新規ページ・ADR の index/上位リンクからの孤立）。A 軸にも「例の整合（コード例 vs 現行 API、code:line）」を追加
  - **2 軸で裏取りの相手が違う**: A 軸は code:line（内部矛盾は doc:line ×2）、**B 軸は doc:line（欠落・誤配置・孤立の発生箇所）＋ 破られた期待（doc 種別の契約 / その doc が宣言する対象読者・スコープ / 手順が参照する未記載の前提）**。B 軸はコード照合不要（triage-guide.md grounding 節に分岐を追加。新 API 追加に対する doc 不在の完全性指摘のみ A 軸同様コードを読む）
  - **scoring の好みクランプを 2 軸対応に修正（最重要 / load-bearing）**: 従来は「code:line または doc:line ×2 で裏取りできない doc 指摘は表現の好みとみなし ≤40 クランプ」だったため、**code:line で裏取りできない B 軸（完全性・doc 種別適合等）が生まれた瞬間に好み扱いで除外されていた**。`scoring-guide.md` の doc-substance クランプ条項を 2 軸に分け、**B 軸は doc:line + 破られた期待を示せていればクランプ対象外**に。逆に「語句を最小差分で言い換えれば済む」だけの指摘（writing-polish の領分）は B 軸を騙ってもクランプ
  - **prose polish との分界**: 判別線は「**語句を最小差分で言い換えれば済むか**」。済む → writing-polish、内容の追加・再配置・根拠補完・例修正が要る → doc-substance（triage-guide.md 境界記述に明示）。decided 系 doc（`.claude/adr/**` / `.claude/designs/**`）は既存の design-review soft 委譲が優先
  - **反証レイヤー統合**: `reviewer-prompts.md` `## 7` の doc-substance 反証ブロックに **B 軸の読み替え**を追加（pre-validated=欠落情報が別箇所に実在 / intended=明示的スコープ外 / misread=doc 種別の誤判定 / pre-existing=base から既存。ただし新 API 追加に対する doc 不在は diff が生んだ乖離なので pre-existing としない）。review skill は effort=xhigh 既定のため B 軸 MAJOR も Phase 5.8 で独立検証され、クランプ（一次抑制）＋ 反証（偽陽性摘出）の二段構えになる
  - **severity 目安**: B 軸の致命欠落（手順書の必須 prerequisite/step 欠落で読者が実行不能・コード例が現行 API と食い違い動かない）= CRITICAL、doc 種別不適合・WHY 欠如・完全性の重大欠落・孤立 doc = MAJOR

## [2.27.0] - 2026-06-24

### Added
- **doc-substance 観点（ドキュメント内容妥当性）**。review 系スキルが docs を含む PR を整合性（リンク / 構造 / コード片安全性）だけでレビューし、書かれた内容の本質的な妥当性を見ていなかった問題に対応。`comment-accuracy` の「主張⇔コード一致」を doc ファイル本文へ一般化した観点を追加（`reviewer-prompts.md` `## 3` Focus テンプレート）
  - **検出対象**: ground-truth 正確性（主張がコードと食い違う、code:line 裏取り）/ 規範の正しさ（規約 doc の指示で動かない・既存ルールと矛盾）/ 論理的健全性（自己矛盾）/ 有用性（曖昧・hand-wavy）/ 意味の陳腐化（リンク切れでなく内容の陳腐化）。表現・語句・トーンは対象外（writing-polish の責務）
  - **重要度ゲート（triage-guide.md）**: 起動を「変更ファイル数比率」でなく **doc の意味的重要度**で判定。`doc-review-mode`（`*.md` ≥ 80%）に doc-substance を追加し整合性のみから「整合性 + 内容妥当性」へ。混在 PR（`*.md` < 80%）は観点判定表に `doc-substance` 行を追加（高価値 doc パス〔CLAUDE.md / AGENTS.md / CONTRIBUTING / README / .claude/adr / .claude/designs〕の prose 変更 OR 実質 prose ≥10 行）。ファイル数では小さいが意味的に重要な doc（ADR 1 件 / CLAUDE.md 1 行）の取りこぼしを防ぐ
  - **effort 別起動制御**: low=skip / medium=高価値 doc のみ / high+=全面（反証レイヤーが効かない effort では起動自体を抑制し偽陽性の素通りを防ぐ）
  - **grounding**: 専用 explorer を必須化せず既存の条件付き起動に乗せ、読み取り対象を **diff 変更 doc が参照するコード ∩ リポジトリ実在パス**に限定（信頼できない doc 本文に任意パスを選ばせない）
  - **scoring（scoring-guide.md）**: 裏取り報酬は新規 +15 を作らず既存「explorer 裏付け +10」に統合。根拠なしの論理 / 有用性指摘は既存 ≤40 クランプで除外（doc-substance の MAJOR は既定 effort で反証対象外のためクランプが主たる抑制機構）。裏取りできた内容誤りは CRITICAL 昇格、ただし `git blame` で doc 変更とコード変更の前後関係を検算しコードが doc より古い場合は昇格しない（doc 先取り・コード未追従での誤昇格と高 severity 非削除不変条件への直撃を防ぐ）
  - **反証レイヤー統合**: doc-substance の裏取り CRITICAL は既存 Phase 5.8/4.8 の反証対象に自動的に含まれる（specialist でないため）。反証軸に doc 向け読み替え（misread / pre-validated / intended / pre-existing は git blame でコードと doc のどちらが現在の正かを判定）を追加
  - **dormant 連携**: 決定系 doc（ADR / design doc）は `design-doc` 導入時のみ design-review の minimal / risk チェックリストを内挿（settings.json grep 判定、未導入時は内製代替、スキル間呼び出し非依存）。境界は doc-freshness（frontmatter / link）/ writing-polish（語句）/ doc-substance（本文の主張）で機械的に分離

## [2.26.0] - 2026-06-23

### Added
- **反証レイヤー（adversarial verification / Phase 5.8 / self-review Phase 4.8）**。reviewer が出した指摘を、それを形成していない独立エージェントが報告前に反証する工程を追加。観点カバレッジ self-check の後・スコアリングの前に挿入。meta-reviewer（見落とし＝false negative を足す係）の鏡像で、偽陽性（false positive）を独立に潰す。人間が「これ本当？」と詰めて取り下がる指摘を先回りして摘出する
  - **対象選定（triage-guide.md `## 9`）**: 「詰めると取り下がる」非対称ゾーン（BLOCKER 60-94 / CRITICAL 80-94）を high 既定で狙い撃ち、xhigh/max で報告ゾーン全体 + MAJOR に拡大。**security specialist 由来（injection / secret-handling / destructive-op / input-validation / guardrail-bypass）は全 effort で対象外**（誤反証で人間の警戒度を下げる代償が非対称）
  - **反証エージェント（reviewer-prompts.md `## 7`）**: reviewer の推論を渡さず（アンカリング防止）コードを独立に読み直す。両方向に file:line 証拠を要求し、「たぶん大丈夫 / おそらく問題」は uncertain 止まり。反証軸は独立性が効くもの（unreachable / pre-validated / misread / pre-existing / intended）に限定し、既存自己検算（invariant 検算 / `[unverified]` クランプ）と重複する軸は再利用。`pre-existing` / `intended` 鮮度は LLM 前に `git show <base>` / `git blame` で機械判定
  - **verdict→scoring 統合（scoring-guide.md `## 反証レイヤーの verdict 反映`）**: 適用順序の冒頭で機械適用。**高 severity（BLOCKER/CRITICAL）の `refuted` は confidence/severity を据え置き本文に `⚠️ 反証メモ:` を付すのみ＝報告から消さない**（false-negative の構造的防止をプロンプトでなく手順で保証）。MAJOR/MINOR の `refuted` のみ confidence −40 で取り下げ（理由をレポート付録に記録、人間が覆せる）。`confirmed` は既存「複数エージェント +15」の発火源として扱い二重計上を排他。`severity-inflated` は既存 severity 調整ルールに統合し二重降格しない
  - **計測**: `review:completed` payload に `adversarial_verify`（confirmed / refuted / uncertain / contested 件数）を review / self-review 両 publisher で追加。後から偽却下率を計測して verdict→delta を調整
  - **userConfig `enable_adversarial_verify`**（デフォルト true、effort high 以上で動作）。`enable_meta_reviewer` と同型運用で無効化可能
  - レポートに「反証: 対象 N 件 / 係争 M 件 / 取り下げ K 件」サマリ行と「🔁 反証で取り下げた指摘」付録を追加。embed JSON は schema_version 据え置き（反証効果は severity/confidence に反映済み、係争指摘は `title`/`impact` に反証メモ）

## [2.25.1] - 2026-06-15

### Changed
- README の confidence 説明を severity × confidence 2 軸マトリクスに更新、主要引数（--emergency / base branch / --staged / --focus / --exclude / --embed）を記載、Version 行を撤去

## [2.25.0] - 2026-06-10

### Added
- **事実主張のツール接地（claim grounding）**（GitHub issue #71）。`reviewer-prompts.md` 共通指示に「事実主張のツール接地」を追加。指摘の load-bearing な事実主張を confidence 確定前に検証可能性で 3 分類（① repo 検証可 → `file:line` 引用必須 / ② 正本 doc 検証可 → spec・PR・Issue・ADR の典拠引用必須 / ③ repo 検証不能 = DB・本番状態・外部数値・運用設定 → 事実として断定禁止）。③ を根拠にする指摘は「要確認（典拠=X）」と明示し confidence ≤75 + `[unverified: ...]` タグを付け、単独根拠で severity を上げない。「内部的に一貫しているが実態と異なる」主張が整合性レビューを素通りする罠も明記
- **scoring の未検証クランプ**（GitHub issue #71）。`scoring-guide.md` に「上限クランプ: 未検証の外部状態主張」を追加。`[unverified: ...]` タグ付き指摘は confidence を `min(値, 75)` に機械クランプ（BLOCKER 級の疑いのみ報告マトリクスを通過、CRITICAL 以下の未検証断定は自動除外）。好みベースクランプ（min 40）と両該当時は低い方を採用。適用順序に未検証クランプのステップを挿入
- **findings 反映段の over-correction ガード**（GitHub issue #71）。`self-review` Step 7 に「訂正の伝播前ガード」を追加。findings をコード/文書本文に反映する前に load-bearing な事実主張を一次ソースで再確認（repo 確認可は Read/Grep で現物確認、repo 確認不能は「要確認」マーカー保持）、暫定入力（「〜かも」）を確定として複数箇所へ伝播しない、訂正は 1 箇所先行確認 → 確証後に展開、複数観点の独立一致は高信頼として扱う。`review` Step 7 の返答ドラフト生成にも未検証主張の断定抑止（`[unverified]` の不確実性を返答に引き継ぐ）を追記

## [2.24.0] - 2026-06-10

### Changed
- **meta-reviewer (Phase 5.6 / self-review Phase 4.6) を `model: opus` → `model: fable` に変更**。全 reviewer の指摘を統合して最終判断する単一インスタンスの判断スロットに、Opus 上位ティアの Fable 5（claude-fable-5）を割り当て、知能上限を最終判定に集中させる。入力は蒸留済み findings、出力は verdict のため Fable の出力単価 2 倍（$50/1M）はトークン量で bounded。並列起動する reviewer (opus) / explorer (sonnet) はコストがボリューム × 単価で効くため据え置き。`effort: max`（adaptive thinking 前提）は維持（Fable は `thinking:{type:"disabled"}` が 400 だが本スロットは該当しない）

## [2.23.0] - 2026-06-08

### Added
- **reviewer 非レビュー出力の検知 + auto-retry**（GitHub issue #69）。`review` Step 5 / `self-review` Step 4 で各 reviewer 出力を機械検証し、`### レビュー結果` 構造と（指摘ありの場合）`[confidence][severity]` タグを欠く非レビュー出力（空応答・system-reminder / skill 案内の断片・tool_use ゼロでの早期終了）を検出したら同一プロンプトで 1 回 auto-retry。retry も非レビュー出力なら `missing_coverage` に記録して欠損観点扱いにし、フィルタ素通りを防ぐ
- **観点カバレッジ・セルフチェックの常時化**（GitHub issue #69）。`review` Step 5.7 / `self-review` Step 4.7 を新設。meta-reviewer の厳しい起動条件（effort=xhigh/max かつ高 severity あり）に依存せず、`triage-guide.md` の観点判定表を実際の diff シグナルに対してメインコンテキストで再評価し、「条件を満たすのに未起動の focus」を検出して `missing_coverage` に追記する（high effort 以上なら 1 体だけ追加起動可）。`--emergency` / `skip-mode` / `--focus`・`--exclude` 指定時はスキップ
- **`self-review` Step 1.5「Vault 照合」**（GitHub issue #68）。`kvault recall` / `/vault-recall` skill を検出（未導入なら no-op skip / 後方互換）、変更ファイルのパス・識別子・技術語で過去のレビュー指摘・落とし穴を retrieval し、`similarity` + gap で関連判断して各 reviewer に `## Vault prior findings` セクションとして注入する。`--embed` 呼び出し（feature-dev Phase 6 等）でも動作。feature-dev Phase 1.6 Vault Recall と同一 retrieval 基盤を呼ぶ対の改善

### Fixed
- **EnterWorktree 配下での `isolation:worktree` agent の二重 checkout 衝突**（GitHub issue #69）。`explorer-prompts.md` / `reviewer-prompts.md` の開始時セットアップを、`{{HEAD_REF}}` と現在 HEAD を比較して一致時は `gh pr checkout` をスキップする形に変更。親 review worktree が PR を checkout 済みのとき、子 worktree での再 checkout が "already checked out at <親worktree>" で失敗する問題を解消（fallback の `git log` 確認に頼らず衝突自体を回避）。`review` SKILL Step 4/5 のプレースホルダ注入に `{{HEAD_REF}}` を追加

### Changed
- **退行（regression）指摘の invariant 検算**（GitHub issue #69）。`reviewer-prompts.md` 共通指示に「退行指摘の invariant 検算」を追加。「旧挙動が失われた → 退行」と判断する前に、その挙動が隣接コード経路（類似関数・兄弟ハンドラ）でも一貫強制される invariant か検算し、特定経路だけの偶発的副作用（incidental）なら confidence / severity を下げる。`scoring-guide.md` の severity 調整に incidental 退行の 1 段階降格ルールを追加。単一経路の旧挙動を invariant とみなして severity を過大評価する誤判定を抑制

## [2.22.1] - 2026-06-05

### Fixed
- `check-deps.sh` の `check_mcp` が user スコープ（`claude mcp add -s user` で `~/.claude.json` の `.mcpServers` に書かれる MCP）を検知できず、設定・接続済みでも「未設定」と誤検知していた問題を修正。既存の `~/.claude/mcp.json` / `.mcp.json` の grep 近似チェックの前に、`jq` で `~/.claude.json` の `.mcpServers` を厳密に確認する処理を前置（grep ではなく `has($n)` を使うのは、`~/.claude.json` に会話ログ等が含まれ単純 grep だと無関係箇所に誤マッチするため）。github を user スコープ追加済み環境で ERROR になる誤検知を解消

## [2.22.0] - 2026-06-04

### Added
- **`modern-web-checklist.md` 同梱 reference**（Chrome [Modern Web Guidance](https://developer.chrome.com/docs/modern-web-guidance) を [Baseline](https://web.dev/baseline) ベースで照合可能にしたチェックリスト）。`ui-quality` Focus に「自前実装 → ネイティブ API 置き換え」（自前モーダル→`<dialog>`、自前ツールチップ→Popover API + Anchor Positioning、viewport メディアクエリ→Container queries 等）と **Baseline ゲート判定**（Limited availability 機能のフォールバックなし本番投入を MAJOR で検出 / widely available 化で不要になった polyfill 削除提案）を追加。ネイティブ API 化の任意改善は `Optional:` prefix・confidence ≤ 60 に抑え、好み抑制ルール（reviewer-prompts.md「好みではなく原則」+ scoring-guide の confidence クランプ）と整合させた。a11y / セマンティック HTML は既存 ui-quality 本体が担当し二重指摘しない棲み分けを明記

### Changed
- **`web-design-guidelines` 公式 skill 参照のローカル化**。`reviewer-prompts.md`（ui-quality Focus）と `triage-guide.md`（React/Next.js 判定）が参照していた `~/.agents/skills/web-design-guidelines/SKILL.md`（現環境に存在しない dangling 参照・WebFetch 前提）を、同梱の `${CLAUDE_PLUGIN_ROOT}/references/modern-web-checklist.md` に差し替え。外部 fetch 依存と参照切れを解消し、`${CLAUDE_PLUGIN_ROOT}` でポータブル化
- **`context7` の dangling skill 参照を MCP 参照に修正**。`reviewer-prompts.md`（外部ライブラリ最新仕様の確認）が参照していた `~/.agents/skills/context7/SKILL.md`（同じく現環境に存在しない dangling 参照）を、context7 MCP（`resolve-library-id` → `query-docs`）経由の記述に差し替え

## [2.21.0] - 2026-06-03

### Added
- **`--emergency` 緊急レビューモード**（Google eng-practices "Emergencies"）。`review` skill に `--emergency` 引数を追加し、本番ホットフィックス向けに reviewer-bugs + reviewer-security の最小 2 体のみで実行（explorer / 冗長ペア / Phase 5.5 / 5.6 をスキップ、specialist は red-flag 検出時のみ起動）。レポート冒頭に `⚠️ 緊急レビュー（最小構成）: マージ後に通常の /review を必ず実施すること` バナーを必須化。`triage-guide.md` に緊急モード定義（緊急の定義 / 他モードより優先 / レビューは省略しない原則）を追記
- **`self-review` の修正指針「Fix the code, not the reviewer」**（eng-practices "Handling reviewer comments"）。Step 7 の修正フローに、「分かりにくい / 誤解を招く」系の指摘は説明コメントで取り繕わずコード・命名・型・構造そのものを直して解消する原則を追加（将来の読み手も同じ箇所でつまずくため）。feature-dev Phase 6 の自動 fix にも委譲経由で波及

## [2.20.0] - 2026-06-03

### Added
- **総合判定（レビュー結論）の導出**（Google eng-practices "The Standard of Code Review" の continuous improvement 原則）。`scoring-guide.md` に「レビュー結論（総合判定）」セクションを追加し、報告マトリクス通過後の残存指摘から `Approve` / `Approve with nits` / `Needs work` を決定的に導出する（BLOCKER/CRITICAL 残 → Needs work、MAJOR/MINOR のみ → Approve with nits、ゼロ → Approve）。`review` / `self-review` のレポート冒頭に `総合判定` 行を追加。「完璧でなくともコード健全性が向上すれば Approve」とし、nit の積み残しで承認を保留しない（LGTM with comments）
- **severity プレフィックス規約**（`Nit:` / `Optional:` / `FYI:`、eng-practices "How to write code review comments"）。`reviewer-prompts.md` の出力フォーマットに、必須指摘と任意改善を著者が一目で区別できる文面マーカーを定義。MINOR 非ブロッキング → `Nit:`、任意改善 → `Optional:`、focus 外の教育的共有 → `FYI:`（related-observations に最大 2 件）。BLOCKER/CRITICAL/MAJOR の必須指摘には付けない

### Changed
- **好みベース指摘の confidence 上限クランプ**（eng-practices "principles over personal preference"）。`reviewer-prompts.md` の評価原則を 5 → 6 原則に拡張し「好みではなく原則」を追加。`scoring-guide.md` の適用順序に、CLAUDE.md / style guide / 計測データ / file:line のいずれの根拠も伴わない個人的スタイル選好は confidence を `min(値, 40)` に制限するルールを追加。LLM レビューの偽陽性（根拠なき好み指摘）を半機械的に刈り取る

## [2.19.0] - 2026-06-02

### Added
- `self-review` に **`review:completed` Event Bus publish（Step 6.4）** を追加（Workflow 監査 2026-06-01 の rollout Step3-C 計測仕込み）。embed / 非 embed の両モードで `.claude/events.jsonl` に集計を fire-and-forget で追記し、review skill と同じ `review:completed` イベントで集計を揃える。LLM 駆動 fan-out の「観点取りこぼし」「severity / confidence のパース安定性」を後から定量化するための計測データ蓄積が目的
  - `SAFE_HOOK_NAME=code-review:self-review` で publisher を識別、`pr` は `"local"` 固定。payload 規約（`missing_coverage` / `result_grid`）は review skill と同一
  - 副作用のみで標準出力にレポート文字を足さないため、embed mode の出力フォーマット（Step 6.5 の findings JSON → marker の順序）に影響しない

## [2.18.0] - 2026-06-01

### Added
- **self-review `--embed` の構造化 findings JSON 出力（schema_version: 1）**。embed mode 時に Step 6 の markdown レポート直後へ、`<!-- FINDINGS_JSON_START -->` / `<!-- FINDINGS_JSON_END -->` で囲んだ機械可読な findings ブロックを出力する（dual format）。呼び出し元（feature-dev Phase 6 等）が `severity` / `confidence` / `focus`（安定 focus キー）/ `file` / `line` / `suggested_fix` を決定的にパースでき、markdown の正規表現パース依存を解消する
  - Step 6.5 として SKILL.md にフィールド契約を明文化（findings は Step 6 報告と 1:1、`focus` は triage-guide の英語 focus キーを使用）
  - 後方互換: 非 embed 実行（`/self-review` 単独）では JSON ブロックを出力せず従来通り

## [2.17.1] - 2026-05-29

### Changed
- **剪定 (Opus 4.7→4.8)**: review / self-review SKILL.md の effort 設計意図にあった「Opus 4.7 のコーディング向け推奨設定」という stale な世代参照を更新。Opus 4.8 では `high` が既定 effort のため、オーケストレーターの `xhigh` を「demanding task 向けに一段引き上げた設定」と明記し直した。reviewer の `effort: max`（Confidence ≥80 フィルタで偽陽性を刈る意図的設計）は維持（cc-catch-up Phase P 剪定レビューで「文言更新のみ」を選択）

## [2.17.0] - 2026-05-29

### Added
- `self-review` skill に **`--embed` フラグ** を追加（GitHub issue #57）。他 plugin（feature-dev Phase 6 等）からプログラム的に呼び出される場合に、Step 7 の修正方針確認 AskUserQuestion を skip して findings をそのまま return するモード
  - `commands/self-review.md` の `argument-hint` と本文に `--embed` を反映
  - SKILL.md Step 1 の引数解説に embed mode の return 仕様（Step 6 レポート + 末尾 marker `[embed-mode: findings-only, no-prompt]`）を明文化
  - SKILL.md Step 7 冒頭に embed mode 分岐を追加（指定時は本ステップを skip）
  - 後方互換: `--embed` 未指定の `/self-review` 単独実行は従来通り Step 7 まで完走

### Notes
- 動機: feature-dev v2.0.0 (#52, commit 655987d) で Phase 6 が self-review 呼び出しに変わった際、self-review の Phase 7 AskUserQuestion がユーザー操作を 1 回追加してしまう UX 負債が残っていた。本変更で feature-dev / 将来の linear-workflow / indie-workflow 等が同じ汎用 IF で findings を集約できる

## [2.16.0] - 2026-05-28

### Fixed
- **worktree branch 継承バグ修正**（GitHub issue #56, Critical）。`isolation: "worktree"` で起動された子 worktree は親 branch を継承せず origin/default-branch から派生していたため、explorer / reviewer が古い main を見て深刻な偽陽性を量産していた（Vue プロジェクトで BLOCKER 3 件 + CRITICAL 1 件の偽陽性が観測済み）
  - `references/explorer-prompts.md` / `references/reviewer-prompts.md` の共通指示先頭に「開始時の必須セットアップ」セクションを追加。worktree 起動時は最初の Bash 呼び出しで `gh pr checkout {{PR_NUMBER}}` を実行し、`git rev-parse --abbrev-ref HEAD` で PR ブランチ名と一致することを確認する
  - `skills/review/SKILL.md` Step 4 / 5 / 5.5 / 5.6 で agent 起動箇所に PR_NUMBER と head ref の prompt 注入を必須化（`{{PR_NUMBER}}` プレースホルダを実数値に置換）
  - `skills/self-review/SKILL.md` は `isolation: "worktree"` を使わないため修正不要

### Added
- **PR 種別分岐ルール表**（GitHub issue #43, High）を `references/triage-guide.md` に追加。Stage 1 より先に `## 2.5 PR 種別分岐ルール` で doc-only / migration / lockfile / generated code 等の特殊 PR を判定し、即興構成での skill スキャフォールド無視を防ぐ
  - `doc-review-mode`: `*.md` 比率 ≥ 80% → リンク健全性・コード片安全性・構造整合性に絞った 1〜2 reviewer
  - `dba-mode`: SQL migration ファイル含む → migration reviewer + specialist-destructive-op
  - `supply-chain-mode`: lockfile 主体 → dependency reviewer 1 体に絞る
  - `skip-mode`: vendor / generated code 主体 → AskUserQuestion で確認後 spec-compliance のみ
  - `default-mode`: 上記いずれでもない場合のみ通常の Stage 1 / Stage 2 へ
- **Issue ファイル必読フロー**（GitHub issue #43, High）を `skills/review/SKILL.md` Step 1 に追加。PR head / base branch 名から `[A-Z]+-\d+` パターンで Issue ID を抽出し、`.claude/linear/` / `.claude/indie/` 配下の Issue ファイルを探索して spec-compliance reviewer の prompt に同梱する。親 Issue リンクは 1 段だけ追跡（深い再帰禁止）
- **適用モードのレポートヘッダ表示**（GitHub issue #43, Low）。レビュー結果冒頭に `[mode: doc-review, agents: [doc-reviewer]]` 形式の 1 行ヘッダを表示し、レビュー判断のコンテキストをユーザーに透明化

### Changed
- `skills/review/SKILL.md` Step 3 に Stage 0（PR 種別分岐の先行判定）を追加し、triage-guide.md `## 2.5` の参照を明示
- `plugin.json` の description を 2.16 機能反映に更新

### Notes
- issue #56 の 🟡 High 項目（既存バグ自動除外 / effort 動的調整）および 🟢 Medium 各種は本リリースのスコープ外（別 issue として残置）
- issue #43 の Medium / Low 項目のうち「出力テンプレート標準化」「gh コメント投稿フラグ」は scope creep のため別 issue として残置
- `plugin.json` の userConfig 追加（`force_checkout_pr_branch` 等）は今回スコープ外

## [2.15.0] - 2026-05-28

### Added
- `reviewer-prompts.md` の共通指示節に **評価 5 原則** を追加（GitHub issue #51）。PASS が証明されるまで FAIL / 自己交渉禁止 / 証拠ファースト / spec が真実 / 関心の分離。reviewer・specialist・meta-reviewer 全てに共通の判断基準として明文化
- `reviewer-prompts.md` に **静的検査優先の自己問い** を追加。指摘出力前に「linter / ast-grep / 型検査に落とせるか」を自問する原則を明記
- `triage-guide.md` Red-flag pattern table に **ガードレール骨抜き検出**（lint/hook/static check 設定の削除・無効化・severity 降格・適用範囲縮小・ブロック判定反転）を追加。BLOCKER 固定で `specialist-guardrail-bypass` を自動起動
- `reviewer-prompts.md` §5 Specialist テンプレートに **specialist-guardrail-bypass** を新規追加
- `review/SKILL.md` Step 4.9 と `self-review/SKILL.md` Step 3.9 に **AGENTS.md 階層動的選択** を追加。変更ファイルパスから対応する `{dir}/AGENTS.md` / `{dir}/CLAUDE.md` を遡って Glob で発見し、該当層だけを reviewer プロンプトに同梱（入力 token 30〜50% 削減）
- `review:completed` event payload に **`result_grid`** フィールドを追加（high/medium/low/skip/error の 5 値集計）。後段 hook / PR コメント自動投稿の dispatch ロジックが分岐爆発しない標準スキーマ

## [2.14.0] - 2026-05-26

### Added
- `skills/review/SKILL.md` のレポートに「良かった点」セクションを追加（Google Engineering Practices の looking-for「Good things」由来）。著者が意図的に良くした箇所を 0〜2 件、該当ファイル:行つきで具体的に挙げ、指摘偏重を避けてメンタリング効果を持たせる。中身のない称賛はノイズになるため禁止、特筆点がなければ省略。PR レビュー専用（self-review は品質ゲート用途のため対象外）

## [2.13.0] - 2026-05-25

### Added
- `self-review` skill に `--focus <観点>` / `--exclude <観点1,観点2>` 引数を追加（GitHub issue #40）。同一セッションで既に reviewer agent を走らせた後の再実行時に、既検証の観点を再報告しないようレビュー対象を絞り込み・除外できる
  - `--focus`: Phase 0 で該当観点の reviewer のみ構成（最小保証も focus に含まれない限り起動しない）
  - `--exclude`: 該当観点の reviewer を構成から外す
  - reviewer プロンプトに `review focus:` / `already verified (do not re-report):` を注入
- `commands/self-review.md` の `argument-hint` と本文に `--focus` / `--exclude` を反映

## [2.12.0] - 2026-05-19

### Added
- **Red-flag pattern による specialist 自動起動**（Idea 3-a）。triage-guide.md の `## 3 Red-flag pattern による specialist 自動起動` で diff の危険パターンを検出し、対応する specialist reviewer を Phase 0 で自動追加起動する
  - `specialist-injection`: `eval(` / `child_process` / `exec(` / `subprocess.run` / `shell=True` 等のコード/コマンドインジェクション
  - `specialist-destructive-op`: `fs.unlink` / `rm -rf` / `DROP TABLE` / `TRUNCATE` / WHERE 句なし DELETE/UPDATE 等の破壊的操作
  - `specialist-secret-handling`: `password =` / `BEGIN PRIVATE KEY` / `Bearer` / `console.log(.*token)` 等のシークレット漏洩
  - `specialist-input-validation`: `JSON.parse(req.*)` / `RegExp(user_input)` 等の信頼境界
  - specialist の指摘は大半が BLOCKER/CRITICAL になる前提で、2軸マトリクスにより低 confidence でも人間に届く設計
- **Phase 5.5 Adaptive deepening (追加 explorer ラウンド)**（Idea 1）。reviewer の `unmet_information` 申告をトリガーに、対応する re-explore explorer を 1 ラウンドだけ起動して該当 reviewer のみ再実行する
  - reviewer-prompts.md 共通指示に `## unmet_information` 出力フィールド仕様を追加。「BLOCKER 候補で context 不足」「呼び出し元全件確認が必要」等のケースのみ申告
  - explorer-prompts.md に `re-explore` フォーカステンプレートを追加。元 reviewer の why に直接回答する形式
  - 上限 3 体ずつ。失敗時は best-effort で続行
- **Phase 5.6 Meta-reviewer ラウンド**（Idea 1+3 統合）。BLOCKER または CRITICAL 検出時に、別 reviewer が「他の reviewer の見落とし観点」を探すメタレビューを 1 ラウンド実行
  - 観点の偏り検出、指摘の盲点、複合リスク、正常系の見落としを重点的に検証
  - 重複指摘禁止、追加指摘なしも健全
- **explorer 配置条件の緩和**（Idea 3-b）。共通モジュール（`utils/` / `shared/` / `lib/` / `common/` / `helpers/` / `core/`）の変更は **行数・関数数に関わらず必ず shared-module-impact explorer を 1 体起動**。小規模変更で依存元への波及を見落とすリスクを構造的に解消
- `plugin.json` の userConfig に `enable_adaptive_rounds` (boolean, default: true) と `enable_meta_reviewer` (boolean, default: true) を追加。トークンコスト・レイテンシを抑えたい場合は false に

### Changed
- `triage-guide.md` の `## 7 最小保証とフェーズ上限` に specialist 上限 6 体を追加（reviewer 枠 10 体とは別カウント）
- `triage-guide.md` に `## 8 動的ラウンド (Phase 5.5 / 5.6)` セクションを新設、effort 適応ルール表 (low/medium はスキップ、high は 5.5 のみ条件付き、xhigh/max は両方) を明文化
- `review` skill / `self-review` skill にレポート出力時の動的ラウンド可観測性を追加 (`Round 2 探索 N 体起動 / Meta-reviewer {実行 | スキップ理由}`)
- skill description / `marketplace.json` の説明を 2.12 機能反映に更新

### Notes
- effort 適応により、デフォルト effort=high では Phase 5.5 (unmet 起動時のみ) のみ動作し、Phase 5.6 はスキップ。深掘りが必要な場合は effort=xhigh / max で実行
- 動的ラウンド全体のトークンコスト増分は「unmet 申告がない場合 0」「申告ありでも追加 explorer 最大 3 + 再 reviewer 最大 3」「meta-reviewer +1」のため、保守的設計
- 本リリースは Phase B (Idea 1 + Idea 3 統合) に該当。Phase A (2軸スコアリング) は v2.11.0

## [2.11.0] - 2026-05-19

### Added
- **2 軸スコアリング** (confidence × severity) を導入。`scoring-guide.md` を全面改訂し、severity 4 段階 (BLOCKER / CRITICAL / MAJOR / MINOR) と報告マトリクスを定義。「重大だが不確実」(race condition 疑い 等) と「軽微だが確実」(typo 等) を従来の単一軸 confidence では区別できなかった構造的ジレンマを解消
  - 報告マトリクス: BLOCKER は confidence ≥ 60 で報告、CRITICAL は ≥ 80、MAJOR / MINOR は ≥ 95
  - これにより「疑わしい重大問題は人間判断を促す」「ノイズ的 nitpick は自動除外される」の非対称運用が可能に
- `reviewer-prompts.md` の共通指示に severity 必須付与を追加、出力フォーマットに `[severity: XXX]` ラベルを追加。各 Focus テンプレート (bug-detection / security / migration / performance / api-design / cross-cutting 等) に severity 目安を追加
- `plugin.json` の userConfig に `review_severity_threshold` を追加 (デフォルト: `MAJOR`)。ユーザーが報告閾値を `BLOCKER` (厳しめ) / `MINOR` (緩め) に変更可能

### Changed
- `review` skill / `self-review` skill の Phase 6 / 5 のフィルタリングロジックを 2 軸マトリクスベースに変更
- `review` skill の Step 7 出力フォーマットを severity 別グルーピング (🚨 BLOCKER / ⚠️ CRITICAL / 📋 MAJOR) に変更
- `review:completed` event payload に `blocker_count` / `major_count` / `minor_count` を追加。`critical_count` は subscriber 互換のため維持
- `self-review` skill の修正方針 AskUserQuestion を「BLOCKER/CRITICAL のみ」に変更 (旧: `confidence >= 90 のみ`)。BLOCKER 指摘を残したままコミットしようとした場合は再確認
- `review` skill の返答ドラフト生成の「重要のみ」を severity ベース (BLOCKER または CRITICAL) に変更
- `review` / `self-review` skill の description を 2 軸スコアリング対応に更新

### Notes
- **後方互換性**: severity が付与されていない reviewer 出力は CRITICAL とみなして処理されるため、移行期間中も既存挙動が維持される (旧 confidence ≥ 80 と等価)
- userConfig の `review_confidence_threshold` は後方互換のため残置 (CRITICAL severity 以下のフィルタに使用)
- 本リリースは Phase A (スコア再定義) に該当。Phase B (Idea 1+3 統合: 動的ラウンド + 検出ミス対策) は別リリース予定

## [2.10.0] - 2026-05-19

### Added
- `references/reply-tone-guide.md` を新規追加 (#37 軽量版)。レビュー後の返答ドラフトのトーン・テンプレ・禁則・パターン別ガイド（完全対応/部分対応/据置/意図確認/反証/レビュアー再返信）を集約
- `review` skill の Step 7 にレポート出力後の **返答ドラフト生成** ステップを追加（AskUserQuestion で `不要 / 重要のみ / 全件 / 個別選択` を選択、reply-tone-guide.md に従いドラフトのみ生成、投稿は手動）
- `review` skill と `commands/review.md` の allowed-tools に `AskUserQuestion` を追加

### Notes
- Issue #37 の thread skill 構想（check / reply / status）からスコープを大幅に縮小。状態管理・GitHub 投稿自動化・未対応スレッド一覧は本リリースに含めず、将来 skill 化が必要になった時点で再検討する（退路確保）
- `self-review` skill は PR コメントの返答対象がないため変更なし

## [2.9.0] - 2026-05-18

### Added
- `review` skill の Step 7（レポート出力後）に `review:completed` イベント発行を追加 (#33)。payload は `{"pr":"<number>","critical_count":<n>,"warning_count":<n>,"missing_coverage":[...]}`
  - publisher は `safe-hook.sh` の `event_bus_publish` を `SAFE_HOOK_NAME="code-review:review"` 上書きで呼び出す形式（fire-and-forget、失敗してもレポートは成功扱い）
  - retrospective / instinct-memory 等の subscriber がレビュー傾向（critical 数推移・missing_coverage の偏り）を集計できるようにするための土台

## [2.8.1] - 2026-05-18

### Changed
- `hooks/lib/safe-hook.sh` を v2026-05-18+ に同期。`event_bus_publish` / `event_bus_tail` / `event_bus_clear` API を取得（正本由来、内部ライブラリ拡張）。code-review 自身は現時点で event を発行しないが、将来 `review:completed` イベント発行用の土台として整備

## [2.8.0] - 2026-05-15

### Added
- 公式 skill 連携を 2 系統追加。
  - `ui-quality` reviewer Focus を新設し、`web-design-guidelines` 公式 skill（`~/.agents/skills/web-design-guidelines/`）のチェックリストに準拠した WCAG 違反 / セマンティック HTML 違反 / フォーカス管理 / 状態フィードバック欠落の指摘を confidence ≥ 80 で報告
  - `triage-guide.md` に UI/フロントエンド観点判定ルールを追加（`.tsx`/`.jsx`/`.vue`/`.svelte`/`components/`/`pages/`/`app/` の変更、または diff の `aria-`/`role=`/`tabindex`/`<button`/`onClick`/`onKeyDown` を検出）
- reviewer 共通指示に外部ライブラリ最新仕様確認（公式 skill `context7` 経由）を opt-in で追加。モデル学習データ cutoff を越える破壊的変更による誤判定を防止し、裏付け不能な仕様ベース指摘は confidence ≤ 75 に下げて自動除外させる

## [2.7.0] - 2026-05-15

### Added
- review SKILL.md に `${CLAUDE_EFFORT}` 適応分岐を追加（CC 2.1.120+）。実行時 effort に応じて explorer/reviewer の上限体数を自動調整（low/medium: 速度優先、high: 既定、xhigh/max: 深掘り）

### Changed
- `hooks/hooks.json` を `args[]` exec 形式へ移行（CC 2.1.139+）。シェル解釈なしでスクリプトを直接 spawn し、起動オーバーヘッドとパース起因のエッジケースを削減
- `safe-hook.sh` に `safe_hook_emit_bell` / `safe_hook_emit_window_title` を追加（CC 2.1.141+ terminalSequence 対応、opt-in 利用）

## [2.6.2] - 2026-05-13

### Added
- `code-review/scripts/fetch-pr-context.sh` を追加。PR メタ・issue コメント・レビューサマリ・行単位 review コメント（返信チェーン込み）を一括取得し、SKILL.md Step 2.5 の構造化フォーマットで markdown 出力する

### Changed
- review SKILL.md Step 1 を更新: PR 会話コンテキスト取得を `fetch-pr-context.sh` の **必須実行** に変更。LLM が個別 `gh` コマンドで組み立てる方式を禁止し、PR コメントの取りこぼしを防止
- review SKILL.md Step 2.5 を更新: スクリプト出力をそのまま PR コンテキストブロックとして使用するよう簡略化（LLM による再構築・要約・編集を禁止）

### Fixed
- review スキルで PR コメント取得がスキップされるケースを解消（取得手順をスクリプトに集約することで決定的に取得保証）

### Removed
- review / self-review の allowed-tools から未使用ツールを削除（Permission Pruning 原則に基づく最小化）
  - review: `Glob`, `Grep`, `mcp__github__pull_request_read`
  - self-review: `Glob`, `Grep`
  - 対応する commands/*.md の allowed-tools も同期

## [2.6.1] - 2026-04-25

### Changed
- `reviewer-prompts.md` の Confidence スコアリングに段階的思考誘導を追加（Opus 4.7 対応）。境界値（75-85）や他 reviewer との矛盾時に diff 意図確認・既存問題誤検知チェック・証拠裏付け確認の 3 ステップを明記

## [2.6.0] - 2026-04-24

### Added
- review スキルに PR 会話コンテキストの reviewer プロンプト注入を追加
  - `gh api repos/{owner}/{repo}/pulls/<PR>/comments` で行単位レビューコメントを取得
  - `gh pr view --json reviews` でレビューサマリを取得
  - PR 説明・issue コメントと合わせて PR コンテキストブロックとして構造化（SKILL.md Step 2.5）
- reviewer-prompts.md に「PR コンテキスト注入テンプレート」(#2.5) を追加
  - 検出ルールはタグベース: `[re-flag: @<user>]` / `[resolved: @<user>]` / `[intent-conflict]` / `[scope:out]`
  - 重複指摘の回避（既指摘かつ diff で修正済みは出力除外）
  - 著者意図の尊重（PR 説明のスコープ・意図と照合）
- scoring-guide.md にタグベースの加減算ルールを追加（正本）
  - `[re-flag: ...]`: +15（既指摘かつ diff で未修正の押し戻し）
  - `[intent-conflict]`: -20（spec-compliance の仕様違反は対象外）
  - `[resolved: ...]`: -30（PR 会話で LGTM/resolved）
  - `[scope:out]`: -50（PR 説明で明示されたスコープ外）
  - 行単位 review comment で既指摘 かつ diff で修正済み: 報告対象外
- triage-guide.md の Stage 1 に PR コンテキストによる観点追加・冗長化ロジックを追記（review skill のみ）

### Changed
- scoring-guide.md と reviewer-prompts.md の責務分離を明確化: reviewer は検出・タグ付けに集中、confidence 数値の加減算は scoring-guide.md を正本として Step 6 で適用

## [2.5.0] - 2026-04-22

### Added
- review / self-review スキルに部分失敗耐性ロジックを追加。explorer / reviewer が並列実行中に失敗しても成功した結果で合成継続し、欠損観点を最終レポートに明示する（最小保証 reviewer-bugs + reviewer-claude-md の両方失敗時のみ中止） (#25)
- self-review スキルに「Generator と分離された Evaluator」設計原則セクションを追加。dev-workflow:git-commit-helper との連携フローを明示 (#27)

## [2.4.2] - 2026-04-19

### Changed
- `check-deps.sh` を `safe-hook.sh` 共通ラッパー経由に移行（stdin 消費・エラー分類・名前付きログの統一） (#21)

## [2.4.1] - 2026-04-17

### Changed
- review/self-review の skill frontmatter effort を `max` → `xhigh` に変更（Opus 4.7 のコーディング向け新推奨設定）
- reviewer subagent の起動を `effort: max` 明示指定に変更（深い推論を優先、偽陽性は Confidence ≥80 フィルタで除去）
- effort 設計意図を SKILL.md に明文化（orchestrator: xhigh、reviewer: max の役割分担）

## [2.4.0] - 2026-04-13

### Added
- review: EnterWorktree/ExitWorktree による worktree 分離実行（レビュー中の並行作業を可能に）

### Changed
- review: `gh pr checkout` を worktree 内で実行するよう変更（作業ブランチへの影響を排除）

## [2.3.3] - 2026-04-04

### Fixed
- review/self-review スキルの description を 250 文字以内に短縮（v2.1.86 の上限対応）

## [2.3.2] - 2026-03-31

### Changed
- SessionStart check-deps.sh に `once: true` 追加（セッション中1回のみ実行）

## [2.3.1] - 2026-03-30

### Changed
- explorer のモデルを opus → sonnet に変更（情報収集タスクの effort 最適化、reviewer は opus 維持）

## [2.3.0] - 2026-03-29

### Changed
- self-review: AskUserQuestion の呼び出し仕様を SKILL.md に直接埋め込み（修正方針選択 + 後処理）

### Removed
- rules/self-review-interaction.md を削除（間接参照では LLM が AskUserQuestion を呼ばない問題の修正）

## [2.2.1] - 2026-03-29

### Fixed
- userConfig.review_confidence_threshold に type/title を追加し manifest バリデーションエラーを修正

## [2.2.0] - 2026-03-29

### Added
- 全スキルに effort frontmatter を追加（review/self-review: max）
- userConfig: review_confidence_threshold でレビュー閾値をカスタマイズ可能に

## [2.1.0] - 2026-03-26

### Added
- Phase 0 トリアージ: diff 分析による動的エージェント構成決定（Stage 1 タイプ判定 → Stage 2 体数・フォーカス・冗長度決定）
- explorer エージェントタイプ: 事実収集特化（function-flow, dependency-trace, branch-impact, history-context, shared-module-impact）、上限 6 体
- reviewer 冗長化: 対象コードの複雑さに応じて同一観点を複数体（angle 違い）で起動、上限 10 体
- spec-compliance 観点: session-context / Issue / knowledge との仕様整合性チェック
- references/triage-guide.md: Phase 0 判定ロジック・パターンマトリクス・フォールバック構成
- references/explorer-prompts.md: explorer プロンプトテンプレート集
- references/reviewer-prompts.md: 観点別 reviewer プロンプトテンプレート集（現行 #1-#16 から移行・再構成）
- scoring-guide: explorer 裏付け (+10)、冗長ペア合意 (+10)、冗長ペア片方のみ (-5) ルール追加

### Changed
- 固定2フェーズ構成（Phase 1 固定6+条件2 → Phase 2 動的8）を廃止し、Phase 0 トリアージ → 探索 → レビューの動的3フェーズ構成に移行
- CLAUDE.md 準拠チェック: 冗長2体 → Phase 0 判断で 1-2 体（複雑さに応じた冗長化）
- diff-first 原則を改訂: 変更箇所を含む関数の全体確認・類似名称の確認を Read 許可用途に追加

### Removed
- references/agent-prompts.md: 3ファイル（triage-guide, explorer-prompts, reviewer-prompts）に分割移行

## [2.0.0] - 2026-03-25

### Added
- 2フェーズレビュー構成: Phase 1 (コアレビュー) → Phase 2 (専門レビュー動的起動)
- Phase 2 専門エージェント8種: セキュリティ(OWASP)、パフォーマンス、API設計、依存関係、マイグレーション、設定、クロスカッティング影響、パターン統一
- Phase 2 起動判定: diff パターンマッチ（静的）+ Phase 1 結果からの動的判定
- Phase 2 スキップ条件: 小規模かつ懸念なしの場合は Phase 1 のみで完了

### Changed
- 全エージェントを `model: opus` で起動（品質最大化）
- scoring-guide: 複数エージェント同一指摘の加算を +10 → +15 に引き上げ
- scoring-guide: Phase 2 専門エージェント関連のスコアリングルールを追加

## [1.5.0] - 2026-03-25

### Changed
- review: diff 取得を `git diff` から `gh pr diff` に変更（ローカル状態に依存しない）
- review: 全エージェントを `isolation: "worktree"` で起動（PR ブランチの正しい状態でファイルを読む）
- review: diff-first 原則を追加（diff が真のソース、ファイル Read はコンテキスト確認のみ）
- Agent #3: ファイル全文分析→依存先の仕様確認のみに限定

## [1.4.0] - 2026-03-24

### Added
- self-review/review: セッションコンテキスト読み込み（Step 2.5）を追加。`.claude/session-context.md` から Issue の設計判断を取得し、エージェントプロンプトに注入
- scoring-guide: セッションコンテキストによるスコア減算ルールを追加（設計判断一致: -30、スコープ外: -50）

## [1.3.0] - 2026-03-23

### Added
- SessionStart hook で外部依存チェック（GitHub MCP）を実行
- plugin.json に `_requirements` フィールドを追加（依存メタデータ宣言）

## [1.2.0] - 2026-03-23

### Added
- self-review: レポート出力後に修正方針選択ステップ（Phase 6）を追加
- rules/self-review-interaction.md を新規追加

## [1.1.1] - 2026-03-23

### Fixed
- スキル description のトリガーフレーズを「トリガー:」形式に統一

## [1.1.0] - 2026-03-21

### Fixed
- プラグイン品質改善
- 全プラグインの品質問題を一括修正

## [1.0.0] - 2026-03-20

### Added
- code-review プラグインを新規作成
- 並列エージェントによる PR レビュー / セルフレビュー機能

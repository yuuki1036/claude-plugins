# Changelog

All notable changes to feature-dev plugin will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.36.5] - 2027-01-02

### Changed

- Phase 6 / 7 が参照する code-review の説明が変わったので、中身を確かめて参照を更新した。手順は変わらない（GitHub issue #895）

## [2.36.4] - 2027-01-02

### Changed

- `references/review-loop.md` と Phase 6 / 6.9 / 7 が参照する code-review の説明が変わったので、中身を確かめて参照を更新した。見直していない修正の確認で push が止まった後に見直す回は、未追跡のファイルを先に `git add` する（GitHub issue #868）

## [2.36.3] - 2027-01-02

### Fixed

- レビューの指摘を自動で直すとき、修正案に「未確認」と書かれた規約の文書を読まずに当てていた。当てる前に該当箇所を読み、読めなければ未確認のまま直したことを報告に出す（GitHub issue #869）

## [2.36.2] - 2027-01-01

### Changed

- Phase 7 の読み合わせの説明を、code-review の新しい進み方（精読をすべて確かめ、3 件を目安に解説する）に合わせた（GitHub issue #855）

## [2.36.1] - 2027-01-01

### Changed

- code-review の self-review の Step 1 に、回し直しの上限に達した回を始める前に止める分岐が加わった（GitHub issue #860）。Step 1 を要約している `references/review-loop.md` と Phase 6 / 6.9 / 7 の SSoT pin を打ち直した。`--embed` で呼ぶ回は止まらないので、要約と手順は変わらない

## [2.36.0] - 2027-01-01

### Added

- Phase 7 の読み合わせで読み順ガイドを表示するか（`show_guide`）を、マシンごとの設定ファイル `~/.config/yuuki1036-claude-plugins/defaults.json` でも決められるようにした。リポジトリの設定があれば、そちらを優先する。どちらにも無ければ、これまでどおり聞く（GitHub issue #853）

### Changed

- 表示するかを設定で決めた回に、従った設定ファイルのパスを示すようにした（GitHub issue #853）

### Fixed

- BOM 付きの UTF-8 で保存した設定ファイルの `show_guide` を読めるようにした（GitHub issue #853）
- 環境変数 `GIT_DIR` がある環境で、worktree からメインのチェックアウトの `show_guide` を読めなかったのを直した（GitHub issue #853）
- 環境変数 `GIT_DIR` がある環境で、サブディレクトリから読むと、作業ツリーの `show_guide` を読めなかったのを直した（GitHub issue #853）

## [2.35.3] - 2026-12-31

### Changed

- トリアージの観点から `vercel-best-practices` を外した。architect に渡す中身がどこにも定義されておらず、指定しても効いていなかった。React / Next.js の最新の仕様は、これまでどおり Phase 4 の `Library Docs:` で渡す

### Fixed

- 利用者が `spec=<path>` で渡した spec を、Phase 1.4 で確認なしに書き換えないようにした。重大な指摘は Phase 3 で利用者に聞き、直し方を選んでもらってから spec を直す。feature-dev がその回に生成した spec は、これまでどおり聞かずに直す
- spec に残った重大な指摘を、最後の Phase 7 ではなく Phase 3 で利用者に伝えるようにした。その後も spec に残るものは、architect が推測で埋めないように Phase 4 で別のブロックとして渡す
- Phase 6 の自動修正と一括修正、Phase 7 の 2 回目の self-review と doc-sync が、Phase 3 での利用者の回答に反する修正や、渡された spec の書き換えを、確認なしに入れないようにした
- worktree を使う回に、設計の間に書いた spec と design doc を worktree へ写すようにした。写さないと、Phase 3 で利用者が選んだ spec の修正が実装とコミットに入らなかった
- Phase 6 の一括修正で、一部だけ直した指摘を「直した」に数えず、残した所と理由を添えて出すようにした
- `spec=<path>` を渡した回に Phase 1.4〜3 を飛ばすように読める箇所を直した。bdd-spec が無効でも、渡された spec は採用する（評価できなかったことを伝える）
- README の code-architect のセクションと出力の一覧を、実際の定義に合わせた
- `review-snapshot.sh check` が、macOS の en_US.UTF-8 で日本語名の未追跡ファイルを少なく数えていたのを直した

## [2.35.1] - 2026-12-30

### Changed

- 読み合わせの説明を、review-guide の新しい進み方（聞くことが無い精読では止まらずに解説を続ける）に合わせた（GitHub issue #826）

### Fixed

- Phase 7 の読み合わせの締めの説明に、正本とのずれを検知する SSoT pin を足した（GitHub issue #826）

## [2.35.0] - 2026-12-29

### Changed

- Phase 6.9 で、レビューの後に入った変更を見直すかを利用者に聞かず、差の中身で決めるようにした。結果と理由を 1 行で伝える。静的オラクルも回さずに締めるのは、利用者がそう指示した回だけになる（GitHub issue #824）
- Phase 7 の 2 回目の self-review で直した修正を、push の前に見直すかどうかも、聞かずに決めるようにした。コードの分岐・入出力か、Claude が従う手順書の動きを変えた修正は見直し、テスト・コメント・説明の文書・言い回しだけなら見直さずに push する。規約（CLAUDE.md など）の規則を変えた修正と、テストを弱めた修正も見直す（GitHub issue #824）

## [2.34.0] - 2026-12-29

### Added

- Phase 7 の読み合わせの前に出る「読み順ガイドを表示するか」の質問を、リポジトリの `.claude/review-guide.json` の `show_guide` で省けるようにした。`false` なら表示せず、`true` なら表示して進み、設定に従ったことを 1 行で示す。設定が無い回と読めない回は、これまでどおり聞く。会話での指示は設定より優先し、読み合わせの工程は変わらない（GitHub issue #820）

## [2.33.29] - 2026-12-27

### Fixed

- 実行時の effort を、起動時に Bash の `printenv CLAUDE_EFFORT` で 1 回取って控え、agent の体数とループの上限に同じ値を使うようにした。これまでの本文の変数は展開されず、値が渡っていなかった。空のときは `medium` として扱う。承認を待たずに進むかは、控えた値と判定の直前に取った値の両方が `medium` かで決め、どちらかが空なら今までどおり止まる。効いていなかった frontmatter の `effort: high` は外した（GitHub issue #631）

## [2.33.28] - 2026-12-27

### Changed

- 文書整合（`doc-sync`）が見なかった挙動の件数を、次の一手と Issue の更新履歴に添える。`doc-sync` が照合する挙動を 10 件までに固定したので、全件を確かめた結果と読まれないようにした（GitHub issue #631）

## [2.33.27] - 2026-12-27

### Changed

- code-review の self-review の Step 1 で `--focus` / `--exclude` の語彙の説明が変わったのに合わせて、review-loop と Phase 6・6.9・7 の SSoT pin を打ち直した。本文の要約は変わらない（GitHub issue #718）

## [2.33.25] - 2026-12-25

### Changed

- 自動修正の対象から外れる指摘の説明を、code-review の変更に合わせた（GitHub issue #709）。`[読み戻し]` の CRITICAL も、confidence が 90 に届かなければ外れる

## [2.33.24] - 2026-12-25

### Changed

- code-review の self-review が、書いた値を読む側が同じ値に読み戻せるかを確かめるようになった（GitHub issue #709）。Phase 6 の構成の説明・再レビューの費用に、値を書いた回もコメント整合の reviewer が起動することを足した。`[読み戻し]` の CRITICAL は、両側の行と値が変わる入力がそろえば自動修正の対象に入る。Phase 6 の手順は変わらない

## [2.33.23] - 2026-12-25

### Changed

- code-review の self-review に規約整合の reviewer（CLAUDE.md が指す規約の文書と diff の照合）が加わった（GitHub issue #774）。Phase 6 の構成の説明・再レビューの費用・`--focus` を付けない理由に足し、`CRITICAL` の閾値で外れる指摘の説明に規約整合を加え、self-review の Step 1・6 を要約している箇所の SSoT pin を打ち直した。Phase 6 の手順は変わらない

## [2.33.21] - 2026-12-24

### Fixed

- worktree の後片付けを self-review の最終ステップに委ねる説明を外した。self-review はフローの途中では worktree の削除を提案しない（GitHub issue #715）。`feature:implemented` の `files_changed` を base との分岐点から数えるようにした。コミットの後に publish すると 0 になっていた

## [2.33.20] - 2026-12-23

### Changed

- code-review の self-review の Step 1 に、スクリプトが失敗した回のコメント推敲の記録の書き方が加わった（GitHub issue #717）。Step 1 を要約している `references/review-loop.md` と Phase 6 / 6.9 / 7 の SSoT pin を打ち直した。要約の中身は変わらない

## [2.33.19] - 2026-12-22

### Changed

- code-review の self-review が、前回一部だけ直した指摘の残りを出すようになった（GitHub issue #755）。それを要約している `references/review-loop.md` と Phase 6 / 6.9 / 7 の SSoT pin を打ち直した。要約の中身は変わらない

## [2.33.18] - 2026-12-22

### Changed

- code-review の self-review の Step 1 にある出力の節の一覧に、`## rules-unreadable` が加わった（GitHub issue #756）。Step 1 を要約している `references/review-loop.md` と Phase 6 / 6.9 / 7 の SSoT pin を打ち直した。要約の中身は変わらない

## [2.33.17] - 2026-12-22

### Fixed

- 手順書どうしの食い違い 2 か所を直した（GitHub issue #760）
  - Phase 1.4 で重大な指摘が直しきれずに残った回だけ、行き先が Phase 4 になっていて、Phase 1.5〜3 を飛ばすと読めた。ほかの回と同じく Phase 1.5 へ進む。残った指摘は今までどおり Phase 7 のサマリに出す
  - トリアージガイドは architect に context7 での仕様の確認を許可していたが、architect は Glob・Grep・Read しか持たず、呼べなかった。Phase 4 で architect を起動する前にメインコンテキストがまとめて引き、要点を `Library Docs:` として渡す手順にした（案の作り直しと Phase 5 の `delta-proposal` にも同じ要点を渡す）。社内のパッケージは名前が外部に送られるので引かない。context7 が無い環境では飛ばして進む。確かめられなかった仕様は Phase 4 の提示と Phase 7 の申し送りに出す。context7 は任意の依存として `_requirements` に宣言した。agent の tools には足していない（MCP の tool 名は利用者の設定で変わるため）

## [2.33.16] - 2026-12-20

### Fixed

- 実行時に読む SKILL.md・references が、このプラグインの開発 repo にしか無い CLAUDE.md の節を出典として名前で引いていた。別の repo では引いた先が無いので、出典の名前を消した（GitHub issue #726）。同じ repo の文書でしか定義していない「Clearwing 原則」という呼び名も、「コスト×精度の原則」に改めた。

## [2.33.15] - 2026-12-20

### Changed

- code-review の self-review の Step 1 が指す規約の置き場が変わった（GitHub issue #694）。Step 1 を要約している `references/review-loop.md` と Phase 6 / 6.9 / 7 の SSoT pin を打ち直した。要約の中身は変わらない

## [2.33.14] - 2026-12-19

### Fixed

- G-V ループで行番号の無い指摘が見えにくかった 2 つを直した（GitHub issue #708。2026-12-19 決定）。行の無い指摘は今までどおり deferred に回し、止めはしない
  - 組み込みのレビューが言い回しを変えて出し直すと、同じ指摘が deferred に積み増される。`gv-loop.py summary` が行の無い deferred をファイルと観点ごとに数えた `deferred_group` の行を出し、Phase 6 の Step 4 はその単位でまとめて見せる
  - ループで直した指摘が line 0 で出直しても、regression ではなく deferred に紛れていた。行の無い対象のうち、前の回に直した対象とファイル・観点が同じものを regression の候補として記録する（直す前から同じ要旨で deferred に出ていた指摘は候補にしない。言い換えて出し直された指摘は候補に入りうる）。summary と review が `regression_candidate` の行に直した対象を添えて出し、上限の回に続けるかを聞くときと Step 4 は候補を目立たせる。要旨の一致は求めない（言い換えられた要旨は一字一句の比較では拾えない。止めないので、別の指摘が候補に入っても見比べる手間が増えるだけで済む）

## [2.33.13] - 2026-12-19

### Changed

- code-review の self-review の Step 1 で、`--focus` / `--exclude` の語彙の説明を今の構成（`reviewer_plan.py` の `FOCUS_KEYS`）に直した。それに合わせて、review-loop と Phase 6・6.9・7 の SSoT pin を打ち直した。本文の要約は変わらない（GitHub issue #712）

## [2.33.12] - 2026-12-19

### Fixed

- Phase 5.5 の Step 3 に、ui-verify の `UI_VERIFY_*` の 5 行を受けたらターンを終えず、同じターンで Step 4 へ進むことを書いた（GitHub issue #697）。2026-12-17 に、UI に影響しない変更で ui-verify が早期終了の 5 行を返したところでターンが終わり、Phase 6（self-review）へ進まなかった（観測 1 回）。README の Phase 5.5 の Step 3 と、dev-workflow の ui-verify 側にも同じことを書いた。手動確認（Step 3 の 3.）に当たる回はそちらへ進み、利用者の結果を待つためにターンを終えてよい

## [2.33.11] - 2026-12-18

### Changed

- Phase 6・triage-guide・review-loop・README の self-review の構成の記述に、コードとコメントの食い違いを見る comment-accuracy の reviewer（コメント整合）を足した（code-review の self-review に戻したため / GitHub issue #701）

## [2.33.10] - 2026-12-18

### Fixed

- Phase 6 の G-V ループが、行番号の無い auto-fix 対象（self-review が組み込みの important を `line: 0` で渡す）で `gv-loop.py review` を exit 2 で止めないようにした（GitHub issue #703）。行の無い対象は、初回を含むどの回もループと regression の判定に入れず `deferred` に回す。同じファイル・観点の行の無い対象どうしは、要旨が同じときだけ同じ指摘とみなす（別の指摘で前の回の deferred を捨てず、Phase 6.9 に渡す前回の対象でも 1 件に潰さない。要旨が空なら別の指摘とみなす）。`line` が無い・`null`・空文字・1 未満の対象を行の無い対象として扱う（fingerprint は `file:0:focus` に揃える。Phase 6.9 に渡す前回の対象も同じ）。`review` は、`"12-14"` のように整数として読めない `line` をこれまでどおり exit 2 で止め、真偽値の `line` も exit 2 で止めるようにした（これまでは `true` が 1 行目の対象になっていた）。Phase 6.9 に渡す前回の対象は、どちらも行の無い指摘として受ける（真偽値はこれまで 1 行目の指摘になっていた）。同じ要旨でも、片方だけ行の無い指摘どうしは別の指摘とみなす（行番号付きの deferred を残す）。行の無い対象を初回に回したときも、進み具合の通知にその件数を出す
- Phase 6 Step 4 が、`reason=deferred` 以外で止まった回（`regression` / `budget` / `manual` / `builtin-failed`）の deferred を提示せず、利用者に聞かないまま残していたのを直した（GitHub issue #703）。Step 3 が走った回は、どの分岐でも deferred が 1 件以上あれば、その分岐で提示する対象と並べて同じ選択肢で聞く。Phase 7 のサマリも、終了理由によらず deferred の fingerprint を目立たせる

## [2.33.9] - 2026-12-18

### Fixed

- Phase 6 の G-V ループが、self-review の組み込みのレビューが失敗した回（FINDINGS_JSON の `missing_coverage` に `builtin-review`）を、対象 0 件だからといって `success` と読まないようにした（GitHub issue #691）。`gv-loop.py review` は対象の有無・regression・上限より先に判定し、`reason=builtin-failed` で止める。remaining には、その回の対象と、直前の回で直したが組み込みで確かめていない対象（修正で動いた行へ写す）を入れ、後者は review では `target` ではなく `unverified` の行で出す。Step 4 は（手動修正 / Phase 6 をやり直す / 受け入れて続行 / abandon）を聞き、Step 3 を飛ばした回も同じに扱う。Phase 6.9 の回し直しでは `save` せず差を未レビューのまま残し、Phase 7 は「組み込みのレビューが失敗（未検査）」と出す

### Changed

- Phase 6・6.7・6.9・7、`references/review-loop.md`・`references/triage-guide.md`・README・SKILL.md の self-review の説明を、組み込みの `/code-review` を中核にした今の構成に合わせた。triage・観点別の reviewer・反証・skeptic・meta-reviewer・重複レビューの質問の記述を外した。code-review の `triage-guide.md` の 6.5 への SSoT pin も外した。本文がその節を要約しなくなったため
- G-V ループの往復の上限（effort ごとの値）は変えず、上限が往復の回数に掛かること、1 回の再レビューの費用（組み込みの `/code-review high` が 1 回、平均約 1.2 USD）、上限の目的（修正が次の指摘を生む連鎖を止める）を `references/review-loop.md` に書いた。組み込みの important は写し替えで CRITICAL / 90 になり、self-review が Issue の典拠で外した・下げたものを除いてループに入る

## [2.33.8] - 2026-12-17

### Changed

- code-review の self-review の Step 1 と Step 6 を指す SSoT pin を打ち直した（GitHub issue #691 で self-review の中核を組み込みの `/code-review` に置き換えた）。引数・**範囲** 行・定型・FINDINGS_JSON の約束は変わっていないので本文は変えていない。言い換えの見直しは feature-dev 側の次の変更で行う

## [2.33.7] - 2026-12-11

### Changed

- Phase 5.5 と Phase 7 の、ui-verify の verify モード (f)（呼び出し元への結果）を指す SSoT pin を打ち直した。ui-verify の基盤が chrome-devtools になり `UI_VERIFY_BROWSER=` の値に `chrome-devtools(isolated)` が増えたが、分岐に使う `none` / `unselected` の意味は変わらないので本文は変えていない（GitHub issue #684）

## [2.33.6] - 2026-12-11

### Fixed

- Phase 6.7 で、`## コメント推敲提案` が無い回も comment-polish を `--embed` 単独で呼ぶように戻した（GitHub issue #670。#661 で外した呼び出し）。Phase 6.9 の回し直しでも同じく呼ぶようにした。comment-polish が未コミットの変更を読むようになったので、その run で足したコメントも精査の対象に入る。Phase 7 の「この run のコメントは未精査」の注記もやめた。comment-polish は未追跡のファイルを読まないため、未追跡のファイルがある回は、Phase 7 にそのファイル名と「未追跡のファイルのコメントは未精査」を書く
- Phase 6.7・6.9 がコメント推敲の提案を comment-polish に渡す一時ファイルを、使い終わったら消すようにした（GitHub issue #671）。パスを決める `path` と消す `clear` は新しい `scripts/polish-findings-file.sh` が持つ（`exploration-file.sh` と同じ形）。ファイル名は code-review の self-review の作業ファイルと分けた。以前は消す手順が無く、未追跡のファイルとして Phase 6.9 の差と Phase 7 のコミットに入りうる状態だった

## [2.33.5] - 2026-12-11

### Changed

- self-review の reviewer 体数と動的層が実行時 effort に連動するという記述を、code-review の変更（GitHub issue #655）に合わせて直した。体数は規模帯と固定の上限で決まり、meta-reviewer は BLOCKER/CRITICAL が 1 件以上の回に起動し、Round 2 は起動しない（SKILL.md・references/triage-guide.md・phase-6.md）。code-review の pin 先が変わったので、pin も打ち直した

## [2.33.4] - 2026-12-10

### Fixed

- Phase 6.9 の self-review の回し直しで、手順に無かった 3 つの場面の扱いを決めた（GitHub issue #661）。回し直しの self-review が失敗した回は `save` せず（記録し直すと、レビューを通っていない差が次の `check` から消える）、回数だけ足して問いに戻る。2 回目以降の回し直しでは、それまでの回し直しで直した指摘も前回の対象として `prior-findings` に古い回から順に渡す（`prior-findings` は呼ぶたびにファイルを書き直すので、足さないと前の回の分が消える）。回し直しで出た `## コメント推敲提案` は、Phase 6.7 と同じ手順で適用する。回し直しの指摘への修正で足したコメントは、`--embed` 単独の comment-polish が commit 済みの差しか読まないので精査できない。Phase 7 の「コメント精査」の行に未精査として残す。同じ理由で、Phase 6.7 もブロックが無い回は comment-polish を呼ばない（`--embed` 単独で呼んでも未コミットの変更が見えず、「精査対象のコメント変更なし」で終わって精査したように見えていた）。ブロックに入らないコメント（Fix Mode と Step 4 の一括修正で足したものを含む）は Phase 7 に未精査として残す。あわせて Phase 7 の申し送りの「動作確認」に Phase 6.9 の回し直しで入れた修正を、「コメント精査」に回し直しで適用した件数と未精査の注記を、「レビュー後の変更」に回し直しの self-review が失敗した回数を足した。review-loop.md は `loop=unavailable` を「self-review が失敗した回と同じ扱い」としていたが、Phase 6 Step 4 では `low` effort と同じ「Step 3 が skip」の分岐に入るので、その分岐を指すように直した。README も合わせた

## [2.33.3] - 2026-12-10

### Fixed

- Phase 6 で、self-review が報告した `CRITICAL && confidence < 90`・`MAJOR`・`MINOR` の指摘が、直されないまま Phase 6.7 へ進んでいた（GitHub issue #658）。G-V ループの後の Step 4 で、self-review を直接起動した回の Step 7 と同じく、これらを聞かずにまとめて直すようにした。付録・コメント推敲提案・`[persisting]` / `[deferred]` の行は対象外。Step 3 を skip した回（`low` effort / `loop=unavailable`）は、4. で提示するものを BLOCKER と `CRITICAL && confidence ≥ 90` に絞り、`CRITICAL && confidence < 90` も聞かずに直す（`low` は Phase 6.9 で self-review を回し直さない）。直し方が 1 つに決まらない指摘だけを 1 問ずつ聞く。直した件数は `一括修正:` の行で Step 4 と Phase 7 の申し送りに出す。修正は Phase 6.9 が差分として拾い、直した指摘を前回の対象として self-review に渡す。Phase 6.9 で self-review を回し直した回も同じく直し（4. は Step 3 を skip した回の分岐に従う）、`save` は修正の前に置く。review-loop.md・triage-guide.md の表と README も合わせた

## [2.33.2] - 2026-12-09

### Changed

- code-review の triage-guide.md `### 6.5` と self-review の step-1.md「1.」（`--since` と `--rereview` の回は規模キャップを掛けず、skeptic を起動する / GitHub issue #638）の変更に合わせて、Phase 6・6.9・7 と review-loop.md の SSoT pin を打ち直した。review-loop.md の `--rereview` の説明に、code-review 側の挙動の変化を 1 文足した

## [2.33.1] - 2026-12-09

### Changed

- `scripts/session-context.sh` の frontmatter を書き換えるループで、範囲の判定（`0 < i < end`）を 1 行に分け、そこに理由つきの `# mutation-ok:` の印を置いた（GitHub issue #625）。`0 < i` を `0 <= i` にしても、`i` が 0 の行は開きの `---` で `work_mode:` にも `last_updated:` にも一致しないので、結果は変わらない。判定を分けたのは、条件の行に印を置くと `and` を `or` にする変異（テストで殺せる）まで外れるため。同じ Issue で生存した残りの変異（frontmatter の無いファイル・`last_updated` を重ねて足す・足さない）には、殺すテストを足した。挙動は変えていない

## [2.33.0] - 2026-12-07

### Added

- **起動したら最初に、作業モードを `.claude/session-context.md` に書くようにした**（GitHub issue #574）。issue-workflow の帯は session-context の `work_mode` を読んで作業モードを出す。issue-workflow の start から起動した回は start が書くが、`/feature-dev` を直接起動した回はどこにも残らなかった。新しい `scripts/session-context.sh` が書く。今のブランチの session-context があれば `work_mode` と `last_updated` だけを書き換え、`issue_id` と本文には触れない。無いとき（別のブランチの session-context しか無いときも）は、`issue_id` の無い最小形（`producer: feature-dev`）を新しく書く。detached HEAD と、`.claude/session-context.md` が gitignore されていない repo では作らない（未追跡のファイルとしてコミットに入るため）。既定ブランチ（origin/HEAD が指すもの。引けなければ main / master）でも新しく作らない。session-context を消す手順は無いので、作ると以後そのブランチで開く別の作業の帯にも feature-dev と出続ける。worktree に移った後（Phase 4.8）にも、もう一度実行する
- hook で書く案は採らなかった。`/feature-dev` の slash 起動は Skill ツールを通らないので、PostToolUse では拾えない

## [2.32.0] - 2026-11-29

### Changed

- **Phase 6.9 の self-review の回し直しに回数の上限を付けた**（GitHub issue #446 / 2026-11-29 決定）。回し直した後の `save` → `check` には上限が無く、回し直しの指摘を直すたびに差分が出て、何度でも回せた。上限は G-V ループの `max_iterations` と同じ表で effort から決め（`low` は 0・`medium` は 1・`high` は 2・`xhigh` と `max` は 3）、達したら「self-review をもう一度回す」を選択肢から外して「静的オラクルだけ回す」を推奨にする。残った変更は Phase 7 のサマリに未レビューとして残る。README も合わせた

## [2.31.1] - 2026-11-29

### Changed

- self-review の Step 7 が修正方針を聞かずに直すようになったことに合わせて、記述を直した（GitHub issue #589）。Phase 6 の `--embed` で skip するもの・Phase 7 の読み合わせの後の self-review で通るもの・README の同じ説明を、Step 7 を指す言い方（「Step 7（指摘の修正と報告）」「Step 7（指摘の修正）」など）に書き直した。消費サイトの SSoT pin を打ち直した。挙動は変えていない

## [2.31.0] - 2026-11-29

### Changed

- 足切りした回の停止点と、8 phase を回す回の Phase 5 の承認は、メインモデルが現行世代の Opus（またはそれより上位）で effort が `medium` の回、止まらずに進むようにした（2026-11-28 決定、2026-11-29 に現行世代の Opus に絞り Phase 5 を含めた / GitHub issue #588）。条件は SKILL.md の「止まらない条件」に 1 か所だけ置き、phase-5.md はそこを指す。止まらない回も、足切りしたこと・変更方針（Phase 5 は設計の引き継ぎ要約）は今どおり出し、モデル切り替えの案内だけを出さない。Phase 5 では設計の承認も取らず、書き出した要約を「承認した方針」として扱う（実装中に方針を変えるときは今どおり止まる）。effort は Bash の `printenv CLAUDE_EFFORT` で取る（SKILL.md と phase ファイルは Read で読むので、本文の effort の変数は展開されない）

## [2.30.3] - 2026-11-28

### Changed

- code-review の triage-guide.md `### 6.5` が変わった（delta が空の回も、Round 2 の圧縮を plan の `cap_source` で決める / GitHub issue #535）ので、`### 6.5` と、self-review の `step-1.md` の `1.`・`step-6.md` の `6.` を指す SSoT pin を打ち直した。feature-dev の手順は変えていない

## [2.30.2] - 2026-11-28

### Changed

- Phase 5.5（`phase-5.5.md`）と Phase 7（`phase-7.md`。ui-verify の結果の報告）に、dev-workflow の ui-verify の verify.md にある `(f) 呼び出し元への結果` を指す SSoT pin を置いた（GitHub issue #565）。Step 3・Step 4 の `UI_VERIFY_*` の値ごとの扱いを言い換えているのに pin が無く、ui-verify の条件が変わっても確認の範囲に入らなかった。キーと値の綴りは回帰テストが守るが、値ごとの扱いはテストでも pin でも守られていなかった。Phase 2 は code-review の orchestration-guide.md の `## 0` を言い換えているが、pin は置かない（理由は `docs/ssot-pin.md`）

## [2.30.1] - 2026-11-27

### Changed

- **Phase 6 の self-review の内部の動きの参照先を、self-review の SKILL.md から Step ごとのファイル（`skills/self-review/references/step-<番号>.md`）に直した**（GitHub issue #537）。Phase 7 の SSoT pin（code-review の review-guide-format.md「変異テストの提案」）を打ち直した。正本の変更は Step 0 の置き場所の書き方だけで、Phase 7 の手順は変えていない

## [2.30.0] - 2026-11-22

### Changed

- **Phase 7 で、読み合わせの締めが `変異テスト: 提案する` の回は、回すかを聞かずに変異テストを回すようにした**（GitHub issue #444）。提案が出る回はたいてい回すので、毎回の確認が手間になっていた。回し方が宣言の `.claude/mutation-test.sh` でも推測した道具（Stryker / mutmut / cargo-mutants）のコマンドでも同じ（2026-11-22 決定）。回す順序は今どおり、2 回目の self-review か Phase 5.3 を回した回はその後。回す前に理由・回し方・所要の目安を示し、回しているあいだは作業ツリーを編集しない。結果の 4 区分・前後の `git status --porcelain` の突き合わせ・途中で止まったときの扱いは変えていない。結果が `生存 N 件`（N が 1 以上）の回だけ、テストを足すかを聞いてターンを終える（それ以外の結果ではテストを足すかを聞かない。途中で止まった回は今どおり、元に戻したと返されるまで進まない）。`.claude/mutation-test.sh` を置いた repo では、締めが `提案する` の回に変異テストが自動で走る（1 変異ごとにフルスイートを回すので長い）

## [2.29.7] - 2026-11-21

### Changed

- code-review の triage-guide の `### 6.5` に、`--since` で delta が空の回の Round 2 の圧縮の決め方と、`--focus` / `--exclude` と一緒の回は体数に規模キャップを掛けないことを足したのに合わせて、review-loop.md と phase-6 / phase-6.9 / phase-7 の SSoT pin を打ち直した（GitHub issue #515）。feature-dev が要約している観点・体数の規則は変わっていないので、本文は直していない

## [2.29.6] - 2026-11-21

### Changed

- code-review の triage-guide の節の参照を `### 6.x` にそろえたのに合わせて、review-loop.md と phase-6 / phase-6.9 / phase-7 の SSoT pin を打ち直した（GitHub issue #508）。正本の中身は変わっていない

## [2.29.5] - 2026-11-20

### Fixed

- **`code-explorer` に `effort: medium`、`code-architect` に `effort: high` を指定し、Phase 4・Phase 5 の architect の起動で実行時 effort に連動した `effort`（low〜high → `high`、xhigh / max → `xhigh`）を spawn ごとに渡すようにした**（GitHub issue #483）。Claude Code 2.1.317 から、main と別のモデルで動く sub は session の effort を継がず、そのモデルに保存された effort か既定値で動く。main が Opus の日は explorer が、main を Sonnet にした日は architect が、そのモデルに保存された effort か既定値で走っていた。explorer は収集の層なので実行時 effort に連動させず `medium` に固定する（main と同じモデルで動く日も frontmatter が session の effort より優先する）

## [2.29.4] - 2026-11-20

### Fixed

- **`references/phase-7.md` に code-review の review-guide-format.md「回し直すかの判断」の SSoT pin を足した**（GitHub issue #473）。Phase 7 は 2 回目の self-review を回すかの分岐（`次の一手:` が `決定的な検証` の回・`不明（…）` の扱い）でこの節を要約しているが、分けたときに pin を Phase 6.9 のファイルにだけ移していた。正本が変わっても Phase 7 は打ち直しの対象に上がらなかった

## [2.29.3] - 2026-11-19

### Fixed

- **code-review の self-review の Step 1（`### 1`）を指す SSoT pin（`review-loop.md`・`phase-6.md`・`phase-6.9.md`・`phase-7.md`）を打ち直した**（GitHub issue #472）。正本の 1 行が指す場所を review の Step ファイルへ直したため。feature-dev の手順は変えていない

## [2.29.2] - 2026-11-19

### Fixed

- **Phase 7 から、git-commit-helper が doc-sync を回さない条件の書き写しを消した**（GitHub issue #462）。git-commit-helper 側の条件が変わると古いまま残るので、ここでは「コミットの前にもう一度回すかは git-commit-helper の 1.7 が決める」とだけ書く
- **doc-sync を `--base` なしで回した回は、doc-sync が使った base を次の一手に添えるようにした**（GitHub issue #463）

## [2.29.1] - 2026-11-18

### Fixed

- **Phase 7 の文書整合の注記を、git-commit-helper の新しい skip 条件に合わせた**（GitHub issue #450）。git-commit-helper はフローから起動されたことでは doc-sync を飛ばさず、このセッションで回した証拠の行で決める

## [2.29.0] - 2026-11-10

### Added

- **Phase 2 の explorer の結果を作業ファイル `.claude/.feature-dev-exploration.md` に書き、Phase 4 の architect にそのパスを `Exploration results:` として渡すようにした**（GitHub issue #427）。ファイルは focus ごとの重要なファイル（パスと要点）と `missing_coverage` を持つ。architect（`agents/code-architect.md` の "Exploration Results Injection"）は最初にそれを読み、載っていない範囲と `missing_coverage` だけを追加で探す。本文は prompt に貼らない（BDD spec と同じ渡し方）。explorer が 0 体の回は何も渡さない。ファイルは Phase 2 で書く前と、Phase 4 で案が決まり全 architect が返した後に消す。足切りの回は Phase 4 を通らないので、Phase 5 Normal Mode で書き始める前にも消す（残すと未追跡ファイルとして Phase 5.5 の判定とコミットに入りうる。作業ツリーの外に置くと、作業ディレクトリの外への Write・Read が許可で止まりうる）。パスの決定と削除は新しい `scripts/exploration-file.sh`（`path` / `clear`）が持つ。architect がファイルを読めなかったときは、そう書いたうえで standard discovery に戻る。以前は explorer の結果を architect に渡す手順が無く、architect が同じ経路を探し直すか、要約が prompt に入った回だけ使うかが回ごとに揺れていた

## [2.28.4] - 2026-11-09

### Changed

- **code-review の self-review の Step 1・Step 6 への SSoT pin を、分けた Step ファイル（`skills/self-review/references/step-1.md`・`step-6.md`）へ向け直した**（GitHub issue #426。挙動の変更なし）

## [2.28.3] - 2026-11-09

### Changed

- **SKILL.md の本文を phase ごとに `skills/feature-dev/references/phase-<番号>.md` へ分けた**（GitHub issue #426）。SKILL.md（93 KB → 約 14 KB）は Read 1 回で読み切れる大きさになり、全 phase に効く節（適用範囲・原則）と、phase の並び・入口の条件・「入ったら最初に Read する」の 1 行だけを持つ。各 phase ファイルは末尾の「次は」で次の phase を指す。以前は SKILL.md が Read 1 回では Phase 5.3 の手前で切れ、続きを読まずに進めた回は Phase 6.9 と 7 を飛ばした（#350）。上限・phase の鎖・どこからも Read されない references/ の md は、repo の検査（`validate_plugin_quality.py` の split-skill）が error で守る。command の「`offset` / `limit` で分けて読む」指示は、phase ごとに Read する指示に置き換えた

### Fixed

- **本文の「次へ」が、後から足した phase を飛ばしていた 3 か所を直した**: Phase 4.5 で design-doc が無効なときの行き先（Phase 5 → 4.8）、Phase 6 Step 4 の `success`（Phase 7 → 6.7）、Phase 6.7 で comment-polish の呼び出しに失敗したとき（Phase 7 → 6.9）
- **Phase 5 Fix Mode の戻り先を入口で分けた**: Phase 5.3 の赤から来た回は 5.3 のゲートを再実行する。以前は Fix Mode の節が G-V ループからの入口だけを書き、常に Phase 6 Step 3 へ戻ると読めたため、Phase 5.3 の「直して再実行」と食い違っていた。あわせて Phase 5.3 の「承知の上で進む」とオラクル不在の出口も、緑の行き先（Phase 6.7・6.9・7 から回し直した回はその phase の次）へそろえた。緑以外で進んだ回（判定不能・打ち切り・オラクル無し・赤のまま進行・low skip）の記録は Step 3 の 1 か所で定め、申し送りに「静的オラクルは緑」と書くのは緑だった回に限った。`low` effort の skip は初回に限り、回し直す回は skip しない

## [2.28.2] - 2026-11-08

### Fixed

- **check-deps.sh の他プラグインの有効判定を、同梱の `scripts/plugin-enabled.sh` に寄せた**（GitHub issue #423）。`false` で無効化したものを導入済みと誤らず、project / local の settings だけで有効化したものを未導入と鳴らさない。WARN は無効化の場合の有効化も案内する

## [2.28.1] - 2026-11-07

### Changed

- **code-review の self-review SKILL.md「1.」への SSoT pin を打ち直した**（GitHub issue #388）。正本の変更は語彙外の値だけの `--focus` の扱いで、feature-dev は `--focus` を渡さないので本文は変えていない

## [2.28.0] - 2026-11-07

### Added

- **Phase 7 で、コミットの前に issue-workflow の doc-sync を回すようにした**（2026-11-07 決定）。issue-workflow が有効なときだけ回し、更新が要る文書とコメントは doc-sync が承認なしで直す。直したら Phase 5.3 をもう一度回し、Issue ファイルを読んだ回は更新履歴に `doc-sync: <結果>` を残す（issue-maintain が completed にするときに回し直さない）

## [2.27.8] - 2026-11-06

### Changed

- **self-review の SKILL.md「6.」への SSoT pin を打ち直した**（挙動の変更なし）。code-review が spec-compliance の照合元に repo の仕様書を足し（GitHub issue #352）、「6.」のレポートの「仕様整合」の行に仕様書の件数が入った。feature-dev が要約している「範囲」の行は変わっていないので、Phase 6 の本文はそのまま

## [2.27.7] - 2026-11-06

### Changed

- **「適用範囲」の足切りを、情報が揃っているかではなく開発の規模で決めるようにした**（GitHub issue #375）。複数レイヤー（DB・API・UI・URL など）にまたがる・数ファイル・数十行を超える（見積もりが大きい）・新しい部品やモジュールを作る場合は、足切りの項目（「既存 spec / 設計書どおりに書くだけ」「レビュー指摘の反映・リファクタのみ」を含む）に当たっていても Phase 1〜4.8 を回す。規模の条件は「逆に」の文の 1 か所にまとめ、全項目に掛ける。以前は spec と決定が揃っていれば、複数レイヤーにまたがる実装でも「書くだけ」と判断され、既存パターンの調査と設計を飛ばしえた。README には条件を写さず、規模の小さいものに限ることと SKILL.md の節への参照だけを書いた。足切りの後も検証を通す規定（GitHub issue #319）は変えていない

## [2.27.6] - 2026-11-05

### Changed

- **self-review の SKILL.md「1.」「6.」への SSoT pin を打ち直した**（挙動の変更なし）。code-review が reviewer の構成を `plan-reviewers.sh` で決めるようにし（GitHub issue #351）、「1.」の `--spec` とコンテキスト収集の段落、「6.」のレポートの「実効上限」「仕様整合」の写し元が変わった。feature-dev が要約している `--since` / `--prior-findings` の効き方と「範囲」の行は変わっていないので、Phase 6 の本文はそのまま

## [2.27.5] - 2026-11-03

### Fixed

- **SKILL.md を Read の `offset` / `limit` で Phase 7 の末尾まで読むよう、command・SKILL.md の冒頭・Phase 5 の末尾に書いた**（GitHub issue #350）。SKILL.md は約 90KB あり、Read 1 回では Phase 5.3 の手前で切れる。続きを読まずに進めた回は、Phase 6 の self-review を手順を通さずに呼び、Phase 6.7 を self-review の Step 7 で代わりに済ませ、Phase 6.9 と Phase 7（読み合わせ）を飛ばしてコミットの確認を出した。code-review の self-review / review の command と同じ対策（GitHub issue #250）

## [2.27.4] - 2026-11-02

### Changed

- **self-review の SKILL.md「1.」への SSoT pin を打ち直した**（挙動の変更なし）。code-review が 1.4 の重複検出に `--skill` を足し、修正の後の回し直し（中身が変わった回）では確認を出さなくなった。Phase 7 の「1.4 で聞かれたら続行でよい」の注記は、Phase 7 の回し直しではもう出ない旨を添えて残す（別の skill の記録と一致したときには出る）

## [2.27.3] - 2026-10-31

### Changed

- **Phase 2 / 4 / 5（Fix Mode）の agent 起動から `run_in_background: false` の指示を外し、全 agent の結果が届くまで先へ進まないと
  書いた**（GitHub issue #347）。CC 2.1.302 から Agent は常に background で走り、指定は効かない

## [2.27.2] - 2026-10-29

### Changed

- **Phase 7 の読み合わせの説明を、review-guide の今の締めに合わせた**。締めでは持ち越した確認に加えて、精読の外の点の対応可否も 1 問ずつ聞く（code-review 2.164.2）。あわせて、review-guide-format.md の「回し直すかの判断」への SSoT pin を打ち直した（条件 2 に締めの修正を含めた変更。feature-dev が読むのは `次の一手:` の先頭の語だけなので、手順は変わらない）

## [2.27.1] - 2026-10-28

### Changed

- **self-review の SKILL.md「1.」「6.」への SSoT pin を打ち直した**（挙動の変更なし）。code-review が決定系 doc の design-review 委譲（GitHub issue #334）を足して正本の節が変わったが、委譲は `--embed` の回には起動せず、Step 3.2 の再レビューの引数・範囲の行・`--since` の効き方は変わっていない

## [2.27.0] - 2026-10-27

### Changed

- **Phase 7 の読み合わせ（`code-review:review-guide --walkthrough`）を必須にした。利用者に聞くのはガイドを表示するかだけ**。
  精読を選び、レビュー観点に答え、直せるものを直す工程がコードの質を上げるので、ガイドを読まない回にも通す。
  「表示しない」を選んだ回は `--hide-guide` を付けて同じ工程を表示せずに通し、締めだけを受け取る。読み合わせで入った修正を 2 回目の self-review に通す流れはどちらも同じ。
  従来のサマリは code-review が無効か、呼び出しが失敗した回だけになった

## [2.26.2] - 2026-10-26

### Changed

- `gv-loop.py` の前回の対象のファイルを消す行（`unlink(missing_ok=True)`）は等価変異なので、理由つきの `# mutation-ok` を付けた。挙動は変わらない（GitHub issue #317）。前回の対象の行番号 1 を残すテストも足した

## [2.26.1] - 2026-10-25

### Fixed

- **適用範囲で足切りした回も、実装の後の検証を通すようにした**（GitHub issue #319）。足切りで飛ばすのは設計までの phase（Phase 1〜4.8）だけで、
  実装の後は Phase 5.3（静的オラクル）→ 5.5 → 6（self-review）→ 6.7 → 6.9 → 7 を 8 phase の回と同じ手順で通す。
  停止点の返信を受けたら、残りの検証を TodoWrite に積む。以前は停止点の後に実装へ移るところで手順が終わり、self-review を通らないまま
  コミットの確認に入った
- **足切りの停止点で、足切りしたことと通す検証を明示する**。起動のされ方（`/feature-dev`・issue-workflow の start で選ばれた回）によらず
  足切りしてよいが、8 phase で回したければ返信で選び直せると添える。Phase 7 の申し送りにも足切りした旨を出す
- **承認した方針を実装中に変えるときは、書き換える前に止まる**。承認した手段が効かない・別の手段に替える・方針の外のファイルや挙動まで
  広げるときは、理由と新しい案を示して確かめ直す。規定は Phase 5 Normal Mode の 4. に置き、足切りの停止点の承認にも 8 phase の Phase 5 の承認にも効く。
  足切りの回の Fix Mode は architect の delta-proposal を起動せず（基準にする設計が無い）、別の手段が要るなら同じく止まる

## [2.26.0] - 2026-10-24

### Added

- **`gv-loop.py review` が fix / ask の回に `since=<直前の修正の前の tree>` と `prior_findings=<path>` を出す**（GitHub issue #313）。
  置き場所は自分専用の一時ディレクトリに限る（symlink・他人の持ち物・グループや他人が読み書きできる dir には書かず、ファイルは 0600。
  書けない回は理由を WARN に出して `since=unavailable`）。ループを止めたときに消す
- **`gv-loop.py prior-findings [--with-loop]`**: Phase 6.9 の再レビューに渡す前回の対象を書く（Step 4 で直すと決めた指摘と、
  今回の run で Step 3 が走った回はループの deferred / remaining。状態は作業ツリーに残り続けるので、`--with-loop` なしでは読まない）。
  行の無い指摘も受け、使えない項目は WARN を出して捨てる
- **`review-snapshot.sh check` に `untracked_files=`**（未追跡の変更は self-review の対象外なので、Phase 7 に未レビューとして残す）

### Changed

- **G-V ループの再レビューを delta に絞った**（GitHub issue #313）。再レビューには `--focus` / `--exclude` を付けず、
  `gv-loop.py review` が出す `since=<直前の修正の前の tree>` と `prior_findings=<全回の対象の JSON>` を `--since` / `--prior-findings` で渡す。
  self-review は delta を主に見て、観点と体数を delta で選び直す（code-review の `--since` 対応版と合わせて更新する。
  旧版の code-review は引数を知らないので diff 全体をフル構成で見直し、Step 4 にその旨を出す）
- **`gv-loop.py`**: `target` に `focus` を持たせた。`deferred` を回をまたいで残し、直前の修正で動いた行へ写してから
  今回の対象と突き合わせる（delta を主に見る再レビューは前の回の deferred を出し直さないので、上書きすると `success` で止まりえた）。
  同じ指摘とみなすのは、写した後の行が同じか、行が近くて要旨も同じとき（近いだけでは別の指摘で deferred を捨てる）。修正がファイルごと消した deferred は落とす。
  `regression` は前の回すべての対象を、その後の修正で動いた行へ写して突き合わせる（再レビューには全回の対象を渡すので、後の修正が先の修正を戻した回も止める）。
  再レビューの `--spec` は target の観点によらず `BDD_SPEC_PATH` があれば渡す
- **Phase 6 Step 4** は初回と各回の再レビューのレポートを合わせて読む。**Phase 6.7** は再レビューが走った回は diff 全体を精査する
- **Phase 6.9** の「self-review をもう一度回す」は、記録した tree を `--since` で、`gv-loop.py prior-findings` が書いた前回の対象を
  `--prior-findings` で渡す（書けなければどちらも付けない）。変わったファイルがすべて未追跡の回は self-review を推奨にしない。
  Phase 6.7 / 6.9 は、今回の run で Step 3 が走った回だけループの状態を読む

### Fixed

- `gv-loop.py` は `"focus": null` を空のキーにする（`None` という観点名になっていた）。`file` に改行などの制御文字がある指摘は止める
  （1 行 1 項目の出力に偽の `since=` / `prior_findings=` 行を差し込めた）。観点の空白は潰す
- `review-snapshot.sh` は index の種を mtime ごと写す（`cp -p`）。コピーで mtime が今になると git の racy の判定が効かず、
  同じ秒に同じサイズへ書き換えたファイルを「変わっていない」と読んで、古い中身の tree を作っていた
- `review-snapshot.sh check` は rename を両側に分けて数える（`changed_files` と `untracked_files` の単位がずれ、`mv` した回を「全部未追跡」と読ませていた）

## [2.25.0] - 2026-10-23

### Added

- **Phase 6 の G-V ループの判断を `scripts/gv-loop.py` に移した**（GitHub issue #310）。
  ループの状態を手書きの JSON（`/tmp/feature-dev-loop-state.json`）で持つのをやめ、作業ツリーごとの git dir に置いた。
  `init` でループの起点を記録し、`review` が self-review の findings から auto-fix 対象を選び、regression / budget を判定して `action=fix|ask|stop` を出す。
  Step 4 と Phase 7 は `summary` で集計を読む
- **2 回目以降は、ループの起点からの差分（delta）の近くにある対象だけでループを続ける**。
  delta の外の対象は `deferred` として Step 4 に回し、ループを延ばさない。
  再レビューは diff 全体を見直すので、修正と関係ない箇所の新しい指摘でループが延び、収束しなかった
- **Fix Mode が対象外まで直した分を数える**。前回の修正のうち、どの対象の行の近くにも掛からない hunk を「範囲外の変更」として数え、Step 4 と Phase 7 に場所を並べる（止めはしない）。
  Fix Mode の文面にも、対象外の指摘（MAJOR / MINOR・CRITICAL < 90・deferred）は近くにあっても直さないと明記した。
  実測では各回で対象外まで直し（34 件・17 件）、その修正が次のレビューの新しい指摘になっていた
- 2 回目以降で上限の回は、続けるかを利用者に聞く。各回の前に出す `🔄 Iteration` の 1 行は `gv-loop.py` が作り、2 回目以降は前回の範囲外の変更と delta の外へ回した件数が付く
- `review-snapshot.sh` に、記録せずに tree だけを出す `tree` を足した（`gv-loop.py` が使う）

### Changed

- delta の近さ（5 行）と範囲外の判定（対象の行から 10 行）は実測で決めた値ではない。外れたときの影響は、指摘が Step 4 に回る・範囲外の件数が増減するだけで、指摘は失われない

## [2.24.1] - 2026-10-21

### Changed

- Phase 7 の変異テストの手順が依る正本（code-review の review-guide-format.md「変異テストの提案」）の SSoT pin を打ち直した。
  正本の変更は PR モードの `<ref>` を PR head から求める点で、review-guide の内側で閉じ、Phase 7 の手順は変わらない

## [2.24.0] - 2026-10-21

### Added

- **Phase 7 の読み合わせの締めにある `変異テスト:` の行を読むようにした**（GitHub issue #307）。
  `提案する` の回だけ、理由・回し方・所要の目安を示して回すかを通常のメッセージで聞き、承認されたときだけ background で回す。
  結果は 生存 N 件 / 一部未実行 / 未計測 / 判定不能 の 4 区分で報告し、途中で止まった回は元に戻るまで次の一手へ進まない。
  回す前と後の `git status --porcelain` を突き合わせ、増えたファイルはコミットに混ぜない。
  この手順には正本（code-review の review-guide-format.md「変異テストの提案」）への SSoT pin を張った

### Changed

- **Phase 5.5 は、動作確認を行うかを聞かなくなった**（GitHub issue #306）。
  dev-workflow が有効なら、REQUIRED の回も OPTIONAL の回も `dev-workflow:ui-verify` を `verify --caller=feature-dev` で呼ぶ（UI に影響するかは ui-verify が判定する）。
  architect の smoke target は `--targets`、runtime-sensitive に当たった pattern は `--require` で渡し、最後の `UI_VERIFY_*` の行で分岐する。
  使える基盤が無かった回（`UI_VERIFY_BROWSER=none`）は画面に影響する変更として手動確認を頼み、基盤を選ぶ前に止まった回（`unselected`）は頼み直さない
- Phase 7 の申し送りに動作確認の項目を足した（skipped / blocked の理由・fail を承知で進めた回・手動確認待ち・未カバー）。
  動作確認の後に画面のファイルが変わっていれば「動作確認を通していない」と次の一手に添える
- code-architect と smoke-test.md の OPTIONAL の文言を、Phase 5.5 を skip する根拠として読まれない書き方に直した

### Fixed

- **Phase 5.5 の runtime-sensitive の判定（references/smoke-test.md の Step 1）が、未追跡の新規ファイルを見ていなかった**。
  Phase 5 は `git add` しないので、新しく作ったファイルで足した DB client や middleware が OPTIONAL に落ちていた。
  `git ls-files --others --exclude-standard` のファイルの名前と中身も照合する（toplevel から列挙する）

## [2.23.2] - 2026-10-19

### Fixed

- **Phase 7 の次の一手（コミット → PR）に従うと、dev-workflow の skill を通さずにコミット・PR を作る回があった**。
  dev-workflow が有効なら、コミットは `dev-workflow:git-commit-helper`、PR は `dev-workflow:pr-creator` を skill として
  直接起動する（command の `dev-workflow:commit` / `dev-workflow:pr` を経由しない）。従来のサマリの回も同じ

## [2.23.1] - 2026-10-19

### Changed

- **Phase 1.3 / 1.4 の BDD spec 連携で、利用者に聞かず自動で判定するようにした**（セッションの停止を減らすため）。BDD を使わない repo が大半なのに、bdd-spec が有効なだけで毎回「BDD spec を生成しますか？」を聞いて止まっていた。Phase 1.3 は既定を skip とし、(A) この repo に `features/*/spec.md` か `features/all_spec.md` がある、かつ (B) 利用者から観察できる振る舞いの追加・変更で `role` / `want` を聞かずに書き出せる、の両方を満たすときだけ `bdd-spec:create-spec` を呼ぶ。判定結果は 1 行で報告する。Phase 1.4 は 🔴 critical が出たら聞かずに spec を直して 1 回だけ再評価し、残っても止めずに Phase 7 のサマリへ「BDD spec の未解消指摘」として回す。`spec=<path>` を渡した回の扱いは変えていない

## [2.23.0] - 2026-10-19

### Added

- **Phase 6.9 に「静的オラクルだけ回す」を足し、推奨を差の中身で決めるようにした**（GitHub issue #304）。これまでは差が
  あれば常に「self-review をもう一度回す（推奨）」で、Phase 6.7 のコメント適用だけの回も回し直しを勧めていた。
  `scripts/review-snapshot.sh diff`（新設。`check` と同じ 2 つの tree の patch を出す。未追跡の新規ファイルも入る）で
  中身を読み、どれも実行時の挙動を変えないなら「静的オラクルだけ回す」、分岐・状態・入出力の契約を変えたものがあれば
  「self-review をもう一度回す」を推奨にする。判断の材料は code-review の `review-guide-format.md`「回し直すかの判断」を
  要約したもので、SSoT pin で正本の変更に追随する
- **Phase 7 の読み合わせの後、締めの `次の一手:` が `決定的な検証` なら self-review の代わりに Phase 5.3 を回す**。
  review-guide が、読み合わせの変更は挙動を変えず解説で確かめ済みと判断した回にあたる。それ以外（行が無い回を含む）は
  従来どおり self-review をもう一度回す

## [2.22.2] - 2026-10-18

### Fixed

- **`plugin-enabled.sh` が、submodule・`--separate-git-dir`・git 2.31 未満で project の settings を読み落としていた**。
  `CLAUDE_PROJECT_DIR` が無いときに git の共通 dir の親を project にしていたが、submodule では `.git/modules` を指し、
  古い git は `--path-format` を知らずにフラグをそのまま出力して exit 0 するので project が空になっていた。共通 dir が
  `<dir>/.git` のときだけその `<dir>` を使い、それ以外は作業ツリーの直下（git の外なら cwd）を使う

## [2.22.1] - 2026-10-18

### Changed

- **`scripts/plugin-enabled.sh` を `.claude-plugin/lib/plugin-enabled.sh` の byte 一致の複製にした**（issue-workflow と
  同じ判定を使うため。一致は `validate_plugin_quality.py` の BYTE_REPLICAS が検証する）。コメントの「spec-advisor の
  #74」という帰属の誤りと、折り返した settings の扱いの説明（実際は前に読んだファイルの値が残る）を直した

### Fixed

- **`plugin-enabled.sh` が、cwd がサブディレクトリや linked worktree のときに project / local の settings を
  読み落としていた**。Bash tool の環境には `CLAUDE_PROJECT_DIR` が無いので project を cwd にしており、
  サブディレクトリでは `.claude/` を見失い、worktree では gitignore された `settings.local.json` が無かった。
  `CLAUDE_PROJECT_DIR` が無いときは git の共通 dir の親（メインのチェックアウト）を project にする（git の外なら cwd）

## [2.22.0] - 2026-10-18

### Changed

- **Phase 7 で review-guide を読み合わせ（`--walkthrough`）として呼び、読み合わせで入った修正を self-review に
  もう一度通すようにした**。Phase 6.9（レビュー後の変更の確認）は Phase 7 より前にあるので、review-guide の解説中に
  入れた修正はどこでも再レビューされていなかった。review-guide を呼ぶ直前に `review-snapshot.sh save` で作業ツリーを記録し、
  締めの後に `check` で読み合わせの間に変更が入ったかを見る（Phase 6.9 で「回さずに締める」を選んだ変更は数えない。
  記録が取れなかった回だけ、締めの `self-review 以降の変更:` の行で決める）。変更が入っていれば、
  `code-review:self-review` を base だけで呼ぶ（Phase 6 と違い `--embed` を付けず、self-review の修正方針の確認と
  重複検出をそのまま通す。`--focus` / `--rereview` も付けない。Phase 6 で `--spec` を渡した回はそれも渡す）。
  `feature:implemented` の publish は読み合わせと 2 回目の self-review が終わってから行う

## [2.21.1] - 2026-10-15

### Fixed

- **適用範囲の足切りで直接実装に移るとき、モデルの切り替え点が無かった**。8 phase を回すときは Phase 5 の承認が
  設計 → 実装の切り替え点になるが、足切りするとそこを通らず、止まらずに書き始めていた。足切りしても書き始める前に
  変更方針と切り替えの案内を出し、返信を待ってから実装するようにした

## [2.21.0] - 2026-10-11

### Added

- **G-V ループの再レビューで self-review に `--rereview` を渡すようにした**（GitHub issue #296）。修正を確かめる
  回であることを code-review の計測に申告し、真の空振り・反証の `scope` スキップの集計で初回のレビューと分けて
  数えさせる。初回のレビュー（Phase 6 Step 2）には渡さない

## [2.20.0] - 2026-10-09

### Changed

- **Phase 7 で、独自のサマリの代わりに読み順ガイド（`code-review:review-guide`）を案内するようにした**（GitHub issue #290）。この時点で人間がやりたいのは、変更を自分で読んでコミットや PR に進めるかを判断することで、変更ファイルを列挙するだけのサマリはどこから読むか・どこが難所かを伝えなかった。code-review が有効なら「出す / 出さない」を聞き、出すなら PR 未作成の段階なので `--base <Phase 6 の self-review が使った base>` で base モードとして呼ぶ（PR モードは push 済みのコミットしか見ず、未コミットの変更が落ちる）。feature-dev からは、review-guide が diff から知りえない申し送り（設計契約の決定と未決・探索の欠損・静的オラクルの判定不能・G-V ループの persisting・未レビューの変更・worktree・design doc の更新）だけを、該当するものに絞って添える。code-review が無効・「出さない」・呼び出しの失敗（review-guide を持たない旧版を含む）のときは、従来のサマリにフォールバックする

## [2.19.2] - 2026-10-07

### Fixed

- **Phase 6 の初回 self-review に `--focus` を渡さないようにした**（GitHub issue #283）。self-review の `--focus` は「既に検証した観点の再評価を避ける」ための引数で、指定すると反証レイヤーと skeptic が `scope` でスキップされ、code-review の triage が出す観点（`layer-responsibility` など）も範囲外になる。Phase 6 の初回はその変更の最初のレビューなのにこの扱いを受け、auto-fix の対象になる CRITICAL が反証を通らないまま残っていた（feature-dev 経由の high 以上 5 回すべてで反証が `scope` でスキップ）。観点の選定・体数・束ね方は self-review の Phase 0 triage に任せ、BDD spec は従来どおり `--spec=<path>` で渡す。`--focus` は G-V ループの再レビューだけで使う
- 上に伴い、Phase 1.7 の reviewer 暫定構成と Phase 6 Step 1 の mini-triage を外した（どちらも `--focus` を作るためだけにあった）。triage-guide の reviewer の観点判定・体数・冗長ペア・effort 別 reviewer 上限・フォールバック構成の reviewer 行と、README の該当箇所も同じく更新した

## [2.19.1] - 2026-10-07

### Fixed

- triage-guide の clean-architecture 行が、architect の prompt に渡す module-design.md のパスを `references/module-design.md` と `${CLAUDE_PLUGIN_ROOT}` 無しの短い形で書いていた。SKILL.md Phase 4 と同じ `Module design vocabulary: ${CLAUDE_PLUGIN_ROOT}/references/module-design.md` に揃えた。短い形のまま渡すと architect の cwd（利用者のリポジトリ）から相対で解決され、最初の Read が失敗する（code-review で同型の欠落が reviewer の往復を増やしていた / GitHub issue #282）

## [2.19.0] - 2026-10-06

### Changed

- **Phase 1.6 Vault Recall を、MCP ツール `search_knowledge` → `kvault` CLI → skip の 3 段にし、関連判定を vault 側の `relevant` に任せる**。手順書から rank + gap の判定規則を消した（vault 側がコードで判定し、しきい値を埋め込みモデルごとに較正するため）。検出の変数は `VAULT_AVAILABLE` から `VAULT_VIA`（`mcp` / `cli` / `none`）に変えた。recall は `purpose=design` で引き、複数クエリは `--queries` で 1 回にまとめる
- code-architect の Vault Knowledge Injection に「公開先に書き写さない」を足した

## [2.18.0] - 2026-10-03

### Added

- **Phase 6.9: レビュー後の変更の確認**（#276）。Phase 6 の self-review の後に入った変更（ユーザーの判断で入れた修正・Phase 6.7 のコメント適用・別の決定の反映）は、G-V ループの再レビュー（auto-fix の対象だけ）を通らないまま Phase 7 で締められていた（実測: 仕様書の改訂で、レビュー後の変更が原因の食い違いが 6 件）。Phase 6 の最後のレビュー直後に作業ツリーを記録し（`scripts/review-snapshot.sh save`。未追跡ファイルを含み、ref も index も動かさない）、Phase 7 の前に差を取る。差があれば、もう一度 self-review を回すか、未レビューとして締めるかを聞く。Phase 7 のサマリに「レビュー後の変更」の行を出す
  - 差分だけを self-review に通すことはできない（self-review は base との分岐点から作業ツリーまでを対象にする）ので、回し直すと diff 全体が対象になる

## [2.17.9] - 2026-09-30
### Changed

- self-review に渡す focus 名の語彙に、code-review の新しい観点 `layer-responsibility` を足した


## [2.17.8] - 2026-09-28
### Fixed

- Phase 1.6 Vault Recall の関連判定（`references/plugin-handoffs.md` Step 4）で、上位の similarity が団子（gap 数 pt 以内で横並び）のとき「top 全件を関連候補として残す」としていたのを「注入しない」に直した。vault-recall skill §3 と code-review の vault 照合は団子を関連なしとしており、同じ検索結果の扱いが逆になっていた。規則の正本は vault-recall skill §3 と明記した


## [2.17.7] - 2026-09-25

### Changed

- **grill の前提確認に「用語の別名」を足した**。bdd-spec の `features/all_spec.md` があれば読み、別名禁止リストの語が
  要求や決定に使われていたら正規の語を示す（無ければ黙る）

## [2.17.6] - 2026-09-25

### Added

- **`design=<path>` 引数を足した**。design-doc で固めた設計を、既存の `feature_dev_plan:` と同じ baseline の経路で受ける:
  Phase 4 は delta 提案の architect 1 体、Phase 3 は前提確認だけにして設計を開き直さない（ただし前提の崩れ・必読 doc や
  ADR との衝突は聞く — GitHub issue #233）。受け取った doc が `approved` でなければ確認する。Phase 4.5 の export は
  skip し、Phase 7 の as-built 更新はその doc を指す（翻案元の考え方: mattpocock/skills の「計画を開き直さない」を、
  #233 とぶつからない範囲で）

## [2.17.5] - 2026-09-25

### Changed

- **Phase 5 の承認前に、設計から実装へは同じセッションで続けるのが既定と書いた**。`/compact` は最後の手段 — 要約で
  決定が平らになり、新しい文脈が自信を持って誤る（翻案元: mattpocock/skills の PHASE-BOUNDARIES）

## [2.17.4] - 2026-09-24

### Changed

- **grill の前提確認に「既存 ADR との矛盾」を足した**（grill-protocol.md と要約）。ぶつかるなら ADR の id を挙げて明示し、
  従うか見直すかを聞く。黙って上書きしない（翻案元: mattpocock/skills の「Flag ADR conflicts」）
- **Phase 3 Step 5 の要約に ADR 候補を並べるようにした**。adr-keeper が有効なとき、ユーザーの決定のうち記録価値の
  3 条件を満たすものだけを挙げる（0 件が普通）。記録するかはユーザーが決める

## [2.17.3] - 2026-09-24

### Changed

- **Phase 6 の test-quality の起動条件を code-review の triage-guide と揃えた**。新しいソースファイルがあるのに
  テストファイルの変更が 0 の回も起動する

## [2.17.2] - 2026-09-24

### Added

- **テストの規律（`references/testing-discipline.md`）を足した**。Phase 5 にはテストについての指示が 1 行も無かった。
  テスト基盤があるときだけ Normal Mode が読み、architect が決めた Test Seams にテストを置く。良いテスト・seam・
  アンチパターン（実装への結合・同語反復・水平分割）・mock はシステム境界だけ・ループの規則（赤が先 / 1 回に 1 切れ）。
  翻案元は mattpocock/skills の tdd。スタック固有のテスト戦略は GitHub issue #89 の領分として書かない
- **モジュール設計の語彙（`references/module-design.md`）を足した**。module / interface / depth / seam / adapter /
  leverage / locality の語彙、4 原則（depth は interface の性質・削除テスト・interface がテストの面・adapter 2 つで
  本物の seam）、依存の 4 分類とテスト方法。clean-architecture の architect に渡し、Phase 4 の比較に depth・locality・
  seam の位置を足した。翻案元は mattpocock/skills の codebase-design
- **architect の出力に Test Seams を足した**（テストを置く公開 seam と、そこを越える依存の分類）

## [2.17.1] - 2026-09-24

### Added

- **Phase 3 Step 5 の設計契約を、architect を起動する前に 1 問で確認するようにした**（mattpocock/skills grilling の
  「共通理解に達したと確認するまで動かない」を翻案）。opus の architect（最大 3 体）に誤解を持ち込む前に止められる。
  「直す」なら契約を直して変わった行を見せ、そのまま進む。ユーザーが決めた事項も未決も無い（自動で確定した前提だけの）
  契約では聞かない。無操作の自動継続は「進む」として扱い、Phase 7 の summary に未確認と残す

## [2.17.0] - 2026-09-24

### Added

- **Phase 6 の self-review に spec-compliance と BDD spec を渡すようにした**。Issue context / `.claude/session-context.md` /
  `BDD_SPEC_PATH` のいずれかがあれば focus に `spec-compliance` を入れ、BDD spec があれば `--spec=<path>` で照合元として
  渡す（G-V ループの再レビューも同じ）。これまでは spec-compliance を起動せず、BDD spec と実装の照合が一度も起きていなかった
  （code-review の spec-compliance は session-context / Issue / knowledge しか読まない）。`=` でつなぐのは、`--spec` を知らない
  旧版の self-review がパスを base branch と読み違えないため
- プラグインの有効判定を `scripts/plugin-enabled.sh` に寄せた（下の Fixed）

### Fixed

- **self-review に渡す focus 名が code-review の語彙とずれていた**。`migration-safety`（正しくは `migration`）と、reviewer 側の
  `vercel-best-practices`（code-review に無い。React / Next.js の観点は `ui-quality` の modern-web チェックリストが持つ）を渡すと、
  self-review はその reviewer を起動できなかった。Phase 6 Step 1 に語彙を明記し、Phase 1.7 と triage-guide の名前を揃えた。
  語彙が code-review の focus ファイルとずれたら落ちる回帰テストを足した
- **プラグインの有効判定がキーの有無しか見ていなかった**（Phase 1.3 の bdd-spec / Phase 4.5 の design-doc / Phase 6 の code-review）。
  `false` で無効化したプラグインを有効と誤認し、project だけで有効化したものを取りこぼしていた（spec-advisor の #74 と同型）。
  `scripts/plugin-enabled.sh` が user → project → local の順に settings を読み、`true` / `false` の明示値を後のファイルが上書きする。
  worktree-flow の dev-workflow 判定も同じスクリプトに寄せた（project の `false` が user の `true` を上書きする向きを扱えていなかった）

## [2.16.0] - 2026-09-24

### Changed

- **grill の原則①を「事実は自分で調べ、決定はユーザーに委ねる」に改めた**（`references/grill-protocol.md` と Phase 3）。
  mattpocock/skills の grilling の一般則（`e5932a7`: 事実と決定の分離）の翻案。これまでは「コードで答えられる問いは聞かない」で、コードに前例があるだけの決定まで自分で決めていた。自分で解決してよいのは事実と、明示的な決定記録（ADR・Issue の決定事項・BDD spec・knowledge の決定）が
  直接答えている決定だけで、コードの前例は推奨の根拠にとどめて聞く
- 原則③に 2 点を足した: 無操作で自動継続した回答（`askUserQuestionTimeout`）は「おまかせ」と区別して未決に残す /
  「分からない」「他の人が決める」は推奨で埋めず、いつ・どこで・誰が確定するかを残す（Step 5 の設計契約にも載せる）
- 前提確認に「ユーザーの説明とコードの食い違い」を足した（4 分岐）。食い違いは該当箇所を示して聞く
- Phase 3 の要約から正本（grill-protocol.md）への SSoT pin を置いた

## [2.15.3] - 2026-09-24

### Fixed

- **Phase 5.3 の宣言オラクルの実行が、結果を判定に届けていなかった**（2.15.2 で入れた経路。セルフレビューで検出）。
  `bash X; RC=$?` を if の中で代入で終えると Bash の終了ステータスが常に 0 になり、変数も次の呼び出しに残らない。
  exit code を `oracle_exit=` として出力し、repo ルートから実行し、Bash の timeout に 600000 を指定する（既定の 120 秒では
  この repo の宣言でも打ち切られる）。126・127 と打ち切りは exit 2 と同じ判定不能として Fix Mode に渡さない。
  検出（Step 1）と実行（Step 2）を分け、二重実行の余地を消した。契約の正本（code-review の machine-layer.md `## 5`）への
  SSoT pin を置いた
- 2.15.2 の記述「package.json の無いリポジトリでは何も検査せずに通っていた」は不正確だった（tsconfig・Cargo.toml・go.mod・
  pyproject.toml へのフォールバックがある）。正しくは「宣言オラクルが一度も走らなかった」

## [2.15.2] - 2026-09-24

### Fixed

- **Phase 5.3 の静的ゲートが、プロジェクトの宣言したオラクル（`.claude/review-oracles.sh`）を使っていなかった**。
  `package.json` からの推測しかせず、Phase 6 の self-review は `--embed` で機械層を skip するので、宣言オラクルが
  feature-dev の中で一度も走らなかった（package.json の無いリポジトリでは何も検査せずに通っていた）。宣言が
  あればそれだけを使い、推測は宣言が無いときに限る。exit 2（判定不能）は緑と区別し、Fix Mode に渡さず
  ユーザーに判断を委ねる
- `references/grill-protocol.md` の #233 の実例を feature-dev 以外でも読める形に直し（architect → 設計の契約）、
  翻案元と MIT の表示を足した。design-doc の複製と byte-identical に保つための変更

## [2.15.1] - 2026-09-15

### Fixed

- **Phase 6 で self-review の定型レポートと publish が省かれることがあった**（GitHub issue #232）。self-review の手順を feature-dev の
  コンテキストで回すため実行主体が曖昧になり、定型を独自要約に置き換えたり publish を踏まずに Step 3 へ進んだりした。
  `--embed` を外して呼んだ場合も含め、定型レポート → `mark t2` → publish を済ませてから Step 3 に進み、集約は定型の後に足すと明記した

## [2.15.0] - 2026-09-15

### Added

- **Phase 1.8: プロジェクトが宣言した必読 doc を設計前に全件読む**（GitHub issue #233）。`AGENTS.md` / `CLAUDE.md` の
  「タスク種別 → 必読 doc」宣言を探し、当てはまる行の doc をすべて読んで Phase 3 grill と Phase 4 architect に渡す。
  以前は architect に一部の doc しか渡らず、読まれなかった doc の規約（警告は設計システムの `<Alert>` 等）を破った設計が
  人間レビューまで見つからなかった。Phase 2 は explorer 0 体で skip されるため独立 phase にした
- **Phase 3 grill に前提確認の 3 分岐を追加**: 設計システムとの対応（UI を含むとき）/ 引き継いだ決定の前提が今の実装コンテキストで
  成り立つか / 必読 doc・規約との衝突。前提の崩れや衝突は自己解決せずユーザーに聞き、引き継いだ決定は前提確認を経てから設計契約に入れる。
  規範は `references/grill-protocol.md`「採用する決定の前提を問う」
- **code-architect に "Required Docs Injection" を追加**: 列挙された doc を設計前に全件読み、UI 要素と設計システムのコンポーネントの
  対応を "Critical Details" に書く。残った衝突は片方を選ばず未解決として出す

## [2.14.0] - 2026-09-13

### Added

- **設計と実装でメインモデルを分ける運用のため、切り替えポイントを明示するメッセージを追加**。skill は phase ごとに
  モデルを指定できず、切り替えはユーザーがアプリで行うしかないが、どこで切り替えればよいかが本文から読み取れなかった
  - Phase 5 Normal Mode の承認待ちメッセージに「この承認に返信する前に実装用モデルへ切り替える」案内を必ず添える
  - 同メッセージに**設計の引き継ぎ要約**（採用案と理由・設計契約・触るファイルと build sequence）を本文として必須化。
    切り替え先のモデルは切り替え前のモデルの思考過程を読めない場合があり、可視テキストに残っていない判断は失われるため
  - Phase 6 の手前: メインモデルが現行世代の Opus より前の世代なら通常メッセージで止まり、切り替えを促して返信を待つ
    （self-review 内の `opus` 指定の reviewer がメインの世代に解決され、世代を下げると見落としが増えるため）。
    現行世代以上なら止まらない

## [2.13.0] - 2026-09-13

### Added

- **Phase 6.7「コードコメント精査」を追加**（GitHub issue #227）。Phase 6 は self-review を `--embed` で呼ぶため
  self-review Step 7 の B 系統（コメント推敲）適用が skip され、一気通貫フローからコメント精査が丸ごと落ちていた。
  Phase 6 完了後（G-V ループの Fix Mode が追加したコメントも対象に入る位置）に `code-review:comment-polish` を
  独立ステップとして挟む。self-review レポートに `## コメント推敲提案` があれば `--embed --from-findings` で
  全件適用、無ければ `--embed` 単独で diff から精査して適用する。コード行が変わっていたら scope 逸脱として報告し、
  その場合のみ Phase 5.3 を再走させる。呼び出し失敗時は warning を出して Phase 7 へ進む
- **Phase 4.8「実装環境の分離（worktree・opt-in）」を追加**。実装ワークフローを worktree 内で回せるようにした。
  書き込みが始まる Phase 5 の手前に置き、3 状態（メイン clone + 要求なし / メイン clone + 明示要求 /
  すでに worktree 内）で分岐する:
  - worktree を作るのは**ユーザーが「worktree」を明示したとき、またはプロジェクト指示があるときだけ**
    （`EnterWorktree` の利用条件。推測で分離しない）。要求が無ければ従来どおり現ディレクトリで続行
  - すでに worktree 内なら、dev-workflow が有効かつ worktree-setup のマーカーが無く DB / dev server を持つ
    プロジェクトに限り `dev-workflow:worktree-setup` の起動を確認する（それ以外は何も聞かない）
  - 引き継ぎ規約: Phase 5.3 / 5.5 は worktree の cwd で走らせる / Phase 6 は `self-review` のまま
    （`review` は自前で `EnterWorktree` するため二重進入になる）/ worktree は Phase 7 で畳まず
    teardown・worktree-gc に委ねる
  - 詳細手順は `references/worktree-flow.md`（起動条件を満たした回だけ Read する progressive disclosure）。
  - allowed-tools に `EnterWorktree` / `ExitWorktree` を追加（command 側も同期）

### Fixed

- **Phase 7 の `feature:implemented` publish が worktree 内では worktree 相対に書かれ、teardown で消える問題**。
  `--git-common-dir` の親をメインルートとして `CLAUDE_PROJECT_DIR` に渡す形にした（code-review の同型事例と同じ対処）

## [2.12.1] - 2026-09-12

### Changed

- **SKILL.md を 832 → 582 行に縮めた**（progressive disclosure / `skill-size` 警告対策）。
  挙動は不変。本文は「検出 → 該当すれば references を読んで従う」に薄くし、詳細を分離した:
  - `references/plugin-handoffs.md` — bdd-spec / kvault / design-doc の dormant handoff
    （Phase 1.3 / 1.4 / 1.6 / 4.5。該当プラグインがある時だけ通る branch）
  - `references/review-loop.md` — Phase 6 の Generator-Verifier ループ詳細と findings 消費契約（dual format）
  - `references/smoke-test.md` — Phase 5.5 の self-lock guard と runtime-sensitive 検出 bash
  本文には各 Phase の検出・skip 条件・後続 Phase が読む Output 契約を残した

## [2.12.0] - 2026-09-12

### Added

- **`feature-dev` を skill 化してスキル選択に載せた**。これまで command 専用だったため、
  ユーザーが `/feature-dev` と明示的に打たない限り**原理的に起動しなかった**（router は
  skills しか見ない）。本体を `skills/feature-dev/SKILL.md` へ移し、command は #219 規約の
  hop 形式（SKILL.md を Read する 1 行 + 引数の受け渡し）に縮めた。`トリガー:` は
  「機能開発」「新機能を実装」「この機能を作りたい」「実装計画を立てて」「設計から実装まで」
  「一気通貫で実装」。素の「実装して」は過剰起動を招くので入れていない
- **冒頭に「適用範囲」節を置いた**（no-op 剪定）。typo・設定変更・原因既知の小さな bugfix・
  既存 spec どおりに書くだけのタスクでは 8 phase を回さず 1 文断って通常実装へ抜ける。
  skill 化でトリガー面が広がるぶん、足切りを本文の先頭に置いた

### Changed

- **`$ARGUMENTS` 直参照をやめた**（skill 経由では展開されないため）。初期リクエストは
  command 本文が展開して渡す形にし、SKILL 側は「初期リクエスト」として受ける。
  Issue ID / `spec=<path>` の解釈も command 側に明記した

## [2.11.7] - 2026-08-28

### Fixed

- **doc と実装の乖離を掃引した**（GitHub issue #185）。旧 linear-workflow / indie-workflow の
  死んだ参照の張り替え、README が実装と食い違っていた記述（欠落していた表の行・設定キー・
  引数・エラー文言）の訂正が主な内容。挙動の変更は無い

## [2.11.6] - 2026-08-28

### Changed

- **`plugin.json` の description を 502 → 201 字に圧縮した**（GitHub issue #183 /
  設計 `.claude/designs/20260610-plugin-description-diet.md`）。description は「これは何の
  プラグインか」を伝える 1〜2 文だが、バージョンアップごとに機能詳細を積層してリリースノート化
  していた。落とした詳細は CHANGELOG / README / SKILL.md に既出で情報は失われない。
  あわせて `validate_plugin_quality.py` に 400 字の上限検査（非ブロッキング warning）を追加し、
  再発を機械強制に寄せた

## [2.11.5] - 2026-08-17

### Changed
- 削除された `linear-workflow` / `indie-workflow` への参照を `issue-workflow` に張り替えた（旧 2 プラグインは統合後継への移行完了に伴いリポジトリから削除）

## [2.11.4] - 2026-07-29

### Changed
- code-architect / code-explorer の agent frontmatter から `LS` を削除（現行 Claude Code に存在しないツール名であることをインストール済みバイナリのツール名トークン実測で確認。無効宣言の除去のみで挙動は不変。agents 本文はツール名を明記しない形式のため skill 系の「本文割当」基準は適用していない）

## [2.11.3] - 2026-07-28

### Changed
- Phase 1.6 (Vault Recall) の存在理由の記述を世代非依存に更新（「Opus は recall tool を省略しがち」は Opus 4.8 世代の挙動。Opus 5 でも必須ステップとして構造化する理由づけに書き換え。動作は不変）

## [2.11.2] - 2026-07-22

### Fixed
- **triage-guide.md から存在しない公式 skill `web-design-guidelines` への参照を除去**（UI 変更のレビュー観点は code-review 委譲時に modern-web チェックリストでカバーされる旨に差し替え）
- **safe-hook.sh: `event_bus_publish` の payload 省略時デフォルトが壊れた JSON になるバグを修正**（`${2:-{\}}` が `{}` でなく文字列 `{\}` に展開され invalid JSON 行が書かれていた。正本 `.claude-plugin/lib/safe-hook.sh` の修正を全プラグインへ同期）

## [2.11.1] - 2026-07-16

### Fixed
- **並列起動した code-explorer / code-architect の結果取りこぼしを修正**。CC 2.1.198 で Agent tool の既定が background 実行に変わったため、Phase 2 / Phase 4 / Phase 6 escalation の agent 起動に `run_in_background: false` の明示を追加（省略すると完了を待たずに次フェーズへ進み結果を取りこぼす）

## [2.11.0] - 2026-07-14

### Changed
- **code-architect の model を `fable` → `opus` に変更**（プロジェクト方針で `fable` を全廃）。Phase 4 で毎回起動する設計 blueprint 生成は load-bearing なため強モデルで質を担保する。ルート CLAUDE.md のモデルルーティング規約（統合・設計 blueprint → `opus`）と整合。command / README の `architect:fable` 表記も更新

## [2.10.0] - 2026-07-07

### Added
- **Phase 1.4「BDD Spec Evaluation」を新設**（bdd-spec:evaluate-spec への dormant 連携。GitHub issue #78）。Phase 1.3 で spec.md を生成した場合、architect（Phase 4）の入力にする前に `bdd-spec:evaluate-spec` を `spec=<path> --embed` で呼び、網羅性（同値分割表⇔Scenario）・トレーサビリティ（epic AC⇔Scenario）の穴を機械判定する。🔴 critical（未カバー AC・リンク切れ）検出時は AskUserQuestion で「修正してから設計に進む（推奨）」を提示。穴のある spec が実装に伝播するのを安いオラクルで実装前に止める（Clearwing 原則 8）。bdd-spec 未インストール / Phase 1.3 skip 時は何もしない（後方互換）。評価失敗時は warning を出して best-effort で継続（設計フローをブロックしない）

## [2.9.1] - 2026-07-07

### Changed
- feature-dev.md に **コスト×精度パイプライン 10 原則の採用/不採用宣言を集約**（ルート CLAUDE.md 規約への準拠）。採用: 1（ファネル=Phase 1.7 triage）/ 3（段階予算=effort→agent 数）/ 4（モデルルーティング=explorer:sonnet / architect:fable）/ 8（外部オラクル=Phase 5.3 + Phase 6 fail-fast）。捨てた: 2/10（スコアリングは code-review へ委譲）/ 5（G-V ループは固定リトライ上限）/ 6（failure-journal へ委譲）/ 7（反証は code-review 側）。従来は各 Phase に散在していた言及を Effort Adaptation 直下に一言で集約

## [2.9.0] - 2026-07-02

### Added
- **check-deps.sh に「kvault はあるが `KNOWLEDGE_VAULT_ROOT` 未設定」検知を追加**。kvault CLI が PATH にあるのに環境変数が未設定だと Phase 1.6 (Vault Recall) が黙って skip される設定漏れを、SessionStart hook で 1 行 warning として気づかせる。あわせて「`~/.zshenv` に書く（`.zshrc` は非対話 shell で読まれず hook / spawn shell に効かない）」という設定先の落とし穴も明示する（従来の `check_cli "kvault"` は未導入しか検知できず、この設定漏れを取りこぼしていた）

## [2.8.1] - 2026-07-02

### Fixed
- **command の allowed-tools に `Agent` / `Edit` / `Write` を追加**。Phase 2 / 4 の explorer / architect 並列起動（Agent）と Phase 5 の実装本体（Edit / Write）に必須のツールが宣言されていなかった
- **「feature-dev は hooks/lib を持たない」記述の矛盾を修正**。実際は `hooks/lib/safe-hook.sh` を同梱しているため、Phase 7 の `feature:implemented` publish を JSON Lines 直書きから `event_bus_publish` 経由に統一（規約準拠、`SAFE_HOOK_NAME="feature-dev"` で publisher 識別）
- **check-deps.sh の未インストール警告文を連携先ごとに出し分け**。従来は bdd-spec / design-doc にも一律「Phase 6 は fail-fast」と表示していたのを、bdd-spec は「Phase 1.3 fallback」、design-doc は「Phase 4.5 skip」に修正（fail-fast は code-review のみ）
- **code-review の version 確認記述を実装に合わせて修正**。Phase 6 Step 0 は存在チェックのみで version ゲートは張らないため、「version 確認済み前提」の記述を「存在チェックのみ・旧版は markdown フォールバックで吸収」に修正
- **kvault vault 既定パスの個人環境パスハードコードを撤去**。`VAULT_ROOT="${KNOWLEDGE_VAULT_ROOT:-$HOME/Projects/knowleadge}"`（typo 込み個人ディレクトリ）を廃止し、`KNOWLEDGE_VAULT_ROOT` 未設定なら Phase 1.6 を skip する形に変更

### Added
- **README の Phase 表・prose に Phase 5.3（静的オラクルゲート）を追記**。v2.8.0 で追加された phase が README に未記載だった
- **kvault を `_requirements` に宣言**。Phase 1.6 Vault Recall で使う任意の外部 CLI を `cli_tool` / `required: false` として宣言し、`hooks/scripts/check-deps.sh` に `check_cli "kvault"` を追加（未導入時は skip、後方互換）

## [2.8.0] - 2026-07-01

### Added
- Phase 5.3「静的オラクルゲート」を新設。runtime smoke test（Phase 5.5）と LLM 品質レビュー（Phase 6）の**手前**で、型チェック / lint / テストという決定的オラクルを変更範囲に絞って実行し、exit≠0 なら Phase 5 Fix Mode に差し戻す（fail-closed）。型/テストを exit code で判定する決定的ゲートがパイプラインに一つも無く、機械的に落とせる欠陥まで multi-agent レビューに投げていた穴を塞ぐ。オラクルはプロジェクトの package.json scripts / tsconfig / Cargo.toml / go.mod / pyproject を検出（不在時は graceful skip、fail-open は summary に明記）、テスト実行は effort 連動（low/medium は型チェックのみ、high 以上で関連テスト）、ゲート↔Fix の往復は最大 2 回の暴走ガード付き。ルート CLAUDE.md「コスト×精度パイプライン設計指針」（Clearwing 原則 8: 外部オラクル + fail-closed）に準拠

## [2.7.2] - 2026-06-25

### Fixed
- bdd-spec / design-doc への委譲キャプションの version 直書き（v0.1.0）を撤去し「安定保証セクション参照」に抽象化（実 API は追従済みだが version 表記が stale だった）

## [2.7.1] - 2026-06-15

### Changed
- README を 8 phase 実態に同期。本文が「7 phase」表記のままで Phase 1.3 / 1.5 / 1.6 / 1.7 / 4.5（bdd-spec / design-doc 連携・Vault Recall・動的トリアージ）等の中核機能が未記載だったのを、現行の plugin.json（v2.7.0 以降）・commands・agents の実態に合わせて全面改稿。dormant 連携（bdd-spec / design-doc / kvault は未導入時 skip）と Phase 6 の code-review fail-fast を明記
- 煽り表現を除去。README 本文と references/triage-guide.md の「フル活用」、README / commands / agents の英語煽り語（comprehensive / thorough）を誇張のない表現に置換
- README 末尾の Version 行を撤去（plugin.json が version の SSoT のため二重管理を解消）

### Fixed
- 隣接プラグイン code-review へのパス直参照を skill 名参照に置換（プラグイン間依存禁止規約に準拠）。`commands/feature-dev.md` の `${CLAUDE_PLUGIN_ROOT}/../code-review/skills/self-review/SKILL.md` という相対パス直参照を「`code-review:self-review` skill の SKILL.md 参照」に変更。cache 配置で壊れうる隣接プラグインへの相対パス依存を解消

## [2.7.0] - 2026-06-11

### Added
- **Phase 4.5: Design Doc Export（design-doc plugin handoff）**。Phase 4 の architect 比較とユーザー採用決定（プロンプト内で揮発する）を、design-doc plugin の export 非対話 API（`mode=export`）で `.claude/designs/` に永続化する opt-in ステップ。`spec=`（Phase 1.3）/ `issue=`（Phase 1.5）を frontmatter に転記。未インストール時は完全 skip（dormant・後方互換 100%）、呼び出し失敗時も warning のみで実装フローを止めない
- Phase 7 サマリに design doc follow-up を追加（export 済みの場合、実装完了に伴う `phase: target → current` 更新を案内）
- `_requirements` / `check-deps.sh` に design-doc（required: false）を追加

## [2.6.0] - 2026-06-10

### Changed
- **code-architect agent を `model: opus` → `model: fable` に変更**。Phase 4 で実装 blueprint を一度に設計し後続フェーズに伝播する単一・高レバレッジの設計判断スロットに、Opus 上位ティアの Fable 5（claude-fable-5）を割り当て、知能上限を設計判断に集中させる。書き捨てが伝播する判断のため誤りのコストが高く、単一インスタンスで出力単価 2 倍（$50/1M）が bounded。並列起動する code-explorer (sonnet) は据え置き

## [2.5.0] - 2026-06-08

### Added
- **Phase 1.6 Vault Recall** (#67)。Phase 1.5 (Issue Context Detection) と Phase 1.7 (Triage) の間に、knowledge vault から横断知見（落とし穴・設計判断・移行ノウハウ）を recall して Phase 4 architect に注入するフェーズを追加。Opus が recall 系 tool を省略しがちな問題に対し、設計着手直前の必須ステップとして構造強制する
  - **外部 CLI 依存の二段存在確認**: `kvault` は feature-dev plugin 外の外部 app のため、CLI 本体（`command -v kvault`）と vault ディレクトリ（`KNOWLEDGE_VAULT_ROOT` 既定 `$HOME/Projects/knowleadge`）の両方が揃ったときのみ有効化。いずれか欠けたら skip し後方互換を壊さない（Phase 1.3 BDD spec の detect→skip パターンを踏襲）
  - **運用知見を明記**: クエリは自然文ではなくキーワード寄せ（JP embedding は自然文に弱い実測あり）、関連判断は `similarity` の絶対閾値ではなく rank + 1 位からの gap で行う（similarity の絶対水準はクエリ依存で変動するため）
  - recall は `kvault recall "<キーワード列>" --top 5 --min-sim 0`、stderr（HF warning / weights loading）を捨てて stdout の JSON `results[]` のみ消費
- `agents/code-architect.md` に **Vault Knowledge Injection** セクションを追加。注入知見は **advisory（参考情報）** であり authoritative ではないことを明示。優先順位は **BDD spec > 現コードベースのパターン > vault knowledge**、矛盾時は現コードベース優先。採用した知見は `title` を Critical Details に出典明記させる
- Phase 4 architect prompt に "Vault knowledge injection" の注入手順を追加

## [2.4.0] - 2026-06-03

### Changed
- **Phase 3 (Clarifying Questions) を grill 化**。一括の質問リスト提示を、design tree を 1 分岐ずつ潰す grill プロトコルに置き換えた（Matt Pocock "grill-me" / Brooks『The Design of Design』に由来）。Step 1 候補列挙 → Step 2 コードで答えられる問いは Phase 2 explorer 結果 / Grep / BDD spec / Issue context で自己解決して質問から落とす → Step 3 依存順ソート → Step 4 `AskUserQuestion` で 1 問ずつ・推奨案を先頭に `(Recommended)` 付きで確認 → Step 5 確定した前提 + ユーザー決定を design contract として集約。proportionality（残り 1〜2 問は圧縮）で過剰質問を抑制
- Core Principles の "Ask clarifying questions" を "Grill, don't list" に改訂

### Added
- `references/grill-protocol.md` を追加（grill 3 原則の正本: ①コードで答えられる問いは聞かない ②1 問ずつ依存順 ③各問いに推奨回答。over-question 抑制の proportionality ルール込み）

## [2.3.0] - 2026-06-01

### Changed
- **Phase 6 が self-review の構造化 findings JSON を消費（dual format、code-review ≥ 2.18.0）**。Step 3 / Step 4 はまず `<!-- FINDINGS_JSON_START -->` 〜 END の JSON ブロックを決定的にパースして findings（`severity` / `confidence` / `focus` / `file` / `line` / `suggested_fix`）を取得し、markdown 正規表現パースへの依存を解消。fingerprint (`file:line:focus`) も JSON の安定 focus キーから算出
  - JSON ブロックが無い旧 code-review (< 2.18.0) では従来の markdown 正規表現パースにフォールバック（後方互換）
  - 消費する schema 契約は self-review SKILL.md 「6.5」が SSoT（`schema_version: 1`）

## [2.2.1] - 2026-06-01

### Changed

- `agents/code-explorer.md` / `agents/code-architect.md` の `tools` から未使用の `WebFetch` / `WebSearch` / `TodoWrite` を削除（allowed-tools 最小性 #14b）。両 agent は既存コードベースの解析・設計に閉じており外部 web 参照・タスク管理を使わない。Permission Pruning 原則に従いツール宣言を最小化（`Glob` / `Grep` / `LS` / `Read` のみ）

## [2.2.0] - 2026-05-29

### Added

- **Phase 1.3 BDD Spec Creation** (#59)。`bdd-spec` plugin が同居する前提で、Phase 1 直後に BDD `spec.md` を architect 入力契約として生成するフェーズを追加
  - bdd-spec の `Skill bdd-spec:create-spec` を非対話 API (引数 `role` / `want` / `why` / `shortPath`) で呼び出し、生成された spec.md パスを `BDD_SPEC_PATH` として保持
  - Phase 4 architect prompt に `BDD spec path: <path>` を渡し、各 architect が冒頭で Read して Feature / Scenario / Examples / 同値分割表 / トレーサビリティ表を **authoritative requirements** として扱う
  - 「曖昧な Issue から実装が暴走する」失敗パターンを構造的に潰す（Phase 6 self-review の評価基準も spec が真実）
- `agents/code-architect.md` に **BDD Spec Injection** セクションを追加。spec 構造（epic/spec/all_spec/common_spec）の読み方、トレーサビリティ保持ルール、conflict resolution を明示
- `.claude-plugin/plugin.json` の `_requirements` に bdd-spec を optional 依存として追加
- `hooks/scripts/check-deps.sh` で bdd-spec の未インストール時 warning を出力

### Changed

- `feature-dev/commands/feature-dev.md` Phase 4 で BDD_SPEC_PATH が設定されている場合は各 architect prompt に注入する指示を追加

### Notes

- bdd-spec 未インストール時は Phase 1.3 を完全 skip し、既存の Issue 解釈フロー（Phase 1.5 linear/indie handoff）に fallback。**後方互換性 100%**
- bdd-spec API は v0.1.0 で安定化済み（#49）。引数で全要素が埋まっていれば非対話実行されるため feature-dev embed 用途に適合

## [2.1.0] - 2026-05-29

### Added

- **Phase 5.5 Step 0: Self-lock guard** を追加（GitHub issue #58）。TTL 600s の lock file (`/tmp/feature-dev-${HASH}.lock`) で同一プロジェクトでの Phase 5.5 重複起動を防止する template
  - 目的: 将来 feature-dev に PostToolUse hook が入って Phase 5.5 を自動トリガーする構成になった場合、Phase 5.5 内の Edit / Bash が再度 PostToolUse を発火させて無限ループに陥る事故を構造的に予防
  - 実装: `git rev-parse --show-toplevel` (失敗時 pwd fallback) の sha1 を 12 文字 cut してハッシュ化し lock path を決定
  - 互換性: macOS BSD `stat -f %m` / Linux GNU `stat -c %Y` の dual path で `stat` 呼び出しを portability 確保。両方失敗時は `echo 0` で安全側
  - active 時の挙動: `SKIP_PHASE_5_5=1` フラグを立てて Step 1〜4 を skip し、Phase 6 へ進む（hook 経由起動時はハーネス側が早期復帰として扱う）
  - TTL 切れ時は `touch` で lock を取り直し

### Notes

- 現状の command 経由手動実行ではループは発生しないが、doc-freshness (#48) / failure-journal (#47) など今後の評価系 hook 連携時の事故防止 template を先に入れる方針

## [2.0.1] - 2026-05-29

### Changed

- **Phase 6 Step 2** の `Skill code-review:self-review` 呼び出しに **`--embed`** 引数を必須化（GitHub issue #57）。code-review v2.17.0 の embed mode に乗り換えることで、self-review 終端の修正方針確認 AskUserQuestion を skip し、ユーザー操作を 1 回削減。findings は従来通り feature-dev Step 4 の集約処理に流す
- **Phase 6 Step 3.2** の Generator-Verifier ループ内 re-review 呼び出しにも `--embed` を追加。loop 中の各 iteration で AskUserQuestion が発火しないことを保証
- v2.0.0 の Migration Guide に記載した「Phase 7 の AskUserQuestion で skip 相当を選ぶ」workaround は本リリースで不要になる（既知の制約解消）

### Notes

- code-review v2.17.0 以上を前提とする（embed mode 未対応の旧バージョンでは workaround が必要）。SessionStart hook (`check-deps.sh`) は plugin の存在のみ確認しており version までは見ていないため、ユーザー側で `claude plugin install code-review@yuuki1036-claude-plugins` で最新化する必要がある

## [2.0.0] - 2026-05-28

### ⚠️ BREAKING CHANGES

- **`code-reviewer` agent を削除し、Phase 6 を `code-review:self-review` skill 呼び出しに置換** (#52)。同一リポジトリ内で reviewer ロジックが二重化していた DRY 違反を解消し、品質基準を `code-review` plugin の 2 軸スコアリング × 15 観点 × specialist × meta-reviewer 構造に一本化
  - **MIGRATION**: `code-review` plugin が **事実上の必須依存** になった。`plugin.json` の `_requirements` では `required: false`（プラグイン間の強制依存は claude-plugins 規約で避けるため）だが、未インストール環境では Phase 6 が **fail-fast** で停止する。先に `claude plugin install code-review@yuuki1036-claude-plugins` を実行
  - SessionStart hook (`hooks/scripts/check-deps.sh`) で code-review 未インストール時に強い warning を表示
  - 削除ファイル: `agents/code-reviewer.md`
  - 追加ファイル: `hooks/hooks.json`, `hooks/scripts/check-deps.sh`, `hooks/lib/safe-hook.sh`
  - 内蔵 agent: 3 → 2（code-explorer / code-architect のみ）

### Changed

- **Phase 6 Step 2 を self-review 呼び出しに変更**: 従来 N 体の `code-reviewer` agent を並列起動していた箇所を `Skill code-review:self-review --focus <list>` 1 回の呼び出しに集約。self-review 内部で Phase 0 triage → Phase 3/4 並列 reviewer → Phase 4.5 adaptive deepening → Phase 4.6 meta-reviewer → Phase 5 2 軸スコアリングが走る
- **Phase 6 Step 3 G-V loop の auto-fix トリガーを再定義**: 従来 `confidence ≥ 90` 単独判定だったところを、self-review の severity × confidence 出力に合わせて以下にマップ
  - `BLOCKER` (any confidence) → auto-fix 対象（最高優先度）
  - `CRITICAL && confidence ≥ 90` → auto-fix 対象（従来閾値を維持）
  - `CRITICAL && confidence < 90` / `MAJOR` / `MINOR` → 報告のみ
  - **Rationale**: BLOCKER は security/data-loss class なので confidence を問わず即修正。CRITICAL は誤検知防止のため従来の高 confidence 閾値を維持
- **Phase 6 Step 3.2 re-review** を `Skill code-review:self-review --focus <persisting> --exclude <resolved>` に変更。`--exclude` で既に解決した観点をスキップしてコスト削減
- **README.md の Agents セクションから `code-reviewer` 記述を削除**、Phase 6 説明を self-review 呼び出しベースに更新

### Migration Guide

#### v1.x → v2.0.0

**必須対応**:
1. `code-review` plugin を install: `claude plugin install code-review@yuuki1036-claude-plugins`
   - 未インストール時、SessionStart hook が warning を出す
   - Phase 6 冒頭で existence check し、未インストール時は fail-fast（Phase 5 までは正常動作）
2. Phase 6 の挙動が変わることを確認:
   - 従来: N 体 reviewer 並列起動 → confidence ≥ 90 で auto-fix
   - v2.0.0: self-review 1 回呼び出し → BLOCKER 全部 + (CRITICAL && conf ≥ 90) で auto-fix

**カスタムシナリオへの影響**:
- 手動で `code-reviewer` agent を呼んでいたコード（`Agent` tool subagent_type）は動作しなくなる → 代わりに `Skill code-review:self-review` を呼ぶ
- feature-dev の Phase 6 出力フォーマットが変わる（confidence のみ → severity × confidence）。下流で出力を parse している自動化があれば修正必要

**既知の制約**:
- self-review skill は Phase 7 で AskUserQuestion (修正方針確認) を出す設計。feature-dev からの呼び出し時は **「skip — feature-dev 側で集約します」相当の選択肢** を選んで findings を返してもらう必要あり。将来的に self-review 側へ embed mode 引数を追加する想定（別 Issue で議論）

## [1.6.1] - 2026-05-22

### Changed
- `commands/feature-dev.md` Step 3.2 の re-review launch 設定記述を修正。`effort: max` ハードコード表記を Step 2 の動的 effort (`${CLAUDE_EFFORT}`) と整合する表現に変更。Step 2 自体は元々動的展開で max ハードコードはしておらず、再 review 時の記述ミスを是正

## [1.6.0] - 2026-05-18

### Added

- **Phase 7 で `feature:implemented` イベントを発行** (#33)。`.claude/events.jsonl` に JSON Lines 1 行を直接追記する fire-and-forget publisher。payload は `{"feature":"<desc>","files_changed":<n>,"phases_completed":[...]}`
  - feature-dev は hooks/lib を持たないため、Classmethod 記事の Message Bus パターンに沿ったまま safe-hook.sh を経由せず Phase 7 内の Bash で直接書き込む方式を採用
  - subscriber がいなくても無害（既存挙動を一切変えない）。失敗しても Phase 7 全体は成功扱い

## [1.5.0] - 2026-05-17

### Added

- **Phase 6 Generator-Verifier ループ** を Step 3 として追加。reviewer が confidence ≥ 90 で出した致命指摘を自動的に Phase 5 Fix Mode に差し戻して修正、再 review、収束まで（または予算切れまで）反復する
  - Classmethod「Claude Code マルチエージェントオーケストレーションパターン」記事の Generator-Verifier パターンを「reviewer の confidence スコア」という客観基準で gate して実装
  - **effort 別ループ予算**: `low` = 0（skip）/ `medium` = 1 / `high` = 2 / `xhigh` = 3 / `max` = 3 iteration
  - **Regression 検知**: `fingerprint = file:line:focus` を `/tmp/feature-dev-loop-state.json` に蓄積し、連続 2 iteration で同一 fingerprint が残存したら自動 fix 不能と判定してループを break、ユーザに引き渡し（無限ループ防止）
  - **修正不能時の逃げ道**: メインスレッドが Edit で直接修正できない場合、`code-architect` を `delta-proposal` focus で起動して設計レベルの delta を取得（1 iteration 消費）
  - **再 review の選択性**: critical 指摘を出した reviewer focus のみを re-launch、他は再実行しない（コスト削減）
- **Phase 5 Fix Mode** を追加。Phase 6 ループから起動された場合、Phase 4 で選んだ architect 設計を維持しつつ reviewer 指摘の file:line のみピンポイント修正（スコープ拡大禁止）
- **Phase 7 G-V loop summary**: ループ実行履歴を `/tmp/feature-dev-loop-state.json` から読み取り、iteration 数 / termination reason / auto-fixed count / persisting issues を最終サマリに含める
- `references/triage-guide.md` に Section 10「Generator-Verifier ループ予算」を追加。effort 別 max_iterations / confidence 閾値 / regression 検知 / 終了条件 / fix の責務分離 / Phase 5 Fix Mode 仕様を一元的に定義

### Notes

- v1.4.0 の Phase 1.7 動的トリアージ（Orchestrator-Subagent パターンの拡張）と組み合わせて、Classmethod 記事の 2 つのパターン（Orchestrator-Subagent + Generator-Verifier）のハイブリッド構成が feature-dev でも完成。code-review プラグインが先行実装した思想を機能開発側にも展開
- `low` / `medium` effort では従来通り「critical 指摘もユーザ判断」を維持しつつ、`high` 以上で自動 fix が有効化される段階的設計

## [1.4.0] - 2026-05-17

### Added

- **Phase 1.7: Triage（動的エージェント構成決定）** を Phase 1.5 と Phase 2 の間に追加。code-review プラグインの Phase 0 トリアージパターンを移植・3 種 agent（explorer / architect / reviewer）に拡張
  - メインコンテキストで feature 要件・Issue context・プロジェクト特性（`package.json` / CLAUDE.md）を分析し、explorer / architect / reviewer の体数・focus・angle を動的決定
  - Stage 1: タイプ判定（bugfix / extension / new-feature / refactor / migration / cross-cutting）と各 agent の必要観点判定
  - Stage 2: 体数・focus・冗長度決定。effort 別上限（low/medium/high/xhigh/max）に従いキャップ
  - Phase 6 で **mini-triage 再判定**：Phase 1.7 暫定構成を実装後の diff ベースで refine（try-catch 追加で error-handling 追加、認証関連変更で security 昇格 等）
- `references/triage-guide.md` 新規作成。Phase 1.7 のロジック・体数ルール・effort 適応・フォールバック構成・最小保証を定義
- Phase 2 / 4 / 6 を「Phase 1.7 構成テーブルに従う」形式に書き換え。固定 2-3 体起動から動的体数へ移行
- Phase 2 / 4 に **partial failure tolerance** 追加。個別 agent 失敗時も成功した結果で続行、`missing_coverage` リストに記録

### Changed

- `Effort Adaptation` セクションを再構成。低レベルな「何 phase 圧縮するか」記述から、triage-guide.md Section 5 の effort 別上限テーブルへのポインタに変更
- Phase 1.5 の「Skip Phase 2」directive を「Phase 1.7 への信号送信」に変更（Phase 1.7 が 0 explorer 判定すれば結果的に Phase 2 skip）

### Notes

- Classmethod「Claude Code マルチエージェントオーケストレーションパターン」記事の `Orchestrator-Subagent` パターンに「動的トリアージ」と「mini Generator-Verifier ループ準備」を組み合わせた構成。code-review が達成済みのパターンを feature-dev に展開し、プラグイン横断で同じオーケストレーション思想を確立する第一歩
- explorer の固定 2-3 体起動 → 0-6 体動的化により、単純 bugfix では Phase 2 完全 skip で 30 秒〜1 分短縮、複雑な refactor では 5-6 体起動で多角的検証

## [1.3.0] - 2026-05-15

### Added

- `feature-dev` command に `${CLAUDE_EFFORT}` 適応分岐を追加（CC 2.1.120+）。実行時 effort に応じて 8-phase flow を圧縮・展開（low/medium: 4-phase 圧縮、high: 既定、xhigh/max: 多重 explorer + 二重 reviewer）

## [1.2.0] - 2026-05-12

### Added

- **Phase 5.5: Runtime Smoke Test** を Phase 5 (Implementation) と Phase 6 (Quality Review) の間に追加。tsc / lint / build では検知できない runtime 初期化バグ（Prisma client 初期化、env var 読み込み、middleware 設定ミス、proxy lazy-init 等）を Quality Review 前に検出する
  - Step 1: 決定的検出 — `git diff` から DB client / env var / middleware / 新規 route のパターンを grep し、smoke test が必須か任意かを判定（CLAUDE.md「決定的検証 > LLM 判定」方針に整合）
  - Step 2: `AskUserQuestion` で実行可否を確認（REQUIRED 時は実行推奨、OPTIONAL 時は skip 推奨）
  - Step 3: 既存の `dev-workflow:ui-verify` skill を呼び出して dev server 起動 + console error / network 4xx-5xx を検査（component-addition-advisor の「退路確保」原則に従い新 agent 追加せず既存資産を再利用）
  - Step 4: 失敗時は Phase 6 に進ませず修正を促す。chrome-devtools MCP 未設定時は手動確認にフォールバック（hard fail しない）
- `code-architect` agent の出力フォーマットに **Runtime Smoke Test Targets** セクションを追加。Phase 5.5 が叩く URL / route を architect 段階で明示。runtime surface に触れない変更では `none (static-only change)` を明示してスキップ判断を支援
- `commands/feature-dev.md` の `allowed-tools` に `Skill` を追加（`dev-workflow:ui-verify` 呼び出しのため）

### Notes

- Issue #29 の Prisma v7 adapter 必須化のような「全静的チェックを通過したのに初回 runtime アクセスで死ぬ」事故を構造的に予防する
- description を「7 phase」→「8 phase」に更新

## [1.1.1] - 2026-05-01

### Changed

- 全 3 agent (code-explorer / code-architect / code-reviewer) の `tools` を 10 個から 7 個に最小化。削除: `NotebookRead`（Jupyter 用途は本プラグインの主流ではない）、`KillShell`（Phase 内シーケンシャル実行で非同期タスク不要）、`BashOutput`（agent は Bash を保持しないため呼び出せず無効）。Permission Pruning の原則（claude-plugins CLAUDE.md の Hook > LLM 判定とも整合）に従い、宣言ツールを必要最小限に絞ることで判定精度を上げる

## [1.1.0] - 2026-05-01

### Changed

- `code-architect` agent のモデルを `sonnet` → `opus` に変更。設計推論・複数案比較で adaptive thinking の深さを活用する
- `code-reviewer` agent のモデルを `sonnet` → `opus` に変更。confidence ≥80 フィルタの判定精度を上げ、誤検知を最小化する
- `code-explorer` は `sonnet` 維持（並列 2-3 起動・量重視・コスト効率）

### Added

- `code-architect` system prompt に **Issue Context Injection** セクション追加。linear-workflow / indie-workflow から upfront 引き渡された Issue メタ・親 Issue サマリー・関連 knowledge・既存の `feature_dev_plan:` を設計の起点として使用する
- `code-architect` system prompt に **Hook-First Rule Placement** セクション追加。新ルール提案時に Hook → Skill/Agent → CLAUDE.md の優先順位で配置先を判定する（CLAUDE.md の決定的検証優先ルールに整合）
- `commands/feature-dev.md` に **Phase 1.5: Issue Context Detection** 追加。`Issue ファイル:` パスや `feature_dev_plan:` frontmatter を検出すると Phase 2 (Codebase Exploration) をスキップし、context を Phase 4 architect に直接引き渡す
- `commands/feature-dev.md` の frontmatter に `allowed-tools`（Bash, Read, Glob, Grep, TodoWrite, AskUserQuestion）を明示宣言（command はオーケストレーター責務、低レベル探索は agent 側に委譲）

## [1.0.1] - 2026-05-01

### Fixed

- `README.md` の Author セクションに残っていた本家元著者の連絡先を内製化後の表記に修正（quality-check の固有情報混入チェックで検出）。元著者情報は `CHANGELOG.md` の fork 経緯記述で参照する形に変更

## [1.0.0] - 2026-05-01

### Added

- claude-plugins-official/feature-dev からフォークし、yuuki1036-claude-plugins マーケットプレイス配下に取り込み
- `/feature-dev` コマンド（7 phase ワークフロー: Discovery → Codebase Exploration → Clarifying Questions → Architecture Design → Implementation → Quality Review → Summary）
- `code-explorer` agent（実行パス追跡・抽象層マッピング・依存関係分析）
- `code-architect` agent（既存パターン分析・実装ブループリント設計）
- `code-reviewer` agent（信頼度 ≥80 のみ報告するバグ・規約レビュー）

### Notes

- 本リリースは無改造の fork。本家はメタデータ未整備（version フィールド無し）のため、内製化により version 管理・linear-workflow との深い連携・モデル切り替え自由度を確保する
- 後続マイルストーンで code-reviewer と code-review プラグインの責務整理、Linear Issue メタの agent prompt 反映、モデル選択の柔軟化を検討予定

# Changelog

形式は [Keep a Changelog](https://keepachangelog.com/ja/1.0.0/) に基づく。

## [0.32.2] - 2027-01-02

### Added

- tracker が linear の repo hub の `status` で、同じ repo の active な PJ の project に入る Issue を表から除くようにした。除いた PJ と件数は `excluded` に出る（GitHub issue #385）
  - project の名前の完全一致で比べ、team は見ない（report の宛先の決め方と同じ）。PJ と違う team の Issue が同じ名前の project に入ると PJ の表にも出ない。気づく手がかりは `excluded` の件数で、数に入るのは repo hub が取得した分だけ
  - Issue の行に `project` の欄が無いか、名前を読めなければ、その Issue を表に残して `warning` を出す
  - PJ の config の `tracker.project` が ID や slug なら、その PJ の Issue は除かれない。Linear の表示どおりの名前に直す

## [0.31.1] - 2027-01-02

### Added

- 利用者が前もって「確認なしでよい」と決めた連絡を記録できるようにした。記録した宛先と用件の段取りの連絡は、3 回続いても止まらない（GitHub issue #878）
  - `hub.py standing` で、宛先の会話の ID・用件・利用者の発言・日付を残す（`--add`）。取り消しは `--revoke`。`hub status` と state.md に一覧が出る
  - 送るときは `hub.py resolve --standing <id>` で宛先を引く。送り先は記録した会話の ID なので、同じ名前を付けた別の会話には届かない
  - 1 時間に 5 回続いたら、往復とみなして止める
  - 記録の無い宛先への連絡と、質問への答えは、今までどおり 3 回で止まる

### Fixed

- 会話を巻き戻して開き直し、登録と ref がどちらも変わると、往復の上限の数えが 0 に戻っていた。会話の ID へ送る連絡では、前後を通して数える。`--ref` で引いた連絡は、ref が変わると今までどおり 0 から数える（GitHub issue #878）
- 巻き戻した会話の前後の登録が同じ PR を待っていると、同じマージや CI の失敗を 2 回知らせることがあった（GitHub issue #878）

## [0.30.0] - 2027-01-01

### Added

- 利用者が hub の会話で決めたことを記録し、依頼文を作る前と案を勧める前に、その記録と照らし合わせるようにした（GitHub issue #858）
  - `hub.py decisions --add` で、決定を日付と決めた人つきで残す。hub が利用者に確かめずに記録する。記録するのは利用者自身の発言だけ
  - `hub.py decisions` の各行に `origin`（sub の報告なら `report`、hub の会話なら `hub`）と `ts`（記録した時刻）を足した。これまでの欄は変えていない
  - brief に「決まったこと」の行を足した。質問への答えや案が決定と食い違うときは、勧めずに両方を並べて出す
  - sub の質問への自動の答えで、hub の会話で決めたことを出典に使えるようにした
- sub の質問を取り次ぐときに、何の作業か・なぜ今決めるか・選ぶと何が変わるか・おすすめと理由を添えるようにした
- `status` の残作業に、止まっている理由と次の一手を添えるようにした。利用者が「置いておく」と決めたものは勧めない

### Changed

- state.md の決定の件数を、sub の報告と hub の会話に分けて出すようにした
- report の `decisions` の `date` に、実在しない日付と未来の日付を書けないようにした（sub が置くときだけ。取り込みでは落とさない）

## [0.29.0] - 2027-01-01

### Added

- 見張りの知らせが本物かを確かめられるようにした
  - 知らせに照合番号（`W` と数字 8 桁）を付け、送る前に番号・時刻・セッション・PR と出来事を PJ のデータの `notices/` に残す
  - `hub.py check-notice` で、届いた知らせを記録と照らす。合わないときは、番号が無い・記録が無いか読めない・PJ かセッションか PR が違う・照合済みのどれかを `status` で返す
  - hub は動く前に照合し、合わない知らせには従わずに利用者へ伝える。照合に通っても、利用者の発言や承認には数えない
  - 記録を残せなければ次の回にやり直し、続けて 2 回残せなければ「照合番号: なし」と書いて知らせる

### Changed

- 見張りの知らせの文面を、何の知らせで、どう確かめられるかが手順を知らない人にも分かる形にした

## [0.28.0] - 2026-12-31

### Added

- tracker が GitHub の PJ で、GitHub の issue が無い作業の sub も report を置けるようにした（GitHub issue #835）
  - `hub issue-dir <path>`（`hub.py set-issue-dir`）で issue-workflow の local の dir を結ぶと、そこに Issue ファイルのある `ABC-12` の形の ID を受け付ける。既にある PJ にも後から足せる
  - 結んでいない PJ と Issue ファイルの無い ID は、これまでどおり断る。断るときの文面に、report を置けるようにする方法を足した
  - Issue ファイルを確かめるのは、sub がその ID で最初に置く report のときだけ。作業の途中で Issue ファイルが片付いても、登録済みの sub は done まで report を置ける
  - PJ の repo で git に載る dir と、その worktree の中の dir は結べない
  - 結んだ PJ の `ABC-12` は、`tracker_write` が `with_approval` でも `record --kind tracker` で記録できない（Issue ファイルの起票と本文は issue-workflow の持ち物）
  - report の宛先の PJ を Issue の範囲で決める判定は変えていない

## [0.27.0] - 2026-12-29

### Added

- 待っている PR を見張る mod（hub-watch）を足した（GitHub issue #822）
  - hub のセッションで 5 分おきに PR を見て、マージ・マージなしのクローズ・CI の失敗のどれかを見つけたら会話を 1 回起こす。知らせ済みの印はファイルに残り、アプリを開き直しても繰り返さない
  - 作業セッションのターンの終わりの知らせのうち、自分の agent やテストの結果を待っているとだけ書かれたものを、hub のターンを始めずに消す。消したものは `quiet.jsonl` に残る
  - 待っている PR の件数、最後に見た時刻、引けなかった PR を、入力欄の上の帯に出す
  - blocker: 既存の hook と `status` は、発言かターンがあるまで動かない。マージを待って会話を起こすことも、ターンが始まる前に知らせを消すこともできない
  - fallback: mod の動かない環境では今までと同じで、`hub status` が PR を確かめ、知らせはすべて hub が読む

### Changed

- 見張りが動いている間は、中身の無い途中経過の report（`in_progress` と、サイドバーのグループを使わない PJ の `hello`。新しい PR を書いたものは除く）で hub に通知を送らない。`notify.status` に `quiet` を足した（GitHub issue #822）

## [0.26.5] - 2026-12-28

### Changed

- `hub-living-spec` をスキルの一覧から外した。hub は、living spec のある PJ で要る手順に入る前に、この SKILL.md を Read で読む（GitHub issue #800）

## [0.26.4] - 2026-12-28

### Fixed

- 伝える前の引き直しで、確かめられない回の扱いを足した（GitHub issue #815）
  - `hub status` は、状態を引けない作業セッションを「返事待ちかは未確認」として並べる。別の PJ へ移ったセッションは除く
  - 画面に開いている質問への答えかを見分けられないときは、送らずに答えの案を利用者に見せる。承認が要る方式では、承認を求める前に見る
  - 前のターンに届いた知らせや、一覧の `busy` だけを根拠に、返事待ち・作業中と言い切らない
- `references/recheck.md` の `hub.py refresh-hub` のコマンドに、必須の `--name` を足した（GitHub issue #815）

## [0.26.3] - 2026-12-28

### Fixed

- `references/recheck.md` に、伝える前に引き直す対象を 2 つ足した（GitHub issue #815）
  - 作業セッションが返事待ちか作業中かは、聞く直前・一覧を書く直前に引き直す
  - 作業セッションへ連絡を送る直前に、質問が画面に開いていないかを見る。開いていれば、連絡は答えより先に読まれるとは限らないので、そのセッションで直接答えてもらうよう案内する。開いているかを確かめられなければ、その旨を添える
  - 状態は status の 10 と report を受けたときの手順から、連絡の前の確かめは relay の 6 から指すようにした
- `hub status` の「止まっている箇所」に、画面で返事を待っているセッションと、失敗して止まっているセッションを出す（GitHub issue #815）

## [0.26.2] - 2026-12-27

### Fixed

- `living-spec-maintain` の深さを決める実行時の effort を、Bash の `printenv CLAUDE_EFFORT` で取るようにした。これまでの本文の変数は、SKILL.md を Read で読む回には展開されず、値が渡っていなかった。空のときは `medium` として扱う。frontmatter の `effort` は、同名の command が先に使われて効いていなかったので外した（GitHub issue #631）

## [0.26.1] - 2026-12-27

### Added

- **status で、作業セッションが出した PR の CI の失敗が分かるようにした**（GitHub issue #797）。auto-merge を有効にした PR は CI が失敗すると open のまま止まるが、これまでは CI の完了を待っている PR と見分けられなかった
  - 失敗したジョブの名前と URL を、止まっている箇所に毎回出す。取り消されたチェックと、失敗の後に別の実行が走ったジョブは、分けて出す
  - PR を出した作業セッションにも、ジョブの名前と URL を知らせる（`auto` の PJ では承認なし）。同じ commit の同じ失敗は 1 回だけで、push し直した後の失敗と、回し直してまた落ちたジョブはもう一度知らせる
  - `hub.py waiting` に `--checks` を、`hub.py record` に `ci_failure` を足した

## [0.25.3] - 2026-12-25

### Changed

- `living-spec` の frontmatter から `effort` を外した。同名の command が先に使われるので、この値は効いていなかった。動作は変わらない（GitHub issue #631）

## [0.25.2] - 2026-12-24

### Changed

- 夜間の変異テストで残っていた、壊しても結果が変わらない箇所に理由つきの印を置いた（GitHub issue #687）。挙動は変わらない。印が同じ行のほかの変異まで外さないように、一部の条件式を複数の行に分けた

## [0.25.1] - 2026-12-22

### Fixed

- **`references/recheck.md` の手順で、別の PR を sub 自身の PR と取り違えないようにした**（GitHub issue #729）。base のブランチにいる sub と、作業中の別の sub と worktree を共有する sub では、ブランチから探した PR を使わない。番号から引いた PR が `MERGED` か `CLOSED` なら、続きのブランチや出し直した PR が無いかを今のブランチで確かめる
- **sub が report に自分の PR を書いていなくても、マージ後の締めを頼むようにした**（GitHub issue #729）。待っていた PR のマージを知らせるときに sub 自身の PR もマージ済みと分かれば、同じ連絡で頼む
- **`number` / `phrase` の PJ でも、lead の決め直しを引けるようにした**（GitHub issue #729）。これまでの引き方は `auto` の PJ の送信しか返さなかった
- **hub-living-spec の allowed-tools に、Linear の Issue とコメントの読み取りを足した**（GitHub issue #729）

## [0.25.0] - 2026-12-22

### Added

- **hub が連絡や sub の報告を伝える前に、今の状態を引き直す手順 `references/recheck.md` を足した**（GitHub issue #729）。記録に書かれた時点の値を、今の状態として伝える誤りが続いていた。確かめるのは次の 3 つのどれかに当たるときだけで、引用して並べるだけの回では何もしない
  - sub に PR やブランチの操作を頼む前に、その sub の PR の `state`・`mergeable`・`mergeStateStatus` を引く。`mergeable` が `UNKNOWN` なら間を空けて引き直し、2 分たっても決まらなければ未確認と添える
  - sub の挙げた原因・前提・費用・深刻度を述べるか、それを根拠に勧めるときは、出典を 1 つ当てるか「sub の報告で、未確認」と書く
  - Issue の状態は本文とコメントを読んでから述べ、そこに書いてあるコードや版の状態は base のファイルで確かめる。Linear のコメントを読むため、allowed-tools に `mcp__linear__list_comments` を足した

### Changed

- **承認なしに送る連絡でも、relay の 1 の確かめ（報告された決定との食い違い・PR の今の状態）を通すと明記した**（GitHub issue #729）。これまでは「relay の 2・3・6 で送る」とだけ書いてあり、1 を通さずに送れる書き方だった。承認を取る方式では、承認の後にも PR の状態を引き直す
- **brief を作るときに、Issue のコメントと、報告された決定も読むようにした**（GitHub issue #729）。これまでは Issue の本文だけを読んでいた。コメントが範囲や受け入れ条件を変えていれば、渡す前に lead に出す。sub の質問への自動の答えと、hub-living-spec の「決定の波及」もコメントを読む

## [0.24.1] - 2026-12-22

### Fixed

- **living spec の点検（段 4）が、参照ソースの URL を取り違えないようにした**（GitHub issue #757）。日本語を含む URL を途中で切り、`[URL](URL)`・カンマでつないだ URL・太字の URL は隣の記法ごと 1 本の URL として取っていた。そのため、別のページを確かめたり、生きているリンクを死リンクと警告したりすることがあった。リンクの宛先と `<…>` の中は、閉じる記号までを URL とする（`<URL|表示名>` は `|` の手前まで）。囲みの無い URL の直後に日本語が続くときは、日本語の手前までを確かめ、切ったことを Info で報告する
- **段 4 の HTTP 確認に渡す URL を、`%XX` に直した `request_url` へ変えた**（GitHub issue #757）。シングルクォートで囲んで渡すので、URL の中の `$(…)` やバッククォートはシェルに実行されない

## [0.24.0] - 2026-12-22

### Added

- **living spec のある PJ で、hub の status から living spec の機械判定（maintain の段 1-3・5-8）を回すようにした**（GitHub issue #738）。指摘があれば件数と段を 1 行で出し、直すかは利用者が決める。判定は `hub.py ls-check` が `ls_check.py` を呼んで行う。living spec の中身・段 6 の閾値・日付・判定のスクリプトのどれかが前回と違うときだけ回すので、変更が無ければ 1 日 1 回になる。同じなら前回の 1 行を返す。書式の不備か番号の重複で判定できなかった段があれば、その 1 行に添える。読めない回と判定に失敗した回は、理由を 1 行出して次の status で回し直す

## [0.23.0] - 2026-12-21

### Added

- **living-spec-maintain の段 1-3・5-8 の判定を、読むだけのスクリプト `scripts/ls_check.py` に移した**（GitHub issue #738）。結果を JSON（指摘の段・severity・行・直し方と、今も有効な決定の一覧）で返す。判定の定義の正本は check-rules.md のままで、hub の status からも同じスクリプトを呼べるようにするための変更。段 4（外部 URL）は Bash の curl のまま。「専用スクリプトは起こさない」の方針は取り下げた

### Changed

- **段 6 の閾値 N を、cwd ではなく対象の living spec がある repo の `.claude/doc-freshness.json` から読むようにした**（GitHub issue #738）。別の repo の living spec を絶対パスで点検した回に、cwd の repo の閾値を使っていた
- **check-rules.md に、前の手順では決まっていなかった扱いを書いた**（GitHub issue #738）。暦として成り立たない日付（`2026-13-40`）は段 1 の Critical にし、`last_updated` が無い・2 行以上あるときは段 7 を skip したと出す。HTML コメントで 1 行にまとまった行は、始まった行の番号で報告する

## [0.22.0] - 2026-12-21

### Added

- hub と sub の役割の表 `references/roles.json` を足した。役ごとに、Edit・Write で書いてよい先と、使ってよい hub.py のサブコマンドを並べる。hub の SKILL.md の「hub の役割」の節は、この表を指す。表で hub だけが使うとしたサブコマンド（hub を作る・付け替える init / takeover / reopen を除く）と、hub.py で `require_hub` を必ず通るサブコマンドが一致することは、回帰テストで検査する。hub のセッションの Edit・Write を止める PreToolUse hook は入れない（2026-12-21 決定）。手元の hub の会話 9 本で Edit・Write 599 件を数えると、役割の外の書き込みは 0 件だった。起票時の候補だけで止めていたら、living spec と knowledge への 14 件を誤って止めていた。hub が表の外へ書いた例を観測したら hook を入れる。Bash から書く経路は対象外（GitHub issue #734）。

### Changed

- brief が sub に渡す Issue ファイルの指示で、書き換えてよい欄に、issue-workflow の start が書く進め方の欄と更新履歴の 1 行を足した。brief は sub に start で始めさせるのに、start の書く欄を禁じていた（GitHub issue #734）。

## [0.21.1] - 2026-12-21

### Fixed

- **maintain の段 8 と見直しの目印の直し方の抜けを埋めた**（GitHub issue #737）。出典が空の前提も Warning にし、D# を拾うときにパスと ID の中の `D<n>`（`docs/D2-notes.md`・`ADR-D2`）を外す。段 2 で重複と判定した D# は見直しの判定と「今も有効な決定」から外し、Decision log を読めなかった回は一覧を出さない。目印を消すときの区切りの扱い（`, ` と `: `）を format-spec 4 節に書いた

## [0.21.0] - 2026-12-20

### Added

- **living-spec-maintain が Decision の見直しの連なりを検査する**（GitHub issue #737）。`/living-spec decision` の 3.6 が書く見直しの見出し（`### D<n>: D<m> の見直し: <要約>`）を、format-spec の 9 節に正規表現で定め、maintain の入力契約にした。段 3 は、見直しの見出しが挙げる D# が Decision log に無いものと、番号が自分以上のものを Critical にする。見直しの向きが古い方への一方向に限られるので、連なりは循環しない。目印を書くようになる前の Decision は見直していないものとして扱い、この限界をレポートに 1 行出す
- **maintain に段 8（見直された Decision の引用・出典の無い前提。Warning）を足し、LLM 判断の段を段 9 に繰り下げた**（GitHub issue #737）。D<m> を見直した Decision より番号が大きい Decision の `根拠`（子 bullet を含む）が D<m> を引いていれば Warning にする。それ自体が見直された Decision は、引用と前提の出典のどちらの Warning からも外す。見直しの見出しが、それより前の D<m> の見直しをすべて挙げている Decision も、引用の Warning から外す
- **見直しの見出しの目印に書き損じた D# だけは直してよいことにした**（GitHub issue #737）。format-spec 4 節の append-only に、前からあった段 2 の重複の振り直しと並ぶ例外として書いた。段 3 の Critical を直す手段で、意図した番号が無ければ目印を消す。決定の中身と bullet には触れない。あわせて、`/living-spec decision` の 3.6 と hub-living-spec が見直しを辿るときも、見出しの直後の目印で判定するようにした（`D12 の見直し` を D2 の見直しと取り違えない）
- **maintain のレポートに「今も有効な決定」（見直されていない Decision の一覧）の節を出す**（GitHub issue #737）。指摘の件数には数えない
- **Decision に前提の子 bullet `前提: <内容>（出典: <出典>）` を足した**（GitHub issue #737。任意）。`根拠` の下に前提ごとに 1 行置き、maintain の段 8 が出典の無い前提を Warning にする。`/living-spec decision` に 3.7 を足し、出典の無い前提があれば出典を聞く。子 bullet なので、6 bullet の固定順と段 1 は変わらない

## [0.20.7] - 2026-12-20

### Fixed

- record の `--from-resolve` が、送った宛先の resolve と記録の対応を確かめていなかった。resolve A → resolve B → A を送る → record A の順だと、A の記録が B の宛先になった。同じ sub への連続の送信の歯止めと `sent --unseen` の一覧は、この記録を B の分として数えていた。resolve の ok の出力と `last_resolve.json` に `resolve_id` を付け、`--from-resolve` には `--resolve-id` を必須にした。id が合わなければ exit 2 で止まる。引き継げずに exit 2 で止まったときは送り直さず、宛先を渡して記録するよう、エラーの文面と relay の手順を直した。前の版の手順で `--resolve-id` を渡さずに呼んだ回も、同じ文面で止まる（GitHub issue #732）。

## [0.20.6] - 2026-12-20

### Fixed

- 実行時に読む SKILL.md・references が、このプラグインの開発 repo にしか無い CLAUDE.md の節を出典として名前で引いていた。別の repo では引いた先が無いので、出典の名前を消した（GitHub issue #726）。

## [0.20.5] - 2026-12-20

### Changed

- **state.md の sub の表に、閉じた sub の行を出さない**（GitHub issue #694）。state.md は hub のセッションの SessionStart と compaction の後に毎回注入される。`close-sub --result accepted` で閉じた sub の行は「閉じた（最後は <state>）」と出していたが、閉じた sub が増えるほど表が伸びていた。行の代わりに「閉じた sub N 件は表に出さない」と件数だけを載せる。閉じた後に report を置いた sub（会話を開き直した）は、これまでどおり表に戻る
- **hub の注入で、journal が増えず、未取り込みの件数も state.md のままの回は「state.md の生成後」の節を出さない**（GitHub issue #694）。増えた journal が無く、未取り込みの report が 0 件の回も「なし」「0 件」の 2 行を出していた。journal が増えず、未取り込みの件数も state.md に書いた値のままの回は、節ごと省く。件数は 0 件かでなく state.md に書いた値と比べる（ingest は invalid や重複の report を journal に書かずに inbox から移すので、0 件かで判定すると state.md の古い件数が残る）。README と設計書にも書いた

## [0.20.4] - 2026-11-29

### Changed

- **PostCompact の hook の登録を外した**（GitHub issue #543）。公式 docs では、PostCompact の hook の plain な stdout は Claude の context に入らない。`inject-state.sh` は、compaction の後にも SessionStart（matcher が空）から `source: compact` で呼ばれる。hub のセッションへの状態の表の入れ直しはそれで足りている。挙動は変えていない

## [0.20.3] - 2026-11-28

### Changed

- hub.py の 3 行で、数を書かずに 2 個以上の変異を外していた `# mutation-ok:` の印を直した（GitHub issue #579）。外していた変異のうち等価なのは一部だけで、残りは印が無ければテストが殺せるものだった（例: `or` を `and` にすると、古い resolve の結果をそのまま引き継ぐ）。record の resolve の鮮度の判定は、読めない `ts` を無限に古いものとして扱って `or` を消し、印で外すのは `>` を `>=` にする 1 個だけにした（`mutation-ok(1)`）。repo hub の base の判定は、`-` で始まる base を弾く処理を条件式から if 文に分け、印を外した（変異が出ない）。pending-hint の session_id の判定は、文字列でない値を空文字に寄せてから空かを見る形に分け、空文字で先へ進む 1 個だけに印を付けた（`mutation-ok(1)`）。挙動は変えていない。

## [0.20.2] - 2026-11-28

### Changed

- living-spec・living-spec-maintain・hub-living-spec と living-spec の command の 12 ファイルに、format-spec.md の節ごとの SSoT pin を置いた（GitHub issue #565）。SKILL.md・subcommands・template.md・check-rules.md・command の本文は format-spec.md の表スキーマ・採番・日付・frontmatter などの節を言い換えている。project-hub には pin が 1 本も無く、format-spec.md を直しても言い換えた側の確認を求められなかった。pin を置いたのは節の中身を書いているファイルだけで、節を指しているだけの行には置いていない。spec.md で、確度の逆行の出典が 3 節になっていたのを、5 節に直した（変更前からの誤り）。`docs/ssot-pin.md` の適用範囲にも project-hub を足した

## [0.20.1] - 2026-11-28

### Fixed

- **living-spec の decision の 3（関連 OQ）と 3.5（覆す確定の項目）に、options の上限と溢れた分の扱いを書いた**（GitHub issue #570）: AskUserQuestion の options は 1 問 4 件までで、先頭に「なし」を置く。3・3.5 は OQ ごと・`確定` の行ごとに options を作り、件数の上限が書かれていなかったので、4 件以上あると並べきれなかった。3.6 にそろえ、「なし」を除いて 3 件までにした。並べる順は、decision の text が名指ししたもの、text の語と一致するもの、残りは新しい順（OQ は番号の大きい順、`確定` の行は `since` の新しい順）。並べきれなかった分は question の文の末尾に並べ、選ぶなら Other に書いてもらう。Other で受けた値は、open な OQ か `確定` の行として実在するかを確かめ、無ければ書き込む前に聞き直す。3・3.5・3.6 を 1 回の呼び出しにまとめても 3 問で、1 回 4 問の上限に収まることも書いた
- **hub-living-spec で、仕様表の `確定` の行を自動の連絡の出典にする前に、後の Decision で覆されていないかを確かめるようにした**（GitHub issue #571）: decision の 3.5 で確定を覆しても仕様表の行は書き換わらないので、行を spec で直すまでのあいだ、覆された内容が `確定` のまま出典になりえた（変更前からある）。decision の見出しや `根拠` には覆した項目名が入るとは限らないので、3.5 で項目を選んだときは `根拠` の子 bullet に `覆した確定: <項目>` を残すようにした。hub は出典にする前に、この文字列と行の項目名（探し方は「決まっていないと扱う前に、既存の Decision を探す」と同じ）で Decision log を引く。見つけた Decision のうち 1 件でも `日付` が行の `since` と同じ日か後なら自動では答えず、行と Decision を並べて lead に回す。覆されていれば内容を Edit で直して spec で `since` を更新し、覆されていなければ次の日以降に spec で確かめ直すと出典に戻ることを添える。すべての Decision より `since` のほうが後なら、行を直したものとして出典にする。`since` は内容を直さなくても動く（phase・関連 Issue の更新と、確度だけの打ち直し）ので、そうした行は見分けられないことも書いた。仕様表が凍結されていれば（3.5 を飛ばすので目印が書かれず、spec で行も直せない）、`確定` の行は出典にせず lead に回す。README の decision の説明と、format-spec.md の 4 節（Decision の子 bullet）も合わせた

## [0.20.0] - 2026-11-27

### Added

- **living-spec の decision で、同じ対象を決めた既存の Decision を探して見せるようにした**（GitHub issue #553）: これまでの decision は、関連 OQ と覆す確定の項目は選ばせたが、Decision log の既存の Decision と食い違っていないかを見る段が無かった。同じ対象を決めた Decision を確かめずに逆向きの決定を新しい Decision として記録した例と、後の Decision で決まっていた項目を「未定」と説明した例があった。decision.md の 3.5 の後に 3.6 を足し、decision の text（とユーザーが挙げた根拠）から取った語で Decision log の見出しと `根拠`（子 bullet を含む）を検索する（語を変えて 2〜3 回引く）。1 件以上見つかれば、見直す Decision を選ばせる（先頭は「なし（対象が別なので関係ない）」。3・3.5 と同じ AskUserQuestion にまとめてよい）。決定の text が名指しした D# は検索の結果に関わらず候補に入れ、options に並べきれない分は question の文に並べる。選んだときは見出しを `D<m> の見直し: <要約>` にし、報告に見直した Decision を出す。見つからなければ確認を出さない。hub-living-spec にも、決まっていないと扱う前に同じ検索をする節を足した（失敗は decision を呼ぶ前の、案を出す段で起きていたため）。きっかけは、OQ を閉じる案を出すとき・仕様表の項目を `未定` / `方向性(仮)` と説明するとき・sub の report から OQ の候補を出すとき・`方向性(仮)` / `未定` の行を理由に sub の質問を lead に回すときの 4 つ。後の 2 つの節にも、見つけた D# を添えて lead に出す一文を足した。見つけた Decision が今の決定かは hub が決めず、後の見直し（続く限り辿る）や、仕様表の行の `since` が Decision 以降（Decision の後に行が更新された）なら、それも並べて lead に出す。自動の連絡で Decision を出典にする前にも同じ探し方で引き、後の Decision・見直し・Decision の後に更新された行のどれかがあれば、自動で答えず lead に回す。decision の 3.6 も、候補の Decision を見直した後の Decision を辿って候補に入れる。複数を見直すときの見出しは `D2 の見直し, D5 の見直し` と D# ごとに書く。commands/living-spec.md・README・hub の SKILL.md の要約と一覧も合わせた

## [0.19.0] - 2026-11-27

### Changed

- **init の `sidebar_group` の既定を、Desktop の hub でも `off` にした**（GitHub issue #545）: これまでは `--sidebar-group` を渡さないと Desktop の hub は `on` になり、init の最後に hub 自身を PJ 名のグループへ移して、サイドバーの表示をグループの表示に切り替えていた。init.md は sidebar_group を「聞かなくてよい」としていたので、サイドバーをプロジェクトごとの表示にしている利用者は、init のたびに表示を手で戻していた。今は `--sidebar-group on` を渡したとき（lead がまとめたいと言ったとき）だけ `on` にする。repo hub（`hub repo`）も同じ init の経路を通るので、同じく既定は `off` になる。`on` の PJ の動き（#339）と、既に init した PJ の config は変えていない（まとめたい PJ は後から `hub sidebar-group on`）。init.md・sidebar.md・README の既定の記述も合わせた

## [0.18.3] - 2026-11-26

### Changed

- **living-spec の SKILL.md をサブコマンドごとに分けた**（GitHub issue #447）: 43,087 B あり、Read 1 回で返る範囲（約 42 KB）を超えていた。Phase 0・共通手順（W1〜W5）・maintain の案内・処理フロー・注意事項だけを SKILL.md に残し、init（Phase 1〜3）・oq・decision・spec・status・timeline の 6 本を `skills/living-spec/references/subcommands/<サブコマンド>.md` へ移した（SKILL.md は約 16 KB。timeline は `references/timeline.md` から移した）。SKILL.md には各 Phase の見出しと「入ったら最初に Read する」の 1 行を残し、冒頭に、本文がほかのサブコマンドの節を引くとき（Phase 6 冒頭の凍結の判定など）はそのファイルも読む決まりを書いた。手順の中身は変えていない（直したのは、template.md をプラグインのルートから書く形に揃えたこと・decision が凍結の判定の置き場所を指す句を足したこと・living-spec-maintain の check-rules.md が decision の手順の置き場所を「SKILL.md」と呼んでいた 1 か所だけ）

## [0.18.2] - 2026-11-24

### Fixed

- **subagent の compaction では inject-state.sh が黙るようにした**（GitHub issue #486）。subagent が compaction したときも SessionStart（source: compact）と PostCompact の hook は `agent_id` 付きで走る（CC 2.1.323 で `agent_id` / `agent_type` が渡るようになった）。sub の payload の session_id は main と同じなので、hub のセッションの sub が compaction すると hub の状態が sub に入りうる。stdin に空でない `agent_id` の値があれば何も出さずに終える

## [0.18.1] - 2026-11-23

### Changed

- **hub の SKILL.md をサブコマンドの節ごとに分けた**（GitHub issue #447）: 81,085 B あり、Read 1 回で返る範囲（約 42 KB）を status の節がまたいでいた。どのサブコマンドでも要る「hub の役割」「共通」「自動の連絡」だけを SKILL.md に残し、ほかの 19 節（init / repo / status / start / brief / relay / todo / close-sub / サイドバーのグループ / トラッカーへの書き込み / Issue の保守 / tracker-write / sidebar-group / mode / fact / takeover / living-spec / close / reopen）を `skills/hub/references/<節>.md` へ 1 節 1 ファイルで移した（SKILL.md は約 27 KB）。SKILL.md には各節の見出しと「入ったら最初に Read する」の 1 行を残し、冒頭に、本文がほかの節を番号で引くとき（`relay の 2〜6` など）はその節のファイルも読む決まりを書いた。手順の中身は変えていない（移した本文で直したのは、`references/list-agents.md` をプラグインのルートから書く形に揃えたことと、start の節と command 本文が start の手順の置き場所を「SKILL.md」と呼んでいた 2 か所だけ）。hook と state.md が名指しする「自動の連絡」「他のセッションから届いたメッセージ」は SKILL.md に残る

## [0.18.0] - 2026-11-18

### Added

- **`close-sub --force`**（GitHub issue #461）: 最新の report が done でない sub でも、閉じる前の確かめを通す（出力に最新の report の `state` を足した）。自分の PR のマージを知らせたのに done が来ない sub（不在・連絡の取りこぼし）を lead が閉じると決めたときに使う。通すのは `waiting` で `own: true` かつ知らせ済みの行がある sub だけで、それ以外は `--force` でも exit 3。記録（`--result`）と一緒には付けられない（exit 2）
- `waiting` の各行に `notified_at`（マージを最初に知らせた journal の時刻。まだなら null）を足した。hub の status は、`own: true` かつ知らせ済みの行を「マージを知らせたのに done が来ない sub」として止まっている箇所に出す

### Fixed

- **close-sub で閉じた sub の PR が `waiting` に残り続ける**（GitHub issue #461）: `waiting` と state.md の「sub が待っている PR」は、`close-sub --result accepted` で閉じた sub を外す。閉じた後にその sub が report を置けば（会話を開き直した）、また数える。閉じた記録には後から取り込む report と比べる細かい時刻 `at` を足した。閉じた記録を書いたときに state.md も書き直し、state.md の sub の表では閉じた sub の状態を「閉じた」（done でないまま閉じたなら「閉じた（最後は <state>）」）と出す。`worktrees` の作業中の判定（`cross` の重なりもこれを使う）とサイドバーのグループも同じ「閉じた」の判定に揃えた（`--force` で done でないまま閉じた sub を作業中に数えない。開き直して report を置いた sub はサイドバーのグループにも戻る）。0.17.0 で sub 自身の PR を done まで待つようにしたため、done を置かずに終わった sub の PR が残っていた

## [0.17.0] - 2026-11-18

### Added

- **sub 自身の PR のマージで締めを頼む**（GitHub issue #443）: `waiting` は、sub の最新の report の `pr` を `waiting_prs` に無くても待っている PR に足し、その行に `own: true` を付ける（state が `done` になるまで。`waiting_prs` に同じ番号の PR があれば 1 行にまとめる）。state.md の「sub が待っている PR」の件数も同じ数え方にした。hub の status は `own: true` の PR のマージを見つけたら、`[hub の段取り]` で「マージを確かめて done の report まで締める」を送る。auto-merge でマージされても sub には知らせが来ず、利用者が声をかけるまで done が置かれなかったため。別の PR を待っている sub への知らせ（#329）は変えていない
- report の skill と brief の雛形に、PR を出したら `pr` に入れれば hub がマージを見つけて締めを頼むことを書いた

### Changed

- `report`: `waiting_prs` に `pr` と同じ番号の PR（`#40` / `owner/name#040`）があれば exit 2 で弾く（GitHub issue #443）。表記が違うと待っている PR が 2 行になり、同じマージに違う段取りが 2 通届くため。repo を突き合わせずに番号で見るので、別の repo の同じ番号の PR も弾かれる。hub の `ingest` では弾かない（版の古い sub の report を state や decisions ごと落とさないため）。重ねて書かれた分は `waiting` が番号で 1 行にまとめる

### Fixed

- state.md の sub の表の PR 列を `#12` の形に揃えた。report の `pr` を数値・`12`・`#12` のまま載せていたので、表の中で表記が混ざっていた

## [0.16.0] - 2026-11-07

### Added

- **`unregister --project <PJ> --session <session_id> --keep <残す PJ>`**（GitHub issue #383）: 二重登録（`cross` の `double_registered`）のうち、残さないと決めた側の PJ の登録を外す。外す側の PJ の hub だけが回せ、その PJ の journal に `close_sub` の `moved` を 1 行残すだけで、残す PJ の状態は書かない（2026-11-07 決定）。以後その登録は二重登録の欄・作業中の sub・report の宛先の固定から外れる（その後この PJ に report が来れば、外した扱いは取り消される）。残す PJ が active で、そこに登録が残っているときだけ外す。同じ指定で 2 回目を回すと、残す PJ がその後 closed になっていても、何も書かずに `already: true` を返す
- **`hub-name --project <PJ>`**（GitHub issue #384）: hub.json の hub の名前と会話の ID を返す（読むだけ）。`default_name` は名前が既定名（`<dir>-<数字>`）のときと名前が無いときに `true` で、sub はその名前の送り手を hub と見なさない。report と `refresh-hub` の出力にも同じ `default_name` を足した（hub は `true` なら送らない。`hub_name` は今までどおり返すので、古い版の sub の照合は変わらない）。sub は hub からの連絡を受けるたびにこれで今の名前を引いて照合する（hub を改名した回に連絡を弾かず、改名で空いた古い名前を名乗る別のセッションの連絡も受けない）
- **`worktrees` / `cross` の `busy_issues`**（GitHub issue #382）: 作業中の sub の Issue を、github は `#12`、local / linear は前後の空白を除いた ID に揃えて返す。repo hub の Issue の保守は、`#12` と `12` の表記ゆれを SKILL 側で突き合わせずにこの一覧と照合する

### Changed

- **init / reopen の exit 3 の理由コード**（GitHub issue #382）: init / reopen の exit 3 と、`set-tracker-write` / `set-sidebar-group` の設定値を理由にした exit 3 で、stdout に `{"status": <理由コード>, "reason": <stderr と同じ文面>}` を出す（report の拒否の `status` と同じ形）。コードは `repo_hub_active` / `repo_hub_closed` / `name_taken` / `already_initialized` / `already_closed` / `scope_conflict` / `tracker_write_local` / `sidebar_not_desktop` / `local_dir_tracked` / `config_unreadable` / `not_closed` / `not_initialized`。hub の SKILL.md は stderr の文面ではなくこのコードで分岐する。stderr は今のまま出し、ほかの exit 3 では stdout は空のまま
- hub は relay と brief（start を含む）で、送る前に毎回 `refresh-hub` を回して hub.json の名前を今の会話の題に直す（GitHub issue #384）。brief のテンプレと report の SKILL.md に、名前が違うときは `hub-name` で引き直す手順を足した

### Removed

- **`resolve --hub`**（GitHub issue #384）: どの手順からも呼ばれておらず、一致が 0 件のときの扱い（unresolved）が report の通知（会話の ID へ送る / `absent`）と食い違っていた。sub → hub の通知先は report が決める。`references/list-agents.md` の例を `--session` に直した

## [0.15.1] - 2026-11-06

### Fixed

- **hub の会話が止まっている間も report を知らせる**（GitHub issue #373 / ADR-20261106152610）: ListAgents は動いているセッションしか並べないので、hub が止まっている間は名前で引けず、`notify` が毎回 `unresolved`（一致する行が 0 件）になって hub に届かなかった。一致する行が 0 件で、sub の会話の ID を Desktop の記録で確かめられ、hub.json に hub の会話の ID（`local_…`）があれば、その ID を `notify.to` に返す（`rule: host_session`。送ると Desktop が hub の会話を再開するので `warning` を付ける）
  - 会話の ID を使えない（sub が CLI か、hub.json に会話の ID が無いか、hub 自身の会話で report を走らせた）ときは `status: absent` で返し、2 件以上・既定名の `unresolved` と分ける。hub を改名した回も一致する行は 0 件なので、会話の ID へ送るか `absent` になる（改名後の行は当て推量しない）。report の SKILL.md は、`absent` なら「hub の会話を開けば取り込まれる（置き直しても届かない）」と伝える。`references/list-agents.md` に sub → hub の例外と `absent` を足した
- 変異テストで生存した `hub.py` の変異 15 件を解消した（GitHub issue #369。`hub.py` の挙動は変えていない）。12 件はテストを足し、等価な 3 件（ループの末尾の `continue`・route が選ばない repo の保険・`-` で始まる base の弾き）は `# mutation-ok:` に理由を書いた

## [0.15.0] - 2026-11-04

### Added

- **report の宛先の振り分け**（GitHub issue #357 / ADR-20261102144903）: 同じ repo に active な repo hub があるとき、`--project` を付けない report の宛先を report が決める。
  - このセッションの登録が同じ repo の PJ にあれば、その PJ に固定する（範囲が変わっても付け替えず、食い違いは `warning` に出す）
  - 初めての登録は Issue の範囲で決める: local は Issue ファイルの slug、github は `--milestone <名前>` / `--no-milestone`、linear は `--issue-project <名前>` / `--no-issue-project`（呼ぶ側が tracker から取って渡す）。PJ が 1 つに決まらない・材料が足りないときは stdout の `status: needs_project` と exit 1
  - `--project` に repo hub を指し、Issue が通常の PJ の範囲に入れば `status: out_of_scope`（exit 3）
  - 同じ repo の別の PJ に登録済みなら `status: registered_elsewhere`（exit 3）。2 つ以上に登録済みのときは、`--project` で登録済みの 1 つを選べば `warning` 付きで置ける
- **base のブランチの上での編集の強制**: repo hub に置く report は、base のブランチか detached HEAD の上に未コミットの変更か base より先のコミットがあれば `status: needs_branch`（exit 3）で止める。作業ツリーがきれいなら state によらず通る
  - untracked のファイルも未コミットの変更に数える。base がローカルのブランチ名なら、その upstream と比べる（取れなければ base より先のコミットは数えず、未コミットの変更が無ければ止めずに `warning`）
- **status の後ろ盾**: `cross` の出力に `double_registered`（自分の sub のうち、同じ repo の別の active な PJ にも登録のあるセッション）を足し、hub の status が lead に出す。active な repo hub のある repo だけを数える（repo hub でない PJ どうしの組も数える）

### Changed

- 紐付けの案内（SessionStart / PostCompact）は、同じ repo のどれかの PJ に登録済みならどの PJ の案内も出さない。repo hub のある repo では「`--project` を付けずに report を置く」「ブランチを切ってから編集する」を足す
- 宛先の照合（`resolve`）は、引いているセッションがこの PJ にも登録を持つなら、ほかの PJ でのそのセッションの名前を候補から外さない（closed の PJ から移ったセッションを引けるように）
- repo hub の無い repo では、宛先の決め方と report を止める判定は今までどおり（2026-11-04 決定）
- **更新後は作業中のセッションを開き直す**: sub の report は sub 側の `hub.py` で動くので、開き直すまで振り分けと強制が掛からない

## [0.14.0] - 2026-11-04

### Added

- **repo hub（`hub repo` / `hub.py init --repo-hub`）**（GitHub issue #356）: PJ を定義せずに 1 つの repo を常設の hub で束ねる。config に `repo_hub: true` を持つ PJ として、inbox・宛先の照合・start は通常の PJ と同じ仕組みで動く。
  - repo は `--repo`（1 つまで）か `--cwd` か cwd から取り、worktree から起動してもメインのチェックアウトにする。PJ 名の既定は `repo-<basename>`。milestone は付けない
  - 同じ repo の repo hub があれば作らない（active なら takeover、closed なら reopen を案内する）。同じ名前で別の repo の PJ があるときは takeover を案内せず、`--project` で別の名前を付けるよう案内する
  - 範囲を切らない通常の PJ（github は同じ repo で milestone なし、linear は同じ team で project なしか同じ project、local は同じ slug）とは、同じ repo に並べられない。どちらの順で作っても後の方が止まる
  - tracker local では、Issue ファイルの dir が git に載る（gitignore されていない・追跡中のファイルがある）repo では作らない
  - config が読めない PJ があれば作らない（同じ repo の repo hub かを確かめられず、2 つ目を作りうる）。tracker local の dir が worktree の中にあっても作らない（worktree を消すと tracker が切れる）
- repo hub では、どの tracker でも起票を hub のセッションに集め、sub は起票しない（ADR-20261102144922）。tracker local では、lead が貼る `issue-create --create-only` の 1 行を hub が出し、終わりの行で引数が効いたかを確かめる。Issue の保守は issue-maintain を Issue ごとに回すだけで、作業中の sub がいる Issue は外す
- repo hub の `status` は、github で同じ repo の active な PJ の milestone の Issue を表から除く（`snapshot --source tracker` の `excluded`。milestone の無い行があれば `warning`）。fork の clone では `gh repo view` が upstream を返すことがあるので、origin と食い違えば聞く
- **`hub reopen` / `hub.py reopen`**: closed の PJ を active に戻す（すべての PJ で使える。これまでは config.json を手で直していた）。closed の間に同じ repo に範囲が重なる PJ ができていれば止める。別の PJ へ移ったセッションは journal の `close_sub`（`result: moved`）で作業中から外す（`worktrees` の `working`・cross・サイドバー・待っている PR の知らせ）。移ったとみなすのは、別の PJ の登録が close より後に更新されたものだけ。close の時点で inbox に残っていた report を reopen の後に取り込んでも作業中に戻さない。別の PJ の登録が読めなければ止めずに `unknown` に出す。repo hub の reopen は、読めない config があれば止める。hub のセッションが違えば takeover も兼ねる
- `hub.py worktrees` の各 sub に `working`（作業中か）を足した。`refresh-hub` に `repo_hub`、`projects` の repo hub の行に `repo_hub: true` を足した

### Changed

- `cross` の `active_projects` は repo hub を数えない（上位の hub に進む条件 1 の材料。閉じない repo hub を repo ごとに置くと、それだけで条件を満たすため / ADR-20261102144843）。repo hub が無い今までの値は変わらない
- `hub.py init` の `--project` は repo hub のときだけ省ける
- tracker local の PJ に `--milestone` を付けると exit 2 で止める（repo hub に限らない。Issue ファイルに milestone は無く、値は以前から読まれていなかった）
- state.md の sub 表で、reopen が別の PJ へ移ったと記録した sub の状態を「移った（→ PJ）」と出し、PR の照合からも外す
- GitHub の repo の比較（範囲の重なり・status の milestone での除外）は大文字と小文字を区別しない

## [0.13.0] - 2026-10-30

### Added

- **hub が sub を起動するとき、`start_session` に `effort: medium` を渡す**（GitHub issue #343）。hub の effort を
  sub に引き継がせない。`start_session` は呼び出し元より上の effort を断るので、hub の effort が `low` の回は
  渡さずに引き継がせる。hub の effort は Bash の `CLAUDE_EFFORT` で読み、空なら command 本文に展開した値を使う
  （SKILL.md は Read で読むので `${CLAUDE_EFFORT}` が展開されない）。渡した effort は `hub.py record --kind start` の `started.effort` に残し、lead への報告にも出す
- `hub.py record` の `started` は `{"id", "name", "effort"?}` だけを受ける（`effort` は `low` / `medium` / `high` /
  `xhigh` / `max`。知らない欄は弾く）

## [0.12.0] - 2026-10-29

### Added

- **別の PJ との横断（`hub.py cross`）**: 同じ repo を触る別の PJ（git の共通ディレクトリが同じ worktree を持つ active な PJ）の作業中の sub・重なり（`changed` ∪ `uncommitted` の共通部分）・新しい決定・読めなかった PJ（`unknown`）を返す。読むだけで何も書かない。`status` の 8.5 で読んで 10 の「別の PJ」に出し、11 の `cross --mark` だけが見せた所までの印（別の PJ ごとの journal の行数。hub.json の `cross_seen_lines`）を進め、journal に `cross` の行を残す（印の無い PJ は直近 14 日の決定だけ）。brief は「別の PJ との重なりに注意」に載せる。重なり不明の sub と読めない PJ は「無い」と区別して出す
- 別の PJ の状態が壊れているとき（不正な UTF-8 の journal・形の崩れた config など）はその PJ を `unknown` に回し、ほかの PJ は出す。自分の側で重なりを判定できない sub は `mine_unknown` で返す。`cross` が失敗しても status・brief は止めない
- hub どうしの送受信は作らない。別の PJ との重なりは自動の連絡（段取り）に入れず、lead に出す。その行がある brief は、`auto` の PJ でも全文を見せて承認を取る。brief を受けた sub には、別の PJ の sub へ直接連絡させない（ADR-20261029233229 / ADR-20261029233251）

### Changed

- `active_projects_on` と `cross` の PJ の走査を `scan_projects` にまとめ、`worktrees` の行の組み立てを `session_rows` に切り出した（`worktrees` の出力と report の PJ 判定は変わらない）。`cross` の行は state.md の直近の journal と注入の kind 別の数から外す

## [0.11.0] - 2026-10-29

### Added

- **sub の `follow_ups` を起票の候補として出す**（`tracker_write: with_approval` で tracker が github / linear の PJ）: report を受けたときと `status` で lead に出す一覧の follow-up に番号を振り、「起票するなら番号で指定」と添える。指定されたものだけ、これまでの書き込みの手順（全文を見せて承認を取る）で起票する。番号を振るのは今回取り込んだ report の follow-up だけで、先頭に Issue ID を書いた follow-up（sub が起票済み。report skill に書き方を足した）・hub 宛ての残作業として `todo` の案にしたもの・status で再掲した分には振らない。`hub.py ingest` の出力に `tracker_write` を足した（通知のターンで refresh-hub を回さずに決められるように）

### Changed

- **`hub init` の既定を変えた**: `--tracker-write` は `with_approval`（tracker `local` は `never`。`local` に `with_approval` を指定すると init が止まる）、サイドバーのグループは Desktop の hub なら `on`（CLI の hub は `off`）。init に `--sidebar-group <on|off>` を足し、on のときは出力の `sidebar_notice` を lead にそのまま伝える。変えたのは新しく作る hub の既定だけで、既にある PJ の config と、config に値が無い・読めないときの扱い（`never` / `off`）はそのまま。書くたびに全文を見せて lead の承認を取る手順は変えていないので、承認なしに書く経路は増えない。この既定の決定を記録した ADR は新しい ADR で supersede した
- init が上の 2 つの組み合わせで exit 3 になったときは、stderr の文面を lead に伝え、その引数を外して実行し直す（PJ が init 済みの exit 3 は takeover を案内する）

## [0.10.0] - 2026-10-29

### Added

- hub の `sidebar-group <on|off>` と `hub.py set-sidebar-group`・`hub.py sidebar`: hub の外で始めて後から sub にしたセッション（貼った brief・hello で登録したもの）を、Desktop のサイドバーで PJ 名のグループに hub と一緒にまとめる。hub から起動した sub は hub の下に並ぶが、後から sub にしたセッションは独立のセッションのまま並び、関係の無いセッションと見分けられなかった。既にあるセッションを別のセッションの下に結び付けるツールは無い（`detach_session` は外すだけ）ので、グループで代えた（GitHub issue #339）
  - 既定は `off`。利用者のサイドバーを変える操作なので、lead が頼んだ PJ だけで on にする。on にしたときの知らせで、サイドバーがグループの見える表示に切り替わることと、default の permission mode では移動のたびにアプリが確認を出すことを伝える。on にできるのは Desktop の hub だけ
  - まとめるのは、会話の ID を Desktop の記録で確かめた登録だけ。`get_session` で起動したセッションの下に並んでいると分かった sub（hub から起動したもの）は動かさない。hello を取り込んだターン（ingest の出力の `sidebar_pending`）と status でまとめ、`takeover` した後の hub の会話も status で入れ直す
  - 移動の確認を断られた会話は出し直さない（status のたびに確認を出さない）。失敗した会話は次の回にやり直す。lead が消したグループは作り直さず、`sidebar-group on` で作り直す
  - `close-sub` で閉じた sub は、グループから外す操作をしない（archive した会話は Archived の一覧から開き直す扱いになる）。グループを消すのは lead が頼んだときだけ（`delete_group`）

## [0.9.2] - 2026-10-28

### Changed

- hub.py の、挙動に効いていなかった書き方を整理した（ListAgents の抜き出しで空行の後に入れていた読まれない節の名前・呼び出し元が必ず渡す `load_agents` の `raw` の既定値・親が必ずある呼び口の dir の `parents=True`）。挙動は変えていない。ちょうど TTL に一致する回を作れない resolve の古さの境界と、直前に読めたファイルの削除の `missing_ok` には、等価変異である理由を同じ行に書いた（GitHub issue #338）

## [0.9.1] - 2026-10-28

### Fixed

- hub が起動した sub のターンの終わりの知らせ（Desktop の linked session の知らせ）を、途中経過まで lead に伝えていた。伝えるのは、未取り込みの report があるとき・sub が利用者の返事を待っているとき・節目のとき・sub の起動に失敗したときだけにし、それ以外は lead への文を書かずにターンを終える。アプリの「1〜2 行で伝える」指示より hub の決まりを優先する。知らせを節目だけに絞る起動時の設定は無いことも書いた（GitHub issue #336）
  - 節目は brief と同じ語（blocked・PR を出した・ready_for_review・done）とマージにそろえ、取り込み済みの report で伝えた節目は知らせの側で繰り返さない。エラーで止まった sub も起動の失敗と同じく伝える
  - 知らせが届かない場合（許可のプロンプト・選択の UI で利用者を待つ sub）は `status` で見ること、利用者が sub で進めたターンの知らせは hub の次のターンまで溜まり、届いたら同じ基準で選ぶことを書いた

## [0.9.0] - 2026-10-27

### Added

- living-spec の `timeline <text> [--date] [--source]`: タイムラインの末尾に `- <日付> <起きたこと>（出典: …）` を 1 行足す。項目の形は format-spec の 1.1 節に固定した（手で Edit すると、日付・粒度・出典の書き方がセッションごとにぶれた）。決定の文は書かずに `decision` を案内する（GitHub issue #333）

### Changed

- hub-living-spec の書き分け: 決定（Decision・OQ・仕様表）は今どおり lead が決めたときだけ書く。進捗（PR のマージ・sub の done・hub の fact で確かめた事実・リリースの段取りの完了）は、hub が lead に聞かずに出典（PR とマージの SHA・report のファイル名・hub fact の ID）つきでタイムラインへ書き、そのターンで lead に 1 行で伝える。sub の report の `decisions` は「sub で決まったこと」としてタイムラインに残し、Decision にするかは lead に聞く。hub の status に、living spec のある PJ でこれを行う手順（9.6）を足した（GitHub issue #333）
- living spec のテンプレのタイムラインの説明を「起きたこと（進捗）と期日」に直した

## [0.8.1] - 2026-10-27

### Changed

- `hub.py` の等価変異 2 か所（pending-hint の入口で sid を確かめる判定と、hook で hub を付け替えられなかった PJ を飛ばす continue）に、理由つきの `# mutation-ok` を付けた。挙動は変わらない（nightly の生存変異 / GitHub issue #317）。Desktop の記録の読み方・開き直しの付け替え・hook が全 PJ をなめるときの読み飛ばし・作業側に紐付けを促す PJ の選び方・living spec を結べる repo・登録のブランチの数え方・必須の引数などには、生存していた変異を殺すテストを足した

## [0.8.0] - 2026-10-27

### Added

- report に `decisions`（sub の会話で決まったこと。本文・日付・決めた人）と `waiting_prs`（マージを待っている PR）を足した（report の形の版を 3 にした。1・2 の report も受ける / GitHub issue #327・#329）。hub は `hub.py decisions` で決定の一覧を見て、relay の前に食い違いを確かめる。取り込んだ決定は自動で送る PJ でも必ず lead に出し、他の sub への連絡と食い違えば送らずに lead に出す。sub には、利用者が決めたことを節目を待たずに report するよう、brief と report の skill に書いた
- `hub.py waiting`: sub が待っている PR と、マージを知らせ済みか。status で PR の状態を確かめ、マージされていれば待っていた sub へ段取りの連絡を送る。record に `waiting_pr` を入れると知らせ済みに数え、次の status で送り直さない（GitHub issue #329）
- `hub.py todo`: hub 自身の残作業（`--add` / `--done` / 一覧）。未完了のものは state.md の「hub の残作業」に出る。done の report の follow_ups に hub 宛ての作業があれば、足す案を lead に出す（GitHub issue #329）
- `hub.py close-sub` と hub の `close-sub <Issue>`: 最新の report が done の sub を、Desktop の archive で閉じる。閉じる前に done と会話の ID を確かめ、閉じた結果を journal に残す。会話の ID を確かめられない（CLI・0.6.4 までの登録）ときは lead に手で閉じてもらう（GitHub issue #330）
- config の `tracker_write`（`never` 既定 / `with_approval`）と `hub.py set-tracker-write`・hub の `tracker-write`。`with_approval` の PJ では、hub が文面を見せて lead の承認を取ってからトラッカーに起票・本文の直しをし、書き込みの応答ではなく読み直した本文で反映を確かめる（応答の古い本文を見て送り直すと二重に入る）。記録は record の `--kind tracker`。tracker `local` では書かない（GitHub issue #331 / ADR-20261027014506）
- `resolve` / `presence` の `--raw` と report の `list_agents`: ListAgents の出力をそのまま渡せば hub.py が抜き出す。合わない行があれば推測で埋めずに `parse_failed` を返し、そのときだけ Claude が抜き出した JSON を渡し直す（GitHub issue #328）
- record の `--from-resolve`（直前の `ok` の resolve の宛先を引き継ぎ、使った後に消す。30 分を超えたものと、間に送らない結果の resolve を挟んだものは引き継がない）と `--text-file`（本文を JSON に書き直さずにファイルで渡す）。start の記録は brief の全文をファイルで渡す（GitHub issue #328）
- 版に左右されない呼び口 `<root>/bin/hub.py`: hub のセッションの hook（SessionStart・PostCompact・UserPromptSubmit）が、動いている版の hub.py へ向けて書き直し、注入にそのパスを出す。hub の SKILL.md はこの呼び口を使う（GitHub issue #328）

### Changed

- relay の `[lead の言葉]` を 2 段に分け、hub の説明・解釈は `[hub の補足]` の段に書くようにした。同じ段に続けると、sub には hub の判断が lead の決定に見えた（GitHub issue #326）
- 外に出る文（repo の docs・トラッカー・PR・コミットメッセージ）に hub・lead・sub の語を書かないことを、hub の共通の決まり・brief の雛形・report の skill に書いた。決定は日付で書く（GitHub issue #326）
- `start` の題を `<Issue ID> <英語の短い要約>` にした（Issue のタイトルをそのまま入れると、日本語の長い文になって一覧で見分けにくい）。init で hub の題を `hub <英語の短い名前>` の形に揃える案を出す（GitHub issue #330）
- brief と report の skill に、sub が hub に先に聞いてよいこと（着手前の進め方の案・他の sub との重なり・仕様の解釈）を書いた（GitHub issue #327）

## [0.7.0] - 2026-10-27

### Changed

- Desktop の hub は、sub の会話の ID（`local_…`）を宛先にするようにした（GitHub issue #316 / ADR-20261027002221）。会話の ID は改名・開き直しで変わらないので、改名したうえで開き直し、題に Issue ID も無い sub にも、report を置き直させずに届く。使うのは、hub が Desktop のセッションだと Desktop の記録で確かめられ、sub の登録の会話の ID も report の時点で同じく確かめたもの（`host_verified: true`）のときだけ。素の CLI からは `local_…` 宛てが届かないので、CLI の hub・確かめられない登録・0.6.4 までの登録は今までどおり名前で引く。`resolve` は `rule: host_session` と `to`（`local_…`）を返し、登録した時の ref の行が一覧に無ければ（送ると Desktop がその会話を再開する）warning を付け、承認なしに送る PJ では lead に出す。record の `to` は `host` を受ける
- report が登録に書く会話の ID を、Desktop の記録で確かめた値だけにした。以前は env の値をそのまま書いており、Desktop の Bash から起動した子の CLI が親の会話の ID を名乗れた

## [0.6.4] - 2026-10-26

### Fixed

- 閉じた PJ では、SessionStart・UserPromptSubmit の hook が開き直した hub の会話を付け替えないようにした。閉じた PJ には注入しないので、hook で付け替えると lead に知らせる経路が無かった。hub 側のコマンドは閉じた PJ でも動くので、付け替えは `refresh-hub` などで起き、`resumed_from` で知らせる（GitHub issue #325）
- `refresh-hub` が、hub の名前を検証してから付け替えるようにした。以前は付け替えた後に名前の検証で止まると `resumed_from` が出ず、付け替えたことが lead に伝わらなかった（GitHub issue #325）
- hub の skill と command の `allowed-tools` に ToolSearch を足した。`start` は `start_session` を ToolSearch で読み込むので、承認が要る環境で止まりえた（GitHub issue #325）
- ListAgents の抜き出し（`references/list-agents.md`）で、改名の直後だけ入る `says it was <前の名前> until <N>s ago` の欄を除いてから state を取るようにした。この欄を数えると state に `interactive` を取っていた。あわせて、開き直すと ref が変わること・プロセスの無いセッションは一覧に出ないことを、2026-10-26 の実測として書いた（GitHub issue #316）

## [0.6.3] - 2026-10-26

### Fixed

- Desktop で hub の会話を開き直して session_id が変わっても、同じ会話と確かめられれば `takeover` なしで hub を続けられるようにした（GitHub issue #325）。hub.json に会話の ID（`CLAUDE_CODE_HOST_SESSION_ID`）を持ち、Desktop のセッションの記録がその会話に今つないでいる CLI をこのセッションと示すときだけ、hub.json を付け替えて journal に `takeover`（`reason: resume`）を残す。付け替えたことは、SessionStart・UserPromptSubmit の注入（hook が先に付け替えた回）か `refresh-hub` の出力の `resumed_from` で知らせる。journal を先に書き、書けなければ付け替えない。読んでから書くまでの間に takeover が入っていれば上書きしない。UserPromptSubmit の hook は、session_id が hub.json に無くても会話の ID が一致すれば hub.py に判定を渡す（SessionStart の時点で付け替えられなかった回を拾う）。会話の ID を継承しただけの子の CLI と、Desktop の記録を確かめられない回は今までどおり exit 3 で止まる。0.6.2 までの hub は、次の `status` で会話の ID を書き足してから効く
- exit 3（別のセッションの hub）の文面で、開き直した直後なら `takeover` で引き継げると案内するようにした
- `start` が、文面を作る前に `start_session` の有無を確かめるようにした（deferred tool なら ToolSearch で読み込む）。無ければ最初から貼る用の brief に進む。以前はツールを呼べなかった後に初めて分かった

## [0.6.2] - 2026-10-26

### Changed

- `hub.py` の等価変異 3 か所（frontmatter の `find` の境界 2 か所と、ref の形が不正なときの早期 return）に、理由つきの `# mutation-ok` を付けた。挙動は変わらない（nightly の生存変異 / GitHub issue #317）。frontmatter の読み方・`tracker.dir` の検査・base のブランチ名・record の `sources` の検査は、生存していた変異を殺すテストを足した

## [0.6.1] - 2026-10-26

### Fixed

- hub が結んだ living spec を、living-spec skill に絶対パスで渡すようにした。living-spec skill の `--spec` は、`/` を含み `.md` で終わる値をファイルのパスとして受ける（そのときは cwd の `.claude/living-specs/` を見ず、作りもしない）。以前は hub が `/project-hub:living-spec status` を引数なしで呼ばせていたので、hub の cwd が別の repo・worktree のとき、repo に living spec が複数あるときに、結んだのと別のファイルを見ていた
- `set-living-spec` / `init --living-spec` は、config の repo の `.claude/living-specs/` の下の `.md` だけを結ぶ（worktree の複製や repo の外は拒否する）。拒否の理由（.md でない・無い・場所が違う）を分けて出す
- `commands/hub.md` の description にも `living-spec` サブコマンドを足した（同名の command の description がスキル選択に載る）

## [0.6.0] - 2026-10-26

### Added

- **living spec を統合した**（旧 living-spec-workflow を吸収 / ADR-20261026090521・GitHub issue #322）。`living-spec`（init / oq / decision / spec / status）と `living-spec-maintain`（8 段検証）の skill と command をこのプラグインに移した。書式と手順は変えていない。living spec は今どおり repo の `.claude/living-specs/<slug>.md` に置く。設計だけを詰める段階は living spec だけで使え、hub は sub を起動するときに init する
- hub の `living-spec` サブコマンド（`hub.py set-living-spec --path <path|->`）と `init --living-spec`: PJ の living spec を config の `living_spec` で結ぶ。state.md にパスと見方が出る（ファイルが無くなったらその旨を出す）。`refresh-hub` の出力にも載り、`status` は living spec の現在地も見る
- 任意依存に doc-freshness（living spec の鮮度 lint の委譲先）を足した

### Changed

- `hub-living-spec` を「統合までの橋渡し」から「living spec のある PJ の決まり」に書き直した（別プラグインの版の名指しを外した）

## [0.5.2] - 2026-10-26

### Fixed

- `hub-living-spec` の波及で、Issue の状態をトラッカーから 1 件ずつ引くようにした（`status` の Issue 表には閉じた Issue が載らないため、完了した Issue が、sub が `done` を報告していない限り「分類不明」になっていた）

## [0.5.1] - 2026-10-26

### Changed

- README の「まだ無いもの」を、`hub-living-spec`（決まりに沿って手で行う）と機械化の未実装を分けて書いた
- CHANGELOG の 0.5.0 に、`hub-living-spec` をプラグインの skill にした理由と、living-spec-workflow の書式に追従が要ることを書き足した

## [0.5.0] - 2026-10-25

### Added

- `hub-living-spec` skill: living spec（living-spec-workflow）と hub を 1 つのセッションで併用するときの決まり（GitHub issue #322 の橋渡し。統合版が出たら消す）。決定を書くのは lead が決めたときだけ・確定を覆した決定の関連 Issue を仕掛中・未着手・完了に分けて lead に出す（仕掛中の sub に伝えるかは lead が決める）・sub の report のうち設計に関わるものを OQ の候補にする・自動の連絡の出典は Decision と確定の行だけ・重い OQ の調査を sub に出す・先送りの扱い。`hub` skill から living spec のある PJ でこの skill を読むよう案内する
  - #322 の補足は user スコープの skill の予定だったが、複数のマシンで使うのでプラグインに入れた。`hub/references/` ではなく skill にしたのは、hub を経ずに「hub と living spec を併用」で直接呼ばれるようにするため（戻すなら `hub/references/` に移し、hub SKILL からの Read だけにする）
  - living-spec-workflow 0.7.0 以降の書式（仕様表の phase・関連 Issue、Decision の `関連 Issue`）を前提にしている。living-spec-workflow の書式が変わったら、この skill も合わせて直す

## [0.4.2] - 2026-10-25

### Fixed

- tracker local の Issue ファイルを BOM 付きでも読む（BOM があると frontmatter を読めず、完了した Issue が表に残っていた）
- tracker local で閉じた Issue と見なす status を issue-workflow の 5 値（`completed` / `canceled`）に揃え、正本の場所をコードに書いた（`cancelled` を閉じた扱いにするのは hub だけだった）
- tracker local の brief で、sub が書き換えてよいのを frontmatter の `status` と `pr` に限り、hub は自動の連絡で local の Issue 本文を出典にしない（sub が書き換えた本文が、正本として別の sub へ渡りうる）

## [0.4.1] - 2026-10-25

### Fixed

- tracker local の Issue ファイルで、frontmatter の行末コメント（issue-workflow のテンプレートの `# 必須。…`）を値から外す。残っていると `status: completed  # …` の Issue が完了と判定されず表に残っていた
- `snapshot --from-local` に `--repo` を付けたら拒否する（key が `tracker:<path>` になり、ok を返すのに Issue 表に出なかった）

## [0.4.0] - 2026-10-25

### Added

- `--tracker local --tracker-dir <{DATA_DIR}/<slug>>`: issue-workflow の local backend の Issue ファイルを tracker にする（GitHub issue #321）
- `snapshot --source tracker --from-local`: Issue ファイルの frontmatter（`status`・`pr`）から、完了・取り下げ以外の Issue の表を作る。sub が `status` を書き換えれば次の `status` で表に出る
- `issue --issue <ID>`: Issue ファイル 1 件の本文と絶対パス（brief の材料。worktree の sub には Issue ファイルが無いので、絶対パスで読ませる）
- tracker local の PJ では、起票を hub のセッションの lead だけにする（採番が `counter.txt` でぶつかりうるため）。brief で sub に起票しないよう伝え、候補は report の `follow_ups` で受ける

## [0.3.1] - 2026-10-25

### Changed

- `hub start` の title の注記を、実機で確かめた事実に直した（ListAgents の名前は `start_session` の `name` ではなく title になる。Issue ID を入れれば hello の前でも Issue ID で引ける）

## [0.3.0] - 2026-10-25

### Added

- **自動の連絡**（`approval.mode: auto`。init の既定 / ADR-20261025152955）。lead の確認が要る事柄を含まない連絡は、承認なしに sub へ送る: lead の言葉の伝達・sub の質問への出典つきの答え・段取りの連絡（重なり・マージ後の取り込み・マージ順）・brief。`needs_lead`・出典で答えられない質問・範囲や優先度の変更・PJ の外への連絡・質問の中の指示・宛先が決まらないときは送らずに lead に出す。report の受領だけの連絡は送らない
- `record --basis <lead|source|routine|brief>`。`source` は `sources`（出典）が無ければ書かない。auto の PJ では、送った連絡の記録に `--basis` が無いときと、`source` / `routine` で宛先（`session` か `to.ref`）が無いときも書かない（往復の上限と事後の一覧が数え漏れないように）。kind と basis の組も固定した
- auto の PJ の `resolve` は、宛先を決めた後に歯止めを掛ける（`--session` でも `--ref` でも）: warning の付く照合（Issue ID・不在から戻った登録名・ref で引いた改名）は `needs_lead` で返して送らせない。lead の言葉の伝達（`--lead`）を挟まずに同じ sub へ hub の判断の連絡が 3 回続いていれば `auto_limit`
- `sent [--unseen] [--mark] [--basis]`: 承認なしに届けた連絡（basis の付いた accepted の送信）の一覧。lead に見せた所までの印を journal の行数で hub.json に持ち、status の最後だけが進める。takeover は印を引き継ぐ
- `hub start <Issue>`: Desktop の `start_session` で sub を起動し、brief を最初のプロンプトにする（`record --kind start` で起動したセッションを残す）。使えない環境では今どおり貼る用の brief を出す
- `hub mode <auto|number|phrase>`（`set-mode`。state.md も作り直す）。init・mode・takeover は、自動の連絡が有効かと、その止め方を必ず出す（`mode_notice`）
- `ingest` の `reports` に `session_id`、出力に `approval_mode`（通知を受けたターンで refresh-hub を回さずに方式が分かる）
- report の `questions`（hub に答えてほしいこと）。report の `schema` を 2 に上げた（hub は 1 も受ける。古い hub は 2 を invalid に退避して版のずれを出す）

### Changed

- 作業セッションを **sub** と呼ぶ（SKILL・README・state.md の見出し。ファイル名と JSON のキーは変えない）。hub は指示出しと進め方・仕様の相談役で、repo を編集しない
- brief の始め方: tracker が linear なら issue-workflow の start で始めるよう頼む（start は `ABC-12` の形の ID しか受けないので、github では今どおり Issue を読んで始める）。その後の進め方の確認は sub の中で lead が答える
- state.md と pending-hint の、通知を受けたときの扱いを承認の方式で分けた（auto は「自動の連絡」で処理する）。state.md の件数の欄に質問の数を足した

## [0.2.1] - 2026-10-25

### Fixed

- base のブランチ名を `split("/")[-1]` で取っていたので、`origin/feature/x` が `x` になっていた。その結果、`feature/x` にいる着手前の登録を見落とし、`x` にいる登録を着手前と取り違えていた（worktrees の note と `--registered-branches`）。先頭の remote 名（と `refs/heads/`・`refs/remotes/`）だけを外すようにした
- `snapshot --source prs --repo <repo> --registered-branches` が、ほかの repo の登録のブランチでも PR を残していた。その repo の worktree にいる登録だけを数える。worktree を消した登録は、repo が 1 つの PJ のときだけ数える
- `fact` が base に無い `path` を受けていた（`stale` がいつまでも false になる）。確かめた時点の base にあるファイルに限る。base を解決できないときも書かない
- worktrees の共有 worktree の判定に、done を報告した登録と不在の登録も数えていた。作業中の登録だけで数え、done・不在の登録自身は、その worktree を作業中の別のセッションが使っていれば「重なりは不明」の note にする
- 別の PJ の `hub.json` が壊れていると、すべてのセッションの SessionStart / PostCompact / UserPromptSubmit の hook が stderr に出していた。読めない hub.json は黙って飛ばす（その PJ の hub は status の最初で exit 2 になる）
- `references/list-agents.md` の「プロセスが残っていないセッションは一覧に出ない」の根拠の書き方を、観察した内容（一覧の行の `started` と最後の操作の日）どおりに直した

## [0.2.0] - 2026-10-25

### Added

- hub のセッションに UserPromptSubmit hook（`hooks/scripts/notify-pending.sh` → `hub.py pending-hint`）を足した。inbox に未取り込みの report があるときだけ、取り込みのコマンドを注入する。作業側の通知でも lead の発言でも発火するので、通知が届かなかった回（hub の名前が既定名など）も次の発言で拾う。hook は件数を見るだけで、report の文面は読まない。このセッションの id を含む `hub.json` が無ければ python を起動しない（GitHub issue #314）
- brief を経ずに始めた作業セッション（issue-workflow の `start` など）への紐付けの案内を足した。SessionStart / PostCompact の `inject` は、hub でないセッションの cwd の repo が active な PJ に入っていて、そのセッションがまだ登録されていなければ、Issue の作業を始めたら `report` で `hello` を置くよう案内する。issue-workflow には手を入れない（プラグイン間の依存を作らない / GitHub issue #315）
- relay の承認の方式を選べるようにした（`init --approval-mode`・config.json の `approval.mode`）。`number`（既定。今までの 4 桁の番号）か `phrase`（本文を見せた後の lead 自身の「送って」）。mode の無い config と読めない値は `number` にする。`refresh-hub` が `approval_mode` を返す（GitHub issue #312）

### Changed

- hub は「report を置いた」の通知を受けたら、`status` を待たずにその場で `ingest` して中身（needs_lead・follow_ups・claims）を lead に見せる。ListAgents・トラッカー・PR の集め直しは今までどおり `status` で行う（GitHub issue #314）

### Fixed

- 改名した作業セッションを見失っていた（GitHub issue #316）。report が登録に自分の ref を残し、名前で引けないときはその ref の行に結び付ける（ref は改名では変わらないことを 2026-10-25 に実測）。
  `resolve` はその行の今の名前で引き（`rule: registered_ref`・`warning` 付き）、登録名の行が ref の行と別にあれば送らない（改名の後に別のセッションが元の名前を付けた可能性）。
  `presence` は改名したセッションを不在にせず `renamed` で返し、state.md の名前の欄に `登録名 → 今の名前` で出す。送る宛先は今までどおり今の一覧の名前で、ref は照合にだけ使う（ADR-20261021154740）。
  ref の無い登録（0.1.x の report）と、開き直して ref が変わったセッションは、今までどおり登録名と Issue ID で引く

## [0.1.3] - 2026-10-25

### Fixed

- 前回の `status` で不在になった作業セッションが開き直して一覧に戻っても、次の `status` まで登録名で引けなかった（`resolve` が前回の `presence.json` を見て登録名の照合を飛ばしていた / GitHub issue #316）。
  今の ListAgents に登録名が 1 行だけ戻っていて、その名前がほかの登録・ほかの PJ・hub のものでなければ、Issue ID の一致と並ぶ候補にする。
  候補を合わせて 1 行に決まれば `warning` を付けて返し（同じ名前の別のセッションかもしれないので、承認の画面で lead が確かめる）、Issue ID で当たる別の行もあれば送らずに両方を候補に出す

## [0.1.2] - 2026-10-22

### Changed

- `scripts/hub.py` の変異テストで生存した変異のうち、等価な 4 件（登録名の一致が 2 件以上の分岐・`--session-id` を受けない読み取り専用の 3 サブコマンド）に `# mutation-ok:` で理由を付けた。挙動は変わらない。残りの 57 件は回帰テスト（配布物の外）で殺した（GitHub issue #311）

## [0.1.1] - 2026-10-21

### Fixed

- `resolve` の出力に SendMessage の `to` を足した。同じ名前の行が他にもあるときは ` [ref]` を付ける（名前だけでは届け先が決まらない）
- Issue ID での宛先の照合から、同じ PJ の別のセッションの登録名と hub の名前を外した（「#310: #308 の残り」のような名前の別のセッションに当たらない）
- report は自分の名前も stdin の JSON（`name`）で受け、`--name` を外した。作業側の名前はトラッカーの題を写したものになりうるので、argv に載せない

## [0.1.0] - 2026-10-21

### Added

- **新プラグイン**（GitHub issue #308 の段階 ①）。1 つのセッションを hub にして、複数の作業セッションで進める PJ の状態を `~/.claude/project-hub/<PJ>/` のファイルで持つ
- `hub` skill / command: `init` / `status` / `brief` / `relay` / `fact` / `takeover` / `close`
- `report` skill / command: 作業側の report を inbox にファイルで置き、hub には「置いた」とだけ知らせる
- `scripts/hub.py`: journal の追記・inbox の取り込み・宛先の照合・state.md の生成。ListAgents から抜き出した JSON の自己検査（見出しの件数と行数・欄の形）に合わなければ送らない
- SessionStart / PostCompact hook（`inject-state.sh`）: hub のセッションにだけ state.md を注入する
- design doc からの差分（実装時に決めたこと）:
  - 不在（`absent_since`）は作業側の登録ファイルではなく、hub だけが書く `presence.json` に持つ。同じファイルを両側が書き直すと、作業側の新しい名前を古い内容で上書きしうるため。不在の後に report が来ればそのセッションは不在として扱わない
  - hub 側で書くサブコマンドは、今のセッションが `hub.json` の hub でなければ書かない（takeover の後に古い hub が書き続けるのを防ぐ）
  - Linear の Issue ID の照合は大文字小文字を区別する。名前がちょうど Issue ID のセッションは既定名として外さない
  - report に `schema: 1` を入れ、違う版の report は取り込まずに `inbox/invalid/` へ退避して lead に出す（inbox に残すと未取り込みに数え続ける）
  - report は ListAgents の抜き出しを本文と一緒に受け、自己検査に合わなければ何も書かない。通知先（hub の名前）もその場で決めて返す
  - report の `issue` は tracker の Issue ID の形、`pr` は PR 番号に限る（state.md の表に載って hub に注入されるため）。state.md の表のセルは改行・制御文字（`\r`・U+2028 等）を潰して 60 字で切る
  - fact の主張・出典は stdin の JSON で受ける（argv に載せると作業側の文面がシェルで展開される）。訂正は有効な行に限る
  - journal / facts は `\n` だけを行区切りとして読む（U+2028 等を含む行が割れて消えないように）
  - 既定名（`<dir>-<数字>`）のセッションは、登録名でも Issue ID でも宛先にしない。名前が Issue ID で終わる（`fix-ABC-12`）なら既定名ではない
  - hub → 作業側の宛先の照合（resolve の `--session` / `--name`）も、今のセッションが hub でなければ止める。送る直前の照合は `--expect-ref` で承認時の ref と比べる
  - base の既定は `origin/HEAD` が指すブランチで、init で実在を確かめる。worktrees は git が失敗したら「変更なし」ではなく null と note を返し、作業側の index を書き直さない（`--no-optional-locks`）
  - 取り込み済みの report の中身を出し直す `reports` を足した（コンパクション・takeover の後に needs_lead を見直す）
  - 想定外の失敗は exit 4（「決まらない」の 1 と分ける）
  - argv に載せるのは自分の名前・PJ 名・Issue ID・session_id・ref・パスだけ。record の全文と宛先・取得のエラー文も stdin の JSON で受け、heredoc の区切りは毎回乱数つきにする
  - lead が候補から選んだ宛先は ref で引く（`resolve --ref`）。Issue ID で引けたときは警告を返す。ほかの PJ のセッションの名前は Issue ID の照合から外す
  - relay の承認は、承認の画面に出した 4 桁の番号を lead が返したときだけ。作業側は送り手の名前が hub の名前と一致するメッセージだけを hub の指示として受ける
  - PR の snapshot は repo ごとに持ち、fork の PR と base のブランチの PR を `--registered-branches` で落とす。取得の上限に届いたら打ち切りの可能性を表に出す
  - base の既定は `origin/HEAD` → `origin/main` → `origin/master`。どれも無ければ止めて明示を求める
  - facts は出典の repo のファイルが確かめた後に変わったかを `stale` で返す（brief が古い事実を渡さない）
  - state.md のセルの `<` `>` を全角にする（注入した文脈でタグとして読ませない）

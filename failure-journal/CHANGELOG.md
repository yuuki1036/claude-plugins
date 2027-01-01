# Changelog

形式は [Keep a Changelog](https://keepachangelog.com/ja/1.0.0/) に基づく。

## [0.15.0] - 2027-01-01

### Added

- 注入ルールに 2 行を足した。テストや確認の結果が前提になる操作は、結果と実行された件数を読んでから別のコマンドで行い、変更の前後を比べる控えは変更の前に取る。記録の数を根拠に既定や進め方を勧めるときは、残っている全期間（手順が集計の期間を決めていれば、その期間）と内訳を見て、見ていない範囲を一緒に書く（GitHub issue #857）

## [0.14.6] - 2026-12-28

### Changed

- `log-failure` を、`/log-failure` と入力したときだけ起動するようにした。command と skill の両方に `disable-model-invocation: true` を付け、スキルの一覧から外した。「失敗を記録」のような自然文では起動しない（GitHub issue #800）

## [0.14.5] - 2026-12-28

### Fixed

- 注入ルールの対象を、利用者への返答、subagent から呼び出し元への報告、別のセッションへの依頼文・報告にも広げた。見出しは「伝える・書く具体値」に変えた。件数の行には、数える範囲・単位・母数を確かめることを足した（GitHub issue #815）

## [0.14.4] - 2026-12-27

### Fixed

- `retro` の深さを決める実行時の effort を、Bash の `printenv CLAUDE_EFFORT` で取るようにした。これまでの本文の変数は、SKILL.md を Read で読む回には展開されず、値が渡っていなかった。空のときは `medium` として扱う。frontmatter の `effort` は、同名の command が先に使われて効いていなかったので外した（GitHub issue #631）

## [0.14.3] - 2026-12-27

### Changed

- `session-start-init.sh` のコメントから、注入をやめた spec-advisor への言及を外した（GitHub issue #801）。挙動は変わらない

## [0.14.2] - 2026-12-25

### Changed

- `log-failure` の frontmatter から `effort` を外した。同名の command が先に使われるので、この値は効いていなかった。動作は変わらない（GitHub issue #631）

## [0.14.1] - 2026-12-22

### Changed

- SessionStart hook が、台帳を linked worktree ではメインのチェックアウト側に用意し、未レビューの候補の催促もそこから数えるようにした（GitHub issue #751）。`project-paths.sh` に、書く台帳の置き場を出す `write-dir` を足した。`/log-failure` もここに書く。メイン側を特定できない構成と、台帳を開けない環境では、今までどおりセッションを始めた dir に書く。Claude の Bash だけがメイン側に書けない環境（sandbox など）でも、注入ルールがそこへ書くよう案内する。通常のチェックアウトと git の外では、書く場所は変わらない。以前の版が worktree の側に書いた行は、メイン側へ自動では移らない（その worktree で `/retro` を回すと、メイン側の台帳が読まれれば警告で知らせ、メイン側に行が無いか、worktree の側にだけ記録があれば、worktree の側を集計する）

### Fixed

- worktree のセッションが書いた失敗の候補が、メインの台帳に残らず、worktree と一緒に消えていた（GitHub issue #751）。注入ルールの追記先を、台帳の絶対パスに差し替えた。空白や記号を含むパスでも、注入したコマンドがそのまま動く
- 台帳が無いときの作成が、同時に始まった別のセッションの追記を消しうる書き方だったので、追記で開く形に変えた
- `/retro` が候補に verdict を書き戻すとき、レビュー中にほかのセッションが追記した行を消しうる手順だった。読み直しから置き換えまでを 1 回の Bash で行うよう、手順を直した。壊れた行があっても、ほかの候補を失わない
- 環境変数 `GIT_DIR` が残ったまま起動されたとき（git hook の中など）、worktree の台帳の置き場を `.git` の中と答えていた
- 候補のファイルに壊れた行が 1 つあると、催促が出なくなっていた。壊れた行だけを飛ばして数える
- `tag-split-lookup.sh` が、分割宣言と関係のない台帳（journal・candidates・remediations）の未読の行数まで stderr に出していた。警告を分割宣言だけに絞った。読まなかった台帳にしか無い宣言で止まるときは、直し方も出す。`/log-failure` と `/retro` の手順にも、この理由と直し方を足した

## [0.14.0] - 2026-12-22

### Added

- `memory-feedback.sh list` の `changed` の項目に、前回のレビューの日時・verdict・target を `previous` として出すようにした（GitHub issue #629）。本文が直された feedback を見せ直すとき、前に何と判断したかが分かる
- 台帳の置き場を選んだとき、選ばなかった置き場（worktree の側・repo のサブディレクトリなど）にしか無い行があれば、dir とファイルごとの行数を警告するようにした。分割宣言がそこにだけあれば、`tag-split-lookup.sh` は「分割なし」と答えずに exit 2（判定不能）で終わる
- `retro-aggregate.sh` の出力に、集計に使ったファイルのパス（`sources`）を足した
- 注入ルールに次の 3 点を足した（GitHub issue #743）
  - 会議の記録の帰属は、参加者の一覧と書き起こしで確かめる
  - 空や null の結果を「無い」と読まない
  - 既定や方針を変える案を出す前に、その既定を決めた決定を引く

### Fixed

- worktree で `/retro` を回すと、worktree に残った古い台帳の複製を集計していた（GitHub issue #727）。新しい発生が入らないので、「還流後に再発なし」と読める出力になる。`retro-aggregate.sh` と `tag-split-lookup.sh` の既定のパスと、手順書の台帳の置き場を、メインのチェックアウト側に揃えた。メイン側に記録が無く、worktree 側にあれば、worktree 側を読む。メイン側を読むとき、worktree のセッションが自分の側に書いた記録と候補はまだ集計に入らず、`/retro` を回しても候補の催促が消えない。submodule の worktree では submodule のチェックアウト側を読む。`--separate-git-dir` の repo の worktree ではメイン側を特定できないので、警告を出して worktree 側を読む（git dir の名前が `.git` なら見分けられず、警告も出ない）
- bare repo や submodule の worktree で、memory のレビュー記録（`memory-reviews.jsonl`）を無関係な dir に書き、memory も別の場所で探していた。記録は、submodule のチェックアウトか、worktree どうしで共有される dir（bare repo ならその repo の dir）に置く。memory は Claude Code 2.1.354 で観測した置き場で探す
- memory と transcript の置き場を探す slug の規則が 2 つあり、結果がロケールでも変わっていた（GitHub issue #629）。導出を `scripts/lib/paths.sh` にまとめ、Claude Code 2.1.354 で観測した規則（英数字以外を UTF-16 の 1 単位につき 1 個の `-` に置き換える）に揃えた。空白や日本語を含むパスでも、サルベージが transcript を見つける。200 字を超える slug と、濁点を分けて持つ（NFD の）パスには対応していない

## [0.13.2] - 2026-12-20

### Fixed

- 実行時に読む references が、CLAUDE.md の節と `docs/` の文書を出典として名前で引いていた。どちらもこのプラグインの開発 repo にしか無く、別の repo で使うと引いた先が無いので、出典の名前を消した（GitHub issue #726）。中身が本文に無かった行は、要る中身を短く本文に書いた。

## [0.13.1] - 2026-12-20

### Changed

- リポジトリの CLAUDE.md を短くした（GitHub issue #694）。ファイルの種類ごとの規約は `.claude/rules/` へ、Event Bus の表は `docs/event-bus.md` へ移った。`subagent-start-rule.sh` のコメントが指していた「CLAUDE.md Gotchas」を `.claude/rules/hooks.md` へ、journal のスキーマの説明が指していた見出しを今の CLAUDE.md の節へ直した。挙動は変えていない

## [0.13.0] - 2026-12-08

### Added

- **`/retro` が auto memory の feedback（人が直した内容）を読み、規約・事後条件・hook への昇格候補として並べるようにした**（GitHub issue #430）。これまで自動で拾っていたのは Claude の自己訂正だけで、人が直した内容を昇格させる経路は手動の起票しかなかった。新しい Phase 0.7 で、未レビューの feedback に昇格先（`convention` / `postcondition` / `hook` / `skill` / `none`）を付けて一覧にし、承認を取る。承認した候補は journal に入れず、レポートの「人の修正からの昇格候補」の節に出して、Phase 6 で対応方針を聞く（閾値を超えた失敗が 0 件でも聞く）。`--no-memory` でこの Phase を飛ばせる
- 一度見せた feedback を次の retro で出し直さないよう、台帳 `.claude/failure-journal/memory-reviews.jsonl` を足した。台帳はメインのチェックアウトの `.claude/failure-journal/` に置き、worktree で回しても同じ台帳を使う（memory の置き場もメインのチェックアウトのパスから決まる）。1 行にファイル名・本文の sha256・verdict・昇格先を残し、本文は残さない。memory の本文を直すと digest が変わるので、次の retro で見せ直す。memory のファイルは書き換えない
- 同梱スクリプト `scripts/memory-feedback.sh` を足した。`list` は未レビューの feedback を JSON で出し、`mark` は台帳に 1 行足す。memory の置き場はメインのチェックアウトのパスから決めるので、worktree で retro を回してもメイン側の memory を読む

## [0.12.1] - 2026-11-29

### Fixed

- **PostCompact の hook の登録を外した**（GitHub issue #543）。公式 docs では、PostCompact の hook の plain な stdout は Claude の context に入らない。compaction の後の入れ直しは、SessionStart（matcher が空）が `source: compact` で走るので足りていた
- `/retro` の催促を、compaction の後の SessionStart（`source: compact`）では出さないようにした。「compaction のたびに繰り返さない」というコメントの意図に挙動を合わせた（判定がイベント名しか見ておらず、compaction のたびに出ていた）。規約の注入は compaction の後も続ける

## [0.12.0] - 2026-11-27

### Changed

- **注入ルール（`rules/concrete-value-rule.md`）の対象を、出典と範囲の断定に広げた**（GitHub issue #552）。retro で閾値を超えた失敗の型のうち、2 つが今のルールの対象外で起きていた（`cited-passage-not-verified` と `proxy-evidence-generalized`）。新しい節は足さず、既存の 2 節を広げた
  - 「永続成果物に書く具体値」に出典（file:line・資料の節）を足した。行番号は書く直前に `grep -n` で引き直し、論拠として引く項目は全文を読む
  - 「コードの所在・構造の断定」の後に、コード以外にも当てる段を足した。「だけ」「すべて」「無い」と書く前に母集団を全部見たかを確かめ、grep の 0 件で「無い」と書く前に語を変えて探す
  - 注入される文は 2,360 B から 2,991 B になった（SessionStart・PostCompact と SubagentStart の両方で毎回入る）

## [0.11.3] - 2026-11-24

### Fixed

- **subagent の compaction では session-start-init.sh が黙るようにした**（GitHub issue #486）。subagent が compaction したときも SessionStart（source: compact）と PostCompact の hook は `agent_id` 付きで走る（CC 2.1.323 で `agent_id` / `agent_type` が渡るようになった）。stdin に空でない `agent_id` の値があれば、自己申告と具体値の規約を出さず、journal ディレクトリも作らずに終える。subagent-start-rule.sh の「subagent は SessionStart / PostCompact の注入を受けない」というコメントを事実に合わせて直した

## [0.11.2] - 2026-11-21

### Fixed

- **retro の並列分類と tag 正規化で起動する agent に effort を渡すようにした**（GitHub issue #510）。どちらも frontmatter を持たない agent を skill 本文で `opus` を指定して起動しており、effort を渡していなかった。main と別のモデルで動く sub は session の effort を継がない（CC 2.1.317）ので、spawn ごとに渡す。分類は `docs/pipeline-design.md` のルーティング表の「判断・検証・レビュー」の行に合わせ、実行時の effort が `high` なら `high`、`xhigh` / `max` なら `xhigh`。tag 正規化（「統合」の行）は独立コンテキストで回す `xhigh` / `max` の回に限られるので、実行時の effort をそのまま渡す

## [0.11.1] - 2026-11-20

### Fixed

- **retro の並列分類と tag 正規化で起動する agent に model（`opus`）を明示した**（GitHub issue #495）。`references/transcript-salvage.md` の並列分類の手順に model の記述が無く、分類の agent はメインのモデルを継承して動いていた。`docs/pipeline-design.md` のモデルルーティング規約は model を skill 本文で明示するとしている。REAL / NOISE の判定は journal に入る失敗と閾値に届く tag を決めるので「判断・検証・レビュー」の行に、独立コンテキストでの tag 正規化は「統合」の行に当てた。SKILL.md の effort 表の後にも同じ指定を書いた

## [0.11.0] - 2026-11-10

### Added

- **事実主張の規約（`rules/concrete-value-rule.md`）を SubagentStart hook で subagent にも注入する**（GitHub issue #428）。これまでは SessionStart と PostCompact でメインの会話にだけ注入しており、explorer や reviewer が出典のない数値・仕様を返してもその場で止める規約が届いていなかった。新しい `hooks/scripts/subagent-start-rule.sh` が `hookSpecificOutput.additionalContext` で規約の全文を返す。自己申告ルール（`self-report-rule.md`）は注入せず、journal ディレクトリも作らない

## [0.10.0] - 2026-11-06

### Added

- **「コードの所在・構造は、確かめた行か diff を示せるときだけ書く」節を `rules/concrete-value-rule.md` に足した**（GitHub issue #368）。#266 で還流した「挙動・因果・深刻度の断定」の後に、`mechanism-asserted-unread` が 3 件再発した。3 件とも実行時の挙動ではなく、どの関数・ファイルが担うか・PR で何がどこへ移るか・選択肢があるかの断定で、対象を「実行時の挙動」と書いた既存の節には当たらなかった。どの関数が担うかは利用箇所を grep し、PR での移動はその diff を見て、選択肢の有無は選択肢を組み立てる関数を読んでから書く

## [0.9.1] - 2026-10-31

### Changed

- **retro の並列分類から `run_in_background: false` の指示を外し、全 agent の結果が届くまで次のフェーズへ進まないと
  書いた**（GitHub issue #347）。CC 2.1.302 から Agent は常に background で走り、指定は効かない

## [0.9.0] - 2026-10-01

### Added

- **「挙動・因果・深刻度は、観測した出力を示せるときだけ断定する」規約を、既存の `rules/concrete-value-rule.md` に統合して注入するようにした**（#266）。retro で `unverified-assertion` が閾値を超え、分割したサブ tag のうち `behavior-asserted-without-observing` だけがプロジェクトに依存しない型だった（ワークフロー再開で何が再実行されるかを確かめずに説明した / 旧実装に無いことから退行と断定した）。文脈判断が要るので hook では止められない。注入ルールは毎セッション常駐するので、新ファイルにせず近い規約へ節として足した
- `retro-aggregate.sh` がトップレベルに `skipped_invalid`（ファイル別の読み飛ばした行数）を出す（#266）。旧スキーマ（`ts` / `tags[]`）の journal 行が 6 行、一度も集計されないまま出力からは気づけなかった。retro は 0 でなければ件数をレポートに出す

## [0.8.0] - 2026-09-29

### Added

- **「永続成果物に書く具体値は、そのターンで一次ソースから取得したものに限る」規約を SessionStart / PostCompact で
  注入するようにした**（`rules/concrete-value-rule.md`）。retro で tag `guessed-value-written-as-fact` が閾値を超えた
  （60 日で 3 回）。出力を絞って見ていない数値を実測値として書く・git log の並び順からマージ日を推測する・確認せずに
  書いた issue ID が実在する別 issue と衝突する、の 3 件で、どれも特定のプロジェクトに依存しない。hook は不向き
  （ID は存在検査を通ってしまい、日付・数値は文字列から真偽を判定できない）なので規約層に置いた（GitHub issue #259）

### Changed

- **retro が規約層を提案するとき、置き場も書くようにした**。プロジェクトのコード・運用に依存する型はプロジェクトの
  AGENTS.md/CLAUDE.md、プロジェクトをまたぐ型は failure-journal の注入ルール（`rules/`）。グローバルの
  `~/.claude/CLAUDE.md` はプラグインの範疇を超えるので提案しない。これまでは置き場の方針が決まっていなかった

## [0.7.0] - 2026-09-25

### Added

- **未レビューの候補がたまったら、SessionStart で `/retro` を提案させるようにした**。自己申告は書かれ続けるのに retro を
  思い出す契機が無く、実測で 08-30 以降の 39 件（うち 9 月分 31 件）が未レビューのまま溜まっていた（レビュー済みの
  39 件は全件採用で、却下は 0）。未レビューが 15 件以上か、最古の未レビューが 14 日以上前なら、ルールの末尾に 1 行足す。
  PostCompact では出さない。数えるのは verdict と ts だけで、summary は読まない

### Changed

- **還流先の判定に 2 つ足した**（aggregation-rules.md）: 失敗を捕まえられる検査が既にあるのに配線されていない・黙って
  壊れているなら、新しい検査を作らず配線・修理を提案する。情報に辿り着けなかった失敗には、規則ではなくナビゲーション用の
  ポインタを提案する（翻案元: mattpocock/skills の retro）

## [0.6.3] - 2026-09-24

### Changed

- **candidates.jsonl の `ts` を「失敗が起きた時刻」と定義し、2 つ目の書き手を明記した**（journal-schema.md）。
  dev-workflow の diagnose が、過去のセッションで Claude が入れた原因を、その commit の日時を `ts` にして書く。
  retro は `ts` をそのまま journal の `timestamp` にするので、記録した時刻を書くと還流前の失敗が還流後の再発に
  数えられる。形式は `retro-aggregate.sh` の文字列比較に合わせて UTC・`Z` 終端に揃える。見出しを
  「candidates.jsonl（候補置き場）」に改めた
- **retro Phase 0.5 に diagnose の行の扱いを足した**。summary が `（由来 <短縮 sha>）` で終わる行は diagnose が書いた
  過去の原因で、同じ sha の行はバッチ内でも既存 journal とも 1 件にまとめる（同じバグを別のセッションで
  診断し直すと同じ原因の行がもう 1 つ書かれる）。昇格時の tag は `tag-split-lookup.sh` の分割宣言に従う —
  diagnose の行は `ts` が宣言より前になりうるので、umbrella に寄せても split_not_adopted に出ない

## [0.6.2] - 2026-09-06

### Fixed

- **同名 command の本文に SKILL.md への Read 誘導を置いた**（GitHub issue #219）。command 名と skill 名が
  同名だと `Skill plugin:name` で呼んでも**注入されるのは command 本文**で、SKILL.md には到達しない
  （#206 の本文版）。本文が「X スキルを使って」だけだと model は記憶で手順を再現するか cache を
  `ls | head -1` で掴む — 実測（2026-09-06）では辞書順で旧版を掴み、publish まで丸ごと落ちた。
  `${CLAUDE_PLUGIN_ROOT}` が展開されていない場合の解決先（`installed_plugins.json` の `installPath`）も
  本文に書いた。`validate_plugin_quality.py` の `skill-hop-cmd` が error で強制する。対象: `log-failure` / `retro`

## [0.6.1] - 2026-09-05

### Fixed

- **同名 command の description に `トリガー:` を複製した**（GitHub issue #206）。command 名と skill 名が
  同名だと、スキル選択の一覧に載るのは `commands/*.md` の description だけで **`SKILL.md` 側は
  router に届かない**。`トリガー:` 必須の規約は SKILL.md にだけ掛かっていたので、字面は通るが
  ルーティングには効いていなかった。対象: `log-failure` / `retro`。
  - **移動ではなく複製**（SKILL.md 側は残す） — `check_router_trigger_drift` が SKILL.md の
    `トリガー:` を入力にしており、移動するとその機械ガードが沈黙する
  - 引用符なしの description に `トリガー:` を足すと YAML の `key: value` と解釈されて frontmatter が
    壊れるので、二重引用符で囲んだ（既存の書式に揃えた）
  - `validate_plugin_quality.py` が同名ペアの commands 側にも `トリガー:` 必須を error で強制する
    （`[trigger-cmd]`）

## [0.6.0] - 2026-08-31

### Added

- **umbrella tag の分割宣言**（`.claude/failure-journal/splits.jsonl`）と照会スクリプト
  `scripts/tag-split-lookup.sh`（GitHub issue #195）。**分割を doc の表に書くだけでは
  起票側に降りない** — log-failure Phase 2 が寄せ先候補として見るのは「journal に実在する
  tag」だけで、宣言直後のサブ tag は 0 件だから構造的に候補にならず、次の発生もまた
  umbrella に寄る。宣言を機械が引ける場所へ移し、Phase 2 が起票のたびに照会する。
  照会は**壊れた行で止める**（捨てると「分割なし」に化けて元の状態へ静かに戻るため）
- log-failure Phase 2 に分割宣言の照会ステップ。`redirects` で「umbrella に見えるが
  別ファミリへ送る型」も降ろす（例: 他者の出力を検算せず採用した型は
  `misread-or-trusted-bad-output` へ）
- `retro-aggregate.sh` に `--splits` と 4 フィールド（`split_declared_at` / `sub_tags` /
  `count_after_split` / `split_not_adopted`）。**分割は分子を動かさない** —
  `remediations.jsonl` に相乗りさせると対策を打っていないのにアラームが消え、
  「還流後に再発なし」として報告される
- retro Phase 4 の先頭に「分割宣言の確認」。宣言済みの tag に分割を再提案せず、
  `split_not_adopted` なら打ち手を skill 層（起票側）に向ける。Phase 5 に
  「分割が降りていない tag」の節、Phase 6 に分割の記録

### Changed

- SessionStart / PostCompact hook が `splits.jsonl` も初期化する

## [0.5.0] - 2026-08-30

### Added

- **還流の実施記録**（`.claude/failure-journal/remediations.jsonl`）。閾値超え tag に対して
  実際に打った手を append-only で記録する（`tag` × 還流日 × 還流先）。SessionStart hook が
  空ファイルを初期化する。記録が無ければ従来どおりの集計になるので導入は任意（GitHub issue #193）
- **集計スクリプト** `scripts/retro-aggregate.sh`。窓境界の算出（BSD / GNU date 差の吸収）・
  不正行のスキップ・還流記録との join をまとめた。exit 0 集計成功 / 2 判定不能。
  境界（還流日ちょうどの発生・閾値ちょうどの件数）を回帰テスト 28 本で固定している
- 「**還流後に再発していない tag**」をレポートの独立した節として出す。還流していない tag の
  0 件は無情報だが、還流後の 0 件は対策が効いている可能性の観測で、意味が違う

### Changed

- **retro の閾値判定の分子を「最後の還流日以降の発生」にした。** 還流済みの発生を分子に
  残すと、対策を打った後も 30 日窓を抜けるまで同じ tag が鳴り続け、次の retro が
  **既に入れた対策とほぼ同じ手を再提案**する（実測で起票直前まで進んだ）。
  **分母（窓内の全発生）と除外件数は必ず併記する** — 黙って分子を減らすと「収まった」と
  誤読されるため
- Phase 4 の還流先提案に **既存の還流実績の併記を必須**にした。還流実績があるのに再発して
  いるなら、打ち手は「同じ層の強化」ではなく層の変更か tag の分割を先に検討する
- Phase 2 の集計を SKILL 本文の jq から同梱スクリプトへ移した。Phase 6 に「還流を記録」の
  選択肢を追加（承認後に append）

## [0.4.0] - 2026-08-29

### Added

- **umbrella tag の分割規約**（`journal-schema.md`）。同一 tag が還流のたびに別の機構を
  出してくるなら、それは 1 つの失敗型ではなく複数を束ねている。分割せずに還流を重ねても
  対策は毎回「今回の 1 件」にしか当たらず、閾値だけが鳴り続ける。判定の目安は
  「内訳の還流先が 2 つ以上に割れる」「還流した対策より後に別機構で再発している」。
  分割は**新しい発生から新 tag を使い、既存 journal は書き換えない**（append-only）
- retro の Phase 4 に umbrella tag の判定を追加。閾値超え tag に対して 1 つの還流先を
  選ぶ前に、分割すべきかを見る

### Changed

- 実例として `claimed-fact-without-source`（全期間 17 件・窓内 9 件で最多）の内訳を
  `journal-schema.md` に記載した。4 機構に割れ、還流先も hook / 規約にばらけている。
  うち「未確定の識別子を確定として書く」型は**存在検査では止まらない**ことを実測で
  確認した（起票前に書いた issue 番号が実在する別 issue を指しており、検査を通る）

## [0.3.1] - 2026-07-23

### Changed
- retrospective 連携の参照先を `indie-workflow:retrospective` から `issue-workflow:retrospective` に更新（linear/indie 統合プラグインへの移行。README / log-failure / retro）

## [0.3.0] - 2026-07-23

### Added
- **candidates.jsonl による自己訂正の自己申告フローを追加**（起票導線ギャップの構造対応）。SessionStart hook が自己申告ルール（`rules/self-report-rule.md`）を注入し、Claude が自己訂正した瞬間に候補を 1 行 append する。/retro Phase 0.5 が承認レビューで journal に昇格し、レビュー済み行に verdict（accepted/rejected）を書き戻して却下候補の再浮上を防ぐ。失敗を検知できる唯一の主体（Claude 自身）に検知した瞬間書かせることで、transcript 30 日消滅・grep precision 35%・マシンローカル依存という旧サルベージ設計の制約を回避する
- **PostCompact hook を追加**（同一スクリプトの再実行）。compaction で自己申告ルールが失われるのを防ぐ

### Changed
- **transcript サルベージを Phase 0.6 のフォールバックに降格**（実行条件: `--salvage` 明示 or 集計窓内の候補 0 件。`--no-salvage` はサルベージのみ禁止し候補レビューは実行する）
- retro / journal-schema / README を candidates フロー前提に更新（gitignore 推奨をディレクトリ単位に変更、sidechain 盲点とマルチマシン制約を既知の制約として明文化）

## [0.2.3] - 2026-07-22

### Fixed
- **safe-hook.sh: `event_bus_publish` の payload 省略時デフォルトが壊れた JSON になるバグを修正**（`${2:-{\}}` が `{}` でなく文字列 `{\}` に展開され invalid JSON 行が書かれていた。正本 `.claude-plugin/lib/safe-hook.sh` の修正を全プラグインへ同期）

## [0.2.2] - 2026-07-21

### Fixed

- **サルベージ手順が記載どおりでは動かなかった 2 件を修正**（self-review で検出）。(1) slug 導出の `sed 's|/|-|g'` が `.` を変換しておらず、`.claude` を含むパスで実在しない dir を指していた。`find` がエラーを握り潰すため**無言で「シグナル 0 件」に化ける**経路だった → `sed 's|[/.]|-|g'` に修正し、dir 不在時に探索パスを提示するガードを追加。(2) 走査手順で使う `$since_date` がどこにも定義されておらず、コピーすると `find -newermt ""` で落ちた → 窓起点の算出（OS 両対応）を追記
- **retro の allowed-tools に `Agent` を追加**（`skills/retro/SKILL.md` / `commands/retro.md` のペア一致を維持）。reference が「30 件超は Agent tool で並列分類」と指示する一方 allowed-tools に `Agent` が無く、実測 111 件は常に 30 件超のため既定運用が許可外ツールに依存していた
- **`${CLAUDE_EFFORT}` 実行時分岐を追加**（CLAUDE.md の深掘り系スキル必須規約）。0.2.0 で retro は全 transcript 走査 + 多段 agent 分類を持つ深掘り系になったが、`effort: medium` の宣言のみで実行時分岐が無かった。low/medium は窓 7 日 + 逐次、xhigh/max は全件並列 + 独立コンテキストでの tag 正規化

### Changed

- **測定値の断定表現に条件を付記**（`README.md` / `INDEX.md` / `CHANGELOG.md` / `transcript-salvage.md`）。「実測で起票率は約 2.5%」を測定条件なしで製品説明文に置いていたが、分母の 9 プロジェクトのうち 8 は log-failure を未運用であり、**導線の弱さと未運用の合算値**だった。単一環境（1 ユーザー・日本語セッション主体）である旨と再現手順を明記
- 「3 週間」を実測どおり「19 日間（2026-07-02〜07-21）」に訂正
- 「REAL 36 件」がどの試行の値か（claude-plugins 単独・全件分類）を明示し、冒頭表（9 プロジェクト横断・1/3 抽出・REAL 13 件）と区別
- 「制約と既知の穴」に 3 件追記: **subagent 内の失敗は原理的に拾えない**（sidechain は assistant 出力の約 30%）/ 却下候補が記録されず毎回再浮上する / transcript の保持期間（既定 30 日）が窓拡大の上限になる
- ユーザー訂正側の測定手順（603 ターン中 2〜3 件）を追記し、再現可能にした

## [0.2.1] - 2026-07-21

### Fixed

- **transcript サルベージの並列分類ガードを追加**（0.2.0 の実運用で 2 件の失敗モードが顕在化）。(1) 並列 agent が互いの語彙を見ないため同一の失敗に別 tag が付き、分散して閾値 3 回に届かなくなる → tag 正規化フェーズを必須化。(2) 担当行番号を勝手に振り直す agent が出て timestamp への逆引きが壊れる → 識別子は ISO 時刻を verbatim で返させる規約に変更（`skills/retro/references/transcript-salvage.md` / `skills/retro/SKILL.md`）

## [0.2.0] - 2026-07-21

### Added

- **retro に Phase 0.5「未起票失敗のサルベージ」を追加**。transcript (`~/.claude/projects/<slug>/*.jsonl`) を集計窓と同じ期間で走査し、Claude の自己訂正シグナルを grep 検知 → LLM で REAL/NOISE 分類 → 承認を経て journal に append する。手動起票の取りこぼしを retro 実行時にまとめて回収する
- `skills/retro/references/transcript-salvage.md` — 走査手順・precision・重複排除・制約（無言修正は拾えない / 日本語正規表現前提 / マシンローカル）を記述
- `/retro --no-salvage` 引数でサルベージをスキップ可能に

### Changed

- retro の Phase 0 が journal 空でも終了しなくなった（Phase 0.5 で起票される可能性があるため）
- Phase 3 で閾値超え 0 件かつサルベージ候補 0 件の場合、「失敗が少ない」ではなく「検知できていない」可能性に触れるようにした

> **背景**: 2026-07-21 の実測で、19 日間（2026-07-02〜07-21）に「再発しうる失敗」が 35〜40 件発生したのに対し journal 起票は 1 件だった。原因は閾値ではなく起票導線で、失敗の大半は Claude が自己訂正するためユーザーの目に触れず手動起票に乗らない。新規 hook 追加ではなく既存 retro の拡張を選択（`claude-meta:component-addition-advisor` の退路確保判定による。新規コンポーネント 0）。
>
> 測定は単一環境（1 ユーザー・1 マシン・日本語セッション主体・9 プロジェクト、うち 8 は log-failure 未運用）。「起票率 ≒2.5%」は導線の弱さと未運用の合算値であり、導線単独の指標ではない。測定条件の詳細は `skills/retro/references/transcript-salvage.md`。

## [0.1.2] - 2026-07-02

### Fixed

- log-failure の `failure:logged` publish スニペットが `SAFE_HOOK_NAME` 未設定で `"plugin":"unknown"` を書いていた問題を修正（source 直後に `SAFE_HOOK_NAME="failure-journal"` を設定するよう `skills/log-failure/SKILL.md` / `references/journal-schema.md` を修正）
- `hooks/scripts/session-start-init.sh` の journal ディレクトリ基準を Event Bus 正本と揃え、相対パス `.claude/failure-journal` を `${CLAUDE_PROJECT_DIR:-$PWD}/.claude/failure-journal` に変更
- `README.md` の「並行 install 可能」と「混ぜると壊れる」が矛盾していた編集残骸を修正

### Changed

- tag 長さ規約を「20 文字以内」から「30 文字以内」に緩和し、正準例 `spec-skipped-without-rationale`（30 字）と整合させた。`journal-schema.md` の自己矛盾（修正例が 20 字超で「※20字超なら更に短縮」と自己言及）も解消（`SKILL.md` / `README.md` / `commands/log-failure.md` / `references/journal-schema.md`）
- retro の allowed-tools から未使用の `Grep` を削除（`skills/retro/SKILL.md` / `commands/retro.md` のペア一致）

## [0.1.1] - 2026-06-15

### Changed

- `hooks/lib/safe-hook.sh` を正本に同期（additionalContext 注入 helper `safe_hook_emit_context` 追加に伴う byte-identical 複製の更新）

## [0.1.0] - 2026-05-29

### Added
- **初版リリース** (#47)。再発する失敗の fingerprint 集計 + retro 自動還流を提供する Phase 1 実装
- `commands/log-failure.md` + `skills/log-failure/SKILL.md`: 再発しうる失敗を JSON Lines に append（単一基準「再発しうるか」/ tag は kebab-case 20 字以内・固有名詞禁止・現象主体 / append-only / `failure:logged` event publish）
- `commands/retro.md` + `skills/retro/SKILL.md`: 直近 30 日で同一 tag が 3 回以上再発したパターンを抽出し、AGENTS.md/CLAUDE.md・hook・skill への還流先を提案
- `skills/log-failure/references/journal-schema.md`: JSON Lines スキーマ / append 手順 / tag 規約
- `skills/retro/references/aggregation-rules.md`: 集計窓・閾値・jq 集計コマンド（macOS/Linux 両対応）/ 還流先判定ルール
- `hooks/`: SessionStart hook で journal ディレクトリ（`.claude/failure-journal/`）と `journal.jsonl` を初期化

### Notes
- `indie-workflow:retrospective`（主観的なセッション振り返り）とは責務が異なり、並行 install 可能
- journal (`.claude/failure-journal/journal.jsonl`) は gitignore 推奨。journal の Read は retro 実行中のみ（fingerprint の AI 出力汚染を回避）

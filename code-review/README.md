# code-review

Claude Code 組み込みの `/code-review` を中核にしたコードレビュープラグイン。組み込みの指摘を severity × confidence の 2 軸スコアに写し、Issue・仕様との照合（spec-compliance）、コードとコメントの食い違いと書いた値の読み戻し（comment-accuracy）、CLAUDE.md が指す規約の文書との照合（claude-md-compliance）を足して、報告マトリクスでフィルタする。

## 含まれるスキル

### review

PR ベースのコードレビュー。PR が必須（`gh pr diff` で差分を取得）。

中核は self-review と同じく組み込みの `/code-review`（effort high・target は PR 番号）で、subagent が呼び出して指摘を JSON で返す（GitHub issue #712）。review はその指摘を self-review と同じ表で写し、仕様整合・コメント整合・規約整合の reviewer（条件を満たした回だけ）を足す。組み込みに届かない PR の会話（行単位のコメント・返信の同意・PR 本文の意図とスコープ）は、オーケストレーターが組み込みの指摘に `[re-flag]` / `[resolved]` / `[intent-conflict]` / `[scope:out]` のタグを付けて confidence と severity に反映する。組み込みの `--comment` は使わず、PR への投稿は利用者が返答のドラフトから行う。explorer・観点別 reviewer・反証・冷や読み skeptic・meta-reviewer は起動しない

**トリガー**: 「レビューして」「/review」「コードレビュー」

**引数**:
- `[PR番号]` — 省略時は現在のブランチに紐づく PR を自動取得
- `--emergency` — 本番ホットフィックス向けの最小構成レビュー（組み込みを包む agent だけ。仕様整合・コメント整合・規約整合・締めの精査と解説をスキップ。レポート冒頭に「マージ後に通常の /review を実施」バナーを表示）
- `--reviewer-model <opus|sonnet>` — 仕様整合（spec-compliance）の reviewer を起動するモデル（既定は opus）。組み込みを包む agent とコメント整合・規約整合の reviewer は替えない。recall fixture でモデルを比べるために足した口（GitHub issue #674）。recall fixture は仕様ソースを持たないので、#712 以降は比較に使えない

### self-review

セルフレビュー。PR 不要でコミット前・PR 作成前に自分の変更をチェックする。base branch からの全差分（コミット済み + 未コミット）が対象。

中核は Claude Code 組み込みの `/code-review`（effort high）で、subagent が呼び出して指摘を JSON で返す。self-review はその指摘を severity × confidence のマトリクスに写し（important → CRITICAL、nit → MINOR、pre-existing は「既存の問題」の節に分けて件数に入れない）、Issue・spec との照合（spec-compliance の reviewer）・コードとコメントの食い違いと書いた値の読み戻し（comment-accuracy の reviewer。コメントか挙動を変えた回と、別の箇所で読まれる形式へ値を書いた回だけ / GitHub issue #701・#709。`--exclude comment-accuracy` で両方止まる）・CLAUDE.md が指す規約の文書との照合（claude-md-compliance の reviewer。規約の文書を指す回だけ / GitHub issue #774）・コメント推敲・Markdown 推敲・計測（`review:completed`）を足す。explorer・観点別 reviewer・反証・冷や読み skeptic・meta-reviewer は self-review では起動しない（GitHub issue #691）

組み込みの docs によれば、level を付けずに打った `/code-review` は利用者が最後に打った level を使い、`--max-findings` も利用者が打った値を覚える。`claude -p` で渡した値は覚えないとある。self-review のように Skill として呼んだときに渡した値を覚えるかは書いていない。2026-12-17 に m1 で確かめたのは、self-review の後に `--max-findings all` が残らないことだけで、level が残るかは確かめていない。

**トリガー**: 「セルフレビュー」「/self-review」「自分の変更を確認」「コミット前にチェック」

**引数**:
- `[base branch]` — 省略時は自動検出、不明なら確認
- `--staged` — ステージ済みの変更（`git diff --cached`）のみを対象にする
- `--focus <観点>` — 仕様整合・コメント整合・規約整合・コメント推敲の起動を絞る（組み込みの /code-review には効かない。Markdown 推敲を止めるのは `--exclude md-polish`。カンマ区切りで複数指定可）
- `--exclude <観点1,観点2>` — 同一セッションで既に検証済みの観点をスキップする（組み込みの /code-review には効かない）
- `--embed` — 他 plugin からの呼び出し用。終端の Step 7（指摘の修正と報告）を skip し、レポート + 機械可読 findings JSON を return する（feature-dev Phase 6 等で使用）
- `--since=<tree>` — その tree の後に変えた分（delta）を主な対象にする。組み込みの /code-review には delta のパスと前回の対象のファイルを渡す（feature-dev の G-V ループと Phase 6.9、push の前の見直しが渡す）
- `--rereview` — 直前のレビューの指摘を直した後の確認の回であることを申告する（構成は変わらない。計測で修正確認の回を見分けるために使う）
- `--prior-findings=<path>` — 前回の対象（`[{file, line, focus, title}]` の JSON）。範囲を絞った回でも確認対象に戻す
- `--reviewer-model <opus|sonnet>` — spec-compliance の reviewer の行だけを起動するモデル（既定は opus）。組み込みを包む agent・comment-accuracy と claude-md-compliance の reviewer・Markdown 推敲は替えない。recall fixture は仕様ソースを持たないので、fixture でモデルを比べるのには使えない（evals/fixtures/recall/README.md）

### review-triage

PR に既に付いているレビューコメント（AI レビュー bot・人間の inline / 全体コメント）への対応を仕分ける。review / self-review が指摘を出す側なのに対し、こちらは受け取った指摘に応える側。

- 指摘ごとに HEAD のコードで妥当性を確かめ（コメントの主張をそのまま採用しない）、帰属（this-diff / pre-existing / cross-cutting）と対応（fix now / follow-up / 返信のみ / 要確認）を決める
- fix now に決める前に、提案どおりに直すと触る範囲（呼び出し元・テストが頼っている性質・副作用・既定の挙動）を書き出し、失われる役割の代わりを決める。比べ方・キー・正規化・集約を変える修正では、直す前と後で結果が変わる入力（改名・移動・範囲の数の違いなど）と、それを確かめるテストも決める。どちらかが決まらなければ要確認に回す
- fix now には修正後に返す `2.1` の返信へ足す 1 行（修正の影響をどう見たか）を付け、fix now 以外には `reply-tone-guide.md` に沿った返信の下書きを付け、follow-up には起票文面を付ける
- 仕分けでは agent を起動せず、裏取りはメインコンテキストで行う（2026-12-10 決定 / #655。「直さない」判定を反証 agent に回す分岐はやめた）
- 投稿・push・コード修正・Issue 起票は行わない
- 自分の PR に妥当な指摘が付いていれば、続けて「なぜセルフレビューで見逃したか」を会話の記録から調べる（#872）。レビューの回・差分に行があったか・起動した係・開いた行は `scripts/review-miss.sh` が答え、残りは読み取り専用の agent 1 体が読む。後回しにすると決めていた分と、レポートに載せていた分は見逃しに数えない
- 仕組みの抜けは起票案にする。該当の行を開いたのに問題なしとした件は、費用の目安を伝えて承認を得てから今の版でもう一度レビューし、また見逃したときだけ起票案にする。起票は plugin-feedback に任せ、無い環境では表示して終える
- 会話の記録・コード・指摘の本文は PC の外に出さない。起票案は決まった値と汎用の言葉だけで組み立て、リポジトリ名・パス・識別子・指摘の写しはスクリプトが照合して止める。短い語や一般の言葉と同じ名前は照合で分からないので、投稿前の匿名化の確認と全文の承認も省かない

**トリガー**: 「レビューコメントを精査」「レビュー対応を仕分けて」「review comment 精査」「レビューの見逃しの原因を調べて」「なぜレビューで見逃した」「/review-triage」

**引数**:
- `[PR番号]` — 省略時は現在のブランチに紐づく PR を自動取得
- `--missed <PR番号>` — 仕分けをせず、自分のレビューの後にその PR に付いた指摘の原因を調べる（ほかの人の PR でも自分の PR でもよい）
- `--missed <場所> <説明>` — 利用者が「レビューで見逃した」と渡した 1 件の原因を調べる

### metrics-update

code-review の計測結果（`review:completed` の蓄積）を更新し、関連 issue へのコメントと改善案の起票までを固定の手順で回す。集計は `scripts/metrics-update.sh` が出し、skill はどの issue にコメントするか・起票するか・`orchestration-measurement.md ## 15` のベースラインを取り直すかを決める。

- 集計（`metrics-update.sh`）: 見た範囲（計測ストアと手元のログの件数・main の commit・版）、前回の記録からの差分（マシン別・plugin 別・版別の新しい回と、`code-review/` を触った commit）、世代 × effort × size_tier × delta / full で割った比較表（区間・トークン・報告件数・dispatch の欠測率。再レビューを除く。`--split-version` で版の前後に割る）、前回の記録以降の層（前回以前の回との中央値の比較）、層どうしの食い違い（effort を上げた層で下がる指標）、self-review と review の組み込みの `/code-review` を CC の版ごとに分けた集計（起動・fork と包む agent のモデルの不一致・報告件数）と前回の記録以降に初めて現れた版（前回以前の最新の版より新しいものだけ）、`## 15` の更新条件、計測ストアの同期で落とした語彙
- 計測ストア（`REVIEW_METRICS_DIR`、既定 `~/.claude/review-metrics`）は任意。無ければ手元の `events.jsonl` だけで回す
- 既定は読むだけで、`--record` を付けたときだけ前回の実行時点を `~/.claude/code-review/metrics-update-state.json` に書く
- コメントと起票は、本文ファイルを書いてから承認を得て投稿する。本文には retro の「集計」行と「マシン / 版」行を付け、業務情報を置き換える

**トリガー**: 「計測を更新」「計測結果を更新して」「metrics update」「/metrics-update」

**引数**:
- `--split-version <版>` — 比較表をその版の前後に割る（打ち手の効果を見るとき）

## mod: `/guide-diff`（review-guide の読み順で diff を送る）

review-guide を base モード（PR を作る前）で回すと、読み順と比較先（base branch との分岐点のコミット）が git dir に記録される。`/guide-diff` はそれを読み、**分岐点からの diff を読み順どおりに 1 ファイルずつ**ペインに出す（`n` 次へ / `p` 前へ / `c` 比較先の commit をコピー）。`/guide-diff N` で N 番目から開く。組み込みの `/diff` は比較先を default branch までしか選べないので、統合ブランチから切ったブランチでも統合ブランチの他の変更が混ざらない。

- Claude Code 2.1.287 以降の mods（`hooks/hooks.json` の `modules`）で動く。ペインを描けるのは端末と Desktop。VS Code や `-p` では、コマンドの答えとして読み順・行数・比較先のテキストを返す
- mods が無効（`disableAllHooks` / `--safe-mode` / 組織の `allowManagedModsOnly`）でも review-guide 自体は変わらない。記録は読まれないだけ
- 実装: `hooks/guide-diff.tsx`（型の契約は `types/index.d.ts`）。記録を書くのは `scripts/guide-order.sh`

## mod: レビューの進み具合（プロンプトの上の帯）

review / self-review の間、プロンプトの上に 1 行で進み具合を出す。例: `self-review · agent 実行中（完了 4 / 起動 6） · 12 分`

- 段階は「トリアージ中 → agent 実行中 → 統合中 → レポート出力済み・publish 待ち」。レビューが打つ計測の打点（`review-timing.sh` の start / t2）と、agent の起動・完了の数だけから決める（SKILL は変えていない）
- publish か `discard` で消える。2 時間何も起きなければ、止まったレビューとみなして消える。「隠す」で次のレビューまで消せる
- 帯を描けるのは端末と Desktop。実装: `hooks/review-progress.tsx`

## mod: self-review と review-guide を済ませたか（プロンプトの上の帯）

今のブランチで self-review と review-guide を済ませたかを、「レビュー」「ガイド」の信号で出す。どちらの記録も無いブランチでは単独では出さず、dev-workflow の信号が出ている回だけ「まだ」で並ぶ。レビューの実行中は進み具合の行だけを出し、信号は出さない（途中でやめたレビューの行は、「隠す」を押すか 2 時間たつと消え、信号が戻る）。

- 白 `○` はまだ、緑 `✓` は今の変更まで見ている、黄 `⚠` は後で変更かコミットがある・今の変更と照合できない
- 説明（そのブランチで self-review を回した回数、読み合わせで入れた変更など）は、Desktop では信号にカーソルを乗せたときにすぐ横に出る。ターミナルなどでは「説明」ボタンで下に並べる
- dev-workflow が有効なら、動作確認・PR の信号と 1 本につながる（Claude Code が帯の並べ替えに対応している版）。無ければ 2 つの信号だけで出る

- 記録は作業ツリーごとの git dir にある 2 つのファイル。self-review は publish（`scripts/publish-review-event.sh`）が `claude-self-review.json` に、review-guide は `scripts/guide-order.sh` が `claude-review-guide.json` に書く。どちらもレビューした内容の tree とブランチを持つ
- 記録した tree と今の作業ツリーを `git diff --quiet` で比べる（`--staged` の self-review は index と比べる）。同じなら緑、違うか、tree が消えて比べられなければ黄。tree を作れなかった review-guide の記録は head を比べ、違えば黄。branch を持たない古い版の記録は、どのブランチのものか分からないので使わない（回し直すと出る）。未追跡のファイルは比べない
- 回数はブランチごとに数える（直近に回した 20 本分）。回数を持たない古い記録はそれ自体を 1 回と数え、次に回すと 2 回になる
- 読み合わせで入れた変更は、締めのとき `guide-order.sh --close` が記録に足す。読み合わせの前からあった未追跡のファイルと、プラグインが `.claude/` に書く状態のファイルは数えない。締めた後は、締めた時点の内容と比べる（読み合わせで入れた修正は「後で変更がある」に数えない）
- 別のブランチの記録は使わない。片方の記録だけがあれば、他方を「まだ」と出す
- 読み直すのはセッションの開始と、main のターンの終わり。「隠す」で消え、どちらかを回し直すか、読み合わせを締めるとまた出る。実装: `hooks/review-state.tsx`

## mod: `/review-retro`（振り返り集計をモデルを呼ばずに出す）

`/review-retro [引数]` で `scripts/review-retro.sh` をそのまま走らせ、出力を返す。手で集計を回すとき（`--logs ~/Projects/*/.claude/events.jsonl` で合算・`--min-plugin-version <版>` で版を絞る・`--last N`）にモデルを挟まない。引数はシェルで展開するので、`~` と glob は端末と同じに効く。読み方は `references/orchestration-measurement.md` `## 18`。publish の直後にレビューのレポートへ付ける集計は今までどおり SKILL の手順で出る。実装: `hooks/review-retro.ts`

## mod: 計測の記録（`tokens_live`）

review / self-review の publish に載せるトークン消費を、transcript から事後に読むだけでなく**イベントからその場で数える**。モデルへのリクエスト 1 回ごとの usage と subagent の起動を記録し、publish の直前に `~/.config/claude-review/live/<session id>.json` へ書き出す（`CLAUDE_REVIEW_CONFIG_DIR` で差し替え可）。publish はそれを `tokens_live` として transcript 由来の `tokens` と並べて載せ、一致したかを `agree` に残す。

- transcript を引けない・取り違える回（#246 / #263）にも値が残る。background で起動した体の数も分かる
- 記録は数値と agent の種類だけ。prompt・description・本文は持たない
- mods が無効な環境では記録が無く、`tokens_live` も載らない（欠測扱いにもしない）。契約は `references/orchestration-measurement.md` `## 16`
- 記録する step は 20000 件（`MAX_STEPS`）まで。超えた分は数えず `truncated` を立てる。上限は `CLAUDE_REVIEW_LEDGER_MAX_STEPS` で下げられる（テスト用。上げる向きには効かない）。下げると `tokens_live` は実際より小さく出る
- 実装: `hooks/review-ledger.ts`。mods の入口は `hooks/mod.ts`（`modules` はプラグインに 1 つしか書けない）

## 機械層の先行実行（self-review のみ / opt-in）

**agent の担当を「機械が決められないもの」に限る**ための前段。プロジェクトのリポジトリルートに `.claude/review-oracles.sh` を置くと、self-review は agent の起動の**前に**（Step 1.7）それを実行する。置かなければ何も起きない（完全 no-op）。

```bash
#!/usr/bin/env bash
# .claude/review-oracles.sh — 存在自体が宣言
# exit 0 = 緑 / 1 = 検出あり（stdout に内容）/ 2 = 判定不能（緑と区別される）
npm run lint && npm run typecheck && npm test
```

- **`red` でも自動停止はしない**。「直してから」「このまま続行」を確認する（機械層が赤くても設計レビューを先に受けたいことがある）
- **`timeout`（既定 300 秒）/ `error` は緑と区別**して欠測として扱う。倒すと「機械層が死んでいる」と「通っている」が区別できなくなる
- 続行時は出力を reviewer に「既知」として渡すが、抑制は **同一 file:line × 同一ルール**に限る（同じ箇所の別欠陥は報告させる）
- コマンドはプラグイン側で推測しない（`package.json` からの推測は誤検出時に任意コマンドの実行になる）

設計判断と撤回条件: `.claude/adr/20260817170000-machine-layer-before-self-review-agents.md` / 運用の正本: `references/machine-layer.md`

## 解説する対象の決め方（review-guide）

| 渡した引数 | 対象 |
|---|---|
| PR の番号・URL・ブランチ名 | その PR。取れなければ、`gh` が出した理由を示して止まる |
| 別のリポジトリの PR の URL | 解説せずに止まり、そのリポジトリで開き直すよう案内する |
| `--base <ref>` | 分岐点から今の作業ツリーまでの差分 |
| なし | 今のブランチの PR。PR が無ければ、base branch との差分 |

引数なしの回に認証切れなどで `gh` が失敗したら、PR があるかを確かめられなかったことをレポートの冒頭に書き、base branch との差分を解説する。GitHub 以外の remote だけのリポジトリでは書かない（`gh` がログインしていない GitHub Enterprise も、見分けられないので同じ）。対象は `scripts/guide-target.sh` が決める（GitHub issue #834）。

## 読み合わせの進み方（review-guide）

`--walkthrough` は、精読をすべて読んで確かめ、直せるものを直してから、読み順ガイドと、選んだ精読の解説を番号順に出す。解説するのは一部で（件数の目安は `--top N` で変えられる）、判断を聞く精読は必ず入る。残りも番号で頼むと解説が出る（GitHub issue #855）。図にすると説明が短くなる所には図が付く。

手元の実行や公開の文書で分かることは、聞かずに確かめる。それでも決まらず、答えが分かっても直し方が変わらない点は、締めに件数だけを書く。

止まるのは次の 2 つだけにしている（GitHub issue #826）。

- 判断を聞く精読（直し方が複数ある・仕様の判断が要る・diff の外へ広がる、など）。1 問だけ聞き、答えを受けたら残りの精読を続ける
- 最後の「ほかに気になるところは」（聞くことが残っていればその 1 問）

出した解説への質問・修正の指示は、「2 の副作用を教えて」のように精読の番号で書ける。「1 件ずつ」と頼むと、概要の後と精読 1 件ごとに止まる。`--hide-guide` は解説を表示せずに全精読を通し、精読ごとの結果と締めを出す。

## 読み合わせの後の変異テスト（review-guide / opt-in）

review-guide の読み合わせ（`--walkthrough`）は、締めに `変異テスト: <提案する / 不要 / 道具なし> — <理由>` の 1 行を出す。変更が分岐・境界・検証ロジックを（SQL・設定値などの文字列の中でなく、ソースの式・文として。正規表現のリテラルと宣言のある回は例外）触り、その振る舞いにテストがあるときだけ `提案する` になり、回し方と所要の目安が付く。review-guide は回さない。回すかと、回す前に聞くかは締めを読む呼び出し元（feature-dev の Phase 7・issue-workflow の軽量フロー・dev-workflow の git-commit-helper）が決める（聞かずに回す呼び出し元も、回すかを聞いて承認を得てから回す呼び出し元も、回すかを聞くだけで自分では回さない呼び出し元もある）。回した呼び出し元は生存した変異を報告する。

道具は、リポジトリのルートに `.claude/mutation-test.sh` があればそれを使う（存在自体が宣言）。無ければルートの設定ファイル（Stryker の `stryker.config.*` 等か `package.json` の `@stryker-mutator/*`、`pyproject.toml` の `[tool.mutmut]` / `setup.cfg` の `[mutmut]`、`.cargo/mutants.toml`）から推測する。どれも無ければ `道具なし` で、導入は提案しない。

```bash
#!/usr/bin/env bash
# .claude/mutation-test.sh — 存在自体が宣言。呼ばれ方: bash .claude/mutation-test.sh --base <ref>
# 対象は `git diff <ref>` に出る変更（未追跡のファイルは対象外）。範囲を絞るのは宣言の側
# exit 0 = 実行した変異に生存なし（上限・タイムアウトで未実行が残った回を含む）、
#          または未計測（対象行・変異が 0 個）。どれかは stdout で見分ける
# exit 1 = 生存あり（stdout に file:line と変異）か、途中で止まった（stderr に中断の FATAL と実行済みの件数）。stdout と stderr の両方で見分ける
# exit 2 = 判定不能
# 見分ける手がかりは宣言が出す: 未実行が残った回は実行した数と未実行の数を stdout の集計に、
#   未計測の回は集計の代わりに未計測と分かる 1 行を stdout に、途中で止まった回はその旨と実行済みの件数を stderr に出す
# 所要の目安: 変異 1 個あたり約 20 秒・上限 25 個
exec python3 scripts/mutate_changed.py "$@"
```

手がかりの語は宣言が決める。この repo の宣言（mutation-test.py を呼ぶ）では、集計の「上限で未実行 N」「タイムアウト N」、集計の代わりに出る「変異対象の変更行が無い」「変異 0 個」の行、stderr の中断の FATAL がそれに当たる。

契約の正本: `references/review-guide-format.md` の「変異テストの提案」

## レビュー構成

review と self-review は同じ形で動く（self-review は GitHub issue #691、review は #712）:

| 層 | 起動 | モデル |
|---|---|---|
| 組み込みを包む agent | 常に 1 体。Skill tool で組み込みの `/code-review high` を 1 回呼び、指摘の JSON 配列をそのまま返す | opus |
| 仕様整合（spec-compliance） | Issue・session-context・PR に紐づく Issue・knowledge・repo の仕様書のどれかがある回 | opus（`--reviewer-model` で sonnet） |
| コメント整合（comment-accuracy） | コメントの追加・変更か、挙動の変更がある回。別の箇所で読まれる形式（ファイル・DB・URL など）へ値を書いた回 | opus |
| 規約整合（claude-md-compliance） | CLAUDE.md / AGENTS.md が規約の文書（`docs/rules/`・CONTRIBUTING・`.claude/rules/` など）を指している回。リンク先を読んで diff と照合する（GitHub issue #774）。リンク先が判断を任せた別の文書は、指摘か修正案に関わる箇所だけを読む（GitHub issue #869） | opus |
| コメント推敲・Markdown 推敲 | self-review だけ | opus |

組み込みの指摘は important → CRITICAL / 90、nit → MINOR / 80 に写し、pre-existing は「既存の問題」の節に分けて件数に入れない。報告閾値の既定は `MINOR` なので、nit も本文に出る。`review_severity_threshold` で閾値を上げた review では、nit を本文ではなく 🔁 付録に並べる。仕様ソースがある回は、Issue に記録されたスコープと決定に照らして外す・下げる（典拠の `file:line` を示せる指摘だけ）。

旧版の Phase 0 トリアージ（explorer・観点別 reviewer・specialist）と動的ラウンド（meta-reviewer・冷や読み skeptic・反証レイヤー）は、どちらの skill も起動しない。これらの層のプロンプトと、userConfig の `enable_meta_reviewer` / `enable_adversarial_verify` / `enable_recall_skeptic` は消した（GitHub issue #712）。payload の `adversarial_verify` / `recall_skeptic` / `meta_reviewer` は `skip_reason: "builtin"` で記録を続ける。

## severity × confidence の 2 軸スコアリング

各指摘に 2 つの独立した軸でスコアを付与し、その組み合わせで報告可否を決める。

- **confidence（確信度）** — 指摘が事実として正しい確率（0-100）。reviewer が diff・ファイル Read・explorer 結果でどれだけ裏付けられるか
- **severity（重大度）** — 指摘が当たっていた場合の影響の大きさ。BLOCKER / CRITICAL / MAJOR / MINOR の 4 段階

単一軸（confidence のみ）では「重大だが不確実」（race condition の疑い）と「軽微だが確実」（typo）を区別できなかった。2 軸化により、重大な疑いは不確実でも人間に届け、軽微な指摘は十分に確かな時だけ出す非対称運用ができる。

### 報告マトリクス

| severity \ confidence | <60 | 60-79 | 80-94 | 95+ |
|---|:---:|:---:|:---:|:---:|
| **BLOCKER** | skip | 報告 | 報告 | 報告 |
| **CRITICAL** | skip | skip | 報告 | 報告 |
| **MAJOR** | skip | skip | skip | 報告 |
| **MINOR** | skip | skip | 報告 | 報告 |

- BLOCKER は confidence 60+ で報告（見落としの代償が大きいため不確実でも人間判断を促す）
- MAJOR は confidence 95+、MINOR は 80+ で報告（根拠の薄い nitpick を自動除外）。報告閾値を `MAJOR` 以上に上げた回は、MINOR を本文に出さない

仕様整合・コメント整合・規約整合の指摘の confidence は複数エージェント検出・CLAUDE.md 記載（+20）等で加減算する（explorer の裏付け・冗長ペア合意は GitHub issue #712 より前の review の規則）。組み込みの指摘は写し替えの値に、review では PR の会話のタグの加減算と降格、仕様ソースによる外し・下げだけを掛ける（self-review はスコープの判定だけ）。根拠が個人的好みのみの指摘は 40 で、repo で検証できない外部状態に依拠する指摘は 75 で上限クランプする。詳細は `references/scoring-guide.md` を参照。

### 総合判定

報告マトリクス通過後の残存指摘から、`Approve` / `Approve with nits` / `Needs work` を決定的に導出する（BLOCKER/CRITICAL 残 → Needs work、MAJOR/MINOR のみ → Approve with nits、ゼロ → Approve）。MINOR / nit の積み残しを理由に承認を保留しない。

### userConfig による閾値カスタマイズ

| キー | デフォルト | 説明 |
|------|-----------|------|
| `review_severity_threshold` | `MINOR` | 報告対象の最低 severity（BLOCKER / CRITICAL / MAJOR / MINOR）。review と self-review の両方に効く（`MAJOR` にすると self-review の軽い指摘も本文から外れ、組み込みのレビューの分は付録にも出ない）。実効値は triage-signals.sh が決める（self-review は Step 1、review は Step 2） |

## Event Bus 連携

review / self-review は完了時に `review:completed` イベントを Event Bus（`.claude/events.jsonl`）に publish する。payload は `pr` / `missing_coverage` / `result_grid`（high/medium/low/skip/error の集計）等。後段の集計・PR コメント自動投稿の土台として使う。

### 振り返り集計（v2.62.0）

publish の直後に `scripts/review-retro.sh` が蓄積イベントを集計し、レポートの後ろに出す。effort × 規模帯の所要時間、体数と壁時計の相関、検出 → 報告の歩留まり、反証 verdict 分布、動的層の発火率、**トークン消費と体数の相関**（v2.65.0 / review のみ）、self-review の回し直し（回し直しの回数・上限に達した回・前の Step 7 で直した行が次の回の見直しに数えられたか / GitHub issue #643）、計測マーカーの欠測率を出し、**各層のロールバック条件・再監視条件に該当したときだけ ⚠️ シグナル行**を立てる。単体でも実行できる:

```bash
bash <plugin>/scripts/review-retro.sh              # 全期間 + 直近 30 日
bash <plugin>/scripts/review-retro.sh --last 20    # 直近 N 件
bash <plugin>/scripts/review-retro.sh --json       # 機械可読
bash <plugin>/scripts/review-retro.sh --logs ~/Projects/*/.claude/events.jsonl   # 複数リポジトリを合算
bash <plugin>/scripts/review-retro.sh --logs ... --show-paths   # 母集団行に生のパスを出す（手元の調査用。公開先に貼らない）
```

出力にはマシンの生の名前とリポジトリのパスを出さない。マシンは label（`~/.config/claude-review/machine-label` に置いた `m1` などの値。未設定なら salt 付き HMAC の `m-xxxxxxxx`）で、`--logs` のパスは `<repo sha=xxxxxxxx>/.claude/events.jsonl` の形で出る。`~/.config/claude-review/post-publish` を実行可能にして置くと、publish が成功するたびに切り離して起動する（計測ストアへの同期を蹴る任意のフック。publish は待たない。shebang の無いスクリプトは `/bin/sh` で読む）。計測ストアとローカルのログを `--logs` で合算しても、同じイベントは `(ts, plugin)` で 1 件に数える。

### 直した修正を見直さないままの push を止める（v2.176.0）

self-review の Step 7 で直した修正を回し直さないまま push すると、最初の push を 1 回止める（GitHub issue #637）。直した行に入った退行が、push の後に外のレビューで見つかった実例がある。

- Step 7 の `prior-fixes.sh after-fix` が、回し直すべきか（`next=`）を記録に残す。次の self-review の Step 1 が見直しの開始を記録する
- `git push` の前の PreToolUse hook（`hooks/scripts/unreviewed-fix-guard.sh`）が `prior-fixes.sh push-check` を呼ぶ。回し直すべきなのに見直しが始まっていなければ push を止めて、`--since=<tree>` を付けた回し直しを案内する。見直すかは Claude が利用者に聞かずに決め、結果と理由を 1 行で伝える。コードの分岐・入出力か、Claude が従う手順書の動きを変えた修正は見直し、テスト・コメント・説明の文書・言い回しだけなら見直さずに push する。規約（CLAUDE.md など）の規則を変えた修正と、テストを弱めた修正も見直す。回し直しは 1 回までで、レビューを通していない行は PR を作る前の報告に残す（GitHub issue #824）
- 案内に出るファイル数と行数には、レビューの後に取り込んだ main の変更を入れない（衝突を直した行は入る）。main の分を見分けられない回は、main の変更も数えて判定する（GitHub issue #804）
- 同じ作業ツリーのまま push をもう一度実行すれば通す。止めた後に main を衝突なしで取り込んだだけのときも通す。回し直しの上限に達した回（`next=stop`）・記録が無い回・今のブランチが修正を持っていない回（下の項）・作業ツリーを読めないか記録を書けない回・`--dry-run`・ブランチを消すだけの push は止めない
- 見直しに数えるのは、修正がその回の差分に入っていた回だけ。未追跡のファイルにある修正は、`git add` してから見直す（GitHub issue #868）
- 別のブランチに残した記録は、修正を持ち越していれば使う。マージの後に同じ名前で作り直したブランチでは使わない。修正を持ったままブランチを切った回・改名した回・cherry-pick した回は止める。持ち越したかを決められない回も止める。既知の限界は `references/prior-fixes-guide.md` の 5 節（GitHub issue #804）
- 上限に達した後、同じ `--since=<tree>` で回し直しを始めた回は、レビュー役を起動する前に止め、レビューを通していない行を示して締める。利用者が回し直しを指示した回、`--since` の無い回、`--staged` の回、今のブランチが修正を持っていない回は止めない（GitHub issue #860）
- `timeout 120 git push`・`cd <dir> && git push`・`env X=1 git push`・`/usr/bin/git push` のように、前に何か付いた push も止める
- 既知の限界: `bash -c "git push"`・`eval "git push"`・`bash <<EOF` のように、文字列や heredoc でシェルに渡した push は止めない。`out="$(git push)"` のように、二重引用符の中やバッククォートで実行する push と、`cd "$DIR" && git push`・`git -C "$DIR" push` のように push 先が変数やコマンド置換で決まる push も止めない（GitHub issue #647）

### commit 前の外部 ID の知らせ

`git commit` の前の PreToolUse hook（`hooks/scripts/external-id-reminder.sh`）が、staged なコメントに残った Linear の ID・URL を知らせる（止めない）。見るのは、`cd` と `git -C` を追って決めた、commit する作業ツリーの staged な変更。

既知の限界: `bash -c "git commit"`・`eval "git commit"`・`bash <<EOF` のように、文字列や heredoc でシェルに渡した形では知らせない。`out="$(git commit)"` のように、二重引用符の中やバッククォートで実行する commit と、変数や alias に入れた git（`$G commit`）でも知らせない。`git -C "$DIR" commit`・`cd "$(git rev-parse --show-toplevel)" && git commit`・`--git-dir` 付き・`GIT_DIR=<dir> git commit`・`env -C <dir> git commit`・`cd - && git commit` のように作業ツリーを決められない形でも知らせない（GitHub issue #791）。

同一 diff への二重レビュー（self-review 直後に PR レビューを回す等）は `scripts/detect-recent-review.sh` が diff の内容ダイジェスト（同じ skill の再実行で一致）と変更ファイルの集合（skill を跨いでも一致するが、中身が同じとは限らない）で突合し、検出時に一致の強さに応じた文で続行可否を確認する。同じ skill の回し直しで中身が変わった（ファイル集合だけが一致した）回は重複と見なさず、確認を出さない。

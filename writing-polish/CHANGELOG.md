# Changelog

このプロジェクトのすべての注目すべき変更を記録する。

形式は [Keep a Changelog](https://keepachangelog.com/ja/1.0.0/) に準拠し、
[Semantic Versioning](https://semver.org/lang/ja/) に従う。

## [0.13.2] - 2026-12-27

### Changed

- `structure-review` の frontmatter から、効いていなかった `effort: medium` を外した。動作は変わらない（GitHub issue #631）

### Fixed

- `writing-polish` の深さを決める実行時の effort を、Bash の `printenv CLAUDE_EFFORT` で取るようにした。これまでの本文の変数は、SKILL.md を Read で読む回には展開されず、値が渡っていなかった。空のときは `medium` として扱う。frontmatter の `effort` は、同名の command が先に使われて効いていなかったので外した（GitHub issue #631）

## [0.13.1] - 2026-12-20

### Fixed

- structure-review の SKILL.md と writing-polish の references が、このプラグインの開発 repo にしか無い CLAUDE.md の節と `docs/` の文書を出典として名前で引いていた。別の repo では引いた先が無いので、出典の名前を消した。writing-polish の references には、引いていた原則の中身を短く書き足した（GitHub issue #726）。

## [0.13.0] - 2026-11-29

### Added

- **skill `structure-review`（command と同名の対）と agent `reader-reviewer` を足した**（2026-11-29 決定 / GitHub issue #548）。経営層に出す計画書・報告書の組み立てを、前例の文書（前回の計画書・振り返り）と突き合わせて見直す。観点は前例との突き合わせ・章どうしの論理・節ごとの粒度・読み手役の独立レビュー・事実の照合（`--ref` を渡したときだけ）の 5 つ。読み手役は opus で道具は Read だけ、CLAUDE.md を読まず、書き手の結論と main の指摘を受け取らない。読み手役が前例や対象文書の内容を主張した質問は、利用者に渡す前に原文と照合する。直すかは指摘ごとに 1 件ずつ決める。#547 から回した「要約や背景に一部の場合だけの話を入れない」観点は、節ごとの粒度に入れた。1 文書のレビューから拾った観点なので、固定の規則にせず発火条件と保全条件で書き、前例の様式を既定より優先する
  - blocker: writing-polish の中核原則（最小差分・構造を壊さない）は絶対制約で、節や表の行を足し引きする見直しを同じ skill に入れると、その原則を破る。読み手役のレビューには別コンテキストの agent が要り、writing-polish の allowed-tools（Agent なし）では起動できない
  - fallback: structure-review が使えない環境では、語句は `writing-polish --tone report` で推敲し、組み立ては前例を横に置いて人が見る。読み手役のレビューは、別のセッションに文書と前例だけを渡して代える

### Changed

- writing-polish の SKILL.md に、文書の組み立ては structure-review の領分で、組み立てを先に見直すと推敲の手戻りが少ないことを書いた（#548）

## [0.12.0] - 2026-11-28

### Added

- **文書種別「計画書・報告書（経営層向け）」（`--tone report`）を足した**（2026-11-28 決定 / GitHub issue #547）。想定読者は業務の細部を知らない部長・社長で、文体は前例の様式に合わせる（敬体・常体どちらも可、1 文書内で統一）。この種別では次の観点を effort に関わらず当てる。種別を選ぶことが、この水準の推敲を求めることにあたるためである。日付は「2026年4月1日」の形にする（表・ファイル名・コード・前例の様式が ISO 形式を使う箇所は除く）。読点は 1 文に 2 個までにする（ほかの種別は 3 個のままで、同梱 textlint の設定は変えていない）。あわせて（）書きを文に組み込み、話し言葉寄りの接続を書き言葉に寄せ、どの画面の話か分からない文を指摘する。内容からは自動で選ばず、`--tone report` か利用者の明示で選ぶ。他の種別に書き言葉への寄せを当てると、原文の声を均してしまうため
- **種別を問わない推敲の観点を tone-guide の既存カテゴリに足した**（#547）。列挙を受けるまとめの「という」と「といった」、機能がすること以上の効果、仕様どおりの差を誤りと読ませる語、多い方の場面に合わない動詞、利用者の操作を起点にしない文、1 文内の同じ名詞の繰り返し（別名には言い換えない）、細かすぎて伝わらない条件、直訳調の和語の動詞。削るときに比べる相手の固有名を落とさない歯止めも足した。1 文書のレビューから拾った観点なので、固定の対訳は載せず、発火条件と保全条件で書いた。どれも任意の提案で、動詞・条件は要確認にした（効果の言い過ぎは書き換えず指摘に留める）。既定の effort（medium）では出ず、high 以上か `--aggressive` で出る。固有名の歯止めはどの effort でも効く。曖昧語の例には時期・条件のぼかしを足した。こちらは既存の曖昧語と同じ扱いで、置き換える具体値が分かれば既定の effort でも出る。推敲側が具体値（数値・範囲・時期・条件）を知らないときは書き足さず、任意の指摘に留める（既定の effort では出ない）。要約や背景に一部の場合だけの話を入れない、という観点は文の配置に関わるので入れず、文書の組み立てを扱う #548 に回した

## [0.11.0] - 2026-11-28

### Changed

- **textlint のルールパッケージを解決できないときは、LLM 判定で続けずに推敲を止める**（2026-11-28 決定 / GitHub issue #559）。
  これまでは警告を 1 度出して LLM 判定だけで推敲を続けていた。警告は推敲結果の前に 1 行出るだけで見落としやすく、
  決定的チェックが効いていない推敲結果がそのまま採否に回っていた。#72（未導入時の確認）と #73（v15 の
  `No rules found` の検出）は「fail させない」前提で入れたもので、ルール解決の失敗についてはこの前提を改めた
  （textlint 本体が無い回の確認フローは変えていない）。止めるときは、未解決のルールパッケージと導入コマンド
  （mise 環境は `mise reshim` も）を示す。textlint が PATH にあっても起動しない回（`textlint --version` が失敗する）も
  同じく止め、ルールではなく起動の問題として示す
- **embed モードでも黙って LLM 判定に倒さない**。推敲結果（`POLISH_RESULT_START`〜`END`）を返さず、未解決のルールと
  導入コマンドを書いて、末尾を `[embed-mode: polish-failed, linter-unresolved]` にする。`POLISH_RESULT` を抜き出す
  呼び出し元は抜き出すものが無いので推敲前の本文を使い、末尾のマーカーで成否を見る呼び出し元（code-review の Markdown 推敲）は
  推敲できなかったものに数える。呼び出し元の手順は変えていない

### Fixed

- **textlint 本体が起動しない環境で、SessionStart の依存チェックが「ルールパッケージが全部未解決」と出していた**。
  本体が起動しないとルールごとの確かめも全部失敗するので、全ルールを未解決として数え、入れても直らない
  `npm i -g` を案内していた（実測: m1 で mise の shim が node の版を決められず `textlint --version` が失敗する状態）。
  ルールを確かめる前に本体が起動するかを見て、起動しなければその旨と出力の 1 行目を出す。python3 が PATH にあっても
  起動しない回も、`config-error`（同梱 textlintrc の問題）に化けずに判定できないものとして扱う

### Added

- **環境変数 `WRITING_POLISH_ALLOW_LLM_ONLY`**: 設定すると、ルール解決に失敗しても止めずに続ける
  （通常は警告を 1 度出して LLM 判定、embed は警告なしで LLM 判定）。未導入時の確認を飛ばす
  `WRITING_POLISH_SKIP_LINTER_PROMPT` とは別物で、そちらはルール解決の失敗には効かない（設定していても止まる。
  以前はこの変数でルール解決の失敗の警告も消えていたので、警告を消していた環境では止まるようになる）
- **`scripts/textlint-unresolved.sh`**: 同梱 textlintrc のルールパッケージのうち解決できないものを `status=` / `missing=`
  の行で出す。SessionStart の依存チェック（`check-deps.sh`）にあった切り分けを移し、skill の手順と hook の両方から呼ぶ

## [0.10.2] - 2026-10-15

### Fixed

- **他のスキルから `--embed` で呼ばれたとき、推敲結果を書いたところでターンが終わり、呼び出し元の手順が
  止まっていた**（feature-dev・issue-workflow・pr-creator で観測）。Skill tool で呼ばれたスキルは subagent ではなく
  同じ会話の中で動くので、返却フォーマットだけを書いてツールを呼ばないと、そこでターンが終わる。embed の契約は
  「結果だけ返す」だけで、戻ったあと呼び出し元の手順を続けよという指示が無かった（実測: follow-up が推敲結果を
  出したところで止まり、Issue ファイルを書かないまま終わった）。command 本文・SKILL.md・presentation-guide に
  「返却フォーマットを書いても終えず、同じターンのまま呼び出し元の次の手順を実行する」を足した。
  変更が 0 件の回も同じで、「推敲の必要なし」と返して終わる規則には embed では終わらない但し書きを足した
  （0 件の embed は原文と「変更点: なし」とマーカーで返す）。
  末尾のマーカー `[embed-mode: polish-only, no-prompt]` は code-review が戻りの確認に使うので変えていない

## [0.10.1] - 2026-09-19

### Fixed

- **references/ を Glob で探して読めないまま推敲していた**。SKILL.md / command 本文の
  `references/tone-guide.md` が相対表記だったため、model が cwd 配下を Glob し権限で拒否され、
  校正ルールの正本を読まずに SKILL.md の要点だけで推敲していた（実測: `claude plugin eval` の
  サンドボックスで「tone-guide.md は cwd 外にあり Glob が拒否されたため読めませんでした」と
  自己申告して続行）。参照点を `${CLAUDE_PLUGIN_ROOT}/skills/writing-polish/references/` の
  絶対パス + `Read` 指示に改め、冒頭に「Glob で探さない」を明記した

## [0.10.0] - 2026-09-17

### Added

- **SessionStart hook `check-deps.sh` を追加**（初の hook）。textlint 本体の有無に加えて、
  **同梱 textlintrc のルールパッケージが解決できるか**を probe する。textlint v15 は 1 つでも
  欠けると全ルールを黙って drop して `No rules found` を exit 0 で返すため、`command -v` では
  「入っているのに効いていない」を検出できない（実測: 開発機で `ja-no-redundant-expression`
  1 つの欠落により 4 preset 全部が効いていなかった）
  - config 全体で失敗したときだけルールごとに切り分け、**欠落パッケージ名と
    `npm i -g` コマンド**を WARN で出す。揃っていれば無音、`once: true`
  - 契約テスト（`test_misc_hooks.py` の check-deps 共通契約）に自動で載る。加えて stub textlint で
    「欠落 1 件を名指しする」「全部解決なら黙る」を `WritingPolishCheckDepsTest` で直接見る
- plugin.json の `_requirements` 導入コマンドに `textlint-rule-preset-ai-words-ja` を追記

## [0.9.0] - 2026-09-17

### Added

- **`textlint-rule-preset-ai-words-ja` を同梱 textlintrc に追加**。既存の `preset-ai-writing` が
  書式の tell（絵文字・機械的リスト・hype）を見るのに対し、こちらは語彙の tell（「効く」「壊れる」
  「見張る」等 約 50 語。形態素解析で活用形も拾う）を見る。tone-guide カテゴリ 4 に `no-ai-words` を
  マップした
  - **`allows` で 8 語を除外**（実測 / 正本 / 経路 / 漏れ / 走る / 効く / 検査 / ゲート）。
    本リポジトリの CLAUDE.md（305 行）に素で当てると 65 件、除外後 23 件。上位 2 語だけで 30 件が
    house 語彙だったため。severity は warning（採否は LLM 側）
  - 導入コマンド・ルール未解決時の警告文にパッケージ名を追記。`no-short-topic-comma` は上流既定の
    無効のまま

## [0.8.4] - 2026-09-05

### Fixed

- **同名 command の description に `トリガー:` を複製した**（GitHub issue #206）。command 名と skill 名が
  同名だと、スキル選択の一覧に載るのは `commands/*.md` の description だけで **`SKILL.md` 側は
  router に届かない**。`トリガー:` 必須の規約は SKILL.md にだけ掛かっていたので、字面は通るが
  ルーティングには効いていなかった。対象: `writing-polish`。
  - **移動ではなく複製**（SKILL.md 側は残す） — `check_router_trigger_drift` が SKILL.md の
    `トリガー:` を入力にしており、移動するとその機械ガードが沈黙する
  - 引用符なしの description に `トリガー:` を足すと YAML の `key: value` と解釈されて frontmatter が
    壊れるので、二重引用符で囲んだ（既存の書式に揃えた）
  - `validate_plugin_quality.py` が同名ペアの commands 側にも `トリガー:` 必須を error で強制する
    （`[trigger-cmd]`）

## [0.8.3] - 2026-08-28

### Fixed

- **doc と実装の乖離を掃引した**（GitHub issue #185）。旧 linear-workflow / indie-workflow の
  死んだ参照の張り替え、README が実装と食い違っていた記述（欠落していた表の行・設定キー・
  引数・エラー文言）の訂正が主な内容。挙動の変更は無い

## [0.8.2] - 2026-08-28

### Changed

- **`plugin.json` の description を 980 → 163 字に圧縮した**（GitHub issue #183 /
  設計 `.claude/designs/20260610-plugin-description-diet.md`）。description は「これは何の
  プラグインか」を伝える 1〜2 文だが、バージョンアップごとに機能詳細を積層してリリースノート化
  していた。落とした詳細は CHANGELOG / README / SKILL.md に既出で情報は失われない。
  あわせて `validate_plugin_quality.py` に 400 字の上限検査（非ブロッキング warning）を追加し、
  再発を機械強制に寄せた

## [0.8.1] - 2026-07-16

### Changed

- `writing-polish` skill の description を圧縮（常駐コンテキスト削減）。校正ルール正本（tone-guide）・コードコメント自動判定の内部機構（fail-safe / docstring 保全）・code-review 責務分離の説明を SKILL.md 本文へ降ろし、description は what + トリガー + 引数に絞った（起動判断に必要な情報は維持、eval pass^k=3 で選択精度の非退行を確認）。

## [0.8.0] - 2026-07-12

### Added

- **コードコメント種別の自動判定（自動ルーティング）**。`--tone code-comment` の明示なしでも、対象の内容シグナルからコードコメントを検出して校正ルートを自動で切り替える（SKILL.md ステップ 1）。
  - **自動検出シグナル（軽量な行構造判定）** — 行頭のコメント記号（`//` `#` `--` `;` `/*` `*` `///` `/**` `<!--`）や `"""`/`'''` docstring、ソース拡張子（`.ts`/`.py`/`.go` 等）でコメント行に閉じた対象。行頭位置で判定し、語中・URL 内の `//`・文中の `#hashtag` では発火しない。ファイル全体を言語別構文でパースする重い処理はしない（0.7.0 の設計判断を踏襲）。
  - **誤爆ガード（fail-safe）** — 確信が持てない・散文とコメントが半々なら**散文デフォルトに倒す**。散文をコメント削除ルートに誤爆させる損失（情報削除・不可逆）は、コメントを散文ルートで処理する取りこぼし（効果が薄いだけ）より重い、という非対称を優先する。Markdown の `#` 見出し・`<!-- -->` は散文扱い。自動で決められないときだけ 1 行で確認する（過剰に聞かない）。
  - **混在対象** — ソースファイル全体などコメントとコードが混在する対象では、コメント行だけを code-comment ルートで扱い、コード本体は対象外にする。

## [0.7.0] - 2026-07-12

### Added

- **コードコメント種別の校正分岐**を追加（`references/code-comment-guide.md` 新設）。散文（PR / Issue / コミット等）とは処理を分け、コメント固有の観点だけを別正本にした。中核は語句の言い換えではなく「このコメントは要るか（残す / 凝縮 / 削除）」の判定。
  - **観点 A: what コメント検出** — コメントが被コメント行の機械的な言い換えに閉じているかを判定し、コード逐語訳（`i++ // i をインクリメント`）を削除候補にする。従来の散文カテゴリには存在しなかった最重要観点。
  - **発火条件を厳格化（fail-closed）** — 削除候補は「コード行と 1:1 対応・why/制約/gotcha/意図を一切含まない・保全 subtype でない」を全て満たすときのみ。一つでも欠けるか判断が割れれば保全側に倒す。`// 昇順でソート（後段の二分探索が前提）` のような「what に見えて why を含む」コメントの誤削除を防ぐ。
  - **subtype 別の保全境界** — docstring / JSDoc（API 契約なので what 正当）・TODO / FIXME・ライセンスヘッダ・区切りコメント・コメントアウトされたコードを保全対象として分離。
  - **責務分離** — 判定は「コメント単体の自明性」に限定し、「コメントとコードの矛盾」（正しさ検証）には踏み込まない（code-review の領分）。宣言でなく判定手順で線引き。
  - **提示側の安全弁** — コメント削除提案は不可逆度が高い（情報損失 + 実ファイル変更）ため常に `[任意][要確認]`、保全明示とセット。新アクションは足さず既存採否フローで「修正案＝削除」として表現。ただし `[任意][要確認]` は presentation-guide の low/medium 抑制対象なので、コメント削除だけは**抑制の例外**として既定 effort でも出す（抑制したままだと what 削除が既定で空振りするため。両ファイルに例外を明記）。
  - SKILL.md に種別判定を追加（発火は「コメント断片直接指定 / Edit 対象行がコメント / `--tone code-comment`」に限定。言語別コメント構文の汎用パースはしない）。コードコメント種別では textlint を skip（散文向けで誤検知が多い）、embed 経路では非発火（委譲元は散文成果物のため）。
  - tone-guide の「唯一の判断基準」宣言と文書種別表を更新し、コメント種別は code-comment-guide を主正本にする旨を明記。
  - 設計は design-review（minimal / clean / pragmatic / risk 4 視点）の findings 9 件を反映して確定。

## [0.6.2] - 2026-07-02

### Fixed
- `tone-guide.md` の textlint 委譲境界を同梱 config の実態に整合。同梱 `textlintrc.json` が実際に有効化するのは `preset-ja-technical-writing` / `ja-no-redundant-expression` / `preset-ai-writing` のみで、表記系（`preset-japanese`）・敬体常体統一（`preset-JTF-style`）・差別語（alex）は同梱外。各観点に ✅/⚠️ を付し、⚠️ の観点は config を拡張しない限り LLM が判定を続ける旨を明記（従来は「導入済みなら LLM は linter に乗らない指摘に集中」の記述で、同梱外の観点が linter からも LLM からも漏れる恐れがあった）
- `commands/writing-polish.md` の frontmatter に `user_invocable: true` を追加（doc/spec 系 command の表記統一）

## [0.6.1] - 2026-06-26

### Fixed

- **textlint v15 のルール解決失敗を検出できず警告が出ない問題を修正**（GitHub issue #73）。config が参照する `@textlint-ja/preset-ai-writing` 等が未インストールだと textlint v15 は全ルールを黙って drop し、stdout に `== No rules found, textlint hasn't done anything ==`（非 JSON）を出して **stderr は空・exit 1** になる。従来の検出は「①stdout が valid JSON ②stderr 文字列マッチ（`could not find` 等）」の 2 分岐だったため、この失敗形はどちらにも当たらず素通りし、決定的チェックが落ちたまま silent に LLM フォールバックしていた（preset 1 つの欠落で全決定的チェックが無効化される）
  - 検出を **「stdout が valid JSON でなければ＝ルール解決失敗」に一本化**し、stderr 文字列依存を撤廃（`references/linter-integration.md`「ルール解決失敗の検出」の bash 分岐を `elif grep ... stderr` → `else` に変更、SKILL.md step 2.5 の判定記述も同期）。`--format json` 成功時は指摘ゼロでも `[]` 相当の JSON を返すため、JSON でなければ失敗と決定的に判定できる
  - textlint v15.7.1 で失敗形（stdout `No rules found`・stderr 空・exit 1）を実機再現し、修正後の `else` 分岐が確実に警告を発火することを確認

## [0.6.0] - 2026-06-24

### Added

- tone-guide カテゴリ 5（用語と正確性）に **行為主体を消す無生物主語（false agency）** の検出を追加。「データが示す」「設計が物語る」のように主張・意志を伴う動詞の主語が無生物で、誰の主張か（出典・責任）が消える AI 生成 tell を、能動/受動の態とは別軸（主語の意味カテゴリ）で判定する。慣用化した擬人表現・一人称を省く文書種別（PR description 等）では保全し、固定対訳にはしない（外部スキル stop-ai-slop-jp の False agency 観点を既存設計言語に翻訳して取り込み）
- tone-guide カテゴリ 2（曖昧さの除去）に **反証不能な締め** の検出を追加。「重要だ」「本質的だ」で文・段落を閉じ後続に具体・固有名・数値が続かない＝反証できない主張を、曖昧「語」から曖昧「主張」へ一段上げて拾う。原文に無い立場は注入せず「主張がぼやけている」と指摘 or 削る案に留める over-correction ガード付き
- textlint `@textlint-ja/preset-ai-writing` を同梱 config（`references/textlintrc.json`）で有効化。装飾絵文字・リスト項目の機械的な太字+区切り・過剰強調・hype 表現を決定的に拾い、tone-guide カテゴリ 4 が出典に挙げていたが config 未設定だった不整合を解消。`_requirements` の導入コマンドと `linter-integration.md` の ruleId 対応表・導入手順を同期
- **ルール解決失敗の検出**を追加（`references/linter-integration.md`「ルール解決失敗の検出」, SKILL.md Step 2.5）。textlint 本体は導入済みでも config が参照するルールパッケージ（preset-ai-writing 等）が未解決だと textlint は JSON を返さず落ちるため、stdout が valid JSON でなく stderr にルール解決エラーが出たケースを検出し、欠落パッケージの導入コマンドを一度警告して LLM フォールバックする（embed / `WRITING_POLISH_SKIP_LINTER_PROMPT` / セッション内既出は silent）

### Changed

- tone-guide カテゴリ 4（AIっぽさ）に **情感記号の濫用**（全角ダッシュ「──」多用・心情語の「」囲み・中黒 3 項並列）を LLM 観点として追加。preset-ai-writing で決定的に拾える分は委譲境界へ明記し、preset が拾えない `──`/中黒の density 判断は LLM が担う棲み分けを明文化

## [0.5.0] - 2026-06-22

### Added

- 提示・採否 UX の正本 `references/presentation-guide.md` を新設（tone-guide が「何を直すか」、presentation-guide が「どう見せて採否させるか」の SSOT として責務分離）。人間が採否しやすい提示を規定: 冒頭サマリ行（件数・カテゴリ内訳・字数/最長文インパクト）、確信度ラベル `[確実]`/`[任意]` の 2 群分離、意味が動きうる修正の `[要確認]` フラグ、理由を内部語彙でなく読み手目線の効能で書く規約、「あえて直さなかった箇所」の保全明示、リスク昇順の採否選択肢、冪等到達の可視化、連続変更のインライン囲み `〔原文 → 修正〕`。設計原則「提示は軽く、情報は厚く」で行頭マーカーを 2 軸（確信度＋要確認）に制限し、出自(textlint)・測定値・想定読者・認知効果は理由文に溶かしてマーカー乱立を防ぐ

### Changed

- tone-guide: 文書種別表に「想定読者」列を追加（理由文の主語に使う根拠）、「適用の優先順位」に確信度（確実/任意）の判定軸を SSOT 化、カテゴリ 2 に誤読シナリオの言語化、カテゴリ 5/7 に認知効果ラベル運用（concreteness effect 等）、アンチパターン 2 の保全を「提示でも明示」に拡張
- SKILL.md のステップ 3（差分提示）・ステップ 4（採否フロー）・embed 返却・effort 連動を presentation-guide 参照に更新。`references/linter-integration.md` に textlint 由来指摘の出自を理由文へ非対称表記で残す節を追加

## [0.4.0] - 2026-06-21

### Changed

- textlint 未導入時に silent skip せず、skip 前に一度ユーザーへ確認するフローを追加（GitHub Issue #72）: `AskUserQuestion` で「導入する／LLM 判定のみで続行」を提示し、決定的レイヤーが落ちたまま推敲が走ったことに気づけるようにした。導入案内に mise/nvm 環境向けの PATH/shim 注意（`mise reshim`、install 直後も `command -v textlint` が false なら shim 未解決を疑う）を併記
- 確認の煩わしさ対策として退路を 3 つ用意: embed モード（`--embed`）は終端 prompt を出さない原則を優先して silent フォールバック、環境変数 `WRITING_POLISH_SKIP_LINTER_PROMPT` で恒久 opt-out、同一セッションで「LLM のみで続行」を選んだら再確認しない。SKILL.md Step 2.5 と `references/linter-integration.md`（「未導入時の確認フロー」節）、plugin.json の `_requirements` 説明を更新

## [0.3.1] - 2026-06-10

### Changed

- tone-guide カテゴリ 7 の発火条件を精緻化（GitHub Issue #70）: 文脈依存の固定対訳例（「非自明な意味論」→…）を撤去し「固定対訳を正本に載せない」方針を明文化。抽象名詞/具体語の操作的定義と 4 段階の判定手順を追加し、density・共起・構造シグナルによる再現可能な判定基準として記述（単語存在ベースの発火を排除）。文脈非依存の決定的変換（軽動詞構文）のみ例示を許容
- カテゴリ 7 の保全基準と束ね判定の境界を明確化: 束ね位置の抽象漢語に**置換テスト**（平易な指示表現に置換しても情報が失われないなら発火）を導入。保全基準は「情報を担っている語」にのみ適用し、置換テストが成立する束ね語は正当な専門用語でも飾り用法として保全しない。緩用・比喩的転用の学術用語は保全対象外、読者の語彙共有は文書種別から推定（eval 校正で「冪等性は保全 / 緩用の意味論は発火」が分離できなかった二値不安定を解消）
- カテゴリ 7 の判定校正 eval ケースを追加（`evals/cases/writing-polish.yaml`）: 発火すべき入力（束ね位置の抽象漢語・density 超過）と発火させてはいけない入力（専門用語の保全・既に具体的な文）を pass^k=3 で回帰検証。トリガーフレーズ回帰ケースも同時追加

## [0.3.0] - 2026-06-09

### Added

- textlint 実行連携（任意・required:false）。`references/linter-integration.md` に連携手順、`references/textlintrc.json` に同梱 config。`command -v textlint` で存在チェックし未導入時は LLM 判定にフォールバック。SKILL/command の allowed-tools に Bash 追加、plugin.json に `_requirements`（textlint, required:false）

### Changed

- tone-guide「委譲境界」を textlint 実行委譲に合わせて更新（未導入時の LLM フォールバックを明記）

## [0.2.0] - 2026-06-09

### Added

- tone-guide カテゴリ 7「平易性 / 過剰抽象（over-abstraction）」: 語彙の抽象度を見る検出軸。具体例が並ぶ文脈の抽象漢語・動作を隠す名詞化（軽動詞構文）・借り物の荘厳さ・density 判定で発火を構造的に絞り、専門用語を残す 3 条件で over-correction を回避（GitHub Issue #70。既存カテゴリ 2 は口語曖昧、4 は「語彙を縛らない」、5 は測定可能性に閉じており抽象漢語がどのレバーにも掛からなかった穴を埋める）
- カテゴリ 4（AI っぽさ）に構文 tell を追加: negative parallelism（「〜ではなく〜だ」の濫用）・三点強迫・総括の宣言
- 「textlint / Vale 委譲境界」セクション: 決定的に拾える観点（表記・文法・確実な冗長構文・しきい値・差別語）は linter、文脈判断（名詞化の良性/悪性・衒学語の言い換え・ヘッジ採否・AI っぽさの density 判断）は LLM が担う棲み分けを明文化

### Changed

- カテゴリ 7 と構文 tell は high/xhigh/max effort 限定で発火（low/medium の速度・安全性を維持し、over-correction リスクの高い観点を浅い effort で暴発させない）

## [0.1.0] - 2026-06-03

### Added

- `writing-polish` スキル: 文章を語句レベルで推敲・添削する。最小差分の diff 提示 → 採否フロー。RFC / Issue / PR 本文 / コミットメッセージ / レビューコメント対応、日英両対応
- `/writing-polish` コマンド: スキルのスラッシュコマンド版。`--embed` / `--tone` / `--aggressive` オプション対応
- `references/tone-guide.md`（校正ルール正本 / SSOT）: textlint（preset-ja-technical-writing / japanese / ai-writing / JTF-style）と Vale の 11 チェックタイプ、Google / Microsoft style guide を統合したカテゴリ分類。文体メタルール（文書種別で敬体/常体を使い分け）、6 カテゴリ、過剰修正アンチパターンを収録
- 中核原則として over-correction（過剰修正）抑制を採用（一次研究 arXiv 2512.12544 HyperEdit / 2502.13358 FineEdit 由来）
- `--embed` による他プラグインからの soft 委譲インターフェース（POLISH_RESULT マーカー付き機械可読返却）

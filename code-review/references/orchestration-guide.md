# オーケストレーション実行ガイド（review / self-review 共通の実行フェーズ詳細）

review / self-review の各 Step から参照される実行詳細の正本。SKILL.md 本文は Step の並びと全 Step に効く前提を持ち、具体的な手順・bash・失敗時の扱いは本ファイル群に置く。review と self-review は Step ごとの本文を `skills/<skill>/references/step-<番号>.md` に分けており（GitHub issue #426 / #447）、その Step の流れは Step ファイルが、review と共有する実行の詳細は本ファイル群が持つ。どの agent を起動するかは各 skill の Step ファイル（シグナルの読み方は triage-guide.md）、プロンプト本文は `${CLAUDE_PLUGIN_ROOT}/references/prompts/` を参照。

## この分割の読み方（必要になった節だけ Read する）

**本ファイルは「毎回必要になる中核」だけを持つ。** 条件付きのフローは別ファイルに切り出してあり、**そのフローが実際に走ると決まってから Read する**（読まなければトークンを払わない）。

| ファイル | 内容 | 読むタイミング |
|---|---|---|
| **orchestration-guide.md**（本ファイル） | `## 0` skill 差分と一括発行 / `## 1` HEAD SHA 注入 / `## 2` 報告閾値 / `## 3.5` ファイル経由渡し / `## 4` AGENTS.md / `## 5` reviewer 起動 | **常時**（実行手順の冒頭で 1 回） |
| `design-notes/orchestration-dynamic-rounds.md` | `## 6` Round 2（起動しない）/ `## 7` meta-reviewer / `## 9` 冷や読み skeptic / `## 10` 反証レイヤー | **実行時には読まない**（旧版の手順。review-retro.sh・publish-review-event.sh が旧版の記録を判定する根拠） |
| `orchestration-measurement.md` | `## 13` publish 先固定 / `## 13.1` `TS_FILE` パス / `## 14` 区間分割計測 / `## 16` payload 契約 / `## 17` トークン計測 / `## 18` 振り返り集計 / `## 19` 重複検出 | **publish 手前**（review 締めフロー 4 / self-review Step 6.4）。`## 17` は publish と独立で任意、`## 19` だけは重複検出（Step 2.4 / 1.4）の背景を引くときに読む |
| `orchestration-optional-flows.md` | `## 2` Issue 必読 / `## 11` Vault 照合 / `## 12` 訂正の伝播前ガード / `## 15` embed mode JSON | 各フローの適用条件を満たしたときだけ |
| `design-notes/` | 設計判断・実測値・失敗の履歴 | **実行時には読まない**（本ファイル群を編集するときに読む） |

節番号は分割前の番号を維持している（外部からの参照を切らないため）。**他ファイルの節を指すときは必ずファイル名を前置する**（`orchestration-measurement.md ## 14` のように）。

## 0. skill 間の差分（本ファイル全体に適用）

| 項目 | review | self-review |
|---|---|---|
| agent の isolation | 仕様整合・コメント整合・規約整合の reviewer を `isolation: "worktree"` で起動（PR ブランチの状態でファイルを読むため）。組み込みを包む agent には使わない（PR のブランチを checkout した worktree で動き、差分は PR 番号から読む） | `isolation: "worktree"` は使用しない（セルフレビューは未コミット変更を含むため） |
| PR 番号・期待 HEAD SHA 注入 | 必須（`## 1`） | 不要（PR を持たない） |
| `{{MAIN_ROOT}}` 注入 | 必須（`## 1.1`） | 不要（worktree を使わないので依存はそのまま読める） |
| 実効報告閾値 `{{SEVERITY_THRESHOLD}}` 注入 | **必須（`## 2`）** | **必須（`## 2`）** |
| diff の取得 | `triage-signals.sh --pr <N>`（内部で `gh pr diff`＝ GitHub 上の正しい差分） | `triage-signals.sh --base <ref>`（内部で `git diff`。base 差分 + staged + unstaged。`--staged` で staged のみ） |
| レビュー中止時 | ExitWorktree してから終了 | そのまま終了 |
| Markdown 推敲 agent | 起動しない | 条件を満たせば一括発行に 1 体相乗り（正本は `md-polish-guide.md`） |

**完了を待つ（両 skill・全 agent 起動に適用）**: 組み込みを包む agent・仕様整合・コメント整合・規約整合の reviewer・推敲の agent（self-review のみ）のすべてで、**その wave で起動した全 agent の結果が届くまで次のフェーズへ進まない**。メイン会話から起動した Agent は background で走り（CC 2.1.302 から terminal・デスクトップアプリ・VS Code のどれでも常に。`run_in_background` を指定しても変わらない）、Agent の tool_result は起動の受付（`Async agent launched successfully.`）しか返さない。結果は体ごとの完了通知で後から届くので、**一部の体の結果だけで写し替え・統合・報告を始めない／届いていない体の結果を推測で埋めない**。待つ間はターンを終えてよい（届いた通知で再開する）。`run_in_background` は書かない（効かないうえ、Agent tool の引数に持たない環境がある）。

**並列発行の明示**: 起動すると決めた agent は、**同一アシスタントメッセージ内に全 Agent call を並べて一括発行する**（今の構成は 1 wave。包む agent の起動し直しだけが別の wave になる）。非同期起動では別メッセージで出しても agent 同士は並行して走る（起動の遅れは 1 往復ぶん）が、main の往復が体数ぶん増え（往復ごとに会話全体を読み直す）、事後計測が同じ層を別 wave と数える。**守られたかは publish 時に事後計測される**（`dispatch.verdict` と `measurement_gaps` の `wave-split` / orchestration-measurement.md `## 16`）。**事後計測なので、実行中には止まらない**（実行中の歯止めは下の発行直前チェックポイント）。→ 根拠と実測: `design-notes/orchestration-rationale.md`

**発行直前チェックポイント（GitHub issue #220）**: 一括発行の**直前には必ず単独のステップがある**（`agent_ctx_file` の書き出し ＝ `## 3.5`。書かない回は `review-timing.sh mark t1` の打点）。**そのステップの応答でこの wave に出す Agent call を列挙し、次の応答で列挙どおりに発行する。** 列挙するのは Step ファイルで起動すると決めた agent の全部（推敲の agent も）であって、**wave 本数の自己申告ではない**（申告は破った自覚を前提にするので系統的に「1」へ潰れる / #135）。**列挙より後に足したくなった agent は、後追いで発行しない** — 列挙をやり直して 1 メッセージで出し直す。→ 実測の違反・判定基準・撤去条件: `design-notes/orchestration-rationale.md`

## 1. PR 番号・期待 HEAD SHA 注入（review のみ / agent 起動時に必須）

review skill が `isolation: "worktree"` で起動する **すべての agent**（仕様整合・コメント整合・規約整合の reviewer）に適用する。

agent prompt の冒頭に「PR 番号: `<PR_NUMBER>` / 対象 head ref: `<headRefName>` / **期待 HEAD SHA: `<headRefOid>`**」を必ず明記し、`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` の `{{PR_NUMBER}}` / `{{HEAD_REF}}` / `{{HEAD_SHA}}` プレースホルダを実数値に置換する。`isolation: "worktree"` の子 worktree は親 branch を継承せず origin/default-branch から派生するため、checkout 指示を欠かすと PR の変更を観測できず偽陽性を量産する（GitHub issue #56）。

```bash
# PR_NUMBER / HEAD_SHA は Step 1 で取得済み（gh pr view の --json で再取得可能）
PR_NUMBER=$(gh pr view --json number -q .number 2>/dev/null || echo "<番号>")
HEAD_SHA=$(gh pr view "$PR_NUMBER" --json headRefOid -q .headRefOid 2>/dev/null)
[ -n "$HEAD_SHA" ] || echo "FATAL: headRefOid を取得できない"
```

- **`HEAD_SHA` が空のまま agent を起動してはならない**。取得できない場合は PR コンテキスト取得失敗（review Step 1）と同格に扱い、ExitWorktree して中止する
- **ブランチ名での checkout は使わない**。子 agent 側は `refs/pull/<N>/head` を fetch して **detach で入る**（親 worktree と競合しない）
- **HEAD 検証は `{{HEAD_SHA}}` との突合で行う**（`{{HEAD_REF}}` はブランチ名なので detach 後の検証には使えず、プロンプト冒頭の文脈情報としてのみ残す）。セットアップ bash の正本は `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`

### 1.1 メインリポジトリのパス注入（`{{MAIN_ROOT}}` / GitHub issue #113）

**同じ agent 群に `{{MAIN_ROOT}}` も必ず注入する。** 子 worktree には `node_modules` などの gitignore 対象の依存が存在しないため、これを欠かすと **ディスク上にある事実を agent が「検証不能」と誤申告**し、そのまま回収されない（→ 実測: `design-notes/orchestration-rationale.md`）。

**値は `triage-signals.sh` の digest から取る。組み立てを SKILL 本文に書かない**（`## 3.5` の一時ファイルパスと同じ理由）。`## host-deps` セクションが出す:

| 行 | 内容 | プロンプトでの扱い |
|---|---|---|
| `main-root <path>` | メイン作業ツリーの絶対パス（`lib/review-paths.sh` の `review_main_root`。linked worktree からも解決できる） | `{{MAIN_ROOT}}` を置換する。**行が無ければ導出失敗**なので `{{MAIN_ROOT}}` を注入せず、依存の読み取り先は渡さない（誤値を注入するより注入しない方が安全側） |
| `dep-dir <path>` | メイン側に実在する依存ディレクトリ（`node_modules` / `vendor` / `.venv` / `venv` / `.yarn`）。**symlink と `main-root` 配下に収まらない実体は除外済み**（CWE-59） | 冒頭に列挙して渡す。0 件なら列挙しない |
| `lockfile-changed <path>` | PR が lockfile を変更している | **出ていれば冒頭に明記する**。メイン側の依存が PR 後の状態と一致しないため、agent は根拠にする際に confidence を下げる |

- **`{{MAIN_ROOT}}` は「依存を読むための逃げ道」であって、レビュー対象を読む場所ではない**。メイン側はユーザーの作業ツリーで PR と無関係な未コミット変更を含みうる。この非対称はプロンプト側（`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`）にも書いてあるが、注入時に潰さないこと
- self-review は `isolation: "worktree"` を使わない（依存はそのまま読める）ため**注入不要**
- **`main-root` 行が出ない場合がある**（メイン作業ツリーを導出できないとき。スクリプトは stderr に WARN を出す）。そのときは `{{MAIN_ROOT}}` を未置換のまま渡さず、**プロンプトからこの節ごと省く**。agent 側は未注入時に本節を適用しない規約になっている（`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`）

→ 空 SHA が「静かな品質劣化」に倒れる仕組みと、ブランチ名 checkout が構造的に必ず失敗する経緯（issue #98 / #69）: `design-notes/orchestration-rationale.md`

## 2. 実効報告閾値の注入（`{{SEVERITY_THRESHOLD}}` / **review・self-review 共通** / GitHub issue #117）

**reviewer には userConfig `review_severity_threshold` の実効値を必ず渡す**（既定は review が `MAJOR`、self-review が `MINOR`）。

**実効値は triage-signals.sh の `## threshold` の `severity_threshold=` を書き写す**（self-review は Step 1、review は Step 2 / GitHub issue #657）。オーケストレーターは下の規則を読んで決め直さない。規則を読んで決めていた頃は、self-review の 419 回のうち 49 回（12%）が review の既定の `MAJOR` で回った。その 49 回では、閾値未満で外れた MINOR が 284 件あった（2026-11-01〜2026-12-10）。計算は `scripts/lib/severity_threshold.py` の `effective_threshold` が持つ。入力は userConfig・呼び出したスキル（`--pr` なら review、`--base` なら self-review）・doc_only の 3 つ。publish は同じ関数で payload の値と比べ、食い違った回は `severity_threshold_source: unknown` にする。`severity_threshold_source=` の行は、報告閾値の行の注記（下の「doc だけの diff」）に使う。`## threshold` が出ない回（python3 が無い）だけ、下の規則で決める。下の 2 段落は `effective_threshold` が計算する規則の説明。

**self-review の既定は `MINOR`**（GitHub issue #297）: userConfig が未設定なら、diff の種類を問わず実効値を `MINOR` にする（設定していればその値。`MAJOR` を明示すれば `MAJOR`）。effort medium・閾値 MINOR の self-review 3 回で、本文に出た MINOR 15 件のうち 14 件が直す価値ありだった（1 回あたり中央値 5 件）。`MAJOR` では medium の self-review の本文がたいてい空のまま終わり、MINOR が件数だけになっていた。review は他人の PR に出す指摘でもあるので `MAJOR` のまま（下の doc だけの diff の規則だけが効く）。出どころは publish が `severity_threshold_source: default` として載せる

**doc だけの diff では実効値を `MINOR` に下げる**（GitHub issue #275。review の規則。self-review は上の既定で既に `MINOR`）: review の Step 2 の `## size` が `doc_only=1` を出し、userConfig が既定の `MAJOR` のときは、実効値を `MINOR` にする（userConfig で `CRITICAL` 等を明示している回は下げない）。文書では節の間のずれ・消し残し・受入条件と本文のずれが MINOR になり、そのまま実装者の誤読になるのに、`MAJOR` では件数だけになって本文が読めない（実測: 仕様書 5 ファイルの self-review で閾値未満 8 件。人の精読で直した 18 件のうち 2 件以上がその中にあった）。閾値未満の本文を 🔁 付録に出す案は採らない — 付録は閾値以上で列挙された指摘だけ、という #248 の契約が崩れる。レポートの報告閾値の行には「MINOR（doc だけの diff のため既定の MAJOR から下げた）」と出し、payload の `severity_threshold` には下げた後の値を入れる（retro はこの値で層別する）。下げたかどうか（出どころ）は**書かない** — publish が `doc_only` と userConfig から `severity_threshold_source` を機械判定して載せる（GitHub issue #277 / orchestration-measurement.md `## 16`）

報告マトリクスと本閾値は**直列に掛かる 2 段のフィルタ**で、reviewer は後段を知らされていなかったため、構造的にほぼ報告されない severity に出力予算を使い続けていた（実測: MINOR 調整前 60 → 報告 9 件 = **85% 破棄**、うち confidence 95+ が 7 件）。

- 閾値未満と判定した指摘は reviewer が本文を書かず **`## below-threshold` に件数だけ**返す。規約の正本は `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「実効報告閾値」
- **オーケストレーターは `pre_adjust_counts` にこの件数を足す**（`orchestration-measurement.md ## 16`）。足さないと「検出しなかった」と「列挙しなかった」が 0 に潰れ、本施策の効果測定と再評価の根拠が同時に失われる
- **足した件数は `below_threshold_counts` にも再掲する**（同 `## 16` / #146）。合算のままでは「本文を書いてから捨てた」と「件数だけ返した」を分離できず、**本施策が出力トークンを実際に節約できているか**が測れない
- **抑制されるのは列挙だけで判定は従来どおり**。閾値未満を理由に severity を繰り上げさせない（較正が壊れ、`pre_adjust_counts` も歪む）
- **self-review の B 系統（`## コメント推敲提案`）は severity を持たないため対象外**。閾値も抑制も効かない（`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md`）

## 3.5. 大きい共有コンテキストはファイル経由で渡す（review / self-review 共通 / GitHub issue #100 A）

**同一の内容を N 体のプロンプトに書き出さない。ファイルに落として agent に Read させる。**

オーケストレーターの出力トークンが `(N-1) × ブロック長` ぶん減り、agent が読むのがバイト同一の原本になるので忠実性も上がる。→ 実測と経緯: `design-notes/orchestration-rationale.md`

対象と扱い:

| 対象 | 渡し方 | 備考 |
|---|---|---|
| **プロンプトテンプレート**（組み込みを包む agent / 仕様整合・コメント整合・規約整合の reviewer / Markdown 推敲） | `${CLAUDE_PLUGIN_ROOT}/references/prompts/` 配下の**パスのみ**注入し、agent 自身に Read させる。**オーケストレーターは Read しない**。**パスは SKILL.md / 本ファイル群に書かれたフルパスを、`${CLAUDE_PLUGIN_ROOT}` の部分だけプラグインの実パスに置き換えて渡す**（`references/` を省いて短く書き直さない。agent の Read は変数を展開しない） | 複製係数が最大（同一の共通指示が全 agent に付く）。共通指示だけで約 7.3k tokens あり、6 体構成では約 44k tokens の出力複製になっていた。どの agent にどのプロンプトを渡すかは、各 skill の Step ファイルが書く。**フルパスの理由**（GitHub issue #282）: 短い形に `${CLAUDE_PLUGIN_ROOT}/` だけを足すと `references/` が落ち、agent は最初の Read に失敗して 2〜4 往復をプロンプト探しに使う（reviewer 665 体中 39 体。往復は 1 体あたりの cache_read を決める唯一のレバー / #190）。短い形は `validate_plugin_quality.py` の prompt-path 検査が止める |
| **diff**（`gh pr diff` / `git diff`） | `triage-signals.sh` が `$DIFF_FILE` に保存し、**パス + 担当ファイル名**を注入。agent は `diff-slice.sh` で担当ぶんを切り出す | メインコンテキストは diff 全文を**一度も読まない**（起動の判定はシグナルダイジェストで行う）。large PR ほど効く |
| PR コンテキストブロック | `fetch-pr-context.sh` の出力を `$PR_CTX_FILE` に保存し、**パスのみ**注入 | メインコンテキストは PR の会話と指摘を照らし合わせるために Read する |
| AGENTS.md / CLAUDE.md（`## 4`） | **元ファイルのパスをそのまま**注入（コピーを作らない） | 既にディスク上にあるので追加コストゼロ。パスは `triage-signals.sh` の `## agents-md` が出す |
| **可変部の共通ブロック**（全 agent 共通の実値集合 / v2.63.0） | `triage-signals.sh` の `## meta` が出す `agent_ctx_file=` のパスに**オーケストレーターが 1 回だけ書き出し**、各プロンプトには**パスと観点固有の差分だけ**を書く | 複製係数 = 体数。中身は下記 |
| **前回の指摘への修正**（`prior_fixes:` / self-review のみ / GitHub issue #298・#313） | **共通ブロックには入れず、その観点の行だけを、担当する reviewer にインラインで注入する** | 前回の指摘の場所と要旨は findings そのものなので、担当でない agent に見せない |

> **判断基準は「複製係数」**（= その内容が何体のプロンプトに現れるか）。係数が 1 に近いものはインラインの方が安い（Write / Read の往復が増えるだけ）。係数が体数ぶん立つものは必ずパス渡しにする。**同一内容を 2 体以上に書くと分かった時点でパス渡しを検討する。**

### 可変部の共通ブロックに入れるもの（v2.63.0 / GitHub issue #124 (c)）

`agent_ctx_file` に**全 agent で同一の実値**を書き、プロンプト側は「まず `<agent_ctx_file>` を Read せよ」の 1 行 + focus 固有の差分だけにする:

- `{{PLUGIN_ROOT}}` の実パス（テンプレート内の `${CLAUDE_PLUGIN_ROOT}` の読み替え指示を含む）
- `$DIFF_FILE` のパスと `diff-slice.sh` の使い方
- **delta の patch のパス**（`delta_file=`。self-review の `--since` の回で `## delta` が `scope_mode=delta` のときだけ / GitHub issue #313）。読み方の規約は `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「delta が主な対象」
- **base ref**（`## meta` の `base=`。reviewer の base 状態の確認が使う）。**`## meta` に `diff_base=` が出ている回（self-review の base 経路）はその値を base ref として書く** — diff の変更前と一致するコミットで、`base=` の ref の先端はブランチを切った後に base が進むと diff とずれる（agent の `git show <base>:<file>` が diff に無い変更を「変更前」として読む / GitHub issue #253）
- `{{SEVERITY_THRESHOLD}}` の実効値（`## threshold` の `severity_threshold=`。`## 2`）
- AGENTS.md / CLAUDE.md のパス一覧（`## 4`）
- **review のみ**: `{{MAIN_ROOT}}` と `dep-dir` 一覧（`## 1.1`）、PR 番号と `{{HEAD_SHA}}`、`$PR_CTX_FILE` のパス
- session-context が有効なときはそのパス
- **過去 PR のレビューコメントのパス**（`past_reviews_file=`。`fetch-past-reviews.sh --save` がパスを出した回だけ / GitHub issue #286）。読み方の規約は `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「過去 PR の指摘」
- **規約の文書のパス**（`rule_docs:`。採った候補を 1 行 1 件。一覧に出ていない候補があれば `rule_docs_omitted: <件数>`、抽出に失敗した回は `rule_docs: 抽出に失敗` / GitHub issue #774）。読むのは規約整合の reviewer とコメント推敲の agent だけ。決め方は `rule-docs-guide.md`
- 全 agent 共通の重点指示（`--focus` / `--exclude` のスコープ等）

**共通ブロックに入れないもの**（agent ごとに違う / 渡してはいけない）: Read させるテンプレートのパス（`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/<name>.md` 等）、担当の観点、担当ファイル、仕様ファイルのパス、**前回の指摘への修正**（`prior_fixes:`。上表のとおり担当の reviewer にだけインライン / #313）、**findings**。

- **書き出すのは一括発行の直前に 1 回**（`## meta` はもっと早く出るが、パスを控えておくだけで書き出しはここ）
- **20 行以内に収まるならインラインでよい**（Write / Read の往復の方が高くつく）。実運用では上記を並べると常に超えるので**ファイル化が既定**
- **書込に失敗したら従来どおりインライン注入にフォールバックする**（レビュー本体をブロックしない。`missing_coverage` には記録しない）
- 掃除は `publish-review-event.sh` が行う（`$DIFF_FILE` / `$PR_CTX_FILE` と同じ扱い）

`$PR_CTX_FILE` のパスは**スクリプトが導出する**（`fetch-pr-context.sh --save` が保存先パスを stdout に返す）。**パスの組み立てを SKILL 本文や doc に複製しないこと** — 正本は `scripts/lib/review-paths.sh` で、作成側と削除側が食い違うと一時ファイルが恒久的に残る。

- **`WT` の導出を別ブロックの変数に頼らないこと**（orchestration-measurement.md `## 13.1` の `TS_FILE` と同じ理由）。シェル変数は Bash 呼び出し間で消えるため、空のまま `printf %s "" | cksum` を通すと**エラーにならず定数 `4294967295` が返り**、パスが「ホスト上の全リポジトリで共有される固定値」に潰れる。この経路は欠測ではなく**誤値**（別リポジトリの PR コンテキストを掴む）に倒れるので、orchestration-measurement.md `## 13.1` の「縮退先は欠測」原則の例外になってしまう。パスを組み立てる bash ブロックには必ず `WT=` の行を含める
- **プロンプトには「このファイルを最初に Read せよ」と明示する**（パスだけ置いても読まない agent が出る）。テンプレートの正本は `${CLAUDE_PLUGIN_ROOT}/references/prompts/pr-context-rules.md`
- **`>` はスクリプトが失敗しても空ファイルを残す**。空・ヘッダ欠落のファイルは「読める」ため reviewer の「読めなかった場合」ガードをすり抜け、「過去指摘なし」と誤判定される。**一時ファイルに書いて成功時のみ `mv` する**こと（下記の bash はこの形にしてある）
- ファイル書込に失敗した場合は**従来どおりインライン注入にフォールバックする**（レビュー本体をブロックしない）。フォールバックしたことは `missing_coverage` には記録しない（観点の欠損ではないため）
- 掃除（review 締めフロー 4）も**同一ブロックで `WT` を再導出**してから消す。作成側と削除側でパスが食い違うと一時ファイルが恒久的に残る

## 4. AGENTS.md 階層動的選択（reviewer 起動前）

変更ファイルパスから対応する `{dir}/AGENTS.md` を探索し、該当層だけを reviewer プロンプトに同梱する。リポジトリ全体の AGENTS.md / CLAUDE.md を毎回フルロードせず、変更があった層のみ拾うことで reviewer 入力 token を典型 30〜50% 削減する。

**探索は `triage-signals.sh` が済ませている**（`## agents-md` セクション）。オーケストレーターは別途 bash を実行せず、ダイジェストのその行をそのまま使う。ロジック（変更ファイルの親ディレクトリから root まで遡って `AGENTS.md` / `CLAUDE.md` / `.claude/CLAUDE.md` を拾い、`sort -u` する。`.claude/rules/` の規約は、frontmatter の `paths:` が変更ファイルに当たるものと `paths:` を持たないものを足す（`scripts/lib/rules_for_paths.py`）。`paths:` を読めない規約も外さずに足し、理由は別の節 `## rules-unreadable` に出す）はスクリプト側が正本。

ヒットした**ファイルのパス一覧**を、各 reviewer のプロンプトに `## 該当層の AGENTS.md / CLAUDE.md` セクション（`.claude/rules/` の規約を含む）として渡し、「最初に Read せよ」と明示する（`## 3.5`。既にディスク上にあるファイルなので本文をプロンプトへ転記しない — reviewer 体数ぶんの複製がそのまま消える）。オーケストレーター自身は読む必要がない。AGENTS.md / CLAUDE.md も、当たる `.claude/rules/` の規約も無いリポジトリでは `## agents-md` が空になるだけで no-op（後方互換）。

## 5. reviewer 起動の共通詳細

### effort 設計意図

包む agent・仕様整合・コメント整合・規約整合の reviewer・推敲の agent の effort は **`high` に固定する**（2026-12-10 決定 / #655）。実行時 `${CLAUDE_EFFORT}` には連動させない。どれも frontmatter を持たない起動なので、**spawn ごとに `high` を渡す**（main と別のモデルで動く sub は session の effort を継がない / CC 2.1.317・GitHub issue #483）。オーケストレーター（skill frontmatter）も `high`。実行時 effort はオーケストレーター本人の思考量にだけ効き、payload の `effort` には記録だけが残る。

**起動するかと体数は、effort でも規模でも変えない。** 条件は各 skill の Step ファイル（review の `skills/review/references/step-3.md`・self-review の `skills/self-review/references/step-2.md`）が持つ。

| agent | 体数 | effort | 起動条件 |
|---|---|---|---|
| 組み込みを包む agent | 1 体（失敗した回だけ 1 回起動し直す） | `high`（組み込みの effort は args の先頭の `high` で渡す） | 毎回（self-review で範囲が空の回を除く） |
| 仕様整合・コメント整合・規約整合の reviewer | 各 1 体 | `high` | Step ファイルの表 |
| コメント推敲（self-review のみ） | 1 体 | `high` | Step ファイルの表 |
| Markdown 推敲（self-review のみ / v2.131.0） | 1 体（一括発行に相乗り） | `high`（推敲の厚みを揺らさない） | `md-polish-guide.md` の 1 節 |

→ `high` に固定した根拠: `design-notes/orchestration-rationale.md`

### diff-first 原則

各エージェントには **diff ファイルのパス（`$DIFF_FILE`）と担当ファイル名**を渡す（本文は渡さない。`## 3.5`）。agent 側は `${CLAUDE_PLUGIN_ROOT}/scripts/diff-slice.sh "$DIFF_FILE" <path>...` で担当ぶんのハンクを切り出して読む。

レビューの真のソースは diff であることは変わらない。エージェントのファイル Read は共通ユーティリティの仕様確認など、diff だけでは判断できない文脈把握に限定する。ただし、変更箇所を含む関数の全体確認は積極的に行うこと。

**仕様整合・コメント整合・規約整合の reviewer には全ファイルを渡す。** 仕様整合は**ファイル間の関係そのものが観点**なので、部分集合では判定が成立しない（GitHub issue #144）。コメント整合は、変えた挙動を述べるコメントがどのファイルにあるかが先に決まらない。規約整合は、どの規約がどのファイルに効くかが規約の文書を読むまで決まらない（#774）。`diff-slice.sh` の `--list` で全ファイル名を渡し、必要なぶんを自分で切り出させる。観点を足すときは、既定で全ファイルにせず、観点に応じて決める（根拠の実測: `design-notes/orchestration-rationale.md`）。

**`class`（core/test/doc/gen）による機械的な絞り込みは採らない**（→ `design-notes/pending-optimizations.md` `## 10`）。

### HEAD 検証の回収（review のみ / GitHub issue #98）

`## 1` の checkout は agent 側で走るため、**「検証したか」をオーケストレーターが観測できなければ、base branch を読んだままの agent の指摘が silent に報告へ混ざる**。そこで reviewer の出力フォーマットに **必須 1 行** を置く（→ 経緯: `design-notes/orchestration-rationale.md`）:

```
HEAD 検証: <実測 SHA> / 期待 <{{HEAD_SHA}}> / 一致|不一致|未実行
```

オーケストレーターは結果回収時（review Step 4）にこの行を読み、以下を行う:

- **`不一致` / `未実行` / 行そのものが無い** → `missing_coverage` に識別子 `head-mismatch:<agent の focus>` を記録し（**実測 SHA はレポート本文へ**）、**その agent の指摘すべてに `[unverified: HEAD 不一致]` を付ける**（scoring-guide の claim grounding と同じ扱い）
- 集計は `review:completed` payload の `head_verified` に載せる（`{ok, mismatch, unknown}`）。「何体が正しい HEAD を見ていたか」を事後に追えるようにするのが目的

**この行の不在自体が信号になる**ことが要点で、agent の善意に依存しない。self-review は PR を持たず checkout もしないため対象外。

### 部分失敗耐性

- **妥当な出力の条件**: `### レビュー結果` の見出し（または `#### 指摘事項` / `#### 総括`）があり、指摘が 1 件以上あれば `[confidence: XX]` と `[severity: ...]` のタグの行がある。どちらかを欠く出力（空応答・system-reminder の断片・tool_use ゼロでの早期終了など）は失敗と同じに扱う。「指摘ゼロ」を明示した出力は妥当。推敲の agent は `### レビュー結果` を出さないので、この条件を当てない（Markdown 推敲の扱いは `md-polish-guide.md` の 3 節）
- **reviewer と推敲の agent**: 失敗しても起動し直さず、成功した agent の結果で続行する。失敗した観点を `missing_coverage` に識別子 `<focus>` として記録する（**エラー要旨はレポート本文へ**）
- **組み込みを包む agent**: 1 回だけ起動し直す。それでも失敗した回の扱いは、review の Step 5 の 5.3 と self-review の Step 4 の 4.3 が持つ

### origin 主張の base 検算（レポート掲載前 / 常時実行 / v2.63.0・GitHub issue #124 (d)）

**「この diff による退行」と主張する指摘は、レポートに載せる前にオーケストレーターが base 側を確認する。**

```bash
# ローカルに同名ブランチが無い / 古い場合があるので origin 側を先に試す
# （triage-signals.sh も `origin/${BASE}...HEAD` → `${BASE}...HEAD` の 2 段を持つ）
git show "origin/<base>:<path>" || git show "<base>:<path>"
```

- **self-review で `## meta` に `diff_base=` が出ている回は、`<base>` にその値を入れる**（`git show "<diff_base>:<path>"` が diff の変更前と一致する。1 段目の `origin/<sha>` は解決できず 2 段目で読む）
- **対象**: 仕様整合・コメント整合・規約整合の指摘のうち、`退行` / `regression` / 「変更前は X だった」/ `origin: this-diff` を load-bearing な根拠にしているもの。**severity と confidence に関わらず**掛ける（掲載前の 1 コマンドで決まる）
- **base に同経路があれば pre-existing** として `scoring-guide.md`「severity 調整ルール」の**「オーケストレーターの base 検算で pre-existing と判定した場合」**に従う（reviewer 申告があるケースの項ではない — あちらは「reviewer が既に下げているので追加調整しない」なので、**申告の無い指摘に当てると何も起きない**）。diff が周辺の前提を変えて潜在問題を顕在化させた場合は pre-existing としない（この区別は従来どおり）
- **どちらのコマンドも解決できない場合は検算不能**として理由欄に `base 検算: 未実行（base ref 未解決）` を残す（silent に飛ばさない）
- **確認できたら理由欄に `base 検算: <結果>（git show <base>:<path>）` と残す**（reviewer 側の申告と二重に降格しないため。判別規約は `scoring-guide.md`）

**なぜオーケストレーター側にも要るか**: reviewer は `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「severity を付ける前に: base 状態の確認」で縛られているが、確認や申告が漏れると、誤った帰属がそのまま報告される。退行の主張は `git show <base>:<file>` の 1 コマンドで決まる事実で、指摘を独立に確かめ直す層も今は無い（旧版の実例: `design-notes/orchestration-rationale.md`）。

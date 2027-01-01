# Feature Development Plugin

コードベース理解・アーキテクチャ設計・runtime smoke test・品質レビューを 8 phase で進める機能開発ワークフロー。専用 agent（code-explorer / code-architect）を内包し、bdd-spec / design-doc / code-review の各プラグインと連携する。

## Overview

`/feature-dev` コマンド、または「機能開発」「新機能を実装」「実装計画を立てて」等の自然言語から起動する
8 phase のワークフロー（command と skill の同名ペア。本体は `skills/feature-dev/SKILL.md` で、phase ごとの手順は `skills/feature-dev/references/phase-<番号>.md`）。いきなりコードを書き始めるのではなく、コードベース理解 → 要件の grill → アーキテクチャ設計 → 実装 → runtime 検証 → 品質レビューの順で進めることで、既存コードに馴染む設計を作る。

各 phase は実行時の effort と feature の特性に応じて動的に構成される。Phase 1.7 のトリアージが explorer / architect の体数と focus を決める（Phase 6 のレビューの構成は code-review の self-review が持つ）。低 effort では phase を圧縮し、高 effort では多角的に検証する。

## Philosophy

機能を作るにはコードを書く以上のことが要る。

- **理解してから動く**: 変更前に既存のパターンを読んで把握する
- **曖昧さを潰す**: 要件の曖昧点を grill（1 問ずつ依存順）で解決する
- **設計してから実装する**: 複数案を比較してから 1 案にコミットする
- **品質を検証する**: 実装後に runtime smoke test・動作確認とレビューゲートを通す

これらを構造化したワークフローに埋め込み、`/feature-dev` で自動的に走らせる。

**適用範囲**: 新機能を設計から作るためのワークフロー。typo・設定変更・原因既知の小さな bugfix・
既存 spec どおりに書くだけのタスクのうち、規模の小さいもの（条件は SKILL.md 冒頭の「適用範囲」節）では 8 phase を回さず、その旨を 1 文断って通常実装に移る。
その場合も書き始める前に変更方針とモデル切り替えの案内を出して 1 回止まる（SKILL.md 冒頭の「適用範囲」節）。
メインモデルが現行世代の Opus（またはそれより上位）で effort が medium の回は、この停止点と Phase 5 の承認で止まらずに進む（変更方針・設計の要約は出す）。

## Command / Skill: `/feature-dev`

8 phase の機能開発ワークフローを起動する。

```bash
/feature-dev Add user authentication with OAuth
```

引数なしでも起動でき、対話的に要件を詰めていく。Issue ID を渡すと Phase 1.5 が該当 Issue
ファイルを読み、そこを要件の出発点にする。

```bash
/feature-dev
/feature-dev TEAM-123
```

スキルとしても起動する（`Skill feature-dev:feature-dev`、または自然言語トリガー）。
起動すると最初に `scripts/session-context.sh` が `.claude/session-context.md` に作業モード（`work_mode: feature-dev`）を書く。issue-workflow の帯がそれを読んで作業モードを出す（session-context が無ければ `issue_id` の無い形で作る。gitignore されていない repo と既定ブランチでは作らない）。
なお同名ペアではルーターに載るのは `commands/feature-dev.md` の description なので、
トリガーフレーズを変えるときは command と SKILL.md を対で直すこと（GitHub issue #206）。

## Phase 構成

| Phase | 名前 | 役割 |
|---|---|---|
| 1 | Discovery | 何を作るかを把握する |
| 1.3 | BDD Spec Creation | bdd-spec 連携。spec.md を architect の入力契約として生成（dormant） |
| 1.5 | Issue Context Detection | issue-workflow からの引き継ぎ context を検出 |
| 1.6 | Vault Recall | knowledge vault（MCP ツール `search_knowledge` か `kvault` CLI）から横断知見を recall し architect に advisory 注入（dormant） |
| 1.7 | Triage | explorer / architect の体数・focus を動的決定 |
| 2 | Codebase Exploration | code-explorer で既存コードとパターンを把握 |
| 3 | Clarifying Questions (Grill) | 曖昧点を 1 問ずつ依存順で解決 |
| 4 | Architecture Design | code-architect で複数案を設計・比較 |
| 4.5 | Design Doc Export | design-doc 連携。採用案 + 代替案比較を永続化（dormant） |
| 5 | Implementation | 採用案に沿って実装（Normal Mode / Fix Mode） |
| 5.3 | 静的オラクルゲート | 型チェック / lint / テストを変更範囲に絞って実行し、機械的欠陥を fail-closed で落とす |
| 5.5 | Runtime Smoke Test と動作確認 | runtime 初期化バグと画面の挙動を実機ブラウザで確かめる（UI に影響する変更なら既定で実行） |
| 6 | Quality Review | code-review:self-review に委譲 + 致命指摘を自動 fix |
| 7 | Summary | 申し送り + 読み合わせ（review-guide）+ 読み合わせの修正の self-review + イベント発行 |

> Phase 1.3 / 1.4 / 1.6 / 4.5 は連携先プラグイン（または外部 CLI）が無ければ完全に skip される dormant な連携（利用者が `spec=<path>` で渡した spec は、bdd-spec が無くても使う）。後方互換を壊さない。

### Phase 1: Discovery

何を作るかを把握する。feature が不明確なら「解決したい問題」「機能の振る舞い」「制約・要件」を聞き、理解をまとめて確認する。

### Phase 1.3: BDD Spec Creation（bdd-spec 連携 / dormant）

`bdd-spec` プラグインが有効な場合のみ、Phase 1 直後に BDD `spec.md`（Feature / Scenario / Examples / 同値分割表）を生成し、Phase 4 architect の **authoritative requirements** として使う。`bdd-spec:create-spec` を非対話 API（`role` / `want` / `why` / `shortPath`）で呼ぶ。未導入・無効時は生成せず、既存の Issue 解釈フローに fallback する。利用者が `spec=<path>` を渡した回は、有効・無効によらず生成せずにそれを使う。

### Phase 1.4: BDD Spec Evaluation（bdd-spec 連携 / dormant）

Phase 1.3 で spec を生成したか、利用者が `spec=<path>` で渡したときに、`bdd-spec:evaluate-spec` に `spec=<path>` + `--embed` で品質ゲートを委譲する（5 観点の静的レビュー）。重大な指摘が出たら、この回に生成した spec は聞かずに直して 1 回だけ再評価する。利用者が渡した spec は書き換えない。残った指摘は Phase 3 で利用者に聞き、その後も spec に残るものは Phase 4 の architect に渡す。spec が無い回は Phase 1.5 へ進む。bdd-spec が無効で評価できない回は、その旨を伝えて進む。

### Phase 1.5: Issue Context Detection（issue-workflow 連携）

`Issue ファイル:` パスや `feature_dev_plan:` frontmatter を検出すると、issue-workflow からの引き継ぎ context を読み込む。Issue context が完備なら Phase 1.7 に「explorer 0 体」を信号して Phase 2 を実質 skip し、context を Phase 4 architect に直接渡す。

### Phase 1.6: Vault Recall（外部の knowledge vault 連携 / dormant）

MCP ツール `search_knowledge`（server `knowledge-vault`）、または外部 app の `kvault` CLI と vault ディレクトリが揃っている場合のみ、過去プロジェクト横断の知見（落とし穴・設計判断・移行ノウハウ）を recall し、Phase 4 architect に **advisory（参考情報）** として注入する。関連の判定は vault 側が行い、関連ありの結果だけを使う。注入知見は authoritative ではなく、現コードベースのパターンと矛盾する場合は現コードベースを優先する。どの経路も無ければ skip する。

### Phase 1.7: Triage（動的エージェント構成決定）

feature の特性（種別・スコープ・リスク因子）× 実行時の effort を分析し、後続 phase で起動する explorer / architect の体数・focus を決める。Phase 6 のレビューの構成はここでは決めず、self-review に任せる。メインコンテキストで実行し（Agent tool は使わない）、構成テーブルを出力する。後続 phase はこのテーブルを直接参照する。

最小保証: architect ≥ 1、explorer は 0 可（Issue context 完備時）。

### Phase 1.8: プロジェクト宣言の必読 doc

`AGENTS.md` / `CLAUDE.md` に「タスク種別 → 必読 doc」の宣言があれば、今回のタスクに当てはまる doc を**全件**読み、Phase 3 grill と Phase 4 architect に渡す。一部だけを選んで渡さない。explorer 0 体で Phase 2 が skip されても、この phase は走る。

### Phase 2: Codebase Exploration

Phase 1.7 が指定した N 体の `code-explorer` agent を並列起動する。各 agent は割り当てられた focus（similar-features / architecture-mapping / shared-modules / history-context / dependency-trace / layer-mapping）と対象スコープを受け取り、読むべき主要ファイル 5-10 件を返す。agent 完了後、特定されたファイルを読んで理解を深め、focus ごとの重要なファイル（パスと要点）と `missing_coverage` を作業ファイル（作業ツリーの中。パスは `scripts/exploration-file.sh` が決める）に書く。Phase 4 の architect がそれを読み、全 architect が返した後にオーケストレーターが消す（足切りで Phase 4 を通らない回は Phase 5 で書き始める前に消す）。

個別 explorer が失敗しても残りの結果で続行し、失敗分は `missing_coverage` として Phase 7 で報告する。Phase 1.7 が 0 explorer と判定した場合はこの phase を skip する。

### Phase 3: Clarifying Questions（Grill）

曖昧点を **フラットな質問リストではなく grill** で潰す。`references/grill-protocol.md` が正本。

1. 候補となる曖昧点を列挙
2. 事実（Phase 2 explorer 結果 / Grep）と、明示的な決定記録（BDD spec / Issue の決定 / ADR）が答えている決定は自己解決し、質問から落とす
3. 残りを design tree の依存順にソート（上流の決定を先に）
4. `AskUserQuestion` で 1 問ずつ確認。各問いに推奨案を先頭に `(Recommended)` 付きで提示
5. 確定した前提 + ユーザー決定 + 引き継いだ決定の前提確認結果を design contract として集約

候補には常に前提確認（設計システムとの対応 / 引き継いだ決定の前提が今も成り立つか / 必読 doc との衝突 / ユーザーの説明とコードの食い違い / 既存 ADR との矛盾 / 用語の別名）を含める。前提の崩れや衝突は自己解決せずユーザーに聞く。自分で解決してよいのは事実と、明示的な決定記録が直接答えている決定だけで、コードの前例は推奨の根拠にとどめる。Phase 1.4 で spec に残った重大な指摘も候補に入れ、自己解決せずに聞く。

残り 1-2 問で方向が明らかな場合は 1 回の質問にまとめる（過剰質問の抑制）。

### Phase 4: Architecture Design

Phase 1.7 が指定した N 体の `code-architect` agent を並列起動する。各 agent は focus（minimal-changes / clean-architecture / pragmatic-balance / migration-strategy / delta-proposal）を受け取る。Phase 1.3 の `BDD_SPEC_PATH` があれば各 architect に注入し、spec を真実として読ませる。Phase 3 の後も spec に残った重大な指摘は、推測で埋めさせないように別のブロックで渡す。Phase 2 がこの run で探索結果を書いた回はそのパスを `Exploration results:` として渡す（explorer 0 体の回は渡さない）。architect には最初にこれを読ませ、載っていない範囲だけを追加で探させる。Phase 1.8 の `REQUIRED_DOCS` があれば全件を渡し、設計前に読ませる。Phase 1.6 の `VAULT_KNOWLEDGE` があれば advisory として注入する。外部ライブラリの利用が含まれる回は、起動の前にメインコンテキストが context7 で最新の仕様をまとめて引き、要点を渡す（architect は自分では引けない。context7 が無ければ飛ばす）。

全案をレビューして推奨案を形成し、各案のトレードオフ比較 + 推奨理由をユーザーに提示し、どの案で進めるかを聞く。全 architect 失敗時は `minimal-changes` focus で単体起動して fallback する。

### Phase 4.5: Design Doc Export（design-doc 連携 / dormant）

`design-doc` プラグインが有効な場合のみ、Phase 4 の architect 比較とユーザー採用決定（プロンプト内で揮発する）を `.claude/designs/` に永続化する opt-in ステップ。`design-doc:design-doc` を export 非対話 API（`mode=export`）で呼び、`spec=`（Phase 1.3）/ `issue=`（Phase 1.5）を frontmatter に転記する。後続の同領域開発の参照元・実装後の as-built 記録として再利用できる。未導入・無効時は skip、呼び出し失敗時も warning のみで実装フローを止めない。

### Phase 5: Implementation

2 つのモードを持つ。

- **Normal Mode**: Phase 4 完了から起動。ユーザー承認を待ってから（メインモデルが現行世代の Opus で effort が medium の回は待たない）、採用したアーキテクチャに沿って実装する。既存コードの規約に従う。
- **Fix Mode**: Phase 6 の Generator-Verifier ループ、または Phase 5.3 の赤（静的オラクルのエラー）から起動し、来た所へ戻る。auto-fix 対象（5.3 から来た回はエラーが指す）の file:line だけをピンポイント修正する（スコープ拡大・無関係なリファクタ禁止、Phase 4 の設計を維持）。対象外の指摘は近くにあっても直さず Step 4 に回し、範囲外の変更はループが hunk 単位で数えて Step 4 に出す。

### Phase 5.3: 静的オラクルゲート（fail-closed / 決定的検証）

runtime smoke test（Phase 5.5）と LLM 品質レビュー（Phase 6）の**手前**で、型チェック / lint / テストという決定的オラクルを変更範囲に絞って実行し、機械的に落とせる欠陥をここで潰す。プロジェクトの package.json scripts / tsconfig / Cargo.toml / go.mod / pyproject を検出（不在時は graceful skip、fail-open は summary に明記）。テスト実行は effort 連動（low/medium は型チェックのみ、high 以上で関連テスト）で、exit≠0 なら Phase 5 Fix Mode に差し戻す。ゲート↔Fix の往復は最大 2 回の暴走ガード付き。機械で判定できる欠陥は LLM のレビューより先に外部オラクルで落とす（コスト×精度の原則 8）。

### Phase 5.5: Runtime Smoke Test と動作確認

tsc / lint / build では検知できない runtime 初期化バグ（DB client 初期化、env var 読み込み、middleware 設定ミス、proxy lazy-init 等）と画面の挙動の食い違いを、Quality Review 前に実機ブラウザで確かめる。UI に影響する変更なら既定で動作確認を行う（以前は既定 skip で聞いていたため、画面を触る変更でもほとんど走らなかった / GitHub issue #306）。

- Step 0: TTL ベースの self-lock guard（将来 PostToolUse hook を導入した際の重複起動・無限ループ予防 template）
- Step 1: `git diff` と未追跡の新規ファイル（名前と中身。Phase 5 は `git add` しない）から DB client / env var / middleware / 新規 route のパターンを grep し、smoke test が必須（REQUIRED）か任意（OPTIONAL）かを決定的に判定
- Step 2: 実行するかは聞かずに `dev-workflow:ui-verify` を `verify --caller=feature-dev` で呼ぶ（REQUIRED なら `--require`。UI 影響の判定は ui-verify 側が持ち、ここに複製しない）
- Step 3: 結果は応答の最後の `UI_VERIFY_*` の 5 行で受け取る。受けたらターンを終えず、同じターンで次へ進む（手動確認に当たればそれ、当たらなければ Step 4）。dev-workflow が無効・使えるブラウザが無いときは手動確認に fallback（hard fail しない）。dev server の起動を断られた等でブラウザを選ぶ前に止まった回（`UI_VERIFY_BROWSER=unselected`）は手動確認を頼み直さない
- Step 4: fail なら Phase 6 に進ませず、ユーザー判断（今修正 / 受け入れて続行）を仰ぐ。skip・blocked の理由は Phase 7 の申し送りに残す

「全静的チェックを通過したのに初回 runtime アクセスで死ぬ」事故（Issue #29）を構造的に予防する。

### Phase 6: Quality Review

`code-review:self-review` skill に委譲して品質ゲートを通し、致命指摘を Generator-Verifier ループで自動 fix する。v2.0.0 で feature-dev 内蔵の `code-reviewer` agent を廃止し、品質基準を code-review プラグインに一本化した（DRY 違反の解消 + 2 軸スコアリング × 多観点 × specialist × meta-reviewer 構造への統一）。self-review の中核は GitHub issue #691 で組み込みの `/code-review` に置き換わり、この多観点の構成はもう無い。

- Step 0: code-review プラグインが有効かを確認（`scripts/plugin-enabled.sh`）。未インストール・無効時は **fail-fast**（Phase 5 までの成果物は維持。`_requirements` では `required: false` 宣言だが Phase 6 では事実上必須）
- Step 1: 実装 diff を記録する。レビューの構成は選ばない（組み込みを包む agent が必須で、仕様整合・コメント整合・規約整合・コメント推敲・Markdown 推敲は条件を満たしたときだけ。Markdown 推敲は `--embed` では起動しない。self-review が決める）
- Step 2: `Skill code-review:self-review --embed` を 1 回呼ぶ（`--embed` で self-review 終端の Step 7（指摘の修正と報告）を skip）。`--focus` は付けない — 組み込みには効かず、付けると `--focus` に含めなかった仕様整合・コメント整合・規約整合・コメント推敲が外れる（GitHub issue #283・#691・#701）。BDD spec があれば `--spec=<path>` で照合元として渡す（Issue context / session-context は self-review が自分で読む）。`--focus` はどこでも付けない（再レビューは `--since` / `--prior-findings` で範囲を絞る / GitHub issue #313）。出力は構造化 findings JSON ブロックを優先パース、無ければ markdown フォールバック（dual format）
- Step 3: Generator-Verifier ループ。`BLOCKER`（any confidence）/ `CRITICAL && confidence ≥ 90` を auto-fix 対象とし、effort 別 max_iterations で fix → 再 review を反復。判断は `scripts/gv-loop.py` が持つ: 2 回目以降はループの起点からの差分（delta）の近くの対象だけで続け、delta の外の対象（行番号の無い対象は初回から）は `deferred` に回して回をまたいで残す。再レビューには直前の修正の前の tree（`--since`）と全回の対象（`--prior-findings`）を渡し、self-review が delta を主に見る（GitHub issue #313）。regression 検知（同一 fingerprint）/ budget で終了し、組み込みのレビューが失敗した回（FINDINGS_JSON の `missing_coverage` に `builtin-review`）は対象 0 件でも成功と読まずに `builtin-failed` で止める（GitHub issue #691）。2 回目以降で上限の回は続けるかを聞く（GitHub issue #310）
- Step 4: 初回と各回の再レビューのレポートを合わせて集約し、`[auto-fixed]` / `[persisting]` / `[deferred]` タグと範囲外の変更の場所つきで提示する。persisting / deferred はユーザー判断に任せる。ループに入れなかった指摘（`CRITICAL && confidence < 90`・`MAJOR`・`MINOR`）は、self-review を直接起動した回の Step 7 と同じく聞かずにまとめて直す。直した件数・一部だけ直した件数・見送った件数を、残した所と理由を添えて出す。行番号の無い deferred はファイル・観点ごとにまとめる。前の回に直した対象とファイル・観点が同じもの（直す前から同じ要旨で deferred に出ていた指摘は除く）は `[deferred・regression の候補]` として直した対象と並べる（止めはしない / GitHub issue #708）。付録とコメント推敲提案は直さない。Phase 3 の回答に反する指摘は見送り、渡された spec の書き換えは聞いてから直す。この修正は Phase 6.9 で確かめる（`low` effort では self-review を回し直さない / GitHub issue #658）

### Phase 6.9: レビュー後の変更の確認

Phase 6 の最後のレビュー直後に作業ツリーを記録し（`scripts/review-snapshot.sh save`。未追跡ファイルを含み、ref も index も動かさない）、Phase 7 の前に差を取る。ユーザーの判断で入れた修正・Step 4 の一括修正・別の決定の反映など、レビューを通っていない変更があれば、もう一度 self-review を回すか、静的オラクル（Phase 5.3）だけ回すか、未レビューとして締めるかを、利用者に聞かずに決めて理由を 1 行で伝える（GitHub issue #276 / #824）。差の中身（`review-snapshot.sh diff`）で決める。どれも実行時の挙動を変えない変更（コメント・名前・言い回し・弱めていないテストの変更など。Phase 6.7 のコメント適用を含む）なら静的オラクルだけ、コードの分岐・状態・入出力の契約か、Claude が従う手順書の動きか規約の規則を変えたもの、テストを弱めたものがあれば self-review を回す（GitHub issue #304）。静的オラクルも回さずに締めるのは、利用者がそう指示した回だけ。self-review を回す回は `--since=<記録した tree>` と、`gv-loop.py prior-findings` が書いた前回の対象（Step 4 で直すと決めた指摘・一括修正で直した指摘と、Step 3 が走った回はループの残り。2 回目以降の回し直しでは、それまでの回し直しで直した指摘も足す）を `--prior-findings` で渡し、記録の後の変更（delta）を主に見る。未追跡のファイルの変更は self-review の対象外なので、Phase 7 に未レビューとして残す（GitHub issue #313）。回し直しの回数は G-V ループと同じく effort で上限を決め（`medium` は 1 回）、上限に達したら self-review を回さず静的オラクルだけを回して、残った変更を Phase 7 に未レビューとして残す（GitHub issue #446）。回し直しの self-review が失敗した回は記録し直さず（差を未レビューのまま残す）、回数だけ足す。回し直しで出たコメント推敲提案は Phase 6.7 と同じ手順で適用する。提案が無い回は comment-polish を単独で呼び、回し直しの修正で足したコメントも精査する（comment-polish は未コミットの変更も読む / GitHub issue #670）。提案を適用した回は、回し直しの指摘への修正で足したコメントが提案に入らないので、Phase 7 に未精査として残す（GitHub issue #661）。

### Phase 7: Summary

全 todo を完了にし、review-guide からは分からない申し送り（設計契約の決定と未決・静的オラクルの判定不能・動作確認を通さなかった理由・G-V ループの persisting・未レビューの変更・design doc の `phase: target → current` 更新など。該当するものだけ）を短く出す。そのうえで、code-review が有効なら読み合わせ（`code-review:review-guide --base <base> --walkthrough`）を必ず通す。精読を選び、レビュー観点に答え、直せるものを直す工程がコードの質を上げるので飛ばさない。選べるのはガイドを表示するかだけで、下の「ガイドを表示するかの設定」に従って決める（設定が無ければ聞く）。人間がこの後にやるのは変更を自分で読んでコミット・PR に進めるかの判断なので、変更ファイルの列挙より読み順を渡す（GitHub issue #290）。表示する回は、review-guide が全精読を確かめて直せるものを直してから、読み順の概要と精読の一部の解説を出す（止まるのは判断を聞くときと最後だけ。「1 件ずつ」と頼んだ回は 1 件ごと。難点がなぜ難点になったかとレビュー観点の答えを添える）。表示しない回は `--hide-guide` を付け、開始行の後に全精読を同じ工程のまま 1 ターンで通し、精読ごとの結果と入れた修正の詳細を締めの前置きに出す。どちらも、精読の外で気になるところと `変異テスト:` / `self-review 以降の変更:` / `次の一手:` の 3 行で締める。

読み合わせで入った修正は Phase 6 の self-review も Phase 6.9 の確認も通っていない。review-guide を呼ぶ直前に `review-snapshot.sh save` で作業ツリーを記録し、締めの後に `check` で差を取る。読み合わせの間に変更が入ったとき（記録が取れなかった回は締めの行が `あり`、`不明` なら読み合わせで修正を入れた回）は、`code-review:self-review` を base だけを引数にもう一度回してから次の一手（コミット → PR）に進む。締めの `次の一手:` が `決定的な検証` で始まる回（review-guide が、読み合わせの変更は挙動を変えず解説で確かめ済みと判断した回 / GitHub issue #304）は、self-review の代わりに静的オラクルだけをもう一度回す。`--embed` を付けないので self-review の Step 7（指摘の修正）がそのまま走り、修正確認の再レビューではないので `--focus` / `--rereview` も付けない。2 回目の後に読み合わせは繰り返さない。2 回目の self-review で直した修正は、push の前に中身を見て、もう 1 回だけ見直すかを聞かずに決める（GitHub issue #824）。

次の一手の前に、締めの `変異テスト:` の行を読む（GitHub issue #307）。`提案する` のときは、行にある理由・回し方・所要の目安を示して、回すかを聞かずに background で回す（宣言の `.claude/mutation-test.sh` でも推測した道具のコマンドでも同じ / GitHub issue #444）。回しているあいだは作業ツリーを編集しない。結果を 4 区分（生存 N 件 / 一部未実行 / 未計測 / 判定不能）で、道具が作業ツリーに残したファイルとあわせて報告する（exit 0 は上限・タイムアウトで一部を回さなかった回や未計測の回でも返るので、それだけで「生存 0」とは書かない。途中で止まった回は変異が当たったままの箇所を示し、戻るまで次の一手へ進まない）。生存が 1 件以上の回だけ、テストを足すかを聞いてターンを終え、足した回は足したテストを走らせてから次の一手へ進む。`不要` / `道具なし` は理由を 1 行添えるだけ。

code-review が無効・呼び出しの失敗のときは、従来のサマリ（作ったもの / 主要な決定 / 変更ファイル / 次の一手）を出す。最後に、読み合わせと 2 回目の self-review が終わってから `.claude/events.jsonl` へ `feature:implemented` イベントを fire-and-forget で追記する。

#### ガイドを表示するかの設定

読み合わせのたびに出る「読み順ガイドを表示するか」の質問は、リポジトリの `.claude/review-guide.json` に答えを書くと省ける。

```json
{ "show_guide": false }
```

`false` なら表示せず、`true` なら表示して進む。どちらでも読み合わせの工程は変わらない。設定が無い回と読めない回（JSON の誤り・真偽値でない値など）は聞く。利用者がその会話で指示した回は、設定より指示を優先する。worktree に値が無ければ、メインのチェックアウトのファイルを読む。リポジトリに値が無ければ、マシンの設定 `~/.config/yuuki1036-claude-plugins/defaults.json` の `show_guide` に従う（[リポジトリ直下の README](../README.md#マシンごとの既定値)。GitHub issue #853）。issue-workflow の軽量フローと、dev-workflow の git-commit-helper がコミットの前に提案する読み合わせも、同じファイルを読む（GitHub issue #820）。

## Agents

### `code-explorer`（model: sonnet / effort: medium）

既存のコードベース機能を、実行パスを entry point からデータ保存まで追跡し、抽象層・パターン・依存関係をマッピングして分析する。Phase 2 で並列起動される。出力は entry point の file:line 参照、ステップごとの実行フロー、主要コンポーネントの責務、アーキテクチャの知見、読むべき必須ファイルのリスト。

### `code-architect`（model: opus / effort: high）

既存パターンを分析し、実装 blueprint を設計する。Phase 4 で起動される。Phase 4 と Phase 5 の `delta-proposal` は、起動ごとに、実行時 effort と連動した `effort` を渡す（対応表は `skills/feature-dev/references/phase-4.md` の Effort per spawn）。Issue Context Injection / BDD Spec Injection / Exploration Results Injection / Required Docs Injection / Vault Knowledge Injection / Library Docs Injection / Hook-First Rule Placement の各セクションを持つ。出力は発見したパターン、アーキテクチャ決定と根拠、コンポーネント設計、実装マップ、データフロー、build sequence、critical details、Test Seams（テストを置く公開の境界）、Runtime Smoke Test Targets（Phase 5.5 が叩く URL / route）。

> v2.0.0 で `code-reviewer` agent は削除。Phase 6 のレビューは `code-review:self-review` skill に委譲され、品質基準が一本化された。詳細は code-review プラグインの README 参照。

## Usage Patterns

### フルワークフロー（新機能向け推奨）

```bash
/feature-dev Add rate limiting to API endpoints
```

8 phase に沿って進める。

### Agent の手動起動

- コードの追跡: 「code-explorer で認証の動きを追って」
- 設計: 「code-architect でキャッシュ層を設計して」
- レビュー: `code-review:self-review` skill を直接呼ぶ

## When to Use This Plugin

**使う:**
- 複数ファイルに触れる新機能
- アーキテクチャ判断が必要な機能
- 既存コードとの統合が複雑な機能
- 要件がやや不明確な機能

**使わない:**
- 1 行のバグ修正
- 些細な変更
- 定義が明確で単純なタスク
- 緊急のホットフィックス

## Requirements

- Claude Code
- Git リポジトリ（品質レビュー・diff 検出に必要）
- 既存コードベースのあるプロジェクト（探索 phase が既存コードからの学習を前提とする）

連携プラグイン（いずれも optional。`_requirements` 参照）:

- `code-review`（Phase 6 委譲先。未導入・無効時は Phase 6 が fail-fast）
- `bdd-spec`（Phase 1.3 入力契約。未導入・無効時は spec の生成と評価を skip し、`spec=<path>` で渡した spec は評価せずに使う）
- `design-doc`（Phase 4.5 export 先。未導入・無効時は skip）

連携 MCP サーバー（optional）:

- `context7`（Phase 4 で外部ライブラリの最新仕様を引く。無ければ飛ばす）

## Author

yuki (yuuki1036-claude-plugins)

## Origin

claude-plugins-official/feature-dev からフォークした内製版。元著者・元バージョンの情報は `CHANGELOG.md` を参照。

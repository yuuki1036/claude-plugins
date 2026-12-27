# コスト×精度パイプライン設計指針（多段 agent スキル/コマンド）

コスト（トークン・レイテンシ）と精度（偽陽性・偽陰性）を両立する多段 agent パイプラインを設計するときの共通指針。code-review / feature-dev / issue-workflow:discover / failure-journal が独立に体現しているパターンを一般化したもの（元ネタ: Zenn「LLMエージェントのコスト×精度両立戦略：Clearwing に学ぶ設計原則」）。

新しい深掘り系スキル・コマンド・agent team を設計するときは、以下 10 原則のうち **どれを採用し・どれをあえて捨てたか** を SKILL.md に一言残す。全部入れる必要はない（対象規模に合わせる）。核心は「**弱いモデルの失敗モードをワークフローで囲い込む**」＝賢いモデル購買より先に「どこで絞り・どこで検証し・どこで止めるか」を設計すること。

| # | 原則 | 一言 | 正本 / 参考実装 |
|---|------|------|----------------|
| 1 | ファネル | 安価な絞り込み（diff/scope/grep/AST/トリアージ）を先頭に置き、高コスト検証は通過分にだけ適用 | #712 より前の code-review の review 系（根拠は `code-review/references/design-notes/triage-rationale.md`） |
| 2 | 2 軸スコア化 | 結論には confidence(0-100) と severity を独立フィールドで付与し、報告閾値をマトリクスで決める | `code-review/references/scoring-guide.md` |
| 3 | 段階予算 | `${CLAUDE_EFFORT}` → (agent 数 / 反復回数 / 起票数) をマッピング。low は速度優先・high 以上で多重化。effort ではなく入力の性質（規模帯・surface・指摘の重さ）で段を足す設計も可（#712 より前の code-review の review 系 / 2026-12-10 決定・#655。根拠は `code-review/references/design-notes/triage-rationale.md`） | `feature-dev/references/triage-guide.md` |
| 4 | モデルルーティング | 探索=弱モデル / 判断・検証・独立検証=強モデル / 統合・メタレビュー=別系統モデル（下表） | 本節の下表 |
| 5 | 暴走ガード | 予算上限・最大反復・同一 fingerprint 再試行抑制の三点セットを PoC 段階から装備。**起動した agent に再委譲させない**（Skill / Agent tool を持たせないか、プロンプトで呼ばないと明示する。入れ子の起動は体数上限を素通りする。実測: この repo の agent 8 本はどれも Agent tool を持たず、入れ子の起動は 0） | `issue-workflow/skills/discover` |
| 6 | 証拠ラダー | 単発の指摘は蓄積し、閾値超で下流の高コスト処理や規約/hook に昇格させる | `failure-journal` |
| 7 | 敵対的独立検証 | 高リスク結論は別モデル・別コンテキストで反証。**発見者の推論を検証者に見せない**（迎合防止） | `code-review` 反証レイヤー（GitHub issue #691・#712 で self-review と review の中核を組み込みの `/code-review` に替え、今は起動しない） |
| 8 | 外部オラクル + fail-closed | 型/テスト/コンパイル/実行の**機械判定**で客観検証し、LLM に投げる前に落とす。曖昧・エラー時は保守側（不可/保留）に倒す | `code-review/references/machine-layer.md` |
| 9 | 構造化受け渡し | agent 間は最小 JSON（識別子・file:line）のみ渡してコンテキスト膨張を防ぐ | Event Bus / Shared State 規約 |
| 10 | 確信度フィールド化 | 不確実な主張は「未検証」タグで明示し、フィルタで自動除外。断定で高 severity を作らない | `code-review/references/scoring-guide.md` |

## モデルルーティング規約（原則 4）

agent / サブタスクのロールに応じて既定モデルを出し分ける。「**後から変えにくい判断を伴う結論には強モデル、絞り込み探索には弱モデル**」が原則。自動プローブはせず人手のルーティング表でハードコードする。

| ロール | 既定モデル | 理由 |
|--------|-----------|------|
| 探索・収集・機械的サマリ（read-only fan-out。code-context / explorer 等） | `sonnet` | 事実収集は弱モデルで足り、体数を稼げる |
| 判断・検証・レビュー（load-bearing な結論。reviewer 等） | `opus`（effort は既定 `high`。code-review の reviewer は固定 `high` で実行時 effort に連動させない（2026-12-10 決定 / #655）。実行時 effort に連動させる層は、呼び出し側が spawn ごとに `effort` を渡して作る — 下の effort の項） | 誤判定コストが高い段は精度優先。Opus 5 はレビュー・判断系が `high` で精度を保つため、常時レイヤーの effort 引き上げは escalation 時のみに縮小（旧規約「opus + effort 引き上げ」は Opus 4.x 世代の前提） |
| 敵対的独立検証（発見者と別コンテキストで反証。discover-verifier / design-review 反証。code-review の反証は #712 で外した） | `opus` | 検証は精度が命なので強モデル。独立性は「発見者の推論を渡さない」+ 別コンテキストで担保する（モデルを弱める必要はない） |
| 統合・メタレビュー・設計 blueprint（meta-reviewer / architect 等） | `opus` | load-bearing な統合・設計判断は強モデルで質を担保する |

- **`fable` は使用しない**（プロジェクト方針）。従来 fable が担っていた「別系統モデルで相関を切る」decorrelation は行わず、統合・メタレビュー・設計 blueprint も `opus` に寄せる。独立性が要る局面（meta-reviewer / 敵対的独立検証）は**別コンテキスト起動 + 発見者の推論を渡さない**ことで担保し、モデル多様性には依存しない。
- agent frontmatter か skill 本文で **明示指定**する（親からの継承任せにしない。指定漏れは `validate_plugin_quality.py` の warning で拾えるようにするのが望ましい）。
- **effort も明示する。main と別のモデルで動く sub は session の effort を継がない**（Claude Code 2.1.317 から。そのモデルに保存された effort か既定値で動く）。ロールでモデルを分けるこの規約の下では、ほとんどの agent がどこかのセッションで「別のモデル」になる（main が Opus なら `sonnet` の収集役が、main を Sonnet にした日は `opus` の判断役が）。公式 docs（sub-agents の「Choose an effort level」）の優先順位は次のとおりで、上から最初に当てはまるものが効く:
  1. 環境変数 `CLAUDE_CODE_EFFORT_LEVEL`（spawn の指定も frontmatter も上書きする）
  2. spawn ごとの `effort`（Agent tool の引数。CC 2.1.292+）
  3. agent frontmatter の `effort`（session の effort より優先する）
  4. 生成元の subagent の `effort`、または skill の `effort` のようにそのターンだけ立てた effort（プラグインの skill を同名か別名の command から呼んだ回は、SKILL.md ではなく command の frontmatter の `effort` が使われる。実測: `docs/session-reports/2026-12-25-frontmatter-effort-measurement.md`）
  5. 環境変数 `CLAUDE_CODE_SUBAGENT_EFFORT`（CC 2.1.316+）
  6. main と同じモデルなら session の effort。別のモデルなら session の effort は効かない

  したがって **agent の frontmatter には必ず effort を書く**。実行時の `${CLAUDE_EFFORT}` に連動させたい agent（判断・設計の層）は、それに加えて**呼び出し側が spawn ごとに `effort` を渡す**（frontmatter を書いた時点で session の effort には連動しなくなるので、連動は spawn ごとの指定でしか作れない）。渡す値は Bash の `printenv CLAUDE_EFFORT` で取る（Read で読む SKILL.md の `${CLAUDE_EFFORT}` は展開されない / #631）。spawn ごとに渡す形の手本は feature-dev の architect（`phase-4.md`。値の元は展開されない変数のままなので、値の取り方はまねない）。frontmatter を持たない agent を skill 本文で `model` を指定して起動するときは、書く場所が spawn しかないので、spawn ごとに `effort` も渡す。`agent-effort` は `agents/*.md` しか見ないので、この書き漏れは拾わない。`CLAUDE_CODE_SUBAGENT_EFFORT` は利用者の環境の設定なので、プラグインの既定では当てにしない。`model` を書いて `effort` を書かない agent は `validate_plugin_quality.py` の `agent-effort` が warning で拾う（`model: inherit` は main と同じモデルなので対象外。`effort: ''` / `null` / `~` / コメントだけの値も書いていない扱い。`model` の側も同じ値は model を書いていない扱いで対象外。GitHub issue #483 / #510 / #516）。
  - **組み込みの agent を名前で起動するときも同じ**。公式 docs（sub-agents の「Built-in subagents」）では、Explore・Plan・general-purpose は親のモデルで動くので、`model` を付けずに起動すれば session の effort が効く（Explore だけは親が Fable のとき接続経路によって `opus` の alias のモデルに変わるが、この repo は `fable` を使わない）。claude-code-guide は Haiku、statusline-setup は Sonnet で固定されている。組み込みの agent でも `model` を付けて main と別のモデルで起動する箇所（例: issue-workflow の discover の Explore）は、spawn に `effort` も書く。組み込みの agent の effort の既定値は docs に記載が無い（2026-11-21 時点）。
- 1 呼び出し内は単一モデル。ステージ間での切り替えは可。
- **エイリアスは「最新世代」ではなく「親（＝実行時に選択したメインモデル）の世代」に解決される**。`opus` を指定した sub は、メインが Opus 4.8 なら Opus 4.8 で起動する。tier ladder は `haiku` → `sonnet` → `opus` で、**親世代にその tier が存在しなければ最新へ落ちる**（親 4.8 で `sonnet` 指定 → Sonnet 5）。根拠は 2026-08-24 の 2 セッション実測（GitHub issue #170）と、Claude Code v2.1.241 のモデル解決関数（family step-down。テレメトリのイベント名が `family_alias_stepped_down` / `parent_inherit`）。
- **この踏み下げは望ましい挙動として扱う。** 実行時にコスト都合でメインモデルを下げれば判断層もそれに従う＝**セッション単位でパイプライン全体の重さを選べる**制御点になる。したがって agent / skill の**モデル指定**（frontmatter の `model:`・起動時指定・例示）に具体世代 ID をピン留めしない規約は維持する。理由は「世代が上がったとき追随不要」だけでなく、**ピン留めすると実行時の選択を無視してしまう**から。ただし**世代の同定自体が目的の値**は対象外で具体 ID を使う（cc-catch-up の `lastCatchUpModel` は世代差分でトリガーが発火するため、evals の `--models` は世代を固定して比較するため。エイリアス化するとどちらも機能しない）。
- **踏み下げには recall 側の代償がある（実測 / GitHub issue #191）。** 「制御点」という
  評価は維持するが、**選んだときに何がどれだけ落ちるか**を併記しないと片面的になる。
  8 リポジトリ 104 件の合算で、世代を踏み下げた前後にこう動いた:

  | | n | 報告 0 件 | `pre_adjust` MAJOR 合計 |
  |---|---:|---:|---:|
  | 踏み下げ前 | 62 | 26（42%） | 355 |
  | 以降 | 11 | **10（91%）** | **4** |

  Fisher 正確検定 両側 p = 0.003。`size_tier` を揃えても落差は残り、medium では体数が
  8 対 7 とほぼ同じまま `pre_adjust` MAJOR の中央値が 7 から 0 に落ちている
  （**体数キャップが効いたのではなく 1 体あたりの検出が落ちている**）。
  **留保**: 世代の切替は時系列と完全に一致するので、同時に起きた他の変化
  （レビュー対象の性質・運用）は排除できていない。分離できているのは較正版だけ。
  観測を続ける口は `review-retro.sh` の検出・報告側の世代層別（同 issue の期待動作 1）。
  **コスト側だけ層別して recall 側を累計すると、「安くなった」だけが見えて
  「効かなくなった」が見えない非対称になる。**

- **sub 側だけ世代を固定したいときの制御点**: 環境変数 `CLAUDE_CODE_SUBAGENT_MODEL`（フルモデル ID を受理）と `CLAUDE_CODE_SUBAGENT_MODEL_FORCE`（CC 2.1.257+）。優先順位は Agent tool の `model:` → agent 定義の `model:` → `CLAUDE_CODE_SUBAGENT_MODEL` → 親継承 で、**env だけなら model を明示していない sub の既定を決めるだけ**（CC 2.1.251 で上書きから既定値に変わった）。この repo の agent 定義と skill 本文の起動は原則 model を明示しているので、効く先は明示していない sub に限られる（例: harness-keeper の cc-catch-up が判断・要約層で起動する Agent / `harness-keeper/skills/cc-catch-up/SKILL.md`。failure-journal の retro の並列分類は GitHub issue #495 から `opus` を明示している）。`CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1` を立てると定義と起動時の `model:` を無視して**全 sub に一律**にかかり、ロール別ルーティング（原則 4 そのもの）を潰すので、**`_FORCE` は既定では使わない**。コストを下げたいだけならセッション全体のモデルを下げる方が素直（探索層が `sonnet` のまま残る）。code-review の reviewer だけを替えて見逃しと費用を比べるときは、env ではなく self-review / review の `--reviewer-model sonnet` を使う（review では reviewer の行だけが替わり、skeptic・反証・meta は `opus` のまま / GitHub issue #674。self-review では中核が組み込みの `/code-review` なので、替わるのは仕様整合の reviewer の行だけ / GitHub issue #691）。出典: CC CHANGELOG 2.1.251 / 2.1.257、公式 sub-agents の「Choose a model」「Run every subagent on one model」。
- **世代を下げても単価は下がらない**: Opus 5 と Opus 4.8 は同一単価（$5 / $25 per 1M）。差が出るのは消費トークン量で、Opus 5 は `thinking` 省略時に adaptive が既定 ON・4.8 は thinking なしで走る。**「安い世代に落とす」効果を単価で見積もらないこと。** 単価は tier を跨ぐときと、同じ tier の中でも版によって動く（2026-12-11 に料金表で確認: Opus 5.5 は $4 / $20、`sonnet` の Sonnet 5.5 と Sonnet 5 は $2 / $10。出典: https://platform.claude.com/docs/en/about-claude/pricing ）。

## Opus 5 世代へのプロンプト最適化（原則 2・3・5・7・10 との接続）

Claude 5 世代（Opus 5 / Sonnet 5）は前世代（Opus 4.8）と挙動の向きが変わった点があり、旧世代向けの足場（scaffolding）が逆効果になる。**新規スキル設計時だけでなく、既存の skills / rules / prompt 本文にも適用する**（既存違反の棚卸しは cc-catch-up Phase P が担う）:

| 挙動変化 | 対応（このリポジトリでの規約） |
|---------|------------------------------|
| **Opus 5 で subagent 委譲が増えた**（4.8 は委譲不足 → Opus 5 は委譲過剰側） | 「積極的に委譲せよ」系の促進文は書かない。fan-out には必ず**体数上限**を明示する（原則 5 の暴走ガード。例: design-doc:design-review の反証 agent は 1 体・1 ラウンドまで、issue-workflow:discover の独立検証 agent は候補 1 件につき 1 体まで） |
| **Opus 5 で自己検証が既定挙動になった** | 同一エージェントへの「ダブルチェックせよ」「最後に検証せよ」系の**汎用的な見直し指示**は書かない（over-verification を招く）。検証が要るなら**別コンテキストの独立エージェント層**として構造化する（原則 7）。**対象外**: 証拠接地・invariant 検算・claim grounding のような「根拠の提示を強制する」具体的手順は自己検証促進ではなく品質契約なので残してよい |
| **severity 自己フィルタで recall が落ちる**（「重要なものだけ報告せよ」を字義通り守る） | 発見段階では「全部報告 + confidence/severity 付与」、フィルタは**下流のスコアリング/マトリクス**で行う（原則 2・10。code-review の reviewer → Step 6 フィルタが手本）。**対象外**: 対象スコープによる除外（既存問題・linter 検出重複・観点外）は自己フィルタではなくスコープ定義なので可。禁止するのは**重要度・確度による発見段階の間引き**のみ |
| **low/medium effort が旧世代の high 級に強い** | 段階予算（原則 3）の下限側を積極活用してよい。探索・機械的段は effort を下げてもモデルを下げても質が保てる。**段の名前が同じでも、思考の量は世代で変わる**（下の Opus 5.6 の項） |

**Opus 5.6 で変わった点**（公式の手引きで 2026-12-22 に確認）: 手引きは、Opus 5.5 のプロンプトをそのまま使い、手引きに載っている挙動が見えた所だけ変えるよう勧めている。上の表の規約は 5.6 でも変えない。

- effort の段は 5.5 と同じ 5 つだが、同じ段でも思考の量は違う。既定はどちらも `medium` で、公式はそこから始めて `low` を含む複数の段を自分のタスクで比べるよう勧めている。前の世代で決めた段は、費用か質が合わないと分かったときに測り直す
- 5.5 より簡潔に書く。法務レビューのような詳しさの要る文書では、まれに簡潔すぎることがある
- 検索や文書のツールを使う調べもので、必要以上に読むことがある
- コーディングの agent では、計画を述べる前にツールを呼び始めることがある
- 他の agent の警告を規則として扱い、作業を終えずに止まることがある。この repo では、備えは起きた例が見つかってから決める（2026-12-22 決定 / GitHub issue #749）
- 委譲の量・自己検証・レビューの精度については、下の 2 ページに記載が無い。組み込みのレビューと recall fixture を回した結果は `docs/session-reports/2026-12-22-opus-5-6-review-measurement.md`

出典: https://platform.claude.com/docs/en/models/opus-5-6/whats-new-opus-5-6 と https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5-6


## 外部オラクル + fail-closed（原則 8）の勘所

「正解を機械判定できる手段」を 1 つ持つかがパイプライン精度の上限を決める。**LLM レビューの手前に安いオラクルを差し込む**のが最も費用対効果が高い。

- コード領域: 型チェック（`tsc --noEmit` 等）・テスト・lint・ビルド・実行結果。**変更範囲・対象ファイルに絞って**実行する（全ビルド/全テストは重い）。
- 検出できない・実行不能なら結果を破棄せず「疑いのまま保留（backlog / 人手送り）」に倒す（fail-closed）。誤 OK 判定コストが高いドメインほど効く。
- 検証プラグイン（code-review 等）が未インストールなら品質ゲートは skip せず **fail-fast**（feature-dev Phase 6 が採用）。
- **汎用スキルは「何が安いオラクルか」をプロジェクトに宣言させる**（code-review self-review Step 1.7 / ADR-20260817170000）。任意のプロジェクトで動くスキルが `package.json` からコマンドを推測すると、誤検出時に任意のコマンドを走らせることになる。宣言ファイル（`.claude/review-oracles.sh`）の**存在自体を opt-in** とし、無ければ no-op。
- **fail-closed は「保守側に倒す」であって「人間の判断を奪う」ではない**。機械層が赤いときに無条件で止めると「lint は赤いが設計レビューを先に受けたい」を潰して recall が落ちる。止めるかどうかは確認に委ね、**`timeout` / `error` を green と区別する**ことに強制力を置く（緑と欠測を混ぜると下流は「何も検出されなかった」と読む）。

## subagent の事実主張は採用前に一次ソースへ当てる（原則 7 の抜け穴）

**反証レイヤーは findings に働くが、オーケストレーターが subagent の「事実主張」を採用する
経路にはゲートが無い。** 指摘の当否は独立検証に掛かるのに、その指摘が前提として持ち出す
**外部仕様・既定値・数値**はそのまま通る。

実測（`failure-journal` の `misread-or-trusted-bad-output` / 直近 30 日で 3 回・閾値超え）:

- subagent が「Stop hook の既定 timeout は 60 秒」と報告し、それを前提に issue 候補を立てた。
  公式 doc の既定は 600 秒で、**指摘自体が成立していなかった**
- 独立検証を通っていないレビュー指摘を裏取りせず適用し、既存の不変条件と矛盾して
  回帰テストに止められた
- 窓を絞らないセッション全体の集計値を、単一の作業単位のコストとして読みかけた

**規範**: subagent が報告した **外部仕様・既定値・バージョン・数値** は、採用（実装・起票・
レポートへの記載）の前に一次ソースで確認する。確認できないものは「未確認」と明示して残す。

**これは「自分でダブルチェックせよ」（Opus 5 節で禁じた足場）ではない。** 禁じているのは
*自分の出力*の再点検で、ここで求めるのは *他者の出力に含まれる事実主張*の典拠確認 —
Opus 5 節が適用除外として明記している「根拠強制の手順」に当たる。両者を混同して
この節を剪定しないこと。

**コストの目安**: 一次ソース確認は 1 コマンド（`gh` / doc の grep / スクリプトの再実行）で
済むことが多い。上の 3 件はいずれもそうだった。

## あえて入れない（このリポジトリでの判断）

- **70/25/5 の予算配分＋繰越**: Claude Code は直列トークン予算でなく並列 agent＋体数上限モデル。effort→体数マッピングで十分。繰越は管理コストに見合わない。
- **finding schema の全面統一**: 共通化はコア 3 点（severity 語彙 / confidence 0-100 / evidence 必須）に留め、報告マトリクスは scoring-guide.md を soft 参照。ドメイン粒度を壊さない。
- **暴走ガード・モデルルーティングの hook 強制**: effort やループ回数は LLM の文脈判断で決まり決定的検証できない。意思決定フロー②（`docs/rule-placement.md`）に従い CLAUDE.md 規約止まりが正解。agent frontmatter に `effort` が書いてあるかだけを見る `agent-effort`（`validate_plugin_quality.py` の warning）はこれと別物で、値が妥当かは見ない。

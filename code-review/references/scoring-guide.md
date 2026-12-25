# 2軸スコアリングガイド（confidence × severity）

## 設計思想

レビュー指摘の品質は **2 つの独立した軸** で判定する:

1. **confidence (確信度)** — *指摘が事実として正しい確率*。0-100。reviewer が証拠（diff・ファイル Read・explorer 結果）でどれだけ裏付けられるか
2. **severity (重大度)** — *指摘が現実に与える影響の大きさ*。BLOCKER / CRITICAL / MAJOR / MINOR の 4 段階。「もしこの指摘が当たっていた場合に何が起きるか」で判定

2 軸化により **「BLOCKER は不確実でも報告」「MINOR はほぼ確実な時だけ報告」** という非対称な報告ルールを表現できる（単一軸で起きるジレンマの整理: `design-notes/scoring-rationale.md`）。

---

## confidence (確信度) の定義

| スコア | 確信度 | 説明 |
|--------|--------|------|
| 0 | なし | 偽陽性、または既存の問題（今回の変更で導入されていない） |
| 25 | 低 | 可能性はあるが偽陽性かもしれない。規約に明記なし |
| 50 | 中 | 実際の問題だが nitpick または稀 |
| 75 | 高 | 検証済みの問題。実際に発生する |
| 100 | 確実 | 確実にバグ。証拠あり。高頻度で発生 |

reviewer が証拠（diff、ファイル Read、explorer 結果、ドキュメント参照）を踏まえて値を決める。**境界値（75-85）や他 reviewer と矛盾する場合は段階的に検討**（`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` を参照）。

---

## severity (重大度) の定義

| レベル | 説明 | 典型例 |
|--------|------|--------|
| **BLOCKER** | 本番投入で**確実に重大事故**になる。データ損失・セキュリティ脆弱性・サービス停止級 | SQL/コマンドインジェクション、シークレットの commit、データ削除、本番 DB の破壊的マイグレーション、認証バイパス |
| **CRITICAL** | 機能不全・重大な誤動作・パフォーマンス崖。ユーザー影響あり | Null 参照で落ちる、無限ループ、race condition、N+1 で API が止まる、CLAUDE.md 明示違反、暗号化の誤用 |
| **MAJOR** | 設計上の問題・将来のバグ温床・保守性悪化。当面は動くが負債化 | エラーハンドリング欠落、型設計の不変条件破れ、API 破壊的変更（軽微）、テスト不足、cross-cutting 影響 |
| **MINOR** | 改善提案・スタイル・微小な可読性・nitpick | 命名統一、コメント不一致、軽微な pattern-consistency、自明な refactor 提案 |

### severity 付与の原則

- **「もし指摘が真なら何が起きるか」で判定する**（confidence と独立）
- **付与の前に base 状態を確認する**（`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「severity を付ける前に: base 状態の確認」/ GitHub issue #114）。PR が触れていない不備は除外、PR 前から同じ・PR が意図した変更は 1 段階下げてから申告する。**影響を先に見積もってから base を見ると過大評価が入る**（実測値の正本: `design-notes/scoring-rationale.md`）
- **降格される典型 4 型**（同ファイルの「降格される典型パターン」/ v2.62.0・GitHub issue #123 A）: base 由来 / 読み違え / 影響の過大見積もり / カテゴリの取り違え。**反証レイヤーの verdict の過半が `severity_inflated`** という実測を受けて、下流で降格するより上流で severity 定義を精密にする方針。オーケストレーター側の調整規則（下記「severity 調整ルール」）は変えていない — reviewer が理由欄に降格の型を書くので、**二重適用ガードは従来どおり理由欄の記載で判別する**
- セキュリティ・データ整合性・本番事故に直結するものは原則 BLOCKER または CRITICAL
- 「動くけど将来困る」系は MAJOR
- 「あれば良い」程度は MINOR
- 観点ごとの目安は `${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/<focus>.md`に記載

### review の種類と種類ごとの severity の目安（GitHub issue #676 / ADR-20261210183042）

確信度の校正（設計書 `.claude/designs/20261210-confidence-calibration.md`）で、報告した指摘の精度を数える区分。何を当たりとするかで 3 つに分ける。

| 種類（値） | 対象 | 当たりの定義 |
|---|---|---|
| 実装（`implementation`） | 機械が実行するもの。コード・テスト・スクリプト・インフラと設定・migration・依存 | 示した条件のとき、実行すると誤る・壊れる（規約違反の指摘は、その違反が実在する） |
| LLM 向けの指示文（`instruction`） | モデルが実行する手順。SKILL.md・commands・agents・prompts・references など | このとおりに動いたモデルが誤った行動をとる（手順の矛盾・参照切れ・分岐が割れる曖昧さ） |
| 文書（`document`） | 人とモデルが判断の拠り所にするもの。仕様書・設計書・ADR・規約（CLAUDE.md・rules・指針）・README | 事実・コード・決定・ほかの規約と食い違う、内部で矛盾する、このとおりにすると誤る。好みや別案は当たりにしない |

ファイルへの割り当ての規則は `triage-guide.md` の `## 2.6`。

**今は記録だけ**。種類は `review:completed` の payload の `review_kinds` に載るだけで、reviewer の severity の付け方・Step 6 の調整・報告マトリクスには使わない。severity の正本は上の定義の表のまま。下の目安を reviewer に渡すのは校正の段 4（設計書の「段階」）。

| severity | 実装 | LLM 向けの指示文 | 文書 |
|---|---|---|---|
| BLOCKER | データ損失・秘密の漏れ・認証の迂回・取り返せない migration・本番や CI 全体の停止 | 破壊的な操作（データの削除・強制 push・公開先への送信）を確認なしに実行させる | このとおりに実装・運用すると BLOCKER 級の事故になる記述 |
| CRITICAL | 機能不全・誤動作。CLAUDE.md の明示違反 | 手順が実行できない（参照切れ・前提の欠落）、または手順の矛盾でモデルが誤った成果物を出す | 決定・コードと食い違い、読み手がそのとおりに作ると誤動作する |
| MAJOR | 設計上の問題・負債。当面は動く | 一部の状況で手順を飛ばす・分岐が割れる。費用や時間を大きく無駄にする | 節の間の矛盾・受入条件と本文のずれ・規約どうしの衝突 |
| MINOR | 命名・軽微な不統一 | 言い回し・重複で、挙動は変わらない | 表記・軽微な抜け |

実装の中の補足: migration のデータ損失と、依存の既知の悪性 package は BLOCKER、何も検証していない（常に通る）テストは CRITICAL を目安にする。

---

## 報告マトリクス（フィルタリングルール）

報告対象は **severity と confidence の組み合わせ** で決まる:

| severity \ confidence | <60 | 60-79 | 80-94 | 95+ |
|---|:---:|:---:|:---:|:---:|
| **BLOCKER** | skip | **報告** | **報告** | **報告** |
| **CRITICAL** | skip | skip | **報告** | **報告** |
| **MAJOR** | skip | skip | skip | **報告** |
| **MINOR** | skip | skip | skip | **報告** |

### 設計意図

- **BLOCKER は confidence 60+ で報告**: 不確実でも「人間に確認してもらう価値がある」という判断。見落とした時の代償が大きすぎるため
- **CRITICAL は confidence 80+ で報告**: 従来の閾値を踏襲。妥当な確信度があれば報告
- **MAJOR は confidence 95+ で報告**: 確信度が低いと「正しい判断」と区別できないノイズになりがち
- **MINOR は confidence 95+ で報告**: ほぼ確実な時のみ。それ以下は nitpick として除外。**実効報告閾値が `MINOR` の回だけは 80+**（下の節）

### 実効報告閾値が MINOR の回（GitHub issue #295）

実効報告閾値（orchestration-guide.md `## 2`。userConfig `review_severity_threshold: MINOR`、self-review の既定、または doc だけの diff で下げた回）が `MINOR` の回は、**MINOR 行を confidence 80+ で通す**（CRITICAL と同じ帯）。BLOCKER / CRITICAL / MAJOR の行は変えない。

- **閾値を MINOR に下げるのは MINOR を本文で読むため**だが、95+ のままでは閾値を下げても本文に届かなかった。reviewer は閾値に合わせて MINOR の本文を書いて返す（`## below-threshold` は 0 件になる）のに、後段のマトリクスで 95 未満が全部 🔁 付録へ落ち、指摘件数「MINOR 0 件」・Step 7 で直すものなし、で終わる（実測: 閾値を MINOR に下げた self-review で confidence 40〜85 の MINOR 9 件がすべて付録へ落ちた）。上の「書かせて捨てる」組み合わせを、閾値を下げた回にだけ作っていた
- **80 で切る理由**: 根拠の無い好みは 40、repo で検証できない外部状態に依拠する指摘（`[unverified]`）は 75 で頭打ちになるので、どちらも 80 では通らない。pattern-consistency の「明確な不統一」（70-85）のうち 80 以上と、file:line で裏付けた MINOR が通る
- **反証レイヤーの対象は広げない**。MINOR は反証のゲート帯（design-notes/triage-dynamic-gates.md `## 9`）に入っていない。誤った MINOR が通っても影響は小さく、Step 7 で直す前に訂正の伝播前ガードが一次ソースを引く
- **閾値が `MAJOR` 以上の回は 95+ のまま**（`MINOR` は閾値で足切りされるので、この行は効かない。review の既定がこれ。self-review の既定は `MINOR` / #297）

### surface-aware 閾値（high-risk surface に限る recall 補正 / ADR-20260703204045）

**high-risk surface**（DB 書込 / 金銭・数量計算 / 認可・認証、または PR 自己申告 D1-High。判定は下の「high-risk surface の判定」）を含む指摘に限り、報告閾値を非対称に緩める:

| severity | 通常 surface | high-risk surface |
|---|:---:|:---:|
| **BLOCKER** | 60+ | 60+（変更なし） |
| **CRITICAL** | 80+ | **70+** |
| **MAJOR** | 95+ | **85+** |
| **MINOR** | 95+（実効閾値 MINOR の回は 80+） | 通常 surface と同じ（変更なし） |

- **目的**: high-risk surface では CRITICAL 見落としのコストが nit 偽陽性のコストを大きく上回るため、その層に限って recall を優先する（見落としコストが偽陽性コストを上回る層の非対称扱い）。低リスク surface の noise は据え置く
- **効かせる箇所は適用順序の手順 7 の一点のみ**（下記「適用順序」参照）。precision の本丸（手順 2〜6 = 反証 verdict 反映 / 加減算 / `[unverified] min75` / `≤40 好みクランプ`）と Phase 5.9 の specialist 反証除外は**不変**。緩和は報告マトリクスのフィルタ段でのみ適用する
- **緩和帯の反証吸収**: high-risk surface で新規報告化する CRITICAL 70-79 / MAJOR 85-94 は、反証レイヤー（Phase 5.9）の対象に含める（この帯の指摘だけでも反証は起動する）（design-notes/triage-dynamic-gates.md `## 9` の high-risk surface 例外ゲート）。緩めた recall を独立反証が吸収する二段構えを保つ（GitHub issue #691・#712 から反証はどちらの skill でも動かないので、今は吸収する層が無い）

#### high-risk surface の判定

次のどれかを含む変更を high-risk surface とみなす（指摘の severity とは無関係に判定する）:

1. **DB 書込**: `INSERT` / `UPDATE` / `DELETE` を含む生 SQL、または ORM の書込 API（`.create(` / `.update(` / `.save(` / `.insert(` / `.upsert(` 等）
2. **金銭・数量計算**: `amount` / `price` / `balance` / `quantity` / `stock` / 通貨・丸め・課金に関わる numeric 演算
3. **認可・認証**: 権限チェック / セッション / トークン / ロール判定に関わる変更
4. **PR 自己申告 D1-High**: PR 本文・ラベルで著者が「高リスク」「D1-High」「要注意」と申告した変更（`${CLAUDE_PLUGIN_ROOT}/references/prompts/pr-context-rules.md` の D1-High 検出で拾う。review のみ）

1〜3 は `scripts/triage-signals.sh` が diff の正規表現で `## surface` に出す。正規表現は ORM 抽象の深い経由（動的メソッド・ラッパー越しの書込）を取り逃しうるので、reviewer がコードを読んで触れると判断したら `[surface:high-risk]` を申告する（`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「high-risk surface フラグ」）。オーケストレーターは **正規表現のヒット・reviewer の申告・PR 自己申告 D1-High のどれか 1 つで** high-risk surface とする。旧版の起動ゲート（冷や読み skeptic）での使い方は design-notes/triage-dynamic-gates.md `## 8.5`

### severity が付与されていない指摘の扱い（後方互換）

reviewer が severity を付与しなかった場合は **CRITICAL とみなして** 従来の confidence ≥ 80 フィルタを適用する（過剰報告は避ける一方、見落としは避ける安全側のデフォルト）。Phase A 完了直後の移行期間中は両方式が混在する可能性がある。

---

## 除外対象（severity / confidence に関わらず報告しない）

- 今回の変更で導入されたものではない既存の問題
- バグに見えるが正常なコード
- linter が検出するもの（ESLint, Prettier 等）
- lint ignore コメント付きのコード
- 些末な nitpick（スペース、改行等。MINOR 以下扱い）
- **PR の行単位 review comment で既に指摘されている内容のうち、diff で修正済みのもの**（review skill のみ。再指摘しない）

---

## confidence スコア加減算ルール

reviewer が付与した confidence を、以下のルールで Step 6 でオーケストレーターが加減算する。**最終値は 0-100 にクランプ**。

### 加算

- CLAUDE.md に明示的に記載あり: **+20**（CLAUDE.md が指す規約の文書の行を引用した `claude-md-compliance` の指摘を含む。`[解釈が分かれる]` の付いた指摘には足さない（下の適用順序の手順 4 で 75 に止める） — 足すと、75 未満の指摘が 75 まで上がり、誤読かもしれない指摘が high-risk surface の閾値を越えうる / GitHub issue #774）
- 複数エージェントが同一指摘を検出: **+15**（反証レイヤーの `confirmed` verdict もこの発火源として扱う。同時成立でも +15 は一度だけ＝二重計上しない）
- git blame で過去に同様の修正あり: **+15**
- **指摘冒頭に `[re-flag: @<既指摘者>]` タグあり**（review skill のみ、PR 行単位 review comment で既指摘 かつ diff で未修正）: **+15**
- セキュリティ関連: **+10**
- 同一観点の冗長ペアが合意（独立した視点からの裏付け）: **+10**（冗長ペアは起動しない（#655）ので現行では発火しない。angle 内挿 1 体には適用しない — triage-guide.md `## 7`）
- explorer の発見と一致する指摘（探索結果で裏付けあり）: **+10**（doc-substance の「主張がコードと食い違う」指摘を grounding explorer / reviewer が code:line で裏取りした場合もこの発火源。doc-substance 専用の新規加点は作らない）
- reviewer-security の CRITICAL/BLOCKER 判定: **+10**
- reviewer-migration のデータ損失判定: **+10**

### 減算

- テストコードでの指摘: **-10**（テストの書き方を決めた規約の行を引用した `claude-md-compliance` の指摘には掛けない）
- コメントアウトされたコード: **-20**
- 自動生成コード: **-30**
- セッションコンテキストの設計判断と一致する指摘: **-30**
- セッションコンテキストの「スコープ外」に該当する指摘: **-50**
- 同一観点の冗長ペアで片方のみ検出（確信度が下がる）: **-5**（同上: 実ペアのみ。angle 内挿 1 体には適用しない）
- reviewer-pattern-consistency のスタイル的指摘: **-15**
- **指摘冒頭に `[intent-conflict]` タグあり**（PR 説明の意図と矛盾、spec-compliance の仕様違反判定は対象外、review skill のみ）: **-20**
- **指摘冒頭に `[resolved: @<同意者>]` タグあり**（PR 会話で LGTM/resolved 等の同意あり、review skill のみ）: **-30**
- **指摘冒頭に `[scope:out]` タグあり**（PR 説明で「このPRではやらない」「別 PR」と明記された範囲、review skill のみ）: **-50**

### 上限クランプ: 好みベース指摘の抑制（principles over personal preference）

各指摘に **CLAUDE.md / style guide / 計測データ / file:line で示せる具体的な不具合** のいずれの根拠も無く、reviewer 個人のスタイル選好に過ぎない場合は **confidence を 40 で上限クランプ**する（報告マトリクス上 MINOR/MAJOR は 95+ でないと出ないため、実質的に自動除外される）。

- 目的: LLM レビュー最大の弱点である「根拠なき好みベースの偽陽性」を機械的に刈り取る（Google eng-practices "The Standard": 技術的事実とデータは意見・個人的好みに優先する）
- 同等に有効な代替実装が複数あり、純粋に好みが割れるだけのケースは著者の選択を尊重し、このクランプを適用する
- 規約違反・実害の証拠を伴う指摘はクランプ対象外（通常のスコアリングを行う）
- **doc-substance の主観抑制もこのクランプで行う（2 軸で扱いを分ける）**:
  - **A 軸（主張の真偽）**: doc の論理 / 有用性 / 内容誤り指摘で根拠（code:line または内部矛盾の doc:line ×2）を示せないものは「表現の好み」とみなしてクランプする
  - **B 軸（文書としての成立性 — 完全性 / doc 種別適合 / 読み手前提 / WHY 根拠 / ナビ）**: **doc:line（欠落・誤配置・孤立の発生箇所）＋ 破られた期待（doc 種別の契約 / その doc が宣言する対象読者・スコープ / 手順が参照する未記載の前提）を示せていればクランプしない**。裏取りの相手がコードではなく doc 種別の期待構造であるため、code:line が無いことだけを理由に「好み」とみなさない（旧版の doc-substance の grounding 規則。この観点の prompt は GitHub issue #712 で削除）。逆に「**語句を最小差分で言い換えれば済む**」だけの指摘（writing-polish の領分）は B 軸を騙っていてもクランプする（self-review では diff の md の散文を Markdown 推敲 agent が別枠で拾う / `md-polish-guide.md`）
  - doc-substance の MAJOR は反証レイヤーの対象外（design-notes/triage-dynamic-gates.md `## 9` のゲートは高 band BLOCKER 60-94 / CRITICAL 80-94 と、high-risk surface の緩和帯に限る）。そのため「最小差分 reword か否か」のクランプが B 軸ノイズの唯一の抑制機構になる

### 上限クランプ: 未検証の外部状態主張（claim grounding / GitHub issue #71）

指摘冒頭に **`[unverified: <対象>]` タグ**が付いている場合（reviewer が「repo / 正本 doc では検証できない外部状態—DB/本番の現状態・外部数値・運用設定・環境依存—に依拠している」と申告したもの。`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「事実主張のツール接地」）は **confidence を 75 で上限クランプ**する。

- 効果: BLOCKER 級の「重大な疑い」だけが報告マトリクスを通過し（BLOCKER は confidence 60+ で報告）、CRITICAL 以下の未検証断定は自動除外される
- 目的: repo から確認できない主張を「事実」として高 confidence で報告させない（未検証断定の構造的抑止）。確証が必要なら reviewer は `## unmet_information` で正本確認を求める
- 好みベースクランプ（min 40）と未検証クランプ（min 75）が両方該当する場合は **より低い方（min 40）を採用**する

### 上限クランプ: 拡張提案（GitHub issue #286）

指摘冒頭に **`[extension: <型名>]` タグ**が付いている場合（reviewer が「diff の欠陥ではなく、diff を足がかりにした拡張の提案」と申告したもの。型は `diff 外の整理` / `仮想入力への防御` / `diff 外経路の統一` / `将来への備え` の 4 つ。`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「拡張提案の型」）は **confidence を 40 で上限クランプ**する。

- 目的: 好みベースのクランプをすり抜ける高 confidence の拡張提案を、本文から外す。この型は「根拠なき好み」ではなく根拠（重複の所在・統一の対象）を示せるので、好みクランプの条件には当たらない
- **消さずに 🔁 付録へ回す**。経路は「報告閾値を割った指摘の記録」の ②（スコアリングの加減算）で、脱落理由には規則名「拡張提案（`<型名>`）」と confidence の遷移を書く。別チケットにする価値があるものは付録から人間が拾う
- reviewer が自分で間引く方式は採らない。発見段階の自己間引きは recall を削る（原則 2）ので、申告させて下流で落とす（`[unverified]` と同じ形）

### 適用順序

1. reviewer が付与した base confidence を取得
2. **反証 verdict の反映**（反証レイヤー = review の Phase 5.9 が動いた場合のみ。self-review の 4.9 は GitHub issue #691、review の 5.9 は #712 で外したので、今はどちらでも動かない。下記「反証レイヤーの verdict 反映」を参照）。**高 severity の `refuted` はここで delta を適用せず注記のみ付与**して以降に進む。verdict が無い指摘は no-op
3. 上記の加算・減算をすべて適用（独立に加算、最後に合算）
4. **未検証クランプ**: `[unverified: ...]` か `[解釈が分かれる]` のタグ付きの指摘は confidence を `min(値, 75)` に制限
5. **好みベース・拡張提案の上限クランプ**: 根拠が個人的好みのみの指摘と、`[extension: ...]` タグ付きの指摘は confidence を `min(値, 40)` に制限（未検証クランプと両方該当するときはこちらが優先）
6. 0-100 にクランプ
7. severity と組み合わせて報告マトリクスでフィルタ。**このとき high-risk surface フラグ付きの指摘には surface-aware 閾値（CRITICAL 70+ / MAJOR 85+）を適用する**（surface 判定は `### surface-aware 閾値` の「high-risk surface の判定」。手順 2〜6 の precision 機構は不変で、緩和はこの手順 7 の一点のみ）。**実効報告閾値が `MINOR` の回は MINOR 行を 80+ で通す**（上の「実効報告閾値が MINOR の回」。こちらも手順 7 だけで効かせる）

---

## severity 調整ルール（軽微）

severity は基本的に reviewer の判定を尊重するが、以下の場合のみ Step 6 で調整する:

- **タグ `[scope:out]` または `[resolved: ...]` が付いた指摘**: severity を 1 段階下げる（BLOCKER → CRITICAL、CRITICAL → MAJOR、MAJOR → MINOR、MINOR → そのまま）
- **退行指摘で invariant が incidental と検算された場合**（`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「退行指摘の invariant 検算」: 隣接経路で同 invariant が未強制と確認）: severity を 1 段階下げる。reviewer が検算済みで既に下げている場合は二重適用しない（指摘理由の「incidental と判断」記載で判別）
- **pre-existing / intended と申告された指摘**（`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「severity を付ける前に: base 状態の確認」/ GitHub issue #114）: **reviewer が既に 1 段階下げているので追加調整しない**。理由欄の「pre-existing（`git blame` で PR 前のコミット由来）」「intended（典拠: …）」記載で判別する。**同じ軸で反証レイヤーが `severity-inflated` を返した場合も二重適用しない**（下記 `severity-inflated` の排他条件に合流させる）
- **オーケストレーターの base 検算で pre-existing と判定した場合**（v2.63.0 / `orchestration-guide.md ## 5`「origin 主張の base 検算」/ GitHub issue #124 (d)）: **reviewer 側の申告が無ければここで 1 段階下げる**（PR がその行を触っていなければ降格ではなく**除外**）。理由欄に `base 検算: <結果>（git show ...）` と残す。**理由欄に既に `pre-existing` / `intended` の申告がある指摘には適用しない**（二重適用の防止。判別は上記の記載で行う）。**この項が要るのは冷や読み skeptic が `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` の base 確認規約を継承しないため** — 直前の項（reviewer 申告あり）だけでは skeptic 由来の誤帰属が降格されない
- **複数 reviewer が同一指摘を BLOCKER と判定**: severity を BLOCKER のまま維持（混乱を防ぐ）
- **doc-substance の裏取り済み内容誤りの CRITICAL 昇格（grounding ガード付き）**: doc の主張とコードが code:line で矛盾し裏取りできた指摘は CRITICAL に昇格する。**ただし昇格は、矛盾の相手が「doc が実際に参照する・実在する・現行の」コード経路である場合に限る**。次のいずれかでは昇格させず MAJOR に留める / 取り下げる:
  - (a) 矛盾の相手が doc の参照しない別経路や stale なパス（grounding 誤読。例: doc は `src/api` を指すのに未参照の `src/legacy` と突き合わせている）
  - (b) この PR が当該参照先コードを doc と整合する形で**同時変更済み**（`git blame` で doc 行と当該コード行が同一 PR の同時変更＝実矛盾なし。見かけの矛盾は (a) の別経路由来）
  - (c) doc が当該挙動を「将来 / 計画中 / 既知の制約」と明示（intended）
  - **コードが doc より古いこと自体は昇格を妨げない**（安定した既存コードに対する doc の誤記は正当な CRITICAL 内容誤り。新しい doc 変更が古い安定コードと矛盾するのは典型的な「doc が間違っている」ケース）。昇格後は「高 severity 非削除」不変条件で反証 refuted でも残るため、入口で (a)-(c) を絞る
- それ以外: reviewer の判定をそのまま使用

severity の頻繁な上書きは reviewer のキャリブレーションを崩すため、原則として最小限の調整に留める。

---

## 反証レイヤーの verdict 反映（review の Phase 5.9）

反証レイヤー（review の Phase 5.9。self-review の Phase 4.9 は #691、review の 5.9 は #712 で外した）が動いた場合、対象指摘には独立反証エージェントの **verdict** が付く。Step 6 オーケストレーターは適用順序の冒頭（手順 2）でこれを **機械適用** する（reviewer 判断は介入させない）。**プロンプトではなくこの手順で「高 severity を消さない」を構造的に保証する**のが本機構の核。

### verdict → 操作の対応

| verdict | severity | 操作 |
|---|---|---|
| `refuted`（file:line 反証根拠あり） | **BLOCKER / CRITICAL** | **delta を適用しない。** 指摘本文の先頭に `⚠️ 反証メモ: <軸>（<根拠 file:line>、要確認）` を付与（= 係争中）。confidence / severity は据え置き → 報告マトリクス境界を跨がない |
| `refuted`（file:line 反証根拠あり） | **MAJOR / MINOR** | confidence **−40**（実質マトリクス外）。ただし **取り下げ理由を必ず付録に記録**（誤却下を人間が覆せる経路を残す。理由には軸名と反証 file:line を含める） |
| `confirmed`（独立にパス再現） | 全 severity | 既存「複数エージェント同一指摘 +15」の **発火源として扱う**。反証 confirm と複数エージェント検出が同時成立しても **+15 は一度だけ**（二重計上の排他） |
| `uncertain`（具体根拠なし） | 全 severity | confidence **−10** + 本文に `（反証: 未確定）` を付記。**単独では何も落とせない**（怠惰な却下で本物を殺さないため） |
| `severity-inflated`（影響過大の根拠あり） | **BLOCKER / CRITICAL** | **降格後に報告マトリクスを割る場合は severity を据え置き**、本文先頭に `⚠️ 反証メモ: severity 過大の疑い（<根拠 file:line>、要確認）` を付与する（= 係争中）。割らない場合のみ 1 段階下げる。判定は降格後の (severity, confidence) を報告マトリクスに当てて行う |
| `severity-inflated`（影響過大の根拠あり） | **MAJOR / MINOR** | **既存「severity 調整ルール（軽微）」の一項目として** severity を 1 段階下げる。**退行 invariant 検算・pre-existing / intended 申告（#114）で既に下げている場合は二重適用しない**（理由欄の記載で判別。同じ軸を 2 回引くと過小評価になる）。**降格の結果 severity が報告マトリクス / `review_severity_threshold` を割って脱落する場合は、`refuted` の MAJOR/MINOR と同じく取り下げ理由を付録（🔁）に記録する**（verdict 種別・軸名・反証 file:line を含める。降格で消える指摘だけ silent に落ちて `refuted` との透明性が食い違うのを防ぐ / GitHub issue #109） |

### 不変条件（機械保証）

- **高 severity（BLOCKER / CRITICAL）の指摘は反証レイヤーで報告から消えない。** `refuted` は confidence/severity を据え置き、`severity-inflated` は報告マトリクスを割る降格を行わない。いずれも本文に反証メモを付すのみで、最終判断は人間に残す（false-negative の構造的防止）
  - **この不変条件は反証レイヤーの effort 引き下げの前提になっている**（orchestration-guide.md `## 5`）。緩める変更をするときは反証 effort を `max` に戻すかを同時に判断する。→ 経緯: `design-notes/scoring-rationale.md`
  - **高 severity は仮に降格で消えても「🔁 報告閾値を割った指摘」には出さない**（**反証由来の脱落に限った話**。あの節の① = `refuted` の −40 と `severity-inflated` の降格 / issue #109）。高 severity は係争注記付きで本文に残すのが唯一の正しい扱い。**② の加減算由来には高 severity の保護が無いので、そちらは severity を問わず記録する**（`## 報告閾値を割った指摘の記録` / issue #128）
- **security specialist 由来（specialist-injection / -secret-handling / -destructive-op / -input-validation / -guardrail-bypass）の指摘は反証対象外**（design-notes/triage-dynamic-gates.md `## 9` のゲートで除外）。万一 verdict が付いても confidence / severity は据え置き、反証メモも付さない（誤反証の代償が非対称に大きい）
- 係争メモは `[...]` タグ語彙を増やさず本文の `⚠️ 反証メモ:` で表す（reviewer 自己申告タグ `[scope:out]` 等はオーケストレーターでなく reviewer が付与する系統。producer を記法で区別する）
- verdict が付いていない指摘（反証レイヤー未起動・対象外・反証失敗）は本ステップを no-op として素通りする（後方互換）。**no-op なのは confidence 計算だけで、「検証済み」を意味しない** — 層が動いた回で対象帯の外だった指摘には指摘単位のマーカーが付く（`design-notes/orchestration-dynamic-rounds.md ## 10` 手順 4 / GitHub issue #196）

> **バッチはパネルではない**: 現行は常に **1 指摘 1 verdict**（反証エージェント 1 体が最大 5 件を担当するバッチ運用）。同じ指摘に複数 verdict が付くことは無いので、**バッチ内の verdict 同士を合算・相殺してはならない**（design-notes/triage-dynamic-gates.md `## 9`）。パネル運用（1 指摘を複数体で反証）は将来拡張で、集計規則は `design-notes/scoring-rationale.md`。

---

## 報告閾値を割った指摘の記録

**🔁 付録の対象範囲（GitHub issue #128）。見出しの先頭の文言を変えないこと** — 本節は SSoT pin の anchor（`報告閾値を割った指摘の記録`）として両 SKILL から参照されている。anchor は見出しの先頭から区切り（`.`・半角空白・全角括弧 `（`）の手前までで当たるので、後ろに全角括弧の補足を足すのはよいが、先頭の文言を変える・半角括弧を空白なしで続けると pin で引けなくなる（全角括弧が区切りになったのは GitHub issue #538）。

**reviewer が列挙した指摘と、review の Step 5 で写した組み込みの指摘が報告マトリクスを通過しなかったら、経路に関わらず 🔁 付録に記録する。** 本リポジトリが各層に置いている「**削ったら痕跡を必ず残す**」の系列（`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「打ち切ったら痕跡を必ず残す（選択式ではない）」／ skeptic の silent skip 防止・issue #85 ／ 反証の予算超過を必ず出す・design-notes/triage-dynamic-gates.md `## 9`）を、スコアリング段にも適用する。

脱落の経路は 4 系統あり（④ は GitHub issue #712 で追加）、**従来は ① しか記録されていなかった**。**番号は本ファイルの「適用順序」に揃える**:

| # | 経路 | 発火する箇所 | 記録 |
|---|---|---|---|
| ① | **反証 verdict** — `refuted` の confidence −40 / `severity-inflated` の降格 | 手順 2 ＋「severity 調整ルール（軽微）」（適用順序に番号を持たない） | issue #109 で規定済み |
| ② | **スコアリングの加減算** — 上記「confidence スコア加減算ルール」の減算、および手順 4（未検証 75）／手順 5（好み・拡張提案 40）の上限クランプ | 手順 3〜5 | **本節で追加** |
| ③ | **最初から閾値未満** — 反証も加減算も受けず、reviewer の付けた (severity, confidence) のままマトリクスを通らない（例: spec-compliance が 70〜80 で出した MAJOR） | 手順 1（reviewer の自己較正） | **本節で追加**。reviewer は severity の閾値でしか列挙を絞らないので、MAJOR の 60〜94 はこの経路で落ちる |
| ④ | **組み込みの nit** — 写し替えた MINOR / 80 が実効閾値（review の既定の `MAJOR`）で落ちた（review のみ）か、Issue の決定で下げた（self-review と review）。もともと MINOR の規約整合・`[読み戻し]` の指摘を、同じ判定で下げたものも含む（GitHub issue #774・#709） | review の Step 6 の手順 6.5 / self-review の Step 4 | GitHub issue #712 で追加。組み込みは件数行を返さないので、閾値未満でも契約 (a) の対象外として付録に載せる |

- **② は反証が効かない回にしか起きないわけではないが、効かない回では脱落の全量になる**。反証レイヤーの対象は **高 band（BLOCKER 60-94 / CRITICAL 80-94）と high-risk surface の緩和帯に限る**（design-notes/triage-dynamic-gates.md `## 9`）。したがって **MAJOR しか出ない回（surface の緩和帯を除く）では ① が一度も発火せず、記録経路が丸ごと存在しなかった**
- **severity は問わない**。①は「高 severity を反証で消さない」不変条件があるので 🔁 に出ないが（本文に係争注記で残す）、②にその保護は無く、`[unverified]` の 75 クランプで CRITICAL が、好みクランプの 40 で任意の severity が落ちうる
- **記録するのは「reviewer が列挙した指摘」と、review の組み込みの指摘（PR の会話のタグの加減算・降格で落ちたものは ② として）、④ の組み込みの nit だけ**。`## below-threshold` に件数だけ返った閾値未満は指摘として存在しないので対象外（`pre_adjust_counts` 側で数える。報告 0 件の回に限り件数だけ通知する → 「閾値未満の件数通知」）
- **件数行の後や独自の節に本文が書かれていても、閾値未満の指摘は対象外**（**契約 (a)** / v2.130.9 / GitHub issue #248）。reviewer 規約（`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`）で本文を書かせない側に倒し、書かれていても below に数えるだけで付録に載せない。「本文を認めて `with_body` で数える」案 (b) は採らなかった — 付録の行が契約外の本文に支えられると、真の空振り率（#210 の回復サイン）がこの混入の増減だけで動く（opus-4-8 で 33% から最大 60%）。付録と報告件数が本文を書いた数を超えた回は publish が `payload:appendix.exceeds-body` / `payload:report_counts.exceeds-body` を立てる（上限の式は `scripts/lib/body_bound.py`）
- **付録の出典は reviewer の `#### 指摘事項` に列挙された指摘と、組み込みが返した指摘だけ**（GitHub issue #248 の続き。組み込みの分は #712）。`#### 総括`・`## related-observations`・`## unmet_information` の記述から付録の行を起こさない。契約 (a) を入れた後も、reviewer が閾値未満の指摘を総括や related-observations に要旨として書き、それがここに載る回が残った（v2.130.9 以降の 13 回中 4 回）。related-observations は担当外の観点に渡す気づきなので、付録にも使わない
- 実測（2026-08-13 / self-review・effort=high）: 「テストコードでの指摘 −10」で MAJOR 2 件（confidence 100→90 / 95→85）が閾値 95 を割った。どちらも内容は正しく実際に修正されたが、**規則どおりに機械適用するとレポートのどこにも出なかった**

記録形式はレポートテンプレート（review は `skills/review/references/step-7.md`、self-review は `skills/self-review/references/step-6.md`。`### 🔁 報告閾値を割った指摘`）に従う。**脱落理由には経路が①〜④のどれか分かる情報を必ず入れる**（①は verdict 名と反証根拠 file:line、②は適用した規則名と confidence の遷移、③は「調整なし」と reviewer の付けた値、④は「実効閾値 <値> 未満（組み込みの nit）」か「スコープ」と Issue の file:line）。③が続く観点は、その観点のプロンプトの較正がマトリクスと噛み合っていない兆候として読む（spec-compliance の較正を直した実例がある）。

### 推奨マーカー（`※ 推奨:`）— 「報告 0 件」と「価値 0」を分ける（GitHub issue #168）

**閾値の外に落ちたが人間には見てほしい指摘には、その項目に `※ 推奨: <理由>` を 1 行足す。**

付録に列挙しただけでは、集計側からは**報告 0 件の回と価値 0 の回が同じ形**に見える。実測（`2026-08-24T02:34:04Z` / PR 398 / 21 体 / 62 分）では severity 4 バケツすべて 0 なのに付録に 18 件が並び、うち 4 件は「この diff 自身のファイルに 1 行で閉じるので見送るのは惜しい」と本文で人間に推されていた。1 件は反証エージェントが実際にコードを削ってテストを走らせ、**テストの穴が実証済み**だった。この回は空振りではないのに、payload 上は空振りと区別がつかない。

- **理由は 1 件ずつ具体で書く**。「重要そう」では書けない粒度にすること自体が件数の歯止めになる（上限は設けない — **数えられるようにしてから実測で決める**。全件が推奨に膨らむなら `recommended / listed` の比率が先に表に出る）
- **推奨の判断軸は「修正コストが小さいか」**。閾値を割った理由（confidence が足りない / severity が低い）は既に脱落理由の欄にあるので、ここで繰り返さない。書くのは**なぜ見送るのが惜しいか**（この diff 内で閉じる / 1 行で直る / 実証済みのテスト穴、など）
- **総括には再掲しない**。同じ事実を 2 箇所に書くと drift する。人間は付録を読む
- payload には `appendix: {listed, recommended}` として載せる（`orchestration-measurement.md ## 16`）。**`recommended` は `※ 推奨:` を付けた行数**で、`listed` を超えることはない（publish が fail-fast する）

---

## userConfig との連携

`plugin.json` の `userConfig` で報告閾値をユーザーがカスタマイズ可能:

- `review_confidence_threshold` (number, default: 80): CRITICAL 以下の最低 confidence（後方互換のため残置）
- `review_severity_threshold` (string, 未設定時は review が "MAJOR"・self-review が "MINOR" / #297): 報告対象の最低 severity。`BLOCKER` / `CRITICAL` / `MAJOR` / `MINOR` のいずれか

`review_severity_threshold = "CRITICAL"` を設定すると MAJOR 以下を完全に除外（厳しめ運用）。`"MINOR"` にすると全 severity を報告対象にし、MINOR は confidence 80+ で報告する（緩め運用。上の「実効報告閾値が MINOR の回」）。review の既定の `"MAJOR"` は上記マトリクス通り（self-review の既定は `"MINOR"`）。

### 実効閾値を reviewer に伝える（GitHub issue #117）

**実効値を `{{SEVERITY_THRESHOLD}}` として reviewer プロンプトに注入する**（規約の正本は `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` の「実効報告閾値」）。閾値未満の指摘は reviewer が本文を書かず `## below-threshold` に件数だけ返す。

- 報告マトリクスと `review_severity_threshold` は**直列に掛かる 2 段のフィルタ**で、既定 `MAJOR` では MINOR が構造的にほぼ全滅する（実測: 調整前 60 → 報告 9 件 = 85% 破棄。うち confidence 95+ が 7 件）。reviewer は実効値を知らされていなかったため抑制もできず、**書かせて捨てるという最も損な組み合わせ**になっていた
- **`pre_adjust_counts` は `## below-threshold` の件数を足して求める**（`orchestration-measurement.md ## 16`）。足さないと「reviewer が検出しなかった」と「閾値未満なので列挙しなかった」が 0 に潰れ、**この issue の根拠になった計測そのものが今後取れなくなる**
- **足した件数は `below_threshold_counts` にも再掲する**（同 `## 16` / GitHub issue #146）。合算だけでは **(a) 本文を書いてから捨てた**（出力トークンの純損失）と **(b) 件数だけ返した**（既に節約できている）が分離できず、**閾値注入が効いているのかどうかを判定できない**（実測: 検出 342 → 報告 91 = 26.6% の内訳が読めなかった）
- **抑制は列挙だけで、判定は従来どおり**。閾値未満を理由にした severity の繰り上げは較正の破壊として扱う（reviewer 側にも明記済み）

### 閾値未満の件数通知 — 報告 0 件の回に限る（GitHub issue #242）

**報告が severity 4 バケツすべて 0 件で、かつ `below_threshold_counts` の 4 バケツ合計が 1 件以上の回は、レポートに件数通知を 1 行出す。** 書式はレポートテンプレート（review は `skills/review/references/step-7.md`、self-review は `skills/self-review/references/step-6.md`。`### 🔎 閾値未満の候補`）。

- 件数だけ返った閾値未満は 🔁 付録の対象外なので（`## 報告閾値を割った指摘の記録`）、この通知が無いと **「reviewer が何も見つけなかった回」と「見つけたが全部閾値未満だった回」がユーザーから同じ形に見える**。実測（2 マシン合算 n=259）: opus-4-8 層の真の空振り 17 件のうち 14 件が後者（版で絞った窓でも 8 件中 7 件）
- **出すのは件数と severity の内訳だけ**。中身は reviewer が書いていないので列挙しない（全件書き起こす案は、上の「件数だけ返す」節約を壊すので採らない）
- **条件はどちらも Step 6 で payload に埋める値から決まる**（報告件数 4 フィールド / `below_threshold_counts`）。判断を挟まない。報告が 1 件でもある回は出さない（本文を読めば検出があったことは伝わる）
- 🔁 付録が載っている回でも条件を満たせば出す。付録と閾値未満は別の母集団で、付録の件数から閾値未満の件数は読めない

---

## レビュー結論（総合判定）

Google eng-practices "The Standard of Code Review" の **継続的改善（continuous improvement）** 原則を採用する: **変更がシステム全体のコード健全性を確実に向上させるなら、完璧でなくとも Approve を優先する**。完璧な CL は存在せず「より良いコード」があるだけ。MINOR / nit の積み残しを理由に承認を保留しない。

報告マトリクス通過後（＝実際にレポートに出る）の指摘から、総合判定を **決定的に** 導出する:

| 残存指摘 | 総合判定 | 意味 |
|---|---|---|
| BLOCKER または CRITICAL が 1 件以上 | **Needs work** | コード健全性を損なう。マージ前に対応必須 |
| BLOCKER/CRITICAL なし・MAJOR が 1 件以上 | **Approve with nits** | 健全性は向上している。MAJOR は追跡 Issue / TODO を添えて対応推奨 |
| MINOR のみ残存 | **Approve with nits** | 著者裁量で対応（LGTM with comments）。nit を理由にブロックしない |
| 報告指摘ゼロ | **Approve** | — |

- レポート冒頭の `総合判定` 行はこの表に従い決定する。`総合評価 X/10 点` は併記してよいが、**承認可否の一次情報は総合判定**とする
- `result_grid`（event payload）との対応: `high>0` → Needs work / `high=0 && (medium>0 || low>0)` → Approve with nits / すべて 0 → Approve
- self-review でも同じ判定軸を用いる（コミット前のゲートとして「このままコミットしてよいか」の指針になる）

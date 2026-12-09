# 動的ラウンドの起動ゲート（triage-guide 分冊）

<!-- 正本依存（SSoT pin）。正本が変わったら本ファイルへの伝播を確認して pin を書き換える。`--update-ssot-pins` は repo 全体の pin を一括で打ち直すので、全消費サイトを確認したときだけ使う -->
<!-- SSOT: code-review/references/orchestration-dynamic-rounds.md#6 @d8b24aeb -->
<!-- SSOT: code-review/references/orchestration-dynamic-rounds.md#10 @9f4ea1e1 -->
<!-- SSOT: code-review/references/orchestration-guide.md#5 @bb203619 -->
<!-- SSOT: code-review/references/triage-guide.md#6.3 @7bac5e24 -->

**このファイルは、対応するフェーズの起動可否を判断する段になってから Read する。** Phase 0 のエージェント構成決定（Stage 0〜2）には不要 — そちらは `triage-guide.md` だけで完結する。実行手順は `orchestration-dynamic-rounds.md`。

| 節 | 内容 | フェーズ |
|---|---|---|
| `## 8` | 動的ラウンド（Round 2 / meta-reviewer）の起動条件・effort 適応・unmet の repo 内外分類 | 5.5 / 5.6（4.5 / 4.6） |
| `## 8.5` | 冷や読み skeptic ラウンド（surface 判定・起動ゲート・high 起点のロールバックと撤去条件） | 5.8（4.8） |
| `## 9` | 反証レイヤー（対象指摘の選定・バッチ化・effort 適応） | 5.9（4.9） |

**surface 判定は Phase 0 で必要になるが、`scripts/triage-signals.sh` の `## surface` セクションが正規表現部分を機械適用済み**なので、Phase 0 の時点で本ファイルを読む必要はない（`## 8.5` は判定の定義と偽陰性の保険の正本）。

## 8. 動的ラウンド（Phase 5.5 / 5.6 / v2.12.0 追加）

### Phase 5.5: Adaptive deepening (Round 2 / unmet_information 起点)

**起動条件**: 全 reviewer 完了後、reviewer の出力に `unmet_information` フィールドが 1 件以上あり、**かつ target の少なくとも 1 件が repo 内で到達可能**な場合に起動

**目的**: reviewer が「この観点を確定するには追加の context が必要」と自覚した領域を 1 round だけ深掘りする適応的再評価

**到達不能 target による全件スキップ（GitHub issue #100 C）**: unmet の target が**全件到達不能**なら、追加探索は構造的に空振りするため wave を 1 本まるごと省く。target の分類は文字列を読めば決まるのでメインコンテキストで判定でき、agent を要さない。

**分類は 3 つある（v2.60.0 で「repo 内 / repo 外」の二分から分離）**:

| 分類 | 例 | Round 2 |
|---|---|---|
| **repo 内**（到達可能） | ソース・型定義・設定・マイグレーション・doc・コミット履歴など、Read / Grep / Glob / git で届くもの | 起動する |
| **セッション到達可能**（repo 外だが届く） | ①**そのサービスの MCP / CLI がこのセッションで利用可能**な外部状態 — API のレスポンス形状・スキーマ・フィールドの実値、issue tracker の実データ、`gh` で取れる GitHub 上の状態 ②**ディスク上に実体のある他リポジトリ**（兄弟ディレクトリの clone / monorepo 隣接 / vendored 依存 / submodule）— `Read` / `Grep` で普通に届く | **メインで直接照会して解決**（下記） |
| **到達不能** | DB / 本番環境の実データ、**利用可能なツールが無い**外部サービスの実挙動（デザインツール・実機描画・ブラウザ実測）、**ディスク上にも実体が無いコード**（未 clone の他リポジトリ・削除済みの旧実装）、意図的にスキップした実行結果（lint / テスト / ビルドの実走） | スキップ対象 |

- **「repo 外」を「到達不能」と同一視しないこと**（v2.60.0 で追加した区別）。reviewer は `isolation: "worktree"` の子 agent で外部サービスの認証情報を持たないことが多く、**repo 外の外部状態を一律「検証不能」として unmet に落とす**。ところがオーケストレーター側では同じ情報が MCP / CLI で 1〜数コールで取れる場合がある。二分のままだと**取れる情報を「構造的に空振り」と誤判定して wave ごと捨てる**
- **セッション到達可能な target は、Round 2 を起動する前にメインコンテキストで直接照会する**（read-only の照会に限る）。これは Round 2 の代替であって追加ではない: wave を 1 本使わず、agent への受け渡しロスも無く、`duration_fleet_min` を増やさない。解決したら該当指摘の confidence / severity を再評価し、レポートの「動的ラウンド」行に `スキップ（unmet をメインで直接照会して解決）` と出す
  - **実測（v2.60.0 の根拠）**: doc レビューで reviewer 3 体が揃って「Linear MCP 未認証のため検証不能」と unmet に落とした 3 件を、オーケストレーターが 7 コールで確定させた。結果は **MAJOR 1 件の CRITICAL 昇格**（doc の主張が実 API のレスポンス形状と矛盾していた）と **偽陽性 1 件の除去**（懸念した状態名の不一致が実際には存在しなかった）。旧分類では「外部サービスの実挙動」＝全件 repo 外で Round 2 が丸ごとスキップされ、どちらも取り逃していた
  - **書込・破壊的操作は照会に含めない。** 読み取り専用で答えが出るものだけを対象にする
- **他リポジトリは「ディスク上に実体があるか」で切る（v2.63.0 / GitHub issue #124 (a)）。** 旧表は他リポジトリを一律 到達不能 に置いていたが、**兄弟ディレクトリに clone があれば `Read` / `Grep` で普通に届く**。実測ではこれに該当する unmet 2 件（旧 FE のハンドラ / infra のキャッシュ設定）を Round 2 起動と誤判定し、**直列 wave 1 本（3.6 分 + プロンプト構築）を消費したうえ、同じファイルをオーケストレーターが後から読み直して二重作業になった**
  - **判定は推測ではなく存在確認 1 回で決める**: target が指すパスを `Glob` / `Read` で 1 度試し、実体があれば セッション到達可能。無ければ 到達不能。**LLM の「たぶん別リポジトリだから無理」を挟まない**ので冪等になる
  - **target にパスが書かれていない場合**（`unmet_information` の target は `<ファイルパス / 関数名 / モジュール名>` の散文でよい規約なので、実測 2 件も「旧 FE のハンドラ」「infra のキャッシュ設定」だった）: **`main-root` の親ディレクトリを `Glob` で 1 回だけ列挙**し、target が名指しするリポジトリ名に当てる。**列挙結果に該当が無ければ 到達不能**（推測で掘り進めない — ここを開けると非冪等に戻る）
  - **読むときは絶対パスを使う**（review は worktree 内から実行されるため、相対パスで兄弟ディレクトリを辿らない。メイン作業ツリーの絶対パスは `triage-signals.sh` の `## host-deps` の `main-root` が出す）
  - **読み取り専用**。他リポジトリに書き込まない
- **1 件でも repo 内 / セッション到達可能があれば、スキップしない** — 実測では unmet 8 件中 7 件が到達不能だったが、残り 1 件（DB 制約）を Round 2 が repo 内 doc で解決した結果、指摘 1 件の severity が MAJOR → MINOR に変わった。判定に迷う target は到達可能側に倒す
- スキップした場合は `missing_coverage` に識別子 `round2` を記録し（**理由はレポート本文へ**）、レポートの「動的ラウンド」行にも理由を出す（silent に落とさない）

**動作（effort で経路が分かれる。実行手順の正本は orchestration-dynamic-rounds.md `## 6`）**:
- **high（既定）— 1 段圧縮**: 追加 explorer は起動しない。unmet を申告した reviewer のみ再起動し、**unmet ターゲットを自力探索（Read / Grep / Glob）してから初回 confidence を再評価**させる。直列 wave を 2 → 1 に減らし、sonnet 経由の要約受け渡しも省く（的の絞れた追加探索は opus 自身が掘る方が受け渡しロスがない）
- **xhigh / max — 2 段**: `re-explore` フォーカス（explorer-prompts.md 参照）の追加 explorer → 該当 reviewer 再起動。探索を広めに撒く価値がある明示 escalation 時のみ 2 段を使う
- いずれの経路も他の reviewer は再実行しない（コスト抑制）。結果は初回 reviewer 結果と統合（重複指摘は dedup）

**上限**: 1 round のみ（多段化禁止）。再起動 reviewer 上限 3 体（xhigh/max の追加 explorer も上限 3 体）

### Phase 5.6: Meta-reviewer round

**起動条件**（v2.62.0 で緩和 / `gate_schema: 3`）: Phase 5.5 完了後、以下のいずれかを満たす場合に起動する。

1. フィルタリング前の指摘に **BLOCKER** が 1 件以上ある（`size_tier` に関わらず起動）
2. `size_tier` が `small` **でない**、かつ次のいずれか
   - フィルタリング前の指摘に **CRITICAL** が 1 件以上ある
   - **報告マトリクス通過見込みの MAJOR が 3 件以上**ある（v2.62.0 で追加した経路）

**目的**: 高リスク変更と判定し、別 reviewer に「ここまでの結果を踏まえて、他の reviewer が見落としている観点はないか」を問うメタレビュー

**MAJOR 経路を足した理由（GitHub issue #123 C）**: 旧ゲート（`gate_schema: 2`）は高 severity の存在だけを条件にしていたが、**実運用では高 severity がほとんど残らない**（実測: xhigh 実行 14 件で `fired=1` / `skipped=3`、skip 理由は全件 `no-high-severity`）。反証レイヤーの `severity_inflated` が過半という分布とも整合しており、**この層は条件が原理的にほぼ成立しないまま維持コストだけを払っていた**。

- **緩めてよくなったのは wave コストが消えたから**（v2.61.0）。meta は反証レイヤーと同一 wave で発行されるようになり、反証が走る帯（effort ≥ high）では**起動しても直列 wave は増えない**。増えるのは meta 1 体ぶんの token だけで、xhigh / max は明示 escalation なのでこの帯に限れば見合う
- **effort ゲート（xhigh / max 起点）は据え置く。** `## 8.5` は「昇格の判断軸は wave コストではなく `meta_reviewer.findings_added` の価値率」と書いているが、その価値率は `fired=1` では出せない。**まず起動サンプルを貯めるのが先**で、effort 昇格はその後の判断
- **閾値を「報告マトリクス通過見込み」で取るのは反証ゲート（`## 9`）と同じ基準**。フィルタ前の生の MAJOR 件数で取ると、規模の大きい PR でほぼ常時成立して実質「常に起動」になる

**ロールバック条件**: `gate_schema >= 3` かつ `fired=true` のサンプルが **10 件以上貯まった時点で `findings_added > 0` の比率が 20% を下回っていたら**、この層を畳む（起動条件を戻すのではなく撤去を検討する）。旧ゲートで判断できなかった「価値率」を測るための緩和なので、**測った結果が出たら畳む判断まで行う**のが本変更の含意。

- 判定は `scripts/review-retro.sh` が自動で出す（`meta-reviewer の価値率が …%` のシグナル行）。**スクリプト側で `gate_schema >= 3` の層別と、設計上非該当なスキップ（`effort` / `config` / `scope` / `emergency`）の分母除外を実施済み** — 旧ゲートのサンプルや「既定 effort で回しただけの回」が価値率に混ざらない
- **`findings_added` は meta の価値を捉えきらない**（`## 16` の非対称。単独起動されなかった観点を「指摘なし」と閉じる価値は数に出ない）。撤去を検討する段では、レポート本文で「閉じた観点」の有無も併せて読む

### 起動タイミング: 反証レイヤー（`## 9`）と同一 wave（v2.61.0 / GitHub issue #122）

**meta-reviewer と反証エージェントは同一メッセージで一括発行する**（review Step 5.6 / self-review Step 4.9 の位置。self-review は 4.6 で起動を決め、4.9 で反証と同じメッセージに載せる）。両者の入力はどちらも「Round 2 後の全指摘 + skeptic 統合済み指摘」で、**互いの出力には依存しない**（meta は findings を足す係、反証は既存 findings を較正する係）。直列に置くと依存が無いのに wave を 1 本積み増す（実測 issue #122: 約 8 分）。冷や読み skeptic を reviewer wave に相乗りさせているのと同じ理屈。

- **前提**: 相乗り skeptic の統合（`## 8.5` / Phase 5.8・4.8）を**この wave の前に済ませる**。skeptic の指摘も反証対象に含めるため（統合はメインコンテキストの dedup 作業で agent を要さない。fallback の単独起動が走った場合のみ、その wave の完了を待ってから発行する）
- **代償と補償**: meta が足した指摘は同一 wave の反証を受けられない。反証ゲートに該当する `[meta]` タグ付き指摘が出た場合に限り、**追加バッチ 1 体（上限 5 件）を直列で走らせる**（`## 9`）。meta が 0 件 / ゲート非該当なら wave は増えない

**動作**:
1. meta-reviewer agent (`${CLAUDE_PLUGIN_ROOT}/references/prompts/meta-reviewer.md`) を 1 体起動（反証バッチと同一メッセージ）
2. 入力: 全 reviewer の指摘リスト（フィルタ前）、diff、explorer 結果
3. 出力: 追加指摘（あれば。なくても OK）
4. meta-reviewer の指摘も通常のスコアリング・フィルタリング対象に含める

**上限**: 1 round のみ。meta-reviewer 1 体のみ

### effort 適応

| effort | Phase 5.5 (adaptive deepening) | Phase 5.6 (meta-reviewer) |
|---|---|---|
| low | スキップ | スキップ |
| medium | スキップ | スキップ |
| high (default) | unmet_information があれば起動（1 段圧縮） | スキップ |
| xhigh | 起動（2 段。**plan が `cap_source=size` を出した回は 1 段圧縮** — triage-guide.md `### 6.3`） | 起動（BLOCKER / CRITICAL / **報告見込み MAJOR 3 件以上**。**`small` 帯は BLOCKER 有りのみ**） |
| max | 起動（2 段。**plan が `cap_source=size` を出した回は 1 段圧縮** — triage-guide.md `### 6.3`） | 同上 |

**「起動するか否か」が規模帯に連動するのは Phase 5.6 だけ（v2.60.0）**。5.8 / 5.9 は帯に連動せず、**Phase 5.5 は起動可否こそ帯非連動だが段数は従来から帯連動する**（plan が `cap_source=size`（帯の reviewer の規模キャップが effort 上限を下回った）を出した回は追加 explorer なしの 1 段圧縮経路 — triage-guide.md `### 6.3` / 同 `### 5.1` の wave 表）。5.6 のスキップは triage-guide.md `### 6.3` の「規模キャップが削るのは breadth だけ」という原則に対する**唯一の例外**（＝ depth 層を帯で止める唯一の例）で、根拠が n=1 と弱いため**ロールバック条件つきの暫定措置**として入れてある（`design-notes/triage-rationale.md`）。他の depth 層（5.8 / 5.9）へ同じ帯連動を横展開しないこと。self-review の `--since` の回は、帯を `delta_size_tier` で判定する（triage-guide.md `### 6.5` / #313）。

### userConfig による無効化

- `enable_adaptive_rounds: false` → Phase 5.5 を強制スキップ
- `enable_meta_reviewer: false` → Phase 5.6 を強制スキップ

両方デフォルト true。トークンコスト・レイテンシが気になる場合は false にする。

## 8.5. 冷や読み skeptic ラウンド（Phase 5.8 / 4.8 / recall 補強）

high-risk surface を含む変更に限り、事前所見と無関係に **findings 非注入の独立 skeptic を 1 体**起動し、fleet 共通の盲点（層跨ぎ値フロー等）を冷や読みで破る recall 補強フェーズ。反証レイヤー（false-positive 潰し）の鏡像＝ false-negative hunter。meta-reviewer（Phase 5.6）が findings 注入で非独立なため fleet 共通盲点を引きずるのに対し、skeptic は独立読み直しで盲点を破る。

### 起動タイミング: reviewer wave に相乗り（v2.41.0）

**skeptic は reviewer と同一メッセージで一括発行する**（review Step 5 / self-review Step 4 の reviewer 一括発行に相乗り）。結果の統合・dedup だけを従来位置（review=Phase 5.8 / self-review=Phase 4.8）で行う。

根拠: **findings 非注入がこのレイヤーの設計の核**であり、skeptic は reviewer の出力に一切依存しない。にもかかわらず reviewer の後に直列配置されていたため、依存関係が無いのに 1 wave 分の実時間（opus 1 体の全所要）を積み増していた。同時発火なら壁時計への追加はゼロ（wave 内最長が伸びない限り）。

**例外（fallback / 従来どおり直列）**: surface 判定が **reviewer の `[surface:high-risk]` フラグ由来**で事後に true になった場合のみ、reviewer 完了後の 5.8 位置で単独起動する。この経路だけは reviewer 出力に依存するため同時発火できない（正規表現・PR 自己申告で事前に HIT していれば相乗り済みなので、fallback が走るのは正規表現が取り逃した ORM 抽象越えのケースに限られる）。**どちらの経路で起動したかは payload の `recall_skeptic.launch`（`rider` / `fallback`）に自己申告する**（orchestration-measurement.md `## 16` / #216。期待 wave 本数の skeptic 控除はこれで決まり、`wave_sizes` の位置からは推定しない）。

### high-risk surface 判定

以下のいずれかを含む変更を high-risk surface とみなす（事前所見・severity と無関係に判定）:

1. **DB 書込**: `INSERT` / `UPDATE` / `DELETE` を含む生 SQL、または ORM の書込 API（`.create(` / `.update(` / `.save(` / `.insert(` / `.upsert(` 等）。performance 観点の起動条件（triage-guide.md `## 3` の `INSERT|UPDATE` 正規表現）を surface 判定に転用する
2. **金銭・数量計算**: `amount` / `price` / `balance` / `quantity` / `stock` / 通貨・丸め・課金に関わる numeric 演算
3. **認可・認証**: 権限チェック / セッション / トークン / ロール判定に関わる変更
4. **PR 自己申告 D1-High**: PR 本文・ラベルで著者が「高リスク」「D1-High」「要注意」と申告した変更（`${CLAUDE_PLUGIN_ROOT}/references/prompts/pr-context-rules.md` の D1-High 検出で拾う。review skill のみ）

**self-review の `--since` の回（GitHub issue #313）**: 判定は delta（ダイジェストの `## delta` の `### surface`）に当て、起動した skeptic には `$DIFF_FILE` として delta の patch（`delta_file`）を渡す。surface の判定は記録に残すが、起動は下の「修正を確かめる回の例外」で決まる。

**偽陰性の保険**: 正規表現は ORM 抽象の深い経由（動的メソッド・ラッパー越しの書込）を取り逃しうる。reviewer はコード読解で high-risk surface に触れると判断したら `[surface:high-risk]` を申告する（`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` の「high-risk surface フラグ」で全 reviewer に指示。PR 自己申告 `${CLAUDE_PLUGIN_ROOT}/references/prompts/pr-context-rules.md` とは独立経路）。オーケストレーターは **正規表現ヒット ∨ reviewer フラグ ∨ PR 自己申告 D1-High で OR 判定**する。surface 偽陰性は recall 補強が丸ごと不発になるため、網羅は正規表現に依存しきらない。

### 起動ゲート（暴走ガード）

- **effort 適応**: **xhigh/max 起点**で起動。low / medium / high はスキップ（v2.52.0 で high 起点に昇格し、v2.136.0 でロールバック条件に該当したため戻した / #264。下の「high 起点のロールバック」）。**meta-reviewer（`## 8`）も xhigh/max 起点**で、両者の effort ゲートは揃っている。skeptic の昇格を再び検討するときも、判断軸は wave コストではなく `findings_added` の価値率に置く（skeptic は reviewer wave に相乗りするので直列 wave を増やさず、効くのはトークンだけ）
  - **surface 判定は Phase 0 で先に行う**（相乗り発火の可否を reviewer 起動前に決めるため）。正規表現 + PR 自己申告 D1-High は Phase 0 で判定でき、effort ゲートを通過していれば reviewer 一括発行に skeptic を混ぜる
- **上限**: **PR あたり skeptic 1 体・1 round のみ**（per-surface 起動ではない）。skeptic の指摘も通常の scoring・報告マトリクス・反証レイヤーの対象
- **surface 非該当ならスキップ**: high-risk surface を含まない変更では起動しない（noise 爆発を避け high-risk に限定）
- **修正を確かめる回の例外（2026-12-09 決定 / GitHub issue #638）**: self-review の `--since`（delta）の回と `--rereview` の回は、**effort と surface の判定を問わず skeptic を 1 体起動する**（reviewer wave に相乗り）。指摘に応じた直後の差分は小さく、effort と surface のゲートを当てると skeptic は起動しない。一方で同じ差分に見落としが残りやすい（実測: レビュー指摘への対応 80 行を medium・small 帯で回し、オプションを消したことでテストが外のリポジトリへ書くようになった退行を誰も拾わなかった）。止めるのは `enable_recall_skeptic: false` と `--focus` / `--exclude`（scope）と `--emergency` だけ。surface の判定は通常どおり記録する
- **計測（skip 時も surface 判定は記録する）**: effort / userConfig / scope でスキップした場合も、正規表現部分の surface 判定（diff への grep で安価）だけは Phase 0 の構成判断（縮退構成・小 diff）と独立に必ず実施し、`review:completed` payload の `recall_skeptic` に記録する（review の Step 7（`skills/review/references/step-7.md`）/ self-review の Step 6.4（`skills/self-review/references/step-6.4.md`）の payload 規約参照）。加えて surface=true なら、`--embed` / event 発火の有無に依存しない **human レポート（Step 7 / Step 6 の「動的ラウンド」行）にも skeptic の起動有無（未起動時は skip_reason）を必ず出す**（headless 通常実行での silent skip を防ぐ・issue #85）

### high 起点のロールバック（v2.136.0 / #264）と以後の監視

**v2.52.0 の high 起点への昇格は、ロールバック条件に該当したので戻した。** 昇格の根拠は `design-notes/triage-rationale.md`（需要 63% / 価値率 50%、n=8）。v2.52.0 が置いたロールバック条件は「`fired=true` かつ `attribution_schema >= 2` のサンプルが 15 件以上貯まった時点で、価値率（`findings_added > 0`）が 25% を下回っていたら high を『スキップ』に戻す。下限と閾値は世代の層ごとに当てる」で、**n を倍にしても半分を切るなら昇格根拠が崩れた**とみなす、というもの。

該当した実測（review-retro @ `m2` / 計測ストア 2 本 304 件 / 分母は起動回数）:

| 世代 | fired | 価値あり | 価値率 | effort |
|---|---:|---:|---:|---|
| opus-4-8 | 23 | 7 | 30% | high 7 / xhigh 16 |
| opus-5 | 4 | 3 | 75% | high 1 / xhigh 3 |
| **opus-5-5** | **17** | **3** | **18%** | high 13 / xhigh 4 |

- opus-5-5 を effort で割ると high 13 件で価値あり 2（15%）、xhigh 4 件で 1（25%）。ロールバックが止めるのはこの high 13 件
- 価値は出ない一方、`findings_overlap > 0`（reviewer と同じ指摘に独立に到達）は 17 件中 8 件あった。overlap は価値率の分子に入れない（盲点ではなかった事例）
- **戻す範囲は全世代にした（世代で分岐させない）。** 該当したのは opus-5-5 層だけだが、opus-4-8 の 30% は xhigh 16 件が主で high の起動は 7 件しかなく、high を残す根拠にならない。opus-5 は n=4。世代分岐は分岐点を増やし新しい世代のたびに見直しが要るので、規約の世代分岐を採らない既存の判断（#210 の候補 2）と揃えた
- 戻したことで消えるのは high 帯の skeptic 1 体ぶんのトークンで、壁時計は変わらない（reviewer wave に相乗りしているため）

**ゲートを動かしたので `recall_skeptic.gate_schema` を 3 に上げた**（2 = high 起点 / 3 = xhigh/max 起点。`orchestration-measurement.md ## 16`）。**4 は修正を確かめる回の例外を足した版**（#638）で、初回の diff 全体の回のゲートは 3 と同じ。以後の監視は 3 以上の層を読み、**再レビューと delta の回は外す**（例外で effort・surface を問わず起動するため）:

```bash
# ① 実装が効いているか: gate_schema >= 3 の初回の diff 全体の回では effort=high の起動が 0 件のはず。
#    0 でなければ SKILL 側のスキップ条件が戻っていない信号。
#    **gate_schema で絞るのは必須**（GitHub issue #115）。high 起点の時期のサンプルは
#    high で起動したまま永久に残るため、絞らないと常に「信号あり」を返す。日付では切らない（配布ラグ）
#    再レビュー・delta の回は effort を問わず起動するので外す（#638）
grep '"event":"review:completed"' .claude/events.jsonl | \
  jq -s '[.[] | select(.payload.recall_skeptic.fired == true and .payload.effort == "high"
           and (.payload.recall_skeptic.gate_schema // 1) >= 3
           and (.payload.invocation.rereview != true)
           and (.payload.review_scope.mode != "delta"))] | length'

# ② xhigh/max 起点の価値率（撤去の判断材料）
#    gate_schema >= 3 は attribution_schema >= 2 を含む（同じ publish が両方を注入する）
#    再レビュー・delta の回は起動の条件が違うので外す（review-retro.sh も同じく外す / #313）
grep '"event":"review:completed"' .claude/events.jsonl | \
  jq -s '[.[] | select(.payload.recall_skeptic.fired == true and (.payload.recall_skeptic.gate_schema // 1) >= 3
           and (.payload.invocation.rereview != true) and (.payload.review_scope.mode != "delta"))] |
    if length == 0 then "no data"
    else {n: length, valuable: ([.[] | select(.payload.recall_skeptic.findings_added > 0)] | length)} end'
```

**撤去条件**: `gate_schema >= 3` かつ `fired=true` のサンプルが **15 件以上貯まった時点で価値率が 25% を下回っていたら**、層の撤去を検討する（起動条件をさらに絞るのではない。xhigh/max より上の起点は無い）。**下限と閾値は世代の層ごとに適用する**（v2.109.0 / #209）。**分母は起動回数であって母集団ではない**。**この判定は `scripts/review-retro.sh` が実装済み**（上の jq は手で確認したいときの控え）。high 起点の時期（`gate_schema` 2）のサンプルは混ぜない — そちらはこのロールバックで判断を終えており、混ぜると ⚠️ が鳴り続けて「⚠️ が出たときだけ行動する」契約を壊す。

- **数件で判断しない**（`findings_added=0` が 2〜3 件続くのは分布内）
- **`findings_overlap` を価値率の分子に混ぜない**（reviewer と重複した指摘は「盲点でなかった事例」なので、混ぜると価値率が 100% に張り付いて縮小分岐が原理的に発火しなくなる）
- ユーザー側は `enable_recall_skeptic: false` で個別に止められる

**⚠️ `attribution_schema` が無い（＝ schema 1 相当）サンプルの `findings_added` は判断に使えない**: code-review 2.35.1 より前は由来タグ `[recall-skeptic]` がレポート書式に規定されておらず、dedup 時のタグ生存も未規定だったため、publish 時点で由来を再構成できず `findings_added` が記憶依存で系統的に 0 へ潰れていた。**日付では切らないこと** — マーケットプレイス配布のため、未更新マシンは修正日以降も schema 1 の payload を publish し続ける。publish 側が自己申告する版マーカーだけが配布ラグに耐える。壊れた計測を根拠に不可逆な撤去をしない。

### model / 作法（反証レイヤーと対称）

| 項目 | 冷や読み skeptic | 反証レイヤー（既存） |
|---|---|---|
| 係 | false-negative を足す | false-positive を潰す |
| findings 注入 | **非注入（独立）** | 主張のみ |
| focus 分割 | 無し（generalist 一頭） | 指摘単位 |
| 契約注入 | 薄め（冷や読み） | 通常 |
| model | **opus**（独立検証は強モデル: ルーティング表） | opus |
| 起動ゲート | high-risk surface（事前所見・severe 非依存） | 非対称ゾーン |

skeptic テンプレートは `${CLAUDE_PLUGIN_ROOT}/references/prompts/recall-skeptic.md`。findings / reviewer 推論は渡さず、diff と最小 focus のみ渡す。#1（層跨ぎ値フロー）を独立でも捕捉できるよう、敵対的入力逆算の核（受理入力の端点を末端の永続層制約まで前進させる）をテンプレートに内挿し、独立性に「破り方」を持たせる。

### userConfig / 失敗時

- **userConfig**: `enable_recall_skeptic: false` で強制スキップ（既定 true）。計測前の暴走はこの config と effort での明示スキップで即時停止できる
- **失敗時**: skeptic が失敗 / タイムアウトした場合は `missing_coverage` に識別子 `recall-skeptic` を追記して best-effort 続行する（**失敗理由はレポート本文へ**）。**起動条件（high-risk surface）を満たしたのに未実行だった事実はレポートに必ず出す**（silent 失敗で「守ったつもり」の偽の安心を防ぐ）

## 9. 反証レイヤー（Phase 5.9 / 4.9 / 動的）

reviewer の指摘を独立エージェントが反証し、過大な指摘の prominence を下げるフェーズ。**冷や読み skeptic の統合後・scoring の前**に挿入する（review=Phase 5.9 / self-review=Phase 4.9）。**起動は meta-reviewer（`## 8` Phase 5.6）と同一 wave**（v2.61.0。両者は互いに独立 — 根拠は `## 8` の起動タイミング節）。meta-reviewer / skeptic が「見落とし（false negative）」を足す係なのに対し、本レイヤーは「独立読み直しで**severity を較正し、偽陽性を摘出する**」鏡像の係。skeptic が足した指摘も本レイヤーの反証対象に含める。

> **実際の主機能は severity の較正であって偽陽性の除去ではない**（GitHub issue #114 / 累計 n=49・102 verdict）: `severity_inflated` **52%** / `confirmed` 37% / `refuted` **9%** / `uncertain` 0% / `contested` 2%。層の価値を否定するデータではない（実測 1 件では 9 件中 6 件を降格して報告を 1 件に絞れている）が、**「偽陽性を潰す層」と読むと期待と実挙動がずれる**。過大 severity の上流対策は `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「severity を付ける前に: base 状態の確認」と、その直後の**「降格される典型パターン」**（v2.62.0 / issue #123 A）に置いた。
>
> **この 52% を上流対策の効果測定に使わないこと。** 累計値は対策前のサンプルを含むため、施策の効果が構造的に薄まる（`## 16` の「版マーカーで層別し日付で切らない」の一般則）。効果は `adversarial_verify.calibration_schema` で層別した内訳で見る — 集計は `scripts/review-retro.sh` が層別済みの表で出す。
>
> **この禁止はスクリプト側でも守らせている**（v2.66.0 / GitHub issue #131）: `review-retro.sh` の `severity_inflated` シグナルは **`calibration_schema >= 2` の層でしか発火しない**（v2.156.4 / GitHub issue #302 で ⚠️ からは外した。#221 で「何もしない」と決めたため。この条件はいま、外した件数に数える層の判定に使っている）。`calibration_schema` が LLM の手書きだった v2.64.x 以前は全サンプルが層 1（対策**前**）に落ちるため、**doc が「使うな」と書いている累計値でシグナルが鳴り続けていた**。**判定できるだけの層 2 サンプルが貯まるまでは、表の下に状態を 1 行出す**（黙ると「効果あり」と読まれるため）— 層 1 しか無ければ「対策前のみ」、層 2 が 20 verdict 未満なら「蓄積中（N/20）」。**層で切るだけにしないこと** — 現行版は `calibration_schema: 2` を常に注入するので層 2 は 1 件目ですぐ現れる一方、シグナルは 20 verdict を要求するため、蓄積中が無言区間になる。**`uncertain` / `refuted` のシグナルはこの層別に掛けない** — 反証レイヤー自身の effort / バッチサイズの再監視条件であって、上流較正の効果測定ではない。

### 対象指摘の選定（非対称ゾーン優先 + specialist 除外）

「詰めると取り下がる」のは **不確実だが報告される非対称ゾーン**。そこを狙い撃ちして既定パスのコストを抑える。

| effort | 反証対象（報告マトリクス通過見込みの指摘のうち） | 反証体数 |
|---|---|---|
| low / medium | スキップ | 0 |
| high（既定） | 非対称ゾーンのみ: BLOCKER 60-94 / CRITICAL 80-94 | `ceil(対象件数 / 5)` 体・上限 3 体 |
| xhigh / max | 上記 + BLOCKER/CRITICAL 95+ + MAJOR | 同上 |

**バッチ化（v2.41.0）**: 反証は **1 体あたり最大 5 件**をまとめて渡す（旧: 指摘ごと 1 体）。反証に必要な独立性は「指摘を出した reviewer と別コンテキスト」であって「指摘同士が別コンテキスト」ではないため、同一 diff の読み直しを N 体で重複させる意味がない。反証は**かつて指摘数に比例する唯一の変動費**（triage-guide.md `## 7` の体数表で reviewer / specialist は上限が効くのに対し、旧構成の反証だけは指摘が増えるほど体数が増えた）であり、既定パスのコストの主要項だった。**本節のバッチ化で上限 3 体・15 件に頭打ちになり、他層と同じく上限で止まる**（v2.61.0 以降は下記の meta 由来追加バッチ 1 体を含めて **4 体・20 件**が実効上限）。バッチ内の相互汚染（1 件の verdict を別件の根拠にする）は `${CLAUDE_PLUGIN_ROOT}/references/prompts/adversarial-verify.md` の鉄則で禁止する。

**meta 由来指摘の追加バッチ（v2.61.0 / 同一 wave 化の補償）**: meta-reviewer と同一 wave で発行する以上、**`[meta]` タグ付きの追加指摘は本体バッチの対象に入らない**。統合後にゲート（上表）へ該当する `[meta]` 指摘があれば、**追加バッチ 1 体（上限 5 件）だけ**を直列で走らせる（本体の上限 3 体とは別枠で、`agents.verify` には加算する）。

- `[meta:dup]`（reviewer 指摘と重複）は本体バッチで既に反証されているので対象外
- 該当が 0 件なら wave は増えない（meta が 0 件のときと同じ）。6 件以上ある場合は severity → confidence 順で上位 5 件のみ反証し、溢れは予算超過としてレポートの反証行に出す

**追加バッチだけの上乗せゲート: `confidence + 15 >= 報告閾値`（v2.63.0 / GitHub issue #124 (b)）**

上表のゲートは severity で選ぶので confidence を見ない。**本体バッチ（並列・同一 wave）ではそれで正しい**が、**追加バッチはこの層で唯一の直列 wave** なので、verdict がレポートに一切影響しない指摘に wave 1 本（実測 6.6 分）を使う経路になる。

そこで追加バッチに限り、次の**両方**を満たす指摘だけを対象にする（報告マトリクスと `review_severity_threshold` は**直列に掛かる 2 段のフィルタ**なので片方だけでは足りない — `scoring-guide.md`「userConfig」）:

1. **severity が `{{SEVERITY_THRESHOLD}}` 以上**（未満なら confidence に関わらず全 verdict が no-op。例: `review_severity_threshold = CRITICAL` のとき MAJOR は対象外）
2. **`confidence + 15` が `scoring-guide.md ## 報告マトリクス` の該当 severity のしきい値（surface-aware 適用後）に届く**
`+15` は最良ケース（`confirmed` が「複数エージェント同一指摘 +15」の発火源になる）で、**それでも届かないなら 4 verdict すべてが no-op** — `refuted` / `severity-inflated` は既に閾値未満の指摘をさらに落とすだけ、`uncertain` は −10、`confirmed` も届かない。

- 例（既定 `MAJOR` / 通常 surface）: MAJOR は 95 が必要なので **conf 80 以上が対象**、79 以下は対象外。CRITICAL は 80 必要なので conf 65 以上
- **high-risk surface では別値**（`scoring-guide.md ## 報告マトリクス` の surface-aware 閾値 CRITICAL 70 / MAJOR 85）: MAJOR は **conf 70 以上**、CRITICAL は **conf 55 以上**。**通常 surface の数字を流用しないこと**
- **対象 0 件なら起動しない**（wave が増えない）。判定はメインコンテキストの算術で agent を要さない
- **本体バッチには適用しない。** あちらの verdict は閾値未満でも `🔁` 付録の取り下げ理由を埋めるので説明価値があり、かつ並列なので wave コストがゼロ
- **除外した件数はレポートの反証行に出す**（`予算超過` と同じ扱い。silent に落とさない）
- 実測（issue #124）: 対象 2 件がどちらも閾値ちょうど（80→95 / 70→85）で結果的に妥当だったが、**判定が明文化されていないため運に依存していた**。本ゲートはその判定を式にしただけで、通る範囲は変えていない

**対象が 15 件（3 体 × 5 件）を超えた場合**（本体バッチの予算。meta 由来追加バッチの溢れは上記のとおり別枠で 5 件）: severity → confidence の順で優先度を付け、上位 15 件のみ反証する。溢れた指摘は verdict なし（＝反証スキップ）として元の confidence / severity のまま続行し、**レポートの反証行に予算超過件数を明記する**（silent に落とさない）。レポート行の書式の正本は orchestration-dynamic-rounds.md `## 10` 手順 4。

**縮小のロールバック条件（v2.41.0 のバッチ化 + effort 引き下げ）— 判定済み・維持（v2.57.0 / GitHub issue #119）**

サンプルが貯まったため判定した。**`effort: high` とバッチサイズ 5 を維持する**（n=19 / 計 67 verdict）:

| 監視項目 | 実測 | 判定 |
|---|---|---|
| **`uncertain` 比率**（= 根拠を出せず判定できなかった割合） | **0 件 / 0%** | effort を `max` に戻す根拠なし |
| **`refuted` 比率** | 4 件 / **6%** | バッチサイズを 5 → 3 に下げる根拠なし |

`uncertain` が 0 なのは「反証エージェントが判定を避けている」のではなく**判定できている**と読んでよい（`${CLAUDE_PLUGIN_ROOT}/references/prompts/adversarial-verify.md` は根拠を出せない場合に `uncertain` を選ぶよう指示しており、実測 1 件では 9 件すべてに `file:line` 付きの根拠が返っていた）。→ 実測の詳細と `severity_inflated` 60% の扱い: `design-notes/scoring-rationale.md`

- **再監視の条件**: 反証プロンプト・ゲート・バッチサイズを変更したときは、`uncertain` が 0 のままかを再確認する（この判定は現行の 3 つの組み合わせに対するもの）
- **`orchestration-guide.md ## 5` の注記（不変条件を緩めるときは反証 effort を `max` に戻すか同時に判断する）は本判定で閉じない。** あちらは verdict 分布とは独立の条件で、scoring-guide の「高 severity 非削除」不変条件に依存している

### 発火の計測とゲート幅の再監視（v2.65.0 / GitHub issue #129）

**この層は `fired` / `skip_reason` / `gate_schema` を payload に記録する**（他の 2 つの動的層と同じ流儀。フィールド定義の正本は `orchestration-measurement.md ## 16`）。**記録が無かった v2.64.x 以前は、下流が `agents.verify > 0` から起動有無を推定するしかなく、「走らなかった」と「走れる対象が無かった」を区別できなかった。**

区別が要るのは、**既定 effort（high）のゲートが上表のとおり非対称ゾーンだけ**だからである。**BLOCKER / CRITICAL が 1 件も出なければ、MAJOR がいくら出ても反証対象は構造的に 0 件**になる。実測（issue #129 / `pre_adjust_counts` を持つ 6 件）では未起動 3 件がすべて「effort=high かつ BLOCKER+CRITICAL=0」で、実装バグでもスキップでもなく**設計どおりの不発**だった（MAJOR は各回 6〜8 件出ている）。

**再監視の条件**（v2.130.12 / GitHub issue #249 で改めた）: `review-retro.sh` は反証の不発（`no-eligible-findings`）を **⚠️ にせず**、「動的層の発火」に **effort 帯別**（high / xhigh 以上）の不発率を出す。以前は世代の層ごとに 10 件・50% 以上で ⚠️ を出していたが（v2.109.0 / #209）、分母に**ゲートの定義が違う effort の回が混ざっていた**。high 帯は世代が分かる 31 回中 30 回が不発で（retro / gist 集約 n=280 / 2026-09-26）、どの世代も 9 割超だが、その 30 回は「上流に MAJOR も無かった」17 回と「MAJOR はあったが帯の外」12 回（残り 1 回は上流の件数が欠測）の和で、**率からはどちらかを読めない**。xhigh 以上の不発は報告見込みの指摘 0 件に近く、報告 0 件率の表と同じものを測る。あわせて retro は、xhigh 以上の発火回のうち**反証にかかったのが MAJOR だけの回**の verdict を出す（再検討条件の後半の代理。定義は `design-notes/scoring-rationale.md`）。**ゲート幅の再検討は率ではなく `design-notes/scoring-rationale.md` の再検討条件で行う**。検討の選択肢は「high の非対称ゾーンに MAJOR の一部帯を足す」だが、**足すこと自体が結論ではない** — 上表の設計意図（「詰めると取り下がるのは不確実だが報告される非対称ゾーン」）と、下の xhigh / max 節が記録しているトレードオフ（最も取り下がりにくい層に wave 1 本を使う）を併せて判断する。

- **狭いこと自体はまだ問題だと言えない。** 本 issue が直したのは**測れないこと**であって、ゲート幅ではない
- **再検討した結果、今は広げない**（v2.105.0 / GitHub issue #196 期待動作 2）。当時の理由は「不発率が世代と交絡している」だったが、**交絡していたのは effort だった**（v2.130.12 / #249）: high 帯は世代を揃えても不発率が 9 割超で動かない（opus-4-8 18/19・opus-5 2/2・opus-5-5 10/10）。**率だけでは帯の狭さと上流の産出量を分けられないが、`pre_adjust_counts` と突き合わせると回ごとに分けられる** — 不発 30 回のうち 12 回は上流に MAJOR があって帯に入らなかった（帯の狭さ）、17 回は上流の MAJOR も 0 件だった（帯を広げても不発）。それでも広げない理由と、再検討条件の後半（MAJOR の偽陽性）を xhigh 以上の verdict で代理観測した結果は `design-notes/scoring-rationale.md`
- **帯の外だった指摘は指摘単位でマークする**（v2.105.0 / #196）。ゲート幅を触らずに「この指摘は独立検証を通っていない」を採用段へ伝える経路で、書式は `orchestration-dynamic-rounds.md ## 10` 手順 4
- **不発回のレポート文言は「未実施」と書く**（v2.67.0 / GitHub issue #136）。`反証: 対象 0 件` は「検証したが問題なし」と読まれ、**確信度の表示が実態より高く出る**。書式の正本は `orchestration-dynamic-rounds.md ## 10` 手順 4
- **「加減算で報告閾値を超えた MAJOR」を high の対象に足す案は保留**（#136 の本命案）。`scoring-guide.md` の「複数エージェント検出 +15」は MAJOR を単独で 95 へ押し上げられるのに押し上げの妥当性が未検証、という指摘自体は妥当だが、**既定 high では meta が走らないため反証 wave がそもそも無い回が多く、足すと直列 wave が 1 本生える**（xhigh / max は既に MAJOR 全件が対象なので効くのは high 限定）。判断は `design-notes/scoring-rationale.md` の再検討条件と併せて行う → `design-notes/pending-optimizations.md ## 7`
- 分母の作り方: `skip_reason` の 5 値のうち **`"no-eligible-findings"` だけは設計上の非該当ではない**ので、下流の分母から外さない（`effort` / `config` / `scope` / `emergency` は外す）。`review-retro.sh` の `OUT_OF_SCOPE_SKIPS` がこの区別を持つ
- `severity_inflated` 較正（`calibration_schema`）の効果測定も、**この層が回っていない回のサンプルが混ざると読めなくなる**。発火記録はそちらの前提でもある

**除外（全 effort 共通）**:

- **specialist 由来（specialist-injection / -secret-handling / -destructive-op / -input-validation / -guardrail-bypass）の指摘は反証対象外**。これらは「断定できなくても BLOCKER + 低 confidence で人間判断を促す」前提（`${CLAUDE_PLUGIN_ROOT}/references/prompts/specialist/<key>.md`）であり、誤反証で人間の警戒度を下げる代償が非対称に大きい
- 95+ の高確証指摘は high では対象外（取り下がりにくい層）

**high-risk surface 例外ゲート（surface-aware 閾値との吸収整合 / F4）**:

surface-aware 報告閾値（scoring-guide.md `## 報告マトリクス`）が high-risk surface に限り CRITICAL 80→70 / MAJOR 95→85 に緩めることで**新規に報告化する CRITICAL 70-79 / MAJOR 85-94 帯**は、上表の high ゲート（BLOCKER 60-94 / CRITICAL 80-94）の対象外に落ちる。これを放置すると「recall で緩めた指摘が反証の二段構えを素通りする」ため、**high-risk surface の指摘に限り high でもこの帯を反証対象に含める**（CRITICAL 70-79 / MAJOR 85-94 を high の非対称ゾーンに追加）。surface 非該当の変更では従来ゲートのまま（noise を増やさない）。緩めた recall を反証レイヤーが independently 吸収する二段構えを high でも成立させる。

### 動作

1. 上表のゲートで対象指摘を選ぶ
2. 対象指摘を 5 件ずつのバッチに分け、バッチごとに反証エージェント（`${CLAUDE_PLUGIN_ROOT}/references/prompts/adversarial-verify.md`）を `model: opus`, `effort: high` で起動。指摘の主張のみ渡し reviewer 推論は渡さない
   - **effort は v2.41.0 で `max` → `high`**。effort 方針の正本は orchestration-guide.md `## 5`（「下げるのは『全レビューで走る』または『指摘数に比例する』レイヤー、据え置くのは 1 体固定の検証レイヤー」）。反証は誤判定コストの非対称性を **verdict の扱い側**（高 severity は `refuted` でも `severity-inflated` でも消さず係争注記 = scoring-guide の不変条件）で吸収しているため、effort での二重の保険は要らない
3. `pre-existing` / `intended` の鮮度は、反証エージェント自身が `git show <base>:<file>` / `git blame` を実行して確かめる（実行の許可は orchestration-dynamic-rounds.md、手順は `adversarial-verify.md`）。反証の前段に決定的な判定は置いていない
4. verdict を scoring（scoring-guide.md `## 反証レイヤーの verdict 反映`）に渡す。**高 severity は消さず注記**、MAJOR/MINOR のみ取り下げ可（理由は付録に記録）
5. 1 体が複数 verdict を返す（バッチ）。**全 finding_id 分の verdict が揃っているか突合し、欠落は verdict なし扱い**にする（欠落を confirmed とも refuted とも解釈しない）
6. **`severity-inflated` は `axis`（降格の型）まで数えて payload に載せる**（`adversarial_verify.inflated_axes` / GitHub issue #150）。件数だけでは**上流較正の型が的外れなのか、そもそも上流で直せないのか**を切り分けられない

**self-review の `--since` の回（GitHub issue #313）**: `scope` のスキップに入れない（`--focus` か、語彙内の観点が残る `--exclude` が無い限り）。上表のゲートを範囲で絞らず全指摘に当てる — delta の中に限ると、self-review の delta（直前の修正の前から）と feature-dev の G-V ループの delta（ループの起点から ±5 行）が 2 回目以降ずれ、反証を通らない指摘が auto-fix に入る。G-V ループが auto-fix に入れうる指摘が水増しのまま通ると、修正と再レビューが丸ごと 1 回増える

### effort 適応（5.5/5.6 とは別ゲート）

| effort | 反証レイヤー |
|---|---|
| low / medium | スキップ |
| high (default) | 非対称ゾーンのみ起動 |
| xhigh / max | 報告ゾーン全体 + MAJOR まで起動 |

> adaptive(5.5) は high で起動・meta-reviewer(5.6) は xhigh+ のみ。反証レイヤーは「非対称ゾーンを high から狙う」独自ゲートで、5.6 とは起動条件が異なる。

**xhigh / max ゲートと非対称ゾーン論の緊張（据え置きの明示 / GitHub issue #100 補足）**: 本節冒頭は反証対象の設計思想を「詰めると取り下がるのは**不確実だが報告される非対称ゾーン**」と述べているが、xhigh / max のゲートは「報告ゾーン全体 + MAJOR」なので **confidence 95+ の MAJOR / BLOCKER / CRITICAL が全件対象**になる。これは**最も取り下がりにくい層に、直列 wave 1 本（reviewer 以降の wave なので、opus-5-5 の xhigh で実測 5〜50 min・中央値 約 20 min。旧母集団では 14〜34 min / orchestration-measurement.md `## 15`）を使う**ことを意味し、非対称ゾーン論からはみ出す。実測例: 52 分のレビューで最終的に残った反証対象が MAJOR 3 件（conf 95 / 99 / 100）だけという構成になった。

それでも据え置くのは、xhigh / max が**明示 escalation**（「小さな diff を深く読む」の意思表示）であり、この帯で偽陽性を 1 件通すコストが wave 1 本より大きいと判断しているため。ただし**この緊張とコストは記録しておく** — 壁時計を縮める必要が出たとき、xhigh の反証ゲートを「非対称ゾーン + BLOCKER/CRITICAL 95+」に狭める（MAJOR 95+ を外す）のが最初の候補になる。判断は `adversarial_verify` の `refuted` 内訳（95+ MAJOR の取り下げ実績）が貯まってから行う。

### userConfig による無効化

- `enable_adversarial_verify: false` → 反証レイヤーを強制スキップ（デフォルト true）。誤却下が多い・コストを抑えたい場合に false

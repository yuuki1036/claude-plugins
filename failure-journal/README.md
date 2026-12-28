# failure-journal

再発する失敗パターンを検出し、規約（AGENTS.md/CLAUDE.md）・hook・skill へ還流するための Claude Code プラグイン。

## 責務

このプラグインの責務は **「セッション振り返り」ではなく「再発する失敗パターンの検出と規約還流」** です。

1. **セッション中**: SessionStart hook が注入する自己申告ルールにより、Claude が自己訂正した瞬間に `candidates.jsonl` へ候補を 1 行 append する（人間の操作不要）。人間が気づいた失敗は従来どおり `/log-failure` で journal に直接 append する
2. 一定期間後に `/retro` で candidates を**承認レビューして journal に昇格**し、閾値超え（直近 30 日 × 3 回以上）のパターンを抽出する。閾値の分子は**最後の還流日以降の発生**で、既に手を打った発生は数えない（分母と除外件数は併記する）
3. 抽出したパターンごとに「AGENTS.md/CLAUDE.md・hook・skill のどれに反映すべきか」と「既存ガードレールでカバーできていない理由」を提案する
4. 同じ `/retro` で、Claude Code の auto memory に溜まった feedback（人が直した内容）を読み、規約・事後条件・hook への昇格候補として並べる。見せた feedback は台帳（`memory-reviews.jsonl`）に残し、memory の本文を直さない限り次の retro では出さない。memory のファイルは書き換えない

candidates 方式を採る理由: 失敗の大半は Claude の自己訂正で人間の目に触れず、手動起票では拾えないためです（実測の起票率 ≒2.5%）。「retro 時に過去の transcript を掘る」のではなく、**検知できる唯一の主体（Claude 自身）に検知した瞬間書かせる**ことで、transcript の 30 日消滅・grep precision 35%・却下候補の再浮上という旧サルベージ設計の制約を回避します。transcript サルベージは候補が無い期間のフォールバック（Phase 0.6）として残ります。

> 開発環境での実測では、記録に値する失敗が約 40 件発生した期間に journal 起票は 1 件でした。ただしこれは単一環境（1 ユーザー・日本語セッション主体）の値で、対象 9 プロジェクトのうち 8 は log-failure を未運用だったため、「導線の弱さ」と「未運用」が合算されています。測定条件は `skills/retro/references/transcript-salvage.md` を参照してください。

判断軸を **「同じ状況で再発しうるか」の単一基準** に絞ることで、「これは記録すべきか」で迷わない設計にしています。

## `issue-workflow:retrospective` との違い

| | failure-journal | issue-workflow:retrospective |
|---|---|---|
| 責務 | 再発する失敗の **機械集計と規約還流** | **主観的なセッション振り返り**・見積もり精度分析 |
| データ | fingerprint (tag) ベースの JSON Lines | セッション単位の定性的な振り返り |
| 強制力 | 30 日 × 3 回で必ず還流提案が出る | 人の内省に依存 |

両者は責務が異なるため **並行 install 可能** です。個人開発者は retrospective のみ、チーム開発は両方、と install スコープを選べます。本プラグインは他プラグインに依存せず独立して動作します。

## コマンド

| コマンド | 説明 |
|---|---|
| `/log-failure [現象]` | 再発しうる失敗を journal に append。tag を規約検証し、`failure:logged` event を publish。このコマンドを入力したときだけ起動する |
| `/retro [日数] [--salvage] [--no-salvage] [--no-memory]` | candidates を承認レビューして journal に昇格し、集計・閾値超え抽出・還流提案を出力。候補 0 件なら transcript サルベージにフォールバック（`--salvage` で強制実行、`--no-salvage` で禁止）。memory の feedback も昇格候補として並べる（`--no-memory` でスキップ） |

## journal の保存と運用

- 保存先: `.claude/failure-journal/journal.jsonl`（SessionStart hook で自動初期化）
- worktree のセッションの自己申告と `/log-failure` は、メインのチェックアウト側の台帳に書く（GitHub issue #751）。worktree の側に書いた行は、worktree を消すと失われる。メイン側を特定できない構成（bare repo と worktree だけ・`--separate-git-dir`）と、hook がメイン側の台帳を開けない環境では、worktree の側に書く。hook は書けても Claude の Bash がメイン側に書けない環境（sandbox など）でも、自己申告は worktree の側に書くよう注入ルールで案内する。追記先が作業ディレクトリの外になるので、権限モードによっては確認が出る。断ると、その候補は残らない。`--separate-git-dir` でも git dir の名前が `.git` だと通常のチェックアウトと見分けられず、git dir の親に台帳を作る（この構成の worktree では使わない）
- worktree で `/retro` を回すと、メインのチェックアウト側の台帳を集計する（メイン側に記録が無く、worktree 側にあれば、worktree 側を読む）。読まなかった台帳の行は集計に入らず、それがメイン側なら候補の催促も消えない。worktree の側に残った行（以前の版が書いた行と、メイン側に書けない環境で書いた行）は、メイン側へ自動では移らない。hook がメイン側の台帳を開ける環境では、催促の件数にも入らない。メイン側・今の dir・今の作業ツリーの根のうち、読まなかった側にしか無い行があれば警告を出す（ほかの worktree の台帳は見ない）。`--separate-git-dir` の repo の worktree ではメイン側を特定できないので、警告を出して worktree 側を読む。git dir の名前が `.git` なら見分けられず、警告も出ない
- 形式: JSON Lines、**append-only**（既存行の編集・削除は禁止）
- スキーマ:
  ```json
  {"timestamp":"2026-05-29T12:00:00Z","tag":"spec-skipped-without-rationale","phenomenon":"...","context":{}}
  ```

### 還流の実施記録（remediations.jsonl）

閾値超え tag に対して**実際に打った手**を `.claude/failure-journal/remediations.jsonl` に append-only で記録します。`/retro` の閾値判定はこの記録より後の発生だけを分子に取ります。

```json
{"timestamp":"2026-08-28T00:00:00Z","tag":"spec-skipped-without-rationale","target":"convention","ref":"ac8214d"}
```

記録が無ければ「還流ゼロ」として従来どおり集計されるので、導入は任意です。

- **実施していない還流を書かない**: この記録より前の発生は分子から外れるため、提案しただけ・着手しただけで書くと再発を見逃します。書くのは還流が landed した後です
- **「還流後 0 件」と「鳴らない」は別物**: 還流していない tag の 0 件は無情報ですが、還流後の 0 件は対策が効いている可能性の観測なので、レポートでは別の節に出します

なぜ要るか: 記録が無いと、対策を打った後も 30 日窓を抜けるまで同じ tag が鳴り続け、次の retro が**既に入れた対策とほぼ同じ手を再提案**します（実測で起票直前まで進んだ / GitHub issue #193）。

### umbrella tag の分割宣言（splits.jsonl）

1 つの tag が複数の失敗型を束ねていると分かったとき、その分割を `.claude/failure-journal/splits.jsonl` に append-only で宣言します。`/log-failure` は起票のたびにこの宣言を照会し、該当するサブ tag へ寄せます。

```json
{"declared_at":"2026-08-31T00:00:00Z","umbrella":"claimed-fact-without-source","sub_tags":[{"tag":"stale-record-read-as-current","mechanism":"記録から現在値を断定"}]}
```

なぜ要るか: 分割を doc の表に書くだけでは**起票側に降りません**。Phase 2 が寄せ先候補として見るのは「journal に実在する tag」だけで、宣言直後のサブ tag は 0 件だから構造的に候補にならず、次の発生もまた umbrella に寄ります（実測 / GitHub issue #195）。

- **`mechanism` は必須**: 起票側が読むのはこの 1 行だけです
- **`declared_at` は遡って書かない**: 宣言前の umbrella 起票は append-only の規約どおり正しいので、遡ると「分割が降りていない」の誤検出になります
- **還流ではないので `remediations.jsonl` には書かない**: 分割で分子が動くと、対策を打っていないのにアラームが消えます
- `/retro` は宣言後も umbrella へ起票され続けている tag を「分割が降りていない」として報告します（打ち手は新しい規約ではなく起票側の skill）

### gitignore 推奨

`.claude/failure-journal/` は **ディレクトリごと `.gitignore` への追加を推奨** します。journal / candidates の中身を毎セッションで AI に読ませると fingerprint が AI の出力に汚染され、集計が不安定になるためです。commit せずローカルに留めてください。

`.gitignore` 例:

```
.claude/failure-journal/
```

### journal / candidates は retro 実行中のみ Read

journal ディレクトリの中身を **参照してよいのは `/retro` 実行中のみ** という運用ルールを設けています。`/log-failure` は append が主目的で、journal 全体を読む必要はありません（表記揺れ防止のための既存 tag 参照は最小限）。candidates.jsonl も同様に **append はいつでも・Read は retro 中のみ** です。常時 Read すると fingerprint が AI の出力に汚染されるため避けてください。

### 既知の制約

- **sidechain 盲点**: subagent は SessionStart ルールを受けないため候補を書きません（subagent が compaction したときも SessionStart の hook は走りますが、stdin に `agent_id` があれば何も出しません / GitHub issue #486）。多段 agent スキル内の失敗は、オーケストレーターが訂正した時点での候補化に期待する設計です。事実主張の規約（`rules/concrete-value-rule.md`）だけは SubagentStart hook が subagent の文脈にも注入します（GitHub issue #428）。自己申告ルールは注入しないので、subagent が候補を書かない点は変わりません
- **マルチマシン**: candidates / journal はマシンローカルです。プロジェクトを複数マシンで開発する場合、retro は実行マシンの分しか見えません（transcript 依存だった旧設計よりは、ファイルを commit する選択肢が生まれた分だけ改善）

## tag 規約

`tag` は集計の fingerprint です。以下をすべて満たすこと:

- **kebab-case**（小文字 + ハイフン）
- **30 文字以内**
- **固有名詞禁止**（ファイル名・関数名・Issue ID・人名を含めない）
- **現象主体**（「何をしくじったか」を抽象化。例: `spec-skipped-without-rationale`）

規約違反を検出した場合、AI が修正案を提示して rewrite を要求します。

## Event Bus 連携

`/log-failure` は append 成功後、Event Bus 規約に従って `failure:logged` event を publish します（payload は tag のみ）。

```jsonl
{"ts":"2026-05-29T12:00:00Z","plugin":"failure-journal","event":"failure:logged","payload":{"tag":"spec-skipped-without-rationale"}}
```

これにより、plugin-feedback / issue-workflow などが subscribe して Issue 自動起票するエコシステムを組めます（subscriber は `event_bus_tail "failure:logged"` で読み出し、自前で dedup する）。

## 還流先の判断

`/retro` は CLAUDE.md の「ルール配置の意思決定（決定的 hook > LLM 判定）」に準拠して還流先を提案します:

- 決定的検証で判定可能（文字列・ファイル存在・diff・exit code） → **hook**（遵守率 100%）
- 文脈判断・自然言語理解が必要 → **skill / agent**
- 恒常的に参照したい規約・背景 → **AGENTS.md / CLAUDE.md**

実際の編集は本プラグインの責務外で、提案までを担います。

## 依存

- `jq`（event bus / 集計で使用。safe-hook.sh が前提とする ambient 依存）
- `bash` / `date`（macOS BSD / Linux GNU 両対応）

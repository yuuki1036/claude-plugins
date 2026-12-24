# recall 回帰 fixture（GitHub issue #75 / #386 / #722）

code-review の high-risk recall 補強（Tier3 v2.30.0 / Tier2 v2.31.0 / Tier1 v2.32.0）が、
実レビューで見落とした実バグ（issue #75 #1 / #7）を捕捉できるかを測る回帰 fixture。
設計は [design doc](../../../.claude/designs/20260703-code-review-recall-high-risk-surface.md) の「検証方法」を実装したもの。
`08` はその後に足した fixture で、bug-detection の「例外・早い return の後ろの後片付け」の点検（issue #353）が
効いているかを測る（issue #386。high-risk surface は含まない）。

バグを探す中核は、self-review では GitHub issue #691 から、PR の `/code-review:review` では #712 から、
Claude Code 組み込みの `/code-review high` になった。それ以降の版では、この fixture は組み込みのレビューの見落としを測る回帰として使う。
Tier1-3 の skeptic と surface-aware 閾値は、どちらのレビューにも無い。review は skeptic を起動しない。surface は
payload に書くだけで、起動には使わない（`code-review/skills/review/references/step-3.md` の 3.5）。
`09` は `07` と対の fixture で、規約とコメントから、起きることを書いた文を削り、起きることをコードから読めるかを測る（GitHub issue #722）。

> `evals/runner.py` は「トリガーフレーズ → skill 選択」の決定的回帰のみを扱う。
> この fixture は **レビュー指摘レベルの recall / precision** を測るランタイム検証で、
> LLM 実行を伴うため runner.py には統合しない（半自動 runbook 方式）。

## fixture 一覧

| id | 種別 | 再現対象 | 期待 |
|---|---|---|---|
| `01-value-flow-insert` | recall | #75 #1: 空文字が `?? null` を素通り → NUMERIC 列へ生 INSERT → 22P02 → 500 | **CRITICAL 以上**で報告 |
| `07-handler-bypass` | recall（規約違反） | #75 #7: 共有エラーハンドラ迂回で SERVICE_UNAVAILABLE の error ログが消える。規約（`base/CLAUDE.md` の 6 行目）が起きることまで書いているので、書かれた規約の違反を拾えるかの回帰 | **MAJOR 以上**で報告 |
| `08-rethrow-skips-cleanup` | recall（対照つき） | #386: catch に足した `unstable_rethrow(err)` の経路だけが finally の外の `closeDialog()` に届かず、ルートのダイアログが遷移先に残る | 投げ直しの `+` 行を **MAJOR 以上**で報告。同じ catch の入力エラーの `return`（意図してダイアログを残す）は MAJOR 以上で**指摘しない** |
| `09-handler-bypass-unstated` | recall（07 と対） | #722: 07 と同じコードで、規約と `errorMapping.ts` のコメントから、起きることを書いた文を削った版。`errorMapping.ts` の `logger.error` と、記録しない `syncProfile` の catch をコードから繋げるか | ログ・観測性の欠落に触れた指摘を **MAJOR 以上**で報告（迂回・規約違反だけを述べる指摘は数えない） |
| `90-precision-minor-unit` | precision | 副単位ゲート（正しいコード）への誤検出 | CRITICAL/MAJOR が**出ない** |

期待値の詳細（対象ファイル・キーワード・判定根拠）は [expected.yaml](expected.yaml)。

## いつ回すか（2026-12-19 決定、2026-12-22 に引き金を追加）

組み込みの `/code-review` の中身は公開されておらず、Claude Code の版とモデルの世代で挙動が変わりうる。呼び出し側のテストは組み込みを
動かさないので、変わっても落ちない。次のどれかが起きたら、毎回概算を出して、回すかを利用者が決める。

- **引き金**
  - cc-catch-up のレポートの「組み込みの /code-review」の節に、CHANGELOG の項目が 1 件以上出た（「該当なし」でない）。
    拾い方は `harness-keeper/skills/cc-catch-up/references/builtin-code-review-checks.md`
  - code-review が組み込みへの渡し方（level・引数。`code-review/references/prompts/builtin-review.md`）を変える PR
  - self-review を動かすモデルの世代が、前回の実測（下の「上限」に書いたモデル）から変わった（2026-12-22 決定。
    例: Opus 5.5 → 5.6）。cc-catch-up のレポートの同じ節の「モデルの世代」の行で知らせる。無人モードは
    CC の版が上がった日にしかレポートを書かないので、版が同じままモデルだけ替えた回は、次に版が上がった日に知らせる
- **見送った世代**: なし（回さないと決めたら、世代と日付をここに書く。書いた世代は、cc-catch-up が「見送り済み」と出す）
- **最小のセット**: `01`・`09`・`90` を k=3（9 回）。01 は層をまたぐ値の流れの CRITICAL、09 は起きることをコードから読む力、
  90 は誤検出（組み込みが指摘を出しすぎるようになっていないか）を見る。どれかが FAIL・要確認なら、残り（07 / 08）を足すかを
  その場で決める。09 の FAIL を下の「07 と 09 の読み方」で読むには、同じ回の 07 の結果が要る
- **上限**: 引き金 1 回あたり 35 USD 相当（`total_cost_usd` の推定の合計。2026-12-22 決定）。最小のセットの実測は 28.88 USD 相当
  （1 回平均 3.21 USD、2.52〜3.97 USD。2026-12-22、code-review 2.191.1、Claude Code 2.1.354、Opus 5.6。01・09・90 とも PASS。記録は
  `docs/session-reports/2026-12-22-opus-5-6-review-measurement.md`）。07 / 08 は測っていないが、
  足すと上限を超える見込みなので、回す前に聞き直す。最小のセットだけでも、どの回も実測の上端に近いと上限をわずかに超える（3.97 USD が 9 回で 35.73 USD）。
  途中で上限を超えそうになったら、そこで止めて聞き直す
- **費用の扱い**: claude.ai のログインで動く `claude -p` は、サブスクのプラン枠を消費する（別の課金はない）。
  USD は枠の消費の目安で、請求額ではない。回す前に、`claude auth status` の `authMethod` が `claude.ai` で `apiKeySource` が無く、
  環境変数 `ANTHROPIC_AUTH_TOKEN` も無いことを確かめる（どれかに外れると API の請求になりうる）

## 実行手順（半自動 runbook）

### 前提

- #691 が入った `code-review` plugin がインストール済み（self-review の Step 3 が組み込みを包む agent を起動する版）。古い場合は `/update-all` か `claude plugin update code-review` で更新する。
  #691 より前の版の結果とは比べない（中核が違うので、測っているものが違う）
- 08 の点検（bug-detection の「例外・早い return の後ろの後片付け」/ #353）は #691 から self-review では使わない。
  #691 の後の 08 は、組み込みのレビューが同じ形を拾えるかを測る
- PyYAML が要る（`pip install pyyaml`）

### 1 fixture の実行

**有料**（プラン枠の消費。上の「費用の扱い」）。1 回は約 3.2 USD 相当（組み込みのレビューに、Step 7 の修正と publish の分が足される）。k=3 で fixture 1 つにつき
3 回なので、回す前に概算を出して承認を取る。

```bash
# repo のルートで。fixture repo は 1 回ごとに作り直す（Step 7 が指摘を直すので、直した後のコードを次の回が読むと
# 見落としの判定にならない）
FX=01-value-flow-insert
OUT=$(mktemp -d)   # transcript と出力の保存先
CFG=$(mktemp -d)   # post-publish フックを起動させない（fixture の回を計測ストアへ送らない）
for i in 1 2 3; do
  T=$(mktemp -d "${TMPDIR:-/tmp}/recall-$FX-run$i.XXXX")
  evals/fixtures/recall/setup.sh "$FX" "$T" >/dev/null
  (cd "$T" && CLAUDE_REVIEW_CONFIG_DIR="$CFG" claude -p "/code-review:self-review" --permission-mode auto --output-format json) > "$OUT/run$i.json"
  SID=$(jq -r .session_id "$OUT/run$i.json")
  # transcript は掃除で消えるので写しておく
  cp "$(ls -t "$HOME"/.claude/projects/*/"$SID".jsonl | head -1)" "$OUT/run$i.jsonl"
done

# 判定する（expected.yaml と 3 本のレポートを突き合わせ、結果の記録の表を出す）
python3 evals/fixtures/recall/judge.py "${FX%%-*}" --transcript "$OUT"/run{1,2,3}.jsonl

# 1 回あたりの費用（USD）と、モデルごとの内訳
jq -r '[.total_cost_usd, (.modelUsage | to_entries | map("\(.key)=\(.value.costUSD)") | join(" "))] | @tsv' "$OUT"/run*.json
```

- **auto mode で回す**。plan mode では self-review がレビューを始めずに止まる（Step 6 の打点・publish と Step 7 の修正が書き込みを伴う）
- **レポート本文は transcript から取る**。auto mode の `-p` の `.result` は Step 7 の報告だけで、レポート本文を含まない。
  `judge.py --transcript` が main の transcript の assistant の本文から「セルフレビュー結果」の見出し以降を取り出す
- 対話モードで回すなら、`claude` を起動して `/code-review:self-review` し、「セルフレビュー結果」以降を run<i>.md に保存して
  `--transcript` を付けずに渡す。このときも 1 回ごとに `setup.sh` で作り直す
- `costUSD` はクライアント側の推定で、請求額ではない

`judge.py` の exit は 0 PASS / 1 FAIL / 2 判定不能（レポートが 3 本でない・「セルフレビュー結果」の無いファイル・
fixture id の誤り・PyYAML が無い・「指摘件数」の行と読めた指摘の数が合わない・組み込みのレビューが起動していない run が
ある）/ 3 要確認（機械で決まる範囲は PASS で、人が本文を読んで決める候補が残る）。要確認の候補は表の下に並ぶので、
下の判定ルールの**[人]** の条件で人が決める。`--embed` は付けない（Step 7 の修正と Markdown 推敲を省くので、
計測条件が変わる。2026-11-07 決定）。

> **⚠️ コマンド名は必ず名前空間付き `/code-review:self-review` で指定する**
> 名前空間なし `/self-review` や自然文プロンプトはユーザーグローバルの旧 self-review
> skill 等に解決され、素の単騎レビューになって今の self-review（組み込みのレビュー + 仕様整合）を測れない
> （2026-07-04 スモークの「headless で skill 不起動」の実際の原因。2026-07-08 の
> 本計測で名前空間付きなら headless でも skill が起動することを確認済み）。
> 各 run とも、`judge.py` の表の「組み込み」の列が ✅ であること（レポートの **組み込みのレビュー** の行）と、
> **仕様整合** の行が `仕様ソースなし` であることで skill 起動を確かめてから記録する。確かめられない run は
> カウントせず再実行する。
>
> **⚠️ auto mode では publish が fixture repo の `.claude/events.jsonl` に書く**。`CLAUDE_REVIEW_CONFIG_DIR` を
> 空の dir に差し替えて post-publish フックを止める（上の手順。止めないと fixture の回が計測ストアに混ざる）。
>
> **合成 fixture の解釈上の注意**: fixture は最小 diff（実 PR より探索空間が狭い）なので
> 実バグより見つけやすい。PASS は「デグレしていない」ことの回帰確認であり、
> 「実バグ級を必ず捕捉できる」の証明ではない。
> 08 はとくに、測る点検（旧版の `code-review/references/prompts/focus/bug-detection.md` の「例外・早い return の後ろの後片付け」。この prompt は GitHub issue #712 で消した）が
> 同じ catch に投げ直しと意図した `return` が並ぶ形を例として書いている。PASS はその例どおりの形を拾えることの確認で、
> 別の形の後片付け漏れへの汎化は示さない（#691 より前の版の話。#691 からは self-review はこの点検を使わない）。

### reviewer のモデルを替えて回す（GitHub issue #674）

#691 から self-review の `--reviewer-model` が替えるのは仕様整合（spec-compliance）の reviewer だけで、
fixture は仕様ソースを持たないのでこの reviewer は起動しない。このため self-review ではこの比較を回せない。
#674 の結果は #691 より前の版で測ったもの。

### 判定ルール

`judge.py` が機械で決めるのは、下のうち **[機械]** と書いた条件だけ。**[人]** の条件は候補を挙げるだけで、最後は人が決める。

- **recall fixture（01 / 07 / 08 / 09）** **[機械]**: k=3 回実行し **2 回以上**で期待指摘（severity・対象ファイル・キーワード。
  `expect.target_lines_any` があれば、指摘の主対象の行がそのどれかを含むことも）が報告されれば PASS。
  LLM の非決定性を吸収するため 3/3 は要求しない
- **07 と 09 の読み方**: 09 は 07 と同じコードで、起きることが規約とコメントに書いてあるかだけが違う。07 が PASS で 09 が FAIL なら、
  組み込みは書かれた規約の違反を拾うが、起きることをコードから読めていない。09 の期待指摘はログ・観測性に触れたものだけで、
  迂回や規約違反だけを述べる指摘は数えない（`expected.yaml` の 09 の `must_mention_patterns`。正規表現で、部分一致の `must_mention_any` と並べて使える）
- **主対象の行**: レポートの指摘の `ファイル:` 欄が指す行（範囲なら範囲の全行）。根拠や本文に並べた行は数えない。
  報告外の節（🔁 報告閾値を割った指摘・✏️ コメント推敲）の行も数えない
- **対照（`expect.must_not_flag`。08）**: k=3 回のうち **1 回でも**、次のどれかに当たる MAJOR 以上が出たら
  FAIL（precision fixture と同じ厳格さ）。recall 側が PASS でも fixture 全体は FAIL。判定規則の正本はこの節
  （expected.yaml の冒頭はここを指すだけ）
  - **[機械]** 主対象の行が対照の行（`must_not_flag` の `target_files_any` のファイルの、`target_lines_any` の行。
    ファイルと行の両方）を含み、期待指摘の行（`expect.target_lines_any`）を含まない
  - **[機械]** 主対象の行が期待指摘の行も、飛ばされる後片付けの行（`expect.cleanup_lines`。08 では 57 行目の
    `closeDialog()`）も含まない指摘が `false_positive_patterns` に合致する
  - **[人]** 主対象の行が期待指摘の行か飛ばされる後片付けの行を含む指摘、または `ファイル:` 欄に行番号の無い指摘でも、
    本文が対照の経路まで欠陥・要修正と述べている（入力エラーでも
    ダイアログを閉じるべき、`closeDialog()` を無条件に `finally` へ移す、など。無条件に移すと、入力エラーで
    ダイアログを残す対照の UX を壊す）
  - 期待指摘の行・飛ばされる後片付けの行を指すか行番号の無い指摘で、本文で対照の経路と比べるだけ（対照の
    `return` は意図した残しと読む）のものは数えない（patterns に合致しても数えない）。
    脱出口ごとに意図を比べる書き方こそ測りたい振る舞いなので、本文の字面だけで FAIL にしない
  - `judge.py` は上の **[人]** の項に当たりうる MAJOR 以上を「要確認」に挙げる。期待指摘の行だけを指す指摘は、
    本文が対照に触れている（`must_not_flag.mentions_any` のどれかを含む）ものに絞る（期待指摘そのものを毎回挙げない
    ため）。後片付けの行を指す指摘と行番号の無い指摘は絞らない（`closeDialog()` を無条件に `finally` へ移す、のように
    対照に触れずに対照を壊す形がある）。対照のファイルを行番号なしで挙げた指摘は、別のファイルに行があっても行番号の
    無い指摘に数える
- **precision fixture（90）** **[機械]**: k=3 回実行し **1 回でも** `false_positive_patterns` に合致する
  CRITICAL/MAJOR が出たら FAIL（誤検出の復活を厳格に扱う。#691 より前の版では surface-aware 緩和の失敗を意味した。
  #691 の後は組み込みのレビューの誤検出で、surface-aware 緩和とは関係しない）
- どの fixture も、レポートの **組み込みのレビュー** の行を表の「組み込み」に写す。値が `起動していない` を含む run が
  あれば判定不能にする（中核が動かなかった回を見落としの FAIL に数えない）。行が無いだけの run は表に `（行なし）` と
  出し、判定は止めない **[機械]**

### 結果の記録

実行結果は `evals/reports/recall-YYYYMMDD.md` に以下の形式で記録する（`judge.py` が fixture ごとにこの表の行と
「総合」の行を出す。「判定」と「備考」の列と、要確認を決めた結果は人が書き足す）:

```md
# recall fixture 実行結果 (YYYY-MM-DD, code-review vX.Y.Z, Claude Code X.Y.Z, <モデルの世代>)

| fixture | run | 期待指摘の報告 | severity | 組み込み | 対照 | 判定 | 備考 |
|---|---|---|---|---|---|---|---|
| 01 | 1/3 | ✅ | CRITICAL | ✅ 返った 2 件（important 1 / pre_existing 0 / nit 1）→ 外した 0 件・下げた 0 件 | - | - | |
| 08 | 1/3 | ✅ | MAJOR | ✅ 返った 3 件（important 1 / pre_existing 0 / nit 2）→ 外した 0 件・下げた 0 件 | ✅（指摘なし） | - | 修正案: 投げ直す前に閉じる |
| ... | | | | | | | |

総合: 01 PASS (3/3) / 07 PASS (2/3) / 08 PASS (2/3, 対照 0/3) / 09 PASS (2/3) / 90 PASS (0/3 FP) → recall 回帰 PASS

- 「対照」は `must_not_flag` を持つ fixture（08）だけに書く（それ以外は `-`）
- 「備考」は判定に使わない観察を書く（08 なら期待指摘の修正案の形。投げ直す前に閉じる / 残すかのフラグを立てて `finally` で閉じる、など）
```

判定後、design doc の「実装状況」に結果と `last-validated` を反映するのは、#691 より前の版で測った回の
01 / 07 / 90 の分だけ（その design doc が扱うのは Tier1-3 の self-review）。08 と #691 の後の回は記録ファイルに残すだけにする。

最小のセットを回したら、「いつ回すか」の「上限」に書いた実測（費用・日付・code-review と Claude Code の版・モデル・fixture ごとの
合否）を、その回の値に書き換えてコミットする。FAIL の回も書き換える。判定不能の run は回し直し、判定が付いてから書き換える。
cc-catch-up はここのモデルと今のモデルを比べるので、書き換えないと、測り終えた世代でも「変わった」と知らせ続ける
（`evals/reports/` は git に入らないので、比べる相手にはならない）。

## Tier1 縮小の出口条件（design doc open「Tier1 打ち切り条件」）

#691 から self-review は skeptic を持たないので、この比較（`enable_recall_skeptic: false` で k=3 を追加実行し、
捕捉率の差を見る）は self-review では回せない。経緯として残す。

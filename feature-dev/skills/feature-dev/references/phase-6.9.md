<!-- 正本依存（SSoT pin）。Phase 6 Step 4 の「範囲の行が無ければ旧版」と Phase 6.9 の `--since` / `--prior-findings` の渡し方は、code-review の self-review の Step 6（`skills/self-review/references/step-6.md`）「6. レポート出力」の範囲の行と prior-fixes-guide.md「4.」の形を要約したもの。正本が変わったら Step 4 と 6.9 を確認して pin を打ち直す -->
<!-- SSOT: code-review/skills/self-review/references/step-6.md#6 @1ed653ab -->
<!-- SSOT: code-review/references/prior-fixes-guide.md#4 @49ea99e9 -->
<!-- 正本依存（SSoT pin）。`--since` / `--prior-findings` の効き方（delta を主に見る・前回の対象を戻す・組み込みの target を delta のパスと前回の対象のファイルにする）と、delta が未追跡を含まないことは、self-review の Step 1（`skills/self-review/references/step-1.md`）「1.」が正本。正本が変わったら Step 3.2 / Step 4 / 6.9 / Phase 7 の未追跡の扱いを確認して pin を打ち直す -->
<!-- SSOT: code-review/skills/self-review/references/step-1.md#1 @c4991b8f -->
<!-- 正本依存（SSoT pin）。Phase 6.9 の進み先の決め方は code-review の review-guide-format.md「回し直すかの判断」の `あり` の条件 3 を要約したもの（条件 1・2 は check / diff の出力で満たされる）。正本が変わったら Phase 6.9 を確認して pin を打ち直す -->
<!-- SSOT: code-review/references/review-guide-format.md#回し直すかの判断 @675a4dde -->
## Phase 6.9: レビュー後の変更の確認

**Goal**: Phase 6 の self-review の後に入った変更を、未レビューのまま締めない（GitHub issue #276）。G-V ループが再レビューするのは auto-fix の対象だけで、ユーザーの判断で入れた修正・Phase 6 Step 4 の一括修正（ループの対象外の指摘 / GitHub issue #658）・Phase 6.7 のコメント適用・別のセッションで決めたことの反映は通らない。仕様書のように節をまたいで同じ規則を参照する変更では、1 か所の修正が別の節との食い違いを作りやすい。

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-snapshot.sh" check
```

- `changed_files=0` → 何もせず Phase 7 へ
- `changed_files` が 1 以上 → `bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-snapshot.sh" diff` で変わった中身を読み、下のどれに進むかを**利用者に聞かずに決める**（GitHub issue #304 / #824。利用者がこの会話で指示していればそれに従う）。変更がどれも実行時の挙動を変えない（名前・コメント・説明の文書・手順書の言い回し、テストの追加や変更（アサーションの削除・緩和と、テストの削除・skip は当たらない）、中身を変えないブロックの移動。Phase 6.7 のコメント適用はこれに当たる）か、変わったファイルがすべて未追跡（`untracked_files` が `changed_files` と同じ。self-review の diff は未追跡を含まないので、回しても見る対象が無い）なら「静的オラクルだけ回す」に進む。コードの分岐・状態・入出力の契約（引数・戻り値・出力の形式）か、Claude が従う手順書（SKILL.md・references など）の動き（規約の規則も数える）を足した・変えたものか、テストを弱めた変更（アサーションの削除・緩和、テストの削除・skip）が 1 つでもあれば「self-review をもう一度回す」に進む（どちらか迷う変更もこちら）。差があるだけでは self-review に進まない — 挙動を変えない変更に回し直しても、前回と同じ閾値未満の候補が並び直すだけになる。例外は Phase 6 で組み込みのレビューが失敗したまま進み、この Phase の回し直しでまだ組み込みのレビューが通っていない回（Phase 6 Step 4 の 0. で控えた回）。この回は差の中身によらず「self-review をもう一度回す」に進み、回すときは `--since` / `--prior-findings` を付けずに diff 全体を見直させる（付けると、組み込みが見ていない Phase 6 までの差分が delta の外に残る）。回し直しの上限はこの回も同じ。回し直しで組み込みのレビューが通った（`missing_coverage` に `builtin-review` が無い）後は、通常の判定と `--since` / `--prior-findings` に戻る。この Phase で self-review を回し直した回数（最初は 0）が上限以上なら、中身によらず「静的オラクルだけ回す」に進み、理由に「回し直しの上限（<上限> 回）に達した」と書く（GitHub issue #446）。上限は G-V ループの `max_iterations` と同じ値で、`references/review-loop.md` の Step 3.1 の表から、起動したときに控えた実行時の effort で引く（上限が 0 の effort では、最初の `check` から「静的オラクルだけ回す」に進む）。変わったファイルと行数（`check` の `<追加>\t<削除>\t<path>` 行）と、決めた結果と理由を 1 行で示して進む:
  - 「self-review をもう一度回す」— 上の例外の回は `prior-findings` を書かず、`--since` / `--prior-findings` のどちらも付けずに回す。それ以外の回は先に前回の対象を書く: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gv-loop.py" prior-findings` に、Step 4 の 5. で直すと決めた指摘と 6. で直した指摘の FINDINGS_JSON を stdin で渡す（無ければ空）。2 回目以降の回し直しでは、それまでの回し直しで直すと決めた指摘と直した指摘も足し、古い回から順に並べる（`prior-findings` は呼ぶたびにファイルを書き直すので、前の回の分は足さないと消える。self-review は 50 件を超えると前から捨てるので、直近の回し直しの分を最後に置く）。前の回の分からは、後の回と同じ fingerprint（`file:line:focus`）の行を除いてから並べる（gv-loop は同じ fingerprint を最初に出た位置に 1 つだけ残すので、除かないと直近の回の指摘が前の位置に残り、先に捨てられる）。行番号の無い指摘（`file:0:focus`）は要旨も同じときだけ除く（要旨が空なら除かない。gv-loop は行の無い指摘を要旨まで比べて残す / GitHub issue #703）。今回の run で Step 3 が走った回だけ `--with-loop` を付ける（ループの deferred / remaining を gv-loop が足す。Step 3 が走らなかった回の状態は前の run のもの）。exit 2 は `unavailable` と同じ扱いにする。出力の `prior_findings=` で引数を決め、Phase 6 Step 2 の引数に足して回す（記録の後の変更を主に見る / GitHub issue #313）:
    - `<path>` → `--since=<check が出した snapshot>` と `--prior-findings=<path>`
    - `none`（前回の対象が無い）→ `--since=<snapshot>` だけ
    - `unavailable`（書けなかった）→ どちらも付けない（前回の対象なしに delta だけを見ると、修正が対象の行に触れなかった回に、直っていない指摘を誰も見ない）

    self-review が終わったらすぐ `save` で記録し直し（この後の修正を次の `check` が差として拾うように）、回し直した回数を 1 足す。self-review が失敗した回（Step 6 の定型レポートが出なかった）は `save` しない — 記録し直すと、レビューを通っていない差が次の `check` から消える。warning を出して回数だけ 1 足し、直すものは無いので、もう一度 `check` してこの判断に戻る。組み込みのレビューだけが失敗した回（FINDINGS_JSON の `missing_coverage` に `builtin-review`。総合判定は Needs work）も `save` せず、回数だけ 1 足す（差を未レビューのまま次の `check` に残す）。仕様整合の指摘が出ていれば下と同じに直してから `check` に戻る（上限に達していれば上のとおり「静的オラクルだけ回す」に進む。失敗が続いても回数で止まる）。指摘は Step 4 と同じに扱って直し、もう一度 `check` する。回し直しは G-V ループを回さないので、4. は「Step 3 が skip」の分岐に従い（ループの対象の帯は提示してユーザー判断。組み込みのレビューの失敗に対する `builtin-failed` の選択肢は当てない — 上のとおり回数を足して `check` に戻る）、それ以外は 6. の一括修正で直す（直した件数と見送りは Phase 7 の `一括修正:` の行に足す）。レポートに `## コメント推敲提案` があれば、指摘を直した後・次の `check` の前に、Phase 6.7 の「ブロックがある」回と同じ手順で適用する（回し直しは `--embed` で呼ぶので、self-review の Step 7 はコメント推敲を適用しない。適用件数は Phase 7 の「コメント精査」の行に足す）。ブロックが無い回は、指摘を直した後・次の `check` の前に、Phase 6.7 の「ブロックが無い」回と同じく `--embed` 単独で呼ぶ（comment-polish は未コミットの変更も読むので、回し直しの修正で足したコメントも対象に入る / GitHub issue #670。適用件数は同じ行に足す）。ブロックは修正の前の差から作られるので、適用した回は、回し直しの指摘への修正で足したコメントが入らない。Phase 7 の「コメント精査」の行に未精査として残す。回し直しの指摘を直すたびに差分が出るので、上限が無いと収まらない（11 回続いた実例）。上限で外したまま締めた変更は、下の「静的オラクルだけ回す」「回さずに締める」と同じく Phase 7 のサマリに未レビューとして残る
  - 「静的オラクルだけ回す」— Phase 5.3 を同じ手順でもう一度回し、緑なら Phase 7 へ（緑以外なら Phase 5.3 Step 3 の扱い）。Phase 7 のサマリには未レビューとして残し、緑だった回は静的オラクルが緑だったことを添える
  - 「回さずに締める」— 利用者がそう指示した回だけ。Phase 7 のサマリに未レビューとして残す
  - `check` の `untracked_files=` が 1 以上なら、その分は self-review の対象外（self-review の diff は未追跡ファイルを含まない）。どれに進んでも Phase 7 の「レビュー後の変更」に未追跡 N ファイルとして残す。値は最初の `check` のものに、回し直しの後の各 `check` が出した分を足して控える（回し直しの `save` は修正の前に取るので、そこで新しく作ったファイルは次の `check` で未追跡として出る。同じファイルは 1 回だけ数える）
- `snapshot=missing` / `unavailable`（Phase 6 が走らなかった・git の操作に失敗した）→ Phase 7 へ進み、サマリに「レビュー後の変更: 確認できなかった」と出す

**次は Phase 7**（SKILL.md に戻り、その見出しの入口の条件を見る）

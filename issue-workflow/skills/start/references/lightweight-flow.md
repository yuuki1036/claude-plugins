<!-- 正本依存（SSoT pin）。Step 5 の変異テストの分岐（承認の取り方・回し方・結果の 4 区分・前後の git status の突き合わせ）は code-review の review-guide-format.md「変異テストの提案」を要約したもの（プラグイン間依存禁止のため要約で持つ）。Step 3 の `UI_VERIFY_*` の値ごとの分岐は dev-workflow の ui-verify の verify.md の (f) を要約したもの。「対象」と Step 1 の既定は work-mode.md「判断基準」を、Step 1 の戻せない操作の承認と、Issue ファイルに本文が入らない回の扱いは同「決めた後」を、「対象」の「いいえ」の回と Step 6 の聞き直しは同「issue-create から戻った回」を要約したもの。正本が変わったら、変わった方の箇所（Step 5 と「報告」/ Step 3 と「報告」/ 「対象」と Step 1・6）を確認して pin を打ち直す -->
<!-- SSOT: code-review/references/review-guide-format.md#変異テストの提案 @89619304 -->
<!-- 正本依存（SSoT pin）。Step 5 の表示の質問の選択肢（読み合わせの進み方）は code-review の review-guide-format.md「精読の解説」を要約したもの -->
<!-- SSOT: code-review/references/review-guide-format.md#精読の解説 @bda3de4c -->
<!-- SSOT: dev-workflow/skills/ui-verify/references/modes/verify.md#(f) @394bd4b8 -->
<!-- 正本依存（SSoT pin）。Step 7 の push を hook が止めた回の基準は code-review の prior-fixes-guide.md の 5 節を要約したもの。正本が変わったら Step 7 を確認して pin を打ち直す -->
<!-- SSOT: code-review/references/prior-fixes-guide.md#5 @f9ce0dbc -->
<!-- SSOT: issue-workflow/skills/start/references/work-mode.md#issue-create @19e6ea20 -->
<!-- SSOT: issue-workflow/skills/start/references/work-mode.md#判断基準 @04b57a92 -->
<!-- SSOT: issue-workflow/skills/start/references/work-mode.md#決めた後 @c7331b0e -->
<!-- 正本依存（SSoT pin）。Step 6 の、既定ブランチを起点に切り直した回の扱いは branch-setup.md の 2 節を要約したもの。正本が変わったら Step 6 を確認して pin を打ち直す -->
<!-- SSOT: issue-workflow/references/branch-setup.md#2 @600d0e54 -->

# 軽量フロー（feature-dev を使わない一連のワークフロー）

Phase F7 で「軽量フロー」が選ばれたとき（F7 が自動で決めた回を含む）に Read する。8 phase（explorer / architect / spec ゲート）は回さず、
実装 → 検証 → 動作確認 → セルフレビュー → 読み合わせ → 文書整合 → コミット → push → CI 確認 → Issue 更新の一連を最後まで通すことだけを保証する。

## 対象

方針が既に決まっている・影響範囲が読めている変更（bugfix・小〜中規模の機能追加・リファクタ）。
F7 が既定で軽量フローに決めた回（方針の無い小さな変更・調査）も通す。方針は Step 1 で立てる。
進めてみて、設計の phase が要ると分かったら feature-dev を勧め直してよい（1 回だけ。断られたらこのまま進む）。当たるのは、
利用者の判断が要る設計が残っていた・見えていなかったレイヤーへ広がった・調査の結果で設計が要ると確かめられた、など。
複数レイヤーにまたがる・規模が大きい・新しい部品を作るといった、進め方を決めたときに分かっていたことだけを理由には
勧め直さない（聞かずに決めた直後に聞くことになる / GitHub issue #816）。
勧めるのは feature-dev が有効な回（下の「前提」の `FD=1`）だけにする。`FD=0` の回と、この /start の issue-create で
feature-dev に「いいえ」と答えた回は、勧めずに軽量フローのまま進み、
利用者の判断が要る設計は、選択肢とおすすめを示して聞く。
勧め直して feature-dev に変えたら、起動する前に `${CLAUDE_PLUGIN_ROOT}/skills/start/references/work-mode.md` の「記録」で `進め方を変えた` の行を残す。

## 前提: 委譲先プラグインが有効かの判定

他プラグインへの依存は禁止（dormant 設計）。冒頭で 1 回だけ判定し、出力の値を控えて以降の Step で分岐する
（有効なものだけを見る判定。`${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh` が user → project → local の settings の明示値で `1` / `0` を出す。無効化したプラグインは `0`）:

```bash
P="${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh"
echo "DW=$(bash "$P" dev-workflow) CR=$(bash "$P" code-review) FD=$(bash "$P" feature-dev)"
```

## 手順

開始時に TodoWrite で以下 8 Step をタスク化し、進捗を追跡する（各 Step の完了条件を満たすまで次へ進まない）。
Step 5.5（文書整合）は Step 5 のタスクの中で通す。

### Step 1: 実装

**書き始める前に 1 回止まる**（下の「止まらない回」と、「調査の回」の調べ始めを除く）。設計と実装でメインモデルを分ける運用の切り替え点で、軽量フローで実装前に
止まるのはここだけ（feature-dev を回せば Phase 5 の承認がこの役を持つが、軽量フローはそこを通らない）。
次の 3 つを出してターンを終え、返信を待ってから実装する:

- 変更方針: Issue ファイルの計画・タスクに沿って、何をどう変えるか・触るファイルを 2〜3 行で書く（計画が
  無ければここで方針を立てる）。モデルを切り替えると、切り替え先は切り替え前のモデルの思考過程を読めないので、
  実装に要る判断は本文に残す
- 従う規約: 作業リポジトリの規約のうち今回の変更に関わるものを読み、方針がどれに従うかを 1〜2 行で書く（例:
  「実装パターンの文書の Pattern N に従い、ルーターを扱う処理を Hook に、描画を View に分ける」）。読むのは触る
  ファイルの見当が付いた後・方針を書く前。探す先は、触るファイルのディレクトリから repo のルートまでの各階層の
  CLAUDE.md / AGENTS.md と、それらが読むよう求める文書（必読・規約・conventions などと呼ばれる）、CONTRIBUTING、
  各階層の `docs/` の規約の文書、`.claude/rules/`。サブディレクトリの CLAUDE.md は配下のファイルを読むまで会話に
  読み込まれないので、自分で開く。見つからなければ「規約なし（探した先: …）」と探した先を添えて書き、行ごと
  省かない。軽量フローには feature-dev の explorer のような既存パターンの探索が無く、利用者がここで止まったときに
  ずれに気づける手がかりはこの行になる（GitHub issue #340）
- 末尾にこの案内をそのまま添える:

  > 🔀 **モデル切り替えポイント**: 実装を別のモデルで行う場合は、**この返信の前に**アプリのモデル選択で切り替えてください。切り替え先には上の方針と従う規約だけが引き継がれるので、足りない判断があれば返信に書き足してください。このまま進める場合もそのまま返信で構いません。

**止まらない回**（2026-11-28 決定、2026-11-29 に現行世代の Opus に絞った / GitHub issue #588）: 実行中のメインモデルが**現行世代の Opus（またはそれより上位）**で、
かつ effort が `medium` なら、止まらずに進む。変更方針と従う規約の 2 行は上のとおり出し、モデル切り替えの案内は
添えずに、そのまま実装に入る（利用者がずれに気づく手がかりは残す）。effort は Bash の `printenv CLAUDE_EFFORT` で
確かめる（このファイルは Read で読むので、本文に effort の変数を書いても展開されない）。前の世代の Opus・Opus 以外の
モデル・effort が `medium` 以外か空のときは、上のとおり止まる。モデルの世代の見方は Step 4 の停止点と同じ。
F7 が進め方を自動で決めた回の「変えるなら返信で」も、止まらない回は実装の途中か後に受ける（`進め方を覆した` は
どの時点でも残せる。work-mode.md の「記録」）。

返信で（止まらずに進んだ回は実装の途中か後に）進め方を変えるよう言われたら（feature-dev へ・自分で進める へ。実装の後なら残りの Step を止めて移る）、`${CLAUDE_PLUGIN_ROOT}/skills/start/references/work-mode.md` の「記録」で `進め方を覆した`（`work_mode_by: auto` で決めていた回）か `進め方を変えた` の行を残してから移る。

返信を受けたら（止まらない回はそのまま）、方針に沿って実装する。スコープ外の変更を混ぜない。

**方針を Step 1 で新しく立てた回も、止まらない回の条件は同じ**（GitHub issue #816）。立てた方針は上のとおり表示し、変更は
コミットの前の読み合わせ（Step 5）で確かめられる。`CR=0` の回は読み合わせが無いので、方針を新しく立てたなら止まらない回に
当たっても、上の 3 つを出して止まる。

**戻せない操作**（本番データの削除・移行、外部への送信・公開、課金など。ふだんのコミット・push・PR は当たらない）は、止まらない回でも、
実行の直前に操作と対象を示して承認を取る。F7 が聞いていない回（前回の記録で進んだ回・方針を Step 1 で立てた回など）にも、
F7 で進め方を選んでもらった回にも要る（進め方の選択は操作の承認ではない / GitHub issue #816）。

**調査の回**（`type: investigation` / GitHub issue #816）: 実装の代わりに調べる。変更方針には、何をどう調べるかを書く。
調べ始める前は、effort・モデル・`CR` によらず止まらない（まだ何も変えない）。モデル切り替えの案内も添えない。
調べ終えたら、結果と提案を報告し、Issue ファイルに書く（依頼の側が書いてよい欄を限っていて本文が入らない回は、書かずに報告の
「DATA_DIR に未反映」に並べる）。

- 実装まで進めることを Issue か会話が求めている → ブランチ未作成なら `modes/feature-branch.md` の F7「ブランチ未作成のとき」の手順で作り、
  Phase CTX も書く。結果に沿って変更方針と従う規約を出し直し、止まるか進むかをこの Step の
  最初から判定し直す（調べ方を見せただけで、直し方はまだ見せていない）。そのうえで実装して Step 2 へ進む
- 求めていない → 実装に入らない。Issue ファイルのほかに差分が無ければ Step 2〜7 を飛ばし、報告に「調査だけで終わり、差分なし」と
  残して Step 8 へ進む（更新履歴の行は `doc-sync: skipped`。完了なら doc-sync を回し直さずに completed へ移す）。Issue ファイルを git で
  追跡している repo では、Step 8 の更新の後に、その差分だけを Step 6・7 でコミットして push する（ブランチ未作成なら、
  先に上と同じ手順で作る）。このとき git-commit-helper には、Issue ファイルだけの機械的な更新なので self-review の提案（1.5）と
  doc-sync（1.7）は要らないと添えて起動する。調査の記録などほかの差分があれば、ブランチを同じ手順で作ってから Step 2 から順に通す

### Step 2: 検証

プロジェクトの検証手段を特定して実行する。探索順: CLAUDE.md に書かれた検証コマンド → pre-commit hook
（`git config core.hooksPath` / `.git/hooks`）→ CI 定義（`.github/workflows/` 等）のジョブと同じコマンド。
いずれも無ければ変更に対応するテスト・lint を直接実行する。**赤のまま Step 3 へ進まない。**

### Step 3: 動作確認

コミット前に、画面に影響する変更を実機ブラウザで確かめる（GitHub issue #306）。UI に影響するかは ui-verify が
判定する（ここに複製しない）。**Step 5 の読み合わせから戻った回は通らない**。Step 7 で CI が赤くなって Step 2 から
戻った回は通す（ui-verify は未コミットの変更だけを見るので、修正が画面に触れなければ `skipped` で返る）。

- `DW=1`: `Skill` tool で `dev-workflow:ui-verify` を `verify --caller=lightweight-flow` で起動する。Issue や依頼が
  証跡・スクショの添付を求めるときだけ `--screenshot=need` を足す。ui-verify 内の確認（dev server の起動許可・
  ケース表・既存ブラウザの停止）は ui-verify の手順のまま通す（`--caller` は確認を省かない）。応答の最後の
  `UI_VERIFY_RESULT=` の行で分岐する。5 行は ui-verify の結果であってターンの終わりではないので、受けたらターンを終えず、
  同じターンで分岐へ進む（5 行で止まると Step 4 以降が実行されない / GitHub issue #697）:
  - `pass` → Step 4 へ（`UI_VERIFY_UNCOVERED=` が `none` 以外なら報告に残す）
  - `fail` → fail したケース（`UI_VERIFY_REASON=`）を示し、直すか承知で進めるかを利用者に決めてもらう（直す → 修正して
    Step 2 から。承知 → fail したケースを報告に残して Step 4 へ）
  - `skipped` → `UI_VERIFY_REASON=` を報告に残して Step 4 へ
  - `blocked` → `UI_VERIFY_BROWSER=none`（使える基盤が無かった）なら下の `DW=0` の手動手順を、画面に影響する変更として
    通す（ui-verify が判定済みなので判定し直さない）。`UI_VERIFY_BROWSER=unselected`（基盤を選ぶ前に止まった。dev server の
    起動を断られた等）とそれ以外の値は、`UI_VERIFY_REASON=` を報告に残して Step 4 へ（手動確認を頼み直さない）
  - 起動が失敗した・`UI_VERIFY_RESULT=` の行が出ない（`--caller` を知らない旧版の dev-workflow）→ `DW=0` と同じ扱い
- `DW=0`: diff（未追跡の新規ファイルを含む）に画面のファイルがあるかを判断する。あれば dev server の
  起動コマンドと URL を示して手動での確認と返信を頼み、返信が無ければ報告に「動作確認: 手動確認待ち」と残す。
  無ければ skip し、理由を報告に残す

ui-verify を通さずに判断する箇所（上の `DW=0` と「報告」）の画面のファイルは、ui-verify の事前判定が画面の変更と
数えるファイルに揃える: UI の拡張子（`.tsx` / `.vue` / `.css` など）に加え、`components/` `pages/` `app/` `routes/`
`views/` `layouts/` `hooks/` `composables/` `store(s)/` 配下の `.ts` / `.js` / `.mts` / `.mjs`。

### Step 4: セルフレビュー

**self-review の前の停止点**（`CR=1` のときだけ・フロー中 1 回だけ）: 実行中のメインモデルが**現行世代の Opus より前の世代**
（例: Opus 4.8 で実装した）なら、self-review に入る前に止まり、次のメッセージを出してターンを終える。現行世代
（またはそれより上位）なら止まらず、何も出さずに進む。Step 5 の読み合わせから戻った回と、Step 7 で CI が赤くなって
Step 2 から戻った回は止まらない（一度返信を受けた後に同じ案内を繰り返さない）:

> 🔀 **モデル切り替えポイント**: これからセルフレビューに入ります。self-review の、組み込みのレビューを包む agent・仕様整合の reviewer・コメント推敲と Markdown 推敲の agent（どれも `opus` 指定）はメインモデルの世代に解決されるため、前の世代のままだと見落としが増えます（組み込みのレビュー自体の世代が包む側に従うかは確かめている途中です）。**現行世代の Opus へ切り替えてから**「続けて」と返信してください。このまま進める場合もそのまま返信で構いません。

- `CR=1`: `Skill` tool で `code-review:self-review` を起動する（引数は現在の base に合わせる）。冒頭に出る
  `base_branch=` の値を控える（Step 5 で使う）。指摘は self-review の Step 7 が聞かずに直す（直し方が 1 つに決まらない指摘だけ聞く）。
  **self-review の Step 6 レポートは定型のまま出す** — 下の「報告」の Step ごとの 1 行はその後に足すもので、
  定型の代わりにしない（1 行に畳んだ回は指摘件数も閾値未満の候補もユーザーに届かなかった）。
  レポートの「⚠️ 欠損観点」に `builtin-review` の行がある回（組み込みのレビューが起動し直しても失敗。総合判定は Needs work）は、
  指摘が 0 件でもレビューを通ったと扱わず、報告に「self-review: 組み込みのレビューが失敗（未検査）」と残す。
  自動では回し直さない（self-review の中で 1 回起動し直しても失敗している）。
  self-review の手順はここに複製しない
- `CR=0`: `git diff` を通読し、Issue のスコープ外変更・デバッグ残骸・コメントの言い残しを自分で点検する

### Step 5: 読み合わせ（review-guide）

コミット前に、変更を利用者と読み合わせる（精読をすべて確かめ、一部を解説する）。**`CR=1` なら必須**（精読を選び、レビュー観点に答え、直せるものを直す
工程がコードの質を上げるため）。選べるのはガイドを表示するかだけで、どちらでも工程は同じに通す。**フロー中 1 回だけ**: Step 7 で CI が赤くなって
Step 2 から戻った回は、この Step を通らず Step 4 から Step 6 へ進む。

- `CR=1`: Step 4 の self-review の修正（self-review の Step 7）まで済んでから、ガイドを表示するかを決める。利用者がこの会話で
  指示していれば、聞かずにそれに従う。指示が無ければ `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/guide-display.py"`
  （`show_guide` を、リポジトリの設定 `.claude/review-guide.json`、マシンの設定 `~/.config/yuuki1036-claude-plugins/defaults.json` の順に読む。2 行目は従ったファイルのパス）の 1 行目で分岐する:
  - `show` → 聞かずに「表示する」で進み、「ガイド表示: 表示する（`<2 行目のパス>` の設定）」と 1 行出す
  - `hide` → 聞かずに「表示しない」で進み、「ガイド表示: 表示しない（`<2 行目のパス>` の設定）」と 1 行出す
  - `unset` → 下の質問で聞く
  - `error` → 設定を読めなかったことと理由（stderr）を 1 行で伝えてから、下の質問で聞く
  - 何も出ない → スクリプトを起動できていないので、`${CLAUDE_PLUGIN_ROOT}` を実パス（この文書を Read したパスの、プラグインのルート）に直して再実行する。それでも出なければ `error` と同じに扱う

  質問（`AskUserQuestion`）:
  - question: "読み順ガイドと精読の解説を表示する？（どちらでも読み合わせの工程は同じに通し、見つけた修正はその場で入れる）"
  - header: "ガイド表示"
  - options: "表示する (Recommended)"（概要に続けて、精読の一部を解説する。止まるのは判断を聞くときと最後だけ）/ "表示しない"（同じ工程を表示せずに通し、
    結果は締めで受け取る）

  どちらでも `Skill` tool で `code-review:review-guide` を
  `--base <Step 4 の self-review が冒頭で出した base_branch= の値> --walkthrough` で起動し、「表示しない」なら `--hide-guide` も付ける。
  進め方（解説の形式・その場での修正・締め・`--hide-guide` の回のターンの区切り方）は review-guide 側の手順に従い、
  ここに複製しない。**review-guide が出すもの（表示する回はレポートと表示する精読の解説、どちらの回も締め）は定型のまま出す**
  （要約して 1 行に畳まない）
- `CR=0`: skip し、報告に理由（code-review が無効か未導入）を残す。起動が失敗した（review-guide を持たない版など）
  ときも同じく skip して理由を残す。ただし `CR=1` で起動が失敗し、方針を Step 1 で新しく立てて止まらずに進んだ回は、Step 6 の前に
  方針と変更の要旨を示し、返信を待つ（読み合わせで確かめるはずだった方針を、見せないまま push しない / GitHub issue #816）

締めの `self-review 以降の変更:` の行で分岐する:

- `あり` → 締めの `次の一手:` が `決定的な検証` で始まるなら、Step 2（検証）だけをもう一度通して Step 6 へ進み、
  self-review を外した理由（`次の一手:` の理由）を報告に 1 行残す（変更が挙動を変えないと review-guide が判断した回 /
  GitHub issue #304）。それ以外なら Step 2（検証）と Step 4（self-review）をもう一度通す（Step 3 の動作確認は通らない）。
  Step 4 冒頭のモデル切り替えの停止点は通らない。
  self-review の引数は base だけにし、`--focus` / `--rereview` / `--embed` を付けない（読み合わせの後の回し直しは
  修正を確かめる再レビューではない）。2 回目の self-review も、組み込みのレビューの失敗は上の Step 4 と同じに扱う。
  2 回目の self-review で修正が入っても読み合わせは繰り返さず、Step 6 へ進む
- `なし` → Step 6 へ
- `不明（…）` → 読み合わせで修正を入れたなら `あり`、入れていなければ `なし` と同じ扱い

**締めの行が出ないまま読み合わせが終わったとき**（旧版の code-review で review-guide が `--walkthrough` を
知らない＝レポートだけで終わり、読み合わせの案内も、精読の解説も締めも出ない / 利用者が途中で切り上げ、締めを出さずに終わった）:
読み合わせの間に修正を入れた（利用者が editor で直したものを含む）なら `あり`、入れていなければ `なし` と同じ分岐にする。

**Step 6 へ進む前に、締めの `変異テスト:` の行で分岐する**（GitHub issue #307。上の分岐で Step 2・Step 4 をもう一度
通した回はその後。フロー中 1 回だけ。上の「Step 6 へ」はこの分岐を通ってから進む）:

- `提案する` → 行の理由・回し方・所要の目安をそのまま示し、回すかを通常のメッセージで聞いてターンを終える
  （`AskUserQuestion` にしない。無操作の自動続行を承認と取り違えないため）。回しているあいだは作業ツリーを編集しない
  ことも添える（道具によっては、変異体を作業ツリーのファイルへ直接書き込みながら回る）。
  **承認の返信が無ければ回さない**。承認されたら、`git status --porcelain` の出力を控えてから、回し方のコマンドを
  リポジトリのルートで Bash の `run_in_background: true` で起動し、終わるまで Step 6 へ進まない（所要は前景の上限
  600 秒を超えうる）。終わったら次を報告する:
  - 結果: exit code と出力（stdout と stderr）から次の 4 区分のどれかで書く（推測した道具の回は、道具の出力の集計で
    同じ区分に当てる）
    - `生存 N 件`: exit 1 で生存した変異の行がある。ファイル・行・変異の内容を出力どおりに並べ、未実行が残っていれば
      その数も添える。exit 0 で全件を実行して生存が無ければ `生存 0 件`
    - `一部未実行`: exit 0 だが、集計に「上限で未実行 N」か「タイムアウト N」がある。生存が無くても「生存 0」と書かず、
      実行した数と未実行の数を書く
    - `未計測`: exit 0 で、対象行・変異が 0 個
    - `判定不能`: コマンドが失敗した・exit 2・途中で止まった（exit 1 で stderr に中断の FATAL があるものを含み、生存の
      行があってもこちら）。途中で止まった回は、stderr の「変異が当たったまま」の箇所（ファイル・行・元の内容）を
      利用者に示し、元に戻したと返されるまで Step 6 へ進まない（変異が残ったツリーをコミットしない）
  - 回す前と後の `git status --porcelain` を突き合わせ、増えたファイル（道具の出力）を並べる。コミットに混ぜない
    （消すか gitignore するかは利用者が決める）

  テストを足すかは利用者が決め、足した回は Step 2（検証）をもう一度通してから Step 6 へ進む（テストの追加は実行時の
  挙動を変えないので self-review は回し直さない。Step 3 の動作確認も通らない）。回さないと返されたら Step 6 へ
- `不要` / `道具なし` → 聞かずに Step 6 へ進み、行の理由を報告に残す
- 行が無い（`CR=0` で Step 5 を skip した / 締めの行が出ないまま読み合わせが終わった / `変異テスト:` を出さない
  旧版の code-review）→ 何もしない

### Step 5.5: 文書整合（doc-sync）

Step 5 の「Step 6 へ」はこの Step を通ってから進む（読み合わせを skip した回も通る）。**フロー中 1 回だけ**: Step 7 で
CI が赤くなって Step 2 から戻った回は通らない（その回の doc-sync は、Step 6 の git-commit-helper が回せばそれで足り、回らなければ Step 8 で回す）。実装の途中で決め直した挙動が、仕様書・規約・
コードコメントに古いまま残っていないかを commit の前に見る（GitHub issue #365）。

`Skill` tool で `issue-workflow:doc-sync` を `--base <Step 4 の self-review が冒頭で出した base_branch= の値>` で起動する
（値が無ければ `--base` を付けず、応答の `DOC_SYNC_BASE=` の値を報告に残す。行が無い古い版なら「不明」と残す）。応答の末尾の `DOC_SYNC_RESULT=` で分岐する:

doc-sync は文書とコメントの側を承認を取らずに直してから報告する（`DOC_SYNC_FIXED=` が直した件数）。

- `DOC_SYNC_FIXED=` が 1 以上 → Step 2（検証）だけをもう一度通す（挙動を変えないので self-review と Step 3 は通らない）。
  報告に「Step 5.5 の文書修正は self-review を通していない」と 1 行残す。直した文書は Step 6 のコミットに含める
- `DOC_SYNC_UNCHECKED=` が 1 以上なら、どの結果でも「挙動 X 件は未確認」を報告と Step 8 の更新履歴の行に添える
- `skipped`（文書を持たない repo・差分なし）/ `clean` → `DOC_SYNC_REASON=` か「指摘なし」（直した件数があれば添える）を報告に残して Step 6 へ
- `findings` → 残っているのは「実装を直す」指摘と doc-checks の検出。実装を直す指摘は Step 1 へ戻って直す（Step 2 から順に
  通し直す。読み合わせと Step 5.5 は繰り返さない）。doc-checks の検出は出力に沿って直し、Step 2 を通す

結果は Step 8 で Issue の更新履歴に `doc-sync: <DOC_SYNC_RESULT の値>` と 1 行残す（issue-maintain の文書整合ガードがこの語で
二重に回すのを省く）。

### Step 6: コミット

コミットの前に今のブランチを確かめる。ブランチ作成を「スキップ」した時のブランチ・detached HEAD・
既定ブランチのままなら、`modes/feature-branch.md` の F7「ブランチ未作成のとき」の手順で、ブランチを作るかを改めて聞く。
既定ブランチへ直接コミットする運用のリポジトリでは聞かない。答えは次のとおり扱う:
- この時点の未コミットの変更はこの Issue の実装なので、`dirty` と `ahead` によらず「このチェックアウトで切る」を推奨にし、
  worktree の選択肢は出さない（worktree には未コミットの変更が移らず、コミットするものが無くなる）。`overlap` が 1 以上の回は「このチェックアウトで切る」も出せないので、同じ手順の 2 に従う
- 既定ブランチを起点に切り直した（`branch-setup.sh cut`）→ 検証したときと土台のコードが違うので、
  コミットの前に Step 2（検証）をもう一度通す
- ブランチを作った・もう自分で作ったと言われてそのブランチへ移った → Phase CTX（`modes/session-context-write.md`）を書いてからコミットする
- もう一度「スキップ」 → コミットせず、Step 7 にも進まない。変更が未コミットで残っていることを「報告」に書いて終える

- `DW=1`: `Skill` tool で `dev-workflow:git-commit-helper` を起動する（command の `dev-workflow:commit` を経由せず、skill を
  直接呼ぶ）。self-review の Step 7 の後や review-guide の `次の一手: コミットへ` に
  従って進む回も、**`git commit` を直接打たずにこの skill を通す**。Issue ブランチではなく protected branch へ直接
  コミットする運用のリポジトリでは `--no-protect` を渡す
- `DW=0`: 論理単位に分けて Conventional Commits 形式でコミットする

### Step 7: push + CI 確認

push し、CI があれば結果を確認する。**CI が緑になるまで完了と見なさない**（移植性・環境差はローカルで
検出できない）。赤なら修正して Step 2 から繰り返す（Step 5 は通らない）。CI が無いプロジェクトでは push まで。

**push を code-review の hook（`[code-review]`）が止めた回**は、self-review の Step 7 で直した修正をまだ見直していない。
見直すかは利用者に聞かずに、直した中身で決める（利用者がこの会話で指示していればそれに従う / GitHub issue #824）:

- コードの分岐・入出力か、Claude が従う手順書（SKILL.md・references など）の動きを変えた修正が 1 つでもある（どちらか迷う修正を
  含む）→ Step 4 の `base_branch=` の値と、hook が示した `--since=<tree>` を付けて `code-review:self-review` を起動する
  （修正が未追跡のファイルにあれば、先に `git add` する）。修正が入ったら Step 2（検証）と Step 6（コミット）を通して push する。見直しは 1 回まで（読み合わせも繰り返さない）。
  規約（CLAUDE.md など）の規則を変えた修正と、テストを弱めた修正（アサーションの削除・緩和、テストの削除・skip）も見直す。
  見直しが途中で止まった回と、組み込みのレビューが失敗した回は、修正が無くても見直したものとして数えず「未検査」とする
- テスト・コメント・説明の文書・言い回し・等価な書き換えだけ → 見直さずに、同じ push をもう一度実行する。前に見直さないと決めた後の
  変更が、main の取り込みと版の上げ直しだけのときも同じ（取り込みの衝突を直した行は、版と CHANGELOG のほかは中身で決める）

決めた結果と理由を 1 行で伝え、レビューを通していないファイルと行数（見直しでさらに直した行・未検査の行を含む）を、PR を作る前の報告と、下の「報告」に残す。

push しない運用（ローカルのみ・PR 前に溜める等）が明らかな場合は、その旨をユーザーに確認してスキップしてよい。

### Step 8: Issue 更新

進捗・完了を Issue ファイルへ反映する（`/issue-maintain` 委譲でも直接編集でもよい）。**最初に**更新履歴へ Step 5.5 の結果を
`doc-sync: <結果>`（未確認の挙動があれば `（挙動 X 件は未確認）` を続ける）と 1 行書く（`/issue-maintain` に委譲するときは委譲の前に。issue-maintain の文書整合ガードはこの行で
二重に回すのを省く）。Step 7 で CI が赤くなって修正を入れた回と、push の前の見直しで修正を入れた回は、Step 5.5 の後に入った変更も doc-sync に通す。Step 7 の修正の後の
Step 6 で `DOC_SYNC_RESULT=` の行が出ていれば（git-commit-helper がコミットの前に回した / GitHub issue #450）、その値を同じ形で残し、
ここでは回し直さない。ただし、その応答の `DOC_SYNC_BASE=` が Step 4 の `base_branch=` の値と違えば（`origin/` の有無だけの違いは同じとみなす。見た範囲が違う / GitHub issue #463）、その結果は使わず、下の出ていない回と同じく回し直す（Step 4 に `base_branch=` が無い回は比べず、`DOC_SYNC_BASE=` の値を報告に残す）。出ていなければ（`DW=0`・git-commit-helper が回さなかった・古い版）、completed に移す前に `issue-workflow:doc-sync` を
同じ `--base` でもう一度回し、結果を同じ形で残す。そこで文書を直した（`DOC_SYNC_FIXED=` が 1 以上）なら、
Step 2（検証）→ Step 6（コミット）→ Step 7（push + CI）を通してから Step 8 に戻る（直した文書を未コミットのまま残さない）。完了なら status を
completed へ遷移する（BACKEND=linear のときは Linear 側のステータス更新も案内する）。未完了で終える場合は
残タスクと次セッションの入口を Issue に書き残す。
Issue ファイルへの書き込みを Claude Code に止められた回（隔離された worktree のセッションが、メインのチェックアウトの
Issue ファイルを書く回。Phase 0 の 2）は回り込まず、Issue ファイルへの書き込みだけを飛ばす。start の Phase F3.2 で既に止められた回は
試さずに飛ばす。`/issue-maintain` へも委譲しない（`doc-sync:` の行が書けていないので、文書整合ガードがもう一度回る）。doc-sync の回し直しと
Step 2 → 6 → 7 は上のとおり通し、書けなかった項目（`doc-sync:` の行・進捗・status など）を報告に「DATA_DIR に未反映」として
並べる（反映は worktree の外のセッションで行う）。

## 報告

全 Step 完了時（または中断時）に、実施した Step / スキップした Step とその理由を 1 行ずつで報告する。
Step 5 を skip した理由と、2 回目の self-review を回さなかった理由（締めが `なし` だった等）もここに 1 行で残す。
self-review（1 回目・2 回目・push の前の見直し）で組み込みのレビューが失敗した回は、「self-review: 組み込みのレビューが失敗（未検査）」も 1 行で残す。
Step 3 も同じく 1 行で残す: `skipped` / `blocked` の理由（`UI_VERIFY_REASON=`）、fail を承知で進めた回は fail したケース、
手動の回は「手動確認待ち」か返ってきた結果、`pass` でも未カバー（`UI_VERIFY_UNCOVERED=`）が `none` 以外ならその値。
Step 3 の後に入れた変更（Step 4 の self-review・読み合わせ・2 回目の self-review・push の前の見直しでの修正）に画面の
ファイル（Step 3 の定義）があれば、「Step 3 の後の変更は動作確認を通していない」と残す。
変異テストを回さなかった理由（締めの `変異テスト:` が `不要` / `道具なし` だった・利用者が回さないと返した）と、回した回の
結果（Step 5 の 4 区分: `生存 N 件` / `一部未実行`（実行した数と未実行の数）/ `未計測` / `判定不能`）と増えたファイルも
ここに 1 行で残す。
これらの 1 行は、self-review の Step 6 レポート・review-guide のレポートと表示する精読の解説・2 回目の self-review の
Step 6 レポートを定型のまま出した後に足すもので、それらを 1 行に畳む代わりにしない。

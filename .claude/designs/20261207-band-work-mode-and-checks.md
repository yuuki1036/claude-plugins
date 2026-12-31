---
id: 20261207-band-work-mode-and-checks
title: 作業中の帯に作業モードと self-review・review-guide・動作確認の済みを出す
status: draft
phase: current
last-validated: 2026-12-31
supersedes: []
superseded-by: null
issue: "GitHub #574"
spec: null
adrs: []
tags: [mods, band, issue-workflow, code-review, dev-workflow, feature-dev]
---

# 作業中の帯に作業モードと self-review・review-guide・動作確認の済みを出す

## TL;DR

各プラグインの mod が、自分の記録から 1 行ずつ帯（`ui.render` の AbovePrompt）を出す。レビュー・ガイド・動作確認・PR は、色の付いた信号と短い名前だけを線でつないで 1 本に並べ、説明はカーソルを乗せたときに出す（2026-12-30 決定・GitHub #831）。作業モードは issue-workflow の issue-band、レビューとガイドは code-review、動作確認と PR は dev-workflow が出す。「今の変更に対して済ませたか」は、記録した tree（無ければ head）と今の作業ツリーを git で比べて決める。

## 背景 / 課題

今の帯は、作業モード・self-review・review-guide・動作確認のどれも出さない（GitHub #574）。issue-band が出すのは Issue の ID・タイトル・状態・type・タスクの進み・ブランチで、code-review の review-progress はレビューの実行中だけ進み具合を出し、publish で消す。済ませたことは帯に残らない。

## ゴール / 非ゴール

- **ゴール**: 帯に 4 つを出す。作業モード（feature-dev / 軽量フロー）、self-review と review-guide（済ませたか・済ませた後に変更があるか）、動作確認（済ませたか・環境）。GitHub #685 で、self-review の回数・読み合わせで入れた変更・動作確認の種類（画面 / 自動テスト）を足した。GitHub #831 で、工程ごとの信号に変え、PR を足し、自動テストを外した
- **非ゴール**: レビュー・ガイド・PR の信号で、未追跡のファイルの変更まで「後で変更がある」に数えること（self-review の diff も未追跡を含まない。PR の信号の「コミットしていない変更」も同じで、プラグインが `.claude/` に状態のファイルを書くため）。動作確認の信号だけは、GitHub #831 から未追跡も数える（`.claude/` は除く）。印（`.claude/.ui-verify-pending`）のファイルをブランチごとに分けること（印は 1 つのまま、どのブランチのものかを中に持つ / 2026-12-23 決定・GitHub #685）

## 確定した前提

- プラグイン間の依存は禁止（CLAUDE.md の「プラグイン開発ルール」）。2026-12-07 決定で、帯は各プラグインの mod が自分の記録を 1 行ずつ出す
- start の F7 は `.claude/session-context.md` の frontmatter に `work_mode`（feature-dev / lightweight / self）を書く（`issue-workflow/skills/start/references/modes/session-context-write.md`）。feature-dev は session-context を書かない
- self-review の `review:completed` には `reviewed_tree` が載る（`code-review/scripts/triage-signals.sh` が `review_snapshot_tree` で作る / GitHub #429）。events.jsonl はメインのチェックアウトに 1 本で、payload に branch は無い
- `guide-order.sh` は作業ツリーごとの git dir に `claude-review-guide.json` を書く（base・比較先・head・読み順）
- ui-verify の verify は `.claude/verification/<branch>.md` の frontmatter に head・browser・dev_port・checkout・signed_in_as などを書き、`.claude/.ui-verify-pending` の 1 行目に unverified / verified-local / verified-snap が残る
- matcher の無いイベント（`session.start` / `turn.complete` など）は、1 つのプラグインで 1 度しか登録できない（`code-review/hooks/guide-diff.tsx` の session.start のコメント）

## 採用案

### 作業モード（issue-workflow の issue-band）

- session-context の `work_mode` が feature-dev / lightweight なら、帯の行の先頭にラベル（feature-dev / 軽量フロー）を出す。self とキー無しは出さない
- `issue_id` が空で `work_mode` が feature-dev / lightweight の session-context では「ラベル · ブランチ」だけを出す。`issue_id` が不正なら出さない（今の安全策を保つ）
- feature-dev は起動のたびに、新しいスクリプト `scripts/session-context.sh` で書く（`/feature-dev` を直接起動した回は、ほかに書く手順が無い）。branch が一致する session-context があれば `work_mode` を書き換え、無い（または別ブランチの）ときは `issue_id` 無しの最小形（`producer: feature-dev`）を新しく書く。gitignore されていない repo・detached HEAD・既定ブランチでは新しく作らない
- code-review の `reviewer_plan.py` は、session-context を仕様ソースに数える条件に「`issue_id` か本文がある」を足す（最小形で spec-compliance が毎回起動しないように）

### self-review と review-guide（code-review の新しい mod review-state）

- `publish-review-event.sh` が self-review の回だけ、作業ツリーごとの git dir に `claude-self-review.json`（branch / head / reviewed_tree / scope / reviewed_at）を書く。events.jsonl には branch を載せない（集計先に業務の語が入りうる）
- `guide-order.sh` の記録に tree（tracked の snapshot）と branch を足す（schema は 1 のまま。`parseRecord` は知らないキーを無視する）
- 回数は `claude-self-review.json` の `runs`（ブランチごと・直近 20 本）。`runs` の無い古い記録は回数を出さず、それ自体を 1 回と数えて次に回すと 2 回になる。publish に失敗した回は数えない（同じ引数で publish し直すため / GitHub #685）
- 読み合わせで入れた変更は、締め（review-guide の Step 7）で `guide-order.sh --close` が `walkthrough`（ファイル数・行数・締めた時点の tree）に足す。`walkthrough` があれば、判定はその tree と比べる（読み合わせで入れた修正は読んだ内容なので、変更に数えない）。未追跡の新しいファイルも数え、ガイドの時点で未追跡だったもの（後で git add しただけで全行が追加に見える）と、プラグインが `.claude/` に書く状態のファイルは除く。新しいファイルを足した tree も `tree_added` に持ち、git add の後はそちらと比べる。Step 5 の記録に失敗した回は `--close` を呼ばない（前回の記録に足してしまう）
- 判定は `git --no-optional-locks diff --quiet <tree>`（scope が index なら `--cached`）。exit 0 が済み、1 が「後で変更がある」、それ以外は照合できない。tree を作れなかった guide の記録は head を比べ、違えば「後でコミットがある」。branch が今と違う記録と、branch を持たない古い版の記録は無い扱い。片方だけなら他方を「まだ」と出す。両方とも無い行は `display: none` で返し、ほかの信号と並ぶときだけ「まだ」で出る。描くものが無い行でも帯に 1 行分の間が空くので、つなぐ相手がいなければ `AbovePromptList` で取り除く（2026-12-31 決定・GitHub #831）
- 読み直すのは session.start と main の turn.complete だけ（prompt.submit では git を叩かない）。どちらも 1 プラグインに 1 度しか登録できず、`$` は import をまたいで渡せない版がある（2.1.288 は読み込みで拒否し、2.1.355 は渡せる）。そのため、2 つの handler を review-state に移し、guide-diff のコマンドの登録と review-progress の agent の完了もそこで受ける

### 動作確認（dev-workflow の新しい mod verify-band）

- `.claude/verification/<branch>.md` の frontmatter（result / head / browser / dev_port / checkout / signed_in_as）と、`.claude/.ui-verify-pending` を読む。書き手は cwd 相対で書くので、cwd を先に見て、今のブランチのものが無ければ toplevel を見る（コミット前の通知は cwd の印だけを見る）。表示する値は制御文字を落として 80 文字で切る。verify.md の (e) に `result: pass|fail|blocked` を足す
- 記録があれば、`pass` を緑、`fail` を赤、`blocked` と result の無い古い記録を黄にする。確認の後に動作に関わる変更があれば黄にする（失敗の記録は赤のまま）。内容を比べられない回（下の `tree`）は、コミットが進んだだけなら緑のまま説明に添える（確認した内容をコミットしただけでも head は進むため）。記録が無く flag が unverified なら白、verified-snap / verified-local（撮っただけ・目で見たという申告だけ）なら黄。どちらも無ければ白「まだ」を用意するが、それだけでは帯を出さない（ほかの信号と並ぶときだけ出る）
- 記録に `scope`（どこまで起動したか）を足し、変更に要る範囲より狭ければ黄にする（2026-12-30 決定・GitHub #831）。範囲は、画面から DB まで（`full`）とバックエンドと DB（`backend`）の 2 段階。画面だけを操作した回は `screen` と書き、どの変更でも足りない扱いにする。`scope` の無い古い記録も、範囲が分からないので足りない扱い
- 要る範囲は `dev-workflow/scripts/verify-scope.sh` が、既定ブランチとの分岐点からの変更（未コミット・未追跡を含む）で決める。画面かは `lib/ui-paths.sh` の式で見る。`routes/`・`app/` のようにバックエンドでも使う名前のディレクトリは、いちばん近い package.json が Web のものだけを画面と数える。`app/`・`pages/` の下の `api/`、`server/`・`backend/` の下、`apps/api/` のような名前のアプリはバックエンドと数える。サーバーが組み立てる画面のテンプレート（erb・ejs など）と、画面のライブラリだけを持つ package の `.ts` / `.js` は、上のバックエンドの置き場を除いて画面と数える。画面とサーバーを 1 つで持つ枠組み（Next.js など）の共通のコードと、1 つの package.json を画面とサーバーが分け合う repo の `.ts` / `.js` は、どちらで動くか決められないので判定できないとする（バックエンドだけの確認では黄。画面を見ていない変更を緑にしないため）。`docs/`・`test/` のような名前でも、製品の一部なら文書・テストとは数えない。`apps/`・`packages/` の直下にあるものは製品とみなす。それ以外の `docs/`・`specs/` は、製品のコードの置き場の下（`app/docs/page.tsx` など）なら製品とみなす。`test/`・`spec/` は画面の置き場の下だけを製品とみなす（`src/`・`server/`・`api/` の下はテストの置き場）。比較先が今のブランチ自身になる回（remote の無い repo の既定ブランチ）は判定できないとする（コミットした時点で差が消えるため）。文書・テスト・開発の設定だけの変更と、起動するものが見つからず、記録も今のブランチの印も無い repo では、信号を出さない
- 後で変更があるかは、確かめる直前の内容（`tree`。`verify-scope.sh --snapshot`）と今の内容（未追跡を含む。10 MB を超える未追跡のファイルは、ターンの終わりを待たせるので除く。後でコミットしても数えない）を比べる。画面以外の変更も拾い、コミットしただけ・元に戻した・文書だけの変更では黄にならない。`tree` の無い記録と、object が消えて比べられない回は、印と head から見る。比べるための tree は使い捨ての置き場に書く（ターンのたびに呼ぶので、repo に書くと未追跡のファイルの写しが溜まる）
- バックエンドと DB の確認は、別の skill にせず ui-verify の `backend` モードにした。記録の置き場・書式・checkout の判定を verify と共有するため。feature-dev と軽量フローからは自動で呼ばない（画面に触れない変更で `skipped` を返す動きは変えていない）
- 印はブランチと head を持つ（読み書きは `dev-workflow/scripts/ui-verify-flag.sh`）。別のブランチの印と、ブランチの無い古い形の印は、帯でもコミット前の通知でも「未」と扱う。記録のある回の帯は記録を出す。`tree` を比べられない回だけ、これらの印が残っていて未コミットの UI の変更があれば「後で画面の変更がある」を足す（別のブランチで確認済みでも、このブランチの記録では確認していない）。これらの印での通知は、未コミットの UI の変更が無ければ出さない（印は残り続けるので、出すと UI を触らないブランチでも毎回鳴る）。確認の後に UI を変えたことは印に時刻で足す。白には戻さず、`tree` を比べられない回は黄にする（失敗の記録は赤のまま）。小修正のたびに確認済みを消さないため（GitHub #685。色を黄にしたのは GitHub #831）
- 自動テストの結果は出さず、記録もしない（2026-12-30 決定・GitHub #831）。GitHub #685 では、main の Bash からテストを検出し、合否を画面の確認と並べて出していた。やめた理由は 2 つある。自動テストが通ったことは PR の CI で分かる。並べて出すと、起動して確かめていないのに動作確認が済んだように見える。検出と記録のスクリプト（`test-run-record.sh`）は、ほかに使う所が無いので消した
- 読み直すのは session.start と main の turn.complete。session.start の handler は worktree-gc から verify-band に移し、worktree-gc のコマンドの登録もそこで行う（理由は review-state と同じ）

### PR（dev-workflow の mod verify-band / 2026-12-30 決定・GitHub #831）

- `gh pr list --head <branch> --state all` で読む。白は PR が無い、緑はレビューできる状態で出してある、黄は draft・push していないコミットやコミットしていない変更がある・手元のコミットと照合できない・取り消された CI がある、赤は CI が失敗。閉じた PR は白にする。マージ済みの PR は、後のコミットが無ければ緑（コミットしていない変更は見ない）、あれば次の PR がまだ無いものとして白、照合できなければ黄にする。マージの後に既定ブランチを取り込んだだけのコミットは数えない
- CI の判定は project-hub の `stopped_checks` とそろえる。後の実行に置き換わった失敗と取り消しは数えない。取り消しは実行機の不足などでも付くので、失敗と分けて黄にする。プラグイン間で import しないので複製し、同じ例を両方のテストに通して一致を確かめる
- gh はブランチ名だけで絞るので、fork の PR は、持ち主が push 先と違えば除く。本家の中の PR も、push していない remote がある回は同じように除く（自分の fork にだけ push した回に、本家にある他人の同名ブランチの PR を拾わないため）。手元と違う名前で push したブランチは upstream の名前で探す。ただし、ほかの作業ブランチから切った回も upstream が付くので、そのブランチで作ったコミットが upstream に載ったことが無ければ（reflog で見る）分岐元とみなし、白にする。`gh pr checkout` で取り出した、ほかの人の PR のブランチでは出さない
- 既定ブランチと remote の無い repo では、PR の信号だけを出さない。push した跡の無いブランチは、GitHub に聞かずに白にする（gh の無い環境でも出る）。gh の答えが読めない回は、前に読めた PR があれば手元のコミットだけを比べ直して信号を残し、無ければ出さない（一度の失敗で消すと、隠した帯もまた出るため）
- GitHub の答えには 1 秒ほどかかるので、session.start と turn.complete を待たせず、後から信号に足す。描くときは控えた値だけを読む
- PR が無いことは、帯を出すきっかけにしない（記録が 1 つも無いブランチで帯が出続けるため）

### 工程の信号を 1 本につなぐ（dev-workflow の mod status-row / 2026-12-30 決定・GitHub #831）

- 信号と短い名前だけを、レビュー → ガイド → 動作確認 → PR の順に線でつなぐ。色は 4 つで、白がまだ、緑が済み、黄が後で変更がある・足りない・合否が分からない、赤が失敗。色だけに頼らないよう、信号の中の印（○ / ✓ / ⚠ / ✗）も変える
- GitHub #685 では、各プラグインが説明まで書いた行を横に置いて 1 行にまとめていた。変えた理由は、回数・ファイル数・環境まで常に出すと文字が多く、どの工程が残っているかを読み取りにくかったため
- 説明は、カーソルを乗せている間だけ信号のすぐ横に出す（2026-12-31 決定）。後ろの信号は、説明の幅だけ右へ動く。2026-12-30 には、信号の位置が動かないよう行の右端に出すと決めたが、その形で作ると Desktop で説明が出なかったので、画面で比べて決め直した。下の段に出す案は、帯の高さが変わるので採らなかった。カーソルを乗せられない環境（ターミナルなど）では「説明」ボタンで下に並べる
- つなぐ行は、プラグインの名前ではなく行の key で見分ける。行の hook はよそのプラグインの行を書き換えられず、行を横に置くだけだと、行の間に線が無く「隠す」も行ごとに出る。そこで status-row が、行の key（`status-line:` / `signal:` / `detail:`）から信号を読み取り、1 行に描き直す。描く部品と key の約束は `.claude-plugin/lib/status-signal.tsx` が正本で、code-review と dev-workflow に複製する
- 片方のプラグインしか無い環境では、ある方の信号だけが出る。`AbovePromptList` の無い版の Claude Code では status-row の hook が呼ばれず、2 行のまま出る。Issue の帯は目印を持たないので、下に残る
- 「隠す」は 1 本ごとに 1 つ。どれかの記録が新しくなるか、PR の番号・状態・CI が失敗しているかが変わるとまた出る。ブランチを移ったときも出る
- レビューの実行中は進み具合の行だけを出し、レビュー・ガイドの信号は出さない（進み具合の行を隠すと戻る。途中でやめたレビューの行は、隠すか 2 時間たつと消える）。つなぐと進み具合の行が消え、つながずに出すと、隠した帯が code-review の行だけまた出るため

## 検討した代替案

| 観点 | 案 A（採用）: 各プラグインが 1 行ずつ | 案 B: issue-band に集める | 案 C: 帯が events.jsonl を直接読む |
|------|------------|------|------|
| プラグイン間の依存 | 無い | issue-band が他プラグインの記録を読む | 無い |
| ブランチの区別 | 記録に branch を持つ | 同左 | できない（payload に branch が無い） |
| 帯の行数 | 最大 2 行増える（並べ替えに対応しない版の Claude Code では 3 行） | 1 行にまとまる | 1 行 |

- 案 B: 2026-12-07 決定で却下（プラグイン間の依存になる）。1 行にまとまる利点は、目印を使って信号を読み取る方式で得た（上の「工程の信号を 1 本につなぐ」）
- 案 C: ブランチを区別できず、branch を payload に載せると集計先に業務の語が入る
- feature-dev の `work_mode` を hook で書く案: `/feature-dev` の slash 起動は Skill ツールを通らないので PostToolUse で拾えない

## 設計判断ログ

- [local] 「未」は、同じプラグインのもう一方の記録がこのブランチにあるときだけ出す（記録の無いブランチで毎回「未」と出さない）。2026-12-30 決定（GitHub #831）で、動作確認か PR の信号が出ている回も「まだ」で並べる形に変えた
- [local] review-guide の記録の schema は 1 のまま、キーを足すだけにする
- [local] verification の head は 7 桁以上の前方一致で比べる（短い sha が書かれることがある）
- [local] 帯の読み直しは応答の後（main の turn.complete）。editor での変更は次のターンの終わりに反映される

## 未解決事項 (open)

- なし

## 実装ブリッジ (Implementation Bridge)

1. 実装着手の単位: 呼び出し元ワークフロー（feature-dev / GitHub #574）内で実装に継続する
2. 検証方法: mod のテスト（`.claude-plugin/scripts/tests/mods/<plugin>/tests/`）に出す側と出さない側を対で足す。記録を書くスクリプトは `.claude-plugin/scripts/tests/` の subprocess テストで、期待値を独立に作って確かめる
3. 実装完了時の doc 更新手順: frontmatter の `phase: target` を `current` に、`last-validated` を更新する。実装と乖離した箇所は追記し、方式ごと変わったなら supersede する

## 関連

- 関連 Issue: GitHub #574 / #685 / #831
- 関連 spec: なし
- 関連 ADR: なし
- 関連 design doc: なし

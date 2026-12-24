---
id: 20261207-band-work-mode-and-checks
title: 作業中の帯に作業モードと self-review・review-guide・動作確認の済みを出す
status: draft
phase: current
last-validated: 2026-12-24
supersedes: []
superseded-by: null
issue: "GitHub #574"
spec: null
adrs: []
tags: [mods, band, issue-workflow, code-review, dev-workflow, feature-dev]
---

# 作業中の帯に作業モードと self-review・review-guide・動作確認の済みを出す

## TL;DR

各プラグインの mod が、自分の記録から 1 行ずつ帯（`ui.render` の AbovePrompt）を出す。self-review・review-guide と動作確認の行は、dev-workflow の mod が横に並べて 1 行にする（2026-12-24 決定・GitHub #685）。作業モードは issue-workflow の issue-band、self-review と review-guide は code-review、動作確認は dev-workflow が出す。「今の変更に対して済ませたか」は、記録した tree（無ければ head）と今の作業ツリーを git で比べて決める。

## 背景 / 課題

今の帯は、作業モード・self-review・review-guide・動作確認のどれも出さない（GitHub #574）。issue-band が出すのは Issue の ID・タイトル・状態・type・タスクの進み・ブランチで、code-review の review-progress はレビューの実行中だけ進み具合を出し、publish で消す。済ませたことは帯に残らない。

## ゴール / 非ゴール

- **ゴール**: 帯に 4 つを出す。作業モード（feature-dev / 軽量フロー）、self-review と review-guide（済ませたか・済ませた後に変更があるか）、動作確認（済ませたか・環境）。GitHub #685 で、self-review の回数・読み合わせで入れた変更・動作確認の種類（画面 / 自動テスト）を足した
- **非ゴール**: 未追跡のファイルの変更まで「変更後は未実施」に数えること（self-review の diff も未追跡を含まない。自動テストの帯だけは数える）。印（`.claude/.ui-verify-pending`）のファイルをブランチごとに分けること（印は 1 つのまま、どのブランチのものかを中に持つ / 2026-12-23 決定・GitHub #685）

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
- 回数は `claude-self-review.json` の `runs`（ブランチごと・直近 20 本）。`runs` の無い古い記録は回数を出さず、それ自体を 1 回と数えて次に回すと ×2 になる。publish に失敗した回は数えない（同じ引数で publish し直すため / GitHub #685）
- 読み合わせで入れた変更は、締め（review-guide の Step 7）で `guide-order.sh --close` が `walkthrough`（ファイル数・行数・締めた時点の tree）に足す。`walkthrough` があれば、判定はその tree と比べる（読み合わせで入れた修正は読んだ内容なので、変更に数えない）。未追跡の新しいファイルも数え、ガイドの時点で未追跡だったもの（後で git add しただけで全行が追加に見える）と、プラグインが `.claude/` に書く状態のファイルは除く。新しいファイルを足した tree も `tree_added` に持ち、git add の後はそちらと比べる。Step 5 の記録に失敗した回は `--close` を呼ばない（前回の記録に足してしまう）
- 判定は `git --no-optional-locks diff --quiet <tree>`（scope が index なら `--cached`）。exit 0 が済み、1 が「変更後は未実施」、それ以外は照合できない。tree を作れなかった guide の記録は head を比べ、違えば「その後にコミットあり」。branch が今と違う記録と、branch を持たない古い版の記録は無い扱い。両方とも無ければ行を出さず、片方だけなら他方を「未」と出す
- 読み直すのは session.start と main の turn.complete だけ（prompt.submit では git を叩かない）。どちらも 1 プラグインに 1 度しか登録できず、`$` は import をまたいで渡せない版がある（2.1.288 は読み込みで拒否し、2.1.355 は渡せる）。そのため、2 つの handler を review-state に移し、guide-diff のコマンドの登録と review-progress の agent の完了もそこで受ける

### 動作確認（dev-workflow の新しい mod verify-band）

- `.claude/verification/<branch>.md` の frontmatter（result / head / browser / dev_port / checkout / signed_in_as）と、`.claude/.ui-verify-pending` を読む。書き手は cwd 相対で書くので、cwd を先に見て、今のブランチのものが無ければ toplevel を見る（コミット前の通知は cwd の印だけを見る）。表示する値は制御文字を落として 80 文字で切る。verify.md の (e) に `result: pass|fail|blocked` を足す
- 記録があれば「画面 <result>（注記 · 環境）」（result の無い古い記録は「画面 済み」で、記号は `•`）。blocked は ⚠ にする。head が今と違えば「その後にコミットあり」（確認した内容をコミットしただけでも進むので、印は ✓ のまま）、flag が unverified なら「UI の変更が未確認」を足す。記録が無く flag が unverified なら「未」、verified-snap / verified-local なら「snap を実施（記録なし）」「目視したと申告（記録なし）」。どちらも無ければ画面の項目を出さない（自動テストの記録があれば帯は出る）
- 印の意味: `✓` 済み / `✗` 失敗 / `⚠` 変更後は未確認・実行できなかった（blocked）・照合できない / `•` 実施したが合否の記録が無い / `○` 未
- 印はブランチと head を持つ（読み書きは `dev-workflow/scripts/ui-verify-flag.sh`）。別のブランチの印と、ブランチの無い古い形の印は、帯でもコミット前の通知でも「未」と扱う。記録のある回の帯は記録を出し、これらの印が残っていて未コミットの UI の変更があれば「UI の変更が未確認」を足す（別のブランチで確認済みでも、このブランチの記録では確認していない）。これらの印での通知は、未コミットの UI の変更が無ければ出さない（印は残り続けるので、UI を触らないブランチでも毎回鳴る）。確認の後に UI を変えたことは印に時刻で足し、「未」に戻さずに帯へ注記する。コミットが進んだ回の扱い（注記だけ）とそろえ、小修正のたびに確認済みを消さないため（GitHub #685）
- 画面の確認と自動テストは別の項目で出す。自動テストは verify-band の mod が main の Bash から検出する。結果は `scripts/test-run-record.sh` で git dir の `claude-test-run.json`（branch・tree・道具・対象の hash・合否）に書く。書き手を skill の手順にしないのは、テストは feature-dev・軽量フロー・手作業のどこからでも走り、手順に書いても守られない回が出るため。`verification` に種類の欄を足さないのは、後から走らせたテストの head が画面の確認の head を上書きするため（GitHub #685）
- テストの検出で読むのは、単純なコマンドを `&&`・`||`・`|`・`;`・改行でつないだ形だけにする。`$( )` や制御構文が出たら、そこから先は読まない。読み切れない形は「記録しない」か「合否は不明」に倒す（パイプの後ろ・作業ツリーの外や別の worktree・行き先のオプション（`-C` など）・バックグラウンド・時間切れ・`cd` の失敗・届いたか分からないテスト）。終了コード 0 を合格と読むのは、後ろが `&&` だけでつながる回に限る。subagent の Bash は別の worktree で走ることがあるので数えない。CLI や API を手で動かした確認は、コマンドから見分けられないので出さない
- 記録する tree は、テストした中身にする。テストが最後なら走らせた後、最初なら走らせる前、間にあるなら、テストの後が `git commit` のように作業ツリーを書き戻さないコマンドだけで、前後の tree が同じ回だけ書く（`git stash && npm test && git stash pop` は前後が同じでも、テストしたのは今の中身ではない）。比べる tree には未追跡のファイルを含める（新しいファイルを足す作業で、書き換えを見落とすか、git add だけで変更に見えるため）。プラグインが `.claude/` に書く状態のファイルと、10 MB を超える未追跡のファイルは含めない（前者はソースを変えなくても変わり、後者は読むのに時間がかかってツールの結果を待たせる）。object は一時の置き場に作って捨てる
- 結果は道具と対象（実行した場所と引数）の組で持つ。内容が同じ間は、一部だけを通した回が全体の失敗を消さず、合否の分からない回も合否を消さない。内容が変わった後にテストを走らせると、記録を作り直す（前の失敗は、今の内容のものではないため）
- 読み直すのは session.start と main の turn.complete。session.start の handler は worktree-gc から verify-band に移し、worktree-gc のコマンドの登録もそこで行う（理由は review-state と同じ）

### 1 行に並べる（dev-workflow の新しい mod status-row / 2026-12-24 決定・GitHub #685）

- `ui.render` の `AbovePromptList`（全プラグインの帯の並べ方を決める hook）で、並べてよい行を横に置く。並べてよい行は、一番外の Box の key `status-line` で見分ける。プラグインの名前では探さないので依存は増えず、片方しか無い環境ではその行だけが出る。Issue の帯は目印を持たないので、下に残る
- 行は写しを作れない（渡された行だけを `next` に渡せる）ので、1 行ずつ `next` で描かせて並べる。幅が足りなければ折り返す。「隠す」は行ごとに残す（隠した状態は各プラグインが持つ）
- `AbovePromptList` の無い版の Claude Code ではこの hook が呼ばれず、2 行のまま出る。CI の CLI は、この hook を試せる 2.1.355 に上げた
- 帯の項目は印（✓ / ⚠ / ✗ / • / ○）と色で状態を分ける

## 検討した代替案

| 観点 | 案 A（採用）: 各プラグインが 1 行ずつ | 案 B: issue-band に集める | 案 C: 帯が events.jsonl を直接読む |
|------|------------|------|------|
| プラグイン間の依存 | 無い | issue-band が他プラグインの記録を読む | 無い |
| ブランチの区別 | 記録に branch を持つ | 同左 | できない（payload に branch が無い） |
| 帯の行数 | 最大 2 行増える（並べ替えに対応しない版の Claude Code では 3 行） | 1 行にまとまる | 1 行 |

- 案 B: 2026-12-07 決定で却下（プラグイン間の依存になる）。1 行にまとまる利点は、目印を使って行を並べる方式で得た（上の「1 行に並べる」）
- 案 C: ブランチを区別できず、branch を payload に載せると集計先に業務の語が入る
- feature-dev の `work_mode` を hook で書く案: `/feature-dev` の slash 起動は Skill ツールを通らないので PostToolUse で拾えない

## 設計判断ログ

- [local] 「未」は、同じプラグインのもう一方の記録がこのブランチにあるときだけ出す（記録の無いブランチで毎回「未」と出さない）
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

- 関連 Issue: GitHub #574
- 関連 spec: なし
- 関連 ADR: なし
- 関連 design doc: なし

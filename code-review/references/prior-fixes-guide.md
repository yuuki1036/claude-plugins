# 前回の指摘への修正（self-review 限定 / GitHub issue #298）

前回の self-review の Step 7 で直した指摘を記録し、次の self-review で今回の diff と照合して、範囲を絞った回でも検証済みにしない仕組み。記録・照合・消去の正本は `scripts/prior-fixes.sh`（本体は `scripts/lib/prior_fixes.py`）。`--embed` で呼ぶ feature-dev は Step 7 を通らないので、前回の対象を `--prior-findings` で渡す（4 節 / GitHub issue #313）。reviewer への渡し方は記録分と同じ（照合の違いは 4 節）。

**読むタイミング**: Step 1 で `## prior-fixes` が出たとき、Step 1 で `RERUN_LIMIT:` か `prev_next=stop` が出たとき（6 節）、Step 7 で指摘を直したとき。どれも無い回は読まない。

- **なぜ要るか**: 指摘を受けた修正は、指摘されたケースだけに合わせた狭い直し方になりやすく、最も見直しが要る行になる。ところが `--focus` や共通ブロックのスコープで「前回以降」に絞ると、その修正も「前回以前」に入って検証済みになり、どのレビューにも見られなかった（実測: 5 回の self-review で報告 0 件にした PR が、外部レビューで、直したフラグが同じ形の別の 2 ケースを拾っていないと指摘された）

## 1. `## prior-fixes` が出た回（Step 1 → Step 2 → Step 3 → Step 6）

出力は、前回の Step 7 で直した指摘のうち、今回の diff が触ったファイルの分（`file:line<TAB>観点<TAB>要旨`。行番号は指摘した時点のもので、修正でずれていることがある）。前回一部だけ直した指摘の行は、diff に入っていなくても出て、4 列目に `直し残し: <残った問題> — <理由>` が付く（残りが複数なら ` / ` でつなぐ）。次を守る:

- **絞り込みの例外**: `--focus` / `--exclude` や `--since` で範囲を絞った回でも、この行を検証済み（`already verified`）に入れない。**前回の対象のファイルは組み込みのレビューの target に入れる** — `--since` の回は Step 2 の `builtin-target.sh` に `--prior-files` で渡し、delta のパスに足す（直し残しのある行のうち今回の diff に入っていないものは渡さない。下の 4 列目の項でメインが確かめる。`--since` の無い回は diff 全体が target なので、diff に入ったファイルは足さなくても入っている。ただし target を省いた回に組み込みが push 済みの commit を飛ばすと、そこにある前回の修正は見ない。その数は **範囲** の行に出る）
- **観点が `spec-compliance` の行は仕様整合の reviewer に、`comment-accuracy` の行はコメント整合の reviewer に、`claude-md-compliance` の行は規約整合の reviewer に渡す**（`--focus` に無くても、仕様整合は仕様ソースがあれば、コメント整合と規約整合は Step 2 の 2.2 の条件どおり、この行のために起動する / コメント整合は GitHub issue #701、規約整合は #774）。**直し残しのある行のうち今回の diff に入っていないものは、どの reviewer にも渡さず、この行のために起動もしない**（確かめるのはメイン。下の 4 列目の項）。それ以外の観点（`builtin-review`・旧版の観点のキー・`specialist-*`・`recall-skeptic` / `meta`）の行は、組み込みのレビューが target のファイルとして見る（target に入れなかった直し残しは除く。組み込みは前回の指摘を受け取らないので、行と要旨は渡さない）
- Step 3 で、**仕様整合・コメント整合・規約整合の reviewer のプロンプトにだけ**、それぞれの観点の行を `prior_fixes:` としてそのまま並べる（読み方は `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「前回の指摘への修正」）。共通ブロックには入れない — 共通ブロックは推敲の agent にも届き、前回の指摘は推敲に要らない（#313）
- Step 6 のレポートの `**前回の指摘への修正**` の行に、確認対象に戻した件数と観点を出す
- **4 列目のある行（直し残し / GitHub issue #755）は、メインが今のコードを読んで、残った問題を 1 つずつ確かめる**。組み込みは前回の指摘を受け取らないので、`builtin-review` の直し残しはほかに確かめる者がいない。確かめるのは Step 4 の写し替えの後で、結果で分ける:
  - **解消済み**: 直し残しの行に「解消済み」と出す
  - **まだ残っていて、見送った理由も成り立つ**: 直し残しの行に出し、指摘の件数には数えない。今回のレビューが同じ問題を指摘として返していたら、本文から外す（Step 4 の 4.2）。Step 7 では直さない
  - **まだ残っていて、見送った理由が成り立たない**（権限がついた・前回は「回答なし」だったなど）: 直し残しの行ではなく、通常の指摘として出し、Step 7 で直す。今回のレビューが同じ問題を返していなければメインが足す（観点は行の値で、`?` なら `builtin-review`。confidence は 90、severity は `[BLOCKER]` の付いた問題なら BLOCKER、動作が誤る問題なら CRITICAL、それ以外は MINOR）。severity が報告閾値（Step 5 の手順 6）より低ければ指摘に上げず、直し残しの行に出して残す
  - 直し残しの行は、レポートの `**前回の指摘への修正**` の行のすぐ下に 1 問題 1 行で出す（書式: `- 直し残し: <file>:<line> <残った問題> — まだ残っている（前回の理由: <理由>）|解消済み`）
  - `[BLOCKER]` の付いた問題がまだ残っている回は、理由が成り立っていても総合判定を Needs work にする

## 2. 記録する回（Step 7）

Step 7 で指摘の修正を終えたら、直した指摘を記録する（コマンドは self-review の Step 7。`skills/self-review/references/step-7.md`）。`file` は repo のルート相対、`focus` は観点判定表のキー、`title` は元の指摘の要旨（直した範囲に合わせて狭めない。狭めると、直し残しがあっても次の回から見えない）。

- 記録は作業ツリーに 1 ファイルで、中をブランチ別に持つ。同じブランチで記録し直すと、そのブランチの前回の分を置き換える
- 一部だけ直した指摘は、任意の欄 `remaining` に、残った問題と見送った理由を持つ（文字列の配列。1 問題 1 要素で、10 個・各 600 字まで。`WARN:` で切られたと出たら短く書き直して記録し直す / GitHub issue #755）。元の指摘が BLOCKER なら、各要素の先頭に `[BLOCKER] ` を付ける（記録は severity を持たないので、付けないと次の回に分からない）。欄の無い記録と `--prior-findings` はそのまま読め、`match` の行も 3 列のまま
- 直し残しがあっても push は止めない（5 節の push の前の hook は、見直していない修正だけを見る）。残りと理由は Step 7 の報告に出ており、push も止めると同じ判断を利用者に 2 度求める
- 直し残しは publish の `clear` では消えず、`record` で置き換わる（途中で終わった回と `--embed` の回でも失われない）。直した指摘を記録する回は、1 節で「まだ残っていて理由も成り立つ」とした分と、指摘に上げたがまた見送った分を、今の理由で一緒に入れる（入れないと消える）
- 直した指摘が 0 件の回は、直し残しの中身（残りか理由）が変わったときだけ、まだ残っている分を全部入れて記録する。渡した指摘がどれも `remaining` を持つ回は、まだ見直していない修正の行を `record` が残す。中身が変わらなければ記録しなくてよい。すべて解消した回も記録しない（次に修正を記録するまで「解消済み」として出る）
- 上の 2 つに当たらない回は記録しない（丸ごと見送った指摘は、前回の直し残しから上げたものを除いて入れない）。`--embed` の回は Step 7 自体を通らないので記録しない（feature-dev の G-V ループは、前回の対象を `--prior-findings` で、範囲を `--since` で渡して見直す / #313）
- detached HEAD ではブランチ名が常に `HEAD` になり、無関係な作業の記録と一致するので、記録も照合もしない
- 書き込めなかった回（一時ディレクトリを作れない等）は `WARN:` を出して exit 1 で終わる。レビューは続けてよい（次の回は照合を飛ばすだけ）

## 3. 消す回（publish）

self-review の publish（Step 6.4）が `prior-fixes.sh clear` を呼び、**今回の diff に入った分だけ**を記録から消す（この回の Step 1 が照合して reviewer に渡した分）。diff に入らなかった分は reviewer に渡っていないので、次の回へ持ち越す。直し残しのある行は消さない（2 節）。

- **publish が最後まで通らなかった回は消えない**。payload の不備で `FATAL:` になった回・`--dry-run` の回は clear の前に終わるので、照合済みの行が次の回にもう一度出る。害は reviewer が同じ行を余分に見るだけなので、publish をやり直して通せばよい（dry-run は状態を進めない契約なので、そこで消すようには変えない）
- diff が無く照合できなかった回（base を特定できず Step 1 の照合を飛ばした等）は消さない

## 4. `--prior-findings` の形（正本 / GitHub issue #313）

self-review の `--prior-findings=<path>` で渡す前回の対象。feature-dev の `gv-loop.py` が書き、code-review が読む（両プラグインの境界の契約なので、形を変えるときは両方の版を合わせて上げる）。

- **形は `prior-fixes.sh record` の stdin と同じ**: JSON 配列 `[{"file": ..., "line": ..., "focus": ..., "title": ...}]`。一部だけ直した対象は、任意の欄 `remaining`（2 節）も渡せる。検査も記録と同じ（`file` の無い項目・repo の外の絶対パスは捨てる。改行・タブは潰す）
- **使えないファイル**（読めない・JSON でない・配列でない・空でないのに使える項目が 0 件）: triage-signals.sh が `fallback=prior-findings-unreadable` で `--since` も無視し、diff 全体で続ける（前回の対象なしに delta だけを見ると、修正が対象の行に触れなかった回に、直っていない指摘を誰も見ない）。一部の項目だけが無効なら、捨てた件数を WARN に出して残りを使う
- **照合**: 記録分は、直し残しのある行を除いて今回の diff に入ったファイルの分だけを出すが、`--prior-findings` の分は diff で絞らない（修正が base の状態へ戻したファイルは diff 全体から外れる。そのファイルの対象こそ確かめる）。記録分と同じ `file:line:focus` の `--prior-findings` の分と、`--prior-findings` の中で重複した分は捨てる（直し残しのある行は、要旨と残りまで同じときだけ。記録分どうしと、行の無い項目は畳まない）。制御文字を含むパスと repo の外を指すパスも捨てる。ヘッダは `recorded=<記録の件数> extra=<使えた件数（形の違う項目と上限超過を捨てた後）> in_diff=<出した行数>`
- **並び順と上限**: 書き手は古い順（後ろほど新しい）に並べる。上限は 50 件（記録と同じ）で、超えたら前から捨てて WARN を出す（直前の回の対象が残る）
- **detached HEAD でも出す**（記録はブランチ名で照合するので使わないが、渡された分は記録に頼らない）
- **記録には書かず、publish の clear でも消さない**（呼び出し元が毎回渡す）

## 5. レビューを通していない修正と回し直しの上限（Step 7 / GitHub issue #446）

Step 7 の修正は再レビューを通らない。回し直すたびに新しい指摘を直して差分が出るので、上限を決めないと回し直しが収まらない（指摘の修正のたびに回し直し、11 回続いた実例がある）。収まる基準は「上限回数 + delta」（2026-11-29 決定）: 回し直しは `--since` で直した行の周りを主に見て、回数は上限（1 回固定。2026-12-10 決定 / #655）で止める。

- `prior-fixes.sh before-fix [--since <tree>]`: 直す前の作業ツリー（未追跡を含む）の tree を `fix_base=` に出し、作業ツリーごとに記録する。`--since` が前回の記録の tree と同じ回だけ、回し直しの回数（`reruns=`）を 1 足す。それ以外は 0 に戻す
- `prior-fixes.sh after-fix`: 記録の後に変わったファイルと行数（`changed_files=` / `changed_lines=` と `<追加>\t<削除>\t<path>` の行）、`reruns=` / `max_reruns=` / `next=` を出す。`next=` は `none`（変わっていない）/ `rerun`（上限の手前）/ `stop`（上限に達した）。記録が無ければ `fix_base=missing`、比べられなければ `fix_base=unavailable`
- 上限の値は `prior-fixes.sh` の `MAX_RERUNS`（1 回）が持ち、実行時 effort では変えない（2026-12-10 決定 / #655）。feature-dev の G-V ループの `max_iterations` とは別の値（G-V は feature-dev 側の effort 表で決まる）。`--effort` は受けず、渡すと引数の誤りで exit 2 になる
- 回数を足すのは、前回の `fix_base` を `--since` に渡した回し直しだけ。`--since` を付けない回し直しは全体の見直しとして扱い、回数を 0 に戻す。上限で止まるのは Step 7 の報告どおりに回し直した回で、「もう一度 self-review」とだけ言われて回す回には上限が掛からない
- `after-fix` の `untracked_files=` は、変わったファイルのうち今は未追跡のもの。self-review の diff は未追跡を含まないので、回し直しても見ない
- `before-fix` は最初に前回の記録を消す。tree を作れない・書けない回は記録が残らず、続く `after-fix` は `fix_base=missing` を出す（前回の起点からの変更を、今回直した分として出さない）
- self-review の Step 7 は、続けて回し直さない。`next=rerun` の修正を見直すかは、push の前に下の「見直すかの基準」で決める。利用者がこの会話で指示していればそれに従う。`next=stop` の回は勧めない（Step 7 の「レビューを通していない修正を示す」）
- **見直すかの基準（2026-12-29 決定 / GitHub issue #824）**: 利用者に聞かずに、直した中身で決める
  - 見直す: コードの分岐・入出力か、Claude が従う手順書（SKILL.md・references など）の動きを変えた修正が 1 つでもある。規約（CLAUDE.md など）の規則を変えた修正と、テストを弱めた修正（アサーションの削除・緩和、テストの削除・skip）も見直す。どちらか迷う修正も見直す
  - 見直さずに push する: テスト・コメント・説明の文書・言い回し・等価な書き換えだけ。前に見直さないと決めた後の変更が、main の取り込みと版の上げ直しだけのときも同じ（取り込みの衝突を直した行は、版と CHANGELOG のほかは中身で決める）
  - 上限（`MAX_RERUNS`）に達した回は、中身によらず見直さずに push する
  - 見直しが途中で止まった回と、組み込みのレビューが失敗した回は、hook が次の push を止めなくても見直したものとして数えず、「未検査」とする
  - 決めた結果と理由を 1 行で伝える。見直さない回・見直しが失敗した回と、上限に達した回（見直しでさらに直した行を含む）は、レビューを通していないファイルと行数を、PR を作る前の報告に残す
  - この基準にした理由は `design-notes/orchestration-rationale.md` にある（レビュー中は読まない）
- `--embed` の回は Step 7 を通らないので記録しない。feature-dev は Phase 6.9 で回数を数える
- **push の前に 1 回止める（2026-12-09 決定 / GitHub issue #637）**: 回し直さないまま push して、直した行に入った退行が外のレビューで見つかった実例がある。`after-fix` は記録に `next=` を残す。次の self-review の Step 1 は `prior-fixes.sh review-started [--since <tree>] [--staged]` を呼び、見直しが始まったら `reviewed=1` を書く（`--since` が記録の tree と同じ回と、`--since` も `--staged` も無い全体の回し直し。`--staged` の回と別の tree を渡した回は書かない）。PreToolUse の hook（`hooks/scripts/unreviewed-fix-guard.sh`）は `git push` の前に `prior-fixes.sh push-check` を呼ぶ。`next=rerun` で見直しが始まっておらず、記録の後に作業ツリーが変わっていれば `push_check=block` を出し、hook が push を止める。止めたときの tree を `blocked=` に書くので、同じ作業ツリーのまま push をもう一度実行すれば通る（見直さないと決めた回の逃げ道）
  - 止めないのは: 記録が無い / `next=none`・`stop` / `next=` が無い（旧版の after-fix の記録）/ 見直し済み / 作業ツリーが記録から変わっていない / tree を作れない・記録を書けない（判定できない回は通す）/ 別のブランチに残した記録（下の項）。hook は `--dry-run` と、ブランチを消すだけの push（`--delete`）も止めない。文字列や heredoc でシェルに渡した push、二重引用符の中やバッククォートで実行する push、push 先が変数やコマンド置換で決まる push も止めない（README の既知の限界 / #647）
  - **取り込んだ main の変更は数えない（GitHub issue #804）**: `before-fix` は記録に、その時のブランチ（`branch=`）と HEAD（`head=`。main のマージをコミットする前なら、取り込み中の main）も残す。`push-check` は、記録の tree に、その後取り込んだ main を `git merge-tree` で合わせる。比べるのは、できた tree と今の作業ツリー。merge でも rebase でも同じ。衝突を直した行は数え、そのファイルでは衝突の目印と、捨てた側の行の分だけ行数が多めに出る。main はリモートの既定ブランチ（`origin/HEAD`、無ければ `origin/main`・`origin/master`）を指す。手元の main にだけあるコミットやほかのブランチから入った変更は数える
  - 止めたときの HEAD も `blocked_head=` に残す。止めた後に main を衝突なしで取り込んだだけなら、もう一度は止めない。自分の変更を足した回と、衝突を直した回は止める
  - main の分を見分けられない回は、main を合わせずに比べる。main の変更も数に入るが、修正は見逃さない。当たるのは、`head=` の無い旧版の記録・リモートの既定ブランチが無い・分岐点が 1 つに決まらない・古い main の上へ作り直したブランチ・`git merge-tree --write-tree` の無い古い git
  - 記録と違うブランチにいる回は、修正を持ち越したかを見る。持ち越していなければ、その記録を使わない（`reason=other-branch`）。持ち越したとみなすのは次のどちらか
    - 記録したブランチの、main にまだ無いコミットを引き継いでいる（修正を持ったままブランチを切った・改名した）
    - 直した行が、今のブランチと main の差に残っている（cherry-pick・rebase して改名・コミットしていない修正の持ち越し）。`after-fix` が残す `fixed=`（直した後の tree）を使い、`scripts/lib/fix_carried.py` が修正したファイルの行を比べる。main にマージ済みの修正は差に残らない
  - 持ち越したかを決められない回は、記録を使って止める側に残す。リモートの既定ブランチが無い・分岐点が 1 つに決まらない・`fixed=` の無い旧版の記録・手がかりになる行が無い修正（main の行を戻しただけなど）が当たる
  - 既知の限界: コミットを引き継がない持ち越しで、直した行をすべて書き換えるか別のファイルへ移すと、持ち越したと分からずに通す。修正の前のコミットから枝分かれしたブランチは、修正が無くても止める。比べるのは今いるブランチなので、`git push origin <別のブランチ>` でほかのブランチを push する回は見分けない
  - `before-fix` は記録を消して `tree=` / `reruns=` / `branch=` / `head=` だけを書き直す。そのため、`next=` / `reviewed=` / `blocked=` / `blocked_head=` / `fixed=` は次の修正のたびに消える（下の項の `changed_files=` / `changed_lines=` / `max_reruns=` / `reported=` も同じ）
- **回し直しの回数を計測に載せる（2026-12-10 決定 / GitHub issue #643）**: `after-fix` は `next=` と一緒に `changed_files=` / `changed_lines=` / `max_reruns=` を記録に残す。publish（self-review の Step 6.4）は `prior-fixes.sh rerun-state [--since <tree>]` を呼び、review:completed の payload の `rerun` に載せる。出力は、この回の `reruns=`（`before-fix` と同じ式）・`max_reruns=`・`at_cap=` と、記録に `next=` があればその Step 7 の結果（`prev_next=` / `prev_reruns=` / `prev_max_reruns=` / `prev_changed_files=` / `prev_changed_lines=` / `prev_rereviewed=`）。`--since` の tree は triage-signals.sh が size ファイルに書いた `since_tree=` を使う。publish が成功したら `rerun-state --mark` で記録に `reported=1` を付け、同じ Step 7 の結果を次の publish に二重に載せない。`--embed` で呼ばれた回（transcript の申告。`lib/invocation.py` の `embed`）は Step 7 を通らないので rerun-state を呼ばず、印も付けない。前の Step 7 の結果は、次の `--embed` でない回に載る。publish はその回の Step 7 より前に走るので、その回の Step 7 の結果は次の self-review の payload に載る（payload の契約と読み方は `orchestration-measurement.md` の `## 16` の `rerun`）

## 6. 上限に達した後の回を始める前に止める（Step 1 / GitHub issue #860）

`next=stop` は修正の後に出るので、会話の圧縮などで忘れると、上限に達した後にもう 1 回始まる。Step 1 の最初の `prior-fixes.sh review-started --check` が、始める前に記録を見て知らせる（確かめるだけで、印は付けない）。

- **止める回**: 記録が `next=stop` で、`--since` が記録の tree と同じ回（`--staged` の回と、別のブランチに残した記録で修正を持ち越していない回を除く。持ち越しの見方は 5 節の `push-check` と同じ）。`review_started=limit` と、`prev_next=stop` / `reruns=`（済んだ回し直しの回数）/ `max_reruns=`、`rereviewed=`（上限の後に見直しが始まっていれば 1）、記録の後に変わった行（`changed_files=` / `changed_lines=` と `<追加>\t<削除>\t<path>` の行）を出す。変わった行の形は `after-fix` と同じで、取り込んだ main の分は除く（main の分を決められない回は含む）。`reviewed=1` は `--check` の有無によらず書かない（5 節の「`--since` が記録の tree と同じ回」の例外）。Step 1 は `RERUN_LIMIT:` を出して計測も diff の収集も始めない
- **止めない回**: 次のどちらか
  - 知らせも出さない: 記録が無い・読めない・`next=` が `stop` でない・`--since` が別の tree・上の「除く」のうち別のブランチの記録
  - `prev_next=stop` と回数の行で知らせる: 記録の tree が git に無い（変わった行を示せず、レビューも diff 全体に倒れる）・`--since` の無い回（全体の見直し）・`--staged` の回（index だけのレビュー）。後の 2 つは、同じブランチの記録で、上限の後に見直しが始まっていない回だけ
- **`--over-limit` を付けた回は止めない**（`prev_next=stop` は出る）。付けるのは次の 2 つだけ
  - 利用者がこの会話で回し直しを指示した回（`--since` を自分で打った回を含む）
  - `--embed` の回。回数は呼び出し元が数え、止めると呼び出し元が読む JSON が返らない

`RERUN_LIMIT:` が出た回の手順:

1. 利用者の発話に回し直しの指示があるかを会話で確かめる。あれば、同じ引数で self-review を `Skill` tool から起動し直し、Step 1 の `OVER_ARG` に `--over-limit` を入れて、ふだんどおり進める（Step 1 だけをやり直すと、計測が起動の経路を取り違える）
2. 無ければ、進み具合の表示を片付ける（計測は始まっていないが、Step 1 のコマンドに計測の開始が書いてあるので、表示は出ている）
   ```bash
   bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" discard
   ```
3. Step 1 の出力の値で、次の形で報告する。Step 6 の定型・publish・Step 7・Step 8 は行わない。レビューしていないので「問題なし」「指摘 0 件」と書かない
   ```
   self-review: 回し直しの上限（<reruns> / <max_reruns> 回）に達しているので、レビューを始めずに締めた
   レビューを通していない修正: <changed_files> ファイル・<changed_lines> 行（前回の修正の前から今まで）
   - <path>（+<追加> / -<削除>）
   ```
   - `rereviewed=1` の回は、2 行目の見出しを「前回の修正の前からの変更（上限の後に始めた見直しの対象を含む）」にする。どこまで見直したかは記録に無いので、未レビューとも見直し済みとも書かない
   - `changed_files=` の行が無い回は、2 行目を「レビューを通していない修正: 確かめられなかった」にする
4. 呼び出し元のフローがあれば、同じターンのまま次の手順へ進む。この回で入れた修正は無いので、修正が無かった回と同じ分岐にする。冒頭の `base_branch=` はこの回も出ている。上の未検査の行は、PR を作る前の報告に残す。push は止まらない（`push-check` は `next=stop` を通す）

`prev_next=stop` が出て止めなかった回は、「前回の self-review は回し直しの上限（<reruns> / <max_reruns> 回）に達していた」と 1 行で伝えてから進める。

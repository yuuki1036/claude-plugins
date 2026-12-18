# 前回の指摘への修正（self-review 限定 / GitHub issue #298）

前回の self-review の Step 7 で直した指摘を記録し、次の self-review で今回の diff と照合して、範囲を絞った回でも検証済みにしない仕組み。記録・照合・消去の正本は `scripts/prior-fixes.sh`（本体は `scripts/lib/prior_fixes.py`）。`--embed` で呼ぶ feature-dev は Step 7 を通らないので、前回の対象を `--prior-findings` で渡す（4 節 / GitHub issue #313）。reviewer への渡し方は記録分と同じ（照合の違いは 4 節）。

**読むタイミング**: Step 1 で `## prior-fixes` が出たときと、Step 7 で指摘を直したとき。どちらも無い回は読まない。

- **なぜ要るか**: 指摘を受けた修正は、指摘されたケースだけに合わせた狭い直し方になりやすく、最も見直しが要る行になる。ところが `--focus` や共通ブロックのスコープで「前回以降」に絞ると、その修正も「前回以前」に入って検証済みになり、どのレビューにも見られなかった（実測: 5 回の self-review で報告 0 件にした PR が、外部レビューで、直したフラグが同じ形の別の 2 ケースを拾っていないと指摘された）

## 1. `## prior-fixes` が出た回（Step 1 → Step 2 → Step 3 → Step 6）

出力は、前回の Step 7 で直した指摘のうち、今回の diff が触ったファイルの分（`file:line<TAB>観点<TAB>要旨`。行番号は指摘した時点のもので、修正でずれていることがある）。次を守る:

- **絞り込みの例外**: `--focus` / `--exclude` や `--since` で範囲を絞った回でも、この行を検証済み（`already verified`）に入れない。**前回の対象のファイルは組み込みのレビューの target に入れる** — `--since` の回は Step 2 の `builtin-target.sh` に `--prior-files` で渡し、delta のパスに足す（`--since` の無い回は diff 全体が target なので、足さなくても入っている。ただし target を省いた回に組み込みが push 済みの commit を飛ばすと、そこにある前回の修正は見ない。その数は **範囲** の行に出る）
- **観点が `spec-compliance` の行は仕様整合の reviewer に、`comment-accuracy` の行はコメント整合の reviewer に渡す**（`--focus` に無くても、仕様整合は仕様ソースがあれば、コメント整合は Step 2 の 2.2 の条件どおり、この行のために起動する / コメント整合は GitHub issue #701）。それ以外の観点（`builtin-review`・旧版の観点のキー・`specialist-*`・`recall-skeptic` / `meta`）の行は、組み込みのレビューが target のファイルとして見る（組み込みは前回の指摘を受け取らないので、行と要旨は渡さない）
- Step 3 で、**仕様整合とコメント整合の reviewer のプロンプトにだけ**、それぞれの観点の行を `prior_fixes:` としてそのまま並べる（読み方は `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「前回の指摘への修正」）。共通ブロックには入れない — 共通ブロックは推敲の agent にも届き、前回の指摘は推敲に要らない（#313）
- Step 6 のレポートの `**前回の指摘への修正**` の行に、確認対象に戻した件数と観点を出す

## 2. 記録する回（Step 7）

Step 7 で指摘の修正を終えたら、直した指摘を記録する（コマンドは self-review の Step 7。`skills/self-review/references/step-7.md`）。`file` は repo のルート相対、`focus` は観点判定表のキー、`title` は指摘の要旨。

- 記録は作業ツリーに 1 ファイルで、中をブランチ別に持つ。同じブランチで記録し直すと、そのブランチの前回の分を置き換える
- 直した指摘が 0 件の回は記録しない（見送った指摘は入れない）。`--embed` の回は Step 7 自体を通らないので記録しない（feature-dev の G-V ループは、前回の対象を `--prior-findings` で、範囲を `--since` で渡して見直す / #313）
- detached HEAD ではブランチ名が常に `HEAD` になり、無関係な作業の記録と一致するので、記録も照合もしない
- 書き込めなかった回（一時ディレクトリを作れない等）は `WARN:` を出して exit 1 で終わる。レビューは続けてよい（次の回は照合を飛ばすだけ）

## 3. 消す回（publish）

self-review の publish（Step 6.4）が `prior-fixes.sh clear` を呼び、**今回の diff に入った分だけ**を記録から消す（この回の Step 1 が照合して reviewer に渡した分）。diff に入らなかった分は reviewer に渡っていないので、次の回へ持ち越す。

- **publish が最後まで通らなかった回は消えない**。payload の不備で `FATAL:` になった回・`--dry-run` の回は clear の前に終わるので、照合済みの行が次の回にもう一度出る。害は reviewer が同じ行を余分に見るだけなので、publish をやり直して通せばよい（dry-run は状態を進めない契約なので、そこで消すようには変えない）
- diff が無く照合できなかった回（base を特定できず Step 1 の照合を飛ばした等）は消さない

## 4. `--prior-findings` の形（正本 / GitHub issue #313）

self-review の `--prior-findings=<path>` で渡す前回の対象。feature-dev の `gv-loop.py` が書き、code-review が読む（両プラグインの境界の契約なので、形を変えるときは両方の版を合わせて上げる）。

- **形は `prior-fixes.sh record` の stdin と同じ**: JSON 配列 `[{"file": ..., "line": ..., "focus": ..., "title": ...}]`。検査も記録と同じ（`file` の無い項目・repo の外の絶対パスは捨てる。改行・タブは潰す）
- **使えないファイル**（読めない・JSON でない・配列でない・空でないのに使える項目が 0 件）: triage-signals.sh が `fallback=prior-findings-unreadable` で `--since` も無視し、diff 全体で続ける（前回の対象なしに delta だけを見ると、修正が対象の行に触れなかった回に、直っていない指摘を誰も見ない）。一部の項目だけが無効なら、捨てた件数を WARN に出して残りを使う
- **照合**: 記録分は今回の diff に入ったファイルの分だけを出すが、`--prior-findings` の分は diff で絞らない（修正が base の状態へ戻したファイルは diff 全体から外れる。そのファイルの対象こそ確かめる）。記録分と同じ `file:line:focus` の `--prior-findings` の分と、`--prior-findings` の中で重複した分は捨てる（記録分どうしと、行の無い項目は畳まない）。制御文字を含むパスと repo の外を指すパスも捨てる。ヘッダは `recorded=<記録の件数> extra=<使えた件数（形の違う項目と上限超過を捨てた後）> in_diff=<出した行数>`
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
- 回し直すかは呼び出し元のフローが決める。単独で起動した回は利用者の指示があったときだけで、`next=stop` の回は勧めない（Step 7 の「レビューを通していない修正を示す」）
- `--embed` の回は Step 7 を通らないので記録しない。feature-dev は Phase 6.9 で回数を数える
- **push の前に 1 回止める（2026-12-09 決定 / GitHub issue #637）**: 回し直さないまま push して、直した行に入った退行が外のレビューで見つかった実例がある。`after-fix` は記録に `next=` を残す。次の self-review の Step 1 は `prior-fixes.sh review-started [--since <tree>] [--staged]` を呼び、見直しが始まったら `reviewed=1` を書く（`--since` が記録の tree と同じ回と、`--since` も `--staged` も無い全体の回し直し。`--staged` の回と別の tree を渡した回は書かない）。PreToolUse の hook（`hooks/scripts/unreviewed-fix-guard.sh`）は `git push` の前に `prior-fixes.sh push-check` を呼ぶ。`next=rerun` で見直しが始まっておらず、記録の後に作業ツリーが変わっていれば `push_check=block` を出し、hook が push を止める。止めたときの tree を `blocked=` に書くので、同じ作業ツリーのまま push をもう一度実行すれば通る（見直さないと決めた回の逃げ道）
  - 止めないのは: 記録が無い / `next=none`・`stop` / `next=` が無い（旧版の after-fix の記録）/ 見直し済み / 作業ツリーが記録から変わっていない / tree を作れない・記録を書けない（判定できない回は通す）。hook は `--dry-run` と、ブランチを消すだけの push（`--delete`）も止めない
  - `before-fix` は記録を消して `tree=` と `reruns=` だけを書き直すので、`next=` / `reviewed=` / `blocked=` は次の修正のたびに消える（下の項の `changed_files=` / `changed_lines=` / `max_reruns=` / `reported=` も同じ）
- **回し直しの回数を計測に載せる（2026-12-10 決定 / GitHub issue #643）**: `after-fix` は `next=` と一緒に `changed_files=` / `changed_lines=` / `max_reruns=` を記録に残す。publish（self-review の Step 6.4）は `prior-fixes.sh rerun-state [--since <tree>]` を呼び、review:completed の payload の `rerun` に載せる。出力は、この回の `reruns=`（`before-fix` と同じ式）・`max_reruns=`・`at_cap=` と、記録に `next=` があればその Step 7 の結果（`prev_next=` / `prev_reruns=` / `prev_max_reruns=` / `prev_changed_files=` / `prev_changed_lines=` / `prev_rereviewed=`）。`--since` の tree は triage-signals.sh が size ファイルに書いた `since_tree=` を使う。publish が成功したら `rerun-state --mark` で記録に `reported=1` を付け、同じ Step 7 の結果を次の publish に二重に載せない。`--embed` で呼ばれた回（transcript の申告。`lib/invocation.py` の `embed`）は Step 7 を通らないので rerun-state を呼ばず、印も付けない。前の Step 7 の結果は、次の `--embed` でない回に載る。publish はその回の Step 7 より前に走るので、その回の Step 7 の結果は次の self-review の payload に載る（payload の契約と読み方は `orchestration-measurement.md` の `## 16` の `rerun`）

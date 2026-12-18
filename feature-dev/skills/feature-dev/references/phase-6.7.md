## Phase 6.7: コードコメント精査（comment-polish 委譲）

**Goal**: diff で追加・変更したコード内コメントを 2 観点（読み手に必要な情報か / 冗長表現の排除）で精査し、git 外の参照 ID を除去する。

**Why this phase exists**: Phase 6 は self-review を `--embed` で呼ぶため、self-review Step 7 のコメント推敲（B 系統）適用が skip され、標準フローの精査が feature-dev 経由では丸ごと落ちていた（GitHub issue #227）。Phase 6 の G-V ループ（Fix Mode）が**新しいコメントを追加しうる**ので、本 phase は Phase 6 の完了後に置く。

`code-review` 未インストールの回は SKILL.md の入口の条件で skip 済み。それ以外は下の分岐で進める。

**手順**: `Skill` tool で `code-review:comment-polish` を呼ぶ。入力は Phase 6 の self-review レポートで分岐する（今回の run で Step 3 が走り、G-V ループの再レビューが 1 回でも走った回 — `gv-loop.py summary` の `iterations` が 1 以上 — は下の 2 つ目に倒す。Step 3 が走らなかった回の summary は前の run の状態なので読まない。再レビューのレポートは delta 中心で、コメント推敲の提案も delta の分しか無い / GitHub issue #313）:

- `## コメント推敲提案` ブロックがある → `bash "${CLAUDE_PLUGIN_ROOT}/scripts/polish-findings-file.sh" path` が出す `FINDINGS_PATH=` のパスへブロックを書き出し、`--embed --from-findings <path>` で起動（comment-polish は再推敲せず全件適用）。戻ったら（呼び出しが失敗した回も）`bash "${CLAUDE_PLUGIN_ROOT}/scripts/polish-findings-file.sh" clear` で消す。残すと未追跡のファイルとして Phase 6.9 の差と Phase 7 のコミットに入りうる（GitHub issue #671）
- ブロックが無い（self-review がコメント推敲を起動しなかった（起動条件は self-review の step-2.md 2.2） / 上の再レビューの回） → `--embed` 単独で起動（diff から精査して全件適用）。comment-polish は base との分岐点と作業ツリーの差を読むので、コミット前のこの run のコメントも対象に入る（新しく作った未追跡のファイルは読まない / GitHub issue #670）

ブロックがある回は、Fix Mode と Step 4 の一括修正で足した・変えたコメントが精査されない（ブロックは修正の前のレビューから作られ、`--from-findings` の回は再推敲しない）。Phase 7 の「コメント精査」の行に未精査として残す。

どちらも `--embed` を付ける（一気通貫フローなので適用の是非を個別に聞き返さない。結果は Phase 7 summary と最終 diff で可視化される）。

**結果の確認**: 適用件数と ID を除去した行（file:line）を受け取る。`git diff --stat` で**コメント以外のコード行が変わっていたら scope 逸脱として報告**し、その場合のみ Phase 5.3 を再走させ、緑なら Phase 6.9 へ（緑以外なら Phase 5.3 Step 3 の扱い。コメントのみなら再走不要）。呼び出しが失敗したら warning を出して Phase 6.9 へ進む。

**次は Phase 6.9**（SKILL.md に戻り、その見出しの入口の条件を見る）

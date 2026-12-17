### 7. 指摘の修正と報告

**publish 済みかのガード（`--embed` / 指摘 0 件でも必ず実行する / GitHub issue #133）**: `bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" publish-pending` で 6.4 の脱落を捕まえる。**下の skip 条件はこのガードには掛からない** — 本ステップの他の判定（embed / 指摘件数）より前に、レポート出力後 1 回だけ無条件で実行する。**警告が出たら他を中断して 6.4 を先に完了させる**（計測ファイルはまだ残っているので、この時点なら損失なく復旧できる。修正作業に入ってから気づいた回は `duration_min` が欠測に倒れる）。**embed 経路こそ落ちやすい**（publish の後に呼び出し元の作業が続くため）ので、ここを条件分岐の内側に入れない。

**embed mode skip**: 引数で `--embed` が指定されている場合は、上のガードを実行したうえで本ステップの残りを skip する。Step 6 の markdown レポート → **Step 6.5 の構造化 JSON ブロック** → `[embed-mode: findings-only, no-prompt]` の 1 行 marker、の順で出力し、**ターンを終えずに呼び出し元の次の手順へ戻る**（Step 1 の `--embed` の節）。修正も確認も呼び出し元に任せ、呼び出し元 plugin の UX を阻害しない。

**以下の修正フローは**、指摘事項（A 系統）・`## コメント推敲提案`（B 系統）・Markdown 推敲の提案のいずれかが 1 件以上ある場合に実行する。B 系統と Markdown 推敲は severity マトリクスを通らない別枠であり、**適用トリガーを A 系統の件数に従属させない**（A 系統 0 件でも別枠に提案があれば下の修正へ進む / GitHub issue #236）。すべて 0 件なら（上のガードを実行したうえで）「問題なし」で完了。

**修正方針は聞かない**（GitHub issue #589）。レポート全文を出力し終えたら、確認を出さずに直す。**何を直すかは、publish（6.4）が出す `Step 7 で直すもの:` の行に従う** — payload の件数から機械的に決めたもので、自分の記憶で選び直さない（指摘だけを直し、Markdown 推敲を落とした実例がある / GitHub issue #279）。直すものと順番:

1. **指摘事項（A 系統）**: レポートの指摘を severity によらず全部直す。md ファイルへの指摘もコードと同じに直す。付録（閾値未満の記録など、件数に入らないもの）・「🗂 既存の問題」と「🚫 スコープで外した・下げた組み込みの指摘」の節と、Step 6.4 の後に出す「🧭 決定の品質」の節は対象外（`design-review-guide.md` の 3 節）。ファイルごとにまとめて直す
2. **コメント推敲（B 系統）**: 指摘を直した後に、`## コメント推敲提案` を全件適用する（下の「コメント推敲の適用」）
3. **Markdown 推敲**: `[確実]` の提案だけを当てる（`md-polish-guide.md` の 6 節）

**直す前の作業ツリーを記録する（GitHub issue #446）**: 最初の修正に入る前に 1 回だけ、`bash "${CLAUDE_PLUGIN_ROOT}/scripts/prior-fixes.sh" before-fix` を実行する。この self-review が `--since=<tree>` を受けて起動した回は `--since <その tree>` を付ける（前回の Step 7 の報告が出した `fix_base` を渡した回し直しだけ、回数が 1 増える）。Step 7 の修正は再レビューを通らないので、この記録で直した行を下の報告に示す。出力の `fix_base=unavailable` は修正を止めずに進め、報告の「レビューを通していない修正」を「確かめられなかった」とする

**訂正の伝播前ガード（over-correction 防止 / GitHub issue #71）**: findings をコード/文書本文に**反映する前に**、その修正が依拠する load-bearing な事実主張を一次ソースで再確認する。self-review は反証の層を持たないので、**全指摘で load-bearing かの判定より先に一次ソースを引く** — 絞り込みの判定自体が指摘を書いた同じ 1 体の推論に乗っているため（#196）。判定ルール（repo で確認できる/できない主張の扱い・暫定入力の非伝播・1 箇所先行確認・複数観点の独立一致）の詳細: → orchestration-optional-flows.md `## 12`。一次ソースで覆った指摘は直さず、報告の「見送った指摘」に典拠（file:line か資料の節）と並べる

**直し方が 1 つに決まらない指摘だけ聞く**: 次の 3 つがすべて当てはまる指摘は直さずに残し、ほかをすべて直し終えた後で **AskUserQuestion で 1 問ずつ**聞く（まとめて 1 回にしない）:

- 直し方の候補が 2 つ以上ある
- どれを選ぶかで挙動か契約（引数・出力の形・ファイルの置き場所など、呼び出し側が頼るもの）が変わる
- diff・spec・Issue・ADR・既存のコードの書き方のどれからも選べない

質問には、指摘の要旨と file:line、候補ごとに何が変わるかを書く（label は 1〜5 語、description に挙動の差）。**Recommended は付けない**（決められないから聞いている。付けると自動で続行したときにその案で確定する）。回答が来たら、回答の案で直す（直さないと答えた指摘は直さず、報告の「見送った指摘」に「利用者の回答」と書く）。回答が来ないまま自動で続行した回と、AskUserQuestion を使えない実行（headless など）では直さず、報告の「見送った指摘」に「回答なし」と書く。3 つのどれかが当てはまらない指摘（候補が 1 つに絞れる・どれを選んでも挙動と契約が変わらない・資料から選べる）は聞かずに直す

**修正の指針（Fix the code, not the reviewer）**: 「分かりにくい」「誤解を招く」「意図が読めない」系の指摘に対しては、説明コメントを足して取り繕うのではなく、**コード・命名・型・構造そのものを直して解消する**ことを優先する。将来の読み手（半年後の自分・別コンテキストの Claude）も同じ箇所でつまずくため（Google eng-practices "Handling reviewer comments: fix the code, not the reviewer"）。

**コメント推敲（B 系統）の適用**: 指摘の修正を終えた後に、`## コメント推敲提案` ブロック（Step 6 で出力済み）を適用する。`code-review` がインストールされているので `Skill` tool で `code-review:comment-polish` を呼ぶ:
- `bash "${CLAUDE_PLUGIN_ROOT}/scripts/polish-findings-file.sh" path` が出す `FINDINGS_PATH=` のパスに提案を書き出してから、`comment-polish --embed --from-findings <path>`（+ 現在の base / `--staged` があれば同値）で起動する
- comment-polish から戻ったら（呼び出しが失敗した回も）`bash "${CLAUDE_PLUGIN_ROOT}/scripts/polish-findings-file.sh" clear` で消す。書く先は利用者の作業ツリーで、残すと未追跡のファイルとしてコミットに入りうる（GitHub issue #671）
- comment-polish 側は再推敲せず、渡した提案を**全件 Edit で適用**する（オプションなしで適用。提案が 0 件 or「該当なし」なら no-op）
- コメント推敲の agent を起動しておらず `## コメント推敲提案` が出ていない回は本処理を skip する

**Markdown 推敲の適用**: 指摘の修正とコメント推敲の適用を終えた後に、**メインが Edit で当てる**（writing-polish を呼び直さない — 呼び直すと推敲がやり直されてレポートと食い違う）。当てる提案の範囲、行が変わっていて当たらない提案の扱いと報告の書式は `md-polish-guide.md` の 6 節

**修正した指摘を記録する（GitHub issue #298）**: 指摘の修正を終えたら（聞いた指摘を回答の案で直した回は、その修正も終えた後に）、直した指摘をまとめて 1 回だけ記録し、次の self-review に渡す。`record` はそのブランチの前回の分を置き換えるので、分けて 2 回呼ぶと先の分が消える（`file` は repo のルート相対、`focus` は観点判定表のキー（組み込みの指摘は `builtin-review`）、`title` は指摘の要旨。扱いの詳細は `${CLAUDE_PLUGIN_ROOT}/references/prior-fixes-guide.md` の 2・3 節）:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/prior-fixes.sh" record <<'JSON'
[{"file": "src/a.ts", "line": 42, "focus": "bug-detection", "title": "結果の種類 X のときだけ確認表示を下げる"}]
JSON
```

直した指摘が 0 件の回（見送った指摘だけの回を含む）と `--embed` の回は記録しない。記録するのは直した分だけで、見送った指摘（直そうとして直せなかった指摘を含む）は入れない。

**修正の結果を報告する**: 直し終えたら、次の形で報告する。BLOCKER を直さずに残した回は、その指摘を先頭の `残した BLOCKER:` の行に出す（報告を読む利用者が最初に目にするように。無ければ行ごと書かない）。

```
### 🔧 Step 7: 修正の結果

残した BLOCKER: <file>:<line> <要旨>（<見送った理由>）
- 指摘: 直した X 件 / 見送り Y 件
- コメント推敲: 適用 X 件
- Markdown 推敲: 適用 X 件 / 見送り Y 件 / [任意] Z 件（当てていない）

見送った指摘:
- <file>:<line> <要旨> — <理由（一次ソースで覆った: 典拠 / 回答なし / 利用者の回答 / 直せなかった: Edit の拒否・hook・テストの失敗など）>

当てていない Markdown 推敲:
- <file>:<line> <before> → <after>（[任意] / 行が変わっていた / 同じ行が複数あった）
```

**レビューを通していない修正を示す（GitHub issue #446）**: 報告を書く前に `bash "${CLAUDE_PLUGIN_ROOT}/scripts/prior-fixes.sh" after-fix` を実行し、報告の末尾に次の節を足す（`next=none`（記録の後に作業ツリーが変わっていない）なら節ごと書かない。`fix_base=missing` / `unavailable` なら、節の本文を「確かめられなかった（<値>）」の 1 行にする）:

```
レビューを通していない修正: <changed_files> ファイル・<changed_lines> 行（Step 7 で直した分）
- <path>（+<追加> / -<削除>）{未追跡のファイルなら「（未追跡。回し直しても見ない）」を添える}
回し直し: <reruns> / <max_reruns> 回 — <次の行>
```

- 次の行は `next=` で書き分ける。`rerun` → 「直した行を確かめるなら `--since=<fix_base>` を付けて回し直す」/ `stop` → 「上限に達したので回し直さない。上の行はレビューを通していない」。呼び出し元のフローがこの回の後に回し直さない回は、`next=` によらず「このフローではここで回し直さない。上の行はレビューを通していない」と書く（回し直しの案内を出さない）
- `untracked_files=` が 1 以上なら、その分は self-review の diff に入らない（未追跡のファイルを含まない）。どのファイルが未追跡かは `git ls-files --others --exclude-standard` で見て、上の行に印を付ける
- `next=rerun` のまま回し直さずに push すると、code-review の hook が最初の push を 1 回止める（同じ作業ツリーでもう一度 push すれば通る / prior-fixes-guide.md の 5 節・GitHub issue #637）。止められたら、呼び出し元のフローに手順があればそれに従い、無ければ回し直すかを利用者に確かめる
- `--since` を付けた回し直しは、記録の後の変更（直した行）を主に見る（Step 1 の `--since` の節）。直した指摘は `prior-fixes.sh record` の記録から `## prior-fixes` に戻るので、`--prior-findings` は要らない
- **回し直すかはこの skill で決めない**。呼び出し元のフロー（issue-workflow の軽量フロー・feature-dev の Phase 7 など）があれば、その手順に従う。単独で起動した回は、利用者が回し直しを指示したときだけ回す。`next=stop` の回に回し直しを勧めない — 回すたびに新しい指摘を直して差分が出るので、上限で止めないと収まらない（11 回続いた実例 / GitHub issue #446）

見送りや `[任意]` が 0 件の群は、その見出しと行ごと書かない。各行は `- ` の箇条で書き、番号つきリストにしない。`[confidence: ...]` / `[severity: ...]` / `ファイル:` の字面を書かない（指摘として集計され、feature-dev の markdown パーサにも拾われる）。

**コミットはこの skill でしない**（設計原則: コミットは Generator 側の `dev-workflow:git-commit-helper` が行う）。コミットへ進むとき（修正を終えた・利用者がコミットを指示した）は、呼び出し元のフロー（issue-workflow の軽量フロー等）があればその次の手順へ戻る。単独で起動した回は、使える skill に `dev-workflow:git-commit-helper` があれば `Skill` tool で起動する（`git commit` を直接打たない。protected branch へ直接コミットする運用のリポジトリでは `--no-protect` を渡す）。無ければ Conventional Commits 形式で論理単位に分けてコミットする

**次は Step 8**（SKILL.md に戻り、その見出しを見る）

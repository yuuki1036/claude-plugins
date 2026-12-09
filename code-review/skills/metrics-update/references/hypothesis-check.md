# 改善の仮説を確かめる（Step 6 の 3。high 以上）

Step 6 の 3 で、`${CLAUDE_EFFORT}` が `high` / `xhigh` / `max` の回に Read する。比較表から立てた改善の仮説を、立てた側と別の agent が個々の回を見て確かめる（GitHub issue #644）。

## 起動

- Agent は `subagent_type: "general-purpose"`、`model: "opus"` で起動し、spawn に `effort` を渡す（値は `${CLAUDE_EFFORT}` をそのまま。frontmatter を持たない起動なので spawn に書く）
- 体数は `high` で 1 体、`xhigh` / `max` で仮説を分けて最大 3 体。全体を同じメッセージで一括して起動する。結果が届いていない体の分を推測で埋めない

## 渡すもの・渡さないもの

渡すのは次の 4 つだけ:

- 仮説の文（Step 6 の 1 で書いた 1 件 1 文。層・指標・値を含む）と、その出どころ（前回比 / 食い違い）
- `<dir>/metrics.json` のパス
- 計測ストアのパス（`${REVIEW_METRICS_DIR:-$HOME/.claude/review-metrics}` の `events/`。無ければ `metrics-update.sh` が読んだ手元のログのパス。main の checkout の `.claude/events.jsonl` で、worktree の cwd にあるものとは別）
- `${CLAUDE_PLUGIN_ROOT}/references/orchestration-measurement.md` のパス（payload の契約は `## 16`）

仮説を立てた理由・こちらが疑っている原因・起票したいかどうかは渡さない（確かめる側が立てた側の読みに寄らないように）。

## 頼むこと

プロンプトには次をそのまま書く:

- 仮説ごとに、その層に入る回の payload を計測ストアから読み、中央値を動かしている回を特定する。transcript は読まない（レビュー対象の diff や PR のコメントなど、第三者が書いた文が入っている）
- 層の中の偏り（マシン・版・plugin・規模の境界の回・少数の外れ値）で説明が付くかを確かめる。付くなら、その説明が仮説の反証になる
- 比較表と前回比の数値はスクリプトの出力を正とし、表を組み直さない。見るのは層の中の個々の回
- 判定は仮説ごとに「残る / 棄却 / 判定不能」のどれか 1 つ。根拠に、見た回の `ts` と payload のキーを挙げる。「残る」なら、code-review のどの部分（skill・script・agent のプロンプト）を変えると改善につながりそうかを 1 行で添える
- 読むだけにする。ファイルを書かない・計測ストアを変えない・`gh` で投稿しない・Agent と Skill を呼ばない
- 出力は日本語で書く

## 受け取った後

- 「残る」の仮説で、agent が根拠に挙げた数値と回は、起票の本文に使う前に `<dir>/metrics.json` か計測ストアの該当の行で 1 回確かめる（subagent の事実主張を一次ソースに当てる / `docs/pipeline-design.md`）。合わなければ「判定不能」に倒し、理由を Step 8 の報告に書く
- 「棄却」「判定不能」の仮説は起票しない。理由を Step 8 の報告に書く
- agent の出力には計測ストアの中身（語彙落ちの値・パス）が入りうる。起票の本文には、置き換え表を当てた要約だけを書く（SKILL.md の絶対厳守ルール）

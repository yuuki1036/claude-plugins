# 組み込みの /code-review で確かめる点

cc-catch-up のレポートの「組み込みの /code-review」の節で使う。Phase 3 の `cc-version-watch.py builtin-callers` が `callers=` を 1 以上返した回だけ読む（作業 repo のスキルが、組み込みの `/code-review` を呼んで、その結果を自分の結果として使っている回）。

組み込みの `/code-review` の中身は公開されていない。CC の版が上がると挙動が変わりうるが、呼び出し側のテストは組み込みを動かさないので、変わっても落ちない。この節は、変わりうる点を版の変わり目で人に見せるためのもの。

## CHANGELOG の項目の拾い方

対象の範囲の CHANGELOG の項目のうち、次のどれかに触れるものを拾う。字面ではなく意味で判断する（言い換えの例: 「forked context」「sub-agent」「agent の model の既定」）:

- `/code-review` そのもの（level・target・フラグ・出力の形・記憶する値）
- skill の起動（Skill tool での呼び出し・fork・`context: fork`・skill から起動した agent）
- subagent のモデルと effort の決まり方（既定のモデル・継承・`CLAUDE_CODE_SUBAGENT_MODEL` など）
- 差分の取り方（upstream・revision range・未コミットの変更）

該当が無ければ、節に「該当なし」と 1 行書く。

## 確かめる点

拾った項目ごとに、次のうち当たるものを並べる。「確かめた版」は、作業 repo の記録（設計書・計測）で分かる範囲だけを書く。分からなければ「未確認」と書く。

| # | 確かめる点 | 見るもの |
|---|---|---|
| 1 | fork が、呼び出した agent のモデルと effort を継ぐか | 呼び出し側の計測に、fork と呼び出した agent のモデルが残っていれば、版ごとに比べる（code-review を使う repo なら metrics-update の、組み込みの CC の版ごとの節）。公開 docs に継承先は書かれていない |
| 2 | 組み込みが読む差分の範囲 | target を省いたときの既定、revision range とパスの指定が今までどおり通るか |
| 3 | level と `--max-findings` を次の呼び出しまで覚えるか | skill から呼んだときに渡した値が、利用者の次の `/code-review` に残るか |
| 4 | 受け付ける引数 | 呼び出し側が渡しているフラグ（`builtin-callers` が見つけた行）の名前と意味が変わっていないか |
| 5 | 拾える指摘の割合 | 呼び出し側の repo に見落としの回帰（有料）があれば、それを挙げる。回すかは人が決める（無人モードでは回さない） |

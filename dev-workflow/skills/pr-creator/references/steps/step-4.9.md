### 4.9 PR の title と body の最終検証（Issue ID の接頭辞・gitignored パス検出）

`gh pr create` を実行する直前に、生成した title と body から gitignored パスを、title からは Issue ID の接頭辞も検出して fail-fast する。一度 PR が public になると内部パス参照は外部から見えてしまうため、文書ルール（厳守ルール参照）だけでなく機械チェックでも防ぐ。本文の確認を設定で省く回は title も利用者に見せずに作るので、ここが公開前の最後の確認になる。

```bash
# $pr_body_file に Step 4.3 で控えた body.md の絶対パス、$ATTACH に Step 4.5 / 4.6 の添付パスを入れる。
# $pr_title には gh pr create に渡す title をそのまま入れる。シングルクォートで囲み、中の ' は '\'' に置き換える
# 1) 本文の検証。BODY_CHECK=ok / ng と理由を出す（ng なら exit 1）
bash "${CLAUDE_PLUGIN_ROOT}/scripts/pr-body-check.sh" "${ATTACH[@]}" < "$pr_body_file"

# 2) title の検証。TITLE_CHECK=ok / ng と理由を出す（ng なら exit 1）
bash "${CLAUDE_PLUGIN_ROOT}/scripts/pr-title-check.sh" "$pr_title" < "$pr_body_file"
```

(1) は `BODY_CHECK=` の行で分岐する。パスの判定は (2) と同じで、git で追跡しているパスと URL の中は数えない。URL の中の日本語の直後に `/` 以外が続くか（`…/設計v2/…` など）、URL に `|` か `'` があると、そこから先をパスとして調べる。URL 由来の `ng` が出たら、その文字を `%` の形にエンコードする。`ATTACH` のパスへの参照 `](<パス>)` は、作成時に URL へ書き換わるので検査しない（`ATTACH` に入れ忘れた参照は検査に掛かる）:

- `BODY_CHECK=ng` → **PR を作成せず**、理由に出たパスを body から除く（または GitHub からクリック可能な URL に置き換える）。`body.md` を直し、このステップを最初からやり直す。`ng` が消えるまで次へ進まない。パスそのものが変更の主題の回は、除かずに下の `--allow-path` を付けてやり直す
- `[advisory]` の行がある → 出たパスがレビュアーの開けないものなら、`ng` と同じく直してやり直す。そうでなければそのまま進む
- `[wording]` の行がある → 手元にしかない文書への言及かもしれない行（行頭の数字は本文の行番号）。PR の作成は止めない。本当にそうなら、参照させずに要点を本文へ書き写してから進む。一般の語としての `knowledge` / `plan`（外部リンク付き・社内 wiki など、クリックできるものを含む）なら無視してよい
- `BODY_CHECK=` の行が出ない → 検証できていない。本文のファイルのパスが正しく、空でないかを確かめる。それでも出なければ、(2) の「1 行目が出ない」と同じに扱う

(2) は `TITLE_CHECK=` の行で分岐する:

- `TITLE_CHECK=ng` → **PR を作成せず**、理由に出た接頭辞かパスを title から除いて、このステップを最初からやり直す。Issue ID は本文側に書く。出た語が Issue ID でない回や、パスそのものが変更の主題の回は、除かずに下の引数を付けてやり直す
- `TITLE_CHECK=ok` で `[advisory]` の行がある → 出た語が Issue ID か、レビュアーの開けないパスなら、`ng` と同じく除いてやり直す。そうでなければそのまま進む
- `TITLE_CHECK=ok` だけ → 進む
- 1 行目（`TITLE_CHECK=`）が出ない → 検証できていない。`${CLAUDE_PLUGIN_ROOT}` を実パス（この文書を Read したパスの、プラグインのルート）に直して再実行する。それでも出なければ、Step 4.93 の 8 行目を `done` にしない

次に当たる回だけ、引数を付ける（`pr-title-check.sh` は title の前、`pr-body-check.sh` は添付のパスの前）。

`--allow-issue-id`（`pr-title-check.sh` だけ。パスの検証は外れない）:

- リポジトリの規約が title に Issue ID の接頭辞を求める（Step 1 の「リポジトリ側が優先できる範囲」）
- 利用者がこの会話で、title に Issue ID を付けるよう明示した
- `ng` の理由に出た語が、Issue ID ではなく製品名か規格名（`RTX-4090` など）だと確かめた。本文に Issue の URL がある語は Issue ID なので、当たらない

`--allow-path`（両方。パスの `ng` を `[advisory]` に下げる。Issue ID の検証は外れない。本文では全部のパスに効くので、出た行を 1 つずつ確かめる）:

- パスそのものが変更の主題で、レビュアーに開かせる参照ではない（`dist/ を git の管理から外す`・`.env を .gitignore に足す` など）。個人のメモや計画のファイル名には付けない

**次は Step 4.93**（SKILL.md に戻り、その見出しを見る）

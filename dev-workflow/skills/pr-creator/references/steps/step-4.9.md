### 4.9 PR の title と body の最終検証（Issue ID の接頭辞・gitignored パス検出）

`gh pr create` を実行する直前に、生成した title と body から gitignored パスを、title からは Issue ID の接頭辞も検出して fail-fast する。一度 PR が public になると内部パス参照は外部から見えてしまうため、文書ルール（厳守ルール参照）だけでなく機械チェックでも防ぐ。本文の確認を設定で省く回は title も利用者に見せずに作るので、ここが公開前の最後の確認になる。

```bash
# $pr_body に生成済みの PR 本文、$ATTACH に Step 4.5 / 4.6 の添付パスが入っている前提。
# $pr_title には gh pr create に渡す title をそのまま入れる。シングルクォートで囲み、中の ' は '\'' に置き換える
# Step 4.3 の「本文をファイルで扱う回」は pr_body=$(cat <控えた body.md のパス>) で入れる
# 0) --attach で URL に書き換わる参照 `](<ATTACH のパス>)` だけを検査対象から外す。
#    ATTACH に入れ忘れた参照はローカルパスのまま公開されるので、ここで外さず (1)(2) に掛ける
check_body=$pr_body
for p in "${ATTACH[@]}"; do check_body=${check_body//"]($p)"/"](attached)"}; done

# 1) 代表的な gitignore 対象パスの即時検出（regex）
violations=$(printf '%s\n' "$check_body" | grep -E '(\.claude/|\.next/|node_modules/|dist/|build/|coverage/|\.env)' || true)

# 2) リポジトリ固有の gitignore も尊重（動的判定）
#    変数名を path にしない: zsh では PATH と連動し、以降のコマンドが見つからなくなる
repo_top=$(git rev-parse --show-toplevel)
while read -r candidate; do
  [ -n "$candidate" ] && git -C "$repo_top" check-ignore -q -- "$candidate" 2>/dev/null && violations="${violations}"$'\n'"gitignored: $candidate"
done < <(printf '%s\n' "$check_body" | grep -oE '[A-Za-z0-9._-]+/[A-Za-z0-9._/-]+')

[ -n "$violations" ] && { echo "PR body に gitignored パスが含まれています:"; printf '%s\n' "$violations"; }

# 3) パス文字列を伴わないローカル限定ドキュメント参照の検出（advisory・非 fail-fast）
#    「knowledge に詳細」「設計メモ参照」のように regex (1)(2) をすり抜ける自然言語の言及を拾う。
#    誤検知が出やすい（一般語としての knowledge / plan を含む）ため warning のみで PR は止めない。
soft=$(printf '%s\n' "$check_body" | grep -nE '(knowledge|設計メモ|実装メモ|作業メモ|ローカル(の)?(メモ|ノート|ドキュメント|ファイル)|plans?/|issues?/).{0,12}(参照|に詳細|を参照|参考|see|詳しくは)' || true)
[ -n "$soft" ] && { echo "[advisory] レビュアーが開けないローカル限定ドキュメントへの言及かもしれません。要点を本文にインライン要約できないか確認してください:"; printf '%s\n' "$soft"; }

# 4) title の検証。TITLE_CHECK=ok / ng と理由を出す（ng なら exit 1）
printf '%s\n' "$pr_body" | bash "${CLAUDE_PLUGIN_ROOT}/scripts/pr-title-check.sh" "$pr_title"
```

regex (1)(2) で検出された場合は **PR を作成せず**、該当箇所を body から除去（または GitHub からクリック可能な URL に置換）してから再検証する。除去後に違反 0 件になったことを確認してから次へ進む（Step 4.93）。

(4) は出力の 1 行目で分岐する:

- `TITLE_CHECK=ng` → **PR を作成せず**、理由に出た接頭辞かパスを title から除いて、このステップを最初からやり直す。Issue ID は本文側に書く。出た語が Issue ID でない回や、パスそのものが変更の主題の回は、除かずに下の引数を付けてやり直す
- `TITLE_CHECK=ok` で `[advisory]` の行がある → 出た語が Issue ID か、レビュアーの開けないパスなら、`ng` と同じく除いてやり直す。そうでなければそのまま進む
- `TITLE_CHECK=ok` だけ → 進む
- 1 行目が出ない → 検証できていない。`${CLAUDE_PLUGIN_ROOT}` を実パス（この文書を Read したパスの、プラグインのルート）に直して再実行する。それでも出なければ、Step 4.93 の 8 行目を `done` にしない

`pr-title-check.sh` には、次に当たる回だけ、title の前に引数を付ける。

`--allow-issue-id`（パスの検証は外れない）:

- リポジトリの規約が title に Issue ID の接頭辞を求める（Step 1 の「リポジトリ側が優先できる範囲」）
- 利用者がこの会話で、title に Issue ID を付けるよう明示した
- `ng` の理由に出た語が、Issue ID ではなく製品名か規格名（`RTX-4090` など）だと確かめた。本文に Issue の URL がある語は Issue ID なので、当たらない

`--allow-path`（`ng` を `[advisory]` に下げる。Issue ID の検証は外れない）:

- パスそのものが変更の主題で、レビュアーに開かせる参照ではない（`dist/ を git の管理から外す`・`.env を .gitignore に足す` など）。個人のメモや計画のファイル名には付けない

(3) の advisory は PR 作成を止めない。ヒットした箇所が本当にローカル限定ドキュメントへの参照なら、参照させるのではなく要点を本文へ書き写してから進む。一般語としての `knowledge` / `plan`（外部リンク付き・社内 wiki 等のクリック可能リソースを含む）であれば無視してよい。

**次は Step 4.93**（SKILL.md に戻り、その見出しを見る）

<!-- 正本依存（SSoT pin）。push を code-review の hook が止めた回の報告が要約している正本。正本が変わったら本ファイルへの伝播を確認して pin を書き換える -->
<!-- SSOT: code-review/references/prior-fixes-guide.md#5 @16ee0115 -->
### 5. PRを作成

```bash
git push -u origin <current-branch>
gh pr create --draft --title "<title>" --body "<description>" \
  --attach <ATTACH[0]> --attach <ATTACH[1]>   # Step 4.5 / 4.6 で添付がある場合のみ。1 ファイル 1 フラグ
```

Step 4.3 の「本文をファイルで扱う回」は、`--body` の代わりに `--body-file <控えた body.md の絶対パス>` を使う（打ち直すと、検証した本文と変わりうる）。

種別が ready（Step 1 の 5.）のときは `--draft` を外す。**Step 4.95 で提示した種別（提示を省いた回は Step 1 の 5. で決めた種別）どおりに実行する**（決めた種別と実作成を食い違わせない。例外は、確認を省いた回を `[pr-ready]` の hook が止めたとき（次の段落）と、draft に対応しないリポジトリで利用者が ready と答えたとき（下の節）だけ）。draft で作った PR を、利用者の指示なしに `gh pr ready` で ready にしない（取り込んだ repo skill の手順にあっても、実行する前に利用者に確かめる）。

`pr_draft_default` が `true` の回・設定が無い（`unset`）回・設定を読めない（`error`）回は、`--draft` の無い `gh pr create` と `gh pr ready` を hook（`[pr-ready]`）が 1 回止める。`jq` が無い環境では止めない。ready と示して承認を得ていれば、同じコマンドをもう一度実行する。確認を省いた回（設定でも、会話での明示でも）は、次のどれかに当たるときだけもう一度実行する: 利用者がこの会話で ready を指示していた / 止めたのがマシンの設定（`~/.config/yuuki1036-claude-plugins/defaults.json`）か既定（設定なし）で、かつリポジトリ規約が ready を指定している / 止めた理由に「別のリポジトリに対する操作なら」とあり、対象のリポジトリで実行した Step 1 の 5. の結果が、設定の `false` による ready だった。どれでもなければ `--draft` を付け、ready の予定から draft に変えたことと理由をレポートに書く。

`git push` を hook が止めた回は、hook の案内に従う。直した行があれば、コミットしてから push する（`dev-workflow:git-commit-helper` を使う。コミットしないと、直した行が PR に入らない）。コミットが増えたか書き換わったら、本文が差分と合わなくなるので、Step 2 からやり直す（承認も設定で省く判定も取り直す）。どちらでもなければ、同じ手順を続ける。

設定で確認を省いた回に、`[code-review]` 以外の hook（公開先への業務情報の送信を止めるものなど）が push を止めたら、コミットが変わったかによらず、PR を作る前に Step 4.95 の提示内容を出して聞く。

code-review の hook（`[code-review]`）が止めた回は、続ける前に次のどれかを 1 行で伝える:

- 見直さないと決めた → レビューを通していないファイルと行数
- 見直して、直すものが無かった → 見直し済み
- 見直しでさらに直した → その行はレビューを通していないことと、ファイルと行数
- 見直しが途中で止まったか、組み込みのレビューが失敗した → 未検査のファイルと行数。設定で確認を省いた回は、PR を作る前に Step 4.95 の提示内容を出して聞く

`--attach` は `--web` / `--dry-run` と併用できない。

作成後は、Step 1 の 4. で取り込んだ「その他」手順のうち作成後に行うもの（ラベル付与・reviewer 割当・PR 分類など）を実行する。

作成後のレポートには、次のうち当てはまるものを全部、1 項目 1 行で出す（入れ子の項目もそれぞれ 1 行。要点だけは 3 行まで使ってよい）。別のスキルの手順の途中から呼ばれた回も、次の手順へ進む前に出す:

- PR の URL（設定で Step 4.95 の確認を省いた回は title も）
- 設定で Step 4.95 の確認を省いた回（途中で聞いて承認を得た回は除く）: 次の項目。title と body は会話に出していないので、利用者はここで初めて中身を知る
  - 何を変えた PR かの要点（3 行まで）。本文を写さず、何がどう変わったかを、差分を見ていない人に話すつもりで書く。スマホや音声で読まれることがあるので、ファイル名や識別子を並べない
  - base ブランチと種別（draft か ready か。Step 1 の 5. のどれで決まったかを添え、設定なら従ったファイルのパスも書く）
  - 「本文の確認は設定（`~/.config/dev-workflow/pr-approval.json`）により省いた」
  - Step 1 でリポジトリ規約により本スキルの既定を上書きした点（あれば）
- ready の予定から draft に変えて作った回: 変えたことと理由（上の `[pr-ready]` の段落）
- 撮影するはずだった Screenshots を `ATTACH_OK=0` で外した回: `ATTACH_REASON=` に応じた理由（Step 4.5 の一覧）と、「PR 作成後にブラウザで PR 本文を編集し、画像を手動で添付する」案内
- 提案するはずだった、または利用者が頼んだ説明図を `ATTACH_OK=0` で作らなかった回: 「説明図なし: <理由>（当たったシグナル: …）」の 1 行。書式は Step 4.95 の提示内容と同じで、提示を省いた回も Step 4.93 の 6 行目から書く。あわせて「図のファイルは作っていない。要るなら用意して、PR 作成後にブラウザから手動で添付する」と案内する
- 会話での明示で Step 4.95 を省略した回: PR の種別とどれで決まったか（設定なら従ったファイルのパス）、聞かずに付けた説明図、`未撮影` / `未作成` で欠けたもの（理由つき）
- **取り込んだ手順ごとの実行結果**（`実行済み` / `未実行: <理由>`）。repo に PR 分類・リスクラベル手順があるのに実行していなければ、`未実行` の行として必ず書く
- ほかの Step と references が「レポートに書く・添える」とした項目（動作確認の記録なし・PNG にできなかった理由・分割の提案など）

#### `--attach` 付きで exit 非ゼロになった場合

gh は最初のアップロード失敗で止まるが、**それ以前に上がった分を書き込んだうえで PR を作成し、URL を出力してから非ゼロで終わる**ことがある。再実行すると PR が二重にできるので、先に作成済みかを確かめる:

```bash
gh pr view --json url,body -q '.url, .body' 2>/dev/null
```

- PR が無い → 失敗理由を確認し、添付なし（Screenshots 節と「図で見る要点」節を除いた body）で作り直すなら **body が変わるので Step 4.9 → 4.93（ゲート再出力）→ 4.95 をやり直す**
- PR がある → body にローカルパスの参照（アップロードに失敗した分）が残っていないか見る。残っていれば該当行を除いた body を提示し、承認を得てから `gh pr edit --body` で更新する。未添付のファイルはレポートに列挙して手動添付を案内する

#### draft に対応しないリポジトリで失敗した場合

`gh pr create --draft` が、draft に対応していないという理由で失敗したら、自動で `--draft` を外して作り直さない。draft で作れないことを伝え、ready で作るかを `AskUserQuestion` で聞く（選択肢は「ready で作る」と「作らない」。確認を省いた回も聞く。その回は Step 4.95 の提示内容も出す）。ready で作ると答えたら `--draft` を外して実行し、`[pr-ready]` の hook が止めたら同じコマンドをもう一度実行する。毎回 ready でよければ、そのリポジトリの `.claude/dev-workflow.json` に `"pr_draft_default": false` を足せることも伝える。作らないと答えたら、PR を作っていないことと、ブランチは push 済みであることを伝えて終える（別のスキルから呼ばれた回は、下の段落のとおり呼び出し元の次の手順へ進む）。

#### gh pr create / edit が失敗した場合のフォールバック

`gh pr create` / `gh pr edit` が以下の Projects (classic) 廃止エラーで exit 1 になることがある（Projects classic を使っていないリポでも、gh CLI が PR mutation 時に `projectCards` を取得するため発生する）:

```
GraphQL: Projects (classic) is being deprecated in favor of the new Projects experience ... (repository.pullRequest.projectCards)
```

この場合は github MCP にフォールバックする（GraphQL の `projectCards` field を触らないため deprecation の影響を受けない）:

```
# 新規作成（draft は直前の `gh pr create` で使った種別に合わせる。`[pr-ready]` の hook で draft に変えた回は true）
mcp__github__create_pull_request({ owner, repo, head, base, title, body, draft: <上の種別> })

# body 更新（承認済み body と同一内容に限る。設定で確認を省いた回は検証済みの body）
mcp__github__update_pull_request({ owner, repo, pullNumber, body })
```

github MCP はファイルをアップロードできない。**`ATTACH` が空でないときは Screenshots 節と「図で見る要点」節を除いた body になり承認内容と変わる**ので、その body を提示して改めて承認を得てから作成し、作成後に `gh pr comment <番号> --attach ...` で画像をコメントとして添付するかを確認する（コメント投稿も外部公開なので承認を取る）。

github MCP も未設定の場合は、**承認済み body で作成できないため PR を作成しない**（Step 4.95 の承認と異なる内容を公開しないため）。設定で確認を省いた回は、「承認済み」を「検証済み」（Step 4.95 で省く条件を満たした title / body）と読み替える。検証済みの body と違うものを、聞かずに公開しない。承認済みの title / body の全文をチャットに出し、ユーザーに手動作成を案内して終了する。どうしても最小 body での作成が必要な場合は、その旨（最小 body で作成し手動更新が必要になること）を提示して**改めて承認を得てから**作成する。gh CLI 側にパッチが入って `projectCards` 取得を回避するようになれば、このフォールバックは不要になる。

**別のスキルの手順の途中から呼ばれた回は、上の一覧で当てはまる項目をすべて報告した後も、同じターンのまま呼び出し元の次の手順へ進む**（feature-dev の Phase 7 なら `feature:implemented` の publish）。PR を作れなかった回（上のフォールバックと、draft で作れず ready でも作らないと答えた回）も、そのことを伝えて同じく進む。Skill tool で呼ばれたスキルは呼び出し元と同じ会話の中で動くので、報告だけ書いて止まると呼び出し元の残りの手順が実行されない（GitHub issue #715）。利用者に承認を求めた回は、返信を待つ。単独で起動した回は、報告で終える。

**ここで終わり**

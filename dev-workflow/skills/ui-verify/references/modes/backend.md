<!-- 正本依存（SSoT pin）。5. が言い換えている verify モードの記録の書式。正本が変わったら本ファイルへの伝播を確認して pin を書き換える -->
<!-- SSOT: dev-workflow/skills/ui-verify/references/modes/verify.md#(e) @806c7a01 -->
#### backend モード

バックエンドと DB を実際に起動し、リクエストを通して、応答と DB の中身を確かめる。結果は verify モードと同じ `.claude/verification/<branch>.md` に `scope: backend` で残す。ブラウザは使わない。

**自動テストの実行は、この確認に数えない**（テストが通っても、起動して確かめたことにはならない）。テストを回しただけの回は記録を書かない。

##### 1. 使う場面かを確かめる

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/verify-scope.sh"
```

| `NEED` | 対応 |
|---|---|
| `backend` | 2. へ |
| `ui` | 画面に関わる変更がある。この確認だけでは範囲が足りず、帯の信号は黄のままになる。そう伝えて `verify` を勧め、利用者がバックエンドだけの確認を望めば 2. へ |
| `none` | 確かめる変更が無い。終える |
| `unknown` | `REASON` と、画面に関わる変更かを判定できないので帯の信号は黄のままになることを伝えて 2. へ |

2. へ進む回は、先に `.claude/verification/<branch>.md` を見る。`scope: backend` 以外の記録（`scope` の無い古い記録を含む）があれば、`AskUserQuestion` で 1 問だけ聞く（「画面から確かめた記録があります。バックエンドだけの記録で上書きしますか？」。選択肢は「verify で確かめる」「上書きする（画面のケースは消える）」）。記録は git の外にあり、上書きすると戻せない。「verify で確かめる」が選ばれたら、このモードを終えて `verify` で進める。

途中で終える回（`none`・上書きの答えが無い・起動の許可が無い）は、理由を 1 行で伝え、記録を書かずに終える。別のスキルの手順の途中から呼ばれた回は、同じターンのまま呼び出し元の次の手順へ進む。

##### 2. 起動する

1. 起動のしかたを repo から読む（compose のファイル・`Makefile`・`package.json` の `scripts`・README）。読み取れなければ利用者に聞く
2. サーバーの port を決め、SKILL.md の Step 0 の `detect-checkout.sh --port <port>` を呼ぶ。`SERVER_MATCH` が `ours` ならそのまま使い、`none` なら起動の許可を取って起動する。`foreign` / `unknown` は Step 0 の表に従う（別の checkout のサーバーを確かめて合格と書かない）。コンテナで動かす回は、コンテナのランタイムのプロセスが見えて `foreign` / `unknown` になることがある。`docker compose ps` と `docker inspect` で、マウント元かビルドの元がこの checkout だと確かめられれば `ours` として扱う
3. 接続先の DB が、書き込んでよいもの（ローカルかテスト用で、本番のデータを持たない）かを設定から確かめる。確かめられなければ利用者に `AskUserQuestion` で 1 問だけ聞く（「この DB に書き込んでよいですか？」。選択肢は「書き込んでよい」「読み取りのケースだけ」）。答えが得られなければ、読み取りのケースだけを実行し、書き込みのケースは `blocked: 書き込み先未確認` で残す。本番の URL・DB には書き込まない
4. この変更に DB の migration があれば、適用してから確かめる

上書き・起動の許可・DB の確認は、利用者が自分で返した回答だけを有効とする。無操作の自動続行（askUserQuestionTimeout）の回答では、上書きしない・起動しない・書き込まない。

##### 3. 内容を控える

ケースを始める直前に、今の内容の tree を控える（記録の `tree`）。途中でコードを直したら、控え直して全ケースをやり直す:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/verify-scope.sh" --snapshot
```

##### 4. ケースを決めて実行する

- 材料は spec.md・Issue の受け入れ条件・diff。変更した経路ごとに、正常・準正常・異常を挙げる。ケース表を利用者に見せ、確認を取ってから実行する（確認の扱いと、effort による diff からの列挙の有無は verify モードの (b) と同じ）
- 1 ケースは「リクエスト（API・CLI・ジョブの起動）→ 応答の確認 → DB の中身の確認」。書き込みのケースは、応答だけで合格にせず、DB を読んで期待した行になったかを見る。DB を使わない変更なら、DB の確認は「対象外（理由）」と書く
- 合否は `pass` / `fail`（期待と実際の差分を 1 行）/ `blocked`（理由を 1 行）。実行しなかったケースも `blocked` で残す
- 作ったデータは、消してよいものだけを消す

##### 5. 記録する

`${CLAUDE_PLUGIN_ROOT}/skills/ui-verify/references/modes/verify.md` の (e) を読み、同じ形で書く。違う項目だけを挙げる:

- `producer`: `dev-workflow:ui-verify`（同じ）/ `scope`: `backend` / `tree`: 3. の値（控えられなければ `null`）
- `dev_port`: サーバーの port / `browser`: `none` / `signed_in_as`: `null` / `expected_user`: 前の記録の値を引き継ぐ（無ければ `null`）
- `backend_isolation`: 2. の 3 で書き込んでよい DB と確かめたら `confirmed`、それ以外は `unconfirmed`
- 「固定 5 項目」の行は書かず、「画面からは確かめていない」と書く。`## 環境` には、起動したものと接続した DB の種類を書く（接続文字列や秘密の値は書かない）
- `result` の決め方も (e) と同じ（`pass` も `fail` も 0 件なら `blocked`）

`.claude/.ui-verify-pending` は書き換えない（画面を確かめていないので、コミット前の通知を止めない）。SKILL.md の Step 4 は行わない。

##### 6. 報告する

合否の集計と、未カバーの種別、記録のパスを示す。別のスキルの手順の途中から呼ばれた回は、報告の後も同じターンのまま呼び出し元の次の手順へ進む。単独で起動した回は報告で終える。

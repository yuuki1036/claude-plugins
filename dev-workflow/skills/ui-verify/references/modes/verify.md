#### verify モード（実機 E2E）

正常・準正常・異常系を実機ブラウザで通し、合否と証跡を `.claude/verification/<branch>.md` に残す。手順は「基盤選択 → ケース列挙 → 実行と判定 → 証跡 → 記録」（`--caller` のときは最後に → 呼び出し元への結果）。

##### (a) ブラウザ基盤の選択

**基盤は chrome-devtools**（2026-12-11 決定 / ADR-20261211182534）。Claude Browser（デスクトップアプリのブラウザ pane）は使わない。Claude in Chrome（mcp__claude-in-chrome__*）は、利用者が依頼でそれを名指ししたときだけ chrome-devtools の代わりに使う。接続は `userConfig.browser_connect`、空（未設定）ならリポジトリの `.claude/dev-workflow.json` の `browser_connect` で決まる:

| `browser_connect` | 起動のされ方 | 記録の `browser` |
|---|---|---|
| `default`（どちらにも無い回も同じ） | 起動ラッパがいつも `--isolated` を付ける。起動のたびに空の一時プロファイルを作り、ブラウザを閉じると消える。別のセッションと取り合わない | `chrome-devtools(isolated)` |
| `autoConnect` | 実 Chrome のログイン状態につなぐ（Chrome 144 以上。chrome-devtools-mcp が 1.7.0 未満か版が分からなければ `--isolated` に落ちる） | `chrome-devtools(autoConnect)` |
| `userDataDir=<path>` | 指定したプロファイル（永続）。別のセッションが掴んでいれば SKILL.md の「既存のブラウザがプロファイルを掴んでいるとき」を通る | `chrome-devtools` |

- chrome-devtools を起動できないとき（npx が無い・接続に失敗した・既存のブラウザを止めなかった・`HOLDER_SESSION=unknown`・`LOCK=foreign-host` / `LOCK=unknown`）は、ほかの基盤へ落とさず全ケースを `blocked`（理由 1 行）で残す。名指しの Claude in Chrome が未接続・別アカウントのときも同じ
- 記録の `browser` は、起動前の status（SKILL.md の `chrome-profile-lock.sh status`）の `DIR_SOURCE` から写す: `isolated` → `chrome-devtools(isolated)` / `autoConnect` → `chrome-devtools(autoConnect)` / `userDataDir` と、失敗の後に `--dir` で見直した回 → `chrome-devtools`。status に command の本文の userConfig の値を渡さなかった回は、userConfig だけで設定した接続方式が `isolated` と読まれる（SKILL.md の `<browser_connect の値>`）。`autoConnect` の版落ちで実際は `--isolated` で起動した回も、status は版を見ないので `chrome-devtools(autoConnect)` と書く（実 Chrome 向けの歯止めが掛かる側に外れる）

**スクショが要るかを決める**（(d) の撮影だけに効く。上から順に、最初に当たったものを採る）:

1. 引数 `--screenshot=need|none` があればその値
2. 依頼（呼び出し元の引数・ユーザーの発話・Issue 本文）に証跡・スクショ・PR 添付・動画の指定があれば「要る」
3. それ以外は「要らない」

- tune / snap は撮影そのものが目的なので、常に chrome-devtools を使う。PR に添付するスクショは pr-creator の Step 4.5 が選ぶ: このチェックアウトが今のブランチに切り替わった後に撮った snap / verify / tune のディレクトリがあればその最新を使い、無ければ snap で撮る（判定は `scripts/pick-screenshot-dir.sh`）
- **chrome-devtools を使う回は、最初の chrome-devtools のツール呼び出しの前に**「既存のブラウザがプロファイルを掴んでいるとき」（SKILL.md の `## MCP Tool の使い方`）の status を 1 回見る（default と `autoConnect` は `LOCK=none` が返るだけ）
- 認証の要否は、対象 URL を開いてログイン画面（`/login` `/signin` へのリダイレクト、password 型 input）を検知して決める。事前にユーザーへ聞かない。どの基盤でもログイン画面で止まったら、ユーザーにログインを依頼して続行する（パスワードは入力しない）。default（`--isolated`）は起動のたびに空のプロファイルなので、認証が要る画面は毎回ログインを頼む（同じブラウザを閉じるまではログイン状態が残る）
- `--autoConnect` を使うには `userConfig.browser_connect` か、リポジトリの `.claude/dev-workflow.json` の `browser_connect` を `autoConnect` にする。ADR-20260831 の privacy posture から既定では実プロファイルに繋がない
- **Claude in Chrome はスクショをファイルに保存できない**。名指しで Claude in Chrome を使う回にスクショが要るなら、E2E の操作と合否判定だけを行い、証跡は (d) で別途撮るか「証跡なし」と記録する
- Claude in Chrome は利用者の実 Chrome プロファイルにつながる。スクショを保存しないので raw URL の懸念（ADR-20260831）は当たらないが、書き込み系は (c) の実 Chrome の歯止めの対象（ADR-20261211182534）
- **期待ユーザーの確認**（アカウント切替対策）: E2E 起動時にユーザーへ 1 回「どのアカウントでログイン中か」を確認し、`expected_user` として verification.md に記録する。最初のケースで画面の表示ユーザー名を読み取り `signed_in_as` に記録し、`expected_user` と照合する。違えば停止して報告（自動で切り替えない）。表示名が読めない場合はその旨を記録し、意図したアカウントかを起動時に確認する。確認は利用者が自分で返した回答だけ。無操作の自動続行（askUserQuestionTimeout）の回答は確認とみなさず、`expected_user` を null のまま記録する（自動続行の回答を期待ユーザーとして書かない。2 回目以降の実行に引き継がれる）。この回は照合できないので、サマリに `期待ユーザー未確認` と書く（`--caller` の回も省かない）

##### (b) ケース列挙

次の順に材料を集めて 1 つのケース表に統合する。各ケースは `id` / `種別`（正常/準正常/異常）/ `手順` / `期待結果` / `列挙元` を持つ。

| 列挙元 | 探し方 |
|---|---|
| spec.md | `features/**/spec.md` を Glob。diff で触ったモジュールの Feature / Scenario / 同値分割表の各行 |
| Issue 本文 | `.claude/indie/*/issues/*.md` / `.claude/linear/*/issues/*.md` をブランチ名で照合。受け入れ条件・エッジケース |
| diff 推定 | 追加されたバリデーション・分岐・エラーハンドリング・空配列判定の反対側 |
| 固定 5 項目 | 入力エラー / 空状態 / 権限なし / 通信失敗 / 二重送信。該当しない項目は「対象外」と明記して残す |
| 呼び出し元 | `--targets` の各 path を 1 ケース（種別 正常・期待「表示され、console error 0・network 4xx/5xx 0」）。`--require` があって `--targets` が無ければ `http://localhost:${DEV_PORT}/` を 1 ケースにする |

事前判定が `no` で `--require` か `--targets` がある回は、ケース表を列挙元「呼び出し元」のケースだけにし、準正常 / 異常が 0 件の理由は「UI 変更なし（runtime smoke のみ）」と書く。

**effort 分岐**: 実行時の effort は Bash の `printenv CLAUDE_EFFORT` で取る（このファイルは Read で読むので、本文に変数を書いても展開されない。空なら `medium` として扱う）。`low` / `medium` は spec + Issue + 固定 5 項目。`high` 以上で diff 推定も加える。「呼び出し元」の行は effort に関わらず入れる。

列挙したケース表はユーザーに提示して確認を取ってから実行する（削る・足す）。確認は利用者が自分で返した回答だけ。無操作の自動続行（askUserQuestionTimeout）の回答は確認とみなさず実行しない（全ケースを `blocked: ケース表の確認なし` で残す。`--caller` の回も省かない）。この回は pending flag を `verified-snap` で上書きしない（UI を変えた後なら `unverified` のまま残る。(e) の最後の行）。

**coverage 宣言（列挙時に必須）**: ケース表と一緒に次の 2 表を出す。正常系だけのケース表を黙って確定させないためのゲートで、準正常 / 異常が 0 件なら件数ではなく**理由**を書く（「該当なし」では通さない。どの入力・どの失敗経路を候補として見て落としたかを 1 行）。

| 種別 | 件数 | ケース id |
|---|---|---|
| 正常 | n | … |
| 準正常 | n | …（0 件なら理由） |
| 異常 | n | …（0 件なら理由） |

| 固定 5 項目 | 該当 | ケース id / 対象外の理由 |
|---|---|---|
| 入力エラー | yes/no | … |
| 空状態 | yes/no | … |
| 権限なし | yes/no | … |
| 通信失敗 | yes/no | … |
| 二重送信 | yes/no | … |

##### (c) 実行と判定

最初のケースの直前に、今の内容の tree を控える（(e) の `tree`）。途中でコードを直したら、控え直して、直した内容で全ケースをやり直す（帯は、この tree の後で動作に関わる変更があるかを見る）:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/verify-scope.sh" --snapshot
```

- ケースごとに `navigate → 操作 → 期待結果の確認 → console/network のエラー収集 → 撮影` を回す
- 合否は 3 値: `pass` / `fail`（期待と実際の差分を 1 行）/ `blocked`（認証・環境で実行できなかった）
- 列挙元が「呼び出し元」のケースは、console error か network 4xx/5xx が 1 件でもあれば `fail`
- **列挙した全ケースに verdict を付けてから完了する（必須）**。実行しなかったケースは空欄ではなく `blocked` + 理由 1 行で残す。正常系だけ通して打ち切る場合も、残りの準正常 / 異常を `blocked` として表に残す（省略すると「通した」と区別できない）
- 完了時に種別ごとの verdict 集計（例: 正常 3 pass / 準正常 1 pass 1 blocked / 異常 0 件）を出す。**種別単位で「0 件 または 1 件も pass していない」ものを判定し、該当する種別だけを `未カバー: <種別>（理由）` としてサマリと verification.md の両方に明記する**（例: 異常=0 件で準正常は pass なら `未カバー: 異常（…理由）`）。全種別がカバー済みなら `未カバー: なし`。pr-creator がこの行を PR 本文へ転記する
- **書き込み系（フォーム送信・削除・確定）の歯止めは 2 段**:
  - 本番 URL では一切書き込まない（従来どおり）
  - `--autoConnect` / Claude in Chrome（どちらも利用者の実 Chrome プロファイル）では破壊的操作を**既定 blocked**。dev server の backend が隔離環境（テスト DB / seed データ）だとユーザーが 1 回確認したときだけ解禁し、verification.md の `backend_isolation: confirmed` に記録する。確認は利用者が自分で返した回答だけで、無操作の自動続行（askUserQuestionTimeout）の回答は確認とみなさず `unconfirmed` とする（`--caller` の回も省かない）。確認が取れなければ読み取り系のみ実行し、破壊的ケースは `blocked: 書き込み先未確認` で残す
- 二重送信は連打せず「送信直後にボタンの disabled / 二重リクエストの有無を network で確認」

##### (d) 証跡撮影（E2E とは別係）

- スクショは (a) で「要る」と決めた回だけ撮る。要らない回は撮らず、ケース表の証跡列は `-`。要る回は、基盤が chrome-devtools なら `take_screenshot(filePath=.claude/screenshots/verify-<timestamp>/<case-id>.png)`。名指しの Claude in Chrome の回は Storybook があればその story を chrome-devtools で開いて撮る。撮れなければ「証跡なし（理由）」
- 動画: ユーザーが要求したケース、または `fail` したケースで Playwright recordVideo（webm）。認証画面は chrome-devtools 側 cookie から storageState を生成
- **最小形は「スクショが要る回は chrome-devtools で撮る。要らない回と、名指しの Claude in Chrome の回は証跡なし」**。Storybook 再現・Playwright 動画は必要になった回に足す
- **autoConnect / 実 Chrome の証跡は実ユーザー情報を含みやすい**ので、既定で PR 添付対象外（ローカル保持）とし、PR 添付は dev アカウント画面に限りユーザー承認で opt-in する（pr-creator の機密チェックと重ねる）

##### (e) verification.md への記録

`.claude/verification/<branch>.md` に次を書く（Shared State 規約の frontmatter 必須）:

```markdown
---
shared_state_type: verification
producer: dev-workflow:ui-verify
consumers: [dev-workflow:pr-creator, dev-workflow:verify-band]
schema_version: 3
last_updated: <ISO8601>
branch: <branch>
base: <base-branch>
head: <commit sha>
tree: <(c) で控えた tree。控えられなければ null。head など別の hash を代わりに書かない>
result: pass | fail | blocked（ケース全体。fail が 1 件でもあれば fail、pass も fail も 0 件なら blocked）
scope: full | screen（backend モードの記録は backend）
checkout: main | worktree
toplevel: <Step 0 の TOPLEVEL>
dev_port: <Step 0 の DEV_PORT>
server_match: ours | none（自分で起動した）
browser: chrome-devtools(isolated) | chrome-devtools(autoConnect) | chrome-devtools | claude-in-chrome
expected_user: <起動時に確定した期待ユーザー or null>
signed_in_as: <表示ユーザー名 or null>
backend_isolation: confirmed | unconfirmed
---

## ケース
| id | 種別 | 手順 | 期待 | 結果 | 証跡 | 列挙元 |
|----|------|------|------|------|------|--------|

## カバレッジ
| 種別 | 件数 | pass | fail | blocked |
|------|------|------|------|---------|
| 正常 | | | | |
| 準正常 | | | | |
| 異常 | | | | |

固定 5 項目: 入力エラー <ケース id or 対象外の理由> / 空状態 … / 権限なし … / 通信失敗 … / 二重送信 …
未カバー: <なし | 準正常・異常 等。0 件の種別はここに理由つきで残す>

## 環境
- dev server / console error / network 4xx-5xx

## 未実施
- <ケース id と理由>
```

- `scope` は、どこまで起動して確かめたか。帯は、変更に要る範囲より狭ければ黄にする:
  - `full`: 画面の操作が、実際に動いているバックエンドと DB まで届いた。変更にバックエンドのファイルがある回は、この checkout のバックエンドを動かしたときだけ `full` とする（共有の開発環境につないだ画面では、変更したバックエンドを確かめていない）。バックエンドも DB も持たないアプリは、画面を操作すれば `full`
  - `screen`: 画面は操作したが、バックエンドを mock で置き換えた・動いていなかった・変更したバックエンドとは別のものにつながっていた
  - 届いたかは、network に出たリクエストの宛先と応答で確かめる。確かめられなければ `screen` と書く
- 2 回目実行は上書きする（最新の head が正）。ただし `expected_user` は消さず引き継ぐ
- `browser` の値は (a) の写し方で決める。前の版が書いた `browser-pane` は読み手がそのまま表示するので、書き換えない
- 出力先を作る: `mkdir -p .claude/verification` し、`.claude/verification/.gitignore` に `*` を書く（初回のみ）
- 記録後に pending flag を `verified-snap` で上書きする（SKILL.md の Step 4 参照）。ただし pass も fail も 0 件の回（全ケースが `blocked`。ケース表の確認が無かった回を含む）は上書きしない（UI を変えた後なら `unverified` のまま残る。何も確かめていないのに commit 前の gate hook を黙らせない）

##### (f) 呼び出し元への結果（`--caller` のときだけ）

応答の**最後に**、この順で 5 行を出す（呼び出し元はこの行だけを読み、verification.md は読まない）:

```
UI_VERIFY_RESULT=pass|fail|blocked|skipped
UI_VERIFY_REASON=<1 行。skipped / blocked の理由、fail なら fail したケース id。pass なら空>
UI_VERIFY_BROWSER=chrome-devtools(isolated)|chrome-devtools(autoConnect)|chrome-devtools|claude-in-chrome|none|unselected
UI_VERIFY_RECORD=.claude/verification/<branch>.md|none
UI_VERIFY_UNCOVERED=<verification.md の「未カバー:」の値。なしは none>
```

| `UI_VERIFY_RESULT` | 条件 |
|---|---|
| `skipped` | ブラウザを開かなかった（事前判定が `no` で `--require` も `--targets` も無い／Web フロントエンドを検出できず `--targets` も `--require` も無い） |
| `blocked` | fail 0 件かつ pass 0 件（基盤なし・dev server の起動不許可・ログイン待ちなど） |
| `fail` | fail が 1 件以上 |
| `pass` | fail 0 件かつ pass 1 件以上 |

- `skipped` の回は verification.md も pending flag も書かない（`UI_VERIFY_RECORD=none`）
- `UI_VERIFY_BROWSER` は `skipped` なら `none`。`blocked` で基盤を選ぶ前に止まった回（dev server の起動を断られた等）は `unselected` で、verification.md を書かない（`UI_VERIFY_RECORD=none`）。`blocked` の `none` は「基盤を選ぼうとして使えるものが無かった」（chrome-devtools を起動できなかった。名指しの Claude in Chrome が使えなかった回を含む）に限る（呼び出し元はこの回だけを手動の確認に回す）

##### 5 行の後: ターンを終えない（`--caller` のとき）

(f) の「応答の最後に」は ui-verify の出力の最後という意味で、ターンの終わりではない。5 行を出した後も**ターンを終えず**、呼び出し元（feature-dev の Phase 5.5・軽量フローの Step 3）の手順へ戻り、`UI_VERIFY_RESULT=` の分岐から同じターンで続ける。止まると呼び出し元の self-review 以降が消える（GitHub issue #697）。Step 3 まで通した回は、ui-verify の Step 4（撮影結果の後処理）を先に済ませ、(f) の 5 行を最後に出してから戻る（先に戻ると、初めて撮った repo で `.claude/screenshots/.gitignore` が書かれない。5 行を後に回すのは、呼び出し元が応答の最後の 5 行を読むため）。利用者が `--caller` を付けて直接呼んだ回（戻る先の手順が無い）は、5 行で終えてよい。直接呼んだ回とは、この会話で呼び出し元の手順の途中ではない回をいう。この節を (f) の中に置かないのは、(f) が feature-dev と issue-workflow の要約の正本で、(f) を変えると両方の要約を確かめ直すことになるため（2026-12-19 決定）

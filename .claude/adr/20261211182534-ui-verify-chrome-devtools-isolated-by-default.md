---
id: 20261211182534
status: accepted
phase: current
last-validated: 2026-12-11
supersedes: ["20261020221214"]
superseded-by: null
append_only: true
tags: [architecture, dev-workflow, ui-verify, mcp, browser, e2e]
---

# ADR-20261211182534: ui-verify の画面の操作は chrome-devtools に寄せ、既定の接続はいつも一時プロファイル（--isolated）で起動する

## ステータス

accepted（2026-12-11）。ADR-20261020221214（verify の基盤をスクショの要否で選び、要らない回は Claude Browser → Claude in Chrome → chrome-devtools の順。chrome-devtools の既存ブラウザは利用者の確認を取ってから止める）を supersede する。

2027-01-02 に、決定 3 のうち「`--autoConnect` は `browser_connect` で選んだ人だけが使う」を改めた（末尾の追記）。ほかの決定は変えていない。

## コンテキスト / 背景

- 2026-12-11 決定（利用者）: 画面の操作は原則 chrome-devtools で行い、Claude Browser（デスクトップアプリのブラウザ pane）は使わない。別のセッションが既定のプロファイルを使っているときは、止めるかを確かめずに一時プロファイルで chrome-devtools を起動する（GitHub issue #684）
- ADR-20261020221214 が Claude Browser を第 1 にしたのは、chrome-devtools-mcp の既定のプロファイル（`~/.cache/chrome-devtools-mcp/chrome-profile`）が全セッションで共有され、同時に 1 ブラウザしか使えないためだった。同 ADR は `--isolated` を既定にする案を「永続プロファイルのログイン状態を毎回失い、認証画面の動作確認が常にログイン待ちで止まる」として却下していた
- chrome-devtools-mcp の `--isolated` は、起動のたびに一時的な user-data-dir を作り、ブラウザを閉じると消す（`src/config/browser-options.ts`・`docs/configuration.md`）。既定のプロファイルが使用中のときのエラーは `The browser is already running for <dir>. Use --isolated to run multiple browser instances.`（`src/BrowserManager.ts`）で、公式の docs も独立した複数のセッションを同時に動かすときに付けるよう案内している（`docs/advanced-usage.md` の Concurrent sessions）。開発機の 1.16.0 の `--help` にも載っている
- 起動ラッパ（`dev-workflow/scripts/launch-chrome-devtools.sh`）が引数を決めるのは MCP の起動時（セッション開始時）の 1 回だけで、ブラウザが起動するのは最初のツール呼び出しのとき。開始時に空いていたプロファイルも、後から別のセッションに掴まれうる

## 決定

1. **verify の基盤は chrome-devtools にする**（tune / snap は今までどおり chrome-devtools）。Claude Browser は基盤から外し、ui-verify の allowed-tools からも外す。Claude in Chrome は利用者が依頼で名指ししたときだけ chrome-devtools の代わりに使う
2. **`browser_connect` が default のときは、起動ラッパがいつも `--isolated` を付ける**。開始時に使用中かを見て付ける形にはしない。`autoConnect` が版落ち（chrome-devtools-mcp が 1.7.0 未満か版が分からない）した回も `--isolated` に落とす。`autoConnect`（`--isolated` と conflicts）と `userDataDir=<path>`（利用者の明示指定）には付けない
3. **認証が要る画面は、一時プロファイルのブラウザで利用者に毎回ログインしてもらう**（パスワードは入力しない）。`--autoConnect` は `browser_connect` で選んだ人だけが使う（ADR-20260831120000 の privacy posture を保つ）。同じブラウザを閉じるまではログイン状態が残る
4. **chrome-devtools を起動できないときは、ほかの基盤へ落とさず blocked にする**。全ケースを `blocked`（理由）で残し、`--caller` の回は `UI_VERIFY_BROWSER=none` を返す（呼び出し元の契約は変えない）
5. **記録の `browser` 欄で一時プロファイルの回を区別する**: `chrome-devtools(isolated)` を足す。`browser-pane` は今後書かない（前の版が書いた値は読み手がそのまま表示する）。値は起動前の status（`chrome-profile-lock.sh status`）の `DIR_SOURCE` から写す
6. **`chrome-profile-lock.sh` は default をプロファイルを見ない側に読む**（`DIR_SOURCE=isolated` / `LOCK=none`）。既存のブラウザを止める確認（ADR-20261020221214 の決定 2: 利用者の明示確認の後だけ止める・self と unknown は拒否・SIGTERM だけ）は、`userDataDir=<path>` の回と、呼び出しが `already running` で失敗した後の回に残す
7. Claude in Chrome は実 Chrome の書き込みの歯止めの対象のまま（ADR-20261020221214 の決定 3 を引き継ぐ）。PR に添付するスクショは pr-creator の Step 4.5 が選ぶ: 今のブランチで撮った snap / verify / tune のディレクトリ（このチェックアウトが今のブランチに切り替わった後の mtime を持つもの。判定は dev-workflow の `scripts/pick-screenshot-dir.sh`）があればその最新を使い、無ければ snap で撮る

## 影響 (Consequences)

- **良い影響**: 既定では別のセッションとプロファイルを取り合わず、止めるかの確認も出ない。基盤が chrome-devtools 一本になり、tool 名・引数形のドリフトを 1 系統だけ抱えればよい（ADR-20260831120000 の懸念）。どの回もスクショを保存できる
- **悪い影響**: 既定のプロファイルのログイン状態を使わなくなり、認証が要る画面は起動のたびにログインを頼む（ADR-20261020221214 が却下した理由をこの決定で受け入れた）。永続させたい人は `userDataDir=<絶対パス>` を指定する。Claude Browser のゼロインストールの利点を失い、chrome-devtools を起動できない環境（npx が無い等）では verify が blocked になる。userConfig の値は MCP プロセスにだけ渡るので、ui-verify は command の本文に置き換わった値を status に渡す。SKILL.md だけを読んだ回は渡らず、userConfig だけで `autoConnect` にした回が `browser` 欄に `chrome-devtools(isolated)` と書かれ、(c) の書き込みの歯止めも効かない。`autoConnect` の版落ちで実際は `--isolated` で起動した回は、逆に `chrome-devtools(autoConnect)` と書かれる（歯止めが掛かる側）。プラグインを更新しても、動いているセッションの MCP は古い起動ラッパ（`--isolated` なし）のまま
- **トレードオフ**: ログイン状態の永続と、複数セッションの同時の動作確認とを天秤にかけ、後者を既定にした。誤停止の防止（決定 6 のスクリプトの拒否）は、確認が出うる回に縮めて残した

## 適用方法 (Enforcement)

- 決定 2 は起動ラッパのコードにあり、`.claude-plugin/scripts/tests/test_dev_workflow_launch_chrome_devtools.py` が引数の組み立て（default・未知の値・版落ちで `--isolated` が付き、`autoConnect`・`userDataDir` には付かない）を固定する
- 決定 6 は `chrome-profile-lock.sh` のコードにあり、`.claude-plugin/scripts/tests/test_dev_workflow_chrome_profile_lock.py` が実プロセスで固定する（default では既定のプロファイルを掴む別セッションのブラウザを held と読まず、`stop` でも止めない）
- 決定 1 の allowed-tools と決定 5 の値の集合（(e) の `browser:` と (f) の `UI_VERIFY_BROWSER=`）の整合は文言の回帰テストで固定する
- 「Claude in Chrome は名指しのときだけ」「起動できなければ blocked」は依頼の読み取りを含むので機械強制しない（ui-verify の verify.md (a) の手順に置く）

## 検討した代替案

- **ADR-20261020221214 のまま（スクショの要否で選び、要らない回は Claude Browser を第 1）**: 2026-12-11 の利用者の決定（画面の操作は chrome-devtools・Claude Browser は使わない）に合わない
- **起動ラッパが開始時に既定のプロファイルが使用中かを見て、使用中のときだけ `--isolated` を付ける**: 開始時に空いていても後から別のセッションが掴むと最初の操作が失敗し、セッションを開き直すまで blocked になる。hub と複数のセッションが並ぶ使い方で起きやすい（利用者が 2026-12-11 に却下）
- **`userDataDir=<path>` にも `--isolated` を付ける**: 利用者の明示指定（永続プロファイルを使いたい）を潰す
- **認証が要る画面で `autoConnect` を勧める**: 実プロファイルにつなぐ経路を既定の流れに入れることになり、ADR-20260831120000 の privacy posture から外れる（利用者が 2026-12-11 に「毎回ログインを依頼」を選んだ）

## 関連

- 関連 ADR: ADR-20261020221214（supersede）/ ADR-20260831120000（privacy posture・`--autoConnect` と `--isolated` の conflicts）/ ADR-20261102225822（checklist の `ui: true` の項目は chrome-devtools 固定。この決定で全回に広がる）
- 関連 Issue: GitHub issue #684（帯の表示は別の issue で扱う）
- 関連 design doc: なし
- 関連 knowledge: なし

## 追記（2027-01-02）: リポジトリの設定だけでも `autoConnect` を使う

決定 3 のうち「`--autoConnect` は `browser_connect` で選んだ人だけが使う」を、次のとおり改める（2027-01-02 決定・利用者）。一時プロファイルを既定にすることと、認証が要る画面で毎回ログインを頼むことは変えない。

- **今の決定**: userConfig の `browser_connect` が未設定なら、リポジトリの `.claude/dev-workflow.json` の `browser_connect` に従う。そこが `autoConnect` なら、自分で選んでいない人の ui-verify も、ログイン済みの実 Chrome につながる。避けたい人は userConfig に `default` と書く（リポジトリの設定より優先する）。どちらにも無ければ、これまでどおり `--isolated` で起動する
- **経緯**: 以前は userConfig の既定が `default` だったので、未設定の回も値が入り、リポジトリの設定は読まれなかった。GitHub issue #870 で既定を空にして読まれるようにした結果、決定 3 と食い違った。利用者に確かめ、実装をそのまま採ると決めた
- **受け入れた影響**: `autoConnect` をコミットしたリポジトリでは、本人が選ばなくても実プロファイルにつながる。ADR-20260831120000 の privacy posture は、どこにも設定が無い回の既定としてだけ残る
- **適用方法**: 読む順は `dev-workflow/scripts/lib/browser-connect.sh` にあり、`.claude-plugin/scripts/tests/test_dev_workflow_launch_chrome_devtools.py` が固定する。実 Chrome につながりうることと避け方は、`browser_connect` の説明（plugin.json）と dev-workflow の README に書いてある

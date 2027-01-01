# ブランチの作成（start / issue-create / follow-up 共通の手順）

Issue のブランチをまだ切っていないとき、start（Phase F7 ほか）・issue-create（Phase 7）・follow-up の promote（Phase P6.5）はこの手順でブランチを作る。今のチェックアウトで切るか、worktree に分けてセッションごとそこへ移るかを決める（GitHub issue #280）。start の Phase F2.5 が既存の worktree へ移るときも 4 と 5 を使う（既存の作業の見つけ方は `${CLAUDE_PLUGIN_ROOT}/skills/start/references/existing-work.md`）。

## 0. 対象とブランチ名

今のブランチ名に `{ISSUE-ID}` が含まれていれば、ブランチは作成済みなので何もしない。start の Phase F2.5 が既存のブランチ（ローカル / origin）を見つけた回は、`{BRANCH}` をその名前（`origin/` は外す）にして新しい名前を作らない。

ブランチ名は `{BRANCH}` = `{type}/{ISSUE-ID}-{description}`:

- type は Issue の type から: bugfix → `fix`、feature → `feat`、investigation → `investigate`、debt → `chore`、idea → `feat`（follow-up の type）
- description はタイトルから作る短い英語の kebab-case
- 例: `feat/MYAPP-3-add-auth`、`fix/TEAM-123-fix-typo`

## 1. 状態を取る

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/branch-setup.sh" status --carry "{Issue ファイル}"
```

`--carry` には、新しいブランチへ持っていくデータファイルを、repo の root からの相対パスで 1 つずつ渡す: この Issue の Issue ファイル、BACKEND=local なら `{DATA_DIR}/{slug}/counter.txt`、follow-up の promote なら follow-up ファイルも。gitignore している repo でも渡してよい（起点で追跡しているファイルだけを持っていき、ほかは無視する）。

出力の `dirty`（未コミットの変更の行数）・`ahead`（今の HEAD にあって既定ブランチに無いコミットの数。数えられなければ `-`）・`base`（新しいブランチの起点。既定ブランチが分からなければ空）・`overlap`（未コミットの変更と、`base` でだけ追跡している手元のファイルのうち、`base` を起点に切るとぶつかりうるものの数。`--carry` のファイルは数えない。数えられなければ `-`）・`in_worktree`・`branch`・`main_root` を控える。

## 2. 作り方を決める

**AskUserQuestion** で 1 回だけ聞く。推奨は `dirty` と `ahead` で決める（`ahead` を見るのは、`{BRANCH}` を新しく作る回だけ。既存のブランチへ移る回は `dirty` だけで決める）:

- `dirty` が 1 以上 → **worktree を推奨**。今のチェックアウトで `git checkout -b` すると、別の作業の未コミットの変更が新しいブランチに持ち越される
- `ahead` が 1 以上 → **worktree を推奨**。今のブランチに別の作業のコミットがある（親 Issue のブランチで子 Issue を始める回も同じ）
- どちらにも当たらない → 今のチェックアウトを推奨。`ahead=-` もここに入れ、question に「今のブランチに別の作業のコミットがあるかは確かめられなかった」を添える

`ahead` が 1 以上でも、次の回は扱いを変える:

- **今のコミットがこの Issue のもの**（start の `WORK_STATE` が `here` / `moved` で、今が detached HEAD）→ `ahead` を 0 として扱い、今の HEAD から切る（worktree なら 3 のコマンドに `--base "$(git rev-parse HEAD)"` を付ける）。既定ブランチから切ると、この Issue のコミットがどのブランチからも辿れなくなる
- **上のほかで、今が detached HEAD** → question に「今は detached HEAD なので、新しいブランチに入れないコミットは、ほかのブランチに無ければ辿れなくなる」を添える。この Issue のコミットだと言われたら、下の「前の作業の上に積む」と同じに切る
- **`overlap` が 1 以上**（1 つ目に当たる回を除く） → 「このチェックアウトで切る」を選択肢から外し、question に「未コミットの変更 {overlap} 件が `{base}` の内容とぶつかるおそれがあるので、今のチェックアウトで切る選択肢は出しません」を添える。未コミットの変更がこの Issue の実装で、worktree も出せない回は、前の作業の上に積む・自分で片付ける、のどちらにするかを聞く

**前の作業の上に積むのは、利用者がそう言った回だけ**。こちらから出すのは、今のチェックアウトで切れず、未コミットの変更がこの Issue の実装なので worktree も使えない回に限る（上の `overlap` の項と、下の `cut` が失敗した回）。言われたら、今のチェックアウトなら `git checkout -b {BRANCH}`、worktree なら 3 のコマンドに `--base <status の branch。detached なら git rev-parse HEAD の値>` を付ける。

- question: "ブランチ `{BRANCH}` をどこに作りますか？"（`dirty` が 1 以上なら「今のチェックアウトに未コミットの変更が {dirty} 件あります」、`ahead` が 1 以上なら「今のブランチ `{branch}` に、既定ブランチに無いコミットが {ahead} 件あります（新しいブランチには入れません）」を添える）
- header: "ブランチ"
- options（推奨の選択肢を先頭にして label に ` (推奨)` を付ける）:
  1. label: "worktree に作って移る" / description: "`.claude/worktrees/{ISSUE-ID}` に作り、.env* の複製と依存のインストールをして、セッションの作業ディレクトリもそこへ移す"
  2. label: "このチェックアウトで切る" / description: "`git checkout -b {BRANCH}`（未コミットの変更はそのまま持ち越される）"。`ahead` が 1 以上なら "`{base}` を起点に切る（今のブランチのコミットは入らず、未コミットの変更は持ち越される）"
  3. label: "スキップ" / description: "ブランチは自分で作る"

「このチェックアウトで切る」→ `git checkout -b {BRANCH}` を実行して終わる。`ahead` が 1 以上なら `bash "${CLAUDE_PLUGIN_ROOT}/scripts/branch-setup.sh" cut "{BRANCH}" --base "{base}"` に 1 と同じ `--carry` を付けて実行する（起点を付けないと、別の作業のコミットが新しいブランチに入る）。exit 1 で stderr に「控えは {パス}」があれば、そのファイルは控えにしか無いことがある。パスを利用者に伝え、控えから戻すまで先へ進まない。exit 0 で `WARN:` が出たら、ブランチは切り替わっている（post-checkout フックの失敗など）ので、内容を伝えて続ける。それ以外の exit 1 は、未コミットの変更か `--carry` のファイルが起点の内容とぶつかった回で、ブランチは作られず、変更も残る。このときは起点を外してやり直さずに git のエラーを伝える。そのうえで、worktree に作る・前の作業の上に積む・自分で片付ける、のどれにするかを聞く（未コミットの変更がこの Issue の実装なら、worktree には移らないので worktree は外す）。既存のブランチなら `git switch {BRANCH}`（origin にだけあれば、それを追跡するブランチができる。`already used by worktree at <path>` で失敗し、その path が無ければ、3 の登録だけが残った worktree の回と同じく案内して止まる）。「スキップ」→ ブランチは作らず、下の「スキップした回の案内」を出して終わる。「worktree に作って移る」→ 3 へ。

**持っていくファイル**: `{DATA_DIR}` を git で追跡している repo では、この Issue のファイルが今のブランチにしか無いか、`{base}` の側が古いことがある。上の `cut` と 3 の `worktree` に 1 と同じ `--carry` を渡すと、スクリプトが起点と比べて、要るものだけを新しいブランチへ置く（起点の側だけが進んでいれば起点の版を使い、`counter.txt` は大きい方を使う。中身が数字だけでない `counter.txt` は、ほかのファイルと同じに扱う。既にあるブランチで作った worktree では、worktree に無いファイルと値が大きい `counter.txt` だけを置く）。置いたファイルは `carried=` に出て、新しいブランチの未コミットの変更になる。`diverged=` が出たら、起点の側にも別の変更があり、それは入っていない。`git diff {base} -- {path}` で見比べ、起点の側の変更を取り込んでから進む。

**スキップした回の案内**（GitHub issue #392）: 「スキップ」を選んだ回で `ahead` が 1 以上なら、どの repo でも、ブランチを切るコマンドとして `git checkout --no-overwrite-ignore --no-track -b {BRANCH} {base}` を伝える（起点を付けないと、今のブランチのコミットが入る。`--no-overwrite-ignore` が無いと、gitignore 済みで起点では追跡しているファイルが黙って上書きされる）。聞かずにブランチを作らなかった回（issue-create の `detached` / `prunable`）は、ファイルの置き場所だけを伝える。ファイルの置き場所は、`{DATA_DIR}` を git で追跡している repo（5 の DATA_DIR の項と同じ判定）で、この skill が `{DATA_DIR}` に作った・書き換えたファイル（issue-create なら Issue ファイルと、BACKEND=local なら `counter.txt`。follow-up の promote なら Issue ファイル・`counter.txt`・follow-up ファイル）があるときだけ伝える。後で既定ブランチから切った worktree には、作った・書き換えた内容が入っていない（新しく作ったファイルは無く、既定ブランチにあるファイルは古い版のまま）。その worktree で作業するなら、各ファイルを絶対パスで挙げ、worktree の同じパスへ写してそのブランチでコミットするよう伝える（書いたチェックアウトにも同じ変更が残る）。このチェックアウトでブランチを切るなら写さなくてよい（未コミットの変更として持ち越される）。gitignore している repo ではファイルの置き場所を案内しない（移った先で起動する skill は、Phase 0 でメインのチェックアウトのデータ dir を読む）。

## 3. worktree を作る

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/branch-setup.sh" worktree "{BRANCH}" --name "{ISSUE-ID}" --carry "{Issue ファイル}"
```

`--carry` は 1 と同じものを並べる（扱いと出力は 2 の「持っていくファイル」）。

- 起点は既定ブランチ（`origin/<既定>` があればそちら）。今いるブランチからは切らない — 別の作業のブランチの上に積まないため。別の起点が要るときだけ `--base <ref>` を付ける
- `{BRANCH}` が既にあれば、そのブランチで worktree を作る（出力は `base=-`）。origin にだけあれば、それを追跡するブランチとして取り出す（`base=origin/{BRANCH}`）
- `{BRANCH}` を別の path の worktree で checkout 済みなら、作らずにその worktree を返す（`created=0`、`worktree=` がその path。メインのチェックアウトのこともある）。既存のチェックアウトなので `env_copied=` / `install=` の行は出ず、依存のインストールもしない。移るときは 5 の「既存の worktree へ移った回」に従う
- `.claude/worktrees/{ISSUE-ID}` に別のブランチ（または detached HEAD）の worktree があれば exit 1（頼まれた `{BRANCH}` の名前で返さない）
- `{BRANCH}` か `.claude/worktrees/{ISSUE-ID}` を、ディレクトリ（または中の `.git`）が消えて git に登録だけが残った worktree（prunable）が持っていれば、何も書き換えずに exit 1 で、stderr に登録の消し方が出る（`git worktree prune`。locked な登録は prune で消えないので unlock も、detached HEAD ならコミットを残す `git branch` も）。この回は今のチェックアウトで切るかを聞き直さない（`git switch {BRANCH}` も `already used by worktree` で失敗する）。stderr を伝え、その手順の後にやり直すよう案内して止まる。prune / unlock はこちらで打たない（一時的に見えないだけの worktree の登録も消える）
- stderr に「worktree は作れたが、--carry のファイルを置けなかった」と出た exit 1 → worktree はあるので作り直さない。元のチェックアウトに残っているファイルを手で写してから 4 へ進む
- exit 0 で `WARN:` が出た → worktree は作れている（post-checkout フックの失敗など）。内容を伝えて続ける
- それ以外の exit 1 / 2 → stderr をそのまま伝え、今のチェックアウトで切るかを聞き直す
- `install=` の行があれば、worktree の中で順に実行する（`cd "{WORKTREE}" && <コマンド>`）。失敗しても worktree は残して進め、失敗したコマンドを報告に含める
- `.claude/worktrees/` が gitignore されていなければ、スクリプトが `.git/info/exclude` に足す（`excluded=1`）。リポジトリの `.gitignore` は触らない

以降の `{WORKTREE}` は出力の `worktree=` の値を指す。

## 4. セッションの作業ディレクトリを移す

worktree を作っただけでは、diff ペイン・Bash の cwd・プロジェクト設定（hook / CLAUDE.md）は元のチェックアウトのまま。作った直後に移す:

- CLI: `EnterWorktree` に `path: "{WORKTREE}"` を渡す。`name` を渡すと別の worktree が新しく作られる
- デスクトップアプリ: 作業ディレクトリを変えるツール（`change_directory` など）で `{WORKTREE}` へ移す
- どちらも使えない・失敗した → `{WORKTREE}` でセッションを開き直すよう案内する。この会話では以降すべて絶対パスで作業する

**移動の反映が次の返答からになる環境がある**。`pwd` が `{WORKTREE}` を返すまでは、Bash は `cd "{WORKTREE}" && …` で始め、Read / Edit / Write は絶対パスを使う。

## 5. 移した後の決まりごと

- **DATA_DIR**: この skill の残りでは、`{DATA_DIR}` が相対パスなら `{main_root}/{DATA_DIR}` に読み替える（移動後の相対パスは worktree を指す）。移動後に起動する skill は、Phase 0 の backend 検出が worktree にデータ dir が無いときにメインのチェックアウトへ fallback する。移った先が隔離された worktree のセッションなら、メインのチェックアウトの `.claude/` の下への Edit / Write は Claude Code に止められる。止められたら回り込まず、書けなかった項目を報告に「DATA_DIR に未反映」として並べて進む（Phase 0 の 2。上の読み替えで書く回も同じ）。次の項の「worktree へ写す」は worktree 側への書き込みなので止められない
- **DATA_DIR を git で追跡している repo**（`git -C "{main_root}" check-ignore -q "{DATA_DIR}"` が偽）: この skill がメイン側で作った・書き換えたファイルは、3 の `--carry` が worktree の同じパスへ写している（写したものは `carried=`）。以降の編集は worktree 側で行う（ブランチと一緒にコミットされる）。メイン側にも同じ変更が残ることを報告に書く。gitignore している repo では、起点で追跡しているファイルだけが写る
- **session-context.md**: start の Phase CTX は `{WORKTREE}/.claude/session-context.md` に書く。code-review と issue-band は、作業しているチェックアウトの `.claude/session-context.md` を読む
- **feature-dev へ渡す**: 続けて起動するときは、引数に「worktree: `{WORKTREE}`（作成・移動済み。新しく作らない）」を添える。feature-dev の Phase 4.8 は worktree の中として扱い、環境のセットアップと Phase 7 の publish 先の規約に従う
- **報告**: worktree のパス・ブランチ・起点・複製した .env*（`env_copied=` の行。0 件なら「なし」）・依存のインストールの結果・作業ディレクトリを移せたか
- **後片付け**: issue-maintain の worktree teardown 連携、または dev-workflow の worktree-teardown / worktree-gc に任せる
- **既存の worktree へ移った回**（start の Phase F2.5、または 3 で別の path が返った回）: `{DATA_DIR}` を追跡している repo では worktree 側を正として読み、worktree に既にあるファイルをメイン側の版で上書きしない（そのブランチで書いた進捗が入っている）。この skill がメイン側で新しく作ったファイル（issue-create の Issue ファイルなど）が worktree に無いときだけ、worktree の同じパスへ写す（別の path が返った回は `--carry` が効いていない）。報告は worktree のパス・ブランチ・コミット数・未コミットの変更だけにする（起点・`.env*`・依存のインストールは扱っていない）。session-context.md と feature-dev へ渡す決まりは上と同じ

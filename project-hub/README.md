# project-hub

複数の sub（作業セッション）で同時に進める PJ（Issue 十数件・sub 3〜5 本など）を、1 つの hub セッションから束ねるプラグイン。PJ の状態をコンテキストではなくファイルで持つので、コンパクションや開き直しを越えて hub を続けられる。hub は指示出しと進め方・仕様の相談役で、実装は sub に任せる。lead の確認が要らない連絡は自動で送り、hub から sub を起動できる。

解く問題（GitHub issue #308）:

- 状態が hub の会話にしか無く、コンパクションのたびに要約頼みになる
- sub が改名・開き直すと、名前宛ての SendMessage が届かない。別のセッションへ誤って送るおそれもある
- hub の思い込みが、裏取りなしに sub へ伝わる
- sub の報告が会話に流れるだけで、取りこぼす
- hub と sub の連絡のたびに lead が承認に呼ばれる（自動の連絡で、lead の判断が要る事柄だけに絞る）

## 使い方

```
/project-hub:hub init <PJ>        # このセッションを PJ の hub にする（tracker と repo を設定。既定で自動の連絡が有効）
/project-hub:hub repo             # PJ を定義せずに、cwd の repo を常設の hub（repo hub）で束ねる
/project-hub:hub start <Issue>    # sub を起動して Issue を任せる（Desktop。CLI では貼る用の brief を出す）
/project-hub:hub brief <Issue>    # sub への最初の指示を作る（確かめた事実だけを引く）
/project-hub:report hello         # sub 側: 自己登録（brief の指示どおり --project を付ける）
/project-hub:hub status           # report を取り込み、sub・Issue・PR の表、自動で送った連絡、止まっている箇所を出す
/project-hub:hub relay            # lead の指示や hub の連絡を sub へ送る（送る直前に宛先を引き直す）
/project-hub:hub fact             # hub が確かめた事実を出典つきで残す
/project-hub:hub todo             # hub 自身の残作業を足す・終える・一覧する
/project-hub:hub close-sub <Issue> # done を報告した sub を閉じる（Desktop の archive。自分の PR のマージを知らせたのに done が来ない sub も lead が決めれば閉じる）
/project-hub:hub mode <方式>      # 送る前の承認の方式を切り替える（auto / number / phrase）
/project-hub:hub tracker-write <never|with_approval> # hub がトラッカーに書いてよいか（既定は with_approval、tracker local と config に値が無い・読めない PJ は never。書くときは毎回 lead の承認を取る。sub の follow-up は起票の候補として出す）
/project-hub:hub issue-dir <path|off> # GitHub の issue を立てない作業の Issue ファイルの置き場所を結ぶ（tracker が GitHub の PJ だけ。結ぶと、そこに Issue ファイルのある `ABC-12` の ID でも report を置ける）
/project-hub:hub sidebar-group <on|off> # 後から sub にしたセッションを、hub と一緒にサイドバーのグループにまとめる（Desktop だけ。既定は off で、まとめたい PJ だけ on にする）
/project-hub:hub living-spec <path> # PJ の living spec を結ぶ（state.md にパスが出る）
/project-hub:hub takeover         # 別のセッションを hub にする（Desktop で同じ会話を開き直しただけなら、確かめられれば自動で引き継ぐ）
/project-hub:hub close            # PJ を閉じる（データは消さない）
/project-hub:hub reopen <PJ>      # closed の PJ を戻す（hub のセッションが違えば引き継ぎも兼ねる）
```

流れ: hub で `init` → `start <Issue>` で sub を起動する（brief が最初のプロンプトになる。CLI では lead が貼る）→ sub は会話の題に Issue ID を入れて `report hello` を置き、issue-workflow の `start` などで Issue を進める（進め方の確認には lead が sub の中で答える）→ 以後、sub は節目で `report` を置き、hub は通知を受けたその場で取り込んで、質問に答える・lead の判断が要るものを lead に出す。`status` で外部の状態をまとめる。

brief を経ずに始めた sub（issue-workflow の `start` など）も、cwd の repo が active な PJ に入っていれば、SessionStart で紐付けの案内が入る。Claude は Issue の作業を始めた時点で `report hello` を置く。

## 連絡の形

- **sub → hub**: report の本文は hub の inbox にファイルで置き、SendMessage では「置いた」とだけ知らせる（見張りが動いている間、hub がすることの無い report では知らせない）。通知が届かなくても、hub の次の `status` で取り込まれる。ListAgents の抜き出しが自己検査に合わなければ、何も書かずに止まる。hub に聞きたいことは `questions`、lead の判断が要ることは `needs_lead`、sub の会話で決まったことは `decisions`（節目を待たずに置く）、マージを待っている別の PR は `waiting_prs` に書く。自分で出した PR は `pr` に入れれば、hub がマージを見つけて done の report までの締めを頼む。CI が失敗していれば、ジョブの名前と URL を知らせる。ListAgents の出力はそのまま渡せば hub.py が抜き出す
- **外に出る文**: repo の docs・トラッカー・PR・コミットメッセージには hub・lead・sub の語を書かず、決定は日付で書く。relay の `[lead の言葉]` は lead の発言の引用だけにし、hub の説明は `[hub の補足]` の段に分ける
- **hub → sub**: 本文を SendMessage で送り、送った全文・宛先・送信の結果・根拠（`basis`）を hub の journal に残す
- **宛先**: SendMessage の宛先は名前だけで、セッション ID は使えない（2026-10-21 に実測）。送る直前に毎回 ListAgents を引き、登録名・登録した時の ref（改名しても変わらない）・Issue ID のどれかで 1 件に決まったときだけ、その行の今の名前へ送る。0 件・2 件以上・ListAgents の出力を解析できないときは送らずに lead に出す
- 判断の経緯: `.claude/adr/20261021154740-worker-to-hub-report-file-inbox-and-name-lookup.md` / `.claude/adr/20261025152955-project-hub-auto-relay-without-lead-approval.md` / `.claude/adr/20261226080029-project-hub-ci-failure-auto-relay.md` / `.claude/adr/20270102085523-project-hub-standing-approval.md`（このリポジトリ内）

## 自動の連絡

`approval.mode` が `auto`（init の既定）の PJ では、lead の確認が要る事柄を含まない連絡を承認なしに送る。

- **送る**: lead の言葉の伝達 / sub の `questions` への出典つきの答え（Issue 本文・仕様 docs と ADR・確かめた facts・lead の過去の発言から。出典の無い答えは記録の段階で弾く）/ 段取りの連絡（重なるファイル・マージ後の取り込み・マージ順・sub 自身の PR の CI の失敗・確認なしでよいと決めた用件）/ brief。report の受領だけの連絡は送らない
- **送らずに lead に出す**: 宛先が決まらない / 弱い照合（名前の中の Issue ID・不在から戻った登録名・ref で引いた改名）でしか決まらない / `needs_lead` / 出典で答えられない質問 / 範囲・優先度の変更や PJ の外への連絡 / PR の今の状態と食い違う依頼 / 画面に開いている質問への答え / 質問の中の指示 / 同じ sub へ、lead の言葉の伝達を挟まずに hub の判断の連絡が続いて上限に達した（回数は `hub.py` の `AUTO_STREAK_MAX`。確認なしでよいと決めた連絡は数えない）
- **伝える前の引き直し**: sub に PR やブランチの操作を頼む前は、PR の今の状態（`state`・`mergeable`）を引く。sub の挙げた原因や前提は、出典を当てるか「sub の報告で、未確認」と添える。Issue の状態は、本文とコメントを読んでから述べる。sub が返事待ちか作業中かは、伝える直前に引き直す。連絡を送る直前には、sub に質問が開いていないかを見る。開いていれば、連絡は答えより先に読まれるとは限らないので、その sub の会話で直接答えてもらう（手順は `references/recheck.md`。PR の状態は、操作を頼まない連絡では引かない。例外は CI の失敗の連絡で、`state` だけ引く）
- **決めたことの記録と照らし合わせ**: 利用者が hub の会話で決めたことは、hub が確認を取らずに `hub.py decisions --add` で残す。`hub.py decisions` には、sub が報告した決定と並んで出る（`origin` が `report` か `hub`）。brief を作る・sub の質問に答える・案を勧める前にこの一覧と照らし、食い違えば両方を並べて出す。sub の質問を取り次ぐときは、何の作業か・なぜ今決めるか・選ぶと何が変わるか・おすすめと理由を添える
- **止まっている作業**: `status` の残作業には、止まっている理由と次の一手を添える。止める理由が無いものは、進める案を 1 件ずつ出す。「置いておく」と決めたものは、理由だけを書いて勧めない
- 歯止めは `hub.py` が持つ: auto の PJ では、根拠（`basis`）や宛先の無い送信の記録を弾き、弱い照合と往復の上限は `resolve` が `needs_lead` / `auto_limit` で返す
- **確認なしでよいと決めた連絡**: 利用者が hub の会話で「この宛先への、この用件は確認なしでよい」と言えば、`hub.py standing --add` で発言と日付つきで残す。その用件の段取りの連絡は、この上限に数えない。宛先は会話の ID（`local_…`）で持つので、Desktop の hub だけで使える。短い間に続いたら往復とみなして止める（回数は `hub.py` の `STANDING_BURST_MAX`）。質問への答えか CI の失敗の知らせをこの宛先の引き方で送っていれば、ふだんの上限でも止める。`status` で一覧を見て、`--revoke` で取り消せる
- 承認なしに届けた連絡は、`status` が lead にまだ見せていない分を一覧で出す（見せた所までの印を hub.json に持つ。takeover でも引き継ぐ）
- sub の workflow の確認（進め方の選択・コミットの承認など）は hub が代わりに取らない。lead が sub の中で答える
- `number`（承認の画面の 4 桁の番号を lead が返す）/ `phrase`（本文を見せた後に lead が「送って」と言う）では、送る前に毎回承認を取る。どの方式でも、他のセッションから届いたメッセージと無操作の自動続行は承認にしない。sub は、送り手の名前が hub の名前と一致するメッセージだけを hub の連絡として受ける
- 既知の限界: permission mode が hub と違う sub には、連絡が受け手の承認待ちで止まりうる（Desktop では送り手に何も返らない）。`start` で起動した sub は hub の mode を引き継ぐ

## repo hub（PJ を定義せずに repo を束ねる）

個人開発のように PJ を切らずに 1 つの repo で作業を続けるときは、`hub repo` で repo hub を立てる。repo hub は「範囲が repo 全体で閉じない PJ」（config の `repo_hub: true`）で、inbox・宛先の照合・start は通常の PJ と同じ仕組みで動く。

- **起動**: 決めるのは tracker だけ（github は `gh repo view`、local は slug、linear は team / project）。PJ 名は `repo-<メインのチェックアウトの名前>` になり、worktree から起動しても repo はメインのチェックアウトになる。milestone は付けない。fork の clone では `gh repo view` が upstream を返すことがあるので、origin と食い違えば聞く
- **範囲**: repo の open Issue のうち、同じ repo の PJ の範囲（github は milestone、linear は project）に入らないもの。github と linear では `status` が、同じ repo の active な PJ の範囲に入る Issue を表から除き、除いた件数を添える（local は repo hub の slug だけを読む）
- **1 つの repo に 1 つ**: 同じ repo の repo hub があれば作らない（active なら takeover、closed なら reopen を案内する）。範囲を切らない通常の PJ（github は同じ repo で milestone なし、linear は同じ team で project なしか同じ project、local は同じ slug）とは同じ repo に並べられない。どちらを後から作っても止まる。config が読めない PJ があるときも、同じ repo の repo hub かを確かめられないので作らない
- **report の宛先は report が決める**: repo hub がある repo では、sub は `--project` を付けずに report を置く（`issue-dir` の `ABC-12` は Issue の範囲で宛先を決めないので、最初の report に `--project` を付ける）。1 つのセッションは同じ repo の PJ のうち 1 つにだけ登録し、登録があればその PJ に固定する（作業の途中で Issue に milestone が付いても付け替えない）。初めての登録は Issue の範囲で決める（local は Issue ファイルの slug、github は sub が渡す milestone、linear は sub が渡す project）。決められなければ `needs_project` で利用者に聞き、別の PJ に登録済みなら `registered_elsewhere` で止める。repo hub の無い repo では今までどおり（PJ が 1 つならそれ、2 つ以上なら `--project`）
- **ブランチの上で作業する運用になる**: repo hub に置く report は、base のブランチか detached HEAD の上に未コミットの変更（gitignore されていない untracked のファイルを含む）か base より先のコミットがあれば `needs_branch` で止まる（base をローカルのブランチ名にした repo では、その upstream と比べる。hello・質問・blocked・マージ後の done のように作業ツリーがきれいなら通る）。そのため、**main に直接コミットする規約の repo とは両立しない**。main へのコミットそのものは止めない（guardrail-protect と repo の規約の領分）ので、そうした repo では repo hub を使わない
- **更新後は作業中のセッションを開き直す**: sub の report は sub 側の `hub.py` で動く。project-hub を更新しても、作業中のセッションは古い版のまま動き、振り分け・二重登録の禁止・ブランチの強制が掛からない。漏れた二重登録は hub の status が lead に出し、lead が残す PJ を決めると、外す側の PJ の hub が `unregister` で外す
- **起票と Issue の保守は hub が受け持つ**: repo hub の repo では、どの tracker でも起票を hub のセッションに集め、sub は起票しない（候補は report の `follow_ups`）。tracker local では、lead が hub の会話に貼る `issue-create --create-only` の 1 行を hub が出す（Issue ファイルは hub.py ではなく issue-workflow が書く）。Issue の保守は issue-maintain を Issue ごとに回すだけで、作業中の sub がいる Issue は外す
- **tracker local の前提**: Issue ファイルの dir が git に載らない（gitignore されている）repo でだけ使える。載る repo では、hub が起票したファイルを worktree の sub が読めない
- **止める・戻す**: `close` で止め、`reopen` で戻す（すべての PJ で使える）。reopen は、closed の間に同じ repo に範囲が重なる PJ ができていれば止め、別の PJ へ移ったセッションを作業中から外す
- **上位の hub との関係**: repo hub は上位の hub の代わりにしない。`cross` の `active_projects`（上位の hub に進む条件の材料）は repo hub を数えない
- submodule・`--separate-git-dir` の repo では、メインのチェックアウトを決められないので作れない
- 判断の経緯: `.claude/designs/20261102-project-hub-repo-hub.md` / `.claude/adr/20261102144843-project-hub-repo-hub-not-upper-hub.md` / `.claude/adr/20261102144903-project-hub-one-session-one-project.md` / `.claude/adr/20261102144922-project-hub-repo-hub-files-issues-including-local.md`

## 別の PJ との横断

同じ repo を触る別の PJ（git の共通ディレクトリが同じ worktree を持つ PJ）があると、`status` と `brief` が `hub.py cross` で読み、作業中の sub との重なり・新しい決定・読めなかった PJ を lead に出す（brief は「別の PJ との重なりに注意」に載せる）。

- `--mark` 以外は読むだけで、別の PJ にも自分の PJ にも書かない（壊れた PJ は `unknown` に回し、ほかの PJ は出す）。見せた所までの印は、`status` の最後の `cross --mark` だけが進める（別の PJ ごとの journal の行数を hub.json に持つ。takeover で引き継ぐ）
- hub どうしは送り合わない。別の PJ との重なりは自動の連絡（段取り）にも入れず、調整が要るかは lead が決める。重なりの行を載せた brief は、`auto` の PJ でも全文を見せて承認を取る
- 別の PJ の在席は、その PJ の hub が最後に status を回した時点の記録（`presence_checked`）
- 別々に `git clone` した checkout は対象外（共通ディレクトリが違う）
- PJ を束ねる上位の hub は、記録から測れる条件を満たしてから足す
- 判断の経緯: `.claude/designs/20261029-project-hub-cross-project-view.md` / `.claude/adr/20261029233229-project-hub-cross-project-read-only-then-upper-hub.md` / `.claude/adr/20261029233251-project-hub-cross-project-overlap-not-auto-relayed.md`

## living spec（設計の収束）

Issue 化する前段から実行中まで、PJ の決定を「設計収束ドキュメント」(living spec) で持つ。**未確定を抱えていることが正常状態**の文書を、採番・書式・相互参照を機械化しながら「仮 → 確定」へ収束させる。living spec は repo の `.claude/living-specs/<slug>.md` に置いて commit する（1 PJ に 1 本）。hub は使わなくてよい — 設計だけを詰める段階は living spec だけで使い、sub を起動するときに hub を init する（旧 living-spec-workflow を吸収した / ADR-20261026090521・GitHub issue #322）。

hub と併用するときは、hub の `living-spec` サブコマンド（`hub.py set-living-spec`）でその PJ の living spec を結ぶ（state.md にパスが出る）。決定と段取りの間の決まりは `hub-living-spec` skill に従う（スキルの一覧には載せていない。hub が手順の中で読む）: 決定を書くのは lead が決めたときだけ、進捗（PR のマージ・sub の done・確かめた事実）は lead に聞かずに出典つきでタイムラインへ書く、確定を覆した決定の関連 Issue を仕掛中・未着手・完了に分けて lead に出す、sub の report のうち設計に関わるものを OQ の候補にする、自動の連絡の出典に使ってよいのは Decision と確定の行だけ、OQ を閉じる案・OQ の候補・未定 / 方向性(仮) の説明・sub の質問を lead に回す前に Decision log を探す、など。

コマンドは `/project-hub:living-spec` と `/project-hub:living-spec-maintain`（他のプラグインと名前がぶつからなければ `/living-spec` でも呼べる）。

### 使い方

```text
/living-spec init auth-redesign                    # .claude/living-specs/auth-redesign.md を scaffold
/living-spec oq セッションストアに Redis を使うか    # OQ1 として起票（採番・since は機械付与）
/living-spec spec 認証方式 方向性(仮)               # 仕様表の確度を更新（since も機械付与）
/living-spec decision 認証は OAuth 2.0 を採用       # D1 を append し、関連 OQ を close
/living-spec oq list                               # open な OQ の一覧（--all で closed 込み）
/living-spec status                                # 収束率 + open OQ 残数 + 次に決めるもの
/living-spec timeline PR #12 をマージ --source 'PR #12（merge 1a2b3c4d）'  # タイムラインに 1 行足す（日付は機械付与）
/living-spec spec --freeze D12                     # 仕様表を凍結（D12 に凍結の経緯を書いてから）
/living-spec                                       # usage
```

（スラッシュコマンドはシェルを経由しないので、引数はエスケープや引用符なしでそのまま書く）

第 1 引数は**常にサブコマンド**として解釈する（slug は `init` の後ろにしか置けない）。既定のサブコマンドは持たず、未知の第 1 引数も slug とみなさずエラーにする。サブコマンド名と slug 名を同じ名前空間に置くと、後からサブコマンドを追加するたびに、その語を slug に使っていた利用者の意味が変わるため。

`init` 以外は `--spec <slug>` で対象ファイルを明示指定できる（省略時: 1 件なら自動 / 複数なら選択 / 0 件なら init を案内）。

```text
/living-spec-maintain                  # 整合・鮮度を 9 段のファネルで検証
/living-spec-maintain --all            # .claude/living-specs/ の全件を点検
```

### 何が機械化されるか

| 手作業だとズレるもの | どう機械化したか |
|---|---|
| D# / OQ# の目視採番 | 既存 ID の**数値の最大 + 1**。HTML コメントを除去してから数えるので、記入例を実在 ID と誤認しない |
| close した OQ と Decision の相互参照 | `decision` が **1 コマンドで双方向を書き、直後に Read で検証**する。片方向ならその場で直す |
| 確度ラベルの `since` 更新漏れ | `spec` が `date` から機械付与する。確度が変わらなくても `since` は更新する（「今日この確度で確認した」の意味） |
| 「仮 → 確定」の収束の手集計 | `status` が確度ラベルを集計して収束率と open OQ 残数を出す |
| frontmatter `last_updated` の更新漏れ | 書き込むサブコマンドがすべて機械更新する（`last-validated` は人が maintain で更新するので触らない） |

### 成果物

`.claude/living-specs/<slug>.md`（**committed 前提**。Decision log を履歴として残すので gitignore しない）

```yaml
---
phase: target                  # doc-freshness 契約（収束中 = target）
last-validated: 2026-07-15     # doc-freshness 契約。人が内容を確認した日（maintain 実行時に更新）
last_updated: 2026-07-15       # 機械更新。init / oq / decision / spec が書き込みのたびに更新
notion_page_id: null           # v1 未使用（予約）
sync: null                     # v1 未使用（予約）
---
```

仕様表を凍結している間だけ、`spec_table: frozen` と `spec_table_frozen_by: D<n>` の 2 行が加わる（下の「仕様表の凍結」）。

本文は 7 セクション構成。うち機械パース対象は「仕様」「Open Questions」「Decision log」の 3 つ。

| セクション | 役割 |
|---|---|
| 現在地サマリ | 1 行目に今の phase の到達点（何を決め終えたら次の phase へ進むか）。続けて、いま何が確定していて次に何を決めるか（3 行以内） |
| 仕様 | 項目ごとの確度ラベル（`確定` / `方向性(仮)` / `未定`）・phase（`P1` … / `先送り`）・関連 Issue・`since` |
| Open Questions | OQ 台帳。`open` / `closed` と関連 D# の双方向参照 |
| Decision log | append-only の決定記録（D# 採番） |
| 進め方フェーズ / タイムライン / 参照ソース | 散文セクション（タイムラインは起きたことと期日。`timeline` が `- <日付> <起きたこと>（出典: …）` の形で足す） |

### 設計の核心: 情報を move しない

OQ を close するとき、台帳から行を消して Decision へ移す設計にはしない。効き目の範囲は次のとおり。

- **情報の消失**（close した OQ が消える / 移動の途中で失敗して片方にしか無い）→ 削除を含む操作が存在しないので**構造的に起きない**
- **参照の片側漏れ**（OQ に `関連 D#` が無い等）→ 表を書くのは LLM なので起こりうる。maintain の事後検知で担保する

つまり move をやめることで消えるのは消失であって、不整合ではない。不整合の検知器を持つのはそのため。

### 実行中も使い続ける（phase・先送り・関連 Issue）

living spec は phase ごとに到達点を持ち、実行に入ったあとも閉じずに使う（実装中に確定の項目が覆る・後の phase へ回す項目が出る / GitHub issue #320）。

- 仕様表は `| 項目 | 内容 | 確度 | phase | 関連 Issue | since |` の 6 列。旧 4 列の表もそのまま読め、`/living-spec spec --upgrade` で 6 列にする
- 今の phase は frontmatter の `current_phase: P<n>`（init は `P1`）。`spec --phase-advance D<n>` で次へ進める
- **先送り** = phase が `先送り` か今の phase より後の行。確度とは別の軸で、スコープ外（やらない）とも違う。先送りにする変更は Decision で残す（`spec <項目> --phase <値> D<n>`）
- `status` は先送りを全体の収束率から外し、phase ごとの収束率と先送りの件数を出す。maintain 段 6 は先送りの行を塩漬けとして数えない
- `decision` で確定の項目を覆したら、その項目の関連 Issue を出す（Issue を直すかの確認用。Issue の状態で分けるのはトラッカーを読む側）。覆した項目名は Decision の `根拠` の子 bullet に `覆した確定: <項目>` と残す（hub は仕様表の行を出典にする前に、この文字列で覆した Decision を探す）
- `decision` は先に、同じ対象を決めた既存の Decision を Decision log から探す。見つかれば見直すかを選ばせ、見直すなら見出しを `D<m> の見直し: <要約>` にする。maintain は見出しの目印で見直しを辿り、見直された Decision を後の Decision の `根拠` が引いていれば Warning にして、今も有効な決定を一覧で出す
- `decision` は前提を `根拠` の子 bullet `前提: <内容>（出典: <出典>）` で残す。出典の無い前提は maintain が Warning にする

### 仕様表の凍結

仕様の正本を別の文書へ移したあとも、living spec を Decision log と OQ 台帳として使い続けることがある。このとき仕様表は更新しなくなるので、表全体を凍結する。

```text
/living-spec decision 仕様の正本を docs/product-specs/ に移した   # 経緯を D12 として残す
/living-spec spec --freeze D12                                # 仕様表を凍結
/living-spec spec --unfreeze D15                              # 解除（D15 に再開の経緯を書いてから）
```

- 凍結中は `/living-spec-maintain` の段 6 が塩漬けを判定しない（skip した理由をレポートに出す）。凍結後に表を手で触った行（`since` が凍結の Decision より新しい）だけを Warning にする
- `spec` は凍結中の追加・更新を拒否し、凍結を宣言した Decision を案内する
- `status` は収束率を数えず「凍結済み」と出す（表の内訳は参考として出す）。「次に決めるもの」には open な OQ だけを挙げる
- 凍結の 2 行が壊れている（書式違反・Decision log に無い D# を指す）ときは、`--unfreeze` を D# なしで実行すると消せる（書き損じの修正なので Decision は要らない）
- 凍結の Decision は表の最後の更新以降に書いたもの、解除の Decision は凍結の Decision より後のものに限る。行単位では凍結しない。確度ラベルに 4 つ目の値を足す案は、3 値の契約と段 1 の正規表現を変えることになるので採らなかった

### 点検（/living-spec-maintain）

整合と鮮度を 9 段のファネルで検証する。**安い機械判定を先頭に置き、LLM 判断は通過分にだけ当てる**。

| 段 | 何を見るか | severity |
|---|---|---|
| 1 | 表スキーマ違反 | Critical |
| 2 | 採番の重複・欠番 | Critical |
| 3 | OQ ⇔ Decision の双方向参照・見直しの見出しの参照先 | Critical |
| 4 | 「参照ソース」の外部 URL の死リンク | Warning |
| 5 | OQ の `status` と `関連 D#` の行内整合 | Warning |
| 6 | 確度ラベルの塩漬け（仕様表が凍結済みなら、凍結後の更新だけを見る） | Warning |
| 7 | frontmatter `last_updated` の整合 | Info |
| 8 | 見直された Decision の引用・出典の無い前提 | Warning |
| 9 | 現在地サマリと実態のズレ（LLM 判断・`high` 以上） | Info |

段 1-3・5-8 は `scripts/ls_check.py` が判定し、結果を JSON で返す（hub の `status` も `hub.py ls-check` で同じ判定を使い、指摘があれば件数と段を 1 行で出す。living spec の中身・段 6 の閾値・日付・判定のスクリプトのどれかが前回と違うときだけ回し、同じなら前回の 1 行を返す）。段 1-3 で Critical が出たらファイルは壊れているので、段 9 には進まない。レポートには、見直されていない Decision の一覧（今も有効な決定）も出す。**検証を通過したときだけ** `last-validated` の更新を提案する（「内容を確認し問題ないと判断した日」なので、契約違反が残った状態で更新するのは意味に反する）。

**直すのは人**。機械的に直すのは `last-validated`（承認つき）だけで、他は修正方針を示すに留める。特に段 2 の欠番は**番号を詰めて直さない** — Critical が指しているのは「欠番という状態」ではなく「行が消えた事実」で、詰めるとその事実が見えなくなる。

### 隣接プラグインとの棲み分け

| やりたいこと | 使うもの |
|---|---|
| Issue 化前に、未確定を抱えたまま設計を収束させる | **living spec**（このプラグイン） |
| 代替案を比較して採用案を確定し、スナップショットとして残す | `design-doc` |
| 単一の設計判断（WHY）を点で記録する | `adr-keeper` |
| Issue 1 件の作業設計（9 セクション） | `issue-workflow` の issue-design |
| 設計から実装まで一気通貫 | `feature-dev` |

使い分けの軸は「何セッションかかるか」。未確定が 1 セッションの grill で片付くなら `design-doc` / `feature-dev` で足り、複数セッションに跨って決めていくときに living spec を使う。

living spec で確度が `確定` に寄った塊ができたら Issue 化する。living spec 側からプラグインは呼ばない（疎結合）。ユーザーが `/issue-create`（issue-workflow）に手で渡す。

### doc-freshness との住み分け

| 責務 | 担当 |
|---|---|
| ファイル単位の鮮度（`last-validated` / `phase` stale）の**検出** | doc-freshness |
| frontmatter スキーマ検証 / 内部相対リンクの実在検証 | doc-freshness |
| 表スキーマ・採番・相互参照・確度ラベルの `since` stale | living spec（このプラグイン） |
| `last-validated` の**更新**（点検を通過したときに承認つきで） | living spec（`/living-spec-maintain` の完了処理） |

doc-freshness 未導入でも動作する。失われるのはファイル単位の stale 検出だけで、OQ / Decision / 収束の可視化は単体で成立する。

### 既知の制約

- **doc-freshness は 0.4.0 以降が必要**。`.claude/living-specs/` の走査対象への追加は doc-freshness 0.4.0 で入った。それ未満のバージョンでは鮮度 lint の委譲が成立しない（living spec が走査されず、stale が検出されない）
- **`.claude/doc-freshness.json` に `hookTargets` を設定済みのプロジェクトは注意**。`hookTargets` を指定すると hook の対象がその配列で**置き換わる**（部分追加ではない）ため、既定への追加が効かない。利用者側で `.claude/living-specs/` を配列に追記する必要がある

## 置き場所

```
${PROJECT_HUB_DIR:-${CLAUDE_CONFIG_DIR:-$HOME/.claude}/project-hub}/
  .gitignore                   中身は `*`（~/.claude を git 同期していても同期の対象から外す）
  <PJ>/
    config.json                tracker・repos・relay の前置きと締め・status
    hub.json                   いまの hub の session_id と名前
    journal.jsonl              起きたことの追記ログ（hub だけが書く）
    facts.jsonl                確かめた事実（出典つき・追記のみ。訂正は supersedes で）
    snapshot.json              status が集めた外部の状態（取得時刻つき。失敗した回は前回の値を残す。PR は repo ごと）
    state.md                   注入する表（report の自由文は写さず件数だけ載せる）
    presence.json              ListAgents に名前が無かった登録と、改名した後の名前（hub だけが書く）
    sessions/<session_id>.json sub の登録（report だけが書く。ref は照合にだけ使い、宛先にする欄は持たない）
    inbox/<ts>-<session_id>.json sub の report（一時名で書いてから rename）
    inbox/done/                取り込み済みの report
    inbox/invalid/             取り込めなかった report（版のずれ・壊れたファイル。消さずに退避）
    watch.json                 見張りの記録（最後に見た時刻と、知らせ済みの印。mod だけが書く）
    notices/<照合番号>.json     見張りが知らせを送る前に残す記録（check-notice が照らし、照合した時刻を足す。30 日で消す）
    quiet.jsonl                見張りの mod がモデルに渡さずに消した知らせ（追記のみ）
    ls_check.json              living spec を前回判定したときの中身の hash・段 6 の閾値・日付・判定のスクリプトの hash と、出した 1 行（ls-check が比べて、同じなら回さずにその 1 行を返す）
    todos.jsonl                hub 自身の残作業（add / done の追記のみ）
    last_resolve.json          直前の ok の resolve の宛先と resolve_id（record --from-resolve が --resolve-id と突き合わせて使い、消す）
  bin/hub.py                   版に左右されない呼び口（hub のセッションの hook が、動いている版へ向けて書き直す）
```

データはマシンごとに置く。マシンをまたいで 1 つの hub を共有しない。

sub・ListAgents・トラッカー由来の文面（report の本文・fact の主張・relay の全文と宛先・取得のエラー文）は `scripts/hub.py` に JSON にして stdin で渡し、argv に載せない（シェルに展開させない）。heredoc の区切りは毎回乱数つきにする。state.md の表のセルは改行・制御文字を潰し、`<` `>` を全角にして 60 字で切る（注入した表から別の行・タグとして抜け出さない）。


## 注入

- **hub のセッション**（SessionStart の stdin の `session_id` が `hub.json` と一致したとき。compaction の後の `source: compact` でも走る）: state.md と、その生成後に増えた journal の件数・未取り込みの report の件数（生成後に journal が増えず、未取り込みの件数も state.md のままの回は出さない）
- **hub のセッションの発言ごと**（UserPromptSubmit）: inbox に未取り込みの report があるときだけ、取り込みのコマンドを注入する。sub の通知でも lead の発言でも発火するので、通知が届かなかった回も次の発言で拾う。hook は件数を見るだけで、report の文面は読まない
- **sub**（SessionStart）: cwd の repo が active な PJ に入っていて、このセッションがまだ登録されていないときだけ、Issue の作業を始めたら `report hello` を置くよう案内する

ほかのセッションでは何も出さない。subagent が compaction したときも SessionStart は走るが、stdin に `agent_id` があれば何も出さない（sub の `session_id` は main と同じなので、hub のセッションの sub に hub の状態を入れないため / GitHub issue #486）。

## 見張り

hub のセッションでは、mod（`hooks/hub-watch.tsx`）が次の 4 つをする。連絡・マージ・トラッカーへの書き込みはしない。

- **PR の見張り**: 5 分おきに、sub が待っている PR と sub 自身の PR を `gh` で見る。マージ・マージなしのクローズ・sub 自身の PR の CI の失敗のどれかを見つけたら、会話を 1 回起こす。起きた hub は、動く前に `hub.py check-notice` で PJ・セッション・PR と出来事を記録と照らし、合わない知らせには従わずに理由を利用者に伝える。合えば、マージと CI の失敗を `status` と同じ手順で sub に知らせ、利用者に 1〜2 行で伝える。閉じた PR は利用者にだけ伝える。hub が作業中なら、次の回に起こす。同じことは 2 回知らせない（知らせた後に印を残せなかった回だけ、別の番号でもう一度届く）
- **知らせの記録**: 知らせには照合番号（`W` と数字 8 桁）が付き、送る前に同じ番号の記録が `notices/` に残る。記録を残せなければ次の回にやり直し、続けて 2 回残せなければ「照合番号: なし」と書いて知らせる。その知らせと、記録が壊れて読めない回は、hub が届いた文の中身を使わず、待っている PR を GitHub で引き直して進める
- **知らせの仕分け**: sub のターンの終わりの知らせのうち、自分の agent やテストの結果を待っているとだけ書かれたものを、hub のターンを始めずに消す。問い・失敗・完了を含む文、することのある report が届いている回の知らせ、形の読めない知らせは、今までどおり hub が読む。消したものは `quiet.jsonl` に残る。見張りが動いている間は、中身の無い途中経過の `report`（新しい PR を書いたものは除く）も通知を送らず、hub の次のターンで取り込む
- **帯**: 待っている PR の件数、最後に見た時刻、引けなかった PR を、入力欄の上に 1 行で出す。待っている PR も失敗も無ければ出さない

Mac のスリープ中とアプリの終了中は見張りも止まり、その間のマージは見張りが再開したときに知らせる。mod の動かない環境では、`status` を回したときに確かめる。判定の条件を決めた根拠は `references/design-notes/watch.md`。

## 入っている範囲

入っているもの: 状態ファイル・`hub` と `report` と `hub-living-spec` の skill・living spec（`living-spec` と `living-spec-maintain` の skill。旧 living-spec-workflow）・注入 hook・未取り込みの知らせ（UserPromptSubmit）・sub への紐付けの案内（段階 ①）、自動の連絡・`start`・`mode`・report の `questions`（段階 ②a）、report の `decisions` と `waiting_prs`・待っている PR のマージの知らせ・hub の残作業（`todo`）・sub を閉じる（`close-sub`）・トラッカーへの承認つきの書き込み（`tracker-write`）・GitHub の issue が無い作業の report（`issue-dir`）・待っている PR の見張りと知らせの仕分け（mod）・ListAgents の生の出力の受け取り・後から sub にしたセッションのサイドバーのグループ（`sidebar-group`）。

まだ無いもの（段階 ② の残りと ③。使ってから設計する）: マージの連鎖（待っている PR の知らせを除く）、判断の波及と living spec への受け渡しの機械化（いまは `hub-living-spec` の決まりに沿って hub が手で行う）、status への living spec の数字の機械表示（いまは status の手順で hub が `/project-hub:living-spec status` を見る）、決定と経緯（journal・facts）の ID による機械的な紐付け、意見の台帳、送る前の文面の検査。

## install

hub のセッションと sub の両方で使うので、同じマシンの全プロジェクトから見える user スコープに入れる。

```bash
# マーケットプレイスから
claude plugin install project-hub@yuuki1036-claude-plugins

# ローカルから
claude plugin install /path/to/claude-plugins/project-hub
```

## 依存

- `python3`（必須）: 状態ファイルの読み書きと宛先の照合（`scripts/hub.py`）・living spec の機械判定（`scripts/ls_check.py`）
- `gh`（任意）: tracker が GitHub のときの Issue と PR の取得と、待っている PR の見張り。`tracker_write: with_approval` の PJ では Issue の起票・本文の直しにも使う
- Linear MCP（任意）: tracker が Linear のときの Issue の取得。`tracker_write: with_approval` の PJ では Issue の保存（`save_issue`）にも使う
- issue-workflow の local backend（任意）: tracker が local の PJ と、`issue-dir` を結んだ PJ の Issue ファイル（`hub.py` が直接読む。プラグインとしての依存は無い）。repo hub の tracker local では、起票に issue-create の `--create-only`、Issue の保守に issue-maintain を lead が hub の会話で呼ぶ（`--create-only` を持たない版では、hub が更新を勧める）

- doc-freshness（任意・0.4.0 以降）: living spec のファイル単位の鮮度 lint を委譲する。未導入でも living spec は動く
## テスト

`.claude-plugin/scripts/tests/test_project_hub_scripts.py`（`hub.py` の CLI）と `test_project_hub_hooks.py`（注入 hook・未取り込みの知らせ・依存チェック）。どちらも `PROJECT_HUB_DIR` を使い捨ての dir に向ける。`test_project_hub_watch.py` は見張りと知らせの仕分け（`gh` は stub）、`tests/mods/project-hub/` は mod。`test_project_hub_ls_check.py` は `ls_check.py` の CLI（段ごとの判定と、format-spec 9・10 節の正規表現との一致）。

<!-- SSOT: code-review/references/orchestration-guide.md#2 @8e956905 -->
<!-- SSOT: code-review/references/orchestration-guide.md#5 @c18992bf -->
<!-- SSOT: code-review/references/triage-guide.md#2.6 @c3c7fa1f -->
<!-- SSOT: code-review/references/triage-guide.md#7 @76676fe3 -->
<!-- 正本依存（SSoT pin）。payload の `rerun` の説明のうち、見直しに数える回は prior-fixes-guide.md の 5 節を要約したもの -->
<!-- SSOT: code-review/references/prior-fixes-guide.md#5 @16ee0115 -->
# 計測と Event Bus publish（orchestration-guide 分冊）

**このファイルは publish の直前に Read する**（review 締めフロー 4 / self-review Step 6.4）。レビュー本体の実行には不要 — **`## 19` だけは例外**で、重複検出（review Step 2.4）の背景を後から引くときに読む（実行自体は SKILL 本文だけで完結する）。

| 節 | 内容 |
|---|---|
| `## 13` | publish 先をメインリポジトリのルートに固定する（worktree で計測ごと消えるのを防ぐ） |
| `## 13.1` | `TS_FILE` のパス導出（並行セッションの衝突回避） |
| `## 14` | 所要時間の区間分割計測（t0 / t1 / wave / t2 / t3） |
| `## 15` | 区間・wave 単価の**実測ベースライン**（数値の正本。旧版の Phase 0 の目安もここの値） |
| `## 16` | `review:completed` payload 契約（両 skill 共通の正本） |
| `## 17` | トークン消費の計測（transcript からの事後集計。publish とは独立に任意実行） |
| `## 18` | 蓄積イベントの振り返り集計（publish の直後に毎回実行。シグナルの読み方） |
| `## 19` | 直近レビューとの重複検出（**review Step 2.4** で参照。self-review は #691 で持たなくなった） |

**マーカー（`t0` / `t1` / `wave` / `t2`）の書き込み自体はレビュー中に行う。** 書き込み位置は各 Step の Step ファイル（review・self-review とも `skills/<skill>/references/step-<番号>.md`）に埋め込んであり、本ファイルを読まなくても実行できる（`## 14` は意味と算出式の正本）。

## 13. Event Bus publish 先の固定（review 締めフロー 4・self-review Step 6.4 共通 / GitHub issue #96）

`event_bus_publish` の書込先は `safe-hook.sh` の `__event_bus_init_log` が `${CLAUDE_PROJECT_DIR:-$PWD}/.claude/events.jsonl` として決める。`CLAUDE_PROJECT_DIR` は未設定のことがあり、その場合 **cwd 相対**になる。これは 2 経路で計測を失う:

- **review**: Step 0 の `EnterWorktree` で cwd が `.claude/worktrees/<name>` に移るため、publish は worktree 側の `events.jsonl` に書かれ、締めフロー 6 の `ExitWorktree(remove)` で worktree ごと消える
- **self-review**: worktree は使わないが、dev-workflow の作業用 worktree 内から実行された場合は同様に worktree 側へ書かれ、Step 8 の teardown で消える

**worktree 進入後に `git rev-parse --show-toplevel` を撮っても解決しない**（worktree 自身を返すため）。`--git-common-dir` は linked worktree 内でも**メインリポジトリの `.git`** を返すので、進入後でもメインルートを導出できる。

**実装は `scripts/publish-review-event.sh` が持つ**（両 skill が同じスクリプトを呼ぶので導出式が二重管理にならない）。以下は仕様であって、SKILL 本文に bash として書き下さない:

- `--git-common-dir` でメインの `.git` を得て、その親を `MAIN_ROOT` とする
- **`GCD` が空のとき `cd "$GCD/.."` を無条件に実行しないこと** — `/..` すなわち `/` に cd してしまい `/.claude/events.jsonl` へ書きに行く。空のときだけ `pwd` にフォールバックする
- `CLAUDE_PROJECT_DIR="$MAIN_ROOT"` を `event_bus_publish` の呼び出しに前置して上書きする（環境の設定値より導出値を優先。EnterWorktree が `CLAUDE_PROJECT_DIR` を worktree に張り替える実装でも正しく main へ落ちる）

### 13.1 開始時刻ファイル `TS_FILE` のパス（セッション識別必須 / GitHub issue #99）

`TS_FILE` も worktree 進入前後で `pwd` が変わると欠測になるため `MAIN_ROOT` から導出するが、**`MAIN_ROOT` だけでは足りない**。`--git-common-dir` は linked worktree からもメインリポジトリの `.git` を返すので、**同一リポジトリの全 worktree で `MAIN_ROOT` が同一**になり `TS_FILE` が 1 本に collapse する。Step 1 は `>` の truncate で書くため、後から始まったセッションが先行セッションのマーカーを消す。

これが厄介なのは、汚染が**欠測（`-1`）ではなく「もっともらしい小さい値」**として入る点（同型の別経路として、t1 / t2 の打点位置を誤ると fleet 区間が agent の起動スパンを覆えなくなる。`dispatch.span_sec` との突合で検出し `-1` に倒す / v2.107.0 / `## 16` の `fleet-span-mismatch`）。`duration_fleet_min` は orchestration-guide.md `## 5` / triage-guide.md `## 7` / design-notes/triage-dynamic-gates.md `## 9` のロールバック判断の一次指標なのに、並行開発環境では静かに過小報告される（実測: 52 分のレビューが約 8 分と出た。43 分後に別 worktree のセッションが `t0` を上書きしていた）。`dev-workflow:worktree-setup` で worktree を並列運用する前提のマーケットプレイスなので、この衝突は例外ではなく常態になりうる。

**パスの識別子はセッション id（`CLAUDE_CODE_SESSION_ID`）から作り、id が無いときだけ `--show-toplevel`（= その worktree 自身のパス）を使う**（v2.130.7 / #247）。どちらも並行セッションを分離できる（`--git-common-dir` は全 worktree で同じ値を返すので分離できない）。toplevel だけで作っていた版は「同一セッション内では Step 1 と publish が同じ worktree の中で走る」ことを決定性の前提にしていたが、**Bash tool は呼び出しのたびに cwd をセッション開始 dir へ戻す**ので、一部の呼び出しにだけ `cd <別 toplevel>` を付けた回（作業用 worktree で開いて main checkout で作業する / main で開いて兄弟 worktree を self-review する）は start / mark / publish が別ファイルに割れていた（打点欠測 16 件中 6 件。publish は割れた側を「打ち忘れ」と誤診し、publish-guard は publish 済みの 8 分後に誤った nag を出した）:

**実装は `scripts/review-timing.sh` が持ち、パス導出は `scripts/lib/review-paths.sh` が正本**（`start` / `mark`（`t1` / `wave` / `t2` / `published`）/ `durations` / `t0` / `epochs` / `waves` / `gaps` / `publish-pending` / `cleanup` / `discard`（中止した回の打点ファイルを捨てる / #247）の 10 サブコマンド。SKILL からはこれを呼ぶだけで、パスの組み立てを本文に書かない。**`t0` と `epochs` は publish 専用の内部用で SKILL からは呼ばない** — `t0` はトークン計測の窓を絞るため、`epochs` は補完値の整合を検算するため）。識別子の仕様:

- **セッション id** を `sid-<id>` として slug にする。id は英数字・`_`・`-` だけを受理し、それ以外（`/` や `..` を含む値）は無いものとして扱う。**id が無いときは worktree のルート**（`--show-toplevel`）を cksum で slug 化する（この経路では cd 先で割れうるので、publish の WARN は「打ち忘れ」と断定しない）。review はさらに `--pr N` で PR 番号を混ぜる（`--pr` は数値のみ受理する）
- **hook は stdin の `session_id` から同じ識別子を作る**（`publish-guard.sh`）。hook の env に `CLAUDE_CODE_SESSION_ID` が載ることは保証されていないため
- **中止した回は `discard` で打点ファイルを捨てる**。識別子がセッション単位になったので、publish せずに終えた回（PR を checkout できない / 重複検出で「中止する」等）を残すと、Stop hook が同じセッションのターン終端で「publish 漏れ」と拾う
- 既知の限界: subagent は親と同じ id を持つので、1 セッションの中で self-review を並行に回す（subagent を worktree で並べる等）と diff・agentctx・打点が 1 ファイルに潰れ、reviewer が別 worktree の diff を黙って読む。SKILL はこの形を想定していない（呼び出し元はどれも逐次）
- `--git-common-dir` は使わない（全 worktree で同じ値を返すので識別子にならない）
- **一時ファイルは `$TMPDIR/claude-code-review-<uid>/`（0700・umask 077）に閉じ込める**。`$TMPDIR` 直下に固定名で置くと、`TMPDIR` 未設定の環境（Linux / CI の多く）で world-writable な `/tmp` に落ち、symlink 先置きによる上書きと未コミットコードの読み取りが成立する
- **この式を他所へ複製しないこと**。以前は 4 スクリプト + ガイドのスニペットに散っており、`fetch-pr-context.sh` だけ空値ハンドリングが違うという乖離が実際に起きていた

- **ブランチ名を識別子に使わないこと**。`git rev-parse --abbrev-ref HEAD` は **detached HEAD でも文字列 `HEAD` を返す**（`git bisect` 中・特定コミットの検証中に発生）。`${VAR:-fallback}` は空でないので発火せず、detached な worktree はすべて同じ slug に collapse する。切り詰め（`cut -c1-40`）も長いブランチ名の共通接頭辞を衝突させる。**「同一ブランチは複数 worktree で checkout できないから強い識別子」という理屈は detached 状態では成立しない**
- **識別子の取得に失敗したときの縮退先は「欠測」であって「誤値」ではない**。`--show-toplevel` が失敗して `pwd` に落ちた場合もパスが変わるだけで、publish 側は別ファイルを読んで `-1`（欠測）になる。他セッションの値を拾って誤報告するより望ましい
- **publish 後の掃除は、`t2` マーカーが残っていることを確認してから行う**:

  ```bash
  grep -q '^t2 ' "$TS_FILE" 2>/dev/null && rm -f "$TS_FILE"
  ```

  これは**所有権チェックではなく、そう振る舞う近似**である。ファイルの中身は `t0/t1/we/w/t2 <epoch>` だけで書き手を識別しないため、パスが衝突した場合には「他セッションが書いた `t2`」にヒットしうる。衝突自体は上の識別子で塞いでおり、このガードは**万一の衝突時に掃除より他セッションの計測を優先する**ための二段目。「自分が書いたファイルにのみ効く」と読まないこと

## 14. 所要時間の区間分割計測（review / self-review 共通 / v2.41.0 で 3 分割・v2.43.0 で explore 追加・v2.60.0 で synthesis 追加）

`duration_min` 単独では **agent の実行時間・メインコンテキストの思考時間・人間の応答待ち**が 1 個の数字に潰れ、どの改善が効いたかを判定できない（実測: 3 体 210 分のサンプルが 1 件あるだけで、内訳が不明なため次の打ち手を選べなかった）。`TS_FILE` に区間マーカーを追記して分割する。

> **測れないものを先に確定しておく（v2.43.0）**: **オーケストレーターが reviewer プロンプトを書いていた時間は、マーカーでは分離できない。** プロンプトのテキストを書く行為が、そのまま Agent call の発行だからである。「書き終わったが、まだ発行していない」瞬間が存在しないため、マーカーを Agent call より前に置けば書く前に発火し、後ろに置けば agent は既に走り出している。実測（v2.43.0 の self-review、reviewer 5 + specialist 1 体）でも、発行直前に置いたマーカーは**7 秒**を記録した一方で fleet 全体は 22 分だった。**プロンプト組み立てコストは `duration_fleet_min` に含まれる**と受け入れ、外出し（orchestration-guide.md `## 3.5`）の効果は `duration_fleet_min` を `size_tier` × `agents.reviewer` × `effort` で層別して見る。マーカーを **Agent call の前後に**増やして測ろうとしないこと。

> **上の禁止の射程（v2.60.0 で明確化）**: 上の結論は「**プロンプト組み立て**時間の分離」についてのもので、そこは正しい。ただし fleet 区間には**もう 1 種類の agent 非稼働時間**がある — **最後の agent wave を回収した後の scoring / dedup / verdict 反映 / レポート生成**である。この区間は「回収済み ＝ 全 agent 終了済み」なので **agent が 1 体も走っていないことが構造的に保証される**。Agent call の前後に置くマーカーではないため上の不可能性に当たらず、`wave` → `t2` として分離できる（`duration_synthesis_min`）。
>
> 動機（実測 / review・1 ファイル 97 行の doc PR・xhigh・reviewer 3 + meta 1 + verify 3）: `duration_fleet_min` 44 分に対し agent wave の実時間は約 24 分（reviewer 8.5 + meta 8.9 + verify 6.2、各 wave 内最長）で、**残り約 20 分（46%）がオーケストレーター側**だった。`duration_triage_min` は 3 分しか出ていないため、**この 20 分はどのフィールドにも現れていなかった**。支配的な区間が構造的に不可視だと「時間が長いから体数を減らす」という誤った打ち手に誘導される（triage-guide.md `## 7` が禁じている混同そのもの）。
>
> **`duration_synthesis_min` は「メイン思考時間」の全量ではない。** wave 間のプロンプト構築・分冊 Read は依然として wave 区間に混ざるため、取れるのは「最後の wave 回収以降」だけ。**オーケストレーター時間の下限値**として読み、`duration_fleet_min - duration_synthesis_min` を「agent wave + wave 間のメイン時間」の合計として扱う。

**マーカーの書き込み点**（いずれも `## 13` の `MAIN_ROOT` 導出式で決めた同じ `TS_FILE` に追記する）:

**打点の規約は 1 本にまとめてある（v2.62.0 / GitHub issue #123 B）**: 「**agent wave を回収したら `mark wave` を打つ。explorer wave なら `--explorer` を付ける**」だけを覚える。旧来は explorer 回収が `t1b`・その他の wave 回収が `t1c` と**打点のたびに種類を判断させて**いたが、実測では `duration_synthesis_min` の保有率が **3 / 49**・`agents.explorer_waves` が **2 / 49** と計測として機能していなかった（両フィールドとも v2.60.0 / v2.61.0 以降のサンプルにしか載らないので全件が打ち忘れではないが、**打点した回自体が数件しかない**）。旧キー（`mark` に `t1b` / `t1c` を渡す形）はエイリアスとして受理し続けるが、**規約としては使わない**。

| キー | 書き込む位置 | 意味 |
|---|---|---|
| `t0` | review Step 1 の冒頭 / self-review Step 1 の、base branch と回し直しの上限を確かめた後（`>` で新規作成。上限で止まる回は打たない） | レビュー開始 |
| `t1` | **最初の agent を一括発行する直前**（review は組み込みを包む agent を発行する直前 = Step 4（GitHub issue #712 より前は explorer か reviewer の発行直前）。self-review は組み込みを包む agent を発行する直前 = Step 3） | triage 区間の終わり |
| `wave --explorer` | **初回 explorer 結果を回収した直後**（GitHub issue #712 より前の review Step 4 の explorer。今はどちらの skill も explorer を起動しない。**複数 wave に分けてしまった場合は wave ごとに毎回**） | explorer wave の終わり（**行数 = explorer wave の本数** → `agents.explorer_waves`） |
| `wave` | **その他すべての agent wave の回収直後**（review は Step 4 の包む agent・仕様整合・コメント整合・規約整合の回収直後、self-review は Step 3 の包む agent・仕様整合・コメント整合・規約整合の回収直後。どちらも包む agent を起動し直したらその回収直後にも打つ。GitHub issue #712 より前の review は reviewer wave / Round 2（#655 以降は起動しない）/ meta + 反証 / 追加反証バッチ の**各回収点で毎回**） | 最後の agent wave の終わり |
| `t2` | **初回レポートを出力した直後**（review Step 7 / self-review Step 6。締めフローに入る前） | fleet 区間の終わり |
| `t3` | publish 時点（ファイルには書かず `date +%s` で取る） | 全体の終わり |
| `ext` | **レビューの外の agent を起動する直前**（review の決定系 doc の design-review 委譲。締めフロー 0 の後・1 の前。打つのは 1 回で、打ち直しても最初の値が残る / GitHub issue #607） | 区間ではない。これより後に起動した agent を publish の計測（`dispatch` と `tokens.sub_*`）から外す上限 |

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" start [--pr N]              # Step 1
bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" mark t1 [--pr N]            # 最初の agent 一括発行の直前（二重記録しない）
bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" mark wave --explorer [--pr N]  # explorer 結果の回収直後
bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" mark wave [--pr N]          # その他の agent wave 回収の直後（毎回・後勝ち）
bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" mark t2 [--pr N]            # 初回レポート出力の直後
bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-timing.sh" mark ext [--pr N]           # レビューの外の agent を起動する直前（委譲する回だけ）
```

- **`ext` の上限を t2 で代えない**: t2 を早く打った回は、t2 の後に起動した fleet の agent を `fleet-span-mismatch`（`## 16`）が検出している。t2 を上限にすると、その agent が計測から消え、早すぎる t2 を検出できなくなる。`ext` が絞るのは sub 側だけで、main 側（`tokens.main_*`）は締めフローを含めて publish まで数える（打った回は design-review の main の消費も入る）

> **`wave` は回収のたびに毎回追記する**（`durations` の awk が後勝ちで最後の値を採る）。「どの wave が最後か」を**オーケストレーターに予測させない**ための設計 — 動的ラウンドは起動可否が実行時に決まるので、「最後の wave の後にだけ書く」という規約にすると、スキップが起きたときに書き忘れて欠測になる。**毎回書けば必ず正しい**。

> **`--explorer` 付きの打点を synthesis 側に混ぜないこと**（スクリプト側で分離済み）。explorer 回収だけ打って reviewer wave の打点を落とした場合、混ぜると `duration_synthesis_min` が reviewer wave を丸ごと含む「もっともらしい過大値」になる。**縮退先は欠測（-1）であって誤値ではない**（`## 13.1` と同じ原則）。

> **`mark` は失敗しない（v2.62.0）**: `start` 未実行・一時ファイル消失でもファイルを作り直し、stderr に警告を出して exit 0 で返す。マーカー 1 個の失敗でレビュー本体を止めない。

> **打点漏れの補完（v2.82.0 / GitHub issue #161）— 何が許され、何が禁じられているか**
>
> 打点はオーケストレーターの記憶に依存しており、**実測で v2.62.0 以降の 10 件中 5 件が 1 つ以上落としていた**（`t1` 1 / `wave` 2 / `explorer-wave` 2 / `t2` 1）。結果として `duration_explore_min` が 4/10・`duration_synthesis_min` が 3/10 で欠測し、**#156 が基準値の裏付けに使った回と #153 が初の `schema 3` サンプルにした回が、どちらも打点漏れで区間内訳を欠いていた**（打ち手を決めるための 2 サンプルが打点漏れで削られた）。
>
> **禁止（変わらない）: publish 時刻からの逆算。** publish 時刻から wave の打点を推定すれば欠測は消えるが、それは誤値であって計測ではない。
>
> **許可: `subagents/agent-*.jsonl` の実測時刻による補完。** `measure-tokens.sh` は #142（起動時刻）と #153（終了時刻）で**既にこれを読んでいる**。`--json` の `wave_clock`（wave ごとの `{n, start, end}`）を `publish-review-event.sh` が受け取り、`review-timing.sh durations --derived-t1 / --derived-explore / --derived-wave` へ渡す。**推定ではなく実測なので誤値にならない**（#142 が `dispatch` で確立した「wave は推定しない。時間閾値も自己申告も要らない」経路と同じもの）。両者を分ける線は「**その時刻が実際に観測されたか**」であって、「補完したかどうか」ではない。
>
> | マーカー | 補完値 | 埋めない条件 |
> |---|---|---|
> | `t1` | 最初の agent の起動時刻 | — |
> | `wave` | **最終 wave** の agent 終了時刻の max | 最終 wave の体が 1 つでも終了時刻を持たない |
> | `explorer-wave` | 先頭から累積して `agents.explorer` に**ちょうど一致**する wave 群の終了時刻の max | 累計が一致しない（＝ 先頭 wave が explorer だと**決め打たない**）/ explorer 群のどれか 1 wave でも終了時刻を持たない / 求めた値が `wave`（最終 wave の終了）より後になる |
> | `t2` | **補完しない** | メイン文脈のイベントで agent transcript に現れない。逆算は上の禁止に当たる |
> | `t0` | **補完しない** | 同上（実測では 0/10 件で落ちている） |
>
> **共通の縮退**: `dispatch` が判定できなかった回（`unresolved` あり）は wave 構成そのものが信用できないので一切埋めない。`t0 <= 補完値 <= t2` を満たさない値も採らない（採ると区間が負や過大になり「もっともらしい誤値」を publish することになる）。**打点が有る区間には触らない** — 補完は穴埋めであって上書きではない。
>
> **`measurement_gaps` は消さない。** 打点漏れ率そのものが観測対象（issue #123 B）で、補完で消すと「打点規約が守られているか」が見えなくなる。補完できたマーカーは別フィールド **`derived_markers`** に載せ、**「区間の欠測率」と「打点漏れ率」を分離して読む**。

> **`t1` を explorer 発行直前に置く理由（v2.41.0 の修正）**: `t1` を reviewer 発行直前に固定すると、explorer wave（high で最大 4 体 / xhigh・max で 6 体）の実時間が triage 区間に丸ごと混入し、「メインコンテキストの思考時間の代理指標」という `duration_triage_min` の定義が成立しない。explorer を配置したレビューで triage が膨らみ、**「思考量が主因」という誤診に誘導される**（そしてプロンプト圧縮という誤った打ち手を選ばせる）。agent wave はすべて fleet 側に入れる。

> **explorer wave 区間（現 `wave --explorer`）を足した理由（GitHub issue #100 D）**: 上の修正の副作用として、fleet 区間に「explorer wave + reviewer wave + 動的ラウンド + プロンプト構築 + scoring」が全部入り、**どの wave が何分かかったのかが分からない**。`t1`→ 最初の `wave --explorer` を切り出すと explorer wave 単独の実時間が取れ、旧版が Phase 0 で示していた wave 単価の目安を実測で裏付けられた（v2.43.0 の実測: explorer 2 体で 5.9 分。**累計の実測値は `## 15`**）。
>
> **この区間も「純粋な agent 時間」ではない**（explorer プロンプトを書く時間が入る）。ただし explorer は体数も 1 体あたりのプロンプトも reviewer より小さいので汚染は相対的に小さい。**「メインコンテキストの思考時間」を測るフィールドではない** — それは上記のとおり原理的に測れない。
>
> explorer を配置しなかったレビューでは `wave --explorer` を打たず `duration_explore_min` は `-1`（該当なし）にする。0 を publish すると「explorer wave が一瞬で終わった」と誤読される。

> **explorer wave 打点の行数が `agents.explorer_waves` になる（v2.61.0 / GitHub issue #122）**: explorer は「同一メッセージ内で一括発行する」規約（orchestration-guide.md `## 0`）だが、**破ったことが計測に現れないため事後に気づけなかった**（実測: 1 体を単独発行してから残り 3 体を次のメッセージで出したため `duration_explore_min` が 18 分 = 7.7 + 9.2 になった。一括なら wave 内最長の約 9 分で済んでいた）。**wave ごとに `mark wave --explorer` を打てば行数がそのまま wave 本数になる**ので、追加のマーカー種別を増やさずに検知できる。`durations` は最後の explorer 打点を採るため、分割しても `duration_explore_min` は全 wave を覆う。
>
> 値の注入と警告は `publish-review-event.sh` が行う（**SKILL 側は `agents.explorer_waves` を渡さない**）。`>= 2` なら「一括発行が破られた」、`agents.explorer >= 1` かつ `0` なら「打点が見つからない」を stderr に WARN し（打ち忘れのほか、session id の無い環境で打点ファイルが割れた回も含むので「打ち忘れ」とは断定しない / v2.130.7 / #247）、**どちらもレポート末尾に `⚠️ 計測: ...` を 1 行追記するよう指示する**（v2.67.0 / GitHub issue #135。Round 2 の追加 explorer には `--explorer` を付けない規約があるので、`>= 2` は初回 wave の分割を意味する＝断定してよい）。

**publish 時の算出**（欠測は `-1`。ファイルが無い / マーカーが欠け**かつ補完もできない**場合も 0 と混同しない）は `scripts/publish-review-event.sh` が `review-timing.sh durations` 経由で行い、`duration_*` フィールドを payload に注入する。**SKILL 側は `duration_*` を渡さない**（LLM に時刻計算をさせない）。

- `duration_min`（= `$DUR`）は **従来どおり全体**（t0→t3）。後方互換のため意味を変えない
- `duration_triage_min` = t0→t1: PR/diff 収集・構成の判定（self-review は #691、review は #712 より前の版では、起動前検算も含む）。**メイン思考量の代理指標として使わない**（explorer 未配置なら reviewer プロンプト構築が丸ごとここに入り、配置していても explorer プロンプトの構築が入る）
- `duration_fleet_min` = t1→t2: 最初の agent 発火から初回レポートまで。**agent wave の実時間 + プロンプト構築 + scoring/レポート生成**。プロンプト構築コストはここに含まれる（上記のとおり分離できない）
- `duration_explore_min` = t1→ 最後の explorer wave 打点: explorer wave の実時間（`duration_fleet_min` の内数）。explorer 未起動時は `-1`。旧版の wave 単価の実測値（集計後の値の置き場は `## 15`）
- `duration_synthesis_min` = 最後の agent wave 打点→t2: **最後の agent wave 回収から初回レポートまで**（`duration_fleet_min` の内数 / v2.60.0）。scoring・dedup・verdict 反映・レポート生成で、**agent 非稼働が構造的に保証される唯一の区間**。オーケストレーター時間の**下限値**として読む（wave 間のプロンプト構築・分冊 Read は wave 区間側に残るため全量ではない）。打点欠測時は `-1`（**ただし `wave` は agent の実測時刻で補完されうる** → 上の「打点漏れの補完」）。**支配率（syn ÷ fleet）は `review-retro.sh` が世代別に出す**（v2.114.0 / GitHub issue #218）: 30% 以上の回を「支配的」とし、その割合が 10% 以上の層で ⚠️。閾値は実測（n=71: 中央値 5% / 75% 点 15% / 90% 点 35%）の 90% 点付近に置いた。中央値だけでは fleet 92 分中 40 分が synthesis だった回（他リポジトリの 1 回）が見えず、`## 7` が禁じる体数削減に誘導される
  - **用途**: `duration_fleet_min` が大きいときの打ち手の切り分け。`duration_synthesis_min` が支配的なら打ち手は**メイン側**（分冊の遅延読み込み・可変部の圧縮・scoring の機械化）であって体数削減ではない。逆に小さければ wave 側（直列 wave 数・1 体あたりの探索量）を見る
  - **`duration_explore_min` と同じく fleet の内数**なので、区間の和を `duration_fleet_min` と一致させる検算をしない
- `duration_closing_min` = t2→t3: 締めフロー（精査・解説・ドラフト）。**大半が人間の応答待ち**なので、他の 2 区間と混ぜて比較しない
  - **publisher 差分（必読）**: review は `レポート → 締めフロー 1〜3（人間待ち）→ 締めフロー 4 publish` の順なので t2→t3 が人間待ちを捉える。**self-review は publish（Step 6.4）が Step 7 の修正より前**にあり構造上 ≒0 になるため、**self-review は `duration_closing_min` に `-1`（測定不能）を入れる**。0 を publish すると「人間待ちが無かった」と誤読される
  - 同じ理由で **`duration_min`（全体）の意味も publisher 間で非対称**（review は締めフロー込み / self-review は Step 7 手前まで）。集計は `plugin` フィールドで層別してから行い、区間比較には `duration_fleet_min` を使う
  - **publish の脱落と、遅れて気づいた回の扱い（v2.66.0 / GitHub issue #133）**: publish は副作用のみで標準出力に何も足さないため、**踏み忘れても実行中は誰も気づかない**（self-review は Step 6.4 の後に Step 7 の修正作業が控えており、「指摘は全部修正して」と言われている回ほど落ちる）。二重で塞ぐ:
    - `mark t2` が「締めは publish で終わる」ことを stdout に出す（**打点の直後 ＝ 落ちる直前**に言う）
    - `review-timing.sh publish-pending [--pr N]` が「**`t2` があって `pub` が無い**」で未 publish を検出する。呼ぶ位置は self-review Step 7 冒頭（**embed / 指摘 0 件でもここだけは実行する**）/ review 締めフロー 5。**ファイル不在は無言**（publish 済みで掃除された回と「そもそも計測していない」を区別できないので、鳴らす側に倒すと毎回鳴る）
    - **`pub` マーカーと掃除の順序が判定の土台**（v2.66.0 のセルフレビュー指摘）: `publish-review-event.sh` は `event_bus_publish` に**成功したときだけ** `mark published` を打ち、そのときだけ一時ファイルを掃除する。旧版は成否に関わらず掃除していたため、**イベントが書かれなかった回ほど痕跡が残らない**という逆向きの縮退になっていた（打点ごと消えて再 publish もできず、ガードもファイル不在で無言）。失敗回は一時ファイルを残すので、同じ引数で再実行すれば復旧できる
    - 遅れて publish した self-review は **`duration_min` を `-1`（欠測）に倒し `measurement_gaps` に `late-publish` を立てる**（t2→publish が **10 分以上**）。契約と違う区間を「もっともらしい大きい値」として載せない（`## 13.1` と同じ原則）。**review には掛けない** — あちらは締めフロー（人間待ち）を含むのが契約なので大きいこと自体が正常。`duration_fleet_min` 以下の区間は t2 までで閉じているので影響を受けない
- **triage / fleet / closing の和は `duration_min` と一致しない**ことがある（マーカー欠測時）。一致を仮定した検算をしない。`duration_explore_min` は fleet の**内数**なので和に足さない
- 旧サンプルとの層別: `duration_triage_min` フィールドの存在が v2.41.0 以降の publish マーカーになる（triage-guide.md `## 7` のロールバック条件が `agents` フィールドで版を切るのと同じ流儀。日付では切らない）。`duration_explore_min` の存在が v2.43.0 以降・`duration_synthesis_min` の存在が v2.60.0 以降のマーカー
- **`duration_*` が並行セッションに汚染されていないこと**は `## 13.1` の `TS_FILE` セッション識別に依存する。識別子を持たない版（v2.43.0 未満）の値は、同一リポジトリで worktree を並列運用していた期間について「もっともらしい過小値」を含みうるため、ロールバック判断の基準側に使わない

## 15. 区間・wave 単価の実測ベースライン（実測値の正本 / v2.78.2・v2.156.2 で opus-5-5 に取り直し・v2.162.1 で xhigh を更新 / GitHub issue #155）

<!-- METRICS-BASELINE: generation=claude-opus-5-5 taken=2026-10-25 review_xhigh_need=0 -->

**各区間の実測値はここだけに書く。** ほかの文書に同じ数値を書かず、本節を指す（実測が動いたら本節だけを直せば済む）。

**現行のベースライン（opus-5-5 / medium・high は 2026-10-16、xhigh は 10-25 に取り直し）**: 計測ストア 2 本の、モデル世代が opus-5-5 だけの回から再レビュー（`invocation.rereview`）を除いた回。medium・high は 2026-09-23〜10-15 の 103 件（self-review 98・review 5）。**xhigh は 2.158.0 以降（10-19〜10-24）の 15 件（`m1` 5・`m2` 10 / self-review 10・review 5）** — xhigh の review が 5 件たまったので更新の条件を満たした（旧値は表の下）。**effort で割る** — effort が wave の本数と 1 体の深さを決めるので、混ぜると medium の速さと xhigh の遅さが平均されてどちらの目安にもならない。max は回っていないので xhigh の値を使う。`dispatch` 由来の 3 行は transcript の取り違え（#246）が直った版（2.130.6 以上）に絞った。

| 区間 | medium | high | xhigh | 出典フィールド |
|---|---|---|---|---|
| triage（t0→t1） | 1 分未満（n=39） | 1 分未満（n=64） | 中央値 1 分（90% 点 3 / n=15） | `duration_triage_min` |
| explorer wave（起動した回） | 中央値 2 分（n=13） | 中央値 2 分（90% 点 4 / n=21） | 中央値 8 分（90% 点 33 / n=5） | `duration_explore_min` |
| 最大の wave 間隔（合算） | **中央値 2.4 分**（1.6〜2.9 / n=11） | **中央値 2.9 分**（1.8〜5.4 / n=16） | **中央値 20.6 分**（5.1〜53.4 / n=10） | `dispatch.max_inter_wave_sec` |
| └ うち前 wave の agent 実行 | 中央値 92 秒（比 59%） | 中央値 111 秒（比 57%） | 中央値 1,076 秒（比 90%） | `dispatch.inter_wave_agent_sec` |
| └ うち orchestrator の統合作業 | 中央値 58 秒 | 中央値 63 秒 | 中央値 115 秒 | `dispatch.inter_wave_idle_sec` |
| fleet（t1→t2） | 中央値 4 分（90% 点 7 / n=39） | 中央値 4 分（90% 点 12 / n=64） | 中央値 25 分（90% 点 117 / n=15） | `duration_fleet_min` |
| synthesis（最後の wave→t2） | 1 分未満 | 1 分未満 | 中央値 1 分（90% 点 2） | `duration_synthesis_min` |
| closing（t2→t3 / **review のみ**） | medium・high で中央値 5 分（0〜95 / n=5） | | 中央値 21 分（2〜556 / n=5） | `duration_closing_min` |

- 範囲は 10% 点〜90% 点。分の値は payload が整数分なので、1 分未満は 0 と記録されている。closing は大半が人間待ち
- **xhigh の旧値**（2.156.2 で取った 09-23〜10-15 の 14 件）: explorer 6 分・最大の wave 間隔 10.5 分（6.1〜15.2）・fleet 21 分（90% 点 51）。2.158.0 以降で倍前後に伸びた。同じ時期に self-review の報告閾値の既定が MINOR になった（#297）が、**伸びを閾値に帰属させない** — 後の 15 件は review 5 件（閾値 MAJOR）を含み、reviewer 10 体のフル構成の回の比率と diff の規模も違う。xhigh の self-review では 1 体あたりの往復（中央値 19 → 25）と本文の MINOR（large でフル構成の回は中央値 26 件）も増えている
- **medium / high の wave は 2 本**（explorer → reviewer。`wave_sizes` は `[1,4]`〜`[2,8]`）で、最大の wave 間隔は explorer wave に統合作業 1 回を足したもの。xhigh は reviewer の後に反証・meta・Round 2 の wave が続き、reviewer 1 体の実行が長い（12 体の wave を含む）
- **統合作業の比率は effort で逆転する**。旧ベースライン（下の 15.1）の「fleet の約 92% は agent」は xhigh 中心の母集団の値で、opus-5-5 の xhigh（93%）とは合う。medium / high では agent が 2 分前後で終わるので、統合作業の 1 分前後が wave 間隔の 4 割を占める。ただし移り目は 1 回なので、全部消しても fleet 4 分のうち約 1 分
- 集計は計測ストアの行を直接読んだ（`review-retro.sh` は区間を effort で割らない）。取り直すときは `scripts/metrics-update.sh --generation <世代>` の比較表を使う（世代・effort・size_tier・delta / full で割り、再レビューを除き、dispatch とトークンを 2.130.6 以上に絞る / GitHub issue #480）。**合算値を下げる方向に丸めない**（見積もりが外れるコストの方が高い）
- **更新の条件**: 世代が変わったとき、または xhigh 以上の review が 5 件たまったとき（xhigh の review 5 件で満たし、10-25 に xhigh 列を取り直した）。次は世代が変わったとき。世代の変化は、`taken`（表に入れた最後の回の翌日。UTC の日付）以降の回をマシンをまたいで時刻順に並べ、世代の分かる直近 4 回に印の世代が 1 回も無いかで見る（比べるために別のモデルで 1 回回しただけでは変わらず、旧世代の回が多く積み上がっていても、全マシンが移ってから 4 回で気づく。マシンごとに世代が違う時期は、旧世代のマシンが回っている間は変わらない）。条件の判定は `scripts/metrics-update.sh` が節の先頭の `METRICS-BASELINE` の印（世代・取り直した日・xhigh の review の件数。0 は xhigh の条件を消化済みの意味）を読んで出す。**取り直したら表と一緒に印も直す**。**本表は手で更新する** — retro は毎回の実行時点の値を出すが、doc 側の目安は版として固定しておかないと提示が回ごとにぶれる

### 15.1 旧ベースライン（2026-08-21 / v2.78.2・v2.82.3）

世代を payload に載せる前（#169）の母集団で、xhigh の self-review が中心。現行の目安には使わない。比べるときは effort を揃える（下の値は上表の xhigh 列と同じ桁にある）。

| 区間 | 実測 | n | 出典フィールド |
|---|---|---:|---|
| explorer wave | **中央値 6 分** | 29 | `duration_explore_min` |
| explorer 以降の wave 間隔（合算） | **14〜34 分** | 5 | `dispatch.max_inter_wave_sec` |
| └ うち前 wave の agent 実行 | **中央値 89.0%**（78.1〜93.5%） | 6 | `dispatch.inter_wave_agent_sec` |
| └ うち orchestrator の統合作業 | **中央値 11.0%**（6.5〜21.9%） | 6 | `dispatch.inter_wave_idle_sec` |
| fleet 全体に占める orchestrator の待ち | **中央値 8.4%**（0〜14.3%） | 6 | `wave_clock`（後付け / 下記） |
| 末尾 1 体 wave の実行時間 ÷ fleet span | **中央値 14.8%**（11.6〜25.5%） | 3 | `wave_clock`（後付け / 下記） |
| triage（t0→t1） | 中央値 2 分 | 53 | `duration_triage_min` |
| fleet（t1→t2） | 中央値 41 分 | 52 | `duration_fleet_min` |
| synthesis（最後の wave→t2） | 中央値 1.5 分 | 26 | `duration_synthesis_min` |
| closing（t2→t3） | 中央値 17 分 | 21 | `duration_closing_min`（**review のみ** / 大半が人間待ち） |

- この母集団では explorer wave（6 分）だけが安く、目安を外していたのは **reviewer → 反証** の間（5/5 件が 16 分超）だった。旧版の Phase 0 はこれを受けて層（explorer / 以降）で分けて提示していた
- **fleet の約 92% は agent が回っている時間**（orchestrator の待ちは中央値 8.4% / 最大 14.3%）。往復削減（`design-notes/pending-optimizations.md ## 2` の延長）で縮められる上限がここで、**全部消しても 1 割に届かない**。壁時計の打ち手は wave の本数ではなく **1 体あたりの実行時間**にある（#156 の「1 体あたりの読む量」と同じ対象を別の軸から見たもの）。opus-5-5 の xhigh でも同じ（上表 93%）
- **後付け値の 2 行は publish 済み payload には無い**。`wave_clock` は payload に載せない契約（`## 16`）なので、生存している `subagents/agent-*.jsonl` に `[t0, t2]` の窓をかけて事後に算出した。**`review-retro.sh` には出ない**
- 別経路の実測（review / small 帯 / `## 14` の v2.60.0 の注記）とも矛盾しない: agent wave 実時間 約 24 分（reviewer 8.5 / meta 8.9 / verify 6.2 ＝ 各 wave 内最長）に対しオーケストレーター側が約 20 分で、**reviewer wave の 8.5 + 20 = 28.5 分**は上のレンジに収まる。`## 14` は内訳側・本表は合算側で、**同じ現象を別の切り口で測っている**

### 15.2 `max_inter_wave_sec` の読み方（現行・旧の両方に当てはまる）

- **`max_inter_wave_sec` は「wave 単価」そのものではない** — wave N の agent 実行時間と、その後のオーケストレーターの統合・dedup・scoring が合算されている（内訳は表の 2 行 / `dispatch.schema` 3 以上 / GitHub issue #153）。ただし **Phase 0 の見積もりが約束するのは実時間**なので、提示は合算値のまま行う
- **`max_inter_wave_sec` を「次の wave の費用」と読まないこと**（v2.82.3 / #153 Phase 2）。この値は **wave N 起動 → wave N+1 起動**なので、**wave N+1 がまだ起動していない区間**を含む。そこを次の wave の費用に数えると単価を数倍に見積もる（実測: `wave_sizes` が `[5,1]` の回で `max_inter_wave_sec` は fleet span の 74.5% を占めるが、**末尾 1 体そのものは 25.5%** で残りは wave 1 の reviewer 5 体が回っていた時間）。**wave の費用は `wave_clock` の `end - start` で直接測る**

## 16. `review:completed` payload 契約（review 締めフロー 4・self-review Step 6.4 共通 / 正本）

**両 skill で同一フィールド名を使う**（subscriber が publisher を区別せず集計できるようにするため）。skill 固有の差分だけを各 skill の publish の Step（review の Step 7 の締めフロー 4 = `skills/review/references/step-7.md`、self-review の Step 6.4 = `skills/self-review/references/step-6.4.md`）に書き、フィールドの意味はここを正本とする。

### payload テンプレート（v2.62.0 で SKILL から移設）

**`<...>` を実値で埋めてそのまま `--payload` に渡す。渡すのは実行時の事実だけ**（件数 / bool / `skip_reason` / 実効設定値）。

> **版マーカーの整数は渡さない**（v2.65.0 / GitHub issue #125）。`schema` / `gate_schema` / `attribution_schema` / `calibration_schema` は `publish-review-event.sh` が注入する。以前は「常に N を入れる」定数を**テンプレートの一部として手書き**させていたが、版が上がるたびにテンプレ追従が要り、**version drift 中に漏れる**（実測: `recall_skeptic.gate_schema` に導入後の miss / `calibration_schema` は 1 セッション中に 2 版跨いだため落ちた）。落ちるとサンプルが**逆の版バケツに入って集計を汚す**ので、単なる欠測より悪い。スクリプトは版付きディレクトリ配下にあり自分の版の定数を知っているので、注入なら構造的に漏れない。
>
> 同様に `duration_*` / `agents.explorer_waves` / `measurement_gaps` / `diff_digest` / `diff_files` / `tokens` / `machine_id` / `plugin_version` / `review_scope` / `plan_expected` / `reviewed_tree` / `rerun` / `review_kinds` / `finding_ledger` / `builtin_run` / `spec_run` / `comment_accuracy_run` / `claude_md_compliance_run` も**渡さない**（スクリプトが注入する）。
>
> **`inflated_axes` / `demoted_types` は必ず親オブジェクトの中に置く**（v2.107.0 / GitHub issue #208）。テンプレートの JSON は折り返しで親子関係が視覚的に切れるため、**トップレベルへ書いた回が実測で 5 件**あった。誤置すると `measurement_gaps` に `payload:<field>.misplaced` が立ち、**その値は集計されない**（publish は正しい位置へ移さない）。同様に **`agents` には契約の 7 キー以外を足さない**（動的層は `recall_skeptic` / `meta_reviewer` の専用フィールドで観測する。self-review の Markdown 推敲 agent も `md_polish`、組み込みを包む agent は `builtin_review`、コメント推敲の専任 agent は `comment_polish` で観測し、`agents` に数えない）。契約外のキーは `payload:agents.vocab` が立つ。
>
> **層のオブジェクトそのもの（`pre_adjust_counts` / `adversarial_verify` / `recall_skeptic` / `meta_reviewer`。self-review は `md_polish`・`comment_polish` も、self-review と review は `builtin_review`・`comment_accuracy`・`claude_md_compliance` も）は必ず入れる。** 落ちた場合は版マーカーを注入する先が無いので、`measurement_gaps` に `payload:<field>` を立てて可視化する（空オブジェクトを捏造すると「起動記録なし」として母集団に混ざるため注入しない）。`fired` を落とした場合も同様に `payload:<field>.fired` が立つ。

### 分母の使い分け（`dispatch` の体数 / GitHub issue #154）

`dispatch` は体数を 6 つ持つ。**用途ごとに使う値が違う**ので混ぜないこと。

| フィールド | 意味 | 使うところ |
|---|---|---|
| `agents` | 窓内 transcript の総数（捨てられた試行・孫を含む） | **コストの分母**（sub トークンと同じファイル集合） |
| `agents_completed` | `spawnDepth` が 1 かつ結果が返った体（`agents_builtin` と `agents_outside` の体を除く。下の 2 行も同じ） | **自己申告との突合**（`agents-mismatch`） |
| `agents_abandoned` | 結果が返っていない / `is_error` / 完了以外の通知だけの体 | 内訳（`agents-abandoned`） |
| `agents_nested` | 孫 agent（`spawnDepth` が 2 以上）で結果が返った体 | 内訳（`agents-nested`） |
| `agents_builtin` | 組み込みの `/code-review` の部分木（包む agent の fork とその孫 / GitHub issue #691）。結果の有無も深さも問わない | 内訳（申告には入れない。wave の判定にも入れない） |
| `agents_outside` | main が起動したレビュー以外の体（web-fetch・Explore など。`agent_prompts` の対象から外れる体と同じ / GitHub issue #648）。結果の有無を問わない | 内訳（申告には入れない。wave の判定にも入れない） |

不変条件: `completed + abandoned + nested + builtin + outside == agents`。`agents_builtin` と `agents_outside` は結果の有無に依らず決まるので、分解できない回（他の 3 つが `null`）にも載り、publish の突合は `agents - agents_builtin - agents_outside` に落とす。`agents_outside` を持たない旧版の回は、`agents_completed` にレビュー以外の体を含む。

**組み込みの部分木の見分け方**（`dispatch.schema` 5 のまま / #691）: 組み込みを subagent から呼ぶと fork で動き、fork の `meta.json` は `toolUseId` を持たず `parentAgentId`（包んだ subagent の agentId。ファイル名 `agent-<id>.jsonl` の id）と `spawnDepth: 2` を持つ。親が包む agent（main の Agent 呼び出しの指示が `references/prompts/builtin-review.md` を含む）の fork と、部分木の中の transcript が起動した孫（`toolUseId` が部分木のファイルの tool_use を指す）を部分木に入れる。部分木は Agent の tool_use から起動していないので、`unresolved` に数えず、wave と `single` の判定から外す

**「結果が返った」の判定は起動の形で分かれる**（`dispatch.schema` 5 / GitHub issue #348）。CC 2.1.302 以降、メイン会話の Agent は常に background で起動し、Agent の tool_result は起動の受付（`Async agent launched successfully.`）しか返さない。受付を返した体は完了通知（`<task-notification>` の `<status>`）に `completed` があれば結果が返ったとみなし、通知が無い・`failed` / `killed` / `stopped` / `running` だけの体は `agents_abandoned` に数える（resume で `completed` の後に `killed` が来ても完了のまま）。それより前の同期起動の体は従来どおり tool_result が `is_error` でないかで見る。通知は main の `user` 行・`attachment`（`queued_command`）・`queue-operation` 行に載り、孫 agent の通知は `queue-operation` にしか無い。受付を返した体がいるのに通知を 1 件も引けない回は分解ごと出さない。

**schema 4 以下の 2.1.302 以降の回は読み替える**: 起動した体がすべて `agents_completed` に数えられ、`agents_abandoned` は捨てられた試行があっても 0、`waves_effective` も再試行の wave を含む。この区間で `agents_abandoned=0` や `agents-mismatch` が立たないことを「再試行が無かった」と読まない（実測: 利用者が 14 体を止めた回が schema 4 では `completed 56 / abandoned 0`、schema 5 では `42 / 14`）

**`agents` を減らさない理由**: sub 側のトークン集計と同じファイル集合なので、
「1 体あたり cache_read」の分母として正しい唯一の値。捨てられた試行も孫も実コストを
食っている。実測でユニーク数を分母にすると 4,941k が 11,364k ＝ 2.30 倍に化け、
起きていない退行として読める。

**`description` を判定に使わない理由**: 自由文で書式が安定しないうえ、Round 2 は仕様上
同じ reviewer を再起動して出力を置換するので、字面では正当な再起動と再試行を区別できない
（実測: 重複 38 件中 26 件が正当な別起動）。

`waves_effective` も同じ考え方で、**捨てられた試行の wave を除いた本数**。一括発行の
判定はこちらを使う（`waves` は実際に走った本数として据え置く）。

### 版マーカーの現行値

**`publish-review-event.sh` の `SCHEMA_MARKERS` と本表は同値でなければならない**（v2.67.0 / GitHub issue #134）。値の意味（どの版が何を指すか）は各フィールドの節が正本で、本表は**現行値だけ**を機械可読な形で持つ。`validate_plugin_quality.py` の `schema-markers` チェックが両者を突合し、ずれていれば Critical で落とす — 注入方式に移した時点で「2 箇所を人手で揃える」関係が SKILL↔doc から script↔doc へ移っただけで、**SSoT pin は md 限定なのでこの関係を宣言できない**（ADR-20260813223000）。

| payload フィールド | 版マーカー | 現行値 |
|---|---|---|
| `findings_class` | `schema` | 1 |
| `pre_adjust_counts` | `schema` | 2 |
| `below_threshold_counts` | `schema` | 1 |
| `appendix` | `schema` | 1 |
| `adversarial_verify` | `calibration_schema` | 3 |
| `adversarial_verify` | `gate_schema` | 3 |
| `recall_skeptic` | `attribution_schema` | 2 |
| `recall_skeptic` | `gate_schema` | 5 |
| `meta_reviewer` | `gate_schema` | 4 |
| `md_polish` | `gate_schema` | 1 |
| `builtin_review` | `gate_schema` | 1 |
| `comment_accuracy` | `gate_schema` | 1 |
| `claude_md_compliance` | `gate_schema` | 1 |
| `comment_polish` | `gate_schema` | 2 |

- **`tokens.schema` は本表に載せない**（＝ `SCHEMA_MARKERS` に入れない）。`SCHEMA_MARKERS` は「層のオブジェクトが無ければ `payload:<field>` gap を立てる」経路と対になっているが、`tokens` は **transcript を引けたかどうかで載る回と載らない回がある**（欠測は専用の `tokens` gap で表現済み）。二重に gap が立つのを避けるため、この種のフィールドは構築ブロック側のリテラルで持つ（現行 `tokens.schema: 3`）。**`dispatch.schema` / `models.schema` も同様に本表に載せない** — こちらは版を `measure-tokens.sh` が持つので、publish 側で上げると出所が 2 つに割れる。**v2.70.0 より前は「review 限定だから」が理由だった**が、self-review にも載るようになったので理由が変わった（結論は同じ / GitHub issue #143）
- **`md_polish` と `comment_polish` は self-review だけ、`builtin_review`・`comment_accuracy`・`claude_md_compliance` は self-review と review（中核が組み込みの skill / GitHub issue #712）のフィールド**である。そのため、オブジェクトが無いときの `payload:md_polish` / `payload:comment_polish` gap は self-review の publish でだけ立てる。`payload:builtin_review` / `payload:comment_accuracy` / `payload:claude_md_compliance` gap はこの 2 つの skill の publish でだけ立てる（ほかの publisher で毎回立たないように。publish はプラグイン名で分ける）。版マーカーの注入は両 skill で同じ経路を通る
- **`review_scope.schema` も本表に載せない**（GitHub issue #313）。triage-signals.sh を経ない回（旧版・triage が途中で止まった回）には無いのが正常で、`SCHEMA_MARKERS` に入れると `payload:review_scope` の gap が毎回立つ。版は publish の構築ブロックにリテラル（`schema: 1`）で持つ
- 値を変えるときは**本表と `SCHEMA_MARKERS` を同時に直す**。片方だけ直すと publish の実データ（スクリプトが正）と doc の解釈（本表が正）がずれ、下流の層別が静かに誤る

review 用（`--plugin code-review:review --pr <PR番号>`）— review の中核も組み込みの `/code-review` なので（GitHub issue #712）、層の書き方は下の self-review 用と同じ（`agents` は仕様整合・コメント整合・規約整合の reviewer の体数だけ・3 層は `skip_reason` が `builtin`）。違いは `pr` が PR 番号・`review_mode`（`default` / `emergency`）と `head_verified` を持つ・`comment_polish` と `md_polish` を持たない・`builtin_review.target` が `pr` で `pushed_skipped` が 0 の 4 点と、`builtin_review`・`comment_accuracy`・`claude_md_compliance` の `skip_reason` の取りうる値。`review_mode` の語彙の残りの 4 つ（`doc-review` / `dba` / `supply-chain` / `skip`）は #712 より前の回にだけ出る:

```json
{
  "pr":"<number>","effort":"<low|medium|high|xhigh|max>","size_tier":"<small|medium|large>",
  "review_mode":"<default|emergency>",
  "head_verified":{"ok":<n>,"mismatch":<n>,"unknown":<n>},
  "agents":{"explorer":0,"reviewer":<0|1|2|3>,"specialist":0,"round2":0,"verify":0,"verify_findings":0},
  "pre_adjust_counts":{"blocker":<n>,"critical":<n>,"major":<n>,"minor":<n>},
  "below_threshold_counts":{"blocker":<n>,"critical":<n>,"major":<n>,"minor":<n>,
    "demoted_types":{"base_derived":<n>,"misread":<n>,"overstated_impact":<n>,"miscategorized":<n>,"unknown":<n>}},
  "severity_threshold":"<BLOCKER|CRITICAL|MAJOR|MINOR>",
  "blocker_count":<n>,"critical_count":<n>,"major_count":<n>,"minor_count":<n>,
  "missing_coverage":[<json-array of focus names>],
  "result_grid":{"high":<n>,"medium":<n>,"low":<n>,"skip":<n>,"error":<n>},
  "findings_class":{"lint":<n>,"test":<n>,"judgement":<n>},
  "adversarial_verify":{"fired":false,"skip_reason":"builtin","confirmed":0,"refuted":0,"uncertain":0,"severity_inflated":0,"contested":0,
    "inflated_axes":{"base_derived":0,"misread":0,"overstated_impact":0,"miscategorized":0,"unknown":0}},
  "recall_skeptic":{"surface":<bool>,"fired":false,"skip_reason":"builtin","launch":null,"findings_added":0,"findings_overlap":0},
  "meta_reviewer":{"fired":false,"skip_reason":"builtin","findings_added":0},
  "appendix":{"listed":<n>,"recommended":<n>},
  "comment_accuracy":{"fired":<bool>,"skip_reason":<"no-signal"|"emergency"|null>},
  "claude_md_compliance":{"fired":<bool>,"skip_reason":<"no-rule-docs"|"not-rules"|"emergency"|null>},
  "builtin_review":{"fired":<bool>,"skip_reason":<"skill-error"|"unparsed"|"wrapper-failed"|null>,"launched":<n>,
    "target":"pr","pushed_skipped":0,
    "returned":{"important":<n>,"pre_existing":<n>,"nit":<n>},"excluded":<n>,"demoted":<n>}
}
```

self-review 用（`--plugin code-review:self-review`）— **`pr` は `"local"` 固定 / `head_verified` と `review_mode` を持たない / `comment_polish` を持つ / `md_polish` を持つ**、の 4 点が上との差。`builtin_review`・`comment_accuracy`・`claude_md_compliance` は両方にあり、取りうる値だけが違う。self-review の中核は組み込みの `/code-review` なので（GitHub issue #691）、`agents` は `explorer` 0・`reviewer` は spec-compliance・comment-accuracy・claude-md-compliance の reviewer の体数（0〜3 / comment-accuracy は GitHub issue #701、claude-md-compliance は #774）、`adversarial_verify` / `recall_skeptic` / `meta_reviewer` は起動しない（`skip_reason` は `builtin`）。組み込みを包む agent とコメント推敲の専任 agent は `agents` に数えず、`builtin_review.launched` と `comment_polish.fired` で申告する:

```json
{
  "pr":"local","effort":"<low|medium|high|xhigh|max>","size_tier":"<small|medium|large>",
  "agents":{"explorer":0,"reviewer":<0|1|2|3>,"specialist":0,"round2":0,"verify":0,"verify_findings":0},
  "pre_adjust_counts":{"blocker":<n>,"critical":<n>,"major":<n>,"minor":<n>},
  "below_threshold_counts":{"blocker":<n>,"critical":<n>,"major":<n>,"minor":<n>,
    "demoted_types":{"base_derived":<n>,"misread":<n>,"overstated_impact":<n>,"miscategorized":<n>,"unknown":<n>}},
  "severity_threshold":"<BLOCKER|CRITICAL|MAJOR|MINOR>",
  "blocker_count":<n>,"critical_count":<n>,"major_count":<n>,"minor_count":<n>,
  "missing_coverage":[<json-array of focus names>],
  "result_grid":{"high":<n>,"medium":<n>,"low":<n>,"skip":<n>,"error":<n>},
  "findings_class":{"lint":<n>,"test":<n>,"judgement":<n>},
  "adversarial_verify":{"fired":false,"skip_reason":"builtin","confirmed":0,"refuted":0,"uncertain":0,"severity_inflated":0,"contested":0,
    "inflated_axes":{"base_derived":0,"misread":0,"overstated_impact":0,"miscategorized":0,"unknown":0}},
  "recall_skeptic":{"surface":<bool>,"fired":false,"skip_reason":"builtin","launch":null,"findings_added":0,"findings_overlap":0},
  "meta_reviewer":{"fired":false,"skip_reason":"builtin","findings_added":0},
  "appendix":{"listed":<n>,"recommended":<n>},
  "comment_polish":{"fired":<bool>,"skip_reason":<"no-delta"|"no-code-file"|"no-signal"|"scope"|null>,"suggested":<n>},
  "md_polish":{"fired":<bool>,"skip_reason":<string|null>,"suggested":<n>},
  "comment_accuracy":{"fired":<bool>,"skip_reason":<"no-signal"|"scope"|"no-delta"|null>},
  "claude_md_compliance":{"fired":<bool>,"skip_reason":<"no-rule-docs"|"not-rules"|"scope"|"no-delta"|null>},
  "builtin_review":{"fired":<bool>,"skip_reason":<"skill-error"|"unparsed"|"wrapper-failed"|"no-delta"|null>,"launched":<n>,
    "target":<"range"|"default"|"paths"|"none">,"pushed_skipped":<n>,
    "returned":{"important":<n>,"pre_existing":<n>,"nit":<n>},"excluded":<n>,"demoted":<n>}
}
```

| フィールド | 内容 |
|---|---|
| `pr` | PR 番号の文字列。self-review と PR 番号取得失敗時は `"local"` |
| `effort` | 実行時 `${CLAUDE_EFFORT}` の実値（`low`〜`max`。装飾を付けない / v2.39.0）。**記録のみ — 2026-12-10 決定 / #655 以降は体数と動的層の起動に効かない**（今の体数は Step の起動条件だけで決まる。#712 より前の版では、体数は固定上限と規模、動的層は surface と指摘の重さで決まった）。それより前の回（反証の `gate_schema` が 3 未満）では体数上限と動的ラウンドの起動を左右した条件変数なので、その回の集計はこれで層別する |
| `size_tier` | `triage-signals.sh` が判定した規模帯（`small` / `medium` / `large`。triage-guide.md `### 6.1` の core 基準）。所要時間には規模と体数の両方が効くため、帯を混ぜて比較しない（v2.40.0）。今の体数は帯に依らない |
| `reviewer_effort_profile` | **廃止**（v2.89.0 / GitHub issue #171）。v2.51.0〜v2.88.2 のサンプルにのみ載る （`uniform` / `differentiated`）。**旧サンプルの層別のために語彙を残す** — フィールドの不在が v2.89.0 以降の版マーカーになる。A/B は実測して**不採用**で決着した（high 群 中央値 201,532 tok / 9.7 分 vs medium 群 197,907 tok / 10.4 分 で差なし。effort が削るのは output/thinking ＝ コスト内訳の 17% の一部という事前見積もりと整合）。経緯は `design-notes/pending-optimizations.md ## 5` |
| `duration_min` ほか `duration_*` | 区間分割の意味・欠測時の扱い・「混ぜて比較しない」理由は `## 14` が正本。`TS_FILE` のパス導出は `## 13.1` |
| `head_verified` | `{ok, mismatch, unknown}`（review のみ。v2.43.0）。各 agent の `HEAD 検証:` 行の集計で、`unknown` は行が無かった agent 数。`mismatch + unknown > 0` のレビューは指摘の信頼度が落ちる（orchestration-guide.md `## 5`） |
| `review_mode` | **review の Step 3 の 3.1 で決めたモード**（review のみ / v2.168.0 / GitHub issue #387）。今は `default` / `emergency`（`--emergency`）のどちらか（`doc-review` / `dba` / `supply-chain` / `skip` は GitHub issue #712 より前の回だけに出る。旧版の回を読むために語彙には残し、新しい回が出したら `payload:review_mode.retired` を立てる）。plan（`plan-reviewers.sh plan`。今は仕様ソースを探すため）を呼ぶのは `default` の回だけなので、publish はこの値で plan ファイルの欠測（`measurement_gaps` の `plan`）を判定する（#712 より前は、default 以外のモードが仕様ソースを得るためだけに plan を呼ぶ回を、呼ぶはずの回に数えなかった / GitHub issue #389）。モードは LLM が決めるので SKILL が書く（triage-signals.sh は知らない）。**語彙外は `FATAL` で publish を止める**（綴りが割れると default の回が判定から外れる）。**フィールドごと落として通さない** — 欠けた回は plan の判定ができないので `measurement_gaps` に `payload:review_mode` を立てる（SKILL と publish は同じ版から読まれるので、欠けるのは書き忘れの回）。self-review に書いても捨てる |
| `plan_expected` | **plan を呼ぶはずの回か**（v2.168.0 / GitHub issue #387 / `publish-review-event.sh` が判定して注入。**SKILL からは渡さない** — 書いても捨てる）。`true` / `false` / 判定できない回は `null`。`true` は self-review の delta の空でない回（size ファイルの `scope_mode=full` か、`scope_mode=delta` で `delta_files` が 1 以上）と review の `review_mode` が `default` の回。`null` は size ファイルに `scope_mode=` が無い回・delta の回に `delta_files=` が無い回・review で `review_mode` が無い回。`true` で plan ファイルが無ければ `measurement_gaps` に `plan` が立つ。retro は `plan` の欠測率をこの値が `true` の回だけを分母に出す（呼ばない回・判定できない回・#387 より前の回を入れると率が薄まる）。**この鍵を持たない回は #387 より前** |
| `blocker_count` / `critical_count` / `major_count` / `minor_count` | severity 別件数（報告マトリクス通過後）。**4 つとも必須で、0 件でも省かない**（v2.111.0 / GitHub issue #215。`below_threshold_counts` と同じ文言）。歩留まり・報告 0 件率・真の空振り・`findings_class` 突合のすべての分子。**1 つでも欠けると publish は書き込まずに止まる**（v2.127.2 / GitHub issue #238。v2.111.0〜v2.127.1 は gap `payload:report_counts.missing` を立てて通していたが、検知だけでは欠測が止まらず現行版でも count キーそのものを持たない回が出続けた。止めて失う区間・トークン・dispatch の計測は、埋め直して再実行すれば同じ transcript から取れる — 打点ファイルは残る。`missing` の gap は旧版のイベントにだけ残る）。**トップレベルのフラットで書く** — `report_counts: {…}` / `counts: {…}` の入れ子は publish がトップレベルへ昇格して集計に載せる（v2.127.1 / GitHub issue #238。検知だけでは欠測が止まらず、同日 4 件中 2 件が入れ子で弾かれていた）が、`payload:report_counts.nested` が立ち規約違反として残る。昇格は 4 つ揃った入れ子だけで、部分欠測は救わない |
| `pre_adjust_counts` | `{blocker, critical, major, minor}` + `schema`（**スクリプトが注入**）。**スコアリング手順 1 完了時点**（統合・dedup 後、verdict 反映・加減算・降格・フィルタの**前**）の severity 分布。下の「調整前後の分離」を参照 |
| `below_threshold_counts` | `{blocker, critical, major, minor}` + `schema`（**スクリプトが注入**）。**`pre_adjust_counts` に足し込んだ `## below-threshold` ぶんだけ**を同じ severity バケツで再掲する（GitHub issue #146）。**列挙済みの指摘が反証・加減算・報告マトリクスで閾値を割っても、ここには入れない**（そちらは 🔁 付録に載り「本文を書いた」側に数える / #248）。`pre_adjust_counts` は合算のままなので、**`pre_adjust - below_threshold` が「reviewer が本文を書いて列挙した指摘」**になる。これが無いと検出 → 報告の歩留まりが (a) 本文を書いてから捨てた（出力トークンの純損失）と (b) 件数だけ返した（既に節約できている）に分解できない。**`pre_adjust_counts` 側の値を超えてはならない**（publish が fail-fast する）。**`demoted_types`** はそのうち **`{{SEVERITY_THRESHOLD}}` を跨ぐ降格で落ちたぶん**の型別内訳（`${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「降格される典型パターン」の 4 型 + 型を判別できなかった `unknown`。GitHub issue #150）。型名の対応は**base 由来 → `base_derived` / 読み違え → `misread` / 影響の過大見積もり → `overstated_impact` / カテゴリの取り違え → `miscategorized`**（`inflated_axes` と同じ語彙にしてあるので、上流降格と下流降格を同じ軸で並べて読める）。上流降格が実際に起きているかが観測できないと、上流較正が「型が的外れ」なのか「型を適用していない」のかを切り分けられない。**合計が `below_threshold_counts` の 4 バケツの合計を超えてはならない** |
| `appendix` | **🔁 付録の件数**（v2.88.0 / GitHub issue #168）。`{listed, recommended}` + `schema`（**スクリプトが注入**）。`listed` は付録に並べた行数、`recommended` はそのうち `※ 推奨:` を付けた行数。**0 件でもキーを省かない**。**付録に列挙しただけでは「報告 0 件の回」と「価値 0 の回」が payload 上で同じ形になる** — 実測（`2026-08-24T02:34:04Z` / PR 398 / 21 体 / 62 分 / sub cache_read 164.9M）は severity 4 バケツすべて 0 だが、付録に 18 件が並び、うち 4 件は「この diff 内で 1 行で閉じるので見送るのは惜しい」と人間に推され、1 件は反証エージェントが実際にコードを削ってテストを走らせ**テストの穴を実証**していた。集計側がこれを「報告 0 件」と読むと、体数キャップ・effort profile・閾値のどの打ち手も**費用対効果の分子が構造的に欠けたまま**過小評価に倒れる。**この値は LLM の自己申告**（レポート本文の判断そのもの）で、機械計測へ寄せる経路が無い — 検証できるのは構造の不変条件だけで、`recommended` が `listed` を超えると publish が fail-fast する。**`result_grid.skip` とは別の量**（あちらは triage で落とした観点の数）。マーカーの規約と判断軸（修正コストが小さいか）は `scoring-guide.md ## 報告閾値を割った指摘の記録` の「推奨マーカー」が正本 |
| `severity_threshold` | 実行時の `review_severity_threshold` 実効値（`BLOCKER`〜`MINOR`）。triage-signals.sh の `## threshold` の `severity_threshold=`（self-review は Step 1、review は Step 2）を書き写す（#657）。**どの severity が `## below-threshold` に回ったかを事後に判別するために必須**（v2.58.0〜）。これが無いと `pre_adjust_counts` の非可換性を補正できない。**publish が検証する**（v2.130.8 / #252）: 語彙外は fail-fast（黙って正規化しない — 正しい値は呼び出し側が知っている）/ トップレベルに無く `below_threshold_counts` / `pre_adjust_counts` の中に語彙内の値が 1 つに決まればトップレベルへ昇格して `payload:severity_threshold.nested` を立てる（実データの 5 件がこの形で、値はすべて `MAJOR`）/ どこにも無ければ `payload:severity_threshold` を立てて publish はする（他の分子は生きている）。retro は旧版で焼かれた入れ子も読み側で回収し、回収と欠落の件数を「計測の健全性」に出す |
| `severity_threshold_source` | **実効閾値の出どころ**（v2.145.0 / #277。`publish-review-event.sh` が注入。**SKILL からは渡さない** — 書いても捨てる）。`default`（userConfig 未設定で MINOR。v2.202.0 より前の review と v2.158.0 より前の self-review は MAJOR。規則は orchestration-guide.md `## 2`）/ `user_config`（userConfig の値がそのまま効いた）/ `unknown`（規則（`lib/severity_threshold.py` の `effective_threshold`）と実効値が食い違う）/ `doc_only`（v2.202.0 より前の review と v2.158.0 より前の self-review が、doc だけの diff で MAJOR を MINOR に下げた / #275。新しくは出ないが、過去の記録に残る / #882）。入力は user settings（`${CLAUDE_CONFIG_DIR:-~/.claude}/settings.json`）の `pluginConfigs["code-review@…"].options.review_severity_threshold` — publish はモデルの Bash から呼ばれ `CLAUDE_PLUGIN_OPTION_*` を受け取らないので直接読む。`severity_threshold` が無い回は載せない。**gap は立てない**（層別キーは `severity_threshold`。retro は、`default` の回を値によらず主層に置くのにも使う）。**フィールドの有無が版マーカー**（無い回は出どころ不明として扱う） |
| `missing_coverage` | 欠損観点の識別子配列。空なら `[]`。**語彙は下の「`missing_coverage` の記法」に従う** |
| `findings_class` | **報告した指摘を「何が捕まえるべきだったか」で分類した件数**（v2.68.0 / GitHub 由来ではなく運用課題から）+ `schema`（スクリプトが注入）。`lint`=静的検査（grep / AST / 構造走査）で機械的に検出できた / `test`=回帰テストがあれば捕まえられた（コードの挙動の誤り）/ `judgement`=設計判断・主張の妥当性など機械で判定できない。**合計は報告件数（blocker+critical+major+minor）と一致させる**。下の「`findings_class` の使い方」を参照 |
| `measurement_gaps` | **打点が欠けたマーカーの識別子配列**（v2.62.0 / `publish-review-event.sh` が注入。**SKILL からは渡さない**）。語彙は `start` / `t1` / `wave` / `t2` / `explorer-wave` / `diff-digest` / `tokens`（窓が空振りした。v2.130.6 より前は transcript を引けなかった回もここに入っていた。**v2.70.0 より前は review のみ**。**`main.n == 0` を「トークンが 0」と読まない** — review は必ずメインループのメッセージを出してから publish するので 0 は欠測。ゼロを実測値として載せると中央値と体数相関を壊す / 実測 r 1.00→0.18）/ `report-template`（**レポート出力の定型（self-review Step 6 / review Step 7）を publish の前に出していない回** / v2.130.11 / #250。最後の `review-timing.sh start` の呼び出しから、その後の最後の publish の呼び出しまでの assistant の本文に `**指摘件数**: BLOCKER` の行が無い。呼び出しはコマンドの位置にあるものだけを数え（heredoc の本文や grep の引数は数えない）、5 分より古い publish の呼び出しは今回のものと見なさない（subagent は親と同じ session id を持ち、親の main transcript の古い組を引くため）。判定は payload の `report_template` にも載る（`present` / `absent` / 判定できなければ `null`。retro は判定できた回を分母に skill 別の率を出す）。判定は publish 本体が transcript で行う（`scripts/lib/report_template.py`）— PreToolUse の時点では実行中のメッセージがまだ transcript に書き出されていないため hook では判定できない（実測: tool の開始から約 0.06 秒後に書き出される）。publish の後に出した定型は数えない（「レポート → t2 → publish」の契約）。判定できない回（起点が無い / publish の呼び出しが書き出されない / transcript を引けない）は立てない。**止めない** — WARN を出して定型を出し直させる）/ `session-unresolved`（**transcript を `CLAUDE_CODE_SESSION_ID` から引けなかった回** / v2.130.6 / #246。env が無い / id が英数字・`_`・`-` 以外を含む（id は glob に入るので、パス区切りや `..` を持つ値で別の場所を指させない）/ `~/.claude/projects/*/<id>.jsonl` が無い、のどれか。**「候補 dir の最新 `.jsonl`」の推定には倒さない** — 旧版の推定は並行セッションや publish 前の `cd` で外れ、publish 元 transcript と照合できた 105 件中 3 件で別セッションの値を gap も立てずに載せていた。`tokens` / `models` / `dispatch` は載せず（呼び出し側が書いた値も捨てる）、**この 3 つの gap は重ねて立てない**（原因が 1 つなので識別子も 1 つ））/ `tokens-sub`（**sub 側だけ空振りした回** / v2.101.0 / #199。`main.n > 0` を通っても、申告体数が 1 以上あるのに `sub_agents == 0` なら**窓が sub の transcript を覆っていない**。`main_*` は生かし `sub_*` だけ None に倒す。**main は `tokens` gap で守られていたのに sub 側は非対称**で、`main.n > 0` でありさえすれば `sub_output_k: 0.0` が素通りしていた。集計側は publish の None に加え `sub_agents == 0` でも弾く＝旧データの 0 にも効く）/ `dispatch`（**レビューの agent が 0 体（レビュー以外の体だけの回を含む）/ transcript・`meta.json` を引けず発行パターンを判定できなかった回**。「一括だった」にも「逐次だった」にも倒さないための欠測 / #149） / `axis-unknown` / `demoted-unknown`（**`inflated_axes` / `demoted_types` の `unknown` が 1 件以上ある回** / v2.87.0 / #167。**語彙内の値を寄せ忘れても合計の突合は通る**ので、寄せ漏れはこれが無いと静かに通る（実測: `intended` 2 件が `unknown` に落ち、review 側の唯一の型付きサンプルで `base_derived` を 8% と読むか 23% と読むかが変わった）。**fail-fast にしない** — `unknown` は「軸が返らなかった」正当な回にも立つので、止めるとその回の計測が丸ごと消える）/ `models`（**transcript から `message.model` を 1 つも引けなかった回** / v2.86.0 / #169。**「単一世代だった」に倒さない** — 倒すと交絡したサンプルが単一世代の分布に混ざる。`tokens` の 0 を載せないのと同じ理由）/ `payload:<field>`（**payload 側の欠落**。層のオブジェクトごと落ちた回 + `payload:missing_coverage`）/ `payload:<field>.fired`（発火記録の欠落）/ `payload:<field>.skip_reason`（**`fired=false` なのに理由が無い回** / v2.79.0。語彙外は publish が落とすので、ここに残るのは書き忘れだけ。**`recall_skeptic` で `surface=false` の回は publish が `no-surface` を導出して値を埋めるが、gap は立てたまま**（v2.119.2 / #222）— 値の有無で導出由来か真の欠測かを読み分ける） / `payload:review_mode.retired`（**退役した review のモードを出した回** / GitHub issue #712。`doc-review` / `dba` / `supply-chain` / `skip` は語彙内だが、今の review は出さない）/ `payload:<field>.skip_reason.retired`（**退役した skip 理由を出した回** / 2026-12-10 決定 / #655。`adversarial_verify` / `recall_skeptic` / `meta_reviewer` の `effort` と、`meta_reviewer` の `size-tier`。語彙内なので集計には載るが、起動条件が effort と規模帯に依らなくなった後の回では出ないはずの値で、出たなら SKILL 本文が旧手順のまま読まれている。publish は新しい回しか通さないので、ここで拾えば旧データを巻き込まない。**fail-fast にしない**（計測の 1 回分を丸ごと失うより gap と WARN で可視化する）。値は書き換えない） / `payload:pre_adjust_counts.vocab`（**`pre_adjust_counts` のキーが契約外の回** / v2.104.0 / #203。契約は `blocker` / `critical` / `major` / `minor` の 4 つで、実データに `{threshold, pre_major, pre_minor}` と埋めた回がある。**`below_threshold_counts` には 4 つ必須の fail-fast があるのに対になる pre 側には無かった**という非対称で、契約外のキーは `pre.get("major")` が `None` になるため**実数が 0 として計上される**（実測: `pre_major: 11` の回が `検出 0 → 報告 0` になり、`検出 → 報告の内訳` では `本文を書いた` が -10 に振れた）。**`schema` は無条件に注入されるので下流からは旧版と区別できない** — 「フィールドの有無が版マーカー」という層別の原則が契約外の payload に対して成立しない。**fail-fast にしない**（止めるとその回の計測が丸ごと消える / `agents-mismatch` と同じ判断）。集計側は歩留まり・検出内訳の母集団から外して件数を出す）/ `agents-mismatch`（**自己申告の `agents` 内訳合計と機械計測の `dispatch.agents` が食い違った回** / v2.80.0 / #154。突合前に動的層の `fired` ぶんを足してから比べる ＝ `agents` は meta / skeptic / Markdown 推敲を含まない契約のため。**差の大きさは載せない** — 両フィールドが payload に残るので下流で引き算できる。**fail-fast にしない** — 差の存在自体が観測対象で、止めると計測が丸ごと消える）/ `wave-split`（**wave 本数が期待を超えた回** / v2.84.0。一括発行違反の全層検出 — `verdict: serial` は単独 wave 3 連続を要求し `agents.explorer_waves` は explorer 層しか数えないので、**「reviewer 5 体のうち 1 体だけ先に出した」型を 2 経路とも取り逃していた**（実測: fleet span の 20% ＝ 9 分を失った回が `layered` 判定）。層の同定はしない — `meta.json` の `description` は LLM の自由文で書式が安定せず（実測 25 セッションで大半が分類不能）、分類器は**静かに何も検出しない**方向に倒れる。**`agents-mismatch` の回では立てない**（期待は `agents` の自己申告から作るので、申告が壊れた回に重ねると原因の違う 2 つの信号が混ざる）。**v2.91.0 から WARN を出す**（#172）— 偽陽性 2 型が両方同定できたので測定段階を抜けた。①meta 由来の追加反証バッチ（#166 で期待式に算入済み）②skeptic の fallback 起動（`design-notes/triage-dynamic-gates.md ## 8.5` / 真に単独 wave になる唯一の正規経路）。**②は無条件に +1 してはならない** — 実測で偽陽性 1 件を消す代わりに**本物の違反 3 件が消える**（6 件中 3/6 しか当たらない）。fallback は規約上「reviewer 完了後の単独 1 体」なので、**`recall_skeptic.fired` かつ「末尾から連続する単独 wave の並びがあり、その手前に単独 wave が無い」とき期待を +1** する（控除は常に 1 本だけ）。**「末尾が*唯一の*単独 wave」で切ってはならない**（v2.100.0 / #200）— skeptic の後ろに反証 wave が 1 本付いた `[2,5,1,1]` で控除が効かず、実サンプルで偽陽性を出していた（#172 が「残存限界②」として予告していた形）。**末尾 1 本だけを見て切ってもならない** — v2.91.0 の初版（`wave_sizes[-1] == 1` のみ）がこれで、`[1,1,6,1]`（explorer が先頭で 2 wave に割れた**本物の違反**）を隠して 5/6 に落ちていた（セルフレビューで検出）。判定は総本数の比較なので「先頭に単独 wave が残るから検出は続く」は**実装に対応しない理屈**で、控除は総数を 1 増やすだけ ＝ 超過 1 の回はそれで消える。**残存限界**: skeptic の既定経路は fallback ではなく reviewer wave への**相乗り**なので `fired` は追加 wave を含意しない。また末尾に固まった単独 wave が構造的な直列か層の分割かは位置からは決まらない（末尾で割れた reviewer wave を 1 本ぶん見逃す余地が残る）。位置ヒューリスティックでは分離できず、構造的な解は起動経路の自己申告。実測では判定可能な直近 5 レビュー中 4 件が本物の違反で、`agents.explorer_waves` は 4 件すべて `1`・`verdict` は 6 件すべて `layered` ＝ **既存 2 経路はどちらも 1 件も拾えていない**）/ `derived`（**打点漏れの補完そのものが異常終了した回** / v2.82.1。「補完対象が無かった」と区別するために立てる — 潰すと *機構が落ちた回* が retro の「補完条件を満たさなかった回」に紛れ、**効果測定の当のフィールドが失敗を成功と同じ形で記録する**）/ `late-publish`（**self-review のみ** / v2.66.0。t2 から 10 分以上あけて publish した回 = `duration_min` の契約が壊れているので `-1` に倒した。→ `## 14`）/ `fleet-span-mismatch`（**fleet 区間が agent の起動スパンを覆えていない回** / v2.107.0 / #207。`dispatch.span_sec` は transcript 由来の実測（**agent の起動時刻の幅**であって終了までではない）なので、区間がそれを覆えていない回は t1 か t2 の打点が区間の外にある。**該当回の `duration_fleet_min` を `-1` に倒す** — 汚染は欠測ではなく「もっともらしい小さい値」として入るため（`## 13.1`）、0 のままだと「体数のわりに速い回」として中央値と相関を歪める。**判定は窓が `since-t0` の回だけ**（`session` は起点に下限が無く、`since-t0-late` は締めのあとに起動した agent が窓へ入るので、スパンが区間を超えるのが正常）。**丸め 1 分ぶんの余裕を見る**（区間の分は秒を 60 で割って切り捨てるので、真に等しい回でも最大 59 秒はみ出す）。**分母は突合できた回に絞る** — 材料（`span_sec` と `since-t0` 窓）が揃う回は実測でごく一部で、`n_gapfield` に載せると比率が構造的に閾値へ届かない。倒したあとの回も分母に残す（分子だけが消えて欠測率が恒久的にゼロになるため））/ `payload:agents.vocab`（**`agents` のキーが契約外の回** / v2.107.0 / #208。`pre_adjust_counts.vocab` と対称で、綴り違いは黙って 0 として集計される。契約は下の `agents` の節の 7 キー。**体数 5 キーを許容 allow-list に流用しないこと** — `explorer_waves` は publish 自身が注入するので、5 キーで判定すると将来のすべての publish が偽陽性になる（実測: 判定対象の全件が該当。7 キー契約なら 13%）。**fail-fast にしない**）/ `payload:agents.empty`（**体数のキーが 1 つも無い回** / v2.107.0 / #208。集計側の `total_agents` が `None` を返してその回を黙って母集団から落とすので、**落ちた事実を残す**ために立てる）/ `payload:<field>.misplaced`（**`inflated_axes` / `demoted_types` を payload のトップレベルに書いた回** / v2.107.0 / #208。ネストを 1 段間違えた回で、上の不在判定は親の中しか見ないため**同じ回が「記録漏れ」として集計され是正先が読めなくなる**（実測 5 件が同じ誤りをしていた）。**値は救わない**（正しい位置へ移さない） — publish が書き換えると埋める側は誤りに気づかず同じ誤置を続ける。`missing_coverage` の「黙って正規化はしない」に揃える。**不在 gap とは排他**にする）/ `payload:appendix.exceeds-body` / `payload:report_counts.exceeds-body`（**付録の行数・報告件数が本文を書いた指摘の数を超えた回** / v2.130.9 / #248。式と契約 (a) は「二段目の切り分け」の節。**fail-fast にも WARN にもしない**（汎用の「計測マーカーの欠測」WARN にも載せない — 欠測ではなく契約違反で、既存データで 89 回中 43 回が該当し鳴りっぱなしになる）。判定に要る値（`pre_adjust_counts` / `below_threshold_counts` / 報告件数 / `appendix`）が 1 つでも欠けた回は立てない。retro は欠測内訳と ⚠️ の判定から外す）/ `payload:severity_threshold` / `payload:severity_threshold.nested`（**層別キー `severity_threshold` の欠落と入れ子** / v2.130.8 / #252。欠落は歩留まり・検出内訳で `threshold=?` 層に入り主層から外れる。入れ子は publish がトップレベルへ昇格するので値は層別に使われるが、トップレベル 1 キーの規約が破られた事実を残す。両者は排他）/ `payload:report_counts.nested`（**報告件数 4 フィールドを `report_counts` / `counts` の入れ子で書いた回** / v2.127.1 / #238。publish がトップレベルへ昇格するので**値は集計に載る**が、フラット規約が破られた事実をこの識別子で残す。`.misplaced` が値を救わないのと方向が逆なのは、こちらは 4 分子すべてが丸ごと失われるうえ別識別子で違反を観測できるから（`lib/report_counts.py` 冒頭）。`report_counts.missing` とは排他。**retro は旧版で焼かれた入れ子も読み側で回収する**（gap は持たないので「計測の健全性」に件数だけ出す））/ `agents-abandoned` / `agents-nested`（**`agents` の分解で説明が付いた回** / v2.96.0 / #154。捨てられた試行と孫 agent で、**打点漏れでも申告の誤りでもない**。集計側は欠測内訳と ⚠️ 判定から外し、生の marker 件数だけを機械可読出力に残す / #211。`wave-split` と同じ扱い）/ `builtin-not-invoked`（**self-review と review で組み込みの `/code-review` を起動していない回** / GitHub issue #691・#712。`builtin_run.invoked` が偽で、size ファイルの `delta_files=0` でもなく、`builtin_review.skip_reason` が `no-delta` でもない。`skip_reason` が `skill-error` / `wrapper-failed` / `unparsed`（self-review の Step 4 の 4.3・review の Step 5 の 5.3 で失敗を申告した回）は、包む agent が transcript にいるときだけ除く（Skill の呼び出し自体が失敗すると fork は作られない。包む agent を起動せずに失敗と書いた回は手順外に数える）。中核は包む agent が組み込みを呼ぶ手順なので（self-review は Step 3、review は Step 4）、飛ばした回は手順外として数える。WARN を出し、レポート末尾に 1 行追記させる）/ `builtin-relay-mismatch`（**組み込みの戻り値の件数が受け渡しで変わった回** / #691。transcript の Skill の戻り値から数えた severity ごとの件数と `builtin_review.returned` が食い違う。どちらかが読めない回と、`builtin_review.fired` が偽の回（失敗を申告した回。payload の件数は ok の戻りの写しではない）は比べない（比べたかは `builtin_run.relay_compared` に残る）。WARN を出し、レポート末尾に 1 行追記させる）/ `comment-accuracy-mismatch`（**`comment_accuracy.fired` と transcript の起動体数が食い違った回** / #701。下の `comment_accuracy_run` の行）/ `claude-md-compliance-mismatch`（同じ突き合わせの `claude_md_compliance` 側 / #774。下の `claude_md_compliance_run` の行）/ `payload:builtin_review` / `payload:builtin_review.fired` / `payload:builtin_review.skip_reason`（**`builtin_review` の欠落** / #691。他の層の `payload:<field>` / `.fired` / `.skip_reason` と同じ扱いで、self-review と review の publish でだけ立つ）。**組み込みの層の 3 つの gap の分母**: `review-retro.sh` は `builtin-not-invoked` の率を `builtin_run` を持つ self-review と review の回で、`payload:builtin_review` の率を #691 以降の self-review と #712 以降の review の回（`builtin_review` か `builtin_run` を持つか、その gap が立った回）で、`builtin-relay-mismatch` の率を `builtin_run.relay_compared` が真の回（このキーを持たない旧版の回は `builtin_review.fired` が真で `returned` を読める回）で割る（#691 より前の回で率を薄めない）。`builtin-not-invoked` と `builtin-relay-mismatch` は欠測ではなく手順外なので、`agents-abandoned` と同じく欠測内訳と上位 2 件の枠から外し、「組み込みの層の手順外」の別枠のシグナルで出す（生の件数は `--json` の `builtin_deviation`）。件数が 1 以上あれば、シグナルの閾値に届かない回も「計測の健全性」に件数と分母の行を出す / `machine-id` / `plugin-version`（**計測の出所を取れなかった回** / v2.120.0。マシンの label を決められない（label ファイルが無く、`hostname -s` が値を返さないか salt を保存できない）/ publish スクリプト自身の `plugin.json` を読めない。値は `null` に倒す — 推測で埋めると誤った層に入る。**fail-fast にしない**）。**`tokens` / `payload:*` / `*.fired` は v2.65.0 で追加**。**識別子ごとに是正先が違う**（打点 / payload テンプレート / transcript 引き当て / 突合キー算出）ので、集計側は種類を混ぜて 1 つの是正先を提示しないこと。**`tokens` / `dispatch` は transcript を引けた回でしか判定できないので、分母をそこに絞る**（v2.70.0 より前の `tokens` は review 限定だったので、版で層別する）。**打点規約が守られたか**を「打ち忘れ」と「該当なし」に分けるためのフィールドで、**打点漏れ率そのものを計測対象にする**（issue #123 B）。**v2.82.1 以降、打点由来の識別子は `duration_*` の `-1` と一対一対応しない** — 補完（`derived_markers`）が成立した回は gap が立ったまま区間に実数が入る。区間が使えるかは `duration_*` 側を見ること。`explorer-wave` は `agents.explorer >= 1` かつ打点 0 のときだけ入る（explorer 未起動は該当なしなので gap ではない）。`diff-digest` は突合キーを算出できなかった回に入る（＝ `## 19` の重複検出が事後に効かない。**「重複が無かった」と区別するために立てる**）。`plan` は **plan を呼ぶはずの回に plan ファイル（`review_path plan`）が無かった回**に入る（v2.168.0 / GitHub issue #387）。plan ファイルは triage-signals.sh が毎回の冒頭で消すので、publish の時点で無ければその回は plan を呼んでいないか、plan がファイルを残さずに失敗した（exit 1・2）。呼ぶはずの回は self-review では delta の空でない回（size ファイルの `scope_mode=full` か、`scope_mode=delta` で `delta_files` が 1 以上）、review では `review_mode` が `default` の回（判定の結果は `plan_expected`）。**判定できない回は立てない**（size ファイルに `scope_mode=` が無い / delta の回に `delta_files=` が無い / review で `review_mode` が無い。最後の回は代わりに `payload:review_mode` が立つ）。**publish は止めない** |
| `derived_markers` | **打点漏れを agent の実測時刻で埋めたマーカーの識別子配列**（v2.82.0 / `publish-review-event.sh` が注入。**SKILL からは渡さない**）。語彙は `measurement_gaps` と共通で `t1` / `wave` / `explorer-wave` の 3 つだけ（`t0` / `t2` はメイン文脈のイベントなので補完しない → `## 14`）。**`measurement_gaps` と排他ではない** — 補完できた回は両方に載る。打点漏れ率（`measurement_gaps` 側）と区間の欠測率（`duration_*` が `-1`）は別の量で、この 2 フィールドを分けているのはそれを分離して読むため。**常に載る**（空配列を含む）ので、フィールドの存在自体が補完機構の版マーカーになる |
| `machine_id` | **publish したマシンの label**（v2.120.0 / `publish-review-event.sh` が注入。**SKILL からは渡さない** — 渡しても上書きされる）。**生の hostname は入れない**（v2.132.0。retro の「集計」行と「マシン / 版」行を issue に貼る規約があり、そこからマシンの hostname が公開の場に出ていた）。label は `~/.config/claude-review/machine-label`（リポジトリの外）に置いた `m1` / `m2` のような値で、未設定なら `m-` + HMAC-SHA256(salt, `hostname -s`) の先頭 8 hex（salt は初回に `~/.config/claude-review/salt` へ乱数で作る。`sha256(hostname)` のような決定的な値にしないのは、公開済みの生の値から計算して突合できるため）。決め方の正本は `scripts/lib/machine_label.py`。計測ストア（private リポジトリ `yuuki1036/review-metrics`）のファイル名 `events/<label>.jsonl` と同じ値なので突合できる。決められなければ `null` + gap `machine-id`。**v2.132.0 より前のイベントには生の `hostname -s` が入っている** — retro は表示の時点で、自分の生の値を自分の label に、label の形でない他の生の値を `m-` + HMAC に置き換える（ストアは append-only で書き換えない）。**結果の読みがマシン間で食い違ったとき、どのマシンの回かを payload だけで言うため**（実測: 同じ issue への再集計が判定成立 51 件 / 42 件に割れ、出所をコメントから復元できなかった / #220） |
| `plugin_version` | **publish を実行した code-review の版**（v2.120.0 / 同上。`CLAUDE_PLUGIN_ROOT` ではなくスクリプト自身の位置の `plugin.json` から読む）。SKILL 本文と publish は同じ版ディレクトリから読まれるので、**その回がどの版の規約で走ったか**を表す。**配布ラグの交絡を外すための値** — 無いと「打ち手を入れた日以降」を日付で切るしかなく、`claude plugin update` 前のマシンで旧版のまま走った回が混ざる（#220 の留保）。取れなければ `null` + gap `plugin-version`。**これより前のイベントには無い**（日付やログのファイル名から推測して埋めない。retro は `未記録` に置く） |
| `diff_digest` | **diff 全文の cksum**（v2.62.0 / `publish-review-event.sh` が算出。**SKILL からは渡さない**）。重複レビューの**強い突合キー**で、**同一 skill の再実行でのみ一致する** — review は `gh pr diff`、self-review は `git diff BASE..HEAD` + `--cached` + unstaged の **3 本連結**で diff を作るので、同じ変更でもバイト列が違う（実測: 同一 head の PR で `1462260100-1256` vs `2713407599-105966`）。HEAD SHA ではなく diff にしたのは self-review が未コミット変更を含むため |
| `diff_files` | **変更ファイルパス集合の cksum**（v2.62.0 / 同上）。**skill を跨いでも一致する弱いキー**で、連結・index 行・ハンクの分かれ方に影響されない代わりに**別内容の変更でも一致しうる**（＝重複の疑いどまり）。強弱 2 本を持つ理由は上の非対称。算出の正本は `scripts/lib/review-paths.sh` の `review_diff_keys` |
| `tokens` | **トークン消費**（**review / self-review 共通** / v2.65.0・**self-review は v2.70.0 で追加**（GitHub issue #143）/ `publish-review-event.sh` が `measure-tokens.sh --json` を呼んで注入。**SKILL からは渡さない**）。`{schema, window, session, first_ts, main_output_k, main_cache_write_k, main_cache_read_k, sub_output_k, sub_cache_write_k, sub_cache_read_k, sub_agents, sub_turns, sub_turns_max, sub_turns_median, sub_cache_read_per_turn_k_median}`（**`cache_read` 系は v2.76.0 / #156** — 重み付けコスト最大の項が schema 1 では載っていなかった。**`sub_turns` 系は v2.135.0 / #265** — subagent が窓内にいる回だけ載る）。下の「トークンを payload に載せる」を参照 |
| `dispatch` | **agent の発行パターン**（v2.70.0 / GitHub issue #142・判定単位の是正が #149 / `publish-review-event.sh` が `measure-tokens.sh --json` から注入。**SKILL からは渡さない**）。`{schema, agents, agents_completed, agents_abandoned, agents_nested, agents_builtin, agents_outside, waves, waves_effective, wave_sizes, max_solo_run, max_inter_wave_sec, inter_wave_agent_sec, inter_wave_idle_sec, span_sec, verdict}` で、`verdict` は `batched`（全体が 1 メッセージ）/ `layered`（層ごとの wave。**設計上正当**）/ `serial`（単独 wave が 3 連続以上 ＝ 規約違反）/ `single`（1 体で判定不能）/ `unknown`（引き当て不能。`unresolved` に体数が入り `measurement_gaps` に `dispatch` が立つ）。**`duration_fleet_min` だけでは「9 体を逐次で回した 89 分」と「1 体が 89 分かかった」を区別できない**。**判定単位は wave**（同一メッセージから出た agent の束）であってレビュー全体ではない — explorer → reviewer → 反証 は設計上逐次なので、層をまたぐ間隔を違反に数えると 2 層以上のレビューは規約を守っていても `batched` に到達できない（**`schema` 1（v2.70.1 未満）はこの誤った単位で判定しているので、集計側は `schema >= 2` に絞る**）。wave は推定ではなく `subagents/agent-*.meta.json` の `toolUseId` を transcript の `tool_use` ブロックへ引き当てて確定する（**行の `uuid` ではなく `message.id` で束ねる** — transcript は 1 メッセージを tool_use ブロックごとに別行へ分解して書くため）。LLM の自己申告に依存しない点は `agents.explorer_waves`（打点の行数）との違い。**`inter_wave_agent_sec` / `inter_wave_idle_sec` は `max_inter_wave_sec` が報告している当のギャップの内訳**（v2.77.0 / #153。`schema >= 3`）で、前者が「wave N の agent が回っていた時間」・後者が「その後オーケストレーターが次の wave を出すまで」。**和は `max_inter_wave_sec` に一致する**（idle は引き算で出す — 独立に丸めると 1 秒ずれて「3 つ目のバケツがある」と誤読される）。**終了時刻は transcript の timestamp 付き行が 2 行以上あるときだけ採る** — 1 行しか無い回は `sub_last == sub_first` になり「起動と同時に終わった」と区別がつかず、agent 実行 0 秒 → idle が総取り ＝「オーケストレーターが遅い」という誤った打ち手を選ばせる。**最大ギャップ直前の wave に属する体**で 1 つでも終了時刻が取れなければ両方 -1（欠測）。他 wave の欠測は内訳を潰さない（wave 構成は起動時刻だけで決まるため）。この非対称のぶん `-1` 率を transcript 全体の健全性の代理指標には使えない。**`waves_expected` は publish が注入する期待 wave 本数**（v2.84.0・meta 項は v2.87.1・skeptic 項は v2.91.0・末尾の連なりへの緩和は v2.100.0）で `(explorer が 1 体以上 ? 1 : 0) + 1 + (verify が 1 体以上 ? 1 : 0) + (round2 が 1 体以上 ? 2 : 0) + (meta_reviewer.fired かつ findings_added が 1 以上 ? 1 : 0) + (recall_skeptic.fired かつ wave_sizes の末尾から連続する 1 の並びがあり その手前に 1 が無い ? 1 : 0) + (builtin_review.launched が 2 以上 ? 1 : 0)`（最後の項は組み込みを包む agent の起動し直し / GitHub issue #691。前の体が返ってからしか出せない）。**式の正本は `scripts/lib/wave_expect.py`**（v2.100.0 / #200。以前は publish と backfill に複製があった）— 項を足すときはモジュールと本行の 2 箇所を直す（スクリプト側の複製は無くなったが、本行への伝播は機械では縛れない）。**集計側（`review-retro.sh`）は payload の値をそのまま使わず現行式で再計算して判定する** — `waves_expected` は publish 時点の式で焼き付くうえ**式の版マーカーが無い**ので、旧式の値を数え続けると式を直すたび過去の偽陽性が固定化する（実測: `[6,10,4,1]` の回が #166 で解決済みなのに違反として残っていた / #200）。**`agents-mismatch` の回は期待本数を作れないので判定を抑止するが、全層起動の上限（`lib/wave_expect.py` の `MAX_EXPECTED_WAVES` = 8。#691 で 7 から上げた）を超えた回だけは申告に依らず違反と確定する**（v2.120.1 / #220。実測で `[1×14]` の最悪の逐次発行が抑止の側に隠れていた。`verdict: serial` で数えないのは、単独 wave の連続だけで決まり期待本数を見ないため）。**meta 項は実運用で初めて `wave-split` が立った回が偽陽性だったため足した**（v2.87.1 / #166）— meta 由来の `[meta]` タグ付き指摘を反証にかける追加バッチは **meta の出力が存在しない時点では発行できない**構造的な直列で、`meta_reviewer` は `agents` に計上しない契約のため既存のどの項にも現れていなかった。条件を `findings_added` が 1 以上にしてあるのは見込みの上側（保守側）に倒すため — 実際の追加バッチは足した指摘のうち反証ゲート該当分があるときだけ起動する。**判定そのものは緩めていない**（既知の違反 = reviewer が単独 wave に割れる型は meta と無関係）。**`agents_completed` / `agents_abandoned` / `agents_nested` / `waves_effective` は `schema` 4 以上**（GitHub issue #154）。`agents` は窓内 transcript の総数で**捨てられた試行と孫 agent を含む**ので、自己申告との突合には `agents_completed` を使う。**`agents` を減らさない**理由は sub 側トークン集計と同じファイル集合だから（コストの分母）。`tool_result` を 1 件も引けなかった回は 4 フィールドとも載せない — 「全部捨てられた」と「結果の所在を引けなかった」を区別しないと突合が常時ずれる。分母の使い分けは同ファイルの「分母の使い分け」節。**常に載る**ので、フィールドの存在自体が版マーカーになる（`derived_markers` と同じ流儀 — `dispatch.schema` は `measure-tokens.sh` が持つ版なので、publish 側の追加で上げると出所が 2 つに割れる）|
| `agent_prompts` | **テンプレートを Read させずに起動した agent の数**（v2.176.0 / GitHub issue #637 / `publish-review-event.sh` が `measure-tokens.sh --json` から注入。**SKILL からは渡さない** — 書いても捨てる）。`{schema, total, handwritten}`。`total` は main が窓内に発行したレビューの agent のうち指示（`prompt`）を数えられた体数。レビューの agent とみなすのは、指示にテンプレート（`/references/prompts/`）か共通ブロック（`/review-agentctx-`）のパス（テンプレートは `/`・`~/`・`$` で始まるものだけ）を渡した体と、`subagent_type` が `general-purpose`・`claude`・`fork` のどれかか、省略された体（判定は `measure-tokens.sh` の `_is_review_agent` / GitHub issue #648）。web-fetch や Explore のような種類の体は、どちらのパスも無ければ数えない。レビューの途中に別の用事で起動した general-purpose は見分けられないので数える（外すと、どちらのパスも渡さずに書き下ろしたレビューの指示まで消える）。調べる対象としてテンプレートを絶対パスで挙げた体も数え、途中に空白のあるパスと `{ROOT}/` で始まるパスは読み取れない。`schema` は `2`。`1` の回はレビュー以外の agent も両方の数に入れていたので、混ぜて率を出さない。`handwritten` はそのうちテンプレートを読ませずに指示を書き下ろした体数。指示に `/references/prompts/` を含まない体と、reviewer・specialist で共通指示（`reviewer-common.md`）と観点のテンプレート（`focus/` か `specialist/`）の片方しか渡していない体を数える（判定は `measure-tokens.sh` の `_handwritten`）。数えられた体が 0 の回は載せない（旧版の measure-tokens.sh も同じ）。`handwritten` が 1 以上なら publish が WARN を出し、レポート末尾に `⚠️ 計測:` の 1 行を足させる。版マーカーではないので `SCHEMA_MARKERS` には入れない（`schema` は構築ブロックのリテラル） |
| `models` | **モデル世代**（v2.86.0 / GitHub issue #169 / `publish-review-event.sh` が `measure-tokens.sh --json` から注入。**SKILL からは渡さない**）。`{schema, main, main_distinct, sub_distinct}`。transcript の `message.model` から機械計測するので**自己申告は無い**。**`effort` / `size_tier` / `reviewer_effort_profile` の層別は世代が混ざると成立しない** — 実測で 2026-08-24 の 1 日に 3 サンプル中 2 件が Opus 4.8 で、`sub_cache_read_k / sub_agents` の 7,853k と 3,7xx k の差が tier と世代で完全に交絡していた（#156）。**世代は事故ではなくユーザーが実行時に選ぶもの**（エイリアスは親世代を継ぐ）なので、**層別キーとして扱う**。**`main` は単一世代の回にだけ入る** — 実行中に切り替えた回（実測: opus-5 → opus-4-8 → opus-5）と引き当て失敗はどちらも `null` で、集計側は mixed の別バケツへ落とす。**片方を代表値に選ばない**（選ぶと交絡サンプルが単一世代の分布に混ざり、「深さのコストが下がった」と「世代が違うから軽い」が永久に分離できなくなる）。**`sub_distinct` の複数値は混在の証拠ではない** — 同一レビューで opus と sonnet が並ぶのはロール別ルーティングの設計どおりで、このフィールドは「エイリアスが親世代を継ぐ」前提が崩れた回（`CLAUDE_CODE_SUBAGENT_MODEL` に別世代を指定して `_FORCE` と併せて立てた等。`_FORCE` の無い env は model を明示した起動に効かず、`_FORCE` だけなら sub はメインのモデルに揃う）を事後に検出するための証拠。`<synthetic>` のようなプレースホルダは実モデルではないので数えない（実測: 160 transcript で 11 件。素通しすると単一世代の回まで `main_distinct` が 2 件になり mixed に落ちる）|
| `review_scope` | **範囲**（v2.162.0 / GitHub issue #313 / `publish-review-event.sh` が triage-signals.sh の size ファイルから注入。**SKILL からは渡さない** — 書いても捨てる）。`{schema: 1, mode: "delta" \| "full", delta_lines, delta_size_tier}`。`mode` は size ファイルの `scope_mode=` の行の中身で決まり、ファイルの有無では決めない（有無で決めると前の回の残骸で mode が化ける）。`delta` は self-review の `--since` で delta に絞れた回で、`delta_lines`（delta の追加と削除の和）と `delta_size_tier`（delta の core のファイル数と行数から決めた帯で、境界は triage-guide.md `### 6.2` と同じ。旧版ではこの帯で体数を決めた）はこのときだけ載る。`--since` を渡したが縮退した回は `full`（引数の申告ではなく Step 1 が実際にしたこと）。**payload の `size_tier` は diff 全体の帯のまま**（retro は delta の回を `size_tier` で層別する表から外す）。行が無い回は載せず、gap も立てない。**この鍵を持たない回は `full` として読む**。retro は再レビューでない delta の回を `（delta）` の層で主層から外し（再レビューの delta の回は `（再レビュー）` に入る）、反証などの価値率の分母からも外す。費用はトークンの節の「再レビューの費用」の表（初回 / 再レビュー・全体 / 再レビュー・delta / delta）で同じ effort × size_tier の行を並べて読む |
| `reviewed_tree` | **レビューした内容の tree の ID**（v2.172.0 / GitHub issue #429 / `publish-review-event.sh` が triage-signals.sh の size ファイルの `reviewed_tree=` から注入。**SKILL からは渡さない** — 書いても捨てる）。self-review の回だけ載り、40 か 64 桁の小文字の 16 進でなければ落とす。diff と同じ範囲で作る: 通常は追跡しているファイルの作業ツリーの内容（未追跡は入らない）、`--staged` は index。作業中の帯（`hooks/review-state.tsx`）が、レビューの後に作業ツリーが変わったかをこの tree で見る。tree は到達できないオブジェクトなので、`git gc` の猶予（既定 2 週間）を過ぎると消える。行が無い回（旧版・tree を作れなかった回）は載せず、gap も立てない |
| `review_kinds` | **review の種類の集まり**（v2.183.0 / GitHub issue #676 / `publish-review-event.sh` が triage-signals.sh の size ファイルの `review_kinds=` から注入。**SKILL からは渡さない** — 書いても捨てる）。`implementation`（実装）/ `instruction`（LLM 向けの指示文）/ `document`（文書）の配列で、重複なし・この順に固定。diff のファイルごとの割り当ての集まり（規則は triage-guide.md `## 2.6`、定義は scoring-guide.md の「review の種類と種類ごとの severity の目安」）。ファイルがすべて生成物・vendor かバイナリの回は `[]`（バイナリは triage の分類と同じく数えない）。review と self-review の両方に載る。`--since` の delta の回も diff 全体の集まり（`size_tier` と同じ）。size ファイルの値が語彙の外なら `FATAL` で publish を止める。行が無い回（旧版・triage を経ていない回・numstat を取れなかった回）は載せず、gap も立てない。今は記録だけで、agent の構成と severity の付け方には使わない |
| `finding_ledger` | **指摘ごとの記録**（v2.185.0 / GitHub issue #677 / `publish-review-event.sh` が入力ファイル（triage-signals.sh の `## meta` の `ledger_file=`）を `lib/finding_ledger.py` で検査して注入。**SKILL からは payload に渡さない** — 書いても捨てる。書き方は下の「`finding_ledger` の入力ファイル」）。本文・🔁 付録・取り下げた指摘を 1 件 1 要素で並べた配列で、各要素は 15 キーだけを持つ（パス・本文・根拠の行は載せない）: `report`（`body` / `appendix` / `withdrawn`）・`kind`（`implementation` / `instruction` / `document` / `unknown`。triage が割り当てたファイルの種類を継ぐ。表に無いファイルと、ファイルを持たない指摘は `unknown`）・`element`（`code` / `test` / `config` / `migration` / `dependency` / `none`。`implementation` 以外は `none`）・`focus`・`surface`（`high-risk` / `normal` / `unknown`。`recall_skeptic.surface` から）・`severity_declared` / `severity`・`confidence_declared` / `confidence`（申告と、調整・精査の後の値）・`verification`（`confirmed` / `reproduced` / `refuted` / `severity-inflated` / `uncertain` / `unverified`）・`agreement`（同じ指摘を出した reviewer の数）・`evidence_declared` / `evidence`（`traced` / `spec-text` / `measured` / `external` / `preference` / `undeclared`）・`trigger_declared` / `trigger`（`unconditional` / `path-shown` / `speculative` / `undeclared`）。`evidence` と `trigger` は申告に機械の確かめを当てた値で、`traced` に実在する行が無い・`spec-text` の引用が根拠のファイル（diff で消した行を含む）に無い（空白を畳んで 8 文字未満も含む）ときは `unsupported`、`path-shown` に実在する行が 2 つ未満のときは `speculative` に下げる（実在の基準は publish の時点の作業ツリーと diff の旧側の行）。入力ファイルが無い回は載せず `payload:finding_ledger` の gap を立てる。入力が JSON でない・語彙の外・本文の件数が `<sev>_count` と合わない回は `FATAL` で publish を止める。今は記録だけで、報告と severity の付け方には使わない |
| `rerun` | **self-review の回し直し**（v2.179.0 / GitHub issue #643 / `publish-review-event.sh` が `prior-fixes.sh rerun-state` から注入。**SKILL からは渡さない** — 書いても捨てる）。self-review の回だけ載り、`--embed` の回（transcript の申告。`lib/invocation.py` の `embed`）には載せない — Step 7 を通らないので回数を数える相手が無い。その回は `prev_fix` の印も付けず、次の embed でない回へ残す。`{schema: 1, reruns, max_reruns, at_cap, prev_fix: {next, reruns, max_reruns, changed_files, changed_lines, rereviewed}}`。**publish はその回の Step 7 より前に走るので、値が指す回が 2 つある**: `reruns` / `max_reruns` / `at_cap` は**この回**で、`reruns` はこの回が何回目の回し直しか（`--since` を渡した before-fix と同じ式で、記録の `since=` は見ない。この回の `--since` が前の Step 7 の記録の tree と一致すれば記録の回数に 1 を足し、ほかは 0）。`max_reruns` は上限（`prior-fixes.sh` の `MAX_RERUNS`。2026-12-10 決定 / #655 以降は effort を問わず 1。それより前の版は payload の `effort` で決まった / `prior-fixes-guide.md` の 5 節）。`at_cap` は `reruns` が `max_reruns` 以上の回（この回の Step 7 で直した行は、もう回し直しで確かめない）。`prev_fix` は**同じ作業ツリーの前の Step 7** の結果で、after-fix が `next=` を書いた後の最初の publish に 1 回だけ載る（載せた印は publish が成功した回だけ付ける）。`next` は after-fix の判定（`none` / `rerun` / `stop`）、`changed_files` / `changed_lines` はその Step 7 が直した（レビューを通していない）ファイルと行。`rereviewed` はその後に見直しが始まったか（Step 1 の review-started の記録。push-check の「見直し済み」と同じ判定。`prev_fix` を載せる回の Step 1 が publish より先にこの記録を書く。そのため、偽になるのは、載せた回が `--staged` の回・別の tree を `--since` に渡した回・修正がその回の差分に入っていなかった回のどれかに当たるとき / GitHub issue #868）。前の版の記録で値が無いキーは省く。**系列の最後の Step 7 は、同じ作業ツリーで次の self-review が無いと載らない**（イベントを増やさないための割り切り / 2026-12-10 決定）。値が揃わない回は載せず、gap も立てない。**効果の読み方**: retro の「self-review の回し直し」の節で、上限に達した回の割合と、直した行が次の回の見直しに数えられなかった回（`changed_lines` が 1 以上で `rereviewed` が偽）の割合を、この鍵を持つ版以降で追う。後者は見直さずに push した系列を数えない（その系列は `prev_fix` ごと載らない / 2026-12-10 決定）。#446 より前の版は回数を記録していないので前後比較はしない |
| `invocation` | **呼び出し経路**（v2.135.0 / GitHub issue #265 / `publish-review-event.sh` が `lib/invocation.py` で transcript から判定して注入。**SKILL からは渡さない**。呼び出し側が書いた値は捨てる）。`{via, parent, rereview}`。`via` は最後の `review-timing.sh start` から遡って決める: `slash`（人間の発話まで遡る間に `/code-review:*` の command 起動がある）/ `skill-tool`（その間に assistant の `Skill` 呼び出し `code-review:*` がある）/ `inline`（どちらも無い。SKILL を経由せずに start から手順を走らせた / #219 の型）/ `unknown`（start が見つからない・transcript を引けない。`session-unresolved` の回は必ずこれ）。**slash を Skill より先に見る** — slash の command 本文が「スキルを使って」と指示するので、モデルが直後に同じ skill を `Skill` で呼び直す（実測）。遡るのは人間の発話（slash 以外）か前の start まで。`parent` は start より前に最後に起動した code-review 以外の skill 名（`Skill` 呼び出しと、`:` を持つ slash）。**値はこのマーケットプレイスの skill 名だけ**で、それ以外は `other`（計測ストアの語彙に無い自由な名前を送らない）。無ければ `null`。**遡りはレビューを頼む人間の発話で止める**（code-review の slash か、`review` / `レビュー` を含む発話。止めたら `null` / GitHub issue #301）。境界が無かった頃は、利用者の「self-review 回して」を数時間前の feature-dev / writing-polish の配下に数えていた。feature-dev の phase 境界の「OK」「進めて」は越える（どの発話でも止めると Phase 6 の初回が parent を失う）。retro で定型レポートの率（#250）を経路で割るための層別キー。**`rereview`** は、`via` を決めるのと同じ範囲にある code-review の起動（slash の `<command-args>` と `Skill` の `args`）のどれかが `--rereview` を持つか（v2.153.0 / GitHub issue #296）。修正を確かめる再レビュー（feature-dev の G-V ループが渡す）は 0 件が望ましい回なので、retro は真の空振り・報告 0 件率・歩留まりの主層から外し、反証・skeptic の `scope` スキップも `scope-rereview` として初回と分けて数える。**推定ではなく申告を読む** — 「同じセッションの 2 回目で `--focus` 付き」は手で観点を絞った回も拾い、フル構成の 2 回目を落とす。**申告として読むのは、slash の `<command-args>` と、前の start（無ければセッションの先頭）から呼び出しまでに人間の発話が無い `Skill` の `args` だけ**（呼び出し元 skill の手順の中 / GitHub issue #300）。発話を挟んだ `Skill` の `--rereview` は、その発話が `rereview` / `再レビュー` を含むときだけ読む — 素の「回して」にモデルが前回の構成から推して足した回（3 回中 2 回が修正確認ではなかった）を主層から外さないため。start が無い回は `null`、SKILL を経由しない回（`inline`）は引数を持たないので `false`。**この鍵を持たない回（v2.153.0 より前）は初回として扱う**。**`schema`** は判定規則の版（`lib/invocation.py` の `SCHEMA`）。上の 2 つの境界と、同じ `uuid` の行を最初の 1 行だけ読む前処理（transcript にセッションの先頭からの行が同じ `uuid` で書き足されることがある / #301。`report_template` の判定も同じ前処理を通す）を入れた規則が `2`。**鍵の無い回は `1`（境界の無い規則）として読む** — 計測ストアは append-only で過去の回を書き換えないので、retro は経路別の行で `schema` が 2 未満かつ parent のある回を `（旧判定）` として分ける。`rereview` は旧規則の `true` をそのまま再レビューに置く（モデルが足した回と区別できない）
| `tokens_live` | **mod がその場で数えた usage**（v2.142.0 / code-review の mods・`hooks/review-ledger.ts` / `publish-review-event.sh` が `lib/live_ledger.py` で窓を切って注入。**SKILL からは渡さない**。呼び出し側が書いた値は捨てる）。`{schema, covered, truncated, main_steps, main_output_k, main_cache_write_k, main_cache_read_k, sub_output_k, sub_cache_write_k, sub_cache_read_k, sub_agents, sub_turns, sub_turns_max, sub_turns_median, spawns, background_spawns, agree}`。`tokens` と同じ量を **transcript ではなくイベント**（リクエスト 1 回ごとの usage と subagent の起動）から数えた別経路で、transcript を引けない・取り違える回（#246 / #263）にも載る。**項目ごとに正とする側を決めてある**（v2.142.1 / 実測 2 件・会社 PC の self-review）: **sub（subagent）の量は `tokens_live` を正**とする — transcript の sub は最終行が書かれないメッセージがあり `output` が途中値（下限）にとどまる（実測で live の 1/6〜1/12）。入力側（`sub_cache_write_k` / `sub_cache_read_k`）と `sub_agents` / `sub_turns` は両者が完全に一致した。**main（オーケストレーター）の量は `tokens` を正**とする — ツールはそれを出した応答が終わる前に走り、その応答の終わりはツールの完了を待つ（実セッションで確認）ので、mod が publish の直前に書き出す時点では **publish を出した応答（多くはレポート本文を含む）がまだ終わっておらず、`tokens_live` の main は常にその 1 回分を欠く**（実測で output が 0.78〜0.81 倍）。`agree` が突き合わせの結果（`sub_agents` / `sub_turns` の一致と `main_output_ratio` = live ÷ transcript。後者は上の理由で 1 を下回るのが正常。`tokens` が無い回は `agree` ごと無い）。`review-timing.sh mark ext` を打った回は、その時刻より後の sub の step と起動を数えない（`live_ledger.py --until`。transcript 側の `--agents-until` と同じ上限で、main には掛けない / GitHub issue #607）。`covered: false` は mod が t0 より後に数え始めた回（途中で読み込まれた・再読み込みされた）で、値は小さめに出るので集計から外す。`background_spawns` は窓内に background で起動した体の数（CC 2.1.302 からメイン会話の agent は常に background なので、ほぼ `spawns` と同じになる。取りこぼしの印ではない / #347）。**mods が無効な環境では記録が無いのが普通なので、フィールドごと無く gap も立てない**。記録は `<設定 dir>/live/<session id>.json`（数値と agent の種類だけ。prompt・description は持たない）
| `builtin_review` | **組み込みの `/code-review` を包む agent の実行記録**（**self-review と review** / GitHub issue #691・#712。SKILL が書く。版マーカー `gate_schema` は publish が注入）。`{gate_schema, fired, skip_reason, launched, target, pushed_skipped, returned, excluded, demoted}`。`fired` は包む agent が組み込みの戻り値を返したか、`skip_reason` は `fired=false` のときの理由で `skill-error`（Skill が失敗した）/ `unparsed`（戻り値の JSON 配列を読めない）/ `wrapper-failed`（包む agent を起動し直しても結果が返らない）/ `no-delta`（見る差分が無い。self-review だけ）のどれか（語彙外は `FATAL`）。`launched` は包む agent を起動した体数（起動し直しを含む）で、申告体数の突合に足す（`agents` には数えない。エラーで終わった体は `agents_completed` に入らないので、突合は `launched - 1` と `agents_abandoned` の小さい方までの不足を一致とみなす）。2 以上なら期待 wave に 1 本足す。`target` は組み込みに渡した範囲の形（`range` = `<base>...HEAD` / `default` = 省略 / `paths` = パスの並び / `none` = 起動しなかった / `pr` = PR 番号。review は常に `pr`）、`pushed_skipped` は組み込みが飛ばした push 済みの commit の数（target を省いた回だけ。review は target を渡すので常に 0。公開 docs では Opus 5 の medium / high だけが upstream と比べて飛ばすので、組み込みを動かすモデルが Opus 5 でない回は 0 を書く。Step 2 で 0 として扱った回も 0）。起点のずれ（`builtin-target.sh` の `default_base_differs`）はレポートの **範囲** の行にだけ書き、payload には載せない。`returned` は包む agent が返した JSON 配列の severity ごとの件数（`important` / `pre_existing` / `nit`。写し替えの前）で、publish は transcript から数えた値と突き合わせる（食い違えば `builtin-relay-mismatch`）。`excluded` / `demoted` はオーケストレーターが Issue の典拠（file:line）を示して外した・下げた組み込みの指摘の件数（review で PR の会話から修正済みと分かって抜いた指摘は数えない）。オブジェクトごと落とすと `payload:builtin_review`、`fired` が無いと `payload:builtin_review.fired`、`fired=false` で理由が無いと `payload:builtin_review.skip_reason` が立つ |
| `builtin_run` | **組み込みのレビューの機械計測**（**self-review と review** / GitHub issue #691・#712 / `publish-review-event.sh` が `measure-tokens.sh --json` の `layers` から注入。**SKILL からは渡さない** — 書いても捨てる）。`{schema: 1, invoked, cc_version, cc_versions, model, duration_sec, agents, turns, output_k, cache_write_k, cache_read_k, wrapper: {agents, turns, output_k, cache_write_k, cache_read_k, duration_sec, model}, relay_compared}`。`invoked` は fork の transcript が窓に 1 つ以上あったか。`agents` / `turns` / `*_k` は組み込みの部分木（fork とその孫。上の「分母の使い分け」）の体数・API メッセージ数・usage（`tokens` と同じく message.id で重複を除き、部分木と外の両方にあるメッセージは外に帰属させる。`_k` は 1000 で割って小数 1 桁に丸める）。`duration_sec` は部分木に帰属した usage 行の時刻の幅。`cc_versions` は部分木の行の `version`（CC の版）、`model` は部分木の `message.model`（`<` で始まる値は除く）で、`cc_version` と `model` は値が 1 つに決まる回だけ入り、混在した回は `null`（代表値を選ばない）。`wrapper` は包む agent の同じ値（`model` は包む agent のモデル。fork のモデル・effort が包む側に依るかをこの 2 つで見る）。`relay_compared` は publish が包む agent の戻り値の件数を突き合わせたか（transcript と payload の両方の件数を読めて、`builtin_review.fired` が真の回だけ真）。`builtin-not-invoked` の条件（上の `measurement_gaps` の項）に当たる回は gap を立て、レポート末尾に 1 行追記させる。transcript を引けない回は載せず、gap も立てない |
| `spec_run` | **spec-compliance の reviewer の機械計測**（**self-review と review** / GitHub issue #691・#712 / 同上。**SKILL からは渡さない**）。`{schema: 1, agents, turns, output_k, cache_write_k, cache_read_k, duration_sec}`。main の Agent 呼び出しの指示が `references/prompts/focus/spec-compliance.md` を含む体の値。起動しなかった回は `agents` が 0。指摘の件数は持たない — `finding_ledger` の `focus: spec-compliance` の要素で数える |
| `comment_accuracy` | **comment-accuracy の reviewer の実行記録**（**self-review と review** / GitHub issue #701・#712。SKILL が書く。版マーカー `gate_schema` は publish が注入）。`{gate_schema, fired, skip_reason}`。`fired` はコードとコメントの食い違い（A 系統）と書いた値の読み戻し（GitHub issue #709）を見る reviewer を起動したか、`skip_reason` は `fired=false` のときの理由で `no-signal`（`## focus-signals` に `comment-accuracy` も `behavior-change` も無く、`format-write` も無いか、見た候補がどれも当たらない / #709。候補なしと不採用は分けない）/ `scope`（`--focus` / `--exclude` で対象外）/ `no-delta`（delta が空で前回の対象にも無い）/ `emergency`（review の `--emergency` の回）。`scope` と `no-delta` は self-review だけ。語彙外は publish が `FATAL` で止める。起動しなかった回もオブジェクトごと入れる（落とすと `payload:comment_accuracy`）。体は `agents.reviewer` に数える。指摘の件数は持たない — `finding_ledger` の `focus: comment-accuracy` の要素で数える（#709 以降は読み戻しの指摘も入る）。retro は `no-signal` を設計上の非該当として発火率の分母から外す |
| `comment_accuracy_run` | **comment-accuracy の reviewer の機械計測**（**self-review と review** / GitHub issue #701・#712 / `spec_run` と同じ経路。**SKILL からは渡さない**）。`{schema: 1, agents, turns, output_k, cache_write_k, cache_read_k, duration_sec}`。main の Agent 呼び出しの指示が `references/prompts/focus/comment-accuracy.md` を含む体の値。起動しなかった回は `agents` が 0。`layers` に `comment_accuracy` を持たない旧版の measure-tokens.sh の回は値が `null` になる。`agents` が 1 以上かと `comment_accuracy.fired` が食い違う回は `measurement_gaps` に `comment-accuracy-mismatch` を立て、WARN でレポート末尾に 1 行追記させる（どちらかが読めない回と、窓（`tokens.window`）が `since-t0` でない回は比べない。`session` の窓には同じセッションの前の self-review の reviewer も入る）。retro は `payload:comment_accuracy*` の率を #701 以降の self-review と #712 以降の review の回（`comment_accuracy` か `comment_accuracy_run` を持つか、その gap が立った回）で割る。`comment-accuracy-mismatch` は欠測ではなく申告の誤りなので欠測の内訳から外し、突き合わせられた回（`fired` を読めて `comment_accuracy_run` があり、窓が `since-t0` の回）で割った率を別枠のシグナルで出す（`--json` は `comment_accuracy_deviation`） |
| `claude_md_compliance` | **claude-md-compliance の reviewer（規約整合）の実行記録**（**self-review と review** / GitHub issue #774。SKILL が書く。版マーカー `gate_schema` は publish が注入）。`{gate_schema, fired, skip_reason}`。`fired` は CLAUDE.md が指す規約の文書と照合する reviewer を起動したか、`skip_reason` は `fired=false` のときの理由で `no-rule-docs`（規約の文書の候補が 0 件）/ `not-rules`（規約かを名前で決められない候補だけで、どれも規約でないと判断した）/ `scope` / `no-delta`（この 2 つは self-review だけ）/ `emergency`（review だけ）。条件と評価の順は `rule-docs-guide.md` の 3 節。候補の抽出に失敗した回は `skip_reason` を書かず（`payload:claude_md_compliance.skip_reason` が立つ）、`missing_coverage` に `claude-md-compliance` を入れる。語彙外は publish が `FATAL` で止める。起動しなかった回もオブジェクトごと入れる（落とすと `payload:claude_md_compliance`）。体は `agents.reviewer` に数える。指摘の件数は `finding_ledger` の `focus: claude-md-compliance` の要素で数える。retro は `no-rule-docs` と `not-rules` を設計上の非該当として発火率の分母から外す |
| `claude_md_compliance_run` | **claude-md-compliance の reviewer の機械計測**（**self-review と review** / GitHub issue #774。**SKILL からは渡さない**）。形・数え方・比べない条件は `comment_accuracy_run` と同じで、指示が `references/prompts/focus/claude-md-compliance.md` を含む体を数える。`fired` との食い違いは `claude-md-compliance-mismatch` |

**`agents`** — 実際に**起動した**体数（成功・失敗を問わない。v2.39.0 の上限調整の効果測定に使う）:

- `reviewer`: 仕様整合・コメント整合・規約整合の reviewer の体数（0〜3）
- `explorer` / `specialist` / `round2` / `verify` / `verify_findings`: 今は常に 0（この層を起動しない）。`explorer_waves` も 0 になる（publish が注入する）。旧版の値の意味は下の「#712 より前の版だけに出るキー」にある
- meta-reviewer / skeptic / Markdown 推敲 agent（self-review）は含めない（**それぞれ `meta_reviewer` / `recall_skeptic` / `md_polish` の専用フィールドで観測する**。self-review の組み込みを包む agent とコメント推敲の専任 agent も含めず、`builtin_review.launched` と `comment_polish.fired` で観測する / GitHub issue #691。組み込みの fork とその孫はどこにも申告しない（`dispatch.agents_builtin` に出る）。`agents` は体数上限の効果測定用で、1 体固定の検証層や上限の外の層を混ぜると上限との対応が崩れる。**Markdown 推敲 agent を `reviewer` に含めると、突合で `md_polish.fired` と二重に数えて `agents-mismatch` が立つ**）
- **契約キーは 7 つ**（v2.107.0 / GitHub issue #208）: `explorer` / `reviewer` / `specialist` / `round2` / `verify` / `verify_findings` / `explorer_waves`。後ろ 2 つは体数ではないが契約内で、`explorer_waves` は publish 自身が注入する。**この 7 キーと、上の突合に使う体数 5 キーは別物** — 語彙検証に体数 5 キーを流用すると将来のすべての publish が偽陽性になる。契約外のキーは `payload:agents.vocab`、体数のキーが 1 つも無い回は `payload:agents.empty` が立つ（どちらも fail-fast にしない）
- **`dispatch.agents`（機械計測）との食い違いを publish が検知する**（v2.80.0 / GitHub issue #154）。`agents` は**自己申告のまま残っている数少ないフィールド**で（`explorer_waves` / `duration_*` / `dispatch` / `diff_digest` はスクリプト注入）、実測で **review 側だけ内訳合計が 3 割足りない**（dispatch 28 対 内訳 19 / 27 対 20。self-review は 6/6 件で一致）。`agents` は**体数中央値・体数 vs fleet の相関・`sub_output_k` との相関すべての分母**なので、片方の skill で取りこぼすと skill 間の比較そのものが成立しない。
  - 突合は **`explorer + reviewer + specialist + round2 + verify` に動的層の `fired` ぶんを足した数**と `dispatch.agents_completed` を比べる（分解できない回は `agents` から `agents_builtin` と `agents_outside` を引いた数）。`builtin_review` を持つ回（#691）はさらに `builtin_review.launched` と、`comment_polish.fired` が真なら 1 を足す（`builtin_review` の無い旧形の payload では `comment_polish.fired` は reviewer への連結の意味で体を増やさないので足さない）（上の「含めない」契約の補正。補正しないと self-review まで恒常的にずれ、**review 固有という信号がノイズに埋もれる**）。`verify_findings` / `explorer_waves` は体数ではないので足さない
  - 食い違ったら `measurement_gaps` に `agents-mismatch` を積む。**fail-fast にしない** — 差の存在自体が観測対象で、publish を止めると計測が丸ごと消える（`inflated_axes` の合計不一致を落とすのとは非対称。あちらは「内訳が本体とずれたら用途が消える」ので落とす側）
  - **原因の特定と `agents` の機械計測化は次段**（#154 の 2 / 3）。**先に原因を推測して直すと、直ったかどうかを観測できない**

**`result_grid`** — 後段 hook / PR コメント自動投稿の dispatch 用の 5 値: `high`=BLOCKER+CRITICAL / `medium`=MAJOR / `low`=MINOR / `skip`=severity スコープ外でフィルタされた件数 / `error`=**agent が失敗した件数**。

- **`error` は `missing_coverage` の length と一致しない**（v2.44.0 で規約を修正）。`missing_coverage` は「agent 失敗」だけでなく「観点未起動（reviewer 上限超過・条件不成立）」「フェーズスキップ（skeptic の effort skip 等）」も含むため、常に `error ≤ len(missing_coverage)` の包含関係になる。旧規約は一致を要求していたが、**実データ 43 件中 11 件で不一致**（うち 10 件は `error=0` で `missing_coverage` が非空 = 未起動のみ）。一致を仮定した検算をしない

**`pre_adjust_counts` の使い方（調整前後の分離 / v2.44.0）** — `major_count` 等は報告マトリクス通過**後**の値なので、**「reviewer が検出しなかった」と「検出したが調整で消えた」を区別できない**。差分で分離する:

```bash
# 「調整で消えた MAJOR」の件数を publisher と報告閾値の別に見る
grep '"event":"review:completed"' .claude/events.jsonl | \
  jq -s '[.[] | select((.payload.pre_adjust_counts.schema // 1) == 2)]
    | group_by([.plugin, .payload.severity_threshold]) | map({
    plugin: .[0].plugin, threshold: .[0].payload.severity_threshold, n: length,
    major_pre: ([.[]|.payload.pre_adjust_counts.major]|add),
    major_post: ([.[]|.payload.major_count]|add),
    lost: (([.[]|.payload.pre_adjust_counts.major]|add) - ([.[]|.payload.major_count]|add))
  })'
```

**`pre_adjust_counts.schema` の意味（v2.58.0 / GitHub issue #117 のセルフレビュー指摘）** — **算出方法が版で非可換に変わったのに、フィールドの有無では層別できない**ため publisher 側の版マーカーを持たせる（`recall_skeptic.attribution_schema` と同じ流儀。日付では切らない。**値の注入は v2.65.0 でスクリプト側へ移した**）:

| `schema` | 算出方法 | 粒度 |
|---|---|---|
| `1`（v2.44.0〜v2.53.x。**フィールド欠落 = 1 と読む**） | reviewer が列挙した指摘のみを数える | 統合・dedup 後 |
| `2`（v2.54.0〜） | 上に各 reviewer の `## below-threshold` の件数を**同名 severity のバケツへ**足す | **足し込む分は dedup されない**（reviewer 横断の生合計） |

- **schema 1 と 2 を同じ列で比較しない。** schema 2 は閾値未満ぶんが非 dedup で載るため、reviewer 間で重複した指摘が重複計上される。#117 の効果（「MINOR 85% 破棄」の改善）を測るときは **schema 2 同士**で比べる
- **`severity_threshold` と併せて読む。** `MINOR`（既定）ならどれも dedup 後の値、`MAJOR` なら MINOR だけが非 dedup、`CRITICAL` なら MAJOR も非 dedup になる。閾値を知らずに `major_pre - major_post` を取ると運用差が改善に見える
- 消費側の絞り込み例: `select((.payload.pre_adjust_counts.schema // 1) == 2 and .payload.severity_threshold == "MINOR")`（既定の回）

- **消えた分の内訳（降格 / confidence 不足）はこの 1 フィールドでは分離できない。** `severity-inflated` 降格・`[scope:out]` 降格・報告マトリクスの confidence 落ちが同じ差分に合流するため。**まず「検出由来か調整由来か」の一段目だけを切る**フィールドであり、二段目が必要と分かってから内訳フィールドを足す（LLM が手で組む JSON なのでフィールド数自体がコスト）。**二段目は下の `below_threshold_counts` で 1 つだけ足した**（#146）
- 版マーカー: **`pre_adjust_counts` の存在が v2.44.0 以降・`schema` サブフィールドが算出方法の版**（欠落 = `1`）。日付では切らない

**`below_threshold_counts` による二段目の切り分け（v2.71.0 / GitHub issue #146）** — 一段目だけでは、消えた分が **(a) 本文を書いてから捨てた**のか **(b) `## below-threshold` で件数だけ返した**のかを分離できない。`pre_adjust_counts` が両方を合算しているためで、これでは #117（閾値注入）が効いているかを判定できない（実測: 検出 342 → 報告 91 = 26.6%。この 251 件の内訳が読めなかった）。**`pre_adjust_counts` は合算のまま据え置き**、足し込んだぶんを再掲する:

| 量 | 式 | 意味 |
|---|---|---|
| 列挙された指摘 | `pre_adjust - below_threshold` | reviewer が**本文を書いた**数 |
| 本文を書いてから捨てた | `(pre_adjust - below_threshold) - <sev>_count` | **出力トークンの純損失**。大きいなら閾値注入の効き方（プロンプトの位置・表現）を見直す |
| 件数だけ返した | `below_threshold` | 既に節約できている分 |

- **`pre_adjust_counts` を「列挙分だけ」に変えない**（schema 3 にしない）。既存サンプルとの比較可能性が切れ、下流の jq も全部書き換えになる。合算 + 再掲なら**過去データはそのまま読める**（schema 2 のまま据え置くのはこのため）
- **`below_threshold` は非 dedup の生合計**で schema 2 の性質を引き継ぐ一方、差し引いた「列挙された指摘」は dedup 済み。**2 つは粒度が違う**ので、reviewer 間の重複が多い回では引きすぎる（＝「本文を書いた数」を過小評価する）
- 「本文を書いてから捨てた」が**負になる回がある** — 報告件数が本文を書いた数を超えた回（`payload:report_counts.exceeds-body`）。**丸めない**（0 に丸めると「捨てていない」と読める）。旧版はこれを「手順 1 の後に走る層（`recall_skeptic` / `meta_reviewer` の `findings_added`）が指摘を足すため」と説明していたが、両 SKILL は skeptic（5.8 / 4.8）と meta（5.6 / 4.6）を**手順 1 より前**に統合するので、その指摘は `pre_adjust_counts` に既に入っている（v2.130.9 / #248 で確認）
- **「本文を書いた数」は下限として読む**（v2.130.9 / #248）。契約 (a)（scoring-guide.md `## 報告閾値を割った指摘の記録`）では閾値未満に本文を書かないので、1 回ごとに `報告 ≤ pre − below`・`付録の行数 ≤ max((pre − below) − 報告, 0)` が成り立つ（skeptic / meta の `findings_added` は足さない — 上の理由で pre に入っている）。付録が超えた回（既存データで 89 回中 43 回。opus-4-8 は 54 回中 37 回）は閾値未満に数えた指摘にも本文が書かれていた。publish は `payload:appendix.exceeds-body` / `payload:report_counts.exceeds-body` を立て、retro は層ごとに上限超えの回数（付録 / 報告件数の別）と、付録と報告から見た下限 Σmax(pre − below, 付録 + 報告) を並べる。**違反した回を母集団から外さない**（opus-4-8 では大半が消える）


**`missing_coverage` の記法（v2.44.0 で語彙固定・v2.66.0 で機械検証）** — 要素は **識別子のみ**とし、理由・件数・finding id・自由文を混ぜない:

- 許容形: `<focus 名>`（例 `performance` / `error-handling`）/ `<phase 名>`（例 `explorer` / `round2` / `recall-skeptic` / `meta-reviewer` / `adversarial-verify` / `md-polish`）/ `<phase 名>:<focus 名>`（例 `explorer:value-flow-trace` / `head-mismatch:security`）。**正規表現 `^[a-z0-9-]+(:[a-z0-9-]+)?$` に完全一致**（`re.fullmatch`。`re.match` だと末尾改行 1 個を通すので使わない）
- **禁止**: `recall-skeptic (skip: effort=high)` / `adversarial-verify: F2 未反証` / `reviewer-security: surface なしのため未起動（メインで代替評価）` のような理由つき自由文。**理由はレポート本文の「⚠️ 欠損観点」セクションに書く**（payload は集計用）
- 理由: 実データで同一概念が `adversarial-verify:finding-A` / `adversarial-verify-finding3` / `adversarial-verify: F2 未反証` / `adversarial-verify: 対象が実証済み` の **4 通りに分裂**し、`group_by` 集計が成立しなくなっていた。欠損観点の偏り（どの観点が落ちやすいか）は本フィールドの唯一の用途なので、綴りが割れると計測目的そのものが消える
- **`publish-review-event.sh` が上の正規表現で検証し、外れたら publish せず `FATAL` で落ちる**（v2.66.0 / GitHub issue #132。規約だけでは守られず、実データに自由文が 12 種混入していた）。**黙って正規化はしない** — どの識別子に寄せるかを推測すると別の綴り割れを作る。**フィールドごと落として通さないこと**（欠落は `measurement_gaps` の `payload:missing_coverage` として記録され、綴り割れが静かな全欠測に置き換わるだけになる）

**`finding_ledger` の入力ファイル（v2.185.0 / GitHub issue #677）** — publish の直前に、triage-signals.sh の `## meta` の `ledger_file=` のパスへ次の JSON を Write する。**指摘が 0 件の回も `{"findings": []}` を書く**（書かない回は gap になる）:

```json
{"findings": [{"report": "body", "file": "path/to/file", "focus": "bug-detection",
  "severity_declared": "MAJOR", "severity": "MAJOR", "confidence_declared": 85, "confidence": 85,
  "verification": "unverified", "agreement": 1,
  "evidence": "traced", "evidence_refs": ["path/to/file:12", "path/to/other:30-34"], "evidence_quote": null,
  "trigger": "path-shown"}]}
```

- `file`: 指摘のファイルを repo からの相対パスで書く（行番号と注記は付けない。publish は `:12` や注記・バッククォートを外してから種類の表を引く）
- `report`: 本文は `body`、🔁 付録は `appendix`、review の締めフロー 1 で取り下げた指摘は `withdrawn`。本文の件数は severity ごとに `<sev>_count` と一致させる
- `focus`: 指摘を出した reviewer の観点名（`[recall-skeptic]` / `[meta]` の指摘はそのタグ名。self-review で組み込みの `/code-review` から写した指摘は `builtin-review` / GitHub issue #691）。複数の reviewer が出した指摘は最初の 1 つ
- `severity_declared` / `confidence_declared`: reviewer の申告（調整の前）。`severity` / `confidence`: 報告した値（review は精査の後）
- `verification`: 反証の判定（反証にかけなかった指摘は `unverified`。再現で確かめた指摘は `reproduced`）。`agreement`: dedup でまとめた reviewer の数
- `evidence` / `evidence_refs` / `evidence_quote` / `trigger`: reviewer の出力の「根拠の種類」「根拠の行」「発現の条件」をそのまま写す（判定し直さない）。書いていない指摘は `undeclared`。`spec-text` は引用を `evidence_quote` に入れる。`evidence_refs` は 1 要素に 1 つの `path:N` か `path:N-M`（repo からの相対パス）で書く。publish はバッククォート・行番号の後ろの注記・`、` `,` `，` の並べ書き・`:N` や `N` の省略形（直前のパスを継ぐ）・列番号・範囲の `–` `〜`・repo の中の絶対パス（symlink 経由を含む）を読み替えるが、それ以外の形は「行が無い」として下げる
- 入力にはパスと引用を書いてよい（publish が payload に載せる前に落とす）。publish が `FATAL` で止めたら、メッセージにある N 件目の、そのキーの値を直して再実行する

**`findings_class` の使い方（v2.68.0）** — **目的は「指摘を減らすこと」ではなく「機械が見つけるべきものを agent に探させない」こと**:

- **0 件を目標にしない。** 300 行の diff で指摘 0 件のレビューの方が疑わしい。見るのは**構成比**で、`lint` の比率が高い＝ linter を足す余地がある、`test` が高い＝回帰テストが足りない、というシグナルとして読む
- **分類はレポート出力後・publish 前に数える**（記憶から再構成しない）。判断に迷う指摘は `judgement` に倒す（`lint` / `test` を過大に見積もると「機械化の余地がある」という誤ったシグナルになる）
- **`lint` は「今ある linter が検出できた」ではなく「静的検査で検出しうる」**。まだ実装されていないルールでも、grep / AST / 構造走査で決まるなら `lint` に数える — そうしないと「lint が無いから lint 可能な指摘は 0 件」という恒真の指標になる
- 集計は `review-retro.sh` が層別して出す。**実測の出発点**（v2.66.0 + v2.67.0 のセルフレビュー計 14 件）: `lint` 6 / `test` 6 / `judgement` 2 ＝ **86% が機械で捕まる層**だった

**`adversarial_verify` / `meta_reviewer` / `recall_skeptic`** — どちらの skill もこの 3 層を起動しない（self-review は GitHub issue #691、review は #712 から）。**キーは今も必ず入れる**（落とすと `payload:<field>` の gap が立つ）。書く値は上のテンプレートのとおりで、`fired` は `false`、`skip_reason` は `"builtin"`、件数はすべて 0、`launch` は `null`。値が変わるのは `recall_skeptic.surface` だけで、high-risk surface の判定の結果を毎回入れる（`triage-signals.sh` の `## surface` に 1 行でも出ていれば `true`、空なら `false`）。版マーカーは `publish-review-event.sh` が注入する。旧版の値の意味は下の「#712 より前の版だけに出るキー」にある。

**`comment_polish`**（**self-review のみ** / v2.45.0）— コメント推敲（`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md`）の実行記録。**動的層の 3 点セット（`fired` / `skip_reason` / `gate_schema`）を持つ**（GitHub issue #717。それより前の契約は `fired` と `suggested` だけで、契約外の `skip_reason` を書いた回が少数ある）:

- `fired`: **コメント推敲の専任 agent（`${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-polish.md` だけを読ませる）を起動したか**（bool / GitHub issue #691 以降。`builtin_review` を持つ回）。起動した回は申告体数の突合に 1 を足す。**#691 より前（`builtin_review` を持たない回）は次の意味**: **`comment-accuracy` 観点が構成に入り、B 系統ブロックを連結して reviewer を起動したか**（bool）。**単独起動とバンドル相乗りを区別しない**（high 既定では束ねが常態で、束ね時に「comment-accuracy reviewer」という単独 agent は存在しない。「専任 reviewer が立ったか」と読むと既定構成で常に false になる）
- `skip_reason`: `fired=false` のときの理由。上から評価して最初に当たった値（起動の条件は self-review の Step 2.2）: `"no-delta"`（`--since` の回で delta が空）/ `"no-code-file"`（変更したファイルが md だけ。`## focus-signals` は doc の行を見ないので、`"no-signal"` より先に見ないとこの回が `"no-signal"` に入る）/ `"no-signal"`（`## focus-signals` に `comment-accuracy` の行が無い。`comment_accuracy` の `no-signal` と違い、`behavior-change` の行だけがある回も入る）/ `"scope"`（`--focus` / `--exclude` で対象外）。`fired=true` なら `null`。**再レビューであること自体は起動しない理由にならない**ので、それを表す値は持たない。`"no-delta"` 以外の 3 つは設計上の非該当で、retro は発火率の分母から外す（`"no-delta"` の回は、`--since` で範囲を絞った回として分母から外れる）
- `gate_schema`: **起動ゲートの版**。**`publish-review-event.sh` が注入する**（1 = `gate_schema` を持たない旧版で、起動しなかった理由を記録していない / 2 = 理由を記録する版）。起動しなかった回もオブジェクトごと入れる（落とすと self-review でだけ `payload:comment_polish` が立つ）
- `suggested`: **reviewer が B 系統で挙げた総件数**。掲載上限（10 件）で切る前・二重掲載の除去前の数を入れる。**レポート掲載数とは一致しない**（掲載数は上限と dedup の後）。reviewer が `## コメント推敲提案` ブロックごと出力しなかった場合は **`-1`（測定不能）**とし、`missing_coverage` に `comment-accuracy` を記録する（「該当なし＝観点は効いたが 0 件」と「ブロック欠落＝観点が実質死んだ」を 0 に潰さない）
- **`fired` と `suggested` を分けて持つ理由**: 「起動したが提案 0 件」（打ち手＝観点の効き・プロンプトの具体性）と「そもそも起動していない」（打ち手＝ self-review の Step 2.2 の起動条件・Step 3 の渡し漏れ。理由は `skip_reason` で読む）は対処が正反対。本機能は *チェック項目に書いてあるのに報告まで到達しない* という失敗の再発防止が目的なので、**出力ゼロが観測できないと同じ穴に落ちる**
  - この失敗の論拠は**構造**（MINOR 80+ ＋ 好みクランプ 40 を推敲提案が通過できない）であって計測ではない。payload は focus 別の属性を持たないため、「v2.44.0 まで報告ゼロだった」を実測で示すことはできない（**この点を実測事実として書かないこと**）
- review 側は publish しない（B 系統は self-review 限定。他人の PR への推敲提案は越権になりやすいという設計判断）

**`md_polish`**（**self-review のみ** / v2.131.0 / GitHub issue #243）— Markdown 推敲（`md-polish-guide.md` / `${CLAUDE_PLUGIN_ROOT}/references/prompts/md-polish.md`）の実行記録。**動的層の 3 点セット（`fired` / `skip_reason` / `gate_schema`）を持つ**:

- `fired`: 推敲 agent を起動したか（bool）。**起動しなかった回もオブジェクトごと入れる**（落とすと self-review でだけ `payload:md_polish` が立つ）
- `skip_reason`: `fired=false` のときの理由。上から評価して最初に当たった値（正本の判定表は `md-polish-guide.md` の 1 節）: `"no-md-prose"`（推敲してよい md の追加・変更行が無い）/ `"embed"`（`--embed`。適用する Step 7 が無い）/ `"scope"`（`--focus` 指定、または `--exclude` に `md-polish` を含む）/ `"not-installed"`（writing-polish が有効でない）。`fired=true` なら `null`。**effort は起動条件に関与しないので `"effort"` は無い**。**4 つとも設計上の非該当**で、retro は発火率の分母から外す（「対象が 0 件」に当たるのは `no-md-prose` だが、この層は md の変更がある回にだけ意味を持つので分母に残さない）
- `suggested`: 提案の件数（**二重掲載の除去の後・掲載上限で切る前**。Step 7 の適用対象と同じ集合）。agent が失敗した・`## Markdown 推敲提案` の見出しが無い回は **`-1`（測定不能）**とし、`missing_coverage` に `md-polish` を記録する（`comment_polish.suggested` と同じ規約）。`fired=false` なら `0`
- `gate_schema`: **起動ゲートの版**。**`publish-review-event.sh` が注入する**（1 = effort を問わず md の散文が 1 行以上・writing-polish 有効で起動する v2.131.0 以降）
- **申告体数の突合に入る**: 推敲 agent は transcript に 1 体として現れるので、publish は `md_polish.fired` を申告体数に足してから `dispatch.agents_completed` と比べる（`meta_reviewer` / `recall_skeptic` と同じ補正。`review-backfill.sh` と `review-retro.sh` の体数も同じ式）。**reviewer wave に相乗りするので期待 wave 本数の項は足さない** — 別メッセージで出した回に `wave-split` が立つのは正しい挙動
- **適用件数は載せない**。publish（Step 6.4）は適用（Step 7）より前なので測れない（`comment_polish` と同じ）
- review 側は publish しない（self-review 限定）

**`tokens`（**review / self-review 共通** / v2.65.0・self-review は v2.70.0（#143）・`cache_read` 系は v2.76.0（#156）/ GitHub issue #126）** — publish 時に `measure-tokens.sh --json` を呼んで注入する。**`## 17` の「skill 実行中に自分の消費量を観測できない」制約は publish 時点には当たらない**（publish はレポートの後 ＝ transcript 確定後）:

| サブフィールド | 内容 |
|---|---|
| `schema` | 算出方法の版。スクリプトが注入する。`2` = `cache_read` 系を含む（#156）/ **`3` = usage を API メッセージ（`message.id`）単位で重複排除**（v2.129.0）。**2 以下は transcript の行ごとに足した値**で、1 メッセージが content ブロックごとに複数行へ分かれて書かれるぶん膨らんでいる（Opus 5 期で main.output 約 2.4 倍・main.cache_read 約 1.8 倍・sub.cache_read 約 2.2 倍。倍率は 1 メッセージあたりのブロック数＝世代で違う）。**スケールが違うので retro は 3 未満をトークン集計に混ぜない** |
| `window` | `"since-t0"`（`t0` マーカー以降だけを集計）/ `"session"`（`t0` を撮れずセッション全体を集計）。**集計側は `since-t0` だけを使う**。`ext` の打点（`## 14`）がある回は、sub 側だけその時刻より後を数えない（窓の名前は変えない / GitHub issue #607）。その回は `tokens.agents_until` に上限の時刻（UTC・秒まで）が載る。main と `duration_closing_min` には design-review の分が入るので、この鍵を持つ回は持たない回と混ぜない |
| `session` / `first_ts` | どの transcript のどこからを数えたか（取り違えの事後検出用。下記） |
| `session_source` | transcript の選び方（v2.130.6 / #246）。`"env"` = `CLAUDE_CODE_SESSION_ID` から引いた。**無い回は旧版の「候補 dir の最新 `.jsonl`」推定**で、retro は取り違え疑いを判定して外す（下記） |
| `main_output_k` | メインループの `output_tokens` / 1000。**プロンプト複製の単価が最も高い項**（`## 17` の表） |
| `main_cache_write_k` | 同 `cache_creation_input_tokens` / 1000。**分冊・遅延読み込みの効果判定には使わない**（#118 の交絡） |
| `main_cache_read_k` | 同 `cache_read_input_tokens` / 1000（v2.76.0）。**往復回数 × その時点の文脈量**なので、絶対値ではなく往復を減らした前後で読む（#147） |
| `sub_output_k` | サブエージェント側の `output_tokens` / 1000。**体数と 1 体あたりの探索量が出る**。**申告体数が 1 以上あるのに `sub_agents == 0` の回は `sub_*` 系すべて `null`**（sub 側の空振り = 窓が sub の transcript を覆っていない / v2.101.0・#199。`measurement_gaps` に `tokens-sub` が立つ）。**transcript からの値は下限**（最終行の無いメッセージは途中値。実測で実際の 1/6〜1/12）なので、**sub の出力量は `tokens_live.sub_output_k` を正とする**（v2.142.1） |
| `sub_cache_write_k` | 同 `cache_creation_input_tokens` / 1000（v2.76.0） |
| `sub_cache_read_k` | 同 `cache_read_input_tokens` / 1000（v2.76.0）。**重み付けコスト（output×5 / cache_write×1.25 / cache_read×0.1）で最大の項**。実測で sub のこれ単独が 1 レビューの総コストの 38% を占めた（38% と下の 5,039k は旧算法＝`schema` 2 以下の重複計上込みの値で、重みも Opus 5 期の単価比。schema 3 の値と直接比べない）。`sub_cache_read_k / sub_agents` が **1 体あたりの読む量**で、`design-notes/pending-optimizations.md ## 計測の基準値` の 1 体平均 5,039k が旧基準（#156） |
| `sub_agents` | **窓内に usage を持つ**サブエージェント transcript の本数。**`measure-tokens.sh --json` の `sub_files`（glob 総数・窓非適用）は載せない** — 同じオブジェクトに窓ありと窓なしを混在させると、`sub_output_k / sub_agents`（1 体あたりの探索量）が窓外の体数で薄まる |
| `sub_turns` | **体ごとの往復数**（API メッセージ数）の配列、降順（v2.135.0 / #265）。`measure-tokens.sh --per-agent` の「往復」列と同じ集計。**往復数が cache_read を決める唯一の効くレバー**（新算法でも 22 体で r = 0.993 / #190）で、`sub_cache_read_k / sub_agents` の平均だけでは回の中のばらつきと最大値が分からない。transcript は計測ストアに同期しないので、載せないとレビューを回したマシンでしか取れなかった。**体ごとの focus 名（agent の description）は載せない** — 自由記述で業務の ID やファイル名が入る。役割別に見たいときは `dispatch.wave_sizes` の並びで位置から引く |
| `sub_turns_max` / `sub_turns_median` | `sub_turns` の最大と中央値（v2.135.0 / #265）。探索予算の cap の候補値を超えた体の割合を見る |
| `sub_cache_read_per_turn_k_median` | 体ごとの「cache_read / 往復」の中央値 / 1000（v2.135.0 / #265）。往復が増えたのか 1 往復の単価（読み込む文脈の大きさ）が上がったのかを分ける |

- **なぜ載せるのか**: triage-guide.md `## 7` の核心テーゼは「**体数削減が確実に効くのは壁時計ではなくトークン**」なのに、payload は所要時間しか持たず、`## 18` の自動集計も時間だけを見ていた。つまり**主要レバーが効かない指標を自動集計し、効く指標を集計していなかった**（issue #126）
- **~~self-review は載せない~~（v2.70.0 で撤回・#143）**。撤回の理由は下の `## 18` 側の注記に集約してある（`measure-tokens.sh` は publish 時点の transcript を読むので `t0 → publish` は閉じており、窓に修正作業が混ざるのは遅れて publish した回だけ ＝ `window: "since-t0-late"` で区別できる）。以下は撤回前の論拠の記録: **`EnterWorktree` は cwd と subagent の slug を変えるだけで、セッション自体はメインリポジトリで始まったまま**なので（`## 17` の候補 dir 探索がこれを前提にしている）、review も「隔離セッション」ではない。両者を分けるのは **publish の位置**で、review は `t0 → レポート → publish` が 1 レビューで閉じる直列区間なのに対し、**self-review は publish（Step 6.4）の後に Step 7 の修正方針確認と修正作業が続く**。窓の外に本作業が続く側では近似が成立しない。**この非対称は仕様**であって欠測ではない
- **窓は `t0` 以降であってレビュー区間そのものではない。** review でも、レビュー中にユーザーが別作業を挟めば混ざる。**「粗い k 値」として読み、前後比較は同じ PR / 同じ diff で行う**（`## 17` と同じ流儀）
- **transcript は `CLAUDE_CODE_SESSION_ID` から引く**（v2.130.6 / #246。引き方の正本は `lib/review-paths.sh` の `review_session_transcript` で、Phase 0 の世代表示と共有）。旧版は「候補 dir の最新 `.jsonl`」という推定で、**publish 前に `cd` した回**（worktree ⇄ main root / 別リポジトリ）は候補 slug に自分が居ないので欠測し、**同じ slug に並行セッションがある回**は cwd が合っていても新しい方の別セッションを採った。後者は値がもっともらしく gap にも出ないので欠測より害が大きい。引けない回は推定に倒さず `session-unresolved` を立てる
- **どの transcript のどこからを数えたかは `session` / `first_ts` に残す。** 値そのものはもっともらしいので、**この 2 つが無いと取り違えを事後に検出する手段が消える**。retro は `session_source` を持たない回に 2 つの規則を当て、該当した回の `tokens` / `models` / `dispatch` を集計から外す — ① 同じ `session` で `since-t0` 系の窓（`first_ts` から publish まで）が重なる 2 回（推定で引いた側すべて。どちらが正しい側かは payload だけでは決まらない。id で引いた回は相手としてだけ数える。`session` 窓は `first_ts` がセッションの先頭で、同じセッションの正常な 2 回でも重なるので突合に入れない）② explorer / reviewer / specialist / verify を起動したのに `sub_agents` が 0（`sub_agents` を持たない回は `models.sub_distinct` が空）。**同じ計測から publish が導いた gap**（`tokens` / `tokens-sub` / `models` / `dispatch` / `agents-*` / `wave-split` / `fleet-span-mismatch`）と、打点を補完した回（`derived_markers`）の triage / explore / fleet / synthesis 区間も一緒に外す。既存データで混入 3 件を全部拾い、誤検出は ① の巻き添え 1 件だけだった。外した件数は「計測の健全性」に出る
- **`main.n == 0` は「トークンが 0 だった」ではない。** review は必ずメインループのメッセージを出してから publish するので、0 は「窓が空振りした」（または計測の失敗）を意味する（transcript を引けなかった回は v2.130.6 から `session-unresolved` に分かれた）。この回は `tokens` を載せず `measurement_gaps` に `tokens` を立てる（ゼロを実測値として載せると retro の中央値と体数相関が壊れる。実測で相関が 1.00 → 0.18 に落ちた）

**共通ルール**:

- publish に失敗してもレビュー自体は成功扱い（best-effort）。`SAFE_HOOK_NAME` を publisher 名（`code-review:review` / `code-review:self-review`）に上書きして識別する
- 後方互換: subscriber 側は `critical_count` の存在を仮定してよい（旧 payload との互換性のため必須）。それ以外は新規フィールド追加なので旧 subscriber 影響なし（現物確認: `issue-workflow:issue-maintain` は `pr` と件数しか読まない）
- **ゲートを動かす変更には必ず版マーカーを足す**（GitHub issue #115 の一般化）。effort ゲート・起動条件・算出方法を変えると**フィールドの有無は変わらないのに意味が変わる**ため、「フィールドの有無で層別する」という下のルールだけでは新旧を区別できない。`recall_skeptic.gate_schema` / `pre_adjust_counts.schema` と同じく publisher 側の整数を足すこと。**足す先は `publish-review-event.sh` の `SCHEMA_MARKERS` と上の「版マーカーの現行値」表の 2 箇所**（v2.65.0〜。SKILL のテンプレートに手書きさせない — 定数を LLM に持たせると version drift 中に落ちる / issue #125。2 箇所の同値は `validate_plugin_quality.py` が検証する / issue #134）。**例外は「片方の skill でしか載らないフィールド」**（現行 `tokens`）で、そちらは構築ブロックのリテラルに置く（理由は同表の注記）
- **動的層を足すときは `fired` / `skip_reason` / `gate_schema` の 3 点セットを必ず持たせる**（v2.65.0 / issue #129 の一般化）。verdict や件数だけでは **「走らなかった」と「走れる対象が無かった」を区別できず**、ゲート設計の妥当性が永久に測れない。`skip_reason` の語彙には**「設計上の非該当」（effort / config / scope / emergency）と「ゲートに該当する対象が 0 件」を別の値で**入れること（前者だけが下流の分母から外れる）
- **`skip_reason` の語彙は `publish-review-event.sh` が検証し、外れたら publish せず落とす**（v2.79.0 / `missing_coverage` と同型）。各層の許容値は `comment_polish` / `md_polish` の節、下の「#712 より前の版だけに出るキー」（`adversarial_verify` / `recall_skeptic` / `meta_reviewer`）と、フィールドの表の `builtin_review` / `comment_accuracy` / `claude_md_compliance` の行が正本で、**スクリプトの `SKIP_REASONS` と同値でなければならない** — 語彙を増やすときは両方を直す。規約だけでは守られなかった: 実測で `no-surface` が `surface-none` / `surface-not-detected` に割れており（全リポジトリ 91 件中 3 件。**うち 1 件は #132 の対策より後**）、retro の skip 理由集計は `group_by` なので**綴りが割れた件数ぶんだけ「どのゲートで落ちているか」が消える**。しかも別バケツとして出るため集計上は欠測に見えない。**黙って正規化はしない**（どの識別子に寄せるかを推測すると別の綴り割れを作る / #132 と同じ判断）
  - **`fired=false` なのに `skip_reason` が無い回は落とさず `measurement_gaps` の `payload:<field>.skip_reason` に倒す**（実測 8/49 件）。語彙外と違い**寄せ先を推測できない**ので、可視化する側に置く（`payload:<field>.fired` と同じ流儀）
  - **`fired=true` なのに `recall_skeptic.launch` が無い回も同じく `payload:recall_skeptic.launch` に倒す**（v2.113.0 / #216）。語彙（`rider` / `fallback`）は `lib/wave_expect.py` の `SKEPTIC_LAUNCH` と同値で、語彙外は `skip_reason` と同じく publish が落とす
- 版マーカー: **`duration_triage_min` の存在が v2.41.0 以降・`duration_explore_min` の存在が v2.43.0 以降・`pre_adjust_counts` の存在が v2.44.0 以降（**算出方法の版は `pre_adjust_counts.schema`**）・`comment_polish` の存在が v2.45.0 以降（self-review のみ）・`md_polish` の存在が v2.131.0 以降（self-review のみ）・`severity_threshold` の存在が v2.58.0 以降・`duration_synthesis_min` の存在が v2.60.0 以降（**meta の起動ゲートの版は `meta_reviewer.gate_schema`**）・`agents.explorer_waves` の存在が v2.61.0 以降・`measurement_gaps` / `diff_digest` の存在が v2.62.0 以降（**上流 severity 較正の版は `adversarial_verify.calibration_schema`**）・`adversarial_verify.fired` / `tokens` の存在が v2.65.0 以降（**反証の起動ゲートの版は `adversarial_verify.gate_schema`**）**。層別は必ずフィールドの有無で行い、日付では切らない。**v2.43.0 未満の `duration_*` は並行セッション汚染を受けうる**（issue #99）ためロールバック判断の基準側に使わない
- **集計は `scripts/review-retro.sh` が行う**（v2.62.0 / issue #123 E）。上の層別ルール（版マーカーで切る / 累計で読まない / 区間を混ぜない）をスクリプト側に閉じてあるので、**jq を毎回組み立てない**。人間向けレポートは publish の直後に自動で出る（review 締めフロー 4 / self-review Step 6.4）。`--json` で機械可読、`--since` / `--last` / `--min-plugin-version` で範囲を絞れる

### #712 より前の版だけに出るキー

計測ストアの古い回を読むための節。今の回には、上に書いた固定の値しか入らない（self-review は GitHub issue #691 から、review は #712 から）。`skip_reason` の語彙と版マーカーは、publish の検証と `review-retro.sh` の層別が今も使う。

**`agents` の旧版のキー**:

- `explorer`: 初回の体数。`reviewer` には specialist を含めない
- `explorer_waves`: **explorer wave の本数**（v2.61.0 / explorer wave 打点の行数を `publish-review-event.sh` が注入する。**SKILL からは渡さない**）。一括発行が守られていれば explorer 起動時 `1` / 未起動 `0`。**`>= 2` は explorer を複数のメッセージに分けて発行した（一括発行の規約違反）ことを意味する**（orchestration-guide.md `## 0`。CC 2.1.302 より前の同期起動では、分けた分だけ explorer が直列に積まれていた）。`agents.explorer >= 1` かつ `explorer_waves == 0` は**マーカーの打ち忘れ（欠測）**であって「wave が無かった」ではない。存在が v2.61.0 以降のマーカー
  ```bash
  # 一括発行が破られた回の頻度と、そのときの explore 区間
  grep '"event":"review:completed"' .claude/events.jsonl | \
    jq -s '[.[] | select((.payload.agents.explorer_waves // 0) >= 2)] |
      map({plugin, waves: .payload.agents.explorer_waves, explorer: .payload.agents.explorer, explore_min: .payload.duration_explore_min})'
  ```
- `specialist`: red-flag specialist の実起動体数（束ね後）
- `round2`: Round 2 の再起動 reviewer + 追加 explorer の合計（旧版のみ、レポート「動的ラウンド」行の N + M と一致させていた）。**2026-12-10 決定 / #655 以降は Round 2 を起動しないので常に 0**（キーは retro の版プロキシとして残す）
- `verify`: 反証エージェントの**体数**（v2.61.0 以降は meta 由来指摘の追加バッチ 1 体もここに加算する。design-notes/triage-dynamic-gates.md `## 9`）。**バッチ化後は ≒ `ceil(実施件数/5)`** なので指摘数の代理指標にならない。**v2.41.0 前後で意味が変わる**（旧: 指摘ごと 1 体）ため `duration_triage_min` の有無で層別してから使う
- `verify_findings`: 反証で**実際に verdict が返った件数**（v2.41.0）。**レポート反証行の「うち実施 X 件」と一致させる**（ゲート対象 N 件ではない）

**`adversarial_verify`** — 反証レイヤーの verdict 集計（`confirmed` / `refuted` / `uncertain` / `severity_inflated` / `contested`=高 severity の係争件数）。スキップ時は全 0。`severity_inflated` は v2.41.0 追加（4 つ目の verdict が集計から漏れていた。バッチ化 + effort 引き下げのロールバック判断に使う。design-notes/triage-dynamic-gates.md `## 9`）。

- `fired` / `skip_reason`: **発火記録**（v2.65.0 / GitHub issue #129）。他の 2 つの動的層（`recall_skeptic` / `meta_reviewer`）は持っていたのに**この層だけ持たず**、下流は `agents.verify > 0` から起動有無を推定するしかなかった。それでは **「走らなかった」と「走れる対象が無かった」を区別できない**:
  - `skip_reason` の語彙は `"effort"`（low / medium。**旧版のみ** — `gate_schema` 3 以降の回は出さない。出したら `payload:adversarial_verify.skip_reason.retired` / 2026-12-10 決定 / #655）/ `"config"`（`enable_adversarial_verify: false`）/ `"scope"`（self-review の `--focus` / `--exclude`。`--exclude md-polish` 単独は含まない）/ `"emergency"`（`--emergency` / `skip-mode`）/ **`"no-eligible-findings"`**（design-notes/triage-dynamic-gates.md `## 9` のゲートに合致する指摘が 0 件。`gate_schema` 3 以降は BLOCKER / CRITICAL が 0 件の回もこれ）/ `"builtin"`（self-review と review。中核が組み込みの `/code-review` になり、この層は無い / GitHub issue #691・#712）。`fired=true` なら `null`
  - **`"no-eligible-findings"` が本フィールドの主目的**。既定 effort（high）のゲートは非対称ゾーン（BLOCKER 60-94 / CRITICAL 80-94）だけなので（`gate_schema` 3 以降は effort を問わず、対象は同じ高 band と high-risk surface の緩和帯 CRITICAL 70-79 / MAJOR 85-94）、**BLOCKER / CRITICAL が 1 件も出なければ MAJOR がいくら出ても対象は構造的に 0 件**になる（実測: 本リポジトリの `pre_adjust_counts` を持つ 6 件中 3 件が不発で、いずれも BLOCKER + CRITICAL = 0・MAJOR は 6〜8 件。**「3 回連続」ではない** — 間に起動回が 2 件挟まる。issue #129 が別途「3 回連続」と報告しているのは複数リポジトリを含む実運用の体感で、この 6 件表からは再現しない）。他の 4 つと違い**設計上の非該当ではなく「ゲート幅が実効的に狭いか」の観測点**なので、下流の分母から外さない（`review-retro.sh` の `OUT_OF_SCOPE_SKIPS` に入れない）。**retro は率を effort 帯別（`fixed` = `gate_schema` 3 以降 / high / xhigh 以上）に出し、⚠️ にはしない**（v2.130.12 / GitHub issue #249。`fixed` は 2026-12-10 決定 / #655。ゲートの定義が effort で違うので、1 つの分母に混ぜると effort の構成差が世代差に見える。読み方は `design-notes/triage-dynamic-gates.md ## 9` の再監視条件）
  - **ゲート幅の妥当性はこのフィールドが貯まるまで判断しない**。狭いこと自体が問題だとはまだ言えず、**測れないことが問題**だった（再監視条件は design-notes/triage-dynamic-gates.md `## 9`）
- `inflated_axes`: **`severity_inflated` の型別内訳**（GitHub issue #150）。反証エージェントが返す `axis` を `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「降格される典型パターン」の 4 型へ寄せて数える（`pre-existing` / `intended` → `base_derived` / `misread` → `misread` / `overstated-impact` → `overstated_impact` / `miscategorized` → `miscategorized`）。**`unreachable` / `pre-validated` / `none` は `severity-inflated` の軸ではない**ので寄せ先が無く、**それらと軸が返らなかった・語彙外だった件は `unknown`** に落とす（publish は合計が `severity_inflated` と一致することを fail-fast で確かめるので、型が取れなかった回も件数は失われない）。**ただし合計の突合では寄せ漏れを検出できない** — 語彙内の値を `unknown` に落としても合計は一致するため。そこで **`unknown` が 1 件以上ある回は `measurement_gaps` に `axis-unknown`**（`demoted_types` 側は `demoted-unknown`）**を立てる**（v2.87.0 / #167）。**対応表は payload を組み立てる側＝両 SKILL の Step 6 にも置いてある** — 本節にしか無かったとき、実運用で `intended` 2 件が `unknown` に落ちた。**このフィールドの用途は打ち手の選択**で、`base_derived` が支配的なら直すのはプロンプトの表現ではなく**reviewer に渡る base 側の情報**になる（review は PR diff から復元するしかなく、self-review は変更意図をメインコンテキストが知っている — その非対称が実測で `severity_inflated` 84-90% vs 50% として出ている）
- `gate_schema`: **起動ゲートの版**（v2.65.0 / `meta_reviewer.gate_schema` と同じ流儀）。**`publish-review-event.sh` が注入する**（1 = `fired` を持たない v2.64.x 以前 = 発火を記録していない版 / 2 = 非対称ゾーン + surface-aware 例外 + 追加バッチの confidence 上乗せゲート = v2.65.0 以降 / 3 = 起動が実行時 effort に依らず、対象（高 band の BLOCKER 60-94 / CRITICAL 80-94 と、high-risk surface の緩和帯の CRITICAL 70-79 / MAJOR 85-94）が 1 件以上あれば起動する版 = 2026-12-10 決定 / #655）。retro は 3 以上の回を effort 帯 `fixed` に入れ、真の空振りの層分けでは effort を問わず主層に置く（publish が 3 層とも同時に注入するので、#655 以降の回かの判定はこの 1 つで足りる）。**旧サンプルは「起動しなかった」ではなく「記録していない」**なので、発火率を出すときは必ず `gate_schema >= 2` で濾す
  - **版マーカーだけでは記録漏れを落とせない**（注入方式の帰結。全 3 層に共通）。版マーカーはスクリプトが入れるので、**`fired` を落とした現行版 payload にも最新版が入る**。「フィールドの有無が版マーカー」の層別は旧版にしか効かないため、**現行版の記録漏れは `measurement_gaps` の `payload:<field>.fired` で外す**（`review-retro.sh` の `layer_stats` が `dropped_unrecorded` として実装）。外さないと記録漏れが `skip_reason=unknown` として分母に混ざり、発火率が実態より薄まる／「1 度も起動していない」という偽のロールバックシグナルまで点灯しうる
- `calibration_schema`: **上流 severity 較正ガードの版**（v2.62.0 / `pre_adjust_counts.schema` と同じ流儀）。**`publish-review-event.sh` が注入する**（1 = base 状態の確認だけを課していた v2.55.0〜v2.61.x / 2 = `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md` に「降格される典型パターン」の 4 型を明示した v2.62.0〜v2.89.x / **3 = 同じ 4 型のまま `カテゴリの取り違え` の判別条件を変え、「実行時挙動が変わらない指摘は MINOR 既定・MAJOR を主張するなら発現経路を `file:line` まで書く」を課した v2.90.0 以降**）。**これが無いと A の効果を測れない** — `severity_inflated` 比率は累計で読むと施策前サンプルに薄められ、上流ガードが効いたかどうかが判定できなくなる（issue #123 A）。日付では切らない（配布ラグ）
  - **型の語彙が同じでも版を上げる**（v2.90.0 / #150）。3 は 2 とキー（`base_derived` / `misread` / `overstated_impact` / `miscategorized` / `unknown`）が同一なので**層を跨いで足し合わせたくなる**が、`miscategorized` の判別条件そのものを変えているため**同じキーの意味が違う**。プロンプトの手順追加はゲート変更ではないと読んで版を据え置き、後から差分を切り出せなくなったのが #123 A の失敗（同じ節の `## 16` 冒頭「ゲートを動かす変更には必ず版マーカーを足す」）。**語彙の同一性は合算してよい根拠にならない**

**`meta_reviewer`** — meta-reviewer ラウンドの実行記録（GitHub issue #121）。**帯連動ゲート（旧版で、小さい帯でも meta を削らないとした判断）を再評価するための計測**で、サンプルが無いうちは判断しない決まり。これが無いと価値率を出せず、いつまでも判断できない:

- `fired`: meta-reviewer agent が実際に起動したか（bool）
- `skip_reason`: `fired=false` のときの理由。`"effort"`（high 以下。**旧版のみ**）/ `"config"`（`enable_meta_reviewer: false`）/ `"no-high-severity"`（**起動条件の severity 側を満たさない**。`gate_schema: 3` では「BLOCKER / CRITICAL 不在**かつ**報告見込み MAJOR が 3 件未満」、`gate_schema: 4` では「BLOCKER / CRITICAL が 0 件」を指す）/ `"size-tier"`（`small` 帯かつ BLOCKER 不在 / v2.60.0〜。**旧版のみ**）/ `"emergency"` / `"scope"` / `"builtin"`（self-review と review。この層は無い / GitHub issue #691・#712）。`fired=true` なら `null`。`effort` と `size-tier` は `gate_schema` 4 以降の回は出さない（出したら `payload:meta_reviewer.skip_reason.retired` / 2026-12-10 決定 / #655）
- `gate_schema`: **起動ゲートの版**（`recall_skeptic.gate_schema` と同じ流儀 / v2.60.0〜）。**`publish-review-event.sh` が注入する**（1 = 帯非連動＝ effort と高 severity だけで決まる v2.59.x 以前 / 2 = `size_tier: small` かつ BLOCKER 不在でスキップする v2.60.0〜v2.61.x / 3 = MAJOR 3 件以上でも起動する v2.62.0 以降 / 4 = BLOCKER / CRITICAL が 1 件以上でだけ起動し、effort・MAJOR 3 件の経路・small 帯の除外を外した版 = 2026-12-10 決定 / #655）。**これが無いとロールバック条件のクエリが旧版のサンプルを混ぜてしまう** — 版ごとに `fired` の分母も `skip_reason` の意味も違う。日付では切らない（配布ラグ）
- `findings_added`: **meta 単独由来**（`[meta]` タグ）の指摘のうち報告マトリクスを通過した件数。定義・計測点は `recall_skeptic.findings_added` と同一（**初回レポート本文のタグ付き指摘を数える**。記憶から再構成しない。精査で取り下げた分は減算しない）
- **由来タグ `[meta]` はレポート契約の一部**（`recall_skeptic` の `[recall-skeptic]` と同じ扱い）。タグを落とすと publish 時点で由来を再構成できず `findings_added` が系統的に 0 へ潰れる
- **`findings_added` は meta の価値を捉えきらない**（フィールド設計時に認識済みの非対称）。meta は「単独起動されなかった観点を自分で当たって『指摘なし』と閉じる」という**指摘以外の価値**も出すが、それはこのフィールドに現れない。**価値率が低くても即座に撤去判断をしない** — 撤去を検討する段では、レポート本文で「閉じた観点」の有無も併せて読む
- **v2.60.0 の帯連動ゲートは「撤去」ではなく「帯限定の縮小」**（`small` 帯かつ BLOCKER 不在のみスキップ / `medium`・`large` と BLOCKER 有りは従来どおり起動）。上の非対称を踏まえ、**指摘以外の価値が最も薄い帯に限って**止めている。**判断根拠は n=1 でこのリポジトリの通常の基準（`## 8.5` の skeptic は昇格を n=8 で判断しロールバック判定は n=15、`## 9` の反証縮小は n=19）を下回る** — ロールバック条件と経緯の正本は `design-notes/triage-rationale.md`

**`recall_skeptic`** — 冷や読み skeptic の実行記録。起動ゲート（2026-12-10 決定 / #655 以降は surface 起点）の昇格・ロールバックと撤去の判断（design-notes/triage-dynamic-gates.md `## 8.5`）の計測データ:

- `surface`: high-risk surface 判定の結果（bool）。**skeptic が userConfig などでスキップされた場合も（旧版は effort も）、正規表現部分の判定だけは payload 構築時に必ず実施して記録する** — 「surface=true なのに effort ゲートで走らなかった頻度」が旧版の昇格判断の核心メトリクスだった。`gate_schema` 5 以降は surface が起動条件そのもの
- `fired`: skeptic agent が実際に起動したか（bool）
- `skip_reason`: `fired=false` のときの理由。**`fired=false` なら必ずどれか 1 つを入れる（`null` にしない）**。条件→値の対応は次のとおりで、上から評価して最初に当たった値を採る:
  - self-review（GitHub issue #691 以降）と review（#712 以降）→ **`"builtin"`**（中核は組み込みの `/code-review` で、この層は無い。surface を問わない）
  - `surface=false`（high-risk surface を含まない）→ **`"no-surface"`**。**レポートの「非該当（surface なし）」がこの payload 値**。「skip ではない」と読んで `null` を入れると `payload:recall_skeptic.skip_reason` gap に落ちる（実測 9 件・すべて self-review / GitHub issue #222）ので、surface が false でも理由フィールドは `no-surface` で埋める。**書き忘れた回は publish が `surface=false` から `no-surface` を導出して入れる**（v2.119.2）。**gap は残す** — 「gap あり かつ 値あり」が導出由来の印で、書き忘れ率は引き続き測れる。`surface=true` の回と `surface` 自体が無い回は導出しない（下の値を判別できない）。申告済みの値は書き換えない
  - `surface=true` だが起動ゲートで落ちた → 落とした条件の値。`"effort"`（effort が low/medium/high。`gate_schema` 2 の回は low/medium。**旧版のみ** — `gate_schema` 5 以降の回は出さない。出したら `payload:recall_skeptic.skip_reason.retired` / 2026-12-10 決定 / #655）/ `"config"`（userConfig `enable_recall_skeptic=false`）/ `"emergency"`（`--emergency`）/ `"scope"`（self-review の `--focus`/`--exclude` 指定。`--exclude md-polish` 単独は含まない）
  - `fired=true`（起動した）→ `null`
  - **例外（`gate_schema` 4 以降 / #638）**: self-review の `--since` と `--rereview` の回は surface の値を問わず起動するので、`surface=false` でも `fired=true`・`skip_reason=null` になる。この回で起動しなかった理由は `config` か `scope` だけで、`surface=false` でも上の `no-surface` ではなくそちらを入れる。ただし delta が空で前回の対象も無い回は agent を 1 体も起動しないので `no-surface` を入れる。publish は、この回の書き忘れを `no-surface` で補わない
- `launch`: **起動経路の自己申告**（v2.113.0 / GitHub issue #216）。`"rider"` = reviewer 一括発行に相乗り（GitHub issue #691・#712 より前の review Step 5 / self-review Step 4）/ `"fallback"` = reviewer の `[surface:high-risk]` フラグ由来で reviewer 完了後に単独起動（design-notes/triage-dynamic-gates.md `## 8.5` の例外経路）。`fired=false` なら `null`。**期待 wave 本数の skeptic 控除はこの値だけで決める**（`fallback` のときだけ 1 本。位置は見ない）。無いと `payload:recall_skeptic.launch` gap が立ち、集計は位置ヒューリスティック（`lib/wave_expect.py` の `skeptic_tail_solo`）に落ちる — 同じ層構成でも反証 wave の体数で判定が反転する暫定措置（実測 `[3,1,3]` は違反 / `[4,11,4,1]` は控除）。語彙外は publish が落とす（`skip_reason` と同型）。**違反の自覚と無関係な事実なので自己申告してよい** — wave 本数の自己申告を退けた理由（破った自覚があれば最初から破らない）がここには当たらない（design-notes/orchestration-rationale.md）
- `gate_schema`: **起動ゲートの版**（GitHub issue #115）。**`publish-review-event.sh` が注入する**（2 = high 起点に昇格した v2.52.0 以降 / 3 = xhigh/max 起点に戻した v2.136.0 以降 / #264 / 4 = 再レビューの回（`invocation.rereview`）と delta の回は effort・surface を問わず起動する v2.176.0 以降 / #638 / 5 = 起動が実行時 effort に依らず、high-risk surface を含む回だけで起動する（`--since` / `--rereview` は surface を問わない）版 = 2026-12-10 決定 / #655。#264 のロールバック条件はこの版の母集団に掛け直し、retro は 5 以上だけで価値率を判定する）。`attribution_schema` が由来タグの版であるのに対し、こちらは**どの起動条件の構成だったか**を識別する。**これが無いと `## 8.5` の監視クエリ①（「`gate_schema` 3 以上では、初回の diff 全体の回に high の起動が 0 件のはず」）が high 起点の時期の残骸を拾い続け、永久に偽の「信号あり」を返す** — 実装バグが起きても検知できない。日付では切れない（配布ラグで未更新マシンは旧ゲートで publish し続ける）
- `attribution_schema`: 由来帰属の規約バージョン。**`publish-review-event.sh` が注入する**（2 = 由来タグがレポート書式に規定され dedup のタグ生存も定義された版 = 2.35.1 以降）。schema 1 相当の旧サンプルは `findings_added` が記憶依存で系統的に 0 へ潰れており判断に使えないため下流はこれで濾す。**日付では切れない**（配布ラグで未更新マシンは修正日以降も schema 1 を publish する）
- `findings_added`: **skeptic 単独由来**（`[recall-skeptic]` タグ）の指摘のうち報告マトリクスを通過した件数。**レポート「動的ラウンド」行の `実行（N 件追加）` の N と同値**（N はヘッダに置かれるが**本文確定後に数えてヘッダへ反映する**。二重管理にしない）。**価値率の分子はこれのみ**
- `findings_overlap`: **重複 survivor**（`[recall-skeptic:dup]` タグ）の件数。独立到達の記録としては残すが、盲点でなかった事例なので**価値率には算入しない**（混ぜると重複が常態のため価値率が 100% に張り付き、縮小分岐が原理的に発火しなくなる）
- 両フィールドとも **初回レポート本文のタグ付き指摘を数えて求める**（skeptic フェーズの記憶から再構成しない。publish は遠く、間に精査・解説・ドラフト生成が挟まるため記憶依存にすると系統的に 0 へ潰れる）。**計測点は報告マトリクス通過時点（精査の前）**であり、精査後の調整レポートではない。**精査で取り下げた分は減算しない**（「報告に値する指摘を出せたか」を測るフィールドで、必要性で落ちたかは別軸）

## 17. トークン消費の計測（改修の前後比較 / v2.48.0）

トークンは **transcript から事後に集計する**（各アシスタントメッセージの `usage` が正本）:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/measure-tokens.sh"            # 現リポジトリの最新セッション
bash "${CLAUDE_PLUGIN_ROOT}/scripts/measure-tokens.sh" --list     # セッション候補
bash "${CLAUDE_PLUGIN_ROOT}/scripts/measure-tokens.sh" --since 2026-08-06T10:00  # 時刻で絞る
bash "${CLAUDE_PLUGIN_ROOT}/scripts/measure-tokens.sh" --agents-until 2026-08-06T11:00  # sub 側だけその時刻より前に絞る（main には掛けない。publish は `mark ext` の時刻を渡す / #607）
bash "${CLAUDE_PLUGIN_ROOT}/scripts/measure-tokens.sh" --json     # 機械可読（publish が使う）
```

> **review の粗い値は payload に自動で載る**（v2.65.0 / issue #126）。「skill 実行中に自分の消費量を観測できない」という制約は **publish 時点（レポート出力後 ＝ transcript 確定後）には当たらない**ため、`publish-review-event.sh` が `--json --since <t0>` で呼んで `tokens` フィールドに入れ、`## 18` の retro がトレンドを出す。**v2.70.0 からは self-review にも載る**（GitHub issue #143）。旧版は「self-review は publish の後に Step 7 の修正作業が続く」として除外していたが、`measure-tokens.sh` は**publish 時点の transcript を読む**ので `t0 → publish` は閉じている。窓に修正作業が混ざるのは**遅れて publish した回だけ**で、そこは `window: "since-t0-late"` で区別する（集計側は `since-t0` だけを使う契約なので自動的に外れる）。**本節の手動実行が要るのは** ①取り込み内訳を見たいとき ②特定セッションを指定したいとき ③発行パターンだけを確認したいとき。契約は `## 16` の `tokens` / `dispatch`。

> **worktree 内から実行しても引数なしで通る**（GitHub issue #112）。transcript の slug はセッションを**開始した**ディレクトリ由来なので、review 経路（Step 0 で必ず `EnterWorktree`）では cwd 側の slug にメインループの transcript が存在しない。スクリプトは **cwd 側とメインリポジトリ側（`--git-common-dir` 由来）の両方**を候補にして最新の `.jsonl` を採るので、review 後にそのまま実行してよい。dev-workflow の作業用 worktree 内で開始したセッション（transcript が cwd 側にある逆パターン）も同じ仕組みで拾える。**どちらの候補にも無いときは `--session <絶対パス>`** を使う（`--list` が探索したディレクトリを表示する）。**この推定は並行セッションがあると外れる**（同じ slug で新しい方の別セッションを採る）。publish は推定を使わず `CLAUDE_CODE_SESSION_ID` から引いた transcript を `--session` で渡す（v2.130.6 / #246）。手動実行でも自分のセッションを確実に測るなら同じく `--session` を渡す。

Claude Code の transcript（`~/.claude/projects/<slug>/*.jsonl`）は各アシスタントメッセージに `usage` を持ち、`isSidechain` でメインループとサブエージェントを分離できる。スクリプトはこれを `main` / `sub` に分けて集計する。

| 指標 | 意味 | 何の効果が出るか |
|---|---|---|
| `main.output` | オーケストレーターが**書いた**量 | プロンプト複製（**単価が最も高い**。パス渡し化の効果はここ）。**分冊・遅延読み込み以外の削減はまずこれで見る** |
| `main.cache_write` | オーケストレーターが**新規に読んだ**量 | 参照 doc の読み込み **+ agent 出力の取り込み**（下記の交絡に注意） |
| **取り込み内訳** | main の `tool_result` を経由別に分解した**文字数** | `main.cache_write` の内訳。Agent 経由の占有を見てから `cache_write` を読む |
| `sub.*` | サブエージェント側 | 体数・1 体あたりの探索量 |
| `cache_read` | 再利用ぶん（往復回数 × その時点の文脈量） | **単価は低いが重み付けコストでは最大の項**（`output×5 / cache_write×1.25 / cache_read×0.1` で 45% / `design-notes/pending-optimizations.md ## 計測の基準値`。45% は旧算法＝行ごとの重複計上込みで、Opus 5 期の単価比での値）。**総量の絶対値だけで前後比較しない**（往復数と体数の両方で動くため）。比べるなら `## 16` の `sub_cache_read_k / sub_agents`（**1 体あたり**）を `effort` × `size_tier` で層別する（#156） |

> **`main.cache_write` で分冊・遅延読み込みの効果を判定してはならない**（GitHub issue #118）。**参照 doc の読み込みと agent 出力の取り込みが同じバケツに入る**ため、fleet が大きい review では後者が支配的になりうる。実測（agent 13 体）では `main.cache_write` が 1,501.9k だったが、この内訳は分離できていなかった。**分冊を進めても値が下がらない / 体数が増えると値が上がる**という交絡した数字で判断してしまう。
>
> `measure-tokens.sh` は**取り込み内訳**（`tool_result` の実体サイズを経由別に集計）を出すので、まず `Agent` の占有を見る。占有が高いサンプル同士の `cache_write` を比べても doc 側の差は読めない。
>
> **文字数はトークンではない**（換算係数が内容種別で変わる）。**経由別の比率**として読み、絶対値をトークンと混ぜない。
>
> 分冊の効果を単独で見たいときの確実な方法は次の 2 つ:
> - **`main.output` を一次指標にする** — パス渡し化（`orchestration-guide.md ## 3.5`）の効果は output 側に出るので、多くの場合これで足りる
> - **agent を起動しない経路で測る** — Phase 0 までで中断、または `skip-mode` のサンプルなら取り込みが混ざらない
>
> 「同じ PR / 同じ diff で比較する」だけでは交絡は消えない。**旧版の体数は規模キャップで変わる**（`triage-guide.md ## 7`。2026-12-10 決定 / #655 より前は effort でも変わった）ため、**#655 より前の回を混ぜた effort の A/B ではこの交絡が直接効く**。

- **比較は同じ PR / 同じ diff で行う**（規模が変われば当然変わる）。`size_tier` を揃えるのは `duration_fleet_min` と同じ流儀
- **`duration_*` と混ぜて 1 つの結論を出さない**。体数削減が確実に効くのはトークンであって壁時計ではない（triage-guide.md `## 7`「体数を壁時計のレバーとして扱わない」）
- transcript はセッション単位なので、**1 セッションで 1 レビューだけ回したときが最も読みやすい**。複数回した場合は `--since` で切る

## 18. 蓄積イベントの振り返り集計（publish の直後 / v2.62.0 / GitHub issue #123 E）

`triage-guide.md` / `design-notes/triage-dynamic-gates.md` には各層の**ロールバック条件・再監視の条件**が随所に書いてあるのに、**それを判定するための集計手段が無かった**。条件は比率と件数で決まる決定的な計算なので、LLM に毎回 jq を組ませずスクリプトへ閉じる。

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-retro.sh"              # publish 直後に毎回実行する
bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-retro.sh" --last 20    # 直近 N 件だけ
bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-retro.sh" --min-plugin-version <版>   # その版以上で publish された回だけ
bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-retro.sh" --json       # 機械可読
bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-retro.sh" --logs ~/Projects/*/.claude/events.jsonl   # 合算
bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-retro.sh" --logs ... --show-paths   # 母集団行に生のパスを出す（手元の調査用。公開先に貼らない）

# 合算するログの一覧を作る（**探索はスクリプトに入れない** — 範囲は利用者が決める / #160）
find ~ -maxdepth 6 -name events.jsonl -path '*/.claude/*' -not -path '*/node_modules/*' 2>/dev/null
```

**`--logs` は複数リポジトリの合算**（issue #160）。**シグナルのサンプル数下限は 1 リポジトリ単独では構造的に届かない**（skeptic は `fired >= 15`、meta は `fired >= 10`。実測ではマシン全体 91 件のうち 70 件が単一リポジトリに偏り、他は各 1〜6 件）。一方でプラグインの改善判断に使う指標は発火率・verdict 分布・歩留まりが中心で、**どのリポジトリで回したかに依存しない**ため合算が正しい母集団になる場面が多い。

- **探索はしない**（`--all-repos` のような暗黙の探索範囲を持たせない）。渡したファイルだけを見るので**どの母集団で判断したかが履歴に残る**
- **読めないパスは exit 2**（判定不能）。タイプミスを「サンプルが少ない」に化けさせない
- **重複は 2 段で落とす** — 同一ファイルの重複指定（glob の重なり）はパスの実体で、同一イベントが別ファイルにある場合（worktree へコピーされた `events.jsonl`・計測ストアとローカルの合算）は `(ts, plugin)` で（v2.132.1。計測ストアの union キーと同じ。以前は `ts` + `plugin` + payload 全体で、`pr` を落としたストアの行とローカルの生の行を別のイベントとして 2 回数えていた）。サニタイズ済みの行と生の行は生の側を採る。中身の食い違う行は片方だけを数え、WARN と母集団行・`sources_conflicting_duplicates` に件数を出す（採否の規則は `scripts/lib/event_dedup.py`）
- **出力は必ず「どのログから何件」を出す**（`--logs` の有無を問わず）。⚠️ シグナルの契約は母集団が言えて初めて成立するので、件数だけでは再現できない
- **素の実行（自動探索）では「このリポジトリのログのみ」と明示する**（v2.92.0 / #173）。読んだものだけを書くと**「これが全部」と読まれる**。実測ではプラグインを開発しているリポジトリが最も母数を持たず（素の実行 n=2 / `--logs` 合算 n=99）、出力が「サンプル待ち」で埋まったため**判定可能なデータがあるのに 2 セッション判断が先送りされた**。注記に**合算コマンドとパス一覧の作り方**を添える（毎セッション `find` を組み直していた / #150 本文・#160 本文・#173 本文で 3 回）。**閾値は置かない** — 「n が小さいときだけ」にすると下で黙る区間ができ、そこがまさに誤読の起きる帯になる。`--logs` 指定時は利用者が範囲を決めているので出さない。JSON では `sources_scope`（`this-repo` / `explicit`）
- **マシン間の合算は別問題**（`events.jsonl` は gitignored でマシンローカル / #141）。マシンをまたぐときは計測ストア（private リポジトリ `yuuki1036/review-metrics`。マシンごとに `events/<label>.jsonl`）の clone を `--logs` に渡す。**自分の見えている範囲を全体と誤認しない** — 実測で、別マシンから見た本リポジトリの `review:completed` が 2 件だったため「publish が落ちている」と読まれた回がある（同時点で開発機側には 30 件あった / #159）
- **計測ストアは語彙に無い値を落とす**（allowlist でサニタイズするため）。payload にキーを足す・観点（`references/prompts/{focus,explorer,specialist}/`）やフェーズ名・列挙値を足したら、計測ストアの `vocab/` にも足す。追随しないと同期のたびに黙って落ちる（実測: #296 の `invocation.rereview` と #261 の `layer-responsibility` が 10 日前後落ち、ストアから集計した値が判定に使えなかった）。落とした行には sanitizer が `sanitize_drops`（件数だけ。知らないキー `keys`・欠けた観点の知らない語 `coverage`・識別子の形の値 `values`）を残し、retro は直近 30 日にこの印を持つ回があれば ⚠️ に出す（`--json` では `store_drops`）。落とした値は `scripts/metrics-update.sh` の「語彙落ち」で特定する（手元に同じ `(ts, plugin)` の生の行があれば、落ちたキーと `other` になる前の値まで出す。値は手元表示のみ / GitHub issue #480）。語彙に足したら、**その回を publish したマシンで**計測ストアの `bin/sync --refresh` を回す（読み直せるのは生の `events.jsonl` がまだあるマシンだけ）。足し忘れは `validate_plugin_quality.py` の metrics-vocab 検査（`check_metrics_vocab_drift`）が warning で知らせる: `## 16` の表のキー（計測ストアが意図して落とす `DENY_KEYS` は除く）を `vocab/payload_keys.txt` と、観点名（上の 3 dir のファイル名）を `vocab/missing_coverage.txt` と、code-review 以外の skill / command 名を `vocab/string_values.txt` の `invocation.parent` と照らす。フェーズ名・列挙値と、`## 16` の表に載せずに publish に足したキーは照らさないので、表にはこれまでどおり先に記載する。計測ストアの clone（`REVIEW_METRICS_DIR`、既定は `~/.claude/review-metrics`）が無い環境では検査ごと飛ばすので、CI では走らない（手元では Stop hook と pre-commit にも出る。`machine-layer.sh` が errors の無い回も `[metrics-vocab]` の行だけを拾って検出に載せ、pre-commit は表示だけして commit を止めない / GitHub issue #478）
- **計測結果を引用するときは `集計` 行と `マシン / 版` 行を必ず含める**（v2.120.0）。retro は出力の先頭にこの 2 行を常に出す（`--json` では `provenance`。0 件の回も出す）。issue コメント・レポートに数字を貼るとき、**要約してこの 2 行を落とさない** — 実測で同じ issue への再集計が判定成立 51 件 / 42 件に割れ、どのマシンの retro で、どの版で publish された回を測ったかをコメントから復元できなかった（#220）。`machine_id` / `plugin_version` を持たない古いイベントは `未記録` に入る。**マシンは label で出る**（`machine_id` の節）ので、この 2 行はそのまま貼ってよい
- **母集団行（`--logs` のパス）は retro の表示のまま貼る**（v2.132.0）。retro はパスを `<repo sha=xxxxxxxx>/.claude/events.jsonl`（リポジトリのパスを HMAC に）・計測ストアは label のファイル名・`$HOME` は `~` で出す。`--show-paths` の出力（生のパス）と、合算用の `find` の結果は公開先に貼らない。**他リポジトリの実例は、リポジトリ名・PR 番号・ブランチ名・Linear ID を置き換える**（`リポジトリ A` / `PR #N` / `TEAM-123` のように）。事象はイベントの `ts` で参照する
- **打ち手の効果（回復）は `--min-plugin-version <版>` で版を絞って読む**（v2.121.0 / GitHub issue #210）。累計には打ち手より前の回が残り続けるので、率が閾値を切ることが構造的に難しい（実測: opus-4-8 の真の空振り 9/30。昔の 9 件が残る限り 20% 未満には 46 件以上要る）。**日付・直近 N 件では切らない** — 冒頭の層別の原則（配布ラグで未更新マシンが旧仕様のまま publish し続ける）と、#210 の判断（データに合わせて定義を動かして基準を通さない）に反するため。`plugin_version` を持たない回は除外し、除外件数を「集計」行と `provenance.filters` に出す。`--last` は版で絞った後に掛かる。真の空振り率の ⚠️ は、絞っていない集計では回復の読み方を添え、絞った集計では絞り込み条件を名乗る
- **報告 0 件率・🔁 付録の世代別の表は報告閾値でも割る**（v2.145.0 / GitHub issue #277）。`severity_threshold` が `MAJOR` でなく、既定のまま走った回（`severity_threshold_source: default`）でもない回は `<世代>（閾値 <値>）` の別の行に出す。**真の空振り率の ⚠️ は主層（MAJOR の回と、既定のまま走った回）だけで判定する**（累計も同じ回で組み直す。外した件数は ⚠️ に添える）。MINOR 閾値の回は 4 バケツがすべて閾値以上になり「閾値未満のみ」の空振りが構造的に起きないので、混ぜると doc だけの diff（#275 の後の旧版は自動で MINOR）が増えるだけで #210 の回復サインを満たしてしまう。値が無い回は主層に置く（#117 より前は既定の MAJOR で走っていた）。**既定の MINOR で走った回も主層に置く**（self-review は #297、review は #882 から。外すと、既定を変えた日から主層が空になる）。既定を変えた前後の率は同じ物差しではないので、⚠️ は打ち手の版（`review-retro.sh` の `REMEDIED_SINCE`。今は 2.202.0）以上の回だけで判定する。変更後だけの率は `review-retro.sh --min-plugin-version 2.202.0`、報告件数の前後の比較は `metrics-update` の `--split-version` で出す（この表は review と self-review を分けないので、review だけの変化は読めない）
- **🔁 付録の世代別の表は effort でも割る**（v2.148.0 / GitHub issue #284）。報告閾値が主層の回のうち、`effort` が `high` 未満の回は `<世代>（effort low/medium）` の別の行に出す。**真の空振り率の ⚠️ は high 以上の回だけで判定する**（累計も同じ回で組み直す。外した件数は閾値で外した件数と並べて ⚠️ に添える）。effort は reviewer の effort と動的層（反証・skeptic・meta・Round 2）の起動を決めるので、混ぜると**どの effort で回したかの構成だけで**率が動き、打ち手の効果と運用の変化を分けられない（実測: #210 の窓で high 1/11・medium 5/12。medium の割合が 4/11 から 8/12 に増えただけで 17% から 26% に戻った）。値が無い回は主層に置く（既定の effort は high）。反証の `gate_schema` が 3 以上の回（2026-12-10 決定 / #655 以降）は effort が構成を変えないので、effort を問わず主層に置く。主層でない閾値の回はもともと判定から外れているので effort ではそれ以上割らない。**#210 の回復サインは「主層の閾値・effort high 以上」の行で読む**。報告 0 件率の表は割らない（#210 の回復サインに使っていない）

**出力の読み方**（本ファイルの他節が正本である解釈をここに複製しない。以下は「どの節に戻るか」の対応表）:

| 出力 | 戻り先 |
|---|---|
| effort × size_tier の fleet / 体数、体数 vs fleet の相関 | triage-guide.md `## 7`（**体数を壁時計のレバーとして扱わない**）。**結論文は `r` と n で分岐する** — n < 10 は解釈しない / `|r| < 0.3` は上記主張を支持 / 0.3〜0.6 は effort の交絡を疑って帯別に見る / `|r|` 0.6 以上は表に「高い（既知 / #217）」と出るが**⚠️ には出さない**（v2.116.0 で再監視を終了 — 相関はあるが因果ではなく、規範の根拠は recall 側へ移した。層別キーは tier × 世代）。**低いことも高いことも、それ単独では打ち手にならない**（#217） |
| 区間の中央値（triage / explore / fleet / synthesis / closing） | `## 14`（synthesis が支配的ならメイン側、そうでなければ wave 側） |
| synthesis の支配率（分布・世代別・支配的だった回の列挙） | `## 14`（30% 以上を支配的とみなす根拠と打ち手の出し分け / #218）。**⚠️ が鳴った層の打ち手はメイン側**で、体数削減ではない |
| pre_adjust → 報告の歩留まり | `## 16` の `pre_adjust_counts`（**schema 2 同士・同一 `severity_threshold` でのみ比較**） |
| 反証 verdict 分布（`calibration_schema` 層別） | design-notes/triage-dynamic-gates.md `## 9` / `${CLAUDE_PLUGIN_ROOT}/references/prompts/reviewer-common.md`「降格される典型パターン」 |
| 動的層の発火率と skip 理由 | 同 `## 8`（meta）/ `## 8.5`（skeptic）/ `## 9`（反証のゲート幅） |
| トークン（main.output / sub.output / 体数との相関） | `## 17` と triage-guide.md `## 7`（**体数が効くのはこちら側**。壁時計の結論と混ぜない） |
| 1 体あたり cache_read（effort × size_tier） | `## 16` の `sub_cache_read_k` と `design-notes/pending-optimizations.md ## 計測の基準値`（旧基準 1 体 5,039k は重複計上込みで `tokens.schema` 3 と比べられない / #156） |
| 発行パターン（batched / layered / serial） | `## 16` の `dispatch` と orchestration-guide.md `## 0`（判定単位は wave / #149） |
| 最大ギャップの内訳（agent 実行 / オーケストレーター） | `## 16` の `dispatch` と issue #153（**打ち手の提示は n >= 5 から**） |
| 計測の健全性（欠測内訳） | `## 14` の打点規約 |
| self-review の回し直し（回数・上限に達した回・直した行が次の回の見直しに数えられなかった回） | `## 16` の `rerun` と `prior-fixes-guide.md` の 5 節（GitHub issue #643） |
| 区間・トークン・報告件数を世代 × effort × 規模 × delta / full で割った表（`metrics-update.sh`。retro はこの切り方をしない） | `## 15`（ベースラインの取り直しと、節の先頭の `METRICS-BASELINE` の印による更新条件 / GitHub issue #480） |
| 前回の記録以降の層・層どうしの食い違い（`metrics-update.sh`） | metrics-update の Step 6（改善の仮説 / GitHub issue #644） |

**⚠️ シグナル行が出たときだけ行動する。** 各シグナルは対応するロールバック条件・再監視条件のトリガーで、閾値とサンプル数下限はスクリプト側に埋めてある（例: skeptic 価値率は `fired >= 15` かつ 25% 未満、meta は `fired >= 10` かつ 20% 未満）。**シグナルが出ていない指標を眺めて打ち手を決めない** — 「サンプルが無いうちは判断しない」（triage-guide.md `## 7`）を集計側でも守るための設計。

> **下限は世代の層ごとに適用する**（v2.109.0 / GitHub issue #209）。母集団の違う層を平均すると崩れている層が薄まって鳴らない（実測: 反証レイヤーの不発が opus-4-8 で 78% あったのに、累計 43% では閾値の 50 に届かなかった）。**閾値を超えた層が 1 つも無ければ累計で評価し、その旨を行に添える** — どの層も下限に届かない期間は珍しくなく、層別だけにすると**いま鳴っている行が消えて「該当なし」と読まれる**。分岐を「判定できた層の有無」で切らないこと（判定できた層が健全なだけのとき、下限未満の層が崩れていても行が 1 本も出なくなる）。下限に届かないが閾値を超えている層は ⚠️ ではなく「計測の健全性」に**判定の保留**として出す（⚠️ に出すと「行動する根拠がある」という意味が壊れる）。保留行には**あと何件で判定可能か**（下限 − 層の分母）を添え、`--json` の `pending` にも全層を出す（v2.123.0 / GitHub issue #230。版で絞った窓では保留が主要な出力になり、件数が無いと読み直す時期が決まらない）。
>
> **層別の ⚠️ は、窓の中に回が入った層だけで判定する**（v2.156.4 / GitHub issue #302）。窓は母集団の最新の回から 30 日（`LAYER_LIVE_DAYS`。壁時計から数えると、古いログだけを読む集計で全層が過去になる。古さを母集団の最新と比べるのは #251 と同じ）。窓の中に回の無い層はもう増えないので率が下がらず、閾値を超えたまま鳴り続ける（実測: 素の集計の ⚠️ 5 件中 4 件が、使っていない世代の層と決定済みの信号だった）。下限に達して条件に当たっている過去の層は、「計測の健全性」に「過去の層: <信号> の <層>（最後の回 MM-DD・分子/分母）」と 1 行で出す。**累計も窓の中の層だけで組み直す**（組み直さないと、過去の層の値で累計が鳴り続ける）。下限未満の過去の層は保留にも入れない（「あと N 件で判定可能」が成り立たない）。反証 verdict の uncertain / refuted も同じ窓で扱う。**決定済みの信号は ⚠️ から外し、表に注記する** — severity_inflated は #221 で「何もしない」と決めたので ⚠️ に出さず、表は xhigh で回した回の較正を見る用途で残す（⚠️ には戻さない。#221 の再開条件は medium の本文で MAJOR の誇張が問題になったときで、retro では測れない）。外した件数は ⚠️ の後に「⚠️ から外した: 過去の層 N 件 / 決定済み M 件」と 1 行で出し、`--json` の `signals_excluded` に層ごとに出す（黙って消すと「該当なし」と読まれる）
>
> **真の空振り率**（v2.112.0 / GitHub issue #214）: `appendix` を持つ回のうち **報告 0 件かつ付録推奨 0** の割合（#168 の「付録に救われた回は空振りではない」を差し引いた値）。#210 の判定基準「20% 未満で回復」の片方で、世代で層別して ⚠️ に載せる（下限 10）。`報告 0 件率` は付録に救われた回を含む粗い代理、こちらが本命。**内訳を「検出 0」と「検出はあったが全部閾値未満」に割って表と ⚠️ の両方に出す**（v2.117.0 / GitHub issue #210）— 打ち手が違うため。前者は reviewer が何も見つけていない（recall の問題）、後者は見つけたものが `## below-threshold` に件数だけ返り報告にも付録にも出ない（閾値と付録の方針の問題。付録の対象は「reviewer が列挙した指摘」だけという契約 / scoring-guide.md）。`pre_adjust_counts` を持たない回・語彙違反の回は `unknown` に置く（0 に丸めると「検出が無かった」に化ける）。**実測 opus-4-8 n=21: 真の空振り 9 件のうち検出 0 は 2 件だけ**。**率そのものは絞らない**（報告 0 かつ推奨 0 は「何も返ってこなかった」割合で利用者の体感そのもの）。**内訳で分岐するのは ⚠️ の処方の側**: 検出 0 が主なら実行世代、閾値未満のみが主なら閾値と付録の方針、同数・判定不能なら絞らず両方を出す。**⚠️ は打ち手（MINOR 既定。self-review は #297、review は #882）がそろった 2.202.0 以上の回だけで判定する**（v2.162.2 / GitHub issue #324。#882 より前は 2.158.0 以上）— 累計には打ち手より前の回が残り続け、直った後も率が閾値を切るまで鳴り続けた（実測: 2.158.0 以降の主層 1/18 = 6% に対し、累計 22/99 = 22%）。版の無い回は打ち手より前に置く（`--min-plugin-version` と同じ）。表は累計のまま残し、その版以降で下限に届かない間は保留に出す。累計なら鳴るが打ち手以後では鳴らない信号は「⚠️ から外した」の行に「打ち手済み N 件」として数え、`--json` の `signals_excluded.remedied` に出す。信号と版の対応は `review-retro.sh` の `REMEDIED_SINCE`

- **人間向けレポートに毎回出す**のは、集計が「気が向いたときにやる作業」に落ちると条件判定が永久に走らないため（本 issue の発端がまさにそれ）。出力は 40 行程度で、レビュー本体のレポートより後に置く
- **publish の後に実行する**（自分の回を集計に含めるため）。失敗してもレビューは成功扱い（best-effort）

## 18.1. 後付け計測（`review-backfill.sh` / v2.83.0 / GitHub issue #153・#156）

計測フィールドは**追加された版以降の回にしか載らない**ので、判断に必要なサンプルは待つしかなかった。ただし agent transcript は残っているので、**窓を復元できる回に限り**事後に同じ値を算出できる。`scripts/review-backfill.sh` がそれを行う（実測: #153 は n=1 から n=6 になり Phase 2 の判定下限を満たし、#156 は n=2 から n=7 になった）。

- 窓は publish 済み payload の `duration_min` / `duration_triage_min` / `duration_fleet_min` から `[t0, t2]` を逆算する。**分オーダーの誤差が乗る**ので、境界に近い判定（打点補完の可否など）には使えない
- **値そのものは推定ではない** — `measure-tokens.sh` が読む agent transcript の実測時刻で、`## 16` の `dispatch` と同じ経路
- **窓が汚れる回は捨てる**（誤値より欠測）。除外は 3 経路: ①区間欠測で窓を作れない ②窓の外にも同セッションの agent がある（`--since` に上限が無いため別レビューが末尾に入る）③`max_inter_wave_sec` が 2 時間を超える（窓が別レビューを丸ごと内包している）。**除外は理由ごとに件数を出す** — 母数を言えないと「⚠️ が出たときだけ行動する」契約が成立しない
- **`agents` の突合式は `publish-review-event.sh` の `declared` と同一にする**（allow-list の 5 キー + `recall_skeptic` / `meta_reviewer` / `md_polish` の `fired`）。deny-list で書くと契約外のキー（実データに `skeptic` の例がある）を足してしまい、#154 が検知したい信号と同じ形のノイズになる

**後付け値を publish しない / `review-retro.sh` に混ぜない。** retro は publish 時点の計測を集計する道具で、精度の違う値を混ぜると層別が読めなくなる。本スクリプトは「判断のためにサンプルを増やしたいとき」に**手で**回す。**doc の実測ベースライン（`## 15`）に載せるときは出典欄に後付けである旨を書く。**

## 19. 直近レビューとの重複検出（review Step 2.4 / v2.62.0 / GitHub issue #123 D）

`--focus` / `--exclude` は**同一 skill 内**の重複しか防げない。実測では self-review と PR レビューが同一 diff を 2 回舐め、互いを知らないまま同じ 3 件に独立到達していた。skill をまたぐ重複は仕組みで拾えていなかったので、publish 済みの計測イベントを突合キーにする。

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/detect-recent-review.sh" [--diff <実パス>] [--pr N] [--window-hours 24] [--skill <plugin>]
```

**突合キーは強弱 2 本ある**（算出の正本は `scripts/lib/review-paths.sh` の `review_diff_keys`、payload 契約は `## 16`）:

| キー | 一致する範囲 | 読み方 |
|---|---|---|
| `diff_digest`（強） | **同一 skill の再実行のみ** | 「同一 diff」と断定してよい |
| `diff_files`（弱） | **skill を跨いでも一致する** | 「重複の疑い」どまり。**別内容の変更でも一致しうる** |

- **強いキーだけでは skill 跨ぎを拾えない。** review は `gh pr diff`、self-review は `git diff BASE..HEAD` + `--cached` + unstaged の**3 本連結**で diff を作るので、同じ変更でもバイト列が違う（実測で確認済み。`## 16` の `diff_digest` 行）。**動機となったシナリオそのものが強いキーの外にある**ため、弱いキーを併設した
- **同じ skill の「ファイル集合のみ」一致は出さない**（`--skill <呼び出し元の plugin>`）。同じ skill は diff を同じ作り方で作るので、digest が違えば中身が変わっている — 読み合わせ・修正の後の回し直しで毎回確認が出ていたのを止めた（利用者の要望は「直近かどうかより、中身が同じかどうか」）。commit や `git add` で 3 本連結の並びだけ変わった回もここで黙るが、聞かずにもう 1 回レビューするだけで見落としにはならない。review-guide は self-review 後の変更の有無をこの行で読むので `--skill` を渡さない
- **判定材料は前回の payload だけ**で、指摘本文は読まない（**前回の結論に引きずられないため**。独立性は反証レイヤー / skeptic と同じ理由で守る）
- **出力が空なら何も報告しない**（no-op を報告させない）。`events.jsonl` が無い / `python3` が無い場合も silent に抜ける。**ただし `--diff` を明示指定して不在だった場合だけは stderr に WARN する** — それは caller のバグであって「重複が無い」ではない
- **`--diff` は省略してよい**（省略時は `review_path diff` を自力導出する。`triage-signals.sh` の既定出力先・publish の digest 算出元と同一関数なので、**省略した方が転記ずれの失敗モードが無い**）
- **突合キーを作れなかった回は `measurement_gaps` に `diff-digest` が立つ**（`## 16`）。「検出できなかった」を「重複が無かった」に潰さないための可視化
- `events.jsonl` の探索は publish 側（`--git-common-dir` の親）と `review_main_root`（`git worktree list`）の**両方**を候補にする。submodule / `--separate-git-dir` では両者が食い違い、片方しか見ないと「書けているのに読めない」で検出が silent に死ぬ。**パスは配列で持つこと**（空白区切り文字列 + 未クォート展開は、空白を含むリポジトリパスで同じ silent 死を招く。実測で再現済み）

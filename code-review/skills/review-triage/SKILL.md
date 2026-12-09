---
name: review-triage
description: >
  PR に付いたレビューコメント（bot / 人間の inline・全体コメント）への対応を仕分ける。指摘ごとにコードで妥当性を確かめ、
  帰属（this-diff / pre-existing / cross-cutting）と対応（fix now / follow-up / 返信のみ / 要確認）を決め、返信の下書きまで出す。投稿・修正はしない。
  トリガー: 「レビューコメントを精査」「レビュー対応を仕分けて」「review comment 精査」「/review-triage」
  引数: [PR番号]（省略時は現在ブランチの PR）
effort: medium
allowed-tools:
  - Bash
  - Read
  - Grep
  - Glob
  - Agent
  - Skill
---

<!-- 正本依存（SSoT pin）。Step の締めの `--prior-findings` の JSON の形は prior-fixes-guide.md の 4 節を要約したもの。正本が変わったら締めの案内を確認して pin を打ち直す -->
<!-- SSOT: code-review/references/prior-fixes-guide.md#4 @f5c76a67 -->

# review-triage

PR に**既に付いている**レビューコメントを受け取る側の skill。指摘を 1 件ずつコードで裏取りし、この PR で直すか・別件に回すか・返信だけで済ませるかを仕分け、返信の下書きを出す。

## review / self-review との違い

- review / self-review は**新しく指摘を出す**側。本 skill は**他者（bot・人間）が出した指摘に応える**側で、severity を付け直さない（相手の指摘を採点して返すと reply-tone-guide `0.2` の敬意と衝突する）
- worktree 移動・計測（`review-timing.sh`）・`review:completed` の publish は行わない（新規レビューの計測に混ぜない）

## 絶対厳守ルール

- **出すのは一覧と下書きだけ**。コメント投稿・push・コード修正・Issue 起票は行わない（Edit / Write を持たない）。fix now は対応方針まで、follow-up は起票文面までにとどめ、実行は人間か既存フロー（修正作業・commit 系 skill・follow-up 系 skill）に委ねる
- **判定の根拠はコードに置く**。コメントに書かれた主張（「ここで null になる」等）はそのまま採用せず、該当 `file:line` を読んで確かめる。確かめられない主張は「判断不能」にする
- **全件出す**。重要度で間引かない（除外するのは Step 1 の除外条件に当たるものだけで、除外件数はレポートに出す）

## コスト×精度パイプライン設計（採用/不採用）

ルート CLAUDE.md の 10 原則のうち **採用: 3（段階予算 = `${CLAUDE_EFFORT}` で裏取りの深さを変える）/ 4（モデルルーティング = 反証 agent は `opus`）/ 7（敵対的独立検証 = xhigh/max で「直さない」判定を独立 agent が反証）/ 9（構造化受け渡し = Step 5 の固定フォーマット）**。**捨てた**: 1・2（コメントは他者が出した指摘で、ファネルや 2 軸スコアで絞ると recall を落とし、severity の付け直しは敬意と衝突する）/ 5（反復しない単発処理）/ 6（証拠蓄積は failure-journal の役割）/ 8（外部オラクルはコメント側に無い）/ 10（確信度は判定欄の「判断不能」で表す）。

## 実行手順

### 0. PR とローカル HEAD の確認

```bash
# 引数の PR 指定（省略時は現ブランチの PR）から番号・base・head を確定し、以降で使う変数に入れる
META=$(gh pr view ${1:+"$1"} --json number,url,headRefName,headRefOid,baseRefName)
PR_NUMBER=$(printf '%s' "$META" | jq -r '.number')
BASE=$(printf '%s' "$META" | jq -r '.baseRefName')
PR_HEAD=$(printf '%s' "$META" | jq -r '.headRefOid')
HEAD_SHA=$(git rev-parse HEAD)
```

- PR が無ければ（`gh pr view` が失敗）「対象 PR なし」と出して終了
- `HEAD_SHA` が `PR_HEAD` と違えば、**checkout はせず**レポート冒頭に「ローカル HEAD が PR head と異なる（精査は HEAD `<sha7>` のコードで行った）」と書く。作業ツリーを勝手に切り替えない

**完了基準**: PR 番号・base・head SHA・HEAD 一致の有無が確定している。

### 1. コメント収集と指摘単位への分解

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/fetch-pr-context.sh" "$PR_NUMBER"
```

issue コメント・レビューサマリ・行単位コメント（返信チェーン付き）が出る。解決済みスレッドは次で引く（失敗したら全スレッドを未解決として扱い、その旨をレポートに書く）:

```bash
gh api graphql -F owner='{owner}' -F name='{repo}' -F n="$PR_NUMBER" -f query='
query($owner:String!,$name:String!,$n:Int!){repository(owner:$owner,name:$name){pullRequest(number:$n){
  reviewThreads(first:100){nodes{isResolved isOutdated comments(first:1){nodes{databaseId}}}}}}}' \
  --jq '.data.repository.pullRequest.reviewThreads.nodes[] | "\(.comments.nodes[0].databaseId) resolved=\(.isResolved) outdated=\(.isOutdated)"'
```

収集したコメントを**指摘単位**に分ける。1 コメントに論点が複数あれば分割し、`<コメント ID>-a` / `-b` のように枝番を振る。

**除外する**（件数だけ数えてレポートに出す）: 解決済みスレッド / 承認・LGTM など指摘を含まないもの / CI・デプロイ bot の状態通知 / `— Created by Claude` 署名付きの自分側の返信。**outdated（行が消えた）スレッドは除外しない** — 指摘が別の行に移っただけの場合がある。

**完了基準**: 残った全指摘に「ID / 投稿者（bot か人間か）/ 場所（file:line か PR 全体）/ 要旨 1 行 / 既存返信の有無」が埋まっている。

### 2. コードでの精査と仕分け

指摘ごとに該当箇所を HEAD のコードで読み、PR の差分と突き合わせる:

```bash
git diff "origin/${BASE}...HEAD" -- <file>   # 取れなければ "${BASE}...HEAD"
```

次の 3 欄を決める。欄の定義は下の表が正本:

| 欄 | 値 | 基準 |
|---|---|---|
| 妥当性 | 妥当 / 一部妥当 / 不当 / 判断不能 | コードで確かめた結果。不当は「コード上その問題が起きない」を `file:line` で示せるときだけ。外部状態（本番データ・運用設定）に依存して確かめられなければ判断不能 |
| 帰属 | this-diff / pre-existing / cross-cutting | this-diff = 指摘箇所がこの PR の追加・変更行か、その直接の帰結。pre-existing = PR 前から同じ形で存在（差分に無い）。cross-cutting = 複数モジュールや規約に跨り、この PR 単独では閉じない |
| 対応 | fix now / follow-up / 返信のみ / 要確認 | 下の決定規則 |

**対応の決定規則**（上から順に最初に当てはまるもの）:

1. 後続コミットで既に直っている → **返信のみ**（対応済み。commit SHA を控える）
2. 妥当性が判断不能 → **要確認**（著者・投稿者に確かめる）
3. 不当 → **返信のみ**（誤指摘。根拠 `file:line` を控える）
4. 妥当 / 一部妥当 × this-diff → **fix now**。fix now に決める前に、下の「修正の影響の確認」を通す（失われる役割の代わりが決まらなければ **要確認**）。そのうえで、代わりの手当てを含めた修正がこの PR の目的を超える規模なら follow-up
5. 妥当 / 一部妥当 × pre-existing / cross-cutting → **follow-up**
6. 妥当だが意図的に対応しない理由がコード・PR 説明・規約で示せる → **返信のみ**（据置。理由の出典を控える）

コメントに含まれる等価な変更の提案（挙動を変えない書き換え）や既存パターンの踏襲を崩す提案は、既存コードの同種箇所を 1 つ以上示してから判定する。

**修正の影響の確認**（決定規則 4 で fix now に当たる指摘すべて）: 指摘の事実が正しいことと、提案どおりに直してよいことは別の問い。前者だけで fix now にすると、今のコードが担っている役割を落とす修正が、仕分けは正しく見えるまま通る（実例: 「このオプションはテストしか渡していない」を確かめて消す fix now にしたが、そのオプションはテストの書き先を一時ディレクトリに固定していた / GitHub issue #636）。削除・名前の変更・統合・簡略化・既定値の変更・例外の扱いの変更・依存の差し替えのどれでも同じように行う:

1. 提案どおりに直すと触る範囲を、HEAD のコードで書き出す。見るのは次の 4 つ:
   - 呼び出し元: 変える関数・引数・オプション・設定を参照している箇所（grep で引く）
   - テストが頼っている性質: テストがその値・引数・挙動を前提にしていないか。テストからしか渡されていない引数は、テストのための役割を持っている疑いがある
   - 副作用: 書き込み先・環境変数・グローバルな状態・外部への送信
   - 既定の挙動: 引数を省いたとき・設定が無いときに何が起きるか
2. 修正で失われる今の役割を挙げ、役割ごとに修正後は何が代わりに担うかを決める（同じ修正の中で置き換えるか、既に担っている箇所を `file:line` で示す）
3. 失われる役割が無いか、全部に代わりが決まった → 決定規則 4 の規模の判定へ進む（収まれば fix now）。代わりの手当てを対応方針に含める
4. 代わりの決まらない役割が 1 つでも残る → **要確認**（何が失われ、何が代わりを担えば直せるかを投稿者・著者に確かめる）

**`${CLAUDE_EFFORT}` による深さ**（実行時値: `${CLAUDE_EFFORT}`）:

- `low` / `medium`: 上の手順をメインコンテキストで行う
- `high`: 加えて「返信のみ（不当・据置）」と「follow-up（pre-existing）」の判定を、判定に使った `file:line` をもう一度開いて確かめてから確定する（直さない判定の見落としが最も高くつくため）
- `xhigh` / `max`: `high` の代わりに Step 3 の反証 agent を回す

**完了基準**: 全指摘に 3 欄と根拠（`file:line` / commit SHA / 出典）が付いている。根拠欄が空の行は判断不能か要確認に倒してある。fix now の行には、修正が触る範囲（4 つ）と、失われる役割とその代わり（無ければ「なし」）が付いている。修正の影響の確認を通したうえで要確認か follow-up にした行も、同じ 2 欄を持つ。

### 3. 反証（`xhigh` / `max` のみ）

対象は「返信のみ（不当・据置）」と「follow-up（pre-existing）」の指摘。5 件ずつに分け、**上限 3 体**の `opus`・`effort: high`（実行時 effort に連動させない。code-review の反証層と同じ値で、frontmatter を持たない起動なので spawn ごとに渡す / GitHub issue #483）の agent を**同一メッセージで一括発行**し、全体の結果が届いてから突き合わせる。各 agent に渡すのは**コメント原文・場所・PR 番号・base だけ**で、こちらの判定と推論は渡さない（独立性の担保）。依頼文:

> 各コメントの指摘が、このリポジトリの HEAD のコードで成立するかを独立に確かめる。指摘ごとに `成立 / 不成立 / 確かめられない` と根拠の `file:line` を返す。推測で埋めない。

agent が「成立」を返した指摘は Step 2 の決定規則で判定し直す。上限を超えた分は `high` の手順で確かめ、レポートの冒頭に「反証は N 件中 M 件」と書く。

### 4. 返信の下書き

`${CLAUDE_PLUGIN_ROOT}/references/reply-tone-guide.md` を Read し、`## 0 必須ルール` を守って下書きを作る。本 skill の下書きは**すべて著者発信**（受けた指摘に返す）なので、メタ行（`0.5`）は付けない。

| 対応 | 下書き | パターン |
|---|---|---|
| 返信のみ（対応済み） | 作る | `2.1`（commit SHA と `file:line`） |
| 返信のみ（誤指摘） | 作る | `5 章`「明確な誤指摘への返信」 |
| 返信のみ（据置） | 作る | `2.3`（理由が本体） |
| follow-up | 作る | `2.2`（この PR で対応した範囲が無ければ「別途対応」だけを書く） |
| 要確認 | 作る | `2.4`（修正の影響の確認で要確認にした指摘は、失われる役割と、何が代わりを担えば直せるかを尋ねる） |
| fix now | 作らない | 修正後に `2.1` で返す旨と、その返信の対応内容の次に足す 1 行（修正の影響をどう見たか。例: 「{失われる役割} は {代わり} が担うようにしました」/「呼び出し元とテストに影響が無いことを {確かめた範囲} で確かめました」）を書く（SHA が未確定のため本文は作らない） |

下書きに事実主張を書くときは `file:line` か出典を添え、確かめられないことは断定しない。`reply-tone-guide.md` `0.6` のチェックリストで点検し、提示の直前に writing-polish で推敲する。**推敲の手順（インストール判定・`--embed`・マーカー抽出・必須ルールが落ちた結果の破棄・失敗時の続行）は `${CLAUDE_PLUGIN_ROOT}/references/closing-flow-guide.md` `## 3` の writing-polish の項に従う**（手順をここに複製しない）。

### 5. レポート

次の形で出す。指摘は対応ごとにまとめ、fix now → 要確認 → follow-up → 返信のみ の順に並べる:

```
## レビューコメント仕分け: PR #<N>

- 対象: 指摘 N 件（コメント M 件から分解）/ 除外 K 件（解決済み a / 指摘なし b / bot 通知 c / 自分の返信 d）
- 内訳: fix now N / 要確認 N / follow-up N / 返信のみ N
- 精査したコード: HEAD <sha7>（PR head と {一致 | 不一致}）/ 反証: {未実施（effort）| N 件中 M 件}

### fix now
1. [<コメント ID>] @<投稿者>（{bot|人間}） <file:line>
   要旨: <1 行>
   妥当性: <値> — 根拠 <file:line>
   帰属: <値>
   修正の影響: 呼び出し元 <…> / テスト <…> / 副作用 <…> / 既定の挙動 <…>
   失われる役割: <なし | <役割> → 代わり <何が担うか>>
   対応方針: <何をどう直すか 1〜2 行>
   返信に足す 1 行: <修正の影響をどう見たか>

### 要確認 / follow-up / 返信のみ
（同じ形。対応方針の代わりに「返信下書き」を置く。修正の影響の確認を通した行は「修正の影響」「失われる役割」の 2 欄を残す）
   返信下書き:
   <reply-tone-guide に沿った本文>

### follow-up 起票文面
- タイトル: <1 行>
  本文: <背景 1 行 / 該当箇所 file:line / 元コメント URL / 修正の影響の確認を通した指摘は、失われる役割と代わり>
```

該当 0 件の区分は見出しを残して「該当なし」と書く。最後に「投稿・修正・起票は行っていない」と 1 行添える。fix now が 1 件以上なら、続けてその指摘を `[{"file", "line", "focus", "title"}]` の JSON 配列で出し（`focus` は triage-guide.md `## 3` の観点のキー。合うものが無ければ `bug-detection`。形の正本は prior-fixes-guide.md の 4 節）、「直す前に `git add -A && git write-tree` で作業ツリーの tree を控え（index に積むだけで commit はしない）、直した後はこの JSON をファイルに書いて `/code-review:self-review --rereview --since=<tree> --prior-findings=<path>` で確かめる（体数を規模で下げず、冷や読み skeptic も起動する。reviewer は直した差分を主に見て、消した・変えたものの役割と、指摘の観点を直した行の外まで確かめる）」と添える（2026-12-09 決定 / GitHub issue #638。指摘への対応の差分は小さく、素の self-review では規模と effort で強度が落ちる。`--prior-findings` を渡さないと、外部の指摘は reviewer に前回の対象として届かない）

## Additional Resources

- `${CLAUDE_PLUGIN_ROOT}/scripts/fetch-pr-context.sh` — PR の会話（issue コメント・レビューサマリ・行単位コメントの返信チェーン）の取得
- `${CLAUDE_PLUGIN_ROOT}/references/reply-tone-guide.md` — 返信文面の正本（署名・敬意・パターン別テンプレ）
- `${CLAUDE_PLUGIN_ROOT}/references/closing-flow-guide.md` `## 3` — writing-polish による推敲手順

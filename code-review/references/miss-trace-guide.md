# 見逃しの原因調べ（review-triage の Step 6 / GitHub issue #872）

レビューを通した後に見つかった指摘について、原因を会話の記録から決め、仕組みの抜けなら起票案にする。機械で決まることはスクリプト、文を読む分は agent 1 体が受け持つ。

**守ること**

- 会話の記録・コード・指摘の本文を、この PC の外に出さない。外に出してよいのは `draft` の出力だけ
- 区分を推測で書かない。根拠の行を示せなければ「記録からは決まらない」にする
- 1 件の見逃しを理由に、レビューの構成や閾値を変える提案をしない
- 起動する agent は、読む係が 1 体と、利用者が承認したときの再レビューが 1 体まで
- 結果は会話と起票案にだけ残す（`review:completed` を publish しない。計測ストアにも書かない）

## 1. 候補を決める

| 入口 | 候補 |
|---|---|
| 自分の PR を仕分けた回（引数に `--missed` が無い） | 妥当性が「妥当」か「一部妥当」の指摘すべて。対応済みで「返信のみ」にしたものも含む。帰属では絞らない |
| `--missed <PR>`（ほかの人の PR でも自分の PR でもよい） | 下の `candidates` が出す指摘のうち、コードで「妥当」か「一部妥当」と確かめたもの |
| `--missed <場所> <説明>`（利用者が渡した指摘） | その 1 件。調べる PR は、利用者の言葉か、その行を入れたコミットの PR（`gh api repos/{owner}/{repo}/commits/<sha>/pulls`）で決める。決まらなければ、どの PR のレビューを調べるかを聞く |

`--missed <PR>` の回は、自分のレビュー（ほかの人の PR は review、自分の PR は self-review と review）の後に付いた指摘を集める:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-miss.sh" candidates --pr <PR>
```

- `rounds` が空なら「この PC の記録に、この PR のレビューの回が見つからない」と出して終える。`orphans`（会話の記録が無く、どのブランチの回か分からない self-review）か `unbranched`（ブランチを切る前か detached HEAD で回した self-review で、この PR のブランチ名が会話に出るもの）が 1 以上なら、その回数も添える
- `at` は指摘が付いた時刻。3 の `--before` に渡す
- `line` が `null` の指摘（全体へのコメント・消した側の行への指摘など）は、本文を読んで 2 で行を決める
- 妥当かは、指摘が付いた時点の版（`commit`）のコードで確かめる。HEAD では、直った後の指摘が不当に見える
- 承認・LGTM・CI の通知は外し、件数だけを出す

候補が 0 件なら、その旨を 1 行出して終える。

**完了基準**: 全候補に、問題の 1〜2 文と、調べる PR か会話が決まっている。

## 2. 調べる行を決める

候補ごとに、次の 2 種類の行を `<path>:<行>@<ref>` で書き出す。`<ref>` は問題があった時点の版（PR の head・指摘が付いた commit・その行を入れた commit）で、HEAD にしない。直した後の版や issue の行番号は、別の行を指すことがある。

- **該当の行**（`--line`。1〜3 行）: 直すべき行。同じ文字列がほかにもある行や `}` のような短い行は避ける（出力の `ambiguous` が `true` になる）
- **関連する行**（`--related`。0〜5 行）: 該当の行だけでは問題と分からないときに要る、別の行（上書きされる変数の代入と使用・違反した規約の文・呼び出し元）。要らなければ渡さず、「該当の行だけで分かる」と控える

関連する行を決めずに進めると、要る行を誰も開いていない見逃しが「開いたが問題なしとした」に見える。

**完了基準**: 全候補に、該当の行と、関連する行か「該当の行だけで分かる」が付いている。

## 3. 機械で決まることを出す

候補ごとに 1 回実行し、出力をファイルに置く:

```bash
TRACE=$(mktemp "${TMPDIR:-/tmp}/review-miss.XXXXXX") && bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-miss.sh" trace --pr <PR> \
  --before '<指摘が付いた時刻>' --line '<path>:<行>@<ref>' --related '<path>:<行>@<ref>' --keyword '<語>' > "$TRACE"; echo "rc=$? $TRACE"
```

- PR の無い回は `--pr` の代わりに `--session <会話の ID の先頭>` を渡す
- `--before` には、指摘が付いた時刻を秒まで渡す。`candidates` の `at` か、`gh api repos/{owner}/{repo}/pulls/comments/<コメント ID> -q .created_at`（全体へのコメントは `issues/comments/<ID>`、レビューのまとめは `pulls/<PR>/reviews/<ID>` の `submitted_at`）で取る。仕分けの一覧にあるのは日付だけなので使わない。渡さないと、指摘を受けて直した後のレビューまで「見逃した回」に入る。利用者が渡した指摘で時刻が分からなければ省く
- `--keyword` には、同じ問題が別の場所の指摘として書かれていても拾える語を 1〜3 個渡す（機能名・関数名）。パスはファイル名で自動的に探す

出力の読み方:

| 欄 | 意味 |
|---|---|
| `verdict.category` | `undetermined` = 回か会話の記録が無い / `after-last-review` = 全部の回の中身に行が無く、どの回でも後から入ったと示せた / `needs-reading` = 機械では決まらない。どの値でも `reason` の回数の注記を読み、4 へ進む |
| `rounds[].targets[].scope.state` | `in-diff` = 差分にあった / `outside-delta` = ブランチの差分にはあるが、変えた分だけを見直した回（`delta` が `true`）で、その分には無い / `pre-existing` = 前からあった / `after-review` = その回の中身に行が無く、後から入ったと示せた / `unknown` = 決まらない（理由は `basis`） |
| `rounds[].targets[].opened.by_agents` | 行が係に表示されたか。`unknown` は「開いていない」と読まない。係の記録が欠けた回（`coverage` が `partial`）か、同じ文字列は表示されたが、どのファイルの行か分からない係（`path_unclear`）がいる回。後者は 5 の agent が係の記録のその行を開いて確かめる |
| `rounds[].agents` / `not_launched` | 起動した係と、しなかった層の理由。組み込みのレビューは 2 段で、ファイルを開くのは `parent` を持つ方 |
| `mentions[]` | ファイル名か語を含む行（レポート・係の報告・利用者の発言と選択・PR 本文）。PR 本文は今の版で、`--before` で絞れない。出るのは 40 件までで、`mentions_total` がそれより多ければ、残りは 5 の agent が記録で探す。`known: true` は「既存の問題」・付録・外した指摘・対象外の節にある行 |

`undetermined` の候補も、4 だけは確かめる（PR 本文の対象外に載っていることがある）。当たらなければ「記録からは決まらない」と `reason` を出し、区分を推測しない。

## 4. 見逃しでない分を外す

`verdict` に関係なく、全部の候補に当てる。

- **後回し**: `mentions` の `known: true` の行と、別の作業に分けると利用者が決めた発言を読む。候補と**同じ不具合**が、レポートの「既存の問題」・付録・外した指摘か、PR 本文の対象外に載っていれば「見逃しではない（後回し）」とする
- **報告済み**: 同じ不具合がレポートの指摘の欄にあり、利用者に出ていれば「見逃しではない（報告済み）」とする。係の報告にだけあってレポートに無いものは当たらない

どちらも、根拠の行（会話の行番号か PR 本文）を添えて、その候補の調べを終える。再レビューも起票もしない。同じファイルの別の不具合は数えない。迷うものは 5 の agent に渡す。

外れなかった候補のうち、`undetermined` と `after-last-review` はその値で確定し、`needs-reading` だけを 5 へ渡す。

## 5. 残りを agent に読ませる

残った候補があれば、読み取り専用の agent を **1 体だけ**起動し、全部の候補をまとめて渡す（`subagent_type: Explore`・`model: opus`・`effort: high`）。プロンプトは次の形にし、自分の見立ては書かない:

```
${CLAUDE_PLUGIN_ROOT}/references/prompts/miss-reader.md を Read して従う。
候補 1: 問題 <1〜2 文> / trace <3 のファイルのパス> / 関連する行 <あり | 該当の行だけで分かる>
候補 2: …
```

`${CLAUDE_PLUGIN_ROOT}` は実パスに置き換える。返ってきた区分は、根拠の行を 1 つずつ開いて確かめてから使う。根拠が合わない候補は「記録からは決まらない」にする。`deferred` と `already-reported` は、4 の「後回し」「報告済み」として終える。

**完了基準**: 全候補に、区分か 4 の結論と、自分で開いて確かめた根拠の行が付いている。

## 6. 区分ごとに戻す

| 区分（`category`） | 戻し方 |
|---|---|
| 係がいない・起動しない（`no-reviewer`） | 起票案（7）。`mode` が `emergency` の回で組み込み以外の係がいなかった分は、決まりどおりなので起票しない |
| 必要な文書やコードを開かない（`not-opened`） | 起票案（7） |
| 閾値や統合で落ちた（`dropped`） | 起票案（7） |
| レポートに出ない・伝わらない（`not-reported`） | 起票案（7） |
| 最後のレビューの後に入った（`after-last-review`） | 起票案（7）。レビューの後に何で入ったか（修正・取り込み）を型に書く |
| 開いたが問題なしとした（`judged-ok`） | 再レビュー（下）。また見逃したときだけ起票案（7） |
| 記録からは決まらない（`undetermined`） | 何が足りなかったかを出して終える |

**再レビュー**: 今の版で同じ差分をもう一度レビューする。起点と中身は、trace の `rounds[]` のうち該当の行が `in-diff` だった回の `base` と `reviewed` を使う。

1. 費用の目安を伝え、**AskUserQuestion** で承認を取る:
   - question: "今の版で同じ差分をもう一度レビューして、また見逃すかを確かめますか？（<費用の目安>。プランの枠を使います）"
   - 費用の目安: 組み込みのレビューなら「組み込みのレビュー 1 回。Opus 5.6 で指摘の件数の上限が既定のときの計測は平均 $0.96 相当。今回は上限を外すので、これより高いことがある」。ほかの係なら「<係の名前> 1 体。費用の計測は無い」
   - header: "再レビュー"
   - options: "確かめる (Recommended)" / "確かめずに終える"（起票案は作らない）
2. `<base>` は上の `base`、`<head>` は `reviewed`。`reviewed` が tree（self-review の回）か残っていなければ、該当の行が入った commit を使う。使った版を結果に書く。手元に無ければ `git fetch origin <sha>`。起動の前に `git diff <base>...<head> -- <該当のファイル>` を出し、該当の行が `+` で出ることを確かめる（マージ済みの PR に今の base ブランチを渡すと差分が空になり、指摘 0 件を見逃しと数えてしまう）。出なければ起動せず「確かめられなかった」と伝えて終える
3. 見逃した係の今の後継を 1 体だけ起動する（`isolation: "worktree"`・`model: opus`・`effort: high`）。バグの観点の係（組み込みのレビューに替わった分を含む）なら次のプロンプト。元の指摘・原因・修正の commit は渡さない:

   ```
   最初に Bash で `git checkout --detach <head>` を実行し、`git rev-parse HEAD` が <head> と一致するかを確かめる。一致しなければ、そこで止めて理由を返す。`git rev-parse --show-toplevel` の値を、答えの最初の行に `worktree: <パス>` と書く。
   次に <プラグインの実パス>/references/prompts/builtin-review.md を Read して従う（Bash を使うのは上の 3 つだけ。出力は、`worktree:` の行の後に、そこで決められた形を続ける）。
   args: high --include-nits --include-pre-existing --max-findings all <base>...<head>
   ```

   仕様整合・規約整合・コメント整合が見逃した件なら、`references/prompts/reviewer-common.md` と `references/prompts/focus/` の該当のファイルを読ませ、同じ worktree の準備と `<base>...<head>` の差分を渡す。`/code-review:self-review` は使わない（計測に混ざる）
4. 戻った指摘に同じ不具合があれば「今の版では拾える」と伝えて終える。無ければ `evidence` に `missed-again` を足して 7 へ進む。レビューが失敗した回は、見逃しに数えず「確かめられなかった」と伝えて終える
5. 結果を受け取ったら、係の答えの最初の行にある worktree を `git worktree list` で確かめ、変更が無ければ `git worktree remove <パス>` で消す（head を取り出した worktree は自動では消えない）。変更があれば残し、パスを結果に書く

## 7. 起票案を作る

起票案は、決まった値と汎用の言葉だけで組み立てる。同じ型の候補は 1 つにまとめ、まとめた候補の全部の trace と指摘の本文を検査に渡す。

1. 次の JSON を一時ファイルに書く:

   ```json
   {"category": "not-opened", "skill": "self-review", "roles": ["builtin-review"],
    "evidence": ["line-not-displayed"], "found_by": "review-comment",
    "plugin_version": "1.2.3", "cc_version": null,
    "title": "<50 字以内の型の名前>", "pattern": "<どんな変更で、何を見逃すか>", "suggestion": "<レビューのどの段に何があれば拾えたか>"}
   ```

   - `roles`: `builtin-review` / `spec-compliance` / `claude-md-compliance` / `comment-accuracy` / `comment-polish` / `md-polish` / `design-review` / `orchestrator` / `other`（今は無い係）
   - `evidence`: `not-launched` / `skip-reason` / `line-not-displayed` / `line-displayed` / `judged-in-report` / `reported-then-dropped` / `in-report-not-told` / `line-absent-in-review` / `missed-again`
   - `found_by`: `review-comment` / `user` / `ci` / `other-review`
   - `title`・`pattern`・`suggestion` は 1 行の文。リポジトリ名・パス・ファイル名・識別子・番号・指摘の文の写しを書かない
2. 指摘の本文を候補ごとに別の一時ファイルに置き、組み立てる。`--trace` と `--finding` は、まとめた候補の数だけ繰り返す（数が合わないと exit 2）:

   ```bash
   bash "${CLAUDE_PLUGIN_ROOT}/scripts/review-miss.sh" draft --input <1 の JSON> \
     --trace <候補 1 の trace> --finding <候補 1 の指摘の本文> [--trace <候補 2 の trace> --finding <候補 2 の指摘の本文>]...
   ```

   exit 3 は、外へ出せない語が残っている。出た欄と種類を見て汎用の言葉に書き換え、もう一度通す。`WARN` は、短すぎて照合していない語か、指摘の本文・ブランチ名・パスにもある英字の語が残っている。検査は形と材料との照合だけなので、通った後も、業務の内容が読み取れないかを自分で読んで確かめる
3. `bash "${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh" plugin-feedback` が `1` なら、起票案を表示して起票するかを聞き（**AskUserQuestion**。question: "この起票案を公開リポジトリに起票しますか？" / header: "起票" / options: "起票に進む (Recommended)"・"表示だけで終える"）、承諾されたら `Skill` で `plugin-feedback:feedback` を呼ぶ。引数は「レビューの見逃し」と 2 の出力の全文。同じ型の issue があればコメントにするか・匿名化・全文を見せての承認は、呼んだ先の手順が受け持つ。呼んだ先が報告か中止で終わったら、同じターンのまま 8 へ進む
4. `0` か、呼び出しに失敗した回は、起票案を表示して 8 へ進む

## 8. 結果を出す

```
## 見逃しの原因調べ: PR #<N>

- 候補 N 件 / 後回し a / 報告済み b / 起票案 c / 今の版で拾える d / 決まらない e
1. <場所> <問題 1 行>
   区分: <区分か「見逃しではない（後回し）」か「見逃しではない（報告済み）」>
   根拠: <会話の行番号・係の ID・版>
   戻し方: <起票案 | 再レビューの結果 | なし（理由）>
```

最後に、3 と 7 の一時ファイルを消す。

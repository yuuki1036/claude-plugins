---
name: git-commit-helper
description: |
  原子性重視の高品質コミット作成。
  変更を分析し、論理的な作業単位に分割して、Conventional Commits準拠の日本語メッセージでコミットする。
  トリガー: コミットを頼まれた時。言い回しは問わない（「コミットして」「変更をコミット」「〜をコミットしてください」「/git-commit-helper」）。
  git commit を直接打つ前に、このスキルを通す。
  引数: --no-protect (Protected branchへの直接コミット許可), --with-push (コミット後に自動プッシュ)
allowed-tools:
  - Bash
  - Read
  - Skill
  - AskUserQuestion
---

<!-- 正本依存（SSoT pin）。1.5 の締めの分岐（`次の一手:` の値・`変異テスト: 提案する` の扱い）は code-review の review-guide-format.md「回し直すかの判断」「変異テストの提案」を要約したもの（プラグイン間依存禁止のため要約で持つ）。正本が変わったら 1.5 を確認して pin を打ち直す -->
<!-- SSOT: code-review/references/review-guide-format.md#回し直すかの判断 @7e7b0314 -->
<!-- SSOT: code-review/references/review-guide-format.md#変異テストの提案 @89619304 -->
<!-- 正本依存（SSoT pin）。1.5 の選択肢の説明（読み合わせの進み方）は code-review の review-guide-format.md「精読の解説」を要約したもの -->
<!-- SSOT: code-review/references/review-guide-format.md#精読の解説 @bda3de4c -->

# Git Commit Helper

## 設計原則: Generator として動作する

このスキルは変更を生成・コミットする Generator 側を担う。コミット前の品質判定（バグ・セキュリティ・規約違反）は Evaluator 側である `code-review:self-review` を **別コンテキスト** で呼び出して行うことを推奨する。

- 推奨フロー: 実装 → `/self-review` → 修正 → `/git-commit-helper`
- 理由: 同一コンテキストで生成と判定を行うと confirmation bias で見落としが増える
- 自身では品質判定をしない（UI 変更の動作確認も持たない。`ui-verify-gate.sh` が commit 直前に非ブロッキングで通知する）。このセッションで self-review を回していない変更なら、1.5 で self-review と読み合わせを回すかを聞く（呼び出し元のフローを持たないコミットでも、レビューの提案が抜けないように）

## 実行手順

### 1. 安全性チェック

```bash
git branch --show-current
git status
git diff
git diff --cached
git log --oneline -10
```

- Protected branch (main/staging/production/develop) の場合、`--no-protect`がなければ即中止
- 変更がなければ終了

### 1.5 コミット前のレビュー提案（self-review・読み合わせ）

issue-workflow の軽量フローと feature-dev は、コミットの前に self-review と読み合わせ（review-guide）を回す。そのどちらも通らないコミット（start を通さずに始めたセッション・hub から起動した sub・GitHub の Issue の作業など）では誰もレビューを提案しないので、ここで聞く。

**聞かない回**（どれか 1 つに当たれば 2. へ進む）:
- 使える skill に `code-review:self-review` が無い（code-review が無効か未導入）
- 呼び出し元のフロー（issue-workflow の軽量フロー・feature-dev）の中で、利用者が今回の変更に self-review を回さないと決めた
- このセッションで、今回コミットする変更に self-review か読み合わせ（review-guide の締め）を回した（self-review の Step 7 で直した分は、その後に入った変更に数えない。見直すかは push の前に直した中身で決めるので、ここでは聞かない。push の前の見直しで直した分と、見直しの上限に達した回も同じ / GitHub issue #824。その後に入った変更が、説明の文書・手順書の言い回し・コメントの修正、テストの追加や変更、等価な書き換えだけなら、回したものとして数える。手順書（SKILL.md・references など）の動きや規約の規則を変えた修正と、テストを弱めた修正があれば数えない。フローは doc-sync・doc-checks の修正と、変異テストの後に足すテストを self-review に通さない設計）
- 変更が版番号・CHANGELOG・lock ファイルなどの機械的な更新だけ
- 利用者がこの依頼で「レビューは要らない」「このままコミット」と言っている

フローから起動されたことだけでは聞かない理由にしない（フローの締めを通らずにコミットへ進む経路がある / GitHub issue #450）。聞かない回は「レビューの提案を飛ばした（理由: <当たった条件>）」と 1 行出す。

それ以外は `AskUserQuestion` で 1 問だけ聞く:
- question: "コミットの前に self-review と読み合わせ（review-guide）を通しますか？"
- header: "コミット前"
- options: "self-review → 読み合わせ (Recommended)"（self-review で指摘を直した後、精読をすべて確かめて直せるものを直し、一部を解説する。止まるのは判断を聞くときと最後だけ）/ "self-review だけ"（読み合わせは省く）/ "このままコミット"

無操作の自動続行（`askUserQuestionTimeout`）の回答は選ばれたものとみなさない。通常のメッセージで同じ 3 つを並べて聞き直し、ターンを終える。

**この skill が self-review と review-guide の呼び出し元のフローになる**: 起動した self-review の Step 7（指摘を直した後）や review-guide の `次の一手: コミットへ` がコミットへ進むよう示しても、git-commit-helper を起動し直さずにこの 1.5 の続きへ戻る（起動し直すと、読み合わせの前にコミットが入る）。選ばれたものに従う:
- **self-review → 読み合わせ**: `Skill` tool で `code-review:self-review` を引数なしで起動し（base は self-review が決める）、冒頭に出る `base_branch=` の値を控える。指摘は self-review の Step 7 が聞かずに直す（直し方が 1 つに決まらない指摘だけ聞く）。続けて `code-review:review-guide` を `--base <控えた base_branch> --walkthrough` で起動する。ガイドを表示しない回は `--hide-guide` も付ける。表示するかは、利用者がこの会話で指示していればそれに従い、指示が無ければ `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/guide-display.py"`（`show_guide` を、リポジトリの設定 `.claude/review-guide.json`、マシンの設定 `~/.config/yuuki1036-claude-plugins/defaults.json` の順に読む。2 行目は従ったファイルのパス）の 1 行目で決める。`hide` なら表示せず、「ガイド表示: 表示しない（`<2 行目のパス>` の設定）」と 1 行出す。`show` と `unset` なら聞かずに表示する（`show` なら「ガイド表示: 表示する（`<2 行目のパス>` の設定）」と 1 行出す）。`error` なら聞かずに表示し、設定を読めなかったことと理由（stderr）を 1 行添える。何も出なければスクリプトを起動できていないので、`${CLAUDE_PLUGIN_ROOT}` を実パス（この文書を Read したパスの、プラグインのルート）に直して再実行する。それでも出なければ `error` と同じに扱う。締めの行で分岐する（両方に当たる回は `次の一手:` を済ませてから `変異テスト:` を見る）:
  - `次の一手:` が `self-review をもう一度` → self-review を `<控えた base_branch>` だけを引数にもう一度回す
  - `次の一手:` が `決定的な検証` → その検証を回す。赤なら 2. へ進まずに結果を示し、直すかを聞く（直したら同じ検証を回し直す）
  - `変異テスト:` が `提案する` → この skill からは回さない。行の理由・回し方・所要の目安をそのまま示し、コミットの前に回すかを通常のメッセージで聞いてターンを終える。回すと返されたらコミットせずに終える（回している間は作業ツリーを編集しないこと、終わったら改めてコミットを頼んでもらうことを添える）。回さないと返されたら先へ進む
- **self-review だけ**: 上の self-review までを行う
- **このままコミット**: そのまま先へ進む
- self-review / review-guide の起動に失敗したら、理由を 1 行伝えて先へ進む
- 利用者がコミットしないと答えた（self-review が BLOCKER を残したままのコミットを確かめた問いに「しない」と返した、など）ら、2. へ進まずに終える

先へ進むときは、1. の `git status` / `git diff` / `git diff --cached` を取り直してから 2. へ戻り、この skill の手順でコミットする（`git commit` を直接打たない。self-review と読み合わせの修正で差分が変わっている）。

### 1.7 コミット前の文書整合（doc-sync）

コードを変えたあとに文書の更新が要るなら、コミットの前に直す（2026-11-07 決定）。仕様書・規約・コードコメントに、変更前の挙動が古いまま残っていないかを `issue-workflow:doc-sync` で確かめる。doc-sync は承認を取らずに文書とコメントの側を直し、残った指摘を一覧にする。

**回さない回**（どれか 1 つに当たれば 2. へ進む）:
- 使える skill に `issue-workflow:doc-sync` が無い（issue-workflow が無効か未導入）
- このセッションに doc-sync の応答の `DOC_SYNC_RESULT=` の行があり、その後にコミットする変更へコード（文書・コメント以外）の変更を足していない。ただし下で doc-sync に渡す base があり、その応答の `DOC_SYNC_BASE=` がそれと違う（行が無い回を含む。`origin/` の有無だけの違いは同じとみなす）なら、回さない理由にしない（見た範囲が違う / GitHub issue #463）
- 変更が版番号・CHANGELOG・lock ファイルなどの機械的な更新だけ
- 利用者がこの依頼で「文書の確認は要らない」と言っている

呼び出し元のフロー（issue-workflow の軽量フロー・feature-dev）から起動されたことは、回さない理由にしない。フローの締めの手順を通らずにコミットへ進む経路があり、そこでは doc-sync がどちらでも回らないまま PR まで進んだ（GitHub issue #450）。証拠の行が無ければフローの中でも回す（二重に回っても害は小さい）。回さない回は「doc-sync を飛ばした（理由: <当たった条件>）」と 1 行出す（飛ばしたことに利用者が気づけるように）。

それ以外は `Skill` tool で `issue-workflow:doc-sync` を起動する。base は呼び出し元と揃える（main 以外から切ったブランチで base を渡さないと、見る範囲が親ブランチの変更まで広がる / GitHub issue #463）:
- このセッションに base を示す行があれば、その値を `--base <値>` で渡す。探す順: 1.5 で控えた `base_branch=` → self-review の応答の `base_branch=` の行（今のブランチで回した直近のもの）→ 呼び出し元のフローが doc-sync に渡した `--base` の値
- どれも無ければ引数なしで起動する（base は doc-sync が決める）。応答の `DOC_SYNC_BASE=` の値を「doc-sync の base: <値>（base を渡していない。main 以外から切ったブランチなら、見る範囲が親ブランチの変更まで広がる）」と 1 行出す。`DOC_SYNC_BASE=` の行が無い（古い版の issue-workflow）なら <値> は「不明」と書く

応答の末尾の `DOC_SYNC_*=` の行で分岐する:
- `DOC_SYNC_FIXED=` が 1 以上 → 直した文書とコメントを今回のコミットに含める（ドキュメントのコミットとして分ける。2. の分割判定に従う）。報告に「doc-sync の文書修正は self-review を通していない」と 1 行添える
- `DOC_SYNC_RESULT=findings` → 残った指摘（「実装を直す」・doc-checks の検出）を示し、このままコミットするかを通常のメッセージで聞いてターンを終える
- `clean` / `skipped` → 結果を 1 行添えて先へ進む
- `DOC_SYNC_UNCHECKED=` が 1 以上 → どの結果でも「doc-sync: 挙動 X 件は未確認」と 1 行添える（`clean` は見た範囲に指摘が無いという意味。行が無い古い版なら何もしない）
- doc-sync の起動に失敗したら、理由を 1 行伝えて先へ進む

先へ進むときは、1. の `git status` / `git diff` / `git diff --cached` を取り直してから 2. へ進む（doc-sync の修正で差分が変わっている）。

### 2. コミット分割判定

**1コミット = 1作業単位。** 以下は必ず分割:
- 実装とテスト
- 機能追加とリファクタリング
- 異なるコンポーネントの変更
- 設定変更と機能変更
- バグ修正と機能改善
- フォーマット修正と実質的変更

判定: 「変更理由を1文で説明できるか？」→ できなければ分割。

> **コミット粒度と PR 粒度は別レイヤー**: コミットは上記の通り原子分割する（実装コミットとテストコミットを分ける）が、**レビュー単位（PR）の中では実装とテストを揃える**。テストだけを別 PR に切り出さず、1 つの PR でレビュアーが変更の正しさを判断できる self-contained な状態を保つ（Google eng-practices "Small CLs: include related test code"）。pr-creator の Small CL 規約とこの 2 層モデルで整合する。

**分割単位を決める前に、変更全体を一度眺めてから段階的に検討すること:**

1. `git diff` 全体を俯瞰し、変更されたファイルの依存関係・役割を把握
2. 論理的な作業単位を identify（異なるコンポーネント・異なる目的で切る）
3. ステージング順序（後述）に沿って commit 計画を立てる

独立した変更が混在していると後のレビュー・revert が困難になるため、迷ったら分割を優先すること。

### 3. ステージングと実行

ステージング順: 設定/インポート → 型定義 → ユーティリティ → コア実装 → テスト(別コミット) → ドキュメント(別コミット)

- ファイル単位: `git add <file>` で個別にステージング
- 全ファイル: `git add .` でまとめてステージング
- **同一ファイル内の分割**: `git add -p` は対話的操作のため使用不可。代わりにパッチベースのステージングを使用する

同一ファイル内の hunk 分割手順は [references/staging-patterns.md](references/staging-patterns.md) を参照。

### 4. コミットメッセージ

フォーマット: `<type>[(scope)]: <description>`

コミットメッセージ言語: **${user_config.commit_language}**
- ja: 日本語で記述。追加→「を追加」、修正→「を修正」、リファクタ→「を整理/最適化」
- en: 英語の命令形で記述（Add, Fix, Refactor 等）
- リポジトリの直近のコミットスタイルに合わせる

#### 4.2 writing-polish 連携（コミットメッセージ添削・opt-in）

`writing-polish` plugin が有効なら、生成したコミットメッセージの description 部分をコミット実行の直前に writing-polish へ渡して推敲できる（冗長削減・曖昧語の具体化・トーン統一・AI っぽさ除去）。未導入か無効のときは本ステップを完全に skip し、従来どおりコミットする（dormant・後方互換 100%）。1 行 subject が十分簡潔なら skip してよい。

1. 有効かの判定（同梱の `plugin-enabled.sh` が user → project → local の settings の明示値で `1` / `0` を出す。出力が空ならスクリプトを起動できていないので、`${CLAUDE_PLUGIN_ROOT}` を実パス（この文書を Read したパスの、プラグインのルート）に直して再実行する（無効と同じに扱わない））:
   ```bash
   echo "WRITING_POLISH=$(bash "${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh" writing-polish)"
   ```
   `WRITING_POLISH=0` → 本ステップを skip。
2. `WRITING_POLISH=1` のとき、`Skill` tool で `writing-polish:writing-polish` を呼ぶ。`--embed` を必ず付け、`--tone commit` を伝え、生成したコミットメッセージの description 部分を渡す。
3. 返ってきた推敲済みテキストを description の代わりに使う。ただし **`<type>(<scope>):` prefix 構造と言語設定は変更しない（description 文面のみ推敲）。絶対厳守ルール（AI・ツール関連の記述/Co-Authored-By/Generated with 禁止）を維持。違反する結果は破棄**。変更があれば「何を変えたか」を一言添える。
4. fallback: 呼び出し失敗時は warning を出し、添削前の本文で従来どおり完了する。

### 5. フック対応とプッシュ

- pre-commitフック失敗時: 原因を修正し、**新しいコミットを作成**（amendしない）
- `--with-push`指定時: コミット成功後に `git push`
- 最後に `git status` で結果報告

**別のスキルの手順の途中から呼ばれた回は、結果報告の後も同じターンのまま呼び出し元の次の手順へ進む**（軽量フローなら Step 7 の push と CI の確認、worktree-teardown なら残りのチェック）。変更が無くてコミットしなかった回も同じ。Skill tool で呼ばれたスキルは呼び出し元と同じ会話の中で動くので、報告だけ書いて止まると呼び出し元の残りの手順が実行されない（GitHub issue #715）。1.5 と 1.7 で利用者に聞いてターンを終える回は、返信を待つ。コミットするはずの変更が未コミットのまま残った回は、push など呼び出し元の後続の手順へ進まない（protected branch で中止した回・利用者がコミットしないと答えた回・hook に止められて直せなかった回・1.5 で変異テストを回すことになった回など）。呼び出し元に中断時の報告があれば（軽量フローの「報告」）、それを出して終える。単独で起動した回は、結果報告で終える。

## 絶対厳守ルール

- AI・ツール関連の記述は一切禁止（Co-Authored-By, Generated with, AI-assisted等）
- 開発者が手動で作成したかのような自然なメッセージにする
- `--no-verify` は使用禁止

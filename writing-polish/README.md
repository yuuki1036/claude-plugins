# writing-polish

文章を語句レベルで推敲・添削する Claude Code プラグイン。RFC / Issue / PR 本文 / コミットメッセージ / レビューコメント / 経営層向けの計画書・報告書を対象に、冗長・曖昧・トーンのぶれを直す。日英両対応。経営層向けの計画書・報告書の組み立てを前例と突き合わせて見直す `structure-review` も持つ（後述）。

## できること

- 冗長・二重表現の削り
- 曖昧語（「ちょっと」「いい感じ」「ざっくり」）の具体化
- 文体（敬体/常体）のぶれ統一、トーンの整え
- AI っぽさ（過剰な箇条書き・過剰強調・hype 表現・絵文字）の除去
- 用語の一貫性チェック、能動態への寄せ
- **コードコメント校正**（`--tone code-comment`）: コードから自明な what コメントの削除・docstring/TODO 保全・code-review との責務分離（別正本 `code-comment-guide.md`）
- （任意）気の利いた言い換え提案
- **textlint 連携（任意）**: textlint 導入時は日本語の表記・文法・冗長構文を決定的にチェック。未導入時は LLM 判定にフォールバック。textlint はあるがルールパッケージを解決できない（または本体が起動しない）ときは、推敲を止めて未解決のルールと導入コマンドを示す（LLM 判定だけで続けるなら環境変数 `WRITING_POLISH_ALLOW_LLM_ONLY`）

すべて**最小差分の diff 提示 → 採否フロー**で返す。全文を勝手に書き換えない。

提示は人間が採否しやすいよう設計している: 冒頭に件数・字数インパクトのサマリ行、各修正に `[確実]`/`[任意]` の確信度ラベル（意味が動きうる修正は `[要確認]`）、理由は内部語彙でなく読み手目線の効能で記述、「あえて直さなかった箇所」を明示して過剰修正していないことを示す。記法の正本は `skills/writing-polish/references/presentation-guide.md`。

## 使い方

```
/writing-polish <text>            # テキストを直接渡す
/writing-polish path/to/file.md   # ファイルを読んで推敲
/writing-polish                   # 省略時は直近の自分の生成テキストを対象
```

オプション:

- `--tone <種別>`: 文書種別を明示（commit / pr / issue / rfc / review / report / code-comment）。`report` は経営層向けの計画書・報告書で、日付の書式・読点の数・（）書き・書き言葉への寄せ・どの画面の話か分からない文の指摘を effort に関わらず当てる（内容からは自動で選ばない）。`code-comment` は別正本 `code-comment-guide.md` に分岐し、コードから自明な what コメントの削除・docstring/TODO 保全・code-review との責務分離で処理する（削除提案は不可逆度が高いため常に任意/要確認）
- `--aggressive`: 任意の言い換え提案まで広く出す
- `--embed`: 採否確認を出さず推敲結果のみ返す（他プラグインからの呼び出し用）。textlint のルール解決に失敗した回は推敲結果を返さず、末尾を `[embed-mode: polish-failed, linter-unresolved]` にした失敗の形で返す

自然言語でも起動する（例: 「この PR 本文を推敲して」「コミットメッセージを添削して」）。

## 文書の組み立てを見直す（structure-review）

経営層に出す計画書・報告書を、出す前に組み立ての単位（節・表の行・文量・章どうしの論理・節ごとの粒度）で見直す skill。語句の推敲（上の `writing-polish`）とは別の skill にしてある。

```
/structure-review path/to/plan.md --prev path/to/last-plan.md --retro path/to/last-retro.md
/structure-review path/to/plan.md --ref path/to/spec.md --reader 社長
```

- `--prev`: 前例（前回の計画書・報告書）。複数渡せる
- `--retro`: 前回の振り返り。そこで決めた次の行動（Try）が計画に出てくるかを見る
- `--ref`: 仕様書・決定記録。渡したときだけ、機能の説明が食い違っていないかを照合する
- `--reader`: 読み手役の役職（省略時は業務の細部を知らない部長）

見る観点:

1. **前例との突き合わせ**: 節と表の行の単位で前例の様式に合わせる（様式に無い行を足さない・前例にある行を落とさない）。文量・振り返りの Try の反映・前回示した数字との差
2. **章どうしの論理**: 背景の課題と目的・提供価値の柱の対応、理由と結論の向き、節をまたぐ同じ数字・事実の繰り返し
3. **節ごとの粒度**: 背景・目的・提供価値をそれぞれの粒度で書いているか。前例の様式があればそちらを優先する
4. **読み手役の独立レビュー**: 読み手役のエージェント（agent `reader-reviewer`。opus・道具は Read だけ・CLAUDE.md を読まない）に、書き手の結論を渡さずに文書と前例を読ませ、承認の判断と質問を重要な順に出させる。前例や対象文書の内容を主張する質問は、利用者に渡す前に原文と照合する。effort が low の回は起動せず、xhigh 以上で 2 体にする（部長と社長。`--reader` を渡した回はその役と、指定が社長なら部長、それ以外なら社長）
5. **事実の照合**（`--ref` を渡したときだけ）

観点は 1 文書のレビューから拾った発火条件で、固定の規則ではない。前例が無くても動き、そのときは前例が要る観点だけを省いたと冒頭に書く。前例を自分で探しには行かない。

指摘は writing-polish と同じ記法（確実 / 任意・要確認・あえて直さなかった箇所）で出し、直すかは 1 件ずつ決める。書き手が中身を補う必要がある指摘（数字・課題・画面名）は書き足さず、一覧に残す。

**`--tone report` との分け方**: structure-review は節・表の行・文量・論理・粒度を扱い、節や行を足し引きする案を出す。`writing-polish --tone report` は文の中の語句（日付の書式・読点・（）書き・書き言葉・どの画面の話か）を最小差分で直す。組み立てを先に直し、語句をその後に推敲する（structure-review は最後に `--tone report` を案内する）。

structure-review が使えない環境では、語句を `writing-polish --tone report` で推敲し、組み立ては前例を横に置いて人が見る。読み手役のレビューは、別のセッションに文書と前例だけを渡して代える。

## 設計原則

校正を文章生成ではなく**編集**として扱う。一次研究（arXiv 2512.12544 HyperEdit / 2502.13358 FineEdit）が示す**過剰修正（over-correction）**——文法的に正しい箇所を流暢性の名目で書き換える失敗——を避けるため、次を絶対制約にする。

1. 最小・標的型の差分で直す（全文再生成しない）
2. 変更不要箇所を保全する
3. 原文の声・個性を保つ
4. 構造（prefix / テンプレート / コードブロック / 固有名）を壊さない

## 校正ルールの正本

`skills/writing-polish/references/tone-guide.md` が校正ルール（何を直すか）の SSOT。textlint の `preset-ja-technical-writing` / `preset-japanese` / `preset-ai-writing` / `preset-ai-words-ja` / `preset-JTF-style` と Vale の 11 チェックタイプ、Google / Microsoft style guide を統合したカテゴリ分類を持つ。

`skills/writing-polish/references/presentation-guide.md` が提示・採否 UX（どう見せて採否させるか）の SSOT。確信度ラベル・サマリ行・保全明示・採否選択肢の記法を規定し、「提示は軽く、情報は厚く」を設計原則とする。

## 他プラグインとの連携（soft 委譲）

`pr-creator` / `git-commit-helper` / `issue-design`（issue-workflow）が、本文をユーザー提示する直前に `--embed` 付きで writing-polish を呼べる。writing-polish 未インストール時は各プラグインは従来どおり動作する（dormant・後方互換）。

## ライセンス

リポジトリのルート LICENSE に従う。

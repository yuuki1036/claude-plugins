<!-- 正本依存（SSoT pin）。「本文をファイルで扱う回」と 3. が言い換えている `--embed` の返却の形の正本。正本が変わったら本ファイルへの伝播を確認して pin を書き換える -->
<!-- SSOT: writing-polish/skills/writing-polish/SKILL.md#embed @f3bb8116 -->
### 4.3 writing-polish 連携（PR 本文添削・必須）

`writing-polish` が有効なら**必ず**通す。未導入か無効のときだけ skip（プラグイン独立性のため。後方互換）。推敲は **body が最終形になった時点＝Step 4.7（三要素セルフチェック）の後・Step 4.9（機械検証）の前**に必ず行う（冗長削減・曖昧語の具体化・トーン統一・AI っぽさ除去）。Step 4.5 / 4.6 / 4.7 で body を変更した場合は変更分も含めて推敲を通す（推敲を経ていない本文で Step 4.95 へ進まない）。本節（4.3）は番号の順でなく、この実行位置（4.7 の後）に置いてある。

**本文をファイルで扱う回**: 設定で確認を省きうる回（`python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/pr-approval-skip.py"` が `skip` を出す回。会話での明示で確認を省く回は除く。何も出ない回の扱いは Step 4.95 の「設定で省く条件」と同じ）は、writing-polish の有無によらず、下の 1. の前に本文をファイルに書く。writing-polish の `--embed` は推敲済みの全文を返答に書くので、そのまま呼ぶと PR を作る前に本文が会話に出る。

- `mktemp -d "${TMPDIR:-/tmp}/pr-body.XXXXXX"` で置き場を作り、出力されたパスを控える（固定の名前にすると、並列のセッションの本文と入れ替わる）。元案を `draft.md` に書き、`body.md` にコピーする
- 以後は `body.md` を本文の正本にする。推敲も、後の Step の直しも `body.md` に入れ、Step 4.9 の検査と Step 5 の作成は `body.md` を読む（検査した本文と公開する本文を同じにするため）

1. 有効かの判定（同梱の `plugin-enabled.sh` が user → project → local の settings の明示値で `1` / `0` を出す。出力が空ならスクリプトを起動できていないので、`${CLAUDE_PLUGIN_ROOT}` を実パス（この文書を Read したパスの、プラグインのルート）に直して再実行する（無効と同じに扱わない））:
   ```bash
   echo "WRITING_POLISH=$(bash "${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh" writing-polish)"
   ```
   `WRITING_POLISH=0` → 本ステップを skip。
2. `WRITING_POLISH=1` のとき、`Skill` tool で `writing-polish:writing-polish` を呼ぶ。`--embed` を必ず付け、`--tone pr` を伝え、生成した PR 本文(description)を渡す。
   - 上の「本文をファイルで扱う回」は、`body.md` のパスを渡し、引数に「推敲済みの全文は返答に書かず、このファイルに書き戻す。返答は変更の件数と種類、末尾の `[embed-mode: …]` の行だけにする」と添える
3. 返ってきた推敲済みテキスト（`POLISH_RESULT_START`〜`POLISH_RESULT_END` マーカー間のみ抽出。サマリ・変更点リストは含めない）を description の代わりに使う。ただし **本スキルの厳守ルール（体言止め・常体に統一、敬体禁止、AI 署名禁止、装飾絵文字禁止、ローカルパス出力禁止、PR テンプレートのセクション構造は変更しない＝文面のみ推敲）を満たすこと**。満たさない結果は破棄し元案を使う。変更があれば「何を変えたか」を一言添える。
   - 「本文をファイルで扱う回」は、返答の末尾が `[embed-mode: polish-only, no-prompt]` なら `body.md` の中身を使う。返答にマーカー付きの全文が出たら、その全文を `body.md` に書く。末尾がそれ以外の回は失敗として 4. へ進む。破棄する回と失敗の回は、`draft.md` を `body.md` にコピーして元案に戻す
4. fallback: 呼び出し失敗時は warning を出し、添削前の本文で従来どおり完了する。

**次は Step 4.9**（SKILL.md に戻り、その見出しを見る）

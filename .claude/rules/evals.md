---
paths:
  - "evals/**"
  - "*/evals/**"
  - ".claude-plugin/scripts/plugin-eval.sh"
---

# eval を回す・直すときの規約

- `evals/` は 2 種類ある。repo 直下の `evals/` は `runner.py` のスキル選択の回帰（`cases/*.yaml`。正しいスキルが選ばれるか）、`<plugin>/evals/` は `claude plugin eval` の出力品質の回帰（`<case>/prompt.md`。プラグインあり / なしの 2 アームで回答が良くなったか）。どちらもローカルでだけ回し（CI は回さない）、有料で、自然言語のプロンプトが要る
- `runner.py` を回す・直す前に `evals/README.md` の Gotchas を読む（スラッシュコマンドは headless で必ず落ちる・fail はプラグイン選択と skill id の綴りを分けて読む・判定は k=1 でなく pass^k=3）
- `runner.py` も回す前に概算を言う。同じ引数に `--estimate` を付けると、`claude` を呼ばずに回数・USD 相当・所要時間を出す。回すかを聞く条件は `harness-keeper/skills/eval-runner/SKILL.md` の「概算を伝える」に従う
- `claude plugin eval` の起動口は `bash .claude-plugin/scripts/plugin-eval.sh <plugin>`（1 ケース約 1〜3 USD。走らせる前に概算を言う）。ケースを書く・足す・結果を読むときは `docs/plugin-eval.md` を読む
- pre-commit が鮮度を強制する: ケースを持つプラグインの `skills/ commands/ agents/ references/ evals/` を変えると、最新の実行結果が無ければ commit を止める（迂回は `PLUGIN_EVAL_SKIP=1`。取り込みのコミットで `MERGE_HEAD` と同じ内容のプラグインは検査しない）。`<plugin>/evals/results/` は eval 自身の書き込み先なので指紋の入力から外してあり、ここに何か置いても反応しない
- `evals/fixtures/recall/` は code-review の見落としの回帰で、`judge.py` が保存したレポート k=3 本と `expected.yaml` を突き合わせる

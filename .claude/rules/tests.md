---
paths:
  - ".claude-plugin/scripts/**"
  - ".githooks/*"
  - ".github/workflows/*"
---

# 検証スクリプトと回帰テストを書くときの規約

- 回帰テストは `.claude-plugin/scripts/tests/` に置く（配布物にテストを混ぜない）。stdlib の unittest と subprocess で書き、依存は jsonschema / pyyaml だけにする（bats などを足さない）。プラグイン同梱スクリプトは CLI の境界越しに叩く（`test_<plugin>_*.py`）。git を叩くテストは `git_env.py`（GIT_HOOK_ENV を外す正本）を通し、phase ごとに分けた SKILL.md の本文を読むテストは `skill_flow.py` の `flow_text` を通す
- 起動口は `python3 .claude-plugin/scripts/run-tests.py`。新しいセッションで走らせ、終了後に残ったプロセスを検出・回収する（緑のまま 12 本が 4 時間回り続けた実例 / #140）。素の `python3 -m unittest discover` には残留の検出が無い
- テストは環境の不在に頼らない（PATH を絞るなら引ける側を列挙する・使い捨てリポジトリに author を設定する・`CLAUDE_PROJECT_DIR` を継承させない・`pgrep` は stub にする・git は `git_env.scrub()` を通す）。どれも緑のまま壊れる型で、詳細と実測は `docs/testing-pitfalls.md`
- 検証機構の期待値をその機構自身で生成しない。壊れていても全件 pass する（SSoT pin の初期ハッシュを未テストの `_slice_section` で作り、節の 46% が無保護なまま 14 pin 全部が ok に見えた）。期待値はテスト側で独立に作る（`test_digest_matches_independently_computed_expectation`）
- 新しい lint・検証ロジックを足すときは、①既存の repo での検出数を先に測って水準を決め、②変異テストで「実装を壊すと該当テストが落ちる」ことを確かめる。初回の実行で偽陽性が出る warning は「⚠️ が出たときだけ行動する」契約を壊すので入れない（版ラベルの追随漏れ検出は 6/6 が偽陽性で撤去した）。手順と却下事例は `docs/rule-placement.md`
- 変異テストは `python3 .claude-plugin/scripts/mutation-test.py`。変異体を作業ツリーの実ファイルへ書き、変異ごとにフルスイートを回すので、ファイルはほぼ常に変異した状態にある。実行中に対象ファイルを編集しない・別のセッションでテストを走らせない（その結果は緑にも赤にも化ける。誤診でフルスイート 6 回を溶かした）。待てないときは `git checkout-index -a --prefix=/tmp/clone/` で取り出して測る。Ctrl-C で殺さない（復元が飛び、変異がツリーに残る）。`run-tests.py` は変異テストの実行中に exit 2 で止まる
- 変異テストは `.py` と、`.sh` に埋め込んだ python を `tokenize` で読み、それ以外の `.sh` を行単位で近似する。`.sh` の散文の落とし穴は `.claude/rules/shell.md`

---
paths:
  - "*/skills/**"
  - "*/commands/*.md"
  - "*/agents/*.md"
  - "*/references/**"
  - "*/rules/*.md"
  - "*/README.md"
---

# skill・command・agent・rules を書くときの規約

- description・SKILL.md の本文を新しく書く・大きく改稿するときは `docs/skill-writing.md` を読む（description の branch 設計・情報階層・no-op 剪定・失敗モードカタログ）。description にはトリガーフレーズを `トリガー:` キーワードで含める（検査が止める）
- command と skill がペアなら allowed-tools を一致させる。別名のペア（`commit` ↔ `git-commit-helper` 等）は `validate_plugin_quality.py` の `COMMAND_SKILL_ALIASES` に登録しないと検証されない
- command と skill が同名なら、スキル選択に載るのは `commands/*.md` の description で、SKILL.md 側は載らない（GitHub #206。11 プラグイン 37 スキルが該当）。description は commands と SKILL.md を対で直す。見えている description は `claude -p '<plugin>:<skill> について、あなたに見えている description を一字一句そのまま引用して' --permission-mode plan` で確かめられる。本文も同じで、`Skill plugin:name` で呼んでも注入されるのは command の本文（#219）。同名の command と別名のペアの command の本文には `${CLAUDE_PLUGIN_ROOT}/skills/<name>/SKILL.md` を Read する 1 行を置く（`skill-hop-cmd` が error で止める。skill と別の手順を持つ command は `ALIAS_COMMANDS_WITH_OWN_PROCEDURE` に理由と載せる）。呼び出し側で skill を使わせたいときは skill の名前で呼ぶ
- 深掘り系のスキル（走査・分析・レビュー・多段 agent など、かける深さで結果の質が変わるもの）は本文に `${CLAUDE_EFFORT}` の実行時分岐を持つ（CC 2.1.120+。frontmatter の `effort:` は既定値、本文の変数は実行時の値）。単純な CRUD・scaffold・単発の記録には要らない。例外は code-review の review 系で、体数と動的層を変更の中身で決める（2026-12-10 決定 / #655。根拠は `code-review/references/orchestration-guide.md` `## 5`）
- メイン会話から起動した Agent は常に background で走り、結果は完了通知で届く（CC 2.1.302+。`run_in_background: false` でも変わらない）。fanout して待つスキルでは、その wave の全 agent の結果が届くまで次のフェーズへ進まず、全 Agent call を同じメッセージでまとめて出す。`run_in_background` は書かない（効かないうえ、引数に持たない環境がある）。根拠は `code-review/references/orchestration-guide.md` `## 0`（#95 / #347）
- 別のスキルの手順の途中から `Skill` で呼ばれうる skill には、報告で終わる箇所と早期終了・中止の箇所に「報告の後も同じターンのまま呼び出し元の次の手順へ進む」と書く。呼び出し元と同じ会話で動くので、報告だけ書いて止まると呼び出し元の残りの手順が実行されない。後続の手順の前提が崩れる回（コミットできなかった回の push など）は、進まないと書く。機械検査は無い（埋め込み用の引数の有無では、抜けていた箇所を捕まえられなかった）ので、呼び出し元の手順を読んで確かめる（GitHub issue #715）
- 後から変えにくい判断を伴う方針確認は、SKILL.md のワークフローに `AskUserQuestion` の呼び出し仕様を書く。例外は起動した時点で実行が確定するメンテナンス系スキル（maintain 系等）で、問い直さず最後まで実行し、判断が要る検出は実行後のレポートに並べてチャットで指示を受ける（前提: 操作対象が git 管理下で戻せ、レポートで全件が見えること。外部送信・本番影響のような戻せない操作は従来どおり確認する）
- 後から直せる値（規模の見積もり・候補の取捨・ファイル名など、書いた後に 1 か所直せば済むもの）は聞かずに決め、根拠を 1 行出して進む手順にする。確認の質問を足すのは、間違えると戻せない・費用がかかる・外部へ送る・利用者しか答えを持たない、のどれかに当たるときにする（GitHub issue #730）
- agent のプロンプト本体は `references/prompts/` に 1 観点 1 ファイルで置き、オーケストレーターは Read せずパスだけを渡して agent 自身に読ませる（本文を転記すると、同じテキストを起動した体数ぶん書き出す）
- 設計の「なぜ」（実測値・失敗の履歴・却下した代替案）は `references/design-notes/` に分け、実行時には読ませない。規範は各ガイドの本体に置く
- 実行時に読む文書（skills/・commands/・agents/・references/・rules/）では、この repo の CLAUDE.md の節・`.claude/rules/`・`docs/` を出典として名前で引かない。利用者の repo には引いた先が無いので、要る中身を本文に書く。SSoT pin の宣言と `references/design-notes/` は実行時に読まないので対象外（GitHub issue #726。`validate_plugin_quality.py` の repo-local-ref が warning で知らせる）
- skill の本文に bash を書き下ろさず、プラグインの `scripts/` へ寄せる（`lib/` に共通処理を置いてよい）
- プラグイン内部の doc（SKILL.md / references/ / README）に doc-freshness の frontmatter を付けない（鮮度は版と CHANGELOG と pre-commit で管理しているので、`last-validated` は恒常的に stale になる）

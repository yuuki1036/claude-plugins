---
description: "経営層に出す計画書・報告書の組み立て（節・表の行・文量・章どうしの論理・節ごとの粒度）を、前例の文書（前回の計画書・振り返り）と突き合わせて見直す。読み手役のエージェントに承認の判断と質問を出させ、直すかは指摘ごとに 1 件ずつ決める。語句の推敲は writing-polish。 トリガー: 「計画書の構成を見直して」「報告書の構成レビュー」「前回の計画書と比べて」「部長の目線で読んで」「/structure-review」 引数: <文書のパス | テキスト> [--prev <前回の計画書・報告書>] [--retro <前回の振り返り>] [--ref <仕様書・決定記録>] [--reader <読み手の役職>]"
user_invocable: true
argument-hint: "<文書のパス | テキスト> [--prev <前回の計画書・報告書>] [--retro <前回の振り返り>] [--ref <仕様書・決定記録>] [--reader <読み手の役職>]"
allowed-tools:
  - Read
  - Edit
  - AskUserQuestion
  - Agent
---

`structure-review` スキルを実行して、計画書・報告書の組み立てを見直す。

対象: $ARGUMENTS

このセッションの effort: `${CLAUDE_EFFORT}`（SKILL.md の「effort による深さ」の表はこの値で引く。SKILL.md は Read で読むので、SKILL.md の側では変数が展開されない）

手順は `${CLAUDE_PLUGIN_ROOT}/skills/structure-review/SKILL.md` を `Read` して従う（Glob で探さず、この絶対パスを `Read` する。記憶から手順を再現しない）。提示の記法は `${CLAUDE_PLUGIN_ROOT}/skills/writing-polish/references/presentation-guide.md`、削るときの歯止めと想定読者は同じディレクトリの `tone-guide.md` を、SKILL.md の手順の中で `Read` する。

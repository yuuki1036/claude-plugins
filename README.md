# claude-plugins

## Install

```text
/plugin marketplace add yuuki1036/claude-plugins
/plugin install <name>@yuuki1036-claude-plugins
```

Marketplace ID: `yuuki1036-claude-plugins`

Plugin list: [INDEX.md](./INDEX.md)

## マシンごとの既定値

プラグインの動きの既定値は、`~/.config/yuuki1036-claude-plugins/defaults.json` でマシンごとに変えられる。そのマシンで使うすべてのリポジトリに効く。

```json
{ "show_guide": false, "pr_draft_default": false }
```

| 項目 | 決めること | 使うプラグイン | リポジトリの設定 | どちらにも無いとき |
|---|---|---|---|---|
| `show_guide` | 読み合わせで読み順ガイドを表示するか | dev-workflow・feature-dev・issue-workflow | `.claude/review-guide.json` | feature-dev と issue-workflow は聞く。dev-workflow は表示する |
| `pr_draft_default` | PR を draft で作るか | dev-workflow | `.claude/dev-workflow.json` | 利用者の `~/.claude/CLAUDE.md` に draft か ready の指定があれば従い、無ければ draft で作る（ready で作るなら `false` を書く） |

値は、次の順で最初に見つかったものを使う。

1. その会話での利用者の指示
2. リポジトリの設定（作業ツリー、メインのチェックアウトの順。項目の名前は上の表と同じ）
3. マシンの設定
4. プラグインの既定

`pr_draft_default` では、CLAUDE.md などのリポジトリの規約に draft か ready の指定があれば、その指定を設定より優先する。ただし、リポジトリの設定が `true` か読めないときに PR 本文の確認を省く回は、規約が ready でも draft で作る（会話で ready を指示した回を除く）。設定がどちらにも無いときは、プラグインの既定より先に、利用者の `~/.claude/CLAUDE.md` の指定を見る。

- 設定を使った回は、従ったファイルのパスを示す
- 項目が書いてあるのに読めないとき（JSON の誤り・真偽値でない値など）は、設定なしとみなさずに伝える。リポジトリの設定を読めない回は、マシンの設定へは進まない。`.claude/review-guide.json` は、項目が書かれていなくても、JSON が誤っていれば（空のファイルを含む）読めないとみなす
- PR 本文の確認を省く設定（`~/.config/dev-workflow/pr-approval.json`）と、公開先への送信を止める設定（`~/.config/guardrail-protect/`）は、このファイルには書けない

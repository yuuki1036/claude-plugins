# skill の frontmatter の effort が効く条件の実測（GitHub #631）

skill の frontmatter に書いた `effort:` がいつ効き、`${CLAUDE_EFFORT}` がどの値になるかを、使い捨てのプラグインで測った
（2026-12-25、Claude Code 2.1.355）。結果は 3 つ。

- 同名の command が無い skill では、frontmatter の effort がセッションの effort を上書きする
- 同名の command があるプラグインの skill では、SKILL.md の frontmatter の effort は効かない。スラッシュコマンドでも `Skill` でも、呼ばれるのは command の側になる。別名の command から SKILL.md を読ませたときも同じで、command の frontmatter に書いた effort のほうが効く
- 本文の `${CLAUDE_EFFORT}` と Bash の環境変数 `CLAUDE_EFFORT` は、どちらも上書き後の値になる

## 公式 docs の記述

2026-12-25 に、code.claude.com の skills・model-config・sub-agents・env-vars・hooks のページを読んだ。長いページには取得ツールの要約で読んだ箇所があり、末尾まで読めていないページもある。

- skill の `effort` は、セッションの effort を上書きする。効くのは、そのターンの残りの間。これより優先されるのは環境変数 `CLAUDE_CODE_EFFORT_LEVEL`。設定の `maxEffortLevel` と組織の上限も、skill の effort を抑える
- effort を指定しない subagent は、そのターンの skill の `effort` を引き継ぐ
- Bash の環境変数 `CLAUDE_EFFORT` には、サブプロセスを起動した時点の effort が入る。モデルが effort に対応するときだけ設定される（env-vars）。hook の入力の `effort.level` と同じ値で、`effort.level` は skill や subagent の effort を含む（hooks。要約で読んだ）
- `.claude/` の下では、skill と `.claude/commands/` のファイルが同名なら skill が使われる（skills）
- 次の 3 つは、読んだ範囲に記述が見つからなかった
  - 本文の `${CLAUDE_EFFORT}` が上書きの前後どちらの値になるか
  - スラッシュコマンドと `Skill` での effort の違い
  - プラグインの `commands/` と `skills/` に同じ名前があるときの扱い

## 測り方

使い捨てのプラグインに次の skill を置いた。本文はどれも、`${CLAUDE_EFFORT}` を書いた 1 行と、Bash で `printenv CLAUDE_EFFORT` を実行する指示だけにした。

| skill | SKILL.md の effort | 同名の command | command の effort |
|---|---|---|---|
| `plain` | なし | なし（別名の `alias-eff` がある） | `low` |
| `solo` | `low` | なし | - |
| `pair` | `low` | あり | なし |
| `cmdeff` | `low` | あり | `low` |
| `upsolo` | `high` | なし | - |
| `uppair` | `high` | あり | なし |
| `aliased` | `low` | なし（別名の `alias-cmd` がある） | なし |
| `mid` | `medium` | なし | - |
| `reff` | `low` | なし | - |

command の本文には、このリポジトリの同名の command と同じく、`${CLAUDE_PLUGIN_ROOT}/skills/<name>/SKILL.md` を Read する 1 行を置き、その前に `${CLAUDE_EFFORT}` を書いた 1 行を足した。`reff` は、SKILL.md から `references/` のファイルを Read させ、そのファイルに同じ本文を置いた。

```bash
env -u CLAUDE_EFFORT -u CLAUDE_CODE_EFFORT_LEVEL claude -p '/efftest:solo' --model claude-haiku-5-5 --effort high \
  --setting-sources project --strict-mcp-config --plugin-dir <使い捨てのプラグイン> \
  --allowedTools "Bash(printenv CLAUDE_EFFORT)" Skill Read --output-format stream-json --verbose
```

- `Skill` で呼ぶ回は、プロンプトで「Skill ツールで `efftest:solo` を呼び、その指示に従って」と頼んだ
- 値は、モデルの返答ではなく記録から取った。環境変数は Bash の出力、本文の変数は transcript に注入された本文、モデルに渡った effort は transcript の assistant の行の `effort`
- 各条件を 3 回ずつ、計 78 回。費用は合わせて 1.07 ドル相当（`total_cost_usd` の合計。プラン枠の消費の目安で、請求額ではない）

## 結果

どの条件も、3 回とも同じ値だった。「呼んだ後の effort」は、環境変数 `CLAUDE_EFFORT` と transcript の `effort` の値（2 つは全部の回で一致した）。

| モデル | セッション | skill | 呼び方 | 呼んだ後の effort | 注入された本文の `${CLAUDE_EFFORT}` |
|---|---|---|---|---|---|
| Haiku 5.5 | `high` | `plain` | スラッシュ / `Skill` | `high` | `high` |
| Haiku 5.5 | `high` | `solo`（low） | スラッシュ / `Skill` | `low` | `low` |
| Haiku 5.5 | `high` | `pair`（low、command あり） | スラッシュ / `Skill` | `high` | `high`（command の本文） |
| Haiku 5.5 | `high` | `cmdeff`（command にも low） | スラッシュ / `Skill` | `low` | `low`（command の本文） |
| Haiku 5.5 | `high` | `aliased`（low） | スラッシュ / `Skill` | `low` | `low` |
| Haiku 5.5 | `high` | `alias-cmd`（`aliased` を Read させる command） | スラッシュ / `Skill` | `high` | `high`（command の本文） |
| Haiku 5.5 | `high` | `alias-eff`（low。effort の無い `plain` を Read させる command） | スラッシュ / `Skill` | `low` | `low`（command の本文） |
| Haiku 5.5 | `high` | `reff`（low） | `Skill` | `low` | `low` |
| Haiku 5.5 | `medium` | `upsolo`（high） | スラッシュ / `Skill` | `high` | `high` |
| Haiku 5.5 | `medium` | `uppair`（high、command あり） | スラッシュ / `Skill` | `medium` | `medium`（command の本文） |
| Opus 5.6 | `high` | `solo`（low） | スラッシュ / `Skill` | `low` | `low` |
| Opus 5.6 | `high` | `pair`（low、command あり） | スラッシュ / `Skill` | `high` | `high`（command の本文） |

- `Skill` で呼ぶ回は、`Skill` を呼ぶ応答まではセッションの effort で動き、その次の応答から変わる
- Read で読んだ SKILL.md の `${CLAUDE_EFFORT}` は、どの回も展開されずに文字のまま残った（`pair`・`cmdeff`・`uppair`・`alias-cmd`・`alias-eff`）。`references/` のファイルでも同じだった（`reff`）
- 同じターンで `solo` の後に `plain` を `Skill` で呼ぶと、`plain` も `low` で動いた（3 回とも）。上書きは skill の手順が終わっても続く
- 同じターンで `solo` の後に `mid`（medium）を `Skill` で呼ぶと、`mid` は `medium` で動いた（3 回とも）。後から呼んだ skill が自分の effort を持てば、その値に変わる
- `solo` を呼んだ次のターンは `high` に戻った（3 回とも）

## 実際のセッションの記録

m1 に残っている transcript（2026-06-27 から 2026-12-25。subagent は除き、重複した呼び出しは 1 回に数えた）で、`Skill` を呼んだ応答と次の応答の `effort` を比べた。Claude Code の版は複数にまたがる。表は、呼ぶ前が `high` か `xhigh` で、次の応答がある回だけを数えた。

| skill | 同名の command | SKILL.md の effort | 回数 | 次の応答 |
|---|---|---|---:|---|
| `dev-workflow:git-commit-helper` | なし | `medium` | 46 | 46 回とも `medium` |
| `dev-workflow:pr-creator` | なし | `medium` | 2 | 2 回とも `medium` |
| `bdd-spec:create-spec` | なし | `medium` | 2 | 1 回は `medium`、1 回は変わらず |
| `writing-polish:writing-polish` | あり | `medium` | 133 | 132 回は変わらず、1 回は `medium` |
| `code-review:self-review` | あり | `high` | 65 | 61 回は変わらず、3 回は `xhigh` から `high`、1 回は `xhigh` から `medium` |

- 使い捨てのプラグインの結果と合わない回が 6 回ある（`create-spec` 1 回、`writing-polish` 1 回、`self-review` 4 回）。`self-review` が `high` になった 3 回は、2026-08-18 から 2026-08-28（2.1.229・2.1.241・2.1.246）。6 回とも理由は調べていない。利用者が途中で effort を切り替えた回と、古い版で挙動が違った回を、記録からは区別できない
- `git-commit-helper` の 46 回のうち、40 回は次のターンで `medium` から戻り、6 回は記録の終わりまで `medium` だった。同じターンの途中で戻った回は無い。呼んだ後、次の `Skill` か利用者の発話までに続いた応答は、中央値で 8
- 直近 30 日に限ると、`git-commit-helper` は 9 回、`pr-creator` は 1 回で、どれも `medium` に変わった

## このリポジトリの skill への当てはめ

eab3b0be の `skills/*/SKILL.md` は 55 本で、うち 51 本が frontmatter に effort を持つ。次の表は、この 51 本の内訳。

| | 本数 | frontmatter の effort |
|---|---:|---|
| 同名の command がある | 35 | 効かない。`commands/` の frontmatter に effort を書いたものは無いので、セッションの effort で動く |
| 同名の command が無い | 16 | skill の名前で呼べば効く。別名の command（`bdd-spec-evaluate` など）から SKILL.md を Read で読む回は効かない |

51 本のうち 21 本は、SKILL.md の本文に `${CLAUDE_EFFORT}` も持つ。

- 17 本は同名の command がある。frontmatter の値は効かず、Read で読む本文の変数も展開されない
- 4 本（`evaluate-spec`・`worktree-gc`・`cc-catch-up`・`claude-md-improver`）は同名の command が無い。skill の名前で呼ぶと `${CLAUDE_EFFORT}` がいつも frontmatter の値になるので、本文の分岐はその値の側にしか入らない（`CLAUDE_CODE_EFFORT_LEVEL` か effort の上限があるときを除く）

issue にあった「self-review の frontmatter は high なのに、計測の記録は medium が大半」という食い違いは、この結果と矛盾しない。`self-review` には同名の command があるので、frontmatter の high は効かず、セッションの effort で動く（合わない 3 回は「実際のセッションの記録」に書いた）。ただし、記録の `effort` はオーケストレーターが書く値で、実際の effort と一致しているかは確かめていない。

## 測っていないこと

- `.claude/` の下の skill と command（測ったのはプラグインだけ。同名のときの扱いは、docs ではプラグインの結果と逆になる）
- 対話のセッションでの本文の変数と環境変数の値（使い捨てのプラグインの回は、どれも `claude -p`）
- `CLAUDE_CODE_EFFORT_LEVEL` か effort の上限を設定したとき（docs の記述だけを確かめた）
- subagent が skill の effort を引き継ぐか（同上）
- `context: fork` を持つ skill

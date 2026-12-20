# CLAUDE.md の振り分け（常駐コンテキストを減らす / GitHub #694）

ルートの `CLAUDE.md` は、作業の内容にかかわらず毎セッション読み込まれる。公式 docs（https://code.claude.com/docs/en/memory ）は 1 ファイル 200 行未満を勧め、Claude Code のチームの記事（https://claude.dev/blog/rethinking-claude-code-best-practices/ の「Remove unnecessary instructions」節）は、たいてい消せるものとして、コードの説明・強調・手順の説明・ツールで確かめられること・前のモデルのときの失敗への手当てを挙げている。2026-12-20 に、この基準で旧 `CLAUDE.md` の節と項目を 1 つずつ振り分けた。本書はその表と理由。

## 前後の値

| | 行 | バイト | 文字 |
|---|---|---|---|
| 前（origin/main 430dc42b） | 334 | 62,817 | 36,700 |
| 後（最初の PR のマージ時点 f5dfe5db） | 113 | 19,068 | 10,727 |
| 冒頭に目的と測り方の文を足した後 | 113 | 19,510 | 10,959 |

文字数は `LC_ALL=en_US.UTF-8 wc -m` で数えた（C ロケールの `wc -m` はバイト数を返す）。

## 振り分けの基準

- 消す: コードや設定を 1 ファイル・1 コマンドで引けば分かるもの（ディレクトリ構成・スクリプトの説明・CLI の使い方）。モデルの既定の挙動を変えない文（`docs/skill-writing.md` の no-op テスト）
- 検査名だけを残す: 既に検査が止めるもの。auto mode も `CLAUDE.md` を読むので、規則は普通の文で 1 つ残す
- `.claude/rules/` に `paths:` 付きで移す: 特定のファイルを触るときだけ要る規範。該当するファイルを Read / Write / Edit したときに読み込まれる
- `docs/` へのポインタにする: 特定の作業でだけ要る手順と詳細
- 残す: どのファイルを触るときにも要る規範。理由を同じ文に置く

前のモデルのときの失敗への手当てにあたる項目は、failure-journal の journal と candidates で同じ型がまだ記録されるかを見た。`set -e` の罠は 9 月以降の記録に無い（起きていない）。委譲した検証の副作用と、断定・未読のまま書く・構造を確かめずに集計する、の 4 つは 10〜11 月にも記録がある（起きている）。

## 節ごとの振り分け

| 旧の節・項目 | 行き先 | 理由 |
|---|---|---|
| リポジトリ構造（112 行） | `CLAUDE.md`「置き場所の規約」（約 10 行） | 個々のスクリプト・テスト・workflow の説明はファイルの冒頭 docstring と構成から引ける。残したのは、どこに何を置くかの決まり（正本と複製・`.claude/` が配布物でないこと・opt-in の宣言ファイル）だけ |
| プラグイン一覧の表 | 残す | `validate_ssot.py` が表の名前のセルを plugin.json のプラグイン名と照合する（記載漏れだけを見る） |
| セットアップ | 残す | `core.hooksPath` と jsonschema / pyyaml の必要は、コードを読んでも分からない |
| コマンド（`claude plugin install` / `tag` / `prune`） | 消す | CLI の使い方で、この repo の規約ではない。バージョンバンプの手順は「コミット規約と版」へ |
| コミット規約・CHANGELOG 規約 | `CLAUDE.md`「コミット規約と版」 | 版に関わる規範（bump と CHANGELOG・上げ幅・`vNEXT`・marketplace と `_requirements` の同期）を 1 節にまとめた。どれも pre-commit か `validate-ssot.sh` が止めるので、規則を 1 文ずつ残した |
| コードコメントの規約 | `.claude/rules/code-comments.md`（コードのファイル） | 適用範囲がコード内コメントに限られる。区間は正本の byte 一致の複製のまま移し、`validate_plugin_quality.py` の消費サイトの一覧と正本の説明を直した |
| プラグイン開発ルール | 一部を残し、skill に関わるものを `.claude/rules/skills.md` へ | 独立性・固有情報・`${CLAUDE_PLUGIN_ROOT}`・追加前の判定・backend 分岐はどの作業にも効く。description・allowed-tools・AskUserQuestion・`${CLAUDE_EFFORT}`・doc-freshness の frontmatter は skill / command を書くときだけ要る |
| ルール配置の意思決定 | 残す | 新しい規則を足すたびに効く判断の順序 |
| コスト×精度パイプライン設計指針 | 残す（短くした） | 世代と単価の詳細・`CLAUDE_CODE_SUBAGENT_MODEL` の扱いは `docs/pipeline-design.md` にあるのでポインタにした。足場 3 種の見出しから世代名を外した（中身は現行世代でも有効） |
| Event Bus 規約（イベント表を含む） | `docs/event-bus.md` へ。`CLAUDE.md` には命名と subscriber の絞り方だけ | イベント表は publish を実装・変更するときだけ要る。`validate_plugin_quality.py` の event-bus-sync の読み先を `docs/event-bus.md` に直した |
| Shared State 規約 | `CLAUDE.md`「Event Bus と Shared State」（1 文） | 詳細は既に `docs/shared-state.md` にある |
| 品質チェック | 残す（短くした） | Stop hook がいつ何を注入するかは `auto-quality-check.sh` に書いてある。注入を初回だけにする理由（ループした実例）は残した。evals と plugin eval は `.claude/rules/evals.md` へ |
| ブランチ運用 | 残す | ルールセットと deny が機械で止めるが、auto mode が読むので規則を普通の文で残す。auto-merge の経路はコードから読めない |

## Gotchas の振り分け

| 旧の項目 | 行き先 | 理由 |
|---|---|---|
| marketplace.json の同期忘れ | 「コミット規約と版」に 1 文 | `validate-ssot.sh` が止める |
| hooks の stdin 消費 / stdout / safe-hook.sh の同期 | `.claude/rules/hooks.md` | hook を書くときだけ要る。safe-hook の同期は検査が止める |
| routing-axes の同期 | 消す（「置き場所の規約」の `lib/` の 1 文にまとめた） | 検査が Critical で止め、正本の冒頭に消費サイトの一覧がある |
| SSoT pin | 残す（短くした） | md の言い換えはどのプラグインにもあり、打ち直しが明示操作であることは検査の出力だけでは分からない。記法は `docs/ssot-pin.md` |
| バージョンバンプ忘れ / `_requirements` の同期忘れ | 「コミット規約と版」 | pre-commit と `validate-ssot.sh` が止める |
| hook_harness.py でテストする | `.claude/rules/hooks.md` | hook のテストを書くときだけ要る |
| `set -e` の 2 項目・日本語の直前の変数展開・jq の `//` | `.claude/rules/shell.md` | シェルを書くときだけ要る。変数展開は `shell-multibyte` が止める。旧の 2 項目が指していた「上のバレット」（`$(... \| grep ...)` の `\|\| true`）は旧本文に無かったので、shell.md に書き下ろした |
| 記録から現在の状態を断定しない | 残す | どの作業でも起き、10〜11 月にも記録がある |
| 機構・守備範囲・原因を書く前に読む | 残す | 同上 |
| 未知のデータは 1 件ダンプする | 残す | 同上 |
| hooks.json の if: / matcher に単独依存しない / args の exec 形式 / terminalSequence | `.claude/rules/hooks.md` | hook を書くときだけ要る。直った CC の不具合の経緯（2.1.191 / 2.1.195 / 2.1.243）は外した |
| `${CLAUDE_EFFORT}` / Agent の結果は完了通知で届く / command と skill が同名 | `.claude/rules/skills.md` | skill・command を書くときだけ要る。同名の対は数え直して「11 プラグイン 37 スキル」に直した |
| evals は 2 種類 / evals の README の Gotchas | `.claude/rules/evals.md` | eval を回す・直すときだけ要る |
| 版ラベルは `vNEXT` | 「コミット規約と版」 | プラグイン配下のどのファイルにも効く。bump 済みの残りは検査が止める |
| 散文に `>=` / `<=` を書かない | `.claude/rules/shell.md` | 当たるのは `.sh` の散文だけ |
| 新しい lint / 検証ロジック / 環境の不在に頼らない / テストの置き場所 | `.claude/rules/tests.md` | 検証スクリプトとテストを書くときだけ要る |
| 委譲した検証の副作用を見る | 残す（短くした） | 10 月にも記録があり（起きている）、Edit / Write でツリーを書き換える経路は機械で判定できないので残した |
| 回帰テストは CI でしか見えない | 残す | どの変更でも、コミットが通ってもテストが落ちうる |
| 版の上げ幅は変更ファイルの種類で決める | 「コミット規約と版」 | pre-commit は bump の有無しか見ないので、規則として残す |

## 言い切りの行の行き先

「しない」「必ず」の行のうち、機械が既に止めるもの: main への直接 push（ルールセット）・PR の即時マージ（`.claude/settings.json` の deny）・バージョンバンプと CHANGELOG（pre-commit）・marketplace と `_requirements` の同期（`validate-ssot.sh`）・複製の一致と `vNEXT` の残り・トリガーフレーズ・同名 command の Read の行（`validate_plugin_quality.py`）・hook スクリプトの直接実行（guardrail-protect）。どれも `CLAUDE.md` か `.claude/rules/` に普通の文を 1 つ残した。新しい検査は足していない。

## 後の値

常駐する `CLAUDE.md` は行で 34%、文字で 29% になった。`**` は 278 個から 2 個に減った。

`.claude/rules/` へ移した規約は常駐しない。該当するファイルを開いたときだけ読み込まれる。

| ファイル | 行 | バイト | 文字 |
|---|---|---|---|
| `.claude/rules/code-comments.md` | 30 | 2,630 | 1,224 |
| `.claude/rules/evals.md` | 14 | 1,630 | 954 |
| `.claude/rules/hooks.md` | 20 | 3,204 | 2,074 |
| `.claude/rules/shell.md` | 16 | 2,489 | 1,313 |
| `.claude/rules/skills.md` | 22 | 4,201 | 2,321 |
| `.claude/rules/tests.md` | 16 | 3,052 | 1,586 |

## 続く変更で直したこと

最初の変更（#724）に入れなかった次の 2 つは、版を上げる続きの変更で直した。

- CLAUDE.md の冒頭に、この repo が何を減らそうとしていて何で測るかを書いた（文面は 2026-12-20 に利用者が決めた）
- プラグイン配下にある、消えた CLAUDE.md の節への参照を移り先へ直した。`.claude/rules/` の規約は、code-review の `triage-signals.sh` が reviewer に渡す規約の一覧に、`paths:` が変更ファイルに当たるものと `paths:` を持たないものを足す（層の規約シグナルの照合の相手には入れない）。`.claude-plugin/lib/doc_locate.py` はそれを rule 種別に数える。「コスト×精度パイプライン設計指針」の節は CLAUDE.md に残したので、その節を指す参照は変えていない。`.claude/designs/` の設計書は書いた時点の記録なので、この変更で触った設計書の参照だけを直した

## SessionStart の注入

プラグインが SessionStart で注入する文も毎セッション常駐する（compaction の後にも入れ直される）。値は hook_harness で隔離して叩いて測った。前と後は、同じ置き場に写したプラグインで比べた（規約の中のスクリプトのパスは、置き場で長さが変わる）。project-hub は hub の状態の写しで、変更の前と後の `hub.py` を比べた。

| プラグイン | 前 | 後 | 変えたこと |
|---|---|---|---|
| project-hub（hub のセッションだけ） | 17,727 B | 15,239 B | state.md の sub の表に、閉じた sub の行を出さず件数だけ載せる。journal が増えず、未取り込みの件数も state.md のままの回は、生成後の節を出さない |
| issue-workflow | 7,379 B | 6,183 B | 規約から、skill の description とスクリプトの docstring が持つ手順の説明（skill の一覧・コマンド例・提案の雛形）を外した |
| doc-freshness（opt-in のプロジェクトだけ） | 1,215 B | 1,150 B | stale 通知に並べる doc を、閾値を超えた日数の多い順に 5 件までにし、残りは件数だけにした。この repo の今の stale は 7 件で、並べるのを 5 件に切った分だけ減った。件数が増えても 5 行で止まる |
| failure-journal | 4,068 B | 4,068 B | 変えていない。自己訂正を拾えるのは Claude 自身だけで、規約の型の失敗は 10〜11 月にも記録がある（起きている）。prompt-audit も 2 本とも常駐が要ると判定した |

件数が 0 の通知: issue-workflow の放置 Issue と、failure-journal の未レビューの候補は、0 件なら節ごと出さない。project-hub は上のとおり直した。spec-advisor（968 B）は、この issue では変えないと利用者が決めた（2026-12-20）。

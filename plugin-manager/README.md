# plugin-manager

インストール済みプラグインの管理ユーティリティ。一括更新と、後から追加された自作プラグインの取りこぼし通知、動いているセッションへの更新通知（読んだ skill より新しい版が入ったら SKILL.md の読み直しを促す）を行う。

## コマンド

| コマンド | 説明 |
|---------|------|
| `/update-all` | **自作プラグインのみ**を最新版に一括更新（デフォルト） |
| `/update-all --all` | インストール済みの全プラグインを更新（マーケットプレイスを持たないものは除く） |

`/update-all` は「自作マーケットプレイス」（このコマンドが属するマーケットプレイス）に絞って更新する。全件更新したい場合のみ `--all` を付ける。更新後は Before/After バージョンと更新済みプラグインの CHANGELOG 抜粋を結果テーブルで報告する。マーケットプレイスを持たないプラグイン（組み込みの `@builtin`、`~/.claude/skills/` の `@skills-dir` など）は CLI で更新できないので、`--all` でも対象にしない。

途中の確認に失敗した回は、結果の表に「未確認」と出す（GitHub #890）:

- マーケットプレイスの一覧を取り直せなかった（通信や認証のエラーなど）: 更新は続け、版が変わらなかったものを「未確認」と出す。報告の先頭に、失敗したマーケットプレイス・理由・やり直すコマンドを出す
- 更新後の版を読めなかった: 1 回だけ取り直し、それでも読めなければ `claude plugin list` で確かめるよう添える

**mods が有効な環境（Claude Code 2.1.287 以降）では、モデルを呼ばずにその場で実行する**（`hooks/update-all.ts`）。手順は同じで、トークンを使わず、手順の取り違えも起きない。実行中は状態行に進み具合が出る。mods が無効な環境・`claude` CLI を呼べない環境では、今までどおりモデルが手順を実行する。

更新は `claude plugin update` で行い、保存した userConfig（秘密の値を含む）・プラグインのデータ dir・無効にしてある状態は更新の後も残る。新しい版で無くなった項目の値は `settings.json` にそのまま残る。版が同じなら更新しないので、作者が版を上げずに変えた中身は届かない。取り直すには手で `claude plugin uninstall` → `install` を実行する（保存した設定は消える）。

更新実行時、自作マーケットプレイスに登録済みだが未インストールのプラグインがあれば併せて通知する（後発追加の取りこぼし防止。deprecated（`_superseded_by` 付き）は提案から除外。`update-all` は更新専用のため自動導入はしない）。

## deprecated プラグインの自動移行（auto-migrate）

marketplace エントリに `_superseded_by: "<後継名>"` を持つ deprecated プラグインがインストールされている場合、`/update-all` は更新の代わりに**自動移行**する:

1. 旧プラグインの入っている scope・プロジェクトごとに、後継プラグインを install（同じ場所に install 済みなら省く）
2. 同一後継を持つ deprecated 群を全て uninstall
3. 後継の install に 1 か所でも失敗したら旧プラグインには触らず、そのまま更新の対象にする（uninstall は利用者が保存した設定も消すので、後継が入るまで外さない）

併存が禁止されているプラグイン群（hook 二重発火・トリガー衝突）をまとめて入れ替えるための機構。旧プラグインの設定値は後継へ引き継がない。`~/.claude/plugin-manager/config.json` の `auto_migrate: false` で無効化できる（既定は有効）。

## SessionStart 通知

セッション開始時に `check-missing-plugins.sh` hook が「ほぼ全部 install しているマーケットプレイス」の未インストールプラグインを軽く通知する。`install_ratio`（そのマーケットプレイスの install 済み割合）が閾値（既定 0.8）以上のマーケットプレイスのみ監視対象とし、一部しか install していない巨大マーケットプレイスからの通知爆発を防ぐ。

## 動いているセッションへの更新通知

1 つのセッションを何日も動かし続けると、プラグインを更新した後も、最初に Read した版の SKILL.md の手順で進み続ける（`/update-all` の後も再起動しない限り、会話の中の手順は古いまま）。`stale-skill.sh` hook がこれを知らせる:

1. **記録**（PostToolUse の Read / Skill）: `~/.claude/plugins/cache/<marketplace>/<plugin>/<version>/` の下のファイルを Read したら、その版を記録する（`skills/<name>/SKILL.md` なら skill ごとに）。Skill で呼んだ skill は、呼んだ時点のインストール済みの版を記録する（Read で記録した版は上書きしない）。subagent・in-process teammate の Read（stdin に `agent_id` があり、`session_id` は main と同じ）も記録するが、Skill と同じく記録済みの版は上書きせず、まだ記録の無いプラグイン・skill だけ書く（fork の取り込み前の分は、Skill と同じく transcript に写った親の Read の版を優先する）。`agent_id` で外さないのは、プロンプトに本文を貼らずパスだけ渡して agent に読ませる使い方で、agent が読んだ skill の記録が抜けるため。記録はセッション単位で agent ごとには持たないので、sub が先に読んだ版は main が読んでいなくても main の記録になり、記録済みの後に sub だけが新しい版を読んでも main の記録は古いまま残る（GitHub issue #542）
2. **通知**（UserPromptSubmit・SessionStart の resume / compact / fork）: 記録した版と `installed_plugins.json` の版が違えば、新しい版の SKILL.md のパスと、旧版より新しい CHANGELOG の見出し（最大 5 行）を注入する。読み直したら、新しい版で足された手順のうち今の作業に効くものは利用者に確かめずに済ませ、後から戻しにくい変更だけ聞くよう添える（常設のセッションが自分で追従できるように）
3. 同じプラグインの同じ新版は 1 回だけ知らせる。compaction の後は通知も会話から消えるので、もう一度出す。新しい版の SKILL.md を Read すれば記録が新しくなり、通知は止まる

黙る条件: このセッションでプラグインのファイルを読んでいない（fork したセッションは、transcript に写った親の会話の分も数える）・版が同じ・アンインストール済み・`installed_plugins.json` が無いか壊れている・状態ファイルが壊れているか形式（`schema_version`）が違う（次の Read で記録し直す）・`python3` が無い・subagent の compaction（SessionStart の stdin に `agent_id` がある。sub の `session_id` は main と同じなので、main の通知を sub に出さず、main の状態ファイルにも触らない / GitHub issue #486）。新しいセッション（SessionStart の startup / clear）では知らせない。

状態は `${CLAUDE_CONFIG_DIR:-~/.claude}/plugin-manager/sessions/<session_id>.json`。発言のたびに更新し、14 日以上触れられていないもの（書きかけの一時ファイルを含む）は SessionStart で消す。ただし resume したセッション自身の記録は、通知を出す前には消さない。この版を入れる前から動いているセッションには、記録が無いので届かない。`--resume` / `--continue` では session_id が変わらないので、前の記録をそのまま使う。デスクトップアプリの rewind では session_id が変わる。SessionStart の `source: "fork"` で届く版（CC 2.1.353 で実測）では下の fork と同じように拾い、SessionStart が来ない版（CC 2.1.335 で実測）では記録を引き継げず、通知は出ない。fork したセッションは自分の記録を持たないので、transcript に写った親の会話の Read と Skill の呼び出しから版を拾って知らせる（対話モードの `/branch` では SessionStart のその場で、CLI の `--fork-session` では fork 先の transcript が書かれた後の発言から。同名の command の本文として注入された分はパスが残らないので拾わない）。compaction の後の fork では、compaction が残した attachment（最近読んだ数件のファイルと、対話モードで使った skill）からも拾う。attachment は、transcript に写った Read から記録が取れなかったプラグイン・skill だけを埋める（`/branch` とデスクトップアプリの fork では compaction の前の Read も写るので、そちらを優先する。CLI の `--fork-session` では写らないので attachment が頼りになり、どちらにも残らなかった分は拾わない）。attachment の中で同じプラグイン・skill の版が割れたら最も新しい版を採る。semver でない版が混じるか、どれが新しいか決められない（`1.0.0-rc1` と `1.0.0`）ときは候補（最大の組と semver でない版）を記録し、発言のたびに入っている版と比べる。候補がどれも入っている版と違えば古い版を読んだとして知らせ、候補のどれかが入っている版なら黙る（fork の後に更新が入れば、その後の発言で知らせる）。CLI の `--fork-session` と対話モードの `/branch` は SessionStart の `source: "fork"` で届く。デスクトップアプリの fork は `resume` として届くので、状態ファイルが無く transcript の先頭 5 行の `sessionId` が自分の id と違うことで見分ける。

### hub 系セッションへの読み直し依頼

`/update-all` で project-hub が更新されたら、動いている hub 系のセッション（project-hub の hub のように、ほかのセッションを束ねる常設のセッション）に「新しい版の SKILL.md を読み直す」依頼を送り、送った宛先と送れなかった理由を結果に出す（GitHub #460）。hub はほかのセッションへの連絡や report の取り込みを担うので、古い手順のまま動き続けると影響が大きい。上の hook が知らせるのは hub 自身が次に発言したときだけなので、update-all の側からも頼む。

- 送るのは自作マーケットプレイスの project-hub が更新されたときだけ（2026-11-18 決定。`--all` で入る別マーケットプレイスの同名プラグインは数えない）。user scope に入っていれば、その分が更新されたときだけ送る。ほかのプラグインの skill の更新は、上の hook が各セッションの次の発言で知らせる
- 宛先は project-hub のデータの置き場所（`$PROJECT_HUB_DIR`。無ければ `${CLAUDE_CONFIG_DIR:-~/.claude}/project-hub`）の `<PJ>/` で、`config.json` が `status: active` である PJ の `hub.json` の会話（同じ会話は 1 回だけ）。`session_id` → 会話の ID（`host_session_id`）→ 名前の順に、届くまで試す。hub の会話で `/update-all` を打った回は、自分自身には送らない
- project-hub のファイルは読むだけで、project-hub には依存しない。置き場所が無い環境では何もしない。読むファイルは `docs/shared-state.md` に載せてある

## 設定（任意）

`~/.claude/plugin-manager/config.json` で挙動を調整できる:

```json
{
  "notify_cooldown_days": 7,
  "install_ratio_threshold": 0.8,
  "ignore_plugins": [],
  "ignore_marketplaces": []
}
```

| キー | 既定 | 説明 |
|------|------|------|
| `notify_cooldown_days` | 7 | 同一プラグインの再通知最短間隔（SessionStart 通知のみ） |
| `install_ratio_threshold` | 0.8 | 監視対象マーケットプレイスの install 済み割合の閾値（SessionStart 通知のみ） |
| `ignore_plugins` | `[]` | 個別プラグイン無視リスト（`name@marketplace`） |
| `ignore_marketplaces` | `[]` | マーケットプレイスごと無視リスト |

`ignore_plugins` / `ignore_marketplaces` は SessionStart 通知と `/update-all` の未インストール検出の両方で尊重される。`notify_cooldown_days` / `install_ratio_threshold` は SessionStart 通知のみに適用され、明示実行の `/update-all` では毎回検出する。

通知の cooldown 管理 state は `~/.claude/plugin-manager/state.json` に自動生成される。

## インストール

```bash
claude plugin install plugin-manager@yuuki1036-claude-plugins
```

# Changelog

形式は [Keep a Changelog](https://keepachangelog.com/ja/1.0.0/) に基づく。

## [1.11.14] - 2027-01-02

### Fixed

- **`/update-all` が、マーケットプレイスの一覧を取り直せなくても「変更なし」と報告していたのを直した**（GitHub issue #890）。通信に失敗して一覧を取り直せないと、`claude plugin update` は版を変えずに成功で終わるので、古い版を使い続けていることに気づけなかった（CC 2.1.358 で、通信を失敗させて実測）。更新は続けたうえで、報告の先頭に、失敗したマーケットプレイスの名前・理由・やり直すコマンドを出し、「変更なし」の代わりに「未確認（一覧を取り直せなかった）」と出す。手順書と mod の両方を直した
- 更新後の一覧を読めない回（`installed_plugins.json` が壊れていて、CLI が組み込みなどだけを返す回を含む）に、全件が「エラー」になり、入っているプラグインが「未インストール」に並んでいたのを直した。1 回だけ取り直し、それでも読めなければ、`update` が成功したものを「未確認（更新後の版を読めなかった）」と出して、「未インストール」の節は出さない
- `claude plugin update` が一覧をさらに新しくした回に、更新できたプラグインが「未反映」と出ることがあったのを直した。`update` の後に一覧を読み直して比べる
- `--all` の対象と件数から、マーケットプレイスを持たないプラグイン（組み込みの `@builtin`、`~/.claude/skills/` の `@skills-dir`、`@inline`、`@synced`）を外した。CLI では更新できず、毎回「エラー」と出ていた

## [1.11.13] - 2027-01-02

### Fixed

- **`/update-all` で更新すると、保存した userConfig が消えて既定に戻るのを直した**（GitHub issue #881）。更新を `claude plugin uninstall` → `install` から `claude plugin update <name@marketplace> --scope <scope>` に替えた。手順書と mod の両方を直した。uninstall は `pluginConfigs` の値のほかに、秘密の値とプラグインのデータ dir も消す。install は無効にしてあったプラグインを有効に戻す（CC 2.1.358 で、隔離した設定を使って実測）。`update` ではどれも残り、版も上がる。1.2.0 で `update` をやめた原因の CLI のバグは記録が無く特定できないが、反映されなかった回は Phase 4 の突き合わせが「未反映」として出す。`update` が失敗しても再インストールへは回さない
- uninstall の前に値を控えて戻す案は採らなかった。秘密の値は CLI で読み出せず、データ dir と無効の状態も別に戻す必要がある。再インストールをやめた代償として、新しい版で無くなった項目の値は `settings.json` に残り、作者が版を上げずに変えた中身は届かなくなる（再インストールでは取り直していた）
- 同じプラグインが複数の scope やプロジェクトに入っているとき、1 件ずつ更新し、前後の版も 1 件ずつ比べる。project / local scope のものは、入れた先のプロジェクトで実行する（ほかの場所からでは、別のプロジェクトの分が更新される）。結果の表には scope とプロジェクトを添える。以前は user scope に入れ直していた
- エラー・未反映のプラグインには、手で実行するコマンドと場所を添える。入れた先のディレクトリが消えているもの（消した worktree など）は更新せず「対象外」とし、記録の片付け方を出す
- **deprecated プラグインの移行で、後継の install に失敗すると旧プラグインの設定値が消えるのを直した**。順序を「後継を install → 旧を uninstall」に替え、失敗した回は旧プラグインを残して更新の対象にする。旧プラグインを uninstall できなかった回は、移行が終わっていないことを報告に出す
- deprecated プラグインの移行で、後継を旧プラグインと同じ scope・プロジェクトに入れる。以前はいつも user scope に入れていた。旧プラグインも、入っている scope を指定して外す。途中の場所で失敗したら、先に後継が入って併存している場所を報告に出す。managed scope のものは移行しない
- project-hub が user scope に入っていれば、その分が更新された回だけ hub 系セッションへ読み直しを頼む。1 つのプロジェクトの分だけが上がった回には送らない

## [1.11.12] - 2026-12-25

### Changed

- `hooks/scripts/stale_skill.py` で、transcript の行が attachment かを見る判定を 1 か所にまとめた（GitHub issue #630）。fork の取り込みで同じ判定を 2 回通り、条件も揃っていなかった。挙動は変わらない。親の session_id を状態ファイルに残す案は採らなかった。`--resume` / `--continue` では session_id が変わらず（公式 docs と CC 2.1.355 の実測）、自分の記録をそのまま引けるため。README の「resume で session_id が変わる環境」の説明も、実測した内容に直した

## [1.11.11] - 2026-12-20

### Changed

- リポジトリの CLAUDE.md を短くした（GitHub issue #694）。update-all の hook が指していた CLAUDE.md の Gotcha（jq の `//` で真偽値を読まない）は `.claude/rules/shell.md` へ移ったので、参照を直した

## [1.11.10] - 2026-12-08

### Fixed

- **compaction の後の fork で、attachment の版を決めきれないときに古い版を読んだ通知が出なかったのを直した**（GitHub issue #541）。attachment どうしで版が割れ、semver でない版が混じるか、最大の組に版が 2 つ以上ある（`1.1.0-rc1` と `1.1.0`）と最後に読んだ版を決められず、拾っていなかった。候補（最大の組と semver でない版。それより古い semver の版は最後に読んだ版になりえないので外す）を状態ファイルに記録し（`version_candidates` / `skill_candidates`）、発言のたびに入っている版と比べる。候補がどれも入っている版と違えば、どれを最後に読んだにせよ古いので知らせる（旧版として出すのは、semver の最大の組の、辞書順で最初の版）。候補のどれかが入っている版なら、それを最後に読んだかもしれないので黙る。fork の時点では黙った組も、その後に更新が入れば次の発言で知らせる。fork の後に Read した版は候補より優先し、Skill の呼び出しの記録（読んだ証拠ではない）は候補を上書きしない

## [1.11.9] - 2026-12-08

### Fixed

- **compaction の後に CLI の `claude --resume <id> --fork-session` で fork したセッションでも、stale-skill が親の読んだ版を拾うようにした**（GitHub issue #541）。このときの fork 先の transcript は compact_boundary から始まり、compaction の前の Read の tool_use も Skill の注入行も写らない（CC 2.1.337 で実測）。そこで、compaction が残す 2 種類の attachment からも版を取る。compact_file_reference からは、版つきのパスを持つ `filename` を取る。invoked_skills からは、`content` の行頭の `Base directory for this skill:` を取り、無ければ `content` に出る自分のプラグインのキャッシュのパスが 1 つの版だけのときにその版を取る。compact_file_reference は最近読んだファイルの数件しか残らず（8 件読んだ回は 5 件）、invoked_skills は対話モードの compaction だけが書く。どちらにも残らなかった Read は拾えない
- attachment は compaction の時点の写しで、読んだ順に並ばない。そのため attachment の版は、transcript の Read から記録が取れなかったプラグイン・skill にだけ埋める。attachment どうしで版が割れたら semver の最大を採り、semver でない版が混じるか、最大の組に版が 2 つある（`1.0.0-rc1` と `1.0.0`）なら拾わない。版は上がる一方なので、最大が最後に読んだ版になる（割れた版がどれも installed より古い回も知らせる）。compaction の後の `/branch` とデスクトップアプリの fork では compaction の前の Read が写るので、そちらを優先する
- CLI の対話モードの `/branch` は今の拾い方で足りることを測り、docstring に書いた。SessionStart は `fork` で届き、その時点で fork 先の transcript は書き終わっている（compaction の後の `/branch` でも、compaction の前の行まで写る）

## [1.11.8] - 2026-11-29

### Fixed

- **PostCompact の hook の登録と、stale-skill の `compact` モードを外した**（GitHub issue #543）。公式 docs では、PostCompact の hook の plain な stdout は Claude の context に入らない。compaction の後の通知の出し直しは SessionStart（`source: compact`）だけで行う
- PostCompact と SessionStart(compact) が続けて来たときに通知を 2 回出さないための仕組み（`REARM_WINDOW`。120 秒の間は通知済みを消し直さない）も外した。PostCompact が先に走ると、通知は context に入らない PostCompact で出て、印だけが付く。そのため SessionStart(compact) が通知を出さないことがある。今は compaction のたびに SessionStart(compact) で出し直す

## [1.11.7] - 2026-11-28

### Changed

- **stale_skill.py の `# mutation-ok:` で 2 個以上の変異を数なしで外していた 2 行を直した**（GitHub issue #579）。transcript の行を読み飛ばす前段の判定は if を 2 つに分けて等価な読み飛ばしだけを印の行に残し、argv の長さは「2 以上」で比べて境界の変異がテストで落ちるようにした。挙動は変えていない

## [1.11.6] - 2026-11-26

### Fixed

- **subagent の Read が、main の記録済みの版を上書きしないようにした**（GitHub issue #542）。subagent・in-process teammate の Read も PostToolUse の hook を `agent_id` 付きで走らせ、`session_id` は main と同じなので、main の状態ファイルに記録される（m1 の状態ファイル 35 本で、main が読んでいない skill の記録が subagent の Read から入っていた）。記録は続ける（2026-11-26 決定）。プロンプトに本文を貼らずパスだけ渡して agent に読ませる使い方では、`agent_id` で外すと agent が読んだ skill の記録が抜けるため。そのうえで、空でない `agent_id` のある Read は Skill の呼び出しと同じ扱いにし、記録済みの版は上書きせず、まだ記録の無いプラグイン・skill だけ書く。更新の後に起動した subagent が新しい版を読んでも、main の古い版の記録が消えず、読み直しの通知が出る。fork の取り込み前に書いた分には Skill と同じ印を付け、transcript に写った親の Read の版を優先する
- **stale-skill.sh の前段が、状態ファイルのあるセッションでも発言のたびに `head` と `basename` を起動していたのを直した**（GitHub issue #542）。写された transcript かの見分けは、状態ファイルの候補が無いとき（KEEP が空）にだけ走らせる。候補があれば前段は見分けの結果に関わらず python を起動し、自分の状態ファイルが無い回は python が見分け直すので、前段では見分けなくてよい。ファイル名は `basename` を起動せずにパラメータ展開で取る。sessions dir が無ければ、状態ファイルの候補を探す `grep` / `sed` も起動しない

## [1.11.5] - 2026-11-24

### Fixed

- **subagent の compaction では stale-skill.sh が黙るようにした**（GitHub issue #486）。subagent が compaction したときも SessionStart（source: compact）と PostCompact の hook は `agent_id` 付きで走る（CC 2.1.323 で `agent_id` / `agent_type` が渡るようになった）。sub の payload の session_id は main と同じなので、そのまま進むと main の更新通知を sub に出し、main の状態ファイルにある通知済みの印も動かしうる。stdin に空でない `agent_id` の値があれば、状態ファイルの掃除も python の起動もせずに終える

## [1.11.4] - 2026-11-23

### Changed

- **stale-skill の回帰テストを足し、nightly の変異テストで生存した 6 件を解消した**（GitHub issue #522）。挙動は変えていない。4 件はテストで検知する: Skill で呼んだ skill を skill 単位で記録し、Read で記録した旧版を上書きしないこと（通知が skill を名指しすること）/ 写された transcript の 1 行目が JSON でなくても次の行の `sessionId` で見分けること / `message.content` が null の行 / 注入行の content に `text` を持たない要素が混ざる行で例外にならないこと。残る 2 件は等価変異なので、理由を書いた `# mutation-ok:` で外した: transcript の前段の読み飛ばし（外しても後段の判定で同じ結果になる）と、記録の無い状態ファイルを消す `unlink` の `missing_ok`（同じ関数の冒頭の `os.utime` が、ファイルの無い回を例外で先に止める）

## [1.11.3] - 2026-11-21

### Fixed

- **デスクトップアプリで fork したセッションで、stale-skill が親の読んだ版を取り込んでいなかったのを直した**（GitHub issue #517）。アプリは fork した時点で親の transcript を丸ごと新しいファイルへ写し（1 回で書き終わる。写した行の `sessionId` は親のまま）、最初の発言で CLI を `--resume=<fork 先の id>` で起動する。`--fork-session` が付かないので SessionStart は `source: "resume"` で届く。fork 先には状態ファイルも無いので、#487 で入れた取り込み（SessionStart(`fork`) で印を立てる）を通らなかった（CC 2.1.330 のデスクトップアプリで実測）。状態ファイルが無い UserPromptSubmit と SessionStart(`resume`) で、transcript の先頭 5 行の `sessionId` が自分の id と違えば（親から写された transcript）、同じ取り込みを通す。前段（`stale-skill.sh`）も先頭の数行だけで見分けるので、写されていない transcript では毎回の発言で python を起動しない設計は変わらない。親の Read が 1 件も出なかった fork でも記録の無い状態ファイルを残し、次の発言で transcript を読み直さない。compaction の後の fork も、それより前の行まで写るので、今の拾い方で compaction の前の Read まで届く（同じ実測）

## [1.11.2] - 2026-11-21

### Fixed

- **fork したセッションで stale-skill が読み直しの通知を出さなかったのを直した**（GitHub issue #487）。CC 2.1.214 から fork で始まったセッションの SessionStart は `source: "fork"` で届き、hook はそこで return していた。状態ファイルは session_id ごとなので、fork 先には親が読んだ版の記録も無かった。SessionStart(`fork`) で状態ファイルを作って印を立てる。transcript が書かれた後の hook で、transcript に写った親の会話から版を拾って記録し、通知を判定する。拾うのはプラグインのキャッシュのファイルへの Read と、Skill tool が注入した skill の行（`Base directory for this skill:` のパスに版が入っている）。SessionStart と最初の UserPromptSubmit の時点では fork 先の transcript がまだ無い（CC 2.1.328 の `claude -p --resume --fork-session` で実測）ので、拾うのはその後の発言の時点になる。fork した後に自分で Read した記録は transcript の分より優先する（Skill の呼び出しで入る版は、呼んだ時点のインストール済みの版なので、plugin 単位でも skill 単位でも優先しない）。同名の command の本文として注入された分はパスが残らないので拾わない。親がプラグインのファイルを読んでいなければ状態ファイルを消す（前段がファイルの有無で python を起動するため）。53 MB の transcript で hook 全体が約 0.14 秒（timeout は 5 秒）

## [1.11.1] - 2026-11-20

### Fixed

- **`hooks/update-all-lib.ts` の型エラー 3 件を直した**（GitHub issue #473 のセルフレビューで、機械層の `claude plugin validate` が検出した）。`compareSemver` の配列の添字と、`changelogBetween` の正規表現の一致グループが `undefined` になりうると TypeScript が判定していたので、`?? 0` / `?? ''` を足した。どちらも実際には `undefined` にならない箇所で、挙動は変わらない

## [1.11.0] - 2026-11-18

### Added

- `/update-all` で自作マーケットプレイスの project-hub が更新されたら、動いている hub 系のセッション（`~/.claude/project-hub/<PJ>/` の `config.json` の状態が active な PJ の `hub.json` の会話）へ、新しい版の SKILL.md を読み直す依頼を送る（GitHub #460）。mod（`hooks/update-all.ts`）は `$.session.send` で、`hub.json` の `session_id` → 会話の ID（`host_session_id`）→ 名前の順に届くまで試し、hub の会話で打った回は自分自身には送らない。データの置き場所は project-hub と同じく `PROJECT_HUB_DIR` / `CLAUDE_CONFIG_DIR` に従う。送った宛先と送れなかった理由を結果の「hub 系セッションへの読み直し依頼」に出す。送るのは project-hub の更新のときだけ（2026-11-18 決定）。置き場所が無い環境では何もしない。モデルが手順を実行する経路は `commands/update-all.md` の Phase 4.8

## [1.10.3] - 2026-11-18

### Fixed

- `hooks/scripts/stale_skill.py` が、CHANGELOG の見出しが semver の降順に並ぶ前提で読むのを打ち切り、backport を時系列の位置に挟んだ CHANGELOG で旧版より新しい見出しを落としていた（GitHub #464）。旧版より古い見出しに当たっても打ち切らず、一番古い旧版より新しい見出しを並び順に関わらず拾う。読んだ旧版の見出しで止めるのは、古さを比べられない（semver でない旧版がある）回だけにした
- `/update-all` の更新内容（mod の `hooks/update-all-lib.ts` の `changelogBetween` と `commands/update-all.md` の Phase 4.5）が、`## [After]` から `## [Before]` の手前までを並び順で切り出していたため、同じ CHANGELOG で Before より新しい節を落とし、Before より古い backport の節を混ぜていた（GitHub #464）。Before より新しく After 以下の版の節を、並び順に関わらず拾う。`Unreleased` など semver でない見出しの節は含めない。Before か After が semver でない回だけ、これまでどおり並び順で切り出す

### Changed

- `hooks/scripts/stale-skill.sh` の、`session_id` の出現をすべて候補にする理由のコメントを直した（GitHub #465）。発言の本文の字面は JSON でエスケープされて当たらず、候補が複数になるのは payload の入れ子に `session_id` のキーがある回。挙動は変わらない

## [1.10.2] - 2026-11-18

### Fixed

- `hooks/scripts/stale_skill.py` が、読んだファイルのパスに対のないサロゲート（payload の JSON の `\ud800` など）を含む回に状態を保存できず、その回の記録を落としていた（GitHub #455）。状態ファイルを `ensure_ascii=False` で書いていたため utf-8 に符号化できなかった。既定の `ensure_ascii=True` に戻し、サロゲートはエスケープして書く（読み戻すと同じ文字列になる）

## [1.10.1] - 2026-11-13

### Changed

- `hooks/scripts/stale_skill.py` の 3 行に、変異テストで等価と確かめた理由を `# mutation-ok:` で添えた（GitHub #441）。挙動は変わらない

## [1.10.0] - 2026-11-08

### Added

- **動いているセッションへの更新通知**（`hooks/scripts/stale-skill.sh`。GitHub issue #416）。1 つのセッションを何日も動かすと、プラグインを更新した後も最初に Read した版の SKILL.md の手順で進み続け、CLI と注入は新しい版、手順は古い版のまま動いていた。PostToolUse の Read / Skill でこのセッションが読んだ版を記録し、UserPromptSubmit・PostCompact・SessionStart（resume / compact）でインストール済みの版と違えば、新しい版の SKILL.md のパスと CHANGELOG の見出し（最大 5 行）を注入する。読み直したら、新しい版で足された手順のうち今の作業に効くものは利用者に確かめずに済ませ、後から戻しにくい変更だけ聞くよう添える（常設のセッションが自分で追従できるように。2026-11-08 決定）。同じ新版は 1 回だけ知らせ、compaction の後はもう一度出す。状態は `~/.claude/plugin-manager/sessions/<session_id>.json` で、14 日以上触れられていないものは消す
- `/update-all` の結果に、更新が 1 件以上あれば「動いているセッションには、そのセッションで使った skill が更新されていれば、次の発言で読み直す SKILL.md のパスを知らせる」の行を足した
- 既存の `check-missing-plugins.sh` は `once` の SessionStart 専用で、PostToolUse・UserPromptSubmit・PostCompact にはつなげないため、別のスクリプトにした。並列の Read で記録が消えないよう、状態ファイルの読み書きはロックを取る

## [1.9.1] - 2026-10-04

### Fixed

- 1.9.0 の配布物に、mod の読み込みで Claude Code が書いた `tsconfig.json` が紛れ込んでいたのを外した（追跡しない `.claude-plugin/types/` を extends するだけのファイルで、動作には関係しない）

## [1.9.0] - 2026-10-04

### Added

- **mod: `/update-all` をモデルを呼ばずにその場で実行する**（`hooks/update-all.ts`）。手順（スコープの判定・marketplace の再取得・deprecated の移行とロールバック・順次の再インストールと uninstall のフォールバック・反映の確認・CHANGELOG の抜粋・未インストールの検出・報告）は `commands/update-all.md` と同じで、トークンを使わず、モデルが手順を取り違える余地も無い（#271 のキャッシュ削除はその型だった）。mods が無効な環境・`claude` CLI を呼べない環境・一覧が読めない環境では、何も変えずに今までどおりモデルの手順へ渡す

## [1.8.4] - 2026-10-01

### Fixed

- **update-all が marketplace のキャッシュを丸ごと消し、実行中のセッションの skill を壊していた**（#271）。Phase 1 の `rm -rf ~/.claude/plugins/cache/<marketplace>` を外した。`${CLAUDE_PLUGIN_ROOT}` は版ごとのディレクトリを指し、実行中のセッションは起動時の旧版のパスを使い続けるため、並行セッションの skill が手順の途中で `No such file or directory` になっていた。CLI は旧版を 14 日間残してから自分で消す（公式の Plugin loading reference）ので、update-all が先に消す必要は無い
  - この削除は v1.2.1 で「古いキャッシュが残り install に反映されない」への対処として入れたもの。新しい版は別ディレクトリに入るので今は反映を妨げないが、再発に気づけるよう Phase 4 で更新後の版を marketplace の版と突き合わせ、一致しなければ `未反映` として報告する（キャッシュは消さない）

## [1.8.3] - 2026-08-28

### Fixed

- **doc と実装の乖離を掃引した**（GitHub issue #185）。旧 linear-workflow / indie-workflow の
  死んだ参照の張り替え、README が実装と食い違っていた記述（欠落していた表の行・設定キー・
  引数・エラー文言）の訂正が主な内容。挙動の変更は無い

## [1.8.2] - 2026-08-17

### Changed
- 削除された `linear-workflow` / `indie-workflow` への参照を `issue-workflow` に張り替えた（旧 2 プラグインは統合後継への移行完了に伴いリポジトリから削除）

## [1.8.1] - 2026-07-23

### Fixed
- **SessionStart 通知が「後継の直接 install」を勧めて併存禁止状態に誘導し得た穴を修正**。インストール済み deprecated の後継プラグインは通常の「/plugin install」提案から分離し、「/update-all を実行（自動移行が走る）」への誘導として通知する
- check-missing-plugins.sh: bash 3.2 の `set -u` で空配列 `"${arr[@]}"` 展開が unbound variable になり state 記録が落ちるバグを修正（`${arr[@]+...}` ガード）

## [1.8.0] - 2026-07-23

### Added
- **update-all に deprecated プラグインの自動移行（auto-migrate）を追加**。marketplace エントリの `_superseded_by`（機械可読な後継宣言）を検出したら、更新の代わりに「同一後継を持つ deprecated 群を全て uninstall → 後継を install」を原子的に実行する（併存禁止プラグインの同時 install を構造的に回避）。後継が既に install 済みなら deprecated の uninstall のみ。後継の install 失敗時は旧プラグインを再 install してロールバック。`~/.claude/plugin-manager/config.json` の `auto_migrate: false` で無効化可能
- Phase 4.7 の未インストール検出と SessionStart hook（check-missing-plugins.sh）が `_superseded_by` 付き（= deprecated）プラグインを提案から除外するようになった（deprecated の新規 install を勧めない）

## [1.7.3]## [1.7.3] - 2026-07-22

### Fixed
- **safe-hook.sh: `event_bus_publish` の payload 省略時デフォルトが壊れた JSON になるバグを修正**（`${2:-{\}}` が `{}` でなく文字列 `{\}` に展開され invalid JSON 行が書かれていた。正本 `.claude-plugin/lib/safe-hook.sh` の修正を全プラグインへ同期）

## [1.7.2] - 2026-07-02

### Fixed

- `commands/update-all.md` Phase 4.7 の jq フィルタに `// empty` null ガードを追加（`name` 欠落時に `null@marketplace` を生成していた問題を修正。hook 側 `check-missing-plugins.sh` と表現を統一）
- SessionStart hook `check-missing-plugins.sh` の timeout を 5 秒から 10 秒に引き上げ（marketplace × plugin ごとの jq 多重 spawn で marketplace 数が多い環境の 5 秒到達を回避）

### Changed

- `README.md` を現行実装（v1.5.0 のデフォルト=自作のみ / `--all` で全件、v1.6.0 の SessionStart 通知 hook、`~/.claude/plugin-manager/config.json` 設定）に更新（2 バージョン遅れの解消）

## [1.7.1] - 2026-06-15

### Changed

- `hooks/lib/safe-hook.sh` を正本に同期（additionalContext 注入 helper `safe_hook_emit_context` 追加に伴う byte-identical 複製の更新）

## [1.7.0] - 2026-06-03

### Added
- `update-all` 実行時に「未インストールの自作プラグイン」を検出・警告する Phase 4.7 を追加（#63）。自作マーケットプレイスに登録済みだが未インストールのプラグインを `name@marketplace` 単位で報告し、`claude plugin install` コマンドを併記する
- SessionStart hook（`check-missing-plugins.sh`）と挙動を揃え、`config.json` の `ignore_plugins` / `ignore_marketplaces` を尊重（cooldown / install_ratio 閾値は明示実行のため適用しない）
- 警告のみで自動インストールはしない（`update-all`=更新 / `install`=新規導入 の責務分離を維持）

## [1.6.0] - 2026-05-28

### Added
- SessionStart hook `check-missing-plugins.sh` を追加（#44）。`install_ratio` が閾値（既定 0.8）以上の marketplace について、未インストールプラグインを軽く通知する
- 設定ファイル `~/.claude/plugin-manager/config.json` で `notify_cooldown_days` / `install_ratio_threshold` / `ignore_plugins` / `ignore_marketplaces` を調整可能
- 通知 state `~/.claude/plugin-manager/state.json` で cooldown 管理（同一プラグインの再通知最短間隔、既定 7 日）

## [1.5.0] - 2026-05-25

### Added
- 更新対象を自作プラグインのみに絞る Phase 0 を追加（plugin-manager 自身のマーケットプレイスを自作の出所として判定）
- `--all` 引数で従来通り全プラグインを更新可能

### Changed
- デフォルト挙動を「全プラグイン更新」から「自作プラグインのみ更新」に変更

## [1.4.0] - 2026-03-25

### Added
- 更新済みプラグインの CHANGELOG エントリを結果レポートに表示

## [1.3.0] - 2026-03-23

### Added
- 結果テーブルに Before/After バージョンを表示（#6）
- バージョンが変わらない場合は「変更なし」と表示

### Fixed
- uninstall スコープ不整合エラーに対する段階的フォールバック追加（#5）
  - `--scope user` → `--scope project` → `installed_plugins.json` 手動削除の3段階

## [1.2.1] - 2026-03-23

### Fixed
- marketplace update 前にローカルキャッシュを削除するステップを追加（古いキャッシュが残り install 時に反映されない問題を修正）

## [1.2.0] - 2026-03-22

### Changed
- update-all の更新方式を `claude plugin update` から `uninstall` → `install` に変更（CLI バグ回避）
- マーケットプレイスキャッシュ更新ステップを追加

## [1.1.0] - 2026-03-21

### Added
- 初期リリース（v1.1.0 統一バンプ）

## [1.0.0] - 2026-03-20

### Added
- plugin-manager プラグインを新規作成
- プラグイン一括更新コマンド

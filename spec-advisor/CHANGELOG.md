# Changelog

spec-advisor の変更履歴。[Keep a Changelog](https://keepachangelog.com/ja/1.0.0/) 形式、[SemVer](https://semver.org/lang/ja/) に従う。

## [0.2.1] - 2026-12-27

### Fixed

- `spec-advise` の深さを決める実行時の effort を、Bash の `printenv CLAUDE_EFFORT` で取るようにした。これまでの本文の変数は、SKILL.md を Read で読む回には展開されず、値が渡っていなかった。空のときは `medium` として扱う。frontmatter の `effort` は、同名の command が先に使われて効いていなかったので外した（GitHub issue #631）

## [0.2.0] - 2026-12-26

### Removed

- セッションの始めの注入（SessionStart hook の `inject-advisor-rule.sh` と `rules/advisor-rule.md`）をやめた（GitHub issue #801）。
  毎回 481 字（969 バイト）を入れていたが、開発機 1 台に残る、注入のある 579 会話のうち、それに沿って設計文書を勧めた発言は 3 件だった。
  語の一致で探して目で確かめた数なので、漏れはありうる。`/spec-advise` と自然文での起動は今までどおり使える

## [0.1.10] - 2026-12-05

### Fixed

- **subagent が compaction したときは、SessionStart の hook（`inject-advisor-rule.sh`）が規約を出さないようにした**。
  CC 2.1.323 から、subagent が compaction した後の SessionStart にも `agent_id` が渡る。stdin に空でない `agent_id` があれば
  何も出さずに終える（issue-workflow などが #486 で入れた判定と同じ形 / GitHub issue #543）
- main の compaction の後は、今までどおり規約を入れ直す。compaction で規約は context から消えるので、`source` では絞らない
- hooks.json の `once: true` を外した。公式 docs で `once` が効くのは skill の frontmatter に書いた hook だけで、
  m1 の transcript でもこの hook は compaction の後に走っていた。外しても挙動は変わらない

## [0.1.9] - 2026-09-12

### Fixed

- **`feature-dev` が skill 化されたのに追随して、委譲手段の記述を直した**。routing-rubric と
  SKILL.md が「feature-dev は command 専用で `Skill` tool では起動できない」と書いていたが、
  5 軸とも `Skill` tool で統一できるようになった

## [0.1.8] - 2026-09-06

### Fixed

- **同名 command の本文に SKILL.md への Read 誘導を置いた**（GitHub issue #219）。command 名と skill 名が
  同名だと `Skill plugin:name` で呼んでも**注入されるのは command 本文**で、SKILL.md には到達しない
  （#206 の本文版）。本文が「X スキルを使って」だけだと model は記憶で手順を再現するか cache を
  `ls | head -1` で掴む — 実測（2026-09-06）では辞書順で旧版を掴み、publish まで丸ごと落ちた。
  `${CLAUDE_PLUGIN_ROOT}` が展開されていない場合の解決先（`installed_plugins.json` の `installPath`）も
  本文に書いた。`validate_plugin_quality.py` の `skill-hop-cmd` が error で強制する。対象: `spec-advise`

## [0.1.7] - 2026-09-05

### Fixed

- **同名 command の description に `トリガー:` を複製した**（GitHub issue #206）。command 名と skill 名が
  同名だと、スキル選択の一覧に載るのは `commands/*.md` の description だけで **`SKILL.md` 側は
  router に届かない**。`トリガー:` 必須の規約は SKILL.md にだけ掛かっていたので、字面は通るが
  ルーティングには効いていなかった。対象: `spec-advise`。
  - **移動ではなく複製**（SKILL.md 側は残す） — `check_router_trigger_drift` が SKILL.md の
    `トリガー:` を入力にしており、移動するとその機械ガードが沈黙する
  - 引用符なしの description に `トリガー:` を足すと YAML の `key: value` と解釈されて frontmatter が
    壊れるので、二重引用符で囲んだ（既存の書式に揃えた）
  - `validate_plugin_quality.py` が同名ペアの commands 側にも `トリガー:` 必須を error で強制する
    （`[trigger-cmd]`）

## [0.1.6] - 2026-08-28

### Fixed

- **doc と実装の乖離を掃引した**（GitHub issue #185）。旧 linear-workflow / indie-workflow の
  死んだ参照の張り替え、README が実装と食い違っていた記述（欠落していた表の行・設定キー・
  引数・エラー文言）の訂正が主な内容。挙動の変更は無い

## [0.1.5] - 2026-08-17

### Changed
- 削除された `linear-workflow` / `indie-workflow` への参照を `issue-workflow` に張り替えた（旧 2 プラグインは統合後継への移行完了に伴いリポジトリから削除）

## [0.1.4] - 2026-07-22

### Fixed
- **safe-hook.sh: `event_bus_publish` の payload 省略時デフォルトが壊れた JSON になるバグを修正**（`${2:-{\}}` が `{}` でなく文字列 `{\}` に展開され invalid JSON 行が書かれていた。正本 `.claude-plugin/lib/safe-hook.sh` の修正を全プラグインへ同期）

## [0.1.3] - 2026-07-16

### Changed
- `spec-advise` skill の description から over-suggestion guard / dormant 判定の内部機構説明を削除し SKILL.md 本文へ集約（常駐コンテキスト削減）。判断軸（WHAT/HOW/WHY/Issue粒度/実装）+ トリガーは維持（eval pass^k=3 で非退行を確認）。

## [0.1.2] - 2026-07-14

### Fixed
- **`allowed-tools` をカンマ区切り文字列から YAML リスト形式に修正**（`commands/spec-advise.md` / `skills/spec-advise/SKILL.md`）。ルート CLAUDE.md の記法規約（YAML リスト形式）に反しており、`/quality-check` の「allowed-tools フォーマット統一チェック」で Warning となっていた。ツール構成（`Skill` / `AskUserQuestion` / `Bash` / `Read` / `Grep`）は変更なく、command ↔ skill のペア一致も維持。挙動に影響しない記法の正規化

## [0.1.1] - 2026-07-08

### Changed
- `routing-rubric.md` の signal 表を再構成: WHAT/HOW/WHY の 3 軸コアを `ROUTING-AXES:START/END` マーカー区間として正本 `.claude-plugin/lib/routing-axes.md` と同期（quality-check が dedent 比較で Critical 検証）。Issue 粒度 / 実装の 2 軸は「spec-advisor 固有の拡張軸」表に分離（同期対象外）。冒頭の「SSoT の現状」注記を新機構（正本 + byte-identical 複製）の説明に更新（設計判断: `.claude/designs/20260708-spec-routing-ssot.md`）

## [0.1.0] - 2026-07-08

### Added
- 初版。開発タスクから設計・計画系成果物（WHAT=bdd-spec / HOW=design-doc / WHY=adr-keeper / Issue粒度=issue-design / 実装一気通貫=feature-dev）を判定する `spec-advise` skill と `/spec-advise` command。
- 判定の SSoT `skills/spec-advise/references/routing-rubric.md`（5 軸モデル + over-suggestion guard を先頭に置くファネル + signal 表 + 組み合わせ例 + dormant 判定 + effort 分岐）。
- SessionStart hook（`hooks/scripts/inject-advisor-rule.sh`）で ambient ルール（`rules/advisor-rule.md`）を注入。対象の設計プラグインが 1 つも未導入なら inert（noise 抑制）。
- 連携先はすべて optional（`_requirements` を持たず、skill / hook 内の grep で dormant 判定）。プラグイン独立。

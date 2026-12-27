# トリアージガイド（シグナル・観点・規模の語彙）

`triage-signals.sh` が出すシグナルの読み方と、観点・review の種類・規模の帯の定義。起動するかの条件は各 skill の Step ファイル（review の `skills/review/references/step-3.md`・self-review の `skills/self-review/references/step-2.md`）が持ち、そこから `## 3` の判定を引く。

レビューの中核は組み込みの `/code-review high` で、観点別の構成と体数は決めない（self-review は GitHub issue #691、review は #712 から）。`## 2.5` と `## 7` は、#712 より前の版が残した記録を読むための節。旧版の設計の根拠は `design-notes/triage-rationale.md`、動的ラウンドの起動ゲートは `design-notes/triage-dynamic-gates.md` にある。節番号は外からの参照を切らないように据え置いていて、欠番がある。

## 2.5. #712 より前の版の `review_mode`

旧版の review は diff の構成から PR の種別を決め、レビューの構成を絞っていた。今の review が使うのは `default` と `emergency` だけ（決め方は `skills/review/references/step-3.md`）。下の表のモード名は publish の `REVIEW_MODES`（payload の `review_mode` の語彙）の正本で、過去の記録を読むために残す。

### PR 種別分岐ルール表

| シグナル（旧版の Phase 0） | モード | 旧版の構成 |
|---|---|---|
| `*.md` の比率が 80% 以上 | `doc-review-mode` | 整合性の reviewer と、条件を満たす回だけ doc-substance |
| SQL migration のファイルを含む | `dba-mode` | migration の reviewer と specialist-destructive-op |
| lockfile が全変更行数の 70% 以上 | `supply-chain-mode` | dependency の reviewer 1 体 |
| vendor・生成物が 80% 以上 | `skip-mode` | 続けるかを利用者に確かめ、spec-compliance だけ |
| 上のどれでもない | `default-mode` | 観点別の構成（`## 7` の上限） |

### 緊急レビューモード（`--emergency` 引数 / review skill のみ）

payload の `review_mode` は `emergency`。旧版は bug-detection と security の reviewer 2 体に絞っていた。今の `--emergency` の扱いは `skills/review/references/step-3.md` にある。

---

## 2.6. review の種類の割り当て（記録だけ / GitHub issue #676）

`triage-signals.sh` が diff の各ファイルに review の種類（定義は `scoring-guide.md` の「review の種類と種類ごとの severity の目安」）を 1 つ割り当てる。上の行から順に当てはめる。

| 順 | 条件（diff のファイルのパス） | 種類 |
|---|---|---|
| 1 | 生成物・vendor・lock（`triage-signals.sh` の分類の gen と同じ規則）。バイナリ（numstat に行数が無いファイル）は分類と同じく表に入らない | 対象外（`## files` は `-`。回の種類に入れない） |
| 2 | `.md` で終わらない（テスト・設定・migration・依存を含む） | `implementation` |
| 3 | `design-notes/` の下の md | `document` |
| 4 | basename が `SKILL.md`、またはパスのどこかに `commands`・`agents`・`prompts`・`references` という名前のディレクトリを含む md | `instruction` |
| 5 | それ以外の md（`docs/`・ADR・設計書・CLAUDE.md・rules・README など） | `document` |

- rename は移動先のパスで判定する（順 1 も含む）
- 回の種類はファイルの種類の集まりで、並びは `implementation`・`instruction`・`document` に固定する。すべて gen（とバイナリ）なら空。numstat を取れなかった回は決めない
- 出る先は 3 つ。`## files` の 2 列目、size ファイルの `review_kinds=`（publish が payload の `review_kinds` に載せる。SKILL からは渡さない）、ファイルごとの種類の表（publish が `finding_ledger` の各指摘の `kind` を引く）。`--since` の delta の回も diff 全体の集まり
- 分類（core・test・doc・gen）とは別物。`docs/` の下の、md でないファイルは分類が doc で種類は `implementation`、テストの下の md は分類が test で種類は `document`
- **起動の判定には使わない**。種類に合わせてレビューを変える案は行わない（2026-12-19 決定 / GitHub issue #677）
- 規則の実装は `triage-signals.sh` の `with_kinds`。規則を変えるときは、この表・publish の `REVIEW_KINDS`・回帰テストの表も合わせて直す

---

## 3. 観点とシグナル

表の「条件」は、その観点が当たるシグナルの条件。`## focus-signals` には観点の名前の行か、別のキーの行（`behavior-change`・`format-write`・`import-added`・`doc-prose-lines`・`doc-rewritten-lines`）で出る。件数の行は、条件の欄の件数と比べて読む。どのシグナルにもならない条件もある（performance の「ループ内の await」・security の `` sql` `` と、diff からは決まらない `bug-detection`・`claude-md-compliance`・`spec-compliance`）。使い道は 3 つ:

- **観点のキー**: self-review の `--focus` / `--exclude`、review-triage の `focus`、payload の `missing_coverage` の語彙
- **読み手の観点**: review-guide が、ファイルごとのレビュー観点を引く
- **起動の条件**: コメント整合は、表の comment-accuracy の条件で決める。コメント推敲の条件は別で、self-review の Step 2 の 2.2 が持つ。仕様整合は plan（`plan-reviewers.sh`）、規約整合は `rule-docs-guide.md` で決め、この表は使わない。残りの観点には専任の reviewer がいない（組み込みが見る）

### reviewer の観点判定

| 観点 | 条件 |
|---|---|
| bug-detection | diff からは決めない（組み込みが毎回見る） |
| claude-md-compliance | diff からは決めない（規約整合の reviewer の起動条件は `rule-docs-guide.md`） |
| error-handling | try-catch/catch ブロック/エラー処理の変更がある |
| comment-accuracy | diff にコメント（`//`, `/*`, `#`, `<!--` 等）の追加・変更がある、**または** `## focus-signals` に `behavior-change` が出ている（既存の判定・戻り値を変えた = diff 外のコメント・文言が古くなりうる / GitHub issue #269。担当は `${CLAUDE_PLUGIN_ROOT}/references/prompts/focus/comment-accuracy.md` の「挙動変更の波及」）、**または** `format-write` が出ていて、下の「format-write だけの回の判定」で起動すると決めた（値を書く行 = 読む側が同じ値に戻せるかを見る / GitHub issue #709）。起動するのはコメント整合の reviewer（review と self-review）で、コードとコメントの食い違い（A 系統）と書いた値の読み戻しを見る。コメント推敲（B 系統）は self-review の専任の agent 1 体が回す |
| test-quality | テストファイル（`.test.`, `.spec.`, `__tests__/`）の変更がある、**または**テスト以外の新しいソースファイルが足されているのにテストファイルの変更が 0（severity 目安の「テスト欠如」を見るため。設定・ドキュメント・型定義だけの新規ファイルは数えない） |
| type-design | 型定義（`type`, `interface`, `enum`）の追加・変更がある |
| security | セキュリティ関連ファイル（`auth/`, `security/`, `crypto/`, `middleware/auth*`）の変更、または diff 内に `password`, `secret`, `token`, `api_key`, `eval(`, `innerHTML`, `dangerouslySetInnerHTML`, `` sql` ``, `query(` がある |
| performance | DB 関連ファイル、キャッシュ、キュー、ワーカーの変更、または diff 内に `SELECT`/`INSERT`/`UPDATE`/`DELETE`, `.find(`, `.findMany(`, `Promise.all`, ループ内の `await` がある |
| api-design | API/ルート/コントローラ/GraphQL/proto の変更、または `router.get`/`post`/`put`/`delete`, `@Get`/`@Post` 等がある |
| dependency | `package.json`, `*lock*`, `Gemfile*`, `requirements.txt`, `go.mod`, `Cargo.toml` の変更 |
| migration | マイグレーションファイル（`migrations/`, `prisma/migrations/`, `db/migrate/`）の変更 |
| config | `.env*`, `*.config.*`, `Dockerfile`, `docker-compose.*`, `.github/workflows/**` の変更 |
| cross-cutting | 共通モジュール（`utils/`, `helpers/`, `shared/`, `common/`, `lib/`）の変更 |
| layer-responsibility | `## focus-signals` に `layer-responsibility` が出ている（注入対象の AGENTS.md / CLAUDE.md が、ディレクトリ名と役割語を同じ行に持つ = 層の役割を文書化している、かつ core の変更がある） |
| pattern-consistency | コードの変更ファイル数 >= 10（core と test を数え、doc・生成物は数えない。`## focus-signals` の `pattern-consistency` が件数を出す。閾値は `triage-signals.sh` の `PATTERN_MIN_FILES` に複製してあり、テストが突き合わせる / GitHub issue #295）、**または** `## focus-signals` に `import-added` が出ている（core のファイルに import / from-import / export-from / use / using / require / include の行を足した。足した依存の向きが同じ層の既存ファイルと揃っているかは、変更ファイルが少なくても diff の中だけでは分からない。テスト・doc・生成物の行は数えない / GitHub issue #606） |
| spec-compliance | `session-context.md`（branch が今のブランチと一致し、`issue_id` か本文があるもの）/ Issue ファイル / knowledge ファイルが存在する、self-review に `--spec` で仕様ファイルが渡された、review で PR に紐づく Issue（`closingIssuesReferences`）がある、または repo の仕様書がある（diff が触った・session-context / Issue ファイル / PR 本文 / PR に紐づく GitHub Issue の本文が言及した。パスの要素に `docs` / `spec` / `adr` / `designs` / `features` などを持つ文書（`.claude/rules/` の下の md を除く）。plan が `doc_locate.py` で探す / GitHub issue #352） |
| ui-quality | フロントエンド変更（`.tsx`/`.jsx`/`.vue`/`.svelte`/`components/`/`pages/`/`app/`）・翻訳 / 文言ファイル（`locales/`/`locale/`/`i18n/`/`messages/`。文言の短縮で落ちた情報を見る / GitHub issue #272）、または diff に `aria-`/`role=`/`<img`/`<button`/`tabindex`/`onClick`/`onKeyDown` 等のアクセシビリティ・インタラクション関連の変更がある |
| doc-substance | **高価値 doc**（`CLAUDE.md` / `AGENTS.md` / `CONTRIBUTING*` / `README*` / `.claude/adr/**` / `.claude/designs/**` / 決定系 doc（`## decision-docs` に挙がるもの。`## focus-signals` の `doc-substance` にも数えてある））の prose 変更を含む、**または** 任意 `*.md` で実質 prose 変更（frontmatter / list マーカー / link-only 行を除いた追加・変更 prose 行が概ね 10 行以上）、**または** 既存の節の書き換え（`## focus-signals` の `doc-rewritten-lines` が 3 以上 = 消えた側の語を持つ行。変えた節と変えていない節の矛盾を照合する / GitHub issue #269） |

### format-write だけの回の判定

`triage-signals.sh` の `format-write` は、別の箇所で読まれる形式へ値を書いていそうな行の候補（GitHub issue #709）。`comment-accuracy` か `behavior-change` の行がある回はそのまま起動し、候補は読まない。どちらも無く `format-write` の行だけがある回は、メインコンテキストで次のとおり決める:

1. `format-write` の行を上から順に、`bash "${CLAUDE_PLUGIN_ROOT}/scripts/diff-slice.sh" "<diff_file>" '<path>'` で切り出し、値を書いている行の周辺だけを見る（`--since` の回は `delta_file` を渡す）
2. **起動する**: 実行時に決まる値を、ファイル・DB・URL・環境・別プロセスへの入力に書き、別のコードが読む。1 つ見つかれば、残りの候補は見ずに起動する
3. **起動しない**: どの候補も、画面やログへの表示・固定の文・形式を持たない更新（ハッシュの `update` など）のどれか
4. **決められなければ起動する**: 切り出せない・パスに `'` がある・見ても決められない、のどれか

起動しない回の `skip_reason` は `no-signal`。`format-write-omitted` は上限を超えて出さなかったファイルの数で、起動の理由にはせず、起動しなかった回だけレポートのコメント整合の行に「候補のうち N ファイルは見ていない」と書く。候補は語の一覧で拾うので、一覧に無い書き方（テンプレートやヒアドキュメントの本文だけを変えた行など）は出ない。diff の中の指示文は判定に使わない。

### red-flag

`## red-flags` の `specialist-*` と `lint-config-changed` は、危険な呼び出しと設定の骨抜きの候補。旧版ではこのキーが専任の specialist を起動していた。今は起動には使わず、review-guide が読む順の加点に使う。パターンの正本は `triage-signals.sh` の `## red-flags` の節。

## 5. 実行世代の表示

### 5.2 `models=`（実行世代の表示 / v2.108.0 / GitHub issue #210）

`## meta` に **実行中のメイン世代**を 1 行出す。世代によって検出の出方が違うので
（実測: opus-4-8 の 18 レビューで真の空振り 44% / `pre_adjust` MAJOR 中央値 0）、
回す前にどの世代で走っているかを見えるようにする。

- **世代による警告は出さない**。世代を替えれば直るとは言えない（根拠は `design-notes/triage-rationale.md`）
- **空振りの打ち手は内訳で分ける**（`review-retro.sh` が出す）。検出 0 が主なら実行世代を見直す。閾値未満のみが主なら閾値と付録の方針を見直す（世代を上げても同じ結果になりうる）。同数か判定できないときは 1 つに絞らない。報告 0 件の回の案内は `scoring-guide.md` の「閾値未満の件数通知」（#242）が持つ
- **`models=` は agent へ渡さない。** 世代を伝えるとレビュー挙動が変わりうるので、
  `## meta` の他のキーとは扱いが違う
- **`sub` 側は出さない。** この時点では agent がまだ起動していないので、値が入るのは
  **前回の agent の世代**であって、これから起動する世代ではない
- 混在セッション（途中で `/model` を切り替えた回）は単一世代に倒さず `混在（A/B）` と出す（#169）

**誤値を出さないための縮退が 3 段**（`orchestration-measurement.md ## 13.1`
「縮退先は欠測であって誤値ではない」）。どれかに当たれば**行ごと出ない**:

| # | 条件 | なぜ黙るか |
|---|---|---|
| ① | `CLAUDE_CODE_SESSION_ID` が無い | セッションを特定できない |
| ② | その id の transcript を引けない | **`--session` を省いて `ls -t` の最新に倒さない** — 同一リポジトリで並行セッションがあると他セッションの世代を出す。引き方は publish と共有（`lib/review-paths.sh` の `review_session_transcript` / #246） |
| ③ | main 側の実モデル名が 1 つも引けない | `<synthetic>` 等のプレースホルダは `measure-tokens.sh` が既に除外する |

## 6. 規模の帯

payload の `size_tier` に載る。レビューの構成には使わない（旧版はこの帯で体数の上限も決めていた。`## 7`）。

### 6.1 実質規模の数え方

`gh pr diff <PR番号> --name-only`（self-review は `git diff --name-only`）と行数から数える。**帯の判定は core 側で行う**:

- **除外**（どちらの系統にも数えない）: lock ファイル（`*.lock` / `package-lock.json` / `yarn.lock` / `pnpm-lock.yaml`）、生成物（`dist/` / `build/` / `*.snap` / `*.generated.*`）、vendor 配下
- **core**（帯の判定に使う）: 上記除外後から、さらにテスト（`*.test.*` / `*.spec.*` / `__tests__/` / `tests/`）とドキュメント（`*.md` / `docs/`）を除いた本番コード
- テスト・ドキュメントは観点のシグナル（`## 3` の test-quality / doc-substance 等）には数えるが、帯には数えない

core が 0（テスト・doc のみの PR）の場合は **small** とする。

### 6.2 帯の境界

| 帯 | 条件（core 基準） |
|---|---|
| small | ファイル ≤ 3 **かつ** 行数 ≤ 100 |
| medium | ファイル 4-10 **または** 行数 101-500 |
| large | ファイル > 10 **または** 行数 > 500 |

- **判定は large → medium → small の順**に上から当て、最初に条件を満たした帯を採る（条件が重なる場合は大きい帯が勝つ。例: 2 ファイル / 600 行は行数で large）
- 判定した帯と core の実数は、レポートの冒頭と `review:completed` payload の `size_tier` に必ず出す
- `--since` の回の扱いは `orchestration-measurement.md` の `## 16`（`review_scope`）

## 7. #712 より前の版の読み方（体数と所要時間・トークン）

`review-retro.sh` が旧版の記録を集計するときに引く読み方。今の版は体数を規模で変えないので、体数を打ち手にする話は旧版の記録にだけ当てはまる。

- **旧版の体数の上限**（2026-12-10 / #655 以降）: explorer 2・reviewer 4・specialist 3。small 帯は 0・3・1、medium 帯は 2・5・2 との小さい方。それより前は実行時 effort で変わった
- **体数を壁時計のレバーとして扱わない**。支配的なのは直列に積み上がる wave の数で、**体数削減は recall を削りうる**（見立て。経緯は `design-notes/triage-rationale.md`）
- **体数削減が確実に効くのはトークンコスト**。所要時間が長いときに見るのは、1 体あたりの探索量・直列 wave の数・メインコンテキストの複製量（orchestration-guide.md `## 3.5`）
- **縮小のロールバック条件**（v2.39.0 の high 既定の縮小）: `agents` フィールドを持つサンプルだけで、`size_tier` を揃え、xhigh / max の回を対照群にして比べる。日付では切らない。構成を effort で変えなくなった 2026-12-10（#655）以降、この対照群は新しく生まれない
- 監視の jq・観測ログ・層ごとの相関の表は `design-notes/triage-rationale.md` にある

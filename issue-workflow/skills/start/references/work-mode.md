<!-- 正本依存（SSoT pin）。「判断基準」の F は feature-dev の SKILL.md「適用範囲」の最後まで回す条件、L は軽量フローの「対象」を要約したもの（プラグイン間依存禁止のため要約で持つ）。正本が変わったら「判断基準」を確認して pin を打ち直す -->
<!-- SSOT: feature-dev/skills/feature-dev/SKILL.md#適用範囲 @9e7a2b9a -->
<!-- SSOT: issue-workflow/skills/start/references/lightweight-flow.md#対象 @d6c610d5 -->

# 進め方の判断と記録（Phase F7）

Phase F7 で、`TASK_INTENT` が `new` か `auto` で既存の作業が無い回（`WORK_STATE` が `none` / `fresh`）に Read する。進め方（feature-dev / 軽量フロー）を Issue ファイルから決め、決めきれない回だけ F7 の AskUserQuestion を出す（2026-11-28 決定 / GitHub issue #587）。決めた進め方と根拠は、後で振り返れるよう「記録」の形で残す（retrospective の「進め方」の指標が数える）。

## 判断基準

入力は Issue ファイルだけ（frontmatter の `type` / `scope_size`、概要・調査結果・計画・対応方針・根本原因・スコープ外・備考の本文）。判断のためにコードは読まない。先に `bash "${CLAUDE_PLUGIN_ROOT}/scripts/plugin-enabled.sh" feature-dev` で feature-dev が有効か（`1` / `0`）を確かめておく。

**見る順**（上で決まったら、その先は見ない）:
1. Issue の frontmatter に `work_mode` が既にある（前の /start で決めた。決めた後にコミットせずに終えた回など）→ 判断し直さずにその値で進む（前に決めた進め方を、次の /start で黙って上書きしないため）。「決めた後」の 1 行の根拠は `前回の記録（<work_mode_by>）` と書き、「記録」は足さない。ただし値が `feature-dev` で feature-dev が有効でない（上の `plugin-enabled.sh` が `0`）なら U4 として聞く。値が `self` なら F7 の「自分で進める」→ へ進む（前に利用者が選んだ値なので、下の「自動では選ばない」には当たらない）
2. U2・U3 に当たる → 聞く
3. F と L をそれぞれ判定する。F だけに当たる → feature-dev（U4 に当たれば聞く）/ L だけに当たる → 軽量フロー / 両方に当たる・どちらにも当たらない → U1 で聞く

**feature-dev にする**（どれか 1 つに当たる）:
- F1 未決の判断が Issue に挙がっている（「決めること」「案は 2 つ」「どちらにするか」など）
- F2 複数レイヤーにまたがる（DB・API・UI・URL。プラグインなら hook・skill・script・mod のうち複数）
- F3 `scope_size: large`
- F4 新しい部品を作る（新しい skill・agent・hook・command・モジュール）
- F5 既存パターンの調査が要ると Issue に書いてある

**軽量フローにする**（全部に当たる）:
- L1 方針が決まっている（計画・対応方針・根本原因・期待する動作が具体的で、未決の判断が無い）
- L2 影響範囲が読めている（変更箇所がファイル名か file:line で挙がっている）
- L3 `type` が `bugfix` か `debt`、または `scope_size` が small か medium の `feature`

**決めきれない**（どれか 1 つに当たれば、F7 の AskUserQuestion を出す）:
- U1 F と L の答えが割れる（L1〜L3 を満たし、F のどれかにも当たる）、またはどちらも満たさない
- U2 Issue に方針が無い（概要だけ・計画がプレースホルダのまま）
- U3 `type: investigation`（調査で終わるか実装まで行くかが Issue から読めない）
- U4 判断が feature-dev になったが、feature-dev が有効でない

「自分で進める」は自動では選ばない（AskUserQuestion の選択肢には残す）。

## 決めた後

- **決めた回**: F6 の報告の冒頭（Issue 情報の直後）に次の 1 行を置き、確認を出さずに F7 の該当する選択肢の行（「feature-dev」→ / 「軽量フロー」→。見る順の 1 の `self` は「自分で進める」→）の手順へ進む。ブランチを作るときの AskUserQuestion（F7 の「ブランチ未作成のとき」）は今のまま出す
  `進め方: 軽量フロー（Issue から判断: L1〜L3 — <根拠 1 句>）。変えるなら返信で`
  `進め方: feature-dev（Issue から判断: F2 — <根拠 1 句>）。変えるなら返信で`（当たった F の記号を書く）
  `進め方: 自分で進める（前回の記録（<work_mode_by>））`（見る順の 1 の `self`）
- **feature-dev を起動した回**（決めた回・聞いて決めた回・見る順の 1 の回のどれでも）: feature-dev は「記録」を読まないので、起動した後に利用者から進め方を変えるよう言われたら、feature-dev の手順の途中でもこの doc の「記録」に従って行を残してから移る（`work_mode_by: auto` なら `覆した`、それ以外は `変えた`）
- **決めきれない回**: F7 の AskUserQuestion の question に、当たった U の記号と理由を 1 句添える（例: `U1: 方針は決まっているが hook と skill にまたがる`）。U4 の回は F7 の規則どおり feature-dev の選択肢を外す

## 記録

決めた回も聞いて決めた回も、進め方が決まったら Issue ファイルに残す。

- frontmatter に次の 2 キーを書く（1 行 1 キー。キーが無ければ足し、あれば書き換える）:
  - `work_mode`: `feature-dev` / `lightweight` / `self`（自分で進める）
  - `work_mode_by`: `auto`（判断基準で決めた）/ `asked`（決めきれずに聞いて決めた）/ `user`（利用者の指示で決まった・変わった。自動の判断を覆した回を含む）
- 更新履歴に 1 行足す（表のテンプレートなら表の 1 行、箇条書きなら箇条の 1 行。根拠に `|` を書かない）:
  `YYYY-MM-DD: 進め方を<決めた|覆した|変えた>: [<前の work_mode>（<前の work_mode_by>）→ ]<work_mode>（<work_mode_by>）— <根拠（F / L / U の記号つき）>`
  - `決めた`: F7 で初めて決めた回
  - `覆した`: `work_mode_by: auto` で決めた後に、利用者が別の進め方を指示した回（どの時点でも）。`work_mode_by` を `user` にする
  - `変えた`: それ以外で途中から進め方を変えた回（軽量フローから feature-dev へ勧め直して変えた回を含む）。`work_mode_by` は変えた理由に合わせる（勧め直しなら `auto`、聞いて決めたなら `asked`、利用者の指示なら `user`）
- session-context（Phase CTX）を書いた後に `覆した`・`変えた` の行を残した回は、`.claude/session-context.md` の `work_mode` も同じ値に書き換え（キーが無ければ足し）、`last_updated` も更新する
- **書く時機**: 決めた直後、F7 の「ブランチ未作成のとき」より前に書く。書く Issue ファイルは Phase F3.2 の 1 と同じ決め方で選ぶ（今のチェックアウト。F2.5 で移った回は移り先）。`{DATA_DIR}` を git で追跡している repo で `none` から worktree へ移る回は、`branch-setup.md` の 5 の「この skill がメイン側で書き換えたファイル」として扱う。F7 の「Phase F3.2 の後回しの回」は、その締めと同じ時点・同じファイルに同じ Edit で書く
- **止められた回**（SKILL.md の Phase 0 の 2。隔離された worktree のセッションが、メインのチェックアウトの Issue ファイルを書く回）: 回り込まずに、書くはずだったキーと値・更新履歴の行を最終報告の「DATA_DIR に未反映」に並べて進む
- **記録しない回**: 見る順の 1 で前回の値をそのまま使った回、`TASK_INTENT = continue` の回、`feature_dev_plan:` で選択を省いた回、既存の作業がある続きの回（`here` / `moved` / `branch`）。Event Bus には publish しない（`.claude/events.jsonl` は worktree ごとに別のファイルで、worktree で publish したイベントは main で回す retrospective から見えない）

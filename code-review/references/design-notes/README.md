# design-notes（実行時には読まない）

**レビュー実行中に読むファイルは 1 つも無い。** ここにあるのは「なぜその規範になっているか」— 実測値・失敗の履歴・却下した代替案・判断待ちの観測ログ。規範（何をせよ）は `references/` 直下のガイド本体にあり、実行にはそちらだけで足りる。

読むのは **ガイド本体を編集するとき**。規範をゆるめる／変える前に、その規範が何を防いでいたのかをここで確認する。

| ファイル | 対応するガイド |
|---|---|
| `orchestration-rationale.md` | `orchestration-guide.md` 系（並列発行 / HEAD SHA / ファイル経由渡し / effort 設計 / 旧版の起動し直しと担当ファイルの絞り込み / 旧 `## 8` の観点カバレッジ検算） |
| `triage-rationale.md` | `triage-guide.md` 系（旧版の構成規則と規模キャップの実測 / wave 可視化 / 世代による警告を外した経緯 / 縮小のロールバック条件と監視 / 未解決の観測） |
| `scoring-rationale.md` | `scoring-guide.md`（2 軸の必要性 / 旧版の反証 verdict の反映と加減算 / `severity-inflated` の穴 / パネル運用の将来拡張） |
| `pr-context-format.md` | `scripts/fetch-pr-context.sh` の出力フォーマット |
| `orchestration-dynamic-rounds.md` | 旧版の review・self-review の動的ラウンド（meta-reviewer / 冷や読み skeptic / 反証レイヤー）の実行手順。review-retro.sh・publish-review-event.sh が旧版の記録を判定する根拠（GitHub issue #712 で移した） |
| `triage-dynamic-gates.md` | 旧版の動的ラウンドの起動ゲート。同上 |
| `pending-optimizations.md` | **未実装の最適化案**と計測の基準値（実装したらこのファイルから消す） |

## なぜ分けたか

ガイド本体は毎レビューでメインコンテキストに読み込まれる。根拠の散文は **Opus 5 が規範に従うためには不要**（規則があれば従える）だが、**将来の編集者が規範を壊さないためには必要**。読者が違うので、ファイルを分けて読み込みタイミングも分けた。

**根拠を消したわけではない。** 規範を変更する PR では、対応する design-note の更新も同時に行う。ガイド本体から `design-notes/*.md` への参照が切れていないかは、その PR のレビュー観点に含める。

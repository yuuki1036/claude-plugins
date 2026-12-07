#!/usr/bin/env bash
# `commit:receipt_checked`（hooks/scripts/receipt-log.sh が commit ごとに 1 行書く）を集計する（GitHub issue #429）。
# commit の時点で self-review の記録と照合する警告を入れたら、どれだけ鳴るかを見積もる。
#
# 使い方:
#   receipt-report.sh                       # この repo の events.jsonl の全期間
#   receipt-report.sh --since 2026-12-06    # その日（UTC）以降だけ
#   receipt-report.sh --logs a.jsonl b.jsonl  # 複数のログを合算する（ほかのマシンの分など。sha で重複を除く）
#   receipt-report.sh --json                # 機械可読（0 件・ログ不在でも JSON を返す）
#
# 内訳の読み方:
#   一致                  … self-review でレビューした内容のまま commit した（警告は鳴らない）
#   レビューの後に変わった … tree と一致しないファイルのどれかを、レビューで見ていた（鳴る）。self-review の
#                           Step 7 の修正（publish の後に直す）・`git add -p` で一部だけ commit・pre-commit の
#                           formatter の書き換えもここに入る。誤って鳴る側の候補はここ
#                           別のブランチの self-review がそのファイルを変えていた回も入る（tree は repo 全体から引く）
#   レビューの記録が無い   … 一致しないファイルをどのレビューでも見ていない（self-review の tree が無い回を含む。鳴る）。
#                           レビューを飛ばした commit の候補
#   照合できない           … tree が消えた・git のエラー（鳴らない側に数える）
# 出力にパスを出さない（issue に貼る行なので）。
#
# 終了コード: 0 = 集計した（ログが無い回も案内を出して 0）/ 2 = 引数の誤り・python が無い・集計が異常終了した
set -uo pipefail

SINCE=""; AS_JSON=0; EXPLICIT_LOGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --since) [ $# -ge 2 ] || { echo "FATAL: --since に値が必要" >&2; exit 2; }; SINCE="$2"; shift 2 ;;
    --json)  AS_JSON=1; shift ;;
    --logs)
      shift
      while [ $# -gt 0 ] && [ "${1#--}" = "$1" ]; do EXPLICIT_LOGS+=("$1"); shift; done
      [ ${#EXPLICIT_LOGS[@]} -gt 0 ] || { echo "FATAL: --logs にパスが必要" >&2; exit 2; }
      ;;
    *) echo "FATAL: 未知の引数: $1" >&2; exit 2 ;;
  esac
done
# grep は行ごとに照合するので使わない（改行を含む値は、どれか 1 行が日付なら通る）
if [ -n "$SINCE" ] && ! [[ "$SINCE" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]]; then
  echo "FATAL: --since は YYYY-MM-DD（受領: '$SINCE'）" >&2
  exit 2
fi

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/review-paths.sh
# 読み取りだけなので `review_paths_init`（一時 dir の作成）は呼ばない
. "$HERE/lib/review-paths.sh"

if [ ${#EXPLICIT_LOGS[@]} -gt 0 ]; then
  # 明示したパスが読めないのは指定の誤りなので、「記録が少ない」に化けさせずに止める
  for _log in "${EXPLICIT_LOGS[@]}"; do
    [ -f "$_log" ] || { echo "FATAL: --logs のパスが読めない: $_log" >&2; exit 2; }
  done
  REVIEW_EVENT_LOGS=("${EXPLICIT_LOGS[@]}")
elif ! review_event_logs; then
  if [ "$AS_JSON" = "1" ]; then
    echo '{"n":0,"reason":"no-events-log"}'
  else
    echo "## commit 時のレビュー照合"
    echo "記録（.claude/events.jsonl）がまだ無い。code-review を入れた状態で commit すると記録が出る。"
  fi
  exit 0
fi

command -v python3 >/dev/null 2>&1 || { echo "FATAL: python3 が必要" >&2; exit 2; }

# 未捕捉の例外で stdout が空のまま 0 を返すと「記録が無い」と読まれるので、判定不能（2）にする。
# `||` は heredoc と同じ行に置く（改行すると後ろがヒアドキュメントの本体に食われる）
report_fatal() {
  echo "FATAL: 集計が異常終了した（stderr の traceback を参照）" >&2
  exit 2
}

RECEIPT_SINCE="$SINCE" RECEIPT_JSON="$AS_JSON" \
  python3 - ${REVIEW_EVENT_LOGS[@]+"${REVIEW_EVENT_LOGS[@]}"} <<'PY' || report_fatal
import json, os, sys

since = os.environ.get("RECEIPT_SINCE") or ""
as_json = os.environ.get("RECEIPT_JSON") == "1"

# (checked, matched, would_fire) → 区分。receipt-log.sh の冒頭の表と同じ
KINDS = {
    (True, True, False): "matched",
    (True, False, True): "changed",
    (False, False, True): "no_receipt",
    (False, False, False): "unverifiable",
}
LABELS = {
    "matched": "一致",
    "changed": "レビューの後に変わった",
    "no_receipt": "レビューの記録が無い",
    "unverifiable": "照合できない",
    "other": "その他（語彙外の組み合わせ）",
}

rows = {}
for path in sys.argv[1:]:
    # 非 UTF-8 のバイトで止めない（壊れた 1 行で全体を読めなくしない）
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"commit:receipt_checked"' not in line:
                continue  # mutation-ok: 速さのための前段の絞り込み。外しても下の event の判定が同じ行を落とす（差が出るのは event 名を \u エスケープで書いた行だけで、publish はそう書かない）
            try:
                ev = json.loads(line)
            except (ValueError, RecursionError):  # 深い入れ子の行は RecursionError になる
                continue
            if not isinstance(ev, dict) or ev.get("event") != "commit:receipt_checked":
                continue
            ts = ev.get("ts")
            p = ev.get("payload")
            if not isinstance(ts, str) or not isinstance(p, dict):
                continue
            if since and ts[:10] < since:
                continue
            sha = p.get("sha")
            if not isinstance(sha, str) or not sha:
                continue
            # 同じ commit が 2 つのログに入ることがある（ログの候補 2 つが同じ実体・複数マシンの合算）
            if sha in rows:
                continue
            key = (p.get("checked") is True, p.get("matched") is True, p.get("would_fire") is True)
            rows[sha] = KINDS.get(key, "other")

n = len(rows)
counts = {k: 0 for k in LABELS}
for kind in rows.values():
    counts[kind] += 1
fire = counts["changed"] + counts["no_receipt"]

if as_json:
    print(json.dumps({"n": n, "since": since or None, "would_fire": fire,
                      "would_fire_rate": round(fire / n, 3) if n else None,
                      "counts": counts}, ensure_ascii=False))  # mutation-ok: 値は数・null・YYYY-MM-DD の日付と ASCII のキーだけで、非 ASCII を含まない
    sys.exit(0)

print("## commit 時のレビュー照合")
print(f"期間: {since + ' 以降' if since else '全期間'} / commit {n} 件")
if not n:
    print("この期間の記録が無い。")
    sys.exit(0)
print(f"鳴るはずだった: {fire} 件（{fire / n:.1%}）")
print()
print("| 区分 | 件数 | 割合 |")
print("|---|---|---|")
for k, label in LABELS.items():
    if k == "other" and not counts[k]:
        continue
    print(f"| {label} | {counts[k]} | {counts[k] / n:.1%} |")
PY
exit 0

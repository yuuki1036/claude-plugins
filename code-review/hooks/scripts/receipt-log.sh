#!/usr/bin/env bash
# receipt-log.sh — PostToolUse hook (Bash: git commit)
# commit した内容が、直近の self-review でレビューした内容と同じかを照合し、`commit:receipt_checked` を記録する
# （GitHub issue #429）。止めない・警告しない・stdout に何も出さない。1 週間の記録で、照合を警告に上げたときに
# 誤って鳴る割合を測るための実験で、集計は scripts/receipt-report.sh。
#
# 照合: self-review の `review:completed` の `reviewed_tree`（triage-signals.sh が作る、レビューした内容の tree）と、
# commit が変えたファイルを 1 つずつ比べる。中身が同じなら、間に `git add` や commit があっても一致する。
# PreToolUse で index を見る案は採らない（`git add` と同じコマンドで commit する回が m1 で 83.6%）。
#
# payload の 3 値（`sha` のほかに足さない。commit メッセージ・diff・パスは入れない）:
#   全ファイルがどれかの tree と一致した             → checked=true  matched=true  would_fire=false
#   一致しないファイルのどれかを、レビューで見ていた → checked=true  matched=false would_fire=true
#     （レビューの後に変わった。どれかの tree でそのファイルが commit の親と違う = レビューの diff に入っていた）
#   一致しないファイルをどのレビューでも見ていない   → checked=false matched=false would_fire=true
#     （レビューの記録が無い。self-review の tree が 1 つも無い回もここ）
#   tree が消えた（gc）・git のエラーで決められない  → checked=false matched=false would_fire=false
# 見ていたかを親との差で分けるのは、repo のどこかで self-review を回した後は tree がまず空にならず、
# 「一致しないファイルが残った」だけではレビューを飛ばした commit と、直してから commit した回を区別できないため。
# 最後の行は、消えた tree が一致の相手だった可能性があるので鳴る側に数えない。

source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh"
safe_hook_init "code-review:receipt-log"

# hooks.json の if: は `$()`・`$VAR` を含むコマンドなどで commit でなくても合う（CC の仕様）ので、自分でも判定する
INPUT=$(safe_hook_input)
if command -v jq &>/dev/null; then
  TOOL_NAME=$(echo "$INPUT" | jq -r '.tool_name // empty' 2>/dev/null || true)
  COMMAND=$(echo "$INPUT" | jq -r '.tool_input.command // empty' 2>/dev/null || true)
  HOOK_CWD=$(echo "$INPUT" | jq -r '.cwd // empty' 2>/dev/null || true)
else
  TOOL_NAME=$(echo "$INPUT" | grep -oE '"tool_name"[[:space:]]*:[[:space:]]*"[^"]+"' | head -1 | sed -E 's/.*:[[:space:]]*"([^"]+)"/\1/' || true)
  COMMAND=$(echo "$INPUT" | grep -oE '"command"[[:space:]]*:[[:space:]]*"[^"]+"' | head -1 | sed -E 's/.*"command"[[:space:]]*:[[:space:]]*"([^"]+)"/\1/' || true)
  HOOK_CWD=$(echo "$INPUT" | grep -oE '"cwd"[[:space:]]*:[[:space:]]*"[^"]+"' | head -1 | sed -E 's/.*"cwd"[[:space:]]*:[[:space:]]*"([^"]+)"/\1/' || true)
fi

[ "$TOOL_NAME" != "Bash" ] && safe_hook_error Validation "not a Bash tool"
[ -z "$COMMAND" ] && safe_hook_error Validation "empty command"

# クオート内を除去してから判定する（コミットメッセージ中の "git commit" で誤発火しない）。
# `--dry-run` / `--help` / `--amend` の除外はしない。dry-run と help は reflog を動かさないので下で落ち、
# amend は commit の内容を変えるので照合の対象にする。sed はクオートを行ごとに外すので、複数行のメッセージに
# `--help` と書いただけで取りこぼすことにもなる
CMD_STRIPPED=$(printf '%s' "$COMMAND" | sed -E "s/'[^']*'//g; s/\"[^\"]*\"//g")
if ! printf '%s\n' "$CMD_STRIPPED" | grep -qE '(^|[^[:alnum:]_])git[[:space:]]+((-C|-c)[[:space:]]+[^[:space:]]+[[:space:]]+|--?[^[:space:]]+[[:space:]]+)*commit([[:space:]]|$)'; then
  safe_hook_error Validation "not a git commit command"
fi

# 入力の cwd（Claude が commit した作業ツリー）へ移ってから判定する。Desktop の worktree のセッションでは、hook は
# メインのチェックアウトの root で走る（CC の docs の worktrees の頁）。そこで reflog を読むとメインの HEAD を見て、
# worktree の commit を毎回「HEAD が更新されていない」で落としていた（GitHub issue #429。この hook を入れてから 5 日、m1 の記録が 0 件だった）
if [ -n "$HOOK_CWD" ] && [ -d "$HOOK_CWD" ]; then
  cd "$HOOK_CWD" 2>/dev/null || safe_hook_error NotFound "cannot cd to hook cwd"
fi
git rev-parse --git-dir >/dev/null 2>&1 || safe_hook_error NotFound "not a git repository"
# index を refresh する porcelain を使わないが、念のため任意のロックも取らせない
export GIT_OPTIONAL_LOCKS=0

# このコマンドが「この」リポジトリに commit を作ったかを、HEAD の reflog の最新エントリで確かめる
# （dev-workflow の on-commit.sh と同じ判定。プラグイン間で依存しないので複製している）。commit の時刻（%ct）は
# pre-commit hook の前に刻まれるので使わない。窓の 600 秒は Bash ツールの timeout の上限
REFLOG_WINDOW_SEC=600
NOW=$(date +%s)
LATEST=$(git reflog -n 1 --date=unix --format='%H %gd %gs' 2>/dev/null || true)
[ -z "$LATEST" ] && safe_hook_error NotFound "no reflog entry for HEAD"
SHA=$(printf '%s' "$LATEST" | awk '{print $1}')
REFLOG_TS=$(printf '%s' "$LATEST" | sed -E 's/^[^ ]+ HEAD@\{([0-9]+)\}.*/\1/')
REFLOG_ACTION=$(printf '%s' "$LATEST" | awk '{print $3, $4}')
case "$SHA" in ''|*[!0-9a-f]*) safe_hook_error Validation "unparseable sha: $LATEST" ;; esac
case "$REFLOG_TS" in ''|*[!0-9]*) safe_hook_error Validation "unparseable reflog: $LATEST" ;; esac
if [ $((NOW - REFLOG_TS)) -gt "$REFLOG_WINDOW_SEC" ]; then  # mutation-ok: 窓ちょうど 600 秒の 1 秒の境界は、実行中に秒が進むので決定的にテストできない
  safe_hook_error Validation "HEAD was not updated by this command"
fi
# merge の commit は取り込んだ側のファイルが全部対象に出て、ほぼ毎回鳴る側に入るので数えない
case "$REFLOG_ACTION" in
  "commit (merge):"*) safe_hook_error Validation "merge commit" ;;
  commit*) ;;
  *) safe_hook_error Validation "latest reflog entry is not a commit: $REFLOG_ACTION" ;;
esac

# 書き先は review:completed と同じ（publish-review-event.sh の MAIN_ROOT と同じ式）。worktree のセッションでも
# メインのチェックアウトの events.jsonl に書く。`.claude/` が無い repo には作らない（self-review を使っていない repo）
GCD=$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)
[ -n "$GCD" ] || safe_hook_error NotFound "no git common dir"
MAIN_ROOT=$(cd "$GCD/.." 2>/dev/null && pwd || true)
[ -n "$MAIN_ROOT" ] && [ -d "$MAIN_ROOT/.claude" ] || safe_hook_error NotFound "no .claude dir in main root"
export CLAUDE_PROJECT_DIR="$MAIN_ROOT"

# 同じ sha を記録済みなら出さない。パイプ + `grep -q` にしない（pipefail 下で SIGPIPE を受けると条件が偽に倒れる）
LOGGED=$(event_bus_tail "commit:receipt_checked" 50 || true)
if [[ "$LOGGED" == *"\"sha\":\"${SHA}\""* ]]; then
  safe_hook_error Validation "commit:receipt_checked for ${SHA} already logged"
fi

TMP=$(mktemp "${TMPDIR:-/tmp}/cr-receipt.XXXXXX") || safe_hook_error Unexpected "mktemp failed"
trap 'rm -f "$TMP"' EXIT

# commit が変えたファイル（merge は上で外した。--root は最初の commit でも空にしない）
if ! git diff-tree --root --no-commit-id -r --no-renames --name-only -z "$SHA" > "$TMP" 2>/dev/null; then
  safe_hook_error Unexpected "diff-tree failed for ${SHA}"
fi
REMAIN=()
while IFS= read -r -d '' p; do
  REMAIN+=("$p")
done < "$TMP"
# 空の commit は比べる対象が無い（pathspec が空のまま diff-tree を呼ぶと tree 全体の比較になる）
[ ${#REMAIN[@]} -gt 0 ] || safe_hook_error Validation "empty commit"

# 直近の self-review の tree（新しい順に最大 50 個）。読み先は review_event_logs（候補は 2 つ / lib/review-paths.sh）
# shellcheck source=../../scripts/lib/review-paths.sh
. "${CLAUDE_PLUGIN_ROOT}/scripts/lib/review-paths.sh" 2>/dev/null || safe_hook_error Dependency "review-paths.sh not found"
TREES=""
if review_event_logs; then
  for log in ${REVIEW_EVENT_LOGS[@]+"${REVIEW_EVENT_LOGS[@]}"}; do
    # grep が 0 件で exit 1 を返しても止めない（set -e で落ちると「記録なし」の回が丸ごと記録されない）。
    # `:` の前後の空白は許す（publish は詰めて書くが、手で足した行・別の書き手の行を落とさない）。
    # JSON パーサ（python / jq）で読まないのは hook の timeout 5 秒に起動のコストを載せないため。
    # publish は 1 イベントを 1 行の compact JSON で書くので、1 行の中の 3 つのキーで足りる
    FOUND=$(grep -E '"event"[[:space:]]*:[[:space:]]*"review:completed"' "$log" 2>/dev/null \
      | grep -E '"plugin"[[:space:]]*:[[:space:]]*"code-review:self-review"' \
      | grep -oE '"reviewed_tree"[[:space:]]*:[[:space:]]*"[0-9a-f]{40,64}"' \
      | sed -E 's/.*"([0-9a-f]+)"$/\1/' || true)
    if [ -n "$FOUND" ]; then
      TREES="${TREES}${FOUND}"$'\n'
    fi
  done
fi
TREES=$(printf '%s' "$TREES" | awk 'NF && !seen[$0]++' | tail -n 50 || true)

CHECKED=false; MATCHED=false; WOULD_FIRE=true
if [ -n "$TREES" ]; then
  COMPARED=0; UNSURE=0; LIVE=()
  # 新しい tree から順に比べ、一致しなかったファイルだけを次の tree に回す
  while IFS= read -r t; do
    if [ ${#REMAIN[@]} -eq 0 ]; then
      break  # mutation-ok: continue にしても残りの tree は毎回この if で読み飛ばされ、COMPARED・UNSURE・LIVE は変わらない
    fi
    if ! git cat-file -e "${t}^{tree}" 2>/dev/null; then
      UNSURE=1
      continue  # mutation-ok: 外しても下の diff-tree が消えた tree で失敗して UNSURE=1 のまま。LIVE に入っても、UNSURE=1 の回は LIVE を読まない
    fi
    LIVE+=("$t")
    if git --literal-pathspecs diff-tree -r --no-renames --name-only -z "$t" "$SHA" -- "${REMAIN[@]}" > "$TMP" 2>/dev/null; then
      COMPARED=1
      REMAIN=()
      while IFS= read -r -d '' p; do
        REMAIN+=("$p")
      done < "$TMP"
    else
      UNSURE=1
    fi
  done < <(printf '%s\n' "$TREES" | awk '{ l[NR] = $0 } END { for (i = NR; i > 0; i--) print l[i] }')
  if [ ${#REMAIN[@]} -eq 0 ]; then
    CHECKED=true; MATCHED=true; WOULD_FIRE=false
  elif [ "$COMPARED" = "1" ] && [ "$UNSURE" = "0" ]; then
    # 一致しなかったファイルを、どれかの tree が commit の親と違う内容で持っていたか（最初の commit は空の tree と比べる）
    PARENT=$(git rev-parse -q --verify "${SHA}^1" 2>/dev/null || git hash-object -t tree /dev/null 2>/dev/null || true)
    if [ -z "$PARENT" ]; then
      WOULD_FIRE=false
    else
      for t in "${LIVE[@]}"; do
        if ! git --literal-pathspecs diff-tree -r --no-renames --name-only -z "$t" "$PARENT" -- "${REMAIN[@]}" > "$TMP" 2>/dev/null; then
          CHECKED=false; WOULD_FIRE=false
          break
        fi
        if [ -s "$TMP" ]; then
          CHECKED=true
          break
        fi
      done
    fi
  else
    WOULD_FIRE=false
  fi
fi

event_bus_publish "commit:receipt_checked" \
  "{\"sha\":\"${SHA}\",\"checked\":${CHECKED},\"matched\":${MATCHED},\"would_fire\":${WOULD_FIRE}}"
exit 0

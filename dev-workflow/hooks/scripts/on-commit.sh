#!/usr/bin/env bash
# on-commit.sh — PostToolUse hook (Bash matcher)
# git commit が成功した直後に `commit:created` イベントを Event Bus へ発行する

source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/safe-hook.sh"
source "${CLAUDE_PLUGIN_ROOT}/hooks/lib/command-match.sh"
safe_hook_init "dev-workflow:on-commit"

INPUT=$(safe_hook_input)

# tool_input.command を抽出
if command -v jq &>/dev/null; then
  COMMAND=$(echo "$INPUT" | jq -r '.tool_input.command // empty' 2>/dev/null || true)
  TOOL_NAME=$(echo "$INPUT" | jq -r '.tool_name // empty' 2>/dev/null || true)
  HOOK_CWD=$(echo "$INPUT" | jq -r '.cwd // empty' 2>/dev/null || true)
else
  COMMAND=$(echo "$INPUT" | grep -oE '"command"[[:space:]]*:[[:space:]]*"[^"]+"' | head -1 | sed -E 's/.*"command"[[:space:]]*:[[:space:]]*"([^"]+)"/\1/' || true)
  TOOL_NAME=$(echo "$INPUT" | grep -oE '"tool_name"[[:space:]]*:[[:space:]]*"[^"]+"' | head -1 | sed -E 's/.*"tool_name"[[:space:]]*:[[:space:]]*"([^"]+)"/\1/' || true)
  HOOK_CWD=$(echo "$INPUT" | grep -oE '"cwd"[[:space:]]*:[[:space:]]*"[^"]+"' | head -1 | sed -E 's/.*"cwd"[[:space:]]*:[[:space:]]*"([^"]+)"/\1/' || true)
fi

# Bash 以外は無視
[ "$TOOL_NAME" != "Bash" ] && safe_hook_error Validation "not a Bash tool: $TOOL_NAME"
[ -z "$COMMAND" ] && safe_hook_error Validation "empty command"

COMMIT_ARGS=$(command_match_git "$COMMAND" commit) || safe_hook_error Validation "not a git commit command"
SKIP_FLAGS='--dry-run|--help|--amend'
# 除外するフラグが、すべての commit に付いているときだけ終わる。--amend は HEAD を上書きするので、新規 commit イベントとは
# 扱わない（dedup の責務をこちらに寄せる）
if ! grep -qvE -- "$SKIP_FLAGS" <<< "$COMMIT_ARGS"; then
  safe_hook_error Validation "skipped commit flavor"
fi

# 入力の cwd（Claude が commit した作業ツリー）で判定する。Desktop の worktree のセッションでは、hook は
# メインのチェックアウトの root で走る（CC の docs の worktrees の頁）。そこで reflog を読むとメインの HEAD を見て、
# worktree の commit を毎回「HEAD が更新されていない」で落としていた（GitHub issue #429。2026-11-08 を最後に commit:created が出ていなかった）
# `git -C <dir> commit` は <dir> を見る。読み取れない dir（変数など）が混じる回は、cwd も見る。複数あれば、新しい commit が
# できている最初の dir を選ぶ（出すイベントは 1 コマンドに 1 つ）
[ -n "$HOOK_CWD" ] && [ -d "$HOOK_CWD" ] || HOOK_CWD=$PWD
PROJECT_GCD=""
if [ -n "${CLAUDE_PROJECT_DIR:-}" ]; then PROJECT_GCD=$(command_match_repo "$CLAUDE_PROJECT_DIR"); fi
COMMIT_DIRS=$(command_match_git_dirs "$COMMAND" commit "$HOOK_CWD" "$SKIP_FLAGS" ran || true)
if [ "$(grep -c . <<< "$COMMIT_DIRS" || true)" -lt "$(grep -cvE -- "$SKIP_FLAGS" <<< "$COMMIT_ARGS" || true)" ]; then
  COMMIT_DIRS="${COMMIT_DIRS:+${COMMIT_DIRS}$'\n'}${HOOK_CWD}"
fi

# このコマンドが「この」リポジトリに commit を作ったかを、HEAD の reflog の最新エントリで確かめる。
# コマンド文字列だけでは決まらない: `cd <別 repo> && git commit` / `git -C <別 repo> commit` /
# 失敗した commit（nothing to commit）でも文字列は一致し、以前はこの repo の古い HEAD を
# commit:created として発行していた（実測: 使い捨て repo での検証 commit から 6 件）。
# commit の時刻（%ct）は pre-commit hook の**前**に刻まれるので使えない（この repo の pre-commit は
# 約 6 分）。reflog の時刻は HEAD を更新した時点＝ hook の後。窓の 600 秒は Bash ツールの timeout 上限
REFLOG_WINDOW_SEC=600
NOW=$(date +%s)
# 同じ sha を発行済みなら出さない（窓の中で別 repo の commit が走ったときの重複を止める）。
# subscriber 側の dedup は引き続き必要（publisher はベストエフォートで冪等にしているだけ）
# パイプ + `grep -q` にしない: pipefail 下で tail が SIGPIPE を受けると条件が偽に倒れ、重複を通す
PUBLISHED=$(event_bus_tail "commit:created" 50 || true)

# <dir> の HEAD が未発行の新しい commit なら、SHA に入れて 0 を返す。でなければ理由を SKIP_KIND と SKIP_REASON に入れて 1 を返す
find_new_commit() {
  local latest reflog_ts action
  SKIP_KIND=NotFound
  if ! git -C "$1" rev-parse --git-dir >/dev/null 2>&1; then SKIP_REASON="not a git repository"; return 1; fi
  # 発行先は CLAUDE_PROJECT_DIR の events.jsonl なので、別の repo の commit は発行しない。cwd は Claude の `cd` に付いて
  # 動くので、`cd <別 repo> && git commit` の後は別の repo の reflog を読む（同じ repo の worktree は common dir が同じ）
  if [ -n "$PROJECT_GCD" ] && [ "$PROJECT_GCD" != "$(command_match_repo "$1")" ]; then
    SKIP_KIND=Validation
    SKIP_REASON="commit in another repository"
    return 1
  fi
  latest=$(git -C "$1" reflog -n 1 --date=unix --format='%h %gd %gs' 2>/dev/null || true)
  if [ -z "$latest" ]; then SKIP_REASON="no reflog entry for HEAD"; return 1; fi
  SKIP_KIND=Validation
  SHA=$(printf '%s' "$latest" | awk '{print $1}')
  reflog_ts=$(printf '%s' "$latest" | sed -E 's/^[^ ]+ HEAD@\{([0-9]+)\}.*/\1/')
  action=$(printf '%s' "$latest" | awk '{print $3, $4}')
  case "$reflog_ts" in ''|*[!0-9]*) SKIP_REASON="unparseable reflog: $latest"; return 1 ;; esac
  if [ $((NOW - reflog_ts)) -gt "$REFLOG_WINDOW_SEC" ]; then  # mutation-ok: 窓ちょうど 600 秒の 1 秒の境界は、実行中に秒が進むので決定的にテストできない
    SKIP_REASON="HEAD was not updated by this command"
    return 1
  fi
  case "$action" in
    "commit (amend):"*) SKIP_REASON="latest reflog entry is an amend"; return 1 ;;
    commit*) ;;
    *) SKIP_REASON="latest reflog entry is not a commit: $action"; return 1 ;;
  esac
  if [[ "$PUBLISHED" == *"\"sha\":\"${SHA}\""* ]]; then
    SKIP_REASON="commit:created for ${SHA} already published"
    return 1
  fi
}

COMMIT_DIR=""
while IFS= read -r dir; do
  if find_new_commit "$dir"; then COMMIT_DIR=$dir; break; fi
done <<< "$COMMIT_DIRS"
[ -n "$COMMIT_DIR" ] || safe_hook_error "$SKIP_KIND" "$SKIP_REASON"
if [ "$COMMIT_DIR" != "$PWD" ]; then
  cd "$COMMIT_DIR" 2>/dev/null || safe_hook_error NotFound "cannot cd to the commit directory"
fi

SUBJECT=$(git log -1 --format=%s "$SHA" 2>/dev/null || true)
# Conventional Commits の type を先頭から抽出（feat / fix / refactor / chore / docs / test / perf / ci / build / style / revert）
# **`|| true` が要る**: 型なしメッセージだと grep が exit 1 を返し, safe-hook の ERR trap が
# 発火して**イベントを publish せずに exit 0 する**（型なしコミットで publish が丸ごと落ちる）
TYPE=$(printf '%s' "$SUBJECT" | grep -oE '^(feat|fix|refactor|chore|docs|test|perf|ci|build|style|revert)' | head -1 || true)
[ -z "$TYPE" ] && TYPE="other"

# 変更ファイル数（diff-tree -m --first-parent でマージコミットでも第一親との差分を数える）。
# --root: 親の無い最初のコミットでも空にならない（無いと 0 件になる）
#
# `|| echo 0` は使わない。**grep -c は 0 件でも "0" を出したうえで exit 1 する**ので、
# フォールバックが二重に出て "00" になり、payload が invalid JSON になる
# （event log の 1 行が壊れると、読み手が丸ごとパースできなくなる）
FILES_COUNT=$(git diff-tree --root --no-commit-id --name-only -r -m --first-parent "$SHA" 2>/dev/null | grep -cvE '^$' || true)
FILES_COUNT=$(printf '%s' "$FILES_COUNT" | tr -d '[:space:]')
# 数値以外が入り込んだら 0 に落とす（payload の JSON 妥当性は publisher の責務）
case "$FILES_COUNT" in ''|*[!0-9]*) FILES_COUNT=0 ;; esac

# fire-and-forget（上の発行済み判定はベストエフォート。dedup の責務は subscriber に残る）
event_bus_publish "commit:created" "{\"sha\":\"${SHA}\",\"type\":\"${TYPE}\",\"files\":${FILES_COUNT}}"

# PostToolUse なので stdout 注入は不要（無音 exit）
exit 0

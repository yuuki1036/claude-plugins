#!/usr/bin/env bash
# bash-guard-filters.sh — PreToolUse(Bash) の検査ごとの「検出器を起動するか」の事前フィルタ（GitHub issue #884）
#
# 入口の bash-guards.sh と、検査のスクリプトの両方がこの関数を呼ぶ。入口だけが狭いと、検査が
# 何も出さずに抜けるので、条件を 2 か所に書かない。規則を足したら、当たる形をここに足す。
#
# 引数はコマンド文字列（public_leak_relevant だけは hook の入力全体）。当たれば 0 を返す。

# 入口が照合を済ませて起動したか。検査は真なら自分の照合を省く（省いても、検出器まで進むだけで狭くはならない）
prefilter_matched() { [ -n "${BASH_GUARDS_MATCHED:-}" ]; }

# git commit の迂回か、guardrail の設定・辞書・キャッシュ、code-review の publish 設定 dir
# （claude-review）の改変に関係するか。環境変数で別の場所を指した場合は、その名前も対象にする
pre_commit_relevant() {
  local cmd=$1 env_path
  # `*git*commit*` とまとめると、`git` の多い長いコマンドで所要時間が長さの 2 乗で伸びる。順序を見ない分は広く当たる
  case "$cmd" in *commit*) case "$cmd" in *git*) return 0 ;; esac ;; esac
  case "$cmd" in *guardrail-protect*|*public-leak-guard*|*claude-review*) return 0 ;; esac
  for env_path in "${GUARDRAIL_SENSITIVE_DICT:-}" "${GUARDRAIL_PUBLIC_LEAK_CONFIG:-}" \
                  "${CLAUDE_REVIEW_CONFIG_DIR:-}" "${REVIEW_METRICS_CONFIG_DIR:-}"; do
    env_path=${env_path%/}
    if [ -n "$env_path" ] && [[ "$cmd" == *"$(basename "$env_path")"* ]]; then return 0; fi
  done
  return 1
}

# トークンの境界は検査の側が見る
gh_ref_relevant() {
  case "$1" in *gh*) return 0 ;; esac
  return 1
}

hook_isolation_relevant() {
  case "$1" in *hooks/scripts/*) return 0 ;; esac
  return 1
}

# 引用符とバックスラッシュを除いてから見る（`g"h"` のような書き方も拾う）
public_leak_relevant() {
  local input=$1 flat env_path env_base
  # パス・ID の欄（cwd / transcript_path / session_id 等）は落としてから見る。
  # 一時ディレクトリ名や `~/github/` のような cwd に gh / git が入るだけで検出器を起動しない
  flat=$(printf '%s' "$input" \
    | sed -E 's/"(cwd|transcript_path|session_id|tool_use_id|hook_event_name|permission_mode|agent_id|agent_type)"[[:space:]]*:[[:space:]]*"([^"\\]|\\.)*"//g' \
    | tr -d '"'"'"'\\' 2>/dev/null) || flat="$input"
  case "$flat" in
    *[Gg][Hh]*|*[Gg][Ii][Tt]*|*GUARDRAIL*|*guardrail-protect*|*sensitive-terms*|*public-leak*|*mcp__*) return 0 ;;
    *claude-review*|*CLAUDE_REVIEW_CONFIG_DIR*|*REVIEW_METRICS_CONFIG_DIR*) return 0 ;;
  esac
  for env_path in "${GUARDRAIL_SENSITIVE_DICT:-}" "${CLAUDE_REVIEW_CONFIG_DIR:-}" "${REVIEW_METRICS_CONFIG_DIR:-}"; do
    env_path=${env_path%/}
    if [ -n "$env_path" ]; then
      env_base=$(basename "$env_path")
      case "$flat" in *"$env_base"*) return 0 ;; esac
    fi
  done
  return 1
}

# Bash tool のシェル（`CLAUDE_CODE_SHELL` → `SHELL` の順）が zsh か
bash_tool_shell_is_zsh() {
  local shell_path="${CLAUDE_CODE_SHELL:-${SHELL:-}}"
  case "${shell_path##*/}" in zsh|zsh-*) return 0 ;; esac
  return 1
}

zsh_trap_relevant() {
  local cmd=$1
  local prefilter='\$[A-Za-z_0-9]+:|(^|[^A-Za-z0-9_])(path|status)([^A-Za-z0-9_]|$)|(^|[[:space:]])=[^[:space:]]|-[^[:space:]]*[][*?]|(^|[^A-Za-z0-9_])-i?(name|path|wholename|regex|lname)[[:space:]]|echo|PIPESTATUS'
  # パイプと `$?` は別の行にあることが多いので、行ごとに見る grep でなくコマンド全体で見る。
  # `*'|'*'$?'*` とまとめると、`|` の多い長いコマンドで所要時間が長さの 2 乗で伸びる
  case "$cmd" in *'$?'*|*'${?'*|*'$status'*|*'${status'*) case "$cmd" in *'|'*) return 0 ;; esac ;; esac
  grep -Eq -- "$prefilter" <<< "$cmd"
}

# 行単位の grep にしない（行継続で gh と引数が別の行に分かれると取りこぼす）
gh_read_relevant() {
  case "$1" in *gh*) ;; *) return 1 ;; esac
  case "$1" in *-c*) return 0 ;; esac    # `-c` / `--commit` / `--comments` のどれかを含む
  return 1
}

transcript_count_relevant() {
  case "$1" in *.claude/projects*) ;; *) return 1 ;; esac
  case "$1" in *grep*|*rg*) return 0 ;; esac
  return 1
}

# git の書き込み（ブランチの履歴・remote を動かすもの）。`git -C <dir>` は別の作業ツリーを
# 指しうるので対象にしない（照合元はこの作業ツリーの記録だけ）
branch_drift_relevant() {
  local write_re='(^|[;&|({[:space:]])git([[:space:]]+-c[[:space:]]+[^[:space:]]+)*[[:space:]]+(commit|merge|push|pull|rebase|reset|cherry-pick|revert|am)([[:space:]]|$)'
  case "$1" in *git*) ;; *) return 1 ;; esac
  printf '%s\n' "$1" | grep -qE -e "$write_re"
}

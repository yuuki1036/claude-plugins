#!/usr/bin/env bash
# memory-feedback.sh — retro Phase 0.7 の入力（auto memory の feedback）と、見せた記録
#
# 人が直した内容は Claude Code の auto memory に `metadata.type: feedback` として溜まるが、
# failure-journal が自動で拾うのは Claude の自己訂正だけで、人の修正を規約・事後条件・hook へ
# 昇格させる経路が無かった（GitHub issue #430）。
#
# 一度見せた feedback を次の retro で出し直さないため、見せた記録を台帳
# （memory-reviews.jsonl）に append する。memory のファイルは書き換えない（Claude Code が
# 管理するファイルで、書き換えると memory の整理とぶつかる）。台帳には本文を書かず、
# ファイル名と本文の sha256 だけを残す。本文を直すと digest が変わり、次の retro でまた出る。
#
# サブコマンド:
#   list  未レビューの feedback を JSON で出す
#   mark  見せた結果を台帳に 1 行 append する
#
# exit 0 成功 / 2 判定不能（jq・sha256 のコマンドが無い・引数不正）
set -euo pipefail

REVIEWS=""
MEMORY_DIR=""
NOW=""

usage() {
  cat <<'USAGE'
usage: memory-feedback.sh list [--memory-dir DIR] [--reviews PATH]
       memory-feedback.sh mark --file NAME --digest SHA256 --verdict accepted|rejected
                               [--target convention|postcondition|hook|skill|none]
                               （accepted では --target が必須。none は rejected とだけ組む）
                               [--reviews PATH] [--now ISO8601]

  --memory-dir DIR  memory の置き場（既定: ~/.claude/projects/<slug>/memory。slug はメインの
                    チェックアウトの絶対パスの英数字以外を - に置き換えたもの）
  --reviews PATH    台帳のパス（既定: メインのチェックアウトの .claude/failure-journal/memory-reviews.jsonl）

list の出力 JSON:
  memory_dir        探した memory の置き場
  exists            memory_dir があったか（false なら items は空。slug の導出を疑う）
  feedback_total    metadata.type: feedback のファイル数
  already_reviewed  そのうち、今の digest で台帳に載っているもの（items に出さない）
  items[]           file / name / description / digest / changed
                    （changed: 同じファイルを前の digest でレビュー済み = 本文が直された）
USAGE
}

_need_value() {
  if [ "$2" -lt 2 ]; then
    printf '%s に値がありません\n' "$1" >&2
    exit 2
  fi
}

_sha256() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 -- "$1" | awk '{print $1}'
  elif command -v sha256sum >/dev/null 2>&1; then
    sha256sum -- "$1" | awk '{print $1}'
  else
    printf 'sha256 を計算するコマンド（shasum / sha256sum）が見つかりません\n' >&2
    exit 2
  fi
}

# worktree のセッションでも、Claude Code はメインのチェックアウトの slug で memory を置く
# （m1 の実測: worktree のセッションの memory が -Users-...-claude-plugins/memory だった）。
# worktree のパスで slug を作ると別の（存在しない）置き場を探して「feedback 0 件」に化ける。
# 台帳も同じ根に置く: worktree ごとに台帳が分かれると、見せ済みの feedback が別の worktree で毎回出る
# linked worktree のときだけ common dir の親をメインとみなす。それ以外（通常の checkout・submodule・
# --separate-git-dir）は common dir の親が作業ツリーとは限らないので、作業ツリーの根をそのまま使う
_main_root() {
  local root gitdir common
  root="${CLAUDE_PROJECT_DIR:-$PWD}"
  if gitdir="$(git -C "$root" rev-parse --path-format=absolute --git-dir 2>/dev/null)" \
    && common="$(git -C "$root" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)"; then
    if [ "$gitdir" != "$common" ]; then
      root="$(dirname "$common")"
    else
      root="$(git -C "$root" rev-parse --show-toplevel 2>/dev/null || printf '%s' "$root")"
    fi
  fi
  printf '%s\n' "$root"
}

# slug は英数字以外をすべて - に置き換える（m1 の実測: パスの空白も - になっていた）
_default_memory_dir() {
  printf '%s/.claude/projects/%s/memory\n' "$HOME" "$(_main_root | sed 's|[^A-Za-z0-9]|-|g')"
}

_default_reviews() {
  printf '%s/.claude/failure-journal/memory-reviews.jsonl\n' "$(_main_root)"
}

# frontmatter（先頭行の --- から次の --- まで）から name / description / feedback かを読む。
# type は `metadata:` の下の入れ子と、旧形式のトップレベルの両方を受ける。
# description の折り返し（> / |）は続く字下げ行を空白でつなぐ
_frontmatter() {
  awk '
    NR == 1 { if ($0 !~ /^---[[:space:]]*$/) exit; infm = 1; next }
    infm && /^---[[:space:]]*$/ { exit }
    infm {
      if (folding) {
        if ($0 ~ /^[[:space:]]+[^[:space:]]/) { line = $0; sub(/^[[:space:]]+/, "", line); desc = desc (desc == "" ? "" : " ") line; next }
        folding = 0
      }
      if ($0 ~ /^[[:space:]]*type:[[:space:]]*["\047]?feedback["\047]?[[:space:]]*$/) fb = 1
      else if ($0 ~ /^name:/) { v = $0; sub(/^name:[[:space:]]*/, "", v); name = v }
      else if ($0 ~ /^description:/) {
        v = $0; sub(/^description:[[:space:]]*/, "", v)
        if (v ~ /^[>|][-+]?[[:space:]]*$/) { folding = 1; desc = "" } else desc = v
      }
    }
    END {
      gsub(/^["\047]|["\047]$/, "", name); gsub(/^["\047]|["\047]$/, "", desc)
      printf "%s\n%s\n%s\n", (fb ? "1" : "0"), name, desc
    }
  ' "$1"
}

cmd_list() {
  while [ $# -gt 0 ]; do
    case "$1" in
      --memory-dir) _need_value "$1" $#; MEMORY_DIR="$2"; shift 2 ;;
      --reviews)    _need_value "$1" $#; REVIEWS="$2";    shift 2 ;;
      -h|--help)    usage; exit 0 ;;
      *) printf '不明な引数: %s\n' "$1" >&2; usage >&2; exit 2 ;;
    esac
  done
  [ -n "$MEMORY_DIR" ] || MEMORY_DIR="$(_default_memory_dir)"
  [ -n "$REVIEWS" ] || REVIEWS="$(_default_reviews)"

  local exists=false items="" total=0 f fm fb name desc digest
  if [ -d "$MEMORY_DIR" ]; then
    exists=true
    for f in "$MEMORY_DIR"/*.md; do
      [ -f "$f" ] || continue
      # MEMORY.md は索引で、1 件の memory ではない
      if [ "$(basename "$f")" = "MEMORY.md" ]; then continue; fi
      fm="$(_frontmatter "$f")"
      fb="$(printf '%s\n' "$fm" | sed -n 1p)"
      [ "$fb" = "1" ] || continue
      name="$(printf '%s\n' "$fm" | sed -n 2p)"
      desc="$(printf '%s\n' "$fm" | sed -n 3p)"
      digest="$(_sha256 "$f")"
      total=$((total + 1))
      items="${items}$(jq -nc --arg file "$(basename "$f")" --arg name "$name" \
        --arg description "$desc" --arg digest "$digest" \
        '{file:$file,name:$name,description:$description,digest:$digest}')"$'\n'
    done
  fi

  # 壊れた行があっても list を止めないよう、JSON として読めない行と file / digest の無い行は読み飛ばす
  # 台帳は育ち続けるので、1 つのコマンド引数（--argjson）で渡すと Linux の引数長の上限に当たる。
  # 読み込んだ行は一時ファイル経由で --slurpfile に渡す
  # EXIT の trap は関数を抜けた後に走るので、local にせずグローバルに置く
  REVIEWED_FILE="$(mktemp)"
  trap 'rm -f "$REVIEWED_FILE"' EXIT
  if [ -f "$REVIEWS" ]; then
    jq -cR 'select(test("\\S")) | (fromjson? // empty)
      | select(type == "object" and (.file | type) == "string" and (.digest | type) == "string")
      | {file, digest}' -- "$REVIEWS" > "$REVIEWED_FILE"
  fi

  printf '%s' "$items" | jq -s \
    --arg memory_dir "$MEMORY_DIR" \
    --argjson exists "$exists" \
    --argjson total "$total" \
    --slurpfile reviewed "$REVIEWED_FILE" '
    . as $all
    | ($reviewed | map(.file + "\t" + .digest)) as $seen
    | ($reviewed | map(.file) | unique) as $seen_files
    | ($all | map(select(((.file + "\t" + .digest) as $k | $seen | index($k)) == null))) as $todo
    | {
        memory_dir: $memory_dir,
        exists: $exists,
        feedback_total: $total,
        already_reviewed: (($all | length) - ($todo | length)),
        items: ($todo | map(. + {changed: (.file as $f | ($seen_files | index($f)) != null)}))
      }'
}

cmd_mark() {
  local file="" digest="" verdict="" target=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --file)    _need_value "$1" $#; file="$2";    shift 2 ;;
      --digest)  _need_value "$1" $#; digest="$2";  shift 2 ;;
      --verdict) _need_value "$1" $#; verdict="$2"; shift 2 ;;
      --target)  _need_value "$1" $#; target="$2";  shift 2 ;;
      --reviews) _need_value "$1" $#; REVIEWS="$2"; shift 2 ;;
      --now)     _need_value "$1" $#; NOW="$2";     shift 2 ;;
      -h|--help) usage; exit 0 ;;
      *) printf '不明な引数: %s\n' "$1" >&2; usage >&2; exit 2 ;;
    esac
  done
  if [ -z "$file" ] || [ -z "$digest" ] || [ -z "$verdict" ]; then
    printf -- '--file / --digest / --verdict は必須です\n' >&2
    exit 2
  fi
  case "$verdict" in accepted|rejected) ;; *)
    printf -- '--verdict は accepted か rejected: %s\n' "$verdict" >&2; exit 2 ;;
  esac
  # accepted は昇格先を Phase 5 のレポートと Phase 6 の Issue 化で使うので、無いと後で辿れない
  if [ "$verdict" = "accepted" ] && [ -z "$target" ]; then
    printf -- '--verdict accepted には --target が要ります\n' >&2
    exit 2
  fi
  case "$target" in ''|convention|postcondition|hook|skill|none) ;; *)
    printf -- '--target は convention / postcondition / hook / skill / none: %s\n' "$target" >&2; exit 2 ;;
  esac
  # none は「どこにも昇格しない」なので accepted と矛盾する（Phase 6 の Issue 化に空の昇格先が混ざる）
  if [ "$verdict" = "accepted" ] && [ "$target" = "none" ]; then
    printf -- '--target none は --verdict rejected と組む\n' >&2
    exit 2
  fi
  # list が出すのは memory dir 直下のファイル名だけなので、/ を含む値は打ち間違い
  case "$file" in */*) printf -- '--file は memory dir 直下のファイル名: %s\n' "$file" >&2; exit 2 ;; esac
  case "$digest" in
    *[!0-9a-f]*) printf -- '--digest は 16 進の sha256: %s\n' "$digest" >&2; exit 2 ;;
  esac
  if [ "${#digest}" -ne 64 ]; then
    printf -- '--digest は 64 桁の sha256: %s\n' "$digest" >&2
    exit 2
  fi
  [ -n "$NOW" ] || NOW="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  [ -n "$REVIEWS" ] || REVIEWS="$(_default_reviews)"

  mkdir -p "$(dirname "$REVIEWS")"
  jq -nc --arg ts "$NOW" --arg file "$file" --arg digest "$digest" \
    --arg verdict "$verdict" --arg target "$target" \
    '{reviewed_at:$ts,file:$file,digest:$digest,verdict:$verdict}
     + (if $target == "" then {} else {target:$target} end)' >> "$REVIEWS"
}

if ! command -v jq >/dev/null 2>&1; then
  printf 'jq が見つかりません（判定不能）\n' >&2
  exit 2
fi

case "${1:-}" in
  list) shift; cmd_list "$@" ;;
  mark) shift; cmd_mark "$@" ;;
  -h|--help) usage ;;
  *) usage >&2; exit 2 ;;
esac

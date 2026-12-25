#!/usr/bin/env bash
# self-review が Claude Code 組み込みの `/code-review` に渡す args を git の状態から決める（GitHub issue #691）。
# 設計: .claude/designs/20261217-self-review-builtin-core.md
#
# 使い方:
#   builtin-target.sh --base <ref> [--staged] [--delta-file <path>] [--prior-files <path>]
#     --delta-file   前回から変わったファイルのパス（1 行 1 件）。渡した回は対象をパスに絞る
#     --prior-files  前回の対象のファイル（1 行 1 件）。delta に足す
# 出力（stdout、1 行 1 キー）:
#   builtin_args=high --include-nits --include-pre-existing --max-findings all[ <target>]（none の回は空）
#   builtin_target_mode=range|default|paths|none
#   builtin_target=<target か空>（paths の回は絶対パス。置き場所に空白がある repo の最上位で呼んだ回だけは相対パス）
#   pushed_skipped=N   upstream にある commit の数（組み込みが Opus 5 の medium / high で飛ばす数）
#   default_base_differs=0|1|unknown  組み込みの起点（origin の既定ブランチとの分岐点）が self-review の起点と違えば 1。
#                      origin/HEAD が無く起点を引けない回は unknown
#   上の 2 つは target を省く回（default）と、paths の回（組み込みが失敗して target を省いて起動し直したときの値）に出す。
#   range / none の回は 0
#   staged_wider=0|1   --staged の回は 1（組み込みは staged だけを見られず、広く見る）
# base が解決できない・git の外・引数の誤りは stderr に理由を出して exit 2
#
# 決め方:
#   delta あり          → paths（delta と前回の対象の和。0 件なら none = 組み込みを呼ばない。
#                         全部が削除したファイルなら default。削除が呼び出し側を壊したかを組み込みに見せる）
#                         組み込みの target は空白区切りの文字列なので、空白を含むパスが 1 つでもあれば default に落とす
#                         （repo の置き場所に空白があり、cwd がサブディレクトリの回も同じ）
#   未コミットの変更なし → range（`<base>...HEAD`）
#   未コミットの変更あり → default（target を省く。組み込みは origin の既定ブランチから先の commit と作業ツリーを見る。
#                         公開 docs（code-review-local）では、Opus 5 の medium / high だけは upstream と比べて
#                         push 済みの commit を飛ばす。その数を pushed_skipped に出し、効かせるかは呼び出し側が
#                         モデルで決める）
# 未コミットの変更は追跡ファイルの staged / unstaged だけを数える（untracked は数えない）。
# `<base>` は lib/diff-base.sh が選んだ ref（`<base>` か `origin/<base>` の HEAD に近い方）に置き換える。
# self-review の diff と同じ起点を組み込みにも見せるため
set -euo pipefail

BASE=""; STAGED=0; DELTA_FILE=""; PRIOR_FILES=""
while [ $# -gt 0 ]; do
  case "$1" in
    --base)        [ $# -ge 2 ] || { echo "FATAL: --base に値が要る" >&2; exit 2; }; BASE="$2"; shift 2 ;;
    --staged)      STAGED=1; shift ;;
    --delta-file)  [ $# -ge 2 ] || { echo "FATAL: --delta-file に値が要る" >&2; exit 2; }; DELTA_FILE="$2"; shift 2 ;;
    --prior-files) [ $# -ge 2 ] || { echo "FATAL: --prior-files に値が要る" >&2; exit 2; }; PRIOR_FILES="$2"; shift 2 ;;
    *) echo "FATAL: 未知の引数: $1" >&2; exit 2 ;;
  esac
done
if [ -z "$BASE" ]; then
  echo "FATAL: --base が要る" >&2; exit 2
fi
if [ -n "$DELTA_FILE" ] && [ ! -f "$DELTA_FILE" ]; then
  echo "FATAL: --delta-file が読めない: ${DELTA_FILE}" >&2; exit 2
fi
if [ -n "$PRIOR_FILES" ] && [ ! -f "$PRIOR_FILES" ]; then
  echo "FATAL: --prior-files が読めない: ${PRIOR_FILES}" >&2; exit 2
fi
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "FATAL: git の作業ツリーの中で呼ぶ" >&2; exit 2
fi

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/diff-base.sh
. "$HERE/lib/diff-base.sh"
review_diff_base "$BASE" || { echo "FATAL: base ref を解決できない: ${BASE}" >&2; exit 2; }

FIXED_ARGS="high --include-nits --include-pre-existing --max-findings all"
MODE=""; TARGET=""; PUSHED_SKIPPED=0; DEFAULT_BASE_DIFFERS=0

if [ -n "$DELTA_FILE" ]; then
  # CRLF の行末を落とし、空行・空白だけの行を除いて、初出の順で重複を除く
  PATHS=$(awk '{ sub(/\r$/, "") } NF && !seen[$0]++' "$DELTA_FILE" ${PRIOR_FILES:+"$PRIOR_FILES"})
  if [ -z "$PATHS" ]; then
    MODE="none"
  else
    # 組み込みがパスを cwd から読むか repo の最上位から読むかは公開 docs に無いので、どちらでも同じファイルを指す
    # 絶対パスで渡す（GitHub issue #699）
    ROOT="$(git rev-parse --show-toplevel)/"
    # 置き場所に空白がある repo では絶対パスを渡せない。cwd が最上位なら相対パスのままでも同じファイルを指す
    case "$ROOT" in
      *[[:blank:]]*) if [ -z "$(git rev-parse --show-prefix)" ]; then ROOT=""; fi ;;
    esac
    case "$ROOT$PATHS" in
      *[[:blank:]]*) MODE="default" ;;
      *)
        # 削除したファイルは target に渡せない（組み込みがパスを開けない）ので、作業ツリーにあるものだけ残す
        EXISTING=""
        while IFS= read -r p; do
          if [ -e "${ROOT}${p}" ]; then EXISTING="${EXISTING}${EXISTING:+ }${ROOT}${p}"; fi
        done <<EOF
$PATHS
EOF
        if [ -z "$EXISTING" ]; then MODE="default"; else MODE="paths"; TARGET="$EXISTING"; fi
        ;;
    esac
  fi
elif [ -z "$(git status --porcelain --untracked-files=no)" ]; then
  MODE="range"; TARGET="${REVIEW_BASE_REF}...HEAD"
else
  MODE="default"
fi

if [ "$MODE" = "default" ] || [ "$MODE" = "paths" ]; then
  UPSTREAM=$(git rev-parse -q --verify '@{upstream}^{commit}' 2>/dev/null || true)
  if [ -n "$UPSTREAM" ]; then
    # base から先の commit のうち upstream にも含まれるもの = HEAD と upstream の共通祖先から辿れ、base の分岐点から辿れない commit
    MBS=$(git merge-base --all HEAD "$UPSTREAM" 2>/dev/null || true)
    if [ -n "$MBS" ]; then
      # shellcheck disable=SC2086 # MBS は sha の空白区切り
      PUSHED_SKIPPED=$(git rev-list --count $MBS --not "$REVIEW_BASE_COMMIT")
    fi
  fi
  # origin/HEAD が無い回は組み込みが起点を推測するので、違うかを決められない
  ORIGIN_HEAD=$(git rev-parse -q --verify 'refs/remotes/origin/HEAD^{commit}' 2>/dev/null || true)
  if [ -z "$ORIGIN_HEAD" ]; then
    DEFAULT_BASE_DIFFERS="unknown"
  else
    DEFAULT_MB=$(git merge-base HEAD "$ORIGIN_HEAD" 2>/dev/null || true)
    if [ "$DEFAULT_MB" != "$REVIEW_BASE_COMMIT" ]; then
      DEFAULT_BASE_DIFFERS=1
    fi
  fi
fi

if [ "$MODE" = "none" ]; then
  echo "builtin_args="
else
  echo "builtin_args=${FIXED_ARGS}${TARGET:+ $TARGET}"
fi
echo "builtin_target_mode=${MODE}"
echo "builtin_target=${TARGET}"
echo "pushed_skipped=${PUSHED_SKIPPED}"
echo "default_base_differs=${DEFAULT_BASE_DIFFERS}"
echo "staged_wider=${STAGED}"

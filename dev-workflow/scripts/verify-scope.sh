#!/usr/bin/env bash
# verify-scope.sh — 今のブランチの変更に、どこまで起動した動作確認が要るかを判定する（GitHub issue #831）。
#
# 動作確認の帯（hooks/verify-band.tsx）が、確かめた範囲が変更に見合うかを決めるのに使う。ui-impact.sh と違い、
# コミット済みの変更も見る（コミットのたびに答えが変わると、確認した後の信号の色が動く）。
#
# 使い方:
#   verify-scope.sh [--since <tree>]
#     --since  確認したときの内容（--snapshot の出力）。その後に動作に関わるファイルが変わったかを CHANGED_AFTER に出す
#   verify-scope.sh --snapshot
#     今の内容（未追跡を含む）の tree を作って ID だけを出す。ref も実 index も動かさない。
#     10 MB を超える未追跡のファイル（ダンプなど）と、中に置いた別の repo・worktree は含めない
#
# 出力（KEY=VALUE を 1 行ずつ）:
#   NEED=ui|backend|none|unknown    ui = 画面に関わる変更がある / backend = 画面以外だけ / none = 文書・テスト・
#                                   開発の設定だけか、変更なし / unknown = 判定できない（git の外・比較先が無い・
#                                   画面とサーバーのどちらで動くコードか決められないなど）
#   APP=yes|no                      起動するものが repo に見つかったか。git の外・ファイルの一覧を取れないなど、
#                                   調べられない回は yes
#   REASON=<1 行>                   unknown の理由。ほかは空
#   CHANGED_AFTER=yes|no|unknown    --since のときだけ。unknown = tree がもう無い、など
#
# exit: 0（判定できないときも）/ 1 --snapshot で tree を作れない / 2 引数不正

set -uo pipefail

SINCE=""
MODE=need
while [ $# -gt 0 ]; do
  case "$1" in
    --since) SINCE="${2:-}"; [ -n "$SINCE" ] || { echo "FATAL: --since に値が無い" >&2; exit 2; }; shift 2 ;;
    --snapshot) MODE=snapshot; shift ;;
    *) echo "FATAL: 未知の引数: $1" >&2; exit 2 ;;
  esac
done

TOPLEVEL=$(git rev-parse --show-toplevel 2>/dev/null) || TOPLEVEL=""

# 時間切れで強制終了された回の分は trap で消えないので、ここで片づける
make_tmp() {
  local root="${TMPDIR:-/tmp}"
  find "${root%/}/" -maxdepth 1 -type d -name 'dev-workflow-verify-scope.*' -user "$(id -u)" -mmin +10 -exec rm -rf {} + 2>/dev/null
  mktemp -d "${root%/}/dev-workflow-verify-scope.XXXXXX"
}

# stdin の未追跡のファイル（NUL 区切り）のうち、tree に入れるもの。`/` で終わるのは中に置いた別の repo
storable() {
  (cd "$TOPLEVEL" && python3 -c '
import os, sys
for p in sys.stdin.buffer.read().split(b"\0"):
    try:
        if p and not p.endswith(b"/") and os.lstat(p).st_size <= 10_000_000:
            sys.stdout.buffer.write(p + b"\0")
    except OSError:
        pass
')
}

# 実 index を $1 の中へ写す（写しを使う側が GIT_INDEX_FILE に設定する）
copy_index() {
  local idx
  idx=$(git -C "$TOPLEVEL" rev-parse --path-format=absolute --git-path index) || return 1
  # -p で index の mtime を保つ（今の時刻にすると、同じ秒に同じサイズへ書き換えたファイルを見落とす）
  if [ -f "$idx" ]; then cp -p "$idx" "$1/index" || return 1; fi
}

# 今の内容の tree の ID を出す。利用者のステージの状態を変えないよう、実 index のコピー（$1 の中）の上で作る
snapshot() {
  local tmp="$1"
  copy_index "$tmp" || return 1
  export GIT_INDEX_FILE="$tmp/index"
  git -C "$TOPLEVEL" add -u -- . >/dev/null 2>&1 || return 1
  git -C "$TOPLEVEL" ls-files --others --exclude-standard -z | storable >"$tmp/untracked" || return 1
  git -C "$TOPLEVEL" update-index --add -z --stdin <"$tmp/untracked" >/dev/null 2>&1 || return 1
  git -C "$TOPLEVEL" write-tree 2>/dev/null
}

if [ "$MODE" = snapshot ]; then
  [ -n "$TOPLEVEL" ] || { echo "FATAL: git リポジトリ外" >&2; exit 1; }
  TMP=$(make_tmp) || { echo "FATAL: 一時ディレクトリを作れない" >&2; exit 1; }
  trap 'rm -rf "$TMP"' EXIT
  snapshot "$TMP" || { echo "FATAL: 今の内容の tree を作れない" >&2; exit 1; }
  exit 0
fi

APP=yes
AFTER=unknown
finish() {
  printf 'NEED=%s\nAPP=%s\nREASON=%s\n' "$1" "$APP" "$2"
  if [ -n "$SINCE" ]; then printf 'CHANGED_AFTER=%s\n' "$AFTER"; fi
  exit 0
}

[ -n "$TOPLEVEL" ] || finish unknown "git リポジトリ外"
UI_PATHS_LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/ui-paths.sh"
[ -r "$UI_PATHS_LIB" ] || finish unknown "判定式（lib/ui-paths.sh）を読めない"
# shellcheck source=lib/ui-paths.sh
. "$UI_PATHS_LIB"

# 起動して確かめる動作を変えないもの: 文書・テスト・開発の設定。`.claude/` にはプラグインが状態のファイルを書く。
# .txt は名前で選ぶ（requirements.txt や CMakeLists.txt は動作を変える）
QUIET_ERE='(^|/)(__tests__|__mocks__|__snapshots__|testdata|e2e|cypress|\.storybook|\.circleci|\.github|\.claude|\.vscode|\.idea|\.githooks|\.husky)/|\.(md|markdown|rst|adoc|snap)$|\.(test|spec|stories)\.[a-z]+$|_(test|spec)\.[a-z]+$|(^|/)((readme|changelog|changes|license|licence|notice|copying|authors|contributing|todo|notes)[^/]*\.txt|test_[^/]*\.py|conftest\.py|LICENSE|NOTICE|CODEOWNERS|\.gitignore|\.gitattributes|\.editorconfig|\.prettierrc[^/]*|\.eslintrc[^/]*|eslint\.config\.[a-z]+|(jest|vitest|playwright|cypress)[^/]*\.(config|setup|workspace)\.[a-z]+|\.gitlab-ci\.yml|\.pre-commit-config\.yaml)$'

# stdin のパスから、動作を変えないものを除く。文書・テストと同じ名前のディレクトリでも、製品の一部なら除かない:
# monorepo の 1 つのアプリ（`apps/docs/`）、docs と specs は製品のコードの置き場の下（`/docs` の画面など）、
# test と spec は画面の置き場の下だけ（`server/test/`・`src/test/` などはテストの置き場）
loud_paths() {
  grep -viE "$QUIET_ERE" | LC_ALL=C awk '
    function aside(path, dir, product) {
      if (!match(path, dir)) return 0
      return substr(path, 1, RSTART) !~ product
    }
    { p = tolower($0) }
    aside(p, "(^|/)(docs?|specs)/", "(^|/)(app|pages|routes|components|views|src|api|server|backend|internal|lib)/|(^|/)(apps|packages)/$") { next }
    aside(p, "(^|/)(tests?|spec)/", "(^|/)(app|pages|routes|components|views)/|(^|/)(apps|packages)/$") || p ~ "(^|/)src/tests?/" { next }
    { print }'
}

# 画面の層のディレクトリの名前を含んでいても、画面を持たないサーバーのコード
API_ERE='(^|/)(app|pages)/(.*/)?api/|(^|/)(server|backend)/|^api/|(^|/)(apps|packages|services)/([^/]+-)?(api|server|backend)/|(^|/)\+server\.[a-z]+$'
# サーバーが組み立てる画面のテンプレートと、見た目の設定。erb は設定ファイルにも使うので、画面と分かる形だけ
TEMPLATE_ERE='\.(ejs|hbs|handlebars|haml|slim|pug|njk|liquid|mustache|twig|jinja2?|cshtml|razor|jsp|ftl|gohtml|heex)$|\.blade\.php$|\.(html|js|css|turbo_stream)\.erb$|(^|/)views/.*\.erb$|(^|/)(tailwind|postcss)\.config\.[a-z]+$'
SCRIPT_ERE='\.(ts|js|mts|mjs|cts|cjs)$'
FULLSTACK_ERE='"(next|nuxt|astro|@remix-run/[a-z-]+|remix|@sveltejs/kit)"[[:space:]]*:'
WEB_ERE='"(react|vue|svelte|@angular/core|solid-js|preact|qwik|gatsby)"[[:space:]]*:'
SERVER_ERE='"(express|fastify|koa|hono|@nestjs/core|@hapi/hapi|@apollo/server)"[[:space:]]*:'

# ディレクトリ $1 にいちばん近い package.json の種類を PACKAGE_KIND に入れる: web = 画面だけ / fullstack = 画面とサーバーを
# 1 つで持つ枠組み / shared = 画面とサーバーのライブラリが同居（1 つの package.json を分け合う monorepo など）/ other
PACKAGE_FILE=""
PACKAGE_KIND=other
find_package() {
  local dir="$1" file
  while :; do
    file="$TOPLEVEL/${dir:+$dir/}package.json"
    if [ -f "$file" ]; then break; fi  # mutation-ok: continue にすると同じ所を回り続け、時間切れでしか検出できない
    if [ -z "$dir" ]; then PACKAGE_FILE=""; PACKAGE_KIND=other; return; fi
    case "$dir" in */*) dir="${dir%/*}" ;; *) dir="" ;; esac
  done
  [ "$file" != "$PACKAGE_FILE" ] || return 0
  PACKAGE_FILE="$file"
  if grep -qE "$FULLSTACK_ERE" "$file"; then PACKAGE_KIND=fullstack
  elif ! grep -qE "$WEB_ERE" "$file"; then PACKAGE_KIND=other
  elif grep -qE "$SERVER_ERE" "$file"; then PACKAGE_KIND=shared
  else PACKAGE_KIND=web; fi
}

# stdin の .ts / .js のパスの種類を出す。$1 = 画面の層のディレクトリの下なら screen、それ以外は other
script_kind() {
  local dir found=""
  while IFS= read -r dir; do
    find_package "$dir"
    case "$PACKAGE_KIND:$1" in
      web:*|fullstack:screen) echo ui; return ;;
      fullstack:*|shared:*) found=unknown ;;
    esac
  # LC_ALL=C を外さない: en_US.UTF-8 などの照合では、別々の日本語名が 1 つにまとめられる
  done < <(sed -e '/\//!s/.*//' -e 's|/[^/]*$||' | LC_ALL=C sort -u)
  if [ -n "$found" ]; then echo "$found"; fi
}

# stdin のパス（1 行 1 つ）のうち、動作に関わるものの種類を ui / unknown / backend で出す
kinds() {
  local loud scripts screen other
  loud=$(loud_paths) || true
  [ -n "$loud" ] || return 0
  # `printf | grep -q` にしない。長い一覧では grep が先に終わって printf が SIGPIPE で落ち、pipefail で「合わない」になる
  if grep -qiE "$UI_PATH_ERE|$TEMPLATE_ERE" <<<"$loud"; then echo ui; return; fi
  scripts=$(grep -iE "$SCRIPT_ERE" <<<"$loud" | grep -viE "$API_ERE") || true
  if [ -z "$scripts" ]; then echo backend; return; fi
  screen=$(grep -iE "$UI_SCRIPT_ERE" <<<"$scripts" | script_kind screen) || true
  other=$(grep -viE "$UI_SCRIPT_ERE" <<<"$scripts" | script_kind other) || true
  case "$screen:$other" in
    *ui*) echo ui ;;
    *unknown*) echo unknown ;;
    *) echo backend ;;
  esac
}

# 比較先が今のブランチ自身になる回（remote の無い repo の既定ブランチ）は引けないものとする。コミットした時点で差が消え、
# 確かめていない変更まで「変更なし」になる
base_commit() {
  local ref current
  current=$(git -C "$TOPLEVEL" symbolic-ref -q --short HEAD) || current=""
  for ref in origin/HEAD origin/main origin/master main master; do
    [ "$ref" != "$current" ] || continue
    git -C "$TOPLEVEL" merge-base "$ref" HEAD 2>/dev/null && return
  done
  return 1
}

# -z で受ける: 非 ASCII のファイル名を引用付きで出されると、拡張子の照合が外れる。
# index は写しを使う: git diff は index の時刻の記録を書き直すので、実 index では、同時に動く git add などとぶつかる
changed_since_base() (
  tmp=$(make_tmp) || exit 1
  trap 'rm -rf "$tmp"' EXIT
  copy_index "$tmp" || exit 1
  export GIT_INDEX_FILE="$tmp/index"
  git -C "$TOPLEVEL" diff --name-only -z --no-renames "$1" || exit 1
  git -C "$TOPLEVEL" diff --cached --name-only -z --no-renames "$1" || exit 1
  git -C "$TOPLEVEL" ls-files --others --exclude-standard -z || exit 1
)

# `/` で終わるのは中に置いた別の repo・worktree で、今のブランチの変更ではない
as_lines() { tr '\0' '\n' | grep -v '/$' || true; }

# package.json と Nx の project.json は、起動の script を持つものだけを数える
has_app() {
  local all files f
  all=$(git -C "$TOPLEVEL" ls-files --cached --others --exclude-standard -z | as_lines) || return 0
  files=$(loud_paths <<<"$all") || return 1
  grep -qE '(^|/)((docker-)?compose[^/]*\.ya?ml|Dockerfile[^/]*|Procfile[^/]*|manage\.py|artisan|config\.ru|main\.go|application\.(ya?ml|properties))$' <<<"$files" && return 0
  while IFS= read -r f; do
    grep -qsE '"(dev|start|serve|preview)(:[^"]*)?"[[:space:]]*:' "$TOPLEVEL/$f" && return 0
  done < <(grep -E '(^|/)(package|project)\.json$' <<<"$files")
  return 1
}

# 比べるための tree は使い捨ての置き場に書く。ターンのたびに呼ばれるので、repo に書くと未追跡のファイルの写しが溜まり続ける
changed_since_record() (
  objects=$(git -C "$TOPLEVEL" rev-parse --path-format=absolute --git-path objects) || exit 1
  tmp=$(make_tmp) || exit 1
  trap 'rm -rf "$tmp"' EXIT
  mkdir "$tmp/objects" || exit 1
  export GIT_OBJECT_DIRECTORY="$tmp/objects" GIT_ALTERNATE_OBJECT_DIRECTORIES="$objects"
  now=$(snapshot "$tmp") || exit 1
  # 増えたファイルには大きさの上限をもう一度掛ける。控えたときに除いたものは、コミットすると今の内容の側にだけ入る
  diff_tree=(git -C "$TOPLEVEL" diff-tree -r --name-only -z --no-renames)
  { "${diff_tree[@]}" --diff-filter=a "$SINCE" "$now" && "${diff_tree[@]}" --diff-filter=A "$SINCE" "$now" | storable; } 2>/dev/null | tr '\0' '\n'
)
if [ -n "$SINCE" ] && AFTER_RAW=$(changed_since_record); then
  if [ -n "$(kinds <<<"$AFTER_RAW")" ]; then AFTER=yes; else AFTER=no; fi
fi

has_app || APP=no
BASE=$(base_commit) || finish unknown "比較先のブランチを引けない"
RAW=$(changed_since_base "$BASE" | as_lines) || finish unknown "git の差分を取れない"
KIND=$(kinds <<<"$RAW")
if [ "$KIND" = unknown ]; then finish unknown "画面とサーバーのどちらで動くコードか決められない変更がある"; fi
finish "${KIND:-none}" ""

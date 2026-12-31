#!/usr/bin/env bash
# plugin-eval.sh — `claude plugin eval` の起動口 + 「どの内容に対して走らせたか」の記録
#
# 使い方:
#   bash .claude-plugin/scripts/plugin-eval.sh <plugin> [claude plugin eval の追加引数...]
#   bash .claude-plugin/scripts/plugin-eval.sh --fingerprint <plugin>          # 作業ツリーの指紋だけ出す
#   bash .claude-plugin/scripts/plugin-eval.sh --fingerprint-staged <plugin>   # ステージした内容の指紋だけ出す
#
# なぜ素の `claude plugin eval` を直接叩かないか:
#   pre-commit は「スキル本文を変えたのに eval を回していない」を止めたいが、eval の
#   実行ログ（`<plugin>/evals/results/`）は gitignore なので、mtime や存在では判定できない。
#   ここで eval を回した時点の**入力の指紋**を `<plugin>/evals/results/.last-eval` に残し、
#   pre-commit がステージした内容の指紋と突合する（指紋の算法はこのファイルだけが持つ）。
#
# 指紋の入力: `<plugin>/{skills,commands,agents,references,evals}` 配下の全ファイル内容
#   （`evals/results/` は除く）。eval の結果に効く入力だけを見る — hooks / scripts /
#   CHANGELOG を変えても eval は要求しない。gitignore されたファイル（`.DS_Store` など）は
#   コミットに入らず、ステージした内容と合わなくなるので数えない。
#   記録するのは eval が読んだ作業ツリーの指紋、pre-commit が比べるのはコミットに入るステージした内容の指紋。
#   測った後に直してステージすれば、ずれて止まる。1 回の eval を分けてコミットする途中だけは、pre-commit は
#   作業ツリーの指紋（--fingerprint）とも比べる（条件は .githooks/pre-commit）
#
# 既定フラグ:
#   --no-publish   … レポートを claude.ai に上げない（結果は手元の HTML で読む）
#   --trust-plugin … 自作プラグインなので初回の信頼確認を出さない
#   --threshold 0.8 … tool 既定の 1.0 は「全 run で全 grader が通る」を要求するが、LLM judge は
#     同じ回答に票が割れる（実測: 同一基準で PASS PASS PASS の次の run が FAIL PASS FAIL）。
#     1.0 のままだと pre-commit の鮮度ゲートが judge の揺れで commit を止める。0.8 は
#     「weight 1 の grader が 3 run 中 1 回落ちる（0.94 前後）」を通し、「weight 2 の grader が
#     全 run で落ちる（0.67 前後）＝本物の退行」を止める水準。引数に --threshold があればそちらを使う
#   追加引数はそのまま `claude plugin eval` に渡す（`--runs 1` / `--case` / `--threshold` 等）
#
# 終了コード: `claude plugin eval` のものをそのまま返す（0 全 case 閾値以上 / 1 閾値未満あり /
#   2 コスト上限で中断）。`.last-eval` にも同じ値を書くので、閾値未満のまま commit しようと
#   すれば pre-commit が止める

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

usage() {
  echo "usage: $0 PLUGIN [claude plugin eval args...]" >&2
  echo "       $0 --fingerprint|--fingerprint-staged PLUGIN" >&2
  exit 2
}

# 指紋: 対象パス配下の（results/ を除く）全ファイルを**パス順**に cksum し、その一覧を
# さらに cksum する。第 2 引数が `staged` なら index、それ以外なら作業ツリーの内容を読む。
# `git ls-files` の出力順は追跡中と未追跡で分かれるので sort を挟む（`-u` は衝突中の重複を除く）
fingerprint() {
  local plugin="$1" source="$2" list=(--cached) out tree=""
  if [ "$source" != staged ]; then list+=(--others --exclude-standard); fi
  out="$(
    set -o pipefail
    cd "$REPO_ROOT" || exit 1
    if [ "$source" = staged ]; then tree=$(git write-tree) || exit 1; fi
    git ls-files -z "${list[@]}" -- "$plugin"/{skills,commands,agents,references,evals} \
        ":(exclude)$plugin/evals/results" \
      | tr '\0' '\n' \
      | LC_ALL=C sort -u \
      | while IFS= read -r f; do
          if [ "$source" = staged ]; then
            # `git add -N` しただけのファイルは一覧に出るが、コミットには入らない
            git cat-file -e "$tree:$f" 2>/dev/null || continue
            printf '%s ' "$f"
            git cat-file blob "$tree:$f" | cksum
          elif [ -L "$f" ]; then   # git と同じく、リンク先の中身でなくパスを数える
            printf '%s ' "$f"
            printf '%s' "$(readlink "$f")" | cksum
          elif [ -f "$f" ]; then   # 作業ツリーで消しただけのファイルも --cached に出る
            printf '%s ' "$f"
            cksum < "$f"
          fi
        done
  )" || return 1
  if [ -z "$out" ]; then
    echo "none"
  else
    printf '%s\n' "$out" | cksum | cut -d' ' -f1
  fi
}

if [ $# -lt 1 ]; then usage; fi

case "$1" in
  --fingerprint)        [ $# -eq 2 ] || usage; fingerprint "$2" worktree; exit ;;
  --fingerprint-staged) [ $# -eq 2 ] || usage; fingerprint "$2" staged; exit ;;
esac

PLUGIN="$1"; shift
if [ ! -f "$REPO_ROOT/$PLUGIN/.claude-plugin/plugin.json" ]; then
  echo "plugin-eval: $PLUGIN はプラグインではありません（.claude-plugin/plugin.json が無い）" >&2
  exit 2
fi
if [ ! -d "$REPO_ROOT/$PLUGIN/evals" ]; then
  echo "plugin-eval: $PLUGIN/evals/ が無い。まず 'cd $PLUGIN && claude plugin eval init --bare <case>' でケースを作る" >&2
  exit 2
fi
if ! command -v claude >/dev/null 2>&1; then
  echo "plugin-eval: claude CLI が PATH に無い" >&2
  exit 2
fi

# eval が読むのは実行時点の作業ツリーなので、指紋は実行前に取る
FP="$(fingerprint "$PLUGIN" worktree)" || { echo "plugin-eval: 指紋を取れない（git の作業ツリーの中で実行する）" >&2; exit 2; }

THRESHOLD_ARGS=(--threshold 0.8)
RUNS=3
ARMS=2
PREV=""
for arg in "$@"; do
  case "$arg" in
    --threshold|--threshold=*) THRESHOLD_ARGS=() ;;
    --runs=*) RUNS="${arg#--runs=}" ;;
    --ablation=none) ARMS=1 ;;
  esac
  case "$PREV" in
    --runs) RUNS="$arg" ;;
    --ablation) if [ "$arg" = "none" ]; then ARMS=1; fi ;;
  esac
  PREV="$arg"
done

# 実行前に概算コストを出す（paid。黙って走らせない）。1 run あたりの単価は実測の幅
# （0.25〜0.5 USD。references を読むスキルほど高い）で、judge の分も含む。`--case` で
# 絞った場合は実際より多く出る（ケース数は絞り込み前で数える）ので「最大」と書く
CASES="$(find "$REPO_ROOT/$PLUGIN/evals" -type f \( -name prompt.md -o -name case.yaml \) \
           -not -path "*/evals/results/*" 2>/dev/null \
         | while IFS= read -r f; do dirname "$f"; done | LC_ALL=C sort -u | grep -c . || true)"
case "$RUNS" in ''|*[!0-9]*) RUNS=3 ;; esac
TOTAL_RUNS=$((CASES * ARMS * RUNS))
echo "plugin-eval: ${PLUGIN} — 最大 ${CASES} ケース × ${ARMS} アーム × ${RUNS} runs = ${TOTAL_RUNS} run。" \
     "目安 $(awk -v n="$TOTAL_RUNS" 'BEGIN { printf "%.1f〜%.1f USD / 約 %d 分", n*0.25, n*0.5, (n+1)/2 }')" \
     "（Ctrl-C で中止できる）" >&2
echo "  claude.ai のログインならプラン枠の消費、API キーなら実際の請求になる（claude auth status の authMethod・apiKeySource と、環境変数 ANTHROPIC_AUTH_TOKEN の有無で確かめる）" >&2

# `${arr[@]+"${arr[@]}"}`: bash 3.2（macOS 既定）は `set -u` 下で空配列の展開を unbound 扱いする
(cd "$REPO_ROOT/$PLUGIN" && claude plugin eval . --no-publish --trust-plugin \
   ${THRESHOLD_ARGS[@]+"${THRESHOLD_ARGS[@]}"} "$@") && RC=0 || RC=$?

# どの内容を測ったか決められないので、どの指紋とも合わない値を残して pre-commit に止めさせる
if [ "$(fingerprint "$PLUGIN" worktree)" != "$FP" ]; then
  echo "plugin-eval: 実行中に入力が編集された。どの内容の測定にも数えないので、回し直しが要る" >&2
  FP="edited-during-run"
fi

mkdir -p "$REPO_ROOT/$PLUGIN/evals/results"
{
  echo "fingerprint=$FP"
  echo "exit=$RC"
  echo "at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$REPO_ROOT/$PLUGIN/evals/results/.last-eval"

exit "$RC"

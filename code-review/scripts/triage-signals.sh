#!/usr/bin/env bash
# レビューの前段（各 skill の Step 1）が読む決定的シグナルダイジェストを出力する。
#
# 目的: オーケストレーター（メインコンテキスト）に diff 全文を載せずに、起動する係を決められるようにする。
# diff はファイルへ保存し、本スクリプトは「事実」だけを compact に出力する。
# モードと、起動する係は各 skill の Step ファイルが決める（シグナルの読み方は triage-guide.md）。**ただし `size_tier` の帯境界だけは
# 本スクリプトに複製されている**（正本は triage-guide.md `### 6.2`。変更時は両方直すこと）。
# red-flag のパターンは本スクリプトが正本。観点の語彙は triage-guide.md `## 3` の観点判定表と
# references/scoring-guide.md の「high-risk surface の判定」に一致させること。
# 一時ファイルのパス導出は lib/review-paths.sh が正本（式をここに複製しない）。
#
# 使い方:
#   triage-signals.sh --pr <N> [--out <diff path>]      # review: gh pr diff で取得
#   triage-signals.sh --base <ref> [--out <diff path>]  # self-review: 分岐点..HEAD + staged + unstaged
#   triage-signals.sh --base <ref> --staged             # self-review --staged: staged のみ
#   triage-signals.sh --base <ref> --since-tree <tree> [--prior-findings <path>]
#                                                       # self-review --since: diff 全体に加えて `## delta`
#
# 出力は stdout（セクション区切りの plain text）。diff 本体は stdout に出さない。
# `## delta`（GitHub issue #313）は diff 全体の節を出し終えてから最後に出す（内容シグナルの入力を
# delta に入れ替えて同じ関数で数えるので、後ろに diff 全体の節を置かない）。
set -uo pipefail
# macOS の awk は、UTF-8 のロケールで UTF-8 でないバイトに当たるとそこで読むのをやめ、終了コードに出ないまま後ろの変更が落ちる。
# diff はどの文字コードも含みうるので、バイト列のまま読む。正規表現の `[^…]` と `.` は 1 バイトに当たり、`[[:space:]]` は全角スペースと NBSP に当たらない（GitHub issue #792）
export LC_ALL=C

PR=""; BASE=""; OUT=""; STAGED=0; SINCE_GIVEN=0; SINCE_TREE=""; PRIOR_FINDINGS=""
while [ $# -gt 0 ]; do
  case "$1" in
    --pr)     [ $# -ge 2 ] || { echo "FATAL: --pr に値が必要" >&2; exit 2; }; PR="$2"; shift 2 ;;
    --base)   [ $# -ge 2 ] || { echo "FATAL: --base に値が必要" >&2; exit 2; }; BASE="$2"; shift 2 ;;
    --out)    [ $# -ge 2 ] || { echo "FATAL: --out に値が必要" >&2; exit 2; }; OUT="$2"; shift 2 ;;
    --staged) STAGED=1; shift ;;
    --since-tree) [ $# -ge 2 ] || { echo "FATAL: --since-tree に値が必要" >&2; exit 2; }; SINCE_GIVEN=1; SINCE_TREE="$2"; shift 2 ;;
    --prior-findings) [ $# -ge 2 ] || { echo "FATAL: --prior-findings に値が必要" >&2; exit 2; }; PRIOR_FINDINGS="$2"; shift 2 ;;
    *) echo "FATAL: 未知の引数: $1" >&2; exit 2 ;;
  esac
done

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib/review-paths.sh
. "$HERE/lib/review-paths.sh"
# shellcheck source=lib/diff-base.sh
. "$HERE/lib/diff-base.sh"
# shellcheck source=lib/merged-main.sh
. "$HERE/lib/merged-main.sh"
review_paths_init "$PR" || exit 2
WT="$REVIEW_WT"

# **非 ASCII パスを C クォートさせない**（`core.quotePath` の既定は true）。
# クォートされると `"a/\346\227\245.txt"` になり、`## files` の一覧も diff-slice.sh の
# 切り出しキーも**呼び出し側が渡すパスと一致しない**文字列になる（実測）。
# awk 側での復元は `%c` がロケールと awk のバージョンでバイト／文字に揺れるため移植できない。
# **生成側で生の UTF-8 に正規化する**のが唯一 1 箇所で済む対策。
# `gh pr diff` は GitHub 側の生成なのでこの制御は効かない（そちらは既に生の UTF-8）
# 見出しの `a/` `b/` と色も利用者の設定（`diff.noprefix` / `diff.mnemonicPrefix` / `diff.srcPrefix` /
# `diff.dstPrefix` / `color.diff`）で変わるので固定する（古い git は知らないキーを無視する）。
# finding_ledger.py の旧側の行の読み取りが `--- a/<path>` を前提にしている（GitHub issue #677）
QP="-c core.quotePath=false -c diff.noprefix=false -c diff.mnemonicPrefix=false -c diff.srcPrefix=a/ -c diff.dstPrefix=b/ -c color.diff=false"
[ -n "$OUT" ] || OUT=$(review_path diff)

# ---- diff の取得 -----------------------------------------------------------
# **取得前に $OUT を必ず消す**。残したまま取得に失敗すると、`mv` されないだけで
# 前回実行の diff が残り、下の `-s` チェックを通過して「古い diff で完走」する
# （成功時のみ mv するガードは空ファイル対策であって stale 対策ではない）。
# publish に渡す size ファイルと delta の patch も、どの経路で終わるかに関わらずここで消す。途中で exit した
# 回に前の回の `scope_mode=delta` が残ると、diff 全体を見た回が delta として記録される（GitHub issue #313）。
# plan も消す。前の回の plan が残ると、plan を呼ばなかった回に publish が `plan` の欠測を立てられない（#387）。
# ファイルごとの種類の表と指摘ごとの申告も消す。前の回の表や申告が残ると、別の diff の指摘に掛かる（#677）
SIZE_FILE=$(review_path size)
KINDS_FILE=$(review_path kinds)
DELTA_OUT=$(review_path delta)
trap 'rm -f "$OUT.tmp" "$DELTA_OUT.tmp" "$DELTA_OUT.paths" "$DELTA_OUT.paths.deleted"' EXIT
rm -f "$OUT" "$SIZE_FILE" "$DELTA_OUT" "$(review_path plan)" "$KINDS_FILE" "$(review_path ledger)"
if [ -n "$PR" ]; then
  BASE=$(gh pr view "$PR" --json baseRefName -q .baseRefName 2>/dev/null)
  gh pr diff "$PR" > "$OUT.tmp" || { echo "FATAL: gh pr diff に失敗した (PR=${PR})" >&2; exit 1; }
  mv "$OUT.tmp" "$OUT"
elif [ "$STAGED" = "1" ]; then
  # ステージ済みのみ（未ステージ・コミット済みは対象外）
  git $QP diff --cached > "$OUT.tmp" || { echo "FATAL: git diff --cached に失敗した" >&2; exit 1; }
  mv "$OUT.tmp" "$OUT"
else
  [ -n "$BASE" ] || { echo "FATAL: --pr か --base のどちらかが必須" >&2; exit 2; }
  # base ref を先に解決する。ブレースグループの終了ステータスは**最後のコマンド**の
  # ものになるため、1 本目が fatal でも 3 本目が成功すれば `&&` が通ってしまい、
  # コミット済み分が欠落した部分 diff が「正常な diff」として確定していた
  review_diff_base "$BASE" || { echo "FATAL: base ref を解決できない: ${BASE}" >&2; exit 2; }
  if [ -n "$REVIEW_BASE_BEHIND" ]; then
    echo "WARN: ⚠️ base: ローカルの ${BASE} が origin/${BASE} より ${REVIEW_BASE_BEHIND} commits 遅れているので、diff は origin/${BASE} との分岐点から取った（ローカルの ${BASE} から取ると、他で取り込まれた変更がレビュー対象に混ざる / GitHub issue #253）。止めずに続け、Phase 0 の出力にこの 1 行を載せる" >&2
  fi
  # `## meta` の `base=` には実際に使った ref の名前を出す（diff の起点のコミットは `diff_base=`）
  BASE="$REVIEW_BASE_REF"
  # 分岐点..HEAD + staged + unstaged の 3 系統（起点の決め方は lib/diff-base.sh）。
  # 3 系統が重なるファイルは行数が重複計上されうるが、帯を分けるには十分な粗さ
  : > "$OUT.tmp"
  git $QP diff "${REVIEW_BASE_COMMIT}..HEAD" >> "$OUT.tmp" || { echo "FATAL: git diff ${BASE} の分岐点..HEAD に失敗した" >&2; exit 1; }
  git $QP diff --cached      >> "$OUT.tmp" || { echo "FATAL: git diff --cached に失敗した" >&2; exit 1; }
  git $QP diff               >> "$OUT.tmp" || { echo "FATAL: git diff に失敗した" >&2; exit 1; }
  mv "$OUT.tmp" "$OUT"
fi
if [ ! -s "$OUT" ]; then
  echo "FATAL: diff が空 (PR=${PR} BASE=${BASE} STAGED=${STAGED})" >&2
  exit 1
fi

# ---- レビューした内容の tree（PR を持たない回だけ / GitHub issue #429）---------------------
# publish が payload に載せるのは self-review の回だけ（review-guide の `--base` の回にも作るが載らない）。
# 作業中の帯（hooks/review-state.tsx）が、レビューの後に作業ツリーが変わったかをこの tree で見る。
# diff と同じ範囲で作る: `--staged` は index、それ以外は追跡しているファイルの作業ツリー（diff の 3 本に未追跡は入らない）。
# 作れなかった回は size ファイルに書かない（欠測）。PR のレビューは commit の前のレビューではないので作らない
REVIEWED_TREE=""
if [ -z "$PR" ]; then
  if [ "$STAGED" = "1" ]; then
    REVIEWED_TREE=$(review_snapshot_tree index) || REVIEWED_TREE=""
  else
    REVIEWED_TREE=$(review_snapshot_tree tracked) || REVIEWED_TREE=""
  fi
fi

# ---- 範囲（self-review の `--since` / GitHub issue #313）------------------------
# delta = 起点の tree と作業ツリーの差分（対象のパスは build_delta の上のコメント）。使えない回は理由
# （`fallback=`）を残して diff 全体で続ける — 範囲を絞れないことで指摘を落とさない
SCOPE_MODE=full; SCOPE_FALLBACK=""; DELTA_NUMSTAT=""
# 40〜64 桁の 16 進だけを tree の ID として受ける（ref や `-` 始まりの値を git に渡さない）
is_tree_id() {
  case "$1" in ''|*[!0-9a-f]*) return 1 ;; esac
  if [ "${#1}" -ge 40 ] && [ "${#1}" -le 64 ]; then
    return 0
  fi
  return 1
}
# delta のパスは 2 つの和。① diff 全体に入るファイル ② 起点の tree から変わったファイル（base の状態へ戻して
# diff 全体から外れたファイルの変更を落とさない）。rename は両側に分けて取る（numstat の `{a => b}` の表記は
# `git diff <tree>` のパスと揃わない）。② の削除は、ファイルが消えたものだけを採る — 起点の tree は未追跡を
# 含むので、いま未追跡のファイルも `git diff <tree>` には削除として出る。起点の時点で未追跡だったファイルを
# 後で消した回も削除として入る（tree には追跡の有無が残らない。削除だけの patch で、規模を少し増やすだけ）。
# `--name-only` はルート相対で出るのに pathspec は cwd 相対で読まれるので、差分を取る git は `-C "$WT"` で回す
# （self-review は cwd がセッション起動 dir のまま。サブディレクトリからだと何にも一致せず、空の delta が成功に見える）
#
# 起点の tree の後に main を取り込んでいれば、その main を起点に合わせ、main だけの変更を入れない（GitHub issue #868）。
# 合わせるには tree を作った時の HEAD が要る。分かるのは self-review の Step 7 が記録した tree だけなので、ほかの tree
# （feature-dev の `--embed` の回など）と、main の分を決められない回は、起点の tree のまま比べる。衝突したファイルも
# 同じ（衝突を直した行を落とさないため）
build_delta() {
  local paths=() p list="$DELTA_OUT.paths" record
  DELTA_FROM=$SINCE_TREE
  record=$(review_path fixbase)
  if [ "$(sed -n 's/^tree=//p' "$record" 2>/dev/null | head -1)" = "$SINCE_TREE" ]; then
    DELTA_FROM=$(with_merged_main "$SINCE_TREE" "$(sed -n 's/^head=//p' "$record" | head -1)" own) || DELTA_FROM=$SINCE_TREE
  fi
  # 前の回の中間ファイルを消してから書く（置かれた symlink を `>` で辿らない）
  rm -f "$list" "$list.deleted" "$DELTA_OUT.tmp"
  # 1 本ずつ失敗を見る（まとめて読むと、終了ステータスは最後のコマンドのものになる）
  git $QP -C "$WT" diff --no-renames --name-only -z "${REVIEW_BASE_COMMIT}..HEAD" > "$list" 2>/dev/null || return 1
  git $QP -C "$WT" diff --no-renames --name-only -z --cached >> "$list" 2>/dev/null || return 1
  git $QP -C "$WT" diff --no-renames --name-only -z >> "$list" 2>/dev/null || return 1
  git $QP -C "$WT" diff --no-renames --name-only -z --diff-filter=d --end-of-options "$DELTA_FROM" \
    >> "$list" 2>/dev/null || return 1
  git $QP -C "$WT" diff --no-renames --name-only -z --diff-filter=D --end-of-options "$DELTA_FROM" \
    > "$list.deleted" 2>/dev/null || return 1
  while IFS= read -r -d '' p; do
    # 同じ名前のディレクトリに置き換わったファイルも消えている（`.git` を持つものは、未追跡の別のリポジトリ）
    if [ ! -e "$WT/$p" ] && [ ! -L "$WT/$p" ] || [ -d "$WT/$p" ] && [ ! -L "$WT/$p" ] && [ ! -e "$WT/$p/.git" ]; then
      printf '%s\0' "$p" >> "$list"
    fi
  done < "$list.deleted"
  while IFS= read -r -d '' p; do
    paths+=("$p")
  # バイト順（冒頭の LC_ALL=C）で重複を除く。ロケールの照合順では、別のパスが等しいとみなされて 1 つ落ちることがある
  done < <(sort -zu "$list")
  if [ "${#paths[@]}" -eq 0 ]; then
    return 1
  fi
  git $QP -C "$WT" --literal-pathspecs diff --no-renames --end-of-options "$DELTA_FROM" -- "${paths[@]}" \
    > "$DELTA_OUT.tmp" 2>/dev/null || return 1
  DELTA_NUMSTAT=$(git $QP -C "$WT" --literal-pathspecs diff --no-renames --numstat --end-of-options "$DELTA_FROM" \
    -- "${paths[@]}" 2>/dev/null) || return 1
  mv "$DELTA_OUT.tmp" "$DELTA_OUT"
}
if [ "$SINCE_GIVEN" = "1" ]; then
  if [ -n "$PR" ]; then
    SCOPE_FALLBACK=pr
  elif [ "$STAGED" = "1" ]; then
    SCOPE_FALLBACK=staged
  elif ! is_tree_id "$SINCE_TREE"; then
    SCOPE_FALLBACK=bad-tree-id
  elif ! git cat-file -e "${SINCE_TREE}^{tree}" 2>/dev/null; then
    SCOPE_FALLBACK=tree-not-found
  # 渡された前回の対象を読めないまま delta だけを見ると、修正が対象の行に触れなかった回に直っていない指摘を誰も見ない（渡さない回は delta のまま）
  elif [ -n "$PRIOR_FINDINGS" ] && ! python3 "$HERE/lib/prior_fixes.py" check "$PRIOR_FINDINGS" "$WT" 2>/dev/null; then
    SCOPE_FALLBACK=prior-findings-unreadable
  elif ! build_delta; then
    SCOPE_FALLBACK=delta-diff-failed
  else
    SCOPE_MODE=delta
  fi
  if [ -n "$SCOPE_FALLBACK" ]; then
    echo "WARN: --since-tree を使わず diff 全体で続ける（${SCOPE_FALLBACK}）" >&2
  fi
fi

# 変更行を「所属ファイルのクラス付き」で取り出す。
# クラスを付けないと md 見出し `## x` を code コメントと誤検出する等の偽陽性が出るため、
# 内容シグナルは必ずクラスで絞ってから grep する。形式は `<class>\t<path>\t<内容>`。
extract() { # extract <+|-> <diff> : 追加行 or 削除行
  awk -v sign="$1" '
    function class(f) {
      if (f ~ /(^|\/)(dist|build|vendor)\/|\.lock$|package-lock\.json$|yarn\.lock$|pnpm-lock\.yaml$|\.snap$|\.generated\./) return "gen"
      else if (f ~ /\.(test|spec)\.|(^|\/)(__tests__|tests)\//) return "test"
      else if (f ~ /\.md$|(^|\/)docs\//) return "doc"
      return "core"
    }
    /^diff --git / { f=$4; sub(/^b\//,"",f); c=class(f); head=1; next }
    # `diff --git` の行は空白を含むパスが割れるので、`---` / `+++` の行で取り直す（末尾のタブは git が足す）。
    # 引用されたパスと /dev/null は、手前で取った値のままにする
    head && /^(--- a|\+\+\+ b)\// { f=substr($0,7); sub(/\t$/,"",f); c=class(f); next }
    /^@@ / { head=0 }
    substr($0,1,1)==sign && substr($0,1,3)!=sign sign sign {
      s=substr($0,2)
      gsub(/　|\302\240/," ",s)  # 冒頭の LC_ALL=C では `[[:space:]]` が全角スペースと NBSP に当たらない
      printf "%s\t%s\t%s\n", c, f, s
    }' "$2"
}
# 内容シグナルの入力を <diff> から作る（`## delta` は delta の patch で作り直す）
load_lines() {
  SRC_DIFF="$1"
  ADDED_ALL=$(extract '+' "$1")
  REMOVED_ALL=$(extract '-' "$1")
  # code = gen / doc を除いた行（test は含む: テストコードもコードとして判定対象）
  ADDED_CODE=$(printf '%s\n' "$ADDED_ALL" | awk -F'\t' '$1!="gen" && $1!="doc"')
  ADDED_DOC=$(printf '%s\n' "$ADDED_ALL" | awk -F'\t' '$1=="doc"')
  ADDED_CORE=$(printf '%s\n' "$ADDED_ALL" | awk -F'\t' '$1=="core"')
  REMOVED_CODE=$(printf '%s\n' "$REMOVED_ALL" | awk -F'\t' '$1!="gen" && $1!="doc"')
  REMOVED_CORE=$(printf '%s\n' "$REMOVED_ALL" | awk -F'\t' '$1=="core"')
  REMOVED_DOC=$(printf '%s\n' "$REMOVED_ALL" | awk -F'\t' '$1=="doc"')
}
load_lines "$OUT"

echo "## meta"
echo "diff_file=$OUT"
# 全 agent 共通の可変部を書き出す先。**このスクリプトは中身を作らない**（内容は
# オーケストレーターが組む）。パスだけをここで配って導出式の複製を防ぐ（#124 (c)）
# 配る前に前回の残骸を必ず消す。中身はオーケストレーターが書くので、消さないと
# 「読めるが前回の値」を全 agent が掴む（publish に到達しない回＝掃除が走らない回がある）。
# diff 側と同じ「配る前に消す」規約に揃える — 縮退先は誤値ではなく欠測
rm -f "$(review_path agentctx)"
echo "agent_ctx_file=$(review_path agentctx)"
# 指摘ごとの申告の書き先（payload の `finding_ledger` / GitHub issue #677）。中身はオーケストレーターが publish の
# 直前に書く。前の回の残骸は冒頭で消している
echo "ledger_file=$(review_path ledger)"
echo "base=${BASE:-unknown}"
# diff の変更前と一致するコミット（self-review の base 経路のみ）。agent の `git show <x>:<file>` と
# base 検算はこちらを使う — `base=` の ref の先端は、ブランチを切った後に base が進むと diff とずれる
if [ -n "${REVIEW_BASE_COMMIT:-}" ]; then
  echo "diff_base=${REVIEW_BASE_COMMIT}"
fi
echo "worktree=$WT"

# **実行世代を Phase 0 で見せる**（GitHub issue #210）。踏み下げた世代で回した回は検出が
# 落ちるが（実測: opus-4-8 の 18 レビューで真の空振り 44%）、**それが分かるのは publish 後の
# 集計まで待たないといけなかった**。ここで見えれば、回す前に世代を確認できる。
#
# **警告も中止もしない。** 出すのは事実だけで、どう扱うかは利用者の判断（#210 が明示的に
# 利用者側へ残した部分）。
#
# **誤値を出さないための縮退が 3 段**（`## 13.1`「縮退先は欠測であって誤値ではない」）:
#   ① セッション id が無い → 行ごと出さない
#   ② その id の transcript を引けない → 行ごと出さない。**`--session` を省いて `ls -t` の
#      最新に倒さない** — 同一リポジトリで並行セッションがあると他セッションの世代を出す
#   ③ main 側の実モデル名が 1 つも引けない → 行ごと出さない（`<synthetic>` 等の
#      プレースホルダは measure-tokens.sh 側が既に除外している）
# 混在は単一世代に倒さず `混在（A/B）` として出す（#169）。
#
# **`sub` 側は出さない。** Phase 0 では fleet がまだ起動していないので、値が入るのは
# **前回の fleet の世代**であって、これから起動する世代ではない。
MODELS_TS=""
# ①② の引き方は `lib/review-paths.sh` の `review_session_transcript` が正本（publish と共有 /
# GitHub issue #246。2 箇所で引き方がずれると、Phase 0 と payload で別の世代を名乗る）。
# python3 のガードは早期に降りるためのもので、正しさを担っていない（無ければ下の抽出が空を返す）
if command -v python3 >/dev/null 2>&1; then
  MODELS_TS=$(review_session_transcript) || MODELS_TS=""
fi
if [ -n "$MODELS_TS" ]; then
  MODELS_VAL=$(bash "$HERE/measure-tokens.sh" --json --session "$MODELS_TS" 2>/dev/null     | python3 -c 'import json, sys
try:
    m = (json.load(sys.stdin) or {}).get("models") or {}
except Exception:
    sys.exit(0)
d = sorted(x for x in (m.get("main_distinct") or [])
           if isinstance(x, str) and x)  # mutation-ok(1): 上流（measure-tokens.sh）が空文字と非 str を既に落としているので、and/or の差を観測できる入力を作れない
if not d:
    sys.exit(0)
print(m["main"] if m.get("main") else "混在（%s）" % "/".join(d))') || MODELS_VAL=""
  if [ -n "$MODELS_VAL" ]; then
    echo "models=$MODELS_VAL"
    # 世代による警告は出さない（GitHub issue #210）。4 系だけに出していた警告は、opus-5-5 でも
    # 同じ空振りが出て述語も処方（5 系へ戻す）も成り立たなくなったので外した。理由は
    # triage-guide.md `### 5.2`
  fi
fi

# ---- ファイル分類と規模 ---------------------------------------------------
# 分類: gen（lock・生成物）/ test / doc / core。core の定義は triage-guide `### 6.1`
if [ -n "$PR" ]; then
  NUMSTAT=$(git $QP diff --numstat "origin/${BASE}...HEAD" 2>/dev/null)
  [ -n "$NUMSTAT" ] || NUMSTAT=$(git $QP diff --numstat "${BASE}...HEAD" 2>/dev/null)
elif [ "$STAGED" = "1" ]; then
  NUMSTAT=$(git $QP diff --cached --numstat 2>/dev/null)
else
  NUMSTAT=$({ git $QP diff --numstat "${REVIEW_BASE_COMMIT}..HEAD"; git $QP diff --cached --numstat; git $QP diff --numstat; } 2>/dev/null | grep -v '^$')
fi

# 同一パスが複数系統（分岐点..HEAD / staged / unstaged）に現れるため、パス単位で集約する。
# 集約しないとファイル数が重複計上され size_tier が実態より大きく出る
# 生成物・vendor の判定（classify の gen と with_kinds の rename の移動先で共有する。awk には ENVIRON で渡す —
# -v で渡すと `\.` のエスケープが解釈されて消える）
GEN_RE='(^|/)(dist|build|vendor)/|\.lock$|package-lock\.json$|yarn\.lock$|pnpm-lock\.yaml$|\.snap$|\.generated\.'
classify() { # classify <numstat>
  printf '%s\n' "$1" | GEN_RE="$GEN_RE" awk -F'\t' '
  NF>=3 && $1 ~ /^[0-9]+$/ { a[$3]+=$1; d[$3]+=$2 }
  END {
    for (p in a) {
      c="core"
      if (p ~ ENVIRON["GEN_RE"]) c="gen"
      else if (p ~ /\.(test|spec)\.|(^|\/)(__tests__|tests)\//) c="test"
      else if (p ~ /\.md$|(^|\/)docs\//) c="doc"
      printf "%s\t%s\t%s\t%s\n", c, a[p], d[p], p
    }
  }' | sort -k4
}
# review の種類（GitHub issue #676）。CLASSIFIED の形の行の末尾に種類の列と、種類を決めたパス（rename は移動先）の列を足す（gen は `-`）。
# 規則の正本は triage-guide.md `## 2.6`（変えるときは publish の REVIEW_KINDS とテストの表も合わせる）。
# CLASSIFIED そのものには足さない — `$4` と classify の `sort -k4` で読む箇所が多く、`## delta` も同じ形を使う。
# numstat の rename の表記（`a => b` / `dir/{a => b}/c`）は移動先のパスで判定する（移動前で判定すると、SKILL.md へ
# 名前を変えた md が文書になる）。git の brace は接頭辞の `/` の直後（か先頭）の `{` と、接尾辞の `/` の直前（か末尾）の `}`
# なので、その位置の括弧だけを brace と読む（差分の側に `/{` か `}/` を含むパスだけ読み違える）。gen も移動先で決める
with_kinds() {
  GEN_RE="$GEN_RE" awk -F'\t' 'BEGIN { OFS = "\t"; GEN = ENVIRON["GEN_RE"] }
    NF {
      q = $4; i = index(q, " => ")
      if (i) {
        a = substr(q, i + 4); l = 0; r = 0
        for (j = i - 1; j > 0; j--) if (substr(q, j, 1) == "{" && (j == 1 || substr(q, j - 1, 1) == "/")) { l = j; break }
        for (j = 1; j <= length(a); j++) if (substr(a, j, 1) == "}" && (j == length(a) || substr(a, j + 1, 1) == "/")) { r = j; break }
        if (l && r) q = substr(q, 1, l - 1) substr(a, 1, r - 1) substr(a, r + 1)
        else q = a
        # `dir/{sub => }/x.py` は中身が空なので `dir//x.py` になる。表のキーを指摘の file と揃える
        gsub(/\/\/+/, "/", q)
      }
      if (i ? q ~ GEN : $1 == "gen") k = "-"
      else if (q !~ /\.md$/) k = "implementation"
      else if (q ~ /(^|\/)design-notes\//) k = "document"
      else if (q ~ /(^|\/)SKILL\.md$/ || q ~ /(^|\/)(commands|agents|prompts|references)\//) k = "instruction"
      else k = "document"
      print $0, k, q
    }'
}
CLASSIFIED=$(classify "$NUMSTAT")
KINDED=$(printf '%s\n' "$CLASSIFIED" | with_kinds)
# ファイルごとの種類の表（publish が指摘のファイルから種類を引く / GitHub issue #677）。numstat を取れなかった回は書かない
if [ -n "$CLASSIFIED" ]; then
  printf '%s\n' "$KINDED" | awk -F'\t' 'NF >= 6 { print $5 "\t" $6 }' > "$KINDS_FILE"
fi
# size_tier は triage-guide.md `### 6.2` の帯定義を機械適用する（stdin は CLASSIFIED の形）。
# **判定は large → medium → small の順**（条件が重なる場合は大きい帯が勝つ）。
# large = ファイル > 10 **または** 行数 > 500。ここを OR で書かないと
# 「15 ファイル / 50 行」「2 ファイル / 600 行」が medium へ落ち、payload の
# `size_tier` と retro の層別がずれる（ガイドは後者を large の worked example に挙げている）。
tier_of() {
  awk -F'\t' '
    $1=="core" {cf++; cl+=$2+$3}
    END {
      if (cf+0 > 10 || cl+0 > 500) t="large"
      else if (cf+0 >= 4 || cl+0 >= 101) t="medium"
      else t="small"
      print t
    }'
}
DELTA_CLASSIFIED=""; DELTA_FILES=0; DELTA_LINES=0; DELTA_TIER=""
if [ "$SCOPE_MODE" = "delta" ]; then
  DELTA_CLASSIFIED=$(classify "$DELTA_NUMSTAT")
  # 下の `## delta` 節もこの値を出す（self-review が plan を省くかを決める `delta_files=0` と、publish が
  # plan を呼ぶはずの回かを決める size ファイルの値を 1 つの式に揃える / GitHub issue #387）。行数ではなく
  # ファイル数で持つのは、mode の変更のように行数 0 のファイルだけの delta も空ではないため。バイナリの行は
  # classify が捨てるので数えない
  DELTA_FILES=$(printf '%s\n' "$DELTA_CLASSIFIED" | awk -F'\t' 'NF { n++ } END { print n+0 }')
  DELTA_LINES=$(printf '%s\n' "$DELTA_CLASSIFIED" | awk -F'\t' 'NF { l+=$2+$3 } END { print l+0 }')
  # delta が空なのは「修正が何も変えなかった」という正当な状態なので、diff 全体と違って unknown にしない
  DELTA_TIER=$(printf '%s\n' "$DELTA_CLASSIFIED" | tier_of)
fi

echo "## size"
# total_added / total_deleted は review-guide の見出しで `git diff --stat`・editor の diff ペインの +/− と
# 突き合わせるための数（GitHub issue #309）。core の数だけだと別の母集団に見える
printf '%s\n' "$CLASSIFIED" | awk -F'\t' '
  $1=="core" {cf++; cl+=$2+$3}
  {tf++; tl+=$2+$3; ta+=$2; td+=$3}
  END {
    printf "core_files=%d\ncore_lines=%d\ntotal_files=%d\ntotal_lines=%d\n", cf+0, cl+0, tf+0, tl+0
    printf "total_added=%d\ntotal_deleted=%d\n", ta+0, td+0
  }'
# doc だけの diff か（GitHub issue #275）。1 以上のファイルがあり、すべて doc に分類されたときだけ 1。
# 実効の報告閾値を MINOR に下げる判定に使う（orchestration-guide `## 2`）。文書では節の間のずれ・消し残しが
# MINOR になり、そのまま実装者の誤読になるのに、既定の MAJOR では件数だけになって本文が読めない
# publish にも同じ行を渡す（報告閾値の出どころを payload に載せる / GitHub issue #277）。前回の残骸は
# agentctx と同じく配る前に消す（冒頭の diff の取得の前で消している）— 残すと別の diff の判定で出どころを決めることになる
DOC_ONLY_LINE=$(printf '%s\n' "$CLASSIFIED" | awk -F'\t' 'NF { n++; if ($1 != "doc") o++ } END { printf "doc_only=%d\n", (n > 0 && o == 0) ? 1 : 0 }')
printf '%s\n' "$DOC_ONLY_LINE" | tee "$SIZE_FILE" 2>/dev/null
# publish は範囲（`review_scope`）もこのファイルから作る。mode はファイルの有無ではなく中身で持つので、
# `--since-tree` の無い回も `scope_mode=full` を書く（GitHub issue #313）。PR を持たない回は `reviewed_tree=` も
# 書く（payload の `reviewed_tree` / GitHub issue #429）。stdout には出さない
{
  # 回の種類（payload の `review_kinds` / GitHub issue #676）。固定順のカンマ区切りで、すべて gen なら空（バイナリは classify が落とすので数えない）。語彙に無い種類も
  # 落とさず後ろに足す（規則にだけ種類を足した回を publish の語彙ガードで止めるため）。
  # numstat が取れなかった回（CLASSIFIED が空）は書かない — 空の値は「すべて gen」と読まれる。delta の回も diff 全体の集まり
  if [ -n "$CLASSIFIED" ]; then
    printf '%s\n' "$KINDED" | awk -F'\t' '$5 != "-" { s[$5] = 1 }
      END {
        n = split("implementation instruction document", v, " ")
        for (i = 1; i <= n; i++) if (v[i] in s) { o = o (o == "" ? "" : ",") v[i]; delete s[v[i]] }  # mutation-ok: 最後の document は次の行が同じ位置に足す
        for (k in s) o = o (o == "" ? "" : ",") k
        print "review_kinds=" o
      }'
  fi
  if [ -n "$REVIEWED_TREE" ]; then
    echo "reviewed_tree=${REVIEWED_TREE}"
    # tree を何と比べるか（index = `--staged` の回 / tracked = 作業ツリー）。publish が帯の記録に写す（GitHub issue #574）
    if [ "$STAGED" = "1" ]; then
      echo "reviewed_scope=index"
    else
      echo "reviewed_scope=tracked"
    fi
  fi
  # prior-fixes.sh の review-started が、修正がこの差分に入っているかを決めるのに使う（GitHub issue #868）
  if [ -n "${REVIEW_BASE_COMMIT:-}" ]; then
    echo "diff_base=${REVIEW_BASE_COMMIT}"
  fi
  # publish が回し直しの回数（payload の `rerun` / GitHub issue #643）を prior-fixes.sh の before-fix と同じ式で
  # 数えるための起点。before-fix は `--since` の引数そのもので数えるので、delta に絞れず縮退した回にも書く。
  # ID の形でない値は before-fix の記録の tree とどうせ一致しないので書かない（改行入りの値を size ファイルに入れない）
  if [ "$SINCE_GIVEN" = "1" ] && is_tree_id "$SINCE_TREE"; then
    echo "since_tree=${SINCE_TREE}"
  fi
  echo "scope_mode=${SCOPE_MODE}"
  if [ "$SCOPE_MODE" = "delta" ]; then
    echo "delta_files=${DELTA_FILES}"
    echo "delta_lines=${DELTA_LINES}"
    echo "delta_size_tier=${DELTA_TIER}"
  fi
} 2>/dev/null >> "$SIZE_FILE" || true
if [ -z "$CLASSIFIED" ]; then
  # numstat が取れなかった場合。「変更 0 件」と同じ small に潰すと、
  # 大規模 PR が small として記録・層別されても誰も気づけない
  echo "size_tier=unknown"
  echo "numstat=failed"
  echo "WARN: numstat が空のため size_tier を判定できない" >&2
else
  echo "size_tier=$(printf '%s\n' "$CLASSIFIED" | tier_of)"
fi
# 旧版のモード判定に使った比率（triage-guide `## 2.5`）
printf '%s\n' "$CLASSIFIED" | awk -F'\t' '
  {tf++}
  $4 ~ /\.md$/ {md++}
  $1=="gen" {g++}
  $4 ~ /(^|\/)(migrations|db\/migrate)\/|prisma\/migrations\// {mig++}
  END {
    printf "md_ratio=%d%%\ngenerated_ratio=%d%%\nmigration_files=%d\n",
      (tf?md*100/tf:0), (tf?g*100/tf:0), mig+0
  }'

# core の変更ファイルを変更行の多い順に書き出す（`fetch-past-reviews.sh` が読む / GitHub issue #286）。
# 前回の残骸は配る前に消す（agentctx・size と同じ規約）
CORE_LIST=$(review_path corelist)
rm -f "$CORE_LIST"
printf '%s\n' "$CLASSIFIED" | awk -F'\t' '$1=="core" { printf "%d\t%s\n", $2+$3, $4 }' \
  | sort -t "$(printf '\t')" -k1,1nr | cut -f2- > "$CORE_LIST" 2>/dev/null || true

# ---- 実効報告閾値（GitHub issue #657）-----------------------------------------
# オーケストレーターが規則を読んで決めていた頃は、self-review の 12% が review の既定の MAJOR で回っていた。
# 規則は lib/severity_threshold.py の `effective_threshold` だけが持ち、ここはその値を出す。publish は同じ関数で
# payload の値と突き合わせ、食い違えば `severity_threshold_source: unknown` にする。
# skill は経路で決まる: `--pr` は review、`--base` は self-review（review-guide は `--pr` でも `--base` でも呼ぶが閾値を使わない）。
# publish は `--plugin` が `:self-review` で終わるかで決めるので、経路を足すときは両方を合わせる。
# userConfig は publish と同じ user settings を読む（hook ではないので `CLAUDE_PLUGIN_OPTION_*` は来ない）。
# 出せない回（python3 が無い）は節ごと出さず、オーケストレーターは orchestration-guide `## 2` の規則で決める
if [ -n "$PR" ]; then THRESHOLD_SKILL=review; else THRESHOLD_SKILL=self-review; fi
THRESHOLD_OUT=$(python3 "$HERE/lib/severity_threshold.py" effective \
  "$(review_user_settings)" "${DOC_ONLY_LINE#doc_only=}" "$THRESHOLD_SKILL" 2>/dev/null) || THRESHOLD_OUT=""
if [ -n "$THRESHOLD_OUT" ]; then
  echo "## threshold"
  printf '%s\n' "$THRESHOLD_OUT"
fi

echo "## files"
# 上限を切る。ファイル数に比例して伸びる唯一のセクションで、800 ファイルの PR では
# ここだけで約 19k tokens に達し「ダイジェストを compact に保つ」目的を打ち消す。
# 全件が要るときは `diff-slice.sh --list` を使う（情報は失われない）
# 2 列目は review の種類（triage-guide.md `## 2.6`。gen は `-`。記録用で、構成の判定には使わない）
printf '%s\n' "$KINDED" | awk -F'\t' -v cap=80 '
  { n++; if (n <= cap) printf "%-5s %-14s +%-6s -%-6s %s\n", $1, $5, $2, $3, $4 }
  END { if (n > cap) printf "... (+%d files 省略。全件は diff-slice.sh --list)\n", n - cap }'

# ---- hunk ヘッダ（関数コンテキスト。core ファイルのみ） -------------------
echo "## hunks"
awk '
  /^diff --git / { f=$4; sub(/^b\//, "", f); head=1; next }
  # 空白を含むパスは `---` / `+++` の行で取り直す（extract と同じ）
  head && /^(--- a|\+\+\+ b)\// { f=substr($0, 7); sub(/\t$/, "", f); next }
  /^@@ / {
    head=0
    # core（= gen / test / doc を除く）のみ。関数コンテキスト行が Phase 0 の主要な読み物になる
    if (f ~ /(^|\/)(dist|build|vendor)\/|\.lock$|package-lock\.json$|yarn\.lock$|pnpm-lock\.yaml$|\.snap$|\.generated\./) next
    if (f ~ /\.(test|spec)\.|(^|\/)(__tests__|tests)\//) next
    if (f ~ /\.md$|(^|\/)docs\//) next
    # `@@ -a,b +c,d @@ <funcname>` の funcname は「直前の行の実内容」なので、
    # `API_KEY=...` のような代入行が stdout に載りうる。範囲情報だけを出す
    hdr = $0; sub(/@@[^@]*$/, "", hdr)
    print f " " hdr
  }' "$OUT" | head -60

# ---- 観点判定シグナル（triage-guide `## 3` 観点判定表） -------------------
# 出力形式: <focus key>\t<hit数>\t<代表となる根拠>
# sig <key> <ere> [paths|core-paths|code|doc|added-core|removed|removed-core|removed-doc]
# 正規表現は必ず `-e` で渡す（`--no-verify` のように `-` 始まりのパターンが
# grep のオプションとして解釈されるのを防ぐ）。
sig() {
  local key="$1" re="$2" src="${3:-code}" stream n ex
  case "$src" in
    paths)   stream=$(printf '%s\n' "$CLASSIFIED" | awk -F'\t' '{print "\t" $4 "\t" $4}') ;;
    # doc・テストを除いたパス。`docs/api/` のような doc の置き場所の名前でコードの観点を起こさない
    core-paths) stream=$(printf '%s\n' "$CLASSIFIED" | awk -F'\t' '$1=="core" {print "\t" $4 "\t" $4}') ;;
    doc)     stream="$ADDED_DOC" ;;
    # テスト・doc・生成物を除いた追加行。テストの import は、層の既存ファイルと揃えるかの比較の対象にしない
    added-core) stream="$ADDED_CORE" ;;
    removed) stream="$REMOVED_CODE" ;;
    removed-core) stream="$REMOVED_CORE" ;;
    removed-doc)  stream="$REMOVED_DOC" ;;
    *)       stream="$ADDED_CODE" ;;
  esac
  n=$(printf '%s\n' "$stream" | cut -f3- | grep -c -E -e "$re" 2>/dev/null || true)
  [ "${n:-0}" -gt 0 ] || return 0
  # 根拠は「どのファイルで当たったか」。判定は内容部だけに当て（パス由来の誤マッチを防ぐ）、
  # 行番号でパス列へ引き当てる。awk の正規表現エンジンには渡さない（ERE 互換性の差で落ちるため）
  local ln
  ln=$(printf '%s\n' "$stream" | cut -f3- | grep -n -m1 -E -e "$re" 2>/dev/null | cut -d: -f1)
  ex=$(printf '%s\n' "$stream" | sed -n "${ln:-0}p" | cut -f2)
  printf '%s\t%s\t%s\n' "$key" "$n" "${ex:-?}"
  return 0
}
# 同一 key の複数条件を 1 行に畳む（件数は合算、根拠は最初の 1 件）
merge_sig() { awk -F'\t' '{n[$1]+=$2; if(!(($1) in e)) e[$1]=$3} END {for(k in n) printf "%s\t%s\t%s\n", k, n[k], e[k]}' | sort; }

# 別の箇所で読まれる形式へ値を書く行（GitHub issue #709）。直列化・ファイル・URL のクエリ・DB
DB_WRITE_RE='INSERT |UPDATE |\.create\(|\.update\(|\.save\(|\.insert\(|\.upsert\('
FORMAT_WRITE_RE='json\.dumps?\(|JSON\.stringify\(|json_encode\(|\.to_(json|yaml|csv)|(json|yaml|xml|toml)\.Marshal'
FORMAT_WRITE_RE+='|(yaml|YAML|toml|tomli_w|plistlib)\.(safe_)?(dumps?|stringify)\(|csv\.(writer|DictWriter)\('
FORMAT_WRITE_RE+='|(json|xml|yaml|toml|csv)\.New(Encoder|Writer)\(|\.setItem\('
FORMAT_WRITE_RE+='|urlencode\(|encodeURIComponent\(|URLSearchParams\(|searchParams\.(set|append)\('
FORMAT_WRITE_RE+='|[?&][A-Za-z0-9_]+=(\$|\{|%s|["'"'"'] *[+.])'
FORMAT_WRITE_RE+='|(^|[^A-Za-z0-9_])jq +([^|;&]* )?(-[A-Za-z]*n[A-Za-z]*|--null-input)( |$)'
FORMAT_WRITE_RE+='|\.write(_text|_bytes|lines|row|rows)?\(|([wW]rite|append)File(Sync)?\(|file_put_contents\('
FORMAT_WRITE_RE+='|Fprint(f|ln)?\(|[wW]riteString\(|print\(.*, *file='
FORMAT_WRITE_RE+='|(open\(.*, *|\.open\()(mode=)?["'"'"'][rbt]*[wax][btx+]*(:[^"'"'"']*)?["'"'"']|(^|[ |])tee '
# 拡張子付きの書き先は、変数だけの比較と紛れないのでどのファイルにも当てる（`process.env.X` は `.env.` と続くので外れる）
FORMAT_WRITE_RE+='|(^|[[:space:]])1?>>? *["'"'"']?[A-Za-z0-9_./~${}-]*\.(jsonl?|ya?ml|toml|ini|conf|cfg|env|csv|tsv|md|txt)([^A-Za-z0-9_.]|$)'
FORMAT_WRITE_RE+="|insert into [^ ]+ *(\\(|values|select)|update [^ ]+ +set |$DB_WRITE_RE"
# 標準出力・標準エラーへ書く呼び出し。この部分だけ消してから FORMAT_WRITE_RE を当てる
# （行ごと外すと、同じ行の直列化 `stdout.write(json.dumps(x))` を拾えない）
FORMAT_WRITE_STDIO_RE='(stdout|stderr)\.(buffer\.)?write\(|Std(out|err)\.WriteString\(|WriteString\(os\.Std(out|err)'
FORMAT_WRITE_STDIO_RE+='|Fprint(f|ln)?\(((os\.)?[sS]td(out|err)|[A-Za-z_.]*Or(Out|Err|StdOut|StdErr|Stdout|Stderr)\(\))([^A-Za-z0-9_]|$)'
FORMAT_WRITE_STDIO_RE+='|, *file=([A-Za-z_]+\.)?std(out|err)([^A-Za-z0-9_]|$)'
# `title: {title}`・`---\ntitle: {title}`・`{key}: {value}`・`"title: " + title` の形に組み立てる行。
# 書き込みが別の行（diff の外を含む）にあっても拾う。画面・ログ・例外の文は外す
FORMAT_BUILD_RE='(["'"'"'`]|\\n) *(- +)?([A-Za-z_][A-Za-z0-9_-]*|\$?\{[A-Za-z0-9_.]+\}): *(\$?\{|%[svq]|\$[A-Za-z_]|["'"'"'] *[+.] *[A-Za-z_$])'
FORMAT_BUILD_SKIP_RE='(^|[^A-Za-z0-9_])(e?print(ln)?!?|[pP]rint(f|ln)|log|panic!?|fail|die|assert)\(|(^|[^A-Za-z0-9_])(console|log|logger|logging)\.'
FORMAT_BUILD_SKIP_RE+='|(^|[^A-Za-z0-9_])(print|printf|echo|puts|die) +["'"'"'$]|(^|[^A-Za-z0-9_])(raise|throw|assert) +[A-Za-z]|(Error|Exception|Errorf)\('
# 変数へのリダイレクト。ほかの言語の比較（`$a > $b`）と見分けられないので、シェルを書くファイルの行にだけ当てる
SHELL_FILE_RE='(\.(sh|bash|zsh|ksh|bats|ya?ml|mk)|(^|/)(Dockerfile\.[^/]*|\.[a-z_]*(rc|profile)|[^./]+))$'
SHELL_TEST_RE='\[\[([^]]|\][^]])*\]\]|\(\([^)]*\)\)'
FORMAT_REDIRECT_RE='(^|[[:space:]"'"'"')}])[1&]?>>? *"?\$[A-Za-z0-9_{(]'
FORMAT_WRITE_MAX=20
# 出力形式: format-write\t<件数>\t<path>（件数の多い順）。上限を超えた分は format-write-omitted\t<残りのファイル数>\t-
format_write_rows() {
  local text lines
  text=$(printf '%s\n' "$ADDED_CORE" | cut -f3-)
  lines=$({
    printf '%s\n' "$text" | sed -E "s/$FORMAT_WRITE_STDIO_RE//g" | grep -n -E -e "$FORMAT_WRITE_RE" || true
    printf '%s\n' "$text" | grep -n -E -e "$FORMAT_BUILD_RE" | grep -v -E -e "$FORMAT_BUILD_SKIP_RE" -e "$FORMAT_WRITE_STDIO_RE" || true
    # 行番号を ADDED_CORE とそろえるため、シェルでないファイルの行は空行にする
    printf '%s\n' "$ADDED_CORE" | RE="$SHELL_FILE_RE" awk -F'\t' '
        $2 ~ ENVIRON["RE"] { print substr($0, length($1) + length($2) + 3); next } { print "" }' \
      | sed -E "s/$SHELL_TEST_RE//g" | grep -n -E -e "$FORMAT_REDIRECT_RE" || true
  } 2>/dev/null | cut -d: -f1 | sort -un)
  [ -n "$lines" ] || return 0
  awk -F'\t' 'NR == FNR {want[$1]; next} FNR in want {n[$2]++} END {for (p in n) printf "%s\t%s\n", n[p], p}' \
      <(printf '%s\n' "$lines") <(printf '%s\n' "$ADDED_CORE") \
    | sort -t"$(printf '\t')" -k1,1nr -k2,2 \
    | awk -v max="$FORMAT_WRITE_MAX" 'NR <= max {print "format-write\t" $0} END {if (NR > max) printf "format-write-omitted\t%d\t-\n", NR - max}'
}

# ---- 注入対象の AGENTS.md / CLAUDE.md（`## agents-md`・`## rule-docs`・層の規約シグナルが使う） ----
agents_md_list() {
# **実在判定は `$WT` 基準で行い、出力は repo ルート相対のまま**にする（agent 側は
# repo ルートから読む）。cwd 相対で見ると、リポジトリルート以外から起動したときに
# セクションが丸ごと空になり、reviewer の CLAUDE.md 準拠観点が入力なしで走る。
# xargs は入力のクォートを解釈するため、`it's.ts` のようなパスで
# `unterminated quote` を起こし、以降のファイルが丸ごと処理されない
{
if [ -f "$WT/.claude/CLAUDE.md" ]; then echo ".claude/CLAUDE.md"; fi
# rename の `a/{b => c}/x.ts` の表記では移動先の dir をたどれないので、with_kinds が直した列を使う
printf '%s\n' "$CLASSIFIED" | with_kinds | cut -f6 | while IFS= read -r p; do
  [ -n "$p" ] && dirname -- "$p"
done | sort -u | while read -r d; do
  # 終わりの判定は until の条件に「`.` か `/` になったら」と書く。while の条件に `!=` と `&&` で書くと
  # `&&` を `||` にする変異が、case で break すると `break` を `continue` にする変異が、どちらも
  # `d` を `.` のまま回し続けて無限ループになり、時間切れでしか落とせない（`=` と `||` には変異の規則が無い）
  until [ "$d" = . ] || [ "$d" = / ]; do
    [ -f "$WT/$d/AGENTS.md" ] && echo "$d/AGENTS.md"
    [ -f "$WT/$d/CLAUDE.md" ] && echo "$d/CLAUDE.md"
    [ -f "$WT/$d/.claude/CLAUDE.md" ] && echo "$d/.claude/CLAUDE.md"
    d=$(dirname "$d")
  done
done
} | sort -u
if [ -f "$WT/AGENTS.md" ]; then echo "AGENTS.md"; fi
if [ -f "$WT/CLAUDE.md" ]; then echo "CLAUDE.md"; fi
}
# `.claude/rules/` の規約は、変更ファイルを触ったときに読み込まれるものだけ（`paths:` が無ければ常に）。
# `## agents-md` にだけ足し、層の規約シグナルの照合の相手には入れない（GitHub issue #694 より前と同じ数え方）。
# rename は `a/{b.sh => c.sh}` の表記のままでは glob に当たらないので、with_kinds が移動先に直した列を渡す。
# `paths:` を読めなかった規約には、タブで始まる行（パスと理由）が続く
rules_md_list() {
if [ -d "$WT/.claude/rules" ]; then
  printf '%s\n' "$CLASSIFIED" | with_kinds | cut -f6 | python3 "$HERE/lib/rules_for_paths.py" "$WT" 2>/dev/null || true
fi
}
AGENTS_MD=$(agents_md_list)
RULES_ROWS=$(rules_md_list)
RULES_MD=$(printf '%s\n' "$RULES_ROWS" | awk '!/^\t/')
RULES_UNREADABLE=$(printf '%s\n' "$RULES_ROWS" | awk 'sub(/^\t/, "")')

# 層の規約シグナル（triage-guide `## 3` の layer-responsibility）。上の AGENTS.md / CLAUDE.md
# のうち、**ディレクトリ名（`usecase/` 等）と役割語を同じ行に持つ行**を数える。
# 規約の中身は読まない（層の区分と照合は reviewer の仕事）。ここで決めるのは「照合の相手が
# 文書化されているか」だけで、core の変更が無い回（doc だけ等）は照合するコードが無いので出さない
LAYER_DIR_RE='[A-Za-z0-9_-]+/'
# `依存` 単独は「依存なし」に当たるので方向に限る
LAYER_ROLE_RE='層|レイヤ|[Ll]ayer|責務|役割|置く|置かない|置き場|禁止|import|依存方向'
layer_rule_sig() {
  local f c n=0 ex=""
  printf '%s\n' "$CLASSIFIED" | awk -F'\t' '$1=="core"' | grep -q . || return 0
  while IFS= read -r f; do
    # AGENTS_MD は実在ファイルだけを列挙しているので存在判定は要らない
    [ -n "$f" ] || continue
    # `階層` は「情報階層」のような層の規約でない語に当たるので、消してから数える
    c=$(grep -E -e "$LAYER_DIR_RE" "$WT/$f" 2>/dev/null | sed 's/階層/ /g' | grep -c -E -e "$LAYER_ROLE_RE" 2>/dev/null || true)
    [ "${c:-0}" -gt 0 ] || continue
    n=$((n + c))
    [ -n "$ex" ] || ex="$f"
  done <<EOF_AGENTS
$AGENTS_MD
EOF_AGENTS
  [ "$n" -gt 0 ] || return 0
  printf 'layer-responsibility\t%s\t%s\n' "$n" "$ex"
}

# pattern-consistency（triage-guide `## 3`）。この経路は中身ではなく変更ファイル数の閾値で起こすので
# （中身で起こすもう 1 つの経路は下の import-added）、閾値を満たした回だけ行を出す —
# 件数を常に出すと、「ヒット数 0 の観点は出力に現れない」という読み方では毎回起動に見える。
# 行が無かったため、14 ファイル以上の self-review 2 回で起動せず、欠損観点にも載らなかった（GitHub issue #295）。
# **閾値は triage-guide の表の複製**（size_tier の帯境界と同じ扱い。テストが表の値と突き合わせる）。
# 数えるのはコードのファイル（core と test）。doc・生成物には命名や既存ユーティリティの揃い方が無い
PATTERN_MIN_FILES=10
# import-added（triage-guide `## 3` の pattern-consistency / GitHub issue #606）。足した import の向きが同じ層の
# 既存ファイルと揃っているかは diff の中だけでは分からないので、変更ファイルが少ない diff でも観点を起こす。
# 行頭に限るのは、文字列・コメントの中の "import" を数えないため。require は行頭のほかに、行頭から続く
# 代入（`const { a: b } = require(` / `module.exports = require(` / 複数行の分割代入の最後の `} = require(`）の
# 右辺でも見る。export-from は `from` の前に引用符と `=` を許さない（`export const q = "a from 'b'"` を数えない）。
# Go のグループ import は `import (` の行だけを数える。既存のグループの中に `"path"` の行を足しただけの diff は
# 拾わない（引用符で始まる行は文字列リテラルの行と見分けられない）。C# の using は名前（と別名の `= 名前`）の
# 後に `;` が続く行だけ（`using (var x = ...)` / `using var x = ...;` の文を数えない）
IMPORT_RE='^[[:space:]]*(import[[:space:]]+[A-Za-z_@{*"'"'"']|import[[:space:]]*\(|from[[:space:]]+[.A-Za-z_][^[:space:]]*[[:space:]]+import[[:space:]]|export[[:space:]][^"'"'"'=]*[[:space:]]from[[:space:]]+["'"'"']|(pub(\([a-z]+\))?[[:space:]]+)?use[[:space:]]+[A-Za-z_\\]|(global[[:space:]]+)?using[[:space:]]+((static|namespace)[[:space:]]+)?[A-Za-z_][A-Za-z0-9_.]*([[:space:]]*=[[:space:]]*[A-Za-z_][A-Za-z0-9_.<>, ]*)?;[[:space:]]*$|#include[[:space:]]*[<"]|(require(_once|_relative)?|include(_once)?)[[:space:]]*[('"'"'"]|((const|let|var)[[:space:]]+)?[A-Za-z_$}][A-Za-z0-9_$.{}:, ]*=[[:space:]]*require\()'
pattern_sig() {
  local n
  n=$(printf '%s\n' "$CLASSIFIED" | awk -F'\t' '$1=="core" || $1=="test"' | grep -c . || true)
  if [ "${n:-0}" -ge "$PATTERN_MIN_FILES" ]; then
    printf 'pattern-consistency\t%s\t-\n' "$n"
  fi
}

# test-quality の 2 つ目の条件（triage-guide `## 3`）: テスト以外の新しいソースファイルがあり、
# テストファイルの変更が 0。テストの変更が 1 件でもあれば paths のシグナルが test-quality を出すので、
# ここは 0 の回だけを見る（GitHub issue #295 で表とシグナルを突き合わせたときに見つかった欠け）。
# 設定・型定義だけの新規ファイルは振る舞いを持たないので数えない
NEW_SRC_SKIP_RE='\.(json|ya?ml|toml|ini|d\.ts)$|(^|/)\.env|\.config\.|(^|/)Dockerfile|(^|/)\.github/|(^|/)types?(/|\.[A-Za-z]+$)'
new_source_sig() {
  local tests news n
  tests=$(printf '%s\n' "$CLASSIFIED" | awk -F'\t' '$1=="test"' | grep -c . || true)
  [ "${tests:-0}" -eq 0 ] || return 0
  # 新規ファイルは diff の `new file mode` で見分ける（numstat には新規かどうかが出ない）。
  # 分類は CLASSIFIED の core に限る（awk の分類式をもう 1 つ持たない）
  # パスは `+++` の行を優先する（空白を含むパス / extract と同じ）。中身が空の新規ファイルには `+++` の行が無い
  news=$(awk '
      function flush() { if (new) print f; new=0 }
      /^diff --git / { flush(); f=$4; sub(/^b\//, "", f); head=1; next }
      /^new file mode / && head { new=1; next }
      head && /^\+\+\+ b\// { f=substr($0, 7); sub(/\t$/, "", f); next }
      /^@@ / { head=0 }
      END { flush() }' "$SRC_DIFF" \
    | sort -u | grep -vE -e "$NEW_SRC_SKIP_RE" \
    | grep -xF -f <(printf '%s\n' "$CLASSIFIED" | awk -F'\t' '$1=="core" {print $4}') || true)
  n=$(printf '%s\n' "$news" | grep -c . || true)
  if [ "${n:-0}" -gt 0 ]; then
    printf 'test-quality\t%s\t%s\n' "$n" "$(printf '%s\n' "$news" | head -1)"
  fi
}

# 決定系 doc（RFC / ADR / design doc / GitHub issue #334）。決定の質は design-review の視点別 reviewer に渡し
# （`## decision-docs`）、design-doc が無効な回に補う係は無い。観点 doc-substance の
# 高価値 doc にも数える（`decision_sig`）。判定はパス（`adr(s)/` `rfc(s)/` `decision(s)/`（単数・複数とも）・
# `.claude/designs/`）か、frontmatter の `type: rfc | adr`。frontmatter は作業ツリーのファイルを読む
# （diff に type の行が出るとは限らない）
DECISION_PATH_RE='(^|/)(adrs?|rfcs?|decisions?)/|(^|/)\.claude/designs/'
decision_type_of() { # decision_type_of <path> : 先頭の frontmatter に type: rfc|adr があれば 0
  [ -f "$WT/$1" ] || return 1
  # CRLF の doc でも `---` を区切りと読めるように、行末の CR を落としてから見る
  awk '{ sub(/\r$/, "") }
       NR==1 && $0!="---" { exit 1 }
       NR>1 && $0=="---" { exit 1 }
       NR>1 && tolower($0) ~ /^type:[[:space:]]*["\047]?(rfc|adr)["\047]?[[:space:]]*$/ { found=1; exit 0 }
       NR>40 { exit 1 }
       END { exit found ? 0 : 1 }' "$WT/$1" 2>/dev/null
}
# 1 行 = `<追加した語を持つ行の数>\t<path>`（多い順）。入力は SRC_DIFF（`## delta` の中では delta）。
# 語を持つ行の数え方は doc-prose-lines と同じ。パスは `+++ b/` の行から取る
# （`diff --git` 行の第 4 フィールドでは、空白を含むパスが割れて別のファイルに数えられる）。
# `+++ ` を見出しと読むのは直前が `--- ` の行のときだけ（本文の `++ x` を足した行も `+++ x` になる）
decision_docs() {
  local tab
  tab=$(printf '\t')
  awk 'prev ~ /^--- / && /^\+\+\+ / { f = substr($0, 5); sub(/^b\//, "", f); prev = $0; next }
       /^diff --git / { f = "" }
       f != "" && /^\+/ { s = substr($0, 2); gsub(/　|\302\240/, " ", s); if (s ~ /[^[:space:]|>*+-]/) n[f]++ }
       { prev = $0 }
       END { for (p in n) printf "%d\t%s\n", n[p], p }' "$SRC_DIFF" 2>/dev/null \
  | while IFS="$tab" read -r n p; do
      case "$p" in *.md) ;; *) continue ;; esac
      if printf '%s\n' "$p" | grep -qE -e "$DECISION_PATH_RE" || decision_type_of "$p"; then
        printf '%s\t%s\n' "$n" "$p"
      fi
    done | sort -t "$tab" -k1,1nr -k2,2
}
decision_sig() {
  local d
  d=$(decision_docs)
  if [ -n "$d" ]; then
    printf 'doc-substance\t%s\t%s\n' "$(printf '%s\n' "$d" | grep -c .)" "$(printf '%s\n' "$d" | head -1 | cut -f2-)"
  fi
}

# 観点・red-flag・surface・explorer の 4 節を出す（見出しの接頭辞を受ける。`## delta` の中は `###`）。
# 入力は CLASSIFIED / load_lines の値 / AGENTS_MD / SRC_DIFF
emit_signals() {
local h="$1"
echo "$h focus-signals"
{
  sig error-handling   'try *\{|catch *\(|except |rescue |\.catch\('
  sig comment-accuracy '^[[:space:]]*(//|/\*|\*[^*/]|#[^!#]|<!--|--[^-])'
  sig test-quality     '\.(test|spec)\.|(^|/)(__tests__|tests)/' paths
  sig type-design      '(^|[^a-zA-Z])(type|interface|enum) [A-Za-z_]'
  sig security         '(^|/)(auth|security|crypto)/|middleware/auth' paths
  sig security         'password|secret|token|api_key|eval\(|innerHTML|dangerouslySetInnerHTML|query\('
  sig performance      'SELECT |INSERT |UPDATE |DELETE |\.find\(|\.findMany\(|Promise\.all'
  # 表の「DB 関連ファイル、キャッシュ、キュー、ワーカー」。表の「ループ内の await」は 1 行の正規表現で
  # 拾えない
  sig performance      '(^|/)(db|database|caches?|queues?|workers?|jobs?)/|\.sql$' core-paths
  sig api-design       'router\.(get|post|put|delete)|@(Get|Post|Put|Delete)\(|app\.(get|post|put|delete)\('
  # 表の「API/ルート/コントローラ/GraphQL/proto」
  sig api-design       '(^|/)(api|routes?|controllers?|graphql|resolvers?)/|\.(proto|graphql|gql)$' core-paths
  sig dependency       'package\.json$|.*lock.*|Gemfile|requirements\.txt$|go\.mod$|Cargo\.toml$' paths
  sig migration        '(^|/)(migrations|db/migrate)/|prisma/migrations/' paths
  sig config           '\.env|\.config\.|Dockerfile|docker-compose\.|\.github/workflows/' paths
  sig cross-cutting    '(^|/)(utils|helpers|shared|common|lib|core)/' paths
  sig ui-quality       '\.(tsx|jsx|vue|svelte)$|(^|/)(components|pages|app)/' paths
  sig ui-quality       'aria-|role=|<img|<button|tabindex|onClick|onKeyDown'
  # 翻訳・文言ファイル（GitHub issue #272）。文言だけを変える diff は上の拡張子・ディレクトリに掛からない
  sig ui-quality       '(^|/)(locales?|i18n|messages)/' paths
  sig doc-substance    '(^|/)(CLAUDE|AGENTS|CONTRIBUTING|README)|\.claude/(adr|designs)/' paths
  decision_sig
  # 任意 *.md の**語を持つ行**（空行と、マーカー・区切りだけの行 — `---` / `|---|---|` /
  # `> ` / `* * *` — を除く）。**箇条書きの本文は数える**: 本文が箇条書きで書かれた doc が
  # 大半で、除外すると件数がほとんど出なくなる
  sig doc-prose-lines  '[^[:space:]|>*+-]' doc
  # 既存の判定・戻り値を変えた行（GitHub issue #269 の型 2）。**消えた側**（テスト以外のコード）で
  # 数える — 足しただけの判定には「古い前提を述べている diff 外の記述」が無い。comment-accuracy の
  # 起動条件（triage-guide `## 3`）に使い、中身の照合（diff 外の grep）は reviewer の仕事
  sig behavior-change  '(^|[^A-Za-z0-9_])(if|elif|case|when|switch|return)([^A-Za-z0-9_]|$)|[!=<>]=|&&|\|\|' removed-core
  # 既存の doc の節を書き換えた行数（#269 の型 3）。消えた側の語を持つ行で数える — 書き換えた節が
  # 同じ文書の変えていない節と矛盾しうるのは、既存の記述に手を入れたときだけ
  sig doc-rewritten-lines '[^[:space:]|>*+-]' removed-doc
  layer_rule_sig
  pattern_sig
  sig import-added     "$IMPORT_RE" added-core
  new_source_sig
} | merge_sig
format_write_rows

echo "$h red-flags"
{
  sig specialist-injection        'eval\(|new Function\(|vm\.runIn|child_process|exec\(|execSync|subprocess\.run|os\.system|shell=True'
  sig specialist-destructive-op   'fs\.unlink|fs\.rm|rmSync|rm -rf|DROP TABLE|TRUNCATE|DELETE FROM'
  sig specialist-secret-handling  '(password|secret|api_key|apiKey|private_key) *=|BEGIN PRIVATE KEY|Authorization:|console\.log\(.*(password|token)'
  sig specialist-input-validation 'JSON\.parse\(.*req\.|parseInt\(.*req\.|RegExp\(.*user'
  sig specialist-guardrail-bypass '--no-verify|--no-gpg-sign|disable_'
  # 骨抜きは「設定ファイルからのルール削除」で起きる。ここはパスで候補を出すだけで、
  # 実際に削除があるかは見ない
  sig lint-config-changed '\.golangci\.yml|\.eslintrc|lefthook\.yml|pre-commit|redocly\.yaml|tsconfig\.json|ruff\.toml|\.rubocop\.yml' paths
} | merge_sig

echo "$h surface"
# references/scoring-guide.md の「high-risk surface の判定」（正規表現部分のみ。PR 自己申告は別経路）
{
  sig db-write     "$DB_WRITE_RE|DELETE "
  sig money-numeric 'amount|price|balance|quantity|stock|currency|round\(|toFixed\('
  sig authz        'permission|authorize|isAdmin|hasRole|session|jwt|verifyToken|can[A-Z]'
} | merge_sig

echo "$h explorer-signals"
# 共通モジュールの変更に**呼び出し元の概数**を添える（GitHub issue #122。旧版が explorer を起動するかの
# 判定に使った）。**誤差は両方向に出る**: basename の word 一致は doc の言及も拾って過大に振れる
# 一方、**追跡済みファイルの literal 一致しか見ない**ので未追跡ファイル・barrel / path alias
# 経由の import は取り逃して過小にも振れる。**数えられない場合は `?`**（0 に潰すと「呼び出し元が
# 無い」と読めてしまう）
printf '%s\n' "$CLASSIFIED" | cut -f4 | grep -E '(^|/)(utils|shared|lib|common|helpers|core)/' | head -10 \
  | while IFS= read -r f; do
      base=$(basename -- "$f"); base="${base%.*}"
      # 冒頭の LC_ALL=C では `${#base}` がバイト数になるので、UTF-8 の 2 バイト目以降を除いて文字数にする
      chars=$(printf '%s' "$base" | tr -d '\200-\277')
      n="?"
      # 3 文字未満の basename（`db` 等）は word 一致でも誤ヒットが多すぎるので数えない。
      # `-w` + 固定文字列で import/require/from のいずれの記法も拾う（言語非依存の粗い近似）
      if [ "${#chars}" -ge 3 ]; then
        # **`git grep` の既定 pathspec は cwd**。self-review は worktree に入らず cwd が
        # セッション起動 dir のままなので、リポジトリルート以外から起動すると探索範囲が縮む。
        # `-C "$WT"` + `--full-name` で repo ルート基準に固定する（`$f` も repo ルート相対
        # なので、自己除外の `grep -vxF` はこれで初めて一致する）
        out=$(git $QP -C "$WT" grep --full-name -lwF -e "$base" 2>/dev/null); rc=$?
        # rc は 0=ヒット / 1=該当なし / 2 以上=エラー。**終了ステータスを見ずに `wc -l` へ流すと
        # 計数失敗も 0 になる**（`wc` は上流が失敗しても数値を出す）ため、`?` の縮退が死ぬ
        [ "$rc" -le 1 ] && n=$(printf '%s\n' "$out" | grep -vxF -- "$f" | grep -c .)
      fi
      printf 'shared-module\t%s (importers: %s)\n' "$f" "$n"
    done
printf '%s\n' "$CLASSIFIED" | awk -F'\t' '$1=="core" {print $4}' | while read -r f; do
  # **パスは repo ルート相対**なので `$WT` を前置する。cwd 相対で見ると、
  # リポジトリルート以外から起動した場合（self-review は worktree に入らず cwd が
  # セッション起動 dir のまま）に全ファイルが「存在しない」に倒れ、シグナルが黙って消える。
  # `-f` を先に見る。レビュー対象が `evil.js -> /dev/zero` のような symlink を含むと、
  # 後置きでは wc が EOF に到達せずハングする
  [ -f "$WT/$f" ] || continue
  n=$(wc -l < "$WT/$f" 2>/dev/null | tr -d ' ')
  [ "${n:-0}" -gt 500 ] && printf 'large-file\t%s (%s lines)\n' "$f" "$n"
done | head -10
return 0
}
emit_signals "##"

echo "## decision-docs"
# design-review に渡す決定系 doc（GitHub issue #334 / 起動の閾値と 2 件の上限は `design-review-guide.md`）。
# `## delta` の中には出さない（対象は diff 全体の決定系 doc）。
# design-doc が有効かは正本の複製（`plugin-enabled.sh`）で判定する。project はレビュー対象の作業ツリーに固定する
# （継承した CLAUDE_PROJECT_DIR を使わせない — review の worktree や、Stop hook から走る回では別の repo を指す）
DD=$(cd "$WT" && CLAUDE_PROJECT_DIR="$WT" bash "$HERE/plugin-enabled.sh" design-doc 2>/dev/null) || DD=0
echo "design_doc=${DD:-0}"
DECISION_DOCS=$(decision_docs)
# 下の一覧は 10 件で切る。guide が「ほか N 件」を数えられるように総数を出す
echo "decision_docs_total=$(printf '%s\n' "$DECISION_DOCS" | grep -c . || true)"
if [ -n "$DECISION_DOCS" ]; then printf '%s\n' "$DECISION_DOCS" | head -10; fi

echo "## agents-md"
if [ -n "$AGENTS_MD" ]; then printf '%s\n' "$AGENTS_MD"; fi
if [ -n "$RULES_MD" ]; then printf '%s\n' "$RULES_MD"; fi
# `## agents-md` は reviewer が Read するパスの一覧なので、理由は別の節で出す（GitHub issue #756）
if [ -n "$RULES_UNREADABLE" ]; then
  echo "## rules-unreadable"
  printf '%s\n' "$RULES_UNREADABLE"
fi

echo "## rule-docs"
# AGENTS.md / CLAUDE.md が指す規約の文書の候補（GitHub issue #774 / 読み方は `rule-docs-guide.md`）。
# 0 件と失敗を分けるため、節は毎回出す。`## delta` は AGENTS_MD を上書きするので、その前に置く
if RULE_DOCS=$({ printf '%s\n' "$AGENTS_MD"; printf '%s\n' "$CLASSIFIED" | with_kinds | cut -f6 | sed "s/^/$(printf '\t')/"
                  # with_kinds は rename を移動先だけにする。規約を dir の外へ移した変更を拾うため、移動元も渡す
                  sed -n "s/^rename from /$(printf '\t')/p" "$OUT"; } \
    | python3 "$HERE/lib/rule_links.py" links "$WT" --active-rules "$RULES_MD" 2>&1); then
  echo "rule_docs=ok"
  printf '%s\n' "$RULE_DOCS"
else
  REASON=$(printf '%s\n' "$RULE_DOCS" | tail -n 1 | tr -d '\000-\037' | cut -c1-200)
  # cut は 200 バイトで切るので、割れた末尾の文字を iconv で落とす
  if command -v iconv >/dev/null 2>&1; then
    REASON=$(printf '%s' "$REASON" | iconv -c -f UTF-8 -t UTF-8 2>/dev/null)
  fi
  printf 'rule_docs=failed\t%s\n' "$REASON"
fi

echo "## host-deps"
# 子 agent は `isolation: "worktree"` の worktree に入るため、gitignore 対象の依存
# （node_modules / vendor / .venv 等）がそこに存在しない。**ディスク上にある事実を
# agent が「検証不能」と誤申告し、wave を 1 本まるごと回収に費やす**のを防ぐため、
# メインリポジトリの絶対パスを digest に載せてプロンプトへ注入させる（GitHub issue #113）。
#
# 導出は lib/review-paths.sh の `review_main_root` が正本（式をここに複製しない）。
# **導出できないときは行ごと出さない。** `pwd` に倒すと worktree 側のパスが
# 「メインリポジトリ」を名乗って agent プロンプトへ入り、#113 の失敗が無シグナルで
# 再発する（誤値を注入するより注入しないほうが安全側）。
if MAIN_ROOT=$(review_main_root); then
  printf 'main-root\t%s\n' "$MAIN_ROOT"
  # **symlink は列挙しない**（CWE-59）。対象名はすべて gitignore 慣例名なので
  # 同名の symlink がコミットされていても気づかれにくく、`[ -d ]` は解決先を見るため
  # リポジトリ外を「読んでよい依存 dir」として広告してしまう。実体が MAIN_ROOT 配下に
  # 収まることまで確認する。
  for d in node_modules vendor .venv venv .yarn; do
    p="$MAIN_ROOT/$d"
    [ -d "$p" ] || continue
    [ -L "$p" ] && continue
    rp=$(cd "$p" 2>/dev/null && pwd -P) || continue
    case "$rp/" in "$MAIN_ROOT"/*) printf 'dep-dir\t%s\n' "$p" ;; esac
  done
else
  echo "WARN: メイン作業ツリーを導出できないため main-root を出力しない（依存の読み取り先は agent に渡らない）" >&2
fi
# **lockfile が変更に含まれていれば、メイン側の依存は PR 後の状態と一致しない。**
# agent が confidence を下げる判断をできるよう機械的に出す（LLM に lockfile 判定をさせない）。
printf '%s\n' "$CLASSIFIED" | cut -f4 \
  | grep -E '(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|Gemfile\.lock|poetry\.lock|go\.sum|Cargo\.lock|composer\.lock)$' \
  | sed 's/^/lockfile-changed\t/' | head -5

echo "## issue-ids"
# Issue ID は大文字限定（`[A-Z]+-[0-9]+`）で抽出する（GitHub issue #107）。
# Linear の Issue ID は慣例的に大文字（例: ENG-123）。ignore-case にすると
# `utf-8` / `sha-1` / `base-64` / `ipv6-1` のような語がブランチ名・ref から誤マッチし、
# triage digest に無関係な「Issue ID」が載る。小文字 ID を使う backend を追加するときは
# ここを見直す（その場合も誤マッチ増を避けるため prefix を絞る等の対策を伴わせる）。
# 正本は lib/reviewer_plan.py の ISSUE_ID_RE（plan が Issue ファイルを探す ID）。変えるなら両方を直す —
# test_code_review_reviewer_plan.py の IssueIdRegexTest が 2 つの一致を縛る（GitHub issue #389）。
if [ -n "$PR" ]; then
  gh pr view "$PR" --json headRefName,baseRefName -q '.headRefName + " " + .baseRefName' 2>/dev/null \
    | grep -oE '[A-Z]+-[0-9]+' | sort -u
else
  git rev-parse --abbrev-ref HEAD 2>/dev/null | grep -oE '[A-Z]+-[0-9]+' | sort -u
fi

if [ "$SINCE_GIVEN" = "1" ]; then
  echo "## delta"
  echo "scope_mode=${SCOPE_MODE}"
  if [ "$SCOPE_MODE" = "delta" ]; then
    echo "since_tree=${SINCE_TREE}"
    echo "delta_file=${DELTA_OUT}"
    echo "delta_files=${DELTA_FILES}"
    echo "delta_lines=${DELTA_LINES}"
    printf '%s\n' "$DELTA_CLASSIFIED" | awk -F'\t' '
      $1=="core" { cf++; cl+=$2+$3 }
      END { printf "delta_core_files=%d\ndelta_core_lines=%d\n", cf+0, cl+0 }'
    echo "delta_size_tier=${DELTA_TIER}"
    # ここから先は内容シグナルの入力を delta に入れ替える（後ろに diff 全体の節を置かない）
    CLASSIFIED="$DELTA_CLASSIFIED"
    load_lines "$DELTA_OUT"
    AGENTS_MD=$(agents_md_list)
    emit_signals "###"
  else
    echo "fallback=${SCOPE_FALLBACK}"
  fi
fi
exit 0

#!/usr/bin/env bash
# attach-check.sh — pr-creator の Step 4.5 / 4.6 が、PR 作成時に `gh pr create --attach` で画像を添付できるかを決める。
#
# 添付しない理由（ATTACH_REASON。上から順に見て、最初に当たったもの）:
#   gh-no-attach       gh が --attach を持たない（2.99.0 で入った。GitHub.com / GHE.com のみで、GHES と
#                      GitHub App トークンは非対応）
#   no-permission      base リポジトリへの権限が WRITE / MAINTAIN / ADMIN でない（アップロードに要る。fork から
#                      upstream への PR では通常満たさない）。gh repo view が失敗した回もここ
#   public-leak-guard  guardrail-protect が有効で、base リポジトリが private と確定しない（PUBLIC / INTERNAL /
#                      取れない）。guardrail-protect の public-leak-guard は、private と確定した宛先以外への
#                      --attach を「中身を検査できない」として確認に回し、既定の設定（confirm_action: block）・
#                      auto mode・subagent では gh pr create ごと止める。添付を外せば PR は作れる（GitHub issue #573）
#
# guardrail-protect の設定（confirm_action: ask なら対話のセッションで確認を通せる）は見ない。プラグイン間の
# 依存は持てず、permission mode もここからは読めない。止まるかを見分けられないので、外す側に倒す
# （添付は PR を作った後にブラウザから足せるが、止まると PR 自体ができない）。
#
# 使い方:
#   attach-check.sh      # pr-creator と同じ cwd で呼ぶ（gh repo view の base リポジトリを cwd で決める）
#
# 出力（KEY=VALUE を 1 行ずつ）:
#   ATTACH_OK=1|0
#   ATTACH_REASON=gh-no-attach|no-permission|public-leak-guard（ATTACH_OK=1 なら空）
#   VISIBILITY=PUBLIC|PRIVATE|INTERNAL|unknown（gh-no-attach の回は問い合わせないので unknown）
#
# exit: 常に 0（判定できないものは添付しない側に倒す）

set -uo pipefail

here="$(cd "$(dirname "$0")" && pwd)"

emit() {
  echo "ATTACH_OK=$1"
  echo "ATTACH_REASON=$2"
  echo "VISIBILITY=$3"
  exit 0
}

# help を変数に受けてから探す。`gh … | grep -q` は pipefail の下で、grep が先に抜けて gh が SIGPIPE で
# 終わると非ゼロになり、--attach を持つ gh を「持たない」と取り違える
help="$(gh pr create --help 2>/dev/null)" || help=""
if ! grep -q -- '--attach' <<<"$help"; then
  emit 0 gh-no-attach unknown
fi

info="$(gh repo view --json viewerPermission,visibility -q '.viewerPermission + " " + .visibility' 2>/dev/null)" || info=""
perm="${info%% *}"
vis="${info#* }"
case "$vis" in
  PUBLIC|PRIVATE|INTERNAL) ;;
  *) vis=unknown ;;
esac

case "$perm" in
  WRITE|MAINTAIN|ADMIN) ;;
  *) emit 0 no-permission "$vis" ;;
esac

if [ "$vis" != PRIVATE ] && [ "$(bash "${here}/plugin-enabled.sh" guardrail-protect)" = 1 ]; then
  emit 0 public-leak-guard "$vis"
fi

emit 1 "" "$vis"

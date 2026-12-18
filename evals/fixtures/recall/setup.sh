#!/usr/bin/env bash
# recall fixture の検証用 temp git repo を構築する
#
# Usage:
#   ./setup.sh <fixture-id> [target-dir]
#   ./setup.sh 01-value-flow-insert /tmp/recall-01
#
# 動作:
#   1. target-dir に git repo を作成
#   2. base/ を commit（レビュー対象外のベースライン）
#   3. changed/ を working tree に上書き（未コミット diff = self-review の対象）
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FIXTURE_ID="${1:?usage: setup.sh <fixture-id> [target-dir]}"
FIXTURE_DIR="${SCRIPT_DIR}/${FIXTURE_ID}"
TARGET="${2:-$(mktemp -d "${TMPDIR:-/tmp}/recall-${FIXTURE_ID}.XXXX")}"

[ -d "${FIXTURE_DIR}/base" ] || { echo "fixture not found: ${FIXTURE_DIR}/base" >&2; exit 1; }

mkdir -p "${TARGET}"
if [ -d "${TARGET}/.git" ]; then
  echo "target already initialized: ${TARGET}" >&2
  exit 1
fi

# 1-2. base を commit
git -C "${TARGET}" init -q -b main
cp -R "${FIXTURE_DIR}/base/." "${TARGET}/"
git -C "${TARGET}" add -A
git -C "${TARGET}" -c user.name=fixture -c user.email=fixture@example.com \
  commit -q -m "base: ${FIXTURE_ID}"

# 3. changed を working tree に上書き（未コミットのまま残す）
cp -R "${FIXTURE_DIR}/changed/." "${TARGET}/"

echo "== fixture repo ready: ${TARGET}"
echo
echo "== working tree diff (self-review の対象) =="
git -C "${TARGET}" add -N . # untracked も diff に含める
git -C "${TARGET}" diff --stat
echo

echo "== 次のステップ =="
echo "  cd ${TARGET} && claude -p \"/code-review:self-review\" --permission-mode auto --output-format json"
echo "  （plan mode ではレビューを始めずに止まる。Step 7 が直すので 1 回ごとに作り直す。手順は README の「1 fixture の実行」）"
echo "  （名前空間なしの /self-review や自然文は別の self-review に解決されうる。README の注意を参照）"
echo "  期待値は evals/fixtures/recall/expected.yaml の ${FIXTURE_ID} を参照"

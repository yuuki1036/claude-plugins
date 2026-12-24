// 自動テストの検出（hooks/test-run-lib.ts）のテスト。`claude plugin test` で走る
//
// 走らせていないテストを「実施」、合否の分からないテストを「pass」と帯に出すのが壊れ方なので、
// 読まない側・unknown に倒す側を厚く見る（GitHub issue #685）
import { expect, test } from 'claude-code/testing'

import { detectTestRun, isCdFailed } from '../hooks/test-run-lib'
import type { Outcome } from '../hooks/test-run-lib'

const ROOT = '/w/repo'
const seen = (command: string, outcome: Outcome = 'ok') => {
  const r = detectTestRun(command, ROOT, '', outcome)
  return r === null ? null : `${r.result}: ${[...new Set(r.runs.map(x => x.tool))].join(', ')}`
}

function table(cases: [string, string | null][], outcome: Outcome = 'ok') {
  for (const [command, want] of cases) expect(seen(command, outcome), command).toBe(want)
}

test('テストの道具の名前を読む', () => {
  table([
    ['npx vitest run src/a.test.ts', 'pass: vitest'],
    ['./node_modules/.bin/jest --ci', 'pass: jest'],
    ['CI=1 NODE_ENV=test pnpm exec playwright test', 'pass: playwright'],
    ['npx cypress run', 'pass: cypress'],
    ['timeout 60 uv run pytest -q', 'pass: pytest'],
    ['python3 -m unittest discover', 'pass: unittest'],
    ['node --test', 'pass: node --test'],
    ['go test ./...', 'pass: go test'],
    ['./gradlew test', 'pass: gradlew test'],
    ['npm test', 'pass: npm test'],
    ['npm run test:unit -- --ci', 'pass: npm test:unit'],
    ['pnpm --filter web run test', 'pass: pnpm test'],
    ['python3 .claude-plugin/scripts/run-tests.py --shard 1/2', 'pass: run-tests.py'],
    ['bash "scripts/run_tests.sh"', 'pass: run_tests.sh'],
    ['python3 tests/test_a.py', 'pass: test_a.py'],
    ['claude plugin test dev-workflow', 'pass: claude plugin test'],
    ['npx vitest run && pytest && npx vitest run b', 'pass: vitest, pytest'],
    ['pnpm vitest run', 'pass: vitest'],
    ['yarn jest', 'pass: jest'],
    ['npx --no-install vitest run', 'pass: vitest'],
    ['uv run --frozen pytest', 'pass: pytest'],
    ['timeout -k 5 60 pytest', 'pass: pytest'],
    ['python3 -u -m pytest', 'pass: pytest'],
    ['mvn -q test', 'pass: mvn test'],
    ['pytest -k "a or b" tests', 'pass: pytest'],
    [`/usr/bin/python3 -m pytest ${ROOT}/tests > /tmp/out.txt 2>&1`, 'pass: pytest'],
    ['/opt/homebrew/bin/python3.12 -m pytest', 'pass: pytest'],
    ['jest --watchAll=false', 'pass: jest'],
    ['vitest run --watch=false', 'pass: vitest'],
    ['jest -w 2', 'pass: jest'],
    ["pytest -k 'a && b'", 'pass: pytest'],
    ['pytest \\\n  -q # 静かに', 'pass: pytest'],
  ])
})

test('テストを走らせていないコマンドは読まない', () => {
  table([
    ['git commit -m "fix: npm test; pytest"', null],
    ["echo 'a && vitest'", null],
    ['cat <<EOF > a.md\nnpm test\nEOF', null],
    ["cat <<'EOF' > a.md\nnpm test\nEOF", null],
    ['ls # npm test', null],
    ['cat vitest.config.ts', null],
    ['grep -rn pytest .', null],
    ['npm install vitest', null],
    ['npm run build', null],
    ['npm run test-data:seed', null],
    ['go run ./cmd', null],
    ['cargo run', null],
    ['vitest --version', null],
    ['pytest --collect-only', null],
    ['npx vitest --watch', null],
    ['vitest list', null],
    ['cargo test --no-run', null],
    ['go test -c ./x', null],
    ['go test -list . ./x', null],
    ['pytest --co', null],
    ['pytest --fixtures', null],
    ['jest --showConfig', null],
    ['make test -n', null],
    ['make -n test', null],
    ['python3 test-data-generator.py', null],
    ['python3 tests/test_utils.py', null],
    ['node scripts/test-utils.js', null],
    ['test -f a.txt', null],
    ['if npm test; then echo ok; fi', null],
    ['if [ -f a ]; then\n  npm test\nfi', null],
    ['run() {\n  npm test\n}', null],
    ['bash <<EOF\nnpm test\nEOF', null],
    ['tox -l', null],
    ['tox --notest', null],
    ['go test -n ./...', null],
    ['vitest -w', null],
    ['vitest -v', null],
    ['mocha -w', null],
    ['npx playwright test --ui', null],
    ['npm run test:watch', null],
  ])
})

test('パイプの後ろ・; の後ろ・|| では終了コードがテストのものでないので、合否を不明にする', () => {
  table([
    ['npm test | tail -5', 'unknown: npm test'],
    ['npm test 2>&1 | tail -5', 'unknown: npm test'],
    ['npm test |& tail', 'unknown: npm test'],
    ['npm test; echo done', 'unknown: npm test'],
    ['npm test\nls', 'unknown: npm test'],
    ['npm test || true', 'unknown: npm test'],
    ['vitest run | tee a && pytest', 'unknown: vitest'],
    ['npm test 2>&1', 'pass: npm test'],
    ['npm test &> out.txt', 'pass: npm test'],
    ['npm test;', 'pass: npm test'],
    ['npm test && npm run lint', 'pass: npm test'],
    ['npx vitest \\\n  run', 'pass: vitest'],
    ['npm test &&\n npm run lint', 'pass: npm test'],
    ['npm test |\n tail', 'unknown: npm test'],
    ["npm test && git commit -F - <<'EOF'\nfix: it's x\nEOF\ngit log --oneline -1", 'unknown: npm test'],
    ["npm test && git commit -F - <<'EOF'\nfix: x\nEOF", 'pass: npm test'],
    ["npm test\n# don't stop on failure\necho 'done'", 'unknown: npm test'],
    ['npm test && git commit -m "$(cat <<\'EOF\'\nit\'s x\nEOF\n)"', 'unknown: npm test'],
    ['(cd packages/a && npm test) 2>&1 | tail', 'unknown: npm test'],
    ['(cd packages/a && npm test) && ls', 'pass: npm test'],
  ])
})

test('走ったかが分からないものは読まない', () => {
  table([
    ['make build || npm test', null],
    ['npm test &', null],
    ['npm test & wait', null],
    ['exit 0; npm test', null],
    ['exec bash\nnpm test', null],
    ['npm run lint && npm test; echo "exit: $?"', null],
    ['npm run lint && cat a | npm test; echo x', null],
    ['npm run lint; npm test | tail', 'unknown: npm test'],
    ['npm test && pytest; echo x', 'unknown: npm test'],
    ['npm run lint && npm test', 'pass: npm test'],
    ['[[ -f a && -f b ]] && npm test; true', null],
    ['npm test > /dev/null 2>&1 && echo OK || echo NG', 'unknown: npm test'],
    ['npm test 2>&1 | tee /tmp/x; exit ${PIPESTATUS[0]}', 'unknown: npm test'],
    ["bash -c 'cd /w/other && npm test'", null],
    ['echo "${X:-$(npm test)}"; npm test', null],
    ['popd; npm test', null],
  ])
})

test('別のディレクトリで走らせたテストは、このブランチのものとして数えない', () => {
  table([
    ['cd packages/web && npm test', 'pass: npm test'],
    [`cd ${ROOT}/packages/web && npm test`, 'pass: npm test'],
    [`(cd "${ROOT}" && npm test)`, 'pass: npm test'],
    ['cd /w/other && npm test', null],
    ['cd /w/repo2 && npm test', null],
    [`cd ${ROOT}/.claude/worktrees/x && npm test`, null],
    ['cd ../other && npm test', null],
    ['cd a/../../b && npm test', null],
    ['cd ~/other && npm test', null],
    ['cd "$DIR" && npm test', null],
    ['cd && npm test', null],
    ['cd - && npm test', null],
    ['npm --prefix ../other test', null],
    ['pnpm -C ../other test', null],
    ['npm test && cd /w/other', 'pass: npm test'],
    ['(cd .claude/worktrees/x && npm test)', null],
    ['cd packages/$X && npm test', null],
    ['npm test --prefix ../o', null],
    ['npm test -C o', null],
    ['npm test -- -C o', 'pass: npm test'],
    ['go test -C ../o ./...', null],
    ['python3 /other/repo/run-tests.py', null],
    ['/other/repo/run-tests.sh', null],
    ['pytest /other/repo/tests', null],
    ['pytest ../o/tests', null],
    ['pytest .claude/worktrees/x/tests', null],
    ['jest --rootDir=/other', null],
    ['pytest $DIR/tests', null],
    ['pytest "$DIR/tests"', null],
    ['pytest "/other/my repo/tests"', null],
    ['OUT=$(cd /w/other && npm test)', null],
    ['echo `cd /w/other; npm test`', null],
    ['pytest $(ls tests)', null],
    ['make -C../o test', null],
    ['npx --prefix=../o vitest run', null],
  ])
})

test('失敗は、落ちたのがテストだと言えるときだけ fail にする', () => {
  table(
    [
      ['npm test', 'fail: npm test'],
      ['cd packages/web && npm test', 'fail: npm test'],
      ['ls; npm test', 'fail: npm test'],
      ['npm run build && npm test', null],
      ['set -euo pipefail\nnpm run build\nnpm test', null],
      ['exit 1; npm test', null],
      ['npm test && npm run lint', null],
      ['vitest run && pytest', null],
    ],
    'error',
  )
})

test('テストが作業ツリーを変えうるコマンドの前か後ろかを見分ける', () => {
  const cases: [string, string | undefined][] = [
    ['npm test', 'last'],
    ['npx prettier --write . && npm test', 'last'],
    ['npm test 2>&1 | tail -5', 'last'],
    ['npm test; echo done 2>&1', 'last'],
    ['npm test && npx prettier --write .', 'first'],
    ['cd packages/a && npm test && git switch main', 'first'],
    ['npm test; echo x > a.txt', 'first'],
    ['npm run gen && npm test && git commit -m x', 'middle'],
    ['npm run gen && npm test && git add . && git commit -m x && git push', 'middle'],
    ['npx vitest run && npx prettier --write . && npx playwright test', undefined],
    ['git stash && npm test && git stash pop', undefined],
    ['git stash && npm test && git stash pop && npx playwright test', undefined],
    ['cp a b && sed -i s/x/y/ a && npm test && mv b a', undefined],
    ['npx vitest run && ls && npx playwright test', 'last'],
    ['npm test && git commit -m "$(date)"', 'first'],
  ]
  for (const [command, want] of cases) expect(detectTestRun(command, ROOT, '', 'ok')?.at, command).toBe(want)
})

test('同じ道具でも、行き先か引数が違えば別の対象にする', () => {
  const key = (command: string, prefix = '') => detectTestRun(command, ROOT, prefix, 'ok')?.runs.map(r => r.key).join('|')
  expect(key('npx vitest run && ls')).toBe(key('npx vitest run'))
  expect(key('npx vitest run src/a.test.ts')).not.toBe(key('npx vitest run'))
  expect(key('cd packages/a && npm test')).not.toBe(key('cd packages/b && npm test'))
  expect(key('pytest -k "a or b"')).not.toBe(key('pytest -k "c or d"'))
  // 場所は、コマンドの中の cd でも、前の呼び出しから残った cd でも同じに読む
  expect(key('npm test', 'packages/a/')).not.toBe(key('npm test', 'packages/b/'))
  expect(key('npm test', 'packages/a/')).toBe(key('cd packages/a && npm test'))
  expect(key(`cd ${ROOT}/packages/a/ && npm test`, 'src/')).toBe(key('cd ./packages/a && npm test'))
  expect(key('npm test 2>&1 | tail -5')).toBe(key('npm test'))
})

test('grep の「該当なし」などで終わった回は、テストまで届いたと言えるものだけを不明で残す', () => {
  table(
    [
      ['npm test && grep -c x a.txt', 'unknown: npm test'],
      ['npm run lint && npm test && grep x a.txt', null],
    ],
    'unclear',
  )
})

test('cd の失敗を出力から見分ける', () => {
  for (const text of ['Exit code 1\n(eval):cd:1: no such file or directory: web', 'cd: no such file or directory: web', 'bash: line 1: cd: web: No such file or directory']) {
    expect(isCdFailed(text), text).toBe(true)
  }
  expect(isCdFailed('Exit code 1\nFAIL a.test.ts\nENOENT: no such file or directory')).toBe(false)
})

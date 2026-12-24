// dev-workflow の verify-band mod（hooks/verify-band.tsx）のテスト。`claude plugin test` で走る
//
// git とファイルは test の on が engine の代わりに答える。別ブランチの記録や古い head の記録を、今の変更の
// 「済み」として出すのが一番の壊れ方なので、出さない側・注記を足す側を厚く見る（GitHub issue #574）
import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { expect, test } from 'claude-code/testing'

import { flagState, frontmatter, parseFlag, parseVerification, sameHead, parseTestRecord, verifyParts } from '../hooks/verify-band-lib'

const ROOT = '/w/repo'
const BRANCH = 'feat/x'
const REC = `${ROOT}/.claude/verification/${BRANCH}.md`
const FLAG = `${ROOT}/.claude/.ui-verify-pending`
const HEAD = 'c'.repeat(40)
const GIT_DIR = '/w/repo/.git/worktrees/x'
const TESTS = `${GIT_DIR}/claude-test-run.json`
const TREE = 'a'.repeat(40)
const TREE2 = 'b'.repeat(40)
const SURFACES = ['terminal', 'desktop'] as const

type World = { branch: string; head: string; files: Record<string, string>; calls: string[][]; notGit: boolean; uiImpact: string; trees: string[]; bash: Record<string, unknown> }

function record(over: Record<string, string> = {}) {
  const fm: Record<string, string> = {
    shared_state_type: 'verification',
    producer: 'dev-workflow:ui-verify',
    schema_version: '2',
    last_updated: '2026-12-07T00:00:00Z',
    branch: BRANCH,
    head: HEAD,
    result: 'pass',
    checkout: 'worktree',
    dev_port: '3000',
    browser: 'browser-pane',
    signed_in_as: 'null',
    ...over,
  }
  const body = Object.entries(fm).filter(([, v]) => v !== '').map(([k, v]) => `${k}: ${v}`)
  return ['---', ...body, '---', '', '## ケース', ''].join('\n')
}

function flag(status: string, over: { branch?: string; head?: string; changedAt?: string } = {}) {
  const { branch = BRANCH, head = HEAD, changedAt } = over
  return [status, '2026-12-07T01:00:00Z', branch, head, ...(changedAt === undefined ? [] : [changedAt]), ''].join('\n')
}

function newWorld(over: Partial<World> = {}): World {
  return { branch: BRANCH, head: HEAD, files: { [REC]: record() }, calls: [], notGit: false, uiImpact: 'no', trees: [TREE], bash: {}, ...over }
}

function out(stdout: string, exitCode = 0) {
  return { exitCode, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false }
}

function stub(on: On, w: World) {
  on('session.cwd', () => ({ value: `${ROOT}/src` }))
  on('process.run', (_$, e) => {
    const a = [...e.argv]
    w.calls.push(a)
    if (a[0] === 'bash' && a[1]?.endsWith('/scripts/ui-impact.sh') && a[2] === '--ext-only') return { value: out(`UI_IMPACT=${w.uiImpact}\n`) }
    if (a[1]?.endsWith('/scripts/test-run-record.sh') && a[2] === 'tree') {
      // 呼ぶたびに次の tree を返す（最後の 1 つは返し続ける）。空文字は取れなかった回
      const tree = (w.trees.length > 1 ? w.trees.shift() : w.trees[0]) ?? ''
      return { value: tree === '' ? out('', 1) : out(`${w.branch}\n${tree}\n`) }
    }
    if (a[1]?.endsWith('/scripts/test-run-record.sh')) return { value: out('') }
    if (a[0] !== 'git' || a[1] !== '--no-optional-locks') return { value: out('', 128) }
    const cmd = a.slice(2).join(' ')
    if (cmd === 'rev-parse --show-toplevel --absolute-git-dir --abbrev-ref HEAD') return { value: w.notGit ? out('', 128) : out(`${ROOT}\n${GIT_DIR}\n${w.branch}\n`) }
    if (cmd === 'rev-parse --show-toplevel --show-prefix') return { value: w.notGit ? out('', 128) : out(`${ROOT}\nsrc/\n`) }
    if (cmd === 'rev-parse -q --verify HEAD') return { value: out(`${w.head}\n`) }
    return { value: out(`unexpected: ${cmd}`, 2) }
  })
  on('fs.read', (_$, e) => {
    const t = w.files[e.path]
    return t === undefined ? { deny: `ENOENT ${e.path}` } : { value: t }
  })
  on('tool.call', () => ({ result: { stdout: '', stderr: '', interrupted: false }, text: '', ...w.bash }) as never)
  on('turn.complete', () => ({ text: '' }))
  on('prompt.submit', (_$, e) => ({ text: e.text }))
  on('ui.render', { component: 'AbovePrompt' }, () => ({ type: 'Text', props: {}, children: ['BELOW'] }) as never)
}

async function mainTurn($: Engine) {
  await $.turn.complete({ turnId: 't', answer: '', durationMs: 1, isAborted: false, reason: 'answer' })
}

async function band($: Engine, surface: (typeof SURFACES)[number] = 'terminal') {
  const ui = await $.ui.mount({ plugin: 'dev-workflow', surface, component: 'AbovePrompt', props: { hasSurvey: false, isWorking: false, maxRows: 10 } as never })
  const line = (await ui.find({ type: 'Text', text: /^動作確認:/ }))?.text
  const below = (await ui.find({ type: 'Text', text: 'BELOW' }))?.text
  return { ui, line, below }
}

async function lineAfterTurn($: Engine) {
  await mainTurn($)
  const b = await band($)
  await b.ui.unmount()
  return b.line
}

test('このブランチの記録があれば、合否と環境を出し、下の帯も残す', async ($, on) => {
  stub(on, newWorld())
  await mainTurn($)
  for (const s of SURFACES) {
    const b = await band($, s)
    expect(b.line).toBe('動作確認: ✓ 画面 pass（browser-pane · port 3000 · worktree）')
    expect(b.below).toBe('BELOW')
    await b.ui.unmount()
  }
})

test('記録の後にコミットが進んだら・UI の変更が未確認なら、そう添える', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  w.files[REC] = record({ head: HEAD.slice(0, 7), result: 'fail', signed_in_as: 'dev-user' })
  expect(await lineAfterTurn($)).toBe('動作確認: ✗ 画面 fail（browser-pane · port 3000 · worktree · dev-user）')
  w.head = 'd'.repeat(40)
  w.files[FLAG] = flag('unverified')
  expect(await lineAfterTurn($)).toBe('動作確認: ✗ 画面 fail（UI の変更が未確認 · その後にコミットあり · browser-pane · port 3000 · worktree · dev-user）')
  // head が hash でない記録は比べない
  w.files[REC] = record({ head: 'HEAD', result: 'fail', signed_in_as: 'dev-user' })
  expect(await lineAfterTurn($)).toBe('動作確認: ✗ 画面 fail（UI の変更が未確認 · browser-pane · port 3000 · worktree · dev-user）')
})

test('result の無い古い記録は合否を出さない', async ($, on) => {
  const w = newWorld()
  w.files[REC] = record({ result: '' })
  stub(on, w)
  expect(await lineAfterTurn($)).toBe('動作確認: • 画面 済み（browser-pane · port 3000 · worktree）')
})

test('記録が無く印だけなら「済み」と言い切らず、記録が無いことと後の変更を出す', async ($, on) => {
  const w = newWorld({ files: {} })
  stub(on, w)
  const old = 'd'.repeat(40)
  const changedAt = '2026-12-07T02:00:00Z'
  const cases: [string, string][] = [
    [flag('unverified'), '動作確認: ○ 画面 未'],
    [flag('verified-snap'), '動作確認: • 画面 snap を実施（記録なし）'],
    [flag('verified-local'), '動作確認: • 画面 目視したと申告（記録なし）'],
    [flag('verified-snap', { head: '' }), '動作確認: • 画面 snap を実施（記録なし · その後にコミットあり）'],
    [flag('verified-snap', { changedAt }), '動作確認: ⚠ 画面 snap を実施（記録なし · その後に UI の変更あり）'],
    [flag('verified-snap', { head: old }), '動作確認: • 画面 snap を実施（記録なし · その後にコミットあり）'],
    [flag('verified-local', { head: old, changedAt }), '動作確認: ⚠ 画面 目視したと申告（記録なし · その後に UI の変更あり · その後にコミットあり）'],
  ]
  for (const [text, want] of cases) {
    w.files = { [FLAG]: text }
    expect(await lineAfterTurn($), text).toBe(want)
  }
})

test('別のブランチの印と、ブランチの無い古い印は「未」にする（GitHub issue #685）', async ($, on) => {
  const w = newWorld({ files: {} })
  stub(on, w)
  const stale = [
    flag('verified-snap', { branch: 'feat/old' }),
    flag('verified-local', { branch: 'feat/old' }),
    flag('unverified', { branch: 'feat/old' }),
    'verified-snap\n2026-09-01T00:00:00Z\n',
    'verified-local',
    'unverified\n2026-09-01T00:00:00Z\n',
    'maybe\n',
  ]
  for (const text of stale) {
    w.files = { [FLAG]: text }
    expect(await lineAfterTurn($), text).toBe('動作確認: ○ 画面 未')
  }
})

test('このブランチの記録があり、未コミットの UI の変更が無ければ、別のブランチの印は無視し、このブランチの印の変更は添える', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  const pass = '動作確認: ✓ 画面 pass（browser-pane · port 3000 · worktree）'
  const unverified = '動作確認: ⚠ 画面 pass（UI の変更が未確認 · browser-pane · port 3000 · worktree）'
  const cases: [string, string][] = [
    [flag('unverified', { branch: 'feat/old' }), pass],
    [flag('verified-snap', { branch: 'feat/old', changedAt: 't' }), pass],
    [flag('verified-snap'), pass],
    [flag('verified-snap', { changedAt: 't' }), unverified],
    [flag('unverified'), unverified],
  ]
  for (const [text, want] of cases) {
    w.files[FLAG] = text
    expect(await lineAfterTurn($), text).toBe(want)
  }
})

test('記録も flag も無い・別ブランチの記録・detached HEAD・git の外では出さない', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  const cases: [string, () => void][] = [
    ['何も無い', () => { w.files = {} }],
    ['別ブランチの記録', () => { w.files = { [REC]: record({ branch: 'feat/old' }) } }],
    ['shared_state_type 違い', () => { w.files = { [REC]: record({ shared_state_type: 'session' }) } }],
    ['detached HEAD', () => { w.branch = 'HEAD' }],
    ['git の外', () => { w.notGit = true }],
  ]
  for (const [name, setup] of cases) {
    Object.assign(w, newWorld())
    setup()
    await mainTurn($)
    const b = await band($)
    expect(b.line, name).toBeUndefined()
    expect(b.below, name).toBe('BELOW')
    await b.ui.unmount()
  }
})

test('別のブランチで編集した UI をコミットせずに持ち込んだら、記録があっても未確認と添える', async ($, on) => {
  const w = newWorld({ uiImpact: 'yes' })
  stub(on, w)
  const pass = '動作確認: ✓ 画面 pass（browser-pane · port 3000 · worktree）'
  const unverified = '動作確認: ⚠ 画面 pass（UI の変更が未確認 · browser-pane · port 3000 · worktree）'
  const cases: [string, string][] = [
    [flag('unverified', { branch: 'feat/old' }), unverified],
    [flag('verified-snap', { branch: 'feat/old', changedAt: 't' }), unverified],
    [flag('verified-snap', { branch: 'feat/old' }), unverified],
    [flag('verified-snap'), pass],
  ]
  for (const [text, want] of cases) {
    w.files[FLAG] = text
    expect(await lineAfterTurn($), text).toBe(want)
  }
})

test('持ち込んだ UI の変更を判定できない回は、未確認に倒す', async ($, on) => {
  const w = newWorld({ uiImpact: 'unknown' })
  w.files[FLAG] = flag('unverified', { branch: 'feat/old' })
  stub(on, w)
  expect(await lineAfterTurn($)).toBe('動作確認: ⚠ 画面 pass（UI の変更が未確認 · browser-pane · port 3000 · worktree）')
})

test('読み直すのは main のターンの終わりで、subagent のターンと prompt.submit では git を叩かない', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  await $.prompt.submit({ text: 'hi' } as never)
  await $.turn.complete({ turnId: 't', answer: '', durationMs: 1, isAborted: false, reason: 'answer', agentId: 'sub-1' })
  expect(w.calls).toEqual([])
  await mainTurn($)
  expect(w.calls.length).toBe(2)
})

test('隠すと消え、記録か flag が変わるとまた出る', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  await mainTurn($)
  const b = await band($)
  await b.ui.press({ key: 'hide-verify-band' })
  await b.ui.unmount()
  expect(await lineAfterTurn($)).toBeUndefined()
  w.files[FLAG] = flag('unverified')
  expect(await lineAfterTurn($)).toBe('動作確認: ⚠ 画面 pass（UI の変更が未確認 · browser-pane · port 3000 · worktree）')
})

test('隠した「未」は、別のブランチへ移るか印を書き直すとまた出る', async ($, on) => {
  const old = flag('verified-snap', { branch: 'feat/old' })
  const w = newWorld({ files: { [FLAG]: old } })
  stub(on, w)
  const hide = async () => {
    const b = await band($)
    await b.ui.press({ key: 'hide-verify-band' })
    await b.ui.unmount()
    expect(await lineAfterTurn($)).toBeUndefined()
  }
  await mainTurn($)
  await hide()
  w.branch = 'feat/z'
  expect(await lineAfterTurn($)).toBe('動作確認: ○ 画面 未')
  await hide()
  w.files[FLAG] = old.replace('T01:', 'T02:')
  expect(await lineAfterTurn($)).toBe('動作確認: ○ 画面 未')
})

test('書き手と同じ cwd の .claude/ を先に見て、無ければ toplevel を見る', async ($, on) => {
  const sub = `${ROOT}/src`
  const w = newWorld({ files: { [`${sub}/.claude/verification/${BRANCH}.md`]: record({ browser: 'chrome-devtools' }), [REC]: record() } })
  stub(on, w)
  expect(await lineAfterTurn($)).toBe('動作確認: ✓ 画面 pass（chrome-devtools · port 3000 · worktree）')
  w.files = { [FLAG]: 'unverified\n' }
  expect(await lineAfterTurn($)).toBe('動作確認: ○ 画面 未')
  // cwd に別のブランチの印が残っていても、toplevel にある今のブランチの記録・印を読む
  const stale = { [`${sub}/.claude/.ui-verify-pending`]: flag('verified-snap', { branch: 'feat/old' }) }
  w.files = { ...stale, [REC]: record() }
  expect(await lineAfterTurn($)).toBe('動作確認: ✓ 画面 pass（browser-pane · port 3000 · worktree）')
  // toplevel に今のブランチの印があっても、cwd の別のブランチの印から持ち込んだ変更を拾う
  w.uiImpact = 'yes'
  w.files = { ...stale, [REC]: record(), [FLAG]: flag('verified-snap') }
  expect(await lineAfterTurn($)).toBe('動作確認: ⚠ 画面 pass（UI の変更が未確認 · browser-pane · port 3000 · worktree）')
  // cwd に今のブランチの印だけがあっても、toplevel の記録を「記録なし」と言わない
  w.files = { [`${sub}/.claude/.ui-verify-pending`]: flag('verified-snap'), [REC]: record() }
  expect(await lineAfterTurn($)).toBe('動作確認: ✓ 画面 pass（browser-pane · port 3000 · worktree）')
  w.files = { ...stale, [FLAG]: flag('verified-local') }
  expect(await lineAfterTurn($)).toBe('動作確認: • 画面 目視したと申告（記録なし）')
  w.files = stale
  expect(await lineAfterTurn($)).toBe('動作確認: ○ 画面 未')
})

test('記録の値の制御文字は落とし、長い値は切る', async ($, on) => {
  const w = newWorld()
  w.files[REC] = record({ browser: 'chrome\u001b]52;c;eA==\u0007', checkout: 'main\u009d52;c;eA==\u009c', signed_in_as: 'u'.repeat(200) })
  stub(on, w)
  expect(await lineAfterTurn($)).toBe(`動作確認: ✓ 画面 pass（chrome]52;c;eA== · port 3000 · main52;c;eA== · ${'u'.repeat(80)}）`)
})

function tests(runs: unknown, over: Record<string, unknown> = {}) {
  return JSON.stringify({ schema: 1, branch: BRANCH, tree: TREE, at: '2026-12-07T01:00:00Z', runs, ...over })
}

test('自動テストだけの確認を、画面の確認と分けて出す（GitHub issue #685）', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  const vitest = [{ tool: 'vitest', result: 'pass' }]
  const cases: [string, Record<string, string>, string, string][] = [
    ['画面の記録が無い', { [TESTS]: tests(vitest) }, TREE, '動作確認: ✓ 自動テスト pass（vitest）'],
    ['UI を変えたのに画面は未確認', { [TESTS]: tests(vitest), [FLAG]: flag('unverified') }, TREE, '動作確認: ○ 画面 未 · ✓ 自動テスト pass（vitest）'],
    ['別のブランチの印', { [TESTS]: tests(vitest), [FLAG]: flag('verified-snap', { branch: 'feat/old' }) }, TREE, '動作確認: ○ 画面 未 · ✓ 自動テスト pass（vitest）'],
    ['両方', { [TESTS]: tests(vitest), [REC]: record() }, TREE, '動作確認: ✓ 画面 pass（browser-pane · port 3000 · worktree） · ✓ 自動テスト pass（vitest）'],
    ['後に変更', { [TESTS]: tests(vitest) }, TREE2, '動作確認: ⚠ 自動テスト pass（変更後は未実施 · vitest）'],
    ['比べられない', { [TESTS]: tests(vitest) }, '', '動作確認: ⚠ 自動テスト pass（照合できない · vitest）'],
    ['合否が分からない', { [TESTS]: tests([...vitest, { tool: 'pytest', result: 'unknown' }]) }, TREE, '動作確認: • 自動テスト 実施（合否は不明 · vitest · pytest）'],
    ['合否が分からず後に変更', { [TESTS]: tests([{ tool: 'pytest', result: 'unknown' }]) }, TREE2, '動作確認: ⚠ 自動テスト 実施（合否は不明 · 変更後は未実施 · pytest）'],
    ['同じ道具を別の対象で走らせた', { [TESTS]: tests([{ tool: 'vitest', target: 'a', result: 'fail' }, { tool: 'vitest', target: 'b', result: 'fail' }, { tool: 'vitest', target: 'c', result: 'pass' }]) }, TREE, '動作確認: ✗ 自動テスト fail（vitest）'],
    ['失敗が 1 つでもある', { [TESTS]: tests([...vitest, { tool: 'pytest', result: 'fail' }]) }, TREE, '動作確認: ✗ 自動テスト fail（pytest）'],
  ]
  for (const [name, files, tree, want] of cases) {
    Object.assign(w, { files, trees: [tree] })
    expect(await lineAfterTurn($), name).toBe(want)
  }
})

test('別のブランチ・読めない自動テストの記録は出さない', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  const run = [{ tool: 'vitest', result: 'pass' }]
  for (const text of [tests(run, { branch: 'feat/old' }), tests(run, { schema: 2 }), tests(run, { tree: 'zz' }), tests([]), tests('x'), tests([null, { tool: 1 }]), '{x', 'null']) {
    w.files = { [TESTS]: text }
    expect(await lineAfterTurn($), text).toBeUndefined()
  }
  expect(parseTestRecord(tests([{ tool: `v\u001b${'x'.repeat(60)}`, result: 'pass' }]), BRANCH)?.runs[0]?.tool).toBe(`v${'x'.repeat(39)}`)
})

test('main の Bash がテストを走らせたら記録し、終わったと言えない回・subagent・テスト以外では記録しない', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  const recorded = async (input: Record<string, unknown>, bash: Record<string, unknown> = {}) => {
    Object.assign(w, { calls: [], bash })
    await $.tool.call({ tool: 'Bash', ...input } as never)
    return w.calls.find(c => c[1]?.endsWith('/scripts/test-run-record.sh') && c[2] === 'record')?.slice(3)
  }
  const command = 'npx vitest run'
  const target = `src\n${command}`
  const failed = (text: string) => ({ isError: true, result: text, text })
  expect(await recorded({ command })).toEqual([BRANCH, TREE, 'pass', 'vitest', target])
  expect(await recorded({ command }, failed('Exit code 1\nFAIL a.test.ts'))).toEqual([BRANCH, TREE, 'fail', 'vitest', target])
  expect(await recorded({ command }, failed('Command timed out after 2m'))).toBeUndefined()
  expect(await recorded({ command }, failed('Exit code 125'))).toEqual([BRANCH, TREE, 'fail', 'vitest', target])
  for (const code of [5, 124, 126, 127, 143]) expect(await recorded({ command }, failed(`Exit code ${code}`)), String(code)).toBeUndefined()
  expect(await recorded({ command, run_in_background: true })).toBeUndefined()
  expect(await recorded({ command }, { result: { stdout: '', stderr: '', interrupted: true } })).toBeUndefined()
  expect(await recorded({ command }, { result: { stdout: '', stderr: '', interrupted: false, backgroundTaskId: 'b1' } })).toBeUndefined()
  const masked = { result: { stdout: '', stderr: '', interrupted: false, returnCodeInterpretation: 'No matches found' } }
  expect(await recorded({ command: `${command} && grep -c x a.txt` }, masked)).toEqual([BRANCH, TREE, 'unknown', 'vitest', target])
  expect(await recorded({ command: `cd web && ${command}` }, failed('Exit code 1\n(eval):cd:1: no such file or directory: web'))).toBeUndefined()
  expect(await recorded({ command: 'ls' })).toBeUndefined()
  expect(w.calls).toEqual([])
  expect(await recorded({ command, agentId: 'sub-1' })).toBeUndefined()
  w.notGit = true
  expect(await recorded({ command })).toBeUndefined()
})

test('テストの前後で作業ツリーが変わる回は、テストした中身の tree を記録する', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  const treeOf = async (command: string, trees: string[]) => {
    Object.assign(w, { calls: [], trees })
    await $.tool.call({ tool: 'Bash', command } as never)
    return w.calls.find(c => c[2] === 'record')?.[4]
  }
  expect(await treeOf('npx vitest run && npx prettier --write .', [TREE, TREE2])).toBe(TREE)
  expect(await treeOf('npx prettier --write . && npx vitest run', [TREE2])).toBe(TREE2)
  expect(await treeOf('npm run gen && npx vitest run && git commit -m x', [TREE, TREE2])).toBeUndefined()
  expect(await treeOf('npm run gen && npx vitest run && git commit -m x', [TREE])).toBe(TREE)
  expect(await treeOf('npx vitest run', [''])).toBeUndefined()
})

test('ほかの帯と 1 行に並べてよい目印を、行の一番外に付ける', async ($, on) => {
  stub(on, newWorld())
  await mainTurn($)
  const b = await band($)
  expect((await b.ui.find({ key: 'status-line' }))?.type).toBe('Box')
  await b.ui.unmount()
})

test('frontmatter / parseVerification / parseFlag / sameHead / verifyParts', () => {
  expect(frontmatter('---\nresult: "pass" # 注釈\n---\n')).toEqual({ result: 'pass' })
  expect(frontmatter('result: pass\n')).toEqual({})
  expect(parseVerification(record({ result: 'ok' }), BRANCH)?.result).toBe('')
  expect(parseVerification(record(), 'feat/y')).toBeNull()
  expect(parseFlag(' verified-snap \r\nt\r\nfeat/x\r\nabc\r\n')).toEqual({ status: 'verified-snap', at: 't', branch: 'feat/x', head: 'abc', changedAt: '' })
  expect(parseFlag('maybe').status).toBe('unverified')
  expect(flagState({ status: 'verified-snap', branch: '' }, '')).toBe('verified-snap')
  expect(flagState({ status: 'verified-snap', branch: 'a' }, 'b')).toBe('other-branch')
  expect([sameHead('cccccc', HEAD), sameHead('ccccccc', HEAD), sameHead(HEAD.toUpperCase(), HEAD), sameHead('HEAD', HEAD)]).toEqual([false, true, true, false])
  expect(verifyParts({ record: null, flag: '', isCommittedAfter: false, isUiChangedAfter: false, tests: null, key: '' })).toEqual([])
})

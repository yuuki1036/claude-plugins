// dev-workflow の verify-band mod（hooks/verify-band.tsx）のテスト。`claude plugin test` で走る
//
// git とファイルは test の on が engine の代わりに答える。別ブランチの記録や古い head の記録を、今の変更の
// 「済み」として出すのが一番の壊れ方なので、出さない側・注記を足す側を厚く見る（GitHub issue #574）
import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { expect, test } from 'claude-code/testing'

import { frontmatter, parseFlag, parseVerification, sameHead, verifyLine } from '../hooks/verify-band-lib'

const ROOT = '/w/repo'
const BRANCH = 'feat/x'
const REC = `${ROOT}/.claude/verification/${BRANCH}.md`
const FLAG = `${ROOT}/.claude/.ui-verify-pending`
const HEAD = 'c'.repeat(40)
const SURFACES = ['terminal', 'desktop'] as const

type World = { branch: string; head: string; files: Record<string, string>; calls: string[][]; notGit: boolean }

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

function newWorld(over: Partial<World> = {}): World {
  return { branch: BRANCH, head: HEAD, files: { [REC]: record() }, calls: [], notGit: false, ...over }
}

function out(stdout: string, exitCode = 0) {
  return { exitCode, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false }
}

function stub(on: On, w: World) {
  on('session.cwd', () => ({ value: `${ROOT}/src` }))
  on('process.run', (_$, e) => {
    const a = [...e.argv]
    w.calls.push(a)
    if (a[0] !== 'git' || a[1] !== '--no-optional-locks') return { value: out('', 128) }
    const cmd = a.slice(2).join(' ')
    if (cmd === 'rev-parse --show-toplevel --abbrev-ref HEAD') return { value: w.notGit ? out('', 128) : out(`${ROOT}\n${w.branch}\n`) }
    if (cmd === 'rev-parse -q --verify HEAD') return { value: out(`${w.head}\n`) }
    return { value: out(`unexpected: ${cmd}`, 2) }
  })
  on('fs.read', (_$, e) => {
    const t = w.files[e.path]
    return t === undefined ? { deny: `ENOENT ${e.path}` } : { value: t }
  })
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
    expect(b.line).toBe('動作確認: 済み pass · browser-pane · port 3000 · worktree')
    expect(b.below).toBe('BELOW')
    await b.ui.unmount()
  }
})

test('記録の後にコミットが進んだら・UI の変更が未確認なら、そう添える', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  w.files[REC] = record({ head: HEAD.slice(0, 7), result: 'fail', signed_in_as: 'dev-user' })
  expect(await lineAfterTurn($)).toBe('動作確認: 済み fail · browser-pane · port 3000 · worktree · dev-user')
  w.head = 'd'.repeat(40)
  w.files[FLAG] = 'unverified\n2026-12-07T01:00:00Z\n'
  expect(await lineAfterTurn($)).toBe('動作確認: 済み fail（その後にコミットあり） · browser-pane · port 3000 · worktree · dev-user · UI の変更が未確認')
  // head が hash でない記録は比べない
  w.files[REC] = record({ head: 'HEAD', result: 'fail', signed_in_as: 'dev-user' })
  expect(await lineAfterTurn($)).toBe('動作確認: 済み fail · browser-pane · port 3000 · worktree · dev-user · UI の変更が未確認')
})

test('result の無い古い記録は合否を出さない', async ($, on) => {
  const w = newWorld()
  w.files[REC] = record({ result: '' })
  stub(on, w)
  expect(await lineAfterTurn($)).toBe('動作確認: 済み · browser-pane · port 3000 · worktree')
})

test('記録が無ければ pending flag だけを出す（未 / snap で済み / 目視で済み）', async ($, on) => {
  const w = newWorld({ files: {} })
  stub(on, w)
  const cases: [string, string][] = [
    ['unverified\n2026-12-07T00:00:00Z\n', '動作確認: 未'],
    ['verified-snap\n', '動作確認: snap で済み'],
    ['verified-local', '動作確認: 目視で済み'],
  ]
  for (const [flag, want] of cases) {
    w.files = { [FLAG]: flag }
    expect(await lineAfterTurn($), flag).toBe(want)
  }
})

test('記録も flag も無い・別ブランチの記録・知らない flag・detached HEAD・git の外では出さない', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  const cases: [string, () => void][] = [
    ['何も無い', () => { w.files = {} }],
    ['別ブランチの記録', () => { w.files = { [REC]: record({ branch: 'feat/old' }) } }],
    ['shared_state_type 違い', () => { w.files = { [REC]: record({ shared_state_type: 'session' }) } }],
    ['知らない flag', () => { w.files = { [FLAG]: 'maybe\n' } }],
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
  w.files[FLAG] = 'unverified\n'
  expect(await lineAfterTurn($)).toBe('動作確認: 済み pass · browser-pane · port 3000 · worktree · UI の変更が未確認')
})

test('書き手と同じ cwd の .claude/ を先に見て、無ければ toplevel を見る', async ($, on) => {
  const sub = `${ROOT}/src`
  const w = newWorld({ files: { [`${sub}/.claude/verification/${BRANCH}.md`]: record({ browser: 'chrome-devtools' }), [REC]: record() } })
  stub(on, w)
  expect(await lineAfterTurn($)).toBe('動作確認: 済み pass · chrome-devtools · port 3000 · worktree')
  w.files = { [FLAG]: 'unverified\n' }
  expect(await lineAfterTurn($)).toBe('動作確認: 未')
})

test('記録の値の制御文字は落とし、長い値は切る', async ($, on) => {
  const w = newWorld()
  w.files[REC] = record({ browser: 'chrome\u001b]52;c;eA==\u0007', checkout: 'main\u009d52;c;eA==\u009c', signed_in_as: 'u'.repeat(200) })
  stub(on, w)
  expect(await lineAfterTurn($)).toBe(`動作確認: 済み pass · chrome]52;c;eA== · port 3000 · main52;c;eA== · ${'u'.repeat(80)}`)
})

test('frontmatter / parseVerification / parseFlag / sameHead / verifyLine', () => {
  expect(frontmatter('---\nresult: "pass" # 注釈\n---\n')).toEqual({ result: 'pass' })
  expect(frontmatter('result: pass\n')).toEqual({})
  expect(parseVerification(record({ result: 'ok' }), BRANCH)?.result).toBe('')
  expect(parseVerification(record(), 'feat/y')).toBeNull()
  expect(parseFlag(' verified-snap \nx')).toBe('verified-snap')
  expect(parseFlag('')).toBe('')
  expect([sameHead('cccccc', HEAD), sameHead('ccccccc', HEAD), sameHead(HEAD.toUpperCase(), HEAD), sameHead('HEAD', HEAD)]).toEqual([false, true, true, false])
  expect(verifyLine({ record: null, flag: '', isCommittedAfter: false, key: '' })).toBeNull()
})

// dev-workflow の verify-band mod（hooks/verify-band.tsx）のテスト。`claude plugin test` で走る
//
// git とファイルは test の on が engine の代わりに答える。別ブランチの記録や古い head の記録を、今の変更の
// 「済み」として出すのが一番の壊れ方なので、出さない側・注記を足す側を厚く見る（GitHub issue #574）
import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { expect, test } from 'claude-code/testing'

import { readSignalRow } from '../hooks/status-signal'
import { flagState, frontmatter, parseFlag, parseScope, parseVerification, sameHead } from '../hooks/verify-band-lib'

const ROOT = '/w/repo'
const BRANCH = 'feat/x'
const REC = `${ROOT}/.claude/verification/${BRANCH}.md`
const FLAG = `${ROOT}/.claude/.ui-verify-pending`
const HEAD = 'c'.repeat(40)
const SURFACES = ['terminal', 'desktop'] as const

type World = { branch: string; head: string; files: Record<string, string>; calls: string[][]; notGit: boolean; uiImpact: string; scope: string }

function record(over: Record<string, string> = {}) {
  const fm: Record<string, string> = {
    shared_state_type: 'verification',
    producer: 'dev-workflow:ui-verify',
    schema_version: '2',
    last_updated: '2026-12-07T00:00:00Z',
    branch: BRANCH,
    head: HEAD,
    result: 'pass',
    scope: 'full',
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
  return { branch: BRANCH, head: HEAD, files: { [REC]: record() }, calls: [], notGit: false, uiImpact: 'no', scope: 'NEED=ui\nAPP=yes\nREASON=\n', ...over }
}

function out(stdout: string, exitCode = 0) {
  return { exitCode, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false }
}

function stub(on: On, w: World) {
  on('session.cwd', () => ({ value: `${ROOT}/src` }))
  on('process.run', (_$, e) => {
    const a = [...e.argv]
    w.calls.push(a)
    if (a[0] === 'bash' && a[1]?.endsWith('/scripts/ui-impact.sh') && a[2] === '--ext-only') return w.uiImpact === 'timeout' ? { deny: 'timed out' } : { value: out(`UI_IMPACT=${w.uiImpact}\n`) }
    if (a[0] === 'bash' && a[1]?.endsWith('/scripts/verify-scope.sh')) return w.scope === 'timeout' ? { deny: 'timed out' } : { value: out(w.scope) }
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
  const row = (await ui.findAll({ type: 'Box' })).map(readSignalRow).find(r => r !== null) ?? null
  const verify = row?.signals.find(x => x.name === '動作確認')
  const line = verify === undefined ? undefined : `${verify.tone} ${verify.detail}`
  const below = (await ui.find({ type: 'Text', text: 'BELOW' }))?.text
  return { ui, line, below, row }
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
    expect(b.line).toBe('done 画面から通して確かめた · browser-pane · port 3000 · worktree')
    expect(b.below).toBe('BELOW')
    await b.ui.unmount()
  }
})

test('記録の後にコミットが進んだら・画面の変更があれば、そう添える', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  w.files[REC] = record({ head: HEAD.slice(0, 7), result: 'fail', signed_in_as: 'dev-user' })
  expect(await lineAfterTurn($)).toBe('fail 失敗 · browser-pane · port 3000 · worktree · dev-user')
  w.head = 'd'.repeat(40)
  w.files[FLAG] = flag('unverified')
  expect(await lineAfterTurn($)).toBe('fail 失敗 · 後で画面の変更がある · 後でコミットがある · browser-pane · port 3000 · worktree · dev-user')
  // head が hash でない記録は比べない
  w.files[REC] = record({ head: 'HEAD', result: 'fail', signed_in_as: 'dev-user' })
  expect(await lineAfterTurn($)).toBe('fail 失敗 · 後で画面の変更がある · browser-pane · port 3000 · worktree · dev-user')
})

test('実行できなかった回は、確認の前の変更を「後で」と言わない', async ($, on) => {
  const w = newWorld()
  w.files[REC] = record({ result: 'blocked' })
  w.files[FLAG] = flag('unverified')
  stub(on, w)
  expect(await lineAfterTurn($)).toBe('stale 実行できなかった · 画面の変更が未確認 · browser-pane · port 3000 · worktree')
})

test('result の無い古い記録は合否を出さない', async ($, on) => {
  const w = newWorld()
  w.files[REC] = record({ result: '' })
  stub(on, w)
  expect(await lineAfterTurn($)).toBe('stale 合否の記録が無い · browser-pane · port 3000 · worktree')
})

test('記録が無く印だけなら「済み」と言い切らず、記録が無いことと後の変更を出す', async ($, on) => {
  const w = newWorld({ files: {} })
  stub(on, w)
  const old = 'd'.repeat(40)
  const changedAt = '2026-12-07T02:00:00Z'
  const cases: [string, string][] = [
    [flag('unverified'), 'todo まだ'],
    [flag('verified-snap'), 'stale 画面を撮っただけで、合否の記録が無い'],
    [flag('verified-local'), 'stale 目で見たという申告だけで、合否の記録が無い'],
    [flag('verified-snap', { head: '' }), 'stale 画面を撮っただけで、合否の記録が無い · 後でコミットがある'],
    [flag('verified-snap', { changedAt }), 'stale 画面を撮っただけで、合否の記録が無い · 後で画面の変更がある'],
    [flag('verified-snap', { head: old }), 'stale 画面を撮っただけで、合否の記録が無い · 後でコミットがある'],
    [flag('verified-local', { head: old, changedAt }), 'stale 目で見たという申告だけで、合否の記録が無い · 後で画面の変更がある · 後でコミットがある'],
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
    expect(await lineAfterTurn($), text).toBe('todo まだ')
  }
})

test('このブランチの記録があり、未コミットの UI の変更が無ければ、別のブランチの印は無視し、このブランチの印の変更は添える', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  const pass = 'done 画面から通して確かめた · browser-pane · port 3000 · worktree'
  const unverified = 'stale 画面から通して確かめた · 後で画面の変更がある · browser-pane · port 3000 · worktree'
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

test('文書だけの変更・起動するものが無い repo・detached HEAD・git の外では出さない', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  const cases: [string, () => void][] = [
    ['文書だけの変更（記録があっても）', () => { w.scope = 'NEED=none\nAPP=yes\n' }],
    ['起動するものが無い repo で、記録が無い', () => { w.files = {}; w.scope = 'NEED=backend\nAPP=no\n' }],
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

test('このブランチの記録も印も無いだけの回は、帯を出さない', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  for (const files of [{}, { [REC]: record({ branch: 'feat/old' }) }, { [REC]: record({ shared_state_type: 'session' }) }]) {
    w.files = files
    await mainTurn($)
    const b = await band($)
    expect(b.line).toBeUndefined()
    expect(b.below).toBe('BELOW')
    await b.ui.unmount()
  }
})

test('確かめた範囲が変更に足りるかで色を決める（GitHub issue #831）', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  const env = 'browser-pane · port 3000 · worktree'
  const cases: [string, string, string][] = [
    ['ui', 'full', `done 画面から通して確かめた · ${env}`],
    ['ui', 'backend', `stale バックエンドを起動して確かめた · 画面からは確かめていない · ${env}`],
    ['ui', 'screen', `stale 画面を操作して確かめた · バックエンドと DB までは確かめていない · ${env}`],
    ['ui', '', `stale 画面を操作して確かめた · どこまで起動したかの記録が無い · ${env}`],
    ['backend', 'full', `done 画面から通して確かめた · ${env}`],
    ['backend', 'backend', `done バックエンドを起動して確かめた · ${env}`],
    ['backend', 'screen', `stale 画面を操作して確かめた · バックエンドと DB までは確かめていない · ${env}`],
    ['unknown', 'backend', `stale バックエンドを起動して確かめた · 変更に要る範囲を判定できない · ${env}`],
  ]
  for (const [need, scope, want] of cases) {
    w.scope = `NEED=${need}\nAPP=yes\n`
    w.files = { [REC]: record({ scope }) }
    expect(await lineAfterTurn($), `${need}/${scope}`).toBe(want)
  }
  // 失敗と実行できなかった回は、範囲が足りないとは言わない
  w.files = { [REC]: record({ scope: 'backend', result: 'fail' }) }
  expect(await lineAfterTurn($)).toBe(`fail 失敗 · ${env}`)
  // 起動するものを見つけられない repo でも、記録があれば出す
  w.scope = 'NEED=backend\nAPP=no\n'
  w.files = { [REC]: record({ scope: 'backend' }) }
  expect(await lineAfterTurn($)).toBe(`done バックエンドを起動して確かめた · ${env}`)
})

test('起動するものを見つけられない repo でも、このブランチの印があれば出す', async ($, on) => {
  const w = newWorld({ scope: 'NEED=ui\nAPP=no\n' })
  stub(on, w)
  w.files = { [FLAG]: flag('unverified') }
  expect(await lineAfterTurn($)).toBe('todo まだ')
  // 別のブランチの印は、このブランチで起動するものがある根拠にならない
  w.files = { [FLAG]: flag('unverified', { branch: 'feat/old' }) }
  await mainTurn($)
  const b = await band($)
  expect(b.line).toBeUndefined()
  await b.ui.unmount()
})

test('範囲の判定が時間切れでも、記録の信号を消さない', async ($, on) => {
  const w = newWorld({ scope: 'timeout' })
  stub(on, w)
  w.files = { [REC]: record({ result: 'fail', tree: 'e'.repeat(40) }) }
  expect(await lineAfterTurn($)).toBe('fail 失敗 · browser-pane · port 3000 · worktree')
  // 別のブランチの印を調べる側が時間切れの回は、変更ありに倒す
  Object.assign(w, { uiImpact: 'timeout', files: { [REC]: record({ result: 'fail' }), [FLAG]: flag('unverified', { branch: 'feat/old' }) } })
  expect(await lineAfterTurn($)).toBe('fail 失敗 · 後で画面の変更がある · browser-pane · port 3000 · worktree')
  // backend の確認は印を書き換えないので、印に残る変更が確認の後だとは言えない
  w.files = { [REC]: record({ scope: 'backend', result: 'fail' }), [FLAG]: flag('unverified') }
  expect(await lineAfterTurn($)).toBe('fail 失敗 · 画面の変更が未確認 · browser-pane · port 3000 · worktree')
  w.files = { [REC]: record({ scope: 'backend' }) }
  expect(await lineAfterTurn($)).toBe('stale バックエンドを起動して確かめた · 変更に要る範囲を判定できない · browser-pane · port 3000 · worktree')
})

test('確かめた内容の tree がある記録は、印や head でなく中身で後の変更を見る', async ($, on) => {
  const tree = 'e'.repeat(40)
  const w = newWorld({ head: 'd'.repeat(40), uiImpact: 'yes' })
  stub(on, w)
  const env = 'browser-pane · port 3000 · worktree'
  // コミットが進み、印も未確認だが、中身は同じ
  w.files = { [REC]: record({ tree }), [FLAG]: flag('unverified') }
  w.scope = 'NEED=ui\nAPP=yes\nCHANGED_AFTER=no\n'
  expect(await lineAfterTurn($)).toBe(`done 画面から通して確かめた · ${env}`)
  expect(w.calls.find(a => a[1]?.endsWith('/scripts/verify-scope.sh'))?.slice(2)).toEqual(['--since', tree])
  // 画面以外の変更でも黄にする
  w.scope = 'NEED=backend\nAPP=yes\nCHANGED_AFTER=yes\n'
  w.files = { [REC]: record({ tree }) }
  expect(await lineAfterTurn($)).toBe(`stale 画面から通して確かめた · 後で変更がある · ${env}`)
  w.files = { [REC]: record({ tree, result: 'fail' }) }
  expect(await lineAfterTurn($)).toBe(`fail 失敗 · 後で変更がある · ${env}`)
  // tree がもう無い回は、印と head から見る
  w.scope = 'NEED=ui\nAPP=yes\nCHANGED_AFTER=unknown\n'
  w.files = { [REC]: record({ tree }), [FLAG]: flag('unverified') }
  expect(await lineAfterTurn($)).toBe(`stale 画面から通して確かめた · 後で画面の変更がある · 後でコミットがある · ${env}`)
})

test('別のブランチで編集した UI をコミットせずに持ち込んだら、記録があっても未確認と添える', async ($, on) => {
  const w = newWorld({ uiImpact: 'yes' })
  stub(on, w)
  const pass = 'done 画面から通して確かめた · browser-pane · port 3000 · worktree'
  const unverified = 'stale 画面から通して確かめた · 後で画面の変更がある · browser-pane · port 3000 · worktree'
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
  expect(await lineAfterTurn($)).toBe('stale 画面から通して確かめた · 後で画面の変更がある · browser-pane · port 3000 · worktree')
})

test('読み直すのは main のターンの終わりで、subagent のターンと prompt.submit では git を叩かない', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  await $.prompt.submit({ text: 'hi' } as never)
  await $.turn.complete({ turnId: 't', answer: '', durationMs: 1, isAborted: false, reason: 'answer', agentId: 'sub-1' })
  expect(w.calls).toEqual([])
  await mainTurn($)
  expect(w.calls.length).toBe(3)
})

test('隠すと消え、記録か flag が変わるとまた出る', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  await mainTurn($)
  const b = await band($)
  await b.ui.press({ key: 'hide-status-line' })
  await b.ui.unmount()
  expect(await lineAfterTurn($)).toBeUndefined()
  w.files[FLAG] = flag('unverified')
  expect(await lineAfterTurn($)).toBe('stale 画面から通して確かめた · 後で画面の変更がある · browser-pane · port 3000 · worktree')
})

test('範囲の判定が 1 回時間切れになっても、隠した帯をまた出さない', async ($, on) => {
  const scope = 'NEED=ui\nAPP=yes\nREASON=\nCHANGED_AFTER=no\n'
  const w = newWorld({ scope, files: { [REC]: record({ tree: 'e'.repeat(40) }) } })
  stub(on, w)
  await mainTurn($)
  const b = await band($)
  await b.ui.press({ key: 'hide-status-line' })
  await b.ui.unmount()
  for (const s of ['timeout', scope]) {
    w.scope = s
    expect(await lineAfterTurn($)).toBeUndefined()
  }
  // 時間切れの回でも、記録が変われば出す
  Object.assign(w, { scope: 'timeout', files: { [REC]: record({ tree: 'e'.repeat(40), result: 'fail', last_updated: '2026-12-30T00:00:00Z' }) } })
  expect(await lineAfterTurn($)).toBe('fail 失敗 · browser-pane · port 3000 · worktree')
})

test('隠した「未」は、別のブランチへ移るか印を書き直すとまた出る', async ($, on) => {
  const old = flag('verified-snap', { branch: 'feat/old' })
  const w = newWorld({ files: { [FLAG]: old } })
  stub(on, w)
  const hide = async () => {
    const b = await band($)
    await b.ui.press({ key: 'hide-status-line' })
    await b.ui.unmount()
    expect(await lineAfterTurn($)).toBeUndefined()
  }
  await mainTurn($)
  await hide()
  w.branch = 'feat/z'
  expect(await lineAfterTurn($)).toBe('todo まだ')
  await hide()
  w.files[FLAG] = old.replace('T01:', 'T02:')
  expect(await lineAfterTurn($)).toBe('todo まだ')
})

test('書き手と同じ cwd の .claude/ を先に見て、無ければ toplevel を見る', async ($, on) => {
  const sub = `${ROOT}/src`
  const w = newWorld({ files: { [`${sub}/.claude/verification/${BRANCH}.md`]: record({ browser: 'chrome-devtools' }), [REC]: record() } })
  stub(on, w)
  expect(await lineAfterTurn($)).toBe('done 画面から通して確かめた · chrome-devtools · port 3000 · worktree')
  w.files = { [FLAG]: 'unverified\n' }
  expect(await lineAfterTurn($)).toBe('todo まだ')
  // cwd に別のブランチの印が残っていても、toplevel にある今のブランチの記録・印を読む
  const stale = { [`${sub}/.claude/.ui-verify-pending`]: flag('verified-snap', { branch: 'feat/old' }) }
  w.files = { ...stale, [REC]: record() }
  expect(await lineAfterTurn($)).toBe('done 画面から通して確かめた · browser-pane · port 3000 · worktree')
  // toplevel に今のブランチの印があっても、cwd の別のブランチの印から持ち込んだ変更を拾う
  w.uiImpact = 'yes'
  w.files = { ...stale, [REC]: record(), [FLAG]: flag('verified-snap') }
  expect(await lineAfterTurn($)).toBe('stale 画面から通して確かめた · 後で画面の変更がある · browser-pane · port 3000 · worktree')
  // cwd に今のブランチの印だけがあっても、toplevel の記録を「記録なし」と言わない
  w.files = { [`${sub}/.claude/.ui-verify-pending`]: flag('verified-snap'), [REC]: record() }
  expect(await lineAfterTurn($)).toBe('done 画面から通して確かめた · browser-pane · port 3000 · worktree')
  w.files = { ...stale, [FLAG]: flag('verified-local') }
  expect(await lineAfterTurn($)).toBe('stale 目で見たという申告だけで、合否の記録が無い')
  w.files = stale
  expect(await lineAfterTurn($)).toBe('todo まだ')
})

test('記録の値の制御文字は落とし、長い値は切る', async ($, on) => {
  const w = newWorld()
  w.files[REC] = record({ browser: 'chrome\u001b]52;c;eA==\u0007', checkout: 'main\u009d52;c;eA==\u009c', signed_in_as: 'u'.repeat(200) })
  stub(on, w)
  expect(await lineAfterTurn($)).toBe(`done 画面から通して確かめた · chrome]52;c;eA== · port 3000 · main52;c;eA== · ${'u'.repeat(80)}`)
})

test('frontmatter / parseVerification / parseFlag / sameHead / parseScope', () => {
  expect(frontmatter('---\nresult: "pass" # 注釈\n---\n')).toEqual({ result: 'pass' })
  expect(frontmatter('result: pass\n')).toEqual({})
  expect(parseVerification(record({ result: 'ok' }), BRANCH)?.result).toBe('')
  expect(parseVerification(record(), 'feat/y')).toBeNull()
  expect(parseFlag(' verified-snap \r\nt\r\nfeat/x\r\nabc\r\n')).toEqual({ status: 'verified-snap', at: 't', branch: 'feat/x', head: 'abc', changedAt: '' })
  expect(parseFlag('maybe').status).toBe('unverified')
  expect(flagState({ status: 'verified-snap', branch: '' }, '')).toBe('verified-snap')
  expect(flagState({ status: 'verified-snap', branch: 'a' }, 'b')).toBe('other-branch')
  expect([sameHead('cccccc', HEAD), sameHead('ccccccc', HEAD), sameHead(HEAD.toUpperCase(), HEAD), sameHead('HEAD', HEAD)]).toEqual([false, true, true, false])
  expect(parseVerification(record({ scope: 'all', tree: 'HEAD' }), BRANCH)).toMatchObject({ scope: '', tree: '' })
  expect(parseScope('')).toEqual({ need: 'unknown', hasApp: true, changedAfter: 'unknown' })
  expect(parseScope('NEED=backend\nAPP=no\nREASON=\nCHANGED_AFTER=yes\n')).toEqual({ need: 'backend', hasApp: false, changedAfter: 'yes' })
})

// dev-workflow の PR の信号（hooks/pr-signal-lib.ts と hooks/verify-band.tsx）のテスト。`claude plugin test` で走る
import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { expect, mock, test } from 'claude-code/testing'

import { ownerOf, parsePrList, prState } from '../hooks/pr-signal-lib'
import type { PullRequest } from '../types'
import { readSignalRow } from '../hooks/status-signal'
import { CI_ROLLUP_CASES } from './ci-rollup-cases'

const ROOT = '/w/repo'
const HEAD = 'c'.repeat(40)
const check = (conclusion: string) => ({ __typename: 'CheckRun', conclusion, status: conclusion === '' ? 'IN_PROGRESS' : 'COMPLETED' })

function pull(over: Record<string, unknown> = {}) {
  return { number: 12, state: 'OPEN', isDraft: false, headRefOid: HEAD, statusCheckRollup: [check('SUCCESS')], ...over }
}

const MY_FORK = pull({ isCrossRepository: true, headRepositoryOwner: { login: 'me' } })

test('parsePrList: 開いている PR を先に採り、読めない答えは「無い」と区別する', () => {
  expect(parsePrList('[]', ['me'], false)).toBeNull()
  for (const text of ['', '{}', '{x', '[{}]', '[null]']) expect(parsePrList(text, ['me'], false), text).toBeUndefined()
  expect(parsePrList(JSON.stringify([pull({ number: 9, state: 'MERGED' }), pull()]), ['me'], false)?.number).toBe(12)
  expect(parsePrList(JSON.stringify([pull({ number: 9, state: 'CLOSED' }), pull({ number: 8, state: 'MERGED' })]), ['me'], false)?.number).toBe(9)
})

test('parsePrList: CI は 1 つでも失敗なら失敗、終わっていないものがあれば実行中', () => {
  const ci = (statusCheckRollup: unknown) => parsePrList(JSON.stringify([pull({ statusCheckRollup })]), ['me'], false)?.ci
  expect(ci([])).toBe('none')
  expect(ci(null)).toBe('none')
  expect(ci([check('SUCCESS'), check('SKIPPED'), check('NEUTRAL')])).toBe('pass')
  expect(ci([check('SUCCESS'), check('')])).toBe('pending')
  for (const bad of ['FAILURE', 'TIMED_OUT']) expect(ci([check(''), check(bad)]), bad).toBe('fail')
  // StatusContext は conclusion を持たず、state に結果が入る
  expect(ci([{ __typename: 'StatusContext', state: 'SUCCESS' }])).toBe('pass')
  expect(ci([{ __typename: 'StatusContext', state: 'PENDING' }])).toBe('pending')
  expect(ci([{ __typename: 'StatusContext', state: 'ERROR' }])).toBe('fail')
})

test('parsePrList: 失敗・取り消し・置き換わった失敗の見分けは、project-hub と同じ', () => {
  expect(CI_ROLLUP_CASES.length).toBeGreaterThan(10)
  for (const c of CI_ROLLUP_CASES) expect(parsePrList(JSON.stringify([pull({ statusCheckRollup: c.rollup })]), ['me'], false)?.ci, c.name).toBe(c.ci)
})

test('parsePrList: 他人の fork の同名ブランチの PR は採らず、自分の fork の PR は採る', () => {
  const fork = (number: number, login: string) => pull({ number, isCrossRepository: true, headRepositoryOwner: { login } })
  const number = (list: unknown[], ...owners: string[]) => parsePrList(JSON.stringify(list), owners, false)?.number
  expect(parsePrList(JSON.stringify([fork(30, 'other')]), ['me'], false)).toBeNull()
  expect(number([fork(30, 'other'), pull({ number: 9, state: 'MERGED' })], 'me')).toBe(9)
  expect(number([fork(30, 'other'), fork(31, 'Me')], 'org', 'me')).toBe(31)
  // 自分の fork にだけ push した回は、本家にある他人の同名ブランチの PR も除く
  const inBase = (login: string) => pull({ isCrossRepository: false, headRepositoryOwner: { login } })
  const inBaseNumber = (login: string, owner: string, hasOther: boolean) => parsePrList(JSON.stringify([inBase(login)]), [owner], hasOther)?.number
  expect(inBaseNumber('org', 'me', true)).toBeUndefined()
  expect(inBaseNumber('org', 'org', true)).toBe(12)
  expect(inBaseNumber('org', '', true)).toBe(12)
  // remote が 1 つなら、持ち主の名前が変わる前の URL でも自分の PR
  expect(inBaseNumber('new-org', 'org', false)).toBe(12)
  // 持ち主が分からない回は、fork の PR を自分のものとみなさない
  for (const owner of ['x', '']) expect(parsePrList(JSON.stringify([fork(30, 'other'), pull({ number: 31, isCrossRepository: true })]), [owner], false), owner).toBeNull()
  for (const url of ['git@github.com:me/repo.git\n', 'https://github.com/me/repo', 'ssh://git@github.com/me/repo.git']) expect(ownerOf(url), url).toBe('me')
  expect(ownerOf('')).toBe('')
})

test('prState: 色は、無い・出してある・draft か手元に続きがある・CI の失敗で決まる', () => {
  const pr = (over: Partial<PullRequest> = {}): PullRequest => ({ number: 12, state: 'OPEN', isDraft: false, head: HEAD, ci: 'pass', ...over })
  const cases: [string, PullRequest | null, number | null, boolean, string, string][] = [
    ['無い', null, null, false, 'todo', 'まだ無い'],
    ['出してある', pr(), 0, false, 'done', '#12 · レビューできる'],
    ['CI の実行中', pr({ ci: 'pending' }), 0, false, 'done', '#12 · レビューできる · CI の実行中'],
    ['draft', pr({ isDraft: true }), 0, false, 'stale', '#12 · draft'],
    ['push 前のコミット', pr(), 2, false, 'stale', '#12 · push していないコミットがある'],
    ['コミット前の変更', pr(), 0, true, 'stale', '#12 · コミットしていない変更がある'],
    ['数えられない', pr(), null, false, 'stale', '#12 · 手元のコミットと照合できない'],
    ['CI の取り消しは失敗と分ける', pr({ ci: 'stopped' }), 0, false, 'stale', '#12 · 取り消された CI がある'],
    ['CI の失敗は draft より先', pr({ ci: 'fail', isDraft: true }), 0, false, 'fail', '#12 · CI が失敗 · draft'],
    ['マージ済み', pr({ state: 'MERGED' }), 0, true, 'done', '#12 · マージ済み'],
    ['マージ済みで数えられない', pr({ state: 'MERGED' }), null, false, 'stale', '#12 · マージ済み · 手元のコミットと照合できない'],
    ['マージの後にコミット', pr({ state: 'MERGED' }), 1, false, 'todo', 'まだ無い（#12 はマージ済み）'],
    ['閉じた', pr({ state: 'CLOSED', ci: 'fail' }), 0, false, 'todo', 'まだ無い（#12 は閉じている）'],
  ]
  for (const [name, p, unpushed, isDirty, tone, detail] of cases) {
    const s = prState(p, unpushed, isDirty)
    expect([s.tone, s.detail], name).toEqual([tone, detail])
    // PR が無い回は、帯を出すきっかけにしない
    expect(s.key === '', name).toBe(tone === 'todo')
  }
  // CI が失敗すると、隠した帯をまた出す
  expect(prState(pr({ ci: 'fail' }), 0, false).key).not.toBe(prState(pr({ ci: 'pending' }), 0, false).key)
})

const MINE = 'a'.repeat(40)
const FROM = 'b'.repeat(40)

type World = { branch: string; base: string; remote: string; pushed: string; upstream: string; upstreamRemote: string; log: string; tracked: string; list: string; listExit: number; prHead: string; range: string; ahead: string; status: string; hasFlag: boolean; need: string; calls: string[] }

function newWorld(over: Partial<World> = {}): World {
  return { branch: 'feat/x', base: 'origin/main', remote: 'origin', pushed: 'refs/remotes/origin/feat/x', upstream: '', upstreamRemote: 'fork', log: `${MINE} commit: x\n${FROM} branch: Created from origin/main`, tracked: `${MINE}\n`, list: JSON.stringify([pull()]), listExit: 0, prHead: 'feat/x', range: `${HEAD}..HEAD`, ahead: '0', status: '', hasFlag: false, need: 'none', calls: [], ...over }
}

function stub(on: On, w: World) {
  const out = (stdout: string, exitCode = 0) => ({ value: { exitCode, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } })
  on('session.cwd', () => ({ value: ROOT }))
  // UI を変えたまま未確認の印
  const flag = `unverified\n2026-12-07T01:00:00Z\n${w.branch}\n${HEAD}\n`
  on('fs.read', (_$, e) => (w.hasFlag && e.path === `${ROOT}/.claude/.ui-verify-pending` ? { value: flag } : { deny: `ENOENT ${e.path}` }))
  on('process.run', (_$, e) => {
    const a = [...e.argv]
    w.calls.push(a[0] as string)
    if (a[0] === 'gh') {
      expect(a.slice(1, 7)).toEqual(['pr', 'list', '--head', w.prHead, '--state', 'all'])
      return out(w.list, w.listExit)
    }
    if (a[1]?.endsWith('/scripts/verify-scope.sh')) return out(`NEED=${w.hasFlag ? 'ui' : w.need}\nAPP=yes\n`)
    const cmd = a.slice(2).join(' ')
    if (cmd === 'rev-parse --show-toplevel --abbrev-ref HEAD') return out(`${ROOT}\n${w.branch}\n`)
    if (cmd === 'rev-parse --show-toplevel --symbolic-full-name HEAD') return out(`${ROOT}\nrefs/heads/${w.branch}\n`)
    if (cmd === 'rev-parse --abbrev-ref origin/HEAD') return out(w.base, w.base === '' ? 128 : 0)
    if (cmd === 'remote') return out(w.remote)
    if (cmd.startsWith('for-each-ref ') && cmd.endsWith(` refs/remotes/*/${w.branch}`)) return out(w.pushed)
    if (cmd === `config --get branch.${w.branch}.merge`) return out(w.upstream, w.upstream === '' ? 1 : 0)
    if (cmd === `config --get branch.${w.branch}.remote`) return out(w.upstreamRemote)
    if (cmd === `reflog show --format=%H %gs refs/heads/${w.branch} --`) return out(`${w.log}\n`)
    if (cmd === `reflog show --format=%H refs/remotes/${w.upstreamRemote}/${w.upstream.replace('refs/heads/', '')} --`) return out(w.tracked)
    if (cmd.startsWith('for-each-ref --count=1 ')) return out('refs/remotes/origin/main\n')
    if (cmd === 'remote get-url --push fork') return out('git@github.com:me/repo.git\n')
    if (cmd === 'remote get-url --push origin') return out('https://github.com/org/repo\n')
    if (cmd.startsWith('remote get-url --push ')) return out('', 2)
    if (cmd === `rev-list --count ${w.range}`) return out(w.ahead, w.ahead === '' ? 128 : 0)
    if (cmd === 'status --porcelain --untracked-files=no') return out(w.status)
    return out(`unexpected: ${cmd}`, 2)
  })
  on('turn.complete', () => ({ text: '' }))
}

async function signalAfterTurn($: Engine, clock: { advance: (ms: number) => Promise<unknown> }) {
  await $.turn.complete({ turnId: 't', answer: '', durationMs: 1, isAborted: false, reason: 'answer' })
  await clock.advance(1)
  const ui = await $.ui.mount({ plugin: 'dev-workflow', surface: 'terminal', component: 'AbovePrompt', props: { hasSurvey: false, isWorking: false, maxRows: 10 } as never })
  const row = (await ui.findAll({ type: 'Box' })).map(readSignalRow).find(r => r !== null) ?? null
  await ui.unmount()
  return row === null ? undefined : `${row.signals.map(x => `${x.tone} ${x.name}`).join(' ')}`
}

test('PR の状態を信号に出し、PR が無いだけの回は帯を出さない', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  const clock = mock.clock(on)
  const cases: [string, Partial<World>, string | undefined][] = [
    ['出してある', {}, 'done PR'],
    ['続きがある', { ahead: '1' }, 'stale PR'],
    ['PR が無いだけなら帯を出さない', { list: '[]' }, undefined],
    ['動作確認の記録も PR も無いだけなら帯を出さない', { list: '[]', need: 'ui' }, undefined],
    ['PR はあるが、動作確認がまだ', { need: 'backend' }, 'todo 動作確認 done PR'],
    ['PR が無く、動作確認の記録はある', { list: '[]', hasFlag: true }, 'todo 動作確認 todo PR'],
    ['答えが読めない', { list: 'x' }, undefined],
    ['gh が失敗', { listExit: 1 }, undefined],
    ['既定ブランチ', { branch: 'develop', base: 'origin/develop' }, undefined],
    ['origin/HEAD の無い main', { branch: 'main', base: '' }, undefined],
    ['remote が無い', { remote: '' }, undefined],
    ['マージの後に remote のブランチが消えた', { pushed: '', upstream: 'refs/heads/feat/x', list: JSON.stringify([pull({ state: 'MERGED' })]), range: `--no-merges HEAD ^${HEAD} ^origin/main` }, 'done PR'],
    ['origin/HEAD が無くてもマージ済みを数える', { base: '', list: JSON.stringify([pull({ state: 'MERGED' })]), range: `--no-merges HEAD ^${HEAD} ^refs/remotes/origin/main` }, 'done PR'],
    ['手元と違う名前で push した', { pushed: '', upstream: 'refs/heads/me/x', prHead: 'me/x' }, 'done PR'],
    ['ほかの作業ブランチから切った', { pushed: '', upstream: 'refs/heads/feat/parent', tracked: `${FROM}\n`, hasFlag: true }, 'todo 動作確認 todo PR'],
    ['分岐元を取り込んだだけ', { pushed: '', upstream: 'refs/heads/feat/parent', log: `${MINE} pull: Fast-forward\n${FROM} branch: Created from HEAD`, hasFlag: true }, 'todo 動作確認 todo PR'],
    ['push 先の記録が無い', { pushed: '', upstream: 'refs/heads/feat/parent', tracked: '', hasFlag: true }, 'todo 動作確認 todo PR'],
    ['ほかの人の PR を取り出した', { pushed: '', upstream: 'refs/pull/40/head', hasFlag: true }, 'todo 動作確認'],
    ['本家の同名ブランチの PR', { remote: 'origin\nfork\n', pushed: 'refs/remotes/fork/', list: JSON.stringify([pull({ headRepositoryOwner: { login: 'org' } })]), hasFlag: true }, 'todo 動作確認 todo PR'],
    ['手元のブランチを upstream にした', { pushed: '', upstream: 'refs/heads/feat/parent', upstreamRemote: '.', hasFlag: true }, 'todo 動作確認 todo PR'],
    ['本家から切って自分の fork に push した', { pushed: 'refs/remotes/fork/', upstream: 'refs/heads/main', upstreamRemote: 'origin', list: JSON.stringify([MY_FORK]) }, 'done PR'],
    ['remote の設定が URL', { pushed: '', upstream: 'refs/heads/feat/x', upstreamRemote: 'https://github.com/me/repo.git', list: JSON.stringify([MY_FORK]) }, 'done PR'],
    ['他人の fork の同名ブランチ', { list: JSON.stringify([pull({ isCrossRepository: true, headRepositoryOwner: { login: 'other' } })]), hasFlag: true }, 'todo 動作確認 todo PR'],
  ]
  let n = 0
  for (const [name, over, want] of cases) {
    // 前の回に読めた PR を引き継がないよう、ブランチを毎回変える
    n += 1
    const branch = over.branch ?? `feat/x${n}`
    Object.assign(w, newWorld({ prHead: branch, ...over, branch, ...(over.pushed === 'refs/remotes/fork/' ? { pushed: `refs/remotes/fork/${branch}` } : {}), ...(over.upstream === 'refs/heads/feat/x' ? { upstream: `refs/heads/${branch}` } : {}) }))
    expect(await signalAfterTurn($, clock), name).toBe(want)
  }
})

test('gh が一度失敗しても、前に読めた PR の信号と隠した状態を残す', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  const clock = mock.clock(on)
  expect(await signalAfterTurn($, clock)).toBe('done PR')
  w.listExit = 1
  expect(await signalAfterTurn($, clock)).toBe('done PR')
  // 読めない間も、手元のコミットは比べ直す
  w.ahead = '1'
  expect(await signalAfterTurn($, clock)).toBe('stale PR')
  w.ahead = '0'
  const ui = await $.ui.mount({ plugin: 'dev-workflow', surface: 'terminal', component: 'AbovePrompt', props: { hasSurvey: false, isWorking: false, maxRows: 10 } as never })
  await ui.press({ key: 'hide-status-line' })
  await ui.unmount()
  for (const listExit of [1, 0]) {
    w.listExit = listExit
    expect(await signalAfterTurn($, clock)).toBeUndefined()
  }
  // remote のブランチが消えて push した跡が無くなっても、前に読めた PR を残す
  Object.assign(w, newWorld({ branch: 'feat/z', prHead: 'feat/z', pushed: 'refs/remotes/origin/feat/z' }))
  expect(await signalAfterTurn($, clock)).toBe('done PR')
  w.pushed = ''
  expect(await signalAfterTurn($, clock)).toBe('done PR')
  // 前の「まだ無い」は、gh に聞かずに出したこともあるので、gh が失敗した回に残さない
  Object.assign(w, newWorld({ branch: 'feat/y', prHead: 'feat/y', pushed: '', hasFlag: true }))
  expect(await signalAfterTurn($, clock)).toBe('todo 動作確認 todo PR')
  Object.assign(w, { pushed: 'refs/remotes/origin/feat/y', listExit: 1 })
  expect(await signalAfterTurn($, clock)).toBe('todo 動作確認')
})

test('一度も push していないブランチでは GitHub に聞かず、描くだけでは git も gh も呼ばない', async ($, on) => {
  const w = newWorld({ pushed: '', upstream: 'refs/heads/main', hasFlag: true })
  stub(on, w)
  const clock = mock.clock(on)
  expect(await signalAfterTurn($, clock)).toBe('todo 動作確認 todo PR')
  expect(w.calls).not.toContain('gh')
  Object.assign(w, newWorld())
  await signalAfterTurn($, clock)
  w.calls = []
  const ui = await $.ui.mount({ plugin: 'dev-workflow', surface: 'desktop', component: 'AbovePrompt', props: { hasSurvey: false, isWorking: false, maxRows: 10 } as never })
  expect(await ui.find({ key: 'signal:done:PR' })).toBeDefined()
  await ui.unmount()
  expect(w.calls).toEqual([])
})

test('隠した帯は、CI が直った後にまた失敗したときと、ブランチを移って戻ったときにも出る', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  on('ui.render', { component: 'AbovePromptList' }, () => ({ type: 'Box', props: {}, children: [] }) as never)
  const clock = mock.clock(on)
  // 2 本の帯を通して描く。つないだ帯の「隠す」を押すかを選べる
  const joined = async (isHide = false) => {
    await $.turn.complete({ turnId: 't', answer: '', durationMs: 1, isAborted: false, reason: 'answer' })
    await clock.advance(1)
    const band = await $.ui.mount({ plugin: 'dev-workflow', surface: 'terminal', component: 'AbovePrompt', props: { hasSurvey: false, isWorking: false, maxRows: 10 } as never })
    const row = (await band.findAll({ type: 'Box' })).find(b => String(b.props.key ?? '').startsWith('status-line:'))
    const record = String(row?.props.key).slice('status-line:'.length)
    await band.unmount()
    if (row === undefined) return false
    const signal = { type: 'Box', props: { key: 'signal:fail:PR' }, children: [] }
    const tree = { type: 'Box', props: { key: `status-line:${record}` }, children: [{ type: 'Box', props: { key: 'signals' }, children: [signal] }] }
    const ui = await $.ui.mount({ plugin: 'dev-workflow', surface: 'terminal', component: 'AbovePromptList', props: { rows: [{ plugin: 'dev-workflow', tree }], hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 10, bodyColumns: 100, scroll: { offset: 0, bodyRows: 10 }, view: {} } } as never)
    const isShown = (await ui.findAll({ type: 'Button' })).length > 0
    if (isHide) await ui.press({ key: 'hide-status-line' })
    await ui.unmount()
    return isShown
  }
  const failed = JSON.stringify([pull({ statusCheckRollup: [check('FAILURE')] })])
  w.list = failed
  expect(await joined(true)).toBe(true)
  expect(await joined()).toBe(false)
  w.list = JSON.stringify([pull()])
  expect(await joined()).toBe(true)
  w.list = failed
  expect(await joined(true)).toBe(true)
  expect(await joined()).toBe(false)
  Object.assign(w, newWorld({ branch: 'main' }))
  await joined()
  Object.assign(w, newWorld({ list: failed }))
  expect(await joined()).toBe(true)
})

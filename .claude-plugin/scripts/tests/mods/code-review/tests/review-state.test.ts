// code-review の review-state mod（hooks/review-state.tsx）のテスト。`claude plugin test` で走る
//
// git とファイルは test の on が engine の代わりに答える。帯が嘘をつく（別ブランチの記録・比べられない記録を
// 「済み」と出す）のが一番の壊れ方なので、出さない側を厚く見る（GitHub issue #574）
import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { expect, test } from 'claude-code/testing'

import { readSignalRow } from '../hooks/status-signal'
import { parseGuideRecord, parseSelfRecord, reviewSignals, treeCheck } from '../hooks/review-state-lib'

const ROOT = '/w/repo'
const GIT_DIR = '/w/repo/.git/worktrees/x'
const SELF = `${GIT_DIR}/claude-self-review.json`
const GUIDE = `${GIT_DIR}/claude-review-guide.json`
const TREE_S = 'a'.repeat(40)
const TREE_G = 'b'.repeat(40)
const HEAD = 'c'.repeat(40)
const SURFACES = ['terminal', 'desktop'] as const

type World = {
  branch: string
  head: string
  files: Record<string, string>
  /** tree ごとの `git diff --quiet` の終了コード（無ければ 0） */
  diffExit: Record<string, number>
  calls: string[][]
  /** rev-parse が失敗する（git の外） */
  notGit?: boolean
}

function selfRecord(over: Record<string, unknown> = {}) {
  return JSON.stringify({ schema: 1, branch: 'feat/x', head: HEAD, reviewed_tree: TREE_S, scope: 'tracked', reviewed_at: '2026-12-07T00:00:00Z', ...over })
}

function guideRecord(over: Record<string, unknown> = {}) {
  return JSON.stringify({ schema: 1, base_branch: 'main', diff_base: HEAD, head: HEAD, branch: 'feat/x', tree: TREE_G, created_at: '2026-12-07T01:00:00Z', files: [{ path: 'a', group: 'read' }], ...over })
}

function newWorld(over: Partial<World> = {}): World {
  return { branch: 'feat/x', head: HEAD, files: { [SELF]: selfRecord(), [GUIDE]: guideRecord() }, diffExit: {}, calls: [], ...over }
}

function out(stdout: string, exitCode = 0) {
  return { exitCode, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false }
}

function stub(on: On, w: World) {
  on('session.cwd', () => ({ value: `${ROOT}/src` }))
  on('process.run', (_$, e) => {
    const a = [...e.argv]
    w.calls.push(a)
    // 比べる git は必ず index のロックを取らない形で呼ぶ
    if (a[0] !== 'git' || a[1] !== '--no-optional-locks') return { value: out('', 128) }
    const cmd = a.slice(2).join(' ')
    if (cmd === 'rev-parse --show-toplevel --absolute-git-dir --abbrev-ref HEAD') return { value: w.notGit ? out('', 128) : out(`${ROOT}\n${GIT_DIR}\n${w.branch}\n`) }
    if (cmd === 'rev-parse -q --verify HEAD') return { value: out(`${w.head}\n`) }
    const m = /^diff --quiet (--cached )?([0-9a-f]+) --$/.exec(cmd)
    if (m) return { value: out('', w.diffExit[`${m[1] ?? ''}${m[2]}`] ?? 0) }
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
  const ui = await $.ui.mount({ plugin: 'code-review', surface, component: 'AbovePrompt', props: { hasSurvey: false, isWorking: false, maxRows: 10 } as never })
  const row = (await ui.findAll({ type: 'Box' })).map(readSignalRow).find(r => r !== null) ?? null
  // 記録の無い行は描かれない（status-row が信号を拾うためだけにある）
  const line = row === null || row.isIdle ? undefined : row.signals.map(x => `${x.tone} ${x.name}（${x.detail}）`).join(' · ')
  const below = (await ui.find({ type: 'Text', text: 'BELOW' }))?.text
  return { ui, line, below, row }
}

async function lineAfterTurn($: Engine) {
  await mainTurn($)
  const b = await band($)
  await b.ui.unmount()
  return b.line
}

test('両方を済ませ、その後に変更が無ければ「済み」と出し、下の帯も残す', async ($, on) => {
  stub(on, newWorld())
  await mainTurn($)
  for (const s of SURFACES) {
    const b = await band($, s)
    expect(b.line).toBe('done レビュー（今の変更まで見ている） · done ガイド（今の変更まで読んでいる）')
    expect(b.below).toBe('BELOW')
    await b.ui.unmount()
  }
})

test('記録した tree と今の作業ツリーが違えば「後で変更がある」、比べられなければ「照合できない」', async ($, on) => {
  const w = newWorld({ diffExit: { [TREE_S]: 1, [TREE_G]: 128 } })
  stub(on, w)
  expect(await lineAfterTurn($)).toBe('stale レビュー（後で変更がある） · stale ガイド（今の変更と照合できない）')
})

test('--staged の self-review は index と比べる', async ($, on) => {
  const w = newWorld({ diffExit: { [TREE_S]: 1 } })
  w.files[SELF] = selfRecord({ scope: 'index' })
  stub(on, w)
  expect(await lineAfterTurn($)).toBe('done レビュー（今の変更まで見ている） · done ガイド（今の変更まで読んでいる）')
  expect(w.calls.some(c => c.join(' ') === `git --no-optional-locks diff --quiet --cached ${TREE_S} --`)).toBe(true)
})

test('tree を作れなかった review-guide の記録は head で比べる', async ($, on) => {
  const w = newWorld()
  w.files[GUIDE] = guideRecord({ tree: undefined })
  stub(on, w)
  expect(await lineAfterTurn($)).toBe('done レビュー（今の変更まで見ている） · done ガイド（今の変更まで読んでいる）')
  w.head = 'd'.repeat(40)
  expect(await lineAfterTurn($)).toBe('done レビュー（今の変更まで見ている） · stale ガイド（後でコミットがある）')
})

test('片方だけ記録があれば、もう片方は「まだ」', async ($, on) => {
  const w = newWorld()
  delete w.files[GUIDE]
  stub(on, w)
  expect(await lineAfterTurn($)).toBe('done レビュー（今の変更まで見ている） · todo ガイド（まだ）')
  w.files[GUIDE] = guideRecord()
  delete w.files[SELF]
  expect(await lineAfterTurn($)).toBe('todo レビュー（まだ） · done ガイド（今の変更まで読んでいる）')
})

test('記録が無い・別ブランチ・壊れている・detached HEAD・git でないなら出さない', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  const cases: [string, () => void][] = [
    ['記録が無い', () => { w.files = {} }],
    ['別ブランチの記録', () => { w.files = { [SELF]: selfRecord({ branch: 'feat/old' }), [GUIDE]: guideRecord({ branch: 'feat/old' }) } }],
    ['branch の無い古い記録', () => { w.files = { [SELF]: selfRecord({ branch: undefined }), [GUIDE]: guideRecord({ branch: undefined }) } }],
    ['壊れた JSON・版違い', () => { w.files = { [SELF]: '{x', [GUIDE]: guideRecord({ schema: 2 }) } }],
    ['detached HEAD', () => { w.branch = 'HEAD' }],
    ['git の外', () => { w.notGit = true }],
  ]
  for (const [name, setup] of cases) {
    Object.assign(w, newWorld(), { calls: [], notGit: false })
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
  expect((await band($)).line).toBeUndefined()
  await mainTurn($)
  expect(w.calls.length).toBe(3)
})

test('説明を開いたまま記録の無いブランチへ移ると、説明の行も消える', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  await mainTurn($)
  const b = await band($)
  await b.ui.press({ key: 'toggle-status-detail' })
  expect(await b.ui.find({ type: 'Text', text: /^レビュー: / })).toBeDefined()
  await b.ui.unmount()
  w.files = {}
  await mainTurn($)
  const idle = await band($)
  expect(await idle.ui.find({ type: 'Text', text: /^レビュー: / })).toBeUndefined()
  await idle.ui.unmount()
})

test('隠すと消え、回し直して記録が新しくなるとまた出る', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  await mainTurn($)
  const b = await band($)
  await b.ui.press({ key: 'hide-status-line' })
  await b.ui.unmount()
  expect(await lineAfterTurn($)).toBeUndefined()
  w.files[SELF] = selfRecord({ reviewed_at: '2026-12-07T02:00:00Z' })
  expect(await lineAfterTurn($)).toBe('done レビュー（今の変更まで見ている） · done ガイド（今の変更まで読んでいる）')
})

test('self-review の回数と、読み合わせで入れた変更を出す（GitHub issue #685）', async ($, on) => {
  const TREE_W = 'f'.repeat(40)
  const walkthrough = { files: 3, added: 12, deleted: 4, tree: TREE_W, closed_at: '2026-12-07T03:00:00Z' }
  // 読み順を記録した後に変わっていても、締めた時点の tree と同じなら ✓
  const w = newWorld({ diffExit: { [TREE_G]: 1 } })
  w.files[SELF] = selfRecord({ runs: { 'feat/old': 9, 'feat/x': 2 } })
  w.files[GUIDE] = guideRecord({ walkthrough })
  stub(on, w)
  expect(await lineAfterTurn($)).toBe('done レビュー（今の変更まで見ている · 2 回） · done ガイド（今の変更まで読んでいる · 読み合わせで 3 ファイル +12 −4）')
  w.diffExit[TREE_W] = 1
  expect(await lineAfterTurn($)).toBe('done レビュー（今の変更まで見ている · 2 回） · stale ガイド（後で変更がある · 読み合わせで 3 ファイル +12 −4）')
  w.diffExit = {}
  w.files[GUIDE] = guideRecord({ walkthrough: { ...walkthrough, files: 0, added: 0, deleted: 0 } })
  expect(await lineAfterTurn($)).toBe('done レビュー（今の変更まで見ている · 2 回） · done ガイド（今の変更まで読んでいる · 読み合わせの変更なし）')
})

test('読み合わせで作ったファイルを git add した後も、中身が同じなら済みのまま', async ($, on) => {
  const TREE_ADDED = '9'.repeat(40)
  const walkthrough = { files: 1, added: 1, deleted: 0, tree: TREE_G, tree_added: TREE_ADDED, closed_at: 't' }
  const w = newWorld({ files: { [GUIDE]: guideRecord({ walkthrough }) } })
  stub(on, w)
  const text = '読み合わせで 1 ファイル +1 −0'
  w.diffExit = { [TREE_G]: 1 }
  expect(await lineAfterTurn($)).toBe(`todo レビュー（まだ） · done ガイド（今の変更まで読んでいる · ${text}）`)
  w.diffExit = { [TREE_G]: 1, [TREE_ADDED]: 1 }
  expect(await lineAfterTurn($)).toBe(`todo レビュー（まだ） · stale ガイド（後で変更がある · ${text}）`)
})

test('回数・読み合わせの欄が無い・壊れている記録は、その欄だけを出さない', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  for (const runs of [undefined, null, 3, [], { 'feat/old': 2 }, { 'feat/x': '2' }, { 'feat/x': -1 }, { 'feat/x': 1.5 }]) {
    w.files[SELF] = selfRecord({ runs })
    expect(await lineAfterTurn($), JSON.stringify(runs)).toBe('done レビュー（今の変更まで見ている） · done ガイド（今の変更まで読んでいる）')
  }
  const ok = { files: 1, added: 1, deleted: 0, tree: TREE_G, closed_at: 't' }
  for (const walkthrough of [null, 'x', { ...ok, tree: 'zz' }, { ...ok, files: undefined }, { ...ok, added: '1' }, { ...ok, deleted: null }]) {
    w.files[GUIDE] = guideRecord({ walkthrough })
    expect(await lineAfterTurn($), JSON.stringify(walkthrough)).toBe('done レビュー（今の変更まで見ている） · done ガイド（今の変更まで読んでいる）')
  }
})

test('隠した帯は、読み合わせを締めるとまた出る', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  await mainTurn($)
  const b = await band($)
  await b.ui.press({ key: 'hide-status-line' })
  await b.ui.unmount()
  w.files[GUIDE] = guideRecord({ walkthrough: { files: 0, added: 0, deleted: 0, tree: TREE_G, closed_at: '2026-12-07T03:00:00Z' } })
  expect(await lineAfterTurn($)).toBe('done レビュー（今の変更まで見ている） · done ガイド（今の変更まで読んでいる · 読み合わせの変更なし）')
})

test('名前と信号だけを出し、説明はカーソルを乗せるまで隠す（GitHub issue #831）', async ($, on) => {
  stub(on, newWorld({ diffExit: { [TREE_G]: 1 } }))
  await mainTurn($)
  const b = await band($, 'desktop')
  const box = async (key: string) => await b.ui.find({ key })
  expect((await box('signal:done:レビュー'))?.text).toContain('レビュー')
  expect((await box('signal:stale:ガイド'))?.text).toContain('ガイド')
  for (const [name, text] of [['レビュー', '今の変更まで見ている'], ['ガイド', '後で変更がある']]) {
    expect((await box(`detail:${name}`))?.text).toBe(text)
    const hidden = (await b.ui.findAll({ type: 'Box' })).filter(x => x.props.display === 'none' && x.text === text)
    expect(hidden.length, name).toBe(1)
  }
  // 色だけに頼らず、信号の中の印も変える
  const svgs = (await b.ui.findAll({ type: 'Svg' })).map(x => [x.props.alt, /fill="(#[0-9a-f]+)"/.exec(String(x.props.source))?.[1]])
  expect(svgs).toEqual([['✓', '#2e9e5b'], ['⚠', '#e0a100']])
  expect(await b.ui.find({ key: 'toggle-status-detail' })).toBeUndefined()
  await b.ui.unmount()
})

test('ターミナルでは色付きの記号で出し、ボタンで説明を開ける', async ($, on) => {
  stub(on, newWorld())
  await mainTurn($)
  const b = await band($)
  expect(await b.ui.findAll({ type: 'Svg' })).toEqual([])
  expect((await b.ui.find({ key: 'signal:done:レビュー' }))?.text).toMatch(/^✓レビュー/)
  const open = async () => (await b.ui.findAll({ type: 'Text', text: /^(レビュー|ガイド): / })).map(x => x.text)
  expect(await open()).toEqual([])
  await b.ui.press({ key: 'toggle-status-detail' })
  expect(await open()).toEqual(['レビュー: 今の変更まで見ている', 'ガイド: 今の変更まで読んでいる'])
  await b.ui.press({ key: 'toggle-status-detail' })
  expect(await open()).toEqual([])
  await b.ui.unmount()
})

test('記録の無いブランチでは、つなぐ相手がいるときだけ「まだ」の信号を渡す', async ($, on) => {
  const partner = { type: 'Box', props: { key: 'status-line:v1' }, children: [{ type: 'Text', props: {}, children: ['BELOW'] }] }
  let isPartner = true
  on('ui.render', { component: 'AbovePrompt' }, (_$, e, next) => (isPartner ? (partner as never) : next(e)))
  stub(on, newWorld({ files: {} }))
  await mainTurn($)
  const tones = async () => {
    const b = await band($)
    const rows = (await b.ui.findAll({ type: 'Box' })).map(readSignalRow).filter(r => r?.isIdle)
    await b.ui.unmount()
    return rows.map(r => r?.signals.map(x => x.tone))
  }
  expect(await tones()).toEqual([['todo', 'todo']])
  isPartner = false
  expect(await tones()).toEqual([])
})

test('レビューの実行中は進み具合の帯だけを出し、その帯を隠すと信号に戻る', async ($, on) => {
  const w = newWorld()
  stub(on, w)
  on('clock.now', () => ({ value: 1 }))
  on('tool.call', () => ({ result: { stdout: '', stderr: '', interrupted: false }, text: '' }) as never)
  await mainTurn($)
  await $.tool.call({ tool: 'Bash', command: 'bash "/p/scripts/review-timing.sh" start' } as never)
  const b = await band($)
  expect(await b.ui.find({ type: 'Text', text: /トリアージ中/ })).toBeDefined()
  expect(b.row).toBeNull()
  await b.ui.press({ key: 'hide-progress' })
  await b.ui.unmount()
  expect((await band($)).line).toBe('done レビュー（今の変更まで見ている） · done ガイド（今の変更まで読んでいる）')
})

test('parseSelfRecord / parseGuideRecord / treeCheck / reviewSignals', () => {
  expect(parseSelfRecord(selfRecord({ reviewed_tree: TREE_S.toUpperCase() }))).toBeNull()
  expect(parseSelfRecord(selfRecord({ reviewed_tree: 'e'.repeat(64) }))?.tree).toBe('e'.repeat(64))
  expect(parseSelfRecord('[]')).toBeNull()
  expect(parseGuideRecord(guideRecord({ tree: '', head: 'HEAD' }))).toBeNull()
  expect(parseGuideRecord(guideRecord({ tree: 'zz' }))?.tree).toBe('')
  expect([treeCheck(0), treeCheck(1), treeCheck(128), treeCheck(-1)]).toEqual(['fresh', 'changed', 'unknown', 'unknown'])
  expect(reviewSignals({ self: null, guide: null, runs: null, walkthrough: null, key: '' }).map(x => x.tone)).toEqual(['todo', 'todo'])
})

test('記録の無い行は、つなぐ相手がいなければ帯から取り除く', async ($, on) => {
  const line = (plugin: string, record: string, isIdle: boolean) => ({
    plugin,
    tree: { type: 'Box', props: { key: `status-line:${record}` }, children: [{ type: 'Box', props: { key: 'signals', ...(isIdle ? { display: 'none' } : {}) }, children: [] }] },
  })
  const other = { plugin: 'issue-workflow', tree: { type: 'Text', props: {}, children: ['ISSUE'] } }
  let passed: string[] = []
  on('ui.render', { component: 'AbovePromptList' }, (_$, e) => {
    passed = e.props.rows.map(r => r.plugin)
    return { type: 'Text', props: {}, children: ['LIST'] } as never
  })
  const cases: [unknown[], string[]][] = [
    [[line('code-review', '|', true), other], ['issue-workflow']],
    [[line('code-review', 's1|', false), other], ['code-review', 'issue-workflow']],
    [[line('code-review', '|', true), line('dev-workflow', 'v1', false)], ['code-review', 'dev-workflow']],
    [[other], ['issue-workflow']],
  ]
  for (const [rows, want] of cases) {
    const ui = await $.ui.mount({ plugin: 'code-review', surface: 'desktop', component: 'AbovePromptList', props: { rows, hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 10, bodyColumns: 100, scroll: { offset: 0, bodyRows: 10 }, view: {} } } as never)
    await ui.unmount()
    expect(passed).toEqual(want)
  }
})

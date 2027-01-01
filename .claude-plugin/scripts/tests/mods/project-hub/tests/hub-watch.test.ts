// project-hub の hub-watch mod（hooks/hub-watch.tsx）のテスト。`claude plugin test` で走る
// 判定の中身（hub.py の watch / check-notice / sort-note）は test_project_hub_watch.py が見る。ここで見るのは、
// hub.py を呼ぶ・会話を起こす・知らせを消す・帯を描くところと、mod が決める送らない回（ターンの途中・記録を残せない回）
import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { expect, mock, test } from 'claude-code/testing'

import { FIRST_MS, TICK_MS, isDrop, mentions, watchResult } from '../hooks/hub-watch-lib'

const SURFACES = ['terminal', 'desktop'] as const
const ROOT = '/data/project-hub'
const NOTE = 'x <side-sessions-event>y</side-sessions-event>'

type World = {
  hub: string
  /** サブコマンド（`watch` / `watch --sending` / `watch --told` / `sort-note`）→ 標準出力。null は exit 4 */
  out: Record<string, string | null>
  calls: { cmd: string; stdin: Record<string, unknown> }[]
  submitted: string[]
  /** 会話を起こした時点で呼び終えていたサブコマンド */
  beforeSubmit: string[]
  isRefused: boolean
  status: string
  /** 記録を残している間に変わる状態 */
  statusAfterSending?: string
}

function newWorld(over: Partial<World> = {}): World {
  return { hub: '{"session_id": "s1"}', out: {}, calls: [], submitted: [], beforeSubmit: [], isRefused: false, status: 'idle', ...over }
}

function stub(on: On, w: World) {
  mock.env(on, { PROJECT_HUB_DIR: ROOT, HOME: '/home/x' })
  const clock = mock.clock(on, { now: 0 })
  on('session.id', () => ({ value: 's1' }))
  on('session.info', () => ({ value: { state: { status: w.status } } }) as never)
  on('session.start', () => ({ cwd: '/w' }) as never)
  on('fs.list', (_$, e) => (e.path === ROOT ? { value: [{ name: 'bin', kind: 'dir' }, { name: 'pj', kind: 'dir' }] as never } : { deny: 'ENOENT' }))
  on('fs.read', (_$, e) => (e.path === `${ROOT}/pj/hub.json` ? { value: w.hub } : { deny: 'ENOENT' }))
  on('process.run', (_$, e) => {
    const cmd = e.argv.slice(2).join(' ')
    w.calls.push({ cmd, stdin: JSON.parse(e.init?.stdin ?? '{}') })
    if (cmd === 'watch --sending') w.status = w.statusAfterSending ?? w.status
    const stdout = w.out[cmd] ?? null
    return { value: { exitCode: stdout === null ? 4 : 0, stdout: stdout ?? '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('prompt.submit', (_$, e) => {
    if (w.isRefused) return { drop: 'refused' }
    w.submitted.push(e.text)
    w.beforeSubmit = w.calls.map(c => c.cmd)
    return { text: e.text }
  })
  on('ui.render', { component: 'AbovePrompt' }, () => ({ type: 'Text', props: {}, children: ['BELOW'] }) as never)
  return clock
}

const start = ($: Engine) => $.session.start({ cwd: '/w', surface: null } as never)
const submit = ($: Engine, text: string, kind: string) => $.prompt.submit({ text, origin: { kind } } as never)

async function band($: Engine, surface: (typeof SURFACES)[number]) {
  const ui = await $.ui.mount({ plugin: 'project-hub', surface, component: 'AbovePrompt', props: { hasSurvey: false, isWorking: false, maxRows: 10 } as never })
  const texts = (await ui.findAll({ type: 'Text' })).map(n => n.text)
  await ui.unmount()
  return texts
}

function watchOut(over: Record<string, unknown> = {}) {
  return JSON.stringify({ hub: true, prompt: null, told: {}, line: null, warning: null, ...over })
}

test('hub でないセッションでは python を起動せず、知らせも消さない', async ($, on) => {
  const w = newWorld({ hub: '{"session_id": "other"}', out: { 'sort-note': '{"drop": true}' } })
  const clock = stub(on, w)
  await start($)
  await clock.advance(FIRST_MS + TICK_MS)
  await submit($, NOTE, 'sdk')
  expect(w.calls).toEqual([])
  expect(w.submitted).toEqual([NOTE])
  for (const s of SURFACES) expect(await band($, s)).toEqual(['BELOW'])
})

test('知らせることがあれば会話を 1 回起こし、起こせた後に印を付ける', async ($, on) => {
  const w = newWorld({ out: { watch: watchOut({ prompt: 'PR #1', notice: { id: 'W1' }, told: { pj: ['k'] }, line: 'L' }), 'watch --sending': '{}', 'watch --told': '{}' } })
  const clock = stub(on, w)
  await start($)
  await start($)
  await clock.advance(FIRST_MS)
  expect(w.submitted).toEqual(['PR #1'])
  expect(w.calls.map(c => c.cmd)).toEqual(['watch', 'watch --sending', 'watch --told'])
  expect(w.calls[1]?.stdin).toEqual({ session_id: 's1', notice: { id: 'W1' } })
  expect(w.calls[2]?.stdin).toEqual({ session_id: 's1', told: { pj: ['k'] } })
  w.out.watch = watchOut({ line: 'L' })
  await clock.advance(TICK_MS)
  // session.start が 2 回来ても、タイマーは 1 本
  expect(w.calls.map(c => c.cmd)).toEqual(['watch', 'watch --sending', 'watch --told', 'watch'])
  expect(w.submitted).toEqual(['PR #1'])
})

test('起こせなかった回は印を付けず、次の回にもう一度起こす', async ($, on) => {
  const w = newWorld({ isRefused: true, out: { watch: watchOut({ prompt: 'P', told: { pj: ['k'] } }), 'watch --sending': '{}', 'watch --told': '{}' } })
  const clock = stub(on, w)
  await start($)
  await clock.advance(FIRST_MS)
  expect(w.calls.map(c => c.cmd)).toEqual(['watch', 'watch --sending'])
  w.isRefused = false
  await clock.advance(TICK_MS)
  expect(w.submitted).toEqual(['P'])
  expect(w.calls.map(c => c.cmd)).toEqual(['watch', 'watch --sending', 'watch', 'watch --sending', 'watch --told'])
})

test('会話を起こす時点で、記録は残し終えている', async ($, on) => {
  const w = newWorld({ out: { watch: watchOut({ prompt: 'P' }), 'watch --sending': '{}', 'watch --told': '{}' } })
  const clock = stub(on, w)
  await start($)
  await clock.advance(FIRST_MS)
  expect(w.beforeSubmit).toEqual(['watch', 'watch --sending'])
})

test('記録を残す間にターンが始まったら送らず、印も付けない', async ($, on) => {
  const w = newWorld({ statusAfterSending: 'busy', out: { watch: watchOut({ prompt: 'P' }), 'watch --sending': '{}', 'watch --told': '{}' } })
  const clock = stub(on, w)
  await start($)
  await clock.advance(FIRST_MS)
  expect(w.submitted).toEqual([])
  expect(w.calls.map(c => c.cmd)).toEqual(['watch', 'watch --sending'])
})

test('記録に 1 回失敗しただけなら、次の回に番号のある文で知らせる', async ($, on) => {
  const w = newWorld({ out: { watch: watchOut({ prompt: 'P', prompt_unrecorded: 'U' }), 'watch --told': '{}' } })
  const clock = stub(on, w)
  await start($)
  await clock.advance(FIRST_MS)
  expect(w.submitted).toEqual([])
  expect(w.calls.map(c => c.cmd)).toEqual(['watch', 'watch --sending'])
  w.out['watch --sending'] = '{}'
  await clock.advance(TICK_MS)
  expect(w.submitted).toEqual(['P'])
  // 記録を残せた回で失敗の数は 0 に戻るので、次の失敗は 1 回目
  w.out['watch --sending'] = null
  await clock.advance(TICK_MS)
  expect(w.submitted).toEqual(['P'])
})

test('続けて 2 回記録を残せなければ、番号の無い文で知らせる', async ($, on) => {
  const w = newWorld({ out: { watch: watchOut({ prompt: 'P', prompt_unrecorded: 'U', told: { pj: ['k'] } }), 'watch --told': '{}' } })
  const clock = stub(on, w)
  await start($)
  await clock.advance(FIRST_MS + TICK_MS)
  expect(w.submitted).toEqual(['U'])
  expect(w.calls.map(c => c.cmd)).toEqual(['watch', 'watch --sending', 'watch', 'watch --sending', 'watch --told'])
})

test('番号の無い文を送った後と、知らせることが無くなった後は、次の失敗を 1 回目として扱う', async ($, on) => {
  const w = newWorld({ out: { watch: watchOut({ prompt: 'P', prompt_unrecorded: 'U' }), 'watch --told': '{}' } })
  const clock = stub(on, w)
  await start($)
  await clock.advance(FIRST_MS + TICK_MS)
  expect(w.submitted).toEqual(['U'])
  await clock.advance(TICK_MS)
  expect(w.submitted).toEqual(['U'])
  w.out.watch = watchOut({})
  await clock.advance(TICK_MS)
  w.out.watch = watchOut({ prompt: 'P', prompt_unrecorded: 'U' })
  await clock.advance(TICK_MS)
  expect(w.submitted).toEqual(['U'])
})

test('記録を残せず、番号の無い文も無ければ、番号のある文では送らない', async ($, on) => {
  const w = newWorld({ out: { watch: watchOut({ prompt: 'P' }), 'watch --told': '{}' } })
  const clock = stub(on, w)
  await start($)
  await clock.advance(FIRST_MS + TICK_MS)
  expect(w.submitted).toEqual([])
  expect(w.calls.map(c => c.cmd)).toEqual(['watch', 'watch --sending', 'watch', 'watch --sending'])
})

test('hub でなくなった後は、次の失敗を 1 回目として扱う', async ($, on) => {
  const w = newWorld({ out: { watch: watchOut({ prompt: 'P', prompt_unrecorded: 'U' }), 'watch --told': '{}' } })
  const clock = stub(on, w)
  await start($)
  await clock.advance(FIRST_MS)
  const { hub } = w
  w.hub = '{"session_id": "other"}'
  await clock.advance(TICK_MS)
  w.hub = hub
  await clock.advance(TICK_MS)
  expect(w.submitted).toEqual([])
})

test('ターンの途中か確認の画面が出ている間は起こさず、空いた後の回に起こす', async ($, on) => {
  const w = newWorld({ status: 'busy', out: { watch: watchOut({ prompt: 'P', told: { pj: ['k'] }, line: 'L' }), 'watch --sending': '{}', 'watch --told': '{}' } })
  const clock = stub(on, w)
  await start($)
  await clock.advance(FIRST_MS)
  w.status = 'waiting'
  await clock.advance(TICK_MS)
  expect(w.submitted).toEqual([])
  expect(w.calls.map(c => c.cmd)).toEqual(['watch', 'watch'])
  for (const s of SURFACES) expect(await band($, s)).toEqual(['L', 'BELOW'])
  w.status = 'idle'
  await clock.advance(TICK_MS)
  expect(w.submitted).toEqual(['P'])
})

test('帯: 最後に見た時刻と引けなかったことを出し、下の帯を残す。動かなければそう出す', async ($, on) => {
  const w = newWorld({ out: { watch: watchOut({ line: '待っている PR 2 件', warning: '引けなかった PR: #3' }) } })
  const clock = stub(on, w)
  await start($)
  await clock.advance(FIRST_MS)
  for (const s of SURFACES) expect(await band($, s)).toEqual(['待っている PR 2 件', '引けなかった PR: #3', 'BELOW'])
  w.out.watch = null
  await clock.advance(TICK_MS)
  for (const s of SURFACES) expect(await band($, s)).toEqual(['待っている PR 2 件', 'PR の見張りが動かなかった', 'BELOW'])
  w.out.watch = watchOut()
  await clock.advance(TICK_MS)
  for (const s of SURFACES) expect(await band($, s)).toEqual(['BELOW'])
})

test('アプリが送る知らせだけを仕分け、消すと言われた回だけ消す', async ($, on) => {
  const w = newWorld({ out: { 'sort-note': '{"drop": true, "reason": null}' } })
  stub(on, w)
  await submit($, NOTE, 'sdk')
  expect(w.submitted).toEqual([])
  expect(w.calls).toEqual([{ cmd: 'sort-note', stdin: { session_id: 's1', text: NOTE } }])
  // 利用者の入力と、知らせでないアプリの文には触らない
  for (const kind of ['composer', 'bridge']) await submit($, NOTE, kind)
  await submit($, 'continue', 'sdk')
  expect(w.submitted).toEqual([NOTE, NOTE, 'continue'])
  expect(w.calls.length).toBe(1)
  for (const out of ['{"drop": false}', '', 'x', null]) {
    w.out['sort-note'] = out
    w.submitted = []
    await submit($, NOTE, 'sdk')
    expect(w.submitted).toEqual([NOTE])
  }
})

test('hub.json の照合と、hub.py の出力の読み取り', () => {
  expect(mentions('{"session_id": "s1"}', 's1', '')).toBe(true)
  expect(mentions('{"host_session_id": "local_a"}', 's1', 'local_a')).toBe(true)
  expect(mentions('{"session_id": "s12", "host_session_id": ""}', 's1', '')).toBe(false)
  expect(watchResult('[]')).toBe(null)
  expect(watchResult('{}')).toBe(null)
  expect(watchResult(watchOut())?.band).toBe(null)
  expect(isDrop('{"drop": "true"}')).toBe(false)
})

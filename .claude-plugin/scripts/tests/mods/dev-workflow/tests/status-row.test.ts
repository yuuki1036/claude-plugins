// 「済ませたか」の帯を 1 行に並べる mod（hooks/status-row.tsx）のテスト。`claude plugin test` で走る
import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { expect, test } from 'claude-code/testing'

const SURFACES = ['terminal', 'desktop'] as const
const text = (t: string) => ({ type: 'Text', props: {}, children: [t] })
const status = (plugin: string, t: string) => ({ plugin, tree: { type: 'Box', props: { key: 'status-line', flexDirection: 'column' }, children: [text(t)] } })
const other = (plugin: string, t: string) => ({ plugin, tree: { type: 'Box', props: { flexDirection: 'column' }, children: [text(t)] } })

/** engine の代わりに、渡された行を縦に積む。next に渡った行の組を控える */
function stack(on: On) {
  const calls: string[][] = []
  on('ui.render', { component: 'AbovePromptList' }, (_$, e) => {
    calls.push(e.props.rows.map(r => r.plugin))
    return { type: 'Box', props: { flexDirection: 'column' }, children: e.props.rows.map(r => r.tree) } as never
  })
  return calls
}

async function mount($: Engine, surface: (typeof SURFACES)[number], rows: unknown[]) {
  return $.ui.mount({ plugin: 'dev-workflow', surface, component: 'AbovePromptList', props: { rows, hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 10, bodyColumns: 100, scroll: { offset: 0, bodyRows: 10 }, view: {} } } as never)
}

test('目印のある行だけを横に並べ、ほかの帯は下に残す', async ($, on) => {
  const calls = stack(on)
  for (const surface of SURFACES) {
    calls.length = 0
    const ui = await mount($, surface, [status('code-review', 'REVIEW'), other('issue-workflow', 'ISSUE'), status('dev-workflow', 'VERIFY')])
    expect(calls).toEqual([['code-review'], ['dev-workflow'], ['issue-workflow']])
    const row = await ui.find({ key: 'status-row' })
    expect(row?.text).toContain('REVIEW')
    expect(row?.text).toContain('VERIFY')
    expect(row?.text).not.toContain('ISSUE')
    expect((await ui.find({ type: 'Text', text: 'ISSUE' }))?.text).toBe('ISSUE')
    await ui.unmount()
  }
})

test('並べる行が 1 つ以下なら、engine の並べ方のまま', async ($, on) => {
  const calls = stack(on)
  for (const rows of [[status('dev-workflow', 'VERIFY'), other('issue-workflow', 'ISSUE')], [other('issue-workflow', 'ISSUE')], []]) {
    calls.length = 0
    const ui = await mount($, 'terminal', rows)
    expect(calls).toEqual([rows.map(r => r.plugin)])
    await ui.unmount()
  }
})

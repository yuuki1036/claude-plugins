// 工程の信号を 1 本につなぐ mod（hooks/status-row.tsx）のテスト。`claude plugin test` で走る
//
// 行の形（key の約束）は、描く側の関数を使わずにここで組み立てる
import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { expect, test } from 'claude-code/testing'

const SURFACES = ['terminal', 'desktop'] as const
const text = (t: string) => ({ type: 'Text', props: {}, children: [t] })
const box = (props: Record<string, unknown>, ...children: unknown[]) => ({ type: 'Box', props, children })
type Sig = [tone: string, name: string, detail: string]

function status(plugin: string, record: string, signals: Sig[], isIdle = false) {
  const cells = signals.map(([tone, name, detail]) => box({ key: `signal:${tone}:${name}` }, text(name), box({ display: 'none' }, box({ key: `detail:${name}` }, text(detail)))))
  return { plugin, tree: box({ key: `status-line:${record}`, flexDirection: 'column' }, box({ key: 'signals', ...(isIdle ? { display: 'none' } : {}) }, ...cells)) }
}
const other = (plugin: string, t: string) => ({ plugin, tree: box({ flexDirection: 'column' }, text(t)) })

const VERIFY = status('dev-workflow', 'v1', [['fail', '動作確認', '失敗'], ['todo', 'PR', 'まだ無い']])
const REVIEW = status('code-review', 'r1', [['done', 'レビュー', '2 回'], ['stale', 'ガイド', '後で変更がある']])
const ISSUE = other('issue-workflow', 'ISSUE')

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

async function signals($: Engine, rows: unknown[], surface: (typeof SURFACES)[number] = 'terminal') {
  const ui = await mount($, surface, rows)
  const keys = (await ui.findAll({ type: 'Box' })).map(b => String(b.props.key ?? ''))
  await ui.unmount()
  return keys.filter(k => k.startsWith('signal:')).map(k => k.slice('signal:'.length))
}

test('行の順によらずレビュー・ガイド・動作確認・PR の順につなぎ、ほかの帯は下に残す', async ($, on) => {
  const calls = stack(on)
  const want = ['done:レビュー', 'stale:ガイド', 'fail:動作確認', 'todo:PR']
  for (const surface of SURFACES) {
    calls.length = 0
    expect(await signals($, [VERIFY, ISSUE, REVIEW], surface)).toEqual(want)
    expect(await signals($, [REVIEW, VERIFY], surface)).toEqual(want)
    expect(calls).toEqual([['issue-workflow'], []])
  }
  const ui = await mount($, 'terminal', [VERIFY, ISSUE, REVIEW])
  expect((await ui.find({ type: 'Text', text: 'ISSUE' }))?.text).toBe('ISSUE')
  // 線は信号の間にだけ引く
  expect((await ui.findAll({ type: 'Text', text: '──' })).length).toBe(3)
  await ui.unmount()
})

test('説明は信号ごとの Box の中に隠し、その信号に乗せたときだけ出す', async ($, on) => {
  stack(on)
  type Node = { props?: Record<string, unknown>; hover?: Record<string, unknown>; children?: unknown[] }
  const ui = await mount($, 'desktop', [REVIEW, VERIFY])
  for (const [key, detail] of [['signal:done:レビュー', '2 回'], ['signal:todo:PR', 'まだ無い']]) {
    const children = ((await ui.find({ key: key as string })) as Node | undefined)?.children as Node[]
    const hidden = children.filter(c => c.props?.display === 'none')
    expect(hidden.length, key).toBe(1)
    // 自分に key があると、隠れた自分自身に乗せたときの指定になり、出せない
    expect([hidden[0]?.props?.key, hidden[0]?.hover], key).toEqual([undefined, { display: 'flex' }])
    expect(JSON.stringify(hidden[0]), key).toContain(detail as string)
  }
  await ui.unmount()
})

test('記録の無い行の信号は、ほかの行に記録があるときだけ「まだ」で出す', async ($, on) => {
  stack(on)
  const idleReview = status('code-review', '', [['todo', 'レビュー', 'まだ'], ['todo', 'ガイド', 'まだ']], true)
  const idlePr = status('dev-workflow', '|', [['todo', 'PR', 'まだ無い']], true)
  expect(await signals($, [idleReview, VERIFY])).toEqual(['todo:レビュー', 'todo:ガイド', 'fail:動作確認', 'todo:PR'])
  expect(await signals($, [REVIEW, idlePr])).toEqual(['done:レビュー', 'stale:ガイド', 'todo:PR'])
  expect(await signals($, [idleReview, idlePr, ISSUE])).toEqual([])
  expect(await signals($, [idleReview])).toEqual([])
})

test('片方のプラグインの行だけでも出し、信号の行が無ければ engine の並べ方のまま', async ($, on) => {
  const calls = stack(on)
  expect(await signals($, [VERIFY, ISSUE])).toEqual(['fail:動作確認', 'todo:PR'])
  calls.length = 0
  for (const rows of [[ISSUE], []]) expect(await signals($, rows)).toEqual([])
  expect(calls).toEqual([['issue-workflow'], []])
})

test('隠すと 1 本ごと消え、どれかの記録が新しくなるとまた出る', async ($, on) => {
  stack(on)
  const ui = await mount($, 'terminal', [REVIEW, VERIFY, ISSUE])
  await ui.press({ key: 'hide-status-line' })
  expect((await ui.find({ type: 'Text', text: 'ISSUE' }))?.text).toBe('ISSUE')
  await ui.unmount()
  expect(await signals($, [REVIEW, VERIFY])).toEqual([])
  // レビューの実行中は code-review の行が抜ける
  expect(await signals($, [VERIFY, ISSUE])).toEqual([])
  // 抜けている間に隠し直しても、レビューの後に戻った行で帯を出さない
  const NEW_VERIFY = status('dev-workflow', 'v2', [['done', '動作確認', '画面']])
  const during = await mount($, 'terminal', [NEW_VERIFY])
  await during.press({ key: 'hide-status-line' })
  await during.unmount()
  expect(await signals($, [REVIEW, NEW_VERIFY])).toEqual([])
  expect((await signals($, [status('code-review', 'r2', [['done', 'レビュー', '3 回']]), VERIFY])).length).toBe(3)
})

test('ターミナルでは、ボタンで全部の説明を開ける', async ($, on) => {
  stack(on)
  const ui = await mount($, 'terminal', [REVIEW, VERIFY])
  await ui.press({ key: 'toggle-status-detail' })
  expect((await ui.findAll({ type: 'Text', text: /^.+: / })).map(t => t.text)).toEqual(['レビュー: 2 回', 'ガイド: 後で変更がある', '動作確認: 失敗', 'PR: まだ無い'])
  await ui.unmount()
})

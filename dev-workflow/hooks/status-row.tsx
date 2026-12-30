// status-row: 工程の信号の行（code-review のレビュー・ガイドと、このプラグインの動作確認・PR）を 1 本につなぐ mod
//
// 帯は既定では 1 プラグイン 1 行で積まれる（GitHub issue #685）。つなぐ行は、プラグイン名ではなく行の key で見分ける
// （形は status-signal.tsx の冒頭）。行を横に置くだけだと、行の間に線が無く「隠す」も
// 行ごとに出るので、信号を読み取って 1 行に描き直す（GitHub issue #831）。AbovePromptList の無い版の Claude Code ではこの hook が呼ばれず、積まれたままになる
import { atom, read, update } from 'claude-code'
import type { On } from 'claude-code'

import { readSignalRow, signalRow } from './status-signal'

/** 隠したときの、行ごとの記録の印。この中に無い印の行（新しい記録）が来ると、また出る */
const hiddenKeys = atom({ plugin: 'dev-workflow', key: 'statusRowHidden' } as const, null)
const isOpen = atom({ plugin: 'dev-workflow', key: 'statusRowOpen' } as const, false)

export function registerStatusRow(on: On) {
  on('ui.render', { component: 'AbovePromptList' }, async ($, e, next) => {
    const rows = e.props.rows.map(row => ({ row, status: readSignalRow(row.tree) }))
    // 工程の順に並べる。このプラグインの動作確認と PR は、レビューの後
    const order = (plugin: string) => (plugin === $.plugin.name ? 1 : 0)
    const status = rows
      .flatMap(r => (r.status === null ? [] : [{ plugin: r.row.plugin, ...r.status }]))
      .sort((a, b) => order(a.plugin) - order(b.plugin))
    if (status.length === 0) return next(e)
    const below = await next({ ...e, props: { ...e.props, rows: rows.filter(r => r.status === null).map(r => r.row) } })
    const recordKey = status.map(s => s.recordKey).join('+')
    // 行ごとに比べる。レビューの実行中は code-review の行が抜けるので、つないだ印で比べると隠した帯がまた出る
    const idOf = (s: { plugin: string; recordKey: string }) => `${s.plugin}|${s.recordKey}`
    const hidden = (await read($, hiddenKeys)) ?? []
    if (status.every(s => s.isIdle || hidden.includes(idOf(s)))) return below
    return signalRow(e.surface, $.ui.resolve(e), status.flatMap(s => s.signals), {
      recordKey,
      isIdle: false,
      isOpen: await read($, isOpen),
      below,
      onToggle: () => update($, isOpen, v => !v),
      // 今は抜けている行（レビューの実行中の code-review）の印は、前のものを残す
      onHide: () =>
        update($, hiddenKeys, v => [...(v ?? []).filter(h => !status.some(s => h.startsWith(`${s.plugin}|`))), ...status.map(idOf)]),
    })
  })
}

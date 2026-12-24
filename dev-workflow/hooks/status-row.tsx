// status-row: 「済ませたか」の帯（code-review の self-review・review-guide と、このプラグインの動作確認）を 1 行に並べる mod
//
// 帯は既定では 1 プラグイン 1 行で積まれる（GitHub issue #685）。並べてよい行は、プラグイン名ではなく行の一番外の Box に
// 付けた key（status-line）で見分ける。AbovePromptList の無い版の Claude Code ではこの hook が呼ばれず、積まれたままになる
import type { On } from 'claude-code'

const STATUS_KEY = 'status-line'

export function isStatusRow(tree: unknown): boolean {
  return (tree as { props?: { key?: unknown } } | null)?.props?.key === STATUS_KEY
}

export function registerStatusRow(on: On) {
  on('ui.render', { component: 'AbovePromptList' }, async ($, e, next) => {
    const rows = e.props.rows.filter(r => isStatusRow(r.tree))
    if (rows.length < 2) return next(e)
    const rest = e.props.rows.filter(r => !rows.includes(r))
    const { Box } = $.ui.resolve(e)
    // 渡された行そのものしか next に渡せないので、1 行ずつ描かせて横に置く
    const cells = []
    for (const r of rows) cells.push(await next({ ...e, props: { ...e.props, rows: [r] } }))
    const below = rest.length === 0 ? null : await next({ ...e, props: { ...e.props, rows: rest } })
    return (
      <Box flexDirection="column">
        <Box key="status-row" columnGap={2} flexWrap="wrap">
          {cells}
        </Box>
        {below}
      </Box>
    )
  })
}

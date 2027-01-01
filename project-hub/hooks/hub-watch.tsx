// hub-watch: hub のセッションで、待っている PR を見張り、することの無い知らせでターンを始めない mod（GitHub issue #822）
//
// 判定はすべて scripts/hub.py（watch / sort-note）にあり、ここは hub.py を呼ぶ・会話を起こす・
// 知らせを消す・帯を描くだけ。例外は 2 つで、ターンの途中なら送らないことと、
// 記録を残せない回に送るかどうかは、ここで決める。連絡・マージ・トラッカーへの書き込みはしない。どの失敗でも、知らせは消さずにモデルへ渡す
import { atom, read, update } from 'claude-code'
import type { EngineInterface, On } from 'claude-code'

import { FIRST_MS, TICK_MS, isDrop, mentions, watchResult } from './hub-watch-lib'

const band = atom({ plugin: 'project-hub', key: 'watchBand' } as const, null)

async function hubPy($: EngineInterface, args: string[], payload: Record<string, unknown>, timeoutMs: number): Promise<string | null> {
  try {
    const stdin = JSON.stringify({ session_id: await $.session.id(), ...payload })
    const r = await $.process.run(['python3', `${$.plugin.root}/scripts/hub.py`, ...args], { stdin, timeoutMs })
    return r.exitCode === 0 ? r.stdout : null
  } catch {
    return null
  }
}

/** hub でないセッションで python を起動しないための下見 */
async function mayBeHub($: EngineInterface): Promise<boolean> {
  try {
    const configDir = (await $.env.get('CLAUDE_CONFIG_DIR')) || `${(await $.env.get('HOME')) ?? ''}/.claude`
    const root = (await $.env.get('PROJECT_HUB_DIR')) || `${configDir}/project-hub`
    const id = await $.session.id()
    const host = (await $.env.get('CLAUDE_CODE_HOST_SESSION_ID')) ?? ''
    for (const e of await $.fs.list(root)) {
      const text = await $.fs.read(`${root}/${e.name}/hub.json`).catch(() => '')
      if (typeof text === 'string' && mentions(text, id, host)) return true
    }
  } catch {
    // 置き場所が無い（project-hub を使っていない）
  }
  return false
}

async function isIdle($: EngineInterface): Promise<boolean> {
  const info = await $.session.info().catch(() => null)
  // 状態が分からない版では、知らせないより重なるほうを選ぶ
  return (info?.state?.status ?? 'idle') === 'idle'
}

async function watch($: EngineInterface, recording: { misses: number }) {
  if (!(await mayBeHub($))) {
    recording.misses = 0
    await update($, band, () => null)
    return
  }
  const out = await hubPy($, ['watch'], {}, TICK_MS - 60_000)
  const r = out === null ? null : watchResult(out)
  if (r === null) {
    await update($, band, b => ({ line: b?.line ?? null, warning: 'PR の見張りが動かなかった' }))
    return
  }
  await update($, band, () => r.band)
  if (r.prompt === null) {
    // 失敗の数を残すと、後の別の知らせが 1 回目の失敗で番号の無い文になる
    recording.misses = 0
    return
  }
  // ターンの途中に送ると、そのターンで hub が処理し終えたことを、後からもう一度知らせる。次の回に回す
  if (!(await isIdle($))) return
  // 送った後に記録すると、先に始まったターンの照合が「記録が無い」になる
  const isRecorded = (await hubPy($, ['watch', '--sending'], { notice: r.notice }, 30_000)) !== null
  // 番号の無い文は本物と確かめられないので、1 回目の失敗では送らず次の回にやり直し、続けて失敗したときだけ送る
  recording.misses = isRecorded ? 0 : recording.misses + 1
  // 記録を残す間に、ターンが始まっていることもある
  if (recording.misses === 1 || !(await isIdle($))) return
  // 記録の無い番号を付けた文は照合に通らないので、番号の無い文が無ければ送らない
  const text = isRecorded ? r.prompt : r.unrecorded
  if (text === null) return
  const sent = await $.prompt.submit({ text })
  // 起こせなかった回は印を付けず、次の回にもう一度知らせる
  if (sent.drop !== undefined) return
  recording.misses = 0
  await hubPy($, ['watch', '--told'], { told: r.told }, 30_000)
}

export function registerHubWatch(on: On) {
  let isStarted = false
  let isRunning = false
  const recording = { misses: 0 }

  on('session.start', async ($, e, next) => {
    const r = await next(e)
    // compaction などでもう一度来ても、タイマーを重ねない
    if (isStarted) return r
    isStarted = true
    const tick = () => {
      if (isRunning) return
      isRunning = true
      void watch($, recording)
        .catch(() => undefined)
        .finally(() => {
          isRunning = false
        })
    }
    $.clock.after(FIRST_MS, tick)
    $.clock.every(TICK_MS, tick)
    return r
  })

  // アプリが送る知らせ（sdk）だけを見る（利用者の入力は composer・bridge）
  on('prompt.submit', async ($, e, next) => {
    if (e.origin?.kind !== 'sdk' || !e.text.includes('<side-sessions-event>') || !(await mayBeHub($))) return next(e)
    const out = await hubPy($, ['sort-note'], { text: e.text }, 10_000)
    if (out !== null && isDrop(out)) return { drop: 'project-hub: 作業の途中だと伝えるだけの知らせ' }
    return next(e)
  })

  // 他のプラグインの帯の上に重ねる（next を呼ばずに返すと、下の帯が消える）
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const below = await next(e)
    const b = await read($, band)
    if (b === null || e.props.hasSurvey) return below
    const { Box, Text } = $.ui.resolve(e)
    return (
      <Box flexDirection="column">
        <Box gap={1}>
          {b.line !== null && (
            <Text dimColor wrap="truncate-end">
              {b.line}
            </Text>
          )}
          {b.warning !== null && (
            <Text color="warning" wrap="truncate-end">
              {b.warning}
            </Text>
          )}
        </Box>
        {below}
      </Box>
    )
  })
}

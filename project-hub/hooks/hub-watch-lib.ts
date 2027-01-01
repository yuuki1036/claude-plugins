// hub-watch mod の純粋な部分（hub.json の照合と、hub.py の出力の読み取り）
import type { WatchBand } from '../types'

/** 見張りの間隔。hub.py の WATCH_ALIVE（見張りが止まったとみなすまでの時間）はこの 3 倍 */
export const TICK_MS = 5 * 60_000
/** 開いた直後の 1 回目まで。SessionStart hook が開き直した hub を付け替えるのを待つ */
export const FIRST_MS = 30_000

/** hub.json の文面が、このセッションか Desktop の会話の ID を含むか（一致の判定は hub.py がする） */
export function mentions(hub: string, sessionId: string, host: string): boolean {
  return [sessionId, host].some(id => id !== '' && hub.includes(`"${id}"`))
}

export type WatchResult = {
  hub: boolean
  prompt: string | null
  /** 記録を続けて 2 回残せなかったときに、prompt の代わりに送る文（照合番号が無い） */
  unrecorded: string | null
  /** `hub.py watch --sending` にそのまま渡す記録 */
  notice: unknown
  told: Record<string, string[]>
  band: WatchBand | null
}

function object(text: string): Record<string, unknown> | null {
  try {
    const v: unknown = JSON.parse(text)
    return typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Record<string, unknown>) : null
  } catch {
    return null
  }
}

const str = (v: unknown) => (typeof v === 'string' && v !== '' ? v : null)

/** `hub.py watch` の出力。読めなければ null */
export function watchResult(stdout: string): WatchResult | null {
  const o = object(stdout)
  if (o === null || typeof o.hub !== 'boolean') return null
  const line = str(o.line)
  const warning = str(o.warning)
  return {
    hub: o.hub,
    prompt: str(o.prompt),
    unrecorded: str(o.prompt_unrecorded),
    notice: o.notice ?? null,
    told: (o.told ?? {}) as Record<string, string[]>,
    band: line === null && warning === null ? null : { line, warning },
  }
}

/** `hub.py sort-note` の出力が、消してよいとはっきり言っているか */
export function isDrop(stdout: string): boolean {
  return object(stdout)?.drop === true
}

// verify-band mod の純粋な部分（記録の読み取りと帯の文の組み立て）。$ に触れないので単体で試せる
import type { VerifyBand } from '../types'

/** frontmatter の key: value（issue-workflow の issue-band-lib と同じ読み方。プラグイン間で import しないので複製） */
export function frontmatter(text: string): Record<string, string> {
  const lines = text.split(/\r?\n/)
  if (lines[0]?.trim() !== '---') return {}
  const out: Record<string, string> = {}
  for (const line of lines.slice(1)) {
    if (line.trim() === '---') break
    const m = /^([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$/.exec(line)
    if (!m) continue
    const raw = (m[2] ?? '').trim()
    const quoted = /^(["'])(.*?)\1(\s+#.*)?$/.exec(raw)
    out[m[1] as string] = quoted ? (quoted[2] ?? '') : raw.replace(/\s+#(\s.*)?$/, '').trim()
  }
  return out
}

export type Verification = {
  /** pass / fail / blocked。書いていない古い記録は '' */
  result: string
  head: string
  /** 帯に出す環境（browser · port · checkout · ログインしたユーザー） */
  env: string
  /** 新しい記録が来たら隠した帯をまた出すための印 */
  at: string
}

const RESULTS = new Set(['pass', 'fail', 'blocked'])
const NULLISH = new Set(['', 'null', 'none', '~'])

/** ui-verify の verify が書く `.claude/verification/<branch>.md`。branch が今と違えば null */
export function parseVerification(text: string, branch: string): Verification | null {
  const fm = frontmatter(text)
  if (fm.shared_state_type !== 'verification' || fm.branch !== branch) return null
  // 帯に出す値は repo のファイル由来（コミットされた記録を読むこともある）なので、制御文字（C0・DEL・C1）を落として長さを切る
  const value = (k: string) => {
    const v = (fm[k] ?? '').replace(/[\u0000-\u001f\u007f-\u009f]/g, '').slice(0, 80)
    return NULLISH.has(v) ? '' : v
  }
  const port = value('dev_port')
  const env = [value('browser'), port === '' ? '' : `port ${port}`, value('checkout'), value('signed_in_as')].filter(s => s !== '')
  // head が hash でない記録は比べられないので、無いものとして扱う（「その後にコミットあり」と出さない）
  const head = /^[0-9a-f]{7,64}$/i.test(value('head')) ? value('head') : ''
  return { result: RESULTS.has(value('result')) ? value('result') : '', head, env: env.join(' · '), at: value('last_updated') }
}

/** `.claude/.ui-verify-pending` の 1 行目（ui-change-reminder.sh が書く 3 値）。それ以外は '' */
export function parseFlag(text: string): string {
  const v = (text.split(/\r?\n/)[0] ?? '').trim()
  return v === 'unverified' || v === 'verified-local' || v === 'verified-snap' ? v : ''
}

/** 記録の head が今の HEAD と同じか。短い sha が書かれることがあるので 7 桁以上の前方一致で見る */
export function sameHead(recorded: string, current: string): boolean {
  const r = recorded.toLowerCase()
  return /^[0-9a-f]{7,64}$/.test(r) && current.toLowerCase().startsWith(r)
}

/** `<branch>` の `/` はそのままディレクトリになる（pr-creator の step 4 と同じ置き場。dir はその cwd） */
export function verificationPath(dir: string, branch: string): string {
  return `${dir}/.claude/verification/${branch}.md`
}

const FLAG_TEXT: Record<string, string> = { unverified: '未', 'verified-snap': 'snap で済み', 'verified-local': '目視で済み' }

/** 帯の 1 行。記録も flag も無ければ null */
export function verifyLine(b: VerifyBand): string | null {
  if (b.record === null) return b.flag === '' ? null : `動作確認: ${FLAG_TEXT[b.flag]}`
  const r = b.record
  const head = `動作確認: 済み${r.result === '' ? '' : ` ${r.result}`}${b.isCommittedAfter ? '（その後にコミットあり）' : ''}`
  return [head, r.env, b.flag === 'unverified' ? 'UI の変更が未確認' : ''].filter(s => s !== '').join(' · ')
}

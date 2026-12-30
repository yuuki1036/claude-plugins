// verify-band mod の純粋な部分（記録の読み取りと信号の組み立て）。$ に触れないので単体で試せる
import type { VerifyBand } from '../types'
import type { Signal } from './status-signal'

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
  /** 説明に出す環境（browser · port · checkout · ログインしたユーザー） */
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
  // head が hash でない記録は比べられないので、無いものとして扱う（「後でコミットがある」と出さない）
  const head = /^[0-9a-f]{7,64}$/i.test(value('head')) ? value('head') : ''
  return { result: RESULTS.has(value('result')) ? value('result') : '', head, env: env.join(' · '), at: value('last_updated') }
}

/** `.claude/.ui-verify-pending`（形の正本は scripts/ui-verify-flag.sh）。知らない状態は unverified に寄せる。古い形は branch が '' */
export function parseFlag(text: string): { status: string; at: string; branch: string; head: string; changedAt: string } {
  const [status = '', at = '', branch = '', head = '', changedAt = ''] = text.split(/\r?\n/).map(s => s.trim())
  const isVerified = status === 'verified-local' || status === 'verified-snap'
  return { status: isVerified ? status : 'unverified', at, branch, head, changedAt }
}

/** 今のブランチから見た印の状態。別のブランチの印と、ブランチの分からない印（古い形）は 'other-branch' */
export function flagState(flag: { status: string; branch: string }, branch: string): string {
  return flag.branch === branch ? flag.status : 'other-branch'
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

const FLAG_TEXT: Record<string, string> = { 'verified-snap': '画面を撮っただけで、合否の記録が無い', 'verified-local': '目で見たという申告だけで、合否の記録が無い' }
const RESULT_TEXT: Record<string, string> = { pass: '画面を操作して確かめた', fail: '失敗', blocked: '実行できなかった' }

/** 動作確認の信号。記録も印も無ければ null（出さない） */
export function verifySignal(b: VerifyBand): Signal | null {
  const name = '動作確認'
  const join = (...notes: string[]) => notes.filter(s => s !== '').join(' · ')
  const committed = b.isCommittedAfter ? '後でコミットがある' : ''
  if (b.record === null) {
    if (b.flag === '') return null
    const text = FLAG_TEXT[b.flag]
    if (text === undefined) return { name, tone: 'todo', detail: 'まだ' }
    return { name, tone: 'stale', detail: join(text, b.isUiChangedAfter ? '後で画面の変更がある' : '', committed) }
  }
  const { result, env } = b.record
  const isUnverified = b.flag === 'unverified' || b.isUiChangedAfter
  // 確認した内容をコミットしただけでも head は進むので、コミットだけなら緑のまま説明に添える
  const tone = result === 'fail' ? 'fail' : isUnverified || result !== 'pass' ? 'stale' : 'done'
  // 実行できなかった回は印を書き換えないので、確認の前の変更でも unverified のまま
  const change = !isUnverified ? '' : result === 'blocked' && !b.isUiChangedAfter ? '画面の変更が未確認' : '後で画面の変更がある'
  return { name, tone, detail: join(RESULT_TEXT[result] ?? '合否の記録が無い', change, committed, env) }
}

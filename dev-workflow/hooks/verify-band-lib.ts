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
  /** どこまで起動したか（full / backend / screen）。書いていない古い記録は '' */
  scope: string
  head: string
  /** 確かめたときの内容（scripts/verify-scope.sh --snapshot）。無い古い記録は '' */
  tree: string
  /** 説明に出す環境（browser · port · checkout · ログインしたユーザー） */
  env: string
  /** 新しい記録が来たら隠した帯をまた出すための印 */
  at: string
}

const RESULTS = new Set(['pass', 'fail', 'blocked'])
const SCOPES = new Set(['full', 'backend', 'screen'])
const NULLISH = new Set(['', 'null', 'none', '~'])

/** ui-verify の verify と backend が書く `.claude/verification/<branch>.md`。branch が今と違えば null */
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
  const tree = /^[0-9a-f]{40,64}$/.test(value('tree')) ? value('tree') : ''
  const known = (set: Set<string>, k: string) => (set.has(value(k)) ? value(k) : '')
  return { result: known(RESULTS, 'result'), scope: known(SCOPES, 'scope'), head, tree, env: env.join(' · '), at: value('last_updated') }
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

/** scripts/verify-scope.sh の出力。読めない値は unknown（確かめる側に倒す） */
export function parseScope(text: string): { need: 'ui' | 'backend' | 'none' | 'unknown'; hasApp: boolean; changedAfter: 'yes' | 'no' | 'unknown' } {
  const value = (k: string) => new RegExp(`^${k}=(.*)$`, 'm').exec(text)?.[1] ?? ''
  const need = value('NEED')
  const after = value('CHANGED_AFTER')
  return {
    need: need === 'ui' || need === 'backend' || need === 'none' ? need : 'unknown',
    hasApp: value('APP') !== 'no',
    changedAfter: after === 'yes' || after === 'no' ? after : 'unknown',
  }
}

/** 確かめた範囲が変更に足りないときの説明。足りていれば '' */
export function scopeGap(scope: string, need: VerifyBand['need']): string {
  if (scope === 'full' || (scope === 'backend' && need === 'backend')) return ''
  if (scope === 'backend') return need === 'ui' ? '画面からは確かめていない' : '変更に要る範囲を判定できない'
  if (scope === 'screen') return 'バックエンドと DB までは確かめていない'
  return 'どこまで起動したかの記録が無い'
}

/** `<branch>` の `/` はそのままディレクトリになる（pr-creator の step 4 と同じ置き場。dir はその cwd） */
export function verificationPath(dir: string, branch: string): string {
  return `${dir}/.claude/verification/${branch}.md`
}

const FLAG_TEXT: Record<string, string> = { 'verified-snap': '画面を撮っただけで、合否の記録が無い', 'verified-local': '目で見たという申告だけで、合否の記録が無い' }
const PASS_TEXT: Record<string, string> = { full: '画面から通して確かめた', backend: 'バックエンドを起動して確かめた' }
const RESULT_TEXT: Record<string, string> = { pass: '画面を操作して確かめた', fail: '失敗', blocked: '実行できなかった' }

/** 動作確認の信号。確かめるものが無い回は、呼ぶ側が中身ごと null にしている */
export function verifySignal(b: VerifyBand): Signal {
  const name = '動作確認'
  const join = (...notes: string[]) => notes.filter(s => s !== '').join(' · ')
  const committed = b.isCommittedAfter ? '後でコミットがある' : ''
  if (b.record === null) {
    const text = FLAG_TEXT[b.flag]
    if (text === undefined) return { name, tone: 'todo', detail: 'まだ' }
    return { name, tone: 'stale', detail: join(text, b.isUiChangedAfter ? '後で画面の変更がある' : '', committed) }
  }
  const { result, scope, env } = b.record
  const gap = result === 'pass' ? scopeGap(scope, b.need) : ''
  const text = (result === 'pass' ? PASS_TEXT[scope] : undefined) ?? RESULT_TEXT[result] ?? '合否の記録が無い'
  // 確かめた内容と比べられた回は、それだけで決める。印は画面のファイルの編集しか見ず、元に戻した変更も残る
  const isCompared = b.changedAfter !== 'unknown'
  const isChanged = isCompared ? b.changedAfter === 'yes' : b.flag === 'unverified' || b.isUiChangedAfter
  // 確認した内容をコミットしただけでも head は進むので、コミットだけなら緑のまま説明に添える
  const tone = result === 'fail' ? 'fail' : isChanged || result !== 'pass' || gap !== '' ? 'stale' : 'done'
  // 実行できなかった回と backend の確認は印を書き換えないので、印に残る変更が確認の前か後かを言えない
  const isUndated = scope === 'backend' || (result === 'blocked' && !b.isUiChangedAfter)
  const change = !isChanged ? '' : isCompared ? '後で変更がある' : isUndated ? '画面の変更が未確認' : '後で画面の変更がある'
  return { name, tone, detail: join(text, gap, change, isCompared ? '' : committed, env) }
}

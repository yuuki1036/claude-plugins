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

const FLAG_TEXT: Record<string, string> = { 'verified-snap': 'snap を実施', 'verified-local': '目視したと申告' }

const TREE_RE = /^[0-9a-f]{40}$|^[0-9a-f]{64}$/

export type TestRecord = { tree: string; at: string; runs: { tool: string; result: string }[] }

/** scripts/test-run-record.sh が書く claude-test-run.json。別のブランチのもの・読めないものは null */
export function parseTestRecord(text: string, branch: string): TestRecord | null {
  let r: Record<string, unknown> | null = null
  try {
    r = JSON.parse(text) as Record<string, unknown> | null
  } catch {
    return null
  }
  if (r === null || typeof r !== 'object' || r.schema !== 1 || r.branch !== branch) return null
  if (typeof r.tree !== 'string' || !TREE_RE.test(r.tree) || !Array.isArray(r.runs)) return null
  const runs = (r.runs as ({ tool?: unknown; result?: unknown } | null)[]).flatMap(x =>
    typeof x?.tool === 'string' && typeof x.result === 'string' ? [{ tool: x.tool.replace(/[\u0000-\u001f\u007f-\u009f]/g, '').slice(0, 40), result: x.result }] : [],
  )
  return runs.length === 0 ? null : { tree: r.tree, at: typeof r.at === 'string' ? r.at : '', runs }
}

/** 帯の 1 項目。印は ✓ 済み / ✗ 失敗 / ⚠ 変更後は未確認・実行できなかった（blocked）・照合できない / • 実施したが合否の記録が無い / ○ 未 */
export type BandPart = { mark: '✓' | '✗' | '⚠' | '•' | '○'; text: string }

function withNotes(text: string, notes: string[]): string {
  const n = notes.filter(s => s !== '')
  return n.length === 0 ? text : `${text}（${n.join(' · ')}）`
}

function screenPart(b: VerifyBand): BandPart | null {
  const committed = b.isCommittedAfter ? 'その後にコミットあり' : ''
  if (b.record === null) {
    if (b.flag === '') return null
    const text = FLAG_TEXT[b.flag]
    if (text === undefined) return { mark: '○', text: '画面 未' }
    return { mark: b.isUiChangedAfter ? '⚠' : '•', text: withNotes(`画面 ${text}`, ['記録なし', b.isUiChangedAfter ? 'その後に UI の変更あり' : '', committed]) }
  }
  const { result, env } = b.record
  const isUnverified = b.flag === 'unverified' || b.isUiChangedAfter
  // 確認した内容をコミットしただけでも head は進むので、コミットだけなら ✓ のまま注記する
  const mark = result === 'fail' ? '✗' : isUnverified || result === 'blocked' ? '⚠' : result === '' ? '•' : '✓'
  return { mark, text: withNotes(`画面 ${result === '' ? '済み' : result}`, [isUnverified ? 'UI の変更が未確認' : '', committed, env]) }
}

function testPart(t: NonNullable<VerifyBand['tests']>): BandPart {
  const has = (r: string) => t.runs.some(x => x.result === r)
  const result = has('fail') ? 'fail' : t.runs.every(x => x.result === 'pass') ? 'pass' : ''
  // 失敗したときは、失敗した道具だけを出す
  const tools = [...new Set(t.runs.filter(x => result !== 'fail' || x.result === 'fail').map(x => x.tool))]
  const stale = t.check === 'fresh' ? '' : t.check === 'changed' ? '変更後は未実施' : '照合できない'
  const mark = result === 'fail' ? '✗' : stale !== '' ? '⚠' : result === 'pass' ? '✓' : '•'
  return { mark, text: withNotes(`自動テスト ${result === '' ? '実施' : result}`, [result === '' ? '合否は不明' : '', stale, tools.join(' · ')]) }
}

/** 帯に並べる項目。記録も印も無ければ空 */
export function verifyParts(b: VerifyBand): BandPart[] {
  return [screenPart(b), b.tests === null ? null : testPart(b.tests)].filter((p): p is BandPart => p !== null)
}

// PR の信号の純粋な部分（gh の答えの読み取りと信号の組み立て）。$ に触れないので単体で試せる
import type { PrState, PullRequest } from '../types'
import type { Signal } from './status-signal'

export const PR_FIELDS = 'number,state,isDraft,headRefOid,isCrossRepository,headRepositoryOwner,statusCheckRollup'

// 失敗・取り消し・後の実行に置き換わった失敗の見分けは、project-hub/scripts/hub.py の stopped_checks と同じ基準の複製（プラグイン間で
// import しないため）。一致は tests/ci-rollup-cases.ts の組を、pr-signal.test.ts と test_project_hub_scripts.py の
// test_ci_judgement_matches_the_pr_signal の両方に通して確かめる
const CI_FAILED = new Set(['FAILURE', 'ERROR', 'TIMED_OUT', 'ACTION_REQUIRED', 'STARTUP_FAILURE'])
const CI_PASSED = new Set(['SUCCESS', 'NEUTRAL', 'SKIPPED'])
const CI_NOT_RUN = new Set(['CANCELLED', 'SKIPPED', 'STALE'])

type Check = Record<string, unknown>

const runId = (c: Check) => /\/actions\/runs\/(\d+)(?:\/|$)/.exec(String(c.detailsUrl ?? ''))?.[1]

/** 始まっていないチェックの startedAt は空か 0001 年。まだ始まっていなければ最も新しいとみなし、終わったのに時刻が無ければ比べない */
function startedAt(c: Check): string {
  const at = String(c.startedAt ?? '')
  return /^(?!0001)\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(at) ? at : c.status === 'COMPLETED' ? '' : '9999'
}

/** 同じ workflow の同じ名前のジョブが、同じ commit の別の実行で後から走ったか */
function hasNewerRun(c: Check, all: Check[]): boolean {
  const id = runId(c)
  const at = startedAt(c)
  if (id === undefined || at === '') return false
  return all.some(x => {
    const other = runId(x)
    const isSameJob = ['__typename', 'workflowName', 'name'].every(k => x[k] === c[k])
    return isSameJob && other !== undefined && other !== id && !CI_NOT_RUN.has(String(x.conclusion ?? '')) && startedAt(x) > at
  })
}

/** チェックは 2 種類ある（CheckRun は conclusion、StatusContext は state に結果が入る）。どの結果でもなければ終わっていない。取り消しは実行機の不足などでも付くので失敗と分け、GitHub が打ち切った STALE は見ない */
export function ciOf(rollup: unknown): PullRequest['ci'] {
  if (!Array.isArray(rollup) || rollup.length === 0) return 'none'
  const checks = rollup.map(c => (c ?? {}) as Check)
  const resultOf = (c: Check) => String(c.conclusion || c.state || '')
  const isBad = (r: string) => CI_FAILED.has(r) || r === 'CANCELLED'
  const results = checks.filter(c => resultOf(c) !== 'STALE' && !(isBad(resultOf(c)) && hasNewerRun(c, checks))).map(resultOf)
  if (results.some(r => CI_FAILED.has(r))) return 'fail'
  if (results.includes('CANCELLED')) return 'stopped'
  return results.every(r => CI_PASSED.has(r)) ? 'pass' : 'pending'
}

/** push 先の URL の持ち主（`git@host:owner/repo.git` / `https://host/owner/repo`）。読めなければ '' */
export function ownerOf(url: string): string {
  return /[:/]([^/:]+)\/[^/]+?\/?$/.exec(url.trim())?.[1] ?? ''
}

/**
 * ブランチの PR の一覧（JSON）。読めなければ undefined、PR が無ければ null。開いている PR を先に採る。
 * gh はブランチ名だけで絞るので、fork の PR は、持ち主が push 先（owners）のどれとも違えば他人の同名ブランチとして除く。
 * 本家の中の PR は、push していない remote もある回だけ同じように除く（remote が 1 つなら、改名した持ち主の古い URL でも自分の PR）
 */
export function parsePrList(text: string, owners: string[], hasOtherRemote: boolean): PullRequest | null | undefined {
  let list: unknown
  try {
    list = JSON.parse(text)
  } catch {
    return undefined
  }
  if (!Array.isArray(list)) return undefined
  if (list.length === 0) return null
  const prs = (list as (Record<string, unknown> | null)[]).filter(
    (p): p is Record<string, unknown> => typeof p?.number === 'number' && typeof p.state === 'string' && typeof p.headRefOid === 'string',
  )
  if (prs.length === 0) return undefined
  const known = owners.filter(o => o !== '').map(o => o.toLowerCase())
  const isMine = (p: Record<string, unknown>) => {
    const login = String((p.headRepositoryOwner as { login?: unknown } | null)?.login ?? '').toLowerCase()
    return known.includes(login) || (p.isCrossRepository !== true && (!hasOtherRemote || known.length === 0 || login === ''))
  }
  const mine = prs.filter(isMine)
  const p = mine.find(x => x.state === 'OPEN') ?? mine[0]
  if (p === undefined) return null
  return { number: p.number as number, state: p.state as string, isDraft: p.isDraft === true, head: p.headRefOid as string, ci: ciOf(p.statusCheckRollup) }
}

/**
 * PR の信号のもと。newCommits は PR の head より後のコミット数（数えられなければ null）。
 * 閉じた PR と、マージの後に自分のコミットを足したブランチは、次の PR がまだ無いものとして扱う
 */
export function prState(pr: PullRequest | null, newCommits: number | null, isDirty: boolean): Omit<PrState, 'branch' | 'root'> {
  const none = (detail: string) => ({ tone: 'todo' as const, detail, key: '', pull: pr })
  if (pr === null) return none('まだ無い')
  const id = `#${pr.number}`
  const key = [pr.number, pr.state, ...(pr.state === 'OPEN' && pr.ci === 'fail' ? ['ci-fail'] : [])].join(':')
  if (pr.state === 'MERGED') {
    if (newCommits !== null && newCommits > 0) return none(`まだ無い（${id} はマージ済み）`)
    return newCommits === null
      ? { tone: 'stale', detail: `${id} · マージ済み · 手元のコミットと照合できない`, key, pull: pr }
      : { tone: 'done', detail: `${id} · マージ済み`, key, pull: pr }
  }
  if (pr.state !== 'OPEN') return none(`まだ無い（${id} は閉じている）`)
  const notes = [
    pr.ci === 'fail' ? 'CI が失敗' : pr.ci === 'stopped' ? '取り消された CI がある' : '',
    pr.isDraft ? 'draft' : '',
    newCommits === null ? '手元のコミットと照合できない' : newCommits > 0 ? 'push していないコミットがある' : '',
    isDirty ? 'コミットしていない変更がある' : '',
  ].filter(s => s !== '')
  const tone = pr.ci === 'fail' ? 'fail' : notes.length > 0 ? 'stale' : 'done'
  if (notes.length === 0) notes.push('レビューできる')
  if (pr.ci === 'pending') notes.push('CI の実行中')
  return { tone, detail: [id, ...notes].join(' · '), key, pull: pr }
}

export function prSignal(s: PrState): Signal {
  return { name: 'PR', tone: s.tone, detail: s.detail }
}

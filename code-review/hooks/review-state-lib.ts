// review-state mod の純粋な部分（記録の読み取りと信号の組み立て）。$ に触れないので単体で試せる
import type { ReviewCheck, ReviewState, Walkthrough } from '../types'
import type { Signal } from './status-signal'

const TREE_RE = /^[0-9a-f]{40}$|^[0-9a-f]{64}$/
const SHA_RE = /^[0-9a-f]{40}$|^[0-9a-f]{64}$/

/** 記録 1 つ分。branch が無い記録（古い版）は、どのブランチのものか分からないので使わない */
export type CheckRecord = {
  branch: string
  /** 比べる tree。無ければ head を比べる（guide-order.sh が tree を作れなかった回） */
  tree: string
  /** 読み合わせで作ったファイルを git add した後に比べる tree。無ければ空 */
  treeAdded: string
  head: string
  /** tree を index と比べるか（self-review の `--staged` の回） */
  isIndex: boolean
  /** 新しい記録が来たら隠した帯をまた出すための印（記録した時刻） */
  at: string
}

export type SelfRecord = CheckRecord & {
  /** このブランチで回した回数。回数を持たない古い記録は null */
  runs: number | null
}

export type GuideRecord = CheckRecord & {
  /** 読み合わせで入れた変更。締めていない記録は null */
  walkthrough: Walkthrough | null
}

function object(text: string): Record<string, unknown> | null {
  try {
    const v: unknown = JSON.parse(text)
    return v !== null && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null
  } catch {
    return null
  }
}

function str(v: unknown): string {
  return typeof v === 'string' ? v : ''
}

function count(v: unknown): number | null {
  return typeof v === 'number' && Number.isInteger(v) && v >= 0 ? v : null
}

/** publish-review-event.sh が self-review の回に書く claude-self-review.json */
export function parseSelfRecord(text: string): SelfRecord | null {
  const r = object(text)
  if (r === null || r.schema !== 1) return null
  const branch = str(r.branch)
  const tree = str(r.reviewed_tree)
  if (branch === '' || !TREE_RE.test(tree)) return null
  const runs = r.runs !== null && typeof r.runs === 'object' ? count((r.runs as Record<string, unknown>)[branch]) : null
  return { branch, tree, treeAdded: '', head: str(r.head), isIndex: r.scope === 'index', at: str(r.reviewed_at), runs }
}

/**
 * guide-order.sh が書く claude-review-guide.json。tree を作れなかった記録は head で比べる。読み合わせを締めた記録は、
 * 締めた時点の tree を比べる（読み合わせで入れた修正は読んだ内容なので、「後で変更がある」に数えない）
 */
export function parseGuideRecord(text: string): GuideRecord | null {
  const r = object(text)
  if (r === null || r.schema !== 1) return null
  const branch = str(r.branch)
  const tree = TREE_RE.test(str(r.tree)) ? str(r.tree) : ''
  const head = SHA_RE.test(str(r.head)) ? str(r.head) : ''
  if (branch === '' || (tree === '' && head === '')) return null
  const w = r.walkthrough !== null && typeof r.walkthrough === 'object' ? (r.walkthrough as Record<string, unknown>) : null
  const [files, added, deleted] = [count(w?.files), count(w?.added), count(w?.deleted)]
  if (w === null || !TREE_RE.test(str(w.tree)) || files === null || added === null || deleted === null) {
    return { branch, tree, treeAdded: '', head, isIndex: false, at: str(r.created_at), walkthrough: null }
  }
  const treeAdded = TREE_RE.test(str(w.tree_added)) ? str(w.tree_added) : ''
  return { branch, tree: str(w.tree), treeAdded, head, isIndex: false, at: str(w.closed_at), walkthrough: { files, added, deleted } }
}

/** `git diff --quiet <tree>` の終了コード → 済み / 後で変更がある / 照合できない（tree が gc で消えた など） */
export function treeCheck(exitCode: number): ReviewCheck {
  if (exitCode === 0) return 'fresh'
  if (exitCode === 1) return 'changed'
  return 'unknown'
}

const STALE_TEXT: Record<Exclude<ReviewCheck, 'fresh'>, string> = {
  changed: '後で変更がある',
  committed: '後でコミットがある',
  unknown: '今の変更と照合できない',
}

function signal(name: string, c: ReviewCheck | null, fresh: string, note: string): Signal {
  if (c === null) return { name, tone: 'todo', detail: 'まだ' }
  const state = c === 'fresh' ? fresh : STALE_TEXT[c]
  return { name, tone: c === 'fresh' ? 'done' : 'stale', detail: note === '' ? state : `${state} · ${note}` }
}

/** 帯に並べる信号。回数や読み合わせの変更は説明（detail）に入れる */
export function reviewSignals(s: ReviewState): Signal[] {
  const w = s.walkthrough
  const fixes = w === null ? '' : w.files === 0 ? '読み合わせの変更なし' : `読み合わせで ${w.files} ファイル +${w.added} −${w.deleted}`
  return [
    signal('レビュー', s.self, '今の変更まで見ている', s.runs === null ? '' : `${s.runs} 回`),
    signal('ガイド', s.guide, '今の変更まで読んでいる', fixes),
  ]
}

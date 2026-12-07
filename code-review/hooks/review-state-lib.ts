// review-state mod の純粋な部分（記録の読み取りと帯の文の組み立て）。$ に触れないので単体で試せる
import type { ReviewCheck, ReviewState } from '../types'

const TREE_RE = /^[0-9a-f]{40}$|^[0-9a-f]{64}$/
const SHA_RE = /^[0-9a-f]{40}$|^[0-9a-f]{64}$/

/** 記録 1 つ分。branch が無い記録（古い版）は、どのブランチのものか分からないので使わない */
export type CheckRecord = {
  branch: string
  /** 比べる tree。無ければ head を比べる（guide-order.sh が tree を作れなかった回） */
  tree: string
  head: string
  /** tree を index と比べるか（self-review の `--staged` の回） */
  isIndex: boolean
  /** 新しい記録が来たら隠した帯をまた出すための印（記録した時刻） */
  at: string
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

/** publish-review-event.sh が self-review の回に書く claude-self-review.json */
export function parseSelfRecord(text: string): CheckRecord | null {
  const r = object(text)
  if (r === null || r.schema !== 1) return null
  const branch = str(r.branch)
  const tree = str(r.reviewed_tree)
  if (branch === '' || !TREE_RE.test(tree)) return null
  return { branch, tree, head: str(r.head), isIndex: r.scope === 'index', at: str(r.reviewed_at) }
}

/** guide-order.sh が書く claude-review-guide.json。tree を作れなかった記録は head で比べる */
export function parseGuideRecord(text: string): CheckRecord | null {
  const r = object(text)
  if (r === null || r.schema !== 1) return null
  const branch = str(r.branch)
  const tree = TREE_RE.test(str(r.tree)) ? str(r.tree) : ''
  const head = SHA_RE.test(str(r.head)) ? str(r.head) : ''
  if (branch === '' || (tree === '' && head === '')) return null
  return { branch, tree, head, isIndex: false, at: str(r.created_at) }
}

/** `git diff --quiet <tree>` の終了コード → 済み / 後に変更あり / 照合できない（tree が gc で消えた など） */
export function treeCheck(exitCode: number): ReviewCheck {
  if (exitCode === 0) return 'fresh'
  if (exitCode === 1) return 'changed'
  return 'unknown'
}

const CHECK_TEXT: Record<ReviewCheck, string> = {
  fresh: '済み',
  changed: '済み（後に変更あり）',
  committed: '済み（後にコミットあり）',
  unknown: '照合できない',
}

/** 帯の 1 行。どちらの記録も無ければ null（記録の無いブランチで毎回「未」と出さない） */
export function reviewLine(s: ReviewState): string | null {
  if (s.self === null && s.guide === null) return null
  const part = (label: string, c: ReviewCheck | null) => `${label} ${c === null ? '未' : CHECK_TEXT[c]}`
  return `レビュー: ${part('self-review', s.self)} · ${part('review-guide', s.guide)}`
}

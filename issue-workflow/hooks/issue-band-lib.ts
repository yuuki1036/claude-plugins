// issue-band mod の純粋な部分（frontmatter とチェックリストの読み取り、帯の文の組み立て）
import type { IssueBand } from '../types'

/** `---` で囲まれた先頭の frontmatter を key → 値にする（行末の ` # 注釈` と囲みの引用符は外す） */
export function frontmatter(text: string): Record<string, string> {
  const lines = text.split(/\r?\n/)
  if (lines[0]?.trim() !== '---') return {}
  const out: Record<string, string> = {}
  for (const line of lines.slice(1)) {
    if (line.trim() === '---') break
    const m = /^([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$/.exec(line)
    if (!m) continue
    const raw = (m[2] ?? '').trim()
    // 引用符で囲まれた値は中の ` # ` を注釈と見なさない
    const quoted = /^(["'])(.*?)\1(\s+#.*)?$/.exec(raw)
    out[m[1] as string] = quoted ? (quoted[2] ?? '') : raw.replace(/\s+#(\s.*)?$/, '').trim()
  }
  return out
}

/** 帯に出す作業モード。self（自分で進める）と未知の値は出さない */
export const WORK_MODE_LABEL: Record<string, string> = { 'feature-dev': 'feature-dev', lightweight: '軽量フロー' }

/**
 * `.claude/session-context.md`（issue-workflow:start が書き、`/feature-dev` を直接起動した回は feature-dev が
 * `issue_id` 無しの最小形を書く）のブランチ・Issue ID・作業モード。
 * `issue_id` が無ければ、作業モードを出せるときだけ返す
 */
export function sessionContext(text: string): { branch: string; issueId: string; workMode: string } | null {
  const fm = frontmatter(text)
  const branch = fm.branch ?? ''
  const issueId = fm.issue_id ?? ''
  // `constructor` などの Object の既定のキーを作業モードと取り違えない
  const workMode = Object.hasOwn(WORK_MODE_LABEL, fm.work_mode ?? '') ? (fm.work_mode as string) : ''
  if (branch === '') return null
  // ID はファイル名に入るので、英数字・`-`・`_` 以外を含む値は採らない
  if (issueId !== '' && !/^[A-Za-z0-9_-]+$/.test(issueId)) return null
  if (issueId === '' && workMode === '') return null
  return { branch, issueId, workMode }
}

/** scope_size ごとのタスク数の上限。正本は scripts/scope-size.py（mod から python を呼べないので複製し、一致は test_issue_workflow_scope_size.py が検証する） */
export const SCOPE_LIMIT: Record<string, number> = { small: 3, medium: 7, large: 15 }

/**
 * Issue ファイルの要約。チェックリストは `## 進捗` を優先し、無ければ `## 完了条件` を数える
 * （scripts/scope-size.py と同じ規則 / GitHub issue #179。両方を足すと移行途中のファイルで二重に数える）。
 * 一致は両方の実装が読む共有 fixture（tests の mods/issue-workflow/tests/scope-size-cases.ts）を通す
 * issue-band.test.ts と test_issue_workflow_scope_size.py の SharedCasesTest が検証する
 */
export function issueSummary(text: string, issueId: string, branch: string, workMode = ''): IssueBand {
  const fm = frontmatter(text)
  const heading = text.split(/\r?\n/).find(l => l.startsWith('# '))
  const title = heading ? heading.slice(2).replace(new RegExp(`^${issueId}:\\s*`), '').trim() : ''
  const count = { p: { done: 0, total: 0 }, d: { done: 0, total: 0 } }
  let sec: 'p' | 'd' | null = null
  for (const line of text.split(/\r?\n/)) {
    if (/^## 進捗\s*$/.test(line)) sec = 'p'
    else if (/^## 完了条件\s*$/.test(line)) sec = 'd'
    else if (line.startsWith('## ')) sec = null
    else if (sec) {
      const m = /^\s*-\s*\[([ xX])\]/.exec(line)
      if (m) {
        count[sec].total++
        if (m[1] !== ' ') count[sec].done++
      }
    }
  }
  const tasks = count.p.total > 0 ? count.p : count.d
  const scopeSize = fm.scope_size ?? ''
  return {
    issueId,
    workMode,
    title,
    status: fm.status ?? '',
    type: fm.type ?? '',
    branch,
    scopeSize,
    done: tasks.done,
    total: tasks.total,
    limit: SCOPE_LIMIT[scopeSize] ?? null,
  }
}

export function bandLine(b: IssueBand): string {
  const parts = [Object.hasOwn(WORK_MODE_LABEL, b.workMode) ? WORK_MODE_LABEL[b.workMode] : '', b.title ? `${b.issueId} ${b.title}` : b.issueId, b.status, b.type]
  if (b.total > 0) parts.push(`タスク ${b.done}/${b.total}`)
  parts.push(b.branch)
  return parts.filter(p => p !== '').join(' · ')
}

/** scope_size の上限を超えたときの 1 行。超えていなければ null（判定は scripts/scope-size.py の verdict=over と同じ。一致は共有 fixture の scope-size-cases.ts を通す issue-band.test.ts と SharedCasesTest が検証する） */
export function overLine(b: IssueBand): string | null {
  if (b.limit === null || b.total <= b.limit) return null
  return `⚠️ タスク ${b.total} 件が scope_size=${b.scopeSize} の上限 ${b.limit} を超えている（別 Issue に切り出すか scope_size を上げる / /issue-maintain）`
}

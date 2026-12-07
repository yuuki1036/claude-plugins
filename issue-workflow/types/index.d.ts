// issue-workflow の mod（hooks/issue-band.tsx）が $.state に置く値の型の契約

export type IssueBand = {
  /** `/feature-dev` を直接起動した回（session-context に issue_id が無い）は空 */
  issueId: string
  /** session-context の work_mode のうち帯に出すもの（feature-dev / lightweight）。それ以外は空 */
  workMode: string
  /** Issue ファイルの見出し `# <ID>: <タイトル>` のタイトル。ファイルが無ければ空 */
  title: string
  status: string
  type: string
  branch: string
  scopeSize: string
  /** `## 進捗`（無ければ `## 完了条件`）のチェックリストの済み / 全体 */
  done: number
  total: number
  /** scope_size のタスク数の上限。scope_size が無い・不明なら null */
  limit: number | null
}

declare module 'claude-code' {
  interface PluginState {
    'issue-workflow': { band: IssueBand | null; bandHidden: boolean }
  }
}

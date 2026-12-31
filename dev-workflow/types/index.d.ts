// dev-workflow の mod（hooks/worktree-gc.tsx / hooks/verify-band.tsx / hooks/status-row.tsx）が $.state に置く値の型の契約

/** scan.sh の 1 行（表示に使う分だけ取り出し、元の行は `line` にそのまま持つ） */
export type GcRow = {
  /** scan.sh が出した行そのもの。reap.sh にはこれを書き換えずに渡す（入力契約） */
  line: string
  repo: string
  path: string
  branch: string | null
  head: string | null
  kind: string
  verdict: 'reap' | 'keep'
  reasons: string[]
  /** `#<番号> <状態>`。PR が無ければ null */
  pr: string | null
  lastCommit: string | null
}

export type GcView = {
  rows: GcRow[]
  /** rows と同じ並び。reap の行だけが選べる */
  selected: boolean[]
  /** list: 選ぶ / dry: dry-run 済み（この選び方なら削除できる）/ running: 実行中 / done: 削除済み */
  phase: 'list' | 'dry' | 'running' | 'done'
  /** dry-run したときの選び方（selectionKey）。選び直したら list に戻す */
  dryKey: string
  /** dry-run / reap の出力 */
  output: string
  /** scan の前の fetch に失敗したリポなどの注記 */
  note: string
}

/** verify-band の帯の中身（hooks/verify-band.tsx） */
export type VerifyBand = {
  /** `.claude/verification/<branch>.md`。無い・別ブランチなら null */
  record: { result: string; scope: string; head: string; tree: string; env: string; at: string } | null
  /** 今のブランチから見た `.claude/.ui-verify-pending`（unverified / verified-local / verified-snap / other-branch）。無ければ '' */
  flag: string
  /** 変更に要る確認の範囲（scripts/verify-scope.sh の NEED）。none の回は帯の中身ごと null にする */
  need: 'ui' | 'backend' | 'unknown'
  /** 確認した内容（記録の tree）の後に、動作に関わる変更があるか。tree が無い・比べられない記録は unknown で、印と head から見る */
  changedAfter: 'yes' | 'no' | 'unknown'
  /** 記録（無ければ印）の head の後にコミットが進んだか。changedAfter が yes / no の回は見ずに false */
  isCommittedAfter: boolean
  /** 印が確認済みになった後に UI ファイルを変えたか。記録があって changedAfter が unknown の回は、別のブランチから持ち込んだ未コミットの UI の変更も含む */
  isUiChangedAfter: boolean
  /** 記録・印・後で変更があるか・範囲が足りているか のどれかが変わったら、隠した帯をまた出す。記録も印も無ければ '' */
  key: string
}

/** gh で読んだ PR のうち、信号に使う分 */
export type PullRequest = { number: number; state: string; isDraft: boolean; head: string; ci: 'none' | 'pending' | 'pass' | 'stopped' | 'fail' }

/** PR の信号（hooks/verify-band.tsx が読む） */
export type PrState = {
  /** 読んだときのブランチと作業ツリー */
  branch: string
  root: string
  tone: 'todo' | 'done' | 'stale' | 'fail'
  detail: string
  /** PR の番号・状態・CI が失敗しているか。変わったら隠した帯をまた出す。PR が無ければ '' */
  key: string
  /** 読めた PR。次に gh が失敗した回は、これと手元のコミットを比べ直す */
  pull: PullRequest | null
}

declare module 'claude-code' {
  interface PluginState {
    'dev-workflow': {
      gc: GcView | null
      verifyBand: VerifyBand | null
      pr: PrState | null
      verifyBandHidden: boolean
      verifyBandOpen: boolean
      statusRowHidden: string[] | null
      statusRowOpen: boolean
    }
  }
}

// review-state: 今の変更に対して self-review と review-guide を済ませたかを、プロンプトの上の帯に信号で出す mod
//
// review-progress はレビューの実行中しか帯を出さず、publish で消すので、済ませたことが帯に残らなかった
// （GitHub issue #574）。記録は作業ツリーごとの git dir にある 2 つのファイル（self-review は
// scripts/publish-review-event.sh が書く claude-self-review.json、review-guide は scripts/guide-order.sh が書く
// claude-review-guide.json）で、ここは読むだけ。記録した tree と今の作業ツリーを `git diff --quiet` で比べる。
//
// 読み直すのは session.start と main の turn.complete だけ（prompt.submit のたびに git を叩かない）。どちらも
// matcher の無いイベントで 1 プラグインに 1 度しか登録できず、$ は import をまたいで渡せない版がある（2.1.288 は
// 読み込みで拒否し、2.1.355 は渡せる）ので、2 つの handler はここに置き、guide-diff のコマンドの登録と review-progress の agent の完了もここで受ける
import { atom, read, update } from 'claude-code'
import type { EngineInterface, On } from 'claude-code'

import type { ReviewCheck, ReviewState } from '../types'
import { agentFinished } from './review-progress'
import { parseGuideRecord, parseSelfRecord, reviewSignals, treeCheck } from './review-state-lib'
import type { CheckRecord } from './review-state-lib'
import { readSignalRow, signalRow } from './status-signal'

const state = atom({ plugin: 'code-review', key: 'reviewState' } as const, null)
const isHidden = atom({ plugin: 'code-review', key: 'reviewStateHidden' } as const, false)
const isOpen = atom({ plugin: 'code-review', key: 'reviewStateOpen' } as const, false)
/** review-progress の帯の値（同じ key なので同じ値を指す。import した atom は update に渡せない） */
const progress = atom({ plugin: 'code-review', key: 'progress' } as const, null)
const isProgressHidden = atom({ plugin: 'code-review', key: 'progressHidden' } as const, false)

/** 比べる git は index のロックを取らない（利用者や Claude の git 操作とぶつけない） */
async function git($: EngineInterface, args: string[], cwd: string) {
  return $.process.run(['git', '--no-optional-locks', ...args], { cwd, timeoutMs: 10_000 })
}

async function text($: EngineInterface, path: string): Promise<string | null> {
  try {
    const t = await $.fs.read(path)
    return typeof t === 'string' ? t : null
  } catch {
    return null
  }
}

async function check($: EngineInterface, root: string, rec: CheckRecord): Promise<ReviewCheck> {
  if (rec.tree !== '') {
    const compare = async (tree: string) => treeCheck((await git($, ['diff', '--quiet', ...(rec.isIndex ? ['--cached'] : []), tree, '--'], root)).exitCode)
    const c = await compare(rec.tree)
    return c === 'changed' && rec.treeAdded !== '' && (await compare(rec.treeAdded)) === 'fresh' ? 'fresh' : c
  }
  const head = await git($, ['rev-parse', '-q', '--verify', 'HEAD'], root)
  if (head.exitCode !== 0) return 'unknown'
  return head.stdout.trim() === rec.head ? 'fresh' : 'committed'
}

/** 今の帯の中身。記録が 1 つも無ければ self と guide が null。git でない・detached HEAD なら全体が null */
async function loadReviewState($: EngineInterface): Promise<ReviewState | null> {
  const cwd = await $.session.cwd()
  const r = await git($, ['rev-parse', '--show-toplevel', '--absolute-git-dir', '--abbrev-ref', 'HEAD'], cwd)
  if (r.exitCode !== 0) return null
  const [root, gitDir, branch] = r.stdout.trim().split('\n')
  if (!root || !gitDir || !branch || branch === 'HEAD') return null
  const read1 = async <R extends CheckRecord>(name: string, parse: (t: string) => R | null) => {
    const t = await text($, `${gitDir}/${name}`)
    const rec = t === null ? null : parse(t)
    // 別のブランチで回した記録は、今の変更に対するものではない
    return rec !== null && rec.branch === branch ? rec : null
  }
  const self = await read1('claude-self-review.json', parseSelfRecord)
  const guide = await read1('claude-review-guide.json', parseGuideRecord)
  return {
    self: self === null ? null : await check($, root, self),
    guide: guide === null ? null : await check($, root, guide),
    runs: self?.runs ?? null,
    walkthrough: guide?.walkthrough ?? null,
    key: `${self?.at ?? ''}|${guide?.at ?? ''}`,
  }
}

/** 記録を読み直して帯を更新する。失敗しても帯を消すだけで、呼んだ handler を止めない */
async function refreshReviewState($: EngineInterface) {
  let v: ReviewState | null = null
  try {
    v = await loadReviewState($)
  } catch {
    v = null
  }
  const prev = await read($, state)
  // 新しい記録が来たら（self-review・review-guide を回し直すか、読み合わせを締めたら）、隠していた帯をまた出す
  if (v !== null && prev?.key !== v.key) await update($, isHidden, () => false)
  await update($, state, () => v)
}

export function registerReviewState(on: On) {
  on('session.start', async ($, e, next) => {
    await refreshReviewState($)
    // guide-diff と review-retro のコマンド（どちらも command.run は各ファイルが受ける）
    await $.command.register({
      name: 'guide-diff',
      description: 'review-guide の読み順で、base branch との分岐点からの diff をファイルごとに送る',
      argumentHint: '[N 番目から]',
      immediate: true,
    })
    await $.command.register({
      name: 'review-retro',
      description: 'review / self-review の振り返り集計（review-retro.sh）をモデルを呼ばずに出す',
      argumentHint: '[--logs <paths>] [--min-plugin-version <版>] [--last N]',
    })
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    // review-progress の帯: 起動を数えた agent が終わった
    if (e.agentId !== undefined && agentFinished(e.agentId)) {
      const t = await $.clock.now()
      await update($, progress, v => (v === null ? v : { ...v, now: t, lastEventAt: t, done: v.done + 1 }))
    }
    const r = await next(e)
    if (e.agentId === undefined) await refreshReviewState($)
    return r
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const below = await next(e)
    const s = await read($, state)
    if (s === null || e.props.hasSurvey || (await read($, isHidden))) return below
    // 進み具合の行（review-progress）が出ている間は、信号を出さない。dev-workflow の status-row が 1 本につなぐと
    // 進み具合の行が消え、つながずに出すと dev-workflow 側で隠した帯がこの行だけまた出る
    if ((await read($, progress)) !== null && !(await read($, isProgressHidden))) return below
    return signalRow(e.surface, $.ui.resolve(e), reviewSignals(s), {
      recordKey: s.key,
      isIdle: s.self === null && s.guide === null,
      isOpen: await read($, isOpen),
      below,
      onToggle: () => update($, isOpen, v => !v),
      onHide: () => update($, isHidden, () => true),
    })
  })

  // 記録の無い行は、何も描かなくても帯に 1 行分の間が空く。つなぐ相手（dev-workflow の行）がいなければ取り除く
  on('ui.render', { component: 'AbovePromptList' }, async ($, e, next) => {
    const isOwn = (plugin: string) => plugin === $.plugin.name
    const rows = e.props.rows.map(row => ({ row, status: readSignalRow(row.tree) }))
    if (rows.some(r => r.status !== null && !isOwn(r.row.plugin))) return next(e)
    const kept = rows.filter(r => !(isOwn(r.row.plugin) && r.status?.isIdle)).map(r => r.row)
    return next(kept.length === rows.length ? e : { ...e, props: { ...e.props, rows: kept } })
  })
}

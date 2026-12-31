// verify-band: ui-verify の動作確認を済ませたかと PR の状態を、プロンプトの上の帯に信号で出す mod（GitHub issue #574 / #831）
//
// 確認の記録は 2 つで、ここは読むだけ。ui-verify の verify と backend が書く `.claude/verification/<branch>.md`（合否・範囲・
// 確かめたときの内容・head・環境）と、UI ファイルの変更で立つ印 `.claude/.ui-verify-pending`（unverified / verified-local / verified-snap）。印は作業ツリーに
// 1 つなので、別のブランチのものは「未」と扱う。記録がある回は記録を優先する。変更に要る範囲と、確かめた後の変更は
// scripts/verify-scope.sh で判定し、内容を比べられない回だけ、印と head から見る（GitHub issue #685 / #831）。
//
// PR は gh で読む（hooks/pr-signal-lib.ts）。gh の答えを読めない回は、前に読めた PR があればそれを使い、無ければ PR の信号だけを
// 出さない。push した跡の無いブランチでは gh を呼ばないので、gh が無い環境でも「まだ無い」を出す。
//
// 自動テストの結果は出さない。PR の CI で分かり、起動して確かめたことにはならない（2026-12-30 決定 / GitHub issue #831）。
//
// 読み直すのは session.start と main の turn.complete だけ（描くたび・prompt.submit のたびに git や gh を呼ばない）。session.start は
// matcher 無しでは 1 プラグインに 1 度しか登録できず、$ は import をまたいで渡せない版がある（2.1.288 は読み込みで拒否し、2.1.355 は渡せる）ので、
// handler はここに置き、worktree-gc のコマンドの登録もここで行う
import { atom, read, update } from 'claude-code'
import type { EngineInterface, On } from 'claude-code'

import type { PrState, PullRequest, VerifyBand } from '../types'
import { PR_FIELDS, ownerOf, parsePrList, prSignal, prState } from './pr-signal-lib'
import { signalRow } from './status-signal'
import { flagState, parseFlag, parseScope, parseVerification, sameHead, scopeGap, verificationPath, verifySignal } from './verify-band-lib'

const state = atom({ plugin: 'dev-workflow', key: 'verifyBand' } as const, null)
const pr = atom({ plugin: 'dev-workflow', key: 'pr' } as const, null)
const isHidden = atom({ plugin: 'dev-workflow', key: 'verifyBandHidden' } as const, false)
/** つないだ帯（status-row.tsx）の「隠す」の印 */
const statusRowHidden = atom({ plugin: 'dev-workflow', key: 'statusRowHidden' } as const, null)
const isOpen = atom({ plugin: 'dev-workflow', key: 'verifyBandOpen' } as const, false)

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

/** 今の帯の中身。確かめるものが無い（文書だけの変更・起動するものが無く、記録も今のブランチの印も無い repo）・git でない・detached HEAD なら null */
async function loadVerifyBand($: EngineInterface, prevKey: string): Promise<VerifyBand | null> {
  const cwd = await $.session.cwd()
  const r = await git($, ['rev-parse', '--show-toplevel', '--abbrev-ref', 'HEAD'], cwd)
  if (r.exitCode !== 0) return null
  const [root, branch] = r.stdout.trim().split('\n')
  if (!root || !branch || branch === 'HEAD') return null
  // 書き手（ui-change-reminder.sh・verify・pr-creator）は cwd 相対の `.claude/` に書くので、cwd を先に見る。
  // monorepo のサブディレクトリから起動した回は toplevel と違う。今のブランチのものが無ければ toplevel を見る
  // （記録と印は別々に探す。片方だけが cwd にある回がある）
  let record: VerifyBand['record'] = null
  let nearest: ReturnType<typeof parseFlag> | null = null
  let current: ReturnType<typeof parseFlag> | null = null
  for (const dir of cwd === root ? [root] : [cwd, root]) {
    if (record === null) {
      const recText = await text($, verificationPath(dir, branch))
      record = recText === null ? null : parseVerification(recText, branch)
    }
    const flagText = await text($, `${dir}/.claude/.ui-verify-pending`)
    const found = flagText === null ? null : parseFlag(flagText)
    nearest ??= found
    if (found !== null && flagState(found, branch) !== 'other-branch') current ??= found
  }
  const mark = current ?? nearest
  const flag = mark === null ? '' : flagState(mark, branch)
  const argv = ['bash', `${$.plugin.root}/scripts/verify-scope.sh`, ...(record !== null && record.tree !== '' ? ['--since', record.tree] : [])]
  // 時間切れは reject で来る。失敗の記録まで消えないよう、判定できなかった回として続ける
  const scopeText = await $.process.run(argv, { cwd: root, timeoutMs: 10_000 }).then(p => p.stdout, () => '')
  const { need, hasApp, changedAfter } = parseScope(scopeText)
  // 記録か今のブランチの印がある回の APP=no は、起動するものの見落としなので、帯を出す
  if (need === 'none' || (!hasApp && record === null && current === null)) return null
  const isVerified = flag.startsWith('verified-')
  const isMarkChanged = isVerified && mark?.changedAt !== ''
  let isUiChangedAfter = isMarkChanged
  // 別のブランチで UI を編集し、コミットせずに戻ってきた回。そのブランチで確認済みでも、このブランチの記録では
  // 確認していない。判定できない回は、gate hook と同じく変更ありに倒す
  if (record !== null && changedAfter === 'unknown' && nearest !== null && flagState(nearest, branch) === 'other-branch') {
    const impact = await $.process.run(['bash', `${$.plugin.root}/scripts/ui-impact.sh`, '--ext-only'], { cwd: root, timeoutMs: 10_000 }).then(p => p.stdout, () => '')
    isUiChangedAfter ||= !/^UI_IMPACT=no$/m.test(impact)
  }
  const verifiedHead = record !== null ? record.head : isVerified ? (mark?.head ?? '') : ''
  // 最初のコミットより前に付けた印は head が空。ここに来た時点で HEAD はあるので、後にコミットがある
  let isCommittedAfter = record === null && isVerified && verifiedHead === ''
  if (verifiedHead !== '' && changedAfter === 'unknown') {
    const h = await git($, ['rev-parse', '-q', '--verify', 'HEAD'], root)
    isCommittedAfter = h.exitCode === 0 && !sameHead(verifiedHead, h.stdout.trim())
  }
  const isEnough = record !== null && scopeGap(record.scope, need) === ''
  const seen = `${[branch, record?.at ?? '', flag, mark?.at ?? '', isMarkChanged].join('|')}|`
  // 範囲の判定が時間切れになった回は、前の回の印を引き継ぐ（1 回の時間切れで、隠した帯をまた出さない）
  const isCarried = scopeText === '' && prevKey.startsWith(seen)
  const key = record === null && mark === null ? '' : isCarried ? prevKey : seen + [isUiChangedAfter, changedAfter, isEnough].join('|')
  return { record, need, changedAfter, flag, isCommittedAfter, isUiChangedAfter, key }
}

/** 隠した帯をまた出す。つないだ帯の印も消さないと、CI が直った後の次の失敗のように、記録が隠したときと同じ印に戻った回に出ない */
async function showAgain($: EngineInterface) {
  await update($, isHidden, () => false)
  await update($, statusRowHidden, v => v?.filter(h => !h.startsWith(`${$.plugin.name}|`)) ?? null)
}

/** 記録を読み直して帯を更新する。失敗しても帯を消すだけで、呼んだ handler を止めない */
async function refreshVerifyBand($: EngineInterface) {
  const prev = await read($, state)
  let v: VerifyBand | null = null
  try {
    v = await loadVerifyBand($, prev?.key ?? '')
  } catch {
    v = null
  }
  // 動作確認を回し直す・動作に関わる変更をする・要る範囲に足りなくなる・ブランチを移ると、隠していた帯をまた出す
  if (v !== null && v.key !== '' && prev?.key !== v.key) await showAgain($)
  await update($, state, () => v)
}

const isDefaultBranch = (name: string, base: string) => name === 'main' || name === 'master' || base === `origin/${name}`

/**
 * 今のブランチを push した名前と、push 先の持ち主。push した跡が手元に無ければ null、ほかの人の PR を取り出したブランチは undefined。
 * hasOtherRemote は、push していない remote もあるか
 */
async function pushedHead($: EngineInterface, branch: string, root: string, base: string, all: string[]): Promise<{ name: string; owners: string[]; hasOtherRemote: boolean } | null | undefined> {
  const refs = await git($, ['for-each-ref', '--format=%(refname)', `refs/remotes/*/${branch}`], root)
  const remotes = refs.stdout.split('\n').flatMap(r => /^refs\/remotes\/([^/]+)\//.exec(r)?.[1] ?? [])
  const merge = (await git($, ['config', '--get', `branch.${branch}.merge`], root)).stdout.trim()
  // `gh pr checkout` は、head に push できない PR の upstream をこの形にする
  if (merge.startsWith('refs/pull/')) return undefined
  const upstream = merge.replace(/^refs\/heads\//, '')
  const remote = (await git($, ['config', '--get', `branch.${branch}.remote`], root)).stdout.trim()
  let name = remotes.length > 0 ? branch : ''
  if (upstream === branch) {
    // マージの後に remote のブランチが消えた回も、`-u` 付きで push していれば upstream の設定が残る
    name = branch
    remotes.push(remote)
  } else if (name === '' && upstream !== '' && !isDefaultBranch(upstream, base) && remote !== '.') {
    // 名前の違う upstream は、push した先か、分岐元（ほかの作業ブランチから切った回）。分岐元の PR を自分のものと
    // して出さないよう、このブランチで作ったコミットが upstream に載ったことがあるかで見分ける
    const reflog = async (format: string, ref: string) => (await git($, ['reflog', 'show', `--format=${format}`, ref, '--'], root)).stdout.split('\n')
    const own = (await reflog('%H %gs', `refs/heads/${branch}`)).flatMap(l => /^(\S+) (?:commit|cherry-pick|revert|rebase|am)\b/.exec(l)?.[1] ?? [])
    const tracked = new Set(await reflog('%H', `refs/remotes/${remote}/${upstream}`))
    if (own.some(sha => tracked.has(sha))) {
      name = upstream
      remotes.push(remote)
    }
  }
  if (name === '') return null
  const owners: string[] = []
  for (const r of new Set(remotes)) {
    // branch.<name>.remote には、登録していない remote の URL も書ける
    const url = await git($, ['remote', 'get-url', '--push', r], root)
    owners.push(ownerOf(url.exitCode === 0 ? url.stdout : r))
  }
  return { name, owners, hasOtherRemote: all.some(r => !remotes.includes(r)) }
}

/** gh の答え。読めなければ undefined、PR が無ければ null */
async function askPr($: EngineInterface, head: { name: string; owners: string[]; hasOtherRemote: boolean }, root: string): Promise<PullRequest | null | undefined> {
  // gh は fork の同名ブランチの PR も返すので、自分の PR が押し出されにくいよう多めに取る
  const argv = ['gh', 'pr', 'list', '--head', head.name, '--state', 'all', '--limit', '20', '--json', PR_FIELDS]
  try {
    const r = await $.process.run(argv, { cwd: root, timeoutMs: 10_000 })
    return r.exitCode === 0 ? parsePrList(r.stdout, head.owners, head.hasOtherRemote) : undefined
  } catch {
    return undefined
  }
}

/** 今のブランチの PR。出さない回（既定ブランチ・remote が無い・ほかの人の PR を取り出した・gh の答えも前に読めた PR も無い）は null */
async function loadPr($: EngineInterface, branch: string, root: string, last: PullRequest | null): Promise<PrState | null> {
  const originHead = await git($, ['rev-parse', '--abbrev-ref', 'origin/HEAD'], root)
  const base = originHead.exitCode === 0 ? originHead.stdout.trim() : ''
  if (isDefaultBranch(branch, base)) return null
  const remotes = (await git($, ['remote'], root)).stdout.split('\n').filter(r => r !== '')
  if (remotes.length === 0) return null
  const head = await pushedHead($, branch, root, base, remotes)
  if (head === undefined) return null
  if (head === null && last === null) return { branch, root, ...prState(null, null, false) }
  // `-u` を付けずに push したブランチは、マージの後に remote のブランチが消えると push した跡も消える
  const answer = head === null ? undefined : await askPr($, head, root)
  // gh が一度失敗しただけで信号を消すと、隠した帯もまた出るので、前に読めた PR を使う
  if (answer === undefined && last === null) return null
  const pr = answer === undefined ? last : answer
  if (pr === null) return { branch, root, ...prState(null, null, false) }
  // マージの後に既定ブランチを取り込んだだけの回は、自分のコミットを足したと数えない
  const upTo = async () => base || (await git($, ['for-each-ref', '--count=1', '--format=%(refname)', 'refs/remotes/origin/main', 'refs/remotes/origin/master'], root)).stdout.trim()
  const range = pr.state === 'MERGED' ? ['--no-merges', 'HEAD', `^${pr.head}`, `^${await upTo()}`] : [`${pr.head}..HEAD`]
  const ahead = await git($, ['rev-list', '--count', ...range], root)
  const status = await git($, ['status', '--porcelain', '--untracked-files=no'], root)
  return { branch, root, ...prState(pr, ahead.exitCode === 0 ? Number(ahead.stdout.trim()) : null, status.stdout.trim() !== '') }
}

let prReads = 0
let lastBranch = ''

/** PR を読み直す。GitHub の答えは 1 秒ほどかかるので、ターンの終わりを待たせずに後から足す */
async function refreshPr($: EngineInterface) {
  prReads += 1
  const id = prReads
  let v: PrState | null = null
  try {
    // `--abbrev-ref` は、同じ名前のタグがあると `heads/<branch>` を返す
    const r = await git($, ['rev-parse', '--show-toplevel', '--symbolic-full-name', 'HEAD'], await $.session.cwd())
    const [root, ref] = r.stdout.trim().split('\n')
    if (r.exitCode === 0 && root && ref?.startsWith('refs/heads/')) {
      const branch = ref.slice('refs/heads/'.length)
      if (lastBranch !== '' && lastBranch !== branch) await update($, statusRowHidden, () => null)
      lastBranch = branch
      // ブランチか repo を移った回に、答えが来るまで前の PR を出さない
      const old = await read($, pr)
      const isSame = old?.branch === branch && old.root === root
      if (old !== null && !isSame) await update($, pr, () => null)
      v = await loadPr($, branch, root, isSame ? old.pull : null)
    }
  } catch {
    v = null
  }
  if (id !== prReads) return
  const prev = await read($, pr)
  if (v !== null && v.key !== '' && prev?.key !== v.key) await showAgain($)
  await update($, pr, () => v)
}

export function registerVerifyBand(on: On) {
  on('session.start', async ($, e, next) => {
    await refreshVerifyBand($)
    $.clock.after(0, () => refreshPr($))
    // worktree-gc のコマンド（command.run は worktree-gc が受ける）
    await $.command.register({
      name: 'worktree-gc-pane',
      description: 'worktree を棚卸しし、ペインで選んで dry-run → 削除する（worktree-gc をモデルを呼ばずに）',
      argumentHint: '[--all [root]] [--no-lsof]',
    })
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    const r = await next(e)
    if (e.agentId === undefined) {
      await refreshVerifyBand($)
      $.clock.after(0, () => refreshPr($))
    }
    return r
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    // next を呼ばずに返すと、下の帯が消える
    const below = await next(e)
    const b = await read($, state)
    const p = await read($, pr)
    const verify = b === null ? null : verifySignal(b)
    const signals = [...(verify === null ? [] : [verify]), ...(p === null ? [] : [prSignal(p)])]
    if (signals.length === 0 || e.props.hasSurvey || (await read($, isHidden))) return below
    return signalRow(e.surface, $.ui.resolve(e), signals, {
      recordKey: `${b?.key ?? ''}|${p?.key ?? ''}`,
      isIdle: (b === null || b.key === '') && (p === null || p.key === ''),
      isOpen: await read($, isOpen),
      below,
      onToggle: () => update($, isOpen, v => !v),
      onHide: () => update($, isHidden, () => true),
    })
  })
}

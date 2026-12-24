// verify-band: ui-verify の動作確認を済ませたかを、プロンプトの上の帯に出す mod（GitHub issue #574）
//
// 記録は 2 つで、ここは読むだけ。verify が書く `.claude/verification/<branch>.md`（合否・head・環境）と、
// UI ファイルの変更で立つ印 `.claude/.ui-verify-pending`（unverified / verified-local / verified-snap）。印は作業ツリーに
// 1 つなので、別のブランチのものは「未」と扱う。verify の記録がある回は記録を優先し、別のブランチの印は、未コミットの UI の
// 変更が残っているかを調べるきっかけにだけ使う（GitHub issue #685）。
//
// 読み直すのは session.start と main の turn.complete だけ（prompt.submit のたびに git を叩かない）。session.start は
// matcher 無しでは 1 プラグインに 1 度しか登録できず、$ は import をまたいで渡せない（読み込みで拒否される）ので、
// handler はここに置き、worktree-gc のコマンドの登録もここで行う
import { atom, read, update } from 'claude-code'
import type { EngineInterface, On } from 'claude-code'

import type { VerifyBand } from '../types'
import { flagState, parseFlag, parseVerification, sameHead, verificationPath, verifyLine } from './verify-band-lib'

const state = atom({ plugin: 'dev-workflow', key: 'verifyBand' } as const, null)
const isHidden = atom({ plugin: 'dev-workflow', key: 'verifyBandHidden' } as const, false)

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

/** 今の帯の中身。記録も flag も無い・git でない・detached HEAD なら null */
async function loadVerifyBand($: EngineInterface): Promise<VerifyBand | null> {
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
  if (record === null && mark === null) return null
  const flag = mark === null ? '' : flagState(mark, branch)
  const isVerified = flag.startsWith('verified-')
  let isUiChangedAfter = isVerified && mark?.changedAt !== ''
  // 別のブランチで UI を編集し、コミットせずに戻ってきた回。そのブランチで確認済みでも、このブランチの記録では
  // 確認していない。判定できない回は、gate hook と同じく変更ありに倒す
  if (record !== null && nearest !== null && flagState(nearest, branch) === 'other-branch') {
    const impact = await $.process.run(['bash', `${$.plugin.root}/scripts/ui-impact.sh`, '--ext-only'], { cwd: root, timeoutMs: 10_000 })
    isUiChangedAfter ||= !/^UI_IMPACT=no$/m.test(impact.stdout)
  }
  const verifiedHead = record !== null ? record.head : isVerified ? (mark?.head ?? '') : ''
  // 最初のコミットより前に付けた印は head が空。ここに来た時点で HEAD はあるので、後にコミットがある
  let isCommittedAfter = record === null && isVerified && verifiedHead === ''
  if (verifiedHead !== '') {
    const h = await git($, ['rev-parse', '-q', '--verify', 'HEAD'], root)
    isCommittedAfter = h.exitCode === 0 && !sameHead(verifiedHead, h.stdout.trim())
  }
  const key = [branch, record?.at ?? '', flag, mark?.at ?? '', isUiChangedAfter].join('|')
  return { record, flag, isCommittedAfter, isUiChangedAfter, key }
}

/** 記録を読み直して帯を更新する。失敗しても帯を消すだけで、呼んだ handler を止めない */
async function refreshVerifyBand($: EngineInterface) {
  let v: VerifyBand | null = null
  try {
    v = await loadVerifyBand($)
  } catch {
    v = null
  }
  const prev = await read($, state)
  // 動作確認を回し直す・UI を変える・ブランチを移ると、隠していた帯をまた出す
  if (v !== null && prev?.key !== v.key) await update($, isHidden, () => false)
  await update($, state, () => v)
}

export function registerVerifyBand(on: On) {
  on('session.start', async ($, e, next) => {
    await refreshVerifyBand($)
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
    if (e.agentId === undefined) await refreshVerifyBand($)
    return r
  })

  // 他のプラグインの帯の上に重ねる（next を呼ばずに返すと、下の帯が消える）
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const below = await next(e)
    const b = await read($, state)
    const line = b === null ? null : verifyLine(b)
    if (line === null || e.props.hasSurvey || (await read($, isHidden))) return below
    const { Box, Button, Text } = $.ui.resolve(e)
    return (
      <Box flexDirection="column">
        <Box gap={1}>
          <Text dimColor wrap="truncate-end">
            {line}
          </Text>
          <Button key="hide-verify-band" label="隠す" onPress={() => update($, isHidden, () => true)} />
        </Box>
        {below}
      </Box>
    )
  })
}

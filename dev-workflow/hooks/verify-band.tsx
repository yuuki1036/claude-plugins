// verify-band: ui-verify の動作確認を済ませたかを、プロンプトの上の帯に出す mod（GitHub issue #574）
//
// 画面の確認の記録は 2 つで、ここは読むだけ。verify が書く `.claude/verification/<branch>.md`（合否・head・環境）と、
// UI ファイルの変更で立つ印 `.claude/.ui-verify-pending`（unverified / verified-local / verified-snap）。印は作業ツリーに
// 1 つなので、別のブランチのものは「未」と扱う。verify の記録がある回は記録を優先し、別のブランチの印は、未コミットの UI の
// 変更が残っているかを調べるきっかけにだけ使う（GitHub issue #685）。
//
// 自動テストは、main の Bash がテストを走らせたのをここで見つけて記録する（scripts/test-run-record.sh。画面の確認とは
// 別の項目で出す / GitHub issue #685）。subagent の Bash は、別の worktree で走ることがあるので数えない。
//
// 読み直すのは session.start と main の turn.complete だけ（prompt.submit のたびに git を叩かない）。session.start は
// matcher 無しでは 1 プラグインに 1 度しか登録できず、$ は import をまたいで渡せない版がある（2.1.288 は読み込みで拒否し、2.1.355 は渡せる）ので、
// handler はここに置き、worktree-gc のコマンドの登録もここで行う
import { atom, read, update } from 'claude-code'
import type { EngineInterface, On } from 'claude-code'

import type { VerifyBand } from '../types'
import { detectTestRun, isCdFailed } from './test-run-lib'
import type { Outcome, TestRun } from './test-run-lib'
import { flagState, parseFlag, parseTestRecord, parseVerification, sameHead, verificationPath, verifyParts } from './verify-band-lib'
import type { BandPart } from './verify-band-lib'

const state = atom({ plugin: 'dev-workflow', key: 'verifyBand' } as const, null)
const isHidden = atom({ plugin: 'dev-workflow', key: 'verifyBandHidden' } as const, false)

const MARK_COLOR = { '✓': 'success', '✗': 'error', '⚠': 'warning', '•': 'inactive', '○': 'inactive' } as const satisfies Record<BandPart['mark'], string>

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

/** 今のブランチと作業ツリーの中身（未追跡のファイルを含む）の tree。取れなければ null。ツールの結果を待たせるので短く切る */
async function snapshot($: EngineInterface, cwd: string): Promise<{ branch: string; tree: string } | null> {
  const r = await $.process.run(['bash', `${$.plugin.root}/scripts/test-run-record.sh`, 'tree'], { cwd, timeoutMs: 5_000 })
  const [branch, tree] = r.stdout.trim().split('\n')
  return r.exitCode === 0 && branch && tree ? { branch, tree } : null
}

/** このブランチで走らせた自動テスト。記録した tree と今の作業ツリーを比べる */
async function loadTests($: EngineInterface, root: string, gitDir: string, branch: string): Promise<{ tests: VerifyBand['tests']; at: string }> {
  const t = await text($, `${gitDir}/claude-test-run.json`)
  const rec = t === null ? null : parseTestRecord(t, branch)
  if (rec === null) return { tests: null, at: '' }
  const now = await snapshot($, root)
  return { tests: { runs: rec.runs, check: now === null ? 'unknown' : now.tree === rec.tree ? 'fresh' : 'changed' }, at: rec.at }
}

/** 今の帯の中身。画面の記録も flag も自動テストの記録も無い・git でない・detached HEAD なら null */
async function loadVerifyBand($: EngineInterface): Promise<VerifyBand | null> {
  const cwd = await $.session.cwd()
  const r = await git($, ['rev-parse', '--show-toplevel', '--absolute-git-dir', '--abbrev-ref', 'HEAD'], cwd)
  if (r.exitCode !== 0) return null
  const [root, gitDir, branch] = r.stdout.trim().split('\n')
  if (!root || !gitDir || !branch || branch === 'HEAD') return null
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
  const { tests, at: testedAt } = await loadTests($, root, gitDir, branch)
  if (record === null && mark === null && tests === null) return null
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
  const key = [branch, record?.at ?? '', flag, mark?.at ?? '', isUiChangedAfter, testedAt].join('|')
  return { record, flag, isCommittedAfter, isUiChangedAfter, tests, key }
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
  // 動作確認を回し直す・自動テストを走らせる・UI を変える・ブランチを移ると、隠していた帯をまた出す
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

  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    // テストらしい語の無いコマンドで git を起動しない
    if (e.agentId !== undefined || e.run_in_background === true || !/test|jest|mocha|\bava\b|rspec|phpunit|\btox\b|cypress/.test(e.command)) return next(e)
    let root = ''
    let prefix = ''
    let before: Awaited<ReturnType<typeof snapshot>> = null
    let run: TestRun | null = null
    try {
      // コマンドの中の cd は次の呼び出しへ残るので、場所は走らせる前に読む
      const top = await git($, ['rev-parse', '--show-toplevel', '--show-prefix'], await $.session.cwd())
      if (top.exitCode === 0) [root = '', prefix = ''] = top.stdout.split('\n')
      run = root === '' ? null : detectTestRun(e.command, root, prefix, 'ok')
      if (run !== null && run.at !== 'last') before = await snapshot($, root)
    } catch {
      run = null
    }
    const r = await next(e)
    if (run === null || r.deny !== undefined) return r
    const output = typeof r.text === 'string' ? r.text : ''
    if (run.hasCd && isCdFailed(output)) return r
    let outcome: Outcome = 'ok'
    const res = r.result as { interrupted?: unknown; backgroundTaskId?: unknown; returnCodeInterpretation?: unknown } | null | undefined
    if (r.isError === true) {
      // 時間切れ・中断も isError になるので、終了コードが返った回だけを失敗と読む。124（timeout の時間切れ）・126 以上
      // （起動できないかシグナル）・5（pytest と unittest の「テストが 0 件」）は除く
      const code = Number(/^(?:Error: )?Exit code (\d+)/.exec(output)?.[1] ?? 'NaN')
      if (!(code < 126 && code !== 124 && code !== 5)) return r
      outcome = 'error'
    } else if (res?.interrupted === true || res?.backgroundTaskId !== undefined) {
      return r
    } else if (res?.returnCodeInterpretation !== undefined) {
      // grep・diff などで終わる回は、終了コード 1 でも isError にならない
      outcome = 'unclear'
    }
    if (outcome !== 'ok') run = detectTestRun(e.command, root, prefix, outcome)
    if (run === null) return r
    try {
      // テストした中身の tree を選ぶ。テストより後のコマンドが変えうるなら実行前、前のコマンドが変えうるなら実行後、両方なら前後が同じときだけ
      const after = run.at === 'first' ? null : await snapshot($, root)
      const isSame = before?.tree === after?.tree && before?.branch === after?.branch
      const tested = run.at === 'first' ? before : run.at === 'last' || isSame ? after : null
      if (tested !== null) {
        const pairs = run.runs.flatMap(x => [x.tool, x.key])
        await $.process.run(['bash', `${$.plugin.root}/scripts/test-run-record.sh`, 'record', tested.branch, tested.tree, run.result, ...pairs], { cwd: root, timeoutMs: 10_000 })
      }
    } catch {
      // 記録は付随物なので、書けなくてもツールの結果はそのまま返す
    }
    return r
  })

  // 他のプラグインの帯の上に重ねる（next を呼ばずに返すと、下の帯が消える）
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const below = await next(e)
    const b = await read($, state)
    const parts = b === null ? [] : verifyParts(b)
    if (parts.length === 0 || e.props.hasSurvey || (await read($, isHidden))) return below
    const { Box, Button, Text } = $.ui.resolve(e)
    return (
      // key は、ほかのプラグインの帯と 1 行に並べてよい行の目印（status-row.tsx）
      <Box key="status-line" flexDirection="column">
        <Box gap={1}>
          <Text wrap="truncate-end">
            <Text dimColor>動作確認: </Text>
            {parts.map((p, i) => (
              <Text key={p.text}>
                <Text dimColor>{i === 0 ? '' : ' · '}</Text>
                <Text color={MARK_COLOR[p.mark]}>{p.mark}</Text>
                <Text dimColor>{` ${p.text}`}</Text>
              </Text>
            ))}
          </Text>
          <Button key="hide-verify-band" label="隠す" onPress={() => update($, isHidden, () => true)} />
        </Box>
        {below}
      </Box>
    )
  })
}

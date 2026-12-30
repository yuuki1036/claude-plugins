// status-signal: 工程ごとの信号（まだ・済み・後で変更がある・失敗）を、線でつないで横に並べて描く（GitHub issue #831）
//
// 正本は .claude-plugin/lib/status-signal.tsx。code-review と dev-workflow の hooks/ に byte 一致で複製する
// （プラグイン間で import しないため。validate_plugin_quality.py が一致を確かめる）。
//
// 2 つのプラグインの行を 1 本につなぐのは dev-workflow の status-row。帯の hook は、よそのプラグインが描いた行を書き換え
// られないので、行の中の key から信号を読み取って描き直す。code-review も、つなぐ相手がいるかをこの key で見る。key の形がプラグイン間の約束になる:
//   status-line:<記録の印>   行の一番外の Box
//   signals                  信号を並べた Box。記録が 1 つも無い行では display="none"（つなぐ相手がいるときだけ信号が拾われる）
//   signal:<色>:<名前>       信号 1 つ
//   detail:<名前>            その信号の説明（signal の Box の中）
import type { Elements, RenderElement } from 'claude-code'

/** todo: まだ / done: 済み / stale: 済ませた後に変更がある・足りない・分からない / fail: 失敗 */
export type Tone = 'todo' | 'done' | 'stale' | 'fail'
export type Signal = { name: string; tone: Tone; detail: string }

type Table = Pick<Elements['desktop'], 'Box' | 'Button' | 'Text'> & { Svg?: Elements['desktop']['Svg'] }

const MARK: Record<Tone, string> = { todo: '○', done: '✓', stale: '⚠', fail: '✗' }
const COLOR = { todo: 'inactive', done: 'success', stale: 'warning', fail: 'error' } as const satisfies Record<Tone, string>
/** 色だけに頼らないよう、丸の中の印も変える。明るい画面と暗い画面のどちらでも読める色にする */
const SHAPE: Record<Tone, string> = {
  todo: '<circle cx="8" cy="8" r="6.25" fill="none" stroke="#8a8a8a" stroke-width="1.5"/>',
  done: '<circle cx="8" cy="8" r="7" fill="#2e9e5b"/><path d="M4.8 8.3l2.2 2.2 4.2-4.6" fill="none" stroke="#fff" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>',
  stale: '<circle cx="8" cy="8" r="7" fill="#e0a100"/><path d="M8 4.2v4.6" stroke="#fff" stroke-width="1.8" stroke-linecap="round"/><circle cx="8" cy="11.4" r="1.1" fill="#fff"/>',
  fail: '<circle cx="8" cy="8" r="7" fill="#d64545"/><path d="M5.6 5.6l4.8 4.8M10.4 5.6l-4.8 4.8" stroke="#fff" stroke-width="1.7" stroke-linecap="round"/>',
}

type RowOptions = {
  /** 新しい記録が来たことを見分ける印。変わったら、隠した帯をまた出す */
  recordKey: string
  /** 記録が 1 つも無い行（扱いは冒頭の signals の項） */
  isIdle: boolean
  /** 説明を下に並べて出しているか（カーソルを乗せられない環境のため） */
  isOpen: boolean
  /** 行の下に残す帯。各プラグインの行では同じプラグインのほかの帯（status-row が 1 本につなぐと消える）、status-row では信号でない行 */
  below?: RenderElement | null
  onToggle: () => Promise<unknown>
  onHide: () => Promise<unknown>
}

/** 信号の行。desktop は丸い信号、ほかは色の付いた記号で描く。説明は、カーソルを乗せている間だけ信号のすぐ横に出す。幅が足りなければ、desktop は説明だけを縮め、ほかは折り返す */
export function signalRow(surface: string, ui: Table, signals: Signal[], o: RowOptions) {
  const { Box, Button, Text, Svg } = ui
  const isDesktop = surface === 'desktop' && Svg !== undefined
  return (
    <Box key={`status-line:${o.recordKey}`} flexDirection="column">
      <Box key="signals" gap={1} alignItems="center" {...(isDesktop ? {} : { flexWrap: 'wrap' as const })} {...(o.isIdle ? { display: 'none' as const } : {})}>
        {signals.map((s, i) => (
          <Box key={`signal:${s.tone}:${s.name}`} gap={1} alignItems="center">
            <Box gap={1} alignItems="center" flexShrink={0}>
              {i === 0 ? null : <Text dimColor>──</Text>}
              {isDesktop ? (
                <Svg source={`<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">${SHAPE[s.tone]}</svg>`} alt={MARK[s.tone]} width={16} height={16} />
              ) : (
                <Text color={COLOR[s.tone]}>{MARK[s.tone]}</Text>
              )}
              <Text>{s.name}</Text>
            </Box>
            {/* hover は、いちばん近い key 付きの Box に乗ったときに効く。この Box に key を付けると、隠れた自分自身が対象になって出ない */}
            <Box display="none" minWidth={0} hover={{ display: 'flex' }}>
              <Box key={`detail:${s.name}`} minWidth={0}>
                <Text dimColor wrap="truncate-end">
                  {s.detail}
                </Text>
              </Box>
            </Box>
          </Box>
        ))}
        <Box key="status-buttons" gap={1} flexShrink={0}>
          {isDesktop ? null : <Button key="toggle-status-detail" label={o.isOpen ? '閉じる' : '説明'} onPress={o.onToggle} />}
          <Button key="hide-status-line" label="隠す" onPress={o.onHide} />
        </Box>
      </Box>
      {o.isOpen && !o.isIdle && !isDesktop ? signals.map(s => <Text key={`open:${s.name}`} dimColor>{`${s.name}: ${s.detail}`}</Text>) : null}
      {o.below ?? null}
    </Box>
  )
}

type Node = { props?: Record<string, unknown>; children?: unknown }

function walk(node: unknown, visit: (key: string, node: Node) => void) {
  if (Array.isArray(node)) {
    for (const n of node) walk(n, visit)
    return
  }
  if (node === null || typeof node !== 'object') return
  const n = node as Node
  if (typeof n.props?.key === 'string') visit(n.props.key, n)
  walk(n.children, visit)
}

function textOf(node: unknown): string {
  if (typeof node === 'string') return node
  if (Array.isArray(node)) return node.map(textOf).join('')
  return node !== null && typeof node === 'object' ? textOf((node as Node).children) : ''
}

/** signalRow が描いた行から信号を読み取る。信号の行でなければ null */
export function readSignalRow(tree: unknown): { recordKey: string; isIdle: boolean; signals: Signal[] } | null {
  const root = tree as Node | null
  const key = root?.props?.key
  if (typeof key !== 'string' || !key.startsWith('status-line:')) return null
  const signals: Signal[] = []
  let isIdle = false
  walk(root, (k, node) => {
    if (k === 'signals') isIdle = node.props?.display === 'none'
    const m = /^signal:(todo|done|stale|fail):(.+)$/.exec(k)
    if (m) signals.push({ tone: m[1] as Tone, name: m[2] as string, detail: '' })
    if (!k.startsWith('detail:')) return
    const s = signals.find(x => x.name === k.slice('detail:'.length))
    if (s !== undefined) s.detail = textOf(node)
  })
  return { recordKey: key.slice('status-line:'.length), isIdle, signals }
}

// Bash のコマンドから、自動テストを走らせたか・その合否が分かるかを読む純粋な部分（GitHub issue #685）
//
// 走らせていないテストや、終了コードが分からないテストを「pass」と出すのが一番の壊れ方なので、読めるのは
// 単純なコマンドを && || | ; 改行でつないだ形だけにする。$( )・制御構文などが出たら、そこから先は読まない。
// 形が足りずに読み落とすのは構わない

/**
 * key は何を対象に走らせたか（作業ツリーの中の場所とコマンド）。同じ道具でも対象が違えば別の結果として持つ。
 * at はテストした中身がいつのものか: last は走らせた後、first は走らせる前、middle は前後で変わっていないときだけ分かる
 */
export type TestRun = { runs: { tool: string; key: string }[]; result: 'pass' | 'fail' | 'unknown'; at: 'last' | 'first' | 'middle'; hasCd: boolean }

/** コマンドの終わり方。unclear は、終了コードが 0 でないのに失敗と扱われない回（grep の「該当なし」など） */
export type Outcome = 'ok' | 'error' | 'unclear'

type Word = { text: string; hasVariable: boolean }
/** joint は後ろの区切り。writes は出力をファイルへ書くか、isGroupEnd は `( … )` の最後か */
type Segment = { words: Word[]; joint: '' | '&&' | '||' | '|' | ';'; writes: boolean; isGroupEnd: boolean }

const KEYWORD_RE = /^(?:if|then|else|elif|fi|for|while|until|do|done|case|esac|select|function|coproc|[{}!])$/

/** コマンドを区切る。読めない形が出たら、その手前までを返して isCut にする。裏で走らせる `&` があれば null */
function split(command: string): { segments: Segment[]; isCut: boolean } | null {
  const segments: Segment[] = []
  const heredocs: { end: string; isTabbed: boolean }[] = []
  const src = command.trim()
  let i = 0
  let isInGroup = false
  let isAfterGroup = false
  let words: Word[] = []
  let word: Word | null = null
  let writes = false
  let isGroupEnd = false
  /** 次の語はリダイレクトの相手 */
  let redirect: '' | 'in' | 'out' | 'heredoc' | 'heredoc-tabbed' = ''

  const add = (text: string) => {
    word ??= { text: '', hasVariable: false }
    word.text += text
  }
  const endWord = () => {
    if (word === null) return
    if (redirect === 'out') writes ||= !/^&|^\/dev\/null$/.test(word.text)
    else if (redirect.startsWith('heredoc')) heredocs.push({ end: word.text, isTabbed: redirect === 'heredoc-tabbed' })
    else if (redirect === '') words.push(word)
    redirect = ''
    word = null
  }
  const endSegment = (joint: Segment['joint']): boolean => {
    endWord()
    if (words.length === 0) {
      // 空行と、&& などの直後の改行は区切りではない
      return joint === ';' || joint === ''
    }
    if (KEYWORD_RE.test(words[0]?.text ?? '')) return false
    segments.push({ words, joint, writes, isGroupEnd })
    words = []
    writes = isGroupEnd = isAfterGroup = false
    return true
  }
  /** `$` の展開。読めたら true（語に「変数を含む」と付ける） */
  const variable = (): boolean => {
    const m = /^\$(?:\w+|[@*#?$!-]|\{[^}'"`()]*\})/.exec(src.slice(i))
    if (m === null) return false
    add(m[0])
    if (word !== null) word.hasVariable = true
    i += m[0].length
    return true
  }
  const cut = () => ({ segments, isCut: true })

  while (i < src.length) {
    const c = src[i] as string
    const rest = src.slice(i, i + 3)
    if (isAfterGroup && !/[\s)&|;<>\d]/.test(c) && redirect === '' && word === null) return cut()
    if (c === '\\') {
      if (src[i + 1] !== '\n') add(src[i + 1] ?? '')
      i += 2
    } else if (c === "'") {
      const end = src.indexOf("'", i + 1)
      if (end === -1) return cut()
      add(src.slice(i + 1, end))
      i = end + 1
    } else if (c === '"') {
      add('')
      for (i++; src[i] !== '"'; ) {
        const d = src[i]
        if (d === undefined || d === '`') return cut()
        if (d === '\\' && /["\\$`\n]/.test(src[i + 1] ?? '')) {
          if (src[i + 1] !== '\n') add(src[i + 1] as string)
          i += 2
        } else if (d === '$' && /[\w@*#?$!{(-]/.test(src[i + 1] ?? '')) {
          if (!variable()) return cut()
        } else {
          add(d)
          i++
        }
      }
      i++
    } else if (c === '$') {
      if (/[\w@*#?$!{('"-]/.test(src[i + 1] ?? '')) {
        if (!variable()) return cut()
      } else {
        add(c)
        i++
      }
    } else if (c === '#' && word === null) {
      while (i < src.length && src[i] !== '\n') i++
    } else if (c === '\n') {
      if (!endSegment(';') && words.length > 0) return cut()
      i++
      for (const h of heredocs.splice(0)) {
        for (let isEnd = false; !isEnd && i < src.length; ) {
          const eol = src.indexOf('\n', i)
          const line = src.slice(i, eol === -1 ? src.length : eol)
          i = eol === -1 ? src.length : eol + 1
          isEnd = (h.isTabbed ? line.replace(/^\t+/, '') : line) === h.end
        }
      }
    } else if (/\s/.test(c)) {
      endWord()
      i++
    } else if (c === '<' || c === '>' || (c === '&' && src[i + 1] === '>')) {
      // `2>` の 2 は語ではない
      const fd = word as Word | null
      if (fd !== null && /^\d+$/.test(fd.text)) word = null
      endWord()
      const op = /^(?:&>>?|>>|>\||>&|>|<<<|<<-|<<|<&|<)/.exec(rest)?.[0] ?? c
      i += op.length
      if (src[i] === '(') return cut()
      redirect = op === '<<-' ? 'heredoc-tabbed' : op === '<<' ? 'heredoc' : op.startsWith('<') ? 'in' : 'out'
      // `>&2`・`2>&1` はファイルへの書き込みではない
      if (op === '>&' && /[\d-]/.test(src[i] ?? '')) add('&')
    } else if (c === '&' && src[i + 1] !== '&') {
      return null
    } else if (c === '&' || c === '|' || c === ';') {
      const op = /^(?:&&|\|\||\|&?|;+)/.exec(rest)?.[0] ?? c
      if (op.length > 1 && op.startsWith(';')) return cut()
      if (!endSegment(op === '|&' ? '|' : (op as Segment['joint'])) || (op === ';' && segments.length === 0)) return cut()
      i += op.length
    } else if (c === '(' && i === 0) {
      isInGroup = true
      i++
    } else if (c === ')' && isInGroup) {
      endWord()
      if (words.length === 0) return cut()
      isInGroup = false
      isGroupEnd = isAfterGroup = true
      i++
    } else if (c === '(' || c === ')' || c === '`') {
      return cut()
    } else {
      add(c)
      i++
    }
  }
  return endSegment('') ? { segments, isCut: isInGroup } : cut()
}

const LONG_FLAGS = '(?:(?:-y|--[\\w-]+(?:=\\S*)?)\\s+)*'
const WRAPPER_RE = new RegExp(`^(?:time|command|env|bunx|npx|(?:pnpm|yarn)\\s+(?:exec|dlx)|bundle\\s+exec|(?:uv|poetry|pipenv|hatch)\\s+run|timeout(?:\\s+-[ks]\\s+\\S+|\\s+--?[\\w-]+(?:=\\S+)?)*\\s+\\d\\S*)\\s+${LONG_FLAGS}`)
const RUNNER_RE = /^(vitest|jest|mocha|ava|pytest|rspec|phpunit|tox)(?=\s|$)/
const SUBCOMMAND_RE = /^(playwright|cypress|go|cargo|dotnet|swift|deno|flutter|mix|mvn|gradle|gradlew|make|rails|claude plugin)(?:\s+--?[\w-]+(?:=\S*)?)*\s+(test|nextest|run)(?=\s|$)/
/** 一覧・設定の表示、コンパイルだけ、監視や画面で走り続ける形 */
const NOT_RUN_RE = new RegExp(
  [
    '(?:^|\\s)(?:--help|-h|--version|--list|-list|--listTests|--collect-only|--co|--fixtures(?:-per-test)?|--markers|--setup-plan|--cache-show|--showConfig|--init|--clearCache|--no-run|--notest|--ui|--watch(?:All)?(?!=false)|--dry-run|-DskipTests|-Dmaven\\.test\\.skip)(?=[\\s=]|$)',
    '^vitest\\s+(?:list|init|watch|dev|bench)(?=\\s|$)',
    '^(?:vitest|mocha)\\s(?:.*\\s)?-w(?=\\s|$)',
    '^(?:vitest|jest)\\s(?:.*\\s)?-v(?=\\s|$)',
    '^tox\\s(?:.*\\s)?-(?:l|a|n)(?=\\s|$)',
    '^playwright\\s.*\\s--debug(?=\\s|$)',
    '^go\\s.*\\s-[cn](?=\\s|$)',
    '^gradlew?\\s(?:.*\\s)?-m(?=\\s|$)',
    '^make\\s(?:.*\\s)?-\\w*n\\w*(?=\\s|$)',
  ].join('|'),
)
/** テストを走らせるスクリプトの名前。test-utils.js・test-data-generator.py のような補助のスクリプトは読まない */
const SCRIPT_RE = /^(?:(?:bash|sh|zsh|node|python[\d.]*)\s+)?((?:run[-_]?)?tests?(?:[-_](?:all|unit|integration|e2e|ci|smoke))?\.(?:py|sh|js|ts|mjs)|test_(?!utils?\.|helpers?\.|data|fixtures?)\w+\.py)(?=\s|$)/
/** 別のディレクトリで走らせる指定 */
const DIR_FLAG_RE = /^(?:-C|(?:--prefix|--dir|--directory|--cwd|--manifest-path|--project-dir)(?:=|$))/
/** 作業ツリーを変えないコマンド */
const READ_ONLY_RE = /^(?:tail|head|grep|egrep|rg|cat|wc|echo|printf|true|ls|pwd)$/

/** パスが今の作業ツリーの中か。`..` と `~` は読まずに外とみなす */
function isInside(path: string, root: string): boolean {
  if (/^[~-]|(?:^|\/)\.\.(?:\/|$)/.test(path)) return false
  if (path.startsWith('/') && path !== root && !path.startsWith(`${root}/`)) return false
  // 作業ツリーの下に置いた別の worktree（.claude/worktrees/）は、別のブランチの作業
  return !/(?:^|\/)\.claude\/worktrees\//.test(path.startsWith('/') ? path.slice(root.length) : path)
}

/** 引数が、作業ツリーの外を指すか */
function pointsOutside(word: string, root: string): boolean {
  const v = word.replace(/^--?[\w-]+=/, '')
  return /^[/~]|\.\.(?:\/|$)|\.claude\/worktrees\//.test(v) && !isInside(v, root)
}

/** パッケージのスクリプト（`npm test` / `pnpm --filter x run test:unit`）。`test` の前のオプションだけを飛ばす */
function packageScript(words: string[]): string | null {
  const [pm = ''] = words
  if (!/^(?:npm|pnpm|yarn|bun)$/.test(pm)) return null
  for (let i = 1; i < words.length; i++) {
    const w = words[i] as string
    if (/^(?:--filter|-F|-w|--workspace)$/.test(w)) i++
    else if (w.startsWith('-') || w === 'run' || w === 'run-script') continue
    else return /^test(?::[\w:.-]+)?$/.test(w) && !/:(?:watch|ui|open)\b/.test(w) ? `${pm} ${w}` : null
  }
  return null
}

function testTool(segment: Segment, root: string): string | null {
  const start = segment.words.findIndex(w => !/^\w+=/.test(w.text))
  const own = start === -1 ? [] : segment.words.slice(start)
  if (own.length === 0 || own.some(w => w.hasVariable)) return null
  const texts = own.map(w => w.text.replace(/\s+/g, '_'))
  // `--` の後ろはスクリプトへの引数
  if ((texts.includes('--') ? texts.slice(0, texts.indexOf('--')) : texts).some(w => DIR_FLAG_RE.test(w))) return null
  let s = texts.join(' ')
  for (let prev = ''; prev !== s; ) {
    prev = s
    // pnpm vitest / yarn jest は exec を省いた形
    s = s.replace(/^\w+=\S*\s+/, '').replace(WRAPPER_RE, '').replace(/^(?:pnpm|yarn)\s+(?=(?:vitest|jest|mocha|ava|playwright|cypress)(?:\s|$))/, '')
  }
  const raw = s.split(' ')
  // 先頭は道具の場所（/usr/bin/python3 など）なので、スクリプトのときだけ見る
  if (raw.some((w, i) => (i > 0 || /\.(?:py|sh|js|ts|mjs)$/.test(w)) && pointsOutside(w, root))) return null
  // パス付きで呼んだものは名前だけにする（./node_modules/.bin/vitest・bash scripts/run-tests.sh）
  const words = raw.map((w, i) => (i < 2 && !w.startsWith('-') ? w.replace(/^.*\//, '') : w))
  s = words.join(' ')
  if (NOT_RUN_RE.test(s)) return null
  const py = /^python[\d.]*(?:\s+-[a-zA-Z]+)*?\s+-m\s+(pytest|unittest)(?=\s|$)/.exec(s)
  if (py) return py[1] as string
  if (/^node\s+--test(?=\s|$)/.test(s)) return 'node --test'
  const sub = SUBCOMMAND_RE.exec(s)
  if (sub) {
    const [, tool = '', verb = ''] = sub
    // run がテストなのは cypress だけ（go run・cargo run はプログラムの実行）
    if (verb === 'run') return tool === 'cypress' ? tool : null
    return /^(?:playwright|cypress)$/.test(tool) ? tool : `${tool} ${verb}`
  }
  return RUNNER_RE.exec(s)?.[1] ?? SCRIPT_RE.exec(s)?.[1] ?? packageScript(words)
}

const name = (s: Segment) => s.words[0]?.text ?? ''
const isCd = (s: Segment) => name(s) === 'cd' || name(s) === 'pushd'
/** 作業ツリーの中身を書き戻さない git（commit は hook が書き換えることがあるので、isHarmless には入れない） */
const isGitRecord = (s: Segment) => name(s) === 'git' && /^(?:add|commit|push|status|diff|log)$/.test(s.words[1]?.text ?? '')
const isHarmless = (s: Segment) => isCd(s) || (READ_ONLY_RE.test(name(s)) && !s.writes)

/** cd した後の場所（root からの相対）。読めないか、作業ツリーの外なら null */
function moved(dir: string, s: Segment, root: string): string | null {
  const [, to, ...more] = s.words
  if (to === undefined || more.length > 0 || to.hasVariable || !isInside(to.text, root)) return null
  const path = to.text.startsWith('/') ? to.text.slice(root.length) : `${dir}/${to.text}`
  return path.split('/').filter(p => p !== '' && p !== '.').join('/')
}

/** cd が失敗したときの bash・zsh のメッセージ。続くテストは、走っていないか別の場所で走っている */
export function isCdFailed(output: string): boolean {
  return /(?:^|[\s:])cd:(?:\d+:)?\s.*(?:no such file|not a directory|permission denied)/im.test(output)
}

/** prefix はコマンドを始めた場所（root からの相対。`git rev-parse --show-prefix`） */
export function detectTestRun(command: string, root: string, prefix: string, outcome: Outcome): TestRun | null {
  const parsed = split(command)
  if (parsed === null) return null
  const { segments, isCut } = parsed
  const base = prefix.replace(/\/$/, '')
  let dir: string | null = base
  let hasCd = false
  let tests: { index: number; tool: string; key: string }[] = []
  for (const [index, s] of segments.entries()) {
    // exit・exec の後ろには届かない。`a || npm test` は a が通れば走らない
    if (/^(?:exit|return|exec)$/.test(name(s))) break
    if (isCd(s)) {
      hasCd = true
      dir = dir === null ? null : moved(dir, s, root)
    } else if (name(s) === 'popd') {
      dir = null
    }
    const tool = testTool(s, root)
    if (tool !== null) {
      if (dir === null || segments.slice(0, index).some(p => p.joint === '||')) return null
      const text = s.words.map(w => (/\s/.test(w.text) ? JSON.stringify(w.text) : w.text)).join(' ')
      tests.push({ index, tool, key: dir === '' ? text : `${dir}\n${text}` })
    }
    if (s.isGroupEnd) dir = base
  }
  const [head] = tests
  if (head === undefined) return null
  let result: TestRun['result'] = 'unknown'
  if (outcome === 'error') {
    // 失敗したのがテストだと言えるのは、テストが 1 つで最後にあり、その前が cd か別の文のとき。set -e があれば手前で止まりうる
    const isReached = segments.slice(0, head.index).every(s => isCd(s) || (s.joint !== '&&' && name(s) !== 'set'))
    if (isCut || tests.length > 1 || head.index !== segments.length - 1 || !isReached) return null
    result = 'fail'
  } else if (outcome === 'ok' && !isCut && segments.slice(head.index, -1).every(s => s.joint === '&&')) {
    // 終了コード 0 がテストの合格を意味するのは、最初のテストから後ろが && だけでつながるとき（パイプは末尾の値になる）
    result = 'pass'
  } else {
    // 前のコマンドが && でつながっていれば、それが落ちてテストまで届いていないことがある
    tests = tests.filter(t => {
      for (let i = t.index - 1; i >= 0 && segments[i]?.joint !== ';'; i--) {
        if (segments[i]?.joint === '&&' && !isCd(segments[i] as Segment)) return false
      }
      return true
    })
  }
  const first = tests[0]?.index
  const last = tests.at(-1)?.index
  if (first === undefined || last === undefined) return null
  const isTest = (i: number) => tests.some(t => t.index === i)
  const between = segments.slice(first, last + 1).filter((_, i) => !isTest(first + i))
  const after = segments.slice(last + 1)
  let at: TestRun['at']
  if (!isCut && [...between, ...after].every(isHarmless)) at = 'last'
  else if ([...segments.slice(0, first), ...between].every(isHarmless)) at = 'first'
  // 前後が同じでも、テストの後に元へ戻したのなら（git stash && npm test && git stash pop）、今の中身はテストしていない
  else if (!isCut && [...between, ...after].every(s => isHarmless(s) || isGitRecord(s))) at = 'middle'
  else return null
  const runs = tests.map(({ tool, key }) => ({ tool, key }))
  return { runs: runs.filter((r, i) => runs.findIndex(x => x.key === r.key && x.tool === r.tool) === i), result, at, hasCd }
}

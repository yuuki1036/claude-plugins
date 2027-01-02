// update-all mod: `/update-all` をモデルを呼ばずにその場で実行する
//
// 手順は commands/update-all.md が正本で、ここはそれを順に実行するだけ。モデルに Bash で回させると
// トークンを使い、手順の取り違えも起きた（GitHub issue #271 のキャッシュ削除）。mods が無効な環境では
// 今までどおり markdown のコマンドがモデルに渡る。最初の変更（marketplace の再取得）の前に
// 前提が崩れたら（CLI が無い・一覧が読めない）、何も変えずにモデルの経路へ戻す
import type { EngineInterface, On, SessionSendResult } from 'claude-code'

import {
  changelogBetween,
  hubRereadText,
  hubTargets,
  installKey,
  isUpdatable,
  parseConfig,
  parseInstalled,
  parseMarketplace,
  placeLabel,
  refreshNotice,
  report,
  type HubNotice,
  type Installed,
  type MarketplaceEntry,
  type Migration,
  type RefreshFailure,
  type Row,
} from './update-all-lib'

type Run = { ok: boolean; stdout: string; stderr: string }

/** project / local scope のものは、入れた先を cwd に渡す（空なら今の cwd）。ほかの場所で update すると、別のプロジェクトの分が更新される */
async function cli($: EngineInterface, args: string[], timeoutMs = 120_000, cwd = ''): Promise<Run> {
  try {
    const r = await $.process.run(['claude', 'plugin', ...args], { timeoutMs, ...(cwd === '' ? {} : { cwd }) })
    return { ok: r.exitCode === 0, stdout: r.stdout, stderr: r.stderr }
  } catch (err) {
    return { ok: false, stdout: '', stderr: String(err) }
  }
}

/**
 * インストール済みの一覧。CLI が失敗するか、出力を読めなければ null。
 * installed_plugins.json が壊れていると、CLI は終了コード 0 で組み込みなどだけを返す（CC 2.1.358 で確認）。
 * plugin-manager 自身が入っている以上、更新できるものが 1 件も無い一覧は読めなかったとみなす
 */
async function listInstalled($: EngineInterface): Promise<Installed[] | null> {
  const r = await cli($, ['list', '--json'], 60_000)
  const list = r.ok ? parseInstalled(r.stdout) : null
  return list?.some(isUpdatable) ? list : null
}

async function readText($: EngineInterface, path: string): Promise<string | null> {
  try {
    const t = await $.fs.read(path)
    return typeof t === 'string' ? t : null
  } catch {
    return null
  }
}

/** marketplace.json の中身。登録先（known_marketplaces.json の installLocation）を優先する */
async function marketplace($: EngineInterface, home: string, mp: string): Promise<MarketplaceEntry[]> {
  let dir = `${home}/.claude/plugins/marketplaces/${mp}`
  const known = await readText($, `${home}/.claude/plugins/known_marketplaces.json`)
  if (known !== null) {
    try {
      const loc = (JSON.parse(known) as Record<string, { installLocation?: unknown }>)[mp]?.installLocation
      if (typeof loc === 'string' && loc !== '') dir = loc
    } catch {
      // 既定の場所で読む
    }
  }
  const text = await readText($, `${dir}/.claude-plugin/marketplace.json`)
  return text === null ? [] : parseMarketplace(text)
}

/** 入れた先のプロジェクトのディレクトリが消えているか。消した worktree の記録は一覧に残り続ける。確かめられなければ false */
async function isGone($: EngineInterface, projectPath: string): Promise<boolean> {
  if (projectPath === '') return false
  try {
    await $.fs.list(projectPath)
    return false
  } catch (err) {
    return /ENOENT/.test(String(err))
  }
}

/** scope を省くと、同じ id が複数の scope に入っているとき 1 つしか操作されない */
function scopeArgs(scope: string): string[] {
  return scope === '' ? [] : ['--scope', scope]
}

/** Phase 2.5 の旧プラグインを 1 件外す。uninstall が失敗したら、installed_plugins.json から同じ scope・プロジェクトの記録だけを消す */
async function uninstall($: EngineInterface, home: string, p: Installed): Promise<void> {
  if ((await cli($, ['uninstall', p.id, ...scopeArgs(p.scope)], undefined, p.projectPath)).ok) return
  const path = `${home}/.claude/plugins/installed_plugins.json`
  const text = await readText($, path)
  if (text === null) return
  try {
    const data = JSON.parse(text) as { plugins?: Record<string, { scope?: string; projectPath?: string }[]> }
    const entries = data.plugins?.[p.id]
    if (!data.plugins || !Array.isArray(entries)) return
    const kept = entries.filter(e => (e.scope ?? '') !== p.scope || (e.projectPath ?? '') !== p.projectPath)
    if (kept.length === entries.length) return
    if (kept.length > 0) data.plugins[p.id] = kept
    else delete data.plugins[p.id]
    await $.fs.write(path, JSON.stringify(data, null, 2))
  } catch {
    // 外せたかは、呼び出し元が一覧を取り直して決める
  }
}

async function run($: EngineInterface, args: string): Promise<string | null> {
  const home = (await $.env.get('HOME')) ?? ''
  // Phase 0
  const all = await listInstalled($)
  const self = all?.find(p => p.name === 'plugin-manager' && isUpdatable(p))
  if (!all || !self) return null
  const isAll = /(^|\s)--all(\s|$)/.test(args)
  const targets = isAll ? all.filter(isUpdatable) : all.filter(p => p.marketplace === self.marketplace)
  const config = parseConfig(await readText($, `${home}/.claude/plugin-manager/config.json`))

  // Phase 1: キャッシュは消さない（#271）
  const mps = [...new Set(targets.map(t => t.marketplace))]
  const refreshFailures: RefreshFailure[] = []
  for (const mp of mps) {
    $.ui.status(`update-all: marketplace ${mp} を再取得中`)
    // CLI は取得の段（pull・SSH と HTTPS の clone）ごとに 120 秒待つ。先に打ち切ると、CLI の出す理由を受け取れない
    const r = await cli($, ['marketplace', 'update', mp], 480_000)
    if (!r.ok) refreshFailures.push({ marketplace: mp, stderr: r.stderr, stdout: r.stdout })
  }
  const unrefreshed = new Set(refreshFailures.map(f => f.marketplace))
  const catalogs = new Map<string, MarketplaceEntry[]>()
  const readCatalogs = async () => {
    for (const mp of mps) catalogs.set(mp, await marketplace($, home, mp))
  }
  await readCatalogs()

  const gone = new Set<string>()
  for (const t of targets) if (await isGone($, t.projectPath)) gone.add(installKey(t))
  const count = targets.length - gone.size
  const scope = isAll
    ? `インストール済みの全プラグイン ${count} 件を対象に更新しました。`
    : `自作プラグイン（@${self.marketplace}）${count} 件を対象に更新しました。全件対象にする場合は /update-all --all`

  // Phase 2.5: deprecated → 後継（後継ごとに、旧と同じ scope・プロジェクトへ install → 旧を全部 uninstall）。
  // uninstall は userConfig・秘密の値・データ dir も消すので、後継が入ったと分かるまで旧に触らない（GitHub issue #881）
  const migrations: Migration[] = []
  const skipped: string[] = []
  const migrated = new Set<string>()
  const groups = new Map<string, Installed[]>()
  for (const t of targets) {
    const succ = catalogs.get(t.marketplace)?.find(e => e.name === t.name)?.supersededBy
    if (!succ || gone.has(installKey(t))) continue
    const key = `${succ}@${t.marketplace}`
    groups.set(key, [...(groups.get(key) ?? []), t])
  }
  for (const [to, group] of groups) {
    // managed は管理者が入れたもので、CLI の install / uninstall が受け付けない
    const from = group.filter(f => f.scope !== 'managed')
    if (config.autoMigrate && from.length < group.length) {
      const ids = [...new Set(group.filter(f => f.scope === 'managed').map(f => f.id))]
      migrations.push({ from: ids, to, ok: false, detail: 'managed scope のものは管理者が入れたので、ここでは移行できない' })
    }
    if (from.length === 0) continue
    const fromIds = [...new Set(from.map(f => f.id))]
    if (!config.autoMigrate) {
      skipped.push(`${fromIds.join(', ')} → ${to}`)
      continue
    }
    $.ui.status(`update-all: ${to} へ移行中`)
    // 後継が別のプロジェクトにだけあると、旧を外した場所では両方とも使えなくなるので、場所ごとに見る。
    // user scope にあっても入れる。project scope の設定はチームで共有され、ほかの人の user scope に後継があるとは限らない
    const places = new Map(from.map(f => [installKey({ ...f, id: to }), f]))
    for (const p of all) places.delete(installKey(p))
    const added: string[] = []
    let failedAt: string | null = null
    for (const f of places.values()) {
      if (!(await cli($, ['install', to, ...scopeArgs(f.scope)], undefined, f.projectPath)).ok) {
        failedAt = placeLabel(f)
        break
      }
      added.push(placeLabel(f))
    }
    if (failedAt !== null) {
      const both = added.length > 0 ? `。先に入った場所（${added.join('、')}）では、後継と併存している` : ''
      migrations.push({ from: fromIds, to, ok: false, detail: `${to} を ${failedAt} に install できなかったので、旧プラグインを残した${both}` })
      continue
    }
    for (const f of from) {
      await uninstall($, home, f)
      migrated.add(installKey(f))
    }
    const listed = parseInstalled((await cli($, ['list', '--json'], 60_000)).stdout)
    const keys = listed === null ? null : new Set(listed.map(installKey))
    const left = from.filter(f => keys?.has(installKey(f))).map(f => `${f.id}（${placeLabel(f)}）`)
    const detail = keys === null ? '一覧を取り直せず、旧プラグインが外れたかを確かめられなかった（`claude plugin list` で確かめる）'
      : left.length > 0 ? `移行は終わっていない。${left.join(', ')}は uninstall できず、後継と併存している` : ''
    migrations.push({ from: fromIds, to, ok: true, detail })
  }

  // Phase 3: 並列にせず更新。update が失敗しても uninstall → install に回さない。
  // 設定やデータが消えるうえ、無効にしてあったプラグインが有効に戻る（GitHub issue #881）
  const failed = new Set<string>()
  const rest = targets.filter(t => !migrated.has(installKey(t)))
  for (const [i, t] of rest.entries()) {
    if (gone.has(installKey(t))) continue
    $.ui.status(`update-all: ${i + 1}/${rest.length} ${t.name}`)
    if (!(await cli($, ['update', t.id, ...scopeArgs(t.scope)], undefined, t.projectPath)).ok) failed.add(installKey(t))
  }
  // `update` も一覧を取り直すので、一覧が Phase 1 の時点より新しくなっていることがある。古い写しと比べると、更新できたものが「未反映」になる
  await readCatalogs()

  // Phase 4 / 4.5
  const installedAfter = (await listInstalled($)) ?? (await listInstalled($))
  const after = new Map(installedAfter?.map(p => [installKey(p), p]))
  const rows: Row[] = []
  for (const t of rest) {
    const a = after.get(installKey(t))
    const who = { id: t.id, scope: t.scope, projectPath: t.projectPath, before: t.version }
    if (gone.has(installKey(t))) {
      rows.push({ ...who, after: null, result: 'gone' })
      continue
    }
    if (failed.has(installKey(t)) || a === undefined) {
      const isUnread = !failed.has(installKey(t)) && installedAfter === null
      rows.push({ ...who, after: null, result: isUnread ? 'unread' : 'error' })
      continue
    }
    const latest = catalogs.get(t.marketplace)?.find(e => e.name === t.name)?.version ?? null
    if (latest !== null && latest !== a.version) {
      rows.push({ ...who, after: a.version, result: 'stale', latest })
    } else if (a.version !== t.version) {
      const text = a.installPath ? await readText($, `${a.installPath}/CHANGELOG.md`) : null
      const changelog = text === null ? undefined : (changelogBetween(text, t.version, a.version) ?? undefined)
      rows.push({ ...who, after: a.version, result: 'updated', ...(changelog ? { changelog } : {}) })
    } else {
      // `update` が一覧を取り直せた回もありうるが、終了コードでは分からないので「未確認」に倒す
      rows.push({ ...who, after: a.version, result: unrefreshed.has(t.marketplace) ? 'unrefreshed' : 'unchanged' })
    }
  }

  // Phase 4.7: 自作マーケットプレイスの未インストール（deprecated は勧めない）。更新後の一覧を読めない回は、入っているものまで並ぶので出さない
  const missing: string[] = []
  if (installedAfter !== null && !config.ignoreMarketplaces.includes(self.marketplace)) {
    const idsAfter = new Set(installedAfter.map(p => p.id))
    for (const e of catalogs.get(self.marketplace) ?? []) {
      const id = `${e.name}@${self.marketplace}`
      if (e.supersededBy || idsAfter.has(id) || config.ignorePlugins.includes(id)) continue
      missing.push(id)
    }
  }

  // Phase 4.8: project-hub を更新した回だけ、hub 系のセッションへ読み直しを頼む（GitHub issue #460）
  // `--all` で入る別マーケットプレイスの同名プラグインは、hub が使う project-hub ではないので数えない
  // user scope にも入っていれば、その行だけを見る。1 つのプロジェクトの分が上がっても、ほかの hub は古い版を読んでいない
  const hubRows = rows.filter(r => r.id === `project-hub@${self.marketplace}`)
  const hubUser = hubRows.filter(r => r.scope === 'user')
  const hubWatched = hubUser.length > 0 ? hubUser : hubRows
  const hubRow = hubWatched.find(r => r.result === 'updated')
  const hubNotices = hubRow ? await notifyHubs($, home, hubRow, installedAfter?.find(p => p.id === hubRow.id && p.version === hubRow.after)?.installPath ?? '') : null

  const unreadAfter = installedAfter === null ? { isHubUnknown: hubWatched.some(r => r.result === 'unread') } : null
  $.ui.status(undefined)
  const text = report(scope, rows, migrations, skipped, missing, hubNotices, unreadAfter)
  return refreshFailures.length > 0 ? `${refreshNotice(refreshFailures, isAll)}\n\n${text}` : text
}

/** 動いている hub 系のセッションへ、更新後の SKILL.md を読み直すよう送る。project-hub のデータが無ければ 0 件 */
async function notifyHubs($: EngineInterface, home: string, row: Row, installPath: string): Promise<HubNotice[]> {
  // project-hub のデータの置き場所の決め方（hub.py の PROJECT_HUB_DIR / CLAUDE_CONFIG_DIR）に合わせる
  const configDir = (await $.env.get('CLAUDE_CONFIG_DIR')) || `${home}/.claude`
  const root = (await $.env.get('PROJECT_HUB_DIR')) || `${configDir}/project-hub`
  let dirs: string[]
  try {
    dirs = (await $.fs.list(root)).filter(e => e.kind === 'dir').map(e => e.name).sort()
  } catch {
    return []
  }
  const entries = []
  for (const project of dirs) {
    entries.push({
      project,
      config: await readText($, `${root}/${project}/config.json`),
      hub: await readText($, `${root}/${project}/hub.json`),
    })
  }
  const text = hubRereadText(row, installPath)
  // hub の会話で /update-all を打った回は、この結果をそのまま読むので自分には送らない。
  // hub.json の session_id は開き直すと古いまま残ることがあるので、会話の ID でも照合する（hub.py の SessionStart と同じ照合）
  const selfId = await $.session.id().catch(() => '')
  const selfHost = (await $.env.get('CLAUDE_CODE_HOST_SESSION_ID')) ?? ''
  const notices: HubNotice[] = []
  for (const t of hubTargets(entries)) {
    if (t.sessionId === selfId || (selfHost !== '' && t.hostSessionId === selfHost)) {
      notices.push({ name: t.name ?? t.sessionId, projects: t.projects, delivered: false, reason: 'このセッション自身（この結果を読めば足りる）' })
      continue
    }
    $.ui.status(`update-all: ${t.name ?? t.sessionId} へ読み直しを依頼中`)
    // session_id → 会話の ID（host_session_id）→ 名前の順に、届くまで試す（commands/update-all.md の Phase 4.8）。
    // session_id は会話を開き直すと hub の status が直すまで古い。会話の ID は開き直しても改名しても変わらない。
    // 名前は重なると宛先が決まらないので最後に回す
    let sent = await send($, { sessionId: t.sessionId }, text)
    if (!sent.isDelivered && t.hostSessionId !== null) sent = await send($, t.hostSessionId, text)
    if (!sent.isDelivered && t.name !== null) sent = await send($, t.name, text)
    const who = { name: t.name ?? t.sessionId, projects: t.projects }
    notices.push(sent.isDelivered ? { ...who, delivered: true } : { ...who, delivered: false, reason: sent.reason })
  }
  return notices
}

async function send($: EngineInterface, to: string | { sessionId: string }, text: string): Promise<SessionSendResult> {
  try {
    return await $.session.send({ to, text })
  } catch (err) {
    return { isDelivered: false, reason: String(err) }
  }
}

export function registerUpdateAll(on: On) {
  // 前提が崩れた（CLI が無い・一覧が読めない）ときは、何も変えずに markdown の手順をモデルに渡す
  on('command.run', { command: 'plugin-manager:update-all' }, async ($, e, next) => {
    const text = await run($, e.args)
    return text === null ? next(e) : { text }
  })
  // 名前空間なしで打たれ、そのまま届いた回
  on('command.run', { command: 'update-all' }, async ($, e, next) => {
    const text = await run($, e.args)
    return text === null ? next(e) : { text }
  })
}

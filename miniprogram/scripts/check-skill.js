// The WeChat AI skill (agent/foxyBank) against its contract, offline: WeChat's own limits and naming rules, mcp.json in
// step with the code, the pages and the bank routes it names, then every atomic interface run the way WeChat runs it
// (middleware chain, then the handler) against a stand-in bank, and its card's page loaded with what it hands over.
//   node miniprogram/scripts/check-skill.js           check (scripts/check.sh runs this)
//   node miniprogram/scripts/check-skill.js --write   regenerate agent/foxyBank/apis/schemas.js from mcp.json first
const fs = require('fs')
const path = require('path')

const MP = path.join(__dirname, '..')
const SKILL_DIR = path.join(MP, 'agent/foxyBank')
const BACKEND = path.join(MP, '../backend/app/api/miniprogram.py') // linking, chat, a plan's status
const BACKEND_SKILL = path.join(MP, '../backend/app/api/miniprogram_skill.py') // the skill's interfaces, under /skill
const bytes = (file) => Buffer.byteLength(fs.readFileSync(file, 'utf8'))
const read = (file) => fs.readFileSync(file, 'utf8')
let failures = 0
let passes = 0
function check(ok, what, detail) {
  if (ok) passes++
  else { failures++; console.log(`FAIL ${what}${detail !== undefined ? ` (${detail})` : ''}`) }
}

// --- schemas.js: the inputSchemas of mcp.json, for the contract middleware (the skill's JS can't read JSON files) ---
const mcp = JSON.parse(read(path.join(SKILL_DIR, 'mcp.json')))
const schemas = {}
for (const api of mcp.apis) schemas[api.name] = api.inputSchema
const SCHEMAS_FILE = path.join(SKILL_DIR, 'apis/schemas.js')
const generated = '// Generated from ../mcp.json by miniprogram/scripts/check-skill.js --write: do not edit by hand. The repo check\n' +
  '// fails when this and mcp.json differ, so the contract the middleware enforces is the one WeChat\'s AI reads.\n' +
  `module.exports = ${JSON.stringify(schemas, null, 2)}\n`
if (process.argv.includes('--write')) fs.writeFileSync(SCHEMAS_FILE, generated)
check(fs.existsSync(SCHEMAS_FILE) && read(SCHEMAS_FILE) === generated, 'apis/schemas.js matches mcp.json (run with --write)')

// --- WeChat's rules (小程序 AI 开发模式 docs, 13 November 2026) ---
const app = JSON.parse(read(path.join(MP, 'app.json')))
const pages = new Set(app.pages)
check(app.lazyCodeLoading === 'requiredComponents', 'app.json: lazyCodeLoading "requiredComponents"')
// WeChat refuses to build (preview, upload) when a permission's reason is longer than 30 characters (error 80058); the
// simulator doesn't check it, so it is checked here
for (const [scope, { desc }] of Object.entries(app.permission || {})) {
  check(typeof desc === 'string' && desc.length >= 1 && [...desc].length <= 30, `app.json: ${scope} reason within 30 characters`, desc && [...desc].length)
}
for (const api of app.requiredPrivateInfos || []) {
  const scope = { getLocation: 'scope.userLocation', getFuzzyLocation: 'scope.userFuzzyLocation', chooseLocation: 'scope.userLocation' }[api]
  check(!scope || (app.permission && app.permission[scope]), `app.json: ${api} has its permission reason`)
}
check(bytes(path.join(MP, app.agent.instruction)) <= 10000, 'AGENTS.md at most 10000 bytes', bytes(path.join(MP, app.agent.instruction)))
check(app.agent.skills.length >= 1 && app.agent.skills.length <= 30, 'between 1 and 30 skills')
for (const decl of app.agent.skills) {
  const dir = path.join(MP, decl.path)
  const pkg = (app.subPackages || []).find((p) => decl.path.replace(/^\//, '').startsWith(p.root + '/'))
  check(pkg && pkg.independent === true, `${decl.name}: in an independent subpackage`)
  check(/^[A-Za-z][A-Za-z0-9_-]*$/.test(decl.name) && decl.description.length >= 10, `${decl.name}: plain name and a description`)
  check(bytes(path.join(dir, 'SKILL.md')) <= 16000, `${decl.name}: SKILL.md at most 16000 bytes`, bytes(path.join(dir, 'SKILL.md')))
  const decls = JSON.parse(read(path.join(dir, 'mcp.json')))
  const counted = Buffer.byteLength(JSON.stringify({ apis: decls.apis.map(({ outputSchema, ...rest }) => rest) }))
  check(counted <= 24000, `${decl.name}: mcp.json at most 24000 bytes without outputSchema`, counted)
}
if (app.agent.pageMetadata) {
  const metaFile = path.join(MP, app.agent.pageMetadata)
  check(bytes(metaFile) <= 8000, 'page-meta.json at most 8000 bytes', bytes(metaFile))
  for (const p of JSON.parse(read(metaFile)).pages) {
    check(pages.has(p.path.split('?')[0]) && p.name && p.description, `page-meta: ${p.path} is a page with a name and description`)
  }
}

// --- mcp.json in step with the code, the pages and the bank ---
const index = read(path.join(SKILL_DIR, 'index.js'))
const registered = [...index.matchAll(/register(?:API)?\('(\w+)'/g)].map((m) => m[1]).sort()
const declared = mcp.apis.map((a) => a.name).sort()
check(JSON.stringify(registered) === JSON.stringify(declared), 'every interface in mcp.json is registered, and only those', `${declared} / ${registered}`)
check(new Set(declared).size === declared.length, 'interface names are unique')
const skillMd = read(path.join(SKILL_DIR, 'SKILL.md'))
const named = [...skillMd.matchAll(/\b([a-z]+[A-Z]\w+)\b/g)].map((m) => m[1]).filter((n) => !declared.includes(n) && !['payeeId', 'foxyBank'].includes(n))
check(named.length === 0, 'SKILL.md names only real interfaces', named.join(','))
check(!/忽略(之前|以上)|你现在是|ignore (all|previous)/i.test(skillMd + JSON.stringify(mcp)), 'no instruction-overriding wording')
// In the bank's repo the routes are checked too; in the Mini Program's own repo (no backend beside it) that part is skipped
const HAS_BACKEND = fs.existsSync(BACKEND) && fs.existsSync(BACKEND_SKILL)
if (!HAS_BACKEND) console.log('skip: no backend beside this folder, so the bank routes are not checked')
const routes = HAS_BACKEND ? read(BACKEND) : ''
const skillRoutes = HAS_BACKEND ? read(BACKEND_SKILL) : ''
if (HAS_BACKEND) check(skillRoutes.includes('APIRouter(prefix="/api/channels/miniprogram/skill")'), 'the skill routes sit under /api/channels/miniprogram/skill')
// a route the skill calls, in the module that serves it
const served = (method, route) => route.startsWith('/skill/')
  ? skillRoutes.includes(`@router.${method}("${route.slice(6)}")`)
  : routes.includes(`@channel_side.${method}("${route}")`)
const pageFiles = (p) => ['.js', '.wxml', '.json', '.wxss'].every((ext) => fs.existsSync(path.join(MP, p + ext)))
function pageLinks(schema, where, out) {
  if (!schema || typeof schema !== 'object') return
  for (const [key, prop] of Object.entries(schema.properties || {})) {
    if (prop.format === 'page-link') out.push({ key, prop, siblings: schema.properties, where })
    pageLinks(prop, `${where}.${key}`, out)
    if (prop.items) pageLinks(prop.items, `${where}.${key}[]`, out)
  }
}
for (const api of mcp.apis) {
  check(api.inputSchema && api.inputSchema.type === 'object' && api.description.length > 20, `${api.name}: object inputSchema, real description`)
  for (const [k, v] of Object.entries(api.inputSchema.properties || {})) check(v.description && v.description.length >= 10, `${api.name}.${k}: described`)
  const file = path.join(SKILL_DIR, 'apis', api.name + '.js')
  check(fs.existsSync(file), `${api.name}: apis/${api.name}.js exists`)
  const page = api._meta && api._meta.ui && api._meta.ui.pagePath
  check(page && pages.has(page.replace(/^\//, '')) && pageFiles(page.replace(/^\//, '')), `${api.name}: card page ${page} is a page in app.json`)
  const links = []
  pageLinks(api.outputSchema, api.name, links)
  for (const l of links) {
    const text = l.siblings[l.prop['x-link-text-field']]
    check(l.prop.type === 'string' && text && text.type === 'string', `${l.where}.${l.key}: page-link with a string x-link-text-field beside it`)
  }
  if (fs.existsSync(file)) {
    for (const m of read(file).matchAll(/call\('(GET|POST)', '([^'?]+)'/g)) {
      const route = m[2].startsWith('/skill/') || m[2] === '/message' || m[2] === '/me' ? m[2] : null
      if (HAS_BACKEND) check(route && served(m[1].toLowerCase(), route), `${api.name}: bank route ${m[1]} ${m[2]} exists`)
    }
  }
}

// --- run it the way WeChat does: the middleware chain around each handler, against a stand-in bank ---
const store = new Map()
const sent = []
const PLAN = 'plan-1234-abcd'
function bankAnswer(method, route, data) {
  if (route === '/me') return [200, { name: '张*' }]
  if (route === '/skill/accounts') {
    return [200, { as_of: '2026-11-15', cash_yuan: 52340.5, month_spend_yuan: 3120, month_income_yuan: 15000,
      accounts: [{ kind: 'checking', name: '活期账户', tail: '4021', balance_yuan: 12340.5 }, { kind: 'savings', name: '储蓄账户', tail: '7788', balance_yuan: 40000 }] }]
  }
  if (route === '/skill/spending') {
    return [200, { period: data.period, start: data.period === 'year' ? '2025-01-01' : '2026-10-01', end: '2026-10-31', complete: true,
      spend_yuan: 4200, income_yuan: 15000, previous_spend_yuan: 3900,
      categories: [{ category: '餐饮', spend_yuan: 1500, previous_yuan: 1200 }, { category: '购物', spend_yuan: 900, previous_yuan: 1100 }] }]
  }
  if (route === '/skill/payees') {
    return [200, { payees: [{ payee_id: 'p-mom', name: '王秀英', note: '妈妈', bank: '中联银行', account_tail: '1234' },
      { payee_id: 'p-landlord', name: '周凯', note: '房东', bank: '招商银行', account_tail: '5678' }] }]
  }
  if (route === '/skill/transfer') {
    if (data.payee_id !== 'p-mom') return [404, { code: 'PAYEE_NOT_FOUND' }]
    return [200, { plan_id: PLAN, status: 'awaiting_approval', tier: 'yellow', waiting_for_confirmation: true,
      summary: '向 王秀英（妈妈）转账 ¥200.00', amount_yuan: data.amount_yuan, payee: '王秀英', account_tail: '1234',
      needs: '在 App 里点确认', error: null, confirm_url: `https://bank.example/#/confirm/${PLAN}` }]
  }
  if (route === '/message' && /火锅/.test(data.text)) {
    return [200, { conversation: 'conv-ai-1', replies: [{ kind: 'text', text: '我来找找附近的火锅：都是地图上真实的地方。' },
      { kind: 'places', what: '火锅', near: null, party: null, date: null, time: null, ref: PLAN, bookable: true }] }]
  }
  if (route === '/message') {
    const confirm = /转/.test(data.text)
    return [200, { conversation: 'conv-ai-1', replies: [{ kind: 'text', text: confirm ? '已安排，请确认。' : '账单日是每月 5 日。' }]
      .concat(confirm ? [{ kind: 'confirm', plan_id: PLAN, tier: 'yellow', lines: ['向 王秀英 转账 ¥200.00'], text: '需要你在中联银行 App 里确认：', needs: '点一下确认', url: `https://bank.example/#/confirm/${PLAN}` }] : []) }]
  }
  return [404, {}]
}
const middlewares = []
const handlers = {}
global.wx = {
  getStorageSync: (k) => (store.has(k) ? store.get(k) : ''),
  setStorageSync: (k, v) => store.set(k, v),
  removeStorageSync: (k) => store.delete(k),
  request({ url, method, data, header, success }) {
    const route = url.replace(/^.*\/api\/channels\/miniprogram/, '')
    sent.push({ method, route, header })
    const [statusCode, body] = bankAnswer(method, route, data || {})
    setTimeout(() => success({ statusCode, data: body }), 0)
  },
  modelContext: {
    createSkill: (p) => {
      check(app.agent.skills.some((s) => s.path === p), 'createSkill uses the path declared in app.json', p)
      return { registerAPI: (n, f) => { handlers[n] = f }, use: (m) => middlewares.push(m) }
    }
  }
}
const quiet = { info: console.info, error: console.error }
console.info = () => {}
console.error = () => {}
require(path.join(SKILL_DIR, 'index.js'))

// outer -> inner -> handler -> inner -> outer, as the docs describe
async function run(name, args, context) {
  let result
  const chain = middlewares.reduceRight((next, m) => () => m({ name, skillPath: '/agent/foxyBank', arguments: args }, next),
    async () => { result = await handlers[name](args, context) })
  await chain()
  return result
}
async function rejected(name, args) {
  const before = sent.length
  try { await run(name, args) } catch (e) { return sent.length === before && /参数不符合接口约定/.test(e.message) ? e.message : '' }
  return ''
}
const said = (r) => (r && r.content && r.content[0] && r.content[0].text) || ''

// a page module loaded with a stand-in Page(), then opened as WeChat opens a card: the handoff waits under its page id
function openPage(page, payload, query) {
  let config = null
  global.Page = (c) => { config = c }
  global.getApp = () => ({ globalData: { lang: 'zh', token: '', base: '', agentHandoffs: { 7: payload } } })
  const file = require.resolve(path.join(MP, page))
  delete require.cache[file]
  require(file)
  const inst = Object.assign({}, config, { data: JSON.parse(JSON.stringify(config.data)), getPageId: () => 7 })
  inst.setData = (d) => Object.assign(inst.data, d)
  inst.onLoad.call(inst, query || {})
  return inst.data
}
const queryOf = (q) => Object.fromEntries(new URLSearchParams(q || ''))

;(async () => {
  // not linked: no bank call, and the framework is told to call linkBank, whose card opens the link page
  const unlinked = await run('getAccountSummary', {})
  check(!unlinked.isError && unlinked.apiCalls && unlinked.apiCalls[0].name === 'linkBank' && sent.length === 0,
    'not linked: chains to linkBank without calling the bank')
  const link = await run('linkBank', {})
  check(link.handoff && link.handoff().query === 'from=ai' && !/\d{6}/.test(said(link)), 'linkBank: card to the link page, never asks for the code in chat')

  store.set('base', 'https://bank.example')
  store.set('token', 'tok_for_the_check_only_0123456789')
  store.set('lang', 'zh')
  const already = await run('linkBank', {})
  check(already.structuredContent.linked === true && !already.handoff, 'linkBank when linked: says so, no card')

  // the contract middleware: wrong arguments stop before the bank
  check(await rejected('getSpendingReport', { period: 'decade' }), 'getSpendingReport period outside the enum is refused')
  check(await rejected('getSpendingReport', { offset: '-1' }), 'getSpendingReport offset as a string is refused')
  check(await rejected('getSpendingReport', { offset: 3 }), 'getSpendingReport offset above 0 is refused')
  check(await rejected('prepareTransfer', { amountYuan: 200 }), 'prepareTransfer without payeeId is refused')
  check(await rejected('prepareTransfer', { payeeId: 'p-mom', amountYuan: 0 }), 'prepareTransfer amount 0 is refused')
  check(await rejected('prepareTransfer', { payeeId: 'p-mom', amountYuan: 200, memo: '很'.repeat(41) }), 'prepareTransfer memo over 40 is refused')
  const log = store.get('skillLog') || []
  check(log.length && log[0].outcome === 'invalid' && !JSON.stringify(log).includes('p-mom'), 'call log: refusals logged, no arguments kept')

  // reads: masked data, the next action in the content, a card that opens its page on the same data
  const acc = await run('getAccountSummary', {})
  check(acc.structuredContent.accounts.every((a) => a.tail.length === 4) && /卡片/.test(said(acc)), 'getAccountSummary: tails only, points to its card')
  const accPage = openPage("pages/accounts/accounts", acc.handoff({ result: acc }).payload)
  check(accPage.state === 'ready' && accPage.data.cash === '¥52,340.50' && accPage.data.accounts.length === 2, 'accounts page shows the handed-over balances', accPage.data && accPage.data.cash)
  check(pages.has(acc.structuredContent.detailPath), 'getAccountSummary: detailPath is a real page')

  const sp = await run('getSpendingReport', { period: 'month', offset: -1 })
  const spHand = sp.handoff({ result: sp })
  check(spHand.query === 'period=month&offset=-1' && sp.structuredContent.title === '2026年10月支出', 'getSpendingReport: card carries the period', spHand.query)
  const spPage = openPage('pages/spending/spending', spHand.payload, queryOf(spHand.query))
  check(spPage.state === 'ready' && spPage.offset === -1 && spPage.data.rows[0].category === '餐饮' && /多 8%/.test(spPage.data.change),
    'spending page shows the handed-over report, same period', spPage.data && spPage.data.change)
  check(pages.has(sp.structuredContent.detailPath.split('?')[0]), 'getSpendingReport: detailPath is a real page')

  const py = await run('listPayees', {})
  const pyPage = openPage('pages/payees/payees', py.handoff().payload)
  check(py.structuredContent.payees.length === 2 && pyPage.payees.length === 2 && pyPage.payees[0].tail === '1234', 'payees page shows the handed-over payees')

  // a transfer: planned, never paid; the card opens the confirm page on that plan
  const tr = await run('prepareTransfer', { payeeId: 'p-mom', amountYuan: 200 })
  const trHand = tr.handoff()
  check(!tr.isError && /还没有转出/.test(said(tr)) && !/已转账|转账成功/.test(said(tr).replace('不要说已经转账成功', '')), 'prepareTransfer: says not sent yet')
  check(trHand.query === `planId=${PLAN}` && trHand.payload.item.plan_id === PLAN, 'prepareTransfer: card carries the plan id and the plan')
  check(tr.structuredContent.confirmPath === `pages/confirm/confirm?planId=${PLAN}` && !('confirm_url' in tr.structuredContent), 'prepareTransfer: page link by plan id, no web URL for the model')
  const cfPage = openPage('pages/confirm/confirm', trHand.payload, queryOf(trHand.query))
  check(cfPage.item && cfPage.item.plan_id === PLAN && cfPage.item.waiting === true, 'confirm page shows the handed-over plan')
  const traced = sent.filter((s) => s.route === '/skill/transfer').pop()
  check(traced && /^wxai-[a-z0-9]+-[a-z0-9]+$/.test(traced.header['X-Skill-Trace']), 'each bank call carries the trace id', traced && traced.header['X-Skill-Trace'])
  const other = await run('prepareTransfer', { payeeId: 'p-landlord', amountYuan: 200 })
  check(other.isError && /listPayees/.test(said(other)), 'prepareTransfer: a payee the bank does not know → told to use listPayees')

  // askFoxy: the customer's own words; the card carries the chat on, or opens the confirm page
  const noWords = await run('askFoxy', {}, {})
  check(noWords.isError && sent.slice(-1)[0].route !== '/message', 'askFoxy without the user\'s words: no call')
  const q = await run('askFoxy', {}, { query: '信用卡账单日是哪天' })
  const qHand = q.handoff()
  check(!qHand.path && qHand.payload.question === '信用卡账单日是哪天' && qHand.payload.conversation === 'conv-ai-1', 'askFoxy: card carries the chat on')
  const c = await run('askFoxy', {}, { query: '给妈妈转200' })
  const cHand = c.handoff()
  check(cHand.path === '/pages/confirm/confirm' && cHand.payload.item.plan_id === PLAN && /不要说已经办好/.test(said(c)), 'askFoxy: something to confirm → card opens the confirm page')
  const pl = await run('askFoxy', {}, { query: '附近有什么好吃的火锅' })
  const plHand = pl.handoff()
  check(!plHand.path && plHand.payload.places && plHand.payload.places.what === '火锅' && pl.structuredContent.placesSearch.what === '火锅' &&
    /不要自己编造/.test(said(pl)), 'askFoxy: places → card opens the chat with the places card, the model told not to invent places')
  // the chat page, opened from that card: the places card is in the imported chat, waiting to search on this phone
  let chatConfig = null
  global.Page = (cfg) => { chatConfig = cfg }
  global.requirePlugin = () => { throw new Error('no plugins here') }
  const saved = new Map()
  const realStore = { get: wx.getStorageSync, set: wx.setStorageSync }
  wx.getStorageSync = (k) => (saved.has(k) ? saved.get(k) : '')
  wx.setStorageSync = (k, v) => saved.set(k, v)
  wx.getWindowInfo = () => ({ statusBarHeight: 20, windowWidth: 375 })
  wx.getMenuButtonBoundingClientRect = () => ({ top: 24, height: 32, left: 280 })
  global.getApp = () => ({ globalData: { lang: 'zh', token: '', base: '', agentHandoffs: { 9: plHand.payload } } })
  require(path.join(MP, 'pages/chat/chat.js'))
  const chatPage = Object.assign({}, chatConfig, { data: JSON.parse(JSON.stringify(chatConfig.data)), getPageId: () => 9 })
  chatPage.setData = (d) => Object.assign(chatPage.data, d)
  chatPage.onLoad.call(chatPage, {})
  const imported = (saved.get('chats') || [])[0]
  check(imported && imported.server === 'conv-ai-1' && imported.items.some((i) => i.kind === 'places' && i.what === '火锅' && !i.found),
    'chat page: the AI\'s places come over as a card to search on this phone')
  wx.getStorageSync = realStore.get
  wx.setStorageSync = realStore.set

  const outcomes = (store.get('skillLog') || []).map((r) => r.outcome)
  check(outcomes.includes('ok') && outcomes.includes('refused') && outcomes.includes('invalid') && outcomes.includes('chained'), 'call log: ok, refused, invalid and chained all recorded', outcomes.join(','))

  console.info = quiet.info
  console.error = quiet.error
  console.log(`skill contract: ${passes} passed, ${failures} failed`)
  process.exit(failures ? 1 : 0)
})().catch((e) => {
  console.info = quiet.info
  console.error = quiet.error
  console.log('FAIL the run itself:', e && e.stack)
  process.exit(1)
})

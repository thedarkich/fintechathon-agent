// 小狐's skill for WeChat's own AI (小程序 AI 开发模式): registers the atomic interfaces declared in mcp.json.
// The path matches agent.skills[].path in app.json.
const contract = require('./apis/contract')
const trace = require('./apis/trace')

const skill = wx.modelContext.createSkill('/agent/foxyBank')

// what the interface itself answered (a refusal still returns normally), for the call log
let outcome = ''

function register(name, handler) {
  skill.registerAPI(name, async (args, context) => {
    const result = await handler(args, context)
    outcome = result && result.isError ? 'refused' : result && result.apiCalls ? 'chained' : 'ok'
    return result
  })
}

register('getAccountSummary', require('./apis/getAccountSummary'))
register('getSpendingReport', require('./apis/getSpendingReport'))
register('listPayees', require('./apis/listPayees'))
register('prepareTransfer', require('./apis/prepareTransfer'))
register('askFoxy', require('./apis/askFoxy'))
register('linkBank', require('./apis/linkBank'))

// 1. outermost: one trace id per call (sent to the bank, kept in its audit log), timing, and a local log of the call
skill.use(async (ctx, next) => {
  const call = trace.start(ctx.name)
  outcome = ''
  try {
    await next()
    trace.finish(call, outcome || 'ok')
  } catch (e) {
    trace.finish(call, e && e.invalid ? 'invalid' : 'error')
    throw e
  }
})

// 2. the contract: arguments that don't fit mcp.json's inputSchema stop before anything reaches the bank
skill.use(async (ctx, next) => {
  const wrong = contract.problems(ctx.name, ctx.arguments)
  if (wrong.length) {
    const error = new Error(`参数不符合接口约定：${wrong.join('；')}。请按接口说明改正后再调用；缺的信息先问用户，不要猜。`)
    error.invalid = true
    throw error
  }
  await next()
})

// 3. innermost: an unexpected failure becomes a plain instruction for the model instead of a stack trace
skill.use(async (ctx, next) => {
  try {
    await next()
  } catch (e) {
    console.error('[foxyBank]', ctx.name, e && e.message)
    throw new Error('银行接口出错了，请告诉用户稍后再试，不要重复调用。')
  }
})

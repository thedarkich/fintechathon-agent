// 小狐's skill for WeChat's own AI (小程序 AI 开发模式): registers the atomic interfaces declared in mcp.json.
// The path matches agent.skills[].path in app.json.
const skill = wx.modelContext.createSkill('/agent/foxyBank')

skill.registerAPI('getAccountSummary', require('./apis/getAccountSummary'))
skill.registerAPI('getSpendingReport', require('./apis/getSpendingReport'))
skill.registerAPI('listPayees', require('./apis/listPayees'))
skill.registerAPI('prepareTransfer', require('./apis/prepareTransfer'))
skill.registerAPI('askFoxy', require('./apis/askFoxy'))

// every call: errors become a plain answer for the model instead of an exception
skill.use(async (ctx, next) => {
  try {
    await next()
  } catch (e) {
    console.error('[foxyBank]', ctx.name, e && e.message)
    throw new Error('银行接口出错了，请告诉用户稍后再试，不要重复调用。')
  }
})

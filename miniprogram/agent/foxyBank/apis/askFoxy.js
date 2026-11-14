// askFoxy: anything else about the customer's money, passed to 小狐 in the customer's own words (the platform hands us
// this turn's text, so the model doesn't retell it). 小狐's pipeline screens it, plans with the bank's rules and answers;
// anything that would move money comes back as a plan waiting for the yes in the bank app.
const { call, text, failure } = require('./bank')

module.exports = async function askFoxy(args = {}, context = {}) {
  const query = String(context.query || '').trim()
  if (!query) {
    return { isError: true, content: text('没有拿到用户这一轮的原话。请请用户把问题再说一遍，不要替用户编写问题。') }
  }
  const conversation = wx.getStorageSync('aiConversation') || ''
  const sent = await call('POST', '/message',
    Object.assign({ text: query.slice(0, 1000) }, conversation ? { conversation } : { new: true }), 60000)
  if (sent.status !== 200) return failure(sent)
  if (sent.data.conversation) wx.setStorageSync('aiConversation', sent.data.conversation)
  const replies = sent.data.replies || []
  const confirm = replies.find((r) => r.kind === 'confirm')
  const said = replies.filter((r) => r.kind === 'text').map((r) => r.text).join('\n')
  const result = {
    isError: false,
    content: text((said ? `小狐的回答：${said}` : '小狐已处理。') +
      (confirm ? ' 其中有一项需要确认，钱或设置都还没有变动：请告诉用户回到中联银行 App 确认，并引导点开下方的小程序卡片。不要说已经办好。'
        : ' 请用自然的话把小狐的回答转述给用户，金额和日期保持原样。')),
    structuredContent: {
      answer: said,
      needsConfirmation: Boolean(confirm),
      confirmation: confirm ? { planId: confirm.plan_id, tier: confirm.tier, lines: confirm.lines, needs: confirm.needs } : null
    }
  }
  if (confirm) result.handoff = () => ({ query: `planId=${encodeURIComponent(confirm.plan_id)}`, payload: { item: confirm } })
  return result
}

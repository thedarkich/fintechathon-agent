// askFoxy: anything else about the customer's money, passed to 小狐 in the customer's own words (the platform hands us
// this turn's text, so the model doesn't retell it). 小狐's pipeline screens it, plans with the bank's rules and answers;
// anything that would move money comes back as a plan waiting for the yes in the bank app. The card opens 小狐's chat
// with this question and answer, to carry on there; when something needs a yes, it opens the confirm page instead.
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
  // places (a restaurant, a café): the Mini Program's chat card searches the maps with the phone's location
  const places = replies.find((r) => r.kind === 'places')
  const said = replies.filter((r) => r.kind === 'text').map((r) => r.text).join('\n')
  let next = ' 请用自然的话把小狐的回答转述给用户，金额和日期保持原样；想接着和小狐聊，可以点开下方的小程序卡片。'
  if (confirm) next = ' 其中有一项需要确认，钱或设置都还没有变动：请告诉用户回到中联银行 App 确认，并引导点开下方的小程序卡片。不要说已经办好。'
  else if (places) {
    next = ` 小狐要在地图上找${places.near ? places.near + '附近' : '用户附近'}的${places.what}，结果在小程序里：请引导用户点开下方的小程序卡片查看真实的地点` +
      (places.bookable ? '，看中哪家可以在那里订座（订座要回到中联银行 App 确认）。' : '。') + '不要自己编造店名、评分或地址。'
  }
  const result = {
    isError: false,
    content: text((said ? `小狐的回答：${said}` : '小狐已处理。') + next),
    structuredContent: {
      answer: said,
      needsConfirmation: Boolean(confirm),
      confirmation: confirm ? { planId: confirm.plan_id, tier: confirm.tier, lines: confirm.lines, needs: confirm.needs } : null,
      placesSearch: places ? { what: places.what, near: places.near || null } : null
    }
  }
  result.handoff = confirm
    ? () => ({ path: '/pages/confirm/confirm', query: `planId=${encodeURIComponent(confirm.plan_id)}`, payload: { item: confirm } })
    : () => ({ query: '', payload: { question: query.slice(0, 1000), answer: said, conversation: sent.data.conversation || '', places: places || null } })
  return result
}

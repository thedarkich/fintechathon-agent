// linkBank: the card that opens the Mini Program's link page, where the customer types the 6-digit code from the bank
// app. Called by the customer's own request, or chained by the framework (apiCalls) when another interface finds this
// WeChat unlinked. The code is never asked for or typed in the AI chat: only on the page.
const { call, text } = require('./bank')

module.exports = async function linkBank() {
  const me = await call('GET', '/me')
  if (me.status === 200) {
    return {
      isError: false,
      content: text(`这个微信已经绑定了中联银行账户（${me.data.name || '已绑定'}），不需要再绑定。请继续处理用户刚才的需求。`),
      structuredContent: { linked: true }
    }
  }
  return {
    isError: false,
    content: text('已准备好绑定页面。请告诉用户：点开下方的小程序卡片，在页面里输入中联银行 App「微信助手」页给出的 6 位绑定码（10 分钟内有效，只能用一次）。不要让用户把绑定码发在对话里。'),
    structuredContent: { linked: false },
    handoff: () => ({ query: 'from=ai', payload: {} })
  }
}

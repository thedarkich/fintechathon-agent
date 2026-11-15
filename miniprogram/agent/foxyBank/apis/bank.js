// The skill's calls to the bank. Atomic interfaces run in WeChat's own JS environment, not the Mini Program's, so they
// read the address and the link token the Mini Program stored when the customer linked it (storage is shared). The
// token can only ask and plan: nothing here can approve or pay.
const trace = require('./trace')

function lang() {
  return wx.getStorageSync('lang') === 'en' ? 'en' : 'zh'
}

// { status, data }: status 0 when the bank could not be reached, -1 when this WeChat isn't linked yet
function call(method, path, data, timeout) {
  const base = wx.getStorageSync('base')
  const token = wx.getStorageSync('token')
  if (!base || !token) return Promise.resolve({ status: -1, data: {} })
  const header = { 'content-type': 'application/json', Authorization: `Bearer ${token}` }
  if (trace.id()) header['X-Skill-Trace'] = trace.id() // the bank's audit log records the same id
  return new Promise((resolve) => {
    wx.request({
      url: String(base).replace(/\/+$/, '') + '/api/channels/miniprogram' + path,
      method,
      data: Object.assign({ lang: lang() }, data || {}),
      timeout: timeout || 30000,
      header,
      success: (res) => resolve({ status: res.statusCode, data: res.data || {} }),
      fail: () => resolve({ status: 0, data: {} })
    })
  })
}

function text(t) {
  return [{ type: 'text', text: t }]
}

// The answer for a call that did not work: what happened (the fact), and what to do instead (the action).
function failure(res) {
  const code = (res.data && (res.data.code || (res.data.detail && res.data.detail.code))) || ''
  if (res.status === -1 || code === 'NOT_LINKED') {
    // not an error to recover from by retrying: the framework calls linkBank next, whose card opens the link page
    return {
      isError: false,
      content: text('这个微信还没有绑定中联银行账户，所以查不到也办不了。接下来会为用户打开绑定卡片；请告诉用户先在银行 App 的「微信助手」页获取 6 位绑定码，绑定后再说一次要办的事。绑定前不要再调用其他银行接口。'),
      structuredContent: { linked: false },
      apiCalls: [{ name: 'linkBank', arguments: {} }]
    }
  }
  if (code === 'LOCKED') {
    return { isError: true, content: text('银行的安全锁已开启，助手暂停服务。请告诉用户：需要在中联银行 App 里核实身份解除安全锁，解除前不要再调用银行相关接口。') }
  }
  if (code === 'PAYEE_NOT_FOUND') {
    return { isError: true, content: text('收款人列表里没有这个 payeeId。请先调用 listPayees 取得真实的 payeeId，再调用 prepareTransfer；不要自己编造或沿用示例 id。') }
  }
  if (res.status === 0) {
    return { isError: true, content: text('暂时连不上中联银行的服务器。请告诉用户稍后再试，这一轮不要重复调用。') }
  }
  const message = (res.data && (res.data.message_zh || (res.data.detail && res.data.detail.message_zh))) || '银行没有完成这次请求。'
  return { isError: true, content: text(`${message} 请把原因告诉用户，不要换个参数自动重试。`) }
}

module.exports = { call, text, failure, lang }

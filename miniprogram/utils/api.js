// Calls to the bank's Mini Program channel (backend/app/api/miniprogram.py). Every call carries only this Mini
// Program's own token; none can approve, verify or reach any other part of the bank.
const PREFIX = '/api/channels/miniprogram'

function app() {
  return getApp()
}

function t(zh, en) {
  return app().globalData.lang === 'en' ? en : zh
}

// The bank answers errors as { message_zh, message_en, code }; anything else is the network.
function errorOf(res) {
  const data = (res && res.data) || {}
  const detail = data.detail || data
  const message = app().globalData.lang === 'en' ? detail.message_en : detail.message_zh
  const error = new Error(message || t('银行暂时没有回应，请稍后再试。', 'The bank did not answer. Try again in a moment.'))
  error.code = detail.code || (res ? `HTTP_${res.statusCode}` : 'NETWORK')
  return error
}

function call(method, path, data) {
  const { base, token } = app().globalData
  return new Promise((resolve, reject) => {
    wx.request({
      url: base.replace(/\/$/, '') + PREFIX + path,
      method,
      data,
      timeout: 60000, // a plan by the AI model can take several seconds
      // X-Mp-Page: the customer opened a page here, so the bank's log says 小程序, not 微信 AI, for the same reads
      header: Object.assign({ 'content-type': 'application/json', 'X-Mp-Page': '1' },
        token ? { Authorization: `Bearer ${token}` } : {}),
      success(res) {
        if (res.statusCode >= 200 && res.statusCode < 300) resolve(res.data)
        else reject(errorOf(res))
      },
      fail(res) {
        // WeChat's own reason, e.g. "url not in domain list" in a preview without 开发调试, helps tell the cases apart
        const why = res && res.errMsg ? ` [${String(res.errMsg).replace(/^request:fail ?/, '') || 'fail'}]` : ''
        const error = new Error(t(`连不上银行服务器（${base}）。请确认银行已启动，或在“设置”里改地址。${why}`,
          `Can't reach the bank at ${base}. Check it's running, or change the address in Settings.${why}`))
        error.code = 'NETWORK'
        reject(error)
      }
    })
  })
}

// wx.login's code, for the bank to check with WeChat whose phone this is (used when the bank has the AppSecret).
function wechatCode() {
  return new Promise((resolve) => {
    wx.login({ success: (res) => resolve(res.code || null), fail: () => resolve(null) })
  })
}

module.exports = {
  t,
  async link(code) {
    const wxCode = await wechatCode()
    return call('POST', '/link', { code, wx_code: wxCode })
  },
  me: () => call('GET', '/me'),
  // continue the bank's conversation for this chat, or start one for a new chat; the reply says which it was
  send: (text, conversation) => call('POST', '/message', Object.assign({ text, lang: app().globalData.lang },
    conversation ? { conversation } : { new: true })),
  unlink: () => call('POST', '/unlink', {}),
  // the same masked reads WeChat's AI gets (agent/foxyBank), for the pages its cards open
  accounts: () => call('GET', '/skill/accounts', { lang: app().globalData.lang }),
  spending: (period, offset) => call('GET', '/skill/spending', { period, offset, lang: app().globalData.lang }),
  payees: () => call('GET', '/skill/payees', { lang: app().globalData.lang }),
  // a plan handed to the confirm page, read again by its id: still waiting, or already confirmed in the bank app
  plan: (id) => call('GET', '/plan/' + encodeURIComponent(id), { lang: app().globalData.lang }),
  // real places for the chat's places card: the location travels in the body, only for this search
  places: (body) => call('POST', '/places/search', Object.assign({ lang: app().globalData.lang }, body))
}

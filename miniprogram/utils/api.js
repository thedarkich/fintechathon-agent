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
  places: (body) => call('POST', '/places/search', Object.assign({ lang: app().globalData.lang }, body)),
  // what the family did for this customer (亲情守护): froze the cards, paused Foxy, stopped a transfer
  notices: (after) => call('GET', '/notices', Object.assign({ lang: app().globalData.lang }, after ? { after } : {})),
  // 拍一下就知道: a photo of a message, judged by the bank's scam rules
  scamCheck: (filePath) => upload('/scam-check', filePath),

  // 亲情守护, the family member's side: its own token per person watched over, never the bank link's
  async guardianLink(code, wardLabel) {
    const wxCode = await wechatCode()
    return guardianCall('', 'POST', '/link', { code, ward_label: wardLabel, wx_code: wxCode })
  },
  guardianAlerts: (token, after) => guardianCall(token, 'GET', '/alerts', Object.assign({ lang: app().globalData.lang }, after ? { after } : {})),
  guardianAct: (token, action, alertId) => guardianCall(token, 'POST', '/act?lang=' + app().globalData.lang,
    Object.assign({ action }, alertId ? { alert_id: alertId } : {})),
  guardianUnlink: (token) => guardianCall(token, 'POST', '/unlink', {})
}

// the same as call(), with a guardian's own token instead of the bank link's
function guardianCall(token, method, path, data) {
  const { base } = app().globalData
  return new Promise((resolve, reject) => {
    wx.request({
      url: base.replace(/\/$/, '') + PREFIX + '/guardian' + path,
      method,
      data,
      timeout: 20000,
      header: Object.assign({ 'content-type': 'application/json' }, token ? { Authorization: `Bearer ${token}` } : {}),
      success(res) {
        if (res.statusCode >= 200 && res.statusCode < 300) resolve(res.data)
        else reject(errorOf(res))
      },
      fail(res) {
        const why = res && res.errMsg ? ` [${String(res.errMsg).replace(/^request:fail ?/, '') || 'fail'}]` : ''
        const error = new Error(t(`连不上银行服务器（${base}）。${why}`, `Can't reach the bank at ${base}.${why}`))
        error.code = 'NETWORK'
        reject(error)
      }
    })
  })
}

// a file (a photo) to the bank, with the link's token
function upload(path, filePath) {
  const { base, token, lang } = app().globalData
  return new Promise((resolve, reject) => {
    wx.uploadFile({
      url: base.replace(/\/$/, '') + PREFIX + path + '?lang=' + lang,
      filePath,
      name: 'file',
      timeout: 60000,
      header: token ? { Authorization: `Bearer ${token}` } : {},
      success(res) {
        let data = {}
        try { data = JSON.parse(res.data || '{}') } catch (e) { data = {} }
        if (res.statusCode >= 200 && res.statusCode < 300) resolve(data)
        else reject(errorOf({ statusCode: res.statusCode, data }))
      },
      fail(res) {
        const why = res && res.errMsg ? ` [${String(res.errMsg).replace(/^uploadFile:fail ?/, '') || 'fail'}]` : ''
        const error = new Error(t(`照片没能发到银行。${why}`, `The photo didn't reach the bank.${why}`))
        error.code = 'NETWORK'
        reject(error)
      }
    })
  })
}

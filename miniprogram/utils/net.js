// When a phone can't reach the bank. WeChat lets a Mini Program call only the domains in its console list
// (request 合法域名), and that list takes ICP-filed domains only. The demo server has none, so on a phone WeChat
// stops every call with "url not in domain list" before it leaves the phone. WeChat skips that check while the
// phone's debug mode (开发调试) is on, so when it happens we open pages/debug (how to turn debug mode on, with a
// button that does it) instead of showing a network error: it was never the network or the server.
const PAGE = 'pages/debug/debug'
let shownAt = 0

function blocked(errMsg) {
  return /domain list|合法域名|not in domain/i.test(String(errMsg || ''))
}

function t(zh, en) {
  const app = getApp()
  return app && app.globalData.lang === 'en' ? en : zh
}

// open the instructions page; not again while it is open, and at most every 15 s (a page with several calls fails
// them all at once)
function fix() {
  const pages = getCurrentPages()
  if (!pages.length) return setTimeout(fix, 500) // still launching: wait for the first page
  if (pages[pages.length - 1].route === PAGE || Date.now() - shownAt < 15000) return
  shownAt = Date.now()
  wx.navigateTo({ url: '/' + PAGE, fail: () => wx.redirectTo({ url: '/' + PAGE }) })
}

// switch debug mode on for the customer (WeChat applies it once the Mini Program is reopened)
function enableDebug() {
  const manual = () => wx.showModal({
    title: t('没能自动打开', "Couldn't turn it on"),
    content: t('请按下面的步骤手动打开：右上角“···”→“开发调试”。', 'Follow the steps below: “···” at the top right → “Debug”.'),
    showCancel: false
  })
  if (!wx.setEnableDebug) return manual()
  wx.setEnableDebug({
    enableDebug: true,
    success() {
      wx.showModal({
        title: t('已打开调试模式', 'Debug mode is on'),
        content: t('请关掉小程序再打开一次，就能连上银行了。', 'Close the Mini Program and open it again to connect.'),
        showCancel: false,
        success() {
          if (wx.restartMiniProgram) wx.restartMiniProgram({ path: '/pages/chat/chat' })
        }
      })
    },
    fail: manual
  })
}

// the error a failed wx.request / wx.uploadFile shows; a blocked domain also opens the instructions
function failure(res, base, prefix) {
  const errMsg = res && res.errMsg ? String(res.errMsg) : ''
  const error = new Error('')
  error.code = 'NETWORK'
  if (blocked(errMsg)) {
    error.code = 'DOMAIN_BLOCKED'
    error.message = t('微信拦住了银行服务器：要先打开调试模式（看刚打开的说明页）。',
      "WeChat is blocking the bank until debug mode is on: see the steps that just opened.")
    fix()
    return error
  }
  const why = errMsg ? ` [${errMsg.replace(new RegExp('^' + prefix + ':fail ?'), '') || 'fail'}]` : ''
  const { LOCK_BASE } = require('../config')
  error.message = LOCK_BASE
    ? t(`连不上银行服务器，请检查网络后再试。${why}`, `Can't reach the bank. Check your connection and try again.${why}`)
    : t(`连不上银行服务器（${base}）。请确认银行已启动，或在“设置”里改地址。${why}`,
      `Can't reach the bank at ${base}. Check it's running, or change the address in Settings.${why}`)
  return error
}

// one light call to the bank: 'ok', 'blocked' (WeChat's domain list) or 'down'
function check(base) {
  return new Promise((resolve) => {
    wx.request({
      url: String(base).replace(/\/+$/, '') + '/api/health',
      timeout: 15000,
      success: (res) => resolve(res.statusCode >= 200 && res.statusCode < 300 ? 'ok' : 'down'),
      fail: (res) => resolve(res && blocked(res.errMsg) ? 'blocked' : 'down')
    })
  })
}

// at launch, before anyone types a code: a blocked domain opens the instructions on the first screen
function probe(base) {
  check(base).then((result) => { if (result === 'blocked') fix() })
}

module.exports = { blocked, check, enableDebug, failure, fix, probe }

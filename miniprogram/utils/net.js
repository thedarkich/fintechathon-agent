// When a phone can't reach the bank. WeChat lets a Mini Program call only the domains in its console list
// (request 合法域名), and that list takes ICP-filed domains only. The demo server has none, so on a phone WeChat
// stops every call with "url not in domain list" before it leaves the phone. WeChat skips that check while the
// phone's debug mode (开发调试) is on, so when it happens we turn debug mode on (asking first) instead of showing a
// network error; it was never the network or the server.
let asked = false

function blocked(errMsg) {
  return /domain list|合法域名|not in domain/i.test(String(errMsg || ''))
}

function t(zh, en) {
  const app = getApp()
  return app && app.globalData.lang === 'en' ? en : zh
}

function manual() {
  wx.showModal({
    title: t('请打开调试模式', 'Turn on debug mode'),
    content: t('点右上角“···”→“开发调试”，然后关掉小程序再打开。', 'Tap “···” at the top right → “Debug”, then close and reopen the Mini Program.'),
    showCancel: false
  })
}

// once per launch: ask, switch debug mode on, and tell the customer to reopen
function fix() {
  if (asked) return
  asked = true
  wx.showModal({
    title: t('需要打开调试模式', 'Debug mode needed'),
    content: t('这是演示版小程序，微信只在调试模式下允许它连接银行服务器。打开后小程序会重新启动一次。',
      'This demo Mini Program can reach the bank only with WeChat debug mode on. It will restart once.'),
    confirmText: t('打开', 'Turn on'),
    cancelText: t('以后再说', 'Not now'),
    success(res) {
      if (!res.confirm) return
      if (!wx.setEnableDebug) return manual()
      wx.setEnableDebug({
        enableDebug: true,
        success() {
          wx.showModal({
            title: t('已打开', 'Done'),
            content: t('请关掉小程序再打开一次，就能连上了。', 'Close the Mini Program and open it again to connect.'),
            showCancel: false,
            success() {
              if (wx.restartMiniProgram) wx.restartMiniProgram({ path: '/pages/chat/chat' })
            }
          })
        },
        fail: manual
      })
    }
  })
}

// the error a failed wx.request / wx.uploadFile shows; a blocked domain also starts fix()
function failure(res, base, prefix) {
  const errMsg = res && res.errMsg ? String(res.errMsg) : ''
  const error = new Error('')
  error.code = 'NETWORK'
  if (blocked(errMsg)) {
    error.code = 'DOMAIN_BLOCKED'
    error.message = t('微信还没允许小程序连接银行：请按提示打开调试模式。', 'WeChat is blocking the bank until debug mode is on: follow the prompt.')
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

// at launch, before anyone types a code: one light call, so a blocked domain is caught on the first screen
function probe(base) {
  wx.request({
    url: String(base).replace(/\/+$/, '') + '/api/health',
    timeout: 15000,
    fail(res) { if (res && blocked(res.errMsg)) fix() }
  })
}

module.exports = { blocked, failure, fix, probe }

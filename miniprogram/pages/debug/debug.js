// 打开调试模式: what to do when WeChat blocks the bank's address on a phone ("url not in domain list"). WeChat lets a
// Mini Program call only the ICP-filed domains in its console list; the demo server has none, and WeChat skips that
// check while the phone's debug mode is on. utils/net.js opens this page the first time a call is blocked.
const net = require('../../utils/net')

Page({
  data: { busy: false, status: '', good: false, t: {} },

  onShow() {
    const en = getApp().globalData.lang === 'en'
    wx.setNavigationBarTitle({ title: en ? 'Turn on debug mode' : '打开调试模式' })
    this.setData({
      t: {
        title: en ? "WeChat is blocking the bank's server" : '微信拦住了银行服务器的地址',
        why: en ? "This is a demo Mini Program. WeChat lets it reach the bank only while the phone's debug mode is on. It's not your network or the bank: turn debug mode on once and it connects."
          : '这是演示版小程序，微信只在手机打开“调试模式”时才允许它连接银行。不是网络或银行的问题，打开一次就能连上。',
        quick: en ? 'The quick way' : '最快的方法',
        auto: en ? 'Turn on debug mode for me' : '帮我打开调试模式',
        autoHint: en ? 'Then close the Mini Program and open it again.' : '打开后，关掉小程序再重新打开。',
        byHand: en ? 'Or by hand' : '或者手动打开',
        s1: en ? 'Tap “···” in the capsule at the top right.' : '点右上角胶囊按钮里的“···”。',
        s2: en ? 'In the menu, tap “Debug” (开发调试 / 打开调试).' : '在弹出的菜单里点“开发调试”（有的版本叫“打开调试”）。',
        s3: en ? 'The Mini Program restarts. A green “vConsole” button on the screen means debug mode is on.'
          : '小程序会重新启动。屏幕上出现绿色的“vConsole”按钮，就说明已经打开了。',
        s4: en ? 'Come back here and tap “Try again”.' : '回到这里，点“重新连接”。',
        retry: en ? 'Try again' : '重新连接',
        member: en ? "Don't see “Debug” in the menu? Only the Mini Program's developers and testers (体验成员) get it: ask the team to add your WeChat as a tester."
          : '菜单里没有“开发调试”？只有小程序的开发者和体验成员才有这个选项：请让团队把你的微信加为体验成员。',
        ok: en ? 'Connected to the bank.' : '已连上银行。',
        still: en ? 'Still blocked: debug mode is not on yet.' : '还是被拦住：调试模式还没有打开。',
        other: en ? "Debug mode is on, but the bank didn't answer. Check your connection and try again."
          : '调试模式已打开，但银行没有回应。请检查网络后再试。'
      }
    })
  },

  onAuto() {
    net.enableDebug()
  },

  onRetry() {
    if (this.data.busy) return
    this.setData({ busy: true, status: '', good: false })
    net.check(getApp().globalData.base).then((result) => {
      const t = this.data.t
      if (result === 'ok') {
        this.setData({ status: t.ok, good: true })
        setTimeout(() => wx.navigateBack({ fail: () => wx.reLaunch({ url: '/pages/chat/chat' }) }), 800)
      } else {
        this.setData({ status: result === 'blocked' ? t.still : t.other })
      }
    }).then(() => this.setData({ busy: false }))
  }
})

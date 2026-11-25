// Linking: the customer gets a 6-digit code in the bank app (after their transaction PIN) and types it here. The code
// works once, for 10 minutes; what comes back is a token that can only send messages.
const api = require('../../utils/api')
const chats = require('../../utils/chats')
const { LOCK_BASE } = require('../../config')

Page({
  data: { code: '', busy: false, error: '', base: '', t: {} },

  fromAi: false,

  onLoad(query) {
    // opened from WeChat's AI (linkBank's card): once linked, the customer goes back to that conversation
    this.fromAi = !!(query && query.from === 'ai')
  },

  onShow() {
    const app = getApp()
    const en = app.globalData.lang === 'en'
    wx.setNavigationBarTitle({ title: en ? 'Link your account' : '绑定银行账户' })
    this.setData({
      base: app.globalData.base,
      locked: !!LOCK_BASE,
      error: '', // back from pages/debug: an old 'blocked' error is stale
      t: {
        lead: en ? 'Link this Mini Program to your Central Union Bank account in three steps:'
          : '三步把小程序和你的中联银行账户绑定：',
        step1: en ? 'Open the Central Union Bank app and go to “WeChat”.' : '打开中联银行 App，进入“微信助手”。',
        step2: en ? 'Under “Mini Program”, enter your transaction PIN to get a 6-digit code.'
          : '在“微信小程序”一栏输入交易密码，获取 6 位绑定码。',
        step3: en ? 'Type the code below within 10 minutes. It works once.' : '10 分钟内在下面输入。绑定码只能用一次。',
        placeholder: en ? '6-digit code' : '6 位绑定码',
        link: en ? 'Link' : '绑定',
        safe: en ? 'This Mini Program can ask and plan, but it can never approve a payment: every yes is given in the bank app, with your PIN or an SMS code.'
          : '小程序可以提问、安排，但不能批准任何付款：每一笔都要回到银行 App，用交易密码或短信验证码确认。',
        server: en ? 'Bank server' : '银行服务器',
        change: en ? 'Change' : '修改'
      }
    })
  },

  onInput(e) {
    this.setData({ code: e.detail.value.replace(/\D/g, '').slice(0, 6), error: '' })
  },

  onLink() {
    if (this.data.code.length !== 6 || this.data.busy) return
    this.setData({ busy: true, error: '' })
    api.link(this.data.code).then((res) => {
      const app = getApp()
      app.globalData.token = res.token
      try {
        wx.setStorageSync('token', res.token)
        wx.setStorageSync('base', app.globalData.base) // the AI skill (agent/foxyBank) reads both from storage
        wx.removeStorageSync('aiConversation')
      } catch (e) { /* storage unavailable: linked for this visit only */ }
      chats.clear() // a new link may be another account: its chats start empty
      if (this.fromAi) {
        wx.showModal({
          title: api.t(`已绑定：${res.name}`, `Linked: ${res.name}`),
          content: api.t('回到微信 AI 的对话里，再说一次刚才要办的事就可以了。', 'Go back to the WeChat AI chat and ask again.'),
          showCancel: false
        })
        return
      }
      wx.showToast({ title: api.t(`已绑定：${res.name}`, `Linked: ${res.name}`), icon: 'success' })
      setTimeout(() => wx.navigateBack({ fail: () => wx.reLaunch({ url: '/pages/chat/chat' }) }), 800)
    }).catch((err) => {
      this.setData({ error: err.message, code: '' })
    }).then(() => this.setData({ busy: false }))
  },

  goSettings() {
    wx.navigateTo({ url: '/pages/settings/settings' })
  }
})

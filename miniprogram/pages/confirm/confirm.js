// Where a yes is given. The Mini Program shows what 小狐 planned, then hands the customer to the bank app: the link
// opens the same confirm card as in the app, where the PIN and the SMS code are asked. Nothing here can approve.
const { WEB_VIEW } = require('../../config')

Page({
  data: { item: null, https: false, t: {} },

  onLoad(query) {
    // opened from WeChat's AI (page handoff: the plan comes with it), or from a card in our own chat (storage)
    let item = null
    const handoffs = getApp().globalData.agentHandoffs || {}
    const pageId = typeof this.getPageId === 'function' ? this.getPageId() : null
    const handed = pageId !== null ? handoffs[pageId] : null
    if (handed && handed.item && (!query || !query.planId || handed.item.plan_id === query.planId)) {
      item = handed.item
      delete handoffs[pageId]
    } else {
      try { item = wx.getStorageSync('confirm') || null } catch (e) { item = null }
    }
    this.setData({ item, https: !!(WEB_VIEW && item && /^https:\/\//.test(item.url)) })
  },

  onShow() {
    const en = getApp().globalData.lang === 'en'
    wx.setNavigationBarTitle({ title: en ? 'Confirm in the app' : '去 App 里确认' })
    this.setData({
      t: {
        red: en ? 'Needs PIN + code' : '需验证',
        yellow: en ? 'Needs your OK' : '需确认',
        how: en ? 'How to confirm' : '怎么确认',
        step1: en ? 'Copy the link below.' : '复制下面的链接。',
        step2: en ? "Open it in the phone's browser, signed in to the Central Union Bank app." : '在手机浏览器里打开（已登录中联银行 App）。',
        step3: en ? 'Check every line, then confirm with what the card asks for.' : '逐条核对，再按卡片要求确认。',
        why: en ? "Why not here? This Mini Program can only ask and plan. Payments are approved only in the bank app, so someone holding your WeChat still can't move your money."
          : '为什么不在这里确认？小程序只能提问和安排，付款只在银行 App 里批准。这样即使微信被别人拿到，也转不走你的钱。',
        copy: en ? 'Copy the link' : '复制链接',
        open: en ? 'Open it here' : '在小程序里打开',
        copied: en ? 'Copied: open it in the browser' : '已复制，请在浏览器打开',
        none: en ? 'Nothing to confirm. Go back to the chat.' : '没有要确认的内容，请返回对话。'
      }
    })
  },

  onCopy() {
    const { item, t } = this.data
    if (!item) return
    wx.setClipboardData({ data: item.url, success: () => wx.showToast({ title: t.copied, icon: 'none' }) })
  },

  onOpen() {
    const { item } = this.data
    if (!item || !this.data.https) return
    wx.navigateTo({ url: '/pages/web/web?url=' + encodeURIComponent(item.url) })
  }
})

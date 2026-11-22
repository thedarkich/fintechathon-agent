// 中联银行小狐 · WeChat Mini Program. "IM 里说，App 里确认": here the customer asks and plans; every yes is given in the
// bank's own app, where the confirm card, the transaction PIN and the SMS code apply. This Mini Program holds only a
// token that can send messages (backend/app/api/miniprogram.py): it can never approve anything.
const { DEFAULT_BASE } = require('./config')

App({
  globalData: { base: DEFAULT_BASE, token: '', lang: 'zh', senior: false },

  onLaunch() {
    try {
      this.globalData.base = wx.getStorageSync('base') || DEFAULT_BASE
      this.globalData.token = wx.getStorageSync('token') || ''
      this.globalData.lang = wx.getStorageSync('lang') || 'zh'
      this.globalData.senior = !!wx.getStorageSync('senior') // 长辈模式: big text, voice, read-aloud
    } catch (e) {
      // storage unavailable: start unlinked, on the default address
    }
    // WeChat's AI (agent/foxyBank) hands a prepared transfer to the confirm page: keep it for that page
    if (wx.onAgentHandoff) {
      wx.onAgentHandoff(({ pageId, payload }) => {
        this.globalData.agentHandoffs = this.globalData.agentHandoffs || {}
        this.globalData.agentHandoffs[pageId] = payload
      })
    }
  }
})

// 中联银行小狐 · WeChat Mini Program. "IM 里说，App 里确认": here the customer asks and plans; every yes is given in the
// bank's own app, where the confirm card, the transaction PIN and the SMS code apply. This Mini Program holds only a
// token that can send messages (backend/app/api/miniprogram.py): it can never approve anything.
const { DEFAULT_BASE } = require('./config')

App({
  globalData: { base: DEFAULT_BASE, token: '', lang: 'zh' },

  onLaunch() {
    try {
      this.globalData.base = wx.getStorageSync('base') || DEFAULT_BASE
      this.globalData.token = wx.getStorageSync('token') || ''
      this.globalData.lang = wx.getStorageSync('lang') || 'zh'
    } catch (e) {
      // storage unavailable: start unlinked, on the default address
    }
  }
})

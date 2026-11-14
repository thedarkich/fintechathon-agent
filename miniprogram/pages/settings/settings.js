// The bank server's address (DevTools reaches http://127.0.0.1:8000; a phone needs the computer's Wi-Fi address,
// which scripts/start.py prints), the language, and unlinking.
const api = require('../../utils/api')
const chats = require('../../utils/chats')

Page({
  data: { base: '', lang: 'zh', linked: false, name: '', error: '', t: {} },

  onShow() {
    const app = getApp()
    this.setData({ base: app.globalData.base, lang: app.globalData.lang, error: '' })
    this.words()
    if (app.globalData.token) {
      api.me().then((me) => this.setData({ linked: true, name: me.name }))
        .catch(() => this.setData({ linked: false, name: '' }))
    } else {
      this.setData({ linked: false, name: '' })
    }
  },

  words() {
    const en = this.data.lang === 'en'
    wx.setNavigationBarTitle({ title: en ? 'Settings' : '设置' })
    this.setData({
      t: {
        server: en ? 'Bank server' : '银行服务器',
        serverHint: en ? "The bank this Mini Program talks to: the demo server, or a computer running the one-click start (http://127.0.0.1:8000 in DevTools; the start script's phone address on the same Wi-Fi)."
          : '小程序连接的银行：演示服务器，或运行一键启动的电脑（开发者工具里用 http://127.0.0.1:8000；手机用启动脚本打印的“手机打开”地址，连同一个 Wi-Fi）。',
        save: en ? 'Save' : '保存',
        saved: en ? 'Saved' : '已保存',
        badAddress: en ? 'Enter an address starting with http:// or https://' : '请输入以 http:// 或 https:// 开头的地址',
        language: en ? 'Language' : '语言',
        account: en ? 'Bank account' : '银行账户',
        linkedAs: en ? 'Linked: ' : '已绑定：',
        notLinked: en ? 'Not linked' : '未绑定',
        link: en ? 'Link' : '去绑定',
        unlink: en ? 'Unlink' : '解除绑定',
        unlinkAsk: en ? 'Unlink this Mini Program? You can link it again with a new code from the bank app.'
          : '解除绑定后，需要在银行 App 里重新获取绑定码。确定解除吗？',
        clear: en ? 'Clear the chat on this phone' : '清空本机聊天记录',
        cleared: en ? 'Cleared' : '已清空'
      }
    })
  },

  onBase(e) {
    this.setData({ base: e.detail.value.trim(), error: '' })
  },

  onSave() {
    const base = this.data.base.replace(/\/+$/, '')
    if (!/^https?:\/\/[^\s/]+/.test(base)) {
      this.setData({ error: this.data.t.badAddress })
      return
    }
    getApp().globalData.base = base
    try { wx.setStorageSync('base', base) } catch (e) { /* storage unavailable: kept for this visit */ }
    this.setData({ base })
    wx.showToast({ title: this.data.t.saved, icon: 'success' })
  },

  onLang(e) {
    const lang = e.currentTarget.dataset.lang
    getApp().globalData.lang = lang
    try { wx.setStorageSync('lang', lang) } catch (err) { /* storage unavailable */ }
    this.setData({ lang })
    this.words()
  },

  goLink() {
    wx.navigateTo({ url: '/pages/link/link' })
  },

  onUnlink() {
    wx.showModal({
      content: this.data.t.unlinkAsk,
      confirmColor: '#b3261e',
      success: (res) => {
        if (!res.confirm) return
        // forget the token here even if the bank can't be reached; the bank app can unlink too
        api.unlink().catch(() => null).then(() => {
          getApp().globalData.token = ''
          try { wx.removeStorageSync('token') } catch (e) { /* storage unavailable */ }
          chats.clear()
          this.setData({ linked: false, name: '' })
          this.words()
        })
      }
    })
  },

  onClear() {
    chats.clear()
    wx.showToast({ title: this.data.t.cleared, icon: 'none' })
  }
})

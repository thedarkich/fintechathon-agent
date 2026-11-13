// The chat with 小狐. Questions are answered here; anything that moves money comes back as a card that sends the
// customer to the bank app to say yes (the replies are built by backend/app/channels/wechat.py, numbers masked).
const api = require('../../utils/api')

const KEEP = 60 // messages kept on the phone between visits
const CHIPS = {
  zh: ['我还有多少钱', '给妈妈转200', '这个月钱主要花在哪了', '有没有可疑的扣款', '最近有什么需要我安排的吗', '跨行转账多久到账'],
  en: ['What is my balance', 'Send 200 to mom', 'Where did my money go this month', 'Any unusual charges',
    'Anything coming up?', 'How long does an interbank transfer take']
}

let seq = 0
const nextId = () => `m${Date.now()}${seq++}`

Page({
  data: { items: [], text: '', busy: false, linked: false, name: '', chips: CHIPS.zh, bottom: '', t: {} },

  onShow() {
    // read back each time: linking or unlinking in another page clears the history
    let items = []
    try { items = wx.getStorageSync('history') || [] } catch (e) { items = [] }
    this.setData({ items })
    const app = getApp()
    const lang = app.globalData.lang
    this.setData({ chips: CHIPS[lang] || CHIPS.zh, t: this.words(lang) })
    wx.setNavigationBarTitle({ title: lang === 'en' ? 'Central Union Bank · Foxy' : '中联银行 · 小狐' })
    if (!app.globalData.token) {
      this.setData({ linked: false })
      return
    }
    api.me().then((me) => {
      this.setData({ linked: true, name: me.name })
      if (!this.data.items.length) {
        // no name here: the bank masks it for WeChat, and "L******，你好" reads badly
        this.add({ from: 'bot', kind: 'text', text: api.t('你好，我是小狐。查余额、看账单、安排转账都可以直接说。需要你确认的事，我会给你一个链接回到中联银行 App。',
          "Hi, I'm Foxy. Ask about your balance or spending, or tell me what to pay. Anything that needs your OK comes with a link back to the Central Union Bank app.") })
      }
      this.scroll()
    }).catch((err) => {
      if (err.code === 'NOT_LINKED') {
        app.globalData.token = ''
        try { wx.removeStorageSync('token') } catch (e) { /* storage unavailable */ }
        this.setData({ linked: false })
      } else {
        this.setData({ linked: true })
        this.note(err.message)
      }
    })
  },

  words(lang) {
    const en = lang === 'en'
    return {
      unlinked: en ? 'This Mini Program isn’t linked to a bank account yet.' : '这个小程序还没有绑定银行账户。',
      link: en ? 'Link it' : '去绑定',
      placeholder: en ? 'Tell Foxy what you need' : '跟小狐说说要办什么',
      send: en ? 'Send' : '发送',
      thinking: en ? 'Foxy is thinking…' : '小狐正在想…',
      settings: en ? 'Settings' : '设置',
      confirmIn: en ? 'Confirm in the bank app' : '去 App 里确认',
      red: en ? 'Needs PIN + code' : '需验证',
      yellow: en ? 'Needs your OK' : '需确认'
    }
  },

  add(item) {
    const items = this.data.items.concat([Object.assign({ id: nextId() }, item)]).slice(-KEEP)
    this.setData({ items })
    try { wx.setStorageSync('history', items) } catch (e) { /* storage unavailable */ }
    this.scroll()
  },

  note(text) {
    this.add({ from: 'note', text })
  },

  scroll() {
    // scroll-into-view only moves when the id changes
    this.setData({ bottom: '' })
    wx.nextTick(() => this.setData({ bottom: 'end' }))
  },

  onInput(e) {
    this.setData({ text: e.detail.value })
  },

  onChip(e) {
    this.ask(e.currentTarget.dataset.text)
  },

  onSend() {
    this.ask(this.data.text)
  },

  ask(words) {
    const text = (words || '').trim()
    if (!text || this.data.busy) return
    if (!this.data.linked) {
      wx.navigateTo({ url: '/pages/link/link' })
      return
    }
    this.add({ from: 'me', text })
    this.setData({ text: '', busy: true })
    api.send(text).then((res) => {
      for (const reply of res.replies || []) this.add(Object.assign({ from: 'bot' }, reply))
      if (!(res.replies || []).length) this.add({ from: 'bot', kind: 'text', text: api.t('好的。', 'OK.') })
    }).catch((err) => {
      if (err.code === 'NOT_LINKED') {
        getApp().globalData.token = ''
        this.setData({ linked: false })
      }
      this.note(err.message)
    }).then(() => { // not .finally(): older phones' JS engines lack it
      this.setData({ busy: false })
      this.scroll()
    })
  },

  // a reply that needs a yes: the confirm page explains where and how, and opens or copies the bank-app link
  onConfirm(e) {
    const item = this.data.items.find((x) => x.id === e.currentTarget.dataset.id)
    if (!item) return
    try { wx.setStorageSync('confirm', item) } catch (e) { return }
    wx.navigateTo({ url: '/pages/confirm/confirm' })
  },

  onLink(e) {
    const url = e.currentTarget.dataset.url
    if (/^https:\/\//.test(url)) {
      wx.navigateTo({ url: '/pages/web/web?url=' + encodeURIComponent(url) })
      return
    }
    wx.setClipboardData({
      data: url,
      success: () => wx.showToast({ title: api.t('链接已复制，在手机浏览器打开', 'Link copied: open it in the browser'), icon: 'none' })
    })
  },

  goLink() {
    wx.navigateTo({ url: '/pages/link/link' })
  },

  goSettings() {
    wx.navigateTo({ url: '/pages/settings/settings' })
  }
})

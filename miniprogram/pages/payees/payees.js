// Saved payees: where WeChat's AI card for listPayees opens. Tapping one starts a transfer in 小狐's chat with the
// name filled in; the amount is the customer's to type, and the yes is still given in the bank app.
const api = require('../../utils/api')
const handoff = require('../../utils/handoff')

function view(list) {
  return (list || []).map((p) => ({
    key: p.payeeId || p.payee_id, name: p.name, note: p.note || '', bank: p.bank, tail: p.accountTail || p.account_tail
  }))
}

Page({
  data: { state: 'loading', payees: null, error: '', t: {} },

  onLoad() {
    const handed = handoff.take(this)
    if (handed && handed.payees) this.setData({ state: 'ready', payees: view(handed.payees) })
  },

  onShow() {
    const en = getApp().globalData.lang === 'en'
    wx.setNavigationBarTitle({ title: en ? 'Payees' : '收款人' })
    this.setData({
      t: {
        lead: en ? 'Tap a payee to send money in the chat. You confirm it in the bank app.'
          : '点一位收款人，在对话里安排转账；钱要回到银行 App 确认后才转出。',
        send: en ? 'Send' : '转账',
        none: en ? 'No saved payees yet. Add one in the Central Union Bank app.' : '还没有保存的收款人，请在中联银行 App 里添加。',
        unlinked: en ? "This Mini Program isn't linked to a bank account yet." : '小程序还没有绑定银行账户。',
        link: en ? 'Link' : '去绑定',
        retry: en ? 'Try again' : '重试',
        loading: en ? 'Reading your payees…' : '正在读取收款人…'
      }
    })
    this.refresh()
  },

  onPullDownRefresh() {
    this.refresh().then(() => wx.stopPullDownRefresh())
  },

  refresh() {
    if (!getApp().globalData.token) {
      if (!this.data.payees) this.setData({ state: 'unlinked' })
      return Promise.resolve()
    }
    return api.payees().then((d) => this.setData({ state: 'ready', payees: view(d.payees), error: '' })).catch((err) => {
      if (err.code === 'NOT_LINKED') this.setData({ state: this.data.payees ? 'ready' : 'unlinked' })
      else this.setData({ state: this.data.payees ? 'ready' : 'error', error: err.message })
    })
  },

  onPick(e) {
    const p = (this.data.payees || []).find((x) => x.key === e.currentTarget.dataset.key)
    if (!p) return
    const en = getApp().globalData.lang === 'en'
    const draft = en ? `Send ${p.name} ` : `给${p.name}转`
    wx.reLaunch({ url: '/pages/chat/chat?draft=' + encodeURIComponent(draft) })
  },

  goLink() {
    wx.navigateTo({ url: '/pages/link/link' })
  }
})

// Balances: where WeChat's AI card for getAccountSummary opens (page handoff), and reachable from anywhere else too.
// What the AI passed shows at once; the bank is then read again, so the page is current even when opened much later.
const api = require('../../utils/api')
const handoff = require('../../utils/handoff')
const { money } = require('../../utils/format')

function view(d) {
  return {
    asOf: d.asOf || d.as_of || '',
    cash: money(d.cashYuan !== undefined ? d.cashYuan : d.cash_yuan),
    spend: money(d.monthSpendYuan !== undefined ? d.monthSpendYuan : d.month_spend_yuan),
    income: money(d.monthIncomeYuan !== undefined ? d.monthIncomeYuan : d.month_income_yuan),
    accounts: (d.accounts || []).map((a) => ({
      key: `${a.name}-${a.tail}`, name: a.name, tail: a.tail,
      balance: money(a.balanceYuan !== undefined ? a.balanceYuan : a.balance_yuan)
    }))
  }
}

Page({
  data: { state: 'loading', data: null, error: '', t: {} },

  onLoad() {
    const handed = handoff.take(this)
    if (handed && handed.summary) this.setData({ state: 'ready', data: view(handed.summary) })
  },

  onShow() {
    const en = getApp().globalData.lang === 'en'
    wx.setNavigationBarTitle({ title: en ? 'Balances' : '账户余额' })
    this.setData({
      t: {
        total: en ? 'Total in your accounts' : '存款合计',
        asOf: en ? 'As of ' : '截至 ',
        accounts: en ? 'Accounts' : '各账户',
        month: en ? 'This month' : '本月',
        spend: en ? 'Spent' : '支出',
        income: en ? 'Came in' : '收入',
        spending: en ? 'Where the money went' : '看看钱花在哪',
        ask: en ? 'Ask Foxy' : '问小狐',
        unlinked: en ? "This Mini Program isn't linked to a bank account yet. Link it to see your balances."
          : '小程序还没有绑定银行账户，绑定后就能看到余额。',
        link: en ? 'Link' : '去绑定',
        retry: en ? 'Try again' : '重试',
        loading: en ? 'Reading your balances…' : '正在读取余额…',
        tails: en ? 'Account numbers show their last four digits only.' : '账号只显示后四位。'
      }
    })
    this.refresh()
  },

  onPullDownRefresh() {
    this.refresh().then(() => wx.stopPullDownRefresh())
  },

  refresh() {
    if (!getApp().globalData.token) {
      if (!this.data.data) this.setData({ state: 'unlinked' })
      return Promise.resolve()
    }
    return api.accounts().then((d) => this.setData({ state: 'ready', data: view(d), error: '' })).catch((err) => {
      if (err.code === 'NOT_LINKED') this.setData({ state: this.data.data ? 'ready' : 'unlinked' })
      else this.setData({ state: this.data.data ? 'ready' : 'error', error: err.message })
    })
  },

  goSpending() {
    wx.navigateTo({ url: '/pages/spending/spending?period=month&offset=0' })
  },

  goChat() {
    wx.reLaunch({ url: '/pages/chat/chat' })
  },

  goLink() {
    wx.navigateTo({ url: '/pages/link/link' })
  }
})

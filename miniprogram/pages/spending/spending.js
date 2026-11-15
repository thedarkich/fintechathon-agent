// Spending by category for a month or a year: where WeChat's AI card for getSpendingReport opens. The period travels
// in the page's query (period, offset), so the page can always be opened again on the same report.
const api = require('../../utils/api')
const handoff = require('../../utils/handoff')
const { money, periodName } = require('../../utils/format')

function pick(d, camel, snake) {
  return d[camel] !== undefined ? d[camel] : d[snake]
}

function view(d, en) {
  const spend = Number(pick(d, 'spendYuan', 'spend_yuan')) || 0
  const before = Number(pick(d, 'previousSpendYuan', 'previous_spend_yuan')) || 0
  const rows = (d.categories || []).map((c) => ({
    category: c.category,
    spend: Number(pick(c, 'spendYuan', 'spend_yuan')) || 0,
    previous: Number(pick(c, 'previousYuan', 'previous_yuan')) || 0
  }))
  const top = Math.max(1, ...rows.map((r) => r.spend))
  let change = ''
  if (before > 0) {
    const pct = Math.round(((spend - before) / before) * 100)
    if (pct > 0) change = en ? `${pct}% more than the period before` : `比上一期多 ${pct}%`
    else if (pct < 0) change = en ? `${-pct}% less than the period before` : `比上一期少 ${-pct}%`
    else change = en ? 'About the same as the period before' : '和上一期差不多'
  }
  return {
    title: periodName(d.period, d.start, en),
    complete: d.complete !== false,
    spend: money(spend),
    income: money(pick(d, 'incomeYuan', 'income_yuan')),
    previous: money(before),
    change,
    rows: rows.map((r) => ({
      key: r.category, category: r.category, spend: money(r.spend), previous: money(r.previous),
      width: Math.max(4, Math.round((r.spend / top) * 100))
    }))
  }
}

Page({
  data: { state: 'loading', period: 'month', offset: 0, data: null, error: '', t: {} },

  onLoad(query) {
    const period = query && query.period === 'year' ? 'year' : 'month'
    const offset = Math.min(0, Math.max(-24, parseInt((query && query.offset) || '0', 10) || 0))
    this.setData({ period, offset })
    const handed = handoff.take(this)
    if (handed && handed.report) this.setData({ state: 'ready', data: view(handed.report, getApp().globalData.lang === 'en') })
  },

  onShow() {
    const en = getApp().globalData.lang === 'en'
    wx.setNavigationBarTitle({ title: en ? 'Spending' : '支出分析' })
    this.setData({
      t: {
        month: en ? 'Month' : '按月',
        year: en ? 'Year' : '按年',
        before: en ? '‹ Earlier' : '‹ 上一期',
        after: en ? 'Later ›' : '下一期 ›',
        spent: en ? 'Spent' : '支出',
        notOver: en ? 'This period is not over yet.' : '本期还没结束。',
        came: en ? 'Came in' : '收入',
        prev: en ? 'Period before' : '上一期',
        byCategory: en ? 'By category, largest first' : '按类别，从高到低',
        was: en ? 'before: ' : '上一期 ',
        none: en ? 'No spending in this period.' : '这一期没有支出。',
        ask: en ? 'Ask Foxy about it' : '问问小狐',
        unlinked: en ? "This Mini Program isn't linked to a bank account yet." : '小程序还没有绑定银行账户。',
        link: en ? 'Link' : '去绑定',
        retry: en ? 'Try again' : '重试',
        loading: en ? 'Adding it up…' : '正在统计…'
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
    const en = getApp().globalData.lang === 'en'
    return api.spending(this.data.period, this.data.offset)
      .then((d) => this.setData({ state: 'ready', data: view(d, en), error: '' }))
      .catch((err) => {
        if (err.code === 'NOT_LINKED') this.setData({ state: this.data.data ? 'ready' : 'unlinked' })
        else this.setData({ state: this.data.data ? 'ready' : 'error', error: err.message })
      })
  },

  onPeriod(e) {
    const period = e.currentTarget.dataset.period
    if (period === this.data.period) return
    this.setData({ period, offset: 0, data: null, state: 'loading' })
    this.refresh()
  },

  onEarlier() {
    if (this.data.offset <= -24) return
    this.setData({ offset: this.data.offset - 1 })
    this.refresh()
  },

  onLater() {
    if (this.data.offset >= 0) return
    this.setData({ offset: this.data.offset + 1 })
    this.refresh()
  },

  goChat() {
    const d = this.data.data
    const en = getApp().globalData.lang === 'en'
    const draft = d ? (en ? `About my spending in ${d.title}: ` : `关于${d.title}的支出，`) : ''
    wx.reLaunch({ url: '/pages/chat/chat?draft=' + encodeURIComponent(draft) })
  },

  goLink() {
    wx.navigateTo({ url: '/pages/link/link' })
  }
})

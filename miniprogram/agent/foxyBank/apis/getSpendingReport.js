// getSpendingReport: what a month or a year cost, by category, against the period before. Its card opens the Mini
// Program's spending page on the same period (period and offset travel in the page's query, so it can be reopened).
const { call, text, failure } = require('./bank')

module.exports = async function getSpendingReport({ period = 'month', offset = 0 } = {}) {
  // the middleware has checked the arguments against mcp.json; the bank checks them again
  const p = period === 'year' ? 'year' : 'month'
  const o = Number.isInteger(offset) && offset <= 0 && offset >= -24 ? offset : 0
  const res = await call('GET', '/skill/spending', { period: p, offset: o })
  if (res.status !== 200) return failure(res)
  const d = res.data
  const top = d.categories[0]
  const query = `period=${p}&offset=${o}`
  const report = {
    title: p === 'year' ? `${d.start.slice(0, 4)}年支出` : `${d.start.slice(0, 4)}年${Number(d.start.slice(5, 7))}月支出`,
    period: d.period,
    start: d.start,
    end: d.end,
    complete: d.complete,
    spendYuan: d.spend_yuan,
    incomeYuan: d.income_yuan,
    previousSpendYuan: d.previous_spend_yuan,
    categories: d.categories.map((c) => ({ category: c.category, spendYuan: c.spend_yuan, previousYuan: c.previous_yuan })),
    detailPath: `pages/spending/spending?${query}`
  }
  return {
    isError: false,
    content: text(`已查到 ${d.start} 至 ${d.end} 的支出：共 ¥${d.spend_yuan}，上一期 ¥${d.previous_spend_yuan}${d.complete ? '' : '（本期还没结束）'}。` +
      (top ? `最多的是${top.category} ¥${top.spend_yuan}。` : '') +
      '请按金额从高到低说出前几类，并点出比上一期变化最大的一类；分类明细在下方的支出卡片里。'),
    structuredContent: report,
    handoff: (data) => ({ query, payload: { report: (data && data.result && data.result.structuredContent) || report } })
  }
}

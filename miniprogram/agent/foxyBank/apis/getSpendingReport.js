// getSpendingReport: what a month or a year cost, by category, against the period before.
const { call, text, failure } = require('./bank')

module.exports = async function getSpendingReport({ period = 'month', offset = 0 } = {}) {
  // the model's arguments are not guaranteed: check them here, the bank checks them again
  const p = period === 'year' ? 'year' : 'month'
  const o = Number.isInteger(offset) && offset <= 0 && offset >= -24 ? offset : 0
  const res = await call('GET', '/skill/spending', { period: p, offset: o })
  if (res.status !== 200) return failure(res)
  const d = res.data
  const top = d.categories[0]
  return {
    isError: false,
    content: text(`已查到 ${d.start} 至 ${d.end} 的支出：共 ¥${d.spend_yuan}，上一期 ¥${d.previous_spend_yuan}${d.complete ? '' : '（本期还没结束）'}。` +
      (top ? `最多的是${top.category} ¥${top.spend_yuan}。` : '') + '请按金额从高到低说出前几类，并点出比上一期变化最大的一类。'),
    structuredContent: {
      period: d.period,
      start: d.start,
      end: d.end,
      complete: d.complete,
      spendYuan: d.spend_yuan,
      incomeYuan: d.income_yuan,
      previousSpendYuan: d.previous_spend_yuan,
      categories: d.categories.map((c) => ({ category: c.category, spendYuan: c.spend_yuan, previousYuan: c.previous_yuan }))
    }
  }
}

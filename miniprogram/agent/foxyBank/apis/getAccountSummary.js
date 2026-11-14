// getAccountSummary: balances by account (last four digits only) and this month's spending and income.
const { call, text, failure } = require('./bank')

module.exports = async function getAccountSummary() {
  const res = await call('GET', '/skill/accounts')
  if (res.status !== 200) return failure(res)
  const d = res.data
  return {
    isError: false,
    content: text(`已查到 ${d.accounts.length} 个账户的余额（截至 ${d.as_of}），存款合计 ¥${d.cash_yuan}。请用一两句话告诉用户合计和各账户余额，账号只说后四位。`),
    structuredContent: {
      asOf: d.as_of,
      cashYuan: d.cash_yuan,
      accounts: d.accounts.map((a) => ({ name: a.name, tail: a.tail, balanceYuan: a.balance_yuan })),
      monthSpendYuan: d.month_spend_yuan,
      monthIncomeYuan: d.month_income_yuan
    }
  }
}

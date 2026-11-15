// listPayees: the customer's saved payees, with the payeeId that prepareTransfer takes. Its card opens the Mini
// Program's payee list, where tapping one starts the transfer in 小狐's chat.
const { call, text, failure } = require('./bank')

module.exports = async function listPayees() {
  const res = await call('GET', '/skill/payees')
  if (res.status !== 200) return failure(res)
  const list = res.data.payees || []
  const payees = list.map((p) => ({ payeeId: p.payee_id, name: p.name, note: p.note, bank: p.bank, accountTail: p.account_tail }))
  return {
    isError: false,
    content: text(list.length
      ? `已列出 ${list.length} 位已保存的收款人。要转账时，用这里的 payeeId 调用 prepareTransfer；用户说的称呼对得上多位时，先请用户选一位，不要猜。`
      : '用户还没有保存任何收款人。请告诉用户先在中联银行 App 里添加收款人，不要编造收款人。'),
    structuredContent: { payees },
    handoff: () => ({ query: '', payload: { payees } })
  }
}

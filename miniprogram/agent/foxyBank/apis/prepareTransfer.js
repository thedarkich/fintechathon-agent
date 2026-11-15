// prepareTransfer: a transfer to a saved payee, planned and checked by the bank, waiting for the customer's yes in the
// bank app. It never pays: the bank's rules set the tier, and the yes (a tap, or PIN + SMS code) happens in the app.
// Its card opens the confirm page with the plan (page handoff); confirmPath links the same page by the plan's id, so
// it still opens after WeChat has ended the AI's session.
const { call, text, failure } = require('./bank')

module.exports = async function prepareTransfer({ payeeId, amountYuan, memo } = {}) {
  // the middleware has checked these against mcp.json already; kept here too, as the last word before the bank
  if (typeof payeeId !== 'string' || !payeeId) {
    return { isError: true, content: text('缺少 payeeId。请先调用 listPayees，用返回的 payeeId 再调用本接口，不要编造 id。') }
  }
  const amount = Number(amountYuan)
  if (!(amount > 0) || amount > 1000000) {
    return { isError: true, content: text('金额不对：需要用户明确说出的大于 0 的金额（元）。请先问用户要转多少，再调用本接口。') }
  }
  const res = await call('POST', '/skill/transfer', Object.assign({ payee_id: payeeId, amount_yuan: amount },
    typeof memo === 'string' && memo.trim() ? { memo: memo.trim().slice(0, 40) } : {}))
  if (res.status !== 200) return failure(res)
  const d = res.data
  if (!d.waiting_for_confirmation) {
    return {
      isError: true,
      content: text(`银行没有生成这笔转账：${String(d.error || '规则不允许').replace(/[。.]+$/, '')}。钱没有转出。请把原因告诉用户，不要换个金额自动重试。`)
    }
  }
  const tierWord = d.tier === 'red' ? '交易密码和短信验证码' : '在 App 里点确认'
  const item = { kind: 'confirm', plan_id: d.plan_id, tier: d.tier, lines: [d.summary], text: '需要你在中联银行 App 里确认：', needs: d.needs, url: d.confirm_url, waiting: true }
  return {
    isError: false,
    content: text(`已生成一笔待确认的转账：${d.summary}。这笔钱还没有转出。请告诉用户核对金额和收款人，然后需要回到中联银行 App 用${tierWord}确认；` +
      '引导用户点开下方的小程序卡片查看确认方式。不要说已经转账成功。'),
    structuredContent: {
      planId: d.plan_id,
      tier: d.tier,
      summary: d.summary,
      payee: d.payee,
      accountTail: d.account_tail,
      amountYuan: d.amount_yuan,
      needs: d.needs,
      confirmed: false,
      confirmPath: `pages/confirm/confirm?planId=${encodeURIComponent(d.plan_id)}`
    },
    handoff: () => ({ query: `planId=${encodeURIComponent(d.plan_id)}`, payload: { item } })
  }
}

// Page handoff (页面接力) from WeChat's own AI: when the customer taps the card under an answer, WeChat opens the page
// the interface declared (agent/foxyBank/mcp.json, _meta.ui.pagePath) and passes the interface's data. app.js keeps it
// per page instance; a page takes its own once, so a later visit to the same page reads the bank afresh instead.
function take(page) {
  const handoffs = getApp().globalData.agentHandoffs || {}
  const pageId = typeof page.getPageId === 'function' ? page.getPageId() : null
  if (pageId === null || !handoffs[pageId]) return null
  const payload = handoffs[pageId]
  delete handoffs[pageId]
  return payload
}

module.exports = { take }

// Money as the bank app writes it: ¥1,234.50.
function money(yuan) {
  const n = Number(yuan) || 0
  const sign = n < 0 ? '-' : ''
  const [whole, cents] = Math.abs(n).toFixed(2).split('.')
  return `${sign}¥${whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}.${cents}`
}

// "2026-11" or "2026" from a report's first day, in the customer's language
function periodName(period, start, en) {
  const [y, m] = String(start || '').split('-')
  if (!y) return ''
  if (period === 'year') return en ? y : `${y}年`
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
  return en ? `${months[Number(m) - 1] || m} ${y}` : `${y}年${Number(m)}月`
}

module.exports = { money, periodName }

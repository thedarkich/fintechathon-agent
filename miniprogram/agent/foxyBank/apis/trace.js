// Observability for one skill call: an id the bank's audit log also records (sent as X-Skill-Trace), and a short local
// log of recent calls (interface, result, time taken) that the Mini Program's settings page shows. No arguments, amounts
// or names are kept in the log: only what was called, when, and whether it worked.
const KEY = 'skillLog'
const MAX = 30

let current = ''

function start(name) {
  current = `wxai-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`
  return { id: current, name, at: Date.now() }
}

function id() {
  return current
}

function finish(call, outcome) {
  current = ''
  const row = { at: call.at, name: call.name, trace: call.id, ms: Date.now() - call.at, outcome }
  try {
    const log = wx.getStorageSync(KEY) || []
    wx.setStorageSync(KEY, [row].concat(Array.isArray(log) ? log : []).slice(0, MAX))
  } catch (e) { /* storage unavailable: the call still counts, only the local log misses it */ }
  console.info('[foxyBank]', row.name, row.outcome, `${row.ms}ms`, row.trace)
  return row
}

module.exports = { start, id, finish, KEY }

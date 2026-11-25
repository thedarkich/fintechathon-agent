// The chats kept on this phone (历史), newest first. Each remembers the bank's conversation id, so reopening a chat
// continues it with its context ("2" still picks from the list above). Deleting a chat removes it from this phone
// only: the bank's own records of what was asked and done are kept.
const KEY = 'chats'
const CURRENT = 'current'
const MAX_CHATS = 20 // WeChat storage allows 1 MB a key; 20 chats of 60 messages stay well under it
const MAX_ITEMS = 60

let seq = 0

function read(key, fallback) {
  try {
    const value = wx.getStorageSync(key)
    return value === '' || value === undefined || value === null ? fallback : value
  } catch (e) {
    return fallback
  }
}

function write(key, value) {
  try { wx.setStorageSync(key, value) } catch (e) { /* storage full or unavailable: kept for this visit only */ }
}

function clip(text, n) {
  const s = String(text || '').replace(/\s+/g, ' ').trim()
  return s.length > n ? s.slice(0, n - 1) + '…' : s
}

function titleOf(items) {
  const first = items.find((i) => i.from === 'me')
  return clip(first ? first.text : '', 24)
}

// the last answer, as 历史 shows it under the title (not the "see it all in the app" link that often follows it)
function previewOf(items) {
  const item = items.slice().reverse().find((i) => i.from === 'bot' && i.kind !== 'link') || items[items.length - 1]
  if (!item) return ''
  if (item.kind === 'confirm') return clip((item.lines && item.lines[0]) || item.text, 34)
  if (item.kind === 'chart') return clip(item.aria || item.title, 34)
  return clip(item.text, 34)
}

module.exports = {
  previewOf,
  newId: () => `c${Date.now()}${seq++}`,
  list: () => read(KEY, []),
  get: (id) => read(KEY, []).find((c) => c.id === id) || null,
  currentId: () => read(CURRENT, ''),
  open: (id) => write(CURRENT, id),
  startNew: () => write(CURRENT, ''),

  // a chat is kept once the customer has said something in it; saving moves it to the top
  save(id, items, server) {
    if (!items.some((i) => i.from === 'me')) return
    const kept = items.slice(-MAX_ITEMS)
    const row = { id, server: server || '', title: titleOf(kept), updated: Date.now(), items: kept }
    write(KEY, [row].concat(read(KEY, []).filter((c) => c.id !== id)).slice(0, MAX_CHATS))
    write(CURRENT, id)
  },

  // a chat the bank lists (typed here or in the bank app) that this phone hasn't kept yet: opened under the bank's id,
  // its messages come from the bank when the chat page shows it
  ensure(id, title) {
    const all = read(KEY, [])
    if (!all.some((c) => c.id === id)) {
      write(KEY, [{ id, server: id, title: clip(title, 24), updated: Date.now(), items: [] }].concat(all).slice(0, MAX_CHATS))
    }
    write(CURRENT, id)
  },

  remove(id) {
    write(KEY, read(KEY, []).filter((c) => c.id !== id))
    if (read(CURRENT, '') === id) write(CURRENT, '')
  },

  clear() {
    try {
      wx.removeStorageSync(KEY)
      wx.removeStorageSync(CURRENT)
      wx.removeStorageSync('history') // the single chat kept before 历史
      wx.removeStorageSync('aiConversation') // WeChat AI's conversation with 小狐 (agent/foxyBank)
    } catch (e) { /* storage unavailable */ }
  }
}

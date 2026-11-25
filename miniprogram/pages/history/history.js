// 历史: the customer's chats, kept by the bank and shared with the bank app, grouped 今天 / 昨天 / 更早. A chat typed in
// the bank app shows here too (网页), and either side can carry it on. Tapping one opens it (its messages come from the
// bank); deleting takes it off the list on both sides, while the bank's records of what was asked and done are kept.
// Not linked yet, the list is what this phone kept.
const api = require('../../utils/api')
const chats = require('../../utils/chats')

function pad(n) {
  return n < 10 ? '0' + n : String(n)
}

function startOfDay(ms) {
  const d = new Date(ms)
  d.setHours(0, 0, 0, 0)
  return d.getTime()
}

function localRow(c) {
  return { id: c.id, server: c.server || '', title: c.title || '…', preview: chats.previewOf(c.items), updated: c.updated,
    via: '' }
}

Page({
  data: { groups: [], count: 0, current: '', shared: false, t: {} },

  onShow() {
    const en = getApp().globalData.lang === 'en'
    wx.setNavigationBarTitle({ title: en ? 'Chat history' : '历史对话' })
    this.en = en
    this.setData({
      t: {
        newChat: en ? 'New chat' : '新对话',
        empty: en ? 'No chats yet. What you ask Foxy will be kept here.' : '还没有历史对话。和小狐聊过的内容会保存在这里。',
        delete: en ? 'Delete' : '删除',
        open: en ? 'Open now' : '当前',
        web: en ? 'Web' : '网页',
        deleteAsk: en ? 'Take this chat off the list, here and in the bank app?' : '从列表中移除这段对话？网页上也会一起移除。',
        clearAll: en ? 'Delete all chats on this phone' : '清空全部历史对话',
        clearAsk: en ? 'Delete every chat on this phone?' : '删除这部手机上的全部对话？',
        note: en ? "Your chats are kept by the bank: the bank app and this Mini Program show the same ones, and either can carry a chat on. Deleting one takes it off both lists; the bank's records of what you asked and did are kept."
          : '对话由银行保存：网页和小程序看到的是同一份，在哪边接着聊都可以。删除会从两边的列表中移除，银行对你的请求和操作的记录仍会保留。',
        noteLocal: en ? "Chats are kept only on this phone until it's linked. Deleting one doesn't change the bank's records of what you asked and did."
          : '绑定之前，对话只保存在这部手机上。删除不会改变银行对你的请求和操作的记录。'
      }
    })
    this.refresh()
  },

  refresh() {
    this.render(chats.list().map(localRow), false)
    if (!getApp().globalData.token) return
    api.conversations().then((res) => {
      const local = chats.list()
      const kept = {}
      for (const c of local) if (c.server) kept[c.server] = c
      const rows = (res.items || []).map((s) => {
        const c = kept[s.id]
        return { id: c ? c.id : s.id, server: s.id, title: s.title || (c && c.title) || '…',
          preview: c ? chats.previewOf(c.items) : '', updated: Date.parse(String(s.updated_at).slice(0, 19) + 'Z') || Date.now(),
          via: s.via === 'app' ? this.data.t.web : '' }
      })
      // a chat that never reached the bank (sent while offline) is still on this phone: listed too
      for (const c of local) if (!c.server) rows.push(localRow(c))
      rows.sort((a, b) => b.updated - a.updated)
      this.render(rows, true)
    }).catch(() => null) // offline: this phone's own list stays
  },

  render(rows, shared) {
    const today = startOfDay(Date.now())
    const yesterday = today - 86400000
    const labels = this.en ? ['Today', 'Yesterday', 'Earlier'] : ['今天', '昨天', '更早']
    const groups = [[], [], []]
    for (const row of rows) {
      const d = new Date(row.updated)
      const hm = `${pad(d.getHours())}:${pad(d.getMinutes())}`
      if (row.updated >= today) groups[0].push(Object.assign(row, { time: hm }))
      else if (row.updated >= yesterday) groups[1].push(Object.assign(row, { time: hm }))
      else groups[2].push(Object.assign(row, { time: this.en ? `${d.getMonth() + 1}/${d.getDate()}` : `${d.getMonth() + 1}月${d.getDate()}日` }))
    }
    this.setData({
      groups: groups.map((items, i) => ({ label: labels[i], rows: items })).filter((g) => g.rows.length),
      count: rows.length,
      current: chats.currentId(),
      shared
    })
  },

  onOpen(e) {
    const { id, server, title } = e.currentTarget.dataset
    if (server && !chats.get(id)) chats.ensure(server, title) // a chat from the bank app: its messages come from the bank
    else chats.open(id)
    wx.navigateBack()
  },

  onNew() {
    chats.startNew()
    wx.navigateBack()
  },

  onDelete(e) {
    const { id, server } = e.currentTarget.dataset
    wx.showModal({
      content: this.data.t.deleteAsk,
      confirmColor: '#b3261e',
      success: (res) => {
        if (!res.confirm) return
        const gone = server ? api.hideConversation(server).catch(() => null) : Promise.resolve()
        gone.then(() => {
          for (const c of chats.list()) if (c.id === id || (server && c.server === server)) chats.remove(c.id)
          this.refresh()
        })
      }
    })
  },

  onClear() {
    wx.showModal({
      content: this.data.t.clearAsk,
      confirmColor: '#b3261e',
      success: (res) => {
        if (!res.confirm) return
        chats.clear()
        this.refresh()
      }
    })
  }
})

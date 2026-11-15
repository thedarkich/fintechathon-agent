// 历史: the chats kept on this phone, grouped 今天 / 昨天 / 更早. Tapping one continues it (the bank still has its
// conversation, so follow-ups keep their context); deleting removes it from this phone only.
const chats = require('../../utils/chats')

function pad(n) {
  return n < 10 ? '0' + n : String(n)
}

function startOfDay(ms) {
  const d = new Date(ms)
  d.setHours(0, 0, 0, 0)
  return d.getTime()
}

Page({
  data: { groups: [], count: 0, current: '', t: {} },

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
        deleteAsk: en ? 'Delete this chat from this phone?' : '从这部手机上删除这段对话？',
        clearAll: en ? 'Delete all chats on this phone' : '清空全部历史对话',
        clearAsk: en ? 'Delete every chat on this phone?' : '删除这部手机上的全部对话？',
        note: en ? "Chats are kept only on this phone. Deleting one doesn't change the bank's records of what you asked and did."
          : '对话只保存在这部手机上。删除不会改变银行对你的请求和操作的记录。'
      }
    })
    this.refresh()
  },

  refresh() {
    const list = chats.list()
    const today = startOfDay(Date.now())
    const yesterday = today - 86400000
    const labels = this.en ? ['Today', 'Yesterday', 'Earlier'] : ['今天', '昨天', '更早']
    const groups = [[], [], []]
    for (const c of list) {
      const d = new Date(c.updated)
      const hm = `${pad(d.getHours())}:${pad(d.getMinutes())}`
      const row = { id: c.id, title: c.title || '…', preview: chats.previewOf(c.items), count: c.items.length }
      if (c.updated >= today) groups[0].push(Object.assign(row, { time: hm }))
      else if (c.updated >= yesterday) groups[1].push(Object.assign(row, { time: hm }))
      else groups[2].push(Object.assign(row, { time: this.en ? `${d.getMonth() + 1}/${d.getDate()}` : `${d.getMonth() + 1}月${d.getDate()}日` }))
    }
    this.setData({
      groups: groups.map((rows, i) => ({ label: labels[i], rows })).filter((g) => g.rows.length),
      count: list.length,
      current: chats.currentId()
    })
  },

  onOpen(e) {
    chats.open(e.currentTarget.dataset.id)
    wx.navigateBack()
  },

  onNew() {
    chats.startNew()
    wx.navigateBack()
  },

  onDelete(e) {
    const id = e.currentTarget.dataset.id
    wx.showModal({
      content: this.data.t.deleteAsk,
      confirmColor: '#b3261e',
      success: (res) => {
        if (!res.confirm) return
        chats.remove(id)
        this.refresh()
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

// 亲情守护, the family member's side. A parent's bank app gives a six-digit code (after their transaction PIN); typed
// here, it links this phone as their guardian. The bank then sends alerts when something on the parent's account looks
// like a scam, and this page offers three protective steps: freeze the cards, pause payments through Foxy, call. It can also stop a
// delayed transfer from its alert. It can never see a balance, approve a payment or move money (backend/app/api/guardian.py).
const api = require('../../utils/api')

const KEY = 'guardians'
const POLL_MS = 3000
const GLYPH = { scam: '⚠️', photo_scam: '📷', risky_payment: '💸', delayed_transfer: '⏳', lock: '🔒' }

function stored() {
  try {
    const list = wx.getStorageSync(KEY)
    return Array.isArray(list) ? list : []
  } catch (e) {
    return []
  }
}

function keep(list) {
  try { wx.setStorageSync(KEY, list) } catch (e) { /* storage unavailable: kept for this visit */ }
}

function when(at, en) {
  const d = new Date(String(at || '').replace(/\.(\d{3})\d+/, '.$1')) // iOS reads at most milliseconds
  if (isNaN(d.getTime())) return String(at || '').replace('T', ' ').slice(0, 16)
  const pad = (n) => String(n).padStart(2, '0')
  const today = new Date()
  const time = `${pad(d.getHours())}:${pad(d.getMinutes())}`
  if (d.toDateString() === today.toDateString()) return (en ? 'Today ' : '今天 ') + time
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${time}`
}

Page({
  data: {
    wards: [], current: 0, ward: {}, face: '', state: {}, items: [], online: false,
    adding: false, code: '', wardLabel: '妈妈', wardLabels: [], busy: false, error: '', senior: false, t: {}
  },

  timer: null,
  seen: null, // alert ids already shown, so only a new one buzzes the phone

  onShow() {
    const app = getApp()
    this.setData({ senior: !!app.globalData.senior })
    this.words()
    const wards = stored()
    const current = Math.min(this.data.current, Math.max(wards.length - 1, 0))
    this.setData({ wards, current, ward: wards[current] || {}, face: ((wards[current] || {}).ward_label || '家')[0] })
    this.start()
  },

  onHide() { this.stop() },
  onUnload() { this.stop() },

  words() {
    const en = getApp().globalData.lang === 'en'
    wx.setNavigationBarTitle({ title: en ? 'Family guardian' : '亲情守护' })
    this.setData({
      wardLabels: en ? ['Mom', 'Dad', 'Grandma', 'Grandpa', 'Family'] : ['妈妈', '爸爸', '奶奶', '爷爷', '外婆', '外公', '家人'],
      wardLabel: this.data.wardLabel === '妈妈' && en ? 'Mom' : this.data.wardLabel,
      t: {
        lead: en ? 'Watch over a parent\'s account in two steps:' : '两步守护家人的账户：',
        step1: en ? 'On their phone, open the Central Union Bank app → WeChat → Family guardian, enter their PIN and get a 6-digit code.'
          : '在家人手机上打开中联银行 App →“微信助手”→“亲情守护”，输入交易密码，获取 6 位守护码。',
        step2: en ? 'Type the code here within 10 minutes. It works once.' : '10 分钟内在这里输入。守护码只能用一次。',
        callThem: en ? 'What do you call them?' : '你怎么称呼 TA？',
        placeholder: en ? '6-digit code' : '6 位守护码',
        link: en ? 'Start watching over' : '开始守护',
        back: en ? 'Back' : '返回',
        safe: en ? 'As a guardian you get alerts and can only protect: freeze cards, pause payments through Foxy, stop a delayed transfer. You never see balances and can never move money.'
          : '守护人只收提醒、只能保护：冻结卡、暂停小狐付款、撤销延迟到账的转账。看不到余额，也不能动钱。',
        youAre: en ? 'You watch over them as: ' : '你是TA的：',
        live: en ? 'Live' : '实时守护中',
        offline: en ? 'Offline' : '连接中…',
        cardsOk: en ? 'Cards working' : '卡片正常',
        cardsFrozen: en ? 'Cards frozen' : '卡已冻结',
        foxyOn: en ? 'Payments on' : '付款正常',
        paused: en ? 'Payments paused' : '付款已暂停',
        freeze: en ? 'Freeze their cards' : '一键冻结卡',
        pause: en ? 'Pause payments' : '暂停小狐付款',
        call: en ? 'Call them' : '打电话给TA',
        alerts: en ? 'Alerts' : '提醒',
        none: en ? 'Nothing suspicious yet. You\'ll be told the moment something looks like a scam.' : '暂时没有可疑情况。一有像诈骗的事，会马上告诉你。',
        handled: en ? '✓ Handled' : '✓ 已处理',
        cancel: en ? 'Stop this transfer' : '撤销这笔转账',
        freezeShort: en ? 'Freeze cards' : '冻结卡',
        pauseShort: en ? 'Pause payments' : '暂停付款',
        callShort: en ? 'Call' : '打电话',
        another: en ? '+ Someone else' : '+ 守护另一位家人',
        unlink: en ? 'Stop' : '结束守护',
        // who the guardian is to them, as the bank keeps it (儿子, 女儿…), in this page's language
        labels: en ? { 儿子: 'son', 女儿: 'daughter', 配偶: 'partner', 老伴: 'partner', 孙子: 'grandson', 孙女: 'granddaughter', 家人: 'family' } : {},
        unlinkAsk: en ? 'Stop watching over them? You\'ll need a new code from their bank app to start again.'
          : '结束守护后，需要家人在银行 App 里重新获取守护码。确定吗？',
        freezeAsk: en ? 'Freeze all of their cards now? They can unfreeze in the bank app.' : '现在冻结TA的所有卡吗？TA可以在银行 App 里解冻。',
        pauseAsk: en ? 'Pause payments through Foxy for them? They can still ask and check balances. Only they can lift it, in the bank app with their PIN and an SMS code.' : '暂停小狐付款吗？TA还能查余额、问问题。只能由TA在银行 App 里用交易密码和短信验证码解除。',
        cancelAsk: en ? 'Stop this transfer? The money goes back to their account.' : '撤销这笔转账吗？钱会退回TA的账户。',
        noPhone: en ? 'No phone number on file.' : '没有登记电话号码。',
        newAlert: en ? 'New alert' : '新提醒'
      }
    })
  },

  start() {
    this.stop()
    if (!this.data.wards.length || this.data.adding) return
    this.seen = null
    this.poll()
    this.timer = setInterval(() => this.poll(), POLL_MS)
  },

  stop() {
    if (this.timer) clearInterval(this.timer)
    this.timer = null
  },

  poll() {
    const ward = this.data.wards[this.data.current]
    if (!ward) return
    const en = getApp().globalData.lang === 'en'
    api.guardianAlerts(ward.token).then((res) => {
      if (ward !== this.data.wards[this.data.current]) return // switched while waiting
      const items = (res.items || []).map((a) => Object.assign({}, a, {
        glyph: GLYPH[a.kind] || '⚠️', when: when(a.at, en), canCancel: (a.actions || []).indexOf('cancel') >= 0
      }))
      const fresh = this.seen ? items.filter((a) => !this.seen[a.id] && !a.handled) : []
      this.seen = {}
      items.forEach((a) => { this.seen[a.id] = true })
      if (fresh.length) {
        wx.vibrateLong({ fail: () => null })
        wx.showToast({ title: this.data.t.newAlert, icon: 'none' })
      }
      this.setData({ items, state: res.state || {}, online: true })
    }).catch((err) => {
      if (err.code === 'NOT_GUARDIAN') {
        this.forget(this.data.current) // the parent ended it in their bank app
        return
      }
      this.setData({ online: false })
    })
  },

  onWardLabel(e) { this.setData({ wardLabel: e.currentTarget.dataset.label }) },
  onInput(e) { this.setData({ code: e.detail.value.replace(/\D/g, '').slice(0, 6), error: '' }) },

  onLink() {
    if (this.data.code.length !== 6 || this.data.busy) return
    this.setData({ busy: true, error: '' })
    api.guardianLink(this.data.code, this.data.wardLabel).then((res) => {
      const wards = stored().concat([{ token: res.token, ward: res.ward, ward_label: res.ward_label, label: res.label }])
      keep(wards)
      const current = wards.length - 1
      this.setData({ wards, current, ward: wards[current], face: res.ward_label[0], code: '', adding: false, items: [], state: {} })
      wx.showToast({ title: api.t(`已开始守护${res.ward_label}`, `Watching over ${res.ward_label}`), icon: 'success' })
      this.start()
    }).catch((err) => {
      this.setData({ error: err.message, code: '' })
    }).then(() => this.setData({ busy: false }))
  },

  onPick(e) {
    const current = Number(e.currentTarget.dataset.index)
    const ward = this.data.wards[current]
    this.setData({ current, ward, face: ward.ward_label[0], items: [], state: {} })
    this.start()
  },

  onAct(e) {
    const { action, id } = e.currentTarget.dataset
    const ward = this.data.wards[this.data.current]
    if (!ward || this.data.busy) return
    const ask = { freeze: this.data.t.freezeAsk, pause: this.data.t.pauseAsk, cancel: this.data.t.cancelAsk }[action]
    wx.showModal({
      content: ask,
      confirmColor: '#c62828',
      success: (res) => {
        if (!res.confirm) return
        this.setData({ busy: true })
        api.guardianAct(ward.token, action, id).then((out) => {
          wx.showToast({ title: out.text, icon: 'none', duration: 2500 })
          this.setData({ state: out.state || this.data.state })
          this.poll()
        }).catch((err) => {
          wx.showModal({ content: err.message, showCancel: false })
        }).then(() => this.setData({ busy: false }))
      }
    })
  },

  onCall() {
    const phone = (this.data.state || {}).phone
    if (!phone) {
      wx.showToast({ title: this.data.t.noPhone, icon: 'none' })
      return
    }
    wx.makePhoneCall({ phoneNumber: String(phone), fail: () => null })
  },

  onAddAnother() {
    this.stop()
    this.setData({ adding: true, code: '', error: '' })
  },

  onCancelAdd() {
    this.setData({ adding: false, error: '' })
    this.start()
  },

  onUnlink() {
    const ward = this.data.wards[this.data.current]
    if (!ward) return
    wx.showModal({
      content: this.data.t.unlinkAsk,
      confirmColor: '#c62828',
      success: (res) => {
        if (!res.confirm) return
        api.guardianUnlink(ward.token).catch(() => null).then(() => this.forget(this.data.current))
      }
    })
  },

  forget(index) {
    const wards = stored().filter((w, i) => i !== index)
    keep(wards)
    const current = 0
    this.setData({ wards, current, ward: wards[0] || {}, face: ((wards[0] || {}).ward_label || '家')[0], items: [], state: {} })
    this.start()
  }
})

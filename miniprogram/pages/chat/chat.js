// The chat with 小狐. Questions are answered here; anything that moves money comes back as a card that sends the
// customer to the bank app to say yes (the replies are built by backend/app/channels/wechat.py, numbers masked).
// Chats are kept on the phone (utils/chats.js): 历史 lists them, 新对话 starts a fresh one.
const api = require('../../utils/api')
const chats = require('../../utils/chats')
const handoff = require('../../utils/handoff')

const CHIPS = {
  zh: ['我还有多少钱', '给妈妈转200', '这个月钱主要花在哪了', '有没有可疑的扣款', '最近有什么需要我安排的吗', '跨行转账多久到账'],
  en: ['What is my balance', 'Send 200 to mom', 'Where did my money go this month', 'Any unusual charges',
    'Anything coming up?', 'How long does an interbank transfer take']
}

let seq = 0
const nextId = () => `m${Date.now()}${seq++}`

const { SPEECH_PLUGIN, WEB_VIEW } = require('../../config')

// WeChat's speech plugin (微信同声传译). Only when switched on in config.js, after it is added to this AppID in the
// Mini Program console and declared in app.json: asking for a plugin that isn't declared stalls the app's launch.
// Off, there is no microphone button and everything else works.
function speech() {
  if (!SPEECH_PLUGIN) return null
  try {
    return requirePlugin('WechatSI').getRecordRecognitionManager()
  } catch (e) {
    return null
  }
}

// The phone's position for a places search, WGS-84 as a browser gives it (the bank converts for Chinese maps). WeChat
// asks the customer once (app.json: permission.scope.userLocation); no, or no position, is null and the search goes on
// around the place they named or the bank's default area. Sent only with that search, never kept.
function location() {
  return new Promise((resolve) => {
    if (!wx.getLocation) { resolve(null); return }
    wx.getLocation({
      type: 'wgs84',
      success: (res) => resolve({ lat: Number(res.latitude.toFixed(5)), lon: Number(res.longitude.toFixed(5)) }),
      fail: () => resolve(null)
    })
  })
}

// what the card shows of a search: the first five places, each with one short line of facts
function placesView(res, en) {
  const where = res.located === 'device' ? (en ? 'Near you' : '在你附近找的')
    : res.located === 'named' ? (en ? `Near ${res.label}` : `在${res.label}附近找的`)
      : (en ? `No location from the phone: looked around ${res.label}` : `没拿到你的位置，先按${res.label}附近找`)
  const items = (res.items || []).slice(0, 5).map((p) => {
    const facts = []
    if (p.rating) facts.push(`★${p.rating}`)
    if (p.cost_yuan) facts.push(en ? `about ¥${p.cost_yuan} each` : `人均¥${p.cost_yuan}`)
    if (p.distance_m !== null && p.distance_m !== undefined) facts.push(p.distance_m >= 1000 ? `${(p.distance_m / 1000).toFixed(1)} km` : `${p.distance_m} m`)
    if (p.hours) facts.push(String(p.hours).split(/\s+/)[0]) // the first opening range; the map has the rest
    return { id: p.id, rank: p.rank, name: p.name, address: p.address || '', meta: facts.join(' · '), gcj: p.gcj || null }
  })
  return { where, located: res.located, items }
}

Page({
  data: { items: [], text: '', busy: false, linked: false, chips: CHIPS.zh, bottom: '', t: {},
    nav: { top: 20, height: 44, reserve: 96 }, canSpeak: false, listening: false, heard: '' },

  // which chat is open, and the bank's conversation for it ('' until the bank has answered once)
  chatId: '',
  server: '',

  onLoad(query) {
    // our own title bar, as in Alipay's AI搜: 历史 at the top right, just left of WeChat's capsule (··· ⊙)
    const win = wx.getWindowInfo ? wx.getWindowInfo() : wx.getSystemInfoSync()
    const cap = wx.getMenuButtonBoundingClientRect()
    const gap = Math.max(cap.top - win.statusBarHeight, 4)
    this.setData({ nav: { top: win.statusBarHeight, height: gap * 2 + cap.height, reserve: win.windowWidth - cap.left + 6 } })
    this.voice = speech()
    this.setData({ canSpeak: !!this.voice })
    // from WeChat's AI (askFoxy's card): what was asked there and 小狐's answer become a chat here, on the same bank
    // conversation, so the customer carries on where the AI left off; onShow then opens it
    const handed = handoff.take(this)
    if (handed && handed.question) {
      const items = [{ id: nextId(), from: 'me', text: String(handed.question).slice(0, 1000) },
        { id: nextId(), from: 'bot', kind: 'text', text: String(handed.answer || api.t('好的。', 'OK.')) }]
      // places 小狐 offered there: the card runs its search here (onShow), with this phone's location
      if (handed.places && handed.places.what) items.push(Object.assign({ id: nextId(), from: 'bot' }, handed.places, { kind: 'places' }))
      chats.save(chats.newId(), items, handed.conversation || '')
    }
    // a page elsewhere (a payee, a spending report) can start the message; the customer finishes and sends it
    if (query && query.draft) {
      let draft = query.draft
      try { draft = decodeURIComponent(draft) } catch (e) { /* already decoded */ }
      this.setData({ text: draft.slice(0, 200) })
    }
  },

  onShow() {
    // read back each time: 历史 may have opened another chat, and linking or unlinking clears them
    const chat = chats.get(chats.currentId())
    this.chatId = chat ? chat.id : ''
    this.server = chat ? chat.server : ''
    this.setData({ items: chat ? chat.items : [] })
    const app = getApp()
    const lang = app.globalData.lang
    this.setData({ chips: CHIPS[lang] || CHIPS.zh, t: this.words(lang) })
    this.scroll()
    if (!app.globalData.token) {
      this.setData({ linked: false })
      return
    }
    // a places card that hasn't searched yet (it came from WeChat's AI): search now
    for (const item of this.data.items) {
      if (item.kind === 'places' && !item.found && !item.placesError) this.loadPlaces(item.id)
    }
    this.watchConfirms()
    api.me().then(() => {
      this.setData({ linked: true })
    }).catch((err) => {
      if (err.code === 'NOT_LINKED') {
        app.globalData.token = ''
        try { wx.removeStorageSync('token') } catch (e) { /* storage unavailable */ }
        this.setData({ linked: false })
      } else {
        this.setData({ linked: true })
        this.note(err.message)
      }
    })
  },

  words(lang) {
    const en = lang === 'en'
    const voice = !!this.voice
    return {
      title: en ? 'Foxy · Central Union Bank' : '中联银行 · 小狐',
      unlinked: en ? "This Mini Program isn't linked to a bank account yet." : '这个小程序还没有绑定银行账户。',
      link: en ? 'Link it' : '去绑定',
      placeholder: voice ? (en ? 'Type, or hold the mic to speak' : '输入，或按住话筒说话') : (en ? 'Tell Foxy what you need' : '跟小狐说说要办什么'),
      holdToTalk: en ? 'Hold to speak' : '按住说话',
      listening: en ? 'Listening…' : '正在听…',
      release: en ? 'Release to finish' : '松开结束',
      send: en ? 'Send' : '发送',
      thinking: en ? 'Foxy is thinking…' : '小狐正在想…',
      settings: en ? 'Settings' : '设置',
      newChat: en ? 'New chat' : '新对话',
      history: en ? 'History' : '历史',
      helloTitle: en ? 'Say it once. Foxy does it.' : '小狐办事，分毫不差',
      helloSub: en ? 'Ask about your money or tell Foxy what to pay. Anything that moves money is confirmed in the Central Union Bank app.'
        : '查余额、看账单、安排转账，说一句就行。动钱的事，都回到中联银行 App 里确认。',
      tryAsk: en ? 'Try asking:' : '试试问我：',
      confirmIn: en ? 'Confirm in the bank app' : '去 App 里确认',
      red: en ? 'Needs PIN + code' : '需验证',
      yellow: en ? 'Needs your OK' : '需确认',
      doneTag: en ? 'Done' : '已办好',
      closedTag: en ? 'Closed' : '已结束',
      placesFor: en ? 'Nearby: ' : '附近的',
      finding: en ? 'Looking on the maps…' : '正在地图上找…',
      retry: en ? 'Try again' : '重试',
      noPlaces: en ? 'Nothing found nearby. Try other words, or name a place.' : '附近没找到。换个说法，或者说个地点试试。',
      book: en ? 'Book' : '订座',
      map: en ? 'Map' : '导航',
      useLocation: en ? 'Use my location →' : '用我的位置找 →',
      mapsNote: en ? 'Real places from the maps. A booking is confirmed in the bank app; the restaurant is not told (demo).'
        : '都是地图上真实的地方。订座要在银行 App 里确认；演示环境不会通知餐厅。'
    }
  },

  add(item) {
    const added = Object.assign({ id: nextId() }, item)
    const items = this.data.items.concat([added])
    this.setData({ items })
    if (!this.chatId && item.from === 'me') this.chatId = chats.newId()
    if (this.chatId) chats.save(this.chatId, items, this.server)
    this.scroll()
    return added
  },

  onHide() {
    this.stopWatching()
  },

  onUnload() {
    this.stopWatching()
  },

  // A card waiting for the customer's yes in the bank app: while the chat is open, the newest one is asked about every
  // 5 s (12 a minute, within the bank's limit for this read). Once answered, the card says what happened and 小狐 says
  // it in the chat: arrived, on its way and when, or returned and why.
  watchConfirms() {
    this.stopWatching()
    this.checkConfirm()
    this.confirmTimer = setInterval(() => this.checkConfirm(), 5000)
  },

  stopWatching() {
    if (this.confirmTimer) clearInterval(this.confirmTimer)
    this.confirmTimer = null
  },

  checkConfirm() {
    if (this.checking || !getApp().globalData.token) return
    const open = this.data.items.filter((i) => i.kind === 'confirm' && !i.closed && i.plan_id)
    const item = open[open.length - 1]
    if (!item) return
    this.checking = true
    api.plan(item.plan_id).then((plan) => {
      if (plan.waiting) return
      const good = plan.status === 'done' && plan.outcome !== 'returned' && plan.outcome !== 'cancelled'
      this.patch(item.id, { closed: true, good, result: plan.text, lines: plan.lines && plan.lines.length ? plan.lines : item.lines })
      this.add({ from: 'bot', kind: 'text', text: (good ? '✅ ' : '') + plan.text })
      if (good) {
        const title = plan.outcome === 'arrived' ? api.t('已到账', 'Arrived') : plan.outcome === 'waiting' ? api.t('已转出', 'Sent')
          : api.t('已办好', 'Done')
        wx.showToast({ title, icon: 'success' })
      }
    }).catch((err) => {
      // a card from before this phone was linked to another account: that account's plan isn't readable from here
      if (err.code === 'PLAN_NOT_FOUND') {
        this.patch(item.id, { closed: true, good: false,
          result: api.t('这一条属于之前绑定的账户，请在那个账户里查看。', 'This belongs to the account linked before; check it there.') })
      }
    }).then(() => { this.checking = false })
  },

  // change one message in place (a places card filling in) and keep the chat
  patch(id, changes) {
    const items = this.data.items.map((x) => (x.id === id ? Object.assign({}, x, changes) : x))
    this.setData({ items })
    if (this.chatId) chats.save(this.chatId, items, this.server)
  },

  // the places card: the phone's location only when the customer allows it (WeChat asks once), else the place they
  // named, else the bank's default area; the card says which
  loadPlaces(id, askLocation) {
    const item = this.data.items.find((x) => x.id === id)
    if (!item || !item.what) return
    this.patch(id, { placesError: '', found: null })
    const located = (askLocation !== false && !item.near) ? location() : Promise.resolve(null)
    located.then((here) => api.places(Object.assign({ q: String(item.what).slice(0, 30) },
      item.near ? { near: item.near } : {}, item.ref ? { ref: item.ref } : {}, here || {})))
      .then((res) => this.patch(id, { found: placesView(res, getApp().globalData.lang === 'en') }))
      .catch((err) => this.patch(id, { placesError: err.message }))
  },

  onPlacesRetry(e) {
    this.loadPlaces(e.currentTarget.dataset.id)
  },

  onUseLocation(e) {
    const id = e.currentTarget.dataset.id
    location().then((here) => {
      if (!here) {
        wx.showToast({ title: api.t('没拿到位置：请在右上角 ··· → 设置里允许使用位置', 'No location: allow it under ··· → Settings'), icon: 'none' })
        return
      }
      const item = this.data.items.find((x) => x.id === id)
      if (item) this.patch(id, { near: '' })
      this.loadPlaces(id)
    })
  },

  // 订座: the same words the customer would say, so the bank books from this list (and asks for what's missing)
  onBook(e) {
    const item = this.data.items.find((x) => x.id === e.currentTarget.dataset.id)
    const rank = e.currentTarget.dataset.rank
    if (!item || !rank) return
    const en = getApp().globalData.lang === 'en'
    const when = item.date ? `${item.date}${item.time ? ' ' + item.time : ''}` : ''
    if (when && item.party) {
      this.ask(en ? `Book place ${rank}, ${when}, ${item.party} people` : `订第${rank}家，${when}，${item.party}位`)
      return
    }
    this.setData({ text: en ? `Book place ${rank}, ` : `订第${rank}家，` })
    wx.showToast({ title: api.t('说一下哪天几点、几位，再发送', 'Add the day, time and how many, then send'), icon: 'none' })
  },

  // 导航: WeChat's own map, with the place's position as the map services gave it (GCJ-02)
  onMap(e) {
    const item = this.data.items.find((x) => x.id === e.currentTarget.dataset.id)
    const place = item && item.found && item.found.items.find((p) => p.rank === e.currentTarget.dataset.rank)
    if (!place || !place.gcj) return
    wx.openLocation({ latitude: place.gcj[0], longitude: place.gcj[1], name: place.name, address: place.address || '', scale: 16 })
  },

  note(text) {
    this.add({ from: 'note', text })
  },

  scroll() {
    // scroll-into-view only moves when the id changes
    this.setData({ bottom: '' })
    wx.nextTick(() => this.setData({ bottom: 'end' }))
  },

  onInput(e) {
    this.setData({ text: e.detail.value })
  },

  onChip(e) {
    this.ask(e.currentTarget.dataset.text)
  },

  onSend() {
    this.ask(this.data.text)
  },

  ask(words) {
    const text = (words || '').trim()
    if (!text || this.data.busy) return
    if (!this.data.linked) {
      wx.navigateTo({ url: '/pages/link/link' })
      return
    }
    this.add({ from: 'me', text })
    this.setData({ text: '', busy: true })
    api.send(text, this.server).then((res) => {
      if (res.conversation) this.server = res.conversation
      for (const reply of res.replies || []) {
        const added = this.add(Object.assign({ from: 'bot' }, reply))
        if (added.kind === 'places') this.loadPlaces(added.id)
      }
      if (!(res.replies || []).length) this.add({ from: 'bot', kind: 'text', text: api.t('好的。', 'OK.') })
    }).catch((err) => {
      if (err.code === 'NOT_LINKED') {
        getApp().globalData.token = ''
        this.setData({ linked: false })
      }
      this.note(err.message)
    }).then(() => { // not .finally(): older phones' JS engines lack it
      this.setData({ busy: false })
      this.scroll()
    })
  },

  // a reply that needs a yes: the confirm page explains where and how, and opens or copies the bank-app link
  onConfirm(e) {
    const item = this.data.items.find((x) => x.id === e.currentTarget.dataset.id)
    if (!item) return
    try { wx.setStorageSync('confirm', item) } catch (e) { return }
    wx.navigateTo({ url: '/pages/confirm/confirm' })
  },

  onLink(e) {
    // one of this Mini Program's own pages (balances, spending, payees): open it here
    const page = e.currentTarget.dataset.page
    if (page && /^\/pages\/[a-z]+\/[a-z]+$/.test(page)) {
      wx.navigateTo({ url: page })
      return
    }
    const url = e.currentTarget.dataset.url
    if (WEB_VIEW && /^https:\/\//.test(url)) {
      wx.navigateTo({ url: '/pages/web/web?url=' + encodeURIComponent(url) })
      return
    }
    wx.setClipboardData({
      data: url,
      success: () => wx.showToast({ title: api.t('链接已复制，在手机浏览器打开', 'Link copied: open it in the browser'), icon: 'none' })
    })
  },

  // press and hold the mic: what was heard goes into the input, to check before sending (an amount misheard is
  // still caught on the confirm card, but it's better seen first)
  onTalkStart() {
    const v = this.voice
    if (!v || this.data.busy || this.data.listening) return
    v.onRecognize = (res) => this.setData({ heard: (res && res.result) || '' })
    v.onStop = (res) => {
      const text = ((res && res.result) || '').trim()
      this.setData({ listening: false, heard: '' })
      if (text) this.setData({ text })
      else wx.showToast({ title: api.t('没听清，请按住再说一次', "Didn't catch that. Hold and speak again."), icon: 'none' })
    }
    v.onError = () => {
      this.setData({ listening: false, heard: '' })
      wx.showToast({ title: api.t('语音暂时用不了，请打字', "Voice isn't available now. Please type."), icon: 'none' })
    }
    this.setData({ listening: true, heard: '' })
    v.start({ duration: 30000, lang: getApp().globalData.lang === 'en' ? 'en_US' : 'zh_CN' })
  },

  onTalkEnd() {
    if (this.voice && this.data.listening) this.voice.stop()
  },

  newChat() {
    if (this.data.busy) return
    this.chatId = ''
    this.server = ''
    chats.startNew()
    this.setData({ items: [], text: '' })
  },

  goHistory() {
    if (this.data.busy) return
    wx.navigateTo({ url: '/pages/history/history' })
  },

  goLink() {
    wx.navigateTo({ url: '/pages/link/link' })
  },

  goSettings() {
    wx.navigateTo({ url: '/pages/settings/settings' })
  }
})

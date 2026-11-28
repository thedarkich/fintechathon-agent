// The chat with 小狐. Questions are answered here; anything that moves money comes back as a card that sends the
// customer to the bank app to say yes (the replies are built by backend/app/channels/wechat.py, numbers masked).
// Chats are kept on the phone (utils/chats.js): 历史 lists them, 新对话 starts a fresh one.
const api = require('../../utils/api')
const chats = require('../../utils/chats')
const handoff = require('../../utils/handoff')
const notices = require('../../utils/notices')

const CHIPS = {
  zh: ['规划一万元日本旅行', '英伟达适合我买吗？', '我还有多少钱', '给妈妈转200', '这个月钱主要花在哪了', '有没有可疑的扣款', '下个月儿子生日，帮我存点钱', '分析我的钱包，推荐能买的股票', '基金公司有哪些', '我的定投'],
  en: ['Plan a ¥10,000 Japan trip', 'Does Nvidia fit my account?', 'What is my balance', 'Send 200 to mom', 'Where did my money go this month', 'Any unusual charges',
    'Save for my son’s birthday next month', 'Analyze my wallet and suggest stocks I can buy', 'Show fund managers', 'My regular investments']
}
// 长辈模式: fewer, plainer questions, the scam check first
const SENIOR_CHIPS = {
  zh: ['我还有多少钱', '有人说我医保卡冻结了，让我点链接解冻', '最近有没有乱扣钱', '这个月花了多少钱'],
  en: ['How much money do I have', 'Someone says my health card is frozen and sent a link', 'Any strange charges',
    'How much did I spend this month']
}

let seq = 0
const nextId = () => `m${Date.now()}${seq++}`
// what only this phone shows (the bank keeps no chat message for them): a photo check, a family notice, a result card
const LOCAL_ONLY = ['photo', 'scam', 'family', 'market', 'result']

const { WEB_VIEW } = require('../../config')
const places = require('../../utils/places')
const speech = require('../../utils/speech')

Page({
  data: { items: [], text: '', busy: false, linked: false, chips: CHIPS.zh, bottom: '', t: {},
    nav: { top: 20, height: 44, reserve: 96 }, canSpeak: false, listening: false, heard: '', senior: false, canRead: false },

  // which chat is open, and the bank's conversation for it ('' until the bank has answered once)
  chatId: '',
  server: '',

  onLoad(query) {
    // our own title bar, as in Alipay's AI搜: 历史 at the top right, just left of WeChat's capsule (··· ⊙)
    const win = wx.getWindowInfo ? wx.getWindowInfo() : wx.getSystemInfoSync()
    const cap = wx.getMenuButtonBoundingClientRect()
    const gap = Math.max(cap.top - win.statusBarHeight, 4)
    this.setData({ nav: { top: win.statusBarHeight, height: gap * 2 + cap.height, reserve: win.windowWidth - cap.left + 6 } })
    this.voice = speech.recognizer()
    this.setData({ canSpeak: !!this.voice, canRead: speech.enabled() })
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
    const senior = !!app.globalData.senior
    this.setData({ senior, chips: (senior ? SENIOR_CHIPS : CHIPS)[lang] || CHIPS.zh, t: this.words(lang) })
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
    this.sync() // the same chat may have gone on in the bank app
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
      imFamily: en ? 'Watching over a parent? Family guardian →' : '我是家人，要守护父母 → 亲情守护',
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
      more: en ? 'Show details' : '展开详情',
      less: en ? 'Hide details' : '收起详情',
      services: en ? 'Bank services' : '银行服务',
      tryAsk: en ? 'Try asking:' : '试试问我：',
      confirmIn: en ? 'Confirm in the bank app' : '去 App 里确认',
      red: en ? 'Needs PIN + code' : '需验证',
      yellow: en ? 'Needs your OK' : '需确认',
      doneTag: en ? 'Done' : '已办好',
      cancelThese: en ? 'Cancel these' : '一键取消这些',
      confirmedIn: en ? 'Confirmed in the bank app' : '已在银行 App 里确认',
      closedTag: en ? 'Closed' : '已结束',
      placesFor: en ? 'Nearby: ' : '附近的',
      finding: en ? 'Looking on the maps…' : '正在地图上找…',
      retry: en ? 'Try again' : '重试',
      noPlaces: en ? 'Nothing found nearby. Try other words, or name a place.' : '附近没找到。换个说法，或者说个地点试试。',
      book: en ? 'Book' : '订座',
      map: en ? 'Map' : '导航',
      useLocation: en ? 'Use my location →' : '用我的位置找 →',
      photo: en ? 'Check a message photo' : '拍照查诈骗',
      photoBig: en ? 'Got a strange message? Take a photo, Foxy checks it' : '收到奇怪的短信？拍一下，小狐帮你看',
      photoSent: en ? '[Photo of a message]' : '[一张消息截图]',
      checking: en ? 'Reading the photo…' : '小狐正在看图…',
      from: en ? 'From: ' : '发件人：',
      linksSeen: en ? ' link(s) in it' : ' 个链接',
      familyTold: en ? 'Your family has been told' : '已告诉你的家人',
      readAloud: en ? 'Read aloud' : '朗读',
      family: en ? 'Family guardian' : '亲情守护',
      marketTag: en ? 'Market alert' : '行情提醒',
      mapsNote: en ? 'Real places from the maps. A booking is confirmed in the bank app; the restaurant is not told (demo).'
        : '都是地图上真实的地方。订座要在银行 App 里确认；演示环境不会通知餐厅。'
    }
  },

  add(item) {
    this.edits = (this.edits || 0) + 1
    const added = Object.assign({ id: nextId(), ts: Date.now() }, item)
    // 长辈模式: 小狐's words are read aloud as they arrive (with the speech plugin)
    if (this.data.senior && item.from === 'bot' && item.kind !== 'places') this.say(added)
    const items = this.data.items.concat([added])
    this.setData({ items })
    if (!this.chatId && item.from === 'me') this.chatId = chats.newId()
    if (this.chatId) chats.save(this.chatId, items, this.server)
    this.scroll()
    return added
  },

  onHide() {
    this.stopWatching()
    speech.hush()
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
    this.checkNotices()
    this.ticks = 0
    this.confirmTimer = setInterval(() => {
      this.checkConfirm()
      this.checkNotices()
      if (++this.ticks % 2 === 0) this.checkSync() // every 10 s: anything added in the bank app?
    }, 5000)
  },

  // The chat is the bank's, shared with the bank app: what was typed there shows here. The bank's messages replace
  // this phone's copy; what only this phone has (a photo check, a family notice, a result card) stays, in time order.
  sync() {
    const app = getApp()
    if (!this.server || this.syncing || this.data.busy || !app.globalData.token) return
    this.syncing = true
    const server = this.server
    const edits = this.edits || 0 // a message added while this read was on its way: the bank's copy is older
    api.conversation(server).then((res) => {
      if (server !== this.server || this.data.busy || (this.edits || 0) !== edits) return
      this.synced = res.count
      this.merge(res.items || [])
    }).catch(() => null).then(() => { this.syncing = false })
  },

  // a light look (only the number of messages) before reading the whole chat again
  checkSync() {
    if (!this.server || this.syncing || this.data.busy || !getApp().globalData.token) return
    api.conversation(this.server, true).then((res) => {
      if (res.count !== this.synced) this.sync()
    }).catch(() => null)
  },

  merge(fromBank) {
    const before = this.data.items
    const kept = {} // a places card that already searched, a confirm card already answered: their state stays
    for (const i of before) {
      if (i.kind === 'places' && i.ref) kept['p:' + i.ref] = i
      if (i.kind === 'confirm' && i.plan_id && i.closed) kept['c:' + i.plan_id] = i
    }
    const bank = fromBank.map((item) => {
      const old = item.kind === 'places' && item.ref ? kept['p:' + item.ref]
        : item.kind === 'confirm' ? kept['c:' + item.plan_id] : null
      return old ? Object.assign({}, item, old, { id: item.id, ts: item.ts }) : item
    })
    const phoneOnly = before.filter((i) => LOCAL_ONLY.indexOf(i.kind) >= 0)
    const when = (i) => (typeof i.ts === 'number' && i.ts > 0 ? i.ts : Number.MAX_SAFE_INTEGER)
    const items = bank.concat(phoneOnly).sort((a, b) => when(a) - when(b))
    this.setData({ items })
    if (this.chatId) chats.save(this.chatId, items, this.server)
    this.scroll()
    for (const item of items) {
      if (item.kind === 'places' && !item.found && !item.placesError) this.loadPlaces(item.id)
    }
  },

  // 亲情守护: what the family did for this customer (froze the cards, paused 小狐, stopped a transfer) shows in the chat
  // within seconds, so a parent is never left wondering why a card stopped working. The first look only notes the
  // time: older notices are already in the bank app's messages.
  checkNotices() {
    if (this.noticing || !getApp().globalData.token) return
    let after = ''
    try { after = wx.getStorageSync('noticeAfter') || '' } catch (e) { after = '' }
    this.noticing = true
    api.notices(after).then((res) => {
      const batch = notices.batch(after, res, this.data.items.map((i) => i.noticeId).filter(Boolean))
      for (const n of batch.items) this.add({
        from: 'bot', kind: n.kind === 'market' ? 'market' : 'family', noticeId: n.id, title: n.title, text: n.body
      })
      if (batch.items.length) {
        wx.vibrateShort({ type: 'heavy', fail: () => null })
        setTimeout(() => this.scroll(), 400)
      }
      try { wx.setStorageSync('noticeAfter', batch.cursor) } catch (e) { /* storage unavailable */ }
    }).catch(() => null).then(() => { this.noticing = false })
  },

  // 拍一下就知道: a photo (or screenshot) of a message goes to the bank, which reads the text and judges it by its own
  // scam rules. A scam also tells the family guardians, if there are any.
  onPhoto() {
    if (this.data.busy) return
    if (!this.data.linked) {
      wx.navigateTo({ url: '/pages/link/link' })
      return
    }
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: ['album', 'camera'],
      sizeType: ['compressed'],
      success: (res) => {
        const file = res.tempFiles && res.tempFiles[0]
        if (file) this.checkPhoto(file.tempFilePath)
      },
      fail: (err) => {
        const why = String((err && err.errMsg) || '')
        if (/cancel/.test(why)) return
        // e.g. the photo permission not yet declared in the Mini Program's privacy guide (用户隐私保护指引)
        wx.showModal({ content: api.t(`打不开相册或相机。可以把短信内容打字发给我，我来帮你看。\n[${why}]`,
          `Couldn't open the photos or camera. Type the message out to me and I'll check it.\n[${why}]`), showCancel: false })
      }
    })
  },

  checkPhoto(path) {
    this.add({ from: 'me', kind: 'photo', src: path, text: this.data.t.photoSent })
    this.setData({ busy: true })
    api.scamCheck(path).then((res) => {
      const level = ['scam', 'caution', 'ok'].indexOf(res.level) >= 0 ? res.level : 'unread'
      this.add({
        from: 'bot', kind: 'scam', level, title: res.title, text: res.advice, excerpt: res.excerpt || '',
        sender: res.sender || '', links: res.links || 0, family_told: !!res.family_told,
        glyph: { scam: '!', caution: '?', ok: '✓', unread: '…' }[level]
      })
      if (level === 'scam') wx.vibrateLong({ fail: () => null })
    }).catch((err) => this.note(err.message)).then(() => {
      this.setData({ busy: false })
      this.scroll()
    })
  },

  onPreview(e) {
    const src = e.currentTarget.dataset.src
    if (src) wx.previewImage({ urls: [src], fail: () => null })
  },

  // read one message aloud (the 🔊 on a reply), or the newest as it arrives in 长辈模式
  say(item) {
    if (!this.data.canRead || !item) return
    const words = item.kind === 'scam' ? `${item.title}。${item.text}` : item.kind === 'result' ? item.title
      : item.kind === 'family' ? `${item.title}。${item.text}` : item.kind === 'chart' ? item.aria : item.text
    speech.speak(words, getApp().globalData.lang)
  },

  toggleDetails(e) {
    const item = this.data.items.find(i => i.id === e.currentTarget.dataset.id)
    if (item) this.patch(item.id, { expanded: !item.expanded })
  },

  onSay(e) {
    this.say(this.data.items.find((x) => x.id === e.currentTarget.dataset.id))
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
      // verified in the app, now with the family guardian: the card says so and keeps waiting for their answer
      if (plan.waiting && plan.status === 'awaiting_guardian') {
        if (item.family !== plan.text) this.patch(item.id, { family: plan.text })
        return
      }
      if (plan.waiting) return
      const good = plan.status === 'done' && plan.outcome !== 'returned' && plan.outcome !== 'cancelled'
      this.patch(item.id, { closed: true, good, result: plan.text, lines: plan.lines && plan.lines.length ? plan.lines : item.lines })
      // what was done, step by step, in the bank's own words: a result card rather than one line of text
      const results = plan.results || []
      if (results.length) {
        const now = new Date()
        const at = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`
        this.add({ from: 'bot', kind: 'result', good, title: plan.text, at, results })
      } else {
        this.add({ from: 'bot', kind: 'text', text: (good ? '✅ ' : '') + plan.text })
      }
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
    const located = (askLocation !== false && !item.near) ? places.location() : Promise.resolve(null)
    located.then((here) => api.places(Object.assign({ q: String(item.what).slice(0, 30) },
      item.near ? { near: item.near } : {}, item.ref ? { ref: item.ref } : {}, here || {})))
      .then((res) => this.patch(id, { found: places.view(res, getApp().globalData.lang === 'en') }))
      .catch((err) => this.patch(id, { placesError: err.message }))
  },

  onPlacesRetry(e) {
    this.loadPlaces(e.currentTarget.dataset.id)
  },

  onUseLocation(e) {
    const id = e.currentTarget.dataset.id
    places.location().then((here) => {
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
    // scroll-into-view only moves when the id changes; an empty chat shows the welcome from its top
    const to = this.data.items.length ? 'end' : 'top'
    this.setData({ bottom: '' })
    wx.nextTick(() => this.setData({ bottom: to }))
  },

  onInput(e) {
    this.setData({ text: e.detail.value })
  },

  onChip(e) {
    const label = e.currentTarget.dataset.text
    const trip = {
      'Plan a ¥10,000 Japan trip': "I plan a trip to Japan in one year, budget of 10,000 yuan, but I haven't saved any money yet. Make a plan based on my income and spending.",
      '规划一万元日本旅行': '我计划一年后去日本旅行，预算10000元，但还没存钱，请根据我平时的收入和消费习惯帮我制定计划'
    }
    this.ask(trip[label] || label)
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
      if (res.count) this.synced = res.count // what the bank has now, so the next look doesn't read it all again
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

  onChartAction(e) {
    const action = e.detail || {}
    if (action.say) { this.ask(action.say); return }
    if (action.url && action.url.indexOf('/#/') === 0) {
      this.onLink({ currentTarget: { dataset: { url: getApp().globalData.base.replace(/\/$/, '') + action.url } } })
    }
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
    speech.hush()
    v.onRecognize = (res) => this.setData({ heard: (res && res.result) || '' })
    v.onStop = (res) => {
      const text = ((res && res.result) || '').trim()
      this.setData({ listening: false, heard: '' })
      if (text && this.data.senior) this.ask(text)
      else if (text) this.setData({ text })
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
    this.edits = (this.edits || 0) + 1
    this.chatId = ''
    this.server = ''
    this.synced = null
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

  // on a family member's own phone, which has no bank account linked: straight to 亲情守护
  goGuardian() {
    wx.navigateTo({ url: '/pages/guardian/guardian' })
  },

  goSettings() {
    wx.navigateTo({ url: '/pages/settings/settings' })
  }
})

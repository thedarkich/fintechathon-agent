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
      yellow: en ? 'Needs your OK' : '需确认'
    }
  },

  add(item) {
    const items = this.data.items.concat([Object.assign({ id: nextId() }, item)])
    this.setData({ items })
    if (!this.chatId && item.from === 'me') this.chatId = chats.newId()
    if (this.chatId) chats.save(this.chatId, items, this.server)
    this.scroll()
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
      for (const reply of res.replies || []) this.add(Object.assign({ from: 'bot' }, reply))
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

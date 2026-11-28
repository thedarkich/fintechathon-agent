// The bank server's address (DevTools reaches http://127.0.0.1:8000; a phone needs the computer's Wi-Fi address,
// which scripts/start.py prints), the language, and unlinking.
const api = require('../../utils/api')
const chats = require('../../utils/chats')
const speech = require('../../utils/speech')
const { LOCK_BASE } = require('../../config')

Page({
  data: { base: '', lang: 'zh', senior: false, canSpeak: false, linked: false, name: '', error: '', aiLog: [], t: {} },

  onShow() {
    const app = getApp()
    this.setData({ base: app.globalData.base, locked: !!LOCK_BASE, lang: app.globalData.lang, senior: !!app.globalData.senior,
      canSpeak: speech.enabled(), error: '' })
    this.words() // also reads the AI call log, in the language just set
    if (app.globalData.token) {
      api.me().then((me) => this.setData({ linked: true, name: me.name }))
        .catch(() => this.setData({ linked: false, name: '' }))
    } else {
      this.setData({ linked: false, name: '' })
    }
  },

  words() {
    const en = this.data.lang === 'en'
    wx.setNavigationBarTitle({ title: en ? 'Settings' : '设置' })
    this.setData({
      t: {
        services: en ? 'Bank services' : '银行服务',
        server: en ? 'Bank server' : '银行服务器',
        serverHint: en ? "The bank this Mini Program talks to: the demo server, or a computer running the one-click start (http://127.0.0.1:8000 in DevTools; the start script's phone address on the same Wi-Fi)."
          : '小程序连接的银行：演示服务器，或运行一键启动的电脑（开发者工具里用 http://127.0.0.1:8000；手机用启动脚本打印的“手机打开”地址，连同一个 Wi-Fi）。',
        save: en ? 'Save' : '保存',
        saved: en ? 'Saved' : '已保存',
        badAddress: en ? 'Enter an address starting with http:// or https://' : '请输入以 http:// 或 https:// 开头的地址',
        language: en ? 'Language' : '语言',
        senior: en ? 'Senior mode' : '长辈模式',
        seniorHint: en ? 'Bigger text and buttons, plainer questions, and the scam check first. With voice on, hold one big bar to speak and Foxy reads its replies aloud.'
          : '字更大、按钮更大、问题更简单，“拍照查诈骗”放在最前面。开启语音后，按住大按钮就能说话，小狐会把回复读出来。',
        seniorNoVoice: en ? 'Voice needs WeChat\'s speech plugin, not switched on in this build yet.' : '语音需要微信同声传译插件，这个版本还没有开启。',
        on: en ? 'On' : '开',
        off: en ? 'Off' : '关',
        guardian: en ? 'Family guardian' : '亲情守护',
        guardianHint: en ? 'On your own phone: watch over a parent. Get scam alerts the moment they happen, and freeze their cards or pause payments with one tap. You never see their balance.'
          : '在你自己的手机上守护父母：一有诈骗苗头马上提醒你，一键冻结卡、暂停付款。看不到TA的余额。',
        guardianOpen: en ? 'Open family guardian' : '进入亲情守护',
        account: en ? 'Bank account' : '银行账户',
        linkedAs: en ? 'Linked: ' : '已绑定：',
        notLinked: en ? 'Not linked' : '未绑定',
        link: en ? 'Link' : '去绑定',
        unlink: en ? 'Unlink' : '解除绑定',
        unlinkAsk: en ? 'Unlink this Mini Program? You can link it again with a new code from the bank app.'
          : '解除绑定后，需要在银行 App 里重新获取绑定码。确定解除吗？',
        clear: en ? 'Clear the chat on this phone' : '清空本机聊天记录',
        cleared: en ? 'Cleared' : '已清空',
        aiLog: en ? 'What WeChat AI did' : '微信 AI 调用记录',
        aiLogHint: en ? "WeChat's own AI calls this Mini Program's skill. Each call is listed here and in the bank app's log, with the same trace id. Nothing it does moves money."
          : '微信自带的 AI 会调用本小程序的技能。每次调用都记在这里，也记在银行 App 的记录里，追踪号相同。它做的事都不会动钱。',
        aiLogNone: en ? 'No calls yet.' : '还没有调用。'
      }
    })
    this.readAiLog()
  },

  // the skill's middleware (agent/foxyBank/apis/trace.js) keeps the last calls in storage: what, when, and the result
  readAiLog() {
    const en = this.data.lang === 'en'
    const WHAT = {
      getAccountSummary: ['查余额', 'Read balances'], getSpendingReport: ['看支出', 'Read spending'],
      listPayees: ['看收款人', 'Read payees'], prepareTransfer: ['准备转账（待确认）', 'Prepared a transfer (to confirm)'],
      askFoxy: ['问小狐', 'Asked Foxy'], linkBank: ['打开绑定页', 'Opened linking']
    }
    const RESULT = {
      ok: ['完成', 'Done'], chained: ['需要绑定', 'Needs linking'], refused: ['未办理', 'Not done'],
      invalid: ['参数被拒', 'Arguments refused'], error: ['出错', 'Failed']
    }
    let log = []
    try { log = wx.getStorageSync('skillLog') || [] } catch (e) { log = [] }
    const pad = (n) => String(n).padStart(2, '0')
    const aiLog = (Array.isArray(log) ? log : []).slice(0, 10).map((r) => {
      const d = new Date(r.at)
      return {
        trace: r.trace,
        what: (WHAT[r.name] || [r.name, r.name])[en ? 1 : 0],
        when: `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`,
        ms: r.ms,
        result: (RESULT[r.outcome] || [r.outcome, r.outcome])[en ? 1 : 0],
        good: r.outcome === 'ok'
      }
    })
    this.setData({ aiLog })
  },

  onBase(e) {
    this.setData({ base: e.detail.value.trim(), error: '' })
  },

  onSave() {
    if (LOCK_BASE) return
    const base = this.data.base.replace(/\/+$/, '')
    if (!/^https?:\/\/[^\s/]+/.test(base)) {
      this.setData({ error: this.data.t.badAddress })
      return
    }
    getApp().globalData.base = base
    try { wx.setStorageSync('base', base) } catch (e) { /* storage unavailable: kept for this visit */ }
    this.setData({ base })
    wx.showToast({ title: this.data.t.saved, icon: 'success' })
  },

  onLang(e) {
    const lang = e.currentTarget.dataset.lang
    getApp().globalData.lang = lang
    try { wx.setStorageSync('lang', lang) } catch (err) { /* storage unavailable */ }
    this.setData({ lang })
    this.words()
  },

  goLink() {
    wx.navigateTo({ url: '/pages/link/link' })
  },

  onSenior(e) {
    const senior = e.currentTarget.dataset.on === '1'
    getApp().globalData.senior = senior
    try { wx.setStorageSync('senior', senior) } catch (err) { /* storage unavailable: for this visit */ }
    this.setData({ senior })
  },

  goGuardian() {
    wx.navigateTo({ url: '/pages/guardian/guardian' })
  },

  onUnlink() {
    wx.showModal({
      content: this.data.t.unlinkAsk,
      confirmColor: '#b3261e',
      success: (res) => {
        if (!res.confirm) return
        // forget the token here even if the bank can't be reached; the bank app can unlink too
        api.unlink().catch(() => null).then(() => {
          getApp().globalData.token = ''
          try { wx.removeStorageSync('token') } catch (e) { /* storage unavailable */ }
          chats.clear()
          this.setData({ linked: false, name: '' })
          this.words()
        })
      }
    })
  },

  onClear() {
    chats.clear()
    wx.showToast({ title: this.data.t.cleared, icon: 'none' })
  }
})

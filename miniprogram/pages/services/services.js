const api = require('../../utils/api')
const { WEB_VIEW } = require('../../config')

// Native pages and owner-scoped read views. Each full bank screen uses its own sign-in.
const sections = [
  ['accounts','账户','Accounts','/home','accounts'],
  ['payees','转账','Transfers','/send','payees'],
  ['spending','收支','Spending','/bills','spending'],
  ['cards','银行卡','Cards','/controls'],
  ['history','交易记录','Transactions','/bills?tab=transactions'],
  ['subscriptions','自动续费','Subscriptions','/subscriptions','web'],
  ['holdings','银行理财','Bank investments','/wealth?tab=bank'],
  ['shares','股票持仓','Share holdings','/markets'],
  ['funds','基金与管理人','Funds & managers','/wealth?tab=funds'],
  ['monthly','定投','Monthly investing','/wealth?tab=funds&view=plans'],
  ['gold','黄金','Gold','/wealth?tab=gold'],
  ['savings','存款选择','Deposit options','/wealth?tab=savings'],
  ['deposits','我的存款','My deposits','/wealth?tab=savings'],
  ['markets','行情与研究','Markets & research','/markets'],
  ['alerts','通知','Alerts','/home'],
  ['guardian','亲情守护','Family guardian','/wechat','guardian'],
  ['places','附近服务','Nearby places','/places','web'],
  ['help','银行使用指南','Bank guide','/how','web']
]

Page({
  data: { items: [], key: '', symbols: [], index: 0, loading: false, error: '', chart: null, text: '' },
  onLoad(options) {
    this.key = options.key || ''
  },
  onShow() {
    const en = getApp().globalData.lang === 'en'
    const items = sections.map(([key, zh, label, route, mode]) => ({key, label: en ? label : zh, route, mode: mode || 'read'}))
    const groups = [
      {label: api.t('日常银行', 'Everyday banking'), keys: ['accounts','cards','history','payees','spending','subscriptions']},
      {label: api.t('储蓄与投资', 'Savings & investing'), keys: ['savings','deposits','markets','shares','holdings','funds','monthly','gold']},
      {label: api.t('提醒与帮助', 'Alerts & support'), keys: ['alerts','guardian','places','help']}
    ].map(group => ({label:group.label, items:group.keys.map(key => items.find(item => item.key === key))}))
    this.item = items.find(i => i.key === this.key)
    const title = this.item ? this.item.label : api.t('银行服务','Bank services')
    wx.setNavigationBarTitle({title})
    this.setData({items, groups, key: this.item ? this.key : '', mode: this.item ? this.item.mode : '', title, en,
      bankLabel: WEB_VIEW ? api.t('打开银行页面','Open bank screen') : api.t('复制银行页面链接','Copy bank screen link'),
      loading: false, symbols: [], index: 0, chart: null, text: '', error: '', linked: !!getApp().globalData.token})
    if (this.item && this.item.mode === 'read' && this.data.linked) this.load()
  },
  onHide() { this.request = null },
  onUnload() { this.request = null },
  load() {
    const request = this.request = {}
    const token = getApp().globalData.token
    this.setData({loading:true, chart:null, text:'', error:''})
    api.section(this.key, this.symbol).then(data => {
      if (this.request !== request || token !== getApp().globalData.token) return
      const symbols = data.symbols || []
      this.setData({chart:data.chart || null, text:data.text || '', symbols,
        index: Math.max(0, symbols.findIndex(s => s.code === (this.symbol || 'NVDA'))), loading:false})
    }).catch(err => {
      if (this.request === request) this.setData({error:err.message, loading:false})
    })
  },
  select(e) {
    const item = this.data.items.find(i => i.key === e.currentTarget.dataset.key)
    if (!item) return
    if (item.mode === 'read' || item.mode === 'web') wx.navigateTo({url:'/pages/services/services?key=' + item.key})
    else wx.navigateTo({url:'/pages/' + item.mode + '/' + item.mode})
  },
  native() {
    const name = this.item.mode
    wx.navigateTo({url:'/pages/' + name + '/' + name})
  },
  changeSymbol(e) {
    this.symbol = this.data.symbols[Number(e.detail.value)].code
    this.load()
  },
  bank() { this.openRoute('/#' + this.item.route) },
  stock() {
    const item = this.data.symbols[this.data.index]
    if (item && item.detail) this.openRoute('/#' + item.detail)
  },
  action(e) {
    const a = e.detail || {}
    if (a.url) this.openRoute(a.url)
    else if (a.say) {
      const pages = getCurrentPages()
      const chat = pages.find(p => p.route === 'pages/chat/chat')
      if (chat) wx.navigateBack({delta:pages.length - pages.indexOf(chat) - 1, success:() => chat.ask(a.say)})
      else wx.reLaunch({url:'/pages/chat/chat?draft=' + encodeURIComponent(a.say)})
    }
  },
  openRoute(route) {
    if (!route.startsWith('/#/')) return
    const url = getApp().globalData.base.replace(/\/$/, '') + route
    if (WEB_VIEW && url.startsWith('https://')) wx.navigateTo({url:'/pages/web/web?url=' + encodeURIComponent(url)})
    else wx.setClipboardData({data:url, success:() => wx.showToast({title:api.t('已复制，请在浏览器打开','Copied. Open in browser.'),icon:'none'})})
  }
})

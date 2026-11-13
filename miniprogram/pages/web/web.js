// The bank app inside the Mini Program. WeChat opens only https pages on a "business domain" set for this AppID in
// the Mini Program console (业务域名), so this page is used only when the bank is served over https; otherwise the
// confirm page copies the link instead.
Page({
  data: { url: '' },

  onLoad(options) {
    const url = decodeURIComponent(options.url || '')
    if (/^https:\/\//.test(url)) this.setData({ url })
    else wx.navigateBack()
  }
})

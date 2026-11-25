// Where the bank's server is. In WeChat DevTools on the same computer as the bank (started with the one-click start or
// `bash scripts/start.sh`), 127.0.0.1 works. On a phone, use the computer's Wi-Fi address (the start script prints it),
// set on the Settings page. A published Mini Program needs an HTTPS address registered in the WeChat admin console.
module.exports = {
  DEFAULT_BASE: 'http://127.0.0.1:8000',
  // true in a build made for one server (the demo): it always talks to DEFAULT_BASE, an address saved earlier is
  // ignored, and the address can't be changed in the Mini Program
  LOCK_BASE: false,
  // Press and hold to speak, with WeChat's speech plugin 微信同声传译 (WechatSI). To switch it on: add the plugin to the
  // AppID (Mini Program console → 设置 → 第三方设置 → 插件管理), declare it in app.json
  //   "plugins": { "WechatSI": { "version": "<the version the console shows>", "provider": "wx069ba97219f66d99" } }
  // and set this to true. Speech recognition works on a phone, not in the DevTools simulator.
  SPEECH_PLUGIN: false,
  // Open bank-app links inside the Mini Program (a web-view). Only once the bank's https domain is a business domain
  // (业务域名, needs ICP filing) in the Mini Program console; until then links are copied to open in the browser.
  WEB_VIEW: false
}

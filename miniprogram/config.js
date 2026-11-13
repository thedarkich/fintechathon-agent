// Where the bank's server is. In WeChat DevTools on the same computer as the bank (started with the one-click start or
// `bash scripts/start.sh`), 127.0.0.1 works. On a phone, use the computer's Wi-Fi address (the start script prints it),
// set on the Settings page. A published Mini Program needs an HTTPS address registered in the WeChat admin console.
module.exports = {
  DEFAULT_BASE: 'http://127.0.0.1:8000',
  // Press and hold to speak, with WeChat's speech plugin 微信同声传译 (WechatSI). To switch it on: add the plugin to the
  // AppID (Mini Program console → 设置 → 第三方设置 → 插件管理), declare it in app.json
  //   "plugins": { "WechatSI": { "version": "<the version the console shows>", "provider": "wx069ba97219f66d99" } }
  // and set this to true. Speech recognition works on a phone, not in the DevTools simulator.
  SPEECH_PLUGIN: false
}

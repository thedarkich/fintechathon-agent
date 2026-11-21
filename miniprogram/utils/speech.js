// WeChat's speech plugin (微信同声传译), for hold-to-speak in the chat. Only when switched on in config.js, after it is
// added to this AppID in the Mini Program console and declared in app.json: asking for a plugin that isn't declared
// stalls the app's launch. Off (null), there is no microphone button and everything else works.
const { SPEECH_PLUGIN } = require('../config')

function recognizer() {
  if (!SPEECH_PLUGIN) return null
  try {
    return requirePlugin('WechatSI').getRecordRecognitionManager()
  } catch (e) {
    return null
  }
}

module.exports = { recognizer }

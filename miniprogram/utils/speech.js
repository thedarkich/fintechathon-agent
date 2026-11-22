// WeChat's speech plugin (微信同声传译, WechatSI): hold-to-speak in the chat, and reading 小狐's replies aloud in 长辈模式.
// Only when switched on in config.js, after it is added to this AppID in the Mini Program console and declared in
// app.json: asking for a plugin that isn't declared stalls the app's launch. Off, there is no microphone and no
// read-aloud, and everything else works.
const { SPEECH_PLUGIN } = require('../config')

function plugin() {
  if (!SPEECH_PLUGIN) return null
  try {
    return requirePlugin('WechatSI')
  } catch (e) {
    return null
  }
}

function recognizer() {
  const si = plugin()
  return si ? si.getRecordRecognitionManager() : null
}

let audio = null

// say a reply aloud; a new one stops the one still playing. Emoji and masked digits (****) are dropped first: read out,
// they're noise. Long replies are cut to the first part, the plugin takes short texts.
function speak(text, lang) {
  const si = plugin()
  if (!si || !text) return false
  const content = String(text)
    .replace(/[\uD83C-\uD83E][\uDC00-\uDFFF]|[☀-➿]|️/g, '') // emoji, without the u flag older engines lack
    .replace(/\*{2,}/g, '')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 300)
  if (!content) return false
  si.textToSpeech({
    lang: lang === 'en' ? 'en_US' : 'zh_CN',
    tts: true,
    content,
    success(res) {
      if (!res || !res.filename) return
      if (!audio) audio = wx.createInnerAudioContext()
      audio.stop()
      audio.src = res.filename
      audio.play()
    },
    fail() { /* read-aloud is a help, never in the way: the text is on the screen */ }
  })
  return true
}

function hush() {
  if (audio) audio.stop()
}

module.exports = { recognizer, speak, hush, enabled: () => !!plugin() }

// Where the bank's server is. In WeChat DevTools on the same computer as the bank (started with the one-click start or
// `bash scripts/start.sh`), 127.0.0.1 works. On a phone, use the computer's Wi-Fi address (the start script prints it),
// set on the Settings page. A published Mini Program needs an HTTPS address registered in the WeChat admin console.
module.exports = {
  DEFAULT_BASE: 'http://127.0.0.1:8000'
}

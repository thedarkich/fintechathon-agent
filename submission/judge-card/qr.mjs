// QR codes for the judge card, as inline SVG, with the qrcode.react the web app already ships (no new packages).
//   run by build.py, which copies it into frontend/ first so Node finds qrcode.react and react-dom there
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { QRCodeSVG } from 'qrcode.react'

const LINKS = {
  site: process.env.SITE_URL,  // the live demo's address: given by build.py, never kept in the repo
  github: 'https://github.com/thedarkich/fintechathon-agent',
}
const out = {}
for (const [key, value] of Object.entries(LINKS)) {
  out[key] = { url: value, svg: renderToStaticMarkup(createElement(QRCodeSVG, { value, size: 220, level: 'M', marginSize: 0, fgColor: '#13221B', bgColor: '#FFFFFF' })) }
}
process.stdout.write(JSON.stringify(out))

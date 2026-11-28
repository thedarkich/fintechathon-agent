<p align="center">
  <img src="./assets/readme/hero.svg" width="100%" alt="小狐 Foxy, the Central Union Bank assistant in WeChat: ask in the chat, confirm in the bank app">
</p>

<p align="center">
  <a href="./LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-1A7F4F?style=flat-square"></a>
  <img alt="Native WeChat Mini Program, no npm packages" src="https://img.shields.io/badge/WeChat-Mini%20Program-13221B?style=flat-square">
  <img alt="FinTechathon 2026, Domestic AI Track" src="https://img.shields.io/badge/FinTechathon-2026-4A5A52?style=flat-square">
</p>

The WeChat Mini Program for 中联银行 (Central Union Bank)'s assistant 小狐 (Foxy), built for FinTechathon 2026, Domestic AI Track: Banking AI Agent. It follows the rule the whole bank follows, **“IM 里说，App 里确认”**: in WeChat the customer asks and plans; every yes is given in the bank's own app.

小程序里能问余额、看账单、找附近的餐厅、安排转账。需要确认的事（转账、改限额等）会生成一张卡片，回到中联银行 App 里用交易密码或短信验证码确认；确认之后，小程序里会显示“已办好”。小程序拿到的只是一个“只能提问和发起”的令牌，批准不了任何操作。

## What it does

- **Chat with 小狐.** A welcome screen with questions to tap, several chats (新对话, 历史), each continuing its own conversation at the bank.
- **Ask in WeChat, confirm in the app.** A request that needs a yes comes back as a card (需确认 or 需验证). The yes, the PIN and the SMS code happen in the bank app; the chat then shows the outcome (已办好 · 钱已到账, or that nothing moved).
- **Places nearby.** “附近有什么好吃的火锅” returns a places card searched through the bank (Amap, Tencent Maps, OpenStreetMap), with 订座 and 导航. The phone's position is used for that one search and never kept.
- **亲情守护 (family guardian).** A parent's bank app gives a one-time code (after their PIN); on a son's or daughter's own phone it links them as a guardian. When something on the parent's account looks like a scam (a scam script in the chat, a risky payment before the yes, a payment held back for checks, the safety lock), the guardian's page buzzes within seconds and offers two protective steps: freeze the cards and pause payments through 小狐. A delayed transfer can also be stopped from its alert. A guardian never sees a balance and can never start or change a payment; the parent sees what the family did in their own chat. Two more things only when the parent switches them on for that guardian in their own bank app (微信助手 → 亲情守护, with their PIN, off again at any time): 查看TA的账单 (a month's spending and transactions, read-only, masked) and 大额转账确认 (a payment that needs the parent's PIN and an SMS code then also waits for the guardian's 同意 / 拒绝 here; no answer in 30 minutes cancels it, nothing is debited).
- **拍一下就知道 (photo scam check).** A photo or screenshot of a strange message: the model only copies out the text, the bank's own rules judge it (这是诈骗 / 有链接要小心 / 没看到常见套路), and a scam also tells the family.
- **长辈模式 (senior mode).** Bigger text and buttons, plainer questions, the photo check first. With the speech plugin on, one big press-and-hold bar sends what was said, and replies are read aloud.
- **Pages of its own.** Accounts, spending by category and saved payees, also used by WeChat's AI cards.
- **A skill for WeChat's own AI.** Built to WeChat's 小程序 AI 开发模式 spec: six interfaces (`getAccountSummary`, `getSpendingReport`, `listPayees`, `prepareTransfer`, `askFoxy`, `linkBank`), each checked against its schema before it reaches the bank.

## How it works

**One set of chats with the bank app.** The bank keeps the chats: 历史 lists the ones typed here and in the bank app
(网页), opening one reads it from the bank, an open chat picks up what was typed in the bank app (it checks every 10 s),
and deleting takes a chat off both lists. The bank app lists the Mini Program's chats (小程序) and carries them on.

**Charts.** An answer with figures comes as a chart, drawn from plain blocks (`components/chart`), no chart library:
a month's spending by day and by category with what moved, where the money is, what is safe to spend before payday,
a salary split, the months to a savings goal, investments and their gains, products side by side, subscriptions by
monthly cost. The bank works out every figure and every bar's length (`backend/app/charts.py`); the Mini Program only
draws them, in 长辈模式 with larger words. 「用图表显示」 / 'show it as a graph' after an answer draws that answer again.

```text
WeChat ─► Mini Program ──(own token)──► bank /api/channels/miniprogram ─► the bank's agent core
                                                                            │  plans, checks rules,
                                                                            ▼  waits for the yes
                       chat shows 已办好  ◄── plan status ◄── bank app: confirm with PIN + SMS code
```

The Mini Program holds a random token that the bank stores only as a hash. It can send messages, read its own masked answers and a plan's status, and unlink. It cannot approve, verify or reach any other part of the bank. The bank's code makes every decision; WeChat's AI and this Mini Program only ask.

The bank (FastAPI backend and web app) lives in the main repository, [thedarkich/fintechathon-agent](https://github.com/thedarkich/fintechathon-agent), where this folder is `miniprogram/`.

## Quick start (WeChat DevTools)

1. **Start the bank.** From the main repository: `bash scripts/start.sh` (Windows: `一键启动-Windows.bat`, macOS: `一键启动-Mac.command`). It prints an address for this computer and one for a phone.
2. **Import this folder** in 微信开发者工具 (导入项目). AppID: your own, or 测试号. Backend: no cloud services.
3. **Allow local addresses.** 详情 → 本地设置 → tick 不校验合法域名、web-view（业务域名）、TLS 版本以及 HTTPS 证书 (`project.config.json` already sets `urlCheck: false`).
4. **Link an account.** In the bank's web app: 打开演示银行 → 微信助手 → 微信小程序 → enter the PIN (the demo account has a 填入 button) and get a 6-digit code. In the simulator tap 去绑定 and enter it.
5. **Chat.** Try 我还有多少钱 or 给妈妈转200, then confirm the card in the bank app.

The bank's address defaults to `http://127.0.0.1:8000` (`config.js`); change it under 设置 in the Mini Program.

<details>
<summary><b>Preview on a phone</b></summary>

1. Put the phone and the computer on the same Wi-Fi, and set the server address in 设置 to the phone address the start script printed (for example `http://192.168.1.5:8000`).
2. Press 预览 in DevTools and scan the code with WeChat.
3. WeChat lets a Mini Program call only the domains in its console list (request 合法域名), which must be ICP-filed. With a server that has none, a phone stops every call with "url not in domain list" unless 开发调试 is on (capsule menu ···). The Mini Program catches that error, at launch and on any call, and offers to turn debug mode on (). A build for one server sets  in : it always uses  and hides the address field.
4. The confirm link also points at the phone address, so it opens in the phone's browser.

</details>

<details>
<summary><b>DevTools can't open a folder on WSL, or stays blank behind a VPN</b></summary>

DevTools may not open a folder on the WSL file system. Copy it to a Windows folder and import the copy (copy again after changes; `/XF project.config.json` keeps the copy's own AppID):

```powershell
robocopy \\wsl.localhost\Ubuntu-24.04\home\<you>\fintechathon-agent\miniprogram $HOME\Documents\foxy-miniprogram /MIR /XF project.config.json
```

DevTools may not notice files robocopy changed: reopen the project or press 编译.

Behind a VPN that routes everything abroad (seen on 13 November): `ETIMEDOUT` on login and AppID checks means DevTools waited too little for connections abroad, so exclude 微信开发者工具.exe from the VPN. `ECONNRESET` and `vendor ... not found` with a blank simulator mean DNS returned Tencent's overseas servers for `servicewechat.com` and `res.servicewechat.com`; pin both to mainland servers in `hosts` (look them up with a mainland DNS such as 223.5.5.5) and reopen the project. The log is in `%LOCALAPPDATA%\微信开发者工具\User Data\<id>\WeappLog\logs`.

</details>

<details>
<summary><b>Places, 订座 and 导航</b></summary>

The places card searches through the bank (`POST /api/channels/miniprogram/places/search`, the same search as the bank app's card) and shows the first five places with rating, price per person, distance, opening hours and address.

- **Location.** WeChat asks once (「获取你的位置」, with the reason from `app.json`). With no position, or a no, the card searches around the place the customer named, or else the bank's default area (Futian, Shenzhen), says so, and offers 「用我的位置找」.
- **订座** fills in 「订第N家，」; the customer adds the day, time and party size. The booking is a yellow card, confirmed in the bank app. In this demo, restaurants are not told.
- **导航** opens WeChat's map on the place (`wx.openLocation`, GCJ-02 coordinates from the bank).

Publishing needs the location API enabled for the AppID (开发 → 开发管理 → 接口设置).

</details>

<details>
<summary><b>Voice: hold-to-speak and read-aloud (off by default)</b></summary>

Uses WeChat's speech plugin 微信同声传译 (`WechatSI`, provider `wx069ba97219f66d99`). Asking for a plugin the app doesn't declare stalls its launch, so it stays off until:

1. Mini Program console → 设置 → 第三方设置 → 插件管理 → add 微信同声传译 and note its version.
2. Console → 设置 → 服务内容声明 → 用户隐私保护指引: add 麦克风 (语音输入，把你说的话转成文字), and for the photo check 选中的照片或视频信息 and 摄像头 (拍下可疑短信，交给银行判断是否诈骗).
3. `app.json`: `"plugins": { "WechatSI": { "version": "<version>", "provider": "wx069ba97219f66d99" } }`, and `SPEECH_PLUGIN: true` in `config.js`.

Recognition and read-aloud (the same plugin's `textToSpeech`) work on a phone (预览), not in the DevTools simulator.

</details>

## The skill for WeChat's AI (小程序 AI 开发模式)

WeChat's AI can call 小狐 through a skill built to the 开发模式 spec ([guide](https://developers.weixin.qq.com/miniprogram/dev/ai/guide), [integration](https://developers.weixin.qq.com/miniprogram/dev/ai/integration), [best practices](https://developers.weixin.qq.com/miniprogram/dev/ai/best-practices/skill.html)). The skill carries the flows where a mistake costs money; for everything else WeChat falls back on its page mode, so the pages state everything in words, label icon buttons, and can be reopened from their query.

| File | Role |
| --- | --- |
| `agent/AGENTS.md` | The global prompt: scope, the principle, where to send what the skill doesn't do |
| `agent/foxyBank/SKILL.md` | The flow across interfaces and the rules |
| `agent/foxyBank/mcp.json` | Each interface's description, parameters and card page |
| `agent/foxyBank/apis/` | The interfaces and the middleware chain (trace → contract → error mapping) |
| `agent/page-meta.json` | Pages WeChat's account cards can open when no interface fits |

| Interface | Card page |
| --- | --- |
| `getAccountSummary` | `pages/accounts` |
| `getSpendingReport` | `pages/spending` |
| `listPayees` | `pages/payees` |
| `prepareTransfer` | `pages/confirm` |
| `askFoxy` | `pages/chat` or `pages/confirm` |
| `linkBank` | `pages/link` |

- **The contract, enforced.** `index.js` checks every call against `mcp.json`'s inputSchema (`apis/schemas.js` is generated from it) before anything reaches the bank; the bank checks everything again.
- **Money.** `prepareTransfer` takes a `payeeId` from `listPayees` and only ever makes a plan that waits for the yes in the bank app. Under a safety lock every interface stops.
- **Observability.** Each call carries a trace id (`X-Skill-Trace`) that the bank records on the call and on the plan it made. The phone keeps the last 30 calls (what, when, how long, the result, never the arguments), shown under 设置.
- **Not tried with WeChat's AI yet.** The pages and interfaces were checked in the DevTools simulator against a local bank. Trying it in WeChat needs 开发模式 approved for the AppID (基础功能 → AI 能力), DevTools Nightly, and iOS WeChat 8.0.74+ or Android 8.0.78+.

## Checks

```bash
node scripts/check-skill.js           # WeChat's limits, mcp.json against the code and pages, every interface run offline
node scripts/check-skill.js --write   # after changing mcp.json: regenerate apis/schemas.js
```

In the main repository this also checks the bank's routes (78 checks here, 85 there) and runs in `scripts/check.sh` with the bank's 1,192 backend tests; `backend/tests/test_miniprogram.py` covers linking, the token's limits, masking, chats and the skill routes.

## Project structure

```text
app.js, config.js      the bank's address, the token and the language (WeChat storage)
pages/chat             the chat: title bar with 新对话 and 历史, welcome screen, cards, places, hold-to-speak
pages/confirm          what was planned and how to confirm it; reopened by plan id, shows the outcome
pages/accounts, spending, payees   the pages WeChat's AI cards open
pages/guardian         亲情守护: link with a code, the parent's state, alerts every 3 s, freeze / pause / stop a transfer; with consent, bills and 同意 / 拒绝
pages/history, link, settings, web chats on this phone, entering the code, settings, the bank app in a web-view (https only)
utils/                 api.js (the client), chats.js, places.js, speech.js, handoff.js, format.js, cards.wxss
agent/                 the skill for WeChat's AI
scripts/check-skill.js the skill's contract check
assets/readme/         images for this README (not packaged into the Mini Program)
```

## Going live

A release needs a registered Mini Program (a bank's needs company qualifications), `MP_APPID` and `MP_SECRET` on the bank's side (then linking also checks the WeChat account with `jscode2session`), and the bank on an https domain with ICP filing, added as a request domain (服务器域名). Opening the confirm page inside the Mini Program (`pages/web`) also needs that domain as a business domain (业务域名); until then the confirm page copies the link. The server must be reachable from phones in mainland China without a VPN: a Hong Kong or mainland region, tested from a phone off the VPN.

## Licence

MIT, see [LICENSE](./LICENSE). Built by team Callisto for FinTechathon 2026.

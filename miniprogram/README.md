# 中联银行 · 小狐（微信小程序）

The WeChat Mini Program for the bank's assistant. It follows the rule the rest of the bank follows, “IM 里说，App 里确认”: in WeChat the customer asks and plans, and every yes is given in the bank's own app. Native WXML/WXSS/JS with no npm packages, so WeChat DevTools (微信开发者工具) opens the folder as it is.

小程序里能问余额、看账单、安排转账；需要确认的事（转账、改限额等）会生成一张卡片和一个链接，回到中联银行 App 里用交易密码或短信验证码确认。小程序本身拿到的只是一个“只能发消息”的令牌，批准不了任何操作。

空白对话先显示欢迎页（小狐能做什么、“试试问我：”一组可点的问题）；对话页用自己的标题栏，右上角（微信胶囊按钮左边）是“⊕ 新对话”和“历史”，“历史”列出这部手机上保存的对话（按今天、昨天、更早分组），点开可以接着聊，银行那边对应的会话和上下文也接着用。删除只删手机上的记录，银行的请求和审计记录不受影响。这些参考了支付宝「AI搜」的做法（欢迎页、推荐问题、右上角历史）。

## 在开发者工具里运行

1. **启动银行。** Windows 双击仓库根目录的 `一键启动-Windows.bat`（macOS 用 `一键启动-Mac.command`，Linux/WSL 运行 `bash scripts/start.sh`）。终端会打印两个地址：“电脑打开”和“手机打开”。
2. **导入项目。** 打开微信开发者工具 → 导入项目 → 目录选这个 `miniprogram` 文件夹。
   - AppID：有自己的小程序 AppID 就填；没有就点“测试号”。
   - 后端服务：不使用云服务。
   - 如果开发者工具打不开 `\\wsl.localhost\...` 这样的路径，先把文件夹复制到 Windows 盘上再导入（见下文）。
3. **允许本地地址。** 右上角“详情” → “本地设置”，勾选“不校验合法域名、web-view（业务域名）、TLS 版本以及 HTTPS 证书”。`project.config.json` 里已经设了 `urlCheck: false`，这里确认一下即可。
4. **绑定账户。** 在电脑浏览器里打开银行（“电脑打开”的地址）→ 打开演示银行 → 微信助手 → “微信小程序（真实）”一栏输入交易密码（演示账户可以点“填入”），拿到 6 位绑定码。回到开发者工具的模拟器，点“去绑定”，输入绑定码。
5. **对话。** 试试“我还有多少钱”“给妈妈转200”。转账会回一张“需确认”卡片：点“去 App 里确认” → 复制链接 → 在浏览器里打开，按卡片要求确认。

银行服务器地址默认是 `http://127.0.0.1:8000`（`config.js`）。端口不同的话，在小程序“设置”里改。

### 真机预览

1. 手机和电脑连同一个 Wi-Fi。在小程序“设置”里把服务器地址改成启动脚本打印的“手机打开”地址（例如 `http://192.168.1.5:8000`）。
2. 开发者工具点“预览”，用手机微信扫码。
3. 未上线的小程序在真机上访问 http 地址时，可能需要在小程序右上角“···”里打开“开发调试”，再重新进入。
4. 确认链接也指向“手机打开”的地址（启动脚本已设置 `WECOM_APP_URL`），所以复制后可以直接在手机浏览器里打开。

### 从 WSL 复制到 Windows

DevTools may not open a folder on the WSL file system. Copy it to a Windows folder and import that copy (the copy goes stale when the repo changes: copy again):

```powershell
robocopy \\wsl.localhost\Ubuntu-24.04\home\darkhan\fintechathon-agent\miniprogram $HOME\Documents\foxy-miniprogram /MIR /XF project.config.json
```

`/XF project.config.json` keeps the copy's own AppID. DevTools may not notice files that robocopy changed: close and reopen the project (or press 编译) after copying.

### Behind a VPN

If DevTools says the AppID doesn't exist, or the simulator stays blank, check its log (`%LOCALAPPDATA%\微信开发者工具\User Data\<id>\WeappLog\logs`). Seen on 13 November with a VPN that routes everything abroad:

- `ETIMEDOUT` on login and AppID checks: connections abroad were slower than DevTools waits for. Exclude 微信开发者工具.exe from the VPN (split tunnelling).
- Then `ECONNRESET`, and `vendor ... not found` with a blank simulator: DNS still went through the VPN and returned Tencent's overseas servers for `servicewechat.com` and `res.servicewechat.com`, which reset connections from China. Pin both to mainland servers in the `hosts` file (look up current addresses with a mainland DNS such as 223.5.5.5), then reopen the project so it downloads the base library (基础库).

### 找餐厅、订座（附近的地方）

“附近有什么好吃的火锅”“望京附近的咖啡店”: the answer comes with a places card in the chat. The card searches the
maps itself through the bank (`POST /api/channels/miniprogram/places/search`, the same search as the bank app's card:
Amap, Tencent and OpenStreetMap, merged). It shows the first five places, each with its rating, price per person,
distance, opening hours and address.

- **Location.** WeChat asks once (「获取你的位置」, with the reason from `app.json`). The position goes to the bank
  with that one search and on to the map services, and is not kept. No location, or a no: the card searches around
  the place the customer named, or else the bank's default area (Futian, Shenzhen), and says so, with 「用我的位置找」
  to try again.
- **订座** fills in 「订第N家，」; the customer adds the day, time and how many and sends it. The bank books from that
  list, asking for what's missing. The booking is a yellow card, confirmed in the bank app like everything else. In
  this demo, restaurants aren't told.
- **导航** opens WeChat's own map on the place (`wx.openLocation`, GCJ-02 coordinates from the bank).
- WeChat's AI: restaurant requests go to `askFoxy`. Its card opens 小狐's chat with the places card, which searches
  on the phone. The model is told not to invent places.

Publishing needs the location API enabled for the AppID in the console (开发 → 开发管理 → 接口设置). Until then a
phone may refuse `getLocation`, and the card falls back as above.

Balance and spending answers link to the Mini Program's own pages (「查看明细 →」), not to the bank app.

### 语音输入（按住说话）

Uses WeChat's speech plugin 微信同声传译 (`WechatSI`, provider `wx069ba97219f66d99`). It's off until the plugin is added, because asking for a plugin the app doesn't declare stalls its launch:

1. Mini Program console (mp.weixin.qq.com) → 设置 → 第三方设置 → 插件管理 → 添加插件 → 微信同声传译. Note the version it shows.
2. Console → 设置 → 服务内容声明 → 用户隐私保护指引: add 麦克风 (purpose: 语音输入，把你说的话转成文字). Without it WeChat refuses recording.
3. In `app.json` add `"plugins": { "WechatSI": { "version": "<that version>", "provider": "wx069ba97219f66d99" } }`, and in `config.js` set `SPEECH_PLUGIN: true`.

Then a microphone appears next to the input when it's empty: hold it, speak, release. What was heard goes into the input to check before sending. Recognition works on a phone (预览), not in the DevTools simulator.

## 微信 AI 技能（小程序 AI 开发模式）

WeChat's own AI (微信AI / 小程序 AI) can call 小狐 through a skill, built to WeChat's 开发模式 spec ([guide](https://developers.weixin.qq.com/miniprogram/dev/ai/guide), [integration](https://developers.weixin.qq.com/miniprogram/dev/ai/integration), [best practices](https://developers.weixin.qq.com/miniprogram/dev/ai/best-practices/skill.html)).

WeChat runs two modes side by side. In 开发模式 our skill answers. For anything the skill doesn't cover, WeChat falls back on its own 「AI 页面交互模式」 and operates the Mini Program's pages itself. The skill carries the flows where a mistake costs money (balances, spending, payees, a transfer). The pages are built so WeChat's page mode can use them too: states are written in words, never shown by colour alone, icon buttons have labels, and every flow can be reopened from its page's query.

**The contract** (`agent/`, an independent subpackage):
- `AGENTS.md`: the global prompt (scope, the principle, where to send what the skill doesn't do).
- `foxyBank/SKILL.md`: the flow across interfaces, the dependencies, when a card is needed, and the rules. Nothing about a single interface goes here.
- `foxyBank/mcp.json`: each interface's description and parameters, and its card page. Rules for one interface live here, since WeChat weighs them more than SKILL.md.
- `page-meta.json`: the pages WeChat's account cards (服务直达) can open when no interface fits.

**The interfaces** (`foxyBank/apis/`): `getAccountSummary`, `getSpendingReport`, `listPayees`, `prepareTransfer`, `askFoxy` and `linkBank`. They call `/api/channels/miniprogram/skill/*`, `/message` or `/me` with the link token, which they read from storage. Each answer's text states what happened, then the next step. That text sits closest to the model's decision, so it carries the most weight.

**Cards.** WeChat's own atomic components can't be debugged yet. Its docs point to page handoff instead (接力到小程序页面, July 2026 changelog), so each interface has a card that opens a Mini Program page with the same data:

| Interface | Card page |
| --- | --- |
| `getAccountSummary` | `pages/accounts` |
| `getSpendingReport` | `pages/spending` (same period) |
| `listPayees` | `pages/payees` |
| `prepareTransfer` | `pages/confirm` |
| `askFoxy` | `pages/chat` (carries the conversation on there) or `pages/confirm` |
| `linkBank` | `pages/link` |

Each page shows what was handed over, then reads the bank again. Replies can also hold an in-text link (`format: "page-link"`). The confirm link carries only the plan's id: the page reads the plan again, so it still works after WeChat ends the AI's session, and it says so if the customer already confirmed in the app.

**Not linked.** The interface answers with `apiCalls: linkBank`, so the framework opens the link card straight away. The code is typed on the page, never in the AI chat.

**The contract, enforced.** Middleware in `index.js` checks every call's arguments against `mcp.json`'s inputSchema (`apis/schemas.js` is generated from it) before anything reaches the bank. A wrong argument is refused with a plain reason. The bank checks everything again.

**Observability.** Each call gets a trace id (`X-Skill-Trace`). The bank's audit log records it on the call and on the plan it made, and the bank app's activity log shows 「微信 AI：准备转账」. The phone keeps the last 30 calls in a log: what was called, when, how long it took and the result, but no arguments. Settings shows that log.

The same rule as everywhere: WeChat's AI picks the interface and fills its arguments; the bank's code checks them and decides. `prepareTransfer` takes a `payeeId` from `listPayees` and only ever makes a plan that waits for the yes in the bank app. `askFoxy` passes the user's own words (`_meta.context.query`) to 小狐's pipeline, with its screening. Under a safety lock every interface stops.

**Checks.** `node miniprogram/scripts/check-skill.js` is part of `scripts/check.sh`. It checks:
- WeChat's size and naming limits;
- `mcp.json` against the code, the pages and the bank's routes;
- every interface, run offline through the middleware chain the way WeChat runs it, with its card page loaded on what it hands over.

After changing `mcp.json`, run it with `--write`.

To try it in WeChat itself:
1. The admin applies for 开发模式 in the console (基础功能 → AI 能力).
2. DevTools (Nightly build) then shows the「小程序 AI 编译」mode.
3. On a phone (iOS WeChat 8.0.74+, Android 8.0.78+), the preview's capsule menu has「小程序 AI 开发模式」.

Not tried with WeChat's AI yet. The pages were checked in the DevTools simulator against a local bank.

## Linking and what the token can do

- **The code takes the PIN.** In the bank app, `POST /api/miniprogram/code` asks for the transaction PIN (and is refused under a safety lock). The code is six digits, works once for ten minutes, and is stored as a hash. Guesses are limited per address and overall.
- **What the Mini Program gets** (`POST /api/channels/miniprogram/link`): a random token, stored by the bank only as a hash. With it the Mini Program can send messages (`/message`), see whose account it is (`/me`, name masked) and unlink (`/unlink`). It can't approve, verify or call any other part of the bank: approving needs the bank app's own session, the plan's hash and the PIN or SMS code.
- **One link each way.** Linking again ends the customer's earlier link and any link held by the same WeChat account. Unlinking works from either side, and both are audited.
- **Who the WeChat account is.** With `MP_APPID` and `MP_SECRET` in the bank's `.env`, linking also needs `wx.login`'s code, which the bank checks with WeChat's `jscode2session` to learn the account's openid. Without them (DevTools, the test AppID) it runs in test mode: the link works, but WeChat hasn't vouched for the account, and the bank app says so.
- **Numbers are masked** in every reply, and the same screening, locks and rate limits apply as in the app's own assistant.
- **Each chat is its own conversation.** A message names the bank conversation of its chat (`conversation`), or asks for a new one (`new: true`); the reply says which. A conversation that isn't this customer's Mini Program chat is never continued. Safety locks count per customer over time, not per conversation, so 新对话 resets nothing (tested).

## Going live

A real release needs a registered Mini Program (a bank's would need company qualifications), `MP_APPID` and `MP_SECRET` in `.env`, and the bank served over https on a domain with ICP filing, added in the Mini Program console as a request domain (服务器域名). Opening the confirm link inside the Mini Program (`pages/web`) also needs that domain as a business domain (业务域名), which some account types can't set; it stays off (`WEB_VIEW` in `config.js`) and the confirm page copies the link, which is how it works today.

The bank's server must be reachable from phones in mainland China without a VPN. An Osaka server tried on 13 November answered only through a VPN (every port timed out from China), so pick a Hong Kong or mainland region and test it from a phone off the VPN first.

## Files

- `app.js`, `config.js`: the bank's address, the token and the language, kept in WeChat storage.
- `utils/api.js`: the calls to `/api/channels/miniprogram` (messages, the reads the card pages show, a plan by its id, places); `utils/handoff.js`: takes what WeChat's AI handed to a page; `utils/format.js`: money and period names.
- `utils/chats.js`: the chats kept on the phone (at most 20, 60 messages each), each with its bank conversation.
- `utils/places.js`: the phone's position for a places search and what the places card shows; `utils/speech.js`: the speech plugin's recognizer, or none when it is off.
- `pages/chat`: the chat with 小狐: its own title bar (新对话 and 历史 by WeChat's capsule), the welcome screen, replies, confirm cards, links, suggested questions, and hold-to-speak when the speech plugin is on.
- `pages/history`: the chats on this phone, grouped by day; open, delete, delete all.
- `agent/`: the skill for WeChat's AI (see above); `scripts/check-skill.js`: its contract check; `images/`: the fox and the icons.
- `pages/accounts`, `pages/spending`, `pages/payees`: balances, spending by category and saved payees, the pages WeChat's AI cards open (also reachable from anywhere else).
- `pages/link`: entering the code.
- `pages/confirm`: what was planned, and how to confirm it in the bank app; opened with only a plan id, it reads the plan again and says if it was already confirmed.
- `pages/settings`: the server address, the language, unlinking, and what WeChat's AI did recently.
- `pages/web`: the bank app in a web-view, used only over https.

The bank's side is `backend/app/api/miniprogram.py` (linking, chat, places, a plan's status) and `backend/app/api/miniprogram_skill.py` (the skill's interfaces), tested in `backend/tests/test_miniprogram.py`.

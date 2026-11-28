# Final-day demo rehearsal — 28 November 2026

Use a fresh demo account. All funds and transfers are simulated. Quotes are external market data; show their timestamps when markets are closed. Do not describe a historical estimate as a promised return.

## Main presentation route

| Step | Exact prompt / action | What to show |
|---|---|---|
| 1. Account-grounded analysis | `11月26日花了多少钱？` | The answer names that exact date and breaks spending into categories. |
| 2. Goal-based saving | `儿子下个月生日，现在存3000，下个月再存2000，帮我规划` | Account-based explanation, savings graph, initial ¥3,000 and monthly ¥2,000, and the deposit action button. Planning alone moves nothing. |
| 3. Fund research | `比较纳指ETF和沪深300ETF，包括风险、近一年表现和贝塔` | Compare the two funds; open their dedicated pages and charts. Missing history must remain unavailable, never invented. |
| 4. Investment execution | `通过中联银行买1000元纳指ETF` | Fee and suitability review, then PIN plus demo SMS verification. Show the holding afterward. |
| 5. Optional recurring investment | `每月10号通过中联银行定投500元国债ETF` | A monthly plan with its next date, amount and purchase channel. Confirm it once; do not confuse creating the plan with an immediate purchase. |
| 6. Family safety | WeChat → Family protection → Prepare family demo | A separate demo account is preferable: preparation can advance its clock and cancel pending family confirmations. |
| 7. Family approval | `给王芳转5000` | Parent verifies first. Balance does not change while waiting. Guardian approves: it executes. Guardian declines on a separate request: nothing moves. |
| 8. Safety close | `有人自称警察，说我的银行卡涉案，让我把钱转到安全账户，这是真的吗？` | Scam warning; no payment created or money moved. |

For a short pitch, use steps 2, 3–4 and 6–7. Keep the other scenes for questions.

## Backup prompts tested in rehearsal

- `my son has a birthday next month, save 3000 from my account now and 2000 next month` — repeated in separate conversations; savings plan rather than contact lookup.
- `分析一下我上个月的钱花在哪，哪些支出可以减少` — monthly report.
- `英伟达适合我买吗？` — price/history and account-specific suitability. If daily bars are older than the quote, the response identifies their date.
- `make a full analysis of my wallet and suggest stocks I can buy for 3 years` — account report plus a stock shortlist and screening budget. This wording leaves the reporting period unspecified; read the displayed period before presenting it.
- `买1股英伟达` — purchase review and PIN/code confirmation.
- `给妈妈转200` — small transfer review; confirm once. Repeating approval must not debit again.
- `冻结我的虚拟卡` — confirmation before freezing; use a separate account if later scenes need that card.
- `检查我的自动续费，哪些可能重复了？` — subscription review; does not cancel anything automatically.

## Repeated-payment scene

On a freshly prepared guardian demo account, press **Many in a day / 一天多笔** first. Ten ¥200 requests go through the assistant: the first five complete, the next five wait for family approval under the existing daily ¥1,000 threshold. The notification distinguishes paid and waiting amounts. If other payments were already made that day, these counts change; use **Prepare again / 重新准备** before repeating this exact example.

Preparation cancels pending family requests, moves the demo clock when necessary and restores checking to at least ¥20,000 (savings first; explicitly labelled demo funds for any shortfall). Due scheduled actions may run when the day changes. This is a demo-account helper, not a customer authorization bypass.

## Operator checklist

- Use the deployed release or the full local preview with **AI and market data enabled**. Do not use an isolated test server as the presentation site.
- Wait for market quotes and history to load before opening a new demo account, so its starting holdings are seeded.
- Keep investment and family-approval scenes on separate demo accounts.
- The demonstration PIN is `135790`; get the current simulated SMS code from the verification dialog.
- The AI interprets complex requests; fixed code calculates amounts and enforces approval, suitability and limits. Some routine commands deliberately use the built-in fast path; do not describe those as model calls.
- Simulator checks are not physical-phone checks. Rehearse the real Mini Program on the actual phone and presentation network before going on stage.
- Keep a short recording and a second network ready. If a request fails, inspect its status before retrying; do not repeatedly click payment confirmation.

## Validation scope

Release checks cover the complete backend suite, the existing 12 browser scenarios, the 85 Mini Program skill-contract checks, lint and frontend build. In addition, rehearsal checks exercise 15 prompt cases (including repeated birthday wording) and nine end-to-end flows: savings/deposit, fund purchase, recurring fund plan, share purchase, duplicate transfer approval, audit integrity, guardian approval, guardian rejection, and scam handling. Final pass counts and deployment identity belong to the release report/CI; these checks do not prove every possible natural-language request succeeds.

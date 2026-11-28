# Final-day demo rehearsal — 28 November 2026

Use a fresh demo account. All funds and transfers are simulated. Quotes are external market data; show their timestamps when markets are closed. Do not describe a historical estimate as a promised return.

## Main presentation route — revised after judge feedback

Lead with personalized planning and financial understanding. Foxy / 小狐 sits beside Home in the main menu. Suggested live demo: approximately four minutes, with execution and family safety as optional follow-ups.

| Scene | Exact prompt / action | What to show and explain |
|---|---|---|
| 1. Japan travel goal | `我计划一年后去日本旅行，预算10000元，但还没存钱，请根据我平时的收入和消费习惯帮我制定计划` | Income, average spending over the last three full months, balances and upcoming payments feed the savings plan. Point to the suggested amount and projected-balance graph; open assumptions briefly to show where the amount comes from. |
| 2. Explain the choice | `比较定期存款和灵活存款` | The plan already shows two separate choices: monthly flexible saving, or a lump sum from existing cash into a twelve-month fixed deposit. Explain that zero earmarked savings is not a zero account balance. Later monthly fixed deposits would mature after this trip. For a next-month variant, fixed remains visible but unavailable. Displayed rates are prototype product terms, not market-rate claims. |
| 3. Investment learning | `英伟达适合我买吗？` | Show the short interpretation, price graph and account-fit checks. Explain why a rebound can coexist with a longer downtrend and what evidence would change the view. Historical patterns are not forecasts. |
| 4. Explain risk | Invest → Overview → risk questions; then the instrument's AI view | Distinguish customer C score from product R rating. Show the five answers and scoring bands. Research is available regardless of score; practice trading does not change suitability. |
| Optional: controlled execution | Open the savings plan's deposit button or a product's Buy page | The proposal becomes a reviewable action only when the customer chooses it. Do not spend the main demo on routine transfers. |
| Optional: family protection | On a separate account, create a new guardian invitation, link it, then `给王芳转5000` | Both disclosed permissions activate on accepting a new invitation. Parent verifies; payment waits; guardian approves or rejects. Existing links keep their previous settings. |

Suggested opening: “Foxy turns a customer's goal into a plan grounded in their own finances, explains the trade-offs, and helps them act with control.”

Suggested Chinese opening: “小狐从客户的目标出发，结合真实账户记录制定计划，解释选择背后的依据，再由客户确认执行。”

The Japan example estimates affordable savings; it does not price a Japan itinerary or guarantee the travel budget is sufficient. Use the actual current account figures on screen, not memorized amounts. Live Qwen smoke checks on 28 November returned savings-plan cards for the Japan starter in Chinese and English, a deposit-comparison card for the Chinese comparison prompt, and a market-analysis card for “Does Nvidia fit my account?”. Rehearse again on the presentation network; these checks do not guarantee every phrasing. Keep the earlier birthday case below as a fallback.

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

Release checks cover the complete backend suite, the browser scenarios, the 85 Mini Program skill-contract checks, lint and frontend build. In addition, rehearsal checks exercise 15 prompt cases (including repeated birthday wording) and nine end-to-end flows: savings/deposit, fund purchase, recurring fund plan, share purchase, duplicate transfer approval, audit integrity, guardian approval, guardian rejection, and scam handling. Final pass counts and deployment identity belong to the release report/CI; these checks do not prove every possible natural-language request succeeds.

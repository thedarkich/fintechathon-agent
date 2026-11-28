# Foxy at the FinTechathon finals

**Team Callisto · Central Union Bank · 17 slides**

[中文现场版](../submission/decks/foxy-zh-live.pdf) · [中文提交版](../submission/decks/foxy-zh-submission.pdf) · [English pitch](../submission/decks/foxy-en-live.pdf)

## Opening

“I want to go to Japan in a year. I know the trip costs ¥10,000. What I don’t know is how much of my next paycheck I can afford to save.”

Open Foxy in a fresh demo account. Start with what the customer sees, then explain how the bank calculated it.

## Presenter cues

| Slides | On screen | What to say or show |
|---|---|---|
| 1–4 | Customer and bank context | A monthly balance tells a customer what they have today. Planning a trip also requires knowing what usually comes in, what goes out and which bills are due. |
| 5–8 | Product and architecture | Foxy interprets the goal. Bank code calculates the figures from the customer’s ledger. A read-only adviser explains the choices. Each action has its own approval rules. |
| 9 | Japan trip, live | Show salary, recent average spending and spare cash. For the example account, ¥10,000 over 12 months rounds up to **¥834 per month**. Compare the flexible plan with the lump sum required to fund a one-year fixed deposit today. Point to the balance projection and the withdrawal terms. |
| 9, optional follow-up | Invest → Overview | Ask whether Nvidia fits the account. Show the trend alongside cash and concentration. After a confirmed simulated purchase, the customer can see Nvidia by name, value and weight in the holdings list. |
| 10–12 | Confirmation and WeChat | Open one review card. Show its exact terms and who must confirm. A linked Mini Program can show Foxy’s reply and direct the customer back to the bank for approval. |
| 13 | Release evidence | **1,633 backend tests, 19 browser scenarios, 85 WeChat skill contract checks.** The planner’s catalogue contains **81 registered actions**. |
| 14–17 | Prototype boundaries, next steps and team | The bank and broker use simulated funds. Propose a small bank pilot to measure whether customers understand the trade-offs and complete a plan they can afford. |

Use the figures on the current account when presenting. The fixed option on slide 9 assumes the simulated 5% one-year rate and sufficient cash after commitments and reserves. Historical stock prices and projected interest serve different purposes.

## Evidence for questions

- The November 28 application release passed all three automated check jobs. [GitHub run for abae04d](https://github.com/thedarkich/fintechathon-agent/actions/runs/46155116359)
- The separate November 21 Qwen evaluation completed 65 of 65 team-authored multi-turn tasks. On the held-out set, 51 of 52 requests passed. [Judge-style evaluation](eval/report-judge-model.md) · [Held-out results](eval/report-heldout2-model.md)
- Rehearsal prompts, alternate routes and guardian setup are in the [demo guide](DEMO_DAY.md). The [Chinese Q&A](QA.zh.md) contains supporting discussion.

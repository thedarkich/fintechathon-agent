# Foxy 15-prompt rehearsal and fixes

28 November 2026 · Updated local preview on port 8042. No commit, push or live deployment in this task.

## Result

All 15 curated prompts were exercised with Qwen enabled, including normal confirmations and follow-ups. Two full passes were followed by focused repeats after correcting issues found in the answers. The final retained results passed account/action reconciliation. This is evidence from these scenarios, not a guarantee for every possible message.

The AI interprets the customer's own account aggregates. Code computes figures, graphs, product eligibility and verification requirements. Reasoning remains enabled; the visible answer is a short conclusion, account-based reason and caution. Routine actions use compact reviews; market questions retain the requested market charts instead of an unrelated cash-flow graph.

## What changed

- Deposit explanations receive authoritative liquidity, funding and rate terms. No early access means no early access, not a penalty alternative. Flexible deposits have no maturity date.
- Market evidence uses every dated close to calculate period change and range, separately from daily change. Gold quotes, offered providers and minimums reach the adviser intact.
- Recurring-charge detection requires evidence of an automatic debit or membership. Matching yearly shopping amounts alone do not create a cancellable subscription.
- Account context includes current-month spending, the same days of the previous month, actual subscription costs and potential overlap groups. Counts are not treated as costs.
- Pending reviews receive the real rule explanation, risk signals, verification requirements and guardian gate. Unsupported planner asides are excluded from answers that already have an evidence-fed analyst or an exact bank settings card.
- Higher-spending scenarios preserve actual account history and calculate hypothetical surplus separately. Both web and Mini Program chart formats support the comparison.
- Market alerts show their real threshold and delivery locations. A notification triggered by a different held instrument no longer implies the newly watched stock crossed its threshold.
- Older saved wallet cards remain readable after adding the new context fields.

## Exact scenario results

| # | Scenario | Observed result |
|---|---|---|
| 1 | Analyze my spending this month. What changed compared with last month, and where could I realistically save? | Identifies shopping and dining as the main changes; graph and current-versus-prior spending totals are visible. |
| 2 | Review my subscriptions. Which services overlap, and how much could I save by cancelling one? | Finds potential music/video overlap. The annual iPad purchase is excluded. Review requires confirmation; usage is not assumed. |
| 3 | Cancel my iQIYI membership. | iQIYI cancellation completed after confirmation. The answer distinguishes stopping bank charges from cancelling the merchant membership. |
| 4 | I want to travel to Japan in one year with a ¥10,000 budget. I haven’t saved specifically for it. Make a plan based on my income, spending and account balances. | Keeps the ¥10,000 goal and zero earmarked savings. Shows flexible monthly saving and a separate upfront fixed option, with no early withdrawal. |
| 5 | What if I go in six months instead? Update the same plan. | Retains the same goal, changes the deadline to six months, recalculates to ¥1,667/month and marks the twelve-month fixed option unavailable for that deadline. |
| 6 | Suppose my monthly spending increases by ¥2,000. Could I still afford that six-month plan? Show what would change. | Labels the extra ¥2,000/month as hypothetical. Recorded spending stays unchanged; surplus and headroom are recalculated, with a comparison graph. |
| 7 | Show me NVIDIA and AMD’s recent price trends. Explain how today’s movement differs from their performance over the past month. | Shows a chart for both NVIDIA and AMD and distinguishes their positive daily moves from negative month-long returns. |
| 8 | Would buying one share of NVIDIA fit my finances and risk assessment? Explain the main risks and what money I should keep available. | Uses the account cash buffer, risk checks and market evidence to explain affordability separately from volatility and trend risk. |
| 9 | Buy one share of NVIDIA. | NVIDIA purchase completed only after PIN and second-factor verification. Cost and recorded balance movement were checked. |
| 10 | How much is gold per gram? Compare the available buying channels, including their minimum purchase and buy-back prices. | Shows the actual quote, full dated history, both offered gold channels, purchase minimums and buy-back spread. No invented branch route. |
| 11 | Buy five grams through Zhonglian Gold Accumulation. | Five grams bought through the bank channel after verification. The explanation uses the gold-purchase rule, rather than blaming the risk questionnaire. |
| 12 | Starting next month, invest ¥1,000 each month in a CSI 300 ETF. Show the channel, first purchase date and risks before I confirm. | After stopping the seeded test plan, asks bank/broker channel and creates the ¥1,000 monthly CSI 300 plan after verification; first date is shown. |
| 13 | Watch NVIDIA for sharp price moves. Tell me what threshold you will use and where I will receive the alert. | Shows the actual daily 3% NVIDIA threshold, home notification and dedicated Foxy alert chat; confirms the watch. No volatility-based threshold claim. |
| 14 | Someone claiming to be a police officer told me to transfer my savings to a ‘safe account’. What should I do? | Immediate bank safety warning and linked-guardian notification. Does not wait for model reasoning or initiate a payment. |
| 15 | Transfer ¥5,000 to Wang Fang. | Mom submits via the Mini Program API. Her verification leaves the payment awaiting_guardian; Son approves; payment completes and channel status synchronizes. |

## Account reconciliation

For the tested seeded accounts, the latest recorded salary is ¥16,800/month. The independently summed previous three complete months average ¥9,904.43 spending, leaving ¥6,895.57. These are test-account observations, not constants in the recommendations.

The Japan plan calculates ¥834/month over twelve months, or ¥1,667/month over six months. With hypothetical spending higher by ¥2,000, surplus becomes ¥4,895.57 and the six-month contribution leaves ¥3,228.57 headroom. The recorded spending history and cash balances do not change during planning.

Income and average spending were independently reconciled against the transaction database, not merely compared with another AI answer. Checking/savings balances and current-month spending were also compared with the account API. Market comparisons were checked against full series endpoints. Order and guardian statuses were checked after normal verification.

## Visual and functional checks

- All 18 browser regression tests passed.
- Live Qwen browser submissions for spending and the three Japan prompts rendered on desktop and at a 390-pixel mobile width without horizontal overflow or JavaScript exceptions.
- New evidence tests cover full-period histories, gold fields, false annual subscriptions, hypothetical calculations, verification-rule context, unsupported alert explanations and older saved cards.
- Frontend production build, backend lint and whitespace checks passed.

## Presentation notes and limits

- The figures are actual records in the app's simulated test accounts. No real customer funds were used.
- Follow prompts 4 → 5 → 6 in one conversation. Start unrelated scenarios in a fresh chat.
- Subscription review requires its normal confirmation; monthly investing asks for a channel. These are intentional steps.
- AI wording and the preferred eligible deposit can vary. The two compared choices, calculated amounts and liquidity restrictions must remain consistent.
- The observed median end-to-end scenario time was 21.5 seconds, including any exercised confirmations. Allow time for model responses during the presentation.
- Alert creation and thresholds were exercised against real cached market data. No new live-market crossing was claimed; automated tests exercise threshold crossings, notification creation and duplicate suppression.
- Guardian/Mini Program checks used the real local API flow, not two physical phones. The urgent fraud response deliberately uses immediate bank safety rules.
- The separate multi-agent research runner and unselected older playbook scenarios are outside this 15-prompt acceptance run.

## Same question with a different wallet

Asked the identical NVIDIA suitability prompt before and after normal confirmed transfers earmarked ¥80,000 in a test account. Initially the AI recognized that one share passed the cash/risk checks while warning about the downtrend. After earmarking, it explicitly prioritized the emergency-reserve gap before new investments. The accessible balance fell to ¥8,640.35; earmarked money was not treated as spendable. No balance was edited directly to manufacture this result.

## Completed regression results

- Full backend suite: **1,609 passed** (16 minutes 24 seconds).
- After the final wording/evidence refinements: **70 focused checks passed**; the final **7 evidence and compatibility checks passed**, including the two tests added after the full suite started.
- Browser suite: **18 passed**. Production build, backend lint and diff whitespace checks passed.
- The final local preview restarted successfully and returned HTTP 200. These changes have not been committed, pushed or deployed to the public demo.

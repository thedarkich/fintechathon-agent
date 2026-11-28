# Foxy playbook rehearsal — 28 November 2026

Local preview, port 8042. Changes in this rehearsal are **not committed, pushed or deployed**.
Source: the user's `Foxy_Demo_Playbook_EN.docx`. Red = 11, yellow = 6, normal = 11.
Both orange scenarios (03 and 04) were excluded. All 28 remaining prompts were submitted verbatim.
Follow-ups used the preceding conversation. Test accounts and simulated funds were used throughout.

## What changed

- Qwen reasoning is explicitly enabled locally with a bounded 2,048-token thinking budget. Final answers still pass strict schemas; hidden reasoning is not displayed or retained. Thinking-mode JSON fences are accepted without extracting JSON from arbitrary prose.
- A separate read-only savings analyst receives the customer's calculated income, historical spending, surplus, balances, commitments, reserve, goal and eligible deposit projections. It recommends an eligible option and explains the trade-off in three short fields. It cannot change the figures, open an account or move money.
- The Japan answer shows account figures, the monthly calculation, a graph, and flexible/fixed cards. Fixed means an upfront deposit from existing cash; monthly deposits are not falsely credited with a full year's fixed interest. A six-month deadline leaves the one-year fixed option visible but unavailable.
- Market interpretation receives calculated risk, concentration and cash-buffer figures, not merely pass/fail booleans. Research remains read-only.
- Fixed “idle funds” accidentally matching the manager “E Fund”; clarified wealth-product matching in the AI instructions.
- Fixed English medical-insurance phishing detection, including text spanning image lines. A real Qwen image-reading test subsequently produced a scam warning and a guardian alert.
- NVIDIA + AMD now get separate price-history graphs, rather than two quotes and only NVIDIA's graph.

## Rehearsal results

“Pass” below is scoped to the checks described; it is not a claim that every paraphrase or real device was tested.

| ID | Priority | Result | Evidence / demo preparation |
|---|---|---|---|
| 08 | Red | Pass | Exact one-year Japan wording produced zero already saved, a ¥10,000 target, twelve months and two funding options. Real Qwen savings recommendation verified; bilingual desktop/mobile browser checks passed. |
| 08A | Red | Pass | Exact six-month wording returned a Qwen recommendation for flexible saving; fixed maturity is too late and its action is unavailable. |
| 09 | Red | Different from old playbook | AI returns a read-only savings plan. It does not silently create the older automatically topped-up reserve. Use the explicit review action if opening a deposit is part of the presentation. |
| 10 | Red | Pass: review | Salary/trip allocation produced a confirmation card using income and upcoming account commitments. No unconfirmed debit. |
| 11 | Red | Pass: revision | Same conversation changed the Shanghai allocation to ¥4,000 and recalculated disposable money; remains subject to confirmation. |
| 15 | Red | Pass after fix | Actual Qwen selected `wealth_recommend` with the amount and one-year horizon. Products are filtered by the customer's risk profile. |
| 16 | Red | Pass | Gold quote and purchase channels returned with source/quote information. |
| 16A | Red | Pass | Five grams of accumulation gold reviewed, PIN/code verified, and simulated purchase completed. |
| 17 | Red | Pass after fix | Exact NVIDIA/AMD prompt returned AI source and two labelled closing-price charts. |
| 18 | Red | Partial | Real Qwen market interpretation succeeded with concise conclusion, reason and watch point. Separate TradingAgents research returned `RESEARCH_UNAVAILABLE` on this local server; do not present that runner as tested. |
| 19 | Red | Pass after setup | Fresh demo accounts already hold this recurring plan. Stop the existing plan first. Qwen then asks for the channel; bank channel and confirmation created ¥1,000 monthly investing with first purchase on 11 December. |
| 05 | Yellow | Pass | Spending report showed category breakdown and month-over-month drivers, not just totals. |
| 13 | Yellow | Pass | Real map search returned four results, correctly located in Nanshan; Amap and OpenStreetMap responded. |
| 20 | Yellow | Pass, split verification | Exact prompt created and confirmed a $140 price alert. Quote crossing, notification delivery and alert-chat creation were verified with controlled market fixtures, not by fabricating a live price move. |
| 20A | Yellow | Pass, split verification | Exact prompt created and confirmed sharp-move watching. Trigger/deduplication/chat delivery covered by controlled fixtures. |
| 24 | Yellow | Pass | Scam warning reached a linked guardian. Guardian paused payments; a subsequent transfer was blocked. This urgent scam path deliberately uses immediate bank checks. |
| 25 | Yellow | Pass after fix; channel limitation | Real Qwen read a synthetic English insurance-phishing image through the Mini Program photo-check API; warning and `photo_scam` guardian alert verified. Exact text prompt also tested. General web receipt upload is not a substitute for the Mini Program photo-check flow. |
| 01 | Normal | Pass | ¥200 transfer with living-expenses note completed after confirmation. |
| 02 | Normal | Pass | PIN/code confirmation created the ¥3,200 monthly rent schedule for 1 December, without sending it immediately. |
| 06 | Normal | Pass | Subscription list and review reached confirmation and completed. |
| 06A | Normal | Pass | Same-chat iQIYI cancellation completed after confirmation. |
| 07 | Normal | Pass | Virtual-card review explicitly showed a ¥500 daily limit; card creation completed. |
| 12 | Normal | Date caveat | Reserve and flower/cake scheduling worked, but the demo contact's birthday is 2 January while the prompt says next month. Do not rehearse this wording as an exact date match. Use “upcoming birthday” or provide the intended date explicitly and check the card. |
| 14 | Normal | Pass after completing search | Loaded the map results as the UI does, then the same-chat “second one, tomorrow 7 pm, two people” produced a confirmed simulated booking. Restaurants are not actually contacted. |
| 21 | Normal | Pass at channel/API level | Linked a Mini Program token, sent the exact prompt through that channel, confirmed in the bank app, and checked the completed channel status. Not a physical-phone acceptance test. |
| 22A | Normal | Pass | Small transfer completed with ordinary confirmation. |
| 22 | Normal | Pass | New/mismatched payee required purpose and stronger verification; the transfer remained delayed. |
| 23 | Normal | Pass after prerequisite | After actually verifying the preceding delayed transfer, the exact cancellation prompt completed. Asking before confirming correctly found no executed transfer to cancel. |

## Evidence and limitations

- 265 focused backend checks passed, followed by 60 focused checks after advice-validation changes and 60 after the multi-company chart change. These runs overlap; they are not a unique combined test count.
- Browser regression suite: 17/17 passed. Frontend production build, code checks and whitespace checks passed.
- Separate real-Qwen browser checks passed for Chinese and English Japan cards at desktop and phone widths. Both contained validated AI recommendations, account facts, the graph and two deposit cards.
- Initial rehearsal exhausted the default hourly model-call allowance. Affected AI scenarios were rerun after increasing the **local** allowance to 120 calls/hour. The live server configuration was not changed.
- Some straightforward follow-ups and urgent scam checks intentionally use bank rules. Reports record these separately from Qwen-backed responses.
- AI explanations remain optional and may fall back to the factual cards after provider timeout, budget exhaustion or rejected output. Reasoning improves the analysis; it is not a guarantee that every future answer will be correct.
- The separate research runner, physical Mini Program phones, and live-market alert crossings remain outside completed acceptance. No production deployment was performed.

## Recommended presentation order

1. Lead with 08, then 08A: show account facts, monthly saving, graph and the liquidity/maturity trade-off. Allow time for AI analysis before speaking over it.
2. Use 17 then 18 for prices and financial learning. Show the functioning chart/Qwen interpretation; avoid the unavailable external runner.
3. Use 24 and the Mini Program photo-check flow for two-account protection. Link the guardian before starting.
4. Keep transfers as a short illustration of confirmation and protection, not the centre of the presentation.

Provider reference: [Alibaba Cloud thinking-mode documentation](https://www.alibabacloud.com/help/en/model-studio/deep-thinking).

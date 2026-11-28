# Account-based assistant rehearsal — 28 November 2026

Local development verification; these changes have not been deployed by this task.

## Behavior

Financial chat responses share the customer's own account aggregates: income, three full months of spending and category patterns, accessible cash, reserved/fixed funds, upcoming payments, subscriptions, goals, recurring investing, deposit maturities, portfolio risk and assessment validity. The snapshot identifies unavailable external-account/debt information and treats future income and valuations as uncertain.

The AI produces a short recommendation, reason and caution. Code supplies graph geometry, exact figures, eligible options and confirmation controls. Additional records expand on demand. Savings and stock-analysis visuals retain their specialized layout with the same financial context. Mini Program responses use the existing shared chart format.

The action planner remains separate from the read-only adviser. The adviser cannot alter amounts, execute a plan or override verification. Customer data is owner-scoped; raw merchant notes, account identifiers and credentials are not passed to it. Reopening a conversation reuses the stored answer.

## Actual Qwen checks

| Scenario | Observed result |
| --- | --- |
| Spending analysis | Identified the recent shopping/dining increase against historical averages; showed the spending chart and cash-flow basis. |
| Subscription review | Put subscription savings in context of larger spending changes; did not claim pending changes were completed. |
| Salary plus Shanghai trip | Used the already allocated trip/saving amounts and remaining period; did not subtract the trip twice after correction. |
| Wealth-product comparison | Compared supplied products against the account/risk facts and selected an existing product code. |
| Wallet plus stock shortlist | Returned a wallet assessment and a supplied candidate; after correction, did not treat last-close prices as blocked demo orders. |
| Laptop affordability | Compared the requested amount with liquid funds, bills, emergency reserve and historical surplus. |
| Transfer review | Described the impact of the pending request and retained confirmation; did not execute it. |
| Same investing question, cash reserved | Recommended closing the emergency-buffer gap before increasing investments. Test setup moved funds through normal confirmed account/reserve actions. |
| Same investing question, normal balance | Recognized capacity for a modest increase, with portfolio/risk-assessment caveats. |
| Japan, one year, target ¥10,000, saved ¥0 | Preserved both choices: flexible monthly saving and an upfront fixed deposit. Browser test checked both buttons without opening a deposit. |

English and Chinese spending cards were exercised with real Qwen responses on desktop and mobile. No horizontal page overflow or browser exceptions were observed in those checks. Extra account figures were collapsed initially and could be expanded.

## Regression evidence

- Full backend run: 1,600 tests, initially 1,587 passed and 13 failed. The failures were assertions about call counts/order or the old savings-button position. Updated assertions distinguish planning from advice, check both calls release database locks, and check the new nested deposit choices and their persisted history.
- All affected test modules then passed: 42 tests.
- The final wallet/planner/savings/investment-focused run passed: 66 tests, including four new checks added after the full run. Checks cover cross-customer isolation, differing wallet states, factual-number validation, one bounded prose correction, blocked-product exclusion, unchanged pending transfers and Mini Program graph/confirmation ordering.
- Browser regression suite: 18 passed, including the new wallet-card confirmation test.
- Frontend production build and backend lint passed.

## Limits and failure handling

Early real-model checks exposed incorrect closed-market wording, an incorrect remaining-budget comparison and unsupported numeric restatements. Corrected context and instructions were retested. A bounded correction attempt is allowed for unsupported numeric prose; rejected/unavailable output falls back to clearly labelled bank-calculated figures, never fabricated advice. A provider timeout was observed during an intermediate retry; later stock-shortlist verification succeeded. Provider availability and latency remain external dependencies.

These are local AI/API/browser checks. They do not certify every possible prompt, live deployment, or a physical-phone Mini Program session. Financial checks and customer confirmation remain in force.

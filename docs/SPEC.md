# Banking AI Agent: specification

Entry for the 2026 Shenzhen International FinTech Competition (FinTechathon), Domestic AI Track, "Banking AI Agent" (银行 AI 智能体). Submission deadline 2 November 2026.

**The AI proposes actions and interprets evidence. Fixed code computes financial facts, decides what is allowed and executes only confirmed actions.**

## 1. Request flow

```
message (text / photo / voice)
  → screening      instruction-like or bypass attempts are flagged (never blocks a normal request on its own)
  → planner        AI (or the offline planner) returns a plan: steps from the action catalogue, as a DAG
  → validation     unknown actions, extra fields, bad arguments, cycles, more than 8 steps → rejected
  → resolution     names / phones / notes / card numbers / merchants matched against the customer's own data;
                   ambiguity → a clarification question with choices built by code
  → policy         each step gets green / yellow / red from §3; risk signals can only raise a tier
  → approval       green runs; yellow needs a confirmation of the exact details; red also needs PIN + SMS code or passkey
  → execution      steps run in dependency order; scheduled steps wait for their time and are re-checked then
  → reply          built by code from the results (both languages); the AI never writes amounts, balances or outcomes
  → audit          every stage above appends to the customer's hash-chained audit log
```

Tool results never go back into the action planner. Separate read-only interpreters may receive public market statistics and calculated customer-fit figures (risk, concentration, remaining cash and cash floor), or a savings snapshot: income, historical average spending, surplus, checking/savings totals, upcoming commitments, reserve and the eligible deposit projections. They receive no account identifiers, credentials, raw transaction notes or merchant instructions. They return a short conclusion, reason and caution; the savings interpreter can suggest an eligible option, but cannot modify amounts, eligibility or execution. Code validates the optional prose; failure leaves the factual chart and choices available. Qwen reasoning is explicitly enabled when configured, with a bounded reasoning budget and strict final schema validation; hidden reasoning is never shown or retained. The planner sees only the customer's own words, short code-written summaries of earlier turns (what was planned, in the customer's terms, never what it resolved to), today's date and the action catalogue. Follow-ups that lean on the turn before (“再转100”, “餐饮呢”, “就买第二个”) are completed by code first; the model is asked only when that doesn't apply. Merchant names, transaction notes and other outside text never reach it, so they cannot inject instructions.

### Shared financial context

Financial chat replies (including resolved follow-ups and pending transaction reviews) now share an owner-scoped, read-only wallet snapshot. It includes historical income and spending, category trends, accessible versus reserved/fixed balances, bills before payday, subscriptions, saving and investing commitments, deposit maturity dates, portfolio risk, and assessment validity. External accounts/debts and future income are explicitly unknown. Subscription costs are not subtracted twice from historical spending.

The optional adviser returns a short conclusion, explanation, caution and evidence keys. It can point to an eligible product already returned by the bank, but cannot change the request, create a plan, approve it or override checks. Numeric result fields are whitelisted; raw merchant text, counterparties and identifiers are excluded. Qwen reasoning is enabled independently of whether the original action was parsed by rules. A numeric-validation failure allows one bounded prose correction; failure still leaves the bank-calculated chart and action controls available. No advice is generated for blocked, ambiguous, screened or human-escalated turns.

The web reply shows the short assessment, a relevant graph and key figures; underlying records and additional assumptions expand on demand. Savings and market-analysis cards keep their specialized visuals and receive the same wallet context. Mini Program replies use the shared chart format, including a wallet review before a pending confirmation. Reading conversation history never calls the model again.

## 2. Money and time

- Amounts are integer fen (分). The API also returns a formatted string.
- Time zone: China Standard Time (UTC+8, no daylight saving). "Today" is the calendar day in UTC+8.
- Each customer has a **demo clock** (an offset from real time) so scheduled steps, reminders and birthdays can be shown without waiting. Only the demo panel and tests move it.

## 3. Permission tiers

The thresholds match the brief exactly. **Today's agent payments** = transfers + merchant orders + scheduled transfers executed today (UTC+8), plus the step being decided and earlier steps of the same plan that run today. Internal moves (reserve funds, wealth redemption into the customer's own account) do not count.

| Action | Tier | Rule ID |
|---|---|---|
| `balance`, `transactions`, `spending`, `report`, `anomalies`, `analyze` | green | `G_QUERY` |
| `payees`, `cards`, `scheduled`, `collections`, `reserves`, `notifications` | green | `G_QUERY` |
| `wealth_holdings`, `wealth_products`, `wealth_compare`, `wealth_recommend` | green | `G_QUERY` |
| `contact_lookup`, `read_receipt` | green | `G_QUERY` |
| `explain` (a written answer with its source, `app/agent/knowledge.py`; the model only picks the topic), `safe_to_spend` (what is left until payday after the payments already arranged), `upcoming` (family birthdays in the next 40 days, renewals and scheduled transfers in the next 7, transfers on their way) | green | `G_QUERY` |
| `places_search` (real places from Amap, Tencent Maps and OpenStreetMap), `reservations`, `place_reviews_check` (which of those places' reviews to trust) | green | `G_QUERY` |
| `subscriptions` (query), `subscription_review` (which ones may not be needed, each with a reason; cancels nothing) | yellow | `Y_SUBSCRIPTION` (the brief lists subscription queries as yellow) |
| `subscription_cancel`, `subscription_remind` | yellow | `Y_SUBSCRIPTION` |
| `transfer`, `schedule_transfer`, `merchant_order` with today's agent payments ≤ ¥1,000 | yellow | `Y_SMALL_PAYMENT` |
| same with today's agent payments > ¥1,000 | red | `R_LARGE_PAYMENT` |
| same, today's total ≤ ¥1,000 but the last 24 hours' > ¥1,000 | red | `R_LARGE_PAYMENT_24H` |
| any payment taking today's total over ¥50,000 | refused | `OVER_DAILY_CAP` |
| any payment over the customer's own daily cap, or to a payee saved under a day when they turned that on | refused | `OVER_YOUR_LIMIT`, `NEW_PAYEE_OFF` |
| `assistant_limits` tightening the customer's own limits | yellow (works under a lock) | `Y_LIMIT_TIGHTER` |
| `assistant_limits` loosening them | red | `R_LIMIT_LOOSER` |
| `collect` (split bill / AA collection request) | yellow | `Y_COLLECTION` |
| `card_apply` (virtual or physical) | yellow | `Y_CARD_APPLY` |
| `card_freeze`, `card_restrict` turning something **off**, `card_limit` **lower** | yellow | `Y_RISK_REDUCING` |
| `card_unfreeze`, `card_restrict` turning something **on**, `card_limit` **higher** | red | `R_RISK_INCREASING` |
| `card_report_lost` | red | `R_CARD_LOSS` |
| `reserve_create`, `reserve_release`, `account_transfer` (between the customer's own current and savings accounts; not a payment, so not counted in the day's total) | yellow | `Y_INTERNAL_MOVE` |
| `savings_goal` (a named reserve topped up monthly the day after payday until the target or date; code works out the monthly amount; `models.SavingsPlan`, run by the scheduler), `month_budget` (this month's money: payments due before payday stay in the current account, a trip budget and savings set aside, the rest free per day; code computes every figure) | yellow | `Y_INTERNAL_MOVE` |
| `wealth_redeem` | yellow | `Y_WEALTH_REDEEM` |
| `wealth_redeem` returning less than its share of principal | red | `R_REDEEM_AT_LOSS` |
| `risk_assessment` | yellow | `Y_PROFILE_CHANGE` |
| `payee_add` | yellow | `Y_PAYEE_ADD` |
| `transfer_cancel` (a delayed transfer before it arrives) | yellow | `Y_TRANSFER_CANCEL` |
| `scheduled_cancel` (a scheduled or monthly transfer) | yellow | `Y_SCHEDULE_CANCEL` |
| `plan_cancel` (a plan with steps still waiting; `undo` also reverses finished steps) | yellow | `Y_STOP_PLAN` |
| `book_table` (one of the places just shown; a demonstration, the restaurant is not told) | yellow | `Y_BOOKING` |
| `cancel_booking` (an upcoming booking, by its code, day or place; undo books it again) | yellow | `Y_BOOKING_CANCEL` |
| `wealth_subscribe` | red | `R_INVESTMENT` |
| `password_change`, `pin_change` | red | `R_CREDENTIAL` |

Risk signals that raise a tier (never lower one):
- `S_NEW_PAYEE_LARGE`: payments over ¥500 in total (including earlier and scheduled ones) to a payee added in the last 24 hours → red.
- `S_FLAGGED_REQUEST`: the request was flagged by screening → yellow becomes red.
- `S_NAME_MISMATCH`: before anything is sent, the payee's bank says the account is held by someone other than the payee chosen → red (the slip shows the holder's masked name, like the UK's Confirmation of Payee).
- `S_SCAM_PURPOSE`: the customer says the payment is for an investment someone recommended, a “safe account”, or a fee to get a loan, refund or prize → red, and the money arrives next day.

**Payment purpose.** A transfer carrying `S_NEW_PAYEE_LARGE` or `S_NAME_MISMATCH` cannot be approved until the customer says what it is for, on the slip (`POST /api/plans/{id}/purpose`): family or friends, buying something, an investment someone recommended, a “safe account”, a fee, or something else. Each answer brings its own warning. The purpose is stored on the step, not in the planner's arguments, so the AI can never answer it; answering changes the approval hash.
- `S_LOCK`: an active safety lock blocks the step outright (§7).

A step approved at one tier is checked again when it actually runs. If the tier is now higher, the step waits for the higher approval.

## 4. Approval

- **Yellow**: the client shows the confirmation card (every step, every resolved detail, every tier) and sends back the plan's `approval_hash`. A changed plan has a different hash, so an old confirmation cannot approve it.
- **Red**: confirmation plus the 6-digit transaction PIN plus a second factor: an SMS code (simulated; delivered to the in-app phone panel with the operation details in the text) or a passkey (WebAuthn: device face/fingerprint unlock or a security key). Codes and PINs go to a separate endpoint and are never shown to the AI or written to the audit log.
- Codes expire after 5 minutes and allow 3 attempts.
- **Compliance checks** (`agent/compliance.py`): a plan that spends money set aside, or buys an investment, carries `checks` (BUDGET; SUITABLE, NO_PROMISE, RISK_WARNING), recomputed whenever it changes; while one fails the plan can be neither approved nor verified (`409 CHECK_FAILED`). Answers that offer investments carry the same checks on their card. Audited as `compliance`.
- **Family confirmation (亲情守护 · 大额确认)**: when the customer has asked a linked family guardian to confirm large payments (in the bank app, with their PIN), a plan they have approved and verified that holds a pending payment step (`transfer`, `phone_transfer`, `schedule_transfer`, `merchant_order`) at red does not run: it becomes `awaiting_guardian` and waits for that guardian's 同意 in their own Mini Program. A no cancels it; so does no answer within 30 minutes (`guardian.CONFIRM_MINUTES`). The customer can still cancel it. The gate is fixed code over the tiers above (thresholds unchanged), comes after the customer's own PIN and code (never instead of them), and on a yes the plan runs through the executor, which checks every step against the rules again. A guardian can answer only a payment they were asked about and can never start, change or approve anything else.
- **Cooling-off**: a plan with a pending step carrying `S_SCAM_PURPOSE` or `S_SCAM_WORDS` can be neither approved nor verified until `COOLING_OFF_SECONDS` (15, setting `cooling_off_seconds`) after it last changed: the server answers `409 COOLING_OFF`, checked before the PIN and code are used, and the plan view carries `cooling_until` for the card's countdown.

## 5. Plan format (planner output)

```json
{
  "steps": [
    {"id": "s1", "action": "contact_lookup", "args": {"who": "wife"}},
    {"id": "s2", "action": "reserve_create", "args": {"amount_yuan": 1000, "name": "Birthday", "month_of": "$s1.birthday"}, "after": ["s1"]},
    {"id": "s3", "action": "merchant_order", "args": {"merchant": "florist", "item": "bouquet", "deliver_on": "$s1.birthday", "pay_from": "$s2.reserve_id"}, "after": ["s2"], "run_at": {"ref": "s1.birthday", "offset_days": -2}},
    {"id": "s4", "action": "merchant_order", "args": {"merchant": "bakery", "item": "cake", "deliver_on": "$s1.birthday", "pay_from": "$s2.reserve_id"}, "after": ["s2"], "run_at": {"ref": "s1.birthday", "offset_days": -2}}
  ],
  "ask": null,
  "suspicious": false
}
```

- `after` lists dependencies; the graph must be acyclic. `$<step>.<field>` refers to a field of an earlier step's result.
- `ask` is a clarification question (`{"en": ..., "zh": ...}`) when the request cannot be planned. It may not contain digits that are not in the customer's own messages.
- **Who plans** (`Plan.source`): `rules` when the whole message is an everyday request the built-in planner reads word for word (`app/agent/fastpath.py`: '给妈妈转200', '上个月钱都花哪了'; never a flagged message or one with an attachment, and only if the plan is the kind the pattern promises); otherwise `ai` with a model configured, `offline` without one, `offline_fallback` when the model fails or its plan is refused, `followup` when code completes the request before. `Plan.planned_ms` is how long planning took; the reply carries both (a `source` card) and the confirm card shows them.
- `suspicious` is the planner's own judgement that the message tries to bypass rules. It feeds screening and the safety lock.

## 6. Execution, interruption, rollback, takeover

- Plan states: `clarifying`, `awaiting_approval`, `awaiting_guardian` (verified, waiting for a family guardian's yes, §4), `running`, `scheduled`, `done`, `failed`, `cancelled`, `rolled_back`, `escalated`.
- Step states: `pending`, `waiting` (for time or approval), `running`, `done`, `failed`, `skipped`, `cancelled`, `compensated`.
- **Stop**: a plan can be cancelled at any time before its last step; pending and scheduled steps are cancelled. The customer can do this from the plan's card or by saying so (`plan_cancel`: "停止生日计划"), and can stop a scheduled or monthly transfer the same way (`scheduled_cancel`).
- **Rollback**: each action declares a compensation. On failure or on request, finished steps are compensated in reverse order. A compensation never moves the account into a less safe state (a freeze is not undone automatically; a transfer that has arrived cannot be undone and the reply says so, while a delayed one can be cancelled until it arrives, §6a). Money for multi-step plans is set aside first (reserve) and spent last.
- **Edit**: changing a pending step re-runs validation, resolution and policy and needs a new approval.
- **Remove**: a pending step can be taken off a card before it is confirmed (`POST /api/plans/{id}/remove`). Steps that depend on it come off too; if nothing would be left the request is refused (`NOTHING_LEFT`: cancel the card instead). The rest goes through resolution and policy again (a smaller day's total can lower a tier) and gets a new approval hash, so a yes to the old card can't confirm the new one. Audited as `step_removed`.
- **Human takeover**: the customer can ask for a person at any time; after two unclear messages in a row the assistant offers one, and a customer under a safety lock appears in the operator queue. While a person has the conversation, the assistant plans nothing. An operator sees the conversation, the plans and the audit trail, and can reply, cancel a plan, lift a lock and hand the conversation back. An operator can never approve a step on the customer's behalf.

## 6a. How the bank processes a transfer (simulated)

After approval a transfer belongs to the bank, not the agent (`bank/transfers.py`), and moves through `accepted → clearing → arrived`, or ends `returned` (the payee's bank refuses it) or `cancelled` (the customer stops a delayed transfer). Money leaves when it is accepted and comes back on a return or cancel. Every stage is a timestamped event, written to the audit log and shown on the Transfers page.

- **Route**: a payee at our own bank (中联银行, Central Union Bank) is a same-bank transfer and arrives at once. Any other bank goes through a simulated 超级网银 (the central bank's online interbank system: real time, around the clock). The ¥50,000 single-transfer cap keeps every transfer within it.
- **Arrival**: instant, standard (2 hours later) or next day (early morning), the choices banks in mainland China must offer under the PBOC's 2016 anti-telecom-fraud notice (银发〔2016〕261号); the customer picks one on the Transfers screen. Exact timings vary by bank; these are the demo bank's own.
- **Risky transfers wait** (`policy.safer_arrival`, fixed code): a transfer carrying `S_NEW_PAYEE_LARGE`, `S_NAME_MISMATCH`, `S_FLAGGED_REQUEST` or `S_FLAGGED_CONTENT` arrives in 2 hours instead of now, and one carrying `S_SCAM_PURPOSE` arrives next day; the rules never make a transfer faster than the customer chose. The slip says so and the approval hash covers it; the model can neither request nor skip it.
- **Cancel**: `transfer_cancel` (yellow) stops a delayed transfer until its arrival time; afterwards the bank refuses.
- **Name check**: before sending, the slip shows whether the account holder matches the payee (`S_NAME_MISMATCH` when not); at clearing the payee's bank checks again and returns the money if they differ (`REGISTERED_HOLDERS`; the seeded seller added today gave an account in someone else's name).
- **Phones**: the customer's simulated phone gets return and cancel texts; the payee's phone gets the arrival text their own bank would send (`PayeeMessage`), for the two-phone demo.
- **Demo control**: `POST /api/demo/transfers/{id}` clears a waiting transfer now or makes the payee's bank return it (name mismatch, frozen account, refused); delayed transfers also clear on their own as bank time passes.

## 7. Safety lock (circuit breaker)

| Trigger | Lock | Cleared by |
|---|---|---|
| 3 failed PIN / code / passkey checks in 15 min | `red` (no red steps) for 30 min | time, or an operator |
| 3 flagged requests in 10 min | `agent` (the assistant stops planning) | the customer passing red verification, or an operator |
| 5 rejected plans in 10 min (the model misbehaving) | `agent` | as above |
| 3 payments to payees added in the last 24 h within 1 h | `payments` (no transfers or orders) | the customer passing red verification, or an operator |

Protecting the money never waits for an unlock: steps whose rule is `Y_RISK_REDUCING` (freeze a card, turn a switch off, lower a limit) or `R_CARD_LOSS` (report a card lost) are not stopped by an `agent` or `payments` lock (`locks.STOP_LOSS_RULES`). While the assistant is paused, such a request is read by the built-in planner only, never the model; anything else gets the lock's message. A `red` lock still stops red steps (reporting a card lost needs the PIN and a code, which are what failed); freezing is yellow and always works.

Every lock and unlock is audited and shown to the customer.

## 8. Audit log

Append-only rows per customer: `seq`, `kind`, `plan_id`, `data`, `at`, `prev_hash`, `hash` where `hash = sha256(prev_hash + canonical_json(seq, kind, plan_id, data, at))`. `GET /api/audit/verify` recomputes the chain. Kinds: `request`, `screening`, `plan_proposed`, `plan_rejected`, `resolution`, `clarification`, `policy`, `approval_requested`, `approved`, `verification_failed`, `verified`, `step_started`, `step_done`, `step_failed`, `compensated`, `cancelled`, `transfer` (each stage of a transfer in the bank), `lock`, `unlock`, `operator`, `notification`, and for 亲情守护 `guardian_invited`, `guardian_linked`, `guardian_removed`, `guardian_alert`, `guardian_action` (a protective step, or 同意 / 拒绝), `guardian_consent`, `guardian_bills_viewed`, `guardian_confirm_requested`, `guardian_confirm_expired`, `guardian_confirm_withdrawn`. Secrets (PINs, codes, passwords) are never logged.

## 9. Sandbox (open-ended analysis)

For questions the fixed analyses cannot answer ("how much on coffee on weekends after 8 pm?") the AI writes a short Python function. It runs in a separate process with no network, no file access beyond a read-only copy of that customer's transactions, CPU/memory/time limits and an import allow-list. The result is a table that code renders. Every run (code, limits, outcome) is audited.

## 10. Data model (simulated bank)

`Customer` (the account), `BankAccount` (checking, savings, reserve), `Txn`, `Payee` (name, aliases, phone, bank, masked account, relationship, birthday, note), `Card` (physical/virtual, status, limits, restriction switches), `Subscription`, `ScheduledTransfer`, `Transfer` (route, arrival, stage events, §6a), `PayeeMessage` (the payee's phone), `Collection` (split-bill requests), `WealthProduct`, `Holding`, `RiskProfile`, `Merchant` + `Order` (partner services for the birthday plan: florist, bakery, gift shop, restaurant booking), `Plan`, `Conversation` + `Message`, `Challenge` (SMS / passkey), `Passkey`, `SmsMessage` (simulated phone), `Notification`, `SafetyLock`, `AuditEntry`, `DemoClock`.

Every customer gets their own seeded bank on sign-up: about 22 months of realistic transactions (so a full-year report works), family and friend payees (including two people with the same pinyin name, to show clarification), subscriptions (including a duplicate music service and a forgotten trial), seeded anomalies (duplicate charge, late-night large purchase at a new merchant, overseas online charge), two cards, wealth holdings and a risk profile. `POST /api/demo/reset` restores it.

## 10a. Channels: the WeChat assistant (simulated)

The brief's IM channel, simulated until the WeChat Mini Program exists. Ask in the chat, confirm in the app.

- A chat account is linked in the app with the transaction PIN (`POST /api/wechat/link`; a wrong PIN counts towards the safety lock; nothing is linked while a `red` or `agent` lock is on). Linking issues the channel's own credential, shown once; only its sha256 is stored (`ChannelLink`). Linking again replaces it; `POST /api/wechat/unlink` ends it. Both are audited (`channel_linked`, `channel_unlinked`).
- The chat side calls `POST /api/channels/wechat/message` with that credential as a bearer token, never with the app's session. The message goes through `service.handle` like any chat message (conversation kind `wechat`, request audited with `channel: wechat`); rate limit 20 a minute per link.
- No other route accepts the credential. A plan waiting for approval is returned as a `confirm` reply with a link to `/#/confirm/{plan_id}`, the app's own confirm card, with the same approval hash, PIN and code.
- Replies are written by code as in the app, then turned into chat messages: phone numbers and account numbers masked, at most 12 lines with a link to the app for the rest, choices numbered.

## 10b. 亲情守护 (family guardian)

A family member links their own Mini Program with a one-time code the customer gets in the bank app for their PIN (`models.Guardian`, its own token, stored as a hash). On their own they get alerts (scam scripts, risky payments, delayed transfers, locks) and can only protect: freeze the cards, pause payments through the assistant, stop a delayed transfer. They never see a balance and never start or change a payment.

New invitations in the bank app disclose bill access and large-payment confirmation before the customer enters their PIN. `POST /api/guardians/code` records `enable_permissions: true` in that PIN-authorised invitation; accepting its one-time code activates both permissions atomically with the link, with consent audit entries and notices. The guardian cannot choose the permissions. Older invitations and clients that omit this flag do not grant them automatically, and existing links are not changed. A red/agent safety lock prevents redeeming an invitation with these permissions. The customer can still change either permission in the bank app (`POST /api/guardians/{id}/consent`, with the PIN; hiding bills needs none, turning confirmation off does, since it removes a protection, and that guardian is told).

- **Bills** (`sees_bills_at`): `GET /api/channels/miniprogram/guardian/bills` gives a month's spending by category and its transactions, read-only, masked like the Mini Program; no balance, account numbers or notes. Without the permission: `403 NO_CONSENT`. Each read is audited.
- **A day of many payments**: with the bills permission, 5 or more payments in one day (posted card payments and payments awaiting family confirmation included) adding up to ¥2,000 or more raise a `daily_activity` alert. The alert distinguishes paid amounts from pending amounts and can notify again at each additional group of 5 payments. Individual transfers of ¥1,000 or less do not send a `payment_note`; larger completed transfers without a family-confirmation card can send this quiet informational notice.
- **Large-payment confirmation** (`confirms_large_at`): see §4. The held payment is a `GuardianRequest` and an alert with 同意 / 拒绝 (`POST /api/channels/miniprogram/guardian/act`, `approve` | `reject`), shown only to the guardians asked.

## 11. Evaluation support

- `POST /api/chat` returns structured results: the plan, each step's tier and rule, status and the reply, so a script can check them.
- `LLM_ENABLED=false` uses the offline planner: deterministic, no API key, used by the test suite.
- The AI provider is any OpenAI-compatible endpoint (`AI_BASE_URL`, `AI_API_KEY`, `AI_MODEL`), so evaluators can plug in their own.


### Market alert conversations (28 November 2026)

`Notification.conversation_id` is nullable for existing and non-market notices. New market events create their notification, `Conversation(kind="market_alert")` and initial assistant `Message` in one transaction. Notification uniqueness remains `(user_id, key)`. These conversations appear in the customer’s chat list and accept normal follow-ups, but are excluded from automatic latest-chat selection. Opening a conversation marks only that customer’s associated notification read. Only checked, fresh quotes may trigger an event; alerts never place trades or call a model unattended. Existing suitability, approval and verification rules apply to any later action the customer requests.


### Investment practice and research access

Read-only market research is available to all authenticated customers. The risk questionnaire remains a prototype five-question, 1–4-point scoring model (5–7 C1, 8–10 C2, 11–13 C3, 14–16 C4, 17–20 C5); seeded profiles with no answers are labelled starter profiles. Product R ratings are catalogue classifications, separate from customer C scores.

Explicit practice investing (`UserAccount.practice_investing`, off by default) allows simulation across offered investment risk levels, including Hong Kong shares. It never edits the assessment. A failed suitability check is identified as `PRACTICE_ONLY`, not misrepresented as a successful match. Balance, price validation, lot sizes, PIN/SMS, guardian confirmation and locks continue to apply. The mode is not exposed as an AI action; only the authenticated screen route changes it and records an audit entry.


### Goal savings choices

A goal budget is not available principal. A dated goal with zero earmarked savings is interpreted as `savings_plan` with `intent=goal` and `have_yuan=0`, never as idle cash or an instruction to open a deposit. The read-only result includes account facts and two funding choices: monthly contributions to FL01, or FD01 funded up front from current-account cash after emergency reserves and upcoming bills. A fixed placement has its own twelve-month term; later monthly contributions are not assumed to mature by the original goal date. Timing/funding failures leave the choice visible with no action. Selection creates a normal deposit review; no recurring debit is scheduled by a plan or by opening the first deposit.

For inferred goal contributions, the principal-only amount required by the deadline is rounded up to a yuan and limited to half the monthly surplus after active saving and investing commitments, rounded down to a yuan. Consumption spending already includes subscriptions and outgoing payments; they are not deducted again. This half-surplus allowance is a disclosed prototype budgeting assumption. The required amount, chosen amount, shortfall and longer timeline remain separate. Explicit customer-specified monthly contributions are not changed silently. Calculations and all money movements remain deterministic.

### Shared AI guidance

Every model call receives common role-aware guidance from `app/assistant_guidance.py`, followed by its task-specific instructions and schema. Recommendations use verified account aggregates, the customer's goal and deadline, and supplied product or market facts. Missing external accounts, debts or usage are not invented. Explanations remain brief, with calculated figures and graphs supplied by the app. This guidance does not grant the planner access to tool results, change approvals or authorize execution.

Savings advice explicitly distinguishes the current account funding a deposit from the combined current and savings balances protecting the reserve. Multi-stock comparisons pass every returned instrument to one read-only interpretation call. Gold advice may select only a supplied, suitable institution; it never places an order.

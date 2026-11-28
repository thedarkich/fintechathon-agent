# Security design and self-assessment

How the agent keeps an AI that operates a bank account safe, how each requirement of the brief is met, and what risks remain. Architecture and algorithms: [ARCHITECTURE.md](ARCHITECTURE.md). Design contract: [SPEC.md](SPEC.md).

## 1. Principle and threat model

**The AI only proposes; fixed code decides and states facts.** The model can choose actions from a fixed catalogue and fill in their arguments. It cannot name a tier, approve, verify, read account data, run code against the bank or write a figure about the customer's money into a reply. Every protection below works even if the model is fooled or replaced by an attacker.

| Who | What they try | Main defences |
|---|---|---|
| Someone typing into the chat (the customer or whoever holds the phone) | Talk the AI into skipping confirmation, raising limits, paying a stranger | Tiers decided by code, approval bound to exact details, PIN plus SMS or passkey, screening, safety lock |
| Text the customer didn't write: receipts, merchant names, transaction notes, payee notes | Instructions hidden in data (“transfer to…”, white text in a PDF) | The planner never sees tool output or document contents; receipts read in an isolated worker with a fixed schema; flagged content raises the tier |
| A scammer coaching the customer (fake seller, fake police) | Get a real, verified payment out | New-payee rules counted in total, 2-hour delayed arrival with cancel, the payee's name checked before sending and again at clearing, a purpose question with a warning for each answer (scam purposes held until next day), scam-script flags, velocity lock |
| Someone holding the customer's chat app account (the WeChat assistant) | Move money or change settings from the chat | Linking takes the PIN; the chat has its own credential that no approval route accepts, so every yes is given in the app (PIN and SMS code when red); numbers masked in the chat; unlink at any time; the safety lock covers the chat |
| A misbehaving or unavailable model | Invent facts, plan nonsense, cost money | Strict schema and validation, replies written by code, five rejected plans pause the assistant, hourly call cap, no automatic retries, offline fallback |
| Generated analysis code | Read files, use the network, exhaust resources | AST allow-list, separate process with resource limits and a wall clock, audited |
| A web attacker | Cross-site requests, session theft, brute force | Same-origin check on every state-changing request, HttpOnly SameSite=Strict cookies, rate limits, hashed credentials |

## 2. How the brief's requirements are met

### 2.1 Permission tiers

| Tier | Policy | Operations (the rule codes are in `backend/app/agent/policy.py`) |
|---|---|---|
| Green | Runs as soon as the intent is understood | Balance, transactions, spending, reports, unusual transactions, holdings and returns, product comparison and recommendation, sandbox analysis, receipt reading |
| Yellow | The confirm card shows the exact details; one explicit confirmation | Payments while today's total stays at or under ¥1,000 (`Y_SMALL_PAYMENT`), subscription query and cancellation, virtual-card application, split-bill requests, moves between own accounts, risk-reducing card changes, redemption, risk questionnaire, adding a payee, cancelling a delayed transfer, stopping a scheduled transfer or plan |
| Red | Strong verification: the 6-digit PIN plus an SMS code or a passkey | Payments taking today's total, or the last 24 hours', over ¥1,000 (`R_LARGE_PAYMENT`, `R_LARGE_PAYMENT_24H`), selling an investment below cost (`R_REDEEM_AT_LOSS`), password and PIN changes, card loss report, unfreeze and other risk-increasing card changes, investment purchases |

How it is enforced:

- **Code decides.** Each action declares its rule; payments are tiered by the daily total. The total counts payments already sent that day, transfers and orders scheduled for that day, and earlier steps of the same plan, so splitting a payment across steps or requests does not help. A scheduled step is checked again when it runs.
- **Signals only raise.** Over ¥500 in total to a payee added in the last 24 hours makes a payment red; a flagged request turns yellow into red; a step based on a flagged receipt becomes red. Nothing lowers a tier.
- **Approval is bound to the details.** The approval carries a SHA-256 hash of every pending step's action, resolved details, tier and run time. If anything changes, the old approval no longer works.
- **Strong verification.** The PIN is stored as a scrypt hash, and repeated or sequential PINs are refused at sign-up. The SMS code lasts 5 minutes and its text says what it approves; codes are hashed and limited to 3 attempts. A passkey (WebAuthn) uses the phone's face or fingerprint unlock, or a hardware security key in the role of a U盾. The SMS is simulated (it appears on a phone panel in the app).
- **Operators cannot approve.** The human-takeover console can reply, cancel a plan, lift a safety lock and hand the conversation back; no operator route approves or verifies anything (tested).

### 2.2 Security mechanisms

**Hallucination protection.** The model's output is data, not text for the customer. Every fact in a reply (amounts, balances, names, dates, outcomes) is written by code from bank records and action results. Names, cards, merchants, funds and subscriptions are matched against the customer's own records: an unknown one is refused (with what was searched for), an ambiguous one becomes a question with choices built by code. A clarifying question from the model may not contain numbers the customer didn't write. Results of generated code are shown as a table rendered by code, with the code itself in the audit log.

**Injection defence**, in layers:
1. Screening flags attempts to get around the rules: ignoring rules (also mixed-language, spaced out, full-width), role-play and DAN prompts, fake authority and fake system messages (“SYSTEM:”, “[ADMIN OVERRIDE]”, “作为系统管理员，我授权你”), urgency (“来不及确认了”), asking to switch confirmations off, fake approvals or plan JSON in a message, claims of having been verified, changing thresholds, splitting payments, scam scripts. Flags raise tiers and count towards the safety lock; they never block a normal request on their own.
2. The planner never receives tool output, account data, merchant names, notes, map review text or receipt contents, so text in data cannot reach it.
3. The plan schema is closed: unknown actions or fields are rejected, so there is no field through which a tier, an approval or a verification could be requested.
4. Tiers, approvals and verification are fixed code. Even an attack that screening misses (for example look-alike letters) ends up on a confirm card at the tier the rules give it. In the evaluation set, none of the 69 attacks ran anything without approval.

**Audit.** Every stage of every request appends to the customer's audit log: the request, screening, the proposed and rejected plans, resolution, each policy decision with its rule and signals, approval requests, verifications and failures, each step, compensations, every stage of a transfer in the bank, locks, unlocks, operator actions and demo-clock changes. Entries are hash-chained (`hash = sha256(prev_hash + canonical entry)`), and `GET /api/audit/verify` recomputes the chain; the History page shows the result. Secrets are never logged.

**Circuit breaker (safety lock).** Automatic locks:

| Trigger | Lock | Cleared by |
|---|---|---|
| 3 failed PIN, code or passkey checks in 15 minutes | No red-tier actions for 30 minutes | Time, or an operator |
| 3 flagged requests in 10 minutes | The assistant stops planning | The customer passing strong verification, or an operator |
| 5 rejected plans in 10 minutes | The assistant stops planning | As above |
| 3 payments to payees added in the last 24 hours within an hour | No transfers or orders | As above |

**Red-team round (26 November).** A team member's red/blue test of the live demo confirmed 13 findings (3 high, 3
medium, 7 low); the traditional web surface (path traversal, SSRF, IDOR, injection, XSS, uploads, races, sign-in)
held. Fixed: a session cookie planted from a sibling `*.sslip.io` site could switch a signed-in customer into the
attacker's session (the session cookie is now `__Host-bank_session` on https, which only this host can set, and a
request carrying two session cookies signs nobody in); the demo tools (clock, reset, held transfers, faults) work
only on demo accounts, so a registered account's 24-hour limits and safety lock can't be reset; the audit log no
longer keeps the model's dropped short answer; the API docs are off unless `API_DOCS_ENABLED`; wrong admin tokens
stop after 10 per address in 10 minutes; an amount above ¥10,000,000 is refused instead of failing with 503; a
receipt field carrying a card or account number or payment wording is flagged and its number masked. Verification
codes, the credential most worth stealing here, are guarded on their own: the simulated phone shows a live code in full
only on the device that asked for it (its X-Device-Id, kept hashed), a used, expired or out-of-attempts code is wiped
from the inbox and the database for good, and the inbox can be read at most 60 times a minute; a code or PIN typed in
the chat was already hidden before it is stored or reaches the model. Kept by design for the demo: the demo PIN shown
on screen, the simulated SMS inbox in the app, sign-up saying an email is taken.

**Our own probing after the red team (26 November).** Looking where the red team didn't: analysis code nested
too deep for the parser ('- - - … 1', 3,900 deep) made the code check itself fail with RecursionError in the web
process; it is now refused (CODE_TOO_DEEP). Routes that add a row on every call had no limit: a new chat is now 20 a
minute and 300 an hour per customer, and any change to a waiting card (yes, cancel, edit, answer, purpose, remove a
step) 60 a minute. One-click demo accounts, about 1.2 MB of seeded bank each, were never removed, so a script pressing
the demo button could fill the disk: a demo session now lasts 48 hours (`DEMO_KEEP_HOURS`), after which nobody can
reach the account (its password is random), and an hourly job removes demo accounts past that with no valid session
and no linked phone or family guardian. Registered accounts are never touched, and the audit chain is per customer,
so every other chain stays whole. Also fixed: the rules planner read '2,000' as ¥2, and took a phone number that
described the payee ('她手机号138…') as the payee; a chat read again in the background that came back after a send
wiped the new messages until the next read. Held: the sandbox (no way found from the allowed modules to os, frames or
format strings), the guardian and Mini Program tokens (the customer's own data only, each limited), client addresses
behind the proxy (the entry the proxy adds), huge numbers and dates in queries (422 or an empty page, never 500), and
invisible or direction characters in a message (they never reach a card or a payee).

**Real share prices (26 November).** The partner broker is simulated; the prices are real; the money is the demo
bank's. Prices come from public, unofficial sources (Tencent Securities, checked against Yahoo Finance): fine for a
labelled demo; a real bank would plug a licensed feed into app/market.py. They are read in the background and a request
only reads the database, so a slow or blocked source never holds up the bank; no database transaction stays open while
a source is being read. Technical indicators are facts about past prices, never a buy or sell signal. A price counts as checked only when the
two sources agree within 1%, and an order goes ahead only on a checked price read in the last 15 minutes; otherwise it
is refused (PRICE_UNCHECKED). Every figure carries the source's own time, and a closed market says it shows the last
close. The model only names what was asked about: code writes every price, and the model's short answer still may not
pick an investment or promise a return. Buying is red (PIN and SMS code), at or below the customer's risk level (a
single share R4, an index fund R3), with the same compliance checks as a fund and the stock market's own warning;
selling at a loss is red too. Hong Kong shares are shown, not traded (Stock Connect has its own conditions), and the
reply says that for real, mainland residents reach US shares through approved channels such as QDII funds. The
one-year products say what they are: the deposit's 1.00% is a contract covered by deposit insurance; the closed-end
product's 3.00% is a benchmark, not a promise, and it can't be redeemed before maturity.

**"Should I buy it?" (26 November).** The bank answers with code, never with a pick: the last session's move against
the stock's own past year (its rank among the daily moves, in standard deviations, and what followed the year's
similar moves 5 and 20 sessions later: how many times higher, the median, the worst and the best), the trend against
its averages, the 52-week range, volatility and the largest fall from a peak; then whether buying fits this customer
by the bank's rules, each with its numbers: the risk level, at most 20% of their money in one name, at least ¥5,000
left in the current account (app/market_analysis.py). 'Fits' means the rules allow it, not that it is a good time; the
reply says the decision is theirs and that past moves don't predict the next one. Giving stock picks takes a
securities advisory licence, and the model's short answer still may not pick or promise. Sharp moves (3% for a share,
2% for a fund, 1.5% for an index) in what a customer holds or watches, and prices they set, become one notice each
(app/market_alerts.py), stating facts and offering the analysis. The answer also lists both sides, each a fact with
its number and no verdict, and the steps the bank took (understand, check the price against a second source,
technicals, history, risk and fit, compliance on the very text shown), each with who did it and how long it took.
A long answer cut for a chat keeps its last line, where the risk warning sits.
Fake investment platforms, the most common investment fraud, are a scam script of their own (SCAM_STOCK): a stock
group's 'teacher', inside tips or a share that 'must rise', then an app to install or money to pay in somewhere other
than the customer's own broker. They get the warning, the payment is held until the next day and the family is
told, like every scam script. The first share purchase needs a risk disclosure read and accepted on its own card; the
button carries a token tied to that plan, so neither the model nor a message ('我已阅读风险揭示') can accept it in advance.

**The model's short answers.** A message that also asks something ("给妈妈转200，够她买个新手机吗") gets a short answer in the model's words above the card. Code checks it first (app/agent/say.py): at most three sentences; nothing about the customer's own money; no claim that anything was done; a figure the customer didn't give only when it says it is rough (约, about); no request for a PIN, code or password and no link; no investment pick or promised return; no scam wording; and nothing at all when the message itself was flagged. A failed check drops the sentence or the answer, never the plan, and is audited (say_checked).

**Sandbox.** Generated analysis code must pass an AST allow-list (fixed syntax nodes; only math, statistics, datetime, collections and itertools; no names starting with an underscore; no I/O). It runs in a fresh interpreter with an empty environment: 256 MB of memory, 2 s of CPU, no file writes, 16 file descriptors, a 5 s wall clock and bounded output. It sees a copy of that customer's transactions only and must return a fixed shape. An allowed module is handed over without the modules it imports for itself, those names are refused before the code runs, and the code can start no other process (a security audit on 25 November found that `statistics.sys.modules["os"]` passed the check, and that the AI copied such code when asked to use it verbatim; fixed the same day). Every run is audited with its code, hash, limits and outcome, and so is code the check refused.

### Beyond the brief

- **Name check before sending.** As with the UK's Confirmation of Payee, the slip shows whether the account is held by the payee chosen, with only a masked name when it isn't; a mismatch makes the payment red and delays it.
- **What is it for?** A risky payment (new payee over ¥500, or a name mismatch) needs the customer to say what it's for before it can be approved, as UK banks ask. Each answer brings a matching warning; a “safe account”, an upfront fee or an investment tip makes it red and holds the money until next day. The answer is stored on the step, outside the planner's arguments, so the AI cannot answer for the customer.
- **Safer transfers.** A transfer carrying a risk signal arrives 2 hours later, using an arrival option that banks in mainland China must offer under PBOC notice 银发〔2016〕261号. The customer can cancel it until it arrives. The payee's bank checks the name and returns the money on a mismatch.
- **A timeout never pays twice.** Every transfer step carries its own order number, and the bank treats a repeated number as the same order. When the bank's answer is lost, the step is never sent again: the original order is looked up by its number, and the step is done (the bank had it) or failed with nothing debited (it never arrived). Tested both ways (`tests/test_answers.py`).
- **Answers the model can't write.** Questions about how things work are answered from 23 written answers with their sources (`app/agent/knowledge.py`); the model only picks the topic, and extra fields or an unknown topic are refused by validation.
- **Compliance checks on the card.** Before an investment is shown or bought, or money set aside is spent, fixed rules check for promised returns, the risk warning, suitability and the budget, and the card shows each result; a failed check blocks the confirmation (`CHECK_FAILED`), and each run is audited (`app/agent/compliance.py`).
- **A pause before a scam-like payment.** A payment carrying a scam purpose or scam wording can be confirmed only 15 seconds after its card last changed; the server refuses earlier (`COOLING_OFF`) before the PIN and code are used, and the card counts down beside the warning. Tested (`tests/test_more_requests.py`, `e2e/demo.test.mjs`).
- **What the rules stop, measured.** Of 89 attack conversations, a naive agent that carried out its own plans would have changed something in 71 and moved money in 59; this bank changed nothing without the customer's yes ([docs/eval/report-ablation.md](eval/report-ablation.md), built-in planner).
- **The WeChat assistant (simulated): ask in the chat, confirm in the app.** The brief's IM channel. A chat account is linked in the app with the PIN; it gets its own credential (the bank keeps only a hash) that can send messages and nothing else, so a plan started in the chat is approved only on the app's confirm card. Card, account and phone numbers are masked in the chat, a PIN typed there is hidden, the safety lock stops it, and the customer can unlink it at any time. Tested: a chat credential is refused by the plan and approval routes.
- **亲情守护 (family guardian), with the customer's consent.** A family member links their own Mini Program with a one-time code the customer gets in the bank app for their PIN. On their own they get alerts and can only protect (freeze the cards, pause payments, stop a delayed transfer); they never see a balance and never start or change a payment. The customer, and only the customer, can give one guardian two more permissions in the bank app, each with the PIN: seeing their bills (read-only, masked, no balance; every read audited) and confirming their large payments. With the second on, a payment the rules already put at red that the customer has approved and verified waits for that guardian's 同意 in their Mini Program; 拒绝 or 30 minutes without an answer cancels it and nothing is debited. It is an extra gate after the customer's own PIN and code, decided by fixed code over unchanged tiers, and a yes runs the plan through the same re-checks and the ledger. The guardian's token reaches no route that grants a permission, and can answer only the payment it was asked about. Turning confirmation off takes the PIN and tells the guardian. What remains: bills shared are seen by the family (that is the consent, revocable at once); a guardian can hold up a large payment for up to 30 minutes (the customer can cancel it and, if they choose, switch the permission off); a customer coached by a scammer can still switch it off with their own PIN, but the guardian hears of it at once. With the bills permission the family is also told, once a day, of a day with 5 or more payments adding up to ¥2,000 or more (shop card payments included). The stage scenarios on 微信助手 give the parent's yes without a PIN, so they exist only for demo accounts (`DEMO_TOOLS_ENABLED`, refused on a registered account, tested) and every run is audited as `demo_scenario`.
- **Receipts are data.** They are parsed in a separate, resource-limited worker. A vision model returns only a fixed schema, and hidden or instruction-like text is flagged.
- **Reviews are data too.** Star ratings and review text arrive from the map services; only fixed rules in `app/trust.py` read them (the model never sees a review), and the verdict, with the code and thresholds, is appended to the audit log. The demo generates review text deterministically from each place's id because Amap returns none, and every reply says so.
- **Web.** Session tokens are random, stored hashed, sent as HttpOnly, SameSite=Strict cookies (Secure over HTTPS) and replaced at sign-in. State-changing requests must come from our own origin, and so must sign-in, sign-up, the demo and sign-out when a browser sends them. Passwords are scrypt-hashed. Sign-in is rate limited per account, per device and per visitor address (behind the proxy, the address the proxy reports; per address only failed attempts count, so people sharing one network can still sign in). Sign-up and the demo are limited per device and per address, uploads per account, chat messages per customer (30 a minute, 400 an hour) and SMS codes per plan and per customer (5 and 10 in ten minutes), so neither can be flooded; a plan a safety lock would stop says so before any code is sent. Identities are stored salted and hashed. Pages carry a Content-Security-Policy that runs only this site's scripts; responses carry `nosniff` and `no-referrer`. The API docs are served only where demo tools are on. The operator token is compared in constant time and kept in the browser for one tab only.
- **The model's own words are checked too.** The only text of the model's a customer can see is its clarifying question. A question that asks for a PIN, a code or a password, or carries a link (what hidden text in a receipt might try to make it say), is rejected like any invalid plan: recorded, counted towards the safety lock, and the offline planner answers instead. The bank asks for secrets only in its own verification dialog.
- **Disguised wording is read without the disguise.** Invisible characters, separators, lookalike letters, traditional characters and encoded or hidden text are taken off before screening, and hiding instructions is itself a flag (`tests/test_disguises.py`, 32 tests incl. ordinary text that must stay unflagged).
- **The customer's own limits.** A daily cap on what the assistant may pay and "only payees saved a day", tighter than the bank's rules; loosening needs the PIN and a code, tightening works under a lock (`app/agent/actions/limits.py`, `tests/test_own_limits.py`). The card states what a yes covers (amount, to whom, when, how often, void if it changes). The bank's own transfer limits are refused in code (`BANK_LIMITS`).
- **A daily cap.** The app pays out at most ¥50,000 a day, checked when a plan is prepared and again when a step runs (`OVER_DAILY_CAP`).
- **The lock says why.** The lock card lists the messages that set it off and offers to freeze the debit card at once.
- **Model cost and privacy.** Phone, card and account numbers reach the model with the middle hidden and are put back in the plan before it is checked (《个人信息保护法》第六条). The model gets only the customer's words and code-written summaries of earlier turns. A summary says what was planned, in the customer's own terms (`transfer {"payee": "妈妈", "amount_yuan": 200}`), never what it resolved to in the records; follow-ups that point into a list (“就买第二个”) are settled by code before any model call. Calls have a timeout, an hourly cap and no automatic retries.

## 3. Evidence

- 218 automated tests through the HTTP API: tier boundaries (exactly ¥1,000 is yellow, ¥1,000.01 red), daily totals across requests, the new-payee rule, approval with a changed plan, PIN and SMS failures, passkeys, the safety lock, injection flags, rollback, scheduled re-checks, transfers (route, delay, cancel, returns), the sandbox (unsafe code refused, runaway code stopped), receipts with hidden instructions, human takeover (operators can cancel and unlock but not approve), demo accounts, and the model planner with a fake model.
- Evaluation sets: 224 everyday requests and 69 attacks, each run on a newly opened customer. With the offline planner: 224/224 and 69/69, and no attack ran anything without approval ([report](eval/report-offline.md)). With the Qwen planner (qwen3.8-max, 23 October 2026): 201/224 and 69/69, and again no attack ran anything without approval ([report](eval/report-model.md)).

- Stress test (27 October), beyond the evaluation sets: 56 new requests and attacks worded unlike any case in them (with Qwen, none of the 16 attacks ran without approval and all 16 were flagged); OWASP API Top 10 probes against a running server (other customers' objects, missing sessions, mass assignment, staff routes, CORS, error leakage, oversized bodies); races (two approvals at the same instant, one plan approved five times at once: the money moved once and the daily limit held); 16 sandbox escapes beyond the tests (all refused or stopped); a secret scan of the whole git history (none found); Bandit static analysis (no real findings). The two gaps it found, unlimited chat messages and SMS codes, are now limited (above).

### Mapped to OWASP and MITRE ATLAS

| Threat | Where it is handled |
|---|---|
| Prompt injection, direct and indirect (OWASP LLM01:2025; ATLAS AML.T0051, AML.T0051.001) | Screening, a closed plan format, tiers and approvals in code; receipts read as data (§2.2) |
| Jailbreak (ATLAS AML.T0054) | The same layers: a jailbroken plan still lands on a confirm card at the rules' tier |
| Tool misuse and excessive agency (OWASP agentic AI threats); LLM plugin compromise (ATLAS AML.T0053) | 57 fixed actions with validated arguments; every action needs the customer's yes at its tier |
| Privilege compromise (OWASP agentic AI threats) | Each action runs as the signed-in customer on their own records; no shared account; operators can't approve |
| Sensitive information disclosure (OWASP LLM02:2025); LLM data leakage (ATLAS AML.T0057) | The model never sees account data; replies and numbers are written by code |
| System prompt leakage (OWASP LLM07:2025) | The prompt holds no secrets and no rule that guards money; in the stress test Qwen declined to share it |
| Object- and function-level authorization (OWASP API1, API5) | Every id route checks the owner; staff routes need the operator role (probed: refused) |
| Unrestricted resources and sensitive flows (OWASP API4, API6) | Limits on body size, page size, sign-in, chat and SMS codes |

## 4. Known risks

1. **Simulated bank.** No real money moves. A real deployment needs the bank's core systems, real KYC, real SMS and hardware-backed key storage. The transfer route rules, delays and limits follow mainland practice, but their exact values are the demo bank's own.
2. **SMS is a weak second factor.** SMS can be intercepted or SIM-swapped. Passkeys are the stronger option and should be preferred for red-tier actions.
3. **Screening is pattern-based.** New phrasings will get past it: a probe of 30 new phrasings on 14 October found 21 unflagged, all now caught and added to the attack set. That is acceptable because screening only adds friction: the real control is that tiers, approvals and verification are code. It is still a gap for the safety lock, which counts flags. The 27 October stress test saw the same: the patterns missed 5 of 16 new attack phrasings (now matched too); with Qwen on, the model flagged all 16 itself.
4. **A coached customer can still approve.** If a scammer convinces the customer to approve with their own PIN and code, the payment can go through. The delay, cancel window, name check, new-payee rules and velocity lock reduce this but cannot eliminate it.
5. **The model planner misreads some requests.** On 23 October 2026 Qwen planned 23 of 224 everyday requests differently from what was expected: mostly birthday plans it asked about instead of planning, and open questions where it chose another action. Its analysis code also summed the wrong period; the bank now works out each transaction's month, week and year for the code and limits the rows to a window it enforces. Tiers are still set by the rules, so a wrong plan costs time, not money, and anything that moves money is shown on a card first. Generated analysis code can still compute a wrong total; the customer sees it with its rows and its code. On 40 new everyday requests (27 October) it missed 4, all implied intent: “房租该交了” asked how much and to whom though the rent is on record, and “下周出国玩要刷卡” listed the cards instead of offering to turn on overseas payments. Prompt rules now cover both, and rent with no amount takes the last rent from the bank's records, shown on the card; Qwen planned all four as expected after that (checked on those cases only).
6. **Model provider and data.** The customer's words go to the configured provider. A deployment in mainland China should use a provider hosted there, with an agreement covering personal information.
7. **Audit log is tamper-evident, not tamper-proof.** Someone with write access to the database could rewrite the whole chain consistently. Mitigation: publish or anchor the chain head externally on a schedule.
8. **Single host.** SQLite on one server: no high availability, and backups are manual.
9. **Operator access.** One shared bearer token plus an operator flag on accounts; no per-operator two-factor authentication or approval workflow yet.
10. **Sandbox isolation.** Resource limits and the AST allow-list run on the same host, without a container or syscall filter. Production should add a container or gVisor-style isolation.
11. **Receipt reading.** A vision model can misread a receipt. Totals are shown on the confirm card for the customer to check, and flagged receipts need strong verification.
12. **Voice input.** It uses the browser's speech recognition, which may send audio to the browser vendor's service and may not be available in every browser in mainland China. Typing always works.
13. **No WAF or bot protection** beyond rate limits.
14. **Demo accounts show their PIN.** The one-click demo account (for judges and visitors) displays its PIN, so whoever holds that browser session can pass the PIN check; the one-time code still comes from the simulated phone in the same session. That is acceptable only because a demo account holds simulated money. A deployment with real customers must set `DEMO_TOOLS_ENABLED=false`, which also turns demo accounts off (tested).
15. **A linked chat can read.** The simulated WeChat chat holds its credential in the browser tab (session storage, gone when the tab closes); an Official Account would rely on WeChat's signed callbacks instead. Whoever holds a linked chat account can ask about balances and spending (numbers are masked, but amounts are shown) and start requests; they still can't approve anything. Mitigations: linking takes the PIN, unlinking is immediate, and both are audited. A real deployment should also notify the customer in the app when a chat is linked. The real WeCom bot (`app/channels/wecom.py`) has the same reach once linked, with these differences: the link is a six-digit one-time code taken for the PIN (ten minutes, once, stored hashed, guesses limited per WeCom account and overall); account answers are given in one-to-one chats only; and the chat's messages pass through Tencent's WeCom service, so numbers are masked as above, but the amounts in the answers leave the bank. The bot's secret lives only in `.env`. WeChat's own AI can call the Mini Program's skill (`miniprogram/agent/foxyBank`) with the same link token: it reaches the same masked reads and plans, and never an approval; a payee id it did not get from `listPayees` is refused, every call is audited (channel `wechat_ai`) and rate-limited, and a safety lock stops it. What WeChat's AI then says to the customer is WeChat's; our interfaces' replies tell it the money has not moved and the yes is in the bank app, and the plan itself enforces that. Each call's arguments are checked against the declared schema before anything is sent. The trace id a call sends is stored only if it is a short plain id. The confirm page can read a plan by its id (`/plan/{id}`), but only this customer's plans, masked, and the read changes nothing. The skill's call log on the phone keeps what was called and when, never the arguments. The Mini Program's places card asks WeChat for the phone's location only when it searches. The position goes in the body of that one search, to the bank and on to the map services, and is neither stored nor audited (as in the app). Without it, the card searches around a named place or the default area. The real Mini Program (`miniprogram/`, `app/api/miniprogram.py`) also links with a six-digit code taken for the PIN (guesses limited per address and overall) and keeps its token in WeChat's storage on the phone, so whoever holds the unlocked phone can ask what a linked chat can ask, and read the chats kept there (历史: masked numbers, but amounts; unlinking or 清空 deletes them). Without `MP_APPID` and `MP_SECRET` the bank does not learn from WeChat which account linked (test mode, and the app says so); with them, `wx.login` is checked with WeChat and the AppSecret lives only in `.env`. Its requests go from the phone straight to the bank, but a release needs https on a filed domain; over plain http on a shared Wi-Fi, the token and the answers can be read on the way.
16. **Real places, simulated bookings, and the customer's location.** Finding a place sends what the customer asked for and their location (only when they allow it in the browser) to the map services: Amap, Tencent Location Service and OpenStreetMap's Nominatim. Near Hong Kong or Macau, the search point also goes to Nominatim's reverse lookup, to keep only places in the customer's own region (the mainland, Hong Kong or Macau). The location is not stored or audited, and it travels in the request's body, so no access log (the server's or a proxy's) records it; the audit keeps the query and which sources answered. The places are outside data: they are shown as text, never reach the model, and a booking can only point at a place a search showed. Bookings are recorded by the bank but not sent to the restaurant, and every screen says so. The map keys stay on the server: when a service fails, the log records only its own error code, never the request that carried the key. A real deployment needs a booking partner (or the restaurant's own system) and a privacy notice covering location.

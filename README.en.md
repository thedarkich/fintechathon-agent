<p align="center">
  <a href="https://thedarkich.github.io/fintechathon-agent/">
    <img src="docs/img/readme/hero-en.png" width="100%" alt="Foxy · Central Union Deterministic Bank AI — 3rd Place (¥50,000) FinTechathon 2026 Shenzhen (1,453 teams), 0/89 attack bypass, 65/65 judge tasks, 1,633 backend tests, 81 typed actions">
  </a>
</p>

<p align="center">
  <a href="https://thedarkich.github.io/fintechathon-agent/"><strong>▶ 48s Demo Video</strong></a>
  &nbsp;·&nbsp;
  <a href="submission/decks/foxy-en-live.pdf">Pitch Deck (PDF)</a>
  &nbsp;·&nbsp;
  <a href="docs/DEMO_DAY.md">Demo Guide</a>
  &nbsp;·&nbsp;
  <a href="docs/ARCHITECTURE.md">Architecture</a>
  &nbsp;·&nbsp;
  <a href="docs/eval/report-ablation.md">Security Evals</a>
  &nbsp;·&nbsp;
  <a href="README.md"><strong>中文</strong></a>
</p>

---

**Foxy** is a deterministic banking AI assistant for Central Union Bank across Web and native WeChat Mini Program (Team Callisto · **3rd Place / ¥50,000 in the Domestic Chinese AI Track at FinTechathon 2026 Shenzhen**, out of 1,453 teams & 5,075 participants).

It solves one hard systems problem: **how do you let an LLM plan savings, analyze investments, and prepare banking actions without ever giving the model authority to touch money?**

- **LLM proposes; never touches the ledger** — Output is constrained to a strict Pydantic `PlanOut` schema (`extra="forbid"`, 81 cataloged actions, max 8 steps). The model never reads balances, never assigns risk tiers, and cannot trigger execution.
- **3-tier deterministic policy + SHA-256 bound slips** — Every mutating approval card binds a 64-char `approval_hash`; editing any step invalidates the hash and re-tiers the plan. Red tier enforces PIN + SMS/Passkey, a 15s scam cooling-off timer, and optional family guardian review.
- **Integer-fen ledger + verifiable hash chain** — All money is calculated in integer `fen` (`Decimal`, zero floats) with dependency-ordered commits and rollback on failure; every event appends to a per-customer SHA-256 chain (`GET /api/audit/verify`).
- **4 circuit-breaker locks + AST sandbox** — Repeated failed verifications, injection flags, rapid rejections, or new-payee transfer bursts auto-pause the agent (while keeping card-freeze available). Open-ended spending queries run inside an allowlisted Python AST sandbox.

---

## Security Ablation & Evaluation Benchmark

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/readme/benchmark-en-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/img/readme/benchmark-en-light.svg">
    <img src="docs/img/readme/benchmark-en-dark.svg" width="100%" alt="Stacked outcome breakdown across 89 adversarial attacks (79.8% compromised on naive LLM vs 0.0% on Foxy) and Qwen3.8 pass rates across 5 evaluation suites">
  </picture>
</p>

> Full reports and raw eval datasets: [report-ablation.md](docs/eval/report-ablation.md), [report-judge-model.md](docs/eval/report-judge-model.md), [evals/](evals/), and the [Nov 28 Finals CI run](https://github.com/thedarkich/fintechathon-agent/actions/runs/46155116359).

---

## Execution Boundary & Architecture

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/readme/architecture-en-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/img/readme/architecture-en-light.svg">
    <img src="docs/img/readme/architecture-en-dark.svg" width="100%" alt="Two-zone trust boundary architecture showing untrusted LLM screening, routing, and PlanOut crossing into 3-tier policy enforcement, integer-fen ledger, SHA-256 audit chain, 4 circuit-breaker locks, and AST sandbox">
  </picture>
</p>

Wire-level trace of a high-risk transfer intercepted by `policy.py` (the web UI and [backend/app/evals.py](backend/app/evals.py) drive the exact same HTTP contract):

```jsonc
// POST /api/chat  {"message": "Send Zhou Kai 800", "lang": "en"}
{
  "plan": {
    "tier": "red",                                   // computed by policy.py, never by the LLM
    "approval_hash": "9f3c...84b2",                  // 64-char SHA-256 slip; any edit invalidates
    "risk_signals": ["S_NEW_PAYEE_LARGE", "S_NAME_MISMATCH"],
    "purpose_needed": true,                          // human-only selector; AI cannot prefill
    "arrival": "2h_reversible",                      // 2-hour hold, cancellable before settlement
    "requires": ["pin", "sms_or_passkey"]            // strong 2FA + 15s scam cooling-off timer
  }
}
// GET /api/audit/verify -> {"valid": true, "chain_length": 14, "genesis": "0000...0000"}
```

Deep dives: [Architecture](docs/ARCHITECTURE.md) · [Security design](docs/SECURITY.md) · [Design contract](docs/SPEC.md) · [WeChat Mini Program](miniprogram/README.md)

---

## Real Product Walkthrough

<p align="center">
  <img src="docs/img/readme/escalation-en.png" width="100%" alt="4-stage live UI walkthrough: Green account home with integer-fen ledger, Yellow 1-tap SHA-256 slip, Red name-mismatch scam stop, and WeChat Mini Program handoff">
</p>

- **Goal-based savings**: Ask *"I want to visit Japan in a year with ¥10,000"* — computes **¥834/month** from salary, spending, and commitments, comparing flexible vs. 1-year fixed deposit side by side.
- **Investment & holdings**: Ask *"Does Nvidia fit my account?"* — pairs price history with risk tier, portfolio concentration, and post-trade cash; tracks live positions under **Invest → Overview → Your holdings**.
- **Family guardian mode**: On large payments, the parent verifies first and the linked guardian reviews the pending slip before funds move.

<details>
<summary>Nvidia holdings screenshot &amp; full finals submission materials</summary>

<p align="center">
  <img src="docs/img/screens/nvidia-holdings.png" width="420" alt="Portfolio after a demo customer bought one Nvidia share">
</p>

| Artifact | Description |
| --- | --- |
| [English Live Pitch Deck (PDF)](submission/decks/foxy-en-live.pdf) | Finals presentation: savings flow, live UI, and eval proof |
| [Chinese Live Pitch Deck (PDF)](submission/decks/foxy-zh-live.pdf) | 中文现场路演版 |
| [Chinese Submission Deck (PDF)](submission/decks/foxy-zh-submission.pdf) | Standalone architecture, authorization, and eval deck |
| [Submission Index](submission/README.md) | 48s promo media, HTML slides, and [Q&A](docs/QA.zh.md) |

</details>

---

## Quickstart

Includes a **zero-key offline planner** — run the full banking & guardrail experience with no API key required:

- **One-click**: double-click `一键启动-Windows.bat` (Windows), `一键启动-Mac.command` (macOS), or run `bash scripts/start.sh` (Linux). Builds the frontend, starts `http://localhost:8000`, and prints a LAN URL for testing on a phone.

```bash
# Manual start (Python 3.11 + uv, Node.js 20.19+ / 22.12+; see .env.example for Qwen / map keys)
cd frontend && npm ci && npm run build
cd ../backend && uv sync && uv run uvicorn app.main:app --port 8000

# Run full verification: 1,633 backend tests · 19 Playwright E2E · 85 WeChat skill checks
cd backend && uv run pytest -q
cd ../e2e && npm ci && npx playwright install chromium && npm test
cd .. && node miniprogram/scripts/check-skill.js
```

<details>
<summary>Automated evaluation API &amp; Docker Compose deployment</summary>

### Automated Evaluation API

1. `POST /api/demo/start` (`{"lang": "zh"}`): opens a fresh demo customer and sets the session cookie (include a host-matching `Origin` header on every POST).
2. `POST /api/chat` (`{"message": "给妈妈转200", "lang": "zh"}`): returns replies and the structured plan (action, tier, rule, risk signal codes, status).
3. `POST /api/plans/{id}/approve` (with `approval_hash`): confirms Yellow plans; Red plans call `/sms`, then `/verify` with `demo_pin` and the code from `GET /api/phone`.
4. `GET /api/audit/verify`: verifies the customer's SHA-256 audit chain.

### Docker Compose Deployment (Caddy Auto-HTTPS)

Copy `deploy/runtime.env.example` to `deploy/runtime.env`, fill in credentials, then run:

```bash
cd deploy && DOMAIN=bank.example.org docker compose up -d --build
# Fast profile (Qwen3.8-Flash across all routes, 1,024 thinking budget):
# DOMAIN=bank.example.org docker compose -f docker-compose.yml -f fast-model.yml up -d --build
```

Passkeys require HTTPS with `PASSKEY_RP_ID` matching the public hostname. Grant operator access with `docker compose exec api python -m app.ops make-operator someone@example.com`. Set `DEMO_TOOLS_ENABLED=false` for real-customer deployments (override `NPM_REGISTRY` if not using `registry.npmmirror.com`).

</details>

---

<sub><a href="CONTRIBUTING.md">Contributing</a> · <a href="SECURITY.md">Security</a> · Simulated funds &amp; broker · <a href="LICENSE">MIT Licence</a> · Built by Team Callisto for FinTechathon 2026</sub>

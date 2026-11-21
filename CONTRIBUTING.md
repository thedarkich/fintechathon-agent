# Contributing

Thanks for looking. This is a competition project (FinTechathon 2026, Domestic AI Track) with a simulated bank, so no real money moves, but the code is written as if it did.

## The one rule

**The AI only proposes. Fixed code decides what is allowed, and code (not the AI) states every fact.** A change must keep that true:

- the model never sees account data or tool output, never runs anything, and never writes an amount, a balance or an outcome in a reply;
- a risk signal can only raise a step's tier, never lower it;
- an approval is bound to a hash of the exact details; changing any detail voids it;
- a chat channel (the simulated WeChat, WeCom, the Mini Program, WeChat's AI skill) can ask and plan, and never approves.

The design contract is [docs/SPEC.md](docs/SPEC.md); the architecture is [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Set up

Python 3.11 with [uv](https://docs.astral.sh/uv/), Node.js 20.

```bash
cd frontend && npm ci && npm run build
cd ../backend && uv sync
uv run uvicorn app.main:app --port 8000
```

No AI key is needed: without one, the offline planner answers. Copy `.env.example` to `.env` only for the optional services (a model, maps, WeCom, the Mini Program's AppID). Never commit `.env` or any key.

## Before you send a change

```bash
bash scripts/check.sh   # ruff, the backend tests and evaluation sets, the web app build, the skill contract, the browser tests
```

CI runs the same checks (without the browser tests) on every push and pull request.

- Add a test for what you changed, through the HTTP API where you can: that is how a judge or a script sees the bank.
- A new bank action goes in `backend/app/agent/actions/` with its arguments, tier rule, resolution and reply, and a row in [docs/SPEC.md](docs/SPEC.md).
- Text a customer reads is written in both Chinese and English, by code.
- Keep the evaluation sets honest: `evals/heldout.jsonl` is never tuned on.

## Where things are

| Area | Folder |
| --- | --- |
| HTTP routes, one module per surface | `backend/app/api/` |
| Agent core: screening, router, planner, policy, executor, audit | `backend/app/agent/` |
| Simulated bank | `backend/app/bank/` |
| Web app | `frontend/src/` |
| WeChat Mini Program and its AI skill | `miniprogram/` (also mirrored to its own repository) |
| Evaluation sets | `evals/` |

## Reporting a security problem

Please don't open a public issue; see [SECURITY.md](SECURITY.md).

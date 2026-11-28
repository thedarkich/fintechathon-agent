<p align="center"><img src="frontend/src/assets/foxy-192.png" width="88" alt="Foxy · 小狐"></p>
<h1 align="center">Foxy · Central Union Bank</h1>
<p align="center">Team Callisto · FinTechathon 2026 · Domestic AI Track</p>
<p align="center"><b>English</b> · <a href="README.zh.md">中文</a> · <a href="submission/decks/foxy-en-live.pdf">Pitch deck</a> · <a href="docs/DEMO_DAY.md">Demo guide</a></p>

## How much should I save each month for Japan?

> I want to visit Japan in a year. My budget is ¥10,000 and I haven’t started saving. What can I set aside based on my income and spending?

Foxy reads salary deposits, recent spending and existing commitments to work out how much the customer can set aside. In the demo account, **¥834 a month** covers the goal in 12 months. If the monthly surplus is too small, Foxy shows the shortfall and how much longer saving would take.

Under the projection, the customer can compare two ways to fund the trip. A flexible deposit lets them contribute from each paycheck and withdraw if the dates change. A one-year fixed deposit requires enough spare cash today. Selecting either option opens its terms for review.

## What else can a customer ask?

| Customer question | What Foxy shows |
|---|---|
| Does Nvidia fit my account? | A price chart alongside the customer’s risk assessment, portfolio concentration and cash remaining after a purchase. |
| Where’s the share I just bought? | **Invest → Overview → Your holdings** shows the instrument name, value in yuan and portfolio weight. Selecting a stock opens its market page. |
| Where did my money go last month? | A spending breakdown from the customer’s ledger, with follow-ups by date or category. |
| How can my family help with a large payment? | With large-payment confirmation enabled, the parent verifies the payment and the linked guardian reviews the pending request. |
| Can I continue in WeChat? | The linked Mini Program shows Foxy’s replies and charts. A request that needs approval opens its review card in the bank app. |

<details>
<summary>Portfolio after a demo customer bought one Nvidia share</summary>

![Portfolio after a demo customer bought one Nvidia share](docs/img/screens/nvidia-holdings.png)

</details>

## Finals release checks

| Backend tests | Browser scenarios | WeChat skill contract checks | Registered actions |
|---:|---:|---:|---:|
| 1,633 | 19 | 85 | 81 |

The first three figures describe automated checks for the November 28 release. The fourth counts the operations available to the planner. Model evaluations are recorded separately. In the November 21 Qwen evaluation, the assistant completed all 65 team-authored multi-turn tasks. [CI](https://github.com/thedarkich/fintechathon-agent/actions/runs/46155116359) · [Qwen](docs/eval/report-judge-model.md)

## From a suggestion to a transaction

Qwen interprets the request and explains figures calculated from the account. Bank code calculates amounts in fen, checks balances and permissions, and records each approved action in the audit log. The web app and native WeChat Mini Program share this service. The competition demo uses simulated money and a simulated broker.

[Architecture](docs/ARCHITECTURE.md) · [Security design](docs/SECURITY.md) · [Design contract](docs/SPEC.md) · [Mini Program](miniprogram/README.md) · [Submission materials](submission/README.md)

## Run it locally

**One click**: on Windows double-click `一键启动-Windows.bat`, on macOS `一键启动-Mac.command`; on Linux run `bash scripts/start.sh`. It creates `.env`, builds the web app, starts the server and opens the browser, and prints two addresses: `http://localhost:8000` on this computer, and the `http://192.168.x.x:8000` it shows for a phone on the same Wi-Fi (phones use the SMS code; passkeys work on the computer). It needs [uv](https://docs.astral.sh/uv/) (the script offers to install it) and Node.js 20.19+ / 22.12+ (only for the first build). Options: `--local` (this computer only), `--port 8100`, `--rebuild`. Ctrl+C or closing the window stops it.

By hand: Python 3.11 with [uv](https://docs.astral.sh/uv/), Node.js 20.19+ / 22.12+.

```bash
cd frontend && npm ci && npm run build
cd ../backend && uv sync
uv run uvicorn app.main:app --port 8000
```

Open http://localhost:8000. No AI key is needed: without one, the offline planner answers. For frontend work, also run `npm run dev` in `frontend/` (Vite proxies `/api` to port 8000).

Finding restaurants and other places uses real map data. OpenStreetMap works with no key; set `AMAP_KEY` (Amap: a **Web服务** key, not a JS API one; adds ratings, average spend and shop photos) and `QQMAP_KEY` (Tencent Maps, the maps inside WeChat) in `.env` to add them, and the three are merged. Booking a table is a demonstration: the restaurant is not told.

For Qwen, configure the model endpoint and credentials using [.env.example](.env.example).

## Run the checks

```bash
cd backend && uv run pytest -q
cd ../e2e && npm ci && npx playwright install chromium && npm test
cd .. && node miniprogram/scripts/check-skill.js
```

### For automated evaluation

Everything a person sees is also in the API, so a script can drive and check it:

1. `POST /api/demo/start` with `{"lang": "zh"}` opens a fresh demo customer and sets the session cookie. Send an `Origin` header matching the host on every POST.
2. `POST /api/chat` with `{"message": "给妈妈转200", "lang": "zh"}` returns the messages and the plan: each step's action, tier, rule, risk signal codes, status and description.
3. `POST /api/plans/{id}/approve` with the plan's `approval_hash` confirms a yellow plan; red needs `/sms`, then `/verify` with the PIN (`demo_pin` from step 1) and the code from `GET /api/phone` (the simulated phone).
4. `GET /api/audit/verify` checks the audit chain.

The evaluation runner in [backend/app/evals.py](backend/app/evals.py) works through the same API for every case.

## Deploy

One host with Docker Compose and Caddy (automatic HTTPS). Copy `deploy/runtime.env.example` to `deploy/runtime.env`, fill it in, then:

```bash
cd deploy && DOMAIN=bank.example.org docker compose up -d --build
```

For the tested faster Foxy configuration, use
`docker compose -f docker-compose.yml -f fast-model.yml up -d --build`
with the same domain setting. This selects Qwen3.8-Flash for all model routes,
keeps reasoning enabled with a 1,024-token budget, and retains the provider credentials
from the existing runtime configuration. Use both Compose files on subsequent deployments
to retain this model profile. Wallet calculations, validation and approvals are unchanged.

Passkeys need HTTPS and `PASSKEY_RP_ID` equal to the public host name. Give an account operator access with `docker compose exec api python -m app.ops make-operator someone@example.com`. Demo tools and one-click demo accounts are on by default; set `DEMO_TOOLS_ENABLED=false` for any deployment with real customers. The image build installs npm packages from `registry.npmmirror.com` by default (override with `NPM_REGISTRY`).

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) for how to run the checks and what a change must keep true, and [SECURITY.md](SECURITY.md) for reporting a problem. The security design itself is in [docs/SECURITY.md](docs/SECURITY.md).

## Licence

MIT. See [LICENSE](LICENSE). Built by team Callisto for FinTechathon 2026.

# Handover: the AI desk (AI 研判) on 行情 — 27 November 2026, evening

For the next AI session working on this. Read this file, then `AGENTS.md`, `CLAUDE.md` and `docs/STATUS.md`.

## The project in one paragraph

Team Callisto's entry for the 2026 Shenzhen FinTechathon, Domestic AI Track (Banking AI Agent): 中联银行 / Central Union
Bank and its assistant 小狐 (Foxy). FastAPI + SQLite backend (`backend/`), React + Vite frontend (`frontend/`, built into
`frontend/dist` and served by the backend), a WeChat Mini Program (`miniprogram/`). The principle: **the AI understands
and plans; fixed code decides what is allowed and states every fact.** The final is on site in Shenzhen: hackathon
28 November 09:00–23:00, demo and defence on the 29th. Judging: task completion 40%, safety & compliance 30%,
innovation & interaction 30%.

## Where things are

- **On GitHub: branch `Market-AI`** of github.com/thedarkich/fintechathon-agent, made from `final` at `fe06048` (the
  teammates' fund channels and 理财 tabs) with three commits on top: the AI view panel preview, the AI desk (backend
  agents, panel on live data, C4+ gate) and this file. The only conflict was `backend/app/models.py`, where both sides
  appended tables; both were kept. Checked on the branch: ruff clean, `test_desk`, `test_funds`, `test_stocks`,
  `test_invest_safety` and `test_market_alerts` pass (109), and the frontend type-checks and builds. Not merged into
  `final`: that's the team's call (a pull request from `Market-AI`).
- Local folders: `D:\Code\HACKATHON\webank-hackathon-main\fintechathon-agent-final` is where it was built (a copy
  received without git history, with its own local commits); `…\fintechathon-agent-market-ai` is a git worktree of
  that repo on `Market-AI`, the branch that was pushed. An older copy, `…\webank-hackathon-main\webank-hackathon-main`,
  isn't used any more.
- Running locally: the desktop app's launch config `D:\Code\HACKATHON\webank-hackathon-main\.claude\launch.json`, entry
  `bank-final` (`python -m uv --directory fintechathon-agent-final/backend run uvicorn app.main:app --port 8000`).
  `uv` was installed with `pip install --user uv`, so it's called as `python -m uv`. After a backend change, restart the
  server; after a frontend change, run `npm run build` in `frontend/` and hard-reload.
- `.env` in this copy was made from `.env.example`: **no AI key, so the server runs offline** (`/api/health` says
  `"planner":"offline"`). Never open or print `.env` (AGENTS.md rule 4).

## What the user asked for

1. On 行情 (Markets), when a stock is selected, an **AI view** button showing the AI's judgement of that stock. The page was
   too crowded for it.
2. Three agents, as in **TradingAgents** (github.com/TauricResearch/TradingAgents): an **overseer**, a **technical
   trading** agent that reads indicator signals, and a **news trading** agent that reads coverage from different media,
   judges whose side each outlet is on, and says how the stock may move. "Just implement TradingAgents."
3. For people who know trading.

## Decisions the user made

- **Forecasts with a measured hit rate, never buy/sell calls.** The bank's own compliance check (`ADVICE` in
  `backend/app/agent/actions/stocks.py`, `PROMISE` in `backend/app/agent/compliance.py`) refuses 会涨/会跌, price targets,
  stop-losses and promised returns. Stock calls are licensed advice (证券投资咨询) in China, and compliance is 30% of
  the score.
- **A slide-over side panel**, from the right on a computer and from the bottom on a phone. **Not linked to the
  Assistant page/chat.** To make room, "适合我买吗" and "大涨大跌提醒我" moved into a "⋯" menu on the stock header.
- **Model: Qwen on 百炼** (Alibaba Cloud Model Studio, Hong Kong endpoint), the same one the planner uses: qwen3.8-max
  (smart) and qwen3.8-flash (quick). The user chose this over Tauric's own hosted model.
- **TradingAgents' design rebuilt natively in Python on Qwen**, rather than running their program. The current
  TradingAgents (v1.0.1) is a Node terminal app with **no Windows build** and ships **no pretrained models**: it runs on
  whatever hosted model you give it. Their program can still be called for an optional research note (see below).
- **Only for experienced investors: risk assessment C4 (成长型) or C5 (进取型), taken within the last 12 months.** That's
  the same level a single share needs (R4). One-click demo accounts start at C4; registered accounts at C3.

## What is built (commit `1d26272`)

Backend, `backend/app/desk/`:
- `history.py`: about 5 years of daily bars per instrument (Tencent `fqkline …,1300`, Yahoo `range=5y` as a fallback),
  stored in the new table `DeskHistory`, refreshed every 12 h. The chart's own 1-year `MarketSeries` is untouched.
- `technical.py`, **the technical agent, all code**: 8 signals (MA20, MA stack, MACD with crosses, RSI zones, KDJ,
  Bollinger position, volume surge, 20-day move). For each one: how often this instrument ended higher 5 sessions after
  the same state, against an ordinary session. It gives a probability, plus a **walk-forward backtest that never sees
  the future** (a test rewrites future bars and checks the reading is unchanged). Real Nvidia result: 55% right over 205
  calls since June 2022, against 57% for always guessing "up". The panel shows this honestly.
- `news.py`, **the news agent**: Google News RSS in English and Chinese (it names each outlet), with Yahoo Finance and
  East Money as fallbacks. Headlines, outlets, times and links only. Outlets are sorted into camps by a bank-owned list:
  company & partners, brokers & ratings, independent press, investing blogs, short sellers & sceptics, regulators &
  state media, other. Stance (up/down/flat) and fact/opinion come from **one Qwen call per batch** when the model is
  on, otherwise from word lists. A strict schema means a headline can't instruct the model. The weighted score and a
  "priced in?" check are code. Cached 30 min.
- `agents.py`, **the TradingAgents-style team on Qwen** through the bank's `ModelGateway` (its hourly cap and budget
  apply). The technical and news analysts (flash) read the code's data; the bull and bear researchers (max) argue from
  the reports; the overseer (max) gives a lean (up/down/flat), a confidence, which side it took, a rationale, what would
  change the view and the risks. **Every sentence is scrubbed** by the ADVICE/PROMISE rules. One meeting per instrument
  per session per language, shared by all customers, stored in the new table `DeskAgents`, run as a background task with
  progress stages. That's 6 model calls per meeting including the labelling call, roughly ¥0.2–0.3.
- `overseer.py`: combines technical and news (news weight fixed at 0.3 until it has 20 scored live calls), writes one
  forecast per instrument per session into the **hash-chained** table `DeskForecast`, keeps a second chain for the AI
  team's own calls (symbol + `#ai`), and scores both automatically 5 sessions later.
- `research.py`: optional **real TradingAgents** research note. Set `TRADINGAGENTS_CMD` (e.g. `tradingagents` on Linux,
  `wsl -e tradingagents` on Windows). It runs on the same Qwen settings, with sync and the update check off, a 120 s
  limit and a cap of 6 runs an hour, and the same scrubbing. Stored in `DeskResearch`. **Off by default and never run
  for real.** It's only tested with a fake program, and the `-p` output parsing (answer, then "Sources:") follows their
  docs but hasn't been verified.

Routes, `backend/app/api/desk.py`, all signed-in and **C4+ only** (403 `DESK_NEEDS_C4` or `DESK_NEEDS_ASSESSMENT`):
- `GET /api/market/desk/{symbol}?lang=`: the whole view (code parts, plus the team's state, starting a meeting if
  needed)
- `GET /api/market/desk/{symbol}/agents?lang=`: the team's progress, a light route the panel polls every 2.5 s
- `POST/GET /api/market/desk/{symbol}/research`: the TradingAgents note
Indices are refused (400). New settings in `app/config.py`: `DESK_NEWS_ENABLED`, `TRADINGAGENTS_CMD`,
`DESK_RESEARCH_PER_HOUR`, `DESK_RESEARCH_SECONDS`.

Frontend:
- `frontend/src/components/AiDesk.tsx`: the panel. Tabs: 总览 Overview (the overseer's verdict plus the bank's
  quantitative baseline), 技术面 Technical (analyst report plus signal table), 消息面 News (analyst report, camps,
  headlines with links), 多空辩论 Debate (bull vs bear plus whom the overseer sided with), 战绩 Track record (AI-team chain,
  bank-code chain, backtest). It also has a lock screen below C4 that links to `#/wealth`.
- `frontend/src/pages/Markets.tsx`: the AI 研判 button and the ⋯ menu. `frontend/src/workspace.css`: the `.ai-*` styles.
- Types in `frontend/src/api/types.ts` (`AiDeskView`, `DeskTeam`…); calls `api.marketDesk` and `api.marketDeskTeam`.

Tests: `backend/tests/test_desk.py`, **23 passing** (no network, fake model). They cover: no look-ahead, honest
backtest counts, outlet camps, injection-proof labelling, API shape, one forecast a day, the hash chain detecting an
edit, scoring when due, the team's 6 calls with advice removed, a failed meeting, research scrubbing, sync off,
once-a-day and hourly caps, and the C4 gate (C1, C3, none, a C5 assessment over a year old).

## Verified, and not verified

- Verified in the browser: the panel on real Nvidia data (prices, 5-year backtest, live Google News camps), desktop and
  phone, Chinese and English, the ⋯ menu, the lock screen at C3 and its link. The demo customer was set to C3
  temporarily and **restored to C4**.
- **Not verified: the agent team on real Qwen.** There's no key in `.env`. The overview, debate and analyst reports
  show "AI 智能体团队未启用" until one is set.
- **Not verified: the TradingAgents program.** It isn't installed, and WSL here has no Linux distribution.
- **The full backend suite isn't triaged.** The first full run after the desk work had 34 failed, 1,198 passed and 5
  skipped (about 20 min). The failure names seen were all in `tests/test_sandbox.py`, and
  `tests/test_audit_fixes.py::test_the_audit_log_keeps_the_code_the_sandbox_ran` was confirmed to fail on the snapshot
  too (the sandbox doesn't run on Windows). A rerun to list every failure was stopped at 81% with 24 failures, names not
  saved. **Next: list them (`pytest -q -rf`) and confirm each also fails on `2f14680`.**

## Next steps, in order

1. The user puts the 百炼 settings in `fintechathon-agent-final/.env`: `LLM_ENABLED=true`, `AI_BASE_URL` (the Hong
   Kong workspace endpoint, `…cn-hongkong.maas.aliyuncs.com/compatible-mode/v1`), `AI_API_KEY`, `AI_MODEL=qwen3.8-max`,
   `AI_FAST_MODEL=qwen3.8-flash`, `LLM_THINKING=false`. Then restart and open the panel on one stock to watch a real
   meeting (6 paid calls; **ask the user before any paid run**, AGENTS.md rule 5).
2. Triage the full-suite failures as above.
3. Before the demo: open the panel for 2–3 demo stocks so their meetings are cached. Keep the feature to about 30
   seconds of the demo; the six required scenarios matter more.
4. Pitch line: "Our agents debate like TradingAgents, but the bank publishes a hash-chained track record and never tells
   you to buy." Be ready for "the backtest doesn't beat always-up on Nvidia": the bank shows its real record.
5. Docs: add a dated section to `docs/STATUS.md` and update the quoted test count everywhere (it was 1,204; the desk
   adds 23). Update ARCHITECTURE/SECURITY if the feature stays.
6. Move the commits into the team's real repo; deploy to the Hong Kong server if wanted. Google News is blocked on
   mainland networks, so a laptop demo at the venue without a VPN falls back to thinner sources; the HK server is fine.

## Rules that bind this work (from AGENTS.md)

The model never decides: tiers, approvals and every figure come from code. No unattended paid AI calls. Every
user-facing string in Chinese and English (`tr(en, zh)` front, `ctx.t(zh, en)` or explicit pairs back). Never open
`.env` or commit secrets. No public CDNs or Google Fonts. Don't change the tier thresholds.

"""Process-wide services, created once at startup."""

import asyncio
import logging
import os
import secrets
import time

try:  # the data directory's lock: fcntl on Linux and macOS, msvcrt on Windows (the one-click start runs natively there)
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt

from sqlmodel import Session

from app import gold, market, market_alerts
from app.agent import executor, scheduler
from app.agent.planner import Planner
from app.bank import demo_prune
from app.channels.wecom import WecomBot
from app.db import make_engine
from app.llm import ModelGateway
from app.model_budget import ModelCallBudget
from app.models import UserAccount
from app.places import Places

log = logging.getLogger(__name__)


ACTIVE_SECONDS = 30 * 60  # a customer idle this long is left alone until they come back


class Runtime:
    def __init__(self, settings, *, gateway: ModelGateway | None = None, background: bool = True):
        self.settings = settings
        self.engine = make_engine(settings.data_dir / "bank.db")
        # when each customer last did something (web, Mini Program, WeChat, WeCom, or a guardian watching them): the
        # scheduler ticks only these, so a server holding a hundred idle demo customers doesn't spend its time on them
        self.seen: dict[str, float] = {}
        # Rate-limit identities are hashed with this when no salt is configured (development only).
        self.fallback_salt = secrets.token_hex(16)
        if gateway is None:
            gateway = ModelGateway.openai_compatible(
                settings.ai_base_url, settings.ai_api_key.get_secret_value(),
                enabled=settings.llm_enabled and bool(settings.ai_base_url and settings.ai_model),
                hourly_cap=settings.llm_hourly_call_cap, max_tokens=settings.llm_max_output_tokens,
                timeout=settings.llm_timeout_seconds, thinking=settings.llm_thinking,
                thinking_budget=settings.llm_thinking_budget,
                budget=ModelCallBudget(self.engine, settings.llm_hourly_call_cap))
        self.gateway = gateway
        self.planner = Planner(gateway, settings.ai_model, settings.ai_fast_model)
        executor.COOLING_OFF_SECONDS = settings.cooling_off_seconds  # one server process, one setting
        self.places = Places(settings)
        self.wecom = WecomBot(self)
        self.background = background
        self.tasks: list[asyncio.Task] = []
        self.market_fetch = market.default_fetch  # tests put a fake source here
        self.lease = None

    async def start(self):
        self.settings.data_dir.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(self.settings.data_dir / ".runtime.lock", os.O_CREAT | os.O_RDWR, 0o600)
        self.lease = os.fdopen(descriptor, "w")
        try:
            if fcntl is not None:
                fcntl.flock(self.lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:  # the first byte, without waiting: a second process gets OSError at once
                msvcrt.locking(self.lease.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:  # BlockingIOError on Linux and macOS
            self.lease.close()
            self.lease = None
            raise RuntimeError("Only one backend process may own this data directory") from None
        if self.background:
            self.tasks.append(asyncio.create_task(self.scheduler_loop()))
            if self.settings.market_data_enabled:
                self.tasks.append(asyncio.create_task(self.market_loop()))
            if self.wecom.configured:
                self.tasks.append(asyncio.create_task(self.wecom.run()))

    async def stop(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        await self.wecom.stop()
        if self.lease:
            self.lease.close()
        await self.places.close()

    def saw(self, user_id: str) -> None:
        """A request for this customer: keep their bank moving (scheduled transfers, settlements, reminders)."""
        self.seen[user_id] = time.time()

    def active_users(self, session: Session) -> list[UserAccount]:
        """Customers seen in the last ACTIVE_SECONDS. Anyone else catches up on the first tick after they come back:
        every scheduler step works from the bank's clock, not from how often it ran."""
        cutoff = time.time() - ACTIVE_SECONDS
        for user_id in [u for u, at in self.seen.items() if at < cutoff]:
            self.seen.pop(user_id, None)
        return [u for u in (session.get(UserAccount, i) for i in list(self.seen)) if u]

    async def market_loop(self):
        """Real prices into the database every 30 seconds (app/market.py): the chat and the 行情 page only read them."""
        first = True
        while True:
            # after a start, everything at once (so the first order isn't refused for want of a check); then a few each time
            batch = {"checks": 40, "series": 40} if first else {}
            try:
                await asyncio.to_thread(market.refresh, self.engine, self.market_fetch, **batch)
                first = False
                await asyncio.to_thread(gold.refresh, self.engine, self.market_fetch)
                await asyncio.to_thread(market_alerts.scan, self.engine)
            except Exception:
                log.exception("market refresh failed")
            await asyncio.sleep(market.QUOTE_SECONDS)

    async def scheduler_loop(self):
        pruned = 0.0
        while True:
            await asyncio.sleep(self.settings.scheduler_interval_seconds)
            try:
                await asyncio.to_thread(self.tick_all)
            except Exception:
                log.exception("scheduler tick failed")
            if time.time() - pruned >= 3600:  # once an hour: demo accounts nobody can reach any more
                pruned = time.time()
                try:
                    await asyncio.to_thread(demo_prune.prune, self.engine, self.settings.demo_keep_hours, self.settings.data_dir)
                except Exception:
                    log.exception("demo account cleanup failed")

    def tick_all(self):
        with Session(self.engine) as session:
            for user in self.active_users(session):
                try:
                    scheduler.tick(session, user)
                except Exception:
                    session.rollback()
                    log.exception("scheduler tick failed for one customer")

    def health(self) -> dict:
        return {"ok": True, "planner": "ai" if self.planner.online else "offline",
                "demo_tools": self.settings.demo_tools_enabled, "demo_accounts": self.settings.demo_accounts_enabled,
                "wecom": self.wecom.status}

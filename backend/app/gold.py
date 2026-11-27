"""Real gold prices, and the institutions a customer can buy gold from through the bank app.

One reference price for everything: London spot gold (Tencent's quote, US dollars an ounce), checked against COMEX
gold (Yahoo Finance) and turned into yuan a gram with the checked dollar rate. Each institution then quotes its own
buying and buy-back price around that reference, as a bank's gold account or a jeweller does, and the customer
chooses where to buy, side by side: the bank's own gold account (积存金, from one gram), a partner jeweller's bars
(physical gold to collect or have delivered) or the gold ETF through the partner broker. The price is real; the
institutions other than the bank and the money are the demo's.

Read in the background with the share prices (market.refresh); a request only reads MarketQuote / MarketSeries.
"""

from __future__ import annotations

import json
import logging
import math
import time
import urllib.parse
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone

from sqlmodel import Session

from app.models import MarketQuote, MarketSeries

log = logging.getLogger(__name__)

SYMBOL = "XAU"  # the reference price's row in MarketQuote / MarketSeries
TENCENT = "hf_XAU"  # London spot gold, US dollars a troy ounce
YAHOO = "GC=F"  # COMEX gold futures: the second source (a futures price sits a little above spot)
AGREE = 0.02  # spot and the nearest future agree within 2%
OUNCE_GRAMS = 31.1035
RISK = 3  # gold's price swings: R3 (中风险) for every institution here
SOURCE = ("腾讯财经 · 伦敦金现货", "Tencent · London spot gold")
CHECKER = ("雅虎财经 · COMEX 黄金", "Yahoo Finance · COMEX gold")
WARNING = ("黄金价格会波动，可能亏损；黄金账户和金条都不是存款，不受存款保险保障。",
           "The gold price moves and you can lose money; a gold account or a bar is not a deposit and has no deposit insurance.")


@dataclass(frozen=True)
class Provider:
    code: str
    name: str
    name_en: str
    kind: str  # account: grams kept for you | bar: physical bars
    buy_bp: int  # the institution's buying price over the reference, in hundredths of a percent
    sell_bp: int  # its buy-back price under the reference
    min_g: float  # the least you can buy
    step_g: float  # grams come in this step
    physical: tuple[str, str]
    note: tuple[str, str]


PROVIDERS: tuple[Provider, ...] = (
    Provider("bank", "中联积存金", "Central Union Gold Account", "account", 40, 40, 1, 0.01,
             ("可按 10 克整数倍换成合作金店的金条", "Can be turned into a partner jeweller's bars, 10 g at a time"),
             ("按克计价，随买随卖，银行代为保管", "Priced by the gram, bought and sold any time, kept by the bank")),
    Provider("jeweller", "合作金店 · 投资金条", "Partner jeweller · investment bars", "bar", 180, 120, 10, 10,
             ("门店自提，或保价邮寄（运费 ¥30）", "Collect in store, or insured delivery (¥30)"),
             ("Au99.99 金条，10 克起；买入价含加工费，回购按金店回购价", "Au99.99 bars from 10 g; the price includes making, buy-back at the jeweller's price")),
)
BY_CODE = {p.code: p for p in PROVIDERS}
ETF_SYMBOL = "518880"  # 黄金ETF, in app/market.py's catalogue: bought through the partner broker like any fund


# --- reading the sources ---

def parse(raw: str) -> dict | None:
    """Tencent's 'v_hf_XAU="3645.44,2.22,3645.44,3645.79,3666.32,3557.80,14:02:00,3566.26,3566.84,0,0,0,2026-11-27,伦敦金";'
    : the price, the day's move in %, bid, ask, high, low, the time, the previous close, ..., the day (Beijing time)."""
    if "=" not in raw:
        return None
    fields = raw.split("=", 1)[1].strip().strip(';').strip().strip('"').split(",")
    if len(fields) < 13:
        return None
    try:
        price, prev = float(fields[0]), float(fields[7])
    except ValueError:
        return None
    if not price > 0 or not math.isfinite(price):
        return None
    prev = prev if prev > 0 else price
    try:
        at = datetime.strptime(f"{fields[12]} {fields[6]}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone(timedelta(hours=8)))
    except ValueError:
        at = None
    return {"price": price, "prev_close": prev, "change_pct": round((price - prev) / prev * 100, 2),
            "at": at.astimezone(UTC).isoformat() if at else None}


def refresh(engine, get, now: float | None = None, *, check: bool = True, history: bool = True) -> dict:
    """One read of the reference price; a check against the second source and a year of daily closes when due.
    Like market.refresh: nothing held in the database while a source is asked."""
    from app.market import CHECK_SECONDS, HISTORY_URL, QUOTE_URL, SERIES_SECONDS, fetch_check

    now = time.time() if now is None else now
    done = {"gold": 0, "gold_checked": 0, "gold_series": 0}
    try:
        q = parse(get(QUOTE_URL + TENCENT).decode("gbk", "replace"))
    except Exception:  # noqa: BLE001 - the last good price stays, with its time
        log.warning("gold price could not be read")
        q = None
    with Session(engine) as session:
        row = session.get(MarketQuote, SYMBOL)
        if q:
            row = row or MarketQuote(symbol=SYMBOL, price=q["price"], prev_close=q["prev_close"], change_pct=0.0, fetched_at=int(now))
            if row.check_price and abs(q["price"] - row.check_price) / row.check_price > AGREE / 2:
                row.checked = None
            row.price, row.prev_close, row.change_pct, row.at, row.fetched_at = q["price"], q["prev_close"], q["change_pct"], q["at"], int(now)
            row.full_code = TENCENT
            session.add(row)
            session.commit()
            done["gold"] = 1
        due_check = check and row is not None and (row.checked is None or now - (row.checked_at or 0) >= CHECK_SECONDS)
        series = session.get(MarketSeries, SYMBOL)
        due_history = history and (series is None or now - series.fetched_at >= SERIES_SECONDS)
        session.rollback()
    if due_check:
        try:
            other = fetch_check(get, YAHOO)
        except Exception:  # noqa: BLE001
            other = None
        with Session(engine) as session:
            row = session.get(MarketQuote, SYMBOL)
            if row is not None:
                row.checked = bool(other) and abs(other - row.price) / row.price <= AGREE
                row.check_price, row.checked_at = other, int(now)
                session.add(row)
                session.commit()
                done["gold_checked"] = 1
    if due_history:
        try:
            data = json.loads(get(HISTORY_URL.format(symbol=urllib.parse.quote(YAHOO))))["chart"]["result"][0]
            offset = data["meta"].get("gmtoffset", 0)
            closes = data["indicators"]["quote"][0].get("close") or []
            points = [[datetime.fromtimestamp(t + offset, UTC).date().isoformat(), round(c, 2)]
                      for t, c in zip(data["timestamp"], closes, strict=False) if c]
        except Exception:  # noqa: BLE001
            log.info("gold history could not be read")
            points = []
        if len(points) >= 2:
            with Session(engine) as session:
                row = session.get(MarketSeries, SYMBOL) or MarketSeries(symbol=SYMBOL, fetched_at=int(now))
                row.points, row.fetched_at = points[-260:], int(now)
                session.add(row)
                session.commit()
                done["gold_series"] = 1
    return done


# --- what the bank's code reads ---

def quote(session: Session, now: float | None = None) -> dict | None:
    """The reference price in dollars an ounce and yuan a gram, with its time, whether it is checked and fresh."""
    from app.market import STALE_SECONDS

    row = session.get(MarketQuote, SYMBOL)
    rate_row = session.get(MarketQuote, "USDCNY")
    if row is None or rate_row is None:
        return None
    now = time.time() if now is None else now
    at = datetime.fromisoformat(row.at) if row.at else None
    gram = row.price * rate_row.price / OUNCE_GRAMS
    return {"usd_oz": row.price, "cny_g": round(gram, 2), "prev_cny_g": round(row.prev_close * rate_row.price / OUNCE_GRAMS, 2),
            "change_pct": row.change_pct, "at": row.at, "fx": rate_row.price,
            # gold trades round the clock on weekdays: open when the price itself is from the last half hour
            "open": at is not None and (now - at.timestamp()) < 30 * 60,
            "fresh": now - row.fetched_at < STALE_SECONDS, "checked": bool(row.checked) and bool(rate_row.checked),
            "check_price": row.check_price}


def prices(p: Provider, gram: float) -> tuple[float, float]:
    """The institution's buying and buy-back price for a gram."""
    return round(gram * (1 + p.buy_bp / 10_000), 2), round(gram * (1 - p.sell_bp / 10_000), 2)


def series_cny(session: Session, days: int) -> list[list]:
    """Daily closes in yuan a gram (at today's dollar rate), oldest first."""
    row = session.get(MarketSeries, SYMBOL)
    rate = session.get(MarketQuote, "USDCNY")
    if row is None or not row.points or rate is None:
        return []
    start = (datetime.fromisoformat(row.points[-1][0]) - timedelta(days=days)).date().isoformat()
    return [[d, round(c * rate.price / OUNCE_GRAMS, 2)] for d, c in row.points if d >= start]


def time_text(at: str | None, lang: str) -> str:
    if not at:
        return ""
    local = datetime.fromisoformat(at).astimezone(timezone(timedelta(hours=8)))
    return f"{local.month}月{local.day}日 {local:%H:%M}（北京时间）" if lang == "zh" else f"{local:%d %b %H:%M} Beijing time"

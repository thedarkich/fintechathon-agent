"""Long daily history for the AI desk: about five years of bars, so the technical agent's walk-forward test has a few
hundred forecasts to be scored on instead of a few dozen.

Read on demand when someone opens the desk for an instrument, at most every HISTORY_SECONDS, from the same two
sources as the chart (Tencent first, Yahoo if Tencent fails). No database transaction is open while a source is read
(see market.refresh). Without a network answer, the chart's own year of bars is used.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.parse
from datetime import UTC, datetime

from sqlmodel import Session

from app import market
from app.models import DeskHistory, MarketQuote, MarketSeries

log = logging.getLogger(__name__)

HISTORY_SECONDS = 12 * 3600
LONG_KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={code},day,,,1300,"
LONG_YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5y&interval=1d"


def fetch_long(get, instrument: market.Instrument, full_code: str | None) -> list[list]:
    code = "us" + full_code if instrument.market == "us" and full_code else instrument.tencent
    try:
        data = json.loads(get(LONG_KLINE_URL.format(code=code)))["data"][code]
        rows = data.get("day") or data.get("qfqday") or []  # [day, open, close, high, low, volume]
        points = [b for r in rows if len(r) > 2 and (b := market.bar(r[0], r[2], r[1], *(r[3:6] if len(r) > 5 else ())))]
        if len(points) >= 260:
            return points
    except Exception:  # noqa: BLE001 - Yahoo is tried next
        log.info("tencent long history failed for %s", instrument.symbol)
    data = json.loads(get(LONG_YAHOO_URL.format(symbol=urllib.parse.quote(instrument.yahoo))))["chart"]["result"][0]
    offset = data["meta"].get("gmtoffset", 0)
    q = data["indicators"]["quote"][0]
    days = [datetime.fromtimestamp(t + offset, UTC).date().isoformat() for t in data["timestamp"]]
    column = lambda name: q.get(name) or [None] * len(days)  # noqa: E731
    return [b for d, c, o, h, lo, v in zip(days, column("close"), column("open"), column("high"), column("low"), column("volume"),
                                           strict=False) if (b := market.bar(d, c, o, h, lo, v))]


def bars(engine, get, instrument: market.Instrument, now: float | None = None) -> list[list]:
    """The longest history we have for one instrument, oldest first, every bar [day, close, open, high, low, volume].
    The chart's latest bars are laid over the long ones, so the two never disagree about recent days."""
    now = time.time() if now is None else now
    with Session(engine) as session:
        have = session.get(DeskHistory, instrument.symbol)
        recent = session.get(MarketSeries, instrument.symbol)
        quote = session.get(MarketQuote, instrument.symbol)
        long_points = list(have.points) if have else []
        fresh = have is not None and now - have.fetched_at < HISTORY_SECONDS
        recent_points = [b for b in (recent.points if recent else []) if len(b) >= 6]
        full_code = quote.full_code if quote else None
        session.rollback()
    if not fresh:
        try:
            got = fetch_long(get, instrument, full_code)
        except Exception:  # noqa: BLE001 - the year the chart has is used instead
            log.info("long history could not be read for %s", instrument.symbol)
            got = []
        if len(got) >= len(long_points) and got:
            long_points = got
            with Session(engine) as session:
                row = session.get(DeskHistory, instrument.symbol) or DeskHistory(symbol=instrument.symbol, fetched_at=int(now))
                row.points, row.fetched_at = got, int(now)
                session.add(row)
                session.commit()
    merged = {b[0]: b for b in long_points if len(b) >= 6}
    for b in recent_points:
        merged[b[0]] = b
    return [merged[d] for d in sorted(merged)]

"""The 行情 page: real prices for the catalogue, one instrument's chart, and the customer's shares at the partner broker.
Read only: buying and selling go through the assistant's card (PIN and SMS code), like every other payment."""

from typing import Literal

from fastapi import APIRouter, Depends, Request
from sqlmodel import Session

from app import charts, clock, indicators, market
from app.agent.actions.stocks import PERIOD_DAYS, limit_pct, positions_run
from app.agent.core import Ctx
from app.api.accounts import throttle
from app.api.security import problem, require_user
from app.bank.demo_prune import DEMO_DOMAIN
from app.investing import practice
from app.models import MarketQuote, MarketSeries, UserAccount

router = APIRouter(prefix="/api/market", dependencies=[Depends(require_user)])
Lang = Literal["zh", "en"]


def spark(session: Session, instrument: market.Instrument) -> list[float]:
    """The last month's closes as heights between its low (0) and high (100), for the list's small charts."""
    closes = [p[1] for p in market.series(session, instrument, 31)]
    if len(closes) < 2:
        return []
    low, high = min(closes), max(closes)
    return [round((c - low) / ((high - low) or 1) * 100, 1) for c in closes]


def hk_ok(session: Session, user_id: str) -> bool:
    """港股通 is open on the one-click demo accounts (app/agent/actions/stocks.py hk_open)."""
    user = session.get(UserAccount, user_id)
    return bool(user and (user.email.endswith(DEMO_DOMAIN) or practice(user)))


def tradable(instrument: market.Instrument, hk: bool) -> bool:
    return instrument.kind != "index" and (instrument.market != "hk" or hk)


def row(session: Session, instrument: market.Instrument, lang: str, hk: bool = False) -> dict | None:
    q = market.quote(session, instrument)
    if q is None:
        return None
    return {"symbol": q["symbol"], "name": q["name"] if lang == "zh" else q["name_en"], "kind": q["kind"], "market": q["market"],
            "price": market.price_text(q["price"], q["currency"], q["kind"]), "change_pct": q["change_pct"],
            "cap": market.cap_text(q["market_cap"], q["currency"], lang), "open": q["open"], "checked": q["checked"],
            "at": market.time_text(q["at"], q["market"], lang), "tradable": tradable(instrument, hk), "limit_pct": limit_pct(instrument),
            "risk": q["risk"], "spark": spark(session, instrument)}


@router.get("/gold")
async def gold_view(request: Request, lang: Lang = "zh", user_id: str = Depends(require_user)):
    from app import gold
    from app.agent.actions.gold import offers
    from app.agent.actions.gold import positions_run as gold_positions

    throttle(request, [("market-read", user_id, 60, 120)])
    with Session(request.app.state.runtime.engine) as session:
        user = session.get(UserAccount, user_id)
        ctx = Ctx(session=session, user=user, now=clock.now(session, user_id), lang=lang)
        q = gold.quote(session)
        if q is None:
            return {"quote": None, "offers": [], "held": gold_positions(ctx), "chart": None}
        card = {"type": "gold", "quote": q, "offers": offers(ctx, q), "series": gold.series_cny(session, 92)}
        return {"quote": {**q, "time": gold.time_text(q["at"], lang)}, "offers": card["offers"], "held": gold_positions(ctx),
                "chart": charts.for_card(card, lang), "risk": gold.RISK}


@router.get("/funds")
async def fund_shelf(request: Request, lang: Lang = "zh", user_id: str = Depends(require_user)):
    """The fund shelf by fund company (app/funds.py) and the customer's 定投 plans (actions/funds.py)."""
    from app import funds
    from app.agent.actions.funds import WARNING, plans_run
    from app.agent.actions.wealth import profile

    throttle(request, [("market-read", user_id, 60, 120)])
    with Session(request.app.state.runtime.engine) as session:
        user = session.get(UserAccount, user_id)
        ctx = Ctx(session=session, user=user, now=clock.now(session, user_id), lang=lang)
        p = profile(ctx)
        level = p.level if p else None
        from app.agent.actions.funds import bank_positions
        from app.agent.actions.stocks import positions_run as broker_positions

        items = funds.shelf(session, lang, level)
        for row in items:
            instrument = market.BY_SYMBOL[row["symbol"]]
            row["channels"] = funds.channels(instrument, market.quote(session, instrument), lang)
            row["can_buy"] = row["suitable"] or practice(user)
        shelf_symbols = {i.symbol for i in funds.SHELF}
        held = [{**i, "channel": "broker", "units": i["shares"], "manager": funds.manager_name(market.BY_SYMBOL[i["symbol"]].manager, lang),
                 "risk": market.BY_SYMBOL[i["symbol"]].risk, "name": i["name"] if lang == "zh" else i["name_en"]}
                for i in broker_positions(ctx, {})["items"] if i["symbol"] in shelf_symbols] + bank_positions(ctx)["items"]
        return {"items": items, "held": held, "bank_note": funds.BANK_NOTE[0 if lang == "zh" else 1],
                "managers": funds.managers(lang), "groups": funds.groups(lang),
                "level": level, "plans": plans_run(ctx, {}), "note": funds.NOTE[0 if lang == "zh" else 1],
                "warning": WARNING[0 if lang == "zh" else 1]}


@router.get("/fund/{symbol}")
async def fund_profile(request: Request, symbol: str, lang: Lang = "zh", user_id: str = Depends(require_user)):
    """One fund in full (app/funds.py profile), its three-month chart and its two channels."""
    from app import funds
    from app.agent.actions.wealth import profile

    throttle(request, [("market-read", user_id, 60, 120)])
    instrument = market.BY_SYMBOL.get(symbol.upper()) if len(symbol) <= 12 else None
    if instrument is None or instrument.manager is None:
        raise problem(404, "No such fund.", "没有这只基金。", "SYMBOL_NOT_FOUND")
    with Session(request.app.state.runtime.engine) as session:
        user = session.get(UserAccount, user_id)
        ctx = Ctx(session=session, user=user, now=clock.now(session, user_id), lang=lang)
        p = profile(ctx)
        data = funds.profile(session, instrument, lang, p.level if p else None)
        if data:
            data["can_buy"] = data.get("suitable", False) or practice(user)
        q = market.quote(session, instrument)
        if data is None or q is None:
            raise problem(503, "Market prices can't be read right now.", "行情暂时读不到。", "MARKET_UNAVAILABLE")
        card = {"items": [q], "period": "3m", "series": {"symbol": instrument.symbol, "points": market.series(session, instrument, PERIOD_DAYS["3m"])}}
        return {**data, "chart": charts.market_chart(card, lang), "channels": funds.channels(instrument, q, lang)}


@router.get("/watchlist")
async def watchlist(request: Request, lang: Lang = "zh", user_id: str = Depends(require_user)):
    throttle(request, [("market-read", user_id, 60, 120)])
    with Session(request.app.state.runtime.engine) as session:
        hk = hk_ok(session, user_id)
        items = [r for i in market.CATALOGUE if (r := row(session, i, lang, hk))]
        rates = {c: market.fx(session, c) for c in ("USD", "HKD")}
    return {"items": items, "fx": rates, "live": request.app.state.runtime.settings.market_data_enabled}


@router.get("/chart/{symbol}")
async def chart(request: Request, symbol: str, period: Literal["5d", "1m", "3m", "6m", "1y"] = "1m", lang: Lang = "zh",
                user_id: str = Depends(require_user)):
    throttle(request, [("market-read", user_id, 60, 120)])
    instrument = market.BY_SYMBOL.get(symbol.upper()) if len(symbol) <= 12 else None
    if instrument is None:
        raise problem(404, "No such instrument.", "没有这个代码。", "SYMBOL_NOT_FOUND")
    with Session(request.app.state.runtime.engine) as session:
        q = market.quote(session, instrument)
        if q is None:
            raise problem(503, "Market prices can't be read right now.", "行情暂时读不到。", "MARKET_UNAVAILABLE")
        card = {"items": [q], "period": period,
                "series": {"symbol": instrument.symbol, "points": market.series(session, instrument, PERIOD_DAYS[period])}}
    return {"chart": charts.market_chart(card, lang)}


@router.get("/positions")
async def holdings(request: Request, lang: Lang = "zh", user_id: str = Depends(require_user)):
    with Session(request.app.state.runtime.engine) as session:
        user = session.get(UserAccount, user_id)
        ctx = Ctx(session=session, user=user, now=clock.now(session, user_id), lang=lang)
        result = positions_run(ctx, {})
        for item in result["items"]:
            item["name"] = item["name"] if lang == "zh" else item["name_en"]
    return {**result, "chart": charts.stock_positions_chart({"type": "stock_positions", **result}, lang)}


# where each listing trades, from the source's own code (NVDA.OQ is Nasdaq)
EXCHANGES = {".OQ": ("纳斯达克", "NASDAQ"), ".N": ("纽交所", "NYSE"), ".AM": ("纽交所 Arca", "NYSE Arca")}


def exchange(instrument: market.Instrument, full_code: str | None, zh: bool) -> str:
    if instrument.kind == "index":
        return "指数" if zh else "Index"
    if instrument.market == "hk":
        return "港交所" if zh else "HKEX"
    if instrument.market == "cn":
        return ("上交所" if zh else "SSE") if instrument.tencent.startswith("sh") else ("深交所" if zh else "SZSE")
    suffix = "." + (full_code or "").rsplit(".", 1)[-1] if full_code and "." in full_code else ""
    return EXCHANGES.get(suffix, ("美股", "US"))[0 if zh else 1]


@router.get("/candles/{symbol}")
async def candles(request: Request, symbol: str, lang: Lang = "zh", user_id: str = Depends(require_user)):
    """One instrument for the full chart: about a year of daily bars, every indicator lined up with them (worked out
    here, app/indicators.py), the key figures and what the latest indicators show, in plain facts."""
    throttle(request, [("market-read", user_id, 60, 120)])
    instrument = market.BY_SYMBOL.get(symbol.upper()) if len(symbol) <= 12 else None
    if instrument is None:
        raise problem(404, "No such instrument.", "没有这个代码。", "SYMBOL_NOT_FOUND")
    zh = lang == "zh"
    with Session(request.app.state.runtime.engine) as session:
        q = market.quote(session, instrument)
        row = session.get(MarketQuote, instrument.symbol)
        series = session.get(MarketSeries, instrument.symbol)
        bars = [b for b in (series.points if series else []) if len(b) >= 6]
        hk = hk_ok(session, user_id)
    if q is None:
        raise problem(503, "Market prices can't be read right now.", "行情暂时读不到。", "MARKET_UNAVAILABLE")
    digits = 3 if q["price"] < 10 else 2
    ind = indicators.all_of(bars, digits) if len(bars) >= 2 else {}
    last = bars[-1] if bars else None
    year = bars[-252:]
    recent = [b[5] for b in bars[-20:]]
    stats = {
        "open": last[2] if last else None, "high": last[3] if last else None, "low": last[4] if last else None,
        "prev_close": q["prev_close"], "volume": last[5] if last else None,
        "avg_volume": round(sum(recent) / len(recent)) if recent else None,
        "high_52w": max(b[3] for b in year) if year else None, "low_52w": min(b[4] for b in year) if year else None,
        "change_1y": round((year[-1][1] / year[0][1] - 1) * 100, 2) if len(year) >= 2 else None,
        "market_cap": market.cap_text(q["market_cap"], q["currency"], lang),
    }
    with Session(request.app.state.runtime.engine) as session:
        b = market.beta(session, instrument)
    stats.update(beta=b["beta"] if b else None, beta_corr=b["corr"] if b else None,
                 beta_index=(b["index_name"] if zh else b["index_name_en"]) if b else None,
                 beta_text=market.beta_words(b, lang) if b else None)
    return {
        "symbol": instrument.symbol, "name": instrument.name if zh else instrument.name_en, "kind": instrument.kind,
        "market": instrument.market, "exchange": exchange(instrument, row.full_code if row else None, zh),
        "currency": q["currency"], "sign": "" if instrument.kind == "index" else market.SIGN[q["currency"]], "digits": digits,
        "quote": {"price": q["price"], "change": round(q["price"] - q["prev_close"], digits + 1), "change_pct": q["change_pct"],
                  "open": q["open"], "checked": q["checked"], "at": market.time_text(q["at"], q["market"], lang)},
        "tradable": tradable(instrument, hk), "risk": instrument.risk, "lot": instrument.lot, "limit_pct": limit_pct(instrument),
        "fund": instrument.manager is not None,
        "bars": [{"t": b[0], "c": b[1], "o": b[2], "h": b[3], "l": b[4], "v": b[5]} for b in bars],
        "ind": ind, "stats": stats, "notes": indicators.described(ind, last[1], lang) if last and ind else [],
    }

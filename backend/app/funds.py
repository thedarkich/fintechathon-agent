"""The fund shelf: China-listed funds from several fund companies (基金管理人), side by side, like a fund supermarket.

A bank in China sells funds that fund companies run (代销); it doesn't run most of them itself. Every fund here is a
real exchange-listed fund with its real price (app/market.py: Tencent, checked against Yahoo); its company is the one
the exchange's own short name carries. The figures beside it are worked out here from its real daily closes: the
change over one month, three months and a year, and the largest fall from a high over the year. They are price only
(dividends not added back), past figures, and say nothing about the future. The risk ratings are the demo partner's.
Buying goes through the partner broker (stock_buy) in lots of 100; a monthly 定投 buys the same way (actions/funds.py).
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlmodel import Session

from app import market
from app.market import FUND_GROUPS, MANAGERS

SHELF: tuple[market.Instrument, ...] = tuple(i for i in market.CATALOGUE if i.manager)
# the index or asset each fund follows
TRACKS = {
    "510300": ("沪深300指数", "CSI 300 Index"), "159919": ("沪深300指数", "CSI 300 Index"), "510050": ("上证50指数", "SSE 50 Index"),
    "510500": ("中证500指数", "CSI 500 Index"), "159845": ("中证1000指数", "CSI 1000 Index"), "159915": ("创业板指数", "ChiNext Index"),
    "588000": ("上证科创板50成份指数", "STAR 50 Index"), "510880": ("上证红利指数", "SSE Dividend Index"),
    "515080": ("中证红利指数", "CSI Dividend Index"), "511010": ("上证5年期国债指数", "SSE 5-year Treasury Index"),
    "511260": ("上证10年期国债指数", "SSE 10-year Treasury Index"), "511880": ("货币市场工具（货币基金）", "Money market instruments"),
    "513500": ("标普500指数", "S&P 500"), "159941": ("纳斯达克100指数", "Nasdaq-100"), "513100": ("纳斯达克100指数", "Nasdaq-100"),
    "159920": ("恒生指数", "Hang Seng Index"), "513180": ("恒生科技指数", "Hang Seng TECH Index"),
    "513050": ("中证海外中国互联网50指数", "CSI Overseas China Internet 50"), "512880": ("中证全指证券公司指数", "CSI All Share Securities Index"),
    "518880": ("上海金交所黄金现货（Au99.99）", "Shanghai Gold Exchange spot gold (Au99.99)"),
}
NOTE = ("近期涨跌按场内收盘价计算，未含分红；过往表现不代表未来。风险等级为合作券商（演示）评级。",
        "Past changes are from closing prices, dividends not added back; past performance doesn't predict the future. "
        "Risk ratings are the demo partner broker's.")


def manager_name(code: str, lang: str) -> str:
    return MANAGERS[code][0 if lang == "zh" else 1]


def group_name(code: str, lang: str) -> str:
    return FUND_GROUPS[code][0 if lang == "zh" else 1]


def change(points: list[list], days: int) -> float | None:
    """The change in percent from the last close on or before `days` before the latest close, to the latest close."""
    if len(points) < 2:
        return None
    last_day = date.fromisoformat(points[-1][0])
    start = (last_day - timedelta(days=days)).isoformat()
    before = [p for p in points if p[0] <= start]
    if not before:
        return None
    first = before[-1][1]
    return round((points[-1][1] / first - 1) * 100, 2) if first else None


def drawdown(points: list[list]) -> float | None:
    """The largest fall from a high to a later low over the closes, in percent (a positive number)."""
    if len(points) < 2:
        return None
    high, worst = points[0][1], 0.0
    for p in points:
        high = max(high, p[1])
        worst = max(worst, (high - p[1]) / high * 100 if high else 0.0)
    return round(worst, 2)


def stats(session: Session, instrument: market.Instrument) -> dict:
    points = market.series(session, instrument, 366)
    b = market.beta(session, instrument)
    return {"r1m": change(points, 30), "r3m": change(points, 91), "r1y": change(points, 365),
            "max_dd_1y": drawdown(points), "days": len(points), "beta": b["beta"] if b else None,
            "beta_corr": b["corr"] if b else None, "beta_index": b["index"] if b else None,
            "beta_index_name": (b["index_name"], b["index_name_en"]) if b else None}


def view(session: Session, instrument: market.Instrument, lang: str, level: int | None) -> dict | None:
    """One fund for the shelf: who runs it, what it holds, its risk, its price now and its past changes, what one lot
    costs in yuan, and whether this customer's risk level allows it."""
    q = market.quote(session, instrument)
    if q is None:
        return None
    lot_fen = round(q["price"] * (q["fx"] or 0) * 100 * instrument.lot) if q["fx"] else None
    return {"symbol": instrument.symbol, "name": instrument.name if lang == "zh" else instrument.name_en,
            "name_zh": instrument.name, "manager": instrument.manager, "manager_name": manager_name(instrument.manager, lang),
            "group": instrument.group, "group_name": group_name(instrument.group, lang), "risk": instrument.risk,
            "price": q["price"], "price_text": market.price_text(q["price"], q["currency"], q["kind"]),
            "change_pct": q["change_pct"], "open": q["open"], "checked": q["checked"],
            "at": market.time_text(q["at"], q["market"], lang), "lot": instrument.lot, "lot_fen": lot_fen,
            "suitable": level is not None and instrument.risk <= level, **stats(session, instrument)}


def shelf(session: Session, lang: str, level: int | None, *, manager: str | None = None, group: str | None = None,
          max_risk: int | None = None) -> list[dict]:
    rows = []
    for instrument in SHELF:
        if (manager and instrument.manager != manager) or (group and instrument.group != group) \
                or (max_risk and instrument.risk > max_risk):
            continue
        if (row := view(session, instrument, lang, level)) is not None:
            rows.append(row)
    return rows


def managers(lang: str) -> list[dict]:
    """The fund companies on the shelf, with how many of their funds it carries, most first."""
    counts: dict[str, int] = {}
    for i in SHELF:
        counts[i.manager] = counts.get(i.manager, 0) + 1
    return [{"code": c, "name": manager_name(c, lang), "count": n} for c, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def groups(lang: str) -> list[dict]:
    present = {i.group for i in SHELF}
    return [{"code": c, "name": group_name(c, lang)} for c in FUND_GROUPS if c in present]


def find_manager(text: str) -> str | None:
    """A fund company from the customer's words: '华夏', '华夏基金', 'ChinaAMC', 'E Fund'."""
    low = text.strip().lower()
    if not low:
        return None
    for code, (zh, en) in MANAGERS.items():
        short = zh.removesuffix("基金")
        if low in (code, zh, short, en.lower()) or short in text or en.lower() in low:
            return code
    return None


# --- where a fund can be bought: the bank (场外 代销) or the partner broker (场内) ---

BANK = ("中联银行代销 · 场外", "Central Union Bank · off-exchange")
BROKER = ("合作券商 · 场内", "Partner broker · on the exchange")
BANK_MIN_FEN = 1_000  # ¥10, by amount
SHORT_DAYS, SHORT_FEE_BP = 7, 150  # redeemed within 7 days of buying: 1.5%
BANK_NOTE = ("场外份额按该基金最近经核对的收盘价估算（演示）；真实环境按当日收盘净值，T+1 确认。费率为本行演示费率。",
             "Off-exchange units are valued at the listed fund's latest checked close (a demo estimate); for real they "
             "are priced at the day's closing value and confirmed the next working day. The fees are this demo bank's own.")


def bank_fee_bp(instrument: market.Instrument) -> int:
    """The demo bank's subscription fee: none on money market funds, 0.08% on bond funds, 0.12% on the rest."""
    return 0 if instrument.group == "cash" else 8 if instrument.group == "bond" else 12


def channels(instrument: market.Instrument, q: dict, lang: str) -> list[dict]:
    """The two ways to buy one fund, side by side: what each costs, its minimum, how it is priced and settled."""
    zh = lang == "zh"
    lot_fen = round(q["price"] * (q["fx"] or 1) * 100 * instrument.lot)
    bp = bank_fee_bp(instrument)
    price = market.price_text(q["price"], q["currency"], q["kind"])
    return [
        {"code": "bank", "name": BANK[0 if zh else 1], "price": price,
         "price_note": "按收盘价估算" if zh else "at the close (estimate)",
         "min": "¥10 起，按金额" if zh else "From ¥10, by amount", "min_fen": BANK_MIN_FEN,
         "fee": (f"申购费 {bp / 100:.2f}%" if bp else "免申购费") if zh else (f"{bp / 100:.2f}% to buy" if bp else "No fee to buy"),
         "fee_bp": bp, "sell": f"持有不满 {SHORT_DAYS} 天赎回费 1.5%" if zh else f"1.5% to sell within {SHORT_DAYS} days",
         "settle": "当日收盘价，T+1 确认" if zh else "Day's close, confirmed next working day",
         "plan": "定投按金额，¥10 起" if zh else "Monthly by amount, from ¥10"},
        {"code": "broker", "name": BROKER[0 if zh else 1], "price": price,
         "price_note": "实时价" if zh else "live price",
         "min": f"1手={instrument.lot}份，约 ¥{lot_fen / 100:,.2f}" if zh else f"{instrument.lot} units a lot, about ¥{lot_fen / 100:,.2f}",
         "min_fen": lot_fen + max(500, lot_fen * 3 // 10_000),
         "fee": "佣金 0.03%，最低 ¥5" if zh else "0.03% commission, at least ¥5", "fee_bp": 3,
         "sell": "卖出佣金同样 0.03%" if zh else "The same 0.03% to sell",
         "settle": "交易时间内按实时价成交" if zh else "Fills at the live price in trading hours",
         "plan": "定投按整手" if zh else "Monthly in whole lots"},
    ]


def profile(session: Session, instrument: market.Instrument, lang: str, level: int | None) -> dict | None:
    """Everything about one fund on one card: what it follows and who runs it, today's trading, its size on the
    exchange, the 52-week range and its past changes, all from the real source and the real closes."""
    from app.models import MarketQuote

    row = view(session, instrument, lang, level)
    q = session.get(MarketQuote, instrument.symbol)
    if row is None or q is None:
        return None
    year = market.series(session, instrument, 366)
    closes = [p[1] for p in year]
    highs = [p[3] if len(p) > 3 else p[1] for p in year]
    lows = [p[4] if len(p) > 4 else p[1] for p in year]
    zh = lang == "zh"
    return {**row, "tracks": TRACKS.get(instrument.symbol, ("", ""))[0 if zh else 1],
            "prev_close": q.prev_close, "day_open": q.day_open, "day_high": q.day_high, "day_low": q.day_low,
            "volume_lots": q.volume_lots, "turnover_wan": q.turnover_wan, "turnover_rate": q.turnover_rate, "amplitude": q.amplitude,
            "limit_up": q.limit_up, "limit_down": q.limit_down, "size_yi": q.market_cap, "check_price": q.check_price,
            "high_52w": max(highs) if highs else None, "low_52w": min(lows) if lows else None,
            "first_close": closes[0] if closes else None, "first_day": year[0][0] if year else None,
            "source": ("腾讯证券，已与雅虎财经核对" if q.checked else "腾讯证券，第二数据源暂未核对") if zh else
            ("Tencent Securities, checked against Yahoo Finance" if q.checked else "Tencent Securities, not yet confirmed by a second source")}

"""Real market prices for the demo partner broker: shares, funds and indices in New York, Hong Kong, Shanghai and
Shenzhen, and the exchange rates to pay for them in yuan.

The numbers are real; the money is the demo bank's. A background job (Runtime.market_loop) reads the prices about
every 30 seconds into MarketQuote and the last year of daily closes into MarketSeries; a request only reads those
tables, so a slow or blocked source never holds up the chat. Every price is read from Tencent's quote service and
checked against a second source (Yahoo Finance): it counts as checked only when the two agree within 1%, and a trade
goes ahead only on a checked price. Every figure carries the source's own time, so a closed market shows its last
close as that, never as a live price. The sources are public and unofficial: fine for a labelled demo; a real bank
would plug a licensed feed in here (fetch_quotes / fetch_series) and keep everything else.
"""

from __future__ import annotations

import json
import logging
import re
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone

from sqlmodel import Session

from app.models import MarketQuote, MarketSeries

log = logging.getLogger(__name__)

QUOTE_URL = "https://qt.gtimg.cn/q="
KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={code},day,,,260,"
CHECK_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5d&interval=1d"
HISTORY_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=1y&interval=1d"
SOURCE = ("腾讯证券", "Tencent Securities")
CHECKER = ("雅虎财经", "Yahoo Finance")

QUOTE_SECONDS = 30  # how often the background job reads the prices
CHECK_SECONDS = 300  # how often each price is checked against the second source
SERIES_SECONDS = 6 * 3600  # daily closes, read again a few times a day
AGREE = 0.01  # two sources within 1% of each other agree
STALE_SECONDS = 15 * 60  # a price read longer ago than this is not traded on

Fetch = Callable[[str], bytes]


@dataclass(frozen=True)
class Instrument:
    symbol: str  # our own id: NVDA, SPX, 00700, 600519
    market: str  # us | hk | cn
    kind: str  # stock | etf | index
    tencent: str  # the quote code: usNVDA, hk00700, sh600519
    yahoo: str  # the second source's code: NVDA, 0700.HK, 600519.SS
    name: str
    name_en: str
    aliases: tuple[str, ...] = ()  # enough on their own: 英伟达, NVDA
    weak: tuple[str, ...] = ()  # only next to a market word ('苹果股价', not '买苹果')
    lot: int = 1  # shares per order unit: an A-share or a Shanghai fund trades in lots of 100
    risk: int = 4  # the demo partner's risk rating, R1-R5 (a single share R4, an index fund R3)
    manager: str | None = None  # a China-listed fund: the fund company that runs it (MANAGERS), as its listed name says
    group: str | None = None  # and what it holds (FUND_GROUPS)


# The fund companies (基金管理人) behind the listed funds below. Each fund's listed short name carries its manager
# (Tencent shows 510300 as 沪深300ETF华泰柏瑞), so the label is the exchange's own, not ours.
MANAGERS = {
    "huatai": ("华泰柏瑞基金", "Huatai-PineBridge"), "harvest": ("嘉实基金", "Harvest Fund"), "chinaamc": ("华夏基金", "ChinaAMC"),
    "southern": ("南方基金", "China Southern"), "efund": ("易方达基金", "E Fund"), "guotai": ("国泰基金", "Guotai"),
    "huaan": ("华安基金", "Hua An Fund"), "yinhua": ("银华基金", "Yinhua Fund"), "cmf": ("招商基金", "China Merchants Fund"),
    "bosera": ("博时基金", "Bosera"), "gf": ("广发基金", "GF Fund"),
}
FUND_GROUPS = {
    "broad": ("宽基指数", "Broad index"), "dividend": ("红利", "Dividend"), "bond": ("债券", "Bonds"),
    "cash": ("货币", "Money market"), "gold": ("黄金", "Gold"), "overseas": ("海外 QDII", "Overseas (QDII)"),
    "sector": ("行业", "Sector"),
}


_ = Instrument
CATALOGUE: tuple[Instrument, ...] = (
    _("NVDA", "us", "stock", "usNVDA", "NVDA", "英伟达", "Nvidia", ("英伟达", "nvidia", "nvda")),
    _("AMD", "us", "stock", "usAMD", "AMD", "超威半导体", "AMD", ("超威半导体", "超微半导体", "超威", "amd")),
    _("AAPL", "us", "stock", "usAAPL", "AAPL", "苹果", "Apple", ("苹果公司", "aapl"), ("苹果", "apple")),
    _("MSFT", "us", "stock", "usMSFT", "MSFT", "微软", "Microsoft", ("微软", "microsoft", "msft")),
    _("TSLA", "us", "stock", "usTSLA", "TSLA", "特斯拉", "Tesla", ("tsla",), ("特斯拉", "tesla")),
    _("AVGO", "us", "stock", "usAVGO", "AVGO", "博通", "Broadcom", ("博通", "broadcom", "avgo")),
    _("TSM", "us", "stock", "usTSM", "TSM", "台积电", "TSMC", ("台积电", "tsmc")),
    _("AMZN", "us", "stock", "usAMZN", "AMZN", "亚马逊", "Amazon", ("amzn",), ("亚马逊", "amazon")),
    _("GOOGL", "us", "stock", "usGOOGL", "GOOGL", "谷歌", "Alphabet (Google)", ("谷歌", "alphabet", "googl"), ("google",)),
    _("META", "us", "stock", "usMETA", "META", "Meta", "Meta Platforms", ("meta platforms",), ("meta", "facebook", "脸书")),
    _("SPY", "us", "etf", "usSPY", "SPY", "标普500ETF", "SPDR S&P 500 ETF", ("标普500etf", "标普etf", "spy"), risk=3),
    _("QQQ", "us", "etf", "usQQQ", "QQQ", "纳指100ETF", "Invesco QQQ (Nasdaq-100)", ("纳指100etf", "纳斯达克100etf", "qqq"), risk=3),
    _("SPX", "us", "index", "usINX", "^GSPC", "标普500指数", "S&P 500", ("标普500", "标普", "s&p 500", "s&p500", "sp500", "s&p")),
    _("IXIC", "us", "index", "usIXIC", "^IXIC", "纳斯达克综合指数", "Nasdaq Composite", ("纳斯达克", "纳指", "nasdaq")),
    _("DJI", "us", "index", "usDJI", "^DJI", "道琼斯工业指数", "Dow Jones", ("道琼斯", "道指", "dow jones")),
    _("00700", "hk", "stock", "hk00700", "0700.HK", "腾讯控股", "Tencent", ("腾讯控股", "00700"), ("腾讯", "tencent"), lot=100),
    _("09988", "hk", "stock", "hk09988", "9988.HK", "阿里巴巴", "Alibaba", ("09988",), ("阿里巴巴", "阿里", "alibaba"), lot=100),
    _("01810", "hk", "stock", "hk01810", "1810.HK", "小米集团", "Xiaomi", ("小米集团", "01810"), ("小米", "xiaomi"), lot=200),
    _("03690", "hk", "stock", "hk03690", "3690.HK", "美团", "Meituan", ("03690",), ("美团", "meituan"), lot=100),
    _("HSI", "hk", "index", "hkHSI", "^HSI", "恒生指数", "Hang Seng Index", ("恒生指数", "恒指", "hang seng")),
    _("600519", "cn", "stock", "sh600519", "600519.SS", "贵州茅台", "Kweichow Moutai", ("贵州茅台", "600519"), ("茅台", "moutai"), lot=100),
    _("300750", "cn", "stock", "sz300750", "300750.SZ", "宁德时代", "CATL", ("宁德时代", "catl", "300750"), lot=100),
    _("002594", "cn", "stock", "sz002594", "002594.SZ", "比亚迪", "BYD", ("002594",), ("比亚迪", "byd"), lot=100),
    _("513100", "cn", "etf", "sh513100", "513100.SS", "纳指ETF", "Nasdaq-100 ETF (Shanghai)", ("纳指etf", "513100"), lot=100, risk=3,
      manager="guotai", group="overseas"),
    _("510300", "cn", "etf", "sh510300", "510300.SS", "沪深300ETF", "CSI 300 ETF", ("沪深300etf", "510300"), lot=100, risk=3,
      manager="huatai", group="broad"),
    _("518880", "cn", "etf", "sh518880", "518880.SS", "黄金ETF", "Gold ETF (Shanghai)", ("黄金etf", "黄金基金", "518880", "gold etf"),
      lot=100, risk=3, manager="huaan", group="gold"),
    # China-listed funds from the fund companies above: lots of 100, the demo partner's own risk ratings
    _("159919", "cn", "etf", "sz159919", "159919.SZ", "嘉实沪深300ETF", "CSI 300 ETF (Harvest)", ("嘉实沪深300", "159919"), lot=100, risk=3,
      manager="harvest", group="broad"),
    _("510050", "cn", "etf", "sh510050", "510050.SS", "上证50ETF", "SSE 50 ETF", ("上证50etf", "上证50", "510050"), lot=100, risk=3,
      manager="chinaamc", group="broad"),
    _("510500", "cn", "etf", "sh510500", "510500.SS", "中证500ETF", "CSI 500 ETF", ("中证500etf", "中证500", "510500"), lot=100, risk=3,
      manager="southern", group="broad"),
    _("159845", "cn", "etf", "sz159845", "159845.SZ", "中证1000ETF", "CSI 1000 ETF", ("中证1000etf", "中证1000", "159845"), lot=100,
      risk=3, manager="chinaamc", group="broad"),
    _("159915", "cn", "etf", "sz159915", "159915.SZ", "创业板ETF", "ChiNext ETF", ("创业板etf", "创业板", "159915", "chinext"), lot=100,
      risk=4, manager="efund", group="broad"),
    _("588000", "cn", "etf", "sh588000", "588000.SS", "科创50ETF", "STAR 50 ETF", ("科创50etf", "科创50", "588000"), lot=100, risk=4,
      manager="chinaamc", group="broad"),
    _("510880", "cn", "etf", "sh510880", "510880.SS", "红利ETF", "Dividend ETF", ("红利etf", "510880"), lot=100, risk=3,
      manager="huatai", group="dividend"),
    _("515080", "cn", "etf", "sh515080", "515080.SS", "中证红利ETF", "CSI Dividend ETF", ("中证红利etf", "中证红利", "515080"), lot=100,
      risk=3, manager="cmf", group="dividend"),
    _("511010", "cn", "etf", "sh511010", "511010.SS", "国债ETF", "5-year Treasury ETF", ("国债etf", "5年国债", "五年国债", "511010"),
      lot=100, risk=2, manager="guotai", group="bond"),
    _("511260", "cn", "etf", "sh511260", "511260.SS", "十年国债ETF", "10-year Treasury ETF", ("十年国债etf", "十年国债", "10年国债", "511260"),
      lot=100, risk=2, manager="guotai", group="bond"),
    _("511880", "cn", "etf", "sh511880", "511880.SS", "银华日利ETF", "Yinhua money market ETF", ("银华日利", "货币etf", "511880"),
      lot=100, risk=1, manager="yinhua", group="cash"),
    _("513500", "cn", "etf", "sh513500", "513500.SS", "博时标普500ETF", "S&P 500 ETF (Bosera)", ("博时标普500", "513500"), lot=100,
      risk=3, manager="bosera", group="overseas"),
    _("159941", "cn", "etf", "sz159941", "159941.SZ", "广发纳指ETF", "Nasdaq-100 ETF (GF)", ("广发纳指", "159941"), lot=100, risk=3,
      manager="gf", group="overseas"),
    _("159920", "cn", "etf", "sz159920", "159920.SZ", "恒生ETF", "Hang Seng ETF", ("恒生etf", "159920"), lot=100, risk=3,
      manager="chinaamc", group="overseas"),
    _("513180", "cn", "etf", "sh513180", "513180.SS", "恒生科技ETF", "Hang Seng Tech ETF", ("恒生科技etf", "恒生科技", "513180"), lot=100,
      risk=4, manager="chinaamc", group="overseas"),
    _("513050", "cn", "etf", "sh513050", "513050.SS", "中概互联网ETF", "China Internet ETF", ("中概互联网etf", "中概互联", "513050"),
      lot=100, risk=4, manager="efund", group="overseas"),
    _("512880", "cn", "etf", "sh512880", "512880.SS", "证券ETF", "Securities ETF", ("证券etf", "券商etf", "512880"), lot=100, risk=4,
      manager="guotai", group="sector"),
    _("SSE", "cn", "index", "sh000001", "000001.SS", "上证指数", "Shanghai Composite", ("上证指数", "上证综指", "沪指", "上证")),
    _("CSI300", "cn", "index", "sh000300", "000300.SS", "沪深300指数", "CSI 300", ("沪深300",)),
)
BY_SYMBOL = {i.symbol: i for i in CATALOGUE}
FX = {"USD": ("whUSDCNY", "CNY=X"), "HKD": ("whHKDCNY", "HKDCNY=X")}
CURRENCY = {"us": "USD", "hk": "HKD", "cn": "CNY"}
SIGN = {"USD": "$", "HKD": "HK$", "CNY": "¥"}
UNIT = {"USD": ("美元", "USD"), "HKD": ("港元", "HKD"), "CNY": ("元", "CNY")}
MARKET = {"us": ("美股", "US market"), "hk": ("港股", "Hong Kong market"), "cn": ("A股", "China A-share market")}
TIME_NAME = {"us": ("美东时间", "New York time"), "hk": ("香港时间", "Hong Kong time"), "cn": ("北京时间", "Beijing time")}
# a weak alias needs one of these next to it ('腾讯股价', '茅台涨了吗'), and none of the shopping words after it
MARKET_WORDS = ("股价", "股票", "股份", "市值", "行情", "走势", "k线", "涨", "跌", "收盘", "开盘", "股", "持仓", "指数",
                "分析", "能买", "该买", "值得买", "能不能买", "入手", "大盘", "贝塔", "beta",
                "stock", "share", "price", "market cap", "ticker", "quote", "chart", "doing", "trading", "invest")
NOT_MARKET = ("视频", "会员", "vip", "音乐", "外卖", "打车", "充电", "手机", "电脑", "显卡", "专卖", "官网", "旗舰店", "耳机",
              "一瓶", "两瓶", "酒")
# each market's broad index, to set a share's move beside the whole market's on the same session
BENCHMARK = {"us": "SPX", "hk": "HSI", "cn": "CSI300"}
GROUPS = {  # '美股怎么样', 'how is the market today': the market's main indices
    "us": ("SPX", "IXIC", "DJI"), "hk": ("HSI",), "cn": ("SSE", "CSI300"),
}


def default_fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (bank demo market data)"})
    with urllib.request.urlopen(request, timeout=6) as response:  # noqa: S310 - fixed https hosts above
        return response.read(2_000_000)


# --- finding an instrument in the customer's words ---

def _pattern(alias: str) -> re.Pattern:
    word = re.escape(alias.lower())
    return re.compile(rf"(?<![a-z0-9]){word}(?![a-z0-9])" if re.match(r"^[\x00-\x7f]+$", alias) else word)


def _strong(i: Instrument) -> tuple[str, ...]:
    """The names that are enough on their own: the aliases, and the names the app shows (嘉实沪深300ETF, Kweichow Moutai,
    TSM), so a customer who repeats what the Markets or Invest page says is understood. A shown name that is also a
    weak one ('苹果', 'Tesla') stays weak."""
    weak = {w.lower() for w in i.weak}
    names = (*i.aliases, i.name, i.name_en, i.symbol)
    return tuple(dict.fromkeys(n.lower() for n in names if n and n.lower() not in weak))


PATTERNS = [(_pattern(a), i, strong) for i in CATALOGUE for strong, names in ((True, _strong(i)), (False, i.weak))
            for a in names]


def find(text: str) -> list[Instrument]:
    """The instruments named in a message, in the order named: the longest name wins where two overlap
    ('标普500ETF' is the fund, not the index), and a weak name ('腾讯', '苹果') counts only beside a market word."""
    lowered = text.lower()
    market_word = any(w in lowered for w in MARKET_WORDS)
    hits, weak_hits = [], []
    for pattern, instrument, strong in PATTERNS:
        for m in pattern.finditer(lowered):
            if not strong:
                after = lowered[m.end():m.end() + 4]
                if not any(w in after for w in NOT_MARKET):
                    weak_hits.append((m.start(), m.end(), instrument))
                continue
            hits.append((m.start(), m.end(), instrument))
    if market_word or hits:  # a weak name counts beside a market word, or beside a name that is enough ('谷歌和Meta')
        hits += weak_hits
    else:  # a ticker, or the company's name written as the app shows it, is the share even where the word is weak
        # ('META现在多少钱', 'Meta怎么样'; not 'meta', '买苹果' or a product after the name: 'Apple iPad', 'Amazon Prime')
        def shown(h) -> bool:
            said, instrument = text[h[0]:h[1]], h[2]
            if said == instrument.symbol:
                return True
            names = [n for n in (instrument.name, instrument.name_en) if n.isascii() and n[:1].isupper()]
            return said in names and not re.match(r"\s*[A-Za-z]", text[h[1]:])
        hits += [h for h in weak_hits if shown(h)]
    chosen: list[tuple[int, int, Instrument]] = []
    for start, end, instrument in sorted(hits, key=lambda h: (-(h[1] - h[0]), h[0])):
        if all(end <= s or start >= e for s, e, _ in chosen):
            chosen.append((start, end, instrument))
    out: list[Instrument] = []
    for _, _, instrument in sorted(chosen, key=lambda h: h[0]):
        if instrument not in out:
            out.append(instrument)
    return out


def lookup(text: str) -> Instrument | None:
    """One instrument from a name the planner passed on ('英伟达', 'NVDA', '00700')."""
    if (exact := BY_SYMBOL.get(text.strip().upper())) is not None:
        return exact
    found = find(text)
    if not found:
        found = [i for i in CATALOGUE if text.strip().lower() in (*i.aliases, *i.weak)]
    return found[0] if found else None


# --- the source's own clock ---

def _us_offset(day: date) -> int:
    """New York's offset from UTC that day: -4 from the second Sunday of March to the first Sunday of November."""
    march = date(day.year, 3, 8 + (6 - date(day.year, 3, 8).weekday()) % 7)
    november = date(day.year, 11, 1 + (6 - date(day.year, 11, 1).weekday()) % 7)
    return -4 if march <= day < november else -5


def local_zone(market: str, day: date) -> timezone:
    return timezone(timedelta(hours=_us_offset(day) if market == "us" else 8))


def source_time(market: str, text: str) -> datetime | None:
    """Tencent's time for a price: '2026-11-25 16:00:02' (New York), '2026/11/26 15:11:23' (Hong Kong),
    '20261126152600' (Beijing), as UTC."""
    digits = re.sub(r"\D", "", text or "")
    if len(digits) < 12:
        return None
    try:
        naive = datetime.strptime(digits[:14].ljust(14, "0"), "%Y%m%d%H%M%S")
    except ValueError:
        return None
    return naive.replace(tzinfo=local_zone(market, naive.date())).astimezone(UTC)


SESSIONS = {"us": ((9 * 60 + 30, 16 * 60),), "hk": ((9 * 60 + 30, 12 * 60), (13 * 60, 16 * 60)),
            "cn": ((9 * 60 + 30, 11 * 60 + 30), (13 * 60, 15 * 60))}


def is_open(market: str, at: datetime, quote_time: datetime | None) -> bool:
    """Trading now: a weekday, within the exchange's hours, and the price itself fresh (a holiday leaves it old)."""
    local = at.astimezone(local_zone(market, at.astimezone(UTC).date()))
    minute = local.hour * 60 + local.minute
    if local.weekday() >= 5 or not any(a <= minute < b for a, b in SESSIONS[market]):
        return False
    return quote_time is not None and (at - quote_time).total_seconds() < 30 * 60


# --- reading the sources ---

def parse_quotes(raw: str) -> dict[str, list[str]]:
    out = {}
    for line in raw.split(";"):
        if "=" not in line:
            continue
        name, value = line.split("=", 1)
        fields = value.strip().strip('"').split("~")
        code = name.strip().removeprefix("v_")
        if len(fields) > 5:
            out[code] = fields
    return out


def number(text: str | None) -> float | None:
    try:
        value = float(text)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return value if value == value and value not in (float("inf"), float("-inf")) else None


def fetch_quotes(get: Fetch) -> dict[str, dict]:
    """One call for every instrument and both exchange rates: price, the day's change, market cap, the source's time."""
    codes = [i.tencent for i in CATALOGUE] + [c for c, _ in FX.values()]
    fields = parse_quotes(get(QUOTE_URL + ",".join(codes)).decode("gbk", "replace"))
    out = {}
    for instrument in CATALOGUE:
        f = fields.get(instrument.tencent)
        price = number(f[3]) if f else None
        if not f or not price or price <= 0:
            continue
        prev = number(f[4]) or price
        # a share's market cap; for a China-listed fund the same field is the value of its units on issue (its size)
        cap = number(f[45]) if len(f) > 45 and (instrument.kind == "stock" or (instrument.kind == "etf" and instrument.market == "cn")) else None
        day = {}
        if instrument.market == "cn" and len(f) > 48:
            day = {"day_open": number(f[5]), "day_high": number(f[33]), "day_low": number(f[34]), "volume_lots": number(f[36]),
                   "turnover_wan": number(f[37]), "turnover_rate": number(f[38]), "amplitude": number(f[43]),
                   "limit_up": number(f[47]), "limit_down": number(f[48])}
        at = source_time(instrument.market, f[30] if len(f) > 30 else "")
        out[instrument.symbol] = {"price": price, "prev_close": prev, "change_pct": round((price - prev) / prev * 100, 2) if prev else 0.0,
                                  "market_cap": cap if cap and cap > 0 else None, "full_code": f[2] if len(f) > 2 else None,
                                  "at": at.isoformat() if at else None, "day": day}
    for currency, (code, _) in FX.items():
        f = fields.get(code)
        price = number(f[3]) if f else None
        if price and price > 0:
            at = source_time("cn", f[5] if len(f) > 5 else "")
            out[currency + "CNY"] = {"price": price, "prev_close": price, "change_pct": 0.0, "market_cap": None,
                                     "full_code": code, "at": at.isoformat() if at else None}
    return out


def fetch_check(get: Fetch, yahoo: str) -> float | None:
    data = json.loads(get(CHECK_URL.format(symbol=urllib.parse.quote(yahoo))))
    return number(data["chart"]["result"][0]["meta"].get("regularMarketPrice"))


def bar(day: str, close, open_=None, high=None, low=None, volume=None) -> list | None:
    """One day: [day, close, open, high, low, volume]. The close stays second, so code that only wants closes reads
    p[1]; a missing open, high or low is the close (an index's volume may be missing: 0)."""
    c = number(close)
    if not c or c <= 0:
        return None
    o, h, lo = number(open_) or c, number(high) or c, number(low) or c
    return [day, round(c, 4), round(o, 4), round(max(h, o, c), 4), round(min(lo, o, c), 4), round(number(volume) or 0)]


def fetch_series(get: Fetch, instrument: Instrument, full_code: str | None) -> list[list]:
    """About a year of daily bars, oldest first: Tencent's (New York codes need the exchange: usNVDA.OQ), else Yahoo's."""
    code = "us" + full_code if instrument.market == "us" and full_code else instrument.tencent
    try:
        data = json.loads(get(KLINE_URL.format(code=code)))["data"][code]
        rows = data.get("day") or data.get("qfqday") or []  # [day, open, close, high, low, volume]
        points = [b for r in rows if len(r) > 2 and (b := bar(r[0], r[2], r[1], *(r[3:6] if len(r) > 5 else ())))]
        if len(points) >= 20:
            return points
    except Exception:  # noqa: BLE001 - the second source is tried next
        log.info("tencent history failed for %s", instrument.symbol)
    data = json.loads(get(HISTORY_URL.format(symbol=urllib.parse.quote(instrument.yahoo))))["chart"]["result"][0]
    offset = data["meta"].get("gmtoffset", 0)
    q = data["indicators"]["quote"][0]
    days = [datetime.fromtimestamp(t + offset, UTC).date().isoformat() for t in data["timestamp"]]
    column = lambda name: q.get(name) or [None] * len(days)  # noqa: E731
    return [b for d, c, o, h, lo, v in zip(days, column("close"), column("open"), column("high"), column("low"), column("volume"),
                                           strict=False) if (b := bar(d, c, o, h, lo, v))]


# --- the background job ---

def refresh(engine, get: Fetch = default_fetch, now: float | None = None, *, checks: int = 8, series: int = 6) -> dict:
    """Reads every price (one call), checks up to `checks` of them against the second source (the oldest checks
    first) and reads the history of up to `series` instruments that need it. Returns what it did, for the log.

    No database transaction is open while a source is being read: SQLite has one writer, and a write held across a
    slow network call would make every customer's request wait for it. Each step reads what it needs, closes, goes to
    the network, then writes in a short transaction of its own."""
    now = time.time() if now is None else now
    done = {"quotes": 0, "checked": 0, "series": 0}
    try:
        fresh = fetch_quotes(get)
    except Exception:  # noqa: BLE001 - the last good prices stay, with their time
        log.warning("market quotes could not be read")
        fresh = {}
    with Session(engine) as session:
        for symbol, q in fresh.items():
            row = session.get(MarketQuote, symbol) or MarketQuote(symbol=symbol, price=q["price"], prev_close=q["prev_close"],
                                                                   change_pct=0.0, fetched_at=int(now))
            moved = row.check_price and abs(q["price"] - row.check_price) / row.check_price > AGREE / 2
            row.price, row.prev_close, row.change_pct = q["price"], q["prev_close"], q["change_pct"]
            row.market_cap, row.full_code, row.at, row.fetched_at = q["market_cap"], q["full_code"] or row.full_code, q["at"], int(now)
            for key, value in (q.get("day") or {}).items():
                setattr(row, key, value)
            if moved:
                row.checked = None  # the price moved since it was checked: check it again before trusting it
            session.add(row)
            done["quotes"] += 1
        session.commit()
        due = sorted((r for r in (session.get(MarketQuote, s) for s in fresh) if r is not None),
                     key=lambda r: (r.checked is not None, r.checked_at or 0))
        wanted = [(r.symbol, r.price) for r in due
                  if r.checked is None or now - (r.checked_at or 0) >= CHECK_SECONDS][:checks]
        needs_history = []
        for instrument in CATALOGUE:
            have = session.get(MarketSeries, instrument.symbol)
            if have is not None and now - have.fetched_at < SERIES_SECONDS and have.points and len(have.points[-1]) >= 6:
                continue
            quote = session.get(MarketQuote, instrument.symbol)
            needs_history.append((instrument, quote.full_code if quote else None))
        session.rollback()  # only read: nothing held while the sources are asked

    results = []
    for symbol, price in wanted:
        yahoo = BY_SYMBOL[symbol].yahoo if symbol in BY_SYMBOL else FX[symbol[:3]][1]
        try:
            other = fetch_check(get, yahoo)
        except Exception:  # noqa: BLE001 - unchecked until the next try
            other = None
        results.append((symbol, price, other))
    if results:
        with Session(engine) as session:
            for symbol, _price, other in results:
                row = session.get(MarketQuote, symbol)
                if row is None:
                    continue
                row.checked = bool(other) and abs(other - row.price) / row.price <= AGREE
                row.check_price, row.checked_at = other, int(now)
                session.add(row)
                done["checked"] += 1
            session.commit()

    for instrument, full_code in needs_history[:series]:
        try:
            points = fetch_series(get, instrument, full_code)
        except Exception:  # noqa: BLE001
            log.info("market history could not be read for %s", instrument.symbol)
            continue
        if len(points) < 2:
            continue
        with Session(engine) as session:
            row = session.get(MarketSeries, instrument.symbol) or MarketSeries(symbol=instrument.symbol, fetched_at=int(now))
            row.points, row.fetched_at = points[-260:], int(now)
            session.add(row)
            session.commit()
        done["series"] += 1
    return done


# --- what the bank's code reads ---

def fx(session: Session, currency: str) -> float | None:
    if currency == "CNY":
        return 1.0
    row = session.get(MarketQuote, currency + "CNY")
    return row.price if row else None


def quote(session: Session, instrument: Instrument, now: float | None = None) -> dict | None:
    row = session.get(MarketQuote, instrument.symbol)
    if row is None:
        return None
    now = time.time() if now is None else now
    at = datetime.fromisoformat(row.at) if row.at else None
    currency = CURRENCY[instrument.market]
    rate = fx(session, currency)
    rate_row = session.get(MarketQuote, currency + "CNY") if currency != "CNY" else None
    return {"symbol": instrument.symbol, "name": instrument.name, "name_en": instrument.name_en, "kind": instrument.kind,
            "market": instrument.market, "currency": currency, "price": row.price, "prev_close": row.prev_close,
            "change_pct": row.change_pct, "market_cap": row.market_cap, "at": row.at,
            "open": is_open(instrument.market, datetime.fromtimestamp(now, UTC), at),
            "fresh": now - row.fetched_at < STALE_SECONDS, "checked": bool(row.checked), "check_price": row.check_price,
            "fx": rate, "fx_checked": rate_row is None or bool(rate_row.checked), "lot": instrument.lot, "risk": instrument.risk}


def series(session: Session, instrument: Instrument, days: int) -> list[list]:
    row = session.get(MarketSeries, instrument.symbol)
    if row is None or not row.points:
        return []
    last = date.fromisoformat(row.points[-1][0])
    start = (last - timedelta(days=days)).isoformat()
    return [p for p in row.points if p[0] >= start]


# --- beta: how much an instrument has moved with its market ---

BETA_MIN_DAYS = 60  # fewer daily returns than this say too little


def beta(session: Session, instrument: Instrument, days: int = 365) -> dict | None:
    """The instrument's beta against its own market's broad index (BENCHMARK: S&P 500, Hang Seng, CSI 300), from the
    daily closes both have on the same days over about a year: cov(its returns, the index's) / var(the index's).
    β 1.2 means that on the days the index moved 1%, this moved about 1.2% the same way on average; 0.3 that it
    barely followed; below 0 that it tended to go the other way. Also the correlation, which says how closely it
    followed at all. Past data only. None for the index itself, or with fewer than BETA_MIN_DAYS shared days."""
    index = BY_SYMBOL.get(BENCHMARK[instrument.market])
    if index is None or index.symbol == instrument.symbol:
        return None
    mine = {p[0]: p[1] for p in series(session, instrument, days) if p[1]}
    theirs = {p[0]: p[1] for p in series(session, index, days) if p[1]}
    shared = sorted(set(mine) & set(theirs))
    pairs = [(mine[b] / mine[a] - 1, theirs[b] / theirs[a] - 1) for a, b in zip(shared, shared[1:], strict=False)]
    if len(pairs) < BETA_MIN_DAYS:
        return None
    n = len(pairs)
    mx = sum(x for x, _ in pairs) / n
    my = sum(y for _, y in pairs) / n
    cov = sum((x - mx) * (y - my) for x, y in pairs) / (n - 1)
    var_x = sum((x - mx) ** 2 for x, _ in pairs) / (n - 1)
    var_y = sum((y - my) ** 2 for _, y in pairs) / (n - 1)
    if var_y <= 0:
        return None
    corr = cov / (var_x ** 0.5 * var_y ** 0.5) if var_x > 0 else 0.0
    return {"beta": round(cov / var_y, 2), "corr": round(corr, 2), "days": n, "index": index.symbol,
            "index_name": index.name, "index_name_en": index.name_en}


def beta_words(b: dict, lang: str) -> str:
    """One sentence for a customer: what the number means for this instrument, in the past."""
    zh = lang == "zh"
    name = b["index_name"] if zh else b["index_name_en"]
    v = b["beta"]
    if b["corr"] < 0.3 and abs(v) < 0.5:
        return (f"β {v:.2f}（相对{name}，近一年）：和大盘关系不大，走势基本独立。" if zh else
                f"β {v:.2f} (vs {name}, past year): it has had little to do with the market, moving mostly on its own.")
    if v < 0:
        return (f"β {v:.2f}（相对{name}，近一年）：大盘涨时它往往跌，反之亦然。" if zh else
                f"β {v:.2f} (vs {name}, past year): it has tended to fall when the market rose, and the other way round.")
    how = ("比大盘波动更大" if v > 1.1 else "和大盘差不多" if v >= 0.9 else "比大盘波动更小") if zh else           ("swung more than the market" if v > 1.1 else "moved about as much as the market" if v >= 0.9 else "swung less than the market")
    return (f"β {v:.2f}（相对{name}，近一年）：大盘涨跌 1% 时它平均涨跌约 {v:.2f}%，{how}。" if zh else
            f"β {v:.2f} (vs {name}, past year): when the index moved 1% it moved about {v:.2f}% on average; it {how}.")


# --- words ---

def price_text(price: float, currency: str, kind: str) -> str:
    digits = 3 if price < 10 else 2
    if kind == "index":
        return f"{price:,.2f}"
    return f"{SIGN[currency]}{price:,.{digits}f}"


def cap_text(cap_yi: float | None, currency: str, lang: str) -> str | None:
    """Tencent gives a market cap in 亿 (100 million) of the listing's currency."""
    if not cap_yi:
        return None
    if lang == "zh":
        unit = UNIT[currency][0]
        return f"{cap_yi / 10_000:.2f} 万亿{unit}" if cap_yi >= 10_000 else f"{cap_yi:,.0f} 亿{unit}"
    value = cap_yi * 1e8
    sign = SIGN[currency]
    return f"{sign}{value / 1e12:.2f} trillion" if value >= 1e12 else f"{sign}{value / 1e9:.1f} billion"


def time_text(at: str | None, market: str, lang: str) -> str:
    if not at:
        return ""
    moment = datetime.fromisoformat(at)
    local = moment.astimezone(local_zone(market, moment.date()))
    zone = TIME_NAME[market][0 if lang == "zh" else 1]
    return f"{local.month}月{local.day}日 {local:%H:%M}（{zone}）" if lang == "zh" else f"{local:%d %b %H:%M} {zone}"

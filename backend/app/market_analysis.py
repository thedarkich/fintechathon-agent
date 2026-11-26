"""What a share's latest move means against its own history, and whether buying it fits this customer: worked out by
the bank's code from real daily bars (app/market.py). Never a forecast and never a 'buy' or 'sell'.

- move: how unusual the last session's move is (its rank among the past year's daily moves, in standard deviations),
  and what followed the past year's similar moves (same direction, at least as large) 5 and 20 trading days later:
  how many times the price was higher, the median, the worst and the best. Past moves don't predict the next one, and
  the text says so.
- trend and risk: the close against its 20- and 60-day averages, the year's high and low, how far below the high,
  annualised volatility over 60 days, the largest fall from a peak in the year, volume against its 20-day average.
- fit: the bank's suitability rules for this customer, the same for everyone: the risk level, how much of their money
  would sit in this one name (at most 20%), and the current account keeping at least ¥5,000 after it. A 'fits'
  means the bank's rules allow it, not that it is a good time to buy.

Sharp moves (app/market_alerts.py) use the same numbers.
"""

from __future__ import annotations

import math
import statistics

SHARP = {"stock": 3.0, "etf": 2.0, "index": 1.5}  # a day's move that counts as sharp, in percent
MAX_SHARE = 0.20  # at most a fifth of the customer's money in one name (the bank's demo rule)
CASH_FLOOR_FEN = 500_000  # the current account keeps at least ¥5,000


def returns(closes: list[float]) -> list[float]:
    return [(closes[i] / closes[i - 1] - 1) * 100 for i in range(1, len(closes))]


def move(bars: list[list], kind: str = "stock") -> dict | None:
    """The last session's move against the past year's daily moves, and what followed similar moves."""
    closes = [b[1] for b in bars]
    if len(closes) < 40:
        return None
    daily = returns(closes)
    today = daily[-1]
    history = daily[:-1]
    sd = statistics.pstdev(history) or 1e-9
    falling = today < 0
    same_way = sorted((r for r in history if (r < 0) == falling), key=abs, reverse=True)
    rank = 1 + sum(1 for r in same_way if abs(r) > abs(today))
    similar = [i + 1 for i, r in enumerate(history) if (r < 0) == falling and abs(r) >= abs(today) * 0.8]

    def after(days: int) -> dict | None:
        outcomes = [(closes[i + days] / closes[i] - 1) * 100 for i in similar if i + days < len(closes) - 1]
        if not outcomes:
            return None
        return {"days": days, "count": len(outcomes), "higher": sum(1 for o in outcomes if o > 0),
                "median": round(statistics.median(outcomes), 2), "worst": round(min(outcomes), 2), "best": round(max(outcomes), 2)}

    return {"change_pct": round(today, 2), "falling": falling, "sharp": abs(today) >= SHARP.get(kind, 3.0),
            "sigma": round(today / sd, 1), "rank": rank, "of": len(same_way) + 1, "days": len(daily),
            "similar": len(similar), "after_5": after(5), "after_20": after(20)}


def profile(bars: list[list]) -> dict | None:
    closes = [b[1] for b in bars]
    if len(closes) < 60:
        return None
    year = bars[-252:]
    high = max(b[3] for b in year)
    low = min(b[4] for b in year)
    ma20 = sum(closes[-20:]) / 20
    ma60 = sum(closes[-60:]) / 60
    recent = returns(closes[-61:])
    vol = statistics.pstdev(recent) * math.sqrt(252)
    peak, worst = closes[-len(year)], 0.0
    for c in closes[-len(year):]:
        peak = max(peak, c)
        worst = min(worst, (c / peak - 1) * 100)
    volumes = [b[5] for b in bars[-21:-1] if b[5]]
    last = closes[-1]
    return {"close": last, "ma20": round(ma20, 4), "ma60": round(ma60, 4), "above_ma20": last >= ma20, "above_ma60": last >= ma60,
            "ma20_above_ma60": ma20 >= ma60, "high_52w": high, "low_52w": low, "from_high_pct": round((last / high - 1) * 100, 2),
            "from_low_pct": round((last / low - 1) * 100, 2), "volatility_pct": round(vol, 1), "max_drawdown_pct": round(worst, 2),
            "volume_ratio": round(bars[-1][5] / (sum(volumes) / len(volumes)), 2) if volumes and bars[-1][5] else None,
            "change_1m_pct": round((last / closes[-22] - 1) * 100, 2) if len(closes) > 22 else None,
            "change_1y_pct": round((last / year[0][1] - 1) * 100, 2)}


def fit(level: int | None, risk: int, cost_fen: int, assets_fen: int, held_fen: int, checking_fen: int) -> dict:
    """The bank's rules for this purchase and this customer, each a yes or no with its numbers."""
    # buying moves money from the current account into the share: the total stays, this name's part grows
    share = (held_fen + cost_fen) / assets_fen if assets_fen else 1.0
    checks = [
        {"code": "RISK_LEVEL", "ok": level is not None and risk <= level, "risk": risk, "level": level},
        {"code": "CONCENTRATION", "ok": share <= MAX_SHARE, "share_pct": round(share * 100, 1), "limit_pct": round(MAX_SHARE * 100)},
        {"code": "CASH_BUFFER", "ok": checking_fen - cost_fen >= CASH_FLOOR_FEN, "left_fen": checking_fen - cost_fen, "floor_fen": CASH_FLOOR_FEN},
    ]
    return {"ok": all(c["ok"] for c in checks), "checks": checks}


# --- words (code writes every sentence; the numbers above are the only facts in them) ---

def pct(v: float) -> str:
    return f"{v:+.2f}%"


def move_lines(m: dict, name: str, zh: bool) -> list[str]:
    way_zh, way_en = ("跌", "fall") if m["falling"] else ("涨", "rise")
    lines = [(f"上一交易日{name}{'下跌' if m['falling'] else '上涨'} {abs(m['change_pct']):.2f}%，是过去 {m['days']} 个交易日里第 {m['rank']} 大的单日{way_zh}幅"
              f"（约 {abs(m['sigma']):.1f} 个标准差）。") if zh else
             (f"{name} {'fell' if m['falling'] else 'rose'} {abs(m['change_pct']):.2f}% in the last session: the {ordinal(m['rank'])} largest daily "
              f"{way_en} of the past {m['days']} sessions (about {abs(m['sigma']):.1f} standard deviations).")]
    for a in (m["after_5"], m["after_20"]):
        if a:
            lines.append((f"过去一年同方向、幅度相近的 {a['count']} 次之后 {a['days']} 个交易日：{a['higher']} 次收盘价更高，"
                          f"中位数 {pct(a['median'])}，最差 {pct(a['worst'])}，最好 {pct(a['best'])}。") if zh else
                         (f"After the past year's {a['count']} similar moves, {a['days']} sessions later the price was higher {a['higher']} "
                          f"times; median {pct(a['median'])}, worst {pct(a['worst'])}, best {pct(a['best'])}."))
    if not m["similar"]:
        lines.append("过去一年没有同方向、幅度相近的单日变动。" if zh else "The past year has no similar daily move to compare with.")
    return lines


def profile_lines(p: dict, zh: bool, show) -> list[str]:
    if zh:
        trend = (f"收盘价在 20 日均线{'之上' if p['above_ma20'] else '之下'}、60 日均线{'之上' if p['above_ma60'] else '之下'}，"
                 f"20 日均线{'高于' if p['ma20_above_ma60'] else '低于'} 60 日均线。")
        return [trend,
                f"52 周区间 {show(p['low_52w'])} – {show(p['high_52w'])}，现价比最高点{'低' if p['from_high_pct'] < 0 else '高'} {abs(p['from_high_pct']):.1f}%，"
                f"比最低点高 {p['from_low_pct']:.1f}%。",
                f"近 60 日年化波动率 {p['volatility_pct']:.0f}%；过去一年从高点最大回落 {abs(p['max_drawdown_pct']):.1f}%。"
                + (f"上一交易日成交量是 20 日均量的 {p['volume_ratio']:.1f} 倍。" if p["volume_ratio"] else "")]
    trend = (f"The close is {'above' if p['above_ma20'] else 'below'} its 20-day average and {'above' if p['above_ma60'] else 'below'} its 60-day "
             f"average; the 20-day is {'above' if p['ma20_above_ma60'] else 'below'} the 60-day.")
    return [trend,
            f"52-week range {show(p['low_52w'])} – {show(p['high_52w'])}; {abs(p['from_high_pct']):.1f}% below the high, {p['from_low_pct']:.1f}% above the low.",
            f"Annualised volatility over 60 days {p['volatility_pct']:.0f}%; the largest fall from a peak this year {abs(p['max_drawdown_pct']):.1f}%."
            + (f" Volume in the last session was {p['volume_ratio']:.1f}× its 20-day average." if p["volume_ratio"] else "")]


def fit_lines(f: dict, zh: bool, yuan) -> list[str]:
    words = {
        "RISK_LEVEL": lambda c: (f"风险等级：产品 R{c['risk']}，你的测评 C{c['level']}" if c["level"] else "风险等级：还没有做风险测评")
        if zh else (f"Risk level: R{c['risk']} against your C{c['level']}" if c["level"] else "Risk level: no risk assessment yet"),
        "CONCENTRATION": lambda c: (f"集中度：买入后这一只占你资产的 {c['share_pct']:.1f}%（上限 {c['limit_pct']}%）" if zh
                                    else f"Concentration: this one name would be {c['share_pct']:.1f}% of your money (limit {c['limit_pct']}%)"),
        "CASH_BUFFER": lambda c: (f"备用金：买入后活期还剩 {yuan(c['left_fen'])}（至少留 {yuan(c['floor_fen'])}）" if zh
                                  else f"Cash buffer: {yuan(c['left_fen'])} left in the current account (keep at least {yuan(c['floor_fen'])})"),
    }
    return [("✓ " if c["ok"] else "✗ ") + words[c["code"]](c) for c in f["checks"]]


def ordinal(n: int) -> str:
    return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


# --- both sides: the facts a bull and a bear would each point to, never a verdict ---

def sides(m: dict | None, p: dict | None, zh: bool, show, rsi: float | None = None) -> tuple[list[str], list[str]]:
    """The same numbers sorted into what is usually read as pointing up and what as pointing down. Each line is a fact
    with its number; which side wins is not said, because no one knows."""
    bull: list[str] = []
    bear: list[str] = []

    def side(up: bool, zh_text: str, en_text: str) -> None:
        (bull if up else bear).append(zh_text if zh else en_text)

    if p:
        if p["above_ma20"] and p["above_ma60"]:
            side(True, "收盘价在 20 日和 60 日均线之上（常被看作上升趋势）", "The close is above its 20- and 60-day averages (often read as an uptrend)")
        elif not p["above_ma20"] and not p["above_ma60"]:
            side(False, "收盘价在 20 日和 60 日均线之下（常被看作下降趋势）", "The close is below its 20- and 60-day averages (often read as a downtrend)")
        if p["ma20_above_ma60"]:
            side(True, "20 日均线在 60 日均线之上", "The 20-day average is above the 60-day")
        else:
            side(False, "20 日均线在 60 日均线之下", "The 20-day average is below the 60-day")
        if p["from_high_pct"] <= -20:
            side(True, f"比 52 周最高点 {show(p['high_52w'])} 低 {abs(p['from_high_pct']):.1f}%", f"{abs(p['from_high_pct']):.1f}% below the 52-week high of {show(p['high_52w'])}")
        if p["from_low_pct"] <= 10:
            side(False, f"离 52 周最低点 {show(p['low_52w'])} 只高 {p['from_low_pct']:.1f}%", f"Only {p['from_low_pct']:.1f}% above the 52-week low of {show(p['low_52w'])}")
        if p["change_1y_pct"] >= 0:
            side(True, f"过去一年上涨 {p['change_1y_pct']:.1f}%", f"Up {p['change_1y_pct']:.1f}% over the past year")
        else:
            side(False, f"过去一年下跌 {abs(p['change_1y_pct']):.1f}%", f"Down {abs(p['change_1y_pct']):.1f}% over the past year")
        if p["volatility_pct"] >= 40:
            side(False, f"近 60 日年化波动率 {p['volatility_pct']:.0f}%，波动很大", f"Annualised volatility of {p['volatility_pct']:.0f}% over 60 days: large swings")
        if p["max_drawdown_pct"] <= -20:
            side(False, f"过去一年从高点最多回落 {abs(p['max_drawdown_pct']):.1f}%", f"It fell as much as {abs(p['max_drawdown_pct']):.1f}% from a peak this year")
        if p["volume_ratio"] and p["volume_ratio"] >= 1.5:
            side(not m or not m["falling"], f"上一交易日成交量是 20 日均量的 {p['volume_ratio']:.1f} 倍",
                 f"Volume in the last session was {p['volume_ratio']:.1f}× its 20-day average")
    if rsi is not None and rsi < 30:
        side(True, f"RSI(14) 为 {rsi:.1f}，低于 30（通常称为超卖）", f"RSI(14) is {rsi:.1f}, below 30 (usually called oversold)")
    if rsi is not None and rsi > 70:
        side(False, f"RSI(14) 为 {rsi:.1f}，高于 70（通常称为超买）", f"RSI(14) is {rsi:.1f}, above 70 (usually called overbought)")
    if m:
        for a in (m["after_20"], m["after_5"]):
            if a and a["count"] >= 3:
                higher = a["higher"] / a["count"]
                side(higher >= 0.5,
                     f"过去一年相近的{'下跌' if m['falling'] else '上涨'}之后 {a['days']} 个交易日，{a['count']} 次里 {a['higher']} 次更高（中位数 {a['median']:+.2f}%）",
                     f"After the year's similar {'falls' if m['falling'] else 'rises'}, {a['days']} sessions later {a['higher']} of {a['count']} were higher (median {a['median']:+.2f}%)")
                break
        if m["sharp"] and m["falling"]:
            side(False, f"上一交易日下跌 {abs(m['change_pct']):.2f}%，是一年里第 {m['rank']} 大的单日跌幅",
                 f"It fell {abs(m['change_pct']):.2f}% in the last session, the {ordinal(m['rank'])} largest daily fall of the year")
        if m["sharp"] and not m["falling"]:
            side(True, f"上一交易日上涨 {m['change_pct']:.2f}%，是一年里第 {m['rank']} 大的单日涨幅",
                 f"It rose {m['change_pct']:.2f}% in the last session, the {ordinal(m['rank'])} largest daily rise of the year")
    return bull, bear

"""Technical indicators over daily bars, worked out by the bank's code (the chart only draws them).

The usual definitions, as Chinese market apps show them: moving averages (MA5/10/20/60), Bollinger bands (20 days, two
standard deviations), RSI (14, Wilder's smoothing), MACD (12/26/9; the bar is 2 × (DIF − DEA)), KDJ (9/3/3) and the
volume's 5-day average. Every list lines up with the bars; None where there isn't enough history yet.

They describe past prices only. What the app says about them is a fact ('收盘价在 MA20 之下', 'RSI 低于 30'), never a
signal to buy or sell: the bank doesn't give investment advice, and no indicator predicts a price.
"""

from __future__ import annotations

import math

Series = list[float | None]


def sma(values: list[float], n: int) -> Series:
    out: Series = [None] * len(values)
    total = 0.0
    for i, v in enumerate(values):
        total += v
        if i >= n:
            total -= values[i - n]
        if i >= n - 1:
            out[i] = total / n
    return out


def ema(values: list[float], n: int) -> list[float]:
    """Exponential average seeded with the first value, the way Chinese charting apps start it."""
    k = 2 / (n + 1)
    out: list[float] = []
    for v in values:
        out.append(v if not out else out[-1] + k * (v - out[-1]))
    return out


def bollinger(closes: list[float], n: int = 20, width: float = 2.0) -> tuple[Series, Series, Series]:
    mid = sma(closes, n)
    up: Series = [None] * len(closes)
    low: Series = [None] * len(closes)
    for i in range(n - 1, len(closes)):
        window = closes[i - n + 1:i + 1]
        sd = math.sqrt(sum((x - mid[i]) ** 2 for x in window) / n)  # type: ignore[operator]
        up[i], low[i] = mid[i] + width * sd, mid[i] - width * sd  # type: ignore[operator]
    return up, mid, low


def rsi(closes: list[float], n: int = 14) -> Series:
    """Wilder's RSI: the first average over n changes, then each day (prev × (n−1) + today) / n."""
    out: Series = [None] * len(closes)
    if len(closes) <= n:
        return out
    gains = [max(closes[i] - closes[i - 1], 0) for i in range(1, len(closes))]
    losses = [max(closes[i - 1] - closes[i], 0) for i in range(1, len(closes))]
    gain, loss = sum(gains[:n]) / n, sum(losses[:n]) / n
    for i in range(n, len(closes)):
        if i > n:
            gain = (gain * (n - 1) + gains[i - 1]) / n
            loss = (loss * (n - 1) + losses[i - 1]) / n
        out[i] = 100.0 if loss == 0 else 100 - 100 / (1 + gain / loss)
    return out


def macd(closes: list[float], fast: int = 12, slow: int = 26, signal: int = 9) -> tuple[list[float], list[float], list[float]]:
    dif = [a - b for a, b in zip(ema(closes, fast), ema(closes, slow), strict=True)]
    dea = ema(dif, signal)
    return dif, dea, [2 * (a - b) for a, b in zip(dif, dea, strict=True)]


def kdj(highs: list[float], lows: list[float], closes: list[float], n: int = 9) -> tuple[Series, Series, Series]:
    """RSV over n days; K and D start at 50 and move a third of the way each day; J = 3K − 2D."""
    k_out: Series = [None] * len(closes)
    d_out: Series = [None] * len(closes)
    j_out: Series = [None] * len(closes)
    k = d = 50.0
    for i in range(len(closes)):
        if i < n - 1:
            continue
        high, low = max(highs[i - n + 1:i + 1]), min(lows[i - n + 1:i + 1])
        rsv = 50.0 if high == low else (closes[i] - low) / (high - low) * 100
        k = (2 * k + rsv) / 3
        d = (2 * d + k) / 3
        k_out[i], d_out[i], j_out[i] = k, d, 3 * k - 2 * d
    return k_out, d_out, j_out


def rounded(values, digits: int) -> list:
    return [None if v is None else round(v, digits) for v in values]


def all_of(bars: list[list], digits: int = 2) -> dict:
    """Every indicator for bars [day, close, open, high, low, volume], each a list as long as the bars."""
    closes = [b[1] for b in bars]
    highs = [max(b[3], b[1]) for b in bars]  # a day's range always holds its close
    lows = [min(b[4], b[1]) for b in bars]
    volumes = [float(b[5]) for b in bars]
    up, mid, low = bollinger(closes)
    dif, dea, hist = macd(closes)
    k, d, j = kdj(highs, lows, closes)
    extra = digits + 1
    return {"ma5": rounded(sma(closes, 5), extra), "ma10": rounded(sma(closes, 10), extra), "ma20": rounded(sma(closes, 20), extra),
            "ma60": rounded(sma(closes, 60), extra), "boll_up": rounded(up, extra), "boll_mid": rounded(mid, extra),
            "boll_low": rounded(low, extra), "rsi": rounded(rsi(closes), 2), "dif": rounded(dif, extra + 1),
            "dea": rounded(dea, extra + 1), "hist": rounded(hist, extra + 1), "k": rounded(k, 2), "d": rounded(d, 2),
            "j": rounded(j, 2), "vol_ma5": rounded(sma(volumes, 5), 0)}


def described(ind: dict, close: float, lang: str) -> list[dict]:
    """What the latest values are, in plain facts: no 'buy' or 'sell', no forecast."""
    def last(name):
        values = ind[name]
        return values[-1] if values else None

    zh = lang == "zh"
    rows = []
    for n in (5, 20, 60):
        ma = last(f"ma{n}")
        if ma is not None:
            above = close >= ma
            rows.append({"name": f"MA{n}", "value": ma, "note": (f"收盘价在 MA{n} {'之上' if above else '之下'}" if zh
                                                                 else f"Close {'above' if above else 'below'} MA{n}")})
    r = last("rsi")
    if r is not None:
        zone = ("高于 70（通常称为超买区）" if r > 70 else "低于 30（通常称为超卖区）" if r < 30 else "在 30–70 之间") if zh else \
            ("above 70 (usually called overbought)" if r > 70 else "below 30 (usually called oversold)" if r < 30 else "between 30 and 70")
        rows.append({"name": "RSI(14)", "value": r, "note": zone})
    dif, dea, hist = last("dif"), last("dea"), last("hist")
    if dif is not None:
        rows.append({"name": "MACD(12,26,9)", "value": hist, "note": (
            f"DIF 在 DEA {'之上' if dif >= dea else '之下'}，柱{'为正' if hist >= 0 else '为负'}" if zh
            else f"DIF {'above' if dif >= dea else 'below'} DEA, bar {'positive' if hist >= 0 else 'negative'}")})
    k, d, j = last("k"), last("d"), last("j")
    if k is not None:
        rows.append({"name": "KDJ(9,3,3)", "value": k, "note": f"K {k:.1f} · D {d:.1f} · J {j:.1f}"})
    up, low = last("boll_up"), last("boll_low")
    if up is not None and up != low:
        place = (close - low) / (up - low) * 100
        rows.append({"name": "BOLL(20,2)", "value": round(place, 1), "note": (
            f"价格位于布林带 {place:.0f}% 处（0 为下轨，100 为上轨）" if zh else f"Price at {place:.0f}% of the band (0 lower, 100 upper)")})
    return rows

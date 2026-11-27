"""The technical agent: reads the daily indicators and says how this instrument's own history moved after the same
readings. All code, no model.

For every session t the agent puts each indicator into a state ('close above MA20', 'RSI 30-50', 'MACD crossed up 2
sessions ago'...). Standing at a decision day T, it looks only at earlier sessions whose 5-session outcome was
already known by T (t + 5 <= T): how often did the price end higher after the same state, against how often it ended
higher after any session? A state that beat the ordinary rate by EDGE points over at least MIN_CASES cases leans that
way; the rest lean nowhere.

The same function runs at every past T (walk-forward), so the hit rate the desk shows was earned on data the agent
had not seen when it made each call. Nothing here says buy or sell: it is a count of what happened before.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app import indicators

HORIZON = 5  # sessions ahead
WARMUP = 60  # bars before every indicator has a value (MA60)
LEARN = 120  # sessions of known outcomes before the first walk-forward call
MIN_CASES = 8
EDGE = 5.0  # points over the ordinary rate before a state leans
SHRINK = 30  # a state seen n times counts n / (n + SHRINK) of its edge
LEAN_BAND = 3.0  # the overall probability must be this far from 50% to lean


def lean_of(prob_up: float) -> str:
    return "up" if prob_up >= 50 + LEAN_BAND else "down" if prob_up <= 50 - LEAN_BAND else "flat"


@dataclass(frozen=True)
class Signal:
    key: str
    name: tuple[str, str]  # zh, en
    state: Callable[[dict, list[list], int], str | None]
    text: Callable[[str, dict, list[list], int, bool], str]


def _v(ind: dict, name: str, i: int):
    values = ind.get(name) or []
    return values[i] if i < len(values) else None


def _ma20(ind, bars, i):
    ma = _v(ind, "ma20", i)
    return None if ma is None else ("above" if bars[i][1] >= ma else "below")


def _ma20_text(state, ind, bars, i, zh):
    ma = _v(ind, "ma20", i)
    return (f"收盘价在 MA20（{ma:,.2f}）之{'上' if state == 'above' else '下'}" if zh
            else f"Close {'above' if state == 'above' else 'below'} MA20 ({ma:,.2f})")


def _stack(ind, bars, i):
    a, b, c = _v(ind, "ma5", i), _v(ind, "ma10", i), _v(ind, "ma20", i)
    if None in (a, b, c):
        return None
    return "bull" if a > b > c else "bear" if a < b < c else "mixed"


def _stack_text(state, ind, bars, i, zh):
    return {"bull": ("均线多头排列（MA5 > MA10 > MA20）", "Averages stacked upward (MA5 > MA10 > MA20)"),
            "bear": ("均线空头排列（MA5 < MA10 < MA20）", "Averages stacked downward (MA5 < MA10 < MA20)"),
            "mixed": ("均线交错，没有排列", "Averages tangled, no order")}[state][0 if zh else 1]


def _cross_age(ind, i) -> tuple[str, int] | None:
    for back in range(0, 3):
        j = i - back
        if j < 1:
            break
        d0, e0, d1, e1 = _v(ind, "dif", j - 1), _v(ind, "dea", j - 1), _v(ind, "dif", j), _v(ind, "dea", j)
        if None in (d0, e0, d1, e1):
            return None
        if d0 <= e0 and d1 > e1:
            return "golden", back
        if d0 >= e0 and d1 < e1:
            return "death", back
    return None


def _macd(ind, bars, i):
    if i < WARMUP:  # the averages behind DIF need a run-in
        return None
    dif, dea = _v(ind, "dif", i), _v(ind, "dea", i)
    if dif is None or dea is None:
        return None
    crossed = _cross_age(ind, i)
    if crossed:
        return crossed[0]
    return "above" if dif >= dea else "below"


def _macd_text(state, ind, bars, i, zh):
    if state in ("golden", "death"):
        back = (_cross_age(ind, i) or (state, 0))[1]
        when = ("今天" if back == 0 else f"{back} 个交易日前") if zh else ("today" if back == 0 else f"{back} session{'s' if back > 1 else ''} ago")
        return (f"MACD {'金叉' if state == 'golden' else '死叉'}（{when}）" if zh
                else f"MACD crossed {'up' if state == 'golden' else 'down'} ({when})")
    return (f"DIF 在 DEA 之{'上' if state == 'above' else '下'}" if zh else f"DIF {'above' if state == 'above' else 'below'} DEA")


def _rsi(ind, bars, i):
    r = _v(ind, "rsi", i)
    if r is None:
        return None
    return "low" if r < 30 else "weak" if r < 50 else "strong" if r <= 70 else "high"


def _rsi_text(state, ind, bars, i, zh):
    r = _v(ind, "rsi", i)
    zone = {"low": ("低于 30", "below 30"), "weak": ("30–50", "30–50"), "strong": ("50–70", "50–70"),
            "high": ("高于 70", "above 70")}[state][0 if zh else 1]
    return f"RSI {r:.1f}（{zone}）" if zh else f"RSI {r:.1f} ({zone})"


def _kdj(ind, bars, i):
    k, d, j = _v(ind, "k", i), _v(ind, "d", i), _v(ind, "j", i)
    if None in (k, d, j):
        return None
    if j < 0:
        return "j_low"
    if j > 100:
        return "j_high"
    return "k_up" if k >= d else "k_down"


def _kdj_text(state, ind, bars, i, zh):
    k, d, j = _v(ind, "k", i), _v(ind, "d", i), _v(ind, "j", i)
    head = {"j_low": ("J 值低于 0", "J below 0"), "j_high": ("J 值高于 100", "J above 100"),
            "k_up": ("K 在 D 之上", "K above D"), "k_down": ("K 在 D 之下", "K below D")}[state][0 if zh else 1]
    return f"{head} · K {k:.0f} D {d:.0f} J {j:.0f}"


def _boll_place(ind, bars, i):
    up, low = _v(ind, "boll_up", i), _v(ind, "boll_low", i)
    if up is None or low is None or up == low:
        return None
    return (bars[i][1] - low) / (up - low) * 100


def _boll(ind, bars, i):
    p = _boll_place(ind, bars, i)
    if p is None:
        return None
    return "under" if p < 0 else "low" if p < 20 else "over" if p > 100 else "high" if p > 80 else "mid"


def _boll_text(state, ind, bars, i, zh):
    p = _boll_place(ind, bars, i)
    if state == "under":
        return "收盘价跌破布林下轨" if zh else "Close below the lower Bollinger band"
    if state == "over":
        return "收盘价突破布林上轨" if zh else "Close above the upper Bollinger band"
    return f"价格位于布林带 {p:.0f}% 处" if zh else f"Price at {p:.0f}% of the Bollinger band"


def _volume(ind, bars, i):
    avg = _v(ind, "vol_ma5", i)
    if not avg or not bars[i][5] or i < 1:
        return None
    ratio = bars[i][5] / avg
    if ratio > 1.5:
        return "surge_down" if bars[i][1] < bars[i - 1][1] else "surge_up"
    return "quiet" if ratio < 0.6 else "normal"


def _volume_text(state, ind, bars, i, zh):
    ratio = bars[i][5] / _v(ind, "vol_ma5", i)
    base = f"成交量为5日均量的 {ratio:.1f} 倍" if zh else f"Volume {ratio:.1f}× its 5-day average"
    extra = {"surge_down": ("，当日下跌", ", on a down day"), "surge_up": ("，当日上涨", ", on an up day")}.get(state)
    return base + (extra[0 if zh else 1] if extra else "")


def _trend(ind, bars, i):
    if i < 20:
        return None
    move = (bars[i][1] / bars[i - 20][1] - 1) * 100
    return "fall" if move < -10 else "rise" if move > 10 else "flat"


def _trend_text(state, ind, bars, i, zh):
    move = (bars[i][1] / bars[i - 20][1] - 1) * 100
    return f"近 20 个交易日 {move:+.1f}%" if zh else f"{move:+.1f}% over the last 20 sessions"


SIGNALS = [
    Signal("ma20", ("MA20", "MA20"), _ma20, _ma20_text),
    Signal("stack", ("均线排列", "MA stack"), _stack, _stack_text),
    Signal("macd", ("MACD", "MACD"), _macd, _macd_text),
    Signal("rsi", ("RSI(14)", "RSI(14)"), _rsi, _rsi_text),
    Signal("kdj", ("KDJ", "KDJ"), _kdj, _kdj_text),
    Signal("boll", ("BOLL", "BOLL"), _boll, _boll_text),
    Signal("volume", ("成交量", "Volume"), _volume, _volume_text),
    Signal("trend", ("20日动量", "20-day move"), _trend, _trend_text),
]


class History:
    """Every state and outcome of one instrument's bars, with running counts, so each walk-forward step is O(1)."""

    def __init__(self, bars: list[list], horizon: int = HORIZON):
        self.bars, self.h = bars, horizon
        n = len(bars)
        self.ind = indicators.all_of(bars, 4) if n >= 2 else {}
        self.fwd = [(bars[t + horizon][1] / bars[t][1] - 1) * 100 if t + horizon < n else None for t in range(n)]
        self.states = {s.key: [s.state(self.ind, bars, t) if t >= 20 else None for t in range(n)] for s in SIGNALS}
        # cum[key][state] = (cases, ups) over t < i, counting only sessions whose outcome exists
        self.cum: dict[str, dict[str, tuple[list[int], list[int]]]] = {}
        for key, seq in self.states.items():
            table: dict[str, tuple[list[int], list[int]]] = {}
            for s in {x for x in seq if x}:
                cases, ups = [0], [0]
                for t in range(n):
                    hit = seq[t] == s and self.fwd[t] is not None
                    cases.append(cases[-1] + hit)
                    ups.append(ups[-1] + (hit and self.fwd[t] > 0))
                table[s] = (cases, ups)
            self.cum[key] = table
        all_cases, all_ups = [0], [0]
        for t in range(n):
            ok = t >= WARMUP and self.fwd[t] is not None
            all_cases.append(all_cases[-1] + ok)
            all_ups.append(all_ups[-1] + (ok and self.fwd[t] > 0))
        self.all = (all_cases, all_ups)

    def known(self, at: int) -> int:
        """How many leading sessions have an outcome known at session `at` (their t + h <= at)."""
        return max(0, min(len(self.bars), at - self.h + 1))

    def read(self, at: int) -> tuple[float, list[dict]]:
        """The probability of a higher close `h` sessions after `at`, from sessions known by then, and each signal."""
        lim = self.known(at)
        n_all, ups_all = self.all[0][lim], self.all[1][lim]
        base_up = ups_all / n_all * 100 if n_all else 50.0
        rows, total = [], 0.0
        for sig in SIGNALS:
            state = self.states[sig.key][at]
            if state is None:
                continue
            cases_l, ups_l = self.cum[sig.key].get(state, ([0] * (lim + 1), [0] * (lim + 1)))
            cases, ups = cases_l[lim], ups_l[lim]
            rate = ups / cases * 100 if cases else base_up
            edge = rate - base_up
            lean = "flat"
            if cases >= MIN_CASES and edge >= EDGE:
                lean = "up"
            elif cases >= MIN_CASES and -edge >= EDGE:
                lean = "down"
            if lean != "flat":
                total += edge * cases / (cases + SHRINK)
            rows.append({"key": sig.key, "state_key": state, "lean": lean, "cases": cases,
                         "hits": ups if lean != "down" else cases - ups,
                         "base_pct": round(base_up if lean != "down" else 100 - base_up), "rate": rate})
        # the signals overlap (MA20, the stack and the 20-day move all follow the trend): averaged, not added
        prob = base_up + (total / len(rows) if rows else 0.0)
        return max(30.0, min(70.0, prob)), rows

    def walk_forward(self, every: int | None = None) -> dict:
        """Every `every` sessions (default: the horizon, so outcomes don't overlap) from the first session with
        LEARN known outcomes: the call made with what was known then, and what happened."""
        step = every or self.h
        first = WARMUP + LEARN + self.h
        calls = []
        for at in range(first, len(self.bars) - self.h, step):
            prob, _ = self.read(at)
            lean = lean_of(prob)
            outcome = self.fwd[at]
            right = None if lean == "flat" else (outcome > 0) == (lean == "up")
            calls.append({"day": self.bars[at][0], "lean": lean, "prob_pct": round(prob), "outcome_pct": round(outcome, 2),
                          "right": right})
        directional = [c for c in calls if c["right"] is not None]
        hits = sum(c["right"] for c in directional)
        always_up = sum(c["outcome_pct"] > 0 for c in directional)
        n = len(directional)
        return {"forecasts": n, "hits": hits, "hit_pct": round(hits / n * 100) if n else None,
                "base_pct": round(always_up / n * 100) if n else None, "calls": calls,
                "since": calls[0]["day"] if calls else None}


def view(bars: list[list], lang: str) -> dict:
    """The technical agent's reading of the latest session, its signals in words, and its walk-forward record."""
    zh = lang == "zh"
    if len(bars) < WARMUP + 5:
        return {"lean": "flat", "prob_up": 50.0, "score": 0, "signals": [], "backtest": None, "day": bars[-1][0] if bars else None,
                "close": bars[-1][1] if bars else None, "bars": len(bars)}
    hist = History(bars)
    at = len(bars) - 1
    prob, rows = hist.read(at)
    signals = []
    for row in rows:
        sig = next(s for s in SIGNALS if s.key == row["key"])
        signals.append({"name": sig.name[0 if zh else 1], "state": sig.text(row["state_key"], hist.ind, bars, at, zh),
                        "lean": row["lean"], "cases": row["cases"], "hits": row["hits"], "base_pct": row["base_pct"]})
    record = hist.walk_forward()
    return {"lean": lean_of(prob), "prob_up": round(prob, 1), "score": max(-100, min(100, round((prob - 50) * 8))),
            "signals": signals, "backtest": record, "day": bars[at][0], "close": bars[at][1], "bars": len(bars)}

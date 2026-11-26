"""The chart's technical indicators (app/indicators.py), on series whose answers can be worked out by hand, and the
candles endpoint that serves them with real-shaped bars."""

import math

import pytest
from test_stocks import FakeMarket

from app import indicators, market


def test_moving_averages_and_bollinger_on_a_simple_series():
    closes = [float(x) for x in range(1, 11)]  # 1..10
    assert indicators.sma(closes, 5)[:4] == [None] * 4
    assert indicators.sma(closes, 5)[4:] == [3.0, 4.0, 5.0, 6.0, 7.0, 8.0]
    ema = indicators.ema([10.0, 20.0], 3)  # k = 0.5
    assert ema == [10.0, 15.0]
    up, mid, low = indicators.bollinger([5.0] * 25)
    assert up[-1] == mid[-1] == low[-1] == 5.0  # no spread, no band
    up, mid, low = indicators.bollinger(closes * 3, n=20)
    assert math.isclose(up[-1] - mid[-1], mid[-1] - low[-1])


def test_rsi_is_100_when_prices_only_rise_and_0_when_they_only_fall():
    assert indicators.rsi([float(x) for x in range(30)])[-1] == 100.0
    assert indicators.rsi([float(30 - x) for x in range(30)])[-1] == 0.0
    flat_then = indicators.rsi([10.0, 11.0] * 20)  # equal gains and losses
    assert 45 < flat_then[-1] < 55
    assert indicators.rsi([1.0] * 10) == [None] * 10  # not enough days


def test_macd_turns_positive_when_a_falling_price_turns_up():
    closes = [100.0 - i for i in range(40)] + [60.0 + 2 * i for i in range(40)]
    dif, dea, hist = indicators.macd(closes)
    assert dif[39] < 0 and hist[39] < 0
    assert dif[-1] > 0 and hist[-1] > 0
    assert hist[-1] == pytest.approx(2 * (dif[-1] - dea[-1]))


def test_kdj_stays_between_0_and_100_for_k_and_d():
    highs = [10.0 + (i % 7) for i in range(60)]
    lows = [h - 3 for h in highs]
    closes = [low + 1.5 for low in lows]
    k, d, j = indicators.kdj(highs, lows, closes)
    assert k[:8] == [None] * 8
    assert all(0 <= v <= 100 for v in k[8:] + d[8:])
    assert j[-1] == pytest.approx(3 * k[-1] - 2 * d[-1])


def test_what_the_indicators_say_is_facts_never_advice():
    bars = [[f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}", 100.0 - i * 0.5, 100.2 - i * 0.5, 101.0 - i * 0.5, 99.0 - i * 0.5, 1000] for i in range(120)]
    ind = indicators.all_of(bars)
    for lang in ("zh", "en"):
        notes = indicators.described(ind, bars[-1][1], lang)
        text = " ".join(n["note"] for n in notes)
        assert {n["name"] for n in notes} >= {"MA20", "RSI(14)", "MACD(12,26,9)", "KDJ(9,3,3)", "BOLL(20,2)"}
        for word in ("买入", "卖出", "buy", "sell", "will rise", "将上涨", "建议"):
            assert word not in text
    k = ind["k"][-1]
    assert 0 <= k <= 100
    assert "低于 30" in " ".join(n["note"] for n in indicators.described(ind, bars[-1][1], "zh"))  # it only fell


def test_a_tencent_row_becomes_a_bar_with_the_close_second():
    assert market.bar("2026-11-25", "149.300", "144.060", "150.100", "143.500", "366571889.000") == \
        ["2026-11-25", 149.3, 144.06, 150.1, 143.5, 366571889]
    assert market.bar("2026-11-25", "0", "1", "2", "0.5", "9") is None  # no close, no bar
    assert market.bar("2026-11-25", "10", "12", "11", "9", None) == ["2026-11-25", 10.0, 12.0, 12.0, 9.0, 0]  # high at least the open


def test_the_candles_endpoint_lines_every_indicator_up_with_the_bars(bank):
    market.refresh(bank.runtime.engine, FakeMarket(), checks=50, series=50)
    body = bank.get("/api/market/candles/NVDA").json()
    assert body["exchange"] == "纳斯达克" and body["sign"] == "$" and body["digits"] == 2
    n = len(body["bars"])
    assert n > 20 and all(len(values) == n for values in body["ind"].values())
    assert body["stats"]["high_52w"] >= body["stats"]["low_52w"] and body["quote"]["price"] == 149.30
    assert body["notes"] and bank.get("/api/market/candles/SPX").json()["exchange"] == "指数"
    assert bank.get("/api/market/candles/NOPE").status_code == 404

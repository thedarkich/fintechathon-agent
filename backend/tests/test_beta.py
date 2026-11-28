"""Beta (app/market.py beta): how far a share or fund has moved with its own market's index over the past year, from
the daily closes both have on the same days. Checked against series built with a known answer, then where customers
see it: the fund shelf and fund page, the 能买吗 analysis, a fund comparison, and 'what is beta'."""

from datetime import date, timedelta

import pytest
from sqlmodel import Session
from test_funds import COMPARE, FUNDS, NASDAQ, card_of
from test_stocks import PRICES, FakeMarket, texts

from app import charts, funds, market
from app.agent import offline
from app.models import MarketSeries

START = date(2025, 11, 1)


def closes(moves: list[float], first: float = 100.0) -> list[list]:
    """A daily series from day-on-day moves (0.01 = up 1%)."""
    def bar(day: int, price: float) -> list:  # [day, close, open, high, low, volume], as the source's daily bars
        return [(START + timedelta(days=day)).isoformat(), round(price, 6), round(price, 6), round(price * 1.005, 6),
                round(price * 0.995, 6), 1000]

    points, price = [bar(0, first)], first
    for i, m in enumerate(moves, start=1):
        price *= 1 + m
        points.append(bar(i, price))
    return points


def market_moves(n: int = 200) -> list[float]:
    return [0.012 * ((i * 7919) % 11 - 5) / 5 for i in range(n)]  # a market that goes up and down, deterministic


def store(session: Session, symbol: str, points: list[list]) -> None:
    row = session.get(MarketSeries, symbol) or MarketSeries(symbol=symbol, points=[], fetched_at=0)
    row.points = points
    session.add(row)
    session.commit()


@pytest.mark.parametrize("scale, want", [(1.5, 1.5), (1.0, 1.0), (0.4, 0.4), (-0.8, -0.8)])
def test_beta_is_how_far_the_instrument_moved_with_its_index(bank, scale, want):
    moves = market_moves()
    with Session(bank.runtime.engine) as session:
        store(session, "CSI300", closes(moves, 4000))
        store(session, "510300", closes([m * scale for m in moves], 4))
        b = market.beta(session, market.BY_SYMBOL["510300"])
    assert b["index"] == "CSI300" and b["days"] == 200
    assert b["beta"] == pytest.approx(want, abs=0.02) and abs(b["corr"]) == pytest.approx(1.0, abs=0.01)


def test_beta_needs_enough_shared_days_and_isn_t_given_for_the_index_itself(bank):
    moves = market_moves(40)
    with Session(bank.runtime.engine) as session:
        store(session, "CSI300", closes(moves, 4000))
        store(session, "510300", closes(moves, 4))
        assert market.beta(session, market.BY_SYMBOL["510300"]) is None  # 40 days say too little
        assert market.beta(session, market.BY_SYMBOL["CSI300"]) is None


def test_each_market_is_measured_against_its_own_index():
    assert {market.BENCHMARK[i.market] for i in market.CATALOGUE if i.market == "us"} == {"SPX"}
    assert market.BENCHMARK["hk"] == "HSI" and market.BENCHMARK["cn"] == "CSI300"


@pytest.mark.parametrize("beta, corr, words", [
    (1.42, 0.9, "比大盘波动更大"), (1.0, 0.95, "和大盘差不多"), (0.55, 0.8, "比大盘波动更小"),
    (0.05, 0.1, "和大盘关系不大"), (-0.6, -0.7, "大盘涨时它往往跌"),
])
def test_the_number_is_said_in_plain_words(beta, corr, words):
    b = {"beta": beta, "corr": corr, "days": 240, "index": "CSI300", "index_name": "沪深300指数", "index_name_en": "CSI 300"}
    said = market.beta_words(b, "zh")
    assert words in said and f"β {beta:.2f}" in said and "沪深300指数" in said
    assert "S&P" not in market.beta_words(b, "en") and "CSI 300" in market.beta_words(b, "en")


def test_the_fund_figures_carry_beta(bank):
    moves = market_moves()
    with Session(bank.runtime.engine) as session:
        store(session, "CSI300", closes(moves, 4000))
        store(session, "510300", closes([m * 1.2 for m in moves], 4))
        stats = funds.stats(session, market.BY_SYMBOL["510300"])
    assert stats["beta"] == pytest.approx(1.2, abs=0.02) and stats["beta_index"] == "CSI300"


def test_the_analysis_and_a_comparison_say_each_beta(bank, monkeypatch):
    for symbol, row in {**FUNDS, "513100": NASDAQ, "CSI300": ("沪深300", "000300", 4000.0, 3990.0, "20261126155906", None)}.items():
        monkeypatch.setitem(PRICES, symbol, row)
    market.refresh(bank.runtime.engine, FakeMarket(), checks=80, series=80)
    moves = market_moves()
    with Session(bank.runtime.engine) as session:
        store(session, "CSI300", closes(moves, 4000))
        store(session, "510300", closes([m * 1.0 for m in moves], 4))
        store(session, "513100", closes([m * 0.3 + 0.004 * ((i % 3) - 1) for i, m in enumerate(moves)], 2))
    said = texts(bank.chat("沪深300ETF的贝塔是多少"))
    assert "β 1.00（相对沪深300指数，近一年）" in said and "和大盘差不多" in said, said
    compared = texts(bank.chat(COMPARE))
    assert "β 1.00" in compared and "跟得更紧" in compared, compared
    card = card_of(bank.chat(COMPARE), "funds")
    assert {x["symbol"]: x["beta"] for x in card["items"]}["510300"] == pytest.approx(1.0, abs=0.02)
    assert "β 1.00" in str(charts.for_card(card, "zh"))  # the phone's comparison card


def test_what_beta_means_is_answered_with_the_bank_s_own_explanation(bank):
    for text in ("什么是贝塔", "贝塔是什么意思", "what does beta mean"):
        assert [s.action for s in offline.plan(text, date(2026, 11, 28)).steps] == ["explain"], text
    said = texts(bank.chat("什么是贝塔"))
    assert "大盘涨跌 1% 时它平均涨跌约 1.2%" in said and "不是买卖建议" in said
    assert offline.plan("茅台跟大盘走吗", date(2026, 11, 28)).steps[0].args["symbol"] == "600519"

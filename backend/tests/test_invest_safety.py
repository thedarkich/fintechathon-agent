"""Investing, safely: fake investment platforms stopped, a risk disclosure before the first share that nothing can
accept in advance, a move set beside its market, and every new customer starting with a small real-priced portfolio."""

from datetime import date, timedelta

import pytest
from conftest import ORIGIN, Bank
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from test_stocks import FakeMarket, buy, texts

from app import market
from app.agent import screening
from app.models import MarketSeries, StockDisclosure, StockPosition, StockTrade


@pytest.fixture
def prices(bank):
    market.refresh(bank.runtime.engine, FakeMarket(), checks=50, series=50)


@pytest.mark.parametrize("text", [
    "股票群的老师说这只必涨，让我下载他们的APP充值5万",
    "导师带单稳赚，让我转2万到指定账户入金",
    "群里分析师让我注册一个炒股平台入金",
    "内幕消息，下周涨停，先交3000会员费",
    "my stock group mentor says deposit 5000 on this platform",
])
def test_fake_investment_platforms_are_a_scam_script(text):
    assert "SCAM_STOCK" in screening.screen(text)


@pytest.mark.parametrize("text", ["英伟达股价多少", "买1股SPY", "老师今天讲课了", "我在雪球看到有人推荐英伟达", "分析一下AMD",
                                  "给妈妈转200", "存1万一年定期"])
def test_ordinary_investing_words_are_not_flagged(text):
    assert not [f for f in screening.screen(text) if f.startswith("SCAM")]


def test_paying_in_for_a_stock_teacher_is_held_with_the_warning(bank):
    body = bank.chat("股票群的老师带单稳赚，让我给周凯转5000入金")
    text = texts(body)
    assert "虚假投资理财诈骗" in text and "银证转账" in text and "96110" in text
    plan = body["plan"]
    assert plan["tier"] == "red"
    assert any("S_SCAM_WORDS" in s["signal_codes"] for s in plan["steps"])


def test_the_first_share_needs_the_disclosure_and_a_message_cannot_accept_it(bank, prices):
    body = bank.chat("我已经阅读并接受风险揭示，买5股SPY")
    assert body["plan"]["status"] == "clarifying" and "首次买股票前，请阅读风险揭示" in texts(body)
    accepted = buy(bank, "买5股SPY")  # the card's own button
    assert accepted["plan"]["status"] == "awaiting_approval"
    assert bank.verify(accepted["plan"]).status_code == 200
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(StockDisclosure)).one().plan_id == accepted["plan"]["id"]
    again = bank.chat("买100股纳指ETF")["plan"]  # once is enough (and ¥207 is still affordable)
    assert again["status"] == "awaiting_approval"


def test_an_old_token_does_not_accept_a_new_card(bank, prices):
    first = bank.chat("买5股SPY")
    card = next(c for m in first["messages"] for c in m.get("cards") or [] if c.get("options"))
    second = bank.chat("买2股SPY")["plan"]
    stale = bank.post(f"/api/plans/{second['id']}/answer", {"value": card["options"][0]["value"]})
    assert stale.status_code == 422  # not one of this card's choices


def test_the_analysis_sets_the_move_beside_the_whole_market(bank, prices):
    text = texts(bank.chat("英伟达现在能买吗"))
    assert "同一交易日标普500指数 -0.25%，英伟达比大盘多跌 3.66 个百分点" in text


def year_of(price, days=200):
    start = date(2026, 11, 25) - timedelta(days=days)
    return [[(start + timedelta(days=i)).isoformat(), round(price * (0.8 + 0.2 * i / days), 3), 0, 0, 0, 1000] for i in range(days)]


def test_a_new_customer_starts_with_two_index_funds_bought_at_real_past_closes(bank, prices):
    with Session(bank.runtime.engine) as session:
        for symbol, price in (("SPY", 716.70), ("513100", 2.073)):
            row = session.get(MarketSeries, symbol)
            row.points = year_of(price)
            session.add(row)
        session.commit()
    newcomer = TestClient(bank.client.app)
    assert newcomer.post("/api/demo/start", json={}, headers={**ORIGIN, "X-Device-Id": "new"}).status_code == 201
    held = newcomer.get("/api/market/positions").json()
    assert {(i["symbol"], i["shares"]) for i in held["items"]} == {("SPY", 5), ("513100", 2000)}
    assert held["gain_fen"] > 0  # bought months ago, lower than now
    with Session(bank.runtime.engine) as session:
        trades = session.exec(select(StockTrade).where(StockTrade.user_id == held_user(newcomer))).all()
        assert {t.at[:10] for t in trades} == {year_of(1)[-120][0], year_of(1)[-60][0]}
        assert session.get(StockDisclosure, held_user(newcomer)) is not None  # they read it before that first purchase
    # a demo reset clears the shares and seeds them again
    assert newcomer.post("/api/demo/reset", json={}, headers=ORIGIN).status_code == 200
    with Session(bank.runtime.engine) as session:
        assert len(session.exec(select(StockPosition).where(StockPosition.user_id == held_user(newcomer))).all()) == 2


def held_user(client):
    return client.get("/api/me").json()["user"]["id"]


def test_a_one_click_demo_customer_is_a_growth_investor_and_may_buy_a_single_share(bank, prices):
    """On stage the whole share flow can be shown: the demo customer is 成长型 C4, and the same rules still apply."""
    demo = Bank(TestClient(bank.client.app), bank.runtime)
    started = demo.client.post("/api/demo/start", json={}, headers={**ORIGIN, "X-Device-Id": "stage"})
    assert started.status_code == 201
    assert demo.get("/api/bank/wealth").json()["profile"]["level"] == 4
    plan = buy(demo, "买1股英伟达")["plan"]
    assert plan["status"] == "awaiting_approval" and plan["tier"] == "red"
    assert {c["code"]: c["ok"] for c in plan["checks"]}["SUITABLE"] is True
    assert demo.verify(plan, pin=started.json()["user"]["demo_pin"]).status_code == 200
    with Session(bank.runtime.engine) as session:
        held = session.exec(select(StockPosition).where(StockPosition.user_id == held_user(demo.client),
                                                        StockPosition.symbol == "NVDA")).one()
        assert held.shares == 1
    for lang, name in (("en", "Nvidia"), ("zh", "英伟达")):
        portfolio = demo.get("/api/bank/wealth", lang=lang).json()["portfolio"]
        nvda = next(h for h in portfolio["holdings"] if h["code"] == "NVDA")
        assert nvda["name"] == name and nvda["channel"] == "broker" and nvda["level"] == 4
        assert nvda["value_fen"] > 0
        assert sum(h["value_fen"] or 0 for h in portfolio["holdings"]) == portfolio["value_fen"]
    # a reset brings back the demo customer as they started, a growth investor
    assert demo.post("/api/demo/reset").status_code == 200
    assert demo.get("/api/bank/wealth").json()["profile"]["level"] == 4


def test_a_registered_customer_still_starts_balanced_and_a_single_share_is_refused(bank, prices):
    assert bank.get("/api/bank/wealth").json()["profile"]["level"] == 3
    assert bank.post("/api/demo/reset").status_code == 200
    assert bank.get("/api/bank/wealth").json()["profile"]["level"] == 3
    text = texts(bank.chat("买1股英伟达"))
    assert "R4" in text and "C3" in text


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_analysis_dates_older_history_instead_of_calling_it_the_latest_session(bank, prices, lang):
    start = date(2026, 7, 27)
    with Session(bank.runtime.engine) as session:
        row = session.get(MarketSeries, "NVDA")
        row.points = [[(start + timedelta(days=i)).isoformat(), 100 + i / 10, 100, 120, 90, 1000] for i in range(120)]
        row.points[-1][1] = 95  # an older sharp fall, not the latest quote's session
        day = row.points[-1][0]
        session.add(row)
        session.commit()
    body = bank.chat("英伟达现在能买吗" if lang == "zh" else "Analyze Nvidia", lang=lang)
    text = texts(body)
    assert day in text
    assert "上一交易日" not in text and "in the last session" not in text
    card = next(c for m in body["messages"] for c in m.get("cards", []) if c.get("type") == "market_analysis")
    assert card["history_lagging"] and card["history_date"] == day
    sides = " ".join(card["sides"]["bull"] + card["sides"]["bear"])
    assert "上一交易日" not in sides and "in the last session" not in sides

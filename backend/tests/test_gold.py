"""Gold through the bank app: the real price checked against a second source, the customer choosing the institution,
each institution's own price and minimum, and gold in the combined total. Also Hong Kong shares on the demo accounts
and the A-share daily price limit."""

import json

import pytest
from conftest import ORIGIN, Bank
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from test_stocks import FakeMarket, buy, texts

from app import gold, market
from app.models import GoldHolding, MarketQuote, StockPosition

SPOT, PREV, FUTURE = 3645.44, 3566.26, 3675.21


class GoldFeed:
    """London spot from 'Tencent', COMEX gold from 'Yahoo' (a little above spot, as a future is), a year of closes."""

    def __init__(self, spot=SPOT, future=FUTURE):
        self.spot, self.future = spot, future

    def __call__(self, url: str) -> bytes:
        if "hf_XAU" in url:
            return (f'v_hf_XAU="{self.spot},2.22,{self.spot},{self.spot + 0.4},3666.32,3557.80,14:02:00,{PREV},3566.84,0,0,0,'
                    '2026-11-27,伦敦金（现货黄金）";').encode("gbk")
        if "GC%3DF" in url and "range=1y" in url:
            stamps = [1790000000 + 86400 * d for d in range(90)]
            return json.dumps({"chart": {"result": [{"meta": {"gmtoffset": 0}, "timestamp": stamps,
                                                     "indicators": {"quote": [{"close": [3400 + d * 2.5 for d in range(90)]}]}}]}}).encode()
        if "GC%3DF" in url:
            return json.dumps({"chart": {"result": [{"meta": {"regularMarketPrice": self.future}}]}}).encode()
        raise OSError(url)


@pytest.fixture
def prices(bank):
    market.refresh(bank.runtime.engine, FakeMarket(), checks=50, series=50)
    gold.refresh(bank.runtime.engine, GoldFeed())


GRAM = round(SPOT * 6.66 / gold.OUNCE_GRAMS, 2)  # the FakeMarket's dollar rate is 6.66


def test_tencent_s_gold_line_is_read_with_its_time_and_move():
    q = gold.parse('v_hf_XAU="3645.44,2.22,3645.44,3645.79,3666.32,3557.80,14:02:00,3566.26,3566.84,0,0,0,2026-11-27,伦敦金";')
    assert q["price"] == 3645.44 and q["change_pct"] == 2.22 and q["at"] == "2026-11-27T06:02:00+00:00"
    assert gold.parse("v_hf_XAU=\"\";") is None


def test_the_gram_price_is_spot_at_the_checked_dollar_rate(bank, prices):
    with Session(bank.runtime.engine) as session:
        q = gold.quote(session)
        assert q["cny_g"] == GRAM and q["checked"] is True  # spot and the future agree within 2%
        assert len(gold.series_cny(session, 92)) > 10


def test_a_price_the_second_source_doesn_t_confirm_is_not_traded(bank):
    market.refresh(bank.runtime.engine, FakeMarket(), checks=50, series=50)
    gold.refresh(bank.runtime.engine, GoldFeed(future=SPOT * 1.1))
    text = texts(bank.chat("在中联积存金买10克黄金"))
    assert "还没和第二个数据源核对上" in text
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(GoldHolding)).first() is None


def test_the_price_comes_with_every_institution_s_own_prices(bank, prices):
    body = bank.chat("今天金价多少")
    text = texts(body)
    assert f"参考金价 ¥{GRAM:.2f}/克" in text and "中联积存金" in text and "合作金店" in text and "回购" in text
    card = next(c for m in body["messages"] for c in m.get("cards") or [] if c.get("type") == "gold")
    assert card["chart"]["big"]["value"].startswith("¥")
    bank_offer = next(o for o in card["offers"] if o["code"] == "bank")
    assert bank_offer["buy"] > GRAM > bank_offer["sell"]
    jeweller = next(o for o in card["offers"] if o["code"] == "jeweller")
    assert jeweller["buy"] > bank_offer["buy"] and jeweller["min_g"] == 10


def test_buying_gold_asks_where_then_is_one_red_card(bank, prices):
    body = bank.chat("买10克黄金")
    plan = body["plan"]
    assert plan["status"] == "clarifying"
    card = next(c for m in body["messages"] for c in m.get("cards") or [] if c.get("options"))
    assert {o["value"] for o in card["options"]} == {"bank", "jeweller"}
    answered = bank.post(f"/api/plans/{plan['id']}/answer", {"value": "bank"}).json()["plan"]
    assert answered["status"] == "awaiting_approval" and answered["tier"] == "red"
    assert {c["code"]: c["ok"] for c in answered["checks"]} == {"SUITABLE": True, "NO_PROMISE": True, "RISK_WARNING": True}
    assert bank.verify(answered).status_code == 200
    price = gold.prices(gold.BY_CODE["bank"], GRAM)[0]
    with Session(bank.runtime.engine) as session:
        held = session.exec(select(GoldHolding)).one()
        assert (held.provider, held.grams, held.cost_fen) == ("bank", 10, round(10 * price * 100))


def test_each_institution_s_minimum_and_bar_size(bank, prices):
    assert "1 克起买" in texts(bank.chat("在中联积存金买0.5克黄金"))
    assert "10 克一根" in texts(bank.chat("买15克金条"))
    assert bank.chat("买20克金条")["plan"]["status"] == "awaiting_approval"


def test_selling_gold_right_after_buying_shows_the_spread_as_a_loss(bank, prices):
    plan = bank.chat("在中联积存金买10克黄金")["plan"]
    assert bank.verify(plan).status_code == 200
    sale = bank.chat("卖掉黄金")["plan"]
    assert sale["tier"] == "red"  # below cost: the buy-back price is under the buying price
    assert "会亏" in sale["steps"][0]["text"]
    assert bank.verify(sale).status_code == 200
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(GoldHolding)).one().grams == 0


def test_gold_counts_in_the_combined_total(bank, prices):
    before = bank.get("/api/bank/wealth").json()["portfolio"]
    plan = bank.chat("在中联积存金买10克黄金")["plan"]
    assert bank.verify(plan).status_code == 200
    after = bank.get("/api/bank/wealth").json()["portfolio"]
    sell = gold.prices(gold.BY_CODE["bank"], GRAM)[1]
    assert after["gold"]["grams"] == 10 and after["gold"]["value_fen"] == round(10 * sell * 100)
    assert after["value_fen"] == before["value_fen"] + after["gold"]["value_fen"]
    assert any(r["level"] == gold.RISK for r in after["by_risk"])
    page = bank.get("/api/market/gold").json()
    assert page["held"]["grams"] == 10 and page["chart"] and len(page["offers"]) >= 2


def test_the_gold_etf_is_a_fund_not_the_gold_account(bank, prices):
    body = bank.chat("买100份黄金ETF")
    assert not [s for s in (body.get("plan") or {}).get("steps") or [] if s["action"].startswith("gold_")]


def test_a_demo_account_can_buy_a_hong_kong_share_and_a_registered_one_cannot(bank, prices):
    assert "港股通" in texts(bank.chat("买100股腾讯控股"))  # registered: quote only
    demo = Bank(TestClient(bank.client.app), bank.runtime)
    started = demo.client.post("/api/demo/start", json={}, headers={**ORIGIN, "X-Device-Id": "hk"})
    assert started.status_code == 201
    pin = started.json()["user"]["demo_pin"]
    # one lot of Tencent is about ¥29,000: more than the current account holds, so move some from savings first
    assert "活期余额不够" in texts(buy(demo, "买100股腾讯控股"))
    move = demo.chat("从储蓄账户转3万到活期")["plan"]
    assert demo.approve(move).status_code == 200, move
    assert "1手=100股" in texts(buy(demo, "买50股腾讯控股"))
    plan = buy(demo, "买100股腾讯控股")["plan"]
    assert plan["status"] == "awaiting_approval", plan
    assert "港元" not in plan["steps"][0]["text"] and "汇率" in plan["steps"][0]["text"]
    assert demo.verify(plan, pin=pin).status_code == 200
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(StockPosition).where(StockPosition.symbol == "00700")).one().shares == 100


def test_an_a_share_at_its_daily_limit_is_said_on_the_card(bank, prices):
    from app.agent.actions.stocks import limit_pct

    assert (limit_pct(market.BY_SYMBOL["600519"]), limit_pct(market.BY_SYMBOL["300750"]), limit_pct(market.BY_SYMBOL["NVDA"])) == (10, 20, None)
    with Session(bank.runtime.engine) as session:
        row = session.get(MarketQuote, "513100")  # a listed fund: ±10%
        row.change_pct = 10.0
        session.add(row)
        session.commit()
    steps = buy(bank, "买100股纳指ETF")["plan"]["steps"]
    assert "涨停" in steps[0]["text"] and "±10%" in steps[0]["text"]

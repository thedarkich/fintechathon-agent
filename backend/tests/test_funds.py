"""Funds from many fund companies and 定投 into them (app/funds.py, app/agent/actions/funds.py), against a fake market:
the shelf by company with figures from real-looking closes, a monthly plan confirmed once on a red card, the
scheduler buying whole lots each month and saying so, the months it can't buy, and what never becomes a plan."""

from datetime import date

import pytest
from sqlmodel import Session, select
from test_stocks import PRICES, FakeMarket, buy, texts

from app import clock, funds, market
from app.agent import offline
from app.agent.actions.funds import lots_for, next_day
from app.bank import ledger
from app.models import (
    InvestPlan,
    MarketSeries,
    Notification,
    RiskProfile,
    StockPosition,
    StockTrade,
    UserAccount,
)

FUNDS = {  # the listed funds the tests price: (name, full code, price, previous close, source time, cap)
    "510300": ("沪深300ETF华泰柏瑞", "510300", 4.162, 4.150, "20261126155906", None),
    "510050": ("上证50ETF华夏", "510050", 2.962, 2.950, "20261126155906", None),
    "588000": ("科创50ETF华夏", "588000", 1.447, 1.440, "20261126155906", None),
    "159915": ("创业板ETF易方达", "159915", 2.471, 2.460, "20261126155906", None),
    "511010": ("国债ETF国泰", "511010", 141.301, 141.250, "20261126155906", None),
}
LOT_FEN = round(4.162 * 100 * 100)  # one lot of the CSI 300 ETF: ¥416.20


@pytest.fixture
def prices(bank, monkeypatch):
    for symbol, row in FUNDS.items():
        monkeypatch.setitem(PRICES, symbol, row)
    market.refresh(bank.runtime.engine, FakeMarket(), checks=80, series=80)


def card_of(body, kind):
    return next(c for m in body["messages"] for c in m.get("cards") or [] if c.get("type") == kind)


def plans(bank):
    with Session(bank.runtime.engine) as session:
        return list(session.exec(select(InvestPlan)))


def set_up(bank, text="每月10号定投1000元沪深300ETF，场内券商"):
    plan = buy(bank, text)["plan"]
    assert plan["status"] == "awaiting_approval", plan
    assert bank.verify(plan).status_code == 200
    return plan


def test_every_fund_on_the_shelf_names_the_company_its_listed_name_carries():
    assert len(funds.SHELF) == 20 and all(i.kind == "etf" and i.market == "cn" and i.lot == 100 for i in funds.SHELF)
    assert market.BY_SYMBOL["510300"].manager == "huatai" and market.BY_SYMBOL["513100"].manager == "guotai"
    assert {m["code"]: m["count"] for m in funds.managers("zh")}["chinaamc"] == 5
    assert funds.find_manager("华夏") == "chinaamc" and funds.find_manager("E Fund") == "efund" and funds.find_manager("某某") is None


def test_the_past_figures_are_worked_out_from_the_closes():
    points = [["2026-01-01", 100.0], ["2026-06-01", 120.0], ["2026-09-01", 90.0], ["2026-12-01", 110.0]]
    assert funds.change(points, 91) == round((110 / 90 - 1) * 100, 2)
    assert funds.change(points, 334) == 10.0
    assert funds.change(points, 365) is None  # under a year of history: no year figure
    assert funds.drawdown(points) == 25.0  # 120 down to 90


def test_the_shelf_page_shows_funds_by_company_with_the_customer_s_level(bank, prices):
    page = bank.get("/api/market/funds").json()
    row = next(x for x in page["items"] if x["symbol"] == "510300")
    assert row["manager_name"] == "华泰柏瑞基金" and row["group"] == "broad" and row["risk"] == 3 and row["suitable"]
    assert row["lot_fen"] == LOT_FEN and row["r1m"] is not None and row["max_dd_1y"] is not None
    assert next(x for x in page["items"] if x["symbol"] == "159915")["suitable"] is False  # R4 above the C3 customer
    assert page["level"] == 3 and page["plans"]["items"] == [] and "未含分红" in page["note"]


def test_asking_for_a_company_s_funds_lists_only_theirs(bank, prices):
    body = bank.chat("华夏基金有哪些基金")
    card = card_of(body, "funds")
    assert {x["manager"] for x in card["items"]} == {"chinaamc"} and {x["symbol"] for x in card["items"]} == {"510050", "588000"}
    text = texts(body)
    assert "华夏基金在本行代销的场内基金" in text and "不能买" in text and "过往表现不代表未来" in text


def test_the_parser_keeps_a_purchase_a_purchase_and_the_bank_s_products_its_own():
    assert offline.fund_plan("买100股上证50ETF", [100.0]) is None
    assert offline.fund_plan("华夏基金有哪些基金", []).steps[0].action == "fund_list"
    assert offline.fund_plan("有哪些基金", []) is None  # the bank's own products answer that
    step = offline.fund_plan("每月10号定投500元纳指ETF，现在先买一期", [500.0]).steps[0]
    assert step.action == "invest_plan_create" and step.args == {"symbol": "513100", "amount_yuan": 500.0, "day": 10, "first_now": True, "channel": None}
    assert offline.fund_plan("暂停定投", []).steps[0].args["mode"] == "pause"
    assert offline.fund_plan("我的定投", []).steps[0].action == "invest_plans"


def test_a_monthly_plan_is_one_red_card_with_the_investment_checks(bank, prices):
    plan = buy(bank, "每月10号定投1000元沪深300ETF，场内券商")["plan"]
    assert plan["status"] == "awaiting_approval" and plan["tier"] == "red"
    assert {c["code"]: c["ok"] for c in plan["checks"]} == {"SUITABLE": True, "NO_PROMISE": True, "RISK_WARNING": True}
    text = plan["steps"][0]["text"]
    assert "每月10日" in text and "1手=100股" in text and "华泰柏瑞基金" in text and "买 200 股" in text
    assert bank.verify(plan).status_code == 200
    row = plans(bank)[0]
    assert (row.symbol, row.amount_fen, row.day, row.status, row.runs) == ("510300", 100_000, 10, "active", 0)
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(StockPosition).where(StockPosition.symbol == "510300")).first() is None


def test_the_first_month_can_be_bought_at_once_on_the_day_after_payday(bank, prices):
    set_up(bank, "每月定投1000元沪深300ETF，场内券商，现在先买一期")
    row = plans(bank)[0]
    assert row.day == 11 and row.runs == 1 and row.units == 200  # the demo salary comes on the 10th
    assert row.invested_fen == 2 * LOT_FEN + 500  # two lots and the ¥5 minimum commission, within ¥1,000
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(StockPosition).where(StockPosition.symbol == "510300")).one().shares == 200


def test_the_bank_buys_on_the_plan_s_day_each_month_and_says_so(bank, prices):
    set_up(bank)
    before = plans(bank)[0]
    days = (date.fromisoformat(before.next_on) - clock.to_date(bank.get("/api/demo/clock").json()["now"])).days + 1
    bank.post("/api/demo/advance", {"days": days})
    row = plans(bank)[0]
    assert row.runs == 1 and row.units == 200 and row.next_on == next_day(date.fromisoformat(before.next_on), 10).isoformat()
    with Session(bank.runtime.engine) as session:
        trade = session.exec(select(StockTrade).where(StockTrade.symbol == "510300")).one()
        assert trade.at.startswith(before.next_on) and trade.shares == 200
        assert session.exec(select(Notification).where(Notification.title.contains("定投已买入"))).first() is not None
    body = bank.chat("我的定投")
    item = card_of(body, "invest_plans")["items"][0]
    assert item["runs"] == 1 and item["value_fen"] == 2 * LOT_FEN and "已买 1 期" in texts(body)


def test_a_month_the_account_can_t_cover_is_skipped_and_told(bank, prices):
    set_up(bank, "每月5号定投1000元沪深300ETF，场内券商")  # before payday, so the salary doesn't come first
    with Session(bank.runtime.engine) as session:
        checking = ledger.checking(session, session.exec(select(UserAccount)).first().id)
        checking.balance_fen = 10_000
        session.add(checking)
        session.commit()
    row = plans(bank)[0]
    bank.post("/api/demo/advance", {"days": (date.fromisoformat(row.next_on) - clock.to_date(bank.get("/api/demo/clock").json()["now"])).days + 1})
    row = plans(bank)[0]
    assert (row.runs, row.skipped, row.last_note, row.status) == (0, 1, "INSUFFICIENT_FUNDS", "active")
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(StockTrade)).first() is None
        assert session.exec(select(Notification).where(Notification.title.contains("这个月没买"))).first() is not None


def test_a_plan_whose_fund_is_now_above_the_customer_s_level_pauses_itself(bank, prices):
    set_up(bank)
    with Session(bank.runtime.engine) as session:
        profile = session.exec(select(RiskProfile)).one()
        profile.level = 2
        session.add(profile)
        session.commit()
    bank.post("/api/demo/advance", {"days": 14})
    row = plans(bank)[0]
    assert (row.status, row.runs, row.last_note) == ("paused", 0, "NOT_SUITABLE")
    assert "不能买" in texts(bank.chat("恢复定投"))  # resuming is checked again


def test_shares_indices_and_funds_above_the_level_never_become_a_plan(bank, prices):
    assert "定投只做" in texts(bank.chat("每月定投1000元英伟达"))
    body = bank.chat("每月定投1000元沪深300")  # the index: the fund that tracks it is offered, never swapped in
    assert body["plan"]["status"] == "clarifying"
    assert [o["value"] for m in body["messages"] for c in m.get("cards") or [] for o in c.get("options") or []] == ["510300"]
    assert "不能买" in texts(bank.chat("每月定投1000元创业板ETF"))  # R4 for a C3 customer
    assert "不够买一手" in texts(buy(bank, "每月定投100元国债ETF，场内券商"))  # one lot is ¥14,130
    assert plans(bank) == []


def test_pausing_is_a_tap_resuming_needs_the_pin_and_stopping_keeps_what_was_bought(bank, prices):
    set_up(bank, "每月定投1000元沪深300ETF，场内券商，现在先买一期")
    pause = bank.chat("暂停定投")["plan"]
    assert pause["tier"] == "yellow" and bank.approve(pause).status_code == 200
    assert plans(bank)[0].status == "paused"
    resume = bank.chat("恢复定投")["plan"]
    assert resume["tier"] == "red" and bank.verify(resume).status_code == 200
    assert plans(bank)[0].status == "active"
    stop = bank.chat("停止定投")["plan"]
    assert bank.approve(stop).status_code == 200
    assert plans(bank)[0].status == "stopped"
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(StockPosition).where(StockPosition.symbol == "510300")).one().shares == 200


def test_the_demo_customer_starts_with_a_plan_that_bought_three_months_at_real_closes(bank, prices):
    from app.bank.seed import seed_invest_plan

    with Session(bank.runtime.engine) as session:
        user = session.exec(select(UserAccount)).first()
        series = session.get(MarketSeries, "510300")
        series.points = [[f"2026-{m:02d}-{d:02d}", 4.0 + m / 100] for m in range(1, 12) for d in range(1, 29)]
        session.add(series)
        session.commit()
        seed_invest_plan(session, user, date(2026, 11, 27))
        session.commit()
        row = session.exec(select(InvestPlan)).one()
        assert (row.runs, row.day, row.next_on, row.last_on) == (3, 11, "2026-12-11", "2026-11-11")
        trades = session.exec(select(StockTrade).where(StockTrade.symbol == "510300")).all()
        assert [t.at[:10] for t in trades] == ["2026-09-11", "2026-10-11", "2026-11-11"]
        assert row.units == sum(t.shares for t in trades) == sum(lots_for(100_000, t.price * 100, 100) for t in trades)


# --- the two channels: the bank (场外, by amount) and the partner broker (场内, whole lots) ---

from app.models import FundHolding  # noqa: E402


def options_of(body):
    return [o["value"] for m in body["messages"] for c in m.get("cards") or [] for o in c.get("options") or []]


def test_buying_a_fund_asks_where_with_each_channel_s_terms(bank, prices):
    body = buy(bank, "买沪深300ETF")
    assert body["plan"]["status"] == "clarifying" and options_of(body) == ["bank", "broker"]
    labels = " ".join(o["label_zh"] for m in body["messages"] for c in m.get("cards") or [] for o in c.get("options") or [])
    assert "¥10 起" in labels and "申购费 0.12%" in labels and "1手=100份" in labels and "佣金 0.03%" in labels
    page = bank.get("/api/market/funds").json()
    row = next(x for x in page["items"] if x["symbol"] == "511010")
    assert [c["code"] for c in row["channels"]] == ["bank", "broker"] and row["channels"][0]["fee_bp"] == 8  # a bond fund


def test_through_the_bank_any_amount_buys_units_after_the_fee(bank, prices):
    plan = buy(bank, "在银行代销买1000元沪深300ETF")["plan"]
    assert plan["status"] == "awaiting_approval" and plan["tier"] == "red"
    assert {c["code"]: c["ok"] for c in plan["checks"]} == {"SUITABLE": True, "NO_PROMISE": True, "RISK_WARNING": True}
    assert "场外" in plan["steps"][0]["text"] and "T+1" in plan["steps"][0]["text"]
    assert bank.verify(plan).status_code == 200
    with Session(bank.runtime.engine) as session:
        held = session.exec(select(FundHolding)).one()
        assert held.units == round((100_000 - 120) / 416.2, 2) and held.cost_fen == 100_000  # the 0.12% fee off the top
    total = bank.get("/api/bank/wealth").json()["portfolio"]
    assert total["funds"]["count"] == 1 and total["funds"]["value_fen"] == round(held.units * 416.2)
    assert any(h["channel"] == "bank" for h in bank.get("/api/market/funds").json()["held"])
    sale = bank.chat("卖掉沪深300ETF")["plan"]
    assert "赎回费 1.5%" in sale["steps"][0]["text"]  # sold the same day: the short-holding fee
    assert bank.verify(sale).status_code == 200
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(FundHolding)).one().units == 0


def test_a_monthly_plan_through_the_bank_buys_by_amount(bank, prices):
    set_up(bank, "每月10号定投300元国债ETF，银行代销")  # one lot would be ¥14,130 at the broker
    row = plans(bank)[0]
    assert (row.channel, row.amount_fen) == ("bank", 30_000)
    days = (date.fromisoformat(row.next_on) - clock.to_date(bank.get("/api/demo/clock").json()["now"])).days + 1
    bank.post("/api/demo/advance", {"days": days})
    row = plans(bank)[0]
    assert row.runs == 1 and row.units == round((30_000 - 24) / 14130.1, 2) and row.invested_fen == 30_000


def test_a_plan_asks_where_when_the_customer_didn_t_say(bank, prices):
    body = buy(bank, "每月定投1000元沪深300ETF")
    assert body["plan"]["status"] == "clarifying" and options_of(body) == ["bank", "broker"]


def test_a_fund_s_card_has_its_day_its_size_its_year_and_both_channels(bank, prices):
    page = bank.get("/api/market/fund/510300").json()
    assert page["tracks"] == "沪深300指数" and page["manager_name"] == "华泰柏瑞基金" and page["prev_close"] == 4.150
    assert page["high_52w"] >= page["low_52w"] > 0 and page["r1m"] is not None
    assert [c["code"] for c in page["channels"]] == ["bank", "broker"] and page["chart"]
    assert "已与雅虎财经核对" in page["source"]
    assert bank.get("/api/market/fund/NVDA").status_code == 404  # a share is not a fund on the shelf


def test_the_source_s_day_figures_are_kept_for_china_listed_funds():
    from app import market as m

    fields = ["1", "沪深300ETF华泰柏瑞", "510300", "4.162", "3.959", "3.973"] + ["0"] * 24 + ["20261127161500"] + ["0"] * 2 \
        + ["4.162", "3.958", "4.162/30280345/1", "30280345", "1236993", "5.40", "", "", "4.162", "3.958", "5.15", "2335.00",
           "2335.00", "0.00", "4.355", "3.563"]
    raw = f'v_sh510300="{"~".join(fields)}";'.encode("gbk")
    q = m.fetch_quotes(lambda url: raw)["510300"]
    assert q["market_cap"] == 2335.0
    assert q["day"]["limit_up"] == 4.355 and q["day"]["limit_down"] == 3.563 and q["day"]["turnover_wan"] == 1236993
    assert q["day"]["day_high"] == 4.162 and q["day"]["turnover_rate"] == 5.40 and q["day"]["amplitude"] == 5.15


def test_the_chart_page_says_which_instruments_have_a_fund_page(bank, prices):
    assert bank.get("/api/market/candles/510300").json()["fund"] is True
    assert bank.get("/api/market/candles/NVDA").json()["fund"] is False


# --- comparing shelf funds: '帮我比较一下纳指ETF和沪深300ETF' was answered 'no product 纳指ETF' (the 理财 list has no ETFs)

NASDAQ = ("纳指ETF国泰", "513100", 2.108, 2.073, "20261126155906", None)
COMPARE = "帮我比较一下纳指ETF和沪深300ETF，它们有什么区别？"


def test_comparing_two_shelf_funds_lists_both_with_what_each_follows(bank, prices, monkeypatch):
    monkeypatch.setitem(PRICES, "513100", NASDAQ)
    market.refresh(bank.runtime.engine, FakeMarket(), checks=80, series=80)
    assert offline.plan(COMPARE, date(2026, 11, 28)).steps[0].action == "fund_compare"
    body = bank.chat(COMPARE)
    said = texts(body)
    assert "没有找到产品" not in said and "纳斯达克100指数" in said and "沪深300指数" in said, said
    assert "汇率风险" in said and "不是买哪只的建议" in said
    card = card_of(body, "funds")
    assert card["compare"] and [x["symbol"] for x in card["items"]] == ["513100", "510300"]


def test_two_funds_on_the_same_index_are_said_to_move_together(bank, prices, monkeypatch):
    monkeypatch.setitem(PRICES, "159919", ("沪深300ETF嘉实", "159919", 4.343, 4.300, "20261126155906", None))
    market.refresh(bank.runtime.engine, FakeMarket(), checks=80, series=80)
    said = texts(bank.chat("510300和159919有什么区别"))
    assert "跟踪同一个指数" in said, said


@pytest.mark.parametrize("model_step, action", [
    ({"action": "wealth_compare", "args": {"products": ["纳指ETF", "沪深300ETF"]}}, "fund_compare"),
    ({"action": "wealth_subscribe", "args": {"product": "纳指ETF", "amount_yuan": 1000}}, "fund_buy"),
])
def test_a_model_step_that_sends_shelf_funds_to_the_wealth_list_is_moved_to_the_fund_action(tmp_path, monkeypatch, model_step, action):
    from test_model_planner import bank_with

    for symbol, row in {**FUNDS, "513100": NASDAQ}.items():
        monkeypatch.setitem(PRICES, symbol, row)
    bank, _ = bank_with(tmp_path, {"steps": [{"id": "s1", **model_step}]})
    market.refresh(bank.runtime.engine, FakeMarket(), checks=80, series=80)
    body = bank.chat(COMPARE)
    assert "没有找到产品" not in texts(body), texts(body)
    assert [s["action"] for s in body["plan"]["steps"]] == [action], body["plan"]


def test_the_bank_s_own_products_stay_on_the_wealth_list(bank):
    from app.agent.planner import PlanOut
    from app.agent.service import shelf_fund_steps

    plan = PlanOut.model_validate({"steps": [{"id": "s1", "action": "wealth_compare", "args": {"products": ["货币基金", "债券基金"]}}]})
    with Session(bank.runtime.engine) as session:
        kept, moved = shelf_fund_steps(session, plan)
    assert moved == [] and kept.steps[0].action == "wealth_compare"


def test_without_enough_closes_the_comparison_doesn_t_say_which_swung_less(bank, monkeypatch):
    monkeypatch.setitem(PRICES, "513100", NASDAQ)
    for symbol, row in FUNDS.items():
        monkeypatch.setitem(PRICES, symbol, row)
    market.refresh(bank.runtime.engine, FakeMarket(), checks=80, series=0)
    said = texts(bank.chat(COMPARE))
    assert "比不出哪只波动更小" in said and "波动差不多" not in said and "波动更小的是" not in said, said


def test_the_phone_shows_a_comparison_as_a_comparison_with_the_difference(bank, prices, monkeypatch):
    from app import charts

    monkeypatch.setitem(PRICES, "513100", NASDAQ)
    market.refresh(bank.runtime.engine, FakeMarket(), checks=80, series=80)
    built = charts.for_card(card_of(bank.chat(COMPARE), "funds"), "zh")
    said = str(built)
    assert built["title"] == "基金对比" and "符合筛选条件" not in said, said
    assert "纳斯达克100指数" in said and "沪深300指数" in said and "汇率风险" in said and "不是买哪只的建议" in said


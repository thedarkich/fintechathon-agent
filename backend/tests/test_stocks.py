"""Shares through the partner broker with real prices (app/market.py, app/agent/actions/stocks.py), tested against a
fake market source: what the chat answers, what the card checks, what can't be bought, and the one-year fixed terms."""

import json
from datetime import UTC, datetime
from urllib.parse import unquote

import pytest
from sqlmodel import Session, select

from app import charts, market
from app.models import MarketQuote, StockPosition

PRICES = {  # symbol: (name, full code, price, previous close, source time, market cap in 亿)
    "NVDA": ("英伟达", "NVDA.OQ", 149.30, 155.38, "2026-11-25 16:00:02", 36051.47),
    "AMD": ("超威半导体", "AMD.OQ", 406.03, 413.25, "2026-11-25 16:00:02", 6720.0),
    "SPY": ("标普500指数ETF-SPDR", "SPY.AM", 716.70, 718.78, "2026-11-25 16:00:01", None),
    "SPX": ("标普500", ".INX", 7182.78, 7200.78, "2026-11-25 16:32:06", None),
    "00700": ("腾讯控股", "00700", 342.80, 337.40, "2026/11/26 15:11:23", 31169.59),
    "600519": ("贵州茅台", "600519", 1469.00, 1474.84, "20261126152600", 18363.70),
    "513100": ("纳指ETF国泰", "513100", 2.073, 2.049, "20261126155906", 200.76),
}
FX_RATES = {"whUSDCNY": 6.66, "whHKDCNY": 0.8494}


class FakeMarket:
    """Tencent quotes and history, and Yahoo's check, for the instruments above; anything else isn't listed."""

    def __init__(self):
        self.check = {}  # yahoo symbol → price the second source says (default: the same)
        self.calls = []

    def __call__(self, url: str) -> bytes:
        self.calls.append(url)
        if url.startswith(market.QUOTE_URL):
            lines = []
            for code in url[len(market.QUOTE_URL):].split(","):
                if code in FX_RATES:
                    f = ["310", "美元人民币", code[2:], str(FX_RATES[code]), "0", "20261126152609"] + ["0"] * 10
                else:
                    symbol = next((i.symbol for i in market.CATALOGUE if i.tencent == code), None)
                    if symbol not in PRICES:
                        continue
                    name, full, price, prev, at, cap = PRICES[symbol]
                    f = ["200", name, full, str(price), str(prev)] + ["0"] * 25 + [at] + ["0"] * 14 + [str(cap or "")] + ["0"] * 10
                lines.append(f'v_{code}="{"~".join(f)}";')
            return "\n".join(lines).encode("gbk")
        if "fqkline" in url:
            code = url.split("param=")[1].split(",")[0]
            symbol = next((s for s, v in PRICES.items() if code in ("us" + v[1], market.BY_SYMBOL[s].tencent)), None)
            if symbol is None:
                return b'{"code":1}'
            price = PRICES[symbol][2]
            days = [[f"2026-10-{d:02d}", "0", f"{price * (1 + (30 - d) / 100):.3f}", "0", "0", "1"] for d in range(1, 31)]
            days.append(["2026-11-25", "0", f"{price:.3f}", "0", "0", "1"])
            return json.dumps({"code": 0, "data": {code: {"day": days}}}).encode()
        if "finance.yahoo.com" in url:
            yahoo = unquote(url.split("/chart/")[1].split("?")[0])
            symbol = next((i.symbol for i in market.CATALOGUE if i.yahoo == yahoo), None)
            base = PRICES[symbol][2] if symbol in PRICES else {"CNY=X": 6.66, "HKDCNY=X": 0.8494}.get(yahoo)
            if base is None:
                raise OSError("not listed")
            return json.dumps({"chart": {"result": [{"meta": {"regularMarketPrice": self.check.get(yahoo, base)}}]}}).encode()
        raise OSError(url)


@pytest.fixture
def prices(bank):
    fake = FakeMarket()
    market.refresh(bank.runtime.engine, fake, checks=50, series=50)
    return fake


def texts(body):
    return "\n".join(m.get("text") or "" for m in body["messages"])


def buy(bank, text):
    """A share bought from the chat: the first time, the risk disclosure is read and accepted on its own card."""
    body = bank.chat(text)
    plan = body.get("plan")
    if plan and plan["status"] == "clarifying":
        card = next(c for m in body["messages"] for c in m.get("cards") or [] if c.get("options"))
        assert "风险揭示" in card.get("question_zh", "") + card.get("text", "") + texts(body)
        answered = bank.post(f"/api/plans/{plan['id']}/answer", {"value": card["options"][0]["value"]})
        assert answered.status_code == 200, answered.text
        body = answered.json()
    return body


def test_the_source_s_clock_is_read_in_each_market_s_own_time():
    assert market.source_time("us", "2026-11-25 16:00:02").isoformat() == "2026-11-25T21:00:02+00:00"  # EST, UTC-5
    assert market.source_time("us", "2026-07-01 16:00:00").isoformat() == "2026-07-01T20:00:00+00:00"  # EDT, UTC-4
    assert market.source_time("hk", "2026/11/26 15:11:23").isoformat() == "2026-11-26T07:11:23+00:00"
    assert market.source_time("cn", "20261126152600").isoformat() == "2026-11-26T07:26:00+00:00"
    saturday = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)
    assert not market.is_open("us", saturday, saturday)
    monday_noon_beijing = datetime(2026, 11, 30, 2, 0, tzinfo=UTC)  # 10:00 in Shanghai and Hong Kong
    assert market.is_open("cn", monday_noon_beijing, monday_noon_beijing)
    assert not market.is_open("us", monday_noon_beijing, monday_noon_beijing)  # 21:00 in New York, Sunday
    stale = datetime(2026, 11, 29, 2, 0, tzinfo=UTC)
    assert not market.is_open("cn", monday_noon_beijing, stale)  # a holiday: the price is a day old


@pytest.mark.parametrize("text,symbols", [
    ("英伟达股价多少", ["NVDA"]), ("AMD和英伟达今天怎么样", ["AMD", "NVDA"]), ("标普500ETF", ["SPY"]), ("标普500", ["SPX"]),
    ("腾讯股价", ["00700"]), ("茅台股价跌了吗", ["600519"]), ("how is Nvidia doing", ["NVDA"]),
    ("腾讯视频会员涨价了", []), ("买两瓶茅台", []), ("苹果多少钱一斤", []), ("给特斯拉充电", []), ("amdocs", []),
])
def test_names_are_found_and_shopping_words_are_not_shares(text, symbols):
    assert [i.symbol for i in market.find(text)] == symbols


def test_prices_are_checked_against_a_second_source(bank):
    fake = FakeMarket()
    fake.check["AMD"] = 380.0  # the second source says something else: more than 1% apart
    done = market.refresh(bank.runtime.engine, fake, checks=50, series=50)
    assert done["quotes"] == len(PRICES) + 2  # and the two exchange rates
    with Session(bank.runtime.engine) as session:
        assert session.get(MarketQuote, "NVDA").checked is True
        assert session.get(MarketQuote, "AMD").checked is False
        assert session.get(MarketQuote, "USDCNY").price == 6.66
        assert session.get(MarketQuote, "NVDA").full_code == "NVDA.OQ"


def test_a_source_that_fails_keeps_the_last_good_prices(bank, prices):
    def broken(url):
        raise OSError("blocked at the venue")

    market.refresh(bank.runtime.engine, broken)
    with Session(bank.runtime.engine) as session:
        assert session.get(MarketQuote, "NVDA").price == 149.30


def test_a_price_question_is_answered_by_code_with_its_time_and_a_chart(bank, prices):
    body = bank.chat("英伟达股价多少")
    text = texts(body)
    assert "英伟达 NVDA：$149.30，日涨跌 -3.91%，市值约 3.61 万亿美元" in text
    assert "美股休市中，显示的是最近一次收盘价" in text
    assert "已与雅虎财经核对" in text and "不构成投资建议" in text
    card = next(c for m in body["messages"] for c in m.get("cards") or [] if c.get("type") == "market")
    assert card["chart"]["big"]["value"] == "$149.30"
    line = card["chart"]["parts"][0]
    assert line["type"] == "line" and min(p["y"] for p in line["points"]) == 0 and max(p["y"] for p in line["points"]) == 100


def test_a_whole_market_is_its_indices(bank, prices):
    text = texts(bank.chat("美股今天怎么样"))
    assert "标普500指数：7,182.78" in text


def test_an_index_and_a_hong_kong_share_cant_be_bought(bank, prices):
    assert "本身不能买" in texts(bank.chat("买1股标普500"))
    assert "港股通" in texts(bank.chat("买100股腾讯控股"))


def test_a_single_share_above_the_customer_s_risk_level_is_refused(bank, prices):
    text = texts(bank.chat("买10股英伟达"))
    assert "R4" in text and "C3" in text and "SPY" in text
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(StockPosition)).first() is None


def test_no_order_on_a_price_a_second_source_doesn_t_confirm(bank):
    fake = FakeMarket()
    fake.check["SPY"] = 650.0
    market.refresh(bank.runtime.engine, fake, checks=50, series=50)
    assert "还没和第二个数据源核对上" in texts(buy(bank, "买5股SPY"))


def test_buying_a_fund_is_one_red_card_and_the_money_moves_by_bank_broker_transfer(bank, prices):
    before = bank.get("/api/bank/overview").json()
    body = buy(bank, "买5股SPY")
    plan = body["plan"]
    [step] = plan["steps"]
    assert step["tier"] == "red" and "经银证转账划入合作券商" in step["text"] and "现在休市" in step["text"]
    assert {c["code"]: c["ok"] for c in plan["checks"]} == {"SUITABLE": True, "NO_PROMISE": True, "RISK_WARNING": True}
    assert bank.approve(plan).status_code == 403  # a tap is not enough
    done = bank.verify(plan)
    assert done.status_code == 200, done.text
    cost = round(5 * 716.70 * 6.66 * 100)
    commission = cost * 3 // 10_000  # 0.03%: ¥7.16
    with Session(bank.runtime.engine) as session:
        held = session.exec(select(StockPosition)).one()
        assert (held.symbol, held.shares, held.cost_fen) == ("SPY", 5, cost + commission)
    after = bank.get("/api/bank/overview").json()
    assert before != after
    positions = bank.get("/api/market/positions").json()
    assert positions["items"][0]["value_fen"] == cost and positions["gain_fen"] == -commission
    assert positions["chart"]["big"]["value"]


def test_a_shares_trade_in_lots_and_an_amount_buys_whole_lots(bank, prices):
    assert "1手=100股" in texts(buy(bank, "买50股纳指ETF"))
    plan = buy(bank, "在券商用5000块买纳指ETF")["plan"]
    assert plan["steps"][0]["text"].count("2400 股") == 1  # ¥5,000 at ¥2.073 a share: 24 lots


def test_selling_at_a_loss_needs_the_pin_and_with_a_gain_a_tap(bank, prices):
    assert bank.verify(buy(bank, "买5股SPY")["plan"]).status_code == 200
    loss = bank.chat("卖掉SPY")["plan"]
    assert loss["steps"][0]["tier"] == "red" and "会亏" in loss["steps"][0]["text"]
    with Session(bank.runtime.engine) as session:
        row = session.get(MarketQuote, "SPY")
        row.price = 800.0
        session.add(row)
        session.commit()
    gain = bank.chat("卖出2股SPY")["plan"]
    assert gain["steps"][0]["tier"] == "yellow"
    assert bank.approve(gain).status_code == 200
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(StockPosition)).one().shares == 3


def test_the_chart_s_axis_says_the_year_over_a_long_period():
    points = [[f"2025-{m:02d}-{d:02d}", 100 + m] for m in range(1, 13) for d in range(1, 15)]
    points += [[f"2026-{m:02d}-{d:02d}", 120 + m] for m in range(1, 12) for d in range(1, 15)]
    line = charts.line(None, points, "zh")
    assert (line["from"], line["to"]) == ("2025-01", "2026-11") and len(line["points"]) <= 61


def test_the_one_year_products_say_what_they_are_and_promise_nothing(bank):
    deposit = texts(bank.chat("定期存款利率多少"))  # the Smart Savings fixed deposit (tests/test_savings.py)
    assert "年利率 5.00%" in deposit and "演示参数" in deposit
    closed = texts(bank.chat("稳利一年封闭收益多少"))
    assert "稳利一年封闭" in closed and "业绩比较基准 3.00%（不代表实际收益）" in closed
    for word in ("保本", "保证收益", "稳赚", "无风险"):
        assert word not in deposit + closed


def test_a_closed_product_is_locked_for_a_year_and_so_is_a_fixed_deposit(bank):
    closed = bank.chat("买1万稳利一年封闭")["plan"]
    assert "封闭一年" in closed["steps"][0]["text"] and "前不能赎回" in closed["steps"][0]["text"]
    assert bank.verify(closed).status_code == 200
    assert "到期前不能赎回" in texts(bank.chat("赎回稳利一年封闭"))

    deposit = bank.chat("存5000定期")["plan"]
    assert deposit["tier"] == "red" and "到期前不能支取" in deposit["steps"][0]["text"]
    assert bank.verify(deposit).status_code == 200
    assert "到期前不能支取" in texts(bank.chat("把定期取出来"))


def test_the_mini_program_gets_the_price_as_a_chart_with_its_source_and_time(bank, prices):
    from app.channels import wechat
    from app.models import Message

    bank.chat("英伟达股价多少")
    with Session(bank.runtime.engine) as session:
        reply = session.exec(select(Message).where(Message.role == "assistant").order_by(Message.at.desc())).first()
        out = wechat.replies([reply], "zh", mini_program=True)
    [chart] = [o for o in out if o["kind"] == "chart"]
    assert chart["big"]["value"] == "$149.30" and chart["parts"][0]["type"] == "line"
    assert "已与雅虎财经核对" in chart["note"] and "美东时间" in chart["note"]
    assert not [o for o in out if o["kind"] == "text"]  # the chart says it all, its source and time included


def test_the_mini_program_cuts_the_statistics_never_the_bank_s_check_or_its_verdict():
    from app.channels import wechat

    full = (["英伟达 NVDA：$149.30，日涨跌 -3.91%。", "数据时间：11月25日 16:00（美东时间）。"]
            + [f"统计 {i}" for i in range(7)]
            + ["按银行的规则，买 1 股（约 ¥994.82）对你来说：", "✗ 风险等级：产品 R4，你的测评 C3",
               "✓ 集中度：占你的资产 2%", "✓ 现金缓冲：买完还剩 ¥30,000",
               "不符合银行的规则，现在不适合你买（打 ✗ 的那一项）。",
               "以上是对过去价格的统计，不预测未来走势，不构成投资建议。股市有风险，入市需谨慎。"])
    text, cut = wechat.shorten("\n".join(full), "zh")
    lines = text.splitlines()
    assert cut and len(lines) == wechat.MAX_LINES
    assert full[-6:] == lines[-6:]  # the check, its heading, the verdict and the warning
    assert lines[:2] == full[:2]  # the price stays first
    assert lines[-7] == "……还有 4 行"
    assert wechat.shorten("\n".join(f"第 {i} 行" for i in range(20)), "zh")[0].splitlines()[-2:] == ["……还有 9 行", "第 19 行"]


def test_the_invest_page_and_the_home_total_count_the_shares_with_the_bank_s_products(bank, prices):
    before = bank.get("/api/bank/overview").json()
    empty = bank.get("/api/bank/wealth").json()["portfolio"]
    assert empty["shares"]["value_fen"] == 0 and empty["value_fen"] == empty["products"]["value_fen"]
    assert before["invest_fen"] == empty["value_fen"]
    plan = buy(bank, "买5股SPY")["plan"]
    assert bank.verify(plan).status_code == 200
    spy = round(5 * 716.70 * 6.66 * 100)
    commission = spy * 3 // 10_000
    portfolio = bank.get("/api/bank/wealth").json()["portfolio"]
    assert portfolio["shares"] == {"value_fen": spy, "gain_fen": -commission, "count": 1, "unpriced": 0}
    assert portfolio["value_fen"] == portfolio["products"]["value_fen"] + spy == empty["value_fen"] + spy
    after = bank.get("/api/bank/overview").json()
    assert after["invest_fen"] == portfolio["value_fen"] and after["shares_fen"] == spy
    assert after["products_fen"] == portfolio["products"]["value_fen"]
    # the money only moved: the home page's total falls by the commission, not by the price of the shares
    assert after["cash_fen"] + after["invest_fen"] == before["cash_fen"] + before["invest_fen"] - commission
    levels = {r["level"]: r["value_fen"] for r in portfolio["by_risk"]}
    assert sum(levels.values()) == portfolio["value_fen"] and levels[3] >= spy  # SPY is an R3 fund
    level = portfolio["profile_level"]
    assert portfolio["above_profile_fen"] == sum(v for k, v in levels.items() if level and k > level)
    reply = texts(bank.chat("我的理财收益怎么样"))
    assert "另有合作券商的股票和场内基金" in reply and "两项合计" in reply


def test_a_slow_source_never_holds_the_database(bank):
    """The first version flushed a write and then waited on the network inside the same transaction: SQLite's one
    writer was held, and every customer's request waited for it, then failed with 503."""
    import threading
    import time

    fake = FakeMarket()
    histories = []
    entered, gate = threading.Event(), threading.Event()

    def slow(url):
        if "fqkline" in url:
            histories.append(url)
            if len(histories) == 2:  # the first history is already stored: a write would be pending now
                entered.set()
                gate.wait(10)
        return fake(url)

    worker = threading.Thread(target=market.refresh, args=(bank.runtime.engine, slow), kwargs={"checks": 3, "series": 4})
    worker.start()
    try:
        assert entered.wait(10)
        started = time.monotonic()
        body = bank.chat("给妈妈转200")  # writes a conversation, messages, a plan, the audit log and rate counters
        assert body["plan"] and time.monotonic() - started < 3
    finally:
        gate.set()
        worker.join(15)


def test_wallet_report_and_stock_shortlist_survive_an_incomplete_model_reply(tmp_path):
    from test_model_planner import bank_with

    from app.models import RiskProfile

    bank, gateway = bank_with(tmp_path, {"steps": [{"id": "s1", "action": "report", "args": {"offset": 0}}]})
    with Session(bank.runtime.engine) as session:
        investor = session.exec(select(RiskProfile)).one()
        investor.level = 4
        session.add(investor)
        session.commit()
    market.refresh(bank.runtime.engine, FakeMarket(), checks=50, series=50)
    text = "make a full analyzes of my wallet, suggest me stocks that i can buy"
    for reply_action in ("report", "stock_buy"):
        gateway.reply = {"steps": [{"id": "s1", "action": reply_action,
                                    "args": {} if reply_action == "report" else {"symbol": "NVDA", "shares": 1}}]}
        result = bank.chat(text, lang="en")
        assert {s["action"] for s in result["plan"]["steps"]} == {"report", "stock_shortlist"}
        cards = {c["type"]: c for m in result["messages"] for c in m["cards"]}
        assert "report" in cards
        items = cards["stock_shortlist"]["items"]
        assert [item["symbol"] for item in items] == ["NVDA", "AMD"]
        assert all(item["total_fen"] <= cards["stock_shortlist"]["available_fen"] for item in items)
    capped = bank.chat("分析我的钱包，推荐预算100元能买的股票")
    card = next(c for m in capped["messages"] for c in m["cards"] if c["type"] == "stock_shortlist")
    assert not card["items"] and card["available_fen"] == 10000 and card["reason"]

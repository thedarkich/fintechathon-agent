"""Analysing a share against its own past, whether buying it fits the customer, and alerts on sharp moves and prices
(app/market_analysis.py, app/market_alerts.py), against the fake market source of test_stocks."""

from datetime import date

import pytest
from sqlmodel import Session, select
from test_stocks import FakeMarket, texts

from app import market, market_alerts, market_analysis
from app.agent import offline
from app.models import MarketQuote, Notification, PriceAlert


@pytest.fixture
def prices(bank):
    market.refresh(bank.runtime.engine, FakeMarket(), checks=50, series=50)
    # a year of history for Nvidia and SPY, ending at their prices, Nvidia's last session -3.91%
    from datetime import timedelta

    from app.models import MarketSeries

    with Session(bank.runtime.engine) as session:
        for symbol, last, move in (("NVDA", 149.30, -3.91), ("SPY", 716.70, -0.29)):
            closes = [last / (1 + move / 100)]
            for i in range(259):
                closes.insert(0, closes[0] / (1.004 if i % 9 else 0.97))
            closes.append(last)
            day = date(2025, 11, 1)
            points = []
            for c in closes:
                points.append([day.isoformat(), round(c, 2), round(c, 2), round(c * 1.01, 2), round(c * 0.99, 2), 1_000_000])
                day += timedelta(days=1)
            row = session.get(MarketSeries, symbol)
            row.points = points
            session.add(row)
        session.commit()


def bars_from(closes):
    return [[f"d{i:03d}", c, c, c * 1.01, c * 0.99, 1000 + i] for i, c in enumerate(closes)]


def test_a_move_is_ranked_against_the_year_and_what_followed_similar_moves_is_counted():
    closes = [100.0]
    for i in range(1, 260):  # quiet days, a -5% day every 50 days that recovers, then a -6% day at the end
        closes.append(closes[-1] * (0.95 if i % 50 == 0 else 1.002))
    closes.append(closes[-1] * 0.94)
    m = market_analysis.move(bars_from(closes))
    assert m["falling"] and m["sharp"] and m["rank"] == 1 and m["change_pct"] == pytest.approx(-6.0, abs=0.01)
    assert m["similar"] == 5  # the five -5% days are at least 80% as large
    # measured from the close of each similar day: the last is too recent for 20 sessions; +0.2% a day after each
    assert m["after_20"]["count"] == 4 and m["after_20"]["higher"] == 4
    assert m["after_5"]["count"] == 5 and m["after_5"]["median"] == pytest.approx(1.0, abs=0.05)


def test_the_fit_check_is_the_bank_s_rules_with_their_numbers():
    ok = market_analysis.fit(level=4, risk=4, cost_fen=100_000, assets_fen=2_000_000, held_fen=0, checking_fen=1_000_000)
    assert ok["ok"] and {c["code"] for c in ok["checks"]} == {"RISK_LEVEL", "CONCENTRATION", "CASH_BUFFER"}
    too_much = market_analysis.fit(level=4, risk=4, cost_fen=700_000, assets_fen=3_000_000, held_fen=0, checking_fen=2_000_000)
    assert not too_much["ok"] and [c["code"] for c in too_much["checks"] if not c["ok"]] == ["CONCENTRATION"]
    no_cash = market_analysis.fit(level=4, risk=4, cost_fen=100_000, assets_fen=9_000_000, held_fen=0, checking_fen=550_000)
    assert [c["code"] for c in no_cash["checks"] if not c["ok"]] == ["CASH_BUFFER"]
    assert not market_analysis.fit(level=3, risk=4, cost_fen=1, assets_fen=9_000_000, held_fen=0, checking_fen=9_000_000)["ok"]


@pytest.mark.parametrize("text,action,args", [
    ("英伟达现在能买吗", "market_analysis", {"symbol": "NVDA", "shares": None, "amount_yuan": None}),
    ("分析一下AMD", "market_analysis", {"symbol": "AMD", "shares": None, "amount_yuan": None}),
    ("should I buy 5 shares of Nvidia", "market_analysis", {"symbol": "NVDA", "shares": 5, "amount_yuan": None}),
    ("关注英伟达", "market_watch", {"symbol": "NVDA"}),
    ("取消关注英伟达", "market_watch", {"symbol": "NVDA", "stop": True}),
    ("英伟达跌到140提醒我", "price_alert", {"symbol": "NVDA", "price": 140.0, "direction": "below"}),
    ("AMD涨到450告诉我", "price_alert", {"symbol": "AMD", "price": 450.0, "direction": "above"}),
    ("alert me when Nvidia drops to 140", "price_alert", {"symbol": "NVDA", "price": 140.0, "direction": "below"}),
    ("买10股英伟达", "stock_buy", {"symbol": "NVDA", "shares": 10, "amount_yuan": None}),
])
def test_the_rules_planner_tells_an_analysis_a_watch_and_an_alert_from_a_buy(text, action, args):
    [step] = offline.plan(text, date(2026, 11, 26)).steps
    assert (step.action, step.args) == (action, args)


def test_should_i_buy_answers_with_the_history_and_the_bank_s_rules_never_a_pick(bank, prices):
    text = texts(bank.chat("英伟达现在能买吗"))
    assert "第 1 大的单日跌幅" in text or "大的单日跌幅" in text
    assert "52 周区间" in text and "年化波动率" in text
    assert "✗ 风险等级：产品 R4，你的测评 C3" in text and "不符合银行的规则" in text
    assert "不预测未来走势，不构成投资建议" in text
    for word in ("建议买入", "建议你买", "会涨", "将上涨", "稳赚"):
        assert word not in text
    spy = texts(bank.chat("SPY现在能买吗"))
    assert "✓ 风险等级：产品 R3，你的测评 C3" in spy


def test_watching_a_share_that_just_moved_sharply_tells_the_customer_once(bank, prices):
    with Session(bank.runtime.engine) as session:
        row = session.get(MarketQuote, "NVDA")
        row.change_pct = -3.91  # the last session's real move
        session.add(row)
        session.commit()
    plan = bank.chat("关注英伟达")["plan"]
    assert plan["steps"][0]["tier"] == "yellow"
    done = bank.approve(plan)
    assert done.status_code == 200 and "3%" in texts(done.json())
    assert "小狐专属提醒对话" in texts(done.json())
    assert market_alerts.scan(bank.runtime.engine) == 0  # told already: never twice
    with Session(bank.runtime.engine) as session:
        [note] = session.exec(select(Notification).where(Notification.kind == "market")).all()
        assert note.title.startswith("英伟达上一交易日大跌 3.91%") and note.suggestion == "分析一下英伟达"
        assert "不构成投资建议" in note.body


def test_a_price_already_reached_fires_at_once_and_a_far_one_waits(bank, prices):
    assert bank.approve(bank.chat("英伟达跌到150提醒我")["plan"]).status_code == 200  # 149.30 is already below 150
    assert bank.approve(bank.chat("AMD涨到500提醒我")["plan"]).status_code == 200
    with Session(bank.runtime.engine) as session:
        alerts = {a.symbol: a.fired_at for a in session.exec(select(PriceAlert))}
        assert alerts["NVDA"] and alerts["AMD"] is None
        row = session.get(MarketQuote, "AMD")
        row.price = 501.0
        session.add(row)
        session.commit()
    assert market_alerts.scan(bank.runtime.engine) == 1
    titles = [n["title"] for n in bank.get("/api/notifications").json()["items"] if "提醒价" in n["title"]]
    assert len(titles) == 2


def test_the_mini_program_gets_market_notices_with_their_kind(bank, prices):
    from test_miniprogram import linked, phone  # a Mini Program linked to this bank customer

    token = linked(bank)
    assert bank.approve(bank.chat("英伟达跌到150提醒我")["plan"]).status_code == 200
    items = phone(bank).get("/api/channels/miniprogram/notices", headers={"Authorization": f"Bearer {token}"}).json()["items"]
    assert any(i["kind"] == "market" and "提醒价" in i["title"] for i in items)


def test_unwatching_stops_it(bank, prices):
    assert bank.approve(bank.chat("关注英伟达")["plan"]).status_code == 200
    assert bank.approve(bank.chat("取消关注英伟达")["plan"]).status_code == 200
    from app.models import MarketWatch

    with Session(bank.runtime.engine) as session:
        assert session.exec(select(MarketWatch)).first() is None


def test_both_sides_are_facts_with_numbers_and_no_verdict():
    falling = [100.0 * (0.995 ** i) for i in range(260)]
    bars = bars_from(falling[:-1] + [falling[-2] * 0.95])
    m = market_analysis.move(bars)
    prof = market_analysis.profile(bars)
    bull, bear = market_analysis.sides(m, prof, True, lambda v: f"{v:.2f}", rsi=22.0)
    assert any("RSI(14) 为 22.0，低于 30" in x for x in bull)
    assert any("均线之下" in x for x in bear) and any("过去一年下跌" in x for x in bear)
    for line in bull + bear:
        assert any(ch.isdigit() for ch in line) or "均线" in line  # each is a fact, mostly with its number
        for word in ("建议", "应该买", "会涨", "会跌", "买入", "卖出"):
            assert word not in line


def test_the_analysis_card_shows_both_sides_and_each_step_the_bank_took(bank, prices):
    body = bank.chat("英伟达现在能买吗")
    card = next(c for m in body["messages"] for c in m.get("cards") or [] if c.get("type") == "market_analysis")
    steps = [s["step"] for s in card["trace"]]
    assert steps == ["理解问题", "行情核对", "技术面", "历史对照", "风控适合度", "合规检查"]
    by_step = {s["step"]: s for s in card["trace"]}
    assert by_step["理解问题"]["who"] == "内置规则"  # no model in the tests
    assert by_step["行情核对"]["ok"] and "雅虎财经 $149.30" in by_step["行情核对"]["result"]
    assert not by_step["风控适合度"]["ok"] and "风险等级" in by_step["风控适合度"]["result"]  # R4 against C3
    assert by_step["合规检查"]["ok"] and all(s["ms"] is None or s["ms"] >= 0 for s in card["trace"])
    parts = {p.get("title"): p for p in card["details_chart"]["parts"]}
    assert "看多的一面（事实）" in parts or "看空的一面（事实）" in parts
    assert [r["mark"] for r in parts["分析过程"]["rows"]].count("✗") == 1


def test_the_mini_program_shows_compact_analysis_without_duplicate_text(bank, prices):
    from app.channels import wechat
    from app.models import Message

    bank.chat("英伟达现在能买吗")
    with Session(bank.runtime.engine) as session:
        reply = session.exec(select(Message).where(Message.role == "assistant").order_by(Message.at.desc())).first()
        out = wechat.replies([reply], "zh", mini_program=True)
    assert not any(o["kind"] == "text" for o in out)
    [chart] = [o for o in out if o["kind"] == "chart"]
    assert "不构成投资建议" in chart["note"]
    assert any(p["type"] == "facts" for p in chart["parts"])


def test_alert_creates_one_separate_chat_and_opening_it_marks_only_that_notice_read(bank, prices):
    from app.models import Conversation, Message

    regular = bank.chat("我还有多少钱")["conversation_id"]
    bank.approve(bank.chat("英伟达跌到150提醒我")["plan"])
    notes = [n for n in bank.get("/api/notifications").json()["items"] if n["kind"] == "market"]
    assert notes and all(n["conversation_id"] for n in notes)
    chosen = notes[0]["conversation_id"]
    assert chosen != regular
    assert bank.get("/api/conversation").json()["conversation_id"] == regular
    listing = bank.get("/api/conversations").json()["items"]
    item = next(c for c in listing if c["id"] == chosen)
    assert item["via"] == "market_alert" and item["title"]
    opened = bank.get("/api/conversation", conversation_id=chosen).json()
    assert opened["conversation_id"] == chosen
    assert opened["messages"][0]["cards"][0]["type"] == "market_alert"
    assert market_alerts.scan(bank.runtime.engine) == 0
    with Session(bank.runtime.engine) as session:
        alerts = session.exec(select(Conversation).where(Conversation.kind == "market_alert")).all()
        assert len(alerts) == len(notes)
        assert all(len(session.exec(select(Message).where(Message.conversation_id == c.id)).all()) == 1 for c in alerts)
        for n in session.exec(select(Notification).where(Notification.kind == "market")):
            assert n.read == (n.conversation_id == chosen)
    reply = bank.post("/api/chat", {"message": "分析一下英伟达", "conversation_id": chosen, "lang": "zh"})
    assert reply.status_code == 200 and reply.json()["conversation_id"] == chosen
    assert any(c["type"] == "market_analysis" for m in reply.json()["messages"] for c in m.get("cards") or [])
    assert next(c for c in bank.get("/api/conversations").json()["items"] if c["id"] == chosen)["title"] == item["title"]


def test_stale_or_unchecked_quotes_never_create_alert_chats(bank, prices):
    from app.models import Conversation

    with Session(bank.runtime.engine) as session:
        q = session.get(MarketQuote, "NVDA")
        q.fetched_at = 0
        session.add(q)
        session.commit()
    bank.approve(bank.chat("英伟达跌到150提醒我")["plan"])
    with Session(bank.runtime.engine) as session:
        assert not session.exec(select(Conversation).where(Conversation.kind == "market_alert")).all()
    market.refresh(bank.runtime.engine, FakeMarket(), checks=50, series=0)
    with Session(bank.runtime.engine) as session:
        q = session.get(MarketQuote, "NVDA")
        q.checked = False
        session.add(q)
        session.commit()
    assert market_alerts.scan(bank.runtime.engine) == 0
    with Session(bank.runtime.engine) as session:
        assert not session.exec(select(Conversation).where(Conversation.kind == "market_alert")).all()
        assert session.exec(select(PriceAlert)).first().fired_at is None


def test_alert_chat_rolls_back_with_notification_and_uses_last_request_language(bank, prices):
    from app.models import Conversation, Message

    bank.chat("show my balance", lang="en")
    with Session(bank.runtime.engine) as session:
        from app.models import UserAccount
        user = session.exec(select(UserAccount)).first()
        note = Notification(user_id=user.id, key="test:atomic", at="2026-11-28T12:00:00+08:00", kind="market", title="提醒", title_en="Nvidia alert",
                            body="详情", body_en="Checked move", suggestion="分析一下英伟达", suggestion_en="Analyse Nvidia")
        assert market_alerts.add_once(session, note, "NVDA")
        session.flush()
        msg = session.exec(select(Message).where(Message.conversation_id == note.conversation_id)).one()
        assert msg.lang == "en" and msg.text == "Nvidia alert\n\nChecked move"
        session.rollback()
        assert not session.exec(select(Conversation).where(Conversation.kind == "market_alert")).all()
        assert not session.exec(select(Notification).where(Notification.key == "test:atomic")).all()


def test_opposite_direction_gets_its_own_chat_and_another_customer_cannot_read_it(bank, prices):
    from conftest import ORIGIN
    from fastapi.testclient import TestClient

    bank.approve(bank.chat("关注英伟达")["plan"])
    with Session(bank.runtime.engine) as session:
        q = session.get(MarketQuote, "NVDA")
        q.change_pct = 4.0
        session.add(q)
        session.commit()
    assert market_alerts.scan(bank.runtime.engine) == 1
    assert market_alerts.scan(bank.runtime.engine) == 0
    notes = [n for n in bank.get("/api/notifications").json()["items"] if n["kind"] == "market"]
    assert len(notes) == 2 and len({n["conversation_id"] for n in notes}) == 2
    outsider = TestClient(bank.client.app)
    assert outsider.post("/api/demo/start", json={}, headers=ORIGIN).status_code == 201
    assert not {n["conversation_id"] for n in notes} & {c["id"] for c in outsider.get("/api/conversations").json()["items"]}
    response = outsider.get("/api/conversation", params={"conversation_id": notes[0]["conversation_id"]}).json()
    assert response["conversation_id"] != notes[0]["conversation_id"] and not response["messages"]

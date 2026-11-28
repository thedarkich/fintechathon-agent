"""Risk scores remain honest; explicit simulated purchases and research are separate."""
import asyncio
from types import SimpleNamespace

import pytest
from sqlmodel import Session, select
from test_gold import GoldFeed
from test_stocks import FakeMarket, buy

from app import gold, market
from app.agent.investment_brief import Brief, interpret
from app.models import RiskProfile, UserAccount


@pytest.fixture
def prices(bank):
    market.refresh(bank.runtime.engine, FakeMarket(), checks=50, series=50)
    gold.refresh(bank.runtime.engine, GoldFeed())


def low_profile(bank):
    with Session(bank.runtime.engine) as session:
        p = session.exec(select(RiskProfile)).one()
        p.level = 1
        session.add(p)
        session.commit()


def test_visible_questionnaire_distinguishes_seeded_profile_and_scores_real_answers(bank):
    data = bank.get("/api/bank/risk-assessment", lang="en").json()
    assert data["source"] == "starter" and data["score"] is None and data["answers"] == []
    assert len(data["questions"]) == 5 and len(data["bands"]) == 5
    result = bank.post("/api/screens/plan", {"action": "risk_assessment", "args": {"answers": [1, 2, 3, 2, 3]}, "lang": "en"})
    assert result.status_code == 200, result.text
    plan = result.json()["plan"]
    assert plan["status"] == "awaiting_approval"
    assert bank.approve(plan).status_code == 200
    data = bank.get("/api/bank/risk-assessment", lang="en").json()
    assert (data["source"], data["score"], data["level"]) == ("questionnaire", 11, 3)
    assert data["answers"] == [1, 2, 3, 2, 3]


@pytest.mark.parametrize("words", ["买1股NVDA", "买100股纳指ETF", "在中联积存金买1克黄金", "买1000元稳盈债券"])
def test_practice_orders_keep_score_warnings_and_verification(bank, prices, words):
    low_profile(bank)
    assert bank.post("/api/bank/investment-practice", {"enabled": True}).json()["enabled"]
    # Choose a real shelf product rather than depend on its display-name spelling.
    if "稳盈" in words:
        product = next(p for p in bank.get("/api/bank/wealth").json()["products"]["items"] if p["risk_level"] > 1 and p["min_fen"] <= 100_000)
        plan = bank.post("/api/screens/plan", {"action": "wealth_subscribe", "args": {"product": product["code"], "amount_yuan": 1000}}).json()["plan"]
    elif "黄金" in words:
        plan = bank.post("/api/screens/plan", {"action": "gold_buy", "args": {"provider": "bank", "grams": 1}}).json()["plan"]
    else:
        plan = buy(bank, words)["plan"]
    assert plan["status"] == "awaiting_approval", plan
    assert plan["tier"] == "red"
    assert any(c["code"] == "PRACTICE_ONLY" for c in plan["checks"])
    assert bank.approve(plan).status_code != 200
    assert bank.verify(plan).json()["plan"]["status"] == "done"
    assert bank.get("/api/bank/risk-assessment").json()["level"] == 1


def test_practice_is_opt_in_and_disabling_restores_suitability(bank, prices):
    low_profile(bank)
    assert not bank.get("/api/bank/risk-assessment").json()["practice"]
    assert bank.post("/api/bank/investment-practice", {"enabled": True}).status_code == 200
    assert bank.post("/api/bank/investment-practice", {"enabled": False}).status_code == 200
    p = buy(bank, "买1股NVDA")["plan"]
    assert p["status"] == "failed"
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(RiskProfile)).one().level == 1
        assert not session.exec(select(UserAccount)).one().practice_investing


def test_hong_kong_practice_access_and_real_order_constraints(bank, prices):
    assert not next(r for r in bank.get("/api/market/watchlist").json()["items"] if r["symbol"] == "00700")["tradable"]
    bank.post("/api/bank/investment-practice", {"enabled": True})
    assert next(r for r in bank.get("/api/market/watchlist").json()["items"] if r["symbol"] == "00700")["tradable"]
    assert buy(bank, "买1股腾讯")["plan"]["status"] == "failed"  # still requires a whole lot
    assert buy(bank, "买100000股NVDA")["plan"]["status"] == "failed"  # cannot spend money not held


class BriefGateway:
    enabled = True
    def __init__(self, bad=False):
        self.bad = bad
        self.calls = []
    async def json_response(self, **kwargs):
        self.calls.append(kwargs)
        return Brief(takeaway="A rebound is not enough to establish an uptrend.",
                     reason="The price remains below its longer averages." if not self.bad else "Guaranteed returns of 100%.",
                     watch="Watch whether the recovery holds above the moving averages.", evidence=["trend"])


def test_model_interprets_supplied_evidence_without_private_account_data():
    gateway = BriefGateway()
    card = {"profile": {"above_ma20": False}, "fit": {"checks": [{"code": "RISK_LEVEL", "ok": False, "balance": 123456}]}}
    result = asyncio.run(interpret(SimpleNamespace(gateway=gateway, model="test-model"), card, "Analyse AMD", "en"))
    assert result["source"] == "ai" and result["evidence"] == ["trend"]
    assert "123456" not in gateway.calls[0]["user"] and "balance" not in gateway.calls[0]["user"]
    assert asyncio.run(interpret(SimpleNamespace(gateway=BriefGateway(True), model="test"), card, "Analyse AMD", "en")) is None


def test_chart_defaults_to_graph_and_account_checks_without_trace_wall(bank, prices):
    result = bank.chat("Analyse AMD", lang="en")
    card = next(c for m in result["messages"] for c in m["cards"] if c["type"] == "market_analysis")
    assert any(p["type"] == "line" for p in card["chart"]["parts"])
    assert any("Your account" in (p.get("title") or "") for p in card["chart"]["parts"])
    assert all(p.get("title") != "How the bank worked it out" for p in card["chart"]["parts"])
    assert any(p.get("title") == "How the bank worked it out" for p in card["details_chart"]["parts"])


@pytest.mark.parametrize("action,channel", [("fund_buy", "bank"), ("fund_buy", "broker"), ("invest_plan_create", "bank")])
def test_practice_also_covers_both_fund_channels_and_monthly_plans(bank, prices, action, channel):
    low_profile(bank)
    bank.post("/api/bank/investment-practice", {"enabled": True})
    args = {"symbol": "513100", "amount_yuan": 1000, "channel": channel}
    if action == "invest_plan_create":
        args["day"] = 10
    result = bank.post("/api/screens/plan", {"action": action, "args": args}).json()
    plan = result["plan"]
    if plan["status"] == "clarifying":
        value = plan["ask"]["options"][0]["value"]
        plan = bank.post(f"/api/plans/{plan['id']}/answer", {"value": value}).json()["plan"]
    assert plan["status"] == "awaiting_approval", plan
    assert any(c["code"] == "PRACTICE_ONLY" for c in plan["checks"])
    done = bank.verify(plan)
    assert done.status_code == 200 and done.json()["plan"]["status"] in ("done", "scheduled"), done.text


def test_chat_persists_a_short_interpretation_beside_unchanged_facts(bank, prices):
    from app.agent.planner import PlanOut, StepOut
    class Gateway(BriefGateway):
        async def json_response(self, **kwargs):
            if kwargs["schema"] is PlanOut:
                if kwargs.get("on_model"):
                    kwargs["on_model"]("test-model")
                return PlanOut(steps=[StepOut(id="s1", action="market_analysis", args={"symbol": "AMD"})])
            return await super().json_response(**kwargs)
    from datetime import date, timedelta

    from app.models import MarketSeries
    with Session(bank.runtime.engine) as session:
        row = session.get(MarketSeries, "AMD")
        start = date(2026, 5, 10)
        row.points = [[(start + timedelta(days=i)).isoformat(), 600 - i, 600 - i, 601 - i, 599 - i, 1000] for i in range(200)]
        session.add(row)
        session.commit()
    gateway = Gateway()
    bank.runtime.planner.gateway = gateway
    bank.runtime.planner.model = "test-model"
    bank.runtime.planner.fast_model = ""
    result = bank.chat("Analyse AMD", lang="en")
    card = next(c for m in result["messages"] for c in m["cards"] if c["type"] == "market_analysis")
    assert card["interpretation"]["source"] == "ai"
    assert len(gateway.calls) == 1
    assert card["items"][0]["price"] == 406.03
    reread = bank.get("/api/conversation", conversation_id=result["conversation_id"]).json()
    persisted = next(c for m in reread["messages"] for c in m["cards"] if c["type"] == "market_analysis")
    assert persisted["interpretation"] == card["interpretation"]
    assert len(gateway.calls) == 1  # reading the chat again must never pay for another interpretation


def test_model_failure_leaves_a_clear_factual_fallback(bank, prices):
    from app.agent.planner import PlanOut, StepOut
    class Unavailable:
        enabled = True
        async def json_response(self, **kwargs):
            if kwargs["schema"] is PlanOut:
                return PlanOut(steps=[StepOut(id="s1", action="market_analysis", args={"symbol": "AMD"})])
            raise RuntimeError("test provider unavailable")
    bank.runtime.planner.gateway = Unavailable()
    bank.runtime.planner.model = "test-model"
    bank.runtime.planner.fast_model = ""
    body = bank.chat("Analyse AMD", lang="en")
    card = next(c for m in body["messages"] for c in m["cards"] if c["type"] == "market_analysis")
    assert card["interpretation_status"] == "unavailable"
    assert any(p["type"] == "line" for p in card["chart"]["parts"])
    assert "AI interpretation unavailable" in str(card["chart"])

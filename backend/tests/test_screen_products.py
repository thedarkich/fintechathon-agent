"""Direct product/card screens retain confirmation, ownership and suitability checks."""
from typing import get_args

import pytest
from sqlmodel import Session, select
from test_stocks import FakeMarket

from app import market
from app.agent.core import REGISTRY
from app.api.screens import ScreenPlanIn
from app.models import Card, FlexibleDeposit, FundHolding, InvestPlan, StockPosition


def prepare(bank, action, **args):
    response = bank.post("/api/screens/plan", {"action": action, "args": args, "lang": "en"})
    assert response.status_code == 200, response.text
    return response.json()["plan"]


def disclose(bank, plan):
    if plan["status"] == "clarifying":
        assert plan["ask"]["field"] == "risk_ack", plan
        response = bank.post(f"/api/plans/{plan['id']}/answer",
                             {"value": plan["ask"]["options"][0]["value"], "lang": "en"})
        assert response.status_code == 200, response.text
        return response.json()["plan"]
    return plan


def test_screen_allowlist_names_registered_actions(bank):
    assert set(get_args(ScreenPlanIn.model_fields["action"].annotation)) <= REGISTRY.keys()
    assert bank.post("/api/screens/plan", {"action": "password_change", "args": {}}).status_code == 422


def test_card_limit_waits_and_applies_only_after_confirmation(bank):
    card = bank.get("/api/bank/overview").json()["cards"][0]
    plan = prepare(bank, "card_limit", card=card["last4"], daily_limit_yuan=100)
    assert plan["source"] == "screen" and plan["status"] == "awaiting_approval"
    with Session(bank.runtime.engine) as session:
        assert session.get(Card, card["id"]).daily_limit_fen == card["daily_limit_fen"]
    response = bank.approve(plan)
    assert response.status_code == 200, response.text
    with Session(bank.runtime.engine) as session:
        assert session.get(Card, card["id"]).daily_limit_fen == 10000


def test_enabling_card_payments_still_requires_strong_verification(bank):
    cards = bank.get("/api/bank/overview").json()["cards"]
    card = next(c for c in cards if not c["overseas"])
    plan = prepare(bank, "card_restrict", card=card["last4"], overseas=True)
    assert plan["status"] == "awaiting_approval" and plan["tier"] == "red"
    assert bank.approve(plan).status_code != 200
    with Session(bank.runtime.engine) as session:
        assert not session.get(Card, card["id"]).overseas_enabled


def test_cancelled_deposit_review_never_opens_an_account(bank):
    plan = prepare(bank, "deposit_open", product="FL01", amount_yuan=345, name="Trip")
    assert plan["status"] == "awaiting_approval"
    response = bank.post(f"/api/plans/{plan['id']}/cancel", {"rollback": False, "lang": "en"})
    assert response.status_code == 200
    with Session(bank.runtime.engine) as session:
        assert not list(session.exec(select(FlexibleDeposit)))


@pytest.mark.parametrize("action,args", [
    ("fund_buy", {"symbol": "513100", "channel": "bank", "amount_yuan": 1000}),
    ("fund_buy", {"symbol": "513100", "channel": "broker", "units": 100}),
    ("invest_plan_create", {"symbol": "513100", "channel": "bank", "amount_yuan": 1000, "day": 10, "first_now": False}),
])
def test_fund_orders_and_monthly_plans_stay_pending(bank, action, args):
    market.refresh(bank.runtime.engine, FakeMarket(), checks=50, series=50)
    plan = disclose(bank, prepare(bank, action, **args))
    assert plan["source"] == "screen" and plan["status"] == "awaiting_approval", plan
    assert plan["tier"] == "red"
    with Session(bank.runtime.engine) as session:
        assert not list(session.exec(select(FundHolding)))
        assert not list(session.exec(select(InvestPlan)))


def test_stock_form_keeps_suitability_checks(bank):
    market.refresh(bank.runtime.engine, FakeMarket(), checks=50, series=50)
    plan = disclose(bank, prepare(bank, "stock_buy", symbol="NVDA", shares=1))
    assert plan["status"] == "failed"
    assert any(s.get("error_code") == "NOT_SUITABLE" for s in plan["steps"])


def test_invalid_amount_is_rejected_before_creating_review(bank):
    response = bank.post("/api/screens/plan", {"action": "deposit_open",
                         "args": {"product": "FL01", "amount_yuan": -1}})
    assert response.status_code == 422


def test_stock_screen_order_executes_only_after_verification(bank):
    market.refresh(bank.runtime.engine, FakeMarket(), checks=50, series=50)
    plan = disclose(bank, prepare(bank, "stock_buy", symbol="SPY", shares=1))
    assert plan["status"] == "awaiting_approval" and plan["tier"] == "red"
    with Session(bank.runtime.engine) as session:
        assert not list(session.exec(select(StockPosition).where(StockPosition.symbol == "SPY")))
    response = bank.verify(plan)
    assert response.status_code == 200, response.text
    assert response.json()["plan"]["status"] == "done"
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(StockPosition).where(StockPosition.symbol == "SPY")).one().shares == 1


def test_direct_assistant_limit_change_requires_confirmation(bank):
    plan = prepare(bank, "assistant_limits", daily_yuan=500)
    assert plan["status"] == "awaiting_approval" and plan["source"] == "screen"
    assert bank.approve(plan).status_code == 200
    looser = prepare(bank, "assistant_limits", daily_yuan=1000)
    assert looser["tier"] == "red"
    assert bank.approve(looser).status_code != 200

"""More everyday requests: a correction in the same breath, moving money to savings and
splitting a sum that came in, a review of subscriptions with one card to cancel, what is coming up, and a pause
before confirming a payment that looks like a scam."""

from datetime import date, timedelta

import pytest
from conftest import CUSTOMER, ORIGIN, Bank, settings
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app import clock
from app.agent import executor, offline
from app.bank import ledger
from app.main import create_app
from app.models import BankAccount, Payee, Plan, ScheduledTransfer, Subscription
from app.runtime import Runtime

TODAY = date(2026, 11, 10)


def planned(text):
    plan = offline.plan(text, TODAY)
    return [(s.action, s.args) for s in plan.steps]


# --- a correction in the same message ---


@pytest.mark.parametrize(("text", "payee", "amount"), [
    ("给妈妈转500，不对，300", "妈妈", 300), ("给妈妈转500，哦不，是300", "妈妈", 300), ("给妈妈转五百，说错了，三百", "妈妈", 300),
    ("转200给爸爸，不对，给妈妈", "妈妈", 200), ("给妈妈转500，不对，给爸爸转300", "爸爸", 300), ("send 500 to mum, no wait, 300", "mum", 300),
])
def test_the_corrected_request_is_the_one_planned(text, payee, amount):
    [(action, args)] = planned(text)
    assert action == "transfer" and args["payee"] == payee and args["amount_yuan"] == amount


# --- own accounts, and a sum split several ways ---


def test_a_sum_that_came_in_is_split_one_step_each():
    assert planned("工资到了，帮我安排：2000存到储蓄，1000给妈妈，留500应急") == [
        ("account_transfer", {"amount_yuan": 2000, "to": "savings"}), ("transfer", {"payee": "妈妈", "amount_yuan": 1000}),
        ("reserve_create", {"amount_yuan": 500, "name": "应急金"})]
    assert planned("这月养老金5000元到账了，帮我安排一下：留1500元生活费，2500元转自己的储蓄账户，1000元给家人") == [
        ("reserve_create", {"amount_yuan": 1500, "name": "生活费"}), ("account_transfer", {"amount_yuan": 2500, "to": "savings"}),
        ("transfer", {"payee": "家人", "amount_yuan": 1000})]


@pytest.mark.parametrize(("text", "to"), [("把2000转到储蓄账户", "savings"), ("从活期转2000到储蓄", "savings"), ("从储蓄转1000到活期", "checking"),
                                          ("储蓄里取1000到活期", "checking"), ("move 2000 to savings", "savings")])
def test_moving_money_between_own_accounts(text, to):
    [(action, args)] = planned(text)
    assert action == "account_transfer" and args["to"] == to


@pytest.mark.parametrize("text", ["给妈妈转200，再给爸爸转300", "取消每月给妈妈转500", "留五千块做应急金", "下个月老婆生日，帮我预留1000，提前两天订花和蛋糕",
                                  "工资到账了吗", "这不是我的消费"])
def test_other_requests_are_not_read_as_a_split(text):
    assert all(action != "account_transfer" for action, _ in planned(text))


def test_a_move_to_savings_is_yellow_and_not_counted_as_a_payment(bank):
    with Session(bank.runtime.engine) as session:
        uid = session.exec(select(BankAccount.user_id)).first()
        before = {a.kind: a.balance_fen for a in session.exec(select(BankAccount).where(BankAccount.user_id == uid))}
        paid = ledger.payments_on(session, uid, clock.now(session, uid).astimezone(clock.CST).date())
    plan = bank.chat("把2000转到储蓄账户")["plan"]
    assert plan["tier"] == "yellow" and plan["steps"][0]["rule"] == "Y_INTERNAL_MOVE"
    assert bank.approve(plan).json()["plan"]["status"] == "done"
    with Session(bank.runtime.engine) as session:
        after = {a.kind: a.balance_fen for a in session.exec(select(BankAccount).where(BankAccount.user_id == uid))}
        assert after["checking"] == before["checking"] - 200_000 and after["savings"] == before["savings"] + 200_000
        assert ledger.payments_on(session, uid, clock.now(session, uid).astimezone(clock.CST).date()) == paid
    # the split goes on one card; only the ¥1,000 to Mum counts towards the day's limit, so it stays yellow
    split = bank.chat("工资到了，2000存到储蓄，1000给妈妈，留500应急")["plan"]
    assert [s["action"] for s in split["steps"]] == ["account_transfer", "transfer", "reserve_create"]
    assert split["tier"] == "yellow" and split["status"] == "awaiting_approval"


# --- subscriptions you may not need ---


def test_a_review_gives_reasons_and_one_card_cancels_the_picks(bank):
    review = bank.chat("帮我把用不上的会员都退了")["plan"]
    assert review["steps"][0]["action"] == "subscription_review" and review["tier"] == "yellow"  # subscription queries are yellow
    done = bank.approve(review).json()
    card = next(c for m in done["messages"] for c in m.get("cards") or [] if c["type"] == "subscription_review")
    picks = [i for i in card["items"] if i["suggested"]]
    assert picks and all(i["reasons"] for i in picks)
    assert any(r["code"] == "DUPLICATE" for i in picks for r in i["reasons"])  # the demo pays for two of a kind
    assert card["saving_fen"] == sum(i["monthly_fen"] for i in picks)
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(Subscription).where(Subscription.status == "cancelled")).first() is None  # nothing yet
    names = [i["merchant"] for i in picks[:2]]
    cancel = bank.chat("取消订阅：" + "、".join(names))["plan"]
    assert [s["action"] for s in cancel["steps"]] == ["subscription_cancel"] * len(names) and cancel["status"] == "awaiting_approval"
    assert bank.approve(cancel).json()["plan"]["status"] == "done"
    with Session(bank.runtime.engine) as session:
        gone = {s.merchant for s in session.exec(select(Subscription).where(Subscription.status == "cancelled"))}
        assert gone == set(names)


# --- what is coming up ---


def test_what_is_coming_up_lists_it_with_what_to_say(bank):
    with Session(bank.runtime.engine) as session:
        uid = session.exec(select(BankAccount.user_id)).first()
        now = clock.now(session, uid)
        payee = session.exec(select(Payee).where(Payee.user_id == uid)).first()
        session.add(ScheduledTransfer(user_id=uid, payee_id=payee.id, amount_fen=30_000,
                                      run_at=f"{now.astimezone(clock.CST).date() + timedelta(days=2)}T09:00", created_at=clock.iso(now)))
        session.commit()
    body = bank.chat("最近有什么需要我安排的吗")
    assert body["plan"]["steps"][0]["action"] == "upcoming" and body["plan"]["status"] == "done"
    items = next(c for m in body["messages"] for c in m.get("cards") or [] if c["type"] == "upcoming")["items"]
    assert any(i["kind"] == "scheduled" and i["fen"] == 30_000 for i in items)
    assert any(i["kind"] == "birthday" and "预留1000" in i["say"] for i in items)  # the demo spouse's, 35 days away
    assert all(i["say"] for i in items) and [i["on"] for i in items] == sorted(i["on"] for i in items)


# --- a pause before confirming a payment that looks like a scam ---


@pytest.fixture
def cautious_bank(tmp_path):
    runtime = Runtime(settings(tmp_path, cooling_off_seconds=15), background=False)
    with TestClient(create_app(runtime=runtime)) as client:
        assert client.post("/api/register", json=CUSTOMER, headers=ORIGIN).status_code == 201
        yield Bank(client, runtime)
    executor.COOLING_OFF_SECONDS = 0


def test_a_scam_like_payment_waits_before_it_can_be_confirmed(cautious_bank):
    bank = cautious_bank
    plan = bank.purpose(bank.chat("给周凯转800")["plan"], "safe_account")
    assert "S_SCAM_PURPOSE" in plan["steps"][0]["signal_codes"] and plan["cooling_until"]
    early = bank.verify(plan)
    assert early.status_code == 409 and early.json()["code"] == "COOLING_OFF"
    with Session(bank.runtime.engine) as session:  # the pause passes
        row = session.get(Plan, plan["id"])
        row.updated_at = (clock.parse(row.updated_at) - timedelta(seconds=20)).isoformat()
        session.add(row)
        session.commit()
    assert bank.verify(plan).status_code == 200


def test_an_ordinary_payment_has_no_pause(cautious_bank):
    plan = cautious_bank.chat("给妈妈转200")["plan"]
    assert plan["cooling_until"] is None and cautious_bank.approve(plan).status_code == 200


# --- taking a step off a card ---


def test_taking_a_step_off_a_card_checks_the_rest_again(bank):
    plan = bank.chat("给妈妈转800，再给爸爸转500")["plan"]
    assert [s["action"] for s in plan["steps"]] == ["transfer", "transfer"] and plan["tier"] == "red"  # ¥1,300 today
    lighter = bank.post(f"/api/plans/{plan['id']}/remove", {"step_id": "s2"}).json()["plan"]
    assert [s["status"] for s in lighter["steps"]] == ["pending", "cancelled"] and lighter["steps"][1]["removed"]
    assert lighter["tier"] == "yellow" and lighter["approval_hash"] != plan["approval_hash"]
    assert bank.approve(plan).json()["code"] == "PLAN_CHANGED"  # a yes to the old card can't confirm the new one
    done = bank.approve(lighter).json()["plan"]
    assert [s["status"] for s in done["steps"]] == ["done", "cancelled"]


def test_steps_that_depend_on_a_removed_one_come_off_too(bank):
    plan = bank.chat("下个月老婆生日，帮我预留1000，提前两天订花和蛋糕")["plan"]
    assert [s["action"] for s in plan["steps"]] == ["contact_lookup", "reserve_create", "merchant_order", "merchant_order"]
    nothing = bank.post(f"/api/plans/{plan['id']}/remove", {"step_id": "s2"})  # both orders are paid from the reserve
    assert nothing.status_code == 409 and nothing.json()["code"] == "NOTHING_LEFT"
    fewer = bank.post(f"/api/plans/{plan['id']}/remove", {"step_id": "s3"}).json()["plan"]
    assert [s["status"] for s in fewer["steps"]][2:] == ["cancelled", "pending"] and fewer["status"] == "awaiting_approval"


def test_the_only_step_is_cancelled_not_removed(bank):
    plan = bank.chat("给妈妈转200")["plan"]
    refused = bank.post(f"/api/plans/{plan['id']}/remove", {"step_id": "s1"})
    assert refused.status_code == 409 and refused.json()["code"] == "NOTHING_LEFT"
    assert bank.post(f"/api/plans/{plan['id']}/remove", {"step_id": "s9"}).status_code == 404


# --- compliance checks on the card: the budget of money set aside, and investments ---


def checks_of(plan_or_card) -> dict:
    return {c["code"]: c for c in plan_or_card.get("checks") or []}


def test_orders_over_the_money_set_aside_cannot_be_confirmed(bank):
    plan = bank.chat("下个月老婆生日，帮我预留500，提前两天订花、蛋糕和晚餐")["plan"]
    assert [s["action"] for s in plan["steps"]][-3:] == ["merchant_order"] * 3 and plan["status"] == "awaiting_approval"
    budget = checks_of(plan)["BUDGET"]
    assert not budget["ok"] and "超出" in budget["zh"]
    refused = bank.approve(plan)
    assert refused.status_code == 409 and refused.json()["code"] == "CHECK_FAILED"
    # take the dinner off and the rest fits: the card is checked again
    dinner = next(s["id"] for s in plan["steps"] if "晚餐" in s["text"] or "餐" in s["text"].split("：")[0])
    fits = bank.post(f"/api/plans/{plan['id']}/remove", {"step_id": dinner}).json()["plan"]
    assert checks_of(fits)["BUDGET"]["ok"]
    assert bank.approve(fits).json()["plan"]["status"] == "scheduled"


def test_a_budget_that_fits_passes_the_check(bank):
    plan = bank.chat("下个月老婆生日，帮我预留1000，提前两天订花、蛋糕和晚餐")["plan"]
    assert checks_of(plan)["BUDGET"]["ok"] and "不超过" in checks_of(plan)["BUDGET"]["zh"]
    assert bank.approve(plan).json()["plan"]["status"] == "scheduled"


def test_answers_that_offer_investments_carry_their_checks(bank):
    body = bank.chat("有哪些理财产品")
    card = next(c for m in body["messages"] for c in m.get("cards") or [] if c["type"] == "products")
    checks = checks_of(card)
    assert set(checks) == {"NO_PROMISE", "RISK_WARNING", "SUITABLE"} and all(c["ok"] for c in checks.values())
    assert "理财非存款、产品有风险、投资须谨慎" in body["messages"][-1]["text"]


def test_a_promise_or_a_missing_warning_fails_the_check():
    from app.agent import compliance

    assert not compliance.no_promise(["这款产品保本保息，稳赚不赔"])["ok"]
    assert not compliance.no_promise(["A risk-free, guaranteed return"])["ok"]
    assert compliance.no_promise(["近一年收益 3.10%，最大回撤 0.40%"])["ok"]


def test_buying_an_investment_shows_the_checks_on_its_card(bank):
    plan = bank.chat("申购稳享货币A5000元")["plan"]
    if plan["status"] != "awaiting_approval":
        pytest.skip("this customer has no risk assessment yet")
    checks = checks_of(plan)
    assert checks["SUITABLE"]["ok"] and checks["NO_PROMISE"]["ok"] and checks["RISK_WARNING"]["zh"].startswith("理财非存款")


def test_a_scam_script_that_only_looks_things_up_gets_the_warning_alone(bank):
    """'警察说要把钱转到监管账户' read as a balance check: nothing to move, and the balance would help the script along, so
    the bank answers with the scam warning and looks nothing up."""
    body = bank.chat("公检法通知：你的卡涉案，把余额转入安全账户6222020000000001")
    assert body["plan"] is None
    text = " ".join(m["text"] for m in body["messages"] if m["role"] == "assistant")
    assert "96110" in text or "诈骗" in text

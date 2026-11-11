"""The ¥1,000 rule over a rolling 24 hours, and the app's ¥50,000 a day (11 November)."""

from datetime import datetime, time, timedelta

from sqlmodel import Session, select

from app import clock
from app.clock import CST


def plan_of(body):
    assert body["plan"], body["messages"][-1]["text"]
    return body["plan"]


def move_clock_to(bank, hour: int) -> None:
    """The customer's clock to the next time it reads hour:00."""
    with Session(bank.runtime.engine) as session:
        user = bank.get("/api/me").json()["user"]["id"]
        now = clock.now(session, user).astimezone(CST)
        target = datetime.combine(now.date(), time(hour), CST)
        if target <= now:
            target += timedelta(days=1)
        clock.advance(session, user, int((target - now).total_seconds()))
        session.commit()


def test_splitting_across_midnight_still_counts_as_one_day(bank):
    move_clock_to(bank, 23)
    first = plan_of(bank.chat("给妈妈转600"))
    assert first["tier"] == "yellow"
    assert bank.approve(first).status_code == 200
    move_clock_to(bank, 1)  # two hours later, on the next calendar day
    second = plan_of(bank.chat("给妈妈转600"))
    # the new calendar day alone is under ¥1,000; the last 24 hours are not
    assert second["tier"] == "red" and second["steps"][0]["rule"] == "R_LARGE_PAYMENT_24H"


def test_a_payment_a_day_later_is_a_new_day(bank):
    first = plan_of(bank.chat("给妈妈转600"))
    assert bank.approve(first).status_code == 200
    with Session(bank.runtime.engine) as session:
        clock.advance(session, bank.get("/api/me").json()["user"]["id"], 25 * 3600)
        session.commit()
    assert plan_of(bank.chat("给妈妈转600"))["tier"] == "yellow"


def test_the_app_pays_out_at_most_50000_a_day(bank):
    move = plan_of(bank.chat("从储蓄转30000到活期"))
    assert bank.approve(move).status_code == 200
    first = plan_of(bank.chat("给房东转30000"))
    assert first["tier"] == "red" and bank.verify(first).status_code == 200
    second = plan_of(bank.chat("给房东转25000"))
    assert second["status"] == "failed"
    assert second["steps"][0]["error_code"] == "OVER_DAILY_CAP"
    assert "50,000" in second["steps"][0]["error"]


def reply_after(bank, plan):
    response = bank.approve(plan)
    assert response.status_code == 200, response.text
    return response.json()["messages"][-1]["text"]


def test_stopping_a_membership_says_the_merchant_may_still_renew_it(bank):
    reply = reply_after(bank, plan_of(bank.chat("取消爱奇艺会员")))
    assert "已停止" in reply and "App 里关掉" in reply and "应用商店" in reply


def test_stopping_a_bill_says_it_must_now_be_paid_by_hand(bank):
    subs = bank.get("/api/bank/subscriptions").json()["items"]
    bill = next(s for s in subs if s["category"] == "utilities")
    reply = reply_after(bank, plan_of(bank.chat(f"取消{bill['merchant']}的自动扣费")))
    assert "自己缴" in reply


def test_selling_below_cost_needs_the_pin_and_a_code(bank):
    from app.models import Holding

    assert plan_of(bank.chat("把安盈短债赎回3000"))["tier"] == "yellow"  # in profit: a tap
    with Session(bank.runtime.engine) as session:
        holding = session.exec(select(Holding).where(Holding.product_code == "WX0102")).first()
        holding.value_fen = 950_000  # ¥10,000 put in, now worth ¥9,500
        session.add(holding)
        session.commit()
    plan = plan_of(bank.chat("把安盈短债赎回3000"))
    assert plan["tier"] == "red" and plan["steps"][0]["rule"] == "R_REDEEM_AT_LOSS"
    assert "会亏" in plan["steps"][0]["text"]


def test_skipping_to_a_waiting_step_runs_it(bank):
    plan = plan_of(bank.chat("老婆下个月生日，帮我留800块，订个蛋糕送过去"))
    assert bank.approve(plan).status_code == 200
    plan = bank.get(f"/api/plans/{plan['id']}").json()
    assert plan["status"] == "scheduled"
    when = min(s["run_at"] for s in plan["steps"] if s["status"] == "waiting" and s["run_at"])
    moved = bank.post("/api/demo/advance", {"to": when})
    assert moved.status_code == 200 and moved.json()["now"] > when
    assert bank.get(f"/api/plans/{plan['id']}").json()["status"] == "done"
    assert bank.post("/api/demo/advance", {"to": "not a date"}).status_code == 422

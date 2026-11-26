"""Planning the month and saving for a goal (app/agent/actions/budget.py), 'can I afford it', and why spending rose.
Every figure is computed by code; each plan is confirmed once, like any other move between the customer's accounts."""

from conftest import Bank
from sqlmodel import Session, select

from app.models import BankAccount, Notification, Plan, SavingsPlan


def plan_of(body):
    assert body["plan"], body["messages"][-1]["text"]
    return body["plan"]


def resolved(bank: Bank, plan: dict, n: int = 0) -> dict:
    with Session(bank.runtime.engine) as session:
        return session.get(Plan, plan["id"]).steps[n]["resolved"]


def accounts(bank: Bank) -> dict:
    with Session(bank.runtime.engine) as session:
        return {(a.kind, a.name): a.balance_fen for a in session.exec(select(BankAccount).where(BankAccount.status == "open"))}


def test_a_savings_goal_works_out_the_monthly_amount_and_saves_after_each_payday(bank):
    plan = plan_of(bank.chat("我想明年6月去日本旅游，要存2万，帮我做个存钱计划"))
    assert plan["steps"][0]["action"] == "savings_goal" and plan["status"] == "awaiting_approval" and plan["tier"] == "yellow"
    r = resolved(bank, plan)
    assert r["name"] == "日本旅行" and r["target_fen"] == 2_000_000 and r["by"] == "2027-06-30"
    assert r["monthly_fen"] * r["months"] >= r["target_fen"] and r["monthly_fen"] % 10_000 == 0  # round hundreds, enough in time
    assert bank.approve(plan).status_code == 200
    with Session(bank.runtime.engine) as session:
        goal = session.exec(select(SavingsPlan)).one()
        assert goal.status == "active" and goal.monthly_fen == r["monthly_fen"]
    bank.post("/api/demo/advance", {"days": 40})  # past the next payday and the day after it
    with Session(bank.runtime.engine) as session:
        pot = session.get(BankAccount, goal.reserve_id)
        assert pot.balance_fen == r["monthly_fen"]
        told = session.exec(select(Notification).where(Notification.key.startswith(f"savings:{goal.id}:"))).all()
        assert told and "日本旅行" in told[0].title


def test_releasing_the_goal_money_ends_its_plan(bank):
    plan = plan_of(bank.chat("我想明年6月去日本旅游，要存2万，帮我做个存钱计划"))
    assert bank.approve(plan).status_code == 200
    release = plan_of(bank.chat("把日本旅行的预留资金退回"))
    assert release["steps"][0]["action"] == "reserve_release", release
    assert bank.approve(release).status_code == 200
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(SavingsPlan)).one().status == "cancelled"


def test_a_request_of_its_own_after_a_question_is_not_read_as_the_answer(bank):
    asked = bank.chat("转钱")
    assert asked["plan"] is None  # '转给谁？'
    plan = plan_of(bank.chat("我想明年6月去日本旅游，要存2万，帮我做个存钱计划"))
    assert plan["steps"][0]["action"] == "savings_goal"
    # a short answer still joins the question it asked ('给妈妈转' → '转多少？' → '200')
    assert bank.chat("给妈妈转")["plan"]["status"] == "clarifying"  # 转多少？
    joined = plan_of(bank.chat("200"))
    assert joined["steps"][0]["action"] == "transfer" and resolved(bank, joined)["fen"] == 20_000


def test_the_month_plan_splits_the_salary_and_adds_up(bank):
    plan = plan_of(bank.chat("我刚发了8000工资，帮我安排一下这个月的钱，月底我还要去上海"))
    assert plan["steps"][0]["action"] == "month_budget" and plan["tier"] == "yellow"
    r = resolved(bank, plan)
    assert r["income_fen"] == 800_000 and r["trip"] == "上海"
    assert r["fixed_fen"] + r["trip_fen"] + r["save_fen"] + r["free_fen"] == r["income_fen"]
    assert r["trip_suggested"] and r["save_suggested"] and r["save_fen"] == 160_000  # 20% of 8000, said on the card
    before = accounts(bank)
    assert bank.approve(plan).status_code == 200
    after = accounts(bank)
    savings = next(k for k in after if k[0] == "savings")
    assert after[savings] - before[savings] == r["save_fen"]
    assert after[("reserve", "上海旅行")] == r["trip_fen"]


def test_the_month_plan_uses_the_amounts_the_customer_says(bank):
    plan = plan_of(bank.chat("这个月工资怎么安排，存3000，去成都玩预算2000"))
    r = resolved(bank, plan)
    assert (r["save_fen"], r["trip_fen"], r["trip"]) == (300_000, 200_000, "成都")
    assert not r["save_suggested"] and not r["trip_suggested"]


def test_an_explicit_split_after_a_colon_is_still_a_split(bank):
    plan = plan_of(bank.chat("工资到了：2000存到储蓄，1000给妈妈"))
    assert [s["action"] for s in plan["steps"]] == ["account_transfer", "transfer"]


def test_can_i_afford_it_answers_yes_tight_or_not_yet(bank):
    yes = bank.chat("下个月我能买一台5000块的电脑吗")
    assert plan_of(yes)["steps"][0]["action"] == "safe_to_spend"
    assert yes["messages"][-1]["text"].startswith(("买得起", "能买，但比较紧"))
    no = bank.chat("我能买得起一辆30万的车吗")
    assert no["messages"][-1]["text"].startswith("不够")


def test_why_spending_rose_names_the_categories(bank):
    body = bank.chat("为什么我这个月花了这么多")
    assert plan_of(body)["steps"][0]["action"] == "report"
    text = body["messages"][-1]["text"]
    assert "比上期同期多" in text and "增加最多：购物 +¥" in text  # the seeded month: shopping rose
    # nothing to explain when spending went down (which seeded month fell depends on today's date, so the wording is
    # checked on a month that fell)
    from types import SimpleNamespace

    from app.agent.actions.queries import report_reply

    ctx = SimpleNamespace(lang="zh", t=lambda zh, en: zh)
    fell = report_reply(ctx, {"period": "month"}, {
        "start": "2026-09-01", "complete": True, "spend_fen": 900_000, "previous_spend_fen": 1_000_000,
        "income_fen": 1_600_000, "net_fen": 700_000, "largest": [],
        "categories": [{"category": "shopping", "fen": 300_000, "share": 0.33}],
        "changes": [{"category": "shopping", "fen": 300_000, "previous_fen": 200_000}]})
    assert "比上期少" in fell and "增加最多" not in fell


def test_the_card_can_be_changed_by_saying_so(bank):
    plan = plan_of(bank.chat("我刚发了8000工资，帮我安排一下这个月的钱，月底我还要去上海"))
    changed = plan_of(bank.chat("存款改成2000"))
    assert changed["steps"][0]["action"] == "month_budget" and changed["id"] != plan["id"]
    r = resolved(bank, changed)
    assert r["save_fen"] == 200_000 and not r["save_suggested"] and r["income_fen"] == 800_000 and r["trip"] == "上海"
    trip = resolved(bank, plan_of(bank.chat("旅行预算3000")))
    assert trip["trip_fen"] == 300_000 and trip["save_fen"] == 200_000
    goal = plan_of(bank.chat("我想明年6月去日本旅游，要存2万，帮我做个存钱计划"))
    later = resolved(bank, plan_of(bank.chat("改到明年12月")))
    assert later["by"] == "2027-12-31" and later["target_fen"] == 2_000_000
    more = resolved(bank, plan_of(bank.chat("目标改成3万")))
    assert more["target_fen"] == 3_000_000 and goal["id"]

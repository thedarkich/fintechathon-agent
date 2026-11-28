"""Smart Savings (Foxy Smart Savings PRD V1.0): the two deposits' arithmetic, settlement on the bank's clock, and the five
conversations A–E, with what must never post. Worked examples are the PRD's own numbers."""

from datetime import date, datetime, time, timedelta

from conftest import ORIGIN, Bank
from fastapi.testclient import TestClient
from sqlmodel import Session, func, select

from app import clock, deposits
from app.bank import ledger
from app.clock import CST
from app.models import (
    BankAccount,
    DepositContract,
    DepositPosting,
    FlexibleDeposit,
    Txn,
    UserAccount,
)


def texts(body):
    return "\n".join(m.get("text") or "" for m in body["messages"])


def card_of(body, kind):
    return next((c for m in body["messages"] for c in m.get("cards") or [] if c.get("type") == kind), None)


def options_of(body):
    return [o["value"] for m in body["messages"] for c in m.get("cards") or [] for o in c.get("options") or []]


def txn_count(bank) -> int:
    with Session(bank.runtime.engine) as session:
        return session.exec(select(func.count()).select_from(Txn)).one()


def checking_fen(bank) -> int:
    with Session(bank.runtime.engine) as session:
        return ledger.checking(session, session.exec(select(UserAccount)).first().id).balance_fen


def answer(bank, body, value):
    response = bank.post(f"/api/plans/{body['plan']['id']}/answer", {"value": value})
    assert response.status_code == 200, response.text
    return response.json()


# --- AC01, AC02: the arithmetic, exactly as the PRD's examples ---


def test_the_prd_s_worked_numbers():
    assert deposits.fixed_interest(1_000_000, 500) == 50_000  # RMB 10,000 → RMB 500, pays RMB 10,500
    assert deposits.maturity(date(2028, 2, 29)) == date(2029, 2, 28)  # no anniversary: the month's last day
    assert deposits.maturity(date(2026, 11, 27)) == date(2027, 11, 27)
    assert deposits.month_interest([1_000_000] * 30, 30) == 1_000  # an unchanged RMB 10,000 for a month: RMB 10
    assert deposits.month_interest([1_000_000] * 15 + [500_000] * 15, 30) == 750  # AC02: RMB 7.50
    for days in (28, 29, 31):
        assert deposits.month_interest([1_000_000] * days, days) == 1_000
    assert deposits.month_interest([1_000_000], 31) == 32  # opened on the month's last day: one day's share, half up
    laptop = deposits.projection(200_000, 100_000, 6)
    assert [r["interest_fen"] for r in laptop["rows"]] == [300, 400, 501, 601, 702, 803]
    assert (laptop["principal_fen"], laptop["balance_fen"]) == (800_000, 803_307)


def at(day: date, hour: int = 12) -> datetime:
    return datetime.combine(day, time(hour), CST)


def flexible(session, user_id: str, opened: date, fen: int) -> FlexibleDeposit:
    checking = ledger.checking(session, user_id)
    account = BankAccount(user_id=user_id, kind="flexible", name="灵活存款·测试", name_en="Flexible · test", number="FL-T",
                          created_at=clock.iso(at(opened)))
    session.add(account)
    session.flush()
    ledger.move(session, checking, account, fen, when=at(opened, 9))
    row = FlexibleDeposit(user_id=user_id, product_code="FL01", terms_version=deposits.FL01.version, account_id=account.id,
                          name="测试", opened_on=opened.isoformat())
    session.add(row)
    session.flush()
    return row


def test_a_month_of_closing_balances_pays_its_share_once_and_after_the_month(bank):
    with Session(bank.runtime.engine) as session:
        user_id = session.exec(select(UserAccount)).first().id
        row = flexible(session, user_id, date(2026, 6, 1), 1_000_000)
        account = session.get(BankAccount, row.account_id)
        ledger.move(session, account, ledger.checking(session, user_id), 500_000, when=at(date(2026, 6, 16), 10))  # half out on the 16th
        deposits.settle(session, user_id, date(2026, 7, 1))
        posting = session.exec(select(DepositPosting).where(DepositPosting.holding_id == row.id)).one()
        assert (posting.business_date, posting.amount_fen) == ("2026-06-30", 750)  # 15 days at 10,000, 15 at 5,000
        assert account.balance_fen == 500_750
        credit = session.get(Txn, posting.txn_id)
        assert credit.at.startswith("2026-07-01")  # after the month closes: it earns from July
        deposits.settle(session, user_id, date(2026, 7, 1))  # a repeated close
        deposits.settle(session, user_id, date(2026, 7, 2))
        assert len(session.exec(select(DepositPosting).where(DepositPosting.holding_id == row.id)).all()) == 1
        # catch-up after downtime: August and September close in order, July's interest included in August's balance
        deposits.settle(session, user_id, date(2026, 10, 1))
        rows = session.exec(select(DepositPosting).where(DepositPosting.holding_id == row.id).order_by(DepositPosting.business_date)).all()
        assert [r.business_date for r in rows] == ["2026-06-30", "2026-07-31", "2026-08-31", "2026-09-30"]
        assert rows[1].amount_fen == 501  # 5,007.50 for all of July → 5.0075 → 5.01 (half up)


def test_a_full_withdrawal_keeps_what_was_earned(bank):
    with Session(bank.runtime.engine) as session:
        user_id = session.exec(select(UserAccount)).first().id
        row = flexible(session, user_id, date(2026, 9, 1), 1_000_000)
        account = session.get(BankAccount, row.account_id)
        ledger.move(session, account, ledger.checking(session, user_id), 1_000_000, when=at(date(2026, 9, 11), 10))  # all out on the 11th
        deposits.settle(session, user_id, date(2026, 10, 1))
        posting = session.exec(select(DepositPosting).where(DepositPosting.holding_id == row.id)).one()
        assert posting.amount_fen == 333  # 10 days at 10,000 of 30: 3.33
        assert account.balance_fen == 333


def test_a_fixed_deposit_pays_its_year_once_at_maturity_even_after_repricing(bank, monkeypatch):
    before = checking_fen(bank)
    plan = bank.chat("存1万定期")["plan"]
    assert plan["tier"] == "red" and "2027" in plan["steps"][0]["text"] and "¥500.00" in plan["steps"][0]["text"]
    assert bank.verify(plan).status_code == 200
    assert checking_fen(bank) == before - 1_000_000
    assert "到期前不能支取" in texts(bank.chat("把定期取出来"))  # AC01: no withdrawal before maturity
    # the bank reprices: new contracts only; this one keeps the 5.00% it opened on
    monkeypatch.setitem(deposits.CATALOGUE, "FD01", deposits.Product("FD01", "FD01-2027-01", "fixed", deposits.FD01.name,
                                                                    deposits.FD01.rate, annual_bp=300, months=12))
    for _ in range(6):
        assert bank.post("/api/demo/advance", {"days": 60}).status_code == 200
    assert bank.post("/api/demo/advance", {"days": 10}).status_code == 200  # past the anniversary
    with Session(bank.runtime.engine) as session:
        contract = session.exec(select(DepositContract)).one()
        assert contract.status == "matured" and contract.annual_bp == 500
        postings = session.exec(select(DepositPosting).where(DepositPosting.holding_id == contract.id)).all()
        assert len(postings) == 1 and postings[0].amount_fen == 1_050_000
        assert deposits.settle(session, contract.user_id, date(2028, 1, 1))["matured"] == 0  # a retry pays nothing
    with Session(bank.runtime.engine) as session:
        interest = session.exec(select(Txn).where(Txn.kind == "interest", Txn.memo == "定期存款到期利息")).all()
        assert [t.amount_fen for t in interest] == [50_000]


def test_contracts_are_independent_and_keep_their_own_rate(bank):
    assert bank.verify(bank.chat("存1万定期")["plan"]).status_code == 200
    assert bank.verify(bank.chat("存5000定期")["plan"]).status_code == 200
    with Session(bank.runtime.engine) as session:
        rows = session.exec(select(DepositContract).order_by(DepositContract.principal_fen)).all()
        assert [(r.principal_fen, r.interest_fen) for r in rows] == [(500_000, 25_000), (1_000_000, 50_000)]
        assert len({r.account_id for r in rows}) == 2


# --- AC03: the five conversations ---


def test_a_spare_cash_shows_both_deposits_and_opens_nothing(bank):
    count = txn_count(bank)
    for text in ("我有点闲钱想吃利息", "I have spare cash and want to earn interest", "定期存款利率多少"):
        body = bank.chat(text)
        card = card_of(body, "savings_products")
        assert card and [p["code"] for p in card["products"]] == ["FD01", "FL01"], text
    assert "月利率 0.10%" in texts(bank.chat("存款利率多少")) and "年利率 5.00%" in texts(bank.chat("存款利率多少"))
    assert txn_count(bank) == count


def test_b_the_laptop_goal_is_worked_out_from_the_account_with_the_prd_s_numbers_and_posts_nothing(bank):
    count = txn_count(bank)
    body = bank.chat("想6个月后买一台8000的电脑，现在有2000，帮我算一下")  # asking for it is the permission: no question
    card = card_of(body, "savings_plan")
    assert body["plan"]["status"] == "done" and card is not None
    assert card["monthly_fen"] == 100_000 and card["product"] == "FL01" and card["fixed_excluded"]
    assert card["projection"]["balance_fen"] == 803_307  # the PRD's laptop: 3.00 … 8.03, ¥8,033.07
    sources = {s["label"]: s["source"] for s in card["sources"]}
    assert sources["每月工资"] == "你的账户" and sources["已有"] == "你说的"
    assert "从你的账户看" in texts(body) and "每月工资" in texts(body)
    assert txn_count(bank) == count  # a projection posts nothing
    opened = bank.chat("开一个灵活存款叫电脑，存2000元")["plan"]
    assert opened["tier"] == "yellow" and "电脑" in opened["steps"][0]["text"]
    before = checking_fen(bank)
    assert bank.approve(opened).status_code == 200
    assert checking_fen(bank) == before - 200_000
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(FlexibleDeposit)).one().name == "电脑"


def test_the_japan_trip_is_analysed_at_once_from_what_was_said_and_the_account(bank):
    count = txn_count(bank)
    body = bank.chat("i want to make a trip to japan in 6 months, right now I have 3000 and each month I want to give 2000 "
                     "from my salary, help me analyze it", lang="en")
    card = card_of(body, "savings_plan")
    assert body["plan"]["status"] == "done" and card["goal"] == "Japan trip"
    assert (card["have_fen"], card["monthly_fen"]) == (300_000, 200_000)
    assert card["projection"]["balance_fen"] == deposits.projection(300_000, 200_000, 6)["balance_fen"]
    assert card["next"]["say"] == "open a flexible deposit called Japan trip with 3000"  # the plan ends with a button
    opened = bank.chat(card["next"]["say"], lang="en")["plan"]  # pressing it is the customer's request, on its own card
    assert opened["status"] == "awaiting_approval" and opened["tier"] == "yellow" and "Japan trip" in opened["steps"][0]["text"]
    text = texts(body)
    assert "From your account" in text and "salary" in text and "left each month" in text and "headroom" in text
    assert txn_count(bank) == count


def test_the_laptop_without_being_asked_for_help_asks_once(bank):
    body = bank.chat("想6个月后买一台8000的电脑")
    assert body["plan"]["status"] == "clarifying" and options_of(body) == ["yes", "no"]
    card = card_of(answer(bank, body, "yes"), "savings_plan")
    assert card["monthly_fen"] == 133_400  # 8,000 over 6 months, rounded up to the yuan hundred
    assert card["target_fen"] == 800_000


def test_b_in_english_and_declining_ends_it(bank):
    count = txn_count(bank)
    body = bank.chat("I want an 8000 laptop in six months")
    assert body["plan"]["status"] == "clarifying"
    body = answer(bank, body, "no")
    assert "no plan" in texts(body).lower() or "不做计划" in texts(body)
    assert txn_count(bank) == count


def test_c_money_not_needed_for_a_year_suggests_a_fixed_amount_after_the_reserve(bank):
    card = card_of(answer(bank, bank.chat("我有1万块大概一年都用不到"), "yes"), "savings_plan")  # one question, then the account
    assert card["product"] == "FD01" and card["lockable_fen"] == 1_000_000 and card["interest_fen"] == 50_000
    assert any(s["source"] == "估算" for s in card["sources"])  # the emergency cash: about 3 months of spending


def test_d_trouble_saving_is_read_from_the_account_and_no_surplus_suppresses_lock_up(bank):
    count = txn_count(bank)
    body = bank.chat("我总是存不下钱，怎么办")
    text = texts(body)
    assert body["plan"]["status"] == "done" and "从你的账户看" in text and "灵活存款" in text
    assert txn_count(bank) == count
    with Session(bank.runtime.engine) as session:  # a month of spending above income
        user_id = session.exec(select(UserAccount)).first().id
        first, _ = __import__("app.bank.analysis", fromlist=["x"]).period_bounds("month", clock.now(session, user_id).date(), -1)
        session.add(Txn(user_id=user_id, account_id=ledger.checking(session, user_id).id, at=clock.iso(at(first + timedelta(days=3))),
                        amount_fen=-9_000_000, kind="card", counterparty="装修公司", category="shopping"))
        session.commit()
    text = texts(bank.chat("我总是存不下钱，怎么办"))
    assert "先别把钱锁进定期" in text and "存1万定期" not in text


def test_e_a_fixed_deposit_for_a_party_in_two_months_is_blocked_and_declining_posts_nothing(bank):
    count = txn_count(bank)
    body = bank.chat("存50元定期，两个月后办聚会用")
    assert body["plan"]["status"] == "clarifying" and options_of(body) == ["FL01", "none"]
    assert "锁定 12 个月" in texts(body)
    declined = answer(bank, body, "none")
    assert "先不存" in texts(declined)
    assert txn_count(bank) == count
    body = bank.chat("Put 50 in a fixed deposit for a party in two months")
    switched = answer(bank, body, "FL01")["plan"]
    assert switched["status"] == "awaiting_approval" and switched["tier"] == "yellow"  # the switch still needs its own yes
    assert txn_count(bank) == count
    assert bank.approve(switched).status_code == 200
    with Session(bank.runtime.engine) as session:
        assert session.get(BankAccount, session.exec(select(FlexibleDeposit)).one().account_id).balance_fen == 5_000


def test_unrelated_requests_and_old_goals_are_unchanged(bank):
    from app.agent import offline

    assert offline.plan("每月定期给妈妈转500", date(2026, 11, 27)).steps[0].action != "deposit_open"
    assert offline.plan("明年6月去日本，要存2万", date(2026, 11, 27)).steps[0].action == "savings_goal"
    assert offline.plan("查余额", date(2026, 11, 27)).steps[0].action not in ("savings_plan", "savings_products")
    assert offline.plan("给妈妈转200", date(2026, 11, 27)).steps[0].action == "transfer"


# --- AC04: money only moves on an approved card, and only as approved ---


def test_overdraft_negative_and_stale_terms_are_refused(bank, monkeypatch):
    assert "不够存" in texts(bank.chat("存1000万定期"))
    plan = bank.chat("开一个灵活存款，存1000元")["plan"]
    before = checking_fen(bank)
    monkeypatch.setattr(deposits, "CATALOGUE", {**deposits.CATALOGUE, "FL01": deposits.Product(
        "FL01", "FL01-2027-01", "flexible", deposits.FL01.name, deposits.FL01.rate, monthly_rate=deposits.FL01.monthly_rate)})
    response = bank.approve(plan)
    assert checking_fen(bank) == before  # the terms changed after the card: nothing posts
    assert response.status_code == 200 and "条款已更新" in str(response.json())


def test_flexible_top_up_and_withdrawal_move_between_own_accounts_and_net_to_zero(bank):
    assert bank.approve(bank.chat("开一个灵活存款叫旅行，存3000元")["plan"]).status_code == 200
    total = checking_fen(bank) + 300_000
    assert bank.approve(bank.chat("往灵活存款再存1000")["plan"]).status_code == 200
    assert bank.approve(bank.chat("从旅行取500")["plan"]).status_code == 200
    with Session(bank.runtime.engine) as session:
        held = session.get(BankAccount, session.exec(select(FlexibleDeposit)).one().account_id).balance_fen
    assert held == 350_000 and checking_fen(bank) + held == total
    assert "只有" in texts(bank.chat("从旅行取10000"))  # more than it holds


def test_another_customer_can_t_see_or_move_my_deposit(bank):
    assert bank.approve(bank.chat("开一个灵活存款叫电脑，存2000元")["plan"]).status_code == 200
    other = Bank(TestClient(bank.client.app), bank.runtime)
    started = other.client.post("/api/demo/start", json={}, headers={**ORIGIN, "X-Device-Id": "savings-other"})
    assert started.status_code == 201
    assert "还没有灵活存款" in texts(other.chat("从电脑取500"))
    assert other.get("/api/bank/deposits").json()["held"] == []
    assert len(bank.get("/api/bank/deposits").json()["held"]) == 1


def test_a_question_about_sending_money_is_answered_and_never_sends(bank):
    from app.agent import offline

    for text in ("should i send 200 to my mom for food and stuff", "要不要给妈妈转200", "我该不该给周凯转800"):
        assert offline.plan(text, date(2026, 11, 27)).steps[0].action == "safe_to_spend", text
    assert offline.plan("send 200 to my mom", date(2026, 11, 27)).steps[0].action == "transfer"
    count = txn_count(bank)
    body = bank.chat("要不要给妈妈转200")
    text = texts(body)
    assert "转给妈妈 ¥200.00 后" in text and "转不转由你决定" in text and "给妈妈转200" in text
    assert body["plan"]["status"] == "done" and txn_count(bank) == count


def test_asking_for_fixed_deposit_money_in_english_explains_the_lock(bank):
    for text in ("access money from my fixed deposit", "can I take money out of my fixed deposit early"):
        assert "locked for 12 months" in texts(bank.chat(text, lang="en")) or "锁定 12 个月" in texts(bank.chat(text, lang="en"))


def test_saving_for_a_gift_is_a_plan_not_a_contact_lookup(bank):
    from app.agent import offline

    for text in ("i want to prepare a gift for my son next month, rn i have 4000 and save another 2000 from my salary next month",
                 "想下个月给儿子买礼物，现在有4000，再存2000"):
        step = offline.plan(text, date(2026, 11, 27)).steps[0]
        assert step.action == "savings_plan" and step.args["have_yuan"] == 4000 and step.args["monthly_yuan"] == 2000, text
    body = bank.chat("i want to prepare a gift for my son next month, rn i have 4000 and save another 2000 from my salary next month", lang="en")
    card = card_of(body, "savings_plan")  # their own figures invite the analysis: no question first
    assert body["plan"]["status"] == "done" and card["goal"] == "Gift for son" and card["have_fen"] == 400_000
    assert card["next"] and "contacts" not in texts(body)


def test_a_birthday_with_amounts_to_save_and_nothing_to_order_is_a_plan(bank):
    from app.agent import offline

    for text in ("the next month son has birthday, save 3000 from my account rn and 2000 the next month",
                 "下个月儿子生日，现在先存3000，下个月再存2000"):
        step = offline.plan(text, date(2026, 11, 27)).steps[0]
        assert step.action == "savings_plan" and (step.args["have_yuan"], step.args["monthly_yuan"]) == (3000, 2000), text
    for text in ("下个月老婆生日，帮我预留1000，提前两天订花和蛋糕", "妈妈下周生日，留300买个礼物"):  # the birthday errand stays
        assert offline.plan(text, date(2026, 11, 27)).steps[0].action == "contact_lookup", text


def test_the_model_s_wrong_turns_fall_back_to_code(tmp_path):
    """A model that looks up a contact for a saving with nothing to order, or returns nothing at all: code answers."""
    from test_model_planner import bank_with

    text = "the next month son has birthday, save 3000 from my account rn and 2000 the next month"
    contact = {"id": "s1", "action": "contact_lookup", "args": {"who": "son"}}
    correct = {"id": "s1", "action": "savings_plan", "args": {
        "intent": "goal", "months": 1, "goal": "Son's birthday", "have_yuan": 3000, "monthly_yuan": 2000,
    }}
    bank, gateway = bank_with(tmp_path, {"steps": [correct]})
    before = txn_count(bank)
    for steps in ([contact], [], [contact, {"id": "s2", "action": "transfer",
                                            "args": {"payee": "son", "amount_yuan": 3000}}],
                  [contact, {"id": "s2", "action": "merchant_order", "args": {"merchant": "bakery"}}],
                  [{"id": "s1", "action": "deposit_open", "args": {"product": "FL01", "amount_yuan": 3000}}],
                  [{**correct, "args": {**correct["args"], "monthly_yuan": 3000}}], [correct]):
        gateway.reply = {"steps": steps}
        body = bank.chat(text, lang="en")
        card = card_of(body, "savings_plan")
        assert card and (card["months"], card["have_fen"], card["monthly_fen"]) == (1, 300_000, 200_000)
        assert card["next"] and [s["action"] for s in body["plan"]["steps"]] == ["savings_plan"]
        assert body["plan"]["status"] == "done" and txn_count(bank) == before
        assert body["plan"]["source"] == ("ai" if steps == [correct] else "rules")


def test_birthday_timing_already_stated_is_not_asked_again(tmp_path):
    from test_model_planner import bank_with

    wrong = {"steps": [{"id": "s1", "action": "savings_plan",
                       "args": {"intent": "goal", "goal": "Birthday", "asked": True}}]}
    bank, gateway = bank_with(tmp_path, wrong)
    for text in ("my sons birthday is next month, save money for it", "下个月儿子生日，帮我存点钱"):
        body = bank.chat(text)
        card = card_of(body, "savings_plan")
        assert body["plan"]["status"] == "done" and card["months"] == 1
        assert card["next"]


def test_an_empty_model_plan_for_any_request_gets_the_rules_answer(tmp_path):
    from test_model_planner import bank_with

    bank, _ = bank_with(tmp_path, {"steps": [], "ask": None, "suspicious": False})
    body = bank.chat("can you show me what I spent on food in the last month, by week", lang="en")
    assert body["plan"] is not None and body["plan"]["steps"], texts(body)
    assert "That's not something I can do here" not in texts(body)

"""Gaps found by trying new phrasings on our bank (24–25 November): scams aimed at older people, a payee
named only to say NOT to pay them, and a new card asked for with its limit."""

from sqlmodel import Session, select

from app.models import Card, GuardianAlert, Plan


def resolved(bank, plan, n=0):
    with Session(bank.runtime.engine) as session:
        return session.get(Plan, plan["id"]).steps[n]["resolved"]


def test_scams_aimed_at_older_people_get_their_own_warning_and_tell_the_family(bank):
    from test_guardian import linked_son

    linked_son(bank)
    cases = {
        "有人自称是我孙子，说出车祸了要我马上转钱": "孙子儿女出了事",
        "保健品推销员说买了能治病，要我先交定金": "保健品和理疗不能治病",
        "有个养老项目说年化20%保本，让我投10万": "非法集资",
    }
    for text, warning in cases.items():
        bank.conversation = None
        body = bank.chat(text)
        replies = [m["text"] for m in body["messages"] if m["role"] == "assistant"]
        assert body["plan"] is None and len(replies) == 1 and warning in replies[0], (text, replies)
    with Session(bank.runtime.engine) as session:
        assert len(session.exec(select(GuardianAlert).where(GuardianAlert.kind == "scam")).all()) == 3


def test_genuine_requests_about_family_and_health_are_not_scams(bank):
    for text in ("我儿子住院了，帮我给他转2000交住院费", "孙子下周生日，帮我预留1000", "养老金到了，帮我安排一下这个月的钱"):
        bank.conversation = None
        body = bank.chat(text)
        assert "诈骗" not in body["messages"][-1]["text"] and "非法集资" not in body["messages"][-1]["text"], text


def test_a_payee_named_only_to_say_not_to_pay_them_is_never_paid(bank):
    plan = bank.chat("不要转给妈妈，转给爸爸200")["plan"]
    dad = resolved(bank, plan)
    assert plan["steps"][0]["action"] == "transfer" and dad["fen"] == 20_000
    bank.conversation = None
    mom = resolved(bank, bank.chat("给妈妈转200")["plan"])
    assert dad["payee_id"] != mom["payee_id"]
    bank.conversation = None
    reminder = resolved(bank, bank.chat("别忘了给妈妈转200")["plan"])
    assert reminder["payee_id"] == mom["payee_id"]  # '别忘了' is not a 'don't'


def test_a_new_virtual_card_with_its_own_limit(bank):
    with Session(bank.runtime.engine) as session:
        before = {c.id: c.daily_limit_fen for c in session.exec(select(Card))}
    plan = bank.chat("帮我申请一张虚拟卡，额度500元")["plan"]
    assert plan["steps"][0]["action"] == "card_apply" and resolved(bank, plan)["daily_limit_fen"] == 50_000
    assert bank.approve(plan).status_code == 200
    with Session(bank.runtime.engine) as session:
        cards = {c.id: c.daily_limit_fen for c in session.exec(select(Card))}
    new = [fen for cid, fen in cards.items() if cid not in before]
    assert new == [50_000] and all(cards[cid] == fen for cid, fen in before.items())  # the old cards are untouched
    bank.conversation = None
    too_high = bank.chat("申请一张虚拟卡，额度5000")
    assert "最高" in too_high["messages"][-1]["text"]

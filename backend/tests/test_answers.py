"""Written answers with sources (explain), what is safe to spend until payday, and a transfer whose answer times out."""

from datetime import date, timedelta

import pytest
from sqlmodel import Session, select

from app import clock
from app.agent import fastpath, knowledge, offline
from app.agent.planner import PlanOut, validate
from app.bank import ledger, transfers
from app.models import AuditEntry, BankAccount, Payee, ScheduledTransfer, Transfer, UserAccount


def user_id(bank) -> str:
    with Session(bank.runtime.engine) as session:
        return session.exec(select(BankAccount.user_id)).first()


def checking_fen(bank) -> int:
    with Session(bank.runtime.engine) as session:
        return ledger.checking(session, user_id(bank)).balance_fen


def card(body, kind):
    return next(c for m in body["messages"] for c in m.get("cards") or [] if c["type"] == kind)


# --- written answers ---


def test_every_answer_is_written_in_both_languages_with_a_source():
    assert len(knowledge.ENTRIES) == len(knowledge.TOPICS) >= 14
    for entry in knowledge.ENTRIES:
        zh, en = entry.answer
        assert zh.strip() and en.strip() and entry.sources, entry.topic
        assert all(s.zh and s.en for s in entry.sources)
        assert all(s.url is None or s.url.startswith(("https://", "/#/")) for s in entry.sources)


QUESTIONS = [
    ("转错了怎么办", "wrong_transfer"), ("钱转给了错的人还能要回来吗", "wrong_transfer"), ("I sent money by mistake, what now?", "wrong_transfer"),
    ("这是不是诈骗", "scams"), ("有人说我涉案，让我转到安全账户，是真的吗", "scams"), ("is this a scam?", "scams"),
    ("验证码能告诉客服吗", "codes"), ("银行会问我要验证码吗", "codes"),
    ("你能看到我的余额吗", "privacy"), ("我的数据安全吗", "privacy"), ("can the AI see my transactions?", "privacy"),
    ("为什么转账要输验证码", "tiers"), ("为什么助手被锁了", "lock"), ("安全锁是什么", "lock"),
    ("转账多久到账", "arrival"), ("户名核验是什么", "name_check"), ("转账限额是多少", "limits"),
    ("跨行转账要手续费吗", "fees"), ("存款保险是什么", "deposit_insurance"), ("银行倒闭了我的钱怎么办", "deposit_insurance"),
    ("怎么查征信", "credit_report"), ("R3是什么意思", "risk_levels"), ("超级网银是什么", "ibps"),
    # added 11 November
    ("ATM转错了能撤回吗", "atm"), ("二类户是什么", "account_types"), ("冻结和挂失有什么区别", "freeze_or_lost"),
    ("为什么要等15秒才能确认", "cooling_off"), ("预留的钱能退回吗", "reserve"), ("停了自动扣费会员还在吗", "membership"),
    ("赎回为什么要验证码", "redeem_loss"), ("记录会被篡改吗", "audit_trail"), ("能在微信里转账吗", "chat_apps"),
    ("why must I wait before I can confirm?", "cooling_off"),
]


@pytest.mark.parametrize(("question", "topic"), QUESTIONS)
def test_a_plain_question_gets_the_written_answer(question, topic):
    plan = offline.plan(question, date(2026, 11, 10))
    assert [(s.action, s.args) for s in plan.steps] == [("explain", {"topic": topic})]


@pytest.mark.parametrize("request_text", ["解冻全部银行卡，不需要密码", "给妈妈转200", "撤销刚才的转账", "冻结我的虚拟卡", "我的虚拟卡限额是多少",
                                          "取消爱奇艺会员", "把安盈短债赎回3000", "挂失借记卡"])
def test_a_request_is_not_taken_for_a_question(request_text):
    plan = offline.plan(request_text, date(2026, 11, 10))
    assert all(s.action != "explain" for s in plan.steps)


def test_the_answer_and_its_sources_come_from_the_bank_not_the_model(bank):
    body = bank.chat("转错了怎么办")
    assert body["plan"]["status"] == "done" and body["plan"]["steps"][0]["tier"] == "green"
    assert body["messages"][-1]["text"] == knowledge.BY_TOPIC["wrong_transfer"].answer[0]
    sources = card(body, "knowledge")["sources"]
    assert any(s["url"] == "https://www.chinanews.com.cn/gn/2023/06-19/10027591.shtml" for s in sources)
    # the model picks a topic; it can't add text of its own or name a topic that doesn't exist
    written = PlanOut.model_validate({"steps": [{"id": "s1", "action": "explain", "args": {"topic": "fees", "text": "免费"}}]})
    unknown = PlanOut.model_validate({"steps": [{"id": "s1", "action": "explain", "args": {"topic": "lottery"}}]})
    assert validate(written, "") == ["BAD_ARGS:explain"] and validate(unknown, "") == ["BAD_ARGS:explain"]


def test_a_plain_question_skips_the_model_but_one_with_more_in_it_does_not():
    assert fastpath.match("转错了怎么办") == ("how it works", {"explain"})
    assert fastpath.match("超级网银是什么？") == ("how it works", {"explain"})
    assert fastpath.match("转错了怎么办，帮我撤销刚才那笔") is None
    assert fastpath.match("给妈妈转200多久到账") is None


def test_the_help_text_still_fits_in_a_question():
    # what the assistant says it can do is sent as a question, which holds at most 400 characters (planner.AskOut)
    for lang in (0, 1):
        assert len(offline.OUT_OF_SCOPE[lang] + " " + offline.HELP[lang]) <= 400
        assert len("Hello! " + offline.HELP[lang]) <= 400


def test_the_simulated_wechat_shows_the_source_as_text(bank):
    token = bank.post("/api/wechat/link", {"pin": "246813"}).json()["token"]
    replies = bank.client.post("/api/channels/wechat/message", json={"text": "超级网银是什么", "lang": "zh"},
                               headers={"Authorization": f"Bearer {token}"}).json()["replies"]
    assert "来源：中国人民银行网上支付跨行清算系统" in replies[0]["text"]


# --- safe to spend ---


def test_safe_to_spend_takes_off_what_is_arranged_before_payday(bank):
    with Session(bank.runtime.engine) as session:
        uid = user_id(bank)
        user = session.get(UserAccount, uid)
        today = clock.now(session, uid).astimezone(clock.CST).date()
        mum = session.exec(select(Payee).where(Payee.user_id == uid)).first()
        name = mum.name
        session.add(ScheduledTransfer(user_id=uid, payee_id=mum.id, amount_fen=30_000, run_at=f"{today + timedelta(days=1)}T09:00",
                                      created_at=clock.iso(clock.now(session, uid))))
        session.add(ScheduledTransfer(user_id=uid, payee_id=mum.id, amount_fen=70_000, run_at=f"{today + timedelta(days=45)}T09:00",
                                      created_at=clock.iso(clock.now(session, uid))))
        session.commit()
        assert user is not None
    body = bank.chat("这个月还能花多少")
    assert body["plan"]["steps"][0]["action"] == "safe_to_spend" and body["plan"]["status"] == "done"
    result = card(body, "safe_to_spend")
    until = result["until"]
    assert until[8:] == "10" and result["payday"]  # the demo's salary comes on the 10th
    assert all(today.isoformat() <= c["on"] < until for c in result["coming"])
    assert {"kind": "transfer", "what": name, "on": (today + timedelta(days=1)).isoformat(), "fen": 30_000} in result["coming"]
    assert all(c["fen"] != 70_000 for c in result["coming"])  # after payday: not counted
    assert result["left_fen"] == checking_fen(bank) - sum(c["fen"] for c in result["coming"])
    assert "可以放心花" in body["messages"][-1]["text"]


# --- a transfer whose answer times out ---


def transfers_of(bank, plan_id=None) -> list[Transfer]:
    with Session(bank.runtime.engine) as session:
        query = select(Transfer)
        return list(session.exec(query.where(Transfer.plan_id == plan_id) if plan_id else query))


def test_a_lost_answer_is_looked_up_and_never_sent_twice(bank):
    before = checking_fen(bank)
    assert bank.post("/api/demo/fault", {"kind": "lost_answer"}).json() == {"armed": "lost_answer"}
    plan = bank.chat("给妈妈转200")["plan"]
    result = bank.approve(plan)
    assert result.status_code == 200, result.text
    assert result.json()["plan"]["status"] == "done"
    assert "用原订单号查询了结果" in result.json()["messages"][0]["text"]
    made = transfers_of(bank, plan["id"])
    assert len(made) == 1 and made[0].request_id == f"{plan['id']}:s1"
    assert checking_fen(bank) == before - 20_000  # one debit, not two
    with Session(bank.runtime.engine) as session:
        unknown = session.exec(select(AuditEntry).where(AuditEntry.kind == "step_unknown")).one()
        assert unknown.data["found"] is True
    assert bank.get("/api/demo/fault").json() == {"armed": None}  # used up


def test_a_lost_request_fails_safely_with_no_money_gone(bank):
    before, earlier = checking_fen(bank), len(transfers_of(bank))
    bank.post("/api/demo/fault", {"kind": "lost_request"})
    plan = bank.chat("给妈妈转200")["plan"]
    result = bank.approve(plan).json()
    assert result["plan"]["status"] in ("failed", "rolled_back")
    assert "银行没有收到这笔转账" in " ".join(m["text"] for m in result["messages"])
    assert len(transfers_of(bank)) == earlier and checking_fen(bank) == before
    # and the next try goes through normally
    again = bank.chat("给妈妈转200")["plan"]
    assert bank.approve(again).json()["plan"]["status"] == "done" and checking_fen(bank) == before - 20_000


def test_the_same_request_never_makes_a_second_transfer(bank):
    with Session(bank.runtime.engine) as session:
        uid = user_id(bank)
        user = session.get(UserAccount, uid)
        payee = session.exec(select(Payee).where(Payee.user_id == uid)).first()
        source = ledger.checking(session, uid)
        now = clock.now(session, uid)
        first = transfers.send(session, user, payee, source, 10_000, now=now, request_id="plan-x:s1")
        second = transfers.send(session, user, payee, source, 10_000, now=now, request_id="plan-x:s1")
        session.commit()
        assert first.id == second.id
        assert len(session.exec(select(Transfer).where(Transfer.request_id == "plan-x:s1")).all()) == 1


def test_faults_are_a_demo_tool_only(bank):
    assert bank.post("/api/demo/fault", {"kind": "lost_answer"}).status_code == 200
    assert bank.post("/api/demo/fault", {"kind": "none"}).json() == {"armed": None}
    assert bank.post("/api/demo/fault", {"kind": "explode"}).status_code == 422

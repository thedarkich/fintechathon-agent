"""亲情守护 with the customer's consent: a guardian the customer chose may see their bills, and may be asked to confirm
their large payments (a red-tier payment the customer has already verified waits for the guardian's 同意 or 拒绝).
Both permissions are given and taken back only by the customer in the bank app; a guardian can grant neither."""

import pytest
from conftest import PIN
from sqlmodel import Session, select
from test_guardian import alerts, invite, linked_son, son_phone

from app.agent import guardian as guardian_rules
from app.models import BankAccount, Guardian, GuardianRequest, Message, Plan, Txn

GD = "/api/channels/miniprogram/guardian"


def guardian_id(bank, label="儿子") -> str:
    return next(g["id"] for g in bank.client.get("/api/guardians").json()["items"] if g["label"] == label)


def consent(bank, what, on=True, pin=PIN, label="儿子"):
    body = {"what": what, "on": on, **({"pin": pin} if pin else {})}
    return bank.post(f"/api/guardians/{guardian_id(bank, label)}/consent", body)


def checking(bank) -> int:
    with Session(bank.runtime.engine) as session:
        return sum(a.balance_fen for a in session.exec(select(BankAccount).where(BankAccount.kind == "checking")))


def debits(bank, plan_id) -> int:
    with Session(bank.runtime.engine) as session:
        return len(session.exec(select(Txn).where(Txn.plan_id == plan_id)).all())


def large_transfer(bank) -> dict:
    """Two thousand to mom: over ¥1,000 today, so red (PIN and an SMS code)."""
    plan = bank.chat("给妈妈转2000")["plan"]
    assert plan["tier"] == "red" and plan["status"] == "awaiting_approval", plan
    return plan


def held_alert(son, headers) -> dict:
    return next(a for a in alerts(son, headers)["items"] if a["kind"] == "confirm_request")


def act(son, headers, action, alert_id=None):
    return son.post(f"{GD}/act", json={"action": action, **({"alert_id": alert_id} if alert_id else {})}, headers=headers)


def chat_text(bank) -> str:
    with Session(bank.runtime.engine) as session:
        return "\n".join(m.text or "" for m in session.exec(select(Message).where(Message.role == "assistant")))


def test_without_consent_no_bills_and_no_gate(bank):
    son, headers = linked_son(bank)
    assert son.get(f"{GD}/bills", headers=headers).status_code == 403
    state = alerts(son, headers)["state"]
    assert state["sees_bills"] is False and state["confirms_large"] is False
    plan = large_transfer(bank)
    before = checking(bank)
    done = bank.verify(plan)
    assert done.status_code == 200 and done.json()["plan"]["status"] == "done"  # the customer's own yes is enough
    assert checking(bank) == before - 200_000
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(GuardianRequest)).first() is None


def test_consent_takes_the_pin_and_only_the_customer_can_give_it(bank):
    son, headers = linked_son(bank)
    gid = guardian_id(bank)
    assert consent(bank, "bills", pin="000000").status_code in (401, 403)
    assert consent(bank, "bills", pin=None).status_code == 400
    # the guardian's own token reaches no consent route, and no guardian route sets one
    assert son.post(f"/api/guardians/{gid}/consent", json={"what": "bills", "on": True, "pin": PIN}, headers=headers).status_code == 401
    assert son.get(f"{GD}/bills", headers=headers).status_code == 403
    assert act(son, headers, "consent").status_code == 422
    assert consent(bank, "bills").status_code == 200
    [row] = bank.client.get("/api/guardians").json()["items"]
    assert row["sees_bills"] is True and row["confirms_large"] is False
    told = alerts(son, headers)["items"]
    assert any(a["kind"] == "consent" and "账单" in a["title"] and not a["actions"] for a in told)
    trail = bank.client.get("/api/audit").json()
    assert "guardian_consent" in str(trail) and PIN not in str(trail)


def test_with_consent_the_guardian_sees_masked_bills_and_never_a_balance(bank):
    son, headers = linked_son(bank)
    assert consent(bank, "bills").status_code == 200
    response = son.get(f"{GD}/bills", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["items"] and body["categories"] and body["spend_fen"] > 0
    assert not {"balance", "balance_fen", "accounts"} & set(body)
    assert all(not {"balance_fen", "memo", "account"} & set(t) for t in body["items"])
    last = son.get(f"{GD}/bills", params={"offset": -1}, headers=headers)
    assert last.status_code == 200 and last.json()["month"] != body["month"]
    # hiding them again needs no PIN and takes effect at once
    assert consent(bank, "bills", on=False, pin=None).status_code == 200
    assert son.get(f"{GD}/bills", headers=headers).status_code == 403


def test_a_large_payment_waits_for_the_guardian_and_runs_on_yes(bank):
    son, headers = linked_son(bank)
    assert consent(bank, "confirm").status_code == 200
    before = checking(bank)
    plan = large_transfer(bank)
    response = bank.verify(plan)  # the customer's PIN and SMS code, as always
    assert response.status_code == 200, response.text
    held = response.json()["plan"]
    assert held["status"] == "awaiting_guardian" and held["guardian"]["who"] == "儿子"
    assert response.json()["messages"] == []  # the card says it waits for the son; no repeat in the chat
    assert checking(bank) == before and debits(bank, plan["id"]) == 0  # nothing moves yet
    # Home's 待办 lists it as waiting for the family
    row = next(p for p in bank.client.get("/api/plans").json()["items"] if p["id"] == plan["id"])
    assert row["status"] == "awaiting_guardian" and row["guardian"]["who"] == "儿子"
    alert = held_alert(son, headers)
    assert {"approve", "reject"} <= set(alert["actions"]) and "¥2,000.00" in alert["title"]
    assert alert["request"]["status"] == "pending"
    ok = act(son, headers, "approve", alert["id"])
    assert ok.status_code == 200, ok.text
    assert ok.json()["plan_status"] == "done"
    assert checking(bank) == before - 200_000 and debits(bank, plan["id"]) >= 1
    assert bank.client.get(f"/api/plans/{plan['id']}").json()["status"] == "done"
    assert "儿子已同意" in chat_text(bank)
    after = held_alert(son, headers)
    assert after["actions"] == [] and after["request"]["status"] == "approved" and "已同意" in after["request"]["outcome"]
    assert act(son, headers, "approve", alert["id"]).status_code == 409  # once only
    assert "儿子" in str(bank.client.get("/api/notifications").json())


def test_no_from_the_guardian_cancels_and_nothing_is_debited(bank):
    son, headers = linked_son(bank)
    consent(bank, "confirm")
    before = checking(bank)
    plan = large_transfer(bank)
    assert bank.verify(plan).json()["plan"]["status"] == "awaiting_guardian"
    no = act(son, headers, "reject", held_alert(son, headers)["id"])
    assert no.status_code == 200, no.text
    assert bank.client.get(f"/api/plans/{plan['id']}").json()["status"] == "cancelled"
    assert checking(bank) == before and debits(bank, plan["id"]) == 0
    assert "儿子没有同意" in chat_text(bank)


def test_unanswered_it_times_out_and_is_cancelled(bank):
    son, headers = linked_son(bank)
    consent(bank, "confirm")
    before = checking(bank)
    plan = large_transfer(bank)
    assert bank.verify(plan).json()["plan"]["status"] == "awaiting_guardian"
    alert = held_alert(son, headers)
    assert bank.post("/api/demo/advance", {"hours": 1}).status_code == 200  # the scheduler's tick for the customer
    assert bank.client.get(f"/api/plans/{plan['id']}").json()["status"] == "cancelled"
    assert checking(bank) == before and debits(bank, plan["id"]) == 0
    assert f"{guardian_rules.CONFIRM_MINUTES} 分钟内没有确认" in chat_text(bank)
    assert held_alert(son, headers)["request"]["status"] == "expired"
    assert act(son, headers, "approve", alert["id"]).status_code == 409  # too late to say yes


def test_the_customer_can_still_cancel_while_it_waits(bank):
    son, headers = linked_son(bank)
    consent(bank, "confirm")
    plan = large_transfer(bank)
    assert bank.verify(plan).json()["plan"]["status"] == "awaiting_guardian"
    assert bank.post(f"/api/plans/{plan['id']}/cancel", {"rollback": False}).status_code == 200
    alert = held_alert(son, headers)
    assert alert["actions"] == [] and alert["request"]["status"] == "cancelled"
    assert act(son, headers, "approve", alert["id"]).status_code == 409
    assert debits(bank, plan["id"]) == 0


def test_small_payments_never_wait(bank):
    son, headers = linked_son(bank)
    consent(bank, "confirm")
    plan = bank.chat("给妈妈转200")["plan"]
    assert plan["tier"] == "yellow"
    assert bank.approve(plan).json()["plan"]["status"] == "done"


def test_turning_it_off_takes_the_pin_tells_the_guardian_and_unblocks_later_payments(bank):
    son, headers = linked_son(bank)
    consent(bank, "confirm")
    assert consent(bank, "confirm", on=False, pin=None).status_code == 400  # removing a protection takes the PIN
    assert consent(bank, "confirm", on=False).status_code == 200  # the guardian isn't asked
    told = [a for a in alerts(son, headers)["items"] if a["kind"] == "consent"]
    assert any("关闭了大额转账确认" in a["title"] for a in told)
    plan = large_transfer(bank)
    assert bank.verify(plan).json()["plan"]["status"] == "done"


def test_another_guardian_or_a_wrong_token_gets_nothing(bank):
    son, headers = linked_son(bank)
    daughter = son_phone(bank)
    linked = daughter.post(f"{GD}/link", json={"code": invite(bank, "女儿"), "ward_label": "妈妈"})
    her = {"Authorization": f"Bearer {linked.json()['token']}"}
    consent(bank, "confirm")  # the son only
    consent(bank, "bills")
    plan = large_transfer(bank)
    assert bank.verify(plan).json()["plan"]["status"] == "awaiting_guardian"
    alert = held_alert(son, headers)
    # the daughter wasn't asked: she doesn't see it, can't answer it, and sees neither the son's permissions nor the bills
    assert not [a for a in alerts(daughter, her)["items"] if a["kind"] in ("confirm_request", "consent")]
    assert act(daughter, her, "approve", alert["id"]).status_code == 404
    assert daughter.get(f"{GD}/bills", headers=her).status_code == 403
    bad = {"Authorization": "Bearer " + "x" * 43}
    assert act(son, bad, "approve", alert["id"]).status_code == 401
    assert son.get(f"{GD}/bills", headers=bad).status_code == 401
    assert bank.client.get(f"/api/plans/{plan['id']}").json()["status"] == "awaiting_guardian"
    # a guardian the customer has removed can no longer answer
    with Session(bank.runtime.engine) as session:
        son_id = session.exec(select(Guardian).where(Guardian.label == "儿子")).one().id
    assert bank.post(f"/api/guardians/{son_id}/remove").status_code == 200
    assert act(son, headers, "approve", alert["id"]).status_code == 401
    with Session(bank.runtime.engine) as session:
        assert session.get(Plan, plan["id"]).status == "awaiting_guardian"  # the customer can still cancel it


def test_the_customers_own_mini_program_says_it_waits_for_the_family(bank):
    from test_miniprogram import linked, phone

    son, headers = linked_son(bank)
    consent(bank, "confirm")
    token = linked(bank)
    plan = large_transfer(bank)
    assert bank.verify(plan).json()["plan"]["status"] == "awaiting_guardian"
    view = phone(bank).get(f"/api/channels/miniprogram/plan/{plan['id']}", headers={"Authorization": f"Bearer {token}"}).json()
    # still open on the phone (no yes asked of the customer again), saying who it waits for
    assert view["waiting"] is True and view["status"] == "awaiting_guardian" and view["url"] is None
    assert "儿子" in view["text"] and view["guardian"]["status"] == "pending" and view["results"] == []
    act(son, headers, "approve", held_alert(son, headers)["id"])
    after = phone(bank).get(f"/api/channels/miniprogram/plan/{plan['id']}", headers={"Authorization": f"Bearer {token}"}).json()
    assert after["waiting"] is False and after["status"] == "done"


# --- the stage scenarios (demo accounts only) and the day's many-payments check ---


def prepared_son(bank) -> tuple:
    response = bank.post("/api/demo/guardian/prepare", {"lang": "zh"})
    assert response.status_code == 200, response.text
    return son_phone(bank), {"Authorization": f"Bearer {response.json()['token']}"}


def scenario(bank, kind):
    response = bank.post("/api/demo/guardian/scenario", {"kind": kind, "lang": "zh"})
    assert response.status_code == 200, response.text
    return response.json()


def test_prepare_links_the_son_with_both_permissions(bank):
    son, headers = prepared_son(bank)
    state = alerts(son, headers)["state"]
    assert state["sees_bills"] and state["confirms_large"] and state["label"] == "儿子"
    prepared_son(bank)  # pressing it twice leaves one demo son, with a new token
    assert son.get(f"{GD}/alerts", headers=headers).status_code == 401
    assert len(bank.client.get("/api/guardians").json()["items"]) == 1


def test_a_small_payment_goes_through_and_the_son_is_not_bothered(bank):
    son, headers = prepared_son(bank)
    before = checking(bank)
    out = scenario(bank, "small")
    assert out["status"] == "done" and checking(bank) == before - 20_000
    # an everyday amount: nothing on the son's phone (only many payments in a day is told to him)
    assert not [a for a in alerts(son, headers)["items"] if a["kind"] in ("payment_note", "confirm_request", "daily_activity")]


def test_a_large_payment_waits_for_the_son(bank):
    son, headers = prepared_son(bank)
    before = checking(bank)
    out = scenario(bank, "large")
    assert out["status"] == "awaiting_guardian" and checking(bank) == before
    held = held_alert(son, headers)
    assert "¥5,000.00" in held["title"] and "approve" in held["actions"]
    assert "已发给" not in chat_text(bank)  # waiting for the son: the card says so, the chat doesn't repeat it
    assert act(son, headers, "approve", held["id"]).json()["plan_status"] == "done"
    assert checking(bank) == before - 500_000
    # the son confirmed it: no second "sent" note for the same payment
    assert not [a for a in alerts(son, headers)["items"] if a["kind"] == "payment_note"]


def test_many_small_transfers_go_through_the_chat_and_tell_the_son(bank):
    """③ as the user described it (28 November): Mom sends ¥200 again and again through the assistant, each in the
    chat; past the day's ¥1,000 each further one waits for the son, and the son's phone gets the day's notice."""
    son, headers = prepared_son(bank)
    before = checking(bank)
    out = scenario(bank, "many")
    assert (out["sent"], out["waiting"], out["told"]) == (5, 5, 1)
    assert checking(bank) == before - 100_000  # only the five that went through
    items = alerts(son, headers)["items"]
    [daily] = [a for a in items if a["kind"] == "daily_activity"]
    assert daily["title"] == "妈妈今天已付 5 笔，还有 5 笔等你确认，共 ¥2,000.00"
    assert {"freeze", "pause"} <= set(daily["actions"])
    assert len([a for a in items if a["kind"] == "confirm_request"]) == 5
    assert not [a for a in items if a["kind"] == "payment_note"]  # the small ones themselves: nothing
    assert "王芳" in chat_text(bank)
    assert scenario(bank, "small")["status"] == "awaiting_guardian"
    assert checking(bank) == before - 100_000


@pytest.mark.parametrize("savings_fen", [6_000_000, 10_000])
def test_preparing_again_tops_up_through_the_ledger_and_reports_it(bank, savings_fen):
    from app.api.demo import STAGE_FEN
    from app.models import AuditEntry

    prepared_son(bank)
    with Session(bank.runtime.engine) as session:
        current = session.exec(select(BankAccount).where(BankAccount.kind == "checking")).one()
        savings = session.exec(select(BankAccount).where(BankAccount.kind == "savings")).one()
        current.balance_fen, savings.balance_fen = 84_035, savings_fen
        session.add(current)
        session.add(savings)
        session.commit()
        previous_ids = {t.id for t in session.exec(select(Txn))}
    response = bank.post("/api/demo/guardian/prepare", {"lang": "zh"})
    assert response.status_code == 200
    need = STAGE_FEN - 84_035
    assert response.json()["topup_fen"] == need
    assert checking(bank) == STAGE_FEN
    with Session(bank.runtime.engine) as session:
        savings = session.exec(select(BankAccount).where(BankAccount.kind == "savings")).one()
        assert savings.balance_fen == savings_fen - min(need, savings_fen)
        rows = [t for t in session.exec(select(Txn)) if t.id not in previous_ids]
        assert sum(t.amount_fen for t in rows if t.amount_fen > 0) == need
        assert sum(t.amount_fen for t in rows if t.amount_fen < 0) == -min(need, savings_fen)
        extra = [t for t in rows if t.counterparty == "演示资金"]
        assert sum(t.amount_fen for t in extra) == max(0, need - savings_fen)
        assert session.exec(select(AuditEntry).where(AuditEntry.kind == "demo_topup")).first() is not None
    # Preparing twice must not mint additional funds or move more savings.
    again = bank.post("/api/demo/guardian/prepare", {"lang": "en"})
    assert again.status_code == 200 and again.json()["topup_fen"] == 0
    assert checking(bank) == STAGE_FEN
    assert scenario(bank, "large")["status"] == "awaiting_guardian"


def test_preparing_again_closes_a_waiting_payment_quietly(bank):
    """28 November: after 重新准备 moved the clock, a ¥5,000 still waiting from the run before timed out and the chat
    said 「家人 30 分钟内没有确认」, which no family did. It is closed quietly now, and nothing is debited."""
    prepared_son(bank)
    scenario(bank, "small")  # a payment today, so preparing again moves to a new day
    before = checking(bank)
    out = scenario(bank, "large")
    assert out["status"] == "awaiting_guardian"
    prepared_son(bank)
    assert "没有确认" not in chat_text(bank) and checking(bank) == before
    plan = next(p for p in bank.get("/api/plans").json()["items"] if p["id"] == out["plan_id"])
    assert plan["status"] == "cancelled"


def test_preparing_again_starts_a_clean_day_so_the_scenarios_behave_as_on_stage(bank):
    """What happened on 28 November: after a few runs, ① ¥200 was held for the son (the day's ¥1,000 total had
    passed) and the day's notice went to the son when 准备 was pressed, so ③ showed nothing. Preparing again now
    starts a day without the demo's own payments."""
    prepared_son(bank)
    scenario(bank, "large")  # ¥5,000, verified and waiting
    scenario(bank, "many")
    son, headers = prepared_son(bank)  # again
    assert not [a for a in alerts(son, headers)["items"] if a["kind"] == "daily_activity"]  # nothing told yet
    assert scenario(bank, "small")["status"] == "done"  # ① goes straight through
    assert not [a for a in alerts(son, headers)["items"] if a["kind"] in ("payment_note", "confirm_request")]
    assert scenario(bank, "large")["status"] == "awaiting_guardian"  # ② waits for him
    assert scenario(bank, "many")["told"] == 1  # ③ tells the son when it is pressed


def test_without_the_bills_permission_the_day_check_tells_nobody(bank):
    son, headers = linked_son(bank)  # linked, but nothing shared
    scenario(bank, "many")
    assert not [a for a in alerts(son, headers)["items"] if a["kind"] in ("daily_activity", "payment_note")]


def test_the_stage_scenarios_are_for_demo_accounts_only(bank):
    from app.models import UserAccount

    with Session(bank.runtime.engine) as session:
        user = session.exec(select(UserAccount)).one()
        user.demo = False
        session.add(user)
        session.commit()
    assert bank.post("/api/demo/guardian/prepare", {"lang": "zh"}).status_code == 403
    assert bank.post("/api/demo/guardian/scenario", {"kind": "large", "lang": "zh"}).status_code == 403


def test_guardian_countdown_uses_the_advanced_demo_clock(bank):
    prepared_son(bank)
    scenario(bank, "small")
    prepared_son(bank)  # yesterday's payment is outside the new demo day
    out = scenario(bank, "large")
    hold = bank.get(f"/api/plans/{out['plan_id']}").json()["guardian"]
    assert 29 * 60 <= hold["remaining_seconds"] <= 30 * 60
    assert bank.post("/api/demo/advance", {"hours": 0, "to": hold["expires_at"], "lang": "en"}).status_code == 200
    after = bank.get(f"/api/plans/{out['plan_id']}").json()
    assert after["status"] == "cancelled"
    assert after["guardian"]["remaining_seconds"] == 0


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_pin_authorised_invitation_enables_both_permissions_on_link(bank, decision):
    response = bank.post("/api/guardians/code", {"pin": PIN, "label": "儿子", "enable_permissions": True})
    assert response.status_code == 200
    assert bank.client.get("/api/guardians").json()["items"] == []
    son = son_phone(bank)
    code = response.json()["code"]
    linked = son.post(f"{GD}/link", json={"code": code, "ward_label": "妈妈"})
    assert linked.status_code == 200
    headers = {"Authorization": "Bearer " + linked.json()["token"]}
    state = alerts(son, headers)["state"]
    assert state["sees_bills"] and state["confirms_large"]
    [row] = bank.client.get("/api/guardians").json()["items"]
    assert row["sees_bills"] and row["confirms_large"]
    bills = son.get(f"{GD}/bills", headers=headers)
    assert bills.status_code == 200
    assert not {"balance", "balance_fen", "accounts"} & set(bills.json())
    trail = bank.client.get("/api/audit").json()["items"]
    assert {e["data"]["what"] for e in trail if e["kind"] == "guardian_consent"} == {"bills", "confirm"}
    before = checking(bank)
    plan = large_transfer(bank)
    assert bank.verify(plan).json()["plan"]["status"] == "awaiting_guardian"
    assert checking(bank) == before and debits(bank, plan["id"]) == 0
    result = act(son, headers, decision, held_alert(son, headers)["id"])
    assert result.status_code == 200
    assert result.json()["plan_status"] == ("done" if decision == "approve" else "cancelled")
    assert checking(bank) == before - (200_000 if decision == "approve" else 0)
    assert son.post(f"{GD}/link", json={"code": code}).status_code == 400
    assert consent(bank, "bills", on=False, pin=None).status_code == 200
    assert son.get(f"{GD}/bills", headers=headers).status_code == 403
    assert consent(bank, "confirm", on=False).status_code == 200
    assert not alerts(son, headers)["state"]["confirms_large"]


def test_guardian_cannot_add_permissions_to_an_older_invitation(bank):
    son = son_phone(bank)
    linked = son.post(f"{GD}/link", json={"code": invite(bank), "enable_permissions": True})
    assert linked.status_code == 200
    state = alerts(son, {"Authorization": "Bearer " + linked.json()["token"]})["state"]
    assert not state["sees_bills"] and not state["confirms_large"]


def test_authorised_invitation_still_requires_pin_and_obeys_new_safety_lock(bank):
    from app.models import SafetyLock

    assert bank.post("/api/guardians/code", {"pin": "000000", "enable_permissions": True}).status_code in (401, 403)
    code = bank.post("/api/guardians/code", {"pin": PIN, "enable_permissions": True}).json()["code"]
    with Session(bank.runtime.engine) as session:
        from app.models import Challenge

        challenge = session.exec(select(Challenge).where(Challenge.purpose == "guardian_link")).one()
        lock = SafetyLock(user_id=challenge.user_id, scope="agent", reason="TEST")
        session.add(lock)
        session.commit()
    son = son_phone(bank)
    assert son.post(f"{GD}/link", json={"code": code}).status_code == 423
    assert bank.client.get("/api/guardians").json()["items"] == []

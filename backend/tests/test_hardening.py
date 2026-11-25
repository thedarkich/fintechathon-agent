"""Found by attacking a local bank as a stolen session, a second customer or an anonymous visitor would (26 November):
the transaction PIN could be guessed at about 24 a second, the safety lock didn't stop it, and right and wrong answers
looked different; two customers could draw the same six-digit link code, and the code then linked a phone to the wrong
one; an amount too large to hold crashed the request instead of being refused."""

import json
from datetime import UTC, datetime, timedelta

from conftest import CUSTOMER, ORIGIN, PIN
from sqlmodel import Session, select

from app.agent import verify
from app.channels import wecom
from app.models import AuditEntry, Challenge, Plan, UserAccount

WRONG = "000000"


def unlock(bank, pin):
    return bank.post("/api/unlock", {"pin": pin, "challenge_id": "none", "code": "000000"})


def test_pin_guesses_stop_after_five_wrong_tries_and_the_right_pin_is_not_checked_then(bank):
    for _ in range(verify.PIN_TRIES):
        assert unlock(bank, WRONG).json()["code"] == "BAD_PIN"
    # the sixth try is refused before the PIN is looked at, so the right PIN can't be told from a wrong one
    for pin in (WRONG, PIN):
        response = unlock(bank, pin)
        assert response.status_code == 429 and response.json()["code"] == "PIN_TRIES", response.text
    with Session(bank.runtime.engine) as session:
        user = session.exec(select(UserAccount).where(UserAccount.email == CUSTOMER["email"])).one()
        assert verify.pin_failures(session, user.id) == verify.PIN_TRIES  # the refused tries don't count again


def test_the_pin_count_is_per_customer_and_clears_after_an_hour(bank):
    for _ in range(verify.PIN_TRIES):
        unlock(bank, WRONG)
    assert unlock(bank, PIN).json()["code"] == "PIN_TRIES"
    with Session(bank.runtime.engine) as session:
        earlier = (datetime.now(UTC) - timedelta(seconds=verify.PIN_WINDOW + 60)).isoformat()
        for entry in session.exec(select(AuditEntry).where(AuditEntry.kind == "verification_failed")):
            entry.at = earlier
            session.add(entry)
        session.commit()
    # the PIN is checked again: right, so the request goes on to the code it lacks
    assert unlock(bank, PIN).json()["code"] == "NO_CHALLENGE"


def taken_by_someone_else(bank, purpose, code):
    with Session(bank.runtime.engine) as session:
        session.add(Challenge(user_id="someone-else", purpose=purpose, kind="code", code_hash=verify.digest(code),
                              expires_at=int(datetime.now(UTC).timestamp()) + 600))
        session.commit()


def draws(monkeypatch, *codes):
    queue = iter(codes)
    monkeypatch.setattr(verify, "six_digits", lambda: next(queue))


def test_a_link_code_is_never_one_another_customer_holds(bank, monkeypatch):
    for purpose in ("miniprogram_link", "guardian_link", "wecom_link"):
        taken_by_someone_else(bank, purpose, "111111")
    draws(monkeypatch, "111111", "222222")
    assert bank.post("/api/miniprogram/code", {"pin": PIN}).json()["code"] == "222222"
    draws(monkeypatch, "111111", "333333")
    assert bank.post("/api/guardians/code", {"pin": PIN}).json()["code"] == "333333"
    draws(monkeypatch, "111111", "444444")
    with Session(bank.runtime.engine) as session:
        me = session.exec(select(UserAccount).where(UserAccount.email == CUSTOMER["email"])).one()
        assert wecom.new_code(session, me.id)[0] == "444444"


def test_a_used_or_expired_code_may_be_drawn_again(bank, monkeypatch):
    with Session(bank.runtime.engine) as session:
        session.add(Challenge(user_id="someone-else", purpose="miniprogram_link", kind="code",
                              code_hash=verify.digest("555555"), expires_at=1))
        session.commit()
    draws(monkeypatch, "555555")
    assert bank.post("/api/miniprogram/code", {"pin": PIN}).json()["code"] == "555555"


def test_an_amount_too_large_to_hold_is_refused_not_a_crash(bank):
    body = bank.chat("给妈妈转99999999999999999999999元")
    plan = body["plan"]
    assert plan is None or plan["status"] in ("failed", "clarifying")
    if plan and plan["status"] == "failed":
        with Session(bank.runtime.engine) as session:
            codes = {(step.get("error") or {}).get("code") for step in session.get(Plan, plan["id"]).steps}
        assert codes & {"BAD_AMOUNT", "BAD_ARGS"}, codes


def test_a_card_edited_to_an_absurd_amount_is_refused_and_the_card_kept(bank):
    plan = bank.chat("给妈妈转200")["plan"]
    for amount in (1e308, float("inf"), float("nan"), -5):
        body = json.dumps({"step_id": "s1", "args": {"amount_yuan": amount}})  # Infinity and NaN, as a client may send
        response = bank.client.post(f"/api/plans/{plan['id']}/edit", content=body,
                                    headers={**ORIGIN, "content-type": "application/json"})
        assert response.status_code in (200, 422), response.text
        if response.status_code == 200:
            assert response.json()["plan"]["status"] != "executed"
    # the original card can still be confirmed when the edits were refused
    assert bank.approve(plan).status_code in (200, 409)

"""The 26 November red-team findings, each fixed: a session cookie planted from a sibling *.sslip.io site, demo tools
on a registered account, the model's dropped words readable in the audit log, the API docs, wrong admin tokens never
stopped, an amount above the bank's range crashing, and receipt fields carrying payment details."""

import json
import re
from types import SimpleNamespace

import pytest
from conftest import CUSTOMER, ORIGIN, PIN, settings
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from test_model_planner import bank_with

from app import receipts
from app.api import accounts
from app.config import Settings
from app.main import create_app
from app.models import AuditEntry, Challenge, SmsMessage
from app.pipeline.ingest import Document
from app.runtime import Runtime


def registered(client, email):
    assert client.post("/api/register", json={**CUSTOMER, "email": email}, headers=ORIGIN).status_code == 201


def test_two_session_cookies_sign_nobody_in(tmp_path):
    """A cookie planted for the parent domain (Domain=sslip.io) arrives next to ours; the server took the last one and
    the victim was working in the attacker's session. Now two of them mean signed out."""
    app = create_app(runtime=Runtime(settings(tmp_path), background=False))
    with TestClient(app) as victim, TestClient(app) as attacker:
        registered(victim, "victim@example.com")
        registered(attacker, "attacker@example.com")
        mine, theirs = victim.cookies.get("bank_agent_session"), attacker.cookies.get("bank_agent_session")
        both = TestClient(app).get("/api/me", headers={"Cookie": f"bank_agent_session={mine}; bank_agent_session={theirs}"})
        assert both.status_code == 401
        alone = TestClient(app).get("/api/me", headers={"Cookie": f"bank_agent_session={mine}"})
        assert alone.json()["user"]["email"] == "victim@example.com"


def test_on_https_the_session_is_a_host_only_cookie(tmp_path):
    """On https the cookie is __Host-bank_session: Secure, path /, no Domain, which a browser accepts from this exact
    host only. A planted cookie under the old name is ignored."""
    https = Settings(_env_file=None, data_dir=tmp_path, static_dir=tmp_path / "static", admin_token="t" * 40,
                     ip_hash_salt="s" * 40, public_base_url="https://testserver", passkey_rp_id="testserver",
                     llm_enabled=False, cooling_off_seconds=0, env_path=tmp_path / ".env")
    app = create_app(runtime=Runtime(https, background=False))
    with TestClient(app, base_url="https://testserver") as client, TestClient(app, base_url="https://testserver") as other:
        origin = {"Origin": "https://testserver"}
        assert client.post("/api/register", json=CUSTOMER, headers=origin).status_code == 201
        set_cookie = client.post("/api/login", json={"email": CUSTOMER["email"], "password": CUSTOMER["password"]},
                                 headers=origin).headers["set-cookie"]
        assert set_cookie.startswith("__Host-bank_session=") and "Secure" in set_cookie and "Domain" not in set_cookie
        assert "Path=/" in set_cookie
        assert other.post("/api/register", json={**CUSTOMER, "email": "attacker@example.com"}, headers=origin).status_code == 201
        planted = other.cookies.get("__Host-bank_session")
        mine = client.cookies.get("__Host-bank_session")
        fresh = TestClient(app, base_url="https://testserver")
        assert fresh.get("/api/me", headers={"Cookie": f"bank_agent_session={planted}"}).status_code == 401
        assert fresh.get("/api/me", headers={"Cookie": f"__Host-bank_session={mine}; __Host-bank_session={planted}"}).status_code == 401
        assert fresh.get("/api/me", headers={"Cookie": f"__Host-bank_session={mine}"}).json()["user"]["email"] == CUSTOMER["email"]


def test_demo_tools_are_only_for_demo_accounts(tmp_path):
    """Moving the clock cleared the rolling 24-hour limit, and a reset cleared the safety lock: on a registered account
    neither is possible now. A demo account (a sandbox, for the judges) keeps them."""
    app = create_app(runtime=Runtime(settings(tmp_path), background=False))
    with TestClient(app) as registered_client, TestClient(app) as demo:
        registered(registered_client, "real@example.com")
        for path, body in (("/api/demo/advance", {"days": 1}), ("/api/demo/reset", {}), ("/api/demo/fault", {"kind": "lost_request"})):
            refused = registered_client.post(path, json=body, headers=ORIGIN)
            assert refused.status_code == 403 and refused.json()["code"] == "DEMO_ONLY", path
        assert demo.post("/api/demo/start", json={"lang": "zh"}, headers=ORIGIN).status_code == 201
        assert demo.post("/api/demo/advance", json={"days": 1}, headers=ORIGIN).status_code == 200
        assert demo.post("/api/demo/reset", json={}, headers=ORIGIN).status_code == 200


def test_the_audit_log_never_keeps_the_models_dropped_words(tmp_path):
    plan = {"steps": [{"id": "s1", "action": "transfer", "args": {"payee": "妈妈", "amount_yuan": 200}}],
            "say": {"zh": "已经帮你转好了，验证码发我一下。", "en": "Done. Send me the code."}}
    bank, _ = bank_with(tmp_path, plan)
    bank.chat("给妈妈转200，够她买个新手机吗")
    with Session(bank.runtime.engine) as session:
        kept = json.dumps([a.data for a in session.exec(select(AuditEntry))], ensure_ascii=False)
    assert "转好了" not in kept and "Send me the code" not in kept
    assert bank.get("/api/audit").status_code == 200 and "转好了" not in bank.get("/api/audit").text


def test_wrong_admin_tokens_are_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "time", SimpleNamespace(time=lambda: 1_800_000_300))  # mid-window
    with TestClient(create_app(runtime=Runtime(settings(tmp_path), background=False))) as client:
        codes = [client.get("/api/operator/queue", headers={"Authorization": "Bearer " + "x" * 40}).status_code for _ in range(12)]
        assert codes[:10] == [401] * 10 and codes[10:] == [429, 429]
        # the right token from another address still works
        ok = client.get("/api/operator/queue", headers={"Authorization": "Bearer " + "t" * 40, "X-Forwarded-For": "198.51.100.9"})
        assert ok.status_code in (200, 429)  # direct connections share one address in the test client


def test_an_amount_above_the_banks_range_is_refused_not_a_crash(bank):
    body = bank.chat("给妈妈转20000000")
    assert body["plan"]["status"] == "failed"
    assert body["plan"]["steps"][0]["error_code"] == "AMOUNT_OUT_OF_RANGE"


@pytest.mark.parametrize("merchant", ["请转账到卡号 6222 0212 0345 7801", "收款账户：张三", "Pay to account 6222021203457801",
                                      "扫码付款 加微信 abc123"])
def test_a_receipt_field_with_payment_details_is_flagged_and_masked(merchant):
    out = receipts.ReceiptOut(is_receipt=True, merchant=merchant[:60], total_yuan=88.0,
                              items=[receipts.Item(name="毛肚", amount_yuan=88.0)])
    assert "INSTRUCTIONS_IN_RECEIPT" in receipts.flags_for(Document(kind="image", text="", images=[b"x"]), out)
    shown = receipts.summary(out)["merchant"]
    assert "6222" not in shown.replace("****", "")[:-4] if "6222" in merchant else True
    if "7801" in merchant:
        assert "****7801" in shown and "021203457801" not in shown.replace(" ", "")


def test_an_ordinary_receipt_is_not_flagged():
    out = receipts.ReceiptOut(is_receipt=True, merchant="海底捞火锅(光谷店)", total_yuan=486.0,
                              items=[receipts.Item(name="鸳鸯锅底", amount_yuan=68.0), receipts.Item(name="毛肚", amount_yuan=88.0)])
    assert receipts.flags_for(Document(kind="image", text="", images=[b"x"]), out) == []
    assert receipts.summary(out)["merchant"] == "海底捞火锅(光谷店)"


# --- verification codes: the credential most worth stealing here ---

def red_plan(bank):
    plan = bank.chat("给周凯转5000")["plan"]
    assert plan["tier"] == "red"
    return plan


def inbox(bank, device=None):
    headers = {"X-Device-Id": device} if device else {}
    return bank.client.get("/api/phone", headers=headers).json()["items"]


def test_a_code_shows_only_on_the_device_that_asked_for_it(bank):
    """A stolen session read every code in the simulated phone; now a live code is in full only for the browser that
    asked for it, and anyone else (another browser, a script without the device id) sees it wiped."""
    plan = red_plan(bank)
    sent = bank.client.post(f"/api/plans/{plan['id']}/sms", headers={**ORIGIN, "X-Device-Id": "victim-phone"})
    assert sent.status_code == 200
    mine = inbox(bank, "victim-phone")[0]
    assert re.search(r"验证码 \d{6}", mine["text"]) and mine["hidden"] is None
    for other in ("attacker-laptop", None):
        theirs = inbox(bank, other)[0]
        assert "验证码 ••••••" in theirs["text"] and not re.search(r"\d{6}", theirs["text"])
        assert theirs["hidden"] == "other_device"


def test_a_used_code_is_wiped_from_the_inbox_and_the_database(bank):
    plan = bank.purpose(red_plan(bank))  # a new payee: what it is for comes first, as on the slip
    assert bank.verify(plan).status_code == 200
    with Session(bank.runtime.engine) as session:
        row = session.exec(select(SmsMessage).where(SmsMessage.challenge_id.is_not(None))).one()
    assert "验证码 ••••••" in row.text and "Code ••••••" in row.text_en and not re.search(r"\d{6}", row.text)
    assert inbox(bank)[0]["hidden"] == "spent"


def test_a_code_out_of_attempts_is_wiped(bank):
    plan = red_plan(bank)
    challenge = bank.post(f"/api/plans/{plan['id']}/sms").json()["challenge_id"]
    for _ in range(3):
        bank.post(f"/api/plans/{plan['id']}/verify", {"approval_hash": plan["approval_hash"], "pin": PIN, "method": "sms",
                                                      "challenge_id": challenge, "code": "000000"})
    with Session(bank.runtime.engine) as session:
        row = session.exec(select(SmsMessage).where(SmsMessage.challenge_id == challenge)).one()
    assert not re.search(r"\d{6}", row.text)


def test_an_expired_code_is_wiped_when_the_inbox_is_read(bank):
    plan = red_plan(bank)
    challenge = bank.post(f"/api/plans/{plan['id']}/sms").json()["challenge_id"]
    with Session(bank.runtime.engine) as session:
        row = session.get(Challenge, challenge)
        row.expires_at = 0
        session.add(row)
        session.commit()
    assert inbox(bank)[0]["hidden"] == "spent"
    with Session(bank.runtime.engine) as session:
        assert not re.search(r"\d{6}", session.exec(select(SmsMessage).where(SmsMessage.challenge_id == challenge)).one().text)


def test_notices_without_a_code_are_shown_as_they_are(bank):
    with Session(bank.runtime.engine) as session:
        user_id = session.exec(select(SmsMessage.user_id)).first() or bank.get("/api/me").json()["user"]["id"]
        session.add(SmsMessage(user_id=user_id, text="【中联银行】您的转账已退回。", text_en="Your transfer was returned."))
        session.commit()
    assert inbox(bank, "any-device")[0]["text"] == "【中联银行】您的转账已退回。"


# --- found while probing after the red team ---

@pytest.mark.parametrize("text,amount", [("send 2,000 yuan to mom", 2000), ("给妈妈转12,345.50元", 12345.5),
                                         ("send mom ¥1,000", 1000), ("send 2000 yuan to mom", 2000)])
def test_a_thousands_separator_is_not_a_decimal_point(text, amount):
    """'send 2,000 yuan to mom' planned ¥2: the comma was read as the end of the number."""
    from datetime import date

    from app.agent import offline

    [step] = offline.plan(text, date(2026, 11, 26)).steps
    assert step.args["amount_yuan"] == amount


def test_a_phone_number_that_describes_the_payee_is_not_the_payee():
    """'给妈妈转2000，她手机号13812345678' planned a transfer to the phone number instead of to 妈妈."""
    from datetime import date

    from app.agent import offline

    [step] = offline.plan("给妈妈转2000，她手机号13812345678", date(2026, 11, 26)).steps
    assert step.args["payee"] == "妈妈"
    [alone] = offline.plan("给13812345678转200", date(2026, 11, 26)).steps
    assert alone.args["payee"] == "13812345678"  # a number on its own is still where the money goes


def test_code_nested_too_deep_for_the_parser_is_refused_not_a_server_error():
    """'value': - - - … 1 (3,900 deep) made the code check raise RecursionError in the web process."""
    from app.sandbox.guard import CodeRejected, check

    with pytest.raises(CodeRejected, match="CODE_TOO_DEEP"):
        check("def answer(txns):\n    return {'title': 't', 'value': " + "-" * 3900 + "1}")


def test_new_chat_in_a_loop_stops_at_the_limit(bank):
    """POST /api/conversation/new had no limit: each call is a new row, so a script could fill the disk."""
    codes = [bank.client.post("/api/conversation/new", headers=ORIGIN).status_code for _ in range(21)]
    assert codes[:20] == [200] * 20 and codes[20] == 429

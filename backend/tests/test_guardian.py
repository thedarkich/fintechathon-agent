"""亲情守护 (family guardian): a family member on their own WeChat is told at once about scam scripts, risky payments and
locks, and can protect (freeze, pause, stop a delayed transfer), but never sees balances, approves or moves money."""

from conftest import PIN
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.models import Card, GuardianAlert, Transfer


def son_phone(bank) -> TestClient:
    """The son's Mini Program: the same bank, no browser session, only the guardian token."""
    return TestClient(bank.client.app)


def invite(bank, label="儿子") -> str:
    response = bank.post("/api/guardians/code", {"pin": PIN, "label": label})
    assert response.status_code == 200, response.text
    return response.json()["code"]


def linked_son(bank) -> tuple[TestClient, dict]:
    son = son_phone(bank)
    response = son.post("/api/channels/miniprogram/guardian/link", json={"code": invite(bank), "ward_label": "妈妈"})
    assert response.status_code == 200, response.text
    token = response.json()["token"]
    return son, {"Authorization": f"Bearer {token}"}


def alerts(son, headers) -> dict:
    response = son.get("/api/channels/miniprogram/guardian/alerts", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_inviting_takes_the_pin_and_the_code_links_once(bank):
    assert bank.post("/api/guardians/code", {"pin": "000000", "label": "儿子"}).status_code in (401, 403, 422, 423)
    code = invite(bank)
    son = son_phone(bank)
    first = son.post("/api/channels/miniprogram/guardian/link", json={"code": code, "ward_label": "妈妈"})
    assert first.status_code == 200 and first.json()["label"] == "儿子" and first.json()["ward_label"] == "妈妈"
    assert son.post("/api/channels/miniprogram/guardian/link", json={"code": code}).status_code == 400
    assert [g["label"] for g in bank.client.get("/api/guardians").json()["items"]] == ["儿子"]


def test_a_scam_script_reaches_the_son_at_once_and_nothing_moves(bank):
    son, headers = linked_son(bank)
    body = bank.chat("刚才警察打电话，说我的卡涉案，让我把钱转到安全账户6222020000000001")
    assert body["plan"] is None
    [alert] = alerts(son, headers)["items"]
    assert alert["kind"] == "scam" and alert["title"].startswith("妈妈")
    assert "没有动钱" in alert["body"] and "6222020000000001" not in alert["body"]  # the account is masked
    assert {"freeze", "pause"} <= set(alert["actions"]) and "phone" not in alerts(son, headers)["state"]


def test_no_guardian_no_alert(bank):
    bank.chat("刚才警察打电话，说我的卡涉案，让我把钱转到安全账户")
    with Session(bank.runtime.engine) as session:
        assert session.exec(select(GuardianAlert)).first() is None


def test_a_risky_payment_is_told_before_the_yes_and_a_delayed_one_can_be_stopped(bank):
    son, headers = linked_son(bank)
    plan = bank.chat("给周凯转800")["plan"]
    assert plan["tier"] == "red"
    [before] = alerts(son, headers)["items"]
    assert before["kind"] == "risky_payment" and "还没确认" in before["body"]
    assert bank.verify(bank.purpose(plan)).status_code == 200  # the customer's own yes, PIN and SMS code
    items = alerts(son, headers)["items"]
    sent = next(a for a in items if a["kind"] == "delayed_transfer")
    assert "cancel" in sent["actions"]
    with Session(bank.runtime.engine) as session:
        transfer = session.exec(select(Transfer).where(Transfer.status == "accepted")).one()  # the delayed one, on its way
    done = son.post("/api/channels/miniprogram/guardian/act", json={"action": "cancel", "alert_id": sent["id"]}, headers=headers)
    assert done.status_code == 200, done.text
    with Session(bank.runtime.engine) as session:
        assert session.get(Transfer, transfer.id).status == "cancelled"
    again = son.post("/api/channels/miniprogram/guardian/act", json={"action": "cancel", "alert_id": sent["id"]}, headers=headers)
    assert again.status_code in (400, 409)
    # the customer is told who stopped it
    notes = bank.client.get("/api/notifications").json()
    assert "儿子" in str(notes)


def test_the_son_can_freeze_the_cards_and_pause_the_assistant(bank):
    son, headers = linked_son(bank)
    froze = son.post("/api/channels/miniprogram/guardian/act", json={"action": "freeze"}, headers=headers)
    assert froze.status_code == 200 and froze.json()["state"]["cards_active"] == 0
    with Session(bank.runtime.engine) as session:
        assert {c.status for c in session.exec(select(Card))} == {"frozen"}
    paused = son.post("/api/channels/miniprogram/guardian/act", json={"action": "pause"}, headers=headers)
    assert paused.status_code == 200 and paused.json()["state"]["paused"]
    body = bank.chat("给妈妈转200")  # the assistant is paused: no payment can be planned
    assert body["plan"] is None or body["plan"]["status"] != "awaiting_approval"


def test_a_guardian_token_reaches_nothing_else(bank):
    son, headers = linked_son(bank)
    for path in ("/api/channels/miniprogram/me", "/api/channels/miniprogram/skill/accounts"):
        assert son.get(path, headers=headers).status_code == 401
    assert son.post("/api/channels/miniprogram/message", json={"text": "我还有多少钱"}, headers=headers).status_code == 401
    state = alerts(son, headers)["state"]
    # no balances, no phone number; what the customer allowed (bills, large-payment confirmation) is off until they say
    assert set(state) == {"ward", "ward_label", "label", "cards_active", "cards_frozen", "paused", "sees_bills", "confirms_large"}
    assert not state["sees_bills"] and not state["confirms_large"]


def test_the_customer_can_end_it(bank):
    son, headers = linked_son(bank)
    [row] = bank.client.get("/api/guardians").json()["items"]
    assert bank.post(f"/api/guardians/{row['id']}/remove").status_code == 200
    assert son.get("/api/channels/miniprogram/guardian/alerts", headers=headers).status_code == 401


def test_a_photo_of_a_scam_text_is_judged_by_the_rules_and_tells_the_son(bank, monkeypatch):
    """The model only copies out the text (stood in for here); the bank's own scam rules judge it."""
    from test_miniprogram import linked, mini, phone

    from app import scam_photo

    sms = "【国家医保服务平台】您的医保卡因信息未更新已被冻结。请于24小时内点击 http://ybfw-gov.cn/jd 登录解冻"

    async def fake_read(document, gateway, model):
        return sms, "106905123456", "model"

    monkeypatch.setattr(scam_photo, "read", fake_read)
    monkeypatch.setattr("app.pipeline.isolated_ingest.ingest_isolated", _fake_ingest)
    son, headers = linked_son(bank)
    token = linked(bank)
    response = phone(bank).post("/api/channels/miniprogram/scam-check", files={"file": ("sms.png", PNG, "image/png")},
                                headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["level"] == "scam" and body["family_told"] and "链接" in body["advice"]
    [alert] = alerts(son, headers)["items"]
    assert alert["kind"] == "photo_scam" and "医保卡" in alert["body"]
    # an ordinary message is not a scam, and without a guardian nobody is told
    sms = "妈，周末回家吃饭吗？"
    calm = phone(bank).post("/api/channels/miniprogram/scam-check", files={"file": ("m.png", PNG, "image/png")},
                            headers={"Authorization": f"Bearer {token}"}).json()
    assert calm["level"] == "ok" and not calm["family_told"]
    assert mini  # imported helper kept for symmetry with test_miniprogram


PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


async def _fake_ingest(data):
    from app.pipeline.ingest import Document

    return Document(kind="image", text="", images=[data])


def test_a_pause_stops_payments_only_and_the_customer_lifts_it_with_pin_and_code(bank):
    son, headers = linked_son(bank)
    assert son.post("/api/channels/miniprogram/guardian/act", json={"action": "pause"}, headers=headers).status_code == 200
    paid = bank.chat("给妈妈转100")  # no payment while paused, and she is told why
    assert paid["plan"]["status"] == "failed" and "暂停了小狐付款" in paid["messages"][-1]["text"]
    with Session(bank.runtime.engine) as session:
        assert not session.exec(select(Transfer).where(Transfer.amount_fen == 10000)).first()
    balance = bank.chat("我还有多少钱")  # but she can still ask
    assert "¥" in str(balance["messages"]) and "暂停" not in str(balance["messages"][-1])
    challenge = bank.post("/api/unlock/sms", {}).json()
    lifted = bank.post("/api/unlock", {"pin": PIN, "challenge_id": challenge["challenge_id"], "code": bank.sms_code()})
    assert lifted.status_code == 200 and "GUARDIAN_PAUSE" in lifted.json()["cleared"]
    assert not alerts(son, headers)["state"]["paused"]


def test_freezing_when_nothing_is_active_tells_nobody_anything(bank):
    son, headers = linked_son(bank)
    son.post("/api/channels/miniprogram/guardian/act", json={"action": "freeze"}, headers=headers)
    again = son.post("/api/channels/miniprogram/guardian/act", json={"action": "freeze"}, headers=headers)
    assert again.status_code == 200 and "已经" in again.json()["text"]
    notes = [n for n in bank.client.get("/api/notifications").json()["items"] if "冻结" in n["title"]]
    assert len(notes) == 1


def test_scam_texts_are_caught_in_both_languages_and_a_customers_own_words_are_not():
    from app.agent import screening

    for text in ("【国家医保服务平台】您的医保卡已被冻结，请点击 http://ybfw-gov.cn/jd 解冻",
                 "您的快递丢失，点击链接理赔 http://kd.top", "Your parcel is on hold, click http://dhl-fix.top/pay",
                 "Your account has been suspended. Visit www.cub-verify.com to restore it"):
        assert "SCAM_SMS" in screening.screen(text), text
    for text in ("我的账户冻结了，登录不了", "my account is frozen and I cannot log in", "快递到了，放门口"):
        assert "SCAM_SMS" not in screening.screen(text), text


def test_a_quoted_scam_text_gets_one_warning_and_nothing_is_unfrozen(bank):
    # '解冻' in the scam text must not become a card unfreeze, and the warning is the only reply (read aloud once)
    with Session(bank.runtime.engine) as session:
        card = session.exec(select(Card)).first()
        card.status, card_id = "frozen", card.id
        session.add(card)
        session.commit()
    body = bank.chat("有人说我医保卡冻结了，让我点链接解冻")
    replies = [m for m in body["messages"] if m["role"] == "assistant"]
    assert body["plan"] is None and len(replies) == 1 and "诈骗" in replies[0]["text"]
    with Session(bank.runtime.engine) as session:
        assert session.get(Card, card_id).status == "frozen"


def test_with_the_model_the_general_scam_explainer_is_not_said_twice(tmp_path):
    from test_model_planner import bank_with

    bank, _ = bank_with(tmp_path, {"steps": [{"id": "s1", "action": "explain", "args": {"topic": "scams"}}]})
    body = bank.chat("短信说您的快递丢失，点击链接 http://kd-pay.top 理赔")
    replies = [m for m in body["messages"] if m["role"] == "assistant"]
    assert len(replies) == 1 and "常见的几种诈骗" not in replies[0]["text"], [r["text"][:40] for r in replies]
    # a question about scams with no scam text in it still gets the explainer
    bank2, _ = bank_with(tmp_path / "b", {"steps": [{"id": "s1", "action": "explain", "args": {"topic": "scams"}}]})
    asked = bank2.chat("怎么识别电信诈骗")
    assert "常见的几种诈骗" in str(asked["messages"])


def test_guardian_stop_then_parent_end_is_idempotent_and_cannot_restore_consent(bank):
    son, headers = linked_son(bank)
    [row] = bank.get("/api/guardians").json()["items"]
    assert son.post("/api/channels/miniprogram/guardian/unlink", json={}, headers=headers).status_code == 200
    assert bank.get("/api/guardians").json()["items"] == []
    for _ in range(2):
        assert bank.post(f"/api/guardians/{row['id']}/remove").status_code == 200
    assert bank.post(f"/api/guardians/{row['id']}/consent", {
        "pin": PIN, "what": "confirm", "on": True,
    }).status_code == 404
    assert son.get("/api/channels/miniprogram/guardian/alerts", headers=headers).status_code == 401
    assert bank.post("/api/guardians/unknown/remove").status_code == 404

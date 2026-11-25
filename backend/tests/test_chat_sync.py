"""The bank app and the Mini Program share the customer's chats (25 November): a chat typed on the phone was missing
from the website's 助手, and the phone's 历史 was only what that phone kept. Now the bank keeps one list, both sides
show it, and either can carry a chat on."""

from conftest import CUSTOMER, ORIGIN
from fastapi.testclient import TestClient
from sqlmodel import Session
from test_miniprogram import linked, mini, phone

from app.models import Conversation, Plan


def read(bank, token, path, **params):
    return phone(bank).get("/api/channels/miniprogram" + path, params=params, headers={"Authorization": f"Bearer {token}"})


def test_a_chat_typed_in_the_mini_program_shows_on_the_website(bank):
    token = linked(bank)
    sent = mini(bank, "/message", {"text": "最近有什么需要我安排的吗", "new": True}, token).json()
    assert sent["count"] >= 2  # the phone learns how many messages the chat has, so it needn't read it again
    listed = bank.get("/api/conversations").json()["items"]
    assert listed[0]["id"] == sent["conversation"] and listed[0]["via"] == "miniprogram"
    assert listed[0]["title"] == "最近有什么需要我安排的吗"
    # the website opens on the chat used last, wherever it was typed
    opened = bank.get("/api/conversation").json()
    assert opened["conversation_id"] == sent["conversation"]
    assert opened["messages"][0]["text"] == "最近有什么需要我安排的吗"


def test_either_side_carries_the_chat_on(bank):
    token = linked(bank)
    chat = mini(bank, "/message", {"text": "我还有多少钱", "new": True}, token).json()["conversation"]
    bank.conversation = chat
    bank.chat("这个月钱主要花在哪了")  # on the website, in the chat the phone started
    assert bank.conversation == chat
    body = read(bank, token, f"/conversations/{chat}").json()
    mine = [i["text"] for i in body["items"] if i["from"] == "me"]
    assert mine == ["我还有多少钱", "这个月钱主要花在哪了"] and body["count"] == len(
        [i for i in body["items"] if i["from"] == "me"]) + 2  # two answers, one each
    assert all(isinstance(i["ts"], int) and i["ts"] > 0 for i in body["items"])
    assert any(i.get("kind") == "chart" for i in body["items"])  # drawn as the phone draws it
    assert read(bank, token, f"/conversations/{chat}", brief=1).json() == {"conversation": chat, "count": body["count"]}
    # and the phone carries on a chat the website started
    bank.conversation = None
    started = bank.post("/api/conversation/new", {}).json()["conversation_id"]
    bank.conversation = started
    bank.chat("给妈妈转200")
    assert any(c["id"] == started and c["via"] == "app" for c in read(bank, token, "/conversations").json()["items"])
    carried = mini(bank, "/message", {"text": "她最近好吗", "conversation": started}, token).json()["conversation"]
    assert carried == started


def test_a_card_answered_in_the_app_comes_back_closed(bank):
    token = linked(bank)
    sent = mini(bank, "/message", {"text": "给妈妈转200", "new": True}, token).json()
    confirm = next(r for r in sent["replies"] if r["kind"] == "confirm")
    with Session(bank.runtime.engine) as session:
        plan = session.get(Plan, confirm["plan_id"])
        assert bank.approve({"id": plan.id, "approval_hash": plan.approval_hash}).status_code == 200
    items = read(bank, token, f"/conversations/{sent['conversation']}").json()["items"]
    card = next(i for i in items if i.get("kind") == "confirm")
    assert card["closed"] is True and card["good"] is True and card["url"].startswith("http")


def test_taking_a_chat_off_the_list_on_the_phone_takes_it_off_the_website(bank):
    token = linked(bank)
    chat = mini(bank, "/message", {"text": "我还有多少钱", "new": True}, token).json()["conversation"]
    auth = {"Authorization": f"Bearer {token}"}
    assert phone(bank).post(f"/api/channels/miniprogram/conversations/{chat}/hide", headers=auth).json() == {"ok": True}
    assert all(c["id"] != chat for c in bank.get("/api/conversations").json()["items"])
    assert read(bank, token, f"/conversations/{chat}").status_code == 404


def test_only_the_customers_own_chats_are_read(bank):
    """Another customer's chat, or a conversation that isn't a chat (the app's buttons, the simulated WeChat), stays out."""
    token = linked(bank)
    other = TestClient(bank.client.app)
    assert other.post("/api/register", json={**CUSTOMER, "email": "someone.else@example.com"}, headers=ORIGIN).status_code == 201
    theirs = other.post("/api/chat", json={"message": "我还有多少钱", "lang": "zh"}, headers=ORIGIN).json()["conversation_id"]
    assert read(bank, token, f"/conversations/{theirs}").json()["code"] == "CHAT_NOT_FOUND"
    assert all(c["id"] != theirs for c in read(bank, token, "/conversations").json()["items"])
    assert mini(bank, "/message", {"text": "余额", "conversation": theirs}, token).json()["conversation"] != theirs
    with Session(bank.runtime.engine) as session:
        mine = session.get(Conversation, mini(bank, "/message", {"text": "余额", "new": True}, token).json()["conversation"])
        buttons = Conversation(user_id=mine.user_id, kind="screens")
        session.add(buttons)
        session.commit()
        buttons_id = buttons.id
    assert read(bank, token, f"/conversations/{buttons_id}").status_code == 404
    assert read(bank, "x" * 30, "/conversations").status_code == 401

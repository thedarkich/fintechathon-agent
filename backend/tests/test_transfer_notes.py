"""What a payment is for, said in passing, becomes its note: kept with the transfer and its transaction, shown in the
reply and the history, and found again by a question about it ('这个月给妈妈的生活费一共多少')."""

from datetime import date

import pytest

from app.agent import offline

TODAY = date(2026, 11, 21)


def planned(text):
    return [(s.action, (s.args or {}).get("memo") or (s.args or {}).get("note")) for s in offline.plan(text, TODAY).steps]


@pytest.mark.parametrize("text, note", [
    ("send 200 to mom for food", "food"), ("给妈妈转200买菜", "买菜"), ("给妈妈转200当饭钱", "饭钱"),
    ("给张伟转100还饭钱", "饭钱"), ("给房东转3200交房租", "房租"), ("给妈妈转200，备注生活费", "生活费"),
    ("给妈妈转200", None),
])
def test_the_purpose_said_in_passing_is_the_note(text, note):
    assert planned(text) == [("transfer", note)]


@pytest.mark.parametrize("text, note", [
    ("这个月给妈妈的生活费一共多少", "生活费"), ("show my transfers for food", "food"), ("给妈妈的生活费都有哪些记录", "生活费"),
])
def test_a_question_about_money_sent_for_something_searches_by_note(text, note):
    assert planned(text) == [("transactions", note)]


def test_a_question_about_what_is_left_is_not_a_search_by_note():
    assert [a for a, _ in planned("我的话费还剩多少")] != ["transactions"]


def test_a_note_travels_with_the_transfer_and_is_found_again(bank):
    plan = bank.chat("给妈妈转200买菜")["plan"]
    assert "备注“买菜”" in plan["steps"][0]["text"]  # on the card before the yes
    done = bank.approve(plan).json()
    reply = " ".join(m["text"] for m in done["messages"] if m["role"] == "assistant")
    assert "备注：买菜" in reply
    found = bank.chat("给妈妈买菜的钱都有哪些记录")
    text = " ".join(m["text"] for m in found["messages"] if m["role"] == "assistant")
    assert found["plan"]["steps"][0]["action"] == "transactions"
    assert "备注含“买菜”" in text and "¥200.00" in text and "（备注：买菜）" in text


def test_the_seeded_living_expenses_are_found_by_their_note(bank):
    body = bank.chat("给妈妈的生活费都有哪些记录")
    text = " ".join(m["text"] for m in body["messages"] if m["role"] == "assistant")
    assert "生活费" in text and "笔" in text

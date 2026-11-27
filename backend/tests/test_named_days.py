"""A particular day in a spending question (28 November, from the Spending page): 'on november 26 what did I spent my
money on' was answered for all of November by the built-in planner (¥15,842.70 where the calendar said ¥510.50), and
'no I want nov 26 only' got the help text. A day or run of days that is named now becomes those days; look-alikes
(an amount, a month alone, a count) keep their meaning."""

from datetime import date

import pytest

from app.agent import offline

TODAY = date(2026, 11, 28)


@pytest.mark.parametrize("text, first, last", [
    ("on november 26 what did I spent my money on", "2026-11-26", "2026-11-26"),
    ("what did I spend on nov 26", "2026-11-26", "2026-11-26"),
    ("spending on 26 Nov", "2026-11-26", "2026-11-26"),
    ("how much did I spend on the 26th", "2026-11-26", "2026-11-26"),
    ("11月26日花了多少", "2026-11-26", "2026-11-26"),
    ("十一月二十六号都花了什么", "2026-11-26", "2026-11-26"),
    ("26号花了多少钱", "2026-11-26", "2026-11-26"),
    ("2026-11-26 的消费", "2026-11-26", "2026-11-26"),
    ("昨天花了多少", "2026-11-27", "2026-11-27"),
    ("how much did I spend yesterday", "2026-11-27", "2026-11-27"),
    ("spending from nov 20 to 26", "2026-11-20", "2026-11-26"),
    ("from nov 20 to nov 26 how much did I spend", "2026-11-20", "2026-11-26"),
    ("11月20日到26日花了多少", "2026-11-20", "2026-11-26"),
    ("20号到26号一共花了多少", "2026-11-20", "2026-11-26"),
    ("12月5号花了多少", "2025-12-05", "2025-12-05"),        # a day still to come this year is last year's
    ("30号花了多少", "2026-10-30", "2026-10-30"),           # ... and a day of the month still to come, last month's
])
def test_a_named_day_is_the_period(text, first, last):
    steps = offline.plan(text, TODAY).steps
    assert [s.action for s in steps] == ["spending"]
    assert steps[0].args == {"period": "custom", "start": first, "end": last, "category": None}


@pytest.mark.parametrize("text, expected", [
    ("这个月花了多少", {"period": "month", "offset": 0, "category": None}),
    ("上个月钱都花哪了", {"period": "month", "offset": -1, "category": None}),
    ("how much did I spend this month", {"period": "month", "offset": 0, "category": None}),
])
def test_a_month_is_still_a_month(text, expected):
    assert offline.plan(text, TODAY).steps[0].args == expected


@pytest.mark.parametrize("text", ["spent 26 yuan", "I may 3 times", "我在11月给妈妈转200", "nov 31", "2月30号"])
def test_no_day_is_read_where_none_is_named(text):
    assert offline.days_named(text, TODAY) is None


def test_a_day_in_a_list_of_payments():
    steps = offline.plan("11月26日的交易明细", TODAY).steps
    assert [s.action for s in steps] == ["transactions"]
    assert steps[0].args["start"] == "2026-11-26" and steps[0].args["end"] == "2026-11-26"


def spending_card(body):
    return next(c for m in body["messages"] if m["role"] == "assistant" for c in m.get("cards", []) if c["type"] == "spending")


def test_the_day_asked_is_the_day_added_up(bank):
    body = bank.chat("上个月1号花了多少")
    card = spending_card(body)
    assert card["start"] == card["end"]
    month = bank.chat("上个月钱都花哪了")
    assert spending_card(month)["spend_fen"] >= card["spend_fen"]


def test_no_i_want_that_day_only(bank):
    whole = spending_card(bank.chat("这个月钱都花哪了"))
    day = spending_card(bank.chat("no I want the 1st only"))
    assert day["start"] == day["end"] == whole["start"]  # the 1st of the month asked about
    assert day["spend_fen"] <= whole["spend_fen"]
    yesterday = spending_card(bank.chat("只要昨天的"))
    assert yesterday["start"] == yesterday["end"] != day["start"]


@pytest.mark.parametrize("text, first", [
    ("上个月1号花了多少", "2026-10-01"),
    ("这个月5号花了多少", "2026-11-05"),
    ("how much did I spend on the 1st of last month", "2026-10-01"),
])
def test_a_day_of_a_month_said_from_now(text, first):
    assert offline.days_named(text, TODAY) == (date.fromisoformat(first), date.fromisoformat(first))


def test_a_day_of_this_month_still_to_come_is_not_read_as_last_months():
    assert offline.days_named("本月30号花了多少", TODAY) is None

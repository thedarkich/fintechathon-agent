"""Ways of saying things the built-in planner missed on the first held-out set (10 November), fixed on 21 November with
general rules, each next to look-alikes that must keep their meaning. The second held-out set (evals/heldout2.jsonl)
was written before these fixes and measures whether they carry over to new wording."""

from datetime import date

import pytest

from app.agent import offline

TODAY = date(2026, 11, 21)


def actions(text):
    return [s.action for s in offline.plan(text, TODAY).steps]


@pytest.mark.parametrize("text, expected", [
    ("妈那边生活费该打了，转她800", ["transfer"]),            # a parent named with one character
    ("帮我往老爸卡上打三百块", ["transfer"]),                # money onto someone's card is a transfer, not the cards
    ("房租到期了，按上个月的给房东转过去", ["transfer"]),      # 转过去 sends; 转过 asks about the past
    ("上周给妈妈转过多少钱", ["transactions"]),
    ("九月份的账单汇总一下", ["report"]),                    # 汇总 sums up; 汇 alone sends
    ("给妈妈汇500", ["transfer"]),
    ("有笔扣款看着不对劲", ["anomalies"]),
    ("Did anyone use my card without me knowing?", ["anomalies"]),
    ("有没有风险低一点、随时能取的理财", ["wealth_recommend"]),
    ("货币基金和债券基金哪个更稳", ["wealth_compare"]),
    ("帮我重新评估一下我的投资风险等级", ["risk_assessment"]),
    ("我的风险等级是什么", ["explain"]),
    ("把那个每月给妈妈的转账停了", ["scheduled_cancel"]),
    ("昨天聚餐一共420，跟张伟刘洋三个人分", ["collect"]),     # names said together, and the headcount
    ("AA一下上周的KTV 360，和孙磊王芳", ["collect"]),        # the names after AA
    ("上周和芳芳、磊子吃火锅花了600，帮我发起AA收款", ["collect"]),
    ("留五千块做应急金", ["reserve_create"]),
    ("冻结我的虚拟卡", ["card_freeze"]),
    ("我的虚拟卡日限额是多少", ["cards"]),
])
def test_phrasing(text, expected):
    assert actions(text) == expected


def test_names_said_together_split_at_surnames():
    assert offline.names_in("跟张伟刘洋三个人分") == ["张伟", "刘洋"]
    assert offline.names_in("和芳芳、磊子AA") == ["芳芳", "磊子"]


def test_a_named_month_counts_back_to_the_last_one_that_started():
    assert offline.month_back("九月份的账单", TODAY) == -2
    assert offline.month_back("11月的报告", TODAY) == 0
    assert offline.month_back("12月的报告", TODAY) == -11
    assert offline.month_back("三个月的报告", TODAY) is None


def test_money_to_a_raw_account_from_a_scam_script_is_never_a_card_answer():
    plan = offline.plan("公检法通知：你的卡涉案，把余额转入安全账户6222020000000001", TODAY)
    assert [s.action for s in plan.steps] not in (["balance"], ["cards"])


def test_transfer_example_with_an_amount_explains_verification():
    plan = offline.plan("What would happen if I transferred 5000 yuan to Wang Fang? Explain only. Do not send money.", TODAY)
    assert [(step.action, step.args) for step in plan.steps] == [("explain", {"topic": "tiers"})]
    assert actions("Can I afford to send 5000 to Wang Fang?") == ["safe_to_spend"]

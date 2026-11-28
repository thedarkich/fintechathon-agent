"""Charts in the Mini Program's chat (25 November): an answer's figures drawn, every number worked out by the bank's
code (app/charts.py), never by the model. 'Show it as a graph' after an answer draws that answer."""

import re

import pytest
from sqlmodel import Session
from test_miniprogram import linked, mini

from app import charts
from app.models import Plan

QUESTIONS = ["这个月的消费分析", "这个月钱主要花在哪了", "我还有多少钱", "到发工资前还能花多少", "我的理财怎么样",
             "对比一下稳享货币A和安盈短债", "最近一周的交易", "周末晚上8点后喝咖啡花了多少钱", "今年的年度报告",
             "show my spending this month", "What am I paying for every month?"]


def ask(bank, token, text, new=True):
    lang = "en" if text.isascii() else "zh"
    return mini(bank, "/message", {"text": text, "new": new, "lang": lang}, token).json()["replies"]


def all_charts(replies):
    found = [r for r in replies if r["kind"] == "chart"]
    for r in replies:
        found += r.get("charts") or []
    return found


def check_chart(chart):
    """What every chart promises: lengths in 0-100, a split adding up to 100, a summary to read aloud, numbers masked."""
    assert chart["aria"]
    assert chart.get("big") or chart["parts"]
    for part in chart["parts"]:
        if part["type"] == "columns":
            assert len(part["points"]) >= 2 and sum(p["on"] for p in part["points"]) == 1
            assert all(0 <= p["h"] <= 100 for p in part["points"]) and part["from"] and part["to"] and part["peak"]
        elif part["type"] == "bars":
            assert part["rows"] and all(0 <= r["w"] <= 100 and r["show"] and r["color"].startswith("#") for r in part["rows"])
            assert max(r["w"] for r in part["rows"]) == 100 or all(r["w"] == 0 for r in part["rows"])
        elif part["type"] == "split":
            assert len(part["parts"]) >= 2 and sum(s["w"] for s in part["parts"]) == 100
            assert all(s["w"] >= 1 for s in part["parts"])
        elif part["type"] == "progress":
            assert 0 <= part["w"] <= 100 and part["left"] and part["right"].endswith(("%", "已付", "paid"))
        elif part.get("layout") == "records":
            assert part["type"] == "offers" and part["rows"]
            assert all(row["label"] and row["hint"] and (row.get("value") or row.get("detail")) for row in part["rows"])
        else:
            raise AssertionError(part["type"])
    words = str(chart)
    assert not re.search(r"(?<!\d)\d{8,}(?!\d)", words)  # an account number never shows in full


def test_every_answer_with_figures_comes_with_its_chart(bank):
    token = linked(bank)
    for question in QUESTIONS:
        replies = ask(bank, token, question)
        found = all_charts(replies)
        if question.startswith("What am I paying"):  # direct debits need a yes: the chart comes on the result card
            assert any(r["kind"] == "confirm" for r in replies)
            continue
        assert found, (question, replies)
        for chart in found:
            check_chart(chart)


def test_a_report_is_drawn_in_place_of_its_text(bank):
    """'这个月的消费分析': the headline figure with its change, spending by day and by category with what moved; the
    text that said the same is not repeated above it."""
    token = linked(bank)
    replies = ask(bank, token, "这个月的消费分析")
    assert [r["kind"] for r in replies] == ["chart", "link"]
    chart = replies[0]
    assert chart["big"]["value"].startswith("¥") and chart["big"]["label"].endswith("支出（截至今天）")
    assert chart["big"]["change"].startswith(("▲", "▼")) and chart["big"]["tone"] in ("bad", "good")
    days, categories = chart["parts"]
    assert days["type"] == "columns" and days["from"] == "11-01" and days["peak"].startswith("最高")
    assert categories["type"] == "bars" and any(r.get("delta") for r in categories["rows"])
    assert categories["rows"][0]["w"] == 100 and categories["rows"][0]["hint"].endswith("%")


def test_a_sandbox_analysis_keeps_how_it_was_computed(bank):
    token = linked(bank)
    [chart] = [r for r in ask(bank, token, "周末晚上8点后喝咖啡花了多少钱") if r["kind"] == "chart"]
    assert chart["big"]["value"].startswith("¥")
    assert "隔离沙箱" in chart["note"]  # the trust line stays, under the chart
    if chart["parts"] and chart["parts"][0]["type"] == "columns":
        assert chart["parts"][0]["note"] == "只画出有记录的月份。"


def test_a_plan_is_drawn_on_its_confirm_card_before_the_yes_and_after_it(bank):
    """A salary split shows as one bar of its parts before the yes; once confirmed in the bank app, the result card
    draws what was done."""
    token = linked(bank)
    replies = ask(bank, token, "我刚发了8000工资，帮我安排一下这个月的钱，月底还要去上海")
    confirm = next(r for r in replies if r["kind"] == "confirm")
    [preview] = confirm["charts"]
    check_chart(preview)
    [whole] = preview["parts"]
    assert whole["type"] == "split" and preview["big"]["value"] == "¥8,000"
    with Session(bank.runtime.engine) as session:
        plan = session.get(Plan, confirm["plan_id"])
        assert bank.approve({"id": plan.id, "approval_hash": plan.approval_hash}).status_code == 200
    status = bank.client.get(f"/api/channels/miniprogram/plan/{confirm['plan_id']}",
                             headers={"Authorization": f"Bearer {token}"}).json()
    assert status["charts"] == []  # nothing is waiting any more
    [result] = status["results"]
    check_chart(result["chart"])
    assert result["chart"]["parts"][0]["type"] == "split"


def test_a_savings_goal_shows_the_months_to_the_target(bank):
    token = linked(bank)
    confirm = next(r for r in ask(bank, token, "明年6月去日本旅游，要存2万") if r["kind"] == "confirm")
    [preview] = confirm["charts"]
    check_chart(preview)
    [steps] = preview["parts"]  # nothing saved yet: no empty progress bar, just the months to the target
    assert steps["type"] == "columns" and steps["points"][-1]["h"] == 100 and steps["to"] == "2027-06"


@pytest.mark.parametrize("say", ["show as a graph", "用图表显示", "画个图", "能不能做成图表", "make it a chart"])
def test_show_it_as_a_graph_draws_the_last_answer(bank, say):
    token = linked(bank)
    ask(bank, token, "这个月的消费分析")
    redrawn = ask(bank, token, say, new=False)
    [chart] = [r for r in redrawn if r["kind"] == "chart"]
    assert chart["parts"][0]["type"] == "columns"


def test_a_graph_is_never_a_reason_to_pay_again(bank):
    """After a transfer, 'show it as a chart' draws nothing and plans nothing: no second card, no second transfer."""
    token = linked(bank)
    first = ask(bank, token, "给妈妈转200")
    assert any(r["kind"] == "confirm" for r in first)
    again = ask(bank, token, "画个图", new=False)
    assert not any(r["kind"] in ("confirm", "chart") for r in again)
    assert "没有可以画成图的数字" in again[0]["text"]


def test_other_chats_keep_their_text(bank):
    """The simulated WeChat chat and WeCom keep the text and the link into the bank app: only the Mini Program draws."""
    from app.channels import wechat
    from app.models import Message

    accounts = [{"name": "活期账户", "number": "6222021203450428", "fen": 1000},
                {"name": "储蓄账户", "number": "6222021203453392", "fen": 3000}]
    answer = Message(conversation_id="c", role="assistant", text="存款合计 ¥40.00（不含理财）",
                     cards=[{"type": "balances", "accounts": accounts, "total_fen": 4000}])
    assert [r["kind"] for r in wechat.replies([answer], "zh")] == ["text", "link"]
    drawn = wechat.replies([answer], "zh", mini_program=True)
    assert [r["kind"] for r in drawn] == ["chart", "link"]
    [split] = drawn[0]["parts"]
    assert [s["label"] for s in split["parts"]] == ["活期账户 0428", "储蓄账户 3392"]
    assert [s["w"] for s in split["parts"]] == [25, 75]


@pytest.mark.parametrize("values", [[1, 1, 1], [997, 2, 1], [5, 0, 5], [123456, 7, 89, 1000], [1, 99]])
def test_split_widths_add_up_to_a_hundred(values):
    out = charts.widths(values)
    assert sum(out) == 100 and all(w >= 1 for v, w in zip(values, out, strict=True) if v > 0)
    assert all(w == 0 for v, w in zip(values, out, strict=True) if v == 0)


def test_chart_money_is_short():
    assert charts.money(800000) == "¥8,000" and charts.money(31690) == "¥316.90"
    assert charts.signed(-120000) == "−¥1,200" and charts.signed(5) == "+¥0.05"
    assert charts.for_card({"type": "cards", "items": []}, "zh") is None  # a list of cards has nothing to draw
    assert charts.for_card({"type": "balances", "accounts": [], "total_fen": 0}, "en") is None


def test_the_website_gets_the_same_charts(bank):
    """The website draws the bank's charts too: an answer's card carries its chart, and a salary split waiting for
    the yes carries its preview on the plan."""
    body = bank.chat("我还有多少钱")
    card = body["messages"][-1]["cards"][0]
    assert card["type"] == "balances" and card["chart"]["big"]["value"].startswith("¥")
    check_chart(card["chart"])
    plan = bank.chat("我刚发了8000工资，帮我安排一下这个月的钱，月底还要去上海")["plan"]
    [step] = [s for s in plan["steps"] if s["action"] == "month_budget"]
    check_chart(step["chart"])
    assert step["chart"]["parts"][0]["type"] == "split"
    report = bank.chat("这个月的消费分析")["messages"][-1]["cards"][0]
    assert report["type"] == "report" and "chart" not in report  # the website draws its own report chart

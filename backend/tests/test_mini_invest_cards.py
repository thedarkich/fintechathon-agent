"""Modern web results remain visual, actionable and read-only in the native Mini Program."""
import pytest
from sqlmodel import Session, select
from test_miniprogram import linked, mini, phone
from test_stocks import FakeMarket

from app import deposits, market
from app.channels import wechat
from app.models import Message, RiskProfile


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_savings_graph_basis_cta_and_history(tmp_path, lang):
    from test_model_planner import bank_with
    bank, gateway = bank_with(tmp_path, {"steps": [{"id": "s1", "action": "savings_plan", "args": {
        "intent": "goal", "goal": "Trip", "months": 1, "have_yuan": 3000, "monthly_yuan": 2000, "asked": True}}]})
    token = linked(bank)
    text = "请帮我做计划" if lang == "zh" else "Please work out a plan"
    response = mini(bank, "/message", {"text": text, "lang": lang, "new": True}, token)
    assert response.status_code == 200, response.text
    body = response.json()
    drawn = next(r for r in body["replies"] if r["kind"] == "chart" and any(p['type'] == 'line' for p in r['parts']))
    line = next(p for p in drawn["parts"] if p["type"] == "line")
    assert len(line["points"]) == 2 and line["points"][0]["y"] == 0
    assert line["to"] == ("第 1 月" if lang == "zh" else "Month 1")
    assert "5,005" in drawn["big"]["sub"]
    assert any("16,800" in r["text"] for p in drawn["parts"] if p["type"] == "facts" for r in p["rows"])
    options = next(p['rows'] for p in drawn['parts'] if p['type'] == 'offers')
    assert len(options) == 2 and options[0]['actions'][0]['say']
    assert not options[1]['actions']  # a one-year fixed term does not fit a one-month goal
    action = options[0]['actions'][0]
    saved = phone(bank).get("/api/channels/miniprogram/conversations/" + body["conversation"],
                           headers={"Authorization": "Bearer " + token}).json()
    assert any(i.get("kind") == "chart" and i.get("parts") == drawn["parts"] for i in saved["items"])
    # The button only prepares a deposit; approval stays in the bank app under the normal policy tier.
    gateway.reply = {"steps": [{"id": "s1", "action": "deposit_open", "args": {
        "product": "FL01", "amount_yuan": 3000, "name": "Trip"}}]}
    following = mini(bank, "/message", {"text": action["say"], "lang": lang,
                                      "conversation": body["conversation"]}, token).json()["replies"]
    assert any(r["kind"] == "confirm" and r["url"].endswith("/#/confirm/" + r["plan_id"]) for r in following), following


def test_wallet_report_and_shortlist_both_render(bank):
    with Session(bank.runtime.engine) as session:
        investor = session.exec(select(RiskProfile)).one()
        investor.level = 4
        session.add(investor)
        session.commit()
    market.refresh(bank.runtime.engine, FakeMarket(), checks=50, series=50)
    token = linked(bank)
    replies = mini(bank, "/message", {"text": "make a full analyzes of my wallet, suggest me stocks that i can buy",
                                     "lang": "en", "new": True}, token).json()["replies"]
    drawn = [r for r in replies if r["kind"] == "chart"]
    assert any(p["type"] == "columns" for c in drawn for p in c["parts"])
    offers = [r for c in drawn for p in c["parts"] if p["type"] == "offers" for r in p["rows"]]
    assert offers and any("NVDA" in r["label"] for r in offers)
    assert all(r["actions"][1]["url"].startswith("/#/stock/") for r in offers)
    assert not any(r["kind"] == "confirm" for r in replies)


def test_several_cards_in_one_message_and_question_choices_are_not_lost():
    card = {"type": "savings_plan", "intent": "goal", "goal": "Trip", "monthly_fen": 10000,
            "projection": deposits.projection(0, 10000, 2), "basis": ["Account 6222021203457801"],
            "next": {"label": "Review deposit", "say": "open flexible deposit with 100"}}
    question = {"type": "question", "options": [{"value": "bank", "label_en": "At the bank", "label_zh": "银行"}]}
    msg = Message(role="assistant", text="Choose a provider", cards=[card, {"type": "deposits", "held": []}, question])
    replies = wechat.replies([msg], "en", mini_program=True)
    assert len([r for r in replies if r["kind"] == "chart"]) == 2
    assert next(r for r in replies if r["kind"] == "choices")["options"] == [{"label": "At the bank", "say": "1"}]
    assert "6222021203457801" not in str(replies)
    assert "****7801" in str(replies)
    assert "/#/wealth?tab=savings" in str(replies)
    legacy = wechat.replies([msg], "en")
    assert not any(r["kind"] in ("chart", "choices") for r in legacy)
    assert "Reply with a number:" in legacy[0]["text"]


@pytest.mark.parametrize("action,kind", [
    ("fund_list", "Funds & managers"),
    ("invest_plans", "Regular investments"),
    ("savings_products", "Deposit options"),
    ("deposits_list", "Your deposits"),
])
def test_current_investment_reads_have_visual_cards(tmp_path, action, kind):
    from test_model_planner import bank_with
    bank, _ = bank_with(tmp_path, {"steps": [{"id": "s1", "action": action, "args": {}}]})
    token = linked(bank)
    response = mini(bank, "/message", {"text": "show my options please", "lang": "en", "new": True}, token)
    assert response.status_code == 200
    assert any(r["kind"] == "chart" and r.get("title") == kind for r in response.json()["replies"]), response.text


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_compact_message_keeps_complete_masked_answer_and_shared_card_link(lang):
    lines = [f"row {n}" for n in range(16)]
    msg = Message(conversation_id="same-chat", role="assistant", text="\n".join(lines),
                  cards=[{"type": "desk_report"}])
    compact, link = wechat.replies([msg], lang, mini_program=True)
    assert len(compact["text"].splitlines()) < len(lines)
    assert compact["full_text"] == msg.text
    assert link["url"] == "/#/assistant?conversation=same-chat"
    msg.cards = [{"type": "deposits", "held": []}]
    msg.text += "\n" + "1234" * 4
    chart = wechat.replies([msg], lang, mini_program=True)[0]
    assert chart["kind"] == "chart" and chart["full_text"].endswith("****1234")
    assert "1234" * 4 not in str(chart)

"""Things the assistant got wrong in real use on 24 November: a time 'in 30 minutes' (the model only knew the date), an
English message with a Chinese product name answered in Chinese, and 'ok, no need, thanks' answered with the list of
everything the bank can do."""

from app.agent.service import detect_lang


def test_the_reply_language_is_the_one_the_message_is_mostly_in():
    assert detect_lang("buy some 稳享货币A for 1000 yuan", "zh") == "en"  # English with a product name
    assert detect_lang("send 200 to 王秀英", "zh") == "en"
    assert detect_lang("帮我买 Steady Money 1000", "en") == "zh" or detect_lang("帮我买 Steady Money 1000", "en") == "en"
    assert detect_lang("帮我买 Steady Money 1000", "zh") == "zh"  # Chinese with an English name
    assert detect_lang("取消百度网盘SVIP会员", "en") == "zh"
    assert detect_lang("Cancel 百度网盘SVIP", "en") == "en"  # too mixed to tell: the app's language
    assert detect_lang("Cancel 百度网盘SVIP", "zh") == "zh"


def test_thanks_and_no_need_get_a_short_ok_without_asking_the_model(tmp_path):
    from test_model_planner import bank_with

    bank, gateway = bank_with(tmp_path, {"steps": []})
    for text, lang, words in (("ok, no need, thanks", "en", "OK. I'm here whenever you need me."),
                              ("好的谢谢", "zh", "好的，有需要随时叫我。"), ("不用了", "zh", "好的，有需要随时叫我。")):
        bank.conversation = None
        body = bank.chat(text, lang=lang)
        assert body["plan"] is None and body["messages"][-1]["text"] == words, (text, body["messages"][-1]["text"])
    assert gateway.calls == []  # answered by the rules at once


def test_the_model_is_told_the_time_so_in_30_minutes_can_be_worked_out(tmp_path):
    from test_model_planner import bank_with

    bank, gateway = bank_with(tmp_path, {"steps": []})
    bank.chat("send 200 to my mom after 30 minutes", lang="en")
    planning = gateway.calls[0]  # the optional wallet review follows planning
    said = planning["user"]
    assert "Now: " in said and "China time" in said and said.index("Now: ") < said.index("Customer: ")
    assert "{today}" not in planning["system"]  # the system prompt itself carries only the date


def test_a_message_that_turns_into_a_question_does_not_change_the_card(bank):
    first = bank.chat("给妈妈转200")["plan"]
    body = bank.chat("给妈妈转500，算了，先问你个事，现在买什么手机好")
    assert body["plan"] is None or body["plan"]["id"] == first["id"] or body["plan"]["steps"][0]["action"] != "transfer"
    assert bank.get(f"/api/plans/{first['id']}").json()["status"] == "awaiting_approval"  # the first card is untouched


def test_a_step_that_runs_later_says_when_on_the_card_before_the_yes(tmp_path):
    from datetime import datetime, timedelta

    from test_model_planner import bank_with

    from app.clock import CST

    tomorrow = (datetime.now(CST) + timedelta(days=1)).strftime("%Y-%m-%d")
    bank, _ = bank_with(tmp_path, {"steps": [{"id": "s1", "action": "transfer", "args": {"payee": "妈妈", "amount_yuan": 200},
                                              "run_at": f"{tomorrow}T09:00"}]})
    body = bank.chat("明天早上9点给妈妈转200")
    card = next(c for m in body["messages"] for c in (m.get("cards") or []) if c.get("type") == "approval")
    assert card["steps"][0]["text"].startswith("明天 09:00 执行：")
    view = bank.get(f"/api/plans/{body['plan']['id']}").json()
    view = view.get("plan", view)
    assert view["steps"][0]["text"].startswith("明天 09:00 执行：")


def test_a_time_worked_out_from_now_goes_to_the_smart_model():
    from app.agent import router

    for text in ("半小时后给妈妈转200", "2小时后给爸爸转300", "in an hour send dad 100", "send 200 to mom tonight"):
        assert router.choose(text, flags=[], has_history=False, rules_plan=None).tier == router.SMART, text
    assert router.choose("给妈妈转200", flags=[], has_history=False, rules_plan=None).tier == router.QUICK

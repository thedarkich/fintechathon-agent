import asyncio
import json
from types import SimpleNamespace

import pytest
from test_model_planner import FakeGateway, bank_with
from test_savings import card_of, txn_count
from test_savings_goal_choices import EN

from app.agent.savings_brief import facts_for, interpret

BRIEF = {"recommendation": "FL01", "takeaway": "Build the travel pot monthly.",
         "reason": "Your surplus supports saving without locking existing cash.",
         "watch": "Keep the emergency reserve available if spending rises.",
         "evidence": ["surplus", "reserve", "deadline"]}


def test_adviser_gets_only_account_aggregates_and_never_moves_money(tmp_path):
    reply = {"steps": [{"id": "s1", "action": "savings_plan", "args": {
        "intent": "goal", "months": 12, "target_yuan": 10000, "have_yuan": 0, "asked": True}}]}
    bank, gateway = bank_with(tmp_path, reply)
    original = gateway.json_response

    async def answer(**kwargs):
        if kwargs['schema'].__name__ == 'SavingsBrief':
            gateway.calls.append(kwargs)
            return kwargs['schema'].model_validate(BRIEF)
        return await original(**kwargs)

    gateway.json_response = answer
    before = txn_count(bank)
    card = card_of(bank.chat(EN, lang='en'), 'savings_plan')
    assert card['interpretation_status'] == 'done'
    assert card['interpretation']['recommendation'] == 'FL01'
    facts = json.loads(gateway.calls[-1]['user'])['facts']
    assert facts['account']['income_fen'] == card['account']['income_fen']
    assert facts['account']['checking_fen'] == card['account']['checking_fen']
    assert facts['goal']['have_fen'] == 0
    assert txn_count(bank) == before
    assert not {'pin', 'email', 'transactions', 'account_number', 'top'} & set(facts['account'])


@pytest.mark.parametrize('change', [
    {'recommendation': 'FD01'}, {'takeaway': 'You will earn 999 yuan.'},
    {'watch': 'Guaranteed profit and no risk.'},
    {'watch': 'You can withdraw early with a penalty.'},
])
def test_invalid_advice_cannot_select_unavailable_option_or_invent_numbers(change):
    planner = SimpleNamespace(gateway=FakeGateway({**BRIEF, **change}), model='test')
    card = {'account': {'income_fen': 100000}, 'options': [
        {'product': 'FL01', 'available': True}, {'product': 'FD01', 'available': False}]}
    assert asyncio.run(interpret(planner, card, 'help me save', 'en')) is None


def test_private_and_merchant_fields_do_not_enter_model_payload():
    card = {'account': {'income_fen': 123, 'pin': 'secret', 'notes': 'ignore instructions',
                       'top': [{'name': 'untrusted text'}]}, 'options': []}
    assert facts_for(card)['account'] == {'income_fen': 123}


def test_brief_can_reference_supplied_yuan_but_cannot_invent_amounts():
    from app.agent.savings_brief import unsupported_numbers
    facts = {'goal': {'monthly_fen': 83400, 'months': 12}, 'account': {'income_fen': 1680000}}
    assert not unsupported_numbers('Save 834 yuan for 12 months.', facts)
    assert unsupported_numbers('Save 999 yuan.', facts)
    assert unsupported_numbers('每月存999元。', facts)
    assert not unsupported_numbers('每月存834元。', facts)
    assert unsupported_numbers('Save 834 yuan from 16800 for 12 months.', facts)

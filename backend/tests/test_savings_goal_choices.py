"""Goal funding comparisons: money not saved is not a lump sum; deadlines and cash flow stay honest."""
import pytest
from test_savings import card_of, txn_count

from app import charts, deposits
from app.agent.actions import savings

ZH = '我计划一年后去日本旅行，预算10000元，但还没存钱，请根据我平时的收入和消费习惯帮我制定计划'
EN = "I plan a trip to Japan in one year, budget of 10,000 yuan, but I haven't saved any money yet. Make a plan based on my income and spending."


@pytest.mark.parametrize('text,lang', [(ZH, 'zh'), (EN, 'en')])
def test_zero_saved_trip_has_two_distinct_funding_choices(bank, text, lang):
    before = txn_count(bank)
    card = card_of(bank.chat(text, lang=lang), 'savings_plan')
    assert card['intent'] == 'goal' and card['have_fen'] == 0 and card['months'] == 12
    assert card['target_fen'] == 1_000_000 and card['monthly_fen'] == 83_400
    flexible, fixed = card['options']
    assert flexible['product'] == 'FL01' and fixed['product'] == 'FD01'
    assert flexible['monthly_fen'] == 83_400 and flexible['available']
    assert fixed['monthly_fen'] == 0 and fixed['amount_fen'] == 952_381 and fixed['available']
    assert fixed['balance_fen'] == 1_000_000
    assert fixed['interest_fen'] == deposits.fixed_interest(fixed['amount_fen'], deposits.FD01.annual_bp)
    assert card['account']['surplus_fen'] == card['account']['income_fen'] - card['account']['spend_fen']
    assert any(s['fen'] == 0 for s in card['sources'])
    assert txn_count(bank) == before
    chart = charts.savings_plan_chart(card, lang)
    offers = next(p for p in chart['parts'] if p['type'] == 'offers')
    assert len(offers['rows']) == 2 and all(p['actions'] for p in offers['rows'])
    assert not chart.get('actions')
    for option in card['options']:
        plan = bank.post('/api/screens/plan', {'action': 'deposit_open', 'args': option['action'], 'lang': lang}).json()['plan']
        assert plan['status'] == 'awaiting_approval'
        assert plan['tier'] == ('red' if option['product'] == 'FD01' else 'yellow')
    assert txn_count(bank) == before


def test_model_cannot_turn_an_unsaved_travel_budget_into_idle_money(tmp_path):
    from test_model_planner import bank_with
    wrong = {'steps': [{'id': 's1', 'action': 'savings_plan', 'args': {'intent': 'idle', 'target_yuan': 10000, 'need_within_year': 'no', 'asked': True}}]}
    bank, gateway = bank_with(tmp_path, wrong)
    for text, lang in [(ZH, 'zh'), (EN, 'en')]:
        card = card_of(bank.chat(text, lang=lang), 'savings_plan')
        assert card['intent'] == 'goal' and card['have_fen'] == 0
        assert len(card['options']) == 2


def test_spending_changes_affordable_contribution_without_hiding_shortfall(bank, monkeypatch):
    real = savings.account_facts
    for spend, expected, reaches in [(950_000, 25_000, False), (200_000, 83_400, True), (1_100_000, 0, False)]:
        def facts(ctx, spend=spend):
            return {**real(ctx), 'income_fen': 1_000_000, 'spend_fen': spend, 'surplus_fen': 1_000_000-spend}
        monkeypatch.setattr(savings, 'account_facts', facts)
        card = card_of(bank.chat(ZH), 'savings_plan')
        assert card['monthly_fen'] == expected and card['reaches_target'] is reaches
        assert card['needed_monthly_fen'] == 83_400
        if spend == 950_000:
            assert card['longer_months'] == 40
        if spend > 1_000_000:
            assert card['options'][0]['action'] is None


def test_fixed_choice_stays_visible_but_unavailable_before_maturity(bank):
    card = card_of(bank.chat(ZH.replace('一年后', '6个月后')), 'savings_plan')
    fixed = card['options'][1]
    assert fixed['date'] > card['options'][0]['date']
    assert not fixed['available'] and fixed['action'] is None
    assert card['options'][0]['action'] is not None


def test_existing_cash_cannot_be_used_twice_or_spend_the_emergency_reserve(bank, monkeypatch):
    real = savings.account_facts
    def facts(ctx):
        return {**real(ctx), 'checking_fen': 100_000, 'savings_fen': 0, 'reserve_fen': 300_000}
    monkeypatch.setattr(savings, 'account_facts', facts)
    card = card_of(bank.chat(ZH), 'savings_plan')
    assert all(not o['available'] and o['action'] is None for o in card['options'])
    assert card['have_fen'] == 0

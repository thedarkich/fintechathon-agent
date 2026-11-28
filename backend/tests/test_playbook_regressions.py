from datetime import date

import pytest
from test_stocks import prices  # noqa: F401

from app import scam_photo
from app.agent import offline


def test_idle_funds_does_not_match_the_manager_e_fund():
    text = "I have 50,000 yuan of idle funds that I won't need for the next year. Based on my risk tolerance, show me which wealth management products suit me."
    plan = offline.plan(text, date(2026, 11, 28))
    assert plan.steps[0].action == 'wealth_recommend'
    assert plan.steps[0].args['amount_yuan'] == 50000
    assert plan.steps[0].args['horizon_months'] == 12
    assert offline.fund_plan('show me my idle funds', []) is None
    assert offline.fund_plan('show me E Fund funds', []).steps[0].args['manager'] == '易方达基金'


@pytest.mark.parametrize('prefix', ['Your medical insurance card has been frozen.', 'My medical insurance card has been frozen.',
                                   'Your health insurance card is frozen.'])
def test_english_insurance_phishing_is_detected_across_image_line_breaks(prefix):
    assert scam_photo.verdict(prefix + '\nClick https://insurance-unfreeze.example to unfreeze it.')['level'] == 'scam'
    assert scam_photo.verdict('Your medical insurance card has arrived. Keep it somewhere safe.')['level'] == 'ok'


def test_exact_unsaved_trip_wording_is_not_treated_as_idle_cash():
    text = "I'm planning a trip to Japan in a year and expect to need 10,000 yuan, but I haven't started saving specifically for it. Based on my usual income and spending, can you help me figure out how to prepare starting now?"
    plan = offline.plan(text, date(2026, 11, 28))
    assert plan.steps[0].action == 'savings_plan'
    assert plan.steps[0].args['have_yuan'] == 0
    assert plan.steps[0].args['months'] == 12
    assert plan.steps[0].args['target_yuan'] == 10000


@pytest.mark.usefixtures('prices')
def test_each_requested_company_has_its_own_price_history_chart(bank):
    body = bank.chat('Show me the recent stock price trends for NVIDIA and AMD.', lang='en')
    card = next(c for m in body['messages'] for c in m.get('cards', []) if c['type'] == 'market')
    assert {h['symbol'] for h in card['histories']} == {'NVDA', 'AMD'}
    lines = [p for p in card['chart']['parts'] if p['type'] == 'line']
    assert len(lines) == 2
    assert 'Nvidia' in lines[0]['title'] and 'AMD' in lines[1]['title']

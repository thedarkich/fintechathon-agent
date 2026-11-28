"""Advice must use all requested evidence and cash left after existing commitments."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from sqlmodel import Session, select
from test_savings import card_of, txn_count
from test_savings_goal_choices import EN
from test_wallet_adviser import GOOD, insight, install

from app import charts, clock, market
from app.agent import investment_brief, savings_brief, wallet
from app.agent.actions.savings import PlanArgs, account_facts, plan_card, plan_resolve
from app.agent.core import Ctx
from app.agent.planner import PlanOut
from app.models import InvestPlan, SavingsPlan, UserAccount


def test_existing_commitments_reduce_capacity_once_and_are_owner_scoped(bank):
    with Session(bank.runtime.engine) as session:
        user = session.exec(select(UserAccount)).first()
        ctx = Ctx(session=session, user=user, now=clock.now(session, user.id), lang='en')
        before = account_facts(ctx)
        for owner, status, amount in [(user.id, 'active', 100000), (user.id, 'paused', 900000), ('other', 'active', 800000)]:
            session.add(InvestPlan(user_id=owner, status=status, amount_fen=amount, symbol='510300', day=1, next_on='2099-01-01'))
        for owner, status, by, amount in [(user.id, 'active', '2099-01-01', 50000),
                                          (user.id, 'active', '2020-01-01', 700000),
                                          (user.id, 'cancelled', '2099-01-01', 700000),
                                          ('other', 'active', '2099-01-01', 800000)]:
            session.add(SavingsPlan(user_id=owner, reserve_id='test', name='Goal', status=status, by=by,
                                    next_on='2099-01-01', target_fen=9999999, monthly_fen=amount))
        session.commit()
        facts = account_facts(ctx)
        assert facts['spend_fen'] == before['spend_fen']
        assert facts['available_monthly_fen'] == before['available_monthly_fen'] - 150000
        resolved = plan_resolve(ctx, PlanArgs(goal='Japan trip', target_yuan=10000, months=6, asked=True,
                                            extra_monthly_spending_yuan=2000))
        card = plan_card(ctx, resolved, resolved)
        assert card['headroom_fen'] == facts['available_monthly_fen'] - 200000 - card['monthly_fen']
        assert card['capacity_fen'] == max(0, (facts['available_monthly_fen'] - 200000) // 200) * 100
        assert card['account']['spend_fen'] == before['spend_fen']
        assert card['scenario']['available_monthly_fen'] == facts['available_monthly_fen'] - 200000
        snap = wallet.snapshot(ctx)
        assert snap['cashflow']['commitments_fen'] == snap['commitments']['monthly_investing_fen'] + snap['commitments']['monthly_saving_goals_fen']
        bars = next(p for p in charts.savings_plan_chart(card, 'en')['parts'] if p['type'] == 'bars')
        assert bars  # The Mini Program and web use the same after-commitment figures.


def test_savings_funding_does_not_confuse_checking_with_combined_cash(bank):
    card = card_of(bank.chat(EN, lang='en'), 'savings_plan')
    facts = savings_brief.facts_for(card)
    funding = facts['funding']
    assert funding['combined_liquid_fen'] == card['account']['checking_fen'] + card['account']['savings_fen']
    assert funding['combined_after_reserve_and_bills_fen'] == max(0, funding['combined_liquid_fen'] - card['reserve_fen'] - card['account']['due_fen'])
    assert funding['reserve_basis'] == 'combined_current_and_savings'
    assert funding['payment_account'] == 'current_account'


@pytest.mark.parametrize('reader', [savings_brief, investment_brief])
def test_specialized_advice_repairs_numbers_once_without_changing_evidence(reader):
    from test_savings_brief import BRIEF
    good = BRIEF if reader is savings_brief else {
        'takeaway': 'Keep room for essential expenses.', 'reason': 'Your cash buffer and concentration matter alongside price trends.',
        'watch': 'Past returns do not establish future performance.', 'evidence': ['cash']}

    class Gateway:
        enabled = True

        def __init__(self):
            self.calls = []

        async def json_response(self, **kw):
            self.calls.append(kw)
            return {**good, 'reason': 'You have 99999999 available.'} if len(self.calls) == 1 else good
    gateway = Gateway()
    card = {'account': {'income_fen': 100000}, 'options': [{'product': 'FL01', 'available': True}],
            'fit': {'checks': [{'code': 'CASH_BUFFER', 'ok': True, 'left_fen': 100000, 'floor_fen': 50000}]}}
    answer = asyncio.run(reader.interpret(SimpleNamespace(gateway=gateway, model='test'), card, 'Help me plan', 'en'))
    assert answer and len(gateway.calls) == 2
    assert gateway.calls[0]['user'] == gateway.calls[1]['user']
    assert '99999999' not in json.dumps(answer)


@pytest.mark.parametrize('pick,risk,allowed', [('bank', 3, True), ('jeweller', 4, True), ('invented', 4, False), ('bank', 2, False)])
def test_gold_advice_accepts_only_offered_suitable_channels(pick, risk, allowed):
    class Gateway:
        async def json_response(self, **kw):
            return {**GOOD, 'pick': pick}
    snap = {'risk': {'level': risk}, 'cashflow': {}, 'buffer': {}, 'commitments': {}}
    cards = [{'type': 'gold', 'offers': [{'code': 'bank'}, {'code': 'jeweller'}]}]
    result = asyncio.run(wallet.interpret(SimpleNamespace(gateway=Gateway(), model='test'), snap, cards, [], 'Compare gold channels', 'en'))
    assert (result is not None) is allowed


def test_large_transfer_does_not_invent_a_new_recipient():
    class Gateway:
        def __init__(self):
            self.calls = 0

        async def json_response(self, **kw):
            self.calls += 1
            return {**GOOD, 'takeaway': 'This new recipient requires caution.'}
    gateway = Gateway()
    snap = {'risk': {'level': 4}, 'cashflow': {}, 'buffer': {}, 'commitments': {}}
    operation = {'action': 'transfer', 'tier': 'red', 'new_payee_flagged': False}
    result = asyncio.run(wallet.interpret(SimpleNamespace(gateway=gateway, model='test'), snap, [], [operation], 'Send money', 'en'))
    assert result is None and gateway.calls == 2
    operation['new_payee_flagged'] = True
    assert asyncio.run(wallet.interpret(SimpleNamespace(gateway=gateway, model='test'), snap, [], [operation], 'Send money', 'en'))


def test_investment_advice_distinguishes_product_risk_from_existing_holdings():
    class Gateway:
        async def json_response(self, **kw):
            payload = json.loads(kw['user'])
            context = payload['investment_context']
            assert context == [{'action': 'stock_buy', 'product_risk_level': 4, 'current_same_risk_pct': 0}]
            assert payload['funding']['checking_alone_covers_reserve_and_bills'] is False
            assert payload['funding']['checking_after_reserve_and_bills_fen'] == -10000
            assert payload['funding']['combined_after_reserve_and_bills_fen'] == 590000
            assert payload['funding']['payment_account'] == 'checking'
            assert payload['funding']['checking_can_cover_requested_debits'] is True
            return GOOD
    snap = {'risk': {'level': 4}, 'cashflow': {}, 'commitments': {},
            'balances': {'checking_fen': 280000, 'liquid_fen': 880000},
            'buffer': {'estimated_reserve_fen': 290000, 'due_before_payday_fen': 0},
            'investments': {'by_risk': [{'level': 3, 'pct': 50.2}]}}
    operation = {'action': 'stock_buy', 'figures': {'risk_level': 4, 'level': 4, 'fen': 100000}}
    assert asyncio.run(wallet.interpret(SimpleNamespace(gateway=Gateway(), model='test'), snap, [], [operation], 'Buy a share', 'en'))


def test_comparison_interpreter_receives_both_stocks_in_one_call(bank):
    from test_stocks import FakeMarket
    market.refresh(bank.runtime.engine, FakeMarket(), checks=50, series=50)
    gateway = install(bank)
    original = gateway.json_response

    async def answer(**kw):
        if kw['schema'] is PlanOut:
            return PlanOut.model_validate({'steps': [
                {'id': 's1', 'action': 'market_analysis', 'args': {'symbol': 'NVDA'}},
                {'id': 's2', 'action': 'market_analysis', 'args': {'symbol': 'AMD'}},
            ]})
        return await original(**kw)
    gateway.json_response = answer
    before = txn_count(bank)
    body = bank.chat('Compare Nvidia and AMD and explain both trends using my wallet', lang='en')
    assert insight(body)['interpretation_status'] == 'done'
    advice = [c for c in gateway.calls if c['schema'] is wallet.WalletBrief]
    assert len(advice) == 1
    payload = json.loads(advice[0]['user'])
    analyses = [r for r in payload['results'] if r['type'] == 'market_analysis']
    assert {r['facts']['symbol'] for r in analyses} == {'NVDA', 'AMD'}
    assert all(r['facts']['quote']['price'] > 0 and r['facts']['history']['available'] for r in analyses)
    assert txn_count(bank) == before

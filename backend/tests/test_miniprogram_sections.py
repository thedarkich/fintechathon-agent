import pytest
from test_miniprogram import linked, phone
from test_savings import txn_count
from test_stocks import FakeMarket

from app import market
from app.api.miniprogram_skill import SECTIONS


@pytest.mark.parametrize('lang', ['zh', 'en'])
def test_native_service_sections_are_authenticated_reads(bank, lang):
    market.refresh(bank.runtime.engine, FakeMarket(), checks=50, series=50)
    client = phone(bank)
    prefix = '/api/channels/miniprogram/skill/sections/'
    assert client.get(prefix + 'cards').status_code == 401
    headers = {'Authorization': 'Bearer ' + linked(bank)}
    before = txn_count(bank)
    for section in SECTIONS:
        response = client.get(prefix + section, params={'lang': lang, 'symbol': 'AMD'}, headers=headers)
        assert response.status_code == 200, (section, response.text)
        data = response.json()
        assert data.get('chart') or data.get('text'), section
        if section == 'cards':
            part = data['chart']['parts'][0]
            assert part['layout'] == 'bank_cards' and data['text'] == ''
            by_tail = {row['value']: row for row in part['rows']}
            debit = by_tail['•••• 0428']
            assert debit['limit'] == '¥20,000' and debit['active'] and 'ATM' in debit['channels']
            assert debit['state'] == ('正常' if lang == 'zh' else 'active')
            assert by_tail['•••• 8831']['limit'] == '¥3,000'
            assert all('id' not in row and 'expires' not in row for row in by_tail.values())
        if section == 'history':
            rows = data['chart']['parts'][0]['rows']
            assert rows and all(row['hint'] and row['label'] and '¥' in row['value'] for row in rows)
        if section == 'markets':
            assert 'AMD' in str(data['chart'])
            destinations = {s['code']: s['detail'] for s in data['symbols']}
            assert destinations['510300'] == '/fund/510300' and destinations['NVDA'] == '/stock/NVDA'
            assert destinations['SPX'] == ''
    assert client.get(prefix + 'transfer', headers=headers).status_code == 404
    assert txn_count(bank) == before


def test_alert_card_preserves_message_time_and_masks_embedded_numbers():
    from app.channels import wechat
    from app.models import Message

    card = {"type": "notifications", "items": [{"title": "Reminder", "body": "Account 12345678901234",
                                               "at": "2026-11-27T17:31:01"}]}
    reply = wechat.replies([Message(role="assistant", text="Reminder", cards=[card])], "en", mini_program=True)
    rows = reply[0]["parts"][0]["rows"]
    assert rows == [{"label": "Reminder", "detail": "Account ****1234", "hint": "2026-11-27 17:31"}]
    assert wechat.native_chart({"type": "notifications", "items": []}, "en") is None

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
        if section == 'markets':
            assert 'AMD' in str(data['chart'])
            destinations = {s['code']: s['detail'] for s in data['symbols']}
            assert destinations['510300'] == '/fund/510300' and destinations['NVDA'] == '/stock/NVDA'
            assert destinations['SPX'] == ''
    assert client.get(prefix + 'transfer', headers=headers).status_code == 404
    assert txn_count(bank) == before

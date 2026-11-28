"""Everything the Markets and Invest pages show, named the ways a customer would (the name on the page, its English
name, its ticker or code, a short alias), reaches the right action: the price, a purchase, a plan, a comparison.
'帮我比较一下纳指ETF和沪深300ETF' was once answered 'no product 纳指ETF', 'TSM现在多少钱' showed the balance and
'嘉实沪深300ETF怎么样' listed 嘉实's funds, so this walks the whole catalogue rather than a few examples."""

from datetime import date

import pytest
from sqlmodel import Session, delete, select
from test_stocks import PRICES, FakeMarket, texts

from app import deposits, gold, market
from app.agent import offline
from app.agent.actions.funds import shelf_lookup
from app.agent.resolve import find_product
from app.bank.seed import RETIRED
from app.models import RateBucket, WealthProduct

TODAY = date(2026, 11, 28)
SHELF = [i for i in market.CATALOGUE if i.manager]
STOCKS = [i for i in market.CATALOGUE if i.kind == "stock"]
NOT_UNDERSTOOD = ("没有找到", "办不了", "没听懂", "不是本行", "didn't follow", "No product matches", "isn't one of")


def zh(i: market.Instrument) -> str:
    """The name as the page shows it; a weak one ('苹果') with the market word a customer would add."""
    return i.name if i.name not in i.weak else i.name + "股票"


def steps(text: str) -> list[tuple[str, dict]]:
    return [(s.action, s.args) for s in offline.plan(text, TODAY).steps]


def symbols_in(args: dict) -> list[str]:
    return args.get("symbols") or [args.get("symbol")]


@pytest.mark.parametrize("i", market.CATALOGUE, ids=lambda i: i.symbol)
def test_every_name_the_page_shows_finds_the_instrument(i):
    for name in (i.name, i.name_en, i.symbol, *i.aliases):
        assert market.lookup(name) is i, name


@pytest.mark.parametrize("i", market.CATALOGUE, ids=lambda i: i.symbol)
def test_asking_how_an_instrument_is_doing_gets_its_price(i):
    for text in (f"{zh(i)}怎么样", f"{zh(i)}今天涨了吗", f"how is {i.name_en} doing today", f"{i.symbol}现在多少钱"):
        planned = steps(text)
        assert planned and planned[0][0] == "market_quote" and i.symbol in symbols_in(planned[0][1]), (text, planned)


@pytest.mark.parametrize("i", [i for i in market.CATALOGUE if i.kind != "index"], ids=lambda i: i.symbol)
def test_buying_or_asking_about_an_instrument_names_that_one(i):
    wanted = [(f"{zh(i)}能买吗", "market_analysis")]
    wanted += [(f"买1000元{zh(i)}", "fund_buy"), (f"每月定投500元{zh(i)}", "invest_plan_create")] if i.manager else \
        [(f"买10股{zh(i)}", "stock_buy")]
    for text, action in wanted:
        planned = steps(text)
        assert planned and planned[0][0] == action and planned[0][1].get("symbol") == i.symbol, (text, planned)


@pytest.mark.parametrize("a, b", list(zip(SHELF, SHELF[1:] + SHELF[:1], strict=True)), ids=lambda i: i.symbol)
def test_any_two_shelf_funds_can_be_compared(a, b):
    assert shelf_lookup(a.name) is a and shelf_lookup(a.name_en) is a
    planned = steps(f"比较一下{a.name}和{b.name}")
    assert planned and planned[0][0] == "fund_compare" and set(planned[0][1]["symbols"]) == {a.symbol, b.symbol}, planned


@pytest.mark.parametrize("a, b", list(zip(STOCKS, STOCKS[1:], strict=False)), ids=lambda i: i.symbol)
def test_two_shares_named_together_are_both_priced(a, b):
    planned = steps(f"比较一下{zh(a)}和{zh(b)}")
    assert planned and planned[0][0] == "market_quote" and {a.symbol, b.symbol} <= set(planned[0][1]["symbols"]), planned


def test_a_word_that_only_sounds_like_a_share_is_still_not_one():
    assert not steps("买苹果") or steps("买苹果")[0][0] not in ("stock_buy", "market_quote")
    assert not market.find("今天想吃苹果") and not market.find("腾讯视频会员续费")
    assert market.find("Meta怎么样") and not market.find("meta analysis of the paper")
    assert not market.find("取消订阅：京东商城 Apple iPad、WPS超级会员 自动续费") and not market.find("Amazon Prime续费")


def test_gold_and_deposits_are_found_by_the_names_the_page_shows():
    for p in gold.PROVIDERS:
        assert steps(f"买10克{p.name}")[0][0] == "gold_buy", p.name
    assert steps("黄金现在多少钱一克")[0][0] == "gold_quote"
    for product in (deposits.FD01, deposits.FL01):
        name = next(v for v in vars(product).values() if isinstance(v, tuple))[0]
        assert steps(f"{name}利率多少")[0][0] == "savings_products", name


def ask(bank, text):
    """One chat message; the walk sends dozens, so the per-customer message limit (a real control) is reset between them."""
    with Session(bank.runtime.engine) as session:
        session.exec(delete(RateBucket))
        session.commit()
    return bank.chat(text)


def price_every_instrument(monkeypatch):
    """A made-up price for each instrument, in each source's own format."""
    at = {"us": "2026-11-25 16:00:02", "hk": "2026/11/26 15:11:23", "cn": "20261126155906"}
    for i in market.CATALOGUE:
        if i.symbol not in PRICES:
            full = f"{i.symbol}.OQ" if i.market == "us" else i.symbol
            monkeypatch.setitem(PRICES, i.symbol, (i.name, full, 10.5, 10.0, at[i.market], None))


def test_every_instrument_gets_an_answer_in_the_chat(bank, monkeypatch):
    price_every_instrument(monkeypatch)
    market.refresh(bank.runtime.engine, FakeMarket(), checks=80, series=40)
    for i in market.CATALOGUE:
        body = ask(bank, f"{zh(i)}怎么样")
        said = texts(body)
        assert body["plan"] and not any(w in said for w in NOT_UNDERSTOOD), (i.symbol, said)


def test_every_bank_product_is_found_bought_compared_and_redeemed_by_its_name(bank):
    with Session(bank.runtime.engine) as session:
        products = list(session.exec(select(WealthProduct).where(WealthProduct.code.not_in(RETIRED))))
        for p in products:
            for name in (p.name, p.name_en, p.code):
                assert find_product(session, name).value.code == p.code, name
    for a, b in zip(products, products[1:], strict=False):
        planned = steps(f"比较一下{a.name}和{b.name}")
        assert planned and planned[0][0] == "wealth_compare", planned
    for p in products:
        planned = steps(f"买1000元{p.name}")
        assert planned and planned[0][0] == "wealth_subscribe" and planned[0][1]["product"], (p.name, planned)
        assert steps(f"赎回{p.name}")[0][0] == "wealth_redeem", p.name
        assert not any(w in texts(ask(bank, f"买1000元{p.name}")) for w in NOT_UNDERSTOOD), p.name

"""Shares, funds and indices through the bank's partner broker (中联银行 × 合作券商 · 银证直连): real prices, demo money.

- market_quote (green): a price, the day's change, the market cap and a chart, from app/market.py. Code writes every
  figure; the model only names what was asked about, and never says what to buy.
- stock_positions (green): what the customer holds at the broker, valued at the latest checked price.
- stock_buy (red): the money moves from the current account to the broker by bank-broker transfer (银证转账) and the
  shares are bought, on one card, with the PIN and an SMS code. Only on a price that two sources agree on, read in the
  last 15 minutes; only at or below the customer's risk level; A-shares and Shanghai funds in lots of 100. When the
  market is closed the demo fills at the last close and says so.
- stock_sell (yellow, red at a loss): the shares are sold and the money comes back to the current account.

Hong Kong shares are shown but not traded: buying them from the mainland goes through Stock Connect (港股通), which
has its own conditions. The partner broker is simulated; the prices are real; the money is the demo bank's.
"""

import hashlib
import re
import time
from typing import Annotated, Literal

from pydantic import Field
from sqlmodel import select

from app import clock, indicators, market, market_alerts, market_analysis
from app.agent import compliance
from app.agent.actions.knowledge import safe_run
from app.agent.actions.wealth import LEVEL, holdings_run, profile
from app.agent.core import Action, Args, Ask, Ctx, Refuse, register
from app.bank import ledger
from app.bank.demo_prune import DEMO_DOMAIN
from app.investing import practice
from app.market import BY_SYMBOL, CHECKER, GROUPS, MARKET, SOURCE
from app.models import (
    BankAccount,
    Holding,
    MarketWatch,
    PriceAlert,
    StockDisclosure,
    StockPosition,
    StockTrade,
)
from app.money import to_fen, yuan

PERIOD_DAYS = {"5d": 7, "1m": 31, "3m": 92, "6m": 183, "1y": 366}
PERIOD = {"5d": ("近一周", "past week"), "1m": ("近一个月", "past month"), "3m": ("近三个月", "past 3 months"),
          "6m": ("近半年", "past 6 months"), "1y": ("近一年", "past year")}
GROUP_WORDS = {"美股": "us", "us": "us", "us market": "us", "wall street": "us", "华尔街": "us", "港股": "hk",
               "hk": "hk", "hong kong market": "hk", "a股": "cn", "大盘": "cn", "a-shares": "cn", "china market": "cn"}
FEE_BP = 3  # the demo partner's commission: 0.03%, at least ¥5
FEE_MIN_FEN = 500
PARTNER = ("合作券商", "the partner broker")
STOCK_WARNING = ("股市有风险，入市需谨慎。", "The stock market carries risk. Invest with care.")
DEMO_NOTE = ("演示：合作券商为模拟，行情为真实数据，资金为演示资金。",
             "Demo: the partner broker is simulated; the prices are real and the money is demo money.")
HK_NOTE = ("真实环境中，内地居民买港股需要开通港股通；演示账户已开通，按港元价格和汇率以人民币结算。",
           "In real life a mainland resident buys Hong Kong shares through Stock Connect; it is open on demo accounts, "
           "settled in yuan at the Hong Kong dollar price and rate.")


def hk_open(ctx: Ctx) -> bool:
    """港股通 is open on the one-click demo accounts, so a Hong Kong share can be bought on stage; a registered account
    has it closed and sees the prices only."""
    return ctx.user.email.endswith(DEMO_DOMAIN) or practice(ctx.user)


def can_trade(ctx: Ctx, instrument: market.Instrument) -> bool:
    return instrument.kind != "index" and (instrument.market != "hk" or hk_open(ctx))


# listed funds that hold STAR or ChiNext shares move within ±20% like those shares (the source has shown them up more
# than 10% in a session)
WIDE_LIMIT_FUNDS = {"588000", "159915"}


def limit_pct(instrument: market.Instrument) -> int | None:
    """An A-share's daily price limit (涨跌幅限制): ±20% on ChiNext (300, 301) and STAR (688) and for the funds that hold
    them, ±10% on the main boards and for other listed funds; other markets have none."""
    if instrument.market != "cn" or instrument.kind == "index":
        return None
    if instrument.kind == "stock":
        return 20 if instrument.symbol.startswith(("300", "301", "688")) else 10
    return 20 if instrument.symbol in WIDE_LIMIT_FUNDS else 10


def lot_words(instrument: market.Instrument) -> tuple[str, str]:
    hk = instrument.market == "hk"
    return (f"{'港股' if hk else 'A股和场内基金'}按手买卖，1手={instrument.lot}股。",
            f"{'Hong Kong shares' if hk else 'A-shares and Shanghai funds'} trade in lots of {instrument.lot}.")


US_NOTE = ("真实环境中，内地居民投资美股需通过合规跨境渠道（如 QDII 基金）。",
           "For real, mainland residents invest in US shares through approved cross-border channels such as QDII funds.")
NAMES_ZH = "英伟达、AMD、苹果、微软、特斯拉、标普500、纳斯达克、腾讯控股、贵州茅台、宁德时代、纳指ETF 等"
NAMES_EN = "Nvidia, AMD, Apple, Microsoft, Tesla, the S&P 500, Nasdaq, Tencent, Moutai, CATL, the Nasdaq-100 ETF and more"


def name_of(ctx: Ctx, q: dict) -> str:
    return q["name"] if ctx.lang == "zh" else q["name_en"]


def label(ctx: Ctx, q: dict) -> str:
    name = name_of(ctx, q)
    return name if q["kind"] == "index" or name == q["symbol"] else f"{name} {q['symbol']}"


def money_of(q: dict) -> str:
    return market.price_text(q["price"], q["currency"], q["kind"])


def instrument_or_refuse(ctx: Ctx, name: str) -> market.Instrument:
    found = market.lookup(name)
    if found is None:
        raise Refuse("SYMBOL_NOT_FOUND", f"没有找到“{name}”的行情。可以查：{NAMES_ZH}。",
                     f"No market data for “{name}”. You can ask about {NAMES_EN}.")
    return found


def live_quote(ctx: Ctx, instrument: market.Instrument, *, trade: bool) -> dict:
    q = market.quote(ctx.session, instrument)
    if q is None:
        raise Refuse("MARKET_UNAVAILABLE", "行情暂时读不到，请稍后再试。", "Market prices can't be read right now. Try again shortly.")
    if trade and not (q["fresh"] and q["checked"] and q["fx"] and q["fx_checked"]):
        # never trade on a price that is old or that a second source hasn't confirmed
        raise Refuse("PRICE_UNCHECKED", f"{name_of(ctx, q)}的最新价格还没和第二个数据源核对上，为了不按错误的价格成交，现在不下单，请稍后再试。",
                     f"The latest price of {name_of(ctx, q)} hasn't been confirmed by a second source yet, so no order is "
                     "placed on it. Try again shortly.")
    return q


def state_line(ctx: Ctx, q: dict) -> str:
    when = market.time_text(q["at"], q["market"], ctx.lang)
    where = MARKET[q["market"]][0 if ctx.lang == "zh" else 1]
    if q["open"]:
        return ctx.t(f"数据时间：{when}，{where}交易中。", f"As of {when}; the {where} is open.")
    return ctx.t(f"数据时间：{when}，{where}休市中，显示的是最近一次收盘价。", f"As of {when}; the {where} is closed, so this is the last close.")


def source_line(ctx: Ctx, items: list[dict]) -> str:
    checked = all(q["checked"] for q in items)
    return ctx.t(f"行情来自{SOURCE[0]}" + (f"，已与{CHECKER[0]}核对" if checked else "，第二个数据源暂未核对") + "。仅供参考，不构成投资建议。",
                 f"Prices from {SOURCE[1]}" + (f", checked against {CHECKER[1]}" if checked else "; not yet confirmed by a second source")
                 + ". For information only, not investment advice.")


# --- prices ---


class QuoteArgs(Args):
    symbols: list[Annotated[str, Field(min_length=1, max_length=30)]] = Field(min_length=1, max_length=6)
    period: Literal["5d", "1m", "3m", "6m", "1y"] = "1m"


def quote_resolve(ctx: Ctx, args: QuoteArgs) -> dict:
    found: list[str] = []
    missing: list[str] = []
    for name in args.symbols:
        group = GROUP_WORDS.get(name.strip().lower())
        items = [BY_SYMBOL[s] for s in GROUPS[group]] if group else [i] if (i := market.lookup(name)) else []
        if not items:
            missing.append(name)
        for instrument in items:
            if instrument.symbol not in found:
                found.append(instrument.symbol)
    if not found:
        instrument_or_refuse(ctx, missing[0])
    return {"symbols": found[:6], "period": args.period, "missing": missing}


def quote_run(ctx: Ctx, r: dict) -> dict:
    items = [q for s in r["symbols"] if (q := market.quote(ctx.session, BY_SYMBOL[s])) is not None]
    if not items:
        raise Refuse("MARKET_UNAVAILABLE", "行情暂时读不到，请稍后再试。", "Market prices can't be read right now. Try again shortly.")
    histories = [{"symbol": q["symbol"], "points": market.series(ctx.session, BY_SYMBOL[q["symbol"]], PERIOD_DAYS[r["period"]])}
                 for q in items]
    return {"items": items, "period": r["period"], "missing": r["missing"],
            "series": histories[0], "histories": histories}


def quote_line(ctx: Ctx, q: dict) -> str:
    cap = market.cap_text(q["market_cap"], q["currency"], ctx.lang)
    move = f"{q['change_pct']:+.2f}%"
    return ctx.t(f"{label(ctx, q)}：{money_of(q)}，日涨跌 {move}" + (f"，市值约 {cap}" if cap else "") + "。",
                 f"{label(ctx, q)}: {money_of(q)}, {move} on the day" + (f", market cap about {cap}" if cap else "") + ".")


def quote_reply(ctx: Ctx, r: dict, res: dict) -> str:
    items = res["items"]
    lines = [quote_line(ctx, q) for q in items]
    points = res["series"]["points"]
    if len(points) >= 2:
        first, last = points[0][1], points[-1][1]
        span = PERIOD[res["period"]][0 if ctx.lang == "zh" else 1]
        lines.append(ctx.t(f"{name_of(ctx, items[0])}{span}{'上涨' if last >= first else '下跌'} {abs(last - first) / first * 100:.1f}%（按收盘价）。",
                           f"{name_of(ctx, items[0])} is {'up' if last >= first else 'down'} {abs(last - first) / first * 100:.1f}% over the {span} (closing prices)."))
    lines.append(state_line(ctx, items[0]))
    if res["missing"]:
        lines.append(ctx.t(f"没有找到：{'、'.join(res['missing'])}。", f"Not found: {', '.join(res['missing'])}."))
    lines.append(source_line(ctx, items))
    return "\n".join(lines)


register(Action(
    name="market_quote", args=QuoteArgs,
    help="Real share, fund or index prices with a chart: symbols = names as the customer said them (英伟达, AMD, 标普500, 腾讯, "
         "茅台, 美股 for the US indices), period 5d|1m|3m|6m|1y. Never say whether to buy.",
    resolve=quote_resolve, run=quote_run,
    describe=lambda ctx, r: ctx.t("查询行情", "Look up market prices"), reply=quote_reply,
    card=lambda ctx, r, res: {"type": "market", **res},
    examples=["英伟达股价多少", "AMD和英伟达今天怎么样", "标普500最近一年走势", "how is Nvidia doing"],
))


# --- what the customer holds ---


def positions(ctx: Ctx) -> list[StockPosition]:
    return list(ctx.session.exec(select(StockPosition).where(StockPosition.user_id == ctx.user.id, StockPosition.shares > 0)))


def position_view(ctx: Ctx, p: StockPosition) -> dict:
    instrument = BY_SYMBOL.get(p.symbol)
    q = market.quote(ctx.session, instrument) if instrument else None
    value = round(p.shares * q["price"] * q["fx"] * 100) if q and q["fx"] else None
    return {"symbol": p.symbol, "name": instrument.name if instrument else p.symbol, "name_en": instrument.name_en if instrument else p.symbol,
            "shares": p.shares, "cost_fen": p.cost_fen, "value_fen": value, "gain_fen": value - p.cost_fen if value is not None else None,
            "price": q["price"] if q else None, "currency": q["currency"] if q else None, "kind": q["kind"] if q else "stock",
            "change_pct": q["change_pct"] if q else None, "at": q["at"] if q else None, "market": q["market"] if q else None}


def positions_run(ctx: Ctx, r: dict) -> dict:
    items = [position_view(ctx, p) for p in positions(ctx)]
    valued = [i for i in items if i["value_fen"] is not None]
    return {"items": items, "value_fen": sum(i["value_fen"] for i in valued), "cost_fen": sum(i["cost_fen"] for i in valued),
            "gain_fen": sum(i["gain_fen"] for i in valued)}


def portfolio_run(ctx: Ctx) -> dict:
    """Everything invested, in one view: the bank's own products and the shares at the partner broker. They stay two
    accounts (a bank in China may not trade shares itself), but the customer sees one total, split by risk level, and
    how much of it sits above their own risk level."""
    from app import gold as gold_prices
    from app.agent.actions.funds import bank_positions
    from app.agent.actions.gold import positions_run as gold_run

    products = holdings_run(ctx, {})
    shares = positions_run(ctx, {})
    held_gold = gold_run(ctx)
    bank_funds = bank_positions(ctx)
    holdings = []
    for item in products["items"]:
        holdings.append({"channel": "product", "code": item["code"], "name": item["name"],
                         "level": item["risk_level"], "value_fen": item["value_fen"]})
    for item in bank_funds["items"]:
        holdings.append({"channel": "fund", "code": item["symbol"], "name": item["name"],
                         "level": item["risk"], "value_fen": item["value_fen"]})
    for item in shares["items"]:
        instrument = BY_SYMBOL.get(item["symbol"])
        holdings.append({"channel": "broker", "code": item["symbol"], "name": name_of(ctx, item),
                         "level": instrument.risk if instrument else None, "value_fen": item["value_fen"]})
    for item in held_gold["items"]:
        holdings.append({"channel": "gold", "code": item["provider"], "name": name_of(ctx, item),
                         "level": gold_prices.RISK, "value_fen": item["value_fen"]})
    holdings.sort(key=lambda h: (h["value_fen"] is None, -(h["value_fen"] or 0), h["channel"], h["code"]))
    risk: dict[int, int] = {}
    for holding in holdings:
        if holding["level"] and holding["value_fen"] is not None:
            level = holding["level"]
            risk[level] = risk.get(level, 0) + holding["value_fen"]
    total = products["value_fen"] + shares["value_fen"] + held_gold["value_fen"] + bank_funds["value_fen"]
    level = products["profile_level"]
    return {"value_fen": total, "gain_fen": products["gain_fen"] + shares["gain_fen"] + held_gold["gain_fen"] + bank_funds["gain_fen"],
            "funds": {"value_fen": bank_funds["value_fen"], "gain_fen": bank_funds["gain_fen"], "count": len(bank_funds["items"])},
            "gold": {"value_fen": held_gold["value_fen"], "gain_fen": held_gold["gain_fen"], "grams": held_gold["grams"],
                     "count": len(held_gold["items"])},
            "products": {"value_fen": products["value_fen"], "gain_fen": products["gain_fen"], "count": len(products["items"])},
            "shares": {"value_fen": shares["value_fen"], "gain_fen": shares["gain_fen"], "count": len(shares["items"]),
                       "unpriced": sum(1 for i in shares["items"] if i["value_fen"] is None)},
            "holdings": holdings,
            "by_risk": [{"level": k, "value_fen": v, "pct": round(v / total * 100, 1) if total else 0.0}
                        for k, v in sorted(risk.items()) if v],
            "profile_level": level,
            "above_profile_fen": sum(v for k, v in risk.items() if level and k > level)}


def positions_reply(ctx: Ctx, r: dict, res: dict) -> str:
    if not res["items"]:
        return ctx.t(f"你在{PARTNER[0]}还没有持仓。可以问我某只股票的行情，或说“买10股英伟达”。" + DEMO_NOTE[0],
                     f"You hold nothing at {PARTNER[1]} yet. Ask about a share's price, or say “buy 10 Nvidia shares”. " + DEMO_NOTE[1])
    lines = [ctx.t(f"你在{PARTNER[0]}的持仓（按最新价格）：", f"What you hold at {PARTNER[1]} (latest prices):")]
    for i in res["items"]:
        name = i["name"] if ctx.lang == "zh" else i["name_en"]
        if i["value_fen"] is None:
            lines.append(ctx.t(f"· {name} {i['shares']} 股，暂无行情", f"· {name}: {i['shares']} shares, no price now"))
            continue
        pct = i["gain_fen"] / i["cost_fen"] * 100 if i["cost_fen"] else 0
        lines.append(ctx.t(f"· {name} {i['shares']} 股，市值 {yuan(i['value_fen'])}，盈亏 {yuan(i['gain_fen'])}（{pct:+.2f}%）",
                           f"· {name}: {i['shares']} shares, worth {yuan(i['value_fen'])}, {yuan(i['gain_fen'])} ({pct:+.2f}%)"))
    lines.append(ctx.t(f"合计市值 {yuan(res['value_fen'])}，成本 {yuan(res['cost_fen'])}，盈亏 {yuan(res['gain_fen'])}。",
                       f"Worth {yuan(res['value_fen'])} in all, cost {yuan(res['cost_fen'])}, {yuan(res['gain_fen'])} gain or loss."))
    lines.append(ctx.t(STOCK_WARNING[0] + DEMO_NOTE[0], STOCK_WARNING[1] + " " + DEMO_NOTE[1]))
    return "\n".join(lines)


register(Action(
    name="stock_positions", args=Args,
    help="The customer's shares and funds at the partner broker, valued at the latest prices (我的股票, my stocks).",
    resolve=lambda ctx, a: {}, run=positions_run,
    describe=lambda ctx, r: ctx.t("查看股票持仓", "Show share holdings"), reply=positions_reply,
    card=lambda ctx, r, res: {"type": "stock_positions", **res},
    examples=["我的股票怎么样了", "show my stocks"],
))


# --- buying and selling ---


def fee(fen: int) -> int:
    return max(FEE_MIN_FEN, fen * FEE_BP // 10_000)


class BuyArgs(Args):
    symbol: str = Field(min_length=1, max_length=30)
    shares: int | None = Field(default=None, ge=1, le=1_000_000)
    amount_yuan: float | None = Field(default=None, gt=0)
    risk_ack: str | None = Field(default=None, max_length=32)  # set only by the disclosure card's own button


DISCLOSURE = (
    "首次买股票前，请阅读风险揭示：\n1. 股票价格可能大幅波动，可能损失部分或全部本金；\n2. 过去的走势和任何技术指标都不代表未来；\n"
    "3. 银行不提供买卖建议，买不买、买多少由你自己决定；\n4. 交易由合作券商完成，资金经你本人名下的银证转账划转；\n"
    "5. 演示环境：合作券商为模拟，行情为真实数据，资金为演示资金。",
    "Before your first share, please read the risk disclosure:\n1. Share prices can swing widely; you can lose part or all "
    "of what you put in.\n2. Past prices and indicators don't predict the future.\n3. The bank gives no buy or sell advice; "
    "whether and how much is your decision.\n4. Trades are done by the partner broker; money moves by bank-broker transfer "
    "in your own name.\n5. Demo: the partner broker is simulated; the prices are real and the money is demo money.")


def disclosure_token(ctx: Ctx) -> str:
    """What the disclosure card's 'accept' button carries: tied to this plan, so neither the model nor a message can
    supply it in advance ('我已阅读风险揭示' in a message accepts nothing)."""
    return hashlib.sha256(f"{ctx.plan.id if ctx.plan else ''}:{ctx.user.id}:stock-risk".encode()).hexdigest()[:16]


def tradable(ctx: Ctx, instrument: market.Instrument) -> None:
    if instrument.kind == "index":
        raise Refuse("NOT_TRADABLE", f"{instrument.name}是指数，本身不能买；可以买跟踪它的基金，比如 SPY（标普500ETF）或 513100（纳指ETF）。",
                     f"{instrument.name_en} is an index and can't be bought itself; funds that track it can, such as SPY "
                     "(S&P 500) or 513100 (Nasdaq-100).")
    if instrument.market == "hk" and not hk_open(ctx):
        raise Refuse("HK_CONNECT_NEEDED", f"{instrument.name}是港股。内地买港股要通过港股通，需要另外开通（有资产和经验要求），"
                                          "演示账户还没有开通，可以先看行情。",
                     f"{instrument.name_en} trades in Hong Kong. From the mainland that goes through Stock Connect, which has "
                     "its own conditions and isn't open on this demo account; the prices can still be shown.")


def suitability(ctx: Ctx, instrument: market.Instrument) -> int:
    p = profile(ctx)
    if practice(ctx.user):
        return p.level if p else 0
    if p is None or (ctx.today - clock.to_date(p.assessed_at)).days > 365:
        raise Refuse("NEEDS_ASSESSMENT", "买股票前需要完成（或更新）风险测评。", "Please complete (or renew) your risk assessment before buying shares.")
    if instrument.risk > p.level:
        level = LEVEL[p.level]
        raise Refuse("NOT_SUITABLE",
                     f"{instrument.name}风险等级 R{instrument.risk}，高于你的测评结果 {level[0]}，按适当性要求不能买。"
                     "单只股票波动大；跟踪整个指数的基金（如 SPY、513100，R3）分散一些。",
                     f"{instrument.name_en} is rated R{instrument.risk}, above your {level[1]} profile, so it can't be bought "
                     "(suitability rule). A single share swings a lot; funds that track a whole index (SPY, 513100, R3) spread it.")
    return p.level


def buy_resolve(ctx: Ctx, args: BuyArgs) -> dict:
    instrument = instrument_or_refuse(ctx, args.symbol)
    tradable(ctx, instrument)
    level = suitability(ctx, instrument)
    first = ctx.session.get(StockDisclosure, ctx.user.id) is None
    if first and args.risk_ack != disclosure_token(ctx):
        raise Ask("risk_ack", DISCLOSURE[0], DISCLOSURE[1],
                  [{"value": disclosure_token(ctx), "label_zh": "我已阅读并接受", "label_en": "I've read it and accept"}])
    q = live_quote(ctx, instrument, trade=True)
    each_fen = q["price"] * q["fx"] * 100
    shares = args.shares
    if shares is None and args.amount_yuan is not None:
        shares = int(to_fen(args.amount_yuan) // (each_fen * instrument.lot)) * instrument.lot
        if shares <= 0:
            raise Refuse("BELOW_ONE_LOT", f"按现在的价格，{yuan(to_fen(args.amount_yuan))} 不够买{'一手（100股）' if instrument.lot > 1 else '一股'}。",
                         f"At today's price {yuan(to_fen(args.amount_yuan))} isn't enough for {'one lot of 100' if instrument.lot > 1 else 'one share'}.")
    if shares is None:
        lot = ctx.t(*lot_words(instrument)) if instrument.lot > 1 else ""
        raise Ask("shares", f"买多少股？现在每股约 {money_of(q)}。{lot}", f"How many shares? One is about {money_of(q)} now. {lot}".strip())
    if shares % instrument.lot:
        raise Refuse("LOT_SIZE", f"{lot_words(instrument)[0]}请买 {instrument.lot} 的整数倍。", lot_words(instrument)[1])
    cost = round(shares * each_fen)
    charge = fee(cost)
    if ledger.checking(ctx.session, ctx.user.id).balance_fen < cost + charge:
        raise Refuse("INSUFFICIENT_FUNDS", "活期余额不够这笔买入。", "Not enough in the current account for this purchase.")
    return {"symbol": instrument.symbol, "name": instrument.name, "name_en": instrument.name_en, "market": instrument.market,
            "kind": instrument.kind, "currency": q["currency"], "price": q["price"], "fx": q["fx"], "shares": shares,
            "cost_fen": cost, "fee_fen": charge, "fen": cost + charge, "open": q["open"], "at": q["at"],
            "risk_level": instrument.risk, "level": level, "disclosure_accepted": first,
            "change_pct": q["change_pct"], "limit_pct": limit_pct(instrument)}


def trade_terms(ctx: Ctx, r: dict) -> str:
    q = {"price": r["price"], "currency": r["currency"], "kind": r["kind"]}
    rate = "" if r["currency"] == "CNY" else ctx.t(f"，汇率 {r['fx']:.4f}", f", rate {r['fx']:.4f}")
    closed = "" if r["open"] else ctx.t("；现在休市，演示按最近收盘价成交", "; the market is closed, so the demo fills at the last close")
    limit = r.get("limit_pct")
    at_limit = ""
    if limit and abs(r.get("change_pct") or 0) >= limit - 0.05:
        up = (r.get("change_pct") or 0) > 0
        at_limit = ctx.t(f"；今天已{'涨停' if up else '跌停'}（涨跌幅限制 ±{limit}%），真实市场里这个价格可能排队买不到",
                         f"; it is limit-{'up' if up else 'down'} today (±{limit}% daily limit), and at this price a real order may not fill")
    return ctx.t(f"每股 {money_of(q)}{rate}{closed}{at_limit}", f"at {money_of(q)} a share{rate}{closed}{at_limit}")


def buy_describe(ctx: Ctx, r: dict) -> str:
    name = r["name"] if ctx.lang == "zh" else r["name_en"]
    return ctx.t(f"从活期经银证转账划入{PARTNER[0]}，买入 {name}（R{r['risk_level']}）{r['shares']} 股，{trade_terms(ctx, r)}，"
                 f"金额 {yuan(r['cost_fen'])}，佣金 {yuan(r['fee_fen'])}，共 {yuan(r['fen'])}",
                 f"Move {yuan(r['fen'])} from the current account to {PARTNER[1]} and buy {r['shares']} shares of {name} "
                 f"(R{r['risk_level']}) {trade_terms(ctx, r)}: {yuan(r['cost_fen'])} plus {yuan(r['fee_fen'])} commission")


def buy_run(ctx: Ctx, r: dict) -> dict:
    plan_id = ctx.plan.id if ctx.plan else None
    if r.get("disclosure_accepted") and ctx.session.get(StockDisclosure, ctx.user.id) is None:
        ctx.session.add(StockDisclosure(user_id=ctx.user.id, accepted_at=clock.iso(ctx.now), plan_id=plan_id))
    return record_buy(ctx, r, plan_id)


def record_buy(ctx: Ctx, r: dict, plan_id: str | None, memo: tuple[str, str] = ("", "")) -> dict:
    """The money to the broker and the shares into the account: a purchase the customer confirmed, now or as a 定投 day."""
    txn = ledger.debit(ctx.session, ledger.checking(ctx.session, ctx.user.id), r["fen"], when=ctx.now, kind="wealth",
                       counterparty=ctx.t(f"{PARTNER[0]}（银证转账）", "Partner broker (bank-broker transfer)"),
                       memo=ctx.t(f"{memo[0]}买入 {r['name']} {r['shares']} 股", f"{memo[1]}Buy {r['shares']} {r['name_en']}"),
                       category="wealth", plan_id=plan_id)
    row = ctx.session.exec(select(StockPosition).where(StockPosition.user_id == ctx.user.id, StockPosition.symbol == r["symbol"])).first()
    if row is None:
        row = StockPosition(user_id=ctx.user.id, symbol=r["symbol"], shares=0, cost_fen=0, opened_at=clock.iso(ctx.now))
    row.shares += r["shares"]
    row.cost_fen += r["fen"]
    row.updated_at = clock.iso(ctx.now)
    ctx.session.add(row)
    ctx.session.add(StockTrade(user_id=ctx.user.id, symbol=r["symbol"], side="buy", shares=r["shares"], price=r["price"],
                               currency=r["currency"], fx=r["fx"], amount_fen=r["cost_fen"], fee_fen=r["fee_fen"],
                               at=clock.iso(ctx.now), plan_id=plan_id))
    return {"txn_id": txn.id, "shares": row.shares, "fen": r["fen"]}


def buy_compensate(ctx: Ctx, r: dict, res: dict) -> dict:
    row = ctx.session.exec(select(StockPosition).where(StockPosition.user_id == ctx.user.id, StockPosition.symbol == r["symbol"])).first()
    if row is not None:
        row.shares -= r["shares"]
        row.cost_fen -= r["fen"]
        ctx.session.add(row)
    ledger.credit(ctx.session, ledger.checking(ctx.session, ctx.user.id), r["fen"], when=ctx.now, kind="refund",
                  counterparty=ctx.t(PARTNER[0], "Partner broker"), memo=ctx.t("买入撤销", "Purchase reversed"), category="wealth")
    return {"refunded": True}


register(Action(
    name="stock_buy", args=BuyArgs,
    help="Buy shares or a listed fund through the partner broker with demo money (checked price, risk level, lots of 100 for "
         "A-shares). symbol (as the customer said it), shares or amount_yuan. Only when the customer asks to buy a named one.",
    resolve=buy_resolve, run=buy_run, describe=buy_describe,
    reply=lambda ctx, r, res: ctx.t(f"已买入 {r['name']} {r['shares']} 股，扣款 {yuan(res['fen'])}，现共持有 {res['shares']} 股。"
                                    + STOCK_WARNING[0] + DEMO_NOTE[0] + (US_NOTE[0] if r["market"] == "us" else HK_NOTE[0] if r["market"] == "hk" else ""),
                                    f"Bought {r['shares']} shares of {r['name_en']} for {yuan(res['fen'])}; you now hold {res['shares']}. "
                                    + STOCK_WARNING[1] + " " + DEMO_NOTE[1] + (" " + US_NOTE[1] if r["market"] == "us" else " " + HK_NOTE[1] if r["market"] == "hk" else "")),
    rule="R_STOCK_BUY", compensate=buy_compensate,
    examples=["买10股英伟达", "用5000块买纳指ETF", "buy 5 shares of AMD"],
))


class SellArgs(Args):
    symbol: str = Field(min_length=1, max_length=30)
    shares: int | None = Field(default=None, ge=1, le=1_000_000)


def sell_resolve(ctx: Ctx, args: SellArgs) -> dict:
    instrument = instrument_or_refuse(ctx, args.symbol)
    row = ctx.session.exec(select(StockPosition).where(StockPosition.user_id == ctx.user.id, StockPosition.symbol == instrument.symbol)).first()
    if row is None or row.shares <= 0:
        raise Refuse("NO_POSITION", f"你没有持有{instrument.name}。", f"You don't hold any {instrument.name_en}.")
    shares = row.shares if args.shares is None else args.shares
    if shares > row.shares:
        raise Refuse("OVER_POSITION", f"你只持有 {row.shares} 股{instrument.name}。", f"You hold only {row.shares} shares of {instrument.name_en}.")
    if shares % instrument.lot and shares != row.shares:
        raise Refuse("LOT_SIZE", *lot_words(instrument))
    q = live_quote(ctx, instrument, trade=True)
    proceeds = round(shares * q["price"] * q["fx"] * 100)
    charge = min(fee(proceeds), proceeds)
    cost_part = round(row.cost_fen * shares / row.shares)
    return {"symbol": instrument.symbol, "name": instrument.name, "name_en": instrument.name_en, "market": instrument.market,
            "kind": instrument.kind, "currency": q["currency"], "price": q["price"], "fx": q["fx"], "shares": shares,
            "proceeds_fen": proceeds, "fee_fen": charge, "fen": proceeds - charge, "cost_part_fen": cost_part,
            "loss_fen": max(cost_part - (proceeds - charge), 0), "open": q["open"], "at": q["at"]}


def sell_describe(ctx: Ctx, r: dict) -> str:
    name = r["name"] if ctx.lang == "zh" else r["name_en"]
    loss = ctx.t(f"。按现在的价格卖出会亏 {yuan(r['loss_fen'])}", f". Selling now loses {yuan(r['loss_fen'])}") if r["loss_fen"] else ""
    return ctx.t(f"在{PARTNER[0]}卖出 {name} {r['shares']} 股，{trade_terms(ctx, r)}，扣除佣金 {yuan(r['fee_fen'])} 后 {yuan(r['fen'])} 经银证转账回到活期{loss}",
                 f"Sell {r['shares']} shares of {name} at {PARTNER[1]} {trade_terms(ctx, r)}; {yuan(r['fen'])} after "
                 f"{yuan(r['fee_fen'])} commission comes back to the current account{loss}")


def sell_run(ctx: Ctx, r: dict) -> dict:
    plan_id = ctx.plan.id if ctx.plan else None
    row = ctx.session.exec(select(StockPosition).where(StockPosition.user_id == ctx.user.id, StockPosition.symbol == r["symbol"])).first()
    row.cost_fen -= r["cost_part_fen"]
    row.shares -= r["shares"]
    row.updated_at = clock.iso(ctx.now)
    ctx.session.add(row)
    ledger.credit(ctx.session, ledger.checking(ctx.session, ctx.user.id), r["fen"], when=ctx.now, kind="wealth",
                  counterparty=ctx.t(f"{PARTNER[0]}（银证转账）", "Partner broker (bank-broker transfer)"),
                  memo=ctx.t(f"卖出 {r['name']} {r['shares']} 股", f"Sell {r['shares']} {r['name_en']}"), category="wealth", plan_id=plan_id)
    ctx.session.add(StockTrade(user_id=ctx.user.id, symbol=r["symbol"], side="sell", shares=r["shares"], price=r["price"],
                               currency=r["currency"], fx=r["fx"], amount_fen=r["proceeds_fen"], fee_fen=r["fee_fen"],
                               at=clock.iso(ctx.now), plan_id=plan_id))
    return {"fen": r["fen"], "left": row.shares}


register(Action(
    name="stock_sell", args=SellArgs,
    help="Sell shares held at the partner broker; the money comes back to the current account. symbol, shares (omit = all).",
    resolve=sell_resolve, run=sell_run, describe=sell_describe,
    reply=lambda ctx, r, res: ctx.t(f"已卖出 {r['name']} {r['shares']} 股，{yuan(res['fen'])} 已回到活期。" + DEMO_NOTE[0],
                                    f"Sold {r['shares']} shares of {r['name_en']}; {yuan(res['fen'])} is back in the current account. " + DEMO_NOTE[1]),
    # selling below cost makes a loss real, and urging someone to cash out is a common scam step: that needs PIN and code
    rule=lambda ctx, r: "R_STOCK_SELL_AT_LOSS" if r.get("loss_fen") else "Y_STOCK_SELL",
    examples=["卖掉英伟达", "卖出5股AMD", "sell my Nvidia shares"],
))


# --- what a move means, and whether buying fits this customer ---


class AnalysisArgs(Args):
    symbol: str = Field(min_length=1, max_length=30)
    shares: int | None = Field(default=None, ge=1, le=1_000_000)
    amount_yuan: float | None = Field(default=None, gt=0)


def money_held(ctx: Ctx) -> tuple[int, dict[str, int]]:
    """Everything the customer has in the bank (accounts, funds, shares), and each share's value."""
    accounts = ctx.session.exec(select(BankAccount).where(BankAccount.user_id == ctx.user.id, BankAccount.status == "open"))
    funds = ctx.session.exec(select(Holding).where(Holding.user_id == ctx.user.id))
    shares = {p.symbol: v for p in positions(ctx) if (v := position_view(ctx, p)["value_fen"]) is not None}
    return sum(a.balance_fen for a in accounts) + sum(h.value_fen for h in funds) + sum(shares.values()), shares


class ShortlistArgs(Args):
    budget_yuan: float | None = Field(default=None, gt=0)


def shortlist_run(ctx: Ctx, r: dict) -> dict:
    cash = safe_run(ctx, {})
    available = max(0, cash["left_fen"] - market_analysis.CASH_FLOOR_FEN)
    if r.get("budget_fen") is not None:
        available = min(available, r["budget_fen"])
    result = {"available_fen": available, "items": [], "reason": ""}
    investor = profile(ctx)
    if not investor or (ctx.today - clock.to_date(investor.assessed_at)).days > 365:
        result["reason"] = ctx.t("请先更新风险测评，再筛选个股。", "Complete or renew your risk assessment to screen individual stocks.")
        return result
    result["level"] = investor.level
    eligible = [i for i in market.CATALOGUE if i.kind == "stock" and can_trade(ctx, i) and i.risk <= investor.level]
    if not eligible:
        result["reason"] = ctx.t(f"在售个股均超出你的 C{investor.level} 风险等级。", f"No available individual stocks fit your C{investor.level} risk profile.")
        return result
    assets, held = money_held(ctx)
    priced = 0
    for instrument in eligible:
        try:
            q = live_quote(ctx, instrument, trade=True)
        except Refuse:
            continue
        priced += 1
        cost = round(instrument.lot * q["price"] * q["fx"] * 100)
        total = cost + fee(cost)
        fit = market_analysis.fit(investor.level, instrument.risk, cost, assets, held.get(instrument.symbol, 0), cash["left_fen"] - fee(cost))
        if total <= available and fit["ok"]:
            result["items"].append({"symbol": instrument.symbol, "name": name_of(ctx, q), "shares": instrument.lot,
                                    "total_fen": total, "risk": instrument.risk, "open": q["open"],
                                    "time": market.time_text(q["at"], instrument.market, ctx.lang)})
    result["items"].sort(key=lambda item: (item["total_fen"], item["symbol"]))
    result["items"] = result["items"][:3]
    if not result["items"]:
        result["reason"] = (ctx.t("暂时没有已核对的行情，可稍后再查。", "No verified quotes are available yet. Try again shortly.") if not priced else
                            ctx.t("已核价的个股中，没有一手同时满足预算和持仓集中度要求。", "No verified minimum lot fits both your budget and concentration limit."))
    return result


def shortlist_reply(ctx: Ctx, r: dict, res: dict) -> str:
    if not res["items"]:
        return res["reason"]
    rows = [ctx.t(f"扣除近期账单和备用金后，筛选预算为 {yuan(res['available_fen'])}。", f"After upcoming bills and the cash buffer, your screening budget is {yuan(res['available_fen'])}.")]
    for item in res["items"]:
        rows.append(ctx.t(f"{item['name']}（{item['symbol']}）· {item['shares']} 股约 {yuan(item['total_fen'])}，含佣金",
                          f"{item['name']} ({item['symbol']}) · {item['shares']} shares, about {yuan(item['total_fen'])} including commission"))
    return "\n".join(rows)


register(Action(
    name="stock_shortlist", args=ShortlistArgs,
    help="Which individual stocks can I buy with my wallet? Screen the broker catalogue against verified prices, available cash and risk profile. Optional budget_yuan only if explicitly given. Read-only.",
    resolve=lambda ctx, a: {"budget_fen": to_fen(a.budget_yuan) if a.budget_yuan is not None else None},
    run=shortlist_run, reply=shortlist_reply,
    describe=lambda ctx, r: ctx.t("筛选可买个股", "Screen affordable stocks"),
    card=lambda ctx, r, res: {"type": "stock_shortlist", **res},
    examples=["按我的余额推荐股票", "suggest stocks I can buy"],
))


def analysis_resolve(ctx: Ctx, args: AnalysisArgs) -> dict:
    instrument = instrument_or_refuse(ctx, args.symbol)
    return {"symbol": instrument.symbol, "shares": args.shares, "amount_yuan": args.amount_yuan}


def analysis_run(ctx: Ctx, r: dict) -> dict:
    instrument = BY_SYMBOL[r["symbol"]]
    clock_ms = {}
    t0 = time.perf_counter()
    q = live_quote(ctx, instrument, trade=False)
    bars = market.series(ctx.session, instrument, 400)
    t1 = time.perf_counter()
    profile_now = market_analysis.profile(bars)
    closes = [b[1] for b in bars]
    rsi = indicators.rsi(closes)[-1] if len(closes) > 15 else None
    t2 = time.perf_counter()
    moved = market_analysis.move(bars, instrument.kind)
    t3 = time.perf_counter()
    clock_ms.update(data=round((t1 - t0) * 1000, 1), technicals=round((t2 - t1) * 1000, 1), history=round((t3 - t2) * 1000, 1))
    index = market.BY_SYMBOL.get(market.BENCHMARK[instrument.market])
    iq = market.quote(ctx.session, index) if index and index.symbol != instrument.symbol else None
    same_day = iq and market_alerts.session_day(iq) == market_alerts.session_day(q)
    benchmark = {"name": iq["name"], "name_en": iq["name_en"], "change_pct": iq["change_pct"],
                 "gap": round(q["change_pct"] - iq["change_pct"], 2)} if same_day else None
    result = {"items": [q], "period": "3m", "series": {"symbol": instrument.symbol, "points": market.series(ctx.session, instrument, 92)},
              "history_date": bars[-1][0] if bars else None,
              "history_lagging": bool(bars and bars[-1][0] < market_alerts.session_day(q)),
              "move": moved, "profile": profile_now, "rsi": None if rsi is None else round(rsi, 1), "bars": len(bars), "ms": clock_ms,
              "benchmark": benchmark, "beta": market.beta(ctx.session, instrument),
              "fit": None, "tradable": can_trade(ctx, instrument), "shares": None, "cost_fen": None, "practice": practice(ctx.user)}
    t4 = time.perf_counter()
    if result["tradable"] and q["fx"]:
        each = q["price"] * q["fx"] * 100
        shares = r["shares"] or (int(to_fen(r["amount_yuan"]) // (each * instrument.lot)) * instrument.lot if r["amount_yuan"] else 0) \
            or instrument.lot
        cost = round(shares * each)
        p = profile(ctx)
        assets, held = money_held(ctx)
        result["fit"] = market_analysis.fit(p.level if p else None, instrument.risk, cost, assets, held.get(instrument.symbol, 0),
                                            ledger.checking(ctx.session, ctx.user.id).balance_fen)
        result["shares"], result["cost_fen"] = shares, cost
    clock_ms["fit"] = round((time.perf_counter() - t4) * 1000, 1)
    return result


ADVICE = re.compile(r"建议(?:你|您)?(?:买入|卖出|加仓|减仓|买|卖)|推荐(?:你|您)?买|会涨|会跌|将上涨|将下跌|目标价|止损价"
                    r"|you should (?:buy|sell)|will (?:rise|fall)|price target|stop[- ]loss", re.IGNORECASE)


def history_words(lines: list[str], res: dict, zh: bool) -> list[str]:
    """A delayed daily-bar feed must not be described as the latest quote's session."""
    day = res.get("history_date")
    if not day or not res.get("history_lagging"):
        return lines
    if zh:
        return [line.replace("上一交易日", f"历史样本日 {day} ").replace("现价", "该日收盘价") for line in lines]
    return [line.replace("in the last session", f"on {day}").replace("Volume in the last session", f"Volume on {day}")
            for line in lines]


def analysis_card(ctx: Ctx, r: dict, res: dict) -> dict:
    """The answer's card: the price and its chart, both sides of the facts, and the steps the bank took to get there,
    each with who did it and how long it took. The last step checks the very text shown."""
    zh = ctx.lang == "zh"
    q = res["items"][0]
    show = lambda v: market.price_text(v, q["currency"], q["kind"])  # noqa: E731
    t0 = time.perf_counter()
    text = analysis_reply(ctx, r, res)
    promise = compliance.no_promise([text])
    advice = ADVICE.search(text)
    warned = STOCK_WARNING[0 if zh else 1] in text
    check_ms = round((time.perf_counter() - t0) * 1000, 1)
    bull, bear = market_analysis.sides(res["move"], res["profile"], zh, show, res.get("rsi"))
    bull, bear = history_words(bull, res, zh), history_words(bear, res, zh)
    b = res.get("benchmark")
    if b and abs(b["gap"]) >= 2:
        (bull if b["gap"] > 0 else bear).append(
            ctx.t(f"比同日{b['name']}{'多涨' if b['gap'] > 0 else '多跌'} {abs(b['gap']):.2f} 个百分点",
                  f"{abs(b['gap']):.2f} points {'above' if b['gap'] > 0 else 'below'} the {b['name_en']} the same session"))
    source = ctx.plan.source if ctx.plan else "offline"
    model = source == "ai"
    ms = res.get("ms") or {}
    other = q.get("check_price")
    gap = abs(other - q["price"]) / q["price"] * 100 if other else None
    m, p, fit = res["move"], res["profile"], res["fit"]
    failed = [c for c in (fit or {}).get("checks", []) if not c["ok"]]
    names = {"RISK_LEVEL": ("风险等级", "risk level"), "CONCENTRATION": ("集中度", "concentration"), "CASH_BUFFER": ("备用金", "cash buffer")}
    steps = [
        (ctx.t("理解问题", "Understand the question"), ctx.t("通义千问（只理解，不碰数字）" if model else "内置规则", "Qwen (reads words, no figures)" if model else "Built-in rules"),
         ctx.t(f"要分析 {q['name']}", f"Analyse {q['name_en']}"), True, None),
        (ctx.t("行情核对", "Check the price"), ctx.t("代码", "Code"),
         ctx.t(f"腾讯证券 {show(q['price'])} · 雅虎财经 {show(other)} · 相差 {gap:.2f}%" if other else f"腾讯证券 {show(q['price'])} · 第二数据源暂未核对",
               f"Tencent {show(q['price'])} · Yahoo {show(other)} · {gap:.2f}% apart" if other else f"Tencent {show(q['price'])} · not yet confirmed"),
         bool(q["checked"]), ms.get("data")),
        (ctx.t("技术面", "Technicals"), ctx.t("代码", "Code"),
         ctx.t(f"{res.get('bars', 0)} 个交易日：均线、波动率、52 周区间" + (f"、RSI {res['rsi']:.1f}" if res.get("rsi") is not None else ""),
               f"{res.get('bars', 0)} sessions: averages, volatility, 52-week range" + (f", RSI {res['rsi']:.1f}" if res.get("rsi") is not None else "")),
         p is not None, ms.get("technicals")),
        (ctx.t("历史对照", "Against its history"), ctx.t("代码", "Code"),
         (ctx.t(f"第 {m['rank']} 大的单日{'跌' if m['falling'] else '涨'}幅；相近走势 {m['similar']} 次", f"{market_analysis.ordinal(m['rank'])} largest daily {'fall' if m['falling'] else 'rise'}; {m['similar']} similar moves")
          if m else ctx.t("历史不足一年", "Under a year of history")), m is not None, ms.get("history")),
        (ctx.t("风控适合度", "Risk and fit"), ctx.t("代码 · 银行规则", "Code · the bank's rules"),
         (ctx.t("3 项规则全部通过", "All 3 rules pass") if fit and fit["ok"] else
          ctx.t("不通过：" + "、".join(names[c["code"]][0] for c in failed), "Fails: " + ", ".join(names[c["code"]][1] for c in failed)) if fit else
          ctx.t("指数或港股：不能直接买", "An index or Hong Kong share: not bought here")), bool(fit and fit["ok"]), ms.get("fit")),
        (ctx.t("合规检查", "Compliance"), ctx.t("代码 · 检查回复原文", "Code · on the reply itself"),
         ctx.t("无承诺收益 · 无买卖指令 · 附风险提示", "No promised return · no buy or sell instruction · risk warning")
         if promise["ok"] and not advice and warned else ctx.t("未通过", "Failed"), bool(promise["ok"] and not advice and warned), check_ms),
    ]
    return {"type": "market_analysis", **res, "sides": {"bull": bull, "bear": bear},
            "trace": [{"step": a, "who": b, "result": c, "ok": d, "ms": e} for a, b, c, d, e in steps]}


def analysis_reply(ctx: Ctx, r: dict, res: dict) -> str:
    zh = ctx.lang == "zh"
    q = res["items"][0]
    name = name_of(ctx, q)
    show = lambda v: market.price_text(v, q["currency"], q["kind"])  # noqa: E731
    lines = [quote_line(ctx, q), state_line(ctx, q)]
    if res.get("history_lagging"):
        lines.append(ctx.t(f"日线统计截至 {res['history_date']}，早于上面的最新报价；以下历史统计使用该日收盘价。",
                           f"Daily-bar statistics end on {res['history_date']}, before the latest quote above; historical figures use that close."))
    if res["move"]:
        lines += history_words(market_analysis.move_lines(res["move"], name, zh), res, zh)
    b = res.get("benchmark")
    if b:
        more = "多跌" if b["gap"] < 0 and q["change_pct"] < 0 else "少跌" if q["change_pct"] < 0 else "多涨" if b["gap"] > 0 else "少涨"
        lines.append(ctx.t(f"同一交易日{b['name']} {b['change_pct']:+.2f}%，{name}比大盘{more} {abs(b['gap']):.2f} 个百分点。",
                           f"The same session {b['name_en']} moved {b['change_pct']:+.2f}%: {name} was {abs(b['gap']):.2f} points "
                           f"{'below' if b['gap'] < 0 else 'above'} the market."))
    if res.get("beta"):
        lines.append(market.beta_words(res["beta"], ctx.lang))
    if res["profile"]:
        lines += history_words(market_analysis.profile_lines(res["profile"], zh, show), res, zh)
    if not res["move"] and not res["profile"]:
        lines.append(ctx.t("历史行情还不够一年，暂时不能对照分析。", "There isn't a year of history yet to compare against."))
    if res["fit"]:
        lines.append(ctx.t(f"按银行的规则，买 {res['shares']} 股（约 {yuan(res['cost_fen'])}）对你来说：",
                           f"By the bank's rules, buying {res['shares']} share{'s' if res['shares'] != 1 else ''} (about {yuan(res['cost_fen'])}) for you:"))
        lines += market_analysis.fit_lines(res["fit"], zh, yuan)
        lines.append(ctx.t("符合银行的规则：可以买，但要不要买、什么时候买由你决定；决定了就说“买" + f"{res['shares']}股{q['name']}”。",
                           f"Within the bank's rules: you may buy; whether and when is your decision. To go ahead, say “buy {res['shares']} "
                           f"share{'s' if res['shares'] != 1 else ''} of {q['symbol']}”.")
                     if res["fit"]["ok"] else
                     ctx.t("不符合银行的规则，现在不适合你买（打 ✗ 的那一项）。跟踪整个指数的基金（如 SPY、513100）风险更分散。",
                           "Outside the bank's rules: not suitable for you now (see the ✗). Funds that track a whole index (SPY, 513100) spread the risk."))
    elif q["kind"] == "index":
        lines.append(ctx.t("指数本身不能买；可以看跟踪它的基金。", "An index can't be bought itself; funds that track it can."))
    elif q["market"] == "hk":
        lines.append(ctx.t("港股要开通港股通才能买。", "Hong Kong shares need Stock Connect."))
    lines.append(ctx.t("以上是对过去价格的统计，不预测未来走势，不构成投资建议。" + STOCK_WARNING[0],
                       "These are statistics of past prices: they don't predict the next move and are not investment advice. " + STOCK_WARNING[1]))
    return "\n".join(lines)


register(Action(
    name="market_analysis", args=AnalysisArgs,
    help="Whether a named share fits the customer, or an analysis of it ('英伟达能买吗', '现在买AMD合适吗', '分析一下英伟达', "
         "'should I buy Nvidia'): its move against the past year, trend, risk, and the bank's suitability rules for this "
         "customer. symbol, and shares or amount_yuan if said. Never say yourself whether to buy.",
    resolve=analysis_resolve, run=analysis_run,
    describe=lambda ctx, r: ctx.t("分析行情和适合度", "Analyse the price and the fit"), reply=analysis_reply,
    card=analysis_card,
    examples=["英伟达现在能买吗", "分析一下AMD", "should I buy Nvidia now"],
))


# --- watching, and a price to be told about ---


class WatchArgs(Args):
    symbol: str = Field(min_length=1, max_length=30)
    stop: bool = False


def watch_resolve(ctx: Ctx, args: WatchArgs) -> dict:
    instrument = instrument_or_refuse(ctx, args.symbol)
    return {"symbol": instrument.symbol, "name": instrument.name, "name_en": instrument.name_en, "stop": args.stop,
            "threshold_pct": market_analysis.SHARP.get(instrument.kind, 3.0)}


def watch_run(ctx: Ctx, r: dict) -> dict:
    row = ctx.session.exec(select(MarketWatch).where(MarketWatch.user_id == ctx.user.id, MarketWatch.symbol == r["symbol"])).first()
    if r["stop"]:
        if row is not None:
            ctx.session.delete(row)
        return {"watching": False, "told": 0}
    if row is None:
        ctx.session.add(MarketWatch(user_id=ctx.user.id, symbol=r["symbol"], created_at=clock.iso(ctx.now)))
        ctx.session.flush()
    return {"watching": True, "told": market_alerts.check_user(ctx.session, ctx.user.id)}


register(Action(
    name="market_watch", args=WatchArgs,
    help="Watch a share, fund or index: the bank tells the customer about sharp moves (关注英伟达). stop=true to stop watching.",
    resolve=watch_resolve, run=watch_run,
    describe=lambda ctx, r: ctx.t(f"{'取消关注' if r['stop'] else '关注'}{r['name']}，单日涨跌达到 {r['threshold_pct']:g}% 时发送首页通知并建立小狐提醒对话", f"{'Stop watching' if r['stop'] else 'Watch'} {r['name_en']}: daily rise or fall of {r['threshold_pct']:g}% or more; home notification and a separate Foxy alert chat"),
    reply=lambda ctx, r, res: ctx.t(
        f"已取消关注{r['name']}。" if not res["watching"] else
        f"已关注{r['name']}：单日涨跌达到 {r['threshold_pct']:g}% 时发送首页通知，并建立小狐专属提醒对话。已连接的小程序也会收到提醒。只提醒，不会自动交易。",
        f"Stopped watching {r['name_en']}." if not res["watching"] else
        f"Watching {r['name_en']}: a daily rise or fall of {r['threshold_pct']:g}% or more triggers a home notification and a dedicated Foxy alert chat. Your linked Mini Program also receives it. Alerts never place trades."),
    rule="Y_ALERT",
    examples=["关注英伟达", "watch AMD for me"],
))


class AlertArgs(Args):
    symbol: str = Field(min_length=1, max_length=30)
    price: float = Field(gt=0, lt=10_000_000)
    direction: Literal["below", "above"] | None = None


def alert_resolve(ctx: Ctx, args: AlertArgs) -> dict:
    instrument = instrument_or_refuse(ctx, args.symbol)
    q = live_quote(ctx, instrument, trade=False)
    direction = args.direction or ("below" if args.price < q["price"] else "above")
    return {"symbol": instrument.symbol, "name": instrument.name, "name_en": instrument.name_en, "price": args.price,
            "direction": direction, "now": q["price"], "show": market.price_text(args.price, q["currency"], q["kind"]),
            "show_now": money_of(q)}


def alert_run(ctx: Ctx, r: dict) -> dict:
    ctx.session.add(PriceAlert(user_id=ctx.user.id, symbol=r["symbol"], direction=r["direction"], price=r["price"],
                               created_at=clock.iso(ctx.now)))
    ctx.session.flush()
    return {"told": market_alerts.check_user(ctx.session, ctx.user.id)}


register(Action(
    name="price_alert", args=AlertArgs,
    help="Tell the customer when a share, fund or index reaches a price ('英伟达跌到140提醒我', 'alert me if AMD goes above 450'). "
         "symbol, price, direction below|above (omit: from the current price).",
    resolve=alert_resolve, run=alert_run,
    describe=lambda ctx, r: ctx.t(f"{r['name']}{'跌到' if r['direction'] == 'below' else '涨到'} {r['show']} 时提醒你（现在 {r['show_now']}）",
                                  f"Tell you when {r['name_en']} {'falls to' if r['direction'] == 'below' else 'rises to'} {r['show']} (now {r['show_now']})"),
    reply=lambda ctx, r, res: ctx.t(f"好的，{r['name']}{'跌到' if r['direction'] == 'below' else '涨到'} {r['show']} 时提醒你。"
                                    + ("现在已经到了，提醒已发到首页。" if res["told"] else ""),
                                    f"Done: you'll be told when {r['name_en']} {'falls to' if r['direction'] == 'below' else 'rises to'} {r['show']}."
                                    + (" It already has: the notice is on your home page." if res["told"] else "")),
    rule="Y_ALERT",
    examples=["英伟达跌到140提醒我", "alert me when AMD goes above 450"],
))

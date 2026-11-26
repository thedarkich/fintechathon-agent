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

from typing import Annotated, Literal

from pydantic import Field
from sqlmodel import select

from app import clock, market
from app.agent.actions.wealth import LEVEL, profile
from app.agent.core import Action, Args, Ask, Ctx, Refuse, register
from app.bank import ledger
from app.market import BY_SYMBOL, CHECKER, GROUPS, MARKET, SOURCE
from app.models import StockPosition, StockTrade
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
    first = BY_SYMBOL[items[0]["symbol"]]
    return {"items": items, "period": r["period"], "missing": r["missing"],
            "series": {"symbol": first.symbol, "points": market.series(ctx.session, first, PERIOD_DAYS[r["period"]])}}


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


def tradable(ctx: Ctx, instrument: market.Instrument) -> None:
    if instrument.kind == "index":
        raise Refuse("NOT_TRADABLE", f"{instrument.name}是指数，本身不能买；可以买跟踪它的基金，比如 SPY（标普500ETF）或 513100（纳指ETF）。",
                     f"{instrument.name_en} is an index and can't be bought itself; funds that track it can, such as SPY "
                     "(S&P 500) or 513100 (Nasdaq-100).")
    if instrument.market == "hk":
        raise Refuse("HK_CONNECT_NEEDED", f"{instrument.name}是港股。内地买港股要通过港股通，需要另外开通（有资产和经验要求），"
                                          "演示账户还没有开通，可以先看行情。",
                     f"{instrument.name_en} trades in Hong Kong. From the mainland that goes through Stock Connect, which has "
                     "its own conditions and isn't open on this demo account; the prices can still be shown.")


def suitability(ctx: Ctx, instrument: market.Instrument) -> int:
    p = profile(ctx)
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
    q = live_quote(ctx, instrument, trade=True)
    each_fen = q["price"] * q["fx"] * 100
    shares = args.shares
    if shares is None and args.amount_yuan is not None:
        shares = int(to_fen(args.amount_yuan) // (each_fen * instrument.lot)) * instrument.lot
        if shares <= 0:
            raise Refuse("BELOW_ONE_LOT", f"按现在的价格，{yuan(to_fen(args.amount_yuan))} 不够买{'一手（100股）' if instrument.lot > 1 else '一股'}。",
                         f"At today's price {yuan(to_fen(args.amount_yuan))} isn't enough for {'one lot of 100' if instrument.lot > 1 else 'one share'}.")
    if shares is None:
        lot = ctx.t("A股和场内基金按手买，1手=100股。", "A-shares and Shanghai funds trade in lots of 100. ") if instrument.lot > 1 else ""
        raise Ask("shares", f"买多少股？现在每股约 {money_of(q)}。{lot}", f"How many shares? One is about {money_of(q)} now. {lot}".strip())
    if shares % instrument.lot:
        raise Refuse("LOT_SIZE", "A股和场内基金按手买，1手=100股，请买100的整数倍。", "A-shares and Shanghai funds trade in lots of 100 shares.")
    cost = round(shares * each_fen)
    charge = fee(cost)
    if ledger.checking(ctx.session, ctx.user.id).balance_fen < cost + charge:
        raise Refuse("INSUFFICIENT_FUNDS", "活期余额不够这笔买入。", "Not enough in the current account for this purchase.")
    return {"symbol": instrument.symbol, "name": instrument.name, "name_en": instrument.name_en, "market": instrument.market,
            "kind": instrument.kind, "currency": q["currency"], "price": q["price"], "fx": q["fx"], "shares": shares,
            "cost_fen": cost, "fee_fen": charge, "fen": cost + charge, "open": q["open"], "at": q["at"],
            "risk_level": instrument.risk, "level": level}


def trade_terms(ctx: Ctx, r: dict) -> str:
    q = {"price": r["price"], "currency": r["currency"], "kind": r["kind"]}
    rate = "" if r["currency"] == "CNY" else ctx.t(f"，汇率 {r['fx']:.4f}", f", rate {r['fx']:.4f}")
    closed = "" if r["open"] else ctx.t("；现在休市，演示按最近收盘价成交", "; the market is closed, so the demo fills at the last close")
    return ctx.t(f"每股 {money_of(q)}{rate}{closed}", f"at {money_of(q)} a share{rate}{closed}")


def buy_describe(ctx: Ctx, r: dict) -> str:
    name = r["name"] if ctx.lang == "zh" else r["name_en"]
    return ctx.t(f"从活期经银证转账划入{PARTNER[0]}，买入 {name}（R{r['risk_level']}）{r['shares']} 股，{trade_terms(ctx, r)}，"
                 f"金额 {yuan(r['cost_fen'])}，佣金 {yuan(r['fee_fen'])}，共 {yuan(r['fen'])}",
                 f"Move {yuan(r['fen'])} from the current account to {PARTNER[1]} and buy {r['shares']} shares of {name} "
                 f"(R{r['risk_level']}) {trade_terms(ctx, r)}: {yuan(r['cost_fen'])} plus {yuan(r['fee_fen'])} commission")


def buy_run(ctx: Ctx, r: dict) -> dict:
    plan_id = ctx.plan.id if ctx.plan else None
    txn = ledger.debit(ctx.session, ledger.checking(ctx.session, ctx.user.id), r["fen"], when=ctx.now, kind="wealth",
                       counterparty=ctx.t(f"{PARTNER[0]}（银证转账）", "Partner broker (bank-broker transfer)"),
                       memo=ctx.t(f"买入 {r['name']} {r['shares']} 股", f"Buy {r['shares']} {r['name_en']}"), category="wealth", plan_id=plan_id)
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
                                    + STOCK_WARNING[0] + DEMO_NOTE[0] + (US_NOTE[0] if r["market"] == "us" else ""),
                                    f"Bought {r['shares']} shares of {r['name_en']} for {yuan(res['fen'])}; you now hold {res['shares']}. "
                                    + STOCK_WARNING[1] + " " + DEMO_NOTE[1] + (" " + US_NOTE[1] if r["market"] == "us" else "")),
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
        raise Refuse("LOT_SIZE", "A股和场内基金按手卖，1手=100股。", "A-shares and Shanghai funds trade in lots of 100 shares.")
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

"""Funds from many fund companies, and 定投 (regular fixed investing) into them.

- fund_list (green): the fund shelf (app/funds.py), by fund company (基金管理人), by what the funds hold, or by risk:
  real listed funds, real prices, and their past changes worked out from real closes. Code writes every figure.
- invest_plan_create (red): 定投, a fixed amount into one fund every month on the customer's day. The customer
  confirms it once with PIN and code. Each month the scheduler checks the risk level and a checked price again and
  buys whole lots for up to the amount (commission included); what a lot doesn't use stays in the current account.
  Funds only: a single share swings too much to buy blindly every month. The first month can be bought at once.
- invest_plans (green): the customer's plans, what each has bought, and what that is worth now.
- invest_plan_change (yellow; red to resume): pause, resume or stop a plan.

A month that can't be bought is skipped and told, never made up later at a different amount: the current account
can't cover it, the price no longer fits one lot, the account is locked, or no checked price came for three days.
A plan whose fund is now above the customer's risk level, or whose risk assessment has run out, pauses itself and
says so. The partner broker is simulated; the prices are real; the money is the demo bank's.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, time
from typing import Literal

from pydantic import Field
from sqlmodel import select

from app import clock, funds, market
from app.agent import locks
from app.agent.actions.knowledge import next_payday
from app.agent.actions.stocks import (
    DEMO_NOTE,
    DISCLOSURE,
    BuyArgs,
    SellArgs,
    buy_compensate,
    buy_describe,
    buy_resolve,
    buy_run,
    disclosure_token,
    fee,
    limit_pct,
    live_quote,
    record_buy,
    sell_describe,
    sell_resolve,
    sell_run,
)
from app.agent.actions.wealth import LEVEL, profile
from app.agent.core import Action, Args, Ask, Ctx, Refuse, register
from app.bank import ledger
from app.clock import CST
from app.investing import practice
from app.market import BY_SYMBOL
from app.models import FundHolding, FundOrder, InvestPlan, StockDisclosure, StockPosition
from app.money import to_fen, yuan

MAX_MONTHLY_FEN = 5_000_000  # ¥50,000 a month into one plan: the demo bank's own cap
MAX_PLANS = 5
WARNING = ("定投不能规避基金投资所固有的风险，不能保证获得收益，也不是替代储蓄的等效理财方式。基金有风险，投资需谨慎。",
           "Regular investing doesn't remove a fund's risk, doesn't promise a gain and is no substitute for saving. "
           "Funds carry risk. Invest with care.")
# an index can't be bought: the fund on the shelf that tracks it
TRACKS = {"CSI300": "510300", "SPX": "513500", "IXIC": "513100", "HSI": "159920", "SSE": "510050"}
NOTES = {
    "INSUFFICIENT_FUNDS": ("活期余额不够，这个月没买，下个月照常。", "The current account couldn't cover it, so this month is skipped; next month goes ahead."),
    "BELOW_ONE_LOT": ("价格涨了，每期金额不够买一手，这个月没买；可以调高每期金额。",
                      "The price rose and the monthly amount no longer buys one lot, so this month is skipped; you can raise the amount."),
    "LOCKED": ("账户处于安全锁定中，这个月的定投没有执行。", "The account is under a safety lock, so this month's purchase didn't run."),
    "PRICE_UNCHECKED": ("三天都没有经第二个数据源核对的价格，这个月没买。", "No price confirmed by a second source came for three days, so this month is skipped."),
    "NEEDS_ASSESSMENT": ("风险测评已过期，定投已暂停。重新测评后说“恢复定投”。",
                         "Your risk assessment has run out, so the plan is paused. Renew it, then say “resume my regular investment”."),
    "NOT_SUITABLE": ("这只基金的风险等级高于你现在的测评结果，定投已暂停。", "This fund is now above your risk level, so the plan is paused."),
    "GONE": ("这只基金已不在本行代销名单里，定投已暂停。", "The bank no longer offers this fund, so the plan is paused."),
}
FUND_WARNING = ("基金有风险，投资需谨慎；过往表现不代表未来。", "Funds carry risk; past performance doesn't predict the future.")
Channel = Literal["bank", "broker"]
CHANNEL_WORDS = {"bank": funds.BANK, "broker": funds.BROKER}
STATUS = {"active": ("进行中", "Active"), "paused": ("已暂停", "Paused"), "stopped": ("已停止", "Stopped")}


def fund_label(ctx: Ctx, instrument: market.Instrument) -> str:
    name = instrument.name if ctx.lang == "zh" else instrument.name_en
    return f"{name} {instrument.symbol}"


def manager_of(ctx: Ctx, instrument: market.Instrument) -> str:
    return funds.manager_name(instrument.manager, ctx.lang)


def fit_level(ctx: Ctx, instrument: market.Instrument) -> int:
    p = profile(ctx)
    if practice(ctx.user):
        return p.level if p else 0
    if p is None or (ctx.today - clock.to_date(p.assessed_at)).days > 365:
        raise Refuse("NEEDS_ASSESSMENT", "买基金前需要完成（或更新）风险测评。", "Please complete (or renew) your risk assessment before buying funds.")
    if instrument.risk > p.level:
        level = LEVEL[p.level]
        raise Refuse("NOT_SUITABLE", f"{instrument.name}风险等级 R{instrument.risk}，高于你的测评结果 {level[0]}，按适当性要求不能买。",
                     f"{instrument.name_en} is rated R{instrument.risk}, above your {level[1]} profile, so it can't be bought (suitability rule).")
    return p.level


def lots_for(amount_fen: int, each_fen: float, lot: int) -> int:
    """The most shares, in whole lots, that cost no more than the amount with the commission on top."""
    n = int(amount_fen // (each_fen * lot)) if each_fen > 0 else 0
    while n > 0:
        cost = round(n * lot * each_fen)
        if cost + fee(cost) <= amount_fen:
            break
        n -= 1
    return n * lot


def next_day(after: date, day: int) -> date:
    """The first date with that day of the month after `after`."""
    this = after.replace(day=day)
    return this if this > after else clock.add_months(this, 1)


def date_text(ctx: Ctx, on: str) -> str:
    d = date.fromisoformat(on)
    return ctx.t(f"{d.month}月{d.day}日", f"{d:%d %b}")


# --- the shelf ---


class ListArgs(Args):
    manager: str | None = Field(default=None, max_length=20)
    group: Literal["broad", "dividend", "bond", "cash", "gold", "overseas", "sector"] | None = None
    max_risk: int | None = Field(default=None, ge=1, le=5)
    suitable_only: bool = False


def list_resolve(ctx: Ctx, args: ListArgs) -> dict:
    code = funds.find_manager(args.manager) if args.manager else None
    if args.manager and code is None:
        names = "、".join(m["name"] for m in funds.managers("zh"))
        raise Refuse("MANAGER_NOT_FOUND", f"本行代销的场内基金来自这些基金公司：{names}。没有找到“{args.manager}”。",
                     f"The bank's listed funds come from {', '.join(m['name'] for m in funds.managers('en'))}; "
                     f"“{args.manager}” isn't one of them.")
    return {"manager": code, "group": args.group, "max_risk": args.max_risk, "suitable_only": args.suitable_only}


def list_run(ctx: Ctx, r: dict) -> dict:
    p = profile(ctx)
    level = p.level if p else None
    rows = funds.shelf(ctx.session, ctx.lang, level, manager=r["manager"], group=r["group"], max_risk=r["max_risk"])
    if r["suitable_only"]:
        rows = [x for x in rows if x["suitable"]]
    return {"items": rows, "manager": r["manager"], "group": r["group"], "level": level,
            "managers": funds.managers(ctx.lang), "groups": funds.groups(ctx.lang)}


def pct_text(v: float | None) -> str:
    return "—" if v is None else f"{v:+.2f}%"


def list_reply(ctx: Ctx, r: dict, res: dict) -> str:
    items = res["items"]
    if not items:
        return ctx.t("没有符合条件的基金。", "No fund matches that.") + "\n" + ctx.t(funds.NOTE[0], funds.NOTE[1])
    who = funds.manager_name(res["manager"], ctx.lang) if res["manager"] else None
    kind = funds.group_name(res["group"], ctx.lang) if res["group"] else None
    count = len(funds.managers("zh"))
    head = (ctx.t(f"{who}在本行代销的场内基金（{len(items)} 只）：", f"{who}'s listed funds at the bank ({len(items)}):") if who else
            ctx.t(f"{kind}类场内基金（{len(items)} 只）：", f"Listed {kind.lower()} funds ({len(items)}):") if kind else
            ctx.t(f"本行代销 {count} 家基金公司的 {len(items)} 只场内基金：", f"{len(items)} listed funds from {count} fund companies:"))
    lines = [head]
    for x in items[:10]:
        lot = f"，一手约 {yuan(x['lot_fen'])}" if x["lot_fen"] else ""
        lot_en = f", one lot about {yuan(x['lot_fen'])}" if x["lot_fen"] else ""
        off = "" if x["suitable"] else ctx.t("（高于你的风险等级，不能买）", " (above your risk level: can't be bought)")
        lines.append(ctx.t(f"· {x['name']} {x['symbol']} · {x['manager_name']} · R{x['risk']} · {x['price_text']}（{pct_text(x['change_pct'])}）"
                           f"，近一年 {pct_text(x['r1y'])}{lot}{off}",
                           f"· {x['name']} {x['symbol']} · {x['manager_name']} · R{x['risk']} · {x['price_text']} ({pct_text(x['change_pct'])}), "
                           f"past year {pct_text(x['r1y'])}{lot_en}{off}"))
    if len(items) > 10:
        lines.append(ctx.t(f"……还有 {len(items) - 10} 只，在“理财”页可以按基金公司筛选。", f"…and {len(items) - 10} more; filter by company on the Invest page."))
    first = next((x for x in items if x["suitable"]), items[0])
    lines.append(ctx.t(f"想买就说“买100股{first['name_zh']}”，想每月自动买就说“每月定投1000元{first['name_zh']}”。",
                       f"To buy, say “buy 100 shares of {first['symbol']}”; to buy every month, say “invest 1000 a month in {first['symbol']}”."))
    lines.append(ctx.t(funds.NOTE[0] + "基金有风险，投资需谨慎。", funds.NOTE[1] + " Funds carry risk."))
    return "\n".join(lines)


register(Action(
    name="fund_list", args=ListArgs,
    help="The listed funds the bank offers from several fund companies (基金公司, 基金管理人), with real prices and past changes: "
         "manager (华夏, 易方达, 国泰, 华泰柏瑞, 南方, 嘉实, 华安, 银华, 招商, 博时, 广发), group broad|dividend|bond|cash|gold|overseas|sector, "
         "max_risk 1-5, suitable_only for 'what can I buy'. Never say which to buy.",
    resolve=list_resolve, run=list_run,
    describe=lambda ctx, r: ctx.t("查看基金", "Show funds"), reply=list_reply,
    card=lambda ctx, r, res: {"type": "funds", **res},
    examples=["华夏基金有哪些基金", "有哪些债券基金", "基金公司有哪些", "show me E Fund's funds"],
))


# --- comparing funds on the shelf ---


class CompareArgs(Args):
    symbols: list[str] = Field(min_length=2, max_length=4)


def shelf_lookup(name: str) -> market.Instrument | None:
    """A fund on the shelf from a name or code the planner passed on ('纳指ETF', '513100', '沪深300ETF')."""
    instrument = market.lookup(name)
    if instrument is not None and instrument.manager is not None:
        return instrument
    found = [i for i in market.find(name) if i.manager is not None]
    return found[0] if len(found) == 1 else None


def compare_resolve(ctx: Ctx, args: CompareArgs) -> dict:
    symbols: list[str] = []
    for name in args.symbols:
        instrument = shelf_lookup(name)
        if instrument is None:
            raise Refuse("NOT_A_SHELF_FUND", f"“{name}”不是本行代销的基金，没法放在一起比。看全部基金可以说“基金公司有哪些”。",
                         f"“{name}” isn't one of the bank's funds, so it can't be compared here. Ask which fund companies "
                         "there are to see them all.")
        if instrument.symbol not in symbols:
            symbols.append(instrument.symbol)
    if len(symbols) < 2:
        raise Refuse("SAME_FUND", "这两个说的是同一只基金。", "Those are the same fund.")
    return {"symbols": symbols}


def compare_run(ctx: Ctx, r: dict) -> dict:
    p = profile(ctx)
    level = p.level if p else None
    items = []
    for symbol in r["symbols"]:
        instrument = BY_SYMBOL[symbol]
        row = funds.profile(ctx.session, instrument, ctx.lang, level)
        if row is None:
            raise Refuse("NO_PRICE", f"{instrument.name}暂时没有经核对的价格，稍后再比。",
                         f"{instrument.name_en} has no checked price yet; try again shortly.")
        items.append({**row, "bank_fee_bp": funds.bank_fee_bp(instrument)})
    # the bank's conclusion is a fixed rule, never a pick: the lower risk rating, then the smaller worst fall in a year
    worst = lambda x: x["max_dd_1y"] if x["max_dd_1y"] is not None else 1e9  # noqa: E731
    steadier = min(items, key=lambda x: (x["risk"], worst(x)))
    same_risk = all(x["risk"] == steadier["risk"] for x in items)
    unknown = same_risk and any(x["max_dd_1y"] is None for x in items)  # not enough closes to say which swung more
    alike = same_risk and not unknown and all(abs(worst(x) - worst(steadier)) < 1 for x in items)
    return {"items": items, "level": level, "steadier": None if alike or unknown else steadier["symbol"], "unknown": unknown}


def compare_reply(ctx: Ctx, r: dict, res: dict) -> str:
    items = res["items"]
    zh = ctx.lang == "zh"
    lines = [ctx.t(f"{len(items)} 只基金对比（真实行情，数字由系统计算）：", f"Comparing {len(items)} funds (real prices; the bank's code works out every figure):")]
    for x in items:
        lot = yuan(x["lot_fen"]) if x["lot_fen"] else "—"
        fee = (f"{x['bank_fee_bp'] / 100:.2f}%" if x["bank_fee_bp"] else ("免申购费" if zh else "no fee"))
        size = (f"，规模约 {x['size_yi']:,.0f} 亿" if zh else f", about ¥{x['size_yi'] / 10:,.1f}bn in size") if x.get("size_yi") else ""
        beta = (ctx.t(f"，β {x['beta']:.2f}（相对{x['beta_index_name'][0]}）", f", β {x['beta']:.2f} vs {x['beta_index_name'][1]}")
                if x.get("beta") is not None else "")
        lines.append(ctx.t(
            f"· {x['name']} {x['symbol']}（{x['manager_name']}）：跟踪{x['tracks'] or x['group_name']}，{x['group_name']}，R{x['risk']}；"
            f"现价 {x['price_text']}（今日 {pct_text(x['change_pct'])}），近1月 {pct_text(x['r1m'])}、近3月 {pct_text(x['r3m'])}、"
            f"近1年 {pct_text(x['r1y'])}，近一年最大回撤 {pct_text(-x['max_dd_1y'] if x['max_dd_1y'] is not None else None)}；"
            f"一手约 {lot}，本行代销申购费 {fee}{size}{beta}",
            f"· {x['name']} {x['symbol']} ({x['manager_name']}): follows the {x['tracks'] or x['group_name']}, {x['group_name']}, "
            f"R{x['risk']}; {x['price_text']} now ({pct_text(x['change_pct'])} today), 1 month {pct_text(x['r1m'])}, "
            f"3 months {pct_text(x['r3m'])}, 1 year {pct_text(x['r1y'])}, worst fall in a year "
            f"{pct_text(-x['max_dd_1y'] if x['max_dd_1y'] is not None else None)}; one lot about {lot}, bank fee to buy {fee}{size}{beta}"))
    tracks = {x["tracks"] for x in items}
    if len(tracks) == 1 and "" not in tracks:
        lines.append(ctx.t(f"区别：它们跟踪同一个指数（{items[0]['tracks']}），走势几乎一样，主要差在基金公司、规模、价格和交易活跃度。",
                           f"The difference: they follow the same index ({items[0]['tracks']}), so they move almost together; "
                           "what differs is the company, size, price and how much trades."))
    else:
        lines.append(ctx.t("区别：它们跟踪的东西不同，所以涨跌不会同步。" + "；".join(f"{x['name']}看的是{x['tracks'] or x['group_name']}" for x in items) + "。",
                           "The difference: they follow different things, so they won't rise and fall together: "
                           + "; ".join(f"{x['name']} follows the {x['tracks'] or x['group_name']}" for x in items) + "."))
    betas = [x for x in items if x.get("beta") is not None]
    if len(betas) >= 2:
        high, low = max(betas, key=lambda x: x["beta"]), min(betas, key=lambda x: x["beta"])
        if high["beta"] - low["beta"] >= 0.2:
            lines.append(ctx.t(f"β 是近一年跟着大盘（{high['beta_index_name'][0]}）涨跌的幅度：{high['name']}（{high['beta']:.2f}）跟得更紧、波动更大，"
                               f"{low['name']}（{low['beta']:.2f}）受大盘影响更小。",
                               f"Beta is how far each moved with the market ({high['beta_index_name'][1]}) over the past year: {high['name']} "
                               f"({high['beta']:.2f}) followed it more closely, {low['name']} ({low['beta']:.2f}) less."))
        else:
            lines.append(ctx.t(f"两只的 β 接近（{high['beta']:.2f} 和 {low['beta']:.2f}），跟大盘涨跌的幅度差不多。",
                               f"Their betas are close ({high['beta']:.2f} and {low['beta']:.2f}): they moved with the market by about as much."))
    if any(x["group"] == "overseas" for x in items):
        lines.append(ctx.t("海外 QDII 基金还多一层汇率风险，交易时间和国内市场也不同，有时会有溢价。",
                           "An overseas (QDII) fund also carries currency risk, trades against markets in other hours, and can trade at a premium."))
    steadier = next((x for x in items if x["symbol"] == res["steadier"]), None)
    if res.get("unknown"):
        lines.append(ctx.t("它们的风险等级相同；历史收盘价还不够，暂时比不出哪只波动更小。这不是买哪只的建议。",
                           "They carry the same risk rating, and there aren't enough past closes yet to say which swung less. "
                           "This is not advice on which to buy."))
    elif steadier is None:
        lines.append(ctx.t("按风险等级和近一年最大回撤，它们的波动差不多；这只是过去的数据，不代表以后，也不是买哪只的建议。",
                           "By risk rating and worst fall over the past year, they have swung about as much as each other. "
                           "That is past data, not a forecast, and not advice on which to buy."))
    else:
        lines.append(ctx.t(f"按风险等级和近一年最大回撤，波动更小的是{steadier['name']}；这只是过去的数据，不代表以后，也不是买哪只的建议。",
                           f"By risk rating and worst fall over the past year, the steadier one has been {steadier['name']}. "
                           "That is past data, not a forecast, and not advice on which to buy."))
    above = [x["name"] for x in items if not x["suitable"]]
    if res["level"] is None:
        lines.append(ctx.t("买之前需要先做风险测评。", "A risk assessment is needed before buying."))
    elif above:
        lines.append(ctx.t(f"{'、'.join(above)}高于你的风险等级，按适当性要求不能买。", f"{', '.join(above)} is above your risk level, so it can't be bought."))
    lines.append(ctx.t(funds.NOTE[0] + "基金有风险，投资需谨慎。", funds.NOTE[1] + " Funds carry risk."))
    return "\n".join(lines)


register(Action(
    name="fund_compare", args=CompareArgs,
    help="Compare 2-4 funds on the bank's fund shelf (ETFs such as 纳指ETF, 沪深300ETF, 黄金ETF, or their six-digit codes): "
         "what each follows, its company, risk, real price and past changes, worst fall, one lot's cost and fees. "
         "symbols = names or codes as said. Use this, not wealth_compare, whenever the funds named are ETFs or fund codes. "
         "Never says which to buy.",
    resolve=compare_resolve, run=compare_run,
    describe=lambda ctx, r: ctx.t("对比基金", "Compare funds"), reply=compare_reply,
    card=lambda ctx, r, res: {"type": "funds", "items": res["items"], "compare": True},
    examples=["帮我比较一下纳指ETF和沪深300ETF", "黄金ETF和红利ETF有什么区别", "compare 513100 and 510300"],
))


# --- setting up a 定投 ---


class PlanArgs(Args):
    symbol: str | None = Field(default=None, max_length=30)
    amount_yuan: float | None = Field(default=None, gt=0)
    day: int | None = Field(default=None, ge=1, le=31)
    first_now: bool = False
    channel: Channel | None = None
    risk_ack: str | None = Field(default=None, max_length=32)  # set only by the disclosure card's own button


def channel_options(ctx: Ctx, instrument: market.Instrument, q: dict, *, plan: bool) -> list[dict]:
    """The two channels as answers to 'where?', each with what it costs and how it buys."""
    out = []
    for c, en in zip(funds.channels(instrument, q, "zh"), funds.channels(instrument, q, "en"), strict=True):
        out.append({"value": c["code"],
                    "label_zh": f"{c['name']} · {c['plan'] if plan else c['min']} · {c['fee']}",
                    "label_en": f"{en['name']} · {en['plan'] if plan else en['min']} · {en['fee']}"})
    return out


def ask_channel(ctx: Ctx, instrument: market.Instrument, q: dict, *, plan: bool) -> None:
    raise Ask("channel", f"{instrument.name}可以在两处买：银行代销（场外，按金额，¥10 起）或合作券商（场内，按整手，实时价）。在哪里买？",
              f"{instrument.name_en} can be bought in two places: through the bank (off-exchange, by amount, from ¥10) or the "
              "partner broker (on the exchange, whole lots, live price). Which?", channel_options(ctx, instrument, q, plan=plan))


def shelf_options(ctx: Ctx) -> list[dict]:
    """A few broad funds the customer may buy, to choose from when they didn't say which."""
    p = profile(ctx)
    picks = [i for i in funds.SHELF if i.group in ("broad", "dividend", "overseas", "bond") and (p is None or i.risk <= p.level)][:6]
    return [{"value": i.symbol, "label_zh": f"{i.name} {i.symbol} · {funds.manager_name(i.manager, 'zh')} · R{i.risk}",
             "label_en": f"{i.name_en} {i.symbol} · {funds.manager_name(i.manager, 'en')} · R{i.risk}"} for i in picks]


def plan_fund(ctx: Ctx, name: str | None) -> market.Instrument:
    if not name:
        raise Ask("symbol", "定投哪只基金？定投只做基金，按月自动买。", "Which fund? Regular investing is for funds, bought every month.", shelf_options(ctx))
    instrument = market.lookup(name)
    if instrument is None:
        raise Refuse("SYMBOL_NOT_FOUND", f"没有找到“{name}”。可以说“基金公司有哪些”看看本行代销的基金。",
                     f"No fund called “{name}”. Ask “which fund companies are there” to see the funds the bank offers.")
    if instrument.kind == "index" and (fund := BY_SYMBOL.get(TRACKS.get(instrument.symbol, ""))):
        raise Ask("symbol", f"{instrument.name}是指数，本身不能买。要定投跟踪它的{fund.name}吗？",
                  f"{instrument.name_en} is an index and can't be bought itself. Invest in {fund.name_en}, which tracks it?",
                  [{"value": fund.symbol, "label_zh": f"{fund.name} {fund.symbol} · {funds.manager_name(fund.manager, 'zh')} · R{fund.risk}",
                    "label_en": f"{fund.name_en} {fund.symbol} · {funds.manager_name(fund.manager, 'en')} · R{fund.risk}"}])
    if instrument.manager is None:
        raise Refuse("PLAN_FUNDS_ONLY",
                     f"定投只做本行代销的场内基金。{instrument.name}" + ("是单只股票，波动大，不适合按月自动买；" if instrument.kind == "stock" else "不在代销名单里；")
                     + "可以选跟踪整个指数的基金，比如沪深300ETF 510300 或博时标普500ETF 513500。",
                     f"Regular investing is for the listed funds the bank offers. {instrument.name_en} "
                     + ("is a single share and swings too much to buy blindly every month; " if instrument.kind == "stock" else "isn't on the list; ")
                     + "a fund that tracks a whole index, such as the CSI 300 ETF 510300 or the S&P 500 ETF 513500, can be.")
    return instrument


def plan_resolve(ctx: Ctx, args: PlanArgs) -> dict:
    instrument = plan_fund(ctx, args.symbol)
    level = fit_level(ctx, instrument)
    mine = ctx.session.exec(select(InvestPlan).where(InvestPlan.user_id == ctx.user.id, InvestPlan.status.in_(("active", "paused")))).all()
    same = next((p for p in mine if p.symbol == instrument.symbol), None)
    if same is not None:
        raise Refuse("PLAN_EXISTS", f"你已经在定投{instrument.name}（每月{same.day}日 {yuan(same.amount_fen)}，{STATUS[same.status][0]}）。要改的话先停止，再重新设置。",
                     f"You already invest in {instrument.name_en} ({yuan(same.amount_fen)} on day {same.day}, {STATUS[same.status][1].lower()}). "
                     "Stop it first to set it up differently.")
    if len(mine) >= MAX_PLANS:
        raise Refuse("TOO_MANY_PLANS", f"最多同时设置 {MAX_PLANS} 个定投。", f"At most {MAX_PLANS} regular investments at a time.")
    first = ctx.session.get(StockDisclosure, ctx.user.id) is None
    if first and args.risk_ack != disclosure_token(ctx):
        raise Ask("risk_ack", DISCLOSURE[0], DISCLOSURE[1],
                  [{"value": disclosure_token(ctx), "label_zh": "我已阅读并接受", "label_en": "I've read it and accept"}])
    q = live_quote(ctx, instrument, trade=True)
    if args.channel is None:
        ask_channel(ctx, instrument, q, plan=True)
    if args.channel == "bank":
        return bank_plan_resolve(ctx, args, instrument, q, level, first)
    each = q["price"] * q["fx"] * 100
    lot_fen = round(each * instrument.lot)
    least = lot_fen + fee(lot_fen)
    if args.amount_yuan is None:
        raise Ask("amount_yuan", f"每月投多少？现在一手（{instrument.lot}股）约 {yuan(lot_fen)}，每期按当天的价格买整手，至少要 {yuan(least)}。",
                  f"How much a month? One lot ({instrument.lot} units) is about {yuan(lot_fen)} now; each month buys whole lots at "
                  f"that day's price, so at least {yuan(least)}.")
    amount = to_fen(args.amount_yuan)
    if amount > MAX_MONTHLY_FEN:
        raise Refuse("OVER_PLAN_CAP", f"一个定投每月最多 {yuan(MAX_MONTHLY_FEN)}（本行演示规则）。", f"At most {yuan(MAX_MONTHLY_FEN)} a month per plan (this demo bank's rule).")
    shares = lots_for(amount, each, instrument.lot)
    if not shares:
        raise Refuse("BELOW_ONE_LOT", f"按现在的价格，每月 {yuan(amount)} 不够买一手（{instrument.lot}股，约 {yuan(least)} 含佣金）。",
                     f"At today's price {yuan(amount)} a month doesn't buy one lot ({instrument.lot} units, about {yuan(least)} with commission).")
    if args.day is not None and args.day > 28:
        raise Refuse("BAD_PLAN_DAY", "扣款日请选每月 1 到 28 日，这样每个月都有这一天。", "Choose a day from the 1st to the 28th, so every month has it.")
    payday = next_payday(ctx)
    day = args.day or (min(payday.day + 1, 28) if payday else 10)
    cost = round(shares * each)
    charge = fee(cost)
    if args.first_now and ledger.checking(ctx.session, ctx.user.id).balance_fen < cost + charge:
        raise Refuse("INSUFFICIENT_FUNDS", "活期余额不够现在先买第一期。", "Not enough in the current account to buy the first month now.")
    return {"symbol": instrument.symbol, "name": instrument.name, "name_en": instrument.name_en,
            "manager": manager_of(ctx, instrument), "risk_level": instrument.risk, "level": level, "kind": instrument.kind,
            "market": instrument.market, "amount_fen": amount, "day": day, "after_payday": args.day is None and payday is not None,
            "next_on": next_day(ctx.today, day).isoformat(), "first_now": args.first_now,
            "price": q["price"], "currency": q["currency"], "fx": q["fx"], "lot": instrument.lot, "lot_fen": lot_fen,
            "shares": shares, "cost_fen": cost, "fee_fen": charge, "fen": cost + charge, "open": q["open"], "at": q["at"],
            "change_pct": q["change_pct"], "limit_pct": limit_pct(instrument), "disclosure_accepted": first, "channel": "broker"}


def plan_day(ctx: Ctx, args: PlanArgs) -> tuple[int, bool]:
    if args.day is not None and args.day > 28:
        raise Refuse("BAD_PLAN_DAY", "扣款日请选每月 1 到 28 日，这样每个月都有这一天。", "Choose a day from the 1st to the 28th, so every month has it.")
    payday = next_payday(ctx)
    return args.day or (min(payday.day + 1, 28) if payday else 10), args.day is None and payday is not None


def bank_plan_resolve(ctx: Ctx, args: PlanArgs, instrument: market.Instrument, q: dict, level: int, first: bool) -> dict:
    """定投 through the bank: any amount from ¥10, the fee off the top, the rest in units at that day's close."""
    if args.amount_yuan is None:
        raise Ask("amount_yuan", "每月投多少？银行代销按金额买，¥10 起。", "How much a month? Through the bank it buys by amount, from ¥10.")
    amount = to_fen(args.amount_yuan)
    if amount < funds.BANK_MIN_FEN:
        raise Refuse("BELOW_MINIMUM", "银行代销每期至少 ¥10。", "Through the bank each month is at least ¥10.")
    if amount > MAX_MONTHLY_FEN:
        raise Refuse("OVER_PLAN_CAP", f"一个定投每月最多 {yuan(MAX_MONTHLY_FEN)}（本行演示规则）。", f"At most {yuan(MAX_MONTHLY_FEN)} a month per plan (this demo bank's rule).")
    day, after = plan_day(ctx, args)
    bp = funds.bank_fee_bp(instrument)
    charge = amount * bp // 10_000
    units = round((amount - charge) / (q["price"] * 100), 2)
    if args.first_now and ledger.checking(ctx.session, ctx.user.id).balance_fen < amount:
        raise Refuse("INSUFFICIENT_FUNDS", "活期余额不够现在先买第一期。", "Not enough in the current account to buy the first month now.")
    return {"symbol": instrument.symbol, "name": instrument.name, "name_en": instrument.name_en, "manager": manager_of(ctx, instrument),
            "risk_level": instrument.risk, "level": level, "kind": instrument.kind, "market": instrument.market, "amount_fen": amount,
            "day": day, "after_payday": after, "next_on": next_day(ctx.today, day).isoformat(), "first_now": args.first_now,
            "price": q["price"], "currency": q["currency"], "fx": q["fx"], "fee_bp": bp, "fee_fen": charge, "units": units,
            "open": q["open"], "at": q["at"], "disclosure_accepted": first, "channel": "bank"}


def plan_describe(ctx: Ctx, r: dict) -> str:
    name = r["name"] if ctx.lang == "zh" else r["name_en"]
    if r.get("channel") == "bank":
        when = ctx.t(f"每月{r['day']}日" + ("（发工资后第二天）" if r["after_payday"] else ""),
                     f"on day {r['day']} of each month" + (" (the day after payday)" if r["after_payday"] else ""))
        on = date_text(ctx, r["next_on"])
        start = ctx.t(f"现在先买一期，下一期 {on}", f"The first month is bought now, the next on {on}") if r["first_now"] else \
            ctx.t(f"第一期 {on}", f"First purchase {on}")
        fee_words = ctx.t(f"申购费 {r['fee_bp'] / 100:.2f}%（{yuan(r['fee_fen'])}）", f"a {r['fee_bp'] / 100:.2f}% fee ({yuan(r['fee_fen'])})") \
            if r["fee_bp"] else ctx.t("免申购费", "no fee")
        return ctx.t(f"{when}从活期经中联银行代销（场外）定投 {yuan(r['amount_fen'])}，买入 {name} {r['symbol']}（{r['manager']}，"
                     f"R{r['risk_level']}）。按金额买，{fee_words}，按现在的收盘价约 {r['units']:,.2f} 份。{start}。可以随时暂停或停止",
                     f"Invest {yuan(r['amount_fen'])} {when} from the current account in {name} {r['symbol']} ({r['manager']}, "
                     f"R{r['risk_level']}) through the bank, off-exchange: by amount, {fee_words}, about {r['units']:,.2f} units "
                     f"at the latest close. {start}. Pause or stop it any time")
    when = ctx.t(f"每月{r['day']}日" + ("（发工资后第二天）" if r["after_payday"] else ""),
                 f"on day {r['day']} of each month" + (" (the day after payday)" if r["after_payday"] else ""))
    on = date_text(ctx, r["next_on"])
    start = ctx.t(f"现在先买一期，下一期 {on}", f"The first month is bought now, the next on {on}") if r["first_now"] else \
        ctx.t(f"第一期 {on}", f"First purchase {on}")
    return ctx.t(f"{when}从活期定投最多 {yuan(r['amount_fen'])}，买入 {name} {r['symbol']}（{r['manager']}，R{r['risk_level']}）。"
                 f"每期按当天经核对的价格买整手（1手={r['lot']}股，含佣金不超过 {yuan(r['amount_fen'])}），没用完的钱留在活期；"
                 f"按现在的价格每期买 {r['shares']} 股，约 {yuan(r['fen'])}。{start}。可以随时暂停或停止",
                 f"Invest up to {yuan(r['amount_fen'])} {when} from the current account in {name} {r['symbol']} ({r['manager']}, "
                 f"R{r['risk_level']}). Each month buys whole lots ({r['lot']} units each) at that day's checked price, commission "
                 f"included, and what is left stays in the current account; at today's price that is {r['shares']} units, about "
                 f"{yuan(r['fen'])}. {start}. Pause or stop it any time")


def plan_run(ctx: Ctx, r: dict) -> dict:
    plan_id = ctx.plan.id if ctx.plan else None
    if r.get("disclosure_accepted") and ctx.session.get(StockDisclosure, ctx.user.id) is None:
        ctx.session.add(StockDisclosure(user_id=ctx.user.id, accepted_at=clock.iso(ctx.now), plan_id=plan_id))
    row = InvestPlan(user_id=ctx.user.id, symbol=r["symbol"], amount_fen=r["amount_fen"], day=r["day"], next_on=r["next_on"],
                     plan_id=plan_id, created_at=clock.iso(ctx.now), channel=r.get("channel", "broker"))
    ctx.session.add(row)
    ctx.session.flush()
    first = run_once(ctx, row, ctx.today) if r["first_now"] else None
    ctx.session.add(row)
    return {"invest_plan_id": row.id, "first": first}


def plan_compensate(ctx: Ctx, r: dict, res: dict) -> dict:
    row = ctx.session.get(InvestPlan, res["invest_plan_id"])
    if row is not None:
        row.status = "stopped"
        ctx.session.add(row)
    return {"stopped": True}


def first_words(ctx: Ctx, r: dict, first: dict | None) -> str:
    if not first:
        return ""
    if first["status"] == "bought":
        return ctx.t(f"第一期已买入 {units_text(first['shares'])} 份，扣款 {yuan(first['fen'])}。", f"The first month bought {units_text(first['shares'])} units for {yuan(first['fen'])}. ")
    zh, en = NOTES.get(first.get("code", ""), ("第一期没有买成。", "The first month wasn't bought."))
    return ctx.t(f"第一期没有买：{zh}", f"The first month wasn't bought: {en} ")


def plan_reply(ctx: Ctx, r: dict, res: dict) -> str:
    name = r["name"] if ctx.lang == "zh" else r["name_en"]
    return ctx.t(f"定投已设置：每月{r['day']}日最多 {yuan(r['amount_fen'])} 买 {name}，下一期 {date_text(ctx, r['next_on'])}。"
                 + first_words(ctx, r, res.get("first")) + "每次买入都会通知你；说“我的定投”可以查看，说“暂停定投”可以暂停。"
                 + WARNING[0] + DEMO_NOTE[0],
                 f"Regular investment set: up to {yuan(r['amount_fen'])} in {name} on day {r['day']} each month, next on "
                 f"{date_text(ctx, r['next_on'])}. " + first_words(ctx, r, res.get("first"))
                 + "You'll be told each time it buys; say “my regular investments” to see them or “pause it” to pause. "
                 + WARNING[1] + " " + DEMO_NOTE[1])


register(Action(
    name="invest_plan_create", args=PlanArgs,
    help="定投 (regular fixed investing): a fixed amount into one listed fund every month ('每月定投1000元沪深300ETF', "
         "'每月10号定投500买纳指ETF', 'invest 1000 a month in the CSI 300 ETF'). symbol (the fund as said; omit if none named), "
         "amount_yuan, day (1-28; omit = the day after payday), first_now=true only if the customer asks to buy the first one now. "
         "Funds only, never single shares. Never say whether to invest.",
    resolve=plan_resolve, run=plan_run, describe=plan_describe, reply=plan_reply,
    card=lambda ctx, r, res: {"type": "invest_plans", **plans_run(ctx, {})},
    rule="R_INVEST_PLAN", compensate=plan_compensate,
    examples=["每月定投1000元沪深300ETF", "每月10号定投500买纳指ETF，现在先买一期", "invest 1000 a month in the CSI 300 ETF"],
))


# --- one month's purchase: the scheduler's, or the first one at once ---


def run_once(ctx: Ctx, row: InvestPlan, on: date) -> dict:
    """Buy one month of a plan, after checking it may still be bought: the fund is still offered and within the
    customer's risk level, their assessment is still valid, no safety lock holds the account, the price is fresh and
    checked, the amount buys at least one lot and the current account covers it. Returns what happened."""
    instrument = BY_SYMBOL.get(row.symbol)
    if instrument is None or instrument.manager is None:
        return {"status": "paused", "code": "GONE"}
    p = profile(ctx)
    if not practice(ctx.user) and (p is None or (ctx.today - clock.to_date(p.assessed_at)).days > 365):
        return {"status": "paused", "code": "NEEDS_ASSESSMENT"}
    if not practice(ctx.user) and instrument.risk > p.level:
        return {"status": "paused", "code": "NOT_SUITABLE"}
    if locks.blocks(locks.active(ctx.session, ctx.user.id), tier="red", payment=True):
        return {"status": "skipped", "code": "LOCKED"}
    q = market.quote(ctx.session, instrument)
    if q is None or not (q["fresh"] and q["checked"] and q["fx"]):
        return {"status": "wait", "code": "PRICE_UNCHECKED"}
    if row.channel == "bank":
        if ledger.checking(ctx.session, ctx.user.id).balance_fen < row.amount_fen:
            return {"status": "skipped", "code": "INSUFFICIENT_FUNDS", "fen": row.amount_fen}
        bought = bank_buy(ctx, instrument, q, row.amount_fen, row.plan_id, memo=("定投 ", "Regular investment: "))
        row.runs += 1
        row.invested_fen += row.amount_fen
        row.units = round((row.units or 0) + bought["units"], 2)
        row.last_on, row.last_note = on.isoformat(), "bought"
        return {"status": "bought", "shares": bought["units"], "fen": row.amount_fen, "price": q["price"],
                "price_text": market.price_text(q["price"], q["currency"], q["kind"]), "open": q["open"]}
    each = q["price"] * q["fx"] * 100
    shares = lots_for(row.amount_fen, each, instrument.lot)
    if not shares:
        return {"status": "skipped", "code": "BELOW_ONE_LOT"}
    cost = round(shares * each)
    charge = fee(cost)
    if ledger.checking(ctx.session, ctx.user.id).balance_fen < cost + charge:
        return {"status": "skipped", "code": "INSUFFICIENT_FUNDS", "fen": cost + charge}
    r = {"symbol": instrument.symbol, "name": instrument.name, "name_en": instrument.name_en, "shares": shares, "fen": cost + charge,
         "cost_fen": cost, "fee_fen": charge, "price": q["price"], "currency": q["currency"], "fx": q["fx"]}
    record_buy(ctx, r, row.plan_id, memo=("定投 ", "Regular investment: "))
    row.runs += 1
    row.invested_fen += cost + charge
    row.units += shares
    row.last_on, row.last_note = on.isoformat(), "bought"
    return {"status": "bought", "shares": shares, "fen": cost + charge, "price": q["price"],
            "price_text": market.price_text(q["price"], q["currency"], q["kind"]), "open": q["open"]}


def run_due(ctx: Ctx) -> None:
    """The scheduler's part (app/agent/scheduler.py): every plan whose day has come, each month once, told each time."""
    from app.agent import executor  # here: the executor imports the actions

    rows = ctx.session.exec(select(InvestPlan).where(InvestPlan.user_id == ctx.user.id, InvestPlan.status == "active")).all()
    for row in rows:
        instrument = BY_SYMBOL.get(row.symbol)
        name = instrument.name if instrument else row.symbol
        name_en = instrument.name_en if instrument else row.symbol
        months = 0
        while row.status == "active" and date.fromisoformat(row.next_on) <= ctx.today and months < 12:
            on = date.fromisoformat(row.next_on)
            at = datetime.combine(on, time(10, 0), CST)
            day_ctx = replace(ctx, now=min(ctx.now, at))  # the purchase is the plan's day, even if the demo clock jumped past it
            result = run_once(day_ctx, row, on)
            if result["status"] == "wait":
                if (ctx.today - on).days < 3:
                    break  # try again on the next tick
                result = {"status": "skipped", "code": "PRICE_UNCHECKED"}
            key = f"investplan:{row.id}:{on}"
            if result["status"] == "bought":
                closed = "" if result["open"] else ctx.t("休市中，演示按最近收盘价成交。", " The market was closed, so the demo filled at the last close.")
                executor.notify(ctx, key, "info", f"定投已买入：{name} {units_text(result['shares'])} 份", f"Regular investment: {units_text(result['shares'])} {name_en} bought",
                                f"{on.month}月{on.day}日 每股 {result['price_text']}，扣款 {yuan(result['fen'])}（含佣金）。"
                                f"累计 {row.runs} 期，投入 {yuan(row.invested_fen)}，共 {units_text(row.units)} 份。{closed}",
                                f"{on:%d %b} at {result['price_text']} a unit, {yuan(result['fen'])} with fees. "
                                f"{row.runs} months so far, {yuan(row.invested_fen)} in, {units_text(row.units)} units.{closed}")
            else:
                zh, en = NOTES[result["code"]]
                if result["status"] == "paused":
                    row.status = "paused"
                else:
                    row.skipped += 1
                row.last_on, row.last_note = on.isoformat(), result["code"]
                executor.notify(ctx, key, "info", f"{name}定投{'已暂停' if result['status'] == 'paused' else '这个月没买'}",
                                f"{name_en}: regular investment {'paused' if result['status'] == 'paused' else 'skipped this month'}", zh, en,
                                suggestion="我的定投", suggestion_en="My regular investments")
            row.next_on = next_day(on, row.day).isoformat()
            months += 1
        ctx.session.add(row)


# --- the customer's plans ---


def plan_view(ctx: Ctx, row: InvestPlan) -> dict:
    instrument = BY_SYMBOL.get(row.symbol)
    q = market.quote(ctx.session, instrument) if instrument else None
    value = round(row.units * q["price"] * q["fx"] * 100) if q and q["fx"] else None
    return {"id": row.id, "symbol": row.symbol, "name": (instrument.name if ctx.lang == "zh" else instrument.name_en) if instrument else row.symbol,
            "manager": manager_of(ctx, instrument) if instrument and instrument.manager else "", "risk": instrument.risk if instrument else None,
            "amount_fen": row.amount_fen, "day": row.day, "next_on": row.next_on, "status": row.status, "runs": row.runs,
            "channel": row.channel or "broker", "channel_name": CHANNEL_WORDS[row.channel or "broker"][0 if ctx.lang == "zh" else 1],
            "skipped": row.skipped, "invested_fen": row.invested_fen, "units": row.units, "value_fen": value,
            "gain_fen": value - row.invested_fen if value is not None and row.runs else None,
            "last_on": row.last_on, "last_note": row.last_note, "created_at": row.created_at[:10]}


def plans_run(ctx: Ctx, r: dict) -> dict:
    rows = ctx.session.exec(select(InvestPlan).where(InvestPlan.user_id == ctx.user.id, InvestPlan.status != "stopped")
                            .order_by(InvestPlan.created_at)).all()
    items = [plan_view(ctx, row) for row in rows]
    return {"items": items, "monthly_fen": sum(i["amount_fen"] for i in items if i["status"] == "active"),
            "invested_fen": sum(i["invested_fen"] for i in items),
            "value_fen": sum(i["value_fen"] or 0 for i in items)}


def plans_reply(ctx: Ctx, r: dict, res: dict) -> str:
    if not res["items"]:
        return ctx.t("你还没有定投。可以说“每月定投1000元沪深300ETF”，或者先问“基金公司有哪些”。",
                     "You have no regular investments. Say “invest 1000 a month in the CSI 300 ETF”, or ask which fund companies there are.")
    lines = [ctx.t(f"你的定投（每月共 {yuan(res['monthly_fen'])}）：", f"Your regular investments ({yuan(res['monthly_fen'])} a month in all):")]
    for i in res["items"]:
        status = STATUS[i["status"]][0 if ctx.lang == "zh" else 1]
        worth = ctx.t(f"，现值 {yuan(i['value_fen'])}（{'+' if (i['gain_fen'] or 0) >= 0 else ''}{yuan(i['gain_fen'] or 0)}）", f", worth {yuan(i['value_fen'])} now") \
            if i["value_fen"] is not None and i["runs"] else ""
        nxt = ctx.t(f"，下一期 {date_text(ctx, i['next_on'])}", f", next {date_text(ctx, i['next_on'])}") if i["status"] == "active" else ""
        lines.append(ctx.t(f"· {i['name']} · 每月{i['day']}日 {yuan(i['amount_fen'])} · {status}：已买 {i['runs']} 期，投入 {yuan(i['invested_fen'])}，"
                           f"共 {units_text(i['units'])} 份（{i['channel_name']}）{worth}{nxt}",
                           f"· {i['name']} · {yuan(i['amount_fen'])} on day {i['day']} · {status}: {i['runs']} months, {yuan(i['invested_fen'])} in, "
                           f"{i['units']} units{worth}{nxt}"))
    lines.append(ctx.t(WARNING[0], WARNING[1]))
    return "\n".join(lines)


register(Action(
    name="invest_plans", args=Args,
    help="The customer's 定投 plans: what each buys, when, what it has bought and what that is worth now (我的定投, my regular investments).",
    resolve=lambda ctx, a: {}, run=plans_run,
    describe=lambda ctx, r: ctx.t("查看定投", "Show regular investments"), reply=plans_reply,
    card=lambda ctx, r, res: {"type": "invest_plans", **res},
    examples=["我的定投", "show my regular investments"],
))


class ChangeArgs(Args):
    symbol: str | None = Field(default=None, max_length=30)
    mode: Literal["pause", "resume", "stop"] = "pause"


def change_resolve(ctx: Ctx, args: ChangeArgs) -> dict:
    wanted = ("paused",) if args.mode == "resume" else ("active",) if args.mode == "pause" else ("active", "paused")
    rows = ctx.session.exec(select(InvestPlan).where(InvestPlan.user_id == ctx.user.id, InvestPlan.status.in_(wanted))).all()
    if args.symbol:
        instrument = market.lookup(args.symbol)
        rows = [p for p in rows if instrument and p.symbol == instrument.symbol]
    if not rows:
        raise Refuse("NO_PLAN", {"pause": "没有进行中的定投可以暂停。", "resume": "没有已暂停的定投。", "stop": "没有可以停止的定投。"}[args.mode],
                     {"pause": "No active regular investment to pause.", "resume": "No paused regular investment.", "stop": "No regular investment to stop."}[args.mode])
    if len(rows) > 1:
        raise Ask("symbol", "是哪一个定投？", "Which one?",
                  [{"value": p.symbol, "label_zh": f"{BY_SYMBOL[p.symbol].name} · 每月{p.day}日 {yuan(p.amount_fen)}",
                    "label_en": f"{BY_SYMBOL[p.symbol].name_en} · {yuan(p.amount_fen)} on day {p.day}"} for p in rows if p.symbol in BY_SYMBOL])
    row = rows[0]
    instrument = BY_SYMBOL[row.symbol]
    if args.mode == "resume":
        fit_level(ctx, instrument)
    return {"id": row.id, "symbol": row.symbol, "name": instrument.name, "name_en": instrument.name_en, "mode": args.mode,
            "day": row.day, "amount_fen": row.amount_fen, "next_on": next_day(ctx.today, row.day).isoformat()}


def change_describe(ctx: Ctx, r: dict) -> str:
    name = r["name"] if ctx.lang == "zh" else r["name_en"]
    return {"pause": ctx.t(f"暂停{name}的定投（每月{r['day']}日 {yuan(r['amount_fen'])}），已买的不动",
                           f"Pause the regular investment in {name} ({yuan(r['amount_fen'])} on day {r['day']}); what it bought stays"),
            "resume": ctx.t(f"恢复{name}的定投：每月{r['day']}日 {yuan(r['amount_fen'])}，下一期 {date_text(ctx, r['next_on'])}",
                            f"Resume the regular investment in {name}: {yuan(r['amount_fen'])} on day {r['day']}, next {date_text(ctx, r['next_on'])}"),
            "stop": ctx.t(f"停止{name}的定投（每月{r['day']}日 {yuan(r['amount_fen'])}），已买的不动",
                          f"Stop the regular investment in {name} ({yuan(r['amount_fen'])} on day {r['day']}); what it bought stays")}[r["mode"]]


def change_run(ctx: Ctx, r: dict) -> dict:
    row = ctx.session.get(InvestPlan, r["id"])
    row.status = {"pause": "paused", "resume": "active", "stop": "stopped"}[r["mode"]]
    if r["mode"] == "resume":
        row.next_on = r["next_on"]
    ctx.session.add(row)
    return {"status": row.status}


register(Action(
    name="invest_plan_change", args=ChangeArgs,
    help="Pause, resume or stop a 定投 plan (暂停定投, 恢复定投, 停止定投). symbol (omit if they have one), mode pause|resume|stop.",
    resolve=change_resolve, run=change_run, describe=change_describe,
    reply=lambda ctx, r, res: ctx.t({"pause": f"{r['name']}的定投已暂停，已买的份额不动。", "resume": f"{r['name']}的定投已恢复，下一期 {date_text(ctx, r['next_on'])}。",
                                     "stop": f"{r['name']}的定投已停止，已买的份额不动；要卖出就说“卖掉{r['name']}”。"}[r["mode"]],
                                    {"pause": f"The regular investment in {r['name_en']} is paused; what it bought stays.",
                                     "resume": f"The regular investment in {r['name_en']} is back on, next {date_text(ctx, r['next_on'])}.",
                                     "stop": f"The regular investment in {r['name_en']} is stopped; what it bought stays. Say “sell {r['symbol']}” to sell."}[r["mode"]]),
    # resuming starts the monthly payments again: that must be the customer, like setting it up
    rule=lambda ctx, r: "R_INVEST_PLAN" if r["mode"] == "resume" else "Y_INVEST_PLAN_STOP",
    examples=["暂停定投", "恢复沪深300ETF的定投", "停止定投", "pause my regular investment"],
))


def units_text(units: float) -> str:
    return f"{units:,.0f}" if float(units).is_integer() else f"{units:,.2f}"


def bank_buy(ctx: Ctx, instrument: market.Instrument, q: dict, amount_fen: int, plan_id: str | None,
             memo: tuple[str, str] = ("", "")) -> dict:
    """Through the bank: the amount leaves the current account, the fee comes off the top and the rest buys units at
    the latest checked close (the demo's estimate of the day's closing value)."""
    bp = funds.bank_fee_bp(instrument)
    charge = amount_fen * bp // 10_000
    units = round((amount_fen - charge) / (q["price"] * 100), 2)
    ledger.debit(ctx.session, ledger.checking(ctx.session, ctx.user.id), amount_fen, when=ctx.now, kind="wealth",
                 counterparty=ctx.t(f"{instrument.name}（{funds.BANK[0]}）", f"{instrument.name_en} ({funds.BANK[1]})"),
                 memo=ctx.t(f"{memo[0]}申购 {instrument.name} {units:,.2f} 份", f"{memo[1]}Buy {units:,.2f} units of {instrument.name_en}"),
                 category="wealth", plan_id=plan_id)
    row = ctx.session.exec(select(FundHolding).where(FundHolding.user_id == ctx.user.id, FundHolding.symbol == instrument.symbol)).first()
    if row is None:
        row = FundHolding(user_id=ctx.user.id, symbol=instrument.symbol, units=0, cost_fen=0, opened_at=clock.iso(ctx.now))
    row.units = round(row.units + units, 2)
    row.cost_fen += amount_fen
    row.last_buy_at = row.updated_at = clock.iso(ctx.now)
    ctx.session.add(row)
    ctx.session.add(FundOrder(user_id=ctx.user.id, symbol=instrument.symbol, side="buy", units=units, price=q["price"],
                              amount_fen=amount_fen, fee_fen=charge, at=clock.iso(ctx.now), plan_id=plan_id))
    ctx.session.flush()
    return {"units": units, "fee_fen": charge, "held": row.units}


def shelf_fund(ctx: Ctx, name: str | None, *, verb: tuple[str, str]) -> market.Instrument:
    if not name:
        raise Ask("symbol", f"{verb[0]}哪只基金？", f"Which fund do you want to {verb[1]}?", shelf_options(ctx))
    instrument = market.lookup(name)
    if instrument is None or instrument.manager is None:
        raise Refuse("NOT_A_SHELF_FUND", f"“{name}”不是本行代销的基金。股票请说“买100股…”；看基金可以说“基金公司有哪些”。",
                     f"“{name}” isn't one of the bank's funds. For a share, say “buy 100 shares of …”; to see the funds, ask which "
                     "fund companies there are.")
    return instrument


class FundBuyArgs(Args):
    symbol: str | None = Field(default=None, max_length=30)
    amount_yuan: float | None = Field(default=None, gt=0)
    units: int | None = Field(default=None, ge=1, le=1_000_000)  # the broker: units, in whole lots
    channel: Channel | None = None
    risk_ack: str | None = Field(default=None, max_length=32)  # set only by the disclosure card's own button


def fund_buy_resolve(ctx: Ctx, args: FundBuyArgs) -> dict:
    instrument = shelf_fund(ctx, args.symbol, verb=("买", "buy"))
    level = fit_level(ctx, instrument)
    first = ctx.session.get(StockDisclosure, ctx.user.id) is None
    if first and args.risk_ack != disclosure_token(ctx):
        raise Ask("risk_ack", DISCLOSURE[0], DISCLOSURE[1],
                  [{"value": disclosure_token(ctx), "label_zh": "我已阅读并接受", "label_en": "I've read it and accept"}])
    q = live_quote(ctx, instrument, trade=True)
    channel = args.channel or ("broker" if args.units else None)
    if channel is None:
        ask_channel(ctx, instrument, q, plan=False)
    if channel == "broker":
        if args.units is None and args.amount_yuan is None:
            lot_fen = round(q["price"] * q["fx"] * 100 * instrument.lot)
            raise Ask("units", f"买多少份？场内按整手买，1手={instrument.lot}份，现在约 {yuan(lot_fen)}。",
                      f"How many units? On the exchange it buys whole lots of {instrument.lot}, about {yuan(lot_fen)} now.")
        r = buy_resolve(ctx, BuyArgs(symbol=instrument.symbol, shares=args.units, amount_yuan=args.amount_yuan, risk_ack=args.risk_ack))
        return {**r, "channel": "broker", "manager": manager_of(ctx, instrument)}
    if args.amount_yuan is None:
        bp = funds.bank_fee_bp(instrument)
        raise Ask("amount_yuan", f"买多少钱？银行代销按金额买，¥10 起，{f'申购费 {bp / 100:.2f}%' if bp else '免申购费'}。",
                  f"How much? Through the bank it buys by amount, from ¥10, {f'a {bp / 100:.2f}% fee' if bp else 'no fee'}.")
    amount = to_fen(args.amount_yuan)
    if amount < funds.BANK_MIN_FEN:
        raise Refuse("BELOW_MINIMUM", "银行代销至少买 ¥10。", "Through the bank the least is ¥10.")
    if ledger.checking(ctx.session, ctx.user.id).balance_fen < amount:
        raise Refuse("INSUFFICIENT_FUNDS", "活期余额不够这笔申购。", "Not enough in the current account for this purchase.")
    bp = funds.bank_fee_bp(instrument)
    charge = amount * bp // 10_000
    return {"channel": "bank", "symbol": instrument.symbol, "name": instrument.name, "name_en": instrument.name_en,
            "manager": manager_of(ctx, instrument), "risk_level": instrument.risk, "level": level, "kind": instrument.kind,
            "price": q["price"], "currency": q["currency"], "fen": amount, "fee_bp": bp, "fee_fen": charge,
            "units": round((amount - charge) / (q["price"] * 100), 2), "open": q["open"], "at": q["at"], "disclosure_accepted": first}


def fund_buy_describe(ctx: Ctx, r: dict) -> str:
    if r["channel"] == "broker":
        return buy_describe(ctx, r)
    name = r["name"] if ctx.lang == "zh" else r["name_en"]
    fee_words = ctx.t(f"申购费 {r['fee_bp'] / 100:.2f}%（{yuan(r['fee_fen'])}）", f"a {r['fee_bp'] / 100:.2f}% fee ({yuan(r['fee_fen'])})") \
        if r["fee_bp"] else ctx.t("免申购费", "no fee")
    return ctx.t(f"经中联银行代销（场外）申购 {name} {r['symbol']}（{r['manager']}，R{r['risk_level']}）{yuan(r['fen'])}，{fee_words}，"
                 f"按最近收盘价 ¥{r['price']:.3f} 约 {r['units']:,.2f} 份。真实环境按当日收盘净值，T+1 确认",
                 f"Buy {yuan(r['fen'])} of {name} {r['symbol']} ({r['manager']}, R{r['risk_level']}) through the bank, off-exchange: "
                 f"{fee_words}, about {r['units']:,.2f} units at the latest close of ¥{r['price']:.3f}. For real it is priced at the "
                 "day's closing value and confirmed the next working day")


def fund_buy_run(ctx: Ctx, r: dict) -> dict:
    if r["channel"] == "broker":
        return {**buy_run(ctx, r), "channel": "broker"}
    plan_id = ctx.plan.id if ctx.plan else None
    if r.get("disclosure_accepted") and ctx.session.get(StockDisclosure, ctx.user.id) is None:
        ctx.session.add(StockDisclosure(user_id=ctx.user.id, accepted_at=clock.iso(ctx.now), plan_id=plan_id))
    instrument = BY_SYMBOL[r["symbol"]]
    q = {"price": r["price"]}
    return {**bank_buy(ctx, instrument, q, r["fen"], plan_id), "channel": "bank", "fen": r["fen"]}


def fund_buy_compensate(ctx: Ctx, r: dict, res: dict) -> dict:
    if r["channel"] == "broker":
        return buy_compensate(ctx, r, res)
    row = ctx.session.exec(select(FundHolding).where(FundHolding.user_id == ctx.user.id, FundHolding.symbol == r["symbol"])).first()
    if row is not None:
        row.units = round(row.units - res["units"], 2)
        row.cost_fen -= r["fen"]
        ctx.session.add(row)
    ledger.credit(ctx.session, ledger.checking(ctx.session, ctx.user.id), r["fen"], when=ctx.now, kind="refund",
                  counterparty=ctx.t(funds.BANK[0], funds.BANK[1]), memo=ctx.t("申购撤销", "Purchase reversed"), category="wealth")
    return {"refunded": True}


def fund_buy_reply(ctx: Ctx, r: dict, res: dict) -> str:
    name = r["name"] if ctx.lang == "zh" else r["name_en"]
    if r["channel"] == "broker":
        return ctx.t(f"已在{funds.BROKER[0]}买入 {name} {r['shares']} 份，扣款 {yuan(res['fen'])}。" + FUND_WARNING[0] + DEMO_NOTE[0],
                     f"Bought {r['shares']} units of {name} at {funds.BROKER[1]} for {yuan(res['fen'])}. " + FUND_WARNING[1] + " " + DEMO_NOTE[1])
    return ctx.t(f"已经{funds.BANK[0]}申购 {name} {yuan(r['fen'])}，约 {res['units']:,.2f} 份，现共持有 {res['held']:,.2f} 份。"
                 + funds.BANK_NOTE[0] + FUND_WARNING[0],
                 f"Bought {yuan(r['fen'])} of {name} through the bank, about {res['units']:,.2f} units; you now hold {res['held']:,.2f}. "
                 + funds.BANK_NOTE[1] + " " + FUND_WARNING[1])


register(Action(
    name="fund_buy", args=FundBuyArgs,
    help="Buy one of the bank's funds (a fund_list fund) when no share count was said ('买沪深300ETF', '买1000元上证50ETF', "
         "'buy 1000 of 510300'): channel bank (中联银行代销, 场外, by amount from ¥10) or broker (合作券商, 场内, whole lots) only "
         "if the customer said which, else omit it and the bank asks. symbol, amount_yuan, units. Never say which to buy.",
    resolve=fund_buy_resolve, run=fund_buy_run, describe=fund_buy_describe, reply=fund_buy_reply,
    rule="R_FUND_BUY", compensate=fund_buy_compensate,
    examples=["买沪深300ETF", "在银行代销买1000元上证50ETF", "buy 1000 of the CSI 300 ETF through the bank"],
))


class FundSellArgs(Args):
    symbol: str | None = Field(default=None, max_length=30)
    amount_yuan: float | None = Field(default=None, gt=0)  # through the bank: about this much (omit = all)
    channel: Channel | None = None


def fund_sell_resolve(ctx: Ctx, args: FundSellArgs) -> dict:
    instrument = shelf_fund(ctx, args.symbol, verb=("卖", "sell"))
    bank_row = ctx.session.exec(select(FundHolding).where(FundHolding.user_id == ctx.user.id, FundHolding.symbol == instrument.symbol)).first()
    broker_row = ctx.session.exec(select(StockPosition).where(StockPosition.user_id == ctx.user.id, StockPosition.symbol == instrument.symbol)).first()
    held = {"bank": bool(bank_row and bank_row.units > 0), "broker": bool(broker_row and broker_row.shares > 0)}
    channel = args.channel or (None if all(held.values()) else "bank" if held["bank"] else "broker" if held["broker"] else None)
    if channel is None and not any(held.values()):
        raise Refuse("NO_POSITION", f"你没有持有{instrument.name}。", f"You don't hold any {instrument.name_en}.")
    if channel is None:
        raise Ask("channel", f"你在两处都持有{instrument.name}，卖哪一边？", f"You hold {instrument.name_en} in both places. Which?",
                  [{"value": "bank", "label_zh": f"{funds.BANK[0]} · {bank_row.units:,.2f} 份", "label_en": f"{funds.BANK[1]} · {bank_row.units:,.2f} units"},
                   {"value": "broker", "label_zh": f"{funds.BROKER[0]} · {broker_row.shares} 份", "label_en": f"{funds.BROKER[1]} · {broker_row.shares} units"}])
    if channel == "broker":
        return {**sell_resolve(ctx, SellArgs(symbol=instrument.symbol)), "channel": "broker"}
    if not held["bank"]:
        raise Refuse("NO_POSITION", f"你没有经银行代销持有{instrument.name}。", f"You hold no {instrument.name_en} through the bank.")
    q = live_quote(ctx, instrument, trade=True)
    unit_fen = q["price"] * 100
    units = bank_row.units if args.amount_yuan is None else min(bank_row.units, round(to_fen(args.amount_yuan) / unit_fen, 2))
    gross = round(units * unit_fen)
    recent = bank_row.last_buy_at and (ctx.now - clock.parse(bank_row.last_buy_at)).days < funds.SHORT_DAYS
    charge = gross * funds.SHORT_FEE_BP // 10_000 if recent else 0
    cost_part = round(bank_row.cost_fen * units / bank_row.units) if bank_row.units else 0
    return {"channel": "bank", "symbol": instrument.symbol, "name": instrument.name, "name_en": instrument.name_en, "units": units,
            "price": q["price"], "gross_fen": gross, "fee_fen": charge, "fen": gross - charge, "cost_part_fen": cost_part,
            "loss_fen": max(cost_part - (gross - charge), 0), "short": bool(recent)}


def fund_sell_describe(ctx: Ctx, r: dict) -> str:
    if r["channel"] == "broker":
        return sell_describe(ctx, r)
    name = r["name"] if ctx.lang == "zh" else r["name_en"]
    fee_words = ctx.t(f"，持有不满 {funds.SHORT_DAYS} 天，赎回费 1.5%（{yuan(r['fee_fen'])}）", f"; held under {funds.SHORT_DAYS} days, so a 1.5% fee ({yuan(r['fee_fen'])})") \
        if r["fee_fen"] else ""
    loss = ctx.t(f"。按现在的价格赎回会亏 {yuan(r['loss_fen'])}", f". Selling now loses {yuan(r['loss_fen'])}") if r["loss_fen"] else ""
    return ctx.t(f"赎回经中联银行代销持有的 {name} {r['units']:,.2f} 份，按最近收盘价约 {yuan(r['gross_fen'])}{fee_words}，"
                 f"{yuan(r['fen'])} 回到活期{loss}",
                 f"Sell {r['units']:,.2f} units of {name} held through the bank, about {yuan(r['gross_fen'])} at the latest close"
                 f"{fee_words}; {yuan(r['fen'])} comes back to the current account{loss}")


def fund_sell_run(ctx: Ctx, r: dict) -> dict:
    if r["channel"] == "broker":
        return {**sell_run(ctx, r), "channel": "broker"}
    plan_id = ctx.plan.id if ctx.plan else None
    row = ctx.session.exec(select(FundHolding).where(FundHolding.user_id == ctx.user.id, FundHolding.symbol == r["symbol"])).first()
    row.units = round(row.units - r["units"], 2)
    row.cost_fen -= r["cost_part_fen"]
    row.updated_at = clock.iso(ctx.now)
    ctx.session.add(row)
    ledger.credit(ctx.session, ledger.checking(ctx.session, ctx.user.id), r["fen"], when=ctx.now, kind="wealth",
                  counterparty=ctx.t(f"{r['name']}（{funds.BANK[0]}）", f"{r['name_en']} ({funds.BANK[1]})"),
                  memo=ctx.t(f"赎回 {r['name']} {r['units']:,.2f} 份", f"Sell {r['units']:,.2f} units of {r['name_en']}"), category="wealth", plan_id=plan_id)
    ctx.session.add(FundOrder(user_id=ctx.user.id, symbol=r["symbol"], side="sell", units=r["units"], price=r["price"],
                              amount_fen=r["gross_fen"], fee_fen=r["fee_fen"], at=clock.iso(ctx.now), plan_id=plan_id))
    return {"fen": r["fen"], "left": row.units, "channel": "bank"}


register(Action(
    name="fund_sell", args=FundSellArgs,
    help="Sell one of the bank's funds the customer holds, without a share count ('卖掉沪深300ETF', '赎回2000元上证50ETF'): "
         "channel bank or broker only if said (the bank asks when both hold it). symbol, amount_yuan (omit = all).",
    resolve=fund_sell_resolve, run=fund_sell_run, describe=fund_sell_describe,
    reply=lambda ctx, r, res: ctx.t(f"已卖出{r['name']}，{yuan(res['fen'])} 已回到活期。", f"Sold {r['name_en']}; {yuan(res['fen'])} is back in the current account."),
    rule=lambda ctx, r: ("R_STOCK_SELL_AT_LOSS" if r.get("loss_fen") else "Y_STOCK_SELL") if r["channel"] == "broker"
    else ("R_FUND_SELL_AT_LOSS" if r.get("loss_fen") else "Y_FUND_SELL"),
    examples=["卖掉沪深300ETF", "赎回2000元上证50ETF", "sell my CSI 300 ETF"],
))


def bank_positions(ctx: Ctx) -> dict:
    """What the customer holds through the bank's own channel, each valued at the listed fund's latest close."""
    items = []
    for row in ctx.session.exec(select(FundHolding).where(FundHolding.user_id == ctx.user.id, FundHolding.units > 0)):
        instrument = BY_SYMBOL.get(row.symbol)
        q = market.quote(ctx.session, instrument) if instrument else None
        value = round(row.units * q["price"] * 100) if q else None
        items.append({"symbol": row.symbol, "name": (instrument.name if ctx.lang == "zh" else instrument.name_en) if instrument else row.symbol,
                      "manager": manager_of(ctx, instrument) if instrument and instrument.manager else "",
                      "risk": instrument.risk if instrument else None, "channel": "bank", "units": row.units, "cost_fen": row.cost_fen,
                      "value_fen": value, "gain_fen": value - row.cost_fen if value is not None else None, "since": row.opened_at[:10]})
    valued = [i for i in items if i["value_fen"] is not None]
    return {"items": items, "value_fen": sum(i["value_fen"] for i in valued), "gain_fen": sum(i["gain_fen"] for i in valued)}

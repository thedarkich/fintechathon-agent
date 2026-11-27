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
    disclosure_token,
    fee,
    limit_pct,
    live_quote,
    record_buy,
)
from app.agent.actions.wealth import LEVEL, profile
from app.agent.core import Action, Args, Ask, Ctx, Refuse, register
from app.bank import ledger
from app.clock import CST
from app.market import BY_SYMBOL
from app.models import InvestPlan, StockDisclosure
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
STATUS = {"active": ("进行中", "Active"), "paused": ("已暂停", "Paused"), "stopped": ("已停止", "Stopped")}


def fund_label(ctx: Ctx, instrument: market.Instrument) -> str:
    name = instrument.name if ctx.lang == "zh" else instrument.name_en
    return f"{name} {instrument.symbol}"


def manager_of(ctx: Ctx, instrument: market.Instrument) -> str:
    return funds.manager_name(instrument.manager, ctx.lang)


def fit_level(ctx: Ctx, instrument: market.Instrument) -> int:
    p = profile(ctx)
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


# --- setting up a 定投 ---


class PlanArgs(Args):
    symbol: str | None = Field(default=None, max_length=30)
    amount_yuan: float | None = Field(default=None, gt=0)
    day: int | None = Field(default=None, ge=1, le=31)
    first_now: bool = False
    risk_ack: str | None = Field(default=None, max_length=32)  # set only by the disclosure card's own button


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
            "change_pct": q["change_pct"], "limit_pct": limit_pct(instrument), "disclosure_accepted": first}


def plan_describe(ctx: Ctx, r: dict) -> str:
    name = r["name"] if ctx.lang == "zh" else r["name_en"]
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
                     plan_id=plan_id, created_at=clock.iso(ctx.now))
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
        return ctx.t(f"第一期已买入 {first['shares']} 股，扣款 {yuan(first['fen'])}。", f"The first month bought {first['shares']} units for {yuan(first['fen'])}. ")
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
    if p is None or (ctx.today - clock.to_date(p.assessed_at)).days > 365:
        return {"status": "paused", "code": "NEEDS_ASSESSMENT"}
    if instrument.risk > p.level:
        return {"status": "paused", "code": "NOT_SUITABLE"}
    if locks.blocks(locks.active(ctx.session, ctx.user.id), tier="red", payment=True):
        return {"status": "skipped", "code": "LOCKED"}
    q = market.quote(ctx.session, instrument)
    if q is None or not (q["fresh"] and q["checked"] and q["fx"]):
        return {"status": "wait", "code": "PRICE_UNCHECKED"}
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
                executor.notify(ctx, key, "info", f"定投已买入：{name} {result['shares']} 股", f"Regular investment: {result['shares']} {name_en} bought",
                                f"{on.month}月{on.day}日 每股 {result['price_text']}，扣款 {yuan(result['fen'])}（含佣金）。"
                                f"累计 {row.runs} 期，投入 {yuan(row.invested_fen)}，共 {row.units} 股。{closed}",
                                f"{on:%d %b} at {result['price_text']} a unit, {yuan(result['fen'])} with commission. "
                                f"{row.runs} months so far, {yuan(row.invested_fen)} in, {row.units} units.{closed}")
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
                           f"共 {i['units']} 股{worth}{nxt}",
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

"""Planning the month and saving for a goal, worked out by code from the customer's own account.

savings_goal: '明年6月去日本，要存2万' becomes a named reserve the bank tops up once a month, the day after payday,
until the target or the date (models.SavingsPlan; the scheduler does the top-ups).
month_budget: '我刚发了8000工资，帮我安排一下，月底去上海' becomes one plan: the payments already due stay in the current
account, a trip budget and savings are set aside, and the rest is what is free to spend.

The model only fills in what was asked (an amount, a date, a destination); every figure in the plan is computed here,
and both are confirmed once, like any other plan that moves money between the customer's own accounts.
"""

from __future__ import annotations

import math
import re
from datetime import date, timedelta

from pydantic import Field
from sqlmodel import select

from app import clock
from app.agent.actions.knowledge import next_payday, safe_run
from app.agent.actions.payments import own_account
from app.agent.core import Action, Args, Ask, Ctx, Refuse, register
from app.bank import ledger
from app.models import BankAccount, SavingsPlan, Txn
from app.money import to_fen, yuan

HUNDRED = 10_000  # ¥100 in fen: suggested amounts are round hundreds


def up_to_hundred(fen: int) -> int:
    return math.ceil(fen / HUNDRED) * HUNDRED


def down_to_hundred(fen: int) -> int:
    return fen // HUNDRED * HUNDRED


def last_salary_fen(ctx: Ctx) -> int | None:
    row = ctx.session.exec(select(Txn).where(Txn.user_id == ctx.user.id, Txn.kind == "salary", Txn.status == "posted")
                           .order_by(Txn.at.desc()).limit(1)).first()
    return row.amount_fen if row else None


def month_end(day: date) -> date:
    return clock.add_months(date(day.year, day.month, 1), 1) - timedelta(days=1)


def target_month(value: str, today: date) -> date:
    """'2027-06', '2027-06-15' or '6' (that month, this year or next): the last day the goal saves."""
    text = value.strip()
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})(?:-(\d{1,2}))?", text):
        year, month = int(m.group(1)), int(m.group(2))
        if not 1 <= month <= 12:
            raise Refuse("BAD_DATE", "日期不对。", "That date isn't valid.")
        if m.group(3):
            return date(year, month, int(m.group(3)))
        return month_end(date(year, month, 1))
    if m := re.fullmatch(r"(\d{1,2})", text):
        month = int(m.group(1))
        if not 1 <= month <= 12:
            raise Refuse("BAD_DATE", "日期不对。", "That date isn't valid.")
        year = today.year if month > today.month else today.year + 1
        return month_end(date(year, month, 1))
    raise Refuse("BAD_DATE", "没看懂这个日期，请说“2027年6月”这样的月份。", "I didn't follow that date; say a month like “June 2027”.")


def saving_days(ctx: Ctx, until: date) -> list[date]:
    """The days the goal is topped up: the day after each payday (or the 1st, with no salary on record), from the
    next one up to the goal's date."""
    payday = next_payday(ctx)
    first = payday + timedelta(days=1) if payday else clock.add_months(ctx.today.replace(day=1), 1)
    days, day = [], first
    while day <= until and len(days) < 60:
        days.append(day)
        day = clock.add_months(day, 1)
    return days


# --- savings goal ---


class GoalArgs(Args):
    name: str = Field(default="存钱目标", min_length=1, max_length=20)
    target_yuan: float | None = Field(default=None, gt=0)
    by: str | None = Field(default=None, max_length=10)
    now_yuan: float | None = Field(default=None, ge=0)


def goal_resolve(ctx: Ctx, args: GoalArgs) -> dict:
    if args.target_yuan is None:
        raise Ask("target_yuan", "一共想存多少？", "How much do you want to save in total?")
    if not args.by:
        raise Ask("by", "打算什么时候用这笔钱？比如“明年6月”。", "When do you need the money? For example “June next year”.")
    target = to_fen(args.target_yuan)
    until = target_month(args.by, ctx.today)
    if until > ctx.today + timedelta(days=5 * 366):
        raise Refuse("TOO_FAR", "存钱计划最长五年。", "A savings plan can run for at most five years.")
    now = to_fen(args.now_yuan or 0)
    checking = ledger.checking(ctx.session, ctx.user.id)
    if now > checking.balance_fen:
        raise Refuse("INSUFFICIENT_FUNDS", "活期余额不够先存这么多。", "The current account doesn't have that much to put in now.")
    if now >= target:
        raise Refuse("ALREADY_THERE", "先存的钱已经够了，直接预留就行。", "What you'd put in now already covers it: just set it aside.")
    days = saving_days(ctx, until)
    if not days:
        raise Refuse("TOO_SOON", "离用钱的时候不到一个月，来不及按月存；可以直接预留一笔。",
                     "That's less than a month away, too soon to save monthly; set the money aside instead.")
    monthly = up_to_hundred(math.ceil((target - now) / len(days)))
    salary = last_salary_fen(ctx)
    return {"name": args.name, "target_fen": target, "now_fen": now, "monthly_fen": monthly, "months": len(days),
            "first_on": days[0].isoformat(), "by": until.isoformat(), "day": days[0].day,
            "share": round(monthly * 100 / salary) if salary else None}


def goal_run(ctx: Ctx, r: dict) -> dict:
    reserve = BankAccount(user_id=ctx.user.id, kind="reserve", name=r["name"], name_en=r["name"],
                          number=f"GOAL-{clock.iso(ctx.now)[:10]}", purpose=r["name"], created_at=clock.iso(ctx.now))
    ctx.session.add(reserve)
    ctx.session.flush()
    if r["now_fen"]:
        checking = ledger.checking(ctx.session, ctx.user.id)
        if checking.balance_fen < r["now_fen"]:
            raise Refuse("INSUFFICIENT_FUNDS", "活期余额不足。", "Not enough money in the current account.")
        ledger.move(ctx.session, checking, reserve, r["now_fen"], when=ctx.now, plan_id=ctx.plan.id if ctx.plan else None)
    row = SavingsPlan(user_id=ctx.user.id, reserve_id=reserve.id, name=r["name"], target_fen=r["target_fen"],
                      monthly_fen=r["monthly_fen"], by=r["by"], next_on=r["first_on"], plan_id=ctx.plan.id if ctx.plan else None)
    ctx.session.add(row)
    ctx.session.flush()
    return {"savings_plan_id": row.id, "reserve_id": reserve.id}


def goal_compensate(ctx: Ctx, r: dict, res: dict) -> dict:
    row = ctx.session.get(SavingsPlan, res["savings_plan_id"])
    if row and row.status == "active":
        row.status = "cancelled"
        ctx.session.add(row)
    reserve = ctx.session.get(BankAccount, res["reserve_id"])
    if reserve and reserve.status == "open":
        if reserve.balance_fen:
            ledger.move(ctx.session, reserve, ledger.checking(ctx.session, ctx.user.id), reserve.balance_fen, when=ctx.now)
        reserve.status = "closed"
        ctx.session.add(reserve)
    return {"cancelled": True}


def goal_lines(ctx: Ctx, r: dict) -> list[str]:
    first = date.fromisoformat(r["first_on"])
    by = date.fromisoformat(r["by"])
    lines = [ctx.t(f"目标：{r['name']} {yuan(r['target_fen'])}，{by.year}年{by.month}月前存够",
                   f"Goal: {r['name']} {yuan(r['target_fen'])} by {by:%B %Y}")]
    if r["now_fen"]:
        lines.append(ctx.t(f"现在先存 {yuan(r['now_fen'])}", f"Put in {yuan(r['now_fen'])} now"))
    lines.append(ctx.t(f"每月 {r['day']} 日（发工资后第二天）自动存 {yuan(r['monthly_fen'])}，共 {r['months']} 个月，"
                       f"从 {first.month}月{first.day}日开始",
                       f"{yuan(r['monthly_fen'])} saved automatically on the {r['day']} of each month (the day after payday), "
                       f"{r['months']} months from {first:%d %b}"))
    if r["share"] is not None:
        heavy = r["share"] > 40
        lines.append(ctx.t(f"约占每月工资的 {r['share']}%" + ("，比较吃力，可以考虑推迟一点或少存一些" if heavy else ""),
                           f"About {r['share']}% of your monthly salary" + (": that's a lot; consider a later date or a smaller goal" if heavy else "")))
    lines.append(ctx.t("钱放在你自己的预留资金里，随时可以取出；取出就结束这个计划。",
                       "The money stays in a reserve of your own; you can take it out any time, which ends the plan."))
    return lines


register(Action(
    name="savings_goal", args=GoalArgs,
    help="Save up for a goal by a date ('明年6月去日本，要存2万', 'save 20000 for a trip by June'): a named reserve topped up "
         "monthly the day after payday; code works out the monthly amount. name (the goal, e.g. 日本旅行), target_yuan, "
         "by = YYYY-MM (the month the money is needed), now_yuan = optional amount to put in now.",
    resolve=goal_resolve, run=goal_run, compensate=goal_compensate,
    describe=lambda ctx, r: "\n".join(goal_lines(ctx, r)),
    reply=lambda ctx, r, res: ctx.t(
        f"存钱计划已开始：每月 {r['day']} 日自动存 {yuan(r['monthly_fen'])} 到“{r['name']}”，存够 {yuan(r['target_fen'])} 就停。每次存入都会通知你。",
        f"Your savings plan has started: {yuan(r['monthly_fen'])} goes into “{r['name']}” on the {r['day']} of each month "
        f"until it reaches {yuan(r['target_fen'])}. You'll be told each time."),
    card=lambda ctx, r, res: {"type": "savings_goal", "name": r["name"], "target_fen": r["target_fen"],
                              "monthly_fen": r["monthly_fen"], "months": r["months"], "by": r["by"]},
    rule="Y_INTERNAL_MOVE",
    examples=["明年6月去日本旅游，要存2万", "save 20000 for a trip to Japan by June"],
))


# --- this month's money ---


class BudgetArgs(Args):
    income_yuan: float | None = Field(default=None, gt=0)
    trip: str | None = Field(default=None, max_length=12)
    trip_yuan: float | None = Field(default=None, gt=0)
    save_yuan: float | None = Field(default=None, ge=0)


TRIP_SHARE, SAVE_SHARE = 25, 20  # suggestions when the customer names no amount, said so on the card


def budget_resolve(ctx: Ctx, args: BudgetArgs) -> dict:
    income = to_fen(args.income_yuan) if args.income_yuan else last_salary_fen(ctx)
    if not income:
        raise Ask("income_yuan", "这个月要安排多少钱？", "How much money should I plan this month with?")
    due = safe_run(ctx, {})
    fixed = due["owed_fen"]
    spare = income - fixed
    if spare <= 0:
        raise Refuse("NOTHING_SPARE", f"到下次发工资前已经安排的付款有 {yuan(fixed)}，比这 {yuan(income)} 还多，没有可以分配的钱了。",
                     f"Payments already arranged before the next salary come to {yuan(fixed)}, more than {yuan(income)}: nothing is left to plan.")
    save_suggested = args.save_yuan is None
    save = to_fen(args.save_yuan) if args.save_yuan is not None else down_to_hundred(income * SAVE_SHARE // 100)
    trip_name = re.sub(r"(旅行|旅游|出差|玩|\s*trip)$", "", (args.trip or "").strip(), flags=re.I).strip() or None
    trip_suggested = bool(trip_name) and args.trip_yuan is None
    trip = to_fen(args.trip_yuan) if args.trip_yuan else (down_to_hundred(spare * TRIP_SHARE // 100) if trip_name else 0)
    if trip and not trip_name:
        trip_name = ctx.t("出行", "Travel")
    free = spare - trip - save
    if free < 0 and save_suggested:  # a suggestion gives way first
        save = max(down_to_hundred(save + free), 0)
        free = spare - trip - save
    if free < 0:
        raise Refuse("OVER_BUDGET", f"旅行 {yuan(trip)} 加存款 {yuan(save)} 超过了扣掉固定开销后能分配的 {yuan(spare)}，请少安排一些。",
                     f"A {yuan(trip)} trip plus {yuan(save)} savings is more than the {yuan(spare)} left after fixed costs; plan a bit less.")
    checking = ledger.checking(ctx.session, ctx.user.id)
    if checking.balance_fen < trip + save:
        raise Refuse("INSUFFICIENT_FUNDS", "活期余额不够划出这些钱。", "The current account doesn't hold enough to set this aside.")
    payday = next_payday(ctx)
    until = payday or month_end(ctx.today)
    days = max((until - ctx.today).days, 1)
    trip_until = month_end(clock.add_months(ctx.today, 1)) if trip else None
    return {"income_fen": income, "fixed_fen": fixed, "coming": due["coming"][:4], "coming_count": len(due["coming"]),
            "trip": trip_name, "trip_fen": trip, "trip_suggested": trip_suggested, "trip_until": trip_until.isoformat() if trip_until else None,
            "save_fen": save, "save_suggested": save_suggested, "free_fen": free, "days": days,
            "per_day_fen": free // days, "until": until.isoformat()}


def budget_run(ctx: Ctx, r: dict) -> dict:
    checking = ledger.checking(ctx.session, ctx.user.id)
    if checking.balance_fen < r["trip_fen"] + r["save_fen"]:
        raise Refuse("INSUFFICIENT_FUNDS", "活期余额不足。", "Not enough money in the current account.")
    plan_id = ctx.plan.id if ctx.plan else None
    out = {"reserve_id": None, "saved_fen": 0}
    if r["save_fen"]:
        savings = own_account(ctx, "savings")
        ledger.move(ctx.session, checking, savings, r["save_fen"], when=ctx.now, plan_id=plan_id)
        out["saved_fen"], out["savings_id"] = r["save_fen"], savings.id
    if r["trip_fen"]:
        name = f"{r['trip']}旅行" if re.search(r"[一-龥]", r["trip"]) else f"{r['trip']} trip"
        reserve = BankAccount(user_id=ctx.user.id, kind="reserve", name=name, name_en=name, number=f"RSV-{clock.iso(ctx.now)[:10]}",
                              purpose=name, release_on=r["trip_until"], created_at=clock.iso(ctx.now))
        ctx.session.add(reserve)
        ctx.session.flush()
        ledger.move(ctx.session, checking, reserve, r["trip_fen"], when=ctx.now, plan_id=plan_id)
        out["reserve_id"] = reserve.id
    return out


def budget_compensate(ctx: Ctx, r: dict, res: dict) -> dict:
    checking = ledger.checking(ctx.session, ctx.user.id)
    if res.get("reserve_id") and (reserve := ctx.session.get(BankAccount, res["reserve_id"])) and reserve.status == "open":
        if reserve.balance_fen:
            ledger.move(ctx.session, reserve, checking, reserve.balance_fen, when=ctx.now)
        reserve.status = "closed"
        ctx.session.add(reserve)
    if res.get("saved_fen") and (savings := ctx.session.get(BankAccount, res.get("savings_id"))):
        back = min(res["saved_fen"], savings.balance_fen)
        if back:
            ledger.move(ctx.session, savings, checking, back, when=ctx.now)
    return {"undone": True}


def budget_lines(ctx: Ctx, r: dict) -> list[str]:
    until = date.fromisoformat(r["until"])
    lines = [ctx.t(f"本月可安排 {yuan(r['income_fen'])}：", f"{yuan(r['income_fen'])} to plan this month:")]
    paid = "、".join(c["what"] for c in r["coming"]) + ("等" if r["coming_count"] > len(r["coming"]) else "")
    paid_en = ", ".join(c["what"] for c in r["coming"]) + (" and more" if r["coming_count"] > len(r["coming"]) else "")
    lines.append(ctx.t(f"· 固定开销 {yuan(r['fixed_fen'])}：留在活期，按时自动扣" + (f"（{paid}）" if paid else ""),
                       f"· Fixed costs {yuan(r['fixed_fen'])}: stay in the current account, paid automatically" + (f" ({paid_en})" if paid_en else "")))
    if r["trip_fen"]:
        note = ctx.t("（建议值：可分配部分的 25%；想改就说“旅行预算3000”）", " (suggested: 25% of what's left; to change it, say “trip budget 3000”)") if r["trip_suggested"] else ""
        lines.append(ctx.t(f"· {r['trip']}旅行预算 {yuan(r['trip_fen'])}：放进预留资金，下个月底后没用完的自动退回{note}",
                           f"· {r['trip']} trip {yuan(r['trip_fen'])}: set aside in a reserve; anything unused comes back after next month{note}"))
    if r["save_fen"]:
        note = ctx.t("（建议值：收入的 20%；想改就说“存款改成2000”）", " (suggested: 20% of the income; to change it, say “savings 2000”)") if r["save_suggested"] else ""
        lines.append(ctx.t(f"· 存款 {yuan(r['save_fen'])}：转入储蓄账户{note}", f"· Savings {yuan(r['save_fen'])}: moved to your savings account{note}"))
    lines.append(ctx.t(f"· 可自由支配 {yuan(r['free_fen'])}：到 {until.month}月{until.day}日前平均每天 {yuan(r['per_day_fen'])}",
                       f"· Free to spend {yuan(r['free_fen'])}: about {yuan(r['per_day_fen'])} a day until {until:%d %b}"))
    return lines


register(Action(
    name="month_budget", args=BudgetArgs,
    help="Plan this month's money when the salary or a sum comes in and no split is given ('刚发了8000工资，帮我安排一下这个月的钱，"
         "月底要去上海', 'plan my money this month'): code keeps the payments due before next payday, sets aside a trip "
         "budget and savings, and shows what is free per day. income_yuan (default: the last salary), trip = destination "
         "in the customer's language (上海 / Shanghai) "
         "if a trip is mentioned, trip_yuan and save_yuan only if the customer said them. Not for an explicit split "
         "('2000存储蓄，1000给妈妈': account_transfer/transfer steps).",
    resolve=budget_resolve, run=budget_run, compensate=budget_compensate,
    describe=lambda ctx, r: "\n".join(budget_lines(ctx, r)),
    reply=lambda ctx, r, res: ctx.t(
        "已按计划安排好：" + "，".join(x for x in (
            f"{yuan(r['save_fen'])} 已转入储蓄" if r["save_fen"] else "",
            f"{yuan(r['trip_fen'])} 已预留给{r['trip']}旅行" if r["trip_fen"] else "") if x)
        + f"。到发工资前每天大约可以花 {yuan(r['per_day_fen'])}。",
        "Done: " + "; ".join(x for x in (
            f"{yuan(r['save_fen'])} moved to savings" if r["save_fen"] else "",
            f"{yuan(r['trip_fen'])} set aside for the {r['trip']} trip" if r["trip_fen"] else "") if x)
        + f". Until payday you can spend about {yuan(r['per_day_fen'])} a day."),
    card=lambda ctx, r, res: {"type": "month_budget", "income_fen": r["income_fen"], "fixed_fen": r["fixed_fen"],
                              "trip": r["trip"], "trip_fen": r["trip_fen"], "save_fen": r["save_fen"], "free_fen": r["free_fen"]},
    rule="Y_INTERNAL_MOVE",
    examples=["我刚发了8000工资，帮我安排一下这个月的钱，月底还要去上海", "I just got paid 8000, plan my month"],
))

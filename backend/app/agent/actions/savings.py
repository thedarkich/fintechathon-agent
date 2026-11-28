"""Smart Savings in the chat (docs: Foxy Smart Savings PRD V1.0): the two deposits, a goal plan, and opening, topping
up and withdrawing. The model only reads the customer's words; code decides which deposit fits, works out every figure
and posts only after the customer approves the exact terms on a card.

- savings_products (green): both deposits side by side: rate and its period, lock-up, access. Advice only.
- savings_plan (green, read-only): a goal ('6个月后买8000的电脑'), money not needed for a year, or trouble saving.
  It asks first, then for the facts it needs; it reads the current account only with permission; self-reported
  figures are labelled as such. A need sooner than 12 months never gets the fixed deposit. A negative or zero monthly
  surplus explains the gap and suggests no lock-up. It creates no recurring debit and posts nothing.
- deposit_open (FL01 yellow; FD01 red: it locks the money for 12 months): bound to one product, amount, source,
  destination and terms version. A fixed deposit for money needed within 12 months is blocked; switching to the
  flexible deposit is the customer's choice, and still needs its own approval. Declining ends it with no debit.
- deposit_topup, deposit_withdraw (yellow): flexible accounts only; a fixed deposit can't come out before maturity.
- deposits_list (green): what the customer holds.
"""

from __future__ import annotations

import math
import re
from typing import Literal

from pydantic import Field
from sqlmodel import select

from app import clock, deposits
from app.agent.core import Action, Args, Ask, Ctx, Refuse, register
from app.bank import ledger
from app.models import BankAccount, DepositContract, FlexibleDeposit, InvestPlan, SavingsPlan
from app.money import to_fen, yuan

YES_NO = [{"value": "yes", "label_zh": "好，帮我算", "label_en": "Yes, work it out"},
          {"value": "no", "label_zh": "不用了", "label_en": "No thanks"}]
DEPOSIT_NOTE = ("存款不是投资，演示利率为模拟参数。", "A deposit is not an investment; the rates are simulated.")


def product_view(ctx: Ctx, p: deposits.Product) -> dict:
    zh = ctx.lang == "zh"
    fixed = p.kind == "fixed"
    return {"code": p.code, "version": p.version, "kind": p.kind, "name": p.name[0 if zh else 1], "rate": p.rate[0 if zh else 1],
            "term": ctx.t("12 个月", "12 months") if fixed else ctx.t("无固定期限", "No fixed term"),
            "access": ctx.t("到期前不能支取", "No access before maturity") if fixed else ctx.t("随时存取", "Any time"),
            "interest": ctx.t("到期一次付息，单利", "Paid at maturity, simple") if fixed
            else ctx.t("按每日余额计算，每月底结息", "On each day's closing balance, credited after each month"),
            "example": ctx.t("存 ¥10,000，到期得 ¥10,500", "¥10,000 pays ¥10,500 at maturity") if fixed
            else ctx.t("¥10,000 放满一个月得 ¥10", "¥10,000 for a full month earns ¥10")}


def holdings(ctx: Ctx) -> list[dict]:
    zh = ctx.lang == "zh"
    out = []
    for c in ctx.session.exec(select(DepositContract).where(DepositContract.user_id == ctx.user.id).order_by(DepositContract.opened_on)).all():
        out.append({"id": c.id, "kind": "fixed", "product": c.product_code, "name": deposits.FD01.name[0 if zh else 1],
                    "balance_fen": c.principal_fen if c.status == "open" else 0, "status": c.status, "opened_on": c.opened_on,
                    "matures_on": c.matures_on, "interest_fen": c.interest_fen, "rate": deposits.FD01.rate[0 if zh else 1]})
    for f in ctx.session.exec(select(FlexibleDeposit).where(FlexibleDeposit.user_id == ctx.user.id, FlexibleDeposit.status == "open")
                              .order_by(FlexibleDeposit.opened_on)).all():
        account = ctx.session.get(BankAccount, f.account_id)
        out.append({"id": f.id, "kind": "flexible", "product": f.product_code, "name": f.name, "balance_fen": account.balance_fen if account else 0,
                    "status": f.status, "opened_on": f.opened_on, "matures_on": None,
                    "interest_fen": deposits.accrued_this_month(ctx.session, f, ctx.today), "rate": deposits.FL01.rate[0 if zh else 1]})
    return out


# --- A: the two deposits ---


def products_run(ctx: Ctx, r: dict) -> dict:
    return {"products": [product_view(ctx, p) for p in deposits.CATALOGUE.values()], "held": holdings(ctx)}


def products_reply(ctx: Ctx, r: dict, res: dict) -> str:
    fd, fl = res["products"]
    return ctx.t(f"本行有两种存款：\n· {fd['name']}：{fd['rate']}，锁定 12 个月，到期前不能支取，{fd['example']}。\n"
                 f"· {fl['name']}：{fl['rate']}，没有固定期限，随时存取，{fl['example']}。\n"
                 "钱一年内可能要用，选灵活存款；一年都用不到，定期利率更高。选好产品和金额告诉我，我再给你确认卡片。" + deposits.SIMULATED[0],
                 f"The bank has two deposits:\n· {fd['name']}: {fd['rate']}, locked for 12 months, no access before maturity; {fd['example']}.\n"
                 f"· {fl['name']}: {fl['rate']}, no fixed term, money in and out any time; {fl['example']}.\n"
                 "If you may need the money within a year, the flexible one keeps it reachable; if not, the fixed one pays more. Tell "
                 "me the product and amount and I'll show you a card to confirm. " + deposits.SIMULATED[1])


register(Action(
    name="savings_products", args=Args,
    help="The bank's two deposits compared (spare cash to earn interest, 存款利率, 定期和活期哪个好): FD01 fixed 5.00% a year, "
         "12 months, no early access; FL01 flexible 0.10% a month, any time. Advice only; nothing is opened.",
    resolve=lambda ctx, a: {}, run=products_run, describe=lambda ctx, r: ctx.t("查看存款产品", "Show the deposits"),
    reply=products_reply, card=lambda ctx, r, res: {"type": "savings_products", **res},
    examples=["我有点闲钱想吃利息", "定期存款利率多少", "I have spare cash and want to earn interest"],
))


# --- B, C, D: a plan, read-only ---


class PlanArgs(Args):
    intent: Literal["goal", "idle", "struggle"] = "goal"
    goal: str | None = Field(default=None, max_length=20)
    target_yuan: float | None = Field(default=None, ge=0, le=10_000_000)  # what the goal costs; 0 = not known
    months: int | None = Field(default=None, ge=1, le=120)
    have_yuan: float | None = Field(default=None, ge=0, le=10_000_000)  # already set aside for it ('I have 3000 now')
    monthly_yuan: float | None = Field(default=None, ge=0, le=10_000_000)  # what they want to put in each month
    asked: bool = False  # they asked for help or an analysis: that is the permission to look at the account
    consent: Literal["yes", "no"] | None = None
    reserve_yuan: float | None = Field(default=None, ge=0, le=10_000_000)  # only if they said it
    need_within_year: Literal["yes", "no"] | None = None
    extra_monthly_spending_yuan: float | None = Field(default=None, ge=0, le=10_000_000)  # hypothetical only


def account_facts(ctx: Ctx) -> dict:
    """What the bank already knows, worked out by code from the customer's own records: the salary, the average
    spending of the last three full months and where it goes, what is left each month, the balances and the payments
    already due before payday. Every figure here is labelled 'from your account' wherever it is shown."""
    from app.agent.actions.budget import last_salary_fen
    from app.agent.actions.knowledge import safe_run
    from app.bank import analysis
    from app.bank.categories import label

    months = []
    for offset in (-1, -2, -3):
        first, end = analysis.period_bounds("month", ctx.today, offset)
        months.append(analysis.spending(ctx.session, ctx.user.id, first, end))
    used = [m for m in months if m["count"]] or months[:1]
    spend = round(sum(m["spend_fen"] for m in used) / len(used))
    salary = last_salary_fen(ctx)
    income = salary or round(sum(m["income_fen"] for m in used) / len(used))
    totals: dict[str, int] = {}
    for m in used:
        for c in m["categories"]:
            totals[c["category"]] = totals.get(c["category"], 0) + c["fen"]
    top = [{"category": c, "name": label(c, ctx.lang), "fen": round(v / len(used))}
           for c, v in sorted(totals.items(), key=lambda kv: -kv[1])[:3]]
    savings = ctx.session.exec(select(BankAccount).where(BankAccount.user_id == ctx.user.id, BankAccount.kind == "savings",
                                                        BankAccount.status == "open")).first()
    safe = safe_run(ctx, {})
    investing = sum(p.amount_fen for p in ctx.session.exec(select(InvestPlan).where(
        InvestPlan.user_id == ctx.user.id, InvestPlan.status == 'active')))
    goals = sum(p.monthly_fen for p in ctx.session.exec(select(SavingsPlan).where(
        SavingsPlan.user_id == ctx.user.id, SavingsPlan.status == 'active', SavingsPlan.by >= ctx.today.isoformat())))
    # Wealth debits and transfers to own goal reserves are not consumption spending.
    # Subscriptions and outgoing payments already included in spending are NOT subtracted again.
    return {"income_fen": income, "salary_found": bool(salary), "spend_fen": spend, "surplus_fen": income - spend, "months": len(used),
            "monthly_investing_fen": investing, "monthly_saving_goals_fen": goals,
            "commitments_fen": investing + goals, "available_monthly_fen": income - spend - investing - goals,
            "top": top, "checking_fen": ledger.checking(ctx.session, ctx.user.id).balance_fen,
            "savings_fen": savings.balance_fen if savings else 0, "due_fen": sum(c["fen"] for c in safe["coming"]),
            "reserve_fen": spend * 3}


def plan_resolve(ctx: Ctx, a: PlanArgs) -> dict:
    goal = a.goal or ctx.t("这笔钱", "this")
    if ctx.lang == 'en' and goal == '日本旅行':
        goal = 'Japan trip'
    # the one question the PRD keeps: may the bank look at the account? Asking for help, or giving their own saving
    # figures (what they have, what they'll put in), already invites the analysis
    if a.consent is None and not a.asked and not (a.have_yuan or a.monthly_yuan):
        what = {"goal": ctx.t(f"想在 {a.months} 个月后为{goal}准备一笔钱" if a.months else f"想为{goal}存钱",
                              f"to have money ready for {goal} in {a.months} months" if a.months else f"to save for {goal}"),
                "idle": ctx.t("有一笔钱暂时用不到", "money you won't need for a while"),
                "struggle": ctx.t("想存钱但总是存不下", "trouble putting money aside")}[a.intent]
        raise Ask("consent", f"听起来你{what}。要我看一下你的收入、开销和余额，帮你算一个计划吗？",
                  f"It sounds like you want {what}. Shall I look at your income, spending and balances and work out a plan?", YES_NO)
    if a.consent == "no":
        raise Refuse("DECLINED", "好的，不做计划。需要时随时说。", "OK, no plan. Ask whenever you like.")
    f = account_facts(ctx)
    f['available_monthly_fen'] = f['surplus_fen'] - f.get('commitments_fen', 0)
    reserve = to_fen(a.reserve_yuan) if a.reserve_yuan is not None else f["reserve_fen"]
    baseline = dict(f)
    extra = to_fen(a.extra_monthly_spending_yuan) if a.extra_monthly_spending_yuan is not None else 0
    if extra:
        f = {**f, "spend_fen": f["spend_fen"] + extra, "surplus_fen": f["surplus_fen"] - extra,
             "available_monthly_fen": f['available_monthly_fen'] - extra}
        if a.reserve_yuan is None:
            reserve = f["spend_fen"] * 3
    base = {"facts": f, "baseline_facts": baseline, "extra_spending_fen": extra,
            "reserve_fen": reserve, "reserve_said": a.reserve_yuan is not None}
    if a.intent == "struggle":
        if f["available_monthly_fen"] <= 0:
            return {**base, "intent": "struggle", "kind": "gap"}
        monthly = min(f['available_monthly_fen'], max(f["available_monthly_fen"] * 3 // 10 // 10_000 * 10_000, 10_000))
        return {**base, "intent": "struggle", "kind": "habit", "monthly_fen": monthly, "projection": deposits.projection(0, monthly, 12),
                "product": "FL01"}
    if a.intent == "idle":
        target = to_fen(a.target_yuan) if a.target_yuan else 0
        if not target:
            raise Ask("target_yuan", "大概是多少钱？", "About how much is it?")
        free = f["checking_fen"] + f["savings_fen"] - reserve - f["due_fen"]
        lockable = max(min(target, free), 0) // 10_000 * 10_000
        fixed_ok = a.need_within_year != "yes" and lockable > 0
        return {**base, "intent": "idle", "kind": "lock" if fixed_ok else "flexible", "target_fen": target, "lockable_fen": lockable,
                "product": "FD01" if fixed_ok else "FL01",
                "interest_fen": deposits.fixed_interest(lockable, deposits.FD01.annual_bp) if fixed_ok else None,
                "matures_on": deposits.maturity(ctx.today).isoformat() if fixed_ok else None}
    # a goal: what they have, what they'll add, what it costs and by when, set against what the account shows
    months = a.months
    if months is None:
        raise Ask("months", "大概几个月以后要用这笔钱？说个月数就行，比如 6。", "In about how many months do you need it? A number of months, e.g. 6.")
    have = to_fen(a.have_yuan) if a.have_yuan else 0
    target = to_fen(a.target_yuan) if a.target_yuan else 0
    needed = math.ceil(max(target - have, 0) / months / 100) * 100 if target else 0
    capacity = max(f["available_monthly_fen"] // 2 // 100 * 100, 0)  # keep half of uncommitted cash flow
    if a.monthly_yuan is not None:
        monthly = to_fen(a.monthly_yuan)
        monthly_source = "you"
    elif target:
        monthly = min(needed, capacity)
        monthly_source = "needed" if monthly == needed else "capacity"
    else:  # neither a cost nor a monthly amount: start from what the account can spare, about half of what's left
        monthly = max(f["available_monthly_fen"] // 2 // 10_000 * 10_000, 0)
        monthly_source = "suggested"
    projection = deposits.projection(have, monthly, months)
    headroom = f["available_monthly_fen"] - monthly
    return {**base, "intent": "goal", "kind": "goal", "goal": goal, "months": months, "have_fen": have, "target_fen": target,
            "monthly_fen": monthly, "monthly_source": monthly_source, "needed_monthly_fen": needed, "capacity_fen": capacity, "headroom_fen": headroom, "affordable": headroom >= 0,
            "reaches_target": not target or projection["balance_fen"] >= target, "projection": projection,
            "checking_after_fen": f["checking_fen"] - have, "reserve_ok": f["checking_fen"] + f["savings_fen"] - have >= reserve,
            "longer_months": math.ceil(max(target - have, 0) / monthly) if target and monthly > 0 and projection["balance_fen"] < target else None,
            "product": "FL01", "fixed_excluded": months < 12}


def plan_run(ctx: Ctx, r: dict) -> dict:
    return r  # a projection: it posts nothing and sets up no debit


def facts_lines(ctx: Ctx, f: dict) -> list[str]:
    top = ctx.t("、".join(f"{c['name']} {yuan(c['fen'])}" for c in f["top"]), ", ".join(f"{c['name']} {yuan(c['fen'])}" for c in f["top"]))
    return [ctx.t(f"从你的账户看：每月工资 {yuan(f['income_fen'])}，近 {f['months']} 个月平均每月花 {yuan(f['spend_fen'])}（最多的是{top}），"
                  f"每月大约能剩 {yuan(f['surplus_fen'])}。活期 {yuan(f['checking_fen'])}，储蓄 {yuan(f['savings_fen'])}，发工资前还有 {yuan(f['due_fen'])} 要扣。",
                  f"From your account: salary {yuan(f['income_fen'])} a month, average spending {yuan(f['spend_fen'])} over the last "
                  f"{f['months']} months (most on {top}), so about {yuan(f['surplus_fen'])} left each month. Current account "
                  f"{yuan(f['checking_fen'])}, savings {yuan(f['savings_fen'])}, {yuan(f['due_fen'])} due before payday.")]


def plan_reply(ctx: Ctx, r: dict, res: dict) -> str:
    f = r["facts"]
    lines = facts_lines(ctx, r.get('baseline_facts', f))
    if f.get('commitments_fen'):
        lines.append(ctx.t(f"另有每月存钱和定投计划 {yuan(f['commitments_fen'])}；扣除后可安排 {yuan(f['available_monthly_fen'])}。",
                           f"Existing saving and investing plans use {yuan(f['commitments_fen'])}/month; {yuan(f['available_monthly_fen'])} remains after them."))
    if r.get('extra_spending_fen'):
        lines.append(ctx.t(f"以下是假设每月多花 {yuan(r['extra_spending_fen'])} 的结果，不是实际流水。",
                           f"The following assumes {yuan(r['extra_spending_fen'])} extra spending each month; these are not recorded transactions."))
    if r["intent"] == "struggle" and r["kind"] == "gap":
        biggest = f["top"][0] if f["top"] else None
        lines.append(ctx.t("扣除开销和已有存钱、定投计划后已无月度余量，先别把钱锁进定期。" + (f"最大的一项是{biggest['name']}（每月约 {yuan(biggest['fen'])}），从这里减最有效。" if biggest else "")
                           + "说“上个月钱花哪了”可以看明细。",
                           "Spending and existing plans leave no monthly headroom, so don't lock money away yet. " + (f"The biggest item is {biggest['name']} (about "
                           f"{yuan(biggest['fen'])} a month): that's where cutting helps most. " if biggest else "") + "Ask “where did my money go last month” for the detail."))
        lines.append(deposits.SIMULATED[0 if ctx.lang == "zh" else 1])
        return "\n".join(lines)
    if r["intent"] == "struggle":
        p = r["projection"]
        lines.append(ctx.t(f"建议发工资后先每月存 {yuan(r['monthly_fen'])}（约为结余的三成）到灵活存款，随时能取，剩下的照常花。一年后约有 {yuan(p['balance_fen'])}"
                           f"（利息约 {yuan(p['interest_fen'])}，估算）。点下面的按钮就能开始，确认前不会扣款。",
                           f"Put {yuan(r['monthly_fen'])} a month (about 30% of what's left) into a flexible deposit right after payday, reachable "
                           f"any time; spend the rest as usual. In a year that's about {yuan(p['balance_fen'])} ({yuan(p['interest_fen'])} interest, "
                           f"an estimate). The button below starts it; nothing moves until you confirm."))
        return "\n".join(lines)
    if r["intent"] == "idle":
        if r["kind"] == "lock":
            lines.append(ctx.t(f"留出应急钱 {yuan(r['reserve_fen'])}（约 3 个月开销）和发工资前要扣的钱，可以锁定 {yuan(r['lockable_fen'])} 存定期："
                               f"{deposits.FD01.rate[0]}，{r['matures_on']} 到期，利息 {yuan(r['interest_fen'])}，到期前不能支取。点下面的按钮就能存，确认前不会扣款。",
                               f"Keeping {yuan(r['reserve_fen'])} for emergencies (about 3 months of spending) and what's due before payday, "
                               f"{yuan(r['lockable_fen'])} can go into the fixed deposit: {deposits.FD01.rate[1]}, maturing {r['matures_on']}, "
                               f"{yuan(r['interest_fen'])} interest, no access before then. The button below puts it in; nothing moves until you confirm."))
        else:
            lines.append(ctx.t("留出应急钱以后不剩可以锁定的钱，或者一年内可能要用，所以不建议定期；灵活存款随时能取，" + deposits.FL01.rate[0] + "。",
                               "After the emergency cash there's nothing left to lock away, or you may need it within a year, so not the fixed "
                               "deposit; a flexible deposit stays reachable: " + deposits.FL01.rate[1] + "."))
        lines.append(deposits.SIMULATED[0 if ctx.lang == "zh" else 1])
        return "\n".join(lines)
    p = r["projection"]
    source = {"you": ctx.t("按你说的", "as you said"), "needed": ctx.t("为了按时攒够", "to get there in time"),
              "capacity": ctx.t("按结余的一半留有余量", "keeping half your surplus as headroom"),
              "suggested": ctx.t("按你每月结余的一半", "about half of what's left each month")}[r["monthly_source"]]
    lines.append(ctx.t(f"{r['goal']}：现有 {yuan(r['have_fen'])}，{source}每月存 {yuan(r['monthly_fen'])}，{r['months']} 个月后约有 {yuan(p['balance_fen'])}"
                       f"（本金 {yuan(p['principal_fen'])}，利息约 {yuan(p['interest_fen'])}，估算）。",
                       f"{r['goal']}: {yuan(r['have_fen'])} now and {yuan(r['monthly_fen'])} a month ({source}) gives about "
                       f"{yuan(p['balance_fen'])} in {r['months']} month{'' if r['months'] == 1 else 's'} ({yuan(p['principal_fen'])} paid in, about {yuan(p['interest_fen'])} interest, an estimate)."))
    if r["target_fen"]:
        lines.append(ctx.t(f"目标 {yuan(r['target_fen'])}：" + ("能按时攒够。" if r["reaches_target"] else f"还差 {yuan(r['target_fen'] - p['balance_fen'])}。"),
                           f"Target {yuan(r['target_fen'])}: " + ("you get there in time." if r["reaches_target"] else f"{yuan(r['target_fen'] - p['balance_fen'])} short.")))
    if r["affordable"]:
        lines.append(ctx.t(f"扣除已有计划后每月能剩 {yuan(f['available_monthly_fen'])}，存完还有 {yuan(r['headroom_fen'])} 余量，可以做到。",
                           f"After existing plans, {yuan(f['available_monthly_fen'])} is left each month; saving this leaves {yuan(r['headroom_fen'])} headroom."))
    else:
        lines.append(ctx.t(f"每月存 {yuan(r['monthly_fen'])} 比扣除已有计划后的结余 {yuan(f['available_monthly_fen'])} 多 {yuan(-r['headroom_fen'])}。"
                           + (f"可以把时间放宽到约 {r['longer_months']} 个月，" if r["longer_months"] else "") + "或者先从开销最大的一项减。",
                           f"{yuan(r['monthly_fen'])} a month is {yuan(-r['headroom_fen'])} more than the {yuan(f['available_monthly_fen'])} left after existing plans. "
                           + (f"Stretch it to about {r['longer_months']} months, " if r["longer_months"] else "") + "or cut the biggest spending item first."))
    lines.append(ctx.t(f"建议用灵活存款（{deposits.FL01.rate[0]}，随时能取）" + ("；不到一年要用，不适合定期。" if r["fixed_excluded"] else "。"),
                       f"A flexible deposit fits ({deposits.FL01.rate[1]}, reachable any time)" + ("; you need it within a year, so not the fixed deposit." if r["fixed_excluded"] else ".")))
    if not r["reserve_ok"]:
        lines.append(ctx.t(f"注意：存入现有的钱后，活期加储蓄会低于约 3 个月开销的应急钱 {yuan(r['reserve_fen'])}。",
                           f"Note: after putting in what you have, your current account and savings together would drop below {yuan(r['reserve_fen'])} of emergency cash (about 3 months of spending)."))
    if r.get("longer_months") and r["monthly_source"] == "capacity":
        lines.append(ctx.t(f"按期达到目标需要每月 {yuan(r['needed_monthly_fen'])}；当前建议金额约需 {r['longer_months']} 个月（不计利息）。可以减少开支、调整预算或延后出行。",
                           f"The deadline needs {yuan(r['needed_monthly_fen'])} a month; this contribution needs about {r['longer_months']} months before interest. Reduce spending, lower the budget or travel later."))
    first = r["have_fen"] or r["monthly_fen"]
    if first:
        lines.append(ctx.t("这只是估算，不会自动扣款；点下面的按钮开一个灵活存款，确认后才存入。",
                           "An estimate: nothing is debited automatically. The button below opens the flexible deposit, and nothing moves until you confirm."))
    return "\n".join(lines)


def next_step(ctx: Ctx, r: dict) -> dict | None:
    """The plan's last line as a button: the request it sends, and its label. Opening still goes through its own card."""
    if r["intent"] == "goal":
        first = r["have_fen"] or r["monthly_fen"]
        if not first:
            return None
        name = r["goal"]
        return {"label": ctx.t(f"开一个灵活存款“{name}”，存 {yuan(first)}", f"Open a flexible deposit “{name}” with {yuan(first)}"),
                "say": ctx.t(f"开一个灵活存款叫{name}，存{first // 100}元", f"open a flexible deposit called {name} with {first // 100}")}
    if r["intent"] == "struggle" and r["kind"] == "habit":
        return {"label": ctx.t(f"开一个灵活存款，先存 {yuan(r['monthly_fen'])}", f"Open a flexible deposit with {yuan(r['monthly_fen'])}"),
                "say": ctx.t(f"开一个灵活存款，存{r['monthly_fen'] // 100}元", f"open a flexible deposit with {r['monthly_fen'] // 100}")}
    if r["intent"] == "idle" and r["kind"] == "lock":
        return {"label": ctx.t(f"存 {yuan(r['lockable_fen'])} 定期（12 个月）", f"Put {yuan(r['lockable_fen'])} in a fixed deposit (12 months)"),
                "say": ctx.t(f"存{r['lockable_fen'] // 100}元定期", f"put {r['lockable_fen'] // 100} in a fixed deposit")}
    if r["intent"] == "idle":
        return {"label": ctx.t("看看灵活存款", "See the flexible deposit"), "say": ctx.t("开一个灵活存款", "open a flexible deposit")}
    return None


def plan_basis(ctx: Ctx, r: dict) -> list[str]:
    f = r["facts"]
    lines = [ctx.t(
        f"账户记录：月工资 {yuan(f['income_fen'])} − 近 {f['months']} 个月平均开销 {yuan(f['spend_fen'])} = 每月结余 {yuan(f['surplus_fen'])}。",
        f"Your records show {yuan(f['income_fen'])} monthly salary − {yuan(f['spend_fen'])} average spending over {f['months']} months = {yuan(f['surplus_fen'])} left each month.")]
    if r.get("extra_spending_fen"):
        actual = r['baseline_facts']
        lines[0] = ctx.t(
            f"假设每月多花 {yuan(r['extra_spending_fen'])}：历史开销 {yuan(actual['spend_fen'])} → {yuan(f['spend_fen'])}，结余 {yuan(f['surplus_fen'])}。账户流水没有改变。",
            f"What-if spending rises {yuan(r['extra_spending_fen'])}/month: recorded {yuan(actual['spend_fen'])} → {yuan(f['spend_fen'])}; surplus {yuan(f['surplus_fen'])}. Account records are unchanged.")
    if r["intent"] == "goal":
        reason = {
            "you": ctx.t("按你指定的金额", "Using the amount you chose"),
            "needed": ctx.t("按目标差额分摊到剩余月份", "Dividing the remaining target across the months available"),
            "capacity": ctx.t("目标所需金额超出结余的一半，先按可负担金额存", "The target needs more than half your surplus; start with the affordable amount"),
            "suggested": ctx.t("建议先存结余的一半，向下取整到百元", "Suggested saving uses half your surplus, rounded down to ¥100"),
        }[r["monthly_source"]]
        if r.get("target_fen") and r["monthly_source"] != "you":
            lines.append(ctx.t(
                f"（目标 {yuan(r['target_fen'])} − 已存 {yuan(r['have_fen'])}）÷ {r['months']} 个月，向上取整需 {yuan(r['needed_monthly_fen'])}/月。"
                f"扣除已有计划后结余的一半为 {yuan(r['capacity_fen'])}/月；建议存 {yuan(r['monthly_fen'])}，留 {yuan(r['headroom_fen'])} 余量。",
                f"({yuan(r['target_fen'])} target − {yuan(r['have_fen'])} saved) ÷ {r['months']} months needs {yuan(r['needed_monthly_fen'])}/month, rounded up. "
                f"Half your surplus after existing plans is {yuan(r['capacity_fen'])}/month. Save {yuan(r['monthly_fen'])}, keeping {yuan(r['headroom_fen'])} headroom."))
        else:
            lines.append(ctx.t(
                f"{reason}：每月存 {yuan(r['monthly_fen'])}，每月余量 {yuan(r['headroom_fen'])}。",
                f"{reason}. Saving {yuan(r['monthly_fen'])} leaves {yuan(r['headroom_fen'])} of monthly headroom."))
    elif r["intent"] == "struggle" and r["kind"] != "gap":
        lines.append(ctx.t(
            f"先按扣除已有计划后结余约三成存 {yuan(r['monthly_fen'])}/月，不超过可用结余。",
            f"Start with about 30% of the surplus after existing plans, {yuan(r['monthly_fen'])} a month, capped at available cash flow."))
    elif r["intent"] == "idle":
        lines.append(ctx.t(
            f"活期和储蓄共 {yuan(f['checking_fen'] + f['savings_fen'])}，扣除应急储备 {yuan(r['reserve_fen'])} 和近期账单 {yuan(f['due_fen'])}，在你的预算内可存 {yuan(r['lockable_fen'])}。",
            f"Current and savings accounts total {yuan(f['checking_fen'] + f['savings_fen'])}. After {yuan(r['reserve_fen'])} emergency cash and {yuan(f['due_fen'])} upcoming bills, {yuan(r['lockable_fen'])} fits your stated budget."))
    if r["intent"] != "idle":
        if f.get('commitments_fen'):
            lines[1 if len(lines) > 1 else 0] += ctx.t(
                f" 已扣除现有存钱、定投计划 {yuan(f['commitments_fen'])}/月，可安排 {yuan(f['available_monthly_fen'])}。",
                f" This already deducts {yuan(f['commitments_fen'])}/month in existing saving and investing plans, leaving {yuan(f['available_monthly_fen'])} available.")
        lines.append(ctx.t(
            f"现有活期 {yuan(f['checking_fen'])}，储蓄 {yuan(f['savings_fen'])}；发工资前账单 {yuan(f['due_fen'])}。",
            f"Current account {yuan(f['checking_fen'])}, savings {yuan(f['savings_fen'])}; {yuan(f['due_fen'])} in bills before payday."))
    return lines


def goal_options(ctx: Ctx, r: dict) -> list[dict]:
    """Compare two funding methods; a fixed deposit needs cash now, not twelve future contributions."""
    if r["intent"] != "goal":
        return []
    f, months = r["facts"], r["months"]
    available = max(0, min(f["checking_fen"] - f["due_fen"],
                          f["checking_fen"] + f["savings_fen"] - r["reserve_fen"] - f["due_fen"]))
    first = r["have_fen"] or r["monthly_fen"]
    target = r["target_fen"]
    # Round up to the cent; never count interest on contributions that have not been made.
    principal = ((target * 10_000 + 10_000 + deposits.FD01.annual_bp - 1) // (10_000 + deposits.FD01.annual_bp)
                 if target else r["have_fen"])
    maturity = deposits.maturity(ctx.today)
    due = deposits.maturity(ctx.today, months)
    fixed_ok = bool(principal > 0 and principal <= available and maturity <= due)
    flexible_ok = 0 < first <= available
    fixed_reason = (ctx.t("到期晚于出行时间。", "Matures after your trip.") if maturity > due else
                    ctx.t("需要现在拿出一笔本金；尚无可用首笔金额。", "Needs a lump sum today; no opening amount is available.") if not principal else
                    ctx.t("保留应急钱和近期账单后，活期可用金额不足。", "Not enough current-account cash after emergency savings and upcoming bills.") if principal > available else
                    ctx.t("可选择动用现有账户资金；这不是已经为旅行存好的钱。", "An option using existing account cash, not money already saved for this trip."))
    return [
        {"product": "FL01", "name": ctx.t("活期方案 · 灵活存款", "Accessible option · flexible deposit"),
         "terms": {"early_access": True, "term_months": 0, "funding": "monthly_contributions", "monthly_bp": int(deposits.FL01.monthly_rate * 10000)},
         "recommended": flexible_ok, "rate": deposits.FL01.rate[0 if ctx.lang == "zh" else 1],
         "amount_fen": first, "monthly_fen": r["monthly_fen"], "balance_fen": r["projection"]["balance_fen"],
         "interest_fen": r["projection"]["interest_fen"], "date": due.isoformat(), "available": flexible_ok,
         "pro": ctx.t("随时可取，适合逐月积累和临时更改行程。", "Access any time; suits monthly saving and changing travel dates."),
         "con": ctx.t("演示利率较低；余额为月初存入的估算。", "Lower prototype rate; estimate assumes contributions at the start of each month."),
         "reason": ctx.t(f"已为目标存下 {yuan(r['have_fen'])}；按收入和开销逐月积累。" if not r['have_fen'] else "从已有目标储蓄继续积累。",
                         f"Already set aside: {yuan(r['have_fen'])}. Build it monthly from income after spending."),
         "action": {"product": "FL01", "amount_yuan": first / 100, "name": r["goal"], "need_months": months} if flexible_ok else None},
        {"product": "FD01", "name": ctx.t("定期方案 · 12 个月", "Fixed option · 12 months"),
         "terms": {"early_access": False, "term_months": 12, "funding": "upfront_principal", "annual_bp": deposits.FD01.annual_bp},
         "recommended": False, "rate": deposits.FD01.rate[0 if ctx.lang == "zh" else 1],
         "amount_fen": principal, "monthly_fen": 0,
         "balance_fen": principal + deposits.fixed_interest(principal, deposits.FD01.annual_bp),
         "interest_fen": deposits.fixed_interest(principal, deposits.FD01.annual_bp),
         "date": maturity.isoformat(), "available": fixed_ok,
         "pro": ctx.t("今天一次存入，按约定演示利率在到期时收回本息。", "One deposit today, principal and interest returned at maturity at the prototype rate."),
         "con": ctx.t("到期前不能取；以后每月新存的钱各锁定 12 个月，不能都赶上同一天出行。", "No early access. Later monthly deposits each lock for another 12 months; they will not all mature by this trip."),
         "reason": fixed_reason,
         "action": {"product": "FD01", "amount_yuan": principal / 100, "need_months": months} if fixed_ok else None},
    ]


def plan_card(ctx: Ctx, r: dict, res: dict) -> dict:
    f = r["facts"]
    bank, you, est = ctx.t("你的账户", "Your account"), ctx.t("你说的", "You said"), ctx.t("估算", "Estimate")
    actual = r.get('baseline_facts', f)
    sources = [{"label": ctx.t("每月工资", "Monthly salary"), "fen": actual["income_fen"], "source": bank},
               {"label": ctx.t(f"近 {f['months']} 个月平均开销", f"Average spending, {f['months']} months"), "fen": actual["spend_fen"], "source": bank},
               {"label": ctx.t("每月结余", "Left each month"), "fen": actual["surplus_fen"], "source": bank},
               {"label": ctx.t("活期余额", "Current account"), "fen": f["checking_fen"], "source": bank},
               {"label": ctx.t("应急钱（约 3 个月开销）", "Emergency cash (about 3 months)"), "fen": r["reserve_fen"], "source": you if r["reserve_said"] else est}]
    for key, zh, en in (("have_fen", "已有", "Already have"), ("target_fen", "目标", "Target")):
        if r.get(key) is not None:
            sources.append({"label": ctx.t(zh, en), "fen": r[key], "source": you})
    if r.get("monthly_fen") is not None and r["intent"] == "goal":
        sources.append({"label": ctx.t("每月存", "Each month"), "fen": r["monthly_fen"], "source": you if r["monthly_source"] == "you" else est})
    sources.extend([
        {"label": ctx.t("已有存钱和定投计划", "Existing saving and investing plans"), "fen": actual.get("commitments_fen", 0), "source": bank},
        {"label": ctx.t("扣除已有计划后", "After existing plans"), "fen": actual.get("available_monthly_fen", actual["surplus_fen"]), "source": bank},
    ])
    keep = {k: r.get(k) for k in ("intent", "kind", "goal", "target_fen", "months", "monthly_fen", "headroom_fen", "affordable",
                                   "checking_after_fen", "reserve_fen", "lockable_fen", "interest_fen", "matures_on", "product",
                                   "fixed_excluded", "longer_months", "have_fen", "reaches_target", "reserve_ok", "needed_monthly_fen", "capacity_fen")}
    return {"type": "savings_plan", **keep, "next": next_step(ctx, r), "earmarked_fen": r.get("have_fen"), "cashflow": "negative" if r.get("kind") == "gap" else None,
            "basis": plan_basis(ctx, r), "account": r.get("baseline_facts", f),
            "scenario": {"hypothetical": True, "extra_spending_fen": r["extra_spending_fen"],
                         "spend_fen": f["spend_fen"], "surplus_fen": f["surplus_fen"],
                         "available_monthly_fen": f["available_monthly_fen"],
                         "reserve_fen": r["reserve_fen"]} if r.get("extra_spending_fen") else None,
            "options": goal_options(ctx, r), "sources": sources, "spending_top": f["top"], "projection": r.get("projection"),
            "assumptions": ctx.t("工资和开销取自你的流水；估算：每月月初存入，利率不变，演示利率", "Salary and spending from your records; estimate: paid in at each month's start, today's rate, simulated rates")}


register(Action(
    name="savings_plan", args=PlanArgs,
    help="For hypothetical higher spending, extra_monthly_spending_yuan is the extra monthly expense, not a saving contribution. "
         "A read-only savings plan the bank works out from the customer's own salary, spending and balances. intent goal: a "
         "purchase, trip or event with a time ('想6个月后买一台8000的电脑', 'trip to Japan in 6 months, I have 3000 now and want to "
         "put in 2000 a month'): goal, months, target_yuan (its cost, only if said), have_yuan (already set aside), "
         "monthly_yuan (what they'll put in each month). A travel budget is a target, not money already held. Zero saved "
         "means have_yuan=0; a one-year trip is still goal, not idle. intent idle: money not needed for a while ('1万块大概一年用不到'): "
         "target_yuan; need_within_year=no. intent struggle: trouble saving ('我总是存不下钱'). asked=true when they ask for "
         "help, a plan or an analysis. Fill only what was said. Never opens anything.",
    resolve=plan_resolve, run=plan_run, describe=lambda ctx, r: ctx.t("做存钱计划", "Work out a savings plan"),
    reply=plan_reply, card=plan_card,
    examples=["想6个月后买一台8000的电脑", "我有1万块大概一年都用不到", "我总是存不下钱", "I want an 8000 laptop in six months"],
))


# --- opening, topping up, withdrawing ---


class OpenArgs(Args):
    product: Literal["FD01", "FL01", "none"] | None = None
    amount_yuan: float | None = Field(default=None, gt=0, le=1_000_000_000)
    name: str | None = Field(default=None, max_length=20)
    need_months: int | None = Field(default=None, ge=0, le=120)  # when the money is needed, if the customer said


def clean_name(text: str | None, fallback: str) -> str:
    text = re.sub(r"[^\w一-鿿 ·-]", "", (text or "").strip())[:20]
    return text or fallback


def open_resolve(ctx: Ctx, a: OpenArgs) -> dict:
    if a.product is None:
        raise Ask("product", "存哪一种？", "Which deposit?",
                  [{"value": "FL01", "label_zh": f"灵活存款 · {deposits.FL01.rate[0]} · 随时存取", "label_en": f"Flexible · {deposits.FL01.rate[1]} · any time"},
                   {"value": "FD01", "label_zh": f"定期存款 · {deposits.FD01.rate[0]} · 锁定12个月", "label_en": f"Fixed · {deposits.FD01.rate[1]} · locked 12 months"}])
    if a.product == "none":
        raise Refuse("DECLINED", "好的，这笔钱先不存。", "OK, nothing is deposited.")
    if a.product == "FD01" and a.need_months is not None and a.need_months < deposits.FD01.months:
        when = ctx.t(f"{a.need_months} 个月后" if a.need_months else "很快", f"in {a.need_months} months" if a.need_months else "soon")
        raise Ask("product", f"定期存款要锁定 12 个月，到期前不能支取；你{when}就要用这笔钱，到时取不出来。改存灵活存款吗？随时能取。",
                  f"A fixed deposit locks the money for 12 months with no early access, and you need it {when}, so it wouldn't be "
                  "there in time. Use the flexible deposit instead? It's reachable any time.",
                  [{"value": "FL01", "label_zh": "改存灵活存款", "label_en": "Use the flexible deposit"},
                   {"value": "none", "label_zh": "不用了", "label_en": "No thanks"}])
    product = deposits.CATALOGUE[a.product]
    if a.amount_yuan is None:
        raise Ask("amount_yuan", f"存多少？{product.name[0]}：{product.rate[0]}。", f"How much? {product.name[1]}: {product.rate[1]}.")
    amount = to_fen(a.amount_yuan)
    checking = ledger.checking(ctx.session, ctx.user.id)
    if amount > checking.balance_fen:
        raise Refuse("INSUFFICIENT_FUNDS", f"活期余额 {yuan(checking.balance_fen)}，不够存 {yuan(amount)}。",
                     f"The current account has {yuan(checking.balance_fen)}, not enough for {yuan(amount)}.")
    r = {"product": product.code, "terms_version": product.version, "kind": product.kind, "fen": amount, "source_id": checking.id,
         "source": checking.name, "source_en": checking.name_en, "checking_after_fen": checking.balance_fen - amount}
    if product.kind == "fixed":
        matures = deposits.maturity(ctx.today, product.months)
        interest = deposits.fixed_interest(amount, product.annual_bp)
        return {**r, "name": product.name[0], "annual_bp": product.annual_bp, "opened_on": ctx.today.isoformat(),
                "matures_on": matures.isoformat(), "interest_fen": interest, "payout_fen": amount + interest}
    name = clean_name(a.name, product.name[0])
    existing = ctx.session.exec(select(FlexibleDeposit).where(FlexibleDeposit.user_id == ctx.user.id, FlexibleDeposit.status == "open",
                                                             FlexibleDeposit.name == name)).first()
    if existing is not None:
        raise Refuse("NAME_TAKEN", f"已经有一个叫“{name}”的灵活存款了，可以说“往{name}再存…”。",
                     f"There is already a flexible deposit called “{name}”; say “top up {name} with …”.")
    return {**r, "name": name, "month_example_fen": deposits.month_interest([amount] * 30, 30)}


def open_describe(ctx: Ctx, r: dict) -> str:
    if r["kind"] == "fixed":
        return ctx.t(f"从{r['source']}存入定期存款 {yuan(r['fen'])}（{deposits.FD01.rate[0]}，条款 {r['terms_version']}），锁定 12 个月，"
                     f"{r['matures_on']} 到期，到期一次付息 {yuan(r['interest_fen'])}，本息 {yuan(r['payout_fen'])} 回到活期；到期前不能支取。"
                     f"存入后活期剩 {yuan(r['checking_after_fen'])}。演示利率",
                     f"Put {yuan(r['fen'])} from the {r['source_en'].lower()} into a fixed deposit ({deposits.FD01.rate[1]}, terms {r['terms_version']}), "
                     f"locked for 12 months until {r['matures_on']}; {yuan(r['interest_fen'])} interest at maturity, {yuan(r['payout_fen'])} back to the "
                     f"current account; no access before then. The current account keeps {yuan(r['checking_after_fen'])}. Simulated rate")
    return ctx.t(f"开立灵活存款“{r['name']}”，从{r['source']}存入 {yuan(r['fen'])}（{deposits.FL01.rate[0]}，条款 {r['terms_version']}），随时存取，"
                 f"按每日余额每月结息（放满一个月约 {yuan(r['month_example_fen'])}）。存入后活期剩 {yuan(r['checking_after_fen'])}。演示利率",
                 f"Open the flexible deposit “{r['name']}” with {yuan(r['fen'])} from the {r['source_en'].lower()} ({deposits.FL01.rate[1]}, terms "
                 f"{r['terms_version']}): money in and out any time, interest on each day's balance credited monthly (about "
                 f"{yuan(r['month_example_fen'])} for a full month). The current account keeps {yuan(r['checking_after_fen'])}. Simulated rate")


def current_terms(r: dict) -> deposits.Product:
    product = deposits.CATALOGUE.get(r["product"])
    if product is None or product.version != r["terms_version"]:
        raise Refuse("STALE_TERMS", "存款条款已更新，请重新发起。", "The deposit terms have changed; please start again.")
    return product


def open_run(ctx: Ctx, r: dict) -> dict:
    product = current_terms(r)
    plan_id = ctx.plan.id if ctx.plan else None
    checking = ledger.account(ctx.session, ctx.user.id, r["source_id"])
    if checking.balance_fen < r["fen"]:
        raise Refuse("INSUFFICIENT_FUNDS", "活期余额不足。", "Not enough in the current account.")
    stamp = clock.iso(ctx.now)
    if product.kind == "fixed":
        holding = BankAccount(user_id=ctx.user.id, kind="fixed", name=f"定期存款 {r['matures_on']}到期", name_en=f"Fixed deposit, matures {r['matures_on']}",
                              number=f"FD-{stamp[:10]}-{ctx.plan.id[:4] if ctx.plan else '0000'}", purpose="FD01", release_on=r["matures_on"], created_at=stamp)
        ctx.session.add(holding)
        ctx.session.flush()
        ledger.move(ctx.session, checking, holding, r["fen"], when=ctx.now, plan_id=plan_id, memo="存入定期存款")
        contract = DepositContract(user_id=ctx.user.id, product_code=product.code, terms_version=product.version, account_id=holding.id,
                                   source_account_id=checking.id, principal_fen=r["fen"], annual_bp=r["annual_bp"], interest_fen=r["interest_fen"],
                                   opened_on=r["opened_on"], matures_on=r["matures_on"], plan_id=plan_id, created_at=stamp)
        ctx.session.add(contract)
        ctx.session.flush()
        return {"holding_id": contract.id, "account_id": holding.id}
    holding = BankAccount(user_id=ctx.user.id, kind="flexible", name=f"灵活存款·{r['name']}", name_en=f"Flexible deposit · {r['name']}",
                          number=f"FL-{stamp[:10]}-{ctx.plan.id[:4] if ctx.plan else '0000'}", purpose="FL01", created_at=stamp)
    ctx.session.add(holding)
    ctx.session.flush()
    ledger.move(ctx.session, checking, holding, r["fen"], when=ctx.now, plan_id=plan_id, memo="存入灵活存款")
    row = FlexibleDeposit(user_id=ctx.user.id, product_code=product.code, terms_version=product.version, account_id=holding.id,
                          name=r["name"], opened_on=ctx.today.isoformat(), plan_id=plan_id, created_at=stamp)
    ctx.session.add(row)
    ctx.session.flush()
    return {"holding_id": row.id, "account_id": holding.id}


def open_compensate(ctx: Ctx, r: dict, res: dict) -> dict:
    holding = ctx.session.get(BankAccount, res["account_id"])
    if holding and holding.balance_fen:
        ledger.move(ctx.session, holding, ledger.checking(ctx.session, ctx.user.id), holding.balance_fen, when=ctx.now, memo="撤销存款")
    if holding:
        holding.status = "closed"
        ctx.session.add(holding)
    for model in (DepositContract, FlexibleDeposit):
        row = ctx.session.get(model, res["holding_id"])
        if row is not None:
            row.status = "closed" if model is FlexibleDeposit else "matured"
            ctx.session.add(row)
    return {"reversed": True}


def open_reply(ctx: Ctx, r: dict, res: dict) -> str:
    if r["kind"] == "fixed":
        return ctx.t(f"已存入定期存款 {yuan(r['fen'])}，{r['matures_on']} 到期，到期本息 {yuan(r['payout_fen'])} 自动回到活期。" + deposits.SIMULATED[0],
                     f"{yuan(r['fen'])} is in the fixed deposit until {r['matures_on']}; {yuan(r['payout_fen'])} comes back to the current account then. "
                     + deposits.SIMULATED[1])
    return ctx.t(f"灵活存款“{r['name']}”已开立，存入 {yuan(r['fen'])}，随时可以存取。利息每月底按每日余额结算。" + deposits.SIMULATED[0],
                 f"The flexible deposit “{r['name']}” is open with {yuan(r['fen'])}; money in and out any time, interest credited each month. "
                 + deposits.SIMULATED[1])


register(Action(
    name="deposit_open", args=OpenArgs,
    help="Open a deposit: product FD01 (fixed, 5.00% a year, locked 12 months) or FL01 (flexible, 0.10% a month, any time), "
         "amount_yuan, name (a flexible deposit's name, e.g. the goal), need_months when the customer said when they need the "
         "money ('两个月后的聚会' → 2). Only when the customer asks to put money in a deposit; omit what wasn't said.",
    resolve=open_resolve, run=open_run, describe=open_describe, reply=open_reply, compensate=open_compensate,
    rule=lambda ctx, r: "R_DEPOSIT_LOCK" if r.get("kind") == "fixed" else "Y_DEPOSIT_OPEN",
    card=lambda ctx, r, res: {"type": "deposits", "held": holdings(ctx)},
    examples=["存1万定期", "开一个灵活存款叫笔记本电脑，存2000元", "put 10000 in a fixed deposit"],
))


class MoveArgs(Args):
    name: str | None = Field(default=None, max_length=20)
    amount_yuan: float | None = Field(default=None, gt=0, le=5_000_000)
    fixed: bool = False  # the customer named the fixed deposit


def flexible_for(ctx: Ctx, name: str | None) -> FlexibleDeposit:
    rows = ctx.session.exec(select(FlexibleDeposit).where(FlexibleDeposit.user_id == ctx.user.id, FlexibleDeposit.status == "open")).all()
    if name:
        rows = [f for f in rows if name in f.name or f.name in name] or rows
    if not rows:
        raise Refuse("NO_DEPOSIT", "你还没有灵活存款。可以说“开一个灵活存款，存1000元”。", "You have no flexible deposit yet. Say “open a flexible deposit with 1000”.")
    if len(rows) > 1:
        raise Ask("name", "是哪一个灵活存款？", "Which flexible deposit?", [{"value": f.name, "label_zh": f.name, "label_en": f.name} for f in rows])
    return rows[0]


def topup_resolve(ctx: Ctx, a: MoveArgs) -> dict:
    row = flexible_for(ctx, a.name)
    if a.amount_yuan is None:
        raise Ask("amount_yuan", f"往“{row.name}”存多少？", f"How much into “{row.name}”?")
    amount = to_fen(a.amount_yuan)
    checking = ledger.checking(ctx.session, ctx.user.id)
    if amount > checking.balance_fen:
        raise Refuse("INSUFFICIENT_FUNDS", "活期余额不够。", "Not enough in the current account.")
    return {"id": row.id, "account_id": row.account_id, "name": row.name, "fen": amount, "source_id": checking.id}


def topup_run(ctx: Ctx, r: dict) -> dict:
    holding = ledger.account(ctx.session, ctx.user.id, r["account_id"])
    ledger.move(ctx.session, ledger.account(ctx.session, ctx.user.id, r["source_id"]), holding, r["fen"], when=ctx.now,
                plan_id=ctx.plan.id if ctx.plan else None, memo="存入灵活存款")
    return {"balance_fen": holding.balance_fen}


register(Action(
    name="deposit_topup", args=MoveArgs,
    help="Put more into a flexible deposit ('往笔记本电脑再存1000'): name, amount_yuan.",
    resolve=topup_resolve, run=topup_run, rule="Y_DEPOSIT_OPEN",
    describe=lambda ctx, r: ctx.t(f"从活期存入灵活存款“{r['name']}” {yuan(r['fen'])}", f"Put {yuan(r['fen'])} from the current account into “{r['name']}”"),
    reply=lambda ctx, r, res: ctx.t(f"已存入，“{r['name']}”现有 {yuan(res['balance_fen'])}。", f"Done: “{r['name']}” now holds {yuan(res['balance_fen'])}."),
    card=lambda ctx, r, res: {"type": "deposits", "held": holdings(ctx)},
    examples=["往笔记本电脑再存1000", "top up my flexible deposit with 500"],
))


def withdraw_resolve(ctx: Ctx, a: MoveArgs) -> dict:
    if a.fixed:
        open_fixed = ctx.session.exec(select(DepositContract).where(DepositContract.user_id == ctx.user.id, DepositContract.status == "open")
                                      .order_by(DepositContract.matures_on)).first()
        if open_fixed is None:
            raise Refuse("NO_DEPOSIT", "你目前没有未到期的定期存款。定期存款锁定 12 个月，到期前不能支取，到期当天本息自动回到活期；想随时能取，可以用灵活存款。",
                         "You have no fixed deposit running right now. A fixed deposit is locked for 12 months with no access before "
                         "maturity, and pays back to the current account that day; for money you can reach any time, use a flexible deposit.")
        raise Refuse("LOCKED_UNTIL_MATURITY", f"定期存款 {open_fixed.matures_on} 到期，到期前不能支取（演示条款不提供提前支取）。到期当天本息自动回到活期。",
                     f"The fixed deposit matures on {open_fixed.matures_on} and can't be withdrawn before then (these terms have no early "
                     "redemption). Principal and interest come back to the current account that day.")
    row = flexible_for(ctx, a.name)
    holding = ctx.session.get(BankAccount, row.account_id)
    amount = holding.balance_fen if a.amount_yuan is None else to_fen(a.amount_yuan)
    if amount <= 0:
        raise Refuse("EMPTY", f"“{row.name}”里没有钱。", f"“{row.name}” is empty.")
    if amount > holding.balance_fen:
        raise Refuse("OVER_BALANCE", f"“{row.name}”只有 {yuan(holding.balance_fen)}。", f"“{row.name}” holds only {yuan(holding.balance_fen)}.")
    return {"id": row.id, "account_id": row.account_id, "name": row.name, "fen": amount, "all": amount == holding.balance_fen}


def withdraw_run(ctx: Ctx, r: dict) -> dict:
    holding = ledger.account(ctx.session, ctx.user.id, r["account_id"])
    if holding.balance_fen < r["fen"]:
        raise Refuse("OVER_BALANCE", "余额已变化，请重新发起。", "The balance has changed; please start again.")
    ledger.move(ctx.session, holding, ledger.checking(ctx.session, ctx.user.id), r["fen"], when=ctx.now,
                plan_id=ctx.plan.id if ctx.plan else None, memo="灵活存款取出")
    return {"balance_fen": holding.balance_fen}


register(Action(
    name="deposit_withdraw", args=MoveArgs,
    help="Take money out of a flexible deposit ('从笔记本电脑取500', '把灵活存款全部取出'): name, amount_yuan (omit = all). "
         "fixed=true when the customer asks to take money out of a fixed deposit (the bank explains it can't before maturity).",
    resolve=withdraw_resolve, run=withdraw_run, rule="Y_DEPOSIT_WITHDRAW",
    describe=lambda ctx, r: ctx.t(f"从灵活存款“{r['name']}”取出 {yuan(r['fen'])} 到活期" + ("（全部）" if r["all"] else ""),
                                  f"Take {yuan(r['fen'])} from “{r['name']}” to the current account" + (" (all of it)" if r["all"] else "")),
    reply=lambda ctx, r, res: ctx.t(f"已取出 {yuan(r['fen'])} 到活期，“{r['name']}”还有 {yuan(res['balance_fen'])}。",
                                    f"{yuan(r['fen'])} is back in the current account; “{r['name']}” holds {yuan(res['balance_fen'])}."),
    card=lambda ctx, r, res: {"type": "deposits", "held": holdings(ctx)},
    examples=["从灵活存款取500", "把定期取出来", "withdraw 500 from my flexible deposit"],
))


def list_reply(ctx: Ctx, r: dict, res: dict) -> str:
    if not res["held"]:
        return ctx.t("你还没有存款。说“存款利率多少”看看两种存款。", "You have no deposits yet. Ask about the deposit rates to see both.")
    lines = [ctx.t("你的存款：", "Your deposits:")]
    for h in res["held"]:
        if h["kind"] == "fixed":
            lines.append(ctx.t(f"· 定期 {yuan(h['balance_fen'])}，{h['matures_on']} 到期，到期利息 {yuan(h['interest_fen'])}" + ("（已到期）" if h["status"] == "matured" else ""),
                               f"· Fixed {yuan(h['balance_fen'])}, matures {h['matures_on']}, {yuan(h['interest_fen'])} interest" + (" (matured)" if h["status"] == "matured" else "")))
        else:
            lines.append(ctx.t(f"· 灵活存款“{h['name']}” {yuan(h['balance_fen'])}，本月已累计利息约 {yuan(h['interest_fen'])}（月底入账）",
                               f"· Flexible “{h['name']}” {yuan(h['balance_fen'])}, about {yuan(h['interest_fen'])} earned this month (credited at month end)"))
    return "\n".join(lines)


register(Action(
    name="deposits_list", args=Args,
    help="The customer's deposits: fixed contracts and flexible accounts (我的存款, my deposits).",
    resolve=lambda ctx, a: {}, run=lambda ctx, r: {"held": holdings(ctx)},
    describe=lambda ctx, r: ctx.t("查看存款", "Show deposits"), reply=list_reply,
    card=lambda ctx, r, res: {"type": "deposits", **res},
    examples=["我的存款", "show my deposits"],
))


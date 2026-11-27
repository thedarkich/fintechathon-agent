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
from app.models import BankAccount, DepositContract, FlexibleDeposit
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
    target_yuan: float | None = Field(default=None, gt=0, le=10_000_000)
    months: int | None = Field(default=None, ge=1, le=120)
    consent: Literal["yes", "no"] | None = None
    earmarked_yuan: float | None = Field(default=None, ge=0, le=10_000_000)
    cashflow: Literal["positive", "zero", "negative"] | None = None
    surplus_yuan: float | None = Field(default=None, ge=0, le=10_000_000)
    reserve_yuan: float | None = Field(default=None, ge=0, le=10_000_000)
    need_within_year: Literal["yes", "no"] | None = None
    commitments_yuan: float | None = Field(default=None, ge=0, le=10_000_000)


def plan_resolve(ctx: Ctx, a: PlanArgs) -> dict:
    goal = a.goal or ctx.t("这笔钱", "this")
    if a.consent is None:
        what = {"goal": ctx.t(f"想在 {a.months} 个月后准备好 {yuan(to_fen(a.target_yuan))} 用于{goal}" if a.months and a.target_yuan else f"想为{goal}存钱",
                              f"to have {yuan(to_fen(a.target_yuan))} for {goal} in {a.months} months" if a.months and a.target_yuan else f"to save for {goal}"),
                "idle": ctx.t("有一笔钱暂时用不到", "money you won't need for a while"),
                "struggle": ctx.t("想存钱但总是存不下", "trouble putting money aside")}[a.intent]
        raise Ask("consent", f"听起来你{what}。要我帮你做个存钱计划吗？我会看一下你的活期余额，再问几个问题。",
                  f"It sounds like you want {what}. Shall I work out a plan? I'd look at your current account and ask a few questions.", YES_NO)
    if a.consent == "no":
        raise Refuse("DECLINED", "好的，不做计划。需要时随时说。", "OK, no plan. Ask whenever you like.")
    checking = ledger.checking(ctx.session, ctx.user.id).balance_fen  # read with the customer's permission
    if a.intent == "struggle":
        if a.cashflow is None:
            raise Ask("cashflow", "每个月收入减去必要开销以后，一般能剩钱吗？", "After income and essential spending, is anything usually left each month?",
                      [{"value": "positive", "label_zh": "能剩一些", "label_en": "Some is left"},
                       {"value": "zero", "label_zh": "基本不剩", "label_en": "About nothing"},
                       {"value": "negative", "label_zh": "不够花", "label_en": "Not enough"}])
        if a.cashflow != "positive":
            return {"intent": "struggle", "kind": "gap", "cashflow": a.cashflow, "checking_fen": checking}
        if a.surplus_yuan is None:
            raise Ask("surplus_yuan", "每个月大概能剩多少？说一个数就行，比如 800。", "About how much is left each month? A number is enough, e.g. 800.")
        surplus = to_fen(a.surplus_yuan)
        monthly = max(math.floor(surplus * 0.5 / 10_000) * 10_000, 10_000) if surplus >= 10_000 else surplus
        return {"intent": "struggle", "kind": "habit", "surplus_fen": surplus, "monthly_fen": monthly, "checking_fen": checking,
                "projection": deposits.projection(0, monthly, 12), "product": "FL01"}
    if a.intent == "idle":
        if a.target_yuan is None:
            raise Ask("target_yuan", "大概是多少钱？", "About how much is it?")
        if a.need_within_year is None:
            raise Ask("need_within_year", "这笔钱最早什么时候可能要用？", "When might you need this money at the earliest?",
                      [{"value": "no", "label_zh": "一年内都用不到", "label_en": "Not within a year"},
                       {"value": "yes", "label_zh": "一年内可能要用", "label_en": "Maybe within a year"}])
        if a.commitments_yuan is None:
            raise Ask("commitments_yuan", "接下来几个月有大笔开销吗（房租、学费、还款）？大概多少？没有就说 0。",
                      "Any large payments coming in the next few months (rent, fees, loans)? About how much? Say 0 if none.")
        if a.reserve_yuan is None:
            raise Ask("reserve_yuan", "想在活期里留多少应急钱？常见做法是 3 到 6 个月的必要开销。", "How much should stay in the current account for emergencies? "
                      "3 to 6 months of essential spending is common.")
        target, reserve, commitments = to_fen(a.target_yuan), to_fen(a.reserve_yuan), to_fen(a.commitments_yuan)
        lockable = max(min(target, checking - reserve - commitments), 0)
        lockable = lockable // 10_000 * 10_000  # whole hundreds
        fixed_ok = a.need_within_year == "no" and lockable > 0
        return {"intent": "idle", "kind": "lock" if fixed_ok else "flexible", "target_fen": target, "reserve_fen": reserve,
                "commitments_fen": commitments, "checking_fen": checking, "lockable_fen": lockable,
                "product": "FD01" if fixed_ok else "FL01", "interest_fen": deposits.fixed_interest(lockable, deposits.FD01.annual_bp) if fixed_ok else None,
                "matures_on": deposits.maturity(ctx.today).isoformat() if fixed_ok else None}
    # a goal
    if a.target_yuan is None:
        raise Ask("target_yuan", f"{goal}大概要多少钱？", f"About how much will {goal} cost?")
    if a.months is None:
        raise Ask("months", "大概几个月以后要用这笔钱？说个月数就行，比如 6。", "In about how many months do you need it? A number of months, e.g. 6.")
    if a.earmarked_yuan is None:
        raise Ask("earmarked_yuan", "现在已经有专门留给这件事的钱吗？有的话是多少，没有就说 0。", "Have you already set money aside for it? How much? Say 0 if none.")
    if a.surplus_yuan is None:
        raise Ask("surplus_yuan", "每个月收入减去必要开销，大概能剩多少？", "After income and essential spending, about how much is left each month?")
    if a.reserve_yuan is None:
        raise Ask("reserve_yuan", "想在活期里留多少应急钱？常见做法是 3 到 6 个月的必要开销。", "How much should stay in the current account for emergencies? "
                  "3 to 6 months of essential spending is common.")
    target, earmarked, surplus, reserve = to_fen(a.target_yuan), to_fen(a.earmarked_yuan), to_fen(a.surplus_yuan), to_fen(a.reserve_yuan)
    earmarked = min(earmarked, target)
    remaining = target - earmarked
    monthly = math.ceil(remaining / a.months / 100) * 100 if remaining else 0
    affordable = monthly <= surplus
    after = checking - earmarked
    return {"intent": "goal", "kind": "goal", "goal": goal, "target_fen": target, "months": a.months, "earmarked_fen": earmarked,
            "surplus_fen": surplus, "reserve_fen": reserve, "checking_fen": checking, "monthly_fen": monthly,
            "headroom_fen": surplus - monthly, "affordable": affordable, "checking_after_fen": after,
            "reserve_ok": after >= reserve, "longer_months": math.ceil(remaining / surplus) if surplus and not affordable else None,
            "product": "FL01", "fixed_excluded": a.months < 12,
            "projection": deposits.projection(earmarked, monthly, a.months)}


def plan_run(ctx: Ctx, r: dict) -> dict:
    return r  # a projection: it posts nothing and sets up no debit


def sources(ctx: Ctx, r: dict) -> list[dict]:
    bank, you = ctx.t("银行账户", "Bank account"), ctx.t("你提供", "You said")
    rows = [{"label": ctx.t("活期余额", "Current account"), "fen": r["checking_fen"], "source": bank}]
    for key, zh, en in (("target_fen", "目标金额", "Target"), ("earmarked_fen", "已留出", "Set aside"), ("surplus_fen", "每月结余", "Left each month"),
                        ("reserve_fen", "应急钱", "Emergency cash"), ("commitments_fen", "近期大额开销", "Coming payments")):
        if r.get(key) is not None:
            rows.append({"label": ctx.t(zh, en), "fen": r[key], "source": you})
    return rows


def plan_reply(ctx: Ctx, r: dict, res: dict) -> str:
    if r["intent"] == "struggle" and r["kind"] == "gap":
        return ctx.t("每个月收入不够覆盖必要开销时，先别把钱锁进定期。可以先看看钱花在哪里（说“上个月钱花哪了”），等每月有结余了，再用灵活存款随时存取地攒。"
                     + deposits.SIMULATED[0],
                     "When income doesn't cover essential spending, don't lock money away yet. Look at where it goes first (ask "
                     "“where did my money go last month”); once something is left each month, a flexible deposit can collect it. "
                     + deposits.SIMULATED[1])
    if r["intent"] == "struggle":
        p = r["projection"]
        return ctx.t(f"按你每月剩 {yuan(r['surplus_fen'])} 算，建议先每月存 {yuan(r['monthly_fen'])} 到灵活存款，随时能取。照此一年后约有 {yuan(p['balance_fen'])}"
                     f"（其中利息约 {yuan(p['interest_fen'])}，为估算）。要开的话说“开一个灵活存款，存{r['monthly_fen'] // 100}元”。",
                     f"With about {yuan(r['surplus_fen'])} left each month, start with {yuan(r['monthly_fen'])} a month in a flexible deposit, reachable any "
                     f"time. In a year that would be about {yuan(p['balance_fen'])} (about {yuan(p['interest_fen'])} interest, an estimate). Say “open a "
                     f"flexible deposit with {r['monthly_fen'] // 100}” to start.")
    if r["intent"] == "idle":
        if r["kind"] == "lock":
            return ctx.t(f"按活期余额 {yuan(r['checking_fen'])}，留出应急钱 {yuan(r['reserve_fen'])} 和近期开销 {yuan(r['commitments_fen'])}，最多可以锁定 "
                         f"{yuan(r['lockable_fen'])} 存定期：{deposits.FD01.rate[0]}，{r['matures_on']} 到期，到期得利息 {yuan(r['interest_fen'])}。"
                         f"到期前不能支取。要存的话说“存{r['lockable_fen'] // 100}元定期”。" + deposits.SIMULATED[0],
                         f"With {yuan(r['checking_fen'])} in the current account, keeping {yuan(r['reserve_fen'])} for emergencies and "
                         f"{yuan(r['commitments_fen'])} for coming payments, up to {yuan(r['lockable_fen'])} can go into the fixed deposit: "
                         f"{deposits.FD01.rate[1]}, maturing {r['matures_on']}, {yuan(r['interest_fen'])} interest. No access before then. "
                         f"Say “put {r['lockable_fen'] // 100} in a fixed deposit” to go ahead. " + deposits.SIMULATED[1])
        return ctx.t("这笔钱一年内可能要用，或者留出应急钱后不剩，所以不建议锁定定期。灵活存款随时能取，" + deposits.FL01.rate[0] + "。" + deposits.SIMULATED[0],
                     "You may need it within a year, or nothing is left after the emergency cash, so locking it away isn't suggested. A flexible "
                     "deposit stays reachable: " + deposits.FL01.rate[1] + ". " + deposits.SIMULATED[1])
    p = r["projection"]
    lines = [ctx.t(f"{r['goal']}：{r['months']} 个月后要 {yuan(r['target_fen'])}。已留出 {yuan(r['earmarked_fen'])}，还差 {yuan(r['target_fen'] - r['earmarked_fen'])}，"
                   f"每月存 {yuan(r['monthly_fen'])}。",
                   f"{r['goal']}: {yuan(r['target_fen'])} in {r['months']} months. {yuan(r['earmarked_fen'])} is set aside, "
                   f"{yuan(r['target_fen'] - r['earmarked_fen'])} to go: {yuan(r['monthly_fen'])} a month.")]
    if r["affordable"]:
        lines.append(ctx.t(f"你每月剩 {yuan(r['surplus_fen'])}，存完还有 {yuan(r['headroom_fen'])} 余量。",
                           f"You have {yuan(r['surplus_fen'])} left each month, so {yuan(r['headroom_fen'])} of headroom remains."))
    else:
        lines.append(ctx.t(f"每月要存的比你每月结余 {yuan(r['surplus_fen'])} 多。可以把时间放宽到约 {r['longer_months']} 个月，或者降低预算。",
                           f"That's more than the {yuan(r['surplus_fen'])} left each month. Stretch it to about {r['longer_months']} months, or lower the budget."))
    lines.append(ctx.t(f"建议用灵活存款（{deposits.FL01.rate[0]}，随时能取）" + ("；不到一年要用，不适合定期。" if r["fixed_excluded"] else "。"),
                       f"A flexible deposit fits ({deposits.FL01.rate[1]}, reachable any time)" + ("; it's needed within a year, so not the fixed deposit." if r["fixed_excluded"] else ".")))
    lines.append(ctx.t(f"按每月月初存入、利率不变估算，到期约 {yuan(p['balance_fen'])}（利息约 {yuan(p['interest_fen'])}）。这是估算，不会自动扣款。",
                       f"Paid in at each month's start at today's rate, it would reach about {yuan(p['balance_fen'])} ({yuan(p['interest_fen'])} interest). "
                       "An estimate: nothing is debited automatically."))
    if not r["reserve_ok"]:
        lines.append(ctx.t("注意：先存入已留出的钱后，活期会低于你要的应急钱。", "Note: after putting in what's set aside, the current account would drop below your emergency cash."))
    if r["earmarked_fen"]:
        lines.append(ctx.t(f"要开始的话说“开一个灵活存款叫{r['goal']}，存{r['earmarked_fen'] // 100}元”，存入后活期还剩 {yuan(r['checking_after_fen'])}。",
                           f"To start, say “open a flexible deposit called {r['goal']} with {r['earmarked_fen'] // 100}”; the current account keeps "
                           f"{yuan(r['checking_after_fen'])}."))
    return "\n".join(lines)


def plan_card(ctx: Ctx, r: dict, res: dict) -> dict:
    keep = {k: r.get(k) for k in ("intent", "kind", "goal", "target_fen", "months", "monthly_fen", "headroom_fen", "affordable",
                                   "checking_after_fen", "reserve_fen", "lockable_fen", "interest_fen", "matures_on", "product",
                                   "fixed_excluded", "longer_months", "cashflow", "earmarked_fen")}
    return {"type": "savings_plan", **keep, "sources": sources(ctx, r), "projection": r.get("projection"),
            "assumptions": ctx.t("估算：每月月初存入，利率不变，演示利率", "Estimate: paid in at each month's start, today's rate, simulated rates")}


register(Action(
    name="savings_plan", args=PlanArgs,
    help="A read-only savings plan. intent goal: a purchase or event with an amount and a time, even with no banking word "
         "('想6个月后买一台8000的电脑', 'I want an 8000 laptop in six months'): goal, target_yuan, months. intent idle: money "
         "not needed for a while ('1万块大概一年用不到'): target_yuan. intent struggle: trouble saving ('我总是存不下钱'). Fill only "
         "what was said; the bank asks for permission and the rest. Never opens anything.",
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
    text = re.sub(r"[^\w一-鿿 ·-]", "", (text or "").strip())[:12]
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
            raise Refuse("NO_DEPOSIT", "你没有未到期的定期存款。", "You have no fixed deposit that hasn't matured.")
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


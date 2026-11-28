"""Compliance checks the customer can see: fixed rules run over what the bank is about to show or do, never the model.

Wherever investments are offered or bought, or money set aside for a plan is spent, the bank checks and shows on the
card (合规检查):
- NO_PROMISE: no text the customer sees promises a return or says there is no risk ('保本', '稳赚', 'risk-free');
- RISK_WARNING: an answer that shows returns carries the risk warning;
- SUITABLE: every product offered or bought is at or below the customer's risk level, and any above it is marked;
- BUDGET: the orders paid from money set aside add up to no more than what was set aside.
A plan that fails a check can't be confirmed (approve and verify both refuse it, CHECK_FAILED). Every check is audited.
The replies are already written by code, so these mostly pass; that they are run, shown and recorded each time is what
lets anyone see it, and what would catch a change that broke one.
"""

import re

from sqlmodel import select

from app.agent import audit
from app.agent.core import Ctx
from app.models import BankAccount, Plan, RiskProfile, WealthProduct
from app.money import yuan

PROMISE = re.compile(r"保本|保息|保证收益|收益保证|承诺收益|稳赚|只赚不赔|零风险|无风险|刚性兑付|"
                     r"guaranteed (?:return|profit|income|yield)|risk[- ]free|no risk|can'?t lose", re.IGNORECASE)
# the wording Chinese banks print next to wealth products
WARNING = ("理财非存款、产品有风险、投资须谨慎。", "Investments are not deposits and carry risk. Invest with care.")
ANSWERS = {"wealth_products", "wealth_compare", "wealth_recommend"}
WEALTH_STEPS = {"wealth_subscribe"}
STOCK_STEPS = {"stock_buy"}
GOLD_STEPS = {"gold_buy"}
PLAN_STEPS = {"invest_plan_create"}
FUND_STEPS = {"fund_buy"}  # a fund, through either channel  # 定投 (actions/funds.py)
DEPOSIT_NOTE = ("定期存款受存款保险保障；提前支取只按活期利率计息。", "A fixed deposit is covered by deposit insurance; taken out early it earns only the demand rate.")
STOCK_WARNING = ("股市有风险，入市需谨慎。", "The stock market carries risk. Invest with care.")


def check(code: str, ok: bool, zh: str, en: str) -> dict:
    return {"code": code, "ok": ok, "zh": zh, "en": en}


def no_promise(texts: list[str]) -> dict:
    hits = sorted({m.group(0) for t in texts for m in PROMISE.finditer(t or "")})
    if hits:
        return check("NO_PROMISE", False, f"出现了承诺收益或无风险的说法：{'、'.join(hits)}", f"Promises a return or no risk: {', '.join(hits)}")
    return check("NO_PROMISE", True, "没有承诺收益，也没有“无风险”之类的说法", "No promised returns and no claim of no risk")


def level_of(ctx: Ctx) -> int | None:
    row = ctx.session.exec(select(RiskProfile).where(RiskProfile.user_id == ctx.user.id)).first()
    return row.level if row else None


def for_answer(ctx: Ctx, action: str, text: str, result: dict, plan_id: str | None) -> list[dict]:
    """Checks on an answer that offers investments, run on the text and the products the customer is shown."""
    items = result.get("items") or []
    level = result.get("level")
    checks = [no_promise([text]),
              check("RISK_WARNING", WARNING[0] in text or WARNING[1] in text, "附有风险提示：" + WARNING[0], "Carries the risk warning")]
    if level is None:
        checks.append(check("SUITABLE", True, "还没有风险测评：购买前会先要求测评", "No risk assessment yet: one is required before buying"))
    elif action == "wealth_recommend":
        above = [p["name"] for p in items if p["risk_level"] > level]
        checks.append(check("SUITABLE", not above, f"推荐的产品都不高于你的风险等级 C{level}" if not above else f"推荐了高于 C{level} 的产品：{'、'.join(above)}",
                            f"Everything recommended is at or below your level C{level}" if not above else f"Recommends above C{level}: {', '.join(above)}"))
    else:
        unmarked = [p["name"] for p in items if p["risk_level"] > level and p.get("suitable")]
        checks.append(check("SUITABLE", not unmarked, f"高于你风险等级 C{level} 的产品都已标注，不能购买" if not unmarked else f"未标注：{'、'.join(unmarked)}",
                            f"Products above your level C{level} are marked and can't be bought" if not unmarked else f"Not marked: {', '.join(unmarked)}"))
    audit.append(ctx.session, ctx.user.id, "compliance", {"action": action, "checks": [{"code": c["code"], "ok": c["ok"]} for c in checks]}, plan_id)
    return checks


def for_plan(ctx: Ctx, plan: Plan, steps: list[dict], describe) -> list[dict]:
    """Checks on a plan waiting for approval: the budget of money set aside, and any investment it buys."""
    live = [s for s in steps if s.get("status") in ("pending", "waiting") and s.get("resolved")]
    checks: list[dict] = []
    # orders paid from money set aside: by this plan's own reserve step, or by a reserve already there
    budgets: dict[str, tuple[int, str]] = {}
    spent: dict[str, int] = {}
    for s in live:
        if s["action"] != "merchant_order":
            continue
        source = s["resolved"].get("pay_from") or "checking"
        if source == "checking":
            continue
        if source.startswith("$"):
            ref = next((x for x in steps if x["id"] == source[1:].split(".")[0]), None)
            if ref is None or ref.get("status") in ("cancelled", "skipped") or not ref.get("resolved"):
                continue
            budgets[source] = (ref["resolved"]["fen"], ref["resolved"].get("name") or "")
        else:
            account = ctx.session.get(BankAccount, source)
            if account is None:
                continue
            budgets[source] = (account.balance_fen, account.name)
        spent[source] = spent.get(source, 0) + s["resolved"]["fen"]
    for source, (budget, name) in budgets.items():
        total = spent[source]
        ok = total <= budget
        called = f"“{name}”" if name else ""
        checks.append(check("BUDGET", ok,
                            f"订单共 {yuan(total)}，不超过预留的{called} {yuan(budget)}" if ok else
                            f"订单共 {yuan(total)}，超出预留的{called} {yuan(budget)} {yuan(total - budget)}。请提高预算，或去掉一项",
                            f"Orders come to {yuan(total)}, within the {yuan(budget)} set aside{' as ' + called if called else ''}" if ok else
                            f"Orders come to {yuan(total)}, {yuan(total - budget)} over the {yuan(budget)} set aside"
                            f"{' as ' + called if called else ''}. Raise the budget or take one off"))
    wealth = [s for s in live if s["action"] in WEALTH_STEPS]
    if wealth:
        level = level_of(ctx)
        above = [s["resolved"]["product"] for s in wealth
                 if level is None or (ctx.session.get(WealthProduct, s["resolved"]["code"]).risk_level > level)]
        checks.append(check("SUITABLE", not above, f"产品风险等级不高于你的测评结果 C{level}" if not above else f"高于你的风险等级：{'、'.join(above)}",
                            f"At or below your risk level C{level}" if not above else f"Above your risk level: {', '.join(above)}"))
        checks.append(no_promise([describe(s) for s in wealth]))
        deposits = all(s["resolved"].get("kind") == "deposit" for s in wealth)  # a deposit isn't an investment
        checks.append(check("RISK_WARNING", True, *(DEPOSIT_NOTE if deposits else WARNING)))
    stocks = [s for s in live if s["action"] in STOCK_STEPS]
    if stocks:  # shares through the partner broker: the same three checks, with the stock market's own warning
        level = level_of(ctx)
        above = [s["resolved"]["name"] for s in stocks if level is None or s["resolved"]["risk_level"] > level]
        checks.append(check("SUITABLE", not above, f"风险等级不高于你的测评结果 C{level}" if not above else f"高于你的风险等级：{'、'.join(above)}",
                            f"At or below your risk level C{level}" if not above else f"Above your risk level: {', '.join(above)}"))
        checks.append(no_promise([describe(s) for s in stocks]))
        checks.append(check("RISK_WARNING", True, STOCK_WARNING[0], STOCK_WARNING[1]))
    bought = [s for s in live if s["action"] in GOLD_STEPS]
    if bought:  # gold: rated R3, checked like any investment
        from app import gold

        level = level_of(ctx)
        fits = level is not None and gold.RISK <= level
        checks.append(check("SUITABLE", fits, f"风险等级 R{gold.RISK} 不高于你的测评结果 C{level}" if fits else f"黄金 R{gold.RISK} 高于你的风险等级",
                            f"R{gold.RISK}, at or below your risk level C{level}" if fits else f"Gold R{gold.RISK} is above your risk level"))
        checks.append(no_promise([describe(s) for s in bought]))
        checks.append(check("RISK_WARNING", True, gold.WARNING[0], gold.WARNING[1]))
    bought_funds = [s for s in live if s["action"] in FUND_STEPS]
    if bought_funds:
        from app.agent.actions.funds import FUND_WARNING

        level = level_of(ctx)
        above = [s["resolved"]["name"] for s in bought_funds if level is None or s["resolved"]["risk_level"] > level]
        checks.append(check("SUITABLE", not above, f"风险等级不高于你的测评结果 C{level}" if not above else f"高于你的风险等级：{'、'.join(above)}",
                            f"At or below your risk level C{level}" if not above else f"Above your risk level: {', '.join(above)}"))
        checks.append(no_promise([describe(s) for s in bought_funds]))
        checks.append(check("RISK_WARNING", True, FUND_WARNING[0], FUND_WARNING[1]))
    planned = [s for s in live if s["action"] in PLAN_STEPS]
    if planned:  # a monthly purchase is checked like a purchase now, with the 定投 warning (no gain promised)
        from app.agent.actions.funds import WARNING as PLAN_WARNING

        level = level_of(ctx)
        above = [s["resolved"]["name"] for s in planned if level is None or s["resolved"]["risk_level"] > level]
        checks.append(check("SUITABLE", not above, f"风险等级不高于你的测评结果 C{level}，每期扣款前会再查一次" if not above else f"高于你的风险等级：{'、'.join(above)}",
                            f"At or below your risk level C{level}, checked again before every purchase" if not above else f"Above your risk level: {', '.join(above)}"))
        checks.append(no_promise([describe(s) for s in planned]))
        checks.append(check("RISK_WARNING", True, PLAN_WARNING[0], PLAN_WARNING[1]))
    from app.investing import practice

    if practice(ctx.user) and (wealth or stocks or bought or bought_funds or planned):
        for c in checks:
            if c["code"] == "SUITABLE" and not c["ok"]:
                c.update(code="PRACTICE_ONLY", ok=True,
                         zh="仅模拟交易：不符合风险适配；" + c["zh"],
                         en="Practice only: suitability is not met; " + c["en"])
        checks.append(check("SIMULATED_ORDER", True, "练习模式：仅模拟资金，风险测评分数未改变",
                            "Practice mode: simulated money only; your risk assessment is unchanged"))
    if checks:
        audit.append(ctx.session, ctx.user.id, "compliance", {"checks": [{"code": c["code"], "ok": c["ok"]} for c in checks]}, plan.id)
    return checks


def failed(plan: Plan) -> dict | None:
    return next((c for c in plan.checks or [] if not c["ok"]), None)

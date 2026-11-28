"""Gold through the bank app: the real price, and the customer chooses the institution to buy from (app/gold.py).

As in the best banking apps abroad, several institutions sit side by side with their own buying and buy-back prices,
minimums and whether you can take the gold home: the bank's own gold account (积存金), a partner jeweller's bars, and
the gold ETF through the partner broker. Buying is a red card (PIN and code) like every investment; the bank checks the
price, the risk level (R3) and the minimum, never says whether to buy, and the money is demo money.
"""

from __future__ import annotations

import math
from typing import Literal

from pydantic import Field
from sqlmodel import select

from app import clock, gold, market
from app.agent.actions.wealth import LEVEL, profile
from app.agent.core import Action, Args, Ask, Ctx, Refuse, register
from app.bank import ledger
from app.investing import practice
from app.models import GoldHolding, GoldTrade
from app.money import to_fen, yuan

DEMO = ("演示：金价为真实数据（伦敦金现货，按实时汇率折算），合作金店为模拟，资金为演示资金。",
        "Demo: the gold price is real (London spot, at the live dollar rate); the partner jeweller is simulated and the money is demo money.")
Provider = Literal["bank", "jeweller"]


def live(ctx: Ctx, *, trade: bool) -> dict:
    q = gold.quote(ctx.session)
    if q is None:
        raise Refuse("GOLD_UNAVAILABLE", "金价暂时读不到，请稍后再试。", "The gold price can't be read right now. Try again shortly.")
    if trade and not (q["fresh"] and q["checked"]):
        raise Refuse("PRICE_UNCHECKED", "最新金价还没和第二个数据源核对上，为了不按错误的价格成交，现在不下单，请稍后再试。",
                     "The latest gold price hasn't been confirmed by a second source yet, so no order is placed on it. Try again shortly.")
    return q


def offers(ctx: Ctx, q: dict) -> list[dict]:
    """Every institution's price for a gram right now, the gold ETF included, cheapest to buy first."""
    rows = []
    for p in gold.PROVIDERS:
        buy, sell = gold.prices(p, q["cny_g"])
        rows.append({"code": p.code, "name": p.name if ctx.lang == "zh" else p.name_en, "kind": p.kind, "buy": buy, "sell": sell,
                     "spread_pct": round((buy - sell) / q["cny_g"] * 100, 2), "min_g": p.min_g, "step_g": p.step_g,
                     "physical": p.physical[0 if ctx.lang == "zh" else 1], "note": p.note[0 if ctx.lang == "zh" else 1]})
    etf = market.BY_SYMBOL.get(gold.ETF_SYMBOL)
    e = None  # the gold ETF sits on the fund shelf, with its two channels, rather than here
    if etf and e:
        rows.append({"code": "etf", "name": ctx.t("黄金ETF 518880 · 合作券商", "Gold ETF 518880 · partner broker"), "kind": "etf",
                     "buy": e["price"], "sell": e["price"], "spread_pct": 0.03, "min_g": None, "step_g": None, "lot": etf.lot,
                     "change_pct": e["change_pct"],
                     "physical": ctx.t("不能提取实物", "No physical gold"),
                     "note": ctx.t(f"场内基金，{etf.lot} 份起，每份 ¥{e['price']:.3f}，佣金 0.03%", f"A listed fund, {etf.lot} units at least, "
                                   f"¥{e['price']:.3f} a unit, 0.03% commission")})
    return rows


def quote_line(ctx: Ctx, q: dict) -> str:
    state = ctx.t("交易中", "trading") if q["open"] else ctx.t("休市 · 最近价格", "closed · last price")
    return ctx.t(f"参考金价 ¥{q['cny_g']:.2f}/克（伦敦金 ${q['usd_oz']:,.2f}/盎司，汇率 {q['fx']:.4f}），日涨跌 {q['change_pct']:+.2f}%，{state}。",
                 f"Reference gold ¥{q['cny_g']:.2f} a gram (London ${q['usd_oz']:,.2f} an ounce, rate {q['fx']:.4f}), "
                 f"{q['change_pct']:+.2f}% on the day, {state}.")


def source_line(ctx: Ctx, q: dict) -> str:
    checked = ctx.t("已与 COMEX 黄金核对", "checked against COMEX gold") if q["checked"] else ctx.t("第二数据源未核对", "not yet confirmed by a second source")
    return ctx.t(f"数据：{gold.SOURCE[0]}，{checked}，{gold.time_text(q['at'], 'zh')}。", f"Source: {gold.SOURCE[1]}, {checked}, {gold.time_text(q['at'], 'en')}.")


# --- the price, and where it can be bought ---

def quote_run(ctx: Ctx, r: dict) -> dict:
    q = live(ctx, trade=False)
    return {"quote": q, "offers": offers(ctx, q), "series": gold.series_cny(ctx.session, 92)}


def quote_reply(ctx: Ctx, r: dict, res: dict) -> str:
    q = res["quote"]
    lines = [quote_line(ctx, q), ctx.t("可以在这几家买，价格各不相同：", "You can buy it from these, each at its own price:")]
    for o in res["offers"]:
        if o["kind"] == "etf":
            lines.append(ctx.t(f"· {o['name']}：每份 ¥{o['buy']:.3f}，{o['note']}", f"· {o['name']}: ¥{o['buy']:.3f} a unit; {o['note']}"))
        else:
            lines.append(ctx.t(f"· {o['name']}：买入 ¥{o['buy']:.2f}/克，回购 ¥{o['sell']:.2f}/克，{o['min_g']:g} 克起；{o['physical']}",
                               f"· {o['name']}: buy ¥{o['buy']:.2f}/g, buy-back ¥{o['sell']:.2f}/g, from {o['min_g']:g} g; {o['physical']}"))
    lines.append(source_line(ctx, q))
    lines.append(ctx.t("要买的话说“在中联积存金买10克黄金”。" + gold.WARNING[0], "To buy, say “buy 10 g of gold in the gold account”. " + gold.WARNING[1]))
    return "\n".join(lines)


register(Action(
    name="gold_quote", args=Args,
    help="The gold price now (金价, 黄金多少钱一克, gold price) and the institutions it can be bought from, each with its own "
         "buying and buy-back price, minimum and whether you can take the gold home.",
    resolve=lambda ctx, a: {}, run=quote_run, describe=lambda ctx, r: ctx.t("查看金价和购买渠道", "Show the gold price and where to buy"),
    reply=quote_reply, card=lambda ctx, r, res: {"type": "gold", **res},
    examples=["今天金价多少", "黄金多少钱一克", "what's the gold price"],
))


# --- buying ---

class BuyArgs(Args):
    provider: Provider | None = None  # bank (中联积存金) | jeweller (合作金店金条); omit to let the customer choose
    grams: float | None = Field(default=None, gt=0, le=100_000)
    amount_yuan: float | None = Field(default=None, gt=0)


def suitable(ctx: Ctx) -> int:
    p = profile(ctx)
    if practice(ctx.user):
        return p.level if p else 0
    if p is None or (ctx.today - clock.to_date(p.assessed_at)).days > 365:
        raise Refuse("NEEDS_ASSESSMENT", "买黄金前需要完成（或更新）风险测评。", "Please complete (or renew) your risk assessment before buying gold.")
    if gold.RISK > p.level:
        raise Refuse("NOT_SUITABLE", f"黄金风险等级 R{gold.RISK}，高于你的测评结果 {LEVEL[p.level][0]}，按适当性要求不能买。",
                     f"Gold is rated R{gold.RISK}, above your {LEVEL[p.level][1]} profile, so it can't be bought (suitability rule).")
    return p.level


def buy_resolve(ctx: Ctx, args: BuyArgs) -> dict:
    level = suitable(ctx)
    q = live(ctx, trade=True)
    if args.provider is None:
        options = [{"value": o["code"], "label_zh": f"{o['name']} · 买入 ¥{o['buy']:.2f}/克 · {o['min_g']:g} 克起",
                    "label_en": f"{o['name']} · ¥{o['buy']:.2f}/g · from {o['min_g']:g} g"}
                   for o in offers(ctx, q) if o["kind"] != "etf"]
        raise Ask("provider", f"在哪家买？参考金价 ¥{q['cny_g']:.2f}/克，各家价格不同。也可以说“买100份黄金ETF”。",
                  f"Where would you like to buy? Reference gold is ¥{q['cny_g']:.2f} a gram; each institution has its own price. "
                  "Or say “buy 100 units of the gold ETF”.", options)
    p = gold.BY_CODE[args.provider]
    buy, _sell = gold.prices(p, q["cny_g"])
    grams = args.grams
    if grams is None and args.amount_yuan is not None:
        grams = math.floor(to_fen(args.amount_yuan) / (buy * 100) / p.step_g) * p.step_g
    if grams is None:
        raise Ask("grams", f"买多少克？{p.name}现在 ¥{buy:.2f}/克，{p.min_g:g} 克起。", f"How many grams? {p.name_en} sells at ¥{buy:.2f} a gram, from {p.min_g:g} g.")
    grams = round(grams, 2)
    if grams < p.min_g:
        raise Refuse("BELOW_MINIMUM", f"{p.name} {p.min_g:g} 克起买。", f"{p.name_en} sells from {p.min_g:g} g.")
    if p.step_g >= 1 and abs(grams / p.step_g - round(grams / p.step_g)) > 1e-6:
        raise Refuse("GOLD_STEP", f"{p.name}的金条按 {p.step_g:g} 克一根，请买 {p.step_g:g} 的整数倍。", f"{p.name_en} sells bars of {p.step_g:g} g.")
    fen = round(grams * buy * 100)
    if ledger.checking(ctx.session, ctx.user.id).balance_fen < fen:
        raise Refuse("INSUFFICIENT_FUNDS", "活期余额不够这笔买入。", "Not enough in the current account for this purchase.")
    return {"provider": p.code, "name": p.name, "name_en": p.name_en, "grams": grams, "price": buy, "reference": q["cny_g"],
            "fen": fen, "open": q["open"], "at": q["at"], "risk_level": gold.RISK, "level": level, "kind": p.kind}


def buy_describe(ctx: Ctx, r: dict) -> str:
    closed = "" if r["open"] else ctx.t("；现在休市，演示按最近价格成交", "; the market is closed, so the demo fills at the last price")
    keep = ctx.t("由银行代为保管，随时可卖", "kept for you by the bank, sellable any time") if r["kind"] == "account" \
        else ctx.t("实物金条，可门店自提或保价邮寄", "physical bars, to collect or have delivered")
    return ctx.t(f"在{r['name']}买入黄金 {r['grams']:g} 克（R{r['risk_level']}），每克 ¥{r['price']:.2f}（参考价 ¥{r['reference']:.2f}）{closed}，"
                 f"共 {yuan(r['fen'])}，{keep}",
                 f"Buy {r['grams']:g} g of gold from {r['name_en']} (R{r['risk_level']}) at ¥{r['price']:.2f} a gram "
                 f"(reference ¥{r['reference']:.2f}){closed}: {yuan(r['fen'])}, {keep}")


def holding(ctx: Ctx, provider: str) -> GoldHolding | None:
    return ctx.session.exec(select(GoldHolding).where(GoldHolding.user_id == ctx.user.id, GoldHolding.provider == provider)).first()


def buy_run(ctx: Ctx, r: dict) -> dict:
    plan_id = ctx.plan.id if ctx.plan else None
    txn = ledger.debit(ctx.session, ledger.checking(ctx.session, ctx.user.id), r["fen"], when=ctx.now, kind="wealth",
                       counterparty=r["name"] if ctx.lang == "zh" else r["name_en"],
                       memo=ctx.t(f"买入黄金 {r['grams']:g} 克", f"Buy {r['grams']:g} g of gold"), category="wealth", plan_id=plan_id)
    row = holding(ctx, r["provider"]) or GoldHolding(user_id=ctx.user.id, provider=r["provider"], grams=0, cost_fen=0, opened_at=clock.iso(ctx.now))
    row.grams = round(row.grams + r["grams"], 2)
    row.cost_fen += r["fen"]
    row.updated_at = clock.iso(ctx.now)
    ctx.session.add(row)
    ctx.session.add(GoldTrade(user_id=ctx.user.id, provider=r["provider"], side="buy", grams=r["grams"], price=r["price"],
                              reference=r["reference"], amount_fen=r["fen"], at=clock.iso(ctx.now), plan_id=plan_id))
    return {"txn_id": txn.id, "grams": row.grams, "fen": r["fen"]}


def buy_compensate(ctx: Ctx, r: dict, res: dict) -> dict:
    row = holding(ctx, r["provider"])
    if row is not None:
        row.grams = round(row.grams - r["grams"], 2)
        row.cost_fen -= r["fen"]
        ctx.session.add(row)
    ledger.credit(ctx.session, ledger.checking(ctx.session, ctx.user.id), r["fen"], when=ctx.now, kind="refund",
                  counterparty=r["name"], memo=ctx.t("买入黄金撤销", "Gold purchase reversed"), category="wealth")
    return {"refunded": True}


register(Action(
    name="gold_buy", args=BuyArgs,
    help="Buy gold with demo money from an institution the customer chooses: provider bank (中联积存金, gold account from 1 g) "
         "or jeweller (合作金店, physical bars of 10 g); omit provider to let the customer choose. grams or amount_yuan. "
         "The gold ETF is a fund: stock_buy with symbol 518880.",
    resolve=buy_resolve, run=buy_run, describe=buy_describe,
    reply=lambda ctx, r, res: ctx.t(f"已在{r['name']}买入黄金 {r['grams']:g} 克，扣款 {yuan(res['fen'])}，现共持有 {res['grams']:g} 克。"
                                    + gold.WARNING[0] + DEMO[0],
                                    f"Bought {r['grams']:g} g of gold from {r['name_en']} for {yuan(res['fen'])}; you now hold {res['grams']:g} g there. "
                                    + gold.WARNING[1] + " " + DEMO[1]),
    rule="R_GOLD_BUY", compensate=buy_compensate,
    examples=["买10克黄金", "在中联积存金买5克黄金", "买一根10克的金条", "buy 10 grams of gold"],
))


# --- selling, and what is held ---

class SellArgs(Args):
    provider: Provider | None = None
    grams: float | None = Field(default=None, gt=0, le=100_000)


def sell_resolve(ctx: Ctx, args: SellArgs) -> dict:
    held = [h for h in ctx.session.exec(select(GoldHolding).where(GoldHolding.user_id == ctx.user.id)) if h.grams > 0]
    if not held:
        raise Refuse("NO_POSITION", "你没有持有黄金。", "You don't hold any gold.")
    if args.provider is None and len(held) > 1:
        raise Ask("provider", "卖哪一家的黄金？", "Which gold would you like to sell?",
                  [{"value": h.provider, "label_zh": f"{gold.BY_CODE[h.provider].name} · {h.grams:g} 克",
                    "label_en": f"{gold.BY_CODE[h.provider].name_en} · {h.grams:g} g"} for h in held])
    row = next((h for h in held if h.provider == args.provider), None) if args.provider else held[0]
    if row is None:
        raise Refuse("NO_POSITION", f"你在{gold.BY_CODE[args.provider].name}没有黄金。", f"You hold no gold with {gold.BY_CODE[args.provider].name_en}.")
    p = gold.BY_CODE[row.provider]
    grams = row.grams if args.grams is None else round(args.grams, 2)
    if grams > row.grams + 1e-9:
        raise Refuse("OVER_POSITION", f"你在{p.name}只有 {row.grams:g} 克。", f"You hold only {row.grams:g} g with {p.name_en}.")
    if p.step_g >= 1 and abs(grams / p.step_g - round(grams / p.step_g)) > 1e-6:
        raise Refuse("GOLD_STEP", f"{p.name}按整根金条回购（{p.step_g:g} 克一根）。", f"{p.name_en} buys back whole bars of {p.step_g:g} g.")
    q = live(ctx, trade=True)
    _buy, sell = gold.prices(p, q["cny_g"])
    fen = round(grams * sell * 100)
    cost_part = round(row.cost_fen * grams / row.grams)
    return {"provider": p.code, "name": p.name, "name_en": p.name_en, "grams": grams, "price": sell, "reference": q["cny_g"],
            "fen": fen, "cost_part_fen": cost_part, "loss_fen": max(cost_part - fen, 0), "open": q["open"]}


def sell_describe(ctx: Ctx, r: dict) -> str:
    loss = ctx.t(f"。按现在的回购价卖出会亏 {yuan(r['loss_fen'])}", f". Selling now loses {yuan(r['loss_fen'])}") if r["loss_fen"] else ""
    return ctx.t(f"在{r['name']}卖出黄金 {r['grams']:g} 克，回购价每克 ¥{r['price']:.2f}（参考价 ¥{r['reference']:.2f}），{yuan(r['fen'])} 回到活期{loss}",
                 f"Sell {r['grams']:g} g of gold to {r['name_en']} at its buy-back price of ¥{r['price']:.2f} a gram "
                 f"(reference ¥{r['reference']:.2f}); {yuan(r['fen'])} comes back to the current account{loss}")


def sell_run(ctx: Ctx, r: dict) -> dict:
    plan_id = ctx.plan.id if ctx.plan else None
    row = holding(ctx, r["provider"])
    row.grams = round(row.grams - r["grams"], 2)
    row.cost_fen -= r["cost_part_fen"]
    row.updated_at = clock.iso(ctx.now)
    ctx.session.add(row)
    ledger.credit(ctx.session, ledger.checking(ctx.session, ctx.user.id), r["fen"], when=ctx.now, kind="wealth",
                  counterparty=r["name"] if ctx.lang == "zh" else r["name_en"],
                  memo=ctx.t(f"卖出黄金 {r['grams']:g} 克", f"Sell {r['grams']:g} g of gold"), category="wealth", plan_id=plan_id)
    ctx.session.add(GoldTrade(user_id=ctx.user.id, provider=r["provider"], side="sell", grams=r["grams"], price=r["price"],
                              reference=r["reference"], amount_fen=r["fen"], at=clock.iso(ctx.now), plan_id=plan_id))
    return {"fen": r["fen"], "left": row.grams}


register(Action(
    name="gold_sell", args=SellArgs,
    help="Sell gold the customer holds back to its institution at its buy-back price; the money comes back to the current "
         "account. provider (if they hold gold with more than one), grams (omit = all).",
    resolve=sell_resolve, run=sell_run, describe=sell_describe,
    reply=lambda ctx, r, res: ctx.t(f"已卖出黄金 {r['grams']:g} 克，{yuan(res['fen'])} 已回到活期。" + DEMO[0],
                                    f"Sold {r['grams']:g} g of gold; {yuan(res['fen'])} is back in the current account. " + DEMO[1]),
    rule=lambda ctx, r: "R_GOLD_SELL_AT_LOSS" if r.get("loss_fen") else "Y_GOLD_SELL",
    examples=["卖掉黄金", "卖出5克积存金", "sell my gold"],
))


def positions_run(ctx: Ctx, r: dict | None = None) -> dict:
    """The customer's gold with each institution, valued at that institution's buy-back price (what selling now gives)."""
    q = gold.quote(ctx.session)
    items = []
    for h in ctx.session.exec(select(GoldHolding).where(GoldHolding.user_id == ctx.user.id)):
        if h.grams <= 0:
            continue
        p = gold.BY_CODE[h.provider]
        sell = gold.prices(p, q["cny_g"])[1] if q else None
        value = round(h.grams * sell * 100) if sell else None
        items.append({"provider": h.provider, "name": p.name, "name_en": p.name_en, "grams": h.grams, "cost_fen": h.cost_fen,
                      "value_fen": value, "gain_fen": value - h.cost_fen if value is not None else None, "sell": sell,
                      "kind": p.kind, "since": h.opened_at[:10]})
    valued = [i for i in items if i["value_fen"] is not None]
    return {"items": items, "grams": round(sum(i["grams"] for i in items), 2), "value_fen": sum(i["value_fen"] for i in valued),
            "cost_fen": sum(i["cost_fen"] for i in valued), "gain_fen": sum(i["gain_fen"] for i in valued)}

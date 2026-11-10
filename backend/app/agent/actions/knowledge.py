"""Green actions that answer how things work and what the customer can afford, from the bank's own data and words.

explain: a written answer with its source (app/agent/knowledge.py); the model only picks the topic.
safe_to_spend: what is left to spend until the next salary, after the payments already arranged before then.
"""

from datetime import date, timedelta
from typing import Literal

from sqlmodel import select

from app import clock
from app.agent import knowledge
from app.agent.core import Action, Args, Ctx, register
from app.bank import ledger
from app.models import Payee, ScheduledTransfer, Subscription, Txn
from app.money import yuan

# --- explain ---


class ExplainArgs(Args):
    topic: Literal[knowledge.TOPICS]  # type: ignore[valid-type]


def explain_reply(ctx: Ctx, r: dict, result: dict) -> str:
    # the sources travel on the card: the app shows them as links, the chat channels as a line of text
    return ctx.t(*knowledge.BY_TOPIC[r["topic"]].answer)


def explain_card(ctx: Ctx, r: dict, result: dict) -> dict:
    entry = knowledge.BY_TOPIC[r["topic"]]
    return {"type": "knowledge", "topic": entry.topic, "title": ctx.t(*entry.title),
            "sources": [{"title": s.zh if ctx.lang == "zh" else s.en, "url": s.url} for s in entry.sources]}


register(Action(
    name="explain", args=ExplainArgs,
    help="A question about how banking or this bank works, answered with the bank's own written answer and its source. "
         "topic: scams (is this a scam, a 'safe account', fees to unlock money), wrong_transfer (sent to the wrong "
         "person, scammed, getting money back), codes (sharing a PIN or SMS code), privacy (what the AI sees, is my data "
         "safe), tiers (why confirm or verify), lock (the safety lock), arrival (how long a transfer takes), name_check "
         "(the payee name check), limits (transfer limits), fees (transfer fees), deposit_insurance, credit_report "
         "(征信), risk_levels (investment risk levels, why I can't buy a product), ibps (超级网银).",
    resolve=lambda ctx, a: {"topic": a.topic}, run=lambda ctx, r: {"topic": r["topic"]},
    describe=lambda ctx, r: ctx.t(f"解答：{knowledge.BY_TOPIC[r['topic']].title[0]}", f"Explain: {knowledge.BY_TOPIC[r['topic']].title[1]}"),
    reply=explain_reply, card=explain_card,
    examples=["转错了怎么办", "超级网银是什么", "can the AI see my balance"],
))


# --- safe to spend ---


def next_payday(ctx: Ctx) -> date | None:
    """The day the salary comes next, from when it came before (the demo's salary arrives on the 10th)."""
    last = ctx.session.exec(select(Txn).where(Txn.user_id == ctx.user.id, Txn.kind == "salary", Txn.status == "posted")
                            .order_by(Txn.at.desc()).limit(1)).first()
    if last is None:
        return None
    day = clock.to_date(last.at).day
    candidate = ctx.today.replace(day=min(day, 28))
    return candidate if candidate > ctx.today else clock.add_months(candidate, 1)


def safe_run(ctx: Ctx, r: dict) -> dict:
    checking = ledger.checking(ctx.session, ctx.user.id)
    payday = next_payday(ctx)
    # without a salary on record: to the end of this month
    until = payday or (clock.add_months(ctx.today.replace(day=1), 1) - timedelta(days=1))
    names = {p.id: p.name for p in ctx.session.exec(select(Payee).where(Payee.user_id == ctx.user.id))}
    coming = []
    for row in ctx.session.exec(select(ScheduledTransfer).where(ScheduledTransfer.user_id == ctx.user.id,
                                                                ScheduledTransfer.status == "scheduled")):
        day = clock.to_date(row.run_at)
        while day < until:
            if day >= ctx.today:
                coming.append({"kind": "transfer", "what": names.get(row.payee_id, "?"), "on": day.isoformat(), "fen": row.amount_fen})
            if row.repeat != "monthly":
                break
            day = clock.add_months(day, 1)
    for sub in ctx.session.exec(select(Subscription).where(Subscription.user_id == ctx.user.id, Subscription.status == "active")):
        day = date.fromisoformat(sub.next_charge_on[:10])
        if ctx.today <= day < until:
            coming.append({"kind": "subscription", "what": sub.merchant, "on": day.isoformat(), "fen": sub.amount_fen})
    coming.sort(key=lambda c: c["on"])
    owed = sum(c["fen"] for c in coming)
    days = max((until - ctx.today).days, 1)
    left = checking.balance_fen - owed
    return {"balance_fen": checking.balance_fen, "coming": coming, "owed_fen": owed, "left_fen": left,
            "until": until.isoformat(), "payday": payday is not None, "days": days, "per_day_fen": max(left, 0) // days}


def safe_reply(ctx: Ctx, r: dict, res: dict) -> str:
    until = date.fromisoformat(res["until"])
    when = (ctx.t(f"到下次发工资（{until.month}月{until.day}日，还有 {res['days']} 天）前", f"Until your next salary ({until:%d %b}, in {res['days']} days)")
            if res["payday"] else ctx.t(f"到月底（还有 {res['days']} 天）前", f"Until the end of the month ({res['days']} days)"))
    if res["left_fen"] >= 0:
        head = ctx.t(f"{when}，可以放心花 {yuan(res['left_fen'])}，平均每天 {yuan(res['per_day_fen'])}。",
                     f"{when}, you can safely spend {yuan(res['left_fen'])}: about {yuan(res['per_day_fen'])} a day.")
    else:
        head = ctx.t(f"{when}，已经安排的付款比活期余额多 {yuan(-res['left_fen'])}，请留意。",
                     f"{when}, the payments already arranged come to {yuan(-res['left_fen'])} more than your current account holds.")
    lines = [head, ctx.t(f"活期余额 {yuan(res['balance_fen'])}", f"Current account {yuan(res['balance_fen'])}")]
    for c in res["coming"][:8]:
        on = date.fromisoformat(c["on"])
        label = ctx.t("预约转账给" if c["kind"] == "transfer" else "自动续费 ", "transfer to " if c["kind"] == "transfer" else "renewal: ")
        lines.append(ctx.t(f"− {label}{c['what']}（{on.month}月{on.day}日）{yuan(c['fen'])}", f"− {label}{c['what']} ({on:%d %b}) {yuan(c['fen'])}"))
    if len(res["coming"]) > 8:
        lines.append(ctx.t(f"……还有 {len(res['coming']) - 8} 笔", f"… {len(res['coming']) - 8} more"))
    lines.append(ctx.t("储蓄账户和预留的钱没有算进来。", "Savings and money set aside are not counted."))
    return "\n".join(lines)


register(Action(
    name="safe_to_spend", args=Args,
    help="How much the customer can still spend until the next salary: the current account minus the scheduled "
         "transfers and subscription renewals due before then ('这个月还能花多少', 'how much can I spend until payday').",
    resolve=lambda ctx, a: {}, run=safe_run,
    describe=lambda ctx, r: ctx.t("算一算到发工资前还能花多少", "Work out what's safe to spend until payday"),
    reply=safe_reply, card=lambda ctx, r, res: {"type": "safe_to_spend", **res},
    examples=["这个月还能花多少", "how much can I spend until payday"],
))

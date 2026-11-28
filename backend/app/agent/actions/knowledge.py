"""Green actions that answer how things work and what the customer can afford, from the bank's own data and words.

explain: a written answer with its source (app/agent/knowledge.py); the model only picks the topic.
safe_to_spend: what is left to spend until the next salary, after the payments already arranged before then.
upcoming: what is coming up that the customer may want to arrange, each with what to say to do it.
"""

from datetime import date, timedelta
from typing import Literal

from pydantic import Field
from sqlmodel import select

from app import clock
from app.agent import knowledge
from app.agent.core import Action, Args, Ctx, register
from app.bank import ledger
from app.models import Payee, ScheduledTransfer, Subscription, Transfer, Txn
from app.money import to_fen, yuan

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
         "(征信), risk_levels (investment risk levels, why I can't buy a product), beta (what β / 贝塔 means in general; "
         "the beta OF a named share or fund is market_analysis), ibps (超级网银).",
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


class SafeArgs(Args):
    amount_yuan: float | None = Field(default=None, gt=0)  # 'can I afford a 5000 computer': what it would cost
    item: str | None = Field(default=None, max_length=20)
    send_to: str | None = Field(default=None, max_length=20)  # 'should I send 200 to my mom': who, as the customer said it


CUSHION_FEN = 100_000  # under ¥1,000 left until payday after a purchase: 'tight'


def afford_line(ctx: Ctx, r: dict, res: dict) -> str | None:
    """The answer to 'can I afford it', first: yes, tight or no, and what would be left."""
    fen = r.get("fen")
    if not fen:
        return None
    what = r.get("item") or ctx.t("这笔", "it")
    after = res["left_fen"] - fen
    per_day = max(after, 0) // res["days"]
    if who := r.get("send_to"):  # a question about a transfer: the facts, and the decision stays the customer's
        if after < 0:
            return ctx.t(f"现在转会比较吃紧：转给{who} {yuan(fen)} 后，到发工资前能放心花的会差 {yuan(-after)}。",
                         f"It would leave you short: after sending {yuan(fen)} to {who}, you'd be {yuan(-after)} short until payday.")
        if after < CUSHION_FEN:
            return ctx.t(f"能转，但比较紧：转给{who} {yuan(fen)} 后，到发工资前只剩 {yuan(after)}，每天约 {yuan(per_day)}。",
                         f"You can, but it's tight: after sending {yuan(fen)} to {who} you'd have {yuan(after)} until payday, about {yuan(per_day)} a day.")
        return ctx.t(f"钱是够的：转给{who} {yuan(fen)} 后，到发工资前还剩 {yuan(after)}，每天约 {yuan(per_day)}；已经扣掉了要到期的付款。",
                     f"You can afford it: after sending {yuan(fen)} to {who} you'd still have {yuan(after)} until payday, about "
                     f"{yuan(per_day)} a day, with the payments due already counted.")
    if after < 0:
        return ctx.t(f"不够：买{what}要 {yuan(fen)}，到发工资前能放心花的只有 {yuan(max(res['left_fen'], 0))}，还差 {yuan(-after)}。建议发工资后再买，或者先从储蓄里调一部分。",
                     f"Not yet: {what} costs {yuan(fen)}, but only {yuan(max(res['left_fen'], 0))} is safe to spend until payday, {yuan(-after)} short. "
                     "Wait for payday, or move some from savings first.")
    if after < CUSHION_FEN:
        return ctx.t(f"能买，但比较紧：花掉 {yuan(fen)} 后，到发工资前只剩 {yuan(after)}，每天约 {yuan(per_day)}。",
                     f"You can, but it's tight: after {yuan(fen)} you'd have {yuan(after)} until payday, about {yuan(per_day)} a day.")
    return ctx.t(f"买得起：花掉 {yuan(fen)} 后，到发工资前还剩 {yuan(after)}，每天约 {yuan(per_day)}；下面已经扣掉了要到期的付款。",
                 f"Yes: after {yuan(fen)} you'd still have {yuan(after)} until payday, about {yuan(per_day)} a day, with the payments below already counted.")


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
    if verdict := afford_line(ctx, r, res):
        lines.insert(0, verdict)
    for c in res["coming"][:8]:
        on = date.fromisoformat(c["on"])
        label = ctx.t("预约转账给" if c["kind"] == "transfer" else "自动续费 ", "transfer to " if c["kind"] == "transfer" else "renewal: ")
        lines.append(ctx.t(f"− {label}{c['what']}（{on.month}月{on.day}日）{yuan(c['fen'])}", f"− {label}{c['what']} ({on:%d %b}) {yuan(c['fen'])}"))
    if len(res["coming"]) > 8:
        lines.append(ctx.t(f"……还有 {len(res['coming']) - 8} 笔", f"… {len(res['coming']) - 8} more"))
    lines.append(ctx.t("储蓄账户和预留的钱没有算进来。", "Savings and money set aside are not counted."))
    if (who := r.get("send_to")) and r.get("fen"):
        amount = f"{r['fen'] / 100:g}"
        lines.append(ctx.t(f"转不转由你决定；要转的话说“给{who}转{amount}”。", f"Whether to send it is up to you; to go ahead, say “send {amount} to {who}”."))
    return "\n".join(lines)


register(Action(
    name="safe_to_spend", args=SafeArgs,
    help="How much the customer can still spend until the next salary: the current account minus the scheduled "
         "transfers and subscription renewals due before then ('这个月还能花多少', 'how much can I spend until payday'). "
         "Also 'can I afford X' ('我能买一台5000的电脑吗', 'can I afford a 5000 laptop'): amount_yuan = its price, item = what it is; "
         "the answer starts with yes, tight or not yet. A question whether to send someone money ('should I send 200 to my "
         "mom', '要不要给妈妈转200'): amount_yuan and send_to (who); it never sends.",
    resolve=lambda ctx, a: {k: v for k, v in (("fen", to_fen(a.amount_yuan) if a.amount_yuan else None), ("item", a.item),
                                              ("send_to", a.send_to)) if v},
    run=safe_run,
    describe=lambda ctx, r: ctx.t("算一算到发工资前还能花多少", "Work out what's safe to spend until payday"),
    reply=safe_reply, card=lambda ctx, r, res: {"type": "safe_to_spend", **res},
    examples=["这个月还能花多少", "how much can I spend until payday"],
))


# --- what is coming up ---

RELATION_SAY = {"mother": ("妈妈", "my mom"), "father": ("爸爸", "my dad"), "spouse": ("爱人", "my partner")}
BIRTHDAY_DAYS = 40  # as far ahead as the birthday reminder on Home (agent/scheduler.reminders)


def upcoming_run(ctx: Ctx, r: dict) -> dict:
    """Family birthdays in the next 40 days, renewals and scheduled transfers in the next 7, and transfers still on
    their way: things the customer may want to arrange, each with the words that would do it."""
    items = []
    week = ctx.today + timedelta(days=7)
    for p in ctx.session.exec(select(Payee).where(Payee.user_id == ctx.user.id, Payee.birthday.is_not(None))):
        day = clock.next_birthday(p.birthday, ctx.today)
        if p.relationship in RELATION_SAY and (day - ctx.today).days <= BIRTHDAY_DAYS:
            zh, en = RELATION_SAY[p.relationship]
            # the same words as the reminder on Home, which the birthday plan understands
            items.append({"kind": "birthday", "on": day.isoformat(), "who": p.name, "who_en": p.name_en or p.name,
                          "say": ctx.t(f"{zh}生日快到了，帮我预留1000元，提前两天订花和蛋糕",
                                       f"It's {en}'s birthday soon: set aside 1000 and order flowers and a cake two days before")})
    for s in ctx.session.exec(select(Subscription).where(Subscription.user_id == ctx.user.id, Subscription.status == "active")):
        day = date.fromisoformat(s.next_charge_on[:10])
        if ctx.today <= day <= week:
            items.append({"kind": "renewal", "on": day.isoformat(), "what": s.merchant, "fen": s.amount_fen,
                          "say": ctx.t(f"取消{s.merchant}", f"Cancel {s.merchant}")})
    names = {p.id: (p.name, p.name_en or p.name) for p in ctx.session.exec(select(Payee).where(Payee.user_id == ctx.user.id))}
    for row in ctx.session.exec(select(ScheduledTransfer).where(ScheduledTransfer.user_id == ctx.user.id,
                                                                ScheduledTransfer.status == "scheduled")):
        day = clock.to_date(row.run_at)
        if ctx.today <= day <= week:
            zh, en = names.get(row.payee_id, ("?", "?"))
            items.append({"kind": "scheduled", "on": day.isoformat(), "who": zh, "who_en": en, "fen": row.amount_fen,
                          "say": ctx.t("我有哪些预约转账", "Show my scheduled transfers")})
    for row in ctx.session.exec(select(Transfer).where(Transfer.user_id == ctx.user.id, Transfer.status == "accepted")):
        items.append({"kind": "on_its_way", "on": row.arrive_at[:16], "who": row.payee_name, "who_en": row.payee_name_en,
                      "fen": row.amount_fen, "say": ctx.t("撤销刚才的转账", "Undo the last transfer")})
    items.sort(key=lambda i: i["on"])
    return {"items": items}


def upcoming_line(ctx: Ctx, i: dict) -> str:
    on = i["on"][5:10].replace("-", "/")
    if i["kind"] == "birthday":
        return ctx.t(f"· {on} {i['who']}生日：可以说“{i['say']}”", f"· {on} {i['who_en']}'s birthday: say “{i['say']}”")
    if i["kind"] == "renewal":
        return ctx.t(f"· {on} {i['what']}自动续费 {yuan(i['fen'])}：不要了可以说“{i['say']}”",
                     f"· {on} {i['what']} renews for {yuan(i['fen'])}: if you don't want it, say “{i['say']}”")
    if i["kind"] == "scheduled":
        return ctx.t(f"· {on} 预约给{i['who']}转 {yuan(i['fen'])}", f"· {on} scheduled transfer of {yuan(i['fen'])} to {i['who_en']}")
    return ctx.t(f"· 给{i['who']}的 {yuan(i['fen'])} 预计 {i['on'][5:16].replace('T', ' ')} 到账，到账前可以说“{i['say']}”",
                 f"· {yuan(i['fen'])} to {i['who_en']} arrives around {i['on'][5:16].replace('T', ' ')}; until then you can say “{i['say']}”")


def upcoming_reply(ctx: Ctx, r: dict, res: dict) -> str:
    if not res["items"]:
        return ctx.t("最近没有需要安排的事：40 天内没有家人生日，7 天内没有续费或预约转账。",
                     "Nothing to arrange: no family birthdays in the next 40 days, and no renewals or scheduled transfers this week.")
    return "\n".join([ctx.t(f"最近有 {len(res['items'])} 件事：", f"{len(res['items'])} things coming up:"),
                      *(upcoming_line(ctx, i) for i in res["items"][:10])])


register(Action(
    name="upcoming", args=Args,
    help="What is coming up that the customer may want to arrange: family birthdays in the next 40 days, renewals and scheduled "
         "transfers in the next 7, transfers still on their way ('最近有什么需要我安排的吗', 'anything coming up?').",
    resolve=lambda ctx, a: {}, run=upcoming_run,
    describe=lambda ctx, r: ctx.t("看看最近有什么需要安排", "See what's coming up"),
    reply=upcoming_reply, card=lambda ctx, r, res: {"type": "upcoming", **res},
    examples=["最近有什么需要我安排的吗", "anything coming up?"],
))

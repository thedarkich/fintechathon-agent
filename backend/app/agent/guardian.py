"""亲情守护 (family guardian): a family member, on their own WeChat, is told at once when the customer meets a scam
script, plans or sends a risky payment, or trips a safety lock, and can protect the account from there.

What a guardian can do on their own is only ever protective: freeze the customer's cards, pause payments through the
assistant (a safety lock the customer lifts with their PIN and an SMS code), or stop a delayed transfer before it
arrives. A guardian never sees balances, never starts or changes a payment, and never moves money anywhere but back to
the customer. Each action is audited and the customer is told who did it.

With the customer's consent, given in the bank app with their PIN for one guardian at a time and withdrawn there at any
time, a guardian may also:
- see the customer's bills (transactions and spending, read-only, masked; never a balance): `sees_bills_at`;
- confirm the customer's large payments (`confirms_large_at`): a plan the customer has approved and verified that holds
  a payment the rules put at red waits (plan status `awaiting_guardian`) until one of those guardians says yes, and is
  cancelled on a no or after CONFIRM_MINUTES. The guardian's yes is an extra gate after the customer's own PIN and code,
  never instead of them; the step is checked by the rules again when it runs (executor.execute).
Whether a payment waits is decided here by fixed code from the tiers the policy already set, never by a model.

Alerts are written by fixed code from the bank's own decisions (screening, policy, locks), never by a model.
"""

from datetime import timedelta

from sqlmodel import Session, select

from app import clock
from app.agent import audit
from app.models import (
    Card,
    Conversation,
    Guardian,
    GuardianAlert,
    GuardianRequest,
    Notification,
    Plan,
    SafetyLock,
    Transfer,
    UserAccount,
    now_iso,
)

PAUSE_REASON = "GUARDIAN_PAUSE"


def active(session: Session, user_id: str) -> list[Guardian]:
    return list(session.exec(select(Guardian).where(Guardian.user_id == user_id, Guardian.revoked_at.is_(None))))


def alert(session: Session, user_id: str, kind: str, title: tuple[str, str], body: tuple[str, str], *,
          plan_id: str | None = None, transfer_id: str | None = None,
          request_id: str | None = None) -> GuardianAlert | None:
    """Tell the customer's guardians, if there are any. The same thing twice within a minute (a retried message, the
    same plan seen again: the same kind and the same words) is told once; a different scam a moment later is told too."""
    if not active(session, user_id):
        return None
    since = (clock.parse(now_iso()) - timedelta(minutes=1)).isoformat()
    recent = session.exec(select(GuardianAlert).where(
        GuardianAlert.user_id == user_id, GuardianAlert.kind == kind, GuardianAlert.at >= since,
        GuardianAlert.plan_id == plan_id, GuardianAlert.transfer_id == transfer_id, GuardianAlert.body == body[0],
        GuardianAlert.request_id == request_id)).first()
    if recent is not None:
        return recent
    row = GuardianAlert(user_id=user_id, kind=kind, title=title[0], title_en=title[1], body=body[0], body_en=body[1],
                        plan_id=plan_id, transfer_id=transfer_id, request_id=request_id)
    session.add(row)
    session.flush()
    audit.append(session, user_id, "guardian_alert", {"kind": kind, "alert": row.id})
    return row


def excerpt(text: str, limit: int = 36) -> str:
    """The start of what the customer said, for the guardian to recognise it; digits beyond four are hidden."""
    import re

    short = text.strip().replace("\n", " ")
    short = short[:limit] + ("…" if len(short) > limit else "")
    return re.sub(r"\d{5,}", lambda m: m.group(0)[:2] + "*" * (len(m.group(0)) - 4) + m.group(0)[-2:], short)


# --- what a guardian can do: protect, and nothing else ---

def tell_customer(session: Session, guardian: Guardian, key: str, title: tuple[str, str], body: tuple[str, str]) -> None:
    """The customer hears what their guardian did, on the bank app's home and in the Mini Program's chat."""
    if session.exec(select(Notification).where(Notification.user_id == guardian.user_id, Notification.key == key)).first():
        return
    session.add(Notification(user_id=guardian.user_id, key=key, at=now_iso(), kind="guardian", title=title[0],
                             title_en=title[1], body=body[0], body_en=body[1]))


def freeze_cards(session: Session, guardian: Guardian) -> int:
    cards = list(session.exec(select(Card).where(Card.user_id == guardian.user_id, Card.status == "active")))
    if not cards:
        return 0  # nothing to freeze: nothing to tell the customer either
    for card in cards:
        card.status = "frozen"
        session.add(card)
    audit.append(session, guardian.user_id, "guardian_action", {"action": "freeze", "guardian": guardian.label,
                                                                "cards": [c.last4 for c in cards]})
    tell_customer(session, guardian, f"guardian-freeze-{now_iso()[:16]}",
                  (f"{guardian.label}帮你冻结了银行卡", f"Your {en(guardian.label)} froze your cards"),
                  ("为了安全，家人刚刚冻结了你的银行卡。要解冻，请在 App 里说“解冻银行卡”，用交易密码和短信验证码确认。",
                   "To keep you safe, your family just froze your cards. To unfreeze, say “unfreeze my card” in the "
                   "app and confirm with your PIN and an SMS code."))
    return len(cards)


def pause_assistant(session: Session, guardian: Guardian) -> bool:
    if any(lock.reason == PAUSE_REASON and lock.cleared_at is None for lock in
           session.exec(select(SafetyLock).where(SafetyLock.user_id == guardian.user_id))):
        return False
    # payments only: the customer can still ask, check balances and freeze a card; lifted in the bank app with the
    # PIN and an SMS code (api/bank.py unlock)
    session.add(SafetyLock(user_id=guardian.user_id, scope="payments", reason=PAUSE_REASON))
    audit.append(session, guardian.user_id, "lock", {"scope": "payments", "reason": PAUSE_REASON, "by": guardian.label})
    tell_customer(session, guardian, f"guardian-pause-{now_iso()[:16]}",
                  (f"{guardian.label}暂停了小狐付款", f"Your {en(guardian.label)} paused payments through Foxy"),
                  ("家人暂停了小狐付款：现在不能通过小狐转账或付款，查余额、问问题、冻结银行卡都照常。要恢复，在 App 里用交易密码和短信验证码解除。",
                   "Your family paused payments through Foxy: no transfers or payments for now; balances, questions and "
                   "freezing a card work as usual. To resume, lift it in the app with your PIN and an SMS code."))
    return True


def stop_transfer(session: Session, guardian: Guardian, transfer_id: str) -> Transfer:
    from app.bank import transfers

    row = session.get(Transfer, transfer_id)
    if row is None or row.user_id != guardian.user_id:
        raise LookupError(transfer_id)
    user = session.get(UserAccount, guardian.user_id)
    transfers.cancel(session, row, clock.now(session, user.id))  # money back to the customer's own account only
    audit.append(session, guardian.user_id, "guardian_action", {"action": "cancel", "guardian": guardian.label,
                                                                "transfer": row.id})
    tell_customer(session, guardian, f"guardian-cancel-{row.id}",
                  (f"{guardian.label}帮你撤销了一笔转账", f"Your {en(guardian.label)} stopped a transfer"),
                  (f"给 {row.payee_name} 的 ¥{row.amount_fen / 100:,.2f} 还没到账，家人帮你撤销了，钱已回到你的账户。",
                   f"The ¥{row.amount_fen / 100:,.2f} to {row.payee_name_en} hadn't arrived; your family stopped it and "
                   f"the money is back in your account."))
    return row


LABELS_EN = {"儿子": "son", "女儿": "daughter", "配偶": "partner", "老伴": "partner", "家人": "family", "孙子": "grandson",
             "孙女": "granddaughter"}


def en(label: str) -> str:
    return LABELS_EN.get(label, "family")


# --- with the customer's consent: bills, and a second yes on large payments ---

CONFIRM_MINUTES = 30  # a held payment the guardian hasn't answered by then is cancelled, and nothing is debited
CONSENTS = {"bills": "sees_bills_at", "confirm": "confirms_large_at"}


def consenting(session: Session, user_id: str, what: str) -> list[Guardian]:
    return [g for g in active(session, user_id) if getattr(g, CONSENTS[what])]


def held_steps(plan: Plan) -> list[dict]:
    """The steps that make a plan wait for a guardian: payments the rules put at red (over ¥1,000 today or in 24
    hours, a large payment to a new payee, a name that doesn't match, a scam purpose...), still to run. The tiers come
    from policy.decide; nothing here changes them."""
    from app.agent.actions import REGISTRY

    return [s for s in plan.steps if s.get("status") == "pending" and s.get("tier") == "red"
            and REGISTRY[s["action"]].payment is not None]


def needs_confirmation(session: Session, plan: Plan) -> bool:
    return bool(held_steps(plan)) and bool(consenting(session, plan.user_id, "confirm"))


def pending_request(session: Session, plan_id: str) -> GuardianRequest | None:
    return session.exec(select(GuardianRequest).where(GuardianRequest.plan_id == plan_id,
                                                      GuardianRequest.status == "pending")).first()


def latest_request(session: Session, plan_id: str) -> GuardianRequest | None:
    return session.exec(select(GuardianRequest).where(GuardianRequest.plan_id == plan_id)
                        .order_by(GuardianRequest.created_at.desc())).first()


def who_asked(session: Session, request: GuardianRequest) -> tuple[str, str]:
    """The guardians asked, as the customer calls them: (儿子、女儿, son or daughter)."""
    rows = [session.get(Guardian, gid) for gid in request.asked or []]
    labels = list(dict.fromkeys(g.label for g in rows if g is not None)) or ["家人"]
    return "、".join(labels), " or ".join(dict.fromkeys(en(x) for x in labels))


def request_view(session: Session, request: GuardianRequest | None, lang: str) -> dict | None:
    """What the customer's card and Home say about a held payment: who was asked, until when, and how it ended."""
    if request is None:
        return None
    zh_who, en_who = who_asked(session, request)
    until = clock.parse(request.expires_at).astimezone(clock.CST)
    return {"id": request.id, "status": request.status, "who": zh_who if lang == "zh" else en_who,
            "expires_at": request.expires_at, "until": until.strftime("%H:%M"), "fen": request.fen,
            "decided_by": (request.decided_by if lang == "zh" else en(request.decided_by)) if request.decided_by else None,
            "minutes": CONFIRM_MINUTES,
            "remaining_seconds": max(0, int((until - clock.now(session, request.user_id)).total_seconds()))}


def hold(ctx, plan: Plan) -> GuardianRequest:
    """The customer said yes and verified; the payment now waits for a guardian. Told to every guardian with the
    permission, with what the customer is about to pay, as the customer's own confirm card states it."""
    from app.agent.actions import REGISTRY
    from app.agent.core import Ctx
    from app.channels import wechat

    session = ctx.session
    held = held_steps(plan)
    fen = sum((s.get("resolved") or {}).get("fen") or 0 for s in held)
    expires = clock.iso(ctx.now + timedelta(minutes=CONFIRM_MINUTES))
    request = GuardianRequest(user_id=plan.user_id, plan_id=plan.id, fen=fen, expires_at=expires,
                              asked=[g.id for g in consenting(session, plan.user_id, "confirm")])
    session.add(request)
    session.flush()
    zh_ctx = Ctx(session=session, user=ctx.user, now=ctx.now, lang="zh", plan=plan)
    en_ctx = Ctx(session=session, user=ctx.user, now=ctx.now, lang="en", plan=plan)
    what_zh = "；".join(wechat.mask(REGISTRY[s["action"]].describe(zh_ctx, s["resolved"])) for s in held)
    what_en = "; ".join(wechat.mask(REGISTRY[s["action"]].describe(en_ctx, s["resolved"])) for s in held)
    until = clock.parse(expires).astimezone(clock.CST).strftime("%H:%M")
    alert(session, plan.user_id, "confirm_request",
          (f"{{who}}要转出 ¥{fen / 100:,.2f}，等你确认", f"{{who}} wants to pay ¥{fen / 100:,.2f}: your OK is needed"),
          (f"{what_zh}\n{{who}}已经用交易密码和验证码确认过。按{{who}}开启的大额确认，你同意后才会转出；"
           f"{until} 前没有回复会自动取消，钱不会扣。拿不准就先给{{who}}打个电话。",
           f"{what_en}\n{{who}} has already confirmed it with their PIN and a code. As {{who}} asked, it goes ahead only "
           f"after your OK; if you don't answer by {until} it is cancelled and nothing is taken. If unsure, call {{who}} first."),
          plan_id=plan.id, request_id=request.id)
    audit.append(session, plan.user_id, "guardian_confirm_requested",
                 {"request": request.id, "fen": fen, "guardians": len(request.asked), "expires_at": expires}, plan.id)
    return request


def can_answer(request: GuardianRequest, row: Guardian) -> bool:
    return request.status == "pending" and row.id in (request.asked or [])


def say_to_customer(session: Session, plan: Plan, lead: tuple[str, str]) -> None:
    """The customer's own chat hears how it ended (the bank app and the Mini Program share it): the lead line, then
    the plan's reply as code writes it from the steps, in the plan's language."""
    from app.agent import service
    from app.agent.core import Ctx

    user = session.get(UserAccount, plan.user_id)
    conversation = session.get(Conversation, plan.conversation_id)
    if conversation is None:
        return
    ctx = Ctx(session=session, user=user, now=clock.now(session, user.id), lang=plan.lang, plan=plan)
    message = service.reply_for_plan(session, ctx, conversation, plan)
    message.text = "\n".join(x for x in (lead[0] if plan.lang == "zh" else lead[1], message.text) if x)
    session.add(message)


def decide(session: Session, row: Guardian, request: GuardianRequest, yes: bool) -> Plan:
    """A guardian's answer. Yes: the plan runs as the customer approved it, through the executor, which checks every
    step against the rules again first (a lock, the day's cap, a tier gone up) and moves money only through the ledger.
    No: the plan is cancelled and nothing is debited. Either way the customer is told who answered."""
    from app.agent import executor
    from app.agent.core import Ctx

    plan = session.get(Plan, request.plan_id)
    user = session.get(UserAccount, request.user_id)
    request.status = "approved" if yes else "rejected"
    request.decided_by, request.decided_by_id, request.decided_at = row.label, row.id, now_iso()
    session.add(request)
    for a in session.exec(select(GuardianAlert).where(GuardianAlert.request_id == request.id)):
        a.handled, a.handled_by, a.handled_at = ("approve" if yes else "reject"), row.label, request.decided_at
        session.add(a)
    audit.append(session, user.id, "guardian_action", {"action": "approve" if yes else "reject", "guardian": row.label,
                                                       "request": request.id, "fen": request.fen}, plan.id)
    ctx = Ctx(session=session, user=user, now=clock.now(session, user.id), lang=plan.lang, plan=plan)
    money = f"¥{request.fen / 100:,.2f}"
    if yes:
        plan = executor.execute(ctx, plan)
        tell_customer(session, row, f"guardian-approve-{request.id}",
                      (f"{row.label}同意了你的大额转账", f"Your {en(row.label)} approved your large payment"),
                      (f"{money} 已经{row.label}确认，银行已按你的确认办理。",
                       f"Your {en(row.label)} said yes to the {money}; the bank went ahead as you confirmed it."))
        say_to_customer(session, plan, (f"{row.label}已同意这笔 {money}。", f"Your {en(row.label)} approved the {money}."))
    else:
        plan = executor.cancel(ctx, plan, rollback=False)
        tell_customer(session, row, f"guardian-reject-{request.id}",
                      (f"{row.label}没有同意你的大额转账", f"Your {en(row.label)} didn't approve your large payment"),
                      (f"{money} 没有转出，钱还在你的账户里。可以先和{row.label}通个电话。",
                       f"The {money} wasn't sent and is still in your account. Maybe give your {en(row.label)} a call."))
        say_to_customer(session, plan, (f"{row.label}没有同意这笔 {money}，已取消，钱没有转出。",
                                        f"Your {en(row.label)} didn't approve the {money}. It's cancelled and no money "
                                        f"left your account."))
    session.commit()
    return plan


def expire(session: Session, user_id: str) -> int:
    """Held payments nobody answered in time are cancelled (nothing debited) and the customer is told. Run on every
    scheduler tick for the customer and whenever a guardian reads or answers, so it never waits on one of them."""
    from app.agent import executor
    from app.agent.core import Ctx

    user = session.get(UserAccount, user_id)
    if user is None:
        return 0
    now = clock.now(session, user_id)
    count = 0
    for request in session.exec(select(GuardianRequest).where(GuardianRequest.user_id == user_id,
                                                              GuardianRequest.status == "pending")).all():
        plan = session.get(Plan, request.plan_id)
        if plan is None or plan.status != "awaiting_guardian":
            request.status = "cancelled"  # stopped meanwhile by the customer or an operator
            session.add(request)
            continue
        if clock.parse(request.expires_at) > now:
            continue
        request.status, request.decided_at = "expired", now_iso()
        session.add(request)
        for a in session.exec(select(GuardianAlert).where(GuardianAlert.request_id == request.id)):
            a.handled, a.handled_at = "expired", request.decided_at
            session.add(a)
        ctx = Ctx(session=session, user=user, now=now, lang=plan.lang, plan=plan)
        plan = executor.cancel(ctx, plan, rollback=False)
        audit.append(session, user_id, "guardian_confirm_expired", {"request": request.id, "fen": request.fen}, plan.id)
        money = f"¥{request.fen / 100:,.2f}"
        session.add(Notification(user_id=user_id, key=f"guardian-expired-{request.id}", at=now_iso(), kind="guardian",
                                 title="家人没有及时确认，大额转账已取消",
                                 title_en="Your family didn't answer in time: payment cancelled",
                                 body=f"{money} 等了 {CONFIRM_MINUTES} 分钟没有家人确认，已自动取消，钱没有转出。",
                                 body_en=f"The {money} waited {CONFIRM_MINUTES} minutes without your family's OK, so it "
                                         f"was cancelled and no money left your account."))
        say_to_customer(session, plan, (f"家人 {CONFIRM_MINUTES} 分钟内没有确认这笔 {money}，已自动取消，钱没有转出。",
                                        f"Your family didn't confirm the {money} within {CONFIRM_MINUTES} minutes, so "
                                        f"it's cancelled and no money left your account."))
        count += 1
    return count


def withdrawn(session: Session, plan: Plan) -> None:
    """The customer (or an operator) stopped a plan that was waiting for a guardian: the request closes, and the
    guardian's card says so instead of asking."""
    request = pending_request(session, plan.id)
    if request is None:
        return
    request.status, request.decided_at = "cancelled", now_iso()
    session.add(request)
    for a in session.exec(select(GuardianAlert).where(GuardianAlert.request_id == request.id)):
        a.handled, a.handled_at = "withdrawn", request.decided_at
        session.add(a)
    audit.append(session, plan.user_id, "guardian_confirm_withdrawn", {"request": request.id}, plan.id)


CONSENT_WORDS = {
    ("bills", True): ("{who}允许你查看TA的账单", "{who} let you see their bills",
                      "现在可以在这里查看{who}的交易和消费（只读，看不到余额）。{who}随时可以在银行 App 里关掉。",
                      "You can now see {who}'s transactions and spending here (read-only, no balances). {who} can turn "
                      "it off in the bank app at any time."),
    ("bills", False): ("{who}关闭了账单查看", "{who} turned off bill sharing",
                       "你不能再查看{who}的账单了。提醒和保护措施照常。",
                       "You can no longer see {who}'s bills. Alerts and protective steps work as before."),
    ("confirm", True): ("{who}请你帮忙确认大额转账", "{who} asked you to confirm their large payments",
                        "以后{who}的大额转账（需要交易密码和验证码的那种），{who}确认后还要等你同意才会转出；"
                        f"{CONFIRM_MINUTES} 分钟内没有回复会自动取消。",
                        "From now on, {who}'s large payments (the ones that need a PIN and a code) wait for your OK after "
                        f"{{who}} confirms them; unanswered after {CONFIRM_MINUTES} minutes, they are cancelled."),
    ("confirm", False): ("{who}关闭了大额转账确认", "{who} turned off large-payment confirmation",
                         "{who}的大额转账不再需要你确认。如果这不是{who}自己的意思（比如有人在电话里指导TA这样做），请马上联系{who}。",
                         "{who}'s large payments no longer need your OK. If this wasn't their own idea (someone on the "
                         "phone telling them to do it, say), call {who} now."),
}


def set_consent(session: Session, row: Guardian, what: str, on: bool) -> bool:
    """The customer turns one permission on or off for one guardian (the PIN is checked by the caller). Audited, and
    the guardian is told, so turning large-payment confirmation off is never silent."""
    field = CONSENTS[what]
    if bool(getattr(row, field)) == on:
        return False
    setattr(row, field, now_iso() if on else None)
    session.add(row)
    audit.append(session, row.user_id, "guardian_consent", {"label": row.label, "what": what, "on": on})
    words = CONSENT_WORDS[(what, on)]
    session.add(GuardianAlert(user_id=row.user_id, kind="consent", title=words[0], title_en=words[1], body=words[2],
                              body_en=words[3], guardian_id=row.id))
    return True


# --- with the bills permission: what the family is told about everyday payments ---

DAILY_COUNT = 5  # this many payments out in one day...
DAILY_FEN = 200_000  # ...adding up to at least ¥2,000: notify again each five additional payments
OUT_KINDS = ("card", "transfer_out", "direct_debit", "order")  # money leaving to someone else (not own-account moves)
QUIET = ("consent", "payment_note")  # for information only: no buttons, nothing to buzz about


def daily_check(session: Session, user_id: str) -> int:
    """Many payments in one day (DAILY_COUNT or more, together DAILY_FEN or more) is told at each group of DAILY_COUNT to each
    guardian the customer lets see their bills: card payments in shops count too, not only what the assistant sent.
    Fixed rules over the bank's own records; the alert lists the biggest payees and offers the protective steps."""
    from collections import Counter

    from app.bank import analysis

    watchers = consenting(session, user_id, "bills")
    if not watchers:
        return 0
    today = clock.now(session, user_id).date()
    txns = [t for t in analysis.txns_between(session, user_id, today, today + timedelta(days=1))
            if t.amount_fen < 0 and t.status == "posted" and t.kind in OUT_KINDS]
    # payments verified today and waiting for the family count too: past the day's ¥1,000 each one waits (confirming
    # large payments), and many small transfers would otherwise stop short of the line (dated by the bank's clock)
    waiting = [r for r in session.exec(select(GuardianRequest).where(GuardianRequest.user_id == user_id,
                                                                     GuardianRequest.status == "pending")).all()
               if (clock.parse(r.expires_at) - timedelta(minutes=CONFIRM_MINUTES)).date() == today]
    paid = -sum(t.amount_fen for t in txns)
    held = sum(r.fen for r in waiting)
    count, total = len(txns) + len(waiting), paid + held
    if count < DAILY_COUNT or total < DAILY_FEN:
        return 0
    by_who = Counter()
    times = Counter()
    for t in txns:
        by_who[t.counterparty] += -t.amount_fen
        times[t.counterparty] += 1
    top = by_who.most_common(3)
    zh_top = "、".join(f"{who} ¥{fen / 100:,.2f}" + (f"（{times[who]} 笔）" if times[who] > 1 else "") for who, fen in top)
    en_top = ", ".join(f"{who} ¥{fen / 100:,.2f}" + (f" ({times[who]} payments)" if times[who] > 1 else "") for who, fen in top)
    if waiting:
        title = f"{{who}}今天已付 {len(txns)} 笔，还有 {len(waiting)} 笔等你确认，共 ¥{total / 100:,.2f}"
        title_en = f"{{who}} paid {len(txns)} today and {len(waiting)} more wait for you: ¥{total / 100:,.2f} in all"
        wait_zh = f"等你确认的 {len(waiting)} 笔共 ¥{held / 100:,.2f}，在上面逐笔同意或拒绝。"
        wait_en = f"The {len(waiting)} waiting come to ¥{held / 100:,.2f}: approve or decline each above. "
    else:
        title = f"{{who}}今天付了 {len(txns)} 笔，共 ¥{total / 100:,.2f}"
        title_en = f"{{who}} made {len(txns)} payments today, ¥{total / 100:,.2f} in all"
        wait_zh = wait_en = ""
    paid_zh = f"已付的最大几笔：{zh_top}。" if top else ""
    paid_en = f"Biggest paid: {en_top}. " if top else ""
    told = 0
    # told once for each DAILY_COUNT payments that day (5, then 10, ...): more payments after the alert tell them again
    step = count // DAILY_COUNT
    for g in watchers:
        key = f"daily:{g.id}:{today.isoformat()}" + (f":{step}" if step > 1 else "")
        if session.exec(select(GuardianAlert).where(GuardianAlert.user_id == user_id, GuardianAlert.key == key)).first():
            continue
        session.add(GuardianAlert(
            user_id=user_id, kind="daily_activity", guardian_id=g.id, key=key, title=title, title_en=title_en,
            body=f"超过了「一天 {DAILY_COUNT} 笔且共 ¥{DAILY_FEN / 100:,.0f}」的提醒线。{paid_zh}{wait_zh}"
                 "如果不像是{who}自己的安排，可以先打个电话，或者冻结卡、暂停付款。",
            body_en=f"Over the line of {DAILY_COUNT} payments and ¥{DAILY_FEN / 100:,.0f} in a day. {paid_en}{wait_en}"
                    "If this doesn't sound like {who}, give them a call, or freeze the cards or pause payments."))
        audit.append(session, user_id, "guardian_alert", {"kind": "daily_activity", "count": count, "fen": total,
                                                          "waiting": len(waiting)})
        told += 1
    if told:
        session.flush()
    return told


def payment_note(session: Session, user_id: str, transfer: Transfer, plan_id: str | None) -> None:
    """A transfer that went straight through is told, for information only, to guardians who may see the bills
    (the bank's own record of it; nothing to do). One the family confirmed has its outcome on that card instead."""
    if plan_id and latest_request(session, plan_id) is not None:
        return
    small = transfer.amount_fen <= 100_000  # within the day's ¥1,000 that needs no PIN
    if small:
        return  # everyday amounts aren't the family's business: only many of them in a day is (daily_check)
    for g in consenting(session, user_id, "bills"):
        money = f"¥{transfer.amount_fen / 100:,.2f}"
        session.add(GuardianAlert(
            user_id=user_id, kind="payment_note", guardian_id=g.id, plan_id=plan_id, transfer_id=transfer.id,
            title=f"{{who}}给 {transfer.payee_name} 转了 {money}",
            title_en=f"{{who}} sent {money} to {transfer.payee_name_en}",
            body="金额不大，已转出，不用你处理。" if small else "已转出。只是告诉你，不用处理。",
            body_en="A small amount, already sent. Nothing for you to do." if small else "Sent. Just so you know; nothing to do."))

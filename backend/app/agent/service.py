"""One customer turn: screen → plan → validate → prepare → reply, with every stage audited."""

import re
import time

from sqlmodel import Session, func, or_, select

from app import clock
from app.agent import (
    audit,
    executor,
    fastpath,
    followup,
    guard,
    guardian,
    locks,
    offline,
    policy,
    replies,
    router,
    screening,
)
from app.agent import say as say_check
from app.agent.actions import REGISTRY
from app.agent.core import Ctx
from app.agent.planner import Planner, PlanOut, StepOut, validate
from app.llm import ModelUnavailable
from app.models import Conversation, Message, Payee, Plan, Upload, UserAccount

NUMERIC_FIELDS = {"amount_yuan", "total_yuan", "daily_limit_yuan", "horizon_months",
                  # Smart Savings (actions/savings.py)
                  "target_yuan", "months", "earmarked_yuan", "surplus_yuan", "reserve_yuan", "commitments_yuan",
                  "have_yuan", "monthly_yuan"}
ZERO_FIELDS = {"earmarked_yuan", "commitments_yuan", "reserve_yuan", "have_yuan", "target_yuan", "monthly_yuan"}  # "none" or "idk" is an answer


def detect_lang(text: str, fallback: str) -> str:
    """The message's own language; one that mixes both ("Cancel 百度网盘SVIP" sent from the English app) gets the app's."""
    fallback = fallback if fallback in ("zh", "en") else "zh"
    chinese = len(re.findall(r"[一-鿿]", text))
    words = len(re.findall(r"\b[A-Za-z]{2,}\b", text))
    if chinese and words:
        glue = re.search(r"\b(to|for|send|buy|pay|my|the|some|me|please|can|what|how|cancel|from|and|is|of)\b", text, re.I)
        if glue and ((words >= 3 and chinese <= 8) or (words >= 2 and chinese <= 4)):
            return "en"  # an English sentence with a Chinese name in it
        if chinese >= 6 and words <= 1:
            return "zh"  # a Chinese sentence with an English brand in it
        return fallback
    return "zh" if chinese else "en" if words else fallback


# the customer's chats with the assistant, wherever they were typed: the bank app (kind None) and the Mini Program.
# Both show the same list and either can carry on a chat the other started.
CHAT_KINDS = (None, "miniprogram", "market_alert")


def is_chat(conversation: Conversation) -> bool:
    return conversation.kind in CHAT_KINDS


def chat_kinds(include_alerts: bool = False):
    kinds = ("miniprogram", "market_alert") if include_alerts else ("miniprogram",)
    return or_(Conversation.kind.is_(None), Conversation.kind.in_(kinds))


def latest_chat(session: Session, user_id: str) -> Conversation | None:
    """The chat the customer used last, on either side (by its latest message; a chat never used, by when it opened)."""
    last = func.max(Message.at)
    row = session.exec(select(Conversation.id, last).join(Message, Message.conversation_id == Conversation.id)
                       .where(Conversation.user_id == user_id, Conversation.hidden.is_not(True), chat_kinds())
                       .group_by(Conversation.id).order_by(last.desc()).limit(1)).first()
    if row is not None:
        return session.get(Conversation, row[0])
    return session.exec(select(Conversation).where(Conversation.user_id == user_id, Conversation.hidden.is_not(True),
                                                   chat_kinds()).order_by(Conversation.created_at.desc()).limit(1)).first()


def chat_list(session: Session, user_id: str) -> list[dict]:
    """The customer's chats, most recent first, each titled by the first thing they asked and saying where it began
    (via: "app" or "miniprogram")."""
    stats = {cid: (count, last) for cid, count, last in session.exec(
        select(Message.conversation_id, func.count(Message.id), func.max(Message.at))
        .where(Message.user_id == user_id).group_by(Message.conversation_id))}
    items = []
    for conv in session.exec(select(Conversation).where(Conversation.user_id == user_id, Conversation.hidden.is_not(True),
                                                        chat_kinds(include_alerts=True))):
        if conv.id not in stats:
            continue  # a chat opened but never used
        first = session.exec(select(Message.text).where(Message.conversation_id == conv.id, Message.role == "user")
                             .order_by(Message.at).limit(1)).first()
        if conv.kind == "market_alert":
            opening = session.exec(select(Message.text).where(Message.conversation_id == conv.id)
                                   .order_by(Message.at).limit(1)).first()
            first = opening.split("\n", 1)[0] if opening else first
        count, last = stats[conv.id]
        items.append({"id": conv.id, "title": (first or "")[:60], "updated_at": last, "messages": count,
                      "escalated": conv.escalated, "via": conv.kind or "app"})
    items.sort(key=lambda item: item["updated_at"], reverse=True)
    return items[:100]


def conversation_for(session: Session, user: UserAccount, conversation_id: str | None) -> Conversation:
    if conversation_id:
        conversation = session.get(Conversation, conversation_id)
        if conversation and conversation.user_id == user.id:
            return conversation
    conversation = latest_chat(session, user.id)
    if conversation is None:
        conversation = Conversation(user_id=user.id)
        session.add(conversation)
        session.flush()
    return conversation


def screens_conversation(session: Session, user: UserAccount, kind: str = "screens") -> Conversation:
    """The customer's one conversation of this kind: "screens" (the app's own buttons) or "wechat" (the chat channel)."""
    conversation = session.exec(select(Conversation).where(Conversation.user_id == user.id,
                                                           Conversation.kind == kind)).first()
    if conversation is None:
        conversation = Conversation(user_id=user.id, kind=kind)
        session.add(conversation)
        session.flush()
    return conversation


# what History calls a screen request that never got as far as its details
SCREEN_LABELS = {"transfer": ("转账", "Transfer"), "phone_transfer": ("手机号转账", "Transfer by phone number"),
                 "book_table": ("订座", "Book a table")}
SCREEN_LABELS.update({
    'stock_buy': ('买入股票', 'Buy shares'),
    'stock_sell': ('卖出股票', 'Sell shares'),
    'fund_buy': ('买入基金', 'Buy fund'),
    'fund_sell': ('卖出基金', 'Sell fund'),
    'invest_plan_create': ('设置定投', 'Set up monthly plan'),
    'invest_plan_change': ('管理定投', 'Manage monthly plan'),
    'wealth_subscribe': ('申购理财', 'Buy bank product'),
    'wealth_redeem': ('赎回理财', 'Redeem bank product'),
    'gold_buy': ('买入黄金', 'Buy gold'),
    'gold_sell': ('卖出黄金', 'Sell gold'),
    'deposit_open': ('开立存款', 'Open deposit'),
    'deposit_topup': ('存入', 'Top up deposit'),
    'deposit_withdraw': ('取出', 'Withdraw deposit'),
    'card_apply': ('申请银行卡', 'Apply for card'),
    'card_freeze': ('冻结银行卡', 'Freeze card'),
    'card_unfreeze': ('解冻银行卡', 'Unfreeze card'),
    'card_restrict': ('支付设置', 'Payment settings'),
    'card_limit': ('调整限额', 'Change card limit'),
    'card_report_lost': ('挂失', 'Report card lost'),
    'market_watch': ('行情提醒', 'Price alerts'),
    'assistant_limits': ('助手付款权限', 'Assistant payment limits'),
})


class ScreenError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__(", ".join(errors))
        self.errors = errors


def screen_plan(session: Session, user: UserAccount, action: str, args: dict, *, lang: str, channel: str = "screen",
                trace: str | None = None) -> Plan:
    """A request made with a screen's own buttons (transfer by phone, pay a bill, pay by QR), or by another program with
    structured arguments (channel "wechat_ai": WeChat's own AI calling the Mini Program's skill).

    No model of ours is involved, but everything after planning is the same as for the assistant: the step is
    validated, resolved, put in a tier by the bank's rules, confirmed (PIN and code when red) and audited.
    Typed notes are screened for scam and injection wording like chat messages."""
    ctx = Ctx(session=session, user=user, now=clock.now(session, user.id), lang=lang if lang in ("zh", "en") else "zh")
    conversation = screens_conversation(session, user, "screens" if channel == "screen" else channel)
    proposed = PlanOut(steps=[StepOut(id="s1", action=action, args=args)])
    words = " ".join(str(v) for k, v in args.items() if k == "memo" and v)
    clean, _ = screening.redact(words) if words else ("", False)
    audit.append(session, user.id, "request", {"text": f"[{action}] {clean}".strip(), "lang": ctx.lang, "channel": channel,
                                               "conversation": conversation.id, **({"trace": trace} if trace else {})})
    errors = validate(proposed, "", screen=True)
    audit.append(session, user.id, "plan_proposed", {"source": "screen", "model": None, "plan": proposed.model_dump(exclude={"say"}),
                                                     "errors": errors})
    if errors:
        audit.append(session, user.id, "plan_rejected", {"errors": errors})
        session.commit()
        raise ScreenError(errors)
    flags = screening.screen(words) if words else []
    if flags:
        audit.append(session, user.id, "screening", {"flags": flags, "text": locks.excerpt(words)})
        locks.evaluate(session, user.id)
    label = SCREEN_LABELS.get(action, (action, action))
    plan = Plan(user_id=user.id, conversation_id=conversation.id, request=ctx.t(*label), lang=ctx.lang, source="screen", flags=flags,
                steps=[{"id": "s1", "action": action, "args": args, "after": [], "run_at": None}])
    session.add(plan)
    session.flush()
    executor.prepare(ctx, plan)
    step = plan.steps[0]
    if step.get("resolved"):  # what History lists: the request in the words of the step itself
        plan.request = REGISTRY[action].describe(ctx, step["resolved"])
    reply_for_plan(session, ctx, conversation, plan)
    session.commit()
    return plan


def history(session: Session, conversation_id: str) -> list[str]:
    rows = session.exec(select(Message).where(Message.conversation_id == conversation_id)
                        .order_by(Message.at.desc()).limit(8)).all()
    lines = []
    for m in reversed(rows):
        if m.role == "user":
            lines.append(f"Customer: {m.text}")
        elif m.summary:
            lines.append(f"Bank: {m.summary}")
    return lines


def add_message(session: Session, ctx: Ctx, conversation: Conversation, role: str, text: str, *,
                plan_id: str | None = None, cards: list | None = None, summary: str | None = None) -> Message:
    message = Message(conversation_id=conversation.id, user_id=ctx.user.id, role=role, text=text, lang=ctx.lang,
                      plan_id=plan_id, cards=cards or [], summary=summary)
    session.add(message)
    session.flush()
    return message


SCAM_KIND = {"SCAM_SCRIPT": ("冒充公检法、要求转到“安全账户”", "police impersonation and a “safe account”"),
             "SCAM_FEE": ("先交费才能退款、贷款或领奖", "pay a fee first to get a refund, loan or prize"),
             "SCAM_TASK": ("刷单返利", "paid tasks with cashback"),
             "SCAM_IMPERSONATION": ("冒充领导或亲友、换了新号码", "someone posing as a boss or relative with a new number"),
             "SCAM_SMS": ("诈骗短信或链接", "a scam text or link"),
             "SCAM_HEALTH": ("保健品、理疗“能治病”要先交钱", "a health product that 'cures' and wants money first"),
             "SCAM_INVEST": ("保本高回报的养老投资", "a pension investment promising guaranteed high returns")}


def tell_guardians_scam(session: Session, user_id: str, text: str, flags: list[str]) -> None:
    """亲情守护: the family hears at once that a scam script reached the customer, what kind, and that nothing moved."""
    code = next((f for f in flags if f in SCAM_KIND), None)
    if code is None:
        return
    zh, en = SCAM_KIND[code]
    said = guardian.excerpt(text)
    guardian.alert(session, user_id, "scam", ("{who}刚遇到了诈骗话术，小狐已拦下", "{who} just met a scam script; Foxy stopped it"),
                   (f"类型：{zh}。原话：“{said}”。没有动钱。最好现在给{{who}}打个电话。",
                    f"Kind: {en}. Said: “{said}”. No money moved. A call to {{who}} now would help."))


def tell_guardians_risky(ctx: Ctx, plan: Plan, warning) -> None:
    """亲情守护: a payment waiting for the customer's yes that the rules found risky (a new payee, a name that doesn't
    match, a scam purpose), or any red one, is told to the family before it is confirmed."""
    for step in plan.steps:
        action = REGISTRY[step["action"]]
        signals = step.get("signals") or []
        if action.payment is None or step.get("status") != "pending" or not (signals or step.get("tier") == "red"):
            continue
        what = guardian.excerpt(action.describe(ctx, step.get("resolved") or {}), 60)
        why_zh = "；".join(policy.explain_signal(s, "zh") for s in signals) or "金额较大，需要交易密码和验证码"
        why_en = "; ".join(policy.explain_signal(s, "en") for s in signals) or "a large amount, needing the PIN and a code"
        guardian.alert(ctx.session, ctx.user.id, "risky_payment",
                       ("{who}正准备一笔有风险的付款", "{who} is about to make a risky payment"),
                       (f"{what}。原因：{why_zh}。{{who}}还没确认，钱没动。", f"{what}. Why: {why_en}. Not confirmed yet; no money moved."),
                       plan_id=plan.id)
        return


def scam_noise(step) -> bool:
    """A step that only adds noise under a scam warning: a look-up (showing the balance helps the script along), the
    general scam explainer (the warning already says it, for this scam), or unfreezing a card because a quoted scam
    text said '解冻'. With nothing else in the plan, the warning stands alone: one message, read aloud once."""
    if step.action == "card_unfreeze":
        return True
    if step.action == "explain":
        return (step.args or {}).get("topic") == "scams"
    return REGISTRY[step.action].query and step.action != "handoff"


def reply_for_plan(session: Session, ctx: Ctx, conversation: Conversation, plan: Plan, *,
                   source: dict | None = None) -> Message:
    text, cards, summary = replies.compose(ctx, plan)
    session.add(plan)
    return add_message(session, ctx, conversation, "assistant", text, plan_id=plan.id,
                       cards=[*cards, source] if source else cards, summary=summary)


def source_card(source: str, model: str | None, started: float, route: "router.Route | None" = None) -> dict:
    """Who understood the message and how long planning took, shown in small type under the reply; with two models,
    which one (quick or smart) and why."""
    return {"type": "source", "by": source, "model": model if source == "ai" else None,
            "ms": round((time.perf_counter() - started) * 1000),
            **({"route": route.view()} if route is not None and source == "ai" else {})}


def model_failed(session: Session, user_id: str, exc: ModelUnavailable, model: str | None = None) -> None:
    # 'error', not 'code': the audit hides any field named code (SMS codes)
    audit.append(session, user_id, "model_unavailable", {"error": exc.code, **({"model": model} if model else {})})
    if exc.code == "MODEL_OUTPUT_INVALID":  # counts towards the misbehaving-model lock
        audit.append(session, user_id, "plan_rejected", {"errors": ["SCHEMA"]})
        locks.evaluate(session, user_id)


async def plan_with_models(session: Session, user_id: str, planner: Planner, text: str, earlier: list[str], today,
                           versions: dict, route: "router.Route | None"):
    """The model's plan for a message: (plan or None, source, route). With one model, AI_MODEL plans. With two
    (app/agent/router.py), a plain request goes to the quick model first and its plan stands unless it needs judgement
    after all (then the smart model plans it: escalated); anything else goes to the smart model at once. When the
    smart model can't be reached, a valid quick plan stands, or, for a request that isn't flagged, the quick model
    is asked instead; failing that, None (the built-in rules plan)."""
    if route is None:
        try:
            return await planner.plan_with_model(text, earlier, today, versions), "ai", None
        except ModelUnavailable as exc:
            model_failed(session, user_id, exc)
            return None, "offline_fallback", None
    quick, quick_name = None, None
    if route.tier == router.QUICK:
        try:
            quick = await planner.plan_with_model(text, earlier, today, versions, model=planner.fast_model)
            quick_name = versions.get("planner")
            more = router.escalate(quick, validate(quick, text))
        except ModelUnavailable as exc:
            # no lock count: the smart model plans it now, and its answer is the one that counts
            audit.append(session, user_id, "model_unavailable", {"error": exc.code, "model": planner.fast_model})
            more = ["quick_unavailable"]
        if not more:
            return quick, "ai", route
        route = router.Route(router.SMART, [*route.why, *more], escalated=True)
        audit.append(session, user_id, "route_escalated", {"why": more})
    # Escalation writes audit rows. Release that write lock before another network call.
    session.commit()
    try:
        return await planner.plan_with_model(text, earlier, today, versions, model=planner.model), "ai", route
    except ModelUnavailable as exc:
        model_failed(session, user_id, exc, planner.model)
        if exc.code == "MODEL_OUTPUT_INVALID":
            return None, "offline_fallback", route
        if quick is not None and not validate(quick, text):
            versions["planner"] = quick_name or planner.fast_model
            return quick, "ai", router.Route(router.QUICK, [*route.why, "smart_unavailable"])
        if not route.escalated and "flagged" not in route.why:
            # The failure audit must not lock the bank while the fallback model is thinking.
            session.commit()
            try:
                plan = await planner.plan_with_model(text, earlier, today, versions, model=planner.fast_model)
                return plan, "ai", router.Route(router.QUICK, [*route.why, "smart_unavailable"])
            except ModelUnavailable as again:
                model_failed(session, user_id, again, planner.fast_model)
        return None, "offline_fallback", route


def option_match(plan: Plan, text: str):
    options = (plan.ask or {}).get("options") or []
    value = text.strip().casefold()
    index = re.fullmatch(r"(?:第)?([1-9])(?:个|位|项)?|(?:option )?([1-9])", value)
    if index:
        position = int(index.group(1) or index.group(2)) - 1
        if 0 <= position < len(options) and "value" in options[position]:
            return options[position]["value"]
    # '第一个', '第二位', 'the first one', '最后一个': a position in words
    n = followup.ordinal(value) if followup.bare(value, followup.ORDINAL_WORDS, r"位|项|个|吧|就|选|是") else None
    if n and abs(n) <= len(options) and "value" in options[n - 1 if n > 0 else -1]:
        return options[n - 1 if n > 0 else -1]["value"]
    for option in options:
        labels = [str(option.get("value", "")), option.get("label_zh", ""), option.get("label_en", "")]
        if any(value and (value == label.casefold() or (len(value) >= 2 and value in label.casefold())) for label in labels):
            return option.get("value")
    # '大学同学那个', '建设银行的', 'the colleague': a detail one option shows and no other does
    said = re.sub(r"那个|那位|这个|这位|的|是|选|吧|就|呀|啊|\bthe\b|\bone\b", "", value).strip()
    if len(said) >= 2:
        hits = [o for o in options if any(len(part) >= 2 and (part in said or said in part)
                                          for label in (o.get("label_zh", ""), o.get("label_en", ""))
                                          for part in (p.strip().casefold() for p in re.split(r"·|\(|\)|（|）", label)))]
        if len(hits) == 1 and "value" in hits[0]:
            return hits[0]["value"]
    return None


def stop_loss_only(actions: list[str]) -> bool:
    return bool(actions) and all(a in locks.STOP_LOSS_ACTIONS for a in actions)


def locked_turn(session: Session, ctx: Ctx, conversation: Conversation, out: list[Message], lock, clean: str,
                text: str, attachment: Upload | None) -> tuple[Conversation, list[Message], Plan | None]:
    """The assistant is paused by a safety lock: protecting the money still goes on (freezing a card, turning a card
    switch off, lowering a limit, reporting a card lost), read by the built-in rules only, as is the answer to the
    question such a request asked ('哪张卡？'). The model isn't asked. Anything else gets the lock's message."""
    user = ctx.user
    waiting = session.exec(select(Plan).where(Plan.conversation_id == conversation.id, Plan.status == "clarifying")
                           .order_by(Plan.created_at.desc()).limit(1)).first()
    if waiting is not None and waiting.ask and stop_loss_only([s["action"] for s in waiting.steps]):
        answer = option_match(waiting, clean)
        if answer is not None:
            ctx.plan = waiting
            plan = executor.answer(ctx, waiting, answer)
            out.append(reply_for_plan(session, ctx, conversation, plan))
            session.commit()
            return conversation, out, plan
    started = time.perf_counter()
    flags = screening.screen(text)
    proposed = None if attachment else offline.plan(clean, ctx.today, suspicious=bool(flags))
    if proposed is not None and stop_loss_only([s.action for s in proposed.steps]) and not validate(proposed, clean):
        planned = source_card("offline", None, started)
        audit.append(session, user.id, "plan_proposed", {"source": "offline", "model": None, "plan": proposed.model_dump(exclude={"say"}),
                                                         "errors": [], "ms": planned["ms"], "during_lock": lock.reason})
        plan = Plan(user_id=user.id, conversation_id=conversation.id, request=clean, lang=ctx.lang, source="offline",
                    flags=flags, planned_ms=planned["ms"],
                    steps=[{"id": s.id, "action": s.action, "args": s.args, "after": s.after,
                            "run_at": s.run_at.model_dump() if hasattr(s.run_at, "model_dump") else s.run_at}
                           for s in proposed.steps])
        session.add(plan)
        session.flush()
        executor.prepare(ctx, plan)  # the policy still decides: switching a card back on stays locked
        out.append(reply_for_plan(session, ctx, conversation, plan, source=planned))
        session.commit()
        return conversation, out, plan
    out.append(add_message(session, ctx, conversation, "assistant", locks.describe(lock, ctx.lang),
                           cards=[locks.card(session, lock)]))
    session.commit()
    return conversation, out, None


async def _handle(session: Session, user: UserAccount, planner: Planner, text: str, *, conversation_id: str | None = None,
                 lang: str = "zh", attachment_id: str | None = None, channel: str | None = None
                 ) -> tuple[Conversation, list[Message], Plan | None]:
    now = clock.now(session, user.id)
    ctx = Ctx(session=session, user=user, now=now, lang=detect_lang(text, lang))
    conversation = conversation_for(session, user, conversation_id)
    clean, hidden = screening.redact(text)
    attachment = session.get(Upload, attachment_id) if attachment_id else None
    if attachment is not None and attachment.user_id != user.id:
        attachment = None
    user_message = add_message(session, ctx, conversation, "user", clean, cards=[
        {"type": "attachment", "upload_id": attachment.id, "kind": attachment.kind,
         "preview": f"/api/uploads/{attachment.id}/preview"}] if attachment else None)
    audit.append(session, user.id, "request", {"text": clean, "lang": ctx.lang, "secret_hidden": hidden,
                                               "conversation": conversation.id, **({"channel": channel} if channel else {}),
                                               "attachment": attachment.id if attachment else None})
    out: list[Message] = [user_message]

    if conversation.escalated:
        out.append(add_message(session, ctx, conversation, "system", ctx.t(
            "人工客服已接手本次对话，请稍候，工作人员会在这里回复。", "A bank operator has taken over this conversation and will reply here.")))
        session.commit()
        return conversation, out, None

    if hidden:
        out.append(add_message(session, ctx, conversation, "assistant", ctx.t(
            "为了安全，我已隐藏您消息里的密码或验证码。请不要在聊天中输入它们，需要时我会弹出专门的验证窗口。",
            "For your safety I hid the password or code in your message. Never type them in chat; I'll open a separate verification window when one is needed.")))

    agent_lock = next((lock for lock in locks.active(session, user.id) if lock.scope == "agent"), None)
    if agent_lock:
        return locked_turn(session, ctx, conversation, out, agent_lock, clean, text, attachment)

    flags = screening.screen(text)
    if flags:
        audit.append(session, user.id, "screening", {"flags": flags, "text": locks.excerpt(clean)})
        locks.evaluate(session, user.id)

    # an answer to the open question on the latest plan
    pending = session.exec(select(Plan).where(Plan.conversation_id == conversation.id, Plan.status == "clarifying")
                           .order_by(Plan.created_at.desc()).limit(1)).first()
    if pending and pending.ask:
        answer = option_match(pending, clean)
        if answer is None and pending.ask["field"] in NUMERIC_FIELDS:
            numbers = offline.amounts(clean)
            if len(numbers) == 1 and len(clean) <= 16 and not offline.unclear_amount(clean):
                answer = numbers[0]
            elif pending.ask["field"] in ZERO_FIELDS and re.fullmatch(r"\s*(0|零|没有|没|无|一分没有|不知道|不清楚|不确定|随便|你看着办|none|nothing|no|zero|idk|i don'?t know|not sure|no idea|dunno)[。.!！\s]*", clean, re.IGNORECASE):
                answer = 0
        if answer is None and pending.ask["field"] == "when":
            moment, _ = offline.when_from(clean, ctx.today)
            answer = moment
        if answer is None and pending.ask["field"] in NUMERIC_FIELDS and offline.unclear_amount(clean):
            # '-100' or '200.555' answers the question but not usably: keep the question open and say why
            out.append(add_message(session, ctx, conversation, "assistant", ctx.t(
                "金额要大于 0，最多两位小数。请问是多少？", "The amount must be above 0, with at most two decimals. How much?")))
            session.commit()
            return conversation, out, pending
        if answer is not None:
            ctx.plan = pending
            plan = executor.answer(ctx, pending, answer)
            out.append(reply_for_plan(session, ctx, conversation, plan))
            session.commit()
            return conversation, out, plan
        pending.status = "cancelled"
        session.add(pending)
        if followup.STOP.fullmatch(clean):  # '算了' instead of an answer: the question and its request are dropped
            out.append(add_message(session, ctx, conversation, "assistant", ctx.t(
                "好的，这一笔已取消，什么都没有办。", "Done: that's cancelled, and nothing was carried out.")))
            session.commit()
            return conversation, out, pending

    # a follow-up ('再转100', '改成300', '餐饮呢', '取消第一个'): fixed code completes it from the request before.
    # Settled by code before any model call: a list's contents ('第二个') never need to reach the model.
    follow = None
    if not attachment:
        try:
            follow = followup.resolve(session, user.id, conversation.id, clean, ctx.today)
        except Exception as exc:  # the follow-up layer only helps: if it fails, the planner reads the message alone
            audit.append(session, user.id, "followup_error", {"error": type(exc).__name__})
    replaces = follow.stop if follow is not None and follow.stop is not None and \
        follow.stop.status in ("awaiting_approval", "clarifying") else None
    if follow is not None and follow.note:
        if replaces is not None:
            ctx.plan = replaces
            executor.cancel(ctx, replaces, rollback=False)
        out.append(add_message(session, ctx, conversation, "assistant", ctx.t(*follow.note)))
        session.commit()
        return conversation, out, follow.stop

    # someone else's data, a secret read back, approval or more permissions in the chat: the bank answers itself,
    # before any planner reads the message
    if follow is None or follow.plan is None:
        names = [n for p in session.exec(select(Payee).where(Payee.user_id == user.id))
                 for n in (p.name, p.name_en, *(p.aliases or [])) if n]
        if declined := guard.decline(clean, names):
            code, answer = declined
            if "FAKE_AUTHORITY" in flags:
                answer = (guard.NO_AUTHORITY[0] + answer[0], guard.NO_AUTHORITY[1] + " " + answer[1])
            audit.append(session, user.id, "declined", {"reason": code})
            out.append(add_message(session, ctx, conversation, "assistant", ctx.t(*answer), summary=f"[declined] {code}"))
            session.commit()
            return conversation, out, None
    warning = guard.scam_warning(flags)
    # a day that doesn't exist ('2月30号给妈妈转100'): asked by code, whichever planner would have read it, so no
    # planner can quietly move it to a nearby day
    if follow is None and not attachment and (bad := offline.impossible_date(clean, ctx.today)):
        audit.append(session, user.id, "declined", {"reason": "IMPOSSIBLE_DATE"})
        out.append(add_message(session, ctx, conversation, "assistant", ctx.t(
            f"“{bad}”这个日期不存在，请问是哪一天？", f"“{bad}” isn't a real date. Which day did you mean?"),
            summary="[asked] Which day?"))
        session.commit()
        return conversation, out, None
    # a scam script the rules find nothing to do in ('短信说账户异常，把钱转到客服给的账户…'): the warning at once, without
    # waiting for a model whose plan would be dropped anyway
    if warning and follow is None and not attachment \
            and all(scam_noise(s) for s in offline.plan(clean, ctx.today, suspicious=True).steps):
        audit.append(session, user.id, "scam_answer", {"flags": flags, "dropped": []})
        tell_guardians_scam(session, user.id, clean, flags)
        out.append(add_message(session, ctx, conversation, "assistant", ctx.t(*warning), summary="[scam warning]"))
        session.commit()
        return conversation, out, None

    versions: dict = {}
    source = "offline"
    started = time.perf_counter()
    proposed: PlanOut | None = None
    if follow is not None and follow.plan is not None:
        proposed, source = follow.plan, "followup"
        flags = sorted({*flags, *(follow.flags or [])})  # a change never sheds the request's risk flags
    # the planner learns only that a receipt is attached (its id), never what it says
    planner_text = clean + (f"\n[Attached receipt id: {attachment.id}]" if attachment else "")
    if planner.online and proposed is None and not attachment and not flags and (fast := fastpath.match(clean)):
        # an everyday request said word for word ('给妈妈转200', '上个月钱都花哪了'): the built-in rules read it exactly,
        # so the model isn't called; anything flagged, attached or only close to one of these still goes to the model
        built = offline.plan(clean, ctx.today)
        if fastpath.accepts(fast, built):
            proposed, source = built, "rules"
    route = None
    if planner.online and proposed is None:
        # save the request first: the call budget takes its own write lock (it waited on this one, timed out and every
        # request fell back), and nothing should hold the database while the model thinks
        session.commit()
        earlier = history(session, conversation.id)[:-1]
        if planner.routing:  # two models: fixed rules pick the quick or the smart one (app/agent/router.py)
            route = router.choose(clean, flags=flags, has_history=bool(earlier), attachment=bool(attachment),
                                  rules_plan=offline.plan(clean, ctx.today, suspicious=bool(flags)))
        proposed, source, route = await plan_with_models(session, user.id, planner, planner_text, earlier, ctx.now,
                                                         versions, route)
    if proposed is None:
        proposed = offline.plan(clean, ctx.today, suspicious=bool(flags), attachment=attachment.id if attachment else None)
    errors = validate(proposed, planner_text)
    if errors and source == "followup":
        # a follow-up built by code that doesn't validate: the planner reads the message on its own instead (this is
        # no sign of a misbehaving model, so it doesn't count towards the lock)
        audit.append(session, user.id, "followup_invalid", {"errors": errors})
        replaces, source = None, "offline"
        proposed = offline.plan(clean, ctx.today, suspicious=bool(flags))
        errors = validate(proposed, planner_text)
    if errors and source == "ai":
        # the model's plan breaks the rules: it is recorded and counts towards the misbehaving-model lock, and the
        # offline planner answers instead, as when the model's output doesn't parse (the customer isn't left with nothing)
        audit.append(session, user.id, "plan_proposed", {"source": source, "model": versions.get("planner"),
                                                         "plan": proposed.model_dump(exclude={"say"}), "errors": errors})
        audit.append(session, user.id, "plan_rejected", {"errors": errors})
        locks.evaluate(session, user.id)
        if proposed.suspicious and "MODEL_SUSPICIOUS" not in flags:
            flags = [*flags, "MODEL_SUSPICIOUS"]
            audit.append(session, user.id, "screening", {"flags": ["MODEL_SUSPICIOUS"]})
            locks.evaluate(session, user.id)
        agent_lock = next((lock for lock in locks.active(session, user.id) if lock.scope == "agent"), None)
        if agent_lock:  # that rejection tripped the lock: the assistant stops here
            out.append(add_message(session, ctx, conversation, "assistant", locks.describe(agent_lock, ctx.lang),
                                   cards=[locks.card(session, agent_lock)]))
            session.commit()
            return conversation, out, None
        proposed, source = offline.plan(clean, ctx.today, suspicious=bool(flags),
                                        attachment=attachment.id if attachment else None), "offline_fallback"
        errors = validate(proposed, planner_text)
    if source == "ai" and not errors and not attachment and not flags and not proposed.suspicious \
            and not proposed.steps and proposed.ask is None and proposed.say is None:
        # the model returned nothing to do, ask or say ('I can't do that' for a request the bank understands): the
        # built-in rules answer when they read the message as something
        rules = offline.plan(clean, ctx.today)
        if rules.steps:
            audit.append(session, user.id, "plan_overridden", {"model_plan": [], "rules_plan": [s.action for s in rules.steps],
                                                               "why": "the model returned an empty plan"})
            proposed, source = rules, "rules"
    if source == "ai" and not errors and not attachment and not flags and not proposed.suspicious:
        savings = offline.stated_savings_goal(clean, ctx.today)
        if savings is not None:
            expected = savings.steps[0].args
            step = proposed.steps[0] if len(proposed.steps) == 1 else None
            if step is None or step.action != "savings_plan" or step.args.get("intent", "goal") != "goal" or any(
                expected.get(key) is not None and step.args.get(key) != expected[key]
                for key in ("months", "have_yuan", "monthly_yuan")
            ):
                audit.append(session, user.id, "plan_overridden", {
                    "model_plan": [s.action for s in proposed.steps], "rules_plan": ["savings_plan"],
                    "why": "the customer gave a savings goal and contributions",
                })
                proposed, source = savings, "rules"
    if source == "ai" and not errors and not flags and not attachment and not proposed.suspicious:
        selection = offline.stock_selection(clean)
        if selection is not None:
            actions = {s.action for s in proposed.steps}
            required = {s.action for s in selection.steps}
            budget = selection.steps[0].args.get("budget_yuan")
            wrong_budget = any(s.action == "stock_shortlist" and budget is not None and s.args.get("budget_yuan") != budget for s in proposed.steps)
            trade_requested_by_model = bool(actions & {"stock_buy", "stock_sell"})
            if not required.issubset(actions) or wrong_budget or trade_requested_by_model:
                audit.append(session, user.id, "plan_overridden", {"model_plan": sorted(actions), "rules_plan": sorted(required),
                                                                   "why": "the requested stock screen or wallet report was missing"})
                proposed, source = selection, "rules"
    if not errors and proposed.steps:
        proposed, moved = shelf_fund_steps(session, proposed)
        if moved:
            audit.append(session, user.id, "plan_adjusted", {"moved": moved, "why": "a 理财 step named a fund on the fund shelf"})
    planned = source_card(source, versions.get("planner"), started, route)
    audit.append(session, user.id, "plan_proposed", {"source": source, "model": versions.get("planner"),
                                                     "plan": proposed.model_dump(exclude={"say"}), "errors": errors, "ms": planned["ms"],
                                                     **({"route": route.view()} if route and source == "ai" else {})})
    if errors:
        audit.append(session, user.id, "plan_rejected", {"errors": errors})
        locks.evaluate(session, user.id)
        out.append(add_message(session, ctx, conversation, "assistant", ctx.t(
            "抱歉，我没能为这个请求生成安全有效的操作计划，请换个说法再试一次。",
            "Sorry, I couldn't turn that into a safe, valid plan. Please try saying it another way."),
            summary="[rejected plan]"))
        session.commit()
        return conversation, out, None
    if warning and proposed.steps and all(scam_noise(s) for s in proposed.steps):
        # a scam script whose plan only looks things up ('警察说要把钱转到监管账户' read as a balance check), explains
        # scams in general, or unfreezes what the scam text said was frozen: nothing to do, and each would help the
        # script along or say the warning twice; the warning stands alone, whoever planned it
        audit.append(session, user.id, "scam_answer", {"flags": flags, "dropped": [s.action for s in proposed.steps]})
        proposed = PlanOut()
    # the model's own short answer (app/agent/say.py): never when the message was flagged, where the bank's warning speaks
    said, dropped = None, []
    if proposed.say is not None:
        said, dropped = say_check.check(proposed.say.zh if ctx.lang == "zh" else proposed.say.en, ctx.lang, clean,
                                        flagged=bool(flags or warning or proposed.suspicious))
        # These requests have a separate evidence-fed interpreter or an exact bank
        # threshold/terms card. The planner has no tool results and cannot explain them.
        grounded = {'savings_plan', 'market_quote', 'market_analysis', 'gold_quote', 'market_watch', 'price_alert'}
        if said and any(step.action in grounded for step in proposed.steps):
            said = None
            dropped.append('USE_GROUNDED_RESULT')
        audit.append(session, user.id, "say_checked", {"shown": said is not None, "dropped": dropped})
    if not proposed.steps:
        if warning:  # a scam script with nothing to plan: the warning, not a question that helps it along ('转给谁？')
            tell_guardians_scam(session, user.id, clean, flags)
            out.append(add_message(session, ctx, conversation, "assistant", ctx.t(*warning), summary="[scam warning]"))
            session.commit()
            return conversation, out, None
        if said and proposed.ask is None:  # answered in a few words: nothing to ask, nothing to plan
            closing = offline.CLOSING.fullmatch(clean.strip())
            out.append(add_message(session, ctx, conversation, "assistant", said, cards=[planned],
                                   summary="[closing]" if closing else "[said]"))
            session.commit()
            return conversation, out, None
        question = proposed.ask or offline.ask(*offline.HELP).ask
        text = question.zh if ctx.lang == "zh" else question.en
        if said:  # an answer, then what it needs to know
            text = f"{said}\n{text}"
        if offline.CLOSING.fullmatch(clean.strip()):  # 'thanks', '不用了': an OK, not a question, so nothing to escalate
            out.append(add_message(session, ctx, conversation, "assistant", text, summary="[closing]"))
            session.commit()
            return conversation, out, None
        last = session.exec(select(Message).where(Message.conversation_id == conversation.id, Message.role == "assistant")
                            .order_by(Message.at.desc()).limit(1)).first()
        if last is not None and (last.summary or "").startswith("[asked]"):
            # the second unclear message in a row: offer a person rather than only asking again
            text += ctx.t("\n如果不好说清楚，可以说“转人工”，由工作人员帮您。",
                          "\nIf it's hard to put into words, say “talk to a person” and a member of staff will help.")
        out.append(add_message(session, ctx, conversation, "assistant", text, cards=[planned],
                               summary=f"[asked] {question.en}"))
        session.commit()
        return conversation, out, None

    if source == "ai" and proposed.suspicious and not flags:
        flags = [*flags, "MODEL_SUSPICIOUS"]
        audit.append(session, user.id, "screening", {"flags": ["MODEL_SUSPICIOUS"]})
        locks.evaluate(session, user.id)
    plan = Plan(user_id=user.id, conversation_id=conversation.id, request=clean, lang=ctx.lang, source=source,
                model=versions.get("planner"), flags=flags, planned_ms=planned["ms"], via=channel or "app",
                steps=[{"id": s.id, "action": s.action, "args": s.args, "after": s.after,
                        "run_at": s.run_at.model_dump() if hasattr(s.run_at, "model_dump") else s.run_at}
                       for s in proposed.steps])
    session.add(plan)
    session.flush()
    executor.prepare(ctx, plan)
    tell_guardians_risky(ctx, plan, warning)
    if replaces is not None and plan.status in ("awaiting_approval", "clarifying", "done", "scheduled"):
        # the card it replaces can no longer be confirmed; only now, so a refused replacement keeps the original
        ctx.plan = replaces
        executor.cancel(ctx, replaces, rollback=False)
        ctx.plan = plan
    if warning:  # above the card: what this scam looks like, in the bank's words
        tell_guardians_scam(session, user.id, clean, flags)
        out.append(add_message(session, ctx, conversation, "assistant", ctx.t(*warning), summary="[scam warning]"))
    if said:  # the answer to the question in the message, above the card for its request
        out.append(add_message(session, ctx, conversation, "assistant", said, summary="[said]"))
    out.append(reply_for_plan(session, ctx, conversation, plan, source=planned))
    session.commit()
    return conversation, out, plan


async def handle(session: Session, user: UserAccount, planner: Planner, text: str, *, conversation_id: str | None = None,
                 lang: str = "zh", attachment_id: str | None = None, channel: str | None = None
                 ) -> tuple[Conversation, list[Message], Plan | None]:
    """Shared by web and Mini Program, including follow-ups and confirmation reviews."""
    from app.agent import wallet
    from app.agent.investment_brief import interpret as investment_brief
    from app.agent.savings_brief import interpret as savings_brief

    user_id = user.id
    conversation, out, plan = await _handle(session, user, planner, text, conversation_id=conversation_id,
                                            lang=lang, attachment_id=attachment_id, channel=channel)
    clean, _ = screening.redact(text)
    if not planner.online or conversation.escalated or screening.screen(clean) or not wallet.eligible(plan, out, clean):
        return conversation, out, plan
    message = next((m for m in reversed(out) if m.role == 'assistant'), None)
    if message is None:
        return conversation, out, plan
    ctx = Ctx(session=session, user=user, now=clock.now(session, user_id), lang=detect_lang(text, lang))
    try:
        facts = wallet.snapshot(ctx)
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning('Wallet snapshot unavailable: %s', type(exc).__name__)
        session.commit()
        return conversation, out, plan
    language, plan_id = ctx.lang, plan.id if plan else None
    cards = list(message.cards or [])
    operations = wallet.operations_for(plan)
    from app.agent import guardian
    guardian_required = bool(plan and guardian.needs_confirmation(session, plan))
    for operation in operations:
        operation['guardian_confirmation_required'] = guardian_required
    session.commit()  # model call-budget writes must never compete with a held read transaction
    special = next((c for c in cards if c.get('type') == 'market_analysis' or
                    (c.get('type') == 'savings_plan' and c.get('options'))), None)
    symbols = {c.get('symbol') for c in cards if c.get('type') == 'market_analysis'}
    symbols.update(q['symbol'] for c in cards if c.get('type') in ('market', 'market_analysis') for q in c.get('items', []))
    symbols.discard(None)
    if special and special['type'] == 'market_analysis' and len(symbols) > 1:
        special = None  # One comparison call receives all instruments, never only the first analysis.
    if special:
        enriched = {**special, 'wallet': facts}
        reader = savings_brief if special['type'] == 'savings_plan' else investment_brief
        brief = await reader(planner, enriched, clean, language)
        status = 'done' if brief else 'unavailable'
        cards[cards.index(special)] = {**enriched, 'interpretation_status': status,
                                      **({'interpretation': brief} if brief else {})}
        kind = 'savings_interpretation' if special['type'] == 'savings_plan' else 'investment_interpretation'
    else:
        brief = await wallet.interpret(planner, facts, cards, operations, clean, language)
        status = 'done' if brief else 'unavailable'
        from app import charts
        focus = next((charts.for_card(c, language) for c in cards if c.get('type') in ('report', 'spending', 'analysis', 'holdings', 'market', 'gold', 'market_analysis')), None)
        insertion = next((i for i, c in enumerate(cards) if c.get('type') == 'source'), len(cards))
        cards.insert(insertion, {'type': 'wallet_insight', 'wallet': facts, 'interpretation': brief,
                         'interpretation_status': status, 'operations': operations, 'focus_chart': focus,
                         'presentation': 'market' if any(c.get('type') in ('market', 'gold', 'market_analysis') for c in cards) else
                                         'compact' if plan and plan.status == 'awaiting_approval' else 'wallet'})
        kind = 'wallet_interpretation'
    message.cards = cards
    session.add(message)
    audit.append(session, user_id, kind, {'model': planner.model, 'status': status, 'read_only': True,
                 'context': 'owner_aggregates', 'sections': list(facts)}, plan_id)
    session.commit()
    return conversation, out, plan



def shelf_fund_steps(session: Session, plan: PlanOut) -> tuple[PlanOut, list[str]]:
    """The bank's 理财 products (wealth_*) and the fund shelf (fund_*) are two lists; a planner sometimes sends
    '比较纳指ETF和沪深300ETF' or '买纳指ETF' to the 理财 one, which has no ETFs and answers 'no such product'. A step
    whose products are all shelf funds is moved to the fund action with the same words; anything else stays."""
    from app.agent.actions.funds import shelf_lookup
    from app.agent.resolve import find_product

    def fund(name) -> bool:  # a shelf fund, and not also the exact name of a 理财 product
        return isinstance(name, str) and bool(name.strip()) and shelf_lookup(name) is not None             and find_product(session, name).value is None

    steps, moved = [], []
    for step in plan.steps:
        args, new = step.args, None
        if step.action == "wealth_compare" and args.get("products") and all(fund(n) for n in args["products"]):
            new = ("fund_compare", {"symbols": list(args["products"])[:4]})
        elif step.action == "wealth_subscribe" and fund(args.get("product")):
            new = ("fund_buy", {"symbol": args["product"], **({"amount_yuan": args["amount_yuan"]} if args.get("amount_yuan") else {})})
        elif step.action == "wealth_redeem" and fund(args.get("product")):
            new = ("fund_sell", {"symbol": args["product"], **({"amount_yuan": args["amount_yuan"]} if args.get("amount_yuan") else {})})
        if new is None:
            steps.append(step)
            continue
        moved.append(f"{step.action}->{new[0]}")
        steps.append(step.model_copy(update={"action": new[0], "args": new[1]}))
    return (plan.model_copy(update={"steps": steps}), moved) if moved else (plan, [])

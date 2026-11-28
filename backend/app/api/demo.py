"""Demo tools for the customer's own simulated bank: move the clock forward, or start over."""

from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlmodel import Session

from app import clock
from app.agent import audit, scheduler
from app.api.security import problem, require_user
from app.bank import transfers
from app.bank.seed import remind_now, reset_customer, seed_customer, start_level
from app.models import DemoFault, Transfer, UserAccount

router = APIRouter(prefix="/api/demo", dependencies=[Depends(require_user)])


class AdvanceIn(BaseModel):
    days: int = Field(default=0, ge=0, le=60)
    hours: int = Field(default=0, ge=0, le=48)
    # or straight to a moment (a waiting plan's run time): the clock lands a minute after it, never moves back
    to: str | None = Field(default=None, max_length=40)
    lang: str = Field(default="zh", pattern="^(zh|en)$")


MAX_JUMP_SECONDS = 400 * 86400  # a birthday plan can wait most of a year


def enabled(request: Request, user_id: str | None = None):
    if not request.app.state.runtime.settings.demo_tools_enabled:
        raise problem(403, "Demo tools are turned off.", "演示工具已关闭。")
    if user_id is not None:
        with Session(request.app.state.runtime.engine) as session:
            user = session.get(UserAccount, user_id)
        if user is None or not user.demo:
            # the 24-hour limits, the held transfers and the safety lock count only if the clock and the bank can't be
            # moved or reset: on a registered account they can't
            raise problem(403, "Demo tools are only for demo accounts.", "演示工具只能在演示账户里使用。", "DEMO_ONLY")


@router.get("/clock")
async def demo_clock(request: Request, user_id: str = Depends(require_user)):
    with Session(request.app.state.runtime.engine) as session:
        return {"now": clock.iso(clock.now(session, user_id)), "offset_seconds": clock.offset(session, user_id)}


@router.post("/advance")
async def advance(request: Request, body: AdvanceIn, user_id: str = Depends(require_user)):
    enabled(request, user_id)
    seconds = body.days * 86400 + body.hours * 3600
    with Session(request.app.state.runtime.engine) as session:
        if body.to:
            try:
                target = clock.parse(body.to)
            except ValueError:
                raise problem(422, "Not a date and time.", "不是有效的日期时间。") from None
            seconds = min(max(int((target - clock.now(session, user_id)).total_seconds()) + 60, 0), MAX_JUMP_SECONDS)
        clock.advance(session, user_id, seconds)
        audit.append(session, user_id, "demo_clock", {"advanced_seconds": seconds})
        session.commit()
        user = session.get(UserAccount, user_id)
        scheduler.tick(session, user, body.lang)
        return {"now": clock.iso(clock.now(session, user_id)), "offset_seconds": clock.offset(session, user_id)}


class TransferStepIn(BaseModel):
    outcome: Literal["next", "return"] = "next"
    reason: Literal["NAME_MISMATCH", "ACCOUNT_FROZEN", "BANK_REJECTED"] = "NAME_MISMATCH"
    lang: str = Field(default="zh", pattern="^(zh|en)$")


@router.post("/transfers/{transfer_id}")
async def transfer_step(request: Request, transfer_id: str, body: TransferStepIn, user_id: str = Depends(require_user)):
    """Stage control for a demo: clear a waiting transfer now, or make the payee's bank return it."""
    enabled(request, user_id)
    with Session(request.app.state.runtime.engine) as session:
        row = session.get(Transfer, transfer_id)
        if row is None or row.user_id != user_id:
            raise problem(404, "No such transfer.", "没有这笔转账。")
        now = clock.now(session, user_id)
        if not transfers.advance(session, row, now, force=True, reason=body.reason if body.outcome == "return" else None):
            raise problem(409, "This transfer has already finished.", "这笔转账已经处理完毕。")
        audit.append(session, user_id, "demo_transfer", {"transfer": row.id, "outcome": body.outcome})
        session.commit()
        return transfers.view(row, body.lang, now)


class FaultIn(BaseModel):
    kind: Literal["lost_request", "lost_answer", "none"]


@router.post("/fault")
async def fault(request: Request, body: FaultIn, user_id: str = Depends(require_user)):
    """Stage control for a demo of error recovery: the next transfer from the assistant times out, either before the
    bank gets it (lost_request) or after the bank has made it (lost_answer). 'none' disarms it."""
    enabled(request, user_id)
    with Session(request.app.state.runtime.engine) as session:
        current = session.get(DemoFault, user_id)
        if current is not None:
            session.delete(current)
            session.flush()
        if body.kind != "none":
            session.add(DemoFault(user_id=user_id, kind=body.kind))
        audit.append(session, user_id, "demo_fault", {"kind": body.kind})
        session.commit()
        return {"armed": None if body.kind == "none" else body.kind}


@router.get("/fault")
async def fault_status(request: Request, user_id: str = Depends(require_user)):
    with Session(request.app.state.runtime.engine) as session:
        current = session.get(DemoFault, user_id)
        return {"armed": current.kind if current else None}


@router.post("/reset")
async def reset(request: Request, user_id: str = Depends(require_user)):
    enabled(request, user_id)
    with Session(request.app.state.runtime.engine) as session:
        user = session.get(UserAccount, user_id)
        reset_customer(session, user_id)
        session.flush()
        seed_customer(session, user, clock.now(session, user_id),
                      start_level(user, request.app.state.runtime.settings.demo_risk_level))
        audit.append(session, user_id, "demo_reset", {})
        remind_now(session, user, clock.now(session, user_id))
        session.commit()
        return {"ok": True, "now": clock.iso(clock.now(session, user_id))}


# --- 亲情守护 on stage: set the family up in one tap, and play the parent's side of three scenarios ---

DEMO_FAMILY = "dev-demo-family"  # the openid of the simulated son's phone ('dev-': WeChat never vouched for it)
SCENARIOS = {"small": ("给王芳转200", "Send Wang Fang 200"), "large": ("给王芳转5000", "Send Wang Fang 5000")}
SHOP = "康寿堂保健品"  # the many-payments scenario: the kind of shop that targets older customers
SHOP_FEN, SHOP_TIMES = 68_000, 5
MANY_TIMES = 10  # ③: the ¥200 transfer this many times over


class LangIn(BaseModel):
    lang: Literal["zh", "en"] = "zh"


class ScenarioIn(BaseModel):
    kind: Literal["small", "large", "many"]
    conversation_id: str | None = Field(default=None, max_length=64)
    lang: Literal["zh", "en"] = "zh"


def fresh_day(session: Session, user_id: str) -> int:
    """Before the scenarios, a day with none of the demo's own payments in it: when the last 24 hours already hold a
    transfer out or the shop's card payments (an earlier run), the demo clock moves to 09:00 the next morning, or to
    24 hours after the last such payment if that is later. Otherwise the day's ¥1,000 total (the brief's rule) would put
    ① at red and the day's check would tell the son before ③ is pressed. Returns the seconds moved (0 if none)."""
    from datetime import datetime, timedelta

    from sqlmodel import select

    from app.agent import executor
    from app.agent.core import Ctx
    from app.bank import analysis
    from app.models import GuardianAlert, GuardianRequest, Plan, now_iso

    now = clock.now(session, user_id)
    # a payment of the last run still waiting for the old son is closed quietly first: moving the clock would
    # otherwise time it out and tell the parent 「家人 30 分钟内没有确认」, which no family did
    user = session.get(UserAccount, user_id)
    for request in session.exec(select(GuardianRequest).where(GuardianRequest.user_id == user_id,
                                                              GuardianRequest.status == "pending")).all():
        request.status, request.decided_at = "cancelled", now_iso()
        session.add(request)
        for a in session.exec(select(GuardianAlert).where(GuardianAlert.request_id == request.id)):
            a.handled, a.handled_at = "cancelled", request.decided_at
            session.add(a)
        plan = session.get(Plan, request.plan_id)
        if plan is not None and plan.status == "awaiting_guardian":
            executor.cancel(Ctx(session=session, user=user, now=now, lang=plan.lang, plan=plan), plan, rollback=False)
        audit.append(session, user_id, "demo_reset", {"closed_request": request.id})
    since = now - timedelta(hours=24)
    earlier = [clock.parse(t.at) for t in analysis.txns_between(session, user_id, since.date(), now.date() + timedelta(days=1))
               if t.amount_fen < 0 and (t.kind == "transfer_out" or t.counterparty == SHOP) and clock.parse(t.at) > since]
    if not earlier:
        return 0
    target = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), now.tzinfo).replace(hour=9)
    target = max(target, max(earlier) + timedelta(hours=24, minutes=1))
    seconds = int((target - now).total_seconds())
    clock.advance(session, user_id, seconds)
    audit.append(session, user_id, "demo_clock", {"advanced_seconds": seconds, "why": "guardian_prepare"})
    return seconds


STAGE_FEN = 2_000_000  # before the scenarios the current account holds at least ¥20,000: ② and ③ need ¥7,000 a run


def topped_up(session: Session, user_id: str) -> int:
    """Runs of the scenarios spend the current account down (28 November: ② failed with 余额 ¥840.35). Before the next
    run it is brought back to STAGE_FEN: from the savings account, an ordinary internal move through the ledger, and
    only what savings can't cover as a deposit marked 演示资金 (demo accounts only; audited). Returns fen added."""
    from sqlmodel import select

    from app.bank import ledger
    from app.models import BankAccount

    current = ledger.checking(session, user_id)
    need = STAGE_FEN - current.balance_fen
    if need <= 0:
        return 0
    when = clock.now(session, user_id)
    savings = session.exec(select(BankAccount).where(BankAccount.user_id == user_id, BankAccount.kind == "savings")).first()
    from_savings = min(need, savings.balance_fen) if savings else 0
    if from_savings > 0:
        ledger.move(session, savings, current, from_savings, when=when, memo="演示前补足活期")
    if need - from_savings > 0:
        ledger.credit(session, current, need - from_savings, when=when, kind="internal", counterparty="演示资金",
                      memo="演示前补足活期", category="internal")
    audit.append(session, user_id, "demo_topup", {"fen": need, "from_savings": from_savings})
    return need


@router.post("/guardian/prepare")
async def guardian_prepare(request: Request, body: LangIn, user_id: str = Depends(require_user)):
    """A demo account's son is linked and given both permissions (bills, confirming large payments) in one tap, as the
    customer would with a code and their PIN on 微信助手. Demo accounts only; audited. The token is for the simulated
    family phone in this browser tab."""
    import secrets

    from app.agent import guardian, verify
    from app.models import Guardian, now_iso

    enabled(request, user_id)
    with Session(request.app.state.runtime.engine) as session:
        moved = fresh_day(session, user_id)
        added = topped_up(session, user_id)
        for old in guardian.active(session, user_id):
            if old.openid == DEMO_FAMILY:
                old.revoked_at = now_iso()
                session.add(old)
        token = secrets.token_urlsafe(32)
        row = Guardian(user_id=user_id, label="儿子", ward_label="妈妈", openid=DEMO_FAMILY, token_hash=verify.digest(token))
        session.add(row)
        session.flush()
        audit.append(session, user_id, "guardian_linked", {"label": "儿子", "demo": True})
        guardian.set_consent(session, row, "bills", True)
        guardian.set_consent(session, row, "confirm", True)
        user = session.get(UserAccount, user_id)
        session.commit()
        if moved:  # what falls due on the new day runs now, as when the clock is moved by hand
            scheduler.tick(session, user, body.lang)
        return {"token": token, "ward": user.name[:1] + "*" * max(len(user.name) - 1, 1), "ward_label": "妈妈", "label": "儿子",
                "new_day": clock.iso(clock.now(session, user_id)) if moved else None, "topup_fen": added}


@router.post("/guardian/scenario")
async def guardian_scenario(request: Request, body: ScenarioIn, user_id: str = Depends(require_user)):
    """The parent's side of a scenario, as they would do it on their own phone. small / large: the request goes through
    the assistant like any message (the built-in rules read it word for word; no model is called), and the yes is
    given as the parent would give it (a PIN and an SMS code for a red one), so the bank's tiers and the family gate
    apply exactly as in real use. many: the small transfer MANY_TIMES over, one after another, each in the chat as the
    parent's own message; past the day's ¥1,000 (the brief's rule) each further one is red and so waits for the son, and
    once the day passes the line the son's phone gets the day's notice. Demo accounts only; audited as demo_scenario."""
    from app.agent import executor, guardian, service
    from app.agent.core import Ctx
    from app.agent.executor import PlanError
    from app.models import Conversation

    enabled(request, user_id)
    runtime = request.app.state.runtime
    with Session(runtime.engine) as session:
        user = session.get(UserAccount, user_id)
        audit.append(session, user_id, "demo_scenario", {"kind": body.kind})

        async def parent_says(words: str, conversation_id: str | None):
            """One request as the parent would make it, and their yes (one tap, or the PIN and a code when red)."""
            conversation, _, plan = await service.handle(session, user, runtime.planner, words,
                                                         conversation_id=conversation_id, lang=body.lang)
            if plan is not None and plan.status == "awaiting_approval":
                ctx = Ctx(session=session, user=user, now=clock.now(session, user_id), lang=body.lang, plan=plan)
                red = plan.tier == "red"
                try:
                    plan = executor.approve(ctx, plan, plan.approval_hash, verified=red, method="demo" if red else "confirm")
                except PlanError as exc:
                    raise problem(exc.status, exc.en, exc.zh, exc.code) from None
                if plan.status != "awaiting_guardian":  # waiting for the family: the card says so, no message
                    service.reply_for_plan(session, ctx, session.get(Conversation, plan.conversation_id), plan)
            session.commit()
            return conversation, plan

        words = SCENARIOS["small" if body.kind == "many" else body.kind][0 if body.lang == "zh" else 1]
        if body.kind == "many":
            conversation_id, sent, waiting = body.conversation_id, 0, 0
            for _ in range(MANY_TIMES):
                conversation, plan = await parent_says(words, conversation_id)
                conversation_id = conversation.id
                sent += plan is not None and plan.status == "done"
                waiting += plan is not None and plan.status == "awaiting_guardian"
            told = guardian.daily_check(session, user_id)
            session.commit()
            zh = body.lang == "zh"
            text = (f"妈妈连着给王芳转了 {MANY_TIMES} 次 ¥200：{sent} 笔直接到账" + (f"，{waiting} 笔超过当天 ¥1,000，等儿子确认" if waiting else "") + "。"
                    if zh else f"Mom sent Wang Fang ¥200 {MANY_TIMES} times: {sent} went straight through"
                    + (f", {waiting} passed the day's ¥1,000 and wait for the son" if waiting else "") + ".")
            return {"kind": "many", "conversation_id": conversation_id, "told": told, "sent": sent, "waiting": waiting,
                    "text": text}
        conversation, plan = await parent_says(words, body.conversation_id)
        guardian.daily_check(session, user_id)
        session.commit()
        return {"kind": body.kind, "conversation_id": conversation.id, "plan_id": plan.id if plan else None,
                "status": plan.status if plan else None}

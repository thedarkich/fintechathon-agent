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


class LangIn(BaseModel):
    lang: Literal["zh", "en"] = "zh"


class ScenarioIn(BaseModel):
    kind: Literal["small", "large", "many"]
    conversation_id: str | None = Field(default=None, max_length=64)
    lang: Literal["zh", "en"] = "zh"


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
        return {"token": token, "ward": user.name[:1] + "*" * max(len(user.name) - 1, 1), "ward_label": "妈妈", "label": "儿子"}


@router.post("/guardian/scenario")
async def guardian_scenario(request: Request, body: ScenarioIn, user_id: str = Depends(require_user)):
    """The parent's side of a scenario, as they would do it on their own phone. small / large: the request goes through
    the assistant like any message (the built-in rules read it word for word; no model is called), and the yes is
    given as the parent would give it (a PIN and an SMS code for a red one), so the bank's tiers and the family gate
    apply exactly as in real use. many: five card payments at a shop, which the day's check tells the family about.
    Demo accounts only; each run audited as demo_scenario."""
    from datetime import timedelta

    from app.agent import executor, guardian, service
    from app.agent.core import Ctx
    from app.agent.executor import PlanError
    from app.bank import ledger
    from app.bank.ledger import BankError
    from app.models import Conversation

    enabled(request, user_id)
    runtime = request.app.state.runtime
    with Session(runtime.engine) as session:
        user = session.get(UserAccount, user_id)
        audit.append(session, user_id, "demo_scenario", {"kind": body.kind})
        if body.kind == "many":
            now = clock.now(session, user_id)
            account = ledger.checking(session, user_id)
            try:
                for i in range(SHOP_TIMES):
                    txn = ledger.debit(session, account, SHOP_FEN, when=now - timedelta(minutes=4 * (SHOP_TIMES - 1 - i)),
                                       kind="card", counterparty=SHOP)
                    txn.channel = "pos"
                    session.add(txn)
            except BankError as exc:
                raise problem(409, exc.en, exc.zh, exc.code) from None
            told = guardian.daily_check(session, user_id)
            session.commit()
            zh = body.lang == "zh"
            return {"kind": "many", "told": told,
                    "text": (f"妈妈在{SHOP}刷卡 {SHOP_TIMES} 次，每次 ¥{SHOP_FEN / 100:,.2f}。" if zh else
                             f"Mom paid {SHOP} by card {SHOP_TIMES} times, ¥{SHOP_FEN / 100:,.2f} each.")}
        words = SCENARIOS[body.kind][0 if body.lang == "zh" else 1]
        conversation, _, plan = await service.handle(session, user, runtime.planner, words,
                                                     conversation_id=body.conversation_id, lang=body.lang)
        if plan is not None and plan.status == "awaiting_approval":
            ctx = Ctx(session=session, user=user, now=clock.now(session, user_id), lang=body.lang, plan=plan)
            red = plan.tier == "red"
            try:
                plan = executor.approve(ctx, plan, plan.approval_hash, verified=red, method="demo" if red else "confirm")
            except PlanError as exc:
                raise problem(exc.status, exc.en, exc.zh, exc.code) from None
            if plan.status != "awaiting_guardian":  # waiting for the family: the card says so, no message
                service.reply_for_plan(session, ctx, session.get(Conversation, plan.conversation_id), plan)
        guardian.daily_check(session, user_id)
        session.commit()
        return {"kind": body.kind, "conversation_id": conversation.id, "plan_id": plan.id if plan else None,
                "status": plan.status if plan else None}

"""亲情守护 (family guardian) over HTTP. Two sides, as with the Mini Program link:

- the customer, signed in to the bank app: invite a family member with the transaction PIN (a one-time code), see who
  watches over the account, and end it;
- the family member, in their own Mini Program, with only the guardian token: link with that code, read the alerts
  about the customer, and protect (freeze the cards, pause the assistant, stop a delayed transfer). Never balances,
  never a payment started or changed, never money moved anywhere but back to the customer (app/agent/guardian.py).

Only the customer, in the bank app with their PIN, can authorise bill access and large-payment confirmation.
New invitations disclose and carry both permissions, activated when linked; either can be changed later by the
customer. The family member cannot choose their own permissions.
"""

import re
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app import clock
from app.agent import audit, guardian, locks, verify
from app.agent.verify import VerifyError
from app.api.accounts import ip_limits, throttle
from app.api.miniprogram import wechat_openid
from app.api.security import problem, require_user
from app.bank import analysis, categories
from app.channels import wechat
from app.models import (
    Card,
    Challenge,
    Guardian,
    GuardianAlert,
    GuardianRequest,
    Plan,
    Transfer,
    Txn,
    UserAccount,
    now_iso,
)

CODE_SECONDS = 600
LABELS = ("儿子", "女儿", "配偶", "老伴", "孙子", "孙女", "家人")

app_side = APIRouter(prefix="/api/guardians", dependencies=[Depends(require_user)])
channel_side = APIRouter(prefix="/api/channels/miniprogram/guardian")


class InviteIn(BaseModel):
    pin: str = Field(pattern=r"^\d{6}$")
    label: Literal["儿子", "女儿", "配偶", "老伴", "孙子", "孙女", "家人"] = "家人"
    # New invitation UI discloses both permissions before the parent enters their PIN.
    # Older clients/codes must not silently grant access they never disclosed.
    enable_permissions: bool = False


class LinkIn(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")
    ward_label: str = Field(default="家人", min_length=1, max_length=6)
    wx_code: str | None = Field(default=None, max_length=128)


class ActIn(BaseModel):
    action: Literal["freeze", "pause", "cancel", "approve", "reject"]
    alert_id: str | None = Field(default=None, max_length=64)


class ConsentIn(BaseModel):
    what: Literal["bills", "confirm"]
    on: bool
    pin: str | None = Field(default=None, pattern=r"^\d{6}$")


def masked_name(user: UserAccount) -> str:
    return user.name[:1] + "*" * max(len(user.name) - 1, 1)


# --- the customer, in the bank app ---

@app_side.post("/code")
async def invite_code(request: Request, body: InviteIn, user_id: str = Depends(require_user)):
    """A six-digit code for one family member, valid ten minutes and once; it takes the transaction PIN."""
    with Session(request.app.state.runtime.engine) as session:
        user = session.get(UserAccount, user_id)
        if any(lock.scope in ("red", "agent") for lock in locks.active(session, user_id)):
            raise problem(423, "The safety lock is on: nobody can be added until it's lifted.",
                          "安全锁已开启，解除前不能添加家人守护。", "LOCKED")
        try:
            verify.check_pin(session, user, body.pin, None)
        except VerifyError as exc:
            raise problem(exc.status, exc.en, exc.zh, exc.code) from None
        for old in session.exec(select(Challenge).where(Challenge.user_id == user_id, Challenge.purpose == "guardian_link",
                                                        Challenge.used.is_(False))):
            old.used = True
            session.add(old)
        code, expires = f"{secrets.randbelow(10**6):06d}", int(time.time()) + CODE_SECONDS
        session.add(Challenge(user_id=user_id, purpose="guardian_link", kind="code", code_hash=verify.digest(code),
                              payload={"label": body.label, "enable_permissions": body.enable_permissions}, expires_at=expires))
        audit.append(session, user_id, "guardian_invited", {"label": body.label, "enable_permissions": body.enable_permissions})
        session.commit()
        return {"code": code, "expires_at": expires}


@app_side.get("")
async def my_guardians(request: Request, user_id: str = Depends(require_user)):
    with Session(request.app.state.runtime.engine) as session:
        return {"items": [{"id": g.id, "label": g.label, "linked_at": g.created_at,
                           "verified_by_wechat": not g.openid.startswith("dev-"),
                           "sees_bills": bool(g.sees_bills_at), "confirms_large": bool(g.confirms_large_at)}
                          for g in guardian.active(session, user_id)],
                "confirm_minutes": guardian.CONFIRM_MINUTES}


@app_side.post("/{guardian_id}/consent")
async def consent(request: Request, guardian_id: str, body: ConsentIn, user_id: str = Depends(require_user)):
    """The customer lets one family member see their bills, or confirm their large payments, or takes it back. Each
    takes the transaction PIN, except hiding the bills again (taking back a look is never held up). Only the customer's
    own session reaches this; a guardian's token never does."""
    throttle(request, [("gd-consent", user_id, 60, 10)])
    with Session(request.app.state.runtime.engine) as session:
        user = session.get(UserAccount, user_id)
        row = session.get(Guardian, guardian_id)
        if row is None or row.user_id != user_id or row.revoked_at:
            raise problem(404, "No such family member.", "没有这位家人守护。", "NOT_FOUND")
        loosening = body.on and body.what == "bills" or (not body.on and body.what == "confirm")
        if loosening and any(lock.scope in ("red", "agent") for lock in locks.active(session, user_id)):
            raise problem(423, "The safety lock is on: this can't be changed until it's lifted.",
                          "安全锁已开启，解除前不能更改。", "LOCKED")
        if body.on or body.what == "confirm":
            if not body.pin:
                raise problem(400, "Enter your transaction PIN.", "请输入交易密码。", "PIN_NEEDED")
            try:
                verify.check_pin(session, user, body.pin, None)
            except VerifyError as exc:
                raise problem(exc.status, exc.en, exc.zh, exc.code) from None
        changed = guardian.set_consent(session, row, body.what, body.on)
        session.commit()
        return {"changed": changed, "sees_bills": bool(row.sees_bills_at), "confirms_large": bool(row.confirms_large_at)}


@app_side.post("/{guardian_id}/remove")
async def remove(request: Request, guardian_id: str, user_id: str = Depends(require_user)):
    with Session(request.app.state.runtime.engine) as session:
        row = session.get(Guardian, guardian_id)
        if row is None or row.user_id != user_id:
            raise problem(404, "No such family member.", "没有这位家人守护。", "NOT_FOUND")
        if row.revoked_at:
            return {"removed": True}  # the guardian may already have stopped on their own phone
        row.revoked_at = now_iso()
        session.add(row)
        audit.append(session, user_id, "guardian_removed", {"label": row.label, "by": "customer"})
        session.commit()
        return {"removed": True}


# --- the family member, in their own Mini Program ---

def guardian_link(request: Request, session: Session) -> Guardian:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    row = None
    if scheme.lower() == "bearer" and 20 <= len(token) <= 128:
        row = session.exec(select(Guardian).where(Guardian.token_hash == verify.digest(token),
                                                  Guardian.revoked_at.is_(None))).first()
    if row is None:
        raise problem(401, "Not linked as a family guardian. Ask your family member for a code from their bank app.",
                      "还没有成为家人守护。请家人在银行 App 里生成守护码。", "NOT_GUARDIAN")
    request.app.state.runtime.saw(row.user_id)  # a delayed transfer they might stop must keep settling on time
    return row


@channel_side.post("/link")
async def link(request: Request, body: LinkIn):
    runtime = request.app.state.runtime
    settings = runtime.settings
    throttle(request, [*ip_limits(request, "gd-link-ip", 600, 5), ("gd-link-all", "all", 600, 50)])
    if settings.mp_appid and settings.mp_secret.get_secret_value():
        if not body.wx_code:
            raise problem(400, "Sign in with WeChat first (wx.login).", "请先用微信登录。", "WECHAT_LOGIN_NEEDED")
        openid = await wechat_openid(settings, body.wx_code)
    else:
        openid = "dev-" + secrets.token_hex(10)
    ward_label = re.sub(r"[^\w一-龥]", "", body.ward_label)[:6] or "家人"
    with Session(runtime.engine) as session:
        challenge = session.exec(select(Challenge).where(
            Challenge.purpose == "guardian_link", Challenge.code_hash == verify.digest(body.code), Challenge.used.is_(False),
            Challenge.expires_at > int(time.time()))).first()
        if challenge is None:
            raise problem(400, "That code is wrong or has expired. Ask for a new one.",
                          "守护码不对或已过期，请家人重新生成。", "BAD_CODE")
        enable_permissions = (challenge.payload or {}).get("enable_permissions") is True
        if enable_permissions and any(lock.scope in ("red", "agent") for lock in locks.active(session, challenge.user_id)):
            raise problem(423, "The safety lock is on. Ask your family member to lift it before linking.",
                          "安全锁已开启，请家人解除后再绑定。", "LOCKED")
        challenge.used = True
        session.add(challenge)
        label = (challenge.payload or {}).get("label", "家人")
        # the same WeChat account watching the same customer again replaces its earlier link
        for old in session.exec(select(Guardian).where(Guardian.user_id == challenge.user_id, Guardian.openid == openid,
                                                       Guardian.revoked_at.is_(None))):
            old.revoked_at = now_iso()
            session.add(old)
        token = secrets.token_urlsafe(32)
        row = Guardian(user_id=challenge.user_id, label=label, ward_label=ward_label, openid=openid,
                       token_hash=verify.digest(token))
        session.add(row)
        audit.append(session, challenge.user_id, "guardian_linked", {"label": label})
        if enable_permissions:
            # Only the parent's PIN-authorised invitation can grant these permissions.
            # Reuse the consent audit and notices, atomically with consuming the code.
            guardian.set_consent(session, row, "bills", True)
            guardian.set_consent(session, row, "confirm", True)
        user = session.get(UserAccount, challenge.user_id)
        session.commit()
        return {"token": token, "ward": masked_name(user), "ward_label": ward_label, "label": label}


def state(session: Session, row: Guardian) -> dict:
    cards = list(session.exec(select(Card).where(Card.user_id == row.user_id, Card.status.in_(("active", "frozen")))))
    paused = any(lock.reason == guardian.PAUSE_REASON for lock in locks.active(session, row.user_id))
    user = session.get(UserAccount, row.user_id)
    return {"ward": masked_name(user), "ward_label": row.ward_label, "label": row.label,
            "cards_active": sum(c.status == "active" for c in cards), "cards_frozen": sum(c.status == "frozen" for c in cards),
            "paused": paused,
            # what the customer allowed this guardian, in the bank app; never set from here
            "sees_bills": bool(row.sees_bills_at), "confirms_large": bool(row.confirms_large_at)}


def meant_for(session: Session, row: Guardian, a: GuardianAlert) -> bool:
    """A permission given or taken back is told to that guardian only; a held payment to the guardians asked."""
    if a.guardian_id:
        return a.guardian_id == row.id
    if a.request_id:
        request = session.get(GuardianRequest, a.request_id)
        return request is not None and row.id in (request.asked or [])
    return True


REQUEST_OUTCOME = {
    "approved": ("{by}已同意，已按{who}的确认办理。", "Approved by {by}: the bank went ahead."),
    "rejected": ("{by}没有同意，已取消，钱没有转出。", "Declined by {by}: cancelled, no money left."),
    "expired": ("没有及时确认，已自动取消，钱没有转出。", "Not answered in time: cancelled, no money left."),
    "cancelled": ("{who}自己取消了这笔。", "{who} cancelled it themselves."),
}


def alert_view(session: Session, row: Guardian, a: GuardianAlert, lang: str) -> dict:
    who = row.ward_label
    fill = lambda text: text.replace("{who}", who)  # noqa: E731
    zh = lang == "zh"
    if a.kind in guardian.QUIET:  # for information: nothing to do about it
        return {"id": a.id, "kind": a.kind, "at": a.at, "title": fill(a.title if zh else a.title_en),
                "body": fill(a.body if zh else a.body_en), "handled": None, "handled_at": None, "actions": []}
    if a.request_id and (request := session.get(GuardianRequest, a.request_id)):
        answerable = guardian.can_answer(request, row)
        outcome = REQUEST_OUTCOME.get(request.status)
        if request.status == "approved":
            plan = session.get(Plan, request.plan_id)
            if plan is None or plan.status not in ("done", "scheduled", "running"):  # the rules stopped it when it ran
                outcome = ("{by}已同意，但银行复核时没有放行，钱没有转出。", "Approved by {by}, but the bank's checks stopped it; no money left.")
        by = ("你" if zh else "you") if request.decided_by_id == row.id else (
            (request.decided_by if zh else f"their {guardian.en(request.decided_by or '家人')}") or "")
        return {"id": a.id, "kind": a.kind, "at": a.at, "title": fill(a.title if zh else a.title_en),
                "body": fill(a.body if zh else a.body_en), "handled": None if answerable else (a.handled or request.status),
                "handled_at": a.handled_at,
                "plan_id": a.plan_id,
                "request": {"status": request.status, "expires_at": request.expires_at, "fen": request.fen,
                            "until": clock.parse(request.expires_at).astimezone(clock.CST).strftime("%H:%M"),
                            "outcome": fill(outcome[0 if zh else 1].replace("{by}", by or who)) if outcome else None},
                "actions": ["approve", "reject", "freeze", "pause"] if answerable else []}
    actions = []
    if a.transfer_id and (t := session.get(Transfer, a.transfer_id)) and t.status == "accepted":
        user = session.get(UserAccount, row.user_id)
        from app.bank import transfers
        if transfers.cancellable(t, clock.now(session, user.id)):
            actions.append("cancel")
    actions += ["freeze", "pause"]
    return {"id": a.id, "kind": a.kind, "at": a.at, "title": fill(a.title if zh else a.title_en),
            "body": fill(a.body if zh else a.body_en), "handled": a.handled, "handled_at": a.handled_at,
            "actions": [] if a.handled else actions, "plan_id": a.plan_id}


@channel_side.get("/alerts")
async def alerts(request: Request, after: str | None = None, lang: Literal["zh", "en"] = "zh"):
    """The newest alerts about the customer (20), and the account's protective state: read every few seconds while the
    family member's Mini Program is open, so an alert shows within moments."""
    with Session(request.app.state.runtime.engine) as session:
        row = guardian_link(request, session)
        throttle(request, [("gd-read", row.id, 60, 40)])
        # a held payment past its time is cancelled before it is shown; a day of many payments is told at once
        if guardian.expire(session, row.user_id) + guardian.daily_check(session, row.user_id):
            session.commit()
        query = select(GuardianAlert).where(GuardianAlert.user_id == row.user_id, GuardianAlert.at >= row.created_at)
        if after:
            query = query.where(GuardianAlert.at > after[:32])
        items = [a for a in session.exec(query.order_by(GuardianAlert.at.desc()).limit(40)) if meant_for(session, row, a)][:20]
        return {"state": state(session, row), "items": [alert_view(session, row, a, lang) for a in items]}


@channel_side.get("/bills")
async def bills(request: Request, lang: Literal["zh", "en"] = "zh", offset: int = 0):
    """The customer's bills for a guardian they allowed to see them (in the bank app, with their PIN): a month's
    spending by category and its transactions, read-only. No balance, no account numbers, no notes; numbers in a name
    are masked as everywhere in the Mini Program. Without that permission: 403. Each read is audited."""
    if not -11 <= offset <= 0:
        raise problem(422, "offset is 0 for this month, -1 for last month, down to -11.", "offset 取 0（本月）到 -11。", "BAD_OFFSET")
    with Session(request.app.state.runtime.engine) as session:
        row = guardian_link(request, session)
        throttle(request, [("gd-bills", row.id, 60, 20)])
        if not row.sees_bills_at:
            raise problem(403, "They haven't shared their bills with you. Only they can, in their bank app.",
                          "家人还没有允许你查看账单。只能由家人本人在银行 App 里开启。", "NO_CONSENT")
        zh = lang == "zh"
        today = clock.now(session, row.user_id).date()
        report = analysis.report(session, row.user_id, today, "month", offset)
        start, end = analysis.period_bounds("month", today, offset)
        txns = [t for t in analysis.txns_between(session, row.user_id, start, end) if t.status == "posted"]
        txns.sort(key=lambda t: t.at, reverse=True)
        audit.append(session, row.user_id, "guardian_bills_viewed", {"label": row.label, "month": start.isoformat()[:7]})
        session.commit()
        return {"month": start.isoformat()[:7], "start": report["start"], "end": report["end"],
                "spend_fen": report["spend_fen"], "income_fen": report["income_fen"],
                "previous_spend_fen": report["previous_spend_fen"],
                "categories": [{"category": categories.label(c["category"], lang), "fen": c["fen"]}
                               for c in sorted(report["changes"], key=lambda c: -c["fen"])[:8] if c["fen"] > 0],
                "items": [txn_view(t, zh) for t in txns[:60]], "count": len(txns)}


def txn_view(t: Txn, zh: bool) -> dict:
    return {"at": t.at[:16].replace("T", " "), "who": wechat.mask(t.counterparty), "fen": t.amount_fen,
            "category": categories.label(t.category, "zh" if zh else "en")}


@channel_side.post("/act")
async def act(request: Request, body: ActIn, lang: Literal["zh", "en"] = "zh"):
    """One protective step for the customer: freeze the cards, pause the assistant, or stop a delayed transfer."""
    with Session(request.app.state.runtime.engine) as session:
        row = guardian_link(request, session)
        throttle(request, [("gd-act", row.id, 60, 10)])
        alert = session.get(GuardianAlert, body.alert_id) if body.alert_id else None
        if alert is not None and (alert.user_id != row.user_id or not meant_for(session, row, alert)):
            alert = None
        if body.action in ("approve", "reject"):
            return answer(session, row, alert, body.action == "approve", lang)
        if body.action == "freeze":
            done = guardian.freeze_cards(session, row)
            text = (f"已冻结 {done} 张卡。", f"Froze {done} card(s).") if done else ("卡已经都是冻结的。", "The cards were already frozen.")
        elif body.action == "pause":
            done = guardian.pause_assistant(session, row)
            text = (("已暂停小狐付款。TA还能查余额、问问题。", "Payments through Foxy are paused; they can still ask and check balances.")
                    if done else ("小狐付款已经是暂停的。", "Payments through Foxy were already paused."))
        else:
            if alert is None or not alert.transfer_id:
                raise problem(400, "Which transfer? Stop it from its alert.", "要撤销哪一笔？请在那条提醒里撤销。", "NO_TRANSFER")
            try:
                guardian.stop_transfer(session, row, alert.transfer_id)
            except Exception:
                raise problem(409, "This transfer can no longer be stopped: it has arrived or was already stopped.",
                              "这笔转账已经到账或已撤销，不能再撤销了。", "NOT_CANCELLABLE") from None
            text = ("已撤销，钱已回到家人的账户。", "Stopped: the money is back in their account.")
        if alert is not None:
            alert.handled, alert.handled_by, alert.handled_at = body.action, row.label, now_iso()
            session.add(alert)
        session.commit()
        return {"text": text[0] if lang == "zh" else text[1], "state": state(session, row)}


def answer(session: Session, row: Guardian, alert: GuardianAlert | None, yes: bool, lang: str) -> dict:
    """同意 or 拒绝 on a held large payment, by a guardian the customer asked. A yes runs it as the customer approved
    it (the rules check it again first); a no cancels it. Answers only that payment: nothing else can be approved."""
    held = session.get(GuardianRequest, alert.request_id) if alert is not None and alert.request_id else None
    if held is None or row.id not in (held.asked or []):
        raise problem(404, "Nothing waiting for your answer there.", "这里没有等你确认的转账。", "NO_REQUEST")
    guardian.expire(session, row.user_id)
    session.refresh(held)
    if held.status != "pending":
        raise problem(409, "This one was already answered, cancelled or timed out.", "这笔已经处理过、被取消或已超时。",
                      "ALREADY_DECIDED")
    plan = guardian.decide(session, row, held, yes)
    zh = lang == "zh"
    money = f"¥{held.fen / 100:,.2f}"
    if not yes:
        text = (f"已拒绝，{money} 没有转出。", f"Declined: the {money} wasn't sent.")
    elif plan.status in ("done", "scheduled", "running"):
        text = (f"已同意，{money} 已按{row.ward_label}的确认办理。", f"Approved: the {money} went ahead as they confirmed it.")
    else:  # the rules stopped it when it ran (a lock, the day's cap) or it needs the customer again
        text = ("已同意，但银行复核时没有放行，钱没有转出。", "Approved, but the bank's checks stopped it when it ran; no money left.")
    return {"text": text[0] if zh else text[1], "plan_status": plan.status, "state": state(session, row)}


@channel_side.post("/unlink")
async def unlink(request: Request):
    with Session(request.app.state.runtime.engine) as session:
        row = guardian_link(request, session)
        row.revoked_at = now_iso()
        session.add(row)
        audit.append(session, row.user_id, "guardian_removed", {"label": row.label, "by": "guardian"})
        session.commit()
        return {"linked": False}


# what the customer's own Mini Program shows of their family's actions (the chat asks every few seconds)
notices_side = APIRouter(prefix="/api/channels/miniprogram")


@notices_side.get("/notices")
async def notices(request: Request, after: str | None = None, lang: Literal["zh", "en"] = "zh"):
    from app.api.miniprogram import channel_link
    from app.models import Notification

    with Session(request.app.state.runtime.engine) as session:
        row = channel_link(request, session)
        throttle(request, [("mp-notices", row.id, 60, 40)])
        query = select(Notification).where(Notification.user_id == row.user_id, Notification.kind.in_(("guardian", "market")))
        if after:
            query = query.where(Notification.at > after[:32])
        items = list(session.exec(query.order_by(Notification.at.desc()).limit(10)))
        zh = lang == "zh"
        return {"items": [{"id": n.id, "at": n.at, "kind": n.kind, "title": n.title if zh else n.title_en, "body": n.body if zh else n.body_en, "conversation_id": n.conversation_id}
                          for n in items], "now": now_iso()}




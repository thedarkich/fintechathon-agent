"""亲情守护 (family guardian) over HTTP. Two sides, as with the Mini Program link:

- the customer, signed in to the bank app: invite a family member with the transaction PIN (a one-time code), see who
  watches over the account, and end it;
- the family member, in their own Mini Program, with only the guardian token: link with that code, read the alerts
  about the customer, and protect (freeze the cards, pause the assistant, stop a delayed transfer). Never balances,
  never an approval, never money moved anywhere but back to the customer (app/agent/guardian.py).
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
from app.models import Card, Challenge, Guardian, GuardianAlert, Transfer, UserAccount, now_iso

CODE_SECONDS = 600
LABELS = ("儿子", "女儿", "配偶", "老伴", "孙子", "孙女", "家人")

app_side = APIRouter(prefix="/api/guardians", dependencies=[Depends(require_user)])
channel_side = APIRouter(prefix="/api/channels/miniprogram/guardian")


class InviteIn(BaseModel):
    pin: str = Field(pattern=r"^\d{6}$")
    label: Literal["儿子", "女儿", "配偶", "老伴", "孙子", "孙女", "家人"] = "家人"


class LinkIn(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")
    ward_label: str = Field(default="家人", min_length=1, max_length=6)
    wx_code: str | None = Field(default=None, max_length=128)


class ActIn(BaseModel):
    action: Literal["freeze", "pause", "cancel"]
    alert_id: str | None = Field(default=None, max_length=64)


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
                              payload={"label": body.label}, expires_at=expires))
        audit.append(session, user_id, "guardian_invited", {"label": body.label})
        session.commit()
        return {"code": code, "expires_at": expires}


@app_side.get("")
async def my_guardians(request: Request, user_id: str = Depends(require_user)):
    with Session(request.app.state.runtime.engine) as session:
        return {"items": [{"id": g.id, "label": g.label, "linked_at": g.created_at,
                           "verified_by_wechat": not g.openid.startswith("dev-")} for g in guardian.active(session, user_id)]}


@app_side.post("/{guardian_id}/remove")
async def remove(request: Request, guardian_id: str, user_id: str = Depends(require_user)):
    with Session(request.app.state.runtime.engine) as session:
        row = session.get(Guardian, guardian_id)
        if row is None or row.user_id != user_id or row.revoked_at:
            raise problem(404, "No such family member.", "没有这位家人守护。", "NOT_FOUND")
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
        challenge.used = True
        session.add(challenge)
        label = (challenge.payload or {}).get("label", "家人")
        # the same WeChat account watching the same customer again replaces its earlier link
        for old in session.exec(select(Guardian).where(Guardian.user_id == challenge.user_id, Guardian.openid == openid,
                                                       Guardian.revoked_at.is_(None))):
            old.revoked_at = now_iso()
            session.add(old)
        token = secrets.token_urlsafe(32)
        session.add(Guardian(user_id=challenge.user_id, label=label, ward_label=ward_label, openid=openid,
                             token_hash=verify.digest(token)))
        audit.append(session, challenge.user_id, "guardian_linked", {"label": label})
        user = session.get(UserAccount, challenge.user_id)
        session.commit()
        return {"token": token, "ward": masked_name(user), "ward_label": ward_label, "label": label}


def state(session: Session, row: Guardian) -> dict:
    cards = list(session.exec(select(Card).where(Card.user_id == row.user_id, Card.status.in_(("active", "frozen")))))
    paused = any(lock.reason == guardian.PAUSE_REASON for lock in locks.active(session, row.user_id))
    user = session.get(UserAccount, row.user_id)
    return {"ward": masked_name(user), "ward_label": row.ward_label, "label": row.label,
            "cards_active": sum(c.status == "active" for c in cards), "cards_frozen": sum(c.status == "frozen" for c in cards),
            "paused": paused}


def alert_view(session: Session, row: Guardian, a: GuardianAlert, lang: str) -> dict:
    who = row.ward_label
    fill = lambda text: text.replace("{who}", who)  # noqa: E731
    actions = []
    if a.transfer_id and (t := session.get(Transfer, a.transfer_id)) and t.status == "accepted":
        user = session.get(UserAccount, row.user_id)
        from app.bank import transfers
        if transfers.cancellable(t, clock.now(session, user.id)):
            actions.append("cancel")
    actions += ["freeze", "pause"]
    zh = lang == "zh"
    return {"id": a.id, "kind": a.kind, "at": a.at, "title": fill(a.title if zh else a.title_en),
            "body": fill(a.body if zh else a.body_en), "handled": a.handled, "handled_at": a.handled_at,
            "actions": [] if a.handled else actions}


@channel_side.get("/alerts")
async def alerts(request: Request, after: str | None = None, lang: Literal["zh", "en"] = "zh"):
    """The newest alerts about the customer (20), and the account's protective state: read every few seconds while the
    family member's Mini Program is open, so an alert shows within moments."""
    with Session(request.app.state.runtime.engine) as session:
        row = guardian_link(request, session)
        throttle(request, [("gd-read", row.id, 60, 40)])
        query = select(GuardianAlert).where(GuardianAlert.user_id == row.user_id, GuardianAlert.at >= row.created_at)
        if after:
            query = query.where(GuardianAlert.at > after[:32])
        items = list(session.exec(query.order_by(GuardianAlert.at.desc()).limit(20)))
        return {"state": state(session, row), "items": [alert_view(session, row, a, lang) for a in items]}


@channel_side.post("/act")
async def act(request: Request, body: ActIn, lang: Literal["zh", "en"] = "zh"):
    """One protective step for the customer: freeze the cards, pause the assistant, or stop a delayed transfer."""
    with Session(request.app.state.runtime.engine) as session:
        row = guardian_link(request, session)
        throttle(request, [("gd-act", row.id, 60, 10)])
        alert = session.get(GuardianAlert, body.alert_id) if body.alert_id else None
        if alert is not None and alert.user_id != row.user_id:
            alert = None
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
        return {"items": [{"id": n.id, "at": n.at, "kind": n.kind, "title": n.title if zh else n.title_en, "body": n.body if zh else n.body_en}
                          for n in items], "now": now_iso()}




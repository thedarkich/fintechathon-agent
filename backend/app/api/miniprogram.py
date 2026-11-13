"""The WeChat Mini Program (小程序) channel: the same "IM 里说，App 里确认" as the simulated WeChat and WeCom.

Two sides, kept apart:
- the bank app (signed in): a one-time link code that takes the transaction PIN, the link's status, unlinking;
- the Mini Program (only its own token): link with that code, then send messages and read the replies. The token can
  reach these routes alone: plans are approved and verified in the bank app, so a phone in the wrong hands can ask, but
  never move money.

With the Mini Program's AppID and AppSecret configured (MP_APPID, MP_SECRET), linking also takes the code from
wx.login and asks WeChat (jscode2session) whose phone it is, so the link is to that WeChat account (its openid). Without
them, as in WeChat DevTools with a test AppID, the one-time code alone links it.
"""

import secrets
import time
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.agent import audit, locks, service, verify
from app.agent.verify import VerifyError
from app.api.accounts import throttle
from app.api.security import problem, require_user
from app.channels import wechat
from app.models import Challenge, ChannelLink, Conversation, UserAccount, now_iso

CHANNEL = "miniprogram"
CODE_SECONDS = 600
JSCODE2SESSION = "https://api.weixin.qq.com/sns/jscode2session"

app_side = APIRouter(prefix="/api/miniprogram", dependencies=[Depends(require_user)])
channel_side = APIRouter(prefix="/api/channels/miniprogram")


class PinIn(BaseModel):
    pin: str = Field(pattern=r"^\d{6}$")


class LinkIn(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")
    wx_code: str | None = Field(default=None, max_length=128)  # from wx.login, when the AppSecret is configured


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    lang: Literal["zh", "en"] = "zh"
    # the Mini Program keeps several chats (历史): which one this message continues, or a new one
    conversation: str | None = Field(default=None, max_length=64)
    new: bool = False


def masked(openid: str) -> str:
    return openid[:4] + "****" + openid[-4:] if len(openid) > 8 else "****"


def links(session: Session, *, user_id: str | None = None, openid: str | None = None) -> list[ChannelLink]:
    query = select(ChannelLink).where(ChannelLink.channel == CHANNEL, ChannelLink.revoked_at.is_(None))
    if user_id is not None:
        query = query.where(ChannelLink.user_id == user_id)
    if openid is not None:
        query = query.where(ChannelLink.openid == openid)
    return list(session.exec(query))


def revoke(session: Session, rows: list[ChannelLink], by: str) -> None:
    for row in rows:
        row.revoked_at = now_iso()
        session.add(row)
        audit.append(session, row.user_id, "channel_unlinked", {"channel": CHANNEL, "by": by})


def status(session: Session, user_id: str) -> dict:
    row = next(iter(links(session, user_id=user_id)), None)
    if row is None:
        return {"linked": False}
    return {"linked": True, "openid": masked(row.openid), "linked_at": row.created_at,
            "verified_by_wechat": not row.openid.startswith("dev-")}


# --- the bank app's side ---

@app_side.get("/link")
async def link_status(request: Request, user_id: str = Depends(require_user)):
    with Session(request.app.state.runtime.engine) as session:
        return status(session, user_id)


@app_side.post("/code")
async def link_code(request: Request, body: PinIn, user_id: str = Depends(require_user)):
    """A six-digit code that links a Mini Program to this bank account, valid ten minutes and once. Like every channel
    link it takes the transaction PIN; a wrong PIN counts towards the safety lock, and while a lock is on nothing links."""
    with Session(request.app.state.runtime.engine) as session:
        user = session.get(UserAccount, user_id)
        if any(lock.scope in ("red", "agent") for lock in locks.active(session, user_id)):
            raise problem(423, "The safety lock is on: nothing can be linked until it's lifted.",
                          "安全锁已开启，解除前不能绑定。", "LOCKED")
        try:
            verify.check_pin(session, user, body.pin, None)
        except VerifyError as exc:
            raise problem(exc.status, exc.en, exc.zh, exc.code) from None
        for old in session.exec(select(Challenge).where(Challenge.user_id == user_id, Challenge.purpose == "miniprogram_link",
                                                        Challenge.used.is_(False))):
            old.used = True
            session.add(old)
        code, expires = f"{secrets.randbelow(10**6):06d}", int(time.time()) + CODE_SECONDS
        session.add(Challenge(user_id=user_id, purpose="miniprogram_link", kind="code", code_hash=verify.digest(code),
                              expires_at=expires))
        session.commit()
        return {"code": code, "expires_at": expires}


@app_side.post("/unlink")
async def unlink_from_app(request: Request, user_id: str = Depends(require_user)):
    with Session(request.app.state.runtime.engine) as session:
        revoke(session, links(session, user_id=user_id), "app")
        session.commit()
        return {"linked": False}


# --- the Mini Program's side ---

async def wechat_openid(settings, wx_code: str) -> str:
    """Ask WeChat whose phone this is (jscode2session). Only the openid is kept: the session key is never stored."""
    params = {"appid": settings.mp_appid, "secret": settings.mp_secret.get_secret_value(), "js_code": wx_code,
              "grant_type": "authorization_code"}
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            data = (await client.get(JSCODE2SESSION, params=params)).json()
    except (httpx.HTTPError, ValueError):
        raise problem(502, "WeChat could not be reached to check the sign-in.", "暂时连不上微信，无法核实登录。", "WECHAT_UNREACHABLE") from None
    if not data.get("openid"):
        raise problem(401, "WeChat did not confirm this sign-in. Close the Mini Program and try again.",
                      "微信没有确认这次登录，请关闭小程序后重试。", "WECHAT_LOGIN_FAILED")
    return data["openid"]


def channel_link(request: Request, session: Session) -> ChannelLink:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    row = None
    if scheme.lower() == "bearer" and 20 <= len(token) <= 128:
        row = session.exec(select(ChannelLink).where(ChannelLink.token_hash == verify.digest(token),
                                                     ChannelLink.channel == CHANNEL, ChannelLink.revoked_at.is_(None))).first()
    if row is None:
        raise problem(401, "This Mini Program isn't linked to a bank account. Get a link code in the bank app.",
                      "这个小程序还没有绑定银行账户，请在银行 App 的「微信助手」页获取绑定码。", "NOT_LINKED")
    return row


@channel_side.post("/link")
async def link(request: Request, body: LinkIn):
    runtime = request.app.state.runtime
    settings = runtime.settings
    # six digits live ten minutes: few tries per phone address, and few for everyone together
    throttle(request, [("mp-link-ip", request.client.host if request.client else "?", 600, 5), ("mp-link-all", "all", 600, 50)])
    if settings.mp_appid and settings.mp_secret.get_secret_value():
        if not body.wx_code:
            raise problem(400, "Sign in with WeChat first (wx.login).", "请先用微信登录。", "WECHAT_LOGIN_NEEDED")
        openid = await wechat_openid(settings, body.wx_code)
    else:
        openid = "dev-" + secrets.token_hex(10)  # DevTools or a test AppID: no WeChat check, the code alone links it
    with Session(runtime.engine) as session:
        challenge = session.exec(select(Challenge).where(
            Challenge.purpose == "miniprogram_link", Challenge.code_hash == verify.digest(body.code), Challenge.used.is_(False),
            Challenge.expires_at > int(time.time()))).first()
        if challenge is None:
            raise problem(400, "That code is wrong or has expired. Get a new one in the bank app.",
                          "绑定码不对或已过期，请在银行 App 里重新获取。", "BAD_CODE")
        challenge.used = True
        session.add(challenge)
        # one Mini Program per customer, and one customer per WeChat account
        old = {row.id: row for row in links(session, user_id=challenge.user_id) + links(session, openid=openid)}
        revoke(session, list(old.values()), "relink")
        token = secrets.token_urlsafe(32)
        session.add(ChannelLink(user_id=challenge.user_id, channel=CHANNEL, openid=openid, token_hash=verify.digest(token)))
        audit.append(session, challenge.user_id, "channel_linked", {"channel": CHANNEL, "openid": masked(openid),
                                                                    "verified_by_wechat": not openid.startswith("dev-")})
        user = session.get(UserAccount, challenge.user_id)
        session.commit()
        # the token is shown once, to the Mini Program; the bank keeps only its hash
        return {"token": token, "name": user.name[:1] + "*" * max(len(user.name) - 1, 1),
                "verified_by_wechat": not openid.startswith("dev-")}


@channel_side.get("/me")
async def me(request: Request):
    with Session(request.app.state.runtime.engine) as session:
        row = channel_link(request, session)
        user = session.get(UserAccount, row.user_id)
        return {"name": user.name[:1] + "*" * max(len(user.name) - 1, 1), "linked_at": row.created_at,
                "verified_by_wechat": not row.openid.startswith("dev-")}


@channel_side.post("/message")
async def message(request: Request, body: MessageIn):
    runtime = request.app.state.runtime
    with Session(runtime.engine) as session:
        row = channel_link(request, session)
        throttle(request, [("mp-message", row.id, 60, 20)])
        user = session.get(UserAccount, row.user_id)
        conversation = chat(session, user, body)
        _, messages, _ = await service.handle(session, user, runtime.planner, body.text, conversation_id=conversation.id,
                                              lang=body.lang, channel=CHANNEL)
        lang = next((m.lang for m in reversed(messages) if m.role != "user"), body.lang)
        # links into the bank app are made absolute: the Mini Program opens or copies them
        base = (runtime.settings.wecom_app_url or runtime.settings.public_base_url).rstrip("/")
        replies = [{**r, "url": base + r["url"]} if r.get("url") else r for r in wechat.replies(messages, lang)]
        return {"replies": replies, "conversation": conversation.id}


def chat(session: Session, user: UserAccount, body: MessageIn) -> Conversation:
    """The conversation a message belongs to. A chat the Mini Program names continues, if it is this customer's
    Mini Program chat; a new chat, or one this customer doesn't have (the phone was linked to someone else before),
    starts a conversation of its own; with neither, the latest one continues. Safety locks count per customer over
    time, never per conversation, so starting a new chat resets nothing."""
    if body.conversation:
        found = session.get(Conversation, body.conversation)
        if found is not None and found.user_id == user.id and found.kind == CHANNEL:
            return found
    if not (body.new or body.conversation):
        latest = session.exec(select(Conversation).where(Conversation.user_id == user.id, Conversation.kind == CHANNEL)
                              .order_by(Conversation.created_at.desc()).limit(1)).first()
        if latest is not None:
            return latest
    conversation = Conversation(user_id=user.id, kind=CHANNEL)
    session.add(conversation)
    session.flush()
    return conversation


@channel_side.post("/unlink")
async def unlink_from_mini_program(request: Request):
    with Session(request.app.state.runtime.engine) as session:
        row = channel_link(request, session)
        revoke(session, [row], "miniprogram")
        session.commit()
        return {"linked": False}

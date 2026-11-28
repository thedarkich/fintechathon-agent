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

import logging
import re
import secrets
import time
from datetime import datetime
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, File, Request, UploadFile
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app import charts, clock
from app.agent import audit, locks, service, verify
from app.agent.actions import REGISTRY
from app.agent.core import Ctx
from app.agent.verify import VerifyError
from app.api import places
from app.api.accounts import ip_limits, throttle
from app.api.bank import bank_outcome
from app.api.security import problem, require_user
from app.api.views import plan_view
from app.channels import wechat
from app.models import (
    Challenge,
    ChannelLink,
    Conversation,
    Message,
    Plan,
    Transfer,
    UserAccount,
    now_iso,
)

logger = logging.getLogger(__name__)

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
    request.app.state.runtime.saw(row.user_id)
    return row


@channel_side.post("/link")
async def link(request: Request, body: LinkIn):
    runtime = request.app.state.runtime
    settings = runtime.settings
    # six digits live ten minutes: few tries per phone address, and few for everyone together. The address is the
    # visitor's (ip_limits: behind the proxy, the one the proxy appends), never the proxy's own, which made the per-phone
    # limit one shared by everyone
    throttle(request, [*ip_limits(request, "mp-link-ip", 600, 5), ("mp-link-all", "all", 600, 50)])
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
        if trace := skill_trace(request):  # sent by the skill's askFoxy: WeChat's AI passing the customer's words on
            audit.append(session, user.id, "skill_call", {"interface": "askFoxy", "trace": trace, "channel": SKILL,
                                                          "conversation": conversation.id})
        _, messages, _ = await service.handle(session, user, runtime.planner, body.text, conversation_id=conversation.id,
                                              lang=body.lang, channel=CHANNEL)
        lang = next((m.lang for m in reversed(messages) if m.role != "user"), body.lang)
        # links into the bank app are made absolute: the Mini Program opens or copies them
        base = (runtime.settings.wecom_app_url or runtime.settings.public_base_url).rstrip("/")
        replies = [{**r, "url": base + r["url"]} if r.get("url") else r
                   for r in wechat.replies(messages, lang, mini_program=True)]
        count = len(session.exec(select(Message.id).where(Message.conversation_id == conversation.id)).all())
        return {"replies": replies, "conversation": conversation.id, "count": count}


# --- the chats, shared with the bank app: the list, one chat read back, and taking one off the list ---

HISTORY = 60  # the latest messages of a chat the Mini Program shows (its own copy keeps 60 too)


@channel_side.get("/conversations")
async def conversation_list(request: Request):
    """The customer's chats from the bank app and the Mini Program alike, newest first (no amounts: titles are what
    the customer typed, masked)."""
    with Session(request.app.state.runtime.engine) as session:
        row = channel_link(request, session)
        throttle(request, [("mp-history", row.id, 60, 60)])
        items = service.chat_list(session, row.user_id)
    return {"items": [{**item, "title": wechat.mask(item["title"])} for item in items]}


def ms(at: str) -> int:
    """'2026-11-25T10:22:31.450267+00:00' as epoch milliseconds: the phone sorts by it (iOS reads no microseconds)."""
    try:
        return int(datetime.fromisoformat(at).timestamp() * 1000)
    except ValueError:
        return 0


def own_chat(session: Session, user_id: str, conversation_id: str) -> Conversation:
    found = session.get(Conversation, conversation_id) if len(conversation_id) <= 64 else None
    if found is None or found.user_id != user_id or not service.is_chat(found) or found.hidden:
        raise problem(404, "No such chat.", "没有这段对话。", "CHAT_NOT_FOUND")
    return found


@channel_side.get("/conversations/{conversation_id}")
async def conversation_read(request: Request, conversation_id: str, lang: Literal["zh", "en"] = "zh", brief: bool = False):
    """One chat as the Mini Program draws it: each message in the bank's own words, masked, with its charts and cards
    (a confirm card already answered in the bank app comes closed, with what happened). brief: only how many messages
    it has, for the phone to see whether the bank app added any."""
    runtime = request.app.state.runtime
    with Session(runtime.engine) as session:
        row = channel_link(request, session)
        throttle(request, [("mp-history", row.id, 60, 60)])
        conversation = own_chat(session, row.user_id, conversation_id)
        rows = session.exec(select(Message).where(Message.conversation_id == conversation.id).order_by(Message.at)).all()
        if brief:
            return {"conversation": conversation.id, "count": len(rows)}
        base = (runtime.settings.wecom_app_url or runtime.settings.public_base_url).rstrip("/")
        items = []
        for message in rows[-HISTORY:]:
            if message.role == "user":
                items.append({"id": f"{message.id}:0", "from": "me", "text": wechat.mask(message.text or ""), "ts": ms(message.at)})
                continue
            for n, reply in enumerate(wechat.replies([message], message.lang or lang, mini_program=True)):
                if reply.get("url"):
                    reply = {**reply, "url": base + reply["url"]}
                if reply["kind"] == "confirm":
                    plan = session.get(Plan, reply["plan_id"])
                    if plan is not None and plan.status not in ("awaiting_approval", "awaiting_guardian"):  # answered since: shown closed
                        words = STATUS_WORDS.get(plan.status)
                        reply = {**reply, "closed": True, "good": plan.status in ("done", "scheduled", "running"),
                                 "result": (words[0] if lang == "zh" else words[1]) if words else reply["text"]}
                items.append({"id": f"{message.id}:{n}", "from": "bot", "ts": ms(message.at), **reply})
        return {"conversation": conversation.id, "count": len(rows), "items": items}


@channel_side.post("/conversations/{conversation_id}/hide")
async def conversation_hide(request: Request, conversation_id: str):
    """Takes a chat off the list on both sides. Nothing is deleted: plans and the audit log still point at it."""
    with Session(request.app.state.runtime.engine) as session:
        row = channel_link(request, session)
        throttle(request, [("mp-history", row.id, 60, 60)])
        conversation = own_chat(session, row.user_id, conversation_id)
        conversation.hidden = True
        session.add(conversation)
        session.commit()
    return {"ok": True}


@channel_side.post("/places/search")
async def places_search(request: Request, body: places.SearchIn):
    """The places card in the Mini Program's chat: the same search as the app's card, for the linked customer, with
    the location the phone shares (wx.getLocation, only with the customer's yes) or the place they named. What it
    found is kept like the app's, so 「订第一家」 in the chat books from this list."""
    with Session(request.app.state.runtime.engine) as session:
        row = channel_link(request, session)
    return await places.run_search(request, row.user_id, body)


@channel_side.post("/scam-check")
async def scam_check(request: Request, file: Annotated[UploadFile, File()], lang: Literal["zh", "en"] = "zh"):
    """拍一下就知道: a photo or screenshot of a message, checked by the bank's own scam rules (the model, when there is
    one, only copies out the text). A scam tells the family guardians at once. Nothing is kept but the audit entry."""
    from app import scam_photo
    from app.agent import guardian
    from app.pipeline.ingest import MAX_BYTES, InputError
    from app.pipeline.isolated_ingest import ingest_isolated

    runtime = request.app.state.runtime
    with Session(runtime.engine) as session:
        row = channel_link(request, session)
    throttle(request, [("mp-scam-photo", row.id, 600, 20)])
    data = await file.read(MAX_BYTES + 1)
    try:
        document = await ingest_isolated(data)
    except InputError:
        raise problem(422, "Send a PNG or JPEG photo under 5 MB.", "请发 5 MB 以内的 PNG 或 JPEG 图片。", "BAD_IMAGE") from None
    text, sender, read_by = await scam_photo.read(document, runtime.gateway,
                                                  runtime.settings.ai_vision_model or runtime.settings.ai_model)
    zh = lang == "zh"
    if not text.strip():
        return {"level": "unread", "read_by": read_by,
                "title": "看不清图里的字" if zh else "Couldn't read the text",
                "advice": "可以把短信内容打字发给我，我来帮你看。" if zh else "Type the message out to me and I'll check it.",
                "excerpt": ""}
    judged = scam_photo.verdict(text)
    told = False
    with Session(runtime.engine) as session:
        audit.append(session, row.user_id, "scam_check", {"level": judged["level"], "flags": judged["flags"],
                                                          "read_by": read_by, "links": judged["links"]})
        if judged["level"] == "scam":
            said = guardian.excerpt(text, 48)
            told = guardian.alert(session, row.user_id, "photo_scam",
                           ("{who}收到了一条诈骗消息，小狐已识别", "{who} got a scam message; Foxy spotted it"),
                           (f"{{who}}拍下了这条消息让小狐看：“{said}”。小狐判断是诈骗，已经提醒{{who}}不要点链接、不要转钱。",
                            f"{{who}} showed Foxy this message: “{said}”. Foxy judged it a scam and told {{who}} not to "
                            f"tap the link or send money.")) is not None
        session.commit()
    return {"level": judged["level"], "read_by": read_by, "title": judged["title"][0 if zh else 1],
            "advice": judged["advice"][0 if zh else 1], "excerpt": wechat.mask(guardian_excerpt(text)),
            "sender": wechat.mask(sender)[:30], "links": judged["links"], "family_told": told}


def guardian_excerpt(text: str) -> str:
    from app.agent import guardian

    return guardian.excerpt(text, 80)


def chat(session: Session, user: UserAccount, body: MessageIn) -> Conversation:
    """The conversation a message belongs to. A chat the Mini Program names continues, if it is one of this customer's
    chats, typed here or in the bank app (service.CHAT_KINDS); a new chat, or one this customer doesn't have (the phone
    was linked to someone else before), starts a conversation of its own; with neither, the latest one continues.
    Safety locks count per customer over time, never per conversation, so starting a new chat resets nothing."""
    if body.conversation:
        found = session.get(Conversation, body.conversation)
        if found is not None and found.user_id == user.id and service.is_chat(found):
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


# --- the skill for WeChat's own AI (小程序 AI 开发模式, miniprogram/agent/foxyBank) ---
#
# The routes it calls are in miniprogram_skill.py; what they share with the chat route above stays here.

SKILL = "wechat_ai"


TRACE = re.compile(r"^[A-Za-z0-9._-]{6,64}$")


def skill_trace(request: Request) -> str | None:
    """The id the skill's middleware gives each call (X-Skill-Trace), so one call can be followed from WeChat's AI
    through this bank's audit log to the plan it made. Anything that isn't a plain short id is dropped."""
    value = request.headers.get("x-skill-trace", "")
    return value if TRACE.match(value) else None


STATUS_WORDS = {
    "done": ("已在 App 里确认，已经办好。", "Confirmed in the app and done."),
    "running": ("已在 App 里确认，正在办理。", "Confirmed in the app; on its way."),
    "scheduled": ("已在 App 里确认，会按约定时间办理。", "Confirmed in the app; it runs at the time set."),
    "cancelled": ("这项请求已取消，钱没有转出。", "This was cancelled. No money moved."),
    "failed": ("这项请求没有办成，钱没有转出。", "This didn't go through. No money moved."),
    "rolled_back": ("这项请求已撤回，钱已退回。", "This was reversed and the money returned."),
}


@channel_side.get("/plan/{plan_id}")
async def plan_status(request: Request, plan_id: str, lang: Literal["zh", "en"] = "zh"):
    """A plan the Mini Program was handed (by WeChat's AI or a card in its own chat), read again by its id: the confirm
    page reopens after WeChat ends the AI's session or the phone restarts the app, and says whether the yes was already
    given in the bank app. The customer's own plans only, masked like every other reply; it can't change anything."""
    runtime = request.app.state.runtime
    if len(plan_id) > 64:
        raise problem(404, "Nothing waiting with that id.", "没有找到这项请求。", "PLAN_NOT_FOUND")
    with Session(runtime.engine) as session:
        row = channel_link(request, session)
        throttle(request, [("mp-plan", row.id, 60, 30)])
        plan = session.get(Plan, plan_id)
        if plan is None or plan.user_id != row.user_id:
            raise problem(404, "Nothing waiting with that id.", "没有找到这项请求。", "PLAN_NOT_FOUND")
        user = session.get(UserAccount, row.user_id)
        view = plan_view(plan, Ctx(session=session, user=user, now=clock.now(session, user.id), lang=lang, plan=plan))
        zh = lang == "zh"
        waiting = plan.status == "awaiting_approval"
        held = plan.status == "awaiting_guardian"  # verified in the app; a family guardian's yes is still to come
        base = (runtime.settings.wecom_app_url or runtime.settings.public_base_url).rstrip("/")
        words = STATUS_WORDS.get(plan.status)
        outcome, how = money_outcome(session, plan, lang) if plan.status == "done" else (None, None)
        from app.agent import guardian

        family = guardian.request_view(session, guardian.latest_request(session, plan.id), lang)
        if waiting:
            text = "需要你在中联银行 App 里确认：" if zh else "This needs your OK in the Central Union Bank app:"
        elif held and family:
            text = (f"你已在 App 里验证，正在等{family['who']}确认，{family['until']} 前没有回复会自动取消。" if zh else
                    f"Verified in the app; waiting for your {family['who']} to confirm. Cancelled if not answered by {family['until']}.")
        elif outcome == "arrived":
            text = "已在 App 里确认，钱已到账。" if zh else "Confirmed in the app. The money has arrived."
        elif outcome == "waiting":
            text = f"已在 App 里确认，钱已转出，{how}。" if zh else f"Confirmed in the app. The money is on its way: {how}."
        elif outcome in ("returned", "cancelled"):
            text = f"{how}。钱已退回你的账户。" if zh else f"{how}. The money is back in your account."
        elif words:
            text = words[0] if zh else words[1]
        else:
            text = "这项请求还没有准备好。" if zh else "This isn't ready yet."
        ctx = Ctx(session=session, user=user, now=clock.now(session, user.id), lang=lang, plan=plan)
        previews = [charts.preview(s["action"], s.get("resolved"), lang) for s in plan.steps if s.get("status") == "pending"]
        return {"kind": "confirm", "plan_id": plan.id, "status": plan.status, "waiting": waiting or held, "tier": plan.tier,
                "guardian": family,
                "outcome": outcome, "results": [] if waiting or held else step_results(ctx, plan, view),
                "charts": [wechat.masked(c) for c in previews if c] if waiting else [],
                "lines": [wechat.mask(s["text"]) for s in view["steps"] if not s["removed"]], "text": text,
                "needs": (("交易密码 + 短信验证码" if zh else "your PIN and an SMS code") if plan.tier == "red"
                          else ("点一下确认" if zh else "one tap to confirm")) if waiting else None,
                "url": f"{base}/#/confirm/{plan.id}" if waiting else None}


# what each finished step is called on the Mini Program's result card, and the glyph in its badge: [zh, en, glyph]
RESULT_KIND = {
    "transfer": ("转账", "Transfer", "¥"), "phone_transfer": ("转账", "Transfer", "¥"),
    "schedule_transfer": ("预约转账", "Scheduled transfer", "¥"), "account_transfer": ("本人账户互转", "Between your accounts", "¥"),
    "collect": ("AA 收款", "Split bill", "¥"), "reserve_create": ("预留资金", "Money set aside", "存"),
    "savings_goal": ("存钱计划", "Savings plan", "存"), "month_budget": ("本月资金安排", "This month's plan", "存"),
    "reserve_release": ("释放预留", "Released", "存"), "wealth_subscribe": ("买入理财", "Investment bought", "理"),
    "wealth_redeem": ("赎回理财", "Investment sold", "理"), "risk_assessment": ("风险测评", "Risk profile", "理"),
    "card_freeze": ("冻结卡片", "Card frozen", "卡"), "card_unfreeze": ("解冻卡片", "Card unfrozen", "卡"),
    "card_limit": ("调整限额", "Card limit", "卡"), "card_restrict": ("卡片开关", "Card switches", "卡"),
    "card_report_lost": ("挂失", "Reported lost", "卡"), "card_apply": ("申请卡片", "New card", "卡"),
    "subscription_review": ("订阅检查", "Subscription review", "订"), "subscription_cancel": ("取消订阅", "Subscription cancelled", "订"),
    "subscription_remind": ("续费提醒", "Renewal reminder", "订"), "subscriptions": ("自动续费", "Subscriptions", "订"),
    "merchant_order": ("下单", "Order placed", "礼"), "book_table": ("订座", "Table booked", "座"),
    "cancel_booking": ("取消订座", "Booking cancelled", "座"), "payee_add": ("添加收款人", "Payee added", "人"),
    "transfer_cancel": ("撤销转账", "Transfer cancelled", "¥"), "scheduled_cancel": ("停止预约", "Schedule stopped", "¥"),
    "pin_change": ("交易密码", "PIN changed", "密"), "password_change": ("登录密码", "Password changed", "密"),
}


def step_results(ctx: Ctx, plan: Plan, view: dict) -> list[dict]:
    """Each step's outcome for the Mini Program's result card, in the bank's own words: what kind of step, the amount it
    moved, its reply's first line as the headline and the rest as rows (the same text the bank app shows, written by
    code from the step's result and masked for a chat). A step still waiting for its time says when it will run."""
    out = []
    shown = {s["id"]: s for s in view["steps"]}
    for step in plan.steps:
        status = step.get("status")
        if status not in ("done", "waiting"):
            continue
        action = REGISTRY[step["action"]]
        zh, en, glyph = RESULT_KIND.get(step["action"], (None, None, "✓"))
        resolved, result = step.get("resolved") or {}, step.get("result") or {}
        if status == "done":
            text = action.reply(ctx, resolved, result)
        else:
            when = (step.get("run_at_resolved") or "")[:16].replace("T", " ")
            text = ctx.t(f"会在 {when} 办理：{action.describe(ctx, resolved)}", f"Runs at {when}: {action.describe(ctx, resolved)}")
        lines = [line.strip().lstrip("·").strip() for line in wechat.mask(text or "").split("\n") if line.strip()]
        if lines and not lines[0].endswith(("：", ":")):  # '已向 王秀英 转账 ¥200.00，已到账。活期账户余额 …': one fact a row
            first = [s for s in re.split(r"(?<=[。！])|(?<=\.)\s+(?=[A-Z])", lines[0]) if s.strip()]
            lines = [first[0].strip(), *(s.strip().rstrip("。") for s in first[1:]), *lines[1:]]
        fen = (shown.get(step["id"]) or {}).get("fen") or result.get("fen")
        # the phrase the review card's checkboxes would send, so the Mini Program can offer it as one tap
        say = next((m.group(1) or m.group(2) for line in lines
                    if (m := re.search(r"“(取消订阅：[^”]+)”|“(cancel these subscriptions: [^”]+)”", line))), None)
        out.append({"action": step["action"], "kind": ctx.t(zh, en) if zh else action.describe(ctx, resolved)[:20],
                    "chart": step_chart(ctx, action, resolved, result) if status == "done" else None,
                    "glyph": glyph, "status": status, "amount": f"¥{fen / 100:,.2f}" if fen else None,
                    "headline": lines[0] if lines else "", "lines": [ln for ln in lines[1:] if not ln.startswith(("在卡片上勾选", "Tick the"))],
                    "say": say})
    return out


def step_chart(ctx: Ctx, action, resolved: dict, result: dict) -> dict | None:
    """A finished step's figures as a chart on the result card (a salary split, a savings plan, the subscriptions
    found), from the same card the bank app shows. Only ever a picture: a step it can't draw keeps its text."""
    if action.card is None:
        return None
    try:
        built = charts.for_card(action.card(ctx, resolved, result), ctx.lang)
    except (KeyError, TypeError, ValueError):
        logger.warning("no chart for a finished %s step", action.name, exc_info=True)
        return None
    return wechat.masked(built) if built else None


def money_outcome(session: Session, plan: Plan, lang: str) -> tuple[str | None, str | None]:
    """What happened to a confirmed plan's money, for the Mini Program to tell the customer: arrived, on its way (and
    when), returned by the payee's bank or cancelled; (None, None) when the plan moved no money (a booking, a card)."""
    outcome, how = bank_outcome(session, plan, lang)
    if outcome:
        return outcome, how
    for step in plan.steps:
        transfer_id = (step.get("result") or {}).get("transfer_id")
        row = session.get(Transfer, transfer_id) if transfer_id else None
        if row is not None and row.status == "arrived":
            return "arrived", None
    return None, None

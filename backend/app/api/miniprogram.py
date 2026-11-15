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

import re
import secrets
import time
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app import clock
from app.agent import audit, locks, service, verify
from app.agent.core import Ctx
from app.agent.verify import VerifyError
from app.api import places
from app.api.accounts import throttle
from app.api.bank import bank_outcome
from app.api.security import problem, require_user
from app.api.views import plan_view
from app.bank import analysis, categories, transfers
from app.channels import wechat
from app.models import (
    BankAccount,
    Challenge,
    ChannelLink,
    Conversation,
    Payee,
    Plan,
    Transfer,
    UserAccount,
    now_iso,
)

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
        return {"replies": replies, "conversation": conversation.id}


@channel_side.post("/places/search")
async def places_search(request: Request, body: places.SearchIn):
    """The places card in the Mini Program's chat: the same search as the app's card, for the linked customer, with
    the location the phone shares (wx.getLocation, only with the customer's yes) or the place they named. What it
    found is kept like the app's, so 「订第一家」 in the chat books from this list."""
    with Session(request.app.state.runtime.engine) as session:
        row = channel_link(request, session)
    return await places.run_search(request, row.user_id, body)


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


# --- the skill for WeChat's own AI (小程序 AI 开发模式, miniprogram/agent/foxyBank) ---
#
# WeChat's AI picks an atomic interface and fills its arguments; the interface calls these routes with the Mini
# Program's own token. The same rule as everywhere: their AI plans, our code decides. Reads return masked data; a
# transfer becomes a plan checked by the bank's rules and waiting for the yes in the bank app, never a payment.

SKILL = "wechat_ai"


class SkillTransferIn(BaseModel):
    payee_id: str = Field(min_length=1, max_length=64)
    amount_yuan: float = Field(gt=0, le=1_000_000)
    memo: str | None = Field(default=None, max_length=40)
    lang: Literal["zh", "en"] = "zh"


def yuan(fen: int) -> float:
    return round(fen / 100, 2)


TRACE = re.compile(r"^[A-Za-z0-9._-]{6,64}$")


def skill_trace(request: Request) -> str | None:
    """The id the skill's middleware gives each call (X-Skill-Trace), so one call can be followed from WeChat's AI
    through this bank's audit log to the plan it made. Anything that isn't a plain short id is dropped."""
    value = request.headers.get("x-skill-trace", "")
    return value if TRACE.match(value) else None


def skill_call(request: Request, session: Session, interface: str, lang: str) -> UserAccount:
    """Who is asking (the link's customer), within the skill's own rate limit; every call is audited. Under a safety
    lock the skill stops, as the chat channels do: another AI acting for the customer is exactly what a lock pauses."""
    row = channel_link(request, session)
    throttle(request, [("mp-skill", row.id, 60, 30)])
    user = session.get(UserAccount, row.user_id)
    # the Mini Program's own pages (the ones WeChat's cards open) read the same data; the log says which one asked
    by = CHANNEL if request.headers.get("x-mp-page") == "1" else SKILL
    audit.append(session, user.id, "skill_call", {"interface": interface, "lang": lang, "channel": by,
                                                  **({"trace": t} if (t := skill_trace(request)) else {})})
    if any(lock.scope in ("red", "agent") for lock in locks.active(session, user.id)):
        session.commit()
        raise problem(423, "The safety lock is on: the assistant is paused until the customer lifts it in the bank app.",
                      "安全锁已开启：助手暂停，客户在银行 App 里解除后才能继续。", "LOCKED")
    return user


@channel_side.get("/skill/accounts")
async def skill_accounts(request: Request, lang: Literal["zh", "en"] = "zh"):
    """getAccountSummary: each account's balance (number cut to its last four) and this month's spending and income."""
    with Session(request.app.state.runtime.engine) as session:
        user = skill_call(request, session, "getAccountSummary", lang)
        today = clock.now(session, user.id).date()
        accounts = session.exec(select(BankAccount).where(BankAccount.user_id == user.id, BankAccount.status == "open")
                                .order_by(BankAccount.created_at)).all()
        month = analysis.spending(session, user.id, *analysis.period_bounds("month", today, 0))
        session.commit()
        return {"as_of": today.isoformat(),
                "accounts": [{"kind": a.kind, "name": a.name if lang == "zh" else a.name_en, "tail": a.number[-4:],
                              "balance_yuan": yuan(a.balance_fen)} for a in accounts],
                "cash_yuan": yuan(sum(a.balance_fen for a in accounts)),
                "month_spend_yuan": yuan(month["spend_fen"]), "month_income_yuan": yuan(month["income_fen"])}


@channel_side.get("/skill/spending")
async def skill_spending(request: Request, period: Literal["month", "year"] = "month", offset: int = 0,
                         lang: Literal["zh", "en"] = "zh"):
    """getSpendingReport: what a month or year cost, by category, against the period before."""
    if not -24 <= offset <= 0:
        raise problem(422, "offset is 0 for the current period, -1 for the one before, down to -24.",
                      "offset 取 0（本期）到 -24（往前 24 期）。", "BAD_OFFSET")
    with Session(request.app.state.runtime.engine) as session:
        user = skill_call(request, session, "getSpendingReport", lang)
        report = analysis.report(session, user.id, clock.now(session, user.id).date(), period, offset)
        session.commit()
        rows = sorted(report["changes"], key=lambda c: -c["fen"])[:8]
        return {"period": period, "start": report["start"], "end": report["end"], "complete": report["complete"],
                "spend_yuan": yuan(report["spend_fen"]), "income_yuan": yuan(report["income_fen"]),
                "previous_spend_yuan": yuan(report["previous_spend_fen"]),
                "categories": [{"category": categories.label(c["category"], lang), "spend_yuan": yuan(c["fen"]),
                                "previous_yuan": yuan(c["previous_fen"])} for c in rows]}


@channel_side.get("/skill/payees")
async def skill_payees(request: Request, lang: Literal["zh", "en"] = "zh"):
    """listPayees: saved payees with the ids prepareTransfer takes. Account numbers are cut to their last four."""
    with Session(request.app.state.runtime.engine) as session:
        user = skill_call(request, session, "listPayees", lang)
        rows = session.exec(select(Payee).where(Payee.user_id == user.id).order_by(Payee.created_at)).all()
        session.commit()
        zh = lang == "zh"
        return {"payees": [{"payee_id": p.id, "name": p.name if zh else (p.name_en or p.name),
                            "note": p.note if zh else transfers.note_en(p.note),
                            "bank": p.bank if zh else transfers.bank_en(p.bank), "account_tail": p.account_no[-4:]}
                           for p in rows]}


@channel_side.post("/skill/transfer")
async def skill_transfer(request: Request, body: SkillTransferIn):
    """prepareTransfer: a transfer to a saved payee, planned and checked, waiting for the yes in the bank app."""
    runtime = request.app.state.runtime
    with Session(runtime.engine) as session:
        user = skill_call(request, session, "prepareTransfer", body.lang)
        payee = session.get(Payee, body.payee_id)
        if payee is None or payee.user_id != user.id:  # an id from somewhere else, or made up
            session.commit()
            raise problem(404, "No saved payee has that id. Look the payee up with listPayees first.",
                          "收款人列表里没有这个 id，请先用 listPayees 查找收款人。", "PAYEE_NOT_FOUND")
        # the id, not the name: two payees can share a name, and the plan must hold the one the AI looked up
        args = {"payee": payee.id, "amount_yuan": body.amount_yuan, **({"memo": body.memo} if body.memo else {})}
        try:
            plan = service.screen_plan(session, user, "transfer", args, lang=body.lang, channel=SKILL,
                                       trace=skill_trace(request))
        except service.ScreenError as exc:
            raise problem(422, "Those details can't be used.", "这些信息无法使用。", exc.errors[0].split(":")[0]) from None
        view = plan_view(plan, Ctx(session=session, user=user, now=clock.now(session, user.id), lang=body.lang, plan=plan))
        step = view["steps"][0]
        base = (runtime.settings.wecom_app_url or runtime.settings.public_base_url).rstrip("/")
        zh = body.lang == "zh"
        waiting = plan.status == "awaiting_approval"
        return {"plan_id": plan.id, "status": plan.status, "tier": plan.tier, "waiting_for_confirmation": waiting,
                "summary": wechat.mask(step["text"]), "amount_yuan": yuan(step["fen"]) if step["fen"] else body.amount_yuan,
                "payee": payee.name if zh else (payee.name_en or payee.name), "account_tail": payee.account_no[-4:],
                "needs": (("交易密码 + 短信验证码" if zh else "your PIN and an SMS code") if plan.tier == "red"
                          else ("在 App 里点确认" if zh else "a tap to confirm in the app")) if waiting else None,
                "error": step["error"], "confirm_url": f"{base}/#/confirm/{plan.id}" if waiting else None}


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
        base = (runtime.settings.wecom_app_url or runtime.settings.public_base_url).rstrip("/")
        words = STATUS_WORDS.get(plan.status)
        outcome, how = money_outcome(session, plan, lang) if plan.status == "done" else (None, None)
        if waiting:
            text = "需要你在中联银行 App 里确认：" if zh else "This needs your OK in the Central Union Bank app:"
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
        return {"kind": "confirm", "plan_id": plan.id, "status": plan.status, "waiting": waiting, "tier": plan.tier,
                "outcome": outcome,
                "lines": [wechat.mask(s["text"]) for s in view["steps"] if not s["removed"]], "text": text,
                "needs": (("交易密码 + 短信验证码" if zh else "your PIN and an SMS code") if plan.tier == "red"
                          else ("点一下确认" if zh else "one tap to confirm")) if waiting else None,
                "url": f"{base}/#/confirm/{plan.id}" if waiting else None}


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

"""The real WeCom (企业微信) assistant: a 智能机器人 created in API mode, on its long connection.

The bank dials out to WeCom and subscribes with the bot's id and secret, so it needs no public address and no callback
URL; WeCom pushes each message down that socket and the answer goes back up it. The rule is the simulated WeChat
channel's, "IM 里说，App 里确认": in the chat a customer can ask and plan, but every yes is a link into the bank app,
where the approval card, the PIN and the SMS code apply. Three more rules for a real chat app:
- a WeCom account reaches a bank account only after the customer links it with a one-time code that the app hands out
  for the transaction PIN ("绑定 123456"); until then the bot says how to link and nothing else;
- account answers are given in one-to-one chats only, never in a group;
- card and phone numbers are masked and long answers cut short, as in the simulated channel (channels/wechat.py).

The frames follow Tencent's official SDK (@wecom/aibot-node-sdk 1.0.7, MIT): every frame is JSON
{cmd, headers: {req_id}, body}; WeCom answers our frames with {headers: {req_id}, errcode, errmsg}.
"""

import asyncio
import json
import logging
import re
import secrets
import time
from collections import deque

import websockets
from fastapi import HTTPException
from sqlmodel import Session, select

from app.agent import audit, service, verify
from app.channels import wechat
from app.models import Challenge, ChannelLink, UserAccount, now_iso

log = logging.getLogger(__name__)

SUBSCRIBE, PING = "aibot_subscribe", "ping"
MESSAGE, EVENT = "aibot_msg_callback", "aibot_event_callback"
RESPOND, WELCOME = "aibot_respond_msg", "aibot_respond_welcome_msg"
MAX_BYTES = 20_000  # a stream message holds at most 20480 bytes
CODE_SECONDS = 600

BIND = re.compile(r"^\s*(?:绑定|bind|link)\s*[:：]?\s*(\d{6})\s*$", re.IGNORECASE)
UNBIND = re.compile(r"^\s*(?:解绑|解除绑定|unbind|unlink)\s*$", re.IGNORECASE)


class AuthFailed(Exception):
    pass


class Replaced(Exception):
    """WeCom keeps one connection per bot: another one (a second copy of the server) took over."""


def t(lang: str, zh: str, en: str) -> str:
    return zh if lang == "zh" else en


def masked(userid: str) -> str:
    return userid[:2] + "***" + userid[-2:] if len(userid) > 5 else userid[:1] + "***"


def new_code(session: Session, user_id: str) -> tuple[str, int]:
    """A one-time link code for this customer; any earlier unused one stops working."""
    for old in session.exec(select(Challenge).where(Challenge.user_id == user_id, Challenge.purpose == "wecom_link",
                                                    Challenge.used.is_(False))):
        old.used = True
        session.add(old)
    code, expires = verify.unused_code(session, "wecom_link"), int(time.time()) + CODE_SECONDS
    session.add(Challenge(user_id=user_id, purpose="wecom_link", kind="code", code_hash=verify.digest(code), expires_at=expires))
    return code, expires


def links(session: Session, *, user_id: str | None = None, userid: str | None = None) -> list[ChannelLink]:
    query = select(ChannelLink).where(ChannelLink.channel == "wecom", ChannelLink.revoked_at.is_(None))
    if user_id is not None:
        query = query.where(ChannelLink.user_id == user_id)
    if userid is not None:
        query = query.where(ChannelLink.openid == userid)
    return list(session.exec(query))


def revoke(session: Session, rows: list[ChannelLink]) -> None:
    for row in rows:
        row.revoked_at = now_iso()
        session.add(row)
        audit.append(session, row.user_id, "channel_unlinked", {"channel": "wecom"})


def markdown(replies: list[dict], lang: str, app_url: str) -> str:
    """The simulated channel's replies (channels/wechat.py) as one WeCom markdown message, with links into the app."""
    parts = []
    for r in replies:
        if r["kind"] == "text":
            parts.append(r["text"])
        elif r["kind"] == "link":
            parts.append(f"[{r['text']}]({app_url}{r['url']})")
        else:
            lines = "\n".join(f"> {line}" for line in r["lines"])
            parts.append(f"**{r['text']}**\n{lines}\n{t(lang, '需要：', 'Needs: ')}{r['needs']}\n"
                         f"[{t(lang, '去银行 App 确认 →', 'Confirm in the bank app →')}]({app_url}{r['url']})")
    text = "\n\n".join(parts) or t(lang, "好的。", "OK.")
    while len(text.encode()) > MAX_BYTES:
        text = text[: len(text) * 9 // 10]
    return text


def welcome(lang: str, linked: bool) -> str:
    if linked:
        return t(lang, "你好，我是中联银行的小狐。可以直接问我余额、账单、异常交易，也可以发起转账；需要确认的操作，我会给你一个链接回到 App 里确认。",
                 "Hi, I'm Foxy from Central Union Bank. Ask me about balances, spending or unusual charges, or start a "
                 "transfer; anything that needs your OK comes with a link back to the app.")
    return t(lang, "你好，我是中联银行的小狐。先在中联银行 App 的「微信助手」页拿一个绑定码，然后把「绑定 123456」（换成你的绑定码）发给我。",
             "Hi, I'm Foxy from Central Union Bank. First get a link code on the WeChat assistant page of the bank app, "
             "then send me \"bind 123456\" with your code.")


def req_id(prefix: str) -> str:
    return f"{prefix}_{int(time.time() * 1000)}_{secrets.token_hex(4)}"


class WecomBot:
    HEARTBEAT = 30.0  # seconds between pings, as the SDK does; two unanswered pings and the connection is redone
    ACK_TIMEOUT = 5.0
    RETRY_MAX = 30.0
    AUTH_TRIES = 5

    def __init__(self, runtime):
        self.runtime = runtime
        settings = runtime.settings
        self.bot_id = settings.wecom_bot_id
        self.secret = settings.wecom_bot_secret.get_secret_value()
        self.url = settings.wecom_ws_url
        self.app_url = (settings.wecom_app_url or settings.public_base_url).rstrip("/")
        self.status = "connecting" if self.configured else "off"
        self.ws = None
        self.missed = 0  # pings sent since the last answer to one
        self.acks: dict[str, asyncio.Future] = {}
        self.seen: deque[str] = deque(maxlen=500)
        self.busy: dict[str, asyncio.Lock] = {}
        self.jobs: set[asyncio.Task] = set()

    @property
    def configured(self) -> bool:
        return bool(self.bot_id and self.secret)

    async def run(self) -> None:
        """Stay connected: reconnect with back-off after a drop. Gives up after repeated refusals of the id and
        secret, and at once when another connection takes the bot over."""
        drops = refusals = 0
        self.status = "connecting"
        while True:
            try:
                await self.connection()
            except AuthFailed as exc:
                refusals += 1
                self.status = "auth_failed"
                log.error("WeCom refused the bot id and secret (%s), try %d of %d", exc, refusals, self.AUTH_TRIES)
                if refusals >= self.AUTH_TRIES:
                    return
            except Replaced:
                self.status = "replaced"
                log.warning("another connection took over this WeCom bot; this one stops")
                return
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # network trouble of any kind: try again
                # a drop after a good connection starts the back-off afresh
                drops, refusals = (1, 0) if self.status == "online" else (drops + 1, refusals)
                self.status = "reconnecting"
                log.warning("WeCom connection lost (%s: %s)", type(exc).__name__, exc)
            finally:
                self.ws = None
                for future in self.acks.values():
                    if not future.done():
                        future.set_exception(ConnectionError("the connection was lost"))
                self.acks.clear()
            await asyncio.sleep(min(self.RETRY_MAX, 2 ** min(max(drops, refusals), 5)))

    async def stop(self) -> None:
        """After run() is cancelled: the answers still being worked on are dropped too."""
        if self.configured:
            self.status = "stopped"
        for job in list(self.jobs):
            job.cancel()
        await asyncio.gather(*self.jobs, return_exceptions=True)

    async def connection(self) -> None:
        async with websockets.connect(self.url, open_timeout=15, ping_interval=None, max_size=2**21) as ws:
            self.ws, self.missed, self.status = ws, 0, "connecting"
            await self.send({"cmd": SUBSCRIBE, "headers": {"req_id": req_id(SUBSCRIBE)},
                             "body": {"bot_id": self.bot_id, "secret": self.secret}})
            heartbeat = None
            try:
                while True:
                    try:
                        raw = await asyncio.wait_for(ws.recv(), None if self.status == "online" else 15)
                    except TimeoutError:
                        raise ConnectionError("no answer to the subscription") from None
                    try:
                        frame = json.loads(raw)
                    except ValueError:
                        log.warning("WeCom sent a frame that isn't JSON")
                        continue
                    cmd, rid = frame.get("cmd") or "", (frame.get("headers") or {}).get("req_id") or ""
                    if cmd == MESSAGE:
                        self.spawn(self.on_message(frame))
                    elif cmd == EVENT:
                        kind = ((frame.get("body") or {}).get("event") or {}).get("eventtype")
                        if kind == "disconnected_event":
                            raise Replaced()
                        if kind == "enter_chat":
                            self.spawn(self.on_enter(frame))
                    elif rid.startswith(SUBSCRIBE):
                        if frame.get("errcode") != 0:
                            raise AuthFailed(f"errcode {frame.get('errcode')}: {frame.get('errmsg')}")
                        self.status = "online"
                        log.info("WeCom bot online")
                        heartbeat = asyncio.create_task(self.heartbeat(ws))
                    elif rid.startswith(PING):
                        self.missed = 0
                    elif rid in self.acks and not self.acks[rid].done():
                        self.acks[rid].set_result(frame)
            finally:
                if heartbeat:
                    heartbeat.cancel()

    async def heartbeat(self, ws) -> None:
        """A ping every HEARTBEAT seconds; after two unanswered ones the socket is closed, and run() reconnects."""
        try:
            while True:
                await asyncio.sleep(self.HEARTBEAT)
                if self.missed >= 2:
                    log.warning("two WeCom pings went unanswered: reconnecting")
                    await ws.close()
                    return
                self.missed += 1
                await self.send({"cmd": PING, "headers": {"req_id": req_id(PING)}})
        except (ConnectionError, websockets.ConnectionClosed):
            return  # the receiving side sees the closed socket and reconnects

    def spawn(self, work) -> None:
        job = asyncio.create_task(work)
        self.jobs.add(job)
        job.add_done_callback(self.jobs.discard)

    async def send(self, frame: dict) -> None:
        if self.ws is None:
            raise ConnectionError("not connected")
        await self.ws.send(json.dumps(frame, ensure_ascii=False))

    async def reply(self, rid: str, body: dict, cmd: str = RESPOND) -> bool:
        """Send one frame for a message and wait for WeCom's receipt, so frames for one message go one at a time."""
        future = asyncio.get_running_loop().create_future()
        self.acks[rid] = future
        try:
            await self.send({"cmd": cmd, "headers": {"req_id": rid}, "body": body})
            ack = await asyncio.wait_for(future, self.ACK_TIMEOUT)
        except (TimeoutError, ConnectionError, websockets.ConnectionClosed) as exc:
            log.warning("WeCom reply not confirmed (%s)", type(exc).__name__)
            return False
        finally:
            self.acks.pop(rid, None)
        if ack.get("errcode") != 0:
            log.warning("WeCom refused a reply: errcode %s %s", ack.get("errcode"), ack.get("errmsg"))
            return False
        return True

    async def on_enter(self, frame: dict) -> None:
        """The first time a day someone opens the chat: a welcome, which WeCom accepts only within 5 seconds."""
        userid = ((frame.get("body") or {}).get("from") or {}).get("userid", "")
        with Session(self.runtime.engine) as session:
            linked = bool(links(session, userid=userid))
        await self.reply(frame["headers"]["req_id"], {"msgtype": "text", "text": {"content": welcome("zh", linked)}}, WELCOME)

    async def on_message(self, frame: dict) -> None:
        body = frame.get("body") or {}
        rid = (frame.get("headers") or {}).get("req_id")
        msgid = body.get("msgid")
        if not rid or (msgid and msgid in self.seen):
            return  # WeCom may push a message again; it is answered once
        if msgid:
            self.seen.append(msgid)
        userid = (body.get("from") or {}).get("userid", "")
        kind = body.get("msgtype")
        # a voice message arrives already turned into text by WeCom
        text = ((body.get("text") or {}).get("content") if kind == "text"
                else (body.get("voice") or {}).get("content") if kind == "voice" else None)
        text = (text or "").strip()[:1000]
        lang = service.detect_lang(text, "zh")
        stream = secrets.token_hex(8)
        if body.get("chattype") == "group":
            answer = t(lang, "账户信息只在私聊里回答。请单独给我发消息。", "I answer about accounts in a one-to-one chat only. Message me directly.")
        elif not text:
            answer = t(lang, "我现在只看得懂文字和语音。小票、截图请在 App 里上传。", "I can read text and voice for now. Upload receipts and screenshots in the app.")
        else:
            # something right away: planning can take a few seconds. Each frame of a stream replaces the one before.
            await self.reply(rid, {"msgtype": "stream", "stream": {"id": stream, "finish": False,
                                                                    "content": t(lang, "正在处理…", "Working on it…")}})
            lock = self.busy.setdefault(userid, asyncio.Lock())
            async with lock:  # one message per person at a time, in the order sent
                try:
                    answer = await self.answer(userid, text, lang)
                except Exception:
                    log.exception("WeCom message failed")
                    answer = t(lang, "服务暂时不可用，请稍后再试。", "The service is unavailable right now. Try again shortly.")
        await self.reply(rid, {"msgtype": "stream", "stream": {"id": stream, "finish": True, "content": answer}})

    async def answer(self, userid: str, text: str, lang: str) -> str:
        from app.api.accounts import limit

        runtime = self.runtime
        with Session(runtime.engine) as session:
            if found := BIND.match(text):
                return self.bind(session, userid, found.group(1), lang)
            current = links(session, userid=userid)
            if not current:
                return welcome(lang, False)
            link = current[0]
            self.runtime.saw(link.user_id)
            if UNBIND.match(text):
                revoke(session, current)
                session.commit()
                return t(lang, "已解除绑定：这个企业微信不能再访问你的账户。", "Unlinked: this WeCom account can no longer reach your bank account.")
            try:
                limit(runtime, [("wecom-message", link.id, 60, 20)])
            except HTTPException:
                return t(lang, "消息太频繁了，请稍后再试。", "Too many messages. Wait a moment and try again.")
            user = session.get(UserAccount, link.user_id)
            conversation = service.screens_conversation(session, user, "wecom")
            _, messages, _ = await service.handle(session, user, runtime.planner, text, conversation_id=conversation.id,
                                                  lang=lang, channel="wecom")
            lang = next((m.lang for m in reversed(messages) if m.role != "user"), lang)
            return markdown(wechat.replies(messages, lang), lang, self.app_url)

    def bind(self, session: Session, userid: str, code: str, lang: str) -> str:
        from app.api.accounts import limit

        try:  # six digits live ten minutes: few tries per person, and few for everyone together
            limit(self.runtime, [("wecom-bind", userid, 600, 5), ("wecom-bind-all", "all", 600, 50)])
        except HTTPException:
            return t(lang, "尝试太频繁了，请过十分钟再试。", "Too many tries. Wait ten minutes and try again.")
        challenge = session.exec(select(Challenge).where(
            Challenge.purpose == "wecom_link", Challenge.code_hash == verify.digest(code), Challenge.used.is_(False),
            Challenge.expires_at > int(time.time()))).first()
        if challenge is None:
            return t(lang, "绑定码不对或已过期。请在 App 的「微信助手」页重新获取。",
                     "That code is wrong or has expired. Get a new one on the WeChat assistant page of the app.")
        challenge.used = True
        session.add(challenge)
        # one WeCom account per customer, and one customer per WeCom account
        old = {row.id: row for row in links(session, user_id=challenge.user_id) + links(session, userid=userid)}
        revoke(session, list(old.values()))
        session.add(ChannelLink(user_id=challenge.user_id, channel="wecom", openid=userid,
                                token_hash=verify.digest(secrets.token_urlsafe(32))))
        audit.append(session, challenge.user_id, "channel_linked", {"channel": "wecom", "openid": masked(userid)})
        session.commit()
        return welcome(lang, True)

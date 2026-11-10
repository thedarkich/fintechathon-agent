"""The real WeCom assistant against a stand-in for WeCom's long-connection server that speaks the same frames
(Tencent's SDK, @wecom/aibot-node-sdk 1.0.7): subscribe, receipts, pings, message and event pushes."""

import asyncio
import json
import re
import uuid
from contextlib import asynccontextmanager

import pytest
from conftest import CUSTOMER, ORIGIN, PIN, Bank, settings
from fastapi.testclient import TestClient
from sqlmodel import Session, select
from websockets.asyncio.server import serve

from app.main import create_app
from app.models import ChannelLink
from app.runtime import Runtime

BOT, SECRET = "aib-test-bot", "test-secret-0123456789"
APP_URL = "http://192.168.1.20:8040"


class FakeWecom:
    def __init__(self, secret=SECRET, *, answer_pings=True):
        self.secret = secret
        self.answer_pings = answer_pings
        self.frames: list[dict] = []
        self.replies: asyncio.Queue = asyncio.Queue()
        self.ws = None

    async def handler(self, ws):
        self.ws = ws
        async for raw in ws:
            frame = json.loads(raw)
            self.frames.append(frame)
            rid = frame["headers"]["req_id"]
            if frame["cmd"] == "aibot_subscribe":
                ok = frame["body"] == {"bot_id": BOT, "secret": self.secret}
                await ws.send(json.dumps({"headers": {"req_id": rid}, "errcode": 0 if ok else 40058,
                                          "errmsg": "ok" if ok else "invalid secret"}))
                continue
            if frame["cmd"] == "ping" and not self.answer_pings:
                continue
            await ws.send(json.dumps({"headers": {"req_id": rid}, "errcode": 0, "errmsg": "ok"}))
            if frame["cmd"] != "ping":
                await self.replies.put(frame)

    async def push(self, userid, text=None, *, chattype="single", msgid=None, voice=None, image=False):
        rid = f"aibot_msg_callback_{uuid.uuid4().hex}"
        body = {"msgid": msgid or uuid.uuid4().hex, "aibotid": BOT, "chattype": chattype, "from": {"userid": userid}}
        if image:
            body |= {"msgtype": "image", "image": {"url": "https://example.test/x", "aeskey": "k"}}
        elif voice is not None:
            body |= {"msgtype": "voice", "voice": {"content": voice}}
        else:
            body |= {"msgtype": "text", "text": {"content": text}}
        if chattype == "group":
            body["chatid"] = "group-1"
        await self.ws.send(json.dumps({"cmd": "aibot_msg_callback", "headers": {"req_id": rid}, "body": body}))
        return rid

    async def event(self, userid, eventtype):
        rid = f"aibot_event_callback_{uuid.uuid4().hex}"
        await self.ws.send(json.dumps({"cmd": "aibot_event_callback", "headers": {"req_id": rid}, "body": {
            "msgid": uuid.uuid4().hex, "aibotid": BOT, "from": {"userid": userid}, "msgtype": "event",
            "event": {"eventtype": eventtype}}}))
        return rid

    async def answer(self, rid) -> str:
        """The finished text of the stream that answers this message."""
        while True:
            frame = await asyncio.wait_for(self.replies.get(), 10)
            assert frame["headers"]["req_id"] == rid
            stream = frame["body"]["stream"]
            if stream["finish"]:
                return stream["content"]

    async def say(self, userid, text, **extra) -> str:
        return await self.answer(await self.push(userid, text, **extra))


@pytest.fixture
def wecom_bank(tmp_path):
    runtime = Runtime(settings(tmp_path, wecom_bot_id=BOT, wecom_bot_secret=SECRET, wecom_app_url=APP_URL),
                      background=False)
    with TestClient(create_app(runtime=runtime), raise_server_exceptions=True) as client:
        assert client.post("/api/register", json=CUSTOMER, headers=ORIGIN).status_code == 201
        yield Bank(client, runtime)


@asynccontextmanager
async def online(runtime, fake=None, **tuning):
    fake = fake or FakeWecom()
    async with serve(fake.handler, "127.0.0.1", 0) as server:
        bot = runtime.wecom
        bot.url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
        for name, value in tuning.items():
            setattr(bot, name, value)
        task = asyncio.create_task(bot.run())
        try:
            async with asyncio.timeout(5):
                while bot.status != "online" and not task.done():
                    await asyncio.sleep(0.01)
            yield fake, bot, task
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await bot.stop()


def code_for(bank) -> str:
    response = bank.post("/api/wecom/code", {"pin": PIN})
    assert response.status_code == 200, response.text
    return response.json()["code"]


def test_subscribes_with_the_bot_id_and_secret_and_says_it_is_online(wecom_bank):
    async def scenario():
        async with online(wecom_bank.runtime) as (fake, bot, _):
            assert fake.frames[0]["cmd"] == "aibot_subscribe"
            assert fake.frames[0]["body"] == {"bot_id": BOT, "secret": SECRET}
            assert wecom_bank.get("/api/health").json()["wecom"] == "online"
    asyncio.run(scenario())


def test_a_stranger_is_told_how_to_link_and_gets_no_account_data(wecom_bank):
    async def scenario():
        async with online(wecom_bank.runtime) as (fake, *_):
            text = await fake.say("zhangsan", "查一下余额")
            assert "绑定" in text and "¥" not in text
    asyncio.run(scenario())


def test_link_with_a_code_from_the_app_then_ask(wecom_bank):
    code = code_for(wecom_bank)

    async def scenario():
        async with online(wecom_bank.runtime) as (fake, *_):
            assert "可以直接问我" in await fake.say("zhangsan", f"绑定 {code}")
            balance = await fake.say("zhangsan", "查一下余额")
            assert "¥" in balance and "存款" in balance
            # a code works once: someone else sending it later gets nothing
            assert "不对或已过期" in await fake.say("lisi", f"绑定 {code}")
            assert "¥" not in await fake.say("lisi", "查一下余额")
    asyncio.run(scenario())
    link = wecom_bank.get("/api/wecom/link").json()
    assert link["linked"] and link["userid"] == "zh***an" and link["bot"] != "off"
    # the simulated WeChat link is a separate thing and stays unlinked
    assert wecom_bank.get("/api/wechat/link").json() == {"linked": False}


def test_a_transfer_is_confirmed_in_the_app_never_in_the_chat(wecom_bank):
    code = code_for(wecom_bank)

    async def scenario():
        async with online(wecom_bank.runtime) as (fake, *_):
            await fake.say("zhangsan", f"绑定 {code}")
            return await fake.say("zhangsan", "给妈妈转200")
    text = asyncio.run(scenario())
    assert "去银行 App 确认" in text and "点一下确认" in text
    plan_id = re.search(re.escape(APP_URL) + r"/#/confirm/([\w-]+)", text).group(1)
    plan = wecom_bank.get(f"/api/plans/{plan_id}").json()
    assert plan["status"] == "awaiting_approval"


def test_account_answers_stay_out_of_group_chats(wecom_bank):
    code = code_for(wecom_bank)

    async def scenario():
        async with online(wecom_bank.runtime) as (fake, *_):
            await fake.say("zhangsan", f"绑定 {code}")
            text = await fake.say("zhangsan", "查一下余额", chattype="group")
            assert "私聊" in text and "¥" not in text
    asyncio.run(scenario())


def test_voice_is_read_and_pictures_are_sent_to_the_app(wecom_bank):
    code = code_for(wecom_bank)

    async def scenario():
        async with online(wecom_bank.runtime) as (fake, *_):
            await fake.say("zhangsan", f"绑定 {code}")
            assert "¥" in await fake.answer(await fake.push("zhangsan", voice="我卡里还有多少钱"))
            assert "App 里上传" in await fake.answer(await fake.push("zhangsan", image=True))
    asyncio.run(scenario())


def test_a_message_pushed_twice_is_answered_once(wecom_bank):
    async def scenario():
        async with online(wecom_bank.runtime) as (fake, *_):
            first = await fake.push("zhangsan", "你好", msgid="same-id")
            await fake.answer(first)
            await fake.push("zhangsan", "你好", msgid="same-id")
            await asyncio.sleep(0.3)
            assert fake.replies.empty()
    asyncio.run(scenario())


def test_unlinking_from_the_chat_or_the_app_cuts_the_account_off(wecom_bank):
    async def scenario(code):
        async with online(wecom_bank.runtime) as (fake, *_):
            await fake.say("zhangsan", f"绑定 {code}")
            assert "已解除绑定" in await fake.say("zhangsan", "解绑")
            assert "¥" not in await fake.say("zhangsan", "查一下余额")
    asyncio.run(scenario(code_for(wecom_bank)))
    assert not wecom_bank.get("/api/wecom/link").json()["linked"]

    async def again(code):
        async with online(wecom_bank.runtime) as (fake, *_):
            await fake.say("zhangsan", f"绑定 {code}")
            assert not wecom_bank.post("/api/wecom/unlink").json()["linked"]
            assert "¥" not in await fake.say("zhangsan", "查一下余额")
    asyncio.run(again(code_for(wecom_bank)))
    with Session(wecom_bank.runtime.engine) as session:
        rows = session.exec(select(ChannelLink).where(ChannelLink.channel == "wecom")).all()
        assert len(rows) == 2 and all(r.revoked_at for r in rows)


def test_a_code_takes_the_pin_and_guessing_codes_is_limited(wecom_bank):
    assert wecom_bank.post("/api/wecom/code", {"pin": "000000"}).status_code == 401

    async def scenario():
        async with online(wecom_bank.runtime) as (fake, *_):
            answers = [await fake.say("mallory", f"绑定 {n:06d}") for n in range(6)]
            assert all("不对或已过期" in a for a in answers[:5])
            assert "太频繁" in answers[5]
    asyncio.run(scenario())


def test_the_welcome_goes_out_when_someone_opens_the_chat(wecom_bank):
    async def scenario():
        async with online(wecom_bank.runtime) as (fake, *_):
            rid = await fake.event("zhangsan", "enter_chat")
            frame = await asyncio.wait_for(fake.replies.get(), 5)
            assert frame["cmd"] == "aibot_respond_welcome_msg" and frame["headers"]["req_id"] == rid
            assert "绑定" in frame["body"]["text"]["content"]
    asyncio.run(scenario())


def test_pings_keep_the_connection_and_a_takeover_stops_the_bot(wecom_bank):
    async def scenario():
        async with online(wecom_bank.runtime, HEARTBEAT=0.05) as (fake, bot, task):
            await asyncio.sleep(0.3)
            assert sum(f["cmd"] == "ping" for f in fake.frames) >= 2 and bot.status == "online"
            await fake.event("someone", "disconnected_event")
            await asyncio.wait_for(task, 5)
            assert bot.status == "replaced"
    asyncio.run(scenario())


def test_unanswered_pings_make_the_bot_reconnect(wecom_bank):
    async def scenario():
        fake = FakeWecom(answer_pings=False)
        async with online(wecom_bank.runtime, fake, HEARTBEAT=0.05, RETRY_MAX=0.01) as (_, bot, task):
            async with asyncio.timeout(5):
                while sum(f["cmd"] == "aibot_subscribe" for f in fake.frames) < 2:
                    await asyncio.sleep(0.02)
            assert not task.done()
    asyncio.run(scenario())


def test_a_wrong_secret_is_retried_a_few_times_then_given_up(wecom_bank):
    async def scenario():
        async with online(wecom_bank.runtime, FakeWecom(secret="another"), RETRY_MAX=0.01, AUTH_TRIES=3) as (fake, bot, task):
            await asyncio.wait_for(task, 5)
            assert bot.status == "auth_failed"
            assert sum(f["cmd"] == "aibot_subscribe" for f in fake.frames) == 3
    asyncio.run(scenario())


def test_without_an_id_and_secret_the_bot_stays_off(bank):
    assert bank.get("/api/health").json()["wecom"] == "off"
    assert bank.post("/api/wecom/code", {"pin": PIN}).json()["message_en"].startswith("The WeCom assistant isn't")

import asyncio
import json

import pytest
from conftest import ORIGIN
from pydantic import SecretStr
from starlette.websockets import WebSocketDisconnect

from app.api import speech


def test_voice_requires_same_origin(bank):
    with pytest.raises(WebSocketDisconnect), bank.client.websocket_connect(
        "/api/speech", headers={"origin": "https://other.example"}
    ):
        pass


def test_dictation_relays_audio_and_final_text(bank, monkeypatch):
    bank.runtime.settings.speech_api_key = SecretStr("test")
    class Upstream:
        async def __aenter__(self):
            self.stopped = asyncio.Event()
            return self

        async def __aexit__(self, *args):
            pass

        async def send(self, data):
            if isinstance(data, bytes):
                assert data == bytes(3200)
            elif json.loads(data)["header"]["action"] == "finish-task":
                self.stopped.set()

        async def recv(self):
            return json.dumps({"header": {"event": "task-started"}})

        async def __aiter__(self):
            await self.stopped.wait()
            yield json.dumps({"header": {"event": "result-generated"}, "payload": {"output": {
                "sentence": {"text": "一万元", "sentence_end": True}}}})
            yield json.dumps({"header": {"event": "task-finished"}})

    monkeypatch.setattr(speech, "connect", lambda *args, **kwargs: Upstream())
    with bank.client.websocket_connect("/api/speech", headers=ORIGIN) as ws:
        assert ws.receive_json() == {"event": "ready"}
        ws.send_bytes(bytes(3200))
        ws.send_text("stop")
        assert ws.receive_json() == {"event": "text", "text": "一万元", "final": True}
        assert ws.receive_json() == {"event": "done"}

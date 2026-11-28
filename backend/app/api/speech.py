"""Stream microphone audio to Alibaba Fun-ASR for a signed-in customer's editable draft."""
import asyncio
import json
from contextlib import suppress
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus, WebSocketException

from app.api.accounts import limit
from app.api.security import require_user, same_origin, session_user_id

router = APIRouter()
RATE = 16000
MAX_SECONDS = 60
MODEL = "fun-asr-realtime-2026-02-28"
# Beijing Model Studio; a workspace-specific endpoint can be supplied through its workspace ID.
def endpoint(workspace: str) -> str:
    if workspace:
        if not workspace.startswith("ws-") or not workspace.replace("-", "").isalnum():
            raise ValueError("Invalid speech workspace")
        return f"wss://{workspace}.cn-beijing.maas.aliyuncs.com/api-ws/v1/inference"
    return "wss://dashscope.aliyuncs.com/api-ws/v1/inference"


def command(action, task_id):
    payload = {"input": {}}
    if action == "run-task":
        payload.update(task_group="audio", task="asr", function="recognition", model=MODEL,
                       parameters={"format": "pcm", "sample_rate": RATE})
    return json.dumps({"header": {"action": action, "task_id": task_id, "streaming": "duplex"}, "payload": payload})


async def send_audio(client, upstream, task_id):
    total = 0
    while True:
        frame = await client.receive()
        if frame["type"] == "websocket.disconnect":
            raise WebSocketDisconnect()
        if frame.get("text") == "stop":
            await upstream.send(command("finish-task", task_id))
            return
        audio = frame.get("bytes")
        if not audio or len(audio) % 2 or len(audio) > 8192:
            raise ValueError("Invalid microphone frame")
        total += len(audio)
        if total > RATE * 2 * MAX_SECONDS:
            raise ValueError("Recording too long")
        await upstream.send(audio)


async def receive_text(client, upstream):
    async for raw in upstream:
        event = json.loads(raw)
        kind = event["header"]["event"]
        if kind == "task-finished":
            await client.send_json({"event": "done"})
            return
        if kind == "task-failed":
            raise ValueError("Transcription failed")
        if kind == "result-generated":
            sentence = event["payload"]["output"]["sentence"]
            if sentence.get("text") and not sentence.get("heartbeat"):
                await client.send_json({"event": "text", "text": sentence["text"], "final": bool(sentence.get("sentence_end"))})
    raise ValueError("Transcription interrupted")


@router.get("/api/speech/status")
def status(request: Request, user_id: str = Depends(require_user)):
    settings = request.app.state.runtime.settings
    return {"available": bool(settings.speech_api_key or (settings.speech_key_file and settings.speech_key_file.is_file()))}


@router.websocket("/api/speech")
async def speech(client: WebSocket):
    runtime = client.app.state.runtime
    user = session_user_id(client) if same_origin(client) else None
    if not user:
        await client.close(code=1008)
        return
    await client.accept()
    try:
        settings = runtime.settings
        key = settings.speech_api_key.get_secret_value()
        if not key and settings.speech_key_file and settings.speech_key_file.is_file():
            key = settings.speech_key_file.read_text().strip()
        if not key:
            await client.send_json({"event": "error", "code": "unconfigured"})
            return
        limit(runtime, [("speech-user-minute", user, 60, 5), ("speech-global-hour", "all", 3600, 120)])
        task_id = uuid4().hex
        async with asyncio.timeout(MAX_SECONDS + 20), connect(
            endpoint(settings.speech_workspace), additional_headers={"Authorization": f"Bearer {key}"}, open_timeout=8,
            close_timeout=2, max_size=256000,
        ) as upstream:
            await upstream.send(command("run-task", task_id))
            first = json.loads(await asyncio.wait_for(upstream.recv(), timeout=10))
            if first["header"]["event"] != "task-started":
                raise ValueError("Speech model unavailable")
            await client.send_json({"event": "ready"})
            async with asyncio.TaskGroup() as group:
                sender = group.create_task(send_audio(client, upstream, task_id))
                await receive_text(client, upstream)
                sender.cancel()
    except InvalidStatus as exc:
        code = "credential" if exc.response.status_code in (401, 403) else "unavailable"
        with suppress(WebSocketDisconnect, RuntimeError, OSError):
            await client.send_json({"event": "error", "code": code})
    except (WebSocketDisconnect, OSError, TimeoutError, WebSocketException, ValueError, KeyError, ExceptionGroup, HTTPException):
        with suppress(WebSocketDisconnect, RuntimeError, OSError):
            await client.send_json({"event": "error", "code": "unavailable"})
    finally:
        with suppress(WebSocketDisconnect, RuntimeError, OSError):
            await client.close()

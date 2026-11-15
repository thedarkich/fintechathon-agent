"""The AI model's settings, changed by a bank operator in the app (Operator page): swap a key that ran out, turn the
model on or off, try one call. Applied at once to the running planner and written to .env for the next start.

The key is never sent back: the page sees whether one is set and its last four characters. Each value is checked
against a narrow pattern before it reaches .env, so a value cannot add a line or another setting there.
"""

import logging
import re
from pathlib import Path
from urllib.parse import urlsplit

from openai import AsyncOpenAI
from pydantic import BaseModel, SecretStr

from app.llm import ModelUnavailable

log = logging.getLogger(__name__)

KEY = re.compile(r"[A-Za-z0-9_\-.:+/=]{8,200}")
MODEL = re.compile(r"[A-Za-z0-9_.:/\-]{1,80}")
URL = re.compile(r"https?://[A-Za-z0-9.\-]+(:\d{1,5})?(/[A-Za-z0-9_\-./]*)?")


class SettingsError(ValueError):
    pass


def status(runtime) -> dict:
    s, gateway = runtime.settings, runtime.gateway
    key = s.ai_api_key.get_secret_value()
    return {"online": runtime.planner.online, "enabled": bool(gateway.enabled), "model": runtime.planner.model,
            "fast_model": runtime.planner.fast_model if runtime.planner.routing else None,
            "host": urlsplit(s.ai_base_url).hostname or "", "key_set": bool(key), "key_tail": key[-4:] if key else "",
            "hourly_cap": gateway.hourly_cap, "saves_to": ".env" if s.env_path else None}


def update_env(path: Path, updates: dict[str, str]) -> None:
    """Replace KEY=... lines (or add them), keeping every other line as it was."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    seen = set()
    for i, line in enumerate(lines):
        name = line.split("=", 1)[0].strip()
        if name in updates:
            lines[i] = f"{name}={updates[name]}"
            seen.add(name)
    lines += [f"{name}={value}" for name, value in updates.items() if name not in seen]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def apply(runtime, *, api_key: str = "", model: str = "", base_url: str = "", enabled: bool | None = None) -> dict:
    s, gateway = runtime.settings, runtime.gateway
    api_key, model, base_url = api_key.strip(), model.strip(), base_url.strip().rstrip("/")
    if api_key and not KEY.fullmatch(api_key):
        raise SettingsError("The key has characters a key doesn't have.")
    if model and not MODEL.fullmatch(model):
        raise SettingsError("That isn't a model name.")
    if base_url and not URL.fullmatch(base_url):
        raise SettingsError("The address should look like https://host/v1.")
    updates = {}
    if api_key:
        s.ai_api_key = SecretStr(api_key)
        updates["AI_API_KEY"] = api_key
    if model:
        s.ai_model = model
        runtime.planner.model = model
        updates["AI_MODEL"] = model
    if base_url:
        s.ai_base_url = base_url
        updates["AI_BASE_URL"] = base_url
    if enabled is not None:
        s.llm_enabled = enabled
        updates["LLM_ENABLED"] = "true" if enabled else "false"
    if api_key or base_url:
        gateway.client = AsyncOpenAI(api_key=s.ai_api_key.get_secret_value() or "disabled",
                                     base_url=s.ai_base_url or "http://127.0.0.1:9/v1",
                                     timeout=s.llm_timeout_seconds, max_retries=0)
    gateway.enabled = bool(s.llm_enabled and s.ai_base_url and s.ai_model)
    if updates and s.env_path:
        update_env(Path(s.env_path), updates)
    log.info("operator changed the AI model settings: %s", ", ".join(sorted(updates)) or "nothing")
    return status(runtime)


class Ping(BaseModel):
    ok: bool


async def test(runtime) -> dict:
    """One paid call: is the key accepted and does the model answer?"""
    if not runtime.planner.online:
        return {"ok": False, "error": "OFF"}
    try:
        await runtime.gateway.json_response(model=runtime.planner.model, system="Answer the health check.",
                                            user='Reply {"ok": true}.', schema=Ping)
    except ModelUnavailable as exc:
        return {"ok": False, "error": exc.code}
    return {"ok": True, "error": None}

"""Paced model calls for the paid evaluation runs (eval_model.py, judge_model.py): a little under 5 calls a minute, the
TokenRouter key's limit. A rate-limit refusal waits and retries (it isn't a paid call); a provider error waits a minute
and retries rather than measuring the offline fallback; a timeout is not retried, since it may have been billed.

    import pacing; state = pacing.install()   # before the app makes any model call
"""
import asyncio
import os
import time

from openai import APIConnectionError, APIStatusError, APITimeoutError, RateLimitError
from openai.resources.chat.completions import AsyncCompletions

GAP = float(os.environ.get("PACING_GAP", "13.5"))  # seconds between call starts (13.5: TokenRouter's limit; 百炼 needs ~1)
state = {"last": time.time() + min(55, 4 * GAP), "calls": 0, "limited": 0, "started": time.time()}
real = AsyncCompletions.create


def minutes() -> str:
    return f"{(time.time() - state['started']) / 60:.0f} min"


async def paced(self, **kwargs):
    error = None
    for _ in range(4):
        wait = state["last"] + GAP - time.time()
        if wait > 0:
            await asyncio.sleep(wait)
        state["last"] = time.time()
        try:
            began = time.time()
            response = await real(self, **kwargs)
            state.setdefault("latency", []).append(time.time() - began)
            state["calls"] += 1
            return response
        except RateLimitError as exc:
            error = exc
            state["limited"] += 1
            state["last"] = time.time() + 30 - GAP
        except APITimeoutError:
            print(f"[{minutes()}] provider timeout: this case falls back (not retried: it may have been billed)", flush=True)
            raise
        except (APIStatusError, APIConnectionError) as exc:
            error = exc
            state["errors"] = state.get("errors", 0) + 1
            print(f"[{minutes()}] provider error {type(exc).__name__} {getattr(exc, 'status_code', '')}: {str(exc)[:160]}; "
                  "retrying in 60 s", flush=True)
            state["last"] = time.time() + 60 - GAP
    print(f"[{minutes()}] gave up after 4 tries: this case falls back", flush=True)
    raise error


def install() -> dict:
    AsyncCompletions.create = paced
    return state

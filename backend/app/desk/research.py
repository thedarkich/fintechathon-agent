"""A research note from TradingAgents (github.com/TauricResearch/TradingAgents, Apache-2.0), run on the bank's own
model (Qwen on 百炼, the planner's AI_BASE_URL / AI_MODEL / AI_API_KEY).

TradingAgents is a separate program (Node, Linux or macOS; on Windows through WSL). The bank starts it with one
question (`-p`), gives it only the instrument's name and code, never anything about a customer, turns its cloud sync
and update check off, and caps its time and tokens. Its answer is model-written, so before anyone sees it the bank's
compliance rules take out every sentence that tells someone to buy or sell, names a price target or promises a
return, and the note is labelled as AI-written research with its sources.

One note per instrument per day and language, at most DESK_RESEARCH_PER_HOUR runs an hour across the bank: each run
is many paid model calls, and it runs only when a customer presses the button.
"""

from __future__ import annotations

import logging
import os
import re
import shlex
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app import market
from app.agent.actions.stocks import ADVICE
from app.agent.compliance import PROMISE
from app.models import DeskResearch

log = logging.getLogger(__name__)

_runs: list[float] = []
_lock = threading.Lock()


def available(settings) -> bool:
    return bool(settings.tradingagents_cmd and settings.llm_enabled and settings.ai_base_url and settings.ai_model
                and settings.ai_api_key.get_secret_value() and settings.desk_research_per_hour > 0)


def question(instrument: market.Instrument, lang: str) -> str:
    if lang == "zh":
        return (f"请研究 {instrument.name}（{instrument.name_en}，代码 {instrument.symbol}）未来 5 个交易日需要关注什么："
                "最近一周的新闻与公告、公司自己、券商、独立媒体和质疑者各自怎么说、主要风险，以及技术面的情况。"
                "只陈述事实和各方观点并注明来源；不要建议买入或卖出，不要给目标价，不要承诺收益。用中文回答，800 字以内。")
    return (f"Research what matters for {instrument.name_en} ({instrument.symbol}) over the next 5 trading sessions: this week's "
            "news and filings, what the company, brokers, the independent press and critics are each saying, the main risks, "
            "and the technical picture. State facts and each side's view with sources; do not recommend buying or selling, "
            "give no price target and promise no return. Under 500 words.")


SENTENCE = re.compile(r"[^。！？.!?\n]+[。！？.!?]?\n?|\n")


def clean(text: str) -> tuple[str, list[str]]:
    """The note without any sentence that advises a trade, names a price target or promises a return."""
    kept, removed = [], []
    for part in SENTENCE.findall(text or ""):
        if ADVICE.search(part) or PROMISE.search(part):
            removed.append(part.strip())
        else:
            kept.append(part)
    return "".join(kept).strip(), [r for r in removed if r]


def split_sources(out: str) -> tuple[str, list[str]]:
    """`tradingagents -p` prints the answer, then 'Sources:' and one numbered line per source."""
    lines = out.replace("\r\n", "\n").split("\n")
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip().lower().rstrip(":") in ("sources", "来源"):
            sources = [ln.strip() for ln in lines[i + 1:] if ln.strip()]
            return "\n".join(lines[:i]).strip(), sources[:30]
    return out.strip(), []


def environment(settings) -> dict:
    keep = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "PROGRAMDATA", "WINDIR", "COMSPEC", "TEMP", "TMP", "LANG", "WSLENV")}
    home = Path(settings.data_dir) / "tradingagents"
    home.mkdir(parents=True, exist_ok=True)
    return keep | {
        "HOME": str(home), "USERPROFILE": str(home), "TRADINGAGENTS_HOME": str(home.resolve()),
        "TRADINGAGENTS_BASE_URL": settings.ai_base_url, "TRADINGAGENTS_MODEL": settings.ai_model,
        "TRADINGAGENTS_MODEL_API_KEY": settings.ai_api_key.get_secret_value(),
        "TRADINGAGENTS_SYNC": "off", "TRADINGAGENTS_NO_UPDATE_CHECK": "1",
        # WSL passes only the variables WSLENV names into Linux
        "WSLENV": "TRADINGAGENTS_BASE_URL:TRADINGAGENTS_MODEL:TRADINGAGENTS_MODEL_API_KEY:TRADINGAGENTS_SYNC:TRADINGAGENTS_NO_UPDATE_CHECK",
    }


def run(settings, instrument: market.Instrument, lang: str) -> tuple[str, list[str], str | None]:
    """One research run: the note, its sources, and an error code if it failed."""
    seconds = settings.desk_research_seconds
    cmd = shlex.split(settings.tradingagents_cmd) + [
        "-p", question(instrument, lang), "--limit", f"question.time={seconds}s", "--limit", "question.tokens=400000"]
    try:
        done = subprocess.run(cmd, env=environment(settings), capture_output=True, timeout=seconds + 30, check=False)
    except FileNotFoundError:
        return "", [], "NOT_INSTALLED"
    except subprocess.TimeoutExpired:
        return "", [], "TIMEOUT"
    out = done.stdout.decode("utf-8", "replace")
    if done.returncode not in (0, 3) or not out.strip():  # 3: stopped at a limit, the answer may be partial
        log.info("tradingagents exited %s", done.returncode)
        return "", [], "FAILED"
    text, sources = split_sources(out)
    return text, sources, None


def today() -> str:
    return datetime.now(UTC).date().isoformat()


def current(engine, symbol: str, lang: str) -> DeskResearch | None:
    with Session(engine) as session:
        row = session.exec(select(DeskResearch).where(DeskResearch.symbol == symbol, DeskResearch.day == today(),
                                                      DeskResearch.lang == lang)).first()
        if row is not None:
            session.expunge(row)
        return row


def allowed(settings, now: float) -> bool:
    with _lock:
        while _runs and _runs[0] < now - 3600:
            _runs.pop(0)
        if len(_runs) >= settings.desk_research_per_hour:
            return False
        _runs.append(now)
        return True


def start(engine, settings, instrument: market.Instrument, lang: str, runner=run) -> tuple[DeskResearch | None, str | None]:
    """Start today's note for this instrument (or return the one already there). Returns (row, refusal code)."""
    if not available(settings):
        return None, "RESEARCH_UNAVAILABLE"
    have = current(engine, instrument.symbol, lang)
    if have is not None and have.status != "failed":
        return have, None
    if not allowed(settings, time.time()):
        return have, "RESEARCH_BUSY"
    with Session(engine) as session:
        if have is not None:
            row = session.get(DeskResearch, have.id)
            row.status, row.error, row.text, row.sources, row.removed = "running", None, "", [], []
            row.started_at, row.finished_at = datetime.now(UTC).isoformat(timespec="seconds"), None
        else:
            row = DeskResearch(symbol=instrument.symbol, day=today(), lang=lang)
        session.add(row)
        try:
            session.commit()
        except IntegrityError:  # another request started it a moment ago
            session.rollback()
            return current(engine, instrument.symbol, lang), None
        session.refresh(row)
        row_id = row.id
        session.expunge(row)

    def work():
        text, sources, error = runner(settings, instrument, lang)
        kept, removed = clean(text)
        with Session(engine) as session:
            r = session.get(DeskResearch, row_id)
            r.status = "failed" if error or not kept else "done"
            r.error = error or (None if kept else "EMPTY")
            r.text, r.sources, r.removed = kept, sources, removed
            r.finished_at = datetime.now(UTC).isoformat(timespec="seconds")
            session.add(r)
            session.commit()

    threading.Thread(target=work, name=f"tradingagents-{instrument.symbol}", daemon=True).start()
    return row, None


def public(row: DeskResearch | None, settings) -> dict:
    if row is None:
        return {"available": available(settings), "status": None}
    return {"available": available(settings), "status": row.status, "text": row.text, "sources": row.sources,
            "removed": len(row.removed), "error": row.error, "day": row.day, "started_at": row.started_at,
            "finished_at": row.finished_at}

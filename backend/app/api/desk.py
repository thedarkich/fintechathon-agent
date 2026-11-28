"""The AI desk on 行情 (app/desk): three agents' view of one instrument, and the TradingAgents research note.

Read only, available to every signed-in customer regardless of their risk profile. Nothing here plans, approves or moves money, and nothing goes through the
assistant's chat, except the report the customer asks for with 完整报告 (app/desk/report.py): the same
figures and words, written into a new chat. The forecast is the bank's, the same for everyone; no customer data reaches the news sources,
the model or TradingAgents (only the instrument's name and code).
"""

from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlmodel import Session

from app import market
from app.api.accounts import throttle
from app.api.security import problem, require_user
from app.desk import agents, overseer, report, research
from app.models import UserAccount

router = APIRouter(prefix="/api/market/desk", dependencies=[Depends(require_user)])
Lang = Literal["zh", "en"]


def instrument_of(symbol: str) -> market.Instrument:
    instrument = market.BY_SYMBOL.get(symbol.upper()) if len(symbol) <= 12 else None
    if instrument is None:
        raise problem(404, "No such instrument.", "没有这个代码。", "SYMBOL_NOT_FOUND")
    return instrument


@router.get("/{symbol}")
async def desk(request: Request, symbol: str, lang: Lang = "zh", user_id: str = Depends(require_user)):
    # each opening may read the news sources and the long history: fewer than the chart's reads
    throttle(request, [("desk-read", user_id, 60, 30)])
    instrument = instrument_of(symbol)
    runtime = request.app.state.runtime
    if instrument.kind == "index":
        raise problem(400, "The AI view covers shares and funds, not indices.", "AI 研判只覆盖股票和基金，不含指数。", "DESK_NOT_FOR_INDEX")
    view = await overseer.view(runtime, instrument, lang)
    if not view.get("bars"):
        raise problem(503, "The price history can't be read right now.", "历史行情暂时读不到。", "MARKET_UNAVAILABLE")
    return view


@router.get("/{symbol}/agents")
async def team_status(request: Request, symbol: str, lang: Lang = "zh", user_id: str = Depends(require_user)):
    """How far the agent team has got: the panel asks every few seconds while it meets, instead of the whole desk."""
    throttle(request, [("market-read", user_id, 60, 120)])
    instrument = instrument_of(symbol)
    runtime = request.app.state.runtime
    return agents.public(agents.latest(runtime.engine, instrument.symbol, lang), runtime)


class ResearchIn(BaseModel):
    lang: Lang = "zh"


@router.post("/{symbol}/research")
async def research_start(request: Request, symbol: str, body: ResearchIn, user_id: str = Depends(require_user)):
    throttle(request, [("desk-research", user_id, 3600, 5)])
    instrument = instrument_of(symbol)
    runtime = request.app.state.runtime
    row, refused = research.start(runtime.engine, runtime.settings, instrument, body.lang)
    if refused == "RESEARCH_UNAVAILABLE":
        raise problem(409, "The research note isn't set up on this server.", "这台服务器没有配置研究报告功能。", refused)
    if refused == "RESEARCH_BUSY":
        raise problem(429, "Too many research notes this hour; try again later.", "本小时研究报告已达上限，请稍后再试。", refused)
    return research.public(row, runtime.settings)


@router.get("/{symbol}/research")
async def research_status(request: Request, symbol: str, lang: Lang = "zh", user_id: str = Depends(require_user)):
    throttle(request, [("market-read", user_id, 60, 120)])
    instrument = instrument_of(symbol)
    runtime = request.app.state.runtime
    return research.public(research.current(runtime.engine, instrument.symbol, lang), runtime.settings)


class ReportIn(BaseModel):
    lang: Lang = "zh"


@router.post("/{symbol}/report")
async def report_to_chat(request: Request, symbol: str, body: ReportIn, user_id: str = Depends(require_user)):
    """完整报告: the desk's full report as a new chat with the assistant. Same gate as the panel; no model call."""
    # each one opens a new chat and reads the desk again
    throttle(request, [("desk-report", user_id, 60, 6), ("desk-report-hour", user_id, 3600, 60)])
    instrument = instrument_of(symbol)
    runtime = request.app.state.runtime
    if instrument.kind == "index":
        raise problem(400, "The AI view covers shares and funds, not indices.", "AI 研判只覆盖股票和基金，不含指数。", "DESK_NOT_FOR_INDEX")
    view = await overseer.view(runtime, instrument, body.lang, allow_model=False)
    if not view.get("bars"):
        raise problem(503, "The price history can't be read right now.", "历史行情暂时读不到。", "MARKET_UNAVAILABLE")
    note = research.current(runtime.engine, instrument.symbol, body.lang)
    with Session(runtime.engine) as session:
        user = session.get(UserAccount, user_id)
        conversation = report.post(session, user, instrument, view, note, body.lang)
        return {"conversation_id": conversation.id}

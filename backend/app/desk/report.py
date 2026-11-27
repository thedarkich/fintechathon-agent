"""The AI view's full report in the assistant's chat: what the customer asks for with 完整报告 on 行情.

Everything in it is what the panel already showed, put in one place: the bank's quantitative baseline, the
TradingAgents-style team (technical and news analysts, bull and bear researchers, the overseer), the indicators with
their history, who in the press is saying what, the track record and, when one was made today, the TradingAgents
research note. The bank's code writes the report's own sentences from those figures; no model is called here, and the
team's words were checked by the compliance rules when the team met. It is a view from past data, never a buy or sell
call, and it plans nothing: buying still goes through the Buy button with the PIN and an SMS code.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlmodel import Session

from app import clock
from app.agent import audit, service
from app.agent.core import Ctx
from app.market import Instrument
from app.models import Conversation, DeskResearch, UserAccount

LEAN = {"up": ("偏强", "leaning higher"), "down": ("偏弱", "leaning lower"), "flat": ("方向不明", "no clear lean")}
CONF = {"low": ("低", "low"), "medium": ("中", "medium"), "high": ("高", "high")}
TEAM_STATE = {None: ("还没有开始讨论", "hasn't met yet"), "running": ("还在讨论中", "is still meeting"),
              "failed": ("这次没有讨论完", "couldn't finish this time")}
AGENT_KEYS = ("lean", "score", "hit_pct", "forecasts", "base_pct", "weight")


def card(view: dict, note: DeskResearch | None) -> dict:
    """The report card: the desk's own figures and words, nothing new."""
    team = view.get("agents") or {}
    news = view.get("news")
    record = view.get("record") or {}
    return {
        "type": "desk_report",
        "symbol": view["symbol"], "name": view["name"], "as_of": view.get("as_of"), "horizon_days": view.get("horizon_days"),
        "sample": view.get("sample", False), "bars": view.get("bars"), "since": view.get("since"),
        "baseline": view["overseer"],
        "team": {k: team.get(k) for k in ("available", "status", "technical", "news", "bull", "bear", "overseer", "models")},
        "technical": {**{k: view["technical"].get(k) for k in AGENT_KEYS}, "signals": view["technical"].get("signals", [])},
        "news": None if not news else {
            **{k: news.get(k) for k in AGENT_KEYS}, "camps": news.get("camps", []), "articles": news.get("articles", [])[:8],
            "priced_in": news.get("priced_in"), "sources": news.get("sources", []), "count": news.get("count"),
            "labelled_by": news.get("labelled_by")},
        "record": {k: record.get(k) for k in ("hit_pct", "forecasts", "base_pct", "since", "live", "ai")},
        "research": None if note is None or note.status != "done" or not note.text else {
            "text": note.text, "sources": note.sources, "removed": len(note.removed or []), "day": note.day},
    }


def text(view: dict, lang: str) -> str:
    """The reply above the card, written by code from the desk's figures."""
    zh = lang == "zh"
    i = 0 if zh else 1
    base = view["overseer"]
    team = view.get("agents") or {}
    verdict = team.get("overseer") if team.get("status") == "done" else None
    days = view.get("horizon_days") or 5
    parts = [f"{view['name']}（{view['symbol']}）AI 研判完整报告，数据截至 {view.get('as_of') or '—'}。" if zh
             else f"Full AI view report for {view['name']} ({view['symbol']}), data as of {view.get('as_of') or '—'}."]
    if verdict:
        parts.append(f"智能体团队总控认为未来 {days} 个交易日{LEAN[verdict['lean']][0]}，把握度{CONF[verdict['confidence']][0]}。" if zh
                     else f"The agent team's overseer reads the next {days} sessions as {LEAN[verdict['lean']][1]}, "
                          f"with {CONF[verdict['confidence']][1]} confidence.")
    elif team.get("available"):
        state = TEAM_STATE.get(team.get("status"), TEAM_STATE[None])[i]
        parts.append(f"智能体团队{state}，下面以银行量化基准为主。" if zh else f"The agent team {state}; what follows leads with the bank's baseline.")
    else:
        parts.append("这台服务器没有启用智能体团队，下面是银行代码计算的部分。" if zh
                     else "The agent team is off on this server; what follows is the bank's code alone.")
    parts.append(f"银行量化基准：上涨概率 {base['prob_up_pct']}%，{LEAN[base['lean']][0]}。" if zh
                 else f"Bank's baseline: {base['prob_up_pct']}% chance of a higher close, {LEAN[base['lean']][1]}.")
    record = view.get("record") or {}
    if record.get("hit_pct") is not None:
        parts.append(f"回测中这个方法命中 {record['hit_pct']}%（一直猜涨为 {record.get('base_pct')}%）。" if zh
                     else f"In the backtest the method was right {record['hit_pct']}% of the time (always “up”: {record.get('base_pct')}%).")
    parts.append("这是根据历史数据得出的判断，不构成投资建议，决定在你。" if zh
                 else "A view from past data, not investment advice; the decision is yours.")
    return "".join(parts) if zh else " ".join(parts)


def summary(view: dict) -> str:
    """What the planner sees of this message next time: the figures only, so a follow-up question has context."""
    base = view["overseer"]
    team = view.get("agents") or {}
    verdict = team.get("overseer") if team.get("status") == "done" else None
    lean = f"team overseer {verdict['lean']} ({verdict['confidence']}); " if verdict else ""
    return (f"Showed the AI view report for {view['symbol']}: {lean}bank baseline {base['prob_up_pct']}% up ({base['lean']}). "
            "A view from past data, not advice.")


def post(session: Session, user: UserAccount, instrument: Instrument, view: dict, note: DeskResearch | None, lang: str) -> Conversation:
    """A new chat holding the customer's request and the report; audited like any request."""
    ctx = Ctx(session=session, user=user, now=clock.now(session, user.id), lang=lang)
    conversation = Conversation(user_id=user.id)
    session.add(conversation)
    session.flush()
    asked = (f"{instrument.name} {instrument.symbol} · AI 研判完整报告" if lang == "zh"
             else f"Full AI view report · {instrument.name_en} {instrument.symbol}")
    audit.append(session, user.id, "desk_report", {"symbol": instrument.symbol, "name": view["name"], "lang": lang,
                                                    "conversation": conversation.id, "team": (view.get("agents") or {}).get("status")})
    question = service.add_message(session, ctx, conversation, "user", asked)
    answer = service.add_message(session, ctx, conversation, "assistant", text(view, lang), cards=[card(view, note)],
                                 summary=summary(view))
    # the answer after the question, even where the clock doesn't tick between the two (Windows: about 15 ms)
    answer.at = (datetime.fromisoformat(question.at) + timedelta(milliseconds=1)).isoformat()
    session.add(answer)
    session.commit()
    return conversation
